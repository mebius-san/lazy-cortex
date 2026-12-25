#!/usr/bin/env python3

from __future__ import annotations

from typing import TypeAlias

import copy
import json
import re
import sys
import tomllib
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_files import (  # noqa: E402
  TABLE_LANGUAGE,
  TABLE_TOOL,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_atomic_write import AtomicWriter  # noqa: E402


# A value handed in for the settings table; only a string, a number, a truth value or a list of those can be written.
_Json: TypeAlias = dict | list | str | int | float | bool | None


# What became of the project settings file.
STATE_CREATED = "created"
STATE_APPENDED = "appended"
STATE_EXTENDED = "extended"
STATE_UNCHANGED = "unchanged"
STATE_ABSENT = "absent"

# Encoding of the project settings file.
_ENCODING = "utf-8"

# The header line of the settings table, a trailing comment allowed.
_HEADER = re.compile(rf"^\s*\[\s*{TABLE_LANGUAGE}\s*\.\s*{TABLE_TOOL}\s*\]\s*(#.*)?$")

# The first character of a table header line, and of a comment line.
_TABLE_OPEN = "["
_COMMENT = "#"

# The pieces of a TOML array the list extension reads: its brackets, the comma between items, the quotes of a basic
# and of a literal string, the escape of a basic string, and the line ends of the file.
_ARRAY_CLOSE = "]"
_ITEM_COMMA = ","
_BASIC_QUOTE = '"'
_LITERAL_QUOTE = "'"
_ESCAPE = "\\"
_LF = "\n"

# How many quotes in a row open and close a multi-line string.
_MULTILINE_QUOTES = 3
_CRLF = "\r\n"

# The extra indentation of the first item of an empty array written over several lines.
_ITEM_INDENT = "  "

# The settings table as an error names it.
_TABLE = f"[{TABLE_LANGUAGE}.{TABLE_TOOL}]"


# ----------------------------------------------------------------------------------------
class ProjectFileError(Exception):
  """
  Error for a project settings file whose settings table cannot be completed.
  """


# ----------------------------------------------------------------------------------------
class ProjectTable:
  """
  Writer of the markup runner's settings table in a project settings file.
  """

  def __init__(self, path: Path) -> None:
    """
    Prepare the writer for one project settings file.

    Args:
      path: The project settings file.
    """

    # the file whose settings table is completed
    self._path: Path = path

  def complete(self, values: dict[str, _Json]) -> tuple[str, tuple[str, ...]]:
    """
    Add to the settings table every given key it lacks.

    Guarantees:
      - A value the table already holds is never changed.
      - Every byte of the file outside the added lines stays as it was.
      - A file whose table cannot be completed is never written.
      - A second call with the same values writes nothing.

    Notes:
      - Reads the file, and writes it only when a key is added, replacing it in one step so it never holds a part
        of the new text.

    Args:
      values: The keys the table should hold, with the value each takes when it is missing, in the order they are
        written.

    Returns:
      What became of the file — `created`, `appended` (the table was added), `extended` (keys were added to the
      table) or `unchanged` — and the keys added, in the order of the values.

    Raises:
      ProjectFileError: If the file is not valid TOML, holds something other than a table where the settings
        table belongs, defines that table so that no key can be added to it, or a value cannot be written as
        TOML; the message names the file.
      OSError: If the file cannot be read or written.
    """

    # Contract:
    # A value the table already holds is never changed, and every byte of the file outside the added lines stays
    # as it was: the file is shared with other tools and belongs to the operator.

    # Contract:
    # A file whose table cannot be completed is never written, and a second call with the same values writes
    # nothing.

    # the text of the file as it stands, and what it holds
    exists = self._path.exists()
    text = self._path.read_text(encoding = _ENCODING) if exists else ""
    try:
      before = tomllib.loads(text)
    except ValueError as error:
      raise ProjectFileError(f"cannot read {self._path}: {error}") from error

    # the table as it stands, and the keys it lacks
    table = self._find_table(before)
    added = tuple(key for key in values if key not in table)

    # guard: a table that holds every key is left as it is
    if not added:
      return STATE_UNCHANGED, added

    # the missing keys go into the table where it stands, or into a new table at the end of the file
    lines = [ f"{key} = {self._encode(key, values[key])}" for key in added ]
    after, state = self._insert(text, lines)
    if not exists:
      state = STATE_CREATED

    # guard: the new text holds what the old text held plus the added keys, or nothing is written
    expected = copy.deepcopy(before)
    expected.setdefault(TABLE_LANGUAGE, {}).setdefault(TABLE_TOOL, {}).update({ key: values[key] for key in added })
    try:
      parsed = tomllib.loads(after)
    except ValueError as error:
      raise ProjectFileError(f"cannot add keys to {_TABLE} of {self._path}: {error}") from error
    if parsed != expected:
      raise ProjectFileError(f"cannot add keys to {_TABLE} of {self._path} without changing what it holds")

    # guard: the file gains the keys in one step, or keeps its bytes and the failure is raised
    if not AtomicWriter.write_verified(self._path, after.encode(_ENCODING)):
      raise OSError(f"cannot write {self._path}")
    return state, added

  def extend_list(self, key: str, entry: str, *, spellings: tuple[str, ...] = (), dry_run: bool = False) -> str:
    """
    Append one string to a list of the settings table.

    Guarantees:
      - Every byte of the file outside the inserted text stays as it was.
      - The edited file reads as the old one with the entry appended at the end of the list; otherwise nothing is
        written and `ProjectFileError` is raised.
      - A list that already holds the entry or another spelling of it is never written, nor is a file, table or key
        that is not there.
      - A dry run never writes and answers what the same call without it answers.

    Notes:
      - Reads the file, and writes it only when the entry is appended outside a dry run, replacing it in one step so
        it never holds a part of the new text.

    Args:
      key: Key of the list in the settings table.
      entry: The string the list must hold.
      spellings: Other strings that mean the same as the entry, so a list holding one of them needs nothing.
      dry_run: Whether to only tell what the call would do.

    Returns:
      `extended` when the entry was appended, or would be in a dry run, `unchanged` when the list already holds it
      or another spelling of it, `absent` when the file, the settings table or the key is not there.

    Raises:
      ProjectFileError: If the file is not valid TOML, holds something other than a table where the settings table
        belongs, the key holds something other than a list, or the list cannot be extended in place; the message
        names the file.
      OSError: If the file cannot be read or written.
      UnicodeDecodeError: If the file is not UTF-8.
    """

    # Contract:
    # Every byte of the file outside the inserted text stays as it was, and the edited file reads as the old one with
    # the entry appended at the end of the list; otherwise nothing is written and `ProjectFileError` is raised: the
    # file is shared with other tools and belongs to the operator.

    # Contract:
    # A list that already holds the entry or another spelling of it, and a file, table or key that is not there, are
    # never written; a dry run never writes and answers what the same call without it answers.

    # guard: a project with no settings file has no list to extend
    if not self._path.exists():
      return STATE_ABSENT

    # the text of the file as it stands, its line endings kept, and what it holds
    text = self._path.read_bytes().decode(_ENCODING)
    try:
      before = tomllib.loads(text)
    except ValueError as error:
      raise ProjectFileError(f"cannot read {self._path}: {error}") from error

    # guard: a table or key that is not there is install's to add, with the entry already in it
    table = self._find_table(before)
    if key not in table:
      return STATE_ABSENT

    # guard: only a list can take the entry
    if not isinstance(current := table[key], list):
      raise ProjectFileError(f"`{key}` of {_TABLE} in {self._path} is not a list")

    # guard: a list that holds the entry, in this spelling or another, needs nothing
    if any(spelling in current for spelling in ( entry, *spellings )):
      return STATE_UNCHANGED

    # guard: the new text holds what the old text held with the entry at the end of the list, or nothing is written
    after = self._append_item(text, key, json.dumps(entry, ensure_ascii = False))
    expected = copy.deepcopy(before)
    expected[TABLE_LANGUAGE][TABLE_TOOL][key] = [ *current, entry ]
    try:
      parsed = tomllib.loads(after) if after is not None else None
    except ValueError:
      parsed = None
    if parsed != expected:
      raise ProjectFileError(f"cannot add {entry!r} to `{key}` of {_TABLE} in {self._path} in place")

    # guard: the file gains the entry in one step, or keeps its bytes and the failure is raised
    if not dry_run and not AtomicWriter.write_verified(self._path, ( after or "" ).encode(_ENCODING)):
      raise OSError(f"cannot write {self._path}")
    return STATE_EXTENDED

  @classmethod
  def _append_item(cls, text: str, key: str, item: str) -> str | None:
    """
    Place an item at the end of an array the settings table holds under a key.

    Args:
      text: The text of the file.
      key: Key of the array in the settings table.
      item: The item as TOML text.

    Returns:
      The new text, or None when the table header, the key line or the end of the array cannot be found.
    """

    # the table runs from its header to the next table header; the key's line opens the array
    rows = text.splitlines(keepends = True)
    header = next(( index for index, row in enumerate(rows) if _HEADER.match(row) ), None)
    if header is None:
      return None
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=\s*\[")
    found = next(( index for index in range(header + 1, len(rows)) if rows[index].lstrip().startswith(_TABLE_OPEN)
                   or pattern.match(rows[index]) ), None)

    # guard: the key's line sits in the table, before the next header
    if found is None or not ( opening := pattern.match(rows[found]) ):
      return None

    # where the array closes, where its last item ends, and whether a comma follows that item
    start = sum(len(row) for row in rows[:found]) + opening.end() - 1
    scanned = cls._scan_array(text, start)
    if scanned is None:
      return None
    close, last, comma = scanned

    # an array whose closing bracket stands alone on its line gains a line of its own before that bracket
    line_start = text.rfind(_LF, 0, close) + 1
    if _LF in text[start:close] and not text[line_start:close].strip():
      return cls._append_line(text, ( start, close, line_start ), last, comma, item)

    # any other array gains the item inline: after the opening bracket, after a final comma, or after a comma added
    if last is None:
      return text[:start + 1] + item + text[start + 1:]
    if comma is not None:
      return text[:comma + 1] + f" {item}" + text[comma + 1:]
    return text[:last] + f"{_ITEM_COMMA} {item}" + text[last:]

  @staticmethod
  def _append_line(text: str, span: tuple[int, int, int], last: int | None, comma: int | None, item: str) -> str:
    """
    Place an item on a line of its own before the closing line of an array written over several lines.

    Args:
      text: The text of the file.
      span: Offsets of the opening bracket, of the closing bracket and of the start of the closing line.
      last: Offset right after the last item, or None for an empty array.
      comma: Offset of the comma after the last item, or None when it has none.
      item: The item as TOML text.

    Returns:
      The new text.
    """

    # the new line copies the indentation of the first item line, the comma style of the last item and the line end
    # of the file
    start, close, line_start = span
    body = [ row for row in text[start + 1:close].split(_LF)
             if row.strip() and not row.strip().startswith(_COMMENT) ]
    indent = body[0][:len(body[0]) - len(body[0].lstrip())] if body else \
        text[line_start:close] + _ITEM_INDENT
    ending = _CRLF if _CRLF in text else _LF
    line = f"{indent}{item}{_ITEM_COMMA if comma is not None else ''}{ending}"

    # the line goes before the closing line, and a last item without a comma gets one right after it
    edited = text[:line_start] + line + text[line_start:]
    if last is not None and comma is None:
      edited = edited[:last] + _ITEM_COMMA + edited[last:]
    return edited

  @staticmethod
  def _scan_array(text: str, start: int) -> tuple[int, int | None, int | None] | None:
    """
    Read an array from its opening bracket to its closing one.

    Args:
      text: The text of the file.
      start: Offset of the opening bracket.

    Returns:
      The offset of the closing bracket, the offset right after the last item (None for an empty array) and the
      offset of a comma after the last item (None when it has none); None when the array never closes.
    """

    # walk the characters, skipping strings and comments, counting the brackets of nested arrays
    depth = 0
    last: int | None = None
    comma: int | None = None
    index = start
    while index < len(text):
      char = text[index]

      # a comment runs to the end of its line
      if char == _COMMENT:
        end = text.find(_LF, index)
        index = len(text) if end < 0 else end
        continue

      # a string is one item piece, its quotes and escapes included
      if char in ( _BASIC_QUOTE, _LITERAL_QUOTE ):
        index = ProjectTable._skip_string(text, index)
        last, comma = index, None
        continue

      # a bracket opens or closes a level; the outermost closing one ends the array
      if char == _TABLE_OPEN:
        depth += 1
      elif char == _ARRAY_CLOSE:
        depth -= 1
        if depth == 0:
          return index, last, comma
        last, comma = index + 1, None
      elif char == _ITEM_COMMA:
        comma = index if depth == 1 else comma
      elif not char.isspace():
        last, comma = index + 1, None
      index += 1
    return None

  @staticmethod
  def _skip_string(text: str, start: int) -> int:
    """
    Find the end of a TOML string.

    Args:
      text: The text of the file.
      start: Offset of the opening quote.

    Returns:
      The offset right after the closing quote, or the end of the text when the string never closes.
    """

    # a tripled quote opens a multi-line string, which closes on the same three quotes
    quote = text[start]
    delimiter = quote * _MULTILINE_QUOTES if text.startswith(quote * _MULTILINE_QUOTES, start) else quote
    index = start + len(delimiter)
    while index < len(text):
      # an escape in a basic string takes the next character with it
      if quote == _BASIC_QUOTE and text[index] == _ESCAPE:
        index += 2
        continue
      if text.startswith(delimiter, index):
        return index + len(delimiter)
      index += 1
    return len(text)

  def _find_table(self, document: dict[str, _Json]) -> dict[str, _Json]:
    """
    Find the settings table in the parsed file.

    Args:
      document: The parsed file.

    Returns:
      The settings table; empty when the file has none.

    Raises:
      ProjectFileError: If the language table or the settings table is present but not a table.
    """

    # guard: what stands where the table of the language belongs is a table
    if not isinstance(language := document.get(TABLE_LANGUAGE, {}), dict):
      raise ProjectFileError(f"`[{TABLE_LANGUAGE}]` in {self._path} must be a table")

    # guard: what stands where the settings table belongs is a table
    if not isinstance(table := language.get(TABLE_TOOL, {}), dict):
      raise ProjectFileError(f"`{_TABLE}` in {self._path} must be a table")
    return table

  @staticmethod
  def _insert(text: str, lines: list[str]) -> tuple[str, str]:
    """
    Place key lines into the settings table of a file's text.

    Args:
      text: The text of the file.
      lines: The key lines to place.

    Returns:
      The new text, and `extended` when the lines went into a table header the file already has or `appended`
      when a new table was added at the end.
    """

    # the lines of the text, each with its own line end
    rows = text.splitlines(keepends = True)
    header = next(( index for index, row in enumerate(rows) if _HEADER.match(row) ), None)

    # with no header of its own, the table goes to the end of the file, one blank line after what is there
    if header is None:
      lead = "" if not text else ( "\n" if text.endswith("\n") else "\n\n" )
      return text + lead + "\n".join([ _TABLE, *lines ]) + "\n", STATE_APPENDED

    # the table runs to the next table header; the keys follow its last line that is neither blank nor a comment
    end = next(( index for index in range(header + 1, len(rows)) if rows[index].lstrip().startswith(_TABLE_OPEN) ),
               len(rows))
    last = max(( index for index in range(header, end)
                 if rows[index].strip() and not rows[index].lstrip().startswith(_COMMENT) ), default = header)

    # a last line without a line end gets one before the keys follow it
    if not rows[last].endswith("\n"):
      rows[last] += "\n"
    rows[last + 1:last + 1] = [ line + "\n" for line in lines ]
    return "".join(rows), STATE_EXTENDED

  def _encode(self, key: str, value: _Json) -> str:
    """
    Write a value as a TOML value.

    Args:
      key: Key the value belongs to, named in the error.
      value: The value.

    Returns:
      The TOML text of the value.

    Raises:
      ProjectFileError: If the value is none or a mapping, which a TOML value in one line cannot hold.
    """

    # a truth value is told from a number first, as it is a number to the interpreter
    if isinstance(value, bool):
      return json.dumps(value)

    # a string and a number are written alike in JSON and in TOML
    if isinstance(value, ( str, int, float )):
      return json.dumps(value, ensure_ascii = False)

    # a list is written item by item
    if isinstance(value, list):
      return "[" + ", ".join(self._encode(key, item) for item in value) + "]"
    raise ProjectFileError(f"`{key}` cannot be written to {_TABLE} of {self._path}: TOML has no form for {value!r}")
