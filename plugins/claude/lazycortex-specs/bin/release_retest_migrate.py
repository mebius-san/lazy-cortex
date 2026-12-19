"""
Logic behind the `lazycortex-specs migrate-release-retest` verb — moves release notes off the `Rebuild` row an earlier
version hung for a reason that only called for another test run.

An earlier version hung `Rebuild` for every reason, test reasons included, and its tick started a build that rebuilt
nothing and only raised the build number. A test reason now hangs `Test` for the same build, and `Rebuild` hangs only
for a reason that needs a build of the code. The verb drops every unticked `Rebuild` row from the `# Gates` of release
status notes; the commit that lands the change wakes each note's coordinator, which hangs `Rebuild` again for a build
reason and `Test` for a test reason. A ticked row stays: the coordinator enacts it on its next wake. It never commits.
"""
from __future__ import annotations

import argparse
import json
import os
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
import legacy_gates_migrate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import AssetTypeKey, GateCheckbox, ReleaseKey, SpecKey, SpecValue  # noqa: E402


_MD_SUFFIX = ".md"

# The result's wire-shape key, read by the migration step and the tests.
_ROWS_DROPPED_KEY = "rows_dropped"

# The exit code of a failed run, told apart from both `--check` answers.
_EXIT_FAILED = 2


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Drop the unticked `Rebuild` rows from the gates of every release status note.

  Guarantees:
    - On disk only release status notes change: their unticked `Rebuild` rows of `# Gates` leave with the gate
      callouts and group sub-headings they empty, and every other byte stays; a ticked row, a row in a code fence or
      in another section, and every note of another kind, are never touched.
    - A dry run writes nothing.
    - A second run over the output of a first run changes nothing.
    - Nothing is committed.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    The report of what changed, or would change in a dry run: `rows_dropped`, the settings-root-relative paths of the
    release notes that lose a row, in walk order (sorted directories and files).

  Raises:
    FileNotFoundError: If no settings file exists at or above `repo`.
    ValueError: If a note under the content root is not UTF-8 text.
    OSError: If a note cannot be read or written.
    spec_paths.VaultRootError: If `spec.vault_root` is invalid when the content root is resolved.
  """

  # Contract:
  # On disk only release status notes change: their unticked `Rebuild` rows of `# Gates` outside a code fence leave
  # together with the gate callouts and group sub-headings they empty; a ticked row stays, and every other byte of
  # every file MUST stay.

  # Contract:
  # A dry run MUST write nothing, a second run over the output of a first run MUST change nothing, and nothing is
  # ever committed.

  settings_root = spec_paths.require_settings_root(repo)
  rewrites = _migrate_notes(settings_root)

  # the report names every note that loses a row; a dry run stops there
  result = { _ROWS_DROPPED_KEY: [ note.relative_to(settings_root).as_posix() for note, _text in rewrites ] }
  if dry_run:
    return result

  # every changed note is written in place
  for note, text in rewrites:
    spec_paths.write_text_atomic(note, text)
  return result


def _migrate_notes(settings_root: Path) -> list[tuple[Path, str]]:
  """
  Compute the text of every release status note under the spec content root without its unticked `Rebuild` rows.

  Args:
    settings_root: The settings root.

  Returns:
    The release notes whose text changes, each paired with its new text, in walk order (sorted directories and
    files).

  Raises:
    OSError: If a note cannot be read.
    ValueError: If a note is not UTF-8 text.
    spec_paths.VaultRootError: If the spec content root cannot be resolved.
  """
  rewrites: list[tuple[Path, str]] = []

  # every markdown file under the content root, in a stable order
  for dirpath, dirnames, filenames in os.walk(spec_paths.spec_content_root(settings_root)):
    dirnames.sort()
    for name in sorted(filenames):

      # guard: only markdown files carry frontmatter
      if not name.endswith(_MD_SUFFIX):
        continue

      # the note's text, read once for the frontmatter check and the rewrite below
      note = Path(dirpath) / name
      text = spec_paths.read_text(note)

      # guard: only a release's status note hangs the row
      if not _is_release_note(spec_frontmatter.parse(text)[0]):
        continue

      # a note that loses a row is queued for writing; a ticked row waits for the coordinator
      new_text = legacy_gates_migrate.drop_gate_rows(text, GateCheckbox.REBUILD.__eq__, unticked_only = True)
      if new_text != text:
        rewrites.append(( note, new_text ))
  return rewrites


def _is_release_note(fm_values: dict) -> bool:
  """
  Tell whether a note's frontmatter makes it a release's status note.

  Args:
    fm_values: The note's parsed frontmatter.

  Returns:
    True when the note is a status note whose asset type is a release.
  """
  role = fm_values.get(SpecKey.ROLE, "")
  kind = fm_values.get(AssetTypeKey.TYPE, "")
  return isinstance(role, str) and role.strip() == SpecValue.ROLE_STATUS \
      and isinstance(kind, str) and kind.strip() == ReleaseKey.ASSET_TYPE


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when `rows_dropped` is non-empty, 1 when it is empty.
    - Any failure of the migration exits 2 under every flag and prints no result, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--check` reports
      without writing and answers through the exit code whether anything is left to migrate, `--cwd` names a
      directory inside the repository (falling back to the `LAZY_REPO_ROOT` environment variable, then the process
      working directory); the run works in the nearest directory at or above it, within its checkout, that holds
      `.claude/lazy.settings.json`, else the checkout's root.

  Returns:
    Exit code: with `--check`, 0 when pending work remains and 1 when none does; 0 otherwise; 2 when the migration
    failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when `rows_dropped` is non-empty, 1 when it is empty. Any
  # failure of the migration MUST exit 2 under every flag and print no result, so a migration step's `applies_when`
  # predicate never reads a failure as an answer.

  # the verb's flags: two ways to run without writing, and the repository root
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-release-retest")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a check runs dry; any failure exits 2, so no flag ever reads a failure as an answer
  try:
    result = migrate(spec_locator.query_settings_root(args.cwd), dry_run = args.dry_run or args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"migrate-release-retest: {error!r}\n")
    return _EXIT_FAILED
  # a refused content root is a `BaseException` the broad catch above lets through; it fails the run the same way
  except spec_paths.VaultRootError as error:
    sys.stderr.write(f"migrate-release-retest: {error!r}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result, ensure_ascii = False))

  # only a check answers through its exit code
  if args.check:
    return 0 if result[_ROWS_DROPPED_KEY] else 1
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
