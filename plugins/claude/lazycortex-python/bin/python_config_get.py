#!/usr/bin/env python3
"""
The `config-get` verb of the lazycortex-python plugin: print the checker settings `pcf` runs on.

`lazycortex-python config-get pcf [--key <a/b>] [--cwd <dir>]` reads `[tool.pcf]` of the nearest `pyproject.toml`
through the checker's own loader and prints the effective table, or the one value `--key` names, as JSON.
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path

import pcf
import python_locator

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# Name of the verb, shown in its usage text.
_PROG = "lazycortex-python config-get"

# The one settings section the verb reads: the table of the `pcf` checker.
_SECTION = "pcf"

# The settings file, and the table inside it that holds the section.
_PROJECT_FILE = "pyproject.toml"
_TOOL_TABLE = "tool"

# Prefix of the keys the checker's loader adds for its own bookkeeping; they are no settings.
_INTERNAL_PREFIX = "_"

# Separator of the parts of a nested key.
_KEY_SEPARATOR = "/"

# Key of the refusal object.
_KEY_ERROR = "error"

# Exit codes: an answered read, and a settings file that cannot be read.
_EXIT_OK = 0
_EXIT_REFUSED = 1


# ----------------------------------------------------------------------------------------
class ConfigReadError(Exception):
  """
  Error for a settings file that cannot be read: it does not parse, or its `pcf` section is no table.
  """


def _check_project_file(start: Path) -> Path | None:
  """
  Refuse the settings file of a place when the checker could not take its settings from it.

  Args:
    start: Directory the settings are looked up from.

  Returns:
    The settings file the place reads, or None when there is none at or above it.

  Raises:
    ConfigReadError: If the nearest `pyproject.toml` cannot be read or parsed, or its `pcf` section is no table.
  """

  # guard: no settings file at or above the place — the defaults stand and nothing can be wrong
  if (found := python_locator.find_nearest_dir(start, _PROJECT_FILE)) is None:
    return None

  # the checker keeps its defaults for a file it cannot parse; the verb names the broken file instead, a file that
  # is not UTF-8 text included
  path = found / _PROJECT_FILE
  try:
    with open(path, "rb") as handle:
      document = tomllib.load(handle)
  except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
    raise ConfigReadError(f"{path}: {error}") from error

  # guard: the section, or the table that holds it, is a plain value — the checker has no settings to merge
  tool = document.get(_TOOL_TABLE, {})
  if not isinstance(tool, dict) or not isinstance(tool.get(_SECTION, {}), dict):
    raise ConfigReadError(f"{path}: `[{_TOOL_TABLE}.{_SECTION}]` is not a table")
  return path


def _find_value(table: dict[str, object], key: str) -> object:
  """
  Walk a slash-separated key down a settings table.

  Args:
    table: The effective settings table.
    key: Key whose parts are separated by `/`.

  Returns:
    The value the key names, or None when any part of it is absent.
  """

  # a name that itself holds slashes (an override glob) is matched whole: at each table the longest run of parts
  # that names a key wins, and a run that names none, or a step into a value that is no table, ends at None
  parts = key.split(_KEY_SEPARATOR)
  value: object = table
  start = 0
  while start < len(parts):
    # guard: only a table has keys to step into
    if not isinstance(value, dict):
      return None
    names = ( _KEY_SEPARATOR.join(parts[start:end]) for end in range(len(parts), start, -1) )
    if (name := next(( name for name in names if name in value ), None)) is None:
      return None
    value = value[name]
    start += name.count(_KEY_SEPARATOR) + 1
  return value


def main(argv: list[str]) -> int:
  """
  Run the `config-get` verb: print the `pcf` settings of a place, or one value of them, as JSON.

  Guarantees:
    - The printed settings are always those the `pcf` checker itself runs on for the same directory, defaults and
      override merge included.
    - A `pyproject.toml` that cannot give the checker its settings, because it is not UTF-8 text, does not parse,
      or has a `[tool.pcf]` entry that is not a table, is refused: one JSON object whose `error` string names the
      file and the reason is printed, the exit status is 1, and the defaults are never printed in its place.
    - The answer is always one JSON document: a value JSON cannot carry, such as a TOML date or time, an infinity
      or `nan`, is refused the same way, and only the value that would be printed counts, so another key of the
      same file still answers.
    - A key the settings table does not hold prints `null` with exit status 0.
    - A `--key` is a slash-separated path; a name that itself holds slashes, such as an override glob, is matched
      whole, and at each level the longest run of parts that names a key wins.
    - The loader's bookkeeping keys, those with a leading underscore, are never printed and are never reachable
      through `--key`.

  Notes:
    - Reads the nearest `pyproject.toml` at or above `--cwd`, never above the root of its checkout.
    - Writes one JSON line to standard output.

  Args:
    argv: Command-line arguments after the verb name.

  Returns:
    0 after printing the table or the value (`null` for a key the table does not hold); 1 after printing
    `{"error": ...}` when the settings file cannot be read or parsed, its `pcf` section is no table, or the value
    asked for is one JSON cannot carry.

  Raises:
    SystemExit: With exit status 2 when the command line cannot be parsed, a section other than `pcf` included, and
      0 when it asks for its help text.
  """

  # Contract:
  # The printed settings are always those the `pcf` checker itself runs on for the same directory, defaults and
  # override merge included. The verb never diverges from the checker.

  # Contract:
  # When the nearest `pyproject.toml` cannot give the checker its settings, because it is not UTF-8 text, does not
  # parse, or has a `[tool.pcf]` entry that is not a table, the verb refuses. It prints one JSON object whose
  # `error` string names the file and the reason, and returns 1. It never prints the defaults in place of the
  # broken file.

  # Contract:
  # The answer is always one JSON document. A value JSON cannot carry, such as a TOML date or time, an infinity or
  # `nan`, is refused like an unreadable file: one JSON object whose `error` string names the file and the reason,
  # and exit status 1. Only the value that would be printed counts, so another key of the same file still answers.

  # Contract:
  # A key the settings table does not hold is not an error. The verb prints `null` and returns 0.

  # Contract:
  # A `--key` is a slash-separated path. A name that itself holds slashes, such as an override glob, is matched
  # whole: at each level the longest run of parts that names a key wins.

  # Contract:
  # The keys the checker's loader keeps for its own bookkeeping, those with a leading underscore, are never printed
  # and are never reachable through `--key`.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = _PROG, description = "Print the settings the pcf checker runs on, from "
                                                               "[tool.pcf] of the nearest pyproject.toml, as JSON.")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("section", choices = ( _SECTION, ), help = "settings section to read")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--key", default = None, help = "slash-separated path to one value inside the section")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = ".", help = "directory the settings are looked up from (default: here)")
  args = parser.parse_args(argv)

  # a file the checker would silently skip is refused, so the caller learns the settings are broken
  try:
    path = _check_project_file(Path(args.cwd))
  except ConfigReadError as error:
    print(json.dumps({ _KEY_ERROR: str(error) }))
    return _EXIT_REFUSED

  # the checker's own loader gives the defaults and the merge, so the verb never drifts from it; the keys it adds
  # for its own bookkeeping are left out
  table = { name: value for name, value in pcf.load_config(args.cwd).items()
            if not name.startswith(_INTERNAL_PREFIX) }

  # the whole table, or the one value the key names; a value JSON cannot carry (a TOML date, an infinity) is
  # refused, so the answer is always one JSON document
  try:
    answer = json.dumps(table if args.key is None else _find_value(table, args.key), allow_nan = False)
  except (TypeError, ValueError) as error:
    reason = f"{path}: `[{_TOOL_TABLE}.{_SECTION}]` holds a value JSON cannot carry: {error}"
    print(json.dumps({ _KEY_ERROR: reason }))
    return _EXIT_REFUSED
  print(answer)
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
