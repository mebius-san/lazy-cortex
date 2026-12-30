"""
The `[!asset-proposal]` callouts of accepted spec documents that still wait for their coordinator.

An expert proposes a new asset with a callout inside its own document, and the coordinator handles the callout once
that document is accepted. This module reads which callouts are owed an action, and never writes a file.
"""
from __future__ import annotations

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
import doc_parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
    LEVEL_ROLES, AttachmentKey, Gate, LevelDoc, ReviewResultValue, SpecKey, Stage, StageKey,
)


# The keys of one owed proposal beside the fields its callout carries
DOC = "doc"
LINE = "line"
FORM = "form"
TICKED = "ticked"
SLUG = "slug"
TARGET = "target"

_CREATE = "create"
_MD = ".md"
_TRUE = "true"
_QUOTE = ">"
_HIDDEN = "."

# A proposal's head line with its form, any callout's head line, a checkbox line with its mark, and a signature line
_HEAD_RE = re.compile(r"^>\s*\[!asset-proposal\][+-]?\s*(\w*)", re.IGNORECASE)
_ANY_HEAD_RE = re.compile(r"^>\s*\[!")
_CHECKBOX_RE = re.compile(r"^[-*]\s+\[([ xX])\]")
_SIGNATURE_RE = re.compile(r"^—\s")
# A field line of the callout; any other text continues the field above it
_FIELD_RE = re.compile(r"^(category|product|slug|path|target|link|description):\s*(.*)$")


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


def _is_accepted(doc: Path, values: dict) -> bool:
  """
  Tell whether a document's proposals may be handled at all.

  Args:
    doc: The document.
    values: Its parsed frontmatter.

  Returns:
    True when the document's review ended accepted and none is active, it is approved or carries no stage, and its
    asset is not cancelled.
  """
  # guard: a document with no accepted verdict, under review, or at any stage but approved
  if (values.get(SpecKey.REVIEW_RESULT) not in ReviewResultValue.ACCEPTED or _is_true(values, SpecKey.REVIEW_ACTIVE)
      or (values.get(StageKey.STAGE) or Stage.APPROVED) != Stage.APPROVED):
    return False

  # a cancelled asset starts no new work
  asset_dir = doc_paths.home(doc)
  note = asset_dir / f"{asset_dir.name}{_MD}"
  return not (note.is_file()
              and _is_true(spec_frontmatter.parse(spec_paths.read_text(note))[0], Gate.SPEC_CANCELLED))


def _parse_callout(lines: list[str]) -> tuple[dict[str, str], list[bool]]:
  """
  Read the fields and the choice lines of one callout.

  Args:
    lines: The callout's lines under its head, each still quoted.

  Returns:
    The fields the callout carries, and for each choice line in order whether it is ticked.
  """
  fields: dict[str, str] = {}
  choices: list[bool] = []
  current = ""
  for line in lines:
    text = line.removeprefix(_QUOTE).strip()

    # a blank line, a signature or a choice line ends the field above it
    box = _CHECKBOX_RE.match(text)
    if box or not text or _SIGNATURE_RE.match(text):
      current = ""
      if box:
        choices.append(box.group(1) != " ")
      continue

    # a field line opens its field, any other text continues the open one
    if field := _FIELD_RE.match(text):
      current = field.group(1)
      fields[current] = field.group(2)
    elif current:
      fields[current] = f"{fields[current]} {text}".strip()
  return fields, choices


def _find_all_waiting(path: Path, text: str) -> list[dict]:
  """
  Find the proposals of one file that wait for an action, whatever the state of its document.

  Args:
    path: The file the text was read from.
    text: The file's text.

  Returns:
    One entry per waiting proposal in file order, in the shape `find_all_owed` returns.
  """
  # each callout outside a fence, read up to the end of its quote or the next callout's head
  lines = spec_frontmatter.split_lines(text)
  fenced = spec_frontmatter.fenced_lines(lines)
  owed: list[dict] = []
  for start, line in enumerate(lines):
    head = None if fenced[start] else _HEAD_RE.match(line)

    # guard: a line that heads no proposal
    if head is None:
      continue

    # the callout's lines, its fields and the numbers of its ticked choice lines
    end = start + 1
    while end < len(lines) and lines[end].startswith(_QUOTE) and not _ANY_HEAD_RE.match(lines[end]):
      end += 1
    fields, choices = _parse_callout(lines[start + 1:end])
    form = head.group(1).lower()
    ticked = [ number for number, is_ticked in enumerate(choices, 1) if is_ticked ]

    # guard: an unanswered choice waits for the operator, and a new defect to fix right away waits for the build
    if choices and ( not ticked or (form == _CREATE and ticked == [ 1 ]) ):
      continue
    owed.append({ DOC: str(path), LINE: start + 1, FORM: form, **fields, **({ TICKED: ticked } if choices else {}) })
  return owed


def find_all_owed(doc: Path) -> list[dict]:
  """
  Find the proposals of one document that its coordinator owes an action.

  Args:
    doc: The markdown document to read.

  Returns:
    One entry per owed proposal, the document's own first and then those of its parts in the order of its list:
    `doc` with the file the callout stands in, `line` in that file, `form`, every field the callout carries, and
    `ticked` with the numbers of the ticked choice lines when the callout has choice lines. Empty when nothing is
    owed, which is always so when the document is not accepted or its asset is cancelled, and for a part itself.

  Raises:
    OSError: If the document, one of its parts or the folder-note of its folder cannot be read.
  """

  # Domain(spec.lifecycle):
  # # When an asset proposal is owed an action
  # An asset proposal is owed an action from its coordinator from the moment its document is accepted until a link
  # replaces the proposal. A document is accepted when its review ended in acceptance, no review is running on it,
  # and it stands approved or is of a type with no stage. It does not matter in which review round the proposal
  # appeared, nor whether the document had been approved before. Any other document, a parked or cancelled one
  # included, owes nothing, and neither does any document of a cancelled asset. A document split into parts is
  # accepted as one, so a proposal standing in a part is owed exactly when the document is accepted.
  # A proposal that offers the operator a choice is owed only once the operator ticks a line. The one exception is a
  # new defect that the operator chose to fix right away, without a bug asset: the next build takes the defect, and
  # the proposal stands until then. Several ticked lines contradict each other, so clearing them is owed.

  # the document as it stands on disk
  text = spec_paths.read_text(doc)
  values = spec_frontmatter.parse(text)[0]

  # guard: a part answers through its document, and nothing is owed on a document that is not accepted
  if values.get(AttachmentKey.OWNER_DOC) or not _is_accepted(doc, values):
    return []

  # the document's own proposals, then those of its parts in reading order
  owed = _find_all_waiting(doc, text)
  for part in doc_parts.list_in_order(doc):
    owed.extend(_find_all_waiting(part, spec_paths.read_text(part)))
  return owed


def find_all_owed_beside(note: Path) -> list[dict]:
  """
  Find the owed proposals of every document a folder-note coordinates.

  Args:
    note: The folder-note, itself never read for proposals.

  Returns:
    The owed proposals in name order of the documents and then document order. A level note coordinates the system
    documents of its folder, any other note the visible documents of its folder that carry a document type.

  Raises:
    OSError: If the note, its folder or one of its documents cannot be read.
  """
  # the documents of the note's own ladder, the ones its coordinator promotes
  role = spec_frontmatter.parse(spec_paths.read_text(note))[0].get(SpecKey.ROLE)
  basenames = LevelDoc.BASENAMES if role in LEVEL_ROLES else None
  return [ entry for doc in doc_paths.list_documents(note.parent)
           if doc != note and not doc.name.startswith(_HIDDEN) and spec_doc_types.is_ladder_document(doc, basenames)
           for entry in find_all_owed(doc) ]
