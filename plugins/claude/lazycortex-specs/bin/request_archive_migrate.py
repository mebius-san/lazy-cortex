"""
Migration behind the `lazycortex-specs migrate-request-archive` verb, which moves the requests an earlier version
applied into the archive of the requests folder.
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
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import request_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
from request_archive import RequestArchive  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The frontmatter keys read off a request, and the statuses of an applied one.
_STATUS_KEY = "request_status"
_REVIEW_KEY = "review_active"
_APPLIED_STATUSES = frozenset({ "accepted", "rejected" })

# The result's wire-shape keys, read by the migration step and the tests.
_MOVED_KEY = "moved"
_FROM_KEY = "from"
_TO_KEY = "to"
_RELINKED_KEY = "relinked"

# The exit codes: `--check` with something to move, `--check` with nothing to move, and a failed run.
_EXIT_OK = 0
_EXIT_NOTHING = 1
_EXIT_FAILED = 2


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Move every applied request of the catalog into the archive.

  Guarantees:
    - Only an accepted or rejected request that is not under review moves.
    - A moved request keeps its name unless that name is not free in the archive.
    - The migration never commits.
    - A dry run writes nothing.
    - A second run over the result changes nothing.

  Args:
    repo: A directory inside the repository whose catalog is migrated.
    dry_run: Report what would move and write nothing.

  Returns:
    A mapping whose `moved` list gives the `from` and `to` paths of each request, and whose `relinked` list names the
    other documents whose links follow. Every path is relative to the settings root. A dry run names what a real run
    would.

  Raises:
    spec_paths.SettingsError: When the settings file exists but cannot be read as a JSON object.
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
    OSError: When a document cannot be read or written, or a request cannot be moved.
    UnicodeDecodeError: When a request is not UTF-8 text.
  """

  # Contract:
  # Only a request whose status is accepted or rejected and that is not under review MUST move; every other request
  # stays where it is.

  # Contract:
  # A moved request keeps its name unless that name is not free in the archive.

  # Contract:
  # The migration MUST never commit: its caller owns the commit.

  # Contract:
  # A dry run MUST write and move nothing.

  # Contract:
  # Running the migration again over its own result MUST change nothing.

  # Domain(spec.requests):
  # # Which requests an upgrade moves into the archive
  # A catalog written before the archive existed still holds its applied requests in the inbox, and the upgrade
  # moves them into the archive. A request moves when it has been applied, that is accepted or rejected, and is not
  # back under review. A draft still waits for work and stays, and so does an applied request the operator has
  # reopened for review. The upgrade renames no request, because a new name is chosen only when routing reads the
  # content; only a name already taken in the archive gets a number. Links to the moved requests follow them, and
  # running the upgrade again changes nothing.

  settings_root = spec_paths.find_settings_root(repo).resolve()
  spec_paths.require_valid_settings(settings_root)

  # every applied request is queued before the first moves, so all their links are rewritten in one pass
  archive = RequestArchive(settings_root)
  plans = [
      archive.plan(request) for request in request_paths.list_requests(request_paths.requests_dir(settings_root))
      if _is_applied(request)
  ]
  relinked = [ archive.map_path(doc) for doc in archive.relinked() ] if dry_run else archive.run()

  # a moved note is named by its move alone
  notes = { plan.note for plan in plans }
  return {
      _MOVED_KEY: [
          { _FROM_KEY: plan.request.relative_to(settings_root).as_posix(),
            _TO_KEY: plan.note.relative_to(settings_root).as_posix() }
          for plan in plans
      ],
      _RELINKED_KEY: [ doc.relative_to(settings_root).as_posix() for doc in relinked if doc not in notes ],
  }


def _is_applied(request: Path) -> bool:
  """
  Tell whether a request has been applied and is not back under review.

  Args:
    request: The request's note.

  Returns:
    True for an accepted or rejected request that is not under review.

  Raises:
    OSError: When the request cannot be read.
    UnicodeDecodeError: When the request is not UTF-8 text.
  """
  values = spec_frontmatter.parse(spec_paths.read_text(request))[0]
  return values.get(_STATUS_KEY) in _APPLIED_STATUSES and not flip_gate.is_true(values, _REVIEW_KEY)


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when at least one request would move, 1 when none would.
    - Any failure of the migration exits 2 under every flag, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program and verb names; `--dry-run`, `--check`, and `--cwd` naming a
      directory inside the repository.

  Returns:
    Exit code: `0` when the run succeeds, or a check finds a request to move; `1` when a check finds none; `2` when
    the migration fails.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when at least one request would move, 1 when none would;
  # any failure of the migration MUST exit 2, so a migration step's `applies_when` predicate never reads a failure as
  # an answer.

  # the command line is read before anything is touched
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-request-archive")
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
    sys.stderr.write(f"migrate-request-archive: {error!r}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read, escaped so that no stdout encoding can refuse a name
  print(json.dumps(result))

  # only a check answers through its exit code
  return _EXIT_NOTHING if args.check and not result[_MOVED_KEY] else _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
