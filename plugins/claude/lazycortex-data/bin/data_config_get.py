#!/usr/bin/env python3
"""
Print the checker settings `dcf` runs on, as the `config-get` verb of the lazycortex-data plugin.

`lazycortex-data config-get dcf [--key <a/b>] [--cwd <dir>]` reads `[data.dcf]` of the nearest `project.toml`
through the checker's own loader and prints the effective table, or the one value `--key` names, as JSON.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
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
# pylint: disable-next=import-error,wrong-import-position
from data_files import TABLE_TOOL, CheckSettings, CheckSetupError  # noqa: E402


# Name of the verb, shown in its usage text.
_PROG = "lazycortex-data config-get"

# Separator of the parts of a nested key.
_KEY_SEPARATOR = "/"

# Key of the refusal object.
_KEY_ERROR = "error"

# Exit codes: an answered read, and a settings file that cannot be read.
_EXIT_OK = 0
_EXIT_REFUSED = 1


def _find_value(table: dict[str, object], key: str) -> object:
  """
  Walk a slash-separated key down a settings table.

  Args:
    table: The effective settings table.
    key: Key whose parts are separated by `/`.

  Returns:
    The value the key names, or None when any part of it is absent.
  """

  # a name that itself holds slashes is matched whole: at each table the longest run of parts that names a key
  # wins, and a run that names none, or a step into a value that is no table, ends at None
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
  Run the `config-get` verb: print the `dcf` settings of a place, or one value of them, as JSON.

  Guarantees:
    - The printed settings are always those the `dcf` checker itself runs on for the same directory, defaults
      included.
    - A `project.toml` the checker refuses, because it is not UTF-8 text, does not parse, has a `[data]` or
      `[data.dcf]` entry that is not a table, holds a key of the wrong shape, names an unknown language, or sets a
      line limit that is no positive integer, is refused whichever key is asked for: one JSON object whose `error`
      string names the file and the reason is printed, the exit status is 1, and the defaults are never printed in
      its place.
    - A key the settings table does not hold, a key written in `[data.dcf]` that the checker does not know included,
      prints `null` with exit status 0.
    - A `--key` is a slash-separated path into the settings table.

  Notes:
    - Reads the nearest `project.toml` at or above `--cwd`, never above the root of its checkout.
    - Writes one JSON line to standard output.

  Args:
    argv: Command-line arguments after the verb name.

  Returns:
    0 after printing the table or the value (`null` for a key the table does not hold); 1 after printing
    `{"error": ...}` when the settings file cannot be read or holds a value the checker refuses.

  Raises:
    SystemExit: With exit status 2 when the command line cannot be parsed, a section other than `dcf` included, and
      0 when it asks for its help text.
  """

  # Contract:
  # The printed settings are always those the `dcf` checker itself runs on for the same directory, defaults
  # included. The verb never diverges from the checker.

  # Contract:
  # When the nearest `project.toml` is one the checker refuses, because it is not UTF-8 text, does not parse, has
  # a `[data]` or `[data.dcf]` entry that is not a table, holds a key of the wrong shape, names an unknown
  # language, or sets a line limit that is no positive integer, the verb refuses too, whichever key is asked for.
  # It prints one JSON object whose `error` string names the file and the reason, and returns 1. It never prints
  # the defaults in place of the refused file.

  # Contract:
  # A key the settings table does not hold is not an error. The verb prints `null` and returns 0. A key written
  # in `[data.dcf]` that the checker does not know is no setting and reads as `null` too.

  # Contract:
  # A `--key` is a slash-separated path into the settings table.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = _PROG, description = "Print the settings the dcf checker runs on, from "
                                                               "[data.dcf] of the nearest project.toml, as JSON.")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("section", choices = ( TABLE_TOOL, ), help = "settings section to read")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--key", default = None, help = "slash-separated path to one value inside the section")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = ".", help = "directory the settings are looked up from (default: here)")
  args = parser.parse_args(argv)

  # the checker's own loader gives the defaults and refuses a file it cannot read, so the verb never drifts from it
  try:
    settings = CheckSettings.load(Path(args.cwd))
  except CheckSetupError as error:
    print(json.dumps({ _KEY_ERROR: str(error) }))
    return _EXIT_REFUSED

  # the whole table, or the one value the key names
  table = dataclasses.asdict(settings)
  print(json.dumps(table if args.key is None else _find_value(table, args.key)))
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
