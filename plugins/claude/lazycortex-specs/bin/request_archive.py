"""
The move of applied requests into the archive of the requests folder, with every link to them following.
"""
from __future__ import annotations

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

# The mirror of foreign documents beside the content root; only the unit notes in it belong to the catalog.
_UPSTREAM_DIR = "upstream"

# A wikilink's opening and its target, up to the display text, the anchor or the closing brackets.
_WIKILINK_RE = re.compile(r"(\[\[)([^\[\]|#\\\n]+)")

# A link target that names a place outside the file tree: a scheme, a root path or a bare anchor.
_FOREIGN_TARGET_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|/|#")


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class Relocation:
  """
  One request's way into the archive.

  Attributes:
    request: The request's note before the move.
    note: The request's note after the move.
    folder: The folder that moves with the note, before and after; None when the request is a lone file.
  """

  request: Path
  note: Path
  folder: tuple[Path, Path] | None

  @property
  def archive(self) -> Path:
    """
    The archive folder the request moves into.
    """
    return self.note.parent if self.folder is None else self.folder[1].parent

  @property
  def _is_folder_request(self) -> bool:
    """
    Whether the note lies inside the folder that moves.
    """
    return self.folder is not None and self.request.parent == self.folder[0]

  def map_path(self, path: Path) -> Path:
    """
    Name the place a path has after the move.

    Args:
      path: The path before the move.

    Returns:
      The new path of the note and of anything in the moved folder; every other path as given.
    """
    if path == self.request:
      return self.note
    if self.folder is not None and path.is_relative_to(self.folder[0]):
      return self.folder[1] / path.relative_to(self.folder[0])
    return path

  def sources(self) -> list[Path]:
    """
    List the entries the move takes out of the requests folder.

    Returns:
      The note and the folder that moves with it, at their paths before the move.
    """
    return [ self.request, *( [] if self.folder is None else [ self.folder[0] ] ) ]

  def move(self) -> None:
    """
    Move the request into the archive.

    Raises:
      OSError: When the archive folder cannot be made or a rename fails; what was already renamed is put back.
    """
    self.archive.mkdir(exist_ok = True)

    # the folder goes first, so the note of a folder request is renamed inside its new place
    if self.folder is not None:
      try:
        self.folder[0].rename(self.folder[1])
      except OSError:
        self._drop_empty_archive()
        raise
    try:
      self._carried_note().rename(self.note)
    except OSError:
      self._move_folder_back()
      raise

  def move_back(self) -> None:
    """
    Put a moved request back where it lay, and drop the archive folder when nothing else is in it.

    Raises:
      OSError: When a rename fails.
    """
    self.note.rename(self._carried_note())
    self._move_folder_back()

  def _carried_note(self) -> Path:
    """
    Name where the note lies once its folder has moved and before it takes its new name.

    Returns:
      The old note's name inside the new folder for a folder request, else the note's old path.
    """
    # only a folder request carries its note along
    if self.folder is None or not self._is_folder_request:
      return self.request
    return self.folder[1] / self.request.name

  def _move_folder_back(self) -> None:
    """
    Put the moved folder back, and drop the archive folder when nothing else is in it.
    """
    if self.folder is not None:
      self.folder[1].rename(self.folder[0])
    self._drop_empty_archive()

  def _drop_empty_archive(self) -> None:
    """
    Remove the archive folder when nothing lies in it.
    """
    if not any(self.archive.iterdir()):
      self.archive.rmdir()


# ----------------------------------------------------------------------------------------
class RequestArchive:
  """
  Mover of one catalog's requests into its archive, keeping the links to them whole.

  Requests are queued one at a time and then moved together in one pass, which the caller can take back.
  """

  def __init__(self, start: Path) -> None:
    """
    Open the archive of the catalog a directory belongs to, with no move queued.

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

  def plan(self, request: Path, name: str | None = None) -> Relocation:
    """
    Choose the archive place of one request and queue its move.

    Nothing on disk changes until the queued moves are run.

    Args:
      request: The request's note.
      name: The preferred name in the archive, without a suffix; None prefers the request's own. A name that is not
        free gets a number appended.

    Returns:
      The queued move.

    Raises:
      OSError: When the folder of a folder request cannot be read.
    """

    # Domain(spec.requests):
    # # What moves into the archive with a request
    # A request keeps its form in the archive: a lone file stays a lone file, and a folder stays a folder. A request
    # that came as a folder moves whole, attachments included, and the folder and its note take the new name
    # together, because the note is recognised by carrying the folder's name. A single-file request may have a folder
    # of its name beside it, without a note of its own, holding what the request's experts returned. That folder is
    # part of the request's record, so it moves along and takes the same new name.

    # Domain(spec.requests):
    # # A taken name in the archive
    # Whatever already holds a name in the archive keeps it, whether it is a file or a folder, and nothing there is
    # ever overwritten. The arriving request takes the first free form of the name with a number appended, counting
    # from 2. The names of the requests folder and of the archive itself are reserved and always count as taken. A
    # name is also taken when another request moving in the same pass has claimed it, or when a markdown file in the
    # folder that moves with the request already bears it: the renamed note would replace an attachment, and a
    # document of a noteless folder would become the note of a second request.

    request = request.parent.resolve() / request.name
    is_folder = request.parent != self._archive.parent

    # the folder that moves along: a folder request's own, or the noteless one of a single file's name, which holds
    # what its experts returned
    source: Path | None = request.parent
    if not is_folder:
      sibling = request.with_suffix("")
      is_companion = sibling.is_dir() and not ( sibling / request.name ).is_file() and sibling != self._archive
      source = sibling if is_companion else None

    # a document of that folder bearing the new name would be overwritten by the note, or read as a second request
    held = { plan.note.stem for plan in self._plans }
    if source is not None:
      held |= { entry.stem for entry in source.iterdir()
                if entry.suffix.lower() == _MD_SUFFIX and entry != request }
    stem = request_paths.pick_free_name(self._archive, name or request.stem, held = frozenset(held))

    # the note takes the new name together with the folder
    folder = None if source is None else ( source, self._archive / stem )
    note = ( self._archive / stem if is_folder else self._archive ) / f"{stem}{_MD_SUFFIX}"
    self._plans.append(Relocation(request = request, note = note, folder = folder))
    return self._plans[-1]

  def run(self) -> list[Path]:
    """
    Rewrite every link to the queued requests, then move them.

    Guarantees:
      - Every path-qualified wikilink of the catalog's documents to a queued request names its new place after the
        run.
      - The attachments of folder requests are never edited.
      - Nothing already in the archive is overwritten.
      - A run that fails takes back everything it had already done.

    Notes:
      - Writes documents and moves files on disk; commits nothing.

    Returns:
      The documents rewritten, each at its path after the move.

    Raises:
      OSError: When a document cannot be read or written, or a request cannot be moved; everything already done is
        taken back first.
    """

    # Contract:
    # Every path-qualified wikilink of the catalog's documents to a queued request MUST name the request's new place
    # after the run.

    # Contract:
    # The attachments of folder requests are the operator's and MUST never be edited.

    # Contract:
    # Nothing already in the archive is ever overwritten.

    # Contract:
    # A run that fails MUST take back everything it had already done before the error reaches the caller.

    relinked = self.relinked()

    # the links are written first: a run cut short between the two halves finds the same moves again
    try:
      self._before = { doc: doc.read_bytes() for doc in ( *( plan.request for plan in self._plans ), *relinked ) }
      for doc, text in relinked.items():
        spec_paths.write_text_atomic(doc, text)
        self._written[doc] = doc.read_bytes()
      for plan in self._plans:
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
      - Every moved request returns to the path it had before the run, with the bytes it had then.
      - Any other document that was written or deleted since the run stays as it is.

    Notes:
      - Does nothing when no run has written or moved anything.

    Raises:
      OSError: When a rename fails, or a rewritten document cannot be read or written.
    """

    # Contract:
    # Every moved request returns to the path it had before the run, with the bytes it had then.

    # Contract:
    # A document other than a queued request that was written or deleted since the run MUST stay as it is.

    # the moves come back in reverse order, before any document is restored at its old path
    while self._moved:
      self._moved.pop().move_back()

    # a document written or deleted since stays so: its link names the place the next pass moves to again
    requests = { plan.request for plan in self._plans }
    for doc, before in self._before.items():
      if doc in requests or ( doc.is_file() and doc.read_bytes() == self._written.get(doc) ):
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
      OSError: When a document cannot be read.
    """

    # Domain(spec.requests):
    # # Which links follow an archived request
    # Moving a request must not break what the catalog says about it, so its links follow it in the same pass. Every
    # wikilink that names the request or something in its folder by path is rewritten, in the documents of the
    # catalog and in the notes of upstream units, which would otherwise wait on the request for ever. A relative link
    # that the move would break, whether it leads into the moved request or out of it, is rewritten to point at the
    # same file as before. A link that by its spelling means another file is left as it is.
    #
    # Attachments are not edited, even when they link to the request: they belong to the operator. The mirrored
    # upstream documents are not edited either: they are foreign text copied byte for byte, and only the units' own
    # notes belong to the catalog.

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
      new_text = _WIKILINK_RE.sub(lambda match: match[1] + self._swap_target(match[2], notes, folders), text)
      new_text = self._relink_relative(new_text, doc)
      if new_text != text:
        changed[doc] = new_text
    return changed

  def _link_map(self) -> tuple[dict[str, str], dict[str, str]]:
    """
    Spell every queued move the ways a wikilink may name it.

    Returns:
      Old target to new target of each moved note, and old prefix to new prefix of each moved folder.
    """
    checkout = spec_locator.query_checkout_toplevel(self._settings_root).resolve()
    notes: dict[str, str] = {}
    folders: dict[str, str] = {}
    for root in dict.fromkeys(( self._content_root, self._settings_root, checkout )):
      for plan in self._plans:
        old = plan.request.relative_to(root).with_suffix("").as_posix()
        notes[_normalize(old)] = plan.note.relative_to(root).with_suffix("").as_posix()
        if plan.folder is not None:
          before, after = ( path.relative_to(root).as_posix() for path in plan.folder )
          folders[_normalize(f"{before}{_SEP}")] = f"{after}{_SEP}"
    return notes, folders

  def _swap_target(self, raw: str, notes: Mapping[str, str], folders: Mapping[str, str]) -> str:
    """
    Give a wikilink target its spelling after the moves.

    Args:
      raw: The target as written, blanks around it and a `.md` suffix included.
      notes: Old target to new target of each moved note.
      folders: Old prefix to new prefix of each moved folder.

    Returns:
      The new spelling, with the blanks and the suffix kept; the target as given when no move touches it.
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

    # a link that names a file at the settings root means that file, never the request of the same spelling
    return raw if self._is_root_file(target) else raw.replace(raw.strip(), swapped)

  def _is_root_file(self, target: str) -> bool:
    """
    Tell whether a wikilink target names a file at the settings root that no queued move carries.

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
    inbox = self._archive.parent

    # guard: only a document among the requests, or one that names their folder, can lose a relative link
    if not doc.is_relative_to(inbox) and f"{inbox.name}{_SEP}" not in text:
      return text
    folder = self.map_path(doc).parent

    # one link target, renamed when its file or this document moves
    def _replace(target: str, _build: int | None) -> str | None:
      # guard: a link out of the file tree does not depend on where the document lies
      if _FOREIGN_TARGET_RE.match(target):
        return None
      raw, hash_sign, anchor = target.partition(_ANCHOR)
      linked = Path(os.path.normpath(doc.parent / unquote(raw)))

      # guard: a link that names no file has nothing to follow
      if not linked.exists():
        return None
      new = self.map_path(linked)

      # guard: neither end moves
      if new == linked and folder == doc.parent:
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
    Walk the documents whose links follow a moved request.

    Yields:
      Every markdown file under the content root outside hidden folders and the incoming folder, except the
      attachments of requests, and every upstream unit note.
    """
    shelves = ( self._archive.parent, self._archive )
    incoming = request_paths.incoming_dir(self._settings_root).resolve()
    for current, dirs, files in os.walk(self._content_root):
      folder = Path(current)
      own_note = f"{folder.name}{_MD_SUFFIX}"

      # an attachment is the operator's, so of a folder request only the note is a document
      if folder.parent in shelves and folder != self._archive and own_note in files:
        dirs.clear()
        yield folder / own_note
        continue

      # a delivery still waiting is its sender's, byte for byte as its manifest lists it
      dirs[:] = sorted(name for name in dirs if not name.startswith(_HIDDEN_PREFIX) and folder / name != incoming)
      yield from ( folder / name for name in sorted(files) if name.endswith(_MD_SUFFIX) )

    # the mirror holds foreign documents, copied byte for byte; only its unit notes are the catalog's
    for current, dirs, files in os.walk(self._settings_root / _UPSTREAM_DIR):
      dirs.sort()
      note = Path(current) / f"{Path(current).name}{_MD_SUFFIX}"
      if note.name in files and _is_unit_note(note):
        yield note


def _is_unit_note(note: Path) -> bool:
  """
  Tell whether a folder-note under the upstream mirror is a unit's own note.

  Args:
    note: The folder-note.

  Returns:
    True when the note carries the unit role; False for any other note and for a file that is not UTF-8 text.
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
