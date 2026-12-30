"""
Where a spec catalog document lies: a lone file, or the note of a folder of its own.

A document that carries further files is a folder named after it, and the document is that folder's note. These
helpers tell such a folder from an asset's, find the folder a document belongs to, and follow a path recorded while
the document was still a lone file.
"""
from __future__ import annotations

import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Collection


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from errors import ParseError  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The spec catalog's frontmatter keys: a document's type, which an asset's own note never carries, and a note's role.
# waiver: the catalog's own frontmatter vocabulary, owned by lazycortex-specs
_DOC_TYPE_KEY = "spec_doc_type"
_ROLE_KEY = "spec_role"
_OWNER_DOC_KEY = "spec_owner_doc"
_REQUEST_ROLE = "request"
# waiver: the roles of an asset's own note and of a level's, owned by lazycortex-specs
_NOTE_ROLES = ( "status", "product", "catalog" )

_MD_SUFFIX = ".md"


def _read_meta(path: Path) -> dict:
  """
  Read a markdown file's frontmatter.

  Args:
    path: The file.

  Returns:
    The parsed frontmatter; empty for a missing file, a file that is not markdown, and one that cannot be read.
  """
  # guard: only an existing markdown file carries frontmatter
  if path.suffix.lower() != _MD_SUFFIX or not path.is_file():
    return {}

  # a neighbour that cannot be read is simply not a document of the catalog
  try:
    return _fm.parse(path.read_text(encoding = "utf-8"))[0]
  except (OSError, UnicodeDecodeError, ParseError):
    return {}


def _is_typed(meta: dict) -> bool:
  """
  Tell whether a frontmatter is a typed document's.

  Args:
    meta: The parsed frontmatter.

  Returns:
    True when it carries a non-empty type and its role is not that of an asset's or a level's own note.
  """
  return bool(str(meta.get(_DOC_TYPE_KEY) or "").strip()) and meta.get(_ROLE_KEY) not in _NOTE_ROLES


def is_typed_document(path: Path) -> bool:
  """
  Tell whether a file is a typed document of a spec catalog.

  Args:
    path: The file to judge.

  Returns:
    True when the file exists, is markdown and its `spec_doc_type` is not empty; False for an asset's own note and
    for a file that cannot be read.
  """
  return _is_typed(_read_meta(path))


def read_key(path: Path, key: str) -> str:
  """
  Read one frontmatter key of a markdown file.

  Args:
    path: The file.
    key: The key.

  Returns:
    The value without surrounding blanks; empty when the key or the file is missing or cannot be read.
  """
  return str(_read_meta(path).get(key) or "").strip()


def read_owner(path: Path) -> str:
  """
  Read which document a markdown file belongs to.

  Args:
    path: The file.

  Returns:
    The owner's file name; empty for a file that belongs to no document.
  """
  return read_key(path, _OWNER_DOC_KEY)


def name_owner(text: str, owner: str, *, known: Collection[str] = ()) -> str:
  """
  Name the owner in a new part's text unless it names one that may own it.

  Args:
    text: The text.
    owner: The owner's file name.
    known: The names of the other files that may own the part.

  Returns:
    The text with the owner in its frontmatter, or with the one of `known` it already names.
  """
  named = str(_fm.parse(text)[0].get(_OWNER_DOC_KEY) or "").strip()
  return text if named in ( owner, *known ) else _fm.set_field(text, _OWNER_DOC_KEY, owner)


def folder_path(doc: Path) -> Path:
  """
  Name the place a lone document takes as the note of its own folder.

  Args:
    doc: The document as a lone file.

  Returns:
    The path inside the folder of the document's name, whether or not it exists.
  """
  return doc.with_suffix("") / doc.name


def locate(folder: Path, name: str) -> Path:
  """
  Name where a document of an asset, product or release folder lies.

  Args:
    folder: The folder that holds the document.
    name: The document's file name.

  Returns:
    The note of the document's own folder when that is a typed document, else the lone path, whether or not a file
    lies there.
  """
  inside = folder_path(folder / name)
  return inside if is_typed_document(inside) else folder / name


def find_home(doc: Path) -> Path:
  """
  Find the asset, product or release folder a document belongs to.

  Guarantees:
    - The document's own folder, and any folder inside it, is never answered.

  Args:
    doc: A document in either form, or a file of a document's folder; a document's path lies on disk.

  Returns:
    The folder that holds the document; for any other file, the folder the file lies in.
  """

  # Contract:
  # The answer is the folder that holds the document, NEVER the document's own folder nor one inside it. A caller
  # that reads an asset or a product from the folder a document lies in MUST ask here.

  # a document that is not on disk is placed by its path: the folder of its own name under a folder with a note
  above = doc.parent.parent
  if doc.stem == doc.parent.name and not doc.exists() and ( above / f"{above.name}{_MD_SUFFIX}" ).is_file():
    return above

  # everything inside a document's folder is that document's material, so the outermost such folder decides
  outermost = next(
      ( folder for folder in reversed(doc.parents) if is_typed_document(folder / f"{folder.name}{_MD_SUFFIX}") ),
      None,
  )
  return doc.parent if outermost is None else outermost.parent


def follow(doc: Path) -> Path:
  """
  Follow a document's recorded path to where the document lies now.

  Args:
    doc: The path as a job or a marker names it.

  Returns:
    The path as given while the file lies there; else the note of the document's own folder when that is a typed
    document or a request; else the markdown attachment of that name in its owner's folder beside the path, when
    exactly one lies there; otherwise the path as given.
  """
  # guard: a document that lies where it was recorded has not moved
  if doc.exists():
    return doc

  # an asset's own note in a folder of that name is another document, so the note's own keys decide
  inside = folder_path(doc)
  meta = _read_meta(inside)

  # guard: the document took its own folder, or there is no folder to look in
  if _is_typed(meta) or meta.get(_ROLE_KEY) == _REQUEST_ROLE:
    return inside
  if not doc.parent.is_dir():
    return doc

  # a markdown attachment may have moved into its owner's folder since; two of one name leave it open which is meant
  found = [ place for folder in sorted(doc.parent.iterdir())
            if folder.is_dir() and is_typed_document(folder / f"{folder.name}{_MD_SUFFIX}")
            and _read_meta(place := locate(folder, doc.name)).get(_OWNER_DOC_KEY) == f"{folder.name}{_MD_SUFFIX}" ]
  return found[0] if len(found) == 1 else doc


def has_parts(doc: Path) -> bool:
  """
  Tell whether a document is split into parts.

  Args:
    doc: The document.

  Returns:
    True when the document is the note of its own folder and a markdown file of that folder, a lone one or the note
    of a folder of its own, names it as its owner.
  """
  # guard: only a document with a folder of its own can keep parts beside it
  if doc.stem != doc.parent.name or not doc.parent.is_dir():
    return False

  # a part is a file beside the document or the note of a folder beside it
  notes = [ folder_path(doc.parent / f"{place.name}{_MD_SUFFIX}") if place.is_dir() else place
            for place in doc.parent.iterdir() ]
  return any(_read_meta(note).get(_OWNER_DOC_KEY) == doc.name for note in notes)
