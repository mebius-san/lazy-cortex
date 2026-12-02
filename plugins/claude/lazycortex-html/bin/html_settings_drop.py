#!/usr/bin/env python3

from __future__ import annotations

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


# Name of the verb, shown in its usage text and in front of its errors.
_PROG = "lazycortex-html drop-settings-section"

# The settings file the runner once read its settings from, relative to its settings root, and the section it read.
_SETTINGS_FILE = Path(".claude") / "lazy.settings.json"
_SECTION = "html"

# The listing of the settings files of a checkout, tracked and untracked alike, as paths ended by a zero byte.
_GIT_LIST = ( "git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
              f":(glob)**/{_SETTINGS_FILE.as_posix()}" )

# Encoding of the settings file.
_ENCODING = "utf-8"

# What became of the section of one settings root.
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

# Exit codes: the work done or the condition held, the condition of `--check` not held, and a file that cannot be
# judged or written.
_EXIT_OK = 0
_EXIT_NO_MATCH = 1
_EXIT_ERROR = 2


# ----------------------------------------------------------------------------------------
class SettingsDropError(Exception):
  """
  Error for a settings file whose section cannot be judged or removed.
  """


# ----------------------------------------------------------------------------------------
class SectionDropper:
  """
  Remover of the runner's old section from the settings file of one settings root.
  """

  def __init__(self, root: Path) -> None:
    """
    Prepare the removal for one settings root.

    Args:
      root: Directory whose settings file loses the section.
    """

    # the settings file of the root
    self._path: Path = root / _SETTINGS_FILE

  def has_section(self) -> bool:
    """
    Tell whether the settings file still carries the section.

    Notes:
      - Reads the settings file.

    Returns:
      True when the file holds the section at its top level; False when it does not or the file is absent.

    Raises:
      SettingsDropError: If the file cannot be read as one JSON object.
    """

    # guard: no settings file carries no section
    if not self._path.is_file():
      return False
    return _SECTION in self._read()[1]

  def drop(self) -> str:
    """
    Remove the section from the settings file.

    Guarantees:
      - Every byte of the file outside the removed member stays as it was.
      - A file without the section is never written, and a second run writes nothing.
      - A file that cannot be read as one JSON object is never written.

    Notes:
      - Reads the settings file, and writes it only when it holds the section.

    Returns:
      `dropped` when the section was removed, `absent` when the file had none or does not exist.

    Raises:
      SettingsDropError: If the file cannot be read as one JSON object, the text without the section would not
        read back as the file without the section, or the file cannot be written.
    """

    # Contract:
    # Every byte of the settings file outside the removed member stays as it was: the file is the operator's and
    # holds the settings of every plugin.

    # Contract:
    # A file without the section is never written, a second run writes nothing, and a file that cannot be read
    # as one JSON object is never written.

    # guard: no settings file carries no section
    if not self._path.is_file():
      return _STATE_ABSENT

    # guard: a file without the section is left as it is
    text, data = self._read()
    if _SECTION not in data:
      return _STATE_ABSENT

    # every member named after the section leaves the text, the last one first so earlier offsets hold
    for start, end in reversed(self._find_spans(text)):
      text = text[:start] + text[end:]

    # guard: the new text reads back as the old object without the section, or nothing is written
    expected = { key: value for key, value in data.items() if key != _SECTION }
    try:
      after = json.loads(text)
    except ValueError as error:
      raise SettingsDropError(f"cannot remove `{_SECTION}` from {self._path}: {error}") from error
    if after != expected:
      raise SettingsDropError(f"cannot remove `{_SECTION}` from {self._path} without changing other settings")

    # the file loses the section
    try:
      self._path.write_text(text, encoding = _ENCODING)
    except OSError as error:
      raise SettingsDropError(f"cannot write {self._path}: {error}") from error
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

  @classmethod
  def _find_spans(cls, text: str) -> list[tuple[int, int]]:
    """
    Find the stretches of text that removing each top-level member named after the section takes out.

    Args:
      text: The text of a file that holds one JSON object.

    Returns:
      The stretches, in text order: a member with a member after it is taken from its key to the next key; the
      last member of several from the end of the member before it; a lone member from its key to its end.
    """

    # the members of the object: where each key starts and where its value ends
    members: list[tuple[str, int, int]] = []
    index = cls._skip_space(text, 0) + 1
    while (index := cls._skip_space(text, index)) < len(text) and text[index] not in _CLOSERS:
      # the key, the colon after it, and the value after that
      key_start = index
      key_end = cls._skip_value(text, index)
      value_end = cls._skip_value(text, cls._skip_space(text, cls._skip_space(text, key_end) + 1))
      members.append(( json.loads(text[key_start:key_end]), key_start, value_end ))

      # a comma leads to the next member
      index = cls._skip_space(text, value_end)
      if index < len(text) and text[index] == _COMMA:
        index += 1

    # each member of the section's name gives the stretch that leaves the text with it
    spans: list[tuple[int, int]] = []
    for position, ( key, key_start, value_end ) in enumerate(members):
      if key != _SECTION:
        continue
      if position + 1 < len(members):
        spans.append(( key_start, members[position + 1][1] ))
      elif position > 0:
        spans.append(( members[position - 1][2], value_end ))
      else:
        spans.append(( key_start, value_end ))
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

  Notes:
    - Writes the result lines to standard output, and a one-line error to standard error.

  Args:
    argv: Command-line arguments, without the program name.

  Returns:
    0 after every settings root was handled; with `--check`, 0 when a settings root still holds the section and 1
    when none does; 2 after a one-line error on standard error, the settings root at fault left as it was.

  Raises:
    SystemExit: With exit status 2 when the command line cannot be parsed, and 0 when it asks for its help text.
  """

  # the repository the verb works in, and whether it only tells if a section is left
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = _PROG, description = "Remove the old `html` section from every "
                                                               ".claude/lazy.settings.json of the checkout.")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "directory inside the repository (default: the current one)")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true",
                      help = "exit 0 when a settings file still holds the section, 1 when none does")
  args = parser.parse_args(argv)

  # a file that cannot be judged or written, or a checkout git cannot list, stops the verb with one line
  repo = html_locator.query_repo_root(args.cwd)
  try:
    roots = SettingsRootFinder.find_all(repo)

    # a check only tells whether a section is left anywhere
    if args.check:
      return _EXIT_OK if any(SectionDropper(root).has_section() for root in roots) else _EXIT_NO_MATCH

    # each root loses its section, and its line names it
    for root in roots:
      state = SectionDropper(root).drop()
      print(json.dumps({ _RESULT_ROOT: root.relative_to(repo).as_posix(), _RESULT_STATE: state }))
  except SettingsDropError as error:
    sys.stderr.write(f"{_PROG}: {error}\n")
    return _EXIT_ERROR
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
