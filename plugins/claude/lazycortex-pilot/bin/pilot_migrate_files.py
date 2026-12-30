"""
The move of requests and of the upstream mirror from their former places to this plugin's folder.
"""
from __future__ import annotations

from typing import NamedTuple

import json
import os
import re
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterator


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_linked  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_requests  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_stats  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_upstream_config  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_migrate_links import LinkMap  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_process import TerminationHold, WorkerTerminated, run_child  # noqa: E402


# The sibling plugin that moves documents, its verb and the fields of its answer.
_SPECS_CLI = "lazycortex-specs"
_MOVE_VERB = "move-documents"
_CWD_FLAG = "--cwd"
_RELINKED = "relinked"
_ERROR_TAIL = 400

# The documentation outside the spec catalog whose links a migration step may rewrite; the rest is only reported.
_DOCS_DIR = "docs"
_OWN_DOCS = ( "docs/domains/", "docs/guidelines/" )
_OWN_DOC = "docs/structure.md"

# Why something stays in its former place.
_KEPT_NOTE = "holds the operator's own text"
_KEPT_LOOSE = "is no request"
_KEPT_LINK = "is a symbolic link"
_KEPT_TAKEN = "the new place is taken"
_KEPT_LOOSE_MIRROR = "belongs to no mirrored unit"

# The line that marks the counted section of a requests folder's note, as the former owner and the new one spell it.
_OLD_SECTION_TAG = "#protected/spec/summary"
_NEW_SECTION_TAG = "#protected/pilot/summary"
# The line that marks a section some other plugin owns.
_FOREIGN_SECTION_RE = re.compile(r"#protected/\S+")
# The parts of the former folder note a machine wrote: the counted region, and the lines around it.
_STATS_RE = re.compile(r"<!-- spec:stats:start -->.*?<!-- spec:stats:end -->", re.DOTALL)
_STATS_START = "<!-- spec:stats:start -->"
_SHIPPED_LINES = frozenset({
    _STATS_START,
    "<!-- Body below is operator-zone. The plugin owns only the # Summary section above. -->",
    "Vault-wide request intake inbox.",
})
_HEADING = "# "
# A line that explains a counted section; the plugin that owns the section replaces whatever stands in its place.
_EXPLAINER_RE = re.compile(r"\*[^*].*\*|<!--(?!\s*spec:).*-->")
# A frontmatter line as the plugins write it: a fence, the description as shipped, an icon, or a key of the specs
# plugin.
_PLUGIN_LINE_RE = re.compile(
    r"|---|description: *([\"']?)_TBD — operator-edited description of [^_]*_\1"
    r"|iconize_(icon|color): *\S+|spec_\w+:[^#]*")


# ----------------------------------------------------------------------------------------
class Move(NamedTuple):
  """
  One document that changes its place.

  Attributes:
    note: The note's path before and after the move.
    folder: The path of the folder that moves along, before and after; None when the note moves alone.
  """

  # The note before and after the move
  note: tuple[Path, Path]
  # The folder that moves along, before and after; None when the note moves alone
  folder: tuple[Path, Path] | None


# ----------------------------------------------------------------------------------------
class FilePlan:
  """
  Everything the migration moves in one project, worked out from the disk as it stands.

  Guarantees:
    - Nothing that exists is ever overwritten: every new place in the plan was free when the plan was made, no two
      moves of the plan share one, and whatever has no free place is named among the kept instead of being moved.

  Attributes:
    settings_root: The settings root of the project, resolved.
    requests: The moves of requests.
    others: The moves of the requests folder's note and of the upstream mirror.
    retired: The former folder note the new one replaces; None when there is none to delete.
    kept: What stays in its former place, each path with the reason.
  """

  # Contract:
  # Nothing that exists is ever overwritten: every new place in the plan was free when the plan was made, no two
  # moves of the plan share one, and whatever has no free place is named among the kept instead of being moved.

  def __init__(self, settings_root: Path) -> None:
    """
    Work out the moves of a project, changing nothing.

    Guarantees:
      - Nothing that exists is ever overwritten: every new place in the plan was free when the plan was made, no two
        moves of the plan share one, and whatever has no free place is named among the kept.

    Args:
      settings_root: The settings root of the project, resolved.

    Raises:
      OSError: When a folder or a note cannot be read.
      pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
      pilot_paths.SettingsError: When the settings file does not read as a JSON object.
    """
    # the project and the former places
    self.settings_root = settings_root
    self._content_root = pilot_paths.spec_content_root(settings_root)
    self._old_requests = self._content_root / pilot_requests.REQUESTS_DIR
    self._new_mirror, self._old_mirror = pilot_upstream_config.mirror_dirs(settings_root)

    # what the walk below finds
    self.requests: list[Move] = []
    self.others: list[Move] = []
    self.retired: Path | None = None
    self.kept: list[tuple[Path, str]] = []

    # the names given out in this plan, by the folder they are given in
    self._given: dict[Path, set[str]] = {}

    # both parts of the plugin's folder
    self._plan_requests()
    self._plan_mirror()


  @property
  def moves(self) -> list[Move]:
    """
    Every move of the plan.
    """
    return [ *self.requests, *self.others ]


  @property
  def is_empty(self) -> bool:
    """
    Whether the files of the project are in their new places already.

    Raises:
      OSError: When a former folder, the new folder's note or a request cannot be read.
    """
    return not self.moves and self.retired is None and self._find_old_tag() is None \
        and not self._find_emptied() and not self._is_count_due()


  def _plan_requests(self) -> None:
    """
    Plan the moves of the requests folder and its archive.

    Raises:
      OSError: When a folder or a note cannot be read.
    """

    # Domain(pilot.requests):
    # # Where the requests of a migrated project go
    # Requests used to lie in the spec catalog. The migration takes each one to the requests folder outside it, in
    # the form it has: a single file, or a folder with everything attached. An archived request goes to the new
    # archive, and so does a request that is closed already but was never archived, so the new folder shows only the
    # requests that still wait for work. When the new place already holds the name, the request gets the first free
    # number after it; nothing that lies there is replaced. Files nobody can attribute to a request stay where they
    # are.

    old = self._old_requests
    new = pilot_requests.requests_dir(self.settings_root)

    # guard: a catalog configured over the plugin's own folder has its requests in place
    if old == new or not old.is_dir():
      return

    # the archive first, so its names stay and a closed request joining it takes the number
    old_archive, new_archive = pilot_requests.archive_of(old), pilot_requests.archive_of(new)
    for note in pilot_requests.list_requests(old_archive):
      self._place_request(note, old_archive, new_archive)
    for note in pilot_requests.list_requests(old):
      is_closed = _read_values(note).get(pilot_keys.DocKey.REQUEST_STATUS) in pilot_keys.RequestStatus.TERMINAL
      self._place_request(note, old, new_archive if is_closed else new)
    self._plan_folder_note(old / pilot_requests.REQUESTS_NOTE, new / pilot_requests.REQUESTS_NOTE)

    # what belongs to no request stays, and the operator is told
    self.kept += [ ( folder, _KEPT_LOOSE ) for shelf in ( old, old_archive )
                   for folder in pilot_requests.list_noteless_folders(shelf) ]
    self.kept += [ ( entry, _KEPT_LOOSE ) for shelf in ( old, old_archive ) for entry in _list_dir(shelf)
                   if entry.is_file() and ( entry.suffix != pilot_keys.MD_SUFFIX
                                            or entry == old_archive / f"{old_archive.name}{pilot_keys.MD_SUFFIX}" ) ]


  def _place_request(self, note: Path, shelf: Path, target: Path) -> None:
    """
    Plan the move of one request.

    Args:
      note: The request's markdown file.
      shelf: The folder the request lies in, its own folder aside.
      target: The folder it goes to.

    Raises:
      OSError: When a folder cannot be read.
    """
    # a file request moves alone, or with the folder its experts left beside it
    is_folder = note.parent != shelf
    beside = note.with_suffix("")
    is_companion = not is_folder and beside != pilot_requests.archive_of(shelf) and beside.is_dir() \
        and not ( beside / note.name ).is_file()
    source = note.parent if is_folder else beside if is_companion else None

    # guard: what a link points to is not this folder's to move
    if note.is_symlink() or ( source is not None and source.is_symlink() ):
      self.kept.append(( note, _KEPT_LINK ))
      return

    # a name is taken by whatever lies there, by this plan, and by a document inside the folder that moves along
    given = self._given.setdefault(target, set())
    inside = { entry.stem for entry in _list_dir(source)
               if entry.suffix.lower() == pilot_keys.MD_SUFFIX and entry != note } if source else set()
    name = pilot_requests.pick_free_name(target, note.stem, held = frozenset(given | inside))
    given.add(name)
    place = ( target / name if is_folder else target ) / f"{name}{pilot_keys.MD_SUFFIX}"
    self.requests.append(Move(( note, place ), None if source is None else ( source, target / name )))


  def _plan_folder_note(self, old: Path, new: Path) -> None:
    """
    Plan what becomes of the former folder note.

    Args:
      old: The former note.
      new: The note of the new folder.

    Raises:
      OSError: When the former note cannot be read.
    """
    # guard: the project never had the note
    if not old.is_file():
      return

    # the first note in the new folder is the former one itself; one that is there already stays
    if not os.path.lexists(new):
      self.others.append(Move(( old, new ), None))
    elif _has_operator_text(old):
      self.kept.append(( old, _KEPT_NOTE ))
    else:
      self.retired = old


  def _plan_mirror(self) -> None:
    """
    Plan the moves of the upstream mirror.

    Raises:
      OSError: When a folder or a note cannot be read.
      pilot_paths.SettingsError: When the settings file does not read as a JSON object.
    """

    # Domain(pilot.upstream):
    # # Which folders of the former mirror move
    # The mirror used to lie in a folder at the root of the project, where a project may keep code of its own under
    # the same name. Only what the mirror made is moved: the folder of each source the settings name, or that carries
    # the note of a source. Any other folder there belongs to the project. When the new place already holds a part of
    # a source, only the parts it lacks are moved, and the rest stays and is reported.

    # guard: the project never mirrored a source
    if not self._old_mirror.is_dir():
      return
    keys = pilot_upstream_config.source_keys(pilot_upstream_config.load_config(self.settings_root))
    sources = [ folder for folder in _list_dir(self._old_mirror)
                if folder.is_dir() and ( folder.name in keys or _is_source(folder) ) ]
    for folder in sources:
      self._place_mirrored(folder, self._new_mirror / folder.name)

    # the mirror's own note goes with the sources
    note = self._old_mirror / f"{self._old_mirror.name}{pilot_keys.MD_SUFFIX}"
    if ( sources or keys ) and note.is_file():
      self._place_note(note, self._new_mirror / note.name)


  def _place_mirrored(self, folder: Path, target: Path) -> None:
    """
    Plan the move of one folder of the mirror, or of the parts of it that find a free place.

    Args:
      folder: The folder.
      target: The place it had in the new mirror.

    Raises:
      OSError: When a folder or a note cannot be read.
    """
    note = folder / f"{folder.name}{pilot_keys.MD_SUFFIX}"

    # guard: what a link points to is not the mirror's to move
    if folder.is_symlink():
      self.kept.append(( folder, _KEPT_LINK ))
      return

    # a folder with its note moves whole into a free place
    if note.is_file() and not os.path.lexists(target):
      self.others.append(Move(( note, target / note.name ), ( folder, target )))
      return

    # guard: a unit is one whole, and the new mirror has it already
    if _read_values(note).get(pilot_keys.DocKey.ROLE) == pilot_keys.DocRole.UPSTREAM_UNIT:
      self.kept.append(( folder, _KEPT_TAKEN ))
      return

    # otherwise each part looks for its own place
    for entry in _list_dir(folder):
      if entry.is_dir():
        self._place_mirrored(entry, target / entry.name)
      elif entry == note:
        self._place_note(note, target / note.name)
      else:
        self.kept.append(( entry, _KEPT_LOOSE_MIRROR ))


  def _place_note(self, note: Path, target: Path) -> None:
    """
    Plan the move of a note that takes no folder along.

    Args:
      note: The note.
      target: Its new place.
    """
    if os.path.lexists(target):
      self.kept.append(( note, _KEPT_TAKEN ))
    else:
      self.others.append(Move(( note, target ), None))


  def relink(self) -> tuple[dict[Path, str], list[Path]]:
    """
    Rewrite the links that lead to the moved files from documents the specs plugin does not walk.

    Writes nothing.

    Returns:
      The new text of each such document that stays where it is, and the documents that link to a moved file but may
      not be rewritten by a migration.

    Raises:
      OSError: When a document cannot be read.
      pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
    """
    # guard: nothing moves, so no link breaks
    if not self.moves and self.retired is None:
      return {}, []
    root = self.settings_root
    roots = ( root, self._content_root )
    places = dict([ move.note for move in self.moves ] + [ move.folder for move in self.moves if move.folder ])
    gone = {} if self.retired is None else {
        self.retired: pilot_requests.requests_dir(root) / pilot_requests.REQUESTS_NOTE }
    everything = LinkMap(root, roots, { **gone, **places })

    # the plugin's own notes and the documents a migration may write
    linked = [ root / rel for rel in pilot_linked.collect(root) ]
    texts = _rewrite_all(( *linked, *( doc for doc in self._docs() if self._is_own_doc(doc) ) ), everything)

    # the specs plugin rewrites the catalog for what moves; for the note that is replaced nobody does
    if gone:
      texts |= _rewrite_all(( doc for doc in self._catalog() if doc != self.retired ), LinkMap(root, roots, gone))
    stale = _rewrite_all(( doc for doc in self._docs() if not self._is_own_doc(doc) ), everything)
    return texts, sorted(stale)


  def _is_own_doc(self, doc: Path) -> bool:
    """
    Tell whether a migration step may write a document of the documentation tree.

    Args:
      doc: The document.

    Returns:
      True for the generated and the plugin-owned parts of the tree.
    """
    rel = doc.relative_to(self.settings_root).as_posix()
    return rel == _OWN_DOC or rel.startswith(_OWN_DOCS)


  def _docs(self) -> Iterator[Path]:
    """
    Walk the documentation tree outside the spec catalog.

    Yields:
      Each markdown file outside hidden folders.
    """
    yield from ( doc for doc in _walk_markdown(self.settings_root / _DOCS_DIR)
                 if not doc.is_relative_to(self._content_root) )


  def _catalog(self) -> Iterator[Path]:
    """
    Walk the spec catalog.

    Yields:
      Each markdown file outside hidden folders, a request's attachments left out.
    """
    notes = { move.note[0] for move in self.requests }
    folders = [ move.folder[0] for move in self.requests if move.folder ]
    yield from ( doc for doc in _walk_markdown(self._content_root)
                 if doc in notes or not any(doc.is_relative_to(folder) for folder in folders) )


  def run(self) -> list[str]:
    """
    Make the moves, every link following.

    Guarantees:
      - A run that fails or is stopped before the files have moved leaves every file as it was. One that is stopped
        after leaves a project whose next plan holds the rest.

    Notes:
      - Deletes the replaced former folder note and the former folders that hold no file any more.
      - Gives the new requests folder's note fresh counters; the answer does not name that note.

    Returns:
      The rewritten documents, relative to the settings root, at their places after the move.

    Raises:
      RuntimeError: When the specs plugin cannot be found, refuses the moves or fails.
      OSError: When a file cannot be read or written.
      pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
      WorkerTerminated: When the worker was asked to stop.
    """

    # Contract:
    # A run that fails or is stopped before the files have moved MUST leave every file as it was. One that is stopped
    # after MUST leave a project whose next plan holds the rest.

    texts, _stale = self.relink()
    cli = pilot_paths.require_plugin_cli(_SPECS_CLI, self.settings_root) if self.moves else None

    # the documents outside the catalog go first: once the files have moved, nobody could tell where their links led
    before: dict[Path, bytes] = {}
    try:
      for doc, text in texts.items():
        with TerminationHold.hold():
          before[doc] = doc.read_bytes()
          pilot_paths.write_text_atomic(doc, text)
      answer = self._move(cli) if cli is not None else []
    # waiver: broad catch -- a stop of any kind must take the rewritten links back; the error is re-raised unchanged
    except BaseException:
      # a stop that came after the specs plugin had finished finds the files moved, and the links are right as they
      # are
      with TerminationHold.hold():
        if all(move.note[0].is_file() for move in self.moves):
          for doc, content in before.items():
            doc.write_bytes(content)
      raise

    # the replaced note and the counters first: an emptied folder left behind tells the next run that they are due
    if self.retired is not None:
      self.retired.unlink()
    self._renew_note()
    self._drop_empty()
    moved = { doc: _follow(doc, self.moves) for doc in texts }
    return sorted({ *answer, *( doc.relative_to(self.settings_root).as_posix() for doc in moved.values() ) })


  def _move(self, cli: Path) -> list[str]:
    """
    Hand the moves to the specs plugin.

    Args:
      cli: The specs plugin's CLI.

    Returns:
      The documents it rewrote, as it names them.

    Raises:
      RuntimeError: When the plugin refuses the moves, fails or gives no readable answer.
      WorkerTerminated: When either process was asked to stop.
      OSError: When the plugin's process cannot be started.
    """
    # every path is named from the settings root
    def rel(pair: tuple[Path, Path]) -> list[str]:
      return [ path.relative_to(self.settings_root).as_posix() for path in pair ]

    # the specs plugin makes all the moves or none
    order = { "moves": [ { "note": rel(move.note), "folder": rel(move.folder) if move.folder else None }
                         for move in self.moves ] }
    done = run_child([ sys.executable, str(cli), _MOVE_VERB, _CWD_FLAG, str(self.settings_root) ],
                     cwd = self.settings_root, input_text = json.dumps(order, ensure_ascii = False))

    # guard: a child that was asked to stop has put everything back
    if done.returncode == pilot_keys.EXIT_TERMINATED:
      raise WorkerTerminated(f"{_MOVE_VERB} was terminated")

    # guard: a refusal moved nothing
    if done.returncode != 0:
      tail = ( done.stdout.strip() or done.stderr.strip() )[-_ERROR_TAIL:]
      raise RuntimeError(f"{_SPECS_CLI} {_MOVE_VERB} exit={done.returncode}: {tail}")
    try:
      relinked = json.loads(done.stdout)[_RELINKED]
    except ( ValueError, KeyError, TypeError ) as error:
      raise RuntimeError(f"{_SPECS_CLI} {_MOVE_VERB} gave no readable answer: "
                         f"{done.stdout[-_ERROR_TAIL:]}") from error
    return [ str(path) for path in relinked ]


  def _drop_empty(self) -> None:
    """
    Remove the former folders the moves have emptied.

    Raises:
      OSError: When a folder cannot be read or removed.
    """
    # every folder something was taken from, up to the former place itself
    former = ( self._old_requests, self._old_mirror )
    taken = [ move.folder[0] if move.folder else move.note[0] for move in self.moves ]
    folders = { parent for path in taken for parent in path.parents
                if any(parent.is_relative_to(place) for place in former) }

    # and what an earlier run emptied and did not get to remove
    folders.update(self._find_emptied())

    # the deepest first, so a folder that held only emptied ones goes too
    for folder in sorted(folders, key = lambda path: len(path.parts), reverse = True):
      if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()


  def _find_emptied(self) -> list[Path]:
    """
    Find the former folders that hold no file at any depth.

    Returns:
      The folders still there, each one inside another included; a folder that holds a hidden file is not empty.

    Raises:
      OSError: When the settings file or a folder cannot be read.
      pilot_paths.SettingsError: When the settings file does not read as a JSON object.
    """
    # the former intake, unless the project already keeps it where this plugin does
    places = [ self._old_requests ]
    if self._old_requests == pilot_requests.requests_dir(self.settings_root):
      places = []

    # its archive may be emptied while a file still keeps the folder above
    places += [ pilot_requests.archive_of(place) for place in places ]

    # a folder of the former mirror counts when the settings name its source or the new mirror holds it already; any
    # other one there is the project's own
    keys = { *pilot_upstream_config.source_keys(pilot_upstream_config.load_config(self.settings_root)),
             *( entry.name for entry in _list_dir(self._new_mirror) if entry.is_dir() ) }
    places += [ self._old_mirror / key for key in keys ]

    # the mirror's own folder goes only when nothing but those folders is in it
    if keys and self._old_mirror.is_dir() and keys.issuperset(os.listdir(self._old_mirror)):
      places.append(self._old_mirror)

    # a place that still holds a file anywhere is left whole, so nothing inside a folder that stays is touched
    return [ Path(current) for place in places if place.is_dir() and not place.is_symlink() and _is_hollow(place)
             for current, _dirs, _files in os.walk(place) ]


  def _is_count_due(self) -> bool:
    """
    Tell whether an earlier run may have stopped before it counted the moved requests.

    Returns:
      True when the former folder is still there and the new folder's note counts wrong.

    Raises:
      OSError: When a file cannot be read.
    """
    folder = pilot_requests.requests_dir(self.settings_root)

    # guard: without the former folder nothing was left unfinished; the counters are the business of the next request
    if self._old_requests == folder or not self._old_requests.is_dir():
      return False

    # counters that cannot be rendered now would not be rendered by a run either
    try:
      return pilot_stats.refresh_text(folder) is not None
    except ( RuntimeError, ValueError ):
      return False


  def _find_old_tag(self) -> str | None:
    """
    Read the new folder's note when its counted section still names the former owner.

    Returns:
      The note's text with the section named after this plugin; None when there is nothing to change.

    Raises:
      OSError: When the note is there but cannot be read.
    """
    note = pilot_requests.requests_dir(self.settings_root) / pilot_requests.REQUESTS_NOTE

    # guard: no note, or one that is no text, has no such section
    try:
      text = pilot_paths.read_text(note)
    except ( FileNotFoundError, UnicodeDecodeError ):
      return None
    lines = pilot_frontmatter.split_lines(text, keepends = True)
    renamed = "".join(line.replace(_OLD_SECTION_TAG, _NEW_SECTION_TAG) if line.strip() == _OLD_SECTION_TAG else line
                      for line in lines)
    return None if renamed == text else renamed


  def _renew_note(self) -> None:
    """
    Give the new folder's note its owner's mark and fresh counters.

    Raises:
      OSError: When a file cannot be read or written.
    """
    folder = pilot_requests.requests_dir(self.settings_root)
    note = folder / pilot_requests.REQUESTS_NOTE
    if ( text := self._find_old_tag() ) is not None:
      pilot_paths.write_text_atomic(note, text)

    # guard: counters that cannot be rendered now are rendered when the next request opens or closes
    try:
      counted = pilot_stats.refresh_text(folder)
    except ( RuntimeError, ValueError ):
      return
    if counted is not None:
      pilot_paths.write_text_atomic(note, counted)


def _follow(path: Path, moves: list[Move]) -> Path:
  """
  Name the place a document has after the moves.

  Args:
    path: The document before them.
    moves: The moves.

  Returns:
    The document after them.
  """
  # its own move when it is a note that moves, else the move of the folder around it
  for move in moves:
    if path == move.note[0]:
      return move.note[1]
  return next(( move.folder[1] / path.relative_to(move.folder[0]) for move in moves
                if move.folder and path.is_relative_to(move.folder[0]) ), path)


def _rewrite_all(docs: Iterator[Path] | tuple[Path, ...], links: LinkMap) -> dict[Path, str]:
  """
  Point the links of several documents at the new places.

  Args:
    docs: The documents.
    links: The moves.

  Returns:
    The new text of each document that changes.

  Raises:
    OSError: When a document is there but cannot be read.
  """
  changed: dict[Path, str] = {}
  for doc in docs:
    # guard: a file that is no text, or a link to nowhere, carries no link
    try:
      text = pilot_paths.read_text(doc)
    except ( UnicodeDecodeError, FileNotFoundError ):
      continue
    if ( new_text := links.relink(text, doc) ) != text:
      changed[doc] = new_text
  return changed


def _walk_markdown(root: Path) -> Iterator[Path]:
  """
  Walk the markdown files below a folder.

  Args:
    root: The folder; one that does not exist holds nothing.

  Yields:
    Each file outside hidden folders, in a stable order.
  """
  for current, dirs, files in os.walk(root):
    dirs[:] = sorted(name for name in dirs if not name.startswith(pilot_keys.HIDDEN_PREFIX))
    yield from ( Path(current) / name for name in sorted(files) if name.endswith(pilot_keys.MD_SUFFIX) )


def _list_dir(folder: Path) -> list[Path]:
  """
  List what lies directly in a folder.

  Args:
    folder: The folder; one that does not exist holds nothing.

  Returns:
    The entries that are not hidden, ordered by name.

  Raises:
    OSError: When an existing folder cannot be read.
  """
  # guard: nothing lies in a folder that is not there
  if not folder.is_dir():
    return []
  return [ folder / name for name in sorted(os.listdir(folder)) if not name.startswith(pilot_keys.HIDDEN_PREFIX) ]


def _is_hollow(folder: Path) -> bool:
  """
  Tell whether a folder holds nothing but folders.

  Args:
    folder: The folder.

  Returns:
    True when no file and no symbolic link lies in it at any depth.
  """
  return not any(files or any(( Path(current) / name ).is_symlink() for name in dirs)
                 for current, dirs, files in os.walk(folder))


def _read_values(note: Path) -> dict:
  """
  Read the frontmatter of a note that may be missing or no text.

  Args:
    note: The note.

  Returns:
    Its scalars; empty when there is nothing to read.

  Raises:
    OSError: When the note is there but cannot be read.
  """
  try:
    return pilot_frontmatter.parse(pilot_paths.read_text(note))[0]
  except ( FileNotFoundError, UnicodeDecodeError ):
    return {}


def _is_source(folder: Path) -> bool:
  """
  Tell whether a folder of the former mirror carries the note of a source.

  Args:
    folder: The folder.

  Returns:
    True when it does; False for any other folder, one whose note is no text included.

  Raises:
    OSError: When the folder's note cannot be read.
  """
  try:
    return pilot_upstream_config.is_source_dir(folder)
  except UnicodeDecodeError:
    return False


def _has_operator_text(note: Path) -> bool:
  """
  Tell whether the former folder note holds anything a person wrote.

  Args:
    note: The note.

  Returns:
    True when a line is left after everything a plugin writes there is taken away, when the frontmatter
    holds something a person put there, and for a note that is no text.

  Raises:
    OSError: When the note cannot be read.
  """
  try:
    text = pilot_paths.read_text(note)
  except UnicodeDecodeError:
    return True
  _values, end = pilot_frontmatter.parse(text)

  # anything in the frontmatter that no plugin writes is the operator's
  if any(not _PLUGIN_LINE_RE.fullmatch(line.rstrip()) for line in text[:end].splitlines()):
    return True

  # a section another plugin marked as its own is not the operator's; the counted section ends where its shipped
  # lines end, because the operator writes right below it
  is_foreign = False
  lines = [ line.strip() for line in _STATS_RE.sub(_STATS_START, text[end:]).splitlines() if line.strip() ]
  for index, line in enumerate(lines):
    tag = lines[index + 1] if index + 1 < len(lines) else ""
    if line.startswith(_HEADING):
      is_foreign = bool(_FOREIGN_SECTION_RE.fullmatch(tag)) and tag != _OLD_SECTION_TAG
      if is_foreign or tag == _OLD_SECTION_TAG:
        continue

    # the line right under the counted section's tag is its explainer, in whatever language it was written
    is_explainer = index > 0 and lines[index - 1] == _OLD_SECTION_TAG and bool(_EXPLAINER_RE.fullmatch(line))
    if not is_foreign and not is_explainer and line != _OLD_SECTION_TAG and line not in _SHIPPED_LINES:
      return True
  return False
