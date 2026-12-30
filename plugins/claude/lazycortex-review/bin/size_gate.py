"""
Questions the review asks the spec catalog about the size of a document.

The catalog owns the size limit and makes the split; the review asks before it opens, after an edit lands and once it
closes. Without the catalog there is no limit.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Collection, Mapping, Sequence


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import atomic_io as _atomic_io  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import git_ops as _git_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_locator as _review_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from keys import ReviewKey  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The two verbs that open a review, as the catalog is told them.
THEN_START = "start"
THEN_SUBMIT = "submit"

# The plugin that owns the limit, its verb, and the frontmatter key that marks a document of the catalog.
_SPECS_PLUGIN = "lazycortex-specs"
_VERB = "split-before-edit"
_VERB_OVER = "size-over"
_VERB_WAIVE = "size-waive"
_VERB_APPROVED = "split-approved"
_DOC_TYPE_KEY = "spec_doc_type"

# The bare YAML boolean literal a set frontmatter flag carries, as `frontmatter.py` writes it.
_YAML_TRUE = "true"

# The seconds the catalog has to answer before the edit opens without it.
_TIMEOUT_S = 120

# The answer that puts the edit off.
_STATUS = "status"
_STATUS_SPLIT = "split"

# The fields of a file above its limit, as the catalog names them, and the request field that lists them.
PATH = "path"
_LIMIT = "limit"
OVERSIZE = "oversize"


def needs_split(document: Path, *, then: str, writer: str | None, expert: str | None = None) -> bool:
  """
  Ask the spec catalog whether a document is split into parts before its review opens.

  Guarantees:
    - A spec catalog that is missing, fails or answers nothing usable never holds the review back.
    - A review that has begun, active or stopped, is never held back by the size of its document.

  Notes:
    - The catalog queues the split itself and opens the review afterwards.

  Args:
    document: The document about to enter review.
    then: The verb that opens the review after the split, `start` or `submit`.
    writer: The main writer of the document's review class, who chooses the parts; None when there is none.
    expert: The main-writer override the review was asked to open with, or None.

  Returns:
    True when the document is split first and its review must not open now; False when it opens, a catalog that is
    missing or fails to answer included.

  Raises:
    ParseError: If the document has an opening frontmatter fence with no matching closing fence.
    OSError: If the document cannot be read.
  """

  # Contract:
  # A spec catalog that is missing, fails or answers nothing usable NEVER holds the review back.

  # Contract:
  # A review that has begun, active or stopped with a round on record, is NEVER held back by the size of its
  # document.

  # Domain(review.lifecycle):
  # # A document that has grown too large is split before it is edited
  # Before a review of a spec document opens, the spec catalog is asked whether the document has outgrown its limit.
  # If it has, the review does not open: the author first chooses the parts, the catalog splits the document, and
  # then the review opens by itself on the result. A review that is already going, or that was stopped and is
  # resumed, is never interrupted by the limit. When the catalog is absent or cannot answer, the review opens.

  # guard: only a typed document of the catalog has a limit, and only its author can choose the parts
  meta, _body = _fm.parse(_atomic_io.read_text(document))
  if writer is None or not meta.get(_DOC_TYPE_KEY):
    return False

  # guard: an edit that has begun goes on to its end
  if ReviewKey.ROUND in meta or str(meta.get(ReviewKey.ACTIVE, "")).strip().lower() == _YAML_TRUE:
    return False

  # the opening verb goes with the question, so the catalog can open the review after the split
  # waiver: the flags of the catalog's published verb, spelled where the command line is built
  flags = [ "--then", then, "--writer", writer, *( [ "--expert", expert ] if expert else [] ) ]
  answer = _ask(_VERB, document, flags)

  # guard: without the spec catalog, or on its failure, the review opens
  if answer is None:
    return False

  # guard: an answer that says nothing usable never holds the edit back
  if not isinstance(answer, dict) or not isinstance(answer.get(_STATUS), str):
    sys.stderr.write(f"{_VERB}: unusable answer; the review opens without a size check\n")
    return False
  return answer[_STATUS] == _STATUS_SPLIT


def list_over(document: Path) -> list[dict]:
  """
  List the files of a document that are above their size limit.

  Guarantees:
    - A catalog that is missing or cannot answer reads as no file above its limit, never as an error.

  Args:
    document: The document.

  Returns:
    One `{"path", "size", "limit", "split"}` record per such file, the path relative to the repository; empty for a
    document that is not the spec catalog's, and when the catalog is missing or cannot answer.

  Raises:
    ParseError: If the document has an opening frontmatter fence with no matching closing fence.
    OSError: If the document cannot be read.
  """

  # Contract:
  # A catalog that is missing or cannot answer reads as no file above its limit, never as an error, so size alone
  # never fails a job or its landing.

  # guard: only a typed document of the catalog has a limit
  if not _is_typed(document):
    return []
  answer = _ask(_VERB_OVER, document, [])
  return [ entry for entry in answer if isinstance(entry, dict) ] if isinstance(answer, list) else []


def find_returned(document: Path, request: Mapping, landed: Collection[str]) -> list[dict]:
  """
  Find the files a main writer gets back to shorten after its edit landed.

  Guarantees:
    - A file the job's request already named over the same limit is never returned again.
    - A part the job did not write is never returned.

  Args:
    document: The document as it stands after the landing.
    request: The request of the writer's job.
    landed: The repo-relative paths of the files the landing put beside the document.

  Returns:
    The records of the files above their limit that the job wrote and was not told about.

  Raises:
    ParseError: If the document has an opening frontmatter fence with no matching closing fence.
    OSError: If the document cannot be read.
  """

  # Contract:
  # A file the job's request already named over the same limit is NEVER returned again, so a writer is asked once
  # about a file.

  # Contract:
  # Only the document and the files this landing put beside it are returned; a part the job did not write is NEVER
  # handed back.

  # Domain(review.lifecycle):
  # # A file that outgrew its limit goes back to its author once
  # An edit is never cut off or refused because of its size, and size never holds an approval back. When an edit
  # leaves the document or one of its parts above its limit, the same author gets the turn again in the same round
  # and shortens the file: repetitions go, and so does what does not belong at the height of such a document. Only
  # files that this turn wrote go back. The author is asked once about a file and its limit, and being told at the
  # start of the turn that the file is already above it counts as that one time. If the file still does not fit, a
  # document that is divided by meaning is split after the approval, and any other document carries a stated reason
  # and the size it may have. A document that outgrows that size goes back to its author again.

  told = { ( entry.get(PATH), entry.get(_LIMIT) )
           for entry in request.get(OVERSIZE) or () if isinstance(entry, dict) }
  own = document.resolve().relative_to(_review_locator.query_checkout_toplevel(document.parent).resolve()).as_posix()
  return [ entry for entry in list_over(document) if entry.get(PATH) in ( own, *landed )
           and ( entry.get(PATH), entry.get(_LIMIT) ) not in told ]


def add_waiver(document: Path, text: str, reason: str) -> str:
  """
  Add a writer's reason for keeping a document above its limit to the document's new text.

  Guarantees:
    - The writer's text is never lost: when no waiver can be added, it comes back unchanged.

  Args:
    document: The document.
    text: The document's new full text.
    reason: Why the text cannot be shortened.

  Returns:
    The text with the reason and the accepted size in its frontmatter; the same text when the document takes none or
    the catalog is missing or cannot answer, which stderr says.
  """

  # Contract:
  # The writer's text is NEVER lost: when no waiver can be added, the text comes back unchanged.

  # waiver: the flags of the catalog's published verb, spelled where the command line is built
  answer = _run(_VERB_WAIVE, document, [ "--reason", reason ], text = text)
  return text if answer is None else answer


def request_split(document: Path, parts: Sequence[Path], writer: str | None) -> None:
  """
  Ask the spec catalog to split the files a closed review left above their limit.

  Guarantees:
    - A missing or failing catalog never raises out of this call.

  Notes:
    - A failing catalog is told in one stderr line, a missing one is passed over silently.

  Args:
    document: The document whose review closed.
    parts: The parts that review changed.
    writer: The main writer of the document's review class, who chooses the parts; None when there is none.

  Raises:
    ParseError: If the document has an opening frontmatter fence with no matching closing fence.
    OSError: If the document cannot be read.
  """

  # Contract:
  # NEVER raises because the catalog is missing or fails: the review is already closed when this is asked.

  # guard: only a typed document of the catalog has a limit, and only its author can choose the parts
  if writer is None or not _is_typed(document):
    return
  # waiver: the flags of the catalog's published verb, spelled where the command line is built
  flags = [ "--writer", writer, *( word for part in parts for word in ( "--part", str(part) ) ) ]
  _run(_VERB_APPROVED, document, flags)


def _is_typed(document: Path) -> bool:
  """
  Tell whether a document is a typed document of the spec catalog.

  Args:
    document: The document.

  Returns:
    True when its frontmatter names a document type.

  Raises:
    ParseError: If the document has an opening frontmatter fence with no matching closing fence.
    OSError: If the document cannot be read.
  """
  return bool(_fm.parse(_atomic_io.read_text(document))[0].get(_DOC_TYPE_KEY))


def _ask(verb: str, document: Path, flags: Sequence[str]) -> dict | list | None:
  """
  Ask the spec catalog about a document and read its JSON answer.

  Args:
    verb: The catalog's verb.
    document: The document.
    flags: The verb's flags.

  Returns:
    The answer; None when the catalog is missing, fails or answers no JSON object or list.
  """
  output = _run(verb, document, flags)

  # guard: nothing was answered, and the reason is told already
  if output is None:
    return None
  try:
    answer = json.loads(output)
  except ValueError as error:
    sys.stderr.write(f"{verb}: {error}; the size limit is not applied\n")
    return None

  # guard: an answer of another shape says nothing
  if not isinstance(answer, ( dict, list )):
    sys.stderr.write(f"{verb}: unusable answer; the size limit is not applied\n")
    return None
  return answer


def _run(verb: str, document: Path, flags: Sequence[str], *, text: str | None = None) -> str | None:
  """
  Run a verb of the spec catalog about a document.

  Args:
    verb: The catalog's verb.
    document: The document.
    flags: The verb's flags.
    text: The text the verb reads from its input, or None.

  Returns:
    The verb's output; None when the catalog is missing or fails, a failure told in one stderr line, and so is a
    missing catalog when a text was given.
  """
  # guard: without the spec catalog there is no limit
  try:
    cli = _git_ops.resolve_plugin_cli(_SPECS_PLUGIN, repo = document.parent)
  except RuntimeError as error:

    # a reason handed over for the document would be lost silently, so that is told
    if text is not None:
      sys.stderr.write(f"{verb}: {error}; the size limit is not applied\n")
    return None
  repo = _review_locator.query_checkout_toplevel(document.parent)
  try:
    # bytes both ways, so no line ending of the text is translated
    proc = subprocess.run(
        # waiver: the root flag every verb of the catalog takes
        [ sys.executable, str(cli), verb, str(document), *flags, "--cwd", str(repo) ],
        input = None if text is None else text.encode("utf-8"), capture_output = True, check = False,
        timeout = _TIMEOUT_S,
    )
  except (OSError, subprocess.TimeoutExpired) as error:
    sys.stderr.write(f"{verb}: {error}; the size limit is not applied\n")
    return None

  # guard: a failed verb decides nothing
  if proc.returncode != 0:
    # waiver: stdlib decode-error mode, not a domain constant
    reason = " ".join(proc.stderr.decode("utf-8", errors = "replace").split()) or f"exit {proc.returncode}"
    sys.stderr.write(f"{verb}: {reason}; the size limit is not applied\n")
    return None
  # waiver: stdlib decode-error mode, not a domain constant
  return proc.stdout.decode("utf-8", errors = "replace")
