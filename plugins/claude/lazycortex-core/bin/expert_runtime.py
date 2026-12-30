"""
Public helpers for dispatching and collecting jobs in the expert runtime.

Owns the on-disk layout of `<repo>/.experts/.jobs/<expert>/<job_id>/` — the
per-job bundle the pump consumes. Every state-mutating operation in this
module is the atomic primitive a caller in another plugin reaches for via
the `lazycortex-core` CLI (`dispatch-job`, `collect-job`, `lookup-expert`,
`consume-job`) — never via direct Python import.
"""
from __future__ import annotations

from typing import TypedDict

import fcntl
import json
import os
import signal
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import job_parallel  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from job_response import (  # pylint: disable=import-error
  classify_response, is_job_bundle, outcome_tokens, read_response,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section, resolve_agent_model_tier  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_install_phases import ensure_self_ignoring_dir  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_env import bind_routine, resolve_expert_provider  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from model_limits import validate as validate_model_limits  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import guideline_pieces  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import memory_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from seeded_value import check_seeded  # pylint: disable=import-error

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  BOT_EMAIL_DOMAIN, DEFAULT_TIMEOUT_SEC, JOBS_BASE, PUMP_ROUTINE, ROUTINE_PROTOCOLS_ENV, ROUTINE_PROTOCOLS_SEP,
  EnvVar, HookName, IncidentActor, IncidentKey, IncidentKind, IncidentPhase, IncidentResolution, IncidentSeverity,
  JobCollectKey, JobConfigKey,
  JobErrorCategory, JobFile, JobInputKey, JobInputKind,
  JobIODir, JobMarker, JobRequestKey, JobResponseKey, JobStatus,
  RepoDir, RoutineKey, RuntimeFile, SettingsFile, SettingsKey, WorkspaceMode,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import NotRequired

  from collections.abc import Iterator, Sequence


# Grace between SIGTERM and SIGKILL when cancel_job tears down a claimed job's processes.
_CANCEL_KILL_GRACE_SEC = 5.0
# Wall-clock cap for the pgrep child-enumeration subprocess in _stop_claimant.
_PGREP_TIMEOUT_SEC = 10
# Poll interval while waiting out the SIGTERM grace window in _kill_group.
_KILL_POLL_SEC = 0.1
# The key of a manifest entry that names its path — the same key a request and a response entry carry.
_ENTRY_PATH = "path"
# Incident-key prefix of a job's incident, followed by `<expert>/<job_id>`.
_JOB_INCIDENT_PREFIX = "job:"
# Incident-key prefix of an expert's dispatch that resolved no model, followed by the expert.
_UNPINNED_PREFIX = "unpinned:"
# Incident-key prefix of an expert queue folder that cannot be listed, followed by the expert.
_QUEUE_INCIDENT_PREFIX = "queue:"
# Cause of the incident an expert queue folder that cannot be listed opens.
_QUEUE_UNLISTABLE_CAUSE = "queue_unlistable"
# Incident-key prefix of an expert whose `timeout_sec` is malformed, followed by the expert.
_EXPERT_TIMEOUT_PREFIX = "expert-timeout:"
# Cause of the incident an expert's malformed `timeout_sec` opens.
_EXPERT_TIMEOUT_CAUSE = "expert_timeout_invalid"
# Incident-key prefix of a routine whose `timeout_sec` is malformed, followed by the routine.
_ROUTINE_TIMEOUT_PREFIX = "routine-timeout:"
# Cause of the incident a routine's malformed `timeout_sec` opens.
_ROUTINE_TIMEOUT_CAUSE = "routine_timeout_invalid"


class _RoutineDefaults(TypedDict):
  """
  Shape of a built-in routine's default config block.

  Mirrors the keyword surface of `register_routine`; `ignore_halt` and
  `hooks_enabled` are optional because only some built-in routines declare them.
  """
  # The routine's registry name.
  name: str
  # The argv the daemon runs for each tick of the routine.
  command: list[str]
  # Seconds between two runs of the routine.
  interval_sec: int
  # Wall-clock cap, in seconds, on one run.
  timeout_sec: int
  # Ascending execution order among routines due on the same tick; lower runs earlier.
  priority: int
  # Whether the routine runs even while the daemon is halted or the tree is dirty.
  ignore_halt: NotRequired[bool]
  # Short names of the lazycortex hooks allowed to run inside what the routine spawns.
  hooks_enabled: NotRequired[list[str]]

# tier aliases the model-router recognizes; an agent_models value outside this
# set (including the "default" sentinel and unknown strings) means "no pin"
_MODEL_TIERS = frozenset({ "haiku", "sonnet", "opus", "fable" })

# Built-in routines the runtime cannot work without; only uninstalling the plugin removes them.
PROTECTED_ROUTINES = { PUMP_ROUTINE, "lazy-runtime.doctor" }

# Default config of the expert pump, the routine that spawns one queued expert job per tick.
DEFAULT_EXPERT_PUMP: _RoutineDefaults = {
  "name":         PUMP_ROUTINE,
  "command":      [ "lazycortex-core", "expert-pump-once" ],
  "interval_sec": 5,
  # pump processes at most one Claude spawn per invocation; this is the default
  # session limit of every expert without a `timeout_sec` of its own, enforced by
  # the pump on the session. The daemon waits for the pump by the longest session
  # limit plus 60 s. Subsequent jobs land on subsequent pump ticks.
  "timeout_sec":  1800,
  # slow Claude spawns — runs last in each tick
  "priority":     100,

  # Decision: the secret scan runs in expert spawns, the rest of the hooks do not — the
  # hermetic default exists because `check-public` and `git-guard` cost tens of seconds per
  # tool call, but a secret an autonomous expert commits has nobody watching for it.

  "hooks_enabled": [ HookName.SECRETS_GUARD ],
}

# Hourly trigger for the autonomous doctor: scans for DEAD job dirs OR a
# halt-block ≥ 1h old, and dispatches a `runtime.doctor` expert job
# when something needs attention. The Python tick is intentionally dumb —
# all reasoning (revert vs commit vs permanent-fail) belongs to the agent.
DEFAULT_DOCTOR_TICK: _RoutineDefaults = {
  "name":         "lazy-runtime.doctor",
  "command":      [ "lazycortex-core", "doctor-tick" ],
  "interval_sec": 3600,
  "timeout_sec":  60,
  # fast, runs before pump
  "priority":     30,
  # MUST run during halt — exists to fix stuck state
  "ignore_halt":  True,
}

# Five-minute index healer: restores a `.git/index` displaced by a cloud-sync conflict
# resolution (the newest `index (…conflicted copy…)` wins) and removes the copy litter.
# Cheap — one glob of the git dir on the quiet path — and it MUST run during halt, since a
# displaced index is exactly the kind of stuck state a halt tends to accompany.
DEFAULT_INDEX_GUARD: _RoutineDefaults = {
  "name":         "lazy-core.index-guard",
  "command":      [ "lazycortex-core", "index-guard" ],
  "interval_sec": 300,
  "timeout_sec":  30,
  # fast, runs before doctor and pump
  "priority":     20,
  "ignore_halt":  True,
}

# Daily runtime sweep: removes job bundles past their retention window, job bundles sitting in the
# queue root outside any expert folder, and ownerless `.runtime/` files, and opens an error-ledger
# incident for a queued job nobody claimed. Pure file work with no Claude spawn, so it runs after
# the doctor tick and before the pump.
DEFAULT_RUNTIME_GC: _RoutineDefaults = {
  "name":         "lazy-core.runtime-gc",
  "command":      [ "lazycortex-core", "runtime-gc" ],
  "interval_sec": 86400,
  "timeout_sec":  300,
  # after the doctor tick, before the pump
  "priority":     40,
}

# Weekly LLM-tier sanitizer (state-sanitizers-design's second tier): dispatches one
# `core.autocheckup` expert job that runs the domain doctors and applies only its
# mechanically-derivable whitelist. Typed (`schedule` + `expert`) shape, which the legacy
# `_RoutineDefaults` TypedDict cannot express; `repo` resolves against the job's own cwd —
# the pump spawns every job inside the repository it serves.
DEFAULT_AUTOCHECKUP_NAME = "lazy-core.autocheckup"

# The routine key and the expert it dispatches are two different registries, so they carry two
# different canonical shapes (`lazy-core.hygiene` § Naming): the routine belongs to this plugin and
# wears its namespace, the expert key names a domain and a role and never does.
DEFAULT_AUTOCHECKUP_EXPERT = "core.autocheckup"
DEFAULT_AUTOCHECKUP_CFG: dict = {
  "type":    "schedule",
  "cron":    "0 6 * * 1",
  "expert":  DEFAULT_AUTOCHECKUP_EXPERT,
  "request": { "repo": "." },
}

# The weekly upkeep of the expert memory: a script that queues a cleaning job only for an expert whose notes have a
# reason for one. It runs an hour before the autocheckup.
DEFAULT_MEMORY_CLEANUP_NAME = "lazy-memory.cleanup"
DEFAULT_MEMORY_CLEANUP_CFG: dict = {
  "type":        "schedule",
  "cron":        "0 5 * * 1",
  "command":     [ "lazycortex-core", "memory-cleanup" ],
  "timeout_sec": 300,
}


class SessionTimeoutConfigError(ValueError):
  """
  Configuration error for an expert session time limit that is not a positive whole number of seconds.

  Reports a malformed per-expert `timeout_sec` to the caller that resolves or dispatches against it, so a bad value
  is refused rather than replaced by the routine or default limit.
  """
  pass


def job_dir(repo: Path, expert: str, job_id: str) -> Path:
  """
  Return the canonical job-bundle directory for a single dispatched job.

  Args:
    repo: Absolute path to the repository root that owns the job queue.
    expert: Expert name as registered in `lazy.settings.json[experts]`.
    job_id: Caller-computed or auto-generated identifier of the job.

  Returns:
    Path to `<repo>/.experts/.jobs/<expert>/<job_id>/`.
  """
  return Path(repo) / JOBS_BASE / expert / job_id


def parse_routine_protocols_env(env_value: str | None) -> list[str]:
  """
  Parse the env-var value that `routine_types.build_protocols_env` produces back into a list.

  Args:
    env_value: Raw value of the `ROUTINE_PROTOCOLS_ENV` env var, or None.

  Returns:
    The list of protocol IDs encoded in the env var, or an empty list when the
    value is empty or unset.
  """
  # guard: env var is empty or unset — nothing to parse
  if not env_value:
    return []
  return [ entry for entry in env_value.split(ROUTINE_PROTOCOLS_SEP) if entry ]


def _with_routine_protocols(protocols: list[str] | None) -> list[str]:
  """
  Union the dispatching routine's protocols with the caller-supplied list.

  A `command:`-shape routine hands its declared protocols to the subprocess only through the
  `LAZYCORTEX_ROUTINE_PROTOCOLS` environment variable, so a dispatcher that never reads that
  variable would otherwise queue jobs without them. Folding the variable in here makes delivery a
  property of the runtime rather than a convention each plugin's dispatcher has to honour, and a
  caller's own protocols are added to the routine's rather than replacing them.

  Args:
    protocols: Protocol references the caller passed to `dispatch_job`.

  Returns:
    Routine-declared references first, then caller-supplied ones, deduplicated with order preserved.
  """
  # env first so the routine's own protocols lead the list a plugin dispatcher extends
  merged: list[str] = []
  for ref in [ *parse_routine_protocols_env(os.environ.get(ROUTINE_PROTOCOLS_ENV)), *(protocols or []) ]:
    if ref not in merged:
      merged.append(ref)
  return merged


# waiver: `object` is the honest type here — the list arrives from a caller's JSON and its shape is what this
# function checks
def _parse_protocol_links(protocols: object, *, inherit: bool) -> list[dict]:
  """
  Build the protocol links of a job from the caller's list and the dispatching routine's own protocols.

  Args:
    protocols: The caller's protocols, each a reference string or a `{"ref": "<reference>", "embed": <bool>}`
      object, or `None` for none.
    inherit: Whether the dispatching routine's own protocols lead the list.

  Returns:
    One link per distinct reference, the routine's own first and the caller's after them, each carrying the
    `embed` mark only when the caller set it.

  Raises:
    ValueError: If `protocols` is not a list, an entry is neither a string nor an object with a string `ref`, or an
      `embed` mark is not a boolean.
  """
  # guard: a bare string would otherwise be read one character per reference
  if protocols is not None and not isinstance(protocols, ( list, tuple )):
    raise ValueError(f"protocols must be a list of references, got {protocols!r}")

  # the routine's own protocols lead the list a dispatcher extends, and each is delivered by name
  marks: dict[str, bool] = dict.fromkeys(_with_routine_protocols(None), False) if inherit else {}

  # Decision: a caller marks a protocol for embedding by naming it as an object with the reference and the mark,
  # not through a second list of marked references beside `protocols` — the mark stands on the entry it describes,
  # as it does on a source or context entry, and a bare string keeps meaning "by name", so every dispatcher that
  # marks nothing sends the list it always sent. A reference the routine declares stays one link at the routine's
  # position; the caller's mark on that reference still holds, because only the caller knows what its job always
  # needs as text.

  # the caller's protocols follow; a reference named twice is one link, embedded when any naming of it is marked
  for entry in protocols or []:
    ref = entry.get(JobInputKey.REF) if isinstance(entry, dict) else entry
    embed = entry.get(JobInputKey.EMBED, False) if isinstance(entry, dict) else False

    # guard: an entry that names no reference string names no protocol
    if not isinstance(ref, str):
      raise ValueError(f'protocols entries must be a reference string or {{"ref": "<string>"}}, got {entry!r}')

    # guard: anything but a boolean would be read as truthy or falsy by accident
    if not isinstance(embed, bool):
      raise ValueError(f"protocols entry {entry!r}: {JobInputKey.EMBED} must be a boolean")
    marks[ref] = marks.get(ref, False) or embed

  # a mark is written only when it is set, so an unmarked protocol stays a bare reference
  return [
    {
      JobInputKey.KIND: JobInputKind.PROTOCOL, JobInputKey.REF: ref,
      **({ JobInputKey.EMBED: True } if embed else {}),
    }
    for ref, embed in marks.items()
  ]


def _list_queue(repo: Path, edir: Path) -> list[Path]:
  """
  List the entries of one expert's queue folder, yielding nothing when the folder cannot be listed.

  Notes:
    - A folder that cannot be listed opens the expert's queue incident in the repository's error ledger.
    - A folder that is listed closes that incident when it is open, reading the error journal to find out.

  Args:
    repo: Absolute path to the repository that hosts the job queue.
    edir: The expert's queue folder.

  Returns:
    The folder's entries, or an empty list when listing it raises an OS error.
  """
  expert = edir.name
  incident = f"{_QUEUE_INCIDENT_PREFIX}{expert}"

  # one expert's unlistable folder must not stop a scan that also serves the other experts; the jobs it hides are
  # a failure the ledger carries
  try:
    entries = list(edir.iterdir())
  except OSError as error:
    error_ledger.record(Path(repo), {
      IncidentKey.INCIDENT: incident,
      IncidentKey.PHASE: IncidentPhase.OPENED,
      IncidentKey.KIND: IncidentKind.DAEMON_ERROR,
      IncidentKey.CAUSE: _QUEUE_UNLISTABLE_CAUSE,
      IncidentKey.ACTOR: IncidentActor.DISPATCHER,
      IncidentKey.SEVERITY: IncidentSeverity.ERROR,
      IncidentKey.EXPERT: expert,
      IncidentKey.DETAIL: f"expert queue {expert} cannot be listed: {type(error).__name__}: {error}",
    })
    return []

  # a folder listed again closes the incident an earlier failed listing opened, in this process or another
  # limit: the check reads the whole error journal once per listed folder, bounded by its retention window; keep an
  # index of open incidents if listing volume ever makes that read show
  error_ledger.resolve_if_open(
    Path(repo), incident, resolution = IncidentResolution.AUTO_RECOVERED,
    kind = IncidentKind.DAEMON_ERROR, actor = IncidentActor.DISPATCHER, expert = expert,
  )
  return entries


def _is_present(path: Path) -> bool:
  """
  Tell whether a file is there, without reading a failed look as its absence.

  Args:
    path: The file to look at.

  Returns:
    True when the file exists, False when it plainly is not there.

  Raises:
    OSError: If the file cannot be looked at for any reason other than its absence.
  """
  # only a missing file, or a missing or non-folder parent, is an absence; any other failure is unknown
  try:
    os.stat(path)
  except (FileNotFoundError, NotADirectoryError):
    return False
  return True


# waiver: `object` is the honest type here — a request's dedup key is whatever JSON value the dispatcher wrote
def _read_active_dedup_key(jdir: Path) -> object:
  """
  Read the dedup key an active job holds.

  Args:
    jdir: One entry of an expert's queue folder.

  Returns:
    The key the entry's request carries, as written — a string or a list of strings — when the entry is an active
    job: queued and neither dead, consumed nor cancelled. `None` for an entry that is not an active job, and for a
    request that is missing, is not a JSON object, or carries no key.

  Raises:
    OSError: If a marker or the request cannot be looked at or read for any reason other than its absence.
  """
  # guard: a job that was never queued, or that is dead, consumed or cancelled, holds no key
  if not _is_present(jdir / JobMarker.READY) or any(
    _is_present(jdir / marker) for marker in ( JobMarker.DEAD, JobMarker.CONSUMED, JobMarker.CANCELLED )
  ):
    return None

  # a bundle with no request is malformed and holds no key; one that is there is read, and a failed read is
  # not an answer
  try:
    existing = json.loads((jdir / JobFile.REQUEST).read_bytes().decode("utf-8"))
  except (FileNotFoundError, NotADirectoryError):
    return None
  # `ValueError` covers both a JSON syntax error and bytes that are not UTF-8 text: such a request never matches
  except ValueError:
    return None
  return existing.get(JobRequestKey.DEDUP_KEY) if isinstance(existing, dict) else None


# waiver: `object` is the honest type here — a request's dedup key is whatever JSON value the dispatcher wrote
def _held_keys(dedup_key: object) -> tuple[str, ...]:
  """
  Return the keys a dedup key value holds.

  Args:
    dedup_key: The dedup key as a request carries it.

  Returns:
    The one key of a string, every string of a list, in order; empty for any other value.
  """
  # a string key holds exactly itself
  if isinstance(dedup_key, str):
    return ( dedup_key, )

  # a list holds each of its string members; anything else holds nothing
  return tuple(key for key in dedup_key if isinstance(key, str)) if isinstance(dedup_key, list) else ()


# waiver: `object` is the honest type here — the key arrives from a caller's JSON and its shape is what this
# function checks
def _validate_dedup_key(dedup_key: object) -> None:
  """
  Refuse a dedup key that is neither a string nor a non-empty list of strings.

  Args:
    dedup_key: The dedup key as the caller passed it, or `None` when it was omitted.

  Raises:
    ValueError: If the key is set and is neither a string nor a non-empty list of strings.
  """
  # guard: an omitted key and a string key are the two shapes that need no further look
  if dedup_key is None or isinstance(dedup_key, str):
    return

  # guard: an empty list would match every queue vacuously, and a non-string member names no key
  if not isinstance(dedup_key, list) or not dedup_key or not all(isinstance(key, str) for key in dedup_key):
    raise ValueError(f"dedup_key must be a string or a non-empty list of strings, got {dedup_key!r}")


# waiver: `object` is the honest type here — the command arrives from a caller's JSON and its shape is what this
# function checks
# waiver: `object` is the honest type here — the manifest arrives from a caller's JSON and its shape is what
# this function checks
def _parse_manifest_paths(label: str, manifest: object) -> list[str]:
  """
  Validate one bundle manifest and extract its paths, refusing every shape but a list of path objects.

  Args:
    label: The manifest's name in the bundle, used in the refusal message.
    manifest: The manifest as the caller passed it, or `None` when it was omitted.

  Returns:
    The `path` of each entry, in order; empty for an omitted manifest.

  Raises:
    ValueError: If the manifest is not a list, or an entry is not an object with a string `path`.
  """
  # guard: an omitted manifest declares nothing
  if manifest is None:
    return []

  # guard: a bare string would otherwise be read one character per entry
  if not isinstance(manifest, list):
    raise ValueError(f'{label} must be a list of {{"path": "<string>"}} objects, got {manifest!r}')

  # every entry is an object naming its path; a `description` beside it is the caller's own note
  paths: list[str] = []
  for entry in manifest:
    # guard: an entry that is not an object, or names no string path, declares nothing usable
    if not isinstance(entry, dict) or not isinstance(entry.get(_ENTRY_PATH), str):
      raise ValueError(f'{label} entries must be {{"path": "<string>"}} objects, got {entry!r}')
    paths.append(entry[_ENTRY_PATH])
  return paths


# waiver: `object` is the honest type here — the manifest arrives from a caller's JSON and its shape is what
# this function checks
def _parse_input_links(kind: str, manifest: object, inline: dict[str, str] | None) -> list[dict]:
  """
  Build the input links of one bucket from its dispatch manifest.

  Args:
    kind: The bucket the entries belong to, `source` or `context`.
    manifest: The caller's list of `{"path": "<string>"}` objects, each optionally marked `embed`, `optional` or
      `command`.
    inline: The inline texts the bucket also receives by filename, whose names no computed entry may take, or `None`
      for none.

  Returns:
    One link per entry, in manifest order, carrying the kind, the path, and each mark or command the entry set.
    A boolean mark is recorded only when true.

  Raises:
    ValueError: If the manifest is not a list of path objects, a mark is not a boolean, a `command` is not a
      non-empty list of strings, a computed entry carries `embed` or `optional`, or its path is not
      `<kind>/<filename>` or repeats a filename of `inline`.
  """

  # the path shape is checked first, and the same refusals as for any manifest apply
  links: list[dict] = []
  paths = _parse_manifest_paths(kind, manifest)
  for entry, path in zip(manifest if isinstance(manifest, list) else [], paths, strict = True):
    link: dict = { JobInputKey.KIND: kind, JobInputKey.PATH: path }
    is_computed = JobInputKey.COMMAND in entry

    # Decision: a link is marked with a positive `embed` flag, not a negative "do not embed" one — the default for
    # a link nobody marked is by name, so an absent key means off and a job dispatched without marks is delivered
    # exactly as before the flag existed.

    # a mark is written only when it is set, so an unmarked entry stays a bare path
    for mark in ( JobInputKey.EMBED, JobInputKey.OPTIONAL ):
      # guard: an entry without this mark keeps the default
      if mark not in entry:
        continue

      # guard: a computed entry is always embedded and always required, so a mark on it contradicts it
      if is_computed:
        raise ValueError(f"{kind} entry {entry!r} carries a command and may carry neither embed nor optional")

      # guard: anything but a boolean would be read as truthy or falsy by accident
      if not isinstance(entry[mark], bool):
        raise ValueError(f"{kind} entry {entry!r}: {mark} must be a boolean")
      if entry[mark]:
        link[mark] = True

    # a computed entry names the file its command's output is written to, inside the job's own bucket
    if is_computed:
      command = entry[JobInputKey.COMMAND]

      # guard: the command is a `[<plugin>, *args]` vector, so it needs at least the plugin name and only strings
      if not isinstance(command, list) or not command or not all(isinstance(arg, str) for arg in command):
        raise ValueError(f"{kind} entry command must be a non-empty list of strings, got {command!r}")
      prefix, _slash, name = path.partition("/")

      # guard: anything but a plain filename directly under the entry's own bucket names no file of the job
      if prefix != kind or not name or "/" in name or name in ( ".", ".." ):
        raise ValueError(f"{kind} entry with a command must have the path '{kind}/<filename>', got {path!r}")

      # guard: the command's output would overwrite the inline content written at dispatch
      if name in (inline or {}):
        raise ValueError(f"{kind} entry with a command names {path!r}, which inline content already takes")
      link[JobInputKey.COMMAND] = list(command)
    links.append(link)
  return links


def _parse_inline(kind: str, inline: dict[str, str | dict] | None) -> tuple[dict[str, str], list[dict]]:
  """
  Split one bucket's inline content into the texts to write and the links of the marked entries.

  Args:
    kind: The bucket the content belongs to, `source` or `context`.
    inline: The caller's mapping of filename to text, or to an object carrying the text and an `embed` mark;
      `None` for none.

  Returns:
    The text of every entry by filename, and one link per entry marked `embed`, in the caller's order.

  Raises:
    ValueError: If a value is neither a string nor an object, or an object carries no string `text`, an `embed`
      that is not a boolean, or any other key.
  """

  # Decision: a caller marks inline content for embedding by naming it as an object with the text and the mark,
  # not through a second mapping of filenames beside the bucket — the mark then cannot name a file the bucket does
  # not carry, and a bare text keeps its meaning, so inline content of an unmarked dispatch is neither listed nor
  # embedded, exactly as before the mark existed.

  # every entry is written; only a marked one becomes a link the pump embeds
  texts: dict[str, str] = {}
  links: list[dict] = []
  for name, value in (inline or {}).items():
    # guard: a bare text is the unmarked form
    if isinstance(value, str):
      texts[name] = value
      continue

    # guard: anything but an object with exactly the text and the mark names no content
    if not isinstance(value, dict) or not set(value) <= { JobInputKey.TEXT, JobInputKey.EMBED }:
      raise ValueError(
        f"{kind}_inline entry {name!r} must be a string or a "
        f'{{"{JobInputKey.TEXT}": "<string>", "{JobInputKey.EMBED}": <bool>}} object, got {value!r}'
      )
    text = value.get(JobInputKey.TEXT)
    embed = value.get(JobInputKey.EMBED, False)

    # guard: the object carries the text itself
    if not isinstance(text, str):
      raise ValueError(f"{kind}_inline entry {name!r}: {JobInputKey.TEXT} must be a string")

    # guard: anything but a boolean would be read as truthy or falsy by accident
    if not isinstance(embed, bool):
      raise ValueError(f"{kind}_inline entry {name!r}: {JobInputKey.EMBED} must be a boolean")
    texts[name] = text
    if embed:
      links.append({
        JobInputKey.KIND: kind, JobInputKey.PATH: f"{kind}/{name}", JobInputKey.EMBED: True,
        JobInputKey.INLINE: True,
      })
  return texts, links


def _commit_after_run_prefixes(expert: str, entry: dict) -> list[str]:
  """
  Return the path prefixes an expert entry names for the runtime to commit after every session.

  Args:
    expert: The expert's name, for the error message.
    entry: The expert's settings entry.

  Returns:
    The prefixes in entry order; empty when the entry names none.

  Raises:
    ValueError: When the key is present but is not a list of non-empty strings.
  """
  value = entry.get(JobConfigKey.COMMIT_AFTER_RUN)

  # guard: an absent key names no prefix
  if value is None:
    return []

  # guard: anything but a list of non-empty strings is refused before any bundle exists
  if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
    raise ValueError(f"experts.{expert}.{JobConfigKey.COMMIT_AFTER_RUN} must be a list of non-empty path strings, "
                     f"got {value!r}")
  return list(value)


def dispatch_job(repo: Path,
                 expert: str,
                 payload: dict,
                 *,
                 protocols: Sequence[str | dict] | None = None,
                 source: list[dict] | None = None,
                 context: list[dict] | None = None,
                 source_inline: dict[str, str | dict] | None = None,
                 context_inline: dict[str, str | dict] | None = None,
                 result: list[dict] | None = None,
                 job_id: str | None = None,
                 dedup_key: str | list[str] | None = None,
                 dedup_fingerprint: str | None = None,
                 can_commit_in_repo: bool | None = None,
                 halt_exempt: bool = False,
                 allow_no_commit: bool = False,
                 parallel: dict | None = None,
                 inherit_protocols: bool = True,
                 routine: str | None = None,
                 dispatched_by: str | None = None) -> dict:
  """
  Create one job bundle atomically and queue it for the pump.

  Writes `request.json`, which always carries one link per protocol, `source` entry and `context` entry of the job
  and per inline entry marked for embedding, and `config.json`, plus any inline `source/`, `context/`, and
  `result/` content and the pieces the payload's guidelines are cut into, in pump-safe order, and touches the
  `READY` marker last so the pump never observes a partial bundle.

  A job holds its `dedup_key` when that is a string, or every key of it when it is a list. When every key the
  dispatch names is already held by an active job for the same expert, no new bundle is written and
  `already-queued` is returned, naming the holder of the first key; a list dispatch whose keys are only partly
  held queues a fresh job, and a string key also matches an active job whose list holds it. An "active" job is one
  with `READY` present and neither `DEAD`, `CONSUMED` nor `CANCELLED` markers — a job that has `response.json`
  (DONE) but no `CONSUMED` is still active for dedup purposes. A bundle whose `request.json` is missing, or
  readable but not a JSON object, never counts as a match; one that cannot be read refuses the dispatch.

  Guarantees:
    - `source`, `context` and `result` are accepted only as lists of `{"path": "<string>"}` objects, and a
      `result` path only as `result/<filename>`; anything else is refused before any job bundle is written.
    - The declared `source` and `context` paths are recorded as links and never copied into the bundle; the expert
      reads them in its working directory as they stand when it runs. Of the job's inputs, only `source_inline` and
      `context_inline` are written from caller content, for content that exists in no file, and the guidelines as
      the pieces they are cut into.
    - The request always carries the list of the job's input links, empty for a job that declares nothing: one
      protocol link per protocol of the job, then one source link per `source` entry followed by one per marked
      `source_inline` entry, then one context link per `context` entry followed by one per marked `context_inline`
      entry, then the link of the guidelines' table of contents when there is one, each group in the order given.
    - A guideline file that cannot be read as UTF-8 text, or pieces that cannot be written, never fail the dispatch;
      the answer names every file left whole in its `warnings`.
    - Of a `guidelines` list of strings, the queued request keeps only the files that stay whole, and no such key
      when there are none.
    - The link of the guidelines' table of contents is always marked `embed`, so the pump puts the table's text into
      the expert's first message.
    - An inline entry given as bare text is written and not listed among the input links; one given with `embed`
      true is written the same way and also listed, as a link naming its file in the job directory.
    - A `source` or `context` entry whose `embed` or `optional` mark is not a boolean, whose `command` is not a
      non-empty list of strings, or that carries a `command` together with `embed` or `optional`, is refused with
      `ValueError`, as is a `command` entry whose path is not `<its bucket>/<plain filename>` or whose filename
      repeats an inline one; nothing is written.
    - An inline value that is neither text nor an object holding a text and, optionally, a boolean `embed` is refused
      with `ValueError`; nothing is written.
    - A `payload` that already carries the reserved key of that list is refused with `ValueError`; nothing is
      written.
    - The `provider` entry the job would run on, the dispatching routine's or else the expert's, and the explicit
      `model` of a provider-bound job, are resolved and validated before any job bundle is written, so a
      misconfigured provider or a non-tier `model` fails the dispatch loudly rather than surfacing later inside the
      pump.
    - The `models` settings block and the expert's own `max_budget_usd` are validated before any job bundle is
      written, so a malformed spend limit fails the dispatch with `ModelLimitsConfigError`.
    - The expert's own `timeout_sec` is validated before any job bundle is written, so a value that is not a
      positive integer fails the dispatch with `SessionTimeoutConfigError`, with no bundle directory created
      and no `READY` marker touched.
    - A malformed `timeout_sec` of the pump routine never refuses the dispatch: the routine's limit then reads as
      `DEFAULT_TIMEOUT_SEC`, so only the expert's own `timeout_sec` can fail it with `SessionTimeoutConfigError`.
    - The job queue's root, `<repo>/.experts/`, gains its own self-ignoring `.gitignore` on
      first use, independent of any install phase having run.
    - With a `dedup_key` set, an expert queue folder that exists but cannot be listed, or a candidate job in it
      that cannot be looked at or read for any reason other than plainly not being there, refuses the dispatch
      with `OSError` and writes nothing, since an active job may already hold the key. Only a candidate that is
      not an active job, has no request, or has a readable request that is not a JSON object is skipped and
      never matches. A dispatch without a `dedup_key` is not affected.
    - A job holds its `dedup_key` when that is a string, and every key of it when it is a list. A string dispatch
      answers `already-queued` when an active job of the same expert holds the string, including a job whose list
      holds it. A list dispatch answers `already-queued` only when every one of its keys is held by active jobs,
      possibly different ones, and names the holder of its first key; when only some keys are held, a new job is
      queued.
    - With `inherit_protocols` true, the protocol links of the request name the dispatching routine's own protocols
      followed by the caller's; with it false, they name exactly the caller's list and the routine's own are left
      out.
    - A `dedup_key` that is neither a string nor a non-empty list of strings is refused with `ValueError` before
      any job bundle is written.
    - A `protocols` entry that is neither a reference string nor an object with a string `ref` and, optionally, a
      boolean `embed`, and a `protocols` value that is not a list, are refused with `ValueError` before any job
      bundle is written.
    - A reference named more than once among the protocols is one link; when the dispatching routine also declares
      it, that link stands at the routine's position and carries the caller's `embed` mark.
    - `config.json` carries `routine` for a job dispatched with a scheduled routine's name, and no such key
      otherwise.
    - `config.json` of a queued job carries `parallel` exactly as passed, an empty object included, and no such key
      for a job dispatched without one.
    - The recorded `parallel` object stays unchanged until the job ends, retries included.
    - A `parallel` other than None that is not an object, carries a key other than `paths` and `keys`, holds a
      value that is not a list of non-empty strings, or names a path that is absolute or leaves the repository root
      is refused with `ValueError` before any job bundle is written and before a held dedup key answers.
    - A `parallel` object allows the job to start at once, waiting neither for the running job nor for the queue;
      `paths` name the files it will change, from the repository root with `/`, `keys` name whatever else it
      changes and are only compared, and an empty object or empty lists declare that it changes nothing.
    - Two marked jobs conflict when their `paths` intersect, that is, some path of the repository is covered by an
      element of each, or when they share a key, equal letter case included. An element without a wildcard covers
      that file or directory with everything under it; in a mask `*` is any run of characters inside one segment,
      `?` one character, a `**` segment any number of segments, zero included, and every other character literal;
      `.` and `..` are resolved before the comparison, and the element `.` is the whole repository.
    - The mark does not affect the launch yet: a marked job is served in the ordinary queue order and priority, one
      job at a time, and no conflict is looked for.

  Notes:
    - Records a best-effort `unpinned_model` incident on the error ledger when the model
      resolution chain yields no pin, without blocking or altering the rest of the dispatch.
    - A dispatch whose model resolves closes the expert's open `unpinned_model` incident as `pinned`.
    - The protocol links are the dispatching routine's own protocols, read from
      the `LAZYCORTEX_ROUTINE_PROTOCOLS` environment variable, followed by whatever the
      caller passed; a caller adds to the routine's list and cannot replace it, unless it passes
      `inherit_protocols=False`, in which case the routine's protocols are never read.
    - A protocol inherited from the routine is delivered by name; only a caller's `embed` mark makes the pump put a
      protocol's text into the expert's first message.
    - A dispatch to an expert with the persona aspect remembers, for the memory cleanup, the plugins of the job's
      protocols; a record that cannot be written is reported to stderr and never refuses the dispatch.
    - For a `reflect` job of such an expert, `config.json` also carries `plugin_versions`, the versions of the
      plugins the expert depends on at dispatch.

  Args:
    repo: Absolute path to the repository that hosts the job queue.
    expert: Expert name as registered in `lazy.settings.json[experts]`.
    payload: JSON-serializable request body written as `request.json`; it must not carry the reserved `_inputs`
      key, which the dispatch adds. The files its `guidelines` list of strings names are cut into pieces; the
      queued request keeps under that key only the files that stay whole, and no such key when there are none.
    protocols: References the job works by, each recorded as a protocol link, on top of the dispatching
      routine's own; empty for a caller that adds nothing of its own. An entry is a reference string, delivered by
      name, or a `{"ref": "<reference>", "embed": <bool>}` object, where `embed: true` has the pump put the
      protocol's text into the expert's first message. With `inherit_protocols` false they are the job's complete
      list.
    source: List of `{"path": "<repo-relative path>"}` objects (an optional `description` is ignored); each path is
      recorded as a source link, never copied, checked by the pump when it claims the job, and read by the expert
      in place. An entry may add `embed: true` (the pump puts the file's text into the expert's first message),
      `optional: true` (a path missing at claim is skipped), or `command: [<plugin>, *args]` (a computed entry whose
      path is `source/<filename>`; the pump writes the command's output there at claim and embeds it).
    context: List of the same entries as `source`, recorded as context links; a computed entry's path is
      `context/<filename>`.
    source_inline: Mapping of filename to content written under `<job_dir>/source/` at dispatch, for content that
      exists in no file. A value is the text, which is not listed among the input links, or a
      `{"text": "<string>", "embed": <bool>}` object, where `embed: true` also lists the file as a link the pump
      puts into the expert's first message.
    context_inline: Mapping of filename to content written under `<job_dir>/context/` at dispatch, in the same
      forms as `source_inline`.
    result: List of `{"path": "result/<filename>"}` objects (an optional `description` is ignored); an empty
      placeholder is created under `<job_dir>/result/` for each filename, for the agent to fill.
    job_id: Caller-computed deterministic identifier; a 12-hex slice of
      a fresh UUID is used when omitted.
    dedup_key: A string, or a non-empty list of strings naming several items one job works on; when set, embedded
      in the payload as `_dedup_key`. A string short-circuits to `already-queued` when an active job holds it; a
      list does so only when every one of its keys is held by active jobs. The dispatch is refused when the
      queue cannot be checked.
    dedup_fingerprint: Identity token of the artifact the dedup key names; embedded in the
      payload as `_dedup_fingerprint` and handed back later by `completed_dedup_jobs`, so a
      caller that destroys its input on success can confirm the artifact is still the one
      the job ran on.
    can_commit_in_repo: Override for whether the spawned agent may commit in the target
      repository; the per-expert `can_commit_in_repo` default from `lazy.settings.json` is
      used when omitted.
    halt_exempt: When true, `config.json` carries `halt_exempt` and the pump still serves the
      bundle while the system is halted or the tree is dirty. Only a dispatcher whose job is
      the triage of that condition passes it; the key is absent otherwise.
    allow_no_commit: When true, `config.json` carries `allow_no_commit` and the pump accepts an isolated run that
      leaves its branch unmoved only when the branch existed before the job's first attempt (a continuation) and
      the run reports success; a first run on a fresh branch keeps its commit obligation. Only a dispatcher whose
      continuation may legitimately have nothing to commit passes it; the key is absent otherwise.
    parallel: Object with optional `paths` and `keys` lists naming what the job changes, which allows the job to
      run beside another one; recorded in `config.json`. None for an ordinary job.
    inherit_protocols: When false, the job carries exactly the `protocols` the caller passed and the
      dispatching routine's own protocols are left out; only a dispatcher whose job names its complete protocol
      list passes it. When true, the routine's own protocols come first, as described in the Notes.
    routine: Name of the scheduled routine the job is a run of, recorded in `config.json`; None for any other job.
    dispatched_by: Name of the routine of any type that queues the job, whose `provider` and `model` go before the
      expert's own; when omitted, the routine whose command this process runs, if any.

  Returns:
    `{job_id, queue_path}` on a fresh dispatch, with a `warnings` list when a guideline could not be cut, or
    `{job_id, status: "already-queued"}` on a dedup hit, where `job_id` is the job holding the first dedup key.

  Raises:
    ProviderConfigError: If the `provider` entry the job would run on is missing, incomplete,
      or violates a naming constraint, or if a provider-bound job's explicit `model`
      is not a tier alias.
    ModelLimitsConfigError: If the `models` settings block or the expert's `max_budget_usd` is malformed.
    SessionTimeoutConfigError: If the expert's `timeout_sec` is not a positive integer.
    ValueError: If the expert's configured git author email lies outside the bot email domain, or if `source`,
      `context` or `result` is not a list of `{"path": "<string>"}` objects, or a `result` path is not
      `result/<filename>`, or if a `source` or `context` entry carries a malformed `embed`, `optional` or
      `command` mark or an invalid computed path, or if an inline value is neither a string nor an object with a
      string `text` and an optional boolean `embed`, or if `payload` carries `_inputs`, or if `dedup_key` is neither
      a string nor a non-empty list of strings, or if `protocols` is not a list or holds an entry that is neither a
      reference string nor an object with a string `ref` and a boolean `embed`, or if `parallel` is neither None
      nor an object holding only `paths` and `keys` lists of non-empty strings, or one of its paths is absolute or
      leaves the repository root.
    json.JSONDecodeError: If the repository's tracked or local settings file is not valid JSON.
    OSError: If `dedup_key` is set and the expert's queue folder exists but cannot be listed, or a job in it
      cannot be looked at or read for any reason other than its absence.
  """

  # Contract:
  # `config.json` MUST carry `routine`, naming the scheduled routine the dispatch passed, and a job dispatched
  # without one carries no such key: what settles a routine job's failure, and what its reports are filed under, is
  # read from it.

  # Contract:
  # The declared `source` and `context` paths MUST be recorded as links in `request.json` and never copied into the
  # bundle: the expert reads them in its working directory as they stand when it runs. The `source_inline` and
  # `context_inline` buckets carry content that exists in no file and are written at dispatch.

  # Contract:
  # The request's `_inputs` list MUST always be written, empty for a job that declares nothing. It holds one protocol
  # link per protocol of the job, then one source link per `source` entry followed by one per `source_inline` entry
  # marked `embed`, then one context link per `context` entry followed by one per `context_inline` entry marked
  # `embed`, then the link of the guidelines' table of contents when there is one, each group in the order given, so
  # the pump finds every input of the job in this one list.

  # Contract:
  # An inline entry of `source_inline` or `context_inline` MUST always be written into the job directory. It is
  # listed in the request's `_inputs` only when it is marked `embed`, as a link that names its file inside the job
  # directory and is marked `inline`; an entry given as bare text, or as an object without `embed: true`, is NEVER
  # listed. A value that is neither text nor an object holding a string `text` and, optionally, a boolean `embed`
  # MUST be refused with `ValueError` before any job bundle is written.

  # Contract:
  # `source`, `context` and `result` MUST be lists of `{"path": "<string>"}` objects — the one
  # shape a path entry has in a bundle, a request and a response alike. A dispatch carrying
  # anything else is refused with `ValueError` before any job bundle is written, so a malformed
  # manifest reaches the caller that built it instead of the pump that would later claim the job.

  # Contract:
  # A `source` or `context` entry whose `embed` or `optional` mark is not a boolean, whose `command` is not a
  # non-empty list of strings, or that carries a `command` together with `embed` or `optional`, MUST be refused with
  # `ValueError` before any job bundle is written. The same holds for an entry with a `command` whose path is not
  # `<its bucket>/<plain filename>` or whose filename repeats a filename of the same bucket's inline content.

  # Contract:
  # A `payload` that already carries the reserved `_inputs` key MUST be refused with `ValueError` before any job
  # bundle is written, so a value of the caller is never silently replaced by the links of the job.

  # Contract:
  # With `inherit_protocols` true, the protocol links of the request MUST name the dispatching routine's own
  # protocols followed by the caller's. With it false, they MUST name exactly the caller's list, and the routine's
  # own protocols are left out, so a dispatcher that names its job's complete protocol list never hands the job
  # the playbooks of the routine that dispatched it.

  # the manifests are checked first — nothing is on disk yet, so a refusal leaves no bundle behind
  source_texts, source_inline_links = _parse_inline(JobInputKind.SOURCE, source_inline)
  context_texts, context_inline_links = _parse_inline(JobInputKind.CONTEXT, context_inline)
  source_links = _parse_input_links(JobInputKind.SOURCE, source, source_texts)
  context_links = _parse_input_links(JobInputKind.CONTEXT, context, context_texts)

  # guard: the links key is the runtime's own, so a payload that brings one would be silently overwritten
  if JobRequestKey.INPUTS in payload:
    raise ValueError(f"payload must not carry the reserved key {JobRequestKey.INPUTS!r}")

  # a result entry names its placeholder the way a response names a result file: `result/<filename>`
  result_names: list[str] = []
  for path in _parse_manifest_paths(JobIODir.RESULT, result):
    prefix, _slash, name = path.partition("/")

    # guard: anything but a plain filename directly under the result bucket is not a placeholder
    if prefix != JobIODir.RESULT or not name or "/" in name or name in ( ".", ".." ):
      raise ValueError(f"result entry path must be 'result/<filename>', got {path!r}")
    result_names.append(name)

  # Domain(runtime.jobs):
  # # What counts as an active job for dedup matching
  # A dispatch naming a dedup key treats an existing bundle for the same expert as still active
  # — and therefore as holding its keys against a fresh dispatch — for as long as it has been queued and
  # neither cancelled, permanently dead, nor already consumed by its caller. A bundle that
  # already finished but whose result nobody has consumed yet still counts as active: the dedup
  # key is only released once whoever asked for the job says they are done with the answer, not
  # once the answer exists.

  # Contract:
  # When `dedup_key` is set and the expert's queue folder exists but cannot be listed, or a candidate job in it
  # cannot be looked at or read for any reason other than plainly not being there, the dispatch MUST be refused
  # with `OSError` and nothing is written, neither a bundle nor a `READY` marker.
  # An active job may already hold the key, so a failed lookup is NEVER read as "no such job".
  # Only a candidate that is not an active job, has no request, or has a readable request that is not a JSON
  # object is skipped, and it never matches.
  # A dispatch without `dedup_key` does not look at the queue and is not affected.

  # Contract:
  # A `dedup_key` that is neither a string nor a non-empty list of strings MUST be refused with `ValueError`
  # before any job bundle is written, so a malformed value reaches the caller that built it instead of silently
  # matching nothing or reaching the pump.

  # Contract:
  # A job holds its `dedup_key` when that is a string, and every key of it when it is a list. A string dispatch
  # answers `already-queued` when an active job of the same expert holds the string, including a job whose list
  # holds it. A list dispatch answers `already-queued` only when EVERY one of its keys is held by active jobs, which
  # may be several different ones, and names the holder of its first key; when only some keys are held, a new job
  # MUST be queued.

  # the protocols and the dedup key are checked as well — a refusal still leaves no bundle behind
  protocol_links = _parse_protocol_links(protocols, inherit = inherit_protocols)
  _validate_dedup_key(dedup_key)

  # Domain(runtime.jobs):
  # # A job may declare that it can run beside another one
  # A queued job may carry a declaration that it is allowed to run beside another job. The declaration names what
  # the job is going to change: files, as paths and masks counted from the repository root, and free names for
  # anything else, such as a mailbox. A free name has no meaning of its own and is only compared with other names.
  #
  # The dispatcher makes the declaration, and the expert's settings never do, because only the dispatcher knows what
  # this one job does: one expert both answers a chat and does long work.
  #
  # Two declaring jobs conflict when some file of the repository is covered by the paths of both, or when they share
  # a free name, equal to the letter. An empty declaration says that the job changes nothing. A job without any
  # declaration is an ordinary one.
  #
  # The declaration does not affect launching yet. A declaring job waits its turn by the ordinary queue order and
  # priority, jobs run one at a time, and no conflict is looked for.

  # Contract:
  # `config.json` of a queued job MUST carry `parallel` exactly as the dispatch passed it, an empty object included,
  # and a job dispatched without one carries no such key.

  # Contract:
  # The recorded `parallel` object MUST stay unchanged until the job ends, retries included, whatever else of the
  # job's `config.json` is composed anew.

  # Contract:
  # A `parallel` other than None MUST be refused with `ValueError` before any job bundle is written and before a
  # held dedup key answers, when it is not an object, carries a key other than `paths` and `keys`, holds a value
  # that is not a list of non-empty strings, or names a path that is absolute or leaves the repository root.

  # Contract:
  # A `parallel` object is the dispatcher's leave to start the job at once, waiting neither for the running job nor
  # for the queue; a job without one is an ordinary job. Its `paths` name the files the job will change, as paths
  # and masks from the repository root written with `/`, and its `keys` name whatever else it changes, with no
  # meaning beyond comparison. An empty object, or empty lists, declare that the job changes nothing.

  # Contract:
  # Two marked jobs conflict when their `paths` intersect or when they share a key, and two keys are the same only
  # when their texts are equal, letter case included. Two `paths` intersect when some path of the repository is
  # covered by an element of each. An element without a wildcard covers that file, or that directory with
  # everything under it. In a mask `*` stands for any run of characters inside one path segment, `?` for one
  # character, and a `**` segment for any number of segments, zero included; every other character is literal.
  # `.` and `..` segments are resolved before the comparison, and the element `.` is the whole repository.

  # Contract:
  # The mark does not affect the launch yet: a marked job is served in the ordinary queue order, by the ordinary
  # priority, one job at a time, and no conflict is looked for.

  # what the job declares it changes is checked here too, while nothing is on disk and before a held key answers
  if parallel is not None:
    job_parallel.validate_mark(parallel)

  # Domain(runtime.jobs):
  # # A dedup key may name a set of items
  # A job that works on several items at once holds the key of each of them, so a dispatch for any one of those
  # items finds the work already queued. A dispatch naming several items joins the queued work only when every one
  # of its items is already held by some active job, possibly different ones; when only some are, a new job is
  # queued, and leaving out the items already held is the dispatcher's own business.

  # dedup short-circuit: scan existing job bundles for live holders of every key the dispatch names
  if dedup_key is not None:
    wanted = _held_keys(dedup_key)
    holders: dict[str, str] = {}
    edir = Path(repo) / JOBS_BASE / expert
    if edir.exists():
      # a queue that cannot be listed may hold an active job under this key, so the dispatch is refused here,
      # before anything is written
      try:
        queued = list(edir.iterdir())
      except OSError as error:
        raise OSError(
          f"expert queue {expert} cannot be listed, so a job under dedup key {dedup_key!r} may already be "
          f"queued: {type(error).__name__}: {error}"
        ) from error
      for jdir in queued:
        # a candidate that cannot be looked at may be the active job under this key, so the dispatch is
        # refused here as well, before anything is written
        try:
          holder = _read_active_dedup_key(jdir)
        except OSError as error:
          raise OSError(
            f"job {expert}/{jdir.name} cannot be read, so it may hold dedup key {dedup_key!r}: "
            f"{type(error).__name__}: {error}"
          ) from error
        for key in _held_keys(holder):
          holders.setdefault(key, jdir.name)

      # every key held by an active job is a hit, answered with the holder of the first key
      if all(key in holders for key in wanted):
        return { JobCollectKey.JOB_ID: holders[wanted[0]], JobCollectKey.STATUS: JobStatus.ALREADY_QUEUED }

  # resolve expert settings before any filesystem mutation so a misconfigured
  # expert surfaces at dispatch time rather than after partial setup
  expert_entry = resolve_expert_entry(repo, expert)

  # Contract:
  # The `provider` and the explicit `model` the job runs on, the dispatching routine's going before the
  # expert's own, MUST be resolved and validated before any job bundle filesystem mutation — a
  # misconfigured provider, or an explicit `model` that is not a tier alias on a provider,
  # raises `ProviderConfigError` here, and a malformed `models` settings block or a malformed expert
  # `max_budget_usd` raises `ModelLimitsConfigError` here, and an expert `timeout_sec` that is not a
  # positive integer raises `SessionTimeoutConfigError` here, each with no bundle directory created and
  # no `READY` marker touched.

  # Contract:
  # A malformed `timeout_sec` of the pump routine MUST NEVER refuse the dispatch: the routine's limit then
  # reads as `DEFAULT_TIMEOUT_SEC`, so only the expert's own `timeout_sec` can fail the dispatch with
  # `SessionTimeoutConfigError`.

  # a dispatcher the daemon runs as a routine's command learns the routine from its environment
  dispatched_by = dispatched_by or os.environ.get(EnvVar.DISPATCHING_ROUTINE) or None

  # everything the settings say about the expert is read and validated NOW, before any bundle exists
  cfg_blob = compose_expert_config(repo, expert, expert_entry, dispatched_by = dispatched_by)

  # the bundle slot: a caller-supplied id keeps dispatches addressable, otherwise mint one
  job_id = job_id or uuid.uuid4().hex[:12]
  bundle_dir = job_dir(repo, expert, job_id)

  # park any prior DEAD bundle at the same slot before reusing it — without
  # this the new job would coexist with the stale DEAD marker and the pump
  # would skip it as a zombie
  if bundle_dir.exists() and (bundle_dir / JobMarker.DEAD).exists():
    bundle_dir.rename(bundle_dir.with_name(f"{job_id}.dead-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"))
  bundle_dir.mkdir(parents = True, exist_ok = True)

  # the job queue's own root gains a self-ignoring .gitignore on first use — no install
  # phase runs for a repo that only ever dispatches jobs
  ensure_self_ignoring_dir(Path(repo) / RepoDir.EXPERTS)

  # auxiliary work files: `source` / `context` are manifests the pump copies when it claims
  # the job, so the expert starts from the tree as it stands then rather than as it stood at
  # dispatch; the `_inline` buckets carry content that exists in no file and is written now
  if source_texts:
    (bundle_dir / JobIODir.SOURCE).mkdir(exist_ok = True)
    for fname, text in source_texts.items():
      (bundle_dir / JobIODir.SOURCE / fname).write_text(text, encoding = "utf-8")
  if context_texts:
    (bundle_dir / JobIODir.CONTEXT).mkdir(exist_ok = True)
    for fname, text in context_texts.items():
      (bundle_dir / JobIODir.CONTEXT / fname).write_text(text, encoding = "utf-8")
  if result_names:
    (bundle_dir / JobIODir.RESULT).mkdir(exist_ok = True)
    for fname in result_names:
      (bundle_dir / JobIODir.RESULT / fname).touch()

  # a missing model is allowed to proceed but is recorded loudly
  if cfg_blob[JobConfigKey.MODEL] is None:
    _record_unpinned_model(repo, expert, cfg_blob[JobConfigKey.AGENT], bundle_dir)
  # a dispatch with a model closes the incident an earlier unpinned dispatch of the expert opened
  # limit: the check reads the whole error journal once per pinned dispatch, bounded by its retention window; keep
  # an index of open incidents if dispatch volume ever makes that read show
  else:
    error_ledger.resolve_if_open(
      Path(repo), f"{_UNPINNED_PREFIX}{expert}", resolution = IncidentResolution.PINNED,
      kind = IncidentKind.UNPINNED_MODEL, actor = IncidentActor.DISPATCHER, expert = expert,
    )

  # `can_commit_in_repo` override: an in-place dispatch (the consumer edits the file where it
  # lies) passes True so the apply expert may write and commit in place; a caller passing None
  # inherits the per-expert default (foreign execution, no-commit clause injected).
  if can_commit_in_repo is not None:
    cfg_blob[JobConfigKey.CAN_COMMIT_IN_REPO] = can_commit_in_repo

  # Halt exemption is stamped onto the bundle, never derived from the expert's name: the
  # dispatcher is the only party that knows its job IS the triage of the stuck condition. The
  # key is written only when claimed, so an ordinary bundle stays exactly as it was.
  if halt_exempt:
    cfg_blob[JobConfigKey.HALT_EXEMPT] = True

  # a commitless finish is stamped the same way: only the dispatcher knows that this run continues work whose
  # durable output already sits on the branch, so it may end with nothing new to commit. Absent means off.
  if allow_no_commit:
    cfg_blob[JobConfigKey.ALLOW_NO_COMMIT] = True

  # the leave to run beside another job is recorded as given; an empty object is a leave too, for a job that
  # changes nothing
  if parallel is not None:
    cfg_blob[JobConfigKey.PARALLEL] = parallel

  # a job of a scheduled routine names it, so the routine's next success settles this job's failure
  if routine:
    cfg_blob[JobConfigKey.ROUTINE] = routine

  # a job any routine queued names it, so the pump finds the provider and the model the routine sets
  if dispatched_by:
    cfg_blob[JobConfigKey.DISPATCHED_BY] = dispatched_by

  # the protocols of a job are named nowhere in the settings, so the cleanup of an expert's memory learns here which
  # plugins the expert works by; a reflect job also carries their versions, against which its success is recorded
  if memory_state.PERSONA_ASPECT in cfg_blob[JobConfigKey.ASPECTS]:
    # an unwritable note of the plugins costs at most one cleaning, so it never refuses the dispatch
    try:
      memory_state.remember_protocols(Path(repo), expert, [ link[JobInputKey.REF] for link in protocol_links ])
    except OSError as error:
      print(f"dispatch_job: protocols of {expert} not remembered: {error}", file = sys.stderr)
    if payload.get(memory_state.KIND_KEY) == memory_state.REFLECT_KIND:
      cfg_blob[JobConfigKey.PLUGIN_VERSIONS] = memory_state.read_dependencies(Path(repo), expert, cfg_blob)

  # the snapshot the pump reads at spawn time
  (bundle_dir / JobFile.CONFIG).write_text(json.dumps(cfg_blob, indent = 2), encoding = "utf-8")

  # request.json is the caller payload plus the dedup key, so a later dispatch can match against it
  out_payload = dict(payload)
  if dedup_key is not None:
    out_payload[JobRequestKey.DEDUP_KEY] = dedup_key

  # the identity of the artifact behind the key at dispatch time, so a consumer that
  # destroys its input on success can tell the same file from a new one at the same path
  if dedup_fingerprint is not None:
    out_payload[JobRequestKey.DEDUP_FINGERPRINT] = dedup_fingerprint

  # Decision: the links to the job's input live in `request.json` under the reserved `_inputs` key, not in
  # `config.json` — the request is the one file of the bundle that both the pump and the expert read, so a single
  # entry settles the claim check and the way the input is delivered, and no second list of the same paths exists.

  # the job's protocols lead the links: the routine's own and the caller's, or exactly the caller's when the
  # dispatcher names the complete list; the pump checks and delivers every link when it claims the job
  out_payload[JobRequestKey.INPUTS] = [
    *protocol_links,
    *source_links,
    *source_inline_links,
    *context_links,
    *context_inline_links,
  ]

  # Decision: the guidelines are cut here, at dispatch, not at claim — a file that cannot be cut has to be told in
  # the answer the dispatcher reports its other guideline problems from, and at claim that answer is long gone.

  # Contract:
  # A guideline file that cannot be read as UTF-8 text, or pieces that cannot be written, MUST NEVER fail the
  # dispatch: the job is queued, and the answer names every file left whole in its `warnings`.

  # Contract:
  # Of a `guidelines` list of strings, the queued request MUST keep only the files that stay whole, and no such key
  # when there are none, so the expert never reads a guideline both whole and in pieces.

  # Contract:
  # The link of the guidelines' table of contents MUST always be marked `embed`: the pieces are found only through
  # that table, so its text is part of the expert's first message.

  # the guidelines the caller names are cut into pieces; what stays whole keeps its path in the request
  warnings: list[str] = []
  guidelines = payload.get(JobRequestKey.GUIDELINES)
  if isinstance(guidelines, list) and all(isinstance(entry, str) for entry in guidelines):
    uncut, warnings = guideline_pieces.cut_guidelines(Path(repo), bundle_dir, guidelines)
    del out_payload[JobRequestKey.GUIDELINES]
    if uncut:
      out_payload[JobRequestKey.GUIDELINES] = uncut

    # the table of contents is a link of its own, always given as text
    if (bundle_dir / guideline_pieces.INDEX_PATH).is_file():
      out_payload[JobRequestKey.INPUTS].append({
        JobInputKey.KIND: JobInputKind.GUIDELINES, JobInputKey.PATH: guideline_pieces.INDEX_PATH,
        JobInputKey.EMBED: True, JobInputKey.INLINE: True,
      })

  # the payload is complete only once every reserved key has had its say
  (bundle_dir / JobFile.REQUEST).write_text(json.dumps(out_payload, indent = 2), encoding = "utf-8")

  # READY touched LAST — atomic activation marker; pump treats READY presence
  # as "every other file in this bundle is valid and you can spawn now"
  (bundle_dir / JobMarker.READY).touch()

  # the caller gets the handle it needs to poll or consume this job later, and what could not be done for it
  answer: dict[str, str | list[str]] = { JobCollectKey.JOB_ID: job_id, "queue_path": str(bundle_dir) }
  if warnings:
    answer[JobCollectKey.WARNINGS] = warnings
  return answer


def compose_expert_config(repo: Path, expert: str, entry: dict, *, dispatched_by: str | None = None) -> dict:
  """
  Compose what a job's `config.json` records about its expert from the expert's settings.

  Guarantees:
    - The result carries no commit permission for an expert the settings do not list.

  Args:
    repo: Absolute path to the repository whose settings are read.
    expert: Expert name as registered in `lazy.settings.json[experts]`.
    entry: The expert's settings block, empty for an expert the settings do not list.
    dispatched_by: Name of the routine that queues the job, whose `provider` and `model` go before the expert's own;
      None for a job no routine queued.

  Returns:
    The configuration, validated. The model is None when nothing pins one. The commit permission is there only for a
    listed expert, so a job queued for an unlisted one takes it from the entry that appears later.

  Raises:
    ProviderConfigError: If the `provider` of the routine or the entry is missing from the settings, incomplete or
      invalid, or if a provider-bound job pins a `model` that is not a tier alias.
    ModelLimitsConfigError: If the `models` settings block or the expert's `max_budget_usd` is malformed.
    SessionTimeoutConfigError: If the expert's `timeout_sec` is not a positive integer.
    ValueError: If the entry's git author email lies outside the bot email domain, or its `commit_after_run` is
      malformed, or if a settings file is not a valid JSON object.
  """

  # Contract:
  # The commit permission MUST be absent from the result for an expert the settings do not list, so a job queued for
  # it takes the permission of the entry that appears later.

  # Domain(runtime.bot-identity):
  # # A system identity is recognisable by its address
  # Whether a commit came from a person or from the system is decided across the runtime by
  # looking at the author's address, and the system commits under addresses in one reserved
  # domain that no person can receive mail at. An expert given an address outside that domain
  # is read as an operator by every one of those checks: the work it commits looks like a human
  # gesture, which wakes whatever watches for human gestures, which dispatches the expert again.
  # The address is typed into configuration by hand, so a dispatch refuses it rather than
  # queueing work that would answer its own answer.

  # the commit identity the expert entry configures, empty when none is set
  # waiver: the expert-entry identity sub-key, owned by the lazy.settings contract, not a reusable domain key
  entry_author = entry.get(JobConfigKey.GIT_AUTHOR)
  # waiver: the expert-entry identity sub-key, owned by the lazy.settings contract, not a reusable domain key
  author_email = str(entry_author.get("email", "")) if isinstance(entry_author, dict) else ""

  # guard: an identity outside the reserved domain would read as an operator everywhere
  if author_email and not author_email.endswith(BOT_EMAIL_DOMAIN):
    raise ValueError(
      f"expert '{expert}': git_author.email {author_email!r} must end with "
      f"'{BOT_EMAIL_DOMAIN}' — an address outside that domain reads as an operator edit to "
      f"every bot-vs-operator check, so the expert would wake itself"
    )

  # a misconfigured endpoint is refused here, before the caller writes anything
  # (a provider-bound expert's own model is validated as a tier alias inside the same call)
  bound = bind_routine(load_section(Path(repo) / SettingsFile.REL, SettingsKey.ROUTINES), entry, dispatched_by)
  provider = resolve_expert_provider(repo, bound)

  # so are the `models` block and the expert's own spend limit
  validate_model_limits(repo, expert = expert)

  # and the expert's own session time limit
  resolve_session_timeout_sec(repo, expert)

  # and the paths the runtime commits after every session
  commit_prefixes = _commit_after_run_prefixes(expert, entry)

  # agent: solely the expert entry — every dispatchable agent, built-ins like
  # the doctor included, is registered in settings by the installer
  agent_ref = entry.get(JobConfigKey.AGENT)

  # derived purely from settings.experts[<expert>]; an explicit per-expert model wins verbatim, otherwise the agent's
  # tier from agent_models (same settings file)
  config = {
    JobConfigKey.AGENT:             agent_ref,
    JobConfigKey.ASPECTS:          list(entry.get(JobConfigKey.ASPECTS) or []),
    JobConfigKey.ARGUMENTS:         dict(entry.get(JobConfigKey.ARGUMENTS) or {}),
    JobConfigKey.GIT_AUTHOR:        entry.get(JobConfigKey.GIT_AUTHOR, {}),
    JobConfigKey.MODEL:             bound.get(JobConfigKey.MODEL) or resolve_agent_model(repo, agent_ref),
    JobConfigKey.PROVIDER:          provider,
    # Per-expert MCP allow-list: path(s) to explicit --mcp-config files. Owner
    # reads its own settings (dev.plugin-boundaries § 3); the spawn always runs
    # --strict-mcp-config so ambient operator MCP servers are never inherited —
    # a headless daemon spawn must not hang on interactive-auth server init.
    JobConfigKey.MCP_CONFIG:        entry.get(JobConfigKey.MCP_CONFIG),
    # Per-expert hermetic settings scope (mirrors mcp_config sealing): which
    # setting sources the spawn loads. None → pump applies the project,local
    # default, so operator user-scope plugins/hooks never load headless.
    JobConfigKey.SETTING_SOURCES:   entry.get(JobConfigKey.SETTING_SOURCES),
    # Per-expert plugin set: the plugins the session keeps besides its agent's plugin and the core plugin.
    # None → the pump keeps every `lazycortex-*` plugin the project enables.
    JobConfigKey.PLUGINS:           entry.get(JobConfigKey.PLUGINS),
    # Per-expert workspace mode (`main`/`branch`): owner reads its own settings per
    # `dev.plugin-boundaries.md` § 3, same as every other operational key above. `main`
    # (the default) is today's behavior — the pump enforces nothing further.
    JobConfigKey.WORKSPACE:         entry.get(JobConfigKey.WORKSPACE, WorkspaceMode.MAIN),
  }

  # the expert's own commit permission, which a dispatch may override for its one job
  if entry:
    config[JobConfigKey.CAN_COMMIT_IN_REPO] = bool(entry.get(JobConfigKey.CAN_COMMIT_IN_REPO, False))

  # the paths the runtime commits after every session of the expert are snapshotted when the entry names any;
  # absent means off, so an ordinary bundle stays exactly as it was
  if commit_prefixes:
    config[JobConfigKey.COMMIT_AFTER_RUN] = commit_prefixes
  return config


def resolve_expert_entry(repo: Path, expert_name: str) -> dict:
  """
  Return the expert settings block from `<repo>/.claude/lazy.settings.json`.

  An empty dict is returned when the expert is not registered.

  Args:
    repo: Absolute path to the repository whose settings file is consulted.
    expert_name: Expert name as registered in `lazy.settings.json[experts]`.

  Returns:
    The settings dict for the named expert, or an empty dict when the
    expert is absent or stored as a non-dict value.

  Raises:
    ValueError: If a settings file is not a valid JSON object.
  """

  # Decision: return an empty dict for an unregistered expert, not raise at dispatch time — a rename may reach the
  # settings after the work was asked for, so the job is queued and the pump holds it, with an open incident, until
  # the expert has an agent.

  # look up the expert's registered settings block
  experts = load_section(Path(repo) / SettingsFile.REL, SettingsKey.EXPERTS)
  entry = experts.get(expert_name)
  return entry if isinstance(entry, dict) else {}


def _pump_timeout_sec(repo: Path) -> int:
  """
  Return the pump routine's own timeout, or the routine default when the routine sets none or a malformed one.

  Notes:
    - A malformed `timeout_sec` opens an incident for the routine in the error ledger of `repo`.
    - A clean read closes that incident when it is open, reading the error journal to find out.

  Args:
    repo: Absolute path to the repository whose settings file is consulted.

  Returns:
    The pump routine's `timeout_sec`, or `DEFAULT_TIMEOUT_SEC`.
  """
  routine = load_section(Path(repo) / SettingsFile.REL, SettingsKey.ROUTINES).get(PUMP_ROUTINE)
  incident = f"{_ROUTINE_TIMEOUT_PREFIX}{PUMP_ROUTINE}"

  # guard: no pump entry, or one without a timeout — the routine default applies, and nothing is malformed any more
  if not isinstance(routine, dict) or RoutineKey.TIMEOUT_SEC not in routine:
    _settle_timeout_incident(repo, incident)
    return DEFAULT_TIMEOUT_SEC

  # a malformed routine timeout is recorded and replaced by the default, so no reader of the limit crashes on it
  try:
    seconds = _check_seconds(f"{SettingsKey.ROUTINES}.{PUMP_ROUTINE}.{RoutineKey.TIMEOUT_SEC}",
                             routine[RoutineKey.TIMEOUT_SEC])
  except SessionTimeoutConfigError as error:
    _record_timeout_incident(repo, incident, _ROUTINE_TIMEOUT_CAUSE,
                             f"timeout of routine '{PUMP_ROUTINE}' ignored, {DEFAULT_TIMEOUT_SEC}s used: {error}",
                             routine = PUMP_ROUTINE)
    return DEFAULT_TIMEOUT_SEC

  # a well-formed timeout closes the incident an earlier malformed one opened
  _settle_timeout_incident(repo, incident)
  return seconds


def _record_timeout_incident(repo: Path, incident: str, cause: str, detail: str, **owner: str) -> None:
  """
  Open the incident of a session time limit in settings that is malformed and was set aside.

  Args:
    repo: Absolute path to the repository whose error ledger receives the incident.
    incident: The incident key of the setting's owner.
    cause: The cause of the incident.
    detail: One line naming the setting and why it was set aside.
    **owner: The owner field of the incident, `expert` or `routine`, with its name.
  """
  error_ledger.record(Path(repo), {
    IncidentKey.INCIDENT: incident,
    IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.DAEMON_ERROR,
    IncidentKey.CAUSE: cause,
    IncidentKey.ACTOR: IncidentActor.DISPATCHER,
    IncidentKey.SEVERITY: IncidentSeverity.WARN,
    IncidentKey.DETAIL: detail,
    **owner,
  })


def _settle_timeout_incident(repo: Path, incident: str) -> None:
  """
  Close the incident of a session time limit in settings once it reads clean again.

  Notes:
    - Reads the error journal; writes nothing when the incident is not open.

  Args:
    repo: Absolute path to the repository whose error ledger holds the incident.
    incident: The incident key of the setting's owner.
  """
  # limit: one journal read per clean read of a limit, bounded by the journal's retention window; keep an index of
  # open incidents if the read rate ever makes it show
  error_ledger.resolve_if_open(
    Path(repo), incident, resolution = IncidentResolution.AUTO_RECOVERED,
    kind = IncidentKind.DAEMON_ERROR, actor = IncidentActor.DISPATCHER,
  )


def _check_seconds(path: str, value: object) -> int:
  """
  Return a session time limit read from settings, checked.

  Args:
    path: Dotted key path of the value, named in the error.
    value: The value read from settings.

  Returns:
    The limit in seconds.

  Raises:
    SessionTimeoutConfigError: If `value` is not a positive integer.
  """
  # guard: a bool is an int in Python but never a number of seconds
  if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
    raise SessionTimeoutConfigError(f"{path}: expected a positive whole number of seconds, got {value!r}")

  # the checked limit
  return value


def _check_session_timeout(expert: str, entry: dict) -> int | None:
  """
  Return the expert entry's own session time limit, bare or seeded, checked.

  Args:
    expert: Expert name, named in the error.
    entry: The expert's settings block.

  Returns:
    The limit in seconds, or None when the entry carries no `timeout_sec`.

  Raises:
    SessionTimeoutConfigError: If the entry's `timeout_sec` is not a positive integer.
  """
  # guard: no key of its own — the expert takes the routine's limit
  if RoutineKey.TIMEOUT_SEC not in entry:
    return None

  # the expert's own limit, bare or seeded, checked like every other by the number in effect
  return check_seeded(f"{SettingsKey.EXPERTS}.{expert}.{RoutineKey.TIMEOUT_SEC}", entry[RoutineKey.TIMEOUT_SEC],
                      _check_seconds)


def resolve_session_timeout_sec(repo: Path, expert: str) -> int:
  """
  Return the time limit of one session of an expert, in seconds.

  Guarantees:
    - The limit is the expert entry's own `timeout_sec` when the entry has one, otherwise the pump routine's
      `timeout_sec`, otherwise `DEFAULT_TIMEOUT_SEC`.
    - A `timeout_sec` present in the expert entry that is not a positive integer is never turned into a number: it
      raises `SessionTimeoutConfigError` naming the expert.
    - A pump routine `timeout_sec` that is not a positive integer reads as `DEFAULT_TIMEOUT_SEC` and is recorded in
      the error ledger of `repo` for that routine; a later clean read closes the incident. It never raises.
    - An expert `timeout_sec` written as an install seed counts as the value the seed carries and is checked like a
      bare one; a seed whose `value` or `seeded_from` is not a positive integer raises `SessionTimeoutConfigError`
      naming the expert and the key.

  Args:
    repo: Absolute path to the repository whose settings file is consulted.
    expert: Expert name as registered in `lazy.settings.json[experts]`.

  Returns:
    The expert's own `timeout_sec`, else the pump routine's `timeout_sec`, else `DEFAULT_TIMEOUT_SEC`.

  Raises:
    SessionTimeoutConfigError: If the expert's `timeout_sec` is not a positive integer.
  """

  # Contract:
  # The limit MUST be the expert entry's own `timeout_sec` when the entry has that key; otherwise the pump
  # routine's `timeout_sec`; otherwise `DEFAULT_TIMEOUT_SEC` (300).
  # A `timeout_sec` key present in the expert entry that is not a positive integer — a string, zero, a negative
  # number, a bool, a float or null — MUST raise `SessionTimeoutConfigError` naming the expert, and NEVER yield
  # a number, so a malformed limit is never silently replaced by a fallback.

  # Contract:
  # A pump routine `timeout_sec` that is not a positive integer MUST read as `DEFAULT_TIMEOUT_SEC` and be recorded
  # in the error ledger of `repo` for that routine, and a later clean read closes the incident; it NEVER raises,
  # so the routine's limit is the only one a malformed value falls back on.

  # Contract:
  # An expert `timeout_sec` that is an install seed, an object with exactly the keys `value` and `seeded_from`,
  # MUST count as its `value`, checked like a bare one; a seed whose `value` or `seeded_from` is not a positive
  # integer raises `SessionTimeoutConfigError` naming the expert and the key.

  # the expert's own limit, checked, or None when the entry sets none
  own = _check_session_timeout(expert, resolve_expert_entry(repo, expert))

  # an expert without a limit of its own runs under the pump routine's
  return own if own is not None else _pump_timeout_sec(repo)


def longest_session_timeout_sec(repo: Path) -> int:
  """
  Return the longest session time limit any expert of the repository runs under, in seconds.

  Guarantees:
    - The result is the largest of the pump routine's limit and every well-formed registered expert limit, so it is
      never below the pump routine's own limit and never below what `resolve_session_timeout_sec` returns for any
      expert whose `timeout_sec` is well-formed.
    - A registered expert whose `timeout_sec` is malformed is left out of the maximum and recorded in the error
      ledger of `repo` for that expert; a later clean read closes the incident, and the call never raises
      `SessionTimeoutConfigError` for it.
    - A pump routine `timeout_sec` that is not a positive integer counts as `DEFAULT_TIMEOUT_SEC` in the maximum and
      is recorded in the error ledger of `repo` for that routine; a later clean read closes the incident, and the
      call never raises `SessionTimeoutConfigError` for it.

  Args:
    repo: Absolute path to the repository whose settings file is consulted.

  Returns:
    The largest of every well-formed expert limit and the pump routine's own timeout.
  """

  # Contract:
  # The result MUST be the largest of the pump routine's limit and every well-formed registered expert limit, so it
  # is NEVER below the pump routine's own limit and NEVER below what `resolve_session_timeout_sec` returns for any
  # expert whose `timeout_sec` is well-formed.

  # Contract:
  # A registered expert whose `timeout_sec` is malformed, that is not a positive integer, MUST be left out of the
  # maximum and recorded in the error ledger of `repo` for that expert; a later clean read closes the incident,
  # and the call NEVER raises `SessionTimeoutConfigError` for it.

  # Contract:
  # A pump routine `timeout_sec` that is not a positive integer MUST count as `DEFAULT_TIMEOUT_SEC` in the maximum
  # and be recorded in the error ledger of `repo` for that routine; a later clean read closes the incident, and the
  # call NEVER raises `SessionTimeoutConfigError` for it.

  # every registered expert's settings block
  experts = load_section(Path(repo) / SettingsFile.REL, SettingsKey.EXPERTS)

  # every registered expert's own limit, beside the limit an expert without one takes; a malformed one is left
  # out and recorded in the error ledger, so one bad entry never stops the whole queue
  limits = [ _pump_timeout_sec(repo) ]
  for name, entry in experts.items():
    # guard: a non-dict entry is no expert
    if not isinstance(entry, dict):
      continue
    incident = f"{_EXPERT_TIMEOUT_PREFIX}{name}"
    try:
      own = _check_session_timeout(name, entry)
    except SessionTimeoutConfigError as error:
      _record_timeout_incident(repo, incident, _EXPERT_TIMEOUT_CAUSE,
                               f"session limit of expert '{name}' ignored: {error}", expert = name)
      continue

    # a well-formed or absent limit closes the incident an earlier malformed one opened
    _settle_timeout_incident(repo, incident)
    if own is not None:
      limits.append(own)
  return max(limits)


def resolve_agent_model(repo: Path, agent_ref: str | None) -> str | None:
  """
  Resolve the agent's model tier from the repository's project-scope settings only.

  Reads `agent_models` from `<repo>/.claude/lazy.settings.json` with the repository's local
  settings overlay applied on top, so a tier pinned in the local overlay wins over the tracked
  file. The agent tier and the expert entry resolve from this same project scope, which is
  deliberately not merged with any global or user-scope settings.
  A tier outside the recognized set — including the `default` sentinel and any
  unknown string — resolves to None so the expert subprocess inherits the CLI
  default rather than a bogus pin.

  Args:
    repo: Absolute path to the repository whose settings file is consulted.
    agent_ref: The expert's `agent` dispatch string, or None when unset.

  Returns:
    The recognized tier (`haiku` / `sonnet` / `opus` / `fable`) configured for the agent,
    or None when the agent is unconfigured, sentinel-routed, or `agent_ref` is
    None.
  """

  # Domain(settings.versioning):
  # # Agent model tier resolution stays project-scoped
  # An agent's model tier resolves from the dispatching repository's own configuration — its
  # tracked settings file with the repository's personal local overlay applied on top, so the
  # operator's local file beside the tracked one also shapes the result — deliberately excluding
  # any global or user-scope layer that might also define tiers —
  # the same expert dispatched from two different checkouts can legitimately run on two
  # different tiers, and neither overrides the other. When one agent name is pinned in more
  # than one configuration group inside that same file, the group read last wins, so the order
  # the groups are declared in is itself part of choosing the effective tier.

  # guard: no agent ref — nothing to look up
  if not agent_ref:
    return None
  groups = load_section(Path(repo) / SettingsFile.REL, SettingsKey.AGENT_MODELS)
  tier: str | None = None

  # flatten grouped agent_models; on cross-group collision the last entry wins
  for entries in groups.values():
    # guard: non-dict group value is metadata (`_version`, etc.)
    if not isinstance(entries, dict):
      continue
    if agent_ref in entries:
      # unwrap bare pin / seed object to its effective tier; malformed resolves to None
      tier = resolve_agent_model_tier(entries[agent_ref])

  # guard: sentinel / unknown / malformed tier — treat as no explicit pin
  if tier not in _MODEL_TIERS:
    return None
  return tier


def _record_unpinned_model(repo: Path, expert: str, agent_ref: str | None, jdir: Path) -> None:
  """
  Record a best-effort `unpinned_model` incident when a dispatch resolves to no model pin.

  Folds repeated occurrences for the same expert into one open incident on the shared error
  ledger, surfacing the configuration gap without failing or blocking the dispatch itself.

  Args:
    repo: Absolute path to the repository whose error ledger receives the incident.
    expert: Expert name the incident is folded under.
    agent_ref: The expert's resolved agent dispatch string, or None when unset.
    jdir: Path to the job bundle the incident references.
  """
  error_ledger.record(Path(repo), {
    IncidentKey.INCIDENT: f"{_UNPINNED_PREFIX}{expert}",
    IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.UNPINNED_MODEL,
    # waiver: closed-set cause literal shared with the routine-error classifier, not a reusable domain key
    IncidentKey.CAUSE: "config_violation",
    IncidentKey.ACTOR: IncidentActor.DISPATCHER,
    IncidentKey.SEVERITY: IncidentSeverity.WARN,
    IncidentKey.EXPERT: expert,
    IncidentKey.DETAIL: (
      f"dispatch without model pin: expert '{expert}' (agent {agent_ref!r}) inherits the CLI default model"
    ),
    IncidentKey.REFS: { "jdir": str(jdir) },
  })


def lookup_expert(target_repo: Path, name: str) -> dict | None:
  """
  Return the expert settings block for a same-plugin lookup.

  Convenience wrapper for same-plugin callers. Sibling plugins must use
  the `lookup-expert` CLI subcommand instead — direct cross-plugin Python
  imports are forbidden.

  Args:
    target_repo: Absolute path to the repository whose settings file is consulted.
    name: Expert name as registered in `lazy.settings.json[experts]`.

  Returns:
    The settings dict for the named expert, or None when the expert is
    absent or stored as a non-dict value.
  """
  return resolve_expert_entry(Path(target_repo), name) or None


def collect_job(repo: Path, expert: str, job_id: str) -> dict:
  """
  Return the current outcome of a dispatched job.

  Args:
    repo: Absolute path to the repository that hosts the job queue.
    expert: Expert name as registered in `lazy.settings.json[experts]`.
    job_id: Identifier of the dispatched job.

  Returns:
    `{status: "missing"}` when the bundle directory does not exist,
    `{status: "cancelled"}` when the job carries `CANCELLED`, even if it also carries `DONE` or `DEAD`,
    `{status: "dead"}` when the job carries `DEAD` without `CANCELLED`,
    `{status: "pending"}` when the job carries none of `CANCELLED`, `DEAD` or `DONE`,
    `{status: "done", response}` when the response explicitly reports a
    finished outcome, `{status: "deferred", response}` when it reports the
    reserved deferred outcome, or `{status: "failed", response}` otherwise —
    including a response that violates the envelope by omitting `outcome`.
  """
  bundle_dir = job_dir(repo, expert, job_id)

  # a caller may poll before the bundle has been queued
  if not bundle_dir.exists():
    return { JobCollectKey.STATUS: JobStatus.MISSING }

  # marker precedence is the queue's own: cancelled outranks dead, dead outranks a finished response
  status = read_job_status(bundle_dir)

  # cancelled and dead are terminal states that carry no response
  if status in (JobStatus.CANCELLED, JobStatus.DEAD):
    return { JobCollectKey.STATUS: status }

  # the pump has not finished processing yet
  if not (bundle_dir / JobMarker.DONE).exists():
    return { JobCollectKey.STATUS: JobStatus.PENDING }

  # the job is finished: report the response with the status it classifies to
  return { JobCollectKey.STATUS: status, JobCollectKey.RESPONSE: read_response(bundle_dir) }


def list_jobs(repo: Path, *, expert: str | None = None, status: str | None = None,
              with_dedup_key: bool = False) -> list[dict]:
  """
  Enumerate jobs in a repository's queue.

  Status enum: `queued` (READY only, no PID), `active` (READY + PID),
  `done` (DONE with a response reporting a finished outcome), `deferred`
  (DONE with the reserved deferred outcome — postponed work, input untouched),
  `failed` (DONE with any other response, error or envelope-violating),
  `dead` (DEAD marker present), `cancelled` (CANCELLED marker present).
  A deferred bundle answers neither the `done` nor the `failed` filter; ask
  for `deferred` explicitly to list postponed work.
  Bundles in none of these shapes are skipped.

  Guarantees:
    - One expert's queue folder that cannot be listed never hides the jobs of the other experts and never makes
      the call raise; that expert contributes no jobs.

  Notes:
    - An expert queue folder that cannot be listed is read as empty and opens an incident in the error ledger of
      `repo`; a later clean listing closes it.

  Args:
    repo: Absolute path to the repository whose queue is enumerated.
    expert: Restrict the listing to a single expert when provided.
    status: Restrict the listing to a single status value when provided.
    with_dedup_key: Add each job's dedup key to its descriptor; reading it costs one request read per job.

  Returns:
    A list of job descriptors, each carrying `expert`, `job_id`, `path`, and `status`, and, when
    `with_dedup_key` is set, `dedup_key` — the key the job was dispatched under, a string or a list of strings as
    written, or None when its request carries none or cannot be read.
  """

  # Contract:
  # One expert's queue folder that cannot be listed never hides the jobs of the other experts and
  # never makes the call raise: that expert contributes no jobs and the others are listed as usual.

  base = Path(repo) / JOBS_BASE
  out: list[dict] = []

  # guard: empty repo has no queue at all
  if not base.exists():
    return out
  experts = [ expert ] if expert else [ child.name for child in base.iterdir() if child.is_dir() ]
  for expert_name in experts:
    edir = base / expert_name

    # guard: expert filter may name a queue that has never seen a dispatch
    if not edir.exists():
      continue
    for jdir in _list_queue(repo, edir):
      # guard: only real bundles are queue entries
      if not is_job_bundle(jdir):
        continue
      entry_status = read_job_status(jdir)

      # guard: bundle in an unrecognised shape is dropped from the listing
      if entry_status is None:
        continue
      entry: dict[str, str | list[str] | None] = {
        JobCollectKey.EXPERT: expert_name, JobCollectKey.JOB_ID: jdir.name, JobCollectKey.PATH: str(jdir),
        JobCollectKey.STATUS: entry_status,
      }

      # a caller-supplied status filter keeps only matching bundles
      if status and entry[JobCollectKey.STATUS] != status:
        continue

      # the key is read only on request — it costs one request read per listed bundle
      if with_dedup_key:
        entry[JobCollectKey.DEDUP_KEY] = _read_dedup_key(jdir)
      out.append(entry)
  return out


def _read_dedup_key(jdir: Path) -> str | list[str] | None:
  """
  Read the dedup key a job bundle was dispatched under.

  Args:
    jdir: Path to the bundle directory.

  Returns:
    The request's dedup key — a string, or a list of strings as written — or None when the request carries none,
    carries a value of another shape, or cannot be read.
  """
  try:
    request = json.loads((jdir / JobFile.REQUEST).read_text(encoding = "utf-8"))
  except (OSError, ValueError):
    # `ValueError` covers both a JSON syntax error and bytes that are not UTF-8 text
    return None

  # guard: a request that is not an object carries no key
  if not isinstance(request, dict):
    return None
  dedup_key = request.get(JobRequestKey.DEDUP_KEY)

  # a string key and a list of string keys are returned as written; any other value is no key
  if isinstance(dedup_key, str) or (isinstance(dedup_key, list) and _held_keys(dedup_key) == tuple(dedup_key)):
    return dedup_key
  return None


def read_job_status(jdir: Path) -> str | None:
  """
  Classify a job-bundle directory into its current status value.

  Args:
    jdir: Path to the bundle directory to classify.

  Returns:
    `"cancelled"`, `"dead"`, `"failed"`, `"deferred"`, `"done"`, `"active"`,
    or `"queued"` when the bundle matches one of the recognised marker
    shapes, or None when the bundle is in an unrecognised shape.
  """

  # Domain(runtime.jobs):
  # # Job status precedence among terminal and in-flight markers
  # A dispatched job carries a small set of terminal and in-flight markers, and more than one
  # can be present on the same bundle at once. Cancellation is an operator decision and always
  # wins over every other marker, including a job that already finished; a permanently failed
  # bundle marked dead is reported as dead even if it also carries a finished response; and a
  # finished bundle's status is not "done" by itself — it is read from the response it produced.
  # Among bundles that have not finished at all, one with a claimed worker is active and one
  # without is still queued.

  # cancellation is a terminal operator decision — it outranks every other marker
  if (jdir / JobMarker.CANCELLED).exists():
    return JobStatus.CANCELLED

  # a permanently failed bundle reads as dead even when it also carries a finished response
  if (jdir / JobMarker.DEAD).exists():
    return JobStatus.DEAD

  # a finished bundle's status is the one its response reports, not a bare "done"
  if (jdir / JobMarker.DONE).exists():
    return classify_response(read_response(jdir))

  # an unfinished armed bundle is active once a worker claimed it, queued until then
  if (jdir / JobMarker.READY).exists():
    if (jdir / JobMarker.PID).exists():
      return JobStatus.ACTIVE
    return JobStatus.QUEUED

  # no recognised marker shape
  return None


def cancel_job(repo: Path, expert: str, job_id: str) -> None:
  """
  Cancel a job: stop its executor immediately and mark the bundle `CANCELLED`.

  The bundle directory (request, response, source, context, result,
  transcript) stays on disk for operator post-mortem; the standard
  cleanup window for failed jobs removes it later. The `READY` marker is
  removed and `CANCELLED` is placed, so the pump never picks the job up
  and the dedup key it may hold is released for a fresh dispatch.

  When the bundle carries a live `PID` marker (the pump worker that
  claimed the job), the worker's child process groups — the spawned
  executor runs in its own session — are terminated first, then the
  worker's own group, each with a SIGTERM → grace → SIGKILL escalation.

  Guarantees:
    - Idempotent: calling on a non-existent or already-cancelled bundle is a no-op.

  Notes:
    - Closes the job's waiting error-ledger incident, an operator-escalated one included, as `cancelled`.

  Args:
    repo: Absolute path to the repository that hosts the job queue.
    expert: Expert name as registered in `lazy.settings.json[experts]`.
    job_id: Identifier of the job to cancel.
  """

  # Contract:
  # Cancelling a job MUST be idempotent: calling this on a non-existent or
  # already-cancelled bundle is a no-op, never an error.

  bundle_dir = job_dir(repo, expert, job_id)

  # guard: bundle never existed or was already removed
  if not bundle_dir.exists():
    return

  # CANCELLED lands before the kill so a worker outcome-path racing the signal
  # finds the terminal marker already in place
  (bundle_dir / JobMarker.CANCELLED).touch()

  # the claimant that still runs the job is stopped
  pid_file = bundle_dir / JobMarker.PID
  if pid_file.exists():
    try:
      pid = int(pid_file.read_text(encoding = "utf-8").strip())
    except (OSError, ValueError):
      pid = None
    if pid is not None:
      _stop_claimant(pid)
  (bundle_dir / JobMarker.READY).unlink(missing_ok = True)

  # a cancelled job is never run again, so whatever incident it still has open is closed now — after the stop, so
  # the failure its claimant records while being stopped closes too
  close_job_incident(repo, expert, job_id, IncidentResolution.CANCELLED)


def _stop_claimant(pid: int) -> None:
  """
  Terminate a job's claimant worker and its spawned executor.

  The PID marker names the pump worker; the executor it spawned runs in
  its own session (separate process group), so killing the worker's
  group alone would orphan a still-running executor. Child pids are
  enumerated first (via `pgrep -P`), each child's group is torn down,
  then the worker's own group — every kill escalating SIGTERM → grace →
  SIGKILL.

  Args:
    pid: OS process id recorded in the bundle's PID marker.
  """
  # guard: claimant already gone — nothing left to signal (children were reparented; the
  # spawned executor exits on its own once its stdout consumer disappeared)
  try:
    os.kill(pid, 0)
  except (ProcessLookupError, PermissionError):
    return
  child_pids: list[int] = []
  try:
    out = subprocess.run(
      [ "pgrep", "-P", str(pid) ], capture_output = True, text = True,
      timeout = _PGREP_TIMEOUT_SEC, check = False, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    ).stdout
    child_pids = [ int(line) for line in out.split() if line.strip().isdigit() ]
  except (OSError, subprocess.TimeoutExpired):
    # no pgrep on this host: only the worker group itself is killed
    pass
  for target in [ *child_pids, pid ]:
    _kill_group(target)


def _kill_group(pid: int) -> None:
  """
  Terminate one process group with a SIGTERM → grace → SIGKILL escalation.

  Args:
    pid: Any process id inside the group to tear down.
  """
  # PermissionError ranks with ProcessLookupError throughout: a group we may not signal
  # (or a zombie-only group, which macOS reports as EPERM) is one we are done with
  try:
    pgid = os.getpgid(pid)
  except (ProcessLookupError, PermissionError):
    return
  try:
    os.killpg(pgid, signal.SIGTERM)
  except (ProcessLookupError, PermissionError):
    return
  deadline = time.time() + _CANCEL_KILL_GRACE_SEC
  while time.time() < deadline:
    # probe the GROUP, not the pid — an unreaped zombie keeps os.kill(pid, 0) succeeding
    # forever, which would burn the whole grace window on an already-dead executor
    try:
      os.killpg(pgid, 0)
    except (ProcessLookupError, PermissionError):
      return
    time.sleep(_KILL_POLL_SEC)

  # the grace window expired with the group still alive — SIGTERM was ignored, escalate to SIGKILL
  try:
    os.killpg(pgid, signal.SIGKILL)
  except (ProcessLookupError, PermissionError):
    pass


def close_job_incident(repo: Path, expert: str, job_id: str, resolution: str) -> bool:
  """
  Close a job's incident when it is still open or waiting for an operator.

  Notes:
    - Reads the error journal and, for a waiting incident, appends one closing event to it; a journal that cannot be
      read raises nothing and leaves the incident as it stands.

  Args:
    repo: Absolute path to the repository that hosts the job queue.
    expert: Expert name the job belongs to.
    job_id: Identifier of the job.
    resolution: The resolution the closing event records.

  Returns:
    True when a closing event was written, False when the job has no waiting incident.
  """
  return error_ledger.resolve_if_open(
    Path(repo), f"{_JOB_INCIDENT_PREFIX}{expert}/{job_id}", resolution = resolution, needs_operator = True,
    expert = expert, job_id = job_id,
  )


def consume_job(repo: Path, expert: str, job_id: str) -> None:
  """
  Mark a job's response as applied or explicitly discarded by its consumer.

  After this call, the job is invisible to two lookup paths: the
  pre-dispatch duplicate-detection check in `dispatch_job` no longer
  blocks fresh dispatches that share the same dedup key, and
  consumer-side lookups that scan job bundles by dedup key treat the
  job as if it were absent so a fresh dispatch happens on the next tick
  instead of re-reading the stale response.

  The bundle directory itself stays on disk until the standard cleanup
  TTL in the pump removes it; its forensic contents remain available
  for operator post-mortem during that window.

  Lifecycle separation: `DONE` is the producer-side signal (the pump
  wrote `response.json`) while `CONSUMED` is the consumer-side signal
  (whoever read the response is finished with it). They can land at
  different times; between DONE and CONSUMED the response is reachable
  to the consumer's lookup, and after CONSUMED it is no longer relevant
  for dedup or re-read.

  Guarantees:
    - Once consumed, the job is invisible to `dispatch_job`'s pre-dispatch dedup check and to
      any consumer-side lookup by dedup key, so a fresh dispatch under the same key is free to run.
    - Idempotent: a second call on the same job is a no-op and records nothing in the unpushed-consumes ledger,
      so a consume that was already published is never listed again.
    - A consume that cannot be recorded in the unpushed-consumes ledger raises `OSError` and does not mark the
      job consumed, so a marker written by this call always has its ledger entry until the publish settles or
      rolls it back.

  Notes:
    - On a job not yet marked consumed, records `<expert>/<job_id>` in the unpushed-consumes ledger
      (`RuntimeFile.CONSUMED_UNPUSHED`, at `.runtime/consumed-unpushed.log`) first, then marks the job
      consumed; a call on a job already marked consumed records and writes nothing. The runtime daemon settles
      that entry after a successful publish, and rolls it back — removing the `CONSUMED` marker again —
      when the publish instead discards the tick on a rebase conflict, so the job is consumed anew on a
      later tick.
    - When the job ended in a failure for good — finished with a failed response, or marked dead — its waiting
      error-ledger incident, an operator-escalated one included, is closed as `consumed`; a job that succeeded keeps
      any incident it carries.

  Args:
    repo: Absolute path to the repository that hosts the job queue.
    expert: Expert name as registered in `lazy.settings.json[experts]`.
    job_id: Identifier of the job to retire.

  Raises:
    OSError: If the entry in the unpushed-consumes ledger cannot be written; the job is then not marked consumed.
    OSError: If the entry was written but the `CONSUMED` marker cannot be created in the bundle folder, for example
      because it is not writable; the ledger then holds the entry while the job is not marked consumed.
  """

  # Contract:
  # Once `consume_job` has been called on a job, it MUST become invisible to `dispatch_job`'s
  # dedup check and to any consumer lookup by dedup key, so a fresh dispatch under the same
  # key is free to run again. A second call on the same job MUST be a no-op, the unpushed-consumes
  # ledger included: a repeat call on a consumed job records nothing. A publish rollback removes the
  # markers of the consumes the ledger lists, so a consume that was already published MUST NEVER be
  # listed again.

  # Contract:
  # A consume that cannot be recorded in the unpushed-consumes ledger raises `OSError` and MUST NOT
  # mark the job consumed. A marker written by this call therefore always has its ledger entry until
  # the publish settles or rolls back, so a caller that sees the call raise can roll its own work back
  # knowing the job is still unconsumed. A job whose consume was published and settled is consumed
  # and has no entry; a repeat call adds none.

  # Domain(runtime.jobs):
  # # Producer-done versus consumer-done job lifecycle
  # A job's finished response and a caller's acknowledgment that it read that response are two
  # separate facts, recorded by two separate markers, and they are allowed to land at different
  # times. Between the two, the response stays reachable to a lookup by dedup key exactly as if
  # the job were still unfinished — a fresh dispatch under the same key is refused — because
  # nobody has yet said the answer was used. Once the caller acknowledges it, the job stops
  # mattering for that lookup and a later dispatch under the same key is free to run again.

  bundle_dir = job_dir(repo, expert, job_id)

  # guard: caller may consume a job that no longer exists on disk
  if not bundle_dir.exists():
    return

  # guard: the job is already consumed — a repeated call records nothing, so a later rollback cannot take
  # back the marker of a consume whose commit was already published. The check keys on the marker, never
  # on the ledger: an entry without a marker is a consume cut short, and this call completes it
  if (bundle_dir / JobMarker.CONSUMED).exists():
    return

  # the marker lands before the commit carrying the consumed result is published; the ledger is
  # what lets the daemon take the marker back off when that commit is discarded on a push conflict.
  # The ledger entry is written first: an entry without a marker costs one harmless rollback, a
  # marker without an entry could never be taken back
  # waiver: stdlib file-mode / encoding literals, not domain constants
  with (
    _unpushed_consumes_lock(repo),
    (Path(repo) / RuntimeFile.CONSUMED_UNPUSHED).open("a", encoding = "utf-8") as fh,
  ):
    fh.write(f"{expert}/{job_id}\n")
  (bundle_dir / JobMarker.CONSUMED).touch()

  # Domain(runtime.incidents):
  # # A failed job's incident closes when its owner takes the result
  # A job that ended in a failure for good, or died, keeps its incident open while nobody has looked at the result.
  # Once the owner that queued the job collects that result, the failure has reached the one who acts on it, and
  # the incident closes, an operator-escalated one included. A job that succeeded keeps any warning it carries
  # until it is cleaned up.

  # a job that ended in a failure for good is settled by its owner taking the result
  if (bundle_dir / JobMarker.DEAD).exists() or (
      (bundle_dir / JobMarker.DONE).exists() and classify_response(read_response(bundle_dir)) == JobStatus.FAILED):
    close_job_incident(repo, expert, job_id, IncidentResolution.CONSUMED)


def read_unpushed_consumes(repo: Path) -> list[str]:
  """
  Return every job identifier consumed since the last successful publish.

  Each entry names a job that `consume_job` marked consumed before its commit reached the remote, so a
  publish attempt can tell what it is about to settle or roll back.

  Args:
    repo: Absolute path to the repository that hosts the job queue.

  Returns:
    The `<expert>/<job_id>` entries in the order they were first recorded, with duplicates removed. An
    empty list when nothing has been consumed since the last publish.
  """
  ledger = Path(repo) / RuntimeFile.CONSUMED_UNPUSHED

  # guard: no ledger — nothing has been consumed since the last publish
  if not ledger.exists():
    return []
  # waiver: stdlib encoding literal, not a domain constant
  return list(dict.fromkeys(
    line.strip() for line in ledger.read_text(encoding = "utf-8").splitlines() if line.strip()
  ))


def settle_unpushed_consumes(repo: Path, entries: list[str]) -> None:
  """
  Drop the given entries from the unpushed-consume record, keeping every other entry.

  Args:
    repo: Absolute path to the repository that hosts the job queue.
    entries: The `<expert>/<job_id>` entries to drop, as returned by `read_unpushed_consumes`.
  """
  settled = set(entries)

  # the read and the rewrite share one lock so an append from another process is never dropped
  with _unpushed_consumes_lock(repo):
    _write_unpushed_consumes(repo, [ entry for entry in read_unpushed_consumes(repo) if entry not in settled ])


def rollback_unpushed_consumes(repo: Path) -> list[str]:
  """
  Undo every consume recorded since the last successful publish.

  Reverts each job's `consume_job` marker so a job whose publish commit was discarded no longer looks
  already handled on disk, then clears the record.

  Notes:
    - A job whose bundle directory is already gone is left as is; nothing is treated as an error.

  Args:
    repo: Absolute path to the repository that hosts the job queue.

  Returns:
    The `<expert>/<job_id>` entries that were processed, in the order they were read from the record.
  """
  # the read, the unmarking, and the clear share one lock so an append from another process is
  # never dropped
  with _unpushed_consumes_lock(repo):
    entries = read_unpushed_consumes(repo)

    # a job whose bundle the runtime sweep already removed has nothing left to unmark
    for entry in entries:
      expert, _, job_id = entry.partition("/")
      (job_dir(repo, expert, job_id) / JobMarker.CONSUMED).unlink(missing_ok = True)
    _write_unpushed_consumes(repo, [])
  return entries


@contextmanager
def _unpushed_consumes_lock(repo: Path) -> Iterator[None]:
  """
  Hold the unpushed-consume record locked for the duration of the `with` block.

  Serializes an append from `consume_job` against the read-and-rewrite done by
  `settle_unpushed_consumes` and `rollback_unpushed_consumes`, so the two never interleave across
  separate processes. The lock is released on exit, including when the block exits via an exception.

  Args:
    repo: Absolute path to the repository that hosts the job queue.

  Yields:
    Nothing; the caller's code runs while the lock is held.
  """
  ledger = Path(repo) / RuntimeFile.CONSUMED_UNPUSHED
  ledger.parent.mkdir(parents = True, exist_ok = True)
  # waiver: lock-file suffix and stdlib file-mode / encoding literals, not domain constants
  with ledger.with_suffix(".lock").open("w", encoding = "utf-8") as lock:
    # closing the descriptor on exit — normal or by exception — releases the lock
    fcntl.flock(lock, fcntl.LOCK_EX)
    yield


def _write_unpushed_consumes(repo: Path, entries: list[str]) -> None:
  """
  Rewrite the unpushed-consume record to contain exactly the given entries.

  Args:
    repo: Absolute path to the repository that hosts the job queue.
    entries: The `<expert>/<job_id>` entries to write, one per line, replacing the previous contents.
  """
  # the crash-safe rewrite is the same one the daemon's own state file relies on
  runtime_state.atomic_write_text(
    Path(repo) / RuntimeFile.CONSUMED_UNPUSHED, "".join(f"{entry}\n" for entry in entries),
  )


def _is_blocked(jdir: Path) -> bool:
  """
  Tell whether a finished job was closed as blocked because the sandbox refused one of its checks.

  Args:
    jdir: The job's bundle directory.

  Returns:
    True when the job's response reports an error of the sandbox-denied category; False for every other response,
    a missing one included.
  """
  error = read_response(jdir).get(JobResponseKey.ERROR)
  return isinstance(error, dict) and error.get(JobResponseKey.CATEGORY) == JobErrorCategory.SANDBOX_DENIED


def retire_completed_jobs(repo: Path, expert: str, dedup_key: str) -> list[str]:
  """
  Retire every completed job bundle that holds the given dedup key.

  A job holds the key when its own key equals the string or its list of keys contains it. Marks each matching
  finished job as consumed so a later dispatch for the same key is no longer refused as already-queued. A
  fire-and-forget dispatcher whose jobs no other party consumes calls this before it re-dispatches, so a finished
  prior attempt stops blocking the retry. In-flight bundles, bundles already retired, bundles marked dead, and
  blocked bundles are left untouched.

  Guarantees:
    - A blocked bundle, a finished job whose response reports an error of the sandbox-denied category, is never
      retired: it waits for the operator and keeps holding its dedup key, so a later dispatch under that key still
      answers `already-queued` until the operator cancels the job.
    - Every other finished job holding the key is retired, whether its own key equals the string or its list of
      keys contains it.

  Notes:
    - An expert queue folder that cannot be listed is read as empty and opens an incident in the error ledger of
      `repo`; a later clean listing closes it.

  Args:
    repo: Absolute path to the repository that hosts the job queue.
    expert: Expert name as registered in `lazy.settings.json[experts]`.
    dedup_key: Dedup key whose finished bundles are retired.

  Returns:
    The ids of the retired jobs, in directory-iteration order.

  Raises:
    OSError: If a job's consume cannot be recorded; the jobs before it are already retired, that job and
      the ones after it are not.
  """

  # Contract:
  # A finished job whose response reports an error of the sandbox-denied category is blocked and MUST NEVER be
  # retired: it waits for the operator, keeps holding its dedup key, and a later dispatch under that key still
  # answers `already-queued` until the operator cancels the job. Every other finished job holding the key is retired,
  # whether its own key equals the string or its list of keys contains it.

  # the ids retired by this pass, collected in directory-iteration order
  retired: list[str] = []
  edir = Path(repo) / JOBS_BASE / expert

  # guard: no bundles for this expert yet — nothing to retire
  if not edir.exists():
    return retired
  for jdir in _list_queue(repo, edir):
    # guard: only real bundles are queue entries
    if not is_job_bundle(jdir):
      continue

    # guard: only finished bundles are eligible — never retire an in-flight job
    if not (jdir / JobMarker.DONE).exists():
      continue

    # guard: bundle already retired by a prior consumer pass
    if (jdir / JobMarker.CONSUMED).exists():
      continue

    # guard: dead bundles are the dead-job collector's responsibility
    if (jdir / JobMarker.DEAD).exists():
      continue

    # guard: a job the sandbox blocked waits for the operator, so it keeps holding its key against a re-run
    if _is_blocked(jdir):
      continue
    req_file = jdir / JobFile.REQUEST

    # guard: bundle missing request.json is malformed and cannot match
    if not req_file.exists():
      continue
    try:
      existing = json.loads(req_file.read_text(encoding = "utf-8"))
    except (OSError, ValueError):
      # `ValueError` covers both a JSON syntax error and bytes that are not UTF-8 text
      continue

    # guard: a request that is not an object carries no key and cannot match
    if not isinstance(existing, dict):
      continue
    if dedup_key in _held_keys(existing.get(JobRequestKey.DEDUP_KEY)):
      consume_job(repo, expert, jdir.name)
      retired.append(jdir.name)
  return retired


def completed_dedup_jobs(repo: Path, expert: str) -> list[dict]:
  """
  List finished, unconsumed bundles for an expert that carry a dedup key.

  Lets a dispatcher that keeps its source artifact outside the bundle reconcile finished work against its input
  store: drain the input whose job succeeded, and leave the input whose job failed parked behind its
  still-unconsumed bundle so the dedup key keeps it from being re-dispatched. Success is never inferred from
  silence — a response that omits its outcome counts as failed.

  Notes:
    - An expert queue folder that cannot be listed is read as empty and opens an incident in the error ledger of
      `repo`; a later clean listing closes it.

  Args:
    repo: Absolute path to the repository that hosts the job queue.
    expert: Expert name as registered in `lazy.settings.json[experts]`.

  Returns:
    A list of `{job_id, dedup_key, dedup_fingerprint, status, category, age_sec, message, outcome}` dicts in
    directory-iteration order; `dedup_key` is returned as written, a string or a list of strings, and `outcome`
    holds the outcome tokens of the response in declaration order, empty when it declares none.
  """
  out: list[dict] = []
  edir = Path(repo) / JOBS_BASE / expert

  # guard: no bundles for this expert yet
  if not edir.exists():
    return out
  for jdir in _list_queue(repo, edir):
    # guard: only real bundles are queue entries
    if not is_job_bundle(jdir):
      continue

    # guard: only finished bundles are reconcilable
    if not (jdir / JobMarker.DONE).exists():
      continue

    # guard: already retired by a prior reconcile pass
    if (jdir / JobMarker.CONSUMED).exists():
      continue

    # guard: dead bundles are the dead-job collector's responsibility
    if (jdir / JobMarker.DEAD).exists():
      continue
    req_file = jdir / JobFile.REQUEST

    # guard: bundle missing request.json is malformed and carries no key
    if not req_file.exists():
      continue
    try:
      req = json.loads(req_file.read_text(encoding = "utf-8"))
    except (OSError, ValueError):
      # `ValueError` covers both a JSON syntax error and bytes that are not UTF-8 text
      continue

    # guard: a request that is not an object carries no key
    if not isinstance(req, dict):
      continue
    dedup_key = req.get(JobRequestKey.DEDUP_KEY)

    # guard: only keyed bundles are reconcilable against an external input store
    if dedup_key is None:
      continue
    resp = read_response(jdir)
    error = resp.get(JobResponseKey.ERROR)
    category = error.get(JobResponseKey.CATEGORY) if isinstance(error, dict) else None
    message = error.get(JobResponseKey.MESSAGE) if isinstance(error, dict) else None

    # the DONE marker is stamped when the pump wrote the response — the bundle's finish time
    out.append({
      JobCollectKey.JOB_ID:    jdir.name,
      JobCollectKey.DEDUP_KEY: dedup_key,
      # absent on bundles dispatched before fingerprints existed — consumers read that as "unknown"
      JobCollectKey.DEDUP_FINGERPRINT: req.get(JobRequestKey.DEDUP_FINGERPRINT),
      JobCollectKey.STATUS:    classify_response(resp),
      JobCollectKey.CATEGORY:  category,
      JobCollectKey.AGE_SEC:   max(0.0, time.time() - (jdir / JobMarker.DONE).stat().st_mtime),
      JobCollectKey.MESSAGE:   message if isinstance(message, str) else None,
      JobCollectKey.OUTCOME:   outcome_tokens(resp),
    })
  return out
