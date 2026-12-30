"""
Mechanical settlement of an operator's gestures and review entries on a review document.

The watch worker asks `settle_wake` first on an `operator-edit` or `review-entry` wake. The module decides whether the
wake is a move no model is needed for: a banner approve gesture, a send-back, the clearing of contradicting ticks, a
fresh ask of the writer whose signed callout the operator answered, or a fresh review entry. A mechanical move is made
with one commit. Every other wake, and every move that cannot be completed, is handed to the coordinator model with a
reason that says why.

Every decision, made or handed over, is journaled as one line.
"""

from __future__ import annotations

from typing import NamedTuple

import difflib
import re
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Mapping, Sequence


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import atomic_io as _atomic_io  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import banner as _banner  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import commit_doc as _commit_doc  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import core_settings as _core_settings  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_class as _doc_class  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import finalize as _finalize  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import git_ops as _git_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_parts as _parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import job_markers as _job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: `import parser` is the local sibling parser.py, not the removed stdlib `parser` module
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import parser as _parser  # noqa: E402  # pylint: disable=wrong-import-position,deprecated-module,import-error
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
import review_coordinator_dispatch as _coordinator_dispatch  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_continuation as _continuation  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_error_report as _error_report  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_journal as _journal  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_language as _language  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_note_ops as _note_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import send_back as _send_back  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import writer_dispatch as _writer_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from errors import DispatchQueueError, DispatchRefusalError, ParseError  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from keys import (  # noqa: E402
    AutorunState, Bucket, ContinuationKind, HandoverKind, JobKey, JobMarker, LockitKey, Phase, PluginErrorCause,
    PluginErrorIncident, ReviewKey,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from review_lockit import Lockit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from review_termination_hold import TerminationHold, WorkerTerminated  # noqa: E402


# The triggers a mechanical move may settle.
_OPERATOR_EDIT = "operator-edit"
_REVIEW_ENTRY = "review-entry"

# The order in which ticked banner gestures are acted on; only the first ticked one counts.
_GESTURE_ORDER = (
    ContinuationKind.APPROVE, ContinuationKind.APPROVE_AUTORUN, ContinuationKind.APPROVE_SKIP_VALIDATION,
)

# A checkbox at the start of a line, behind any number of quote markers, captured up to its tick.
_CHECKBOX_RE = re.compile(r"^((?:\s*>)*\s*[-*+]\s*\[)[ xX](\])")

# What `_CHECKBOX_RE` puts back: the box with a space where its tick stood.
_OPEN_BOX = r"\1 \2"

# The tag of a send-back item.
_SEND_BACK_TAG = "#review/send-back"

# The field names of the record and journal line of one settled wake.
_TRIGGER = "trigger"

# The field of a validation slot that carries its condition.
_WHEN = "when"


# ----------------------------------------------------------------------------------------
class _Opcode:
  """
  The opcode tags of a line diff this module reads.
  """

  # Lines the two revisions share.
  EQUAL = "equal"
  # Lines of one revision put in place of lines of the other.
  REPLACE = "replace"


# ----------------------------------------------------------------------------------------
class _Report:
  """
  Keys of the `parse-note` report this module reads.
  """

  # The review keys of the document.
  FRONTMATTER = "frontmatter"
  # Whether the document's structure could not be read.
  PARSE_FAILED = "parse_failed"
  # The review-prefixed keys outside the closed schema.
  UNKNOWN_KEYS = "unknown_review_keys"
  # The banner block.
  BANNER = "banner"
  # The gesture boxes of the banner.
  GESTURES = "gestures"
  # Whether a box is ticked.
  TICKED = "ticked"
  # The kind of a gesture box.
  KIND = "kind"
  # Whether the banner is present.
  PRESENT = "present"
  # The questions ticked more than once.
  MULTI_TICKED = "multi_ticked_questions"
  # The decision candidates ticked both ways.
  BOTH_TICKED = "both_ticked_candidates"
  # The line of a callout's head in the full text.
  CALLOUT_LINE = "callout_line"
  # The ticked send-back items.
  SEND_BACK = "send_back_items"
  # The job markers of the document.
  JOB_MARKERS = "job_markers"
  # Whether a commit was made.
  COMMITTED = "committed"
  # The sha of a commit made.
  SHA = "sha"


# ----------------------------------------------------------------------------------------
class _Subject:
  """
  Commit subjects of the mechanical moves made on an operator's gesture or a review entry.
  """

  # An approve gesture was mirrored and the next phase entered.
  APPROVE = "review: operator {kind}, {next}"
  # Problems were handed back to the producer.
  SEND_BACK = "review: {count} problems sent back"
  # Contradicting ticks were cleared.
  CLEAR_MULTI_TICKS = "review: several options ticked, none applied"
  # The operator answered a writer and the writer was asked again.
  WRITER_ANSWER = "review: operator answered {expert}, {expert} dispatched"
  # The review opened with its first writer.
  ENTRY_WRITER = "review: review opened, {expert} dispatched"
  # The review opened on the operator's turn.
  ENTRY_OPERATOR = "review: review opened, awaiting operator"
  # A move stopped after a writer was queued and the coordinator decides the turn.
  HANDOVER = "review: operator move handed over, coordinator decides the turn"


# ----------------------------------------------------------------------------------------
class _Next:
  """
  Words the approve subject uses for the phase the approve entered.
  """

  # The validators were dispatched.
  VALIDATORS = "validators dispatched"
  # The terminal writers were dispatched.
  TERMINALS = "terminals dispatched"
  # The document goes to finalize.
  FINALIZE = "finalize"


# ----------------------------------------------------------------------------------------
class _ChangeRecord(NamedTuple):
  """
  What changed between two revisions of a document body, sorted by where it changed.

  Attributes:
    is_outside: Whether something changed that is neither a tick nor text inside an agent callout.
    has_banner_ticks: Whether a box of the banner changed its tick.
    has_send_back_ticks: Whether a send-back item changed its tick.
    blocks: The head line index, in the newer revision, of every agent callout that changed.
    text_blocks: The head line index of every agent callout whose text changed beyond its ticks.
  """

  is_outside: bool
  has_banner_ticks: bool
  has_send_back_ticks: bool
  blocks: frozenset[int]
  text_blocks: frozenset[int]


# ----------------------------------------------------------------------------------------
class _MoveRefusedError(Exception):
  """
  A move that stopped for a known reason.

  Attributes:
    reason: Why the turn goes to the coordinator.
  """

  def __init__(self, reason: HandoverKind) -> None:
    """
    Create the error with the reason of the handover.

    Args:
      reason: Why the turn goes to the coordinator.
    """
    # the base exception carries the reason's token as its message
    super().__init__(reason.value)

    # the reason the handover is journaled under
    self.reason = reason


def _normalize_tick(line: str) -> str:
  """
  Return a line with the tick of its checkbox, if it has one, taken off.

  Args:
    line: One line of a document body.

  Returns:
    The line with an open box where a ticked one stood.
  """
  return _CHECKBOX_RE.sub(_OPEN_BOX, line, count = 1)


def _is_tick_only(old: str, new: str) -> bool:
  """
  Report whether two lines differ only by the tick of one checkbox.

  Args:
    old: The line in the older revision.
    new: The line in the newer revision.

  Returns:
    `True` when both are checkbox lines, differ, and read the same once their ticks are taken off.
  """
  return (
      old != new and _CHECKBOX_RE.match(old) is not None and _CHECKBOX_RE.match(new) is not None
      and _normalize_tick(old) == _normalize_tick(new)
  )


def _find_banner_span(lines: Sequence[str], body: str) -> range:
  """
  Find the lines of a body the banner callout stands on.

  Args:
    lines: The body split into lines.
    body: The body text.

  Returns:
    The banner's line indices, empty when the body carries no banner.
  """
  block = _banner.extract_block(body)

  # guard: a body without a banner has no banner lines
  if not block:
    return range(0)
  head = body[: body.find(block)].count("\n") if block in body else -1

  # guard: a banner block that cannot be placed in the body is treated as absent
  if head < 0:
    return range(0)
  return range(head, min(head + block.count("\n") + 1, len(lines)))


def _find_owner(callouts: Sequence[_note_ops.AgentCalloutRecord], start: int, stop: int) -> int | None:
  """
  Name the agent callout whose inner lines hold a changed region.

  Args:
    callouts: The agent callouts of the newer revision.
    start: The first changed line of the newer revision.
    stop: The line after the last changed one; equal to `start` for a removal.

  Returns:
    The callout's head line, or `None` when no callout holds the region strictly inside it.
  """
  # the head line and the signature line are the callout's frame, never its text
  for callout in callouts:
    end = callout.signature if callout.signature is not None else callout.last + 1
    if callout.head < start and stop <= end and (start < end or start == stop):
      return callout.head
  return None


def _classify(before: str, after: str) -> _ChangeRecord:
  """
  Sort what changed between two revisions of a document body by where it changed.

  Args:
    before: The older body.
    after: The newer body.

  Returns:
    The record of what changed, with callouts named by their head line in `after`.
  """
  old_lines, new_lines = before.split("\n"), after.split("\n")
  callouts = _note_ops.find_all_agent_callouts(after)
  banner = _find_banner_span(new_lines, after)
  is_outside = has_banner_ticks = has_send_back_ticks = False
  blocks: set[int] = set()
  text_blocks: set[int] = set()

  # every region the diff reports is either ticks, text inside a callout, or something else
  matcher = difflib.SequenceMatcher(a = old_lines, b = new_lines, autojunk = False)
  for tag, i1, i2, j1, j2 in matcher.get_opcodes():
    # guard: an unchanged run says nothing
    if tag == _Opcode.EQUAL:
      continue

    # a run of lines that differ by ticks alone is read tick by tick
    if tag == _Opcode.REPLACE and i2 - i1 == j2 - j1 and all(
        _is_tick_only(old, new) for old, new in zip(old_lines[i1:i2], new_lines[j1:j2], strict = True)):
      for index in range(j1, j2):
        if index in banner:
          has_banner_ticks = True
        elif (head := _find_owner(callouts, index, index + 1)) is not None:
          blocks.add(head)
        elif _SEND_BACK_TAG in new_lines[index] and not new_lines[index].lstrip().startswith(">"):
          has_send_back_ticks = True
        else:
          is_outside = True
      continue

    # any other change counts only inside one agent callout
    if (head := _find_owner(callouts, j1, j2)) is None:
      is_outside = True
      continue
    blocks.add(head)
    text_blocks.add(head)
  return _ChangeRecord(is_outside, has_banner_ticks, has_send_back_ticks, frozenset(blocks), frozenset(text_blocks))


class _Plan(NamedTuple):
  """
  The move an operator's gesture calls for, or the reason it is the coordinator's.

  Attributes:
    case: The move to make, or `None` when the turn is the coordinator's.
    reason: Why the turn is the coordinator's, or `None` when a move was found.
    signer: The writer a `writer-answer` move asks again, `None` for every other move.
  """

  case: ContinuationKind | None
  reason: HandoverKind | None
  signer: str | None = None


def _list_class_writers(class_cfg: dict, frontmatter: Mapping[str, object]) -> set[str]:
  """
  List every writer the document's class names, in any bucket.

  Args:
    class_cfg: The review class entry.
    frontmatter: The review keys of the document report.

  Returns:
    The names of the main writers, the validators and the terminal writers.
  """
  # the main chain, the document's own override included, and both section buckets
  return {
      *_continuation.read_chain(class_cfg, dict(frontmatter)),
      *_continuation.read_section_writers(class_cfg, Bucket.VALIDATION).values(),
      *_continuation.read_section_writers(class_cfg, Bucket.TERMINAL).values(),
  }


def _read_body(text: str) -> tuple[dict[str, str], str]:
  """
  Split a revision into its review keys and its body.

  Args:
    text: The revision's full text.

  Returns:
    The review-prefixed frontmatter entries and the body with LF line endings.

  Raises:
    ParseError: When the frontmatter does not parse.
  """
  meta, body = _fm.parse(_atomic_io.to_lf(text)[0])
  return { key: value for key, value in meta.items() if key.startswith(ReviewKey.PREFIX) }, body


def _judge_commits(records: Sequence) -> HandoverKind | None:
  """
  Report why one of the operator's commits is more than ticks and answers inside agent callouts.

  Args:
    records: The operator's commits since the review's newest own commit.

  Returns:
    `None` when every commit kept the review keys and changed only ticks and text inside agent callouts; otherwise
    the reason the first offending commit is the coordinator's.
  """
  for record in records:
    # guard: a commit that created or deleted the document is no gesture
    if record.parent_text is None or record.text is None:
      return HandoverKind.TEXT_OUTSIDE_WRITER_BLOCK

    # guard: a revision whose frontmatter does not parse is an edit
    try:
      before_keys, before = _read_body(record.parent_text)
      after_keys, after = _read_body(record.text)
    except ParseError:
      return HandoverKind.TEXT_OUTSIDE_WRITER_BLOCK

    # guard: the review's own keys are the review's, never the operator's
    if before_keys != after_keys:
      return HandoverKind.REVIEW_KEYS_CHANGED

    # guard: a change outside every callout is the operator's text
    if _classify(before, after).is_outside:
      return HandoverKind.TEXT_OUTSIDE_WRITER_BLOCK
  return None


def _read_part_ticks(repo: Path, part: Path, settings: dict) -> bool | None:
  """
  Read what the operator did in a part when all of it is ticks on send-back items.

  Args:
    repo: Repository root.
    part: The part the operator changed.
    settings: Settings-shaped dict with the `experts`, `routines` and `review` sections.

  Returns:
    Whether an item stands ticked in the part after a tick changed; None when the operator changed anything else, or
    the part's history does not say what they changed.
  """
  span = _continuation.read_operator_span(repo, part, settings)

  # guard: an edit the history cannot give, or one that is more than ticks, is read by the coordinator
  if span.reason is not None or span.base_text is None or _judge_commits(span.operator_commits) is not None:
    return None
  body = _read_body(_atomic_io.to_lf(_atomic_io.read_text(part))[0])[1]
  change = _classify(
      _note_ops.blank_inert_regions(_read_body(span.base_text)[1]), _note_ops.blank_inert_regions(body))

  # guard: an answer to a question in the part is the coordinator's to route
  if change.is_outside or change.blocks or change.has_banner_ticks:
    return None
  return change.has_send_back_ticks and any(item.ticked for item in _send_back.find_all_send_back_items(body))


def _plan_gesture(base: str, text: str, report: dict, class_cfg: dict) -> _Plan:
  """
  Decide which move the operator's ticks and answers since the review's last own commit call for.

  Args:
    base: The document at the review's newest own commit.
    text: The document as it stands, committed.
    report: The structural report of `text`.
    class_cfg: The review class entry.

  Returns:
    The move, or the reason the turn is the coordinator's.
  """
  frontmatter = report[_Report.FRONTMATTER]
  callouts = { callout.head: callout for callout in _note_ops.find_all_agent_callouts(_read_body(text)[1]) }

  # Domain(review.lifecycle):
  # # When an operator's edit is a move no coordinator is needed for
  # An operator's edit is settled without the coordinator only when, since the review's own last commit, the
  # operator changed nothing but ticks, or text inside one callout that a writer signed. The review's own keys in the
  # frontmatter must be as the review left them; any other key may change. Text anywhere else is the operator's
  # message and is read by the coordinator. A single callout without a signature in the document leaves the move to
  # the coordinator, because nothing says whose turn it is; documents written before signatures existed are no
  # exception. The moves that remain are four: an approve gesture of the banner, a send-back of ticked problems, an
  # answer to a question or a decision candidate that a writer of the document's class signed, and the clearing of
  # contradictory ticks. An answer to a callout that no writer of the class signed stays with the coordinator, as
  # does an edit that mixes two kinds of gesture.

  # guard: an agent callout nobody signed may be anyone's, so no move can tell whose turn it is
  if any(callout.signer is None for callout in callouts.values()):
    return _Plan(None, HandoverKind.UNSIGNED_CALLOUT)

  # guard: the review's own keys changed since its last answer
  if _read_body(base)[0] != _read_body(text)[0]:
    return _Plan(None, HandoverKind.REVIEW_KEYS_CHANGED)
  change = _classify(
      _note_ops.blank_inert_regions(_read_body(base)[1]), _note_ops.blank_inert_regions(_read_body(text)[1]))

  # guard: text outside every callout is the operator's to be read by the coordinator
  if change.is_outside:
    return _Plan(None, HandoverKind.TEXT_OUTSIDE_WRITER_BLOCK)
  writers = _list_class_writers(class_cfg, frontmatter)
  signers = { callouts[head].signer for head in change.blocks }

  # guard: an answer to a question nobody of the class wrote is the coordinator's own
  if any(signer not in writers for signer in signers):
    return _Plan(None, HandoverKind.COORDINATOR_QUESTION)
  kinds = [ change.has_banner_ticks, change.has_send_back_ticks, bool(change.blocks) ]

  # guard: a send-back tick that only took a tick away hands nothing back
  if change.has_send_back_ticks and not any(item[_Report.TICKED] for item in report[_Report.SEND_BACK]):
    return _Plan(None, HandoverKind.NO_CASE)

  # a send-back item outranks a banner gesture ticked beside it
  if change.has_send_back_ticks and not change.blocks:
    return _Plan(ContinuationKind.SEND_BACK, None)

  # guard: two kinds of gesture at once are no single move
  if sum(kinds) > 1:
    return _Plan(None, HandoverKind.MIXED_GESTURES)

  # the banner alone: the first ticked approve gesture, on a document waiting for the operator's approve
  if change.has_banner_ticks:
    is_waiting = (
        frontmatter.get(ReviewKey.APPROVED) is not True
        and _continuation.read_text_key(frontmatter, ReviewKey.PHASE) == Bucket.AWAITING_OPERATOR
    )
    return _plan_approve(report) if is_waiting else _Plan(None, HandoverKind.NO_CASE)

  # guard: nothing the operator did calls for a move
  if not change.blocks:
    return _Plan(None, HandoverKind.NO_CASE)
  return _plan_answer(report, change, callouts, text.count("\n") - _read_body(text)[1].count("\n"))


def _plan_approve(report: dict) -> _Plan:
  """
  Pick the approve gesture a ticked banner calls for.

  Args:
    report: The structural report of the document.

  Returns:
    The approve move of the first ticked gesture, or the reason none applies.
  """
  ticked = {
      gesture[_Report.KIND] for gesture in report[_Report.BANNER][_Report.GESTURES]
      if gesture[_Report.TICKED]
  }

  # Domain(review.lifecycle):
  # # Several approve gestures ticked at once
  # The banner offers three approve gestures: the plain approve, the approve that runs the validators on their own,
  # and the approve that skips validation. When more than one is ticked, the first of them in the banner's order is
  # the operator's choice and the others are ignored.

  # the first gesture in the fixed order wins; the others are not mirrored
  case = next(( kind for kind in _GESTURE_ORDER if kind.value in ticked ), None)
  return _Plan(None, HandoverKind.NO_CASE) if case is None else _Plan(case, None)


def _plan_answer(
    report: dict, change: _ChangeRecord, callouts: Mapping[int, _note_ops.AgentCalloutRecord], offset: int,
) -> _Plan:
  """
  Pick the move the operator's answers inside agent callouts call for.

  Args:
    report: The structural report of the document.
    change: What changed since the review's last own commit.
    callouts: The document's agent callouts by head line.
    offset: The number of lines the frontmatter takes, so a report's line maps to a body line.

  Returns:
    `clear-multi-ticks` when every touched callout is ticked more than once, `writer-answer` when the touched
    callouts belong to one writer, otherwise the reason none applies.
  """
  multi = {
      entry[_Report.CALLOUT_LINE] - 1 - offset
      for key in ( _Report.MULTI_TICKED, _Report.BOTH_TICKED ) for entry in report[key]
  }
  touched_multi = change.blocks & multi

  # contradicting ticks are cleared only when they are all the operator did
  if touched_multi:
    is_clear = touched_multi == change.blocks and not change.text_blocks
    return _Plan(ContinuationKind.CLEAR_MULTI_TICKS, None) if is_clear else _Plan(None, HandoverKind.MIXED_GESTURES)
  signers = { callouts[head].signer for head in change.blocks }

  # guard: answers to two writers are no single move
  if len(signers) != 1:
    return _Plan(None, HandoverKind.MIXED_GESTURES)
  return _Plan(ContinuationKind.WRITER_ANSWER, None, next(iter(signers)))


# ----------------------------------------------------------------------------------------
class _Move:
  """
  One mechanical move on a document under review, made on the operator's gesture or on its entry.

  Writes keys, queues writers, repaints and commits; any failure goes back to the text before the move, or, once a
  writer stands in the queue, commits what holds the queued writers and leaves the turn to the coordinator.

  Notes:
    - Rewrites and commits the document and queues expert jobs.
  """

  def __init__(self, repo: Path, doc: Path, class_cfg: dict) -> None:
    """
    Bind the move to its document.

    Args:
      repo: Repository root.
      doc: The review document.
      class_cfg: The review class entry.
    """
    self._repo = repo
    self._doc = doc
    self._class_cfg = class_cfg

    # the text before the move, which a failure before any queued writer goes back to
    self._original = _atomic_io.read_text(doc)

    # the text a later failure goes back to once a writer stands in the queue
    self._kept: str | None = None

    # the parts the move rewrote, as they were before it
    self._parts_before: dict[Path, str] = {}

  def run(self, case: ContinuationKind, signer: str | None) -> dict:
    """
    Make one move and hand the turn over when it cannot be completed.

    Args:
      case: The move to make.
      signer: The writer a `writer-answer` move asks again.

    Returns:
      The record of the move made, or of the handover.

    Raises:
      WorkerTerminated: When the runtime asked the worker to stop; the document is committed or untouched by then,
        unless settling it failed, which stderr names.
    """
    # a stop asked for in the middle of the move leaves the document committed or untouched, then ends the worker
    try:
      return self._run_or_hand_over(case, signer)
    except WorkerTerminated:
      self._settle_interrupted()
      raise

  def _run_or_hand_over(self, case: ContinuationKind, signer: str | None) -> dict:
    """
    Make one move, or undo it and hand the turn over when it fails.

    Args:
      case: The move to make.
      signer: The writer a `writer-answer` move asks again.

    Returns:
      The record of the move made, or of the handover.
    """
    # the move either completes or goes back and leaves the turn to the coordinator
    try:
      return _continuation.build_mechanical_record(case, self._make(case, signer))
    except _MoveRefusedError as error:
      return self._hand_over(error.reason)
    # waiver: every failure of the move goes back to a committed state and wakes the coordinator, whatever raised it
    except Exception as error:  # pylint: disable=broad-exception-caught
      sys.stderr.write(f"coordinator-dispatch: {self._doc}: move failed: {type(error).__name__}: {error}\n")
      return self._hand_over(HandoverKind.ERROR)

  def _make(self, case: ContinuationKind, signer: str | None) -> str:
    """
    Make the move and commit it.

    Args:
      case: The move to make.
      signer: The writer a `writer-answer` move asks again.

    Returns:
      The sha of the move's last commit.
    """
    # each move has its own steps
    if case in _GESTURE_ORDER:
      return self._approve(case)
    if case is ContinuationKind.SEND_BACK:
      return self._send_back()
    if case is ContinuationKind.CLEAR_MULTI_TICKS:
      return self._clear_multi_ticks()
    if case is ContinuationKind.WRITER_ANSWER:
      return self._answer(str(signer))
    return self._enter(case)

  def _hand_over(self, reason: HandoverKind) -> dict:
    """
    Undo a move that stopped and leave the turn to the coordinator.

    Args:
      reason: Why the move stopped.

    Returns:
      The record of the handover.
    """

    # Domain(review.lifecycle):
    # # A failed move leaves nothing half done
    # A move that fails before any writer is queued puts the operator's text back exactly as it was and commits
    # nothing, so the coordinator reads the operator's own edit. Once a writer is queued the move cannot be undone,
    # so what the move kept, the text that names the queued writer, is committed and the coordinator takes over from
    # there.

    # a move that queued nobody goes back to the text before it, with nothing committed
    try:
      if self._kept is None:
        if _atomic_io.read_text(self._doc) != self._original:
          _atomic_io.write_text_atomic(self._doc, self._original)
        self._put_parts_back()
        return _continuation.build_model_record(reason)

      # once a writer stands in the queue, the text naming it is committed for the coordinator to go on from
      if _atomic_io.read_text(self._doc) != self._kept:
        _atomic_io.write_text_atomic(self._doc, self._kept)
      _commit_doc.commit_doc(self._repo, self._doc, _Subject.HANDOVER)
    # waiver: whatever stops the put-back, the tree is left as it is and the coordinator is still woken
    except Exception as error:  # pylint: disable=broad-exception-caught
      sys.stderr.write(f"coordinator-dispatch: {self._doc}: handover failed: {type(error).__name__}: {error}\n")
      return _continuation.build_model_record(reason)
    return _continuation.build_model_record(reason, is_handed_over = True)

  def _settle_interrupted(self) -> None:
    """
    Leave no uncommitted text of a move the runtime stopped half way.

    Notes:
      - A failure is traced on stderr and never raised, so the stop itself still ends the worker.
    """
    # the clean-up runs whole, whatever other stop arrives meanwhile
    with TerminationHold.hold():
      try:
        # guard: the move's commit landed, or nothing was written yet
        if not _git_ops.read_status(self._repo, [ self._doc, *self._parts_before ]):
          return

        # nobody is queued, so the text goes back to what the operator left
        if self._kept is None:
          _atomic_io.write_text_atomic(self._doc, self._original)
          self._put_parts_back()
          return

        # a writer stands in the queue, so the text naming it is committed for the coordinator to go on from; the
        # icon repaint is skipped, because the grace the runtime gives is short
        _atomic_io.write_text_atomic(self._doc, self._kept)
        _commit_doc.commit_doc(self._repo, self._doc, _Subject.HANDOVER, is_repainted = False)
      # waiver: whatever stops the clean-up, the worker still has to end on the stop it was asked for
      except Exception as error:  # pylint: disable=broad-exception-caught
        sys.stderr.write(f"coordinator-dispatch: {self._doc}: stop not settled: {type(error).__name__}: {error}\n")

  def _put_parts_back(self) -> None:
    """
    Give every part the move rewrote the text it had before.

    Raises:
      OSError: When a part cannot be written.
    """
    for part, text in self._parts_before.items():
      _atomic_io.write_text_atomic(part, text)

  def _read(self) -> tuple[str, dict]:
    """
    Read the document and its review keys.

    Returns:
      The text with LF line endings and the review keys of its report.
    """
    text = _atomic_io.to_lf(_atomic_io.read_text(self._doc))[0]
    return text, _note_ops.build_report(text)[_Report.FRONTMATTER]

  def _write_keys(self, changes: Mapping[str, object]) -> str:
    """
    Write frontmatter keys into the document in one write.

    Args:
      changes: The value per key; `None` removes the key.

    Returns:
      The text written.
    """
    # the keys are set on an LF copy and the document keeps its own line ending
    lf_text, ending = _atomic_io.to_lf(_atomic_io.read_text(self._doc))
    for key, value in changes.items():
      lf_text = _note_ops.set_key(lf_text, key, value)
    written = _atomic_io.restore_ending(lf_text, ending)
    _atomic_io.write_text_atomic(self._doc, written)
    return written

  def _dispatch(self, expert: str, section_id: str | None) -> None:
    """
    Queue one writer's turn on the document.

    Args:
      expert: The expert asked to write.
      section_id: The section the expert owns, or `None` for a main writer.

    Raises:
      _MoveRefusedError: When the dispatch is refused, fails, or answers with a warning.
      WorkerTerminated: When the runtime asked the worker to stop meanwhile; the writer is queued by then.
    """
    # a stop asked for while the writer is queued waits until the text naming that writer is remembered
    with TerminationHold.hold():
      # a dispatch that does not go through cleanly is the coordinator's to judge
      try:
        answer = _writer_dispatch.dispatch_writer(self._repo, self._doc, expert, section_id = section_id)
      except (DispatchRefusalError, DispatchQueueError, RuntimeError, OSError) as error:
        sys.stderr.write(f"coordinator-dispatch: {self._doc}: dispatch of {expert} refused: {error}\n")
        raise _MoveRefusedError(HandoverKind.DISPATCH_REFUSED) from error

      # the text that names the queued writer is what a later failure commits
      self._kept = _atomic_io.read_text(self._doc)

    # guard: a warning of the dispatch is reported by the coordinator, never passed over
    if answer.get(JobKey.WARNINGS):
      raise _MoveRefusedError(HandoverKind.DISPATCH_REFUSED)

  def _paint(self) -> None:
    """
    Repaint the document's banner.

    Raises:
      _MoveRefusedError: When the banner could not be painted.
    """
    # guard: a banner left stale is a move not made
    if _note_ops.paint_file(self._repo, self._doc) != 0:
      raise _MoveRefusedError(HandoverKind.ERROR)

  def _commit(self, subject: str, history: tuple[str, ...] = (), *, is_required: bool = True) -> str:
    """
    Commit the document as the move's commit.

    Args:
      subject: The commit subject.
      history: The log lines the commit carries.
      is_required: Whether a commit that changed nothing stops the move.

    Returns:
      The sha of the commit, or the newest commit's when nothing needed committing.

    Raises:
      _MoveRefusedError: When a required commit was not made.
    """
    result = _commit_doc.commit_doc(self._repo, self._doc, subject, history = history)

    # guard: a move that had to commit and committed nothing was not made
    if not result.get(_Report.COMMITTED):
      if is_required:
        raise _MoveRefusedError(HandoverKind.ERROR)
      return _continuation.read_head(self._repo)
    return str(result[_Report.SHA])

  def _approve(self, case: ContinuationKind) -> str:
    """
    Mirror an approve gesture and enter the phase it leads to.

    Args:
      case: The approve gesture.

    Returns:
      The sha of the move's last commit.
    """
    text, frontmatter = self._read()
    validators = _continuation.read_section_writers(self._class_cfg, Bucket.VALIDATION)
    terminals = _continuation.read_section_writers(self._class_cfg, Bucket.TERMINAL)
    was_clean = _continuation.read_text_key(frontmatter, ReviewKey.AUTORUN) == AutorunState.CLEAN
    changes: dict[str, object] = { ReviewKey.APPROVED: True, ReviewKey.SKIP_VALIDATION: None }

    # Domain(review.lifecycle):
    # # What an approve gesture does when no coordinator is needed
    # An approve accepts the document as it stands, so its edit marks are folded into final text first. The plain
    # approve then asks the validators, unless an autorun stopped clean before it, in which case the validators are
    # skipped. The autorun approve starts a run in which main rounds and validator barriers follow each other on
    # their own. The approve that skips validation records the skip and goes past the validators. Past the
    # validators come the terminal writers when the class has them, and the document is closed otherwise. A
    # validator with a condition of its own needs a judgement of that condition, so such an approve is left to the
    # coordinator.

    # the next phase follows from the gesture and from the writers the class declares
    use_validators = bool(validators) and not (
        case is ContinuationKind.APPROVE_SKIP_VALIDATION or (case is ContinuationKind.APPROVE and was_clean))
    if case is ContinuationKind.APPROVE_SKIP_VALIDATION:
      changes[ReviewKey.SKIP_VALIDATION] = True
    if case is ContinuationKind.APPROVE_AUTORUN and use_validators:
      changes.update({ ReviewKey.AUTORUN: AutorunState.RUNNING, ReviewKey.AUTORUN_CYCLES: 0 })
    else:
      changes.update({ ReviewKey.AUTORUN: None, ReviewKey.AUTORUN_CYCLES: None })

    # guard: a validator with a condition of its own needs a judgement no script makes
    if use_validators and any(self._has_condition(section_id) for section_id in validators):
      raise _MoveRefusedError(HandoverKind.VALIDATOR_CONDITION)

    # guard: an old journal is sorted by somebody who reads it before the document closes
    if not use_validators and not terminals and _journal.find_all_unsorted(text):
      raise _MoveRefusedError(HandoverKind.JOURNAL_UNSORTED)

    # guard: closing the document writes no log line, so it closes only one whose review log already holds a line
    if not use_validators and not terminals and not _journal.has_log_line(text):
      raise _MoveRefusedError(HandoverKind.HISTORY_EMPTY)
    self._fold()

    # the phase and its writers, then the banner, then the one commit
    writers = validators if use_validators else terminals
    phase = Bucket.VALIDATORS if use_validators else Bucket.TERMINALS if terminals else None
    self._write_keys({ **changes, ReviewKey.PHASE: phase })
    for section_id, name in writers.items():
      self._dispatch(name, section_id)

    # with a phase entered, the banner is repainted and the move is committed
    next_words = _Next.VALIDATORS if use_validators else _Next.TERMINALS if terminals else _Next.FINALIZE
    subject = _Subject.APPROVE.format(kind = case.value, next = next_words)
    if phase is not None:
      self._paint()
      return self._commit(subject)
    return self._finalize(subject)

  def _has_condition(self, section_id: str) -> bool:
    """
    Report whether a validation slot carries a condition of its own.

    Args:
      section_id: The slot's section id.

    Returns:
      `True` when the slot's entry names a condition.
    """
    entry = ((self._class_cfg.get(JobKey.EXPERTS) or {}).get(Bucket.VALIDATION) or {}).get(section_id) or {}
    return isinstance(entry, dict) and entry.get(_WHEN) is not None

  def _fold(self) -> None:
    """
    Fold the edit marks of the document and of its parts into final text.

    Raises:
      _MoveRefusedError: When the document's pinned marker style cannot fold.
    """
    # guard: a pinned style the fold does not know leaves the document as it is
    try:
      style = _finalize.read_document_edit_marker_style(self._doc)
      folded = { path: _finalize.fold_text(_atomic_io.read_text(path), style = style)
                 for path in ( self._doc, *_parts.list_parts(self._doc) ) }
    except ValueError as error:
      raise _MoveRefusedError(HandoverKind.FOLD_FAILED) from error

    # a part's text before the fold is kept, so a move that fails gives it back
    for path, text in folded.items():
      if (before := _atomic_io.read_text(path)) != text:
        if path != self._doc:
          self._parts_before[path] = before
        _atomic_io.write_text_atomic(path, text)

  def _finalize(self, subject: str) -> str:
    """
    Commit the approved state and finalize the document.

    Args:
      subject: The subject of the approve's commit.

    Returns:
      The sha of the finalize's commit.
    """
    self._commit(subject)

    # from here on a failure goes back to the committed state, which is already the coordinator's to go on from
    self._kept = _atomic_io.read_text(self._doc)

    # a finalize that raised may have written the document; the handover puts the committed text back
    try:
      code = _finalize.finalize_file(self._repo, self._doc)
    # waiver: whatever the finalize raised, the document goes back to the committed state
    except Exception as error:  # pylint: disable=broad-exception-caught
      sys.stderr.write(f"coordinator-dispatch: {self._doc}: finalize failed: {type(error).__name__}: {error}\n")
      raise _MoveRefusedError(HandoverKind.FINALIZE_UNCOMMITTED) from error

    # guard: a refused finalize changed nothing; the coordinator folds what stands in its way
    if code != 0:
      raise _MoveRefusedError(HandoverKind.FINALIZE_REFUSED)
    return _continuation.read_head(self._repo)

  def _send_back(self) -> str:
    """
    Hand the ticked problems back to the producer and close the cycle.

    Notes:
      - Takes the changed mark off the document's parts, and gives it back when the commit fails.

    Returns:
      The sha of the move's commit.
    """
    lf_text, ending = _atomic_io.to_lf(_atomic_io.read_text(self._doc))
    count = _send_back.count_ticked(self._doc, _fm.parse(lf_text)[1])

    # the verb's text is written whole and committed with the line that says how many went back
    _atomic_io.write_text_atomic(self._doc, _atomic_io.restore_ending(_send_back.send_back_text(lf_text), ending))
    line = Lockit.text(LockitKey.HISTORY_SENT_BACK, _language.resolve_language(self._doc)).format(count = count)

    # the parts go with the document or not at all: their text is kept first, so a move that fails or is stopped at
    # any moment gives it back
    self._parts_before.update({ part: _atomic_io.read_text(part) for part in _parts.list_changed(self._doc) })
    _parts.unmark_parts(self._doc)
    return self._commit(_Subject.SEND_BACK.format(count = count), ( line, ))

  def _clear_multi_ticks(self) -> str:
    """
    Clear the ticks of every question and candidate ticked more than once.

    Returns:
      The sha of the move's commit.
    """
    lf_text, ending = _atomic_io.to_lf(_atomic_io.read_text(self._doc))
    lang = _language.resolve_language(self._doc)

    # every contradicting question and candidate is cleared and told so, in the document's language
    updated = _note_ops.clear_multi_ticked_questions(lf_text, Lockit.text(LockitKey.QUESTION_MULTI_TICKED, lang))
    updated = _note_ops.clear_both_ticked_candidates(updated, Lockit.text(LockitKey.CANDIDATE_BOTH_TICKED, lang))
    _atomic_io.write_text_atomic(self._doc, _atomic_io.restore_ending(updated, ending))
    self._paint()
    return self._commit(_Subject.CLEAR_MULTI_TICKS)

  def _answer(self, signer: str) -> str:
    """
    Ask again the writer whose callout the operator answered.

    Args:
      signer: The writer that signed the answered callouts.

    Returns:
      The sha of the move's commit.
    """
    _text, frontmatter = self._read()
    phase = _continuation.read_text_key(frontmatter, ReviewKey.PHASE)
    is_approved = frontmatter.get(ReviewKey.APPROVED) is True
    chain = _continuation.read_chain(self._class_cfg, dict(frontmatter))
    terminals = {
        name: section_id
        for section_id, name in _continuation.read_section_writers(self._class_cfg, Bucket.TERMINAL).items()
    }

    # Domain(review.lifecycle):
    # # An answer goes to the writer that asked
    # When the operator answers a question or a decision candidate a writer of the document's class asked, and
    # changed nothing else, the answer goes back to that writer and no coordinator is needed. Before approval the
    # main round opens again from the first writer of the chain, which must be the writer that asked; the round
    # counter is not advanced and an autorun that stopped clean is forgotten. In the terminal phase of an approved
    # document only the terminal writer that asked is asked again. Every other case is left to the coordinator.

    # the main round opens again from the writer that asked
    if not is_approved and phase in ( Phase.MAIN, Bucket.AWAITING_OPERATOR ) and chain and chain[0] == signer:
      changes: dict[str, object] = {
          ReviewKey.PHASE: Phase.MAIN, ReviewKey.MAIN_DONE: _note_ops.serialize_main_done([]),
      }
      if _continuation.read_text_key(frontmatter, ReviewKey.AUTORUN) == AutorunState.CLEAN:
        changes.update({ ReviewKey.AUTORUN: None, ReviewKey.AUTORUN_CYCLES: None })
      self._write_keys(changes)
      self._dispatch(signer, None)

    # a terminal writer that asked in the terminal phase is asked again alone
    elif is_approved and phase == Bucket.TERMINALS and signer in terminals:
      self._dispatch(signer, terminals[signer])
    else:
      raise _MoveRefusedError(HandoverKind.NO_CASE)

    # the banner shows the writer's turn and the move is committed
    self._paint()
    return self._commit(_Subject.WRITER_ANSWER.format(expert = signer))

  def _enter(self, case: ContinuationKind) -> str:
    """
    Open the review loop on a fresh entry.

    Args:
      case: `entry-writer` or `entry-operator`.

    Returns:
      The sha of the move's commit, or the newest commit's when the entry changed nothing in the document.
    """
    _text, frontmatter = self._read()

    # a fresh start asks the first writer of the chain; a submit leaves the turn to the operator
    if case is ContinuationKind.ENTRY_WRITER:
      expert = _continuation.read_chain(self._class_cfg, dict(frontmatter))[0]
      self._dispatch(expert, None)
      subject = _Subject.ENTRY_WRITER.format(expert = expert)
    else:
      subject = _Subject.ENTRY_OPERATOR

    # the banner is repainted, and committed only when it changed
    self._paint()
    return self._commit(subject, is_required = False)


def _plan_entry(text: str, report: dict, class_cfg: dict) -> _Plan:
  """
  Decide whether a review entry opens the loop by the class alone.

  Args:
    text: The document's text.
    report: The structural report of the document.
    class_cfg: The review class entry.

  Returns:
    `entry-writer` for a fresh start, `entry-operator` for a fresh submit, otherwise the reason the entry is the
    coordinator's.
  """
  frontmatter = report[_Report.FRONTMATTER]
  chain = _continuation.read_chain(class_cfg, dict(frontmatter))
  done = _note_ops.parse_main_done(_continuation.read_text_key(frontmatter, ReviewKey.MAIN_DONE))
  phase = _continuation.read_text_key(frontmatter, ReviewKey.PHASE)
  round_no = _continuation.read_count_key(frontmatter, ReviewKey.ROUND)

  # Domain(review.lifecycle):
  # # A fresh entry opens the loop by itself
  # A document that has just entered review in a new cycle, with no command waiting, opens the loop without the
  # coordinator. A fresh start asks the first writer of the chain. A fresh submit already recorded every writer as
  # heard, so the turn is the operator's and nothing is asked. A start that resumes a stopped cycle, a document that
  # carries any trace of approval, autorun or validation, and an entry whose seeding is incomplete are left to the
  # coordinator.

  # guard: a document without its banner or its review log is not fully seeded
  if not report[_Report.BANNER][_Report.PRESENT] or not _journal.has_log(text):
    return _Plan(None, HandoverKind.ENTRY_NOT_FRESH)

  # guard: an old journal of the document is sorted by somebody who reads it
  if _journal.find_all_unsorted(text):
    return _Plan(None, HandoverKind.JOURNAL_UNSORTED)

  # guard: any trace of an earlier cycle means the entry resumes one
  is_traced = (
      frontmatter.get(ReviewKey.APPROVED) is True or frontmatter.get(ReviewKey.SKIP_VALIDATION) is not None
      or frontmatter.get(ReviewKey.AUTORUN) is not None or frontmatter.get(ReviewKey.AUTORUN_CYCLES) is not None
      or _continuation.read_count_key(frontmatter, ReviewKey.VALIDATION_ROUND) != 0
  )
  if is_traced:
    return _Plan(None, HandoverKind.ENTRY_NOT_FRESH)

  # guard: a class without a main chain sets no first turn
  if not chain:
    return _Plan(None, HandoverKind.NO_CASE)

  # a fresh start and a fresh submit each leave one state behind
  flat_chain = [ _parser.flatten_expert_name(name) for name in chain ]
  if phase == Phase.MAIN and not done and round_no == 1:
    return _Plan(ContinuationKind.ENTRY_WRITER, None)
  if phase == Bucket.AWAITING_OPERATOR and sorted(done) == sorted(flat_chain) and round_no == 1 + max(1, len(chain)):
    return _Plan(ContinuationKind.ENTRY_OPERATOR, None)
  return _Plan(None, HandoverKind.ENTRY_NOT_FRESH)


def settle_wake(repo: Path, note: Path, trigger: str, settings: dict) -> dict:
  """
  Make the move a coordinator wake calls for without the coordinator, when the move is mechanical.

  Guarantees:
    - No failure is raised; a failure of any kind is answered with a record that leaves the turn to the coordinator.
    - A stop the runtime asked for is the one thing that leaves the call as an exception; the document is then
      committed or as it was before the call, unless settling it failed, which stderr names.
    - A record whose `path` is `mechanical` means the move was made and committed.
    - Any other record means the coordinator takes the turn; `handed_over` is set only when the document was
      committed for it, and otherwise the document is untouched unless putting the operator's text back failed.
    - Every call that returns appends one line to the continuation journal.

  Notes:
    - Commits the document and queues expert jobs when a move is made, and journals every decision.
    - A failure while judging is traced on stderr and reported to the error ledger as a warning incident for the
      document, leaving the document untouched and the turn to the coordinator.
    - A judgement that answers normally closes an earlier such incident of the document.

  Args:
    repo: Repository root.
    note: The review document.
    trigger: The wake's trigger token.
    settings: Settings-shaped dict with the `experts`, `routines` and `review` sections.

  Returns:
    A record with `path` set to `mechanical`, `case` the move made and `sha` its commit; or `path` set to `model`,
    `reason` why the wake is the coordinator's and `handed_over` whether a move was committed for it to go on from.

  Raises:
    WorkerTerminated: When the runtime asked the worker to stop.
  """

  # Contract:
  # This function NEVER raises a failure; whatever goes wrong while judging or making the move is answered with a
  # record that leaves the turn to the coordinator. Only a stop the runtime asked for leaves it as an exception,
  # `WorkerTerminated`, and the document MUST then be committed or as it was before the call, unless settling it
  # failed; a failed settling is named on stderr and never replaces the stop.
  # A record whose `path` is `mechanical` means the move was made and committed.
  # Any other record means the coordinator must take the turn; the record says `handed_over` only when the document
  # was committed for it, and otherwise the document is untouched unless putting the operator's text back failed.

  # Contract:
  # Every call that returns appends exactly one line to the continuation journal, whatever the outcome; a journal
  # that cannot be written never changes the answer.

  # whatever fails while judging leaves the document untouched and the turn to the coordinator
  incident = _error_report.build_incident(PluginErrorIncident.OPERATOR_MOVE, repo, note)
  try:
    result = _settle(repo, note, trigger, settings)
  # waiver: a failure of the judgement itself must never lose the wake, whatever raised it
  except Exception as error:  # pylint: disable=broad-exception-caught
    detail = f"{note}: move not judged: {type(error).__name__}: {error}"
    sys.stderr.write(f"coordinator-dispatch: {detail}\n")
    _error_report.report_marked_warning(
        repo, cause = PluginErrorCause.OPERATOR_MOVE_FAILED, incident = incident, detail = detail,
    )
    result = _continuation.build_model_record(HandoverKind.ERROR)
  else:
    # a judgement that ran to its answer closes the incident an earlier failure on the document opened
    _error_report.resolve_marked(repo, incident)

  # Domain(review.coordinator):
  # # Every settling decision is journaled
  # Each wake offered for a mechanical move leaves one journal line, whether the move was made or the turn went to
  # the coordinator, and a handover names its reason. A turn that did not reach the coordinator can therefore always
  # be explained afterwards. A wake the runtime cut short was not decided and leaves no line; it is offered again on
  # the next pass and journaled then.

  # one journal line per decision
  _continuation.write_journal(repo, {
      _continuation.Wire.DOC: _continuation.read_rel(repo, note), _TRIGGER: trigger,
      **{ key: value for key, value in result.items() if key != _continuation.Wire.UNFINISHED },
  })
  return result


def _settle(repo: Path, note: Path, trigger: str, settings: dict) -> dict:
  """
  Judge a wake and make its move when the move is mechanical.

  Args:
    repo: Repository root.
    note: The review document.
    trigger: The wake's trigger token.
    settings: Settings-shaped dict with the `experts`, `routines` and `review` sections.

  Returns:
    The record of the move made, or of the reason the wake is the coordinator's.
  """
  plan, class_cfg = _judge(repo, note, trigger, settings)

  # guard: a wake no move fits is the coordinator's
  if plan.case is None:
    return _continuation.build_model_record(plan.reason or HandoverKind.NO_CASE)
  return _Move(repo, note, class_cfg).run(plan.case, plan.signer)


def _judge(repo: Path, note: Path, trigger: str, settings: dict) -> tuple[_Plan, dict]:
  """
  Decide which move, if any, a wake calls for.

  Args:
    repo: Repository root.
    note: The review document.
    trigger: The wake's trigger token.
    settings: Settings-shaped dict with the `experts`, `routines` and `review` sections.

  Returns:
    The move or the reason none fits, and the document's review class entry.
  """
  # guard: only an operator's gesture and a review entry are settled here
  if trigger not in ( _OPERATOR_EDIT, _REVIEW_ENTRY ):
    return _Plan(None, HandoverKind.NO_CASE), {}
  class_cfg = _doc_class.class_for_file(settings, _core_settings.query_settings_root_for(note), note)

  # guard: without a class there is no chain to follow
  if class_cfg is None:
    return _Plan(None, HandoverKind.NO_CLASS), {}
  text = _atomic_io.to_lf(_atomic_io.read_text(note))[0]
  markers = _job_markers.read_checked(repo, note)
  report = _note_ops.build_report(text, markers, report = class_cfg.get(JobKey.REPORT) is True)
  frontmatter = report[_Report.FRONTMATTER]
  parts = _note_ops.list_part_states(note)

  # the common conditions every move shares, in a fixed order
  checks = (
      ( report[_Report.PARSE_FAILED], HandoverKind.PARSE_FAILED ),
      ( frontmatter.get(ReviewKey.ACTIVE) is not True, HandoverKind.NOT_ACTIVE ),
      ( class_cfg.get(JobKey.REPORT) is True, HandoverKind.REPORT_CLASS ),
      ( bool(report[_Report.UNKNOWN_KEYS]), HandoverKind.UNKNOWN_KEYS ),
      ( _note_ops.has_open_command(text) or any(part.has_command for part in parts), HandoverKind.OPEN_COMMAND ),
      ( bool(markers.get(JobMarker.ACTIVE_JOB)), HandoverKind.WRITER_IN_FLIGHT ),
  )
  if (reason := next(( reason for is_found, reason in checks if is_found ), None)) is not None:
    return _Plan(None, reason), class_cfg

  # an entry is judged by its state; an operator's gesture by what changed since the review's last answer
  if trigger == _REVIEW_ENTRY:
    return _plan_entry(text, report, class_cfg), class_cfg

  # guard: what the operator changed in a part is read by the coordinator, unless it is send-back ticks alone
  ticks = [ _read_part_ticks(repo, part, settings)
            for part in _coordinator_dispatch.list_operator_parts(repo, note, settings) ]
  if None in ticks:
    return _Plan(None, HandoverKind.PART_EDIT), class_cfg
  span = _continuation.read_operator_span(repo, note, settings)

  # guard: a span the history cannot give is the coordinator's
  if span.reason is not None or span.base_text is None:
    return _Plan(None, span.reason or HandoverKind.HISTORY_UNREADABLE), class_cfg

  # guard: every operator commit must hold ticks and answers alone
  if (reason := _judge_commits(span.operator_commits)) is not None:
    return _Plan(None, reason), class_cfg
  plan = _plan_gesture(span.base_text, text, report, class_cfg)

  # a problem ticked in a part hands the document back and outranks an approve ticked beside it
  if any(ticks):
    if plan.case in ( *_GESTURE_ORDER, ContinuationKind.SEND_BACK ) or plan.reason == HandoverKind.NO_CASE:
      return _Plan(ContinuationKind.SEND_BACK, None), class_cfg
    return _Plan(None, plan.reason or HandoverKind.MIXED_GESTURES), class_cfg

  # guard: the document is not approved while a part of it waits for an answer
  if plan.case in _GESTURE_ORDER and any(part.is_waiting for part in parts):
    return _Plan(None, HandoverKind.PART_WAITING), class_cfg
  return plan, class_cfg
