"""
Mechanical continuations of the review loop and the checks that allow them.

The postman makes the next move of a review itself, without waking the coordinator, when an expert's finished job
leads to a move that follows from the document's class and its review state alone. The module tells whether the
operator entered text of their own since the review's last answer, matches a document's finished jobs against the
continuations the postman may make, lands the jobs and makes the matched move, and journals every decision. A move
that cannot be completed after the landing is handed over to the coordinator with the landing committed.
"""
from __future__ import annotations

from typing import NamedTuple

import contextlib
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path, PurePath

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable, Collection, Mapping, Sequence


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
import review_coordinator_dispatch as _coordinator_dispatch  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import atomic_io as _atomic_io  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import collect_ops as _collect_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
import review_parts as _parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import git_ops as _git_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import job_markers as _job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_journal as _journal  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_note_ops as _note_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import size_gate as _size_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import writer_dispatch as _writer_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_history as _doc_history  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import operator_text as _operator_text  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: `import parser` is the local sibling parser.py, not the removed stdlib `parser` module
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import parser as _parser  # noqa: E402  # pylint: disable=wrong-import-position,deprecated-module,import-error
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_error_report as _error_report  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from errors import (  # noqa: E402
    DispatchQueueError, DispatchRefusalError, JobConsumeError, ParseError, SettingsReadError,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from keys import (  # noqa: E402
    DEFAULT_AUTORUN_MAX_CYCLES, AutorunState, Bucket, ContinuationKind, HandoverKind, JobFile, JobKey, JobMarker,
    Outcome, Paths, Phase, PluginErrorCause, PluginErrorIncident, ReviewKey,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from review_termination_hold import TerminationHold, WorkerTerminated  # noqa: E402


# The prefix a marketplace plugin's routine or expert name carries before its short name.
_PLUGIN_PREFIX = "lazy-"

# The separator between the segments of an expert or routine name.
_NAME_SEP = "."

# How undecodable bytes of git's output are read: replaced, never fatal.
_DECODE_ERRORS = "replace"

# ----------------------------------------------------------------------------------------
class OperatorSpanRecord(NamedTuple):
  """
  The operator's commits since the review's last own commit, with the document as that commit left it.

  Attributes:
    base_text: The document's text at the review's newest own commit, or `None` when the span cannot be read.
    operator_commits: The operator's commits of the span, oldest first.
    reason: Why the span cannot be read, or `None` when it can.
  """

  base_text: str | None
  operator_commits: tuple[_doc_history.RevisionRecord, ...]
  reason: HandoverKind | None


# ----------------------------------------------------------------------------------------
def _read_worktree_reason(repo: Path, rel: str) -> HandoverKind | None:
  """
  Report why the document's working-tree state stops a mechanical continuation.

  Args:
    repo: Repository root.
    rel: The document's path relative to `repo`.

  Returns:
    `DIRTY_WORKTREE` when the document differs from `HEAD`, `HISTORY_UNREADABLE` when git cannot say, `None` when the
    document is committed and unchanged.
  """
  # the document's own status line, its name taken literally and an untracked file always listed
  try:
    proc = subprocess.run(
        # waiver: git CLI vocabulary
        [ "git", "--literal-pathspecs", "status", "--porcelain", "-z", "--untracked-files=all", "--", rel ],
        cwd = repo, capture_output = True, check = False,
    )
  except OSError:
    return HandoverKind.HISTORY_UNREADABLE

  # guard: a status git could not give says nothing about whose edit the tree holds
  if proc.returncode != 0:
    return HandoverKind.HISTORY_UNREADABLE

  # any status line is an edit nobody committed, so nobody can say whose it is
  return HandoverKind.DIRTY_WORKTREE if proc.stdout.strip() else None


def _find_bot_owner(email: str, settings: dict) -> str | None:
  """
  Name the plugin owner a system address commits for.

  Args:
    email: The commit's author address.
    settings: Settings-shaped dict with the `experts` and `routines` sections.

  Returns:
    The first segment of the name of the one registered expert or routine the address belongs to, without the
    plugin prefix; `None` when no entry or more than one owner claims the address.
  """
  # every registered entry whose address the commit carries, or a dotted-prefix subsystem of it, names an owner
  owners: set[str] = set()
  for block in ( JobKey.EXPERTS, JobKey.ROUTINES ):
    for name, entry in (settings.get(block) or {}).items():
      # guard: the version sentinel and a malformed entry register no address
      if name == JobKey.VERSION or not isinstance(entry, dict):
        continue
      registered = (entry.get(JobKey.GIT_AUTHOR) or {}).get(JobKey.EMAIL, "")
      if registered and _coordinator_dispatch.is_bot_email(email, { registered }):
        owners.add(name.split(_NAME_SEP, 1)[0].removeprefix(_PLUGIN_PREFIX))

  # guard: an address nobody registered, or one two owners share, names no owner
  if len(owners) != 1:
    return None
  return next(iter(owners)) or None


def _read_span_shas(repo: Path, sha: str, rel: str) -> set[str] | None:
  """
  Return the commits git lists as changing the document after a given commit.

  Notes:
    - The document is looked up under its current name only, so the answer is complete only when no rename of it
      lies inside the span.

  Args:
    repo: Repository root.
    sha: The commit the span starts after; it and its ancestors are left out.
    rel: The document's current path relative to `repo`.

  Returns:
    The full SHA of every listed commit; `None` when git cannot say. A non-merge commit reachable from `HEAD` and not
    from `sha` is listed when it changed the document. A merge is listed when it differs from a parent that is `sha`
    itself or is not reachable from `sha`.
  """
  # the span is listed by ancestry and with no history simplification, so a merge that kept one side's version and
  # a commit on a side line are both in it; a merge is listed when it differs from a parent that is `sha` itself or
  # is not reachable from `sha`; the document's current name holds for the whole span, because the caller stops at
  # any rename inside it before asking
  try:
    proc = subprocess.run(
        # waiver: git CLI vocabulary
        [ "git", "--literal-pathspecs", "rev-list", "--full-history", f"{sha}..HEAD", "--", rel ],
        cwd = repo, capture_output = True, check = False,
    )
  except OSError:
    return None

  # guard: a listing git could not give leaves the answer unknown
  if proc.returncode != 0:
    return None
  return set(proc.stdout.decode(errors = _DECODE_ERRORS).split())


def _read_rename_shas(repo: Path, rel: str) -> set[str] | None:
  """
  Return the commits of the document's history that renamed it or copied it from another name.

  The history is followed back across the document's earlier names, so a rename that predates the current name is
  found too.

  Args:
    repo: Repository root.
    rel: The document's current path relative to `repo`.

  Returns:
    The full SHA of every such commit, an empty set when there is none, `None` when git cannot say.
  """
  # the rename-following log, narrowed to the commits whose change of the document is a rename or a copy
  try:
    proc = subprocess.run(
        # waiver: git CLI vocabulary
        [ "git", "--literal-pathspecs", "log", "--follow", "-M", "--diff-filter=RC", "--format=%H", "--", rel ],
        cwd = repo, capture_output = True, check = False,
    )
  except OSError:
    return None

  # guard: a listing git could not give leaves the answer unknown
  if proc.returncode != 0:
    return None
  return set(proc.stdout.decode(errors = _DECODE_ERRORS).split())


def _read_bot_commit_reason(record: _doc_history.RevisionRecord, settings: dict) -> HandoverKind | None:
  """
  Report why a commit of another system identity counts as the operator's text.

  Args:
    record: The commit, authored under a system address that does not answer for the review.
    settings: Settings-shaped dict with the `experts` and `routines` sections.

  Returns:
    `None` when the commit changed only frontmatter keys outside the review's own and sections its owner protects;
    otherwise the reason it cannot be passed over.
  """
  # guard: a commit without both texts is one the history does not read
  if record.parent_text is None or record.text is None:
    return HandoverKind.HISTORY_UNREADABLE

  # guard: an address that names no single owner has no sections of its own to write in
  if (owner := _find_bot_owner(record.author_email, settings)) is None:
    return HandoverKind.FOREIGN_BOT_BODY

  # guard: a revision that does not parse cannot be split into the bot's part and the rest
  try:
    before, after = _parser.parse(record.parent_text), _parser.parse(record.text)
  except ParseError:
    return HandoverKind.FOREIGN_BOT_BODY

  # the review's own keys and everything outside the owner's protected sections must be untouched
  is_same_keys = _collect_review_keys(before.meta) == _collect_review_keys(after.meta)
  is_same_body = (
      _operator_text.drop_owned_sections(before, owner = owner)
      == _operator_text.drop_owned_sections(after, owner = owner)
  )
  return None if is_same_keys and is_same_body else HandoverKind.FOREIGN_BOT_BODY


def _collect_review_keys(meta: dict[str, str]) -> dict[str, str]:
  """
  Return the review's own keys of a parsed frontmatter.

  Args:
    meta: Parsed frontmatter.

  Returns:
    The entries whose key carries the review prefix.
  """
  return { key: value for key, value in meta.items() if key.startswith(ReviewKey.PREFIX) }


def _read_history_reason(repo: Path, rel: str, settings: dict) -> HandoverKind | None:
  """
  Report which commit since the review's newest own commit counts as the operator's text.

  Bookkeeping commits that do not rename the document, and commits of another system identity that stayed inside
  what it owns, are passed over. A history git cannot read or follow is never taken for a silent operator.

  Args:
    repo: Repository root.
    rel: The document's current path relative to `repo`.
    settings: Settings-shaped dict with the `experts`, `routines` and `review` sections.

  Returns:
    `None` only when the history holds a commit of the review itself and every commit git lists in the document's
    history after the review's newest own commit was judged and passed over. A commit is passed over only when it
    does not rename the document and is either a bookkeeping commit or a commit of another system identity that
    stayed inside what it owns. Otherwise a reason: `HISTORY_UNREADABLE` when git cannot give some part of the
    document's history, when a commit that renames the document is met at or after the review's newest own commit,
    or when a listed commit was not judged; `OPERATOR_COMMIT` for a commit that is not a bookkeeping commit and sits
    under an address the system does not answer for, or when the history holds no review commit; the reason of
    another system identity when its commit is not a bookkeeping commit and went beyond what it owns. A reason may
    also be given where every commit is passable; `None` is never given where a listed commit was not passed over.
  """
  return _walk_history(repo, rel, settings, keeps_operator = False).reason


def _walk_history(repo: Path, rel: str, settings: dict, *, keeps_operator: bool) -> OperatorSpanRecord:
  """
  Walk the document's history back to the review's newest own commit.

  Args:
    repo: Repository root.
    rel: The document's current path relative to `repo`.
    settings: Settings-shaped dict with the `experts`, `routines` and `review` sections.
    keeps_operator: Whether an operator's commit is collected and passed, instead of ending the walk with
      `OPERATOR_COMMIT`.

  Returns:
    The span: the document at the review's newest own commit, the operator's commits collected, and the reason the
    span cannot be read, as `_read_history_reason` names it.
  """
  # guard: a history git cannot give is never a silent operator
  try:
    records = _doc_history.read_revisions(repo, rel)
  except RuntimeError:
    return OperatorSpanRecord(None, (), HandoverKind.HISTORY_UNREADABLE)

  # guard: renames git cannot list leave every commit of the window in doubt
  if (rename_shas := _read_rename_shas(repo, rel)) is None:
    return OperatorSpanRecord(None, (), HandoverKind.HISTORY_UNREADABLE)

  # newest first, every commit up to the review's newest own commit is the window
  bot_emails = _coordinator_dispatch.collect_bot_emails(settings)
  boundary_emails = _coordinator_dispatch.collect_boundary_emails(settings)
  judged: set[str] = set()
  operator: list[_doc_history.RevisionRecord] = []
  for record in records:
    # a rename in the review's newest own commit or after it is a history not read as plain changes, whoever made it
    if record.sha in rename_shas:
      return OperatorSpanRecord(None, (), HandoverKind.HISTORY_UNREADABLE)

    # the review's newest own commit closes the window: everything older the review has already answered
    # the walk is ordered by date and never lists a merge commit, so the span is listed again by ancestry: a
    # commit of it the walk did not judge, a merge or a commit on a side line, is a change nobody judged, and a
    # span git cannot list is no better
    if _coordinator_dispatch.is_bot_email(record.author_email, boundary_emails):
      span_shas = _read_span_shas(repo, record.sha, rel)
      if span_shas is None or not span_shas <= judged:
        return OperatorSpanRecord(None, (), HandoverKind.HISTORY_UNREADABLE)
      return OperatorSpanRecord(record.text, tuple(reversed(operator)), None)

    # every commit that gets past this point without a reason has been judged and passed over
    judged.add(record.sha)

    # guard: a bookkeeping commit is nobody's text
    if _doc_history.is_watch_skip(record):
      continue

    # a commit under any address the system does not answer for is the operator's, whatever it changed
    if not _coordinator_dispatch.is_bot_email(record.author_email, bot_emails):
      if not keeps_operator:
        return OperatorSpanRecord(None, (), HandoverKind.OPERATOR_COMMIT)
      operator.append(record)
      continue

    # another system identity is passed over only inside what it owns
    if (reason := _read_bot_commit_reason(record, settings)) is not None:
      return OperatorSpanRecord(None, (), reason)

  # the window reached the document's first commit: the review never answered this text
  return OperatorSpanRecord(None, (), HandoverKind.OPERATOR_COMMIT)


def read_operator_span(repo: Path, doc: Path, settings: dict) -> OperatorSpanRecord:
  """
  Read what the operator committed since the review's last own commit, and the document as the review left it.

  Writes nothing. A document whose span cannot be told apart is answered with a reason, never as a span.

  Guarantees:
    - Writes nothing, neither to the document nor to the repository.
    - The span carries `reason` `None` only when the document is committed and unchanged in the working tree and
      every commit after the review's newest own commit was judged.

  Args:
    repo: Repository root.
    doc: The review document, inside `repo`.
    settings: Settings-shaped dict with the `experts`, `routines` and `review` sections.

  Returns:
    The span with `reason` `None` when the document is committed and unchanged in the working tree and every commit
    after the review's newest own commit was judged: bookkeeping commits and commits of another system identity
    that stayed inside what it owns are passed over, the operator's commits are collected oldest first. Otherwise
    a span with the reason and no text.
  """

  # Contract:
  # This function writes nothing: it never changes the document, the working tree or the repository history.
  # The returned span carries a `reason` of `None` only when the document is committed, clean in the working tree,
  # and every commit after the review's newest own commit was judged. In every other case the span carries a reason
  # and no text.

  # guard: a document outside the repository has no history in it
  try:
    rel = str(doc.resolve().relative_to(repo.resolve()))
  except (OSError, ValueError):
    return OperatorSpanRecord(None, (), HandoverKind.HISTORY_UNREADABLE)

  # guard: an edit nobody committed cannot be judged
  if (reason := _read_worktree_reason(repo, rel)) is not None:
    return OperatorSpanRecord(None, (), reason)
  return _walk_history(repo, rel, settings, keeps_operator = True)


def read_operator_window(repo: Path, doc: Path, settings: dict) -> HandoverKind | None:
  """
  Report whether the operator entered text of their own since the review's last own commit.

  Answers without a model and without writing anything. A case that cannot be told apart, or any read failure, is
  answered with a reason, never as "the operator entered nothing".

  Guarantees:
    - The answer is `None` only when the document is committed and unchanged in the working tree, git gave every part
      of the document's status and history that was asked of it, the history holds a commit of the review itself, and
      every commit git lists in the document's history after the review's newest own commit was judged and passed
      over. A commit is passed over only when it does not rename the document and is either a bookkeeping commit (one
      carrying `Lazy-Watch: skip`), whatever else it holds and whoever made it, or a commit of another system
      identity that stayed inside what it owns: nothing changed but frontmatter keys outside the review's own keys
      and sections its own owner protects. A commit that cannot be judged and passed over yields a `HandoverKind`
      reason and never `None`; so does a dirty or untracked document, any part of the status or history that git
      cannot give, a history with no review commit, and a document outside the repository. The promise runs one way:
      a reason may also be given where nothing of the operator's is in the document; `None` is never given where a
      listed commit was not passed over.

  Notes:
    - Reads the document's working-tree status and commit history through git; nothing in the repository changes.

  Args:
    repo: Repository root.
    doc: The review document, inside `repo`; a document outside it has no history to read.
    settings: Settings-shaped dict with the `experts`, `routines` and `review` sections, as
      `review_coordinator_dispatch.load_settings` returns them.

  Returns:
    `None` when the operator entered nothing; otherwise the `HandoverKind` member naming why the document is left to
    the coordinator.
  """

  # Contract:
  # The answer is `None` only when the document is committed and unchanged in the working tree, git gave every part
  # of the document's status and history that was asked of it, the history holds a commit of the review itself, and
  # EVERY commit git lists in the document's history after the review's newest own commit was judged and passed over.
  # A commit is passed over only when it does not rename the document and is either a bookkeeping commit (one
  # carrying `Lazy-Watch: skip`), whatever else it holds and whoever made it, or a commit of another system identity
  # that stayed inside what it owns: nothing changed but frontmatter keys outside the review's own keys and sections
  # its own owner protects.
  # A commit that cannot be judged and passed over yields a `HandoverKind` reason and NEVER `None`; so does a dirty
  # or untracked document, any part of the status or history that git cannot give, a history with no review commit,
  # and a document outside the repository.
  # The promise runs one way: a reason may also be given where nothing of the operator's is in the document; `None`
  # is never given where a listed commit was not passed over.
  # The mechanical continuation of the review loop runs only on `None`, so a false `None` would let code overwrite
  # the operator's turn.

  # Domain(review.operator-text):
  # # The operator's window since the review's last answer
  # A mechanical continuation of the review loop, where the review makes its next move by itself after an expert's
  # job finishes without waking the coordinator, is allowed only when the operator entered no text of their own
  # since the review last answered the document.
  # Only what the operator wrote after the review's newest own change counts. Text the review has already answered
  # never stops the mechanical path. How the review was entered decides where the window starts. An entry through
  # submit is made by the review bot itself, so it is the review's own change and a review answer: a draft the
  # operator handed over before it lies outside the window. An entry through start is made by the operator under
  # their own identity, so it is an operator change like any other and not a review answer: the window holds it
  # until the review makes a change of its own, and the first round stays with the coordinator, woken when the
  # first writer finishes.
  # Inside the window, the following count as the operator's text:
  # - any change of the document not yet committed, because nobody can tell whose edit it carries;
  # - any change made under an address the system does not answer for, whatever it touched: body, frontmatter or a
  #   single tick;
  # - a change by another part of the system, such as a curator or a repainter, that reaches outside what that part
  #   owns. It is passed over only when it touched nothing but frontmatter keys outside the review's own keys and
  #   sections protected under its own owner name, since nobody can tell whether the operator dictated a body edit
  #   through a tool that commits under a bot;
  # - a change by a system address that nobody can attribute to a single owner;
  # - a change the history cannot read as one change: a merge, a missing revision, a history that cannot be read
  #   at all, or a rename of the document made in the review's newest own change or in any change after it, whoever
  #   made the rename. A rename older than the review's newest own change is not a reason by itself;
  # - a document the review never answered.
  # A bookkeeping change explicitly marked as such is passed over whoever made it.
  # Any doubt is resolved as "the operator's text is present", and the coordinator is woken as before. The rule
  # accepts what it cannot tell apart: an operator who commits under a bot's address reads as the system.

  # guard: a document outside the repository has no history in it
  try:
    rel = str(doc.resolve().relative_to(repo.resolve()))
  except (OSError, ValueError):
    return HandoverKind.HISTORY_UNREADABLE

  # the working tree first, then the commits since the review's last answer
  return _read_worktree_reason(repo, rel) or _read_history_reason(repo, rel, settings)


# ----------------------------------------------------------------------------------------
class CaseMatchRecord(NamedTuple):
  """
  The answer of the case match for one document's finished jobs.

  Names either the continuation the postman may make itself or the reason the turn belongs to the coordinator.

  Attributes:
    case: The continuation the postman may make itself, or `None` when the turn is the coordinator's.
    reason: Why the turn is the coordinator's, or `None` when a case matched.
  """

  case: ContinuationKind | None
  reason: HandoverKind | None


# ----------------------------------------------------------------------------------------
class _MoveRefusedError(Exception):
  """
  A mechanical move that stopped after the landing for a known reason.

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


# ----------------------------------------------------------------------------------------
class _Subject:
  """
  Commit subjects of the postman's own commits.

  Attributes:
    NEXT_MAIN: A main writer landed and the next one was dispatched.
    LAST_MAIN: The last main writer landed and the operator has the turn.
    SHORTEN: A main writer landed a file above its size limit and has the turn again.
    AUTORUN_APPROVE: The last main writer landed under autorun and the validators were dispatched.
    AUTORUN_CAP: The last main writer landed under autorun at the cycle cap.
    CLEAN_FINALIZE: The validators finished clean and the document goes to finalize.
    CLEAN_STOP: The validators finished clean and autorun stops.
    HANDOVER: A landing committed for the coordinator to decide the turn.
  """

  # A main writer landed and the next one was dispatched.
  NEXT_MAIN = "review: {expert} landed, round {round}, {next} dispatched"
  # The last main writer landed and the operator has the turn.
  LAST_MAIN = "review: {expert} landed, round {round}, awaiting operator"
  # A main writer landed a file above its size limit and has the turn again.
  SHORTEN = "review: {expert} landed, back to shorten {files}"
  # The last main writer landed under autorun and the validators were dispatched.
  AUTORUN_APPROVE = "review: {expert} landed, autorun approve {cycle}/{cap}, validators dispatched"
  # The last main writer landed under autorun at the cycle cap.
  AUTORUN_CAP = "review: {expert} landed, autorun stopped at cap"
  # The validators finished clean and the document goes to finalize.
  CLEAN_FINALIZE = "review: validators clean, finalize"
  # The validators finished clean and autorun stops.
  CLEAN_STOP = "review: validators clean, autorun stopped"
  # A landing committed for the coordinator to decide the turn.
  HANDOVER = "review: {expert} landed, coordinator decides the turn"


# ----------------------------------------------------------------------------------------
class Wire:
  """
  Field names of the records this module reads and writes.

  Attributes:
    PATH: Which way a finished job went.
    MECHANICAL: The `PATH` value of a move the postman made itself.
    MODEL: The `PATH` value of a turn left to the coordinator.
    CASE: The continuation made.
    HANDED_OVER: Whether the coordinator was queued with the landing already made.
    UNFINISHED: Whether the working tree was left as it is, with nothing committed and nobody queued.
    SHA: The commit of a move the postman made itself.
    TS: The time of a journal line.
    DOC: The document of a journal line, relative to the repository.
    DISPATCHED: The writers the postman queued before it handed the turn over.
    COLLECTED: The number of jobs a landing landed.
    LANDED: The attachments a landing put beside the document.
    FAILED: The jobs a landing retired without applying their result.
    UNCONSUMED: The jobs whose results a landing could not take back out.
    STALE: The mark of a retired job the operator overtook.
    STALE_PARTS: The summary's files the operator changed after the writer was asked.
    ACTION: The verdict field of a coordinator dispatch.
    ACTION_DISPATCHED: The `ACTION` value of a queued coordinator job.
    COMMITTED: Whether a wake commit was made.
    PARSE_FAILED: Whether the document's structure could not be read.
    FRONTMATTER: The review keys of a document report.
    UNKNOWN_KEYS: The review-prefixed keys outside the closed schema.
    TICKED_OPTIONS: The ticked options of answered questions.
    MULTI_TICKED: The questions ticked more than once.
    BOTH_TICKED: The decision candidates ticked both ways.
    BANNER: The banner block of a document report.
    GESTURES: The gesture boxes of the banner.
    SEND_BACK: The send-back items of a document report.
    TICKED: Whether a box is ticked.
  """

  # Which way a finished job went.
  PATH = "path"
  # The `PATH` value of a move the postman made itself.
  MECHANICAL = "mechanical"
  # The `PATH` value of a turn left to the coordinator.
  MODEL = "model"
  # The continuation made.
  CASE = "case"
  # Whether the coordinator was queued with the landing already made.
  HANDED_OVER = "handed_over"
  # Whether the working tree was left as it is, with nothing committed and nobody queued.
  UNFINISHED = "unfinished"
  # The commit of a move the postman made itself.
  SHA = "sha"
  # The time of a journal line.
  TS = "ts"
  # The document of a journal line, relative to the repository.
  DOC = "doc"
  # The writers the postman queued before it handed the turn over.
  DISPATCHED = "dispatched"
  # The number of jobs a landing landed.
  COLLECTED = "collected"
  # The attachments a landing put beside the document.
  LANDED = "landed"
  # The jobs a landing retired without applying their result.
  FAILED = "failed"
  # The jobs whose results a landing could not take back out.
  UNCONSUMED = "unconsumed"
  # The mark of a retired job the operator overtook.
  STALE = "stale"
  # The summary's files the operator changed after the writer was asked.
  STALE_PARTS = "stale_parts"
  # The verdict field of a coordinator dispatch.
  ACTION = "action"
  # The `ACTION` value of a queued coordinator job.
  ACTION_DISPATCHED = "dispatched"
  # Whether a wake commit was made.
  COMMITTED = "committed"
  # Whether the document's structure could not be read.
  PARSE_FAILED = "parse_failed"
  # The review keys of a document report.
  FRONTMATTER = "frontmatter"
  # The review-prefixed keys outside the closed schema.
  UNKNOWN_KEYS = "unknown_review_keys"
  # The ticked options of answered questions.
  TICKED_OPTIONS = "ticked_question_options"
  # The questions ticked more than once.
  MULTI_TICKED = "multi_ticked_questions"
  # The decision candidates ticked both ways.
  BOTH_TICKED = "both_ticked_candidates"
  # The banner block of a document report.
  BANNER = "banner"
  # The gesture boxes of the banner.
  GESTURES = "gestures"
  # The send-back items of a document report.
  SEND_BACK = "send_back_items"
  # Whether a box is ticked.
  TICKED = "ticked"


# A question or a decision candidate the operator has yet to answer, at the head of a quoted callout.
_QUESTION_RE = re.compile(r"^>\s*\[!(?:question|decision-candidate)\]", re.MULTILINE)


# The encoding of every text file this module reads and writes.
_ENCODING = "utf-8"

# The file mode that adds to the end of the journal.
_APPEND_MODE = "a"

# The folder of a job bundle that holds what the expert produced.
_RESULT_DIR = "result"

# The report's entries that hold the operator's answer to a question or a decision candidate.
_ANSWERS = ( Wire.TICKED_OPTIONS, Wire.MULTI_TICKED, Wire.BOTH_TICKED )

# The separator between the document and the section in a validation job's dedup key.
_SECTION_SEP = "#"

# The separator between the ids of a coordinator wake's dedup hint.
_HINT_SEP = "+"

# The quote characters a frontmatter string value may be wrapped in.
_QUOTES = "\"'"

# The literal a boolean frontmatter key reads when it is set.
_TRUE = "true"

# The continuations a main writer's finished job leads to.
_MAIN_CASES = frozenset({
    ContinuationKind.NEXT_MAIN, ContinuationKind.LAST_MAIN, ContinuationKind.AUTORUN_APPROVE,
})


def _job_ref(jdir: Path) -> str:
  """
  Name a job by its expert and its id.

  Args:
    jdir: The job-bundle directory.

  Returns:
    The job's name as `<expert>/<job id>`.
  """
  # two experts may carry a job of the same id, so a job is named by its expert and its id together
  return f"{jdir.parent.name}/{jdir.name}"


def _read_json(path: Path) -> dict | None:
  """
  Read a JSON object from a file of a job bundle.

  Args:
    path: The file to read.

  Returns:
    The object, or `None` when the file cannot be read or holds no JSON object.
  """
  # a file that cannot be read, is no text or is no JSON gives nothing to judge the job by
  try:
    data = json.loads(path.read_text(encoding = _ENCODING))
  except (OSError, ValueError):
    return None
  return data if isinstance(data, dict) else None


def _read_json_strict(path: Path) -> dict | None:
  """
  Read a JSON object from a file of a job bundle, telling a file that cannot be read now from one that never will.

  Args:
    path: The file to read.

  Returns:
    The object, or `None` when the file is absent, is not text or holds no JSON object.

  Raises:
    OSError: When the file exists but cannot be read right now.
  """
  # guard: a bundle without the file has nothing to read
  if not path.is_file():
    return None

  # bytes that are no text, or text that is no JSON, will read the same way on every later look
  try:
    data = json.loads(path.read_text(encoding = _ENCODING))
  except ValueError:
    return None
  return data if isinstance(data, dict) else None


def read_text_key(frontmatter: dict, key: str) -> str | None:
  """
  Read a string key of a document report's frontmatter.

  Args:
    frontmatter: The review keys of the document report.
    key: The key to read.

  Returns:
    The value without surrounding quotes, or `None` when the key is absent or blank.
  """
  # a quoted and a bare spelling of one value read the same
  return str(frontmatter.get(key) or "").strip().strip(_QUOTES) or None


def read_count_key(frontmatter: dict, key: str) -> int | None:
  """
  Read a counter key of a document report's frontmatter.

  Args:
    frontmatter: The review keys of the document report.
    key: The key to read.

  Returns:
    The count, `0` when the key is absent, or `None` when the value is no non-negative integer.
  """
  value = frontmatter.get(key, 0)

  # guard: a flag or a text in a counter's place is a value nothing can be counted from
  if isinstance(value, bool) or not isinstance(value, int) or value < 0:
    return None
  return value


def read_chain(class_cfg: dict, frontmatter: dict) -> list[str]:
  """
  List the main writers of a document in the order they take their turns.

  Args:
    class_cfg: The review class entry.
    frontmatter: The review keys of the document report.

  Returns:
    The single writer the document names for itself, else the main writers of the class.
  """
  # a writer the document names for itself replaces the main list of the class entirely
  if (override := read_text_key(frontmatter, ReviewKey.EXPERT)) is not None:
    return [ override ]
  entries = (class_cfg.get(JobKey.EXPERTS) or {}).get(Phase.MAIN) or []
  return [ str(entry[JobKey.NAME]) for entry in entries if isinstance(entry, dict) and entry.get(JobKey.NAME) ]


def read_section_writers(class_cfg: dict, bucket: str) -> dict[str, str]:
  """
  List the section writers a class declares in one bucket.

  Args:
    class_cfg: The review class entry.
    bucket: The bucket to read.

  Returns:
    The writer's name per section id.
  """
  # entries of any other shape than a named writer are left out
  entries = (class_cfg.get(JobKey.EXPERTS) or {}).get(bucket) or {}
  return {
      section_id: str(entry[JobKey.NAME]) for section_id, entry in entries.items()
      if isinstance(entry, dict) and entry.get(JobKey.NAME)
  }


def _has_standing_question(text: str) -> bool:
  """
  Report whether a text holds a question or a decision candidate outside code fences.

  Args:
    text: A document body or a result file's text.

  Returns:
    `True` when such a callout stands in the text.
  """
  # fenced text is an example, never a live callout
  return _QUESTION_RE.search(_parser.strip_code_fences(text)) is not None


def read_removals(response: Mapping) -> tuple[str, ...] | None:
  """
  Read what a writer says its edit turned down or took out.

  Guarantees:
    - `None` means the writer did not say; an empty tuple means it removed nothing.

  Args:
    response: The writer's response.

  Returns:
    The texts, none when the writer removed nothing; `None` when the writer did not say, or said it in a shape that
    is not a list of one-line texts.
  """

  # Contract:
  # `None` means the writer did not say what its edit removed; an empty tuple means it removed nothing. The two are
  # NEVER interchangeable.

  # the writer's own statement of what its edit removed
  removed = response.get(JobKey.HISTORY_REMOVED)

  # guard: an answer that is missing or misshapen leaves the question open
  if not isinstance(removed, list) or any(
      not isinstance(text, str) or len(text.strip().splitlines()) != 1 for text in removed):
    return None
  return tuple(removed)


def _read_part_reason(repo: Path, doc: Path, settings: dict) -> HandoverKind | None:
  """
  Report which operator action standing in a part of the document stops a mechanical continuation.

  Args:
    repo: Repository root.
    doc: The review document.
    settings: Settings-shaped dict with the `experts`, `routines` and `review` sections.

  Returns:
    The reason of the first action found, or `None` when no part holds one.

  Raises:
    GitOpsError: When the history of the parts cannot be read.
    OSError: When a part cannot be read, or git cannot be launched.
  """
  reports = []
  for part in _parts.list_parts(doc):
    text = _atomic_io.to_lf(_atomic_io.read_text(part))[0]
    reports.append(( text, _note_ops.build_report(text) ))

  # guard: a document without parts, whose history need not be read again
  if not reports:
    return None
  if any(_note_ops.has_open_command(text) for text, _report in reports):
    return HandoverKind.OPEN_COMMAND
  if any(report[key] for _text, report in reports for key in _ANSWERS):
    return HandoverKind.TICKED_ANSWER
  return HandoverKind.PART_EDIT if _coordinator_dispatch.list_operator_parts(repo, doc, settings) else None


def _read_part_bodies(doc: Path) -> list[str]:
  """
  Read the text of every part of the document.

  Args:
    doc: The review document.

  Returns:
    Each part's body with LF line endings; empty for a document without parts.

  Raises:
    OSError: When a part cannot be read.
  """
  return [ _fm.parse(_atomic_io.to_lf(_atomic_io.read_text(part))[0])[1] for part in _parts.list_parts(doc) ]


def _read_gesture_reason(report: dict, text: str) -> HandoverKind | None:
  """
  Report which operator gesture standing in the document stops a mechanical continuation.

  Args:
    report: The document report.
    text: Full document text with LF line endings.

  Returns:
    The reason of the first gesture found, or `None` when the document carries none.
  """
  # each gesture the operator can leave in the document, paired with the reason it gives
  checks = (
      ( bool(report[Wire.UNKNOWN_KEYS]), HandoverKind.UNKNOWN_KEYS ),
      ( _note_ops.has_open_command(text), HandoverKind.OPEN_COMMAND ),
      ( any(report[key] for key in _ANSWERS), HandoverKind.TICKED_ANSWER ),
      ( any(gesture[Wire.TICKED] for gesture in report[Wire.BANNER][Wire.GESTURES]),
        HandoverKind.BANNER_GESTURE ),
      ( any(item[Wire.TICKED] for item in report[Wire.SEND_BACK]), HandoverKind.SEND_BACK ),
  )
  return next(( reason for is_found, reason in checks if is_found ), None)


def _read_result_texts(jdir: Path) -> list[str] | None:
  """
  Read every result file of a job bundle.

  Args:
    jdir: The job-bundle directory.

  Returns:
    The text of each file directly under the bundle's result folder, an empty list when the folder is absent, or
    `None` when a file cannot be read as text.
  """
  folder = jdir / _RESULT_DIR

  # guard: a job that produced nothing has no result folder
  if not folder.is_dir():
    return []

  # a result that cannot be read as text gives nothing to judge the job by
  try:
    return [ entry.read_text(encoding = _ENCODING) for entry in sorted(folder.iterdir()) if entry.is_file() ]
  except (OSError, ValueError):
    return None


def _match_main(frontmatter: dict, text: str, class_cfg: dict, job_dirs: Sequence[Path]) -> CaseMatchRecord:
  """
  Match a main writer's finished job against the main-round continuations.

  Args:
    frontmatter: The review keys of the document report.
    text: Full document text with LF line endings.
    class_cfg: The review class entry.
    job_dirs: The finished job bundles of the document.

  Returns:
    The continuation that fits, or the reason none does.
  """
  # guard: a main round hands over one writer's job at a time
  if len(job_dirs) != 1:
    return CaseMatchRecord(None, HandoverKind.JOB_SHAPE)
  jdir = job_dirs[0]
  request, response = _read_json(jdir / JobFile.REQUEST), _read_json(jdir / JobFile.RESPONSE)
  results = _read_result_texts(jdir)

  # guard: a job that cannot be read, or is no main writer's, is not the job of a main round
  if request is None or response is None or results is None or request.get(JobKey.MODE) != Phase.MAIN:
    return CaseMatchRecord(None, HandoverKind.JOB_SHAPE)
  chain = read_chain(class_cfg, frontmatter)
  outcome = response.get(JobKey.OUTCOME)

  # guard: a writer outside the chain, or an outcome that lands nothing, has no place in the round
  if jdir.parent.name not in chain or outcome not in ( Outcome.EDITED, Outcome.EMPTY ):
    return CaseMatchRecord(None, HandoverKind.JOB_SHAPE)
  entry = response.get(JobKey.HISTORY_ENTRY)

  # guard: an edit's history line is taken verbatim, so it has to be one non-empty line
  if outcome == Outcome.EDITED and (not isinstance(entry, str) or not entry.strip() or len(entry.splitlines()) != 1):
    return CaseMatchRecord(None, HandoverKind.HISTORY_ENTRY_SHAPE)

  # guard: what an edit removed is kept after the approval, so an edit that does not say it goes to the coordinator
  if outcome == Outcome.EDITED and read_removals(response) is None:
    return CaseMatchRecord(None, HandoverKind.REMOVALS_UNDECLARED)
  done = _note_ops.parse_main_done(read_text_key(frontmatter, ReviewKey.MAIN_DONE))
  flat = _parser.flatten_expert_name(jdir.parent.name)

  # guard: a writer already counted in the round is no turn the chain expects
  if flat in done:
    return CaseMatchRecord(None, HandoverKind.NO_CASE)

  # the round's state after this landing decides the move
  is_pending = any(_parser.flatten_expert_name(name) not in ( *done, flat ) for name in chain)
  autorun = read_text_key(frontmatter, ReviewKey.AUTORUN)
  case: ContinuationKind | None = None
  if is_pending and autorun in ( None, AutorunState.RUNNING ):
    case = ContinuationKind.NEXT_MAIN
  elif not is_pending and autorun == AutorunState.RUNNING:
    case = ContinuationKind.AUTORUN_APPROVE
  elif not is_pending and autorun in ( None, AutorunState.CLEAN, AutorunState.CAP, AutorunState.QUESTION ):
    case = ContinuationKind.LAST_MAIN

  # guard: a state no continuation is written for is the coordinator's
  if case is None:
    return CaseMatchRecord(None, HandoverKind.NO_CASE)

  # guard: a running autorun stops on any question the operator has yet to answer
  if autorun == AutorunState.RUNNING and any(_has_standing_question(piece) for piece in ( text, *results )):
    return CaseMatchRecord(None, HandoverKind.QUESTION_AFTER_LANDING)
  return CaseMatchRecord(case, None)


def _is_barrier_closed(repo: Path, doc: Path, section_ids: Collection[str], job_dirs: Sequence[Path]) -> bool:
  """
  Report whether every validation section of a document has spoken and none is still owed.

  Args:
    repo: Repository root.
    doc: The review document.
    section_ids: The validation sections of the document's class.
    job_dirs: The finished job bundles of this sweep.

  Returns:
    `True` only when each section has at least one job and every job of every section is either one of
    `job_dirs` or consumed.
  """
  current = { jdir.resolve() for jdir in job_dirs }
  newest: dict[str, tuple[int, bool]] = {}
  jobs_root = repo / JobFile.EXPERTS_DIR / JobFile.JOBS_DIR

  # Domain(review.jobs):
  # # When a validator barrier is closed
  # The barrier of a review is closed when every validation section the document's class declares has been answered
  # at least once, and every job ever asked of those sections is either among the finished work being taken in now or
  # was taken in earlier. A job that has not been taken in keeps the barrier open, whether it is waiting, running,
  # dead or cancelled, because its section may still speak. A section nobody ever answered keeps it open as well.
  # A validator whose newest job ended in error has not spoken, even though that job was taken in, so the barrier
  # stays open. An earlier answer for the same section does not stand in for it.
  # Jobs of other documents, and of sections the class does not declare, are not part of the barrier.

  # every bundle of the queue is looked at, whatever its state: a queued, dead or cancelled job never shows up
  # among the finished ones, and it is exactly the job the barrier still waits for
  try:
    bundles = [
        jdir for folder in sorted(jobs_root.iterdir()) if folder.is_dir() for jdir in sorted(folder.iterdir())
    ]
  except OSError:
    return False
  for jdir in bundles:
    # a request that cannot be read right now may be a job the barrier still waits for, so the doubt keeps the
    # barrier open; one that reads but is no request can never be tied to a document
    try:
      request = _read_json_strict(jdir / JobFile.REQUEST)
    except OSError:
      return False
    key = request.get(JobKey.DEDUP_TRACKER) if request is not None else None

    # a bundle without a section key belongs to no validation section
    if not isinstance(key, str) or _SECTION_SEP not in key:
      continue
    target, section_id = key.rsplit(_SECTION_SEP, 1)

    # a bundle of another document, or of a section the class does not declare, is not part of this barrier
    if section_id not in section_ids or Path(target).resolve() != doc.resolve():
      continue

    # guard: a job of the barrier that is neither landing now nor landed before leaves the barrier open
    if jdir.resolve() not in current and _collect_ops.read_job_status(jdir) != Outcome.CONSUMED:
      return False

    # a validator that ended in error said nothing about its section, though its job was taken in; the newest job
    # of a section says whether the section has spoken
    try:
      queued_at = (jdir / JobFile.REQUEST).stat().st_mtime_ns
    except OSError:
      return False
    response = _read_json(jdir / JobFile.RESPONSE)
    has_spoken = response is None or response.get(JobKey.OUTCOME) != Outcome.ERROR
    newest[section_id] = max(newest.get(section_id, ( queued_at, has_spoken )), ( queued_at, has_spoken ))
  return newest.keys() == set(section_ids) and all(has_spoken for _queued_at, has_spoken in newest.values())


def _match_barrier(
    repo: Path, doc: Path, frontmatter: dict, text: str, class_cfg: dict, job_dirs: Sequence[Path],
) -> CaseMatchRecord:
  """
  Match the validators' finished jobs against the barrier continuations.

  Args:
    repo: Repository root.
    doc: The review document.
    frontmatter: The review keys of the document report.
    text: Full document text with LF line endings.
    class_cfg: The review class entry.
    job_dirs: The finished job bundles of the document.

  Returns:
    The continuation that fits, or the reason none does.
  """
  validators = read_section_writers(class_cfg, Bucket.VALIDATION)
  landing: set[str] = set()
  is_clean = True
  for jdir in job_dirs:
    request, response = _read_json(jdir / JobFile.REQUEST), _read_json(jdir / JobFile.RESPONSE)
    results = _read_result_texts(jdir)

    # guard: a job that cannot be read is not a validator's finished job
    if request is None or response is None or results is None:
      return CaseMatchRecord(None, HandoverKind.JOB_SHAPE)
    section_id, outcome = request.get(JobKey.SECTION_ID), response.get(JobKey.OUTCOME)

    # guard: only the declared writer of a validation section, with an outcome that lands, belongs to the barrier
    if (
        request.get(JobKey.MODE) != Bucket.VALIDATION or validators.get(str(section_id)) != jdir.parent.name
        or outcome not in ( Outcome.EDITED, Outcome.EMPTY )
    ):
      return CaseMatchRecord(None, HandoverKind.JOB_SHAPE)

    # an edit replaces its section, while a job that changed nothing leaves the section as the document has it
    if outcome == Outcome.EDITED:
      landing.add(str(section_id))
    is_clean = is_clean and not any(piece.strip() for piece in results)

  # the sections this landing does not replace are read from the document as it stands
  part_bodies = _read_part_bodies(doc)
  standing = [
      concern for body in ( _fm.parse(text)[1], *part_bodies )
      for concern in _writer_dispatch.collect_concerns(class_cfg, body) if concern[JobKey.GROUP] not in landing
  ]

  # guard: any finding, landing now or standing already, is read by the coordinator
  if not is_clean or standing:
    return CaseMatchRecord(None, HandoverKind.VALIDATOR_CONCERNS)

  # guard: a validator still owed keeps the barrier open
  if not _is_barrier_closed(repo, doc, validators.keys(), job_dirs):
    return CaseMatchRecord(None, HandoverKind.BARRIER_OPEN)

  # guard: a class with terminal writers, and a document the operator still owes an answer, stay with the
  # coordinator
  if read_section_writers(class_cfg, Bucket.TERMINAL) or any(
      _has_standing_question(piece) for piece in ( text, *part_bodies )):
    return CaseMatchRecord(None, HandoverKind.NO_CASE)
  autorun = read_text_key(frontmatter, ReviewKey.AUTORUN)
  cycles = read_count_key(frontmatter, ReviewKey.AUTORUN_CYCLES)

  # guard: an autorun counter nothing can be counted from is a state no continuation is written for
  if cycles is None:
    return CaseMatchRecord(None, HandoverKind.NO_CASE)

  # a clean barrier closes the review, unless an autorun that already approved by itself has to stop first
  if autorun == AutorunState.QUESTION or (autorun == AutorunState.RUNNING and cycles >= 1):
    return CaseMatchRecord(ContinuationKind.CLEAN_STOP, None)

  # guard: an autorun that already stopped for another reason is the coordinator's
  if autorun is not None and autorun != AutorunState.RUNNING:
    return CaseMatchRecord(None, HandoverKind.NO_CASE)

  # guard: an old journal is sorted by somebody who reads it
  if _journal.find_all_unsorted(text):
    return CaseMatchRecord(None, HandoverKind.JOURNAL_UNSORTED)

  # guard: the closing writes no log line, so it closes only a document whose review log already holds one
  if not _journal.has_log_line(text):
    return CaseMatchRecord(None, HandoverKind.HISTORY_EMPTY)
  return CaseMatchRecord(ContinuationKind.CLEAN_FINALIZE, None)


def match_case(repo: Path, doc: Path, job_dirs: Sequence[Path], settings: dict) -> CaseMatchRecord:
  """
  Decide whether the next move after a document's finished jobs can be made without the coordinator.

  Judges from the document and its parts, its review class and the review state kept on the document, and reads the
  operator's window through `read_operator_window`. A document or a state it cannot judge is answered with a reason.

  Guarantees:
    - Exactly one of `case` and `reason` of the answer is set.
    - Writes nothing: neither the document nor the repository changes.
    - A `case` is answered only when `read_operator_window` answered `None` and no operator gesture stands in the
      document; otherwise the answer carries a `reason`.

  Args:
    repo: Repository root.
    doc: The review document.
    job_dirs: The finished, unconsumed job bundles of the document.
    settings: Settings-shaped dict with the `experts`, `routines` and `review` sections.

  Returns:
    The continuation to make, or the reason the turn is the coordinator's.

  Raises:
    GitOpsError: When the history of the document's parts cannot be read.
    OSError: When a part cannot be read, or git cannot be launched.
  """

  # Contract:
  # Exactly one of `case` and `reason` of the answer is set.

  # Contract:
  # The call writes nothing: neither the document nor the repository changes.

  # Contract:
  # A `case` is answered only when `read_operator_window` answered `None` and no operator gesture stands in the
  # document; otherwise the answer carries a `reason`.

  # Domain(review.lifecycle):
  # # Which moves of the review loop need no coordinator
  # A move of the review loop is made without the coordinator only when it follows from the configuration of the
  # document's class and from the state the review keeps on the document, without reading what the document says.
  # It is made only when the operator entered nothing of their own since the review's last answer and left no gesture
  # in the document: an open command, a ticked answer, a ticked banner box or a ticked send-back item. Any doubt
  # leaves the move to the coordinator. A report class, a document outside the review loop, a class without
  # validators and a review told to skip validation never take such a move.
  # In the main round, one finished writer of the chain is counted. While a writer of the chain is still missing, the
  # next writer takes the turn, unless an autorun has already stopped. Once all writers were heard, the turn passes
  # to the operator, or, under a running autorun, the document is approved automatically. Under a running autorun,
  # any unanswered question or decision candidate leaves the move to the coordinator.
  # At the validator barrier, the review is closed when every validator section has spoken, none left a finding, no
  # validator is still owed, the class has no terminal writers and the operator owes no answer. It is closed only
  # when the review log already holds a line, since the closing writes none. An autorun that already approved by
  # itself, or stopped on a question, is stopped by the clean barrier for the operator instead of closing the review.
  # An autorun that stopped for any other reason leaves the move to the coordinator.

  # guard: a document that cannot be read as a review document is not judged any further
  try:
    text = _atomic_io.to_lf(_atomic_io.read_text(doc))[0]
    report = _note_ops.build_report(text, _job_markers.read_checked(repo, doc), report = False)
  except (OSError, ValueError, ParseError):
    return CaseMatchRecord(None, HandoverKind.PARSE_FAILED)

  # guard: a document whose structure does not read gives nothing to decide from
  if report[Wire.PARSE_FAILED]:
    return CaseMatchRecord(None, HandoverKind.PARSE_FAILED)
  frontmatter = report[Wire.FRONTMATTER]

  # guard: a document outside the review loop takes no move
  if frontmatter.get(ReviewKey.ACTIVE) is not True:
    return CaseMatchRecord(None, HandoverKind.NOT_ACTIVE)
  settings_root = _core_settings.query_settings_root_for(doc)
  class_cfg = _doc_class.class_for_file(settings, settings_root, doc)

  # guard: without a class there is no chain to continue
  if class_cfg is None:
    return CaseMatchRecord(None, HandoverKind.NO_CLASS)

  # guard: a report's verdict and decisions are read from its text
  if class_cfg.get(JobKey.REPORT) is True:
    return CaseMatchRecord(None, HandoverKind.REPORT_CLASS)

  # guard: a gesture of the operator standing in the document is the coordinator's to read
  if (reason := _read_gesture_reason(report, text)) is not None:
    return CaseMatchRecord(None, reason)

  # guard: what the operator left in a part of the document is the coordinator's to read too
  if (reason := _read_part_reason(repo, doc, settings)) is not None:
    return CaseMatchRecord(None, reason)

  # guard: text the operator entered since the review's last answer is the coordinator's to read
  if (reason := read_operator_window(repo, doc, settings)) is not None:
    return CaseMatchRecord(None, reason)


  # guard: a class without validators, and a review told to skip them, have no barrier a move could lead to
  if not read_section_writers(class_cfg, Bucket.VALIDATION) or frontmatter.get(ReviewKey.SKIP_VALIDATION) is True:
    return CaseMatchRecord(None, HandoverKind.NO_CASE)
  phase = read_text_key(frontmatter, ReviewKey.PHASE)
  is_approved = frontmatter.get(ReviewKey.APPROVED) is True

  # the phase names the round the finished jobs belong to
  if phase == Phase.MAIN and not is_approved:
    # a question in a part is a question in the document
    return _match_main(frontmatter, "\n".join(( text, *_read_part_bodies(doc) )), class_cfg, job_dirs)
  if phase == Bucket.VALIDATORS and is_approved:
    return _match_barrier(repo, doc, frontmatter, text, class_cfg, job_dirs)
  return CaseMatchRecord(None, HandoverKind.NO_CASE)


# ----------------------------------------------------------------------------------------
class _Turn:
  """
  One document's turn after its finished jobs: the landing, the mechanical move and the handover.

  Lands the finished jobs of one document, makes the move matched for them and, when anything after the landing
  goes wrong, commits the landing and wakes the coordinator with it. One instance serves one turn.

  Notes:
    - Consumes the jobs, rewrites and commits the document, and queues expert jobs.
  """

  def __init__(self, repo: Path, doc: Path, job_dirs: Sequence[Path], settings: dict) -> None:
    """
    Bind the turn to its document and finished jobs.

    Args:
      repo: Repository root.
      doc: The review document.
      job_dirs: The finished job bundles of the document.
      settings: Settings-shaped dict with the `experts`, `routines` and `review` sections.
    """
    self._repo = repo
    self._doc = doc
    self._job_dirs = list(job_dirs)

    # the class is read once, from the same settings the case was matched against
    settings_root = _core_settings.query_settings_root_for(doc)
    self._class_cfg: dict = _doc_class.class_for_file(settings, settings_root, doc) or {}

    # what the landing reported, and the document text every later failure goes back to
    self._summary: dict = {}
    self._kept_text: str | None = None

    # why the landing was not the one matched, whether the move reached its commit, whether the finalize still
    # follows that commit, and whether the handover ran to its end
    self._landing_reason: HandoverKind | None = None
    self._is_move_committing = False
    self._is_closing = False
    self._is_handed_over = False

    # the writers this turn queued, as `<expert>/<job id>`
    self._dispatched: list[str] = []

  def run_main(self, case: ContinuationKind) -> dict:
    """
    Land a main writer's job and make the main-round move.

    Args:
      case: The matched continuation.

    Returns:
      The result record of the move made, or of the handover when the move was not made.

    Raises:
      JobConsumeError: When a consume was refused outside a landing, so nothing is reported as landed.
      WorkerTerminated: When the runtime asked the worker to stop.
    """
    # what the writer answered is read before the landing consumes the job
    response = _read_json(self._job_dirs[0] / JobFile.RESPONSE) or {}
    entry = response.get(JobKey.HISTORY_ENTRY) if response.get(JobKey.OUTCOME) == Outcome.EDITED else None
    removed = ( read_removals(response) or () ) if entry else ()
    return self._run(lambda: self._move_main(case, str(entry) if entry else None, removed))

  def run_barrier(self, case: ContinuationKind) -> dict:
    """
    Land the validators' jobs and make the barrier move.

    Args:
      case: The matched continuation.

    Returns:
      The result record of the move made, or of the handover when the move was not made.

    Raises:
      JobConsumeError: When a consume was refused outside a landing, so nothing is reported as landed.
      WorkerTerminated: When the runtime asked the worker to stop.
    """
    return self._run(lambda: self._move_barrier(case))

  def _run(self, move: Callable[[], dict]) -> dict:
    """
    Land the jobs and run a move, leaving nothing uncommitted when the runtime stops the worker meanwhile.

    Args:
      move: The mechanical move to make on the landed document.

    Returns:
      The result record of the move made, or of the handover or the settled landing when it was not made.

    Raises:
      JobConsumeError: When a consume was refused outside a landing, so nothing is reported as landed.
      WorkerTerminated: When the runtime asked the worker to stop; the document is committed or untouched by then,
        unless settling it failed, which stderr names, or the landing itself could not be finished.
    """
    # a stop asked for in the middle of the turn settles the document first, then ends the worker
    try:
      return self._run_or_hand_over(move)
    except WorkerTerminated:
      self._settle_interrupted()
      raise

  def _settle_interrupted(self) -> None:
    """
    Leave no uncommitted text of a turn the runtime stopped, and nobody unaware of a landing it made.

    Notes:
      - A failure is traced on stderr and never raised, so the stop itself still ends the worker.

    Raises:
      WorkerTerminated: When another stop arrived during the clean-up; raised once the clean-up ended.
    """

    # Domain(review.jobs):
    # # A stopped turn hands its landing over
    # The runtime may stop the sweep while it makes a move on a document. Work not taken in yet stays waiting and
    # the next sweep takes it. Work already taken in cannot be taken in again, so the document goes back to the last
    # state worth keeping, that state is recorded, and the coordinator is woken to decide the turn. The state worth
    # keeping is the one right after the landing, or the later one that records a writer already asked, an automatic
    # approval or the closing begun. A move whose own record was already made stands as it is.

    # the clean-up runs whole, whatever other stop arrives meanwhile
    with TerminationHold.hold():
      try:
        # guard: nothing was taken in yet, or the landing is one that is never committed
        if self._landing_reason is HandoverKind.LANDING_UNFINISHED or not (
            self._summary.get(Wire.COLLECTED) or self._summary.get(Wire.FAILED)):
          return

        # guard: the move or the handover was already completed
        if self._is_settled():
          return

        # the icon repaint is skipped, because the grace the runtime gives is limited
        self._hand_over(HandoverKind.ERROR, is_repainted = False)
      # waiver: whatever stops the clean-up, the worker still has to end on the stop it was asked for
      except Exception as error:  # pylint: disable=broad-exception-caught
        sys.stderr.write(f"collect-tick: {self._doc}: stop not settled: {type(error).__name__}: {error}\n")

  def _is_settled(self) -> bool:
    """
    Tell whether a stopped turn had already come to its end.

    Notes:
      - Drops the kept text when the document is committed past it, so a handover does not put it back.

    Returns:
      True when the handover already ran to its end, or the move's own commit landed.

    Raises:
      GitOpsError: When git cannot say whether the document is committed.
      OSError: When git cannot be started or the document cannot be read.
      ValueError: When the document is not UTF-8 text.
    """
    # guard: a handover that ran to its end has settled the turn
    if self._is_handed_over:
      return True

    # guard: anything uncommitted is still to be settled
    paths = [ self._doc, *( self._repo / path for path in self._summary.get(Wire.LANDED) or () ) ]
    if _git_ops.read_status(self._repo, paths):
      return False

    # guard: the clean tree is not the move's doing: it never reached its commit, or the turn is being handed over
    if not self._is_move_committing:
      return False

    # guard: the state before the finalize is committed and the finalize is not; that state is the one to go on from
    text = _atomic_io.to_lf(_atomic_io.read_text(self._doc))[0]
    if self._is_closing and read_text_key(_fm.parse(text)[0], ReviewKey.ACTIVE) == _TRUE:
      self._kept_text = None
      return False
    return True

  def _run_or_hand_over(self, move: Callable[[], dict]) -> dict:
    """
    Run a move on the landed document and hand the turn over when anything after the landing fails.

    The finished jobs are landed first; a landing that did not go as matched makes no move.

    Args:
      move: The mechanical move to make on the landed document.

    Returns:
      The result record of the move made, or of the handover or the settled landing when it was not made.

    Raises:
      JobConsumeError: When a consume was refused outside a landing, so nothing is reported as landed.
      WorkerTerminated: When the runtime asked the worker to stop.
    """
    # the landing comes first; what it could not do decides whether there is anything to hand over
    if (reason := self._land()) is not None:
      return self._settle_landing(reason)

    # the move either completes or the turn goes to the coordinator with the landing committed
    try:
      return move()
    except _MoveRefusedError as error:
      return self._hand_over(error.reason)
    # waiver: every failure after the landing leads to the handover, whatever raised it; a narrower list would
    # leave the landing uncommitted and the working tree dirty
    except Exception as error:  # pylint: disable=broad-exception-caught
      sys.stderr.write(f"collect-tick: {self._doc}: continuation failed: {type(error).__name__}: {error}\n")
      return self._hand_over(HandoverKind.ERROR)

  def _land(self) -> HandoverKind | None:
    """
    Land the document's finished jobs and name why the landing is not the one that was matched.

    Returns:
      `None` when every matched job landed; otherwise the reason the move is not made.

    Raises:
      JobConsumeError: When a consume was refused outside a landing, so nothing is reported as landed.
      WorkerTerminated: When the runtime asked the worker to stop, before the landing wrote anything, once it
        finished and its outcome is remembered, or once a landing that failed was undone as far as it could be.
    """
    # from its first write the landing runs whole: the document, its attachments and the consumed jobs must agree
    with contextlib.ExitStack() as stack:
      # a refused consume still reports what did land, and that part is a landing like any other
      try:
        self._summary = _collect_ops.collect_for_file(
            self._repo, self._doc, before_write = lambda: stack.enter_context(TerminationHold.hold()),
        )
        self._landing_reason = self._read_landing_reason()
      except JobConsumeError as error:
        # guard: a consume refused outside a landing reports nothing that landed
        if error.summary is None:
          raise
        self._summary = dict(error.summary)
        sys.stderr.write(f"collect-tick: {self._doc}: landing stopped: {error}\n")
        self._landing_reason = self._read_landing_reason() or HandoverKind.LANDING_FAILED

    # what the landing reported decides whether the move is made
    return self._landing_reason

  def _read_landing_reason(self) -> HandoverKind | None:
    """
    Name what the landing's summary says went wrong.

    Notes:
      - Remembers the document text as the landing left it, for every later failure to go back to.

    Returns:
      `None` when the summary reports every matched job landed and none failed; otherwise the reason.
    """
    # guard: a landing that could not be finished or taken back is not touched again, not even read
    if self._summary.get(Wire.UNFINISHED) or self._summary.get(Wire.UNCONSUMED):
      return HandoverKind.LANDING_UNFINISHED

    # the text right after the landing is what every later failure goes back to; a landed document that cannot be
    # read back is a failure after the landing like any other, handed over with nothing to put back
    try:
      self._kept_text = _atomic_io.read_text(self._doc)
    except (OSError, ValueError) as error:
      sys.stderr.write(f"collect-tick: {self._doc}: landed text not read: {type(error).__name__}: {error}\n")
      return HandoverKind.ERROR
    failed = self._summary.get(Wire.FAILED) or []

    # guard: an answer the operator overtook was discarded, and says so
    if any(entry.get(Wire.STALE) for entry in failed):
      return HandoverKind.STALE_ANSWER

    # guard: a job that was retired, held back or not met did not land as matched
    if failed or self._summary.get(Wire.COLLECTED) != len(self._job_dirs):
      return HandoverKind.LANDING_FAILED

    # guard: the author has yet to answer what the operator changed while it worked
    if self._summary.get(Wire.STALE_PARTS):
      return HandoverKind.STALE_ANSWER
    return None

  def _settle_landing(self, reason: HandoverKind) -> dict:
    """
    Close a turn whose landing did not go as matched.

    Args:
      reason: What the landing reported.

    Returns:
      The turn's result record.

    Raises:
      WorkerTerminated: When the runtime asked the worker to stop during the handover.
    """
    # guard: such a landing is never committed; the dirty working tree stops the daemon, as it does for a wake
    if reason is HandoverKind.LANDING_UNFINISHED:
      return build_model_record(reason, is_unfinished = True)

    # guard: a landing that took nothing and retired nothing changed nothing, so the plain wake still fits
    if not self._summary.get(Wire.COLLECTED) and not self._summary.get(Wire.FAILED):
      return build_model_record(reason)
    return self._hand_over(reason)

  def _hand_over(self, reason: HandoverKind, *, is_repainted: bool = True) -> dict:
    """
    Commit the landing as it stands and wake the coordinator with it.

    Args:
      reason: Why the turn goes to the coordinator.
      is_repainted: Whether the document's icon repaint runs and rides the commit.

    Returns:
      The turn's result record.

    Raises:
      WorkerTerminated: When the runtime asked the worker to stop; the landing may still be uncommitted, and
        queueing the coordinator, once begun, is finished first.
    """

    # Domain(review.jobs):
    # # A landing the postman could not continue is handed over whole
    # When the postman has taken in finished work and then cannot make the move it set out to make, it does not
    # leave the work half-settled. It puts the document back to the last state worth keeping: the one right after
    # the landing, or the later one that records a writer already asked, an automatic approval or the closing begun.
    # It records that state as one change of its own, unless it is already recorded, and only then wakes the
    # coordinator, telling it that the landing is already made and which jobs it took. The coordinator decides the
    # turn from there as it would have after its own landing. When even that cannot be done, nothing more is tried:
    # the document is left exactly as it is, nobody is woken, and the unrecorded change stops the daemon, which is
    # how the operator learns of it.

    # from here on a commit is the handover's, so a stop that follows it does not take the move for made
    self._is_move_committing = False

    # the document goes back to the kept text, then the landing is committed with its attachments
    experts = ", ".join(dict.fromkeys(jdir.parent.name for jdir in self._job_dirs))
    try:
      if self._kept_text is not None and _atomic_io.read_text(self._doc) != self._kept_text:
        _atomic_io.write_text_atomic(self._doc, self._kept_text)

      # once put back, whatever the commit adds stands: a handover repeated after a stop goes on from it
      self._kept_text = None
      _commit_doc.commit_doc(
          self._repo, self._doc, _Subject.HANDOVER.format(expert = experts),
          extra_paths = tuple(self._summary.get(Wire.LANDED) or ()), is_repainted = is_repainted,
      )
    # waiver: whatever stops the put-back or the handover commit, the tree is left as it is and nothing is retried
    except Exception as error:  # pylint: disable=broad-exception-caught
      sys.stderr.write(f"collect-tick: {self._doc}: handover failed: {type(error).__name__}: {error}\n")
      return build_model_record(HandoverKind.LANDING_UNFINISHED, is_unfinished = True)

    # the wake names the landing, so the coordinator does not look for jobs that are already taken
    landing = {
        **self._summary, JobKey.JOBS: [ _job_ref(jdir) for jdir in self._job_dirs ],
        **({ Wire.DISPATCHED: self._dispatched } if self._dispatched else {}),
    }

    # a stop asked for while the coordinator is queued waits, so the landing is never handed over twice
    with TerminationHold.hold():
      self._is_handed_over = True
      try:
        _job_markers.update(self._repo, self._doc, { JobMarker.PENDING_WAKE: JobMarker.JOB_DONE })
        answer = _coordinator_dispatch.dispatch_job_done(
            self._repo, self._doc, _HINT_SEP.join(sorted(jdir.name for jdir in self._job_dirs)), landing = landing,
        )
      # waiver: the landing is committed, so a wake that cannot be queued here falls back to the plain wake
      except Exception as error:  # pylint: disable=broad-exception-caught
        sys.stderr.write(f"collect-tick: {self._doc}: handover wake failed: {type(error).__name__}: {error}\n")
        return build_model_record(reason)
    return build_model_record(reason, is_handed_over = answer.get(Wire.ACTION) == Wire.ACTION_DISPATCHED)

  def _dispatch(self, expert: str, section_id: str | None, written: str) -> None:
    """
    Queue one writer's turn on the document.

    Args:
      expert: The expert asked to write.
      section_id: The section the expert owns, or `None` for a main writer.
      written: The document text holding the keys of this dispatch, kept once the writer is queued.

    Raises:
      _MoveRefusedError: When the dispatch is refused, fails, or answers with a warning.
      WorkerTerminated: When the runtime asked the worker to stop meanwhile; the writer is queued by then, unless
        its dispatch was refused or failed.
    """
    # a stop asked for while the writer is queued waits until the text naming that writer is remembered
    with TerminationHold.hold():
      # a dispatch that does not go through cleanly is the coordinator's to judge
      try:
        answer = _writer_dispatch.dispatch_writer(self._repo, self._doc, expert, section_id = section_id)
      except (DispatchRefusalError, DispatchQueueError, RuntimeError, OSError) as error:
        sys.stderr.write(f"collect-tick: {self._doc}: dispatch of {expert} refused: {error}\n")
        raise _MoveRefusedError(HandoverKind.DISPATCH_REFUSED) from error
      self._dispatched.append(f"{expert}/{answer[JobKey.JOB_ID]}")

      # the keys describe what now stands in the queue, so a later failure goes back to the text that holds them
      self._kept_text = written

    # guard: a warning of the dispatch is reported by the coordinator, never passed over
    if answer.get(JobKey.WARNINGS):
      raise _MoveRefusedError(HandoverKind.DISPATCH_REFUSED)

  def _write_keys(self, text: str, changes: Mapping[str, object]) -> str:
    """
    Write frontmatter keys into the document in one write.

    Args:
      text: The document text the keys are set in.
      changes: The value per key; `None` removes the key.

    Returns:
      The text written.
    """
    # the keys are set on an LF copy and the document keeps its own line ending
    lf_text, ending = _atomic_io.to_lf(text)
    for key, value in changes.items():
      lf_text = _note_ops.set_key(lf_text, key, value)
    written = _atomic_io.restore_ending(lf_text, ending)
    _atomic_io.write_text_atomic(self._doc, written)
    return written

  def _commit(self, subject: str, history: tuple[str, ...] = (), removed: tuple[str, ...] = ()) -> str:
    """
    Commit the document and the landing's attachments as the move's commit.

    Args:
      subject: The commit subject.
      history: The log lines the commit carries.
      removed: What the move turned down or took out, one marked log line each.

    Returns:
      The sha of the commit.

    Raises:
      _MoveRefusedError: When nothing was committed.
      WorkerTerminated: When the runtime asked the worker to stop.
    """
    self._is_move_committing = True
    result = _commit_doc.commit_doc(
        self._repo, self._doc, subject,
        extra_paths = tuple(self._summary.get(Wire.LANDED) or ()), history = history,
        removed = removed,
    )

    # guard: a move that committed nothing was not made
    if not result.get(Wire.COMMITTED):
      raise _MoveRefusedError(HandoverKind.ERROR)
    return str(result[Wire.SHA])

  def _paint(self) -> None:
    """
    Repaint the document's banner.

    Raises:
      _MoveRefusedError: When the banner could not be painted.
    """
    # guard: a banner left stale is a move not made
    if _note_ops.paint_file(self._repo, self._doc) != 0:
      raise _MoveRefusedError(HandoverKind.ERROR)

  def _read_landed(self) -> tuple[str, dict]:
    """
    Read the landed document and confirm it still reads as a review document.

    Returns:
      The landed text and the review keys of its report.

    Raises:
      _MoveRefusedError: When the landed document's structure does not read.
    """
    text = self._kept_text or ""
    report = _note_ops.build_report(_atomic_io.to_lf(text)[0], report = False)

    # guard: a landing that broke the document's structure is the coordinator's to repair
    if report[Wire.PARSE_FAILED]:
      raise _MoveRefusedError(HandoverKind.PARSE_FAILED)
    return text, report[Wire.FRONTMATTER]

  def _move_main(self, case: ContinuationKind, entry: str | None, removed: tuple[str, ...]) -> dict:
    """
    Make the main-round move on the landed document.

    Args:
      case: The matched continuation.
      entry: The writer's log line, or `None` when the writer changed nothing.
      removed: What the writer's edit turned down or took out.

    Returns:
      The turn's result record.

    Raises:
      _MoveRefusedError: When the landed document no longer fits the move, or a step of the move is refused.
      WorkerTerminated: When the runtime asked the worker to stop.
    """
    text, frontmatter = self._read_landed()
    autorun = read_text_key(frontmatter, ReviewKey.AUTORUN)

    # guard: a question the landing brought stops a running autorun
    if autorun == AutorunState.RUNNING and _has_standing_question(_atomic_io.to_lf(text)[0]):
      raise _MoveRefusedError(HandoverKind.QUESTION_AFTER_LANDING)

    # a file the edit left above its limit goes back to the same writer, and neither the writer nor the round counts
    if oversize := self._summary.get(_size_gate.OVERSIZE):
      expert = self._job_dirs[0].parent.name
      self._dispatch(expert, None, text)
      self._paint()
      files = ", ".join(PurePath(str(record[_size_gate.PATH])).name for record in oversize)
      return build_mechanical_record(
          ContinuationKind.SHORTEN,
          self._commit(
              _Subject.SHORTEN.format(expert = expert, files = files), ( entry, ) if entry else (), removed))

    # Domain(review.lifecycle):
    # # A main writer's landing counts the writer and the round
    # Every landing of a main writer counts that writer among those the round has heard and advances the round
    # counter by one. While a writer of the chain has not been heard, the next one in the chain's order takes the
    # turn. Once all have been heard, the turn passes to the operator. Under a running autorun the document is
    # instead approved automatically and every validator is asked, unless the autorun has already made as many
    # automatic approvals as the class allows: then the autorun stops at that cap and the operator has the turn.
    # A question or decision candidate that the landing brought stops a running autorun before any of this.

    # the landed writer joins the round's list and the round advances
    expert = self._job_dirs[0].parent.name
    done = [
        *_note_ops.parse_main_done(read_text_key(frontmatter, ReviewKey.MAIN_DONE)),
        _parser.flatten_expert_name(expert),
    ]
    round_no = (read_count_key(frontmatter, ReviewKey.ROUND) or 0) + 1
    changes: dict[str, object] = {
        ReviewKey.MAIN_DONE: _note_ops.serialize_main_done(done), ReviewKey.ROUND: round_no,
    }
    writers: list[tuple[str, str | None]] = []

    # the case decides the rest of the keys, the writers to ask and the commit's subject
    if case is ContinuationKind.NEXT_MAIN:
      chain = read_chain(self._class_cfg, frontmatter)
      pending = next(name for name in chain if _parser.flatten_expert_name(name) not in done)
      writers.append(( pending, None ))
      subject = _Subject.NEXT_MAIN.format(expert = expert, round = round_no, next = pending)
    elif case is ContinuationKind.LAST_MAIN:
      changes[ReviewKey.PHASE] = Bucket.AWAITING_OPERATOR
      subject = _Subject.LAST_MAIN.format(expert = expert, round = round_no)
    else:
      cycles = read_count_key(frontmatter, ReviewKey.AUTORUN_CYCLES) or 0
      cap = self._read_cap()
      if cycles >= cap:
        changes.update({ ReviewKey.AUTORUN: AutorunState.CAP, ReviewKey.PHASE: Bucket.AWAITING_OPERATOR })
        subject = _Subject.AUTORUN_CAP.format(expert = expert)
      else:
        changes.update({
            ReviewKey.AUTORUN_CYCLES: cycles + 1, ReviewKey.APPROVED: True, ReviewKey.PHASE: Bucket.VALIDATORS,
        })
        writers.extend(
            ( name, section_id )
            for section_id, name in read_section_writers(self._class_cfg, Bucket.VALIDATION).items()
        )
        subject = _Subject.AUTORUN_APPROVE.format(expert = expert, cycle = cycles + 1, cap = cap)

    # keys, then the writers, then the banner, then the one commit that carries the landing with them
    written = self._write_keys(text, changes)

    # an automatic approve opens the barrier with its keys, whichever validator then cannot be asked
    if case is ContinuationKind.AUTORUN_APPROVE and writers:
      self._kept_text = written
    for name, section_id in writers:
      self._dispatch(name, section_id, written)
    self._paint()
    return build_mechanical_record(case, self._commit(subject, ( entry, ) if entry else (), removed))

  def _read_cap(self) -> int:
    """
    Read how many automatic approvals the document's class allows.

    Returns:
      The cap of the class, or the default when the class sets none.
    """
    cap = self._class_cfg.get(JobKey.AUTORUN_MAX_CYCLES)

    # guard: a class without a usable cap takes the default
    if isinstance(cap, bool) or not isinstance(cap, int):
      return DEFAULT_AUTORUN_MAX_CYCLES
    return cap

  def _move_barrier(self, case: ContinuationKind) -> dict:
    """
    Make the barrier move on the landed document.

    Args:
      case: The matched continuation.

    Returns:
      The turn's result record.

    Raises:
      _MoveRefusedError: When the landed document no longer fits the move, or a step of the move is refused.
      WorkerTerminated: When the runtime asked the worker to stop.
    """
    text, frontmatter = self._read_landed()

    # guard: a finding the landing brought is read by the coordinator
    bodies = [ _fm.parse(_atomic_io.to_lf(text)[0])[1], *_read_part_bodies(self._doc) ]
    if any(_writer_dispatch.collect_concerns(self._class_cfg, body) for body in bodies):
      raise _MoveRefusedError(HandoverKind.VALIDATOR_CONCERNS)
    is_running = read_text_key(frontmatter, ReviewKey.AUTORUN) == AutorunState.RUNNING

    # Domain(review.lifecycle):
    # # A clean validator barrier closes the review or stops the autorun
    # When every validator has finished and none left a finding, the approved document is closed: the review's
    # working marks are taken off and the document is finalized. A finding the landing brought is never closed over;
    # it stays with the coordinator. No log line is written for the closing itself, which is why it happens only
    # when the review log already holds a line. The one exception is an autorun that has already approved by itself
    # at least once, or that stopped on a question: there the clean barrier does not close the review. The approval
    # is withdrawn and the operator gets the turn, so a person looks at what the autorun produced before the document
    # is closed.

    # a clean barrier under an autorun that approved by itself stops for the operator
    if case is ContinuationKind.CLEAN_STOP:
      self._write_keys(text, {
          ReviewKey.APPROVED: False, ReviewKey.PHASE: Bucket.AWAITING_OPERATOR,
          **({ ReviewKey.AUTORUN: AutorunState.CLEAN } if is_running else {}),
      })
      self._paint()
      return build_mechanical_record(case, self._commit(_Subject.CLEAN_STOP))

    # the keys of the finished barrier go off and that state is committed before the finalize
    written = self._write_keys(text, {
        **({ ReviewKey.AUTORUN: None, ReviewKey.AUTORUN_CYCLES: None } if is_running else {}),
        ReviewKey.PHASE: None,
    })
    self._is_closing = True
    self._commit(_Subject.CLEAN_FINALIZE)

    # from here on a failure goes back to the committed state, not past it
    self._kept_text = written

    # a finalize that raised may have written the document; the handover puts the kept text back
    try:
      code = _finalize.finalize_file(self._repo, self._doc)
    # waiver: whatever the finalize raised, the document goes back to the committed state and the turn is handed over
    except Exception as error:  # pylint: disable=broad-exception-caught
      sys.stderr.write(f"collect-tick: {self._doc}: finalize failed: {type(error).__name__}: {error}\n")
      raise _MoveRefusedError(HandoverKind.FINALIZE_UNCOMMITTED) from error

    # guard: a refused finalize changed nothing; the coordinator folds what stands in its way
    if code != 0:
      raise _MoveRefusedError(HandoverKind.FINALIZE_REFUSED)
    return build_mechanical_record(case, read_head(self._repo))


def read_head(repo: Path) -> str:
  """
  Read the sha of the repository's newest commit.

  Args:
    repo: Repository root.

  Returns:
    The full sha, or an empty string when git cannot say.
  """
  # the newest commit is the one the move just made
  try:
    proc = subprocess.run(
        # waiver: git CLI vocabulary
        [ "git", "rev-parse", "HEAD" ], cwd = repo, capture_output = True, check = False,
    )
  except OSError:
    return ""
  return proc.stdout.decode(errors = _DECODE_ERRORS).strip() if proc.returncode == 0 else ""


def build_mechanical_record(case: ContinuationKind, sha: str) -> dict:
  """
  Build the result record of a move the postman made itself.

  Args:
    case: The continuation made.
    sha: The sha of the move's commit.

  Returns:
    The result record.
  """
  return { Wire.PATH: Wire.MECHANICAL, Wire.CASE: case.value, Wire.SHA: sha }


def build_model_record(
    reason: HandoverKind, *, is_handed_over: bool = False, is_unfinished: bool = False,
) -> dict:
  """
  Build the result record of a turn left to the coordinator.

  Args:
    reason: Why the turn is the coordinator's.
    is_handed_over: Whether the coordinator was queued with the landing already made.
    is_unfinished: Whether the working tree was left as it is, with nothing committed and nobody queued.

  Returns:
    The result record.
  """
  return {
      Wire.PATH: Wire.MODEL, JobKey.REASON: reason.value,
      Wire.HANDED_OVER: is_handed_over, Wire.UNFINISHED: is_unfinished,
  }


def run_main_case(
    repo: Path, doc: Path, job_dirs: Sequence[Path], case: ContinuationKind, settings: dict,
) -> dict:
  """
  Land a main writer's finished job and make the matched main-round move.

  When the move cannot be completed after the landing, the turn goes to the coordinator with the landing committed.

  Guarantees:
    - After the landing, any failure of the move leads to the handover and never leaves the move half-made in the
      document: its text is put back to the kept state by writing the text held in memory, never through git, and
      the landing is committed in one commit.
    - When putting the document back or the handover commit itself fails, the working tree is left as it is, no
      coordinator is queued, no wake is raised and nothing is retried; the result carries `unfinished`.
    - A landing whose summary carries `unfinished` or `unconsumed` is never committed.

  Notes:
    - Consumes the job, rewrites and commits the document, and queues the next writer or the validators.
    - A failure of the move after the landing does not raise: it leads to the handover.

  Args:
    repo: Repository root.
    doc: The review document.
    job_dirs: The finished job bundles of the document.
    case: The matched continuation.
    settings: Settings-shaped dict with the `experts`, `routines` and `review` sections.

  Returns:
    The result record: `path` is `mechanical` with the `case` made and the `sha` of the move's commit, or `model`
    with the `reason` the turn is the coordinator's, whether it was `handed_over` and whether the landing was left
    `unfinished`.

  Raises:
    JobConsumeError: When a consume was refused outside a landing, so nothing is reported as landed.
    WorkerTerminated: When the runtime asked the worker to stop; the document is committed or untouched by then,
      unless settling it failed, which stderr names, or the landing itself could not be finished.
  """

  # Contract:
  # After the landing, ANY failure of the move leads to the handover and NEVER leaves the move half-made in the
  # document: its text is put back to the kept state by writing the text held in memory, NEVER through git, and the
  # landing is committed in one commit.

  # Contract:
  # When putting the document back or the handover commit itself fails, the working tree is left as it is, no
  # coordinator is queued, no wake is raised and nothing is retried; the result carries `unfinished`.

  # Contract:
  # A landing whose summary carries `unfinished` or `unconsumed` is NEVER committed.

  # one turn serves the document: it lands the job and makes the move
  return _Turn(repo, doc, job_dirs, settings).run_main(case)


def close_command_round(repo: Path, doc: Path, text: str) -> str | None:
  """
  Close the main round a finished operator command ran in.

  Marks every writer of the chain as heard and passes the turn to the operator, unless a running autorun keeps the
  phase for its automatic approve.

  Guarantees:
    - The returned text carries `review_main_done` set to every chain writer, flattened, in chain order.
    - The returned text carries `review_phase: awaiting-operator`, unless `review_autorun` is `running`, where the
      phase stays as it was.
    - Only `review_main_done` and `review_phase` differ from the given text; `review_round` is never changed.
    - Whenever the round is not the command's to close, the result is `None` and no exception is raised.

  Args:
    repo: Repository root.
    doc: The review document.
    text: Full document text with LF line endings, the command already removed.

  Returns:
    The document text with the round closed, or `None` when the document's class cannot be read, the class is a
    report or absent, the document is approved, its phase is not `main`, or a writer job is in flight or its job
    markers cannot be read.
  """

  # Contract:
  # The result is `None`, never an exception, whenever the round is not the command's to close: the document's
  # class cannot be read, it is a report class or has no class, the document is approved, its phase is not `main`,
  # a writer job is in flight, or the job markers cannot be read. Otherwise the result differs from the given text
  # only in `review_main_done` and `review_phase`, and never in `review_round`.

  # Domain(review.lifecycle):
  # # A finished command closes its round
  # An operator's command is the work of the main round it runs in: once it is done, that round has nothing left
  # to ask of the main writers. Every writer of the chain counts as heard and the turn passes to the operator, in
  # the same commit that takes the finished command off the document. Under a running autorun the round is counted
  # as heard and the automatic approve takes the turn instead. A report's command is a remark its writer answers,
  # an approved document has no main round, and a round with a writer job still in flight closes by that job's
  # landing; none of them is closed here.

  # guard: a document whose class cannot be read has no chain to count
  try:
    settings_root = _core_settings.query_settings_root_for(doc)
    settings = _core_settings.read_merged_sections(settings_root, JobKey.REVIEW)
    class_cfg = _doc_class.class_for_file(settings, settings_root, doc)
  except (SettingsReadError, RuntimeError):
    return None

  # guard: a report's command is a remark, and a document outside every class has no chain
  if class_cfg is None or class_cfg.get(JobKey.REPORT) is True:
    return None
  frontmatter = _fm.parse(text)[0]

  # guard: only an open main round of an unapproved document is the command's to close
  is_approved = read_text_key(frontmatter, ReviewKey.APPROVED) == _TRUE
  if is_approved or read_text_key(frontmatter, ReviewKey.PHASE) != Phase.MAIN:
    return None

  # guard: a writer job still in flight closes the round by its own landing
  try:
    if _job_markers.read_checked(repo, doc).get(JobMarker.ACTIVE_JOB):
      return None
  except OSError:
    return None

  # the whole chain is heard; the operator takes the turn unless a running autorun approves
  done = [ _parser.flatten_expert_name(name) for name in read_chain(class_cfg, frontmatter) ]
  closed = _note_ops.set_key(text, ReviewKey.MAIN_DONE, _note_ops.serialize_main_done(done))
  if read_text_key(frontmatter, ReviewKey.AUTORUN) == AutorunState.RUNNING:
    return closed
  return _note_ops.set_key(closed, ReviewKey.PHASE, Bucket.AWAITING_OPERATOR)


def run_barrier_case(
    repo: Path, doc: Path, job_dirs: Sequence[Path], case: ContinuationKind, settings: dict,
) -> dict:
  """
  Land the validators' finished jobs and make the matched barrier move.

  When the move cannot be completed after the landing, the turn goes to the coordinator with the landing committed.

  Guarantees:
    - After the landing, any failure of the move leads to the handover and never leaves the move half-made in the
      document: its text is put back to the kept state by writing the text held in memory, never through git, and
      the landing is committed in one commit.
    - When putting the document back or the handover commit itself fails, the working tree is left as it is, no
      coordinator is queued, no wake is raised and nothing is retried; the result carries `unfinished`.
    - A landing whose summary carries `unfinished` or `unconsumed` is never committed.
    - A finalize that wrote the document and then could not commit it is handed over like any other failure of the
      move: the document goes back to its text before the finalize.

  Notes:
    - Consumes the jobs and rewrites and commits the document; a clean barrier also finalizes it.
    - A failure of the move after the landing does not raise: it leads to the handover.

  Args:
    repo: Repository root.
    doc: The review document.
    job_dirs: The finished job bundles of the document.
    case: The matched continuation.
    settings: Settings-shaped dict with the `experts`, `routines` and `review` sections.

  Returns:
    The result record: `path` is `mechanical` with the `case` made and the `sha` of the move's commit, or `model`
    with the `reason` the turn is the coordinator's, whether it was `handed_over` and whether the landing was left
    `unfinished`.

  Raises:
    JobConsumeError: When a consume was refused outside a landing, so nothing is reported as landed.
    WorkerTerminated: When the runtime asked the worker to stop; the document is committed or untouched by then,
      unless settling it failed, which stderr names, or the landing itself could not be finished.
  """

  # Contract:
  # After the landing, ANY failure of the move leads to the handover and NEVER leaves the move half-made in the
  # document: its text is put back to the kept state by writing the text held in memory, NEVER through git, and the
  # landing is committed in one commit.

  # Contract:
  # When putting the document back or the handover commit itself fails, the working tree is left as it is, no
  # coordinator is queued, no wake is raised and nothing is retried; the result carries `unfinished`.

  # Contract:
  # A landing whose summary carries `unfinished` or `unconsumed` is NEVER committed.

  # Contract:
  # A finalize that wrote the document and then could not commit it is handed over like any other failure of the
  # move: the document goes back to its text before the finalize.

  # one turn serves the document: it lands the jobs and makes the move
  return _Turn(repo, doc, job_dirs, settings).run_barrier(case)


def write_journal(repo: Path, record: dict) -> None:
  """
  Append one decision to the journal of continuation decisions.

  Notes:
    - A journal that cannot be written is traced on stderr and reported to the core error ledger as a warning
      incident, and never stops the work.
    - A later successful write closes that incident.

  Args:
    repo: Repository root.
    record: The decision to record.
  """
  now = datetime.now(UTC)
  incident = f"{PluginErrorIncident.CONTINUATION_JOURNAL}:{PluginErrorIncident.JOURNAL_SUBJECT}"

  # the journal never breaks the work: a journal that cannot be written is traced and reported to the error ledger
  try:
    folder = repo / Paths.CONTINUATIONS_LOG
    folder.mkdir(parents = True, exist_ok = True)
    with (folder / f"{now.date().isoformat()}.jsonl").open(_APPEND_MODE, encoding = _ENCODING) as handle:
      handle.write(json.dumps({ Wire.TS: now.isoformat(), **record }, ensure_ascii = False) + "\n")
  except OSError as error:
    detail = f"continuation journal not written: {type(error).__name__}: {error}"
    sys.stderr.write(f"collect-tick: {detail}\n")
    _error_report.report_marked_warning(
        repo, cause = PluginErrorCause.CONTINUATION_JOURNAL_UNWRITTEN, incident = incident, detail = detail,
    )
    return

  # a written journal closes the incident an earlier failed write opened
  _error_report.resolve_marked(repo, incident)


def continue_job_done(repo: Path, doc: Path, job_dirs: Sequence[Path]) -> dict:
  """
  Make the next move after a document's finished jobs without the coordinator when the move is mechanical.

  A move that is not mechanical, and any failure before a landing, leaves the document untouched and the turn to the
  coordinator's plain wake. The caller reads the record to tell which of the ways the turn went.

  Guarantees:
    - Raises `OSError` only for a job-marker sidecar that cannot be read or is no store.
    - A stop the runtime asked for leaves the call as `WorkerTerminated`; the document is then committed or as it
      was before the call, unless settling it failed or the landing could not be finished. A landing already made
      is committed, and handed to the coordinator unless the move's own commit was already made: then the move
      stands.
    - Every other failure before a landing leaves the document untouched and is answered as a turn of the
      coordinator.
    - Every call that returns writes one journal line, unless the journal cannot be written; a call the runtime
      stopped may write none.
    - A journal that cannot be written never stops the work.

  Notes:
    - Appends one line per decision to the journal under `keys.Paths.CONTINUATIONS_LOG`; a journal that cannot be
      written is traced on stderr, reported to the error ledger as a warning incident and never stops the work.
    - A continuation that raises hands the turn to the coordinator and is also reported to the error ledger as a
      warning incident for the document; a continuation that answers normally closes an earlier such incident.

  Args:
    repo: Repository root.
    doc: The review document.
    job_dirs: The finished, unconsumed job bundles of the document.

  Returns:
    A record with `path` set to `mechanical`, `case` the continuation made and `sha` its commit; or `path` set to
    `model`, `reason` why the turn is the coordinator's, `handed_over` whether the coordinator was queued with the
    landing already made, and `unfinished` whether the landing was left uncommitted with nobody queued.

  Raises:
    OSError: When the job-marker sidecar exists but cannot be read, or reads but is no store.
    WorkerTerminated: When the runtime asked the worker to stop.
  """

  # Contract:
  # `OSError` is raised only for a job-marker sidecar that cannot be read or is no store.

  # Contract:
  # Every other failure before a landing leaves the document untouched and is answered as a turn of the
  # coordinator.

  # Contract:
  # Every call that returns writes one journal line, unless the journal cannot be written; a call the runtime
  # stopped may write none.

  # Contract:
  # A stop the runtime asked for leaves the call as `WorkerTerminated`, and the document MUST then be committed or
  # as it was before the call, unless settling it failed or the landing could not be finished. A landing already
  # made is committed, and handed to the coordinator unless the move's own commit was already made: then the move
  # stands.

  # Contract:
  # A journal that cannot be written NEVER stops the work.

  # guard: markers that cannot be read stop the turn before anything is judged; the error is the sweep's to report
  _job_markers.read_checked(repo, doc)

  # whatever fails before a landing leaves the document untouched, so the plain wake still fits
  incident = _error_report.build_incident(PluginErrorIncident.CONTINUATION, repo, doc)
  try:
    settings = _coordinator_dispatch.load_settings(_core_settings.query_settings_root_for(doc))
    match = match_case(repo, doc, job_dirs, settings)
    if match.case is None:
      result = build_model_record(match.reason or HandoverKind.NO_CASE)
    elif match.case in _MAIN_CASES:
      result = run_main_case(repo, doc, job_dirs, match.case, settings)
    else:
      result = run_barrier_case(repo, doc, job_dirs, match.case, settings)
  # waiver: a failure of the continuation itself must never lose the wake, whatever raised it
  except Exception as error:  # pylint: disable=broad-exception-caught
    detail = f"{doc}: continuation not made: {type(error).__name__}: {error}"
    sys.stderr.write(f"collect-tick: {detail}\n")
    _error_report.report_marked_warning(
        repo, cause = PluginErrorCause.CONTINUATION_FAILED, incident = incident, detail = detail,
    )
    result = build_model_record(HandoverKind.ERROR)
  else:
    # a continuation that ran to its answer closes the incident an earlier failure on the document opened
    _error_report.resolve_marked(repo, incident)

  # one journal line per decision
  write_journal(repo, {
      Wire.DOC: read_rel(repo, doc), JobKey.JOBS: [ _job_ref(jdir) for jdir in job_dirs ],
      **{ key: value for key, value in result.items() if key != Wire.UNFINISHED },
      Wire.HANDED_OVER: bool(result.get(Wire.HANDED_OVER)),
  })
  return result


def read_rel(repo: Path, doc: Path) -> str:
  """
  Name a document relative to the repository.

  Args:
    repo: Repository root.
    doc: The review document.

  Returns:
    The repo-relative path, or the path as given when the document lies outside the repository.
  """
  # a document outside the repository keeps the name it was given
  try:
    return doc.resolve().relative_to(repo.resolve()).as_posix()
  except (OSError, ValueError):
    return str(doc)
