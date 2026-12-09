"""
Migration behind the `lazycortex-specs migrate-journal-playbook` verb, which names the work journal playbook in the
review classes whose document is a journal or a report.

The review classes of the kinds `code-report`, `test-report`, `test-plan`, `system-test-plan` and `bug`, shared or
product-scoped as `<kind>@<key>`, gain `lazycortex-experts:lazy-experts.work-journal-job` in their `protocols`. A
class of any other kind, every other key and the key order stay as read. Both settings layers are migrated, the
tracked settings and the gitignored local overlay beside them, and the migration never commits. A checkout where the
experts plugin cannot be found is left alone: the playbook it would name does not exist there.
"""
from __future__ import annotations

import argparse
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

# The identity key of a review class entry and the list key this verb extends.
_CLASS_KEY = "class"
_PROTOCOLS_FIELD = "protocols"

# The class kinds whose document is a work journal or a report, as the install seeds the playbook on them. The seed
# test module holds this list equal to the classes of the install seed that name the playbook.
JOURNAL_CLASSES = ( "system-test-plan", "test-plan", "code-report", "test-report", "bug" )

# The playbook the classes gain, and the plugin that ships it.
JOURNAL_PLAYBOOK = "lazycortex-experts:lazy-experts.work-journal-job"
_PLAYBOOK_PLUGIN = "lazycortex-experts"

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


def has_playbook(repo: Path) -> bool:
  """
  Tell whether the plugin that ships the work journal playbook can be found from a repository.

  Args:
    repo: The repository root.

  Returns:
    True when the experts plugin resolves from the repository; False when no stage of the lookup finds it.
  """
  # a plugin no stage of the lookup finds ships no playbook here
  try:
    spec_locator.plugin_root(_PLAYBOOK_PLUGIN, repo)
  except spec_locator.PluginNotFoundError:
    return False
  return True


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Name the work journal playbook in the review classes whose document is a journal or a report.

  Guarantees:
    - In each settings layer, the tracked file and the local overlay, every review class of a journal kind, named by
      its token or by the part before `@` of a product-scoped `<kind>@<key>` token, gains the playbook last in its
      `protocols` list when the list lacks it.
    - A `protocols` value that is absent or not a list, every other protocol, every other key, the key order and a
      class of any other kind stay as read.
    - The two settings layers are each read and written alone, and an absent local overlay is never created.
    - A dry run, a run with nothing to add, and a run in a checkout where the experts plugin cannot be found write
      nothing.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    A mapping with `classes_updated`, the tokens of the classes that gained the playbook, the tracked layer first
    and the local overlay after it.

  Raises:
    RuntimeError: When a core call cannot run, runs past its time limit or exits non-zero, or `settings-get` prints
      anything but JSON.
  """

  # Contract:
  # In each settings layer, the tracked file and the local overlay, every review class of a journal kind, named by
  # its token or by the part before `@` of a product-scoped `<kind>@<key>` token, gains the work journal playbook
  # last in its `protocols` list when the list lacks it. No class of any other kind gains it.

  # Contract:
  # A `protocols` value that is absent or not a list, every other protocol, every other key and the key order stay
  # as read.

  # Contract:
  # The tracked settings file and the local overlay are each read and written alone, and an absent local overlay
  # MUST never be created.

  # Contract:
  # A dry run and a run with nothing to add MUST write nothing; a migration step's `applies_when` predicate and its
  # rerun rely on that. A checkout where the experts plugin cannot be found is reported as having nothing to add.

  settings_root = spec_paths.find_settings_root(repo)

  # both layers are read and migrated before anything is written, so a layer that fails to read leaves every file
  # unwritten and fails the run, with or without the plugin that ships the playbook
  tracked_classes, tracked_updated = _migrate_layer(settings_root, _TRACKED_SCOPE)
  local_classes, local_updated = _migrate_layer(settings_root, _LOCAL_SCOPE)

  # guard: without the plugin that ships the playbook, a class naming it would name a missing file
  if not has_playbook(settings_root):
    return { _CLASSES_UPDATED: [] }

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
  Read one settings layer's review classes and return them with the journal playbook added.

  Args:
    settings_root: The settings root.
    scope: The settings layer read, `tracked` or `local`.

  Returns:
    A pair: the layer's classes in list order with each journal class that lacked the playbook extended, and the
    tokens of the classes that changed, in list order. Both are empty when the layer carries no classes list.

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
  Give one review class entry the work journal playbook when it is a journal class that lacks it.

  Args:
    entry: One item of the classes list.

  Returns:
    The entry itself when it names no class of a journal kind, scoped or not, its `protocols` value is absent or not
    a list, or the list already names the playbook; otherwise a new entry with the playbook last in `protocols` and
    the rest as read.
  """

  # Domain(spec.lifecycle):
  # # A journal or report review class names the work journal playbook
  # The review classes whose document is a record of work — the build report, the test report, the test plans and
  # the bug report — name the playbook that states what an entry of such a record holds, how it is worded and how
  # the record travels back, because the roles that write them carry no writing discipline of their own. The
  # shared class of each such kind and every class scoped to a product gain it. A class gains it only when it
  # already lists its protocols: a class the operator left without a list, or gave something that is not a list,
  # stays theirs, and so does a class of any other kind.

  # guard: only an object can name a class
  if not isinstance(entry, dict):
    return entry

  # guard: only a class of a journal kind, scoped or not, gains the playbook
  if not isinstance(token := entry.get(_CLASS_KEY), str) or token.split(_SCOPE_SEP, 1)[0] not in JOURNAL_CLASSES:
    return entry

  # guard: a protocols value that is absent or not a list is the operator's, and so is a list that names the playbook
  if not isinstance(protocols := entry.get(_PROTOCOLS_FIELD), list) or JOURNAL_PLAYBOOK in protocols:
    return entry

  # a new entry with the playbook last in its list; the key keeps its place
  return { **entry, _PROTOCOLS_FIELD: [ *protocols, JOURNAL_PLAYBOOK ] }


# waiver: the value is operator-edited JSON of any shape; the caller narrows it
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
    - With `--check`, writes nothing and exits 0 when a class would change, 1 otherwise.
    - Any failure of the migration exits 2 under every flag, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--check` reports
      without writing and answers through the exit code whether anything is left to migrate, `--cwd` names a
      directory inside the repository (falling back to the `LAZY_REPO_ROOT` environment variable, then the process
      working directory); the run works in the nearest directory at or above it, within its checkout, that holds
      `.claude/lazy.settings.json`, else the checkout's root.

  Returns:
    Exit code: with `--check`, 0 when a class would change and 1 otherwise; 0 without it; 2 when the migration
    failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when a class in either settings layer would change, 1
  # otherwise.

  # Contract:
  # Any failure of the migration MUST exit 2 under every flag, so a migration step's `applies_when` predicate never
  # reads a failure as an answer.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-journal-playbook")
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
    sys.stderr.write(f"migrate-journal-playbook: {error}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result, ensure_ascii = False))

  # only a check answers through its exit code
  if args.check:
    return _EXIT_PENDING if result[_CLASSES_UPDATED] else _EXIT_NOTHING
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
