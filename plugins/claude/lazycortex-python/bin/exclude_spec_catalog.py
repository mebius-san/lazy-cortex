#!/usr/bin/env python3

"""
Completion of the checker exclude lists of a project's `pyproject.toml` with the spec catalog.

Backs the `exclude-spec-catalog` verb: the spec catalog in the project root, `specs` unless `spec.vault_root` names
another directory, holds documents and their attachments, not the project's code. The verb appends the catalog to
each list that does not name it yet and leaves every other byte of the file as it was.
"""

from __future__ import annotations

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
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from exclude_lists import EXTENDED, MANUAL_EDIT, PYPROJECT, ExcludeList, ExcludeListEditor  # noqa: E402


# Where the project's settings live, the key in them that names the spec catalog, and the catalog of a project that
# names none.
_SETTINGS_REL = ".claude/lazy.settings.json"
_SECTION_SPEC = "spec"
_KEY_VAULT_ROOT = "vault_root"
DEFAULT_CATALOG = "specs"

# What the entries leave out, as a hand-edit note names it
_SUBJECT = "spec catalog"

# Each checker list as (section, key, entry, sibling list whose entries count too). Every entry names the catalog in
# the project root only, in the way its tool anchors a path, so a `specs` directory elsewhere stays checked. `{0}`
# is the catalog's path and `{1}` the same path escaped for a regular expression. The pylint entry names the files
# under the catalog, not the directory: a directory pylint skips on its walk takes along every sibling whose name
# starts with the same text.
_LISTS = (
  ( "mypy", "exclude", "^{1}/", "" ),
  ( "ruff", "exclude", "./{0}", "" ),
  ( "toi", "exclude", "/{0}/", "" ),
  ( "pcf", "exclude", "/{0}/", "" ),
  ( "pch", "exclude", "/{0}/", "" ),
  ( "pylint", "ignore-paths", "^{1}/.+", "ignore" ),
)

# The other spellings an operator may have named the catalog in
_SPELLINGS = (
  "{0}", "{0}/", "/{0}", "/{0}/", "./{0}", "./{0}/", "^{0}/", "^{1}/", "^{1}/.+", "(^|/){0}/", "(^|/){1}/", "**/{0}",
  "{0}/**",
)

# The characters with a meaning in a regular expression, each written as a class of its own: pylint reads a backslash
# in an entry as a path separator, and drops a slash at the end of one
_SPECIAL_RE = re.compile(r"[.+*?()\[\]{}|$]")

# The characters pylint cannot take in an entry even in a class: it splits an entry at a comma, `^` negates a class,
# and a backslash is a path separator
_ANY_CHARACTER = str.maketrans(dict.fromkeys(",^\\", "."))

# The outcome of every list when the setting names no directory of the project
STATE_NO_CATALOG = "no-catalog"

# The path separator of settings, and the segment that climbs to the parent directory
_SEPARATOR = "/"
_PARENT_SEGMENT = ".."

# Name of the verb, shown in its usage text and in front of a failure
_PROG = "lazycortex-python exclude-spec-catalog"

# The exit codes of `--check` with an edit owed and with none, and of a failed run under every flag
_EXIT_OWED = 0
_EXIT_CLEAN = 1
_EXIT_FAILED = 2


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


def _escape_catalog(catalog: str) -> str:
  """
  Write the catalog's path as a regular expression that uses no backslash.

  The expression matches the path as written, except that each comma, `^` or backslash of the path is matched by any
  one character.

  Args:
    catalog: Directory of the catalog, relative to the project root.

  Returns:
    The expression for that path, without anchors.
  """
  # a character that cannot stand in a class of its own, or that pylint would split the entry at, matches any one
  # character
  special = _SPECIAL_RE.sub(r"[\g<0>]", catalog)
  return special.translate(_ANY_CHARACTER)


def make_lists(catalog: str) -> tuple[ExcludeList, ...]:
  """
  Name the entry each checker list must hold for a spec catalog.

  Args:
    catalog: Directory of the catalog, relative to the project root.

  Returns:
    The lists to complete, each with its entry and the other spellings that say the same.
  """
  escaped = _escape_catalog(catalog)
  spellings = tuple(spelling.format(catalog, escaped) for spelling in _SPELLINGS)
  return tuple(ExcludeList(section, key, entry.format(catalog, escaped), spellings = spellings, sibling = sibling)
               for section, key, entry, sibling in _LISTS)


def main(argv: list[str]) -> int:
  """
  Complete the checker exclude lists of the project file with the spec catalog.

  Guarantees:
    - With `--check`, writes nothing, prints nothing, and exits 0 when a run without it would extend a list or
      leave a hand edit to the operator, and 1 when it would do neither, so a migration step that runs `--check`
      still runs while a hand edit is owed.
    - Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer "nothing owed".

  Notes:
    - Without `--check`, prints one JSON object with `lists`, the outcome of each checker list (`extended`,
      `unchanged`, `absent`, `manual-edit`, or `no-catalog` when the settings name no directory of the project),
      and `manual_edits`, the notes on the edits the operator has to make by hand.
    - Without `--check`, writes the project file when a list gained its entry.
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
  # With `--check` the command writes and prints nothing. It exits 0 when a run without it would extend a list
  # or leave a hand edit to the operator (a list that cannot be extended in place), and 1 when it would do
  # neither (every list is unchanged or absent, or the settings name no catalog inside the project). The migration
  # step's `applies_when` predicate builds on this answer: a hand edit still owed keeps the step running, so its
  # receipt names that edit.

  # Contract:
  # Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer "nothing owed".

  # Domain(install.reconciliation):
  # # Spec catalog left out of the Python checks
  # The spec catalog holds documents and their attachments, not the project's code, so every Python check that
  # keeps a list of excluded paths leaves it out. The check that only compiles the Python files keeps no such list
  # and still compiles those the catalog holds. Only the catalog in the project root is left out; a directory of
  # the same name elsewhere stays checked, so each list gets the catalog written in the way its check anchors a
  # path to the root. The catalog is the directory the project's spec settings name, `specs` when they name none.
  # A setting that names the root itself, an absolute path or a path climbing out of the project names no catalog,
  # and nothing is excluded. The operator is told so only by a run that reconciles the lists. A run that only
  # checks whether an edit is owed answers that none is, so a migration, which asks that first, tells nobody.
  # A project installed before the exclusion existed keeps its own lists, so the entry is reconciled into them. It
  # is appended at the end of a list that does not name the catalog yet. An entry the operator already wrote for
  # the catalog, in any of the usual spellings, counts and stays as written, even one that also covers other
  # directories of that name. A checker section or list the project does not have is left alone for install to add
  # whole. A list that cannot be extended in place is left to the operator with a note naming the entry to add by
  # hand.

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
    repo = python_locator.query_repo_root(args.cwd)
    catalog = find_catalog(repo)

    # a setting that names no directory of the project leaves nothing to exclude
    if catalog is None:
      states = { item.name: STATE_NO_CATALOG for item in make_lists(DEFAULT_CATALOG) }
      notes = [ f"`{_SECTION_SPEC}.{_KEY_VAULT_ROOT}` in {repo / _SETTINGS_REL} names no directory inside "
                "the project" ]
    else:
      states, notes = ExcludeListEditor.complete_file(repo / PYPROJECT, lists = make_lists(catalog),
                                                      subject = _SUBJECT, dry_run = args.check)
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
