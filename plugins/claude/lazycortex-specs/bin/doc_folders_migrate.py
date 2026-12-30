"""
Logic behind the `lazycortex-specs migrate-document-folders` verb: every lone document with further files becomes a
folder with its note, and every link to it follows.

A document whose review is open, or that an unfinished job names, stays where it is and is named in the result; a
later run moves it. The verb never commits.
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
import doc_folders  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_EXIT_OK = 0
_EXIT_NOTHING = 1
_EXIT_FAILED = 2

# Result keys
MOVED_KEY = "moved"
RELINKED_KEY = "relinked"
SKIPPED_KEY = "skipped"
FROM_KEY = "from"
TO_KEY = "to"
PATH_KEY = "path"
REASON_KEY = "reason"


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Turn every lone document of the catalog that has further files into a folder with its note.

  Guarantees:
    - A document whose review is open, that an unfinished job names, or whose place is taken stays as it is and is
      reported with the reason.
    - A dry run writes nothing and names the moves a real run would make.
    - A second run changes nothing.
    - Commits nothing.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    `{"moved", "relinked", "skipped"}`: each moved file as a `{"from", "to"}` record, the further documents whose
    links were rewritten, and the documents left as they are, each a `{"path", "reason"}` record; every path relative
    to the settings root.

  Raises:
    FileNotFoundError: When no settings file lies at or above `repo`.
    OSError: When a file cannot be read, moved or written; everything already done is taken back first.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """

  # Contract:
  # A document whose review is open, that an unfinished job names, or whose place is taken MUST stay as it is and be
  # reported with the reason. A dry run MUST write nothing. A second run MUST change nothing.

  # Contract:
  # The call NEVER commits.

  # every document that belongs in a folder, queued unless something holds it where it is
  settings_root = spec_paths.require_settings_root(repo).resolve()
  mover = doc_folders.DocumentFolders(settings_root)
  skipped: list[dict[str, str]] = []
  for doc in doc_folders.find_all_lone_documents(spec_paths.spec_content_root(settings_root)):
    reason = doc_folders.find_hold(settings_root, doc)
    if reason is None:
      try:
        mover.plan(doc)
        continue
      except doc_folders.DocumentFolderError as error:
        reason = str(error)
    skipped.append({ PATH_KEY: doc.relative_to(settings_root).as_posix(), REASON_KEY: reason })

  # the moves are named before they are made; a moved file is named by its move alone
  moves = mover.moves()
  relinked = [ mover.map_path(doc) for doc in mover.relinked() ] if dry_run else mover.run()
  targets = { target for _source, target in moves }
  return {
      MOVED_KEY: [ { FROM_KEY: source.relative_to(settings_root).as_posix(),
                     TO_KEY: target.relative_to(settings_root).as_posix() } for source, target in moves ],
      RELINKED_KEY: [ doc.relative_to(settings_root).as_posix() for doc in relinked if doc not in targets ],
      SKIPPED_KEY: skipped,
  }


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when at least one document would move, 1 when none would.
    - Any failure exits 2, so a migration step's `applies_when` predicate never reads a failure as an answer.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run`, `--check`, and `--cwd` naming a directory
      inside the repository.

  Returns:
    Exit code: with `--check`, 0 when a document would move and 1 when none would; 0 otherwise; 2 on any failure.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when at least one document would move, 1 when none would;
  # any failure MUST exit 2, so a migration step's `applies_when` predicate never reads a failure as an answer.

  # the verb's three flags
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-document-folders")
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
    sys.stderr.write(f"migrate-document-folders: {error!r}\n")
    return _EXIT_FAILED
  # a refused content root is a `BaseException` the broad catch above lets through
  except spec_paths.VaultRootError as error:
    sys.stderr.write(f"migrate-document-folders: {error}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read; only a check answers through its exit code
  print(json.dumps(result, ensure_ascii = False))
  return _EXIT_NOTHING if args.check and not result[MOVED_KEY] else _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
