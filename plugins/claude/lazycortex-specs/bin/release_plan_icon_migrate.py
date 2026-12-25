"""
Migration behind the `lazycortex-specs migrate-release-plan-icon` verb, which gives the release plans written before
plans had an icon the one every plan now carries.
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
import release_plan  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import scaffold_asset  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
from spec_keys import ReleasePlanKey  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The frontmatter fence a plan without any block gets.
_EMPTY_BLOCK = "---\n---\n"

# The result's wire-shape key, read by the migration step and the tests.
_PAINTED_KEY = "painted"

# The exit codes: a run or a check that found something, a check with nothing to change, and a failed run.
_EXIT_OK = 0
_EXIT_NOTHING = 1
_EXIT_FAILED = 2


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Give every release plan that names no icon the one plans carry.

  Guarantees:
    - The text of a plan after its frontmatter stays as it was.
    - A plan that already names an icon is left untouched.
    - The migration never commits.
    - A dry run writes nothing.

  Args:
    repo: A directory inside the repository whose catalog is migrated.
    dry_run: Report what would change and write nothing.

  Returns:
    A mapping whose `painted` list names the plans given the icon, relative to the settings root. A dry run names
    what a real run would.

  Raises:
    spec_paths.SettingsError: When the settings file exists but cannot be read as a JSON object.
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
    OSError: When a plan cannot be read or written.
    UnicodeDecodeError: When a plan is not UTF-8 text.
  """

  # Contract:
  # The text of a plan after its frontmatter MUST stay as it was, so the conditions translated from it stay valid.

  # Contract:
  # A plan that already names an icon MUST be left untouched.

  # Contract:
  # The migration MUST NEVER commit: its caller owns the commit.

  # the catalog is located, and settings that cannot be read stop the run
  settings_root = spec_paths.find_settings_root(repo).resolve()
  spec_paths.require_valid_settings(settings_root)
  products = resolve_product.read_runtime_products(settings_root)

  # every plan is read before the first is written, so an unreadable one leaves them all as they were
  painted = {
      path: _add_icon(text) for path in release_plan.find_all_plan_files(settings_root, products).values()
      if scaffold_asset.Keys.ICONIZE_ICON not in spec_frontmatter.parse(text := spec_paths.read_text(path))[0]
  }
  if not dry_run:
    for path, text in painted.items():
      spec_paths.write_text_atomic(path, text)
  return { _PAINTED_KEY: [ path.relative_to(settings_root).as_posix() for path in painted ] }


def _add_icon(text: str) -> str:
  """
  Add the release plan icon and its colour to the frontmatter of a plan, creating the block when there is none.

  Notes:
    - The plan must not name an icon yet.

  Args:
    text: The plan's full text.

  Returns:
    The full text with the icon in its frontmatter.
  """
  # a plan written as plain text has no block to put the keys into, so it gets one
  end = spec_frontmatter.block(text)[1]
  head = text[:end] or _EMPTY_BLOCK

  # only the block is edited, so a line of the plan that looks like a key is never taken for one; a colour left
  # there without an icon is replaced, not doubled
  head = spec_frontmatter.set_scalar(head, scaffold_asset.Keys.ICONIZE_ICON, ReleasePlanKey.ICON)
  return spec_frontmatter.set_scalar(head, scaffold_asset.Keys.ICONIZE_COLOR, ReleasePlanKey.COLOR) + text[end:]


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and the command exits 0 when at least one plan would change, 1 when none would.
    - A refused input, unreadable settings, or a plan that cannot be read, written or decoded as UTF-8 exits 2
      under every flag, never an answer `--check` gives.

  Notes:
    - An unforeseen error ends in a traceback with exit 1, which a `--check` caller reads as nothing to change.

  Args:
    argv: Command-line arguments, excluding the program and verb names; `--dry-run`, `--check`, and `--cwd` naming a
      directory inside the repository.

  Returns:
    Exit code: `0` when the run succeeds, or a check finds a plan to change; `1` when a check finds none; `2` when
    the settings cannot be read, or a plan cannot be read, written or decoded as UTF-8.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed; with code 0, on `--help`.
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings; the
      command-line entry exits 2 on it.
  """

  # Contract:
  # With `--check` the verb MUST write nothing.

  # Contract:
  # With `--check` the verb MUST exit 0 when at least one plan would change and 1 when none would: a migration
  # step's `applies_when` predicate reads this answer.

  # Contract:
  # A refused input, unreadable settings, or a plan that cannot be read, written or decoded as UTF-8 MUST exit 2
  # under every flag, NEVER with an answer `--check` gives.

  # the command line is read before anything is touched
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-release-plan-icon")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a check runs dry; unreadable settings or an unreadable plan exit 2, which `--check` never gives as an answer
  try:
    result = migrate(spec_locator.query_settings_root(args.cwd), dry_run = args.dry_run or args.check)
  except ( OSError, ValueError ) as error:
    sys.stderr.write(f"migrate-release-plan-icon: {error!r}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read, escaped so that no stdout encoding can refuse a name
  print(json.dumps(result))

  # only a check answers through its exit code
  return _EXIT_NOTHING if args.check and not result[_PAINTED_KEY] else _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
