"""
Where a spec document lies: the one lookup of a document that is a lone file or the note of its own folder.

A document without extra files is one file, `<folder>/<name>.md`. A document with extra files is a folder,
`<folder>/<name>/`, whose note `<name>.md` is the document and which holds every extra file. A document is told
apart from an asset's own note by its `spec_doc_type` key.
"""
from __future__ import annotations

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
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import AttachmentKey, LEVEL_ROLES, Section, SpecKey, SpecValue  # noqa: E402


# The frontmatter key naming a document's type; a note without it is an asset's, a product's or a group's own.
DOC_TYPE_KEY = "spec_doc_type"

# The file that keeps the history of a document split into parts, and the tag its one section stands under.
HISTORY_FILE = "history.md"
HISTORY_TAG = "#protected/review/history"

# The heading of the section a running review logs its rounds in, the last one of a document under review.
REVIEW_LOG = "# Review log"

_MD_SUFFIX = ".md"

# The roles of a note that stands for its whole folder; a type left on such a note makes it no document.
_NOTE_ROLES = frozenset({ SpecValue.ROLE_STATUS, *LEVEL_ROLES })


def is_document(path: Path) -> bool:
  """
  Tell whether a file is a typed spec document.

  Guarantees:
    - An asset's or a level's own note is never a typed spec document, even when a type is left on it.

  Args:
    path: The file to judge.

  Returns:
    True for an existing markdown file whose frontmatter carries a non-empty `spec_doc_type`; False for every other
    path, a file that is not UTF-8 text included, and for an asset's or a level's own note with a type left on it.

  Raises:
    OSError: When a file cannot be read.
  """

  # Contract:
  # An asset's or a level's own note is NEVER a typed spec document, even when a type is left on it.

  # guard: only an existing markdown file carries the key
  if path.suffix != _MD_SUFFIX or not path.is_file():
    return False
  try:
    values = spec_frontmatter.parse(spec_paths.read_text(path))[0]
  except UnicodeDecodeError:
    return False
  return bool(values.get(DOC_TYPE_KEY, "").strip()) and values.get(SpecKey.ROLE, "").strip() not in _NOTE_ROLES


def is_folder_form(doc: Path) -> bool:
  """
  Tell whether a document is the note of its own folder.

  Args:
    doc: The document's path.

  Returns:
    True when the file is a typed spec document, or a part of one, named after the folder it lies in; False for an
    asset's own note, for a document that is a lone file, and for a missing file.

  Raises:
    OSError: When a file cannot be read.
  """
  return doc.stem == doc.parent.name and doc.suffix == _MD_SUFFIX and is_document_folder(doc.parent)


def is_document_folder(folder: Path) -> bool:
  """
  Tell whether a folder belongs to one document rather than to an asset, a product or a group.

  Args:
    folder: The folder to judge.

  Returns:
    True when the folder's own note is a typed spec document or a part of one, which names its owner.

  Raises:
    OSError: When a file cannot be read.
  """
  note = folder / f"{folder.name}{_MD_SUFFIX}"
  return is_document(note) or ( note.is_file() and bool(read_owner(note)) )


def is_history_file(path: Path) -> bool:
  """
  Tell whether a file keeps a document's history apart from the document.

  Guarantees:
    - Never True for a file of that name the operator wrote for something else.

  Args:
    path: The file to judge.

  Returns:
    True for an existing `history.md` that opens with the review plugin's history section and nothing above it.

  Raises:
    OSError: When the file cannot be read.
  """

  # Domain(spec.notes):
  # # A document's history in a file of its own
  # A document split into parts keeps the record of what its reviews turned down or took out in a separate file
  # beside its main one, a single record for all the parts. That file is not a document: it has no type, no stage and
  # no owner, is never reviewed, is not handed to an expert as material, and is not listed among the attachments. A
  # file that merely has the same name, such as one an operator attached to a request, stays what it is.

  # Contract:
  # The answer is NEVER True for a file of that name the operator wrote for something else: the section's own tag
  # decides, not the name alone.

  # guard: only a file of that one name can be it
  if path.name != HISTORY_FILE or not path.is_file():
    return False
  try:
    lines = [ line.strip() for line in spec_paths.read_text(path).splitlines() if line.strip() ]
  except UnicodeDecodeError:
    return False
  return lines[:2] == [ Section.HISTORY, HISTORY_TAG ]


def history_place(doc: Path) -> Path:
  """
  Name the file a line of a document's history goes to.

  Args:
    doc: The document.

  Returns:
    `history.md` beside the document when the document is split into parts or already keeps its history there; the
    document itself otherwise.

  Raises:
    OSError: When the folder of the document or a file in it cannot be read.
  """
  # guard: only a document with a folder of its own keeps files beside it
  if not is_folder_form(doc):
    return doc
  place = doc.with_name(HISTORY_FILE)
  is_split = any(read_owner(path) == doc.name for path in list_documents(doc.parent) if path != doc)
  return place if is_split or is_history_file(place) else doc


def folder_path(folder: Path, name: str) -> Path:
  """
  Name the place a document takes as the note of its own folder.

  Args:
    folder: The asset, product or release folder that holds the document.
    name: The document's filename.

  Returns:
    The path inside the document's folder, whether or not it exists.
  """
  return folder / Path(name).stem / name


def locate(folder: Path, name: str) -> Path:
  """
  Find a document of a folder by its filename, in whichever form it has.

  Guarantees:
    - The note of the document's own folder is answered when it exists as a typed document; otherwise the path of the
      lone file, whether or not it exists, so a caller may create the document there.
    - An asset's folder of the same name is never taken for the document.
    - Every caller that asks here for the same name in the same folder finds the same file.

  Args:
    folder: The asset, product or release folder that holds the document.
    name: The document's filename.

  Returns:
    The document's path.

  Raises:
    OSError: When a file cannot be read.
  """

  # Domain(spec.links):
  # # A document is a file or a folder with its note
  # A document that needs no other file is one file among its asset's documents. A document that has further files, a
  # mockup, a picture or a markdown attachment, is a folder named after the document: the document is that folder's
  # note, and every further file lies inside. A folder of files never stands beside a document of the same name. The
  # rule holds for every document of the catalog, the main document of an asset included. A document that has become
  # a folder stays one, even when nothing but its text is left. Such a folder is never an asset: only the note of a
  # document names a document type, and everything inside belongs to the asset that holds the document. A document is
  # addressed by its name alone, and both forms answer to it.

  # Contract:
  # The note of the document's own folder is answered when it exists as a typed document; otherwise the path of the
  # lone file, whether or not it exists. An asset's folder of the same name is never taken for the document. Every
  # caller that composes a document's path from its name MUST ask here, so all of them find the same file.

  inside = folder_path(folder, name)
  return inside if is_document(inside) else folder / name


def new_path(folder: Path, name: str) -> Path:
  """
  Name the path a document is created or rewritten at.

  Guarantees:
    - A new document never takes a lone path beside a folder of its name that has no note; it takes that folder's
      note.

  Args:
    folder: The asset, product or release folder that holds the document.
    name: The document's filename.

  Returns:
    The document's own path when it exists; for a new document, the note of the folder of its name when that folder
    already lies there without a note, so the folder never stands beside the document; otherwise the lone file.

  Raises:
    OSError: When a file cannot be read.
  """

  # Contract:
  # A new document NEVER takes a lone path beside a folder of its name that has no note; it takes that folder's
  # note.

  found = locate(folder, name)
  inside = folder_path(folder, name)
  return inside if not found.exists() and inside.parent.is_dir() and not inside.exists() else found


def home(path: Path) -> Path:
  """
  Find the asset, product or release folder a file of the catalog belongs to.

  Guarantees:
    - A document's own folder, and every folder inside it, is never answered.

  Args:
    path: A document in either form, or any file of a document's folder, at any depth. A document's path need not
      exist.

  Returns:
    The folder that holds the document; for any other file, the folder the file lies in.

  Raises:
    OSError: When a file cannot be read.
  """

  # Contract:
  # The answer is the folder of the asset, product or release that holds the document, never the document's own
  # folder nor one inside it. A caller that reads the owner of a document from the folder it lies in MUST ask here.

  # a document that is not on disk, deleted or not written yet, is placed by its path: the folder of its own name
  # under a folder with a note
  above = path.parent.parent
  if path.stem == path.parent.name and not path.exists() and ( above / f"{above.name}{_MD_SUFFIX}" ).is_file():
    return above

  # everything inside a document's folder is that document's material, so the outermost such folder decides
  outermost = next(( folder for folder in reversed(path.parents) if is_document_folder(folder) ), None)
  return path.parent if outermost is None else outermost.parent


def list_documents(folder: Path) -> list[Path]:
  """
  List the markdown files of an asset, product or release folder, those in its documents' own folders included.

  Guarantees:
    - The files of a nested asset, of a folder without a note, and the separate history file of a document are never
      listed.

  Args:
    folder: The folder to list.

  Returns:
    The markdown files of the folder itself and of its documents' own folders, sorted; empty when the
    folder does not exist.

  Raises:
    OSError: When a file cannot be read.
  """

  # Contract:
  # The files of a nested asset, of a folder without a note, and the separate history file of a document are NEVER
  # listed.

  # guard: a folder that does not exist holds nothing
  if not folder.is_dir():
    return []

  # a nested asset and a folder without a note are not this folder's documents
  found: list[Path] = []
  for entry in folder.iterdir():
    if entry.is_dir():
      if is_document_folder(entry):
        found.extend(child for child in list_documents(entry) if child.is_file())
    elif entry.suffix == _MD_SUFFIX and not is_history_file(entry):
      found.append(entry)
  return sorted(found)


def current(path: Path) -> Path:
  """
  Follow a document's recorded path to where the document lies now.

  Args:
    path: The path as a job, a queue item or a record names it.

  Returns:
    The note of the document's folder when nothing lies at the recorded path and that note is a typed document;
    otherwise the path as given.

  Raises:
    OSError: When a file cannot be read.
  """
  return path if path.exists() else locate(path.parent, path.name)


def read_owner(path: Path) -> str:
  """
  Read the name of the document a markdown file is attached to.

  Args:
    path: The markdown file.

  Returns:
    The owner's file name; empty for a file that names none and for one that is not UTF-8 text.

  Raises:
    OSError: When the file cannot be read.
  """
  try:
    return spec_frontmatter.parse(spec_paths.read_text(path))[0].get(AttachmentKey.OWNER_DOC, "").strip()
  except UnicodeDecodeError:
    return ""


def find_named(folder: Path, name: str) -> Path:
  """
  Find a markdown file of an asset, product or release folder by its name alone, attachments included.

  Args:
    folder: The folder the file belongs to.
    name: The file's name.

  Returns:
    The document of that name in either form; else the markdown attachment of that name nearest to the folder; else
    the lone path, where no file lies.

  Raises:
    OSError: When a file cannot be read.
  """
  place = locate(folder, name)

  # guard: the folder's own document answers before any attachment
  if place.is_file():
    return place
  return min(( doc for doc in list_documents(folder) if doc.name == name ),
             key = lambda doc: ( len(doc.parts), doc ), default = place)


def find_owner(attachment: Path, owner: str) -> Path:
  """
  Find the document a markdown attachment belongs to.

  Args:
    attachment: The attachment, a lone file or the note of its own folder.
    owner: The owner's file name, as the attachment names it.

  Returns:
    The owner beside the attachment or the note of the folder it lies in; else the document of that name in the
    asset's folder, whether or not a file lies there.

  Raises:
    OSError: When a file cannot be read.
  """
  # an attachment that has its own folder lies one level deeper than its owner's files
  beside = locate(attachment.parent.parent if is_folder_form(attachment) else attachment.parent, owner)
  return beside if beside.is_file() else locate(home(attachment), owner)
