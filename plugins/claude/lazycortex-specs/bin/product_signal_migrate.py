"""
Logic behind the `lazycortex-specs migrate-product-signals` verb — brings the `spec_signal` key of every product's
level note up to date.

A product's level note carries `spec_signal: waits-operator` while anything in the product waits on the operator. A
note written before the product signal existed keeps its old state until something under it changes; the verb sets
or removes the key on every product note at once. Every byte outside the key stays, and it never commits.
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
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import summary_render  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import SpecKey, SpecValue  # noqa: E402


_MD_SUFFIX = ".md"

# The result's own wire-shape key, read by the migration step and the tests
_CHANGED_KEY = "changed"

# The exit code of a failed run, told apart from both `--check` answers
_EXIT_FAILED = 2


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Bring the `spec_signal` key of every product's level note up to date.

  Guarantees:
    - Only the `spec_signal` key of a product's level note changes; every other note and every other byte keep their
      place.
    - A dry run writes nothing, and a second run over the result changes nothing.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    `{"changed"}` — the product notes rewritten, as paths relative to the settings root, in walk order.

  Raises:
    OSError: When a note cannot be read or written, or no settings file lies at or above `repo`.
    VaultRootError: When `spec.vault_root` names no sub-directory of the settings root, or the settings file exists
      but cannot be read as a JSON object.
  """

  # Contract:
  # Only the `spec_signal` key of a product's level note (`spec_role: product`) changes; every other byte of it and
  # every other note MUST stay as it is. A dry run MUST write no file, and running the verb again over its own
  # output MUST change nothing.

  settings_root = spec_paths.require_settings_root(repo)
  changed: list[str] = []

  # every markdown file under the content root, in a stable order
  for dirpath, dirnames, filenames in os.walk(spec_paths.spec_content_root(settings_root)):
    dirnames.sort()
    for name in sorted(filenames):

      # guard: only markdown files carry frontmatter
      if not name.endswith(_MD_SUFFIX):
        continue

      # the note's text and its role, read once for the check below
      note = Path(dirpath) / name
      text = spec_paths.read_text(note)
      role = spec_frontmatter.parse(text)[0].get(SpecKey.ROLE, "")

      # guard: only a product's level note carries the product signal
      if not isinstance(role, str) or role.strip() != SpecValue.ROLE_PRODUCT:
        continue

      # guard: a note whose key already matches what the product holds is left unwritten
      if (new_text := summary_render.with_product_signal(note, text)) == text:
        continue

      # a changed note is reported, and written unless the run is dry
      changed.append(note.relative_to(settings_root).as_posix())
      if not dry_run:
        spec_paths.write_text_atomic(note, new_text)

  # the rewritten notes in walk order
  return { _CHANGED_KEY: changed }


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when at least one note would change, 1 when none would.
    - Any failure exits 2 under every flag and prints no result, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--check` reports
      without writing and answers through the exit code whether anything is left to migrate, `--cwd` names a
      directory inside the repository (falling back to the `LAZY_REPO_ROOT` environment variable, then the process
      working directory); the run works in the nearest directory at or above it, within its checkout, that holds
      `.claude/lazy.settings.json`, else the checkout's root.

  Returns:
    Exit code: with `--check`, 0 when a note would change and 1 when none would; 0 otherwise; 2 on any failure.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed; also told apart from both `--check` answers.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when at least one note would change, 1 when none would; any
  # failure MUST exit 2, so a migration step's `applies_when` predicate never reads a failure as an answer.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-product-signals")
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
    sys.stderr.write(f"migrate-product-signals: {error!r}\n")
    return _EXIT_FAILED
  # a refused content root is a `BaseException` the broad catch above lets through; it fails the run the same way
  except spec_paths.VaultRootError as error:
    sys.stderr.write(f"migrate-product-signals: {error!r}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result))

  # only a check answers through its exit code
  if args.check:
    return 0 if result[_CHANGED_KEY] else 1
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
