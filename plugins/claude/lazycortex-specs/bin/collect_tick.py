"""Postman sweep for the specs job-marker sidecar: run gate-tick on every note with recorded work.

A finished expert job leaves its terminal marker (`DONE` / `DEAD` / `CANCELLED`) inside
`.experts/.jobs/<expert>/<job_id>/` — a path outside every asset folder, so the md-scan
`lazy-spec.gate-tick` routine (gated on the note's own directory changing) never fires on it: the
note's folder is untouched when a job finishes. This worker is the delivery channel, the specs-side
analog of `lazycortex-review`'s `collect-tick`: each tick it reads the sidecar rows
(`spec_job_markers.entries`) and runs the same per-note `gate_tick` poll in-process for every note
still carrying a marker or a pending wake. A note whose poll leaves a `job-done`, `tick-pending` or `edit-moved`
wake raised gets the coordinator dispatched on it directly, with no git item — no commit carries such a wake, so
nothing else would deliver it. A recorded bug or change that is not at its place, and that nothing holds, is moved
there at the end of the pass, and that move is committed.

The same pass retires the dead launch jobs whose halt is over (`dead_jobs.py`), which closes their incidents.

A row whose note file no longer exists is stale runtime scratch: the polling skips it silently, and a dead job it
records is still retired. A note whose poll or wake fails, or whose dead jobs cannot be judged, is logged to stderr
and folded into the summary's `error` field without stopping the rest of the pass (the error-ledger contract — a
failed sweep must not report success via exit 0). A job store that cannot be listed is reported the same way.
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
import asset_settle  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import coordinator_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import dead_jobs  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import gate_tick  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import JobMarker, TickAction  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# waiver: 'notes'/'ticked'/'dispatched'/'error' are this sweep's own wire-shape keys, mirroring the review
# sibling's 'files'/'dispatched'/'error' summary shape
_NOTES_KEY = "notes"
_TICKED_KEY = "ticked"
_DISPATCHED_KEY = "dispatched"
_ERROR_KEY = "error"

# What the error text names when the rows of moved notes could not follow them
_MOVED_ROWS = "rows of moved notes"
# The raised wakes no commit carries, so this sweep delivers them itself
_SWEEP_WAKES = frozenset({ JobMarker.JOB_DONE, JobMarker.TICK_PENDING, JobMarker.EDIT_MOVED })


def collect_tick(repo: Path) -> dict:
  """
  Poll every recorded note once, wake the coordinator on a raised wake no commit carries, and report counts.

  Guarantees:
    - A failure on one note, in its poll, its wake or the judging of its dead jobs, never aborts the sweep; every
      other recorded note is still handled, and the returned `error` field names the failed note.

  Notes:
    - Retires the dead launch jobs whose halt is over, which closes their incidents.
    - Moves the runtime rows of a note that moved since they were written.
    - Moves a recorded asset that is not at its place there and commits the move, unless something holds it, its note
      failed in this sweep or an operator's commit on it still waits for dispatch.

  Args:
    repo: Absolute path to the repository root.

  Returns:
    `{"notes": N, "ticked": M, "dispatched": D}` — N is the number of rows whose note existed and
    whose poll completed, M is how many of those polls reported a non-noop action, D is how many
    notes had their coordinator dispatched on a raised wake no commit carries. Carries an additional
    `"error"` field summarizing the failures when one or more polls, sidecar re-reads or dispatches raised, when
    a note's dead jobs could not be judged, or when the job store could not be listed.

  Raises:
    OSError: If the job sidecar cannot be read for a reason other than its absence when the sweep lists its rows.
  """

  # Contract:
  # A failure on one note NEVER aborts the sweep, whether the note fails to be polled, to be woken,
  # or to have its dead jobs judged. Every other recorded note is still handled, and the returned
  # `error` field names the failed note rather than the failure being swallowed.

  swept = 0
  ticked = 0
  dispatched = 0
  failed: list[str] = []

  # a note that moved in another checkout left its rows behind here, and they go after it first
  try:
    spec_job_markers.follow_moved(repo)
  # waiver: a sidecar that cannot be rewritten must not keep the other rows from being polled
  except Exception as error:
    # a job sidecar that cannot be read at all refuses the sweep below, with its own error alone
    spec_job_markers.entries(repo)
    sys.stderr.write(f"collect-tick: {_MOVED_ROWS}: {error}\n")
    failed.append(_MOVED_ROWS)
  recorded = sorted(spec_job_markers.entries(repo))

  # one gate-tick poll per recorded row; rows exist only while a job or a wake is live, so an
  # idle repo costs one sidecar read and nothing else
  for key in recorded:
    note = repo / key

    # guard: stale row for a deleted note — runtime scratch, skipped silently and uncounted
    if not note.is_file():
      continue
    try:
      result = gate_tick.gate_tick(note)
    # waiver: this sweep's per-note error boundary — one bad note must not stop the rest
    except Exception as error:
      sys.stderr.write(f"collect-tick: {key}: {error}\n")
      failed.append(key)
      continue
    swept += 1
    if result.get(TickAction.ACTION) != TickAction.NOOP:
      ticked += 1

    # no commit carries a job-done, tick-pending or edit-moved wake, so the sweep wakes the coordinator itself
    try:
      # guard: only a wake no commit carries is this sweep's to deliver; a declined wake rides a
      # commit, or turns into tick-pending when the retired coordinator job left a ticked launch row
      if spec_job_markers.read(repo, note).get(JobMarker.PENDING_WAKE) not in _SWEEP_WAKES:
        continue
      woken = coordinator_dispatch.coordinator_dispatch(note, {}, swept_wake = True)
    # waiver: this sweep's per-note error boundary — one failed wake must not stop the rest
    except Exception as error:
      sys.stderr.write(f"collect-tick: {key}: {error}\n")
      failed.append(key)
      continue
    if woken.get(TickAction.ACTION) == TickAction.DISPATCHED:
      dispatched += 1

  # the polls above may have let jobs go, so the dead ones are judged on the rows as they stand now
  failed.extend(key for key in dead_jobs.settle_dead_jobs(repo, spec_job_markers.entries(repo)) if key not in failed)

  # an asset whose marks changed while a job or a review held it goes to its place once nothing does; one with an
  # operator's commit nobody has judged yet waits, because its wake is found by the present path
  waiting: list[Path] = []
  for key in recorded:
    note = repo / key

    # guard: a vanished note has no asset, and one that failed above is judged by the next sweep
    if not note.is_file() or key in failed:
      continue
    try:
      if asset_settle.is_misplaced(note.parent) and \
          not coordinator_dispatch.find_all_unseen_edits(repo, [ note.parent ]):
        waiting.append(note.parent)
    # waiver: this sweep's per-note error boundary — one unreadable note must not stop the rest
    except Exception as error:
      sys.stderr.write(f"collect-tick: {key}: {error}\n")
      failed.append(key)
  asset_settle.settle_quietly(waiting)

  # the "error" field is additive — a clean sweep's summary stays exactly the three counters
  summary: dict[str, int | str] = { _NOTES_KEY: swept, _TICKED_KEY: ticked, _DISPATCHED_KEY: dispatched }
  if failed:
    summary[_ERROR_KEY] = f"{len(failed)} note(s) failed to tick: {', '.join(failed)}"
  return summary


def main(argv: list[str]) -> int:
  """
  Run `collect_tick` from the command line and print its summary.

  Args:
    argv: Command-line arguments, excluding the program name; `--repo` names a directory inside the repository
      (default: `$LAZY_REPO_ROOT`, then the working directory); the sweep covers the root of the checkout that
      directory sits in.

  Returns:
    Exit code: `0` when nothing failed; `1` when at least one note failed to tick, a note's dead jobs could not be
    judged or the job store could not be listed, or when the job sidecar cannot be read or set aside, in which case
    one line naming the sidecar and the error goes to stderr and nothing is printed to stdout.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs collect-tick")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--repo", default = None)
  args = parser.parse_args(argv)

  # resolve the checkout `--repo`, else `$LAZY_REPO_ROOT`, else the cwd sits in, then run the sweep; only the three
  # counters are printed — the error detail already went to stderr line by line
  repo = spec_locator.query_repo_root(args.repo)
  try:
    summary = collect_tick(repo)
  # a job sidecar that cannot be read, or set aside, lists no note to poll; the sweep is refused with its error
  except OSError as error:
    sys.stderr.write(
        f"collect-tick: {spec_job_markers.sidecar_path(repo).name}: {type(error).__name__}: {error}\n",
    )
    return 1
  print(json.dumps({ key: summary[key] for key in ( _NOTES_KEY, _TICKED_KEY, _DISPATCHED_KEY ) }))
  return 1 if _ERROR_KEY in summary else 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
