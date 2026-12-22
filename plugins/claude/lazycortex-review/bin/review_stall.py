from __future__ import annotations

from typing import NamedTuple

import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Collection


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import banner as _banner  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import job_markers as _job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
import review_coordinator_dispatch as _coordinator_dispatch  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from keys import JobMarker, ReviewKey  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The banner states in which a silent review loop is the operator's turn, not a stuck loop.
_OPERATOR_WAITING_STATES = frozenset({
    _banner.State.READY, _banner.State.ACTION_NEEDED,
})

# The marker every bot identity's address carries; a commit by any other author is an operator action.
_BOT_EMAIL_MARKER = "@bot."

# The decoding-error policy of a git query: a byte that is not UTF-8 is replaced, never a crash.
_DECODE_ERRORS = "replace"

# The `true` literal the frontmatter's raw string values are compared against.
_BOOL_TRUE = "true"

# The prefix of the dedup hint a stall wake carries, followed by the commit it answers.
_DEDUP_PREFIX = "stall:"

# The answer of a dispatch that queued a coordinator job.
_DISPATCHED = "dispatched"

# The key of the dispatch answer that names what the dispatch did.
_ACTION = "action"

# Stderr trace of one document the sweep failed on, filled with the document and the error.
_FAILURE_TRACE = "review-stall: {subject}: {error}\n"


# ----------------------------------------------------------------------------------------
class StallSweepRecord(NamedTuple):
  """
  The outcome of one sweep over the stalled reviews.

  Attributes:
    woken: The number of documents whose coordinator was woken.
    failed: The repository-relative paths of the documents the sweep failed on.
  """

  # The number of documents whose coordinator was woken.
  woken: int
  # The repository-relative paths of the documents the sweep failed on.
  failed: list[str]


def is_orphaned(repo: Path, doc: Path) -> bool:
  """
  Report whether a `review_active` document's loop is certainly silent forever.

  Guarantees:
    - Returns False on any doubt; True only when nothing is in flight and the banner is neither `ready` nor
      `action-needed`.

  Args:
    repo: Repository root.
    doc: The document's absolute path.

  Returns:
    True when no live coordinator job, no tracked writer job, and no pending wake can ever
    move the document, and the banner is not an operator-waiting state; False on any doubt.
  """

  # Contract:
  # The answer is False on any doubt. It is True only when no writer job, no wake and no live coordinator job is in
  # flight and the banner is neither `ready` nor `action-needed`. Both the stall sweep and the sanitizer act on a
  # True answer, so a document the loop may still move, or one waiting for the operator, is never judged orphaned.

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
  if isinstance(coordinator_job, str) and coordinator_job \
      and _coordinator_dispatch.is_job_live(repo, coordinator_job):
    return False

  # an operator-waiting banner makes the silence legitimate: the turn is the operator's
  _meta, body = _fm.parse(doc.read_text(encoding = "utf-8"))
  return _banner.extract(body) not in _OPERATOR_WAITING_STATES


def _query_git_lines(repo: Path, *args: str) -> list[str] | None:
  """
  Run one read-only git query and return its output lines.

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


def _is_review_active(doc: Path) -> bool:
  """
  Report whether a document's frontmatter puts it under review.

  Args:
    doc: The document's absolute path.

  Returns:
    True when the file exists and its frontmatter reads `review_active: true`.
  """
  # guard: a document that is gone is no review to wake
  if not doc.is_file():
    return False
  meta, _body = _fm.parse(doc.read_text(encoding = "utf-8"))
  return meta.get(ReviewKey.ACTIVE, "").strip().lower() == _BOOL_TRUE


def _find_stalled_sha(repo: Path, doc: Path, entry: dict) -> str | None:
  """
  Find the commit a stall wake of a document would answer, when the document is owed one.

  Args:
    repo: Repository root.
    doc: The document's absolute path.
    entry: The document's sidecar marker entry.

  Returns:
    The sha of the document's newest commit, or `None` when the document is owed no stall wake.
  """
  rel = str(doc.relative_to(repo))

  # guard: the document's newest commit must be readable, and the loop's own
  # waiver: git command-line arguments, not reusable domain keys
  last = _query_git_lines(repo, "log", "-1", "--format=%H %ae", "--", rel)
  if not last or len(parts := last[0].split(" ", 1)) != 2 or _BOT_EMAIL_MARKER not in parts[1]:
    return None
  sha = parts[0]
  stall_sha = entry.get(JobMarker.STALL_SHA)

  # guard: a document never woken for a stall is owed its first wake
  if not isinstance(stall_sha, str) or not stall_sha:
    return sha

  # only an operator's commit since the last stall wake earns another one
  # waiver: git command-line arguments, not reusable domain keys
  authors = _query_git_lines(repo, "log", "--format=%ae", f"{stall_sha}..{sha}", "--", rel)
  if authors is None or all(_BOT_EMAIL_MARKER in author for author in authors):
    return None
  return sha


def wake_stalled_reviews(repo: Path, *, handled: Collection[Path] = ()) -> StallSweepRecord:
  """
  Wake the coordinator once for every review document the loop itself left with nothing to move it.

  A document is woken when it is keyed in the job-marker store, is under review, is silent per `is_orphaned`, is not
  among `handled`, and its newest commit is a bot's. It was never woken for a stall, or an operator has committed to
  it since the commit its last stall wake answered.

  Guarantees:
    - Never raises: a failure on one document names that document in `failed` and never stops the sweep.
    - A document counts as woken, and its stall marker is recorded, only when a coordinator job was actually queued.
    - A document is woken at most once until an operator commit touches it after the recorded `stall_sha`.
    - A document in `handled` is never woken.

  Notes:
    - Queues a `job-done` wake of the coordinator and records the `stall_sha` job marker for each document woken.
    - Writes one stderr line for each document the sweep fails on.

  Args:
    repo: Repository root.
    handled: The documents whose finished work the calling pass already carried on; none of them is woken.

  Returns:
    The number of documents woken and the repository-relative paths of the documents the sweep failed on.
  """

  # Contract:
  # The sweep never raises. A failure on one document is reported in `failed` and never stops the sweep over the
  # others.

  # Contract:
  # A document is woken at most once for a stall: it is woken again only after an operator commit touches it
  # following the commit recorded as `stall_sha`. A coordinator that leaves the document silent again is never
  # woken in a loop.

  # Contract:
  # `stall_sha` is recorded for a document only when a coordinator job was actually queued for it; a wake that
  # queued nothing leaves the document owed its wake.

  # Contract:
  # A document listed in `handled` is NEVER woken by the sweep.

  # Domain(review.jobs):
  # # A stalled review is woken once
  # A review can stall right after the loop's own last commit: the coordinator answered, nothing is in flight, and
  # the banner does not hand the turn to the operator. No commit will follow on its own, so the regular collect pass
  # wakes the coordinator for such a document instead of waiting for the daily sanitizer. A document whose newest
  # commit is the operator's is left to the wake that commit raises. The wake is spent once per document: it comes
  # again only after the operator has touched the document since, so a coordinator that leaves the document silent
  # again is never woken in a loop.

  woken = 0
  failed: list[str] = []
  skipped = { Path(path).resolve() for path in handled }
  for key in sorted(_job_markers.read_store(repo)):
    doc = repo / key
    try:
      # guard: a document this pass already moved, and any but a silent document under review, is not stalled
      if doc.resolve() in skipped or not _is_review_active(doc) or not is_orphaned(repo, doc):
        continue

      # guard: a document owed no stall wake is left as it is
      if (sha := _find_stalled_sha(repo, doc, _job_markers.read(repo, doc))) is None:
        continue

      # the wake is spent only when a coordinator job was actually queued
      answer = _coordinator_dispatch.dispatch_job_done(repo, doc, f"{_DEDUP_PREFIX}{sha}")
      if answer.get(_ACTION) == _DISPATCHED:
        _job_markers.update(repo, doc, { JobMarker.STALL_SHA: sha })
        woken += 1
    # waiver: per-document error boundary — one failed wake must not stop the sweep
    except Exception as error:  # pylint: disable=broad-exception-caught
      sys.stderr.write(_FAILURE_TRACE.format(subject = key, error = error))
      failed.append(key)
  return StallSweepRecord(woken, failed)
