"""
Runtime garbage collection for the specs plugin's per-note sidecars, plus the `runtime-gc` verb that runs it.

Sidecars under `.runtime/` keep one row per note. The rows of a bug or change that moved on or off its shelf follow
the note to its new place, the job markers included. The dispatch cursors and the stage-lag record are never pruned
by the workers that write them, so a row whose note is found nowhere stays for good: the sweep drops it. It drops no
job marker — `gate-tick` owns those.

A document that got its first further file while it was at work is still a lone file. The same run gives it its folder
once its review and its jobs are over (`doc_folder_commit.py`), one commit per document. In the same way a finished
or reopened asset that was at work when its marks changed goes to its place (`asset_settle.py`), and one that an
operator's commit still waits on has its coordinator woken there.

The same run closes the plugin's own error-ledger incidents whose matter is over (`incident_sweep.py`), and deletes
the empty folder the retired request intake left in the checkout (`request_incoming_migrate.py`).

Every followed or dropped row, moved document, moved asset and deleted folder is journalled as one JSON line under
`.logs/lazy-spec/runtime-gc.jsonl`.

A failure on the moved rows, on one sidecar, on the documents, on the assets or on the folder is recorded in the
summary and never stops the rest; the verb then exits 1, so the daemon records the routine as failed.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_shelves  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_settle  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import coordinator_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_folder_commit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import incident_sweep  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import request_incoming_migrate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The journal every drop is appended to, relative to the repository root.
_JOURNAL = Path(".logs") / "lazy-spec" / "runtime-gc.jsonl"

# waiver: the summary's and the journal line's own wire-shape keys, read by the operator and the tests
_DRY_RUN_KEY = "dry_run"
_SIDECARS_KEY = "sidecars"
_DROPPED_KEY = "dropped"
_ERROR_KEY = "error"
_TIME_KEY = "time"
_SIDECAR_KEY = "sidecar"
_KEY_KEY = "key"
_INCIDENTS_KEY = "incidents"
_FOLDERS_KEY = "folders"
_DOCUMENTS_KEY = "documents"
_ASSETS_KEY = "assets"
_ROWS_KEY = "rows"

# What the journal names as the source of a document that took its folder.
_DOCUMENT_SOURCE = "document-folder"

# What the journal names as the source of a runtime row that followed its note.
_ROW_SOURCE = "moved-rows"

# What the journal names as the source of an asset that went to its place.
_ASSET_SOURCE = "asset-place"

# What the journal names as the source of a deleted intake folder.
_INTAKE_SOURCE = "request-incoming"

# The journal's time stamp precision and the file mode that appends to it.
_TIMESPEC = "seconds"
_APPEND_MODE = "a"


def journal_path(repo: Path) -> Path:
  """
  Locate the runtime-gc journal.

  Args:
    repo: The repository root.

  Returns:
    The path of `<repo>/.logs/lazy-spec/runtime-gc.jsonl`, whether or not it exists.
  """
  return repo / _JOURNAL


def sweep(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Run the daily cleanup of the plugin's runtime and catalog, and report what it changed.

  After a real run the runtime rows of moved notes stand under their present keys and the records nobody needs any
  more are gone. A waiting document that nothing holds has its folder, a finished or reopened asset that nothing
  holds lies at its place, and incidents whose matter is over are closed.

  Guarantees:
    - A failure in one part, such as a sidecar, the documents or the assets, never stops the rest of the sweep.
    - A dry run writes nothing — no sidecar and no journal — and deletes nothing.

  Notes:
    - Unless it is a dry run, commits each document that takes its folder and each asset that moves, lets the
      runtime rows of a moved note follow it, and journals what was followed, dropped, moved or deleted.
    - Unless it is a dry run, wakes the coordinator of a moved asset that an operator's commit still waits on, and
      repeats the failed lookups and wakes its open incidents stand for; a wake queues a job.

  Args:
    repo: The repository root.
    dry_run: When True, report what would be dropped, moved or closed, and write nothing.

  Returns:
    `{"dry_run": <bool>, "sidecars": {<sidecar file name>: {"dropped": [<note key>, ...]}}}`, one entry per
    swept sidecar. `rows`, `folders`, `documents` and `assets` each have the shape of one such entry. `rows` names
    the runtime rows that followed their moved notes, by their former keys, and stays empty on a dry run. `folders`
    names the deleted intake folder. `documents` names the documents that took their folders, by their former paths,
    on a dry run those nothing holds. `assets` names the moved assets by their former folders, on a dry run those
    nothing holds and whose place is free. An entry whose part failed also carries `"error": "<text>"`, and a part
    that failed while working lists nothing, even what it had already dropped or moved. `incidents` lists the keys
    of the incidents the run closed, on a dry run those it judged over.
  """

  # Contract:
  # A failure in one part, such as a sidecar, the documents or the assets, never stops the rest of the sweep, and a
  # dry run writes and deletes nothing.

  # a row whose note moved follows it, so only the rows of vanished notes are left to prune
  rows = _clean(
      repo, _ROW_SOURCE, lambda: [] if dry_run else spec_job_markers.follow_moved(repo), dry_run = dry_run,
  )

  # each owner prunes its own store; the call goes through the module attribute at call time
  pruners: list[tuple[Path, Callable[[], list[str]]]] = [
    (
      coordinator_dispatch.cursor_store_path(repo),
      lambda: coordinator_dispatch.prune_dispatch_cursors(repo, _vanished(repo), dry_run = dry_run),
    ),
    (
      spec_job_markers.stage_lag_path(repo),
      lambda: spec_job_markers.prune_stage_lag(repo, _vanished(repo), dry_run = dry_run),
    ),
  ]

  # one sidecar at a time; a failure is recorded in its own entry and the next sidecar still runs
  sidecars = { path.name: _clean(repo, path.name, prune, dry_run = dry_run) for path, prune in pruners }

  # git ignored the retired intake folder, so nothing but this sweep takes it out of the daemon's checkout
  folders = _clean(
      repo, _INTAKE_SOURCE, lambda: request_incoming_migrate.drop_leftover(repo, dry_run = dry_run),
      dry_run = dry_run,
  )

  # a document held in place by its review or a job takes its folder once both are over
  documents = _clean(
      repo, _DOCUMENT_SOURCE,
      lambda: doc_folder_commit.settle_all(spec_locator.query_settings_root(repo).resolve(), dry_run = dry_run),
      dry_run = dry_run,
  )

  # a finished or reopened asset held in place by a review or a job goes to its place once both are over
  assets = _clean(
      repo, _ASSET_SOURCE,
      lambda: _settle_assets(repo, dry_run = dry_run),
      dry_run = dry_run,
  )

  # the incidents go last, judged against the tree as it stands
  incidents = incident_sweep.sweep(repo, dry_run = dry_run)
  return {
      _DRY_RUN_KEY: dry_run, _ROWS_KEY: rows, _SIDECARS_KEY: sidecars, _FOLDERS_KEY: folders,
      _DOCUMENTS_KEY: documents, _ASSETS_KEY: assets, _INCIDENTS_KEY: incidents,
  }


def _clean(repo: Path, source: str, drop: Callable[[], list[str]], *, dry_run: bool) -> dict[str, list[str] | str]:
  """
  Run one part of the sweep and answer its outcome, a failure included, as an entry of the summary.

  Args:
    repo: The repository root.
    source: The name the journal gives the part.
    drop: The part; it returns the keys it dropped or moved.
    dry_run: When True, journal nothing; otherwise what the part dropped or moved is journalled.

  Returns:
    The part's summary entry: the dropped or moved keys, and the error text when it failed.
  """
  entry: dict[str, list[str] | str] = { _DROPPED_KEY: [] }
  try:
    dropped = drop()
    entry[_DROPPED_KEY] = dropped
    if not dry_run:
      _journal(repo, source, dropped)
  # waiver: the sweep's per-part error boundary — one failing part must not stop the others
  except Exception as error:  # pylint: disable=broad-exception-caught
    entry[_ERROR_KEY] = f"{type(error).__name__}: {error}"
  # a refused content root is a `BaseException` the broad catch above lets through
  except spec_paths.VaultRootError as error:
    entry[_ERROR_KEY] = f"{type(error).__name__}: {error}"
  return entry


def _settle_assets(repo: Path, *, dry_run: bool) -> list[str]:
  """
  Move every asset that is not at its place and that nothing holds.

  The coordinator of a moved asset that an operator's commit still waits on is woken at the new place.

  Args:
    repo: The repository root.
    dry_run: When True, name the assets, and move and wake nothing.

  Returns:
    The former folder of each moved asset, relative to the settings root; on a dry run, of each asset nothing holds
    and whose place is free.

  Raises:
    subprocess.CalledProcessError: When git fails.
    OSError: When a file cannot be read, moved or written, or git or the core CLI cannot be run.
    ValueError: When the settings or a release plan's stored conditions cannot be read.
    RuntimeError: When a note's language cannot be resolved.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
    scaffold_asset.ScaffoldRefusal: When no template of a new shelf's note resolves.
    WorkerTerminated: When a SIGTERM arrived while a move was being made, in a worker that holds terminations.
  """
  settings_root = spec_locator.query_settings_root(repo).resolve()

  # the commits are read before the move, because none is found by the new path
  edited = [] if dry_run else coordinator_dispatch.find_all_unseen_edits(
      repo.resolve(), asset_settle.find_all_misplaced(settings_root))

  # a move may fail after others have landed, and those are woken all the same
  try:
    return asset_settle.settle_all(settings_root, dry_run = dry_run)
  finally:
    coordinator_dispatch.wake_moved(repo.resolve(), edited)


def _vanished(repo: Path) -> Callable[[str], bool]:
  """
  Build the predicate that selects a sidecar row whose note no longer exists.

  Args:
    repo: The repository root the note keys are relative to.

  Returns:
    A predicate that is True for a note key naming no path under `repo`, the shelves of finished assets included.
  """
  return lambda key: asset_shelves.locate(repo, repo / key) is None


def _journal(repo: Path, sidecar: str, keys: list[str]) -> None:
  """
  Append one journal line per dropped key.

  Args:
    repo: The repository root.
    sidecar: The sidecar file name, or the name of the other part, the keys were dropped from.
    keys: The dropped note keys or folder paths.

  Raises:
    OSError: The journal could not be created or appended to.
  """
  # guard: nothing dropped leaves the journal untouched, not even created
  if not keys:
    return

  # one JSON object per line, all stamped with the same UTC time
  path = journal_path(repo)
  path.parent.mkdir(parents = True, exist_ok = True)
  now = datetime.now(UTC).isoformat(timespec = _TIMESPEC)
  with path.open(_APPEND_MODE, encoding = "utf-8") as handle:
    for key in keys:
      handle.write(json.dumps({ _TIME_KEY: now, _SIDECAR_KEY: sidecar, _KEY_KEY: key }) + "\n")


def main(argv: list[str]) -> int:
  """
  Run `sweep` from the command line and print its summary as JSON.

  Guarantees:
    - The exit code is 1 when a part of the sweep reports an error, so the daemon records the routine as failed.

  Notes:
    - Changes the catalog and the runtime records as `sweep` does.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--repo` names
      a directory inside the repository (default: `$LAZY_REPO_ROOT`, then the working directory); the run works in
      the root of the checkout that directory sits in.

  Returns:
    Exit code: `1` when a part of the sweep failed, `0` otherwise.

  Raises:
    SystemExit: When the command line cannot be parsed, or asks for help.
  """

  # Contract:
  # The exit code MUST be 1 when a part of the sweep reports an error, so the daemon records the routine as
  # failed.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs runtime-gc")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--repo", default = None)
  args = parser.parse_args(argv)

  # the whole summary goes to stdout; a failed part turns the exit code red; the repo is the checkout `--repo`,
  # else `$LAZY_REPO_ROOT`, else the cwd sits in
  summary = sweep(spec_locator.query_repo_root(args.repo), dry_run = args.dry_run)
  print(json.dumps(summary))
  parts = ( summary[_ROWS_KEY], *summary[_SIDECARS_KEY].values(), summary[_FOLDERS_KEY], summary[_DOCUMENTS_KEY],
            summary[_ASSETS_KEY] )
  return 1 if any(_ERROR_KEY in entry for entry in parts) else 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
