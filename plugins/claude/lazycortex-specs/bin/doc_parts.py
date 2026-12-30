"""
The parts of a spec document that is split into several files.

A split document is the note of its own folder, and each part is a markdown file of that folder that names its owner. A
part may itself be the note of a folder with parts of its own.
"""
from __future__ import annotations

import os
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import Final

  from collections.abc import Sequence


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import catalog_move  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import AttachmentKey  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_FENCE = "---"
# The mark the review keeps on a part it changed; the review plugin owns the word.
_CHANGE_KEY = "review_part"
_CHANGED = "changed"
# The folder a document keeps its archived parts in, and the section of its note that lists its parts.
ARCHIVE_DIR = "archive"
_MD_SUFFIX = ".md"
_PARTS_HEADING = "# Parts"
_H1_PREFIX = "# "

# A link's target, spelled the markdown way or as a wikilink, without its anchor.
_TARGET_RE = re.compile(r"\]\(<?(?P<path>[^()<>#\n]+)|\[\[(?P<wiki>[^\[\]|#\\\n]+)")

# Why an unlisted part stays where it lies.
REASON_TAKEN = "a file already lies at its place in the archive"

# The form names are compared in: a file system may spell a letter with its mark as two characters, git as one.
_NAME_FORM: Final = "NFC"


def fold_name(name: str) -> str:
  """
  Spell a file's name the way names are compared.

  Args:
    name: The name.

  Returns:
    The name in one Unicode form and in lower case.
  """
  return unicodedata.normalize(_NAME_FORM, name).casefold()


def list_parts(note: Path) -> list[Path]:
  """
  List every part of a document, the parts of its parts included.

  Guarantees:
    - Only a file that names its owner and has no document type is listed, so the history file and the attachments
      never are.
    - A part moved to the archive is never listed again.

  Args:
    note: The document.

  Returns:
    The parts, sorted; empty for a document that has none.

  Raises:
    OSError: When a file of the document's folder cannot be read.
  """

  # Domain(spec.links):
  # # What a part of a document is
  # A document divided into parts is the note of its own folder. A part is a markdown file of that folder that names
  # the file it belongs to and has no document type. A part may be the note of a folder with parts of its own, and
  # all of them belong to the one document. The history file, an attachment and an archived file are not parts. The
  # list of parts in a note gives the order in which its parts are read, and a part that no list names comes after
  # them.

  # Contract:
  # A file is a part only when it names its owner and carries no `spec_doc_type`: the history file, an attachment,
  # which carries both, and every file of the folder that names no owner are NEVER listed.

  # Contract:
  # A part moved to the archive is NEVER listed again, although it still names its owner.

  # guard: only the note of its own folder has parts
  if not doc_paths.is_folder_form(note):
    return []
  owners = { path: doc_paths.find_owner(path, name) for path in doc_paths.list_documents(doc_paths.home(note))
             if note.parent in path.parents and path != note and (name := doc_paths.read_owner(path))
             and not doc_paths.is_document(path) }

  # the document's own parts first, then theirs, each once
  found = [ note ]
  for owner in found:
    found.extend(path for path, named in owners.items() if _is_same(named, owner) and path not in found)
  return sorted(found[1:])


def _is_same(path: Path, other: Path) -> bool:
  """
  Tell whether two paths name one file, whatever Unicode form each is spelled in.

  Args:
    path: The one path.
    other: The other path.

  Returns:
    True when they do.
  """
  return path == other or \
      unicodedata.normalize(_NAME_FORM, str(path)) == unicodedata.normalize(_NAME_FORM, str(other))


def list_split(folder: Path) -> list[Path]:
  """
  List the documents of an asset, product or release folder that are split into parts.

  Guarantees:
    - A part that has parts of its own is never answered; every note here is a whole document.

  Args:
    folder: The folder.

  Returns:
    The notes of those documents, sorted; a part with parts of its own is not among them.

  Raises:
    OSError: When a file cannot be read.
  """

  # Contract:
  # A part that has parts of its own is NEVER answered: every note here is a whole document, which callers hand over
  # as text.

  return [ doc for doc in doc_paths.list_documents(folder)
           if doc_paths.is_folder_form(doc) and not doc_paths.read_owner(doc) and list_parts(doc) ]


def read_listed(text: str) -> list[str] | None:
  """
  Read which parts a document's list of parts names.

  Guarantees:
    - None, for a document without a list of parts, stays distinct from an empty list, which names nothing.

  Args:
    text: The text of the document, or of a part with parts of its own.

  Returns:
    The bare names the list links to, in its order, spelled as `fold_name` does; None when the document has no
    list of parts.
  """

  # Contract:
  # None means the document has no list of parts, and an empty list means its list names nothing. A caller MUST keep
  # the two apart, since only the second takes parts out of the document.

  lines = spec_frontmatter.split_lines(text[spec_frontmatter.parse(text)[1]:])
  fenced = spec_frontmatter.fenced_lines(lines)
  names: list[str] | None = None
  is_inside = False

  # the section runs from its heading to the next heading of its level
  for line, is_fenced in zip(lines, fenced, strict = True):
    if is_fenced:
      continue
    if line.startswith(_H1_PREFIX):
      is_inside = line.strip() == _PARTS_HEADING
      names = (names or []) if is_inside else names
    elif is_inside and names is not None:
      names += [ fold_name(Path(unquote(match["path"] or match["wiki"]).strip()).name.removesuffix(_MD_SUFFIX))
                 for match in _TARGET_RE.finditer(line) ]
  return names


def find_returned(note: Path, text: str, names: Sequence[str]) -> dict[str, str]:
  """
  Find which of the files a writer returned with a document are its parts, and where they lie.

  Guarantees:
    - A name alone never picks between two parts that bear it.

  Args:
    note: The document as it stands.
    text: The document's returned text.
    names: The names of the files returned with it.

  Returns:
    The name of each part mapped to its place relative to the document's folder; a part the returned list names and
    that has no file yet takes the place beside the note.

  Raises:
    ValueError: When a name fits two parts of the document.
    OSError: When a file cannot be read.
  """

  # Domain(spec.lifecycle):
  # # Which returned files are parts
  # An author returns the note together with the parts it wrote. A returned file is a part when it bears the name of
  # a part the document already has, or when the returned list of parts names it. In the second case the part is
  # created beside the note. A name that two parts bear is never guessed, and the return is refused.

  # Contract:
  # A returned name that fits two parts raises `ValueError`: a name alone NEVER picks one of them.

  parts = list_parts(note)
  listed = read_listed(text) or []
  places: dict[str, str] = {}
  for name in names:
    found = [ part for part in parts if fold_name(part.name) == fold_name(name) ]

    # guard: the name alone does not say which of the two is meant
    if len(found) > 1:
      raise ValueError(f"the document has more than one part named {name!r}")
    if found:
      places[name] = found[0].relative_to(note.parent).as_posix()
    elif name.endswith(_MD_SUFFIX) and fold_name(name.removesuffix(_MD_SUFFIX)) in listed:
      places[name] = name
  return places


def list_in_order(note: Path) -> list[Path]:
  """
  List the parts of a document in the order its list of parts names them.

  Guarantees:
    - Every part of the document stands in the answer exactly once, a part no list names included.
    - The parts a list names stand in that list's order, each followed at once by the parts of its own list; the
      parts no list names come after all of them.

  Args:
    note: The document.

  Returns:
    The listed parts, each followed by the parts of its own list, then the parts no list names.

  Raises:
    OSError: When a file cannot be read.
    ValueError: When the document is not UTF-8 text.
  """

  # Contract:
  # Every part of the document stands in the answer exactly once, a part no list names included, so a caller that
  # walks the answer misses none.

  # Contract:
  # The parts a list names stand in that list's order, each followed at once by the parts of its own list, and the
  # parts no list names come after all of them.

  parts = list_parts(note)
  listed: list[Path] = []

  # a list names its parts in order, and a part with a list of its own is followed by them
  def _take(owner: Path) -> None:
    for name in read_listed(spec_paths.read_text(owner)) or []:
      part = next(( path for path in parts if fold_name(path.stem) == name and path not in listed ), None)
      if part is not None:
        listed.append(part)
        _take(part)
  _take(note)
  return [ *listed, *( part for part in parts if part not in listed ) ]


def mark_changed(text: str) -> str:
  """
  Mark a part as changed, so the review of its document shows it.

  Guarantees:
    - The mark is the unquoted frontmatter line `review_part: changed`, which the review plugin reads.

  Args:
    text: The part's text, frontmatter included.

  Returns:
    The text with the mark.
  """

  # Contract:
  # The mark is the frontmatter line `review_part: changed`, unquoted: the review plugin reads that exact line to
  # show the part as changed.

  return spec_frontmatter.set_scalar(text, _CHANGE_KEY, _CHANGED)


def compose(note: Path, part: Path, returned: str) -> str:
  """
  Build the text a returned part lands as.

  Guarantees:
    - An existing part keeps its own frontmatter; the returned frontmatter is discarded.
    - A new part names the document as its owner.
    - The composed text always carries the changed mark.

  Args:
    note: The document the part belongs to.
    part: The part, whether or not a file lies there.
    returned: The text the writer returned for it.

  Returns:
    The returned body under the part's own frontmatter, or under the owner's name for a new part, marked as changed
    for the review that opens next.

  Raises:
    OSError: When the part cannot be read.
    ValueError: When the part is not UTF-8 text.
  """

  # Domain(spec.lifecycle):
  # # A writer changes the text of a part, never its header
  # The header of a part, which says whom it belongs to and what stage it has, is kept by the catalog. An existing
  # part keeps its header whatever the author returned, and a new part is given only the name of its owner. A
  # returned part is marked as changed, so the review of its document shows it.

  # Contract:
  # An existing part keeps its own frontmatter: whatever frontmatter the writer returned for it is discarded, so a
  # landing never changes its owner or its stage.

  # Contract:
  # A new part names the document as its owner, so it is listed as a part of that document.

  # Contract:
  # The composed text ALWAYS carries the changed mark, also when its body is the one the part held, so the review
  # that opens next shows the part.

  held = spec_paths.read_text(part) if part.is_file() else ""
  end = spec_frontmatter.parse(held)[1]
  head = held[:end] if end else (
      f"{_FENCE}\n{AttachmentKey.OWNER_DOC}: {spec_frontmatter.yaml_scalar(note.name)}\n{_FENCE}\n")
  return spec_frontmatter.set_scalar(head, _CHANGE_KEY, _CHANGED) + returned[spec_frontmatter.parse(returned)[1]:]


def list_dropped(note: Path) -> list[Path]:
  """
  List the parts a document no longer names in its list of parts.

  Guarantees:
    - A part that lies in the folder of another dropped part is never named beside it.
    - A file without a list of parts drops none of its own parts, and a list speaks only for the parts that name its
      file.

  Args:
    note: The document.

  Returns:
    The parts, sorted, without those that lie in the folder of another one of them; empty for a document without a
    list of parts.

  Raises:
    OSError: When a file cannot be read.
  """

  # Contract:
  # A part that lies in the folder of another dropped part is NEVER named beside it, because it moves with that
  # folder.

  # Contract:
  # A file without a list of parts drops NONE of its own parts, and a list speaks only for the parts that name its
  # file.

  parts = list_parts(note)
  owners = { part: doc_paths.find_owner(part, doc_paths.read_owner(part)) for part in parts }
  dropped: list[Path] = []

  # each file with a list decides about its own parts alone
  for owner in ( note, *parts ):
    own = [ part for part, named in owners.items() if _is_same(named, owner) ]
    if own and (listed := read_listed(spec_paths.read_text(owner))) is not None:
      dropped.extend(part for part in own if fold_name(part.stem) not in listed)

  # a part moves with everything in its folder, so what lies in the folder of another dropped part is not named
  notes = { part.parent: part for part in dropped if doc_paths.is_folder_form(part) }
  return sorted(part for part in dropped
                if not any(folder in part.parents and part != owner for folder, owner in notes.items()))


# ----------------------------------------------------------------------------------------
class PartArchive(catalog_move.CatalogMove):
  """
  Mover of a document's dropped parts into the archive in the document's folder.
  """

  def plan(self, note: Path, part: Path) -> str | None:
    """
    Queue the move of one part, with everything in its own folder.

    Guarantees:
      - Nothing in the archive is ever overwritten.

    Args:
      note: The document the part belonged to.
      part: The part.

    Returns:
      Why the part stays where it lies; None when its move is queued.

    Raises:
      OSError: When a file cannot be read.
    """

    # Contract:
    # Nothing in the archive is EVER overwritten: a part whose place is taken stays where it lies, and the reason is
    # answered.

    archive = note.parent / ARCHIVE_DIR
    folder = ( part.parent, archive / part.stem ) if doc_paths.is_folder_form(part) else None
    target = archive / part.name if folder is None else folder[1]

    # guard: nothing in the archive is ever overwritten
    if target.exists() or target.is_symlink():
      return REASON_TAKEN
    self._plans.append(catalog_move.Relocation(
        source = part, note = target if folder is None else target / part.name, folder = folder))
    return None

  def archive(self) -> list[Path]:
    """
    Move the queued parts, every link to them following.

    Returns:
      The path of every file moved or rewritten, before and after the move.

    Raises:
      OSError: When a file cannot be read, written or moved; everything already done is taken back first.
    """
    sources = [ path for plan in self._plans for path in (
        [ plan.source ] if plan.folder is None
        else [ Path(base) / name for base, _folders, names in os.walk(plan.folder[0]) for name in sorted(names) ]) ]
    targets = [ self.map_path(path) for path in sources ]
    return list(dict.fromkeys([ *sources, *targets, *self.run() ]))


def archive_dropped(note: Path) -> tuple[list[Path], list[Path], list[tuple[Path, str]]]:
  """
  Move the parts a document no longer names into its archive.

  Guarantees:
    - The written paths name every file moved or rewritten, at its old and its new place.

  Args:
    note: The document.

  Returns:
    The parts moved, at their old paths; every path written; and the parts that stay, each with the reason.

  Raises:
    OSError: When a file cannot be read, written or moved; everything already done is taken back first.
    spec_paths.VaultRootError: When a part was dropped and the content root cannot be resolved from the settings.
  """

  # Contract:
  # The written paths name every file moved or rewritten, at its old and its new place, so a commit of exactly those
  # paths holds the whole move.

  # Domain(spec.lifecycle):
  # # A part taken out of the list goes to the archive
  # The list of parts in a document's note says what the document consists of. A part taken out of the list keeps its
  # place while the document is under review, so the operator still sees it. Once the document is approved, the part
  # moves to the archive in the document's folder with everything in its own folder, and links to it follow. Each
  # list speaks only for the parts of its own file. A file without any list takes nothing out, while an empty list
  # takes every one of its parts out. Nothing in the archive is overwritten, so a part whose place there is taken
  # stays where it lies.

  # guard: nothing was taken out of the list
  dropped = list_dropped(note)
  if not dropped:
    return [], [], []
  mover = PartArchive(note.parent)
  held = [ ( part, reason ) for part in dropped if (reason := mover.plan(note, part)) is not None ]
  if mover.is_empty:
    return [], [], held
  moved = [ source for source, _target in mover.moves() ]
  return moved, mover.archive(), held
