"""
Migration behind the `lazycortex-specs migrate-request-folders` verb, which teaches the settings of a consumer about
requests that are folders with attachments.

The two request routines and the `request` review classes gain the mask of a folder request, the routines stop
filtering out a folder's note, and every review class whose experts read a request gains the context file naming its
attachments. Both settings layers are migrated, the tracked settings and the gitignored local overlay beside them,
and the migration never commits.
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

# The two routines that open and apply requests, in the order the install registers them.
_ROUTINES = ( "lazy-spec.request-open", "lazy-spec.request-apply" )

# The tail of the mask of a request file, and the tail of the mask of a folder request that belongs beside it.
_FILE_TAIL = "requests/*.md"
_FOLDER_TAIL = "requests/*/*.md"

# The routine and class keys the migration reads or changes.
_PATHS = "paths"
_FILTER = "filter"
_FOLDER_NOTE = "folder_note"
_CLASS_KEY = "class"
_SOURCES_FIELD = "context_from_frontmatter"
_CONTEXT_FIELD = "context_from_verbs"
_CONTEXT_NAME = "name"

# The kind of the request review class, the separator of a product-scoped `<kind>@<key>` token, and the frontmatter
# key that hands a class the requests its document is written from.
_REQUEST_KIND = "request"
_SCOPE_SEP = "@"
_SOURCE_REQUESTS = "spec_source_requests"

# The context entry naming the attachments, as the install seeds it.
_ATTACHMENTS_CONTEXT = {
    "name": "request-attachments.json",
    "command": [ "lazycortex-specs", "request-attachments", "{doc}" ],
}

# The settings sections and the verbs and flags of the core CLI that own them.
_ROUTINES_SECTION = "routines"
_REVIEW_SECTION = "review"
_CLASSES_KEY = "classes"
_CORE_GET = "settings-get"
_CORE_SET = "settings-set"
_KEY_FLAG = "--key"
_VALUE_FLAG = "--value"
_CWD_FLAG = "--cwd"
_SCOPE_FLAG = "--scope"

# The settings layers in the order they are migrated, each read and written alone through its scope.
_SCOPES = ( "tracked", "local" )

# The result's wire-shape keys, read by the migration step and the tests.
_ROUTINES_UPDATED = "routines_updated"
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
  Teach the settings of a repository about requests that are folders with attachments.

  Guarantees:
    - In each settings layer, the tracked file and the local overlay, every request mask of the two request routines
      and of each `request` or `request@<key>` review class gains the mask of a folder request when its list lacks
      one.
    - The two request routines lose the `folder_note` clause of their filter, which rejects the note of a folder.
    - Every `request` or `request@<key>` class, and every class whose `context_from_frontmatter` names
      `spec_source_requests`, gains the `request-attachments.json` context entry, unless an entry of that name is
      present or the value is no list.
    - Every other key, entry, routine and class, and the key order, stay as read.
    - Each layer is read and written alone, and an absent local overlay is never created.
    - A layer that cannot be read leaves every layer unwritten.
    - The migration never commits.
    - A dry run and a run with nothing to change write nothing.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    A mapping that names the changed routines under `routines_updated` and the changed classes under
    `classes_updated`, the tracked layer's first. A dry run names what a real run would change.

  Raises:
    RuntimeError: When a core call cannot run, runs past its time limit or exits non-zero, or `settings-get` prints
      anything but JSON.
  """

  # Contract:
  # In each settings layer, the tracked file and the local overlay, every request mask of the two request routines
  # and of each `request` or `request@<key>` review class gains the mask of a folder request when its list lacks one.

  # Contract:
  # The two request routines lose the `folder_note` clause of their filter, which rejects the note of a folder.

  # Contract:
  # Every `request` or `request@<key>` class, and every class whose `context_from_frontmatter` names
  # `spec_source_requests`, gains the `request-attachments.json` context entry, unless an entry of that name is
  # present or the value is no list.

  # Contract:
  # Every other key, entry, routine and class, and the key order, MUST stay as read.

  # Contract:
  # Each layer is read and written alone, and an absent local overlay MUST never be created.

  # Contract:
  # A layer that cannot be read MUST leave every layer unwritten.

  # Contract:
  # The migration NEVER commits.

  # Contract:
  # The answer names the changed routines under `routines_updated` and the changed classes under `classes_updated`,
  # the tracked layer's first. A dry run names what a real run would change.

  # Contract:
  # A dry run and a run with nothing to change MUST write nothing; a migration step's `applies_when` predicate and
  # its rerun rely on that.

  settings_root = spec_paths.find_settings_root(repo)
  writes: list[tuple[str, str, str, str]] = []
  result: dict[str, list[str]] = { _ROUTINES_UPDATED: [], _CLASSES_UPDATED: [] }

  # every layer is read and migrated before anything is written, so a layer that fails to read leaves all unwritten
  for scope in _SCOPES:
    for name in _ROUTINES:
      entry = _read(settings_root, scope, _ROUTINES_SECTION, name)
      if ( new_entry := _migrate_routine(entry) ) != entry:
        writes.append(( scope, _ROUTINES_SECTION, name, json.dumps(new_entry) ))
        result[_ROUTINES_UPDATED].append(name)

    # the classes live in one list, which goes back whole when any of them changed
    classes = _read(settings_root, scope, _REVIEW_SECTION, _CLASSES_KEY)
    if not isinstance(classes, list):
      continue
    new_classes = [ _migrate_class(entry) for entry in classes ]
    if new_classes != classes:
      writes.append(( scope, _REVIEW_SECTION, _CLASSES_KEY, json.dumps(new_classes) ))
      result[_CLASSES_UPDATED].extend(
          old[_CLASS_KEY] for new, old in zip(new_classes, classes, strict = True) if new != old)

  # a layer with nothing to change has no write, so an absent overlay is never created
  if not dry_run:
    for scope, section, key, value in writes:
      _call_core(settings_root, _CORE_SET, section, _SCOPE_FLAG, scope, _KEY_FLAG, key, _VALUE_FLAG, value)

  # what changed, or in a dry run would change
  return result


# waiver: `entry` is one value of operator-edited JSON and may be any JSON value; the body narrows it
def _migrate_routine(entry: object) -> object:
  """
  Give one request routine entry the folder request mask and drop its folder-note filter.

  Args:
    entry: The routine's settings value.

  Returns:
    The migrated entry; a value that is not an object comes back as is.
  """
  # guard: an unregistered routine, or a value that is no routine, has nothing to migrate
  if not isinstance(entry, dict):
    return entry

  # the masks gain their folder twin; the clause that rejects a folder's own note goes
  migrated = _with_folder_masks(entry)
  if isinstance(conditions := entry.get(_FILTER), dict):
    migrated[_FILTER] = { key: value for key, value in conditions.items() if key != _FOLDER_NOTE }
  return migrated


# waiver: `entry` is one item of operator-edited JSON and may be any JSON value; the body narrows it
def _migrate_class(entry: object) -> object:
  """
  Give one review class entry what folder requests require of it.

  Args:
    entry: One item of the classes list.

  Returns:
    The entry with the folder request masks, for the request class, and the attachments context entry, for a class
    whose experts read a request; a value that is no review class comes back as is.
  """
  # guard: only an object with a class token is a review class
  if not isinstance(entry, dict) or not isinstance(token := entry.get(_CLASS_KEY), str):
    return entry

  # only the request class matches requests by path; the other classes only read them
  is_request = token.split(_SCOPE_SEP, 1)[0] == _REQUEST_KIND
  migrated = _with_folder_masks(entry) if is_request else dict(entry)

  # guard: the experts of a class that reads no request have no attachments to be told of
  sources = entry.get(_SOURCES_FIELD)
  if not is_request and not ( isinstance(sources, list) and _SOURCE_REQUESTS in sources ):
    return entry

  # an entry of that name is the operator's whatever it runs, and so is a value that is not a list
  contexts = entry.get(_CONTEXT_FIELD, [])
  name = _ATTACHMENTS_CONTEXT[_CONTEXT_NAME]
  if isinstance(contexts, list) and not any(
      isinstance(item, dict) and item.get(_CONTEXT_NAME) == name for item in contexts):
    migrated[_CONTEXT_FIELD] = [ *contexts, copy.deepcopy(_ATTACHMENTS_CONTEXT) ]
  return migrated


def _with_folder_masks(entry: dict) -> dict:
  """
  Add the folder request mask beside each request file mask of an entry.

  Args:
    entry: A routine or review class entry.

  Returns:
    A new mapping; its mask list is unchanged when it needs no addition, and a `paths` value that is not a list is
    kept.
  """
  # guard: a value that is not a list of masks is the operator's
  if not isinstance(masks := entry.get(_PATHS), list):
    return dict(entry)

  # each request mask is followed by its folder twin, unless the list already holds that twin
  paths: list = []
  for mask in masks:
    paths.append(mask)
    if isinstance(mask, str) and mask.endswith(_FILE_TAIL):
      twin = f"{mask.removesuffix(_FILE_TAIL)}{_FOLDER_TAIL}"
      if twin not in masks and twin not in paths:
        paths.append(twin)
  return { **entry, _PATHS: paths }


def _read(repo: Path, scope: str, section: str, key: str) -> object:
  """
  Read one value of one settings layer through the core `settings-get` verb.

  Args:
    repo: The settings root passed to the verb.
    scope: The settings layer read, `tracked` or `local`.
    section: The settings section.
    key: The key inside the section.

  Returns:
    The parsed value; None when the layer carries none.

  Raises:
    RuntimeError: When the core call fails or prints anything but JSON.
  """
  try:
    return json.loads(_call_core(repo, _CORE_GET, section, _SCOPE_FLAG, scope, _KEY_FLAG, key) or "null")
  except json.JSONDecodeError as error:
    raise RuntimeError(f"{_CORE_GET} {section} returned malformed JSON: {error}") from error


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
    raise RuntimeError(f"{args[0]} {args[1]} timed out after {_CALL_TIMEOUT_S}s") from error
  except (OSError, ValueError) as error:
    raise RuntimeError(f"{args[0]} {args[1]} could not run: {error}") from error

  # guard: a failed core call leaves the settings unknown, so the run stops
  if res.returncode != 0:
    raise RuntimeError(f"{args[0]} {args[1]} failed: exit={res.returncode} stderr={res.stderr.strip()[:240]}")
  return res.stdout


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when a routine or a class in either settings layer would change, 1
      when none would.
    - Any failure of the migration exits 2 under every flag, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--check` reports
      without writing and answers through the exit code whether anything is left to migrate, `--cwd` names a
      directory inside the repository (falling back to the `LAZY_REPO_ROOT` environment variable, then the process
      working directory).

  Returns:
    Exit code: with `--check`, 0 when something would change and 1 when nothing would; 0 without it; 2 when the
    migration failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when a routine or a class in either settings layer would
  # change, 1 when none would.

  # Contract:
  # Any failure of the migration MUST exit 2 under every flag, so a migration step's `applies_when` predicate never
  # reads a failure as an answer.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-request-folders")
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
    sys.stderr.write(f"migrate-request-folders: {error}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result, ensure_ascii = False))

  # only a check answers through its exit code
  if args.check:
    return _EXIT_PENDING if result[_ROUTINES_UPDATED] or result[_CLASSES_UPDATED] else _EXIT_NOTHING
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
