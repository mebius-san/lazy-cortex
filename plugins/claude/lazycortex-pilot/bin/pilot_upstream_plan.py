"""
Planning of one tick: the file tree of every source and the units the tick considers.
"""
from __future__ import annotations

import re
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
import pilot_upstream_config  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
    UpstreamSetting,
)


# How a source's planning error is marked when the planner raised instead of reporting the failure.
PLAN_RAISED_PREFIX = "planning raised: "

# Characters that make a source directory name unsafe for the vault.
_UNSAFE_NAME_CHARS = frozenset({ "#", "[", "]", "|", ":" })
# Why a source directory is refused as a unit.
_CASE_DUPLICATE_REASON = "case-only duplicate of another unit directory"
_UNSAFE_CHAR_REASON = "unsafe character {char!r} in directory name {segment!r}"

# Throwaway plan-mode `dest` segment — plan mode never writes, so this path is never created;
# it only has to be a value `remote-mirror`'s own path-relative-to-`dest` classification accepts.
_PLAN_DEST_SEGMENT = ".unused-plan-dest"


# ----------------------------------------------------------------------------------------
class GlobMatcher:
  """
  Shell-style glob matcher with path-aware separator semantics, equal to those the core
  `remote-mirror` verb applies to its include globs.

  Matches repo-relative POSIX paths against glob patterns where a single `*` matches within one
  path component and `**` matches zero or more whole components.
  """

  def __init__(self) -> None:
    """
    Create a matcher ready to test paths against glob patterns.
    """
    self._cache: dict[str, re.Pattern] = {}

  def match(self, rel_posix: str, pattern: str) -> bool:
    """
    Return True when `rel_posix` matches `pattern` under shell glob semantics.

    Args:
      rel_posix: Path-relative POSIX path string (no leading `/`).
      pattern: Shell glob pattern; `**` matches zero or more path components.

    Returns:
      True on a match, False otherwise.
    """
    # compile once per pattern — the same globs are re-tested against every candidate path
    # opt: cached by glob text — valid while compiling depends on nothing but the pattern string
    if pattern not in self._cache:
      self._cache[pattern] = self._compile(pattern)
    return bool(self._cache[pattern].match(rel_posix))

  def _compile(self, pattern: str) -> re.Pattern:
    """
    Compile one glob pattern to a `re.Pattern` with the same `*`/`**` semantics as `match`.

    Args:
      pattern: Shell glob pattern; may or may not contain `**`.

    Returns:
      Compiled regular expression equivalent to the pattern under this class's glob rules.
    """
    # translate each literal stretch between `**` runs: `*` and `?` never cross a `/`, so they
    # stay inside one path component
    parts = pattern.split("**")
    segs: list[str] = []
    for part in parts:
      escaped = re.escape(part).replace(r"\*", "[^/]*").replace(r"\?", "[^/]")
      segs.append(escaped)

    # `**` crosses components; a `/**/` in the middle may also match zero components, so the two
    # slashes around it collapse to one instead of demanding a non-empty middle
    regex = ".*".join(segs)
    regex = regex.replace("/.*/", "(?:/|/.*/)")

    # a leading `**/` also matches at the root and a trailing `/**` also matches the directory
    # itself — both stand for zero or more components, so each is made optional as a whole
    if regex.startswith(".*/"):
      regex = "(?:.*/)?" + regex[3:]
    if regex.endswith("/.*"):
      regex = regex[:-3] + "(?:/.*)?"
    return re.compile("^" + regex + "$")


def _match_unit_dirs(all_paths: list[str], source_path: str, units: list[str], exclude: list[str]) -> set[str]:
  """
  Derive candidate unit directories (relative to `source_path`) matching a mount's `units` globs.

  Args:
    all_paths: Every file path in the fetched clone, clone-root-relative.
    source_path: The mount's in-repo root.
    units: Unit-boundary glob patterns, relative to `source_path`.
    exclude: Exclusion glob patterns, same relative base, checked after `units`.

  Returns:
    Set of matched unit-path strings (POSIX, relative to `source_path`).
  """
  matcher = GlobMatcher()
  prefix = f"{source_path}/" if source_path and source_path != "." else ""

  # collect every directory segment under source_path that appears in the file-path list
  dirs: set[str] = set()
  for p in all_paths:
    # files outside this mount's source_path contribute no segment
    if prefix and not p.startswith(prefix):
      continue
    rel = p[len(prefix):]
    parts = rel.split("/")[:-1]
    for depth in range(1, len(parts) + 1):
      dirs.add("/".join(parts[:depth]))

  # a directory is a unit when some `units` glob matches it and no `exclude` glob does
  matched: set[str] = set()
  for d in dirs:
    if any(matcher.match(d, pat) for pat in units) and not any(matcher.match(d, pat) for pat in exclude):
      matched.add(d)
  return matched


def is_unit_in_globs(unit_path: str, units: list[str], exclude: list[str]) -> bool:
  """
  Test one unit path against a mount's `units`/`exclude` globs directly, independent of whether
  the directory currently exists in the fetched tree.

  Args:
    unit_path: Unit path, relative to the mount's `source_path`.
    units: Unit-boundary glob patterns.
    exclude: Exclusion glob patterns, checked after `units`.

  Returns:
    `True` when `unit_path` matches at least one `units` pattern and no `exclude` pattern.
  """

  # Decision: a pure config-glob test, not membership in the `_match_unit_dirs` set — a directory
  # that vanished from the source tree also vanishes from that set, so it could never tell
  # "still in scope but gone" (orphaned) apart from "fell out of the globs" (excluded)

  # in scope means some `units` glob matches and no `exclude` glob does
  matcher = GlobMatcher()
  return (
      any(matcher.match(unit_path, pat) for pat in units)
      and not any(matcher.match(unit_path, pat) for pat in exclude)
  )


def _has_overlap(unit_dirs: set[str]) -> bool:
  """
  Detect a nested or duplicate match among a mount's unit directories.

  Args:
    unit_dirs: Matched unit-path strings for one mount.

  Returns:
    `True` when one matched path is a path-prefix of another (config refusal for the mount).
  """
  paths = sorted(unit_dirs)
  for i, a in enumerate(paths):
    for b in paths[i + 1:]:
      if b == a or b.startswith(a + "/"):
        return True
  return False


def _invalid_char_reason(unit_path: str) -> str | None:
  """
  Test one candidate unit path for vault-unsafe characters, independent of any other
  unit's own name.

  Args:
    unit_path: Candidate unit path, relative to the mount's `source_path`.

  Returns:
    A human-readable refusal reason, or `None` when every segment is vault-safe.
  """

  # Domain(pilot.upstream):
  # # Vault-unsafe upstream names are refused, never renamed
  # An upstream directory whose name would break the vault's own markdown syntax — carrying a
  # tag marker, a wikilink bracket, a table pipe, or a frontmatter-breaking colon — is refused
  # outright rather than landed under an escaped or sanitised spelling. The unit simply never
  # materializes; inventing a substitute name the upstream source never had would only stop
  # matching the source the next time it is fetched.

  for segment in unit_path.split("/"):
    bad = next((ch for ch in _UNSAFE_NAME_CHARS if ch in segment), None)

    # the first offending character is the reason reported; one reason is enough
    if bad is not None:
      return _UNSAFE_CHAR_REASON.format(char = bad, segment = segment)
  return None


def _filter_invalid_units(
    candidates: set[str], existing: set[str],
) -> tuple[set[str], list[tuple[str, str]]]:
  """
  Split a mount's freshly-matched candidate unit paths into vault-safe and refused.

  A candidate whose name collides only in case with an already-landed unit path in `existing` is
  refused, never accepted in place of the landed spelling.

  Args:
    candidates: Unit paths this tick's source tree matched against the configured globs.
    existing: Unit paths already materialized in the vault for this mount — their names are
      never re-validated (already accepted on a prior tick); they only seed the case-collision
      check so a fresh candidate cannot silently overwrite one of them. A candidate that IS one
      of these (the ordinary idle-tick re-match of an already-landed unit) is never its own
      collision — only a DIFFERENT spelling colliding in case counts.

  Returns:
    `(accepted, refused)` — the vault-safe subset of `candidates`, and `(unit_path, reason)`
    pairs for every refused one, source-order-independent (sorted by `unit_path`).
  """

  # Domain(pilot.upstream):
  # # An upstream unit that differs from a landed unit only in letter case is refused
  # A freshly matched upstream unit whose name differs from an already-landed unit only in
  # letter case is never accepted. On a case-insensitive filesystem the two spellings are one
  # folder, so accepting the newcomer would overwrite the landed unit or shadow it. The landed
  # spelling keeps the name and the newcomer is refused, however the two arrive in the source.

  # casefold -> the one original spelling that currently owns it
  taken = { name.casefold(): name for name in existing }
  accepted: set[str] = set()
  refused: list[tuple[str, str]] = []
  for unit_path in sorted(candidates):
    reason = _invalid_char_reason(unit_path)
    casefolded = unit_path.casefold()

    # something else (a different spelling) already owns this casefolded name
    if reason is None and taken.get(casefolded, unit_path) != unit_path:
      reason = _CASE_DUPLICATE_REASON
    if reason is not None:
      refused.append((unit_path, reason))
      continue
    accepted.add(unit_path)
    taken.setdefault(casefolded, unit_path)
  return accepted, refused


def _plan_source_tree(
    repo: Path, repo_key: str, source_cfg: dict, mounts: dict[str, str],
) -> tuple[list[str], str | None]:
  """
  Fetch one source once and plan its full file tree across every configured mount.

  A single read-only `remote-mirror` plan call, scoped to the union of every mount's
  `source_path`, gives every downstream unit-directory match for that source without a second
  network round-trip per mount.

  Args:
    repo: Repository root.
    repo_key: The source's key.
    source_cfg: The source's config record (`url`, `branch?`, `mounts`).
    mounts: `{mount_name: source_path}` already resolved from `source_cfg`.

  Returns:
    `(paths, error)` — clone-root-relative file paths on success (`error` is `None`), or
    `([], error)` when the clone/fetch step itself failed or the source has no usable `url`.
  """
  url = source_cfg.get(UpstreamSetting.URL)

  # guard: malformed source record — nothing to fetch
  if not url:
    return [], "missing 'url'"
  clone_dir = pilot_upstream_fetch.clone_dir_of(repo, repo_key)

  # guard: an existing clone points at a different remote — never silently re-fetch the wrong repo
  if pilot_upstream_fetch.has_clone_origin_mismatch(clone_dir, url):
    return [], f"clone origin mismatch for '{repo_key}': configured url is '{url}'"
  include = [f"{sp}/**" if sp and sp != "." else "**" for sp in mounts.values()]
  result = pilot_upstream_fetch.call_remote_mirror(repo, {
      MirrorRequest.URL: url, MirrorRequest.BRANCH: source_cfg.get(UpstreamSetting.BRANCH),
      MirrorRequest.CACHE_DIR: str(clone_dir),
      MirrorRequest.INCLUDE: include, MirrorRequest.DEST: str(clone_dir / _PLAN_DEST_SEGMENT),
      MirrorRequest.MODE: MirrorRequest.PLAN,
  })

  # guard: `remote-mirror` reported an in-band fetch failure — isolate this source, not the tick
  if MirrorAnswer.ERROR in result:
    return [], str(result[MirrorAnswer.ERROR])
  return [item[MirrorAnswer.PATH] for item in result.get(MirrorAnswer.PLAN, [])], None


def plan_all_sources(repo: Path, cfg: dict) -> dict[str, tuple[list[str], str | None]]:
  """
  Plan every configured source's file tree exactly once for this tick.

  Args:
    repo: Repository root.
    cfg: Parsed `pilot.upstream` section.

  Returns:
    `{repo_key: (tree_paths, error)}`, one entry per configured source; a source whose planning raised carries
    that failure as its `error`, marked as raised and so distinct from a reported fetch failure.
  """
  out: dict[str, tuple[list[str], str | None]] = {}
  for repo_key in pilot_upstream_config.source_keys(cfg):
    source_cfg = cfg[repo_key]
    mounts = pilot_upstream_config.mount_source_paths(source_cfg)

    # one source that cannot be planned becomes that source's own error, like a failed fetch,
    # so the sources after it are still planned
    try:
      out[repo_key] = _plan_source_tree(repo, repo_key, source_cfg, mounts)
    # waiver: the per-source boundary catches every failure type on purpose — the planner reaches
    # a sibling CLI and the mirror, and none of their faults may stop the other sources
    except Exception as error:  # pylint: disable=broad-exception-caught
      out[repo_key] = ( [], f"{PLAN_RAISED_PREFIX}{type(error).__name__}: {error}" )
  return out


def order_units(
    repo: Path, cfg: dict, tree_by_source: dict[str, tuple[list[str], str | None]],
) -> tuple[list[tuple[str, str, str]], set[tuple[str, str]], dict[str, list[tuple[str, str, str]]]]:
  """
  Build the deterministic, tick-stable list of every unit to consider — the union of the
  source tree's config-matched directories and whatever unit directories already exist in the vault.

  Args:
    repo: Repository root.
    cfg: Parsed `pilot.upstream` section.
    tree_by_source: This tick's already-planned `{repo_key: (tree_paths, error)}`, from
      `plan_all_sources` — never re-fetched here.

  Returns:
    `(ordered, refused_mounts, invalid_names)` — sorted `(repo_key, mount, unit_path)` tuples;
    the set of `(repo_key, mount)` pairs whose `units` overlap this tick, whose units are still
    listed when they landed earlier; and
    `{repo_key: [(mount, unit_path, reason), ...]}` for every freshly-matched candidate this
    tick refused for a vault-unsafe name — never enumerated into `ordered` at all.
  """
  out: list[tuple[str, str, str]] = []
  refused_mounts: set[tuple[str, str]] = set()
  invalid_names: dict[str, list[tuple[str, str, str]]] = {}
  for repo_key in pilot_upstream_config.source_keys(cfg):
    source_cfg = cfg[repo_key]
    mounts = pilot_upstream_config.mount_source_paths(source_cfg)
    tree_paths, error = tree_by_source.get(repo_key, ([], "not planned"))
    for mount, source_path in mounts.items():
      rec = (source_cfg.get(UpstreamSetting.MOUNTS) or {}).get(mount) or {}
      units_cfg = list(rec.get(UpstreamSetting.UNITS) or [])
      exclude_cfg = list(rec.get(UpstreamSetting.EXCLUDE) or [])
      matched: set[str] = set()

      # a readable tree is matched against the configured units; on an unreadable one only
      # vault-existing units stay visitable
      if error is None:
        matched = _match_unit_dirs(tree_paths, source_path, units_cfg, exclude_cfg)

        # overlapping units refuse the whole mount, not the tick
        if _has_overlap(matched):
          refused_mounts.add((repo_key, mount))

      # freshly matched candidates with a vault-unsafe name are dropped and recorded per source;
      # units the vault already holds pass through untouched
      existing = pilot_upstream_config.find_landed_units(repo, repo_key, mount)
      matched, refused = _filter_invalid_units(matched, existing)
      if refused:
        invalid_names.setdefault(repo_key, []).extend(
            (mount, unit_path, reason) for unit_path, reason in refused
        )

      # the tick visits every matched unit together with every unit the vault already holds
      for unit_path in sorted(matched | existing):
        out.append((repo_key, mount, unit_path))
  return sorted(out), refused_mounts, invalid_names
