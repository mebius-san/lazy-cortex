"""
Advancing one upstream unit: its mirror, its status, the request opened from it and the release from that request.
"""
from __future__ import annotations

import os
import shutil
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
import pilot_errors  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_git  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_lockit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_requests  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_upstream_config  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_upstream_fetch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_upstream_mirror  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_upstream_notes  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_upstream_plan  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_upstream_keys import (  # noqa: E402
    NoteHeading, UPSTREAM_FROZEN_STATUSES, UnitDir, UpstreamAction, UpstreamKey, UpstreamSetting,
    UpstreamStatus,
)


# The identity every commit of the mirror lands under.
_BOT_NAME = "lazy-pilot.upstream-tick"
_BOT_EMAIL = "lazy-pilot.upstream-tick@bot.invalid"

# The readiness flag of an asset status note of the spec catalog, and the role such a note carries.
_RELEASED_KEY = "spec_released"
_ROLE_STATUS = "status"

# The lockit key of the history line an accepted request leaves on its unit.
_PROCESSED_LINE = "history.request-processed"

# Statuses a released-gated unit may hold onto instead of advancing into a fresh new/drifted
# transition.
_GATE_HOLD_STATUSES = (UpstreamStatus.NEW, UpstreamStatus.DRIFTED, UpstreamStatus.PROCESSED)


def commit_paths(repo: Path, paths: list[Path], subject: str, *,
                  deferred_write: tuple[Path, str] | None = None) -> bool:
  """
  Commit a fixed path set under this module's bot identity, when those paths changed this tick.

  Notes:
    - Only changes of `paths` count; the operator's staged files never ride into the commit.
    - Any `.md` path among `paths` has its icon repaint folded into this same commit.
    - A `deferred_write` reaches its final path only after the repaint, so a process death before
      then leaves the previously committed file untouched.

  Args:
    repo: Repository root.
    paths: Paths to commit, absolute or repo-relative.
    subject: The commit subject line.
    deferred_write: Optional `(path, text)` pair written after the repaint and right before the commit.

  Returns:
    `True` when a commit was made; `False` when the paths held no change this tick.

  Raises:
    subprocess.CalledProcessError: If the commit fails.
  """

  # the shared pathspec commit under this module's own bot identity: each note's icon repaint folded in, the
  # held-back write landed past the slow repaint step, and the operator's staged entries left out
  return pilot_git.commit_paths(
      repo, paths, subject = subject, author_name = _BOT_NAME, author_email = _BOT_EMAIL,
      deferred_write = deferred_write,
  )


def _commit_unit(
    repo: Path, unit_dir: Path, unit_path: str, status: str, *, extra_paths: tuple[Path, ...] = (),
    note_text: str | None = None,
) -> bool:
  """
  Commit one unit's whole directory (plus any extra paths) under this module's bot identity,
  when those paths changed this tick.

  Args:
    repo: Repository root.
    unit_dir: The unit's own directory (`source/`, `processed/`, and its note).
    unit_path: The unit's own path, for the commit subject.
    status: The unit's freshly computed status, for the commit subject.
    extra_paths: Additional paths to commit alongside `unit_dir` — Phase C's own freshly written
      request file, committed together with the note that links to it.
    note_text: The unit note's freshly rendered text, written by `commit_paths` only after the
      repaint step; `None` when the caller already wrote the note itself.

  Returns:
    `True` when a commit was made; `False` when the unit held no change this tick.
  """
  # the unit's own note, named for repaint purposes — `unit_dir` alone is a directory, and
  # `commit_paths` only repaints paths it can see end in `.md`
  note_path = unit_dir / f"{unit_dir.name}{pilot_keys.MD_SUFFIX}"
  return commit_paths(
      repo, [unit_dir, note_path, *extra_paths], f"lazy-pilot.upstream-tick: {unit_path} -> {status}",
      deferred_write = ( note_path, note_text ) if note_text is not None else None,
  )


def _is_release_gated(source_dir: Path, unit_title: str) -> bool:
  """
  Check whether a unit's own canon note, as the given directory holds it, is an unreleased status note.

  A root folder-note, same-named as the unit itself, that is an asset status note (`spec_role: status`) and does
  not carry `spec_released: true` gates the unit: the upstream asset is not ready for a downstream consumer such
  as this repo. A unit with no root note, or one whose note states no status role in its frontmatter, is ungated.
  A note that is not UTF-8 text is not judged and raises.

  Args:
    source_dir: The directory holding the unit's files: its `source/` mirror, a fresh mirror or the fetched clone.
    unit_title: The unit's own directory basename (the canon note's expected filename stem).

  Returns:
    `True` only when the canon note exists, is a status note, and its `spec_released` is not true.

  Raises:
    UnicodeDecodeError: When the canon note is not UTF-8 text.
    OSError: When the canon note cannot be read.
  """
  canon = source_dir / f"{unit_title}{pilot_keys.MD_SUFFIX}"

  # guard: no root note mirrored for this unit — ungated
  if not canon.is_file():
    return False

  # the canon note's frontmatter carries both its role and its readiness flag
  fm, _end = pilot_frontmatter.parse(canon.read_text(encoding = "utf-8"))

  # guard: a note that is not an asset status note carries no readiness flag — ungated
  if fm.get(pilot_keys.DocKey.ROLE, "").strip() != _ROLE_STATUS:
    return False

  # an asset status note is ready only once it is released
  return not pilot_frontmatter.is_true(fm, _RELEASED_KEY)


def wikilink_target(raw: str) -> str:
  """
  Strip a frontmatter-scalar `[[path]]` wikilink down to its bare target.

  Args:
    raw: The raw frontmatter scalar, e.g. `[[requests/foo]]`.

  Returns:
    The bare target path, e.g. `requests/foo`.
  """
  return raw.strip().strip('"').strip("'").split("|")[0].strip("[]")


def read_request_frontmatter(repo: Path, wikilink: str) -> dict | None:
  """
  Read one request file's frontmatter from its wikilink target.

  Args:
    repo: Repository root the wikilink is relative to.
    wikilink: The request file's repo-relative wikilink target (`.md` suffix dropped).

  Returns:
    The parsed frontmatter dict, or `None` when the target no longer resolves to a file — a
    dangling mutex Phase A leaves for the doctor rather than guessing at.
  """
  path = repo / f"{wikilink}{pilot_keys.MD_SUFFIX}"

  # guard: the request was deleted by hand — nothing to read
  if not path.is_file():
    return None
  fm, _end = pilot_frontmatter.parse(path.read_text(encoding = "utf-8"))
  return fm


def _dispatch_request(
    repo: Path, unit_dir: Path, note_path: Path, unit_path: str,
    source_cfg: dict, resume_status: str, revision: str,
    skipped_current: list[dict], existing_body: str,
) -> tuple[bool, str]:
  """
  Phase C: open one request from a ticked `# Actions` checkbox and freeze the unit onto it.

  Write order is fail-safe: the note (status `in-review`, request link, checkbox gone) is
  written before the request file, and both land in one atomic commit — a crash mid-write leaves
  a doctor-visible dangling state rather than two requests for the same change.

  Args:
    repo: Repository root.
    unit_dir: The unit's own directory.
    note_path: The unit note's own path.
    unit_path: The unit's own path, relative to its mount's `source_path`.
    source_cfg: The owning source's config record.
    resume_status: `UpstreamStatus.NEW` or `UpstreamStatus.DRIFTED` — the content status this
      tick's fresh sync computed (the unit's own, unshadowed by any postpone toggle).
    revision: Source commit SHA this tick's fresh `source/` was synced from.
    skipped_current: This tick's freshly computed current-state skip entries.
    existing_body: The note's body text as it stood before this tick's own rewrite.

  Returns:
    `(had_work, status)` — `True, UpstreamStatus.IN_REVIEW` once committed.
  """
  # diff the freshly-synced source/ against the last accepted snapshot for the request's lists
  source_dir = unit_dir / UnitDir.SOURCE
  processed_dir = unit_dir / UnitDir.PROCESSED
  skipped_processed = pilot_upstream_notes.extract_skipped(existing_body, NoteHeading.SKIPPED_PROCESSED)
  added, modified, removed, skip_changed = pilot_upstream_mirror.diff_unit(
      source_dir, processed_dir, skipped_current, skipped_processed,
  )

  # resolve where the request lands and what it links back to — repo-relative throughout;
  # `full_unit_path` doubles as the `## Material` section's literal Read target
  note_wikilink = str(note_path.resolve().relative_to(repo).with_suffix(""))
  full_unit_path = str(unit_dir.resolve().relative_to(repo))
  slug = unit_path.rsplit("/", 1)[-1]
  requests_dir = pilot_requests.requests_dir(repo)
  requests_dir.mkdir(parents = True, exist_ok = True)
  request_path = requests_dir / f"{pilot_requests.pick_free_name(requests_dir, slug)}{pilot_keys.MD_SUFFIX}"
  request_wikilink = str(request_path.resolve().relative_to(repo).with_suffix(""))

  # fail-safe write order: the note, frozen onto the request that's about to exist, lands before
  # the request file, and both ride one commit, so a crash mid-write leaves a doctor-visible
  # dangling note rather than two requests for the same change
  new_note_text = pilot_upstream_notes.render_unit_note(
      unit_path = unit_path, status = UpstreamStatus.IN_REVIEW, revision = revision,
      url = source_cfg.get(UpstreamSetting.URL, ""), skipped_current = skipped_current,
      skipped_processed = skipped_processed, history_body = pilot_upstream_notes.history_section(existing_body),
      request_wikilink = request_wikilink, lang = pilot_lockit.resolve_repo_language(repo),
  )
  pilot_paths.write_text_atomic(note_path, new_note_text)
  pilot_paths.write_text_atomic(request_path, pilot_upstream_notes.render_request_body(
      unit_path = full_unit_path, note_wikilink = note_wikilink, reason = resume_status,
      revision = revision, added = added, modified = modified, removed = removed,
      skip_changed = skip_changed,
  ))
  return _commit_unit(
      repo, unit_dir, unit_path, UpstreamStatus.IN_REVIEW, extra_paths = (request_path,),
  ), UpstreamStatus.IN_REVIEW


def _accept_unit(
    repo: Path, unit_dir: Path, unit_path: str, source_url: str,
    revision: str, existing_body: str, wikilink: str,
) -> tuple[bool, str]:
  """
  Phase A, accepted branch: replace `processed/` with `source/` and close the review out.

  Args:
    repo: Repository root.
    unit_dir: The unit's own directory.
    unit_path: The unit's own path, relative to its mount's `source_path`.
    source_url: The owning source's configured git URL.
    revision: The note's own recorded `spec_upstream_revision` value, carried through unchanged.
    existing_body: The note's body text as it stood before this tick.
    wikilink: The closed request's own wikilink target, for the `# History` line.

  Returns:
    `(had_work, status)` — `status` is always `UpstreamStatus.PROCESSED`.
  """

  # Domain(pilot.upstream):
  # # Accepting a unit replaces its tracked baseline wholesale, never merges onto it
  # When an upstream unit's proposed change is accepted, the baseline snapshot becomes an exact
  # copy of what was just reviewed — not the previous baseline plus whatever changed. A file the
  # source dropped in this round disappears from the baseline too, so the baseline can never
  # accumulate content upstream no longer carries, and always reflects exactly what was reviewed
  # and approved, nothing more and nothing less.

  source_dir = unit_dir / UnitDir.SOURCE
  processed_dir = unit_dir / UnitDir.PROCESSED

  # processed/ is REPLACED, not merged — a file the source dropped must disappear from the
  # snapshot too
  if processed_dir.is_dir():
    shutil.rmtree(processed_dir)
  shutil.copytree(source_dir, processed_dir)
  skipped_current = pilot_upstream_notes.extract_skipped(existing_body, NoteHeading.SKIPPED_CURRENT)

  # the repo language feeds both the History line and the note render; the resolver walks to
  # the settings root and reads config, so one lookup serves both
  repo_language = pilot_lockit.resolve_repo_language(repo)

  # the localized narrative tail of the processed-request History line
  processed_tail = pilot_lockit.Lockit.text(_PROCESSED_LINE, repo_language).format(wikilink = wikilink)
  history_body = pilot_upstream_notes.journal_history(repo, existing_body, processed_tail)
  new_text = pilot_upstream_notes.render_unit_note(
      unit_path = unit_path, status = UpstreamStatus.PROCESSED, revision = revision,
      url = source_url, skipped_current = skipped_current, skipped_processed = skipped_current,
      history_body = history_body, lang = repo_language,
  )
  return (
      _commit_unit(repo, unit_dir, unit_path, UpstreamStatus.PROCESSED, note_text = new_text),
      UpstreamStatus.PROCESSED,
  )


def release_unit(
    repo: Path, unit_dir: Path, unit_path: str, source_url: str,
    revision: str, existing_body: str, fallback_status: str, history_note: str,
) -> tuple[bool, str]:
  """
  Phase A, release branch: unfreeze a unit whose review closed without an accepted routing.

  Covers both a review the operator stopped without a verdict and a routing decision that named
  no applicable target — the two differ only in the `# History` line, since neither one
  remembers anything about the specific state that was under review (the operator can always
  postpone the released unit if the source state itself is the problem).

  Args:
    repo: Repository root.
    unit_dir: The unit's own directory.
    unit_path: The unit's own path, relative to its mount's `source_path`.
    source_url: The owning source's configured git URL.
    revision: The note's own recorded `spec_upstream_revision` value, carried through unchanged.
    existing_body: The note's body text as it stood before this tick.
    fallback_status: `UpstreamStatus.DRIFTED` when `processed/` already exists, else
      `UpstreamStatus.NEW` — the unit's own fetch/detect ladder position minus the freeze.
    history_note: The closing outcome's own one-line message (no date/author prefix).

  Returns:
    `(had_work, status)` — `status` is `fallback_status`.
  """
  skipped_current = pilot_upstream_notes.extract_skipped(existing_body, NoteHeading.SKIPPED_CURRENT)
  skipped_processed = pilot_upstream_notes.extract_skipped(existing_body, NoteHeading.SKIPPED_PROCESSED)
  history_body = pilot_upstream_notes.journal_history(repo, existing_body, history_note)
  new_text = pilot_upstream_notes.render_unit_note(
      unit_path = unit_path, status = fallback_status, revision = revision, url = source_url,
      skipped_current = skipped_current, skipped_processed = skipped_processed,
      history_body = history_body, lang = pilot_lockit.resolve_repo_language(repo),
  )
  return (
      _commit_unit(repo, unit_dir, unit_path, fallback_status, note_text = new_text),
      fallback_status,
  )


def _advance_frozen_unit(
    repo: Path, unit_dir: Path, unit_path: str,
    existing_fm: dict, existing_body: str, source_url: str,
) -> tuple[bool, str]:
  """
  Phase A: decide one in-review unit's fate from its linked request's own current state.

  Args:
    repo: Repository root.
    unit_dir: The unit's own directory.
    unit_path: The unit's own path, relative to its mount's `source_path`.
    existing_fm: The note's own frontmatter, as read before this tick.
    existing_body: The note's body text as it stood before this tick.
    source_url: The owning source's configured git URL.

  Returns:
    `(had_work, status)` — a release or accept outcome's own result, or `(False,
    UpstreamStatus.IN_REVIEW)` when the unit stays frozen.
  """
  revision = existing_fm.get(UpstreamKey.REVISION, "")
  request_raw = existing_fm.get(UpstreamKey.REQUEST)

  # guard: no request link recorded on the note — nothing to unfreeze against
  if not request_raw:
    return False, UpstreamStatus.IN_REVIEW
  wikilink = wikilink_target(request_raw)
  request_fm = read_request_frontmatter(repo, wikilink)

  # guard: the linked request no longer resolves — a dangling mutex, the doctor's own scope
  if request_fm is None:
    return False, UpstreamStatus.IN_REVIEW

  # a released unit's own ladder position, minus the freeze — used by every release branch
  processed_dir = unit_dir / UnitDir.PROCESSED
  fallback_status = UpstreamStatus.DRIFTED if processed_dir.is_dir() else UpstreamStatus.NEW
  request_status = request_fm.get(pilot_keys.DocKey.REQUEST_STATUS, "")

  # the closed outcome ladder: accepted, technically-failed routing, operator-stopped
  if request_status == pilot_keys.RequestStatus.ACCEPTED:
    return _accept_unit(
        repo, unit_dir, unit_path, source_url, revision, existing_body, wikilink,
    )
  if request_status == pilot_keys.RequestStatus.REJECTED:
    return release_unit(
        repo, unit_dir, unit_path, source_url, revision, existing_body, fallback_status,
        f"routing on [[{wikilink}]] named no applicable target — released to {fallback_status}",
    )
  review_active = pilot_frontmatter.is_true(request_fm, pilot_keys.ReviewKey.ACTIVE)
  review_result = request_fm.get(pilot_keys.ReviewKey.RESULT, "")
  if request_status == pilot_keys.RequestStatus.DRAFT and not review_active and not review_result:
    return release_unit(
        repo, unit_dir, unit_path, source_url, revision, existing_body, fallback_status,
        f"review stopped on [[{wikilink}]] without a verdict — released to {fallback_status}",
    )

  # still under active review, or awaiting the apply pass — stay frozen
  return False, UpstreamStatus.IN_REVIEW


def advance_unit(
    repo: Path, repo_key: str, mount: str, unit_path: str,
    source_cfg: dict, mount_cfg: dict, tree_paths: list[str], tree_error: str | None,
    mount_refused: bool, max_bytes: int, sync_errors: list[str],
) -> tuple[bool, str | None]:
  """
  Advance one unit's recorded state for this tick — all three phases, one unit.

  Dispatches to Phase A for an in-review unit and to Phase C for
  a `new`/`drifted`/`postponed` unit whose `# Actions` checkbox the
  operator ticked in a prior commit; otherwise runs Phase B's own fetch/detect/render ladder.

  Notes:
    - Ticking both the primary action checkbox and the `POSTPONE` checkbox in the same commit
      resolves to the primary take-into-work action; postpone never takes effect
      when both are ticked together.
    - A unit whose sync reports an error also opens a warning incident in the error ledger (cause
      `upstream-sync-failed`); the unit's next clean sync closes it, and so does the unit being held behind the
      release gate, becoming excluded, or becoming orphaned.

  Args:
    repo: Repository root.
    repo_key: The unit's source key.
    mount: The unit's mount name.
    unit_path: The unit's own path, relative to the mount's `source_path`.
    source_cfg: The owning source's config record.
    mount_cfg: The owning mount's config record.
    tree_paths: The source's already-planned file-tree paths (empty when `tree_error` is set).
    tree_error: The source's fetch/plan error this tick, or `None`.
    mount_refused: Whether this unit's mount has overlapping `units` this tick — every unit
      under a refused mount reports `UpstreamStatus.EXCLUDED` regardless of its own glob match.
    max_bytes: Per-file mirror size ceiling.
    sync_errors: List the caller owns; a unit whose sync reports an error is appended to it.

  Returns:
    `(had_work, status)` — whether a commit was made, and the unit's resulting
    `UpstreamStatus` value. `status` is `None` only when a released-gated unit's first-ever landing
    was undone this tick — it never materialized. A unit is
    released-gated while its mirrored canon root note is an asset status note not yet released.
  """

  # Domain(pilot.upstream):
  # # An unreleased unit is frozen out of ingestion entirely
  # A unit is held back when its own root note in the source is an asset status note whose asset
  # is not yet released — readiness is the released flag alone. The unit is not
  # merely paused: while the upstream asset is unreleased it never reaches the operator as
  # something to decide on at all. Its very first appearance is undone rather than landed, and
  # once it has landed earlier, later passes stop refreshing its mirror and hold its last status
  # in place. The gate lifts silently the moment the upstream asset is released. A root note
  # that is not an asset status note never holds a unit back.

  # Domain(pilot.upstream):
  # # A unit's recorded revision tracks its own content, not the source's tip
  # The revision recorded against a unit moves only when that unit's own bytes changed, never
  # simply because the source advanced when a pass ran. An upstream commit elsewhere in the same
  # repository, one that never touches this unit's own subtree, must never move the recorded
  # revision — otherwise every single pass would produce a revision-only commit with nothing
  # else to show for it. The source is held as a shallow copy without history, so the commit that
  # last touched the unit cannot be identified: what gets recorded is the commit the source was
  # at on the pass that first saw the bytes change, which may be a later commit than the one
  # that changed them.

  # Domain(pilot.upstream):
  # # Resuming and postponing on the same unit always resolves toward resuming
  # A unit that is new or has drifted carries both its own take-into-work action and a postpone
  # toggle side by side, and a unit already postponed carries only its own resume action in the
  # postpone toggle's place. Ticking both in the same pass never stalls the unit between two
  # intents — taking it into work always wins. Unticking the postpone toggle alone, with nothing
  # else ticked, is its own distinct move: it releases the unit back to its ordinary state with
  # no request opened, a pure change of mind about deferring the same content, not a decision to
  # act on it.

  # resolve this unit's on-disk layout before anything else needs it
  unit_dir = pilot_upstream_config.unit_dir_of(repo, repo_key, mount, unit_path)
  title = unit_path.rsplit("/", 1)[-1]
  note_path = unit_dir / f"{title}{pilot_keys.MD_SUFFIX}"
  source_dir = unit_dir / UnitDir.SOURCE
  processed_dir = unit_dir / UnitDir.PROCESSED

  # a prior tick's own status/revision is the baseline every branch below may fall back to
  existing_fm, existing_body = pilot_upstream_notes.read_note(note_path)
  prior_status = existing_fm.get(UpstreamKey.STATUS)

  # a frozen unit takes Phase A, which decides an in-review unit's fate from its linked request alone,
  # never touching the fetch/detect ladder below
  if prior_status in UPSTREAM_FROZEN_STATUSES:
    return _advance_frozen_unit(
        repo, unit_dir, unit_path, existing_fm, existing_body, source_cfg.get(UpstreamSetting.URL, ""),
    )

  # the unit's path inside the fetched clone, read by the released-gate check below
  source_path = mount_cfg.get(UpstreamSetting.SOURCE_PATH, "")
  prefix = f"{source_path}/" if source_path and source_path != "." else ""

  # one ledger incident per unit: opened while its sync fails, closed by its next clean sync, and closed as well
  # once the unit is no longer synced at all — held behind the release gate, excluded, or gone from its source
  sync_incident = f"{pilot_keys.PluginIncident.UPSTREAM_SYNC}{repo_key}/{mount}/{unit_path}"

  # guard: already-materialized unit whose mirrored canon note is an unreleased status note
  # — frozen wholesale, checked against the PRIOR tick's own mirror so a steady-state gated unit
  # never gets re-synced (released-gate: the mirror stays unrefreshed and the status stays put);
  # the gate lifts once the freshly fetched clone shows the upstream asset released
  if source_dir.is_dir() and _is_release_gated(source_dir, title) and (
      tree_error is not None
      or _is_release_gated(pilot_upstream_fetch.clone_dir_of(repo, repo_key) / f"{prefix}{unit_path}", title)
  ):
    pilot_errors.resolve_marked(repo, sync_incident)
    return False, prior_status

  # existence-in-source and the pure config-glob match are independent inputs — conflating them
  # is exactly what made `orphaned` unreachable before this split (a vanished directory also
  # vanishes from any tree-derived match set)
  exists_in_source = tree_error is not None or any(p.startswith(f"{prefix}{unit_path}/") for p in tree_paths)
  units_cfg = list(mount_cfg.get(UpstreamSetting.UNITS) or [])
  exclude_cfg = list(mount_cfg.get(UpstreamSetting.EXCLUDE) or [])
  glob_matches = pilot_upstream_plan.is_unit_in_globs(unit_path, units_cfg, exclude_cfg)

  # defaults the excluded/orphaned/unreachable branches leave untouched; only the normal sync
  # path below ever assigns something other than these
  gated = False
  postponed_hash: str | None = None
  resume_status: str | None = None
  skipped_current: list[dict] = []
  revision = existing_fm.get(UpstreamKey.REVISION, "")

  # the closed status ladder, in its documented order: excluded, orphaned, unreachable,
  # then the normal sync-and-compare path
  if tree_error is None and (mount_refused or not glob_matches):
    status = UpstreamStatus.EXCLUDED
    pilot_errors.resolve_marked(repo, sync_incident)
  elif tree_error is None and not exists_in_source:
    status = UpstreamStatus.ORPHANED
    pilot_errors.resolve_marked(repo, sync_incident)
  elif tree_error is not None:
    # source unreachable this tick — isolate, leave the unit exactly as it was
    return False, prior_status or UpstreamStatus.NEW
  else:
    clone_dir = pilot_upstream_fetch.clone_dir_of(repo, repo_key)
    skip_entries, fetched_sha, sync_error = pilot_upstream_mirror.sync_unit_source(
        repo, source_cfg, clone_dir, source_path, unit_path, source_dir, max_bytes,
        inspect = lambda fresh: _is_release_gated(fresh, title),
    )

    # guard: per-unit sync failed — isolate, leave the unit as it was, and report it: in the tick
    # summary and in the error ledger, so a unit that fails every tick is never invisible
    if sync_error is not None:
      sync_errors.append(f"{repo_key}: {mount}/{unit_path}: {sync_error}")
      pilot_errors.report_marked_warning(
          repo, cause = pilot_keys.PluginErrorCause.UPSTREAM_SYNC_FAILED, incident = sync_incident,
          detail = str(sync_error),
      )
      return False, prior_status or UpstreamStatus.NEW

    # the sync went through — whatever incident an earlier failure of this unit opened is closed
    pilot_errors.resolve_marked(repo, sync_incident)

    # the revision names the commit that delivered the current bytes — an upstream commit that
    # left this unit's subtree untouched must not move it, or every tick lands a noise commit
    if not revision or pilot_upstream_mirror.has_source_content_changed(repo, source_dir):
      revision = fetched_sha or revision
    skipped_current = skip_entries

    # a synced unit holding no markdown file at all is invalid; any other is judged on its content
    has_md = any(
        fname.endswith(pilot_keys.MD_SUFFIX) for _d, _dirs, files in os.walk(str(source_dir)) for fname in files
    )
    if not has_md:
      status = UpstreamStatus.INVALID
    else:
      gated = _is_release_gated(source_dir, title)

      # guard: first-ever landing of a unit whose own root note is an unreleased status note
      # — undo this tick's sync entirely, the fetch/detect phase never materializes it
      # (there is no prior state to freeze back to; it never existed before this tick)
      if gated and prior_status is None:
        shutil.rmtree(unit_dir, ignore_errors = True)
        return False, None

      # underlying content status first, independent of any postpone toggle — a postponed unit's
      # own resume action needs the status the toggle is shadowing, not `POSTPONED` itself
      cur_hash = pilot_upstream_mirror.aggregate_hash(
          pilot_upstream_mirror.tree_signature(source_dir), skipped_current,
      )
      if not processed_dir.is_dir():
        underlying_status = UpstreamStatus.NEW
      else:
        skipped_processed = pilot_upstream_notes.extract_skipped(existing_body, NoteHeading.SKIPPED_PROCESSED)
        processed_hash = pilot_upstream_mirror.aggregate_hash(
            pilot_upstream_mirror.tree_signature(processed_dir), skipped_processed,
        )
        underlying_status = (
            UpstreamStatus.PROCESSED if cur_hash == processed_hash else UpstreamStatus.DRIFTED
        )
      content_status = underlying_status
      stored_postponed = existing_fm.get(UpstreamKey.POSTPONED_HASH)

      # an unticked POSTPONE toggle on a postponed note is the operator's cancel gesture — release without a
      # request; a note with no POSTPONE line at all (rendered before the toggle existed) stays postponed
      postpone_cancelled = (
          prior_status == UpstreamStatus.POSTPONED
          and pilot_upstream_notes.has_unticked_action(existing_body, UpstreamAction.POSTPONE)
      )
      if stored_postponed and stored_postponed == cur_hash and not postpone_cancelled and (
          underlying_status in (UpstreamStatus.NEW, UpstreamStatus.DRIFTED)
      ):
        content_status = UpstreamStatus.POSTPONED
        postponed_hash = stored_postponed
      elif not gated and prior_status != UpstreamStatus.POSTPONED and underlying_status in (
          UpstreamStatus.NEW, UpstreamStatus.DRIFTED,
      ) and pilot_upstream_notes.is_action_ticked(existing_body, UpstreamAction.POSTPONE):
        # operator ticked "Postpone" on a fresh new/drifted unit — freeze this exact
        # content state; the primary checkbox's own resume-dispatch check further below still
        # runs unconditionally, so a same-commit tick of BOTH boxes still lets the primary
        # take-into-work action win and short-circuit past this render entirely
        content_status = UpstreamStatus.POSTPONED
        postponed_hash = cur_hash

      # a released-gated unit never advances into a fresh new/drifted transition; every other
      # unit takes its freshly computed content status as-is
      if gated and content_status in (UpstreamStatus.NEW, UpstreamStatus.DRIFTED):
        status = prior_status if prior_status in _GATE_HOLD_STATUSES else UpstreamStatus.NEW
      else:
        status = content_status

        # a ticked take-into-work/process-update checkbox is only actionable on the two
        # statuses that ever carry one directly, or a postponed unit resuming into either
        if not gated and underlying_status in (UpstreamStatus.NEW, UpstreamStatus.DRIFTED):
          resume_status = underlying_status

  # Phase C: a ticked checkbox from the note as it stood before this tick's own rewrite wins
  # over the normal fetch/detect render below — the unit is about to freeze onto a request
  resume_label = pilot_upstream_notes.label_for_status(resume_status) if resume_status is not None else None
  if resume_status is not None and resume_label is not None and pilot_upstream_notes.is_action_ticked(
      existing_body, resume_label,
  ):
    return _dispatch_request(
        repo, unit_dir, note_path, unit_path, source_cfg,
        resume_status, revision, skipped_current, existing_body,
    )

  # render the note; the commit step itself persists it, past the repaint window
  new_text = pilot_upstream_notes.render_unit_note(
      unit_path = unit_path, status = status, revision = revision, url = source_cfg.get(UpstreamSetting.URL, ""),
      skipped_current = skipped_current,
      skipped_processed = pilot_upstream_notes.extract_skipped(existing_body, NoteHeading.SKIPPED_PROCESSED),
      history_body = pilot_upstream_notes.history_section(existing_body), gated = gated,
      postponed_hash = postponed_hash, resume_label = resume_label, lang = pilot_lockit.resolve_repo_language(repo),
  )
  unit_dir.mkdir(parents = True, exist_ok = True)
  return _commit_unit(repo, unit_dir, unit_path, status, note_text = new_text), status
