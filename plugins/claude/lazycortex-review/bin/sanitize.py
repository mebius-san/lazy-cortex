"""
Sanitizer for stuck review-loop state, run by the daily `lazy-review.sanitize` routine.

Repairs ONLY the four file-provable stuck states of the review loop — a
finding with any doubt in it reads as not-a-problem and is left exactly as found:

- **Lost writer wake**: the sidecar's `active_job` marker names a bundle that reached a terminal
  state the postman's own sweep never collects — DEAD, CANCELLED, vanished from disk, already
  CONSUMED, or DONE without a deliverable (`edited`) payload. `collect-tick` re-raises the wake
  for a DONE-and-`edited` bundle every minute on its own, so that case is deliberately skipped
  here; every other terminal shape lands nowhere without this sweep. Repair: clear the marker
  (kept in place for the DONE-without-payload shape, which the coordinator judges off the stuck
  marker per `collect_ops`'s contract), raise the `job-done` pending wake, and dispatch the
  coordinator directly.
- **Lost coordinator wake**: the sidecar's coordinator job, dispatched for an operator action, ended
  in error, died or was cancelled, and the cursor `last_seen_sha` still stands on an operator commit
  that no coordinator commit answered. A job whose record vanished from disk is never counted as
  lost. Repair: dispatch the coordinator again once per such cursor, remembered in the sidecar's
  `retried_sha` only when the coordinator was actually dispatched — a live coordinator that owns the
  document spends nothing — so a failed repair is never repeated and stays in the error ledger for
  the operator.
- **Orphaned review**: a document carries `review_active: true` while nothing can ever move it —
  no live coordinator job, no tracked writer job, no pending wake, and the banner is not one of
  the operator-waiting states (`ready` / `action-needed`, where silence is
  the loop legitimately handing the turn to the operator). Repair: dispatch a coordinator wake —
  the coordinator decides the next move, never this sweep.
- **Review without a document**: a sidecar entry keys a path that no longer exists on disk.
  Repair: drop the entry.

Every repair is runtime-sidecar state or a job dispatch — nothing here writes or commits a
tracked file. One failing document never stops the rest of the sweep; failures are folded into
the summary's `error` field and the exit code, as the error-ledger contract requires.
"""
from __future__ import annotations

import argparse
import json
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
import review_locator as _review_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import banner as _banner  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import collect_ops as _collect_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
import review_coordinator_dispatch as _coordinator_dispatch  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from errors import ParseError  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import job_markers as _job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from keys import JobFile, JobKey, JobMarker, JobStatus, Outcome, ReviewKey  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from keys import BotIdentity  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Bundle-state token for an `active_job` marker whose job directory left no trace on disk —
# `read_job_status` has no word for it because it classifies an existing directory.
_STATUS_VANISHED = "vanished"

# The banner states in which a silent review loop is the operator's turn, not a stuck loop —
# the orphaned-review check never fires on them.
_OPERATOR_WAITING_STATES = frozenset({
    _banner.State.READY, _banner.State.ACTION_NEEDED,
})

# The marker every bot identity's address carries; a commit by any other author is an operator action.
_BOT_EMAIL_MARKER = "@bot."
# The decoding-error policy of a git query: a byte that is not UTF-8 is replaced, never a crash.
_DECODE_ERRORS = "replace"

# The `true` literal `frontmatter.parse`'s raw string values are compared against.
_BOOL_TRUE = "true"

# Dedup hint this sweep stamps into its coordinator dispatches, so a re-run of the same repair
# folds into one queued job.
_DEDUP_HINT = "sanitize"

# Stderr trace of one document the sweep skipped or failed on, filled with the document and the error.
SKIP_TRACE_TEMPLATE = "sanitize: {subject}: {error}\n"
# The summary's `error` field, filled with the failed-document count and their comma-joined names.
FAILURE_SUMMARY_TEMPLATE = "{count} document(s) failed to sanitize: {names}"


def _find_job_bundle_dir(repo: Path, job_id: str) -> Path | None:
  """
  Locate the job bundle directory named `job_id` under any expert's queue.

  The sidecar's `active_job` marker records only the job id; the owning expert's name is
  recovered by scanning the queue's expert subdirectories.

  Args:
    repo: Repository root holding `.experts/.jobs/`.
    job_id: The job id read off the sidecar marker.

  Returns:
    The bundle directory, or None when no expert's queue holds one by that name.
  """
  jobs_root = repo / JobFile.EXPERTS_DIR / JobFile.JOBS_DIR

  # guard: no job queue at all — every tracked job has vanished
  if not jobs_root.is_dir():
    return None
  for expert_dir in sorted(jobs_root.iterdir()):
    # only expert subdirectories hold job bundles
    if not expert_dir.is_dir():
      continue
    jdir = expert_dir / job_id
    if jdir.is_dir():
      return jdir
  return None


def _read_done_outcome(jdir: Path) -> str:
  """
  Read a DONE bundle's response outcome.

  Args:
    jdir: The job bundle directory.

  Returns:
    The `response.json` outcome value, or an empty string when the response is absent, unreadable, not UTF-8
    text, not JSON, not a JSON object, or carries an outcome that is not a string — a shape the postman will
    never collect either.
  """
  # `ValueError` covers both a JSON syntax error and bytes that are not UTF-8 text
  try:
    response = json.loads((jdir / JobFile.RESPONSE).read_text(encoding = "utf-8"))
  except (OSError, ValueError):
    return ""

  # a response that is no object carries no outcome
  outcome = response.get(JobKey.OUTCOME) if isinstance(response, dict) else None
  return outcome if isinstance(outcome, str) else ""


def _repair_lost_wake(repo: Path, doc: Path, entry: dict) -> bool:
  """
  Repair one document's lost writer wake, when its tracked job is certainly beyond collection.

  A bundle still running (no terminal marker) and a DONE bundle with an `edited` payload (the
  postman's own minutely sweep re-raises that wake itself) are both skips. Every other terminal
  shape — DEAD, CANCELLED, vanished, CONSUMED, DONE without a deliverable payload — lands
  nowhere without this repair: the wake goes up and the coordinator is dispatched to judge.
  The marker is cleared except in the DONE-without-payload shape, where the coordinator's
  judgment reads off the stuck marker (`collect_ops`'s own contract).

  Args:
    repo: Repository root.
    doc: The tracked document's absolute path (exists on disk — checked by the caller).
    entry: The document's sidecar marker entry.

  Returns:
    True when a repair was applied; False on every skip.
  """

  # Domain(review.jobs):
  # # Lost writer wake
  # A writer's job can reach an end state that never triggers the round it was supposed to
  # advance — the runtime gave up on it, an operator cancelled it, its bundle disappeared, or
  # it already finished but left nothing to hand back to the document. Every one of these
  # endings is a wake the review loop would otherwise never receive, and each is treated the
  # same way once discovered: the loop is told the writer's turn is over so the next step can
  # be decided, even though nothing was actually collected from the writer. A job that
  # finished with something to hand back is excluded on purpose — a separate, more frequent
  # sweep already raises that wake, and doubling it here would just be a second path to the
  # same result.

  job_id = entry.get(JobMarker.ACTIVE_JOB)

  # guard: no writer job tracked — nothing to lose a wake for
  if not isinstance(job_id, str) or not job_id:
    return False

  # classify the tracked bundle; a running one keeps its turn untouched
  jdir = _find_job_bundle_dir(repo, job_id)
  # waiver: type: ignore — collect_ops is a deferred/late-bound sibling import; mypy cannot resolve it
  status = _STATUS_VANISHED if jdir is None else _collect_ops.read_job_status(jdir)  # type: ignore[attr-defined]

  # a still-running bundle is not stuck and not this sweep's business
  if status == JobStatus.PENDING:
    return False

  # a DONE bundle with a deliverable payload — `collect-tick`'s own minutely sweep re-raises this
  # wake itself; doubling it here would be a second mechanism for a covered case
  if status == JobStatus.DONE and jdir is not None and _read_done_outcome(jdir) == Outcome.EDITED:
    return False

  # the DONE-without-payload shape keeps its marker for the coordinator to judge off; every
  # other terminal shape clears it alongside the wake
  changes: dict[str, str | None] = { JobMarker.PENDING_WAKE: JobMarker.JOB_DONE }
  if status != JobStatus.DONE:
    changes[JobMarker.ACTIVE_JOB] = None
  _job_markers.update(repo, doc, changes)
  # waiver: type: ignore — review_coordinator_dispatch is a deferred/late-bound sibling import; mypy cannot resolve
  # it
  _coordinator_dispatch.dispatch_job_done(repo, doc, _DEDUP_HINT)  # type: ignore[attr-defined]
  return True


def _read_request_payload(jdir: Path | None) -> dict:
  """
  Read the payload a job bundle was queued with.

  Notes:
    - Reads the bundle's `request.json` from disk and changes nothing.

  Args:
    jdir: The job bundle directory, or `None` for a vanished bundle.

  Returns:
    The `request.json` payload, or an empty mapping when the bundle is gone or its request cannot be read.
  """
  # guard: a vanished bundle has no request left to read
  if jdir is None:
    return {}

  # `ValueError` covers both a JSON syntax error and bytes that are not UTF-8 text
  try:
    request = json.loads((jdir / JobFile.REQUEST).read_text(encoding = "utf-8"))
  except (OSError, ValueError):
    return {}

  # a request that is no object, or carries no object payload, names nothing
  payload = request.get(JobKey.PAYLOAD) if isinstance(request, dict) else None
  return payload if isinstance(payload, dict) else {}


def _query_git_lines(repo: Path, *args: str) -> list[str] | None:
  """
  Run one read-only git query and return its output lines.

  Notes:
    - Spawns a `git` subprocess in the repository root; the repository is never modified.
    - Output that is not UTF-8 is decoded with replacement characters, never an error.

  Args:
    repo: Repository root.
    args: The git arguments.

  Returns:
    The non-empty output lines, or `None` when git fails.
  """
  # output that is not UTF-8 is decoded with replacement characters, never a crash
  proc = subprocess.run([ "git", *args ], cwd = str(repo), capture_output = True, text = True, check = False,
                        encoding = "utf-8", errors = _DECODE_ERRORS)

  # guard: a failed query proves nothing, and its output is not parsed
  if proc.returncode != 0:
    return None
  return [ line for line in proc.stdout.splitlines() if line ]


def _query_unanswered_operator_commit(repo: Path, doc: Path, cursor: str) -> bool:
  """
  Tell whether the commit the coordinator cursor stands on is an operator action no coordinator commit answered.

  Notes:
    - Runs read-only `git` subprocess queries against the repository; nothing is modified.

  Args:
    repo: Repository root.
    doc: The document's absolute path.
    cursor: The `last_seen_sha` the coordinator watch stamped.

  Returns:
    True when the cursor's commit has a non-bot author and no commit by the coordinator touches the document after
    it; False on any doubt.
  """
  # guard: the cursor's commit must be readable
  # waiver: git command-line arguments, not reusable domain keys
  if not (author := _query_git_lines(repo, "show", "-s", "--format=%ae", cursor)):
    return False

  # a commit authored by a bot is no operator action
  if _BOT_EMAIL_MARKER in author[0]:
    return False

  # the authors of every later commit touching the document
  # waiver: git command-line arguments, not reusable domain keys
  later = _query_git_lines(repo, "log", "--format=%ae", f"{cursor}..HEAD", "--", str(doc.relative_to(repo)))
  return later is not None and BotIdentity.COORDINATOR_EMAIL not in later


def _repair_lost_coordinator(repo: Path, doc: Path, entry: dict) -> bool:
  """
  Dispatch the coordinator again when its job on an operator action ended without a result.

  The tracked coordinator job must have ended in error, died or been cancelled; a job whose record vanished is not
  counted as lost. The cursor must stand on an operator commit no coordinator commit answered since, and the failed
  job must not itself be such a repair. The new wake carries the failed job's `landing` when its request held one.

  Notes:
    - On a repair, queues a new coordinator job for the document and records the cursor in the
      sidecar's `retried_sha` only once that job was actually dispatched, so each operator action is repaired at
      most once.
    - A live coordinator that owns the document refuses the dispatch; nothing is recorded and the retry stays
      available.
    - Runs read-only `git` queries to judge the cursor; no tracked file is written.

  Args:
    repo: Repository root.
    doc: The tracked document's absolute path (exists on disk — checked by the caller).
    entry: The document's sidecar marker entry.

  Returns:
    True when the coordinator was dispatched again; False on every skip, including a dispatch a live coordinator
    refused.
  """

  # Domain(review.jobs):
  # # Lost coordinator wake
  # An operator's action on a document under review wakes the coordinator. If the coordinator's
  # job ends without a result — it ended in error, died, or was cancelled — and
  # nothing from the coordinator has answered that action since, the action is lost: the watch
  # has already moved past it, yet the banner still says it is the operator's turn, so nobody
  # would ever pick it up. A job whose record has vanished is not counted as lost: cleanup
  # removes the records of successful jobs too, and a failure is seen long before its record is
  # cleaned up, so a missing record proves nothing and the sweep leaves it alone. The sweep wakes
  # the coordinator again with the same trigger the failed job had. When the failed wake carried
  # a landing — finished work that had already been landed and committed before the coordinator
  # was woken — the new wake carries that same landing, so the retry sees what the first attempt
  # saw; a failed wake without a landing is retried without one. The retry is spent only when
  # the coordinator was actually woken again; when a live coordinator already owns the document,
  # nothing is woken and the one retry stays available. It is spent once per operator action, and
  # the fact is remembered apart from the job records, so the limit holds even after old job
  # records are cleaned up. A repeat failure is not retried further: it stays in the error
  # ledger for the operator. When the last commit is not an operator's, or the coordinator has
  # already answered, the review is legitimately waiting and nothing happens.

  job_id = entry.get(JobMarker.COORDINATOR_JOB)
  cursor = entry.get(JobMarker.LAST_SEEN_SHA)

  # guard: no coordinator job or no cursor — nothing to prove lost
  if not isinstance(job_id, str) or not job_id or not isinstance(cursor, str) or not cursor:
    return False

  # guard: a vanished bundle proves nothing — cleanup removes finished jobs too, and a failure is visible long before
  # its bundle is cleaned up
  if (jdir := _find_job_bundle_dir(repo, job_id)) is None:
    return False

  # the bundle's state: a running job, or a finished one with a result, is not lost
  # waiver: type: ignore — collect_ops is a deferred/late-bound sibling import; mypy cannot resolve it
  status = _collect_ops.read_job_status(jdir)  # type: ignore[attr-defined]
  if status == JobStatus.PENDING or (status == JobStatus.DONE and _read_done_outcome(jdir) != Outcome.ERROR):
    return False

  # the failed job's own request, which names its trigger and whether it was itself a repair
  payload = _read_request_payload(jdir)

  # whether the failed job was itself a repair dispatch
  # waiver: type: ignore — review_coordinator_dispatch is a deferred/late-bound sibling import; mypy cannot resolve
  # it
  already_retried = payload.get(_coordinator_dispatch.RETRY_OF)  # type: ignore[attr-defined]

  # one repair per operator action, remembered in the sidecar so it outlives the bundle; a failed repair stays in
  # the error ledger for the operator
  if entry.get(JobMarker.RETRIED_SHA) == cursor or already_retried:
    return False

  # a review whose last action was a bot's, or already answered, legitimately waits for the operator
  if not _query_unanswered_operator_commit(repo, doc, cursor):
    return False

  # the wake the failed job carried
  # waiver: type: ignore — review_coordinator_dispatch is a deferred/late-bound sibling import; mypy cannot resolve
  # it
  trigger = payload.get(_coordinator_dispatch.PAYLOAD_TRIGGER)  # type: ignore[attr-defined]

  # guard: an unreadable trigger falls back to the operator-edit wake
  if not isinstance(trigger, str) or not trigger:
    # waiver: type: ignore — review_coordinator_dispatch is a deferred/late-bound sibling import; mypy cannot
    # resolve it
    trigger = _coordinator_dispatch.DEFAULT_RETRY_TRIGGER  # type: ignore[attr-defined]

  # the landing a hand-over wake carried, so the retry sees what the first attempt saw
  landing = payload.get(JobKey.LANDING)

  # the same wake again, naming the job it replaces; a refused dispatch (a live coordinator) spends no retry
  # waiver: type: ignore — review_coordinator_dispatch is a deferred/late-bound sibling import; mypy cannot resolve
  # it
  answer = _coordinator_dispatch.dispatch_retry(  # type: ignore[attr-defined]
      repo, doc, trigger, job_id, landing = landing if isinstance(landing, dict) else None,
  )
  # waiver: the action key and token of the dispatch answer `review_coordinator_dispatch` returns
  if answer.get("action") != "dispatched":
    return False

  # the retry is spent on this operator action
  _job_markers.update(repo, doc, { JobMarker.RETRIED_SHA: cursor })
  return True


def _is_orphaned(repo: Path, doc: Path) -> bool:
  """
  Report whether a `review_active` document's loop is certainly silent forever.

  Args:
    repo: Repository root.
    doc: The document's absolute path.

  Returns:
    True when no live coordinator job, no tracked writer job, and no pending wake can ever
    move the document, and the banner is not an operator-waiting state; False on any doubt.
  """

  # Domain(review.jobs):
  # # Orphaned review
  # A document can be left marked as under review with nothing left anywhere that could ever
  # move it forward again — no writer job in flight, no wake waiting to be acted on, and no
  # coordinator currently deciding what happens next. Silence alone does not mean this: a
  # document can also sit quietly because the loop deliberately handed the decision to the
  # operator and is waiting on them. Exactly two banner states mean that: `ready` and
  # `action-needed`. While the banner shows either one, silence is the loop waiting for the
  # operator by design, and the review is never judged orphaned, whatever else is absent. Any
  # other banner state gives no such excuse. Only the combination — nothing in flight, and a
  # banner in neither of those two states — marks a review as truly stranded.

  entry = _job_markers.read(repo, doc)

  # a tracked writer job or a raised wake means the loop still has a next move
  if entry.get(JobMarker.ACTIVE_JOB) or entry.get(JobMarker.PENDING_WAKE):
    return False

  # a live coordinator job owns the turn — silence is it working
  coordinator_job = entry.get(JobMarker.COORDINATOR_JOB)
  # waiver: type: ignore — review_coordinator_dispatch is a deferred/late-bound sibling import; mypy cannot resolve
  # it
  if isinstance(coordinator_job, str) and coordinator_job \
      and _coordinator_dispatch.is_job_live(repo, coordinator_job):  # type: ignore[attr-defined]
    return False

  # an operator-waiting banner makes the silence legitimate: the turn is the operator's
  _meta, body = _fm.parse(doc.read_text(encoding = "utf-8"))
  return _banner.extract(body) not in _OPERATOR_WAITING_STATES


def _find_all_review_active_docs(repo: Path) -> list[Path]:
  """
  Enumerate every tracked markdown document carrying `review_active: true`.

  Args:
    repo: Repository root.

  Returns:
    Absolute paths of the matching documents, in `git ls-files` order; empty when the repo
    has no git index to enumerate (a bare fixture directory).
  """
  proc = subprocess.run(
      # `-z` keeps every path verbatim: without it git quotes and octal-escapes a non-ASCII name
      ["git", "ls-files", "-z", "--", "*.md"],
      # the listing is captured as bytes: text mode would turn a carriage return inside a name into a line feed
      cwd = str(repo), capture_output = True, check = False,
  )

  # guard: not a git repository — nothing to enumerate
  if proc.returncode != 0:
    return []
  active: list[Path] = []
  for rel in os.fsdecode(proc.stdout).split("\0"):
    # guard: the NUL-terminated listing ends in an empty field
    if not rel:
      continue
    path = repo / rel

    # guard: the index can name a file deleted from the worktree — nothing to read there
    if not path.is_file():
      continue
    try:
      meta, _body = _fm.parse(path.read_text(encoding = "utf-8"))
    # an unreadable or unparsable document cannot be shown to be under review — skipped as
    # not-a-problem, never a repair failure, but traced on stderr so the skip stays visible
    except (OSError, UnicodeDecodeError, ParseError) as error:
      sys.stderr.write(SKIP_TRACE_TEMPLATE.format(subject = rel, error = error))
      continue
    if meta.get(ReviewKey.ACTIVE, "").strip().lower() == _BOOL_TRUE:
      active.append(path)
  return active


def sanitize(repo: Path) -> dict:
  """
  Run the four stuck-state repairs across the repository and summarize what was applied.

  Guarantees:
    - A repair failure on one document never aborts the sweep; every other document is
      still processed, and the failure is folded into the returned summary's `error` field.

  Args:
    repo: Repository root.

  Returns:
    `{"cleared": N, "lost_wakes": N, "lost_coordinators": N, "orphaned": N}` counting sidecar
    entries dropped for vanished documents, lost writer wakes re-raised, coordinators actually
    dispatched again after a lost wake (a refused dispatch is not counted), and orphaned reviews
    re-dispatched; carries an additional `error` field
    when one or more documents failed to process.
  """

  # Contract:
  # A repair failure on one document never aborts the sweep; every other document is
  # still processed, and the failure is folded into the returned summary's `error`
  # field instead.

  failed: list[str] = []

  # Domain(review.jobs):
  # # Review without a document
  # A sidecar entry can go on naming a document that is no longer there to review — deleted,
  # renamed outside the tracked history, or never committed in the first place. Nothing about
  # that entry describes a stuck review any more; it is simply stale bookkeeping, dropped
  # outright rather than treated as a state to repair.

  # review-without-a-document first: an entry keying a vanished path is dropped before the
  # lost-wake pass below would try to dispatch a coordinator on it
  cleared = 0
  for key in sorted(_job_markers.read_store(repo)):
    doc = repo / key
    try:
      if not doc.is_file():
        _job_markers.clear(repo, doc)
        cleared += 1
    # waiver: per-document error boundary — one failed prune must not stop the sweep
    except Exception as error:
      sys.stderr.write(SKIP_TRACE_TEMPLATE.format(subject = key, error = error))
      failed.append(key)

  # lost writer wakes, over the entries that survived the prune
  lost = 0
  for key in sorted(_job_markers.read_store(repo)):
    doc = repo / key
    try:
      if _repair_lost_wake(repo, doc, _job_markers.read(repo, doc)):
        lost += 1
    # waiver: per-document error boundary — one failed dispatch must not stop the sweep
    except Exception as error:
      sys.stderr.write(SKIP_TRACE_TEMPLATE.format(subject = key, error = error))
      failed.append(key)

  # lost coordinator wakes: a coordinator job on an operator action that ended without a result
  lost_coordinators = 0
  for key in sorted(_job_markers.read_store(repo)):
    doc = repo / key
    try:
      if _repair_lost_coordinator(repo, doc, _job_markers.read(repo, doc)):
        lost_coordinators += 1
    # waiver: per-document error boundary — one failed dispatch must not stop the sweep
    except Exception as error:
      sys.stderr.write(SKIP_TRACE_TEMPLATE.format(subject = key, error = error))
      failed.append(key)

  # orphaned reviews, re-reading each document's markers so a wake the pass above just raised
  # (or the coordinator job it just stamped) reads as the loop moving again
  orphaned = 0
  for doc in _find_all_review_active_docs(repo):
    try:
      if _is_orphaned(repo, doc):
        # waiver: type: ignore — review_coordinator_dispatch is a deferred/late-bound sibling import; mypy cannot
        # resolve it
        _coordinator_dispatch.dispatch_job_done(repo, doc, _DEDUP_HINT)  # type: ignore[attr-defined]
        orphaned += 1
    # waiver: per-document error boundary — one failed dispatch must not stop the sweep
    except Exception as error:
      sys.stderr.write(SKIP_TRACE_TEMPLATE.format(subject = doc, error = error))
      failed.append(str(doc))

  # the "error" field is additive — a clean sweep's summary stays exactly the four counts
  # waiver: 'cleared'/'lost_wakes'/'lost_coordinators'/'orphaned' are this sweep's own wire-shape keys, not
  # keys.py-promoted constants
  summary: dict[str, int | str] = {
    "cleared": cleared, "lost_wakes": lost, "lost_coordinators": lost_coordinators, "orphaned": orphaned,
  }

  # a sweep with failures must not report success via exit 0 (the error-ledger contract)
  if failed:
    summary[JobKey.ERROR] = FAILURE_SUMMARY_TEMPLATE.format(count = len(failed), names = ", ".join(failed))
  return summary


def main(argv: list[str]) -> int:
  """
  Run the sanitize sweep from the command line, printing the summary as JSON.

  Args:
    argv: Command-line arguments, excluding the program name; `--repo` names a directory inside the repository
      (default: `$LAZY_REPO_ROOT`, then the working directory); the sweep covers the root of the checkout that
      directory sits in.

  Returns:
    Exit code: 0 when the sweep completed cleanly, 1 when at least one document failed.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-review sanitize")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--repo", default = None)
  args = parser.parse_args(argv)

  # the CLI's whole contract is this one summary line
  summary = sanitize(_review_locator.query_repo_root(args.repo))
  print(json.dumps(summary))
  return 1 if JobKey.ERROR in summary else 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
