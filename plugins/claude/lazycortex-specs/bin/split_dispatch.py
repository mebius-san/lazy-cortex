"""
Splitting of a document that has outgrown its limit, between the wish to edit it and the edit itself.

The review asks here before it opens. A document over its limit gets a job for its author, who chooses the parts; when
the job is finished the document is split by the script and the edit that was asked for opens.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Sequence


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import coherence  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import coordinator_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_size  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_split  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
from spec_doc_types import DocSplit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import JobMarker, SpecKey, SplitJob  # noqa: E402


# The verbs of the review that open an edit.
_THEN = ( "start", "submit" )

# The payload fields of the job, which the apply reads back.
_KIND = "kind"
_DOC = "doc"
_THEN_KEY = "then"
_EXPERT = "expert"

# The answer's fields and the two answers to the review.
_STATUS = "status"
_STATUS_OPEN = "open"
_STATUS_SPLIT = "split"
_JOB_ID = "job_id"
_NOTE = "note"
_REASON = "reason"

_HELD = "held"

# What the row of a tracked job always names.
_ROW_KEYS = ( JobMarker.DOC, JobMarker.EXPERT, JobMarker.JOB_ID )

# Why the document of a finished asset is left as it is.
_REASON_CLOSED = "its asset was released or cancelled meanwhile"

# The review plugin's CLI and the flag telling it the size is settled.
_REVIEW_CLI = "lazycortex-review"
_SIZE_CHECKED = "--size-checked"
_EXPERT_FLAG = "--expert"

_ENCODING = "utf-8"
# How a subprocess's undecodable output bytes are read: replaced, so odd output never raises.
_DECODE_ERRORS = "replace"

# The bundle's request file and its payload.
_REQUEST_FILE = "request.json"
_PAYLOAD = "payload"

# The plan's fields that name its parts.
_PARTS = "parts"
_NAME = "name"

# The number of hex digits of a document's digest the dedup key carries.
_FINGERPRINT_LEN = 16

# The exit codes of both verbs.
_EXIT_OK = 0
_EXIT_FAILED = 2


def request(repo: Path, doc: Path, *, then: str, writer: str, expert: str | None = None) -> dict:
  """
  Answer whether a document may be edited as it is, and have it split first when it may not.

  Guarantees:
    - A `split` answer means the queued job owes the edit: the caller must not open it, and applying the finished job
      opens it.
    - Asking again while that job is tracked queues no second one. It answers the same job only while the document
      still has to be split, being over its limit, with no review open and its asset not finished; otherwise the
      answer is `open`.
    - The job opens the edit named by the last call that answered `split`.

  Args:
    repo: The root of the checkout.
    doc: The document about to enter review.
    then: The review verb that opens the edit, `start` or `submit`.
    writer: The document's main writer, who chooses the parts.
    expert: The main-writer override the edit was asked for with, or None.

  Returns:
    `{"status": "open"}` when the edit opens now, else `{"status": "split", "job_id"}` with the job that chooses the
    parts.

  Raises:
    ValueError: When the document lies outside the checkout, is not UTF-8 text, or the settings or the declaration
      its limit depends on are invalid.
    RuntimeError: When the job cannot be queued.
    OSError: When a file or the job sidecar cannot be read or written.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """

  # Contract:
  # A `split` answer means the queued job owes the edit: the caller MUST NOT open it, and applying the finished job
  # opens it.

  # Contract:
  # Asking again while that job is tracked NEVER queues a second one. It answers the same job only while the
  # document still has to be split: over its limit, no review of it open, its asset not finished. Otherwise the
  # answer is `open`. The edit named by the last call that answered `split` is the one that opens, also when the job
  # was queued without an edit to open.

  # Domain(spec.lifecycle):
  # # A document that outgrew its limit is split before its next edit
  # Size holds back an edit at one moment only, when somebody asks to open it. If the document is over its limit and
  # its kind is divided by meaning, its author gets a job to choose the parts, and the edit that was asked for waits.
  # When the parts are chosen the document is split, and the edit opens by itself on the result. The documents of a
  # finished asset are never split, because nobody edits them, and nothing is split in advance. If the author gives
  # no usable choice, the edit opens on the document as it is.

  repo = repo.resolve()
  doc = doc.parent.resolve() / doc.name
  rel = doc.relative_to(repo).as_posix()
  note = coherence.folder_note(doc)

  # guard: a part is edited with its document, and without the asset's note nothing tracks the job
  if not doc_paths.is_document(doc) or not note.is_file():
    return { _STATUS: _STATUS_OPEN }

  # guard: nobody edits the documents of a finished asset, and an edit already open goes on
  values = spec_frontmatter.parse(spec_paths.read_text(doc))[0]
  if coordinator_dispatch.is_closed(note) or flip_gate.is_true(values, SpecKey.REVIEW_ACTIVE):
    return { _STATUS: _STATUS_OPEN }

  # guard: a document within its limit, or of a kind that has no parts by meaning, is edited as it is
  record = doc_size.measure(spec_paths.find_settings_root(doc.parent), doc)
  if not record.is_over or record.waived or record.split != DocSplit.PARTS:
    return { _STATUS: _STATUS_OPEN }

  # guard: the parts are being chosen already, and the edit asked for last is the one the job holds back now
  jobs = spec_job_markers.split_jobs(repo, note)
  listed = next(( job for job in jobs if job[JobMarker.DOC] == rel ), None)
  if listed is not None:
    asked = { JobMarker.THEN: then, **({ JobMarker.WRITER: expert } if expert else {}) }
    spec_job_markers.update(repo, note, { JobMarker.SPLIT_JOBS: [
        job if job is not listed else { key: listed[key] for key in _ROW_KEYS } | asked for job in jobs ] })
    return { _STATUS: _STATUS_SPLIT, _JOB_ID: listed[JobMarker.JOB_ID] }

  # the job is tracked beside the asset's other jobs, so the tick that collects them finds it
  job_id = _queue(repo, rel, { _THEN_KEY: then, _EXPERT: expert }, writer)
  entry = { JobMarker.DOC: rel, JobMarker.EXPERT: writer, JobMarker.JOB_ID: job_id }
  spec_job_markers.update(repo, note, { JobMarker.SPLIT_JOBS: [ *jobs, entry ] })
  return { _STATUS: _STATUS_SPLIT, _JOB_ID: job_id }


def request_approved(repo: Path, doc: Path, files: Sequence[Path], *, writer: str) -> dict:
  """
  Have the files a closed review left above their limit split into parts.

  Guarantees:
    - A split queued here holds no edit back: applying its job splits the file and opens no review.

  Args:
    repo: The root of the checkout.
    doc: The document whose review closed.
    files: The document and its parts that the review changed.
    writer: The document's main writer, who chooses the parts.

  Returns:
    `{"split": [...]}` with the repo-relative files whose parts are being chosen, empty when there are none.

  Raises:
    ValueError: When a file lies outside the checkout, is not UTF-8 text, or the settings or the declaration its
      limit depends on are invalid.
    RuntimeError: When a job cannot be queued.
    OSError: When a file or the job sidecar cannot be read or written.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """

  # Contract:
  # A split queued here holds no edit back: applying its job splits the file and NEVER opens a review.

  # Domain(spec.lifecycle):
  # # A file that could not be shortened is split once its review closes
  # A file that outgrew its limit during a review goes back to its author, who shortens it. When the author could
  # not, the approval is not held up. Once the review closes, the author chooses the parts of that file and it is
  # split like any other finished document, and the approval passes to the parts. A part is split into parts of its
  # own by the same rule. A part that was already too large and that the review did not touch waits for its own edit.

  repo = repo.resolve()
  doc = doc.parent.resolve() / doc.name
  note = coherence.folder_note(doc)
  queued: list[str] = []

  # guard: nobody edits the documents of a finished asset, and without the asset's note nothing tracks the job
  if not note.is_file() or coordinator_dispatch.is_closed(note):
    return { _STATUS_SPLIT: queued }
  settings_root = spec_paths.find_settings_root(doc.parent)
  for path in dict.fromkeys(file.parent.resolve() / file.name for file in files):
    record = doc_size.measure(settings_root, path)

    # guard: a file within its limit, or of a kind that has no parts by meaning, stays as it is
    if not record.is_over or record.split != DocSplit.PARTS:
      continue
    rel = path.relative_to(repo).as_posix()
    jobs = spec_job_markers.split_jobs(repo, note)
    queued.append(rel)

    # guard: the parts are being chosen already
    if any(job[JobMarker.DOC] == rel for job in jobs):
      continue
    entry = { JobMarker.DOC: rel, JobMarker.EXPERT: writer,
              JobMarker.JOB_ID: _queue(repo, rel, { _THEN_KEY: None, _EXPERT: None }, writer) }
    spec_job_markers.update(repo, note, { JobMarker.SPLIT_JOBS: [ *jobs, entry ] })
  return { _STATUS_SPLIT: queued }


def _queue(repo: Path, rel: str, edit: dict[str, str | None], writer: str) -> str:
  """
  Queue the job that chooses the parts of a document.

  Args:
    repo: The root of the checkout.
    rel: The repo-relative document.
    edit: The payload fields that name the edit to open afterwards.
    writer: The expert the job goes to.

  Returns:
    The queued job's id.

  Raises:
    RuntimeError: When the core CLI does not resolve or refuses the dispatch, or answers naming no job.
    OSError: When the document cannot be read.
  """
  digest = hashlib.sha256(( repo / rel ).read_bytes()).hexdigest()[:_FINGERPRINT_LEN]
  bundle = {
      gate_dispatch.WireKey.EXPERT: writer,
      gate_dispatch.WireKey.PAYLOAD: { _KIND: SplitJob.KIND, _DOC: rel, **edit },
      # the document is over its limit, so it is named and never embedded in the first message
      gate_dispatch.WireKey.SOURCE: [ { gate_dispatch.WireKey.PATH: rel } ],
      gate_dispatch.WireKey.RESULT: gate_dispatch.build_result_entries([ SplitJob.RESULT ]),
      gate_dispatch.WireKey.DEDUP_KEY: f"{rel}{SplitJob.DEDUP_SUFFIX}:{digest}",
      gate_dispatch.WireKey.PROTOCOLS: [ SplitJob.PROTOCOL, SplitJob.SIGNALS_PROTOCOL ],
      gate_dispatch.WireKey.INHERIT_PROTOCOLS: False,
  }
  response = gate_dispatch.core_dispatch_job(repo, bundle)
  job_id: str = response[gate_dispatch.WireKey.JOB_ID]

  # a dedup hit on a bundle that already finished is retired and the job queued afresh, once
  if response.get(gate_dispatch.WireKey.STATUS) == gate_dispatch.ALREADY_QUEUED_STATUS and \
      gate_tick.find_active_job_marker(repo, writer, job_id) is not None:
    gate_dispatch.consume_stale_job(repo, writer, job_id)
    job_id = gate_dispatch.core_dispatch_job(repo, bundle)[gate_dispatch.WireKey.JOB_ID]
  return job_id


def apply_result(repo: Path, job_dir: Path) -> dict:
  """
  Split a document by the finished job's plan and open the edit that was asked for.

  Guarantees:
    - A choice of parts that cannot be used never holds the edit back: the answer names the reason, and the waiting
      edit opens all the same.
    - An edit that is still owed and cannot be opened raises. Any other answer than a held one means the job is
      settled.
    - A document that is at work, or has uncommitted changes, is left as it is and answered as held: nothing opens,
      and the same job may be applied again later.
    - Nothing is split or opened in an asset that was released or cancelled meanwhile.
    - Applying the same finished job again splits nothing a second time.

  Args:
    repo: The root of the checkout.
    job_dir: The finished job's bundle.

  Returns:
    The repo-relative `doc` the job was about, the `note` it is now, or None when nothing was done, whether the
    document was `split` now or earlier, whether it is `held` for a later call, and the `reason` it was not split, or
    None.

  Raises:
    ValueError: When the job's request is not the one of a split job, or a file of the split is not UTF-8 text.
    KeyError: When the job's request names no document.
    RuntimeError: When the review plugin does not resolve or refuses to open the edit.
    subprocess.CalledProcessError: When git fails to commit the split; the document is left as it was.
    OSError: When a file cannot be read, moved or written, or a process cannot be run.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """

  # Contract:
  # A choice of parts that cannot be used never holds the edit back: the answer names the reason, and the edit that
  # waited opens on the document all the same.

  # Contract:
  # An edit that is still owed and cannot be opened MUST raise: the caller takes any answer that is not `held` as
  # settled and never asks again.

  # Contract:
  # An answer with `held` true has split nothing and opened nothing: the caller MUST keep the job and apply it again
  # later.

  # Contract:
  # Nothing is split and no edit is opened in an asset that was released or cancelled while the job ran.

  # Contract:
  # Applying the same finished job again splits nothing a second time, so a caller may repeat a call that failed.

  repo = repo.resolve()
  payload = json.loads(( job_dir / _REQUEST_FILE ).read_text(encoding = _ENCODING)).get(_PAYLOAD)

  # guard: only the job queued here says which edit to open
  if not isinstance(payload, dict) or payload.get(_KIND) != SplitJob.KIND or \
      payload.get(_THEN_KEY, "") not in ( None, *_THEN ):
    raise ValueError(f"not a split job: {job_dir}")
  rel: str = payload[_DOC]
  doc = doc_paths.current(repo / rel)
  answer: dict[str, str | bool | None] = { _DOC: rel, _NOTE: None, _STATUS_SPLIT: False, _HELD: False,
                                              _REASON: None }

  # guard: a document that is gone, or that somebody opened meanwhile, needs nothing from here
  if not doc.is_file() or flip_gate.is_true(
      spec_frontmatter.parse(spec_paths.read_text(doc))[0], SpecKey.REVIEW_ACTIVE):
    return answer

  # guard: nobody edits the documents of a finished asset
  note = coherence.folder_note(doc)
  if note.is_file() and coordinator_dispatch.is_closed(note):
    return { **answer, _REASON: _REASON_CLOSED }

  # an unusable choice never keeps the author from editing the document; a repeat after a split splits nothing more
  try:
    plan = json.loads(( job_dir / gate_dispatch.WireKey.RESULT / SplitJob.RESULT ).read_text(encoding = _ENCODING))
    if not _is_applied(doc, plan):
      doc = repo / doc_split.split(
          spec_paths.find_settings_root(doc.parent), doc, plan, own_job = job_dir)[_NOTE]
    answer[_STATUS_SPLIT] = True
  except doc_split.SplitHeldError as error:
    return { **answer, _HELD: True, _REASON: str(error) }
  except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError, doc_split.SplitError) as error:
    answer[_REASON] = str(error) or repr(error)

  # a split after an approval holds no edit back, unless one was asked for since; the row names the edit asked last
  row = next(( job for job in spec_job_markers.split_jobs(repo, note) if job[JobMarker.JOB_ID] == job_dir.name ), {})
  then, expert = ( row[JobMarker.THEN], row.get(JobMarker.WRITER) ) if JobMarker.THEN in row \
      else ( payload[_THEN_KEY], payload.get(_EXPERT) )
  if then is not None:
    _open_edit(repo, doc, then, expert)
  answer[_NOTE] = doc.relative_to(repo).as_posix()
  return answer


def _is_applied(doc: Path, plan: object) -> bool:
  """
  Tell whether a document already has every part a plan names.

  Args:
    doc: The document, where it lies now.
    plan: The split plan as the job returned it.

  Returns:
    True when each named part stands in the document's own folder and names the document as its owner; False for a
    plan that names no part.

  Raises:
    OSError: When a file cannot be read.
  """
  entries = plan.get(_PARTS) if isinstance(plan, dict) else None
  if not doc_paths.is_folder_form(doc) or not isinstance(entries, list) or not entries:
    return False
  names = [ entry.get(_NAME) if isinstance(entry, dict) else None for entry in entries ]
  places = [ doc_paths.locate(doc.parent, f"{name}{doc.suffix}") for name in names if isinstance(name, str) ]
  return len(places) == len(names) and all(
      place.is_file() and doc_paths.read_owner(place) == doc.name for place in places)


def _open_edit(repo: Path, doc: Path, then: str, expert: str | None) -> None:
  """
  Open the edit a split job was holding back.

  Args:
    repo: The root of the checkout.
    doc: The document, where it lies now.
    then: The review verb that opens the edit.
    expert: The main-writer override, or None.

  Raises:
    RuntimeError: When the review plugin does not resolve or refuses to open the edit.
    OSError: When the process cannot be run.
  """
  command = [ sys.executable, str(spec_paths.require_plugin_cli(_REVIEW_CLI, repo)), then,
              _SIZE_CHECKED, *( [ _EXPERT_FLAG, expert ] if expert else [] ), str(doc) ]
  proc = subprocess.run(command, cwd = str(repo), capture_output = True, text = True, check = False,
                        encoding = _ENCODING, errors = _DECODE_ERRORS)

  # guard: an edit nobody opened stays owed, so the failure is the caller's to repeat
  if proc.returncode != 0:
    raise RuntimeError(f"{_REVIEW_CLI} {then} failed on {doc}: exit={proc.returncode} "
                       f"{' '.join(proc.stderr.split())}")


def main_request(argv: list[str]) -> int:
  """
  Answer from the command line whether a document may be edited as it is.

  Args:
    argv: Command-line arguments, excluding the program name: the document, `--then`, `--writer`, `--expert` and
      `--cwd` naming a directory inside the repository; a relative document path is resolved against its root.

  Returns:
    Exit code: 0 with the answer printed as JSON, 2 on a failure.

  Raises:
    SystemExit: With code 2, when an argument is missing or unknown.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs split-before-edit")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("document")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--then", required = True, choices = _THEN)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--writer", required = True)
  parser.add_argument(_EXPERT_FLAG, default = None)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)
  try:
    repo = spec_locator.query_repo_root(args.cwd).resolve()
    answer = request(repo, repo / args.document, then = args.then, writer = args.writer, expert = args.expert)
  except (OSError, ValueError, RuntimeError, spec_paths.VaultRootError) as error:
    sys.stderr.write(f"split-before-edit: {error!r}\n")
    return _EXIT_FAILED
  print(json.dumps(answer, ensure_ascii = False))
  return _EXIT_OK


def main_approved(argv: list[str]) -> int:
  """
  Have the files a closed review left above their limit split, from the command line.

  Args:
    argv: Command-line arguments, excluding the program name: the document, `--writer`, `--part` once per part the
      review changed, and `--cwd` naming a directory inside the repository; relative paths are resolved against its
      root.

  Returns:
    Exit code: 0 with the answer printed as JSON, 2 on a failure.

  Raises:
    SystemExit: With code 2, when an argument is missing or unknown.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs split-approved")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("document")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--writer", required = True)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--part", action = "append", default = [])
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)
  try:
    repo = spec_locator.query_repo_root(args.cwd).resolve()
    files = [ repo / path for path in ( args.document, *args.part ) ]
    answer = request_approved(repo, files[0], files, writer = args.writer)
  except (OSError, ValueError, RuntimeError, spec_paths.VaultRootError) as error:
    sys.stderr.write(f"split-approved: {error!r}\n")
    return _EXIT_FAILED
  print(json.dumps(answer, ensure_ascii = False))
  return _EXIT_OK


def main_apply(argv: list[str]) -> int:
  """
  Apply a finished split job from the command line.

  Args:
    argv: Command-line arguments, excluding the program name: the job's bundle and `--cwd` naming a directory inside
      the repository; a relative bundle path is resolved against its root.

  Returns:
    Exit code: 0 with the answer printed as JSON, 2 on a failure.

  Raises:
    SystemExit: With code 2, when an argument is missing or unknown.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs split-apply")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("job_dir")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)
  try:
    repo = spec_locator.query_repo_root(args.cwd).resolve()
    answer = apply_result(repo, repo / args.job_dir)
  except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError,
          spec_paths.VaultRootError) as error:
    sys.stderr.write(f"split-apply: {error!r}\n")
    return _EXIT_FAILED
  print(json.dumps(answer, ensure_ascii = False))
  return _EXIT_OK
