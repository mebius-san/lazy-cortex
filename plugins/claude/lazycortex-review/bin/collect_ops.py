"""Postman for finished expert jobs: wake the coordinator, land payloads on demand.

`collect-tick` (the routine sweep) walks `<repo>/.experts/.jobs/<expert>/<job_id>/` for
DONE-and-not-CONSUMED job bundles and, per target document, clears the runtime `active_job`
marker, raises the `job-done` pending wake, and dispatches the coordinator directly.
The sweep lands and commits only through `review_continuation`, for a document whose next move it sets out to
make itself. Otherwise the landing happens inside the coordinator's own wake, via `collect-job`: payloads are
applied via `reapply.reapply`, the `active_job` marker is cleared, the document is written,
and only then is each applied job consumed — a failed write consumes nothing. The
coordinator's single `commit-doc` carries payload and settle together — `collect-job` itself
never commits and raises no wake. This module
carries no scheduling judgment:
a `DEAD` job, a job still pending, or a job already `CONSUMED` is left exactly as found for
whoever dispatched it to decide what happens next.

Request-payload fields this module reads (written by the job's dispatcher; `mode` is the
same structural field `payload.build_request` already writes — `"main"` for a full-document
payload, `"validation"` / `"terminal"` for a section-writer payload):

    {
      "_target_file": "<absolute path of the reviewed document>",
      "mode":       "main" | "validation" | "terminal",
      "expert":     "<dispatch name of the section-owning writer>",  # required when mode != "main"
      "section_id": "<section id>",                                  # required when mode != "main"
      "section":    "<H1 section title>",                            # optional; defaults from `section_id`
      "position":   "top" | "bottom",                                # optional; defaults to bottom
      "may_fix_source": true                                         # a validator of a class that allows it
    }

Response-payload fields this module reads (the agent's `response.json`):

    {
      "outcome": "edited" | "empty" | "error",
      "result": [{"path": "result/<document>"}, {"path": "result/<attachment>"}, ...],
                # required when outcome == "edited"
      "plan_verdict": "sufficient" | "new-plan",
                # required of a `main` job on a document of a report class; ignored elsewhere
      "validation_verdict": "fix-document" | "fix-source"
                # optional on a `validation` job, `fix-document` when absent; ignored elsewhere
    }

A report class's `main` job whose `plan_verdict` is absent or neither value is retired under `failed` with nothing
of it landed. The verdict of the last such job the landing applies is stored as the document's `verdict` job marker
under the document's repository root, in the same write that clears `active_job` when the collect's repository is
that root.

A `validation` job whose `validation_verdict` is neither value, or is `fix-source` while its request carries no
`may_fix_source: true`, its outcome is not `edited` or its section holds no finding, is retired under `failed` with
nothing of it landed. The section of every applied validation job joins the document's `source_sections` job marker
on `fix-source` and leaves it otherwise.

The first `result` entry is the job's own document. Every further entry is an attachment — accepted on
`mode == "main"` only; any other mode's extra entries are dropped with a line on stderr. The landing puts an
attachment beside that document under the entry's own basename, unless the document is a spec catalog document
(its frontmatter carries `spec_role`): then each attachment lands where the `lazycortex-specs` verb
`attachment-place` places it, in a folder under the document's folder or beside the document, and the document's
links follow it. A spec document whose placement cannot be had lands its attachments beside it, with a stderr line.

Only `outcome == "edited"` jobs carry content to apply. An `outcome == "empty"` job — a
writer that finished with nothing to change — is consumed without touching the document, so
the round still closes within one sweep. An `edited` job whose result cannot be applied — a
malformed request or response, or a result that cannot be parsed or landed — is retired
(consumed) and named under `failed` with its reason, so the caller decides the turn. A bundle
whose files cannot be read right now (`OSError`) is left uncollected and unconsumed for a later
pass. A writer's job (its request names a `mode`) that ended in `error` is retired under `failed` unless a
later job replaced it, and any other outcome than `edited` / `empty` is left uncollected.
In the sweep, a finished bundle whose own request can never be used (not a request object, or naming a
target that cannot be turned into a path) is retired and named once in the sweep's `error`,
while a finished bundle whose `response.json` can never be read as a response object is named
in the sweep's `error` and handed to the coordinator, whose landing retires it
under `failed`; and a job whose attachment cannot be put in place lands nothing and is retired
under `failed`, unless its attachments cannot all be put back to their earlier state: that job stays finished and
unconsumed and is named under `unfinished`. Before anything is written, git is asked once about every file an
attachment would replace, and each must be tracked and unmodified, or its name must be new; a job with an attachment
over any other file writes nothing and is retired under `failed`, its reason naming each such path, while the other
jobs still land. A job whose bundle files could not be read ahead of the landing adds no path to that question: it is
held back, unconsumed, for a later pass. Only git that cannot be asked, or a document whose folder is not inside the
repository, refuses the landing, and then nothing is written. Nothing is stored between landings.
A bundle already consumed, dead or cancelled is never read as work again, by the sweep or by the landing.

Jobs are consumed through the core CLI only, in the order they were applied. A consume that core refuses makes the
landing take the unconsumed jobs' results out of the document again and end with the reason, so a job's result is in
the document if and only if the job is consumed, and the next landing lands the rest. Attachments are written
whole or not at all.
"""
from __future__ import annotations

from typing import NamedTuple

import argparse
import contextlib
import json
import os
import subprocess
import sys
import unicodedata
from pathlib import Path, PurePosixPath

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import Final

  import re
  from collections.abc import Callable, Collection, Mapping


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_locator as _review_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import atomic_io as _atomic_io  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import core_settings as _core_settings  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_class as _doc_class  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import finalize as _finalize  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import git_ops as _git_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import job_markers as _job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_error_report as _error_report  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# waiver: `import parser` is the local sibling parser.py, not the removed stdlib `parser` module
import parser as _parser  # noqa: E402  # pylint: disable=import-error,wrong-import-position,deprecated-module
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import payload as _payload  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
import review_coordinator_dispatch as _coordinator_dispatch  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_part_landing as _part_landing  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_parts as _parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# the two modules name each other, so each reads the other's members only when called, never at import
# pylint: disable-next=import-error,wrong-import-position
import review_continuation as _continuation  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from review_termination_hold import TerminationHold, WorkerTerminated  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_spec_doc as _spec_doc  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import size_gate as _size_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_stall as _review_stall  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from keys import (  # noqa: E402  # pylint: disable=import-error,wrong-import-position
    Bucket, CoreCommand, EnvVar, JobFile, JobKey, JobMarker, JobStatus, Outcome, Paths, Phase, PluginErrorCause,
    PluginErrorIncident, ReportVerdictKind, ReviewKey, Tag, Trailer, ValidationVerdictKind,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from errors import (  # noqa: E402
    GitOpsError, JobConsumeError, MarkerStoreCorruptError, PayloadError, SettingsReadError,
)


# The capture groups of a link to a returned file: the delimiter that opened the shape, replayed verbatim,
# and the returned file's name behind the `result/` prefix.
_GROUP_OPEN = "open"
_GROUP_NAME = "name"

# The job bundle's own output directory, mirrored from the runtime layout.
_RESULT_DIR = "result"

# The `collect-job` result key naming the jobs whose result could not be applied, and the key of
# the reason inside each of its entries.
_FAILED = "failed"
_FAILED_REASON = "reason"

# The reason reported for a report's main-writer job whose response gives no plan verdict.
_MISSING_VERDICT_REASON = f"a report's main writer gave no `{JobKey.PLAN_VERDICT}`"
# The reason reported for a report's main-writer job whose plan verdict is neither known value; the value follows it.
_UNKNOWN_VERDICT_REASON = f"`{JobKey.PLAN_VERDICT}` is neither of {sorted(ReportVerdictKind)}"

# The reason reported for a validator's job whose verdict is neither known value; the value follows it.
_UNKNOWN_VALIDATION_VERDICT_REASON = f"`{JobKey.VALIDATION_VERDICT}` is neither of {sorted(ValidationVerdictKind)}"
# The reason reported for a validator's job that asks for its own document to be fixed when its request never allowed
# it.
_UNALLOWED_SOURCE_REASON = (
    f"`{JobKey.VALIDATION_VERDICT}` is `{ValidationVerdictKind.FIX_SOURCE}` but the request carries no "
    f"`{JobKey.MAY_FIX_SOURCE}`"
)
# The reason reported for a validator's job that asks for its own document to be fixed and names no finding.
_EMPTY_SOURCE_REASON = (
    f"`{JobKey.VALIDATION_VERDICT}` is `{ValidationVerdictKind.FIX_SOURCE}` but the section holds no finding"
)

# The reason reported for an `edited` job whose payload or request is malformed.
_UNAPPLIED_EDIT_REASON = "the edit's result or request is malformed and could not be applied"
# The reason a job is reported with when one of its attachments could not be written at its place.
_UNLANDED_ATTACHMENT_REASON = "an attachment could not be put in place"
# The Unicode normalisation form file names are brought to before they are compared: the composed one.
_ONE_SPELLING: Final = "NFC"
# The reason a job is reported with when one of its attachments would replace a file that git does not hold
# unchanged; the paths follow it.
_DIRTY_ATTACHMENT_REASON = "an attachment would replace a file git cannot give back"
# The stderr line a job is held back with when its attachments need the document to take a folder of its own first.
_LONE_DOCUMENT_REASON = "held back, the document takes its own folder at the next sweep before the attachments land"
# The stderr line a job is held back with when git was never asked about one of its attachment paths before the
# landing; the paths follow it.
_UNASKED_ATTACHMENT_REASON = "held back, git was not asked about an attachment path"

# The stderr line a finished review job is named with when neither its request nor the job markers name its
# document.
_ORPHAN_REVIEW_REASON = "a review job whose document nothing names; kept for the operator"

# The reason a main writer's job is retired with when the operator committed to the document after its dispatch.
_STALE_REASON = "the operator committed to the document after this job was dispatched"

# The reason a writer's job that ended in error is retired with, filled with the expert, the section it owns when it
# owns one, the error category and the message.
_WRITER_ERROR_TEMPLATE = "{expert}{section} ended in error ({category}): {message}"
# The section part of that reason, filled with the section id.
_WRITER_ERROR_SECTION_TEMPLATE = " (section {section_id})"
# What that reason says for a category or a message the job did not give.
_UNSTATED = "not stated"

# The key a `failed` entry of the `collect-job` result carries, set to true, when the job was retired because the
# operator committed to the document after its dispatch; absent on every other entry.
_STALE = "stale"

# The `collect-job` result key naming the files of a split document that the operator changed or deleted after the
# main writer was asked; the writer owes each of them an answer again.
_STALE_PARTS = "stale_parts"

# The field of a main writer's answer that says why the document cannot be shortened.
_SIZE_WAIVER = "size_waiver"

# The `collect-job` result key naming, as `<expert>/<job id>`, the finished jobs this call left unconsumed because
# one of their attachments could not be put back to its earlier state; present only when there is such a job.
_UNFINISHED = "unfinished"

# The `collect-job` result key naming, as `<expert>/<job id>` in landing order, the jobs whose results are in the
# document while unconsumed; present only when the results could not be taken out again.
_UNCONSUMED = "unconsumed"

# The key of a sweep's summary that counts the documents whose next move the sweep made itself.
_CONTINUED = "continued"

# The exit code of a sweep the runtime asked to stop, the shell's code for a SIGTERM.
_TERMINATED_EXIT = 143

# The key of a sweep's summary that counts the stalled reviews the sweep woke.
_STALLED = "stalled"

# The fields of a continuation's result the sweep reads: which way the turn went, the value of a move the sweep
# made itself, and whether the coordinator was already queued with the landing.
_TURN_PATH = "path"
_TURN_MECHANICAL = "mechanical"
_TURN_HANDED_OVER = "handed_over"

# Frontmatter key marking a spec catalog's own canonical or status note — a file a landing
# may never overwrite, whoever else's plugin owns it.
_SPEC_ROLE_KEY = "spec_role"

# Log line for attachment entries a non-main mode drops, filled with the job, the entry count and the mode.
DROPPED_ATTACHMENTS_TEMPLATE = (
    "collect-job: {job}: {count} attachment entry(ies) dropped — mode {mode!r} accepts none\n"
)
# Log line for a `result/` link naming a file the response never delivered, filled with the job and the name.
MISSING_NEIGHBOUR_TEMPLATE = "collect-job: {job}: link to missing neighbour {name!r}\n"
# Log line for a delivered attachment no link references, filled with the job and the name.
UNLINKED_ATTACHMENT_TEMPLATE = "collect-job: {job}: attachment {name!r} is not linked from the document\n"
# Log line for a spec document whose attachments land flat because the spec catalog could not place them, filled
# with the job and the reason.
FLAT_FALLBACK_TEMPLATE = (
    "collect-job: {job}: attachments land flat beside the document, spec placement failed: {reason}\n"
)

# The sibling plugin that places a spec document's attachments, and its verb answering where they sit.
# waiver: sibling plugin's name and verb per dev.plugin-boundaries § 1c, owned by lazycortex-specs
_SPECS_PLUGIN = "lazycortex-specs"
_PLACE_VERB = "attachment-place"
# The verb that turns a lone spec document into the note of a folder of its own, and commits the move.
# waiver: sibling plugin's verb and its flag per dev.plugin-boundaries § 1c, owned by lazycortex-specs
_FOLDER_VERB = "document-folder"
_FOLDER_CWD_FLAG = "--cwd"

# The keys of the placement verb's stdin object (the document's file name and path, its returned body, the attachment
# names, the stderr label) and of its answer (each name's place, and the body with its links rewritten).
# waiver: the placement verb's JSON vocabulary, owned by lazycortex-specs
_PLACE_DOCUMENT = "document"
_PLACE_PATH = "path"
_PLACE_BODY = "body"
_PLACE_NAMES = "names"
_PLACE_LABEL = "label"
_PLACE_PLACES = "places"

# The keys of the folder verb's answer: where the document lies after the call, and why it stayed a lone file.
# waiver: the folder verb's JSON vocabulary, owned by lazycortex-specs
_FOLDER_PATH = "path"
_FOLDER_REASON = "reason"

# The path component that climbs out of a folder; no place of an attachment may carry it.
_PARENT_HOP = ".."


# ----------------------------------------------------------------------------------------
class _Step(NamedTuple):
  """
  One applied job of a landing, with what is needed to take it out again.

  Attributes:
    jdir: The job-bundle directory.
    text_before: The document's LF text before this job was applied.
    written: The attachments the job wrote, mapping each place (the path relative to the document's folder) to
      its bytes.
    landed: The repo-relative paths of the attachments the job landed.
    created: The folders the job's landing created, deepest first.
  """

  # The job-bundle directory.
  jdir: Path
  # The document's LF text before this job was applied.
  text_before: str
  # The attachments the job wrote, mapping each place (the path relative to the document's folder) to its bytes.
  written: dict[str, bytes]
  # The repo-relative paths of the attachments the job landed.
  landed: list[str]
  # The folders the job's landing created, deepest first.
  created: list[Path]


# ----------------------------------------------------------------------------------------
class _Placement(NamedTuple):
  """
  Where the files a writer returned land, and the body whose links point at them.

  Attributes:
    places: Each returned file name, a part's or an attachment's, mapped to its path relative to the document's
      folder.
    body: The returned document body with its `result/<file>` links pointing at those paths.
    notes: The log lines the placement wrote down for the landing to report, empty when there are none.
    parts: The names among `places` that are parts of the document rather than attachments.
    answered: The places of the parts the writer did not return although a question there is answered, or, for a
      section writer, although its section stands there.
    created: The place of each part the document lists although it has no file and was not returned, mapped to its
      title.
    handed: The places of the parts whose text the job was handed.
  """

  # Each attachment name mapped to its path relative to the document's folder.
  places: dict[str, str]
  # The returned document body with its `result/<file>` links pointing at those paths.
  body: str
  # The log lines the placement wrote down for the landing to report, empty when there are none.
  notes: str
  # The names among `places` that are parts of the document rather than attachments.
  parts: frozenset[str] = frozenset()
  # The places of the parts the writer did not return although a question there is answered, or, for a section
  # writer, although its section stands there.
  answered: tuple[str, ...] = ()
  # The place of each part the document lists although it has no file and was not returned, mapped to its title.
  created: dict[str, str] = {}
  # The places of the parts whose text the job was handed.
  handed: tuple[str, ...] = ()


# ------------------------------------------------------------- plan verdict


def _is_report_document(file_path: Path) -> bool:
  """
  Tell whether the document's review class is configured as a report class.

  Args:
    file_path: The document whose class is resolved, from the merged settings nearest to it.

  Returns:
    True only when the resolved class sets `report` to `true`; a document no class covers and a class without the
    flag read as False.

  Raises:
    RuntimeError: When no core CLI is resolvable.
    ValueError: When the review settings cannot be read, so whether the document is a report is unknown.
  """
  # the document's nearest settings name its class
  settings_root = _core_settings.query_settings_root_for(file_path)

  # guard: unreadable settings say nothing about the class; reading them as "not a report" would land a report's
  # main job with no verdict, so the landing is refused and the next pass retries
  try:
    settings = _core_settings.read_merged_sections(settings_root, JobKey.REVIEW)
  except SettingsReadError as error:
    raise ValueError(f"the review settings cannot be read, so the document's class is unknown: {error}") from error
  return bool(_doc_class.is_report_class(settings, settings_root, file_path))


def _query_operator_overtook(repo: Path, file_path: Path, dispatch_sha: str | None) -> bool:
  """
  Tell whether the operator committed to the document after its main writer was dispatched.

  Notes:
    - A recorded commit that is not in the document's history is named on stderr.

  Args:
    repo: Absolute path to the repository root.
    file_path: The review document.
    dispatch_sha: The document's newest commit recorded at the dispatch, or `None` when none was recorded.

  Returns:
    True when a commit newer than `dispatch_sha` on the document has an author outside the review system and is not
    marked as bookkeeping (`Lazy-Watch: skip`); False when none is such, when no commit was recorded, or when the
    recorded commit is not in the document's history.

  Raises:
    ValueError: When the settings naming the system's authors, or the document's history, cannot be read.
  """
  # guard: a dispatch that recorded no commit gives nothing to compare with
  if not dispatch_sha:
    return False

  # the system's own author addresses and the document's history are both needed to judge a commit
  try:
    bot_emails = _coordinator_dispatch.collect_bot_emails(
        _coordinator_dispatch.load_settings(_core_settings.query_settings_root_for(file_path)),
    )
    history = _git_ops.read_history_for_file(repo, file_path)
  except (GitOpsError, RuntimeError, OSError) as error:
    raise ValueError(f"whether the operator committed after the dispatch cannot be told: {error}") from error

  # newest first: every commit above the recorded one came after the dispatch
  newer: list[str] = []
  for record in history:
    if record.sha == dispatch_sha:
      return any(not _coordinator_dispatch.is_bot_email(email, bot_emails) for email in newer)

    # a commit marked as bookkeeping, such as the document's move into its own folder, is never an operator edit
    marks = [ val.lower() for val in _git_ops.parse_trailer_values(record.body, Trailer.WATCH) ]
    if Trailer.WATCH_SKIP not in marks:
      newer.append(record.author_email)

  # the recorded commit is not in the history, so nothing can be told from it
  sys.stderr.write(f"collect-job: {file_path}: dispatch commit {dispatch_sha} is not in the document's history\n")
  return False


def _has_main_job(candidates: list[Path]) -> bool:
  """
  Tell whether any of the finished jobs was asked of a main writer.

  Args:
    candidates: The job-bundle directories about to be landed.

  Returns:
    True when a request among them names the main mode; a request that cannot be read right now, or that is no
    JSON object, names none.
  """
  for jdir in candidates:
    # a request that cannot be read right now is left to the per-job boundary, which traces it
    try:
      request = _read_json_object(jdir / JobFile.REQUEST)
    except OSError:
      continue
    if (request or {}).get(JobKey.MODE) == Phase.MAIN:
      return True
  return False


def _read_dispatch_marker(repo: Path, file_path: Path, marker: str) -> str | None:
  """
  Read the commit recorded at the dispatch of the document's main writer.

  Args:
    repo: Absolute path to the repository root.
    file_path: The review document.
    marker: The marker that holds it: the document's newest commit or the repository's.

  Returns:
    The recorded sha, or `None` when none is recorded.

  Raises:
    ValueError: When the job markers cannot be read or are no store, so what was recorded is unknown.
  """
  # markers that cannot be read say nothing; reading them as "nothing recorded" would land an answer unjudged
  try:
    return _job_markers.read_checked(repo, file_path)[marker]
  except (OSError, MarkerStoreCorruptError) as error:
    raise ValueError(f"the job markers cannot be read, so the dispatch commit is unknown: {error}") from error


def _verdict_failure(response: dict) -> str | None:
  """
  Judge the plan verdict a report's main writer gave in its response.

  Args:
    response: Parsed `response.json` contents of a main-writer job on a report-class document.

  Returns:
    The reason the job is retired under `failed`, or `None` when `plan_verdict` is one of the two known values.
  """
  verdict = response.get(JobKey.PLAN_VERDICT)

  # guard: a report's writer always states whether the plan suffices; silence is a malformed answer
  if verdict is None:
    return _MISSING_VERDICT_REASON

  # guard: a value outside the closed pair would paint a banner that promises no known path
  if not isinstance(verdict, str) or verdict not in set(ReportVerdictKind):
    return f"{_UNKNOWN_VERDICT_REASON}: {verdict!r}"
  return None


def _cycle_verdict_markers(
    verdict_repo: Path, file_path: Path, verdict: str | None, source_verdicts: dict[str, bool],
) -> dict[str, str | None]:
  """
  Compute the verdict markers a landing writes for the document.

  Args:
    verdict_repo: The repository root the document's job markers are kept under.
    file_path: The review document.
    verdict: The plan verdict of the last applied main job, or `None` when the batch applied none.
    source_verdicts: For each applied validator's section id, whether that validator asked for its own document to
      be fixed.

  Returns:
    The marker fields to write: `verdict` when one landed, and `source_sections` when a validator landed; empty when
    neither did.
  """

  # the report's plan verdict is written when one landed
  markers: dict[str, str | None] = {} if verdict is None else { JobMarker.VERDICT: verdict }

  # guard: no validator landed, so the sections that asked for their own document stay as recorded
  if not source_verdicts:
    return markers

  # each landed validator's section joins or leaves the set the document already carries
  recorded = set(_job_markers.split_sections(_job_markers.read(verdict_repo, file_path)[JobMarker.SOURCE_SECTIONS]))
  kept = { *(recorded - set(source_verdicts)), *(section for section, fix in source_verdicts.items() if fix) }
  markers[JobMarker.SOURCE_SECTIONS] = _job_markers.join_sections(kept)
  return markers


def _validation_verdict_failure(jdir: Path, request: dict, response: dict, document: Path) -> str | None:
  """
  Judge the verdict a validator gave on whose document must change.

  Args:
    jdir: Job-bundle directory of the validator's job.
    request: Parsed `request.json` contents of the job.
    response: Parsed `response.json` contents of the job.
    document: The review document the job targets.

  Returns:
    The reason the job is retired under `failed`, or `None` when `validation_verdict` is absent or `fix-document`,
    or is `fix-source` and the request allows it, the outcome is `edited` and the section holds a finding.

  Raises:
    PayloadError: When the returned document entry is not a plain deliverable file inside the bundle.
    OSError: When the returned document cannot be read.
  """
  verdict = response.get(JobKey.VALIDATION_VERDICT, ValidationVerdictKind.FIX_DOCUMENT)

  # guard: a value outside the closed pair names no known path for the document
  if not isinstance(verdict, str) or verdict not in set(ValidationVerdictKind):
    return f"{_UNKNOWN_VALIDATION_VERDICT_REASON}: {verdict!r}"

  # guard: asking the document under review to change is what every validator may do
  if verdict == ValidationVerdictKind.FIX_DOCUMENT:
    return None

  # guard: only a validator its class allows may send its own document to be fixed
  if request.get(JobKey.MAY_FIX_SOURCE) is not True:
    return _UNALLOWED_SOURCE_REASON

  # guard: a request to fix the validator's own document carries the findings that say what to take in
  if response.get(JobKey.OUTCOME) != Outcome.EDITED or not _read_result_body(jdir, response, document).strip():
    return _EMPTY_SOURCE_REASON
  return None


# ------------------------------------------------------------- job discovery


def _job_target(repo: Path, jdir: Path, data: dict) -> Path | None:
  """
  Resolve the document a job bundle targets.

  Args:
    repo: Absolute path to the repository root.
    jdir: The job-bundle directory.
    data: The bundle's parsed `request.json` object; callers pass an object only.

  Returns:
    The target document's path — from the payload's `_target_file` when the dispatch
    carried it, else recovered through the job-markers sidecar (`mark-job` records the
    document→job link before every dispatch) — or `None` when neither names one.

  Raises:
    OSError: If the payload names no document and the job-marker sidecar exists but cannot be read, or reads but is
      no store.
  """
  target = data.get(JobKey.TARGET_FILE)
  if isinstance(target, str) and target.strip():
    return Path(target)

  # fallback: the mark-job marker written before dispatch still links doc to job; a sidecar that cannot be
  # read raises `OSError` to the caller's per-bundle boundary and is never read as "no document"
  key = _job_markers.find_doc_for_job_checked(repo, jdir.name)

  # guard: no payload field and no marker entry — the job is unaddressable
  if key is None:
    return None
  return repo / key


def find_job_dirs_for_file(repo: Path, file_path: Path) -> list[Path]:
  """
  Return the finished, unconsumed job bundles under `.experts/.jobs/` that target `file_path`.

  Only `DONE` bundles are read: a bundle still in flight, consumed, dead or cancelled is not. A finished bundle
  whose own request can never be used (not a request object, or naming a target that cannot be turned into a
  path), a bundle whose files cannot be read right now, a bundle whose document cannot be looked up because the
  job-marker sidecar cannot be read or reads but is no store, and a queue folder that cannot be listed are
  stepped over with a line on stderr and left uncollected; the call never raises.

  Notes:
    - A bundle whose files cannot be read, or that cannot be tied to a document, is also reported to the core error
      ledger as a warning incident for that bundle; a bundle that reads closes such earlier incidents.

  Args:
    repo: Absolute path to the repository root.
    file_path: Absolute path to the review document.

  Returns:
    The matching job-bundle directories, with expert queues and bundles taken in sorted order.
  """
  jobs_root = repo / JobFile.EXPERTS_DIR / JobFile.JOBS_DIR

  # guard: no job queue at all — nothing can target this file
  if not jobs_root.is_dir():
    return []
  target = str(file_path)
  out: list[Path] = []

  # every expert queue is walked; only a finished, unconsumed bundle is opened
  for expert_dir in _list_dir(repo, jobs_root):
    # only expert subdirectories hold job bundles
    if not expert_dir.is_dir():
      continue
    for jdir in _list_dir(repo, expert_dir):
      unreadable = _error_report.build_incident(PluginErrorIncident.BUNDLE, repo, jdir)
      unusable = _error_report.build_incident(PluginErrorIncident.BUNDLE_UNUSABLE, repo, jdir)

      # the per-bundle boundary: one bundle that cannot be read is stepped over, never raised out, and reported to
      # the error ledger; a bundle that reads closes what an earlier failed read opened
      try:
        # a bundle still in flight has no result yet, and a consumed, dead or cancelled one is never
        # read as work again, whatever its files hold
        if not jdir.is_dir() or read_job_status(jdir) != JobStatus.DONE:
          continue

        # a job dir without a request.json carries no target to match
        if not (jdir / JobFile.REQUEST).is_file():
          continue
        resolved = _read_bundle_target(repo, jdir)

        # a payload target is compared verbatim (dispatchers write the same absolute string),
        # while a sidecar-recovered `repo / key` needs symlink-safe resolution to match it
        if resolved is not None and (str(resolved) == target or resolved.resolve() == file_path.resolve()):
          out.append(jdir)
      except OSError as error:
        # the bundle's files cannot be read right now; a later pass may read them
        detail = f"{jdir}: {type(error).__name__}: {error}"
        sys.stderr.write(f"collect-job: {detail}\n")
        _error_report.report_marked_warning(repo, cause = PluginErrorCause.BUNDLE_UNREADABLE, incident = unreadable,
                                            detail = detail)
        continue
      # waiver: a bundle's own files are untrusted data — whatever their content raises must stop at this
      # bundle; a narrower list is what let one malformed request stop every landing
      except Exception as error:  # pylint: disable=broad-exception-caught
        detail = f"{jdir}: unusable request, skipped: {type(error).__name__}: {error}"
        sys.stderr.write(f"collect-job: {detail}\n")
        _error_report.report_marked_warning(repo, cause = PluginErrorCause.BUNDLE_UNUSABLE, incident = unusable,
                                            detail = detail)
        continue

      # a bundle read through clears whatever an earlier failed read of it opened
      _error_report.resolve_marked(repo, unreadable)
      _error_report.resolve_marked(repo, unusable)
  return out


def _read_bundle_target(repo: Path, jdir: Path) -> Path | None:
  """
  Read a bundle's request and return the document it targets.

  Args:
    repo: Absolute path to the repository root.
    jdir: The job-bundle directory.

  Returns:
    The path the targeted document has now, or `None` when the bundle is addressed to no review document. A spec
    document that became the note of its own folder after the dispatch is answered at its new path.

  Raises:
    OSError: When the request cannot be read right now, the target is a link loop that cannot be resolved right now,
      or the request names no document and the job-marker sidecar exists but cannot be read or reads but is no store.
    ValueError: When the request can never be used: it is not a request object, or it names a target that cannot
      be turned into a path.
  """
  data = _read_json_object(jdir / JobFile.REQUEST)

  # guard: a request that is no object names no document and never will
  if data is None:
    raise ValueError(f"{JobFile.REQUEST} is not a readable request object")
  target = _job_target(repo, jdir, data)

  # guard: no target and no marker link — the bundle is not addressed to any review document
  if target is None:
    return None

  # a target that cannot be turned into a path raises here, inside the caller's boundary, and not later
  # where the path is first used; a link loop (`RuntimeError` before Python 3.13) is a fault of the host the
  # operator can still fix, so it is told as one that cannot be read right now
  try:
    target.resolve()
  except RuntimeError as error:
    raise OSError(f"the target {target} cannot be resolved right now: {error}") from error

  # the job named the document by the path it had at the dispatch
  return _spec_doc.follow(target)


def _list_dir(repo: Path, folder: Path) -> list[Path]:
  """
  List the entries of a folder in sorted order.

  Notes:
    - Writes one line to stderr naming the failure when the folder cannot be listed.
    - A folder that cannot be listed is also reported to the core error ledger as a warning incident; a folder that
      lists closes an earlier one.

  Args:
    repo: Absolute path to the repository root.
    folder: The folder to list.

  Returns:
    The folder's entries in sorted order, or an empty list when the folder cannot be listed.
  """
  # a folder that cannot be listed holds nothing this pass can use; it is named, reported and passed over
  incident = _error_report.build_incident(PluginErrorIncident.QUEUE_FOLDER, repo, folder)
  try:
    entries = sorted(folder.iterdir())
  except OSError as error:
    detail = f"{folder}: {type(error).__name__}: {error}"
    sys.stderr.write(f"collect-job: {detail}\n")
    _error_report.report_marked_warning(repo, cause = PluginErrorCause.QUEUE_FOLDER_UNREADABLE, incident = incident,
                                        detail = detail)
    return []

  # a folder that lists again closes what an earlier failed listing opened
  _error_report.resolve_marked(repo, incident)
  return entries


def read_job_status(jdir: Path) -> str:
  """
  Classify a job bundle by its terminal marker files.

  Args:
    jdir: Job-bundle directory to classify.

  Returns:
    One of `Outcome.CONSUMED`, `JobStatus.DEAD`, `JobStatus.CANCELLED`, `JobStatus.DONE`, or
    `JobStatus.PENDING`, in precedence order when more than one marker is present: a consumed
    job always classifies as `CONSUMED` before `JobStatus.DEAD`, which takes precedence over
    `JobStatus.CANCELLED`, which in turn takes precedence over `JobStatus.DONE` (a cancelled
    job's payload must never be collected); a job carrying none of the markers classifies as
    `JobStatus.PENDING`.
  """

  # Domain(review.jobs):
  # # A job bundle's state is read from its own markers, most final first
  # A job bundle carries its lifecycle as file markers beside it rather than in one field, and
  # more than one marker can be present at once — a job can be judged dead after it has already
  # finished, or cancelled after it has already finished. The bundle is read most-final-marker-
  # first: once consumed, a job's state never regresses; a dead job's payload is never
  # collected even if it also finished; a cancelled job's payload is never collected even if it
  # also finished. Only a bundle carrying none of these markers is still in flight.

  if (jdir / Outcome.CONSUMED).exists():
    return Outcome.CONSUMED
  if (jdir / JobFile.DEAD).exists():
    return JobStatus.DEAD
  if (jdir / JobFile.CANCELLED).exists():
    return JobStatus.CANCELLED
  if (jdir / JobFile.DONE).exists():
    return JobStatus.DONE
  return JobStatus.PENDING


# --------------------------------------------------------------- payload apply


def _is_spec_document(path: Path) -> bool:
  """
  Report whether `path` is an existing markdown note carrying a spec catalog's role marker.

  Args:
    path: Absolute path of the destination an attachment would take.

  Returns:
    `True` when the file exists, is markdown, and its frontmatter carries `spec_role`;
    `False` for every other path, including one that cannot be read.
  """
  # guard: only an existing markdown file can carry the frontmatter that marks a spec note
  # waiver: `.md` is the fixed markdown file suffix, a file-format fact rather than tunable data
  if path.suffix.lower() != ".md" or not path.is_file():
    return False
  try:
    meta, _body = _fm.parse(path.read_text(encoding = "utf-8"))
  # waiver: an unreadable neighbour is simply not a spec note — the landing is not this
  # helper's to refuse over an IO error it cannot attribute
  except (OSError, UnicodeDecodeError):
    return False
  return _SPEC_ROLE_KEY in meta


def _is_lone_spec_document(document: Path) -> bool:
  """
  Tell whether a spec document is still a lone file, with no folder of its own.

  Args:
    document: The review document.

  Returns:
    True for a spec catalog's note that is not named after the folder it lies in; False for every other file.
  """
  return document.stem != document.parent.name and _is_spec_document(document)


def _brings_attachments(jdir: Path) -> bool:
  """
  Tell whether a finished job is a main writer's edit that delivered every attachment it names.

  Args:
    jdir: The job-bundle directory.

  Returns:
    True when the job names at least one attachment and each is a plain file of the bundle; False otherwise, also for
    a bundle that cannot be read or whose entries are malformed, which the landing judges.
  """
  # a bundle's own files are untrusted data: whatever is wrong with them is the landing's to judge
  try:
    request = _read_json_object(jdir / JobFile.REQUEST) or {}
    response = _read_json_object(jdir / JobFile.RESPONSE) or {}

    # guard: only a main writer's completed edit carries attachments
    if request.get(JobKey.MODE) != Phase.MAIN or response.get(JobKey.OUTCOME) != Outcome.EDITED:
      return False
    sources = [ jdir / _RESULT_DIR / name for name in _attachment_names(request, response, jdir) ]
    return bool(sources) and all(source.is_file() and not source.is_symlink() for source in sources)
  except (OSError, PayloadError, KeyError, TypeError, ValueError):
    return False


def _find_specs_cli(document: Path) -> Path | None:
  """
  Find the spec catalog's CLI for a document.

  Args:
    document: The review document.

  Returns:
    The path of the CLI, or `None` when it cannot be resolved.
  """
  try:
    return _git_ops.resolve_plugin_cli(_SPECS_PLUGIN, repo = document.parent)
  except RuntimeError:
    return None


def _move_into_folder(repo: Path, document: Path, cli: Path) -> Path:
  """
  Have the spec catalog turn a lone document into the note of its own folder, and carry its job markers along.

  Notes:
    - The spec catalog moves the document, rewrites the links to it and commits the move itself.

  Args:
    repo: Absolute path to the repository root.
    document: The document as a lone file.
    cli: The spec catalog's CLI.

  Returns:
    The document's path now.

  Raises:
    OSError: When the CLI cannot be launched, or the job markers cannot be carried over.
    ValueError: When the document stays a lone file; the message carries the reason.
  """
  proc = subprocess.run(
      [ sys.executable, str(cli), _FOLDER_VERB, str(document), _FOLDER_CWD_FLAG, str(repo) ],
      capture_output = True, text = True, check = False, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
  )

  # an answer that is no object says nothing the reason below does not
  try:
    answer = json.loads(proc.stdout)
  except ValueError:
    answer = None
  fields = answer if isinstance(answer, dict) else {}

  # guard: the document stays where it is, and the verb says why
  if proc.returncode != 0:
    raise ValueError(f"`{_FOLDER_VERB}` left the document a lone file: "
                     f"{fields.get(_FOLDER_REASON) or proc.stderr.strip() or proc.returncode}")

  # guard: a move whose end nothing is found at gives no document to land in
  place = fields.get(_FOLDER_PATH)
  moved = repo / place if isinstance(place, str) and place else None
  if moved is None or not moved.is_file():
    raise ValueError(f"`{_FOLDER_VERB}` answered no document: {proc.stdout.strip()!r}")
  _job_markers.move_row(repo, document, moved)
  return moved


def _settle_document(repo: Path, document: Path, job_dirs: list[Path]) -> Path:
  """
  Give a document its own folder when the finished work brings its first attachments.

  Args:
    repo: Absolute path to the repository root.
    document: The review document.
    job_dirs: The document's finished jobs.

  Returns:
    The document's path now: its new one after a move, else the path as given. A document whose spec catalog cannot
    be reached, whose main writer the operator overtook, or whose history cannot be read to tell, stays where it is.

  Raises:
    OSError: When the spec catalog's CLI cannot be launched, or the job markers cannot be carried over.
    ValueError: When the spec catalog leaves the document a lone file.
  """

  # Domain(review.dispatch):
  # # The first attachment gives a spec document its folder
  # A spec document with no other file is one file. When a writer returns its first attachment, the document first
  # becomes the note of a folder of its own, and only then is the writer's work taken in, so the attachment lands
  # beside the document inside that folder. The spec catalog makes the move and records it; the review's memory of
  # the jobs in flight follows the document to its new place, and the review goes on there with its round and its
  # approval state unchanged. While the document cannot move, for instance because another job is still working on
  # it, the finished work waits and the reason is reported.

  # guard: a document that has its folder, or work that brings no attachment, needs no move
  if not _is_lone_spec_document(document) or not any(_brings_attachments(jdir) for jdir in job_dirs):
    return document

  # guard: an answer the operator overtook will not land, so it gives the document no folder; a history that cannot
  # be read is the landing's to refuse
  try:
    if _query_operator_overtook(repo, document, _read_dispatch_marker(repo, document, JobMarker.DISPATCH_SHA)):
      return document
  except ValueError:
    return document

  # guard: without the spec catalog the attachments land beside the lone document, so the work is not lost
  cli = _find_specs_cli(document)
  return document if cli is None else _move_into_folder(repo, document, cli)


def _is_case_clash(entry: str, name: str) -> bool:
  """
  Tell whether a folder entry and a file name are two names that differ only by letter case.

  Args:
    entry: The name of an entry already in the folder, in whatever spelling the folder listing gives it.
    name: The file name about to be written.

  Returns:
    True when the two differ by letter case alone; False when they are the same name, composed and decomposed
    spellings of a character counting as the same, and when they differ by more than letter case.
  """
  # both names are brought to one spelling first: a listing may give a decomposed name for the very file
  # the other name spells composed, and that is one name, not a clash
  known = unicodedata.normalize(_ONE_SPELLING, entry)
  wanted = unicodedata.normalize(_ONE_SPELLING, name)
  return known != wanted and known.casefold() == wanted.casefold()


def _require_entry_lands(source: Path, dest: Path | None, document: Path) -> None:
  """
  Refuse one `result` entry whose bundle file, or whose destination, makes it unsafe to copy.

  Args:
    source: The entry's file inside the job bundle's `result/` directory.
    dest: The path the entry would take in or under the document's folder, or `None` for the job's own
      result document, which is read rather than copied out.
    document: The review document this job targets.

  Raises:
    PayloadError: When the bundle file is a symlink or absent, or when the destination or a folder between the
      document's folder and it is a symlink, or the destination differs from an entry already in its folder only
      by letter case (composed and decomposed spellings of a character count as the same name), is the reviewed
      document itself, or is a spec catalog's own note.
    OSError: When the destination's folder exists and cannot be listed.
  """

  # Domain(review.dispatch):
  # # A landing replaces a same-named attachment, never the document or a spec note
  # A response's entries are files the collector copies into a directory full of documents it
  # did not write. Re-landing an attachment under the same name is the ordinary regenerate case
  # and may replace the earlier file, provided the document's recorded history can give that
  # earlier file back; a file it cannot give back is not replaced, as the rule on what a landing
  # may replace sets out. Apart from that, only three destinations are refused by name: the
  # reviewed document itself is the round's own output and is never an attachment's destination;
  # a spec catalog's canonical or status note belongs to a pipeline this collector knows nothing
  # about; and a file already in the folder whose name differs from the attachment's only by
  # letter case. Wherever
  # letter case does not tell file names apart, such a name is that existing file, so landing the
  # attachment would replace a file the result never named and whose state nobody checked. The
  # rule is applied everywhere, whatever the local file system does with case, so a landing
  # behaves the same on every machine. Two spellings of one accented character, a single
  # precomposed character or a base letter followed by a combining mark, are one name, not two:
  # a folder may report a file's name in either spelling, so both names are brought to the same
  # spelling before they are compared. A name that then equals an existing file's name is that
  # file, and landing it is the ordinary replace-the-same-attachment case; only a name that then
  # differs from an existing one by letter case alone is refused.
  # A symlink is refused at both ends before anything is read or written, because what it names
  # is outside the checked location whatever it resolves to, and the containment the entry
  # passed was only ever about the name: a copy onto a symlinked destination writes through it.
  # The same holds for a folder on the way to the destination when the attachment sits in a
  # subfolder of the document's folder: a symlinked folder is written through just the same.

  # guard: a symlink names a file outside the bundle whatever it resolves to
  if source.is_symlink():
    raise PayloadError(f"result entry is a symlink: {source.name!r}")

  # guard: the response declared a file the writer never wrote — a malformed response
  if not source.is_file():
    raise PayloadError(f"result entry declared but not delivered: {source.name!r}")

  # the job's own result document is read, never copied — it has no destination to check
  if dest is None:
    return

  # guard: a symlinked destination is written through, landing the file outside the folder
  if dest.is_symlink():
    raise PayloadError(f"attachment destination is a symlink: {source.name!r}")

  # guard: a symlinked folder between the document's folder and the destination is written through the same way
  if any(folder.is_symlink() for folder in _folders_between(document.parent, dest)):
    raise PayloadError(f"attachment destination lies in a symlinked folder: {source.name!r}")

  # guard: a name that differs from an entry of the folder only by letter case is that very file wherever
  # letter case does not tell names apart, and writing it would replace a file nothing was asked about; a folder
  # the landing has yet to create holds no entry to clash with
  if dest.parent.is_dir() and any(_is_case_clash(entry, dest.name) for entry in os.listdir(dest.parent)):
    raise PayloadError(f"attachment name differs from an existing file only by letter case: {source.name!r}")

  # guard: the document an attachment rides with is never the file it overwrites
  if dest == document:
    raise PayloadError(f"attachment would overwrite the reviewed document: {source.name!r}")

  # guard: a spec catalog's own note is nobody's attachment destination
  if _is_spec_document(dest):
    raise PayloadError(f"attachment would overwrite a spec document: {source.name!r}")


def _is_failed_turn(request: dict, response: dict) -> bool:
  """
  Tell whether a finished job is a writer's turn that ended in error.

  Args:
    request: Parsed `request.json` contents.
    response: Parsed `response.json` contents.

  Returns:
    True when the job was asked of a writer and its outcome is `error`; False for any other outcome and for a
    coordinator's own job.
  """
  # every writer's request names a mode, and the coordinator's own never does
  return response.get(JobKey.OUTCOME) == Outcome.ERROR and isinstance(request.get(JobKey.MODE), str)


def _build_failure_reason(jdir: Path, request: dict, response: dict) -> str:
  """
  Build the reason a writer's job that ended in error is retired with.

  Args:
    jdir: The job-bundle directory.
    request: Parsed `request.json` contents.
    response: Parsed `response.json` contents.

  Returns:
    One text naming the expert, the section it owns when it owns one, the error category and the message.
  """
  error = response.get(JobKey.ERROR)
  section_id = request.get(JobKey.SECTION_ID)

  # an error told as plain text is the message itself
  fields = error if isinstance(error, dict) else { JobKey.MESSAGE: error }
  return _WRITER_ERROR_TEMPLATE.format(
      expert = jdir.parent.name,
      section = _WRITER_ERROR_SECTION_TEMPLATE.format(section_id = section_id) if section_id is not None else "",
      category = fields.get(JobKey.CATEGORY) or _UNSTATED, message = fields.get(JobKey.MESSAGE) or _UNSTATED,
  )


def _is_superseded(repo: Path, jdir: Path, request: dict, target: Path) -> bool:
  """
  Tell whether a later job of the same expert was asked for the same turn on the same document.

  Args:
    repo: Absolute path to the repository root.
    jdir: The job-bundle directory.
    request: The bundle's parsed `request.json` contents.
    target: The document the job targets.

  Returns:
    True when the expert's queue holds a later-queued job, in any state, with the same document, mode and section.

  Raises:
    OSError: When the queue cannot be listed or the job's own request cannot be looked at right now.
  """
  queued_at = (jdir / JobFile.REQUEST).stat().st_mtime_ns
  document = target.resolve()
  for peer in jdir.parent.iterdir():
    # a neighbour that cannot be read or is no job proves nothing about this one
    try:
      if peer == jdir or (peer / JobFile.REQUEST).stat().st_mtime_ns <= queued_at:
        continue
      asked = _read_json_object(peer / JobFile.REQUEST) or {}

      # the same turn is the same mode and the same section of the same document
      if any(asked.get(key) != request.get(key) for key in ( JobKey.MODE, JobKey.SECTION_ID )):
        continue
      other = _read_bundle_target(repo, peer)
    except (OSError, ValueError):
      continue
    if other is not None and other.resolve() == document:
      return True
  return False


def _is_superseded_failure(repo: Path, jdir: Path, target: Path) -> bool:
  """
  Tell whether a finished job is a writer's failed turn that a later job already replaced.

  Args:
    repo: Absolute path to the repository root.
    jdir: The job-bundle directory.
    target: The document the job targets.

  Returns:
    True when the job failed and was replaced; False otherwise, also when its files cannot be read right now.
  """
  # files that cannot be read right now say nothing here; the sweep judges such a bundle on its own terms
  try:
    request = _read_json_object(jdir / JobFile.REQUEST)
    response = _read_json_object(jdir / JobFile.RESPONSE)
    return (
        request is not None and response is not None and _is_failed_turn(request, response)
        and _is_superseded(repo, jdir, request, target)
    )
  except OSError:
    return False


def _attachment_names(request: dict, response: dict, jdir: Path, document: Path | None = None) -> list[str]:
  """
  Resolve the response's attachment entries to their basenames.

  Args:
    request: Parsed `request.json` contents.
    response: Parsed `response.json` contents.
    jdir: Job-bundle directory, named in the dropped-entry log line.
    document: The review document, whose parts a section writer may return too; `None` when only a main writer's
      entries matter.

  Returns:
    The attachment basenames in declaration order; of a section writer's entries, only the names of the document's
    parts.

  Raises:
    PayloadError: When an entry resolves to anything but a plain filename under `result/`,
      carries a control character in its name, or has a name not in composed (`NFC`) spelling.
  """
  entries = response[JobKey.RESULT][1:]

  # only a main-writer payload may carry attachments — every other mode drops the extras, its section in one of the
  # document's parts excepted
  if request.get(JobKey.MODE) != Phase.MAIN:
    names = [ str(entry.get(JobKey.PATH) or "").removeprefix(f"{_RESULT_DIR}/") for entry in entries
              if isinstance(entry, dict) ]
    kept = [] if document is None else _part_landing.list_known(document, names)
    if len(entries) > len(kept):
      sys.stderr.write(DROPPED_ATTACHMENTS_TEMPLATE.format(
          job = jdir.name, count = len(entries) - len(kept), mode = request.get(JobKey.MODE),
      ))
    return kept
  return [_payload.attachment_basename(entry) for entry in entries]


def _folders_between(folder: Path, dest: Path) -> list[Path]:
  """
  List the folders that lie between a folder and a path under it.

  Args:
    folder: The folder the path lies under.
    dest: A path in `folder` or in one of its subfolders.

  Returns:
    The folders below `folder` that hold `dest`, outermost first; empty when `dest` sits directly in `folder`.
  """
  # every parent of the destination up to, and without, the folder itself
  return list(reversed(dest.parents[ : len(dest.relative_to(folder).parts) - 1 ]))


def _is_place_of(name: str, place: object) -> bool:
  """
  Tell whether a place answered for an attachment is a path inside the document's folder ending in its name.

  Args:
    name: The attachment's file name.
    place: The place answered for it.

  Returns:
    True when the place is a relative POSIX path without a parent hop or a backslash whose last component is the
    name; False otherwise.
  """
  # guard: only a string can name a place
  if not isinstance(place, str):
    return False

  # the place stays inside the document's folder and keeps the attachment's own name
  path = PurePosixPath(place)
  return not path.is_absolute() and _PARENT_HOP not in path.parts and "\\" not in place and path.name == name


def _query_places(document: Path, body: str, names: list[str], jdir: Path) -> _Placement:
  """
  Ask the spec catalog where a spec document's attachments sit and how its links read.

  Args:
    document: The spec document under review.
    body: The document body the writer returned.
    names: The attachment basenames the response delivered.
    jdir: Job-bundle directory, named in the stderr lines the spec catalog writes.

  Returns:
    Each name's place relative to the folder the document lies in, the body with its links pointing there, and the
    lines the spec catalog logged about the links.

  Raises:
    RuntimeError: When the spec catalog's CLI cannot be resolved.
    OSError: When its CLI cannot be launched.
    ValueError: When it fails or answers anything but a place inside the document's folder for every name and a
      body.
  """
  cli = _git_ops.resolve_plugin_cli(_SPECS_PLUGIN, repo = document.parent)
  request = {
      _PLACE_DOCUMENT: document.name, _PLACE_PATH: str(document), _PLACE_BODY: body, _PLACE_NAMES: names,
      _PLACE_LABEL: f"collect-job: {jdir.name}",
  }
  proc = subprocess.run(
      [ sys.executable, str(cli), _PLACE_VERB ],
      input = json.dumps(request), capture_output = True, text = True, check = False, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
  )

  # guard: a failed verb answers nothing to land by
  if proc.returncode != 0:
    raise ValueError(f"`{_PLACE_VERB}` exited {proc.returncode}: {proc.stderr.strip()}")

  # the verb's own lines about the links are kept for the landing to report
  answer = json.loads(proc.stdout)
  places = answer.get(_PLACE_PLACES) if isinstance(answer, dict) else None
  fixed = answer.get(_PLACE_BODY) if isinstance(answer, dict) else None

  # guard: an answer that misses a name, names another, or puts one outside the document's folder is not landed by
  if not isinstance(places, dict) or not isinstance(fixed, str) or set(places) != set(names) \
      or not all(_is_place_of(name, places[name]) for name in names):
    raise ValueError(f"`{_PLACE_VERB}` answered no place inside the document's folder for every attachment")
  return _Placement({ name: places[name] for name in names }, fixed, proc.stderr)


def _place_attachments(document: Path, body: str, names: list[str], jdir: Path) -> _Placement:
  """
  Decide where a main writer's attachments land and rewrite the body's links to those places.

  Notes:
    - Writes nothing: a spec document whose attachments the spec catalog cannot place gets the flat placement, with
      one log line naming the reason among the placement's notes.

  Args:
    document: The review document this job targets.
    body: The document body the writer returned.
    names: The attachment basenames the response delivered.
    jdir: Job-bundle directory, named in each log line.

  Returns:
    For a spec document, the places the spec catalog gives the attachments and the body it rewrote; for any other
    document, each attachment flat in the document's folder under its own name and the body with every
    `result/<file>` link rewritten to `<file>`; with the log lines about the links and the placement, which the
    landing reports when it uses the placement. A returned part of the document keeps the place it lies at. The
    placement also names the parts among the files, the parts to settle although the writer did not return them, and
    the parts the document lists that still have no file.

  Raises:
    PayloadError: When a returned file fits two parts of the document or belongs to another document.
    OSError: When a returned file or a part cannot be read.
  """

  # Domain(review.dispatch):
  # # A spec document's attachments sit where the spec catalog puts them
  # An attachment a writer returns with a spec catalog document is placed the way the catalog's own landing
  # places it. The document is the note of a folder of its own by then, and its attachments lie in that folder: a
  # test report's file that is not markdown in the folder of the build entry that links it, any other right beside
  # the document; the document's links point at those places. Any other document keeps its attachments beside it
  # under their own names. When the catalog cannot be reached or gives no usable answer, the attachments of that job
  # land beside the document, so a lost placement never loses the round's work, and the log says why.

  # a part of the document lies where it lies, and only the rest is placed as attachments
  listed = _part_landing.list_new(document, body)
  known = {
      **{ PurePosixPath(place).name: place for place in listed if PurePosixPath(place).name in names },
      **_part_landing.find_places(document, names, jdir / _RESULT_DIR),
  }
  others = [ name for name in names if name not in known ]
  body = _part_landing.fix_links(body, PurePosixPath(), known)
  placed = _place_others(document, body, others, jdir)

  # a further markdown file of a document that is the note of its own folder is a new part of it
  parts = frozenset(known) | (
      { name for name in others if name.endswith(Path(document.name).suffix) }
      if document.stem == document.parent.name and _spec_doc.is_typed_document(document) else frozenset()
  )
  return placed._replace(
      places = { **placed.places, **known }, parts = parts,
      answered = tuple(_part_landing.list_answered(document, known.values())),
      created = { place: title for place, title in listed.items() if PurePosixPath(place).name not in names },
  )


def _place_others(document: Path, body: str, names: list[str], jdir: Path) -> _Placement:
  """
  Decide where the returned files that are no known parts of the document land.

  Args:
    document: The review document this job targets.
    body: The document body the writer returned.
    names: The names of those files.
    jdir: Job-bundle directory, named in each log line.

  Returns:
    The placement of those files and the body with its links to them rewritten.
  """
  # guard: a document that is not a spec document, or a job without attachments, keeps the flat placement
  if not names or not _is_spec_document(document):
    return _Placement({ name: name for name in names }, *_fix_attachment_links(body, names, jdir))

  # the spec catalog places the attachments; a catalog that cannot answer leaves them flat for this job
  try:
    return _query_places(document, body, names, jdir)
  except (RuntimeError, OSError, ValueError) as error:
    fixed, notes = _fix_attachment_links(body, names, jdir)
    fallback = FLAT_FALLBACK_TEMPLATE.format(job = jdir.name, reason = error)
    return _Placement({ name: name for name in names }, fixed, fallback + notes)


def _read_result_body(jdir: Path, response: dict, document: Path) -> str:
  """
  Read the body of the document a job returned, as LF text without its frontmatter.

  Args:
    jdir: Job-bundle directory the response's `result` path resolves against.
    response: Parsed `response.json` contents.
    document: The review document this job targets.

  Returns:
    The returned document's body.

  Raises:
    PayloadError: When the document entry is not a plain deliverable file inside the bundle.
    OSError: When the returned document cannot be read.
  """
  # the document entry is contained exactly like an attachment: one plain filename inside the
  # bundle's own result/ dir, read through the payload contract's single checker
  result_source = jdir / _RESULT_DIR / _payload.attachment_basename(response[JobKey.RESULT][0])
  _require_entry_lands(result_source, None, document)

  # the payload is processed as LF like the document; `collect_for_file` gives it the document's
  # own ending on write
  _result_meta, result_body = _fm.parse(_atomic_io.read_text(result_source).replace("\r\n", "\n"))
  return result_body


def _fix_attachment_links(body: str, names: list[str], jdir: Path) -> tuple[str, str]:
  """
  Rewrite the body's `result/<file>` links to the neighbour names the attachments will take.

  Covers every shape a writer spells such a target in: an inline link, a titled inline link, a
  reference definition, and an HTML `src` attribute.

  Notes:
    - Never raises and never drops a link: a mismatch between the links and the delivered
      attachments is returned as log lines, and the landing continues.

  Args:
    body: The writer's document body as returned.
    names: The attachment basenames this response delivered.
    jdir: Job-bundle directory, named in each log line.

  Returns:
    The body with every `result/<file>` link rewritten to `<file>`, and the log lines naming each
    link to a file the response never delivered and each delivered file no link references.
  """
  delivered = set(names)
  linked: set[str] = set()
  notes: list[str] = []

  # replace one `result/<file>` link target with the bare neighbour name
  def _neighbour(match: re.Match) -> str:
    name = match.group(_GROUP_NAME)
    linked.add(name)

    # warn when the document points at a neighbour this response never delivered
    if name not in delivered:
      notes.append(MISSING_NEIGHBOUR_TEMPLATE.format(job = jdir.name, name = name))
    return f"{match.group(_GROUP_OPEN)}{name}"

  # rewrite every result/ link in one pass, then report the two mismatch directions
  out = _part_landing.RESULT_LINK_RE.sub(_neighbour, body)

  # an attachment nobody references is still landed — the operator is told, the job is not failed
  for name in sorted(delivered - linked):
    notes.append(UNLINKED_ATTACHMENT_TEMPLATE.format(job = jdir.name, name = name))
  return out, "".join(notes)


def _build_agent_body(
    jdir: Path, request: dict, response: dict, document: Path, placement: _Placement | None,
) -> tuple[str, str, tuple[str, str] | None, dict[str, str]]:
  """
  Build the `reapply.reapply` inputs for one job's response payload.

  Args:
    jdir: Job-bundle directory the response's `result` path resolves against.
    request: Parsed `request.json` contents.
    response: Parsed `response.json` contents.
    document: The review document this job targets.
    placement: The placement already decided for this job's attachments, or `None` to decide it here.

  Returns:
    An `(agent_body, phase, owned_owner, places)` tuple — the first three ready to pass
    into `reapply.reapply`, the fourth each returned file name this response delivered mapped to its
    place relative to the document's folder, resolved once here so the caller never re-reads the
    array. `mode == "main"` yields a main-writer's full document body — every `result/<file>` link
    already rewritten to the place its attachment takes — with `owned_owner` `None`; any
    other mode (`"validation"` / `"terminal"`) yields the body wrapped in the owned section's
    heading and ownership tag, with `owned_owner` identifying that section, and only returned
    parts of the document among the files.

  Raises:
    PayloadError: When any `result` entry — the document's own included — resolves to anything
      but a plain deliverable file inside the bundle that is safe to land at its place, or a returned
      file fits two parts of the document or belongs to another document.
    OSError: When a result file cannot be read, or an attachment's folder exists and cannot be listed.
  """
  result_body = _read_result_body(jdir, response, document)

  # a main-writer payload is the full document body, no owned section
  if request.get(JobKey.MODE) == Phase.MAIN:
    names = _attachment_names(request, response, jdir, document)
    placed = placement if placement is not None else _place_attachments(document, result_body, names, jdir)

    # the placement's log lines are reported once, by the landing that uses it
    sys.stderr.write(placed.notes)

    # every entry is a promise about a file and a destination; check the whole list before
    # anything is copied, so a response with one bad entry lands nothing at all rather than a part
    for name, place in placed.places.items():
      _require_entry_lands(jdir / _RESULT_DIR / name, document.parent / place, document)
    return placed.body, Phase.MAIN, None, placed.places

  # Domain(review.dispatch):
  # # A section writer may write only in the parts beside its section
  # A writer of one section returns that section, and it may also return text for parts of a split document, which
  # lands under the same section in each of those parts. Only files that are already parts of the document are taken
  # from it. Attachments and new files are dropped, since only the main writer may add files to the document.

  # a section writer's text for a part goes under its own section there, and each file must be a plain one
  places = placement.places if placement is not None else _part_landing.find_places(
      document, _attachment_names(request, response, jdir, document), jdir / _RESULT_DIR)
  for name, place in places.items():
    _require_entry_lands(jdir / _RESULT_DIR / name, document.parent / place, document)

  # wrap the response body in the owned section's heading and ownership tag, per _reassemble_section
  head, owner, _position = _build_section_head(request)
  stripped = result_body.strip("\n")
  return f"{head}\n{stripped}\n" if stripped else head, Phase.SECTION, owner, places


def _build_section_head(request: dict) -> tuple[str, tuple[str, str], str | None]:
  """
  Build the heading and the ownership tag of a section writer's section.

  Args:
    request: Parsed `request.json` contents.

  Returns:
    The two lines, the expert and section that own them, and the section's position when the request names one.
  """
  section_id = request[JobKey.SECTION_ID]
  flat_expert = _parser.flatten_expert_name(request[JobKey.EXPERT])
  title = request.get(JobKey.SECTION) or section_id.replace("_", " ").capitalize()
  return (
      f"# {title}\n{Tag.EXPERT_PREFIX}{flat_expert}/{section_id}\n", ( flat_expert, section_id ),
      request.get(JobKey.POSITION),
  )


def _read_payloads(
    jdir: Path, request: dict, document: Path, places: dict[str, str], placement: _Placement | None, stale: set[str],
    deleted: Mapping[str, str],
) -> dict[str, bytes]:
  """
  Read what a job writes beside the document.

  Args:
    jdir: Job-bundle directory.
    request: Parsed `request.json` contents.
    document: The review document.
    places: The place of each returned file, relative to the document's folder.
    placement: The placement decided for the job, or `None` when none was.
    stale: The places of the parts that keep the operator's text.
    deleted: The parts the operator deleted, by file name; none of them comes back.

  Returns:
    The bytes of each file to write by its place; a part the answer leaves as it is has bytes only when it takes the
    mark of a changed part.

  Raises:
    OSError: When a file cannot be read, or the job brings files and its bundle could not be read when their places
      were decided.
  """
  # guard: without a placement nothing tells a part from an attachment, and a part must not be overwritten
  if places and placement is None:
    raise OSError(f"where the files of {jdir.name} belong could not be read before the landing")
  parts = frozenset() if placement is None else placement.parts
  answered = () if placement is None else placement.answered
  has_section = request.get(JobKey.MODE) != Phase.MAIN and bool(parts or answered)
  section = _build_section_head(request) if has_section else None
  written: dict[str, bytes] = {}

  # an attachment is copied, and a part is grafted onto the part as it stands
  for name, place in places.items():
    source = jdir / _RESULT_DIR / name

    # guard: a part the operator took away meanwhile stays away
    if name in parts and _parts.fold_name(name) in deleted:
      continue
    if name not in parts:
      written[place] = source.read_bytes()
    elif place not in stale and (content := _part_landing.compose(
        document, place, source, places = places, section = section)) is not None:
      written[place] = content

  # a question answered in a part the writer left alone is folded with the round, as it is in the document, and a
  # section writer's earlier text there makes way for its new answer, which has none for that part
  for place in answered:
    if place not in stale and (content := _part_landing.compose(
        document, place, None, places = places, section = section)) is not None:
      written[place] = content

  # a part the author listed and did not write gets its file
  for place, title in ({} if placement is None else placement.created).items():
    if _parts.fold_name(PurePosixPath(place).name) not in deleted:
      written[place] = _part_landing.build_new(document, title)

  # Domain(review.jobs):
  # # A part the author had to answer counts as changed
  # A part whose text the author was handed holds something the author had to answer. Once the answer has landed, the
  # part counts as changed in this review even when the author left it as it was, so whoever judges the result reads
  # it too.

  # a handed part the answer left alone is shown as changed all the same
  for place in () if placement is None else placement.handed:
    if place not in stale and place not in written and (
        content := _part_landing.mark_handed(document, place)) is not None:
      written[place] = content
  return written


def _apply_one_job(
    text: str, jdir: Path, request: dict, response: dict, document: Path, ending: str,
    placement: _Placement | None = None,
) -> tuple[str, dict[str, str]] | None:
  """
  Apply one DONE job's response to `text`.

  Args:
    text: Current document text (frontmatter + body), LF outside its fenced code blocks.
    jdir: Job-bundle directory the response's `result` path resolves against.
    request: Parsed `request.json` contents.
    response: Parsed `response.json` contents.
    document: The review document this job targets, whose folder the attachments land in.
    ending: The document's line ending, which the payload's fenced code blocks take.
    placement: The placement already decided for this job's attachments, or `None` to decide it here.

  Returns:
    A `(document_text, places)` tuple — the updated document text and each returned file name the
    response delivered mapped to its place relative to the document's folder — or `None` when
    the response's outcome is not `edited`, carries no `result`, or the payload is otherwise
    malformed (an entry that is not a plain filename, one the bundle never wrote or symlinked,
    one whose place is or lies in a symlink, or one that would overwrite the document or a spec
    note). A job with a non-`edited` outcome is left uncollected for a future pass to interpret;
    the caller retires an `edited` job that yields `None` and reports it as failed.

  Raises:
    OSError: When a result file of the bundle cannot be read right now; it is not turned into `None`, so the
      caller can leave the job for a later pass.
  """
  # guard: only a completed edit carries content to land; empty/error responses are left uncollected
  if response.get(JobKey.OUTCOME) != Outcome.EDITED:
    return None

  # guard: outcome=edited without a result payload is a malformed response — nothing to apply; the
  # caller retires the job and reports it as failed
  if not isinstance(result := response.get(JobKey.RESULT), list) or not result:
    return None

  # a malformed request (e.g. `section_id` without a matching `expert`) or a malformed
  # attachment entry yields nothing to apply either, and the caller retires the job the same way;
  # a result file that cannot be read right now is no verdict on the job, so that error goes up
  try:
    agent_body, _phase, owner, attachments = _build_agent_body(jdir, request, response, document, placement)
  except (KeyError, PayloadError):
    return None

  # the answer goes into the operator's current document the way it goes into a part of it
  return _part_landing.graft(
      text, agent_body, ending = ending, owner = owner, position = request.get(JobKey.POSITION),
  ), attachments


# ------------------------------------------------------------- consume (§1c)


def _restore_attachments(
    repo: Path, folder: Path, places: list[str], earlier: list[dict[str, bytes]], tracked: set[str],
    created: list[Path],
) -> bool:
  """
  Put attachments back to the state they had before the jobs being taken out of a landing wrote them.

  Each place returns to what the earlier jobs of the same call left under it, or, when none of them wrote it, to its
  committed version, or is removed when it was new. The folders those jobs' landings created are removed once
  they are empty again.

  Notes:
    - An attachment that cannot be put back is named on stderr, and the others are still put back.
    - A created folder that is not empty, or cannot be removed, is left in place.
    - Never raises `OSError`.

  Args:
    repo: Absolute path to the repository root.
    folder: The document's folder, which the places are relative to.
    places: The attachment places to put back.
    earlier: What each earlier job of this call that stays landed wrote, in landing order: place to bytes.
    tracked: The attachment places that were tracked, unmodified files when the call began.
    created: The folders the landings being taken out created.

  Returns:
    `True` when every named attachment is back in its earlier state; `False` when at least one could not be put
    back.
  """
  # whether every attachment is back in its earlier state
  is_restored = True

  # each place goes back on its own
  for place in places:
    dest = folder / place

    # one attachment that cannot be put back must not stop the others; it is named, never passed over in silence
    try:
      held = next(( written[place] for written in reversed(earlier) if place in written ), None)

      # what an earlier job of this call wrote comes back from memory
      if held is not None:
        _atomic_io.write_bytes_atomic(dest, held)

      # a file the call found tracked and unmodified gets its committed version back
      elif place in tracked:
        _git_ops.restore_from_head(repo, dest)

      # a place that was new goes, unless its write never happened or something else now sits there
      elif dest.is_file():
        dest.unlink()
    except (OSError, GitOpsError) as error:
      sys.stderr.write(f"collect-job: attachment {dest} could not be put back ({type(error).__name__}: {error})\n")
      is_restored = False

  # a folder a landing created goes once nothing is left in it, the deepest first; one still holding a file stays
  for created_folder in sorted(set(created), key = lambda path: len(path.parts), reverse = True):
    with contextlib.suppress(OSError):
      created_folder.rmdir()
  return is_restored


def _folder_in_repo(repo: Path, file_path: Path) -> Path:
  """
  Work out the repo-relative folder of a review document.

  Args:
    repo: Absolute path to the repository root.
    file_path: Absolute path to the review document.

  Returns:
    The document's folder relative to the repository root, taken from the path as given, normalised.

  Raises:
    ValueError: When the folder is not inside the repository, as given or once its links are followed, or
      cannot be resolved.
  """
  folder = Path(os.path.normpath(file_path.parent))

  # a folder that leaves the repository through a link is outside it too: git answers for nothing there
  try:
    is_inside = folder.is_relative_to(repo) and folder.resolve().is_relative_to(repo.resolve())
  except RuntimeError as error:
    raise ValueError(f"the document's folder {folder} cannot be resolved: {error}") from error

  # guard: nothing is landed for a document outside the repository
  if not is_inside:
    raise ValueError(f"the document's folder {folder} is not inside the repository {repo}")
  return folder.relative_to(repo)


def _list_handed(repo: Path, document: Path, request: dict) -> tuple[str, ...]:
  """
  List the parts whose text a job was handed.

  Args:
    repo: Absolute path to the repository root.
    document: The review document.
    request: Parsed `request.json` contents.

  Returns:
    Their places relative to the document's folder; a part that is gone or lies outside that folder is left out.
  """
  named = { entry.get(JobKey.PATH) for entry in request.get(JobKey.PARTS) or () if entry.get(JobKey.SOURCE) }
  return tuple(part.relative_to(document.parent).as_posix() for part in _parts.list_parts(document)
               if part.relative_to(repo).as_posix() in named)


def _read_placements(repo: Path, candidates: list[Path], document: Path) -> dict[Path, _Placement]:
  """
  Decide, before anything is written, where the files that finished writers' jobs bring land.

  Args:
    repo: Absolute path to the repository root.
    candidates: The job bundles about to be landed.
    document: The review document the jobs target.

  Returns:
    Each writer's completed edit, and each main writer's empty answer to parts it was handed, mapped to the
    placement of its files. A bundle whose files cannot be read, or whose entries name no plain file, has no entry,
    and each such job is judged by the landing itself.
  """
  placements: dict[Path, _Placement] = {}

  # each main writer's completed edit is placed once; the landing reuses the placement
  for jdir in candidates:
    try:
      request = json.loads((jdir / JobFile.REQUEST).read_text(encoding = "utf-8"))
      response = json.loads((jdir / JobFile.RESPONSE).read_text(encoding = "utf-8"))

      # the parts the author was given as text
      handed = _list_handed(repo, document, request) if request.get(JobKey.MODE) == Phase.MAIN else ()

      # an author that changed nothing has answered the parts it was handed all the same
      if handed and response.get(JobKey.OUTCOME) == Outcome.EMPTY:
        placements[jdir] = _Placement({}, "", "", handed = handed)

      # guard: only a completed edit carries further files
      if response.get(JobKey.OUTCOME) != Outcome.EDITED:
        continue
      names = _attachment_names(request, response, jdir, document)

      # a section writer brings nothing but its section in the document's parts
      if request.get(JobKey.MODE) != Phase.MAIN:
        places = _part_landing.find_places(document, names, jdir / _RESULT_DIR)
        tag = _build_section_head(request)[0].splitlines()[1]
        placements[jdir] = _Placement(
            places, "", "", frozenset(places),
            tuple(_part_landing.list_owned(document, tag, places.values())),
        )
        continue
      body = _read_result_body(jdir, response, document)
      placements[jdir] = _place_attachments(document, body, names, jdir)._replace(handed = handed)
    # waiver: a bundle's own files are untrusted data — whatever their content raises is the landing's to judge
    except Exception:  # pylint: disable=broad-exception-caught
      continue
  return placements


def _read_attachment_states(
    repo: Path, rel_folder: Path, placements: dict[Path, _Placement],
) -> tuple[set[str], set[str], set[str]]:
  """
  Ask git, before anything is written, about every file the jobs may replace beside the document, and name the paths
  asked about.

  Args:
    repo: Absolute path to the repository root.
    rel_folder: The document's folder relative to the repository root; the files land in or under it.
    placements: The placement of every job that could be read ahead of the landing.

  Returns:
    Three sets: the repo-relative paths git cannot give back as they lie (untracked, ignored, modified, staged or
    deleted); the places (relative to the document's folder) of the files that are tracked, unmodified files
    right now; and every repo-relative path git was asked about. A file whose path is in the first set or whose
    place is in the second is a file git knows; any other asked-about path is a new file. A job without
    a placement adds no path, so it is held back by the landing.

  Raises:
    ValueError: When git cannot be launched or fails.
  """
  # every place of every placed job, by the repo-relative path git is asked about
  paths = {
      (rel_folder / place).as_posix(): place
      for placement in placements.values()
      for place in ( *placement.places.values(), *placement.answered, *placement.created, *placement.handed )
  }

  # guard: a batch that puts nothing beside the document asks git nothing
  if not paths:
    return set(), set(), set()

  # git is asked once for every path; a path it reports is one whose present content it could not give back.
  # A git that cannot be launched, or that fails, leaves the question open for every job, so the call stops
  try:
    dirty = set(_git_ops.read_status(repo, [ repo / path for path in sorted(paths) ]))
  except (GitOpsError, OSError) as error:
    raise ValueError(f"the attachment paths cannot be checked against git: {error}") from error
  tracked = { place for path, place in paths.items() if path not in dirty and (repo / path).is_file() }
  return dirty, tracked, set(paths)


def _missing_folders(folder: Path, places: dict[str, bytes]) -> list[Path]:
  """
  List the folders a landing of attachments would have to create.

  Args:
    folder: The document's folder, which the places are relative to.
    places: The attachments about to land, by place.

  Returns:
    Every folder between the document's folder and an attachment's place that does not exist yet, deepest first.
  """
  # each folder on the way to each place, once, when it is not there yet
  missing = { held for place in places for held in _folders_between(folder, folder / place) if not held.exists() }
  return sorted(missing, key = lambda path: len(path.parts), reverse = True)


def _land_attachments(payloads: dict[str, bytes], dest_dir: Path) -> None:
  """
  Write each attachment at its place under a directory, creating the folders it needs.

  Notes:
    - Nothing is undone by this call: when a write fails, the error propagates and the undo is left to the caller.

  Args:
    payloads: The attachments, mapping each place relative to `dest_dir` to its bytes.
    dest_dir: The directory the places are relative to.

  Raises:
    OSError: When a folder cannot be created or a write fails; the places after it are not written.
  """
  # each place is written in declaration order
  for place, content in payloads.items():
    dest = dest_dir / place

    # limit: overwrites any same-named file, authorship unchecked — record the writer per attachment if strays appear
    # the folder is made first; the bytes are swapped in whole, so a write that fails part-way leaves no part of
    # them under the name
    dest.parent.mkdir(parents = True, exist_ok = True)
    _atomic_io.write_bytes_atomic(dest, content)


def consume_job(repo: Path, jdir: Path) -> None:
  """
  Mark one job bundle consumed.

  Guarantees:
    - A job is marked consumed by the core CLI and by nothing else. When core cannot be reached or refuses, the call
      raises `JobConsumeError` and the bundle is left exactly as it was; this module never writes the consumed
      marker itself.

  Args:
    repo: Absolute path to the repository root.
    jdir: Job-bundle directory to consume; its parent/own directory names are the expert
      and job id the `consume-job` CLI call needs.

  Raises:
    JobConsumeError: When the core CLI cannot be resolved, cannot be launched, or exits non-zero.
  """

  # Contract:
  # A job is marked consumed by the core CLI and by nothing else.
  # When core cannot be reached or refuses, the call raises `JobConsumeError` and the bundle is left exactly
  # as it was; this module NEVER writes the consumed marker itself.

  # Domain(review.jobs):
  # # Only the queue's owner retires a job
  # A finished job counts as retired only when the owner of the job queue says so. The owner records the
  # retirement in its own ledger first, so a retirement written past the owner would be one the owner knows
  # nothing about. When the owner cannot be reached or refuses, the job stays finished and is left for a later
  # pass.

  # guard: without the core CLI nothing may mark the job consumed
  try:
    cli = _git_ops.require_core_cli(repo)
  except RuntimeError as error:
    raise JobConsumeError(f"{CoreCommand.CONSUME_JOB} {_job_ref(jdir)}: {error}") from error

  # core owns the bundle's markers and the ledger entry it writes before the marker; its output is taken as
  # bytes, so the exit code alone says whether the job was consumed, whatever core printed
  env = os.environ.copy()
  env[EnvVar.LAZY_REPO_ROOT] = str(repo)
  try:
    proc = subprocess.run(
        [sys.executable, str(cli), CoreCommand.CONSUME_JOB],
        input = json.dumps({JobKey.EXPERT: jdir.parent.name, JobKey.JOB_ID: jdir.name}).encode("utf-8"),
        capture_output = True, env = env, check = False,
    )
  except OSError as error:
    raise JobConsumeError(
        f"{CoreCommand.CONSUME_JOB} {jdir.parent.name}/{jdir.name} could not be launched: {error}"
    ) from error

  # guard: core refused — the job stays as it is for a later pass
  if proc.returncode != 0:
    raise JobConsumeError(
        f"{CoreCommand.CONSUME_JOB} {jdir.parent.name}/{jdir.name} failed: "
        f"{(proc.stderr or proc.stdout).decode('utf-8', errors = 'replace').strip()}"
    )


# ------------------------------------------------------------------- collect


def collect_for_file(repo: Path, file_path: Path, *, before_write: Callable[[], None] | None = None) -> dict:
  """
  Land every DONE-and-not-CONSUMED job targeting `file_path` into the working tree.

  Runs inside the coordinator's own wake. The document's finished jobs are applied in order, expert folders first and
  bundles within each in sorted order, the `active_job` marker is cleared, the document is written once, and only
  then are the jobs consumed in that same order: the applied jobs first, then the ones that could not be applied.
  A job whose attachments could not all be put back is not consumed in that call, and neither is a job held back
  because git was not asked about one of its attachment paths.
  Nothing is committed and no pending wake is raised — the wake being served is the one that asked for this landing,
  and the coordinator's own `commit-doc` carries the result. A failed write leaves every job unconsumed and undoes
  the attachments while the error propagates. An undo returns each attachment to what an earlier job of the same call
  that stays landed wrote under its name, else to its committed version, else removes it when it was new; one that
  cannot be put back is named on stderr, and its job is left finished and unconsumed and listed under `unfinished`.
  Nothing is stored between calls.

  An attachment of a spec catalog document (its frontmatter carries `spec_role`) lands where the spec catalog
  places it inside the document's own folder, and the document's links point there. A job that brings attachments to
  a spec document that is still a lone file is held back while the spec catalog can be reached: nothing of it is
  written, it stays finished and unconsumed, one stderr line names it, and the next sweep gives the document its
  folder and lands the job. An undo also removes the folders the landing created once they are empty again. When the
  placement cannot be had, that job's attachments land beside the document, with one stderr line. Wherever an
  attachment is said below to sit beside the document, it sits at that place.

  A returned file that is a part of the document is grafted onto that part as it stands and marked as changed, and
  what is said below of an attachment's file holds for a part's file too. A part the operator changed or deleted
  after a main writer was asked keeps the operator's state: what that writer returned for it is left out. A main
  writer's reason for keeping the document above its size limit lands with its edit.

  A consume of an applied job that core refuses raises `JobConsumeError` out of the call. The jobs before it stay
  applied and consumed, the document is rewritten to the text holding exactly their results, and the attachments of
  the refused job and of every later job are undone. The error carries in its `summary` what did land, and the jobs
  taken out are still finished, so the next call lands them. When that rewrite itself fails, the results stay in the
  document and their attachments stay beside it.

  Guarantees:
    - `before_write` is called exactly once by every call that gets past the refusals of the whole call, also when
      the document has no finished job, and never by a call that raises before that point. It is called after git,
      the review settings and the document's history have been asked what can refuse the call, and before the call
      writes the document, an attachment or a job marker, or consumes a job.
    - An `empty` job is consumed and counted with the document left byte-identical.
    - Nothing is committed and no `pending_wake` is raised, whatever the batch holds.
    - One finished job whose result cannot be applied never stops the other finished jobs of the document from
      landing, and is never left behind: it is consumed and named under `failed` with its reason, and an edit that
      cannot be applied is traced on stderr and named the same way.
    - A finished writer's job (its request names a `mode`) with outcome `error`, which no later job has replaced,
      lands nothing: it is consumed and named under `failed`.
    - The `failed` reason of such a job names the expert, the section it owns when there is one, the error category
      and the whole error message. The coordinator reads the category from it, `sandbox_denied` among them, so the
      category appears as the job gave it.
    - A coordinator's own job that ended in error (its request names no `mode`) is left untouched by this call: it
      is never consumed and never named under `failed`.
    - A writer's failed job already replaced by a later-queued job of the same expert, document, mode and section
      is left untouched and not named under `failed`: the sweep retires it, whether or not the document is under
      review, and also when the document is gone.
    - A document whose folder is not inside the repository, as given or once its links are followed, is refused
      before anything else happens: `ValueError` is raised, nothing is written, and no job is consumed. A folder
      that cannot be resolved at all is refused the same way. The folder is judged from the path as given,
      normalised.
    - Before anything is written, git is asked once about every path an attachment of a main writer's completed
      edit may take. Each path is asked about literally, never as a pattern; untracked and ignored files are found
      whatever the repository's own status settings say, and a file is named by its own path, not by an ignored
      folder above it. When git cannot be asked (it cannot be launched or it fails), the whole call is refused:
      `ValueError` is raised, nothing is written, the document is left unchanged, and no job is consumed. A job one
      of whose attachment paths git was not asked about, because its files could not be read ahead of the landing,
      is held back for that call: nothing of it is written, it is not consumed and not named under `failed`, one
      stderr line names it, and a later pass lands it. A job whose attachment name cannot be encoded as a file name
      is unappliable and retired under `failed`, and never stops the call.
    - A job that passes every other landing check (its result reads and applies, its entries are acceptable) but
      one of whose attachment paths is untracked, ignored, modified, staged or deleted is unappliable: nothing of
      it is written, neither document text nor attachment. It is consumed and named under `failed`, its reason
      names each such repo-relative path, and the other jobs of the batch still land. Such a job never stops the
      call and is not met again by a later call. A job that fails another landing check first is judged by that
      check alone, whatever lies under its attachment names. The earlier version of every file an attachment
      replaces must be one git can give back, since the undo relies on it.
    - A job bundle whose `request.json`, `response.json`, result document or result attachment cannot be read
      right now (reading raises `OSError`) is left uncollected and unconsumed, traced on stderr, and not named
      under `failed`; a later pass retries it. It is also reported to the error ledger as a warning incident for
      the bundle, and a bundle whose files read closes such an earlier incident, whatever the job's verdict.
    - A job's result lands whole or not at all: when one of its attachments cannot be put beside the document,
      its document text is not landed, every attachment of the job already written in this pass is undone as the
      undoing bullet below states, its attachment paths are not reported under `landed`, and the job is consumed
      and named under `failed`; the other jobs of the batch still land. One exception: when that undo itself cannot
      put every attachment back, the bullet on an attachment that cannot be put back states what holds, and the job
      is then not retired in that call.
    - Finding the finished jobs of the document never raises and is never stopped by what is not its finished work.
      A bundle that is not finished or is already consumed, dead or cancelled is not read at all. A finished bundle
      whose own request can never be used, because it is not a request object or it names a target that cannot be
      turned into a path, is stepped over with one stderr line, and the sweep retires it. A bundle whose files
      cannot be read right now is stepped over with one stderr line and left for a later pass; it is also reported
      to the error ledger as a warning incident for that bundle, which a later read of it closes. A job-marker
      sidecar that exists but cannot be read, or that reads but is no store, is never read as "no document": a bundle
      addressed only through it is stepped over the same way, with one stderr line, and left uncollected. A queue
      folder that cannot be listed is stepped over with one stderr line.
    - A batch in which at least one job applied lands whole or not at all. The `active_job` marker is cleared first
      and the document is written second, and only when its text changed. When either write raises, every
      attachment this call put beside the document is undone as the undoing bullet below states, no job of the
      batch is consumed, and the error propagates, so a later pass lands the whole batch again. A batch in which
      no job applied writes nothing and retires its failed jobs at once.
    - Taking jobs out of a landing (a refused consume of job k takes out k and every later job), undoing one job
      whose attachment write failed part-way, and undoing everything after a failed marker or document write put
      every attachment concerned back to the state it had before those jobs wrote it. A name goes back to the bytes
      an earlier job of the same call that stays landed wrote under it. For a name no such job wrote, it goes back
      to the committed version of a file that was tracked when the call began, restored into the working tree only,
      or is removed when the name was new. A failed put-back of one attachment raises nothing of its own: that
      attachment is named on stderr, the other attachments are still put back, and the error that caused the undo,
      if there is one, stays the one raised.
    - A job whose own attachment write failed, and whose attachments could then not all be put back, is not retired
      in that call: it stays finished and unconsumed, is named on stderr, and is listed in the summary under
      `unfinished` as `<expert>/<job id>`. It is not listed under `failed`. After a refused consume, when the
      document was rewritten but an attachment of the jobs taken out could not be put back, the jobs taken out are
      listed under `unfinished` in the `JobConsumeError` summary. The key is absent when there is no such job, and
      `collect-job` exits 1 when a returned summary carries it, so a landing whose summary carries it must not be
      committed. The working tree is then dirty. Under the daemon,
      its working-tree check stops on it and its discard restores it, after which a later pass lands the unconsumed
      jobs again.
    - A `main` job with outcome `edited` or `empty` on a report-class document whose response carries no
      `plan_verdict`, or one that is neither `sufficient` nor `new-plan`, is a job whose result cannot be applied:
      its reason names the field. The verdict of the last applied such job is stored as the document's `verdict` job
      marker under the document's repository root, in the write that clears `active_job` when the call's repository
      is that root; a batch without one leaves the stored verdict as it was. On any
      other class the field is ignored. When the document has finished jobs and its review settings cannot be read,
      the call is refused with `ValueError` before anything is written: no job is consumed and the next pass
      retries; such settings are never read as "not a report".
    - A `validation` job with outcome `edited` or `empty` lands like any other section job when its
      `validation_verdict` is absent or `fix-document`. `fix-source` lands only when its request carries
      `may_fix_source: true`, its outcome is `edited` and its section holds a finding. Any other value, and
      `fix-source` without those, is a job whose result cannot be applied: its reason names the field. On any other
      mode the field is ignored.
    - The section of each applied `validation` job joins the document's `source_sections` job marker when its
      verdict is `fix-source` and leaves it otherwise; the sections of validators that did not land keep their
      place. The marker holds the section ids sorted and joined by single spaces, and is cleared when none is left.
    - A job whose result cannot be applied is, when the call returns, consumed and named under `failed` with its
      reason, and nothing of its result is in the document. When the call raises instead, the jobs of this kind
      not yet consumed stay finished, are not listed under `failed`, and the next pass reports them.
    - A refused consume of a job whose result could not be applied leaves that job finished; it is not listed under
      `failed` in that call's summary, and the next pass reports it.
    - For a job whose result can be applied, after any call that returns, or raises without the double fault
      below, the result is in the document if and only if that job is consumed; the one other exception is a
      process killed between the writes and a job's consume. Such a kill leaves the document and the attachments
      written in the working tree with the jobs unconsumed: the tree is dirty, and under the daemon its working-tree
      check stops on it and its discard rolls it back, after which a later pass lands those jobs again. Jobs are
      consumed in the order they were applied, and only through core. When the consume of one job is refused, the
      jobs before it stay applied and consumed, and the document is rewritten to the text holding exactly their
      results (the text as it was read when the refused job is the first). The document is rewritten first, and
      only after that succeeded are the attachments of the refused job and of every later job undone, as the
      undoing bullet above states. `JobConsumeError` is raised carrying, in its `summary`, what did land. The jobs
      taken out are still finished, so the next pass lands them: a discarded tick whose consumes are rolled back
      therefore re-lands exactly those jobs, and no job whose result can be applied is retired while its result is
      missing from the document.
    - Double fault: when the corrective rewrite itself fails, the original `JobConsumeError` is still the one
      raised and its `summary` carries the key `unconsumed`, a list of `"<expert>/<job id>"` in landing order of
      the jobs whose results are in the document while unconsumed: the refused job and every later applied job.
      The key is absent from every summary without a double fault, so a document whose summary carries it must not
      be committed. The attachments of those jobs stay beside the document so its links to them hold, stderr names
      the jobs, and a later pass may apply them a second time.
    - A main writer's finished job does not land when the document's `dispatch_sha` marker is set and a later commit
      on the document, not marked `Lazy-Watch: skip`, has an author outside the review system: nothing of it is
      written, it is consumed, and its `failed` entry carries `stale: true`. An answer that returns parts of the
      document lands them, and only its text for the document itself, the parts that text alone lists included, is
      left out. With the marker absent, or with only system and bookkeeping commits after it, the job lands as any
      other; jobs of every other mode are not judged by the marker, and a batch holding none of a main writer's jobs
      is never refused on its account. With such a job in the batch, job markers that cannot be read refuse the call
      with `ValueError`, and so do, with the marker set, settings or a history that cannot be read: nothing is
      written and no job is consumed. The marker is only read: a landing never clears it.
    - When a main writer's answer was taken in or retired as stale, the summary names under `stale_parts` every file
      of the document that somebody outside the review system committed to after the dispatch, a deleted part
      included, whether or not the answer brought it.

  Args:
    repo: Absolute path to the repository root.
    file_path: Absolute path to the review document.
    before_write: Called when git, the settings and the history have been asked and before the document, an
      attachment or a job is touched, so a caller can guard the rest against an interruption; `None` calls nothing.

  Returns:
    `{"collected": N}` — the number of jobs landed by this call: `edited` payloads applied plus `empty` writers
    drained; jobs retired under `failed` are not counted. A batch that put
    attachments beside the document carries the additional `"landed"` key listing their repo-relative paths; a
    batch that landed none omits the key entirely, so a document-only landing reports the summary it always
    has. When some job's result could not be applied, the summary also carries a `"failed"` key listing one
    `{job_id, reason}` entry per such job (plus `stale: true` for a main writer's job the operator overtook), and
    omits it otherwise; the reason of a job whose attachment would
    replace a file git cannot give back names each such repo-relative path. This holds for the
    `{"collected": 0}` result too. When some finished job was left unconsumed because an attachment of it could
    not be put back, the summary also carries an `"unfinished"` key listing them as `<expert>/<job id>`, and omits
    it otherwise; a caller must not commit a landing whose summary carries it. The document is left untouched
    when `N` is `0`. A returned summary never carries `"unconsumed"`; that key rides only on
    `JobConsumeError.summary`, as stated under `Raises`. When files the operator changed after a main writer was
    asked are named for its answer, the summary carries `"stale_parts"` with their repo-relative paths. When a
    landed main writer's edit left a file above its size limit that its request did not name, the summary carries
    `"oversize"` with one record per such file.

  Raises:
    OSError: When the document cannot be read, or when the marker sidecar or the document cannot be written; the
      attachments this call put beside the document were undone and no job was consumed. Also when the landed
      document cannot be read for its size, after the jobs are consumed.
    ParseError: When the landed document, read for its size after the jobs are consumed, has an opening frontmatter
      fence with no matching closing fence.
    JobConsumeError: When core refuses a consume or cannot be reached for it; its `summary` says what landed,
      carries `"unfinished"` when an attachment of the jobs taken out could not be put back (such a landing is
      not to be committed), and the results of the unconsumed jobs were taken out again. When
      that corrective rewrite itself fails (a double fault), the `summary` additionally carries `"unconsumed"`, a
      list of `"<expert>/<job id>"` in landing order naming the jobs whose results are in the document while
      unconsumed; the key is absent otherwise.
    RuntimeError: When the document has finished jobs and no core CLI is resolvable to read its review class;
      nothing is written and no job is consumed.
    ValueError: When the document has finished jobs and its review settings cannot be read, or when the document is
      not UTF-8 text (`UnicodeDecodeError`), or when its folder is not inside the repository, as given or once its
      links are followed, or cannot be resolved, or git cannot be launched or fails, or when the system's author
      settings or the document's history cannot be read for a main writer's job; nothing is written, nothing is
      applied and no job is consumed.
  """

  # Domain(review.jobs):
  # # An empty verdict still closes the round
  # A section writer that finds nothing to change is not a failure to land — its verdict is
  # consumed exactly like a writer that produced an edit, only without touching the document.
  # A batch made entirely of such empty verdicts leaves the document untouched: the round
  # still closes within the same wake, but nothing new enters the document's history.

  # Contract:
  # Finding the finished jobs of the document NEVER raises and is NEVER stopped by what is not the document's
  # finished work. A bundle that is not finished or is already consumed, dead or cancelled is not read at all.
  # A finished bundle whose own request can never be used, because it is not a request object or it names a
  # target that cannot be turned into a path, is stepped over with one stderr line, and the sweep retires it.
  # A bundle whose files cannot be read right now is stepped over with one stderr line and left for a later pass.
  # A job-marker sidecar that exists but cannot be read, or that reads but is no store, is NEVER read as "no
  # document": a bundle addressed only through it is stepped over the same way, with one stderr line, and left
  # uncollected.
  # A queue folder that cannot be listed is stepped over with one stderr line.

  # Contract:
  # A document whose folder is not inside the repository, as given or once its links are followed, is refused
  # before anything else happens: `ValueError` is raised, nothing is written, and no job is consumed.
  # A folder that cannot be resolved at all is refused the same way.
  # The folder is judged from the path as given, normalised.

  # a document outside the repository is refused here, before anything is written
  rel_folder = _folder_in_repo(repo, file_path)

  # every DONE bundle targeting the document is a landing candidate
  candidates =[jdir for jdir in find_job_dirs_for_file(repo, file_path) if read_job_status(jdir) == JobStatus.DONE]

  # Contract:
  # Before anything is written, git is asked once about every path an attachment of a main writer's completed edit
  # may take. Each path is asked about literally, never as a pattern; untracked and ignored files are found whatever
  # the repository's own status settings say, and a file is named by its own path, not by an ignored folder above it.
  # When git cannot be asked (it cannot be launched or it fails), the whole call is refused: `ValueError` is raised,
  # nothing is written, the document is left unchanged, and no job is consumed.
  # A job one of whose attachment paths git was not asked about, because its files could not be read ahead of the
  # landing, is held back for that call: NOTHING of it is written, it is NOT consumed and NOT named under `failed`,
  # one stderr line names it, and a later pass lands it.
  # A job whose attachment name cannot be encoded as a file name is unappliable and retired under `failed`, and
  # NEVER stops the call.

  # where each main writer's attachments land is decided once, before anything is written; git is then asked
  # once which files an attachment may replace it can give back, and each job is judged by the answer for its own
  # attachments
  is_waiting = _is_lone_spec_document(file_path) and _find_specs_cli(file_path) is not None
  held = { jdir for jdir in candidates if is_waiting and _brings_attachments(jdir) }
  placements = _read_placements(repo, [ jdir for jdir in candidates if jdir not in held ], file_path)
  dirty, tracked, asked = _read_attachment_states(repo, rel_folder, placements)

  # the document text accumulates payloads across the batch; `steps` keeps, per applied job in order, what
  # the text was before it and what it wrote beside the document
  # the ending is decided once from the file as read; every payload is applied to the LF text
  original = _atomic_io.read_text(file_path)
  text, ending = _atomic_io.to_lf(original)
  steps: list[_Step] = []

  # the jobs whose result could not be applied, each with the reason the caller is told
  failed: list[tuple[Path, str]] = []

  # the jobs left finished and unconsumed because an attachment could not be put back to its earlier state
  unfinished: list[str] = []

  # Contract:
  # When the document has finished jobs, its review class is read before anything is written. Settings that cannot
  # be read refuse the whole call with `ValueError`: nothing is written, no job is consumed, and every job stays
  # finished for the next pass. They are NEVER read as "not a report".

  # whether the document is a report is read once, before any job, so unreadable settings or an unreachable core
  # refuse the call instead of failing each job; the plan verdict of the last applied main job is what the marker
  # write stores
  is_report = bool(candidates) and _is_report_document(file_path)
  verdict: str | None = None

  # the verdicts the applied validators gave, by section: whether each asked for its own document to be fixed
  source_verdicts: dict[str, bool] = {}
  returned_request: tuple[dict, list[str]] | None = None

  # Contract:
  # A main writer's finished job (outcome `edited` or `empty`) MUST NOT land when the document's `dispatch_sha`
  # marker is set and a commit newer than it on the document has an author outside the review system and carries no
  # `Lazy-Watch: skip` trailer: nothing of the job is written, it is consumed, and its `failed` entry carries
  # `stale: true`. The one exception is an answer that returns parts of the document: its files land, but for the
  # parts named under `stale_parts`, and its text for the document itself, the parts that text alone lists
  # included, is left out. With the marker absent, or with only system and bookkeeping commits after it, the job
  # lands as any other. Jobs of every other mode are not judged by the marker, and a batch holding none of a main
  # writer's jobs is never refused on its account. With such a job in the batch, job markers that cannot be read
  # refuse the whole call with `ValueError`, and so do, with the marker set, settings or a history that cannot be
  # read: nothing is written and no job is consumed. The marker is only read: a landing NEVER clears it.

  # Domain(review.jobs):
  # # The operator wins over a main writer's answer written before the operator spoke
  # A main writer replaces the whole document with its answer. When the operator changed the document after that
  # writer was asked and before its answer came back, the answer was written without the operator's change and
  # would erase it. So the answer's text for the document is thrown away. An answer that brings no parts of a split
  # document is thrown away whole and its job is closed so it cannot come back. An answer that does bring parts still
  # lands them, and only the document's own text is left out. Either way the review is told the answer was stale, so
  # the writer is asked again on the document as it now stands. Changes the review system made itself in between do
  # not make an answer stale, and neither does bookkeeping another system did, such as the document's move into a
  # folder of its own. A writer asked before this safeguard existed carries no remembered revision, and its answer
  # lands as it always did. Writers of a single section are not judged this way, because their answers replace only
  # their own section.

  # only a batch holding a main writer's job is judged by the dispatch commit; a request that cannot be read
  # names no mode here and is judged where its job is opened
  has_main = _has_main_job(candidates)

  # whether the operator overtook the main writer is asked once, before any job, so a refusal stops the whole call
  is_overtaken = has_main and _query_operator_overtook(
      repo, file_path, _read_dispatch_marker(repo, file_path, JobMarker.DISPATCH_SHA))
  dispatch_head = _read_dispatch_marker(repo, file_path, JobMarker.DISPATCH_HEAD) if has_main else None
  stale = _part_landing.list_stale(repo, file_path, dispatch_head) if has_main else set()
  deleted = _part_landing.find_deleted(repo, file_path, dispatch_head) if has_main else {}

  # Contract:
  # When a main writer's answer was taken in or retired as stale, the summary names under `stale_parts` every file
  # of the document that somebody outside the review system committed to after the dispatch, and every part that
  # was deleted since, whether or not the answer brought it. The writer has to be asked again before the document
  # is approved.

  # the files the operator changed after the author was asked, named once an answer of the author is met
  overtaken = sorted({ *stale, *deleted.values(), *([ file_path.name ] if is_overtaken else []) })
  left_out: list[str] = []
  is_answered = False

  # Contract:
  # A DONE job with `outcome == "empty"` is consumed and counted with the document left
  # byte-identical: no text change is applied for it, and a batch of only-empty jobs still
  # clears the `active_job` marker — the round closes instead of stranding the marker until
  # the daily sanitizer.

  # Contract:
  # `before_write` is called exactly once by every call that gets past the refusals of the whole call, also when the
  # document has no finished job, and NEVER by a call that raises before that point. It is called after git, the
  # review settings and the document's history have been asked what can refuse the call, and before the call writes
  # the document, an attachment or a job marker, or consumes a job.

  # from here on the call writes, so the caller may close it to interruptions
  if before_write is not None:
    before_write()

  # apply each parseable bundle: `edited` lands its payload, `empty` is drained content-free
  for jdir in candidates:

    # Contract:
    # One finished job whose result cannot be applied never stops the other finished jobs of the
    # same document from landing, and is never left behind: it is consumed and named under
    # `failed` with its reason, so the caller decides the turn instead of the sweep re-raising it.

    # the per-job boundary — a bundle of the wrong shape or with an unparsable result is this
    # job's own failure, and `text` is only replaced once a job has applied cleanly; a bundle whose files read
    # closes what an earlier failed read of it opened, whatever the job's verdict
    unreadable = _error_report.build_incident(PluginErrorIncident.BUNDLE_RESPONSE, repo, jdir)
    is_unreadable = False
    try:
      request = json.loads((jdir / JobFile.REQUEST).read_text(encoding = "utf-8"))
      response = json.loads((jdir / JobFile.RESPONSE).read_text(encoding = "utf-8"))

      # Contract:
      # A finished writer's job (its request names a `mode`) with outcome `error`, which no later job has replaced,
      # lands nothing: it is consumed and named under `failed`.

      # Contract:
      # The `failed` reason of a writer's job that ended in error names the expert, the section it owns when there
      # is one, the error category and the whole error message. The coordinator reads the category from this
      # reason, `sandbox_denied` among them, so the category MUST appear in it as the job gave it.

      # Contract:
      # A coordinator's own job that ended in error (its request names no `mode`) is left untouched by this call:
      # it is NEVER consumed and NEVER named under `failed`.

      # Contract:
      # A writer's failed job already replaced by a later-queued job of the same expert, document, mode and section
      # is left untouched and NOT named under `failed`: the sweep retires it, whether or not the document is under
      # review, and also when the document is gone.

      # Domain(review.jobs):
      # # A writer that ended in error has failed its turn
      # A writer whose job ended in error has failed its turn for good, because the runtime spends its own retries
      # before the job counts as finished. Nothing of such a job reaches the document. The job is taken in, which
      # also closes its incident, and the coordinator is told the expert, the section it owns when there is one, the
      # kind of failure and the message. The coordinator then decides what happens to the turn. A turn that was
      # already asked again is not put before it. A coordinator's own failed job is not a writer's turn and is not
      # taken in this way.

      # a writer that ended in error lands nothing and is retired with what it reported; a failure a later job
      # already replaced is the sweep's to retire
      if _is_failed_turn(request, response):
        if not _is_superseded(repo, jdir, request, file_path):
          failure = _build_failure_reason(jdir, request, response)
          sys.stderr.write(f"collect-job: {jdir}: {failure}\n")
          failed.append(( jdir, failure ))
        continue

      # Contract:
      # A `main` job that will be consumed (outcome `edited` or `empty`) on a report-class document MUST carry
      # `plan_verdict` set to `sufficient` or `new-plan`. A job without it, or with any other value, is retired
      # under `failed` with a reason naming the field, and nothing of it lands. On any other class, and on any
      # other mode, the field is ignored.

      # what the job is: whether its outcome is one the landing consumes, and whether a main writer gave it
      job_verdict: str | None = None
      job_source: tuple[str, bool] | None = None
      is_consumable = response.get(JobKey.OUTCOME) in (Outcome.EDITED, Outcome.EMPTY)
      is_main_job = is_consumable and request.get(JobKey.MODE) == Phase.MAIN

      # guard: a main writer's answer the operator overtook lands nothing and is retired as stale; one that also
      # brings parts of the document loses only the document's own text
      placement = placements.get(jdir)
      is_text_stale = is_overtaken and is_main_job

      # a list of parts that is thrown away with the text makes no part
      if is_text_stale and placement is not None:
        placement = placement._replace(created = {})
      left_out = overtaken if is_main_job else left_out
      if is_text_stale and not (placement is not None and placement.parts):
        sys.stderr.write(f"collect-job: {jdir}: {_STALE_REASON}\n")
        failed.append(( jdir, _STALE_REASON ))
        continue

      # a report's main writer owes a plan verdict, and a job that withholds it lands nothing
      if is_report and is_main_job:
        reason = _verdict_failure(response)
        # guard: a missing or unknown verdict retires the job as failed, and nothing of it lands
        if reason is not None:
          sys.stderr.write(f"collect-job: {jdir}: {reason}\n")
          failed.append(( jdir, reason ))
          continue
        job_verdict = response[JobKey.PLAN_VERDICT]

      # Contract:
      # A validator's job that will be consumed lands like any other section job when its `validation_verdict` is
      # absent or `fix-document`; `fix-source` lands only when its request carries `may_fix_source: true`, its
      # outcome is `edited` and its section holds a finding. Any other value, and `fix-source` without those,
      # retires the job under `failed` with a reason naming the field, and nothing of it lands. On any other mode
      # the field is ignored.

      # a validator says whose document must change, and a verdict it may not give lands nothing
      if is_consumable and request.get(JobKey.MODE) == Bucket.VALIDATION:
        reason = _validation_verdict_failure(jdir, request, response, file_path)
        # guard: an unknown or unallowed verdict retires the job as failed, and nothing of it lands
        if reason is not None:
          sys.stderr.write(f"collect-job: {jdir}: {reason}\n")
          failed.append(( jdir, reason ))
          continue
        job_source = (
            str(request.get(JobKey.SECTION_ID)),
            response.get(JobKey.VALIDATION_VERDICT) == ValidationVerdictKind.FIX_SOURCE,
        )

      # an `empty` writer finished with nothing to change — count it for consumption as-is, unless the parts it was
      # handed still have to be marked
      is_empty = response.get(JobKey.OUTCOME) == Outcome.EMPTY
      if is_empty and placement is None:
        is_answered = is_answered or is_main_job
        steps.append(_Step(jdir, text, {}, [], []))
        verdict = job_verdict or verdict
        source_verdicts.update([ job_source ] if job_source else [])
        continue

      # Contract:
      # A main writer's completed edit that brings attachments to a spec document still lying as a lone file is held
      # back while the spec catalog's CLI resolves: NOTHING of it is written, it is NOT consumed and NOT named under
      # `failed`, and one stderr line names it. The next sweep gives the document its folder and hands the job over
      # again. When the CLI does not resolve, the job lands with its attachments beside the document.

      # guard: a lone document takes its folder before its first attachments land, and only the sweep moves it
      if jdir in held:
        sys.stderr.write(f"collect-job: {jdir}: {_LONE_DOCUMENT_REASON}\n")
        continue
      outcome_applied = ( text, {} ) if is_empty \
          else _apply_one_job(text, jdir, request, response, file_path, ending, placement)

      # a main writer that could not shorten the document says why, and the reason lands with the edit
      if outcome_applied and is_main_job and not is_empty and not is_text_stale and _SIZE_WAIVER in response:
        outcome_applied = ( _add_waiver(file_path, outcome_applied[0], response), outcome_applied[1] )

      # the attachments are read here, inside the boundary, by the place each takes: one that cannot be read right
      # now leaves the job queued like any other unreadable bundle file
      payloads = _read_payloads(
          jdir, request, file_path, outcome_applied[1] if outcome_applied else {}, placement,
          stale if is_main_job else set(), deleted if is_main_job else {},
      )
    except OSError as error:

      # Contract:
      # A job whose `request.json`, `response.json`, result document or result attachment cannot be read right
      # now (reading raises `OSError`) is left uncollected and unconsumed and is traced on stderr. It is NEVER
      # named under `failed`, so a later pass retries it.

      # the bundle's files cannot be read right now — that is not a verdict on the job's result,
      # so the job is left as it is for a later pass, traced and reported but not retired
      is_unreadable = True
      detail = f"{jdir}: {type(error).__name__}: {error}"
      sys.stderr.write(f"collect-job: {detail}\n")
      _error_report.report_marked_warning(repo, cause = PluginErrorCause.BUNDLE_UNREADABLE, incident = unreadable,
                                          detail = detail)
      continue
    # waiver: the per-job boundary catches every failure type on purpose — a narrower list is
    # what let one wrong-shaped bundle block the landing of its neighbours
    except Exception as error:  # pylint: disable=broad-exception-caught
      sys.stderr.write(f"collect-job: {jdir}: {type(error).__name__}: {error}\n")
      failed.append(( jdir, f"{type(error).__name__}: {error}" ))
      continue
    finally:
      # every way out of the boundary but an unreadable file proves the bundle read
      if not is_unreadable:
        _error_report.resolve_marked(repo, unreadable)

    # an edit whose payload could not be applied is this job's failure too; any other outcome
    # with nothing to apply is not this verb's to judge and stays uncollected
    if outcome_applied is None:
      if response.get(JobKey.OUTCOME) == Outcome.EDITED:
        sys.stderr.write(f"collect-job: {jdir}: {_UNAPPLIED_EDIT_REASON}\n")
        failed.append(( jdir, _UNAPPLIED_EDIT_REASON ))
      continue

    # Contract:
    # A job that passes every other landing check (its result reads and applies, its entries are acceptable) but one
    # of whose attachment paths is untracked, ignored, modified, staged or deleted is unappliable: NOTHING of it is
    # written, neither document text nor attachment. It is consumed and named under `failed`, its reason names each
    # such repo-relative path, and the other jobs of the batch still land. Such a job NEVER stops the call and is not
    # met again by a later call.
    # A job that fails another landing check first is judged by that check alone, whatever lies under its attachment
    # names.
    # The earlier version of every file an attachment replaces must be one git can give back, since the undo relies
    # on it.

    # guard: an attachment path git was never asked about (the job's files could not be read ahead of the
    # landing) says nothing about what lies there now; the job is held back, unconsumed and unreported under
    # `failed`, for a later pass that can ask
    unasked = sorted(path for place in payloads if (path := (rel_folder / place).as_posix()) not in asked)
    if unasked:
      sys.stderr.write(f"collect-job: {jdir}: {_UNASKED_ATTACHMENT_REASON}: {', '.join(unasked)}\n")
      continue

    # a job that passed every other check is refused here when an attachment of it would replace a file git
    # cannot give back: nothing of it is written, and the job is retired with the paths as its reason
    lost = sorted(path for place in payloads if (path := (rel_folder / place).as_posix()) in dirty)
    if lost:
      sys.stderr.write(f"collect-job: {jdir}: {_DIRTY_ATTACHMENT_REASON}: {', '.join(lost)}\n")
      failed.append(( jdir, f"{_DIRTY_ATTACHMENT_REASON}: {', '.join(lost)}" ))
      continue

    # Contract:
    # A job's result lands whole or not at all. When one of its attachments cannot be put beside the document,
    # its document text is NOT landed and every attachment of the job already written in this pass is undone as the
    # rule on undoing attachments states. The job's attachment paths are NEVER reported under `landed`, the job is
    # consumed and named under `failed`, and the other jobs of the batch still land.
    # One exception: when that undo itself cannot put every attachment back, the rule on an attachment that cannot
    # be put back states what holds, and the job is then NOT retired in that call.

    # the attachments ride the document: each lands at its place in or under the document's folder, and a job
    # whose attachment cannot be written is this job's own failure, with nothing of it left behind, the folders
    # its landing created included
    created = _missing_folders(file_path.parent, payloads)
    try:
      _land_attachments(payloads, file_path.parent)
    except OSError as error:
      sys.stderr.write(f"collect-job: {jdir}: {type(error).__name__}: {error}\n")

      # the job's attachments go back to what the earlier jobs of this call left; a job whose attachment
      # cannot be put back is not retired, so the failure stays visible and a later pass meets the job again
      if _restore_attachments(
          repo, file_path.parent, list(payloads), [ done.written for done in steps ], tracked, created,
      ):
        failed.append(( jdir, f"{_UNLANDED_ATTACHMENT_REASON}: {type(error).__name__}: {error}" ))
      else:
        sys.stderr.write(f"collect-job: {jdir}: left finished, an attachment could not be put back\n")
        unfinished.append(_job_ref(jdir))
      continue

    # the whole result is on disk or in hand now, so the job's text joins the batch; what the document
    # held before this job, and what the job wrote beside it, is kept so the job can be taken out again
    landed = [ (rel_folder / place).as_posix() for place in payloads ]
    steps.append(_Step(jdir, text, payloads, landed, created))
    text = text if is_text_stale else outcome_applied[0]
    is_answered = is_answered or is_main_job
    returned_request = ( request, landed ) if is_main_job and not is_empty else returned_request
    verdict = job_verdict or verdict
    source_verdicts.update([ job_source ] if job_source else [])

  # nothing landed — the document stays exactly as found, and the unappliable jobs are retired:
  # left unconsumed they would be counted as finished work by every later sweep
  if not steps:
    return { **_retire_failed(repo, failed, consumed = 0, landed = [], unfinished = unfinished),
             **_name_stale(rel_folder, left_out) }

  # the LF result takes the document's own line ending once, just before it is written
  text = _atomic_io.restore_ending(text, ending)

  # Contract:
  # Landing never creates a commit and never raises a `pending_wake`, whatever the batch holds.
  # The caller runs inside the wake that asked for the landing and owns the single commit that
  # carries the result; a commit here would split that result, and a new wake would re-wake the
  # caller for a landing it is already serving.

  # Contract:
  # A batch in which at least one job applied lands whole or not at all.
  # The `active_job` marker is cleared first and the document is written second, and only when its text changed.
  # When either write raises, every attachment this call put beside the document is undone as the rule on
  # undoing attachments below states, NO job of the batch is consumed, and the error propagates, so a later
  # pass lands the whole batch again.
  # A batch in which no job applied writes nothing and retires its failed jobs at once.

  # Contract:
  # Taking jobs out of a landing (a refused consume of job k takes out k and every later job), undoing one job whose
  # attachment write failed part-way, and undoing everything after a failed marker or document write put every
  # attachment concerned back to the state it had before those jobs wrote it.
  # A name goes back to the bytes an earlier job of the same call that stays landed wrote under it. For a name no
  # such job wrote, it goes back to the committed version of a file that was tracked when the call began, restored
  # into the working tree only, or is removed when the name was new.
  # A failed put-back of one attachment raises nothing of its own: that attachment is named on stderr, the other
  # attachments are still put back, and the error that caused the undo, if there is one, stays the one raised.

  # Contract:
  # A job whose own attachment write failed, and whose attachments could then not all be put back, is NOT retired
  # in that call: it stays finished and unconsumed, is named on stderr, and is listed in the summary under
  # `unfinished` as `<expert>/<job id>`. It is NOT listed under `failed`.
  # After a refused consume, when the document was rewritten but an attachment of the jobs taken out could not be
  # put back, the jobs taken out are listed under `unfinished` in the `JobConsumeError` summary.
  # The key is ABSENT when there is no such job, and `collect-job` exits 1 when a returned summary carries it, so a
  # landing whose summary carries it MUST NOT be committed.
  # The working tree is then dirty. Under the daemon, its working-tree check stops on it and its discard restores
  # it, after which a later pass lands the unconsumed jobs again.

  # Domain(review.jobs):
  # # A landing only replaces what the history can give back
  # A file that a result puts beside the document may replace an earlier file of the same name. Nothing is set aside
  # for it: a landing replaces only a file whose earlier version the document's recorded history already holds
  # unchanged, or puts a file where none was. Where landings normally run, the working copy matches what the history
  # records, so this holds there by itself for every file the history tracks, and the check mainly guards a landing
  # run anywhere else. It is not vacuous even there: the check that the working copy matches the history does not
  # look at a file the history deliberately leaves out, so such a file can lie beside the document in any setting.
  # The history is asked once, before the landing writes anything, about every file a result may replace, and the
  # answer is applied per result. A result that would replace a file the history does not hold exactly as it lies
  # there, because the history does not know it, deliberately leaves it out, it has changed since it was recorded, or
  # it was removed, is not landed at all: nothing of it is written, its job is retired as failed with those files
  # named as the reason, and the other results of the same landing still land. Retiring the job, rather than
  # refusing the landing, is what keeps it from meeting the same file again on every later landing.
  # A result that is unusable for another reason is judged by that reason alone, whatever lies under its file names.
  # Only when the history cannot be asked at all is the whole landing refused, with nothing written.
  # Taking a result back out returns each file it put beside the document to what was there before that result: the
  # file an earlier result of the same landing, which stays put there, wrote under that name; else the version the
  # history records; else nothing, when the file was new.
  # When a file cannot be returned that way, the job is not retired on the strength of that landing: it stays
  # finished and is reported as left unfinished. The working copy then differs from the recorded history, which is
  # noticed where landings normally run, and discarding the unrecorded changes puts everything back, after which the
  # job lands again.
  # A landing cut off part-way leaves unrecorded changes in the working copy and its jobs unretired. Nothing needs
  # recovering beyond the recorded history: the unrecorded changes are discarded and the jobs land again.
  # A document that is itself outside the repository is not landed at all.

  # Contract:
  # The section of each applied validator's job joins the document's `source_sections` marker when its verdict is
  # `fix-source`, and leaves it otherwise; the sections of validators that did not land keep their place. The
  # marker holds the section ids sorted and joined by single spaces, and is cleared when none is left.

  # Contract:
  # The plan verdict of the last applied main-writer job of a report-class document is stored as the document's
  # `verdict` job marker under the document's repository root, whatever repository the collect was given; when the
  # collect's repository is that root, the verdict is stored in the same write that clears `active_job`. A batch
  # with no such job leaves the stored verdict as it was.

  # the coordinator collects inside its own wake: worktree write only, its `commit-doc`
  # carries the result and no new wake is raised for a landing already being served
  is_written = False
  try:
    # the marker write that closes the writer's turn also carries the report's plan verdict, when one landed; the
    # verdict is keyed by the document's repository root, so a document in another, nested checkout gets it its own
    # write
    markers: dict[str, str | None] = { JobMarker.ACTIVE_JOB: None }

    # what the author was handed is answered now
    if is_answered:
      markers[JobMarker.EDITED_PARTS] = None
    verdict_repo = _finalize.query_repo_root_for(file_path)
    verdicts = _cycle_verdict_markers(verdict_repo, file_path, verdict, source_verdicts)
    if verdict_repo.resolve() == repo.resolve():
      markers.update(verdicts)
    elif verdicts:
      _job_markers.update(verdict_repo, file_path, verdicts)
    _job_markers.update(repo, file_path, markers)
    if text != original:
      _atomic_io.write_text_atomic(file_path, text)
    is_written = True
  finally:
    if not is_written:
      # nothing of this pass stays beside the document either
      _restore_attachments(
          repo, file_path.parent, list(dict.fromkeys(place for step in steps for place in step.written)), [],
          tracked, [ folder for step in steps for folder in step.created ],
      )

  # Contract:
  # A job whose result cannot be applied is, when the call returns, consumed and named under `failed` with its
  # reason, and nothing of its result is in the document.
  # When the call raises instead, the jobs of this kind not yet consumed stay finished, are NOT listed under
  # `failed`, and the next pass reports them.

  # Contract:
  # A refused consume of a job whose result could not be applied leaves that job finished. It is NOT listed under
  # `failed` in that call's summary, and the next pass reports it.

  # Contract:
  # For a job whose result can be applied, after any call that returns, or raises without the double fault named
  # below, the result is in the document if and only if that job is consumed. The one other exception is a
  # process killed between the writes and a job's consume. Such a kill leaves the document and the attachments
  # written in the working tree with the jobs unconsumed: the tree is dirty, and under the daemon its working-tree
  # check stops on it and its discard rolls it back, after which a later pass lands those jobs again.
  # Jobs are consumed in the order they were applied.
  # When the consume of one job is refused, the jobs before it stay applied and consumed, and the document is
  # rewritten to the text holding exactly their results; when the refused job is the first, that is the text as
  # it was read.
  # The document is rewritten first, and only after that succeeded are the attachments of the refused job and of
  # every later job undone, as the rule on undoing attachments states. `JobConsumeError` is raised carrying, in
  # its `summary`, what did land.
  # The jobs taken out are still finished, so the next pass lands them: a discarded tick whose consumes are
  # rolled back therefore re-lands exactly those jobs, and no job whose result can be applied is retired while
  # its result is missing from the document.
  # Double fault: when the corrective rewrite itself fails, the original `JobConsumeError` is still the one
  # raised and its `summary` carries the key `unconsumed`, a list of `"<expert>/<job id>"` in landing order of
  # the jobs whose results are in the document while unconsumed: the refused job and every later applied job.
  # The key is ABSENT from every summary without a double fault, so a document whose summary carries it MUST NOT
  # be committed. The attachments of those jobs STAY beside the document so its links to them hold, stderr names
  # the jobs, and a later pass MAY apply them a second time.

  # Domain(review.jobs):
  # # A landed result and its job's retirement agree
  # Two rules apply side by side, depending on whether a job's result can be put into the document at all.
  # A job whose result can be put into the document: its result is in the document if and only if the job has been
  # retired. A landing puts the results in, then asks the owner of the job queue to retire the jobs one by one, in
  # the order their results went in. When the owner refuses one, the landing takes that job's result and the result
  # of every job after it back out of the document, so the document holds exactly the results of the retired jobs.
  # The jobs taken out are still finished, so the next landing lands them. Because the two always agree, nothing
  # has to be remembered between landings: work thrown away together with its retirements is simply landed again.
  # A job whose result cannot be put into the document: it is retired on purpose and reported as failed, and
  # nothing of it is in the document.
  # Two cases fall outside the first rule. When a result cannot be taken back out, the document holds a result
  # whose job is not retired, and whatever that result wrote beside the document stays there too, so the
  # document's references to it hold. When the process dies between writing the document and retiring a job, the
  # same happens, and the unrecorded changes it leaves in the working copy are discarded where landings normally
  # run. In both, a later landing may put the same result in a second time.

  # limit: a process killed between the document write and a job's consume leaves that job applied and
  # unconsumed, and the next pass applies it again — closing it needs the document write and the consume
  # in one transaction owned by the job queue

  # drain the queue only now that the result is on disk, in the order the jobs were applied
  consumed = 0
  for index, step in enumerate(steps):
    try:
      consume_job(repo, step.jdir)
    except JobConsumeError as error:
      # the document must hold exactly what is consumed: this job and every later one are taken out again
      kept_text = original if index == 0 else _atomic_io.restore_ending(step.text_before, ending)
      error.summary = _summarize(
          consumed, [ path for done in steps[:index] for path in done.landed ], [], unfinished,
      )
      left = [ _job_ref(later.jdir) for later in steps[index:] ]

      # results that could not be taken out are named for the caller, which must not commit the document
      error.summary.update(_name_stale(rel_folder, left_out))
      if not _take_out(file_path, steps[index:], kept_text):
        error.summary[_UNCONSUMED] = left

      # the text no longer points at them, so their attachments go back to what the consumed jobs left; jobs
      # whose attachment could not be put back are named as left unfinished
      elif not _restore_attachments(
          repo, file_path.parent, list(dict.fromkeys(place for later in steps[index:] for place in later.written)),
          [ done.written for done in steps[:index] ], tracked,
          [ folder for later in steps[index:] for folder in later.created ],
      ):
        error.summary[_UNFINISHED] = unfinished + left
      raise
    consumed += 1
  all_landed = [ path for step in steps for path in step.landed ]
  oversize = _size_gate.find_returned(file_path, *returned_request) if returned_request is not None else []
  return {
      **_retire_failed(repo, failed, consumed = consumed, landed = all_landed, unfinished = unfinished),
      **_name_stale(rel_folder, left_out),
      **({ _size_gate.OVERSIZE: oversize } if oversize else {}),
  }


def _add_waiver(document: Path, text: str, response: Mapping) -> str:
  """
  Put a main writer's reason for keeping the document above its size limit into the document's new text.

  Args:
    document: The document.
    text: The text the writer's edit lands as.
    response: The writer's answer.

  Returns:
    The text with the reason, or the same text when the reason is unusable or the document takes none, which stderr
    says.
  """
  reason = response.get(_SIZE_WAIVER)

  # guard: a reason is a line of text
  if not isinstance(reason, str) or not reason.strip():
    sys.stderr.write(f"collect-job: {document}: `{_SIZE_WAIVER}` is no reason, the edit lands without it\n")
    return text
  return _size_gate.add_waiver(document, text, reason)


def _name_stale(rel_folder: Path, left_out: list[str]) -> dict:
  """
  Name the files the operator changed after the writer was asked.

  Args:
    rel_folder: The document's folder relative to the repository root.
    left_out: The places of those files relative to that folder.

  Returns:
    The summary key with their repo-relative paths; empty when there are none.
  """
  paths = sorted({ (rel_folder / place).as_posix() for place in left_out })
  return { _STALE_PARTS: paths } if paths else {}


def _summarize(consumed: int, landed: list[str], failures: list[dict], unfinished: list[str]) -> dict:
  """
  Build the summary of a landing.

  Args:
    consumed: The number of jobs consumed.
    landed: The repo-relative paths of the attachments put beside the document.
    failures: One `{job_id, reason}` entry per job whose result could not be applied, plus `stale: true` for a job
      the operator overtook.
    unfinished: The jobs left unconsumed because an attachment could not be put back, as `<expert>/<job id>`; a
      landing carrying them is not to be committed.

  Returns:
    A summary with `collected`, plus `landed`, `failed` and `unfinished` only when they are non-empty; a landing
    whose summary carries `unfinished` is not to be committed.
  """
  # the landed and failed keys are additive: a batch that put no attachment beside the document
  # and lost no job reports the single-key summary it always has, so a caller reading only
  # `collected` sees no change
  # waiver: 'collected'/'landed' are this verb's own wire-shape keys, read by its callers
  return {
      "collected": consumed,
      **({"landed": landed} if landed else {}),
      **({_FAILED: failures} if failures else {}),
      **({_UNFINISHED: unfinished} if unfinished else {}),
  }


def _retire_failed(
    repo: Path, failed: list[tuple[Path, str]], *, consumed: int, landed: list[str], unfinished: list[str],
) -> dict:
  """
  Consume each job whose result could not be applied and list them in the landing's summary.

  Args:
    repo: Absolute path to the repository root.
    failed: Each job-bundle directory whose result could not be applied, with its reason.
    consumed: The number of jobs the landing already consumed.
    landed: The repo-relative paths of the attachments the landing put beside the document.
    unfinished: The finished jobs left unconsumed because an attachment could not be put back, as
      `<expert>/<job id>`.

  Returns:
    The landing's summary, listing the retired jobs under `failed` and the unconsumed ones under `unfinished`; the
    entry of a job retired because the operator overtook it carries `stale: true`.

  Raises:
    JobConsumeError: When core refuses to consume one of the jobs; its `summary` lists only the failed jobs
      consumed so far.
  """
  # a job whose result could not be applied is retired and reported with its reason; one that core refuses
  # to retire stays finished and is reported by the next pass, so it is not in this pass's summary
  failures: list[dict] = []
  for jdir, reason in failed:
    try:
      consume_job(repo, jdir)
    except JobConsumeError as error:
      error.summary = _summarize(consumed, landed, failures, unfinished)
      raise
    failures.append({
        JobKey.JOB_ID: jdir.name, _FAILED_REASON: reason, **({ _STALE: True } if reason == _STALE_REASON else {}),
    })
  return _summarize(consumed, landed, failures, unfinished)


def _take_out(file_path: Path, steps: list[_Step], text: str) -> bool:
  """
  Take the given jobs' results out of the document again.

  Only the document is rewritten; the attachments of the taken-out jobs are left to the caller.

  Notes:
    - Never raises `OSError`: when the rewrite fails, one stderr line names the jobs whose results stay in the
      document while unconsumed.

  Args:
    file_path: Absolute path to the review document.
    steps: The jobs whose results are taken out.
    text: The document text to rewrite the document to.

  Returns:
    `True` when the results were taken out; `False` when the rewrite failed, so the results stay in the document
    and their attachments stay beside it.
  """
  # the document text goes first: while it still holds the results, their attachments must stay beside it
  try:
    if _atomic_io.read_text(file_path) != text:
      _atomic_io.write_text_atomic(file_path, text)
  except OSError as error:
    # the double fault: the results stay in the document while their jobs are unconsumed, their attachments
    # stay with them so the document's links hold, and the refused consume stays the error the caller sees
    names = ", ".join(_job_ref(step.jdir) for step in steps)
    sys.stderr.write(
        f"collect-job: {file_path}: could not take results out again ({type(error).__name__}: {error}); "
        f"in the document while unconsumed: {names}\n"
    )
    return False
  return True


def _job_ref(jdir: Path) -> str:
  """
  Name a job by its expert and its id.

  Args:
    jdir: The job-bundle directory.

  Returns:
    The job's name as `<expert>/<job id>`.
  """
  # two experts may carry a job of the same id, so a job is named by its expert and its id together
  return f"{jdir.parent.name}/{jdir.name}"


# ---------------------------------------------------------------------- tick


def _is_review_active(doc: Path) -> bool:
  """
  Tell whether a document is in the review loop.

  Args:
    doc: The review document.

  Returns:
    True when its frontmatter reads `review_active: true`; False otherwise, including a document that is missing or
    cannot be read right now (reading raises `OSError`).

  Raises:
    UnicodeDecodeError: When the document is not UTF-8 text.
    ParseError: When the document's frontmatter does not parse.
  """
  # a document gone or unreadable is in no review
  try:
    meta, _body = _fm.parse(_atomic_io.read_text(doc))
  except OSError:
    return False
  return str(meta.get(ReviewKey.ACTIVE, "")).strip().lower() == "true"  # waiver: frontmatter literal


def _is_review_bundle(jdir: Path) -> bool:
  """
  Report whether a finished bundle is the review plugin's own, judged from the mark its dispatch set.

  Args:
    jdir: The job-bundle directory.

  Returns:
    True when the bundle's request carries the review plugin's own mark; False when the bundle has no request, the
    request is no JSON object, or it carries no such mark.

  Raises:
    OSError: When the request exists but cannot be read right now.
  """
  request_path = jdir / JobFile.REQUEST

  # guard: a bundle without a request carries no mark of this plugin
  if not request_path.is_file():
    return False

  # a request that cannot be read right now raises to the caller's boundary: that says nothing about whose job
  # it is, so it is never read as "another plugin's"
  request = _read_json_object(request_path)

  # only this plugin's own dispatch sets the mark; a protocol list is no mark, since other jobs copy it
  return request is not None and request.get(JobKey.REVIEW_JOB) is True


def _read_reported_orphans(repo: Path) -> set[str]:
  """
  Read the orphan review jobs a sweep has already reported.

  Args:
    repo: The repository root.

  Returns:
    The job-bundle paths already named once; an empty set when the record is absent or cannot be read.
  """
  # guard: a record that is absent or unreadable forgets nothing it must keep; the orphans are named again
  try:
    data = json.loads((repo / Paths.RUNTIME_DIR / Paths.ORPHANS_SIDECAR).read_text(encoding = "utf-8"))
  except (OSError, ValueError):
    return set()

  # the record is a list of bundle paths
  return { entry for entry in data if isinstance(entry, str) } if isinstance(data, list) else set()


def _write_reported_orphans(repo: Path, reported: set[str]) -> None:
  """
  Record the orphan review jobs already reported, keeping only those still on disk.

  Notes:
    - Writes the record under the repository's runtime directory.
    - A record that cannot be written is dropped without an error; the orphans are then named again next sweep.

  Args:
    repo: The repository root.
    reported: The job-bundle paths named so far.
  """
  path = repo / Paths.RUNTIME_DIR / Paths.ORPHANS_SIDECAR
  kept = sorted(entry for entry in reported if Path(entry).is_dir())

  # guard: nothing to remember and no record to clear, so no file is written
  if not kept and not path.exists():
    return

  # a record the sweep cannot write only means the orphans are named again on the next sweep
  with contextlib.suppress(OSError):
    path.parent.mkdir(parents = True, exist_ok = True)
    _atomic_io.write_bytes_atomic(path, json.dumps(kept).encode("utf-8"))


def _read_json_object(path: Path) -> dict | None:
  """
  Read one JSON file of a job bundle as an object.

  Args:
    path: The bundle's `request.json` or `response.json`.

  Returns:
    The parsed object, or `None` when the file's content can never be read as an object: its bytes are not UTF-8
    text, its text is not JSON, or its JSON value is not an object.

  Raises:
    OSError: When the file cannot be read right now.
  """
  # an unreadable file raises `OSError` to the caller: that says nothing about what the file holds
  raw = path.read_bytes()

  # bytes that are not UTF-8 text, or text that is not JSON, will never become an object
  try:
    data = json.loads(raw.decode("utf-8"))
  except ValueError:
    return None

  # a request or a response is an object; any other JSON value carries no field to read
  return data if isinstance(data, dict) else None


def is_bundle_readable(repo: Path, jdir: Path) -> bool:
  """
  Tell whether every file of a bundle that a landing reads can be read right now, whatever the files hold.

  Notes:
    - Only reads; nothing in the bundle or the repository is changed.

  Args:
    repo: Absolute path to the repository root.
    jdir: The job-bundle directory.

  Returns:
    `False` when a file a landing reads is missing or cannot be read right now, `True` otherwise, also for content
    no landing can use.
  """
  # only a file the host cannot hand over counts; a content no landing can use reads all the same
  try:
    _read_bundle_target(repo, jdir)
  except OSError:
    return False
  # waiver: a request that will never parse was read, and what it holds is the landing's to judge
  except Exception:  # pylint: disable=broad-exception-caught
    pass

  # the response, and each result file it names; a finished job without its response cannot land, so it is not read
  try:
    response = _read_json_object(jdir / JobFile.RESPONSE)
    if response is not None:
      _require_results_readable(jdir, response)
  except OSError:
    return False
  return True


def _require_results_readable(jdir: Path, response: dict) -> None:
  """
  Open every result file a job's response names, to prove each one can be read right now.

  The named files are the document result and any attachment that exists in the bundle's `result/` folder. A response
  with no result list, an entry that names no plain file, a name that no path can carry, a file the bundle never
  wrote, and a symlinked entry are passed over; the landing judges the symlink.

  Args:
    jdir: The job bundle directory.
    response: The parsed response object of the job.

  Raises:
    OSError: When a named result file exists in the bundle but cannot be opened.
  """
  entries = response.get(JobKey.RESULT)

  # guard: a response that names no result list has nothing to open; the landing judges its shape
  if not isinstance(entries, list):
    return
  for entry in entries:
    # an entry that names no plain file, or a name no path can carry, is a malformed result, which the
    # landing retires — not this check's; only a file that is there and cannot be opened raises
    try:
      path = jdir / _RESULT_DIR / _payload.attachment_basename(entry)

      # a file the bundle never wrote, and a symlink, are the landing's to judge too: it refuses a symlink
      # whatever it points at, so only a plain file that is there is opened
      if not path.is_symlink() and path.is_file():
        # waiver: 'rb' is the builtin binary-read file mode, not a domain token
        with path.open("rb"):
          pass
    except (PayloadError, ValueError, TypeError):
      continue


def collect_tick(repo: Path) -> dict:
  """
  Carry the finished work of each review document to its next move when no coordinator job is live for it.

  Finished work reaches the coordinator of its review document whenever no coordinator job is live for that
  document, unless the next move follows plainly from the document's state and the sweep makes it itself. The sweep
  lands a payload and commits only when it makes such a move or hands a landing over to the coordinator; for every
  other document it lands no payload and commits nothing, and the coordinator lands the payload inside its wake.
  Problems are reported in the summary's `error` and never stop the rest of the batch.

  Guarantees:
    - The summary always carries `continued` and `stalled`, also when the sweep ends early.
    - Every pass, also with no job queue, also wakes the coordinator of each stalled review other than the documents
      the pass carried on itself; the number woken is the summary's `stalled`, and a document whose stall wake failed
      is named in `error`.
    - A document counted in `continued`, and a document named in `error` because its landing was left uncommitted,
      never gets a wake raised and never gets a coordinator dispatched by the sweep.
    - A document whose coordinator job is still live never gets a wake raised and never gets a coordinator
      dispatched, and its `active_job` marker is not cleared: it keeps naming the finished job. It is counted in
      `files` but not in `dispatched`, and its jobs stay DONE, so the first sweep after that coordinator job has
      finished, died or been cancelled dispatches them, unless a `collect-job` in the coordinator's wake has landed
      them first. A document whose job-marker sidecar cannot be read at that check is named in `error`, with no wake
      raised and no coordinator dispatched.
    - A spec document that is still a lone file and whose finished work brings its first attachments takes its own
      folder before the work is handed on, and every later step of the sweep uses its new path. A document the spec
      catalog refuses to move, or whose move fails, is logged to stderr and named in `error`: its jobs stay finished,
      no wake is raised and no coordinator is dispatched, and a later sweep tries again. When the spec catalog's CLI
      cannot be resolved, the document stays a lone file and the work is handed on as it is.
    - A document whose dispatch raises is logged to stderr and named in the summary's `error`. The failed dispatch
      consumes no job: every finished job the sweep did not land stays finished, so a future sweep meets the
      document again, and the `job-done` wake raised before the dispatch stays raised. One failing target never
      stops the other targets of the sweep.
    - A finished bundle with no `response.json` is skipped silently: it is not counted, not named in `error`, not
      written to stderr and never consumed by the sweep. It stays in place for the sanitizer to judge.
    - One bundle or target document that cannot be read never stops the sweep: a bundle is named in the summary's
      `error` and every other deliverable document with no live coordinator job is still dispatched in the same
      sweep.
    - A finished bundle whose own request can never be used is retired by the sweep that finds it. That is a request
      that is not a request object (not UTF-8 text, not JSON, or not a JSON object) or one that names a target
      that cannot be turned into a path. Such a bundle is consumed, named once in the summary's `error`, and never
      named by a later sweep. When core refuses that consume, the bundle is not consumed, is named in `error`, and
      the next sweep tries again. A bundle whose files merely cannot be read right now is not consumed: it is
      named in `error` on every sweep and left in place. A bundle whose target is a link loop counts as one that
      cannot be read right now, not as unusable.
    - A finished bundle of a known document whose `response.json` can never be read as a response object (not UTF-8
      text, not JSON, or not a JSON object) is named in the summary's `error`, and the sweep never consumes it. The
      document is counted. When no coordinator job is live for it, its wake is raised and it is handed to the
      coordinator as finished work, and the landing that follows retires the bundle and reports it as failed, after
      which no sweep names it. While a coordinator job is live for it, no wake is raised, nothing is dispatched and
      its `active_job` marker is left as it is, and the hand-over happens on a later sweep. A `response.json` that
      merely cannot be read right now (reading raises `OSError`) is not handed over and not consumed; such a bundle
      is named in `error` on every sweep.
    - A finished bundle is handed over only when the landing will be able to read it. When a result file that an
      `edited` response names exists but cannot be read right now (opening it raises `OSError`), the bundle is not
      counted, not handed over and not consumed: it is named in `error`, and a later sweep hands it over once the
      file reads. A result entry that is a symlink is passed over by this check: the landing judges it. Other
      finished bundles of the same document are still handed over.
    - A DONE job bundle that cannot be resolved to a target file, the job-marker sidecar having been read as a
      store, is the review's own only when its request carries the review ownership mark, which only the review
      plugin's own dispatch sets; a list of review protocols in the bundle's config is never such a
      mark. A bundle without a request, or whose request carries no such mark, belongs to another plugin and is
      skipped silently: never counted, never written to stderr, and never surfaced as an `error`. An own orphan
      is named in the summary's `error` and on stderr on the first sweep that sees it only; later sweeps stay
      silent about it and do not fail because of it. It is never consumed, never counted and never woken for.
      The memory of reported orphans lives under the repository's `.runtime/`, never in a tracked file, and
      forgets a bundle whose directory is gone. A request that cannot be read right now is never read as another
      plugin's: the bundle is named in `error` and kept. Neither kind blocks the rest of the batch.
    - A job-marker sidecar that exists but cannot be read, or that reads but is no store, is never read as
      "no row": a bundle addressed only through it is never skipped silently as foreign. It is left untouched, not
      consumed, not counted, with no wake raised and not retired, and is named in the summary's `error`.
    - Every pass, also with no job queue and when the queue root cannot be listed, ends by setting aside a
      job-marker sidecar that reads but is no store, so such a sidecar blocks wakes and stops for at most one pass.
      The set-aside follows the sweep, so the pass that meets the corrupt sidecar still names a bundle addressed
      only through it. A sidecar that cannot be read, or cannot be moved aside, is told on stderr and in the
      summary's `error`.
    - A document whose frontmatter does not read `review_active: true` is skipped: no wake, no dispatch, not
      counted in `files`, and its finished job bundle is left unconsumed, unless the job is a writer's failed turn
      that a later job has replaced. A document that is missing, or whose reading raises `OSError`, counts as
      outside the review loop and is skipped silently like one. A document that is not UTF-8 text, or whose
      frontmatter does not parse, is not skipped silently: it is logged to stderr and its bundle is named in the
      summary's `error`, with no wake, no dispatch, not counted in `files`, the bundle left unconsumed and tried
      again by a later sweep.
    - A finished writer's job with outcome `error` that a later-queued job of the same expert, document, mode and
      section has replaced is consumed by the sweep itself, whether its document is under review or outside the
      review loop: it raises no wake, dispatches no coordinator and is not counted in `files`. When core refuses the
      consume, the bundle stays unconsumed and is named in `error`, and the next sweep tries again.
    - For a document under review, a finished writer's job (its request names a `mode`) with outcome `error` that no
      later job has replaced counts as finished work: the document is counted in `files`, and when no coordinator job
      is live for it, its `job-done` wake is raised, `active_job` is cleared and the coordinator is dispatched. The
      sweep does not consume the job: the coordinator's `collect-job` does. A coordinator's own failed job (its
      request names no `mode`) never raises a wake.
    - A job queue root that exists but cannot be listed never makes the sweep raise: it returns `files` and
      `dispatched` as zero and an `error` naming the root.
    - An expert folder of the job queue that cannot be listed never stops the sweep and never hides the finished
      work of the other folders: it is named in the summary's `error`, and every other folder is still swept. A
      folder that merely vanished between the two listings holds nothing and is not named.

  Args:
    repo: Absolute path to the repository root.

  Returns:
    `{"files": N, "dispatched": M, "continued": K, "stalled": S}` — N is the number of distinct target files that
    carried at least one finished job, M is how many coordinator jobs the sweep queued or the continuation queued
    after landing, K is how many documents the continuation moved on itself with no coordinator, S is how many
    stalled reviews the pass woke. Carries an
    additional `"error"` field summarizing the failures when one or more targets could not
    be processed, when a landing was left uncommitted, when a review bundle's document is named by nothing, when
    the job queue root could not be listed, when a stalled review failed to wake,
    or when a job-marker sidecar could not be read or set aside (the error-ledger contract — a failed sweep must not
    report success via exit 0).
  """

  # Contract:
  # The summary ALWAYS carries `continued`, also when the sweep ends early.

  # the queue of expert jobs is where finished work waits for its sweep
  jobs_root = repo / JobFile.EXPERTS_DIR / JobFile.JOBS_DIR

  # guard: no job queue at all — nothing to sweep, though a corrupt marker store is still set aside
  if not jobs_root.is_dir():
    return _finish_pass(repo, {"files": 0, "dispatched": 0, _CONTINUED: 0})

  # Domain(review.jobs):
  # # Only a job the coordinator can take in earns a wake
  # A sweep counts a document as having finished work only when at least one of its jobs is one the
  # coordinator can take in: an edit, a deliberate no-change, a writer's failure, or an answer nobody
  # can read. A writer's failure counts because the coordinator takes it in and decides what happens to
  # the turn. A failed job does not change by itself, so without a wake the document would wait for
  # that writer while nobody decides the turn. A failure that the same writer has already been asked
  # again about needs no decision. A job still being worked, one the runtime has already given up on,
  # a coordinator's own job, or one with any other verdict must never count: nobody would take it in,
  # so it would raise the same wake on every sweep forever.

  # walk every DONE-and-not-CONSUMED job once, collecting its target file and job ids. Only work the
  # coordinator can take in counts: an `edited` payload is landed, an `empty` writer is consumed without
  # a document change, a writer's `error` and an unreadable response are retired under `failed`. A
  # coordinator's own DONE job (`handled` or failed) and a response-less bundle would never be consumed —
  # counting them would re-dispatch the coordinator every tick forever (found live: 16 self-fed
  # coordinator wakes). A writer's failure that a later job replaced is retired here and wakes nobody.
  targets: dict[Path, list[Path]] = {}
  broken: list[str] = []

  # the orphan review jobs earlier sweeps already named, each named once only
  reported = _read_reported_orphans(repo)

  # guard: a queue root that cannot be listed leaves nothing to sweep; the sweep reports it and ends
  try:
    expert_dirs = sorted(jobs_root.iterdir())
  except OSError as error:

    # Contract:
    # A queue root that exists but cannot be listed NEVER makes the sweep raise: it returns zero `files`, zero
    # `dispatched` and an `error` naming the root, so the failure reaches the caller in the result.

    # trace the failure and end the sweep with it named in the result
    sys.stderr.write(f"collect-tick: {jobs_root}: {type(error).__name__}: {error}\n")
    return _finish_pass(
        repo, {
            "files": 0, "dispatched": 0, _CONTINUED: 0,
            JobKey.ERROR: f"job queue cannot be listed: {jobs_root}: {error}",
        },
    )
  for expert_dir in expert_dirs:
    # only expert subdirectories hold job bundles
    if not expert_dir.is_dir():
      continue
    # an expert folder that cannot be listed hides whatever finished work it holds: the sweep goes on with
    # the other folders and reports this one
    try:
      job_dirs = sorted(expert_dir.iterdir())
    # a folder removed between the listing above and this one holds nothing, and is no failure
    except FileNotFoundError:
      continue
    except OSError as error:

      # Contract:
      # An expert folder of the job queue that cannot be listed NEVER stops the sweep and never hides the
      # finished work of the other folders: it is named in the summary's `error`, and every other folder is
      # still swept. A folder that merely vanished between the two listings holds nothing and is not named.

      # trace the failure and keep the folder for the result, then go on with the other folders
      sys.stderr.write(f"collect-tick: {expert_dir}: {type(error).__name__}: {error}\n")
      broken.append(str(expert_dir))
      continue
    for jdir in job_dirs:

      # Contract:
      # One bundle, or one target document, that cannot be read never stops the sweep: the bundle
      # is named in the summary's `error` and every other deliverable document with no live
      # coordinator job is still dispatched in the same sweep.

      # this sweep's per-bundle error boundary — whatever one bundle or its document raises is
      # recorded against that bundle, and the walk goes on to the next one
      try:
        # only DONE-and-not-CONSUMED job dirs are due for this sweep
        if not jdir.is_dir() or read_job_status(jdir) != JobStatus.DONE:
          continue

        # the bundle's own request is untrusted data: it either names a target this sweep can use, or it
        # marks the bundle as one no later look will read differently; a file that cannot be read right
        # now is neither, and goes to the outer boundary
        resolved: Path | None = None
        unusable: Exception | None = None
        try:
          resolved = _read_bundle_target(repo, jdir)
        except OSError:
          raise
        # waiver: a bundle's own files are untrusted data — whatever their content raises must stop at
        # this bundle and retire it; a narrower list is what left one malformed request failing every sweep
        except Exception as error:  # pylint: disable=broad-exception-caught
          unusable = error

        # Contract:
        # A finished bundle whose own request can never be used MUST be retired by the sweep that finds it. That
        # is a request that is not a request object (its bytes are not UTF-8 text, the text is not JSON, or the
        # JSON value is not an object) or one that names a target that cannot be turned into a path. Such a
        # bundle is consumed, named once in the summary's `error`, and NEVER named by a later sweep.
        # When core refuses that consume, the bundle is NOT consumed, is named in `error`, and the next sweep
        # tries again.
        # A bundle whose files merely cannot be read right now (reading raises `OSError`) MUST NOT be consumed:
        # it is named in `error` on every sweep and left in place. A bundle whose target is a link loop counts as
        # one that cannot be read right now, NOT as unusable.

        # Domain(review.jobs):
        # # A request that can never be read is retired, not retried
        # A finished job is tied to its document only through its own request. When that request is not text,
        # not a structured record, a record of the wrong kind, or a record that names a document location nothing
        # can ever be found at, nothing can ever tie the job to a document, and no later look will read it
        # differently. Such a job is reported once and retired, so it stops
        # being reported as a fresh failure by every sweep. A job whose files simply cannot be read at this
        # moment is another matter: the next look may succeed, so it is kept and reported again.

        # guard: a request that will never parse cannot be matched to a document — retire it and report it once
        if unusable is not None:
          sys.stderr.write(f"collect-tick: {jdir}: unusable request, retired: {unusable!r}\n")
          consume_job(repo, jdir)
          broken.append(str(jdir))
          continue

        # Contract:
        # A DONE job bundle whose `request.json` carries no `_target_file` and whose job id has no row in the
        # review job-markers sidecar, the sidecar having been read as a store, is the review's own only when its
        # `request.json` carries the ownership mark `_review_job: true`, which only the review plugin's own dispatch
        # sets. A list of review protocols in the bundle's `config.json` is NEVER such a mark.
        # A bundle without a request, or whose request carries no such mark, belongs to another plugin and is
        # skipped silently: never counted, never written to stderr, never surfaced as an `error`.
        # An own orphan is named in the summary's `error` and by one stderr line on the FIRST sweep that sees it
        # only; later sweeps stay silent about it and do not fail because of it. It is NEVER consumed, NEVER
        # counted and NEVER woken for. The memory of reported orphans lives under the repository's `.runtime/`,
        # never in a tracked file, and forgets a bundle whose directory is gone.
        # A request that cannot be read right now is NEVER read as "another plugin's": the bundle is named in
        # `error` and kept.
        # Neither kind of bundle ever blocks collection of the rest of the batch.

        # Contract:
        # A job-marker sidecar that exists but cannot be read, or that reads but is no store, is NEVER read as "no
        # row": a bundle addressed only through it is NEVER skipped silently as foreign. It is left untouched, NOT
        # consumed, NOT counted, no wake is raised, it is NOT retired, and it is named in the summary's `error`.

        # no `_target_file` and no marker link: the ownership mark of the bundle's request decides whose job it is.
        # This plugin's own orphan is named on the first sweep only; any other bundle is skipped silently
        if resolved is None:
          if _is_review_bundle(jdir) and str(jdir) not in reported:
            sys.stderr.write(f"collect-tick: {jdir}: {_ORPHAN_REVIEW_REASON}\n")
            broken.append(str(jdir))
            reported.add(str(jdir))
          continue

        # Contract:
        # A document whose frontmatter does not read `review_active: true` is skipped: no wake is raised, no
        # coordinator is dispatched, it is not counted in `files`, and its finished job bundle is left unconsumed so
        # a resumed review still lands it. The one exception is a writer's failed turn that a later job has
        # replaced: the sweep consumes it.
        # A document that is missing, or whose reading raises `OSError`, counts as outside the review
        # loop and is skipped silently like one.
        # A document that is not UTF-8 text, or whose frontmatter does not parse, is NOT skipped silently: it is
        # logged to stderr and its bundle is named in the summary's `error`. No wake is raised, no coordinator is
        # dispatched, it is not counted in `files`, and its bundle is left unconsumed, so a later sweep tries it
        # again.

        # Domain(review.jobs):
        # # A document out of the review loop earns no wake
        # A document taken out of the review loop, for instance because its review was stopped, is not worked on:
        # finished work addressed to it raises no wake and is not landed. The finished work is kept, not discarded,
        # so that when the review is resumed the work still lands then. A failed turn that the same writer has
        # already been asked again for is the exception: it holds nothing to land, so it is retired.

        # guard: a document out of the review loop, e.g. stopped by its asset's cancel, takes no landing and no
        # wake; unless it is a replaced failed turn, its bundle stays unconsumed so a resumed review still lands it
        is_active = _is_review_active(resolved)
        if not is_active and not _is_superseded_failure(repo, jdir, resolved):
          continue

        # Contract:
        # A finished writer's job with outcome `error` that a later-queued job of the same expert, document, mode and
        # section has replaced is consumed by the sweep itself, whether its document is under review or outside the
        # review loop (its frontmatter does not read `review_active: true`, it is missing, or reading it raises
        # `OSError`): it raises no wake, dispatches no coordinator and is not counted in `files`. When core refuses
        # the consume, the bundle stays unconsumed and is named in `error`, and the next sweep tries again.

        # Domain(review.jobs):
        # # A failed turn that was already asked again needs no decision
        # When a writer's turn ended in error and the same writer has since been asked for the same turn again, there
        # is nothing left to decide about the failure. The failed job is retired quietly, whether the document is
        # under review or taken out of the review loop: the coordinator is not woken and the failure is not reported
        # to it.

        # guard: a failed turn a later job already replaced is settled, so it is retired without waking anyone, in
        # review and out of it: a resumed review has nothing to land from it
        if not is_active or _is_superseded_failure(repo, jdir, resolved):
          consume_job(repo, jdir)
          continue

        # the job's verdict is read from its response
        response_path = jdir / JobFile.RESPONSE

        # Contract:
        # A finished bundle with no `response.json` is skipped silently: it is not counted, not named in `error`,
        # not written to stderr and NEVER consumed by the sweep. It stays in place for the sanitizer to judge.

        # guard: a bundle that finished without a response is the sanitizer's to judge, not a failure of this sweep
        if not response_path.exists():
          continue
        response = _read_json_object(response_path)

        # Contract:
        # A finished bundle of a known document whose `response.json` can never be read as a response object
        # (its bytes are not UTF-8 text, the text is not JSON, or the JSON value is not an object) is named in
        # the sweep's `error`, and the sweep NEVER consumes it. The document is counted in the sweep's `files`.
        # When no coordinator job is live for the document, its wake is raised and the coordinator is handed
        # the work as finished; the landing that follows retires the bundle and reports it as failed, after
        # which no sweep names it. While a coordinator job is live for the document, no wake is raised, no
        # coordinator is dispatched and the document's `active_job` marker is left as it is; the hand-over
        # happens on a later sweep, once that coordinator job has finished, died or been cancelled.

        # Contract:
        # A `response.json` that merely cannot be read right now (reading raises `OSError`) MUST NOT be handed
        # over and MUST NOT be consumed: such a bundle is named in `error` on every sweep.

        # Domain(review.jobs):
        # # A writer's unreadable answer is still the coordinator's turn to decide
        # A writer that finished but left an answer nobody can read has failed its turn, and what to do
        # about a failed turn is the coordinator's decision: ask again, raise it with the operator, or drop
        # it. So the job counts as finished work for its document, and the coordinator is woken to land
        # it; the landing finds nothing it can apply, retires the job and tells the coordinator why.

        # Contract:
        # For a document under review, a finished writer's job (its request names a `mode`) with outcome `error`
        # that no later job has replaced counts as finished work: the document is counted in `files`, and when no
        # coordinator job is live for it, its `job-done` wake is raised, `active_job` is cleared and the coordinator
        # is dispatched. The sweep does not consume the job: the coordinator's `collect-job` does. A coordinator's
        # own failed job (its request names no `mode`) NEVER raises a wake.

        # only work the coordinator can take in is deliverable: a landable outcome, a writer's failure, and a
        # response that will never parse, the last two of which `collect-job` retires under `failed`. Everything
        # else raises no wake here: it is the daily sanitizer's to judge, and a counted-but-never-consumed
        # bundle would re-raise this wake every sweep
        if response is not None and response.get(JobKey.OUTCOME) not in (Outcome.EDITED, Outcome.EMPTY) \
            and not _is_failed_turn(_read_json_object(jdir / JobFile.REQUEST) or {}, response):
          continue

        # Contract:
        # A finished bundle is handed over only when the landing will be able to read it.
        # When a result file that an `edited` response names exists but cannot be read right now (opening it
        # raises `OSError`), the bundle MUST NOT be counted, handed over or consumed: it is named in the
        # sweep's `error`, and a later sweep hands it over once the file reads.
        # A result entry that is a symlink is passed over by this check: the landing judges it.
        # Other finished bundles of the same document are still handed over.

        # Domain(review.jobs):
        # # Finished work is held back until its result can be read
        # An edit is handed to the coordinator only when the landing that follows will be able to read what the
        # writer produced. If a result of the edit exists but cannot be read at this moment, waking the
        # coordinator would send it to a landing that has to leave the job alone again, and the same wake would
        # repeat on every sweep to no effect. Unreadable now is not unreadable for good, so the job is neither
        # retired nor handed over: it is held back and reported until its result reads. The hold concerns that
        # job alone, and other finished work of the same document still goes through.

        # an edit whose result cannot be read right now would wake the coordinator for a landing that
        # leaves it alone again, sweep after sweep — the raise goes to this bundle's boundary instead
        if response is not None and response.get(JobKey.OUTCOME) == Outcome.EDITED:
          _require_results_readable(jdir, response)

        # a response that will never parse is still a failure of this sweep's batch: it is reported here
        # as well, so the failed writer reaches the error ledger and not only the coordinator
        if response is None:
          sys.stderr.write(f"collect-tick: {jdir}: {JobFile.RESPONSE} is not a readable response object\n")
          broken.append(str(jdir))
        targets.setdefault(resolved, []).append(jdir)
      # waiver: the per-bundle boundary catches every failure type on purpose — a narrower list is
      # what let a wrong-shaped or non-UTF-8 file stop the whole sweep
      except Exception as error:  # pylint: disable=broad-exception-caught
        sys.stderr.write(f"collect-tick: {jdir}: {type(error).__name__}: {error}\n")
        broken.append(str(jdir))

  # raise the wake and dispatch the coordinator per target; one bad target logs and continues
  dispatched = 0
  continued = 0
  failed: list[str] = []
  handled: set[Path] = set(targets)
  for named, job_dirs in sorted(targets.items()):
    doc = named
    try:
      # markers a cut-short sweep left under the path the document had before its folder are carried over first
      _heal_markers(repo, doc)

      # Contract:
      # A document whose coordinator job is still live NEVER gets a wake raised and NEVER gets a coordinator
      # dispatched, and its `active_job` marker is NOT cleared: it keeps naming the finished job. It is counted in
      # `files` but not in `dispatched`, and its jobs stay DONE, so the first sweep after that coordinator job has
      # finished, died or been cancelled dispatches them, unless a `collect-job` in the coordinator's wake has
      # landed them first.

      # Contract:
      # A document whose job-marker sidecar cannot be read when the sweep checks for a live coordinator job is named
      # in `error`, with no wake raised and no coordinator dispatched.

      # Domain(review.jobs):
      # # A busy coordinator gets no wake
      # While a coordinator is already working on a document, the sweep raises no wake for that document's
      # finished work, queues no further coordinator, and leaves the writer's in-flight marker naming the
      # finished job, so the next wake sees work waiting to be collected and not a free turn: a cleared marker
      # would let a second job of that writer start while the finished one is still uncollected. The finished work
      # stays waiting, and the first sweep after the coordinator finishes, or dies, hands it over. A wake raised
      # now would outlive the coordinator, which may take the work in its own turn, and would later fire a second
      # coordinator turn with nothing left to take.

      # a busy coordinator keeps the turn: nothing is written, the writer marker keeps naming the finished job,
      # and the finished jobs wait for the sweep after it is done or for a landing in its wake
      if _coordinator_dispatch.query_live_coordinator(repo, doc):
        continue

      # Contract:
      # A spec document that is still a lone file and whose finished work brings its first attachments is turned
      # into the note of its own folder before the work is handed on, and its job markers follow it. When the spec
      # catalog refuses or fails, the document is named in `error`, its jobs stay finished, no wake is raised and no
      # coordinator is dispatched. When its CLI cannot be resolved, the document stays a lone file.

      # the document takes its folder before anything of the finished work is taken in
      doc = _settle_document(repo, doc, job_dirs)
      handled.add(doc)

      # Contract:
      # A document whose next move the continuation made itself is counted in `continued`: no wake is raised for it
      # and no coordinator is dispatched.
      # A document the continuation left with its landing uncommitted is named in `error`, with no wake raised and
      # no coordinator dispatched.

      # Domain(review.jobs):
      # # Finished work whose next move is plain goes on without the coordinator
      # When finished work comes in for a document nobody is working on, the sweep first asks whether the next move
      # follows from how the document's class is set up and from the state the review keeps on the document, with
      # nothing of the operator's to read. If it does, the sweep takes the work in, makes that move and records it,
      # and the coordinator is not woken. In every other case, and whenever anything about the move goes wrong, the
      # coordinator is woken as before, so finished work is never left without someone to decide on it.

      # the continuation either makes the move, hands a landing over, or leaves the plain wake to this sweep
      turn = _continuation.continue_job_done(repo, doc, job_dirs)
      if turn.get(_TURN_PATH) == _TURN_MECHANICAL:
        continued += 1
        continue

      # guard: a landing left uncommitted is reported and gets no wake; the dirty tree stops the daemon
      if turn.get(_UNFINISHED):
        sys.stderr.write(f"collect-tick: {doc}: landing left uncommitted: {turn.get(_FAILED_REASON)}\n")
        failed.append(str(doc))
        continue

      # guard: the coordinator is already queued with the landing named in its request
      if turn.get(_TURN_HANDED_OVER):
        dispatched += 1
        continue

      # the wake goes up before the dispatch, so a failed dispatch leaves it for a later tick
      _job_markers.update(
          repo, doc,
          { JobMarker.ACTIVE_JOB: None, JobMarker.PENDING_WAKE: JobMarker.JOB_DONE },
      )
      # waiver: type: ignore — review_coordinator_dispatch is a deferred/late-bound sibling import; mypy cannot
      # resolve it
      result = _coordinator_dispatch.dispatch_job_done(  # type: ignore[attr-defined]
          repo, doc, "+".join(sorted(jdir.name for jdir in job_dirs)),
      )
    # waiver: this sweep's per-target error boundary — one bad target must not stop the rest
    except Exception as error:

      # Contract:
      # A document whose dispatch raises is logged to stderr and named in the summary's `error`. The failed
      # dispatch consumes no job: every finished job the sweep did not land stays finished, so a future sweep meets
      # the document again, and the `job-done` wake raised before the dispatch stays raised. One failing target
      # NEVER stops the other targets of the sweep.

      # trace the failure and keep the document for the result, then go on with the other targets
      sys.stderr.write(f"collect-tick: {doc}: {error}\n")
      failed.append(str(doc))
      continue
    # waiver: 'action' matches review_coordinator_dispatch's own wire-shape key, not a keys.py-promoted constant
    if result.get("action") == "dispatched":
      dispatched += 1

  # the "error" field is additive — a clean sweep's summary holds the three counters and nothing else
  # waiver: 'files'/'dispatched' are this sweep's own wire-shape keys, not keys.py-promoted constants
  summary: dict[str, int | str] = {"files": len(targets), "dispatched": dispatched, _CONTINUED: continued}
  errors = broken + failed

  # the orphans named so far are remembered, and those whose bundle is gone are forgotten
  _write_reported_orphans(repo, reported)

  # a sweep with failures must not report success via exit 0 (the error-ledger contract)
  if errors:
    summary[JobKey.ERROR] = f"{len(errors)} job(s) failed to collect: {', '.join(errors)}"

  # Contract:
  # Every pass, also with no job queue and when the queue root cannot be listed, ends by setting aside a job-marker
  # sidecar that reads but is no store, so such a sidecar blocks wakes and stops for at most one pass. The set-aside
  # follows the sweep, so the pass that meets the corrupt sidecar still names a bundle addressed only through it in
  # the summary's `error`. A sidecar that cannot be read, or cannot be moved aside, is told on stderr and in the
  # summary's `error`.

  # Domain(review.jobs):
  # # A garbled record of jobs in flight blocks for one pass at most
  # The record of which jobs are in flight on which documents is what a coordinator wake and a stop consult
  # before they act. When that record is garbled, it cannot be trusted either way, so every wake and every stop
  # is held until it is dealt with. The regular collect pass therefore sets such a record aside at its end: its
  # bytes are kept under another name and the pass says where, so nothing is lost and the block lasts at most
  # one pass. Within the pass that meets the garbled record, finished work addressed only through it is not
  # taken for another plugin's work: it is reported and kept untouched, and is collected once the record is
  # sound again.

  # the corrupt marker store is set aside only after the sweep, so a bundle addressed through it was named above
  return _finish_pass(repo, summary, handled = handled)


def _heal_markers(repo: Path, doc: Path) -> None:
  """
  Carry over the job markers still recorded under the path a document had as a lone file.

  Args:
    repo: Absolute path to the repository root.
    doc: The review document.

  Raises:
    OSError: When the marker store cannot be read, is no store, or cannot be written.
  """
  # guard: only a document that is its own folder's note, with no file left at the lone path, had another path
  lone = doc.parent.parent / doc.name
  if doc.stem != doc.parent.name or lone.exists() or not _spec_doc.is_typed_document(doc):
    return
  _job_markers.move_row(repo, lone, doc)


def _finish_pass(
    repo: Path, summary: dict[str, int | str], *, handled: Collection[Path] = (),
) -> dict[str, int | str]:
  """
  End a collect pass: wake the stalled reviews and set a corrupt job-marker store aside.

  Args:
    repo: Absolute path to the repository root.
    summary: The pass's summary.
    handled: The documents whose finished work this pass already carried on; none of them is woken as stalled.

  Returns:
    The summary with its `stalled` count, with each failed stall wake folded into its `error`, and with a corrupt
    job-marker store set aside last.
  """
  # every pass wakes the reviews the loop left silent, whatever the job queue held
  stall = _review_stall.wake_stalled_reviews(repo, handled = handled)
  summary[_STALLED] = stall.woken

  # a document the stall wake failed on is a failure of this pass
  if stall.failed:
    reason = f"{len(stall.failed)} stalled review(s) failed to wake: {', '.join(stall.failed)}"
    summary[JobKey.ERROR] = f"{summary[JobKey.ERROR]}; {reason}" if JobKey.ERROR in summary else reason

  # the corrupt marker store is set aside last, after every read of it this pass made
  return _set_aside_corrupt_markers(repo, summary)


def _set_aside_corrupt_markers(repo: Path, summary: dict[str, int | str]) -> dict[str, int | str]:
  """
  Set a corrupt job-marker store aside at the end of a collect pass.

  Args:
    repo: Absolute path to the repository root.
    summary: The pass's summary.

  Returns:
    The summary, with a failure to read or move the store appended to its `error`.
  """
  # a store that cannot be read or moved is a failure of this pass: it is told on stderr and in the summary
  try:
    _job_markers.set_aside_corrupt(repo)
  except OSError as error:
    reason = f"job markers cannot be set aside: {_job_markers.sidecar_path(repo)}: {type(error).__name__}: {error}"
    sys.stderr.write(f"collect-tick: {reason}\n")
    summary[JobKey.ERROR] = f"{summary[JobKey.ERROR]}; {reason}" if JobKey.ERROR in summary else reason
  return summary


def main_tick(argv: list[str]) -> int:
  """
  Run `collect_tick` and print its summary.

  Prints one JSON line with the sweep's `files`, `dispatched`, `continued` and `stalled` counts.

  Guarantees:
    - A sweep asked to stop with SIGTERM ends with exit code `143` and leaves no review document written and
      uncommitted. A landing under way is finished, committed and handed to the coordinator, and work not taken in
      yet stays finished for the next sweep. Only a landing or a settling that itself failed is left as it is, and
      stderr names it.

  Args:
    argv: Command-line arguments, excluding the program name; `--repo` names a directory inside the repository
      (default: `$LAZY_REPO_ROOT`, then the working directory); the sweep covers the root of the checkout that
      directory sits in.

  Returns:
    Exit code: `0` when the sweep completed with nothing left uncollected, `1` when at least
    one target failed to collect, `143` when the runtime asked the sweep to stop with SIGTERM.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog="lazycortex-review collect-tick")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--repo", default = None)
  args = parser.parse_args(argv)

  # Contract:
  # A sweep asked to stop with SIGTERM ends with exit code 143 and leaves no review document written and
  # uncommitted: a landing under way is finished, committed and handed to the coordinator, and work not taken in yet
  # stays finished for the next sweep. Only a landing or a settling that itself failed is left as it is, and stderr
  # names it.

  # sweep the checkout root of --repo, $LAZY_REPO_ROOT or the cwd; the CLI's whole contract is this one summary line
  TerminationHold.install()
  try:
    summary = collect_tick(_review_locator.query_repo_root(args.repo))
    # waiver: 'files'/'dispatched' are collect_tick's own wire-shape keys, not keys.py-promoted constants
    print(json.dumps({
        "files": summary["files"], "dispatched": summary["dispatched"], _CONTINUED: summary[_CONTINUED],
        _STALLED: summary[_STALLED],
    }))
  except WorkerTerminated as stop:
    sys.stderr.write(f"collect-tick: {stop}; what the sweep left is owed to the next\n")
    return _TERMINATED_EXIT

  # a target that failed to collect is the sweep's failure
  return 1 if JobKey.ERROR in summary else 0


def main(argv: list[str]) -> int:
  """
  Land every DONE job targeting one review document and print the landing's summary.

  Prints one JSON object on stdout: the summary of the landing. Every failure exits `1` with a stderr line
  starting with `collect-job:` and one JSON summary on stdout. An `OSError`, `ValueError` or `RuntimeError` is
  told in one stderr line even when its own text runs over several lines; a refused consume is written with its
  own text as it is. No exception escapes.

  Args:
    argv: Command-line arguments, excluding the program name; `--repo` names a directory inside the repository
      (default: `$LAZY_REPO_ROOT`, then the working directory); a relative document path is read from the root of the
      checkout that directory sits in.

  Returns:
    Exit code: `0` on success, also when the summary lists jobs under `failed` (a job whose attachment would
    replace a file git cannot give back is retired there and does not fail the call). `1` on any failure: the
    partial summary of what did land when core refused a consume, or `{"collected": 0}` when the document or the
    job marker could not be read or written, the document's folder is not inside the repository or cannot be
    resolved, git cannot be launched or fails, the review settings cannot be read, no core CLI can be reached
    (`RuntimeError`), or the document is not UTF-8 text (that stderr line says a retry will not help); also `1`
    with the printed summary when it carries `unfinished`. `2` only when the target file does not exist.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog="lazycortex-review collect-job")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("file")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--repo", default = None)
  args = parser.parse_args(argv)

  # `file` resolves against the root of the checkout `--repo`, `$LAZY_REPO_ROOT` or the cwd sits in, unless it is
  # already absolute
  repo = _review_locator.query_repo_root(args.repo)
  file_path = (repo / args.file).resolve()

  # guard: the named document does not exist, nothing to collect for
  if not file_path.is_file():
    sys.stderr.write(f"file not found: {file_path}\n")
    return 2

  # every failure ends the verb with exit 1, one stderr line naming the reason, and a summary on stdout:
  # a caller reads what landed from the same place whether the landing finished or not
  try:
    summary = collect_for_file(repo, file_path)
  except JobConsumeError as error:
    sys.stderr.write(f"collect-job: {error}\n")

    # what did land before the refusal is still the caller's to commit; the jobs taken out again are
    # still finished, and the next call lands them
    print(json.dumps(error.summary if error.summary is not None else _summarize(0, [], [], [])))
    return 1
  except UnicodeDecodeError as error:
    # a document that is not UTF-8 text will not read on a retry either: nothing is applied and nothing is
    # consumed, and the sweep goes on naming the document's jobs in its own `error` until the document is fixed
    sys.stderr.write(
        f"collect-job: {file_path}: the document is not UTF-8 text and a retry will not help ({error}); "
        f"nothing landed\n"
    )
    print(json.dumps(_summarize(0, [], [], [])))
    return 1
  except (OSError, ValueError, RuntimeError) as error:
    # the document or the job marker could not be read or written, or no core CLI could be reached to read the
    # review class: nothing landed and nothing is consumed; a failure whose own text runs over several lines is
    # told in one, like every other
    detail = " ".join(str(error).split())
    sys.stderr.write(f"collect-job: {file_path}: {type(error).__name__}: {detail}; nothing landed\n")
    print(json.dumps(_summarize(0, [], [], [])))
    return 1

  # the CLI's whole contract is this one summary line
  print(json.dumps(summary))

  # a finished job left unconsumed over an attachment is a failure of this call too; its stderr line is written
  return 1 if _UNFINISHED in summary else 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
