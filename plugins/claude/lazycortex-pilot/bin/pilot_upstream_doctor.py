"""
Checks of the upstream mirror, read-only by default, and the one repair no tick reaches: the `upstream-doctor` verb.
"""
from __future__ import annotations

import argparse
import json
import os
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
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
import pilot_upstream_fetch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_upstream_notes  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_upstream_units  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_upstream_keys import (  # noqa: E402
    UnitDir, UpstreamKey, UpstreamSetting, UpstreamStatus,
)


# `doctor_scan` finding-detail messages long enough to trip the magic-literal check.
_PROCESSED_WITHOUT_SNAPSHOT_DETAIL = (
    "note reads `spec_upstream_status: processed` but `processed/` is missing or empty"
)

_IN_REVIEW_NO_LINK_DETAIL = "note reads `spec_upstream_status: in-review` but carries no request link"

# `doctor_apply` result keys, doubling as the tag `_apply_unit_reset` returns its entry under.
_APPLY_RESET = "reset"

_APPLY_SKIPPED = "skipped"

# `doctor_apply` skip reason: an empty `processed/` classifies as neither released status —
# `drifted` claims a baseline the directory does not hold, `new` claims the unit was never
# accepted, which the directory's own existence contradicts.
_AMBIGUOUS_SNAPSHOT_REASON = (
    "`processed/` exists but is empty — neither `drifted` nor `new` describes the unit"
)

_PROG = "lazycortex-pilot upstream-doctor"
_ARG_CWD = "--cwd"
_ARG_APPLY = "--apply"
_ACTION_STORE_TRUE = "store_true"


# ----------------------------------------------------------------------------------------
class DoctorFinding:
  """
  Closed vocabulary of `doctor_scan` finding kinds. Every kind here is a failure — a scan never reports a
  mere warning.

  Attributes:
    UNCONFIGURED_SOURCE: A `<repo-key>/` subtree of the mirror exists with no matching config entry.
    UNCONFIGURED_MOUNT: A `<repo-key>/<mount>/` subtree of the mirror exists with no matching mount
      in that source's config.
    MISSING_NOTE: A unit directory (carries `source/` or `processed/`) has no own note file.
    TAG_STATUS_MISMATCH: A unit note's `tags:` list does not mirror its own
      `spec_upstream_status` value.
    PROCESSED_WITHOUT_SNAPSHOT: A unit note reads `UpstreamStatus.PROCESSED` but its
      `processed/` directory is missing or empty. Content divergence in a populated
      `processed/` is not checked.
    DANGLING_REQUEST_LINK: A `UpstreamStatus.IN_REVIEW` unit's request link is missing, or
      present but does not resolve to an existing request file.
    UNKNOWN_ACTION_LABEL: A unit note's `# Actions` section carries a checkbox label outside
      the closed `UpstreamAction` set, one no tick acts on.
    CLONE_ORIGIN_MISMATCH: A configured source's working clone points at a different remote
      than its current `url`, so it no longer mirrors the configured source.
  """

  # A `<repo-key>/` subtree of the mirror exists with no matching config entry.
  UNCONFIGURED_SOURCE = "unconfigured-source"
  # A `<repo-key>/<mount>/` subtree of the mirror exists with no matching mount in that source's config.
  UNCONFIGURED_MOUNT = "unconfigured-mount"
  # A unit directory (carries `source/` or `processed/`) has no own note file.
  MISSING_NOTE = "missing-note"
  # A unit note's `tags:` list does not mirror its own `spec_upstream_status` value.
  TAG_STATUS_MISMATCH = "tag-status-mismatch"
  # A unit note reads `UpstreamStatus.PROCESSED` but its `processed/` directory is missing or empty. Content
  # divergence in a populated `processed/` is not checked.
  PROCESSED_WITHOUT_SNAPSHOT = "processed-without-snapshot"
  # A `UpstreamStatus.IN_REVIEW` unit's request link is missing, or present but does not resolve to an existing
  # request file.
  DANGLING_REQUEST_LINK = "dangling-request-link"
  # A unit note's `# Actions` section carries a checkbox label outside the closed `UpstreamAction` set, one no
  # tick acts on.
  UNKNOWN_ACTION_LABEL = "unknown-action-label"
  # A configured source's working clone points at a different remote than its current `url`, so it no longer
  # mirrors the configured source.
  CLONE_ORIGIN_MISMATCH = "clone-origin-mismatch"


def _finding(kind: str, repo_key: str, detail: str, *, unit_path: str | None = None) -> dict:
  """
  Build one `doctor_scan` finding entry.

  Args:
    kind: One of `DoctorFinding`'s closed set.
    repo_key: The source the finding belongs to.
    detail: Human-readable one-line explanation.
    unit_path: The unit's own path, relative to its mount's `source_path`, when the finding is
      unit-scoped; `None` for a source- or mount-scoped finding.

  Returns:
    `{kind, repo_key, unit_path, detail}`.
  """
  return { "kind": kind, "repo_key": repo_key, "unit_path": unit_path, "detail": detail }


def _configured_mounts(cfg: dict, repo_key: str) -> set[str]:
  """
  List one configured source's own mount names.

  Args:
    cfg: Parsed `pilot.upstream` section.
    repo_key: The source's key.

  Returns:
    Set of configured mount names for `repo_key`.
  """
  return set(pilot_upstream_config.mount_source_paths(cfg.get(repo_key) or {}).keys())


def _material_unit_dirs(mount_base: Path) -> dict[str, Path]:
  """
  Enumerate every directory under one mount's own base that carries unit material — a
  `source/` or `processed/` child — regardless of whether it also carries a note.

  Args:
    mount_base: The mount's own folder inside its source's folder.

  Returns:
    `{unit_path: unit_dir}`, `unit_path` POSIX-relative to `mount_base`; empty when the mount
    has nothing landed yet.
  """
  # guard: mount subtree not materialized yet — nothing to enumerate
  if not mount_base.is_dir():
    return {}
  found: dict[str, Path] = {}
  for dirpath, dirs, _files in os.walk(str(mount_base)):
    unit_dir = Path(dirpath)

    # the mount base itself is never a unit
    if unit_dir == mount_base:
      continue
    if (unit_dir / UnitDir.SOURCE).is_dir() or (unit_dir / UnitDir.PROCESSED).is_dir():
      found[unit_dir.relative_to(mount_base).as_posix()] = unit_dir

      # what is mirrored inside a unit is foreign text, whatever its folders are called
      dirs[:] = [ name for name in dirs if name not in ( UnitDir.SOURCE, UnitDir.PROCESSED ) ]
  return found


def _child_dirs(folder: Path) -> set[str]:
  """
  List the directories directly inside a folder.

  Args:
    folder: The folder; it need not exist.

  Returns:
    Their names.
  """
  return { path.name for path in folder.iterdir() if path.is_dir() } if folder.is_dir() else set()


def _source_dirs(repo: Path, repo_key: str) -> list[Path]:
  """
  List the folders of one configured source that belong to the mirror.

  Args:
    repo: The settings root.
    repo_key: The source's key.

  Returns:
    The source's folder in each place a mirror may lie in; a folder of the project's own is left out.
  """
  return [
      root / repo_key for root in pilot_upstream_config.mirror_dirs(repo)
      if (root / repo_key).is_dir() and pilot_upstream_config.is_mirror_dir(repo, root / repo_key)
  ]


def _mirrored_units(repo: Path, cfg: dict, repo_key: str) -> list[tuple[str, str, Path]]:
  """
  List every unit of one source whose mount is configured and that has material on disk.

  Args:
    repo: The settings root.
    cfg: The configured sources.
    repo_key: The source's key.

  Returns:
    `(mount, unit_path, unit_dir)` per unit, sorted within each place a mirror may lie in.
  """
  return [
      ( mount, unit_path, unit_dir ) for source_dir in _source_dirs(repo, repo_key)
      for mount in sorted(_configured_mounts(cfg, repo_key) & _child_dirs(source_dir))
      for unit_path, unit_dir in sorted(_material_unit_dirs(source_dir / mount).items())
  ]


def _scan_unit(repo: Path, repo_key: str, unit_path: str, unit_dir: Path) -> list[dict]:
  """
  Run every unit-scoped check against one unit directory.

  Args:
    repo: Repository root.
    repo_key: The unit's source key.
    unit_path: The unit's own path, relative to its mount's `source_path`.
    unit_dir: The unit's own directory.

  Returns:
    Findings for this unit — empty when it is clean.
  """
  title = unit_path.rsplit("/", 1)[-1]
  note_path = unit_dir / f"{title}{pilot_keys.MD_SUFFIX}"
  findings: list[dict] = []

  # guard: material with no note at all — every other check below reads the note, so it
  # cannot run without one
  if not note_path.is_file():
    return [_finding(
        DoctorFinding.MISSING_NOTE, repo_key,
        f"`{unit_dir}` carries source/ or processed/ but no `{title}.md` note",
        unit_path = unit_path,
    )]

  # every check below is a pure read against the note's frontmatter/body or raw text
  fm, body = pilot_upstream_notes.read_note(note_path)
  status = fm.get(UpstreamKey.STATUS, "")

  # status <-> tags mirror (a hand-edit could desync the two independently) — tags is a block
  # list, unreadable through the flat-scalar fm dict (see parse_tags)
  if status and f"upstream/{status}" not in pilot_upstream_notes.parse_tags(note_path.read_text(encoding = "utf-8")):
    findings.append(_finding(
        DoctorFinding.TAG_STATUS_MISMATCH, repo_key,
        f"note reads `spec_upstream_status: {status}` but `tags:` lacks `upstream/{status}`",
        unit_path = unit_path,
    ))

  # Decision: check emptiness only, not content divergence between a non-empty processed/ and
  # what the note's own hash would predict — the fetch/detect ladder already recomputes that
  # divergence into DRIFTED on its very next tick, so a doctor-side content check would only
  # ever catch a state already self-correcting; the write-time invariant below is the one gap
  # the ladder itself cannot see (a crash or hand-edit between ticks).

  # processed at rest with an empty/missing snapshot — the fetch/detect ladder can only ever
  # write PROCESSED alongside a populated processed/, so a mismatch means a hand-edit or a
  # crash mid-write
  if status == UpstreamStatus.PROCESSED:
    processed_dir = unit_dir / UnitDir.PROCESSED
    if not (processed_dir.is_dir() and any(processed_dir.iterdir())):
      findings.append(_finding(
          DoctorFinding.PROCESSED_WITHOUT_SNAPSHOT, repo_key, _PROCESSED_WITHOUT_SNAPSHOT_DETAIL,
          unit_path = unit_path,
      ))

  # dangling request link — the doctor-visible mutex: IN_REVIEW with no resolvable
  # request. The tick already meets this same condition every time it runs
  # (`had_work=False`) without ever fixing it — this is that same read, surfaced as a finding.
  if status == UpstreamStatus.IN_REVIEW:
    request_raw = fm.get(UpstreamKey.REQUEST)
    if not request_raw:
      findings.append(_finding(
          DoctorFinding.DANGLING_REQUEST_LINK, repo_key, _IN_REVIEW_NO_LINK_DETAIL,
          unit_path = unit_path,
      ))
    elif pilot_upstream_units.read_request_frontmatter(
        repo, pilot_upstream_units.wikilink_target(request_raw),
    ) is None:
      findings.append(_finding(
          DoctorFinding.DANGLING_REQUEST_LINK, repo_key,
          f"linked request `{request_raw}` no longer resolves",
          unit_path = unit_path,
      ))

  # a checkbox label under # Actions outside the closed UpstreamAction set is one no tick acts on
  for label in pilot_upstream_notes.unknown_action_labels(body):
    findings.append(_finding(
        DoctorFinding.UNKNOWN_ACTION_LABEL, repo_key,
        f"`# Actions` carries unrecognized label `{label}`",
        unit_path = unit_path,
    ))
  return findings


def doctor_scan(repo: Path) -> dict:
  """
  Run every `pilot.upstream` doctor check, read-only.

  When `pilot.upstream` carries no configured source, this returns `configured: False` with no
  findings at all — an unconfigured scope has nothing to be wrong. `orphaned` /
  `invalid` / `excluded` / `postponed` units and an active `in-review` freeze are the documented
  steady states and are never findings on their own.

  Guarantees:
    - Never writes to disk or to git — every call is a pure read, whatever it finds.
    - Returns `configured: False` with an empty `findings` list, never a finding of any kind,
      when `pilot.upstream` has no configured source at all.

  Args:
    repo: Repository root.

  Returns:
    `{configured, findings}` — `findings` is a list of `{kind, repo_key, unit_path, detail}`
    dicts, `kind` drawn from `DoctorFinding`'s closed set.
  """

  # Contract:
  # Read-only: no write, no commit, ever. An audit and the repair routes it names rely on this — a
  # doctor scan must never itself be the thing that changes state.

  cfg = pilot_upstream_config.load_config(repo)
  repo_keys = pilot_upstream_config.source_keys(cfg)

  # guard: nothing configured — an unconfigured scope has nothing to be wrong, so no finding
  if not repo_keys:
    return { "configured": False, "findings": [] }

  # subtrees on disk with no matching config entry, in either place a mirror may lie in
  findings: list[dict] = []
  for root in pilot_upstream_config.mirror_dirs(repo):
    for stray_key in sorted(_child_dirs(root) - set(repo_keys)):

      # a folder of the project's own that merely has the former place's name is no finding
      if pilot_upstream_config.is_mirror_dir(repo, root / stray_key):
        findings.append(_finding(
            DoctorFinding.UNCONFIGURED_SOURCE, stray_key,
            f"`{(root / stray_key).relative_to(repo).as_posix()}/` exists but"
            f" `pilot.upstream.{stray_key}` is not configured",
        ))

  # walk every configured source: its own clone, its own stray mounts, its own units
  for repo_key in repo_keys:
    url = cfg[repo_key].get(UpstreamSetting.URL, "")
    clone_dir = pilot_upstream_fetch.clone_dir_of(repo, repo_key)
    if pilot_upstream_fetch.has_clone_origin_mismatch(clone_dir, url):
      findings.append(_finding(
          DoctorFinding.CLONE_ORIGIN_MISMATCH, repo_key,
          f"working clone at `{clone_dir}` does not point at the configured url '{url}'",
      ))

    # mounts on disk with no matching config entry, same shape as the source check above
    for source_dir in _source_dirs(repo, repo_key):
      for stray_mount in sorted(_child_dirs(source_dir) - _configured_mounts(cfg, repo_key)):
        findings.append(_finding(
            DoctorFinding.UNCONFIGURED_MOUNT, repo_key,
            f"`{(source_dir / stray_mount).relative_to(repo).as_posix()}/` exists but no mount by that name"
            f" is configured",
        ))

    # every unit under every mount that is BOTH configured and materialized on disk
    for _mount, unit_path, unit_dir in _mirrored_units(repo, cfg, repo_key):
      findings.extend(_scan_unit(repo, repo_key, unit_path, unit_dir))

  # every check above folded into one flat findings list
  return { "configured": True, "findings": findings }


def _apply_unit_reset(
    repo: Path, repo_key: str, mount: str, unit_path: str, unit_dir: Path, url: str,
) -> tuple[str, dict] | None:
  """
  Release one unit frozen on a request that no longer resolves, back onto its own ladder
  position — the `DoctorFinding.DANGLING_REQUEST_LINK` repair.

  A unit carrying an accepted snapshot is released onto `UpstreamStatus.DRIFTED`; one that never
  held a snapshot is released onto `UpstreamStatus.NEW`. A snapshot directory that exists but
  holds nothing answers to neither, and is reported rather than guessed at.

  Args:
    repo: Repository root.
    repo_key: The unit's source key.
    mount: The unit's mount name.
    unit_path: The unit's own path, relative to its mount's `source_path`.
    unit_dir: The unit's own directory.
    url: The owning source's configured git URL.

  Returns:
    `(_APPLY_RESET, entry)` when the unit was released, `(_APPLY_SKIPPED, entry)` when it carries
    the dangling mutex but cannot be classified, or `None` when the repair does not cover it at
    all — a noteless directory, a unit outside `UpstreamStatus.IN_REVIEW`, or a freeze whose
    request still resolves.
  """
  title = unit_path.rsplit("/", 1)[-1]
  note_path = unit_dir / f"{title}{pilot_keys.MD_SUFFIX}"

  # guard: material without a note — `doctor_scan` reports it, there is nothing here to reset
  if not note_path.is_file():
    return None
  fm, body = pilot_upstream_notes.read_note(note_path)

  # guard: only a frozen unit can carry the dangling mutex this repair clears
  if fm.get(UpstreamKey.STATUS) != UpstreamStatus.IN_REVIEW:
    return None
  request_raw = fm.get(UpstreamKey.REQUEST)

  # guard: the freeze still has a live request behind it — Phase A owns that unit, not the doctor
  if request_raw and pilot_upstream_units.read_request_frontmatter(
      repo, pilot_upstream_units.wikilink_target(request_raw),
  ) is not None:
    return None

  # the released ladder position, read off the snapshot exactly as the tick reads it
  processed_dir = unit_dir / UnitDir.PROCESSED
  entry = { "repo_key": repo_key, "mount": mount, "unit_path": unit_path }

  # guard: a snapshot directory holding nothing answers to neither released status
  if processed_dir.is_dir() and not any(processed_dir.iterdir()):
    return _APPLY_SKIPPED, { **entry, "reason": _AMBIGUOUS_SNAPSHOT_REASON }
  fallback_status = UpstreamStatus.DRIFTED if processed_dir.is_dir() else UpstreamStatus.NEW

  # the closing outcome's own history line, in the same voice Phase A's release branches use
  history_note = (
      f"linked request [[{pilot_upstream_units.wikilink_target(request_raw)}]] no longer resolves — "
      f"released to {fallback_status}"
      if request_raw else
      f"no request link recorded — released to {fallback_status}"
  )
  pilot_upstream_units.release_unit(
      repo, unit_dir, unit_path, url, fm.get(UpstreamKey.REVISION, ""), body,
      fallback_status, history_note,
  )
  return _APPLY_RESET, { **entry, "status": fallback_status }


def doctor_apply(repo: Path) -> dict:
  """
  Perform the one `pilot.upstream` repair no tick and no sibling verb reaches: reset every unit
  frozen on `UpstreamStatus.IN_REVIEW` whose `spec_upstream_request` no longer resolves.

  Every released unit's status, `tags:` mirror, icon paint, and `# History` line move together
  in one atomic commit; the stale request link disappears with them. Nothing else in the
  `DoctorFinding` vocabulary is touched: the other findings already have a repair route.

  Guarantees:
    - `source/` and `processed/` are never written, moved, or deleted — only the unit note is.
    - A unit whose released status cannot be derived is reported under `skipped` and left
      byte-for-byte alone, never guessed onto one of the two statuses.

  Args:
    repo: Repository root.

  Returns:
    `{configured, reset, skipped}` — `reset` lists `{repo_key, mount, unit_path, status}` for
    every released unit, `skipped` lists `{repo_key, mount, unit_path, reason}` for every unit
    carrying the dangling mutex that could not be classified. Both are empty, and `configured`
    is `False`, when `pilot.upstream` has no configured source at all.
  """

  # Contract:
  # A unit's `source/` and `processed/` directories are never written, moved, or deleted by this
  # pass; the unit note is the only file it rewrites.

  # Contract:
  # A unit whose released status cannot be derived is reported under `skipped` and left
  # byte-for-byte alone — it is never guessed onto `drifted` or `new`.

  cfg = pilot_upstream_config.load_config(repo)
  repo_keys = pilot_upstream_config.source_keys(cfg)

  # guard: nothing configured — silent, exactly as the read-only scan is
  if not repo_keys:
    return { "configured": False, _APPLY_RESET: [], _APPLY_SKIPPED: [] }

  # walk the same configured-and-materialized units the scan walks, in the same order
  outcomes: dict[str, list[dict]] = { _APPLY_RESET: [], _APPLY_SKIPPED: [] }
  for repo_key in repo_keys:
    url = cfg[repo_key].get(UpstreamSetting.URL, "")
    for mount, unit_path, unit_dir in _mirrored_units(repo, cfg, repo_key):
      outcome = _apply_unit_reset(repo, repo_key, mount, unit_path, unit_dir, url)

      # a unit the repair does not cover has nothing to record
      if outcome is None:
        continue
      tag, entry = outcome
      outcomes[tag].append(entry)

  # both lists folded into the same envelope shape the scan returns
  return { "configured": True, **outcomes }


def main(argv: list[str]) -> int:
  """
  Run the `upstream-doctor` subcommand, in its read-only default mode or its `--apply` repair mode.

  Args:
    argv: Subcommand tail (optional `--cwd`, optional `--apply`).

  Returns:
    `0` when the pass completes — both modes report their whole outcome in the printed JSON.

  Raises:
    SystemExit: `argparse` rejects an unrecognised flag or a missing option value (exit `2`).
    SettingsError: The settings file cannot be read as a JSON object.
    subprocess.CalledProcessError: In `--apply` mode, staging or committing a released unit fails.
  """
  # the verb's flags: the directory inside the repository and the apply switch
  parser = argparse.ArgumentParser(prog = _PROG)
  parser.add_argument(_ARG_CWD, default = None)
  parser.add_argument(_ARG_APPLY, action = _ACTION_STORE_TRUE)
  args = parser.parse_args(argv)

  # scan, or apply, against the project whose settings configure the upstreams: the nearest settings within the
  # checkout
  repo = pilot_locator.query_settings_root(args.cwd)

  # settings that do not read as an object are refused, never reported as nothing being configured
  pilot_paths.require_valid_settings(repo)
  print(json.dumps(doctor_apply(repo) if args.apply else doctor_scan(repo)))
  return 0
