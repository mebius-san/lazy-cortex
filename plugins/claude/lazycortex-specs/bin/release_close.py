"""
Logic behind the `lazycortex-specs release-close <release-note>` verb — the `Close release` tick of a release.

Closing freezes a built release: its assets are released under the release's version, and the whole set lands in
one commit. A close writes no version file; it only requires the product's version files to read the release's
version. The promises of a close — what refuses it, how the reviews of the release folder are stopped and put back,
which members are released, and who is woken afterwards — live in the docstrings of `close` and `main`.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_types  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import coordinator_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import error_report  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import history_journal  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import note_explainers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_delta  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_plan  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_version  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_halt  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
import version_files  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import (  # noqa: E402
    AssetState, AssetTypeKey, Gate, HistoryEvent, LevelDoc, MemberBuildState, PluginErrorCause, PluginIncident,
    ReleaseKey, SpecMomentKey, SpecStateKey, Stage, StageKey,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from summary_render import apply_container_stats  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_ENCODING = "utf-8"
_TAGS_KEY = "tags"
_TRUE = "true"
_MOMENT_MIDNIGHT = "T00:00:00Z"
_UTC_OFFSET = "+00:00"
_UTC_SUFFIX = "Z"

# The bot identity the closing commit is authored under
CLOSE_NAME = "lazy-spec.release-close"

# The name the close reports a failure on stderr under
_CLOSE_LOG = "release-close"

# Refusal messages
_MSG_CLOSED = "release is already closed"
_MSG_NO_PRODUCT = "no product covers the release note"
_MSG_CANCELLED = "release is cancelled"
_MSG_REBUILD_OWED = "release owes a rebuild"
_MSG_RETEST_OWED = "release owes a test run"

# The suffix of a document that can be under review
_MD_SUFFIX = ".md"

# Result keys and values
_OUTCOME = "outcome"
_REASON = "reason"
_OUTCOME_REFUSED = "refused"
_OUTCOME_CLOSED = "closed"
_OUTCOME_ERROR = "error"
_VERSION = "version"
_ASSETS = "assets"
_VERSION_FILES = "version_files"
_REAPPROVED = "reapproved"
_UNBUILT = "unbuilt"
_CANCELLED = "cancelled"


def _create_refusal(reason: str) -> dict:
  """
  Build a refusal result.

  Args:
    reason: Why nothing was closed.

  Returns:
    `{"outcome": "refused", "reason": <reason>}`.
  """
  return { _OUTCOME: _OUTCOME_REFUSED, _REASON: reason }


def _format_moment(today: str | None) -> str:
  """
  Return the ISO 8601 UTC moment stamped beside the released gate.

  Args:
    today: An ISO date pinned by the caller, or None to read the clock.

  Returns:
    `<today>T00:00:00Z` when a date was pinned, else the current UTC time to the second, `Z`-suffixed.
  """
  # a pinned date is stamped at its midnight; the clock is read otherwise
  if today is not None:
    return f"{today}{_MOMENT_MIDNIGHT}"
  return datetime.now(UTC).replace(microsecond = 0).isoformat().replace(_UTC_OFFSET, _UTC_SUFFIX)


def _parse_moment(raw: str) -> datetime | None:
  """
  Parse an ISO 8601 moment as frontmatter carries it.

  Args:
    raw: The frontmatter value, possibly quoted, `Z`-suffixed or empty.

  Returns:
    The timezone-aware moment, UTC assumed when the text names no offset; None when the text is empty or no moment.
  """
  text = raw.strip().strip("\"'")

  # guard: an empty value names no moment
  if not text:
    return None

  # an unparseable value names no moment either
  try:
    moment = datetime.fromisoformat(text)
  except ValueError:
    return None
  return moment if moment.tzinfo is not None else moment.replace(tzinfo = UTC)


def find_build_moment(fm_values: dict) -> datetime | None:
  """
  Read the moment a release's members were last built from.

  Args:
    fm_values: The release note's parsed frontmatter.

  Returns:
    The release's `spec_impl_build_at`, or its `spec_build_at` when it records no implementation build moment; None
    when it records neither.
  """

  # Domain(spec.lifecycle):
  # # The members were built at the last implementation build
  # A release is built anew when its implementation is, and also when only its tests are rebuilt. A test-only
  # rebuild builds none of the members' code, so the moment the members were built is the last implementation
  # build. A release that records no implementation build moment falls back to its last build of any kind.

  # the implementation build's moment wins; the last build of any kind stands in for it
  return _parse_moment(str(fm_values.get(ReleaseKey.IMPL_BUILD_AT, ""))) \
      or _parse_moment(str(fm_values.get(ReleaseKey.BUILD_AT, "")))


def _read_approval(doc: Path) -> tuple[bool, datetime | None]:
  """
  Read whether a document stands approved, and its approval moment.

  Args:
    doc: The document.

  Returns:
    Whether the document is on disk with `spec_stage: approved`, and its `spec_approved_at` moment, None when it
    carries none or is not on disk.
  """

  # guard: a document not on disk is neither approved nor stamped
  if not doc.is_file():
    return False, None

  # the stage and the approval stamp both come from the document's frontmatter
  fm_values, _end = spec_frontmatter.parse(doc.read_text(encoding = _ENCODING))
  approved = str(fm_values.get(StageKey.STAGE, "")).strip().strip("\"'") == Stage.APPROVED
  return approved, _parse_moment(str(fm_values.get(SpecMomentKey.APPROVED_AT, "")))


def read_member_build_state(vault: Path, note: Path, build_at: datetime | None) -> MemberBuildState:
  """
  Read how an included asset's change stands against the release's last implementation build.

  The member's own product and asset type decide which document starts it.

  Args:
    vault: The vault root holding `.claude/lazy.settings.json`.
    note: The asset's status note.
    build_at: The moment the release's members were last built, or None when the release records none.

  Returns:
    `unbuilt` when the type names a start document that is missing, not approved, or carries no approval moment;
    `reapproved` when the start document, or an approved `ui-design.md` beside it, was approved after `build_at`;
    `built` otherwise, and always for a type naming no start document.
  """

  # Domain(spec.lifecycle):
  # # Only a change that was built ships as released
  # A release ships what its build tested. An included asset whose starting document is missing, is not approved,
  # or carries no approval moment never had an approved change for the build to carry, so it was never built: it
  # takes the version's tag, yet it is not marked released, and the close leaves its state as its own coordinator
  # painted it: no design of it was accepted for the build, so nothing about it is settled by this release. An
  # asset whose starting document, or whose approved interface design, was approved again after the release's
  # members were last built takes the tag and stays unreleased too: the version carries the design that was built
  # and tested, and the new one waits for the next release. Only such a re-approved asset, whose design is
  # accepted, is set awaiting the next release. A release that records no build moment counts every approved
  # member as built.

  # the asset's own product and type name its start document
  fm_values, _end = spec_frontmatter.parse(note.read_text(encoding = _ENCODING))
  _key, record = resolve_product.effective_record_by_path(vault, note.resolve().relative_to(vault).as_posix())
  start_file, _doc_type = asset_types.start_doc(fm_values.get(AssetTypeKey.TYPE, "").strip(), record or {})

  # guard: a type without a start document has no design a build could have missed
  if not start_file:
    return MemberBuildState.BUILT

  # the start document's own approval decides whether there was a change to build
  approved, approved_at = _read_approval(doc_paths.locate(note.parent, start_file))

  # guard: a change never approved with a moment was never built
  if not approved or approved_at is None:
    return MemberBuildState.UNBUILT

  # a later approval than the build, of the design or of the approved interface design, was not built
  ui_approved, ui_approved_at = _read_approval(doc_paths.locate(note.parent, LevelDoc.UI_DESIGN))
  later = [ approved_at, *( [ ui_approved_at ] if ui_approved and ui_approved_at is not None else [] ) ]
  if build_at is not None and any(moment > build_at for moment in later):
    return MemberBuildState.REAPPROVED
  return MemberBuildState.BUILT


def defer_member(note: Path, version: str, *, repaint: bool = True) -> None:
  """
  Tag an asset the build did not carry, re-approved after it or never built, with this version and, when asked, set
  it awaiting the next release.

  Args:
    note: The asset's status note.
    version: The closed version.
    repaint: Whether the asset is painted `awaiting-release`; False keeps the state its own coordinator painted.
  """
  text = note.read_text(encoding = _ENCODING)

  # a member whose change was never built keeps the state its own coordinator paints; only a built design waits
  if repaint:
    text = spec_frontmatter.set_scalar(text, SpecStateKey.STATE, AssetState.AWAITING_RELEASE)
  spec_paths.write_text_atomic(note, _add_version_tag(text, version))


def _add_version_tag(text: str, version: str) -> str:
  """
  Add a version's tag to a note's tags, keeping every tag it already carries.

  Args:
    text: The note's text.
    version: The closed version.

  Returns:
    The text with the version's tag appended, unchanged when the tag is already there.
  """
  # the version's tag joins the tags the asset already carries, earlier release tags included: an asset shipped
  # again in a later release carries every version it changed in
  tags = spec_frontmatter.read_list(text, _TAGS_KEY)
  tag = release_version.render_version_tag(version)
  if tag not in tags:
    return spec_frontmatter.write_list(text, _TAGS_KEY, [ *tags, tag ])
  return text


def _find_all_folder_docs(release_note: Path) -> list[Path]:
  """
  List the markdown documents beside a release note.

  Args:
    release_note: The release's status note.

  Returns:
    The markdown files of the release folder and of its documents' own folders, the note aside, sorted by path.
  """
  # only a markdown document of the release can be under review
  return [ doc for doc in doc_paths.list_documents(release_note.parent) if doc != release_note and doc.is_file() ]


def _find_all_containers(folders: list[Path]) -> list[Path]:
  """
  List the container notes above the given folders.

  Args:
    folders: The folders whose containers count them.

  Returns:
    Every container note above any of the folders, each once, in the order first met.
  """
  # a container counting several folders is listed once
  return list(dict.fromkeys(container for folder in folders for container in flip_gate.containers_above(folder)))


def _refresh_containers(folders: list[Path]) -> list[Path]:
  """
  Refresh the stats region of every container note above the given folders.

  Args:
    folders: The release folder and the folders of the assets the close wrote.

  Returns:
    The container notes whose content changed, each once, in the order first met.
  """
  changed: list[Path] = []
  for folder in folders:
    for container in flip_gate.containers_above(folder):
      # guard: a container an earlier folder already changed is listed once
      if container in changed:
        continue

      # a container whose region moved joins the closing commit
      if apply_container_stats(container):
        changed.append(container)
  return changed


def release_asset(note: Path, version: str, moment: str) -> None:
  """
  Mark one included asset as released by this version: ready for downstream consumers and painted done at once.

  Args:
    note: The asset's status note.
    version: The closed version.
    moment: The ISO 8601 UTC moment the release happened.
  """
  text = note.read_text(encoding = _ENCODING)
  text = spec_frontmatter.set_scalar(text, Gate.RELEASED, _TRUE)
  text = spec_frontmatter.set_scalar(text, f"{Gate.RELEASED}{SpecMomentKey.AT_SUFFIX}", moment)
  text = spec_frontmatter.set_scalar(text, SpecStateKey.STATE, AssetState.DONE)
  spec_paths.write_text_atomic(note, _add_version_tag(text, version))


def close(repo: Path, release_note: Path, *, today: str | None = None) -> dict:
  """
  Close a built release: release its assets and freeze its version.

  A release whose build, merge, tests or settled code plan is not complete is refused.

  The release note itself is marked `spec_released` with its moment, which is what `spec_released` means on a
  release: the release is closed.

  The closed release's section leaves the release owner's plan, when the plan is translated and describes it.

  Once the closing commit has landed, the release owner's level note is woken once (`release-closed`) and so is
  every member the close wrote. The other release owners whose features need a released asset are woken too. The
  wakes are best-effort: any failure finding or waking them is reported to the error ledger as a warning, and never
  changes the outcome of the close.

  No version file is written: the build put the version there, and the close only checks it.

  Once the closing commit has landed, the bugs and changes it released move to the folder of the released assets, in
  a commit of their own and before anybody is woken on them. An asset that something holds stays where it is, and a
  failed move is reported to the error ledger.

  Guarantees:
    - A refused close writes nothing: a cancelled, already closed, unbuilt (`spec_built`, `spec_develop_done`,
      `spec_tests_passing` or `spec_plan_done` not true), rebuild-owing (`spec_rebuild_owed: true`), retest-owing
      (`spec_retest_owed: true`), versionless or uncovered release, a release with an included note missing from
      disk, and a release with a review that could not be stopped, keep every byte of every file.
    - A release whose product names version files (`release.version_files`) is refused before any review is stopped
      when one of them is missing, unreadable, states no single version, or states another version than the
      release's; every file keeps its bytes.
    - A release whose product carries a malformed `release.version_files` setting, or still carries the retired
      `release.manifest`, is refused before any review is stopped; every file keeps its bytes.
    - A close never writes a version file, whether it succeeds, is refused or fails: the files are neither part of
      its commit nor of what it restores.
    - A successful close lands every write — the documents whose review it stopped, the included assets' notes, the
      release note, the release plan and its stored conditions when the release's section left them
      and the container notes whose stats region changed — in one commit under the closing bot identity, so no
      intermediate state of it is ever committed. The move of the finished assets, the owner wake, and anything its
      job later commits are not part of that commit.
    - A member reading `spec_cancelled: true` keeps its bytes in the closing commit, never takes the version's tag
      and is reported under `cancelled`.
    - A member whose start document, or approved `ui-design.md`, was approved after the release's build moment —
      `spec_impl_build_at`, else `spec_build_at` — takes the version's tag but is not released and is reported under
      `reapproved`. Without either moment no approved member counts as re-approved.
    - A member whose start document is missing, not approved, or carries no `spec_approved_at` is treated the same
      way and reported under `unbuilt`, whatever the build moment.
    - A `reapproved` or `unbuilt` member keeps the `spec_state` its own coordinator painted, except a `reapproved`
      member whose note reads `spec_design_done: true`, which reads `awaiting-release`.
    - Every document of the release folder still under review has its review stopped before anything else is
      written; a stop that fails refuses the close and every file keeps its bytes.
    - A stop that fails, and any exception after the stops and before the closing commit has landed, give every
      stopped document, the failing one included, its bytes back and raise again the `job-done` wake of every review
      whose stop cancelled a job or left no readable report.
    - An exception raised while the close writes, before its commit has landed, also restores every held file —
      the release note, the members, the release plan with its stored conditions and the containers —
      and is re-raised.
    - An exception raised after the closing commit has landed restores no file and raises no wake: the committed
      tree stays as HEAD has it, and the exception is re-raised.
    - `assets` lists only the released members, and only those are counted in the History `closed` line.
    - A successful close wakes the release owner, when the release has one, exactly once and only after the
      closing commit has landed. A refusal because a review could not be stopped wakes neither the release owner nor
      any asset the release carries; it only raises again the `job-done` wake of every review whose stop cancelled a
      job or left no readable report. A refusal that comes before any review is stopped wakes nobody.
    - A failure of the owner wake never changes the outcome of the close: the release stays closed and is reported
      as closed.
    - A released bug or change lies on the shelf of released assets when the call returns, unless something holds it
      where it is, its place is taken or the move fails.
    - Every wake the close raises and every member list it returns names a member at the folder it has after the
      move: a finished bug or change that moved, and a member nested in it that moved along, at their new folders.

  Notes:
    - The finished bugs and changes among the members move after the closing commit has landed, in commits of their
      own, and a member nested in one moves along. A moved member that an operator's commit still waits on is woken
      at its new folder.

  Args:
    repo: Repository root — the commit's root.
    release_note: The release's status note.
    today: Optional ISO date pinned into the moment stamped beside each released gate, the release's own included.

  Returns:
    `{"outcome": "closed", "version", "assets", "reapproved", "unbuilt", "cancelled", "version_files"}` on
    success. The four member lists hold repo-relative notes, each where it lies after the call: the released members,
    the members tagged but left awaiting the next release because a later approval was not built, the members tagged
    but left awaiting it because their change was never built, and the cancelled members skipped. A member nested in
    a finished bug or change that moved is named under that asset's new folder. `version_files` holds the version
    file paths as the product's settings name them, empty without any.

    `{"outcome": "refused", "reason"}` when the release reads `spec_cancelled: true`, is already closed, any of
    its `spec_built`, `spec_develop_done`, `spec_tests_passing` or `spec_plan_done` gates is not true, it reads
    `spec_rebuild_owed: true` or `spec_retest_owed: true`, it carries no version, no product covers it, an included
    note is not on disk, the product's version setting is malformed or retired, a version file does not read the
    release's version, or a review in the release folder could not be stopped, the reason then naming that document.
    A refusal gives every stopped document its bytes back; it wakes neither the release owner nor any member, and
    raises again only the `job-done` wake of every review whose stop cancelled a job or left no readable report, so a
    refusal that comes before any review is stopped wakes nobody.

  Raises:
    ValueError: If the settings, the local overlay included, cannot be read (a `spec_paths.SettingsError` naming the
      settings file, also when no core CLI resolves), an included note lies outside `repo`, or the release plan's
      stored conditions cannot be read.
    VaultRootError: If the spec content root cannot be resolved: `spec.vault_root` is refused, or the settings file
      cannot be read as a JSON object.
    RuntimeError: If the history verb refuses to journal a line on the release note.
    subprocess.CalledProcessError: If staging or committing the close fails.
    OSError: If a note cannot be read or written.
    Exception: Any other failure while the close writes, raised again once every stopped review and held file is
      put back.
  """

  # Contract:
  # When the close succeeds, every file it writes MUST land in the one commit it makes, in a repository: the
  # documents whose review it stopped, the included notes, the release note, the release plan with its stored
  # conditions and every container note above the release folder or a written member whose stats region changed;
  # no write of a successful close is left for a later commit. The move of the released assets to their places, the
  # owner wake, and anything the job it starts later commits, follow that commit and are not writes of the close.

  # Contract:
  # A refused close writes nothing: a cancelled, already closed, unbuilt (`spec_built`, `spec_develop_done`
  # or `spec_tests_passing` not true, or `spec_plan_done` not true), rebuild-owing (`spec_rebuild_owed: true`),
  # retest-owing (`spec_retest_owed: true`), versionless or uncovered release, a release with an included note
  # missing from disk, and a release with a review that could not be stopped, keep every byte of every file.

  # Contract:
  # A release whose product names version files (`release.version_files`) is refused before any review is stopped
  # when one of them is missing, unreadable, states no single version, or states another version than the
  # release's; every file keeps its bytes.

  # Contract:
  # A release whose product carries a malformed `release.version_files` setting, or still carries the retired
  # `release.manifest`, is refused before any review is stopped; every file keeps its bytes.

  # Contract:
  # A close NEVER writes a version file, whether it succeeds, is refused or fails: the files are neither part of
  # its commit nor of what it restores.

  # Contract:
  # A member note reading `spec_cancelled: true` is skipped: it keeps its bytes, never takes the version's tag, and
  # is reported under `cancelled`, not under `assets`.

  # Contract:
  # A member whose start document, or approved `ui-design.md`, was approved after the release's build moment
  # (`spec_impl_build_at`, else `spec_build_at`) receives the version's tag but is NOT marked released; it is
  # reported under `reapproved`. A member whose start document is missing, not approved, or carries no approval
  # moment is treated the same and reported under `unbuilt`, with or without a build moment.
  # Without a build moment no approved member counts as re-approved.

  # Contract:
  # A `reapproved` or `unbuilt` member keeps the `spec_state` its own coordinator painted: the close NEVER
  # rewrites it, except for a `reapproved` member whose note reads `spec_design_done: true`, which is painted
  # `awaiting-release`.

  # Contract:
  # Every document of the release folder under review has its review stopped before any other write, and the
  # stopped documents ride the closing commit; a stop that fails refuses the close with every file at its bytes.

  # Contract:
  # Reviews stopped by a close that does not land are put back: a stop that fails, or an exception after the stops
  # and before the closing commit has landed, gives every stopped document, the failing one included, its bytes back
  # and raises again the `job-done` wake of every review whose stop cancelled a job or left no readable report.

  # Contract:
  # An exception raised while the close writes, before its commit has landed, restores every file it holds — the
  # release note, the members, the release plan with its stored conditions and the containers above them — to its
  # bytes from before the call, and is re-raised.

  # Contract:
  # An exception raised after the closing commit has landed restores no file and raises no wake: the committed tree
  # stays as HEAD has it, and the exception is re-raised.

  # Contract:
  # `assets` lists only the members the close released, and only those are counted in the History `closed`
  # line; cancelled, re-approved and unbuilt members are listed under their own keys.

  # Domain(spec.lifecycle):
  # # What a close carries
  # Only a built release is closed: its code is merged, its tests pass and its build is done. A cancelled release
  # is abandoned and a closed one is frozen, so neither can be closed. A closed release carries every member
  # except a cancelled one: an abandoned member ships nothing, takes no version tag and is not counted among the
  # members the release shipped. A release that owes a rebuild is not closed either, because its build no
  # longer matches what it carries. A close deploys nothing: a built release is closed as soon as
  # its closing is asked for, and where its code then runs is not the release's concern.
  # A product file that states another version than the release's stops the close before anything is written,
  # and so does one from which no single version can be read, because what was tested is not what would ship. A new
  # build writes the right version.
  # A close also ends the review of every document in the release folder, so that nothing is still being written
  # into what ships. A close that does not land, because it is refused or because it fails part-way before the
  # closing commit has landed, leaves those reviews exactly as they were, and every review whose stop cancelled a
  # job, or left no readable report to rule that out, has its wake raised again so it carries on, once its
  # document is back as it was; a review whose stop plainly cancelled nothing is not woken. That holds for the review
  # whose own stop failed as well: a refused close wakes it when its report shows a cancelled job or cannot be
  # read. A refusal that comes before any review is stopped has none to wake.
  # A failure after the closing commit has landed puts nothing back: the closed state stands and the failure is
  # reported.

  # Contract:
  # A successful close wakes the release owner, when the release has one, exactly once and only after the
  # closing commit has landed. A close that was refused because a review could not be stopped wakes neither the
  # release owner nor any asset the release carries; the only wakes it raises are the `job-done` wakes of the reviews
  # whose stop cancelled a job or left no readable report to rule that out. A refusal that comes before any review is
  # stopped wakes nobody.

  # Contract:
  # A failure of the owner wake NEVER changes the outcome of the close: the release stays closed and the result
  # is still reported as closed.

  # the release note's own state decides whether there is anything to close
  text = release_note.read_text(encoding = _ENCODING)
  fm_values, _end = spec_frontmatter.parse(text)
  version = fm_values.get(ReleaseKey.VERSION, "").strip()

  # guard: a cancelled release is abandoned, never closed
  if flip_gate.is_true(fm_values, Gate.SPEC_CANCELLED):
    return _create_refusal(_MSG_CANCELLED)

  # guard: a closed release is frozen
  if flip_gate.is_true(fm_values, Gate.RELEASED):
    return _create_refusal(_MSG_CLOSED)

  # guard: the release ladder itself must have reached built — the merged code, the passing tests, the build and
  # the settled code plan, which a rollback can take back into review after the build gates re-closed
  for gate in ( Gate.BUILT, Gate.DEVELOP_DONE, Gate.TESTS_PASSING, Gate.PLAN_DONE ):
    if not flip_gate.is_true(fm_values, gate):
      return _create_refusal(f"release's {gate} is not true")

  # guard: a release that owes a rebuild ships a build that no longer matches what it carries
  if flip_gate.is_true(fm_values, ReleaseKey.REBUILD_OWED):
    return _create_refusal(_MSG_REBUILD_OWED)

  # guard: a release that owes a test run ships a build whose tests no longer stand
  if flip_gate.is_true(fm_values, ReleaseKey.RETEST_OWED):
    return _create_refusal(_MSG_RETEST_OWED)

  # guard: no version, no tag to put on anything
  if not version:
    return _create_refusal(f"release carries no {ReleaseKey.VERSION}")

  # the product record names the files that state the version
  vault = spec_paths.find_settings_root(release_note.resolve().parent)
  owner_key, record = resolve_product.effective_record_by_path(
      vault, release_note.resolve().relative_to(vault).as_posix(),
      products = resolve_product.read_runtime_products(vault))

  # guard: rejects a release note that no product covers
  if owner_key is None or record is None:
    return _create_refusal(_MSG_NO_PRODUCT)

  # the included notes the release names, and those of them no longer on disk
  assets = release_delta.resolve_included_notes(vault, text)
  missing = [ note for note in assets if not note.is_file() ]

  # guard: every included note must be on disk before anything is written — a renamed or deleted asset refuses the
  # close rather than failing it part-way
  if missing:
    return _create_refusal(
        f"included note is missing: {missing[0].resolve().relative_to(repo.resolve()).as_posix()}")

  # the build wrote the version into the files the product names, and the tests ran against it
  try:
    paths = version_files.read_paths(record)
  except ValueError as error:
    return _create_refusal(str(error))

  # guard: a file that states another version would ship a product that was not the one tested
  if (mismatch := version_files.find_mismatch(vault, paths, version)) is not None:
    return _create_refusal(f"{mismatch}; a new build writes it")

  # the operator's plan of the product that holds the release, and the conditions kept for it
  slug = release_note.parent.name
  owner_root = release_note.parent.parent.parent
  plan_files = [ release_plan.plan_path(owner_root), release_plan.state_path(vault, owner_key) ]

  # every review still running in the release folder stops before anything else is written: a frozen release takes
  # no further rounds, and a stop that fails refuses the close with every review taken back
  halt = review_halt.ReviewHalt()

  # guard: a review that cannot be stopped would keep rewriting a frozen release
  if not halt.stop(_find_all_folder_docs(release_note)):
    halt.rollback()
    return _create_refusal(f"{halt.failed_doc.name if halt.failed_doc else ''}: {halt.failure}")

  # every file the close writes is held, so a failure part-way gives each its bytes back and the stopped reviews
  # their wakes
  # noinspection PyBroadException
  try:
    halt.keep([ release_note, *assets, *plan_files,
                *_find_all_containers([ release_note.parent, *( note.parent for note in assets ) ]) ])
    halt.hold_head(repo)

    # a cancelled member is abandoned and ships nothing; a member re-approved after the build ships its built
    # design but stays unreleased; every other carried asset is released by this version
    moment = _format_moment(today)
    build_at = find_build_moment(fm_values)
    cancelled: list[Path] = []
    reapproved: list[Path] = []
    unbuilt: list[Path] = []
    released: list[Path] = []
    for note in assets:
      if flip_gate.is_true(spec_frontmatter.parse(note.read_text(encoding = _ENCODING))[0], Gate.SPEC_CANCELLED):
        cancelled.append(note)
        continue

      # a member the build did not carry is tagged and waits; a built one is released
      build_state = read_member_build_state(vault, note, build_at)
      if build_state == MemberBuildState.BUILT:
        release_asset(note, version, moment)
        released.append(note)
        continue
      member_fm = spec_frontmatter.parse(note.read_text(encoding = _ENCODING))[0]
      defer_member(note, version, repaint = build_state == MemberBuildState.REAPPROVED
                   and flip_gate.is_true(member_fm, Gate.DESIGN_DONE))
      ( reapproved if build_state == MemberBuildState.REAPPROVED else unbuilt ).append(note)

    # every file written so far, for the one commit
    touched = [ release_note, *halt.stopped, *reapproved, *unbuilt, *released ]

    # the release is marked released last and journals the close — the one write that ends its open state
    released_text = spec_frontmatter.set_scalar(text, Gate.RELEASED, _TRUE)
    released_text = spec_frontmatter.set_scalar(released_text, f"{Gate.RELEASED}{SpecMomentKey.AT_SUFFIX}", moment)
    spec_paths.write_text_atomic(release_note, released_text)
    history_journal.append_to_file(
        release_note, note_explainers.history_line(release_note, HistoryEvent.CLOSED, version = version,
                                                   count = str(len(released))),
        today, repo = repo)

    # every container counting the release or a written member reads the new states in the same commit
    written_members = [ *reapproved, *unbuilt, *released ]
    touched.extend(_refresh_containers([ release_note.parent, *( note.parent for note in written_members ) ]))

    # the closed release's passage leaves the operator's plan in the same commit
    touched.extend(release_plan.drop_release(vault, owner_key, owner_root, int(slug) if slug.isdigit() else 0))

    # one commit carries the whole close
    release_version.commit_paths(repo, touched, author = CLOSE_NAME,
                                 subject = f"{CLOSE_NAME}: {version} closed from {release_note.parent.name}")
  # waiver: the rollback boundary catches every exception on purpose, an interrupt included — a write must never
  # outlive a closing commit that did not land, and the exception is re-raised unchanged
  except BaseException:
    # a failure before the closing commit takes every write back; one after it leaves the committed tree alone
    if not halt.rollback_uncommitted():
      sys.stderr.write(f"{_CLOSE_LOG}: failed after the closing commit landed, nothing restored\n")
    raise

  # Contract:
  # A released bug or change MUST lie on the shelf of released assets when the call returns, unless something
  # holds it where it is, its place is taken or the move fails.

  # Contract:
  # Every wake the close raises and every member list it returns MUST name a finished bug or change that moved at
  # its new folder.

  # the bugs and changes it finished go to their shelf before anybody is woken on them, so every wake and the
  # result name the place the asset has from now on; a failure is reported and leaves them where they are
  places = coordinator_dispatch.settle_and_wake(
      list(dict.fromkeys(note.parent for note in [ *released, *reapproved, *unbuilt, *cancelled ])))

  # a member that stays with its marks may still have been carried along by a finished one around it
  released, reapproved, unbuilt, cancelled, written_members = (
      [ places[note.parent] / note.name if note.parent in places else note for note in notes ]
      for notes in ( released, reapproved, unbuilt, cancelled, written_members )
  )

  # the owner's level coordinator is told once the close has landed, so it can rehang `Start release` and rewrite
  # its brief; best-effort, a failing wake never undoes or fails the close but reaches the error ledger, keyed by
  # the release folder the closing commit just carried
  release_rel = _to_relative(repo, [ release_note.parent ])[0]
  try:
    coordinator_dispatch.wake_release_owner_on_close(repo, release_note.parent)
  # waiver: the close is already committed — no failure finding or waking the owner may change its outcome
  except Exception as error:
    sys.stderr.write(f"{_CLOSE_LOG}: owner wake failed after the close: {error}\n")
    error_report.report_marked_warning(
        repo, cause = PluginErrorCause.RELEASE_OWNER_WAKE_FAILED,
        incident = f"{PluginIncident.CLOSE_OWNER_WAKE}{release_rel}", detail = f"{error}",
    )

  # the products whose features needed a released asset are told as well; the call reports its own failures
  coordinator_dispatch.wake_waiting_owners(repo, released)

  # every member the close wrote is told once, so its brief follows the state the close painted on it
  try:
    coordinator_dispatch.wake_release_members(repo, written_members)
  # waiver: the close is already committed — no failure waking a member may change its outcome
  except Exception as error:
    sys.stderr.write(f"{_CLOSE_LOG}: member wake failed after the close: {error}\n")
    coordinator_dispatch.report_failed_wakes(repo, written_members, detail = f"{error}",
                                             cause = PluginErrorCause.RELEASE_MEMBER_WAKE_FAILED)

  # the closed outcome: the version, the assets it carried and the files that state the version
  return {
      _OUTCOME: _OUTCOME_CLOSED, _VERSION: version, _ASSETS: _to_relative(repo, released),
      _REAPPROVED: _to_relative(repo, reapproved), _UNBUILT: _to_relative(repo, unbuilt),
      _CANCELLED: _to_relative(repo, cancelled), _VERSION_FILES: paths,
  }


def _to_relative(repo: Path, notes: list[Path]) -> list[str]:
  """
  Render notes as repo-relative POSIX paths.

  Args:
    repo: Repository root.
    notes: Notes inside the repository.

  Returns:
    One repo-relative path per note, in the given order.
  """
  return [ note.resolve().relative_to(repo.resolve()).as_posix() for note in notes ]


def main(argv: list[str]) -> int:
  """
  Close a release from the command line; `--today` pins the moment stamped beside each released gate.

  The repository root is the top of the checkout that the directory named by the `LAZY_REPO_ROOT` environment
  variable sits in, falling back to the process working directory.

  Guarantees:
    - An exception raised by the close is printed as one JSON object `{"outcome": "error", "reason"}` and ends
      with exit code 2; a refusal ends with exit code 1, and a close with 0.

  Notes:
    - Prints the JSON result of `close` on stdout.

  Args:
    argv: Command-line arguments, excluding the program name.

  Returns:
    Exit code: 0 when closed, 1 on a refusal, 2 when the note does not exist or the close raised, the latter
    printing `{"outcome": "error", "reason"}`.
  """

  # Contract:
  # An exception raised by the close is printed on stdout as the JSON object `{"outcome": "error", "reason"}` and
  # ends the run with exit code 2, so a caller always reads JSON. A refusal ends the run with exit code 1, and only a
  # closed release with 0.

  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs release-close")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("note")
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--today", default = None)
  args = parser.parse_args(argv)
  repo = spec_locator.query_repo_root()
  note = (repo / args.note).resolve()

  # guard: the note names the release; nothing to close without it
  if not note.is_file():
    sys.stderr.write(f"no such note: {note}\n")
    return 2

  # the close's result goes to stdout whole; a failure is reported in the same shape, so a caller always reads JSON
  try:
    result = close(repo, note, today = args.today)
  # waiver: the CLI boundary — every failure of the close is reported as an `error` outcome with exit 2
  except Exception as error:
    print(json.dumps({ _OUTCOME: _OUTCOME_ERROR, _REASON: f"{type(error).__name__}: {error}" }))
    return 2
  print(json.dumps(result))
  return 0 if result[_OUTCOME] == _OUTCOME_CLOSED else 1


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
