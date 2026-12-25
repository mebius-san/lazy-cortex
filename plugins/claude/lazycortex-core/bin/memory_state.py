"""
What the expert-memory cleanup remembers between its runs, and how it decides that an expert's notes need one.

One file, `.runtime/lazy-memory.cleanup.json`, holds two maps by expert name. `cleaned` records, for the last
reflect job that succeeded, the digest of the notes it left and the versions of the plugins the expert depended on
when that job was queued. `protocols` records the plugins whose protocols the expert's jobs carried, each with its
version at the moment it was first seen, because an expert's settings entry does not name its protocols.
"""
from __future__ import annotations

import fcntl
import hashlib
import json

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import JobConfigKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from memory_runtime import _iter_notes  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import PluginNotFoundError, plugin_root  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable, Iterable
  from pathlib import Path


# waiver: the aspect reference that marks an expert as persona-bearing, fixed by the lazy-memory contract
PERSONA_ASPECT = "lazycortex-core:lazy-memory.persona-aspect"
# The kind of a job that consolidates or cleans an expert's memory.
REFLECT_KIND = "reflect"
# The key of a job request that holds the job's kind.
KIND_KEY = "kind"
# The root of the expert-memory tree, relative to the repository.
MEMORY_ROOT = ".memory"
# The state file; its `lazy-` prefix keeps the runtime sweep from removing it.
STATE_REL = ".runtime/lazy-memory.cleanup.json"
# The lock file that serialises the writers of the state file.
_LOCK_REL = ".runtime/lazy-memory.cleanup.lock"
# The state's map of the last successful cleaning by expert.
_CLEANED = "cleaned"
# The state's map of the plugins an expert's jobs took protocols from, by expert.
_PROTOCOLS = "protocols"
# The digest of the notes a cleaning left.
_NOTES = "notes"
# The versions of the plugins the expert depended on when the cleaning was queued.
_PLUGINS = "plugins"
# A plugin manifest, relative to the plugin root.
_MANIFEST = ".claude-plugin/plugin.json"
# The manifest field that holds the plugin's version.
_VERSION = "version"
# The reason of a first cleaning, as the job's request states it.
_NEVER_CLEANED = "This memory was never cleaned."
# The reason of a cleaning after the notes changed, as the job's request states it.
_NOTES_CHANGED = "Notes changed since the last cleaning."
# The mode that opens the lock file without emptying it.
_APPEND = "a"
# The reference prefix of an artifact that belongs to the user and not to a plugin.
_USER_SCOPE = "user"


def compute_notes_digest(tree: Path, expert: str) -> str | None:
  """
  Compute the digest of an expert's notes, which changes whenever a note is added, edited, renamed or removed.

  Guarantees:
    - The digest depends on nothing but the names and contents of the notes, so it compares across checkouts and
      times, and a rebuilt tag index never changes it.

  Args:
    tree: Root of the checkout that holds the notes.
    expert: Expert name.

  Returns:
    The digest, or None when the expert has no notes.

  Raises:
    OSError: If a note cannot be read.
  """

  # Contract:
  # The digest MUST depend on nothing but the names and contents of the notes: equal notes give an equal digest in
  # every checkout and at any time, so a digest taken in a job's worktree compares with one taken later elsewhere,
  # and a rebuilt tag index never changes it.

  notes = list(_iter_notes(tree / MEMORY_ROOT / expert))

  # guard: no notes, nothing to compare
  if not notes:
    return None

  # each note counts with its name and its length, so no two sets of notes run together into one byte string
  digest = hashlib.sha256()
  for note in notes:
    data = note.read_bytes()
    digest.update(f"{note.name}\0{len(data)}\0".encode())
    digest.update(data)
  return digest.hexdigest()


def read_dependencies(repo: Path, expert: str, entry: dict) -> dict[str, str]:
  """
  Read the versions of the plugins an expert's work depends on.

  Guarantees:
    - A plugin that is not installed or cannot be read stays in the result with an empty version and never raises.

  Args:
    repo: Repository root.
    expert: Expert name.
    entry: The expert's settings entry, or the configuration of one of its jobs.

  Returns:
    The current version by plugin name, for the plugins of its agent, of its aspects and of the protocols its jobs
    are known to have carried; the version is empty for a plugin that is not installed or states none.
  """

  # Contract:
  # A plugin that is not installed or cannot be read MUST stay in the result with an empty version and NEVER raise,
  # so a dispatch never fails on a missing plugin and the plugin's return shows up as a new version.

  refs = [ entry.get(JobConfigKey.AGENT), *(entry.get(JobConfigKey.ASPECTS) or []) ]
  known = _read_map(_load(repo), _PROTOCOLS, expert)
  return _read_versions(repo, _find_plugins(refs) | set(known))


def remember_protocols(repo: Path, expert: str, refs: Iterable[str]) -> None:
  """
  Remember the plugins whose protocols a job of an expert carries.

  Guarantees:
    - The version kept for a plugin is the one it had when first remembered; a later call never replaces it.

  Notes:
    - Writes the state file only when one of the plugins was not known for the expert yet.

  Args:
    repo: Repository root.
    expert: Expert name.
    refs: The protocol references of the job.

  Raises:
    OSError: If the state file cannot be written.
  """

  # Contract:
  # The version kept for a plugin MUST be the one it had when first remembered; a later call NEVER replaces it, so a
  # release of the plugin stays visible as a change.

  fresh = _find_plugins(refs) - set(_read_map(_load(repo), _PROTOCOLS, expert))

  # guard: every plugin is known already
  if not fresh:
    return

  # a plugin is recorded with the version it has now, so only a later release of it counts as a change
  versions = _read_versions(repo, fresh)
  _update(repo, lambda state: state[_PROTOCOLS].update({
    expert: { **versions, **_read_map(state, _PROTOCOLS, expert) },
  }))


def record_cleaned(repo: Path, tree: Path, expert: str, plugins: dict[str, str]) -> None:
  """
  Record that a reflect job of an expert succeeded, which ends every reason for a cleaning that stood before it.

  Guarantees:
    - Only a succeeded reflect job may be recorded; a caller never records a failed or deferred one.
    - The record takes the notes as they stand in `tree` and the plugin versions as passed, so what the job itself
      changed is no reason for another cleaning, while a plugin updated while it ran is one.

  Args:
    repo: Repository root that holds the state file.
    tree: Root of the checkout the job worked in.
    expert: Expert name.
    plugins: Versions of the expert's plugins as they were when the job was queued.

  Raises:
    OSError: If a note cannot be read or the state file cannot be written.
  """

  # Contract:
  # A caller MUST record only a reflect job that succeeded: the record ends the reasons for a cleaning, so a failed
  # or deferred job is NEVER recorded.

  # Contract:
  # The record MUST take the notes as they stand in `tree` after the job, and the plugin versions as passed from the
  # time the job was queued: what the job itself changed is no reason for another cleaning, while a plugin updated
  # while it ran is one.

  done = { _NOTES: compute_notes_digest(tree, expert), _PLUGINS: plugins }
  _update(repo, lambda state: state[_CLEANED].update({ expert: done }))


def forget_expert(repo: Path, expert: str) -> None:
  """
  Drop everything remembered about an expert.

  Args:
    repo: Repository root.
    expert: Expert name.

  Raises:
    OSError: If the state file cannot be written.
  """
  state = _load(repo)

  # guard: nothing is remembered
  if expert not in state[_CLEANED] and expert not in state[_PROTOCOLS]:
    return
  _update(repo, lambda stored: [ stored[key].pop(expert, None) for key in (_CLEANED, _PROTOCOLS) ])


def find_cleanup_reason(repo: Path, expert: str, entry: dict) -> str | None:
  """
  Find out why an expert's notes need a cleaning.

  Guarantees:
    - A call records nothing: a reason is settled only by `record_cleaned`, so a cleaning that was queued but failed
      or never ran is asked for again.
    - A plugin first remembered after the last cleaning is no reason until its version differs from the one it was
      first remembered with.

  Args:
    repo: Repository root.
    expert: Expert name.
    entry: The expert's settings entry.

  Returns:
    One sentence stating the reason, or None when the notes need no cleaning or there are none.

  Raises:
    OSError: If a note cannot be read.
  """

  # Domain(runtime.memory):
  # # When an expert's memory is cleaned
  # A cleaning is worth a model run only when something it judges by has moved. There are three such cases: the
  # memory was never cleaned, a note changed since the last successful cleaning, or a plugin the expert works by
  # was installed in another version. The plugins are those of its agent, of its aspects and of the protocols its
  # jobs carried. What the cleaning itself changed is no reason for the next one. A cleaning that failed
  # settles nothing, so its reason stands until one succeeds. An expert without notes is never cleaned.

  # Contract:
  # A call MUST record nothing: only `record_cleaned` settles a reason, so a cleaning that was queued but failed or
  # never ran is asked for again.

  # Contract:
  # A plugin first remembered after the last cleaning MUST be no reason until its version differs from the one it
  # was first remembered with.

  digest = compute_notes_digest(repo, expert)

  # guard: no notes, nothing to clean
  if digest is None:
    return None
  state = _load(repo)
  cleaned = state[_CLEANED].get(expert)

  # no successful cleaning is on record
  if not isinstance(cleaned, dict):
    return _NEVER_CLEANED

  # a note was added, edited or removed after the last cleaning
  if cleaned.get(_NOTES) != digest:
    return _NOTES_CHANGED

  # a plugin first seen after the last cleaning is compared with the version it was first seen in
  seen = { **_read_map(state, _PROTOCOLS, expert), **_read_map(cleaned, _PLUGINS) }
  moved = sorted(
    name for name, version in read_dependencies(repo, expert, entry).items() if seen.get(name) != version)
  return f"Plugins updated since the last cleaning: {', '.join(moved)}." if moved else None


def _find_plugins(refs: Iterable[object]) -> set[str]:
  """
  Find the plugins that a list of artifact references names.

  Args:
    refs: References such as `<plugin>:<name>`; anything else in the list, a user's own artifact included, names no
      plugin.

  Returns:
    The plugin names.
  """
  scopes = { ref.partition(":")[0] for ref in refs if isinstance(ref, str) and ":" in ref }
  return scopes - { "", _USER_SCOPE }


def _read_versions(repo: Path, plugins: Iterable[str]) -> dict[str, str]:
  """
  Read the current versions of plugins.

  Args:
    repo: Repository root the plugins are resolved for.
    plugins: Plugin names.

  Returns:
    The version by plugin name, empty for a plugin that is not installed or whose manifest states none.
  """
  versions = {}
  for name in sorted(plugins):
    try:
      manifest = json.loads((plugin_root(name, repo)[0] / _MANIFEST).read_text(encoding = "utf-8"))
      versions[name] = str(manifest.get(_VERSION) or "")
    # a plugin nobody can read has no version; its return is then a change like any other
    except (PluginNotFoundError, OSError, ValueError, AttributeError):
      versions[name] = ""
  return versions


def _read_map(holder: dict, *path: str) -> dict[str, str]:
  """
  Read a nested map of the state.

  Args:
    holder: The map to start from.
    path: The keys leading to the nested map.

  Returns:
    The nested map, empty when a step of the path is missing or is no map.
  """
  value: object = holder
  for key in path:
    value = value.get(key) if isinstance(value, dict) else None
  return value if isinstance(value, dict) else {}


def _load(repo: Path) -> dict[str, dict]:
  """
  Load the state.

  Args:
    repo: Repository root.

  Returns:
    The state with both of its maps, each empty when the file is absent or cannot be read as one.
  """
  try:
    stored = json.loads((repo / STATE_REL).read_text(encoding = "utf-8"))
  except (OSError, ValueError):
    stored = {}
  return { key: dict(_read_map(stored, key)) for key in (_CLEANED, _PROTOCOLS) }


def _update(repo: Path, mutate: Callable[[dict[str, dict]], object]) -> None:
  """
  Change the state under its lock, so that two processes never undo each other's change.

  Notes:
    - Blocks while another writer holds the lock.

  Args:
    repo: Repository root.
    mutate: Changes the loaded state in place.

  Raises:
    OSError: If the lock or the state file cannot be written.
  """
  lock = repo / _LOCK_REL
  lock.parent.mkdir(parents = True, exist_ok = True)
  with lock.open(_APPEND, encoding = "utf-8") as handle:
    fcntl.flock(handle, fcntl.LOCK_EX)
    state = _load(repo)
    mutate(state)
    runtime_state.atomic_write_text(repo / STATE_REL, json.dumps(state, indent = 2, sort_keys = True) + "\n")
