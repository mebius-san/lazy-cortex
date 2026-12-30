"""
The turn of a lone document into a folder with its note, with every link to it following.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.parse import quote, unquote

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  import re

  from collections.abc import Collection, Mapping, Sequence


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import attachment_folders  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
# pylint: disable-next=import-error,wrong-import-position
from catalog_move import CatalogMove, FOREIGN_TARGET_RE, Relocation, WIKILINK_RE  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import SpecKey  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_MD_SUFFIX = ".md"
_HIDDEN_PREFIX = "."

# Job-bundle layout, mirrored file-wise from `lazycortex-core`'s runtime rather than imported across the plugin
# boundary (`dev.plugin-boundaries.md` § 2a).
_JOBS_BASE = ".experts/.jobs"
_REQUEST_FILE = "request.json"
_CONFIG_FILE = "config.json"
_FINISHED_MARKERS = ( "DONE", "DEAD", "CANCELLED" )

# Why a document stays a lone file for now
REASON_REVIEW = "its review is open"
REASON_JOB = "a job that has not finished works on it"
REASON_OCCUPIED = "a file already lies at its place in the folder"
REASON_ASSETS = "the folder of its name holds assets"


# ----------------------------------------------------------------------------------------
class DocumentFolderError(Exception):
  """
  Refusal to move a document into its own folder.

  The message says why and names the paths concerned.
  """


# ----------------------------------------------------------------------------------------
class DocumentFolders(CatalogMove):
  """
  Mover of one catalog's lone documents into folders of their own.
  """

  def __init__(self, start: Path) -> None:
    """
    Open the catalog a directory belongs to, with no move queued.

    Args:
      start: The directory the catalog is looked up from.

    Raises:
      OSError: When the settings cannot be read.
      spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
    """
    super().__init__(start)

    # the files that keep their places in the plan being made
    self._apart: frozenset[Path] = frozenset()

  def plan(self, doc: Path, *, leave_held: bool = False, apart: Collection[Path] = ()) -> None:
    """
    Queue the move of a lone document into its folder, its markdown attachments moving along.

    A document becomes the note of the folder of its name, while a markdown attachment left beside its owner's folder
    goes into that folder. An attachment that already has a folder of its own moves with it. Nothing on disk changes
    until the queued moves are run.

    Guarantees:
      - Nothing that already lies at a place is ever overwritten; a document whose place is taken is refused.
      - A refused document queues nothing, so the moves queued before it can still be run.

    Args:
      doc: The document as a lone file.
      leave_held: Whether a markdown attachment under its own open review, or named by an unfinished job, stays
        behind for a later pass; by default it refuses the move of its owner too.
      apart: Files that must keep their places; a markdown attachment stays behind when it, or a file of its own
        folder, is one of them.

    Raises:
      DocumentFolderError: When something already lies at a place one of the moved files or the folder would take,
        the folder of the name of a lone file that moves holds assets, or an attachment at work is not to be left
        behind; nothing is queued then.
      ValueError: When the document lies outside the checkout.
      OSError: When the document's surroundings cannot be read.
    """

    # Domain(spec.links):
    # # What becomes a document's folder
    # A lone document becomes a folder the moment it gets its first further file. The folder of its name that already
    # holds its files becomes the document's folder, and the document moves in as its note. A markdown attachment
    # that lay beside the document and names it as its owner moves in too. Nothing is ever overwritten: when
    # something already lies at one of the places, or the folder of that name holds assets of its own, the document
    # stays where it is and the operator is told, and a delivery that brought the further file is refused.

    # Contract:
    # A move NEVER overwrites anything: a document whose folder, or a moved file's place in it, is already taken
    # MUST be refused.

    # Contract:
    # A refused document MUST queue nothing, so the moves queued before it can still be run.

    self._apart = frozenset(apart)

    # a markdown attachment left beside its owner's folder goes into that folder; any other document into its own
    doc = doc.parent.resolve() / doc.name
    owner = _find_owner(doc)
    if owner is not None and _is_apart(owner, doc):
      plans = self._carry(doc, owner.parent, { doc }, leave_held = leave_held)
    else:
      plans = [ Relocation(source = doc, note = doc.with_suffix("") / doc.name, folder = None),
                *self._collect_attachments(doc, doc.with_suffix(""), { doc }, leave_held = leave_held) ]

    # guard: whatever lies at a place already is never overwritten
    for plan in plans:
      place = plan.note if plan.folder is None else plan.folder[1]
      if place.exists() or place.is_symlink():
        raise DocumentFolderError(f"{REASON_OCCUPIED}: {place}")

    # guard: a file or a link lying where the folder goes blocks the move as well
    if plans[0].target.is_symlink() or ( plans[0].target.exists() and not plans[0].target.is_dir() ):
      raise DocumentFolderError(f"{REASON_OCCUPIED}: {plans[0].target}")

    # guard: a folder with assets in it is a shelf of the catalog, never one document's material
    if is_shelf(doc.with_suffix("")):
      raise DocumentFolderError(f"{REASON_ASSETS}: {doc.with_suffix('')}")

    # an attachment that an earlier plan already carries is not queued twice
    queued = { plan.source for plan in self._plans }
    self._plans.extend(plan for plan in plans if plan.source not in queued)

  def file_moves(self) -> list[tuple[Path, Path]]:
    """
    Name every file the queued moves carry, the material in an attachment's own folder included.

    Returns:
      Each file's path before and after the moves, once.

    Raises:
      OSError: When a folder that moves cannot be listed.
    """
    files = [ plan.source for plan in self._plans ]
    for plan in self._plans:
      if plan.folder is not None:
        files.extend(Path(dirpath) / name
                     for dirpath, _dirs, names in os.walk(plan.folder[0]) for name in sorted(names))
    return [ ( path, self.map_path(path) ) for path in dict.fromkeys(files) ]

  def _collect_attachments(self, doc: Path, folder: Path, seen: set[Path], *, leave_held: bool) -> list[Relocation]:
    """
    Plan the way of a document's markdown attachments, in either form, into the document's folder.

    Args:
      doc: The owning document at its present place.
      folder: The document's folder after the move.
      seen: The notes planned so far; the call adds to it.
      leave_held: Whether an attachment at work stays behind instead of refusing the move.

    Returns:
      The moves, an attachment before its own attachments.

    Raises:
      DocumentFolderError: When an attachment is at work and `leave_held` is off, or the folder of a lone
        attachment's name holds assets.
      ValueError: When an attachment lies outside the checkout.
      OSError: When the document's surroundings cannot be read.
    """
    plans: list[Relocation] = []
    for path in find_markdown_attachments(doc):
      if path not in seen:
        plans.extend(self._collect(path, folder, seen, leave_held = leave_held))
    return plans

  def _collect(self, path: Path, folder: Path, seen: set[Path], *, leave_held: bool) -> list[Relocation]:
    """
    Plan the way of one markdown attachment, with everything of its own, into its owner's folder.

    Args:
      path: The attachment, a lone file or the note of its own folder.
      folder: The owner's folder after the move.
      seen: The notes planned so far; the call adds to it.
      leave_held: Whether an attachment at work stays behind instead of refusing the move.

    Returns:
      The attachment's move and those of its own attachments; empty for one that is left behind.

    Raises:
      DocumentFolderError: When the attachment is at work and `leave_held` is off, or the folder of a lone
        attachment's name holds assets.
      ValueError: When the attachment lies outside the checkout.
      OSError: When the attachment or its surroundings cannot be read.
    """
    seen.add(path)

    # guard: a file that must keep its place keeps its attachment there too
    own = path.parent if doc_paths.is_folder_form(path) else path.with_suffix("")
    if any(kept == path or own in kept.parents for kept in self._apart):
      return []

    # guard: an attachment whose own review or job is still going keeps its place
    hold = find_hold(self._settings_root, path)
    if hold is not None:
      if leave_held:
        return []
      raise DocumentFolderError(f"{hold}: {path}")
    plans = self._carry(path, folder, seen, leave_held = leave_held)

    # guard: an attachment one of whose own attachments stays behind waits for it, else nothing leads from one to
    # the other any more
    carried = { plan.source for plan in plans }
    if not doc_paths.is_folder_form(path) and not carried.issuperset(find_markdown_attachments(path)):
      return []
    return plans

  def _carry(self, path: Path, folder: Path, seen: set[Path], *, leave_held: bool) -> list[Relocation]:
    """
    Plan the way of one markdown attachment into its owner's folder, whether or not something holds it.

    Args:
      path: The attachment, a lone file or the note of its own folder.
      folder: The owner's folder after the move.
      seen: The notes planned so far; the call adds to it.
      leave_held: Whether an attachment of this attachment that is at work stays behind instead of refusing the move.

    Returns:
      The attachment's move first, then those of its own attachments.

    Raises:
      DocumentFolderError: When a folder that would move holds assets, or an attachment of this attachment is at work
        and `leave_held` is off.
      OSError: When the attachment or its surroundings cannot be read.
    """
    # an attachment that is its folder's note moves with that folder, all of it inside
    if doc_paths.is_folder_form(path):
      return [ Relocation(source = path, note = folder / path.stem / path.name,
                          folder = ( path.parent, folder / path.stem )) ]

    # guard: a folder with assets in it is a shelf of the catalog, never the attachment's material
    own = path.with_suffix("")
    if is_shelf(own):
      raise DocumentFolderError(f"{REASON_ASSETS}: {own}")

    # an attachment with further files of its own takes its folder on the way, one without them stays a lone file
    further = self._collect_attachments(path, folder / path.stem, seen, leave_held = leave_held)
    carried = ( own, folder / path.stem ) if own.is_dir() else None
    note = folder / path.stem / path.name if further or carried else folder / path.name
    return [ Relocation(source = path, note = note, folder = carried), *further ]


def heal_links(
    text: str, doc: Path, settings_root: Path, *, arriving: Collection[Path] = (), note: Path | None = None,
    moved: Mapping[Path, Path] | None = None,
) -> str:
  """
  Repair the links of a returned document that were written before a document took its own folder.

  A job may start while a document is a lone file and return its text after the document moved.

  Guarantees:
    - A link that already resolves from where the document lands is never changed, unless it names a file of `moved`.

  Args:
    text: The document's text as the job returned it.
    doc: The path the document lands at.
    settings_root: The settings root wikilinks resolve against.
    arriving: The files that land together with the text and may not exist yet; a link to one of them is right as
      it is.
    note: The document `doc` is a part of, or None when `doc` is a document itself; a part's links may be spelled
      from any place its document had.
    moved: The old place of each file that moves in the same landing, mapped to its new one.

  Returns:
    The text with each such link naming the file it was written for; every other link, and anything in a fenced
    block or an inline code span, as written.

  Raises:
    OSError: When a file cannot be read.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """

  # Contract:
  # A link that already resolves from where the document lands is NEVER changed, unless the file it names moves in
  # the same landing: such a link ALWAYS follows the file.

  # Domain(spec.links):
  # # A text written before the move keeps its links
  # A job may start while a document is one file and return its text after the document has its folder. Its links
  # were spelled for the old place, so the returned text lands with each such link naming the file it was written
  # for. A link quoted in a block of code stays as written.

  lines = spec_frontmatter.split_lines(text, keepends = True)

  # a relative link may still be spelled from the place of the document, or from the folder above when the document
  # is its folder's note
  owner = note or doc
  places = [ owner.parent, *( [ owner.parent.parent ] if owner.stem == owner.parent.name else [] ) ]
  lines = attachment_folders.rewrite_links(
      lines, lambda target, _build: _heal_relative(target, doc, places, arriving, moved or {}))

  # a wikilink may still name a document by its lone file
  def _swap(match: re.Match) -> str:
    return f"{match[1]}{_heal_wiki(match[2], settings_root, moved or {})}"

  # every line but the fenced ones, and in it everything but the code spans: both quote text and link nothing
  return "".join(line if is_code else attachment_folders.sub_prose(WIKILINK_RE, _swap, line)
                 for line, is_code in zip(lines, spec_frontmatter.fenced_lines(lines), strict = True))


def _heal_relative(
    target: str, doc: Path, places: Sequence[Path], arriving: Collection[Path], moved: Mapping[Path, Path],
) -> str | None:
  """
  Repair one relative link spelled from a folder the text no longer lies in.

  Args:
    target: The link's target as written.
    doc: The path the text lands at.
    places: The folders the link may have been spelled from, the first that fits wins.
    arriving: The files that land together with the text.
    moved: The old place of each file that moves in the same landing, mapped to its new one.

  Returns:
    The repaired target, or None when the link stays as written.
  """
  # guard: a link out of the file tree does not depend on where the document lies
  if FOREIGN_TARGET_RE.match(target):
    return None
  raw, hash_sign, anchor = target.partition("#")

  # guard: the link names something from where the text lands
  direct = Path(os.path.normpath(doc.parent / unquote(raw)))
  if direct not in moved and ( ( doc.parent / unquote(raw) ).exists() or direct in arriving ):
    return None

  # the same file, a landing one or one of the catalog, spelled from where the text lands
  for place in ( doc.parent, *places ):
    named = Path(os.path.normpath(place / unquote(raw)))
    linked = moved.get(named, named)
    if linked in arriving or linked.is_file():
      healed = os.path.relpath(linked, doc.parent).replace(os.sep, "/")
      return f"{quote(healed) if '%' in raw else healed}{hash_sign}{anchor}"
  return None


def _heal_wiki(raw: str, settings_root: Path, moved: Mapping[Path, Path]) -> str:
  """
  Repair one wikilink target that names a document by its lone file, or a file by the place it leaves.

  Args:
    raw: The target as written, blanks around it and a `.md` suffix included.
    settings_root: The settings root wikilinks resolve against.
    moved: The old place of each file that moves in the same landing, mapped to its new one.

  Returns:
    The target naming the new place of a moved file, or the document's folder note when the lone file is gone; the
    target as given otherwise.

  Raises:
    OSError: When a file cannot be read.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """
  target = raw.strip()
  bare = target.removesuffix(_MD_SUFFIX)
  linked = spec_paths.resolve_wikilink(bare, settings_root)

  # a file that moves takes the link along, spelled from the same root
  for root in ( settings_root, spec_paths.spec_content_root(settings_root) ):
    place = moved.get(root / f"{bare}{_MD_SUFFIX}")
    if place is not None:
      return raw.replace(target, f"{place.relative_to(root).with_suffix('').as_posix()}{target[len(bare):]}")

  # guard: a link that names an existing file, or no document in either form, stays as written
  if linked.is_file():
    return raw
  for root in ( settings_root, spec_paths.spec_content_root(settings_root) ):
    if doc_paths.is_document(doc_paths.folder_path(( root / bare ).parent, f"{linked.name}")):
      return raw.replace(target, f"{bare}/{linked.stem}{target[len(bare):]}")
  return raw


def find_markdown_attachments(doc: Path) -> list[Path]:
  """
  List the markdown attachments that lie beside a document and name it as their owner.

  Args:
    doc: The owning document.

  Returns:
    Each attachment as a lone file or as the note of its own folder, in the order of the names beside the document.

  Raises:
    OSError: When the folder of the document or a file in it cannot be read.
  """
  found: list[Path] = []
  for entry in sorted(doc.parent.iterdir()):
    path = entry / f"{entry.name}{_MD_SUFFIX}" if doc_paths.is_document_folder(entry) else entry
    if path.suffix == _MD_SUFFIX and path != doc and path.is_file() and doc_paths.read_owner(path) == doc.name:
      found.append(path)
  return found


def _find_owner(doc: Path) -> Path | None:
  """
  Find the document a lone markdown attachment belongs to.

  Args:
    doc: The markdown file.

  Returns:
    The owner beside the attachment, in either form, or the note of the folder the attachment lies in; None when the
    file names no owner or no such document exists.

  Raises:
    OSError: When a file cannot be read.
  """
  name = doc_paths.read_owner(doc) if doc.is_file() else ""

  # guard: a file that names no other file belongs to nobody
  if not name or name == doc.name or Path(name).name != name:
    return None
  owner = doc_paths.locate(doc.parent, name)
  return owner if doc_paths.is_document(owner) else None


def _is_apart(owner: Path, doc: Path) -> bool:
  """
  Tell whether an attachment lies outside the folder its owner already has.

  Args:
    owner: The owning document.
    doc: The attachment.

  Returns:
    True when the owner is its folder's note and the attachment does not lie in that folder.
  """
  return doc_paths.is_folder_form(owner) and owner.parent != doc.parent


def has_folder(doc: Path) -> bool:
  """
  Tell whether a document is already the note of its own folder.

  Args:
    doc: A document of the catalog, a request in it, or a document outside it.

  Returns:
    True for a typed document, a request, or a document outside the catalog that `spec.linked_documents` lists, when
    it is named after the folder it lies in.

  Raises:
    OSError: When a file cannot be read.
    linked_documents.LinkedDocumentsError: When the documents outside the catalog cannot be listed.
    spec_paths.SettingsError: When the settings file cannot be read as a JSON object.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """
  return doc_paths.is_folder_form(doc) or ( doc.stem == doc.parent.name and ( _is_request(doc) or _is_linked(doc) ) )


def _is_linked(doc: Path) -> bool:
  """
  Tell whether a note lies outside the catalog and is one the project lists as linking into it.

  Args:
    doc: The note.

  Returns:
    True for an existing note outside the content root that `spec.linked_documents` lists.

  Raises:
    linked_documents.LinkedDocumentsError: When the documents outside the catalog cannot be listed.
    spec_paths.SettingsError: When the settings file cannot be read as a JSON object.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """
  # guard: a note that is not there is in no list, and one of the catalog is the catalog's own to judge
  settings_root = spec_paths.find_settings_root(doc.parent)
  if not doc.is_file() or doc.resolve().is_relative_to(spec_paths.spec_content_root(settings_root).resolve()):
    return False
  return doc.resolve() in linked_documents.find_all(settings_root)


def _is_request(doc: Path) -> bool:
  """
  Tell whether a note is a request, open or archived.

  Args:
    doc: The note.

  Returns:
    True for a request in either form.
  """
  return request_paths.is_request(doc) or request_paths.is_archived_request(doc)


def needs_folder(doc: Path) -> bool:
  """
  Tell whether a lone document has further files and so belongs in a folder of its own.

  Args:
    doc: The markdown file to judge.

  Returns:
    True for a lone typed spec document with a folder of its name, or a markdown attachment in either form naming it
    as its owner, beside it, and for a lone markdown attachment left beside its owner's folder; also for a lone
    request, open or archived, with a folder of its name beside it other than the archive. False for the attachment
    of a document that is itself still a lone file beside it: it moves with its owner.

  Raises:
    OSError: When a file cannot be read.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """
  folder = doc.with_suffix("")

  # a request carries no document type; its own folder of returned files is what makes it one
  if _is_request(doc):
    return doc.stem != doc.parent.name and folder.is_dir() and folder.name != request_paths.ARCHIVE_DIR

  # guard: a note that has its folder needs none
  if doc.stem == doc.parent.name:
    return False

  # an attachment goes where its owner goes: with it, or into the folder the owner already has
  owner = _find_owner(doc)
  if owner is not None and owner.parent == doc.parent and not doc_paths.is_folder_form(owner):
    return False
  if owner is not None and _is_apart(owner, doc):
    return True
  return ( doc_paths.is_document(doc)
           and ( folder.is_dir() or bool(find_markdown_attachments(doc)) ) )


def find_all_lone_documents(content_root: Path) -> list[Path]:
  """
  Find every document of the catalog that has further files and is still a lone file.

  Args:
    content_root: The catalog's content root.

  Returns:
    The documents, folder by folder from the content root down, by name within a folder; nothing in a hidden folder.

  Raises:
    OSError: When a file cannot be read.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """
  found: list[Path] = []
  for dirpath, dirnames, filenames in os.walk(content_root):
    dirnames[:] = sorted(name for name in dirnames if not name.startswith(_HIDDEN_PREFIX))
    found.extend(path for path in ( Path(dirpath) / name for name in sorted(filenames) if name.endswith(_MD_SUFFIX) )
                 if needs_folder(path))
  return found


def find_all_lone_linked(settings_root: Path) -> list[Path]:
  """
  Find every document outside the catalog that still lies beside the folder of its own further files.

  Args:
    settings_root: The settings root of the catalog.

  Returns:
    The documents `spec.linked_documents` lists, in its order, that are lone markdown files outside the content root
    with a folder of their own name beside them that holds no note of that name; empty without the setting.

  Raises:
    linked_documents.LinkedDocumentsError: When the documents cannot be listed.
    OSError: When a file cannot be read.
    spec_paths.SettingsError: When the settings file cannot be read as a JSON object.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """

  # Domain(spec.links):
  # # Documents outside the catalog take their folders too
  # A document the project lists as linking into the catalog from outside gets a folder on the same ground as one of
  # the catalog: a folder of its name beside it holds its further files and no note of that name. The catalog does
  # not know what such a document is, so the plugin that lists it has the last word: a document it would no longer
  # list at the new place goes back to where it was. That keeps a document whose name is taken by a folder of
  # another meaning, such as an archive, from moving into that folder and being lost to its owner.

  content_root = spec_paths.spec_content_root(settings_root).resolve()
  return [ doc for doc in dict.fromkeys(linked_documents.find_all(settings_root))
           if not doc.is_relative_to(content_root) and _is_lone_note(doc) ]


def _is_lone_note(doc: Path) -> bool:
  """
  Tell whether a markdown file lies beside a folder of its name that has no note yet.

  Args:
    doc: The file; it need not exist.

  Returns:
    True for an existing UTF-8 markdown file, itself no folder's note, with such a folder.

  Raises:
    OSError: When the file cannot be read.
  """
  # guard: only a file with a folder of its own name beside it can be waiting for that folder
  folder = doc.with_suffix("")
  if doc.suffix != _MD_SUFFIX or not doc.is_file() or doc.stem == doc.parent.name or not folder.is_dir():
    return False

  # a file that is no text cannot be asked whether its review is open, so it stays where it is
  try:
    spec_paths.read_text(doc)
  except UnicodeDecodeError:
    return False
  return not ( folder / doc.name ).exists()


def find_hold(settings_root: Path, doc: Path, *, own_job: Path | None = None) -> str | None:
  """
  Find what keeps a document where it is for now.

  Args:
    settings_root: The settings root the document's path is recorded relative to.
    doc: The document.
    own_job: The bundle of a job that holds nothing, or None to count every job.

  Returns:
    The reason, an open review or an unfinished job that names the document; None when nothing holds it.

  Raises:
    OSError: When the document or the job bundles cannot be read.
    ValueError: When the document is not UTF-8 text or lies outside the settings root.
  """

  # Domain(spec.links):
  # # A document at work does not move
  # A pass that moves waiting documents leaves alone a document whose review is open or that an unfinished job names:
  # the job and the review write it by the path they were given. It moves on a later pass. A review that asks for the
  # move in order to take in a returned file is not held back by its own being open, though an unfinished job still
  # holds the document. The catalog's own landing of a delivery moves the document at once.

  # an open review writes the document at the path it was opened under
  values = spec_frontmatter.parse(spec_paths.read_text(doc))[0]
  if flip_gate.is_true(values, SpecKey.REVIEW_ACTIVE):
    return REASON_REVIEW
  return REASON_JOB if is_named_by_job(settings_root, doc, own_job = own_job) else None


def is_named_by_job(settings_root: Path, doc: Path, *, own_job: Path | None = None) -> bool:
  """
  Tell whether an unfinished job names a document, or anything inside a folder, by its path.

  Args:
    settings_root: The settings root of the document's catalog; the job bundles lie at the root of its checkout,
      which their paths are relative to.
    doc: The document or the folder.
    own_job: The bundle of a job that is not counted, or None to count every job.

  Returns:
    True when a bundle without an ending names the path, or for a folder a path inside it, anywhere in what the job
    was given.

  Raises:
    OSError: When the job bundles cannot be listed.
    ValueError: When the document lies outside the checkout.
  """
  repo = spec_locator.query_checkout_toplevel(settings_root).resolve()
  names = { doc.resolve().relative_to(repo).as_posix(), str(doc), str(doc.resolve()) }
  is_folder = doc.is_dir()
  base = repo / _JOBS_BASE
  for expert in _list_folders(base):
    for bundle in _list_folders(expert):
      # guard: a finished job writes nothing any more
      if any(( bundle / marker ).exists() for marker in _FINISHED_MARKERS):
        continue

      # guard: the caller's own job is no reason to wait for it
      if own_job is not None and bundle == own_job.resolve():
        continue
      if any(_names_path(bundle / name, names, is_folder = is_folder) for name in ( _REQUEST_FILE, _CONFIG_FILE )):
        return True
  return False


def _list_folders(base: Path) -> list[Path]:
  """
  List the folders of a folder.

  Args:
    base: The folder; it need not exist.

  Returns:
    The direct subfolders, sorted; empty when the folder does not exist.

  Raises:
    OSError: When the folder cannot be listed.
  """
  return sorted(entry for entry in base.iterdir() if entry.is_dir()) if base.is_dir() else []


def _names_path(file: Path, names: set[str], *, is_folder: bool = False) -> bool:
  """
  Tell whether a job's JSON file carries one of the spellings of a path as one of its strings.

  Args:
    file: The JSON file.
    names: The spellings: the path relative to the checkout root, and the absolute ones.
    is_folder: Whether the path is a folder, so that a path inside it counts as well.

  Returns:
    True when any string value in it is one of them, or for a folder starts with one of them and `/`; False for a
    file that cannot be read or is not JSON.
  """
  try:
    pending: list = [ json.loads(file.read_text(encoding = "utf-8")) ]
  except (OSError, ValueError):
    return False

  # every value is visited, however deep it lies
  while pending:
    value = pending.pop()
    if isinstance(value, str) and ( value in names
                                    or ( is_folder and any(value.startswith(f"{name}/") for name in names) ) ):
      return True
    if isinstance(value, dict):
      pending.extend(value.values())
    elif isinstance(value, list):
      pending.extend(value)
  return False


def is_shelf(folder: Path) -> bool:
  """
  Tell whether a folder is a shelf of the catalog rather than one document's material.

  Args:
    folder: The folder; it need not exist.

  Returns:
    True for an asset, a product or a group, and for a folder with one of these directly inside.

  Raises:
    OSError: When a folder or a note in it cannot be read.
  """
  return any(( entry / f"{entry.name}{_MD_SUFFIX}" ).is_file() and not doc_paths.is_document_folder(entry)
             for entry in ( folder, *_list_folders(folder) ))
