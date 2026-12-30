"""
Read-only structural check of the markdown files under a spec directory.

Implements the `spec-check` verb of the specs CLI, used by the `lazy-spec.audit` skill. Every finding is a mapping
with `path` (relative to the scanned root), `kind` and `detail`; `kind` comes from the closed set of finding
kinds held in the module's constants. The check never writes a file.
"""

from __future__ import annotations

import argparse
import json
import os
import re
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
import asset_settle  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_folders  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_size  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import proposal_callouts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import (  # noqa: E402
  AssetState,
  AttachmentKey,
  Gate,
  Section,
  SpecKey,
  SpecStateKey,
  SpecValue,
  Stage,
  StageKey,
)


# The closed set of finding kinds.
STAGE_NOT_IN_SET = "stage-not-in-set"
STAGE_TAG_MIRROR = "stage-tag-mirror"
ATTACHMENT_STAGE_MIRROR = "attachment-stage-mirror"
GATE_BLOCK_UNLABELLED = "gate-block-unlabelled"
CHECKBOX_OUTSIDE_GATE = "checkbox-outside-gate"
PROPOSAL_UNMATERIALIZED = "proposal-unmaterialized"
FOLDER_BESIDE_DOCUMENT = "folder-beside-document"
STATE_NOT_DEFERRED = "state-not-deferred"
STATE_DEFERRED_LIVE = "state-deferred-live"
STATE_NOT_IN_REVIEW = "state-not-in-review"
STATE_IN_REVIEW_IDLE = "state-in-review-idle"
STATE_NOT_DONE = "state-not-done"
STATE_DONE_UNRELEASED = "state-done-unreleased"
ASSET_PLACE_MISMATCH = "asset-place-mismatch"
OVERSIZE = "oversize"
OVERSIZE_UNKNOWN = "oversize-unknown"
SIZE_WAIVER_INVALID = "size-waiver-invalid"

# The kinds that report an asset's `spec_state` disagreeing with its documents or gates.
STATE_KINDS = frozenset({
    STATE_NOT_DEFERRED, STATE_DEFERRED_LIVE, STATE_NOT_IN_REVIEW, STATE_IN_REVIEW_IDLE, STATE_NOT_DONE,
    STATE_DONE_UNRELEASED,
})

# The details of the two state findings whose text names no value read from the note.
_IDLE_DETAIL = "`spec_state` is `in-review` but no document is under review"
_UNRELEASED_DETAIL = "`spec_state` is `done` but `spec_released` is not true"
# The states the value table ranks below `in-review`, which a document under review contradicts.
_BELOW_IN_REVIEW = frozenset({ AssetState.DRAFT, AssetState.IMPLEMENTATION, AssetState.TESTING, AssetState.DONE })
# The states that cannot hold once the asset is released: drafting, building, testing or waiting for a release.
_UNRELEASED_STATES = frozenset({
    AssetState.DRAFT, AssetState.IMPLEMENTATION, AssetState.TESTING, AssetState.AWAITING_RELEASE,
    AssetState.IN_RELEASE,
})

# The keys of one finding.
_PATH = "path"
_KIND = "kind"
_DETAIL = "detail"

# The verb's exit codes: a finished check whatever it found, and a missing directory.
_EXIT_OK = 0
_EXIT_USAGE = 2

# The markdown suffix, the hidden-entry prefix, the frontmatter list of tags and the stage tag family.
_MD = ".md"
_HIDDEN = "."
_TAGS = "tags"
_STAGE_TAG_PREFIX = "spec/"
_TRUE = "true"
_ENCODING = "utf-8"

# The roles of a coordination folder-note, the notes that carry a `# Gates` section.
_NOTE_ROLES = frozenset({ "status", "product", "catalog" })

# The frontmatter fence and the H1 heading prefix that bound a note's sections.
_FENCE = "---"
_H1_PREFIX = "# "

# A callout's opening line, a gate callout's opening line capturing its label, and a checkbox line at any depth.
_QUOTE = ">"
_CALLOUT_HEAD_RE = re.compile(r"^>\s*\[!")
_GATE_HEAD_RE = re.compile(r"^>\s*\[!gate\](.*)$")
_CHECKBOX_RE = re.compile(r"^(?:>\s*)*[-*]\s+\[[ xX]\]")


def _build_finding(path: str, kind: str, detail: str) -> dict[str, str]:
  """
  Build one finding.

  Args:
    path: The document path relative to the scanned root.
    kind: The finding kind, one of the module's kind constants.
    detail: The human-readable explanation of the finding.

  Returns:
    The finding mapping with `path`, `kind` and `detail`.
  """
  return { _PATH: path, _KIND: kind, _DETAIL: detail }


def _is_staged_type(repo: Path, rel_repo: str, doc_type: str) -> bool:
  """
  Tell whether a document type carries a stage in the product the document sits under.

  Args:
    repo: The settings root of the repository.
    rel_repo: The document path relative to the repository root.
    doc_type: The document type name.

  Returns:
    True when the type's declaration, resolved in the scope of that product, has `stages: true`.
  """
  # the type's own declaration, in the scope of the product the document sits under
  product, _record = resolve_product.resolve_product_by_path(repo, rel_repo)
  declaration = spec_doc_types.resolve(repo, doc_type, product)
  return bool(declaration and declaration.get(spec_doc_types.DocTypeFlag.STAGES))


def _find_all_stage_findings(rel: str, text: str, values: dict) -> list[dict[str, str]]:
  """
  Report stage problems of a staged document.

  A value outside the stage set is reported as
  `stage-not-in-set`. Stage tags other than exactly `spec/<stage>` (missing, stale or duplicated) are reported as
  `stage-tag-mirror`. A document without a stage gets no finding.

  Args:
    rel: The document path relative to the scanned root.
    text: The full document text.
    values: The document's frontmatter values.

  Returns:
    The findings, empty when the stage and its tag are consistent or the document has no stage.
  """
  stage = values.get(StageKey.STAGE, "")

  # guard: a staged type without a stage is no closed-set or mirror question
  if not stage:
    return []

  # the value against the closed set
  found: list[dict[str, str]] = []
  if stage not in set_stage.STAGES:
    found.append(_build_finding(rel, STAGE_NOT_IN_SET,
                                f"spec_stage `{stage}` is not in the closed set {' | '.join(set_stage.STAGES)}"))

  # the mirror tag family must hold exactly the stage's own tag
  mirror = [ tag for tag in spec_frontmatter.read_list(text, _TAGS) if tag.startswith(_STAGE_TAG_PREFIX) ]
  if mirror != [ f"{_STAGE_TAG_PREFIX}{stage}" ]:
    found.append(_build_finding(rel, STAGE_TAG_MIRROR, f"spec_stage `{stage}` but stage tags {mirror}"))
  return found


def _find_all_attachment_findings(path: Path, rel: str, values: dict) -> list[dict[str, str]]:
  """
  Report an attachment whose stage differs from its owner document's stage.

  Nothing is reported while the attachment has `review_active: true`, when the owner file is missing, or when the
  owner carries no stage.

  Args:
    path: The attachment file path.
    rel: The attachment path relative to the scanned root.
    values: The attachment's frontmatter values.

  Returns:
    A single `attachment-stage-mirror` finding, or an empty list when there is nothing to report.

  Raises:
    OSError: When the attachment's owner document or its surroundings cannot be read.
  """
  owner = doc_paths.find_owner(path, values[AttachmentKey.OWNER_DOC])

  # guard: an attachment in its own review catches up on its finalize wake, and a missing owner mirrors nothing
  if values.get(SpecKey.REVIEW_ACTIVE) == _TRUE or not owner.is_file():
    return []

  # the attachment's stage must copy its owner's
  owner_stage = spec_frontmatter.parse(spec_paths.read_text(owner))[0].get(StageKey.STAGE, "")
  stage = values.get(StageKey.STAGE, "")

  # guard: an owner without a stage, or an attachment already at it, is no drift
  if not owner_stage or stage == owner_stage:
    return []
  return [ _build_finding(rel, ATTACHMENT_STAGE_MIRROR,
                          f"spec_stage `{stage or 'none'}` differs from owner `{owner.name}` at `{owner_stage}`") ]


def _gates_lines(lines: list[str]) -> list[str]:
  """
  Extract the lines of the `# Gates` section.

  The heading is looked up outside the frontmatter and outside code fences; the section ends at the next H1.

  Args:
    lines: The document lines.

  Returns:
    The lines of the section body, empty when the section is absent.
  """
  # the body starts after a leading frontmatter block
  start = 0
  if lines and lines[0].rstrip() == _FENCE:
    start = next(( idx + 1 for idx in range(1, len(lines)) if lines[idx].rstrip() == _FENCE ), len(lines))

  # the `# Gates` heading outside every code fence, up to the next H1
  fenced = spec_frontmatter.fenced_lines(lines)
  head = next(( idx for idx in range(start, len(lines))
                if not fenced[idx] and lines[idx].rstrip() == Section.GATES ), None)

  # guard: a note without the section has no blocks to check
  if head is None:
    return []

  # the section's lines, from below the heading to the next H1 outside a fence
  end = next(( idx for idx in range(head + 1, len(lines)) if not fenced[idx] and lines[idx].startswith(_H1_PREFIX) ),
             len(lines))
  return lines[head + 1:end]


def _find_all_gate_findings(rel: str, text: str) -> list[dict[str, str]]:
  """
  Report malformed launch-checkbox blocks in the `# Gates` section.

  A `[!gate]` callout whose head line carries no label is reported as `gate-block-unlabelled`. A checkbox line
  that sits inside no callout is reported as `checkbox-outside-gate`; gate, question and conflict callouts all
  count as callouts.

  Args:
    rel: The document path relative to the scanned root.
    text: The full document text.

  Returns:
    The findings, empty when the section is absent or well-formed.
  """
  section = _gates_lines(spec_frontmatter.split_lines(text))
  found: list[dict[str, str]] = []
  inside = [ False ] * len(section)
  pos = 0
  while pos < len(section):
    # a line that opens no callout belongs to none: scan on
    if not _CALLOUT_HEAD_RE.match(section[pos]):
      pos += 1
      continue

    # the callout runs over the consecutive quoted lines, stopping where another callout opens
    end = pos + 1
    while end < len(section) and section[end].startswith(_QUOTE) and not _CALLOUT_HEAD_RE.match(section[end]):
      end += 1
    inside[pos:end] = [ True ] * ( end - pos )

    # a gate callout names its label on its head line
    gate = _GATE_HEAD_RE.match(section[pos])
    if gate is not None and not gate.group(1).strip():
      found.append(_build_finding(rel, GATE_BLOCK_UNLABELLED,
                                  f"`[!gate]` block without a label: `{section[pos].strip()}`"))
    pos = end

  # every checkbox in the section sits inside a callout
  found.extend(_build_finding(rel, CHECKBOX_OUTSIDE_GATE, f"checkbox outside any callout: `{line.strip()}`")
               for line, held in zip(section, inside, strict = True) if not held and _CHECKBOX_RE.match(line))
  return found


def _find_all_state_findings(repo: Path, path: Path, rel: str, values: dict) -> list[dict[str, str]]:
  """
  Report an asset whose `spec_state` contradicts its documents or its gates.

  Args:
    repo: The settings root of the repository.
    path: The asset's status note.
    rel: The note path relative to the scanned root.
    values: The note's parsed frontmatter.

  Returns:
    The state findings of the asset, empty when its state agrees with what can be read mechanically.

  Raises:
    OSError: When the asset's folder or one of its documents cannot be read.
  """

  # Domain(spec.lifecycle):
  # # Parked asset
  # An asset is parked only when it has at least one document that carries a stage and every such document is
  # deferred. An asset with no stage-bearing document is never parked, and one live document keeps the asset
  # active. A parked asset's state must read deferred, and a deferred state must have every stage-bearing document
  # parked. The read-only check reports an asset that is parked while its state says otherwise, and a deferred
  # state beside a document that is still live, on that document. It never corrects the state: only the asset's
  # coordinator writes it.

  # Domain(spec.lifecycle):
  # # Asset state against review
  # A document under review means the asset is in review. While any document of the asset is under review, its
  # state cannot be one ranked below in-review: draft, implementation, testing or done. Conversely, an in-review
  # state with no document under review is wrong. The read-only check reports the contradiction and never
  # corrects it: only the asset's coordinator writes the state.

  # Domain(spec.lifecycle):
  # # Asset state against the released gate
  # A set released gate means the work is done. While it is set, the asset's state cannot be draft, implementation,
  # testing, awaiting-release or in-release: an asset past release is no longer being drafted, built, tested or
  # waiting for a release, and re-approving its start document turns the released gate off again. Conversely, a done
  # state without the released gate is wrong. The read-only check reports the contradiction and never corrects it:
  # only the asset's coordinator writes the state.

  # Domain(spec.lifecycle):
  # # Which asset states are checked mechanically
  # Only a state that documents and gates alone can contradict is checked. A state that depends on the note's
  # checkboxes, its open questions or its releases cannot be judged from them, so the check never decides whether an
  # asset is waiting on the operator, waiting for a release or in an open release. It never reports an asset for
  # lacking those states, nor for claiming them while the evidence for them is absent. Like any state that cannot
  # hold once the work is released, awaiting-release and in-release are still reported when the released gate is
  # set. A cancelled asset is exempt entirely: its state describes work that was frozen, which its cancelled
  # documents do not show.

  # guard: a cancelled asset's state describes the frozen work, which its cancelled documents do not show
  if _is_true(values, Gate.SPEC_CANCELLED):
    return []

  # the stage of every stage-bearing sibling, and whether any sibling is under review
  stages: dict[str, str] = {}
  reviewed = False
  for sibling in doc_paths.list_documents(path.parent):
    # guard: only a sibling markdown document can carry a stage or a review
    if sibling == path or sibling.name.startswith(_HIDDEN) or not sibling.is_file():
      continue

    # the sibling's frontmatter, read once for its review flag and its stage
    sibling_values = spec_frontmatter.parse(spec_paths.read_text(sibling))[0]
    reviewed = reviewed or _is_true(sibling_values, SpecKey.REVIEW_ACTIVE)

    # guard: only a document of a staged type counts toward the stages
    doc_type = spec_doc_types.doc_type_of(sibling)
    if not doc_type or not _is_staged_type(repo, sibling.relative_to(repo).as_posix(), doc_type):
      continue

    # the stage the document carries, empty when it has none
    stages[sibling.relative_to(path.parent).as_posix()] = str(sibling_values.get(StageKey.STAGE, ""))

  # the state against the parked documents, the reviews and the released gate
  state = str(values.get(SpecStateKey.STATE) or "")
  shown = state or "absent"
  parked = bool(stages) and all(stage == Stage.DEFERRED for stage in stages.values())
  found: list[dict[str, str]] = []

  # parked documents and the deferred state must agree both ways
  if parked and state != AssetState.DEFERRED:
    found.append(_build_finding(rel, STATE_NOT_DEFERRED,
                                f"every stage-bearing document is deferred but `spec_state` is `{shown}`"))
  if state == AssetState.DEFERRED:
    folder = rel.rsplit("/", 1)[0] + "/" if "/" in rel else ""
    found.extend(
        _build_finding(f"{folder}{name}", STATE_DEFERRED_LIVE,
                       f"the asset's `spec_state` is `deferred` but the document sits at `{stage or 'absent'}`")
        for name, stage in stages.items() if stage != Stage.DEFERRED
    )

  # a document under review and the in-review state must agree both ways
  if reviewed and state in _BELOW_IN_REVIEW:
    found.append(_build_finding(rel, STATE_NOT_IN_REVIEW,
                                f"a sibling document is under review but `spec_state` is `{shown}`"))
  if state == AssetState.IN_REVIEW and not reviewed:
    found.append(_build_finding(rel, STATE_IN_REVIEW_IDLE, _IDLE_DETAIL))

  # the released gate and the done state must agree both ways
  if _is_true(values, Gate.RELEASED) and state in _UNRELEASED_STATES:
    found.append(_build_finding(rel, STATE_NOT_DONE, f"`spec_released` is true but `spec_state` is `{shown}`"))
  if state == AssetState.DONE and not _is_true(values, Gate.RELEASED):
    found.append(_build_finding(rel, STATE_DONE_UNRELEASED, _UNRELEASED_DETAIL))
  return found


def _find_all_proposal_findings(path: Path, rel: str) -> list[dict[str, str]]:
  """
  Report each asset proposal of an accepted document that its coordinator has not handled.

  Args:
    path: The document to check.
    rel: The document path relative to the scanned root.

  Returns:
    One finding per proposal still owed an action, each under the file it stands in, the document or a part of it;
    empty when there is none.

  Raises:
    OSError: If the document, one of its parts or the folder-note of its folder cannot be read.
  """
  # each finding names the file the proposal stands in, its form, the asset it proposes or points at, and its line
  return [
      _build_finding(( Path(rel).parent / Path(entry[proposal_callouts.DOC]).relative_to(path.parent) ).as_posix(),
                     PROPOSAL_UNMATERIALIZED,
                     f"the accepted document still carries the asset proposal `{entry[proposal_callouts.FORM]}` of "
                     f"`{entry.get(proposal_callouts.SLUG) or entry.get(proposal_callouts.TARGET) or 'no asset'}` "
                     f"at line {entry[proposal_callouts.LINE]}")
      for entry in proposal_callouts.find_all_owed(path)
  ]


def _find_all_folder_findings(path: Path, rel: str) -> list[dict[str, str]]:
  """
  Report a document with a folder of its own name beside it.

  A lone request with such a folder is reported the same way.

  Args:
    path: The document to check.
    rel: The document path relative to the scanned root.

  Returns:
    A single `folder-beside-document` finding, or an empty list when no such folder stands there.

  Raises:
    OSError: When a file cannot be read.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """
  folder = path.with_suffix("")

  # guard: a document inside its folder, and one with no folder of its name, are both in order
  if not folder.is_dir() or not ( doc_folders.needs_folder(path) or doc_paths.is_document(path) ):
    return []

  # guard: a shelf of assets is nobody's material, so one of the two names has to change
  if doc_folders.is_shelf(folder):
    return [ _build_finding(rel, FOLDER_BESIDE_DOCUMENT,
                            f"the folder `{folder.name}/` beside the document holds assets of its own; rename the "
                            f"document or the folder") ]
  return [ _build_finding(rel, FOLDER_BESIDE_DOCUMENT,
                          f"the folder `{folder.name}/` lies beside the document; the document belongs inside it as "
                          f"`{folder.name}/{path.name}`") ]


def _is_true(values: dict, key: str) -> bool:
  """
  Tell whether a frontmatter boolean reads as true.

  Args:
    values: The parsed frontmatter.
    key: The key to read.

  Returns:
    True when the value is the literal `true`, in any case.
  """
  return str(values.get(key, "")).strip().lower() == _TRUE


def _find_all_place_findings(repo: Path, note: Path, rel: str) -> list[dict[str, str]]:
  """
  Find a bug or a change that lies in another folder than the one its marks name.

  Args:
    repo: The settings root of the repository.
    note: The asset's status note.
    rel: The note's path as the finding names it.

  Returns:
    One finding naming the right folder, or none.

  Raises:
    OSError: If the note cannot be read.
    ValueError: If the note is not UTF-8 text, or the settings are needed to judge the asset's type and cannot be
      read.
  """
  # guard: a status note that does not stand for its own folder marks no asset folder
  if note.stem != note.parent.name:
    return []
  here = note.parent.resolve()
  place = asset_settle.find_place(repo, here)
  return [] if place == here else [ _build_finding(rel, ASSET_PLACE_MISMATCH, f"belongs in `{place.parent.name}/`") ]


def _find_all_size_findings(repo: Path, path: Path, rel: str) -> list[dict[str, str]]:
  """
  Collect the findings about the size of one document or part.

  Args:
    repo: The settings root of the repository.
    path: The file to check.
    rel: The file path relative to the scanned root.

  Returns:
    The size above the limit that no waiver covers and the waiver that is not valid, or a single finding that the
    limit cannot be read; empty for a file of a finished asset.

  Raises:
    OSError: If a file cannot be read.
  """

  # Domain(spec.lifecycle):
  # # A large file of a finished asset is left alone
  # A file above the size limit of its document type is reported while its asset is alive, because its next edit will
  # have to shorten or divide it. The documents of a released or cancelled asset are never edited again, so their
  # size is reported to nobody.

  home = doc_paths.home(path)
  note = home / f"{home.name}{_MD}"
  gates = spec_frontmatter.parse(spec_paths.read_text(note))[0] if note.is_file() else {}

  # guard: nobody edits the documents of a finished asset
  if any(str(gates.get(gate, "")).strip().lower() == _TRUE for gate in ( Gate.RELEASED, Gate.SPEC_CANCELLED )):
    return []
  try:
    record = doc_size.measure(repo, path)
  except ValueError as error:
    return [ _build_finding(rel, OVERSIZE_UNKNOWN, f"the size limit cannot be read: {error}") ]

  # the excess first, then what is wrong with the waiver
  found: list[dict[str, str]] = []
  if record.is_over and not record.waived:
    can = "is never" if record.split == spec_doc_types.DocSplit.NONE else "can be"
    found.append(_build_finding(rel, OVERSIZE, f"{record.size} bytes, above the limit of {record.limit}; "
                                               f"a document of this type {can} split into parts"))
  if record.waiver_error is not None:
    found.append(_build_finding(rel, SIZE_WAIVER_INVALID, record.waiver_error))
  return found


def _scan_file(repo: Path, root: Path, path: Path) -> list[dict[str, str]]:
  """
  Collect the findings of one markdown file.

  Gate findings apply when the file's `spec_role` is status, product or catalog. State and place findings apply when
  it is an asset's status note. The folder finding applies to every typed document and every request. Proposal
  findings apply to every document that carries a `spec_doc_type`, size findings to every such document and to every
  part of one. Stage and attachment findings apply only when its
  `spec_doc_type` is declared with `stages: true`.

  Args:
    repo: The settings root of the repository.
    root: The scanned root the finding paths are relative to.
    path: The markdown file to check.

  Returns:
    The findings of the file, empty when it is consistent.

  Raises:
    OSError: If the file, or another file its checks depend on, cannot be read.
    ValueError: If a status note's asset type cannot be judged because the settings cannot be read.
    spec_paths.VaultRootError: If the content root cannot be resolved from the settings.
  """
  text = spec_paths.read_text(path)
  values, _end = spec_frontmatter.parse(text)
  rel = path.relative_to(root).as_posix()
  found: list[dict[str, str]] = []

  # a document and a folder of its name never stand side by side
  found.extend(_find_all_folder_findings(path, rel))

  # a coordination folder-note's launch-checkbox blocks
  if values.get(SpecKey.ROLE) in _NOTE_ROLES:
    found.extend(_find_all_gate_findings(rel, text))

  # an asset status note's state against its documents and gates
  if values.get(SpecKey.ROLE) == SpecValue.ROLE_STATUS:
    found.extend(_find_all_state_findings(repo, path, rel, values))
    found.extend(_find_all_place_findings(repo, path, rel))

  # the document's declared type, and the proposals an authored document still carries
  doc_type = spec_doc_types.doc_type_of(path)
  if doc_type:
    found.extend(_find_all_proposal_findings(path, rel))
  if doc_type or values.get(AttachmentKey.OWNER_DOC):
    found.extend(_find_all_size_findings(repo, path, rel))

  # guard: only a document of a staged type carries a stage to check
  if not doc_type or not _is_staged_type(repo, path.relative_to(repo).as_posix(), doc_type):
    return found

  # the stage and its tag, then an attachment's mirror of its owner
  found.extend(_find_all_stage_findings(rel, text, values))
  if values.get(AttachmentKey.OWNER_DOC):
    found.extend(_find_all_attachment_findings(path, rel, values))
  return found


def scan_spec_tree(root: Path) -> list[dict[str, str]]:
  """
  Check every markdown file under a spec directory.

  Hidden files and directories are skipped. The repository settings root is located from the given directory.
  Files are visited in sorted order, so the findings come in a stable order.

  Guarantees:
    - A lone document and the note of its own folder yield the same stage, attachment and state findings.

  Args:
    root: The spec directory to scan.

  Returns:
    All findings, with paths relative to `root`.
  """

  # Contract:
  # A lone document and the note of its own folder MUST yield the same stage, attachment and state findings.

  root = root.resolve()
  repo = spec_paths.find_settings_root(root).resolve()
  found: list[dict[str, str]] = []

  # every markdown file under the root, hidden entries skipped, in a stable order
  for current, dirs, files in os.walk(root):
    dirs[:] = sorted(name for name in dirs if not name.startswith(_HIDDEN))
    for name in sorted(files):
      # guard: only a markdown file carries frontmatter to check
      if not name.endswith(_MD) or name.startswith(_HIDDEN):
        continue
      found.extend(_scan_file(repo, root, Path(current) / name))
  return found


def main(argv: list[str]) -> int:
  """
  Run the `spec-check` verb.

  Prints one JSON line `{"root": <absolute root>, "findings": [...]}` on standard output. Findings are an ordinary
  outcome and never change the exit code.

  Args:
    argv: The command-line arguments after the verb name.

  Returns:
    Exit code 0 when the check ran, whatever it found; 2 when the directory is missing or the arguments are invalid.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs spec-check")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("dir", type = Path)
  args = parser.parse_args(argv)
  root = args.dir.resolve()

  # guard: a check needs a directory to walk
  if not root.is_dir():
    sys.stderr.write(f"spec-check: not a directory: {root}\n")
    return _EXIT_USAGE

  # one JSON line carries the root and every finding
  print(json.dumps({ "root": str(root), "findings": scan_spec_tree(root) }, ensure_ascii = False))
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
