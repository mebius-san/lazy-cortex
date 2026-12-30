"""
Removal of the retired request intake, behind the `lazycortex-specs migrate-request-incoming` verb.

The plugin once took requests from an incoming folder that git ignores. The verb removes what that left in a repository:
the routine and the setting, the folder, and, for the install skill, the folder's `.gitignore` line. The daily cleanup
asks this module to delete the folder in the checkout the daemon runs from. Nothing here commits.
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
import asset_coordinator_migrate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import request_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The retired routine and setting, by the settings section each stands in.
_ROUTINES_SECTION = "routines"
_ROUTINE = "lazy-spec.request-incoming"
_SPEC_SECTION = "spec"
_FOLDER_SETTING = "request_incoming_dir"
_RETIRED = { _ROUTINES_SECTION: _ROUTINE, _SPEC_SECTION: _FOLDER_SETTING }

# The intake folder inside the requests folder, when no setting names another place.
_DEFAULT_FOLDER = ".incoming"

# The settings layers of a checkout, and the arguments the core verb writes each one with.
_SETTINGS_REL = Path(".claude") / "lazy.settings.json"
_LOCAL_REL = Path(".claude") / "lazy.settings.local.json"
_CORE_SET = "settings-set"
_TRACKED_ARGS = ( "--verbatim", )
_LOCAL_ARGS = ( "--scope", "local" )

# Core's verdict for a daemon that runs on another machine, where its checkout cannot be looked at.
_ELSEWHERE = "not-this-host"

_IGNORE_FILE = ".gitignore"
_ENCODING = "utf-8"

# How bytes that are no UTF-8 text pass through an edit: unchanged.
_BYTES_KEPT = "surrogateescape"

# The result keys, read by the migration step, the install skill and the tests.
_SETTINGS_KEY = "settings"
_REMOVED_KEY = "removed"
_KEPT_KEY = "kept"
_IGNORE_KEY = "gitignore"
_DAEMON_KEY = "daemon"

# The exit code of a failed run, told apart from both `--check` answers.
_EXIT_FAILED = 2


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Remove the routine, the setting and the empty folder of the retired request intake.

  Guarantees:
    - A folder that holds a file or a symlink at any depth, is a symlink, or lies outside its checkout is never
      touched.
    - The tracked files of the daemon's own checkout are never written, and an absent local overlay is never created.
    - A malformed settings file stops the run before anything is written or deleted.
    - A dry run writes nothing, and a second run changes nothing.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    A mapping with `settings`, the settings files changed; `removed`, the folders deleted; `kept`, the folders left
    in place; `gitignore`, always empty here; and `daemon`, core's verdict on where this host's daemon runs.

  Raises:
    RuntimeError: When the core CLI cannot be resolved or started, or a core call fails.
    FileNotFoundError: When no tracked settings file exists at or above `repo`.
    ValueError: When a settings file is malformed.
    OSError: When a folder cannot be read or deleted.
    spec_paths.VaultRootError: When the spec content root cannot be resolved.
  """

  # Contract:
  # A folder that holds a file or a symlink at any depth, is a symlink, or lies outside its checkout MUST never be
  # touched: what lies in it is somebody's delivery, and nothing keeps a copy.

  # Contract:
  # The tracked files of the daemon's own checkout MUST never be written: a tracked write dirties the daemon's tree
  # and halts it, and the change reaches it through git. An absent local overlay MUST never be created.

  # Contract:
  # A dry run MUST write nothing and a second run MUST change nothing; a migration step's `applies_when` predicate
  # and its rerun rely on that.

  # everything is read before the first write, so a malformed settings file stops the run with nothing changed
  settings_root = spec_paths.require_settings_root(repo)
  daemon_state, checkouts = _find_checkouts(settings_root)
  layers: list[tuple[Path, Path, tuple[str, ...]]] = [ ( settings_root, _SETTINGS_REL, _TRACKED_ARGS ) ]
  layers += [ ( root, _LOCAL_REL, _LOCAL_ARGS ) for root in checkouts ]
  changes = [ ( root, rel, args, _find_changed_sections(root / rel) ) for root, rel, args in layers ]
  folders = _find_folders(checkouts)

  # the folders go first: once the setting is gone, a second run could not find a folder it names
  removed, kept = _drop_folders(folders, dry_run = dry_run)
  for root, _rel, args, sections in changes:
    for section, value in {} if dry_run else sections:
      asset_coordinator_migrate.call_core(root, _CORE_SET, section, *args, payload = json.dumps(value))
  return {
      _SETTINGS_KEY: [
          rel.as_posix() if root == settings_root else str(root / rel) for root, rel, _args, sections in changes
          if sections
      ],
      _REMOVED_KEY: removed,
      _KEPT_KEY: kept,
      _IGNORE_KEY: [],
      _DAEMON_KEY: daemon_state,
  }


def drop_ignore_line(repo: Path) -> dict:
  """
  Delete the empty folder of the retired request intake and the `.gitignore` line that names it.

  Guarantees:
    - The line stays while a folder is left in place in any checkout looked at, and while the daemon's checkout is on
      another machine.
    - Every other byte of `.gitignore` stays as it was, and an absent file is never created.
    - The settings are not changed.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.

  Returns:
    The mapping `migrate` returns, with `gitignore` listing the lines removed and `settings` always empty.

  Raises:
    RuntimeError: When the core CLI cannot be resolved or started, or a core call fails.
    FileNotFoundError: When no tracked settings file exists at or above `repo`.
    ValueError: When a settings file is malformed.
    OSError: When a folder or `.gitignore` cannot be read or written.
    spec_paths.VaultRootError: When the spec content root cannot be resolved.
  """

  # Contract:
  # The line MUST stay while a folder is left in place in any checkout looked at, and while the daemon's checkout is
  # on another machine: files git no longer ignores make the daemon's tree dirty and halt it.

  # the folders of every checkout this host can look at
  settings_root = spec_paths.require_settings_root(repo)
  daemon_state, checkouts = _find_checkouts(settings_root)
  folders = _find_folders(checkouts)
  removed, kept = _drop_folders(folders, dry_run = False)

  # a folder still in use, or one that may be, keeps its line
  lines = [] if kept or daemon_state == _ELSEWHERE else _cut_ignore_lines(settings_root, folders[0][1])
  return { _SETTINGS_KEY: [], _REMOVED_KEY: removed, _KEPT_KEY: kept, _IGNORE_KEY: lines, _DAEMON_KEY: daemon_state }


def drop_leftover(repo: Path, *, dry_run: bool = False) -> list[str]:
  """
  Delete the empty intake folder of one checkout whose settings no longer register the intake routine.

  Args:
    repo: The checkout.
    dry_run: When True, report the folder and delete nothing.

  Returns:
    The deleted folder's path; empty when there is none, when it is left in place, or while the routine is
    registered.

  Raises:
    ValueError: When a settings file is malformed.
    OSError: When the folder cannot be read or deleted.
    spec_paths.VaultRootError: When the spec content root cannot be resolved.
  """
  # guard: a registered routine means the migration has not reached this checkout yet
  if any(_ROUTINE in _read_section(repo / rel, _ROUTINES_SECTION) for rel in ( _SETTINGS_REL, _LOCAL_REL )):
    return []
  removed, _kept = _drop_folders(_find_folders([ repo ]), dry_run = dry_run)
  return removed


def _find_checkouts(settings_root: Path) -> tuple[str, list[Path]]:
  """
  Find the checkouts of a repository this host can clean.

  Args:
    settings_root: The repository root holding the tracked settings.

  Returns:
    Core's verdict on where the daemon runs, and the repository itself followed by the daemon's checkout when that is
    another one on this host.

  Raises:
    RuntimeError: When the core call fails.
  """
  state, daemon_root = asset_coordinator_migrate.find_daemon_checkout(settings_root)
  return state, [ settings_root ] if daemon_root is None else [ settings_root, daemon_root ]


def _read_section(path: Path, section: str) -> dict:
  """
  Read one section of a settings file.

  Args:
    path: The settings file.
    section: The section's name.

  Returns:
    The section; empty when the file or the section is absent, or the section is no object.

  Raises:
    ValueError: When the file is not one JSON object.
  """
  value = spec_paths.read_settings(path).get(section) if path.is_file() else None
  return value if isinstance(value, dict) else {}


def _find_changed_sections(path: Path) -> list[tuple[str, dict]]:
  """
  Work out the sections of one settings file that lose a retired key.

  Args:
    path: The settings file; an absent one changes nothing.

  Returns:
    Each changed section's name with its new value.

  Raises:
    ValueError: When the file is not one JSON object.
  """
  sections = [ ( section, key, _read_section(path, section) ) for section, key in _RETIRED.items() ]
  return [
      ( section, { name: item for name, item in value.items() if name != key } )
      for section, key, value in sections if key in value
  ]


def _find_folders(checkouts: list[Path]) -> list[tuple[Path, Path]]:
  """
  Work out where the intake folder of each checkout is.

  Args:
    checkouts: The checkouts.

  Returns:
    Each checkout with its folder, whether or not the folder exists.

  Raises:
    ValueError: When a settings file is malformed.
    spec_paths.VaultRootError: When a spec content root cannot be resolved.
  """
  found: list[tuple[Path, Path]] = []
  for root in checkouts:
    # the overlay's value wins over the tracked one, as in every merged read
    named = [
        _read_section(root / rel, _SPEC_SECTION).get(_FOLDER_SETTING) for rel in ( _LOCAL_REL, _SETTINGS_REL )
    ]
    value = next(( item for item in named if isinstance(item, str) and item ), None)
    folder = (
        spec_paths.spec_content_root(root) / request_paths.REQUESTS_DIR / _DEFAULT_FOLDER if value is None
        else root / os.path.expanduser(value)
    )
    found.append(( root, Path(os.path.normpath(folder)) ))
  return found


def _drop_folders(folders: list[tuple[Path, Path]], *, dry_run: bool) -> tuple[list[str], list[str]]:
  """
  Delete the intake folders that hold nothing.

  Args:
    folders: Each checkout with its folder.
    dry_run: When True, judge the folders and delete none.

  Returns:
    The paths of the folders deleted, and of the existing folders left in place.

  Raises:
    OSError: When a folder cannot be read or deleted.
  """
  removed: list[str] = []
  kept: list[str] = []
  for root, folder in folders:
    # guard: nothing is there, not even a dangling symlink
    if not os.path.lexists(folder):
      continue

    # only a real folder of this checkout may go, reached through no symlink
    is_own = folder.is_relative_to(root) and folder != root and folder.is_dir() \
        and folder.resolve() == root.resolve() / folder.relative_to(root)
    if is_own and _drop_tree(folder, dry_run = dry_run):
      removed.append(str(folder))
    else:
      kept.append(str(folder))
  return removed, kept


def _drop_tree(folder: Path, *, dry_run: bool) -> bool:
  """
  Delete a folder with its empty subfolders when it holds no file and no symlink at any depth.

  Args:
    folder: The folder.
    dry_run: When True, answer and delete nothing.

  Returns:
    True when the folder held nothing; False when it is left in place.

  Raises:
    OSError: When a folder cannot be read or deleted.
  """
  # a folder that cannot be listed stops the run instead of passing for an empty one
  def _refuse(error: OSError) -> None:
    raise error

  # the deepest folders come first, so each one is empty by the time it goes
  places: list[Path] = []
  for current, dirs, files in os.walk(folder, topdown = False, onerror = _refuse):
    # guard: a single file or symlink keeps the whole folder
    if files or any((Path(current) / name).is_symlink() for name in dirs):
      return False
    places.append(Path(current))

  # `rmdir` refuses a folder that a file reached since it was listed, so no file is ever deleted
  for place in [] if dry_run else places:
    try:
      place.rmdir()
    except OSError:
      # guard: any refusal but a file that has just arrived is a real failure
      if not any(place.iterdir()):
        raise
      return False
  return True


def _cut_ignore_lines(settings_root: Path, folder: Path) -> list[str]:
  """
  Remove the lines of a checkout's `.gitignore` that name the intake folder.

  Args:
    settings_root: The settings root the folder was worked out from.
    folder: The intake folder.

  Returns:
    The removed lines, stripped.

  Raises:
    OSError: When the file cannot be read or written.
  """
  root = spec_locator.query_repo_root(settings_root)
  path = root / _IGNORE_FILE

  # guard: no file, or a folder no line of this file can name
  if not path.is_file() or not folder.resolve().is_relative_to(root.resolve()):
    return []

  # each line keeps its own ending, so every other byte survives as it is
  name = folder.resolve().relative_to(root.resolve()).as_posix()
  lines = path.read_bytes().decode(_ENCODING, _BYTES_KEPT).splitlines(keepends = True)
  cut = [ line.strip() for line in lines if _names_folder(line, name) ]
  if cut:
    rest = "".join(line for line in lines if not _names_folder(line, name))
    path.write_bytes(rest.encode(_ENCODING, _BYTES_KEPT))
  return cut


def _names_folder(line: str, name: str) -> bool:
  """
  Tell whether an ignore line names one folder.

  Args:
    line: The line, whitespace around it allowed.
    name: The folder's path relative to the repository root.

  Returns:
    True when the line is that path, with or without a leading and a trailing slash.
  """
  return line.strip().removeprefix("/").removesuffix("/") == name


def main(argv: list[str]) -> int:
  """
  Run the removal from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when anything is left to remove, 1 when nothing is; a folder left in
      place is no pending work.
    - Any failure exits 2 under every flag and prints no result, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--check` reports without writing and answers through
      the exit code whether anything is left to remove, `--gitignore` leaves the settings alone and deletes the
      folder and its `.gitignore` line, `--cwd` names a directory inside the repository (falling back to the
      `LAZY_REPO_ROOT` environment variable, then the process working directory).

  Returns:
    Exit code: with `--check`, 0 when pending work remains and 1 when none does; 0 otherwise; 2 when the run failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when anything is left to remove, 1 when nothing is; a
  # folder left in place is no pending work. Any failure MUST exit 2 under every flag and print no result, so a
  # migration step's `applies_when` predicate never reads a failure as an answer.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-request-incoming")
  modes = parser.add_mutually_exclusive_group()
  # waiver: argparse CLI signature, not a domain key
  modes.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  modes.add_argument("--gitignore", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # any failure exits 2, so no flag ever reads a failure as an answer
  try:
    root = spec_locator.query_settings_root(args.cwd)
    result = drop_ignore_line(root) if args.gitignore else migrate(root, dry_run = args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"migrate-request-incoming: {error}\n")
    return _EXIT_FAILED
  # a refused content root is a `BaseException` the broad catch above lets through; it fails the run the same way
  except spec_paths.VaultRootError as error:
    sys.stderr.write(f"migrate-request-incoming: {error}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read, and only a check answers through its exit code
  print(json.dumps(result, ensure_ascii = False))
  if args.check:
    return 0 if result[_SETTINGS_KEY] or result[_REMOVED_KEY] else 1
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
