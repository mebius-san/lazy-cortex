"""
Settling of the dead launch jobs whose halt is over.

A launch job that dies halts its note, and its bundle is left unconsumed while the halt stands, which keeps the job's
incident in the core error ledger open. Once the note goes on, nobody comes back to that bundle. This worker finds the
bundles whose matter is over and retires them, and retiring a dead job closes its incident.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterator, Mapping


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import coordinator_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import gate_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import gate_tick  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import note_explainers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import HaltReason, HistoryEvent, JobMarker, SpecHaltKey  # noqa: E402


# The core job store under the repository root, and the marker files that say a dead bundle was already let go.
_JOBS_BASE = ".experts/.jobs"
_SETTLED_MARKERS = ( "CONSUMED", "CANCELLED" )

# The names of the two parts a halt reason carries, and the pattern that reads them back off a history row.
_JOB_ID = "job_id"
_LABEL = "label"
_DIED = re.compile(
    r"(?<!\S)" + re.escape(HaltReason.JOB_DIED)
    .replace(re.escape(f"{{{_JOB_ID}}}"), rf"(?P<{_JOB_ID}>\S+)")
    .replace(re.escape(f"{{{_LABEL}}}"), rf"(?P<{_LABEL}>.+?)"),
)


def settle_dead_jobs(repo: Path, entries: Mapping[str, Mapping[str, dict | list | str | None]]) -> list[str]:
  """
  Retire every dead launch job whose halt is over.

  Guarantees:
    - Never retires a dead job that an existing note still waits for: the job it tracks as active, or a job that
      halted it while it stays halted, neither released nor cancelled, with no other job of the same label recorded.
    - Never retires a dead job that no judged note accounts for, either by the deaths its row records or its history
      names or, for a note that is gone, by the jobs its row records.
    - A note that cannot be judged never stops the judging of the others, and its key is returned.

  Notes:
    - A death a row records leaves the row once its bundle is retired, by this pass or by anyone else. A bundle
      that could not be retired keeps its death in the row, and the next pass tries it again.

  Args:
    repo: The repository root.
    entries: The job-marker rows to judge, each keyed by its note's repo-relative path.

  Returns:
    The keys of the notes that could not be judged, sorted; empty when every note was. `.experts/.jobs` alone when
    the job store cannot be listed: the error goes to stderr and nothing is settled.
  """

  # Contract:
  # A dead job that an existing note still waits for is NEVER retired. A note waits for the job it
  # tracks as active, and for a job that halted it while the note stays halted, is neither released
  # nor cancelled, and records no other job of the same label.

  # Contract:
  # A dead job that no judged note accounts for is NEVER retired. A note accounts for the deaths its
  # row records and for those its history names; a note that is gone accounts for the jobs its row records.

  # Contract:
  # A note that cannot be judged NEVER stops the judging of the other notes, and its key is returned
  # to the caller.

  failed: list[str] = []

  # a job store that cannot be listed leaves every dead job for the next pass
  try:
    dead = _find_dead_jobs(repo)
  except OSError as error:
    sys.stderr.write(f"dead-jobs: {_JOBS_BASE}: {type(error).__name__}: {error}\n")
    return [ _JOBS_BASE ]

  # one note at a time, so that a failure in one stays its own
  for key in sorted(entries):
    # guard: with no dead job unsettled and none in the row, the note owes nothing
    if not dead and not entries[key].get(JobMarker.DEAD_JOBS):
      continue
    try:
      for job_id in _list_settled_jobs(repo / key, entries[key]):
        # an id names one bundle, taken out so that a second note never retires it again
        for expert in dead.pop(job_id, ()):
          gate_dispatch.consume_stale_job(repo, expert, job_id)
      _drop_settled(repo, repo / key)
    # waiver: the per-note error boundary — one note that cannot be judged must not stop the rest
    except Exception as error:  # pylint: disable=broad-exception-caught
      sys.stderr.write(f"dead-jobs: {key}: {type(error).__name__}: {error}\n")
      failed.append(key)
  return failed


def _find_dead_jobs(repo: Path) -> dict[str, list[str]]:
  """
  Find the dead jobs nobody has retired yet.

  Args:
    repo: The repository root.

  Returns:
    The experts holding such a bundle, by job id.

  Raises:
    OSError: If the job store cannot be listed.
  """
  found: dict[str, list[str]] = {}
  root = repo / _JOBS_BASE

  # guard: no job store, so no job
  if not root.is_dir():
    return found

  # every bundle sits under its expert; a stray file in the store holds none
  for expert in root.iterdir():
    for bundle in expert.iterdir() if expert.is_dir() else ():
      if _is_unretired(bundle):
        found.setdefault(bundle.name, []).append(expert.name)
  return found


def _is_unretired(bundle: Path) -> bool:
  """
  Tell whether a job bundle holds a dead job nobody has retired yet.

  Args:
    bundle: The job's bundle directory, which may not exist.

  Returns:
    True for the bundle of a dead job that was neither consumed nor cancelled.
  """
  return (bundle / gate_tick.JOB_MARKER_DEAD).is_file() \
      and not any((bundle / marker).exists() for marker in _SETTLED_MARKERS)


def _drop_settled(repo: Path, note: Path) -> None:
  """
  Take the deaths whose bundles are retired off a note's row.

  Args:
    repo: The repository root.
    note: The note whose row is brought up to date.

  Raises:
    OSError: If the job-marker sidecar cannot be read or written.
  """
  recorded = spec_job_markers.read(repo, note)[JobMarker.DEAD_JOBS]

  # guard: a row that records no death is not rewritten
  if not isinstance(recorded, list):
    return

  # the bundles are asked, not the retire calls of this pass: a call that failed says nothing
  kept = [ job for job in recorded
           if _is_unretired(repo / _JOBS_BASE / job[JobMarker.EXPERT] / job[JobMarker.JOB_ID]) ]
  if kept != recorded:
    spec_job_markers.update(repo, note, { JobMarker.DEAD_JOBS: kept or None })


def _list_settled_jobs(note: Path, entry: Mapping[str, dict | list | str | None]) -> Iterator[str]:
  """
  List the dead jobs of one note whose halt is over.

  Args:
    note: The status note, which may no longer exist.
    entry: The note's job-marker row.

  Yields:
    The id of each such job.

  Raises:
    OSError: If the note cannot be read.
    UnicodeDecodeError: If the note is not valid UTF-8.
    KeyError: If a job recorded in the row lacks a field the judging needs.
  """

  # Domain(spec.lifecycle):
  # # A dead launch job is settled when its asset goes on
  # A launch job that died halts its asset, and its failure stays reported for as long as the asset stands still
  # because of it. The failure is over when the operator lifts the halt, when another job of the same launch step
  # was started in place of the dead one, when the asset was released or cancelled, or when it is gone. Every launch
  # job that died on an asset is kept on record beside it, so a job is settled even after later jobs took its place
  # in the record of the last one. An asset's history written by an earlier version names the dead job itself, and
  # such a line counts as that record. A job the asset still waits for is never settled.

  deaths = entry.get(JobMarker.DEAD_JOBS)
  deaths = [ job for job in deaths if isinstance(job, dict) ] if isinstance(deaths, list) else []
  recorded = [
      job for job in ( entry.get(JobMarker.ACTIVE_JOB), entry.get(JobMarker.LAST_JOB) ) if isinstance(job, dict)
  ]

  # a note that is gone has no history left; the jobs its row still records are all that is known
  if not note.is_file():
    yield from ( str(job[JobMarker.JOB_ID]) for job in [ *recorded, *deaths ])
    return
  text = spec_paths.read_text(note)
  values, fm_end = flip_gate.parse_frontmatter(text)
  is_free = not flip_gate.is_true(values, SpecHaltKey.HALTED) or coordinator_dispatch.is_closed(note)
  active = entry.get(JobMarker.ACTIVE_JOB)
  tracked = active.get(JobMarker.JOB_ID) if isinstance(active, dict) else None

  # the deaths the row records, and those a history written by an earlier version names; a dead coordinator job's
  # warning reads alike there and is no launch job
  known = [ ( str(job[JobMarker.JOB_ID]), job[JobMarker.CHECKBOX] ) for job in deaths ]
  for row in gate_tick.history_rows(text[fm_end:]):
    died = _DIED.search(row)
    if died is not None and row in note_explainers.history_fragments(HistoryEvent.HALTED, reason = died[0]):
      known.append(( died[_JOB_ID], died[_LABEL] ))

  # each death is over once the note is free or another job of the same label took its place
  for job_id, label in known:
    # guard: the job the note still tracks is not over
    if job_id == tracked:
      continue
    if is_free or any(
        job[JobMarker.CHECKBOX] == label and job[JobMarker.JOB_ID] != job_id for job in recorded
    ):
      yield job_id
