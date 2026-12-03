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

# Encoding of the project settings file.
_ENCODING = "utf-8"

# The header line of the settings table, a trailing comment allowed.
_HEADER = re.compile(rf"^\s*\[\s*{TABLE_LANGUAGE}\s*\.\s*{TABLE_TOOL}\s*\]\s*(#.*)?$")

# The first character of a table header line, and of a comment line.
_TABLE_OPEN = "["
_COMMENT = "#"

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
