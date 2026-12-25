"""
Migration behind the `lazycortex-specs migrate-asset-coordinator` verb, which carries everything a repository keeps
under the expert name `spec.coordinator` over to `spec.asset-coordinator`.

The old name stands in the tracked settings, the gitignored local overlay and the user-scope settings, in the closing line that signs a
coordinator's callout, in the daemon's routine state, in the job-marker sidecar and in the expert's job bundles. When
the daemon runs from another checkout on this host, that checkout's overlay and runtime state move too. The migration
never commits.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import coordinator_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import note_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import AnsweredQuestionKey  # noqa: E402


# The expert's old and new registry names.
_OLD_EXPERT = "spec.coordinator"
_NEW_EXPERT = "spec.asset-coordinator"

# The routines renamed together with the expert they wake.
_ROUTINES = {
    "lazy-spec.coordinator-watch": "lazy-spec.asset-coordinator-watch",
    "lazy-spec.coordinator-deletes": "lazy-spec.asset-coordinator-deletes",
}

# Every exact string the rename changes, as a key or as a value: the expert, its bot address, its agent and its
# routines.
_RENAMES = {
    _OLD_EXPERT: _NEW_EXPERT,
    f"{_OLD_EXPERT}@bot.invalid": f"{_NEW_EXPERT}@bot.invalid",
    f"lazycortex-specs:lazy-{_OLD_EXPERT}": f"lazycortex-specs:lazy-{_NEW_EXPERT}",
    **_ROUTINES,
}

# The routine keys install manages; where install already registered the new routine, its values are the current
# ones.
_MANAGED_KEYS = ( "type", "watch", "path_filter", "filter", "command" )
_TYPE_KEY = "type"

# The settings layers, each read alone and written through the core verb that owns it: the tracked file, the local
# overlay beside it and the user-scope file, which has the tracked file's place under the home directory.
_SETTINGS_REL = Path(".claude") / "lazy.settings.json"
_LOCAL_REL = Path(".claude") / "lazy.settings.local.json"
_CORE_SET = "settings-set"
_TRACKED_ARGS = ( "--verbatim", )
_LOCAL_ARGS = ( "--scope", "local" )
_HOME_ARGS = ( "--home", )

# The core verb that says where this host's daemon runs, and the fields of its answer.
_CORE_RUN_HERE = "daemon-run-here"
_RUN_HERE_STATE = "state"
_RUN_HERE_PATH = "path"
_OTHER_CHECKOUT = "not-this-checkout"

# The daemon's state file, and its maps keyed by routine name.
_STATE_REL = Path(".runtime") / "state.json"
_LAST_RUN = "last_run"
_GIT_WATCH = "git_watch"
_ROUTINE_MAPS = ( _LAST_RUN, _GIT_WATCH )

# The fields of a git watch entry: the last commit read, and the commit a watch that had read nothing began at.
_LAST_SEEN = "last_seen_sha"
_FIRST_SEEN = "first_seen_sha"

# The job store, a bundle's config file, the marker of a claimed job and the markers of a finished one.
_JOBS_REL = Path(".experts") / ".jobs"
_CONFIG_FILE = "config.json"
_CLAIMED = "PID"
_FINISHED = ( "DONE", "DEAD", "CANCELLED" )

# Why a running job refuses the run.
_RUNNING_REASON = "is running; let the daemon finish or cancel it, then run the migration again"

# The closing line that signs a coordinator's callout, as it was and as it is.
_OLD_SIGNATURE = f"> — {_OLD_EXPERT}"
_NEW_SIGNATURE = f"> — {_NEW_EXPERT}"
_QUOTE = ">"
_MD_SUFFIX = ".md"

# The result keys, read by the migration step and the tests.
_SETTINGS_KEY = "settings"
_DOCUMENTS_KEY = "documents"
_RUNTIME_KEY = "runtime"
_DAEMON_KEY = "daemon"

_ENCODING = "utf-8"

# How a subprocess's undecodable output bytes are read: replaced, so odd output never raises.
_DECODE_ERRORS = "replace"

# The exit code of a failed run, told apart from both `--check` answers.
_EXIT_FAILED = 2

# The seconds a core call may run before it counts as failed.
_CORE_TIMEOUT_S = 120


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Carry a repository's settings, documents, runtime state and jobs over to the expert name `spec.asset-coordinator`.

  Guarantees:
    - Outside the daemon's records of a renamed routine, only a key or a string value that equals an old name as a
      whole changes; everything else, and the order of keys and lists, stays as read.
    - Where both the old and the new key stand in the settings or the job-marker sidecar, one entry remains under the
      new key: the old entry's content, except that a routine takes the keys install manages from the new entry.
    - The daemon's routine state follows its own rule: where a renamed routine has a record under both names, one
      record stands for both its last run and its watch. A record whose watch began reading afresh at or after the
      place the other had reached yields to the other; otherwise the record run last stands. Where the standing
      record has no entry of one kind, the other record's entry is kept. The mark of a watch that began reading
      afresh is dropped from the renamed watch.
    - A claimed and unfinished job of the expert, or a job id present under both names, refuses the run before
      anything is written; when the daemon claims a job during the run, the jobs already moved return to their place.
    - The tracked settings and the documents of the daemon's own checkout are never written.
    - An absent local overlay and an absent user-scope settings file are never created, and a repository that is the
      home directory has its one settings file handled once.
    - A dry run writes nothing, and a second run changes nothing.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    A mapping with `settings`, the settings files changed, `documents`, the documents re-signed, `runtime`, the
    checkouts where something recorded under an old name goes on under the new one, and `daemon`, core's verdict on
    where this host's daemon runs. A checkout whose old records the new ones merely replace is not listed in
    `runtime`, though its state is rewritten.

  Raises:
    RuntimeError: When a job stands in the way, the core CLI cannot be resolved or started, or a core call fails.
    FileNotFoundError: When no tracked settings file exists at or above `repo`.
    ValueError: When a settings or state file is malformed, or a document to re-sign is not UTF-8 text.
    OSError: When a file cannot be read, written or moved.
    spec_paths.VaultRootError: When the spec content root cannot be resolved.
  """

  # Contract:
  # Outside the daemon's records of a renamed routine, only a key or a string value that equals an old name as a
  # whole changes. Every other key and value, and the order of keys and lists, stays as read.

  # Contract:
  # A claimed and unfinished job of the expert, or a job id present under both names, MUST refuse the run before
  # anything is written. A job the daemon claims during the run MUST stay where its session writes, and the jobs
  # already moved return to their place.

  # Contract:
  # The tracked settings and the documents of the daemon's own checkout MUST never be written: a tracked write
  # dirties the daemon's tree and halts it, and both reach it through git.

  # Contract:
  # An absent local overlay and an absent user-scope settings file MUST never be created. When the repository root is
  # the home directory, the tracked file and the user-scope file are one file, handled once as the tracked layer.

  # Contract:
  # A dry run MUST write nothing and a second run MUST change nothing; a migration step's `applies_when` predicate
  # and its rerun rely on that.

  # Contract:
  # Where a renamed routine has a record under both names in the daemon's state, one record stands for both its last
  # run and its watch: a record whose watch began reading afresh at or after the place the other had reached yields
  # to the other, otherwise the record run last stands. Where the standing record has no entry of one kind, the
  # other's entry is kept, and the mark of a watch that began reading afresh is dropped. `runtime` lists only the
  # checkouts where something recorded under an old name goes on under the new one.

  # the settings root, and the other checkout the daemon may run from
  settings_root = spec_paths.require_settings_root(repo)
  daemon_state, daemon_root = _find_daemon_checkout(settings_root)
  checkouts = [ settings_root ] if daemon_root is None else [ settings_root, daemon_root ]

  # everything is worked out before the first write, so a malformed settings or state file stops the run with nothing
  # changed
  layers: list[tuple[Path, Path, tuple[str, ...]]] = [ ( settings_root, _SETTINGS_REL, _TRACKED_ARGS ) ]
  layers += [ ( root, _LOCAL_REL, _LOCAL_ARGS ) for root in checkouts ]
  if (home := Path.home()).resolve() != settings_root.resolve():
    layers.append(( home, _SETTINGS_REL, _HOME_ARGS ))
  sections = [ ( root, rel, args, _find_changed_sections(root / rel) ) for root, rel, args in layers ]
  documents = _find_signed_documents(settings_root)
  stores = [ ( root, _find_changed_stores(root) ) for root in checkouts ]
  result = {
      _SETTINGS_KEY: [
          rel.as_posix() if root == settings_root else (root / rel).as_posix()
          for root, rel, _args, changed in sections if changed
      ],
      _DOCUMENTS_KEY: sorted(doc.relative_to(settings_root).as_posix() for doc, _text in documents),
      _RUNTIME_KEY: [ str(root) for root, ( _changed, moved ) in stores if moved or _old_jobs_dir(root).is_dir() ],
      _DAEMON_KEY: daemon_state,
  }

  # a dry run stops at the report
  if dry_run:
    return result

  # a job in the way is refused in every checkout before the first write in any
  for root in checkouts:
    _require_movable_jobs(root)

  # the jobs go first: the daemon can still claim one, and then the moved ones return with nothing else written
  _move_jobs(checkouts)
  for doc, text in documents:
    spec_paths.write_text_atomic(doc, text)
  for root, _rel, args, changed in sections:
    for section, value in changed:
      cwd = settings_root if args == _HOME_ARGS else root
      _call_core(cwd, _CORE_SET, section, *args, payload = json.dumps(value))

  # limit: the daemon may rewrite these files between the read above and the write here, since no lock spans both;
  # the upgrade is a lock the daemon loop and this migration share
  for _root, ( rewritten, _moved ) in stores:
    for path, content in rewritten:
      spec_paths.write_text_atomic(path, json.dumps(content, indent = 2) + "\n")
  return result


def _find_daemon_checkout(settings_root: Path) -> tuple[str, Path | None]:
  """
  Find the other checkout on this host the repository's daemon runs from.

  Args:
    settings_root: The repository root holding the tracked settings.

  Returns:
    Core's verdict on the `daemon.run_here` gate, and the checkout it names when that is another existing directory
    on this host; None otherwise.

  Raises:
    RuntimeError: When the core call fails or answers no JSON object.
  """
  # waiver: argument vocabulary of core's own verb, used by this one call
  stdout = _call_core(settings_root, _CORE_RUN_HERE, "check", "--json")
  try:
    answer = json.loads(stdout)
    state, path = answer[_RUN_HERE_STATE], answer[_RUN_HERE_PATH]
  except (ValueError, KeyError, TypeError) as error:
    raise RuntimeError(f"{_CORE_RUN_HERE} answered no verdict: {stdout.strip()[:240]}") from error

  # only a verdict naming another checkout here, one that exists, gives a second place to migrate
  if state == _OTHER_CHECKOUT and (root := Path(path).expanduser().resolve()).is_dir():
    return state, root
  return state, None


def _find_changed_sections(path: Path) -> list[tuple[str, object]]:
  """
  Work out the sections of one settings layer the rename changes.

  Args:
    path: The settings file; an absent one changes nothing.

  Returns:
    Each changed section's name with its rewritten value, in file order.

  Raises:
    ValueError: When the file is not one JSON object.
  """
  # guard: an absent overlay carries no name and is never created
  if not path.is_file():
    return []

  # only an object-valued section can be written back through the core verb
  return [
      ( section, rewritten ) for section, value in spec_paths.read_settings(path).items()
      if isinstance(value, dict) and (rewritten := _rename(value)) != value
  ]


# waiver: `value` is any node of operator-edited JSON; the body narrows it and hands anything else back as read
def _rename(value: object) -> object:
  """
  Return a JSON node with every old name in it, key or string value, replaced by the new one.

  Args:
    value: One node of parsed JSON.

  Returns:
    The rewritten node, a renamed key standing where the old one stood.
  """
  # an object keeps its order; an entry already under a new name is folded into the old one's place
  if isinstance(value, dict):
    taken = { _RENAMES[key] for key in value if key in _RENAMES }
    return {
        _RENAMES.get(key, key): _merge_entry(key, _rename(item), _rename(value[_RENAMES[key]]))
        if key in _RENAMES and _RENAMES[key] in value else _rename(item)
        for key, item in value.items() if key not in taken
    }

  # a list keeps its order; only a string equal to an old name changes
  if isinstance(value, list):
    return [ _rename(item) for item in value ]
  return _RENAMES.get(value, value) if isinstance(value, str) else value


# waiver: `old` and `new` are any nodes of operator-edited JSON; the body narrows them
def _merge_entry(key: str, old: object, new: object) -> object:
  """
  Join the entry recorded under an old name with the one install already seeded under the new name.

  Args:
    key: The old name both entries belong to.
    old: The entry under the old name, already rewritten.
    new: The entry under the new name.

  Returns:
    The one entry to keep.
  """

  # Domain(spec.config):
  # # A renamed entry keeps the operator's settings
  # After an update the installer may already have added a fresh default entry under the new name, while the entry
  # the operator has tuned still stands under the old one. The tuned entry is the one that survives. A routine is
  # the exception for the settings the plugin itself manages, such as what it watches and what it runs: those come
  # from the fresh entry, while its schedule and every other setting stay the operator's. A routine whose kind
  # changed cannot be joined with the old one, so the fresh entry replaces it.

  # anything but two routine objects: the operator's entry stands
  if key not in _ROUTINES or not isinstance(old, dict) or not isinstance(new, dict):
    return old

  # a routine of another kind shares no shape with the new one
  if old.get(_TYPE_KEY) != new.get(_TYPE_KEY):
    return new
  return { **old, **{ name: new[name] for name in _MANAGED_KEYS if name in new } }


def _find_signed_documents(settings_root: Path) -> list[tuple[Path, str]]:
  """
  Work out the documents under the spec content root that carry the old signature.

  Args:
    settings_root: The settings root.

  Returns:
    Each document to rewrite with its new text.

  Raises:
    OSError: When a document cannot be read.
    ValueError: When a document naming the expert is not UTF-8 text.
    spec_paths.VaultRootError: When the content root cannot be resolved.
  """
  found: list[tuple[Path, str]] = []

  # every markdown file under the content root, in a stable order
  for dirpath, dirnames, filenames in os.walk(spec_paths.spec_content_root(settings_root)):
    dirnames.sort()
    for name in sorted(filenames):
      doc = Path(dirpath) / name

      # guard: only a markdown file that names the expert at all can be signed by it
      if not name.endswith(_MD_SUFFIX) or _OLD_EXPERT.encode() not in doc.read_bytes():
        continue

      # a document whose text changes is queued for writing
      text = spec_paths.read_text(doc)
      if (new_text := _sign_anew(text)) != text:
        found.append(( doc, new_text ))
  return found


def _sign_anew(text: str) -> str:
  """
  Replace the old signature line of a document's callouts with the new one.

  A recorded answer to a re-signed question is recorded anew for the new text, so the same answer never wakes the
  coordinator a second time.

  Args:
    text: The document's text, lines ended by `\\n`.

  Returns:
    The text with every signature outside a code fence replaced.
  """
  lines = spec_frontmatter.split_lines(text, keepends = True)
  fenced = spec_frontmatter.fenced_lines(lines)
  signed = [
      line.replace(_OLD_SIGNATURE, _NEW_SIGNATURE) if not inside and line.strip() == _OLD_SIGNATURE else line
      for line, inside in zip(lines, fenced, strict = True)
  ]
  new_text = "".join(signed)

  # the recorded answer, if any, names the question by the digest of its old text
  stamp = spec_frontmatter.parse(text)[0].get(AnsweredQuestionKey.FINGERPRINT)
  for start, line in enumerate(lines):
    # guard: only a question's head opens a block an answer is recorded for
    if stamp is None or not note_ops.QUESTION_HEAD_RE.match(line.strip()):
      continue

    # the block runs to the end of the quote or to the next callout
    end = start + 1
    while end < len(lines) and lines[end].strip().startswith(_QUOTE) \
        and not note_ops.ANY_CALLOUT_HEAD_RE.match(lines[end].strip()):
      end += 1
    if coordinator_dispatch.compute_answer_fingerprint(_join_block(lines[start:end])) == stamp:
      fresh = coordinator_dispatch.compute_answer_fingerprint(_join_block(signed[start:end]))
      return note_ops.set_fm_scalar(new_text, AnsweredQuestionKey.FINGERPRINT, fresh)
  return new_text


def _join_block(lines: list[str]) -> str:
  """
  Join a callout's lines the way the coordinator's worker reads them.

  Args:
    lines: The callout's lines, endings kept.

  Returns:
    The callout's text without a trailing line break.
  """
  return "".join(lines).removesuffix("\n")


def _find_changed_stores(root: Path) -> tuple[list[tuple[Path, object]], bool]:
  """
  Work out the runtime state files of one checkout the rename changes.

  Args:
    root: The checkout.

  Returns:
    Each changed file with its new content, and whether anything recorded under an old name goes on under the new
    one; False when all that is left are old entries the new ones replace.

  Raises:
    ValueError: When a state file is not one JSON object.
  """
  changed: list[tuple[Path, object]] = []
  carried = False

  # the daemon's own state: a renamed routine keeps the commit it has read up to and the items it still owes
  if state := _read_store(root / _STATE_REL):
    renamed, carried = _rename_routines(root, state)
    if renamed != state:
      changed.append(( root / _STATE_REL, renamed ))

  # the marker of a coordinator job in flight names the directory its bundle lies in
  sidecar = spec_job_markers.sidecar_path(root)
  if (markers := _read_store(sidecar)) and (moved := _rename(markers)) != markers:
    changed.append(( sidecar, moved ))
    carried = True
  return changed, carried


def _rename_routines(root: Path, state: dict) -> tuple[dict, bool]:
  """
  Move the daemon's routine entries from the old routine names to the new ones.

  Args:
    root: The checkout the state belongs to.
    state: The daemon's state.

  Returns:
    The state with no entry under an old name, and whether any old entry went on under the new name.
  """
  maps = { key: dict(state[key]) for key in _ROUTINE_MAPS if isinstance(state.get(key), dict) }
  carried = False

  # one name wins for both maps, so a routine's last run and its place in the history stay from one record
  for old, new in _ROUTINES.items():
    # guard: a routine that left nothing under its old name has nothing to move
    if not any(old in entries for entries in maps.values()):
      continue
    old_wins = _is_old_standing(root, maps, old, new)
    for key, entries in maps.items():
      # guard: a map without the old name keeps what it holds
      if old not in entries:
        continue
      entry = entries.pop(old)
      if old_wins or new not in entries:
        entries[new] = entry
        carried = True

    # the mark of a watch that began reading afresh has served its one purpose
    watch = maps.get(_GIT_WATCH, {}).get(new)
    if isinstance(watch, dict):
      maps[_GIT_WATCH][new] = { name: value for name, value in watch.items() if name != _FIRST_SEEN }
  return { **state, **maps }, carried


def _is_old_standing(root: Path, maps: dict[str, dict], old: str, new: str) -> bool:
  """
  Decide whether a renamed routine goes on from its old record.

  Args:
    root: The checkout the records belong to.
    maps: The daemon's routine maps, by map name.
    old: The routine's old name.
    new: The routine's new name.

  Returns:
    True when the old record stands, False when the new one does.
  """

  # Domain(spec.lifecycle):
  # # A renamed watch loses no commit
  # A watch remembers the last commit it has read and the items it still has to retry. After a rename a record may
  # stand under both names. A watch that starts with no record reads nothing: it takes the newest commit as its place
  # and notes that it began there. When one record began that way at or after the place the other had reached, the
  # commits between the two places were read by nobody, so the other record stands, together with the items it still
  # owes. In every other case both records come from real reading, and the one updated last stands.

  watches = maps.get(_GIT_WATCH, {})
  old_watch, new_watch = (
      entry if isinstance(entry, dict) else {} for entry in ( watches.get(old), watches.get(new) )
  )

  # a record that began afresh past the other's place yields to it, whichever name it stands under
  if _is_ancestor(root, old_watch.get(_LAST_SEEN), new_watch.get(_FIRST_SEEN)):
    return True
  if _is_ancestor(root, new_watch.get(_LAST_SEEN), old_watch.get(_FIRST_SEEN)):
    return False

  # neither began afresh past the other: the record updated last stands
  runs = maps.get(_LAST_RUN, {})
  return _parse_run_time(runs.get(old)) > _parse_run_time(runs.get(new))


def _parse_run_time(stamp: str | float | None) -> float:
  """
  Read a recorded run time so that two of them compare.

  Args:
    stamp: The recorded time, or None when the routine has no record.

  Returns:
    The time in seconds; minus infinity for a record that holds no number.
  """
  return float(stamp) if isinstance(stamp, ( int, float )) else -math.inf


def _is_ancestor(root: Path, earlier: str | None, later: str | None) -> bool:
  """
  Tell whether one commit is reachable from another.

  Args:
    root: The checkout whose history is read.
    earlier: The commit looked for, None when there is none.
    later: The commit the search starts at, None when there is none.

  Returns:
    True when `earlier` is `later` or an ancestor of it; False otherwise, when either is missing, and when git cannot
    tell.
  """
  # guard: a place that was never recorded precedes nothing
  if not isinstance(earlier, str) or not isinstance(later, str):
    return False

  # a commit this checkout no longer holds, or a git that cannot run, proves nothing
  try:
    return subprocess.run(
        [ "git", "merge-base", "--is-ancestor", earlier, later ],
        cwd = str(root), capture_output = True, check = False,
    ).returncode == 0
  except OSError:
    return False


def _read_store(path: Path) -> dict:
  """
  Read one runtime state file.

  Args:
    path: The JSON file.

  Returns:
    The stored object; empty when the file is absent.

  Raises:
    ValueError: When the file is not one JSON object.
  """
  # guard: a checkout the daemon never ran in holds no state
  if not path.is_file():
    return {}

  # a file that cannot be judged stops the run instead of being written over
  try:
    stored = json.loads(path.read_text(encoding = _ENCODING))
  except ValueError as error:
    raise ValueError(f"{path}: not valid JSON: {error}") from error
  if not isinstance(stored, dict):
    raise ValueError(f"{path}: not a JSON object")
  return stored


def _old_jobs_dir(root: Path) -> Path:
  """
  Return the directory holding the expert's job bundles under its old name.

  Args:
    root: The checkout.

  Returns:
    The directory's path, whether or not it exists.
  """
  return root / _JOBS_REL / _OLD_EXPERT


def _is_running(job: Path) -> bool:
  """
  Tell whether a job is claimed and unfinished.

  Args:
    job: The job bundle.

  Returns:
    True when a session may still be writing into the bundle.
  """
  return (job / _CLAIMED).exists() and not any((job / marker).exists() for marker in _FINISHED)


def _require_movable_jobs(root: Path) -> None:
  """
  Refuse to go on while a job of the expert cannot be moved.

  Args:
    root: The checkout whose job store is checked.

  Raises:
    RuntimeError: When a job is claimed and unfinished, or its id is taken under the new name.
  """
  # guard: no job was ever queued under the old name
  if not (old := _old_jobs_dir(root)).is_dir():
    return

  # a running session writes into its bundle by path, so a bundle is moved only before the claim or after the end
  for job in sorted(old.iterdir()):
    if _is_running(job):
      raise RuntimeError(f"{job} {_RUNNING_REASON}")
    if (root / _JOBS_REL / _NEW_EXPERT / job.name).exists():
      raise RuntimeError(f"{job} cannot move: {_NEW_EXPERT} already holds a job of that id")


def _move_jobs(checkouts: list[Path]) -> None:
  """
  Move the expert's job bundles under its new name, in every checkout or in none.

  Args:
    checkouts: The checkouts whose job stores are moved.

  Raises:
    RuntimeError: When the daemon claimed a job during the move.
    OSError: When a bundle cannot be written or moved.
  """
  # each moved bundle with its former place and the config it had there, so the move can be undone
  moved: list[tuple[Path, Path, str | None]] = []
  try:
    for root in checkouts:
      # guard: no job was ever queued under the old name
      if not (old := _old_jobs_dir(root)).is_dir():
        continue
      new = root / _JOBS_REL / _NEW_EXPERT
      new.mkdir(exist_ok = True)

      # limit: the claim is looked for right after the rename, but a daemon that claims the bundle at its new place
      # before the config is rewritten still reads the old agent; the upgrade is a lock shared with the daemon loop
      for job in sorted(old.iterdir()):
        target = new / job.name
        job.rename(target)
        moved.append(( target, job, None ))
        if _is_running(target):
          raise RuntimeError(f"{job} {_RUNNING_REASON}")
        moved[-1] = ( target, job, _rename_config(target / _CONFIG_FILE) )
  except (OSError, RuntimeError):
    _return_jobs(moved)
    raise

  # a job queued under the old name meanwhile keeps its directory, and the next check reports it as work left
  for root in checkouts:
    if (old := _old_jobs_dir(root)).is_dir() and not any(old.iterdir()):
      old.rmdir()


def _rename_config(config: Path) -> str | None:
  """
  Write the new names into a queued bundle's config, which names its agent and its git author itself.

  Args:
    config: The bundle's config file.

  Returns:
    The text the config had before; None when it was left as it is.

  Raises:
    OSError: When the config cannot be read or written.
  """
  # a config that does not parse has no name to change, and its job fails under either name
  try:
    stored = _read_store(config)
  except ValueError:
    return None

  # guard: a config without an old name stays as it is
  if (renamed := _rename(stored)) == stored:
    return None
  before = config.read_text(encoding = _ENCODING)
  spec_paths.write_text_atomic(config, json.dumps(renamed, indent = 2))
  return before


def _return_jobs(moved: list[tuple[Path, Path, str | None]]) -> None:
  """
  Put moved job bundles back under the old name.

  Args:
    moved: Each bundle's present place, its former place and the config text to restore, None when it never changed.

  Raises:
    OSError: When a bundle cannot be written or moved.
  """
  # the last bundle moved is the one a session may be writing into, so it returns first
  for position, ( target, job, config ) in enumerate(reversed(moved)):
    # guard: a bundle claimed at its new place stays there, where its own session writes
    if position and _is_running(target):
      continue
    target.rename(job)
    if config is not None:
      spec_paths.write_text_atomic(job / _CONFIG_FILE, config)


def _call_core(root: Path, verb: str, *args: str, payload: str | None = None) -> str:
  """
  Run one verb of the core CLI against a checkout.

  Args:
    root: The checkout the verb acts on.
    verb: The core verb.
    *args: The verb's arguments.
    payload: The text handed to the verb on standard input; None hands nothing.

  Returns:
    What the verb printed on standard output.

  Raises:
    RuntimeError: When the core CLI cannot be resolved or started, runs past its time limit, or exits non-zero.
  """
  # a spawn the system refuses, or a call that runs past its time limit, is a failed core call like any other
  try:
    res = subprocess.run(
        [ sys.executable, str(spec_paths.resolve_core_cli(root)), verb, *args, "--cwd", str(root) ],
        input = payload or "", cwd = str(root), capture_output = True, text = True, check = False,
        encoding = _ENCODING, errors = _DECODE_ERRORS, timeout = _CORE_TIMEOUT_S,
    )
  except subprocess.TimeoutExpired as error:
    raise RuntimeError(f"{verb} timed out after {_CORE_TIMEOUT_S}s") from error
  except (OSError, ValueError) as error:
    raise RuntimeError(f"{verb} could not run: {error}") from error

  # guard: a failed core call stops the run
  if res.returncode != 0:
    raise RuntimeError(f"{verb} {' '.join(args)} failed: exit={res.returncode} stderr={res.stderr.strip()[:240]} "
                       f"stdout={res.stdout.strip()[:240]}")
  return res.stdout


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when anything is left to migrate, 1 when nothing is.
    - Any failure of the migration exits 2 under every flag and prints no result, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--check` reports
      without writing and answers through the exit code whether anything is left to migrate, `--cwd` names a
      directory inside the repository (falling back to the `LAZY_REPO_ROOT` environment variable, then the process
      working directory); the run works in the nearest directory at or above it, within its checkout, that holds
      `.claude/lazy.settings.json`, else the checkout's root.

  Returns:
    Exit code: with `--check`, 0 when pending work remains and 1 when none does; 0 otherwise; 2 when the migration
    failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when anything is left to migrate, 1 when nothing is. Any
  # failure of the migration MUST exit 2 under every flag and print no result, so a migration step's `applies_when`
  # predicate never reads a failure as an answer.

  # the verb's flags: two ways to run without writing, and the repository root
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-asset-coordinator")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a check runs dry; any failure exits 2, so no flag ever reads a failure as an answer
  try:
    result = migrate(spec_locator.query_settings_root(args.cwd), dry_run = args.dry_run or args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"migrate-asset-coordinator: {error}\n")
    return _EXIT_FAILED
  # a refused content root is a `BaseException` the broad catch above lets through; it fails the run the same way
  except spec_paths.VaultRootError as error:
    sys.stderr.write(f"migrate-asset-coordinator: {error}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result, ensure_ascii = False))

  # only a check answers through its exit code
  if args.check:
    return 0 if any(result[key] for key in ( _SETTINGS_KEY, _DOCUMENTS_KEY, _RUNTIME_KEY )) else 1
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
