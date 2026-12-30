"""
The parts of a spec catalog document, which are reviewed together with it.

A large document is the note of a folder of its own, and its text lies in part in further markdown files of that
folder. Each such file names its owner in its frontmatter. The review is opened on the note alone; these helpers find
the files that belong to it, the note a file belongs to, and the files the open review changed.
"""
from __future__ import annotations

import sys
import unicodedata
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import Final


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
import review_spec_doc as _spec_doc  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from keys import ReviewKey  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_MD_SUFFIX = ".md"
# The value of `review_part` on a part the open review changed.
CHANGED = "changed"
# The Unicode form names are compared in: a file system may spell a letter with its mark as two characters, git as
# one.
_NAME_FORM: Final = "NFC"


def fold_name(name: str) -> str:
  """
  Spell a file's name or path the way names are compared.

  Args:
    name: The name or the path.

  Returns:
    The same text in one Unicode form.
  """
  return unicodedata.normalize(_NAME_FORM, name)


def _list_owned(owner: Path) -> list[Path]:
  """
  List the files that name a folder's note as their owner.

  Args:
    owner: The note of its own folder.

  Returns:
    The markdown files beside the note, and the notes of the folders beside it, that name it and carry no document
    type.

  Raises:
    OSError: When the folder cannot be listed.
  """
  # guard: only the note of its own folder keeps files of its own
  if owner.stem != owner.parent.name or not owner.parent.is_dir():
    return []
  places = [ _spec_doc.folder_path(owner.parent / f"{entry.name}{_MD_SUFFIX}") if entry.is_dir() else entry
             for entry in owner.parent.iterdir() if not entry.is_symlink() ]
  return [ place for place in places if place != owner and not _spec_doc.is_typed_document(place)
           and fold_name(_spec_doc.read_owner(place)) == fold_name(owner.name) ]


def list_parts(note: Path) -> list[Path]:
  """
  List every part of a document, the parts of its parts included.

  Guarantees:
    - Only a file that names its owner and has no document type is listed, so the history file and the attachments
      never are.
    - A part moved to the document's archive is never listed again.

  Args:
    note: The document.

  Returns:
    The parts, sorted; empty for a document that has none.

  Raises:
    OSError: When a folder of the document cannot be listed.
  """

  # Contract:
  # A file is a part only when it names its owner and carries no `spec_doc_type`: the history file, an attachment,
  # which carries both, and every file that names no owner are NEVER listed.

  # Contract:
  # A part moved to the document's archive is NEVER listed again, although it still names its owner.

  # Domain(review.markup):
  # # What a part of a document is
  # A large document is the note of a folder of its own, and part of its text lies in further markdown files of that
  # folder. Such a file is a part when it names the note as its owner and has no document type of its own. So the
  # history file, the attachments and the files that name nobody are never parts. A part may be the note of a folder
  # with parts of its own, and all of them belong to the one document at the top. A document with its own type is
  # reviewed on its own, even when it names an owner, and owners that only name each other lead to no document. A
  # part moved to the archive stops being a part, although it still names its owner.

  found = [ note ]

  # each part may be the note of a folder with parts of its own
  for owner in found:
    found.extend(part for part in _list_owned(owner) if part not in found)
  return sorted(found[1:])


def find_note(part: Path) -> Path | None:
  """
  Find the document a part belongs to.

  Guarantees:
    - A typed document answers None even when it names an owner.

  Args:
    part: The file.

  Returns:
    The typed document the file belongs to, through the parts between them; None for a typed document itself, for a
    file that names no owner, and when the owners named lead to no document.
  """

  # Contract:
  # A typed document of the catalog answers None even when it names an owner: it is reviewed on its own.

  seen: set[Path] = set()
  place = part

  # each step climbs to the named owner; owners that name each other in a circle lead nowhere
  while place not in seen and not _spec_doc.is_typed_document(place):
    seen.add(place)
    name = _spec_doc.read_owner(place)

    # guard: a file nobody owns is no part
    if not name or Path(name).name != name:
      return None

    # a part with a folder of its own lies one level below its owner
    folder = place.parent.parent if place.stem == place.parent.name else place.parent
    place = folder / name
    if not place.is_file():
      return None
  return None if place == part or place in seen else place


def list_changed(note: Path) -> list[Path]:
  """
  List the parts the open review changed.

  Args:
    note: The document under review.

  Returns:
    The parts that carry the mark, sorted.

  Raises:
    OSError: When a folder of the document cannot be listed.
  """
  return [ part for part in list_parts(note) if _spec_doc.read_key(part, ReviewKey.PART) == CHANGED ]


def mark_changed(text: str) -> str:
  """
  Mark a part's text as changed in the open review.

  Guarantees:
    - The mark is the unquoted frontmatter line `review_part: changed`, which the icon callback and the spec catalog
      share.

  Args:
    text: The part's text with LF line endings.

  Returns:
    The text with the mark in its frontmatter.
  """

  # Contract:
  # The mark is the frontmatter line `review_part: changed`, unquoted: the icon callback matches that exact line, and
  # the spec catalog writes the same one.

  # Domain(review.lifecycle):
  # # A changed part is marked until the review ends
  # One review covers a split document, and it remembers in each part whether this review changed it. The mark tells
  # the changed parts from the untouched ones: whoever judges the result reads the changed parts, and the operator
  # sees them as changed. The mark belongs to the running cycle and is taken off every part when the review ends,
  # whether the document is approved or sent back.

  return _fm.set_field(text, ReviewKey.PART, CHANGED)


def unmark_parts(note: Path) -> None:
  """
  Take the mark of a changed part off every part of a document whose review ends.

  Notes:
    - Rewrites the marked parts and commits nothing.

  Args:
    note: The document.

  Raises:
    OSError: When a part cannot be read or written.
  """
  for part in list_changed(note):
    lf_text, ending = _atomic_io.to_lf(_atomic_io.read_text(part))
    _atomic_io.write_text_atomic(part, _atomic_io.restore_ending(_fm.unset_field(lf_text, ReviewKey.PART), ending))
