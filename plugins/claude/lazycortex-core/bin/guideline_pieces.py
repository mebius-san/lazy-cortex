"""
Cutting of a job's guidelines into pieces, for the `lazycortex-core` job dispatch and CLI.

A guideline file stays whole where it lies. When a job is queued, this module cuts the files the job names into one
piece per section, joins each section of a plugin's canon with what the project's overlay says about it, and writes
the pieces with their table of contents into the job directory. It also backs the `guidelines-overlay-check`
subcommand, which reports the overlay sections whose link to the canon leads nowhere.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The module's own flat bin/ directory first on the import path, so its sibling modules resolve
_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from constants import JobIODir  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from guideline_resolver import find_overlays  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from plugin_locator import query_repo_root  # noqa: E402


# The table of contents, relative to the job directory
INDEX_PATH = f"{JobIODir.GUIDELINES}/index.md"
# The warning a guideline file that stays whole produces
_NOT_CUT = "guideline not cut: {}: {}"
# The encoding a guideline file is read in; it drops a byte order mark
_ENCODING = "utf-8-sig"
# A heading line: its marks and its title, the optional closing marks left out
_HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*?))??(?:[ \t]+#+)?[ \t]*")
# A line opening or closing a code fence: the list markers ahead of it, its marks and what follows them
_FENCE = re.compile(r"\s*((?:(?:[-*+]|\d{1,9}[.)])[ \t]+)*)(`{3,}|~{3,})(.*)")
# The endings of the files whose headings are read; any other file is one piece
_MARKDOWN_SUFFIXES = ( ".md", ".markdown" )
# The delimiter lines of a frontmatter block
_FRONTMATTER = "---"
# An HTML comment, its two ends, and the two comments that steer the cutting
_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
_COMMENT_OPEN, _COMMENT_CLOSE = "<!--", "-->"
_MARKER = re.compile(r"\s*<!--\s*(when|overrides):\s*(.*?)\s*-->\s*")
_WHEN, _OVERRIDES = "when", "overrides"
# A comment closed on its own line
_CLOSED_COMMENT = re.compile(r"<!--.*?-->")
# A run of inline code: as many backticks close it as open it
_INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)")
# What joins the enclosing headings of a section, in a link and in a piece
_TRAIL_SEP = " > "
# What a guideline file's name loses to give the name of its group
_GROUP_AFFIXES = re.compile(r"^lazy-|[-_.]?guidelines$")
# The name of the group a file gives when nothing is left of its name
_BARE_GROUP = "guidelines"
# What a piece of the project alone says about its weight
_PROJECT_WINS = "On a conflict with a guideline of a plugin, this text wins."
# The JSON keys of the overlay check's answer
_STALE, _WARNINGS = "stale", "warnings"
_OVERLAY, _OVERLAY_HEADING, _NAMES, _CANON = "overlay", "heading", "names", "canon"
# The head of the table of contents, filled with the directory the paths are relative to and the table's own path
_INDEX_HEAD = """\
# Guidelines of this job

The guidelines this job works by, cut into pieces, one file per section. A piece holds the rule of a plugin and,
after it, what the project adds to it or changes in it.

- Look through this list before you start. Before each part of the work, open with `Read` every piece whose case
  matches what you are about to do.
- The paths below are relative to `{root}/`.
- A subagent that does part of the work sees none of this: write into its prompt the path of this file and this same
  instruction. The path is `{index}`.
"""


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class Section:
  """
  One section of a guideline file.

  A section is a heading with the text up to the next heading, or the text ahead of the first heading.

  Guarantees:
    - Immutable after construction.

  Attributes:
    level: Level of the heading; 0 for the text ahead of the first heading.
    trail: Titles of the enclosing headings, outermost first, with the section's own title last; empty at level 0.
    text: The section as written, its heading line included.
    has_text: Whether anything but the heading and comments stands in the section.
    has_children: Whether a heading of a deeper level follows the section.
    case: Case in which the section is needed; empty when the file gives none.
    overrides: Canon section this section changes, as the file names it; empty when the file gives none.
  """

  # The heading's level, 0 for text ahead of the first heading.
  level: int
  # The titles of the enclosing headings, outermost first, and the section's own title last; empty at level 0.
  trail: tuple[str, ...]
  # The section as written, its heading line included.
  text: str
  # Whether anything but the heading and comments stands in it.
  has_text: bool
  # Whether a heading of a deeper level follows it.
  has_children: bool
  # The case the section is needed in, and the canon section it changes; empty when not given.
  case: str
  overrides: str

  @property
  def title(self) -> str:
    """
    Title of the section's own heading; empty for the text ahead of the first heading.
    """

    return self.trail[-1] if self.trail else ""



# ----------------------------------------------------------------------------------------
@dataclass
class _Piece:
  """
  One piece of a job's guidelines, as it is written into the job directory.

  Attributes:
    section: Canon or project section the piece is made of.
    source: Guideline file the section comes from.
    is_project: Whether the text is the project's own.
    note: What the piece says about its own place besides its text; empty for nothing.
    additions: Project sections joined to a canon section, each with the overlay it comes from.
    enclosing: Pieces of the canon headings around the section, outermost first, without a heading that has none.
    path: Path of the piece relative to the guidelines directory; empty until the piece gets its place.
  """

  # The canon or project section the piece is made of, and the file it comes from.
  section: Section
  source: str
  # Whether the text is the project's own.
  is_project: bool
  # What the piece says about its own place besides its text; empty for nothing.
  note: str = ""
  # The project's sections joined to a canon section, each with the overlay it comes from.
  additions: list[tuple[str, Section]] = field(default_factory = list)
  # The pieces of the canon headings around the section, outermost first.
  enclosing: list[_Piece] = field(default_factory = list)
  # The piece's path relative to the guidelines directory.
  path: str = ""


def _is_comment_open(line: str, *, is_open: bool) -> bool:
  """
  Tell whether an HTML comment is still open at the end of a line.

  A comment mark quoted as inline code is text and opens nothing.

  Args:
    line: The line.
    is_open: Whether a comment is open at the start of the line.

  Returns:
    True when the next line starts inside a comment.
  """
  # a comment open since an earlier line ends at its first closing mark or not at all
  if is_open:
    _hidden, closing, line = line.partition(_COMMENT_CLOSE)
    if not closing:
      return True

  # what is quoted as code opens no comment, and a comment closed on the same line hides nothing after it
  return _COMMENT_OPEN in _CLOSED_COMMENT.sub("", _INLINE_CODE.sub("", line))


def _parse_lines(text: str) -> list[tuple[str, re.Match[str] | None]]:
  """
  Split a text into lines and tell which of them are headings.

  A line inside a code fence or an HTML comment is never a heading.

  Args:
    text: Markdown text.

  Returns:
    Every line with its line ending, in order, each paired with its heading match, or `None` when the line is no
    heading.
  """

  # the state a line is read in: inside a fence, given by its opening marks, or inside a comment
  parsed: list[tuple[str, re.Match[str] | None]] = []
  fence = ""
  in_comment = False
  for line in text.splitlines(keepends = True):
    bare = line.rstrip("\r\n")

    # inside a comment nothing is a heading or a fence until the comment ends
    if in_comment:
      in_comment = _is_comment_open(bare, is_open = True)
      parsed.append(( line, None ))
      continue

    # a fence is closed by at least as many of its own marks with nothing before or after them
    if (mark := _FENCE.fullmatch(bare)) is not None:
      listed, marks, rest = mark.groups()
      if not fence:
        # backticks after a backtick fence's marks make the line inline code, not a fence
        fence = "" if marks[0] == "`" and "`" in rest else marks
      elif not listed and marks.startswith(fence) and not rest.strip():
        fence = ""
      parsed.append(( line, None ))
      continue

    # a line inside a fence is code, whatever it looks like
    if fence:
      parsed.append(( line, None ))
      continue

    # a comment left open on this line hides the lines after it
    in_comment = _is_comment_open(bare, is_open = False)
    parsed.append(( line, _HEADING.fullmatch(bare) ))
  return parsed


def _strip_frontmatter(text: str) -> str:
  """
  Drop the frontmatter block of a text.

  Args:
    text: Markdown text.

  Returns:
    The text after the frontmatter; the whole text when it opens with no frontmatter or the block never ends.
  """

  lines = text.splitlines(keepends = True)

  # guard: without an opening delimiter on the first line there is no frontmatter
  if not lines or lines[0].rstrip() != _FRONTMATTER:
    return text

  # the block ends at the next delimiter; one that never ends is ordinary text
  for number, line in enumerate(lines[1:], start = 1):
    if line.rstrip() == _FRONTMATTER:
      return "".join(lines[number + 1:])
  return text


def _read_markers(body: list[str]) -> dict[str, str]:
  """
  Read the markers that stand ahead of a section's first text.

  Args:
    body: Lines of the section after its heading.

  Returns:
    The value of each marker by its name; of a repeated marker the first one.
  """

  # the markers stand ahead of the section's first text, among blank lines and other one-line comments
  markers: dict[str, str] = {}
  for line in body:
    if (marker := _MARKER.fullmatch(line)) is not None:
      markers.setdefault(marker[1], marker[2])
    elif _COMMENT.sub("", line).strip():
      break
  return markers


def split_sections(text: str) -> list[Section]:
  """
  Split the text of a guideline file into its sections.

  The frontmatter belongs to no section, and a heading line inside a code fence or an HTML comment opens none.

  Guarantees:
    - Every line after the frontmatter belongs to exactly one section, in file order; only the line breaks at either
      end of a section are left out of its text.
    - A line inside a code fence never opens a section.

  Args:
    text: Text of the guideline file.

  Returns:
    The sections in file order. The first is always the text ahead of the first heading, even when there is none.
  """

  # Contract:
  # Every line of the text after the frontmatter MUST belong to exactly one section, and the sections keep file
  # order; only the line breaks at either end of a section are left out of its text.

  # Contract:
  # A line inside a code fence NEVER opens a section, so a code block is never torn apart at a `#` line of its own.

  # Domain(runtime.jobs):
  # # How a guideline file becomes pieces
  # A job receives the guideline files it names cut into pieces, while the files themselves stay whole where they lie.
  # The unit of cutting is the section: a heading of any level with its text up to the next heading of any level. The
  # text ahead of the first heading is a section too, and the frontmatter belongs to no section.
  # A heading line inside a code fence or inside an HTML comment opens no section.
  # A section gives a piece when it has text of its own, that is anything besides its heading and comments. A heading
  # without such text and without subheadings gives a piece too, because the heading itself says everything. A
  # heading that only groups others gives none unless the project's text joins it; the pieces under it name it.
  # A file with at most one heading and no text, such as an untouched overlay stub, has nothing to read and gives no
  # piece. A file that is not Markdown, such as a schema, is one piece, since its `#` lines are comments and no
  # headings. A file that cannot be read as UTF-8 text is not cut and stays whole.

  # the lines grouped under the heading that opens them, the text ahead of the first heading under none
  groups: list[tuple[int, str, list[str]]] = [ ( 0, "", [] ) ]
  for line, heading in _parse_lines(_strip_frontmatter(text)):
    if heading is None:
      groups[-1][2].append(line)
    else:
      groups.append(( len(heading[1]), heading[2] or "", [ line ] ))

  # every group becomes a section that knows the headings around it
  sections: list[Section] = []
  enclosing: list[tuple[int, str]] = []
  for number, ( level, title, lines ) in enumerate(groups):
    body = lines[1:] if level else lines
    if level:
      enclosing = [ *( entry for entry in enclosing if entry[0] < level ), ( level, title ) ]
    markers = _read_markers(body)
    sections.append(Section(
      level = level,
      trail = tuple(name for _level, name in enclosing),
      text = "".join(lines).strip("\r\n"),
      has_text = bool(_COMMENT.sub("", "".join(body)).strip()),
      has_children = bool(level) and number + 1 < len(groups) and groups[number + 1][0] > level,
      case = markers.get(_WHEN, ""),
      overrides = markers.get(_OVERRIDES, ""),
    ))
  return sections


def _find_piece_sections(sections: list[Section]) -> list[Section]:
  """
  Select the sections of one file that give a piece of their own.

  Args:
    sections: All sections of the file, in file order.

  Returns:
    The sections that have text or are headings without subheadings, in file order; empty for a file with no text and
    at most one heading.
  """

  # guard: a file of one heading at most and no text, an untouched overlay stub, has nothing to read
  if not any(section.has_text for section in sections) and sum(1 for section in sections if section.level) <= 1:
    return []

  # a heading that says everything by itself is kept; one that only groups others is named in the pieces under it
  return [ section for section in sections if section.has_text or (section.level and not section.has_children) ]


def _normalize(title: str) -> str:
  """
  Bring a heading title to the form in which headings are compared.

  Args:
    title: Heading title as written.

  Returns:
    The title without case, backticks, repeated spaces and a final period.
  """

  return " ".join(title.replace("`", "").split()).rstrip(".").casefold()


def _count_shared_tail(first: list[str], second: list[str]) -> int:
  """
  Count the headings two trails share, from the innermost outwards.

  Args:
    first: One trail of heading titles, outermost first.
    second: The other trail, outermost first.

  Returns:
    The number of equal titles ahead of the first difference.
  """

  # the enclosing headings are compared from the innermost outwards, up to the first difference
  shared = 0
  for one, other in zip(reversed(first), reversed(second), strict = False):
    if one != other:
      break
    shared += 1
  return shared


def _find_named(names: str, canon: list[Section]) -> list[Section]:
  """
  Find the canon sections a link names.

  Args:
    names: Link text: a heading title, or a title with its enclosing headings, outermost first.
    canon: Sections of the canon file.

  Returns:
    Every section the link fits, in file order; a whole-title match takes precedence over a trail match.
  """

  # a heading that itself holds the separator is found by its whole title first
  whole = [ section for section in canon if section.level and _normalize(section.title) == _normalize(names) ]
  if whole:
    return whole

  # otherwise the link's headings are the innermost end of the section's own trail
  wanted = [ _normalize(name) for name in names.split(_TRAIL_SEP.strip()) ]
  return [
    section for section in canon
    if section.level and [ _normalize(name) for name in section.trail ][-len(wanted):] == wanted
  ]


def _find_pair(section: Section, canon: list[Section]) -> Section | None:
  """
  Find the canon section an overlay section joins by its own link or heading.

  Args:
    section: Section of the overlay.
    canon: Sections of the canon file.

  Returns:
    The canon section, or `None` when the link or the heading does not lead to exactly one.
  """

  # an explicit link decides alone: it names one section or it names nothing
  if section.overrides:
    named = _find_named(section.overrides, canon)
    return named[0] if len(named) == 1 else None

  # guard: text ahead of the first heading has no heading to match
  if not section.level:
    return None

  # of several sections under one heading the one with the closest enclosing headings is meant
  own = [ _normalize(name) for name in section.trail ]
  scored = [
    ( _count_shared_tail(own, [ _normalize(name) for name in candidate.trail ]), candidate )
    for candidate in canon if candidate.level and _normalize(candidate.title) == own[-1]
  ]
  best = max(( score for score, _candidate in scored ), default = 0)
  closest = [ candidate for score, candidate in scored if score == best ]
  return closest[0] if len(closest) == 1 else None


def _pair_overlay(overlay: list[Section], canon: list[Section]) -> list[tuple[Section, Section | None]]:
  """
  Pair every section of an overlay with the canon section it joins.

  A section with no pair and no link of its own follows its enclosing overlay section, unless that one's canon
  section is a first-level one or the text ahead of the first heading.

  Args:
    overlay: Sections of the overlay, in file order.
    canon: Sections of the canon file.

  Returns:
    Every overlay section in file order with its canon section, or `None` for a section without a pair.
  """

  # Domain(runtime.jobs):
  # # How a project's section joins the plugin's section
  # A project refines a guideline of a plugin section by section, in an overlay. A joined piece holds the plugin's
  # text first and the project's text after it, and on a conflict the project's text wins.
  # The pair of a project section is sought in a fixed order:
  # 1. An explicit link in the section decides alone. It names a heading of the plugin's guideline, as a whole title
  #    first, and otherwise as a chain of enclosing headings that ends at the wanted one. A link that fits no section
  #    or several gives no pair, and neither the section's own heading nor its enclosing section is tried instead.
  # 2. Without a link, the plugin's section with the same heading is taken. Of several, the one whose enclosing
  #    headings match the project section's over the longest run, counted from the innermost outwards, is meant; a
  #    tie gives no pair.
  # 3. A section still without a pair follows its enclosing project section into the same piece. It does not when
  #    that section is paired with a first-level heading, because the title of a whole file is too wide a target.
  # Headings are compared without case, backticks, repeated spaces and a final period. A project heading that only
  # groups others still hands its pair down to the sections under it.
  # A section that ends without a pair is a piece of its own, marked as the project's, so nothing the project wrote
  # is lost; when its link led nowhere, the piece quotes the link. A piece of a subsection of the plugin's guideline
  # also names every enclosing piece the project added to or changed, so the change reaches a reader who opens only
  # that part.

  # each section finds its own pair, or follows the enclosing section's into the same piece
  pairs: list[tuple[Section, Section | None]] = []
  enclosing: list[tuple[int, Section | None]] = []
  for section in overlay:
    pair = _find_pair(section, canon)
    enclosing = [ entry for entry in enclosing if entry[0] < section.level ]

    # the title of a whole file is too wide a pair to pass down, and a link that failed is not second-guessed
    inherited = enclosing[-1][1] if enclosing else None
    if pair is None and not section.overrides and inherited is not None and inherited.level > 1:
      pair = inherited

    # the text ahead of the first heading encloses nothing, so its link holds for that text alone
    if section.level:
      enclosing.append(( section.level, pair ))
    pairs.append(( section, pair ))
  return pairs


def _read_sections(path: Path) -> tuple[list[Section], str]:
  """
  Read a guideline file and split it into its sections; a file that is not Markdown is one section.

  Args:
    path: Guideline file.

  Returns:
    The sections and an empty string, or no sections and the reason why the file cannot be read as UTF-8 text.
  """

  # a file that is not readable text stays whole, with the reason
  try:
    text = path.read_bytes().decode(_ENCODING)
  except UnicodeDecodeError:
    return [], "it is not UTF-8 text"
  except OSError as error:
    return [], f"it cannot be read: {type(error).__name__}"

  # a `#` line of a schema or a script is a comment, so such a file is one section with the whole of its text
  if path.suffix.lower() not in _MARKDOWN_SUFFIXES:
    whole = Section(level = 0, trail = (), text = text.strip("\r\n"), has_text = bool(text.strip()),
                    has_children = False, case = "", overrides = "")
    return [ whole ], ""
  return split_sections(text), ""


def _build_canon_pieces(source: str, canon: list[Section], overlay_source: str,
                        overlay: list[Section]) -> list[_Piece]:
  """
  Build the pieces of one canon file together with what its overlay says.

  Args:
    source: Canon file, as the job names it.
    canon: Sections of the canon file.
    overlay_source: Overlay of the canon, as the job names it; empty without an overlay.
    overlay: Sections of the overlay; empty without an overlay.

  Returns:
    The canon's pieces in canon order, followed by the pieces of the overlay sections that joined none.
  """

  # the project's sections by the canon section they join; a section is known by its identity, since two may be equal
  joined: dict[int, list[tuple[str, Section]]] = {}
  own: list[_Piece] = []
  kept = { id(section) for section in _find_piece_sections(overlay) }
  for section, pair in _pair_overlay(overlay, canon):
    # guard: a section with nothing to read joins nothing
    if id(section) not in kept:
      continue
    if pair is not None:
      joined.setdefault(id(pair), []).append(( overlay_source, section ))
      continue

    # a section without a pair is kept beside the canon, and a link that leads nowhere is told
    note = f'It names the section "{section.overrides}", which is not one section of the guideline of the plugin.'
    own.append(_Piece(section, overlay_source, is_project = True, note = note if section.overrides else ""))

  # the canon's own sections, and those a project's text joined although they hold none themselves
  kept = { id(section) for section in _find_piece_sections(canon) }
  pieces: list[_Piece] = []
  around: list[tuple[int, _Piece | None]] = []
  for section in canon:
    around = [ entry for entry in around if entry[0] < section.level ]
    piece = None
    if id(section) in kept or id(section) in joined:
      piece = _Piece(section, source, is_project = False, additions = joined.get(id(section), []),
                     enclosing = [ outer for _level, outer in around if outer is not None ])
      pieces.append(piece)

    # a heading without a piece still ends the sections before it; the text ahead of the first heading encloses nothing
    if section.level:
      around.append(( section.level, piece ))

  # the canon's pieces first, the project's own after them
  return [ *pieces, *own ]


def _name_group(source: str, taken: Counter[str]) -> str:
  """
  Give a guideline file the name of its group of pieces.

  Args:
    source: Guideline file.
    taken: Names already given during this cutting; updated with the answer.

  Returns:
    A name no earlier file of this cutting got.
  """

  # the file's name without what every guideline file shares; a repeated name gets a number
  base = _GROUP_AFFIXES.sub("", Path(source).stem) or _BARE_GROUP
  taken[base] += 1
  name = base if taken[base] == 1 else f"{base}-{taken[base]}"

  # guard: a numbered name may itself be the plain name of another file
  if taken[base] > 1 and taken[name]:
    return _name_group(source, taken)
  if name != base:
    taken[name] += 1
  return name


def _link_enclosing(pieces: list[_Piece]) -> None:
  """
  Point the pieces of canon subsections at an enclosing piece the project adds to or changes.

  Notes:
    - Sets `note` on the pieces concerned.

  Args:
    pieces: Pieces of one group, in order, each with its path already given.
  """

  # the project's change of a section reaches whoever opens only a part of that section
  for piece in pieces:
    if (changed := [ outer for outer in piece.enclosing if outer.additions ]):
      paths = ", ".join(f"`{outer.path}`" for outer in changed)
      piece.note = f"The project also adds to or changes the enclosing section; read {paths} as well."


def _format_piece(piece: _Piece) -> str:
  """
  Compose the text of a piece's file.

  Args:
    piece: The piece.

  Returns:
    The file's text: where it comes from, the section as written, and after it the project's text that changes it.
  """

  # the head says where the text comes from and which section it is
  trail = _TRAIL_SEP.join(piece.section.trail)
  kind = "Project guideline" if piece.is_project else "Guideline"
  head = f"{kind} from `{piece.source}`" + (f", section: {trail}" if trail else "")
  if piece.is_project:
    head += f"\n{_PROJECT_WINS}"
  blocks = [ head + (f"\n{piece.note}" if piece.note else ""), piece.section.text ]

  # the project's text follows the canon it changes
  for source, section in piece.additions:
    blocks.append(f"---\n\nProject guideline from `{source}`. On a conflict with the text above, this text wins.")
    blocks.append(section.text)
  return "\n\n".join(blocks) + "\n"


def _format_case(piece: _Piece) -> str:
  """
  Compose the case a piece is listed under in the table of contents.

  Args:
    piece: The piece.

  Returns:
    The case, with a mark when the piece holds text of the project.
  """

  # Domain(runtime.jobs):
  # # How the case of a list line is chosen
  # The list of a job's guidelines holds one line per piece, and the case on that line tells the expert when to open
  # the piece. The case the section itself declares comes first, worded as the work at hand and not as the rule. A
  # section that declares none is listed by its heading, and text under no heading by the name of its file. A
  # declaration counts only ahead of the section's first text, and of several the first one counts.
  # Each project section joined to the piece may add a case of its own: the one it declares, else its heading when
  # that differs from the heading of the plugin's section. A case already on the line is not repeated, and the cases
  # of one line are separated by semicolons. A line whose piece holds any text of the project is marked as such.

  # the canon's own case leads; a section without one is told by its heading, a file without headings by its name
  section = piece.section
  cases = [ section.case or section.title or Path(piece.source).name ]

  # a project's text under another heading tells its own case too
  for _source, addition in piece.additions:
    told = addition.case or ("" if _normalize(addition.title) == _normalize(section.title) else addition.title)
    if told and told not in cases:
      cases.append(told)
  return "; ".join(cases) + (" (project)" if piece.is_project or piece.additions else "")


def _collect_groups(repo: Path, entries: list[str]) -> tuple[list[tuple[str, list[_Piece]]], list[str], list[str]]:
  """
  Group the pieces of a job's guideline files.

  An absolute entry is read as a plugin's canon, any other as a file of the project; an overlay whose canon is among
  the entries goes into the canon's group.

  Args:
    repo: Repository root the relative entries are read against.
    entries: Guideline files the job names.

  Returns:
    The groups as name and pieces, the entries that stay whole, and one warning for each of those.
  """

  # the canon file each overlay of the enabled plugins refines, as far as both are among the job's guidelines
  overlays = find_overlays(repo)
  read = { entry: _read_sections(repo / entry) for entry in dict.fromkeys(entries) }
  overlay_of = {
    canon: rel for rel, canon in overlays.items()
    if rel in read and canon in read and not read[rel][1] and not read[canon][1]
  }

  # every readable file gives one group, an overlay inside the group of its canon
  groups: list[tuple[str, list[_Piece]]] = []
  taken: Counter[str] = Counter()
  joined = set(overlay_of.values())
  for entry, ( sections, fault ) in read.items():
    # guard: a file that stays whole and an overlay told with its canon give no group of their own
    if fault or entry in joined:
      continue
    if Path(entry).is_absolute():
      overlay = overlay_of.get(entry, "")
      pieces = _build_canon_pieces(entry, sections, overlay, read[overlay][0] if overlay else [])
    else:
      pieces = [ _Piece(section, entry, is_project = True) for section in _find_piece_sections(sections) ]
    if pieces:
      groups.append(( _name_group(entry, taken), pieces ))

  # what stays whole, and why
  uncut = [ entry for entry, ( _sections, fault ) in read.items() if fault ]
  return groups, uncut, [ _NOT_CUT.format(entry, read[entry][1]) for entry in uncut ]


def cut_guidelines(repo: Path, job_dir: Path, entries: list[str]) -> tuple[list[str], list[str]]:
  """
  Cut the guideline files of a job into pieces and write them into its directory.

  The pieces come with a table of contents. A file that cannot be read as UTF-8 text stays whole, and when the pieces
  cannot be written every file does.

  Guarantees:
    - What a file has to read is never lost: it lands in the job's pieces, or its entry is returned among those that
      stay whole, with a warning that names it.
    - The table of contents is written at `INDEX_PATH` when pieces are written, and none is written when no file
      gives a piece.
    - When the pieces or their table cannot be written, every entry is returned as staying whole, each with a
      warning, and no error reaches the caller for it.

  Notes:
    - Removes the job directory's guidelines folder first, then writes the pieces there; nothing is written when no
      file gives a piece.

  Args:
    repo: Repository root the relative entries are read against.
    job_dir: Job directory the pieces are written into.
    entries: Guideline files the job names, each an absolute path or a path relative to `repo`.

  Returns:
    The entries that stay whole, and the warnings for what was not cut.
  """

  # Contract:
  # What an entry's file has to read MUST never be lost: it lands in the job's pieces, or the entry is returned among
  # those that stay whole, with a warning that names it. A file with nothing to read may appear in neither.

  # Contract:
  # The table of contents MUST be written at `INDEX_PATH` of the job directory when pieces are written, and MUST NOT
  # be written when no file gives a piece.

  # Contract:
  # When the pieces or their table cannot be written, every entry MUST be returned among those that stay whole, each
  # with a warning, and no error reaches the caller for it.

  # a job directory used again may hold the pieces of an earlier dispatch
  root = job_dir / JobIODir.GUIDELINES
  shutil.rmtree(root, ignore_errors = True)
  groups, uncut, warnings = _collect_groups(repo, entries)

  # guard: nothing to read leaves no table of contents behind
  if not groups:
    return uncut, warnings

  # every piece gets its place before any is written, because pieces name each other
  index = [ _INDEX_HEAD.format(root = root, index = job_dir / INDEX_PATH) ]
  for name, pieces in groups:
    for number, piece in enumerate(pieces, start = 1):
      piece.path = f"{name}/{number:03}.md"
    _link_enclosing(pieces)
    index.append(f"## {name}\n\n" + "".join(f"- {_format_case(piece)}: `{piece.path}`\n" for piece in pieces))

  # the pieces first and the table last; a directory that cannot be written leaves every file whole
  try:
    for name, pieces in groups:
      (root / name).mkdir(parents = True)
      for piece in pieces:
        (root / piece.path).write_text(_format_piece(piece), encoding = "utf-8")
    (job_dir / INDEX_PATH).write_text("\n".join(index), encoding = "utf-8")
  except OSError as error:
    shutil.rmtree(root, ignore_errors = True)
    whole = list(dict.fromkeys(entries))
    return whole, [
      *warnings,
      *( _NOT_CUT.format(entry, f"its pieces cannot be written: {type(error).__name__}")
         for entry in whole if entry not in uncut ),
    ]
  return uncut, warnings


def find_stale_links(repo: Path, plugin: str) -> tuple[list[dict[str, str]], list[str]]:
  """
  Find the overlay links to one plugin's canon that do not name exactly one canon section.

  Guarantees:
    - A link is judged by the same rule the cutting joins it by, so a link reported as stale is one
      `cut_guidelines` cannot join its section by.
    - An overlay or canon file that cannot be read is told in the warnings and gives no stale link.

  Args:
    repo: Repository root holding the overlays.
    plugin: Name of the plugin whose canon the overlays refine.

  Returns:
    The stale links, each naming the overlay, its heading, the link text and the canon, and the warnings for what
    could not be read or used. An overlay that does not exist is no finding.
  """

  # Contract:
  # Which canon section a link names MUST be judged by the one rule `cut_guidelines` joins it by: a link is stale
  # exactly when the cutting cannot join its section by it.

  # Contract:
  # An overlay or canon file that cannot be read MUST be told in the warnings and gives no stale link, so a file that
  # was not judged never reads as clean or as broken links.

  # the overlays of this one plugin's canon that the repository holds
  stale: list[dict[str, str]] = []
  warnings: list[str] = []
  for rel, canon_path in sorted(find_overlays(repo, plugin = plugin, warnings = warnings).items()):
    # guard: an overlay that is not there links to nothing
    if not (repo / rel).is_file():
      continue
    overlay, overlay_fault = _read_sections(repo / rel)
    canon, canon_fault = _read_sections(Path(canon_path))

    # guard: links are judged only between two readable files
    if overlay_fault or canon_fault:
      warnings.extend(
        _NOT_CUT.format(path, fault) for path, fault in ( ( rel, overlay_fault ), ( canon_path, canon_fault ) ) if fault
      )
      continue

    # a link that does not lead to exactly one section is stale
    stale.extend(
      {
        _OVERLAY: rel, _OVERLAY_HEADING: section.title, _NAMES: section.overrides,
        _CANON: f"{plugin}:{Path(canon_path).stem}",
      }
      for section in overlay if section.overrides and len(_find_named(section.overrides, canon)) != 1
    )
  return stale, warnings


def cmd_guidelines_overlay_check(argv: list[str]) -> int:
  """
  Run the `guidelines-overlay-check` command.

  Notes:
    - Prints one JSON line with the stale links and the warnings to stdout.

  Args:
    argv: Command-line arguments after the command name.

  Returns:
    The process exit code, 0.

  Raises:
    SystemExit: If the arguments do not parse.
  """

  # the verb's command line: the plugin whose overlays are checked and the repo-root override
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core guidelines-overlay-check")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--plugin", required = True)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  args = parser.parse_args(argv)

  # the one-line answer for the checkout the command works in
  stale, warnings = find_stale_links(query_repo_root(args.cwd), args.plugin)
  print(json.dumps({ _STALE: stale, _WARNINGS: warnings }, ensure_ascii = False))
  return 0
