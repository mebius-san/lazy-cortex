from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import cascade_round  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import proposal_callouts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import set_stage  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_doc_types  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import (  # noqa: E402  # pylint: disable=import-error,wrong-import-position
    LEVEL_ROLES, AttachmentKey, LevelDoc, ReviewResultValue, SiblingDoc, SpecKey, Stage, StageKey,
)


# The reasons a document with an accepted verdict is passed over.
SKIP_DEFERRED = "deferred"
SKIP_IN_REVIEW = "in-review"

# The keys of a skipped or refused entry; only a refused entry carries the stage the document holds on disk.
_DOC = "doc"
_REASON = "reason"
_STAGE = "stage"

# The frontmatter spelling of a true flag.
_TRUE = "true"

# The verb's exit codes: nothing refused, and at least one document refused.
_EXIT_OK = 0
_EXIT_REFUSED = 1


# ----------------------------------------------------------------------------------------
@dataclass
class PromoteResult:
  """
  Outcome of promoting the accepted documents of one status folder-note's ladder.

  Attributes:
    promoted: Paths of the documents moved from `draft` to `approved`.
    restamped: Paths of the already approved documents that received a fresh approval stamp.
    attachments: Paths of the attachments whose stage was brought to their owner's stage.
    skipped: Entries naming a document with an accepted verdict that was passed over, or a part no longer listed
      that stays where it lies, each with its reason.
    refused: Entries naming a document whose stage change was refused, each with the refusal reason and the stage
      the document holds on disk.
    touched_paths: Paths of every file written, for the caller's commit.
    cascade_reopened: Whether a new edition of a change's approved design opened its cascade again.
    proposals: Entries describing each asset proposal of an accepted document that still waits for the coordinator.
    archived: The old paths of the parts that approved documents no longer list and that moved to the archive.
  """

  promoted: list[str] = field(default_factory = list)
  restamped: list[str] = field(default_factory = list)
  attachments: list[str] = field(default_factory = list)
  skipped: list[dict[str, str]] = field(default_factory = list)
  refused: list[dict[str, str]] = field(default_factory = list)
  touched_paths: list[str] = field(default_factory = list)
  cascade_reopened: bool = False
  proposals: list[dict] = field(default_factory = list)
  archived: list[str] = field(default_factory = list)

  def add_touched(self, paths: list[str]) -> None:
    """
    Record written paths for the caller's commit, listing each path once in the order it was first written.

    Args:
      paths: The paths that were written.
    """
    # each written path is listed once, in the order it was first written
    for path in paths:
      if path not in self.touched_paths:
        self.touched_paths.append(path)

  def add_attachments(self, paths: list[str]) -> None:
    """
    Record attachments whose stage was mirrored from their owner, listing each once and also as written.

    Args:
      paths: The attachment paths that were mirrored.
    """
    # each mirrored attachment is listed once, and its write rides in the commit too
    for path in paths:
      if path not in self.attachments:
        self.attachments.append(path)
    self.add_touched(paths)


def _ladder_documents(note: Path) -> list[Path]:
  """
  List the documents of a status folder-note's ladder.

  Args:
    note: The status folder-note whose folder holds the ladder.

  Returns:
    The ladder documents in name order: the level system documents for a level note, every typed markdown file of
    the folder for an asset note.
  """
  basenames = ( LevelDoc.BASENAMES
                if spec_frontmatter.parse(spec_paths.read_text(note))[0].get(SpecKey.ROLE) in LEVEL_ROLES else None )

  # the note's own ladder decides membership, in a stable name order
  return [ doc for doc in doc_paths.list_documents(note.parent)
           if spec_doc_types.is_ladder_document(doc, basenames) ]


def _move(doc: Path, result: PromoteResult, bucket: list[str], *, restamp: bool, now: str | None) -> None:
  """
  Apply the approval to one document and file it into a result bucket.

  Notes:
    - A refused document is never written: it is recorded in the result's `refused` list with the stage it keeps
      on disk and contributes nothing to `touched_paths`.

  Args:
    doc: The document to approve.
    result: The result to record into.
    bucket: The result list that receives the document when something was written.
    restamp: Whether to restamp the approval time of an already approved document.
    now: The approval time to stamp, as an ISO 8601 string; the current UTC time when omitted.

  Raises:
    RuntimeError: If a written document does not carry the stage on disk after the write.
  """
  outcome = set_stage.apply_stage(doc, Stage.APPROVED, restamp = restamp, now = now)

  # a refused document is left unwritten, and its entry records the stage it keeps on disk; written paths and
  # mirrored attachments of an accepted change go to the caller's commit
  result.add_touched(outcome.touched_paths)
  result.add_attachments(outcome.attachments)
  if outcome.status == set_stage.StageStatus.REFUSED:
    on_disk = spec_frontmatter.parse(spec_paths.read_text(doc))[0].get(StageKey.STAGE) or ""
    result.refused.append({ _DOC: str(doc), _REASON: outcome.reason or "", _STAGE: on_disk })
  elif outcome.status == set_stage.StageStatus.SET:
    bucket.append(str(doc))


def promote_approved(note: Path, *,
                     transitioned: frozenset[str] = frozenset(),
                     now: str | None = None) -> PromoteResult:
  """
  Promote every accepted document of a status folder-note's ladder in one pass.

  An accepted draft, or an accepted document still at `empty`, becomes `approved`; an already approved document
  named in `transitioned` is restamped with a fresh approval time. A document in its own review or parked as
  deferred is passed over with a reason, and attachments follow their owner's stage. A refusal on one document
  never stops the others.

  An approved document outside a review also moves the parts it no longer lists to its archive.

  When the call promotes or restamps a change's `design.md`, it also starts a cascade round through
  `cascade_round.open_round`: new content of that design reopens the change's cascade, which
  `cascade_reopened` reports, and the change's note path joins `touched_paths`.

  Guarantees:
    - Never commits; every written path is listed once in `touched_paths`, in first-write order.
    - A repeat on an already reconciled folder, with no document named in `transitioned`, writes nothing and
      reports nothing done, while `skipped` and `proposals` keep listing what still waits.
    - A part its document no longer lists is archived only when that document is approved and outside a review.

  Args:
    note: The status folder-note whose ladder is walked.
    transitioned: Basenames of the approved documents whose approval is renewed.
    now: The approval time to stamp, as an ISO 8601 string; the current UTC time when omitted.

  Returns:
    The promoted, restamped, mirrored, skipped, and refused documents, the archived parts, whether a cascade was
    reopened, the asset proposals still waiting for the coordinator, and every written path.

  Raises:
    RuntimeError: If a written document does not carry the stage on disk after the write.
    OSError: If a file cannot be read, written or moved.
    spec_paths.VaultRootError: If a part is to be archived and the content root cannot be resolved from the settings.
  """

  # Contract:
  # This call NEVER commits; the commit belongs to the caller.

  # Contract:
  # Every path this call writes is listed exactly once in `touched_paths`, in the order it was first written.

  # Contract:
  # A repeat on an already reconciled folder, with no document named in `transitioned`, writes nothing.

  # Contract:
  # A part its document no longer lists is archived only when that document is approved and outside a review; until
  # then it stays where it lies.

  # Domain(spec.lifecycle):
  # # Which documents of a ladder are promoted
  # Only an authored document that carries an accepted review verdict is a candidate for promotion; a document
  # without one has nothing to promote. An attachment is never promoted on its own: it follows the stage of the
  # document that owns it. A document that is in its own review is skipped until that review ends, and a deferred
  # document is passed over even when its verdict is accepted. An accepted draft becomes approved, and so does an
  # accepted document still at the not-yet-started stage. An approved document that the wake names as transitioned is
  # a renewed approval and is restamped with a fresh approval time. After the documents are settled, every
  # attachment catches up with the stage its owner now holds.

  result = PromoteResult()
  documents = _ladder_documents(note)

  # every accepted document is promoted, restamped on a named re-approval, or passed over with a reason
  for doc in documents:
    values, _end = spec_frontmatter.parse(spec_paths.read_text(doc))

    # guard: an attachment follows its owner and a document without an accepted verdict has nothing to promote
    if values.get(AttachmentKey.OWNER_DOC) or values.get(SpecKey.REVIEW_RESULT) not in ReviewResultValue.ACCEPTED:
      continue

    # a document in its own review is the review loop's business until the review ends: reported as skipped
    if values.get(SpecKey.REVIEW_ACTIVE) == _TRUE:
      result.skipped.append({ _DOC: str(doc), _REASON: SKIP_IN_REVIEW })
      continue

    # a parked document is passed over even with an approved verdict: reported as skipped
    if values.get(StageKey.STAGE) == Stage.DEFERRED:
      result.skipped.append({ _DOC: str(doc), _REASON: SKIP_DEFERRED })
      continue

    # an accepted draft is promoted; an approved document the wake names is a re-approval
    if set_stage.is_stage_lagging(doc):
      _move(doc, result, result.promoted, restamp = False, now = now)
    elif values.get(StageKey.STAGE) == Stage.APPROVED and doc.name in transitioned:
      _move(doc, result, result.restamped, restamp = True, now = now)

  # every owner's attachments catch up with the owner's stage as it now stands
  for doc in documents:
    values, _end = spec_frontmatter.parse(spec_paths.read_text(doc))
    stage = values.get(StageKey.STAGE)
    if stage and not values.get(AttachmentKey.OWNER_DOC):
      result.add_attachments(set_stage.cascade_attachments(doc, stage))

  # an approved document outside a review sheds the parts it no longer lists
  for doc in documents:
    # guard: a file that went to the archive in the folder of a dropped part has nothing to shed
    if not doc.is_file():
      continue
    values, _end = spec_frontmatter.parse(spec_paths.read_text(doc))
    if values.get(StageKey.STAGE) == Stage.APPROVED and values.get(SpecKey.REVIEW_ACTIVE) != _TRUE \
        and not values.get(AttachmentKey.OWNER_DOC):
      moved, written, held = doc_parts.archive_dropped(doc)
      result.archived.extend(str(part) for part in moved)
      result.add_touched([ str(path) for path in written ])
      result.skipped.extend({ _DOC: str(part), _REASON: reason } for part, reason in held)

  # a change design approved just now, first time or again, starts a cascade round when its content is new
  design = str(doc_paths.locate(note.parent, SiblingDoc.DESIGN))
  if design in result.promoted or design in result.restamped:
    outcome = cascade_round.open_round(note)
    result.cascade_reopened = outcome.reopened
    result.add_touched(outcome.touched_paths)

  # the proposals the accepted documents still carry, read once every stage is settled
  result.proposals = proposal_callouts.find_all_owed_beside(note)
  return result


def main(argv: list[str]) -> int:
  """
  Run the `promote-approved` verb.

  Promote the accepted drafts of the note's ladder, restamp the named re-approvals, and catch attachments up, without
  committing. Print the result as one JSON line, which also lists the asset proposals still waiting for the
  coordinator.

  Notes:
    - Every change to the other documents is already written when the verb exits with 1; a refused document is left
      untouched, and its entry's `stage` names the stage it keeps on disk.

  Args:
    argv: The command-line arguments after the verb name.

  Returns:
    1 when at least one document was refused, 0 otherwise.

  Raises:
    RuntimeError: If a written document does not carry the stage on disk after the write.
    SystemExit: With code 2 if the arguments are invalid.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs promote-approved")
  # waiver: argparse CLI signature -- positional argument names
  parser.add_argument("note", type = Path)
  # waiver: argparse CLI signature -- repeatable option flag
  parser.add_argument("--transitioned", action = "append", default = [])
  # waiver: argparse CLI signature -- option flag + default
  parser.add_argument("--now", default = None)
  args = parser.parse_args(argv)

  # one JSON line carries the whole result; a refusal on any document is the exit code's business
  result = promote_approved(args.note, transitioned = frozenset(args.transitioned), now = args.now)
  print(json.dumps(dataclasses.asdict(result), ensure_ascii = False))
  return _EXIT_REFUSED if result.refused else _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
