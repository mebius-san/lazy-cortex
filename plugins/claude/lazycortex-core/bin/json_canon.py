"""
The one writer of operator-visible JSON config files in the canonical layout of the JSON canon.
"""
from __future__ import annotations

import json

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# limit: the JSON canon's default limit (core cannot read lazycortex-data settings), pass it in if a project differs
LINE_LIMIT = 117

# The pieces of the canonical layout.
_INDENT = "  "
_NEWLINE = "\n"
_MEMBER_COLON = ": "
_ITEM_JOINER = ", "
_ITEM_BREAK = ",\n"
_ARRAY_BRACKETS = 2
_EMPTY_OBJECT = "{}"
_EMPTY_ARRAY = "[]"


def render_canonical_json(data: object, *, ensure_ascii: bool = True) -> str:
  """
  Render data as the text of a JSON config file in the canonical layout.

  Guarantees:
    - The text is in the canonical layout whatever layout the data came from: a two-space indent, a non-empty
      object over several lines with one member per line, no trailing commas, exactly one newline at the end,
      an empty object or array inline, and members in the order given.
    - An array of only primitive values is written on one line when it fits the line limit, and takes one item
      per line otherwise.
    - The text parses back to the same data.
    - Data with a non-string object key yields no text.

  Args:
    data: The value to render; objects, arrays and primitive values JSON can represent.
    ensure_ascii: Whether non-ASCII text is written as unicode escapes; raw otherwise.

  Returns:
    The canonical text of the document, ending with one newline.

  Raises:
    TypeError: If an object key is not a string, or a value cannot be represented in JSON.
  """

  # Contract:
  # The text is the canonical layout of the JSON canon, whatever layout the data came from: a two-space indent;
  # a non-empty object over several lines, one member per line, as `"key": value`; no trailing commas; exactly
  # one newline at the end; an empty object or array inline as `{}` or `[]`; members in the order given.
  # An array of only primitive values is written on one line, items joined by `, `, when its column plus two
  # plus the length of the joined items stays within `LINE_LIMIT`, a comma after the array not counted;
  # otherwise it takes one item per line. The text parses back to the same data.

  # Contract:
  # An object key that is not a string raises `TypeError`; no text is returned for such data.

  # the document starts in the first column of its first line and ends with one newline
  return _render_value(data, 0, 0, ensure_ascii) + _NEWLINE


def write_canonical_json(path: Path, data: object, *,
                         ensure_ascii: bool = True,
                         narrows_only: bool = False) -> None:
  """
  Write data to a JSON config file in the canonical layout.

  Guarantees:
    - The file holds exactly the text `render_canonical_json` returns for the same arguments.
    - The file replaces any earlier one in one atomic step, so a reader never sees a half-written file,
      whenever the directory accepts a temporary file beside it. When the directory refuses it with a
      `PermissionError` and the file already exists, the content is rewritten in place instead: a failed write
      restores the previous bytes, but a concurrent reader may see a partial write meanwhile.
    - The parent directory exists after the call.

  Args:
    path: The file to write; its parent directory is created when missing.
    data: The value to write; objects, arrays and primitive values JSON can represent.
    ensure_ascii: Whether non-ASCII text is written as unicode escapes; raw otherwise.
    narrows_only: Whether the caller vouches that the new content gives a session nothing it does not have
      already, so that a routine may write it to a file that grants rights.

  Raises:
    TypeError: If an object key is not a string, or a value cannot be represented in JSON.
    RightsWriteError: If a routine's process writes a file that grants rights without `narrows_only`.
    OSError: If the file or its parent directory cannot be written.
  """

  # Contract:
  # The file holds exactly the text `render_canonical_json` returns for the same arguments, and the parent
  # directory is created when missing. The file replaces any earlier one in one atomic step, so a reader never
  # sees a half-written file, whenever the directory accepts a temporary file beside it. When the directory
  # refuses it with a `PermissionError` and the file already exists, the content is rewritten in place instead:
  # a failed write restores the previous bytes, but a concurrent reader may see a partial write meanwhile.

  # the canonical text replaces the file in one atomic step
  text = render_canonical_json(data, ensure_ascii = ensure_ascii)
  runtime_state.atomic_write_text(path, text, narrows_only = narrows_only)


def _render_value(value: object, depth: int, column: int, ensure_ascii: bool) -> str:
  """
  Render one JSON value in the canonical layout.

  Args:
    value: The value to render.
    depth: Nesting level of the value, in indent units.
    column: Column where the value starts on its line.
    ensure_ascii: Whether non-ASCII text is written as unicode escapes.

  Returns:
    The text of the value, spanning several lines when it is an object or a long array.

  Raises:
    TypeError: If an object key is not a string, or a value cannot be represented in JSON.
  """
  # an object or an array is laid out by its own rule; any other value is spelled as JSON spells it
  if isinstance(value, dict):
    return _render_object(value, depth, ensure_ascii)
  if isinstance(value, ( list, tuple )):
    return _render_array(value, depth, column, ensure_ascii)
  return json.dumps(value, ensure_ascii = ensure_ascii)


def _render_object(members: dict, depth: int, ensure_ascii: bool) -> str:
  """
  Render a JSON object with one member per line.

  Args:
    members: The object to render.
    depth: Nesting level of the object, in indent units.
    ensure_ascii: Whether non-ASCII text is written as unicode escapes.

  Returns:
    The text of the object, `{}` when it has no members.

  Raises:
    TypeError: If a key is not a string, or a value cannot be represented in JSON.
  """
  # guard: an empty object stays on its line
  if not members:
    return _EMPTY_OBJECT

  # every member takes a line of its own, one level deeper than the object
  inner = _INDENT * (depth + 1)
  lines = []
  for key, value in members.items():
    # guard: JSON names a member only by a string
    if not isinstance(key, str):
      raise TypeError(f"JSON object keys must be strings, not {type(key).__name__}")
    head = inner + json.dumps(key, ensure_ascii = ensure_ascii) + _MEMBER_COLON
    lines.append(head + _render_value(value, depth + 1, len(head), ensure_ascii))
  return "{" + _NEWLINE + _ITEM_BREAK.join(lines) + _NEWLINE + _INDENT * depth + "}"


def _render_array(items: list | tuple, depth: int, column: int, ensure_ascii: bool) -> str:
  """
  Render a JSON array on one line when it holds only primitive values and fits, else one item per line.

  Args:
    items: The array to render.
    depth: Nesting level of the array, in indent units.
    column: Column where the array starts on its line.
    ensure_ascii: Whether non-ASCII text is written as unicode escapes.

  Returns:
    The text of the array, `[]` when it has no items.

  Raises:
    TypeError: If an item holds a non-string object key or a value that cannot be represented in JSON.
  """
  # guard: an empty array stays on its line
  if not items:
    return _EMPTY_ARRAY

  # an array of plain values that fits the line limit at its column stays on one line
  if not any(isinstance(item, ( dict, list, tuple )) for item in items):
    joined = _ITEM_JOINER.join(json.dumps(item, ensure_ascii = ensure_ascii) for item in items)
    if column + _ARRAY_BRACKETS + len(joined) <= LINE_LIMIT:
      return "[" + joined + "]"

  # every other array takes one item per line, one level deeper than the array
  inner = _INDENT * (depth + 1)
  lines = [ inner + _render_value(item, depth + 1, len(inner), ensure_ascii) for item in items ]
  return "[" + _NEWLINE + _ITEM_BREAK.join(lines) + _NEWLINE + _INDENT * depth + "]"
