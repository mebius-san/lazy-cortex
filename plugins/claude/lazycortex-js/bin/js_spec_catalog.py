#!/usr/bin/env python3
"""
Add the spec catalog to the exclude lists of the JavaScript checks, as the `exclude-spec-catalog` verb of the
lazycortex-js plugin.

`lazycortex-js exclude-spec-catalog [--check] [--cwd <dir>]` appends the catalog's directory, `specs` unless
`spec.vault_root` names another, to the `exclude` lists of the `jscf` and `pch` settings in `package.json` and to
`exclude` of `tsconfig.json`, when a list does not name it yet, and keeps every other byte of both files.
"""

from __future__ import annotations

from typing import NamedTuple

import argparse
import json
import re
import sys
from pathlib import Path, PurePosixPath

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import js_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from js_install_phases import JsonTextEditor  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Where the project's settings live, the key in them that names the spec catalog, and the catalog of a project that
# names none.
_SETTINGS_REL = ".claude/lazy.settings.json"
_SECTION_SPEC = "spec"
_KEY_VAULT_ROOT = "vault_root"
DEFAULT_CATALOG = "specs"

# The outcomes of one list; the last one is for a setting that names no directory of the project
EXTENDED, UNCHANGED, ABSENT, MANUAL_EDIT = "extended", "unchanged", "absent", "manual-edit"
STATE_NO_CATALOG = "no-catalog"

# The text encoding of the project files
_ENCODING = "utf-8"

# The path separator of settings, and the segment that climbs to the parent directory
_SEPARATOR = "/"
_PARENT_SEGMENT = ".."

# Line endings of the project files
_LF, _CRLF = "\n", "\r\n"

# A string of a JSON text, and what TypeScript allows between its tokens on top of JSON: comments, and a comma after
# the last member. A string is matched first, so nothing inside one is taken for either.
_STRING = r'"(?:[^"\\\n]|\\.)*"'
_COMMENT_RE = re.compile(_STRING + r"|//[^\r\n]*|/\*.*?\*/", re.DOTALL)
_TRAILING_COMMA_RE = re.compile(_STRING + r"|,(?=\s*[}\]])")
_QUOTE = '"'
_LINE_COMMENT = "//"

# Name of the verb, shown in its usage text and in front of a failure
_PROG = "lazycortex-js exclude-spec-catalog"

# The exit codes of `--check` with an edit owed and with none, and of a failed run under every flag
_EXIT_OWED = 0
_EXIT_CLEAN = 1
_EXIT_FAILED = 2


class ExcludeList(NamedTuple):
  """
  One exclude list of a project file and the entry it must hold.

  Attributes:
    name: Name the receipt keys the list by.
    path: Keys leading from the top of the file to the list.
    entry: Entry the list must hold, `{0}` standing for the catalog.
  """

  name: str
  path: tuple[str, ...]
  entry: str


# Each project file with its lists. The plugin's own checkers anchor an entry with a leading slash at the project
# root; TypeScript reads every entry from there.
_PACKAGE = "package.json"
_TSCONFIG = "tsconfig.json"
_LISTS = {
  _PACKAGE: (
    ExcludeList("jscf.exclude", ( "lazy-js", "jscf", "exclude" ), "/{0}/"),
    ExcludeList("pch.exclude", ( "lazy-js", "pch", "exclude" ), "/{0}/"),
  ),
  _TSCONFIG: ( ExcludeList("tsconfig.exclude", ( "exclude", ), "{0}"), ),
}

# The spellings an operator may have named the catalog in
_SPELLINGS = (
  "{0}", "{0}/", "/{0}", "/{0}/", "./{0}", "./{0}/", "**/{0}", "**/{0}/**", "{0}/*", "{0}/**", "{0}/**/*",
)


class ExcludeListWriter:
  """
  Editor that adds the spec catalog to the exclude lists of one project file.

  Attributes:
    file: Name of the project file.
    text: The file's text, as edited so far.
    manual_edits: One note per list the operator has to extend by hand.
  """

  def __init__(self, file: str, text: str) -> None:
    """
    Prepare the editor over the text of one project file.

    Args:
      file: Name of the project file.
      text: Text of the file.
    """
    self.file: str = file
    self.text: str = text
    self.manual_edits: list[str] = []


  def extend(self, item: ExcludeList, catalog: str) -> str:
    """
    Append the catalog to one list when the list does not name it.

    Guarantees:
      - Nothing but the new entry and its separator is written into the text.

    Notes:
      - Updates `text` when the list is extended.
      - Appends a note to `manual_edits` when the list is left to the operator.

    Args:
      item: List to extend.
      catalog: Directory of the catalog, relative to the project root.

    Returns:
      The outcome of the list.
    """
    entry = item.entry.format(catalog)

    # the value the path leads to; a missing key on the way leaves the list for install to add
    try:
      plain = self._read_plain(self.text)
      value = json.loads(plain)
      for key in item.path:
        # guard: a section that is no object holds no list to extend
        if not isinstance(value, dict):
          return self._refuse(item, entry)
        if key not in value:
          return ABSENT
        value = value[key]
    # the file does not parse, which is the operator's to repair
    except ValueError:
      return self._refuse(item, entry)

    # guard: only a list is extended
    if not isinstance(value, list):
      return self._refuse(item, entry)

    # guard: a list that names the catalog, in any common spelling, stays as it is
    if any(spelling.format(catalog) in value for spelling in _SPELLINGS):
      return UNCHANGED

    # the edit must change nothing but the list, which must read as the old entries plus the new one
    edited = self._append(plain, item.path, entry)
    expected = json.loads(plain)
    holder = expected
    for key in item.path[:-1]:
      holder = holder[key]
    holder[item.path[-1]] = [ *value, entry ]
    try:
      accepted = json.loads(self._read_plain(edited)) == expected
    # a parse error means the edit did not land as intended
    except ValueError:
      accepted = False

    # guard: a rejected edit is never written
    if not accepted:
      return self._refuse(item, entry)
    self.text = edited
    return EXTENDED


  def _refuse(self, item: ExcludeList, entry: str) -> str:
    """
    Leave a list to the operator.

    Notes:
      - Appends a note to `manual_edits`.

    Args:
      item: The list.
      entry: Entry to add by hand.

    Returns:
      The outcome of the list.
    """
    self.manual_edits.append(f"`{'.'.join(item.path)}` in {self.file} — add {json.dumps(entry)} by hand")
    return MANUAL_EDIT


  def _read_plain(self, text: str) -> str:
    """
    Blank out what TypeScript allows in its project file and JSON does not.

    Args:
      text: Text of the project file.

    Returns:
      The text with comments and trailing commas replaced by as many spaces, so every offset stays; the text itself
      for a file that must be plain JSON.
    """
    # guard: only the TypeScript project file may hold comments
    if self.file != _TSCONFIG:
      return text
    bare = _COMMENT_RE.sub(self._blank, text)
    return _TRAILING_COMMA_RE.sub(self._blank, bare)


  @staticmethod
  def _blank(match: re.Match[str]) -> str:
    """
    Replace a match by spaces unless it is a string.

    Args:
      match: A string, a comment or a trailing comma.

    Returns:
      Text of the same length.
    """
    found = match.group()
    return found if found.startswith(_QUOTE) else " " * len(found)


  def _append(self, plain: str, path: tuple[str, ...], entry: str) -> str:
    """
    Write an entry behind the last one of a list, in the layout the list already has.

    Args:
      plain: The text without comments and trailing commas, offset for offset.
      path: Keys leading to the list.
      entry: Entry to write.

    Returns:
      The edited text.
    """
    # where the list, its last entry and the last text before the closing bracket end
    start, end = JsonTextEditor(plain).locate(path)
    last_end = len(plain[:end - 1].rstrip())
    tail = len(self.text[:end - 1].rstrip())
    is_empty = last_end == start + 1
    has_comma = self.text[last_end:tail].lstrip().startswith(",")

    # an entry on a line of its own is followed by one on a line of its own; so is a line comment, which would
    # otherwise swallow the new entry
    line = self.text[self.text.rfind(_LF, 0, last_end) + 1:last_end]
    indent = line[:len(line) - len(line.lstrip())]
    is_own_line = not is_empty and _LF in self.text[start:last_end]
    newline = _CRLF if _CRLF in self.text else _LF
    if is_own_line or _LINE_COMMENT in self.text[last_end:tail]:
      gap = newline + indent
    else:
      gap = "" if is_empty else " "

    # the separator goes right behind the last entry, the new one behind whatever comment follows it
    comma = "" if is_empty or has_comma else ","
    addition = gap + json.dumps(entry, ensure_ascii = False) + ( "," if has_comma else "" )
    return self.text[:last_end] + comma + self.text[last_end:tail] + addition + self.text[tail:]


def find_catalog(repo: Path) -> str | None:
  """
  Name the directory of the project's spec catalog.

  Args:
    repo: Root of the checkout.

  Returns:
    The directory relative to the root, without surrounding slashes: `spec.vault_root` of the project settings, or
    `specs` when the settings name none. `None` when the setting names the root itself, an absolute path or a path
    that climbs out through `..`.

  Raises:
    OSError: If the settings file exists but cannot be read.
    ValueError: If the settings file is not valid JSON.
  """
  # guard: a project without settings keeps its catalog in the default place
  path = repo / _SETTINGS_REL
  if not path.exists():
    return DEFAULT_CATALOG

  # only a non-empty string names a catalog; anything else reads as unset
  settings = json.loads(path.read_text(encoding = "utf-8"))
  spec = settings.get(_SECTION_SPEC) if isinstance(settings, dict) else None
  value = spec.get(_KEY_VAULT_ROOT) if isinstance(spec, dict) else None
  if not isinstance(value, str) or not value:
    return DEFAULT_CATALOG

  # guard: the root itself, an absolute path and a climb name no directory of the project
  catalog = PurePosixPath(value)
  if not catalog.parts or value.startswith(_SEPARATOR) or _PARENT_SEGMENT in catalog.parts:
    return None
  return catalog.as_posix()


def complete_files(repo: Path, catalog: str, *, dry_run: bool = False) -> tuple[dict[str, str], list[str]]:
  """
  Add the spec catalog to every exclude list of the project files that lacks it.

  Notes:
    - Writes each file whose list gained the entry, unless `dry_run` is set.

  Args:
    repo: Root of the checkout.
    catalog: Directory of the catalog, relative to the root.
    dry_run: Whether to leave the files as they are and only answer.

  Returns:
    A pair of the outcome of each list and the notes on the edits left to the operator.

  Raises:
    OSError: If a file exists but cannot be read or written.
    UnicodeDecodeError: If a file is not UTF-8.
  """
  states: dict[str, str] = {}
  notes: list[str] = []
  for file, items in _LISTS.items():
    # guard: a file the project does not have is left for install to create
    path = repo / file
    if not path.is_file():
      states.update({ item.name: ABSENT for item in items })
      continue

    # the file travels as bytes both ways, so its line endings reach the edit and the disk untranslated
    original = path.read_bytes().decode(_ENCODING)
    writer = ExcludeListWriter(file, original)
    states.update({ item.name: writer.extend(item, catalog) for item in items })
    notes.extend(writer.manual_edits)

    # only a changed file is written
    if not dry_run and writer.text != original:
      path.write_bytes(writer.text.encode(_ENCODING))
  return states, notes


def main(argv: list[str]) -> int:
  """
  Complete the exclude lists of `package.json` and `tsconfig.json` with the spec catalog.

  Guarantees:
    - With `--check`, writes nothing, prints nothing, and exits 0 when a run without it would extend a list or
      leave a hand edit to the operator, and 1 when it would do neither, so a migration step that runs `--check`
      still runs while a hand edit is owed.
    - Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer "nothing owed".

  Notes:
    - Without `--check`, prints one JSON object with `lists`, the outcome of each exclude list (`extended`,
      `unchanged`, `absent`, `manual-edit`, or `no-catalog` when the settings name no directory of the project),
      and `manual_edits`, the notes on the edits the operator has to make by hand.
    - Without `--check`, writes each project file whose list gained its entry.
    - Without `--cwd`, works in the checkout of `$LAZY_REPO_ROOT`, else of the current directory.
    - On failure, writes one line naming the error to stderr.

  Args:
    argv: Command-line arguments without the program name. `--check` only reports whether an edit is owed; `--cwd`
      names the directory whose checkout holds the project files.

  Returns:
    With `--check`, 0 when an edit is owed and 1 when none is; 0 otherwise; 2 when the run failed.

  Raises:
    SystemExit: With exit code 2 when `argv` holds an unknown or malformed argument, and with 0 when it asks for
      the usage help.
  """

  # Contract:
  # With `--check` the command writes and prints nothing. It exits 0 when a run without it would extend a list
  # or leave a hand edit to the operator (a list that cannot be extended in place), and 1 when it would do
  # neither (every list is unchanged or absent, or the settings name no catalog inside the project). The migration
  # step's `applies_when` predicate builds on this answer: a hand edit still owed keeps the step running, so its
  # receipt names that edit.

  # Contract:
  # Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer "nothing owed".

  # Domain(install.reconciliation):
  # # Spec catalog left out of the JavaScript checks
  # The spec catalog holds documents and their attachments, not the project's code, and the JavaScript checks
  # leave it out. Only the catalog in the project root is meant, so the entry written for each checker is anchored
  # to the root in the way that checker reads its paths. The catalog is the directory the project's spec settings
  # name, `specs` when they name none. A setting that names the root itself, an absolute path or a path climbing
  # out of the project names no catalog: nothing is excluded and the operator is told.
  # A project installed before the exclusion existed keeps its own lists, so the entry is reconciled into them. It
  # is appended at the end of a list that does not name the catalog yet, and nothing else in the project's files
  # changes. An entry the operator already wrote for the catalog, in any of the usual spellings, counts and stays
  # as written, even one that also covers other directories of that name. A project file, checker section or list
  # the project does not have is left alone for install to add whole. A list that cannot be extended in place is
  # left to the operator with a note naming the entry to add by hand, and the reconciliation stays owed until the
  # operator has made that edit.

  # the flags the migration step and an operator pass
  parser = argparse.ArgumentParser(prog = _PROG)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # the settings and the project file at the checkout toplevel of the directory
  try:
    # guard: a directory that does not exist has no project to migrate
    if args.cwd is not None and not Path(args.cwd).is_dir():
      raise NotADirectoryError(args.cwd)
    repo = js_locator.query_repo_root(args.cwd)
    catalog = find_catalog(repo)

    # a setting that names no directory of the project leaves nothing to exclude
    if catalog is None:
      states = { item.name: STATE_NO_CATALOG for items in _LISTS.values() for item in items }
      notes = [ f"`{_SECTION_SPEC}.{_KEY_VAULT_ROOT}` in {repo / _SETTINGS_REL} names no directory inside "
                "the project" ]
    else:
      states, notes = complete_files(repo, catalog, dry_run = args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing owed"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"{_PROG}: {error!r}\n")
    return _EXIT_FAILED

  # a check answers through its exit code alone; a list left to the operator stays owed, so the step runs and its
  # receipt names the hand edit
  if args.check:
    return _EXIT_OWED if { EXTENDED, MANUAL_EDIT } & set(states.values()) else _EXIT_CLEAN

  # the receipt goes to stdout for the migrate report to quote
  print(json.dumps({ "lists": states, "manual_edits": notes }, ensure_ascii = False))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
