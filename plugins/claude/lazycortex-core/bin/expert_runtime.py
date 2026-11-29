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
from job_response import classify_response, is_job_bundle, read_response  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import (  # pylint: disable=import-error
  load_section, load_tracked_section, resolve_agent_model_tier, save_section,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_install_phases import ensure_self_ignoring_dir  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_env import resolve_provider, validate_expert_model  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  BOT_EMAIL_DOMAIN,
  HookName, IncidentActor, IncidentKey, IncidentKind, IncidentPhase, JobCollectKey, JobConfigKey,
  JobFile,
  JobIODir, JobMarker, JobRequestKey, JobResponseKey, JobStatus,
  RepoDir, RoutineKey, RuntimeFile, SettingsFile, SettingsKey, WorkspaceMode,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import NotRequired

  from collections.abc import Iterator, Sequence


JOBS_BASE = ".experts/.jobs"
# Grace between SIGTERM and SIGKILL when cancel_job tears down a claimed job's processes.
_CANCEL_KILL_GRACE_SEC = 5.0
# Wall-clock cap for the pgrep child-enumeration subprocess in _stop_claimant.
_PGREP_TIMEOUT_SEC = 10
# Poll interval while waiting out the SIGTERM grace window in _kill_group.
_KILL_POLL_SEC = 0.1
# The key of a manifest entry that names its path — the same key a request and a response entry carry.
_ENTRY_PATH = "path"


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
PROTECTED_ROUTINES = { "lazy-expert.pump", "lazy-runtime.doctor" }

# Default config of the expert pump, the routine that spawns one queued expert job per tick.
DEFAULT_EXPERT_PUMP: _RoutineDefaults = {
  "name":         "lazy-expert.pump",
  "command":      [ "lazycortex-core", "expert-pump-once" ],
  "interval_sec": 5,
  # pump processes at most one Claude spawn per invocation; the daemon kills
  # the pump (and the Claude child) after this many seconds. Subsequent jobs
  # land on subsequent pump ticks. The 30-min ceiling accommodates long-running
  # specialists (historian / interpreter on rich documents); raise further
  # only when consistently hitting timeout in normal operation.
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


# Which keys of a built-in routine this plugin corrects on every bootstrap, and which it only
# ever fills in when absent (`reconcile_routine`'s ownership split).
#
# The interval routines declared above declare nothing owned. Every key their defaults carry —
# `interval_sec`, `timeout_sec`, `priority`, `hooks_enabled`, `ignore_halt` — is a cadence or a
# posture the operator is expected to retune, and `command` is one the operator may repoint at a
# wrapper of their own; correcting any of them would overwrite an answer rather than a stale
# shape. The autocheckup owns only `type`: the typed dispatch shape is what the daemon reads to
# decide how to run the entry at all, and an entry that predates the typed shape is unrunnable
# without it. Its `cron` is the operator's cadence, and its `expert` / `request` stay theirs too.
_BUILTIN_MANAGED: tuple[str, ...] = ()
_AUTOCHECKUP_MANAGED = ( "type", )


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
  # waiver: routine_types imports expert_runtime at module level; importing it here at call time breaks the
  # load cycle a module-level import would close
  # waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
  from routine_types import ROUTINE_PROTOCOLS_ENV, parse_routine_protocols_env  # pylint: disable=import-error

  # env first so the routine's own protocols lead the list a plugin dispatcher extends
  merged: list[str] = []
  for ref in [ *parse_routine_protocols_env(os.environ.get(ROUTINE_PROTOCOLS_ENV)), *(protocols or []) ]:
    if ref not in merged:
      merged.append(ref)
  return merged


def _list_queue(edir: Path) -> list[Path]:
  """
  List the entries of one expert's queue folder, yielding nothing when the folder cannot be listed.

  Notes:
    - A folder that cannot be listed is named on stderr.

  Args:
    edir: The expert's queue folder.

  Returns:
    The folder's entries, or an empty list when listing it raises an OS error.
  """
  # one expert's unlistable folder must not stop a scan that also serves the other experts
  try:
    return list(edir.iterdir())
  except OSError as error:
    sys.stderr.write(f"expert queue {edir.name} cannot be listed: {type(error).__name__}: {error}\n")
    return []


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
    The key the entry's request carries when the entry is an active job: queued and neither dead, consumed nor
    cancelled. `None` for an entry that is not an active job, and for a request that is missing, is not a JSON
    object, or carries no key.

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


def _refuse_inline_clash(label: str, inline: dict[str, str] | None, paths: list[str]) -> None:
  """
  Refuse an inline file named like the copy a claim would make of a declared entry of the same bucket.

  Args:
    label: The bucket's name in the bundle, used in the refusal message.
    inline: The bucket's inline files, filename mapped to text, or `None` when there are none.
    paths: The declared manifest paths of the same bucket.

  Raises:
    ValueError: If an inline filename equals a declared entry's basename or its `<parent>-<name>` form.
  """
  # guard: a bucket without inline files has nothing a claim could overwrite
  if not inline:
    return

  # a declared path may not exist yet and its kind is unknown until the claim, so both names a claim could
  # copy it under count: the basename of a file entry and the `<parent>-<name>` of a directory entry
  for path in paths:
    entry = Path(path)
    for copy_name in ( entry.name, f"{entry.parent.name}-{entry.name}" ):
      # guard: the claim's copy would overwrite the inline file, and a re-claim would then remove it
      if copy_name in inline:
        raise ValueError(
          f"{label}_inline file {copy_name!r} has the name the claim copies the declared {label} path "
          f"{path!r} under (a file entry's basename or a directory entry's '<parent>-<name>')"
        )


def dispatch_job(repo: Path,
                 expert: str,
                 payload: dict,
                 *,
                 protocols: list[str] | None = None,
                 source: list[dict] | None = None,
                 context: list[dict] | None = None,
                 source_inline: dict[str, str] | None = None,
                 context_inline: dict[str, str] | None = None,
                 result: list[dict] | None = None,
                 job_id: str | None = None,
                 dedup_key: str | None = None,
                 dedup_fingerprint: str | None = None,
                 can_commit_in_repo: bool | None = None,
                 halt_exempt: bool = False,
                 allow_no_commit: bool = False) -> dict:
  """
  Create one job bundle atomically and queue it for the pump.

  Writes `request.json` and `config.json` — the latter recording the `source`/`context`
  paths, as plain path strings, for the pump to copy later — plus any inline `source/`, `context/`, and
  `result/` content, in pump-safe order, and touches the `READY` marker last so the pump
  never observes a partial bundle.

  When `dedup_key` is set and an active job for the same `(expert, key)`
  pair already exists, no new bundle is written and `already-queued` is
  returned. An "active" job is one with `READY` present and neither
  `DEAD`, `CONSUMED` nor `CANCELLED` markers — a job that has `response.json` (DONE)
  but no `CONSUMED` is still active for dedup purposes. A bundle whose `request.json` is missing, or readable
  but not a JSON object, never counts as a match; one that cannot be read refuses the dispatch.

  Guarantees:
    - `source`, `context` and `result` are accepted only as lists of `{"path": "<string>"}` objects, and a
      `result` path only as `result/<filename>`; anything else is refused before any job bundle is written.
    - An inline file name of `source_inline` or `context_inline` that equals the copy name of a declared entry of
      the same bucket — the entry's basename, or its `<parent>-<name>` directory form — is refused with `ValueError`
      before any job bundle is written, so a claim can never overwrite or drop a file written at dispatch.
    - The `source/` and `context/` buckets an expert reads carry the work tree as it stands when
      the pump claims the job, never as it stood at dispatch; only `source_inline` and
      `context_inline` are written at dispatch, for content that exists in no file.
    - The expert's configured `provider` entry, and the explicit `model` of a provider-bound
      expert, are resolved and validated before any job bundle is written, so a misconfigured
      provider or a non-tier `model` fails the dispatch loudly rather than surfacing later
      inside the pump.
    - The job queue's root, `<repo>/.experts/`, gains its own self-ignoring `.gitignore` on
      first use, independent of any install phase having run.
    - With a `dedup_key` set, an expert queue folder that exists but cannot be listed, or a candidate job in it
      that cannot be looked at or read for any reason other than plainly not being there, refuses the dispatch
      with `OSError` and writes nothing, since an active job may already hold the key. Only a candidate that is
      not an active job, has no request, or has a readable request that is not a JSON object is skipped and
      never matches. A dispatch without a `dedup_key` is not affected.

  Notes:
    - Records a best-effort `unpinned_model` incident on the error ledger when the model
      resolution chain yields no pin, without blocking or altering the rest of the dispatch.
    - The protocols written to `config.json` are the dispatching routine's own, read from
      the `LAZYCORTEX_ROUTINE_PROTOCOLS` environment variable, followed by whatever the
      caller passed; a caller adds to the routine's list and cannot replace it.

  Args:
    repo: Absolute path to the repository that hosts the job queue.
    expert: Expert name as registered in `lazy.settings.json[experts]`.
    payload: JSON-serializable request body written as `request.json`.
    protocols: References the agent reads at spawn time on top of the dispatching
      routine's own; empty for a caller that adds nothing of its own.
    source: List of `{"path": "<repo-relative path>"}` objects (an optional `description` is ignored); the paths
      are recorded into `config.json` as plain strings under `source_paths`, and the pump
      copies them under `<job_dir>/source/` when it claims the job, a directory entry
      under `<parent-directory-name>-<directory-name>` and a file entry under its basename.
    context: List of `{"path": "<repo-relative path>"}` objects (an optional `description` is ignored); the paths
      are recorded into `config.json` as plain strings under `context_paths`, and the pump
      copies them under `<job_dir>/context/` when it claims the job, a directory entry
      under `<parent-directory-name>-<directory-name>` and a file entry under its basename.
    source_inline: Mapping of filename to text written under `<job_dir>/source/` at
      dispatch, for content that exists in no file; a name equal to the copy name of a `source` entry is refused.
    context_inline: Mapping of filename to text written under `<job_dir>/context/` at
      dispatch, for content that exists in no file; a name equal to the copy name of a `context` entry is refused.
    result: List of `{"path": "result/<filename>"}` objects (an optional `description` is ignored); an empty
      placeholder is created under `<job_dir>/result/` for each filename, for the agent to fill.
    job_id: Caller-computed deterministic identifier; a 12-hex slice of
      a fresh UUID is used when omitted.
    dedup_key: When set, embedded in the payload as `_dedup_key` and
      short-circuits to `already-queued` on a pre-existing match, and refuses the dispatch when the queue
      cannot be checked.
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

  Returns:
    `{job_id, queue_path}` on a fresh dispatch, or
    `{job_id, status: "already-queued"}` on a dedup hit.

  Raises:
    ProviderConfigError: If the expert's configured `provider` entry is missing, incomplete,
      or violates a naming constraint, or if a provider-bound expert pins an explicit `model`
      that is not a tier alias.
    ValueError: If the expert's configured git author email lies outside the bot email domain, or if `source`,
      `context` or `result` is not a list of `{"path": "<string>"}` objects, or a `result` path is not
      `result/<filename>`, or an inline file name collides with the copy name of a manifest entry of the same bucket.
    json.JSONDecodeError: If the repository's tracked or local settings file is not valid JSON.
    OSError: If `dedup_key` is set and the expert's queue folder exists but cannot be listed, or a job in it
      cannot be looked at or read for any reason other than its absence.
  """

  # Contract:
  # The `source/` and `context/` buckets an expert reads MUST carry the work tree as it stands
  # when the pump claims the job, never as it stood at dispatch — the declared paths are recorded
  # here as manifests and copied only at claim. The `source_inline` and `context_inline` buckets
  # are the sole exception: they carry content that exists in no file and are written now.

  # Contract:
  # `source`, `context` and `result` MUST be lists of `{"path": "<string>"}` objects — the one
  # shape a path entry has in a bundle, a request and a response alike. A dispatch carrying
  # anything else is refused with `ValueError` before any job bundle is written, so a malformed
  # manifest reaches the caller that built it instead of the pump that would later claim the job.

  # Contract:
  # An inline file name in `source_inline` or `context_inline` that equals the copy name of a declared entry of
  # the same bucket — the entry's basename, or its `<parent>-<name>` directory form — MUST be refused with
  # `ValueError` before any job bundle is written, so a claim can never overwrite or drop a file written at dispatch.

  # the manifests are checked first — nothing is on disk yet, so a refusal leaves no bundle behind
  source_paths = _parse_manifest_paths(JobIODir.SOURCE, source)
  context_paths = _parse_manifest_paths(JobIODir.CONTEXT, context)

  # an inline file may not take the name a claim copies a declared entry of its bucket under
  _refuse_inline_clash(JobIODir.SOURCE, source_inline, source_paths)
  _refuse_inline_clash(JobIODir.CONTEXT, context_inline, context_paths)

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
  # — and therefore a reason to skip a fresh dispatch — for as long as it has been queued and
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

  # dedup short-circuit: scan existing job bundles for a live `_dedup_key` match
  if dedup_key is not None:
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
        if holder == dedup_key:
          return { JobCollectKey.JOB_ID: jdir.name, JobCollectKey.STATUS: JobStatus.ALREADY_QUEUED }

  # resolve expert settings before any filesystem mutation so a misconfigured
  # expert surfaces at dispatch time rather than after partial setup
  expert_entry = resolve_expert_entry(repo, expert)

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
  entry_author = expert_entry.get(JobConfigKey.GIT_AUTHOR)
  # waiver: the expert-entry identity sub-key, owned by the lazy.settings contract, not a reusable domain key
  author_email = str(entry_author.get("email", "")) if isinstance(entry_author, dict) else ""

  # guard: an identity outside the reserved domain would read as an operator everywhere
  if author_email and not author_email.endswith(BOT_EMAIL_DOMAIN):
    raise ValueError(
      f"expert '{expert}': git_author.email {author_email!r} must end with "
      f"'{BOT_EMAIL_DOMAIN}' — an address outside that domain reads as an operator edit to "
      f"every bot-vs-operator check, so the expert would wake itself"
    )

  # Contract:
  # The expert's configured `provider` entry, and the explicit `model` of an expert bound to a
  # provider, MUST be resolved and validated before any job bundle filesystem mutation — a
  # misconfigured provider, or a provider-bound expert whose explicit `model` is not a tier alias,
  # raises `ProviderConfigError` here, with no bundle directory created and no `READY` marker touched.

  # provider: resolved and validated NOW so a misconfigured endpoint fails the dispatch
  # loudly, before READY — never at spawn time inside the pump
  provider_name = expert_entry.get(JobConfigKey.PROVIDER)
  provider = resolve_provider(repo, provider_name) if provider_name else None

  # a provider-bound expert's own model must be a tier alias, so the spawn's model passes the tier map
  if provider_name:
    validate_expert_model(provider_name, expert_entry.get(JobConfigKey.MODEL))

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
  if source_inline:
    (bundle_dir / JobIODir.SOURCE).mkdir(exist_ok = True)
    for fname, text in source_inline.items():
      (bundle_dir / JobIODir.SOURCE / fname).write_text(text, encoding = "utf-8")
  if context_inline:
    (bundle_dir / JobIODir.CONTEXT).mkdir(exist_ok = True)
    for fname, text in context_inline.items():
      (bundle_dir / JobIODir.CONTEXT / fname).write_text(text, encoding = "utf-8")
  if result_names:
    (bundle_dir / JobIODir.RESULT).mkdir(exist_ok = True)
    for fname in result_names:
      (bundle_dir / JobIODir.RESULT / fname).touch()

  # agent: solely the expert entry — every dispatchable agent, built-ins like
  # the doctor included, is registered in settings by the installer
  agent_ref = expert_entry.get(JobConfigKey.AGENT)

  # model: an explicit per-expert override wins verbatim; otherwise the agent's
  # tier from agent_models (same settings file). None is allowed to proceed but
  # is recorded loudly.
  model = expert_entry.get(JobConfigKey.MODEL) or resolve_agent_model(repo, agent_ref)
  if model is None:
    _record_unpinned_model(repo, expert, agent_ref, bundle_dir)

  # config.json derived purely from settings.experts[<expert>] plus the
  # protocols of the dispatching routine and the caller together; pump reads
  # this at spawn time
  cfg_blob = {
    JobConfigKey.AGENT:             agent_ref,
    JobConfigKey.PROTOCOLS:         _with_routine_protocols(protocols),
    # the pump copies these when it claims the job — recorded here rather than acted on now
    JobConfigKey.SOURCE_PATHS:      source_paths,
    JobConfigKey.CONTEXT_PATHS:     context_paths,
    JobConfigKey.ASPECTS:           list(expert_entry.get(JobConfigKey.ASPECTS) or []),
    JobConfigKey.ARGUMENTS:         dict(expert_entry.get(JobConfigKey.ARGUMENTS) or {}),
    JobConfigKey.GIT_AUTHOR:        expert_entry.get(JobConfigKey.GIT_AUTHOR, {}),
    JobConfigKey.MODEL:             model,
    JobConfigKey.PROVIDER:          provider,
    # Per-expert MCP allow-list: path(s) to explicit --mcp-config files. Owner
    # reads its own settings (dev.plugin-boundaries § 3); the spawn always runs
    # --strict-mcp-config so ambient operator MCP servers are never inherited —
    # a headless daemon spawn must not hang on interactive-auth server init.
    JobConfigKey.MCP_CONFIG:        expert_entry.get(JobConfigKey.MCP_CONFIG),
    # Per-expert hermetic settings scope (mirrors mcp_config sealing): which
    # setting sources the spawn loads. None → pump applies the project,local
    # default, so operator user-scope plugins/hooks never load headless.
    JobConfigKey.SETTING_SOURCES:   expert_entry.get(JobConfigKey.SETTING_SOURCES),
    # Per-expert workspace mode (`main`/`branch`): owner reads its own settings per
    # `dev.plugin-boundaries.md` § 3, same as every other operational key above. `main`
    # (the default) is today's behavior — the pump enforces nothing further.
    JobConfigKey.WORKSPACE:         expert_entry.get(JobConfigKey.WORKSPACE, WorkspaceMode.MAIN),
    # `can_commit_in_repo` override: an in-place dispatch (the consumer edits the file where it
    # lies) passes True so the apply expert may write and commit in place; a caller passing None
    # inherits the per-expert default (foreign execution, no-commit clause injected).
    JobConfigKey.CAN_COMMIT_IN_REPO: (
        can_commit_in_repo if can_commit_in_repo is not None
        else bool(expert_entry.get(JobConfigKey.CAN_COMMIT_IN_REPO, False))
    ),
  }

  # Halt exemption is stamped onto the bundle, never derived from the expert's name: the
  # dispatcher is the only party that knows its job IS the triage of the stuck condition. The
  # key is written only when claimed, so an ordinary bundle stays exactly as it was.
  if halt_exempt:
    cfg_blob[JobConfigKey.HALT_EXEMPT] = True

  # a commitless finish is stamped the same way: only the dispatcher knows that this run continues work whose
  # durable output already sits on the branch, so it may end with nothing new to commit. Absent means off.
  if allow_no_commit:
    cfg_blob[JobConfigKey.ALLOW_NO_COMMIT] = True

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

  # the payload is complete only once both reserved keys have had their say
  (bundle_dir / JobFile.REQUEST).write_text(json.dumps(out_payload, indent = 2), encoding = "utf-8")

  # READY touched LAST — atomic activation marker; pump treats READY presence
  # as "every other file in this bundle is valid and you can spawn now"
  (bundle_dir / JobMarker.READY).touch()

  # the caller gets the handle it needs to poll or consume this job later
  return { "job_id": job_id, "queue_path": str(bundle_dir) }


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
  """

  # Decision: return an empty dict for an unregistered expert, not raise at dispatch time — the missing agent
  # then surfaces through the pump's per-job error response, where operators already expect job failures.

  # look up the expert's registered settings block
  experts = load_section(Path(repo) / SettingsFile.REL, SettingsKey.EXPERTS)
  entry = experts.get(expert_name)
  return entry if isinstance(entry, dict) else {}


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
    IncidentKey.INCIDENT: f"unpinned:{expert}",
    IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.UNPINNED_MODEL,
    # waiver: closed-set cause literal shared with the routine-error classifier, not a reusable domain key
    IncidentKey.CAUSE: "config_violation",
    IncidentKey.ACTOR: IncidentActor.DISPATCHER,
    # waiver: severity literal from the error-ledger CLI vocabulary (error|warn), not a domain constant
    IncidentKey.SEVERITY: "warn",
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
    - An expert queue folder that cannot be listed is named on stderr and read as empty.

  Args:
    repo: Absolute path to the repository whose queue is enumerated.
    expert: Restrict the listing to a single expert when provided.
    status: Restrict the listing to a single status value when provided.
    with_dedup_key: Add each job's dedup key to its descriptor; reading it costs one request read per job.

  Returns:
    A list of job descriptors, each carrying `expert`, `job_id`, `path`, and `status`, and, when
    `with_dedup_key` is set, `dedup_key` — the key the job was dispatched under, or None when its request
    carries none or cannot be read.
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
    for jdir in _list_queue(edir):
      # guard: only real bundles are queue entries
      if not is_job_bundle(jdir):
        continue
      entry_status = read_job_status(jdir)

      # guard: bundle in an unrecognised shape is dropped from the listing
      if entry_status is None:
        continue
      entry: dict[str, str | None] = {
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


def _read_dedup_key(jdir: Path) -> str | None:
  """
  Read the dedup key a job bundle was dispatched under.

  Args:
    jdir: Path to the bundle directory.

  Returns:
    The request's dedup key, or None when the request carries none or cannot be read.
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
  return dedup_key if isinstance(dedup_key, str) else None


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
  pid_file = bundle_dir / JobMarker.PID
  if pid_file.exists():
    try:
      pid = int(pid_file.read_text(encoding = "utf-8").strip())
    except (OSError, ValueError):
      pid = None
    if pid is not None:
      _stop_claimant(pid)
  (bundle_dir / JobMarker.READY).unlink(missing_ok = True)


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


def retire_completed_jobs(repo: Path, expert: str, dedup_key: str) -> list[str]:
  """
  Retire every completed job bundle that shares the given dedup key.

  Marks each matching finished job as consumed so a later dispatch for the
  same key is no longer refused as already-queued. A fire-and-forget
  dispatcher whose jobs no other party consumes calls this before it
  re-dispatches, so a finished prior attempt stops blocking the retry.
  In-flight bundles, bundles already retired, and bundles marked dead are
  left untouched.

  Notes:
    - An expert queue folder that cannot be listed is named on stderr and read as empty.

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
  retired: list[str] = []
  edir = Path(repo) / JOBS_BASE / expert

  # guard: no bundles for this expert yet — nothing to retire
  if not edir.exists():
    return retired
  for jdir in _list_queue(edir):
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
    if existing.get(JobRequestKey.DEDUP_KEY) == dedup_key:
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
    - An expert queue folder that cannot be listed is named on stderr and read as empty.

  Args:
    repo: Absolute path to the repository that hosts the job queue.
    expert: Expert name as registered in `lazy.settings.json[experts]`.

  Returns:
    A list of `{job_id, dedup_key, dedup_fingerprint, status, category, age_sec, message}` dicts in
    directory-iteration order.
  """
  out: list[dict] = []
  edir = Path(repo) / JOBS_BASE / expert

  # guard: no bundles for this expert yet
  if not edir.exists():
    return out
  for jdir in _list_queue(edir):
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
    })
  return out


def register_routine(repo: Path, name: str, cfg: dict | None = None, *,
                     command: list[str] | None = None,
                     interval_sec: int | None = None,
                     timeout_sec: int | None = None,
                     priority: int | None = None,
                     ignore_halt: bool | None = None,
                     hooks_enabled: list[str] | None = None) -> None:
  """
  Persist a routine entry under the `routines` section.

  Two call shapes are supported. The typed shape passes a fully-formed
  `cfg` dict (with `type`, type-specific keys, and an optional shared
  block) and is the form used by every modern caller. The legacy shape
  passes `command` + `interval_sec` keyword arguments and is treated as
  equivalent to `type = "subprocess"`.

  An entry that fails schema validation is rejected and nothing is written. The entry lands in the tracked
  `lazy.settings.json`, and local-overlay routine entries are never leaked into the shared file.

  Args:
    repo: Absolute path to the repository whose settings file is updated.
    name: Routine name to register.
    cfg: Fully-formed routine config dict for the typed call shape.
    command: Subprocess command argv for the legacy call shape.
    interval_sec: Tick interval in seconds for the legacy call shape.
    timeout_sec: Optional per-tick timeout passed through to the cfg.
    priority: Ascending per-tick execution order; lower runs earlier;
      defaults to 100 when unset.
    ignore_halt: When true the routine runs even when the daemon is
      halted or the working tree is dirty — intended for recovery
      routines such as `lazy-runtime.doctor`.
    hooks_enabled: Short names of the lazycortex hooks allowed to run inside
      anything this routine spawns; absent leaves every hook silent.

  Raises:
    TypeError: When neither a typed `cfg` nor the legacy
      `command` + `interval_sec` pair is supplied.
    RoutineConfigError: When the resulting entry fails schema validation.
  """
  # waiver: routine_types imports expert_runtime at module level; importing it here at call time breaks the
  # load cycle a module-level import would close
  # waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
  from routine_types import validate_routine_entry  # pylint: disable=import-error
  if cfg is None:
    # guard: legacy shape requires both command and interval_sec
    if command is None or interval_sec is None:
      raise TypeError(
        "register_routine: pass `cfg` (typed shape), "
        "or pass `command` + `interval_sec` (legacy subprocess shape)"
      )
    cfg = { RoutineKey.COMMAND: list(command), RoutineKey.INTERVAL_SEC: interval_sec }
    if timeout_sec is not None:
      cfg[RoutineKey.TIMEOUT_SEC] = timeout_sec
  if priority is not None:
    cfg[RoutineKey.PRIORITY] = priority
  if ignore_halt is not None:
    cfg[RoutineKey.IGNORE_HALT] = ignore_halt
  if hooks_enabled is not None:
    cfg[RoutineKey.HOOKS_ENABLED] = list(hooks_enabled)
  validate_routine_entry(name, cfg)

  # load_tracked_section keeps local-overlay routine entries out of the
  # tracked file on save_section
  settings = Path(repo) / SettingsFile.REL
  routines = load_tracked_section(settings, SettingsKey.ROUTINES)
  routines[name] = cfg
  save_section(settings, SettingsKey.ROUTINES, routines)


def reconcile_routine(repo: Path,
                      name: str,
                      cfg: dict,
                      managed_fields: Sequence[str],
                      *,
                      dry_run: bool = False) -> str:
  """
  Register a routine, or bring an already registered one back to the shipped shape.

  Args:
    repo: Absolute path to the repository whose settings file is updated.
    name: Routine name, as it appears in the `routines` section.
    cfg: The shipped reference config the plugin would register today.
    managed_fields: The config keys this plugin owns, corrected on every call.
    dry_run: When True, report the status the call would return and write nothing.

  Returns:
    `registered` when the entry was absent, `refreshed` when an owned key or a missing key
    was written, or `unchanged` when the entry already matched.

  Raises:
    RoutineConfigError: When the resulting entry fails schema validation.
  """

  # Contract:
  # A key outside `managed_fields` that the registered entry already carries is NEVER
  # rewritten, whatever its value. A key inside `managed_fields` is ALWAYS set to the
  # shipped value, whatever the registered entry says.

  # Domain(runtime.routines):
  # # Who owns which value inside a registered routine
  # A routine's registration lives in the consumer's own configuration file, but not every value
  # in it is the consumer's. Some describe a choice only the operator can make — how often the
  # routine runs, which hooks it may wake. Others are the plugin's own knowledge, written there
  # because that is where the runtime reads them: the shape of the request it sends its expert,
  # the mask of paths it watches, the predicates it filters by. When a plugin changes its own
  # knowledge, a registration made before that change keeps describing the old shape forever,
  # because registration only ever skipped an entry that already existed. Declaring which keys
  # are the plugin's is what lets an update correct exactly those and leave the operator's
  # answers alone; anything the operator could reasonably have decided stays outside the list.

  # the tracked registration is the only safe basis for a write-back
  existing = load_tracked_section(Path(repo) / SettingsFile.REL, SettingsKey.ROUTINES).get(name)

  # nothing on record — the shipped entry is written whole
  if not isinstance(existing, dict):
    if not dry_run:
      register_routine(repo, name, dict(cfg))
    # waiver: this function's own documented return vocabulary, not a reusable cross-module key
    return "registered"

  # an owned key is corrected to the shipped value; every other shipped key is only filled in
  # when the entry never carried it, so an operator's own answer survives the update
  merged = dict(existing)
  for key, value in cfg.items():
    if key in managed_fields or key not in merged:
      merged[key] = value

  # a registration that already matches needs no write, so the settings file never churns
  if merged == existing:
    # waiver: this function's own documented return vocabulary, not a reusable cross-module key
    return "unchanged"
  if not dry_run:
    register_routine(repo, name, merged)
  # waiver: this function's own documented return vocabulary, not a reusable cross-module key
  return "refreshed"


def unregister_routine(repo: Path, name: str) -> None:
  """
  Remove a routine entry from the `routines` section.

  Built-in routines required by the expert runtime cannot be removed
  through this entry point — uninstall the plugin instead.

  Args:
    repo: Absolute path to the repository whose settings file is updated.
    name: Routine name to remove.

  Raises:
    ValueError: When `name` matches a protected built-in routine.
  """

  # Domain(runtime.daemon-loop):
  # # Built-in routines outlive per-repository configuration
  # A small set of routines are load-bearing for the runtime itself — without them nothing ever
  # dispatches work or recovers from a stuck state — so removing one through ordinary
  # configuration editing is not offered. Retiring a built-in routine is only possible by
  # retiring the plugin that ships it, never by editing one repository's settings.

  # guard: protected routines may only be removed by uninstalling the plugin
  if name in PROTECTED_ROUTINES:
    raise ValueError(
      f"cannot unregister built-in routine: {name}. "
      f"It is required by the expert runtime; uninstall the plugin instead."
    )

  # load_tracked_section: same reasoning as register_routine — only the
  # tracked layer participates in the load → modify → save round-trip
  settings = Path(repo) / SettingsFile.REL
  routines = load_tracked_section(settings, SettingsKey.ROUTINES)
  routines.pop(name, None)
  save_section(settings, SettingsKey.ROUTINES, routines)


def bootstrap_default_routines(repo: Path) -> str:
  """
  Register the built-in routines when absent.

  A key the defaults gained after the routine was first registered is filled in, since a
  repository installed before that key existed would otherwise never receive it. Intended to
  be called from the plugin install skill so the built-in routines exist and stay current
  after every fresh install or update.

  Guarantees:
    - Idempotent: never overwrites a value an existing routine already carries, including a
      value the operator explicitly set to empty or falsy, unless the key is one the built-in
      declares as its own (`_BUILTIN_MANAGED` / `_AUTOCHECKUP_MANAGED`).

  Args:
    repo: Absolute path to the repository whose settings file is updated.

  Returns:
    The strongest per-routine outcome: `registered` when any built-in was absent, else
    `refreshed` when any gained a key or had an owned key corrected, else `unchanged`.
  """

  # Contract:
  # A key already present on a registered built-in routine and NOT named in that routine's
  # managed-field list MUST NEVER be overwritten by this call, whatever its value — an explicit
  # empty or falsy value is the operator's decision, not a gap to backfill.

  # Domain(runtime.daemon-loop):
  # # Built-in routine default backfill guarantee
  # A built-in routine's own default configuration is allowed to grow new fields over time as
  # the runtime evolves, and every repository that registered the routine before a field existed
  # must still receive it — otherwise that repository is stuck on the shape it had at first
  # install forever. The backfill only ever adds a field the registered routine does not carry
  # at all; a field the operator already set, even to an empty or falsy value, is never touched,
  # because an explicit empty answer is a decision, not a gap. The one exception is a field the
  # built-in declares as its own knowledge rather than the operator's, which is corrected to the
  # shipped value on every call.

  # the repository's settings file both views below are read from
  settings = Path(repo) / SettingsFile.REL

  # two views, two questions: the merged one answers "is this routine configured at all",
  # the tracked one is the only safe basis for a write-back — reconciling an overlay-only
  # entry would copy the operator's private values into the shared file
  merged = load_section(settings, SettingsKey.ROUTINES)
  tracked = load_tracked_section(settings, SettingsKey.ROUTINES)
  outcomes: list[str] = []
  for entry in (DEFAULT_EXPERT_PUMP, DEFAULT_DOCTOR_TICK, DEFAULT_INDEX_GUARD, DEFAULT_RUNTIME_GC):
    # waiver: TypedDict access requires string-literal keys; constants break mypy literal-required
    name = str(entry["name"])

    # guard: configured only in the local overlay — writing the tracked layer would leave the
    # repository carrying the routine twice, so the operator's own copy is left to them
    if name in merged and name not in tracked:
      continue

    # the registry key lives outside the config body it keys, so it never reaches the entry
    # waiver: TypedDict iteration yields its own string-literal keys
    cfg = { key: value for key, value in entry.items() if key != "name" }
    outcomes.append(reconcile_routine(repo, name, cfg, _BUILTIN_MANAGED))

  # the weekly autocheckup rides the same reconcile discipline as the loop above, in the typed
  # (`schedule` + `expert`) shape the legacy `_RoutineDefaults` block cannot carry
  # unless configured only in the local overlay — writing the tracked layer would then leave the
  # repository carrying the routine twice, so the operator's own copy is left to them
  if not (DEFAULT_AUTOCHECKUP_NAME in merged and DEFAULT_AUTOCHECKUP_NAME not in tracked):
    outcomes.append(reconcile_routine(
      repo, DEFAULT_AUTOCHECKUP_NAME, dict(DEFAULT_AUTOCHECKUP_CFG), _AUTOCHECKUP_MANAGED))

  # the install skill reads one word for the whole set, so the strongest per-routine outcome wins
  # waiver: reconcile_routine's own documented return vocabulary, not a reusable cross-module key
  for word in ("registered", "refreshed"):
    if word in outcomes:
      return word
  # waiver: reconcile_routine's own documented return vocabulary, not a reusable cross-module key
  return "unchanged"
