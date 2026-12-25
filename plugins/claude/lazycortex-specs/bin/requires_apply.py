"""
Logic behind the `lazycortex-specs requires-apply <note>` verb.

The verb lands a finished search for the assets of other products a feature needs. It writes the answer into the
feature's status note, stops tracking the search and wakes the coordinator of the product that owns the releases. A
search that died, was cancelled or answered nothing usable leaves the note as it was, is reported, and still frees
the release that waited for it.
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
import coordinator_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import error_report  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import gate_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import gate_tick  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_version  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import requires_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import JobMarker, PluginErrorCause, RequiresKey  # noqa: E402


_ENCODING = "utf-8"

# The bot identity the note's commit lands under
_AUTHOR = "lazy-spec.requires"

# The job directory's place under the checkout root, and the two files read from it
_JOBS_BASE = ".experts/.jobs"
_REQUEST_FILE = "request.json"
_RESULT_DIR = "result"

# The prefix of the incident a failed search is reported under, completed with the note's path
_INCIDENT_PREFIX = "spec-requires:"

# The summary's fields
_REQUIRES = "requires"
_STATUS = "status"
_REASON = "reason"
_STATUS_IDLE = "idle"
_STATUS_RUNNING = "running"
_STATUS_LANDED = "landed"
_STATUS_FAILED = "failed"


def _read_answer(job_dir: Path) -> tuple[list[str], str]:
  """
  Read which assets a finished search found the feature to need.

  Args:
    job_dir: The search's job directory.

  Returns:
    The repo-relative status notes, each one of the notes the request offered, and the digest of the searched text.

  Raises:
    ValueError: If the request or the result cannot be read, or the result is not a list of paths.
  """
  try:
    request = json.loads((job_dir / _REQUEST_FILE).read_text(encoding = _ENCODING))
    result = json.loads((job_dir / _RESULT_DIR / RequiresKey.RESULT).read_text(encoding = _ENCODING))
  except (OSError, ValueError) as error:
    raise ValueError(f"unreadable job: {error}") from error

  # guard: the request names what was searched, and the answer is a list of paths
  if not isinstance(request, dict) or not isinstance(result, list) or \
      not all(isinstance(path, str) for path in result):
    raise ValueError("the job holds no list of needed assets")

  # a path the search was never offered is dropped, so an invented asset holds no release
  offered = request.get(requires_dispatch.CANDIDATES) or []
  return [ path for path in offered if path in result ], str(request.get(requires_dispatch.FINGERPRINT, ""))


def land(repo: Path, note: Path) -> dict:
  """
  Land the search tracked on a feature's status note, when it has finished.

  Guarantees:
    - A search that finished in any way, a failed one included, is no longer tracked once the call returns, so a
      release never waits for an answer that will not come.

  Notes:
    - A usable answer is written into the note and committed.
    - A failed search is reported as a warning to the core error ledger, one incident per note.
    - A finished search's job is retired, a dead one excepted, and the release owner's coordinator is woken.

  Args:
    repo: The checkout root.
    note: The feature's status note.

  Returns:
    `{"status"}`: `idle` without a tracked search, `running` while it runs, `landed` with the needed notes under
    `requires`, or `failed` with `reason`.

  Raises:
    ValueError: If the merged settings cannot be read while the release owner is woken.
    subprocess.CalledProcessError: If the note cannot be committed; the note is put back, the search stays tracked.
    OSError: If the note or the job-marker sidecar cannot be read or written.
  """

  # Contract:
  # A search that finished in any way, a failed one included, is no longer tracked once the call returns, so a
  # release never waits for an answer that will not come.

  job = spec_job_markers.read(repo, note)[JobMarker.REQUIRES_JOB]

  # guard: nothing is tracked on the note
  if not isinstance(job, dict):
    return { _STATUS: _STATUS_IDLE }
  marker = gate_tick.find_active_job_marker(repo, job[JobMarker.EXPERT], job[JobMarker.JOB_ID])

  # guard: a search still running is left alone; one whose bundle is gone will never answer
  if marker is None and gate_tick.has_job_bundle(repo, job[JobMarker.EXPERT], job[JobMarker.JOB_ID]):
    return { _STATUS: _STATUS_RUNNING }

  # a finished search's answer goes into the note; any other end leaves the note as it was
  incident = f"{_INCIDENT_PREFIX}{note.relative_to(repo).as_posix()}"
  try:
    # guard: only a search that finished has an answer
    if marker != gate_tick.JOB_MARKER_DONE:
      raise ValueError(f"the search ended as {marker or 'missing'}")
    needed, fingerprint = _read_answer(repo / _JOBS_BASE / job[JobMarker.EXPERT] / job[JobMarker.JOB_ID])
    _write_answer(repo, note, needed, fingerprint)
    error_report.resolve_marked(repo, incident)
    summary: dict = { _STATUS: _STATUS_LANDED, _REQUIRES: needed }
  except ValueError as error:
    error_report.report_marked_warning(repo, cause = PluginErrorCause.REQUIRES_APPLY_FAILED, incident = incident,
                                       detail = f"{job[JobMarker.JOB_ID]}: {error}")
    summary = { _STATUS: _STATUS_FAILED, _REASON: str(error) }

  # the search is over; a dead bundle stays for diagnostics, any other is retired
  spec_job_markers.update(repo, note, { JobMarker.REQUIRES_JOB: None })
  if marker != gate_tick.JOB_MARKER_DEAD:
    gate_dispatch.consume_stale_job(repo, job[JobMarker.EXPERT], job[JobMarker.JOB_ID])

  # the product that owns the releases judges its start again, now that the answer is known
  coordinator_dispatch.wake_asset_owner(repo, note.parent, today = None)
  return summary


def _write_answer(repo: Path, note: Path, needed: list[str], fingerprint: str) -> None:
  """
  Write the needed assets into a feature's status note and commit it.

  Args:
    repo: The checkout root.
    note: The feature's status note.
    needed: The repo-relative status notes of the needed assets.
    fingerprint: The digest of the text that was searched.

  Raises:
    subprocess.CalledProcessError: If the commit fails; the note is put back first.
    OSError: If the note cannot be read or written.
  """
  settings_root = spec_paths.find_settings_root(note.parent)
  original = spec_paths.read_text(note)
  text = spec_frontmatter.write_list(original, RequiresKey.REQUIRES, [
      f"[[{spec_paths.build_wikilink_target(repo / path, settings_root)}]]" for path in needed
      if (repo / path).is_file()
  ])
  spec_paths.write_text_atomic(note, spec_frontmatter.set_scalar(text, RequiresKey.CHECKED_TEXT, fingerprint))

  # a commit that does not land leaves nothing written
  try:
    release_version.commit_paths(repo, [ note ], author = _AUTHOR,
                                 subject = f"{_AUTHOR}: needs of {note.parent.name} recorded")
  except BaseException:
    spec_paths.write_text_atomic(note, original)
    raise


def main(argv: list[str]) -> int:
  """
  Land the search tracked on one note from the command line and print the summary as JSON.

  Args:
    argv: Command-line arguments, excluding the program name.

  Returns:
    Exit code: 0 on every outcome of the search, 2 when the note does not exist.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs requires-apply")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("note")
  args = parser.parse_args(argv)
  repo = spec_locator.query_repo_root()
  note = (repo / args.note).resolve()

  # guard: the note names the feature; nothing lands without it
  if not note.is_file():
    sys.stderr.write(f"no such note: {note}\n")
    return 2
  print(json.dumps(land(repo.resolve(), note)))
  return 0
