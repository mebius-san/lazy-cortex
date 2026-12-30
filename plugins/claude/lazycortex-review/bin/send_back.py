from __future__ import annotations

from typing import NamedTuple

import argparse
import json
import re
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
import atomic_io as _atomic_io  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import banner as _banner  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import body as _body  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import job_markers as _job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# waiver: `import parser` is the local sibling parser.py, not the removed stdlib `parser` module
import parser as _parser  # noqa: E402  # pylint: disable=import-error,wrong-import-position,deprecated-module
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_parts as _review_parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from errors import ParseError, SettingsReadError  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from keys import Bucket, JobKey, JobMarker, ReportVerdictKind, ResultValue, ReviewKey, Tag  # noqa: E402


# A task line of the body: optional indentation, a `-` / `*` / `+` bullet, a checkbox, then the line's text.
_TASK_LINE_RE = re.compile(r"^[ \t]*[-*+][ \t]+\[([ xX])\][ \t]+(.*)$")

# The send-back tag as a whole tag: no tag character may follow it, and it starts a token.
_SEND_BACK_TAG_RE = re.compile(rf"(?<![\w/#-]){re.escape(Tag.SEND_BACK)}(?![\w/-])")

# The checkbox characters that read as ticked.
_TICKED_CHARS = frozenset({ "x", "X" })

# The exit code of a refused send-back: the document is left byte-identical.
EXIT_REFUSED = 2

# The exit code of a send-back whose document does not exist.
EXIT_MISSING_FILE = 1

# The bare YAML boolean literal a set frontmatter flag carries.
_YAML_TRUE = "true"

# The verb name the parser reports in its usage line.
_VERB = "send-back"

# The stdout key naming how many ticked items the send-back handed back.
SENT_BACK_KEY = "sent_back"

# The stdout key naming the `review_result` a send-back stamped.
RESULT_KEY = "result"

# The stdout key naming the validation sections a send-back to the source kept.
SECTIONS_KEY = "sections"

# The refusal of a call that asks for the writer's verdict and for the validators' sources at once.
_EXCLUSIVE_FLAGS_REASON = "--decision and --to-source exclude each other"

# The result each writer verdict closes a report's review with.
_VERDICT_RESULTS: dict[str | None, str] = {
    ReportVerdictKind.SUFFICIENT: ResultValue.SENT_BACK,
    ReportVerdictKind.NEW_PLAN: ResultValue.SENT_TO_PLAN,
}


# ----------------------------------------------------------------------------------------
class SendBackItem(NamedTuple):
  """
  Problem a document's producer listed for the operator to hand back for fixing.

  A send-back item is a task line of a document body that carries the whole `#review/send-back` tag. The operator
  ticks its checkbox to send the problem back.

  Attributes:
    line: Position of the item within the body it was found in, counted from 1.
    text: The item's line without its bullet, checkbox and tag.
    ticked: Whether the operator ticked the item's checkbox.
  """

  line: int
  text: str
  ticked: bool


def find_all_send_back_items(body: str) -> list[SendBackItem]:
  """
  Find the send-back items of a document body.

  Guarantees:
    - A line inside a fenced code block is never an item, whatever it contains.
    - Items come back in document order.

  Args:
    body: Document body to scan, without its frontmatter.

  Returns:
    The send-back items, each with its 1-based line within `body`; empty when the body holds none.
  """

  # Domain(review.markup):
  # # Send-back item
  # A send-back item is a problem that a document's producer lists as its own task line and tags as
  # sendable. A line inside literal code is never an item. The operator ticks the items that must be
  # fixed; an item left unticked stays open and is not handed back.

  # Contract:
  # A line inside a fenced code block is never an item, whatever it contains.

  # Contract:
  # Items come back in document order.

  # walk the body chunk by chunk, so a fenced code block's literal lines are never read as items
  items: list[SendBackItem] = []
  line_no = 0
  for chunk in _parser.split_fenced(body):
    for raw_line in chunk.text.splitlines():
      line_no += 1

      # a fenced line is literal code, and a line that is no task line carrying the whole tag is ordinary text
      if (chunk.fenced
          or (task := _TASK_LINE_RE.match(raw_line)) is None
          or not _SEND_BACK_TAG_RE.search(task.group(2))):
        continue

      # the item keeps the problem's own words, the tag dropped, and whether the operator ticked it
      items.append(SendBackItem(
          line_no, _SEND_BACK_TAG_RE.sub("", task.group(2)).strip(), task.group(1) in _TICKED_CHARS,
      ))
  return items


def find_part_items(note: Path) -> list[tuple[Path, str, SendBackItem]]:
  """
  Find the send-back items in the parts of a document.

  Args:
    note: The document.

  Returns:
    For each item, its part, the part's full text in LF form and the item itself, whose line counts within the
    part's body; empty when no part holds an item.

  Raises:
    ParseError: If a part's frontmatter has an opening fence with no matching closing fence.
    OSError: If a part cannot be read.
  """

  # Domain(review.markup):
  # # A send-back item in a part
  # A document split into parts lists its open problems where they belong, so a problem may stand in a part. A tick
  # on it means the same as a tick in the document itself: the whole document goes back, and the ticked line stays
  # in its part for the producer to read.

  # each part is read once, its items beside its text
  found: list[tuple[Path, str, SendBackItem]] = []
  for part in _review_parts.list_parts(note):
    text = _atomic_io.to_lf(_atomic_io.read_text(part))[0]
    found.extend(( part, text, item ) for item in find_all_send_back_items(_fm.parse(text)[1]))
  return found


def count_ticked(note: Path, body: str) -> int:
  """
  Count the ticked send-back items of a document and its parts.

  Args:
    note: The document.
    body: The document's body, without its frontmatter.

  Returns:
    The number of ticked items.

  Raises:
    ParseError: If a part's frontmatter has an opening fence with no matching closing fence.
    OSError: If a part cannot be read.
  """
  items = [ *find_all_send_back_items(body), *( item for _part, _text, item in find_part_items(note) ) ]
  return sum(1 for item in items if item.ticked)


def send_back_text(text: str, *, result: str = ResultValue.SENT_BACK) -> str:
  """
  End a document's review cycle without approval by marking it as sent back.

  The review banner and every `review_*` frontmatter key are removed, and `review_result` is set to `result`.

  Guarantees:
    - Every byte outside the banner and the `review_*` frontmatter keys is kept unchanged, including the producer's
      task lines with their ticks, the `# History` section and every other frontmatter key.
    - Applying it to its own result returns that result unchanged.

  Args:
    text: Full document text, in LF line endings.
    result: The `review_result` value to stamp: `sent-back`, `sent-to-plan` for a report sent to a new plan, or
      `sent-to-source` for a document whose validators asked for their own documents to be fixed.

  Returns:
    The document text with the cycle ended.

  Raises:
    ParseError: If the frontmatter has an opening fence with no matching closing fence.
  """

  # Contract:
  # Every byte outside the banner and the `review_*` frontmatter keys is kept unchanged: the producer's task lines
  # with their ticks, the `# History` section and every other frontmatter key. The producer later reads exactly the
  # ticked lines as its work order.

  # Contract:
  # Applying it to its own result returns that result unchanged.

  # split the document once; the frontmatter half and the body half are rewritten independently
  meta, body = _fm.parse(text)
  fm_text = text[: len(text) - len(body)]

  # the banner offers gestures of a cycle that is ending, so it goes; the rest of the body stays as written
  body = _banner.strip_banner(body)

  # every review key belongs to the ending cycle, then the verdict that hands the document back is stamped
  for key in [ key for key in meta if key.startswith(ReviewKey.PREFIX) ]:
    fm_text = _fm.unset_field(fm_text, key)
  return _fm.set_field(fm_text, ReviewKey.RESULT, result) + body


def _refuse(reason: str) -> int:
  """
  Report a refused send-back on stderr and return its exit code.

  Args:
    reason: The refusal's cause, written after the `refused:` prefix.

  Returns:
    The exit code of a refused send-back.
  """
  # one stderr line names the refusal, a multi-line cause folded into it; the document stays untouched
  sys.stderr.write(f"refused: {' '.join(line.strip() for line in reason.splitlines() if line.strip())}\n")
  return EXIT_REFUSED


def _decision_result(repo: Path, file_path: Path) -> tuple[str | None, str]:
  """
  Resolve the `review_result` a report's fix-by-remarks closes its review with.

  Args:
    repo: Repository root holding the marker sidecar; the settings are the document's nearest ones.
    file_path: The report document.

  Returns:
    A pair: the result named by the writer's recorded verdict, or `None` with the refusal's cause as the second
    item when the document is no report, the verdict is missing or unknown, or settings or sidecar cannot be read.
  """

  # unreadable settings say nothing about the class, so they refuse instead of reading as a plain class
  try:
    settings_root = _core_settings.query_settings_root_for(file_path)
    settings = _core_settings.read_merged_sections(settings_root, JobKey.REVIEW)
  except (RuntimeError, SettingsReadError) as error:
    return None, f"the review settings cannot be read, so the document's class is unknown: {error}"

  # guard: only a report class carries a writer's verdict
  if not _doc_class.is_report_class(settings, settings_root, file_path):
    return None, f"{file_path} is not of a report class"

  # an unreadable sidecar refuses too, never reads as "no verdict"
  try:
    verdict = _job_markers.read_checked(repo, file_path)[JobMarker.VERDICT]
  except OSError as error:
    return None, f"the marker sidecar cannot be read: {error}"

  # guard: no verdict, or one the closed set does not know, names no result
  if (result := _VERDICT_RESULTS.get(verdict)) is None:
    return None, f"no writer verdict is recorded for {file_path}"
  return result, ""


def _source_sections(repo: Path, file_path: Path) -> tuple[list[str] | None, set[str], str]:
  """
  Resolve which validation sections a send-back to the source keeps and which it removes.

  Args:
    repo: Repository root holding the marker sidecar; the settings are the document's nearest ones.
    file_path: The document under review.

  Returns:
    A triple: the sorted ids of the validation sections whose validators asked for their own document to be fixed;
    the ids of the class's other validation sections; and an empty cause. When the review settings or the marker
    sidecar cannot be read, or no validator asked, the first item is `None`, the second is empty and the third is
    the refusal's cause.
  """

  # unreadable settings say nothing about the class's validation sections, so they refuse
  try:
    settings_root = _core_settings.query_settings_root_for(file_path)
    settings = _core_settings.read_merged_sections(settings_root, JobKey.REVIEW)
  except (RuntimeError, SettingsReadError) as error:
    return None, set(), f"the review settings cannot be read, so the document's class is unknown: {error}"

  # an unreadable sidecar refuses too, never reads as "no section asked"
  try:
    recorded = _job_markers.split_sections(_job_markers.read_checked(repo, file_path)[JobMarker.SOURCE_SECTIONS])
  except OSError as error:
    return None, set(), f"the marker sidecar cannot be read: {error}"

  # guard: no validator asked for its own document to be fixed, so there is no source to send the document to
  if not recorded:
    return None, set(), f"no validator of {file_path} asked for its own document to be fixed"

  # every other validation section of the class goes; the ones that asked stay as the request
  class_cfg = _doc_class.class_for_file(settings, settings_root, file_path) or {}
  validation = (class_cfg.get(JobKey.EXPERTS) or {}).get(Bucket.VALIDATION) or {}
  return recorded, set(validation) - set(recorded), ""


def main(argv: list[str]) -> int:
  """
  Run the `send-back <file> [--repo] [--decision] [--to-source]` verb, handing a document back for fixing.

  The document is rewritten in place with its review cycle ended, and its line endings are kept. The verb makes
  no commit. With `--decision` no ticked item is needed: the result comes from the writer's verdict recorded for
  the report, `sufficient` closing the review as `sent-back` and `new-plan` as `sent-to-plan`. With `--to-source`
  no ticked item is needed either: the document goes back as sent to its source, to the validators that asked for
  their own documents to be fixed.

  Guarantees:
    - A refused send-back, exit code 2, and a missing file, exit code 1, leave the document byte-identical.
    - A successful send-back replaces the document atomically, so a reader never sees a partial write.
    - A successful send-back keeps the line endings the document had before it.
    - A successful send-back, with any flag or none, clears the writer's verdict and the source sections recorded
      for the document in the marker sidecar, so neither carries into the next cycle.
    - With `--to-source`, a successful send-back stamps `review_result: sent-to-source`, keeps every validation
      section of the document's class whose id the sidecar records as asking for its own document, removes every
      other one, and prints the kept ids under `sections`. A call that also carries `--decision` is refused.
    - The verb never commits.

  Notes:
    - Writes one JSON line `{"sent_back": <number of ticked items>}` to stdout on success, counting the items of the
      document and of its parts; with `--decision` or `--to-source` the line also carries `"result"`, the
      `review_result` value stamped, and the count is 0 when no item is ticked.
    - A successful send-back also takes the changed mark off the document's parts.
    - Writes one line naming the cause to stderr on a refusal or a missing file.
    - A relative `file` is resolved against the root of the checkout `--repo` names; an absolute `file` wins over it.

  Args:
    argv: Command-line arguments after the verb name: the document path, an optional `--repo` directory inside the
      repository (default: `$LAZY_REPO_ROOT`, then the working directory) and the optional `--decision` and
      `--to-source` flags.

  Returns:
    0 on success; 1 when the file does not exist; 2 when the frontmatter of the document or of a part does not
    parse, the document is not under review, `--decision` and `--to-source` are both given, no send-back item is
    ticked and neither flag is
    given, or, with `--decision`, the review settings cannot be read, the document is not of a report class, no
    known writer verdict is recorded, or the marker sidecar cannot be read, or, with `--to-source`, the review
    settings or the marker sidecar cannot be read or no validator asked for its own document to be fixed.

  Raises:
    SystemExit: If the arguments are invalid.
    UnicodeDecodeError: If the document or a part is not valid UTF-8.
    OSError: If the document or a part cannot be read or written, or the marker sidecar cannot be rewritten.
  """

  # Domain(review.lifecycle):
  # # Ending a review cycle by sending back
  # When the operator ticks at least one send-back item, the review cycle ends without approval: its
  # gestures and control state go, and the document gets the sent-back outcome that tells its producer
  # to fix the ticked problems. Everything the producer wrote, ticks included, stays. An approval
  # ticked at the same time is not taken: the operator approves again once the fixes are back under
  # review. A cycle also ends without approval when a validator found the document right and its own document
  # wrong: the document goes back to its producer as sent to its source, carrying only the sections of the
  # validators that asked for their own documents to be fixed, so the producer knows which documents change
  # first. A document not under review, with nothing ticked and neither a decision nor a source asked for, or
  # asked for a source no validator named, is refused and left untouched.

  # Contract:
  # A refused call, exit code 2, and a call for a missing file, exit code 1, leave the document byte-identical.

  # Contract:
  # A successful call replaces the document atomically: a reader sees either the old text or the new text,
  # never a partial write.

  # Contract:
  # A successful call keeps the line endings the document had before it.

  # Contract:
  # A successful call, with any flag or none, clears the writer's verdict and the source sections recorded for the
  # document in the marker sidecar, so neither carries into the next review cycle.

  # Contract:
  # With `--to-source` a successful call stamps `review_result: sent-to-source`, keeps every validation section of
  # the document's class whose id the sidecar records as asking for its own document, removes every other one, and
  # prints the kept ids under `sections`. A call that also carries `--decision` is refused.

  # Contract:
  # The verb never commits; the caller owns the commit that carries the change.

  # parse the verb's arguments
  ap = argparse.ArgumentParser(prog = _VERB)
  # waiver: argparse CLI signature, not a domain key
  ap.add_argument("file")
  # waiver: argparse CLI signature, not a domain key
  ap.add_argument("--repo", default = None)
  # waiver: argparse CLI signature, not a domain key
  ap.add_argument("--decision", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  ap.add_argument("--to-source", action = "store_true")
  args = ap.parse_args(argv)

  # resolve the file against the root of the checkout `--repo`, `$LAZY_REPO_ROOT` or the cwd sits in; an absolute
  # file argument wins over that root
  file_path = (_review_locator.query_repo_root(args.repo) / args.file).resolve()

  # guard: only an existing file can be handed back
  if not file_path.is_file():
    sys.stderr.write(f"file not found: {file_path}\n")
    return EXIT_MISSING_FILE

  # read the document once, in LF form, so its own line endings come back on write
  lf_text, ending = _atomic_io.to_lf(_atomic_io.read_text(file_path))

  # guard: a document whose frontmatter does not parse has no review state to end
  try:
    meta, body = _fm.parse(lf_text)
  except ParseError as error:
    return _refuse(f"frontmatter does not parse in {file_path}: {error}")

  # guard: only a document under review has a cycle to end
  if meta.get(ReviewKey.ACTIVE, "").strip().lower() != _YAML_TRUE:
    return _refuse(f"{file_path} is not under review")

  # guard: a send-back takes its result from one source only
  if args.decision and args.to_source:
    return _refuse(_EXCLUSIVE_FLAGS_REASON)

  # the source flag closes to the validators' own documents and needs no ticked item
  kept: list[str] | None = None
  dropped: set[str] = set()
  result: str = ResultValue.SENT_BACK
  if args.to_source:
    kept, dropped, cause = _source_sections(_finalize.query_repo_root_for(file_path), file_path)
    # guard: a document no validator sent to its source is left untouched
    if kept is None:
      return _refuse(cause)
    result = ResultValue.SENT_TO_SOURCE

  # the decision flag takes the result from the writer's verdict and needs no ticked item
  if args.decision:
    decided, cause = _decision_result(_finalize.query_repo_root_for(file_path), file_path)
    # guard: a document with no usable verdict is left untouched
    if decided is None:
      return _refuse(cause)
    result = decided

  # count the operator's ticked send-back items; the count is reported on success
  try:
    ticked = count_ticked(file_path, body)
  except ParseError as error:
    return _refuse(f"frontmatter does not parse in a part of {file_path}: {error}")

  # guard: without a ticked item, `--decision` or `--to-source` the operator handed nothing back
  if not ticked and not args.decision and not args.to_source:
    return _refuse(f"no send-back item is ticked in {file_path}")

  # end the cycle in the working tree, the validation sections that did not ask for their own document dropped;
  # the coordinator's own commit carries it
  closed = send_back_text(lf_text, result = result)
  if dropped:
    closed_body = _fm.parse(closed)[1]
    closed = closed[: len(closed) - len(closed_body)] + _body.strip_sections_by_id(closed_body, dropped)
  _atomic_io.write_text_atomic(file_path, _atomic_io.restore_ending(closed, ending))

  # no part is a changed one once the review is over
  _review_parts.unmark_parts(file_path)

  # the cycle just closed, so the verdicts it recorded belong to no later cycle
  _job_markers.clear_cycle_verdicts(_finalize.query_repo_root_for(file_path), file_path)
  answer: dict[str, int | str | list[str]] = { SENT_BACK_KEY: ticked }
  if args.decision or kept is not None:
    answer[RESULT_KEY] = result
  if kept is not None:
    answer[SECTIONS_KEY] = kept
  print(json.dumps(answer))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
