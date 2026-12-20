#!/usr/bin/env python3
"""
The `config-get` verb of the lazycortex-js plugin: print the checker settings `jscf` runs on.

`lazycortex-js config-get jscf [--key <a/b>] [--cwd <dir>]` reads `package.json` -> `"lazy-js"` -> `"jscf"` of the
nearest `package.json` through the checker's own loader, run by Node in `jscf/config-get.cjs`, and prints the
effective table, or the one value `--key` names, as JSON.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent

# Name of the verb, shown in its usage text.
_PROG = "lazycortex-js config-get"

# The one settings section the verb reads: the table of the `jscf` checker.
_SECTION = "jscf"

# The settings helper beside this module, and the program that runs it.
_HELPER = _BIN / "jscf" / "config-get.cjs"
_NODE = "node"

# Seconds the settings helper may run before the read counts as failed.
_HELPER_TIMEOUT_SEC = 30

# Environment variable naming the Node executable to use instead of the one on PATH.
_NODE_ENV = "LAZYCORTEX_TOOL_NODE"

# Encoding of the helper's answer, and the codec error handler for its error output.
_ENCODING = "utf-8"
_DECODE_LOSSY = "replace"

# Separator of the parts of a nested key.
_KEY_SEPARATOR = "/"

# Key of the refusal object.
_KEY_ERROR = "error"

# Exit codes: an answered read, and settings that cannot be read.
_EXIT_OK = 0
_EXIT_REFUSED = 1


# ----------------------------------------------------------------------------------------
class ConfigReadError(Exception):
  """
  Error for settings that cannot be read: no Node to run the helper, or a package file the helper refuses.
  """


def _find_node() -> str:
  """
  Find the Node executable that runs the settings helper.

  Returns:
    Path of the executable the environment names, else of the one on PATH.

  Raises:
    ConfigReadError: If the environment names a path that is not a file, or no Node is on PATH.
  """

  # an explicit executable wins over PATH
  named = os.environ.get(_NODE_ENV)
  if named:
    # guard: the named executable does not exist — nothing else is tried in its place
    if not Path(named).is_file():
      raise ConfigReadError(f"`{_NODE_ENV}` names no file: {named}")
    return named

  # guard: no Node on PATH — the helper cannot run
  if (found := shutil.which(_NODE)) is None:
    raise ConfigReadError("node not found on PATH")
  return found


def _load_table(start: Path) -> dict[str, object]:
  """
  Load the effective `jscf` settings of a place through the checker's own loader.

  Notes:
    - Runs Node as a blocking subprocess on the settings helper.

  Args:
    start: Directory the settings are looked up from.

  Returns:
    The settings table, every key of the checker's defaults present.

  Raises:
    ConfigReadError: If Node cannot run, the helper does not answer in time, or it refuses the package file or
      answers in another shape.
  """

  # one helper process reads the settings as the checker reads them
  node = _find_node()
  try:
    proc = subprocess.run([ node, str(_HELPER), str(start.resolve()) ], capture_output = True, check = False,
                          timeout = _HELPER_TIMEOUT_SEC)
  except OSError as error:
    raise ConfigReadError(f"node cannot be started ({node}): {error}") from error
  except subprocess.TimeoutExpired as error:
    raise ConfigReadError(f"the settings helper did not answer within {_HELPER_TIMEOUT_SEC} seconds") from error

  # the helper answers one JSON object, an error text included when it could not answer
  try:
    reply = json.loads(proc.stdout.decode(_ENCODING))
  except (UnicodeDecodeError, json.JSONDecodeError):
    reply = None

  # guard: the helper failed — its own error text names the cause, else the first line of its error output
  if proc.returncode != 0 or not isinstance(reply, dict) or _KEY_ERROR in reply:
    detail = reply.get(_KEY_ERROR) if isinstance(reply, dict) else None
    stderr = proc.stderr.decode(_ENCODING, errors = _DECODE_LOSSY).strip().splitlines()
    if isinstance(detail, str) and detail:
      raise ConfigReadError(detail)
    if stderr:
      raise ConfigReadError(f"the settings helper failed: {stderr[0]}")
    raise ConfigReadError(f"the settings helper gave no usable answer (exit code {proc.returncode})")
  return reply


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
  Run the `config-get` verb: print the `jscf` settings of a place, or one value of them, as JSON.

  Notes:
    - Reads the nearest `package.json` at or above `--cwd`, never above the root of its checkout.
    - Runs Node as a blocking subprocess.
    - Writes one JSON line to standard output.

  Args:
    argv: Command-line arguments after the verb name.

  Returns:
    0 after printing the table or the value (`null` for a key the table does not hold); 1 after printing
    `{"error": ...}` when Node cannot run or the package file cannot be read or parsed.

  Raises:
    SystemExit: With exit status 2 when the command line cannot be parsed, a section other than `jscf` included, and
      0 when it asks for its help text.
  """

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = _PROG, description = "Print the settings the jscf checker runs on, from "
                                                               "package.json -> lazy-js -> jscf, as JSON.")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("section", choices = ( _SECTION, ), help = "settings section to read")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--key", default = None, help = "slash-separated path to one value inside the section")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = ".", help = "directory the settings are looked up from (default: here)")
  args = parser.parse_args(argv)

  # the checker's own loader gives the defaults; the helper refuses a file the checker would silently skip
  try:
    table = _load_table(Path(args.cwd))
  except ConfigReadError as error:
    print(json.dumps({ _KEY_ERROR: str(error) }))
    return _EXIT_REFUSED

  # the whole table, or the one value the key names
  print(json.dumps(table if args.key is None else _find_value(table, args.key)))
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
