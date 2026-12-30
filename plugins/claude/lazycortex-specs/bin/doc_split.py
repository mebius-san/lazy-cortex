"""
Logic behind the `lazycortex-specs split-document` verb: sections of a large document move into parts, every link to
them follows, and the split is committed as one step.

The text itself never changes. A document that is still a lone file takes its own folder first.
"""
from __future__ import annotations

from typing import NamedTuple

import argparse
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from urllib.parse import quote, unquote

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import attachment_folders  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import coordinator_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_folder_commit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_folders  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_size  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from catalog_move import FOREIGN_TARGET_RE  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_doc_types import DocSplit  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import AttachmentKey, StageKey  # noqa: E402


_MD_SUFFIX = ".md"
_HIDDEN_PREFIX = "."
_SEP = "/"
_ANCHOR = "#"
_PERCENT = "%"
_FENCE = "---"

# Bot identity of the commits that split a document.
_AUTHOR_NAME = "lazy-spec.document-split"
AUTHOR_EMAIL = "lazy-spec.document-split@bot.invalid"

# waiver: one-off commit subject -- the trailer keeps the git watches asleep, since a split changes no content
_SUBJECT = "{author}: split {name} into parts\n\nLazy-Watch: skip"

# The fields of a split plan.
_PLAN_PARTS = "parts"
_PLAN_NAME = "name"
_PLAN_SUMMARY = "summary"
_PLAN_SECTIONS = "sections"

# The section of the note that lists the parts.
_PARTS_TITLE = "Parts"
_PARTS_HEADING = f"# {_PARTS_TITLE}"

# The named groups of the two patterns below.
_GROUP_MARKS = "marks"
_GROUP_TITLE = "title"
_GROUP_OPEN = "open"
_GROUP_FILE = "file"
_GROUP_ANCHOR = "anchor"

# A heading with its marks and its text, closing marks left out.
_HEADING_RE = re.compile(r"(?P<marks>#{1,6})[ \t]+(?P<title>.*?)(?:[ \t]+#+)?[ \t]*")

# The first line of a section that belongs to a plugin and never moves.
_PROTECTED_RE = re.compile(r"#protected/\S+")

# A part's name: the stem of its file, spelled so that any link can carry it as it is.
_NAME_RE = re.compile(r"\w[\w-]*")

# A wikilink's opening, its file, and its anchor; either of the two last may be empty.
_WIKILINK_RE = re.compile(r"(?P<open>\[\[)(?P<file>[^\[\]|#\\\n]*)(?P<anchor>#[^\[\]|\\\n]*)?")

# What a heading's anchor leaves out of its text, and the mark that opens a block anchor.
_SLUG_DROP_RE = re.compile(r"[^\w\- ]")
_BLOCK_MARK = "^"

# The definition of a reference link or a footnote, a bracketed label anywhere, and what indents a footnote's text.
_GROUP_LABEL = "label"
_DEFINITION_RE = re.compile(r"[ ]{0,3}\[(?P<label>[^\[\]]+)\]:")
_LABEL_RE = re.compile(r"\[(?P<label>[^\[\]]+)\]")
_INDENTS = ( "    ", "\t" )

# The frontmatter key a part takes from the document beside its stage, and the prefix of the stage's mirror tag.
_APPROVED_AT = "spec_approved_at"
_STAGE_TAG_PREFIX = "spec/"

# Result keys
_OUT_NOTE = "note"
_OUT_PARTS = "parts"
_OUT_RELINKED = "relinked"
_OUT_MOVED_FILES = "moved_files"
_OUT_REASON = "reason"

_EXIT_OK = 0
_EXIT_REFUSED = 1
_EXIT_FAILED = 2


# ----------------------------------------------------------------------------------------
class SplitError(Exception):
  """
  Refusal to split a document.

  The message says why and names what is concerned; nothing was written.
  """


# ----------------------------------------------------------------------------------------
class SplitHeldError(SplitError):
  """
  Raised when a document cannot be split now but may be split later as asked.
  """


# ----------------------------------------------------------------------------------------
class _PartPlan(NamedTuple):
  """
  One entry of a split plan.

  Attributes:
    name: The part's file stem.
    summary: The one line that tells what the part is about.
    sections: The heading path of each section it takes.
  """

  # The part's file stem.
  name: str
  # The one line that tells what the part is about.
  summary: str
  # The heading path of each section it takes.
  sections: list[tuple[str, ...]]


# ----------------------------------------------------------------------------------------
class _Heading(NamedTuple):
  """
  One heading of a document with the section it opens.

  Attributes:
    path: The heading texts from the first level down to this one.
    starts: The first line of each section on that path.
    start: The heading's own line.
    end: The line after the section's last one.
    slug: The anchor a markdown link names the heading by.
  """

  # The heading texts from the first level down to this one.
  path: tuple[str, ...]
  # The first line of each section on that path.
  starts: tuple[int, ...]
  # The heading's own line.
  start: int
  # The line after the section's last one.
  end: int
  # The anchor a markdown link names the heading by.
  slug: str


def _fold_label(label: str) -> str:
  """
  Spell the label of a reference the way labels are compared.

  Args:
    label: The label.

  Returns:
    The label in lower case with single blanks.
  """
  return " ".join(label.split()).casefold()


# ----------------------------------------------------------------------------------------
class _Outline:
  """
  Headings of a document's body and the parts its sections go to.

  Attributes:
    lines: The lines of the body, with their line endings.
  """

  def __init__(self, body: str) -> None:
    """
    Read the headings of a body.

    Args:
      body: The document's text below its frontmatter.
    """
    self.lines = spec_frontmatter.split_lines(body, keepends = True)
    self._bare = [ line.rstrip("\r\n") for line in self.lines ]
    self._fenced = spec_frontmatter.fenced_lines(self._bare)
    self._headings = self._read_headings()

    # the lines each part takes, by the part's name
    self._taken: dict[str, list[tuple[int, int]]] = {}

    # what the reference links and the footnotes of the text are defined by
    self._definitions = self._read_definitions()

  def take(self, parts: list[_PartPlan]) -> None:
    """
    Hand the sections of a plan to its parts.

    Args:
      parts: The plan's entries.

    Raises:
      SplitError: When a section is not in the document, is the note's list of parts, belongs to a plugin, or shares
        a line with a section already taken.
    """
    taken: list[tuple[int, int, str]] = []
    for part in parts:
      for path in part.sections:
        start, end = self._find_movable(path)
        label = f"section {_SEP.join(path)!r} of part {part.name!r}"

        # guard: a line has one place after the split
        twice = next(( other for low, high, other in taken if start < high and low < end ), None)
        if twice is not None:
          raise SplitError(f"{label} is already taken: {twice}")
        taken.append(( start, end, label ))
        self._taken.setdefault(part.name, []).append(( start, end ))

    # a part holds its sections in the document's order, whatever the plan's order
    for spans in self._taken.values():
      spans.sort()

  def text_of(self, name: str) -> list[str]:
    """
    List the lines a part takes.

    Args:
      name: The part's name.

    Returns:
      Its sections' lines, sections apart by at least one blank line, then the definitions the part borrows from
      elsewhere in the document.
    """
    out: list[str] = []
    for start, end in self._taken[name]:
      if out and out[-1].strip():
        out.append("\n")
      out.extend(line if line.endswith("\n") else f"{line}\n" for line in self.lines[start:end])
    while out and not out[-1].strip():
      out.pop()

    # what the part's links and footnotes are defined by comes along when it stands elsewhere
    borrowed = [ self.lines[index] for index in sorted(self._find_borrowed(name)) ]
    if borrowed:
      out.extend(( "\n", *( line if line.endswith("\n") else f"{line}\n" for line in borrowed ) ))
    return out

  def kept(self) -> list[str]:
    """
    List the lines that stay in the note.

    Returns:
      The lines no part takes and the definitions they use, in the document's order.
    """
    borrowed = self._find_borrowed(None)
    return [ line for index, line in enumerate(self.lines) if self._part_at(index) is None or index in borrowed ]

  def _read_definitions(self) -> dict[str, range]:
    """
    Read the definitions of reference links and footnotes outside fenced blocks.

    Returns:
      The lines of each definition by its folded label; the first one of a label counts. A footnote takes its
      indented lines along, the blank ones between them included.
    """
    found: dict[str, range] = {}
    for index, bare in enumerate(self._bare):
      match = None if self._fenced[index] else _DEFINITION_RE.match(bare)

      # guard: the line defines nothing
      if match is None:
        continue
      end = index + 1
      label = _fold_label(match[_GROUP_LABEL])
      if label.startswith(_BLOCK_MARK):
        for later in range(index + 1, len(self._bare)):
          if self._bare[later].strip():
            if not self._bare[later].startswith(_INDENTS):
              break
            end = later + 1
      found.setdefault(label, range(index, end))
    return found

  def _find_borrowed(self, name: str | None) -> set[int]:
    """
    Find the lines of the definitions a file of the split uses although they go to another one.

    Args:
      name: The part's name, or None for the note.

    Returns:
      The numbers of those lines, those of the definitions they use in turn included.
    """

    # Domain(spec.links):
    # # A definition follows its links into every part
    # A reference link and a footnote mark work only in the file that holds their definition. When a split puts a
    # mark and its definition into different files, the file with the mark gets a copy of the definition. The
    # definition itself stays in its section, so a definition several files use stands in each of them.

    borrowed: set[int] = set()
    pending = [ index for index in range(len(self.lines)) if self._part_at(index) == name ]
    while pending:
      labels = self._read_labels(pending)
      pending = [ index for label in labels if (lines := self._definitions.get(label)) is not None
                  and self._part_at(lines.start) != name for index in lines if index not in borrowed ]
      borrowed.update(pending)
    return borrowed

  def _read_labels(self, places: list[int]) -> set[str]:
    """
    Read the bracketed labels of some lines outside code.

    Args:
      places: The numbers of the lines.

    Returns:
      The folded labels, whether or not anything defines them.
    """
    labels: set[str] = set()

    # each bracket pair may be a reference; the text stays as it is
    def _note(match: re.Match) -> str:
      labels.add(_fold_label(match[_GROUP_LABEL]))
      return match[0]
    for index in places:
      if not self._fenced[index]:
        attachment_folders.sub_prose(_LABEL_RE, _note, self._bare[index])
    return labels

  def find_place(self, anchor: str) -> tuple[str | None, str] | None:
    """
    Find where the target of an anchor lies after the split.

    Args:
      anchor: The anchor of a wikilink or a markdown link, without its leading `#`.

    Returns:
      The part's name, or None for the note, and the anchor that names the same place there; None when the document
      has no such place.
    """
    # a block anchor names the line that ends with the mark
    if anchor.startswith(_BLOCK_MARK):
      mark = f" {anchor.strip()}"
      line = next(( index for index, bare in enumerate(self._bare)
                    if not self._fenced[index] and f" {bare.strip()}".endswith(mark) ), None)
      return None if line is None else ( self._part_at(line), anchor )

    # guard: the anchor names no heading
    steps = anchor.split(_ANCHOR)
    found = self._find_heading([ _normalize(unquote(step)) for step in steps ])
    if found is None:
      return None
    part = self._part_at(found.start)

    # the number in the anchor of a repeated heading counts the ones before it in its own file
    base = _slug(found.path[-1])
    if len(steps) == 1 and found.slug != base and _slug(unquote(anchor)) == found.slug:
      count = sum(_slug(other.path[-1]) == base and self._part_at(other.start) == part
                  for other in self._headings if other.start < found.start)
      return part, f"{base}-{count}" if count else base

    # a heading above the section that stayed behind is no way to it in the new file
    above = [ start for start in found.starts[:-1] if self._part_at(start) == part ]
    return part, _ANCHOR.join(steps if len(steps) <= len(above) + 1 else steps[-len(above) - 1:])

  def _find_heading(self, steps: list[str]) -> _Heading | None:
    """
    Find the first heading an anchor names.

    Args:
      steps: The heading texts of the anchor, outer first, or one anchor slug.

    Returns:
      The first heading of that text below the named ones, else the first one of that text alone or of that slug;
      None when no heading matches.
    """
    slugs = [ _slug(step) for step in steps ]
    for heading in self._headings:
      own = iter([ _slug(title) for title in heading.path ])
      if slugs[-1] == _slug(heading.path[-1]) and all(slug in own for slug in slugs):
        return heading
    return next(( heading for heading in self._headings if slugs[-1] in ( _slug(heading.path[-1]), heading.slug ) ),
                None)

  def _find_movable(self, path: tuple[str, ...]) -> tuple[int, int]:
    """
    Find the lines of a section that may move.

    Args:
      path: The section's heading path from the first level down.

    Returns:
      The section's first line and the line after its last one.

    Raises:
      SplitError: When no section has that path, it lies in the note's list of parts, or it is, holds or lies in a
        section a plugin owns.
    """
    found = next(( heading for heading in self._headings if heading.path == path ), None)

    # guard: the plan names a section by its whole path
    if found is None:
      raise SplitError(f"the document has no section {_SEP.join(path)!r}")

    # guard: the list of parts belongs to the note
    if path[0] == _PARTS_TITLE:
      raise SplitError(f"section {_SEP.join(path)!r} is the note's list of parts")

    # guard: a plugin finds its section in the document itself
    if any(self._is_owned(start) for start in found.starts) or any(
        self._is_owned(heading.start) for heading in self._headings if found.start < heading.start < found.end):
      raise SplitError(f"section {_SEP.join(path)!r} belongs to a plugin, whole or in part")
    return found.start, found.end

  def _is_owned(self, start: int) -> bool:
    """
    Tell whether the section opened at a line belongs to a plugin.

    Args:
      start: The heading's line.

    Returns:
      True when the first text below the heading is a protection tag.
    """
    first = next(( bare.strip() for bare in self._bare[start + 1:] if bare.strip() ), "")
    return _PROTECTED_RE.match(first) is not None

  def _part_at(self, line: int) -> str | None:
    """
    Name the part a line goes to.

    Args:
      line: The line's number in the body.

    Returns:
      The part's name, or None for a line that stays.
    """
    return next(( name for name, spans in self._taken.items()
                  if any(start <= line < end for start, end in spans) ), None)

  def _read_headings(self) -> list[_Heading]:
    """
    Read the headings outside fenced blocks, with the end of each section.

    Returns:
      The headings in the document's order.
    """
    found = [ ( index, len(match[_GROUP_MARKS]), _normalize(match[_GROUP_TITLE]) )
              for index, bare in enumerate(self._bare)
              if not self._fenced[index] and ( match := _HEADING_RE.fullmatch(bare) ) is not None ]
    headings: list[_Heading] = []
    seen: dict[str, int] = {}
    above: list[tuple[int, int, str]] = []

    # a section ends at the next heading of its own level or a higher one
    for place, ( start, level, title ) in enumerate(found):
      end = next(( line for line, other, _title in found[place + 1:] if other <= level ), len(self.lines))
      above = [ *( entry for entry in above if entry[1] < level ), ( start, level, title ) ]

      # a repeated heading gets a number in its anchor, as the renderers give it
      base = _slug(title)
      count = seen.get(base, 0)
      seen[base] = count + 1
      headings.append(_Heading(
          path = tuple(entry[2] for entry in above), starts = tuple(entry[0] for entry in above),
          start = start, end = end, slug = f"{base}-{count}" if count else base,
      ))
    return headings


# ----------------------------------------------------------------------------------------
class _DocumentSplit(doc_folders.DocumentFolders):
  """
  One split of a document: the folder it takes, the texts it writes and the files that move to a part.

  Attributes:
    note: The path the document lies at after the split.
    files: Each further file that goes to a part, at its path before the split, mapped to the name of that part.
    places: The path of each new part by its name.
  """

  def __init__(self, settings_root: Path, doc: Path, parts: list[_PartPlan]) -> None:
    """
    Work the split out, with nothing written yet.

    Args:
      settings_root: The settings root of the document's catalog.
      doc: The document.
      parts: The plan's entries.

    Raises:
      SplitError: When the plan does not fit the document or a place a file would take is taken.
      DocumentFolderError: When a lone document cannot take its folder.
      ValueError: When a file is not UTF-8 text or lies outside the checkout.
      OSError: When a file cannot be read.
      spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
    """
    super().__init__(settings_root)
    self._doc = doc.parent.resolve() / doc.name

    # a lone document takes its folder in the same step
    if not doc_paths.is_folder_form(self._doc):
      self.plan(self._doc)
    self.note = self.map_path(self._doc)
    self._folder = self.note.parent
    self._roots = tuple(dict.fromkeys((
        self._content_root, self._settings_root,
        spec_locator.query_checkout_toplevel(self._settings_root).resolve(),
    )))

    # the document as it reads at its new place, and what of it goes where
    self._first = super().relinked()
    text = self._first.get(self._doc) or spec_paths.read_text(self._doc)
    self._values, end = spec_frontmatter.parse(text)
    self._outline = _Outline(text[end:])
    self._outline.take(parts)
    self.files = self._find_part_files(parts)
    self.places = { part.name: self._folder / part.name / f"{part.name}{_MD_SUFFIX}"
                    if part.name in self.files.values() else self._folder / f"{part.name}{_MD_SUFFIX}"
                    for part in parts }
    self._refuse_taken()
    self._moved_to = { source: self._folder / name / source.relative_to(self._folder)
                       for source, name in self.files.items() }

    # the texts of the note, the parts and every document that links to them
    self._parts = { self.places[part.name]: self._part_text(part) for part in parts }
    head = self._relink(spec_frontmatter.split_lines(text[:end], keepends = True), self.note, is_own = True)
    self._note_text = "".join([ *head, *_list_parts(
        self._relink(self._outline.kept(), self.note, is_own = True), self._part_lines(parts)) ])
    self._others = self._find_others()

    # what was done so far, for the way back
    self._made: list[Path] = []
    self._carried: list[tuple[Path, Path]] = []
    self._old: dict[Path, bytes] = {}

  def relinked(self) -> dict[Path, str]:
    """
    Compute the text of every document the move into the folder changes a link in.

    Returns:
      Each such document at its current path, with its new text.
    """
    return self._first

  def moved_files(self) -> list[Path]:
    """
    List the places of the files that go to a part.

    Returns:
      The files' paths after the split.
    """
    return list(self._moved_to.values())

  def others(self) -> list[Path]:
    """
    List the other documents the split rewrites.

    Returns:
      Each document's path after the split, sorted.
    """
    first = { self.map_path(doc) for doc in self._first if doc != self._doc }
    return sorted(first | self._others.keys())

  def sources(self) -> list[Path]:
    """
    List every file the split moves or rewrites.

    Returns:
      Each file's path before the split, the document first.

    Raises:
      OSError: When a folder that moves cannot be listed.
    """
    back = { target: source for source, target in self.file_moves() }
    return list(dict.fromkeys([ self._doc, *back.values(), *self.files,
                                *( back.get(path, path) for path in self.others() ) ]))

  def run(self) -> list[Path]:
    """
    Write the split to disk.

    Returns:
      The other documents rewritten, each at its path after the split.

    Raises:
      OSError: When a file cannot be read, written or moved; everything already done is taken back first.
    """
    # the folder comes first, so the note is written at its place; a failure in either half takes both back
    super().run()
    try:
      newline = _line_ending(self.note)
      for path, text in { self.note: self._note_text, **self._others }.items():
        self._old[path] = path.read_bytes()
        spec_paths.write_text_atomic(path, text)
      for source, target in self._moved_to.items():
        self._make_folder(target.parent)
        source.rename(target)
        self._carried.append(( source, target ))
      for path, text in self._parts.items():
        self._make_folder(path.parent)
        self._made.append(path)
        spec_paths.write_text_atomic(path, text, newline = newline)
    except BaseException:
      self.undo()
      raise
    return self.others()

  def undo(self) -> None:
    """
    Take the split back, in the reverse order of its writing.

    Raises:
      OSError: When a file cannot be put back.
    """
    # the files leave the parts' folders before the folders go
    while self._carried:
      source, target = self._carried.pop()
      target.rename(source)
    while self._made:
      path = self._made.pop()
      if path.is_dir():
        path.rmdir()
      else:
        path.unlink(missing_ok = True)
    while self._old:
      path, before = self._old.popitem()
      path.write_bytes(before)
    super().undo()

  def _make_folder(self, folder: Path) -> None:
    """
    Make a folder with the missing ones above it, each noted for the way back.

    Args:
      folder: The folder.

    Raises:
      OSError: When a folder cannot be made.
    """
    for path in reversed([ folder, *folder.parents ]):
      if not path.exists():
        path.mkdir()
        self._made.append(path)

  def _refuse_taken(self) -> None:
    """
    Refuse a part whose place in the document's folder is taken.

    Raises:
      SplitError: When a file or a folder of a part's name lies there or moves there with the document.
    """
    arriving = { target.relative_to(self._folder).parts[0].casefold()
                 for _source, target in self.file_moves() if self._folder in target.parents }
    lying = { entry.name.casefold() for entry in self._folder.iterdir() } if self._folder.is_dir() else set()
    for name in self.places:
      for entry in ( name, f"{name}{_MD_SUFFIX}" ):
        if entry.casefold() in arriving | lying:
          raise SplitError(f"a file already lies at the place of part {name!r}: {self._folder / entry}")

  def _find_part_files(self, parts: list[_PartPlan]) -> dict[Path, str]:
    """
    Find the further files of the document that belong to one part alone.

    Args:
      parts: The plan's entries.

    Returns:
      Each such file with the name of its part, in the order of the paths.

    Raises:
      OSError: When the folder or a file in it cannot be read.
    """

    # Domain(spec.links):
    # # Which files go with a part
    # A picture, a mockup or another further file of a split document goes to the part that links to it, when no
    # other text of the document does: neither the note, nor another part, nor an attachment. The part then becomes a
    # folder of its own and the file lies in it. A file that several of them use, or none, stays beside the note. A
    # further file that names another one, such as a page that loads a stylesheet, stays beside the note together
    # with the file it names, because a move of one of them alone would break the other.

    candidates = self._list_files()
    users: dict[Path, set[str | None]] = { path: set() for path in candidates }
    texts = { part.name: self._outline.text_of(part.name) for part in parts }

    # what the note and every other markdown file of the folder link to is no part's own
    for path in self._linked(self._outline.kept(), self._folder):
      users.get(path, set()).add(None)
    for doc in doc_paths.list_documents(self._folder) if self._folder.is_dir() else []:
      if doc not in ( self._doc, self.note ):
        for path in self._linked(spec_frontmatter.split_lines(spec_paths.read_text(doc)), doc.parent):
          users.get(path, set()).add(None)
    for name, lines in texts.items():
      for path in self._linked(lines, self._folder):
        users.get(path, set()).add(name)

    # files that name one another keep their places
    names = { path: path.name.encode("utf-8") for path in candidates }
    for path in candidates:
      content = path.read_bytes()
      for other in candidates:
        if other != path and names[other] in content:
          users[path].add(None)
          users[other].add(None)
    return { path: owner for path, found in users.items()
             if len(found) == 1 and ( owner := next(iter(found)) ) is not None }

  def _list_files(self) -> list[Path]:
    """
    List the further files of the document that are no markdown and belong to no markdown attachment.

    Returns:
      The files in the order of their paths.
    """
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(self._folder):
      dirnames[:] = sorted(name for name in dirnames if not name.startswith(_HIDDEN_PREFIX)
                           and not ( Path(dirpath) / name / f"{name}{_MD_SUFFIX}" ).exists()
                           and not ( Path(dirpath) / f"{name}{_MD_SUFFIX}" ).exists())
      found.extend(Path(dirpath) / name for name in sorted(filenames)
                   if not name.startswith(_HIDDEN_PREFIX) and not name.endswith(_MD_SUFFIX))
    return found

  def _linked(self, lines: list[str], folder: Path) -> set[Path]:
    """
    List the files a text links to.

    Args:
      lines: The text's lines.
      folder: The folder its relative links are read from.

    Returns:
      The paths, whether or not a file lies there.
    """
    found = { Path(os.path.normpath(folder / unquote(target.partition(_ANCHOR)[0])))
              for target, _build in attachment_folders.find_links(lines)
              if not FOREIGN_TARGET_RE.match(target) }
    fenced = spec_frontmatter.fenced_lines([ line.rstrip("\r\n") for line in lines ])
    for line, is_code in zip(lines, fenced, strict = True):
      for match in () if is_code else _WIKILINK_RE.finditer(line):
        target = _normalize(match[_GROUP_FILE])
        found.update(root / target for root in ( *self._roots, folder ) if target)
    return found

  def _part_text(self, part: _PartPlan) -> str:
    """
    Compose the file of one part.

    Args:
      part: The plan's entry.

    Returns:
      The part's frontmatter and its sections, their links read from the new place.
    """
    head = f"{_FENCE}\n{AttachmentKey.OWNER_DOC}: {spec_frontmatter.yaml_scalar(self._doc.name)}\n{_FENCE}\n"

    # the approval passes to the part with its stage, its tag and its date
    if stage := self._values.get(StageKey.STAGE):
      head = spec_frontmatter.set_scalar(head, StageKey.STAGE, stage)
      if approved_at := self._values.get(_APPROVED_AT):
        head = spec_frontmatter.set_scalar(head, _APPROVED_AT, approved_at)
      head = spec_frontmatter.sweep_tag(head, _STAGE_TAG_PREFIX, f"{_STAGE_TAG_PREFIX}{stage}")
    lines = self._relink(self._outline.text_of(part.name), self.places[part.name], is_own = True)
    return head + "".join(lines)

  def _part_lines(self, parts: list[_PartPlan]) -> list[str]:
    """
    Spell the note's lines about the new parts.

    Args:
      parts: The plan's entries.

    Returns:
      One list line per part, in the plan's order.
    """
    return [ f"- [{part.name}]({self.places[part.name].relative_to(self._folder).as_posix()}) — {part.summary}\n"
             for part in parts ]

  def _find_others(self) -> dict[Path, str]:
    """
    Compute the text of every other document the split changes a link in.

    Returns:
      Each such document at its path after the move into the folder, with its new text.

    Raises:
      OSError: When a document cannot be read.
    """
    changed: dict[Path, str] = {}
    for doc in self._documents():
      # guard: the document itself is written whole
      if doc == self._doc:
        continue

      # guard: a file that is not UTF-8 text, or a dangling symlink, carries no link this catalog wrote
      try:
        text = self._first.get(doc) or spec_paths.read_text(doc)
      except (UnicodeDecodeError, FileNotFoundError):
        continue
      place = self.map_path(doc)
      new = "".join(self._relink(spec_frontmatter.split_lines(text, keepends = True), place))
      if new != text:
        changed[place] = new
    return changed

  def _relink(self, lines: list[str], place: Path, *, is_own: bool = False) -> list[str]:
    """
    Rewrite the links of a text so that each names the same file and the same section as before the split.

    Args:
      lines: The text's lines.
      place: The path the text lies at after the split.
      is_own: Whether the text comes from the split document, so its links are read from the note's place.

    Returns:
      The lines with their links rewritten, a fenced block as written.
    """
    source = self.note if is_own else place

    # one wikilink, renamed when what it names has another place now
    def _swap(match: re.Match) -> str:
      swapped = self._swap_wiki(match[_GROUP_FILE], match[_GROUP_ANCHOR] or "", place, is_own = is_own)
      return f"{match[_GROUP_OPEN]}{swapped}"

    # one link target, renamed when its file or this text has another place now
    def _replace(target: str, _build: int | None) -> str | None:
      return self._swap_relative(target, source, place)

    # every line but the fenced ones, and in it everything but the code spans: both quote text and link nothing
    fenced = spec_frontmatter.fenced_lines(lines)
    swapped = [ line if is_code else attachment_folders.sub_prose(_WIKILINK_RE, _swap, line)
                for line, is_code in zip(lines, fenced, strict = True) ]
    return attachment_folders.rewrite_links(swapped, _replace)

  def _swap_wiki(self, raw: str, anchor: str, place: Path, *, is_own: bool) -> str:
    """
    Give the file and the anchor of a wikilink their spelling after the split.

    Args:
      raw: The file as written; empty for a link inside its own document.
      anchor: The anchor with its `#`, or an empty string.
      place: The path the text lies at after the split.
      is_own: Whether the text comes from the split document.

    Returns:
      The new spelling, or the one given when the split does not touch what it names.
    """
    target = _normalize(raw)
    bare = target.removesuffix(_MD_SUFFIX)

    # a link inside the document names a section that may lie in another file now
    if not bare:
      found = self._find_target(anchor) if is_own else None
      if found is None or found[0] == place:
        return raw + ( anchor if found is None else found[1] )
      return spec_paths.build_wikilink_target(found[0], self._settings_root) + found[1]

    # a link by path keeps the root it was spelled from, and a file at the settings root wins over the catalog's
    for root in self._roots:
      is_shadowed = root != self._settings_root and any(
          ( self._settings_root / name ).is_file() for name in ( target, f"{bare}{_MD_SUFFIX}" ))
      if is_shadowed:
        continue
      if root / f"{bare}{_MD_SUFFIX}" == self.note:
        found = self._find_target(anchor)
        if found is None:
          break
        spelled = found[0].relative_to(root).with_suffix("").as_posix()
        return raw.replace(raw.strip(), spelled + target[len(bare):]) + found[1]
      if ( moved := self._moved_to.get(root / target) ) is not None:
        return raw.replace(raw.strip(), moved.relative_to(root).as_posix()) + anchor
    return raw + anchor

  def _swap_relative(self, target: str, source: Path, place: Path) -> str | None:
    """
    Give a relative link its spelling after the split.

    Args:
      target: The link's target as written.
      source: The path the target was written for.
      place: The path the text lies at after the split.

    Returns:
      The new target, or None when the link stays as written.
    """
    raw, hash_sign, tail = target.partition(_ANCHOR)

    # guard: a link out of the file tree does not depend on where the text lies
    if raw and FOREIGN_TARGET_RE.match(target):
      return None
    linked = Path(os.path.normpath(source.parent / unquote(raw))) if raw else source
    anchor = written = f"{hash_sign}{tail}"

    # a section of the split document may lie in a part now
    new = self._moved_to.get(linked, linked)
    if linked == self.note and ( found := self._find_target(anchor) ) is not None:
      new, anchor = found

    # guard: a link inside one file needs no path, only the anchor the section has there now
    if not raw and new == place:
      return None if anchor == written else anchor

    # guard: a link whose ends kept their places and whose section kept its anchor is right as it is
    if raw and new == linked and place.parent == source.parent and anchor == written:
      return None

    # guard: a link that names no file has nothing to follow
    if new == linked and not self._will_exist(linked):
      return None
    rel = os.path.relpath(new, place.parent).replace(os.sep, _SEP)
    return f"{quote(rel) if _PERCENT in raw else rel}{anchor}"

  def _will_exist(self, path: Path) -> bool:
    """
    Tell whether a file lies at a path once the document has its folder.

    Args:
      path: The path.

    Returns:
      True for the note, for anything that lies there now, and for a file that moves there with the document.

    Raises:
      OSError: When a folder that moves cannot be listed.
    """
    return path == self.note or path.exists() or any(path == target for _source, target in self.file_moves())

  def _find_target(self, anchor: str) -> tuple[Path, str] | None:
    """
    Find the file an anchor of the split document leads to.

    Args:
      anchor: The anchor with its `#`, or an empty string.

    Returns:
      The file after the split and the anchor in it; None when the anchor is empty or the document has no such place.
    """
    found = self._outline.find_place(anchor[1:]) if len(anchor) > 1 else None

    # guard: a link to the document whole, or to a section it does not have, stays with the note
    if found is None:
      return None
    name, kept = found
    return self.note if name is None else self.places[name], f"{_ANCHOR}{kept}"


def split(settings_root: Path, doc: Path, plan: dict, *, own_job: Path | None = None) -> dict:
  """
  Move sections of a document into parts and commit the split.

  Guarantees:
    - Every line with text below the document's frontmatter stands in exactly one file after the split, the note or
      one part; only the definition of a reference link or a footnote is copied into each further file that uses it.
    - A document that carries `spec_stage` passes it, its mirror tag and its `spec_approved_at`, when it has one,
      to every part.
    - Apart from the icon keys a repaint sets, the split adds, drops and restates no key of the note's frontmatter;
      only a link in it follows the note into its folder.
    - A refused split writes, moves and commits nothing.
    - A split whose writing or commit fails with a file or git error is taken back whole before the error reaches
      the caller.
    - In a git checkout a split is one commit that carries the split's files and the icon repaint of those same
      notes, nothing else, with the `Lazy-Watch: skip` trailer.

  Args:
    settings_root: The settings root of the document's catalog.
    doc: The document, or a part of one, in either form.
    plan: The split plan: under `parts`, one object per part with its `name`, its one-line `summary` and its
      `sections`, each section named by its heading path from the first level down, as one string with `/` between
      the headings or as a list of heading texts.
    own_job: The bundle of the job that chose the parts, which does not hold the document back; None when no job did.

  Returns:
    The repo-relative paths after the split: the `note`, the `parts` in the plan's order, the other documents
    `relinked`, and the `moved_files` that went to a part.

  Raises:
    SplitError: When the plan is malformed or does not fit the document, the document may not be split, or a place is
      taken.
    SplitHeldError: When the document is at work or a file of the split has uncommitted changes, so the same split
      may be made later.
    ValueError: When a file is not UTF-8 text, lies outside the checkout, or the settings cannot be read.
    subprocess.CalledProcessError: When git fails.
    OSError: When a file cannot be read, moved or written, or git cannot be run.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """

  # Domain(spec.lifecycle):
  # # Dividing a document is not an edit of it
  # A split only rearranges a document. Whole sections move into parts word for word, and no text is lost or
  # repeated, apart from copied definitions of links. Every link to a moved section follows it. The sections a plugin
  # keeps and the list of parts stay in the note. Each part takes the document's stage and approval date, so nothing
  # has to be reviewed or approved again, and the split does not count as a change anybody is told about. A split is
  # made whole or not at all.

  # Contract:
  # Every line with text below the document's frontmatter MUST stand in exactly one file after the split: the note or
  # one part. The one exception is the definition of a reference link or a footnote, which is copied into each
  # further file that uses it.

  # Contract:
  # A document that carries `spec_stage` MUST pass it, its mirror tag and its `spec_approved_at`, when it
  # has one, to every part.

  # Contract:
  # Apart from the icon keys a repaint sets, the split adds, drops and restates no key of the note's frontmatter;
  # only a link in it follows the note into its folder.

  # Contract:
  # A split refused with `SplitError` has written, moved and committed nothing.

  # Contract:
  # A split whose writing or commit fails with `OSError` or `subprocess.CalledProcessError` MUST be taken
  # back whole before the error reaches the caller.

  # Contract:
  # In a git checkout a split MUST be one commit that carries the split's files and the icon repaint of those same
  # notes, nothing else, with the `Lazy-Watch: skip` trailer, so no git watch wakes on it. The repaint rewrites only
  # the icon keys of markdown notes the commit already carries and brings no other file into it.

  settings_root = settings_root.resolve()
  doc = doc_paths.current(doc.parent.resolve() / doc.name)
  parts = _read_plan(plan, doc)
  _refuse_unfit(settings_root, doc, own_job)
  try:
    work = _DocumentSplit(settings_root, doc, parts)
  except doc_folders.DocumentFolderError as error:
    raise SplitError(str(error)) from error

  # guard: an edit nobody committed yet is its author's to commit
  repo = flip_gate.repo_root(settings_root).resolve()
  olds = _committable(repo, work.sources())
  if dirty := doc_folder_commit.find_uncommitted(repo, olds):
    raise SplitHeldError(f"{doc_folder_commit.REASON_DIRTY}: {', '.join(dirty)}")

  # write and commit as one step
  moves = [ *work.file_moves(), *zip(work.files, work.moved_files(), strict = True) ]
  news = [ work.note, *work.places.values(), *( target for source, target in moves if source in olds ) ]
  try:
    relinked = work.run()
    flip_gate.commit_paths(
        repo, list(dict.fromkeys([ *olds, *news, *relinked ])),
        subject = _SUBJECT.format(author = _AUTHOR_NAME, name = doc.name),
        author_name = _AUTHOR_NAME, author_email = AUTHOR_EMAIL,
    )
  # the roll-back is the only thing this handler adds; the failure is re-raised exactly as it arrived
  except (subprocess.CalledProcessError, OSError):
    work.undo()
    doc_folder_commit.forget_new(repo, [ path for path in news if path not in olds ])
    raise
  return {
      _OUT_NOTE: work.note.relative_to(repo).as_posix(),
      _OUT_PARTS: _spell(repo, work.places.values()),
      _OUT_RELINKED: _spell(repo, relinked),
      _OUT_MOVED_FILES: _spell(repo, work.moved_files()),
  }


def _read_plan(plan: dict, doc: Path) -> list[_PartPlan]:
  """
  Read a split plan.

  Args:
    plan: The plan as the caller gave it.
    doc: The document.

  Returns:
    The plan's entries.

  Raises:
    SplitError: When the plan is malformed, or a part has no usable name, no summary or no section, or its name is
      the name of another file of the same document.
    OSError: When the document's files cannot be read.
  """

  # Domain(spec.links):
  # # The name of a part leads to one file
  # A part is linked to by its bare name, so that name must lead to one file wherever in the document the file lies.
  # A new part cannot take the name of the document, of another part at any depth, of the history file or of the
  # archive, and names that differ only in letter case are the same name. A name holds letters, digits, hyphens and
  # underscores only, so that any link can carry it as it is. Each part comes with one line that tells what it is
  # about, for the list in the note.

  entries = plan.get(_PLAN_PARTS) if isinstance(plan, dict) else None

  # guard: a plan without a part splits nothing
  if not isinstance(entries, list) or not entries:
    raise SplitError(f"the plan names no `{_PLAN_PARTS}`")

  # a part is linked to by its bare name, so the name must lead to one file wherever in the document it lies
  whole = doc_size.find_typed(doc)
  taken = { doc_parts.fold_name(path.stem)
            for path in ( doc, whole, *doc_parts.list_parts(whole), Path(doc_paths.HISTORY_FILE),
                          Path(doc_parts.ARCHIVE_DIR) ) }
  parts: list[_PartPlan] = []
  for entry in entries:
    name, summary, sections = ( entry.get(key) if isinstance(entry, dict) else None
                                for key in ( _PLAN_NAME, _PLAN_SUMMARY, _PLAN_SECTIONS ) )

    # guard: the name becomes a file beside the document's own ones
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
      raise SplitError(f"{name!r} is no name for a part: letters, digits, `-` and `_` only")
    if doc_parts.fold_name(name) in taken:
      raise SplitError(f"the name {name!r} is already taken")
    taken.add(doc_parts.fold_name(name))

    # guard: the note tells what each part is about, in one line
    if not isinstance(summary, str) or not summary.strip() or "\n" in summary.strip():
      raise SplitError(f"part {name!r} has no one-line `{_PLAN_SUMMARY}`")

    # guard: a part without text is no part
    if not isinstance(sections, list) or not sections:
      raise SplitError(f"part {name!r} names no `{_PLAN_SECTIONS}`")
    parts.append(_PartPlan(name, summary.strip(), [ _read_path(name, section) for section in sections ]))
  return parts


def _read_path(name: str, section: object) -> tuple[str, ...]:
  """
  Read the heading path of one section of a plan.

  Args:
    name: The name of the part the section goes to.
    section: The path as the plan spells it.

  Returns:
    The heading texts from the first level down.

  Raises:
    SplitError: When the path is neither a string nor a list of strings, or has an empty step.
  """
  steps = section.split(_SEP) if isinstance(section, str) else section

  # guard: anything else names no heading
  if not isinstance(steps, list) or not steps or not all(
      isinstance(step, str) and step.strip() for step in steps):
    raise SplitError(f"part {name!r} names a section by {section!r}, not by its headings")
  return tuple(_normalize(step) for step in steps)


def _refuse_unfit(settings_root: Path, doc: Path, own_job: Path | None) -> None:
  """
  Refuse a document that may not be split, or not now.

  Args:
    settings_root: The settings root of the document's catalog.
    doc: The document or the part.
    own_job: The bundle of the job the split is made for, or None.

  Raises:
    SplitError: When the document is missing, its type is not split by meaning, or its asset is finished.
    SplitHeldError: When the document, or the one it is a part of, is at work.
    ValueError: When the document is not UTF-8 text or the settings cannot be read.
    OSError: When a file cannot be read.
  """

  # Domain(spec.links):
  # # When a document may be split
  # A document is split into parts by its author's choice only when its kind is divided by meaning. A document whose
  # kind stays in one file is never split, and one whose kind is divided by builds gets its files from the builds.
  # The documents of a released or cancelled asset are never split, because nobody edits them any more. A document
  # whose review is open, or that an unfinished job works on, waits until that ends.

  # guard: nothing to split
  if not doc.is_file():
    raise SplitError(f"{doc_folder_commit.REASON_MISSING}: {doc}")

  # guard: the kind of the document decides whether it has parts at all
  if doc_size.measure(settings_root, doc).split != DocSplit.PARTS:
    raise SplitError(f"a document of this type is not split into parts: {doc}")

  # guard: a finished asset is not edited any more
  folder = doc_paths.home(doc)
  if coordinator_dispatch.is_closed(folder / f"{folder.name}{_MD_SUFFIX}"):
    raise SplitError(f"its asset is released or cancelled: {doc}")

  # guard: a review or a job writes the file by the path it was given, and a part is reviewed with its document
  for held in dict.fromkeys(( doc, doc_size.find_typed(doc) )):
    if ( hold := doc_folders.find_hold(settings_root, held, own_job = own_job) ) is not None:
      raise SplitHeldError(f"{hold}: {held}")


def _list_parts(lines: list[str], entries: list[str]) -> list[str]:
  """
  Put the lines about new parts into the note's list of parts.

  Args:
    lines: The note's body lines.
    entries: The lines to add.

  Returns:
    The body with the entries at the end of its `# Parts` section, or with that section added after the last text
    that belongs to no plugin.
  """
  bare = [ line.rstrip("\r\n") for line in lines ]
  fenced = spec_frontmatter.fenced_lines(bare)
  tops = [ index for index, line in enumerate(bare) if not fenced[index] and line.startswith("# ") ]
  own = next(( index for index in tops if bare[index].strip() == _PARTS_HEADING ), None)

  # a new section stands before the plugins' sections that close the document
  if own is None:
    place = len(lines)
    for start in reversed(tops):
      first = next(( line.strip() for line in bare[start + 1:] if line.strip() ), "")
      if not _PROTECTED_RE.match(first):
        break
      place = start
    head, added = lines[:place], [ f"{_PARTS_HEADING}\n", "\n", *entries ]
  else:
    place = next(( index for index in tops if index > own ), len(lines))
    head, added = lines[:place], entries

  # one blank line keeps the section, or the list below its heading, apart from its neighbours
  while head and not head[-1].strip():
    head.pop()
  if head and not head[-1].endswith("\n"):
    head[-1] += "\n"
  if head and ( own is None or place == own + 1 or head[-1].strip() == _PARTS_HEADING ):
    head.append("\n")
  return [ *head, *added, *( [ "\n", *lines[place:] ] if lines[place:] else [] ) ]


def _committable(repo: Path, paths: list[Path]) -> list[Path]:
  """
  Leave out the files git is told to ignore.

  Args:
    repo: The repository root.
    paths: The files; the first one is never left out.

  Returns:
    The files a commit may name, in the given order.

  Raises:
    subprocess.CalledProcessError: When git fails.
    OSError: When git cannot be run.
  """
  return [ path for path, _same in doc_folder_commit.find_committable(repo, [ ( path, path ) for path in paths ]) ]


def _spell(repo: Path, paths: Iterable[Path]) -> list[str]:
  """
  Spell paths relative to the repository root.

  Args:
    repo: The repository root.
    paths: The paths.

  Returns:
    The spellings, in the given order.
  """
  return [ path.relative_to(repo).as_posix() for path in paths ]


def _line_ending(path: Path) -> str:
  """
  Read the line ending of a file.

  Args:
    path: The file.

  Returns:
    The ending of its first line; a plain line feed for a file of one line.

  Raises:
    OSError: When the file cannot be read.
  """
  first = path.read_bytes().partition(b"\n")
  return "\r\n" if first[1] and first[0].endswith(b"\r") else "\n"


def _normalize(text: str) -> str:
  """
  Bring a heading or a link target to the form both are compared in.

  Args:
    text: The text as written.

  Returns:
    The composed Unicode form without blanks around it.
  """
  # waiver: the form name is a literal the standard library types as one
  return unicodedata.normalize("NFC", text.strip())


def _slug(title: str) -> str:
  """
  Spell a heading as the anchor of a markdown link.

  Args:
    title: The heading's text, or an anchor already spelled so.

  Returns:
    The text in lower case, its punctuation dropped and its blanks turned into hyphens.
  """
  return _SLUG_DROP_RE.sub("", title.lower()).replace(" ", "-")


def main(argv: list[str]) -> int:
  """
  Split one document from the command line and print the result as JSON.

  Guarantees:
    - A refused split exits 1 and prints on stdout one JSON object holding the `reason` alone.

  Args:
    argv: Command-line arguments, excluding the program name: the document's path, `--plan` naming the JSON file of
      the split plan, and `--cwd` naming a directory inside the repository; a relative document path is resolved
      against the root of that repository, a relative plan path against the process working directory.

  Returns:
    Exit code: 0 after a split, 1 when the split is refused, the `reason` printed, 2 on a failure.

  Raises:
    SystemExit: With code 2, when an argument is missing or unknown.
  """

  # Contract:
  # A refused split MUST exit 1 and print on stdout one JSON object holding the `reason` alone.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs split-document")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("document")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--plan", required = True, type = Path)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a refusal is an answer; any other failure is told on stderr
  try:
    doc = spec_locator.query_repo_root(args.cwd).resolve() / args.document
    result = split(spec_paths.find_settings_root(doc.parent), doc,
                   json.loads(args.plan.read_text(encoding = "utf-8")))
  except SplitError as error:
    print(json.dumps({ _OUT_REASON: str(error) }, ensure_ascii = False))
    return _EXIT_REFUSED
  except (subprocess.CalledProcessError, OSError, ValueError, spec_paths.VaultRootError) as error:
    sys.stderr.write(f"split-document: {error!r}\n")
    return _EXIT_FAILED
  print(json.dumps(result, ensure_ascii = False))
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
