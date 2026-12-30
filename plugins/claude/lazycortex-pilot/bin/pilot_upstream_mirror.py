"""
The mirrored files of one unit: bringing them up to date, hashing them and comparing them with the accepted snapshot.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_upstream_fetch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_upstream_fetch import (  # noqa: E402
    MirrorAnswer, MirrorRequest,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_upstream_keys import (  # noqa: E402
    HASH_DISPLAY_LEN, SkipKey, UpstreamSetting,
)


_GIT = "git"

# The prefix of the folder a sync writes into before the finished mirror takes its place in the unit.
_STAGING_PREFIX = "upstream-sync-"

# The reason of a file this repository's own ignore rules exclude; the core verb never gives it.
SKIP_REASON_IGNORED = "ignored"

# Plan action of a file the sync primitive skipped rather than copied.
_ACTION_SKIPPED = "skipped"

# Text encoding used to hash the aggregate state signature.
_ENCODING = "utf-8"

# A NUL byte marks a file as binary; only a file without one has its line endings read as LF.
_NUL = b"\x00"
_CRLF_BYTES = b"\r\n"
_LF_BYTES = b"\n"


def has_source_content_changed(repo: Path, source_dir: Path) -> bool:
  """
  Report whether the freshly rewritten `source/` differs from its last committed state.

  The unit's revision moves only on this signal: the mirror clone is depth-1, so the last
  upstream commit that touched the unit's path cannot be walked from history — the observable
  equivalent is comparing the just-synced bytes against what the previous tick committed.

  Args:
    repo: Repository root.
    source_dir: The unit's `source/` directory, just rewritten by the sync.

  Returns:
    `True` when any file under `source/` is modified, added, or deleted relative to `HEAD`;
    `False` when the rewrite reproduced the committed bytes exactly.
  """
  status = subprocess.run(
      # waiver: git CLI vocabulary, not a domain constant
      [_GIT, "-C", str(repo), "status", "--porcelain", "-z", "--", str(source_dir)],
      check = False, capture_output = True,
  )
  return bool(status.stdout.strip())


def _sha256_file(path: Path) -> str:
  """
  Hash one file's content, with a text file's line endings read as LF.

  A CRLF copy of an LF text file hashes equal to the LF file; a binary file (one carrying a NUL
  byte) is hashed byte for byte.

  Args:
    path: File to hash.

  Returns:
    Hex sha256 digest.
  """

  # Domain(pilot.upstream):
  # # Line endings alone are not a content change
  # When upstream content is compared, a text file's CRLF and LF copies count as identical: a
  # difference in line endings only is not drift and never reopens a unit for review. A binary
  # file, recognised by carrying a NUL byte, is compared byte for byte, since for it every byte
  # is content.

  data = path.read_bytes()

  # a text file is hashed as LF so a CRLF copy never reads as drift; binary bytes stay exact
  if _NUL not in data:
    data = data.replace(_CRLF_BYTES, _LF_BYTES)
  return hashlib.sha256(data).hexdigest()


def tree_signature(base: Path) -> dict[str, str]:
  """
  Snapshot a directory's file content as `{relpath: sha256}`.

  Args:
    base: Directory to walk; absence yields an empty signature.

  Returns:
    Mapping of POSIX relpath to content hash, empty when `base` doesn't exist.
  """
  # guard: directory not created yet
  if not base.is_dir():
    return {}
  out: dict[str, str] = {}
  for dirpath, _dirs, files in os.walk(str(base)):
    for fname in files:
      p = Path(dirpath) / fname
      out[p.relative_to(base).as_posix()] = _sha256_file(p)
  return out


def _git_ignored(repo: Path, rel_paths: list[str]) -> set[str]:
  """
  Batch-check which repo-relative paths git would ignore.

  Args:
    repo: Repository root.
    rel_paths: Repo-relative POSIX paths to check.

  Returns:
    The subset of `rel_paths` git would ignore, each spelled exactly as given (names with non-ASCII characters,
    spaces or quotes included); empty when `rel_paths` is empty.
  """

  # Decision: only the repo's own `.gitignore` / exclude mechanism, not `.lazyignore` as well — a
  # `.lazyignore` entry hides a path from the runtime's tree walks, not from git, so the vault's
  # commit still carries the file and dropping it here would withhold content the vault tracks

  # guard: nothing to check
  if not rel_paths:
    return set()

  # the names travel NUL-separated both ways, so git neither splits one on a newline nor quotes one that holds
  # a non-ASCII character or a quote; they go and come back as bytes, spelled the way the file system spells
  # them, so no decoder or newline rule changes one
  proc = subprocess.run(
      [_GIT, "check-ignore", "-z", "--stdin"], cwd = str(repo),
      input = b"\0".join(os.fsencode(path) for path in rel_paths), capture_output = True, check = False,
  )
  return { name for name in os.fsdecode(proc.stdout).split("\0") if name }


def _apply_ignore_filter(repo: Path, source_dir: Path, plan: list[dict]) -> tuple[list[dict], list[dict]]:
  """
  Remove any synced file the vault's own git would ignore, folding it into the skip list.

  Args:
    repo: Repository root.
    source_dir: The unit's `source/` directory, already synced by `remote-mirror`.
    plan: The applied sync plan for this unit (`remote-mirror`'s own action/reason items).

  Returns:
    `(kept_plan, newly_skipped)` — `kept_plan` excludes any item this filter removed;
    `newly_skipped` carries `{path, reason: "ignored"}` for each one, plus `size`/`hash` where
    the file was still readable at deletion time (never for a symlink), read before it is
    deleted so a content-only edit to an otherwise-ignored file still
    participates in drift detection, for the caller to fold into the unit's current
    skipped-file list alongside `remote-mirror`'s own skips.
  """
  landed = [item for item in plan if item.get(MirrorAnswer.ACTION) in (MirrorAnswer.ADDED, MirrorAnswer.UPDATED)]
  rel_paths = [str((source_dir / item[MirrorAnswer.PATH]).relative_to(repo)) for item in landed]
  ignored = _git_ignored(repo, rel_paths)
  kept: list[dict] = []
  skipped: list[dict] = []
  for item in plan:
    file_path = source_dir / item[MirrorAnswer.PATH]
    rel_in_repo = str(file_path.relative_to(repo))
    if rel_in_repo in ignored:
      entry = { SkipKey.PATH: item[MirrorAnswer.PATH], SkipKey.REASON: SKIP_REASON_IGNORED }

      # record the file's own size/hash before deleting it — the bytes are gone after
      if file_path.is_file() and not file_path.is_symlink():
        entry[SkipKey.SIZE] = file_path.stat().st_size
        entry[SkipKey.HASH] = _sha256_file(file_path)
      file_path.unlink(missing_ok = True)
      skipped.append(entry)
      continue
    kept.append(item)
  return kept, skipped


def aggregate_hash(signature: dict[str, str], skipped: list[dict]) -> str:
  """
  Combine a mirrored tree's content signature and its skipped-file list into one state hash.

  Used both to compare `source/` against `processed/` and to compare the current
  state against a stored postponed hash.

  Args:
    signature: `{relpath: sha256}` of every mirrored file.
    skipped: Skip-list entries, each carrying at least a `path`; a `hash` key (present for
      oversized/binary skips this module hashed itself) folds into the aggregate too.

  Returns:
    Hex sha256 digest over a canonical, sorted rendering of both inputs.
  """
  lines = [f"{k}:{v}" for k, v in sorted(signature.items())]

  # a skip entry's hash is truncated to `HASH_DISPLAY_LEN` on every round trip through a
  # rendered note (the listing displays only that many characters, and
  # reading it back can only ever recover what was displayed) — truncating here too keeps a
  # freshly-synced full hash and a round-tripped one comparable at the same precision, so an
  # accepted unit whose only change was a skipped file never spuriously re-drifts
  lines += sorted(
      f"skip:{item.get(SkipKey.PATH)}:{item.get(SkipKey.HASH, '')[:HASH_DISPLAY_LEN]}"
      for item in skipped
  )
  return hashlib.sha256("\n".join(lines).encode(_ENCODING)).hexdigest()


def _replace_source(source_dir: Path, fresh: Path) -> None:
  """
  Put a freshly mirrored tree in the place of a unit's `source/` directory.

  Args:
    source_dir: The unit's `source/` directory; what it held is dropped whole.
    fresh: The fresh mirror of the unit's own root; need not exist when the unit mirrors no file.
  """
  if source_dir.is_dir():
    shutil.rmtree(source_dir)

  # guard: nothing matched this sync (an empty unit, or every file skipped) — an empty mirror
  if not fresh.is_dir():
    source_dir.mkdir(parents = True)
    return
  source_dir.parent.mkdir(parents = True, exist_ok = True)
  shutil.move(fresh, source_dir)


def sync_unit_source(
    repo: Path, source_cfg: dict, clone_dir: Path, source_path: str,
    unit_path: str, source_dir: Path, max_bytes: int, *, inspect: Callable[[Path], object],
) -> tuple[list[dict], str | None, str | None]:
  """
  Bring one unit's `source/` directory up to date as a flat mirror of its own root, filtered
  against the vault's own ignore rules on top of `remote-mirror`'s own skip classification.

  The old mirror stays until the new one is complete: a sync failure reported by `remote-mirror`, or `inspect`
  raising, leaves `source_dir` as it was.

  Args:
    repo: Repository root.
    source_cfg: The owning source's config record.
    clone_dir: The source's shared working-clone directory.
    source_path: The mount's in-repo root.
    unit_path: The unit's own path, relative to `source_path`.
    source_dir: The unit's `source/` directory, replaced whole when the sync succeeds and `inspect` does not raise.
    max_bytes: Per-file size ceiling passed to `remote-mirror`.
    inspect: Called with the unit's fresh mirror before it replaces the old one; whatever it raises travels on and
      leaves `source_dir` as it was.

  Returns:
    `(skip_entries, fetched_sha, error)` — every currently-skipped file (`remote-mirror`'s own
    `too-large`/`binary`/`symlink` reasons plus this module's own `ignored`), path fields
    relative to the unit's own root, each carrying a size/hash where the bytes are still
    readable, and the clone's resolved commit SHA on success (`error` is `None`); `([], None,
    error)` on an in-band failure (`source_dir` is left as it was).

  Raises:
    RuntimeError: When the core plugin's CLI cannot be found, or `remote-mirror` answers outside its contract.
    OSError: When the staging folder or `source_dir` cannot be written.
    Exception: Whatever `inspect` raises, unchanged.
  """
  include_root = f"{source_path}/{unit_path}" if source_path and source_path != "." else unit_path

  # the verb writes every file at its clone-relative path, so it writes beside the clone, and only a finished mirror
  # takes the place of the old one: a failed sync leaves the unit untouched, a file removed upstream never survives
  staging_root = clone_dir.parent.parent
  staging_root.mkdir(parents = True, exist_ok = True)
  with tempfile.TemporaryDirectory(prefix = _STAGING_PREFIX, dir = staging_root) as staging:
    result = pilot_upstream_fetch.call_remote_mirror(repo, {
        MirrorRequest.URL: source_cfg.get(UpstreamSetting.URL),
        MirrorRequest.BRANCH: source_cfg.get(UpstreamSetting.BRANCH),
        MirrorRequest.CACHE_DIR: str(clone_dir), MirrorRequest.INCLUDE: [f"{include_root}/**"],
        MirrorRequest.MAX_BYTES: max_bytes, MirrorRequest.DEST: staging,
        MirrorRequest.MODE: MirrorRequest.SYNC, MirrorRequest.SKIP_FETCH: True,
    })

    # guard: the sync failed — isolated to this unit, whose mirror stays as it was
    if MirrorAnswer.ERROR in result:
      return [], None, str(result[MirrorAnswer.ERROR])
    fresh = Path(staging) / include_root
    inspect(fresh)
    _replace_source(source_dir, fresh)
  plan = result.get(MirrorAnswer.PLAN, [])

  # every downstream path (skip entries, ignore-filter, note rendering) reads unit-relative,
  # not clone-relative — strip the prefix the mirror no longer carries
  clone_prefix = f"{include_root}/"
  flat_plan = [
      { **item, MirrorAnswer.PATH: item[MirrorAnswer.PATH][len(clone_prefix):] }
      for item in plan if item[MirrorAnswer.PATH].startswith(clone_prefix)
  ]
  primitive_skips = [item for item in flat_plan if item.get(MirrorAnswer.ACTION) == _ACTION_SKIPPED]
  entries: list[dict] = []
  for item in primitive_skips:
    clone_file = clone_dir / include_root / item[MirrorAnswer.PATH]
    entry = { SkipKey.PATH: item[MirrorAnswer.PATH], SkipKey.REASON: item.get(SkipKey.REASON, "") }

    # record size/hash from the clone, which still holds the bytes of a too-large/binary skip
    # (never of a symlink)
    if clone_file.is_file() and not clone_file.is_symlink():
      entry[SkipKey.SIZE] = clone_file.stat().st_size
      entry[SkipKey.HASH] = _sha256_file(clone_file)
    entries.append(entry)
  _, ignored = _apply_ignore_filter(repo, source_dir, flat_plan)
  entries.extend(ignored)
  return entries, result.get(MirrorAnswer.FETCHED_SHA), None


def diff_unit(
    source_dir: Path, processed_dir: Path, skipped_current: list[dict], skipped_processed: list[dict],
) -> tuple[list[str], list[str], list[str], list[str]]:
  """
  Diff a unit's current mirror against its last-processed snapshot, mirror and skip-lists alike.

  Args:
    source_dir: The unit's current `source/` directory.
    processed_dir: The unit's last-processed `processed/` directory (need not exist — an empty
      signature reads as "everything is added").
    skipped_current: Current-state skip entries (`path` + optional `hash`).
    skipped_processed: Last-processed-state skip entries, same shape.

  Returns:
    `(added, modified, removed, skip_changed)` — sorted POSIX-relpath lists; `skip_changed`
    names a skipped file whose own recorded hash differs between the two states.
  """
  # the three-way mirrored-file diff: present only on one side, or present on both with a
  # changed content hash
  cur_sig = tree_signature(source_dir)
  processed_sig = tree_signature(processed_dir)
  added = sorted(path for path in cur_sig if path not in processed_sig)
  removed = sorted(path for path in processed_sig if path not in cur_sig)
  modified = sorted(
      path for path, digest in cur_sig.items() if path in processed_sig and processed_sig[path] != digest
  )

  # the skip-list side of the same comparison — a skipped file's own hash stands in for content
  # it was never actually mirrored, so its bucket is "changed", not added/modified/removed
  cur_skip = { item[SkipKey.PATH]: item.get(SkipKey.HASH, "") for item in skipped_current }
  processed_skip = { item[SkipKey.PATH]: item.get(SkipKey.HASH, "") for item in skipped_processed }
  skip_changed = sorted(
      path for path in cur_skip.keys() | processed_skip.keys() if cur_skip.get(path) != processed_skip.get(path)
  )
  return added, modified, removed, skip_changed
