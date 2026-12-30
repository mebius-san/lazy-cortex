"""
Links that lead to a moved document, rewritten in documents that stay where they are.
"""
from __future__ import annotations

import os
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import quote, unquote

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable, Iterable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# A wikilink's opening and its target, up to the display text, the anchor or the closing brackets.
_WIKILINK_RE = re.compile(r"(\[\[)([^\[\]|#\\\n]+)")
# A relative link's opening and its target: an inline link or a reference definition, in angle brackets or bare. A
# bare target may hold balanced parentheses, one deep.
_LINK_RE = re.compile(
    r"(\]\(<|\]:[ \t]*<)([^<>\r\n]+)"
    r"|(\]\(|\]:[ \t]+)((?:[^()<>\s]|\([^()\s]*\))+)")
# A link target that names a place outside the file tree: a scheme, a root path or a bare anchor.
_FOREIGN_TARGET_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|/|#")
# An inline code span: a backtick run, the shortest text, and a closing run of the same length.
_CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)")
_ANCHOR = "#"
_PERCENT = "%"


# ----------------------------------------------------------------------------------------
class LinkMap:
  """
  The places a set of moved paths had and get, and the rewriting of links between them.
  """

  def __init__(self, settings_root: Path, roots: Iterable[Path], places: dict[Path, Path]) -> None:
    """
    Keep the moves and the folders a wikilink may be written from.

    Args:
      settings_root: The settings root, from which a new wikilink target is spelled.
      roots: The folders an existing wikilink target may be spelled from, the first match winning.
      places: Each moved file or folder with its new path. A file inside a moved folder that is itself renamed has an
        entry of its own.
    """
    # where links are read from and written to
    self._settings_root = settings_root
    self._roots = tuple(roots)
    self._places = { _in_one_form(old): new for old, new in places.items() }


  def map_path(self, path: Path) -> Path:
    """
    Name the place a path has after the moves.

    Args:
      path: The path before the moves.

    Returns:
      The path after them; the path itself when no move touches it.
    """
    # places are compared in one Unicode form; what follows a moved folder keeps its own spelling
    plain = _in_one_form(path)

    # a renamed note has an entry of its own, which wins over the folder it lies in
    if plain in self._places:
      return self._places[plain]
    return next(( new.joinpath(*path.parts[len(old.parts):]) for old, new in self._places.items()
                  if plain.is_relative_to(old) ), path)


  def relink(self, text: str, doc: Path) -> str:
    """
    Point every link of one document that leads to a moved file at the file's new place.

    Notes:
      - Reads the disk to tell which file a link names, so it must run before the moves.

    Args:
      text: The document's text.
      doc: The document's path, which no move changes.

    Returns:
      The text with those links rewritten; text in code fences and in inline code stays as written.

    Raises:
      OSError: When the file system cannot be asked about a link's target.
    """
    # one wikilink, its opening replayed
    def _wiki(match: re.Match) -> str:
      return f"{match[1]}{self._swap_wiki(match[2])}"

    # one relative link, in whichever of its two shapes
    def _relative(match: re.Match) -> str:
      opening, target = ( part for part in match.groups() if part )
      return f"{opening}{self._swap_relative(target, doc)}"

    # code quotes links and never makes one
    lines = pilot_frontmatter.split_lines(text, keepends = True)
    return "".join(
        line if fenced else _sub_prose(_LINK_RE, _relative, _sub_prose(_WIKILINK_RE, _wiki, line))
        for line, fenced in zip(lines, pilot_frontmatter.fenced_lines(lines), strict = True)
    )


  def _swap_wiki(self, raw: str) -> str:
    """
    Spell a wikilink target after the moves.

    Args:
      raw: The target as written, blanks around it and a `.md` suffix included.

    Returns:
      The new spelling from the settings root; the target as given when it names no moved file.

    Raises:
      OSError: When the file system cannot be asked about a link's target.
    """
    # targets are compared in one Unicode form; a file system may hand a name out decomposed
    # waiver: the form name is a literal the standard library types as one
    target = unicodedata.normalize("NFC", raw.strip())
    has_suffix = target.endswith(pilot_keys.MD_SUFFIX)

    # the file the target names today decides: a target with no folder in it follows its note by name alone
    for root in self._roots:
      for name in ( target, f"{target}{pilot_keys.MD_SUFFIX}" ):
        # guard: a target that names nothing from this root may name something from the next
        if "/" not in target or not ( path := root / name ).is_file():
          continue
        new = self.map_path(path)
        spelled = new.relative_to(self._settings_root).as_posix() if new != path else None
        if spelled is None:
          return raw
        return raw.replace(raw.strip(), spelled if has_suffix or name == target
                           else spelled.removesuffix(pilot_keys.MD_SUFFIX))
    return raw


  def _swap_relative(self, target: str, doc: Path) -> str:
    """
    Spell a relative link target after the moves.

    Args:
      target: The target as written, an anchor included.
      doc: The document the link stands in.

    Returns:
      The new target; the target as given when it names no moved file.

    Raises:
      OSError: When the file system cannot be asked about a link's target.
    """
    # guard: a link out of the file tree names no moved file
    if _FOREIGN_TARGET_RE.match(target):
      return target
    raw, hash_sign, anchor = target.partition(_ANCHOR)
    linked = Path(os.path.normpath(doc.parent / unquote(raw)))
    new = self.map_path(linked)

    # guard: the named file stays, or there is none
    if new == linked or not linked.exists():
      return target
    rel = os.path.relpath(new, doc.parent).replace(os.sep, "/")
    return f"{quote(rel) if _PERCENT in raw else rel}{hash_sign}{anchor}"


def _in_one_form(path: Path) -> Path:
  """
  Spell a path in the composed Unicode form.

  Args:
    path: The path, as a file system or a link spells it.

  Returns:
    The same path composed.
  """
  # waiver: the form name is a literal the standard library types as one
  return Path(unicodedata.normalize("NFC", str(path)))


def _sub_prose(pattern: re.Pattern, swap: Callable[[re.Match], str], line: str) -> str:
  """
  Substitute a pattern in one line outside its inline code spans.

  Args:
    pattern: The pattern to look for.
    swap: Called with each match; returns the text to put in its place.
    line: The line, with or without its line ending.

  Returns:
    The line with every match that starts outside a code span substituted.
  """
  # walk the line from one match or code span to the next, whichever starts first
  out: list[str] = []
  done = 0
  while ( match := pattern.search(line, done) ) is not None:
    span = _CODE_SPAN_RE.search(line, done)
    if span is not None and span.start() < match.start():
      out.append(line[done:span.end()])
      done = span.end()
    else:
      out.extend(( line[done:match.start()], swap(match) ))
      done = match.end()

  # what follows the last match has nothing to substitute
  return "".join([ *out, line[done:] ])
