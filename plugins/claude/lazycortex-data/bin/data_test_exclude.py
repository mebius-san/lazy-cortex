#!/usr/bin/env python3
"""
Add the project's tests to the exclude list of the data checker, as the `exclude-tests` verb of the lazycortex-data
plugin.

`lazycortex-data exclude-tests [--check] [--cwd <dir>]` appends `tests/**` to `exclude` of `[data.dcf]` in the
`project.toml` at the root of the checkout, when the list lacks it, and keeps every other byte of the file.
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
import data_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_files import PROJECT_FILE  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_project_file import STATE_EXTENDED, ProjectFileError, ProjectTable  # noqa: E402


# The entry the verb adds, the list it goes to, and the outcome of a list it cannot extend in place.
TESTS_EXCLUDE = "tests/**"
_KEY_EXCLUDE = "exclude"
STATE_MANUAL_EDIT = "manual-edit"

# Name of the verb, shown in its usage text and in front of a failure.
_PROG = "lazycortex-data exclude-tests"

# Key of the receipt that lists the edits left to the operator.
_KEY_MANUAL = "manual_edits"

# The exit codes of `--check` with an edit owed and with none, and of a failed run under every flag.
_EXIT_OWED = 0
_EXIT_CLEAN = 1
_EXIT_FAILED = 2


def main(argv: list[str]) -> int:
  """
  Add the tests entry to the exclude list of the project settings file.

  Guarantees:
    - With `--check`, writes nothing, prints nothing, and exits 0 when a run without it would extend the list or
      leave a hand edit to the operator, and 1 when it would do neither, so a migration step that runs `--check`
      still runs while a hand edit is owed.
    - Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer "nothing owed".

  Notes:
    - Without `--check`, prints one JSON object with `exclude`, the outcome of the list (`extended`, `unchanged`,
      `absent` or `manual-edit`), and `manual_edits`, one note per edit the operator has to make by hand.
    - Without `--check`, writes the project settings file when the entry is appended.
    - On failure, writes one line naming the error to stderr.

  Args:
    argv: Command-line arguments without the program name. `--check` only reports whether an edit is owed; `--cwd`
      names the directory whose checkout holds the project settings file.

  Returns:
    With `--check`, 0 when an edit is owed and 1 when none is; 0 otherwise; 2 when the run failed.

  Raises:
    SystemExit: With exit code 2, when `argv` holds an unknown or malformed argument.
  """

  # Contract:
  # With `--check` the command writes and prints nothing. It exits 0 when a run without it would extend the list
  # or leave a hand edit to the operator (a list that cannot be extended in place), and 1 when it would do
  # neither (the list is unchanged or absent). The migration step's `applies_when` predicate builds on this
  # answer: a hand edit still owed keeps the step running, so its receipt names that edit.

  # Contract:
  # Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer "nothing owed".

  # the flags the migration step and an operator pass
  parser = argparse.ArgumentParser(prog = _PROG)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # the project settings file at the checkout toplevel of the directory; a list the writer cannot extend in place is
  # left to the operator, and any other failure exits 2
  notes: list[str] = []
  try:
    # guard: a directory that does not exist has no project to migrate
    if args.cwd is not None and not Path(args.cwd).is_dir():
      raise NotADirectoryError(args.cwd)
    table = ProjectTable(data_locator.query_repo_root(args.cwd) / PROJECT_FILE)
    try:
      state = table.extend_list(_KEY_EXCLUDE, TESTS_EXCLUDE, dry_run = args.check)
    except ProjectFileError as error:
      state = STATE_MANUAL_EDIT
      notes.append(f"{error}; add {json.dumps(TESTS_EXCLUDE)} to `{_KEY_EXCLUDE}` of `[data.dcf]` by hand")
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing owed"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"{_PROG}: {error!r}\n")
    return _EXIT_FAILED

  # a check answers through its exit code alone; a list left to the operator stays owed, so the step runs and its
  # receipt names the hand edit
  if args.check:
    return _EXIT_OWED if state in ( STATE_EXTENDED, STATE_MANUAL_EDIT ) else _EXIT_CLEAN

  # the receipt goes to stdout for the migrate report to quote
  print(json.dumps({ _KEY_EXCLUDE: state, _KEY_MANUAL: notes }, ensure_ascii = False))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
