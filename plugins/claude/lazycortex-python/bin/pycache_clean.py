#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import shutil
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
import stray_pycache  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Name of the verb, shown in its usage text
_PROG = "lazycortex-python clean-pycache"

# Keys of the printed report and of one failed removal
_K_REMOVED, _K_FAILED, _K_PATH, _K_ERROR = "removed", "failed", "path", "error"

# Exit statuses: a removal owed under `--check`, or a run that removed everything; nothing owed under `--check`;
# a project that cannot be read, or a directory that could not be removed
_EXIT_OWED = 0
_EXIT_NONE_OWED = 1
_EXIT_FAILED = 2


def main(argv: list[str]) -> int:
  """
  Run the `clean-pycache` verb, which removes the stray bytecode directories of the project.

  Removes exactly the directories the `pyc` phase reports, whether or not the project turned that phase off.

  Notes:
    - Deletes each stray directory with its content and prints one JSON line with the removed and failed paths.
    - Prints a project read failure to standard error.

  Args:
    argv: Command-line arguments; `--check` only tells whether a removal is owed, `--cwd` names the directory the
      project is looked up from instead of the working directory.

  Returns:
    Exit status: with `--check`, 0 when a removal is owed and 1 when not; otherwise 0 once everything was removed. 2
    when the project cannot be read or any removal failed.
  """

  # the flags the migration step and an operator pass
  parser = argparse.ArgumentParser(prog = _PROG)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", type = Path, default = None)
  args = parser.parse_args(argv)

  # Domain(pytool.stray-bytecode):
  # # Clean-up of stray bytecode
  # The clean-up removes exactly the bytecode directories the stray bytecode check reports, no more and no fewer,
  # and it does so even when the project turned that check off: the switch silences the report, it does not make
  # existing stray directories legitimate. A directory that cannot be removed is reported with its error, never
  # skipped silently, and the run then counts as failed.

  # exactly what the `pyc` phase reports, whether or not the project turned that phase off
  try:
    check = stray_pycache.StrayPycacheCheck.from_start(args.cwd if args.cwd is not None else Path.cwd())
    stray = check.find()
  except stray_pycache.ProjectReadError as error:
    print(f"{_PROG}: {error}", file = sys.stderr)
    return _EXIT_FAILED

  # guard: `--check` only tells whether a removal is owed
  if args.check:
    return _EXIT_OWED if stray else _EXIT_NONE_OWED

  # every directory with its content; a directory that resists is reported, never skipped silently
  removed: list[str] = []
  failed: list[dict[str, str]] = []
  for rel in stray:
    try:
      shutil.rmtree(check.project / rel)
      removed.append(rel)
    except OSError as error:
      failed.append({ _K_PATH: rel, _K_ERROR: str(error) })
  print(json.dumps({ _K_REMOVED: removed, _K_FAILED: failed }))
  return _EXIT_FAILED if failed else _EXIT_OWED
