#!/usr/bin/env python3

"""
Completion of the checker exclude lists of a project's `pyproject.toml` with one entry per list.

Shared by the verbs that take a directory out of every Python check: the editor appends an entry to each list that
lacks it and leaves every other byte of the file as it was.
"""

from __future__ import annotations

import json
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from toml_array import append_to_array  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The outcomes of one list
EXTENDED, UNCHANGED, ABSENT, MANUAL_EDIT = "extended", "unchanged", "absent", "manual-edit"

# The top-level table of the project file that holds the checker sections
TOOL = "tool"

# The project file the verbs edit, at the repository root
PYPROJECT = "pyproject.toml"

# The text encoding of the project file
_ENCODING = "utf-8"


@dataclass(frozen = True)
class ExcludeList:
  """
  One checker list and the entry it must hold.

  Attributes:
    section: Section under `tool` holding the list.
    key: Key of the list in that section.
    entry: Entry the list must hold.
    spellings: Other entries that already say the same.
    sibling: Key of another list of the section whose entries count too; empty for none.
  """

  section: str
  key: str
  entry: str
  spellings: tuple[str, ...] = ()
  sibling: str = ""

  @property
  def name(self) -> str:
    """
    The name `<section>.<key>` the receipt keys the list by.
    """
    return f"{self.section}.{self.key}"


class ExcludeListEditor:
  """
  Editor that completes the checker exclude lists of one project file with one entry each.

  Extends each list that lacks the entry and keeps every other byte of the file; a list it cannot extend safely is
  left to the operator with a note.

  Attributes:
    text: Project file as read, or `None` when the project has none.
    lists: Lists to complete, each with the entry it must hold.
    subject: What the entries leave out of the checks, as a hand-edit note names it.
    manual_edits: Notes on the edits left to the operator; grows as lists are completed.
  """

  def __init__(self, text: str | None, *, lists: tuple[ExcludeList, ...], subject: str) -> None:
    """
    Create the editor for the text of one project file.

    Args:
      text: Text of the project file, or `None` when the project has none.
      lists: Lists to complete, each with the entry it must hold.
      subject: What the entries leave out of the checks, as a hand-edit note names it.
    """

    # the document as read, None when the project has no project file
    self.text: str | None = text

    # the lists to complete and the word a hand-edit note uses for their entries
    self.lists: tuple[ExcludeList, ...] = lists
    self.subject: str = subject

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
      - Appends to `manual_edits` a note on each edit left to the operator.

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
      return None, { item.name: ABSENT for item in self.lists }

    # guard: a file that does not parse is the operator's to repair; nothing is written
    try:
      tool = tomllib.loads(self.text).get(TOOL, {})
    except tomllib.TOMLDecodeError as error:
      return self._refuse(f"{PYPROJECT} is not valid TOML ({error}) — add the {self.subject} entries by hand")

    # guard: a `tool` key that is not a table holds no checker section to extend
    if not isinstance(tool, dict):
      return self._refuse(f"`{TOOL}` in {PYPROJECT} is not a table — add the {self.subject} entries by hand")

    # each list is completed on the document the previous edit left
    text = self.text
    states: dict[str, str] = {}
    for item in self.lists:
      text, states[item.name] = self._extend(text, tool, item)
    return text, states


  def _refuse(self, note: str) -> tuple[str | None, dict[str, str]]:
    """
    Leave every list to the operator when the document holds no checker section to edit.

    Notes:
      - Appends `note` to `manual_edits`.

    Args:
      note: The hand edit to name.

    Returns:
      A pair of the document as read and every list marked for a hand edit.
    """
    self.manual_edits.append(note)
    return self.text, { item.name: MANUAL_EDIT for item in self.lists }


  def _extend(self, text: str, tool: dict, item: ExcludeList) -> tuple[str, str]:
    """
    Append the entry to one list when it lacks it.

    Notes:
      - Appends a note to `manual_edits` when the list is left to the operator.

    Args:
      text: Document to edit.
      tool: The parsed `tool` table of the document as read.
      item: List to complete and the entry it must hold.

    Returns:
      A pair of the document and the list's outcome.
    """
    table = tool.get(item.section)

    # guard: a section or key the project does not have is left for install to add whole
    if not isinstance(table, dict) or item.key not in table:
      return text, ABSENT
    current = table[item.key]

    # guard: a list that already holds the entry, in any spelling the operator may have used, needs nothing
    listed = [ values for values in ( current, table.get(item.sibling) ) if isinstance(values, list) ]
    if any(spelling in values for values in listed for spelling in ( item.entry, *item.spellings )):
      return text, UNCHANGED

    # the hand edit named whenever the list cannot be extended in place
    manual = f"{item.name} ([{TOOL}.{item.section}] {item.key}) — add {json.dumps(item.entry)} by hand"

    # guard: only an array is extended in place; any other value is the operator's to edit
    if not isinstance(current, list):
      self.manual_edits.append(manual)
      return text, MANUAL_EDIT

    # the edit must change nothing but the list, which must read as the old entries plus the new one
    edited = append_to_array(text, item.section, item.key, values = [ item.entry ])
    try:
      expected = tomllib.loads(text)
      expected[TOOL][item.section][item.key] = [ *current, item.entry ]
      accepted = edited != text and tomllib.loads(edited) == expected
    # a parse error means the edit did not land as intended
    except tomllib.TOMLDecodeError:
      accepted = False

    # guard: a rejected edit is never written; the operator is told what to do instead
    if not accepted:
      self.manual_edits.append(manual)
      return text, MANUAL_EDIT
    return edited, EXTENDED


  @classmethod
  def complete_file(cls,
                    path: Path,
                    *,
                    lists: tuple[ExcludeList, ...],
                    subject: str,
                    dry_run: bool = False) -> tuple[dict[str, str], list[str]]:
    """
    Complete the lists of a project file on disk.

    Notes:
      - Writes the file when a list gained its entry, unless `dry_run` is set.

    Args:
      path: Project file, which may be missing.
      lists: Lists to complete, each with the entry it must hold.
      subject: What the entries leave out of the checks, as a hand-edit note names it.
      dry_run: Whether to leave the file as it is and only answer.

    Returns:
      A pair of the outcome of each list and the notes on the edits left to the operator.

    Raises:
      OSError: If the file exists but cannot be read or written.
      UnicodeDecodeError: If the file is not UTF-8.
    """

    # the file travels as bytes both ways, so its line endings reach the edit and the disk untranslated
    text = path.read_bytes().decode(_ENCODING) if path.is_file() else None
    editor = cls(text, lists = lists, subject = subject)
    edited, states = editor.complete()

    # only a changed document is written
    if not dry_run and edited is not None and edited != text:
      path.write_bytes(edited.encode(_ENCODING))
    return states, editor.manual_edits
