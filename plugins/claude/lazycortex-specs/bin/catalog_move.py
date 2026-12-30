"""
The move of notes inside one spec catalog, with every link to them following.
"""
from __future__ import annotations

import contextlib
import os
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterator, Mapping


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import attachment_folders  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import linked_documents  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import request_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import SpecKey, UpstreamRole  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_MD_SUFFIX = ".md"
_SEP = "/"
_ANCHOR = "#"
_PERCENT = "%"
# The prefix of a hidden folder, which holds tool state and never a catalog document.
_HIDDEN_PREFIX = "."

# The mirror of foreign documents beside the content root, where a project not migrated to `lazycortex-pilot` keeps
# it; only the unit notes in it carry links of the project's own.
_UPSTREAM_DIR = "upstream"

# A wikilink's opening and its target, up to the display text, the anchor or the closing brackets.
WIKILINK_RE = re.compile(r"(\[\[)([^\[\]|#\\\n]+)")

# A link target that names a place outside the file tree: a scheme, a root path or a bare anchor.
FOREIGN_TARGET_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|/|#")


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class Relocation:
  """
  One note's way to its new place in the catalog.

  Attributes:
    source: The note before the move.
    note: The note after the move.
    folder: The folder that moves with the note, before and after; None when the note moves alone.
  """

  source: Path
  note: Path
  folder: tuple[Path, Path] | None

  @property
  def target(self) -> Path:
    """
    The folder the note, or the folder moving with it, moves into.
    """
    return self.note.parent if self.folder is None else self.folder[1].parent

  @property
  def _is_folder_note(self) -> bool:
    """
    Whether the note lies inside the folder that moves.
    """
    return self.folder is not None and self.source.parent == self.folder[0]

  def map_path(self, path: Path) -> Path:
    """
    Name the place a path has after the move.

    Args:
      path: The path before the move.

    Returns:
      The new path of the note and of anything in the moved folder; every other path as given.
    """
    # a link and a file system may spell one name in two Unicode forms, so places are compared in one
    plain = Path(_normalize(str(path)))
    if plain == Path(_normalize(str(self.source))):
      return self.note

    # what follows the moved folder keeps the spelling it was given in
    if self.folder is not None and plain.is_relative_to(_normalize(str(self.folder[0]))):
      return self.folder[1].joinpath(*path.parts[len(self.folder[0].parts):])
    return path

  def sources(self) -> list[Path]:
    """
    List the entries the move takes from their old places.

    Returns:
      The note, and the folder that moves with it when there is one, at their paths before the move.
    """
    return [ self.source, *( [] if self.folder is None else [ self.folder[0] ] ) ]

  def move(self) -> None:
    """
    Move the note, and the folder that goes with it, to the new place.

    Guarantees:
      - A move that fails puts back what it had already renamed before the error reaches the caller.

    Raises:
      OSError: When the target folder cannot be made or a rename fails; what was already renamed is put back.
    """

    # Contract:
    # A move that fails MUST put back what it had already renamed before the error reaches the caller.

    self.target.mkdir(exist_ok = True)

    # the folder goes first, so a note that lies in it is renamed inside its new place
    if self.folder is not None:
      try:
        self.folder[0].rename(self.folder[1])
      except OSError:
        self._drop_empty_target()
        raise
    try:
      self._carried_note().rename(self.note)
    except OSError:
      self._move_folder_back()
      raise

  def move_back(self) -> None:
    """
    Put a moved note back where it lay, and drop the target folder when nothing else is in it.

    Raises:
      OSError: When a rename fails.
    """
    self.note.rename(self._carried_note())
    self._move_folder_back()

  def _carried_note(self) -> Path:
    """
    Name where the note lies once its folder has moved and before it takes its new name.

    Returns:
      The old note's name inside the new folder for a note that lies in the moved folder, else the note's old path.
    """
    # only a folder that holds the note carries it along
    if self.folder is None or not self._is_folder_note:
      return self.source
    return self.folder[1] / self.source.name

  def _move_folder_back(self) -> None:
    """
    Put the moved folder back, and drop the target folder when nothing else is in it.

    Raises:
      OSError: When the rename or the removal fails.
    """
    if self.folder is not None:
      self.folder[1].rename(self.folder[0])
    self._drop_empty_target()

  def _drop_empty_target(self) -> None:
    """
    Remove the target folder when nothing lies in it.

    Raises:
      OSError: When the target folder cannot be listed or removed.
    """
    if not any(self.target.iterdir()):
      self.target.rmdir()


# ----------------------------------------------------------------------------------------
class CatalogMove:
  """
  Mover of one catalog's notes, keeping the links to them whole.

  Moves are queued one at a time and then made together in one pass, which the caller can take back. A subclass
  decides what may move and where to.

  Subclassing:
    - Queue each move as a `Relocation` in `_plans`, after refusing what may not move.
  """

  # Contract:
  # A subclass MUST queue each move as a `Relocation` in `_plans`, after refusing what may not move.

  def __init__(self, start: Path) -> None:
    """
    Open the catalog a directory belongs to, with no move queued.

    Args:
      start: The directory the catalog is looked up from.

    Raises:
      spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
    """
    self._settings_root = spec_paths.find_settings_root(start).resolve()
    self._content_root = spec_paths.spec_content_root(self._settings_root).resolve()
    self._archive = request_paths.archive_dir(self._settings_root).resolve()
    self._plans: list[Relocation] = []
    self._moved: list[Relocation] = []
    self._before: dict[Path, bytes] = {}
    self._written: dict[Path, bytes] = {}
    self._made: list[Path] = []
    self._linked_docs: list[Path] | None = None

  @property
  def is_empty(self) -> bool:
    """
    Whether no move is queued.
    """
    return not self._plans

  def moves(self) -> list[tuple[Path, Path]]:
    """
    Name the queued notes with their places before and after.

    Returns:
      Each note's old and new path, in the order they were queued.
    """
    return [ ( plan.source, plan.note ) for plan in self._plans ]

  def run(self) -> list[Path]:
    """
    Move the queued notes, every link to them following.

    Guarantees:
      - Every path-qualified wikilink of the catalog's documents to a queued note names its new place after the run.
      - Every relative link of the catalog's documents that the moves would break points at the same file after
        the run.
      - The attachments of folder requests are never edited.
      - The links in the documents `spec.linked_documents` lists follow the same way; when they cannot be listed,
        nothing is written.
      - A run that fails takes back everything it had already done.

    Notes:
      - Writes documents and moves files on disk; commits nothing.

    Returns:
      The documents rewritten, each at its path after the move.

    Raises:
      linked_documents.LinkedDocumentsError: When the documents linking into the catalog from outside cannot be
        listed; nothing is written then.
      OSError: When a document cannot be read or written, or a note cannot be moved; everything already done is
        taken back first.
    """

    # Contract:
    # Every path-qualified wikilink of the catalog's documents to a queued note MUST name the note's new place after
    # the run.

    # Contract:
    # Every relative link of the catalog's documents that the moves would break MUST point at the same file after
    # the run.

    # Contract:
    # The attachments of folder requests are the operator's and MUST never be edited.

    # Contract:
    # The links in the documents `spec.linked_documents` lists MUST follow the same way; when they cannot be listed,
    # the run fails before its first write.

    # Contract:
    # A run that fails MUST take back everything it had already done before the error reaches the caller.

    relinked = self.relinked()

    # the links are written first: a run cut short between the two halves finds the same moves again
    try:
      self._before = { doc: doc.read_bytes() for doc in ( *( plan.source for plan in self._plans ), *relinked ) }
      for doc, text in relinked.items():
        spec_paths.write_text_atomic(doc, text)
        self._written[doc] = doc.read_bytes()
      for plan in self._plans:
        self._make_places(plan)
        plan.move()
        self._moved.append(plan)
    except BaseException:
      self.undo()
      raise
    return [ self.map_path(doc) for doc in relinked ]

  def undo(self) -> None:
    """
    Take the moves back and restore what the run rewrote.

    Guarantees:
      - Every moved note returns to the path it had before the run, with the bytes it had then.
      - Any other document that was written or deleted since the run stays as it is.

    Notes:
      - Does nothing when no run has written or moved anything.

    Raises:
      OSError: When a rename fails, or a rewritten document cannot be read or written.
    """

    # Contract:
    # Every moved note returns to the path it had before the run, with the bytes it had then.

    # Contract:
    # A document other than a queued note that was written or deleted since the run MUST stay as it is.

    # the moves come back in reverse order, before any document is restored at its old path
    while self._moved:
      self._moved.pop().move_back()

    # the folders made for the new places go with the moves; one that holds something else by now stays
    while self._made:
      with contextlib.suppress(OSError):
        self._made.pop().rmdir()

    # a document written or deleted since stays so: its link names the place the next pass moves to again
    sources = { plan.source for plan in self._plans }
    for doc, before in self._before.items():
      if doc in sources or ( doc.is_file() and doc.read_bytes() == self._written.get(doc) ):
        doc.write_bytes(before)
    self._before.clear()
    self._written.clear()

  def relinked(self) -> dict[Path, str]:
    """
    Compute the text of every document the queued moves change a link in.

    Notes:
      - Writes and moves nothing.

    Returns:
      Each such document at its current path, with its new text.

    Raises:
      linked_documents.LinkedDocumentsError: When the documents linking into the catalog from outside cannot be
        listed.
      OSError: When a document cannot be read.
    """

    # Domain(spec.links):
    # # Which links follow a moved note
    # Moving a document or a request must not break what the catalog says about it, so its links follow it in the
    # same pass. Every wikilink that names the note or something in the folder that moves with it by path is
    # rewritten, in the documents of the catalog and in the notes of upstream units, which would otherwise wait on a
    # moved request for ever. A relative link that the move would break, whether it leads to the moved note or out of
    # it, is rewritten to point at the same file as before. A link that by its spelling means another file is left as
    # it is, and so is a link quoted in a block of code. The documents the project lists as linking into the catalog
    # from outside follow in the same way.
    #
    # The attachments of a request are not edited, even when they link to it: they belong to the operator. The
    # mirrored upstream documents are not edited either: they are foreign text copied byte for byte, and only the
    # units' own notes belong to the catalog.

    # guard: nothing queued moves no link
    if not self._plans:
      return {}
    notes, folders = self._link_map()

    # every document of the catalog, each rewritten through both kinds of link
    changed: dict[Path, str] = {}
    for doc in self._documents():
      # guard: a file that is not UTF-8 text, or a dangling symlink, carries no link this catalog wrote
      try:
        text = spec_paths.read_text(doc)
      except (UnicodeDecodeError, FileNotFoundError):
        continue
      new_text = self._relink_relative(self._relink_wiki(text, notes, folders), doc)
      if new_text != text:
        changed[doc] = new_text
    return changed

  def relink_text(self, text: str, doc: Path) -> str:
    """
    Give a text written for one document the links it needs once the queued moves are made.

    Notes:
      - Writes and moves nothing; must be called before the moves are run.

    Args:
      text: The text, with its links as they lead from the document's current place.
      doc: The document's current path.

    Returns:
      The text with every link the queued moves touch leading to the same file as before.
    """
    notes, folders = self._link_map()
    return self._relink_relative(self._relink_wiki(text, notes, folders), doc)

  def _make_places(self, plan: Relocation) -> None:
    """
    Make the missing folders above the place a note moves to, remembering them for the roll-back.

    Args:
      plan: The move about to be made.

    Raises:
      OSError: When a folder cannot be made.
    """
    # a note that moves beside its folder, not inside it, has a folder of its own to land in
    places = [ plan.target ]
    if plan.folder is not None and not plan.note.is_relative_to(plan.folder[1]):
      places.append(plan.note.parent)

    # the outermost missing folder first, each remembered as soon as it exists
    for place in places:
      for folder in reversed([ parent for parent in ( place, *place.parents ) if not parent.exists() ]):
        folder.mkdir()
        self._made.append(folder)

  def _relink_wiki(self, text: str, notes: Mapping[str, str], folders: Mapping[str, str]) -> str:
    """
    Rewrite the wikilinks of one document that name a queued note.

    Args:
      text: The document's text.
      notes: Old target to new target of each moved note.
      folders: Old prefix to new prefix of each moved folder.

    Returns:
      The text with each such link naming the new place; fenced blocks and inline code spans stay as
      written.
    """
    # one wikilink, its opening replayed and its target renamed when a move touches it
    def _swap(match: re.Match) -> str:
      return f"{match[1]}{self._swap_target(match[2], notes, folders)}"

    # every line but the fenced ones, and in it everything but the code spans: both quote text and link nothing
    lines = spec_frontmatter.split_lines(text, keepends = True)
    return "".join(line if is_code else attachment_folders.sub_prose(WIKILINK_RE, _swap, line)
                   for line, is_code in zip(lines, spec_frontmatter.fenced_lines(lines), strict = True))

  def _link_map(self) -> tuple[dict[str, str], dict[str, str]]:
    """
    Spell every queued move the ways a wikilink may name it.

    Returns:
      Old target to new target of each moved note, and old prefix to new prefix of each moved folder.
    """
    checkout = spec_locator.query_checkout_toplevel(self._settings_root).resolve()
    notes: dict[str, str] = {}
    folders: dict[str, str] = {}

    # a path is spelled from a root only when it lies below it; a new place outside the root a link was written
    # from is spelled from the settings root, or from the checkout beyond that
    def _spell(path: Path, root: Path) -> str:
      home = next(( base for base in ( root, self._settings_root ) if path.is_relative_to(base) ), checkout)
      return path.relative_to(home).as_posix()

    # each move, once per root its old place can be named from
    for root in dict.fromkeys(( self._content_root, self._settings_root, checkout )):
      for plan in self._plans:
        if plan.source.is_relative_to(root):
          old = _normalize(plan.source.relative_to(root).with_suffix("").as_posix())
          notes[old] = _spell(plan.note.with_suffix(""), root)
        if plan.folder is not None and plan.folder[0].is_relative_to(root):
          before = _normalize(f"{plan.folder[0].relative_to(root).as_posix()}{_SEP}")
          folders[before] = f"{_spell(plan.folder[1], root)}{_SEP}"
    return notes, folders

  def _swap_target(self, raw: str, notes: Mapping[str, str], folders: Mapping[str, str]) -> str:
    """
    Give a wikilink target its spelling after the moves.

    Args:
      raw: The target as written, blanks around it and a `.md` suffix included.
      notes: Old target to new target of each moved note.
      folders: Old prefix to new prefix of each moved folder.

    Returns:
      The new spelling, with the blanks and the suffix kept; the target as given when no move touches it, or when it
      names a file that stays where it is by its path from the settings root.
    """
    target = _normalize(raw.strip())
    bare = target.removesuffix(_MD_SUFFIX)

    # a moved note is named exactly; anything else in a moved folder follows by the folder's prefix
    if ( new := notes.get(bare) ) is not None:
      swapped = new + target[len(bare):]
    elif ( prefix := next(( old for old in folders if target.startswith(old) ), None) ) is not None:
      swapped = folders[prefix] + target[len(prefix):]
    else:
      return raw

    # a link that names a file at the settings root means that file, never the note of the same spelling
    return raw if self._is_root_file(target) else raw.replace(raw.strip(), swapped)

  def _is_root_file(self, target: str) -> bool:
    """
    Tell whether a wikilink target names, by its path from the settings root, a file that no queued move carries.

    Args:
      target: The target, with or without its `.md` suffix.

    Returns:
      True when such a file exists.
    """
    files = [ self._settings_root / name for name in ( target, f"{target}{_MD_SUFFIX}" ) ]
    return any(file.is_file() and self.map_path(file) == file for file in files)

  def _relink_relative(self, text: str, doc: Path) -> str:
    """
    Rewrite the relative links of one document that the queued moves would break.

    Args:
      text: The document's text.
      doc: The document's current path.

    Returns:
      The text with each such link pointing at the same file as before the moves.
    """
    folder = self.map_path(doc).parent

    # one link target, renamed when its file or this document moves
    def _replace(target: str, _build: int | None) -> str | None:
      # guard: a link out of the file tree does not depend on where the document lies
      if FOREIGN_TARGET_RE.match(target):
        return None
      raw, hash_sign, anchor = target.partition(_ANCHOR)
      linked = Path(os.path.normpath(doc.parent / unquote(raw)))
      new = self.map_path(linked)

      # guard: neither end moves, or the link names no file and has nothing to follow
      if ( new == linked and folder == doc.parent ) or not linked.exists():
        return None
      rel = os.path.relpath(new, folder).replace(os.sep, _SEP)
      return f"{quote(rel) if _PERCENT in raw else rel}{hash_sign}{anchor}"

    # every link target of the document goes through the replacement, code left alone
    return "".join(attachment_folders.rewrite_links(spec_frontmatter.split_lines(text, keepends = True), _replace))

  def map_path(self, path: Path) -> Path:
    """
    Name the place a path has after every queued move.

    Args:
      path: The path before the moves.

    Returns:
      The path after them.
    """
    return next(( new for plan in self._plans if ( new := plan.map_path(path) ) != path ), path)

  def _documents(self) -> Iterator[Path]:
    """
    Walk the documents whose links follow a moved note.

    Yields:
      Every markdown file under the content root outside hidden folders, except the attachments of requests, every
      upstream unit note, every queued markdown note outside the content root, and every document outside it that
      `spec.linked_documents` lists.

    Raises:
      linked_documents.LinkedDocumentsError: When the documents linking into the catalog from outside cannot be
        listed.
    """
    shelves = ( self._archive.parent, self._archive )
    for current, dirs, files in os.walk(self._content_root):
      folder = Path(current)
      own_note = f"{folder.name}{_MD_SUFFIX}"

      # an attachment is the operator's, so of a folder request only the note is a document
      if folder.parent in shelves and folder != self._archive and own_note in files:
        dirs.clear()
        yield folder / own_note
        continue
      dirs[:] = sorted(name for name in dirs if not name.startswith(_HIDDEN_PREFIX))
      yield from ( folder / name for name in sorted(files) if name.endswith(_MD_SUFFIX) )

    # Decision: walk the mirror's old place here, not leave it to `spec.linked_documents` -- the setting comes with
    # the project's migration, and until then nothing else would name these notes and their links would die.
    # After the migration the folder is gone and the walk finds nothing.

    # the mirror holds foreign documents, copied byte for byte; only its unit notes are the catalog's
    for current, dirs, files in os.walk(self._settings_root / _UPSTREAM_DIR):
      dirs.sort()
      note = Path(current) / f"{Path(current).name}{_MD_SUFFIX}"
      if note.name in files and _is_unit_note(note):
        yield note

    # a moved note outside the content root carries its own links along; the documents linking in from outside are
    # listed by the plugin that owns them
    moved = [ plan.source for plan in self._plans if plan.source.suffix == _MD_SUFFIX ]
    yield from ( doc for doc in dict.fromkeys(( *moved, *self._list_linked() ))
                 if not doc.is_relative_to(self._content_root) )

  def is_linked(self, doc: Path) -> bool:
    """
    Tell whether a document lies outside the catalog and is one `spec.linked_documents` listed before the moves.

    Args:
      doc: The document's path before the moves.

    Returns:
      True for a listed document outside the content root; nothing is asked about a document inside it.

    Raises:
      linked_documents.LinkedDocumentsError: When the documents linking into the catalog from outside cannot be
        listed.
    """
    place = doc.resolve()
    return not place.is_relative_to(self._content_root) and place in self._list_linked()

  def _list_linked(self) -> list[Path]:
    """
    List the documents outside the catalog as they lay before the moves.

    Returns:
      What `spec.linked_documents` lists.

    Raises:
      linked_documents.LinkedDocumentsError: When the documents cannot be listed.
    """
    # opt: asked once per mover -- the list stays valid while the mover's own moves are the only ones made
    if self._linked_docs is None:
      self._linked_docs = linked_documents.find_all(self._settings_root)
    return self._linked_docs


def _is_unit_note(note: Path) -> bool:
  """
  Tell whether a folder-note under the upstream mirror is a unit's own note.

  Args:
    note: The folder-note.

  Returns:
    True when the note carries the unit role; False for any other note and for a file that is not UTF-8 text.

  Raises:
    OSError: When the note cannot be read.
  """
  try:
    return spec_frontmatter.parse(spec_paths.read_text(note))[0].get(SpecKey.ROLE) == UpstreamRole.UNIT
  except UnicodeDecodeError:
    return False


def _normalize(target: str) -> str:
  """
  Bring a link target to the one Unicode form targets are compared in.

  Args:
    target: The target as a file name or a document spells it.

  Returns:
    The composed form.
  """
  # a file system may hand a name out decomposed while the document spells it composed
  # waiver: the form name is a literal the standard library types as one
  return unicodedata.normalize("NFC", target)
