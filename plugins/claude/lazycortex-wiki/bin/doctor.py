"""
Integrity audit for lazycortex-wiki scopes.

`Doctor` runs a fixed suite of checks against one or all configured scopes,
returning structured findings (severity, message, node path, fixable flag).
When `apply=True` is requested, fixable checks apply their auto-repair
(index rebuild, broken See-also line removal, stale gloss refresh) and
re-emit each finding with an `applied` note.

`RetiredScopeSweep` is the repo-level counterpart: it finds, and on request clears, the wiki data a removed
scope left in the repository's documents.

Cross-plugin Python import is forbidden (per the inter-plugin boundary contract),
so all primitives used here are imported from within this plugin's own `bin/`.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import domains as _domains  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import index as _index  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import mirror as _mirror  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import nodes as _nodes  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import scope as _scope  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import textfile as _textfile  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import wiki_knowledge_sweep as _sweep  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import wiki_locator as _wiki_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# ────────────────────────────────────────────────────────────────────────────
# Constants
# ────────────────────────────────────────────────────────────────────────────

# Wiki tag prefix shared with nodes/index modules.
_WIKI_TAG_PREFIX = "wiki/"

# Config keys for scope entries.
_CFG_TOPICS_INDEX = "topics_index"
_CFG_PATHS        = "paths"
_CFG_EXCLUDE      = "exclude_paths"

# Default topics-index path when missing from config.
DEFAULT_TOPICS_INDEX = "wiki/topics.md"

# File encoding used throughout.
_ENCODING = "utf-8"

# Regex to extract a markdown link target from a list-item line.
# Matches `- [text](target) — gloss` or `- [text](target)`.
_MD_LINK_RE = re.compile(r"^\s*-\s+\[([^\]]*)\]\(([^)]+)\)")

# Near-duplicate branch heuristic: Levenshtein threshold and prefix length.
_DUP_EDIT_DIST_THRESHOLD = 3
_DUP_PREFIX_MIN_LEN      = 4

# Severity constants.
SEV_FAIL = "FAIL"
SEV_WARN = "WARN"
SEV_INFO = "INFO"

# Markdown extension sentinel.
_MD_EXT = ".md"

# Block-comment wiki marker literals (mirrors nodes.py private constants).
_WIKI_OPEN_BLOCK_LINE  = "/* <wiki>"
_WIKI_CLOSE_BLOCK_LINE = "</wiki> */"
_WIKI_OPEN_TAG_STR     = "<wiki>"
_WIKI_CLOSE_TAG_STR    = "</wiki>"

# Finding dict key constants (used when attaching apply-state to a finding).
_FK_FIXABLE   = "fixable"
_FK_CHECK     = "check"
_FK_APPLIED   = "applied"
_FK_NODE      = "node"
_FK_TARGET    = "_target"
_FK_NEW_GLOSS = "_new_gloss"
_FK_NODE_OBJ  = "_node_obj"

# Message string constants for broken-wiki-block findings.
_MSG_UNREADABLE       = "could not read file to check <wiki> block"
_MSG_OPEN_NO_CLOSE    = "<wiki> open marker found but </wiki> close marker missing"
_MSG_CLOSE_NO_OPEN    = "</wiki> close marker found but <wiki> open marker missing"

# Message string constant for missing-summary.
_MSG_NO_SUMMARY       = "node has no summary (dispatch curator to classify)"

# Message string constant for an index-stale finding on a node the index never links.
_MSG_NODE_UNLINKED    = "node carries wiki tags but topics.md never links it (index out of sync)"

# Settings path and keys read by the domain checks.
_SETTINGS_PATH        = ".claude/lazy.settings.json"
_ROUTINES_KEY         = "routines"
_DAEMON_KEY           = "daemon"
_DAEMON_ENABLED_KEY   = "enabled"

# `wiki` section key carrying the repository-wide tag-axis vocabulary.
_KEY_TAG_AXES         = "tag_axes"

# The domain routine names the install skill registers.
_DOMAIN_ROUTINES      = ( "lazy-wiki.domain-scan", "lazy-wiki.domain-full" )

# Message string constant for domain-doc-unknown findings.
_MSG_DOC_UNKNOWN      = "file in the output tree matches no dictionary group"

# Message tail shared with the `/wiki.configure domains` overlap warning.
_MSG_OUTPUT_IN_SCOPE  = (
  "the generated tree is excluded from every scope regardless, so these globs claim "
  "nothing — narrow them so the scope says what it actually covers"
)

# Prefix that marks a leftover cross-repo See-also link (the form no longer resolves).
_AT_PREFIX            = "@"

# Message string constant for mirror-local-edit findings.
_MSG_MIRROR_LOCAL_EDIT = (
  "mirror body differs from the source — edits outside the wiki layer "
  "are overwritten by the next mirror-sync"
)

# Git bookkeeping paths consulted for the clone's last-fetch time.
_GIT_DIR_NAME         = ".git"
_FETCH_HEAD_NAME      = "FETCH_HEAD"

# A mirror clone older than this many days since its last fetch is reported stale.
_MIRROR_STALE_DAYS    = 7

# Seconds in one day, for clone-age arithmetic.
_SECONDS_PER_DAY      = 86400


# ────────────────────────────────────────────────────────────────────────────
# Finding dataclass (plain dict for simplicity / zero-dependency)
# ────────────────────────────────────────────────────────────────────────────

def _build_finding(check: str,
             severity: str,
             message: str,
             node: str = "-",
             *,
             fixable: bool = False,
             applied: bool = False) -> dict:
  """
  Return a structured finding dict.

  Args:
    check: Check identifier string (e.g. `orphan-topic`).
    severity: `FAIL`, `WARN`, or `INFO`.
    message: Human-readable description of the defect.
    node: Repo-relative path of the affected node, or `"-"` for scope-level findings.
    fixable: True when `--apply` can auto-repair this finding.
    applied: True when the fix was already applied in this run.

  Returns:
    Dict with keys `check`, `severity`, `node`, `message`, `fixable`, `applied`.
  """
  return {
    "check":    check,
    "severity": severity,
    "node":     node,
    "message":  message,
    "fixable":  fixable,
    "applied":  applied,
  }


# ────────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────────

def _levenshtein(a: str, b: str) -> int:
  """
  Return the Levenshtein edit distance between `a` and `b`.

  Args:
    a: First string.
    b: Second string.

  Returns:
    Non-negative integer edit distance.
  """
  if a == b:
    return 0
  m, n = len(a), len(b)
  # waiver: small matrix — dp-table is clear and O(m*n) is fine for short tag segments
  dp = list(range(n + 1))
  for i in range(1, m + 1):
    prev = dp[0]
    dp[0] = i
    for j in range(1, n + 1):
      temp = dp[j]
      if a[i - 1] == b[j - 1]:
        dp[j] = prev
      else:
        dp[j] = 1 + min(prev, dp[j], dp[j - 1])
      prev = temp
  return dp[n]


def _parse_topics_md(content: str) -> set[str]:
  """
  Parse a `topics.md` file and return the set of `wiki/*` tags it declares.

  Each `### <axis>/<value_path>` heading declares one tag; the heading text
  is prefixed with `wiki/` to recover the canonical tag string.

  Args:
    content: Raw text of the `topics.md` file.

  Returns:
    Set of `wiki/<axis>/<value>` tag strings declared in the index.
  """
  tags: set[str] = set()

  # the index declares its tags only through headings — the link lines carry none
  for raw_line in content.splitlines():
    line = raw_line.strip()

    # `### <axis>/<value>` heading — declares one tag
    if line.startswith("### "):
      heading = line[4:].strip()
      if heading:
        tags.add(f"{_WIKI_TAG_PREFIX}{heading}")

  # callers diff this against the live node tags to spot desync
  return tags


def _read_topics_md_tags(index_path: Path) -> set[str] | None:
  """
  Return the set of `wiki/*` tag strings declared in `topics.md`, or `None`.

  Args:
    index_path: Absolute path to the `topics.md` file.

  Returns:
    Set of tag strings from `### <axis>/<value>` headings, prefixed with
    `wiki/`, or `None` when the file does not exist.
  """
  # guard: index file absent
  if not index_path.is_file():
    return None
  return _parse_topics_md(index_path.read_text(encoding = _ENCODING))


def _read_topics_md_links(index_path: Path) -> list[str] | None:
  """
  Return the link targets of every entry line in `topics.md`, or `None`.

  Args:
    index_path: Absolute path to the `topics.md` file.

  Returns:
    Link targets exactly as written (relative to the index's own directory),
    in file order, or `None` when the file does not exist.
  """
  # guard: index file absent
  if not index_path.is_file():
    return None

  # every entry line is a list item carrying one markdown link; headings and sub-lines carry none
  links: list[str] = []
  for raw_line in index_path.read_text(encoding = _ENCODING).splitlines():
    match = _MD_LINK_RE.match(raw_line)
    if match:
      links.append(match.group(2))
  return links


def _see_also_lines_from_node(node: _nodes.MarkdownNode | _nodes.CodeNode) -> list[str]:
  """
  Return the raw See-also items from a node.

  For markdown nodes: lines from the managed See-also section body.
  For code nodes: items from the `see_also` property.

  Args:
    node: Loaded node object.

  Returns:
    List of raw line strings (no leading `- ` for markdown, bare items for code).
  """
  if isinstance(node, _nodes.MarkdownNode):
    inner = node.see_also_inner

    # guard: a node without a See-also section has no items
    if not inner:
      return []
    lines = []
    for ln in inner.splitlines():
      stripped = ln.strip()
      if stripped.startswith("- "):
        lines.append(stripped[2:].strip())
    return lines

  # a code node already holds its See-also items as bare strings
  return list(node.see_also)


def _extract_link_target(item: str) -> tuple[str, str]:
  """
  Extract the link target path and gloss from a See-also item string.

  Handles two formats:

  - Markdown format: `[text](target) — gloss` → `(target, gloss)`
  - Bare format (code nodes): `target — gloss` or `target` → `(target, gloss)`

  Args:
    item: Raw See-also item string (without leading `- `).

  Returns:
    Tuple `(link_target, gloss)` where `gloss` may be empty.
  """
  stripped = item.strip()

  # Markdown link format: `[text](target) ...`
  m = _MD_LINK_RE.match("- " + stripped)
  if m:
    target = m.group(2)
    rest = stripped[m.end() - 2:].strip()
    gloss = rest[1:].strip() if rest.startswith("—") else ""
    return target, gloss

  # Bare format: `target — gloss`
  if " — " in stripped:
    target, _, gloss = stripped.partition(" — ")
    return target.strip(), gloss.strip()

  # neither shape matched — the whole item is the target and there is no gloss
  return stripped, ""


def _drop_see_also_line(node: _nodes.MarkdownNode, broken_target: str) -> None:
  """
  Remove a broken See-also line from a markdown node by rewriting the section.

  Reads the current inner content, drops any line whose link target matches
  `broken_target`, and applies the remaining lines back.  Idempotent when
  the line is already absent.

  Args:
    node: The markdown node to modify (writes in-place).
    broken_target: The link target string to drop.
  """
  inner = node.see_also_inner or ""
  kept_lines = []
  for ln in inner.splitlines():
    stripped = ln.strip()
    if not stripped.startswith("- "):
      kept_lines.append(ln)
      continue
    item_text = stripped[2:].strip()
    target, _ = _extract_link_target(item_text)

    # a line carrying the broken target is dropped
    if target == broken_target:
      continue
    kept_lines.append(ln)

  # Keep the full `- [text](target) — gloss` list-item strings: apply_link grafts
  # see_also_lines verbatim (ready-to-graft, per the curator protocol).
  kept_items = [ ln.strip() for ln in kept_lines if ln.strip().startswith("- ") ]
  node.apply_link(see_also_lines = kept_items)


def _drop_code_see_also_line(node: _nodes.CodeNode, broken_target: str) -> None:
  """
  Remove a broken See-also item from a code node's `<wiki>` block.

  Args:
    node: The code node to modify (writes in-place).
    broken_target: The link target string to drop.
  """
  kept = []
  for item in node.see_also:
    target, _ = _extract_link_target(item)

    # an item carrying the broken target is dropped
    if target == broken_target:
      continue
    kept.append(item)
  node.apply_link(see_also_lines = kept)


def _refresh_gloss_markdown(node: _nodes.MarkdownNode,
                            stale_target: str,
                            new_gloss: str) -> None:
  """
  Refresh a stale gloss in a markdown node's See-also section.

  Replaces the entire item line for `stale_target` with the updated gloss.

  Args:
    node: The markdown node to modify (writes in-place).
    stale_target: Link target whose gloss should be refreshed.
    new_gloss: Updated gloss text (the target node's current summary).
  """
  inner = node.see_also_inner or ""
  new_lines = []
  for ln in inner.splitlines():
    stripped = ln.strip()
    if stripped.startswith("- "):
      item_text = stripped[2:].strip()
      target, _ = _extract_link_target(item_text)
      if target == stale_target:
        # Find the link text (the markdown [text] part) to rebuild the line.
        m = _MD_LINK_RE.match("- " + item_text)
        if m:
          link_text = m.group(1)
          new_lines.append(f"- [{link_text}]({target}) — {new_gloss}")
        else:
          new_lines.append(f"- {target} — {new_gloss}")
        continue
    new_lines.append(stripped)

  # Keep the full `- …` list-item strings: apply_link grafts them verbatim.
  items = [ ln for ln in new_lines if ln.startswith("- ") ]
  node.apply_link(see_also_lines = items)


def _refresh_gloss_code(node: _nodes.CodeNode,
                        stale_target: str,
                        new_gloss: str) -> None:
  """
  Refresh a stale gloss in a code node's `<wiki>` block.

  Args:
    node: The code node to modify (writes in-place).
    stale_target: Link target whose gloss should be refreshed.
    new_gloss: Updated gloss text (the target node's current summary).
  """
  new_items = []
  for item in node.see_also:
    target, _ = _extract_link_target(item)
    if target == stale_target:
      new_items.append(f"{target} — {new_gloss}")
    else:
      new_items.append(item)
  node.apply_link(see_also_lines = new_items)


# ────────────────────────────────────────────────────────────────────────────
class Doctor:
  """
  Integrity audit runner for a single wiki scope.

  Runs a fixed suite of checks against the scope's nodes and returns structured
  findings, each carrying a severity, message, affected node, and whether it can
  be auto-repaired.

  Guarantees:
    - Auto-repair writes only to the audited scope's own nodes and to that scope's topics index;
      no file outside the scope is ever modified.

  Attributes:
    CHECK_ORPHAN_TOPIC: Check identifier for a node tag missing from the topics index.
    CHECK_BROKEN_SEE_ALSO: Check identifier for a See-also link whose target does not exist.
    CHECK_PATH_BASE: Check identifier for a See-also link written against a non-canonical base.
    CHECK_DANGLING_AT: Check identifier for a See-also link carrying a leftover `@` prefix.
    CHECK_INDEX_DESYNC: Check identifier for a topics-index tag no node currently carries.
    CHECK_INDEX_STALE: Check identifier for a topics-index link whose file no longer exists, or a
      tagged node the index never links.
    CHECK_MISSING_SUMMARY: Check identifier for a node with no summary.
    CHECK_STALE_GLOSS: Check identifier for a See-also gloss that no longer matches its
      target's current summary.
    CHECK_UNKNOWN_AXIS: Check identifier for a tag whose axis is not declared for the scope.
    CHECK_DUP_BRANCH: Check identifier for near-duplicate tag values within the same axis.
    CHECK_BROKEN_WIKI_BLOCK: Check identifier for a code node with an unterminated `<wiki>` block.
    CHECK_SCOPE_OVERLAP: Check identifier for a node claimed by more than one configured scope.
    CHECK_MIRROR_ORPHAN_CLONE: Check identifier for a runtime clone whose scope has no `mirror` block.
    CHECK_MIRROR_DIR_MISSING: Check identifier for a configured mirror whose directory does not exist.
    CHECK_MIRROR_UNCOVERED: Check identifier for a `mirror_path` the scope's `paths` globs miss.
    CHECK_MIRROR_STALE: Check identifier for a mirror clone that has not been fetched recently.
    CHECK_MIRROR_LOCAL_EDIT: Check identifier for a mirror node whose body drifted from the source.
    CHECK_MIRROR_UNREADABLE: Check identifier for a mirror file, its source, or the source listing that could
      not be read, so drift was not checked.
  """

  # Contract:
  # Auto-repair NEVER writes outside the audited scope: the only files it modifies are that
  # scope's own nodes and that scope's topics index.

  # Check identifiers (canonical names).
  CHECK_ORPHAN_TOPIC    = "orphan-topic"
  # Check identifier for a See-also link whose target does not exist.
  CHECK_BROKEN_SEE_ALSO = "broken-see-also"
  CHECK_PATH_BASE       = "see-also-path-base"
  CHECK_DANGLING_AT     = "dangling-at-prefix"
  CHECK_INDEX_DESYNC    = "index-desync"
  CHECK_INDEX_STALE     = "index-stale"
  # Check identifier for a node with no summary.
  CHECK_MISSING_SUMMARY = "missing-summary"
  CHECK_STALE_GLOSS     = "stale-gloss"
  CHECK_UNKNOWN_AXIS    = "unknown-axis"
  CHECK_DUP_BRANCH      = "dup-branch"
  # Check identifier for a code node with an unterminated `<wiki>` block.
  CHECK_BROKEN_WIKI_BLOCK = "broken-wiki-block"
  CHECK_SCOPE_OVERLAP   = "scope-overlap"
  # Check identifier for a runtime clone whose scope has no `mirror` block.
  CHECK_MIRROR_ORPHAN_CLONE = "mirror-clone-orphaned"
  CHECK_MIRROR_DIR_MISSING  = "mirror-dir-missing"
  CHECK_MIRROR_UNCOVERED    = "mirror-paths-uncovered"
  CHECK_MIRROR_STALE        = "mirror-stale-fetch"
  CHECK_MIRROR_LOCAL_EDIT   = "mirror-local-edit"
  CHECK_MIRROR_UNREADABLE   = "mirror-unreadable"

  def __init__(self, *,
               repo: Path,
               scope_id: str,
               cfg: dict,
               apply: bool = False) -> None:
    """
    Initialise the doctor for one scope.

    Args:
      repo: Absolute path to the repository root.
      scope_id: Scope identifier string as declared in `lazy.settings.json`.
      cfg: Scope-config dict for `scope_id`.
      apply: When `True`, fixable findings are repaired in-place.
    """
    self._repo     = Path(repo).resolve()
    self._scope_id = scope_id
    self._cfg      = cfg
    self._apply    = apply
    self._resolver = _scope.ScopeResolver(repo = self._repo)

  # ── public ────────────────────────────────────────────────────────────────

  def run_all(self) -> list[dict]:
    """
    Run all checks and return the combined list of findings.

    When `apply=True`, fixable findings trigger their auto-repair before
    the finding is recorded.  Index-rebuild fixes run once at the end
    (after all per-node fixes) to keep the rebuild idempotent.

    Guarantees:
      - No file is written when the doctor was constructed with `apply` false.
      - A finding whose `fixable` flag is false is never repaired automatically.
      - A repair that locates a See-also line by its target text runs before that line's path base
        is rewritten, and the topics index is rebuilt once, after every per-node repair.
      - A mirror file or its source that cannot be read or decoded, and a source that cannot be listed, become
        `CHECK_MIRROR_UNREADABLE` FAIL findings; the audit never aborts on them, every other check still runs,
        and an unreadable file never stops the comparison of the files after it.

    Returns:
      List of finding dicts, each with keys `check`, `severity`, `node`,
      `message`, `fixable`, `applied`.
    """

    # Contract:
    # When the doctor was constructed with `apply` false, the run NEVER writes to any file;
    # every check only reports.

    # Contract:
    # A finding whose `fixable` flag is false is NEVER repaired automatically, under any setting.

    # Contract:
    # A mirror file or its source that cannot be read or decoded, and a source that cannot be listed,
    # become FAIL findings of the `CHECK_MIRROR_UNREADABLE` check. The audit NEVER aborts on them:
    # every other check still runs, and a file that cannot be read never stops the comparison of the
    # files after it.

    # the scope's axes and index address gate the classification checks below; the vocabulary is
    # the repository's, narrowed by whatever this scope declares
    tag_axes     = self._resolver.read_tag_axes(self._cfg)
    index_path   = self._resolve_index_path()

    # the generated topics-index file is excluded by the resolver itself, so this is
    # the curated-node set already
    node_paths = self._resolver.find_all_nodes(self._cfg)

    # Load every node once; skip unrecognised types.
    nodes: list[tuple[Path, _nodes.MarkdownNode | _nodes.CodeNode]] = []
    for p in node_paths:
      nd = _nodes.node_for(p)

      # guard: unrecognised file type — skip
      if nd is None:
        continue
      nodes.append((p, nd))

    # one flat findings list across every check; the index rebuild is deferred to the end
    all_findings: list[dict] = []
    needs_index_rebuild = False

    # Per-node checks.
    for node_path, node in nodes:
      rel = node_path.relative_to(self._repo).as_posix()

      # classification checks — what the node declares about itself
      all_findings += self._check_orphan_topic(node, rel, index_path)
      all_findings += self._check_missing_summary(node, rel)
      all_findings += self._check_unknown_axis(node, rel, tag_axes)

      # linking checks — what the node points at
      all_findings += self._check_see_also(node, rel)

    # Scope-level checks.
    all_findings += self._check_index_desync(nodes, index_path)
    all_findings += self._check_index_stale(nodes, index_path)
    all_findings += self._check_dup_branch(nodes)
    all_findings += self._check_broken_wiki_block(node_paths)
    all_findings += self._check_scope_overlap(node_paths)
    all_findings += self._check_mirror()

    # Domain(wiki.integrity):
    # # What the doctor treats as a defect and what it repairs itself
    # An integrity finding carries a severity, an address and a repairability flag. Severity splits defects into
    # those that break connectivity, those that weaken it, and those merely worth the operator's notice. The address
    # is either one particular node or the whole scope, when the fault lies with the shared configuration rather than
    # with a node.
    # Only what has a single correct restoration is repaired automatically: a broken link, a stale gloss, a
    # non-canonical path base, and a divergence between the topic index and the live tags. Everything where the
    # choice belongs to a human — an unclosed managed region, a disputed axis, a node owned twice, local edits
    # inside a mirror — is only reported.
    # The order of the repairs follows their mutual interference: fixes that locate a line by the text of its target
    # run before the path base is rewritten, otherwise the line is no longer findable afterwards. The topic index is
    # rebuilt last and once, because it depends on the final state of every node.

    # Contract:
    # A repair that locates a See-also line by the text of its target MUST run before that line's
    # path base is rewritten, and the topics index MUST be rebuilt once, after every per-node repair.

    # Apply fixable findings.
    if self._apply:
      for f in all_findings:
        # only fixable findings are applied
        if not f[_FK_FIXABLE]:
          continue
        if f[_FK_CHECK] in (self.CHECK_ORPHAN_TOPIC, self.CHECK_INDEX_DESYNC, self.CHECK_INDEX_STALE):
          needs_index_rebuild = True
          f[_FK_APPLIED] = True
        elif f[_FK_CHECK] == self.CHECK_BROKEN_SEE_ALSO:
          self._apply_drop_see_also(f)
          f[_FK_APPLIED] = True
        elif f[_FK_CHECK] == self.CHECK_STALE_GLOSS:
          self._apply_refresh_gloss(f)
          f[_FK_APPLIED] = True

      # Base rewrites run last: every other per-line repair matches on the target string
      # as currently written, so rewriting the base first would make those matches miss.
      for f in all_findings:
        # only base-rewrite findings are handled here
        if f[_FK_CHECK] != self.CHECK_PATH_BASE:
          continue
        self._apply_rebase_see_also(f)
        f[_FK_APPLIED] = True

      # Run index rebuild once at the end when any orphan/desync fix was requested.
      if needs_index_rebuild:
        _index.TopicIndex(
          repo     = self._repo,
          cfg      = self._cfg,
          scope_id = self._scope_id,
        ).build()

    # findings carry their own applied/fixable flags — the caller renders from this alone
    return all_findings

  # ── check: orphan-topic ───────────────────────────────────────────────────

  def _check_orphan_topic(self,
                          node: _nodes.MarkdownNode | _nodes.CodeNode,
                          rel: str,
                          index_path: Path) -> list[dict]:
    """
    Report any `wiki/*` tag on the node that is absent from `topics.md`.

    Args:
      node: Loaded node object.
      rel: Repo-relative POSIX path string for the node.
      index_path: Absolute path to the `topics.md` file for this scope.

    Returns:
      List of findings (zero or more per tag).
    """
    findings: list[dict] = []
    index_tags = _read_topics_md_tags(index_path)

    # guard: index does not exist yet — nothing to cross-check against
    if index_tags is None:
      return findings

    # Domain(wiki.taxonomy):
    # # The topic index and the live tags must agree
    # The topic index is a derived projection: it lists exactly the tags the scope's nodes carry right now, no more
    # and no less. Divergence is possible in both directions and means the same thing — the index was built before
    # the last edit to the classification.
    # A tag on a node that the index does not know appears when the node was classified after the build. A tag in the
    # index that no node carries is left over from an earlier build: the node was retagged or deleted. Both cases are
    # cured by rebuilding the index, not by editing nodes.
    # Until the index has been built at least once there is nothing to compare against, and that does not count as a
    # divergence.

    # a tag the index never learned about means the node was classified after the last build
    for tag in self._node_wiki_tags(node):
      # tag present in index — no finding
      if tag in index_tags:
        continue
      findings.append(_build_finding(
        check    = self.CHECK_ORPHAN_TOPIC,
        severity = SEV_WARN,
        message  = f"tag '{tag}' not in topics.md (index out of sync)",
        node     = rel,
        fixable  = True,
      ))
    return findings

  # ── check: broken-see-also + dangling-at-prefix + stale-gloss ─────────────

  def _check_see_also(self,
                      node: _nodes.MarkdownNode | _nodes.CodeNode,
                      rel: str) -> list[dict]:
    """
    Run three related See-also checks: broken links, dangling `@` prefixes, stale glosses.

    Args:
      node: Loaded node object.
      rel: Repo-relative POSIX path string for the node.

    Returns:
      List of findings.
    """
    findings: list[dict] = []
    items = _see_also_lines_from_node(node)
    node_dir = (self._repo / rel).parent

    # Domain(wiki.graph):
    # # Three ways to break a See-also link
    # A link between nodes lives as a glossed reference in the See-also section, and it breaks in three different
    # ways, each with a cure of its own.
    # A reference into another repository is a leftover of the earlier addressing form, which no longer resolves
    # anywhere. The link may still be meaningful, but it cannot be restored mechanically: the target must either be
    # rewritten as the local path of a mirrored node, or removed by hand.
    # A reference written from a foreign base — the scope root or the vault root instead of the node's own directory
    # — is essentially intact: the edge exists, only its written address is spoilt. Such a link is cured by rewriting
    # the base, not by deleting the line.
    # A reference that resolves from no base at all means the target is gone: the edge is dead and the line is
    # deleted.

    # a leftover @-prefixed link and a local link fail in different ways, so each is checked apart
    for item in items:
      target, gloss = _extract_link_target(item)

      # guard: empty target — skip
      if not target:
        continue

      # a leftover cross-repo form is reported — the `@` prefix resolves nowhere anymore; the
      # link must be rewritten to a mirrored node's local path or dropped by the operator
      if target.startswith(_AT_PREFIX):
        findings.append(_build_finding(
          check    = self.CHECK_DANGLING_AT,
          severity = SEV_WARN,
          message  = (
            f"see-also target '{target}' carries a dangling '{_AT_PREFIX}' prefix — "
            "rewrite it to a mirrored node's local path or drop the line"
          ),
          node     = rel,
          fixable  = False,
        ))
        continue

      # a local link is judged by resolving it against the node's own directory
      abs_target = (node_dir / target).resolve()
      if not abs_target.is_file():
        # The target may be written against a coarser base (scope root, repo root) by
        # an older curator run. Such a link is repairable by rewriting its base, not by
        # dropping the line — the edge itself is sound.
        rebased = _nodes.resolve_see_also_target(target, self._repo / rel)
        if rebased is not None:
          finding = _build_finding(
            check    = self.CHECK_PATH_BASE,
            severity = SEV_WARN,
            message  = (
              f"see-also target '{target}' is written against a non-canonical base "
              f"(resolves to '{rebased.relative_to(self._repo).as_posix()}')"
            ),
            node     = rel,
            fixable  = True,
          )
          finding[_FK_TARGET]   = target
          finding[_FK_NODE_OBJ] = node
          findings.append(finding)
          abs_target = rebased
        else:
          # no base recovers it — the edge itself is gone, so the line must be dropped
          finding = _build_finding(
            check    = self.CHECK_BROKEN_SEE_ALSO,
            severity = SEV_FAIL,
            message  = f"see-also target '{target}' does not exist",
            node     = rel,
            fixable  = True,
          )
          finding[_FK_TARGET] = target
          findings.append(finding)
          continue

      # the gloss is compared against whatever the target resolved to, base-repaired or not
      findings += self._check_stale_gloss_for_target(
        node      = node,
        rel       = rel,
        target    = target,
        gloss     = gloss,
        abs_path  = abs_target,
      )

    # all three See-also checks report through one list so the caller applies them together
    return findings

  def _check_stale_gloss_for_target(self, *,
                                    node: _nodes.MarkdownNode | _nodes.CodeNode,
                                    rel: str,
                                    target: str,
                                    gloss: str,
                                    abs_path: Path) -> list[dict]:
    """
    Check whether the gloss in a See-also entry matches the target's current summary.

    Args:
      node: The source node carrying the See-also entry.
      rel: Repo-relative path of the source node.
      target: Link target string (node-relative).
      gloss: Current gloss text from the See-also entry.
      abs_path: Resolved absolute path of the link target file.

    Returns:
      Zero or one finding.
    """
    target_node = _nodes.node_for(abs_path)

    # guard: target node type unrecognised — skip stale-gloss check
    if target_node is None:
      return []

    # Domain(wiki.graph):
    # # A gloss is a copy of the target's summary
    # The gloss beside a link exists for one purpose: to let a reader decide whether to open a node without opening
    # it. It therefore repeats verbatim the current summary of the side the link leads to; any divergence is a lag
    # behind an edit of that summary, and it is cured by carrying the fresh text into the gloss.
    # Two cases do not count as divergence: the target has no summary at all, so there is nothing to compare against;
    # and the gloss is empty — the link is not described yet, which is classification work rather than repair.

    # the gloss is compared against the target's own summary, wherever that type keeps it
    if isinstance(target_node, _nodes.MarkdownNode):
      current_summary = target_node.wiki_summary or ""
    else:
      current_summary = target_node.summary or ""

    # guard: no summary on target — nothing to compare
    if not current_summary:
      return []

    # gloss matches current summary — no finding
    if gloss == current_summary:
      return []

    # guard: gloss is empty — not a stale gloss, just missing (curator's job to fill)
    if not gloss:
      return []

    # the gloss survived a summary edit — carry the replacement text for the apply step
    f = _build_finding(
      check    = self.CHECK_STALE_GLOSS,
      severity = SEV_WARN,
      message  = (
        f"see-also gloss for '{target}' is stale "
        f"(gloss: '{gloss}'; current summary: '{current_summary}')"
      ),
      node     = rel,
      fixable  = True,
    )
    f[_FK_TARGET]    = target
    f[_FK_NEW_GLOSS] = current_summary
    f[_FK_NODE_OBJ]  = node
    return [f]

  # ── check: index-desync ───────────────────────────────────────────────────

  def _check_index_desync(self,
                          nodes: list[tuple[Path, _nodes.MarkdownNode | _nodes.CodeNode]],
                          index_path: Path) -> list[dict]:
    """
    Report `wiki/*` tags in `topics.md` that no node actually carries.

    Args:
      nodes: List of `(path, node)` pairs for all scope nodes.
      index_path: Absolute path to `topics.md`.

    Returns:
      List of findings.
    """
    findings: list[dict] = []
    index_tags = _read_topics_md_tags(index_path)

    # guard: no index yet — nothing to check
    if not index_tags:
      return findings

    # pool what the nodes actually declare right now
    live_tags: set[str] = set()
    for _, node in nodes:
      live_tags.update(self._node_wiki_tags(node))

    # anything the index still lists but no node carries is a leftover from an earlier build
    for tag in sorted(index_tags - live_tags):
      findings.append(_build_finding(
        check    = self.CHECK_INDEX_DESYNC,
        severity = SEV_WARN,
        message  = f"topics.md declares '{tag}' but no node carries it",
        node     = "-",
        fixable  = True,
      ))
    return findings

  # ── check: index-stale ────────────────────────────────────────────────────

  def _check_index_stale(self,
                         nodes: list[tuple[Path, _nodes.MarkdownNode | _nodes.CodeNode]],
                         index_path: Path) -> list[dict]:
    """
    Report `topics.md` links whose file is gone and tagged nodes the index never links.

    Args:
      nodes: List of `(path, node)` pairs for all scope nodes.
      index_path: Absolute path to `topics.md`.

    Returns:
      List of findings.
    """
    findings: list[dict] = []
    index_links = _read_topics_md_links(index_path)

    # guard: no index yet — nothing to check
    if index_links is None:
      return findings

    # Domain(wiki.taxonomy):
    # # The topic index must point at the nodes where they are now
    # The tag headings alone cannot tell a moved node from an unchanged one: a folder rename keeps every tag and
    # every summary, yet every entry under those tags now names a file that no longer exists, and the nodes at
    # their new place are listed nowhere. Both halves are the same staleness and the same cure — the index is
    # rebuilt from the nodes; no node is touched.

    # every entry line names a file relative to the index's own folder; a target that is gone is stale
    linked: set[Path] = set()
    for link in index_links:
      target = (index_path.parent / link).resolve()
      linked.add(target)

      # a linked file still on disk produces no finding
      if target.is_file():
        continue
      findings.append(_build_finding(
        check    = self.CHECK_INDEX_STALE,
        severity = SEV_WARN,
        message  = f"topics.md links '{link}' but no file exists there",
        node     = "-",
        fixable  = True,
      ))

    # a tagged node the index never mentions was moved or added after the last build
    for node_path, node in nodes:
      # guard: untagged nodes have no entry to miss
      if not self._node_wiki_tags(node):
        continue

      # a node linked from the index produces no finding
      if node_path.resolve() in linked:
        continue
      findings.append(_build_finding(
        check    = self.CHECK_INDEX_STALE,
        severity = SEV_WARN,
        message  = _MSG_NODE_UNLINKED,
        node     = node_path.relative_to(self._repo).as_posix(),
        fixable  = True,
      ))
    return findings

  # ── check: missing-summary ────────────────────────────────────────────────

  def _check_missing_summary(self,
                             node: _nodes.MarkdownNode | _nodes.CodeNode,
                             rel: str) -> list[dict]:
    """
    Report scope nodes that have no `wiki_summary` / `summary` value.

    Args:
      node: Loaded node object.
      rel: Repo-relative POSIX path string.

    Returns:
      Zero or one finding.
    """
    if isinstance(node, _nodes.MarkdownNode):
      summary = node.wiki_summary
    else:
      summary = node.summary

    # summary present — no finding
    if summary:
      return []
    return [_build_finding(
      check    = self.CHECK_MISSING_SUMMARY,
      severity = SEV_INFO,
      message  = _MSG_NO_SUMMARY,
      node     = rel,
      fixable  = False,
    )]

  # ── check: unknown-axis ───────────────────────────────────────────────────

  def _check_unknown_axis(self,
                          node: _nodes.MarkdownNode | _nodes.CodeNode,
                          rel: str,
                          tag_axes: list[str]) -> list[dict]:
    """
    Report `wiki/*` tags whose axis is not declared in `tag_axes`.

    Args:
      node: Loaded node object.
      rel: Repo-relative POSIX path string.
      tag_axes: The scope's effective axis names — the repository vocabulary, narrowed.

    Returns:
      List of findings.
    """
    findings: list[dict] = []

    # guard: no axes configured — every tag would be flagged; skip
    if not tag_axes:
      return findings

    # Domain(wiki.taxonomy):
    # # The vault declares a tag's axis
    # A tag is built as an axis and a value inside it: the axis asks the question, the value answers it. The set of
    # axes is declared by the vault in advance and is closed; values inside an axis grow freely. An area of the
    # vault may narrow the set to the axes it actually uses, but never widen it.
    # A tag with an undeclared axis is either a typo or a new axis nobody declared. The two cases cannot be told
    # apart mechanically, so such a tag is only flagged: the choice between renaming the tag and extending the
    # vocabulary belongs to the operator.
    # An area with no axes available to it is not checked at all — otherwise every tag would fall under suspicion.

    # flag every tag whose axis the scope never declared
    axes_set = set(tag_axes)
    for tag in self._node_wiki_tags(node):
      # tag is `wiki/<axis>/<value...>`
      rest = tag[len(_WIKI_TAG_PREFIX):]
      axis = rest.split("/")[0] if "/" in rest else rest

      # a known axis produces no finding
      if axis in axes_set:
        continue
      findings.append(_build_finding(
        check    = self.CHECK_UNKNOWN_AXIS,
        severity = SEV_WARN,
        message  = f"tag '{tag}' uses unknown axis '{axis}' (not in tag_axes {tag_axes})",
        node     = rel,
        fixable  = False,
      ))
    return findings

  # ── check: dup-branch ─────────────────────────────────────────────────────

  def _check_dup_branch(self,
                        nodes: list[tuple[Path, _nodes.MarkdownNode | _nodes.CodeNode]]) -> list[dict]:
    """
    Report near-duplicate tag values within a single axis across all scope nodes.

    Heuristic: two values are near-duplicates when they are case-insensitively
    equal, one is a prefix of the other (min length `_DUP_PREFIX_MIN_LEN`), or
    their Levenshtein distance is ≤ `_DUP_EDIT_DIST_THRESHOLD`.  This check
    is report-only (never auto-fixed).  Values are grouped by the axis segment
    of each `wiki/<axis>/<value>` tag the nodes actually carry, not by the
    configured `tag_axes` — an unknown axis is flagged separately by
    `_check_unknown_axis`.

    Args:
      nodes: List of `(path, node)` pairs for all scope nodes.

    Returns:
      List of `WARN` findings, one per detected near-duplicate pair.
    """
    findings: list[dict] = []

    # Collect all distinct values per axis across the scope.
    axis_values: dict[str, set[str]] = {}
    for _, node in nodes:
      for tag in self._node_wiki_tags(node):
        rest = tag[len(_WIKI_TAG_PREFIX):]
        parts = rest.split("/", 1)

        # guard: tag has no value under the axis
        if len(parts) < 2:
          continue
        axis, value = parts[0], parts[1]
        axis_values.setdefault(axis, set()).add(value)

    # Domain(wiki.taxonomy):
    # # Near-duplicate branches inside one axis
    # Values inside an axis are entered by hand and split apart over time: one concept picks up two similar names,
    # and related nodes drift into different branches. Only values of the same axis are compared — the same name in
    # different axes is meaningful and is not duplication.
    # A split is signalled by three things: equality ignoring case, one value nesting in the other as a prefix while
    # both are at least `4` characters long, and an edit distance of no more than `3`. This is a heuristic, not a
    # proof, so it reports a candidate pair and never merges branches itself. The pair is unordered and is reported
    # once.

    # Check each pair of distinct values within the same axis.
    reported: set[tuple[str, str]] = set()
    for axis, values in sorted(axis_values.items()):
      val_list = sorted(values)
      for i, a in enumerate(val_list):
        for b in val_list[i + 1:]:
          # three signals stand in for "the operator meant the same branch": case-fold
          # equality, one value being a prefix of the other, and a small edit distance
          a_low, b_low = a.lower(), b.lower()
          is_dup = False
          if a_low == b_low:
            is_dup = True
          elif (
            len(a_low) >= _DUP_PREFIX_MIN_LEN
            and len(b_low) >= _DUP_PREFIX_MIN_LEN
            and (b_low.startswith(a_low) or a_low.startswith(b_low))
          ):
            is_dup = True
          elif _levenshtein(a_low, b_low) <= _DUP_EDIT_DIST_THRESHOLD:
            is_dup = True

          # order-independent pair key so the same duplicate is reported only once
          if is_dup:
            pair = (min(a, b), max(a, b))

            # a pair already reported is not reported again
            if pair in reported:
              continue
            reported.add(pair)
            findings.append(_build_finding(
              check    = self.CHECK_DUP_BRANCH,
              severity = SEV_WARN,
              message  = (
                f"near-duplicate values in axis '{axis}': "
                f"'{a}' vs '{b}' — consider consolidating"
              ),
              node     = "-",
              fixable  = False,
            ))
    return findings

  # ── check: broken-wiki-block ──────────────────────────────────────────────

  def _check_broken_wiki_block(self, node_paths: list[Path]) -> list[dict]:
    """
    Report code nodes whose `<wiki>` block has only one of its two markers, and code nodes that cannot be read.

    Skips markdown files (they have no `<wiki>` block) and skips files with
    unrecognised extensions (those aren't code nodes at all).

    Args:
      node_paths: All file paths returned by `find_all_nodes` for this scope.

    Returns:
      List of findings.
    """
    findings: list[dict] = []
    for p in node_paths:
      # guard: markdown files don't have <wiki> blocks
      if p.suffix.lower() == _MD_EXT:
        continue
      style = _nodes._comment_style(p.suffix.lower())

      # guard: unrecognised extension — not a code node
      if style is None:
        continue

      # an unreadable file is reported instead of aborting the whole sweep
      rel = p.relative_to(self._repo).as_posix()
      try:
        text = p.read_text(encoding = _ENCODING)
      except OSError:
        findings.append(_build_finding(
          check    = self.CHECK_BROKEN_WIKI_BLOCK,
          severity = SEV_WARN,
          message  = _MSG_UNREADABLE,
          node     = rel,
          fixable  = False,
        ))
        continue

      # the tags are matched per line, so the block is inspected line-wise
      lines = text.splitlines(keepends = True)

      # Check for unterminated block: open tag present without matching close tag.
      open_found = self._has_wiki_open(lines, style)
      close_found = self._has_wiki_close(lines, style)

      # either tag alone means the block cannot be parsed or rewritten safely
      if open_found and not close_found:
        findings.append(_build_finding(
          check    = self.CHECK_BROKEN_WIKI_BLOCK,
          severity = SEV_FAIL,
          message  = _MSG_OPEN_NO_CLOSE,
          node     = rel,
          fixable  = False,
        ))
      elif close_found and not open_found:
        findings.append(_build_finding(
          check    = self.CHECK_BROKEN_WIKI_BLOCK,
          severity = SEV_FAIL,
          message  = _MSG_CLOSE_NO_OPEN,
          node     = rel,
          fixable  = False,
        ))

    # Domain(wiki.graph):
    # # A managed region inside code
    # A wiki node can also be a code file: everything belonging to the wiki then lives in a comment bounded by a pair
    # of markers, an opening one and a closing one. The boundaries of the region are the only thing separating wiki
    # text from the author's own.
    # A single marker with no counterpart leaves the boundary undefined: where the region ends is unknown, so it can
    # be neither read nor rewritten safely, and the damage is only reported.
    # Comment syntax depends on the language of the file; a file in a language whose comment form is unknown is not a
    # code node and is not checked at all.

    # report-only: a malformed block is never rewritten, only surfaced
    return findings

  def _has_wiki_open(self, lines: list[str], prefix: str) -> bool:
    """
    Return True when the `<wiki>` open marker is present in `lines`.

    Args:
      lines: List of source lines.
      prefix: Comment prefix for the file (`"/*"` for block-comment languages).

    Returns:
      True when the open marker line is found.
    """
    if prefix == _nodes._BLOCK_COMMENT_SENTINEL:
      return any(ln.strip() == _WIKI_OPEN_BLOCK_LINE for ln in lines)
    return any(
      _nodes._strip_comment_prefix(ln.rstrip("\n").rstrip("\r"), prefix) == _WIKI_OPEN_TAG_STR
      for ln in lines
    )

  def _has_wiki_close(self, lines: list[str], prefix: str) -> bool:
    """
    Return True when the `</wiki>` close marker is present in `lines`.

    Args:
      lines: List of source lines.
      prefix: Comment prefix for the file (`"/*"` for block-comment languages).

    Returns:
      True when the close marker line is found.
    """
    if prefix == _nodes._BLOCK_COMMENT_SENTINEL:
      return any(ln.strip() == _WIKI_CLOSE_BLOCK_LINE for ln in lines)
    return any(
      _nodes._strip_comment_prefix(ln.rstrip("\n").rstrip("\r"), prefix) == _WIKI_CLOSE_TAG_STR
      for ln in lines
    )

  # ── check: scope-overlap ──────────────────────────────────────────────────

  def _check_scope_overlap(self, node_paths: list[Path]) -> list[dict]:
    """
    Report nodes of the audited scope that another scope in the same repo also claims.

    A node counts as claimed by another scope only when that scope's actual membership contains it, so the
    repository-wide exclusions, the scope's own topics index, and its frontmatter filter all apply.  A repo
    with a single configured scope yields nothing.  Report-only (never auto-fixed).

    Args:
      node_paths: All node file paths of the audited scope.

    Returns:
      One `WARN` finding per node claimed by more than one scope.
    """
    findings: list[dict] = []
    all_scopes = self._resolver.load_scopes()

    # guard: only one scope defined — overlap is impossible
    if len(all_scopes) < 2:
      return findings

    # Domain(wiki.scope):
    # # A node belongs to exactly one scope
    # For overlap purposes a scope claims a document exactly when the document is a member of that scope by the
    # ordinary membership rule: an including pattern matches, no exclusion matches (the scope's own and the
    # repository-wide ones), the document is not a generated topic catalogue, and it passes the scope's
    # frontmatter condition.
    # A document withdrawn from a scope by its frontmatter condition, by being a catalogue, or by a repository-wide
    # exclusion is therefore not a competing claim, and only real double membership is reported.
    # Competing claims are resolved not by priority but by separation: an overlap counts as a configuration error,
    # not as a situation that has a winner.
    # Double ownership means two topic indexes classify and link the same node independently, overwriting each
    # other's work. The only cure is narrowing the patterns, so an overlap is reported to the operator and never
    # resolved automatically.
    # A single configured scope has nothing to overlap with.

    # every other scope's real membership, enumerated once by the resolver's own rule
    other_members = {
      sid: set(self._resolver.find_all_nodes(scfg))
      for sid, scfg in all_scopes.items()
      if sid != self._scope_id
    }

    # the audited scope claims every node it was handed; list claimants in declaration order
    for p in node_paths:
      rel = p.relative_to(self._repo).as_posix()
      matching_scopes = [
        sid for sid in all_scopes
        if sid == self._scope_id or p in other_members.get(sid, set())
      ]

      # two claimants means two indexes would curate the same node against each other
      if len(matching_scopes) > 1:
        findings.append(_build_finding(
          check    = self.CHECK_SCOPE_OVERLAP,
          severity = SEV_WARN,
          message  = (
            f"node matched by multiple scopes: {matching_scopes} "
            "(narrow scope globs to resolve)"
          ),
          node     = rel,
          fixable  = False,
        ))
    return findings

  # ── check: mirror ─────────────────────────────────────────────────────────

  def _check_mirror(self) -> list[dict]:
    """
    Audit the scope's mirror wiring and content drift (report-only).

    Reports findings on how the scope's mirror is wired and on content drift between the
    mirror and its source.  The drift and staleness checks need the clone on disk and are
    skipped without one.

    Returns:
      List of findings: `WARN` for wiring, staleness and drift, and `FAIL` for a mirror file or its source that
      cannot be read and for a source that cannot be listed.
    """
    findings: list[dict] = []
    sync = _mirror.MirrorSync(repo = self._repo, scope_id = self._scope_id, cfg = self._cfg)

    # guard: no mirror block — the only defect possible is a leftover runtime clone
    if not sync.is_configured:
      if sync.clone_dir.is_dir():
        findings.append(_build_finding(
          check    = self.CHECK_MIRROR_ORPHAN_CLONE,
          severity = SEV_WARN,
          message  = (
            f"runtime clone exists at '{_mirror.RUNTIME_MIRRORS_REL}/{self._scope_id}' "
            "but the scope has no mirror block (leftover — safe to delete)"
          ),
        ))
      return findings

    # Domain(wiki.scope):
    # # A mirror of a foreign repository inside the vault
    # Foreign documents a scope needs are pulled into the vault as copies: the body belongs to the source, while the
    # wiki superstructure over it belongs to the receiving side. Hence five ways for a mirror to diverge from
    # expectations.
    # A copy on disk with no declared mirror is a leftover of an earlier configuration: nobody updates it, and
    # deleting it is safe. A declared mirror with no directory means synchronisation has never run.
    # A mirror directory not covered by the scope's patterns is the quietest defect: the files sit in place but never
    # become nodes, and the wiki simply does not see them.
    # How long ago the source was last consulted matters more than the age of the copy itself: freshness is measured
    # from the last fetch, and a threshold of `7` days separates a live mirror from a lagging one.
    # A divergence between the body of the copy and the source is an edit made around the wiki superstructure; the
    # next synchronisation will overwrite it, so the warning comes in advance.
    # A mirrored document, its source, or the source listing that cannot be read leaves its drift unknown. That is
    # reported as a failure of the audit itself and never as the absence of drift, and the other documents are
    # still compared.

    # a configured mirror whose directory never materialised has not been synced yet
    if not (self._repo / sync.mirror_path).is_dir():
      findings.append(_build_finding(
        check    = self.CHECK_MIRROR_DIR_MISSING,
        severity = SEV_WARN,
        message  = (
          f"mirror configured but '{sync.mirror_path}' does not exist "
          f"(run `lazycortex-wiki mirror-sync {self._scope_id}`)"
        ),
      ))

    # every mirrored file must fall under a paths glob, or it is silently not a node
    probe = f"{sync.mirror_path}/__probe__.md"
    matcher = _scope.GlobMatcher()
    if not any(matcher.match(probe, pat) for pat in self._cfg.get(_CFG_PATHS) or []):
      findings.append(_build_finding(
        check    = self.CHECK_MIRROR_UNCOVERED,
        severity = SEV_WARN,
        message  = (
          f"scope paths do not cover mirror_path '{sync.mirror_path}' — mirrored files are "
          f"silently not nodes (add '{sync.mirror_path}/**' to the scope's paths)"
        ),
      ))

    # guard: staleness and drift compare against the clone — skip without one
    if not sync.clone_dir.is_dir():
      return findings

    # a clone the routine stopped fetching means the mirror silently lags the source
    age_days = (time.time() - self._clone_fetch_time(sync.clone_dir)) / _SECONDS_PER_DAY
    if age_days > _MIRROR_STALE_DAYS:
      findings.append(_build_finding(
        check    = self.CHECK_MIRROR_STALE,
        severity = SEV_WARN,
        message  = (
          f"source clone last fetched {age_days:.0f} days ago "
          f"(> {_MIRROR_STALE_DAYS}) — the mirror may lag the source"
        ),
      ))

    # a source that cannot be listed leaves the drift unknown, which is reported rather than read as no drift
    try:
      source_files = sync.find_all_source_files()
    except _mirror.MirrorSourceError as error:
      findings.append(_build_finding(
        check    = self.CHECK_MIRROR_UNREADABLE,
        severity = SEV_FAIL,
        message  = f"mirror source could not be listed, drift not checked: {error}",
      ))
      return findings

    # body drift outside the wiki layer is work the next sync silently erases
    for source_rel in source_files:
      mirror_rel = f"{sync.mirror_path}/{source_rel}"
      mirror_abs = self._repo / mirror_rel

      # guard: not mirrored yet — nothing to drift
      if not mirror_abs.is_file():
        continue

      # one file that cannot be read or decoded, on either side, is reported and the files after it still compared
      try:
        mirror_side = sync.to_source_remainder(mirror_abs.read_text(encoding = _ENCODING))
        source_side = sync.to_source_remainder(
          (sync.clone_dir / source_rel).read_text(encoding = _ENCODING)
        )
      except (OSError, UnicodeError) as error:
        findings.append(_build_finding(
          check    = self.CHECK_MIRROR_UNREADABLE,
          severity = SEV_FAIL,
          message  = f"mirror file or its source could not be read: {type(error).__name__}: {error}",
          node     = mirror_rel,
        ))
        continue
      if mirror_side != source_side:
        findings.append(_build_finding(
          check    = self.CHECK_MIRROR_LOCAL_EDIT,
          severity = SEV_WARN,
          message  = _MSG_MIRROR_LOCAL_EDIT,
          node     = mirror_rel,
        ))
    return findings

  def _clone_fetch_time(self, clone_dir: Path) -> float:
    """
    Return the epoch timestamp of the clone's last fetch.

    Args:
      clone_dir: Absolute path of the runtime clone directory.

    Returns:
      Modification time of `.git/FETCH_HEAD` when present, of `.git`
      otherwise, falling back to the clone directory itself.
    """
    # the freshest signal wins: FETCH_HEAD is touched by every fetch
    for candidate in (
        clone_dir / _GIT_DIR_NAME / _FETCH_HEAD_NAME,
        clone_dir / _GIT_DIR_NAME,
        clone_dir,
    ):
      try:
        return candidate.stat().st_mtime
      except OSError:
        continue

    # nothing stat-able — treat as never fetched
    return 0.0

  # ── apply helpers ─────────────────────────────────────────────────────────

  def _apply_drop_see_also(self, finding: dict) -> None:
    """
    Remove the broken link from the node's See-also section.

    Args:
      finding: The finding dict; must carry `"node"` (rel path) and `"_target"`.
    """
    rel     = finding.get(_FK_NODE, "")
    target  = finding.get(_FK_TARGET, "")

    # guard: missing node path or target
    if not rel or rel == "-" or not target:
      return
    abs_path = self._repo / rel

    # guard: file absent
    if not abs_path.is_file():
      return
    node = _nodes.node_for(abs_path)

    # guard: unrecognised type
    if node is None:
      return
    if isinstance(node, _nodes.MarkdownNode):
      _drop_see_also_line(node, target)
    else:
      _drop_code_see_also_line(node, target)

  def _apply_rebase_see_also(self, finding: dict) -> None:
    """
    Rewrite the node's See-also targets to the canonical node-relative base.

    Re-reads the node from disk (a gloss refresh in the same run may have rewritten it)
    and re-applies its current items — `apply_link` normalises every target on write, so
    one call repairs every non-canonical line on the node and is a no-op once canonical.

    Args:
      finding: The finding dict; must carry `"node"` (rel path).
    """
    rel = finding.get(_FK_NODE, "")

    # guard: missing node path
    if not rel or rel == "-":
      return
    abs_path = self._repo / rel

    # guard: file absent
    if not abs_path.is_file():
      return
    node = _nodes.node_for(abs_path)

    # guard: unrecognised type
    if node is None:
      return
    if isinstance(node, _nodes.MarkdownNode):
      inner = node.see_also_inner or ""
      items = [ ln.strip() for ln in inner.splitlines() if ln.strip().startswith("- ") ]
    else:
      items = list(node.see_also)
    node.apply_link(see_also_lines = items)

  def _apply_refresh_gloss(self, finding: dict) -> None:
    """
    Refresh the stale gloss in the node's See-also section.

    Args:
      finding: The finding dict; must carry `"_node_obj"`, `"_target"`, and `"_new_gloss"`.
    """
    node      = finding.get(_FK_NODE_OBJ)
    target    = finding.get(_FK_TARGET, "")
    new_gloss = finding.get(_FK_NEW_GLOSS, "")

    # guard: missing data
    if node is None or not target or not new_gloss:
      return
    if isinstance(node, _nodes.MarkdownNode):
      _refresh_gloss_markdown(node, target, new_gloss)
    else:
      _refresh_gloss_code(node, target, new_gloss)

  # ── helpers ───────────────────────────────────────────────────────────────

  def _resolve_index_path(self) -> Path:
    """
    Return the absolute path to `topics.md` for this scope.

    Returns:
      Absolute `Path` derived from `cfg["topics_index"]` relative to
      the repository root, falling back to `DEFAULT_TOPICS_INDEX`.
    """
    return (self._repo / self._cfg.get(_CFG_TOPICS_INDEX, DEFAULT_TOPICS_INDEX)).resolve()

  def _node_wiki_tags(self,
                      node: _nodes.MarkdownNode | _nodes.CodeNode) -> list[str]:
    """
    Return the `wiki/*`-prefixed topic tags for either node type.

    For `MarkdownNode` this is `node.wiki_tags`; for `CodeNode` the plain
    `topics` list is prefixed with `wiki/` to produce canonical tag strings.

    Args:
      node: A loaded node object.

    Returns:
      List of `wiki/<axis>/<value>` tag strings.
    """
    if isinstance(node, _nodes.MarkdownNode):
      return node.wiki_tags

    # CodeNode topics are stored without the `wiki/` prefix.
    return [ f"{_WIKI_TAG_PREFIX}{t}" for t in node.topics ]


# ────────────────────────────────────────────────────────────────────────────
class DomainDoctor:
  """
  Integrity audit runner for the repo's domain-spec configuration.

  Repo-level (not per-scope): checks the `wiki.domains` section against the
  dictionary, the code's `Domain(…)` blocks, the generated docs, the wiki
  scopes, and the registered routines. Every finding is report-only — the
  repairs (edit the dictionary, run the knowledge sweep, rerun the sync, rerun
  the install) are operator moves.

  Attributes:
    CHECK_BLOCKS_UNVALIDATED: Check identifier for code that carries `Domain(…)` blocks while no dictionary
      exists to validate their groups.
    CHECK_DICTIONARY_MISSING: Check identifier for a configured dictionary file that is absent.
    CHECK_DOC_UNKNOWN: Check identifier for an output file matching no dictionary group.
    CHECK_GLOSS_MISSING: Check identifier for a dictionary group carrying no gloss line.
    CHECK_GROUP_UNKNOWN: Check identifier for a code group absent from the dictionary.
    CHECK_HASH_STALE: Check identifier for a group doc whose `domain_hash` diverged from the code.
    CHECK_OUTPUT_IN_SCOPE: Check identifier for a wiki scope whose globs reach the domain output tree.
    CHECK_ROUTINE_MISMATCH: Check identifier for `wiki.domains` and the domain routines disagreeing.
    CHECK_TAG_AXIS_UNKNOWN: Check identifier for a generated doc's tag whose axis is not
      declared in `wiki.tag_axes`.
    failure: Why the last run could not complete one of its checks, or `None` when every check completed or no
      run has happened yet. Read-only for callers.
  """

  # Check identifiers (canonical names).
  CHECK_BLOCKS_UNVALIDATED = "domain-blocks-unvalidated"
  CHECK_DICTIONARY_MISSING = "domain-dictionary-missing"
  CHECK_DOC_UNKNOWN        = "domain-doc-unknown"
  CHECK_GLOSS_MISSING      = "domain-gloss-missing"
  CHECK_GROUP_UNKNOWN      = "domain-group-unknown"
  CHECK_HASH_STALE         = "domain-hash-stale"
  CHECK_OUTPUT_IN_SCOPE    = "domain-output-in-scope"
  CHECK_ROUTINE_MISMATCH   = "domain-routine-mismatch"
  CHECK_TAG_AXIS_UNKNOWN   = "domain-tag-axis-unknown"

  def __init__(self, *, repo: Path) -> None:
    """
    Initialise the doctor for one repository.

    Args:
      repo: Absolute path to the repository root.
    """
    # config may be absent — run_all degrades to the routine-mismatch check alone
    self._repo = Path(repo).resolve()
    self._cfg = _domains.DomainConfig.load(self._repo)

    # no run yet, so no check has failed
    self.failure: str | None = None

  # ── public ────────────────────────────────────────────────────────────────

  def run_all(self) -> list[dict]:
    """
    Return the combined findings from every domain check.

    Guarantees:
      - The audit is report-only: no file, dictionary, generated doc, or settings entry is written.

    Notes:
      - Each run resets `failure`. A check that could not be completed leaves `failure` set to the reason, and
        the findings of the other checks are still returned.

    Returns:
      List of finding dicts (`check`, `severity`, `node`, `message`,
      `fixable`, `applied`); empty when domains are unconfigured, no
      domain routine is registered, and no `Domain(…)` block lacks a dictionary to validate it.
    """

    # Contract:
    # The domain audit is report-only: the run NEVER writes to any file, and NEVER changes
    # the dictionary, the generated docs, or the settings.

    # each run judges its own checks afresh
    self.failure = None

    # which domain routines are registered decides what an unconfigured repo can still report
    routines = self._registered_domain_routines()

    # guard: domains not configured — a leftover routine, and code that files knowledge with nothing to validate it
    if self._cfg is None:
      leftovers = [
        _build_finding(
          check    = self.CHECK_ROUTINE_MISMATCH,
          severity = SEV_WARN,
          message  = f"routine '{name}' registered but wiki.domains is not configured",
        )
        for name in routines
      ]
      return leftovers + self._check_blocks_unvalidated(None)

    # dictionary presence gates every content check
    findings: list[dict] = []
    dictionary_file = _domains.DomainDictionary(path = self._repo / self._cfg.dictionary)

    # guard: configured dictionary missing — content checks are meaningless without it
    if not dictionary_file.is_present():
      findings.append(_build_finding(
        check    = self.CHECK_DICTIONARY_MISSING,
        severity = SEV_FAIL,
        message  = f"wiki.domains configured but dictionary '{self._cfg.dictionary}' does not exist",
      ))
      findings += self._check_blocks_unvalidated(self._cfg)
      findings += self._check_routines(routines)
      return findings

    # Domain(wiki.domains):
    # # The group dictionary is the single source of truth
    # Domain knowledge lives as markup right inside the code and is published as one document per block, in a folder
    # per group opened by the group's folder note. The list of groups is set by the dictionary, and the dictionary
    # outranks the code: a group met in the code but not declared in the dictionary silently drops out of the build —
    # its knowledge reaches nowhere.
    # Hence four kinds of divergence. A group present in the code but absent from the dictionary — knowledge is lost.
    # A group declared without its gloss line — it stays unnamed in the index, and the overview of its folder note
    # has to be synthesised from the blocks alone. A file in the output tree that sits in no declared group's
    # folder, or the single document per group the earlier layout wrote beside the folder — it is left over from a
    # rename or a layout change, or was put there by a foreign hand; a path that a current document of the layout
    # owns is never foreign. A group's folder note lagging behind the code — the content of the group's blocks and
    # of the guarantees attributed to them is folded into a fingerprint, and a mismatch with the fingerprint
    # recorded in the folder note means the code was edited after the last build.
    # None of these divergences repairs itself: editing the dictionary, rebuilding, and re-registering the background
    # work are the operator's decisions.

    # content checks share one dictionary parse and one scanner, so the block and contract sweeps parse each
    # code file once
    dictionary = dictionary_file.read_groups()
    scanner = _domains.DomainScanner(repo = self._repo, code_globs = self._cfg.code)
    scanned = scanner.scan()
    contracts = scanner.scan_contracts()
    layout = _domains.DomainLayout(output = self._cfg.output)
    findings += self._check_group_unknown(dictionary, scanned)
    findings += self._check_gloss_missing(dictionary)
    findings += self._check_doc_unknown(dictionary, scanned, layout)
    findings += self._check_hash_stale(dictionary, scanned, contracts, layout)
    findings += self._check_tag_axis_unknown(dictionary, layout)
    findings += self._check_output_in_scope()
    findings += self._check_routines(routines)
    return findings

  # ── check: domain-blocks-unvalidated ──────────────────────────────────────

  def _check_blocks_unvalidated(self, cfg: _domains.DomainConfig | None) -> list[dict]:
    """
    Report code that carries `Domain(…)` blocks while no dictionary exists to validate their groups.

    Notes:
      - Asks the enabled language plugins for the blocks; a failure to learn them is reported on stderr, sets
        `failure`, and yields no finding.
      - Outside a git checkout no file is tracked, so no block is found and no finding is returned.

    Args:
      cfg: The domain configuration whose dictionary is known to be absent, or `None` when `wiki.domains` is not
        configured.

    Returns:
      One `WARN` finding counting the blocks and the files that carry them; empty when no block is found, or
      when domains are not configured and the conventional dictionary exists.
    """

    # Domain(wiki.domains):
    # # A dictionary becomes required once knowledge is filed
    # A domain-groups dictionary is the only thing a group named in code can be checked against. Code that files
    # no knowledge yet needs none. From the first knowledge block on, the dictionary's absence means every group
    # in the code goes unchecked: a misspelt group and an invented one pass for real ones. That holds whether the
    # domain tooling is configured and its dictionary file is gone, or the tooling was never configured and the
    # conventional dictionary does not exist either. The blocks are counted across every language an enabled
    # language plugin reads, so one finding speaks for the whole repository.

    # guard: unconfigured, but the conventional dictionary is there for the language checkers to validate against
    if cfg is None and (self._repo / _domains.DEFAULT_DICTIONARY).is_file():
      return []

    # guard: outside a git checkout no file is tracked, so no knowledge block is filed
    if _wiki_locator.find_checkout_toplevel(self._repo) is None:
      return []

    # the blocks of the configured scope, or of everything a language plugin reads when nothing is configured
    try:
      files = _sweep.resolve_scope(self._repo, []).files if cfg is not None else None
      blocks = _sweep.find_all_domain_blocks(self._repo, files)
    except _sweep.SweepRefusedError as error:
      self.failure = f"the knowledge blocks could not be counted: {error}"
      print(f"domain audit: {self.failure}", file = sys.stderr)
      return []

    # guard: no knowledge filed yet — nothing needs a dictionary
    if not blocks:
      return []

    # one finding for the repository, naming what to run for the situation at hand
    carriers = len({ block.path for block in blocks })
    where = (
      f"the dictionary '{cfg.dictionary}' does not exist — run /lazy-wiki.knowledge-sweep to build it"
      if cfg is not None else
      "wiki.domains is not configured and no dictionary exists — run /lazy-wiki.configure domains, "
      "then /lazy-wiki.knowledge-sweep"
    )
    return [ _build_finding(
      check    = self.CHECK_BLOCKS_UNVALIDATED,
      severity = SEV_WARN,
      message  = f"{len(blocks)} Domain(…) block(s) in {carriers} file(s) have no group validated: {where}",
    ) ]

  # ── check: domain-group-unknown ───────────────────────────────────────────

  def _check_group_unknown(self,
                           dictionary: dict[str, str],
                           scanned: dict[str, list[dict]]) -> list[dict]:
    """
    Report code groups the dictionary does not list.

    Args:
      dictionary: Group→gloss mapping from the dictionary file.
      scanned: Group→blocks mapping from the code scan.

    Returns:
      One `WARN` finding per unknown group, naming its carrier files.
    """
    findings: list[dict] = []
    for group in sorted(scanned):
      # listed or reserved — not a finding
      if group in dictionary or group == _domains.RESERVED_GROUP:
        continue
      files = sorted({ blk[_domains.BLOCK_PATH] for blk in scanned[group] })
      findings.append(_build_finding(
        check    = self.CHECK_GROUP_UNKNOWN,
        severity = SEV_WARN,
        message  = (
          f"group '{group}' used in code but absent from the dictionary "
          f"(files: {', '.join(files)}) — the routine skips it silently"
        ),
      ))
    return findings

  # ── check: domain-gloss-missing ───────────────────────────────────────────

  def _check_gloss_missing(self, dictionary: dict[str, str]) -> list[dict]:
    """
    Report dictionary groups declared without a gloss line.

    Args:
      dictionary: Group→gloss mapping from the dictionary file.

    Returns:
      One `WARN` finding per group whose gloss is empty.
    """
    # guard: unreachable without config — content checks run only when configured
    if self._cfg is None:
      return []

    # a gloss-less group reaches the index bare and the writer with nothing but its blocks
    findings: list[dict] = []
    for group in sorted(dictionary):
      # the group carries a gloss — nothing to report
      if dictionary[group]:
        continue
      findings.append(_build_finding(
        check    = self.CHECK_GLOSS_MISSING,
        severity = SEV_WARN,
        message  = (
          f"group '{group}' has no gloss line in the dictionary — its index line stays bare "
          "and the writer synthesises the doc's overview from the blocks alone"
        ),
        node     = self._cfg.dictionary,
      ))
    return findings

  # ── check: domain-output-in-scope ─────────────────────────────────────────

  def _check_output_in_scope(self) -> list[dict]:
    """
    Report wiki scopes whose globs reach generated docs in the output tree.

    Returns:
      One `WARN` finding per scope whose globs reach at least one generated doc, naming
      the first such doc. The tree is excluded structurally, so the finding reports a
      misleading glob rather than a contested file.
    """
    # guard: unreachable without config — content checks run only when configured
    if self._cfg is None:
      return []
    output_abs = self._repo / self._cfg.output

    # guard: no output tree yet — no file exists for two writers to fight over
    if not output_abs.is_dir():
      return []

    # Domain(wiki.domains):
    # # The domain document tree does not belong to the wiki
    # Group documents are generated from the code in full and rewritten on every build. Were the wiki's coverage to
    # span the same tree, the same files would end up with two writers: the build overwrites a document from the
    # code, while node curation edits that same document as an ordinary node, and the edits of one side vanish on
    # the next pass of the other.
    # The conflict is therefore ruled out structurally rather than by agreement: while the tree is configured at
    # all, it is excluded from every area of the vault, and no setting can hand it over. Coverage that reaches into
    # it is not a danger, only a lie about what the area covers — which is why it is reported.

    # replay every scope's own glob logic over the generated docs; one hit is one misleading glob
    findings: list[dict] = []
    matcher = _scope.GlobMatcher()
    docs = self._output_docs(output_abs)
    for sid, scfg in _scope.ScopeResolver(repo = self._repo).load_scopes().items():
      claimed = next(( rel for rel in docs if self._is_claimed_by_scope(scfg, rel, matcher) ), None)

      # this scope claims nothing under the output tree
      if claimed is None:
        continue
      findings.append(_build_finding(
        check    = self.CHECK_OUTPUT_IN_SCOPE,
        severity = SEV_WARN,
        message  = f"scope '{sid}' globs reach '{self._cfg.output}' — {_MSG_OUTPUT_IN_SCOPE}",
        node     = claimed,
      ))
    return findings

  def _output_docs(self, output_abs: Path) -> list[str]:
    """
    List the markdown files the output tree currently holds.

    Args:
      output_abs: Absolute path of the output directory.

    Returns:
      Sorted repo-relative POSIX paths of every `.md` file under the tree.
    """
    docs: list[str] = []
    for base, _dirs, files in os.walk(str(output_abs)):
      docs += [
        (Path(base) / fname).relative_to(self._repo).as_posix()
        for fname in files if fname.endswith(_MD_EXT)
      ]
    return sorted(docs)

  def _is_claimed_by_scope(self, scfg: dict, rel: str, matcher: _scope.GlobMatcher) -> bool:
    """
    Report whether one scope's globs claim a repo-relative path.

    Args:
      scfg: Scope-config dict as declared in `lazy.settings.json`.
      rel: Repo-relative POSIX path being tested.
      matcher: Glob matcher shared across the scan.

    Returns:
      True when an include glob hits and no exclude glob covers the file or a document it belongs to.
    """
    return (
      any(matcher.match(rel, pat) for pat in scfg.get(_CFG_PATHS) or [])
      and not _scope.is_excluded(self._repo, rel, scfg.get(_CFG_EXCLUDE) or [], matcher)
    )

  # ── check: domain-doc-unknown ─────────────────────────────────────────────

  def _check_doc_unknown(self,
                         dictionary: dict[str, str],
                         scanned: dict[str, list[dict]],
                         layout: _domains.DomainLayout) -> list[dict]:
    """
    Report files under the output tree that sit in no listed group's folder.

    Args:
      dictionary: Group→gloss mapping from the dictionary file.
      scanned: Group→blocks mapping from the code scan.
      layout: Path mapper for the output directory.

    Returns:
      One `WARN` finding per foreign file, the retired flat doc of a listed group
      included unless a live doc owns that path (the index itself is exempt).
    """
    # guard: unreachable without config — content checks run only when configured
    if self._cfg is None:
      return []
    output_abs = self._repo / self._cfg.output

    # guard: no output tree yet — nothing to check
    if not output_abs.is_dir():
      return []

    # the paths the current layout owns: the block doc of every block of a listed group
    live = {
      layout.doc_rel(group, slug)
      for group, blocks in scanned.items() if group in dictionary
      for blk in blocks
      if (slug := layout.slug_for(blk.get(_domains.BLOCK_HEADING) or ""))
    }

    # ... plus the folder note of every listed group with blocks, and every section note above them
    live.update(layout.folder_note_rel(group) for group in dictionary if scanned.get(group))
    live.update(
      layout.folder_note_rel(section)
      for section in layout.compute_section_prefixes([ group for group in dictionary if scanned.get(group) ])
    )

    # a retired flat path is foreign only while no live block doc or folder note of the current layout owns it
    legacy = { layout.legacy_doc_rel(group) for group in dictionary } - live

    # walk the output tree: every file under output must be the index or a file inside a listed group's folder
    findings: list[dict] = []
    for base, _dirs, files in os.walk(str(output_abs)):
      for fname in files:
        rel = (Path(base) / fname).relative_to(self._repo).as_posix()

        # the index file is engine-owned and always legal
        if rel == f"{self._cfg.output}/{_domains.INDEX_NAME}":
          continue
        ref = layout.classify(rel)

        # a current doc or section note is legal, and so is any file inside a listed group's
        # folder unless it is the flat doc the retired layout left beside that folder
        if rel in live or (ref is not None and ref.group in dictionary and rel not in legacy):
          continue
        findings.append(_build_finding(
          check    = self.CHECK_DOC_UNKNOWN,
          severity = SEV_WARN,
          message  = _MSG_DOC_UNKNOWN,
          node     = rel,
        ))
    return findings

  # ── check: domain-hash-stale ──────────────────────────────────────────────

  def _check_hash_stale(self,
                        dictionary: dict[str, str],
                        scanned: dict[str, list[dict]],
                        contracts: dict[str, list[dict]],
                        layout: _domains.DomainLayout) -> list[dict]:
    """
    Report groups whose folder note lags the code's block content.

    Args:
      dictionary: Group→gloss mapping from the dictionary file.
      scanned: Group→blocks mapping from the code scan.
      contracts: Group→contracts mapping from the code scan.
      layout: Path mapper for the output directory.

    Returns:
      One `WARN` finding per stale or missing group folder note.
    """
    findings: list[dict] = []
    for group in sorted(dictionary):
      blocks = scanned.get(group) or []

      # guard: no blocks in code — nothing to be stale against
      if not blocks:
        continue
      doc_rel = layout.folder_note_rel(group)
      stored = _domains.DomainPlanner.read_stored_hash(self._repo / doc_rel)
      digest = _domains.DomainPlanner.compute_group_hash(blocks, contracts.get(group) or [])

      # doc current — no finding
      if stored == digest:
        continue
      state = "missing" if stored is None else "stale"
      findings.append(_build_finding(
        check    = self.CHECK_HASH_STALE,
        severity = SEV_WARN,
        message  = f"group '{group}' folder note is {state} (run /wiki.domain-sync or wait for the routine)",
        node     = doc_rel,
      ))
    return findings

  # ── check: domain-tag-axis-unknown ────────────────────────────────────────

  def _check_tag_axis_unknown(self,
                              dictionary: dict[str, str],
                              layout: _domains.DomainLayout) -> list[dict]:
    """
    Report `wiki/<axis>/...` tags on generated domain docs whose axis is not
    declared in `wiki.tag_axes`.

    Args:
      dictionary: Group→gloss mapping from the dictionary file.
      layout: Path mapper for the output directory.

    Returns:
      One `WARN` finding per unknown axis, naming its first carrier doc;
      empty when `wiki.tag_axes` is unconfigured — the wiki-scope
      `_check_unknown_axis` skips for the same reason, or every tag would
      be flagged.
    """
    tag_axes = self._tag_axes()

    # guard: no axes configured — every tag would be flagged; skip
    if not tag_axes:
      return []
    axes_set = set(tag_axes)

    # one finding per unknown axis, naming the first doc that carries it
    carriers: dict[str, str] = {}
    for doc_rel in self._find_all_group_docs(dictionary, layout):
      for tag in _domains.DomainPlanner.read_stored_tags(self._repo / doc_rel):
        # guard: not a wiki tag — irrelevant to axis vocabulary
        if not tag.startswith(_WIKI_TAG_PREFIX):
          continue
        rest = tag[len(_WIKI_TAG_PREFIX):]
        axis = rest.split("/")[0] if "/" in rest else rest

        # a known axis has no carrier to record
        if axis in axes_set:
          continue
        carriers.setdefault(axis, doc_rel)

    # one finding per unknown axis collected above
    return [
      _build_finding(
        check    = self.CHECK_TAG_AXIS_UNKNOWN,
        severity = SEV_WARN,
        message  = f"tag axis '{axis}' not in wiki.tag_axes {tag_axes} (carrier: {doc_rel})",
        node     = doc_rel,
        fixable  = False,
      )
      for axis, doc_rel in sorted(carriers.items())
    ]

  def _find_all_group_docs(self, dictionary: dict[str, str], layout: _domains.DomainLayout) -> list[str]:
    """
    List every markdown file inside a listed group's folder.

    Args:
      dictionary: Group→gloss mapping from the dictionary file.
      layout: Path mapper for the output directory.

    Returns:
      Sorted repo-relative paths of the folder notes and block docs of listed groups.
    """
    # guard: unreachable without config, or no output tree yet
    if self._cfg is None or not (self._repo / self._cfg.output).is_dir():
      return []

    # every markdown file the layout places inside a listed group's folder
    docs: list[str] = []
    for base, _dirs, files in os.walk(str(self._repo / self._cfg.output)):
      for fname in files:
        rel = (Path(base) / fname).relative_to(self._repo).as_posix()
        ref = layout.classify(rel)
        if ref is not None and ref.group in dictionary:
          docs.append(rel)
    return sorted(docs)

  def _tag_axes(self) -> list[str]:
    """
    Return the repository-wide tag-axis vocabulary declared in `wiki.tag_axes`.

    Returns:
      The declared axis names, or `[]` when unconfigured or malformed.
    """
    axes = _scope.ScopeResolver(repo = self._repo).load_wiki().get(_KEY_TAG_AXES)
    return list(axes) if isinstance(axes, list) else []

  # ── check: domain-routine-mismatch ────────────────────────────────────────

  def _check_routines(self, routines: list[str]) -> list[dict]:
    """
    Report missing domain routines when the daemon is enabled.

    Args:
      routines: Names of the domain routines currently registered.

    Returns:
      One `WARN` finding per missing routine; empty when the daemon is off
      (a daemon-less repo legitimately runs `/wiki.domain-sync` by hand).
    """
    # guard: no daemon — routines are not expected
    if not self._is_daemon_enabled():
      return []
    return [
      _build_finding(
        check    = self.CHECK_ROUTINE_MISMATCH,
        severity = SEV_WARN,
        message  = f"wiki.domains configured but routine '{name}' is not registered (re-run /wiki.install)",
      )
      for name in _DOMAIN_ROUTINES
      if name not in routines
    ]

  # ── helpers ───────────────────────────────────────────────────────────────

  def _registered_domain_routines(self) -> list[str]:
    """
    List which of the domain routines the settings register.

    Returns:
      The registered domain-routine names, in canonical order.
    """
    routines = self._read_daemon_settings().get(_ROUTINES_KEY) or {}
    return [ name for name in _DOMAIN_ROUTINES if name in routines ]

  def _is_daemon_enabled(self) -> bool:
    """
    Report whether the background daemon is enabled for this repo.

    Returns:
      True when `daemon.enabled` is true in the settings; False otherwise.
    """
    daemon = self._read_daemon_settings().get(_DAEMON_KEY) or {}
    return bool(daemon.get(_DAEMON_ENABLED_KEY))

  def _read_daemon_settings(self) -> dict:
    """
    Read the settings file that holds the daemon's sections, at the toplevel of the checkout the repo sits in.

    Returns:
      Parsed settings, or an empty dict when the file is absent or invalid.
    """
    # the daemon's routines and switch live in the checkout toplevel's settings, even for a nested project
    settings_file = _wiki_locator.query_repo_root(self._repo) / _SETTINGS_PATH

    # guard: settings file does not exist
    if not settings_file.is_file():
      return {}
    try:
      with settings_file.open(encoding = _ENCODING) as fh:
        return json.load(fh)
    except (OSError, json.JSONDecodeError):
      # guard: unreadable or malformed settings — treat as empty
      return {}


# ----------------------------------------------------------------------------------------
class RetiredScopeSweep:
  """
  Cleanup of the wiki data a removed scope left in the documents it used to cover.

  Repo-level, run beside the per-scope audits: it looks at every markdown document of the repository, whatever
  scopes remain configured, none included.

  Attributes:
    CHECK_RETIRED_NODE: Check identifier for a document no scope covers that still carries curation.
    CHECK_RETIRED_INDEX: Check identifier for a topics index no configured scope owns.
  """

  # Check identifiers (canonical names).
  CHECK_RETIRED_NODE  = "retired-node"
  CHECK_RETIRED_INDEX = "retired-index"

  # Frontmatter marker of a topics index.
  _KEY_WIKI_ROLE      = "wiki_role"
  _VAL_TOPICS_INDEX   = "topics-index"

  # The lines `git grep` preselects candidates by; each candidate is read and decided on its own.
  _GREP_PATTERNS      = (
    "^wiki_summary:", "^wiki_connectors:", "^wiki_src_hash:", "^wiki_role:", "auto:see-also:start",
  )

  # `git grep` exits 1 when nothing matched, which is not a failure.
  _GREP_NO_MATCH      = 1

  # Messages of the two findings.
  _MSG_NODE           = "document carries wiki curation but no scope covers it (removed scope)"
  _MSG_INDEX          = "topics index belongs to no configured scope (removed scope)"

  def __init__(self, *, repo: Path, apply: bool = False) -> None:
    """
    Initialise the sweep for one repository.

    Args:
      repo: Absolute path to the repository root.
      apply: True to strip the curation and delete the indexes the sweep finds.
    """
    # the scopes that still stand decide what is retired
    self._repo = Path(repo).resolve()
    self._apply = apply
    self._resolver = _scope.ScopeResolver(repo = self._repo)

  # ── public ────────────────────────────────────────────────────────────────

  def run_all(self) -> list[dict]:
    """
    Return a finding for every document and topics index a removed scope left behind.

    Guarantees:
      - Without `apply` nothing is written.
      - With `apply`, a retired document loses only its summary, connectors, source hash and See-also
        section, and its frontmatter fences when no key is left between them, and a retired topics index is
        deleted; a document a configured scope covers is never
        touched, whatever its frontmatter filter says.

    Returns:
      Finding dicts (`check`, `severity`, `node`, `message`, `fixable`, `applied`), sorted by path.

    Raises:
      CalledProcessError: When git cannot list the repository's documents.
      OSError: When git cannot be started, or `apply` cannot rewrite or delete a file.
    """

    # Contract:
    # Without `apply` the sweep NEVER writes. With `apply`, a retired document loses only its summary,
    # connectors, source hash and See-also section, and its frontmatter fences when no key is left between
    # them, and a retired topics index is deleted; a document a
    # configured scope covers by its globs is NEVER touched, whatever its frontmatter filter says.

    # Domain(wiki.scope):
    # # What a removed scope leaves behind
    # Removing a scope ends the wiki's care for the documents it covered, so what the wiki wrote into them
    # goes too: the summary, the connector phrases, the source fingerprint and the See-also links, and the
    # scope's catalogue of topics. The topic tags and the pinned topics stay, because other tools write and
    # read them as well. A document still covered by another scope's patterns keeps everything, even while
    # that scope's frontmatter condition withdraws it for a moment. The cleanup runs whether or not any
    # scope remains.

    # the topics indexes the remaining scopes own are theirs, under their own name and under the file a link leads
    # to; a file a scope node links to is that scope's node too, as the scope itself lists it
    owned: set[str] = set()
    linked: set[str] = set()
    for cfg in self._resolver.load_scopes().values():
      index = Path(cfg.get(_CFG_TOPICS_INDEX) or DEFAULT_TOPICS_INDEX).as_posix()
      owned |= { index, *self._resolved_rel(index) }
      for link in self._resolver.find_all_linked_nodes(cfg):
        linked.update(self._resolved_rel(link))

    # each candidate is decided on its own text: an index or a curated document, owned or retired
    findings: list[dict] = []
    for rel in self._list_candidates():
      file = _textfile.TextFile(path = self._repo / rel)
      try:
        text = file.read()
      except (OSError, UnicodeDecodeError):
        # a document that cannot be read as text is not the sweep's to judge
        continue

      # guard: an index or a document that a remaining scope owns
      if rel in owned:
        continue
      if _nodes.read_scalar_field(text, self._KEY_WIKI_ROLE) == self._VAL_TOPICS_INDEX:
        findings.append(self._retire_index(rel))
        continue
      if rel in linked:
        continue
      if _nodes.carries_curation(text) and self._resolver.resolve_scope_by_path(rel, apply_filter = False) is None:
        findings.append(self._retire_node(rel, file, text))
    return findings

  # ── private ───────────────────────────────────────────────────────────────

  def _list_candidates(self) -> list[str]:
    """
    List the repository's markdown documents that may carry wiki data.

    Returns:
      Sorted repo-relative paths of the tracked, and the untracked but not ignored, markdown files with a line
      a wiki write leaves.

    Raises:
      CalledProcessError: When git fails for any reason other than finding nothing.
      OSError: When git cannot be started.
    """
    # one git pass preselects the files; ignored trees stay out, and a directory outside any checkout is searched as
    # plain files
    patterns = [ arg for pattern in self._GREP_PATTERNS for arg in ( "-e", pattern ) ]
    source = (
      [ "--untracked" ] if _wiki_locator.find_checkout_toplevel(self._repo) is not None
      else [ "--no-index", "--exclude-standard" ]
    )
    done = subprocess.run(
      [ "git", "grep", "-z", "-l", "-I", *source, *patterns, "--", "*.md" ],
      cwd = str(self._repo), capture_output = True, check = False,
    )

    # guard: nothing matched
    if done.returncode == self._GREP_NO_MATCH:
      return []
    if done.returncode != 0:
      raise subprocess.CalledProcessError(done.returncode, done.args, done.stdout, done.stderr)
    return sorted(os.fsdecode(name) for name in done.stdout.split(b"\0") if name)

  def _resolved_rel(self, rel: str) -> tuple[str, ...]:
    """
    Name the file a repo-relative path leads to, following every symbolic link on the way.

    Args:
      rel: Repo-relative path, possibly a link or under one.

    Returns:
      The repo-relative path of the file it leads to, alone in a tuple, or an empty tuple when it leads outside the
      repository.
    """
    try:
      return ( (self._repo / rel).resolve().relative_to(self._repo).as_posix(), )
    except ValueError:
      # a link that leads out of the repository names nothing the sweep looks at
      return ()

  def _retire_index(self, rel: str) -> dict:
    """
    Report a topics index no configured scope owns, deleting it when applying.

    Args:
      rel: Repo-relative path of the index.

    Returns:
      The `retired-index` finding.
    """
    # the index is deleted outright: no remaining scope rebuilds it
    if self._apply:
      (self._repo / rel).unlink()
    return _build_finding(
      check = self.CHECK_RETIRED_INDEX, severity = SEV_WARN, message = self._MSG_INDEX, node = rel,
      fixable = True, applied = self._apply,
    )

  def _retire_node(self, rel: str, file: _textfile.TextFile, text: str) -> dict:
    """
    Report a document no scope covers that still carries curation, stripping it when applying.

    Args:
      rel: Repo-relative path of the document.
      file: The document, as last read.
      text: The document's current text.

    Returns:
      The `retired-node` finding.
    """
    # the curation goes; the document's own content stays
    if self._apply:
      file.write(_nodes.strip_curation(text))
    return _build_finding(
      check = self.CHECK_RETIRED_NODE, severity = SEV_WARN, message = self._MSG_NODE, node = rel,
      fixable = True, applied = self._apply,
    )
