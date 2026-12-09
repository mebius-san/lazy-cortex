#!/usr/bin/env python3
"""
The `config-get` verb of the lazycortex-html plugin: print the checker settings `hcf` runs on.

`lazycortex-html config-get hcf [--key <a/b>] [--cwd <dir>]` reads `[html.hcf]` of the nearest `project.toml`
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
from html_files import CheckSettings, CheckSetupError  # noqa: E402


# Name of the verb, shown in its usage text.
_PROG = "lazycortex-html config-get"

# The one settings section the verb reads: the table of the `hcf` checker.
_SECTION = "hcf"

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
  Run the `config-get` verb: print the `hcf` settings of a place, or one value of them, as JSON.

  Notes:
    - Reads the nearest `project.toml` at or above `--cwd`, never above the root of its checkout.
    - Writes one JSON line to standard output.

  Args:
    argv: Command-line arguments after the verb name.

  Returns:
    0 after printing the table or the value (`null` for a key the table does not hold); 1 after printing
    `{"error": ...}` when the settings file cannot be read or holds a value the checker refuses.

  Raises:
    SystemExit: With exit status 2 when the command line cannot be parsed, a section other than `hcf` included, and
      0 when it asks for its help text.
  """

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = _PROG, description = "Print the settings the hcf checker runs on, from "
                                                               "[html.hcf] of the nearest project.toml, as JSON.")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("section", choices = ( _SECTION, ), help = "settings section to read")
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
