"""
The JSON object a verb takes on stdin, read field by field.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# Any value a JSON document can hold.
type JsonValue = dict[str, JsonValue] | list[JsonValue] | str | int | float | bool | None

# How the whole input is named in a refusal.
_ROOT_NAME = "stdin"
# How many paths name a move: the old one and the new one.
_PAIR_SIZE = 2


# ----------------------------------------------------------------------------------------
class JsonInputError(ValueError):
  """
  Refusal of an input that is not the object a verb documents.

  The message names the field and what it has to be.
  """


# ----------------------------------------------------------------------------------------
class JsonInput:
  """
  One JSON object of a verb's input, whose fields are checked as they are read.

  Attributes:
    name: How the object is named in a refusal.
  """

  def __init__(self, data: JsonValue, name: str = _ROOT_NAME) -> None:
    """
    Take one decoded value as an object.

    Args:
      data: The decoded value.
      name: How the object is named in a refusal.

    Raises:
      JsonInputError: When the value is not an object.
    """
    # guard: a list or a bare value has no fields to read
    if not isinstance(data, dict):
      raise JsonInputError(f"{name} is not a JSON object")
    self._data = data
    self.name = name

  @classmethod
  def from_stdin(cls) -> JsonInput:
    """
    Read the whole of stdin as one object.

    Returns:
      The object.

    Raises:
      JsonInputError: When stdin holds no JSON object.
    """
    try:
      return cls(json.loads(sys.stdin.read()))
    except json.JSONDecodeError as error:
      raise JsonInputError(f"{_ROOT_NAME} is not JSON: {error}") from error
    except UnicodeDecodeError as error:
      raise JsonInputError(f"{_ROOT_NAME} is not UTF-8 text: {error}") from error

  def read_text(self, key: str) -> str:
    """
    Read a required string, which may be empty.

    Args:
      key: The field.

    Returns:
      The string.

    Raises:
      JsonInputError: When the field is missing or not a string.
    """
    value = self._data.get(key)
    if not isinstance(value, str):
      raise self._refusal(key, "a string")
    return value

  def read_word(self, key: str) -> str:
    """
    Read a required string that must hold something.

    Args:
      key: The field.

    Returns:
      The string.

    Raises:
      JsonInputError: When the field is missing, not a string or blank.
    """
    value = self._data.get(key)
    if not isinstance(value, str) or not value.strip():
      raise self._refusal(key, "a non-empty string")
    return value

  def find_word(self, key: str) -> str | None:
    """
    Read an optional string.

    Args:
      key: The field.

    Returns:
      The string; None when the field is missing, null or empty.

    Raises:
      JsonInputError: When the field holds anything else.
    """
    value = self._data.get(key)
    if value is not None and not isinstance(value, str):
      raise self._refusal(key, "a string or null")
    return value or None

  def is_set(self, key: str) -> bool:
    """
    Read an optional flag.

    Args:
      key: The field.

    Returns:
      The flag; False when the field is missing.

    Raises:
      JsonInputError: When the field holds anything but a boolean.
    """
    value = self._data.get(key, False)
    if not isinstance(value, bool):
      raise self._refusal(key, "true or false")
    return value

  def list_words(self, key: str) -> list[str]:
    """
    Read an optional list of non-empty strings.

    Args:
      key: The field.

    Returns:
      The strings in the given order; empty when the field is missing.

    Raises:
      JsonInputError: When the field holds anything else.
    """
    words: list[str] = []
    for item in self._list(key):
      # guard: a blank member names nothing
      if not isinstance(item, str) or not item.strip():
        raise self._refusal(key, "a list of non-empty strings")
      words.append(item)
    return words

  def list_objects(self, key: str) -> list[JsonInput]:
    """
    Read an optional list of objects.

    Args:
      key: The field.

    Returns:
      The objects in the given order; empty when the field is missing.

    Raises:
      JsonInputError: When the field holds anything else.
    """
    return [ JsonInput(item, f"{self.name}: {key}[{idx}]") for idx, item in enumerate(self._list(key)) ]

  def read_objects(self, key: str) -> list[JsonInput]:
    """
    Read a required list of objects, which may be empty.

    Args:
      key: The field.

    Returns:
      The objects in the given order.

    Raises:
      JsonInputError: When the field is missing or holds anything else.
    """
    # guard: a missing list must not pass for an empty one
    if key not in self._data:
      raise self._refusal(key, "a list")
    return self.list_objects(key)

  def find_object(self, key: str) -> JsonInput | None:
    """
    Read an optional object.

    Args:
      key: The field.

    Returns:
      The object; None when the field is missing or null.

    Raises:
      JsonInputError: When the field holds anything else.
    """
    value = self._data.get(key)
    return None if value is None else JsonInput(value, f"{self.name}: {key}")

  def find_pair(self, key: str) -> tuple[str, str] | None:
    """
    Read an optional pair of non-empty strings.

    Args:
      key: The field.

    Returns:
      The two strings; None when the field is missing or null.

    Raises:
      JsonInputError: When the field holds anything but two non-empty strings.
    """
    # guard: no pair is given
    if self._data.get(key) is None:
      return None
    words = self.list_words(key)

    # guard: one string or three name no old and new
    if len(words) != _PAIR_SIZE:
      raise self._refusal(key, "a list of two strings")
    return words[0], words[1]

  def _list(self, key: str) -> list[JsonValue]:
    """
    Read an optional list of any values.

    Args:
      key: The field.

    Returns:
      The list; empty when the field is missing.

    Raises:
      JsonInputError: When the field holds anything but a list.
    """
    value = self._data.get(key, [])
    if not isinstance(value, list):
      raise self._refusal(key, "a list")
    return value

  def _refusal(self, key: str, expected: str) -> JsonInputError:
    """
    Word the refusal of one field.

    Args:
      key: The field.
      expected: What the field has to be.

    Returns:
      The refusal, to be raised by the caller.
    """
    return JsonInputError(f"{self.name}: `{key}` must be {expected}")


def resolve_inside(value: str, settings_root: Path, checkout: Path) -> Path:
  """
  Resolve a path of the input against the settings root and keep it inside the checkout.

  Guarantees:
    - The answer lies below the checkout; a path stepping or linking out of it is refused.

  Args:
    value: The path as given, relative to the settings root.
    settings_root: The settings root, resolved.
    checkout: The checkout's root, resolved.

  Returns:
    The absolute path, its folder resolved and its own name kept; it need not exist.

  Raises:
    JsonInputError: When the path does not lie below the checkout.
  """

  # Contract:
  # The answer lies below the checkout; a path stepping or linking out of it is refused, so a verb that writes at
  # it never touches a file outside the repository.

  place = Path(os.path.normpath(settings_root / value))
  resolved = place.parent.resolve() / place.name

  # guard: the checkout itself is no place to move or write to, and nothing beyond it is the verb's,
  # reached by the path itself or through a link standing at it
  if resolved == checkout or not all(place.is_relative_to(checkout) for place in ( resolved, resolved.resolve() )):
    raise JsonInputError(f"path '{value}' lies outside the checkout")
  return resolved


def spell_path(path: Path, settings_root: Path) -> str:
  """
  Spell a path the way a verb's input names it.

  Args:
    path: The absolute path.
    settings_root: The settings root, resolved.

  Returns:
    The path relative to the settings root, stepping up for a place beside it.
  """
  return Path(os.path.relpath(path, settings_root)).as_posix()
