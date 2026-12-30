"""
Migration behind the `lazycortex-review migrate-review-log` verb: in every document under review, the history section
an older version kept its rounds in becomes the review log.
"""
from __future__ import annotations

import argparse
import json
import os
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
import atomic_io as _atomic_io  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import core_settings as _core_settings  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_journal as _journal  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_language as _language  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_locator as _review_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from errors import ParseError, SettingsReadError  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from keys import ReviewKey  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The result's wire-shape keys, read by the migration step and the tests.
_RENAMED_KEY = "renamed"
_SKIPPED_KEY = "skipped"
_PATH_KEY = "path"
_REASON_KEY = "reason"

# The settings section that names the spec catalog.
_SPEC_SECTION_KEY = "spec"

# The frontmatter spelling of a set flag.
_YAML_TRUE = "true"

# The exit codes: a run or a check that found something, a check with nothing to change, and a failed run.
_EXIT_OK = 0
_EXIT_NOTHING = 1
_EXIT_FAILED = 2


def _find_all_documents(repo: Path) -> list[Path]:
  """
  List the tracked markdown files of a repository.

  Args:
    repo: The repository root.

  Returns:
    The tracked files present on disk, symlinks left out, in git's order.

  Raises:
    RuntimeError: When git cannot list the files.
  """
  proc = subprocess.run(
      # waiver: git CLI vocabulary
      [ "git", "ls-files", "-z", "--", "*.md" ], cwd = repo, capture_output = True, check = False,
  )

  # guard: a repository that cannot be listed says nothing about its documents
  if proc.returncode != 0:
    raise RuntimeError(f"git ls-files failed: {os.fsdecode(proc.stderr).strip()}")
  paths = dict.fromkeys(repo / os.fsdecode(name) for name in proc.stdout.split(b"\0") if name)
  return [ path for path in paths if path.is_file() and not path.is_symlink() ]


def migrate(repo: Path, *, dry_run: bool = False, is_catalog_only: bool = False) -> dict:
  """
  Turn the old history section of every document under review into its review log.

  Args:
    repo: The repository root.
    dry_run: Report what would change and write nothing.
    is_catalog_only: Look only at the documents of the spec catalog. A document elsewhere gets its log on the next
      wake of its review.

  Returns:
    A mapping whose `renamed` list names the documents changed, relative to the root, and whose `skipped` list names
    each markdown file that could not be read, with the reason. A dry run names what a real run would.

  Raises:
    RuntimeError: When git cannot list the files, or the language of a document cannot be resolved.
    OSError: When a document cannot be written.
    SettingsReadError: When the place of the spec catalog cannot be read from the settings.
  """
  catalog = None
  if is_catalog_only:
    settings = _core_settings.read_merged_sections(repo, _SPEC_SECTION_KEY)
    catalog = _core_settings.spec_content_root(repo, settings.get(_SPEC_SECTION_KEY))

  # every document is judged on its own
  renamed: list[str] = []
  skipped: list[dict[str, str]] = []
  for path in _find_all_documents(repo):
    # guard: a document outside the territory asked for is left alone
    if catalog is not None and catalog not in path.parents:
      continue
    rel = path.relative_to(repo).as_posix()

    # a file that does not read as a document is named and passed over, so it never stops the others
    try:
      text = _atomic_io.read_text(path)
      is_active = _fm.parse(text)[0].get(ReviewKey.ACTIVE, "").strip().lower() == _YAML_TRUE
    except ( OSError, UnicodeDecodeError, ParseError ) as error:
      skipped.append({ _PATH_KEY: rel, _REASON_KEY: f"{type(error).__name__}: {error}" })
      continue

    # guard: only a review still running keeps a log
    if not is_active or (updated := _journal.rename_old_history(text, _language.resolve_language(path))) is None:
      continue
    renamed.append(rel)
    if not dry_run:
      _atomic_io.write_text_atomic(path, updated)
  return { _RENAMED_KEY: renamed, _SKIPPED_KEY: skipped }


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Args:
    argv: Command-line arguments after the verb: `--dry-run`, `--check`, `--catalog` for the spec catalog alone, and
      `--cwd` naming a directory inside the repository.

  Returns:
    `0` when the run succeeds, or a check finds a document to change; `1` when a check finds none; `2` when git, the
    settings, the language lookup or a write fails.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-review migrate-review-log")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--catalog", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a check runs dry; a failure exits 2, which `--check` never gives as an answer
  try:
    result = migrate(
        _review_locator.query_repo_root(args.cwd), dry_run = args.dry_run or args.check,
        is_catalog_only = args.catalog)
  except ( OSError, RuntimeError, SettingsReadError ) as error:
    sys.stderr.write(f"migrate-review-log: {error}\n")
    return _EXIT_FAILED
  print(json.dumps(result))

  # only a check answers through its exit code
  return _EXIT_NOTHING if args.check and not result[_RENAMED_KEY] else _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
