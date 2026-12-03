#!/usr/bin/env python3

from __future__ import annotations

from typing import NamedTuple

import argparse
import json
import subprocess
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
import html_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_atomic_write import AtomicWriter  # noqa: E402


# Name of the verb, shown in its usage text and in front of its errors.
_PROG = "lazycortex-html drop-settings-section"

# The settings file the runner once read its checker settings from, relative to its settings root, the section that
# held them, and the checker keys the runner now reads from `project.toml` instead.
_SETTINGS_FILE = Path(".claude") / "lazy.settings.json"
_SECTION = "html"
_CHECKER_KEYS = frozenset({ "exclude", "allowed_languages", "max_line_length" })

# The listing of the settings files of a checkout, tracked and untracked alike, as paths ended by a zero byte.
_GIT_LIST = ( "git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
              f":(glob)**/{_SETTINGS_FILE.as_posix()}" )

# Encoding of the settings file.
_ENCODING = "utf-8"

# What became of the checker keys of one settings root.
_STATE_DROPPED = "dropped"
_STATE_ABSENT = "absent"

# Keys of a printed result line.
_RESULT_ROOT = "root"
_RESULT_STATE = "state"

# Characters of the JSON text the scanner steps over or stops at.
_WHITESPACE = " \t\r\n"
_QUOTE = '"'
_ESCAPE = "\\"
_OPENERS = "{["
_CLOSERS = "}]"
_COMMA = ","
_OBJECT_OPENER = "{"

# Exit codes: the work done or the condition held, the condition of `--check` not held, and a file that cannot be
# judged or written.
_EXIT_OK = 0
_EXIT_NO_MATCH = 1
_EXIT_ERROR = 2


# ----------------------------------------------------------------------------------------
class SettingsDropError(Exception):
  """
  Error for a settings file whose checker keys cannot be judged or removed.
  """


# ----------------------------------------------------------------------------------------
class _Member(NamedTuple):
  """
  One member of a JSON object in the settings text, located by offsets.

  Attributes:
    key: Name of the member.
    key_start: Offset where the key starts.
    value_start: Offset where the value starts.
    value_end: Offset just after the value.
  """

  key: str
  key_start: int
  value_start: int
  value_end: int


# ----------------------------------------------------------------------------------------
class CheckerKeysDropper:
  """
  Remover of the runner's old checker keys from the `html` section of the settings file of one settings root.

  The checker now reads these settings from `[html.hcf]` of `project.toml`. The project-runner key `check_cmd` and
  every other key of the section stay, and a section the removal leaves empty is removed with them.
  """

  def __init__(self, root: Path) -> None:
    """
    Prepare the removal for one settings root.

    Args:
      root: Directory whose settings file loses the checker keys.
    """

    # the settings file of the root
    self._path: Path = root / _SETTINGS_FILE

  def has_checker_keys(self) -> bool:
    """
    Tell whether the top-level `html` section of the settings file still holds a checker key.

    Notes:
      - Reads the settings file.

    Returns:
      True when the `html` section is an object holding one of the checker keys; False when the section is absent,
      holds none of them or is not an object, and when the file is absent.

    Raises:
      SettingsDropError: If the file cannot be read as one JSON object.
    """

    # guard: no settings file holds no checker key
    if not self._path.is_file():
      return False
    return self._holds_checker_keys(self._read()[1])

  def drop(self) -> str:
    """
    Remove the checker keys from the `html` section of the settings file, and the section when nothing else is left.

    Take out only `exclude`, `allowed_languages` and `max_line_length`; `check_cmd` and every other key of the
    section stay. A section that holds none of them, including a value that is not an object, is left as it is.

    Guarantees:
      - Every byte of the file outside the removed members stays as it was.
      - Every other key of the section stays.
      - A file whose section holds no checker key is never written, and a second run writes nothing.
      - A file that cannot be read as one JSON object is never written.

    Notes:
      - Reads the settings file, and writes it only when its section holds a checker key, replacing it in one step
        so it never holds a part of the new text.

    Returns:
      `dropped` when checker keys were removed, `absent` when the section held none or the file does not exist.

    Raises:
      SettingsDropError: If the file cannot be read as one JSON object, the text without the checker keys would
        not read back as the file without them, or the file cannot be written.
    """

    # Contract:
    # Every byte of the settings file outside the removed members stays as it was, and every key of the section
    # other than the checker keys stays: the file is the operator's, the section keeps the project-runner key, and
    # the file holds the settings of every plugin.

    # Contract:
    # A file whose section holds no checker key is never written, a second run writes nothing, and a file that
    # cannot be read as one JSON object is never written.

    # guard: no settings file holds no checker key
    if not self._path.is_file():
      return _STATE_ABSENT

    # guard: a file whose section holds no checker key is left as it is
    text, data = self._read()
    if not self._holds_checker_keys(data):
      return _STATE_ABSENT

    # every stretch the removal takes out leaves the text, the last one first so earlier offsets hold
    for start, end in reversed(self._find_spans(text)):
      text = text[:start] + text[end:]

    # guard: the new text reads back as the old object without the checker keys, or nothing is written
    try:
      after = json.loads(text)
    except ValueError as error:
      raise SettingsDropError(f"cannot remove the checker keys of `{_SECTION}` from {self._path}: "
                              f"{error}") from error
    if after != self._strip_checker_keys(data):
      raise SettingsDropError(f"cannot remove the checker keys of `{_SECTION}` from {self._path} "
                              f"without changing other settings")

    # guard: the file loses the checker keys in one step, or keeps its bytes and the failure is raised
    if not AtomicWriter.write_verified(self._path, text.encode(_ENCODING)):
      raise SettingsDropError(f"cannot write {self._path}")
    return _STATE_DROPPED

  def _read(self) -> tuple[str, dict]:
    """
    Read the settings file as text and as a JSON object.

    Returns:
      The text and the object it holds.

    Raises:
      SettingsDropError: If the file cannot be read or does not hold one JSON object.
    """

    # the text, parsed
    try:
      text = self._path.read_text(encoding = _ENCODING)
      data = json.loads(text)
    except (OSError, ValueError) as error:
      raise SettingsDropError(f"cannot read {self._path}: {error}") from error

    # guard: the file is one object
    if not isinstance(data, dict):
      raise SettingsDropError(f"{self._path} must hold one JSON object")
    return text, data

  @staticmethod
  def _holds_checker_keys(data: dict) -> bool:
    """
    Tell whether the parsed settings hold a checker key in their section.

    Args:
      data: The parsed settings file.

    Returns:
      True when the top-level section is an object with at least one checker key.
    """

    # only an object section has keys at all
    section = data.get(_SECTION)
    return isinstance(section, dict) and not _CHECKER_KEYS.isdisjoint(section)

  @staticmethod
  def _strip_checker_keys(data: dict) -> dict:
    """
    Build the settings the removal must leave.

    Args:
      data: The parsed settings file, whose section is an object.

    Returns:
      A copy without the checker keys, and without the section when nothing else was in it.
    """

    # the section without its checker keys
    expected = dict(data)
    rest = { key: value for key, value in data[_SECTION].items() if key not in _CHECKER_KEYS }

    # a section left empty goes as a whole
    if rest:
      expected[_SECTION] = rest
    else:
      del expected[_SECTION]
    return expected

  @classmethod
  def _find_spans(cls, text: str) -> list[tuple[int, int]]:
    """
    Find the stretches of text the removal of the checker keys takes out.

    Args:
      text: The text of a file that holds one JSON object.

    Returns:
      The stretches, in text order and never overlapping: the checker members of each object section, or the
      whole section member when it holds nothing but checker keys.
    """

    # the members of the object, and which of them leave as a whole
    members = cls._find_members(text, cls._skip_space(text, 0))
    removed = [ False ] * len(members)
    spans: list[tuple[int, int]] = []
    for position, member in enumerate(members):
      # guard: only an object named after the section holds checker keys
      if member.key != _SECTION or text[member.value_start] != _OBJECT_OPENER:
        continue

      # a section holding checker keys only leaves whole; any other loses just its checker members
      inner = cls._find_members(text, member.value_start)
      checker = [ entry.key in _CHECKER_KEYS for entry in inner ]
      if checker and all(checker):
        removed[position] = True
      else:
        spans.extend(cls._find_run_spans(inner, checker))

    # the whole sections join the stretches, which stay apart since a section's own stretches lie inside its braces
    spans.extend(cls._find_run_spans(members, removed))
    return sorted(spans)

  @classmethod
  def _find_members(cls, text: str, opener: int) -> list[_Member]:
    """
    Locate the members of one JSON object in the text.

    Args:
      text: The JSON text.
      opener: Offset of the brace that opens the object.

    Returns:
      The members, in text order.
    """

    # each member is a key, a colon and a value, the next one after a comma
    members: list[_Member] = []
    index = opener + 1
    while (index := cls._skip_space(text, index)) < len(text) and text[index] not in _CLOSERS:
      # the key, the colon after it, and the value after that
      key_start = index
      key_end = cls._skip_value(text, index)
      value_start = cls._skip_space(text, cls._skip_space(text, key_end) + 1)
      value_end = cls._skip_value(text, value_start)
      members.append(_Member(json.loads(text[key_start:key_end]), key_start, value_start, value_end))

      # a comma leads to the next member
      index = cls._skip_space(text, value_end)
      if index < len(text) and text[index] == _COMMA:
        index += 1
    return members

  @staticmethod
  def _find_run_spans(members: list[_Member], removed: list[bool]) -> list[tuple[int, int]]:
    """
    Find the stretches of text that take out the marked members of one object with their separators.

    Args:
      members: The members of the object, in text order.
      removed: For each member, whether it leaves.

    Returns:
      One stretch per run of adjacent marked members, in text order: a run with a member after it from its first
      key to that member's key; a run at the end from the end of the member before it; a run of every member from
      its first key to its last value.
    """

    # each run of marked members is taken out together, so neighbouring stretches never overlap
    spans: list[tuple[int, int]] = []
    position = 0
    while position < len(members):
      # guard: a kept member stays
      if not removed[position]:
        position += 1
        continue

      # the run of marked members that starts here
      first = position
      while position < len(members) and removed[position]:
        position += 1

      # the separator that goes with the run is the one that keeps the rest a valid object
      if position < len(members):
        spans.append(( members[first].key_start, members[position].key_start ))
      elif first > 0:
        spans.append(( members[first - 1].value_end, members[position - 1].value_end ))
      else:
        spans.append(( members[first].key_start, members[position - 1].value_end ))
    return spans

  @staticmethod
  def _skip_space(text: str, index: int) -> int:
    """
    Step over whitespace.

    Args:
      text: The JSON text.
      index: Where to start.

    Returns:
      The offset of the first character that is not whitespace, or the end of the text.
    """

    # whitespace between tokens carries no meaning
    while index < len(text) and text[index] in _WHITESPACE:
      index += 1
    return index

  @staticmethod
  def _skip_value(text: str, index: int) -> int:
    """
    Step over one JSON value: a string, an object, an array, or a bare word or number.

    Args:
      text: The JSON text.
      index: Where the value starts.

    Returns:
      The offset just after the value.
    """

    # depth counts the open objects and arrays; a string is stepped over whole, escapes included
    depth = 0
    in_string = False
    while index < len(text):
      char = text[index]
      if in_string:
        if char == _ESCAPE:
          index += 1
        elif char == _QUOTE:
          in_string = False
          if depth == 0:
            return index + 1
      elif char == _QUOTE:
        in_string = True
      elif char in _OPENERS:
        depth += 1
      elif char in _CLOSERS:
        # a closer at depth zero ends a bare word, and one that brings the depth back to zero ends the value
        if depth == 0:
          return index
        depth -= 1
        if depth == 0:
          return index + 1
      elif depth == 0 and ( char == _COMMA or char in _WHITESPACE ):
        return index
      index += 1
    return index


# ----------------------------------------------------------------------------------------
class SettingsRootFinder:
  """
  Finder of the settings roots of a repository: the directories whose settings file the runner may have read.
  """

  @staticmethod
  def find_all(repo: Path) -> list[Path]:
    """
    Find every settings root of a repository.

    Notes:
      - Runs `git ls-files` inside a checkout.

    Args:
      repo: Root of the repository.

    Returns:
      The repository root first, then every directory below it that holds a settings file, tracked or untracked
      and not ignored, in path order; the root alone outside git.

    Raises:
      SettingsDropError: If git cannot list the files of a checkout.
    """

    # guard: outside git only the root's own settings file counts
    if html_locator.find_checkout_toplevel(repo) is None:
      return [ repo ]

    # the settings files git knows of, tracked or not
    try:
      result = subprocess.run(list(_GIT_LIST), cwd = repo, capture_output = True, check = False)
    except OSError as error:
      raise SettingsDropError(f"cannot list the settings files of {repo}: {error}") from error

    # guard: a listing that failed would hide a nested settings root
    if result.returncode != 0:
      raise SettingsDropError(f"cannot list the settings files of {repo}: "
                              f"{result.stderr.decode(_ENCODING, errors = 'replace').strip()}")

    # each file's settings root is the folder above its `.claude/`; the repository root always leads
    nested = { ( repo / name.decode(_ENCODING) ).parent.parent for name in result.stdout.split(b"\0") if name }
    return [ repo, *sorted(root for root in nested if root != repo) ]


def main(argv: list[str]) -> int:
  """
  Run the `drop-settings-section` verb and print one JSON line per settings root.

  Remove the old checker keys from the `html` section of `.claude/lazy.settings.json` of every settings root of the
  checkout; `check_cmd` and every other key of the section stay. With `--check` nothing is written and the exit
  status tells whether a checker key is still held.

  Notes:
    - Rewrites the settings file of each root that holds a checker key, and only that file.
    - Writes the result lines to standard output, and a one-line error to standard error.

  Args:
    argv: Command-line arguments, without the program name.

  Returns:
    0 after every settings root was handled; with `--check`, 0 while any settings root holds a checker key and 1
    when none does; 2 after a one-line error on standard error when a file cannot be read or written, the settings
    root at fault left as it was.

  Raises:
    SystemExit: With exit status 2 when the command line cannot be parsed, and 0 when it asks for its help text.
  """

  # the repository the verb works in, and whether it only tells if a checker key is left
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = _PROG, description = "Remove the old checker keys `exclude`, "
                                                               "`allowed_languages` and `max_line_length` from the "
                                                               "`html` section of every .claude/lazy.settings.json "
                                                               "of the checkout; `check_cmd` and every other key "
                                                               "stay.")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "directory inside the repository (default: the current one)")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true",
                      help = "exit 0 when a settings file still holds a checker key, 1 when none does")
  args = parser.parse_args(argv)

  # a file that cannot be judged or written, or a checkout git cannot list, stops the verb with one line
  repo = html_locator.query_repo_root(args.cwd)
  try:
    roots = SettingsRootFinder.find_all(repo)

    # a check only tells whether a checker key is left anywhere
    if args.check:
      return _EXIT_OK if any(CheckerKeysDropper(root).has_checker_keys() for root in roots) else _EXIT_NO_MATCH

    # each root loses its checker keys, and its line names it
    for root in roots:
      state = CheckerKeysDropper(root).drop()
      print(json.dumps({ _RESULT_ROOT: root.relative_to(repo).as_posix(), _RESULT_STATE: state }))
  except SettingsDropError as error:
    sys.stderr.write(f"{_PROG}: {error}\n")
    return _EXIT_ERROR
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
