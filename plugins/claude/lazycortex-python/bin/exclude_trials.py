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
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from toml_array import append_to_array  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Each checker list as (section under `tool`, key, entry): a tool that matches an entry against the path as a
# substring or a regular expression takes the entry with its trailing slash, so a file named `trials_index.py` stays
# checked; a tool that matches whole file and directory names takes the bare name.
LISTS: tuple[tuple[str, str, str], ...] = (
  ( "mypy", "exclude", "trials/" ),
  ( "ruff", "exclude", "trials" ),
  ( "toi", "exclude", "trials/" ),
  ( "pcf", "exclude", "trials/" ),
  ( "pch", "exclude", "trials/" ),
  ( "pylint", "ignore", "trials" ),
)

# The outcomes of one list
EXTENDED, UNCHANGED, ABSENT, MANUAL_EDIT = "extended", "unchanged", "absent", "manual-edit"

# The top-level table of the project file that holds the checker sections
TOOL = "tool"

# The project file the verb edits, at the repository root
PYPROJECT = "pyproject.toml"

# The text encoding of the project file
_ENCODING = "utf-8"

# The exit codes of `--check` with an edit owed and with none, and of a failed run under every flag
_EXIT_OWED = 0
_EXIT_CLEAN = 1
_EXIT_FAILED = 2


class TrialsExcluder:
  """
  Editor that completes the checker exclude lists of one project file with the `trials/` entry.

  Extends each list that lacks the entry and keeps every other byte of the file; a list it cannot extend safely is
  left to the operator with a note.

  Attributes:
    text: Project file as read, or `None` when the project has none.
    manual_edits: One note per list the operator has to extend by hand; grows as lists are completed.
  """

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

  def __init__(self, *, text: str | None) -> None:
    """
    Create the editor for the text of one project file.

    Args:
      text: Text of the project file, or `None` when the project has none.
    """

    # the document as read, None when the project has no project file
    self.text: str | None = text

    # the edits left to the operator
    self.manual_edits: list[str] = []


  def complete(self) -> tuple[str | None, dict[str, str]]:
    """
    Append the entry to every list that lacks it.

    Guarantees:
      - A list that holds the entry, and a section or key the file does not have, are left as written.
      - Every list gains at most its own entry, at its end, and every other byte stays as it was.
      - A document this method edited always parses as TOML; a document it leaves unedited is returned as read.

    Notes:
      - Appends a note to `manual_edits` for each list left to the operator.

    Returns:
      A pair of the edited document (None when there is no project file) and the outcome of each list, keyed
      `<section>.<key>`.
    """

    # Contract:
    # A list that holds the entry, and a section or key the file does not have, are left as written; every list
    # gains at most its own entry, at its end, and every other byte stays as it was.

    # Contract:
    # A document this method edited always parses as TOML; a document it leaves unedited is returned as read.

    # guard: without a project file there is no list to extend; install writes the sections with the entry
    if self.text is None:
      return None, { self.make_name(section, key): ABSENT for section, key, _entry in LISTS }

    # guard: a file that does not parse is the operator's to repair; nothing is written
    try:
      tool = tomllib.loads(self.text).get(TOOL, {})
    except tomllib.TOMLDecodeError as error:
      return self._refuse(f"{PYPROJECT} is not valid TOML ({error}) — add the trials entries by hand")

    # guard: a `tool` key that is not a table holds no checker section to extend
    if not isinstance(tool, dict):
      return self._refuse(f"`{TOOL}` in {PYPROJECT} is not a table — add the trials entries by hand")

    # each list is completed on the document the previous edit left
    text = self.text
    states: dict[str, str] = {}
    for section, key, entry in LISTS:
      text, states[self.make_name(section, key)] = self._extend(text, tool, section, key, entry)
    return text, states


  @staticmethod
  def make_name(section: str, key: str) -> str:
    """
    Name a checker list as the receipt keys it.

    Args:
      section: Section under `tool`.
      key: Key of the list in that section.

    Returns:
      The name `<section>.<key>`.
    """
    return f"{section}.{key}"


  def _refuse(self, note: str) -> tuple[str | None, dict[str, str]]:
    """
    Leave every list to the operator when the document holds no checker section to edit.

    Args:
      note: The hand edit to name.

    Returns:
      A pair of the document as read and every list marked for a hand edit.
    """
    self.manual_edits.append(note)
    return self.text, { self.make_name(section, key): MANUAL_EDIT for section, key, _entry in LISTS }


  def _extend(self, text: str, tool: dict, section: str, key: str, entry: str) -> tuple[str, str]:
    """
    Append the entry to one list when it lacks it.

    Args:
      text: Document to edit.
      tool: The parsed `tool` table of the document as read.
      section: Section under `tool` holding the list.
      key: Key of the list.
      entry: Entry the list must hold.

    Returns:
      A pair of the document and the list's outcome.
    """
    table = tool.get(section)

    # guard: a section or key the project does not have is left for install to add whole
    if not isinstance(table, dict) or key not in table:
      return text, ABSENT
    current = table[key]

    # guard: a list that already holds the entry needs nothing
    if isinstance(current, list) and entry in current:
      return text, UNCHANGED

    # the hand edit named whenever the list cannot be extended in place
    manual = f"{self.make_name(section, key)} ([tool.{section}] {key}) — add {json.dumps(entry)} by hand"

    # guard: only an array is extended in place; any other value is the operator's to edit
    if not isinstance(current, list):
      self.manual_edits.append(manual)
      return text, MANUAL_EDIT

    # the edit must change nothing but the list, which must read as the old entries plus the new one
    edited = append_to_array(text, section, key, values = [ entry ])
    try:
      expected = tomllib.loads(text)
      expected[TOOL][section][key] = [ *current, entry ]
      accepted = edited != text and tomllib.loads(edited) == expected
    # a parse error means the edit did not land as intended
    except tomllib.TOMLDecodeError:
      accepted = False

    # guard: a rejected edit is never written; the operator is told what to do instead
    if not accepted:
      self.manual_edits.append(manual)
      return text, MANUAL_EDIT
    return edited, EXTENDED


def main(argv: list[str]) -> int:
  """
  Complete the checker exclude lists of the project file with the `trials/` entry.

  Guarantees:
    - With `--check`, writes nothing, prints nothing, and exits 0 when a run without it would change the project
      file and 1 when it would not.
    - Without `--check`, prints one JSON object with `lists`, the outcome of each checker list, and `manual_edits`,
      one note per list the operator has to extend by hand.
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

    # the file travels as bytes both ways, so its line endings reach the edit and the disk untranslated
    text = target.read_bytes().decode(_ENCODING) if target.is_file() else None
    excluder = TrialsExcluder(text = text)
    edited, states = excluder.complete()

    # only a run without `--check` writes, and only a changed document
    if not args.check and edited is not None and edited != text:
      target.write_bytes(edited.encode(_ENCODING))
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing owed"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"exclude-trials: {error!r}\n")
    return _EXIT_FAILED

  # a check answers through its exit code alone
  if args.check:
    return _EXIT_OWED if edited != text else _EXIT_CLEAN

  # the receipt goes to stdout for the caller to read
  print(json.dumps({ "lists": states, "manual_edits": excluder.manual_edits }, ensure_ascii = False))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
