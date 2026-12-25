"""
One `spec.upstream` tick, all three lifecycle phases (`docs/tasks/lazycortex-specs.upstream.md`
§ 8), one unit at a time.

**Phase A — unfreeze.** For each `UpstreamStatus.IN_REVIEW` unit, reads its linked request
file's own `request_status` / `review_active` / `review_result` and closes the freeze: accepted
routing replaces `processed/` with `source/` and moves the unit to `processed`; a stopped review
or a routing decision naming no target releases the unit back to `drifted`/`new`; a request file
that no longer resolves is left frozen for `doctor_scan` (§ 13, below) to catch as a dangling
mutex.

**Phase B — fetch and detect.** Mirrors each configured unit's directory via the `remote-mirror`
core primitive (`dev.plugin-boundaries.md` § 1c) into
`upstream/<repo-key>/<mount>/<unit-path>/source/`, diffs it against `processed/`, derives the
closed `UpstreamStatus` set, and rewrites each touched unit's own folder-note (`# Actions`
checkbox, skipped-file lists).

**Phase C — request.** For a `new`/`drifted`/`postponed` unit whose `# Actions` checkbox the
operator ticked in a prior commit, diffs `source/` against `processed/`, writes a body-only
request file under `requests/`, and freezes the unit onto `UpstreamStatus.IN_REVIEW` with a
link back to it.

Every phase's write for one unit lands in that unit's own single atomic commit under a bot
identity, bounded by `max_units_per_tick` with a persisted cursor for continuation across
ticks. Every configured source's own repo-level folder-note (§ 5: fetch status, retry
bookkeeping against `fetch_failure_threshold`, a live Dataview summary of its units) is kept
current every tick, in its own atomic commit, independent of that per-unit budget.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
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
import request_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_language  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
from spec_keys import (  # noqa: E402
    Gate, HistoryEvent, LangId, PluginErrorCause, PluginIncident, SpecKey, SpecValue, UPSTREAM_ACTION_LABELS,
    UPSTREAM_FROZEN_STATUSES, UpstreamAction, UpstreamKey, UpstreamRole, UpstreamSourceKey, UpstreamSourceStatus,
    UpstreamStatus,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_lockit import Lockit  # noqa: E402


# Known forge hosts mapped to the path segment their blob-view URL puts before the revision.
_KNOWN_FORGE_HOSTS = {
    "github.com": "blob",
    "gitea.com": "src/commit",
    "codeberg.org": "src/commit",
}

# GitLab's blob-URL shape differs from the table above (`-/blob` segment); `.com` plus any
# self-hosted `gitlab.*` subdomain share it.
_GITLAB_COM = "gitlab.com"
_GITLAB_SUBDOMAIN_PREFIX = "gitlab."

# Plan action of a file the sync primitive skipped rather than copied.
_ACTION_SKIPPED = "skipped"

# Statuses a released-gated unit may hold onto instead of advancing into a fresh new/drifted
# transition (§ released-gate: status stays put).
_GATE_HOLD_STATUSES = (UpstreamStatus.NEW, UpstreamStatus.DRIFTED, UpstreamStatus.PROCESSED)

# Cursor-file field name.
_CURSOR_KEY = "cursor"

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

# How a source's planning error is marked when the planner raised instead of reporting the failure
_PLAN_RAISED_PREFIX = "planning raised: "


class _K:
  """
  String and numeric constants for the upstream fetch/detect worker.

  Attributes:
    SPEC_SECTION: Settings top-level key holding plugin-owned spec settings.
    UPSTREAM_SECTION: `spec` settings sub-key holding every configured upstream source.
    MAX_UNITS: Config key naming the shared per-tick unit-work budget.
    MAX_TEXT_BYTES: Config key naming the per-file mirror size ceiling.
    FETCH_FAILURE_THRESHOLD: Config key naming the source-note retry threshold (read-through
      only — Phase B never consumes it).
    RESERVED_KEYS: Config keys under `upstream` that are never a `<repo-key>`.
    URL: Per-source config key naming the git URL.
    BRANCH: Per-source config key naming the tracked branch.
    MOUNTS: Per-source config key holding the mount map.
    SOURCE_PATH: Per-mount config key naming the in-repo root.
    UNITS: Per-mount config key holding the unit-boundary glob list.
    EXCLUDE: Per-mount config key holding the exclusion glob list.
    DEFAULT_MAX_UNITS: Fallback `max_units_per_tick`.
    DEFAULT_MAX_TEXT_BYTES: Fallback `max_text_file_bytes`.
    DEFAULT_FAILURE_THRESHOLD: Fallback `fetch_failure_threshold`.
    UPSTREAM_ROOT: Repository-root-relative segment upstream mirrors live under.
    RUNTIME_CLONE_ROOT: Repo-relative dir holding one gitignored clone per `<repo-key>`.
    CURSOR_FILE: Repo-relative path of the fetch-phase continuation cursor.
    SOURCE_DIR: Unit-relative dir holding the current mirror.
    PROCESSED_DIR: Unit-relative dir holding the last-processed snapshot.
    MD_SUFFIX: Markdown file extension.
    GIT: Git executable name.
    GIT_DIR: `.git` entry marking a working copy.
    BOT_NAME: Git author name for this module's own commits.
    BOT_EMAIL: Git author email for this module's own commits.
    ACTIONS_H1: Heading of a unit note's operator-actions section.
    SKIPPED_CURRENT_H1: Heading of a unit note's current not-mirrored-file list.
    SKIPPED_PROCESSED_H1: Heading of a unit note's processed not-mirrored-file list.
    LEGACY_SKIPPED_CURRENT_H1: The current list's pre-rename heading, read-only fallback.
    LEGACY_SKIPPED_PROCESSED_H1: The processed list's pre-rename heading, read-only fallback.
    HISTORY_H1: Heading of a unit note's closed-request log.
    NONE_MARKER: Placeholder line rendered under an empty list section.
    MODE_PLAN: `remote-mirror` plan-only mode token.
    MODE_SYNC: `remote-mirror` sync mode token.
    REPO_ROOT_ENV: Env var the core CLI reads to resolve settings/paths against.
    REMOTE_MIRROR_VERB: The core CLI's `remote-mirror` subcommand token.
    PROG: CLI program name shown in `--help` output.
    ARG_CWD: CLI flag overriding the repo root.
    ARG_APPLY: `upstream-doctor` flag selecting its repair mode over its read-only default.
    ACTION_STORE_TRUE: `argparse` action name for a boolean flag.
    MODE: `remote-mirror` request field naming the mode token.
    CACHE_DIR: `remote-mirror` request field naming the shared working-clone directory.
    INCLUDE: `remote-mirror` request field naming the include-glob list scoping the request.
    MAX_BYTES: `remote-mirror` request field naming the per-file size ceiling.
    DEST: `remote-mirror` request field naming the sync/plan destination directory.
    SKIP_FETCH: `remote-mirror` request field reusing an existing clone without a network
      round-trip — set on every per-unit sync, since the tick's own plan call already fetched.
    REQUEST_H1: Heading of a request body's sole, service-only section.
    REQUEST_STATUS_KEY: Frontmatter key naming a request file's lifecycle status.
    REQUEST_REVIEW_ACTIVE_KEY: Frontmatter key naming whether a request is under active review.
    REQUEST_REVIEW_RESULT_KEY: Frontmatter key naming a finalized review's terminal verdict.
    REQUEST_STATUS_DRAFT: Pre-terminal `request_status` value.
    REQUEST_STATUS_ACCEPTED: Terminal `request_status` value for a routed-and-applied request.
    REQUEST_STATUS_REJECTED: Terminal `request_status` value for a request whose routing named
      no applicable target.
    SOURCE_NOTE_H1: Heading of a source note's fetch-status section.
    SOURCE_UNITS_H1: Heading of a source note's Dataview unit-summary section.
    SOURCE_INVALID_H1: Heading of a source note's vault-unsafe-directory-name list (§ 3/§ 5).
    REFERENCES_DIR: The plugin subdirectory holding the shipped icon registry.
    ICON_REGISTRY_FILE: Filename of the shipped iconize matcher registry.
    ICON_MATCHERS: Registry key holding the matcher list.
    ICON_WHEN: Matcher key holding the frontmatter predicate.
    ICON_RESOLVE: Matcher key holding the resolved paint.
    ICON_PRIORITY: Matcher key holding the tie-break priority.
    ICON_NAME: Resolve key holding the icon name.
    ICON_COLOR: Resolve key holding the icon colour.
    ICON_BORROW_MARK: Opening of a template token — an icon name carrying it borrows the note's
      own icon rather than naming one.
    ROLE_KEY: Frontmatter key carrying a note's role.
    TAGS_KEY: Frontmatter list key carrying a note's tags.
    ICONIZE_ICON: Frontmatter key carrying a folder-note's icon.
    ICONIZE_COLOR: Frontmatter key carrying a folder-note's icon colour.
    SOURCE_NOTE_ICON: Default icon seeded on every source's repo-level folder-note.
    ROOT_NOTE_ICON: Default icon seeded on the root upstream catalog note.
    INTAKE_COLOR: Accent colour the root catalog note and each per-source note carry — both are
      intake shelves, which the catalog paints apart from the ordinary containers.
    ROOT_NOTE_TITLE: Title line of the root upstream catalog note.
    UNSAFE_NAME_CHARS: Characters that make a source directory name vault-unsafe (§ 3).
    CASE_DUPLICATE_REASON: Refusal reason rendered for a name colliding only in case (§ 3).
    UNSAFE_CHAR_REASON: Refusal reason template rendered for a directory name carrying a vault-unsafe character
      (§ 3), with `{char}` and `{segment}` placeholders.
    MOUNT_REFUSED_REASON: Refusal reason rendered beside a mount whose `units` globs overlap.
    DATAVIEWJS_FENCE: Fenced-code language tag opening a `dataviewjs` block.
    DOCTOR_PROG: CLI program name shown in `upstream-doctor --help` output.
  """

  # Settings top-level key holding plugin-owned spec settings.
  SPEC_SECTION = "spec"
  # `spec` settings sub-key holding every configured upstream source.
  UPSTREAM_SECTION = "upstream"
  # Config key naming the shared per-tick unit-work budget.
  MAX_UNITS = "max_units_per_tick"
  # Config key naming the per-file mirror size ceiling.
  MAX_TEXT_BYTES = "max_text_file_bytes"
  # Config key naming the source-note retry threshold (read-through only — Phase B never consumes it).
  FETCH_FAILURE_THRESHOLD = "fetch_failure_threshold"
  # Config keys under `upstream` that are never a `<repo-key>`.
  RESERVED_KEYS = frozenset({MAX_UNITS, MAX_TEXT_BYTES, FETCH_FAILURE_THRESHOLD})
  # Per-source config key naming the git URL.
  URL = "url"
  # Per-source config key naming the tracked branch.
  BRANCH = "branch"
  # Per-source config key holding the mount map.
  MOUNTS = "mounts"
  # Per-mount config key naming the in-repo root.
  SOURCE_PATH = "source_path"
  # Per-mount config key holding the unit-boundary glob list.
  UNITS = "units"
  # Per-mount config key holding the exclusion glob list.
  EXCLUDE = "exclude"
  # Fallback `max_units_per_tick`.
  DEFAULT_MAX_UNITS = 7
  # Fallback `max_text_file_bytes`.
  DEFAULT_MAX_TEXT_BYTES = 1_048_576
  # Fallback `fetch_failure_threshold`.
  DEFAULT_FAILURE_THRESHOLD = 5
  # Repository-root-relative segment upstream mirrors live under.
  UPSTREAM_ROOT = "upstream"
  # Repo-relative dir holding one gitignored clone per `<repo-key>`.
  RUNTIME_CLONE_ROOT = ".runtime/lazy-specs/upstreams"
  # Repo-relative path of the fetch-phase continuation cursor.
  CURSOR_FILE = ".runtime/lazy-specs/upstream_tick_cursor.json"
  # Unit-relative dir holding the current mirror.
  SOURCE_DIR = "source"
  # Unit-relative dir holding the last-processed snapshot.
  PROCESSED_DIR = "processed"
  # Markdown file extension.
  MD_SUFFIX = ".md"
  # The plugin subdirectory holding the shipped icon registry.
  REFERENCES_DIR = "references"
  # Filename of the shipped iconize matcher registry.
  ICON_REGISTRY_FILE = "lazy-spec.iconize-registry.json"
  # Registry key holding the matcher list.
  ICON_MATCHERS = "matchers"
  # Matcher key holding the frontmatter predicate.
  ICON_WHEN = "when"
  # Matcher key holding the resolved paint.
  ICON_RESOLVE = "resolve"
  # Matcher key holding the tie-break priority.
  ICON_PRIORITY = "priority"
  # Resolve key holding the icon name.
  ICON_NAME = "iconName"
  # Resolve key holding the icon colour.
  ICON_COLOR = "iconColor"
  # Opening of a template token — an icon name carrying it borrows the note's own icon rather than naming one.
  ICON_BORROW_MARK = "{{"
  # Frontmatter key carrying a note's role.
  ROLE_KEY = "spec_role"
  # Frontmatter list key carrying a note's tags.
  TAGS_KEY = "tags"
  # Git executable name.
  GIT = "git"
  # `.git` entry marking a working copy.
  GIT_DIR = ".git"
  # Git author name for this module's own commits.
  BOT_NAME = "lazy-spec.upstream-tick"
  # Git author email for this module's own commits.
  BOT_EMAIL = "lazy-spec.upstream-tick@bot.invalid"
  # Heading of a unit note's operator-actions section.
  ACTIONS_H1 = "# Actions"
  # Heading of a unit note's current not-mirrored-file list.
  SKIPPED_CURRENT_H1 = "# Not mirrored (current)"
  # Heading of a unit note's processed not-mirrored-file list.
  SKIPPED_PROCESSED_H1 = "# Not mirrored (processed)"
  # The current list's pre-rename heading, read-only fallback.
  LEGACY_SKIPPED_CURRENT_H1 = "# Skipped (current)"
  # The processed list's pre-rename heading, read-only fallback.
  LEGACY_SKIPPED_PROCESSED_H1 = "# Skipped (processed)"
  # Heading of a unit note's closed-request log.
  HISTORY_H1 = "# History"
  # Placeholder line rendered under an empty list section.
  NONE_MARKER = "_(none)_"
  # `remote-mirror` plan-only mode token.
  MODE_PLAN = "plan"
  # `remote-mirror` sync mode token.
  MODE_SYNC = "sync"
  # Env var the core CLI reads to resolve settings/paths against.
  REPO_ROOT_ENV = "LAZY_REPO_ROOT"
  # The core CLI's `remote-mirror` subcommand token.
  REMOTE_MIRROR_VERB = "remote-mirror"
  # CLI program name shown in `--help` output.
  PROG = "lazycortex-specs upstream-tick"
  # CLI flag overriding the repo root.
  ARG_CWD = "--cwd"
  # `upstream-doctor` flag selecting its repair mode over its read-only default.
  ARG_APPLY = "--apply"
  # `argparse` action name for a boolean flag.
  ACTION_STORE_TRUE = "store_true"
  # `remote-mirror` request field naming the mode token.
  MODE = "mode"
  # `remote-mirror` request field naming the shared working-clone directory.
  CACHE_DIR = "cache_dir"
  # `remote-mirror` request field naming the include-glob list scoping the request.
  INCLUDE = "include"
  # `remote-mirror` request field naming the per-file size ceiling.
  MAX_BYTES = "max_bytes"
  # `remote-mirror` request field naming the sync/plan destination directory.
  DEST = "dest"
  # `remote-mirror` request field reusing an existing clone without a network round-trip — set on every per-unit
  # sync, since the tick's own plan call already fetched.
  SKIP_FETCH = "skip_fetch"
  # Heading of a request body's sole, service-only section.
  REQUEST_H1 = "# Upstream"
  # Frontmatter key naming a request file's lifecycle status.
  REQUEST_STATUS_KEY = "request_status"
  # Frontmatter key naming whether a request is under active review.
  REQUEST_REVIEW_ACTIVE_KEY = "review_active"
  # Frontmatter key naming a finalized review's terminal verdict.
  REQUEST_REVIEW_RESULT_KEY = "review_result"
  # Pre-terminal `request_status` value.
  REQUEST_STATUS_DRAFT = "draft"
  # Terminal `request_status` value for a routed-and-applied request.
  REQUEST_STATUS_ACCEPTED = "accepted"
  # Terminal `request_status` value for a request whose routing named no applicable target.
  REQUEST_STATUS_REJECTED = "rejected"
  # Heading of a source note's fetch-status section.
  SOURCE_NOTE_H1 = "# Fetch status"
  # Heading of a source note's Dataview unit-summary section.
  SOURCE_UNITS_H1 = "# Units"
  # Heading of a source note's vault-unsafe-directory-name list (§ 3/§ 5).
  SOURCE_INVALID_H1 = "# Invalid names"
  # Frontmatter key carrying a folder-note's icon.
  ICONIZE_ICON = "iconize_icon"
  # Frontmatter key carrying a folder-note's icon colour.
  ICONIZE_COLOR = "iconize_color"
  # Default icon seeded on every source's repo-level folder-note.
  SOURCE_NOTE_ICON = "LiGitFork"
  # Default icon seeded on the root upstream catalog note.
  ROOT_NOTE_ICON = "LiCloudDownload"

  # Domain(obsidian.icon-resolution):
  # # Intake shelf accent colour
  # Colour marks state, and an ordinary container carries none at all — but the intake shelf is
  # the deliberate exception to that rule. The vault-root request inbox and every upstream note
  # are where unprocessed material lands, so they must be findable at a glance among otherwise
  # colourless containers. They are painted with a fixed accent chosen to sit outside the state
  # palette entirely, so an intake shelf can never be misread as an asset sitting in some state.

  # accent colour shared by the root upstream catalog note and every per-source note
  INTAKE_COLOR = "#f0abfc"

  # Title line of the root upstream catalog note.
  ROOT_NOTE_TITLE = "# Upstream"
  # Characters that make a source directory name vault-unsafe (§ 3).
  UNSAFE_NAME_CHARS = frozenset({ "#", "[", "]", "|", ":" })
  # Refusal reason rendered for a name colliding only in case (§ 3).
  CASE_DUPLICATE_REASON = "case-only duplicate of another unit directory"
  # Refusal reason template rendered for a name carrying a vault-unsafe character (§ 3).
  UNSAFE_CHAR_REASON = "unsafe character {char!r} in directory name {segment!r}"
  # Refusal reason rendered beside a mount whose `units` globs overlap.
  MOUNT_REFUSED_REASON = "mount refused: overlapping `units` globs"
  # Fenced-code language tag opening a `dataviewjs` block.
  DATAVIEWJS_FENCE = "```dataviewjs"
  # CLI program name shown in `upstream-doctor --help` output.
  DOCTOR_PROG = "lazycortex-specs upstream-doctor"


# Reason token `remote-mirror` never emits — this module's own ignore-filter adds it on top of
# the primitive's `symlink` / `too-large` / `binary` set (`lazy-spec.config-protocol.md` Part 4).
SKIP_REASON_IGNORED = "ignored"

# Byte length of the truncated content-hash shown in a skipped-file listing line.
_HASH_DISPLAY_LEN = 12

# Repo-relative path of the settings file, mirroring `spec_paths.py`'s own constant.
_SETTINGS_REL = Path(".claude") / "lazy.settings.json"

# Throwaway plan-mode `dest` segment — plan mode never writes, so this path is never created;
# it only has to be a value `remote-mirror`'s own path-relative-to-`dest` classification accepts.
_PLAN_DEST_SEGMENT = ".unused-plan-dest"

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


# ----------------------------------------------------------------------------------------
class _PlanKey:
  """
  Field names of a `remote-mirror` response's plan items, mirrored from the primitive's own
  wire contract (`remote_mirror.py`'s `_Key` — not imported, per `dev.plugin-boundaries.md` § 2a).

  Attributes:
    PATH: Plan-item field naming the classified file's relative POSIX path.
    ACTION: Plan-item field naming the classification token.
    ERROR: Response field naming an error message when the request could not be completed.
    PLAN: Response field naming the classified plan-item list.
    ADDED: Action token for a newly landed file.
    UPDATED: Action token for a changed file.
    FETCHED_SHA: Response field naming the clone's resolved commit SHA on a successful sync.
  """

  # Plan-item field naming the classified file's relative POSIX path.
  PATH = "path"
  # Plan-item field naming the classification token.
  ACTION = "action"
  # Response field naming an error message when the request could not be completed.
  ERROR = "error"
  # Response field naming the classified plan-item list.
  PLAN = "plan"
  # Action token for a newly landed file.
  ADDED = "added"
  # Action token for a changed file.
  UPDATED = "updated"
  # Response field naming the clone's resolved commit SHA on a successful sync.
  FETCHED_SHA = "fetched_sha"


# ----------------------------------------------------------------------------------------
class _SkipKey:
  """
  Field names of a skip-list entry as this module renders and re-parses it — a superset of
  `_PlanKey`'s wire shape, since `remote-mirror`'s own skip reason plus this module's own
  content hash both fold into the same dict.

  Attributes:
    REASON: Field naming why the file was skipped (`remote-mirror`'s own tokens, plus
      `SKIP_REASON_IGNORED`).
    SIZE: Field naming the skipped file's byte size, when known.
    HASH: Field naming the skipped file's own content hash.
  """

  # Field naming why the file was skipped (`remote-mirror`'s own tokens, plus `SKIP_REASON_IGNORED`).
  REASON = "reason"
  # Field naming the skipped file's byte size, when known.
  SIZE = "size"
  # Field naming the skipped file's own content hash.
  HASH = "hash"


# Text encoding used to hash the aggregate state signature.
_ENCODING = "utf-8"

# How a subprocess's undecodable output bytes are read: replaced, so odd output never raises.
_DECODE_ERRORS = "replace"

# A NUL byte marks a file as binary; only a file without one has its line endings read as LF.
_NUL = b"\x00"
_CRLF_BYTES = b"\r\n"
_LF_BYTES = b"\n"


# ----------------------------------------------------------------------------------------
class GlobMatcher:
  """
  Shell-style glob matcher with path-aware separator semantics, mirroring the semantics of
  `lazycortex-core`'s own `remote_mirror.GlobMatcher` (`dev.plugin-boundaries.md` § 2a forbids
  importing it directly — this is an independent, equivalent implementation, not a copy of
  runtime state).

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


# the lockit key of the one-liner rendered under each generated section heading, by heading —
# the bot note documents itself so the operator never has to guess what a section means
_EXPLAINER_KEYS: dict[str, str] = {
    _K.ACTIONS_H1: "upstream-explainer.actions",
    _K.SKIPPED_CURRENT_H1: "upstream-explainer.not-mirrored-current",
    _K.SKIPPED_PROCESSED_H1: "upstream-explainer.not-mirrored-processed",
    _K.HISTORY_H1: "upstream-explainer.history",
    _K.SOURCE_NOTE_H1: "upstream-explainer.fetch-status",
    _K.SOURCE_INVALID_H1: "upstream-explainer.invalid-names",
    _K.SOURCE_UNITS_H1: "upstream-explainer.units",
}


def _with_explainer(section: str, lang: str) -> str:
  """
  Insert the section's comment explainer line right under its heading.

  Idempotent: an explainer already present under the heading (any language or form, from a prior
  render) is replaced rather than stacked.

  Args:
    section: A rendered section — heading line plus body.
    lang: The vault's authoring language; falls back to English per line.

  Returns:
    The section with exactly one explainer line under the heading, or unchanged when no
    explainer is defined for its heading.
  """
  return note_explainers.with_explainer(section, lang, _EXPLAINER_KEYS)


def _load_upstream_config(repo: Path) -> dict:
  """
  Read the `spec.upstream` settings sub-section.

  Args:
    repo: Repository root holding `.claude/lazy.settings.json`.

  Returns:
    Parsed `upstream` sub-section, or `{}` when it is absent or malformed, or when the settings file cannot be read,
    is not UTF-8 text, is not valid JSON or is not a JSON object.
  """
  path = repo / _SETTINGS_REL

  # guard: no settings file at all — nothing configured
  if not path.is_file():
    return {}

  # guard: settings that cannot be read or do not parse are treated the same as absent ones — every caller
  # already falls back to an empty section; `ValueError` covers a JSON syntax error, bytes that are not UTF-8 text
  # and JSON that is not an object
  try:
    spec = spec_paths.read_settings(path).get(_K.SPEC_SECTION)
  except (OSError, ValueError):
    return {}

  # guard: a missing or malformed spec section — nothing configured
  if not isinstance(spec, dict):
    return {}

  # the upstream sub-section, or nothing when it is absent or not a mapping
  upstream = spec.get(_K.UPSTREAM_SECTION)
  return upstream if isinstance(upstream, dict) else {}


def _source_keys(cfg: dict) -> list[str]:
  """
  List configured `<repo-key>` entries, in deterministic order.

  Args:
    cfg: Parsed `spec.upstream` section.

  Returns:
    Sorted repo-key names, skipping the reserved limit keys.
  """
  return sorted(k for k, v in cfg.items() if k not in _K.RESERVED_KEYS and isinstance(v, dict))


def _call_remote_mirror(repo: Path, payload: dict) -> dict:
  """
  Invoke `lazycortex-core remote-mirror` with a JSON request on stdin.

  Args:
    repo: Repository root passed to the CLI as `$LAZY_REPO_ROOT`.
    payload: Request body per the `remote-mirror` CLI contract (`url`, `branch?`, `cache_dir`,
      `include[]`, `exclude[]`, `max_bytes?`, `dest`, `mode`).

  Returns:
    Parsed JSON response — `{fetched_sha, plan, applied}` on success, `{error}` on a fetch
    failure the primitive itself reported in-band.

  Raises:
    RuntimeError: The CLI process itself could not be resolved or crashed outside its own
      documented `{"error": ...}` contract, or its answer is valid JSON but not an object.
  """
  cli = spec_paths.resolve_core_cli(repo)
  env = os.environ.copy()
  env[_K.REPO_ROOT_ENV] = str(repo)
  proc = subprocess.run(
      [sys.executable, str(cli), _K.REMOTE_MIRROR_VERB],
      input = json.dumps(payload), capture_output = True, text = True, env = env, check = False, encoding = "utf-8",
      errors = _DECODE_ERRORS,
  )

  # guard: the CLI's own contract is "0 on success, 1 on any failure — always valid JSON on
  # stdout" (remote_mirror.py `main`); a non-JSON stdout means the process itself crashed
  try:
    answer = json.loads(proc.stdout)
  except json.JSONDecodeError as error:
    raise RuntimeError(
        f"remote-mirror crashed: exit={proc.returncode} stdout={proc.stdout!r} "
        f"stderr={proc.stderr!r}"
    ) from error

  # guard: valid JSON that is no object is the same broken contract as no JSON at all
  if not isinstance(answer, dict):
    raise RuntimeError(f"remote-mirror answered no JSON object: exit={proc.returncode} stdout={proc.stdout!r}")
  return answer


def _has_source_content_changed(repo: Path, source_dir: Path) -> bool:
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
      [_K.GIT, "-C", str(repo), "status", "--porcelain", "-z", "--", str(source_dir)],
      check = False, capture_output = True,
  )
  return bool(status.stdout.strip())


def _clone_dir(repo: Path, repo_key: str) -> Path:
  """
  Resolve one source's gitignored working-clone directory.

  Args:
    repo: The project's settings root, inside the checkout whose root keeps the clone.
    repo_key: The configured source's key.

  Returns:
    `.runtime/lazy-specs/upstreams/<repo-key>` under the root of the checkout `repo` sits in.
  """
  # runtime state belongs to the checkout, never to a nested project inside it
  return spec_locator.query_repo_root(repo) / _K.RUNTIME_CLONE_ROOT / repo_key


def _has_clone_origin_mismatch(clone_dir: Path, url: str) -> bool:
  """
  Check an existing clone's `origin` remote against the configured URL.

  Per `lazy-spec.config-protocol.md` Part 4, a mismatch is a fetch error for that source — the clone
  is never re-pointed or deleted automatically.

  Args:
    clone_dir: The source's working-clone directory.
    url: The currently configured `url` for that source.

  Returns:
    `True` when the clone exists and its `origin` differs from `url`; `False` when the clone is
    absent (nothing to compare yet) or already matches.
  """
  # guard: no clone yet — nothing to mismatch against, `remote-mirror` will clone fresh
  if not (clone_dir / _K.GIT_DIR).is_dir():
    return False
  proc = subprocess.run(
      [_K.GIT, "remote", "get-url", "origin"], cwd = str(clone_dir),
      capture_output = True, text = True, check = False, encoding = "utf-8", errors = _DECODE_ERRORS,
  )
  return proc.returncode == 0 and proc.stdout.strip() != url


def _mount_source_paths(cfg: dict) -> dict[str, str]:
  """
  Map every configured mount name to its `source_path`.

  Args:
    cfg: One source's config record.

  Returns:
    `{mount_name: source_path}`.
  """
  mounts = cfg.get(_K.MOUNTS) or {}
  return { name: rec.get(_K.SOURCE_PATH, "") for name, rec in mounts.items() if isinstance(rec, dict) }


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


def _is_unit_in_globs(unit_path: str, units: list[str], exclude: list[str]) -> bool:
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
  Test one candidate unit path for vault-unsafe characters (§ 3), independent of any other
  unit's own name.

  Args:
    unit_path: Candidate unit path, relative to the mount's `source_path`.

  Returns:
    A human-readable refusal reason, or `None` when every segment is vault-safe.
  """

  # Domain(spec.upstream):
  # # Vault-unsafe upstream names are refused, never renamed
  # An upstream directory whose name would break the vault's own markdown syntax — carrying a
  # tag marker, a wikilink bracket, a table pipe, or a frontmatter-breaking colon — is refused
  # outright rather than landed under an escaped or sanitised spelling. The unit simply never
  # materializes; inventing a substitute name the upstream source never had would only stop
  # matching the source the next time it is fetched.

  for segment in unit_path.split("/"):
    bad = next((ch for ch in _K.UNSAFE_NAME_CHARS if ch in segment), None)

    # the first offending character is the reason reported; one reason is enough
    if bad is not None:
      return _K.UNSAFE_CHAR_REASON.format(char = bad, segment = segment)
  return None


def _filter_invalid_units(
    candidates: set[str], existing: set[str],
) -> tuple[set[str], list[tuple[str, str]]]:
  """
  Split a mount's freshly-matched candidate unit paths into vault-safe and refused (§ 3).

  A candidate whose name collides only in case with an already-landed unit path in `existing` is
  refused, never accepted in place of the landed spelling.

  Args:
    candidates: Unit paths this tick's source tree matched (`_match_unit_dirs`'s output).
    existing: Unit paths already materialized in the vault for this mount — their names are
      never re-validated (already accepted on a prior tick); they only seed the case-collision
      check so a fresh candidate cannot silently overwrite one of them. A candidate that IS one
      of these (the ordinary idle-tick re-match of an already-landed unit) is never its own
      collision — only a DIFFERENT spelling colliding in case counts.

  Returns:
    `(accepted, refused)` — the vault-safe subset of `candidates`, and `(unit_path, reason)`
    pairs for every refused one, source-order-independent (sorted by `unit_path`).
  """

  # Domain(spec.upstream):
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
      reason = _K.CASE_DUPLICATE_REASON
    if reason is not None:
      refused.append((unit_path, reason))
      continue
    accepted.add(unit_path)
    taken.setdefault(casefolded, unit_path)
  return accepted, refused


def _vault_existing_units(repo: Path, repo_key: str, mount: str) -> set[str]:
  """
  Enumerate unit directories already present in the vault for one mount, from a prior tick.

  Args:
    repo: Repository root.
    repo_key: The source's key.
    mount: The mount name.

  Returns:
    Set of unit-path strings whose folder-note already exists under
    `upstream/<repo-key>/<mount>/`.
  """
  base = repo / _K.UPSTREAM_ROOT / repo_key / mount

  # guard: nothing landed under this mount yet
  if not base.is_dir():
    return set()
  found: set[str] = set()
  for dirpath, _dirs, files in os.walk(str(base)):
    unit_dir = Path(dirpath)
    for fname in files:
      if fname == f"{unit_dir.name}{_K.MD_SUFFIX}":
        found.add(unit_dir.relative_to(base).as_posix())
  return found


def _plan_all_sources(repo: Path, cfg: dict) -> dict[str, tuple[list[str], str | None]]:
  """
  Plan every configured source's file tree exactly once for this tick.

  Args:
    repo: Repository root.
    cfg: Parsed `spec.upstream` section.

  Returns:
    `{repo_key: (tree_paths, error)}`, one entry per configured source; a source whose planning raised carries
    that failure as its `error`, marked as raised and so distinct from a reported fetch failure.
  """
  out: dict[str, tuple[list[str], str | None]] = {}
  for repo_key in _source_keys(cfg):
    source_cfg = cfg[repo_key]
    # one source that cannot be planned becomes that source's own error, like a failed fetch,
    # so the sources after it are still planned
    try:
      out[repo_key] = _plan_source_tree(repo, repo_key, source_cfg, _mount_source_paths(source_cfg))
    # waiver: the per-source boundary catches every failure type on purpose — the planner reaches
    # a sibling CLI and the mirror, and none of their faults may stop the other sources
    except Exception as error:  # pylint: disable=broad-exception-caught
      out[repo_key] = ( [], f"{_PLAN_RAISED_PREFIX}{type(error).__name__}: {error}" )
  return out


def _ordered_units(
    repo: Path, cfg: dict, tree_by_source: dict[str, tuple[list[str], str | None]],
) -> tuple[list[tuple[str, str, str]], set[tuple[str, str]], dict[str, list[tuple[str, str, str]]]]:
  """
  Build the deterministic, tick-stable list of every unit to consider, per `lazy-spec.config-protocol`
  Part 5 — the union of the source tree's config-matched directories and whatever unit
  directories already exist in the vault.

  Args:
    repo: Repository root.
    cfg: Parsed `spec.upstream` section.
    tree_by_source: This tick's already-planned `{repo_key: (tree_paths, error)}`, from
      `_plan_all_sources` — never re-fetched here.

  Returns:
    `(ordered, refused_mounts, invalid_names)` — sorted `(repo_key, mount, unit_path)` tuples;
    the set of `(repo_key, mount)` pairs whose `units` overlap this tick (§ 8: a refused mount is
    refused whole — a refused mount's own units still enumerate from whatever already exists in the
    vault, but every one of them reports `UpstreamStatus.EXCLUDED` this tick — `_advance_unit`
    reads `refused_mounts`, not a tree-derived match set, see `_is_unit_in_globs`); and
    `{repo_key: [(mount, unit_path, reason), ...]}` for every freshly-matched candidate this
    tick refused for a vault-unsafe name (§ 3) — never enumerated into `ordered` at all.
  """
  out: list[tuple[str, str, str]] = []
  refused_mounts: set[tuple[str, str]] = set()
  invalid_names: dict[str, list[tuple[str, str, str]]] = {}
  for repo_key in _source_keys(cfg):
    source_cfg = cfg[repo_key]
    mounts = _mount_source_paths(source_cfg)
    tree_paths, error = tree_by_source.get(repo_key, ([], "not planned"))
    for mount, source_path in mounts.items():
      rec = (source_cfg.get(_K.MOUNTS) or {}).get(mount) or {}
      units_cfg = list(rec.get(_K.UNITS) or [])
      exclude_cfg = list(rec.get(_K.EXCLUDE) or [])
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
      existing = _vault_existing_units(repo, repo_key, mount)
      matched, refused = _filter_invalid_units(matched, existing)
      if refused:
        invalid_names.setdefault(repo_key, []).extend(
            (mount, unit_path, reason) for unit_path, reason in refused
        )

      # the tick visits every matched unit together with every unit the vault already holds
      for unit_path in sorted(matched | existing):
        out.append((repo_key, mount, unit_path))
  return sorted(out), refused_mounts, invalid_names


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
  url = source_cfg.get(_K.URL)

  # guard: malformed source record — nothing to fetch
  if not url:
    return [], "missing 'url'"
  clone_dir = _clone_dir(repo, repo_key)

  # guard: an existing clone points at a different remote — never silently re-fetch the wrong repo
  if _has_clone_origin_mismatch(clone_dir, url):
    return [], f"clone origin mismatch for '{repo_key}': configured url is '{url}'"
  include = [f"{sp}/**" if sp and sp != "." else "**" for sp in mounts.values()]
  result = _call_remote_mirror(repo, {
      _K.URL: url, _K.BRANCH: source_cfg.get(_K.BRANCH), _K.CACHE_DIR: str(clone_dir),
      _K.INCLUDE: include, _K.DEST: str(clone_dir / _PLAN_DEST_SEGMENT),
      _K.MODE: _K.MODE_PLAN,
  })

  # guard: `remote-mirror` reported an in-band fetch failure — isolate this source, not the tick
  if _PlanKey.ERROR in result:
    return [], str(result[_PlanKey.ERROR])
  return [item[_PlanKey.PATH] for item in result.get(_PlanKey.PLAN, [])], None


def _unit_dir(repo: Path, repo_key: str, mount: str, unit_path: str) -> Path:
  """
  Resolve one unit's own directory under the vault.

  Args:
    repo: Repository root.
    repo_key: The source's key.
    mount: The mount name.
    unit_path: Unit path, relative to the mount's `source_path`.

  Returns:
    `<repo>/upstream/<repo-key>/<mount>/<unit_path>`.
  """
  return repo / _K.UPSTREAM_ROOT / repo_key / mount / unit_path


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

  # Domain(spec.upstream):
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


def _tree_signature(base: Path) -> dict[str, str]:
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
      [_K.GIT, "check-ignore", "-z", "--stdin"], cwd = str(repo),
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
    participates in drift detection, § 3), for the caller to fold into the unit's current
    skipped-file list alongside `remote-mirror`'s own skips.
  """
  landed = [item for item in plan if item.get(_PlanKey.ACTION) in (_PlanKey.ADDED, _PlanKey.UPDATED)]
  rel_paths = [str((source_dir / item[_PlanKey.PATH]).relative_to(repo)) for item in landed]
  ignored = _git_ignored(repo, rel_paths)
  kept: list[dict] = []
  skipped: list[dict] = []
  for item in plan:
    file_path = source_dir / item[_PlanKey.PATH]
    rel_in_repo = str(file_path.relative_to(repo))
    if rel_in_repo in ignored:
      entry = { _PlanKey.PATH: item[_PlanKey.PATH], _SkipKey.REASON: SKIP_REASON_IGNORED }

      # record the file's own size/hash before deleting it — the bytes are gone after
      if file_path.is_file() and not file_path.is_symlink():
        entry[_SkipKey.SIZE] = file_path.stat().st_size
        entry[_SkipKey.HASH] = _sha256_file(file_path)
      file_path.unlink(missing_ok = True)
      skipped.append(entry)
      continue
    kept.append(item)
  return kept, skipped


def _aggregate_hash(signature: dict[str, str], skipped: list[dict]) -> str:
  """
  Combine a mirrored tree's content signature and its skipped-file list into one state hash.

  Used both to compare `source/` against `processed/` (drift detection — skipped-file hashes
  participate in the comparison exactly like mirrored content, § 3) and to compare the current
  state against a stored postponed hash.

  Args:
    signature: `{relpath: sha256}` of every mirrored file.
    skipped: Skip-list entries, each carrying at least a `path`; a `hash` key (present for
      oversized/binary skips this module hashed itself) folds into the aggregate too.

  Returns:
    Hex sha256 digest over a canonical, sorted rendering of both inputs.
  """
  lines = [f"{k}:{v}" for k, v in sorted(signature.items())]

  # a skip entry's hash is truncated to `_HASH_DISPLAY_LEN` on every round trip through a
  # rendered note (`_render_skipped_section` displays only that many characters, and
  # `_extract_section` can only ever recover what was displayed) — truncating here too keeps a
  # freshly-synced full hash and a round-tripped one comparable at the same precision, so an
  # accepted unit whose only change was a skipped file never spuriously re-drifts
  lines += sorted(
      f"skip:{item.get(_PlanKey.PATH)}:{item.get(_SkipKey.HASH, '')[:_HASH_DISPLAY_LEN]}"
      for item in skipped
  )
  return hashlib.sha256("\n".join(lines).encode(_ENCODING)).hexdigest()


def _forge_blob_url(url: str, revision: str, path: str) -> str | None:
  """
  Best-effort web-viewer link for one file at one revision of a mirrored source.

  Args:
    url: The source's configured git URL (SSH or HTTPS form).
    revision: Commit SHA the link should pin to.
    path: File path relative to the repo root.

  Returns:
    An HTTPS blob-view URL, or `None` when the host isn't recognised.
  """
  # limit: an unlisted forge host gets no link, a per-source `forge` field in the mirror source config

  # normalise `git@host:owner/repo.git` to `host/owner/repo`
  ssh_match = re.match(r"^git@([^:]+):(.+?)(?:\.git)?$", url)
  if ssh_match:
    host, owner_repo = ssh_match.group(1), ssh_match.group(2)
  else:
    https_match = re.match(r"^https?://([^/]+)/(.+?)(?:\.git)?$", url)

    # guard: neither SSH nor HTTPS shape recognised
    if not https_match:
      return None
    host, owner_repo = https_match.group(1), https_match.group(2)
  if host in _KNOWN_FORGE_HOSTS:
    return f"https://{host}/{owner_repo}/{_KNOWN_FORGE_HOSTS[host]}/{revision}/{path}"
  if host == _GITLAB_COM or host.startswith(_GITLAB_SUBDOMAIN_PREFIX):
    return f"https://{host}/{owner_repo}/-/blob/{revision}/{path}"
  return None


def _render_skipped_section(heading: str, items: list[dict], url: str, revision: str) -> str:
  """
  Render one skipped-file list section of a unit note.

  Args:
    heading: The section's H1 heading text.
    items: Skip entries, each carrying `path`, `reason`, and optionally `size` / `hash`.
    url: The source's configured git URL, for forge-link building.
    revision: Source commit SHA the entries were observed at.

  Returns:
    The heading plus one bullet per entry, or a `_(none)_` placeholder when `items` is empty.
  """
  # guard: nothing skipped this state — placeholder line, not an empty section
  if not items:
    return f"{heading}\n{_K.NONE_MARKER}\n"
  lines = [heading]
  for item in items:
    # the entry's recorded facts; size and hash are optional and absent on some skip reasons
    path = item.get(_PlanKey.PATH, "")
    reason = item.get(_SkipKey.REASON, "")
    size = item.get(_SkipKey.SIZE)
    digest = item.get(_SkipKey.HASH)

    # the bullet reads path, size when known, then the reason
    bits = [f"`{path}`"]
    if size is not None:
      bits.append(f"{size} bytes")
    bits.append(reason)

    # a hashed entry also shows its short digest and, when the forge is known, a source link
    if digest:
      bits.append(f"sha256:`{digest[:_HASH_DISPLAY_LEN]}`")
    link = _forge_blob_url(url, revision, path) if digest else None
    if link:
      bits.append(f"[source]({link})")
    lines.append("- " + " — ".join(bits))
  return "\n".join(lines) + "\n"


def _label_for_content_status(content_status: str) -> str | None:
  """
  Map an actionable content status to its `# Actions` checkbox label.

  Args:
    content_status: `UpstreamStatus.NEW` or `UpstreamStatus.DRIFTED` — the status a postponed
      unit would carry were it not shadowed by its postpone toggle.

  Returns:
    The matching `UpstreamAction` label, or `None` when `content_status` carries no checkbox.
  """
  return {
      UpstreamStatus.NEW: UpstreamAction.TAKE_INTO_WORK,
      UpstreamStatus.DRIFTED: UpstreamAction.PROCESS_UPDATE,
  }.get(content_status)


def _render_actions(status: str, *, gated: bool = False, resume_label: str | None = None) -> str:
  """
  Render a unit note's `# Actions` section body for one computed status.

  `UpstreamStatus.NEW` and `UpstreamStatus.DRIFTED` carry the primary operator checkbox plus a
  `POSTPONE` checkbox alongside it, rendered as siblings; a `UpstreamStatus.POSTPONED` unit
  carries its resume checkbox (when `resume_label` is given) plus the `POSTPONE` box rendered
  TICKED — the postpone is a toggle (§ 7): the operator unticks it to release the unit without
  a request, or ticks the resume box, which takes the unit into work and cancels the postpone
  in the same tick. Every other status renders an inert one-line note
  (`docs/tasks/lazycortex-specs.upstream.md`, the merge-decision status wording). A gated unit —
  one whose canon note is an unreleased status note — never carries a checkbox regardless of status.

  Args:
    status: The unit's current `UpstreamStatus` value.
    gated: Whether the unit's own canon note (mirrored into `source/`) is an unreleased status note.
    resume_label: The `UpstreamAction` label a postponed unit's own content status would carry,
      rendered as its checkbox; ignored for any status other than `UpstreamStatus.POSTPONED`.

  Returns:
    The `# Actions` heading plus body.
  """
  # a released-gated unit gets no checkbox at all, whatever its status
  if gated:
    return f"{_K.ACTIONS_H1}\n_(no action needed — upstream asset not released yet)_\n"

  # a new or drifted unit offers its primary action with a postpone box beside it
  label = _label_for_content_status(status)
  if label:
    return f"{_K.ACTIONS_H1}\n- [ ] {label}\n- [ ] {UpstreamAction.POSTPONE}\n"

  # a postponed unit with actionable content offers its resume box and shows the postpone ticked,
  # so unticking it releases the unit
  if status == UpstreamStatus.POSTPONED and resume_label:
    return (
        f"{_K.ACTIONS_H1}\n- [ ] {resume_label}\n- [x] {UpstreamAction.POSTPONE}\n"
        "_(postponed by operator — untick Postpone to release without a request; ticking the "
        "box above takes the unit into work and cancels the postpone)_\n"
    )

  # every other status renders an inert note naming why nothing is to be done
  notes = {
      UpstreamStatus.IN_REVIEW: "request in review",
      UpstreamStatus.POSTPONED: "postponed by operator",
      UpstreamStatus.PROCESSED: "up to date",
      UpstreamStatus.ORPHANED: "directory removed from source",
      UpstreamStatus.INVALID: "no markdown files in this directory",
      UpstreamStatus.EXCLUDED: "excluded from mount configuration",
  }
  return f"{_K.ACTIONS_H1}\n_(no action needed — {notes.get(status, status)})_\n"


def _extract_section(body: str, heading: str) -> list[dict]:
  """
  Parse a previously-rendered skipped-file section back into structured entries.

  Only understands this module's own `_render_skipped_section` output — good enough to compare
  the current skip-list against the last-processed one for drift detection.

  Args:
    body: A unit note's full body text.
    heading: The H1 heading naming the section to extract (e.g. `_K.SKIPPED_PROCESSED_H1`).

  Returns:
    List of `{path, hash}` dicts recovered from the section's bullet lines; empty when the
    heading is absent or the section carries only the `_(none)_` placeholder.
  """
  # a note written before the heading rename still carries the legacy heading — read it once;
  # the next render rewrites the note under the new name
  if heading not in body:
    legacy = {
        _K.SKIPPED_CURRENT_H1: _K.LEGACY_SKIPPED_CURRENT_H1,
        _K.SKIPPED_PROCESSED_H1: _K.LEGACY_SKIPPED_PROCESSED_H1,
    }.get(heading)

    # guard: section not present under either name (first-ever write)
    if not legacy or legacy not in body:
      return []
    heading = legacy
  after = body.split(heading, 1)[1]
  section = after.split("\n#", 1)[0]
  out: list[dict] = []
  for line in section.splitlines():
    # only bullet lines carry an entry
    if not line.startswith("- `"):
      continue
    path_match = re.match(r"^- `([^`]+)`", line)
    hash_match = re.search(r"sha256:`([0-9a-f]+)`", line)
    if path_match:
      out.append({
          _PlanKey.PATH: path_match.group(1),
          _SkipKey.HASH: hash_match.group(1) if hash_match else "",
      })
  return out


def _resolve_upstream_icon(status: str) -> tuple[str, str]:
  """
  Resolve the icon and colour a unit note of one upstream status carries.

  Reads the plugin's shipped iconize registry and walks, highest priority first, the matchers a
  unit note of that status satisfies, so the rendered note is born fully painted and no later
  repaint has to rewrite it inside the write-to-commit window. A matcher that borrows the note's
  own icon names none: it lends its colour, and the icon comes from the next matcher that names
  one.

  Args:
    status: The unit's current `UpstreamStatus` value.

  Returns:
    Two-tuple of icon name and colour; either is empty when no satisfied matcher supplies it (the
    note then carries no key for it, exactly as an unregistered status always did).
  """
  registry = Path(__file__).resolve().parent.parent / _K.REFERENCES_DIR / _K.ICON_REGISTRY_FILE

  # guard: a checkout without the shipped registry renders unpainted rather than failing the tick
  if not registry.is_file():
    return "", ""
  note_fm = { f"frontmatter.{UpstreamKey.STATUS}": status, f"frontmatter.{_K.ROLE_KEY}": UpstreamRole.UNIT }
  matchers = [
      entry for entry in json.loads(registry.read_text(encoding = "utf-8")).get(_K.ICON_MATCHERS, [])
      if all(note_fm.get(key) == value for key, value in entry.get(_K.ICON_WHEN, {}).items())
  ]
  icon = color = ""

  # highest priority first, as the engine walks: the first colour wins, and the first icon that
  # is a real name — a borrow token names no icon, so the walk carries on past it
  for entry in sorted(matchers, key = lambda entry: int(entry.get(_K.ICON_PRIORITY, 0)), reverse = True):
    resolve = entry.get(_K.ICON_RESOLVE, {})
    color = color or resolve.get(_K.ICON_COLOR, "")
    name = resolve.get(_K.ICON_NAME, "")
    if not icon and name and _K.ICON_BORROW_MARK not in name:
      icon = name
  return icon, color


def _render_note(
    *, unit_path: str, status: str, revision: str, url: str,
    skipped_current: list[dict], skipped_processed: list[dict], history_body: str,
    gated: bool = False, postponed_hash: str | None = None, resume_label: str | None = None,
    request_wikilink: str | None = None, lang: str = LangId.EN,
) -> str:
  """
  Render one unit's full folder-note text.

  Args:
    unit_path: The unit's own path, relative to its mount's `source_path`.
    status: The unit's current `UpstreamStatus` value.
    revision: Source commit SHA the unit's `source/` was last synced from.
    url: The owning source's configured git URL.
    skipped_current: Current-state skip entries.
    skipped_processed: Last-processed-state skip entries (empty until the accept step first
      writes one).
    history_body: The complete `# History` section text to render, already carrying any newly
      appended entry; empty renders the empty-state placeholder.
    gated: Whether the unit's own canon note is an unreleased status note — suppresses the
      operator checkbox regardless of `status`.
    postponed_hash: The stored postponed-state hash, carried through frontmatter only while
      `status` is `UpstreamStatus.POSTPONED`.
    resume_label: The `UpstreamAction` label a postponed unit's own content status would carry,
      threaded through to `_render_actions`; ignored for any status other than
      `UpstreamStatus.POSTPONED`.
    request_wikilink: The active request's wikilink target, carried through frontmatter only
      while `status` is `UpstreamStatus.IN_REVIEW`.
    lang: The vault's authoring language, selecting each section's explainer line.

  Returns:
    Full note text: frontmatter, title, `# Actions`, both not-mirrored sections, `# History` —
    every generated section carrying its italic explainer line under the heading.
  """
  title = unit_path.rsplit("/", 1)[-1]

  # both extra frontmatter lines are status-scoped: the postponed hash only survives while
  # postponed, the request link only while in-review — every other status carries neither
  postponed_line = (
      f"{UpstreamKey.POSTPONED_HASH}: {postponed_hash}\n"
      if status == UpstreamStatus.POSTPONED and postponed_hash else ""
  )
  request_line = (
      f"{UpstreamKey.REQUEST}: {spec_frontmatter.yaml_scalar(f'[[{request_wikilink}]]')}\n"
      if status == UpstreamStatus.IN_REVIEW and request_wikilink else ""
  )

  # the status paint is rendered in, not repainted after — the note leaves this function fully
  # final, so the commit step never has to rewrite it between write and stage
  icon, color = _resolve_upstream_icon(status)
  icon_lines = (f"{_K.ICONIZE_ICON}: {icon}\n" if icon else "") + (
      f"{_K.ICONIZE_COLOR}: \"{color}\"\n" if color else "")

  # assemble the fixed-order frontmatter block, with the two status-scoped lines spliced in
  frontmatter = (
      "---\n"
      f"{UpstreamKey.STATUS}: {status}\n"
      f"{UpstreamKey.REVISION}: {revision}\n"
      f"{postponed_line}"
      f"{request_line}"
      "tags:\n"
      f"  - upstream/{status}\n"
      f"spec_role: {UpstreamRole.UNIT}\n"
      f"{icon_lines}"
      "---\n"
  )

  # the body's fixed section order — title, actions, both not-mirrored lists, history; every
  # generated section gets its self-documenting explainer line spliced under the heading
  sections = [
      f"# {title} — upstream unit\n",
      _with_explainer(_render_actions(status, gated = gated, resume_label = resume_label), lang),
      _with_explainer(_render_skipped_section(_K.SKIPPED_CURRENT_H1, skipped_current, url, revision), lang),
      _with_explainer(_render_skipped_section(_K.SKIPPED_PROCESSED_H1, skipped_processed, url, revision), lang),
      _with_explainer(history_body or f"{_K.HISTORY_H1}\n{_K.NONE_MARKER}\n", lang),
  ]
  return frontmatter + "\n" + "\n".join(sections)


def _read_note(path: Path) -> tuple[dict, str]:
  """
  Read a unit note's frontmatter and body.

  Args:
    path: The note's path.

  Returns:
    `(frontmatter, body)`; `({}, "")` when the file doesn't exist yet.
  """
  # guard: first-ever tick for this unit — nothing to read
  if not path.is_file():
    return {}, ""
  text = spec_paths.read_text(path)
  fm, end = flip_gate.parse_frontmatter(text)
  return fm, text[end:]


def _is_release_gated(source_dir: Path, unit_title: str) -> bool:
  """
  Check whether a unit's own canon note, mirrored verbatim into `source/`, is an unreleased status note.

  A root folder-note under `source/`, same-named as the unit itself, that is an asset status note
  (`spec_role: status`) and does not carry `spec_released: true` gates the unit: the upstream asset
  is not ready for a downstream consumer such as this repo. No note, an unparseable note, or a note that is not
  a status note is the ungated (normal) case.

  Args:
    source_dir: The unit's synced `source/` directory.
    unit_title: The unit's own directory basename (the canon note's expected filename stem).

  Returns:
    `True` only when the canon note exists, is a status note, and its `spec_released` is not true.
  """
  canon = source_dir / f"{unit_title}{_K.MD_SUFFIX}"

  # guard: no root note mirrored for this unit — ungated
  if not canon.is_file():
    return False

  # the canon note's frontmatter carries both its role and its readiness flag
  fm, _end = flip_gate.parse_frontmatter(canon.read_text(encoding = "utf-8"))

  # guard: a note that is not an asset status note carries no readiness flag — ungated
  if fm.get(SpecKey.ROLE, "").strip() != SpecValue.ROLE_STATUS:
    return False

  # an asset status note is ready only once it is published
  return not flip_gate.is_true(fm, Gate.RELEASED)


def _flatten_synced_tree(source_dir: Path, include_root: str) -> None:
  """
  Relocate a fresh `remote-mirror` sync's output from its clone-root-relative nesting up to
  `source_dir`'s own root.

  `remote-mirror` always writes a matched file at `dest/<clone-root-relative path>` — there is
  no primitive-side option to strip the `include` glob's own prefix (`dev.plugin-boundaries.md`
  forbids reaching into the primitive to add one). Since `_sync_unit_source` always wipes
  `source_dir` before syncing, every file this pass wrote lives under
  `source_dir/<include_root>/...`; this call moves each one up to `source_dir/...` and removes
  the now-empty nesting, so `source/` mirrors the unit's own root the way § 2 describes it
  (the unit's own flat mirror of its text files) — flat at the unit's own directory, not the
  clone's.

  Args:
    source_dir: The unit's `source/` directory, freshly synced by `remote-mirror`.
    include_root: The clone-root-relative path this sync's `include` glob was rooted at.
  """
  nested_root = source_dir
  for segment in include_root.split("/"):
    nested_root = nested_root / segment

  # guard: nothing matched this sync (an empty unit, or every file skipped) — nothing to move
  if not nested_root.is_dir():
    return
  for dirpath, _dirs, files in os.walk(str(nested_root)):
    for fname in files:
      src = Path(dirpath) / fname
      dst = source_dir / src.relative_to(nested_root)
      dst.parent.mkdir(parents = True, exist_ok = True)
      src.replace(dst)

  # Decision: remove the exact nested chain walked above (now emptied of files), not a
  # first-segment guess — a unit whose own real content starts with the same top segment name
  # as include_root would otherwise have that real subtree deleted alongside the relic nesting.

  # remove the now-empty relic nesting
  shutil.rmtree(nested_root)

  # prune the now-emptied ancestor chain up to source_dir's own root
  ancestor = nested_root.parent
  while ancestor != source_dir:
    try:
      ancestor.rmdir()
    except OSError:
      # still holds real content (e.g. a name-collision sibling) — stop pruning upward
      break
    ancestor = ancestor.parent


def _sync_unit_source(
    repo: Path, source_cfg: dict, clone_dir: Path, source_path: str,
    unit_path: str, source_dir: Path, max_bytes: int,
) -> tuple[list[dict], str | None, str | None]:
  """
  Bring one unit's `source/` directory up to date as a flat mirror of its own root, filtered
  against the vault's own ignore rules on top of `remote-mirror`'s own skip classification.

  Args:
    repo: Repository root.
    source_cfg: The owning source's config record.
    clone_dir: The source's shared working-clone directory.
    source_path: The mount's in-repo root.
    unit_path: The unit's own path, relative to `source_path`.
    source_dir: The unit's `source/` directory (sync destination) — wholly wiped and
      rewritten every call, since `source/` is routine-owned only (§ 3) and a full rewrite
      keeps a removed-upstream-file's disappearance from `source/` unconditional rather than
      dependent on reconciling `remote-mirror`'s own dest-state bookkeeping against the
      flattened layout.
    max_bytes: Per-file size ceiling passed to `remote-mirror`.

  Returns:
    `(skip_entries, fetched_sha, error)` — every currently-skipped file (`remote-mirror`'s own
    `too-large`/`binary`/`symlink` reasons plus this module's own `ignored`), path fields
    relative to the unit's own root, each carrying a size/hash where the bytes are still
    readable, and the clone's resolved commit SHA on success (`error` is `None`); `([], None,
    error)` on an in-band fetch failure (`source_dir` is left empty, never partially written).
  """
  include_root = f"{source_path}/{unit_path}" if source_path and source_path != "." else unit_path

  # the routine-owned directory is wiped before every sync so a removed upstream file cannot
  # survive under a stale flattened path `remote-mirror`'s own dest-state tracking never sees
  if source_dir.is_dir():
    shutil.rmtree(source_dir)
  source_dir.mkdir(parents = True)
  result = _call_remote_mirror(repo, {
      _K.URL: source_cfg.get(_K.URL), _K.BRANCH: source_cfg.get(_K.BRANCH),
      _K.CACHE_DIR: str(clone_dir), _K.INCLUDE: [f"{include_root}/**"],
      _K.MAX_BYTES: max_bytes, _K.DEST: str(source_dir), _K.MODE: _K.MODE_SYNC,
      _K.SKIP_FETCH: True,
  })

  # guard: fetch failed — isolated to this unit; source_dir stays empty, never partially written
  if _PlanKey.ERROR in result:
    return [], None, str(result[_PlanKey.ERROR])
  plan = result.get(_PlanKey.PLAN, [])
  _flatten_synced_tree(source_dir, include_root)

  # every downstream path (skip entries, ignore-filter, note rendering) reads unit-relative,
  # not clone-relative — strip the same prefix `_flatten_synced_tree` just relocated away
  clone_prefix = f"{include_root}/"
  flat_plan = [
      { **item, _PlanKey.PATH: item[_PlanKey.PATH][len(clone_prefix):] }
      for item in plan if item[_PlanKey.PATH].startswith(clone_prefix)
  ]
  primitive_skips = [item for item in flat_plan if item.get(_PlanKey.ACTION) == _ACTION_SKIPPED]
  entries: list[dict] = []
  for item in primitive_skips:
    clone_file = clone_dir / include_root / item[_PlanKey.PATH]
    entry = { _PlanKey.PATH: item[_PlanKey.PATH], _SkipKey.REASON: item.get(_SkipKey.REASON, "") }

    # record size/hash from the clone, which still holds the bytes of a too-large/binary skip
    # (never of a symlink)
    if clone_file.is_file() and not clone_file.is_symlink():
      entry[_SkipKey.SIZE] = clone_file.stat().st_size
      entry[_SkipKey.HASH] = _sha256_file(clone_file)
    entries.append(entry)
  _, ignored = _apply_ignore_filter(repo, source_dir, flat_plan)
  entries.extend(ignored)
  return entries, result.get(_PlanKey.FETCHED_SHA), None


def _history_section(body: str) -> str:
  """
  Extract a unit note's existing `# History` section verbatim.

  `# History` is always this module's last-rendered section, so everything from its heading to
  the end of the text is the whole section.

  Args:
    body: A unit note's full body text (frontmatter stripped).

  Returns:
    The `# History` heading plus its body, or `""` when the note has none yet.
  """
  # guard: no note yet, or a note predating this section
  if _K.HISTORY_H1 not in body:
    return ""
  return body[body.index(_K.HISTORY_H1):]


def _journal_history(repo: Path, existing_body: str, tail: str) -> str:
  """
  Return the note's `# History` section with one new upstream-tick line appended.

  The line lands under today's day group in the shared journal layout, and a section holding only
  the empty-state placeholder counts as having no history, so the first real entry replaces it.

  Args:
    repo: Repository root.
    existing_body: The unit note's body text as it stood before this tick.
    tail: The outcome's one-line message, without date or author.

  Returns:
    The full `# History` section text, new line included.

  Raises:
    RuntimeError: If the core verb refuses the append or cannot be resolved.
  """
  # the section as it stands; one holding only the empty-state placeholder carries no history yet
  section = _history_section(existing_body)
  entries = [
      line for line in spec_frontmatter.split_lines(section)[1:]
      if line.strip() and not note_explainers.EXPLAINER_LINE_RE.match(line)
  ]
  if entries == [ _K.NONE_MARKER ]:
    section = ""

  # the shared journal writer places the line under today's day group
  return history_journal.append(section, tail, flip_gate.effective_today(None), repo = repo)


def _wikilink_target(raw: str) -> str:
  """
  Strip a frontmatter-scalar `[[path]]` wikilink down to its bare target.

  Mirrors the bracket-stripping `coordinator_dispatch.py`'s own wikilink readers apply to a
  frontmatter-list member, applied here to the single-scalar `spec_upstream_request` value.

  Args:
    raw: The raw frontmatter scalar, e.g. `[[requests/foo]]`.

  Returns:
    The bare target path, e.g. `requests/foo`.
  """
  return raw.strip().strip('"').strip("'").split("|")[0].strip("[]")


def _read_request_frontmatter(repo: Path, wikilink: str) -> dict | None:
  """
  Read one request file's frontmatter from its wikilink target.

  Args:
    repo: Repository root the wikilink is relative to.
    wikilink: The request file's repo-relative wikilink target (`.md` suffix dropped).

  Returns:
    The parsed frontmatter dict, or `None` when the target no longer resolves to a file — a
    dangling mutex Phase A leaves for the doctor rather than guessing at (§ 8).
  """
  path = repo / f"{wikilink}{_K.MD_SUFFIX}"

  # guard: the request was deleted by hand — nothing to read
  if not path.is_file():
    return None
  fm, _end = flip_gate.parse_frontmatter(path.read_text(encoding = "utf-8"))
  return fm


def _is_action_ticked(body: str, label: str) -> bool:
  """
  Check whether a unit note's `# Actions` section carries `label`'s checkbox ticked.

  Reads `body` as it stood before this tick's own rewrite — the operator's own last commit —
  so a tick this same pass is about to re-render never shadows the trigger it is meant to act on.

  Args:
    body: A unit note's full body text (frontmatter stripped), read prior to this tick.
    label: The `UpstreamAction` checkbox label to look for.

  Returns:
    `True` when a ticked `- [x] <label>` line appears under `# Actions`.
  """
  return f"- [x] {label}" in _actions_section(body)


def _has_unticked_action(body: str, label: str) -> bool:
  """
  Check whether a unit note's `# Actions` section carries `label`'s checkbox present but unticked.

  Distinct from a missing box: a postponed note rendered before the postpone toggle existed
  carries no `POSTPONE` line at all, and its absence must not read as an operator cancel.

  Args:
    body: A unit note's full body text (frontmatter stripped), read prior to this tick.
    label: The `UpstreamAction` checkbox label to look for.

  Returns:
    `True` when an unticked `- [ ] <label>` line appears under `# Actions`.
  """
  return f"- [ ] {label}" in _actions_section(body)


def _actions_section(body: str) -> str:
  """
  Extract a unit note's `# Actions` section body, empty when the section is absent.

  Args:
    body: A unit note's full body text (frontmatter stripped).

  Returns:
    The text between the `# Actions` heading and the next H1, or `""` without the heading.
  """
  # guard: no actions section at all yet — nothing to search
  if _K.ACTIONS_H1 not in body:
    return ""
  return body.split(_K.ACTIONS_H1, 1)[1].split("\n#", 1)[0]


def _unit_diff(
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
    names a skipped file whose own recorded hash differs between the two states (§ 3: a
    perceptibly-changed skipped file must not disappear from drift detection).
  """
  # the three-way mirrored-file diff: present only on one side, or present on both with a
  # changed content hash
  cur_sig = _tree_signature(source_dir)
  processed_sig = _tree_signature(processed_dir)
  added = sorted(path for path in cur_sig if path not in processed_sig)
  removed = sorted(path for path in processed_sig if path not in cur_sig)
  modified = sorted(
      path for path, digest in cur_sig.items() if path in processed_sig and processed_sig[path] != digest
  )

  # the skip-list side of the same comparison — a skipped file's own hash stands in for content
  # it was never actually mirrored, so its bucket is "changed", not added/modified/removed
  cur_skip = { item[_PlanKey.PATH]: item.get(_SkipKey.HASH, "") for item in skipped_current }
  processed_skip = { item[_PlanKey.PATH]: item.get(_SkipKey.HASH, "") for item in skipped_processed }
  skip_changed = sorted(
      path for path in cur_skip.keys() | processed_skip.keys() if cur_skip.get(path) != processed_skip.get(path)
  )
  return added, modified, removed, skip_changed


def _render_request_body(
    *, unit_path: str, note_wikilink: str, reason: str, revision: str,
    added: list[str], modified: list[str], removed: list[str], skip_changed: list[str],
) -> str:
  """
  Render a Phase C request's body-only content (§ 9: the body is service-only content).

  Carries only structural facts — the unit's own path, a link back to its note, why the request
  exists, and per-bucket path lists — never file contents or a rendered diff (§ 9: the full
  design and the full diff are never copied into the body). The `## Material` section is the
  deterministic
  hook that closes the writer's context chain: the request travels to the writer whole (the
  review loop's own contract), so a concrete Read instruction with real paths, right in the
  body, replaces the writer having to infer the unit's location from the `- Note:` link plus a
  guess at directory layout.

  Args:
    unit_path: The unit's own directory, repo-relative (`_dispatch_request`'s own
      `str(unit_dir.resolve().relative_to(repo))`) — so `unit_path/source/` and
      `unit_path/processed/` are real Read targets from the repo root.
    note_wikilink: The unit note's own repo-relative wikilink target.
    reason: `UpstreamStatus.NEW` or `UpstreamStatus.DRIFTED` — why this request was opened.
    revision: Source commit SHA the diffed `source/` was synced from.
    added: Sorted paths present only in `source/`.
    modified: Sorted paths present in both with a changed content hash.
    removed: Sorted paths present only in `processed/`.
    skip_changed: Sorted paths whose skip-list hash differs between the two states.

  Returns:
    Naked markdown body text — no frontmatter — for `open_request.py`'s own opt-in transition
    to bring into the review loop.
  """
  def _bullets(paths: list[str]) -> str:
    # guard: nothing in this bucket — the placeholder line, not an empty section
    if not paths:
      return f"{_K.NONE_MARKER}\n"
    return "".join(f"- `{path}`\n" for path in paths)

  # the service-only header line block: what/why/where, no content
  lines = [
      f"{_K.REQUEST_H1}\n",
      f"- Unit: `{unit_path}`\n",
      f"- Note: [[{note_wikilink}]]\n",
      f"- Reason: {reason}\n",
      f"- Revision: {revision}\n",
      "\n## Material\n"
      f"Before writing, Read the unit's material: `{unit_path}/{_K.SOURCE_DIR}/` "
      f"(current upstream state) and `{unit_path}/{_K.PROCESSED_DIR}/` "
      "(last processed snapshot).\n",
      "\n## Added\n", _bullets(added),
      "\n## Modified\n", _bullets(modified),
      "\n## Removed\n", _bullets(removed),
      "\n## Skipped changed\n", _bullets(skip_changed),
  ]

  # a drift request additionally carries a one-line, content-free essence of the change (§ 9)
  if reason == UpstreamStatus.DRIFTED:
    lines.append(
        f"\n## Summary\n{len(added)} added, {len(modified)} modified, "
        f"{len(removed)} removed, {len(skip_changed)} skipped files changed\n",
    )
  return "".join(lines)


def _dispatch_request(
    repo: Path, content_root: Path, unit_dir: Path, note_path: Path, unit_path: str,
    source_cfg: dict, resume_status: str, revision: str,
    skipped_current: list[dict], existing_body: str,
) -> tuple[bool, str]:
  """
  Phase C: open one request from a ticked `# Actions` checkbox and freeze the unit onto it.

  Write order is fail-safe (§ 8): the note (status `in-review`, request link, checkbox gone) is
  written before the request file, and both land in one atomic commit — a crash mid-write leaves
  a doctor-visible dangling state rather than two requests for the same change.

  Args:
    repo: Repository root.
    content_root: Spec content-root.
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
  source_dir = unit_dir / _K.SOURCE_DIR
  processed_dir = unit_dir / _K.PROCESSED_DIR
  skipped_processed = _extract_section(existing_body, _K.SKIPPED_PROCESSED_H1)
  added, modified, removed, skip_changed = _unit_diff(
      source_dir, processed_dir, skipped_current, skipped_processed,
  )

  # resolve where the request lands and what it links back to — repo-relative throughout (via
  # unit_dir/note_path/request_path), so both carry the `spec.vault_root` segment (default
  # "specs"); `full_unit_path` doubles as the `## Material` section's literal Read target
  note_wikilink = str(note_path.resolve().relative_to(repo).with_suffix(""))
  full_unit_path = str(unit_dir.resolve().relative_to(repo))
  slug = unit_path.rsplit("/", 1)[-1]
  requests_dir = content_root / request_paths.REQUESTS_DIR
  requests_dir.mkdir(parents = True, exist_ok = True)
  request_path = requests_dir / f"{request_paths.pick_free_name(requests_dir, slug)}{_K.MD_SUFFIX}"
  request_wikilink = str(request_path.resolve().relative_to(repo).with_suffix(""))

  # fail-safe write order: the note, frozen onto the request that's about to exist, lands before
  # the request file, and both ride one commit, so a crash mid-write leaves a doctor-visible
  # dangling note rather than two requests for the same change
  new_note_text = _render_note(
      unit_path = unit_path, status = UpstreamStatus.IN_REVIEW, revision = revision,
      url = source_cfg.get(_K.URL, ""), skipped_current = skipped_current,
      skipped_processed = skipped_processed, history_body = _history_section(existing_body),
      request_wikilink = request_wikilink, lang = resolve_language.resolve_repo_language(repo),
  )
  spec_paths.write_text_atomic(note_path, new_note_text)
  spec_paths.write_text_atomic(request_path, _render_request_body(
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

  # Domain(spec.upstream):
  # # Accepting a unit replaces its tracked baseline wholesale, never merges onto it
  # When an upstream unit's proposed change is accepted, the baseline snapshot becomes an exact
  # copy of what was just reviewed — not the previous baseline plus whatever changed. A file the
  # source dropped in this round disappears from the baseline too, so the baseline can never
  # accumulate content upstream no longer carries, and always reflects exactly what was reviewed
  # and approved, nothing more and nothing less.

  source_dir = unit_dir / _K.SOURCE_DIR
  processed_dir = unit_dir / _K.PROCESSED_DIR

  # processed/ is REPLACED, not merged — a file the source dropped must disappear from the
  # snapshot too (§ 8: replaced wholesale, never topped up)
  if processed_dir.is_dir():
    shutil.rmtree(processed_dir)
  shutil.copytree(source_dir, processed_dir)
  skipped_current = _extract_section(existing_body, _K.SKIPPED_CURRENT_H1)

  # the repo language feeds both the History line and the note render; the resolver walks to
  # the settings root and reads config, so one lookup serves both
  repo_language = resolve_language.resolve_repo_language(repo)

  # the localized narrative tail of the processed-request History line
  processed_tail = note_explainers.history_line_for_lang(
      repo_language, HistoryEvent.REQUEST_PROCESSED, wikilink = wikilink,
  )
  history_body = _journal_history(repo, existing_body, processed_tail)
  new_text = _render_note(
      unit_path = unit_path, status = UpstreamStatus.PROCESSED, revision = revision,
      url = source_url, skipped_current = skipped_current, skipped_processed = skipped_current,
      history_body = history_body, lang = repo_language,
  )
  return (
      _commit_unit(repo, unit_dir, unit_path, UpstreamStatus.PROCESSED, note_text = new_text),
      UpstreamStatus.PROCESSED,
  )


def _release_unit(
    repo: Path, unit_dir: Path, unit_path: str, source_url: str,
    revision: str, existing_body: str, fallback_status: str, history_note: str,
) -> tuple[bool, str]:
  """
  Phase A, release branch: unfreeze a unit whose review closed without an accepted routing.

  Covers both a review the operator stopped without a verdict and a routing decision that named
  no applicable target (§ 8) — the two differ only in the `# History` line, since neither one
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
      `UpstreamStatus.NEW` — the unit's own § 8 fetch/detect ladder position minus the freeze.
    history_note: The closing outcome's own one-line message (no date/author prefix).

  Returns:
    `(had_work, status)` — `status` is `fallback_status`.
  """
  skipped_current = _extract_section(existing_body, _K.SKIPPED_CURRENT_H1)
  skipped_processed = _extract_section(existing_body, _K.SKIPPED_PROCESSED_H1)
  history_body = _journal_history(repo, existing_body, history_note)
  new_text = _render_note(
      unit_path = unit_path, status = fallback_status, revision = revision, url = source_url,
      skipped_current = skipped_current, skipped_processed = skipped_processed,
      history_body = history_body, lang = resolve_language.resolve_repo_language(repo),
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
    UpstreamStatus.IN_REVIEW)` when the unit stays frozen (request still active, or its link
    does not resolve — a dangling mutex left for the doctor, § 8).
  """
  revision = existing_fm.get(UpstreamKey.REVISION, "")
  request_raw = existing_fm.get(UpstreamKey.REQUEST)

  # guard: no request link recorded on the note — nothing to unfreeze against
  if not request_raw:
    return False, UpstreamStatus.IN_REVIEW
  wikilink = _wikilink_target(request_raw)
  request_fm = _read_request_frontmatter(repo, wikilink)

  # guard: the linked request no longer resolves — a dangling mutex, the doctor's own scope
  if request_fm is None:
    return False, UpstreamStatus.IN_REVIEW

  # a released unit's own § 8 ladder position, minus the freeze — used by every release branch
  processed_dir = unit_dir / _K.PROCESSED_DIR
  fallback_status = UpstreamStatus.DRIFTED if processed_dir.is_dir() else UpstreamStatus.NEW
  request_status = request_fm.get(_K.REQUEST_STATUS_KEY, "")

  # the closed outcome ladder (§ 8): accepted, technically-failed routing, operator-stopped
  if request_status == _K.REQUEST_STATUS_ACCEPTED:
    return _accept_unit(
        repo, unit_dir, unit_path, source_url, revision, existing_body, wikilink,
    )
  if request_status == _K.REQUEST_STATUS_REJECTED:
    return _release_unit(
        repo, unit_dir, unit_path, source_url, revision, existing_body, fallback_status,
        f"routing on [[{wikilink}]] named no applicable target — released to {fallback_status}",
    )
  review_active = flip_gate.is_true(request_fm, _K.REQUEST_REVIEW_ACTIVE_KEY)
  review_result = request_fm.get(_K.REQUEST_REVIEW_RESULT_KEY, "")
  if request_status == _K.REQUEST_STATUS_DRAFT and not review_active and not review_result:
    return _release_unit(
        repo, unit_dir, unit_path, source_url, revision, existing_body, fallback_status,
        f"review stopped on [[{wikilink}]] without a verdict — released to {fallback_status}",
    )

  # still under active review, or awaiting the apply pass — stay frozen
  return False, UpstreamStatus.IN_REVIEW


def _commit_paths(repo: Path, paths: list[Path], subject: str, *,
                  deferred_write: tuple[Path, str] | None = None) -> bool:
  """
  Commit a fixed path set under this module's bot identity, when those paths changed this tick.

  Shared by `_commit_unit` (one unit's own directory) and `_update_source_note` (one source's
  own repo-level note).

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
  return flip_gate.commit_paths(
      repo, paths, subject = subject, author_name = _K.BOT_NAME, author_email = _K.BOT_EMAIL,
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
    note_text: The unit note's freshly rendered text, written by `_commit_paths` only after the
      repaint step; `None` when the caller already wrote the note itself.

  Returns:
    `True` when a commit was made; `False` when the unit held no change this tick.
  """
  # the unit's own note, named for repaint purposes — `unit_dir` alone is a directory, and
  # `_commit_paths` only repaints paths it can see end in `.md`
  note_path = unit_dir / f"{unit_dir.name}{_K.MD_SUFFIX}"
  return _commit_paths(
      repo, [unit_dir, note_path, *extra_paths], f"lazy-spec.upstream-tick: {unit_path} -> {status}",
      deferred_write = ( note_path, note_text ) if note_text is not None else None,
  )


def _advance_unit(
    repo: Path, content_root: Path, repo_key: str, mount: str, unit_path: str,
    source_cfg: dict, mount_cfg: dict, tree_paths: list[str], tree_error: str | None,
    mount_refused: bool, max_bytes: int, sync_errors: list[str],
) -> tuple[bool, str | None]:
  """
  Advance one unit's recorded state for this tick — all three phases, one unit (§ 8).

  Dispatches to Phase A (`_advance_frozen_unit`) for an in-review unit and to Phase C
  (`_dispatch_request`) for a `new`/`drifted`/`postponed` unit whose `# Actions` checkbox the
  operator ticked in a prior commit; otherwise runs Phase B's own fetch/detect/render ladder.

  Notes:
    - Ticking both the primary action checkbox and the `POSTPONE` checkbox in the same commit
      resolves to the primary take-into-work action (§ 7); postpone never takes effect
      when both are ticked together.
    - A unit whose sync reports an error also opens a warning incident in the error ledger (cause
      `upstream-sync-failed`); the unit's next clean sync closes it, and so does the unit being held behind the
      release gate, becoming excluded, or becoming orphaned.

  Args:
    repo: Repository root.
    content_root: Spec content-root.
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
    was undone this tick — it never materialized (no `source/`, no note, § released-gate). A unit is
    released-gated while its mirrored canon root note is an asset status note not yet released.
  """

  # Domain(spec.upstream):
  # # An unreleased unit is frozen out of ingestion entirely
  # A unit is held back when its own root note in the source is an asset status note whose asset
  # is not yet released (published) — readiness is the released flag alone. The unit is not
  # merely paused: while the upstream asset is unreleased it never reaches the operator as
  # something to decide on at all. Its very first appearance is undone rather than landed, and
  # once it has landed earlier, later passes stop refreshing its mirror and hold its last status
  # in place. The gate lifts silently the moment the upstream asset is released. A root note
  # that is not an asset status note never holds a unit back.

  # Domain(spec.upstream):
  # # A unit's recorded revision tracks its own content, not the source's tip
  # The revision recorded against a unit moves only when that unit's own bytes changed, never
  # simply because the source advanced when a pass ran. An upstream commit elsewhere in the same
  # repository, one that never touches this unit's own subtree, must never move the recorded
  # revision — otherwise every single pass would produce a revision-only commit with nothing
  # else to show for it. The source is held as a shallow copy without history, so the commit that
  # last touched the unit cannot be identified: what gets recorded is the commit the source was
  # at on the pass that first saw the bytes change, which may be a later commit than the one
  # that changed them.

  # Domain(spec.upstream):
  # # Resuming and postponing on the same unit always resolves toward resuming
  # A unit that is new or has drifted carries both its own take-into-work action and a postpone
  # toggle side by side, and a unit already postponed carries only its own resume action in the
  # postpone toggle's place. Ticking both in the same pass never stalls the unit between two
  # intents — taking it into work always wins. Unticking the postpone toggle alone, with nothing
  # else ticked, is its own distinct move: it releases the unit back to its ordinary state with
  # no request opened, a pure change of mind about deferring the same content, not a decision to
  # act on it.

  # resolve this unit's on-disk layout before anything else needs it
  unit_dir = _unit_dir(repo, repo_key, mount, unit_path)
  title = unit_path.rsplit("/", 1)[-1]
  note_path = unit_dir / f"{title}{_K.MD_SUFFIX}"
  source_dir = unit_dir / _K.SOURCE_DIR
  processed_dir = unit_dir / _K.PROCESSED_DIR

  # a prior tick's own status/revision is the baseline every branch below may fall back to
  existing_fm, existing_body = _read_note(note_path)
  prior_status = existing_fm.get(UpstreamKey.STATUS)

  # a frozen unit takes Phase A, which decides an in-review unit's fate from its linked request alone,
  # never touching the fetch/detect ladder below
  if prior_status in UPSTREAM_FROZEN_STATUSES:
    return _advance_frozen_unit(
        repo, unit_dir, unit_path, existing_fm, existing_body, source_cfg.get(_K.URL, ""),
    )

  # the unit's path inside the fetched clone, read by the released-gate check below
  source_path = mount_cfg.get(_K.SOURCE_PATH, "")
  prefix = f"{source_path}/" if source_path and source_path != "." else ""

  # one ledger incident per unit: opened while its sync fails, closed by its next clean sync, and closed as well
  # once the unit is no longer synced at all — held behind the release gate, excluded, or gone from its source
  sync_incident = f"{PluginIncident.UPSTREAM_SYNC}{repo_key}/{mount}/{unit_path}"

  # guard: already-materialized unit whose mirrored canon note is an unreleased status note
  # — frozen wholesale, checked against the PRIOR tick's own mirror so a steady-state gated unit
  # never gets re-synced (released-gate: the mirror stays unrefreshed and the status stays put);
  # the gate lifts once the freshly fetched clone shows the upstream asset released
  if source_dir.is_dir() and _is_release_gated(source_dir, title) and (
      tree_error is not None or _is_release_gated(_clone_dir(repo, repo_key) / f"{prefix}{unit_path}", title)
  ):
    error_report.resolve_marked(repo, sync_incident)
    return False, prior_status

  # existence-in-source and the pure config-glob match are independent inputs — conflating them
  # is exactly what made `orphaned` unreachable before this split (a vanished directory also
  # vanishes from any tree-derived match set)
  exists_in_source = tree_error is not None or any(p.startswith(f"{prefix}{unit_path}/") for p in tree_paths)
  units_cfg = list(mount_cfg.get(_K.UNITS) or [])
  exclude_cfg = list(mount_cfg.get(_K.EXCLUDE) or [])
  glob_matches = _is_unit_in_globs(unit_path, units_cfg, exclude_cfg)

  # defaults the excluded/orphaned/unreachable branches leave untouched; only the normal sync
  # path below ever assigns something other than these
  gated = False
  postponed_hash: str | None = None
  resume_status: str | None = None
  skipped_current: list[dict] = []
  revision = existing_fm.get(UpstreamKey.REVISION, "")

  # the closed status ladder, in its documented order (§ 8): excluded, orphaned, unreachable,
  # then the normal sync-and-compare path
  if tree_error is None and (mount_refused or not glob_matches):
    status = UpstreamStatus.EXCLUDED
    error_report.resolve_marked(repo, sync_incident)
  elif tree_error is None and not exists_in_source:
    status = UpstreamStatus.ORPHANED
    error_report.resolve_marked(repo, sync_incident)
  elif tree_error is not None:
    # source unreachable this tick — isolate, leave the unit exactly as it was
    return False, prior_status or UpstreamStatus.NEW
  else:
    clone_dir = _clone_dir(repo, repo_key)
    skip_entries, fetched_sha, sync_error = _sync_unit_source(
        repo, source_cfg, clone_dir, source_path, unit_path, source_dir, max_bytes,
    )

    # guard: per-unit sync failed — isolate, leave the unit as it was, and report it: in the tick
    # summary and in the error ledger, so a unit that fails every tick is never invisible
    if sync_error is not None:
      sync_errors.append(f"{repo_key}: {mount}/{unit_path}: {sync_error}")
      error_report.report_marked_warning(
          repo, cause = PluginErrorCause.UPSTREAM_SYNC_FAILED, incident = sync_incident, detail = str(sync_error),
      )
      return False, prior_status or UpstreamStatus.NEW

    # the sync went through — whatever incident an earlier failure of this unit opened is closed
    error_report.resolve_marked(repo, sync_incident)

    # the revision names the commit that delivered the current bytes — an upstream commit that
    # left this unit's subtree untouched must not move it, or every tick lands a noise commit
    if not revision or _has_source_content_changed(repo, source_dir):
      revision = fetched_sha or revision
    skipped_current = skip_entries

    # a synced unit holding no markdown file at all is invalid; any other is judged on its content
    has_md = any(
        fname.endswith(_K.MD_SUFFIX) for _d, _dirs, files in os.walk(str(source_dir)) for fname in files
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
      # own resume action (§ 7) needs the status the toggle is shadowing, not `POSTPONED` itself
      cur_hash = _aggregate_hash(_tree_signature(source_dir), skipped_current)
      if not processed_dir.is_dir():
        underlying_status = UpstreamStatus.NEW
      else:
        skipped_processed = _extract_section(existing_body, _K.SKIPPED_PROCESSED_H1)
        processed_hash = _aggregate_hash(_tree_signature(processed_dir), skipped_processed)
        underlying_status = (
            UpstreamStatus.PROCESSED if cur_hash == processed_hash else UpstreamStatus.DRIFTED
        )
      content_status = underlying_status
      stored_postponed = existing_fm.get(UpstreamKey.POSTPONED_HASH)

      # an unticked POSTPONE toggle on a postponed note is the operator's cancel gesture (§ 7:
      # the operator's own release gesture) — release without a request; a note with no POSTPONE line at all
      # (rendered before the toggle existed) stays postponed
      postpone_cancelled = (
          prior_status == UpstreamStatus.POSTPONED
          and _has_unticked_action(existing_body, UpstreamAction.POSTPONE)
      )
      if stored_postponed and stored_postponed == cur_hash and not postpone_cancelled and (
          underlying_status in (UpstreamStatus.NEW, UpstreamStatus.DRIFTED)
      ):
        content_status = UpstreamStatus.POSTPONED
        postponed_hash = stored_postponed
      elif not gated and prior_status != UpstreamStatus.POSTPONED and underlying_status in (
          UpstreamStatus.NEW, UpstreamStatus.DRIFTED,
      ) and _is_action_ticked(existing_body, UpstreamAction.POSTPONE):
        # operator ticked "Postpone" on a fresh new/drifted unit (§ 7) — freeze this exact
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
  resume_label = _label_for_content_status(resume_status) if resume_status is not None else None
  if resume_status is not None and resume_label is not None and _is_action_ticked(
      existing_body, resume_label,
  ):
    return _dispatch_request(
        repo, content_root, unit_dir, note_path, unit_path, source_cfg,
        resume_status, revision, skipped_current, existing_body,
    )

  # render the note; the commit step itself persists it, past the repaint window
  new_text = _render_note(
      unit_path = unit_path, status = status, revision = revision, url = source_cfg.get(_K.URL, ""),
      skipped_current = skipped_current,
      skipped_processed = _extract_section(existing_body, _K.SKIPPED_PROCESSED_H1),
      history_body = _history_section(existing_body), gated = gated, postponed_hash = postponed_hash,
      resume_label = resume_label, lang = resolve_language.resolve_repo_language(repo),
  )
  unit_dir.mkdir(parents = True, exist_ok = True)
  return _commit_unit(repo, unit_dir, unit_path, status, note_text = new_text), status


def _load_cursor(repo: Path) -> int:
  """
  Read the fetch phase's continuation cursor.

  Args:
    repo: The project's settings root, inside the checkout whose root keeps the cursor.

  Returns:
    The persisted cursor index, or `0` when absent/malformed.
  """
  # runtime state belongs to the checkout, never to a nested project inside it
  path = spec_locator.query_repo_root(repo) / _K.CURSOR_FILE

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
  path = spec_locator.query_repo_root(repo) / _K.CURSOR_FILE
  path.parent.mkdir(parents = True, exist_ok = True)
  path.write_text(json.dumps({ _CURSOR_KEY: cursor }), encoding = "utf-8")


def _source_note_path(repo: Path, repo_key: str) -> Path:
  """
  Resolve one configured source's own repo-level folder-note (§ 5).

  Args:
    repo: Repository root.
    repo_key: The source's key.

  Returns:
    `<repo>/upstream/<repo-key>/<repo-key>.md`.
  """
  return repo / _K.UPSTREAM_ROOT / repo_key / f"{repo_key}{_K.MD_SUFFIX}"


def _root_note_path(repo: Path) -> Path:
  """
  Resolve the root upstream catalog folder-note.

  Args:
    repo: Repository root.

  Returns:
    `<repo>/upstream/upstream.md`.
  """
  return repo / _K.UPSTREAM_ROOT / f"{_K.UPSTREAM_ROOT}{_K.MD_SUFFIX}"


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
  """

  # Domain(spec.upstream):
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
  note_path = _root_note_path(repo)
  status = subprocess.run(
      [ "git", "status", "--porcelain", "-z", "--", str(note_path) ],
      cwd = str(repo), capture_output = True, check = False,
  )
  untracked = os.fsdecode(status.stdout).startswith(_GIT_UNTRACKED)
  return note_path if status.returncode == 0 and untracked else None


def _ensure_root_note(repo: Path) -> Path | None:
  """
  Seed the root upstream catalog folder-note once, so the `upstream/` folder carries its icon.

  The seeded note carries a one-line description in the repository's authoring language.

  Args:
    repo: Repository root.

  Returns:
    The created `<repo>/upstream/upstream.md` path, or `None` when the note already
    exists — an existing note is operator territory and is never rewritten.
  """
  note_path = _root_note_path(repo)

  # guard: write-once — an existing note is operator-owned, byte-identical after this call
  if note_path.is_file():
    return None

  # seed the icon frontmatter plus a one-line description in the vault's authoring language
  explainer = Lockit.text(_ROOT_NOTE_KEY, resolve_language.resolve_repo_language(repo))
  note_path.parent.mkdir(parents = True, exist_ok = True)
  spec_paths.write_text_atomic(note_path,
      "---\n"
      f"{_K.ICONIZE_ICON}: {_K.ROOT_NOTE_ICON}\n"
      f'{_K.ICONIZE_COLOR}: "{_K.INTAKE_COLOR}"\n'
      "---\n"
      f"{_K.ROOT_NOTE_TITLE}\n\n"
      f"{explainer}\n"
  )
  return note_path


# Decision: the Dataview block is scoped by `dv.current().file.folder`, not a repo-relative
# path substituted from the `spec.vault_root` setting — Obsidian resolves the note's own folder
# at render time, so the query needs no substituted root at all and stays correct however the
# vault is mounted; a substituted-root query would additionally require this Python module to
# re-derive vault_root at render time, for no benefit over letting Obsidian do it natively.

def _render_source_note(
    *, status: str, failures: int, error: str | None, last_success: str | None,
    invalid: list[tuple[str, str, str]] | None = None, refused_mounts: list[str] | None = None,
    lang: str = LangId.EN,
) -> str:
  """
  Render one source's own repo-level folder-note (§ 5): fetch status, the vault-unsafe
  directory names this tick refused (§ 3), plus a live Dataview summary of every unit under it.

  The rendered text depends only on this function's own arguments (see module-level Decision
  comment above for why the Dataview block itself needs no unit-status input at all) — never on
  any UNIT's own current status, so the caller does not need to re-render this note just because
  a unit's status changed.

  Args:
    status: `UpstreamSourceStatus.OK` or `UpstreamSourceStatus.FAILING`.
    failures: Consecutive fetch-failure count this tick observed.
    error: The most recent fetch failure's own message; only rendered while `status` is
      `UpstreamSourceStatus.FAILING`.
    last_success: ISO date of the most recent successful fetch, or `None` before the first one.
    invalid: `(mount, unit_path, reason)` for every candidate directory this tick refused for a
      vault-unsafe name — never became a unit. Defaults to none refused.
    refused_mounts: Mount names whose `units` globs overlap this tick (§ 4: a refused mount is
      refused whole) — rendered as a line each under the fetch-status section so the refusal is
      visible on the note, not only in the tick log. Defaults to none refused.

  Returns:
    Full note text: frontmatter, title, fetch-status section, invalid-names section, Dataview
    unit summary.
  """
  invalid = invalid or []
  refused_mounts = refused_mounts or []

  # both extra frontmatter lines are status-scoped, same convention as _render_note's own
  # postponed/request lines: the error only survives while failing, the success date only once
  # there has been one
  error_line = (
      f"{UpstreamSourceKey.FETCH_ERROR}: {json.dumps(error)}\n"
      if status == UpstreamSourceStatus.FAILING and error else ""
  )
  last_success_line = (
      f"{UpstreamSourceKey.FETCH_LAST_SUCCESS}: {last_success}\n" if last_success else ""
  )

  # assemble the fixed-order frontmatter block, with the two status-scoped lines spliced in
  frontmatter = (
      "---\n"
      f"{UpstreamSourceKey.FETCH_STATUS}: {status}\n"
      f"{UpstreamSourceKey.FETCH_FAILURES}: {failures}\n"
      f"{error_line}"
      f"{last_success_line}"
      f"{_K.ICONIZE_ICON}: {_K.SOURCE_NOTE_ICON}\n"
      f'{_K.ICONIZE_COLOR}: "{_K.INTAKE_COLOR}"\n'
      "tags:\n"
      f"  - upstream/source/{status}\n"
      f"spec_role: {UpstreamRole.SOURCE}\n"
      "---\n"
  )

  # the human-readable status body under # Fetch status: the one-line fetch verdict, then one
  # bullet per overlap-refused mount
  status_body = (
      "_(ok)_" if status == UpstreamSourceStatus.OK else f"_(failing — {error or 'unknown error'})_"
  )
  for mount in sorted(refused_mounts):
    status_body += f"\n- `{mount}` — {_K.MOUNT_REFUSED_REASON}"

  # one bullet per refused directory (§ 3), sorted for tick-to-tick stability; empty list reads
  # as the same none-marker every other list section in this module renders
  invalid_body = (
      "\n".join(f"- `{mount}/{unit_path}` — {reason}" for mount, unit_path, reason in sorted(invalid))
      if invalid else _K.NONE_MARKER
  )

  # the live Dataview summary — written once, never re-derived from unit state (see docstring)
  dataview = (
      f"{_K.DATAVIEWJS_FENCE}\n"
      "const folder = dv.current().file.folder;\n"
      "const units = dv.pages('\"' + folder + '\"')\n"
      f"  .where(p => p.spec_role === \"{UpstreamRole.UNIT}\")\n"
      "  .sort(p => p.spec_upstream_status, \"asc\");\n"
      "dv.table(\n"
      "  [\"Unit\", \"Status\", \"Request\"],\n"
      "  units.map(p => [p.file.link, p.spec_upstream_status ?? \"\", p.spec_upstream_request ?? \"\"]),\n"
      ");\n"
      "```\n"
  )

  # the body's fixed section order — fetch status, invalid names, then the unit summary; every
  # section carries its self-documenting explainer line under the heading
  sections = [
      _with_explainer(f"{_K.SOURCE_NOTE_H1}\n{status_body}\n", lang),
      _with_explainer(f"{_K.SOURCE_INVALID_H1}\n{invalid_body}\n", lang),
      _with_explainer(f"{_K.SOURCE_UNITS_H1}\n{dataview}", lang),
  ]
  return frontmatter + "\n" + "\n".join(sections)


def _update_source_note(
    repo: Path, repo_key: str, error: str | None, threshold: int, today: str,
    *, invalid: list[tuple[str, str, str]] | None = None, refused_mounts: list[str] | None = None,
    extra_paths: list[Path] | None = None,
) -> bool:
  """
  Recompute and, on change, rewrite one configured source's own repo-level folder-note (§ 5),
  in its own atomic commit — independent of `max_units_per_tick`, since this is bookkeeping
  about the SOURCE, not unit work.

  Retry bookkeeping (§ 5, retries accumulate up to the threshold): every tick is an attempt; the consecutive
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
      vault-unsafe name (§ 3) — always this tick's own, not carried over from a prior one.
    refused_mounts: Mount names whose `units` globs overlap this tick — always this tick's own.
    extra_paths: Additional freshly written paths folded into this note's own commit — the
      root catalog note's seed rides here rather than in a commit of its own, until a commit has taken it.

  Returns:
    `True` when the note changed and was committed this tick; `False` otherwise.
  """
  note_path = _source_note_path(repo, repo_key)
  existing_fm, _existing_body = _read_note(note_path)

  # frontmatter scalars round-trip as strings (flip_gate.parse_frontmatter's own contract) —
  # a missing/malformed count reads as the "never failed" baseline, not a crash
  try:
    prior_failures = int(existing_fm.get(UpstreamSourceKey.FETCH_FAILURES, 0))
  except (TypeError, ValueError):
    prior_failures = 0
  prior_last_success = existing_fm.get(UpstreamSourceKey.FETCH_LAST_SUCCESS)
  prior_last_success = prior_last_success if isinstance(prior_last_success, str) else None

  # a success resets the streak unconditionally; a failure grows it and only flips the visible
  # status once it reaches the configured threshold (§ 5: retries accumulate up to the threshold)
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
  spec_paths.write_text_atomic(note_path, _render_source_note(
      status = status, failures = failures, error = note_error, last_success = last_success,
      invalid = invalid, refused_mounts = refused_mounts, lang = resolve_language.resolve_repo_language(repo),
  ))
  return _commit_paths(
      repo, [note_path, *(extra_paths or [])],
      f"lazy-spec.upstream-tick: {repo_key} source -> {status}",
  )


def is_configured(repo: Path, unit: str) -> bool:
  """
  Tell whether a unit's source and mount are still configured.

  Args:
    repo: Repository root.
    unit: The unit as `<source key>/<mount>/<unit path>`.

  Returns:
    True when the settings hold the mount the unit belongs to; False otherwise, a checkout with no settings file
    included.

  Raises:
    OSError: When the settings file cannot be read.
    ValueError: When the settings file is not one JSON object.
  """
  # settings that cannot be read say nothing of the unit, so the reader's own failure goes to the caller
  if (path := repo / _SETTINGS_REL).is_file():
    spec_paths.read_settings(path)

  # the settings read well, so an empty section means nothing is configured
  cfg = _load_upstream_config(repo)
  return any(
      unit.startswith(f"{repo_key}/{mount}/") for repo_key in _source_keys(cfg)
      for mount in _mount_source_paths(cfg[repo_key])
  )


def run(repo: Path) -> dict:
  """
  Execute one `lazy-spec.upstream-tick` fetch/detect pass.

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
      unit of a source whose planning failed keeps its incident.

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
  # of a source whose planning failed keeps its incident.

  # config + limits first — everything below reads from these
  cfg = _load_upstream_config(repo)
  content_root = spec_paths.spec_content_root(repo)
  max_units = int(cfg.get(_K.MAX_UNITS, _K.DEFAULT_MAX_UNITS))
  max_bytes = int(cfg.get(_K.MAX_TEXT_BYTES, _K.DEFAULT_MAX_TEXT_BYTES))
  failure_threshold = int(cfg.get(_K.FETCH_FAILURE_THRESHOLD, _K.DEFAULT_FAILURE_THRESHOLD))

  # one plan per source, then the deterministic union that walk consumes
  tree_by_source = _plan_all_sources(repo, cfg)
  ordered, refused_mounts, invalid_names = _ordered_units(repo, cfg, tree_by_source)
  errors = sorted({
      f"{repo_key}: {error}" for repo_key, (_paths, error) in tree_by_source.items() if error is not None
  })

  # a unit that left the list is synced no more, so an incident its last failure opened has nothing to wait for; a
  # source that could not be read says nothing about its units
  listed = { f"{repo_key}/{mount}/{unit_path}" for repo_key, mount, unit_path in ordered }
  unread = tuple(f"{repo_key}/" for repo_key, (_paths, error) in tree_by_source.items() if error is not None)
  for incident in error_report.find_all_open_incidents(repo, PluginIncident.UPSTREAM_SYNC):
    unit = incident.removeprefix(PluginIncident.UPSTREAM_SYNC)
    if unit not in listed and not unit.startswith(unread):
      error_report.resolve_marked(repo, incident)

  # the root upstream catalog note is seeded once alongside the first configured source —
  # write-once, then operator-owned; it rides the first source note's own commit below that
  # succeeds, in this tick or, while git still does not track it, in a later one. A seed that
  # cannot be written is reported and retried by the next tick, and never stops the source notes
  # or the unit walk
  root_note: Path | None = None
  failed_writes: list[str] = []
  try:
    root_note = _carry_root_note(repo) if tree_by_source else None
  except OSError as failure:
    errors.append(f"upstream root note: {type(failure).__name__}: {failure}")
    failed_writes.append(_WRITE_ROOT_NOTE)

  # the sources that raised rather than reported — they fail the tick, a reported fetch failure does not
  failed_sources: list[str] = [
      repo_key for repo_key, (_paths, error) in tree_by_source.items()
      if error is not None and error.startswith(_PLAN_RAISED_PREFIX)
  ]

  # every configured source gets its own repo-level note kept current — independent of
  # max_units_per_tick and of whether it has any matched units yet (§ 5)
  today = flip_gate.effective_today(None)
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
    mount_cfg = (source_cfg.get(_K.MOUNTS) or {}).get(mount) or {}
    mount_refused = (repo_key, mount) in refused_mounts

    # the per-unit boundary — a unit that raises spent its turn, so the walk steps over it
    # exactly as over a unit that had work
    try:
      had_work, status = _advance_unit(
          repo, content_root, repo_key, mount, unit_path, source_cfg, mount_cfg,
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


class DoctorFinding:
  """
  Closed vocabulary of `doctor_scan` finding kinds (`docs/tasks/lazycortex-specs.upstream.md`
  § 13). Every kind here is a FAIL — `doctor_scan` never emits a WARN-severity finding; the
  severity call is `lazy-spec.audit`'s own, made against the calling agent's report format.

  Attributes:
    UNCONFIGURED_SOURCE: A `upstream/<repo-key>/` subtree exists with no matching config entry
      (§ 12: a subtree on disk with no matching config entry).
    UNCONFIGURED_MOUNT: A `upstream/<repo-key>/<mount>/` subtree exists with no matching mount
      in that source's config.
    MISSING_NOTE: A unit directory (carries `source/` or `processed/`) has no own note file.
    TAG_STATUS_MISMATCH: A unit note's `tags:` list does not mirror its own
      `spec_upstream_status` value.
    PROCESSED_WITHOUT_SNAPSHOT: A unit note reads `UpstreamStatus.PROCESSED` but its
      `processed/` directory is missing or empty. Content divergence in a populated
      `processed/` is not checked (see `_scan_unit`).
    DANGLING_REQUEST_LINK: A `UpstreamStatus.IN_REVIEW` unit's request link is missing, or
      present but does not resolve to an existing request file (§ 8: dangling mutex).
    UNKNOWN_ACTION_LABEL: A unit note's `# Actions` section carries a checkbox label outside
      the closed `UpstreamAction` set, one no tick acts on.
    CLONE_ORIGIN_MISMATCH: A configured source's working clone points at a different remote
      than its current `url`, so it no longer mirrors the configured source.
  """

  # A `upstream/<repo-key>/` subtree exists with no matching config entry (§ 12: a subtree on disk with no matching
  # config entry).
  UNCONFIGURED_SOURCE = "unconfigured-source"
  # A `upstream/<repo-key>/<mount>/` subtree exists with no matching mount in that source's config.
  UNCONFIGURED_MOUNT = "unconfigured-mount"
  # A unit directory (carries `source/` or `processed/`) has no own note file.
  MISSING_NOTE = "missing-note"
  # A unit note's `tags:` list does not mirror its own `spec_upstream_status` value.
  TAG_STATUS_MISMATCH = "tag-status-mismatch"
  # A unit note reads `UpstreamStatus.PROCESSED` but its `processed/` directory is missing or empty. Content
  # divergence in a populated `processed/` is not checked (see `_scan_unit`).
  PROCESSED_WITHOUT_SNAPSHOT = "processed-without-snapshot"
  # A `UpstreamStatus.IN_REVIEW` unit's request link is missing, or present but does not resolve to an existing
  # request file (§ 8: dangling mutex).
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
    cfg: Parsed `spec.upstream` section.
    repo_key: The source's key.

  Returns:
    Set of configured mount names for `repo_key`.
  """
  return set(_mount_source_paths(cfg.get(repo_key) or {}).keys())


def _material_unit_dirs(mount_base: Path) -> dict[str, Path]:
  """
  Enumerate every directory under one mount's own base that carries unit material — a
  `source/` or `processed/` child — regardless of whether it also carries a note.

  Args:
    mount_base: `<repo>/upstream/<repo-key>/<mount>/`.

  Returns:
    `{unit_path: unit_dir}`, `unit_path` POSIX-relative to `mount_base`; empty when the mount
    has nothing landed yet.
  """
  # guard: mount subtree not materialized yet — nothing to enumerate
  if not mount_base.is_dir():
    return {}
  found: dict[str, Path] = {}
  for dirpath, _dirs, _files in os.walk(str(mount_base)):
    unit_dir = Path(dirpath)

    # the mount base itself is never a unit
    if unit_dir == mount_base:
      continue
    if (unit_dir / _K.SOURCE_DIR).is_dir() or (unit_dir / _K.PROCESSED_DIR).is_dir():
      found[unit_dir.relative_to(mount_base).as_posix()] = unit_dir
  return found


def _unknown_action_labels(body: str) -> list[str]:
  """
  Read every checkbox label under a unit note's `# Actions` section, regardless of tick state.

  Args:
    body: A unit note's full body text (frontmatter stripped).

  Returns:
    Sorted, de-duplicated labels found outside `UPSTREAM_ACTION_LABELS` — empty when the
    section is absent or every label present is a recognised one.
  """
  # guard: no actions section at all — nothing to check
  if _K.ACTIONS_H1 not in body:
    return []
  section = body.split(_K.ACTIONS_H1, 1)[1].split("\n#", 1)[0]
  labels = {
      match.group(1)
      for match in re.finditer(r"^- \[[ x]\] (.+)$", section, re.MULTILINE)
      if match.group(1) not in UPSTREAM_ACTION_LABELS
  }
  return sorted(labels)


def _parse_tags(text: str) -> list[str]:
  """
  Read the `tags` list out of a note's frontmatter.

  Looks only inside the leading frontmatter block when the text carries one, and across the
  whole text otherwise. Accepts both the block and inline YAML list forms, returning members
  unquoted.

  Args:
    text: A note's full text (frontmatter plus body) or just its frontmatter block.

  Returns:
    Every member of the `tags` list, in file order; empty when the key is an inline `[]`,
    absent, or written with no members.
  """
  lines, fm_end = spec_frontmatter.block(text)
  return spec_frontmatter.read_list(lines if fm_end else text, _K.TAGS_KEY)


def _scan_unit(repo: Path, repo_key: str, unit_path: str, unit_dir: Path) -> list[dict]:
  """
  Run every unit-scoped § 13 check against one unit directory.

  Args:
    repo: Repository root.
    repo_key: The unit's source key.
    unit_path: The unit's own path, relative to its mount's `source_path`.
    unit_dir: The unit's own directory.

  Returns:
    Findings for this unit — empty when it is clean.
  """
  title = unit_path.rsplit("/", 1)[-1]
  note_path = unit_dir / f"{title}{_K.MD_SUFFIX}"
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
  fm, body = _read_note(note_path)
  status = fm.get(UpstreamKey.STATUS, "")

  # status <-> tags mirror (a hand-edit could desync the two independently) — tags is a block
  # list, unreadable through the flat-scalar fm dict (see _parse_tags)
  if status and f"upstream/{status}" not in _parse_tags(note_path.read_text(encoding = "utf-8")):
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
    processed_dir = unit_dir / _K.PROCESSED_DIR
    if not (processed_dir.is_dir() and any(processed_dir.iterdir())):
      findings.append(_finding(
          DoctorFinding.PROCESSED_WITHOUT_SNAPSHOT, repo_key, _PROCESSED_WITHOUT_SNAPSHOT_DETAIL,
          unit_path = unit_path,
      ))

  # dangling request link — § 8's own doctor-visible mutex: IN_REVIEW with no resolvable
  # request. `_advance_frozen_unit` already reports this same condition every tick it runs
  # (`had_work=False`) without ever fixing it — this is that same read, surfaced as a finding.
  if status == UpstreamStatus.IN_REVIEW:
    request_raw = fm.get(UpstreamKey.REQUEST)
    if not request_raw:
      findings.append(_finding(
          DoctorFinding.DANGLING_REQUEST_LINK, repo_key, _IN_REVIEW_NO_LINK_DETAIL,
          unit_path = unit_path,
      ))
    elif _read_request_frontmatter(repo, _wikilink_target(request_raw)) is None:
      findings.append(_finding(
          DoctorFinding.DANGLING_REQUEST_LINK, repo_key,
          f"linked request `{request_raw}` no longer resolves",
          unit_path = unit_path,
      ))

  # a checkbox label under # Actions outside the closed UpstreamAction set is one no tick acts on
  for label in _unknown_action_labels(body):
    findings.append(_finding(
        DoctorFinding.UNKNOWN_ACTION_LABEL, repo_key,
        f"`# Actions` carries unrecognized label `{label}`",
        unit_path = unit_path,
    ))
  return findings


def doctor_scan(repo: Path) -> dict:
  """
  Run every `spec.upstream` § 13 doctor check, read-only.

  When `spec.upstream` carries no configured source, this returns `configured: False` with no
  findings at all — an unconfigured scope has nothing to be wrong. Every finding kind here is
  `lazy-spec.audit`'s own to render as FAIL; this worker never distinguishes severity or offers
  a fix — `orphaned` / `invalid` / `excluded` / `postponed` units and an active `in-review`
  freeze are the documented steady states (§ 13) and are never findings on their own.

  Guarantees:
    - Never writes to disk or to git — every call is a pure read, whatever it finds.
    - Returns `configured: False` with an empty `findings` list, never a finding of any kind,
      when `spec.upstream` has no configured source at all.

  Args:
    repo: Repository root.

  Returns:
    `{configured, findings}` — `findings` is a list of `{kind, repo_key, unit_path, detail}`
    dicts, `kind` drawn from `DoctorFinding`'s closed set.
  """

  # Contract:
  # Read-only: no write, no commit, ever. `lazy-spec.audit` (Check 9) and the repair routes it
  # names rely on this — a doctor scan must never itself be the thing that changes state.

  cfg = _load_upstream_config(repo)
  repo_keys = _source_keys(cfg)

  # guard: nothing configured — an unconfigured scope has nothing to be wrong, so no finding
  if not repo_keys:
    return { "configured": False, "findings": [] }

  # resolve the repo-relative walk root once, for every check below
  upstream_root = repo / _K.UPSTREAM_ROOT
  findings: list[dict] = []

  # subtrees on disk with no matching config entry (§ 12: a subtree on disk with no matching config entry)
  on_disk_repo_keys = (
      { path.name for path in upstream_root.iterdir() if path.is_dir() }
      if upstream_root.is_dir() else set()
  )
  for stray_key in sorted(on_disk_repo_keys - set(repo_keys)):
    findings.append(_finding(
        DoctorFinding.UNCONFIGURED_SOURCE, stray_key,
        f"`upstream/{stray_key}/` exists but `spec.upstream.{stray_key}` is not configured",
    ))

  # walk every configured source: its own clone, its own stray mounts, its own units
  for repo_key in repo_keys:
    url = cfg[repo_key].get(_K.URL, "")
    clone_dir = _clone_dir(repo, repo_key)
    if _has_clone_origin_mismatch(clone_dir, url):
      findings.append(_finding(
          DoctorFinding.CLONE_ORIGIN_MISMATCH, repo_key,
          f"working clone at `{clone_dir}` does not point at the configured url '{url}'",
      ))

    # mounts on disk with no matching config entry, same shape as the repo-key check above
    repo_base = upstream_root / repo_key
    configured_mounts = _configured_mounts(cfg, repo_key)
    on_disk_mounts = (
        { path.name for path in repo_base.iterdir() if path.is_dir() }
        if repo_base.is_dir() else set()
    )
    for stray_mount in sorted(on_disk_mounts - configured_mounts):
      findings.append(_finding(
          DoctorFinding.UNCONFIGURED_MOUNT, repo_key,
          f"`upstream/{repo_key}/{stray_mount}/` exists but no mount by that name is configured",
      ))

    # every unit under every mount that is BOTH configured and materialized on disk
    for mount in sorted(configured_mounts & on_disk_mounts):
      for unit_path, unit_dir in sorted(_material_unit_dirs(repo_base / mount).items()):
        findings.extend(_scan_unit(repo, repo_key, unit_path, unit_dir))

  # every check above folded into one flat findings list
  return { "configured": True, "findings": findings }


def _apply_unit_reset(
    repo: Path, repo_key: str, mount: str, unit_path: str, unit_dir: Path, url: str,
) -> tuple[str, dict] | None:
  """
  Release one unit frozen on a request that no longer resolves, back onto its own § 8 ladder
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
  note_path = unit_dir / f"{title}{_K.MD_SUFFIX}"

  # guard: material without a note — `doctor_scan` reports it, there is nothing here to reset
  if not note_path.is_file():
    return None
  fm, body = _read_note(note_path)

  # guard: only a frozen unit can carry the dangling mutex this repair clears
  if fm.get(UpstreamKey.STATUS) != UpstreamStatus.IN_REVIEW:
    return None
  request_raw = fm.get(UpstreamKey.REQUEST)

  # guard: the freeze still has a live request behind it — Phase A owns that unit, not the doctor
  if request_raw and _read_request_frontmatter(repo, _wikilink_target(request_raw)) is not None:
    return None

  # the released ladder position, read off the snapshot exactly as `_advance_frozen_unit` reads it
  processed_dir = unit_dir / _K.PROCESSED_DIR
  entry = { "repo_key": repo_key, "mount": mount, "unit_path": unit_path }

  # guard: a snapshot directory holding nothing answers to neither released status
  if processed_dir.is_dir() and not any(processed_dir.iterdir()):
    return _APPLY_SKIPPED, { **entry, "reason": _AMBIGUOUS_SNAPSHOT_REASON }
  fallback_status = UpstreamStatus.DRIFTED if processed_dir.is_dir() else UpstreamStatus.NEW

  # the closing outcome's own history line, in the same voice Phase A's release branches use
  history_note = (
      f"linked request [[{_wikilink_target(request_raw)}]] no longer resolves — "
      f"released to {fallback_status}"
      if request_raw else
      f"no request link recorded — released to {fallback_status}"
  )
  _release_unit(
      repo, unit_dir, unit_path, url, fm.get(UpstreamKey.REVISION, ""), body,
      fallback_status, history_note,
  )
  return _APPLY_RESET, { **entry, "status": fallback_status }


def doctor_apply(repo: Path) -> dict:
  """
  Perform the one `spec.upstream` repair no tick and no sibling verb reaches: reset every unit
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
    is `False`, when `spec.upstream` has no configured source at all.
  """

  # Contract:
  # A unit's `source/` and `processed/` directories are never written, moved, or deleted by this
  # pass; the unit note is the only file it rewrites.

  # Contract:
  # A unit whose released status cannot be derived is reported under `skipped` and left
  # byte-for-byte alone — it is never guessed onto `drifted` or `new`.

  cfg = _load_upstream_config(repo)
  repo_keys = _source_keys(cfg)

  # guard: nothing configured — silent, exactly as the read-only scan is
  if not repo_keys:
    return { "configured": False, _APPLY_RESET: [], _APPLY_SKIPPED: [] }

  # walk the same configured-and-materialized units the scan walks, in the same order
  upstream_root = repo / _K.UPSTREAM_ROOT
  outcomes: dict[str, list[dict]] = { _APPLY_RESET: [], _APPLY_SKIPPED: [] }
  for repo_key in repo_keys:
    url = cfg[repo_key].get(_K.URL, "")
    repo_base = upstream_root / repo_key
    on_disk_mounts = (
        { path.name for path in repo_base.iterdir() if path.is_dir() }
        if repo_base.is_dir() else set()
    )
    for mount in sorted(_configured_mounts(cfg, repo_key) & on_disk_mounts):
      for unit_path, unit_dir in sorted(_material_unit_dirs(repo_base / mount).items()):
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
  parser = argparse.ArgumentParser(prog = _K.PROG)
  parser.add_argument(_K.ARG_CWD, default = None)
  args = parser.parse_args(argv)

  # the project whose settings configure the tick: the nearest settings within the checkout; its runtime state
  # still lands under the checkout root
  repo = spec_locator.query_settings_root(args.cwd)

  # settings that cannot be read as a JSON object refuse the tick: it never runs as if nothing were configured,
  # and never against a content root the settings did not name
  try:
    spec_paths.require_valid_settings(repo)
    summary = run(repo)
  except (spec_paths.SettingsError, spec_paths.VaultRootError) as error:
    sys.stderr.write(f"{_K.PROG}: {error}\n")
    return 1
  print(json.dumps(summary))

  # a unit or a source that raised, or a bookkeeping write that failed, is a failed tick for the
  # daemon, unlike a per-source fetch failure the planner reported through its own error value
  return 1 if any(summary.get(key) for key in ( _UNITS_FAILED, _SOURCES_FAILED, _WRITES_FAILED )) else 0


def main_doctor(argv: list[str]) -> int:
  """
  Run the `upstream-doctor` subcommand, in its read-only default mode or its `--apply` repair mode.

  Args:
    argv: Subcommand tail (optional `--cwd`, optional `--apply`).

  Returns:
    `0` when the pass completes — both modes report their whole outcome in the printed JSON.

  Raises:
    SystemExit: `argparse` rejects an unrecognised flag or a missing option value (exit `2`).
    subprocess.CalledProcessError: In `--apply` mode, staging or committing a released unit fails.
  """
  # the verb's flags: the directory inside the repository and the apply switch
  parser = argparse.ArgumentParser(prog = _K.DOCTOR_PROG)
  parser.add_argument(_K.ARG_CWD, default = None)
  parser.add_argument(_K.ARG_APPLY, action = _K.ACTION_STORE_TRUE)
  args = parser.parse_args(argv)

  # scan, or apply, against the project whose settings configure the upstreams: the nearest settings within the
  # checkout
  repo = spec_locator.query_settings_root(args.cwd)
  print(json.dumps(doctor_apply(repo) if args.apply else doctor_scan(repo)))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
