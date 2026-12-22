from __future__ import annotations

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
import wiki_job_response as _job_response  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from textfile import TextFile  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Operation keys of the structure protocol's result format.
_OP = "op"
_OP_ENTER = "enter"
_OP_UPDATE = "update"
_OP_REMOVE = "remove"
_OP_PATH = "path"
_OP_DESCRIPTION = "description"

# One map entry: indentation, the bullet, the path with or without backticks, the separator, the description.
_ENTRY = re.compile(r"^(?P<indent> *)- (?P<tick>`?)(?P<path>\S+?)(?P=tick) — (?P<description>.*)$")
_G_INDENT = "indent"
_G_TICK = "tick"
_G_PATH = "path"
_G_DESCRIPTION = "description"
_INDENT_STEP = "  "
_SEP = " — "
_DIR_SUFFIX = "/"
_NL = "\n"


# ----------------------------------------------------------------------------------------
class StructureMap:
  """
  Editor of the project-structure map's text.

  Turns a batch of enter, update and remove operations on described paths into the map's new text, and repairs
  entries left on the top level that a described parent directory should hold. Each entry is a line
  `<indent>- <path> — <description>`, the path written plain or in backticks; a directory entry may write its
  path with or without the trailing slash. A directory's entries nest one level under it, and siblings follow
  the order of their paths. The file on disk is never written — the caller receives the text and lands it.

  Guarantees:
    - A batch that is refused leaves no partial result: a `JobRefusedError` is raised and no text is returned.
    - An unknown operation, or an operation whose anchor entry is absent or occurs more than once, is refused as a
      technical failure, except a remove of an absent entry the caller asked to drop.
    - A missing map is refused as a logical failure and is never recreated.
  """

  # Contract:
  # A batch is applied whole or not at all. When any move or operation is refused,
  # the caller receives a `JobRefusedError` and no map text.

  # Contract:
  # An unknown operation, and an operation whose anchor entry is absent from the map
  # or occurs in it more than once, are refused with the technical category. The one exception is a
  # remove of an absent entry when the caller asks to drop such removes: it is dropped, never refused.

  # Contract:
  # A missing map file is refused with the logical category, never the technical one,
  # and the map is never recreated.

  def __init__(self, *, path: Path) -> None:
    """
    Bind the editor to one map file.

    Args:
      path: Path of the map file the operations apply to.
    """
    # the map file the operations apply to
    self._path = Path(path)

  def apply(self,
            operations: list[dict],
            *,
            moves: list[tuple[str, str]] | None = None,
            drop_absent_removes: bool = False) -> str:
    """
    Return the map text after the directory moves and the operations are applied.

    Guarantees:
      - The entry of a moved directory keeps its description under the new directory path.
      - A path written in backticks and the same path written plain are one entry for every operation and move; an
        edited line keeps its own spelling and a new line is written plain.

    Notes:
      - The map file is only read; writing the result is the caller's job.

    Args:
      operations: Operations in order; each carries an `op` of enter, update or remove, a `path`, and for enter
        and update a `description`.
      moves: Pairs of old and new directory prefixes, applied before the operations.
      drop_absent_removes: Whether a remove of a path with no entry is dropped instead of refused, as for the old
        paths of a rename.

    Returns:
      The complete new map text.

    Raises:
      JobRefusedError: With the logical category when the map file is missing; with the technical category when an
        operation is unknown or an entry it anchors to is absent or occurs more than once, except a remove of an
        absent entry when `drop_absent_removes` is set.

    """

    # Contract:
    # The entry of a moved directory carries its description over unchanged
    # to the new directory path.

    # Contract:
    # A map line may write its path in backticks or plain; the two spellings are one entry for every
    # operation and directory move, so an operation naming the plain path finds a backticked line.
    # A line edited by an update, a re-entry or a directory move keeps its own spelling; a line that
    # did not exist before is written plain.

    # Domain(wiki.structure):
    # # Where a map entry goes
    # A map entry sits under the nearest entry that describes one of its parent directories, one level of
    # indentation deeper, and an entry with no such parent sits at the top level. Among the entries under one
    # parent the order is the order of their paths, the same order a full rebuild produces, so an incremental
    # change and a rebuild agree on where a line belongs. Removing an entry removes that one line: the entries
    # under it leave only by their own removal. The map is never repaired by guesswork — an entry an operation
    # would anchor to that appears more than once stops the write, and a missing map is never recreated, since
    # one incremental entry would present a single path as the whole repository.
    # When a directory is renamed, the version history reports only the files that moved, so the directory's
    # own entry would keep naming a path that no longer exists while the new directory went undescribed. The
    # entry of a vanished directory therefore follows the rename to its new name, description and all. A file of
    # that directory which never had an entry of its own leaves nothing to remove, so its removal is dropped
    # rather than stopping the rename.
    # A line may write its path in backticks or plain, and the two spellings are one and the same entry: every
    # lookup — updating, removing, entering, finding a parent, moving a directory — reads the path without the
    # backticks. Changing a line, whether its description, a re-entry or a directory move, keeps the spelling that
    # line already has, so a map written by hand in either style is never restyled behind its author's back; a
    # line that did not exist before is written plain. Maps are not converted: a line in backticks is simply found.
    # A directory's entry may also write its path without the trailing slash; it is still the parent of every path
    # under that directory, and it keeps that spelling when the directory moves.

    # guard: a missing map is never recreated
    if not self._path.is_file():
      raise _job_response.JobRefusedError(
        category = _job_response.CATEGORY_LOGICAL, reason = f"structure map not found: {self._path}",
      )

    # the map's current lines are what every operation edits
    lines = TextFile(path = self._path).read().splitlines()

    # a vanished directory's entry moves first, so the entries entered below nest under its new name
    for old_dir, new_dir in moves or []:
      self._move_dir(lines, old_dir, new_dir)

    # each operation edits the line list; a refusal anywhere refuses the whole batch
    for operation in operations:
      kind = operation.get(_OP)
      path = str(operation.get(_OP_PATH, ""))
      description = str(operation.get(_OP_DESCRIPTION, ""))
      if kind == _OP_ENTER:
        self._enter(lines, path, description)
      elif kind == _OP_UPDATE:
        index = self._index_of(lines, path)
        lines[index] = self._rerender(lines[index], path, description)
      elif kind == _OP_REMOVE:
        # guard: a remove the caller asked to drop when its entry is absent leaves nothing to remove
        if drop_absent_removes and self._count(lines, path) == 0:
          continue
        del lines[self._index_of(lines, path)]
      else:
        raise _job_response.JobRefusedError(
          category = _job_response.CATEGORY_TECHNICAL, reason = f"unknown map operation: {kind!r}",
        )

    # the map is line-oriented and ends with a newline
    return _NL.join(lines) + _NL

  def relocate(self) -> tuple[str, list[str]]:
    """
    Return the map text with every top-level entry that has a described parent directory moved under it.

    Repairs entries that an older release left on the top level. The map file is only read; writing the result
    is the caller's job.

    Guarantees:
      - Running the repair on its own result moves nothing and returns the same text.
      - Descriptions and the spelling of every path stay as they were.
      - An entry with no described parent directory stays where it is.

    Returns:
      The complete new map text and the paths of the moved entries, in the order they were moved.

    Raises:
      JobRefusedError: With the logical category when the map file is missing; with the technical category when an
        entry a moved line anchors to occurs more than once.
    """

    # Contract:
    # The repair is idempotent: applied to its own result it moves nothing and returns the same text,
    # so a caller that checks for pending work stops finding any after one run.

    # Contract:
    # The repair never rewrites operator content: the description and the path spelling of every entry
    # come back exactly as they were, and only the position of an entry changes.

    # Domain(wiki.structure):
    # # Repairing entries left on the top level
    # Older releases could not see a parent directory whose entry wrote its path in backticks or without the
    # trailing slash, and put the entries under it on the top level. The repair moves each top-level entry that has
    # a described parent directory under the nearest one, with the entries nested under it, to the place among the
    # parent's entries that the order of their paths gives. Descriptions and the spelling of every path stay as
    # they were, an entry with no described parent stays where it is, and a map with nothing to move comes back
    # unchanged, so the repair can run any number of times.

    # guard: a missing map is never recreated
    if not self._path.is_file():
      raise _job_response.JobRefusedError(
        category = _job_response.CATEGORY_LOGICAL, reason = f"structure map not found: {self._path}",
      )

    # the map's current lines are what the repair edits
    lines = TextFile(path = self._path).read().splitlines()

    # each pass moves one misplaced entry with its subtree; a moved entry never returns to the top level
    moved: list[str] = []
    while (index := self._misplaced(lines)) is not None:
      end = self._subtree_end(lines, index)
      path = self._path_at(lines, index)
      block = lines[index:end]
      del lines[index:end]
      indent, position = self._place(lines, path)
      lines[position:position] = [ indent + line for line in block ]
      moved.append(path)

    # the map is line-oriented and ends with a newline
    return _NL.join(lines) + _NL, moved

  def _misplaced(self, lines: list[str]) -> int | None:
    """
    Find the first top-level entry that belongs under a described parent directory.

    A parent that lies inside the entry's own subtree cannot hold it, so such an entry is not misplaced.

    Args:
      lines: Map lines.

    Returns:
      Line index of the entry, or None when no top-level entry is misplaced.
    """
    # a parent inside the entry's own subtree cannot hold it, so such an entry stays
    for index, match in self._entries(lines):
      if match.group(_G_INDENT):
        continue
      parent = self._parent(lines, match.group(_G_PATH))
      if parent is not None and not index <= parent < self._subtree_end(lines, index):
        return index
    return None

  def _move_dir(self, lines: list[str], old_dir: str, new_dir: str) -> None:
    """
    Carry the entries of a renamed directory over to its new path, descriptions and path spelling intact.

    Args:
      lines: Map lines, edited in place.
      old_dir: Directory path, with trailing slash, that no longer exists.
      new_dir: Directory path, with trailing slash, that replaces it.
    """
    # every directory entry at or under the vanished directory, parents before children; the vanished directory's
    # own entry may be written without its trailing slash, and its new path keeps that spelling
    moved = [
      (index, self._moved_path(match.group(_G_PATH), old_dir, new_dir), match.group(_G_DESCRIPTION),
       match.group(_G_TICK))
      for index, match in self._entries(lines)
      if match.group(_G_PATH) + _DIR_SUFFIX == old_dir
      or (match.group(_G_PATH).endswith(_DIR_SUFFIX) and match.group(_G_PATH).startswith(old_dir))
    ]

    # guard: nothing to move, or the new directory is already described
    if not moved or any(self._count(lines, path) for _, path, _, _ in moved):
      return

    # drop the old lines bottom-up, then enter each under its new name, parents first, in its own spelling
    for index, _, _, _ in sorted(moved, reverse = True):
      del lines[index]
    for _, path, description, tick in sorted(moved, key = lambda item: len(item[1])):
      self._enter(lines, path, description, tick = tick)

  @staticmethod
  def _moved_path(path: str, old_dir: str, new_dir: str) -> str:
    """
    Name a directory entry's path after its directory moved, in the entry's own spelling.

    Args:
      path: Path of an entry at or under the old directory, with or without its trailing slash.
      old_dir: Directory path, with trailing slash, that no longer exists.
      new_dir: Directory path, with trailing slash, that replaces it.

    Returns:
      The path under the new directory; the old directory's own entry written without the slash keeps it off.
    """
    # the old directory's own entry written without the slash names the new directory without it too
    if path + _DIR_SUFFIX == old_dir:
      return new_dir.removesuffix(_DIR_SUFFIX)
    return new_dir + path[len(old_dir):]

  def _enter(self, lines: list[str], path: str, description: str, *, tick: str = "") -> None:
    """
    Describe a path in the map, at its place under the nearest described parent directory.

    Args:
      lines: Map lines, edited in place.
      path: Path to describe.
      description: Description of the path.
      tick: Backtick written around a new line's path, or empty for a plain path; an existing line keeps its own.

    Raises:
      JobRefusedError: With the technical category when an entry the new line anchors to occurs more than once.
    """
    # a path already described exactly once is updated in place rather than described twice
    if self._count(lines, path) == 1:
      index = self._index_of(lines, path)
      lines[index] = self._rerender(lines[index], path, description)
      return

    # a new line goes where its parent and its siblings place it
    indent, position = self._place(lines, path)
    lines.insert(position, self._render(indent, path, description, tick = tick))

  def _place(self, lines: list[str], path: str) -> tuple[str, int]:
    """
    Find where an entry for a path belongs, under its nearest described parent directory.

    Args:
      lines: Map lines.
      path: Path of the entry to place.

    Returns:
      The indentation of the new line and the index it is inserted at.

    Raises:
      JobRefusedError: With the technical category when an entry the new line anchors to occurs more than once.
    """
    # the nearest described parent directory decides the depth and the sibling set
    parent = self._parent(lines, path)
    if parent is None:
      indent = ""
      start, end = 0, len(lines)
    else:
      # the parent is an anchor too: a duplicated parent entry refuses the write
      self._index_of(lines, self._path_at(lines, parent))
      indent = self._indent(lines[parent]) + _INDENT_STEP
      start, end = parent + 1, self._subtree_end(lines, parent)

    # insert before the first sibling whose path sorts after the new one, else after the parent's subtree;
    # a top-level entry with no later sibling goes right after the last entry line, ahead of any trailing
    # lines that are not entries
    position = end
    for index in range(start, end):
      match = _ENTRY.match(lines[index])
      # only the parent's direct children are siblings; any other line is passed over
      if match is None or match.group(_G_INDENT) != indent:
        continue
      if match.group(_G_PATH) > path:
        # the sibling the line goes before is the anchor: a duplicated anchor refuses the write
        self._index_of(lines, match.group(_G_PATH))
        position = index
        break
    if parent is None and position == end:
      position = self._last_entry(lines) + 1
    return indent, position

  def _parent(self, lines: list[str], path: str) -> int | None:
    """
    Find the nearest described directory that contains a path.

    A directory entry counts whether its path is written with or without the trailing slash. An entry that names
    the path's own directory in the other spelling is the path itself, never its parent.

    Args:
      lines: Map lines.
      path: Path whose parent is sought.

    Returns:
      Line index of the deepest described directory entry above the path, or None when there is none.
    """
    best: int | None = None
    best_length = -1

    # the longest described directory the path lies under, its entry written with or without the trailing slash;
    # an entry naming the path's own directory in the other spelling is the path itself, never its parent
    own = path.rstrip(_DIR_SUFFIX)
    for index, match in self._entries(lines):
      candidate = match.group(_G_PATH).rstrip(_DIR_SUFFIX)
      if candidate and candidate != own and path.startswith(candidate + _DIR_SUFFIX):
        if len(candidate) > best_length:
          best, best_length = index, len(candidate)
    return best

  def _subtree_end(self, lines: list[str], parent: int) -> int:
    """
    Find where the entries nested under a directory entry end.

    Args:
      lines: Map lines.
      parent: Line index of the directory entry.

    Returns:
      Index of the first line after the directory's nested entries.
    """
    depth = len(self._indent(lines[parent]))

    # the subtree runs over the following entries indented deeper than the parent
    end = parent + 1
    while end < len(lines):
      match = _ENTRY.match(lines[end])
      # a non-entry line or an entry at the parent's depth or shallower closes the subtree
      if match is None or len(match.group(_G_INDENT)) <= depth:
        break
      end += 1
    return end

  def _last_entry(self, lines: list[str]) -> int:
    """
    Find the last entry line of the map.

    Args:
      lines: Map lines.

    Returns:
      Index of the last entry line, or of the last line when the map holds no entry.
    """
    # the index of the last entry line, or of the last line when the map holds no entry yet
    indexes = [ index for index, _ in self._entries(lines) ]
    return indexes[-1] if indexes else len(lines) - 1

  def _index_of(self, lines: list[str], path: str) -> int:
    """
    Locate the one entry that describes a path.

    Args:
      lines: Map lines.
      path: Path of the entry.

    Returns:
      Line index of the entry.

    Raises:
      JobRefusedError: With the technical category when the entry is absent or occurs more than once.
    """
    count = self._count(lines, path)

    # guard: an entry an operation anchors to must appear exactly once
    if count != 1:
      raise _job_response.JobRefusedError(
        category = _job_response.CATEGORY_TECHNICAL,
        reason = f"entry {path!r} {'is absent from' if count == 0 else 'occurs more than once in'} the map",
      )
    return next(index for index, match in self._entries(lines) if match.group(_G_PATH) == path)

  def _count(self, lines: list[str], path: str) -> int:
    """
    Count the entries that describe a path.

    Args:
      lines: Map lines.
      path: Path of the entries.

    Returns:
      Number of matching entries.
    """
    return sum(1 for _, match in self._entries(lines) if match.group(_G_PATH) == path)

  @staticmethod
  def _path_at(lines: list[str], index: int) -> str:
    """
    Read the path of the entry on a line.

    Args:
      lines: Map lines.
      index: Line index.

    Returns:
      The entry's path, or an empty string when the line is not an entry.
    """
    match = _ENTRY.match(lines[index])
    return match.group(_G_PATH) if match is not None else ""

  @staticmethod
  def _entries(lines: list[str]) -> list[tuple[int, re.Match[str]]]:
    """
    List the entry lines of the map.

    Args:
      lines: Map lines.

    Returns:
      Pairs of line index and parsed entry, in line order; lines that are not entries are skipped.
    """
    return [ (index, match) for index, line in enumerate(lines) if (match := _ENTRY.match(line)) is not None ]

  @staticmethod
  def _indent(line: str) -> str:
    """
    Read the indentation of an entry line.

    Args:
      line: Map line.

    Returns:
      The line's leading indentation, or an empty string when the line is not an entry.
    """
    match = _ENTRY.match(line)
    return match.group(_G_INDENT) if match is not None else ""

  @classmethod
  def _rerender(cls, line: str, path: str, description: str) -> str:
    """
    Format a new description onto an existing entry line, keeping its indentation and path spelling.

    Args:
      line: The existing entry line.
      path: Path the entry describes, without backticks.
      description: New description of the path.

    Returns:
      The rewritten entry line.
    """
    # the line's own backticks, if any, wrap the path again
    match = _ENTRY.match(line)
    tick = match.group(_G_TICK) if match is not None else ""
    return cls._render(cls._indent(line), path, description, tick = tick)

  @staticmethod
  def _render(indent: str, path: str, description: str, *, tick: str = "") -> str:
    """
    Format one map entry line.

    Args:
      indent: Leading indentation of the entry.
      path: Path the entry describes, without backticks.
      description: Description of the path; surrounding whitespace is dropped.
      tick: Backtick written around the path, or empty for a plain path.

    Returns:
      The entry line.
    """
    return f"{indent}- {tick}{path}{tick}{_SEP}{description.strip()}"
