"""
Logic behind the `lazycortex-specs migrate-architecture-height` verb — makes a consumer's architecture review class
hold the height of its document.

An earlier release left the `system-architecture` class without the document-height protocol. This verb appends the
protocol to that class and to its product variants, leaving every other class as it was. Settings are read and
written only through the core CLI. It never commits.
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
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from asset_coordinator_migrate import call_core  # noqa: E402


# The review class of a product's architecture; a product variant carries the product's key after the separator.
_CLASS = "system-architecture"
_PRODUCT_SEP = "@"

# The protocol the class gains.
_PROTOCOL = "lazycortex-specs:lazy-spec.doc-height-protocol"

# The keys of a review class entry the verb reads.
_CLASS_KEY = "class"
_PROTOCOLS_KEY = "protocols"

# The settings section and the key inside it, and the core verbs that own them; both act on the tracked settings.
_SECTION = "review"
_CLASSES_KEY = "classes"
_CORE_GET = "settings-get"
_CORE_SET = "settings-set"
_KEY_FLAG = "--key"
_VALUE_FLAG = "--value"

# The exit code of a failed run, told apart from both `--check` answers.
_EXIT_FAILED = 2


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Attach the document-height protocol to the architecture review classes of a repository's settings.

  Guarantees:
    - Only the `protocols` list of `system-architecture` and of its product variants changes; every other key and
      class keeps its value, and the classes keep their order.
    - A dry run and a run with nothing to change call no `settings-set`.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    `{"classes": [...]}` — the names of the classes that gained the protocol, in the order of the settings.

  Raises:
    RuntimeError: When a core call fails or prints anything but JSON.
  """

  # Contract:
  # Only the `protocols` list of `system-architecture` and of its product variants changes; every other key
  # and class keeps its value, and the classes keep their order.

  # Contract:
  # A dry run and a run with nothing to change MUST call no `settings-set`.

  root = spec_paths.find_settings_root(repo)
  try:
    classes = json.loads(call_core(root, _CORE_GET, _SECTION, _KEY_FLAG, _CLASSES_KEY) or "null")
  except json.JSONDecodeError as error:
    raise RuntimeError(f"{_CORE_GET} {_SECTION} returned malformed JSON: {error}") from error

  # guard: settings without a classes list have no class to change
  if not isinstance(classes, list):
    return { _CLASSES_KEY: [] }

  # the protocol goes last in the list of each class that lacks it
  changed: list[str] = []
  for entry in classes:
    if _lacks_protocol(entry):
      entry[_PROTOCOLS_KEY] = [ *entry.get(_PROTOCOLS_KEY, []), _PROTOCOL ]
      changed.append(entry[_CLASS_KEY])

  # the whole list goes back only when a class changed
  if changed and not dry_run:
    call_core(root, _CORE_SET, _SECTION, _KEY_FLAG, _CLASSES_KEY, _VALUE_FLAG, json.dumps(classes))
  return { _CLASSES_KEY: changed }


def _lacks_protocol(entry: object) -> bool:
  """
  Tell whether a review class entry is an architecture class without the protocol.

  Args:
    entry: One item of the classes list.

  Returns:
    True for such an entry; False for any other class and for one whose `protocols` value is no list.
  """
  # guard: only an object names a class
  if not isinstance(entry, dict) or not isinstance(entry.get(_CLASS_KEY), str):
    return False
  protocols = entry.get(_PROTOCOLS_KEY, [])
  return ( entry[_CLASS_KEY].partition(_PRODUCT_SEP)[0] == _CLASS
           and isinstance(protocols, list) and _PROTOCOL not in protocols )


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when a class would change, 1 when none would.
    - A failure of the migration exits 2, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--check` reports
      without writing and answers through the exit code whether anything is left to migrate, `--cwd` names a
      directory inside the repository.

  Returns:
    Exit code: with `--check`, 0 when a class would change and 1 when none would; 0 otherwise; 2 when the migration
    failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when a class would change, 1 when none would; a
  # failure of the migration MUST exit 2, so a migration step's `applies_when` predicate never reads a
  # failure as an answer.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-architecture-height")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a check runs dry, and a failure is never an answer
  try:
    result = migrate(spec_locator.query_settings_root(args.cwd), dry_run = args.dry_run or args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"migrate-architecture-height: {error}\n")
    return _EXIT_FAILED
  print(json.dumps(result))

  # only a check answers through its exit code
  return 1 if args.check and not result[_CLASSES_KEY] else 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
