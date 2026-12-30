from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_decisions  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
import summary_render  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import (  # noqa: E402  # pylint: disable=import-error,wrong-import-position
    LEVEL_ROLES, AttachmentKey, ReviewResultValue, SpecKey, Stage, StageKey,
)


# The closed stage set, in the order the refusal lists it.
STAGES = ( Stage.EMPTY, Stage.DRAFT, Stage.APPROVED, Stage.REJECTED, Stage.CANCELLED, Stage.DEFERRED )

# The stages an accepted document is promoted from: a draft, or a seeded document whose stage never advanced.
_PROMOTABLE_STAGES = frozenset({ Stage.DRAFT, Stage.EMPTY })

# The two stages a deferred document may leave for.
_DEFERRED_EXITS = frozenset({ Stage.DRAFT, Stage.CANCELLED })

# The stages an un-cancel returns a cancelled document to as recorded; any other recorded stage returns it to draft.
_RESTORED_AS_RECORDED = frozenset({ Stage.EMPTY, Stage.DEFERRED, Stage.REJECTED })

# The document types mandatory for their asset's category, cancelled only together with their asset.
_CANCELLED_ONLY_WITH_ASSET_TYPES = frozenset({ "design", "content-design", "research-design", "system-design", "bug",
                                               "system-architecture" })

# The replacement each removed stage value points its caller at.
_REMOVED_STAGE_HINTS = {
    "review": "use `draft` + `review_active: true`",
    "done": "use `approved`",
    "wtr": "use `draft` or `approved` per intent",
}

# The mirror tag's prefix, the approval stamp key, and the stamp's UTC format.
_STAGE_TAG_PREFIX = "spec/"
_APPROVED_AT = "spec_approved_at"
_STAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

# The markdown suffix an attachment carries, and the frontmatter spelling of a true flag.
_MD = ".md"
_TRUE = "true"

# The `decide promote` result keys this module reads.
_PROMOTE_STATUS = "status"
_PROMOTE_REFUSED = "refused"
_PROMOTE_REASON = "reason"
_PROMOTE_TOUCHED = "touched_paths"

# A `[!decision-candidate]` callout opener, at any blockquote depth.
_CANDIDATE_RE = re.compile(r"^\s*(?:>\s*)+\[!decision-candidate\]", re.IGNORECASE)


# ----------------------------------------------------------------------------------------
class StageStatus:
  """
  Outcome words of a stage change.

  Attributes:
    SET: The change wrote at least one file.
    NOOP: The change found every file already in the requested state and wrote nothing.
    REFUSED: The change was refused, either by the document validation or by the decision registry.
  """

  SET = "set"
  NOOP = "noop"
  REFUSED = "refused"


# ----------------------------------------------------------------------------------------
class SetStageRefusedError(Exception):
  """
  Refusal of a stage change by the document validation.

  Attributes:
    reason: The human-readable refusal reason.
  """

  def __init__(self, reason: str) -> None:
    # the exception's own message is the reason itself
    super().__init__(reason)

    # the reason, kept for callers that report it without parsing the message
    self.reason: str = reason


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class ValidatedDoc:
  """
  Facts about a document that passed the stage-change validation.

  Attributes:
    doc_type: The document's declared `spec_doc_type`.
    product: The owning product's key, empty when the document belongs to no product.
    current_stage: The document's `spec_stage` before the change, empty when it carries none.
    role: The document's `spec_role`, empty when it carries none.
  """

  doc_type: str
  product: str
  current_stage: str
  role: str


def _find_candidate_line(text: str) -> int | None:
  """
  Find the first open decision-candidate callout in a document body.

  Args:
    text: The document's full text.

  Returns:
    The one-based line number of the first callout outside a code fence, or None when there is none.
  """
  # the body starts on the line after the frontmatter's closing fence
  _fm_body, end = spec_frontmatter.block(text)
  first_body = text[:end].count("\n")
  body = spec_frontmatter.split_lines(text)[first_body:]

  # the first callout outside a code fence, numbered as a line of the whole file
  for offset, ( line, in_fence ) in enumerate(zip(body, spec_frontmatter.fenced_lines(body), strict = True)):
    if not in_fence and _CANDIDATE_RE.match(line):
      return first_body + offset + 1
  return None


def _to_repo_relative(path: Path, repo: Path) -> str:
  """
  Express a path relative to the repository root.

  Args:
    path: The path to express.
    repo: The repository root.

  Returns:
    The POSIX-style repo-relative path, or the absolute POSIX path when `path` lies outside the repository.
  """
  resolved = path.resolve()
  return resolved.relative_to(repo).as_posix() if resolved.is_relative_to(repo) else resolved.as_posix()


def compute_restored_stage(recorded: str) -> str:
  """
  Name the stage an un-cancel returns a document to from the stage its cancel recorded.

  Guarantees:
    - A recorded `empty`, `deferred` or `rejected` is returned as it is; every other value, `approved` and the legacy
      `true` included, yields `draft`.

  Args:
    recorded: The document's `spec_cancelled_with_asset` value.

  Returns:
    `empty`, `deferred` or `rejected` for those recorded stages; `draft` for every other value, `approved` and the
    legacy `true` included.
  """

  # Contract:
  # A recorded `empty`, `deferred` or `rejected` stage is returned as it is; every other value, `approved` and the
  # legacy `true` included, yields `draft`. The un-cancel of an asset returns each document to this stage.

  # Domain(spec.lifecycle):
  # # Where an un-cancelled document returns
  # An un-cancelled document returns to the stage it had when its asset was cancelled. A document that had no stage
  # yet, a parked (deferred) one and a rejected one come back exactly as they were, and a draft comes back as a
  # draft. An approved document comes back as a draft, not as approved: its approval described the document before
  # the asset was abandoned, so it is reviewed again from the writing round. A mark written before stages were
  # recorded, or one that names no known stage, counts as a draft.

  # a recorded stage the un-cancel restores as it is, every other one is a draft
  value = recorded.strip()
  return value if value in _RESTORED_AS_RECORDED else Stage.DRAFT


def validate(doc: Path, stage: str, *, restamp: bool, with_asset: bool = False,
             restore_from_cancel: bool = False) -> ValidatedDoc:
  """
  Check that a document may move to the requested stage.

  Guarantees:
    - A document at `cancelled` is moved to `draft` always, and with `restore_from_cancel` also to the stage that
      `compute_restored_stage` names for its `spec_cancelled_with_asset` mark; every other move out of `cancelled`
      is refused.
    - A category-mandatory type (design, system design, bug, system architecture) is cancelled only together with
      its asset; asked alone, the move is refused.

  Args:
    doc: The document to validate.
    stage: The requested stage.
    restamp: Whether the caller asks to restamp the approval time.
    with_asset: Whether the document is cancelled together with its asset, which lets a category-mandatory type
      move to `cancelled`.
    restore_from_cancel: Whether an un-cancel returns the document to the stage its cancel recorded, which lets a
      cancelled document move to that stage.

  Returns:
    The validated facts about the document.

  Raises:
    SetStageRefusedError: If the document carries no declared staged type, is an attachment, the stage is outside the
      closed set, an approval would leave a decision-candidate open, a deferred document is moved anywhere but
      `draft` or `cancelled`, a cancelled document is moved to a stage other than `draft` or, with
      `restore_from_cancel`, the stage its mark restores, a category-mandatory type is cancelled without
      `with_asset`, or `restamp` is asked for a stage other than `approved`.
  """

  # Contract:
  # A document at `cancelled` is moved to `draft` always, and with `restore_from_cancel` also to exactly the stage
  # `compute_restored_stage` names for its `spec_cancelled_with_asset` mark; every other move out of `cancelled`
  # is refused with `SetStageRefusedError`.

  # Contract:
  # A category-mandatory type (design, system design, bug, system architecture) is moved to `cancelled` only
  # when `with_asset` is true; without it the move is refused with `SetStageRefusedError`.

  text = spec_paths.read_text(doc)
  values, _end = spec_frontmatter.parse(text)

  # 1. the document declares a type
  doc_type = spec_doc_types.doc_type_of(doc)

  # guard: an untyped document has no stage ladder to move on
  if not doc_type:
    raise SetStageRefusedError("document carries no spec_doc_type")

  # 2. the type is declared in the owning product's scope, and it carries stages
  repo = spec_paths.find_settings_root(doc.parent)
  product, _record = resolve_product.resolve_product_by_path(repo, _to_repo_relative(doc, repo))
  declaration = spec_doc_types.resolve(repo, doc_type, product)

  # guard: a type the product never declared has no stage rules to check against
  if declaration is None:
    raise SetStageRefusedError(f"type `{doc_type}` is not declared in this product's scope")

  # guard: a type declared without stages carries no spec_stage to set
  if not declaration.get(spec_doc_types.DocTypeFlag.STAGES):
    raise SetStageRefusedError(f"type `{doc_type}` carries no spec_stage")

  # 2a. the document is not an attachment
  owner = values.get(AttachmentKey.OWNER_DOC, "")

  # guard: an attachment's stage mirrors its owner's and is never set on its own
  if owner:
    raise SetStageRefusedError(
        f"document is an attachment of `{owner}` — its stage mirrors the owner's; set the owner's stage instead")

  # Domain(spec.lifecycle):
  # # Stage ladder of an authored document
  # An authored document sits at exactly one of six stages: none yet, draft, approved, rejected, cancelled or
  # deferred. The set is closed. Three older stage words (review, done and wtr) were retired: a document under
  # review is a draft with its review switched on, a finished one is approved, and a waiting one is a draft or
  # approved by intent. A request for a retired word is refused with its replacement named. The stage is always
  # mirrored by a matching stage tag on the same document, so the two never disagree.

  # guard: 3. a stage outside the closed set is refused, with the replacement named for a removed one
  if stage not in STAGES:
    hint = _REMOVED_STAGE_HINTS.get(stage)
    suffix = f"; {hint}" if hint else ""
    raise SetStageRefusedError(f"stage `{stage}` is not in the closed set {' | '.join(STAGES)}{suffix}")

  # Domain(spec.lifecycle):
  # # No approval while a decision-candidate is open
  # A decision-candidate is a question the document still asks of its reviewers. A document that still carries one
  # outside a code example is not settled, so it cannot be approved: the candidate is folded through the document's
  # review first. An approval therefore never ships an open questionnaire.

  # guard: 4. an approval ships no questionnaire
  if stage == Stage.APPROVED and (line := _find_candidate_line(text)) is not None:
    raise SetStageRefusedError(
        f"document carries a decision-candidate at line {line} — fold it through the document's review "
        f"before approving")

  # the stage the document carries now, which the parked-document check and the write both read
  current = values.get(StageKey.STAGE, "")

  # Domain(spec.lifecycle):
  # # Exits of a deferred document
  # A deferred document is parked, not decided. It leaves that stage only by returning to draft, to be worked again,
  # or by being cancelled, to be abandoned. It cannot jump straight to approved, rejected or any other stage.

  # guard: a parked document has exactly two exits
  if current == Stage.DEFERRED and stage not in _DEFERRED_EXITS:
    raise SetStageRefusedError("document is deferred — set it to `draft` or `cancelled` first")

  # Domain(spec.lifecycle):
  # # Exits of a cancelled document
  # Cancelling abandons a document together with its asset. A cancelled document goes back to draft; and when its
  # asset is un-cancelled it goes back to the stage it had when the asset was cancelled. From cancelled it cannot
  # otherwise be approved, rejected, parked or emptied.

  # the exits of a cancelled document: draft always, and on an un-cancel the stage its cancel recorded
  exits = { Stage.CANCELLED, Stage.DRAFT }
  if restore_from_cancel:
    exits.add(compute_restored_stage(str(values.get(StageKey.CANCELLED_WITH_ASSET, ""))))

  # guard: a cancelled document leaves only through draft or, on an un-cancel, the stage its cancel recorded
  if current == Stage.CANCELLED and stage not in exits:
    raise SetStageRefusedError(
        "document is cancelled — it leaves only for `draft` or, on an un-cancel, the stage its cancel recorded; "
        f"requested `{stage}`")

  # Domain(spec.lifecycle):
  # # Mandatory documents are cancelled only with their asset
  # Some document types are mandatory for their asset's category: design, system design, bug and system architecture.
  # An asset cannot exist without them, so such a document is never cancelled on its own. It is cancelled only
  # together with its asset, when the whole asset is abandoned. Every other staged type may be cancelled alone.

  # guard: a category-mandatory type is cancelled only together with its asset
  if stage == Stage.CANCELLED and doc_type in _CANCELLED_ONLY_WITH_ASSET_TYPES and not with_asset:
    raise SetStageRefusedError(f"cancelled not allowed on `{doc}`")

  # guard: the restamp rides only on an approval
  if restamp and stage != Stage.APPROVED:
    raise SetStageRefusedError("--restamp is valid only with `approved`")

  # what the write needs to know about the document that passed
  return ValidatedDoc(doc_type = doc_type, product = product or "", current_stage = current,
                      role = values.get(SpecKey.ROLE, ""))


# ----------------------------------------------------------------------------------------
@dataclass
class StageResult:
  """
  Outcome of a stage change.

  Attributes:
    status: The outcome word, one of the `StageStatus` values.
    stage: The stage that was requested.
    reason: The refusal reason, present only on a refusal.
    approved_at: The approval time stamped by this change, present only when it stamped one.
    attachments: Paths of the attachments whose stage the change mirrored.
    touched_paths: Paths of every file the change wrote, for the caller's commit.
  """

  status: str
  stage: str
  reason: str | None = None
  approved_at: str | None = None
  attachments: list[str] = field(default_factory = list)
  touched_paths: list[str] = field(default_factory = list)


def _utc_now() -> str:
  """
  Return the current UTC time in the approval-stamp format.

  Returns:
    The timestamp as an ISO 8601 string ending in `Z`.
  """
  return datetime.now(UTC).strftime(_STAMP_FORMAT)


def _stamp_stage(text: str, stage: str) -> str:
  """
  Set a document's stage scalar and its mirror tag to the same stage.

  Args:
    text: The document's full text.
    stage: The stage to record.

  Returns:
    The document text carrying the new stage and its `spec/<stage>` tag.
  """
  # the stage scalar and its mirror tag always move together
  text = spec_frontmatter.set_scalar(text, StageKey.STAGE, stage)
  return spec_frontmatter.sweep_tag(text, _STAGE_TAG_PREFIX, f"{_STAGE_TAG_PREFIX}{stage}")


def _write_verified(path: Path, text: str, stage: str) -> None:
  """
  Write a document and confirm the stage landed on disk.

  Args:
    path: The document to write.
    text: The full text to write.
    stage: The stage the written document must carry.

  Raises:
    RuntimeError: If the document does not carry `stage` after the write.
  """
  spec_paths.write_text_atomic(path, text)

  # the stage the document carries once the write landed
  values, _end = spec_frontmatter.parse(spec_paths.read_text(path))

  # guard: a write that did not land the stage would report a promotion that never happened
  if values.get(StageKey.STAGE) != stage:
    raise RuntimeError(f"spec_stage on {path} is not `{stage}` after the write")


def cascade_attachments(owner: Path, stage: str) -> list[str]:
  """
  Mirror an owner document's stage onto its attachments, and on to the attachments of those.

  Attachments sitting in their own review (`review_active: true`) are skipped, their own attachments with them.

  Args:
    owner: The owner document whose folder is scanned for attachments.
    stage: The stage to mirror.

  Returns:
    Paths of the attachments that were rewritten.

  Raises:
    RuntimeError: If a rewritten attachment does not carry `stage` on disk after the write.
  """

  # Domain(spec.lifecycle):
  # # An attachment's stage mirrors its owner's
  # An attachment is a document that belongs to another document, its owner. It has no stage of its own: setting it
  # directly is refused, and whenever the owner changes stage every attachment follows to the same stage, an
  # attachment of an attachment included. An attachment that is itself under review is left alone, because its
  # reviewers own its state until that review ends.

  # each candidate's own frontmatter says whose attachment it is; one sitting in its own review is not this cascade's
  owners: dict[Path, Path] = {}
  for path in doc_paths.list_documents(doc_paths.home(owner)):
    if path != owner and path.is_file():
      values, _end = spec_frontmatter.parse(spec_paths.read_text(path))
      if values.get(AttachmentKey.OWNER_DOC) and values.get(SpecKey.REVIEW_ACTIVE) != _TRUE:
        owners[path] = doc_paths.find_owner(path, values[AttachmentKey.OWNER_DOC])

  # the owner's attachments first, then theirs, each document once
  reached = [ owner ]
  for document in reached:
    reached.extend(path for path, found in owners.items() if found == document and path not in reached)

  # an attachment already at the owner's stage is left byte for byte
  restamped: list[str] = []
  for path in reached[1:]:
    text = spec_paths.read_text(path)
    new = _stamp_stage(text, stage)
    if new != text:
      _write_verified(path, new, stage)
      restamped.append(str(path))
  return restamped


def _refresh_containers(doc: Path) -> list[str]:
  """
  Re-tally the stats of the container notes that count a document's asset.

  A document sitting beside a level note refreshes nothing.

  Args:
    doc: The document whose stage just changed.

  Returns:
    Paths of the container notes whose stats changed.
  """
  asset_dir = doc_paths.home(doc)
  folder_note = asset_dir / f"{asset_dir.name}{_MD}"

  # guard: a level document sits beside its level note, whose counts no stage move below it changes
  if folder_note.is_file():
    values, _end = spec_frontmatter.parse(spec_paths.read_text(folder_note))
    if values.get(SpecKey.ROLE) in LEVEL_ROLES:
      return []

  # every container above the asset re-tallies, and only a note whose stats moved is reported
  return [ str(note) for note in flip_gate.containers_above(asset_dir)
           if summary_render.apply_container_stats(note) ]


def _drop_key(text: str, key: str) -> str:
  """
  Remove one key's line from a document's frontmatter block, if present.

  Args:
    text: The full document text.
    key: The frontmatter key to remove.

  Returns:
    The text without the frontmatter's line for `key`; the body is never touched, and the text is unchanged
    when the key is absent.
  """
  _lines, end = spec_frontmatter.block(text)
  head = re.sub(rf"(?m)^{re.escape(key)}[ \t]*:.*\r?\n", "", text[:end], count = 1)
  return head + text[end:]


def apply_stage(doc: Path, stage: str, *,
                restamp: bool = False,
                now: str | None = None,
                with_asset: bool = False,
                restore_from_cancel: bool = False) -> StageResult:
  """
  Move one authored document to a stage.

  The document, its `spec/<stage>` mirror tag, its attachments, and the container notes counting it all end up
  consistent with the new stage; a real approval carries a `spec_approved_at` stamp, and an approved living
  document's decisions reach the registry.

  Guarantees:
    - Never commits; every written path is listed in the result's `touched_paths` for the caller's commit.
    - Every move out of `approved` or `cancelled` to a stage other than `approved` removes the document's
      `review_result`, so no later promotion pass can return it to `approved` on a stale verdict.
    - A move to `cancelled` with `with_asset` writes `spec_cancelled_with_asset` holding the stage the document had
      (`empty` when it had none) in the same write as the stage; a document already at `cancelled` keeps its mark
      untouched, and every move out of `cancelled` removes it.
    - Moving a document out of `approved`, or out of `cancelled` to a stage other than `approved`, removes its
      `spec_approved_at` stamp, so the stamp exists only while the document is `approved`.
    - A category-mandatory type (design, system design, bug, system architecture) is moved to `cancelled` only
      together with its asset; asked alone, the move is refused and nothing is written.
    - Approving a document that is already `approved` always rewrites its stage marks (stage tag, attachments and
      containers), even on a cancelled, halted or released asset; a registry refusal then skips only the hand-off
      of the document's decisions.

  Notes:
    - A real approval of a living document, a move into `approved` from another stage, is first put to the decision
      registry; on its refusal nothing is written, the document keeps its previous stage, and `touched_paths` is
      empty.

  Args:
    doc: The document to move.
    stage: The requested stage.
    restamp: Whether to restamp the approval time on an already approved document.
    now: The approval time to stamp, as an ISO 8601 string; the current UTC time when omitted.
    with_asset: Whether the document is cancelled together with its asset, which lets a category-mandatory type
      move to `cancelled`.
    restore_from_cancel: Whether an un-cancel returns the document to the stage its cancel recorded, which lets a
      cancelled document move to that stage.

  Returns:
    The outcome, carrying the refusal reason on a refusal and the written paths otherwise.

  Raises:
    RuntimeError: If a written document does not carry `stage` on disk after the write.
  """

  # Contract:
  # This call NEVER commits; the commit belongs to the caller.

  # Contract:
  # Every path this call writes is listed in the result's `touched_paths`,
  # so the caller's commit carries the whole change.

  # Contract:
  # Every move out of `approved` or `cancelled` to a stage other than `approved` removes the document's
  # `review_result`, so no later promotion pass can return it to `approved` on a stale verdict.

  # Contract:
  # A move to `cancelled` with `with_asset` writes `spec_cancelled_with_asset` holding the stage the document had
  # (`empty` when it had none) in the same write as the stage.

  # Contract:
  # A document already at `cancelled` keeps its `spec_cancelled_with_asset` mark untouched when it is cancelled
  # again, so the recorded stage is never overwritten.

  # Contract:
  # Every move out of `cancelled` removes `spec_cancelled_with_asset`.

  # Contract:
  # The `spec_approved_at` stamp exists only while the document is `approved`:
  # every move out of `approved`, or out of `cancelled` to a stage other than `approved`, removes it, so a reader
  # never takes a stale stamp for a current approval.

  # Contract:
  # A category-mandatory type (design, system design, bug, system architecture) is moved to `cancelled` only
  # when `with_asset` is true; without it the move is refused in the result and nothing is written.

  # Contract:
  # Approving a document that is already `approved` always rewrites its stage marks (stage tag, attachments and
  # containers), even when the owning asset is cancelled, halted or released. A refusal by the decision registry
  # then skips only the hand-off of the document's decisions, so the spec doctor can repair stage-tag drift on a
  # closed asset.

  try:
    validated = validate(doc, stage, restamp = restamp, with_asset = with_asset,
                         restore_from_cancel = restore_from_cancel)
  except SetStageRefusedError as refused:
    return StageResult(status = StageStatus.REFUSED, stage = stage, reason = refused.reason)

  # Domain(spec.decisions):
  # # Approval of a living document hands its decisions to the registry
  # Vision, design, bug, tech and architecture documents live on after approval, so the decisions written inside
  # them are kept in the decision registry rather than in the text. Approving one of them moves its decisions
  # there. Before anything is written, the registry is asked whether it will accept the transfer. It may refuse,
  # for example because the owning asset is cancelled, halted or already released. A refusal of a real approval,
  # a move into approved from any other stage, means the approval does not happen at all: no file is written, the
  # document keeps its previous stage, and the outcome is reported as a refusal with the registry's reason.
  # Approving a document that is already approved is not a promotion. It rewrites the document's stage marks at the
  # stage it has, so drift left by older versions is repaired even on a closed asset; when the registry refuses
  # there, only the hand-off of decisions is skipped and the write goes ahead. When the registry accepts, the stage
  # is written and the decisions are moved into the registry.

  # an approved living doc hands its decisions to the registry, so the registry is asked before any write
  promotes = stage == Stage.APPROVED and validated.role in spec_decisions.LIVING_ROLES
  refusal = spec_decisions.promote_refusal(doc) if promotes else None

  # guard: a registry refusal of a real promotion leaves every file as it was
  if refusal is not None and validated.current_stage != Stage.APPROVED:
    return StageResult(status = StageStatus.REFUSED, stage = stage, reason = refusal)

  # a document already approved is only restamped, so a registry refusal skips the hand-off instead of the write
  promotes = promotes and refusal is None

  # Domain(spec.lifecycle):
  # # Approval stamp
  # An approved document records the moment of its approval, and that moment exists only while the document is
  # approved. It is written when the document enters approved from any other stage, and again only when the caller
  # explicitly asks to restamp. It is removed on every move out of approved, whether to draft, rejected, cancelled,
  # deferred or empty, and also when a document returns from cancellation to any stage but approved, so nobody reads
  # a past approval as a current one. Approving a document that is already
  # approved leaves the original moment untouched, so a repeated call never rewrites history. The stamp belongs to
  # approval alone: asking to restamp while moving to any other stage is refused. The moment is the current UTC time
  # unless the caller supplies one.

  # the stage, its mirror tag and, on a real approval or a restamp, the approval stamp land in one edit
  text = spec_paths.read_text(doc)
  new = _stamp_stage(text, stage)

  # Domain(spec.lifecycle):
  # # Rolling an approved document back retracts its verdict
  # An approved document is moved back when what it was built from has changed, or is abandoned. The review verdict
  # that approved it no longer describes it, so any move out of approved to a stage other than approved retracts that
  # verdict too; otherwise the document would read as accepted-but-not-yet-promoted and be promoted straight back.

  # Domain(spec.lifecycle):
  # # A document returning from cancellation is reviewed again
  # A cancelled document comes back to be reviewed and then approved. A verdict it carried from before the
  # cancellation describes the document as it stood then, not a review it has passed since, so any move out of
  # cancelled to a stage other than approved retracts that verdict as well; otherwise a document cancelled after
  # approval would read as accepted-but-not-yet-promoted and be approved again without any review.

  # a roll-back from approved, or a return from cancellation, drops the old verdict, so the next promote walk
  # cannot approve the document on it
  if validated.current_stage in ( Stage.APPROVED, Stage.CANCELLED ) \
      and stage not in ( Stage.APPROVED, validated.current_stage ):
    new = _drop_key(new, SpecKey.REVIEW_RESULT)

  # Domain(spec.lifecycle):
  # # A document cancelled with its asset is marked
  # A document abandoned together with its asset carries a mark saying so, written in the same edit as its stage.
  # The mark records the stage the document had when it was cancelled, a document with no stage yet counting as
  # empty. It is what lets un-cancelling the asset bring back only the documents the cancellation took, each to the
  # stage it had, and leave alone one that was cancelled on its own. A document that is already cancelled keeps its
  # mark when it is cancelled again, so the recorded stage is never overwritten. The mark exists only while the
  # document is cancelled and goes away when it leaves cancelled for any stage.

  # a document cancelled with its asset records the stage it had in the same edit; leaving `cancelled` takes the
  # mark off
  if stage == Stage.CANCELLED and with_asset and validated.current_stage != Stage.CANCELLED:
    new = spec_frontmatter.set_scalar(new, StageKey.CANCELLED_WITH_ASSET, validated.current_stage or Stage.EMPTY)
  elif validated.current_stage == Stage.CANCELLED and stage != Stage.CANCELLED:
    new = _drop_key(new, StageKey.CANCELLED_WITH_ASSET)

  # a move out of approved, or a return from cancellation, retracts the approval moment, so no reader takes a stale
  # stamp for a current approval
  if stage != Stage.APPROVED and validated.current_stage in ( Stage.APPROVED, Stage.CANCELLED ):
    new = _drop_key(new, _APPROVED_AT)

  # a real approval or an explicit restamp records the approval moment
  approved_at = None
  if stage == Stage.APPROVED and (validated.current_stage != Stage.APPROVED or restamp):
    approved_at = now or _utc_now()
    new = spec_frontmatter.set_scalar(new, _APPROVED_AT, approved_at)
  touched: list[str] = []
  if new != text:
    _write_verified(doc, new, stage)
    touched.append(str(doc))

  # every attachment outside its own review mirrors the owner's new stage
  attachments = cascade_attachments(doc, stage)
  touched.extend(attachments)

  # every container note counting the asset re-tallies its stats
  touched.extend(_refresh_containers(doc))

  # the outcome of the stage write, before any decision registry hand-off
  result = StageResult(status = StageStatus.SET if touched else StageStatus.NOOP, stage = stage,
                       approved_at = approved_at, attachments = attachments, touched_paths = touched)

  # the registry already accepted the transfer above; a refusal here could only come from a race
  if promotes:
    promoted = spec_decisions.promote(doc)
    if promoted.get(_PROMOTE_STATUS) == _PROMOTE_REFUSED:
      result.status = StageStatus.REFUSED
      result.reason = promoted.get(_PROMOTE_REASON)
      return result
    for path in promoted.get(_PROMOTE_TOUCHED, []):
      if path not in result.touched_paths:
        result.touched_paths.append(path)
    if result.touched_paths:
      result.status = StageStatus.SET
  return result


def is_stage_lagging(doc: Path) -> bool:
  """
  Check whether a document was accepted in review yet still sits at `draft` or `empty`.

  Args:
    doc: The document to check.

  Returns:
    True when the document carries an accepted `review_result`, a `spec_stage` of `draft` or `empty` (a seeded
    document whose stage was never advanced), no active review, and is not an attachment.
  """

  # Domain(spec.lifecycle):
  # # Promotion of an accepted document
  # A document accepted in review is promoted to approved from draft, and also from the not-yet-started stage: a
  # seeded document may enter review before its stage was advanced, and its accepted verdict must not strand it. A
  # document without an accepted verdict at that stage is not promoted.

  values, _end = spec_frontmatter.parse(spec_paths.read_text(doc))
  return (
      values.get(SpecKey.REVIEW_RESULT) in ReviewResultValue.ACCEPTED
      and values.get(StageKey.STAGE) in _PROMOTABLE_STAGES
      and values.get(SpecKey.REVIEW_ACTIVE) != _TRUE
      and not values.get(AttachmentKey.OWNER_DOC)
  )


def main(argv: list[str]) -> int:
  """
  Run the `set-stage` verb.

  Print the outcome as one JSON line.

  Args:
    argv: The command-line arguments after the verb name.

  Returns:
    1 when the change was refused, 0 otherwise.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs set-stage")
  # waiver: argparse CLI signature -- positional argument names
  parser.add_argument("file", type = Path)
  # waiver: argparse CLI signature -- positional argument names
  parser.add_argument("stage")
  # waiver: argparse CLI signature -- the legacy author argument, accepted and ignored
  parser.add_argument("author", nargs = "?", default = None)
  # waiver: argparse CLI signature -- option flag
  parser.add_argument("--restamp", action = "store_true")
  # waiver: argparse CLI signature -- option flag + default
  parser.add_argument("--now", default = None)
  args = parser.parse_args(argv)

  # one JSON line carries the whole result; the exit code tells success from refusal
  result = apply_stage(args.file, args.stage, restamp = args.restamp, now = args.now)
  print(json.dumps({
      "status": result.status, "stage": result.stage, "approved_at": result.approved_at,
      "attachments": result.attachments, "touched_paths": result.touched_paths, "reason": result.reason,
  }, ensure_ascii = False))
  return 1 if result.status == StageStatus.REFUSED else 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
