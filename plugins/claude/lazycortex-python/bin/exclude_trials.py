#!/usr/bin/env python3

"""
Completion of the checker exclude lists of a project's `pyproject.toml` with the `trials/` directory.

Backs the `exclude-trials` verb: the checker sections the plugin ships leave the tester's `trials/` directory out of
every Python check, and a project installed before that keeps lists without the entry. The verb appends the entry to
each list that lacks it and leaves every other byte of the file as it was.
"""

from __future__ import annotations

import argparse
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
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from exclude_lists import EXTENDED, PYPROJECT, ExcludeList, ExcludeListEditor  # noqa: E402


# What the entries leave out, as a hand-edit note names it
_SUBJECT = "trials"

# Each checker list with its entry: a tool that matches an entry against the path as a substring or a regular
# expression takes the entry with its trailing slash, so a file named `trials_index.py` stays checked; a tool that
# matches whole file and directory names takes the bare name.
LISTS: tuple[ExcludeList, ...] = (
  ExcludeList("mypy", "exclude", "trials/"),
  ExcludeList("ruff", "exclude", "trials"),
  ExcludeList("toi", "exclude", "trials/"),
  ExcludeList("pcf", "exclude", "trials/"),
  ExcludeList("pch", "exclude", "trials/"),
  ExcludeList("pylint", "ignore", "trials"),
)

# The exit codes of `--check` with an edit owed and with none, and of a failed run under every flag
_EXIT_OWED = 0
_EXIT_CLEAN = 1
_EXIT_FAILED = 2


def main(argv: list[str]) -> int:
  """
  Complete the checker exclude lists of the project file with the `trials/` entry.

  Guarantees:
    - With `--check`, writes nothing, prints nothing, and exits 0 when a run without it would change the project
      file and 1 when it would not.
    - Without `--check`, prints one JSON object with `lists`, the outcome of each checker list, and `manual_edits`,
      the notes on the edits the operator has to make by hand.
    - Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer "nothing owed".

  Notes:
    - Without `--check`, writes the completed document back to the project file when it changed.
    - On failure, writes one line naming the error to stderr.

  Args:
    argv: Command-line arguments without the program name. `--check` only reports whether an edit is owed; `--cwd`
      names the directory whose checkout holds the project file.

  Returns:
    With `--check`, 0 when an edit is owed and 1 when none is; 0 otherwise; 2 when the run failed.

  Raises:
    SystemExit: With exit code 2, when `argv` holds an unknown or malformed argument.
  """

  # Contract:
  # With `--check` the command writes and prints nothing and exits 0 when a run without it would change the project
  # file and 1 when it would not; the migration step's `applies_when` predicate builds on this answer.

  # Contract:
  # Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer "nothing owed".

  # Domain(install.reconciliation):
  # # Trials directory left out of the Python checks
  # The tester's release scenarios live in the project's trials directory, and no Python check looks at them. Each
  # checker spells that exclusion in the way it matches paths. A checker that matches an entry as a substring or a
  # regular expression of the path gets the directory name with its trailing slash, so a file whose name merely
  # starts with the same word, such as a trials index script, stays checked. A checker that matches whole file and
  # directory names gets the bare name.
  # A project installed before the exclusion existed keeps its own lists, so the entry is reconciled into them
  # rather than written over them. It is appended only to a list that lacks it, at the end, and every other entry
  # the operator wrote stays as it was. A checker section or list the project does not have is left alone for
  # install to add whole, with the entry already in it. A value that cannot be extended in place, such as one that
  # is not a list or whose edit cannot be proven to change nothing else, is left to the operator with a note naming
  # the entry to add by hand.

  # the flags the migration step and an operator pass
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-python exclude-trials")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # the project file at the checkout toplevel of `--cwd`, else of the daemon's env var, else of the process cwd;
  # any failure exits 2
  try:
    # guard: a directory that does not exist has no project to migrate
    if args.cwd is not None and not Path(args.cwd).is_dir():
      raise NotADirectoryError(args.cwd)
    target = python_locator.query_repo_root(args.cwd) / PYPROJECT

    # only a run without `--check` writes
    states, manual_edits = ExcludeListEditor.complete_file(target, lists = LISTS, subject = _SUBJECT,
                                                           dry_run = args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing owed"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"exclude-trials: {error!r}\n")
    return _EXIT_FAILED

  # a check answers through its exit code alone
  if args.check:
    return _EXIT_OWED if EXTENDED in states.values() else _EXIT_CLEAN

  # the receipt goes to stdout for the caller to read
  print(json.dumps({ "lists": states, "manual_edits": manual_edits }, ensure_ascii = False))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
