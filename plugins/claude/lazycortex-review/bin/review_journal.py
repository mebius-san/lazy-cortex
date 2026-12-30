"""
The two journals the review keeps in a document.

`# Review log` holds one line per round and lives while the review runs. `# History` holds only what was turned down
or taken out of the document; it outlives the review, and the next writer and validator read it. A log line that
records a refusal or a removal carries a mark, and the approval moves exactly the marked lines into the history.
"""
from __future__ import annotations

from typing import NamedTuple

import argparse
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Collection, Sequence


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import atomic_io as _atomic_io  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import git_ops as _git_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# waiver: `import parser` is the local sibling parser.py, not the removed stdlib `parser` module
import parser as _parser  # noqa: E402  # pylint: disable=import-error,wrong-import-position,deprecated-module
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_language as _language  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_locator as _review_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_spec_doc as _spec_doc  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from errors import ParseError  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from keys import LangId, LockitKey, Tag  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from review_lockit import Lockit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from review_termination_hold import TerminationHold  # noqa: E402


# The headings the journals are written under; a journal is recognised by its tag, never by its heading.
LOG_HEADING = "# Review log"
HISTORY_HEADING = "# History"

# The mark of a log line that records something turned down or taken out.
KEPT_MARK = "⊘ "

# The file that keeps the history of a document split into parts, beside the document.
HISTORY_FILE = "history.md"

_BULLET = "- "
_DAY_RE = re.compile(r"^#### (\d{4}-\d{2}-\d{2})\s*$")
_LINE_RE = re.compile(r"[^\n]*\n|[^\n]+")
_COMMENT_EXPLAINER_RE = re.compile(r"^<!-- (.*) -->\s*$")
_ITALIC_LINE_RE = re.compile(r"^\*([^*].*)\*\s*$")

# The exit code of a refused call.
_EXIT_REFUSED = 2


# ----------------------------------------------------------------------------------------
class SectionName:
  """
  Names a journal goes by in reports.

  Attributes:
    LOG: The review log.
    HISTORY: The kept history.
  """

  # The review log.
  LOG = "log"
  # The kept history.
  HISTORY = "history"


# ----------------------------------------------------------------------------------------
class _CoreWire:
  """
  The core verb that places a journal line, as this module calls it (dev.plugin-boundaries § 1c).

  Attributes:
    VERB: The `lazycortex-core` subcommand.
    STDIN_FLAG: The flag that takes the note as JSON on standard input.
    TEXT: The field carrying the note, in the request and in the answer.
    LINE: The field carrying the line.
    DATE: The field carrying the line's day.
    HEADING: The field carrying the heading of the section.
  """

  # The `lazycortex-core` subcommand.
  VERB = "history-append"
  # The flag that takes the note as JSON on standard input.
  STDIN_FLAG = "--stdin"
  # The field carrying the note, in the request and in the answer.
  TEXT = "text"
  # The field carrying the line.
  LINE = "line"
  # The field carrying the line's day.
  DATE = "date"
  # The field carrying the heading of the section.
  HEADING = "heading"


# ----------------------------------------------------------------------------------------
class JournalEntry(NamedTuple):
  """
  Entry of an old journal nobody has sorted.

  Attributes:
    number: The entry's number, counted from 1 across both journals in document order.
    section: The journal that holds the entry, `log` or `history`.
    date: The day the entry stands under, `YYYY-MM-DD`; empty when it stands under none.
    text: The entry on one line, without its bullet.
  """

  number: int
  section: str
  date: str
  text: str


# ----------------------------------------------------------------------------------------
class SettledRecord(NamedTuple):
  """
  A document with its review log closed, and the separate history file when it has one.

  Attributes:
    text: The document's text without its review log.
    history_path: The history file to write, or `None` when the history stays in the document or nothing changed.
    history_text: The history file's new text, or `None` with no file to write.
  """

  text: str
  history_path: Path | None = None
  history_text: str | None = None


# ----------------------------------------------------------------------------------------
class _Span(NamedTuple):
  """
  Place of one journal in a document's text.

  Attributes:
    start: Offset of the section's heading.
    end: Offset just past the section.
    is_log: Whether the section is the review log.
  """

  start: int
  end: int
  is_log: bool


# ----------------------------------------------------------------------------------------
class _Bullet(NamedTuple):
  """
  Entry of a journal, by its lines within the section.

  Attributes:
    first: Index of the entry's first line.
    last: Index just past its last line.
    date: The day the entry stands under; empty when it stands under none.
    text: The entry on one line, without the bullet sign.
    is_bullet: Whether the entry opens with a bullet sign; false for text that stands before any bullet.
  """

  first: int
  last: int
  date: str
  text: str
  is_bullet: bool


def _split_front(text: str) -> tuple[str, str]:
  """
  Split a document into its frontmatter block and its body.

  Args:
    text: The full document text.

  Returns:
    The frontmatter block with its fences, empty when there is none or it does not parse, and the rest.
  """
  # a broken block is no reason to lose the journals: the text is then read whole
  try:
    body = _fm.parse(text)[1]
  except ParseError:
    return "", text
  return text[: len(text) - len(body)], body


def _find_all_spans(body: str) -> list[_Span]:
  """
  Find the journals of a document.

  Args:
    body: The document's body.

  Returns:
    The place of each journal in the body, in document order.
  """
  headings = _parser.find_all_h1_headings(body)
  spans: list[_Span] = []
  for index, ( start, end, _title ) in enumerate(headings):
    stop = headings[index + 1][0] if index + 1 < len(headings) else len(body)
    content = body[end:stop]
    if _parser.is_journal_section(content):
      spans.append(_Span(start, stop, _parser.is_log_section(content)))
  return spans


def _read_bullets(lines: Sequence[str]) -> list[_Bullet]:
  """
  Read the entries of a journal.

  Args:
    lines: The section's lines, heading included.

  Returns:
    The entries in order. Everything below a bullet, up to the next bullet or day heading, belongs to it. Text that
    stands before any bullet is an entry of its own, so no line of the journal goes unseen. A heading that names no
    day is such text too. A bullet without words is no entry, and a bullet or a day heading inside a code fence is
    literal text and opens nothing.
  """
  # a fenced line is literal text, whatever it looks like
  fenced = [ chunk.fenced for chunk in _parser.split_fenced("".join(lines)) for _ in _LINE_RE.findall(chunk.text) ]
  bullets: list[_Bullet] = []
  date = ""

  # the heading, the tag and the explainer are the journal's own lines, never an entry
  index = _find_tag_line(lines) + 1 + _read_explainer(lines)[0]
  while index < len(lines):
    line = lines[index].rstrip()

    # a day heading dates every entry below it; a blank line and a bullet without words open nothing
    day = None if fenced[index] else _DAY_RE.match(line)
    if day is not None or not line or ( not fenced[index] and line.strip() == _BULLET.strip() ):
      date = day.group(1) if day is not None else date
      index += 1
      continue

    # the entry runs to the next bullet or day; the blank lines after it are not its own
    stop = index + 1
    while stop < len(lines) and (
        fenced[stop] or not ( lines[stop].startswith(_BULLET) or _DAY_RE.match(lines[stop]) )):
      stop += 1
    last = max(row for row in range(index, stop) if lines[row].strip()) + 1
    words = " ".join(piece.strip() for piece in lines[index:last] if piece.strip())
    bullets.append(_Bullet(
        index, last, date, words.removeprefix(_BULLET).strip(), not fenced[index] and line.startswith(_BULLET)))
    index = stop
  return bullets


def _first_sentence(text: str) -> str:
  """
  Return the first sentence of a text without its closing period.

  Args:
    text: The text to cut.

  Returns:
    The text up to its first sentence break.
  """
  return text.split(". ", 1)[0].strip().rstrip(".")


def _is_legacy_wording(text: str) -> bool:
  """
  Tell whether an explainer opens as the old journals' explainer does.

  Args:
    text: The explainer without its comment or italic signs.

  Returns:
    True when its first sentence is that of the old explainer in any shipped language.
  """
  return _first_sentence(text) in {
      _first_sentence(Lockit.text(LockitKey.HISTORY_EXPLAINER_LEGACY, lang)) for lang in LangId
  }


def _find_tag_line(lines: Sequence[str]) -> int:
  """
  Find the tag line of a journal.

  Args:
    lines: The section's lines, heading included.

  Returns:
    The index of the first line with content below the heading.
  """
  return next(index for index in range(1, len(lines)) if lines[index].strip())


def _read_explainer(lines: Sequence[str]) -> tuple[bool, bool]:
  """
  Read what stands on the line under a journal's tag.

  Args:
    lines: The section's lines, heading included.

  Returns:
    Whether the line is an explainer at all, and whether it is one of an old journal.
  """
  below = _find_tag_line(lines) + 1

  # guard: a section that ends with its tag has no explainer
  if below >= len(lines):
    return False, False

  # an italic line is an explainer only in the old wording; any other one is somebody's note
  if (italic := _ITALIC_LINE_RE.match(lines[below].rstrip())) is not None:
    is_legacy = _is_legacy_wording(italic.group(1))
    return is_legacy, is_legacy
  comment = _COMMENT_EXPLAINER_RE.match(lines[below].rstrip())
  return comment is not None, comment is not None and _is_legacy_wording(comment.group(1))


def _is_unsorted(section: str) -> bool:
  """
  Tell whether a journal is an old one whose lines nobody has sorted.

  Args:
    section: The section's text, heading included.

  Returns:
    True when a bullet carries no mark and the explainer is missing or is an old journal's.
  """

  # Domain(review.lifecycle):
  # # An old journal is told by its explainer
  # Journals written before refusals and removals were marked mix them with the record of every round, and only a
  # reader can tell them apart. Such a journal is recognised by the line under its tag: the explainer of the old
  # journals, or none at all. A journal whose explainer is the current one was kept or sorted under the present
  # rules. An empty journal has nothing to sort, and neither has one whose every line is marked.

  lines = _LINE_RE.findall(section)
  has_explainer, is_legacy = _read_explainer(lines)
  return ( not has_explainer or is_legacy ) and any(
      bullet.is_bullet and not bullet.text.startswith(KEPT_MARK) for bullet in _read_bullets(lines))


def _put_explainer(section: str, lang: str, *, is_log: bool) -> str:
  """
  Put the current explainer under a journal's tag, replacing the one there.

  Args:
    section: The section's text, heading included.
    lang: The language of the explainer.
    is_log: Whether the section is the review log.

  Returns:
    The section with exactly one explainer under its tag; every other line stays as it was.
  """
  lines = _LINE_RE.findall(section)
  at = _find_tag_line(lines) + 1
  newline = "\r\n" if lines[0].endswith("\r\n") else "\n"
  key = LockitKey.LOG_EXPLAINER if is_log else LockitKey.HISTORY_EXPLAINER
  explainer = f"<!-- {Lockit.text(key, lang)} -->"

  # an explainer already there is replaced in place, with its own line ending
  if _read_explainer(lines)[0]:
    lines[at] = explainer + lines[at][len(lines[at].rstrip("\r\n")):]
    return "".join(lines)

  # a tag that ends the text gets its line ending first
  if not lines[at - 1].endswith("\n"):
    lines[at - 1] += newline
  lines.insert(at, explainer + newline)
  return "".join(lines)


def _rename_to_log(section: str) -> str:
  """
  Turn a history section into the review log by its heading and tag alone.

  Args:
    section: The section's text, heading included.

  Returns:
    The section under the log's heading and tag; every other byte stays as it was.
  """
  lines = _LINE_RE.findall(section)
  for index, fresh in ( ( 0, LOG_HEADING ), ( _find_tag_line(lines), Tag.LOG ) ):
    lines[index] = fresh + lines[index][len(lines[index].rstrip("\r\n")):]
  return "".join(lines)


def _append_section(text: str, lang: str, *, is_log: bool, ending: str = "\n") -> str:
  """
  Append an empty journal to a text.

  Args:
    text: The text in LF line endings.
    lang: The language of the explainer.
    is_log: Whether to append the review log rather than the history.
    ending: The line ending of the document on disk, which the closing line of an open code fence takes.

  Returns:
    The text with the journal as its last section, set off by a blank line.
  """
  # an unclosed fence would swallow the new heading
  text = _parser.close_open_fence(text, ending)
  while text and not text.endswith("\n\n"):
    text += "\n"
  heading, tag = ( LOG_HEADING, Tag.LOG ) if is_log else ( HISTORY_HEADING, Tag.HISTORY )
  return text + _put_explainer(f"{heading}\n{tag}\n", lang, is_log = is_log)


def rename_old_history(text: str, lang: str) -> str | None:
  """
  Turn the history of a document under review into its review log, when it is an old journal.

  Guarantees:
    - Only the history's heading and tag lines change; a section with no lines also gets the log's explainer.
    - A document that already has a review log is never touched.

  Args:
    text: The full document text, in any line endings.
    lang: The language of the explainer an empty journal gets.

  Returns:
    The text with the section renamed; `None` when the document already has a log, has no history, or its history
    holds lines and is kept under the present rules.
  """

  # Contract:
  # Only the heading line and the tag line of the history change; a section with no lines ALSO gets the log's
  # explainer. Every other byte of the document stays as it was.

  # Contract:
  # A document that already has a review log is NEVER touched.

  # the journals are looked for below the frontmatter
  front, body = _split_front(text)
  spans = _find_all_spans(body)

  # guard: a document with a log, or without a history, has nothing to rename
  if not spans or any(span.is_log for span in spans):
    return None
  span = spans[0]
  section = body[span.start:span.end]
  lines = _LINE_RE.findall(section)
  is_empty = not any(bullet.is_bullet for bullet in _read_bullets(lines))

  # guard: a history kept under the present rules is no log of rounds
  if not is_empty and not _is_unsorted(section):
    return None

  # the lines stay as they are; only an empty journal is new enough to take the current explainer
  renamed = _rename_to_log(section)
  if is_empty:
    renamed = _put_explainer(renamed, lang, is_log = True)
  return front + body[: span.start] + renamed + body[span.end:]


def open_log(text: str, lang: str, *, is_resumed: bool, ending: str = "\n") -> str:
  """
  Give a document its review log and bring the explainers of its journals up to date.

  Guarantees:
    - An old journal nobody has sorted keeps its explainer.
    - Nothing outside the journals is rewritten or removed; only the blank lines and an open fence's closing line
      that set off a new log are added there.
    - A second call on the returned text changes nothing.

  Args:
    text: The full document text in LF line endings.
    lang: The language of the explainers.
    is_resumed: Whether the document is in the middle of a review, whose old history is then its log.
    ending: The line ending of the document on disk, which the closing line of an open code fence takes.

  Returns:
    The text with a review log. An old journal nobody has sorted keeps its explainer, and every other byte outside
    the journals stays as it was.
  """

  # Contract:
  # An old journal nobody has sorted KEEPS its explainer, so it is still recognised as unsorted afterwards.

  # Contract:
  # Nothing outside the journals is rewritten or removed. The only additions there are the blank lines and the
  # closing line of an unclosed code fence that set off a newly appended log.

  # Contract:
  # A second call on the returned text changes nothing.

  # the journal of a review that began before the log existed is that review's log
  if is_resumed:
    text = rename_old_history(text, lang) or text
  front, body = _split_front(text)
  if not any(span.is_log for span in _find_all_spans(body)):
    body = _append_section(body, lang, is_log = True, ending = ending)

  # the explainer of an old journal is what tells it is unsorted, so it stays until somebody sorts it
  for span in reversed(_find_all_spans(body)):
    section = body[span.start:span.end]
    if not _is_unsorted(section):
      body = body[: span.start] + _put_explainer(section, lang, is_log = span.is_log) + body[span.end:]
  return front + body


def find_log_heading(text: str) -> str | None:
  """
  Return the heading a document's review log stands under.

  Args:
    text: The full document text.

  Returns:
    The heading line, `# Review log` unless somebody renamed it; `None` when the document has no log.
  """
  body = _split_front(text)[1]
  return next(( body[span.start:span.end].splitlines()[0].rstrip() for span in _find_all_spans(body)
                if span.is_log ), None)


def has_log(text: str) -> bool:
  """
  Tell whether a document carries its review log.

  Args:
    text: The full document text.

  Returns:
    True when a section of the document is the review log.
  """
  return any(span.is_log for span in _find_all_spans(_split_front(text)[1]))


def has_log_line(text: str) -> bool:
  """
  Tell whether a document's review log holds at least one line.

  Args:
    text: The full document text.

  Returns:
    True when the log exists and records something.
  """
  body = _split_front(text)[1]
  return any(
      bullet.is_bullet for span in _find_all_spans(body) if span.is_log
      for bullet in _read_bullets(_LINE_RE.findall(body[span.start:span.end])))


def find_all_unsorted(text: str) -> list[JournalEntry]:
  """
  List the lines of a document's old journals that somebody has to sort.

  Args:
    text: The full document text.

  Returns:
    The lines without the mark, of the journals nobody has sorted, numbered from 1; empty when nothing is owed.
  """
  body = _split_front(text)[1]
  found: list[JournalEntry] = []
  for span in _find_all_spans(body):
    section = body[span.start:span.end]

    # guard: a journal kept under the present rules owes nothing
    if not _is_unsorted(section):
      continue
    name = SectionName.LOG if span.is_log else SectionName.HISTORY
    for bullet in _read_bullets(_LINE_RE.findall(section)):
      if not bullet.text.startswith(KEPT_MARK):
        found.append(JournalEntry(len(found) + 1, name, bullet.date, bullet.text))
  return found


def sort_journal(text: str, keep: Collection[int], lang: str) -> str:
  """
  Sort a document's old journals: keep the lines named and settle the rest.

  Guarantees:
    - No line of the review log is ever deleted.
    - A number `find_all_unsorted` does not list is refused, and nothing is sorted.

  Args:
    text: The full document text in LF line endings.
    keep: The numbers of the refusals and removals among the lines `find_all_unsorted` lists.
    lang: The language of the explainers the sorted journals get.

  Returns:
    The text with the journals sorted. The history loses every listed line not kept, the days left empty, and the
    whole section when nothing is left; the log keeps every line and marks the kept ones.

  Raises:
    ValueError: When nothing is to be sorted, or a number names no listed line.
  """

  # Contract:
  # Sorting NEVER deletes a line of the review log.

  # Contract:
  # A number to keep that is not among the lines `find_all_unsorted` lists is refused with `ValueError`, and nothing
  # is sorted.

  # the numbers refer to the lines listed from this same text
  listed = find_all_unsorted(text)

  # guard: a call that sorts nothing, or names a line that is not there, was made on another state of the document
  if not listed:
    raise ValueError("no old journal to sort")
  if unknown := sorted(set(keep) - { entry.number for entry in listed }):
    raise ValueError(f"no such line: {', '.join(str(number) for number in unknown)}")

  # Domain(review.lifecycle):
  # # Sorting an old journal
  # An old journal is sorted once, by somebody who read its lines and named those that record a refusal or a removal.
  # In the history of an approved document only those lines stay, and the days left without lines go; a history with
  # none of them goes whole. In the log of a review still running every line stays until the approval, and the
  # refusals and removals only get the mark that moves them into the history then.

  # the numbers run in document order, so each journal takes its own share of them
  front, body = _split_front(text)
  number = 0
  pieces: list[str] = []
  cursor = 0
  for span in _find_all_spans(body):
    section = body[span.start:span.end]
    pieces.append(body[cursor:span.start])
    cursor = span.end

    # guard: a journal kept under the present rules stays as it is
    if not _is_unsorted(section):
      pieces.append(section)
      continue
    lines = _LINE_RE.findall(section)
    dropped: set[int] = set()
    is_any_left = False
    for bullet in _read_bullets(lines):
      is_kept = bullet.text.startswith(KEPT_MARK)
      if not is_kept:
        number += 1
        is_kept = number in keep

        # the mark goes onto a line of its own above text that is no bullet, so a code fence there still opens
        if is_kept and span.is_log:
          if bullet.is_bullet:
            lines[bullet.first] = _BULLET + KEPT_MARK + lines[bullet.first].removeprefix(_BULLET).lstrip()
          else:
            lines[bullet.first] = f"{_BULLET}{KEPT_MARK.rstrip()}\n{lines[bullet.first]}"
      if is_kept or span.is_log:
        is_any_left = True
      else:
        dropped.update(range(bullet.first, bullet.last))

    # a history with nothing kept goes whole; any other journal is now kept under the present rules
    if is_any_left:
      kept = "".join(lines) if span.is_log else _drop_lines(lines, dropped)
      pieces.append(_put_explainer(kept, lang, is_log = span.is_log))
  return front + "".join([ *pieces, body[cursor:] ])


def _drop_lines(lines: Sequence[str], dropped: Collection[int]) -> str:
  """
  Drop lines of a journal together with the days they leave empty.

  Args:
    lines: The section's lines, heading included.
    dropped: The indices of the lines to drop.

  Returns:
    The section's text without them.
  """
  days = [ index for index, line in enumerate(lines) if _DAY_RE.match(line) ]
  gone = set(dropped)

  # a day goes with everything under it when only blank lines would stay there
  for index, stop in zip(days, [ *days[1:], len(lines) ], strict = True):
    if not any(lines[row].strip() for row in range(index + 1, stop) if row not in gone):
      gone.update(range(index, stop))
  return "".join(line for index, line in enumerate(lines) if index not in gone)


def find_history_file(doc: Path) -> Path | None:
  """
  Name the separate file that keeps a document's history.

  Args:
    doc: The document.

  Returns:
    `history.md` beside the document when the document is the note of its own folder and is split into parts or
    already has that file; `None` when the history stays in the document, as it always does in a document that is
    itself named `history.md`.
  """

  # Domain(review.lifecycle):
  # # Where the history lies
  # A document of one file keeps its history at its own end. A document split into parts keeps it in a file of its
  # own beside the main one, a single history for all the parts, so the part everybody has to read does not grow
  # with every review. Once a document has such a file, it stays the place of its history.

  # guard: only a document with a folder of its own keeps files beside it, and never one that would be itself, which
  # a file system blind to letter case also makes of `History.md`
  if doc.stem != doc.parent.name or doc.name.casefold() == HISTORY_FILE:
    return None
  place = doc.with_name(HISTORY_FILE)
  return place if place.is_file() or _spec_doc.has_parts(doc) else None


def settle(repo: Path, doc: Path, text: str) -> SettledRecord:
  """
  Close a document's review log: move its marked lines into the history and drop the rest.

  A document that keeps its history in a separate file has the history it still carries moved there too. Writes
  nothing; the caller writes the texts it gets back.

  Guarantees:
    - Writes no file.
    - Of the review log, only the lines marked with `⊘` reach the history.
    - Every moved line stands in the history under its own day, and only once.
    - Settling the returned texts again changes nothing.

  Args:
    repo: The repository root.
    doc: The document.
    text: The document's full text in LF line endings.

  Returns:
    The document's text without its log, and the separate history file to write when the history lies there. A
    document with no log to close and no history to move comes back unchanged.

  Raises:
    RuntimeError: When the core CLI cannot be found or refuses a line, or the document's language cannot be resolved.
    OSError: When the separate history file cannot be read.
    WorkerTerminated: When the runtime asked the worker to stop.
  """

  # Contract:
  # The call MUST NOT write any file; the caller writes the texts it gets back.

  # Contract:
  # Of the review log, ONLY the lines marked with `⊘` reach the history.

  # Contract:
  # Every line the call moves into the history stands there under its own day, and only once.

  # Contract:
  # Settling the returned texts again changes nothing.

  # the journals are looked for below the frontmatter
  front, body = _split_front(text)
  spans = _find_all_spans(body)

  # a document split into parts keeps its history in a file of its own
  history_file = find_history_file(doc)

  # guard: with no log to close and no history to move to its own file, the document was settled already
  if not any(span.is_log or history_file is not None for span in spans):
    return SettledRecord(text)

  # Domain(review.lifecycle):
  # # What outlives an approved review
  # The approval ends the review log together with the rest of the review's marks. The lines that record what was
  # turned down or taken out go into the document's history under the days they were written on, because the next
  # writer and validator must not bring such a thing back unknowingly. Everything else the log recorded stays only
  # in the repository's past.

  # the marked lines of the log are what stays; a history that moves to its own file takes its old lines along
  kept: list[tuple[str, str]] = []
  for span in spans:
    for bullet in _read_bullets(_LINE_RE.findall(body[span.start:span.end])):
      if span.is_log and bullet.text.startswith(KEPT_MARK):
        kept.append(( bullet.date, bullet.text[len(KEPT_MARK):].strip() ))
      elif not span.is_log and history_file is not None:
        kept.append(( bullet.date, bullet.text ))

  # a mark with no words after it records nothing
  kept = [ ( date, line ) for date, line in kept if line ]

  # the log goes, and so does a history that lies in its own file
  for span in reversed(spans):
    if span.is_log or history_file is not None:
      body = body[: span.start] + body[span.end:]
  body = body.rstrip("\n") + "\n"

  # guard: with nothing to keep, no history is touched or created
  if not kept:
    return SettledRecord(front + body)
  lang = _language.resolve_language(doc)
  if history_file is None:
    return SettledRecord(front + _add_lines(repo, body, kept, lang))
  current = _atomic_io.read_text(history_file) if history_file.is_file() else ""
  lf_text, ending = _atomic_io.to_lf(current)
  return SettledRecord(
      front + body, history_file, _atomic_io.restore_ending(_add_lines(repo, lf_text, kept, lang), ending))


def _add_lines(repo: Path, text: str, entries: Sequence[tuple[str, str]], lang: str) -> str:
  """
  Add lines to the history section of a text, creating the section when it is missing.

  Args:
    repo: The repository root.
    text: The text in LF line endings.
    entries: The lines to add, each paired with its day.
    lang: The language of the explainer of a new section.

  Returns:
    The text with every line in its history once; a line already there under the same day is not repeated.

  Raises:
    RuntimeError: When the core CLI cannot be found, or refuses a line.
    WorkerTerminated: When the runtime asked the worker to stop.
  """
  if not any(not span.is_log for span in _find_all_spans(text)):
    text = _append_section(text, lang, is_log = False)

  # core finds a section by its heading, so it is given this section alone: the author may have a namesake of it
  span = next(span for span in _find_all_spans(text) if not span.is_log)
  section = text[span.start:span.end]
  gap = section[len(section.rstrip("\n")):] or "\n"
  known = { ( bullet.date, bullet.text ) for bullet in _read_bullets(_LINE_RE.findall(section)) }
  cli = _git_ops.require_core_cli(repo)
  today = datetime.now(UTC).date().isoformat()

  # the shape of the section is core's to keep, so each line goes through its verb
  for given, line in entries:
    # a line that stood under no day goes under today's
    date = given or today

    # guard: a line already there, or repeated among the new ones, is not added again
    if ( date, line ) in known:
      continue
    known.add(( date, line ))
    request = { _CoreWire.TEXT: section, _CoreWire.LINE: line, _CoreWire.DATE: date,
                _CoreWire.HEADING: section.splitlines()[0].rstrip() }

    # a stop asked for meanwhile waits for the verb
    with TerminationHold.hold():
      proc = subprocess.run(
          [ sys.executable, str(cli), _CoreWire.VERB, _CoreWire.STDIN_FLAG ], input = json.dumps(request),
          cwd = str(repo), capture_output = True, text = True, check = False, encoding = "utf-8",
          # waiver: stdlib decode-error mode, not a domain constant
          errors = "replace",
      )

    # guard: a refused line would be lost, so the whole settling stops
    if proc.returncode != 0:
      raise RuntimeError(f"{_CoreWire.VERB} refused: {proc.stderr.strip() or proc.stdout.strip()}")
    section = json.loads(proc.stdout)[_CoreWire.TEXT]

  # the verb ends the section with one newline; the blank lines before the next section are put back
  return text[: span.start] + section.rstrip("\n") + gap + text[span.end:]


def main(argv: list[str]) -> int:
  """
  Run the `sort-journal` verb: sort a document's old journals in place.

  Args:
    argv: Command-line arguments after the verb: the document, an optional `--repo`, and either `--keep <number>`,
      once per line to keep, or `--keep-none`.

  Returns:
    0 on success, with the counts of kept and other lines on stdout as JSON; 2 when the document is missing, no
    choice or both choices are given, a number names no listed line, there is nothing to sort, or the document's
    language cannot be resolved. A refused call leaves the document as it was, and the verb never commits.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-review sort-journal")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("file")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--repo", default = None)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--keep", action = "append", type = int, default = None)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--keep-none", action = "store_true")
  args = parser.parse_args(argv)
  file_path = ( _review_locator.query_repo_root(args.repo) / args.file ).resolve()

  # guard: a missing document cannot be sorted
  if not file_path.is_file():
    sys.stderr.write(f"file not found: {file_path}\n")
    return _EXIT_REFUSED

  # guard: the choice is made out loud, one way or the other
  if bool(args.keep) == args.keep_none:
    # waiver: one-shot CLI error string, not a domain key
    sys.stderr.write("give either --keep <number> or --keep-none\n")
    return _EXIT_REFUSED

  # the document is rewritten once, in its own line endings
  lf_text, ending = _atomic_io.to_lf(_atomic_io.read_text(file_path))
  listed = len(find_all_unsorted(lf_text))
  keep = set(args.keep or ())
  try:
    updated = sort_journal(lf_text, keep, _language.resolve_language(file_path))
  except ( ValueError, RuntimeError ) as error:
    sys.stderr.write(f"sort-journal refused: {error}\n")
    return _EXIT_REFUSED
  _atomic_io.write_text_atomic(file_path, _atomic_io.restore_ending(updated, ending))
  # waiver: the verb's own wire-shape keys, printed for the coordinator to read
  print(json.dumps({ "kept": len(keep), "other": listed - len(keep) }))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
