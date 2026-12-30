"""
Document→review-class resolution.

A class's `class` label IS its identity: for a document carrying `spec_doc_type`, the label's
part before `@` is the type it serves, and the part after it (when present) scopes the class to
one product. Resolution is therefore type-first — among the classes serving the document's type,
a product-scoped one whose `paths` cover the file wins, otherwise the bare-type class does. When
several scoped classes cover the same file, the one anchoring on the most literal path segments
before its first wildcard wins, and configuration order breaks an equal-depth tie.

A document carrying no `spec_doc_type` is not a typed catalog document at all (a free-form
intake file, a consumer's own document class), and falls back to first-match glob scan over
`paths` in list order. This module is the single class resolver for the whole plugin: every
verb that needs a document's class asks here.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path, PurePosixPath

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import core_settings as _core_settings  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from errors import SettingsReadError  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from keys import JobKey, Phase  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The specs plugin's own frontmatter key, mirrored file-wise rather than imported — a
# cross-plugin Python import breaks across plugin versions (`dev.plugin-boundaries.md` § 2a).
_SPEC_DOC_TYPE = "spec_doc_type"

# The label separator scoping a class to one product: `<type>@<product>`.
_SCOPE_SEP = "@"

# The whole repository, as a directory root.
_REPO_ROOT = "."

# Glob metacharacters that end a pattern's wildcard-free directory prefix.
_GLOB_CHARS = "*?["


def glob_root(pattern: str) -> str:
  """
  Name the directory a class glob can match documents under.

  A pattern without `**` matches at any depth, so its root is the whole repository. A pattern
  carrying `**` is anchored at the repository root, so its root is its leading literal
  directory prefix.

  Args:
    pattern: The glob from a class's `paths`.

  Returns:
    The repo-relative directory every match lies under, or `.` for the whole repository.
  """

  # Domain(review.config):
  # # Class glob anchoring
  # A class pattern without a recursive wildcard is anchored at its right end, so it matches a
  # document at any depth in the repository. A pattern with one is anchored at the repository
  # root, so its matches all lie under the literal folders it opens with.

  # a right-anchored pattern can match anywhere in the repository
  if "**" not in pattern:
    return _REPO_ROOT

  # the literal prefix ends at the first segment that globs
  parts: list[str] = []
  for segment in pattern.split("/"):
    # the first globbing segment ends the literal prefix
    if any(mark in segment for mark in _GLOB_CHARS):
      break
    parts.append(segment)
  return "/".join(parts) or _REPO_ROOT


def _rel_for(repo: Path, file_path: Path) -> PurePosixPath | None:
  """
  Express a document's path relative to the repository root, POSIX-style.

  Args:
    repo: Repository root the class globs are relative to.
    file_path: The document being matched.

  Returns:
    The repo-relative path, or None when the document is outside the repo or does not exist.
  """
  fp = file_path.resolve()

  # guard: a path outside the repo (or a vanished file) belongs to no class
  try:
    rel = PurePosixPath(fp.relative_to(repo.resolve()).as_posix())
  except ValueError:
    return None
  return rel if fp.is_file() else None


def is_glob_match(pattern: str, rel: PurePosixPath) -> bool:
  """
  Match one class glob against a repo-relative path.

  A pattern without `**` keeps `PurePath.match` semantics: right-anchored, `*` never crossing
  `/`. A pattern carrying `**` is matched against the whole path from the repo root, with `**`
  spanning any number of segments (zero included) and `*` / `?` confined to one segment — the
  shape a product-scoped override needs to cover an asset at any depth below its `spec_path`.

  Args:
    pattern: The glob from a class's `paths`.
    rel: The document's repo-relative path.

  Returns:
    True when the glob covers the path.
  """
  # no `**` — the plain right-anchored match every existing class relies on
  if "**" not in pattern:
    return rel.match(pattern)

  # translate the glob segment by segment into one regex anchored at both ends: a `**` segment
  # becomes a group of zero or more whole segments, while `*` / `?` inside a segment never cross `/`;
  # every segment ends with its separator, and the trailing one is trimmed so the last segment
  # matches the file name itself
  parts = []
  for segment in pattern.split("/"):
    if segment == "**":
      parts.append("(?:[^/]+/)*")
      continue
    literal = re.escape(segment).replace(r"\*", "[^/]*").replace(r"\?", "[^/]")
    parts.append(literal + "/")
  regex = "".join(parts).rstrip("/")
  return re.fullmatch(regex, rel.as_posix()) is not None


def _has_path_match(class_cfg: dict, rel: PurePosixPath) -> bool:
  """
  Check whether any of a class's `paths` globs cover a repo-relative path.

  Args:
    class_cfg: The class config dict.
    rel: The document's repo-relative path.

  Returns:
    True when at least one glob matches; False otherwise.
  """
  return any(is_glob_match(pat, rel) for pat in class_cfg.get(JobKey.PATHS) or [])


def _scope_depth(class_cfg: dict) -> int:
  """
  Measure how deep a scoped class's globs anchor before their first wildcard.

  Args:
    class_cfg: The class config dict.

  Returns:
    The greatest count of leading literal segments across the class's `paths`; 0 when every
    glob starts with a wildcard.
  """
  best = 0
  for pattern in class_cfg.get(JobKey.PATHS) or []:
    depth = 0
    for segment in str(pattern).split("/"):
      # the first wildcard segment ends the literal prefix
      if any(mark in segment for mark in ("*", "?")):
        break
      depth += 1
    best = max(best, depth)
  return best


def class_for_file(settings: dict, repo: Path, file_path: Path) -> dict | None:
  """
  Resolve the review class one document belongs to.

  A document carrying `spec_doc_type` matches by type: a `<type>@<product>` class whose `paths`
  cover the file outranks the bare `<type>` class — the deepest literal path prefix winning
  among several, configuration order breaking a tie — and a type with no class at all resolves to
  None (a type declared `review: false` is expected to have none). A document with no type falls
  back to the first class whose `paths` match it.

  Guarantees:
    - Among the classes serving a document's `spec_doc_type`, a product-scoped class whose
      `paths` cover the document always outranks the bare, type-only class.
    - Among the product-scoped classes covering a typed document, the one whose globs anchor
      deepest — the innermost product's — wins; equal depth falls back to configuration order.
    - A typed document that is the note of its own folder is covered by every glob that would cover it as a lone
      file.
    - A `spec_doc_type` with no matching class resolves to `None`.
    - A document carrying no `spec_doc_type` resolves to the first configured class whose
      `paths` cover it, in configuration order.

  Args:
    settings: Parsed `lazy.settings.json` contents.
    repo: Repository root the glob patterns are relative to.
    file_path: The document to resolve.

  Returns:
    The matching class config dict, or None when nothing matches.
  """

  # Domain(review.config):
  # # Review-class resolution for a document
  # A document's review class is identified by its class label: the segment before an `@`
  # separator names the document type the class serves, and an optional segment after it
  # scopes the class to one product. Among the classes serving a document's type, the
  # product-scoped class wins whenever its paths cover the file; the bare, type-only class is
  # the fallback otherwise. Where several product-scoped classes cover one document — a nested
  # product's tree lying inside its parent's — the more specific scope wins, measured as the
  # run of literal path segments a class anchors on before its first wildcard, so a deeper
  # tree is never served by the broader product that merely contains it. Only when two scopes
  # anchor equally deep does the order they were configured in settle the match. A type with no matching class at all
  # resolves to no review class,
  # by design, even when some class's paths cover the document. Only a document carrying no
  # type value at all is not a typed catalog document, and it instead resolves to the first
  # configured class whose paths cover it.

  # Contract:
  # Among the classes serving a document's `spec_doc_type`, a product-scoped class whose
  # `paths` cover the document always outranks the bare, type-only class, and among several
  # such scoped classes the one with the deepest literal path prefix wins, configuration order
  # breaking an equal-depth tie; a type with no matching class resolves to `None`. A document carrying no
  # `spec_doc_type` resolves to the first configured class whose `paths` cover it, in configuration order.

  # Contract:
  # A typed document that is the note of its own folder is covered by every glob that would cover it as a lone file,
  # so its class does not change when it takes its folder.

  rel = _rel_for(repo, file_path)

  # guard: not a readable file inside the repo — no class
  if rel is None:
    return None

  # the two inputs every branch below needs: the configured classes and the document's own type
  classes = settings.get(JobKey.REVIEW, {}).get(JobKey.CLASSES) or []
  meta, _body = _fm.parse(file_path.read_text(encoding = "utf-8"))
  doc_type = meta.get(_SPEC_DOC_TYPE)

  # an untyped document keeps the historical first-match glob behaviour
  if not doc_type:
    for class_cfg in classes:
      if _has_path_match(class_cfg, rel):
        return class_cfg
    return None

  # a document that is the note of its own folder is covered by a glob that names it as a lone file too
  lone = rel.parent.parent / rel.name if rel.stem == rel.parent.name else rel

  # a typed document matches on the label, with the innermost product-scoped entry preferred
  fallback = None
  scoped: list[tuple[int, int, dict]] = []
  for index, class_cfg in enumerate(classes):
    label = str(class_cfg.get(JobKey.CLASS) or "")
    type_part, _, scope = label.partition(_SCOPE_SEP)

    # a class serving some other type has nothing to say about this document
    if type_part != doc_type:
      continue
    if scope and ( _has_path_match(class_cfg, rel) or _has_path_match(class_cfg, lone) ):
      scoped.append((-_scope_depth(class_cfg), index, class_cfg))
    if not scope and fallback is None:
      fallback = class_cfg
  if scoped:
    return min(scoped)[2]
  return fallback


def is_report_class(settings: dict, repo: Path, file_path: Path) -> bool:
  """
  Tell whether the review class one document belongs to is configured as a report class.

  Args:
    settings: Parsed `lazy.settings.json` contents.
    repo: Repository root the glob patterns are relative to.
    file_path: The document to resolve.

  Returns:
    True only when the class `class_for_file` resolves sets `report` to `true`; a document no class covers and a
    class without the flag read as False.
  """
  return (class_for_file(settings, repo, file_path) or {}).get(JobKey.REPORT) is True


def load_settings(settings_root: Path) -> dict:
  """
  Read the `review` and `experts` sections for a settings root as core sees them, local overlay merged.

  Notes:
    - Core routes each section: the daemon-read `experts` section comes from the checkout toplevel, and `review`
      from the nearest settings root `settings_root`.

  Args:
    settings_root: The nearest settings root of the document.

  Returns:
    Settings-shaped dict holding the merged `review` and `experts` sections, or `{}` when the
    settings are unreadable.

  Raises:
    RuntimeError: When no core CLI is resolvable.
  """
  # an unreadable settings layer registers nothing, exactly as an absent one does
  try:
    return _core_settings.read_merged_sections(settings_root, JobKey.REVIEW, JobKey.EXPERTS)
  except SettingsReadError:
    return {}


def resolve_main_writers(file_path: Path, expert: str | None) -> list[str] | None:
  """
  Resolve the writer set to pre-seed into `review_main_done`.

  Args:
    file_path: The document being submitted, used to locate its review class.
    expert: Per-document main-writer override; when provided the result is `[expert]`.

  Returns:
    List of expert names to seed, or `None` when no review class matches and no expert was given.
  """
  if expert:
    return [expert]
  settings_root = _core_settings.query_settings_root_for(file_path)
  class_cfg = class_for_file(load_settings(settings_root), settings_root, file_path)
  if not class_cfg:
    return None
  return [m[JobKey.NAME] for m in (class_cfg.get(JobKey.EXPERTS, {}).get(Phase.MAIN) or [])]
