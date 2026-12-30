"""
Closing of the error-ledger incidents this plugin opened whose matter is over.

An incident is normally closed by the success of the very step that failed. When that step never runs again, because
its document was deleted, its asset is finished or another plugin took it over, nothing would close it. Each open incident
is therefore judged, from the repository as it stands, on whether its matter is over; the incidents of jobs that could
not be cancelled are left to the worker that opens them.
"""
from __future__ import annotations

import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable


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
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import error_report  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import set_stage  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import JobMarker, PluginIncident, SpecHaltKey, SpecKey  # noqa: E402


_MD_SUFFIX = ".md"

# The families whose failed step only had to tell somebody: the sweep runs it again, and the step itself closes the
# incident once it goes through.
RETRIED = frozenset({
    PluginIncident.WAKE, PluginIncident.CLOSE_OWNER_WAKE, PluginIncident.RELEASE_LOOKUP,
    PluginIncident.WAITING_OWNERS, PluginIncident.CASCADE_LOOKUP,
})


def sweep(repo: Path, *, dry_run: bool = False) -> list[str]:
  """
  Close every remembered incident whose matter is over.

  Guarantees:
    - A dry run closes no incident and repeats no failed lookup or wake.
    - An incident whose judging raises stays open, is named on stderr and never stops the others.

  Notes:
    - Unless it is a dry run, a lookup that failed earlier runs again, which wakes whoever it finds, and so does the
      failed wake of a released or cancelled asset.
    - Unless it is a dry run, the incidents of jobs that could not be cancelled are closed too once their jobs are
      settled.

  Args:
    repo: The repository root.
    dry_run: When True, report the incidents that would be closed, and close, look up and wake nothing.

  Returns:
    The sorted keys of the incidents the run closed; on a dry run, those of the incidents judged over, which leaves
    out what only a repeated lookup or wake or a job's settling could close.
  """

  # Domain(spec.lifecycle):
  # # A reported failure ends when there is nothing left to act on
  # A failure is reported once and stays reported until it is cleared, usually by the same step going through later.
  # Some steps never come again: the document was deleted or renamed, the asset was released or cancelled, the
  # halted asset was let go on, the review ended, the failed work passed to another plugin that reports for itself.
  # Such a report has nobody left to act on it, so once a day every open report is judged against the catalog as it
  # stands and the settled ones are closed. Where the failed step only had to tell somebody of a change, it is tried
  # again instead, so the telling is late rather than lost.

  # Contract:
  # A dry run closes no incident and repeats no failed lookup or wake.

  # Contract:
  # An incident whose judging raises stays open, is named on stderr and NEVER stops the others.

  # what stands open before anything is judged
  opened = _find_open(repo)

  # the job families are settled together by the worker that opens them
  if not dry_run:
    coordinator_dispatch.close_settled_cancel_incidents(repo)

  # every other family is judged one incident at a time
  over: list[str] = []
  for family, judge in JUDGES.items():
    for incident in error_report.find_all_open_incidents(repo, family):
      try:
        if judge(repo, incident.removeprefix(family)):
          over.append(incident)
          if not dry_run:
            error_report.resolve_marked(repo, incident)
        elif family in RETRIED and not dry_run:
          coordinator_dispatch.retry_failed_wake(repo, incident)
      # waiver: the per-incident boundary — an incident that cannot be judged stays open and never stops the others
      except ( Exception, spec_paths.VaultRootError ) as error:
        sys.stderr.write(f"incident-sweep: {incident}: left open: {type(error).__name__}: {error}\n")

  # a real run answers with what is no longer open, whichever of the ways closed it
  return sorted(over if dry_run else opened - _find_open(repo))


def _find_open(repo: Path) -> set[str]:
  """
  Find every incident this plugin remembers as open.

  Args:
    repo: The repository root.

  Returns:
    The keys of the open incidents of all families.
  """
  families = ( *JUDGES, PluginIncident.JOB_CANCEL, PluginIncident.JOB_STATE )
  return { incident for family in families for incident in error_report.find_all_open_incidents(repo, family) }


def _is_gone(repo: Path, subject: str) -> bool:
  """
  Tell whether the document or folder an incident is about no longer exists.

  Args:
    repo: The repository root.
    subject: The repo-relative path.

  Returns:
    True when nothing is there.
  """
  return not (repo / subject).exists()


def _is_finished(repo: Path, subject: str) -> bool:
  """
  Tell whether an asset is gone, released or cancelled.

  Args:
    repo: The repository root.
    subject: The status note's repo-relative path.

  Returns:
    True when nothing is left to do on the asset, one that is gone included.
  """
  note = repo / subject
  return not note.is_file() or coordinator_dispatch.is_closed(note)


def _is_note_finished(repo: Path, subject: str) -> bool:
  """
  Tell whether the asset a job belonged to is gone, released or cancelled.

  Args:
    repo: The repository root.
    subject: The status note's repo-relative path followed by the job.

  Returns:
    True when nothing is left to do on the asset.
  """
  return _is_finished(repo, _read_note_path(subject))


def _is_halt_over(repo: Path, subject: str) -> bool:
  """
  Tell whether the asset halted by a refused result goes on, or is finished.

  Args:
    repo: The repository root.
    subject: The status note's repo-relative path followed by the job.

  Returns:
    True when the asset is no longer halted.
  """
  note = _read_note_path(subject)
  return _is_finished(repo, note) or not flip_gate.is_true(
      flip_gate.parse_frontmatter(spec_paths.read_text(repo / note))[0], SpecHaltKey.HALTED,
  )


def _is_lag_over(repo: Path, subject: str) -> bool:
  """
  Tell whether a document reported as left at `draft` was promoted, or its asset is finished.

  Args:
    repo: The repository root.
    subject: The status note's repo-relative path followed by the document's name.

  Returns:
    True when the document is gone or no longer lags its approval, or nothing is left to do on the asset.
  """
  note = _read_note_path(subject)
  doc = doc_paths.locate((repo / note).parent, subject.removeprefix(f"{note}/"))
  return _is_finished(repo, note) or not doc.is_file() or not set_stage.is_stage_lagging(doc)


def _read_note_path(subject: str) -> str:
  """
  Read the note's path off an incident subject that names a note and then what of it failed.

  Args:
    subject: The subject, `<note path>/<rest>`.

  Returns:
    The note's repo-relative path.

  Raises:
    ValueError: When the subject names no note followed by anything.
  """
  return subject[:subject.index(f"{_MD_SUFFIX}/") + len(_MD_SUFFIX)]


def _is_stamp_gone(repo: Path, subject: str) -> bool:
  """
  Tell whether an un-cancelled asset's last job no longer carries the cancellation's stamp.

  Args:
    repo: The repository root.
    subject: The status note's repo-relative path.

  Returns:
    True when the stamp, or the asset, is gone, and when the asset is cancelled again.
  """
  # judging changes nothing: a sidecar that is no store is left for the next worker that writes it
  return _is_finished(repo, subject) or not spec_job_markers.is_retired_by_cancel(
      spec_job_markers.read(repo, repo / subject, set_aside = False)[JobMarker.LAST_JOB],
  )


def _is_review_over(repo: Path, subject: str) -> bool:
  """
  Tell whether a document is no longer under review.

  Args:
    repo: The repository root.
    subject: The document's repo-relative path.

  Returns:
    True when the document is gone or its review has ended.
  """
  return _is_gone(repo, subject) or not flip_gate.is_true(
      flip_gate.parse_frontmatter(spec_paths.read_text(repo / subject))[0], SpecKey.REVIEW_ACTIVE,
  )


# The judge of every family but the two job families, which `sweep` settles through the worker that opens them. A
# judge takes the repository root and the incident's subject and answers whether the matter is over. A family is
# opened only when it is listed here.
JUDGES: dict[str, Callable[[Path, str], bool]] = {
    # a folder is what an earlier version named here, and it is nobody to wake
    PluginIncident.WAKE: lambda repo, note: not (repo / note).is_file(),
    PluginIncident.CLOSE_OWNER_WAKE: _is_gone,
    # an asset in play again is awaited anew, and its next release wakes whoever waits
    PluginIncident.WAITING_OWNERS: lambda repo, note: not coordinator_dispatch.is_closed(repo / note),
    PluginIncident.CASCADE_LOOKUP: _is_gone,
    PluginIncident.RELEASE_LOOKUP: _is_gone,
    PluginIncident.REQUIRES_DISPATCH: _is_finished,
    PluginIncident.REQUIRES_APPLY: _is_finished,
    PluginIncident.LANDING_REFUSED: _is_halt_over,
    PluginIncident.COHERENCE_APPLY: _is_note_finished,
    PluginIncident.SPLIT_APPLY: _is_note_finished,
    PluginIncident.JOB_INPUT: _is_note_finished,
    PluginIncident.STAGE_LAG: _is_lag_over,
    PluginIncident.UNCANCEL_STAMP: _is_stamp_gone,
    PluginIncident.REVIEW_REWAKE: _is_review_over,
    PluginIncident.SIDECAR_CORRUPT: lambda repo, name: not spec_job_markers.has_set_aside(repo, name),
    # an earlier version synced the units; a sync that still fails is reported afresh by the plugin that syncs them
    PluginIncident.UPSTREAM_SYNC: lambda _repo, _unit: True,
    PluginIncident.ASSET_PLACE: lambda repo, note: not (repo / note).is_file()
                                or not asset_settle.is_misplaced((repo / note).parent),
    # the next commit that repaints an icon closes it, so its matter is never over by itself
    PluginIncident.ICON_REPAINT: lambda _repo, _subject: False,
}
