#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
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
import bytecode_pth  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from venv_spec import VenvSpec  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Name of the verb, shown in its usage text
_PROG = "lazycortex-python venv-bytecode"

# The project file whose directory is the project
_PROJECT_FILE = "pyproject.toml"

# Keys of the printed report
_K_VENV, _K_STATE = "venv", "state"

# Exit statuses: a write owed under `--check`, or a run that answered; nothing owed under `--check`; a project that
# cannot be read
_EXIT_OWED = 0
_EXIT_NONE_OWED = 1
_EXIT_FAILED = 2


def find_target_venv(start: Path) -> Path:
  """
  Locate the venv of the project that contains a directory.

  The project is the nearest directory with a `pyproject.toml` inside the checkout; without one it is the checkout,
  or the directory itself outside git.

  Args:
    start: Directory the project is looked up from.

  Returns:
    The directory of the project's target venv, which may not exist yet.

  Raises:
    OSError: If the project file cannot be read.
    UnicodeDecodeError: If the project file is not valid text.
    tomllib.TOMLDecodeError: If the project file cannot be parsed.
  """

  # the nearest project file within the checkout decides the project; without one the checkout, or the start
  # directory itself outside git
  found = python_locator.find_nearest_dir(start, _PROJECT_FILE)
  project = found if found is not None else python_locator.query_checkout_toplevel(start)
  return VenvSpec(project_dir = project).target_venv()


def main(argv: list[str]) -> int:
  """
  Run the `venv-bytecode` verb, which keeps the bytecode `.pth` file in the project's venv.

  Notes:
    - Without `--check` it writes the file into the venv and prints one JSON line with the venv and the answer.
    - Prints a read or write failure to standard error.

  Args:
    argv: Command-line arguments; `--check` only tells whether a write is owed, `--cwd` names the directory the
      project is looked up from instead of the working directory.

  Returns:
    Exit status: with `--check`, 0 when a write is owed and 1 when not; otherwise 0 once the write answered. 2 when
    the project's `pyproject.toml` cannot be read or the write fails.
  """

  # the flags the install step, the migration and an operator pass
  parser = argparse.ArgumentParser(prog = _PROG)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", type = Path, default = None)
  args = parser.parse_args(argv)

  # a project file that cannot be read leaves the venv unknown
  try:
    venv = find_target_venv(args.cwd if args.cwd is not None else Path.cwd())
  except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
    print(f"{_PROG}: cannot read the project's {_PROJECT_FILE}: {error}", file = sys.stderr)
    return _EXIT_FAILED

  # guard: `--check` only tells whether a write is owed
  if args.check:
    owed = bytecode_pth.read_state(venv) in ( bytecode_pth.ABSENT, bytecode_pth.STALE )
    return _EXIT_OWED if owed else _EXIT_NONE_OWED

  # the write, reported as one JSON line
  try:
    state = bytecode_pth.write(venv)
  except OSError as error:
    print(f"{_PROG}: cannot write into {venv}: {error}", file = sys.stderr)
    return _EXIT_FAILED
  print(json.dumps({ _K_VENV: str(venv), _K_STATE: state }))
  return _EXIT_OWED
