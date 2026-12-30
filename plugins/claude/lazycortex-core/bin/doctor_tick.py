"""
Trigger for the autonomous runtime.doctor expert.

Pure-Python tick (no reasoning) that runs hourly. Decides whether the
daemon needs medical attention and, if so, dispatches a single
`runtime.doctor` expert job to the queue. The agent itself
performs every diagnosis + fix-or-give-up decision.

Before evaluating the triggers, a halt raised because the git remote could
not be reached — or a `git_local_failed` halt whose trigger was a git sync
step — is re-probed once it is an hour old and cleared when the remote
answers again — that class of halt describes a transient outage, not a
state a human has to resolve.

Trigger conditions (OR-joined):
1. `state.daemon_halted.reason == "uncommitted_changes"` and
   `halted_since` is at least 1 hour old — operator clearly is not
   coming to fix it manually, doctor takes over.
2. At least one `.experts/.jobs/<expert>/<job>/DEAD` marker exists
   with neither a sibling `diagnosis.json` nor a sibling `CONSUMED`
   marker — there's a dead job, not let go by its owner, waiting for
   retry-or-permanent-fail judgment.

When triggered, the tick gathers context (halt block, dead-job
inventory with their `dead.json` + `error.json` + tails of
`transcript.jsonl`, recent commit log) and dispatches a single doctor
job via `expert_runtime.dispatch_job`. Deduplication via
`dedup_key="doctor"` ensures we never queue a second concurrent
doctor — one runs at a time, period.
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
# pylint: disable-next=import-error
from constants import (HaltKey, HaltReason, IncidentKey, JobArtifact, JobFile, JobInputKey, JobInputKind,
                       JobMarker, JobRequestKey, SettingsFile, SettingsKey)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from frontmatter_parser import parse_frontmatter  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from expert_runtime import dispatch_job, retire_completed_jobs  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from job_response import is_job_bundle  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import recover  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from routine_types import routine_protocols  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from runtime_state import get_halted  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# Repo-relative root of the expert job tree scanned for dead jobs
JOBS_BASE = ".experts/.jobs"
# Minimum age of a halt, in seconds, before the doctor takes it over
DEAD_HALT_AGE_SEC = 3600
# Git remote probed to tell whether a remote-unreachable halt has cleared
REMOTE_NAME = "origin"
# Wall-clock cap, in seconds, on the remote reachability probe
REMOTE_PROBE_TIMEOUT_SEC = 15
# waiver: daemon trigger tokens as recorded in daemon_halted.triggered_by, not internal keys
GIT_SYNC_ACTORS = ( "_git_pre", "_git_post" )


def _dead_jobs_needing_doctor(repo: Path) -> list[dict]:
  """
  Return entries for every DEAD job directory that has been neither triaged nor let go by its owner.

  Args:
    repo: Absolute path to the repository root.

  Returns:
    A list of dicts with keys `expert`, `job_id`, and `jdir_rel` (the job dir path relative to
    the repository root). Empty list when no dead jobs await triage.
  """

  # Domain(runtime.incidents):
  # # Un-triaged dead job
  # A job that died is not yet an incident the doctor needs to see — only one that still awaits
  # a retry-or-permanent-fail judgment is. The judgment is recorded once and for good beside the
  # job itself, so a job the doctor already looked at is never handed back to it a second time.
  # A dead job that its owner has let go awaits no judgment either, even if none was ever given.
  # There is nothing left to judge, and handing it to the doctor would reopen its closed incident
  # or run the job again.

  base = repo / JOBS_BASE

  # guard: jobs base directory does not exist — no dead jobs to inventory
  if not base.is_dir():
    return []
  out: list[dict] = []

  # walk expert directories then per-expert job directories looking for un-triaged DEAD markers
  for edir in sorted(base.iterdir()):
    # guard: skip non-directory entries under the jobs base
    if not edir.is_dir():
      continue
    for jdir in sorted(edir.iterdir()):
      # guard: only real bundles are queue entries
      if not is_job_bundle(jdir):
        continue

      # guard: skip jobs that are not marked DEAD
      if not (jdir / JobMarker.DEAD).exists():
        continue

      # jobs already triaged are not collected again, nor are those whose owner has let them go
      if (jdir / JobArtifact.DIAGNOSIS_JSON).exists() or (jdir / JobMarker.CONSUMED).exists():
        continue
      out.append({
        IncidentKey.EXPERT: edir.name,
        IncidentKey.JOB_ID: jdir.name,
        "jdir_rel": str(jdir.relative_to(repo)),
      })
  return out


def _clear_probe_recoverable_halt(repo: Path) -> bool:
  """
  Clear a stale unreachable-remote or sync-step-local halt once the remote answers again.

  A momentary network or SSH failure can halt the daemon permanently: nothing re-probes the remote
  on its own, so the loop stays down long after connectivity returns. Both an unreachable-remote
  halt and a sync-step failure classified as local are cleared this way; divergence and rejected
  pushes are not.

  Args:
    repo: Absolute path to the repository root.

  Returns:
    True when a halt was cleared and the daemon may resume, False when there was nothing to clear,
    the halt is younger than `DEAD_HALT_AGE_SEC`, or the remote is still unreachable.
  """
  halt = get_halted(repo)

  # guard: nothing to clear
  if halt is None:
    return False

  # classify the halt: is this one of the probe-clearable classes?
  reason = halt.get(HaltKey.REASON)

  # Decision: probe-clear sync-step git_local_failed halts too, not only git_remote_unavailable —
  # a transient network failure often lands in git_local_failed when its stderr misses the
  # transport markers, and a probe that answers proves the same sync op would succeed now;
  # divergence and rejected pushes describe real history and stay for a human.

  # a locally-classified failure counts as probe-clearable only when a sync step raised it
  sync_local = (
    reason == HaltReason.GIT_LOCAL_FAILED and halt.get(HaltKey.TRIGGERED_BY) in GIT_SYNC_ACTORS
  )

  # Domain(runtime.incidents):
  # # Self-recovering versus operator-requiring halt classes
  # A halted daemon divides into two classes by what the halt reason says about the world. An
  # unreachable-remote halt and a sync-step failure classified local both describe a transient
  # outage — the repository itself is fine, only the connection to it failed at that moment —
  # so both self-recover once a probe of the remote answers again, and only after the halt has
  # aged past a one-hour gate that gives the operator and the daemon's own retry a fair chance
  # first. Diverged history, rejected pushes, invalid routine configuration, and a rebase of the
  # daemon's commits onto the remote that refused to even start — an untracked file sits where an
  # operator commit must land — describe real, persistent repository or configuration state
  # instead of a passing outage; a reachable remote says nothing about the file in the way and no
  # probe changes what is true about it, so they always wait for the operator to resolve.

  # guard: only an unreachable-remote or sync-step-local halt is self-checkable
  if reason != HaltReason.GIT_REMOTE_UNAVAILABLE and not sync_local:
    return False

  # the halt must have aged past the doctor threshold before self-recovery applies
  age = time.time() - float(halt.get(HaltKey.HALTED_SINCE, 0))

  # guard: halt is younger than the threshold — give the operator and the daemon's own retry time
  if age < DEAD_HALT_AGE_SEC:
    return False
  try:
    probe = subprocess.run(
      [ "git", "ls-remote", "--heads", REMOTE_NAME ],
      cwd = str(repo), capture_output = True, text = True,
      timeout = REMOTE_PROBE_TIMEOUT_SEC, check = False, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    )
  except (subprocess.TimeoutExpired, OSError):
    return False

  # guard: remote is still unreachable — leave the halt for the next tick to retry
  if probe.returncode != 0:
    return False
  recover.resume(repo)
  return True


def _stuck_halt(repo: Path) -> dict | None:
  """
  Return the persisted halt block when the daemon has been stuck on a dirty tree long enough for the doctor.

  Args:
    repo: Absolute path to the repository root.

  Returns:
    The halt block dict when the daemon has been halted with reason `uncommitted_changes` for at least
    `DEAD_HALT_AGE_SEC` seconds, otherwise `None`. Other halt reasons (git-related) require human
    investigation and stay out of doctor scope.
  """
  halt = get_halted(repo)

  # guard: no halt block — daemon is not stuck
  if halt is None:
    return None

  # guard: halt is not a dirty-tree halt — out of doctor scope
  if halt.get(HaltKey.REASON) != HaltReason.UNCOMMITTED_CHANGES:
    return None
  age = time.time() - float(halt.get(HaltKey.HALTED_SINCE, 0))

  # guard: halt is younger than the threshold — give the operator more time to react
  if age < DEAD_HALT_AGE_SEC:
    return None
  return halt


def _read_tail(path: Path, lines: int = 50) -> str:
  """
  Return the last lines of a text file as a single string.

  Args:
    path: Path to the text file to read.
    lines: Maximum number of trailing lines to return.

  Returns:
    The concatenation of the last `lines` lines of the file separated by newlines, or an empty string when
    the file is missing or cannot be decoded.
  """
  try:
    text = path.read_text(encoding = "utf-8")
  except (OSError, UnicodeDecodeError):
    return ""
  return "\n".join(text.splitlines()[-lines:])


def _source_state(repo: Path, request_json: dict | None) -> list[dict]:
  """
  Describe the current state of the documents a dead job was dispatched to work on.

  Notes:
    - A path recorded at dispatch that no longer resolves is reported rather than skipped.

  Args:
    repo: Repository root the recorded paths are relative to.
    request_json: The bundle's parsed request payload, or `None` when it could not be read.

  Returns:
    One entry per recorded source link, each carrying the path as recorded, whether it still
    exists, and its parsed frontmatter when it has any. Empty when no links were recorded.
  """

  # Decision: the sources come from the bundle's own `_inputs` links, which the runtime writes
  # itself, rather than from a target key inside the caller's request payload — the payload is a
  # consumer's shape and core must not learn its field names to read it. This is the only thing in
  # the doctor's context describing the work as it stands now, and without it a stale job passes
  # every attempt band and gets retried into a document the operator already moved past.

  # Domain(runtime.incidents):
  # # Vanished source as an abandonment signal
  # The strongest evidence that a dead job's work no longer matters is that the document it
  # was dispatched to touch has disappeared since. Its absence is reported to the doctor rather
  # than silently skipped, because a target that vanished is exactly the situation where
  # retrying the job would only recreate work the operator already moved past.

  # the job's recorded links are where its source paths come from
  links = request_json.get(JobRequestKey.INPUTS) if isinstance(request_json, dict) else None

  # guard: an unreadable request leaves nothing to describe, and a missing key is not an error
  if not isinstance(links, list):
    return []

  # each recorded source path is reported as it stands now, whether or not it survived
  out: list[dict] = []
  for link in links:
    # guard: only a source link names a document the job was dispatched to work on, and a computed one names a
    # file of the job directory rather than a document
    if (not isinstance(link, dict) or link.get(JobInputKey.KIND) != JobInputKind.SOURCE
        or JobInputKey.COMMAND in link):
      continue
    rel = link.get(JobInputKey.PATH)

    # guard: a non-string entry is not a path this can resolve
    if not isinstance(rel, str):
      continue

    # a path that no longer resolves is the strongest signal the work was abandoned
    target = repo / rel
    exists = target.is_file()
    # waiver: one-off doctor-context-schema field names, not reusable domain keys
    out.append({
      "path": rel,
      "exists": exists,
      "frontmatter": _read_frontmatter(target) if exists else None,
    })
  return out


def _read_frontmatter(path: Path) -> dict | None:
  """
  Parse a document's frontmatter, tolerating a file that cannot be read or has none.

  Args:
    path: Path to the document being read.

  Returns:
    The parsed frontmatter mapping, or `None` when the file is unreadable or carries none.
  """
  try:
    parsed = parse_frontmatter(path.read_text(encoding = "utf-8"))
  except (OSError, UnicodeDecodeError):
    # bytes that are not UTF-8 text are as unreadable as a missing file
    return None
  return parsed or None


def _build_context(repo: Path, halt: dict | None, dead_jobs: list[dict]) -> dict:
  """
  Build the context snapshot the doctor agent will read from its job source directory.

  Args:
    repo: Absolute path to the repository root.
    halt: The halt block returned by `_stuck_halt`, or `None` when the daemon is not halted.
    dead_jobs: The list of dead-job entries returned by `_dead_jobs_needing_doctor`.

  Returns:
    A dict with the halt block, per-dead-job context (request, config, dead and error payloads,
    attempt count, transcript tail), recent git log, and current git status. Missing or unreadable
    sub-payloads are reported as `None`/`0`/empty strings.
  """
  context: dict = {
    "halt": halt,
    "dead_jobs": [],
    "git_log_recent": "",
    "git_status": "",
  }

  # snapshot each dead job's metadata and transcript tail for the doctor
  for entry in dead_jobs:
    # waiver: one-off dead-job context-schema field name, not a reusable domain key
    jdir = repo / entry["jdir_rel"]
    job_ctx = dict(entry)
    for key, fname in (
      ( "request_json", JobFile.REQUEST ),
      ( "config_json", JobFile.CONFIG ),
      ( "dead_json", JobArtifact.DEAD_JSON ),
      ( "error_json", JobArtifact.ERROR_JSON ),
    ):
      try:
        job_ctx[key] = json.loads((jdir / fname).read_text(encoding = "utf-8"))
      except (OSError, ValueError):
        # `ValueError` covers both a JSON syntax error and bytes that are not UTF-8 text
        job_ctx[key] = None
    try:
      # waiver: one-off doctor-context-schema field name, not a reusable domain key
      job_ctx["attempts"] = int((jdir / JobArtifact.ATTEMPTS).read_text(encoding = "utf-8").strip())
    except (OSError, ValueError):
      # waiver: one-off doctor-context-schema field name, not a reusable domain key
      job_ctx["attempts"] = 0
    # waiver: one-off doctor-context-schema field name and inline tail-length literal, not domain constants
    job_ctx["transcript_tail"] = _read_tail(jdir / JobArtifact.TRANSCRIPT, 30)
    # waiver: one-off doctor-context-schema field name, not a reusable domain key
    job_ctx["source_state"] = _source_state(repo, job_ctx["request_json"])
    # waiver: one-off doctor-context-schema field name, not a reusable domain key
    context["dead_jobs"].append(job_ctx)

  # capture a small slice of recent commit history for situational awareness
  try:
    # waiver: one-off doctor-context-schema field name, not a reusable domain key
    context["git_log_recent"] = subprocess.run(
      [ "git", "log", "--oneline", "-20" ],
      cwd = str(repo), capture_output = True, text = True, check = True, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    ).stdout
  except subprocess.CalledProcessError:
    pass

  # capture current working-tree status so the doctor can see what the operator left behind; names
  # come unquoted, and the listing is read as bytes so that no byte of a name can fail the call
  try:
    status = subprocess.run(
      [ "git", "--no-optional-locks", "-c", "core.quotePath=false", "status", "--porcelain" ],
      cwd = str(repo), capture_output = True, check = True,
    ).stdout

    # the listing is captured as bytes and only shown to the doctor, so a byte that is not UTF-8 is rendered
    # as a replacement character
    # waiver: one-off doctor-context-schema field name and stdlib codec names, not reusable domain keys
    context["git_status"] = status.decode("utf-8", "replace")
  except subprocess.CalledProcessError:
    pass
  return context


def _all_known_protocols(repo: Path) -> list[str]:
  """
  Return every protocol identifier declared by any routine in the repository's settings.

  Args:
    repo: Absolute path to the repository root.

  Returns:
    The deduplicated list of protocol identifiers reachable from any registered routine, in first-seen
    order so prompts are byte-stable across runs.
  """
  routines = load_section(repo / SettingsFile.REL, SettingsKey.ROUTINES)
  seen: list[str] = []
  for name, cfg in routines.items():
    # guard: skip the version sentinel and any non-dict entries
    if name == SettingsKey.VERSION or not isinstance(cfg, dict):
      continue
    for protocol in routine_protocols(cfg):
      # deduplicate while preserving first-seen order
      if protocol not in seen:
        seen.append(protocol)
  return seen


def doctor_tick(repo: Path) -> dict:
  """
  Run one hourly doctor trigger pass against the given repository.

  Guarantees:
    - At most one `runtime.doctor` job is ever in flight; a finished bundle is retired before a
      fresh dispatch, and an in-flight bundle blocks a new one entirely.
    - A blocked bundle, closed because the daemon sandbox refused one of its checks, is not retired: it blocks a
      fresh dispatch until the operator cancels it.

  Args:
    repo: Absolute path to the repository root.

  Returns:
    A stats dict the calling routine logs. When no trigger condition is met, the dict reports
    `triggered=False` with no dispatch. When a trigger fires, the dict additionally carries the
    halt and dead-job counts, the ids of finished doctor bundles retired before the fresh
    dispatch, and the dispatch result returned by `expert_runtime.dispatch_job`.
  """

  # Domain(runtime.incidents):
  # # Doctor trigger conditions and single-flight dispatch
  # The doctor is woken only by one of two conditions: a halt caused by uncommitted changes that
  # has sat unresolved for at least an hour, long enough that nobody is coming to fix it by
  # hand, or a dead job that has never been given a retry-or-give-up judgment. A halt for any
  # other reason is outside the doctor's scope: the remote-outage ones are cleared on their own
  # once a probe answers, and the rest wait for the operator. Because the doctor never reports
  # back to anything that consumes its answer, a finished dispatch — successful or not — is
  # recycled before a new one is queued; otherwise the one dedicated doctor slot would stay
  # occupied by old work and no newly triggered condition could ever be looked at.
  # One finished dispatch is the exception: a dispatch that was blocked, because the daemon's
  # sandbox refused one of the checks it needed, is never recycled. The refusal does not go away
  # by trying again, so a fresh dispatch would be refused the same way. The blocked dispatch keeps
  # the slot, and no new one is queued, until the operator cancels it. Its message tells the
  # operator to do so once the refused path has been granted.

  # gather both trigger conditions after letting a recovered remote lift its own halt
  repo = Path(repo)
  remote_halt_cleared = _clear_probe_recoverable_halt(repo)
  halt = _stuck_halt(repo)
  dead_jobs = _dead_jobs_needing_doctor(repo)

  # guard: no trigger condition met — leave the queue untouched
  if not halt and not dead_jobs:
    return {
      "triggered": False, "halt": None, "dead_jobs": 0,
      "remote_halt_cleared": remote_halt_cleared,
    }

  # Contract:
  # At most one `runtime.doctor` job is ever in flight; a finished bundle is retired
  # before a fresh dispatch, and an in-flight bundle blocks a new one entirely.
  # A blocked bundle, closed because the daemon sandbox refused one of its checks, is not retired:
  # it blocks a fresh dispatch until the operator cancels it.

  # Recycle finished doctor bundles before re-dispatch: the doctor is fire-and-
  # forget (nobody consumes its response), so a DONE bundle — success or error —
  # holds the dedup slot and silently disables the doctor until the cleanup TTL.
  # The errored bundle's failure is already folded into the error ledger by the
  # pump; recycling here lets the next triggered tick retry instead of blocking
  # for days. In-flight bundles (READY without DONE) still deduplicate.
  # waiver: one-off expert name / dedup key for the doctor dispatch, not reusable domain constants
  retired = retire_completed_jobs(repo, "runtime.doctor", "doctor")
  context = _build_context(repo, halt, dead_jobs)
  payload = {
    "halt_present": halt is not None,
    "dead_job_count": len(dead_jobs),
  }
  result = dispatch_job(
    # waiver: one-off expert name and dedup key for the doctor dispatch, not reusable domain constants
    repo, "runtime.doctor", payload,
    protocols = _all_known_protocols(repo),
    source_inline = { "context.json": json.dumps(context, indent = 2) },
    # waiver: one-off dedup key for the doctor dispatch, not a reusable domain constant
    dedup_key = "doctor",
    # the doctor's job IS the triage of the halt, so it is the one bundle the pump still
    # serves while the system is stuck — every other job waits for the halt this one lifts
    halt_exempt = True,
  )
  return {
    "triggered": True,
    "halt": halt is not None,
    "dead_jobs": len(dead_jobs),
    "retired": retired,
    "dispatch": result,
    "remote_halt_cleared": remote_halt_cleared,
  }
