"""
The carrying out of one decision in the catalog, and the `lazycortex-specs enact-decision` verb over it.

A decision comes from a document its caller owns. It registers products, scaffolds assets and records the document
as a source on assets that already exist; the document itself may move, and everything lands in one commit.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterable, Mapping, Sequence


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_shelves  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_types  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from catalog_move import Relocation  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import iconize_inline  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from json_input import JsonInput, JsonInputError, resolve_inside, spell_path  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from linked_documents import LinkedDocumentsError  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from move_documents import DocumentMoveError, DocumentMoves, read_relocation  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from product_spawn import (  # noqa: E402
    COMMITTED_KEY, CWD_FLAG, DECODE_ERRORS, EXIT_TERMINATED, OUTCOME_KEY, OUTCOME_SUCCESS, SETTINGS_REL, SPECS_CLI,
    ProductSpawner, SourceLink, commit_or_exit, require_spec_path, resolve_core, resolve_sibling_cli,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import scaffold_asset  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from scaffold_asset import exit_logical  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from source_attribution import FolderNote, SourceAttribution, parse_frontmatter, set_fm_list  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import (  # noqa: E402  # pylint: disable=import-error,wrong-import-position
    BOOL_TRUE,
    Gate,
    HaltReason,
    JobMarker,
    LEVEL_ROLES,
    LevelDoc,
    PlanReview,
    SpecHaltKey,
    SpecTargetsKey,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_paths import read_text, require_valid_settings, spec_content_root, write_text_atomic  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from termination_hold import TerminationHold, WorkerTerminated  # noqa: E402


# The settings section holding the product registry, and a record's spec directory.
_PRODUCTS = "products"
_SPEC_PATH = "spec_path"
_NO_PRODUCTS = "no products registered in lazy.settings.json; cannot resolve spawn target"

_MD_SUFFIX = ".md"
_GIT = "git"
# The asset type whose design cascades onto other assets.
_CHANGE_KIND = "change"
# What a frontmatter block of a document without one starts from.
_EMPTY_FRONTMATTER = "---\n---\n"

# The scaffolder's flag naming the folder an asset lands in, and its result key listing the container notes.
_PATH_FLAG = "--path"
_CONTAINERS_KEY = "containers"

# The plugin whose CLI opens and stops reviews.
_REVIEW_CLI = "lazycortex-review"
# The seconds the best-effort review stop may run.
_REVIEW_STOP_TIMEOUT_S = 60
# The substring by which a review start on an open review is told from a failure.
_ALREADY_MARK = "already"

# The path segments that name no entry of their own.
_STEP_PARTS = ( "", ".", ".." )

# The error category of a failure the input did not cause.
_CAT_TECHNICAL = "technical"


# ----------------------------------------------------------------------------------------
class _Field:
  """
  Fields of the verb's input.

  Attributes:
    DOCUMENT: The document the decision comes from.
    MOVE: The document's way to its new place.
    NOTE: The document's new path, inside `move`.
    FOLDER: The folder that moves along, before and after, inside `move`.
    TITLE: The text the document's link is shown under.
    TEXT: The whole new text of the document, or of a further file.
    SUBJECT: The commit subject.
    AUTHOR_NAME: The git author name of the commit.
    AUTHOR_EMAIL: The git author email of the commit.
    PRODUCTS: The products to register.
    KEY: A product's compound-key.
    PATH: The path of a product, of an asset's folder or of a further file.
    SPAWNS: The assets to create.
    TYPE: An asset's type.
    SLUG: An asset's name.
    PRODUCT: The product an asset lands in.
    TARGETS: The assets a change cascades onto.
    ATTACHES: The assets that take the document as a source.
    TARGET: An asset or level document that takes it.
    DROP: The sibling documents deleted from an asset.
    REFERENCES: The assets the document only refers to.
    LINKS_MARKER: The text whose line lists what was touched.
    WRITES: Further files of the same commit.
  """

  # The document the decision comes from.
  DOCUMENT = "document"
  # The document's way to its new place.
  MOVE = "move"
  # The document's new path, inside `move`.
  NOTE = "note"
  # The folder that moves along, before and after, inside `move`.
  FOLDER = "folder"
  # The text the document's link is shown under.
  TITLE = "title"
  # The whole new text of the document, or of a further file.
  TEXT = "text"
  # The commit subject.
  SUBJECT = "subject"
  # The git author name of the commit.
  AUTHOR_NAME = "author_name"
  # The git author email of the commit.
  AUTHOR_EMAIL = "author_email"
  # The products to register.
  PRODUCTS = "products"
  # A product's compound-key.
  KEY = "key"
  # The path of a product, of an asset's folder or of a further file.
  PATH = "path"
  # The assets to create.
  SPAWNS = "spawns"
  # An asset's type.
  TYPE = "type"
  # An asset's name.
  SLUG = "slug"
  # The product an asset lands in.
  PRODUCT = "product"
  # The assets a change cascades onto.
  TARGETS = "targets"
  # The assets that take the document as a source.
  ATTACHES = "attaches"
  # An asset or level document that takes it.
  TARGET = "target"
  # The sibling documents deleted from an asset.
  DROP = "drop"
  # The assets the document only refers to.
  REFERENCES = "references"
  # The text whose line lists what was touched.
  LINKS_MARKER = "links_marker"
  # Further files of the same commit.
  WRITES = "writes"


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class ProductTarget:
  """
  One product a decision registers.

  Attributes:
    key: The product's compound-key.
    spec_path: The product's spec directory, relative to the content root.
  """

  key: str
  spec_path: str


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class SpawnTarget:
  """
  One asset a decision creates.

  Attributes:
    kind: The asset type.
    slug: The asset's name.
    product: The product it lands in; None picks the first top-level one.
    path: The folder it lands in, relative to the product; empty picks the type's own.
    targets: The product-relative paths of the assets a change cascades onto; read for a change alone.
  """

  kind: str
  slug: str
  product: str | None = None
  path: str = ""
  targets: Sequence[str] = ()


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class AttachTarget:
  """
  One existing asset or level document a decision adds its document to as a source.

  Attributes:
    target: The repo-relative path of the asset's folder-note or of the level document.
    drop: The sibling documents deleted from the asset, by bare filename.
  """

  target: str
  drop: Sequence[str] = ()


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class FileWrite:
  """
  One more file written in the commit of a decision.

  Attributes:
    path: The file.
    text: Its whole new text, with its links as they lead before the decision's document moves.
  """

  path: Path
  text: str


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class Decision:
  """
  Everything one pass carries out.

  Attributes:
    title: The text the document's link is shown under.
    text: The document's new text, its links written as they lead from its present place.
    subject: The commit subject.
    move: The document's way to its new place; None leaves it where it is.
    products: The products registered.
    spawns: The assets created.
    attaches: The assets and level documents that take the document as a source.
    references: The repo-relative folder-notes of the assets the document only refers to.
    links_marker: The text in the document whose line lists what the pass touched; None when none does.
    writes: Further files of the same commit.
  """

  title: str
  text: str
  subject: str
  move: Relocation | None = None
  products: Sequence[ProductTarget] = ()
  spawns: Sequence[SpawnTarget] = ()
  attaches: Sequence[AttachTarget] = ()
  references: Sequence[str] = ()
  links_marker: str | None = None
  writes: Sequence[FileWrite] = ()


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class _PlannedAttach:
  """
  One attach target that passed every check.

  Attributes:
    attach: The target as the decision names it.
    path: The level document or the asset's folder-note it resolved to.
    is_level: Whether it is a level document.
  """

  attach: AttachTarget
  path: Path
  is_level: bool


# ----------------------------------------------------------------------------------------
class DecisionEnactor:
  """
  Worker that carries out one decision in the catalog, from its document through to one commit.

  Responsibilities:
    - Move the document, with every link to it following, and put it back when the pass does not reach its commit.
    - Register the products, scaffold the assets and record the document on the assets that exist.
    - Open a review cycle on every document it populates and commit everything at once.

  Subclassing:
    - Override `_prepare_commit` to refresh files of one's own that belong in the same commit.

  Attributes:
    document: Absolute path of the document the decision comes from, at its present place.
    settings_root: Directory whose `.claude/lazy.settings.json` configures the catalog.
    repo: Root of the checkout the catalog lies in.
    author_name: Git author name used for the commit.
    author_email: Git author email used for the commit.
    specs_cli: Resolved path to the sibling `lazycortex-specs` CLI.
    review_cli: Resolved path to the sibling `lazycortex-review` CLI.
    links: Repo-relative wikilink targets of everything the pass touched, in the order it was carried out.
    populated_docs: Docs whose attribution changed during this run.
    spawn_folder_notes: Folder-notes of the assets the decision created.
    spawn_container_notes: Container notes the scaffolder seeded or whose content it changed.
    attach_folder_notes: Folder-notes of the existing assets that took the document as a source.
    warnings: Non-fatal issues collected during this run.
    dropped_docs: Sibling documents deleted from disk by an attach during this run; those still
      tracked by git are staged in the run's single commit.
    cancelled_assets: Folders of attached assets whose live expert job a drop cancelled during this
      run without deleting any of their documents.
    has_committed: Whether the pass made a commit.
  """

  # Contract:
  # Every path a `_prepare_commit` override returns joins the commit of the pass, so an override MUST return each
  # file it has written.

  def __init__(self, *, document: Path, settings_root: Path, author_name: str, author_email: str) -> None:
    """
    Construct a worker scoped to one document.

    Args:
      document: Absolute path of the document the decision comes from.
      settings_root: Directory whose `.claude/lazy.settings.json` configures the catalog.
      author_name: Git author name for the commit.
      author_email: Git author email for the commit.

    Raises:
      SystemExit: When no lookup stage can find the `lazycortex-specs` or `lazycortex-review`
        sibling CLI.
    """
    self.document = document
    self.settings_root = settings_root
    self.repo = spec_locator.query_checkout_toplevel(settings_root)
    self.author_name = author_name
    self.author_email = author_email
    self.specs_cli = resolve_sibling_cli(SPECS_CLI, self.repo)
    self.review_cli = resolve_sibling_cli(_REVIEW_CLI, self.repo)
    self.links: list[str] = []
    self.populated_docs: list[Path] = []
    self.spawn_folder_notes: list[Path] = []
    self.spawn_container_notes: list[Path] = []
    self.attach_folder_notes: list[Path] = []
    self.warnings: list[str] = []
    self.dropped_docs: list[Path] = []
    self.cancelled_assets: set[Path] = set()
    self.has_committed = False
    self._products = ProductSpawner(self.repo, self.settings_root, self.specs_cli)
    self._product_folders: list[Path] = []
    self._extra_files: list[Path] = []
    self._overwritten: dict[Path, bytes | None] = {}
    self._made_folders: list[Path] = []
    self._relocation: Relocation | None = None
    self._relinked_docs: list[Path] = []
    self._is_settled = False

  def enact(self, decision: Decision) -> None:
    """
    Carry out one decision in one pass and one commit.

    Guarantees:
      - The document lies at its new place in the same commit as the rest of the pass, and every link to it that the
        pass writes names that place.
      - A pass that raises before its commit leaves the document at its original path with its original bytes, and
        every file of `writes` as it was.
      - Every product is validated before the first is registered, against the registry, the disk and the other
        products of the decision, and an enclosing product is registered before the products nested in it.
      - Every attach and reference target is resolved and checked before any document is dropped or any
        expert job cancelled; a refusal aborts the run with no attached asset touched. Assets the same decision
        spawns are created before the checks and are not covered.
      - Cancelled and halted refusals apply to attach targets only; a reference target must merely resolve, and
        nothing on the referenced asset is touched.
      - A name to drop is refused when it is not a bare sibling filename (a path separator or `:` in it
        included) or when it names the asset's status note or start document, in any letter case. A name that
        passes this rule but cannot be deleted, such as a folder, is not refused up front; the drop halts that
        asset when the document survives.
      - An attach onto a level document that names anything to drop is refused up front, with nothing
        dropped or cancelled on any attached asset.
      - Every attach target's documents are dropped before any target is attributed to the document, so a
        failed drop leaves no start document attributed, neither on disk nor in a halt commit.
      - Once the drop of an attach asset has completed having deleted one of its documents or cancelled its
        live expert job, a later failure of any kind halts each such asset with `PLAN_DROP_PARTIAL` and then
        propagates unchanged. The halt of an asset whose own folder lost documents carries its deleted paths;
        an asset whose job was cancelled while none of its documents was deleted is halted with none. This
        includes a failure inside one asset's own drop after its first deletion: that asset is
        halted once, by this handler, with its already-deleted paths; the drop halts the asset itself only when
        nothing of it was deleted yet.
      - An asset is never halted for the deletions of an outer or nested asset.
      - Settings that exist but cannot be read as a JSON object refuse the pass before anything is written.
      - A spawn whose type is a level role, `product` or `catalog`, refuses the pass before anything is written, even
        when a product declares an asset type of that name.

    Args:
      decision: What the pass carries out.

    Raises:
      SystemExit: On any logical refusal — a marker the text does not hold, a move that cannot be made, documents
        linking in from outside that cannot be listed, a spawn of a level role, an unresolvable or refused
        target, a refused product, a failed sibling CLI, a named sibling that survives its deletion, a failed review
        opening or a failed commit — carrying a JSON error object on stdout and exit `1`.
      ValueError: When the settings file exists but cannot be read as a JSON object (a `spec_paths.SettingsError`
        naming the file); raised before anything is written.
      OSError: When the move cannot read or write a document or move the note.
      Exception: Any non-`SystemExit` error raised after a document was dropped or an expert job was cancelled
        propagates unchanged, after the assets that lost documents or whose job was cancelled are halted.
    """

    # Contract:
    # The document MUST lie at its new place in the same commit as the rest of the pass, and every link to it that
    # the pass writes names that place.

    # Contract:
    # A pass that raises before its commit MUST leave the document at its original path with its original bytes, and
    # every further file it writes as it was.

    # Contract:
    # Every product of a decision is validated before the first one is registered: against the registry, against the
    # disk, and against the other products of the same decision, so two products over one path are refused. A
    # refused decision registers no product and leaves the settings file byte-identical. Nested products are
    # registered enclosing-product-first, whatever order the decision lists them in.

    # Contract:
    # Every attach and reference target MUST be resolved and checked against its refusal guards before any
    # document is dropped or any expert job is cancelled. An unresolvable target, a cancelled or halted
    # attach target, a drop name that is not a bare sibling filename (one containing a path separator or a
    # colon included), a drop name that matches the asset's status note or start document in any letter
    # case, and an attach onto a level document that carries any drop name each abort the run, with
    # nothing dropped or cancelled on any attached asset. A reference target is only required to
    # resolve, and nothing on the referenced asset is touched. Assets the same decision spawns are created before the
    # checks and are not covered by this promise. A drop name that passes the name rule but cannot be deleted, for
    # instance a folder, is not refused up front: the drop halts that asset when the document survives.

    # Contract:
    # Once the drop of an attach asset has completed having deleted one of its documents or cancelled its
    # live expert job, any later failure of the same run, of whatever kind, MUST halt each such asset with
    # PLAN_DROP_PARTIAL, and then propagate unchanged: a refusal stays a refusal and any other error
    # reaches the caller as itself. The halt of an asset whose own folder lost documents carries that
    # asset's deleted paths; an asset whose job was cancelled while none of its documents was deleted is
    # halted all the same, with no deleted paths. This also covers a failure inside one asset's own drop
    # after its first deletion: that asset is halted once, by the run-level handler, with its
    # already-deleted paths in the halt commit, while the drop halts the asset itself only when nothing of
    # it was deleted yet. An asset is NEVER halted for the deletions of an outer or nested asset.

    # Contract:
    # The documents of every attach target MUST be dropped before any target is attributed to the document,
    # so a failed drop leaves no start document attributed, neither on disk nor in a halt commit.

    # Contract:
    # Settings that exist but cannot be read as a JSON object refuse the pass before anything is written, as
    # `spec_paths.SettingsError`, a `ValueError` naming the settings file.

    # Contract:
    # A spawn whose type is a level role, `product` or `catalog`, MUST refuse the pass before anything is written,
    # even when a product declares an asset type of that name.

    # Domain(spec.declarations):
    # # A level is never created as an asset
    # The catalog and the product are declared beside the asset types, because their notes take an icon and a
    # playbook from the same declarations. They are still no assets: a product is registered, and the catalog's own
    # note exists before any decision does. A decision that asks for either as a new asset is refused whole.

    # Domain(spec.lifecycle):
    # # One attach pass, all or nothing
    # A decision can attach to or reference several assets at once, so every one of them is checked before anything
    # is touched: each must resolve. An attached asset must in addition be neither cancelled nor halted; a reference
    # touches nothing on the referenced asset, so those two refusals never apply to it. A document named for dropping
    # must be a plain document of the attached asset itself, named by its filename alone, never its status note nor
    # its start document, matched regardless of letter case. A level document is never dropped, so a decision naming
    # documents to drop from one is refused up front like any other bad name. A name that could reach outside the
    # folder, through path separators, a parent-directory step, or a drive or stream colon, is refused. A named
    # document that passes this name rule but cannot be deleted, for instance because it is a folder, is not refused
    # up front: the drop halts that asset when the document survives its deletion. Only when all checks pass does any
    # document get dropped or any job get cancelled, so a refusal anywhere refuses the whole pass with every attached
    # asset exactly as it was. New assets the same decision spawns are created before the checks, because an attach
    # may target a product spawned by the same decision, so the promise covers the attached assets and not the
    # decision's new ones.
    #
    # The documents of every attached asset are dropped before any asset is attributed to the deciding document, so a
    # failed drop leaves no asset attributed.
    #
    # Any failure after the drops, of whatever kind, halts exactly the attached assets that lost something in this
    # pass, and then the failure propagates. An asset lost something when documents were deleted from its own folder,
    # or when a running job against it was cancelled, even if no document of it was deleted. The failure may be
    # another asset's drop failing, a failure inside the asset's own drop after its first deletion, the attribution,
    # the review not reopening, or the pass not being recorded. An asset around such an asset or nested
    # inside it lost nothing of its own and is never halted.

    # settings that cannot be read as a JSON object refuse the pass before anything is written: every lookup below
    # would otherwise answer from the shipped defaults
    require_valid_settings(self.settings_root)

    # guard: a marker the text does not hold would lose the list of what was touched
    if ( marker := decision.links_marker ) is not None \
        and not any(marker in line for line in spec_frontmatter.split_lines(decision.text)):
      exit_logical(f"links marker '{marker}' is in no line of the document's text")

    # guard: a level is registered or stands already, and is never spawned as an asset
    if level := next(( spawn for spawn in decision.spawns if spawn.kind in LEVEL_ROLES ), None):
      exit_logical(f"spawn '{level.slug}': '{level.kind}' is a level of the catalog, not an asset type")

    # guard: the document has a text of its own, which a further file must not replace
    own = { self.document, *( [] if decision.move is None else [ decision.move.note ] ) }
    if taken := next(( write.path for write in decision.writes if write.path in own ), None):
      exit_logical(f"'{taken}' is the document itself and takes its text from the decision")

    # the document's way, refused before anything is written, and every text as it reads once the move is made
    mover = DocumentMoves(self.settings_root)
    try:
      if decision.move is not None:
        mover.queue(decision.move)
    except DocumentMoveError as error:
      exit_logical(str(error))
    text = mover.relink_text(decision.text, self.document)
    decision = replace(decision, writes = [ replace(write, text = mover.relink_text(write.text, write.path))
                                            for write in decision.writes ])

    # a pass that does not reach its commit leaves the document where it was, so the next one starts afresh
    try:
      self._move(mover, decision.move)
      self._carry_out(decision, text)
    except BaseException:
      self._take_back(mover)
      raise

  def _prepare_commit(self) -> Iterable[Path]:
    """
    Refresh files of the document's owner right before the commit.

    Returns:
      The files that join the commit; none by default.
    """
    return ()

  def _move(self, mover: DocumentMoves, relocation: Relocation | None) -> None:
    """
    Move the document to its new place, before any link to it is written.

    Args:
      mover: The mover holding the document's move.
      relocation: The document's move; None when it stays.

    Raises:
      SystemExit: When the documents linking in from outside the catalog cannot be listed.
      OSError: When a document cannot be read or written, or the note cannot be moved.
    """
    # guard: the document stays where it is
    if relocation is None:
      return

    # a termination waits until the move is recorded, so whatever has moved is known to the rollback
    try:
      with TerminationHold.hold():
        self._relinked_docs = mover.run()
        self._relocation = relocation
        self.document = relocation.note
    except LinkedDocumentsError as error:
      exit_logical(str(error))

  def _take_back(self, mover: DocumentMoves) -> None:
    """
    Put the document back and restore every file written, unless the commit that carries them has landed.

    Args:
      mover: The mover that moved the document.

    Raises:
      OSError: When a rename, or a read or write of a document, fails.
    """
    # guard: the commit has landed and carries the whole pass
    if self._is_settled:
      return

    # a termination arriving meanwhile waits, so nothing is left half restored
    with TerminationHold.hold():
      for path, before in self._overwritten.items():
        if before is None:
          path.unlink(missing_ok = True)
        else:
          path.write_bytes(before)
      for folder in reversed(self._made_folders):
        with contextlib.suppress(OSError):
          folder.rmdir()

      # the document returns last, its bytes from before the pass written over whatever it held
      if self._relocation is not None:
        mover.undo()
        self.document = self._relocation.source

  def _write_file(self, path: Path, text: str) -> None:
    """
    Write one file of the pass, remembering what it held.

    Args:
      path: The file; its missing folders are made.
      text: Its whole new text.

    Raises:
      OSError: When the file cannot be read or written.
    """
    # a termination waits until what the file held is recorded together with the write
    with TerminationHold.hold():
      if path not in self._overwritten:
        self._overwritten[path] = path.read_bytes() if path.is_file() else None
      for folder in reversed([ parent for parent in path.parents if not parent.exists() ]):
        folder.mkdir()
        self._made_folders.append(folder)
      write_text_atomic(path, text)

  def _link(self, note: Path) -> None:
    """
    Record a document the pass touched as a wikilink target.

    Args:
      note: The document.
    """
    self.links.append(note.relative_to(self.repo).with_suffix("").as_posix())

  def _render_text(self, text: str, decision: Decision) -> str:
    """
    Fill the document's text with what the pass touched.

    Args:
      text: The document's text as it reads from its present place.
      decision: The decision, whose marker and references the text takes.

    Returns:
      The text, its marked line repeated once per touched document and its frontmatter listing the references.
    """
    # the marked line, once per link, or gone when nothing was touched
    if decision.links_marker is not None:
      lines = spec_frontmatter.split_lines(text, keepends = True)
      idx = next(idx for idx, line in enumerate(lines) if decision.links_marker in line)
      bare = lines[idx].rstrip("\r\n")
      ending = lines[idx][len(bare):]
      filled = ( ending or "\n" ).join(bare.replace(decision.links_marker, f"[[{link}]]") for link in self.links)
      text = "".join(( *lines[:idx], *( [ filled + ending ] if filled else [] ), *lines[idx + 1:] ))

    # guard: the document refers to nothing it did not touch
    if not decision.references:
      return text

    # the references live in the document's own frontmatter alone, in the list a change's design cascade also writes
    _, fm_end = parse_frontmatter(text)
    return set_fm_list(text[:fm_end] or _EMPTY_FRONTMATTER, SpecTargetsKey.TARGETS,
                       list(decision.references)) + text[fm_end:]

  def _carry_out(self, decision: Decision, text: str) -> None:
    """
    Do everything the decision names and commit it, the document being at its new place already.

    Args:
      decision: What the pass carries out.
      text: The document's text as it reads from its present place.

    Raises:
      SystemExit: On any logical refusal `enact` names.
      OSError: When a file cannot be read or written.
    """
    # the link every touched asset records, naming the document's present place
    source = SourceLink(wikilink = self.document.relative_to(self.repo).with_suffix("").as_posix(),
                        title = decision.title)

    # every product target is checked before the first is written, against the registry and the
    # disk and against the other targets of this decision, so a refused line leaves the settings
    # untouched instead of half a decision registered
    claimed: dict[str, str] = {}
    for product in decision.products:
      self._products.validate(product.key, product.spec_path)

      # guard: two targets of one decision over the same tree would register it twice
      if (other := claimed.setdefault(product.spec_path, product.key)) != product.key:
        exit_logical(f"spawn-product '{product.key}': path '{product.spec_path}' is also claimed by '{other}' "
                     "in this decision")

    # every spawn's type and product are checked while nothing is registered yet
    self._check_spawns(decision)

    # an enclosing product is registered before the products nested in it, so a nested folder
    # never appears on disk ahead of its parent's registration; a product is registered before any
    # asset spawn, so a spawn may already name it within the same decision
    for product in sorted(decision.products, key = lambda target: len(PurePosixPath(target.spec_path).parts)):
      made = self._products.spawn(product.key, product.spec_path, source)
      self._product_folders.append(made.folder)
      self._link(made.note)
      if made.is_attributed:
        self.populated_docs.append(made.vision)

    # a spawn target scaffolds its folder and folder-note alone — documents are seeded later,
    # by the coordinator's launch checkboxes, so only the note's attribution is written here
    for spawn in decision.spawns:
      folder_note, spec_path = self._spawn(spawn.kind, spawn.slug, product = spawn.product, path = spawn.path)
      self._link(folder_note)
      FolderNote.append_source_request(folder_note, source.wikilink, source.title)
      self.spawn_folder_notes.append(folder_note)

      # a change spawn may cascade its design onto existing assets
      if spawn.kind == _CHANGE_KIND and spawn.targets:
        valid, invalid = self._validate_change_targets(spec_path, spawn.targets)
        self.warnings.extend(f"spec_targets: '{raw}' does not resolve to an existing asset (change '{spawn.slug}')"
                             for raw in invalid)
        if valid:
          self._write_spec_targets(folder_note, valid)

    # a reference target registers only a link — no scaffold, no seed, no review, and the target's own files are
    # never touched; it must still resolve, and that is checked before any drop
    plan = self._plan_attaches(decision.attaches)
    for reference in decision.references:
      self._resolve_attach_folder_note(reference)

    # an attach target already exists, so only the attribution delta applies, plus the deletion
    # of any documents it names for dropping; no gate moves, whatever the asset type — attach
    # or a change was the choice of whoever decided
    # once the first document is dropped, an abort from there on would leave the asset dirty and
    # un-halted, so every asset that lost documents is halted with its deletions before the abort
    # propagates — a failing drop on a later target included, and any error, not only a refusal
    try:
      # every target's named documents are deleted before any target is attributed, so a drop that
      # fails on a later target never finds an earlier target's start document already attributed;
      # an empty drop leaves the asset's files, its job and its review state as they are
      for planned in plan:
        if not planned.is_level:
          self._drop_attached_docs(planned.path, planned.attach.drop)

      # only once every drop has landed does any target take the document's attribution
      for planned in plan:
        # a level document takes the attribution directly; the token may carry `.md`, a wikilink
        # never does — the spawn branch drops it the same way
        if planned.is_level:
          self._link(planned.path)
          if SourceAttribution.ensure_source_request(planned.path, source.wikilink, source.title):
            self.populated_docs.append(planned.path)
          continue

        # the attribution step itself is unconditional — a drop never decides whether it runs
        self.links.append(planned.attach.target)
        self.populated_docs.extend(self._attach_to_folder_note(planned.path, source))
        self.attach_folder_notes.append(planned.path)

      # the reference targets were resolved above; they land as links only
      self.links.extend(decision.references)

      # every doc whose attribution changed re-enters the review loop through a writer round
      for doc in self.populated_docs:
        self._open_review(doc)

      # the document takes its new text, which names everything the pass touched, and the commit makes the whole
      # pass atomic
      self._write_file(self.document, self._render_text(text, decision))
      for write in decision.writes:
        self._write_file(write.path, write.text)
        self._extra_files.append(write.path)
      self._commit(subject = decision.subject)
    except BaseException:
      # guard: a termination raised once the commit has landed interrupts nothing, the pass is complete
      if self._is_settled:
        raise

      # each attach asset whose documents this run deleted, or whose job it cancelled, is halted, its deletions in
      # the commit; a drop names bare siblings only, so an asset's deletions sit directly in its own folder or in the
      # document's own folder there, and a nested asset's never count toward the asset around it. An asset halts
      # itself in its own drop only before it lost any document, so it records no deletion here and is never halted
      # twice.
      for planned in plan:
        asset_deleted = [
            doc for doc in self.dropped_docs
            if not planned.is_level and doc in ( planned.path.parent / doc.name,
                                                 doc_paths.folder_path(planned.path.parent, doc.name) )
        ]
        if asset_deleted or ( not planned.is_level and planned.path.parent in self.cancelled_assets ):
          flip_gate.halt_asset(planned.path.parent, HaltReason.PLAN_DROP_PARTIAL, extra_paths = asset_deleted)
      raise

  def _plan_attaches(self, attaches: Sequence[AttachTarget]) -> list[_PlannedAttach]:
    """
    Resolve every attach target and check it against its refusal guards, touching nothing.

    Args:
      attaches: The targets as the decision names them.

    Returns:
      The targets in the given order, each with what it resolved to.

    Raises:
      SystemExit: When a target does not resolve, is cancelled or halted, or names something that may not be
        dropped.
    """
    # every attach target is resolved and checked against its refusal guards before anything is
    # dropped — a refusal on a later target must never find an earlier target's documents already
    # gone or its job already cancelled
    plan: list[_PlannedAttach] = []
    for attach in attaches:
      target = attach.target

      # a level has no status note above its documents, so a level document is stamped directly
      # and re-enters review on its own, with nothing else to resolve or roll back
      if (level_doc := self._level_doc_target(target)) is not None:
        # guard: a level document is never dropped, so a drop on a level target is refused rather than
        # ignored
        if attach.drop:
          exit_logical(f"attach target '{target}' is a level document — `drop=` is refused there")
        plan.append(_PlannedAttach(attach, level_doc, is_level = True))
        continue

      # an asset target is read through its status folder-note, whose state gates what follows
      folder_note = self._resolve_attach_folder_note(target)
      fm_values, _ = parse_frontmatter(folder_note.read_text(encoding = "utf-8"))

      # guard: a cancelled asset refuses every attach outright, before any named document is
      # deleted — an attach would otherwise destroy siblings and reopen review on a dead asset
      if fm_values.get(Gate.SPEC_CANCELLED, "").strip().lower() == BOOL_TRUE:
        exit_logical(f"attach target '{target}' is cancelled — automation is refused")

      # guard: all automation stays off a halted asset until an operator resolves it by hand —
      # an attach must neither delete documents nor attribute and reopen review
      if fm_values.get(SpecHaltKey.HALTED, "").strip().lower() == BOOL_TRUE:
        exit_logical(f"attach target '{target}' is halted — automation is refused until an operator resolves it")

      # every `drop=` name is checked here, before any cancel or deletion of any target: only a bare
      # sibling filename is droppable, never the status note itself nor the start document the attach
      # reopens for review; a name free of both separators and of `:` cannot be absolute or
      # drive-relative either. The comparison ignores letter case, since on a case-insensitive
      # filesystem a differently cased name opens the same file
      start_doc = SourceAttribution.primary_doc_for_kind(
          SourceAttribution.read_kind_from_folder_note(folder_note), self._record_for_note(folder_note))
      undroppable = { doc_name.casefold() for doc_name in ( folder_note.name, start_doc ) }
      for name in attach.drop:
        # guard: a path-shaped name could reach outside the asset folder or into a nested asset; a `:`
        # marks a drive-relative path or an alternate data stream, never a bare sibling filename
        if "/" in name or "\\" in name or ":" in name or name in ( "", ".", ".." ):
          exit_logical(f"attach target '{target}': drop name '{name}' is not a bare sibling filename")

        # guard: the status note and the start document are the asset itself, never droppable siblings
        if name.casefold() in undroppable:
          exit_logical(f"attach target '{target}': drop name '{name}' names the asset's status note or "
                       "start document")

      # the asset passed every guard, so its folder-note joins the plan
      plan.append(_PlannedAttach(attach, folder_note, is_level = False))
    return plan

  def _check_spawns(self, decision: Decision) -> None:
    """
    Refuse a spawn no product can hold before the decision registers a product of its own.

    Args:
      decision: What the pass carries out.

    Raises:
      SystemExit: When a spawn lands in no product, or names a type its product does not know.
    """
    # the registry as it reads once the decision's own products are in it
    planned = { product.key: { _SPEC_PATH: product.spec_path } for product in decision.products }

    # every spawn names a product and a type that product declares, inherits or takes from the shipped set
    for spawn in decision.spawns:
      product = spawn.product or self._default_product(planned)
      if asset_types.resolve(spawn.kind, self._load_product_record(product, planned)) is None:
        exit_logical(f"spawn '{spawn.slug}': product '{product}' knows no asset type '{spawn.kind}'")

  def _load_product_record(self, product: str, planned: Mapping[str, dict] | None = None) -> dict:
    """
    Look up a product's effective record from `.claude/lazy.settings.json`.

    Args:
      product: Product compound-key.
      planned: Records of products the decision is about to register; None or empty reads the settings alone.

    Returns:
      The product's effective record (`resolve_product.effective_record`) — its own keys over
      its ancestors' (`spec_path` and friends).

    Raises:
      SystemExit: When the settings file is missing, cannot be read, is not valid JSON or is not a
        JSON object, the key names no registered product, or that product's record carries no
        `spec_path`.
    """

    # guard: no settings file to read the product registry from
    if not ( self.settings_root / SETTINGS_REL ).exists():
      exit_logical(f".claude/lazy.settings.json absent at {self.settings_root / SETTINGS_REL}")

    # opt: valid while `resolve_product.load_products` returns the tracked registry `settings-get products` prints

    # guard: the product registry is refused outright when the settings cannot be read or do not parse;
    # `ValueError` covers a JSON syntax error, bytes that are not UTF-8 text and JSON that is not an object
    try:
      registry = resolve_product.load_products(self.settings_root)
    except (OSError, ValueError) as error:
      exit_logical(f".claude/lazy.settings.json malformed: {error}")

    # the product's own record, as registered or about to be
    registry = { **( planned or {} ), **registry }
    record = registry.get(product)

    # guard: the key names no registered product
    if not isinstance(record, dict):
      exit_logical(f"product '{product}' not registered in lazy.settings.json[{_PRODUCTS}]")

    # guard: a registered product without a spec root cannot hold assets
    if _SPEC_PATH not in record:
      exit_logical(f"product '{product}' has no {_SPEC_PATH}")

    # the effective record, with every key the product leaves undeclared inherited from its ancestors
    return resolve_product.effective_record(self.settings_root, product, products = registry)

  def _default_product(self, planned: Mapping[str, dict] | None = None) -> str:
    """
    Pick the default product key — the alphabetically first one nothing registered encloses.

    Args:
      planned: Records of products the decision is about to register; None or empty reads the settings alone.

    Returns:
      The first top-level product key from settings, falling back to the first key of all when
      the registry declares no top-level product at all.

    Raises:
      SystemExit: When the settings file is malformed, or no product is registered at all,
        so a spawn has nothing to land under.
    """

    # Domain(spec.config):
    # # An unattributed spawn lands in a top-level product
    # A decision that names no product at all still has to land its asset somewhere, and
    # the catalog answers with the first of its outermost products in name order. A product
    # nested inside another is never that answer: it was carved out to hold one narrower slice
    # of its parent's work, so filing an asset nobody attributed into it would claim a scope the
    # decision never named. The parent that encloses it is the honest default, and the operator
    # moves the asset down a level once they judge it belongs there.

    # opt: registry loaded once and handed down — a preloaded registry answers as a disk read would

    # guard: the product registry is refused logically when the settings file will not parse;
    # `ValueError` covers a JSON syntax error, bytes that are not UTF-8 text and JSON that is not an object
    try:
      registry = resolve_product.load_products(self.settings_root)
    except ValueError as error:
      exit_logical(f".claude/lazy.settings.json malformed: {error}")
    registry = { **( planned or {} ), **registry }
    keys = sorted(key for key, record in registry.items() if isinstance(record, dict))

    # guard: at least one product must exist before a spawn can land
    if not keys:
      exit_logical(_NO_PRODUCTS)

    # the first top-level product wins, falling back to the first of all when every one is nested
    top_level = [
        key for key in keys
        if not resolve_product.ancestor_chain(self.settings_root, key, products = registry)
    ]
    return (top_level or keys)[0]

  def _record_for_note(self, note: Path) -> dict:
    """
    Resolve the effective record of the product whose `spec_path` contains one asset note.

    Args:
      note: Absolute path of the asset's status folder-note.

    Returns:
      The owning product's effective record (`resolve_product.effective_record_by_path`), or `{}`
      when the settings file is missing, unreadable or malformed (including not a JSON object),
      the note sits outside the content root, or no registered product's `spec_path` covers it.
    """
    # the product registry is read first, so a settings failure is never mistaken for a note outside the content
    # root; `ValueError` covers a JSON syntax error, bytes that are not UTF-8 text and JSON that is not an object
    try:
      registry = resolve_product.load_products(self.settings_root)
    except (OSError, ValueError):
      # guard: a malformed or unreadable settings file resolves to no product record
      return {}
    try:
      rel = note.relative_to(spec_content_root(self.settings_root))
    except ValueError:
      # guard: a note outside the content root is owned by no registered product
      return {}

    # the record of the innermost registered product covering the note, empty when none does
    _key, record = resolve_product.effective_record_by_path(self.settings_root, rel.as_posix(), products = registry)
    return record or {}

  def _spawn(self, kind: str, slug: str, *, product: str | None = None,
             path: str = "") -> tuple[Path, str]:
    """
    Run the scaffold-asset subprocess to create the new entity folder.

    Args:
      kind: The asset type the decision named.
      slug: Asset slug.
      product: The product the spawn lands in; None picks the first top-level product.
      path: The folder the spawn lands in, empty to fall back to the type's `default_path`.

    Returns:
      Two-tuple of the new folder-note's absolute path
      (`<content_root>/<spec_path>/<folder>/<slug>/<slug>.md`, where the content root is
      `spec.vault_root`, default `specs`) and the spawning product's `spec_path`.

    Raises:
      SystemExit: When the named product resolves to no record, or the scaffold-asset
        subprocess fails.
    """
    product = product or self._default_product()
    record = self._load_product_record(product)
    spec_path = record[_SPEC_PATH]

    # the scaffolder lands assets under the content root (`spec.vault_root`, default `specs`),
    # so the note is read back through the same base — `repo / spec_path` misses it
    folder_note = (spec_content_root(self.settings_root) / spec_path
                   / (path or asset_types.default_path(kind, record)) / slug / f"{slug}.md")

    # guard: idempotent — an earlier attempt already scaffolded this asset
    if folder_note.exists():
      return folder_note, spec_path

    # the scaffolder run, placed under the folder the decision named, if any
    argv = [ sys.executable, str(self.specs_cli), "scaffold-asset", product, kind, slug,
             CWD_FLAG, str(self.settings_root) ]
    if path:
      argv += [ _PATH_FLAG, path ]
    res = subprocess.run(
        argv,
        cwd = str(self.settings_root),
        capture_output = True,
        text = True,
        check = False, encoding = "utf-8", errors = DECODE_ERRORS,
    )

    # guard: the scaffolder refused — nothing was created to continue from
    if res.returncode != 0:
      exit_logical(f"scaffold-asset failed for {kind} '{slug}': "
                   f"exit={res.returncode} stderr={res.stderr.strip()[:240]}")

    # every container note the scaffolder seeded or recounted must reach the commit set — left
    # untracked or dirty it halts the runtime daemon's clean-tree check; a missing key or non-JSON
    # stdout means nothing was touched
    try:
      containers = (json.loads(res.stdout) or {}).get(_CONTAINERS_KEY, [])
    except json.JSONDecodeError:
      containers = []
    self.spawn_container_notes.extend(self.settings_root / rel for rel in containers)
    return folder_note, spec_path

  def _level_doc_target(self, attach_target: str) -> Path | None:
    """
    Decide whether an attach target names a level document rather than an asset.

    A level document is one of `LevelDoc.BASENAMES` belonging to the spec content root or to a registered product's
    own `spec_path`, as a lone file or as the note of its own folder; the `.md` suffix is optional in the token.

    Args:
      attach_target: The attach target's token, repo-relative; the lone path of a document that has since
        taken its own folder names it too.

    Returns:
      The absolute path where the document lies now when it is a level document, `None` otherwise.

    Raises:
      OSError: When a file cannot be read.
    """
    candidate = self.repo / (
        attach_target if attach_target.endswith(_MD_SUFFIX)
        else attach_target + _MD_SUFFIX)
    candidate = doc_paths.current(candidate)

    # guard: only the level ladder's own filenames, and only for a file that exists
    if candidate.name not in LevelDoc.BASENAMES or not candidate.is_file():
      return None
    content_root = spec_content_root(self.settings_root)

    # a product's own level documents belong to its spec_path itself, never to a folder of an asset below it
    record = self._record_for_note(candidate)
    home = doc_paths.home(candidate)
    if record and home == content_root / str(record.get(_SPEC_PATH, "")):
      return candidate

    # the catalog root's level documents belong to the content root itself
    return candidate if home == content_root else None

  def _resolve_folder_note_path(self, wikilink_target: str) -> Path:
    """
    Project a repo-relative wikilink target onto its folder-note path, with no existence check.

    Args:
      wikilink_target: Repo-relative folder-note path, with the `.md` suffix or without it (e.g.
        `Server/products/dashboards/csv-export/csv-export`).

    Returns:
      Absolute candidate folder-note path — may or may not exist on disk.
    """
    token = PurePosixPath(wikilink_target)

    # a `.md` token names a folder-note only when the file is named like its folder; any other file keeps the suffix
    # appended and so resolves to no folder-note
    is_note = token.suffix == _MD_SUFFIX and token.stem == token.parent.name
    named = self.repo / Path(str(token) if is_note else wikilink_target + _MD_SUFFIX)

    # an asset finished or reopened since the link was written is found at its present place
    return asset_shelves.locate(self.repo, named) or named

  def _resolve_attach_folder_note(self, attach_target: str) -> Path:
    """
    Map an attach or reference target onto an absolute folder-note path.

    Args:
      attach_target: The wikilink content (e.g. `specs/products/test/csv-export/csv-export`).

    Returns:
      Absolute path to the resolved folder-note.

    Raises:
      SystemExit: When the target does not resolve to an existing folder-note.
    """
    candidate = self._resolve_folder_note_path(attach_target)

    # guard: the wikilink names no folder-note on disk; a document that is its own folder's note is none
    if not candidate.is_file() or doc_paths.is_document(candidate):
      exit_logical(f"attach target '{attach_target}' does not resolve to a folder-note ({candidate})")
    return candidate

  def _resolve_change_target(self, spec_path: str, raw_target: str) -> Path | None:
    """
    Resolve a change spawn's raw design-cascade target to its folder-note path.

    Args:
      spec_path: The spawning change's product `spec_path`.
      raw_target: Token from the spawn's own targets — a path relative to the
        product's `spec_path`, any number of segments: `<folder>/<slug>` under a group folder,
        a nested asset's full path, or a bare slug for an asset at the product root.

    Returns:
      The resolved folder-note path when it exists on disk, `None` when the
      token is malformed or names no existing asset.
    """
    parts = [ part for part in raw_target.split("/") if part ]

    # guard: an empty token, or one stepping out of the product tree, names nothing
    if not parts or any(part in (".", "..") for part in parts):
      return None
    # `spec_path` is content-root-relative, so the token resolves under the content root
    root = spec_content_root(self.settings_root) / spec_path
    candidate = asset_shelves.locate(root, root.joinpath(*parts, f"{parts[-1]}{_MD_SUFFIX}"))
    return candidate if candidate is not None and candidate.is_file() \
        and not doc_paths.is_document(candidate) else None

  def _validate_change_targets(self, spec_path: str,
                               raw_targets: Sequence[str]) -> tuple[list[str], list[str]]:
    """
    Partition a change spawn's raw design-cascade targets into resolvable and unresolvable sets.

    Args:
      spec_path: The spawning change's product `spec_path`.
      raw_targets: Product-relative path tokens from the spawn's own targets.

    Returns:
      Two-tuple `(valid, invalid)` of raw token strings.
    """
    valid: list[str] = []
    invalid: list[str] = []
    for raw in raw_targets:
      if self._resolve_change_target(spec_path, raw) is not None:
        valid.append(raw)
      else:
        invalid.append(raw)
    return valid, invalid

  def _write_spec_targets(self, folder_note: Path, valid_targets: list[str]) -> None:
    """
    Write a change's resolved design-cascade targets into its status folder-note frontmatter.

    Args:
      folder_note: Absolute path to the change's `<slug>/<slug>.md`.
      valid_targets: Product-relative path tokens, of any depth, confirmed to resolve to real
        assets.
    """
    text = read_text(folder_note)
    _, fm_end = parse_frontmatter(text)
    fm_text = set_fm_list(text[:fm_end], SpecTargetsKey.TARGETS, valid_targets)
    write_text_atomic(folder_note, fm_text + text[fm_end:])

  def _cancel_active_job(self, job_info: dict) -> bool:
    """
    Cancel an asset's live expert job via the `lazycortex-core cancel-job` CLI.

    Unlike a best-effort follow-up, a caller cannot treat this as fire-and-forget: a False
    return means the job may still be running and must be handled accordingly rather than
    letting the document deletion proceed.

    Args:
      job_info: The tracked active-job marker (`checkbox` / `expert` / `job_id`).

    Returns:
      True when the CLI exits zero (the job is cancelled or was already terminal); False on a
      non-zero exit, meaning the job may still be live.

    Raises:
      SystemExit: When no lookup stage can find the `lazycortex-core` sibling CLI.
    """
    # the shared core-verb call; only a clean exit counts as cancelled
    return spec_job_markers.cancel_job(self.repo, resolve_core(self.repo), job_info)

  def _stop_review_best_effort(self, doc_path: Path) -> None:
    """
    Stop review, best-effort, on a sibling doc an attach names for deletion.

    Safe to call unconditionally, whether or not the doc was ever opened into review; any
    failure degrades to a silent skip, since the doc is about to be deleted regardless.

    Args:
      doc_path: Absolute path to the sibling document being dropped.
    """
    try:
      subprocess.run(
          [ sys.executable, str(self.review_cli), "stop", str(doc_path.resolve()) ],
          capture_output = True, text = True, cwd = str(self.repo),
          timeout = _REVIEW_STOP_TIMEOUT_S, check = False, encoding = "utf-8", errors = DECODE_ERRORS,
      )
    # waiver: fire-and-forget follow-up — the sibling doc is being dropped regardless of its
    # review state; ANY stop failure (CLI crash, timeout) must degrade to a silent skip, never raise
    except (OSError, subprocess.SubprocessError):
      pass

  def _drop_attached_docs(self, folder_note: Path, drop_docs: Sequence[str]) -> None:
    """
    Delete the sibling documents an attach names for dropping from the attached asset.

    Applies to every asset type and never flips a gate. An empty `drop_docs` cancels and deletes
    nothing. Otherwise the asset's live expert job is cancelled, review on each named sibling is
    stopped on a best-effort basis, and the siblings are deleted; each deleted path is recorded
    in `dropped_docs` for the run's single commit as soon as it is deleted. A failed review stop
    never aborts the drop. Once a running job is confirmed cancelled, any failure before this
    asset's first deletion (clearing the job's tracking record, reading the folder, a surviving
    named sibling, any other error) halts the asset here with `PLAN_DROP_PARTIAL` exactly once
    before the failure propagates, because a half-dropped asset is worse than an intact one. A job
    that cannot be confirmed cancelled halts the asset too. With no job cancelled and nothing
    deleted, only a surviving named sibling halts the asset; any other failure, such as an
    unresolvable core CLI, propagates without a halt. After this asset's first deletion the caller
    halts the asset once with those deletions. A completed drop that cancelled the job but deleted
    nothing is recorded in `cancelled_assets`. Every failure aborts the whole run before the
    document is attributed, and all drops precede any attribution. When a later step of the run
    fails with any error, the caller halts every asset of the targets dropped before it that lost
    documents or had its job cancelled.

    Args:
      folder_note: Absolute path to the asset's `<slug>/<slug>.md`.
      drop_docs: Bare sibling filenames, already validated by the caller, that the attach named for
        dropping. An empty list cancels and deletes nothing — which documents are
        dropped is the decision's own choice, not a fixed list this worker knows.

    Raises:
      SystemExit: When `cancel-job` does not confirm the active job is no longer live, or when a
        named sibling survives its deletion attempt while nothing of this asset was deleted yet;
        the asset is halted here first. Also raised, without a halt here, when a named sibling
        survives after this asset's first deletion (the caller halts the asset with its deleted
        paths) and when no lookup stage can find the `lazycortex-core` sibling CLI needed to
        cancel the job.
      OSError: When clearing the job's tracking record or reading the asset folder fails before
        this asset's first deletion; the asset is halted here first once a running job was cancelled,
        otherwise the error propagates without a halt.
      Exception: Any other failure before the first deletion propagates unchanged, after the halt
        here when a running job was cancelled; any failure after the first deletion propagates
        unchanged and the caller halts the asset with the deletions made so far.
    """

    # Domain(spec.lifecycle):
    # # Attach drop
    # The drop is the one destructive part of an attach. When the decision names documents to drop, any
    # expert job still running against the asset is cancelled first, review on each named document is stopped, and
    # only then are the documents removed. When the pass completes, the deletions land in the same commit as
    # the rest of the run; when it fails after a deletion, they land in the halt record instead. Which documents are
    # named is the decision's own judgement, not a fixed list, so a decision naming none deletes and cancels nothing.
    # A drop never flips a gate, whatever the asset type.
    #
    # A failure before anything was lost stops the pass without a halt, because the asset lost nothing: the tooling
    # to cancel the job cannot be found, or no job was running and nothing has been deleted yet. The one exception is
    # a named document that survives its deletion, which halts the asset even then. Once a running job is confirmed
    # cancelled, the asset has lost something, so any failure before its first deletion halts it here, exactly once:
    # the job's tracking record cannot be cleared, the folder cannot be read, or a document survives. A job that
    # cannot be confirmed cancelled halts it as well. A failure after the first deletion is halted by the pass as a
    # whole, with the deletions recorded. A later failure in the pass also halts an asset whose job was cancelled but
    # none of whose documents was deleted, with no deleted paths. Either way the whole pass stops before the document
    # is attributed. A cancelled job with documents half deleted is a state nothing downstream can tell apart from
    # intended work, so the automation must not act on it; halting leaves a state an operator can see and resolve.

    # guard: an empty drop list touches nothing — no job cancel, no sidecar change, no deletion
    if not drop_docs:
      return

    # the asset folder holds every named sibling and is the unit a halt marks
    asset_dir = folder_note.parent

    # step 1a — read the tracked job off the runtime sidecar; the folder-note carries no marker
    cancelled = False
    job_info = spec_job_markers.read(self.repo, folder_note)[JobMarker.ACTIVE_JOB]
    if isinstance(job_info, dict):
      # step 1b — a live expert job must be cancelled before any named document is touched
      # guard: cancel-job could not confirm the job is dead — deleting documents a live job may
      # still write is worse than leaving them, so halt the asset and abort rather than continue
      if not self._cancel_active_job(job_info):
        flip_gate.halt_asset(asset_dir, HaltReason.PLAN_DROP_PARTIAL)
        exit_logical(f"attach drop halted on {asset_dir.name}: cancel-job did not confirm "
                     "the active job is no longer live")

      # the job is confirmed dead, so its stale marker comes off the sidecar below
      cancelled = True

    # once the job was cancelled the asset has lost something, so any failure before its first deletion halts
    # it here exactly once; after a first deletion the run-level handler halts it with those deletions instead
    halted = False
    deleted_any = False
    try:
      # step 1c — the cancelled job is no longer tracked on the note
      if cancelled:
        spec_job_markers.update(self.repo, folder_note, { JobMarker.ACTIVE_JOB: None })

      # step 2 — best-effort review stop on each dropped sibling before it is deleted
      named_siblings = [ doc_paths.locate(asset_dir, name) for name in drop_docs ]
      for sibling in named_siblings:
        if sibling.is_file():
          self._stop_review_best_effort(sibling)

      # step 3 — drop the named siblings from the worktree; a survivor means a half-done drop
      # Each deleted path is recorded the moment it is gone, for the run's own commit rather
      # than staged here for whichever commit happens to run next, so an error raised mid-drop still
      # finds every deletion so far and the caller's handler halts the asset with them in its commit.
      for sibling in named_siblings:
        if sibling.exists():
          try:
            sibling.unlink()
          # a failed unlink (e.g. a non-empty directory in the file's place) is diagnosed by the
          # existence re-check right below, not by the exception itself
          except OSError:
            pass

          # guard: the sibling survived its own deletion attempt — abort rather than attribute the
          # document to an asset that is only partly dropped; once a sibling of this asset is already
          # deleted, the caller's handler halts it with those deletions, so only an asset that lost
          # nothing yet is halted here and no asset is ever halted twice
          if sibling.exists():
            if not deleted_any:
              flip_gate.halt_asset(asset_dir, HaltReason.PLAN_DROP_PARTIAL)
              halted = True
            exit_logical(f"attach drop halted on {asset_dir.name}: {sibling.name} did not unlink")

          # the deletion joins the run's single commit, which stages it by explicit path
          self.dropped_docs.append(sibling)
          deleted_any = True

          # a document's own folder goes with it once nothing is left inside; its other files stay
          if sibling.parent != asset_dir:
            with contextlib.suppress(OSError):
              sibling.parent.rmdir()
    except BaseException:
      # guard: a cancelled job with nothing deleted and no halt yet leaves the asset halted before re-raising
      if cancelled and not deleted_any and not halted:
        flip_gate.halt_asset(asset_dir, HaltReason.PLAN_DROP_PARTIAL)
      raise

    # a completed drop that cancelled the job but deleted nothing is remembered, so a later failure of the
    # pass still halts the asset that lost its job; one that deleted something is found through its deletions
    if cancelled and not deleted_any:
      self.cancelled_assets.add(asset_dir)

  def _attach_to_folder_note(self, folder_note: Path, source: SourceLink) -> list[Path]:
    """
    Record the document's attribution on an attach target's primary doc and folder-note.

    The target's body is never seeded — the writer reads the document first-hand from its job
    context, so attribution is the whole delta an attach lands.

    Args:
      folder_note: Absolute path to `<slug>/<slug>.md`.
      source: The link to the document, recorded on both.

    Returns:
      List of authored docs whose attribution changed (used to open review on each).
    """
    # the product's own declarations decide the primary doc — a type declared only by this product
    # would otherwise silently fall back to the shipped default
    primary_path = doc_paths.locate(folder_note.parent, SourceAttribution.primary_doc_for_kind(
        SourceAttribution.read_kind_from_folder_note(folder_note), self._record_for_note(folder_note)))
    populated: list[Path] = []
    if primary_path.is_file():
      # attribution is the review trigger: a changed source list re-enters the doc into review
      if SourceAttribution.ensure_source_request(primary_path, source.wikilink, source.title):
        populated.append(primary_path)
    FolderNote.append_source_request(folder_note, source.wikilink, source.title)
    return populated

  def _open_review(self, doc_path: Path) -> None:
    """
    Open a review cycle on a populated doc via the `lazycortex-review` CLI.

    Args:
      doc_path: Absolute path to the populated authored doc.

    Raises:
      SystemExit: When the review CLI exits non-zero for a reason other than an already-open
        review.
    """
    res = subprocess.run(
        [ sys.executable, str(self.review_cli), PlanReview.START_VERB, str(doc_path) ],
        cwd = str(self.repo),
        capture_output = True,
        text = True,
        check = False, encoding = "utf-8", errors = DECODE_ERRORS,
    )

    # guard: review-start is idempotent — non-zero exit on already-open is benign;
    # surface only when stderr names an unexpected failure
    if res.returncode != 0 and _ALREADY_MARK not in (res.stderr or "").lower():
      exit_logical(f"lazycortex-review {PlanReview.START_VERB} failed on {doc_path}: "
                   f"exit={res.returncode} stderr={res.stderr.strip()[:240]}")

  def _is_committable(self, path: Path) -> bool:
    """
    Tell whether git has anything to commit at a path.

    Args:
      path: The document or folder to judge.

    Returns:
      False for an ignored document, an empty folder and a folder holding ignored files alone, whose paths the
      commit would refuse.

    Raises:
      SystemExit: When git cannot list the path.
    """
    listed = subprocess.run(
        [ _GIT, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", str(path) ],
        cwd = str(self.repo), capture_output = True, check = False,
    )

    # guard: an unanswered question is no "nothing to commit", which would leave the moved files out of the commit
    if listed.returncode != 0:
      exit_logical(f"git ls-files failed: {os.fsdecode(listed.stderr or b'').strip()[:240]}")
    return bool(listed.stdout)

  def _touched_paths(self) -> list[str]:
    """
    Collect the repo-relative paths this pass is responsible for.

    Returns:
      Repo-relative path strings — the document, each written file, each
      populated document, each attach target, the whole folder of each spawned asset and of each
      spawned product, and the settings file when this pass registered anything in it; also the documents whose
      links followed the document and the folder that moved with it, each when git has anything to
      commit there.
    """
    paths = [ self.document, *self._extra_files ]
    paths.extend(self.populated_docs)
    paths.extend(self.attach_folder_notes)

    # a spawn scaffolds a whole asset folder, so the folder — not just its note — is the unit
    paths.extend(note.parent for note in self.spawn_folder_notes)

    # a container note the scaffolder seeded or recounted sits above the asset folder, never inside it
    paths.extend(self.spawn_container_notes)

    # a spawned product's level note and seeded vision both live under its own spec folder
    paths.extend(self._product_folders)

    # the product record is part of the same atomic commit
    if self._products.settings_written:
      paths.append(self.settings_root / SETTINGS_REL)

    # the documents whose links followed the document, and the folder it moved with, attachments included
    # an ignored document is rewritten on disk alone, since git refuses its path
    followed = list(self._relinked_docs)
    if self._relocation is not None and self._relocation.folder is not None:
      followed.append(self._relocation.folder[1])
    paths.extend(path for path in followed if self._is_committable(path))

    # the same path can arrive from several sources, and git rejects a duplicated pathspec
    pathspec: list[str] = []
    for path in paths:
      rel = str(path.resolve().relative_to(self.repo))
      if rel not in pathspec:
        pathspec.append(rel)
    return pathspec

  def _commit(self, *, subject: str) -> None:
    """
    Commit the paths this pass touched, their icon repaint and the dropped documents under the bot identity.

    Notes:
      - What `_prepare_commit` names joins the commit.
      - The place the document left joins the commit as a deletion.
      - Once the commit has landed, the document stays at its new place whatever fails afterwards.

    Args:
      subject: One-line commit subject describing the pass.

    Raises:
      SystemExit: When the commit itself fails.
    """
    # what the owner of the document refreshes for this very commit joins it
    self._extra_files.extend(self._prepare_commit())

    # the resolve-walk behind the touched set is not free, and the same set feeds the repaint
    # and the commit pathspec below
    touched_paths = self._touched_paths()

    # fold the touched notes' icon repaint into this same commit so no separate icons commit
    # follows; the repaint op itself skips non-markdown paths
    touched_paths.extend(iconize_inline.repaint_paths(self.repo, touched_paths))

    # a dropped document rides the commit as a deletion, each named once; one the index never knew
    # drops out of the pathspec on its own, and a re-run that changed nothing commits nothing
    dropped = [ str(doc.resolve().relative_to(self.repo)) for doc in self.dropped_docs ]
    touched_paths.extend(rel for rel in dict.fromkeys(dropped) if rel not in touched_paths)

    # the place the document left rides the commit as a deletion too
    if self._relocation is not None:
      left = [ path.relative_to(self.repo).as_posix() for path in self._relocation.sources() ]
      touched_paths.extend(rel for rel in left if rel not in touched_paths)

    # a termination waits until the landed commit is recorded, so a move already committed is never taken back
    with TerminationHold.hold():
      self.has_committed = commit_or_exit(
          self.repo, touched_paths, subject = subject,
          author_name = self.author_name, author_email = self.author_email, repaint = False)

      # from here on the document stays at its new place, whatever fails after
      self._is_settled = True


def main(argv: list[str]) -> int:
  """
  Carry out the decision stdin holds and print what was done as JSON.

  Reads one object. `document`, `title`, `text`, `subject`, `author_name` and `author_email` are required; `move`,
  `products`, `spawns`, `attaches`, `references`, `links_marker` and `writes` are optional. The paths of the
  document, of its move and of `writes` are relative to the settings root; attach and reference targets are relative
  to the checkout. Prints `{"outcome", "links", "spawned", "attached", "populated", "warnings", "committed"}`.

  Guarantees:
    - A refusal or a failure prints the JSON error object on stdout and exits 1, the document at its old path with
      its old bytes. The exception is settings that cannot be read as a JSON object or that resolve no content
      root: `spec_paths.SettingsError` or `spec_paths.VaultRootError` leaves the call with nothing printed on
      stdout, and the `lazycortex-specs` entry answers with exit code 2 and one stderr line.
    - A SIGTERM before the commit puts the document back the same way; one that arrives during the commit lets it
      land. Either way the process ends with exit code 143 and one stderr line.

  Args:
    argv: Command-line arguments, excluding the program name: `--cwd` naming a directory inside the repository.

  Returns:
    Exit code: 0 when the decision is carried out, 143 when the worker was asked to stop.

  Raises:
    SystemExit: With code 1 on a refusal or a failure, with code 2 on an unknown argument.
    spec_paths.SettingsError: When the settings file exists but cannot be read as a JSON object.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """

  # Contract:
  # A logical refusal or a filesystem error of the pass prints the JSON error object on stdout and exits 1, with the
  # document at its old path and its old bytes.

  # Contract:
  # Settings that cannot be read as a JSON object, or that give no content root, MUST leave this call as
  # `spec_paths.SettingsError` or `spec_paths.VaultRootError`, with nothing written and nothing printed on stdout,
  # so the CLI entry ends with exit code 2 and one stderr line.

  # Contract:
  # A SIGTERM before the commit puts the document back at its original path with its original bytes; one that arrives
  # during the commit lets it land. Either way the process ends with exit code 143 and one stderr line, never a
  # traceback.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs enact-decision")
  parser.add_argument(CWD_FLAG, default = None)
  args = parser.parse_args(argv)
  settings_root = spec_locator.query_settings_root(args.cwd).resolve()

  # the runtime asks a worker that outlived its timeout to stop before it kills it; the handler turns that request
  # into an exception the pass rolls back on
  TerminationHold.install()
  try:
    enactor, decision = _read_input(JsonInput.from_stdin(), settings_root)
    enactor.enact(decision)
  except JsonInputError as error:
    exit_logical(str(error))
  except OSError as error:
    scaffold_asset.exit_refused(scaffold_asset.ScaffoldRefusal(_CAT_TECHNICAL, str(error)))
  except WorkerTerminated as stop:
    sys.stderr.write(f"enact-decision: {stop}; the pass stopped\n")
    return EXIT_TERMINATED

  # the answer names what the pass produced
  print(json.dumps({
      OUTCOME_KEY: OUTCOME_SUCCESS,
      # waiver: one-off keys of the verb's own answer, defined by its contract and read back nowhere here
      "links": enactor.links,
      "spawned": [ spell_path(note, settings_root) for note in enactor.spawn_folder_notes ],
      "attached": [ spell_path(note, settings_root) for note in enactor.attach_folder_notes ],
      "populated": [ spell_path(doc, settings_root) for doc in enactor.populated_docs ],
      "warnings": enactor.warnings,
      COMMITTED_KEY: enactor.has_committed,
  }, ensure_ascii = False))
  return 0


def _read_input(given: JsonInput, settings_root: Path) -> tuple[DecisionEnactor, Decision]:
  """
  Read the whole input, checking every field before anything is done.

  Args:
    given: The input.
    settings_root: The settings root, resolved.

  Returns:
    The worker for the document, and the decision it carries out.

  Raises:
    JsonInputError: When a field is missing or wrong, or a path lies outside its place.
    SystemExit: When a product's path is not below the content root, or a sibling CLI cannot be found.
  """
  checkout = spec_locator.query_checkout_toplevel(settings_root).resolve()
  document = resolve_inside(given.read_word(_Field.DOCUMENT), settings_root, checkout)

  # guard: no document, no decision
  if not document.is_file():
    raise JsonInputError(f"no such document: {document}")

  # the targets, each checked for its own shape
  products = [ ProductTarget(entry.read_word(_Field.KEY), entry.read_word(_Field.PATH))
               for entry in given.list_objects(_Field.PRODUCTS) ]
  for product in products:
    require_spec_path(product.key, product.spec_path)
  attaches = [ AttachTarget(_read_place(entry, _Field.TARGET), entry.list_words(_Field.DROP))
               for entry in given.list_objects(_Field.ATTACHES) ]
  references = given.list_words(_Field.REFERENCES)
  for reference in references:
    _require_plain_path(reference, _Field.REFERENCES)

  # the document's way and the further files, their paths resolved the way the catalog's own are
  move = given.find_object(_Field.MOVE)
  relocation = None
  if move is not None:
    relocation = read_relocation(document, move.read_word(_Field.NOTE), move.find_pair(_Field.FOLDER),
                                 settings_root = settings_root, checkout = checkout)
  decision = Decision(
      title = given.read_word(_Field.TITLE), text = given.read_text(_Field.TEXT),
      subject = given.read_word(_Field.SUBJECT),
      move = relocation, products = products,
      spawns = [ _read_spawn(entry) for entry in given.list_objects(_Field.SPAWNS) ],
      attaches = attaches, references = references, links_marker = given.find_word(_Field.LINKS_MARKER),
      writes = [ FileWrite(resolve_inside(entry.read_word(_Field.PATH), settings_root, checkout),
                           entry.read_text(_Field.TEXT))
                 for entry in given.list_objects(_Field.WRITES) ],
  )
  enactor = DecisionEnactor(document = document, settings_root = settings_root,
                            author_name = given.read_word(_Field.AUTHOR_NAME),
                            author_email = given.read_word(_Field.AUTHOR_EMAIL))
  return enactor, decision


def _read_spawn(entry: JsonInput) -> SpawnTarget:
  """
  Read one asset to create.

  Args:
    entry: The asset's object.

  Returns:
    The asset.

  Raises:
    JsonInputError: When a field is missing or wrong, the name is not a bare folder name, or the folder steps out
      of the product.
  """
  slug = entry.read_word(_Field.SLUG)

  # guard: a name with a separator would put the asset somewhere else
  if slug in _STEP_PARTS or "/" in slug or "\\" in slug:
    raise JsonInputError(f"{entry.name}: `slug` must be a bare folder name")
  place = entry.find_word(_Field.PATH) or ""
  if place:
    _require_plain_path(place, f"{entry.name}: path")
  return SpawnTarget(kind = entry.read_word(_Field.TYPE), slug = slug, product = entry.find_word(_Field.PRODUCT),
                     path = place, targets = entry.list_words(_Field.TARGETS))


def _read_place(entry: JsonInput, key: str) -> str:
  """
  Read a path that must stay below the place it starts from.

  Args:
    entry: The object holding the path.
    key: The field.

  Returns:
    The path as given.

  Raises:
    JsonInputError: When the field is missing, or the path is absolute or steps out.
  """
  place = entry.read_word(key)
  _require_plain_path(place, f"{entry.name}: {key}")
  return place


def _require_plain_path(place: str, name: str) -> None:
  """
  Refuse a path that is absolute or steps out of the place it starts from.

  Args:
    place: The path.
    name: How the field is named in the refusal.

  Raises:
    JsonInputError: When the path is no plain relative one.
  """
  # guard: a target outside the repository is nobody's to touch
  if PurePosixPath(place).is_absolute() or ".." in PurePosixPath(place).parts:
    raise JsonInputError(f"`{name}` must be a relative path without `..`: '{place}'")


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
