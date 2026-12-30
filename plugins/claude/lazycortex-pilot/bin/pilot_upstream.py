"""
One pass over the configured upstream sources: the `upstream-tick` verb.

A pass fetches every source once, keeps the note of each source current, and then advances units one at a time: it
releases a unit whose request has concluded, mirrors a unit's files and derives its status, and opens a request for a
unit the operator chose to work on. What it writes for one unit lands in one commit under the bot's identity. The
number of units a pass does work on is limited, and the next pass goes on where this one stopped.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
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
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_lockit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_upstream_config  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_upstream_notes  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_upstream_plan  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_upstream_units  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_upstream_keys import (  # noqa: E402
    UpstreamSetting, UpstreamSourceKey, UpstreamSourceStatus,
)


# Checkout-relative file naming the unit the next pass resumes from, and its one field.
_CURSOR_FILE = ".runtime/lazy-pilot/upstream_tick_cursor.json"
_CURSOR_KEY = "cursor"

# What a limit is while the settings name none.
_DEFAULT_MAX_UNITS = 7
_DEFAULT_MAX_TEXT_BYTES = 1_048_576
_DEFAULT_FAILURE_THRESHOLD = 5

# Lockit key of the one-line description under the root catalog note's title.
_ROOT_NOTE_KEY = "upstream-root-note"

# The tick-summary key naming the units that raised while being advanced; present only when some did
_UNITS_FAILED = "units_failed"

# The tick-summary key naming the sources whose planning or source-note update raised; present only
# when some did. A fetch failure the planner reports through its own error value is not one of them.
_SOURCES_FAILED = "sources_failed"

# The tick-summary key naming the tick's own bookkeeping writes that failed; present only when one did
_WRITES_FAILED = "writes_failed"

# How `git status --porcelain` opens the line of a path git does not track
_GIT_UNTRACKED = "??"

# The two bookkeeping writes that key can name: the root catalog note's seed and the continuation cursor
_WRITE_ROOT_NOTE = "root-note"

_WRITE_CURSOR = "cursor"

# The root note's icon and title.
_ROOT_NOTE_ICON = "LiCloudDownload"
_ROOT_NOTE_TITLE = "# Upstream"

_PROG = "lazycortex-pilot upstream-tick"
_ARG_CWD = "--cwd"


def _load_cursor(repo: Path) -> int:
  """
  Read the fetch phase's continuation cursor.

  Args:
    repo: The project's settings root, inside the checkout whose root keeps the cursor.

  Returns:
    The persisted cursor index, or `0` when absent/malformed.
  """
  # runtime state belongs to the checkout, never to a nested project inside it
  path = pilot_locator.query_repo_root(repo) / _CURSOR_FILE

  # guard: no cursor persisted yet — start from the beginning
  if not path.is_file():
    return 0
  try:
    return int(json.loads(path.read_text(encoding = "utf-8")).get(_CURSOR_KEY, 0))
  except (json.JSONDecodeError, TypeError, ValueError, AttributeError):
    return 0


def _save_cursor(repo: Path, cursor: int) -> None:
  """
  Persist the fetch phase's continuation cursor.

  Args:
    repo: The project's settings root, inside the checkout whose root keeps the cursor.
    cursor: The next tick's starting index into the ordered unit list.
  """
  # runtime state belongs to the checkout, never to a nested project inside it
  path = pilot_locator.query_repo_root(repo) / _CURSOR_FILE
  path.parent.mkdir(parents = True, exist_ok = True)
  path.write_text(json.dumps({ _CURSOR_KEY: cursor }), encoding = "utf-8")


def _carry_root_note(repo: Path) -> Path | None:
  """
  Seed the root upstream catalog folder-note when it is absent, and name it while a source-note commit still has to
  carry it.

  Asks git whether an existing note is tracked: a note seeded by an earlier tick whose carrying commit never landed
  is still untracked, and is named again until a commit takes it.

  Args:
    repo: Repository root.

  Returns:
    The note's path when this call created it or git does not track it yet; `None` once it is tracked, or when
    `repo` is not inside a git checkout and the note already exists.

  Raises:
    OSError: If the note cannot be written, or git cannot be run.
    UnicodeDecodeError: If a source's note in the mirror's former place is not UTF-8 text.
  """

  # Domain(pilot.upstream):
  # # The catalog's root note is recorded with the first source that succeeds
  # The catalog's own root note is seeded once and from then on belongs to the operator. It is recorded together
  # with the first record of a source that succeeds, whether in the pass that seeded it or, for as long as it has
  # never been recorded, in a later one, so a source that fails never leaves the note stranded. Once it is
  # recorded it is never touched again.

  created = _ensure_root_note(repo)

  # a note seeded just now rides this tick's first source-note commit
  if created is not None:
    return created

  # a note git lists as untracked was seeded by a tick whose source-note commit failed; a tracked one, changed
  # or not, is the operator's and is never carried
  note_path = pilot_upstream_config.root_note_path(repo)
  status = subprocess.run(
      [ "git", "status", "--porcelain", "-z", "--", str(note_path) ],
      cwd = str(repo), capture_output = True, check = False,
  )
  untracked = os.fsdecode(status.stdout).startswith(_GIT_UNTRACKED)
  return note_path if status.returncode == 0 and untracked else None


def _ensure_root_note(repo: Path) -> Path | None:
  """
  Seed the root upstream catalog folder-note once, so the mirror's folder carries its icon.

  The seeded note carries a one-line description in the repository's authoring language.

  Args:
    repo: Repository root.

  Returns:
    The created note's path, or `None` when the note already
    exists — an existing note is operator territory and is never rewritten.
  """
  note_path = pilot_upstream_config.root_note_path(repo)

  # guard: write-once — an existing note is operator-owned, byte-identical after this call
  if note_path.is_file():
    return None

  # seed the icon frontmatter plus a one-line description in the vault's authoring language
  explainer = pilot_lockit.Lockit.text(_ROOT_NOTE_KEY, pilot_lockit.resolve_repo_language(repo))
  note_path.parent.mkdir(parents = True, exist_ok = True)
  pilot_paths.write_text_atomic(note_path,
      "---\n"
      f"{pilot_upstream_notes.ICONIZE_ICON}: {_ROOT_NOTE_ICON}\n"
      f'{pilot_upstream_notes.ICONIZE_COLOR}: "{pilot_upstream_notes.INTAKE_COLOR}"\n'
      "---\n"
      f"{_ROOT_NOTE_TITLE}\n\n"
      f"{explainer}\n"
  )
  return note_path


def _update_source_note(
    repo: Path, repo_key: str, error: str | None, threshold: int, today: str,
    *, invalid: list[tuple[str, str, str]] | None = None, refused_mounts: list[str] | None = None,
    extra_paths: list[Path] | None = None,
) -> bool:
  """
  Recompute and, on change, rewrite one configured source's own repo-level folder-note,
  in its own atomic commit — independent of `max_units_per_tick`, since this is bookkeeping
  about the SOURCE, not unit work.

  Retry bookkeeping: every tick is an attempt; the consecutive
  failure count persists in the note's own frontmatter and grows silently below `threshold` —
  the note's `FETCH_STATUS` only flips to `UpstreamSourceStatus.FAILING` once the count reaches
  it, and the first success afterward resets both.

  Args:
    repo: Repository root.
    repo_key: The source's key.
    error: This tick's own fetch/plan error for this source, or `None` on success.
    threshold: The source's configured `fetch_failure_threshold`.
    today: ISO date string for a fresh `FETCH_LAST_SUCCESS` value.
    invalid: `(mount, unit_path, reason)` for every candidate this tick refused for a
      vault-unsafe name — always this tick's own, not carried over from a prior one.
    refused_mounts: Mount names whose `units` globs overlap this tick — always this tick's own.
    extra_paths: Additional freshly written paths folded into this note's own commit — the
      root catalog note's seed rides here rather than in a commit of its own, until a commit has taken it.

  Returns:
    `True` when the note changed and was committed this tick; `False` otherwise.
  """
  note_path = pilot_upstream_config.source_note_path(repo, repo_key)
  existing_fm, _existing_body = pilot_upstream_notes.read_note(note_path)

  # frontmatter scalars round-trip as strings (pilot_frontmatter.parse's own contract) —
  # a missing/malformed count reads as the "never failed" baseline, not a crash
  try:
    prior_failures = int(existing_fm.get(UpstreamSourceKey.FETCH_FAILURES, 0))
  except (TypeError, ValueError):
    prior_failures = 0
  prior_last_success = existing_fm.get(UpstreamSourceKey.FETCH_LAST_SUCCESS)
  prior_last_success = prior_last_success if isinstance(prior_last_success, str) else None

  # a success resets the streak unconditionally; a failure grows it and only flips the visible
  # status once it reaches the configured threshold
  last_success: str | None
  if error is None:
    failures = 0
    status = UpstreamSourceStatus.OK
    note_error = None
    last_success = today
  else:
    failures = prior_failures + 1
    status = UpstreamSourceStatus.FAILING if failures >= threshold else UpstreamSourceStatus.OK
    note_error = error if status == UpstreamSourceStatus.FAILING else None
    last_success = prior_last_success

  # write-then-let-git-decide, same idiom as every other note this module writes
  note_path.parent.mkdir(parents = True, exist_ok = True)
  pilot_paths.write_text_atomic(note_path, pilot_upstream_notes.render_source_note(
      status = status, failures = failures, error = note_error, last_success = last_success,
      invalid = invalid, refused_mounts = refused_mounts, lang = pilot_lockit.resolve_repo_language(repo),
  ))
  return pilot_upstream_units.commit_paths(
      repo, [note_path, *(extra_paths or [])],
      f"lazy-pilot.upstream-tick: {repo_key} source -> {status}",
  )


def run(repo: Path) -> dict:
  """
  Execute one `lazy-pilot.upstream-tick` fetch/detect pass.

  Guarantees:
    - Every bot commit that writes a unit note or a source note carries that note's
      icon-frontmatter repaint in the same commit; no separate icons commit ever follows a
      note-owning bot commit.
    - One unit that cannot be advanced never stops the walk: the units after it are still visited in the same tick,
      the cursor is saved past it, and the unit is named in the summary's `errors` and `units_failed`.
    - A root catalog note that cannot be seeded, or a continuation cursor that cannot be written, never raises out
      of the pass and never stops the source notes or the unit walk; it is named in the summary's `errors` and in
      `writes_failed`.
    - A root catalog note that was seeded but never committed, because the source-note commit meant to carry it
      failed, is carried by the next source-note commit that succeeds, in the same tick or a later one, for as long
      as git does not track it; a note git already tracks is never carried.
    - The incident a unit's failed sync opened is closed once the unit is no longer in the list the pass walks; a
      unit of a source whose planning failed keeps its incident for as long as the settings name its mount.

  Args:
    repo: Repository root.

  Returns:
    Summary dict: `units_ordered` (full unit-list size this tick computed), `units_visited`
    (how many this tick actually looked at), `units_touched` (how many spent the work budget),
    `statuses` (per-`UpstreamStatus` counts across every visited unit), and `errors` (sorted
    messages: per-source fetch failures, units whose sync reported an error, units that failed, and source notes
    that could not be updated, isolated so one dead source or unit never blocks another; a unit whose sync
    reported an error does not fail the tick, like a reported fetch failure). Carries `units_failed` (the labels
    of the units that raised) only when at least one unit raised, and `sources_failed` (the sources whose planning
    or source-note update raised) only when at least one did; a fetch failure the planner reports through its own
    error value is not among them. Carries `writes_failed` (the tick's own bookkeeping writes that failed, among
    `root-note` and `cursor`) only when one failed, and each such failure is also named in `errors`.
  """

  # Contract:
  # Every bot commit that writes a unit note or a source note carries that note's
  # icon-frontmatter repaint in the same commit. No separate icons commit ever follows
  # a note-owning bot commit.

  # Contract:
  # A root catalog note that cannot be seeded, or a continuation cursor that cannot be written, never raises out
  # of the pass and never stops the source notes or the unit walk. It is named in the summary's `errors` and in
  # `writes_failed`. A root catalog note that was seeded but never committed, because the
  # source-note commit meant to carry it failed, is carried by the next source-note commit that
  # succeeds, in the same tick or a later one, for as long as git does not track it. A note git
  # already tracks is never carried.

  # Contract:
  # The incident a unit's failed sync opened is closed once the unit is no longer in the list the pass walks; a unit
  # of a source whose planning failed keeps its incident for as long as the settings name its mount.

  # a refused catalog root stops the pass before anything is fetched: links into the catalog could not be judged
  pilot_paths.spec_content_root(repo)

  # config + limits first — everything below reads from these
  cfg = pilot_upstream_config.load_config(repo)
  max_units = int(cfg.get(UpstreamSetting.MAX_UNITS, _DEFAULT_MAX_UNITS))
  max_bytes = int(cfg.get(UpstreamSetting.MAX_TEXT_BYTES, _DEFAULT_MAX_TEXT_BYTES))
  failure_threshold = int(cfg.get(UpstreamSetting.FETCH_FAILURE_THRESHOLD, _DEFAULT_FAILURE_THRESHOLD))

  # one plan per source, then the deterministic union that walk consumes
  tree_by_source = pilot_upstream_plan.plan_all_sources(repo, cfg)
  ordered, refused_mounts, invalid_names = pilot_upstream_plan.order_units(repo, cfg, tree_by_source)
  errors = sorted({
      f"{repo_key}: {error}" for repo_key, (_paths, error) in tree_by_source.items() if error is not None
  })

  # a unit that left the list is synced no more, so an incident its last failure opened has nothing to wait for; a
  # source that could not be read says nothing about its units, unless the settings dropped their mount
  listed = { f"{repo_key}/{mount}/{unit_path}" for repo_key, mount, unit_path in ordered }
  unread = tuple(f"{repo_key}/" for repo_key, (_paths, error) in tree_by_source.items() if error is not None)
  for incident in pilot_errors.find_all_open_incidents(repo, pilot_keys.PluginIncident.UPSTREAM_SYNC):
    unit = incident.removeprefix(pilot_keys.PluginIncident.UPSTREAM_SYNC)
    is_undecided = unit.startswith(unread) and pilot_upstream_config.is_mount_configured(cfg, unit)
    if unit not in listed and not is_undecided:
      pilot_errors.resolve_marked(repo, incident)

  # the root upstream catalog note is seeded once alongside the first configured source —
  # write-once, then operator-owned; it rides the first source note's own commit below that
  # succeeds, in this tick or, while git still does not track it, in a later one. A seed that
  # cannot be written is reported and retried by the next tick, and never stops the source notes
  # or the unit walk
  root_note: Path | None = None
  failed_writes: list[str] = []
  try:
    root_note = _carry_root_note(repo) if tree_by_source else None
  except ( OSError, UnicodeDecodeError ) as failure:
    errors.append(f"upstream root note: {type(failure).__name__}: {failure}")
    failed_writes.append(_WRITE_ROOT_NOTE)

  # the sources that raised rather than reported — they fail the tick, a reported fetch failure does not
  failed_sources: list[str] = [
      repo_key for repo_key, (_paths, error) in tree_by_source.items()
      if error is not None and error.startswith(pilot_upstream_plan.PLAN_RAISED_PREFIX)
  ]

  # every configured source gets its own repo-level note kept current — independent of
  # max_units_per_tick and of whether it has any matched units yet
  today = pilot_upstream_notes.today()
  for repo_key, (_paths, error) in tree_by_source.items():
    # one source note that cannot be updated is reported against its source and never stops
    # the notes of the other sources or the unit walk below
    try:
      _update_source_note(
          repo, repo_key, error, failure_threshold, today,
          invalid = invalid_names.get(repo_key, []),
          refused_mounts = sorted(
              mount_name for source_key, mount_name in refused_mounts if source_key == repo_key
          ),
          extra_paths = [root_note] if root_note is not None else None,
      )
    # waiver: the per-source boundary catches every failure type on purpose — a note read, a
    # rewrite and a commit all sit behind this call
    except Exception as failure:  # pylint: disable=broad-exception-caught
      errors.append(f"{repo_key}: source note: {type(failure).__name__}: {failure}")
      if repo_key not in failed_sources:
        failed_sources.append(repo_key)
      continue

    # the seed rides exactly one commit — once handed to the first source note, it is spent
    root_note = None

  # guard: nothing configured or nothing landed yet — no units to visit
  if not ordered:
    return {
        "units_ordered": 0, "units_visited": 0, "units_touched": 0, "statuses": {}, "errors": sorted(errors),
        **({ _SOURCES_FAILED: failed_sources } if failed_sources else {}),
        **({ _WRITES_FAILED: failed_writes } if failed_writes else {}),
    }

  # walk the ordered list circularly from the persisted cursor, spending budget only on work
  budget = max_units
  visited = 0
  idx = _load_cursor(repo) % len(ordered)
  statuses: dict[str, int] = {}
  touched = 0
  failed_units: list[str] = []

  # Contract:
  # One unit that cannot be advanced never stops the walk: the units after it are still visited
  # in the same tick, the cursor is saved past it, and the unit is named in the summary's
  # `errors` and `units_failed`.

  # visit units until the list is exhausted or the work budget is spent
  while visited < len(ordered) and budget > 0:
    repo_key, mount, unit_path = ordered[idx]
    tree_paths, tree_error = tree_by_source[repo_key]
    source_cfg = cfg[repo_key]
    mount_cfg = (source_cfg.get(UpstreamSetting.MOUNTS) or {}).get(mount) or {}
    mount_refused = (repo_key, mount) in refused_mounts

    # the per-unit boundary — a unit that raises spent its turn, so the walk steps over it
    # exactly as over a unit that had work
    try:
      had_work, status = pilot_upstream_units.advance_unit(
          repo, repo_key, mount, unit_path, source_cfg, mount_cfg,
          tree_paths, tree_error, mount_refused, max_bytes, sync_errors = errors,
      )
    # waiver: the per-unit boundary catches every failure type on purpose — a narrower list is
    # what let one unreadable note stop every unit behind it
    except Exception as failure:  # pylint: disable=broad-exception-caught
      unit_label = f"{repo_key}: {mount}/{unit_path}"
      failed_units.append(unit_label)
      errors.append(f"{unit_label}: {type(failure).__name__}: {failure}")
      had_work, status = True, None

    # a `None` status is a unit with no status to count: a released-gated unit's undone first
    # landing, which never materialized, or a unit whose advance raised; every other status counts
    if status is not None:
      statuses[status] = statuses.get(status, 0) + 1
    if had_work:
      budget -= 1
      touched += 1
    visited += 1
    idx = (idx + 1) % len(ordered)

  # a full pass with budget to spare resets the cursor; an early stop resumes at the next unit
  # a cursor that cannot be written is reported, so the tick fails loudly instead of silently
  # restarting from the same unit forever
  try:
    _save_cursor(repo, 0 if visited >= len(ordered) else idx)
  except OSError as failure:
    errors.append(f"upstream cursor: {type(failure).__name__}: {failure}")
    failed_writes.append(_WRITE_CURSOR)

  # the summary every tick reports
  summary: dict = {
      "units_ordered": len(ordered), "units_visited": visited, "units_touched": touched,
      "statuses": statuses, "errors": sorted(errors),
  }

  # the keys are additive: a tick where nothing raised reports the summary it always has
  if failed_units:
    summary[_UNITS_FAILED] = failed_units
  if failed_sources:
    summary[_SOURCES_FAILED] = failed_sources
  if failed_writes:
    summary[_WRITES_FAILED] = failed_writes
  return summary


def main(argv: list[str]) -> int:
  """
  Run the `upstream-tick` subcommand.

  Args:
    argv: Subcommand tail (optional `--cwd`).

  Returns:
    `0` on a completed pass — a per-source fetch failure or a unit whose sync reported an error is isolated and
    reported in the printed summary's `errors` list, never raised. Non-zero (`1`) when a unit raised while being
    advanced, a source's planning raised, a source-note update raised, or a bookkeeping write of the tick failed.
    Also `1`, with one line naming the settings file on stderr and nothing printed, when the settings file cannot
    be read as a JSON object; the tick then does not run.

  Raises:
    SystemExit: `argparse` rejects an unrecognised flag or a missing option value (exit `2`).
    RuntimeError: The `lazycortex-core` CLI could not be resolved, or crashed outside the pass's per-source and
      per-unit boundaries, for instance while the tick's configuration is loaded.
  """
  parser = argparse.ArgumentParser(prog = _PROG)
  parser.add_argument(_ARG_CWD, default = None)
  args = parser.parse_args(argv)

  # the project whose settings configure the tick: the nearest settings within the checkout; its runtime state
  # still lands under the checkout root
  repo = pilot_locator.query_settings_root(args.cwd)

  # settings that cannot be read as a JSON object refuse the tick: it never runs as if nothing were configured,
  # and never against a content root the settings did not name
  try:
    pilot_paths.require_valid_settings(repo)
    summary = run(repo)
  except (pilot_paths.SettingsError, pilot_paths.VaultRootError) as error:
    sys.stderr.write(f"{_PROG}: {error}\n")
    return 1
  print(json.dumps(summary))

  # a unit or a source that raised, or a bookkeeping write that failed, is a failed tick for the
  # daemon, unlike a per-source fetch failure the planner reported through its own error value
  return 1 if any(summary.get(key) for key in ( _UNITS_FAILED, _SOURCES_FAILED, _WRITES_FAILED )) else 0
