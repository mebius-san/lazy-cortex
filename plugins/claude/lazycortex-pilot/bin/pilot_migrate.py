"""
Logic behind the migration verbs.

`migrate-from-specs` moves requests, the upstream mirror and their settings from the specs plugin to this one;
`migrate-request-open` removes the routine that opened the review of every new request.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable, Iterator


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_migrate_settings  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_migrate_files import FilePlan  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_process import TerminationHold, WorkerTerminated  # noqa: E402


# The core verb that says where this host's daemon runs, the fields of its answer and two of its verdicts.
_RUN_HERE_ARGS = ( "daemon-run-here", "check", "--json" )
_STATE = "state"
_PATH = "path"
_OTHER_CHECKOUT = "not-this-checkout"
_OTHER_HOST = "not-this-host"

# The job store, the request a bundle was queued with, the document it names, and the key only a reviewer's has.
_JOBS_REL = Path(".experts") / ".jobs"
_REQUEST_FILE = "request.json"
_TARGET = "_target_file"
_MODE = "mode"
# The markers of a finished bundle, the one of a bundle with a result, and the one of a result already taken over.
_FINISHED = ( "DONE", "DEAD", "CANCELLED" )
_DONE = "DONE"
_CONSUMED = "CONSUMED"

# The daemon's state file, and the place in it the review's watch has read the history up to.
_DAEMON_STATE_REL = Path(".runtime") / "state.json"
_GIT_WATCH = "git_watch"
_REVIEW_WATCH = "lazy-review.coordinator-watch"
_LAST_SEEN = "last_seen_sha"
# The git calls that name the last commit of a file, those no watch reads left out, and that compare two commits.
_LAST_COMMIT_ARGS = ( "log", "-1", "--format=%H", "--invert-grep", "--grep=^Lazy-Watch: *skip *$", "--" )
_IS_ANCESTOR_ARGS = ( "merge-base", "--is-ancestor" )

# The head line of the banner of a review whose experts are at work.
_AT_WORK_RE = re.compile(r"^>\s*\[!\w+\][^#\n]*#review/in-process\s*$", re.MULTILINE)

# The keys of the printed answer.
_MOVED = "moved"
_RETIRED = "retired"
_RELINKED = "relinked"
_SETTINGS = "settings"
_KEPT = "kept"
_STALE = "stale_links"
_BLOCKED = "blocked"
_DAEMON = "daemon"
_REASON = "reason"

# The refusal of a run while a request is being worked on.
_BLOCKED_TEXT = (
    "the review of these requests is at work, so nothing was moved: {names}; let the daemon finish and commit it, or "
    "cancel its job, then run the migration again"
)

# The two verbs.
_FROM_SPECS_VERB = "migrate-from-specs"
_REQUEST_OPEN_VERB = "migrate-request-open"

# The exit codes of a check.
_EXIT_PENDING = 0
_EXIT_NOTHING = 1


def migrate(start: Path, *, is_check: bool = False) -> tuple[dict, bool]:
  """
  Move a project's requests, its upstream mirror and their settings to this plugin.

  Guarantees:
    - A request some expert is working on refuses the whole run before the first write; its old settings go on
      serving it until the run is repeated.
    - The files move before the settings are written, and either half alone is finished by the next run.
    - A check writes nothing, a second run changes nothing, and nothing is ever committed.

  Args:
    start: The settings root of the project.
    is_check: Whether to report what a run would do and write nothing.

  Returns:
    The answer: `moved`, `retired`, `relinked`, `settings`, `kept`, `stale_links`, `blocked` and `daemon`; and
    whether anything was left to migrate.

  Raises:
    RuntimeError: When a request is being worked on, or the core or the specs plugin cannot be found, refuses or
      fails.
    pilot_paths.SettingsError: When a settings file does not read as a JSON object.
    pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
    OSError: When a file cannot be read or written.
    WorkerTerminated: When the worker was asked to stop.
  """

  # Contract:
  # A request some expert is working on MUST refuse the whole run before the first write, so no result lands in a
  # document that has gone and no request is handled by the old settings and the new ones at once.

  # Contract:
  # The files MUST move before the settings are written, and either half alone MUST be finished by the next run.

  # Contract:
  # A check MUST write nothing and a second run MUST change nothing; a migration step's `applies_when` predicate and
  # its rerun rely on that. NOTHING is ever committed.

  settings_root = start.resolve()
  checkout = pilot_locator.query_checkout_toplevel(settings_root).resolve()
  verdict, other = _find_daemon_checkout(settings_root)

  # everything is worked out before the first write, so a broken settings file or an unreadable note changes nothing
  settings = pilot_migrate_settings.plan(settings_root, checkout, other)
  files = FilePlan(settings_root)
  _texts, stale = files.relink()
  notes = [ move.note[0] for move in files.requests ]
  blocked = [ _rel(note, settings_root) for note in _find_blocked(notes, checkout, other, verdict) ]
  result = {
      _MOVED: [ [ _rel(path, settings_root) for path in move.note ] for move in files.moves ],
      _RETIRED: [ _rel(files.retired, settings_root) ] if files.retired else [],
      _RELINKED: [],
      _SETTINGS: settings.labels(settings_root, checkout),
      _KEPT: [ { _PATH: path, _REASON: reason } for path, reason in (
          *( ( _rel(path, settings_root), reason ) for path, reason in files.kept ), *settings.kept ) ],
      _STALE: [ _rel(doc, settings_root) for doc in stale ],
      _BLOCKED: blocked,
      _DAEMON: verdict,
  }

  # a check, and a run with nothing to do, stop at the report
  is_pending = bool(settings.writes) or not files.is_empty
  if is_check or not is_pending:
    return result, is_pending

  # guard: a request in work keeps the project as it is
  if blocked:
    raise RuntimeError(_BLOCKED_TEXT.format(names = ", ".join(blocked)))

  # the files first: the former routines find no request any more, and the new ones know both places
  if not files.is_empty:
    result[_RELINKED] = files.run()
  pilot_migrate_settings.write(settings)
  return result, is_pending


def drop_request_open(start: Path, *, is_check: bool = False) -> tuple[dict, bool]:
  """
  Remove the routine that opened the review of every new request from a project's settings.

  Guarantees:
    - Every other routine, schedule and section stays as it is.
    - A check writes nothing, a second run changes nothing, and nothing is ever committed.

  Notes:
    - A run other than a check writes the settings through the core plugin, one section at a time; when a write
      fails, the sections written before it stay written.

  Args:
    start: The settings root of the project.
    is_check: Whether to report what a run would do and write nothing.

  Returns:
    The answer: `settings`, the changed sections, and `daemon`, core's verdict on where the daemon runs; and whether
    anything was left to remove.

  Raises:
    RuntimeError: When the core plugin cannot be found, refuses, fails or gives no readable answer.
    pilot_paths.SettingsError: When a settings file does not read as a JSON object.
    WorkerTerminated: When the worker was asked to stop.
  """

  # Contract:
  # Only the routine that opens the review of new requests is removed; every other routine, schedule and section of
  # the project's settings MUST stay as it is.

  # Contract:
  # A check MUST write nothing and a second run MUST change nothing; a migration step's `applies_when` predicate and
  # its rerun rely on that. NOTHING is ever committed.

  settings_root = start.resolve()
  checkout = pilot_locator.query_checkout_toplevel(settings_root).resolve()
  verdict, other = _find_daemon_checkout(settings_root)

  # everything is worked out before the first write, so a broken settings file changes nothing
  settings = pilot_migrate_settings.plan_opening_removal(settings_root, checkout, other)
  if not is_check:
    pilot_migrate_settings.write(settings)
  return { _SETTINGS: settings.labels(settings_root, checkout), _DAEMON: verdict }, bool(settings.writes)


def _rel(path: Path, root: Path) -> str:
  """
  Spell a path the way the answer does.

  Args:
    path: The path.
    root: The settings root.

  Returns:
    The path from the settings root, with forward slashes.
  """
  return path.relative_to(root).as_posix()


def _find_daemon_checkout(settings_root: Path) -> tuple[str, Path | None]:
  """
  Find the other checkout on this host the project's daemon runs from.

  Args:
    settings_root: The settings root.

  Returns:
    Core's verdict, and the checkout it names when that is another existing directory on this host; None otherwise.

  Raises:
    RuntimeError: When the core call fails or gives no readable answer.
  """
  verb, *args = _RUN_HERE_ARGS
  stdout = pilot_migrate_settings.call_core(settings_root, verb, *args)
  try:
    answer = json.loads(stdout)
    state, path = answer[_STATE], answer[_PATH]
  except ( ValueError, KeyError, TypeError ) as error:
    raise RuntimeError(f"{verb} gave no readable answer: {stdout.strip()}") from error

  # only a verdict that names another checkout here gives a second place to look at
  if state == _OTHER_CHECKOUT and ( root := Path(path).expanduser().resolve() ).is_dir():
    return state, root
  return state, None


def _find_blocked(notes: list[Path], checkout: Path, other: Path | None, verdict: str) -> list[Path]:
  """
  Name the requests that may not change their place now.

  Args:
    notes: The requests a run would move.
    checkout: The root of the project's checkout.
    other: Another checkout on this host the daemon runs from; None when there is none.
    verdict: Where the daemon runs, as core says.

  Returns:
    The requests that are being worked on, in the given order.

  Raises:
    OSError: When a request or a job cannot be read, or git cannot be started.
  """

  # Domain(pilot.requests):
  # # A request in work is not moved
  # A request under review changes its place only while it waits for the operator: its review then goes on from the
  # request's own text, wherever it lies. While experts are at work on it their answer is addressed to its old place
  # and would be lost, so the whole move waits. The same holds while the operator's latest saved change has not been
  # noticed by the review yet: after a move nobody would notice it. A request that is not under review waits only for
  # a job already started on it.

  # guard: nothing moves, so no job is in the way
  if not notes:
    return []

  # the daemon works in one checkout, and what it left in another one of old says nothing
  roots = [ other ] if other is not None else [] if verdict == _OTHER_HOST else [ checkout ]
  bundles = [ bundle for root in dict.fromkeys(( checkout, *roots )) for bundle in _read_jobs(root) ]
  blocked: list[Path] = []
  for note in notes:
    try:
      text = pilot_paths.read_text(note)
    except UnicodeDecodeError:
      text = ""
    is_reviewed = pilot_frontmatter.is_true(pilot_frontmatter.parse(text)[0], pilot_keys.ReviewKey.ACTIVE)
    targets = { root / note.relative_to(checkout) for root in ( checkout, *roots ) }

    # a job blocks until it ends, a reviewer's result until the review has taken it over
    if any(target in targets and ( is_open or is_reviewed ) for target, is_open in bundles) or is_reviewed and (
        _AT_WORK_RE.search(text) or any(_is_unseen(note, checkout, root) for root in roots)):
      blocked.append(note)
  return blocked


def _read_jobs(root: Path) -> Iterator[tuple[Path, bool]]:
  """
  Read the job bundles of a checkout that may still write to a document.

  Args:
    root: The checkout.

  Yields:
    The document of each bundle that has not ended, with True, and of each reviewer's bundle whose result nobody has
    taken over, with False.

  Raises:
    OSError: When a bundle's request is there but cannot be read.
  """
  for current, dirs, files in os.walk(root / _JOBS_REL):
    # guard: only a folder with a request is a bundle, and nothing below one is
    if _REQUEST_FILE not in files:
      continue
    dirs.clear()
    is_open = not any(marker in files for marker in _FINISHED)

    # guard: a bundle being written or removed right now names nothing yet
    try:
      request = json.loads(( Path(current) / _REQUEST_FILE ).read_text(encoding = "utf-8"))
    except ( ValueError, FileNotFoundError ):
      continue
    if not isinstance(request, dict) or not isinstance(target := request.get(_TARGET), str):
      continue
    if is_open or ( _DONE in files and _CONSUMED not in files and _MODE in request ):
      yield Path(target).resolve(), is_open


def _is_unseen(note: Path, checkout: Path, daemon_root: Path) -> bool:
  """
  Tell whether the review's watch has yet to read the last change of a request.

  Args:
    note: The request.
    checkout: The checkout it lies in.
    daemon_root: The checkout the daemon runs from.

  Returns:
    True when the last commit of the request is newer than what the watch has read; False when it is not, when the
    daemon keeps no record of the watch, and when the request was never committed.

  Raises:
    OSError: When the daemon's state file is there but cannot be read, or git cannot be started.
  """
  # guard: a daemon that never ran the watch has no place to compare with
  try:
    state = json.loads(( daemon_root / _DAEMON_STATE_REL ).read_text(encoding = "utf-8"))
    seen = state[_GIT_WATCH][_REVIEW_WATCH][_LAST_SEEN]
  except ( FileNotFoundError, ValueError, KeyError, TypeError ):
    return False
  if not isinstance(seen, str) or not seen:
    return False

  # the last commit a watch would read; one that hides from the watches wakes nobody anywhere
  last = _run_git(checkout, *_LAST_COMMIT_ARGS, str(note)).stdout.strip()

  # either checkout may be the one that knows both commits
  return bool(last) and not any(
      _run_git(root, *_IS_ANCESTOR_ARGS, last, seen).returncode == 0
      for root in ( checkout, daemon_root )
  )


def _run_git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
  """
  Run one reading git command.

  Args:
    root: The checkout.
    *args: The command's arguments.

  Returns:
    The finished command.

  Raises:
    OSError: When git cannot be started.
  """
  return subprocess.run([ "git", *args ], cwd = str(root), capture_output = True, text = True, check = False,
                        encoding = "utf-8", errors = pilot_keys.DECODE_ERRORS)


def main(argv: list[str]) -> int:
  """
  Run the `migrate-from-specs` verb and print its answer as one JSON line.

  Guarantees:
    - With `--check` the verb writes nothing and exits 0 when anything is left to migrate, 1 when nothing is.
    - Every failure and every refusal exits 2 under every flag and prints no answer, so it is never read as an answer
      of a check.

  Args:
    argv: The verb's arguments: `--check`, and `--cwd` naming a directory inside the repository (falling back to the
      `LAZY_REPO_ROOT` environment variable, then the process working directory).

  Returns:
    With `--check`, 0 when something is left to migrate and 1 when nothing is; 0 without it; 2 when the migration was
    refused or failed; 143 when the worker was asked to stop.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when anything is left to migrate, 1 when nothing is. Every
  # failure and every refusal MUST exit 2 under every flag and print no answer, so a migration step's `applies_when`
  # predicate never reads a failure as an answer, and the step never counts as done.

  return _run_verb(_FROM_SPECS_VERB, migrate, argv)


def main_request_open(argv: list[str]) -> int:
  """
  Run the `migrate-request-open` verb and print its answer as one JSON line.

  Guarantees:
    - With `--check` the verb writes nothing and exits 0 when the routine is still there, 1 when it is gone.
    - Every failure exits 2 under every flag and prints no answer, so it is never read as an answer of a check.

  Args:
    argv: The verb's arguments: `--check`, and `--cwd` naming a directory inside the repository (falling back to the
      `LAZY_REPO_ROOT` environment variable, then the process working directory).

  Returns:
    With `--check`, 0 when something is left to remove and 1 when nothing is; 0 without it; 2 when the migration
    failed; 143 when the worker was asked to stop.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when anything is left to remove, 1 when nothing is. Every
  # failure MUST exit 2 under every flag and print no answer, so a migration step's `applies_when` predicate never
  # reads a failure as an answer, and the step never counts as done.

  return _run_verb(_REQUEST_OPEN_VERB, drop_request_open, argv)


def _run_verb(verb: str, work: Callable[..., tuple[dict, bool]], argv: list[str]) -> int:
  """
  Run one migration verb from its command-line arguments to its exit code.

  Notes:
    - The answer goes to standard output as one JSON line; a refusal, a failure or a stop goes to standard error
      instead.
    - Installs the handling of a termination request for the process.

  Args:
    verb: The verb's name.
    work: The migration; takes the settings root and `is_check`, returns the answer and whether anything was left.
    argv: The verb's arguments.

  Returns:
    With `--check`, 0 when something is left and 1 when nothing is; 0 without it; 2 when the migration was refused or
    failed; 143 when the worker was asked to stop.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = f"lazycortex-pilot {verb}")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a stop puts back what is not finished before the verb ends
  TerminationHold.install()
  try:
    result, is_pending = work(pilot_locator.query_settings_root(args.cwd), is_check = args.check)
  except WorkerTerminated as stop:
    sys.stderr.write(f"{verb}: {stop}; run it again to finish\n")
    return pilot_keys.EXIT_TERMINATED
  # a refused content root is a `BaseException`, which the broad catch below lets through
  except pilot_paths.VaultRootError as error:
    sys.stderr.write(f"{verb}: {error}\n")
    return pilot_keys.EXIT_REFUSED
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"{verb}: {error}\n")
    return pilot_keys.EXIT_REFUSED

  # only a check answers through its exit code
  print(json.dumps(result, ensure_ascii = False))
  return ( _EXIT_PENDING if is_pending else _EXIT_NOTHING ) if args.check else 0
