"""
Move a finished bug or change onto its shelf and a reopened one back into work, with every link to it following.

Whoever changes an asset's marks calls `settle_quietly` once the change is committed. The minute sweep and the daily
cleanup move the assets that something held at that moment.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Collection, Mapping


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
import doc_folder_commit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_folders  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import error_report  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_plan  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import scaffold_asset  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import summary_render  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from catalog_move import CatalogMove, Relocation  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import (  # noqa: E402
    AssetShelf, AssetTypeKey, ConflictKey, Gate, JobMarker, PluginErrorCause, PluginIncident, SpecKey, SpecValue,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from termination_hold import TerminationHold  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_MD_SUFFIX = ".md"
# The prefix of a hidden folder, which holds tool state and never an asset
_HIDDEN_PREFIX = "."
_SPEC_PATH_KEY = "spec_path"
# The variable that names the bundle of the job a process runs in
_JOB_DIR_ENV = "LAZYCORTEX_JOB_DIR"

# Bot identity of the commits that move an asset to its place
_AUTHOR_NAME = "lazy-spec.asset-place"
_AUTHOR_EMAIL = "lazy-spec.asset-place@bot.invalid"

# waiver: one-off commit subject -- the trailer keeps the git watches asleep, since a move changes no content
_SUBJECT = "{author}: move {names} to its place\n\nLazy-Watch: skip"

# Why an asset stays where it is for now
REASON_REVIEW = doc_folders.REASON_REVIEW
REASON_JOB = doc_folders.REASON_JOB
REASON_DIRTY = doc_folder_commit.REASON_DIRTY
REASON_OCCUPIED = "its place is taken"

# The sidecar fields that track a job which has not been settled yet
_JOB_FIELDS = ( JobMarker.COORDINATOR_JOB, JobMarker.ACTIVE_JOB, JobMarker.REQUIRES_JOB )
_JOB_LISTS = ( JobMarker.COHERENCE_JOBS, JobMarker.SPLIT_JOBS )


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class Settlement:
  """
  What became of the assets that were not at their places.

  Attributes:
    moved: The former folder of each moved asset, mapped to its new one.
    skipped: The folder of each asset left where it is, mapped to the reason.
    relinked: The other documents whose links were rewritten.
  """

  moved: dict[Path, Path] = field(default_factory = dict)
  skipped: dict[Path, str] = field(default_factory = dict)
  relinked: list[Path] = field(default_factory = list)


# ----------------------------------------------------------------------------------------
class _AssetMove(CatalogMove):
  """
  Mover of whole asset folders.
  """

  def plan(self, asset_dir: Path, target: Path) -> None:
    """
    Queue the move of one asset folder.

    Args:
      asset_dir: The asset folder, resolved.
      target: The folder it becomes.
    """
    self._plans.append(Relocation(
        source = asset_dir / f"{asset_dir.name}{_MD_SUFFIX}", note = target / f"{target.name}{_MD_SUFFIX}",
        folder = ( asset_dir, target ),
    ))

  def _relink_wiki(self, text: str, notes: Mapping[str, str], folders: Mapping[str, str]) -> str:
    """
    Rewrite the wikilinks of one document, and the documents its dismissed conflicts name by path.

    Args:
      text: The document's text.
      notes: Old target to new target of each moved note.
      folders: Old prefix to new prefix of each moved folder.

    Returns:
      The text with each of them naming the new place.
    """
    text = super()._relink_wiki(text, notes, folders)
    dismissed = spec_frontmatter.parse(text)[0].get(ConflictKey.DISMISSED)

    # guard: only a note with dismissed conflicts names documents by a plain path
    if not isinstance(dismissed, str) or not dismissed:
      return text
    swapped = dismissed
    for old, new in folders.items():
      swapped = swapped.replace(f'"{old}', f'"{new}')
    return text.replace(dismissed, swapped, 1)


def query_own_job() -> Path | None:
  """
  Name the bundle of the job this process runs in.

  Returns:
    The bundle's folder; None outside a job.
  """
  bundle = os.environ.get(_JOB_DIR_ENV, "")
  return Path(bundle).resolve() if bundle else None


def find_place(settings_root: Path, asset_dir: Path, *, is_cancelled: bool | None = None) -> Path:
  """
  Find the folder an asset belongs in by its marks.

  Args:
    settings_root: The settings root of the asset's catalog.
    asset_dir: The asset folder, holding its status note.
    is_cancelled: Read the asset as cancelled or not, whatever its note says; None reads the note.

  Returns:
    The folder; the asset's own one for an asset of a kind that never moves and for one named like a shelf.

  Raises:
    OSError: When the note cannot be read.
    ValueError: When the note is not UTF-8 text, or the type is not a built-in one and the settings cannot be read or
      the asset lies outside the settings root.
  """

  # Domain(spec.lifecycle):
  # # Where a finished bug or change lies
  # A bug and a change describe one piece of work, so once the work is over they leave the ones still in work: a
  # released one lies among the released, a cancelled one among the cancelled, each in a folder beside the open
  # ones. The cancel decides when an asset is both released and cancelled. The place always follows the marks: an
  # asset with neither mark is back among the ones in work, and a released one whose cancel is lifted goes among
  # the released. A kind that borrows from the bug or the change moves as they do. Every other kind, a feature, a
  # piece of content or a research among them, never moves: a feature describes the product as it works now,
  # whatever release brought it.

  values = spec_frontmatter.parse(spec_paths.read_text(asset_dir / f"{asset_dir.name}{_MD_SUFFIX}"))[0]

  # guard: an asset that took a shelf's name before the name was reserved has no place to move to
  if asset_dir.name in AssetShelf.NAMES or not _is_moving_type(settings_root, asset_dir, values):
    return asset_dir
  home = asset_shelves.home(asset_dir)

  # the cancel decides over the release
  if flip_gate.is_true(values, Gate.SPEC_CANCELLED) if is_cancelled is None else is_cancelled:
    return home.parent / AssetShelf.CANCELLED / home.name
  if flip_gate.is_true(values, Gate.RELEASED):
    return home.parent / AssetShelf.RELEASED / home.name
  return home


def _is_moving_type(settings_root: Path, asset_dir: Path, values: Mapping[str, str]) -> bool:
  """
  Tell whether an asset is of a kind that leaves the work folder once it is finished.

  Args:
    settings_root: The settings root of the asset's catalog.
    asset_dir: The asset folder.
    values: The frontmatter of the asset's note.

  Returns:
    True for a bug, a change and an alias of either.

  Raises:
    ValueError: When the type is not a built-in one and the settings cannot be read or the asset lies outside the
      settings root.
  """
  asset_type = str(values.get(AssetTypeKey.TYPE, "")).strip()

  # the plugin's own types need no look into the product's declarations
  if not asset_type or asset_type in asset_types.builtin_defaults():
    return asset_type in AssetShelf.TYPES
  _key, record = resolve_product.effective_record_by_path(
      settings_root, asset_dir.resolve().relative_to(settings_root.resolve()).as_posix(),
      products = resolve_product.read_runtime_products(settings_root), catalog_guidelines = {})
  return asset_types.alias_base(asset_type, record or {}) in AssetShelf.TYPES


def find_hold(settings_root: Path, asset_dir: Path, *, own_job: Path | None = None) -> str | None:
  """
  Find what keeps an asset where it is for now.

  Args:
    settings_root: The settings root of the asset's catalog.
    asset_dir: The asset folder.
    own_job: The bundle of a job that holds nothing, or None to count every job.

  Returns:
    The reason, an open review of a document inside the folder or a job at work on it; None when nothing holds it.

  Raises:
    OSError: When a document, a job bundle or the job sidecar cannot be read.
    ValueError: When the asset lies outside the checkout.
  """

  # Domain(spec.lifecycle):
  # # An asset at work stays where it is
  # A review and a job write an asset's documents by the path they were given, so an asset moves only once no
  # document inside it is under review and no job works on it, assets nested in it included. The job that itself asks
  # for the cancel to be lifted does not hold the asset it asks about. Uncommitted changes to the files the move
  # would touch keep the asset too, and so does anything already lying at the place it would take. It keeps its new
  # marks meanwhile and moves once nothing holds it, by the daily cleanup at the latest.

  for current, _dirs, files in os.walk(asset_dir):
    for name in files:
      # guard: only a markdown document is ever under review
      if not name.endswith(_MD_SUFFIX):
        continue
      try:
        values = spec_frontmatter.parse(spec_paths.read_text(Path(current) / name))[0]
      except UnicodeDecodeError:
        continue
      if flip_gate.is_true(values, SpecKey.REVIEW_ACTIVE):
        return REASON_REVIEW

  # a job is seen by its bundle, and by the sidecar until its end has been taken in
  is_busy = _is_tracked(flip_gate.repo_root(settings_root), asset_dir, own_job) or \
      doc_folders.is_named_by_job(settings_root, asset_dir, own_job = own_job)
  return REASON_JOB if is_busy else None


def _is_tracked(repo: Path, asset_dir: Path, own_job: Path | None) -> bool:
  """
  Tell whether the job sidecar tracks a job on an asset or on one nested in it.

  Args:
    repo: The root of the checkout.
    asset_dir: The asset folder.
    own_job: The bundle of a job that does not count, or None.

  Returns:
    True when a job other than `own_job` is recorded there as unsettled.

  Raises:
    OSError: When the sidecar cannot be read.
  """
  prefix = f"{spec_job_markers.note_key(repo, asset_dir)}/"
  for key, entry in spec_job_markers.entries(repo).items():
    # guard: a row of an asset lying elsewhere says nothing about this one
    if not key.startswith(prefix):
      continue
    lists = [ entry[name] for name in _JOB_LISTS ]
    jobs = [ entry[name] for name in _JOB_FIELDS ]
    jobs += [ job for listed in lists if isinstance(listed, list) for job in listed ]
    if any(isinstance(job, dict) and not _is_own(job, own_job) for job in jobs):
      return True
  return False


def _is_own(job: Mapping[str, object], own_job: Path | None) -> bool:
  """
  Tell whether a tracked job is the one the caller runs in.

  Args:
    job: The sidecar's record of the job.
    own_job: The bundle of the caller's job, or None.

  Returns:
    True when the record names that bundle.
  """
  return own_job is not None and job.get(JobMarker.JOB_ID) == own_job.name \
      and job.get(JobMarker.EXPERT) == own_job.parent.name


def is_misplaced(asset_dir: Path) -> bool:
  """
  Tell whether an asset lies in another folder than the one its marks name.

  Args:
    asset_dir: The folder.

  Returns:
    True for such an asset; False for one at its place and for a folder that is no asset.

  Raises:
    OSError: When the note cannot be read.
    ValueError: When the settings are needed to judge the type and cannot be read.
  """
  here = asset_dir.resolve()
  return is_asset(here) and find_place(spec_paths.find_settings_root(here), here) != here


def find_all_misplaced(settings_root: Path) -> list[Path]:
  """
  Find every asset of the catalog whose folder does not match its marks.

  Args:
    settings_root: The settings root of the catalog.

  Returns:
    The asset folders, an enclosing asset before the ones nested in it.

  Raises:
    OSError: When a note cannot be read.
    ValueError: When the settings are needed to judge a type and cannot be read.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """
  found: list[Path] = []
  for current, dirs, files in os.walk(spec_paths.spec_content_root(settings_root).resolve()):
    dirs[:] = sorted(name for name in dirs if not name.startswith(_HIDDEN_PREFIX))
    folder = Path(current)

    # guard: only a folder with an asset's status note is an asset
    if f"{folder.name}{_MD_SUFFIX}" not in files or not is_asset(folder):
      continue
    if find_place(settings_root, folder) != folder:
      found.append(folder)
  return found


def is_asset(folder: Path) -> bool:
  """
  Tell whether a folder is an asset.

  Args:
    folder: The folder; it need not exist.

  Returns:
    True when the folder's own note is a status note.

  Raises:
    OSError: When the note cannot be read.
  """
  note = folder / f"{folder.name}{_MD_SUFFIX}"

  # guard: a folder without its note is no asset, and neither is one whose note is no text
  if not note.is_file():
    return False
  try:
    return spec_frontmatter.parse(spec_paths.read_text(note))[0].get(SpecKey.ROLE) == SpecValue.ROLE_STATUS
  except UnicodeDecodeError:
    return False


def settle(settings_root: Path, assets: Collection[Path], *, own_job: Path | None = None,
           is_cancelled: bool | None = None) -> Settlement:
  """
  Move the given assets to the folders their marks name, and commit the moves.

  Guarantees:
    - A move that cannot be committed is taken back whole before the error reaches the caller.
    - A file with uncommitted changes is never moved, rewritten or committed.
    - An asset that something holds, or whose place is taken, stays as it is and never stops the others.
    - A commit of the move carries only the files the move itself carried, rewrote or created.
    - A commit of the move carries the `Lazy-Watch: skip` trailer, so no git watch wakes on it.

  Args:
    settings_root: The settings root of the assets' catalog.
    assets: The asset folders; one already at its place and a folder that is no asset are left alone.
    own_job: The bundle of a job that does not hold an asset, or None to count every job.
    is_cancelled: Read the assets as cancelled or not, whatever their notes say; None reads the notes.

  Returns:
    The assets moved and the ones left where they are.

  Raises:
    subprocess.CalledProcessError: When git fails.
    OSError: When a file cannot be read, moved or written, or git cannot be run.
    ValueError: When the settings or a release plan's stored conditions cannot be read.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
    scaffold_asset.ScaffoldRefusal: When no template of a new shelf's note resolves.
    RuntimeError: When a note's language cannot be resolved.
    WorkerTerminated: When a SIGTERM arrived while a move was being made, in a worker that holds terminations; raised
      once that move is over.
  """

  # Contract:
  # A move that cannot be committed MUST be taken back whole before the error reaches the caller.

  # Contract:
  # A file with uncommitted changes is NEVER moved, rewritten or committed.

  # Contract:
  # An asset that something holds, or whose place is taken, stays as it is and NEVER stops the others.

  # Contract:
  # A commit of the move MUST carry only the files the move itself carried, rewrote or created.

  # Contract:
  # A commit of the move MUST carry the `Lazy-Watch: skip` trailer, so no git watch wakes on it.

  targets = { asset: find_place(settings_root, asset.resolve(), is_cancelled = is_cancelled)
              for asset in assets if is_asset(asset) }
  return move_all(settings_root, targets, own_job = own_job)


def preview_all(settings_root: Path, targets: Mapping[Path, Path], *, own_job: Path | None = None) -> Settlement:
  """
  Judge which assets would move, and write nothing.

  Args:
    settings_root: The settings root of the assets' catalog.
    targets: The new folder of each asset folder; an asset mapped to its own folder is left out.
    own_job: The bundle of a job that does not hold an asset, or None to count every job.

  Returns:
    The assets free to move, outermost first, and the ones something holds. No relinked document is named, and
    uncommitted changes are not judged.

  Raises:
    OSError: When a document, a job bundle or the job sidecar cannot be read.
    ValueError: When an asset lies outside the checkout.
  """
  judged = _judge_all(settings_root, targets, own_job = own_job)

  # an asset inside another moving one goes along with it first, so its new folder lies under the outer one's
  outcome = Settlement(skipped = judged.skipped)
  for asset, there in judged.moved.items():
    place = there
    for outer, outer_there in outcome.moved.items():
      place = _rebase(place, outer.resolve(), outer_there)
    outcome.moved[asset] = place
  return outcome


def _judge_all(settings_root: Path, targets: Mapping[Path, Path], *, own_job: Path | None = None) -> Settlement:
  """
  Judge which assets are free to move, each on its own.

  Args:
    settings_root: The settings root of the assets' catalog.
    targets: The new folder of each asset folder; an asset mapped to its own folder is left out.
    own_job: The bundle of a job that does not hold an asset, or None to count every job.

  Returns:
    The assets free to move, outermost first, and the ones something holds. No relinked document is named, and
    uncommitted changes are not judged.

  Raises:
    OSError: When a document, a job bundle or the job sidecar cannot be read.
    ValueError: When an asset lies outside the checkout.
  """
  outcome = Settlement()
  for asset in sorted(targets, key = lambda path: len(path.parts)):
    here, there = asset.resolve(), targets[asset]

    # guard: an asset at its place has nowhere to go
    if here == there:
      continue
    reason = REASON_OCCUPIED if _is_taken(there) else find_hold(settings_root, here, own_job = own_job)
    if reason is None:
      outcome.moved[asset] = there
    else:
      outcome.skipped[asset] = reason
  return outcome


def move_all(settings_root: Path, targets: Mapping[Path, Path], *, own_job: Path | None = None,
             can_commit: bool = True) -> Settlement:
  """
  Move assets to the given folders, an enclosing asset before the ones nested in it.

  Args:
    settings_root: The settings root of the assets' catalog.
    targets: The new folder of each asset folder; an asset mapped to its own folder is left alone.
    own_job: The bundle of a job that does not hold an asset, or None to count every job.
    can_commit: Whether the moves are committed. When False, uncommitted changes hold nothing either.

  Returns:
    The assets moved and the ones left where they are, each under the path it was given by.

  Raises:
    subprocess.CalledProcessError: When git fails.
    OSError: When a file cannot be read, moved or written, or git cannot be run.
    ValueError: When the settings or a release plan's stored conditions cannot be read.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
    scaffold_asset.ScaffoldRefusal: When no template of a new shelf's note resolves.
    RuntimeError: When a note's language cannot be resolved.
    WorkerTerminated: When a SIGTERM arrived while a move was being made, in a worker that holds terminations; raised
      once that move is over.
  """
  # the assets that have to move and that nothing holds
  judged = _judge_all(settings_root, targets, own_job = own_job)
  outcome = Settlement(skipped = dict(judged.skipped))
  ready = { asset: ( asset.resolve(), there ) for asset, there in judged.moved.items() }

  # an asset nested in one that moves goes in a later round, from the place the first move gave it
  while ready:
    batch = { asset: pair for asset, pair in ready.items()
              if not any(pair[0] != other and pair[0].is_relative_to(other) for other, _there in ready.values()) }
    ready = { asset: pair for asset, pair in ready.items() if asset not in batch }
    _move_batch(settings_root, batch, outcome, can_commit = can_commit)

    # what is still waiting inside an asset that has just moved is now under its new folder
    for asset, ( here, _there ) in batch.items():
      # guard: an asset skipped in this round shifted nothing
      if asset not in outcome.moved:
        continue
      base = outcome.moved[asset]
      ready = { nested: ( _rebase(source, here, base), _rebase(target, here, base) )
                for nested, ( source, target ) in ready.items() }
  return outcome


def _rebase(path: Path, old: Path, new: Path) -> Path:
  """
  Name a path after the folder around it has moved.

  Args:
    path: The path as it was.
    old: The folder that moved.
    new: The folder it became.

  Returns:
    The path under `new`; a path outside `old` stays as it is.
  """
  return new / path.relative_to(old) if path.is_relative_to(old) else path


def _is_taken(place: Path) -> bool:
  """
  Tell whether an asset's place is occupied.

  Args:
    place: The folder the asset would become.

  Returns:
    True when something lies there, or when the shelf's own place is an asset.

  Raises:
    OSError: When a note cannot be read.
  """
  return os.path.lexists(place) or ( place.parent.name in AssetShelf.NAMES and is_asset(place.parent) )


def _move_batch(settings_root: Path, batch: Mapping[Path, tuple[Path, Path]], outcome: Settlement, *,
                can_commit: bool) -> None:
  """
  Move assets that do not contain one another, in one commit, and record what became of each.

  Args:
    settings_root: The settings root of the assets' catalog.
    batch: The former and the new folder of each asset, by the path it was given by.
    outcome: Takes the moved assets, the skipped ones and the relinked documents.
    can_commit: Whether the moves are committed.

  Raises:
    subprocess.CalledProcessError: When git fails.
    OSError: When a file cannot be read, moved or written, or git cannot be run.
    ValueError: When the settings or a release plan's stored conditions cannot be read.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
    scaffold_asset.ScaffoldRefusal: When no template of a new shelf's note resolves.
    RuntimeError: When a note's language cannot be resolved.
    WorkerTerminated: When a SIGTERM arrived while a move was being made, in a worker that holds terminations; raised
      once that move is over.
  """
  mover = _AssetMove(settings_root)
  for here, there in batch.values():
    mover.plan(here, there)
  repo = flip_gate.repo_root(settings_root)
  notes = { here / f"{here.name}{_MD_SUFFIX}" for here, _there in batch.values() }

  # the files the moves carry and the documents they rewrite or recount, as git holds them;
  # the notes come first, because the first file given counts as one git holds
  files = doc_folder_commit.find_committable(repo, sorted((
      ( path, there / path.relative_to(here) ) for here, there in batch.values() for path in _list_files(here)
  ), key = lambda pair: pair[0] not in notes))
  sources = [ source for source, _target in files ]
  relinked = [ *mover.relinked() ]
  above = _find_all_containers([ here for here, _there in batch.values() ])
  planned = _find_all_translated_plans(settings_root, relinked)

  # every file the commit would carry, the containers of the new places and the plans' stored conditions included
  touched = [ *sources, *relinked, *above, *_find_all_containers([ there for _here, there in batch.values() ]),
              *( release_plan.state_path(settings_root, key) for key, _root in planned ) ]
  if can_commit and ( dirty := doc_folder_commit.find_uncommitted(repo, list(dict.fromkeys(touched))) ):
    # guard: a single asset with somebody's uncommitted change around it waits for its author
    if len(batch) == 1:
      outcome.skipped.update(dict.fromkeys(batch, f"{REASON_DIRTY}: {', '.join(dirty)}"))
      return

    # the assets the change does not concern still move, each on its own
    for asset, pair in batch.items():
      _move_batch(settings_root, { asset: pair }, outcome, can_commit = can_commit)
    return

  # the moves, their traces and the commit are one step
  with TerminationHold.hold():
    traces = _Traces(settings_root)
    moved_files = [ target for _source, target in files ]
    try:
      after = mover.run()
      traces.write([ pair[1] for pair in batch.values() ], above, planned)
      if can_commit:
        flip_gate.commit_paths(
            repo, list(dict.fromkeys([ *sources, *moved_files, *after, *traces.written ])),
            subject = _SUBJECT.format(author = _AUTHOR_NAME, names = ", ".join(asset.name for asset in batch)),
            author_name = _AUTHOR_NAME, author_email = _AUTHOR_EMAIL,
        )
    # the roll-back is the only thing this handler adds; the failure is re-raised exactly as it arrived
    except Exception:
      traces.undo()
      mover.undo()
      if can_commit:
        doc_folder_commit.forget_new(repo, [ *moved_files, *traces.seeded ])
      raise

  # the runtime rows follow the notes they are kept for
  outcome.moved.update({ asset: pair[1] for asset, pair in batch.items() })
  outcome.relinked.extend(doc for doc in after if doc not in moved_files and doc not in outcome.relinked)
  spec_job_markers.follow_moved(repo)


def _list_files(folder: Path) -> list[Path]:
  """
  List every file under a folder.

  Args:
    folder: The folder.

  Returns:
    The files, folder by folder.
  """
  return [ Path(current) / name for current, _dirs, files in os.walk(folder) for name in sorted(files) ]


def _find_all_containers(assets: Collection[Path]) -> list[Path]:
  """
  Find the notes above some assets that count them.

  Args:
    assets: The asset folders.

  Returns:
    The container notes, each once.
  """
  return list(dict.fromkeys(note for asset in assets for note in flip_gate.containers_above(asset)))


def _find_all_translated_plans(settings_root: Path, relinked: Collection[Path]) -> list[tuple[str, Path]]:
  """
  Find the release plans a move rewrites links in while their conditions still stand for their text.

  Args:
    settings_root: The settings root of the catalog.
    relinked: The documents the move rewrites.

  Returns:
    The release owner's product key and root folder of each such plan.

  Raises:
    ValueError: When the settings or a plan's stored conditions cannot be read.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """
  # guard: no release plan is rewritten, so the settings need not be read
  if not any(release_plan.is_plan_file(doc) for doc in relinked):
    return []
  products = resolve_product.read_runtime_products(settings_root)
  content_root = spec_paths.spec_content_root(settings_root)
  rewritten = { doc.resolve() for doc in relinked }
  owners = [ ( key, content_root / products[key][_SPEC_PATH_KEY] )
             for key, path in release_plan.find_all_plan_files(settings_root, products).items()
             if path.resolve() in rewritten ]
  return [ ( key, root ) for key, root in owners
           if ( plan := release_plan.read_plan(settings_root, key, root) ) is not None and plan.translated ]


# ----------------------------------------------------------------------------------------
class _Traces:
  """
  What a move leaves around the moved assets: the shelves' notes, the counts above and the release plans' conditions.
  """

  def __init__(self, settings_root: Path) -> None:
    """
    Start with nothing written.

    Args:
      settings_root: The settings root of the catalog.
    """
    self._settings_root = settings_root
    self._before: dict[Path, bytes] = {}

    # the notes written for shelves that had none, and every file written, those notes included
    self.seeded: list[Path] = []
    self.written: list[Path] = []

  def write(self, assets: Collection[Path], above: Collection[Path], plans: Collection[tuple[str, Path]]) -> None:
    """
    Seed the notes of new shelves, recount the containers and keep the release plans translated.

    Args:
      assets: The asset folders at their new places.
      above: The container notes above their former places.
      plans: The product key and root folder of each plan whose links the move rewrote.

    Raises:
      OSError: When a file cannot be read or written.
      ValueError: When the settings or a plan's stored conditions cannot be read.
      scaffold_asset.ScaffoldRefusal: When no template of a shelf's note resolves.
      RuntimeError: When a note's language cannot be resolved.
    """
    products, guidelines = resolve_product.read_runtime_catalog(self._settings_root)

    # Domain(spec.notes):
    # # A shelf is a folder with a note of its own
    # The folder of the released assets and the one of the cancelled are made when the first asset arrives, each
    # with a note that counts what lies in it. The folder around them and the product count the finished assets
    # together with the ones in work, so finishing an asset never lowers a total.

    # a shelf made by this move gets its note, from the template of an asset lying on it
    for shelf in dict.fromkeys(asset.parent for asset in assets if asset_shelves.is_shelf(asset.parent)):
      self._seed(shelf, next(asset for asset in assets if asset.parent == shelf), products, guidelines)

    # every container that counted an asset before or counts it now
    for note in dict.fromkeys([ *_find_all_containers(assets), *above ]):
      before = note.read_bytes()
      if summary_render.apply_container_stats(note, products = products, catalog_guidelines = guidelines):
        self._before.setdefault(note, before)
        self.written.append(note)

    # a rewritten link changes nothing the plan says
    for key, root in plans:
      state = release_plan.state_path(self._settings_root, key)
      self._before[state] = state.read_bytes()
      self.written.append(release_plan.keep_translated(self._settings_root, key, root))

  def _seed(self, shelf: Path, asset: Path, products: dict, guidelines: dict[str, list[str]]) -> None:
    """
    Write a shelf's own note when it has none and a product owns the folder.

    Args:
      shelf: The shelf.
      asset: An asset lying on it, whose type supplies the note's template.
      products: The products registry.
      guidelines: The catalog-wide guidelines.

    Raises:
      OSError: When the note cannot be written.
      ValueError: When the settings cannot be read.
      scaffold_asset.ScaffoldRefusal: When no template resolves.
      RuntimeError: When the note's language cannot be resolved.
    """
    note = shelf / f"{shelf.name}{_MD_SUFFIX}"
    key, record = resolve_product.effective_record_by_path(
        self._settings_root, shelf.relative_to(self._settings_root.resolve()).as_posix(), products = products,
        catalog_guidelines = guidelines)

    # guard: the note is there already, or no product owns the folder and nothing counts it
    if note.exists() or key is None or record is None:
      return
    asset_type = asset_types.type_of(asset / f"{asset.name}{_MD_SUFFIX}")
    scaffold_asset.ensure_group_note(
        self._settings_root.resolve(), shelf, asset_type = asset_type, owner_key = key, owner_record = record,
        alias_base = asset_types.alias_base(asset_type, record), products = products,
        catalog_guidelines = guidelines)
    self.seeded.append(note)
    self.written.append(note)

  def undo(self) -> None:
    """
    Take back everything written.

    Raises:
      OSError: When a file cannot be written or removed.
    """
    for path, before in self._before.items():
      path.write_bytes(before)
    for note in self.seeded:
      note.unlink(missing_ok = True)


def settle_all(settings_root: Path, *, dry_run: bool = False) -> list[str]:
  """
  Move every asset of the catalog that is not at its place and that nothing holds any more.

  Guarantees:
    - A dry run writes and commits nothing.

  Args:
    settings_root: The settings root of the catalog.
    dry_run: When True, name the assets and move nothing.

  Returns:
    The moved assets, each by its former folder relative to the settings root. A dry run names every misplaced asset
    that nothing holds and whose place is free, without judging whether its files are committed.

  Raises:
    subprocess.CalledProcessError: When git fails.
    OSError: When a file cannot be read, moved or written, or git cannot be run.
    ValueError: When the settings or a release plan's stored conditions cannot be read.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
    scaffold_asset.ScaffoldRefusal: When no template of a new shelf's note resolves.
    RuntimeError: When a note's language cannot be resolved.
    WorkerTerminated: When a SIGTERM arrived while a move was being made, in a worker that holds terminations; raised
      once that move is over.
  """

  # Contract:
  # A dry run MUST write and commit nothing.

  root = settings_root.resolve()
  misplaced = find_all_misplaced(root)
  moved = ( preview_all(root, { asset: find_place(root, asset) for asset in misplaced }) if dry_run
            else settle(root, misplaced) ).moved
  return [ asset.relative_to(root).as_posix() for asset in moved ]


def settle_quietly(assets: Collection[Path], *, own_job: Path | None = None,
                   is_cancelled: bool | None = None) -> dict[Path, Path]:
  """
  Move assets whose marks have just changed, keeping a failure from the change that is already committed.

  Guarantees:
    - A failure of the move never reaches the caller; it is reported to the error ledger as a warning.
    - Each moved asset is keyed by the path the caller gave it as.

  Args:
    assets: The asset folders, all of one catalog.
    own_job: The bundle of a job that does not hold an asset, or None to count every job.
    is_cancelled: Read the assets as cancelled or not, whatever their notes say; None reads the notes.

  Returns:
    The former folder of each given asset that lies elsewhere now, mapped to its new one: an asset that moved, also
    when a later part of the call failed, and one carried along by the asset around it.

  Raises:
    WorkerTerminated: When a SIGTERM arrived while a move was being made, in a worker that holds terminations.
  """

  # Contract:
  # A failure of the move NEVER reaches the caller, whose change of the marks has already landed; it is reported to
  # the error ledger as a warning.

  # Contract:
  # Each moved asset MUST be keyed by the path the caller gave it as, so the caller finds its new folder under that
  # very path.

  # guard: nothing to move
  if not assets:
    return {}
  settings_root: Path | None = None
  try:
    settings_root = spec_paths.find_settings_root(next(iter(assets)).resolve()).resolve()
    settle(settings_root, assets, own_job = own_job, is_cancelled = is_cancelled)
  # waiver: the marks are already committed — no failure of the move that follows may change that outcome; a refused
  # content root is a `BaseException`
  except ( Exception, spec_paths.VaultRootError ) as error:  # pylint: disable=broad-exception-caught
    _report_failure(assets, error)

  # the tree says where each asset lies now, a move that landed before a failure and one made by an asset around it
  # included
  return { asset: place for asset in assets if settings_root is not None and not asset.exists()
           and ( place := asset_shelves.locate(settings_root, asset.resolve()) ) is not None }


def _report_failure(assets: Collection[Path], failure: BaseException) -> None:
  """
  Report a failed move to the error ledger, one incident per asset.

  Args:
    assets: The asset folders of the move.
    failure: What went wrong.
  """
  sys.stderr.write(f"asset-place: {failure!r}\n")
  try:
    for asset in assets:
      repo = flip_gate.repo_root(asset.resolve())
      error_report.report_marked_warning(
          repo, cause = PluginErrorCause.ASSET_PLACE_FAILED, detail = f"{type(failure).__name__}: {failure}",
          incident = f"{PluginIncident.ASSET_PLACE}"
                     f"{spec_job_markers.note_key(repo, asset / f'{asset.name}{_MD_SUFFIX}')}")
  # waiver: reporting never breaks the work — the failure itself is already on stderr
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"asset-place: the failure was not reported: {error!r}\n")
