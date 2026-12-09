"""
Migration behind the `lazycortex-specs migrate-writer-context` verb, which gives the review classes of the spec
document kinds the install seeds the context files they lack.

Every review class of a kind the install seeds for spec documents, shared or product-scoped as `<kind>@<key>`,
gains the `product-chain.json` context entry, and the `code-plan` classes also gain the `runners.json` one. The
context reaches every expert slot of the class, writers and validators alike. A class of the consumer's own kind,
every other key and the key order stay as read. Both settings layers are migrated, the tracked settings and the
gitignored local overlay beside them, and the migration never commits.
"""
from __future__ import annotations

import argparse
import copy
import json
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
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# How a subprocess's output is decoded, and how its undecodable bytes are read: replaced, so odd output never raises.
_ENCODING = "utf-8"
_DECODE_ERRORS = "replace"

# The separator of a product-scoped `<kind>@<key>` class token.
_SCOPE_SEP = "@"

# The identity key of a review class entry, the list key this verb extends, and the key naming a context entry.
_CLASS_KEY = "class"
_CONTEXT_FIELD = "context_from_verbs"
_CONTEXT_NAME = "name"

# Decision: the entries are written as the install seed writes them, not computed per product — the verb each entry
# names answers per document, so one entry serves every product.

# The class kinds the install seeds, in seed order; a class of any other kind is the consumer's own. The seed test
# module holds this list equal to the classes of the install seed.
SEEDED_CLASSES = (
    "vision",
    "use-cases",
    "system-use-cases",
    "design",
    "system-vision",
    "system-design",
    "system-tech",
    "system-architecture",
    "system-test-plan",
    "ui-design",
    "system-ui-design",
    "code-plan",
    "test-plan",
    "code-report",
    "test-report",
    "content-design",
    "research-design",
    "research-report",
    "bug",
)

# The one kind that gains the runners entry beside the chain entry.
_PLAN_KIND = "code-plan"

# The two context entries, as the install seeds them.
_RUNNERS_CONTEXT = {
    "name": "runners.json",
    "command": [ "lazycortex-specs", "resolve-product", "runners-by-path", "{doc}" ],
}
_CHAIN_CONTEXT = {
    "name": "product-chain.json",
    "command": [ "lazycortex-specs", "resolve-product", "chain-by-path", "{doc}" ],
}

# The context entries each seeded kind gains, in the order the install seeds them on a new class of that kind.
_SEEDED_CONTEXT = {
    kind: ( _RUNNERS_CONTEXT, _CHAIN_CONTEXT ) if kind == _PLAN_KIND else ( _CHAIN_CONTEXT, )
    for kind in SEEDED_CLASSES
}

# The settings section and the key inside it the verb reads and writes, through the core verbs that own them.
_SECTION = "review"
_CLASSES_KEY = "classes"
_CORE_GET = "settings-get"
_CORE_SET = "settings-set"
_KEY_FLAG = "--key"
_VALUE_FLAG = "--value"
_CWD_FLAG = "--cwd"
_SCOPE_FLAG = "--scope"

# The settings layers, each read and written alone through its scope.
_TRACKED_SCOPE = "tracked"
_LOCAL_SCOPE = "local"

# The result's wire-shape key, read by the migration step and the tests.
_CLASSES_UPDATED = "classes_updated"

# The exit codes of `--check`, and of a run that failed, told apart from both `--check` answers.
_EXIT_OK = 0
_EXIT_PENDING = 0
_EXIT_NOTHING = 1
_EXIT_FAILED = 2

# The seconds a core call may run before it counts as failed.
_CALL_TIMEOUT_S = 120


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Give the review classes of every kind the install seeds the context entries they lack.

  Guarantees:
    - In each settings layer, the tracked file and the local overlay, every review class of a kind the install
      seeds, named by its token or by the part before `@` of a product-scoped `<kind>@<key>` token, gains the
      `product-chain.json` context entry when it holds no entry of that name; a `code-plan` or `code-plan@<key>`
      class additionally gains the `runners.json` entry when it holds none of that name, and no other class gains
      `runners.json`.
    - Missing entries are appended last in `context_from_verbs`, `runners.json` before `product-chain.json` when both
      are missing, the key being added as a list when absent.
    - An entry of that name already present, whatever its command, a `context_from_verbs` value that is not a list,
      every other entry, every other key, the key order and a class of a kind the install does not seed, the
      consumer's own class and a renamed one included, stay as read.
    - The two settings layers are each read and written alone, and an absent local overlay is never created.
    - A dry run and a run with nothing to add write nothing.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    A mapping with `classes_updated`, the tokens of the classes that gained an entry, the tracked layer first and the
    local overlay after it.

  Raises:
    RuntimeError: When a core call cannot run, runs past its time limit or exits non-zero, or `settings-get` prints
      anything but JSON.
  """

  # Contract:
  # In each settings layer, the tracked file and the local overlay, every review class of a kind the install seeds,
  # named by its token or by the part before `@` of a product-scoped `<kind>@<key>` token, gains the
  # `product-chain.json` context entry when it holds no entry of that name. A `code-plan` or `code-plan@<key>` class
  # additionally gains the `runners.json` entry when it holds none of that name, and no other class gains
  # `runners.json`.

  # Contract:
  # Missing entries are appended last in `context_from_verbs`, `runners.json` before `product-chain.json` when both
  # are missing, the key being added as a list when absent.

  # Contract:
  # An entry of that name already present, whatever its command, a `context_from_verbs` value that is not a list,
  # every other entry, every other key, the key order and a class of a kind the install does not seed, the consumer's
  # own class and a renamed one included, stay as read.

  # Contract:
  # The tracked settings file and the local overlay are each read and written alone, and an absent local overlay
  # MUST never be created.

  # Contract:
  # A dry run and a run with nothing to add MUST write nothing; a migration step's `applies_when` predicate and its
  # rerun rely on that.

  settings_root = spec_paths.find_settings_root(repo)

  # both layers are read and migrated before anything is written, so a layer that fails to read leaves every file
  # unwritten
  tracked_classes, tracked_updated = _migrate_layer(settings_root, _TRACKED_SCOPE)
  local_classes, local_updated = _migrate_layer(settings_root, _LOCAL_SCOPE)

  # unless the run is dry, each layer that changed goes back whole to itself; an overlay without a change is never
  # written, so an absent one is never created
  if not dry_run:
    for scope, classes, updated in ( ( _TRACKED_SCOPE, tracked_classes, tracked_updated ),
                                     ( _LOCAL_SCOPE, local_classes, local_updated ) ):
      if updated:
        _call_core(settings_root, _CORE_SET, _SECTION, _SCOPE_FLAG, scope, _KEY_FLAG, _CLASSES_KEY, _VALUE_FLAG,
                   json.dumps(classes))

  # the result lists what changed, or in a dry run would change
  return { _CLASSES_UPDATED: [ *tracked_updated, *local_updated ] }


def _migrate_layer(settings_root: Path, scope: str) -> tuple[list, list[str]]:
  """
  Read one settings layer's review classes and return them with the seeded context entries added.

  Args:
    settings_root: The settings root.
    scope: The settings layer read, `tracked` or `local`.

  Returns:
    A pair: the layer's classes in list order with each class that lacked a seeded entry extended, and the tokens of
    the classes that changed, in list order. Both are empty when the layer carries no classes list.

  Raises:
    RuntimeError: When a core call fails or prints anything but JSON.
  """
  # guard: a layer without a classes list carries no class to extend
  if not isinstance(classes := _read_classes(settings_root, scope), list):
    return [], []

  # one pass in list order, so every entry stays where it was
  migrated: list = []
  updated: list[str] = []
  for entry in classes:
    # a migrated entry is a new object; one left as read is the same object, so identity tells the change
    new_entry = _migrate_entry(entry)
    migrated.append(new_entry)
    if new_entry is not entry:
      updated.append(entry[_CLASS_KEY])
  return migrated, updated


# waiver: `entry` is one item of operator-edited JSON and may be any JSON value; the body narrows it
def _migrate_entry(entry: object) -> object:
  """
  Give one review class entry the seeded context entries of its kind that it lacks.

  Args:
    entry: One item of the classes list.

  Returns:
    The entry itself when it names no class of a seeded kind, scoped or not, its context value is not a list, or the
    list already holds an entry of every seeded name for that kind; otherwise a new entry with the missing seeded
    context entries appended in seed order and the rest as read.
  """

  # Domain(spec.lifecycle):
  # # A spec document review class gains only the context files it lacks
  # Every review class of a kind the install provides for spec documents, the shared class or one scoped to a
  # product, gains the context file with the chain of products that own the document, because every expert that
  # writes or validates a spec document starts from the system documents of that whole chain. Only the review class
  # for a release's code plan, shared or scoped to a product, additionally gains the context file with the
  # project's check and test commands. A class gains only what it lacks: a context file of that name the operator
  # already declared stays theirs, whatever produces it, and so does a context declaration the operator replaced
  # with something that is not a list. A class the consumer created under a name of their own, an installed class
  # the operator renamed included, is not one of the provided kinds and is left alone.

  # guard: only an object naming a class of a seeded kind, scoped or not, gains an entry; a class of any other
  # kind is the consumer's own and stays as read
  if not isinstance(entry, dict):
    return entry
  token = entry.get(_CLASS_KEY)
  if not isinstance(token, str) or ( seeded := _SEEDED_CONTEXT.get(token.split(_SCOPE_SEP, 1)[0]) ) is None:
    return entry

  # guard: a present context value that is not a list is the operator's
  contexts = entry.get(_CONTEXT_FIELD, [])
  if not isinstance(contexts, list):
    return entry

  # guard: an entry of a seeded name is the operator's, whatever command it runs, so a class holding every seeded
  # name gains nothing
  missing = [
      seed for seed in seeded
      if not any(isinstance(item, dict) and item.get(_CONTEXT_NAME) == seed[_CONTEXT_NAME] for item in contexts)
  ]
  if not missing:
    return entry

  # a new entry with the missing context entries last in its list, in seed order; a present key keeps its place,
  # an absent one is appended after the class's own keys
  return { **entry, _CONTEXT_FIELD: [ *contexts, *copy.deepcopy(missing) ] }


def _read_classes(repo: Path, scope: str) -> object:
  """
  Read one settings layer's review classes through the core `settings-get` verb.

  Args:
    repo: The settings root passed to the verb.
    scope: The settings layer read, `tracked` or `local`.

  Returns:
    The parsed `review.classes` value of that layer; None when the layer carries none.

  Raises:
    RuntimeError: When the core call fails or prints anything but JSON.
  """
  try:
    return json.loads(_call_core(repo, _CORE_GET, _SECTION, _SCOPE_FLAG, scope, _KEY_FLAG, _CLASSES_KEY) or "null")
  except json.JSONDecodeError as error:
    raise RuntimeError(f"{_CORE_GET} {_SECTION} returned malformed JSON: {error}") from error


def _call_core(repo: Path, *args: str) -> str:
  """
  Run one core CLI verb against the repository and return what it printed.

  Args:
    repo: The repository root passed to the verb.
    *args: The verb and its arguments.

  Returns:
    The verb's stdout.

  Raises:
    RuntimeError: When the core CLI cannot be resolved or started, runs past its time limit, or the verb exits
      non-zero.
  """
  # a spawn the system refuses, or a call that runs past its time limit, is a failed core call like any other;
  # undecodable output bytes are replaced, never raised on
  try:
    res = subprocess.run(
        [ sys.executable, str(spec_paths.resolve_core_cli(repo)), *args, _CWD_FLAG, str(repo) ],
        cwd = str(repo), capture_output = True, text = True, check = False, encoding = _ENCODING,
        errors = _DECODE_ERRORS, timeout = _CALL_TIMEOUT_S,
    )
  except subprocess.TimeoutExpired as error:
    raise RuntimeError(f"{args[0]} {_SECTION} timed out after {_CALL_TIMEOUT_S}s") from error
  except (OSError, ValueError) as error:
    raise RuntimeError(f"{args[0]} {_SECTION} could not run: {error}") from error

  # guard: a failed core call leaves the settings unknown, so the run stops
  if res.returncode != 0:
    raise RuntimeError(f"{args[0]} {_SECTION} failed: exit={res.returncode} stderr={res.stderr.strip()[:240]}")
  return res.stdout


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when a class in either settings layer would gain an entry, 1 when
      none would.
    - Any failure of the migration exits 2 under every flag, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--check` reports
      without writing and answers through the exit code whether anything is left to migrate, `--cwd` names a
      directory inside the repository (falling back to the `LAZY_REPO_ROOT` environment variable, then the process
      working directory); the run works in the nearest directory at or above it, within its checkout, that holds
      `.claude/lazy.settings.json`, else the checkout's root.

  Returns:
    Exit code: with `--check`, 0 when a class would change and 1 when none would; 0 without it; 2 when the migration
    failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when a class in either settings layer would gain an entry,
  # 1 when none would.

  # Contract:
  # Any failure of the migration MUST exit 2 under every flag, so a migration step's `applies_when` predicate never
  # reads a failure as an answer.

  # waiver: argparse CLI signature, not a domain key
  parser =argparse.ArgumentParser(prog = "lazycortex-specs migrate-writer-context")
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
    sys.stderr.write(f"migrate-writer-context: {error}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result, ensure_ascii = False))

  # only a check answers through its exit code
  if args.check:
    return _EXIT_PENDING if result[_CLASSES_UPDATED] else _EXIT_NOTHING
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
