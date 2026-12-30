"""
Decisions-registry primitive — the sole writer of every `decisions.md` in the spec catalog.

Four operations, dispatched from the `decide` CLI subcommand: `add` (a fresh record),
`supersede` (marks an older record `superseded-by` its replacement), `obsolete` (marks a
record `obsolete — <reason>`), and `promote` (transfers `[!decision]` blocks out of a living
doc's body — `vision.md` / `design.md` / `bug.md` / `tech.md` / `architecture.md` — into its sibling registry,
replacing each block with a self-describing reference line: the record link followed by the
thesis). `decisions.md` is never scaffolded: the file is
created lazily, with its own header + frontmatter, on the first record written into it.

Numbering (`max + 1` within one file) is guarded by an exclusive file lock under the enclosing
repo's `.git/`, named from the registry file's own path — see `_decisions_lock`. `promote` refuses
on a non-living-doc role, and — for an asset-level doc — on the owning asset's own
`spec_cancelled` / `spec_halted` / `spec_released` flags, checked here rather than by any caller.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import Iterator


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_shelves  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import note_commit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_doc_types  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position

# The document type this module's registry files declare themselves as.
_DECISIONS_TYPE = "decisions"

# Seconds a writer waits for the registry lock before it gives up with a timeout.
_LOCK_WAIT_SECONDS = 30.0
# Age in seconds past which a held lock counts as abandoned and is broken.
_LOCK_MAX_HOLD_SECONDS = 600.0
# Lower and upper bound, in seconds, of the randomized pause between two lock attempts.
_LOCK_POLL_MIN_S = 0.05
_LOCK_POLL_MAX_S = 0.2

# A registry record heading `## D-NNN — <thesis>`, capturing the number and the thesis.
_HEADING_RE = re.compile(r"(?m)^## D-(\d{3,}) — (.*)$")

# The opening line of a `[!decision]` callout in a living doc, capturing its thesis.
_DECISION_OPEN_RE = re.compile(r"^> \[!decision\] (.+?) #spec/decision\s*$")
# The opening line of any callout, which ends the decision callout being read.
_CALLOUT_HEAD_RE = re.compile(r"^> \[!")
# A whole-text wikilink to a registry record, capturing the target path and the record number.
_WIKILINK_RE = re.compile(r"^\[\[([^#|\]]+)#D-(\d{3,})[^|\]]*(?:\|[^\]]*)?\]\]$")
# The `**Supersedes.**` line of a decision callout, capturing the text after the label.
_SUPERSEDES_LINE_RE = re.compile(r"^\*\*Supersedes\.\*\*\s*(.*)$")
# Any wikilink inside running text, capturing its target and its display text, the latter absent on a link without
# one; a table cell escapes the separator as `\|`.
_LINK_IN_TEXT_RE = re.compile(r"\[\[(?P<target>[^\]|\n]*?)(?:\\?\|(?P<text>[^\]\n]*))?\]\]")
_GROUP_TARGET = "target"
_GROUP_TEXT = "text"
# The mark opening a link target's heading anchor, and the separator between the target's segments.
_ANCHOR = "#"
_SLASH = "/"
# Whitespace runs inside a compared field.
_WHITESPACE_RUN_RE = re.compile(r"\s+")
_SPACE = " "


# ----------------------------------------------------------------------------------------
class _K:
  """
  String constants — settings/frontmatter keys, dict-result field names, CLI tokens — used more
  than once across this module, per the plugin's per-file small-constant convention.

  Attributes:
    SPEC_PATH: Settings key naming a product's spec directory.
    SPEC_ROLE: Frontmatter key naming a doc's role, read to gate `promote` to living docs.
    ASSET_TYPE: Frontmatter key naming an asset's kind, read for the category of an asset
      sitting straight at the product root, where no group folder names one.
    TYPE_UNKNOWN: The `spec_asset_type` sentinel written before anybody judged the kind.
    GIT_DIR: The `.git` directory the exclusive lock file falls back to when git names no git directory.
    TAG_PROTECTED: The `#protected/` H1-section owner-tag prefix (cross-plugin owned sections).
    TAG_EXPERT: The `#expert/` H1-section owner-tag prefix (review-cycle-scoped sections).
    NUMBER: A parsed record's `D-NNN` integer field.
    THESIS: A parsed record's or decision-block's thesis-line field.
    STATUS: A parsed record's `Status:` field, or an operation result's outcome field.
    DATE: A parsed record's `Date:` field.
    ORIGIN: A parsed record's `Origin:` field.
    BODY: A parsed record's full body text (everything below `Origin:`, verbatim).
    START: A decision-block's starting line index (half-open range).
    END: A decision-block's ending line index (half-open range).
    RAW_LINES: A decision-block's own raw source lines.
    ID: An operation result's record-id field.
    FILE: An operation result's registry-file-path field.
    OLD_ID: `supersede`'s result field naming the superseded record.
    NEW_ID: `supersede`'s result field naming the replacing record, freshly written or already present.
    REASON: A refusal result's reason field.
    TOUCHED_PATHS: `promote`'s result field listing every path it wrote.
    RECORDS: `promote`'s result field listing every fresh record it wrote.
    OP: The CLI subparser dest naming which operation was selected.
    OP_ADD: The `add` operation token.
    OP_SUPERSEDE: The `supersede` operation token.
    OP_OBSOLETE: The `obsolete` operation token.
    OP_PROMOTE: The `promote` operation token.
    ARG_DECISIONS_PATH: CLI positional argument name for the registry file path.
    ARG_THESIS: CLI positional argument name for a record's thesis.
    ARG_OLD_ID: CLI positional argument name for `supersede`'s target record id.
    ARG_RECORD_ID: CLI positional argument name for `obsolete`'s target record id.
    ARG_REASON: CLI positional argument name for `obsolete`'s reason text.
    ARG_DOC_PATH: CLI positional argument name for `promote`'s living-doc path.
    ARG_JUSTIFICATION: CLI positional argument name for a record's justification prose.
    FLAG_ORIGIN: CLI flag name for the `Origin:` field.
    FLAG_TODAY: CLI flag name overriding the recorded date.
    FLAG_COMMIT: CLI flag name committing the touched paths after a writing outcome.
    COMMIT: The result field naming the commit `--commit` made.
    SHA: The commit field's hash entry.
    ACTION_STORE_TRUE: The argparse action of an on/off flag.
    PROG: CLI program name shown in `--help` output.
  """

  # Settings key naming a product's spec directory.
  SPEC_PATH = "spec_path"
  # Frontmatter key naming a doc's role, read to gate `promote` to living docs.
  SPEC_ROLE = "spec_role"
  # The role value of an asset's status folder-note.
  ROLE_STATUS = "status"
  # Frontmatter key naming an asset's kind, read for the category of an asset sitting straight at the product root,
  # where no group folder names one.
  ASSET_TYPE = "spec_asset_type"
  # The `spec_asset_type` sentinel written before anybody judged the kind.
  TYPE_UNKNOWN = "unknown"
  # The `.git` directory the exclusive lock file falls back to when git names no git directory.
  GIT_DIR = ".git"
  # The `#protected/` H1-section owner-tag prefix (cross-plugin owned sections).
  TAG_PROTECTED = "#protected/"
  # The `#expert/` H1-section owner-tag prefix (review-cycle-scoped sections).
  TAG_EXPERT = "#expert/"
  # A parsed record's `D-NNN` integer field.
  NUMBER = "number"
  # A parsed record's or decision-block's thesis-line field.
  THESIS = "thesis"
  # A parsed record's `Status:` field, or an operation result's outcome field.
  STATUS = "status"
  # A parsed record's `Date:` field.
  DATE = "date"
  # A parsed record's `Origin:` field.
  ORIGIN = "origin"
  # A parsed record's full body text (everything below `Origin:`, verbatim).
  BODY = "body"
  # A decision-block's starting line index (half-open range).
  START = "start"
  # A decision-block's ending line index (half-open range).
  END = "end"
  # A decision-block's own raw source lines.
  RAW_LINES = "raw_lines"
  # An operation result's record-id field.
  ID = "id"
  # An operation result's registry-file-path field.
  FILE = "file"
  # `supersede`'s result field naming the superseded record.
  OLD_ID = "old_id"
  # `supersede`'s result field naming the replacing record, freshly written or already present.
  NEW_ID = "new_id"
  # A refusal result's reason field.
  REASON = "reason"
  # `promote`'s result field listing every path it wrote.
  TOUCHED_PATHS = "touched_paths"
  # `promote`'s result field listing every fresh record it wrote.
  RECORDS = "records"
  # The CLI subparser dest naming which operation was selected.
  OP = "op"
  # The `add` operation token.
  OP_ADD = "add"
  # The `supersede` operation token.
  OP_SUPERSEDE = "supersede"
  # The `obsolete` operation token.
  OP_OBSOLETE = "obsolete"
  # The `promote` operation token.
  OP_PROMOTE = "promote"
  # CLI positional argument name for the registry file path.
  ARG_DECISIONS_PATH = "decisions_path"
  # CLI positional argument name for a record's thesis.
  ARG_THESIS = "thesis"
  # CLI positional argument name for `supersede`'s target record id.
  ARG_OLD_ID = "old_id"
  # CLI positional argument name for `obsolete`'s target record id.
  ARG_RECORD_ID = "record_id"
  # CLI positional argument name for `obsolete`'s reason text.
  ARG_REASON = "reason"
  # CLI positional argument name for `promote`'s living-doc path.
  ARG_DOC_PATH = "doc_path"
  # CLI positional argument name for a record's justification prose.
  ARG_JUSTIFICATION = "justification"
  # CLI flag name for the `Origin:` field.
  FLAG_ORIGIN = "--origin"
  # CLI flag name overriding the recorded date.
  FLAG_TODAY = "--today"
  # CLI flag name committing the touched paths after a writing outcome.
  FLAG_COMMIT = "--commit"
  # The result field naming the commit `--commit` made.
  COMMIT = "commit"
  # The commit field's hash entry.
  SHA = "sha"
  # The argparse action of an on/off flag.
  ACTION_STORE_TRUE = "store_true"
  # CLI program name shown in `--help` output.
  PROG = "lazycortex-specs decide"


# ----------------------------------------------------------------------------------------
class _Result:
  """
  Result-dict status tokens returned by every operation in this module.

  Attributes:
    ADDED: A fresh record was written.
    DUPLICATE: A dedup match already existed — nothing was written.
    SUPERSEDED: An older record was marked `superseded-by` its replacement, freshly written or already present.
    OBSOLETED: An existing record was marked `obsolete`.
    PROMOTED: One or more `[!decision]` blocks were transferred out of a living doc.
    NOOP: `promote` found no `[!decision]` blocks — nothing was written.
    REFUSED: The operation was rejected; no mutation happened.
  """

  # A fresh record was written.
  ADDED = "added"
  # A dedup match already existed — nothing was written.
  DUPLICATE = "duplicate"
  # An older record was marked `superseded-by` its replacement, freshly written or already present.
  SUPERSEDED = "superseded"
  # An existing record was marked `obsolete`.
  OBSOLETED = "obsoleted"
  # One or more `[!decision]` blocks were transferred out of a living doc.
  PROMOTED = "promoted"
  # `promote` found no `[!decision]` blocks — nothing was written.
  NOOP = "noop"
  # The operation was rejected; no mutation happened.
  REFUSED = "refused"


DECISIONS_BASENAME = "decisions.md"

# The outcomes that wrote a file, the only ones `--commit` commits after.
_WRITING_OUTCOMES = frozenset({ _Result.ADDED, _Result.SUPERSEDED, _Result.OBSOLETED, _Result.PROMOTED })

# The subject every `--commit` commit carries: the operation and its record id or document stem.
_COMMIT_SUBJECT = "docs(spec-decisions): {op} {target}"

# `spec_role` values a `promote` call is willing to read blocks from — the living docs, and the one copy of the set
# the plugin keeps: `set-stage` reads it to decide which approval transfers `[!decision]` blocks. A CLOSED, named
# set: any OTHER role defaults to candidates-only. Plans are a decomposition of already-accepted decisions and die
# with their feature; reports carry only candidates, never decisions themselves.
LIVING_ROLES = frozenset({ "vision", "design", "bug", "tech", "architecture" })

# The three asset-terminal flags `promote` refuses on, checked against the owning asset's own
# status folder-note — unconditionally, regardless of caller (spec-decisions-design.md
# § on assets outside the automation).
_HALT_FLAGS = ("spec_cancelled", "spec_halted", "spec_released")

# Reverse of the shipped half of `asset_types.folder_map` — maps an on-disk group folder name
# back to its singular `category` axis value; an operator-defined group folder maps to itself,
# the same convention that map follows for a folder named after its own type. `feature` (and
# every other type whose `default_path` is the product root itself) contributes no folder at all,
# so an asset sitting there takes its category from its own `spec_asset_type` instead.
_CATEGORY_FOLDER_TO_KEY = {"changes": "change", "bugs": "bug"}


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class _Context:
  """
  Resolved product/asset placement for a `decisions.md` path or a living doc's own path.

  Attributes:
    content_root: The spec content-root (`spec_content_root`), the base the placement is resolved from
      and from which the settings root used for wikilinks is located.
    product: The product's settings-dict key (e.g. `core`) — the literal header value — or None
      at project level (the content-root itself owns no product).
    category: The singular category axis value (`feature` / `change` / `bug` / operator-defined) —
      named by the group folder the asset sits in, or by the asset's own declared type when it
      sits straight at the product root; None at product and project level, and None for an
      asset whose type is still unjudged.
    slug: The asset's folder slug, or None at product and project level.
    asset_dir: The asset's own folder, or None at product and project level.
  """

  content_root: Path
  product: str | None
  category: str | None
  slug: str | None
  asset_dir: Path | None


def resolve_context(target_path: Path) -> _Context:
  """
  Resolve the product/asset placement of a `decisions.md` path or a living doc's own path.

  A target sitting directly in the spec content-root is project-level; one sitting directly in a
  product's root folder is product-level; one deeper inside a product is asset-level, owned by
  the nearest enclosing folder whose folder-note carries `spec_role: status` — at any depth,
  nested inside another asset or straight at the product root alike. The category comes from the
  group folder holding the asset; an asset at the product root sits in none, so its own declared
  asset type names it instead.

  Args:
    target_path: The `decisions.md` path (may not yet exist) or a living doc's own path; only
      its parent directory is used for resolution.

  Returns:
    The resolved `_Context`.

  Raises:
    ValueError: When the target's parent directory is neither the content-root nor covered by
      any registered product's `spec_path`.
  """
  target_dir = doc_paths.home(target_path.resolve())
  settings_root = spec_paths.find_settings_root(target_dir)
  content_root = spec_paths.spec_content_root(settings_root).resolve()

  # the target sits loose at the content-root itself — project-level, no product at all
  if target_dir == content_root:
    return _Context(content_root = content_root, product = None,
                    category = None, slug = None, asset_dir = None)

  # below the root a product must claim the target — ownership, its segment-wise matching and
  # its longest-`spec_path` tie-break all belong to the resolver, never restated here
  rel_str = target_dir.relative_to(content_root).as_posix()
  best_key, record = resolve_product.effective_record_by_path(settings_root, rel_str)
  best_spec_path = (record or {}).get(_K.SPEC_PATH)

  # guard: no product's spec_path covers the target — caller passed a path outside the catalog
  if best_key is None or not isinstance(best_spec_path, str) or not best_spec_path:
    raise ValueError(f"no product registered whose spec_path covers '{rel_str}'")

  # derive the placement fields shared by both product- and asset-level shells
  remainder = rel_str[len(best_spec_path):].strip("/")

  # target dir IS the product root — product-level, no category/slug
  if not remainder:
    return _Context(content_root = content_root, product = best_key,
                    category = None, slug = None, asset_dir = None)

  # target dir is inside an asset — the nearest status folder-note up to the product root marks it
  product_root = content_root / best_spec_path
  asset_dir = _nearest_asset_dir(target_dir, product_root)
  if asset_dir is not None:
    # the category is the folder the asset sits in; an asset straight at the product root has none
    group_dir = asset_shelves.group_folder(asset_dir)
    category_folder = group_dir.name if group_dir != product_root else None
  else:
    # no status note yet between the target and the product root — read the whole remainder as
    # the not-yet-scaffolded asset's own placement at whatever depth it sits: the last segment
    # is the slug, the one before it the enclosing group folder, and a lone segment is a slug
    # sitting straight at the product root with no folder above it
    parts = remainder.split("/")
    asset_dir = product_root / remainder
    group_dir = asset_shelves.group_folder(asset_dir)
    category_folder = group_dir.name if len(parts) > 1 and group_dir != product_root else None
  category = _CATEGORY_FOLDER_TO_KEY.get(category_folder, category_folder) if category_folder else None

  # an asset straight at the product root sits in no group folder, so the folder names no
  # category — its own status note declares what it is, and that is the pin the registry carries
  if category is None:
    category = _declared_asset_type(asset_dir)
  return _Context(content_root = content_root, product = best_key,
                  category = category, slug = asset_dir.name, asset_dir = asset_dir)


def _declared_asset_type(asset_dir: Path) -> str | None:
  """
  Read the asset type an asset folder's own status note declares.

  Args:
    asset_dir: The asset folder; it need not exist yet.

  Returns:
    The `spec_asset_type` value, or None when the note is absent, carries no type, or carries
    the `unknown` sentinel nobody has resolved yet.
  """
  note = asset_dir / f"{asset_dir.name}.md"

  # guard: a not-yet-scaffolded asset has no note to declare anything
  if not note.is_file():
    return None
  fm_values, _end = flip_gate.parse_frontmatter(note.read_text(encoding = "utf-8"))
  declared = fm_values.get(_K.ASSET_TYPE)

  # guard: an absent, empty or still-unjudged type pins no category
  if not isinstance(declared, str) or declared in ("", _K.TYPE_UNKNOWN):
    return None
  return declared


def _nearest_asset_dir(start: Path, product_root: Path) -> Path | None:
  """
  Find the asset folder owning `start`: the nearest folder, from `start` up to (excluding)
  `product_root`, whose folder-note `<dir>/<dir.name>.md` carries `spec_role: status`.

  Args:
    start: The directory to walk up from (inclusive).
    product_root: The owning product's root; the walk stops before it.

  Returns:
    The asset folder, or None when no status folder-note sits between `start` and the product
    root (or `start` is not under `product_root` at all).
  """
  for candidate in (start, *start.parents):
    # guard: reached the product root, or left its tree, without meeting a status note
    if candidate == product_root or product_root not in candidate.parents:
      return None
    note = candidate / f"{candidate.name}.md"

    # guard: no folder-note here — not an asset boundary
    if not note.is_file():
      continue
    fm_values, _ = flip_gate.parse_frontmatter(note.read_text(encoding = "utf-8"))
    if fm_values.get(_K.SPEC_ROLE) == _K.ROLE_STATUS:
      return candidate
  return None


# ----------------------------------------------------------------------------------------
# File-level lock — O_CREAT | O_EXCL, one per registry file, under the enclosing repo's `.git/`.

# Decision: exclusive `O_CREAT | O_EXCL` create, not a copy of the core staging lock's
# read-then-replace algorithm — read-then-replace leaves a window where two processes both
# consider themselves the holder; an exclusive create never does, so only one process can ever
# hold this lock at a time.

def _git_repo_root(start: Path) -> Path:
  """
  Return the root of the checkout a directory sits in.

  Args:
    start: Any directory inside the checkout.

  Returns:
    The checkout's root, a linked worktree's own root inside one; `start` itself, resolved, outside git.
  """
  return spec_locator.query_checkout_toplevel(start)


def _lock_file_path(decisions_path: Path) -> Path:
  """
  Derive the exclusive lock file path for a `decisions.md` registry file.

  The lock lives in the git directory of the checkout holding the registry — a linked worktree's own git
  directory inside one, never inside the spec content tree, where a file would make the tree dirty and could trip
  the daemon's clean-tree guard — named from a hash of the registry file's own repo-relative path so distinct
  registries never collide. Outside git it lives under `<root>/.git/`.

  Args:
    decisions_path: The `decisions.md` registry file the lock guards.

  Returns:
    The lock file path.
  """
  repo = _git_repo_root(decisions_path.parent)
  target = decisions_path.resolve()

  # a target outside the repo (no plausible caller today, but not a contract violation either)
  # falls back to its own absolute path rather than raising
  try:
    rel_str = str(target.relative_to(repo))
  except ValueError:
    rel_str = str(target)
  digest = hashlib.sha1(rel_str.encode()).hexdigest()[:16]
  return (spec_locator.find_git_dir(repo) or repo / _K.GIT_DIR) / f"lazy-decide-{digest}.lock"


@contextmanager
def _decisions_lock(decisions_path: Path) -> Iterator[None]:
  """
  Hold the exclusive per-registry lock for the duration of a read-count-write sequence.

  Polls with jittered backoff while a live peer holds the lock; a lock file older than
  `_LOCK_MAX_HOLD_SECONDS` is considered abandoned and broken unconditionally (no pid/host probe
  — an `O_CREAT | O_EXCL` lock never records a holder identity, unlike the core staging lock).

  Yields:
    None. The lock is released on exit, including on an exception raised inside the `with` block.

  Raises:
    TimeoutError: When the lock cannot be acquired within `_LOCK_WAIT_SECONDS`.
  """
  lock_path = _lock_file_path(decisions_path)
  lock_path.parent.mkdir(parents = True, exist_ok = True)
  deadline = time.time() + _LOCK_WAIT_SECONDS

  # poll until the exclusive create succeeds, a stale peer is broken, or the deadline passes
  while True:
    try:
      fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
      os.close(fd)
      break
    except FileExistsError:
      pass

    # a lock observed as present a moment ago but gone by the time it's stat'd (raced with its
    # own holder's release) is treated the same as still-contended below, rather than retried
    # instantly — it still waits its turn through the deadline/sleep check instead of spinning
    try:
      age = time.time() - lock_path.stat().st_mtime
    except FileNotFoundError:
      pass
    else:
      # guard: an existing lock older than the max-hold ceiling is abandoned — break it and retry
      if age > _LOCK_MAX_HOLD_SECONDS:
        try:
          lock_path.unlink()
        except FileNotFoundError:
          pass
        continue

    # guard: wait deadline reached without acquiring the lock
    if time.time() >= deadline:
      raise TimeoutError(f"decisions lock busy: {lock_path}")
    time.sleep(random.uniform(_LOCK_POLL_MIN_S, _LOCK_POLL_MAX_S))
  try:
    yield
  finally:
    # best-effort release — a lock already gone (broken by a peer's stale-rule) is not an error
    try:
      lock_path.unlink()
    except FileNotFoundError:
      pass


# ----------------------------------------------------------------------------------------
# Record parsing, formatting, insertion.


def _split(text: str) -> tuple[str, str]:
  """
  Split a `decisions.md` file's full text into its frontmatter block and body.

  Returns:
    `(fm_text, body)` — `fm_text` includes the opening/closing `---` fences.
  """
  _, fm_end = flip_gate.parse_frontmatter(text)
  return text[:fm_end], text[fm_end:]


def _normalize_text(value: str) -> str:
  """
  Reduce a field to the plain text a reader sees, for dedup comparison.

  Returns:
    `value` with every wikilink replaced by what a reader sees, stripped and with internal runs of whitespace
    collapsed to a single space. A `[[target|text]]` link, also in the table-cell form whose separator is
    escaped with a backslash, becomes `text`; a `[[target]]` link without display text becomes the last non-empty
    `/`-separated segment of its target's path, followed by its heading anchor (with `#`) when it carries one, so
    links differing only in anchor stay different (`[[a/b/c]]` reads `c`, `[[a/b/c#H]]` reads `c#H`, `[[#H]]` reads
    `#H`, `[[a/b/]]` reads `b`).
  """

  # a link reads as the text a reader sees: its display text, or, when it has none, the reading of its target
  visible = _LINK_IN_TEXT_RE.sub(
    lambda match: (
      _compute_bare_link_text(match.group(_GROUP_TARGET))
      if match.group(_GROUP_TEXT) is None else match.group(_GROUP_TEXT)
    ),
    value,
  )

  # incidental whitespace never tells two fields apart
  return _WHITESPACE_RUN_RE.sub(_SPACE, visible.strip())


def _compute_bare_link_text(target: str) -> str:
  """
  Return the text a reader sees for a link that carries no display text.

  Args:
    target: The link's target as written, heading anchor included.

  Returns:
    The last non-empty `/`-separated segment of the target's path, followed by the heading anchor with its `#`
    when the target carries one.
  """
  path, mark, anchor = target.partition(_ANCHOR)

  # the last segment that names something, and the anchor, so two links that differ only in their heading never read
  # the same; the terms curator leaves this text when it unwraps a bare link whose target ends in a file name
  last = next(( segment for segment in reversed(path.split(_SLASH)) if segment ), "")
  return f"{last}{mark}{anchor}"


def _dedup_key(thesis: str, body: str) -> str:
  """
  Build the normalized-content key used to detect a repeated decision.

  Args:
    thesis: The record's thesis line (already stripped of `> ` prefixes and the heading marker).
    body: The record's full body text (already stripped of `> ` prefixes and the `Status:` /
      `Date:` / `Origin:` metadata lines).

  Returns:
    A key equal for two records whose thesis + full body are the same modulo whitespace and link markup — the
    `**Supersedes.**` line is never part of the key (spec-decisions-design.md
    § on promoting a living doc's decisions, which consumes the Supersedes command rather than
    storing it), since it is stripped out before this is called.
  """

  # Domain(spec.decisions):
  # # What makes two decisions the same
  # Two records count as the same decision when their thesis and full body agree once incidental
  # whitespace is ignored and every link is read as the text a reader sees — reformatting never
  # creates a duplicate, and two records that actually say something different are never folded
  # together. A link with display text reads as that text, also in the table-cell form whose
  # separator is escaped with a backslash; a link without display text reads as the last
  # non-empty `/`-separated segment of its target, followed by its heading anchor with the `#`
  # when it has one (a link to `docs/terms/streaming writer#Usage` reads `streaming writer#Usage`,
  # a link to a bare heading reads as that heading), so links that differ only in their heading
  # never read the same. That is the same text the terms curator leaves in the document when it rejects
  # a term and unwraps a bare link to a file, and when it moves a bare link onto another term it
  # gives the link the words it showed as display text. A writer or the terms curator may
  # turn a term into a link in one copy of a decision (the callout in the document) and not in
  # the other (the registry record); the link must not make a re-promoted decision look new and
  # create a duplicate record, so a rejected or retargeted term link in one copy still matches
  # the other copy.
  # A record's note about which earlier decision it replaces plays no part in this comparison:
  # that note describes a relationship between two decisions, not the substance of either one.

  return "\x00".join(_normalize_text(v) for v in (thesis, body))


def _protected_boundary_line(lines: list[str]) -> int:
  """
  Locate the line index where registry CONTENT ends and a foreign protected section begins.

  Shared by `_insert_record` (the insertion boundary) and `_parse_records` (so a trailing
  protected section is never swept into the last record's parsed body).

  Args:
    lines: The registry body's lines (via `spec_frontmatter.split_lines`).

  Returns:
    The line index of the first H1 heading whose next non-blank line is a `#protected/` tag, or
    `len(lines)` when no such section exists.
  """

  # scan every H1 heading in order; the first one whose next non-blank line is a `#protected/`
  # tag marks the boundary
  fenced = spec_frontmatter.fenced_lines(lines)
  i = 0
  while i < len(lines):
    # a heading quoted inside a record's code fence is content, never a section boundary
    if not fenced[i] and re.match(r"^#\s", lines[i]):
      j = i + 1
      while j < len(lines) and not lines[j].strip():
        j += 1
      if j < len(lines) and lines[j].startswith(_K.TAG_PROTECTED):
        return i
    i += 1
  return len(lines)


def _parse_records(body: str) -> list[dict]:
  """
  Parse every `## D-NNN — <thesis>` record out of a `decisions.md` body.

  Args:
    body: The registry file's body text (post-frontmatter).

  Returns:
    A list of dicts, document order, each carrying `number`, `thesis`, `status`, `date`,
    `origin`, `body` (the full body text below `Origin:`, verbatim, trailing blank lines
    trimmed).
  """
  lines = spec_frontmatter.split_lines(body)
  content_end = _protected_boundary_line(lines)
  fenced = spec_frontmatter.fenced_lines(lines)
  headings = [(i, m) for i in range(content_end)
              if not fenced[i] and (m := _HEADING_RE.match(lines[i])) is not None]
  records = []

  # each record's chunk runs from its own heading to the next record's heading, or the content
  # boundary (whichever ends the registry's own content first)
  for idx, (line_no, m) in enumerate(headings):
    next_line_no = headings[idx + 1][0] if idx + 1 < len(headings) else content_end
    meta_lines = lines[line_no + 1:next_line_no]

    # the header lines under the heading carry `Status:`, `Date:` and `Origin:`; each one sets its
    # own field, and a field the record omits stays empty
    status = date = origin = ""
    body_start = 0
    for k, ln in enumerate(meta_lines):
      status_m = re.match(r"^Status:\s*(.*)$", ln)
      date_m = re.match(r"^Date:\s*(.*)$", ln)
      origin_m = re.match(r"^Origin:\s*(.*)$", ln)
      if status_m:
        status = status_m.group(1).strip()
      elif date_m:
        date = date_m.group(1).strip()
      elif origin_m:
        origin = origin_m.group(1).strip()
        body_start = k + 1

        # the `Origin:` line closes the header — a later line opening with a header word is body
        break

    # the body starts after the blank line separating it from the Origin metadata line
    while body_start < len(meta_lines) and not meta_lines[body_start].strip():
      body_start += 1
    body_lines = meta_lines[body_start:]
    while body_lines and not body_lines[-1].strip():
      body_lines.pop()
    records.append({
        _K.NUMBER: int(m.group(1)),
        _K.THESIS: m.group(2).strip(),
        _K.STATUS: status,
        _K.DATE: date,
        _K.ORIGIN: origin,
        _K.BODY: "\n".join(body_lines),
    })
  return records


def _next_number(body: str) -> int:
  """
  Compute the next free `D-NNN` number within one registry body.

  Returns:
    `max(existing) + 1`, or `1` when the body carries no records yet. A record heading quoted
    inside a code fence is not a record.
  """
  nums = [ record[_K.NUMBER] for record in _parse_records(body) ]
  return (max(nums) + 1) if nums else 1


def _format_record(number: int, thesis: str, body: str, *, origin: str, today: str) -> str:
  """
  Render one decision record's markdown text (no trailing newline).

  Args:
    number: The record's `D-NNN` integer.
    thesis: The record's thesis line.
    body: The record's full body text, verbatim. Never carries a `**Supersedes.**` line — that
      command line is consumed by `promote`, not stored (spec-decisions-design.md
      § on promoting a living doc's decisions, which consumes the Supersedes command rather than
      storing it).
    origin: The `Origin:` line value.
    today: The `Date:` line value.

  Returns:
    The `## D-NNN — <thesis>` block with its `Status` / `Date` / `Origin` lines followed by
    `body` byte-for-byte.
  """
  return (
      f"## D-{number:03d} — {thesis}\n"
      "Status: active\n"
      f"Date: {today}\n"
      f"Origin: {origin}\n"
      "\n"
      f"{body}"
  )


def _set_status(body: str, number: int, new_status: str) -> tuple[str, bool]:
  """
  Rewrite the `Status:` line of one existing record — the only line a record may ever change.

  Returns:
    `(new_body, changed)` — `changed` is False (body returned unmodified) when the record or its
    `Status:` line could not be located. A record heading quoted inside a code fence is not the
    record.
  """

  # Domain(spec.decisions):
  # # A decision record's lifecycle
  # A record starts out active. Later it may be marked obsolete, carrying the reason it no
  # longer applies, or marked as superseded, carrying a link to the record that replaces it.
  # The mark is the record's current status and nothing guards it: a later mark replaces an earlier
  # one, so a superseded record can still be marked obsolete and the reverse. The record itself
  # is never removed from the registry — it stays as history, just no longer read as the live
  # word on the subject.

  # the record's own heading line — a copy quoted inside a code fence is content, never the record
  lines = spec_frontmatter.split_lines(body, keepends = True)
  fenced = spec_frontmatter.fenced_lines(lines)
  head = next(( idx for idx, row in enumerate(lines)
                if not fenced[idx] and row.startswith(f"## D-{number:03d} — ") ), None)

  # guard: no such record in this body
  if head is None:
    return body, False
  after = sum(len(row) for row in lines[:head + 1])
  status_m = re.search(r"(?m)^Status:.*$", body[after:])

  # guard: record found but malformed — no Status line to rewrite
  if status_m is None:
    return body, False
  start = after + status_m.start()
  end = after + status_m.end()
  return body[:start] + f"Status: {new_status}" + body[end:], True


def _insert_record(body: str, record_text: str) -> str:
  """
  Insert a formatted record at the end of the CONTENT, before a `#protected/`-tagged H1 section.

  The record lands after the existing records and ahead of any `#protected/`-tagged H1 section,
  or at the end of the body when no such section exists. A protected section is left untouched.

  Args:
    body: The registry file's body text (everything after the frontmatter, including its own
      title header).
    record_text: The new record's rendered text (no leading/trailing blank lines).

  Returns:
    The updated body text, newline-terminated.
  """
  lines = spec_frontmatter.split_lines(body)
  insert_at = _protected_boundary_line(lines)

  # trim trailing blank lines directly above the insertion point so the new record sits flush
  trim_end = insert_at
  while trim_end > 0 and not lines[trim_end - 1].strip():
    trim_end -= 1

  # assemble: existing content, one blank separator, the new record, then (when something
  # follows, e.g. a protected section) another blank separator and the untouched tail
  after = lines[insert_at:]
  assembled = lines[:trim_end]
  if assembled:
    assembled.append("")
  assembled.extend(spec_frontmatter.split_lines(record_text))
  if after:
    assembled.append("")
    assembled.extend(after)
  return "\n".join(assembled) + "\n"


def _new_file_shell(decisions_path: Path) -> tuple[str, str]:
  """
  Build the frontmatter + header body for a `decisions.md` file that does not exist yet.

  Args:
    decisions_path: The registry file's target path (used only to resolve product/asset context).

  Returns:
    `(fm_text, body)` per spec-decisions-design.md §§ on the record layout and the frontmatter
    shape.
  """
  ctx = resolve_context(decisions_path)
  fm_lines = ["---", "spec_role: decisions", "wiki_pinned_topics:",
              "  - wiki/doc-kind/decisions"]

  # project-level registries carry no product pin — there is no product above the content-root
  if ctx.product is not None:
    fm_lines.append(f"  - wiki/product/{ctx.product}")
  if ctx.category is not None:
    fm_lines.append(f"  - wiki/category/{ctx.category}")

  # the registry never carries a stage, so no matcher ever claims it — the type's own seed is
  # the only paint it will ever have, and it has to be written here rather than by the scaffold
  if (paint := spec_doc_types.icon_color(
      spec_paths.find_settings_root(decisions_path.resolve().parent), _DECISIONS_TYPE, ctx.product)):
    fm_lines.append(f"iconize_icon: {paint[0]}")
    if paint[1]:
      fm_lines.append(f'iconize_color: "{paint[1]}"')
  fm_lines.append("---")
  fm_text = "\n".join(fm_lines) + "\n"

  # asset-level carries the slug segment in the title; product-level the product key; the
  # project-level registry has neither and takes the fixed word "project"
  if ctx.slug is not None:
    header = f"# {ctx.slug} — decisions\n"
  else:
    header = f"# {ctx.product or 'project'} — decisions\n"
  return fm_text, header


def _self_link(decisions_path: Path, record_id: str, thesis: str, settings_root: Path) -> str:
  """
  Build a path-qualified, display-carrying wikilink to a record within a registry file.

  Args:
    decisions_path: The registry file holding the record.
    record_id: The record's `D-NNN` identifier.
    thesis: The record's thesis, shown in the link anchor.
    settings_root: Dir holding `.claude/lazy.settings.json` — the vault root.

  Returns:
    `[[<target>#D-NNN — thesis|D-NNN]]`, the target per `spec_paths.build_wikilink_target`.
  """
  return f"[[{spec_paths.build_wikilink_target(decisions_path, settings_root)}#{record_id} — {thesis}|{record_id}]]"


def _parse_id(record_id: str) -> int:
  """
  Parse a `D-NNN` token into its bare integer.

  Returns:
    The integer number.

  Raises:
    ValueError: When `record_id` does not match the `D-NNN` shape.
  """
  m = re.match(r"^D-(\d{3,})$", record_id.strip())

  # guard: malformed id token
  if m is None:
    raise ValueError(f"invalid decision id: {record_id!r}")
  return int(m.group(1))


# ----------------------------------------------------------------------------------------
# Public operations.

def add(decisions_path: Path, thesis: str, body: str, *,
        origin: str = "—", today: str | None = None) -> dict:
  """
  Write a fresh decision record, or return the existing one on a dedup match.

  Lazily creates `decisions_path` (with its own frontmatter + header) on the first record written
  into it.

  Guarantees:
    - Concurrent callers never allocate the same `D-NNN` number.
    - The record's body text is written exactly as given — never rewritten, summarized, or
      reduced to a subset of its own fields.
    - A foreign `#protected/<owner>/...` H1 section already in the registry file is preserved
      byte-for-byte and never treated as registry content: no record is written into it and its
      text is never read as part of a record.

  Args:
    decisions_path: The registry file's path (asset-level or product-level; need not exist yet).
    thesis: The record's thesis line.
    body: The record's full body text, verbatim — everything below the `Origin:` line, byte-
      preserved from its source (a `[!decision]` block's own content, or the justification
      prose a manual `add`/`supersede` CLI call passed). Never rewritten,
      summarized, or reduced to a subset of its own fields.
    origin: The `Origin:` line value — a qualified+display wikilink, or `—` for a manual record
      with no source document.
    today: Optional ISO date pinned into the `Date:` line; defaults to the current UTC date.

  Returns:
    `{"status": "added", "id", "file"}` on a fresh write, or `{"status": "duplicate", "id",
    "file"}` when an existing record already carries the same normalized thesis + body.

  Raises:
    TimeoutError: The registry's exclusive lock could not be acquired in time.
    ValueError: `decisions_path` needs to be lazily created and its parent directory isn't
      covered by any registered product's `spec_path`.
  """
  today_str = flip_gate.effective_today(today)

  # Contract:
  # Concurrent callers never allocate the same `D-NNN` number — the whole
  # read-count-write sequence below runs under the registry's own exclusive lock

  # read the current file (or its lazy shell) inside the lock, so the count below is never stale
  with _decisions_lock(decisions_path):
    if decisions_path.is_file():
      fm_text, existing_body = _split(spec_paths.read_text(decisions_path))

      # a decisions.md with no parseable frontmatter (fm_end == 0) still needs its canonical
      # shell — prepend fresh frontmatter + header rather than writing a still-headerless file
      if not fm_text:
        fm_text, header = _new_file_shell(decisions_path)
        existing_body = header + existing_body
    else:
      fm_text, existing_body = _new_file_shell(decisions_path)

    # a fresh record never lands on top of one that already says the same thing
    existing = _parse_records(existing_body)
    key = _dedup_key(thesis, body)
    dup = next(
        (r for r in existing if _dedup_key(r[_K.THESIS], r[_K.BODY]) == key), None,
    )

    # an existing record already carries this exact content — report the duplicate, write nothing
    if dup is not None:
      return {_K.STATUS: _Result.DUPLICATE, _K.ID: f"D-{dup[_K.NUMBER]:03d}",
              _K.FILE: str(decisions_path)}

    # Contract:
    # The record's body text is written exactly as given — never rewritten, summarized, or
    # reduced to a subset of its own fields before it lands in the registry file.

    # Contract:
    # A foreign `#protected/<owner>/...` H1 section already in the registry file — owned by
    # another plugin — is preserved byte-for-byte and never treated as registry content: no
    # record is written into it and its text is never read as part of a record.

    # no dedup match — allocate the next number and write the record
    number = _next_number(existing_body)
    record_text = _format_record(number, thesis, body, origin = origin, today = today_str)
    new_body = _insert_record(existing_body, record_text)
    spec_paths.write_text_atomic(decisions_path, fm_text + new_body)
  return {_K.STATUS: _Result.ADDED, _K.ID: f"D-{number:03d}", _K.FILE: str(decisions_path)}


def _write_status(decisions_path: Path, number: int, new_status: str) -> bool:
  """
  Rewrite one existing record's `Status:` line under the registry file's exclusive lock.

  Returns:
    True when the record was found and its `Status:` line rewritten; False when the file or the
    record does not exist.
  """
  # guard: registry file doesn't exist — nothing to update
  if not decisions_path.is_file():
    return False
  with _decisions_lock(decisions_path):
    fm_text, body = _split(spec_paths.read_text(decisions_path))
    new_body, changed = _set_status(body, number, new_status)

    # guard: no such record — nothing written
    if not changed:
      return False
    spec_paths.write_text_atomic(decisions_path, fm_text + new_body)
  return True


def supersede(decisions_path: Path, old_id: str, thesis: str, body: str, *,
              origin: str = "—", today: str | None = None) -> dict:
  """
  Mark an older record `superseded-by` its replacement in the same registry file.

  The replacement is a newly written record, or the existing record the content already matches; the older record
  is marked `superseded-by` the replacement in either case.

  Guarantees:
    - On success the older record is always marked `superseded-by` its replacement, whether the
      replacement was freshly written or is an existing record the content dedup-matched.
    - A record never supersedes itself: when the replacing content dedups onto the superseded
      record, the call returns `refused` and the older record stays unchanged.

  Args:
    decisions_path: The registry file's path.
    old_id: The `D-NNN` token of the record being superseded — must already exist in this file.
    thesis: The new record's thesis line.
    body: The new record's full body text, verbatim (see `add`'s own `body` parameter).
    origin: The new record's `Origin:` line value.
    today: Optional ISO date pinned into the new record's `Date:` line.

  Returns:
    `{"status": "superseded", "old_id", "new_id"}` on success, or `{"status": "refused",
    "reason"}` when `old_id` does not exist in this file or the replacing content is the superseded record itself.

  Raises:
    ValueError: `old_id` isn't a `D-NNN` token, or (via `add`) `decisions_path` needs lazy
      creation and its parent isn't covered by any registered product.
    TimeoutError: The registry's exclusive lock could not be acquired in time.
  """
  old_number = _parse_id(old_id)
  existing = (
    _parse_records(_split(decisions_path.read_text(encoding = "utf-8"))[1]) if decisions_path.is_file() else []
  )

  # guard: the record being superseded must already exist
  if not any(r[_K.NUMBER] == old_number for r in existing):
    return {_K.STATUS: _Result.REFUSED, _K.REASON: f"no such record: D-{old_number:03d}"}

  # the replacing record is written through `add`, which owns dedup/lock/lazy-create; a dedup hit
  # names the record that already says the same thing, and that record is the replacement
  new_id = add(decisions_path, thesis, body, origin = origin, today = today)[_K.ID]

  # Contract:
  # A record never supersedes itself: when the replacing content dedups onto the superseded
  # record, the call returns `refused` and the older record stays unchanged.

  # guard: the replacing content is the superseded record itself — nothing replaces it
  if new_id == f"D-{old_number:03d}":
    return {_K.STATUS: _Result.REFUSED, _K.REASON: f"D-{old_number:03d} cannot supersede itself"}

  # Contract:
  # On success the older record is always marked `superseded-by` its replacement, whether the
  # replacement was freshly written or is an existing record the content dedup-matched.

  # the vault root the replacement's link is built against, found from the registry's own placement
  settings_root = spec_paths.find_settings_root(resolve_context(decisions_path).content_root)

  # the link anchors on the replacement's stored heading — a dedup match ignores whitespace, so the
  # caller's spelling of the thesis may differ from the heading the anchor has to name
  new_number = _parse_id(new_id)
  records = _parse_records(_split(spec_paths.read_text(decisions_path))[1])
  stored_thesis = next(r[_K.THESIS] for r in records if r[_K.NUMBER] == new_number)

  # the old record is stamped on a fresh write and on a dedup hit alike — a record created by a
  # plain `add` never carried the link, so skipping the stamp would leave the old one active
  _write_status(decisions_path, old_number,
                f"superseded-by {_self_link(decisions_path, new_id, stored_thesis, settings_root)}")
  return {_K.STATUS: _Result.SUPERSEDED, _K.OLD_ID: f"D-{old_number:03d}", _K.NEW_ID: new_id}


def obsolete(decisions_path: Path, record_id: str, reason: str) -> dict:
  """
  Mark an existing record `obsolete — <reason>`.

  Args:
    decisions_path: The registry file's path.
    record_id: The `D-NNN` token of the record to mark.
    reason: The human-readable reason folded into the `Status:` line.

  Returns:
    `{"status": "obsoleted", "id"}` on success, or `{"status": "refused", "reason"}` when the
    record does not exist.

  Raises:
    ValueError: `record_id` isn't a `D-NNN` token.
    TimeoutError: The registry's exclusive lock could not be acquired in time.
  """
  number = _parse_id(record_id)

  # guard: no such record
  if not _write_status(decisions_path, number, f"obsolete — {reason}"):
    return {_K.STATUS: _Result.REFUSED, _K.REASON: f"no such record: D-{number:03d}"}
  return {_K.STATUS: _Result.OBSOLETED, _K.ID: f"D-{number:03d}"}


# ----------------------------------------------------------------------------------------
# `promote` — transfer `[!decision]` blocks out of a living doc's body.


def _find_decision_blocks(body: str) -> list[dict]:
  """
  Locate every `[!decision]` blockquote in a document body, skipping fenced code and any H1
  section whose first non-blank content line is a `#protected/...` or `#expert/...` tag.

  Args:
    body: The document's body text (post-frontmatter).

  Returns:
    A list of dicts, document order, each carrying `thesis`, `start`/`end` (line-index range,
    half-open), and `raw_lines` (the block's own lines, including the leading `> `).
  """

  # set up the scan state before the single forward pass below
  lines = spec_frontmatter.split_lines(body)
  n = len(lines)
  blocks: list[dict] = []
  in_fence = False
  skip_section = False
  i = 0

  # single forward pass: toggle fence state, refresh the current section's skip flag at every
  # H1 boundary, and collect `[!decision]` blocks only while neither guard is active
  while i < n:
    line = lines[i]
    if line.strip().startswith("```"):
      in_fence = not in_fence
      i += 1
      continue
    if not in_fence and re.match(r"^#\s", line):
      j = i + 1
      while j < n and not lines[j].strip():
        j += 1
      tag = lines[j].strip() if j < n else ""
      skip_section = tag.startswith((_K.TAG_PROTECTED, _K.TAG_EXPERT))
      i += 1
      continue
    if not in_fence and not skip_section:
      m = _DECISION_OPEN_RE.match(line)
      if m:
        # a block runs through every following `>`-prefixed line, EXCEPT one that opens a new
        # callout (`> [!...]`) — two decision blocks with no blank line between them must not
        # merge into one
        j = i + 1
        while j < n and lines[j].startswith(">") and not _CALLOUT_HEAD_RE.match(lines[j]):
          j += 1
        blocks.append({_K.THESIS: m.group(1).strip(), _K.START: i, _K.END: j,
                       _K.RAW_LINES: lines[i:j]})
        i = j
        continue
    i += 1
  return blocks


def _split_supersedes_and_body(raw_lines: list[str]) -> tuple[str, list[str]]:
  """
  Split a `[!decision]` block's own content, `> `-prefix stripped, into the `**Supersedes.**`
  command (if any) and the remaining body lines.

  Args:
    raw_lines: The block's own lines including the leading `[!decision]` line, each prefixed
      `> `.

  Returns:
    `(supersedes, body_lines)` — `supersedes` is the command's value, or empty string when the
    block carries none; `body_lines` is every remaining content line, verbatim.
  """

  # strip the `[!decision]` opening line and every remaining line's `> ` blockquote prefix
  content = [ln[2:] if ln.startswith("> ") else ln.lstrip(">") for ln in raw_lines[1:]]
  supersedes = ""
  body_lines = []
  for ln in content:
    m = _SUPERSEDES_LINE_RE.match(ln)
    if m:
      # the command line itself is excluded from the body regardless of position or repeats
      if not supersedes:
        supersedes = m.group(1).strip()
      continue
    body_lines.append(ln)
  return supersedes, body_lines


def _doc_title_line(body: str) -> str:
  """
  Return a living doc's own `<Title> — <role>` title text (the H1 line's content, sans `# `).

  Returns:
    The title text, or empty string when the body carries no leading H1.
  """
  for line in body.splitlines():
    m = re.match(r"^#\s+(.+)$", line)
    if m:
      return m.group(1).strip()

    # guard: first non-blank, non-heading line — no title present
    if line.strip():
      break
  return ""


def _resolve_supersedes_link(text: str, settings_root: Path) -> tuple[Path | None, int | None]:
  """
  Parse a `**Supersedes.**` field's wikilink into the target registry file + record number.

  Args:
    text: The field's value, expected to be a `[[<path>#D-NNN ...]]` wikilink.
    settings_root: Dir holding `.claude/lazy.settings.json` — the vault root.

  Returns:
    `(target_path, number)`, or `(None, None)` when `text` doesn't match the expected wikilink
    shape.
  """
  m = _WIKILINK_RE.match(text.strip())

  # guard: not a recognizable `[[<path>#D-NNN ...]]` link
  if m is None:
    return None, None
  return (spec_paths.resolve_wikilink(m.group(1), settings_root).resolve(),
          int(m.group(2)))


def promote_refusal(doc_path: Path) -> str | None:
  """
  Report why transferring a document's `[!decision]` blocks would be refused, without writing anything.

  Owns the decision registry's refusal rule for a transfer. Callers that must know the outcome before acting,
  such as a stage change that precedes the transfer, ask this first.

  Guarantees:
    - Writes nothing to disk.
    - A transfer attempted for the same document is refused if and only if this returns a reason.

  Args:
    doc_path: The document's path.

  Returns:
    The human-readable refusal reason, or `None` when the transfer would be accepted.

  Raises:
    ValueError: The document's own directory isn't covered by any registered product's `spec_path`.
  """

  # Contract:
  # A transfer of the document's decisions is refused if and only if this function returns a reason.
  # Every condition that refuses a transfer MUST be decided here, so that a caller asking first
  # sees exactly the outcome the transfer will have.

  # guard: doc must exist
  if not doc_path.is_file():
    return f"no such doc: {doc_path}"

  # Domain(spec.decisions):
  # # Decisions can only be promoted out of a living document
  # A decision only enters the registry when it comes from a document that still tracks the
  # feature it concerns: a vision, a design, a bug report, a piece of tech work, or an
  # architecture write-up. A vision's decisions are about goals and scope. A plan merely
  # breaks an already-accepted decision into tasks and disappears with
  # the feature it belongs to, so it is never itself a source. A report only ever carries
  # candidate decisions still under discussion, never ones that were actually made, so it is
  # never a source either.

  # only a living doc (the closed `LIVING_ROLES` set) is a legal source for a promote call
  fm_values, _fm_end = flip_gate.parse_frontmatter(spec_paths.read_text(doc_path))
  role = fm_values.get(_K.SPEC_ROLE, "")

  # guard: only living docs are a source for promoted decisions — plans decompose already-accepted
  # decisions and reports carry only candidates (spec-decisions-design.md § on candidates sourced
  # from reports)
  if role not in LIVING_ROLES:
    return f"spec_role '{role}' is not a living doc ({'/'.join(sorted(LIVING_ROLES))})"

  # Domain(spec.decisions):
  # # No new decisions on a closed asset
  # An asset that has been cancelled, halted, or already released is considered closed: nothing
  # further is decided about it. Moving the decisions a document of such an asset holds into the
  # registry is refused outright rather than silently applied, whoever asks for it and however
  # it is triggered. The refusal covers that transfer only: writing, replacing or retiring a
  # registry record directly is not checked against the asset's state.

  # a product-level doc has no owning asset and so no terminal/halt flags to check at all; an
  # asset-level doc's owning asset gates every promote call regardless of who invoked it (auto on
  # approve, or a manual /lazy-spec.record-decision promote)
  ctx = resolve_context(doc_path)
  if ctx.asset_dir is not None:
    status_note = ctx.asset_dir / f"{ctx.slug}.md"
    if status_note.is_file():
      note_fm, _ = flip_gate.parse_frontmatter(status_note.read_text(encoding = "utf-8"))
      for flag in _HALT_FLAGS:
        # guard: the owning asset carries a terminal/halt flag — refuse the whole call
        if flip_gate.is_true(note_fm, flag):
          return f"asset flag {flag} is true"

  # every guard passed: the registry accepts the transfer
  return None


def promote(doc_path: Path, *, today: str | None = None) -> dict:
  """
  Transfer every `[!decision]` block in a living doc's body into its sibling `decisions.md`.

  Refuses (no mutation) when `doc_path` doesn't exist, when the doc's `spec_role` is not one of
  `vision` / `design` / `bug` / `tech` / `architecture`, or — for an asset-level doc — when the owning
  asset's status folder-note currently carries `spec_cancelled` / `spec_halted` / `spec_released`
  as true. Each transferred block is replaced in the doc with a self-describing reference line —
  the wikilink to its new (or dedup-matched existing) record followed by the thesis, with a
  terminal period added when the thesis carries no terminal punctuation of its own; a block whose
  normalized thesis + full body already matches an existing record contributes no new record —
  only its own reference-line replacement, making a repeat approve idempotent.

  Guarantees:
    - Every outcome dict — refused, noop, or promoted — carries both `records` and
      `touched_paths`, each `[]` when not applicable.
    - Promoting the same document a second time performs no duplicate work: a block whose
      thesis and body already match an existing record writes no new record.
    - Two `[!decision]` blocks with no blank line between them are never merged into one record.
    - A `[!decision]` block inside a foreign `#protected/...` or `#expert/...` H1 section is never
      transferred.
    - Each transferred block's content, apart from its `**Supersedes.**` command line, reaches its
      record verbatim and in source order.

  Args:
    doc_path: The living doc's path.
    today: Optional ISO date pinned into any freshly written record's `Date:` line.

  Returns:
    `{"status": "promoted", "touched_paths", "records"}` on a transfer, `{"status": "noop",
    "touched_paths": [], "records": []}` when the doc carries no `[!decision]` blocks, or
    `{"status": "refused", "reason", "touched_paths": [], "records": []}` when the doc is missing
    or the role / asset-flag guard rejects the call.

  Raises:
    ValueError: The doc's own directory isn't covered by any registered product's `spec_path`.
    TimeoutError: A registry's exclusive lock could not be acquired in time.
  """

  # Contract:
  # Every returned dict — refused, noop, or promoted — carries both `records` and
  # `touched_paths`, so a caller (e.g. lazy-spec.set-stage) can read `result["touched_paths"]`
  # unconditionally without branching on `status` first

  # guard: the registry will not accept this doc's transfer — refuse with no mutation
  if (reason := promote_refusal(doc_path)) is not None:
    return {_K.STATUS: _Result.REFUSED, _K.REASON: reason, _K.TOUCHED_PATHS: [], _K.RECORDS: []}

  # the doc's text and placement feed the transfer below
  text = spec_paths.read_text(doc_path)
  _fm_values, fm_end = flip_gate.parse_frontmatter(text)
  ctx = resolve_context(doc_path)

  # Contract:
  # Two `[!decision]` blocks with no blank line between them are never merged into one record —
  # each becomes its own.

  # Contract:
  # A `[!decision]` block inside a foreign `#protected/...` or `#expert/...` H1 section is never
  # transferred — such a section is owned by another plugin or by a review cycle, and its content
  # is never read as this document's own decision content.

  # find every transferable block before touching anything on disk
  body = text[fm_end:]
  blocks = _find_decision_blocks(body)

  # guard: nothing to promote — no mutation, no touched paths
  if not blocks:
    return {_K.STATUS: _Result.NOOP, _K.TOUCHED_PATHS: [], _K.RECORDS: []}

  # the doc's own title line becomes every new record's Origin display text
  decisions_path = doc_paths.locate(doc_paths.home(doc_path), DECISIONS_BASENAME)
  settings_root = spec_paths.find_settings_root(ctx.content_root)
  origin_link = (f"[[{spec_paths.build_wikilink_target(doc_path, settings_root)}"
                 f"|{_doc_title_line(body) or doc_path.stem}]]")
  touched: set[str] = set()
  records: list[dict] = []
  lines = spec_frontmatter.split_lines(body)

  # Contract:
  # Promoting the same document a second time performs no duplicate work — a block whose
  # thesis and body already match an existing record writes no new record, so a repeat call
  # is safe to retry.

  # Contract:
  # Every content line of a transferred block that is not itself a `**Supersedes.**` command
  # reaches its record unmodified and in source order — a block's body is copied verbatim, never
  # reconstructed from a parsed subset of its own fields.

  # process blocks in reverse document order so earlier line-range replacements never shift the
  # indices of blocks still to be processed
  for blk in sorted(blocks, key = lambda b: b[_K.START], reverse = True):
    supersedes, block_body_lines = _split_supersedes_and_body(blk[_K.RAW_LINES])
    thesis = blk[_K.THESIS]

    # trim only the leading/trailing blank padding a source block may carry — every content
    # line in between is preserved exactly, verbatim, minus its `> ` prefix
    while block_body_lines and not block_body_lines[0].strip():
      block_body_lines.pop(0)
    while block_body_lines and not block_body_lines[-1].strip():
      block_body_lines.pop()

    # the record itself is written through `add`, which owns dedup/lock/lazy-create
    result = add(decisions_path, thesis, "\n".join(block_body_lines),
                 origin = origin_link, today = today)
    record_id = result[_K.ID]
    touched.add(result[_K.FILE])

    # a new record contributes to the result AND applies its own Supersedes command exactly
    # once, on the write that created it — a repeat/dedup hit must not re-stamp Status again
    if result[_K.STATUS] == _Result.ADDED:
      records.append({_K.ID: record_id, _K.THESIS: thesis})
      if supersedes:
        target_path, old_number = _resolve_supersedes_link(supersedes, settings_root)
        if target_path is not None and old_number is not None:
          if _write_status(target_path, old_number,
                           f"superseded-by {_self_link(decisions_path, record_id, thesis, settings_root)}"):
            touched.add(str(target_path))

    # the block's own lines are replaced in-place with a self-describing reference line — the
    # record link plus the visible thesis: this code cannot judge which prose owns the decision,
    # so the line must read on its own until the writer weaves it in (markdown-expert-signals canon)
    tail = "" if thesis.endswith(( ".", "!", "?", "…" )) else "."
    lines = [*lines[:blk[_K.START]],
             f"{_self_link(decisions_path, record_id, thesis, settings_root)} — {thesis}{tail}",
             *lines[blk[_K.END]:]]

  # write the doc back once, after every block has been replaced
  new_body = "\n".join(lines)
  if body.endswith("\n") and not new_body.endswith("\n"):
    new_body += "\n"
  spec_paths.write_text_atomic(doc_path, text[:fm_end] + new_body)
  touched.add(str(doc_path))
  return {_K.STATUS: _Result.PROMOTED, _K.TOUCHED_PATHS: sorted(touched), _K.RECORDS: records}


# ----------------------------------------------------------------------------------------
# CLI

def _commit(args: argparse.Namespace, result: dict) -> dict[str, str | None]:
  """
  Commit exactly the paths a writing `decide` outcome touched, in one commit.

  Commits what the operation wrote under the `docs(spec-decisions): <op> <target>` subject and reports whether a
  commit was made or there was nothing to commit.

  Args:
    args: The parsed command line of the operation that just ran.
    result: The operation's result dict, whose status is a writing outcome.

  Returns:
    `{"status": "committed" | "nothing-to-commit", "sha": <commit hash or None>}`.

  Raises:
    subprocess.CalledProcessError: The commit fails.
  """
  target_path = ( args.doc_path if args.op == _K.OP_PROMOTE else args.decisions_path ).resolve()

  # the touched paths and the subject's target: the registry and its record for a record operation, the
  # primitive's own touched paths and the document's stem for a promote
  if args.op == _K.OP_PROMOTE:
    paths = list(result[_K.TOUCHED_PATHS])
    target = target_path.stem
  else:
    paths = [ str(target_path) ]
    target = result[_K.OLD_ID] if args.op == _K.OP_SUPERSEDE else result[_K.ID]

  # one commit of exactly those paths under the runtime's identity
  done = note_commit.commit_paths(flip_gate.repo_root(target_path.parent), paths,
                                  subject = _COMMIT_SUBJECT.format(op = args.op, target = target))
  return { _K.STATUS: done.status, _K.SHA: done.sha }


def main(argv: list[str]) -> int:
  """
  Run one `decide` operation from the command line, printing the result as JSON.

  Every operation accepts `--commit`. With it, an `added` / `superseded` / `obsoleted` / `promoted` result also
  carries a `commit` field `{status, sha}` and the touched paths are committed in one commit. A `refused`,
  `duplicate` or `noop` result commits nothing and carries no `commit` field. Without the flag nothing is
  committed.

  Guarantees:
    - For a command line that parses and a run that completes, the exit code names the outcome for every
      process that subprocesses this CLI: 0 on any non-refused status, 1 on "refused".
    - A command line that does not parse exits 2, and a registry lock timeout is not translated into an
      exit code.

  Args:
    argv: Subcommand argv tail (the operation name plus its own arguments).

  Returns:
    Exit code: `0` on success (including a dedup `duplicate` outcome), `1` on a refusal.

  Raises:
    SystemExit: With code `2`, raised by `argparse` itself on missing/invalid arguments.
    TimeoutError: A registry's exclusive lock could not be acquired in time — not caught here,
      since it names an operational failure rather than a business refusal `ValueError` covers.
    subprocess.CalledProcessError: With `--commit`, the commit of a writing outcome fails.
  """
  parser = argparse.ArgumentParser(prog = _K.PROG)
  sub = parser.add_subparsers(dest = _K.OP, required = True)

  # `add <decisions_path> <thesis> <justification> [--origin] [--today]`
  p_add = sub.add_parser(_K.OP_ADD)
  p_add.add_argument(_K.ARG_DECISIONS_PATH, type = Path)
  p_add.add_argument(_K.ARG_THESIS)
  p_add.add_argument(_K.ARG_JUSTIFICATION)
  p_add.add_argument(_K.FLAG_ORIGIN, default = "—")
  p_add.add_argument(_K.FLAG_TODAY, default = None)
  p_add.add_argument(_K.FLAG_COMMIT, action = _K.ACTION_STORE_TRUE)

  # `supersede <decisions_path> <old_id> <thesis> <justification> [--origin] [--today]`
  p_sup = sub.add_parser(_K.OP_SUPERSEDE)
  p_sup.add_argument(_K.ARG_DECISIONS_PATH, type = Path)
  p_sup.add_argument(_K.ARG_OLD_ID)
  p_sup.add_argument(_K.ARG_THESIS)
  p_sup.add_argument(_K.ARG_JUSTIFICATION)
  p_sup.add_argument(_K.FLAG_ORIGIN, default = "—")
  p_sup.add_argument(_K.FLAG_TODAY, default = None)
  p_sup.add_argument(_K.FLAG_COMMIT, action = _K.ACTION_STORE_TRUE)

  # `obsolete <decisions_path> <record_id> <reason>`
  p_obs = sub.add_parser(_K.OP_OBSOLETE)
  p_obs.add_argument(_K.ARG_DECISIONS_PATH, type = Path)
  p_obs.add_argument(_K.ARG_RECORD_ID)
  p_obs.add_argument(_K.ARG_REASON)
  p_obs.add_argument(_K.FLAG_COMMIT, action = _K.ACTION_STORE_TRUE)

  # `promote <doc_path> [--today]`
  p_pro = sub.add_parser(_K.OP_PROMOTE)
  p_pro.add_argument(_K.ARG_DOC_PATH, type = Path)
  p_pro.add_argument(_K.FLAG_TODAY, default = None)
  p_pro.add_argument(_K.FLAG_COMMIT, action = _K.ACTION_STORE_TRUE)

  # parse first — every branch below reads only its own operation's arguments
  args = parser.parse_args(argv)

  # dispatch to the selected operation's own primitive; a `ValueError` a caller can't have
  # anticipated (an unresolvable product/asset context) surfaces as an ordinary refusal, not a
  # traceback — the CLI's whole contract is "JSON on stdout, exit code names the outcome"
  try:
    if args.op == _K.OP_ADD:
      result = add(args.decisions_path.resolve(), args.thesis, args.justification,
                   origin = args.origin, today = args.today)
    elif args.op == _K.OP_SUPERSEDE:
      result = supersede(args.decisions_path.resolve(), args.old_id, args.thesis,
                         args.justification, origin = args.origin, today = args.today)
    elif args.op == _K.OP_OBSOLETE:
      result = obsolete(args.decisions_path.resolve(), args.record_id, args.reason)
    else:
      result = promote(args.doc_path.resolve(), today = args.today)
  except ValueError as error:
    result = {_K.STATUS: _Result.REFUSED, _K.REASON: str(error)}

  # an opted-in commit follows only an outcome that wrote something
  if args.commit and result[_K.STATUS] in _WRITING_OUTCOMES:
    result[_K.COMMIT] = _commit(args, result)

  # Contract:
  # For a command line that parses and a run that completes, the exit code names the outcome
  # for every process that subprocesses this CLI: 0 on any non-refused status (including a
  # dedup "duplicate"), 1 on "refused". A command line that does not parse exits 2, and a
  # registry lock timeout is not translated into an exit code.

  # the result goes to stdout as one JSON object; a refusal maps to exit 1, every other status to 0
  print(json.dumps(result))
  return 0 if result[_K.STATUS] != _Result.REFUSED else 1


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
