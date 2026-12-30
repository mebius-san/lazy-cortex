"""
The round of a change's cascade: which edition of the change's design the targets must carry, and which targets do.

A change carries its own `design.md` into the `design.md` of every target it names. A round starts when the change's
design is approved with content the recorded round does not hold; when the cascade had already made progress, the
new round opens it again, so every target is folded anew. A target counts as folded in the round only once its own
`design.md` is approved after the round started.
"""
from __future__ import annotations

import hashlib
import sys
from dataclasses import dataclass, field
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_types  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import (  # noqa: E402  # pylint: disable=import-error,wrong-import-position
    AssetTypeKey, SiblingDoc, SpecCascadeKey, SpecMomentKey, SpecTargetsKey, Stage, StageKey,
)


# The shipped asset type whose design cascades into its targets.
CHANGE_ASSET_TYPE = "change"

# The owner-tag prefix of an H1 section another worker owns; its content is not the design's own.
_PROTECTED_PREFIX = "#protected/"
# An H1 heading line opens a section.
_H1_PREFIX = "# "

# The status note's file suffix.
_MARKDOWN_SUFFIX = ".md"


# ----------------------------------------------------------------------------------------
@dataclass
class RoundOutcome:
  """
  What starting a cascade round did to a change's status note.

  Attributes:
    reopened: Whether the round opened a cascade that had already made progress.
    touched_paths: The paths the call wrote, the status note at most.
  """

  # Whether the round opened a cascade that had already made progress.
  reopened: bool = False
  # The paths the call wrote, the status note at most.
  touched_paths: list[str] = field(default_factory = list)


def is_change(asset_dir: Path, asset_type: str) -> bool:
  """
  Tell whether an asset is a change, of the shipped `change` type or of a type declared as its alias.

  Args:
    asset_dir: The asset folder.
    asset_type: The asset's `spec_asset_type`.

  Returns:
    True for a change or an alias of it; False for every other type, and for an alias whose declaration cannot be
    resolved.
  """
  # guard: an untyped asset is no change
  if not asset_type:
    return False

  # the type's base, read through the covering product's declarations
  vault = spec_paths.find_settings_root(asset_dir.resolve())
  _key, record = resolve_product.effective_record_by_path(vault, asset_dir.resolve().relative_to(vault).as_posix())
  try:
    return (asset_types.alias_base(asset_type, record or {}) or asset_type) == CHANGE_ASSET_TYPE
  # waiver: a broken alias declaration is the audit's to report; here it only means the asset is no change
  except ValueError:
    return False


def design_digest(doc: Path) -> str:
  """
  Digest the content of a design document, the part a cascade carries into the targets.

  Args:
    doc: The design document.

  Returns:
    The hex digest of the document's body. The frontmatter, trailing whitespace, surrounding blank lines and every
    H1 section another worker owns are left out, so only an edit of the design's own text changes the digest.
  """

  # Domain(spec.lifecycle):
  # # What counts as a new edition of a change's design
  # A change's design is carried into its targets as text. Approving it again starts a new round of that carrying
  # only when its own text changed: the document's header data, spacing at line ends, blank lines around the text,
  # and sections other tools keep inside the document, such as the review history, are not the design's text, so
  # a change in them alone is no new edition.

  # the body after the frontmatter, line by line
  text = spec_paths.read_text(doc)
  _values, fm_end = spec_frontmatter.parse(text)
  lines = spec_frontmatter.split_lines(text[fm_end:])
  fenced = spec_frontmatter.fenced_lines(lines)

  # every line outside a section another worker owns, trailing whitespace dropped
  kept: list[str] = []
  skipping = False
  for index, line in enumerate(lines):
    if not fenced[index] and line.startswith(_H1_PREFIX):
      skipping = _next_content_line(lines, index + 1).startswith(_PROTECTED_PREFIX)
    if not skipping:
      kept.append(line.rstrip())

  # the digest of the design's own text, blank lines around it dropped
  return hashlib.sha256("\n".join(kept).strip("\n").encode("utf-8")).hexdigest()


def _next_content_line(lines: list[str], start: int) -> str:
  """
  Find the first non-blank line from an index on.

  Args:
    lines: The body lines.
    start: The index to start at.

  Returns:
    The first non-blank line, stripped, or an empty string when none follows.
  """
  return next(( line.strip() for line in lines[start:] if line.strip() ), "")


def _approved_at(doc: Path) -> str | None:
  """
  Read the approval moment of a document that stands approved.

  Args:
    doc: The document.

  Returns:
    Its `spec_approved_at`, or None when the document is missing, not approved, or carries no stamp.
  """
  # guard: a missing document has no approval
  if not doc.is_file():
    return None

  # the stamp counts only while the document stands approved
  values, _end = spec_frontmatter.parse(spec_paths.read_text(doc))
  if str(values.get(StageKey.STAGE, "")).strip() != Stage.APPROVED:
    return None
  return str(values.get(SpecMomentKey.APPROVED_AT, "")).strip() or None


def round_moment(asset_dir: Path, values: dict) -> str | None:
  """
  Name the moment the change's current cascade round started.

  Args:
    asset_dir: The change's folder.
    values: The change's status-note frontmatter.

  Returns:
    The recorded round moment; without one, the approval moment of the change's `design.md`; None when neither
    exists.
  """
  recorded = str(values.get(SpecCascadeKey.ROUND_AT, "")).strip()
  return recorded or _approved_at(doc_paths.locate(asset_dir, SiblingDoc.DESIGN))


def stale_targets(asset_dir: Path, tokens: Iterable[str], *, since: str | None) -> list[str]:
  """
  Name the targets whose design does not carry the change's current round yet.

  Args:
    asset_dir: The change's folder.
    tokens: The target tokens to judge.
    since: The moment the round started; None judges no target stale.

  Returns:
    The tokens, in the given order, naming an asset whose `design.md` exists and is not approved after `since`.
    A token that names no asset, or an asset with no `design.md`, is never stale.
  """

  # Domain(spec.lifecycle):
  # # A target carries the change only once it is approved after the change
  # A target has taken a change's design in only when the target's own design was approved after the change's
  # design was approved with its current text. A target whose design was approved earlier, or stands unapproved,
  # still holds an older edition. A target that cannot be found, or that has no design to carry the change, is
  # never held against the change.

  # guard: with no round started there is nothing to be behind
  if since is None:
    return []

  # every token naming a design that is not approved after the round started
  stale: list[str] = []
  for token in tokens:
    target = resolve_product.resolve_asset_token(asset_dir, token)

    # guard: a token naming no asset, or an asset without a design, holds no edition
    if target is None or not (design := doc_paths.locate(target, SiblingDoc.DESIGN)).is_file():
      continue
    approved = _approved_at(design)
    if approved is None or approved <= since:
      stale.append(token)
  return stale


def open_round(note: Path) -> RoundOutcome:
  """
  Start a cascade round for a change whose `design.md` was just approved, when its content is a new edition.

  Guarantees:
    - Never commits; the written note is listed in `touched_paths` for the caller's commit.
    - A new edition records its digest and its approval moment on the note; when the cascade had made progress, it
      also turns `spec_cascade_done` off and keeps in `spec_cascade_targets_done` only the tokens that name no
      asset, so every target is folded again.

  Args:
    note: The change's status note.

  Returns:
    What the call wrote. A note that is not a change's, a design that is not approved, or a design whose content
    the recorded round already holds leaves the note untouched.
  """

  # Contract:
  # This call NEVER commits; a written note is listed in `touched_paths`.

  # Contract:
  # A new edition of an approved change design records its digest and approval moment; a cascade that had made
  # progress is reopened: `spec_cascade_done` off, and only tokens naming no asset kept as folded.

  # Domain(spec.lifecycle):
  # # A new edition of a change's design is carried into every target again
  # When a change's design is approved with new text after its cascade has started, the targets hold an older
  # edition. The cascade is opened again: it no longer counts as complete, and every target that exists has to be
  # carried into once more. A target that never existed stays set aside, since there is nothing to carry into.
  # Approving the same text again starts nothing.

  # the change's note and design as they stand
  asset_dir = note.parent
  text = spec_paths.read_text(note)
  values, fm_end = flip_gate.parse_frontmatter(text)
  design = doc_paths.locate(asset_dir, SiblingDoc.DESIGN)

  # guard: only an approved change design opens a round
  approved = _approved_at(design)
  if approved is None or not is_change(asset_dir, str(values.get(AssetTypeKey.TYPE) or "")):
    return RoundOutcome()

  # guard: the recorded round already carries this content
  digest = design_digest(design)
  if str(values.get(SpecCascadeKey.DESIGN_DIGEST, "")).strip() == digest:
    return RoundOutcome()

  # the round's edition and moment
  fm_text = text[:fm_end]
  fm_text = spec_frontmatter.set_scalar(fm_text, SpecCascadeKey.DESIGN_DIGEST, digest)
  fm_text = spec_frontmatter.set_scalar(fm_text, SpecCascadeKey.ROUND_AT, approved)

  # a cascade that already made progress is opened again; tokens naming no asset stay set aside
  folded = spec_frontmatter.read_list(fm_text, SpecCascadeKey.TARGETS_DONE)
  reopened = bool(folded) or flip_gate.is_true(values, SpecCascadeKey.DONE)
  if reopened:
    fm_text = flip_gate.set_bool(fm_text, SpecCascadeKey.DONE, False)
    fm_text = spec_frontmatter.write_list(fm_text, SpecCascadeKey.TARGETS_DONE, [
        token for token in folded if resolve_product.resolve_asset_token(asset_dir, token) is None
    ])

  # the note is written for the caller's commit
  spec_paths.write_text_atomic(note, fm_text + text[fm_end:])
  return RoundOutcome(reopened = reopened, touched_paths = [ str(note) ])


def convergence_refusal(asset_dir: Path, key: str, value: object) -> str | None:
  """
  Say why a cascade bookkeeping write would declare a target folded that does not carry the current round.

  Args:
    asset_dir: The change's folder.
    key: The status-note key about to be written.
    value: The parsed value about to be written.

  Returns:
    The reason, naming the stale targets, when `spec_cascade_done` is about to turn on while a target is stale, or
    when `spec_cascade_targets_done` is about to list a stale target; None otherwise, and for a note that is not a
    change's.
  """

  # Domain(spec.lifecycle):
  # # A cascade is complete only when every target carries the current edition
  # A change's cascade is not declared complete, and a target is not marked as carried, while that target's design
  # is not approved after the change's design was approved with its current text.

  # guard: only the two convergence writes are judged
  if key not in ( SpecCascadeKey.DONE, SpecCascadeKey.TARGETS_DONE ) or value is False:
    return None

  # guard: only a change's note carries a cascade
  note = asset_dir / f"{asset_dir.name}{_MARKDOWN_SUFFIX}"
  text = spec_paths.read_text(note)
  values, fm_end = flip_gate.parse_frontmatter(text)
  if not is_change(asset_dir, str(values.get(AssetTypeKey.TYPE) or "")):
    return None

  # the targets the write declares folded: every declared target, or the listed ones
  tokens = (
      spec_frontmatter.read_list(text[:fm_end], SpecTargetsKey.TARGETS) if key == SpecCascadeKey.DONE
      else [ str(token) for token in value ] if isinstance(value, list) else []
  )
  since = round_moment(asset_dir, values)
  stale = stale_targets(asset_dir, tokens, since = since)

  # guard: every target carries the current round
  if not stale:
    return None
  return (f"cascade not converged: the approved design.md of {', '.join(stale)} is not newer than the change's "
          f"design approved at {since}; fold the change into it again")
