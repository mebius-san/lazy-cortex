#!/usr/bin/env python3
"""
Add the spec catalog to the exclude list of the markup checker, as the `exclude-spec-catalog` verb of the
lazycortex-html plugin.

`lazycortex-html exclude-spec-catalog [--check] [--cwd <dir>]` appends the catalog's directory, `specs/**` unless
`spec.vault_root` names another, to `exclude` of `[html.hcf]` in the `project.toml` at the root of the checkout, when the
list does not name it yet, and keeps every other byte of the file.
"""

from __future__ import annotations

import argparse
import json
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
import html_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_files import PROJECT_FILE  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_project_file import STATE_EXTENDED, ProjectFileError, ProjectTable  # noqa: E402


# Where the project's settings live, the key in them that names the spec catalog, and the catalog of a project that
# names none.
_SETTINGS_REL = ".claude/lazy.settings.json"
_SECTION_SPEC = "spec"
_KEY_VAULT_ROOT = "vault_root"
DEFAULT_CATALOG = "specs"

# The entry the verb adds, and the other spellings an operator may have named the catalog in.
_ENTRY = "{0}/**"
_SPELLINGS = ( "{0}", "{0}/", "/{0}/", "./{0}", "{0}/*", "**/{0}/**" )

# The list the entry goes to, and the outcomes besides those of the project file writer: a list it cannot extend in
# place, and a setting that names no directory of the project.
_KEY_EXCLUDE = "exclude"
STATE_MANUAL_EDIT = "manual-edit"
STATE_NO_CATALOG = "no-catalog"

# The path separator of settings, and the segment that climbs to the parent directory.
_SEPARATOR = "/"
_PARENT_SEGMENT = ".."

# Name of the verb, shown in its usage text and in front of a failure.
_PROG = "lazycortex-html exclude-spec-catalog"

# Key of the receipt that lists the edits left to the operator.
_KEY_MANUAL = "manual_edits"

# The exit codes of `--check` with an edit owed and with none, and of a failed run under every flag.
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


def main(argv: list[str]) -> int:
  """
  Add the spec catalog to the exclude list of the project settings file.

  Guarantees:
    - With `--check`, writes nothing, prints nothing, and exits 0 when a run without it would extend the list or
      leave a hand edit to the operator, and 1 when it would do neither, so a migration step that runs `--check`
      still runs while a hand edit is owed.
    - Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer "nothing owed".

  Notes:
    - Without `--check`, prints one JSON object with `exclude`, the outcome of the list (`extended`, `unchanged`,
      `absent`, `manual-edit`, or `no-catalog` when the settings name no directory of the project), and
      `manual_edits`, one note per edit the operator has to make by hand.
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
  # neither (the list is unchanged or absent, or the settings name no catalog inside the project). The migration
  # step's `applies_when` predicate builds on this answer: a hand edit still owed keeps the step running, so its
  # receipt names that edit.

  # Contract:
  # Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer "nothing owed".

  # Domain(htmltool.scan-scope):
  # # Spec catalog left out of the markup checks
  # The spec catalog holds documents and their attachments, such as interface mockups and design data, not the
  # project's code, and the markup check of a whole project leaves out everything under it. The exclusion is a
  # path pattern counted from the repository root, so only the catalog in the root is covered and a directory of
  # the same name elsewhere stays checked.

  # the flags the migration step and an operator pass
  parser = argparse.ArgumentParser(prog = _PROG)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # the settings and the project file at the checkout toplevel of the directory
  notes: list[str] = []
  try:
    # guard: a directory that does not exist has no project to migrate
    if args.cwd is not None and not Path(args.cwd).is_dir():
      raise NotADirectoryError(args.cwd)
    repo = html_locator.query_repo_root(args.cwd)
    catalog = find_catalog(repo)

    # a setting that names no directory of the project leaves nothing to exclude; a list the writer cannot extend in
    # place is left to the operator, and any other failure exits 2
    if catalog is None:
      state = STATE_NO_CATALOG
      notes.append(f"`{_SECTION_SPEC}.{_KEY_VAULT_ROOT}` in {repo / _SETTINGS_REL} names no directory inside "
                   "the project")
    else:
      entry = _ENTRY.format(catalog)
      spellings = tuple(spelling.format(catalog) for spelling in _SPELLINGS)
      try:
        state = ProjectTable(repo / PROJECT_FILE).extend_list(_KEY_EXCLUDE, entry, spellings = spellings,
                                                              dry_run = args.check)
      except ProjectFileError as error:
        state = STATE_MANUAL_EDIT
        notes.append(f"{error}; add {json.dumps(entry)} to `{_KEY_EXCLUDE}` of `[html.hcf]` by hand")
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
