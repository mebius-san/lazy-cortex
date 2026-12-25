"""
Recheck of the error-ledger incidents this plugin opened: close each one whose cause is gone.
"""
from __future__ import annotations

import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import Final

  from collections.abc import Callable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import atomic_io as _atomic_io  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import collect_ops as _collect_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_error_report as _error_report  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from errors import ParseError  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from keys import JobStatus, Paths, PluginErrorIncident, ReviewKey  # noqa: E402


# Separator between an incident's family and its subject.
_KEY_SEPARATOR = ":"
# The frontmatter value of a document under review.
_ACTIVE = "true"
# The file mode that appends.
_APPEND_MODE = "a"


def _is_step_over(_repo: Path, doc: Path) -> bool:
  """
  Tell whether the review step an incident of a document stands for can no longer run on it.

  Args:
    _repo: Unused.
    doc: The document the incident concerns.

  Returns:
    `True` when the document is gone or no longer under review; `False` while it is under review, or cannot be read
    or parsed right now.
  """
  # guard: a document that is gone has no review step left
  if not doc.is_file():
    return True

  # a document that cannot be read or parsed right now says nothing about its review
  try:
    meta, _body = _fm.parse(_atomic_io.read_text(doc))
  except (OSError, UnicodeDecodeError, ParseError):
    return False
  return str(meta.get(ReviewKey.ACTIVE, "")).strip().lower() != _ACTIVE


def _is_untracked(repo: Path, doc: Path) -> bool:
  """
  Tell whether git answers that a document is not a tracked file of the repository.

  Args:
    repo: The repository root.
    doc: The document to look up.

  Returns:
    `True` when git lists no such tracked file, `False` when it lists one or cannot answer.
  """
  # the path is taken literally, so a name holding a glob character matches only itself
  listing = subprocess.run(
      ["git", "--literal-pathspecs", "ls-files", "-z", "--", str(doc)],
      cwd = str(repo), capture_output = True, check = False,
  )
  return listing.returncode == 0 and not listing.stdout


def _is_document_read(repo: Path, doc: Path) -> bool:
  """
  Tell whether a document is gone, is no longer tracked, or reads and parses again.

  Args:
    repo: The repository root.
    doc: The document the incident concerns.

  Returns:
    `True` when the document is gone, untracked, or reads and parses, `False` otherwise.
  """
  # guard: the sweep that opened the incident reads tracked documents only, so it never looks at any other again
  if not doc.is_file() or _is_untracked(repo, doc):
    return True

  # the same read and parse the sweep fails on
  try:
    _fm.parse(doc.read_text(encoding = "utf-8"))
  except (OSError, UnicodeDecodeError, ParseError):
    return False
  return True


def _is_bundle_settled(_repo: Path, jdir: Path) -> bool:
  """
  Tell whether a job bundle is gone or is no longer waiting to be landed.

  Args:
    _repo: Unused.
    jdir: The job bundle directory the incident concerns.

  Returns:
    `True` when the bundle is gone or its job is in any state other than done, `False` while it is done and waits.
  """
  return not jdir.is_dir() or _collect_ops.read_job_status(jdir) != JobStatus.DONE


def _is_bundle_read(repo: Path, jdir: Path) -> bool:
  """
  Tell whether a job bundle is settled or its files read again.

  Args:
    repo: The repository root.
    jdir: The job bundle directory the incident concerns.

  Returns:
    `True` when the bundle no longer waits to be landed or every file a landing reads can be read, `False` otherwise.
  """
  return _is_bundle_settled(repo, jdir) or _collect_ops.is_bundle_readable(repo, jdir)


def _is_folder_listed(_repo: Path, folder: Path) -> bool:
  """
  Tell whether a folder of the job queue is gone or lists again.

  Args:
    _repo: Unused.
    folder: The folder the incident concerns.

  Returns:
    `True` when the folder is gone or can be listed, `False` otherwise.
  """
  try:
    next(folder.iterdir(), None)
  except FileNotFoundError:
    return True
  except OSError:
    return False
  return True


def _is_journal_writable(repo: Path, _subject: Path) -> bool:
  """
  Tell whether the journal of continuation decisions takes a write.

  Notes:
    - Creates the journal folder and the current UTC day's journal file when they are missing; adds no line to it.

  Args:
    repo: The repository root.
    _subject: Unused.

  Returns:
    `True` when the journal can be opened for appending, `False` otherwise.
  """
  # opening today's file for appending proves the write without adding a line
  try:
    folder = repo / Paths.CONTINUATIONS_LOG
    folder.mkdir(parents = True, exist_ok = True)
    with (folder / f"{datetime.now(UTC).date().isoformat()}.jsonl").open(_APPEND_MODE, encoding = "utf-8"):
      pass
  except OSError:
    return False
  return True


# The check of each incident family, given the repository and the incident's subject: true when the cause is gone.
_CHECKS: Final[dict[str, Callable[[Path, Path], bool]]] = {
    PluginErrorIncident.CONTINUATION_JOURNAL: _is_journal_writable,
    PluginErrorIncident.CONTINUATION:         _is_step_over,
    PluginErrorIncident.OPERATOR_MOVE:        _is_step_over,
    PluginErrorIncident.SETTLE:               _is_step_over,
    PluginErrorIncident.DISPATCH_COMMIT:      _is_step_over,
    PluginErrorIncident.UNREADABLE:           _is_document_read,
    PluginErrorIncident.BUNDLE:               _is_bundle_read,
    PluginErrorIncident.BUNDLE_RESPONSE:      _is_bundle_read,
    PluginErrorIncident.BUNDLE_UNUSABLE:      _is_bundle_settled,
    PluginErrorIncident.QUEUE_FOLDER:         _is_folder_listed,
}


def close_settled_incidents(repo: Path) -> list[str]:
  """
  Close every waiting incident of this plugin whose cause is gone.

  Guarantees:
    - Only an incident of a `PluginErrorIncident` family is ever closed.
    - One incident whose check fails never stops the others: it stays open and its key is returned.

  Notes:
    - Reads the core error ledger and closes incidents in it through the core CLI; a ledger that cannot be read
      leaves nothing to close.
    - A check that raises is also traced on stderr.
    - Checking the continuation journal may create its folder and the current day's file.

  Args:
    repo: The repository root.

  Returns:
    The keys of the incidents whose check raised or whose close core did not take.
  """

  # Domain(review.incidents):
  # # An incident outlives its cause only until the next daily pass
  # An incident of the review is closed by the step that opened it, once that step succeeds on the same document,
  # job or folder. When the document is deleted, renamed or taken out of review, or the job is settled another way,
  # that step never runs again. A daily pass therefore looks at every incident of the review still open and closes
  # each one whose subject is gone or whose condition no longer holds, whoever opened it.

  # Contract:
  # Only an incident of a `PluginErrorIncident` family is ever closed. One incident whose check fails NEVER stops
  # the others: it stays open and its key is returned.

  failed: list[str] = []
  for incident in _error_report.query_waiting_incidents(repo):
    family, _, subject = incident.partition(_KEY_SEPARATOR)

    # guard: another plugin's incident is not this pass's to judge
    if ( check := _CHECKS.get(family) ) is None:
      continue

    # one check that fails leaves its incident open and names it
    try:
      if check(repo, repo / subject) and not _error_report.close_incident(repo, incident):
        failed.append(incident)
    # waiver: per-incident error boundary — one failed check must not stop the pass
    except Exception as error:  # pylint: disable=broad-exception-caught
      sys.stderr.write(f"sanitize: {incident}: {type(error).__name__}: {error}\n")
      failed.append(incident)
  return failed
