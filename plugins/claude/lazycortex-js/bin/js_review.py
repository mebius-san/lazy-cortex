"""
Guideline review phase for the JavaScript chk aggregator.

Builds the review manifest (changed JavaScript files plus every applicable guideline
layer), prints the dispatch directive for the lazy-js.code-reviewer agent,
and renders the agent's findings in the same shape the other checkers use.

The script never calls the agent itself unless CHK_REVIEW=headless is set — it also
runs from CI, where no LLM is available. A review that has been manifested but not
yet reviewed exits with PENDING_EXIT so it cannot pass unnoticed.

The phase is standalone, not a step of `chk all`, and runs at the end of a unit of
work rather than inside the edit loop.
"""

from __future__ import annotations

import argparse
import enum
import fnmatch
import hashlib
import json
import os
import re
import subprocess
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
import js_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from js_install_phases import Phase2Wrappers  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# One finding as written by the reviewer agent: file, line, severity, rule, message
type Finding = dict[str, object]

# Agent dispatched to perform the review
REVIEWER_AGENT = 'lazycortex-js:lazy-js.code-reviewer'

# Repo-relative directory holding manifests and findings
REVIEW_DIR = Path('.runtime') / 'lazy-js' / 'review'

# Exit code of a review that is manifested but not yet decided, distinct from a FAIL finding
PENDING_EXIT = 2

# File suffixes of the JavaScript sources a review covers
JS_SUFFIXES = ('.js', '.mjs', '.cjs')

# Directory never descended into when an explicit directory is expanded: installed packages are not the project's
# code
PRUNED_DIR = 'node_modules'

# Repo-relative JavaScript files the install run deploys and replaces on every run, read from the install phase's
# own list of what it deploys; never part of the default scope
MANAGED_MIRRORS = tuple(f'{Phase2Wrappers.TARGET_REL}/{name}' for _source, name in Phase2Wrappers.WRAPPERS
                        if name.endswith(JS_SUFFIXES))

# Guideline layers as (directory, filename pattern), outermost (canon) first
CANON_LAYER = ('references', 'lazy-js.*-guidelines.md')
OVERLAY_LAYER = ('docs/guidelines/js', '*.md')
RULES_LAYER = ('.claude/rules', '*.md')

# Project-wide note files read as the last overlay layer
PROJECT_NOTES = ['CLAUDE.md', '.claude/CLAUDE.md']

# Opening fence of a rule file's YAML frontmatter, and the two keys of it that declare a rule's scope
FRONTMATTER_FENCE = '---'
ALWAYS_LOADED_KEY = 'always_loaded'
PATHS_KEY = 'paths'

# A JavaScript suffix inside a declared glob: after a dot, or as one alternative of a brace group, and never the
# start of a longer suffix such as `.json` or `.jsx`
JS_GLOB = re.compile(r'(?:\.|[{,])\s*(?:js|mjs|cjs)(?![A-Za-z0-9])')

# Name pattern of a stored findings document
FINDINGS_PATTERN = '*.findings.json'

# Timestamp shapes: the one pairing a manifest file with its findings file, and the one recorded inside the manifest
STAMP_FORMAT = '%Y-%m-%d_%H-%M-%S'
GENERATED_FORMAT = '%Y-%m-%d %H:%M:%S UTC'

# The git executable and the queries the scope is built from
GIT = 'git'
GIT_IN_DIR = '-C'
GIT_CHANGED = ('diff', '--name-only')
GIT_UNTRACKED = ('ls-files', '--others', '--exclude-standard')
GIT_VERIFY = ('rev-parse', '--verify', '--quiet')
GIT_HEAD = 'HEAD'

# The Claude CLI call of a headless dispatch, and the environment switch that asks for one
CLAUDE_PROMPT = ('claude', '-p')
HEADLESS_ENV = 'CHK_REVIEW'
HEADLESS_VALUE = 'headless'

# Line endings: every content is hashed with LF endings, so a CRLF copy is the same content
CRLF = b'\r\n'
LF = b'\n'
NUL = b'\0'

# Summary lines of a rendered findings document, and the line of an empty scope
MSG_CLEAN = 'Success: no guideline issues found'
MSG_NO_SCOPE = 'review: SKIPPED — no changed JavaScript files in scope'
MSG_HEADLESS_FAILED = 'review: headless dispatch failed'
MSG_UNFINISHED = ('review: a pending review is unfinished work — dispatch the agent, or ask the operator '
                  'to waive this scope.')


# ----------------------------------------------------------------------------------------
class Layer(enum.StrEnum):
  """
  The guideline layers a review is judged against, in precedence order.

  Attributes:
    CANON: The guidelines shipped with the plugin.
    OVERLAY: The project's own additions to the canon.
    RULES: The repository rule files that govern JavaScript sources.
    PROJECT_NOTES: The project-wide note files.
  """

  CANON = 'canon'
  OVERLAY = 'overlay'
  RULES = 'rules'
  PROJECT_NOTES = 'project_notes'


# ----------------------------------------------------------------------------------------
class ManifestKey(enum.StrEnum):
  """
  The keys of a review manifest and of the findings document written back for it.

  Attributes:
    GENERATED: When the manifest was written.
    REPO: The repository root the review runs in.
    SCOPE_KEY: The content key identifying the reviewed scope.
    FILES: The repo-relative paths under review.
    GUIDELINES: The guideline layers mapped to their files.
    FINDINGS_PATH: Where the reviewer writes its findings document.
    BASE: The commit the reviewed change is diffed against; left out when it is the last commit.
    FINDINGS: The list of findings inside a findings document.
  """

  GENERATED = 'generated'
  REPO = 'repo'
  SCOPE_KEY = 'scope_key'
  FILES = 'files'
  GUIDELINES = 'guidelines'
  FINDINGS_PATH = 'findings_path'
  BASE = 'base'
  FINDINGS = 'findings'


# ----------------------------------------------------------------------------------------
class FindingKey(enum.StrEnum):
  """
  The keys of one finding.

  Attributes:
    FILE: The file the finding concerns.
    LINE: The line the finding concerns.
    SEVERITY: The finding's severity.
    RULE: The guideline rule the finding cites.
    MESSAGE: What is wrong.
  """

  FILE = 'file'
  LINE = 'line'
  SEVERITY = 'severity'
  RULE = 'rule'
  MESSAGE = 'message'


# ----------------------------------------------------------------------------------------
class Severity(enum.StrEnum):
  """
  The severities a finding may carry.

  Attributes:
    INFO: An observation that calls for no action.
    WARN: A divergence that does not block.
    FAIL: A violation that blocks.
  """

  INFO = 'INFO'
  WARN = 'WARN'
  FAIL = 'FAIL'


# Severity ordering — the highest one present decides the exit code
SEVERITY_RANK: dict[str, int] = { Severity.INFO: 0, Severity.WARN: 1, Severity.FAIL: 2 }

# Rule name printed for a finding that cites none
DEFAULT_RULE = 'guideline'

# How a rule file's undecodable bytes are read: replaced, so one bad byte never hides the rule's declared scope
DECODE_ERRORS = 'replace'


def find_all_matching(base: Path, pattern: str) -> list[Path]:
  """
  List the files of one flat directory whose names match a pattern.

  Args:
    base: Directory to list.
    pattern: fnmatch pattern applied to the file name.

  Returns:
    Sorted paths of the matching files; empty when the directory is absent.
  """
  # guard: the layer directory does not exist in this repo
  if not base.is_dir():
    return []

  # a stable order keeps the manifests built from this listing reproducible
  return sorted(base / name for name in os.listdir(base)
                if fnmatch.fnmatch(name, pattern) and (base / name).is_file())


def find_all_js_files(base: Path) -> list[Path]:
  """
  List every JavaScript file under a directory tree.

  Args:
    base: Directory to walk.

  Returns:
    Sorted paths of the JavaScript files found below it, installed packages left out.
  """
  found: list[Path] = []
  for root, dirs, names in os.walk(base):
    # installed packages are never the project's own code
    dirs[:] = [name for name in dirs if name != PRUNED_DIR]
    found.extend(Path(root) / name for name in names if name.endswith(JS_SUFFIXES))

  # os.walk yields directories in arbitrary order — sort so callers see one stable tree
  return sorted(found)


def run_git(repo: Path, *args: str) -> list[str]:
  """
  Run a git command in the repo and return its stdout lines.

  Args:
    repo: Repository root the command runs in.
    args: Git arguments following the executable name.

  Returns:
    Non-empty stdout lines, or an empty list when git fails or is absent.
  """
  # git may be missing or the directory may not be a repo — treat both as "no scope"
  try:
    out = subprocess.run([GIT, GIT_IN_DIR, str(repo), *args],
                         capture_output = True, text = True, check = False, encoding = "utf-8")
  except OSError:
    return []

  # guard: git reported a failure, nothing usable on stdout
  if out.returncode != 0:
    return []

  # blank lines carry no path, they would poison the scope
  return [line for line in out.stdout.splitlines() if line]


def resolve_scope(repo: Path, paths: list[str], base: str | None = None, *, start: Path | None = None) -> list[str]:
  """
  Resolve the set of JavaScript files under review.

  Guarantees:
    - Returns paths deduplicated and sorted, regardless of which scope source produced them.
    - When explicit paths are given, they fully determine the scope; the default diff-based
      scope is never combined with them.

  Notes:
    - The default scope leaves out the JavaScript files the install run deploys and replaces; naming one of them
      as an explicit path still reviews it.

  Args:
    repo: Repository root.
    paths: Explicit paths passed on the command line; empty means "current diff".
    base: Git ref the diff is taken against; None means the last commit. A unit of
      work that landed intermediate commits names its starting ref here, so the
      review covers the whole unit rather than the tail after the last commit.
    start: Directory a relative explicit path is taken from; None means the repository root.

  Returns:
    Sorted repo-relative paths of the JavaScript files to review.

  Raises:
    ValueError: An explicit path, once its links are followed, lies outside the repository; the message names the
      path as it was given.
  """

  # Domain(pytool.pipeline-idempotency):
  # # Review scope for a unit of JavaScript work
  # The set of files a review covers is either an explicit list the caller names, or — when none
  # is given — every JavaScript file changed since a base point plus every new untracked one. The
  # base point defaults to the last commit, but a unit of work that landed several intermediate
  # commits can move it back to where the work started, so the whole unit is reviewed together
  # instead of only the tail since the latest commit. A bare current-directory marker handed down
  # by an outer pipeline counts as "no explicit list", not as a request to review the entire tree.
  # A named directory stands for the project's own files below it, never for the packages installed there.

  # Contract:
  # The returned paths are always deduplicated and sorted, regardless of whether the
  # scope comes from explicit paths or from the git-diff default.

  # Contract:
  # When explicit paths are given, they fully determine the review scope; the
  # diff-based default scope is never combined with them.

  # a bare '.' is the aggregator's default target, not a request to review the whole tree
  explicit = [raw for raw in paths if raw not in ('.', './')]

  # explicit paths win — expand directories, keep files
  if explicit:
    found: list[str] = []
    for raw in explicit:
      target = ((start or repo) / raw).resolve()

      # guard: the review covers this repository's files only, and a path that leaves it has no repo-relative name
      if not target.is_relative_to(repo):
        raise ValueError(f'path {raw!r} resolves outside the repository {repo}')

      # a directory stands for the JavaScript files below it, a file for itself
      if target.is_dir():
        found.extend(str(found_js.relative_to(repo)) for found_js in find_all_js_files(target))
      elif target.suffix in JS_SUFFIXES and target.is_file():
        found.append(str(target.relative_to(repo)))
    return sorted(set(found))

  # default scope — everything the working tree changed against the base ref, plus untracked
  changed = run_git(repo, *GIT_CHANGED, base or GIT_HEAD)
  changed += run_git(repo, *GIT_UNTRACKED)

  # Domain(pytool.pipeline-idempotency):
  # # Install-managed files stay out of a default JavaScript review
  # A file the install run deploys into the project and replaces on every run is the plugin's text, not the
  # project's: a finding in it could only be fixed in the plugin. So the default scope, built from what changed,
  # leaves such a file out even when it shows up as new or changed. Naming it explicitly still reviews it.

  # a path can appear in both git queries, and a deleted file still shows up in the diff
  return sorted({ name for name in changed
                  if name.endswith(JS_SUFFIXES) and name not in MANAGED_MIRRORS and (repo / name).is_file() })


def is_rule_for_js(text: str) -> bool:
  """
  Decide whether a rule file governs JavaScript sources.

  Args:
    text: Full rule file content.

  Returns:
    True when the rule's frontmatter carries an `always_loaded` key (its value is the reason, not a switch)
    or its declared `paths` scope names a JavaScript glob. Body mentions of `.js` do not count — only the
    frontmatter scope does.
  """

  # Domain(pytool.pipeline-idempotency):
  # # Rule-file eligibility for a JavaScript review
  # A repository rule file only enters a JavaScript review's guideline set when its declared scope
  # says so: either its frontmatter carries the always-loaded marker, or its scope explicitly
  # names a JavaScript file glob — one ending in a JavaScript suffix or listing one among
  # alternatives. A glob for a longer suffix that merely starts the same way, such as a data or
  # markup file type, names no JavaScript file. The marker counts by its mere presence: its value
  # is a free-text reason for loading the rule everywhere, not a switch. A rule whose body merely
  # mentions JavaScript source files in prose, without declaring that scope, is left out — only
  # the declared scope decides membership, never incidental wording.

  # guard: no frontmatter at all, the rule declares no scope
  if not text.startswith(FRONTMATTER_FENCE):
    return False

  # find where the frontmatter ends so only the declared scope is inspected, never the body
  closing = text.find(f'\n{FRONTMATTER_FENCE}', len(FRONTMATTER_FENCE))

  # guard: unterminated frontmatter, treat the rule as unscoped
  if closing < 0:
    return False

  # the scope declaration is whatever sits between the two fences
  front = text[len(FRONTMATTER_FENCE):closing]

  # only the `always_loaded` and `paths` keys declare scope; every other key is prose
  in_paths = False
  for line in front.splitlines():
    # a top-level key opens a new entry and closes any `paths` list above it
    if line and not line[0].isspace() and not line.startswith('-'):
      key, _sep, value = line.partition(':')
      key = key.strip()

      # an always-loaded rule governs every file
      if key == ALWAYS_LOADED_KEY:
        return True
      in_paths = key == PATHS_KEY

      # an inline `paths` value carries its globs on the key line itself
      if in_paths and JS_GLOB.search(value):
        return True
      continue

    # a list item under `paths` is one declared glob
    if in_paths and JS_GLOB.search(line):
      return True

  # neither key declared a scope that reaches JavaScript files
  return False


def collect_guidelines(repo: Path, plugin_root: Path) -> dict[str, list[str]]:
  """
  Collect every guideline layer the reviewer must read, canon first.

  Guarantees:
    - The returned mapping preserves insertion order canon, overlay, rules, project_notes; a layer that appears
      later in this order takes precedence over one that appears earlier when their guidance conflicts.

  Args:
    repo: Repository root — source of the overlay, rule, and note layers.
    plugin_root: Plugin root — source of the canonical guidelines.

  Returns:
    Layer name mapped to the paths belonging to it; empty layers are omitted.

  Raises:
    OSError: A rule file of the repository cannot be read.
  """

  # Domain(pytool.pipeline-idempotency):
  # # Guideline layer precedence for a JavaScript code review
  # A review is built from up to four guideline layers, read in a fixed order: the shipped canon
  # first, the project's own overlay next, repository rule files scoped to JavaScript sources after
  # that, and project-wide notes last. Where the overlay repeats or contradicts the canon, the
  # overlay wins — a project narrows or replaces a canon rule by adding an overlay entry rather
  # than editing the canon.

  # Contract:
  # The returned mapping preserves insertion order canon, overlay, rules, project_notes;
  # a layer that appears later in this order takes precedence over one that appears
  # earlier when their guidance conflicts.

  # canonical guidelines ship with the plugin and are read by absolute path
  layers: dict[str, list[str]] = {
    Layer.CANON: [str(found) for found in find_all_matching(plugin_root / CANON_LAYER[0], CANON_LAYER[1])],
  }

  # project overlay overrides the canon on conflict
  overlay = [str(found.relative_to(repo))
             for found in find_all_matching(repo / OVERLAY_LAYER[0], OVERLAY_LAYER[1])]
  if overlay:
    layers[Layer.OVERLAY] = overlay

  # session rules that scope themselves to JavaScript files
  rules = []
  for rule in find_all_matching(repo / RULES_LAYER[0], RULES_LAYER[1]):
    if is_rule_for_js(rule.read_text(encoding = 'utf-8', errors = DECODE_ERRORS)):
      rules.append(str(rule.relative_to(repo)))
  if rules:
    layers[Layer.RULES] = rules

  # project-wide notes are the last overlay layer
  notes = [name for name in PROJECT_NOTES if (repo / name).is_file()]
  if notes:
    layers[Layer.PROJECT_NOTES] = notes

  # insertion order is canon-first, which is the precedence the reviewer must read them in
  return layers


def compute_scope_key(repo: Path, files: list[str], guidelines: dict[str, list[str]], *,
                      base: str | None = None) -> str:
  """
  Build a content key identifying this exact review scope.

  Guarantees:
    - Identical file lists (same order, identical contents) combined with identical guideline mappings
      (same layers, same order, identical guideline contents) and the same base commit always produce the same
      digest, regardless of machine or process; contents that differ only in CRLF versus LF line endings, in
      reviewed files or in guideline files, count as identical.
    - A change in the content of any guideline file produces a different digest, so the earlier verdict
      is not reused.
    - A different base commit, or a base where there was none, produces a different digest: the reviewer judges
      the change against the base, so a verdict on another change is not reused.

  Args:
    repo: Repository root.
    files: Repo-relative paths under review.
    guidelines: Guideline layers mapped to the paths of their guideline files, as handed to the reviewer.
    base: Commit the reviewed change is diffed against; None means the last commit.

  Returns:
    Hex digest over every reviewed file's path and content, every guideline file's layer, name and content, and
    the base commit when one is given — stable across re-runs that changed nothing, so an already-reviewed scope
    is not re-dispatched.

  Raises:
    OSError: A reviewed file or a guideline file cannot be read.
  """

  # Domain(pytool.pipeline-idempotency):
  # # JavaScript review scope identity
  # A review scope is identified by a hash over every reviewed file's path and content and over the content
  # of every guideline layer the review is judged against: the shipped canon, the project overlay, the
  # JavaScript-scoped rules and the project notes, the same layers the reviewer is handed. Each guideline is
  # identified by its layer and file name plus its content. It is never identified by a timestamp or a
  # scope description. All content, reviewed files and guidelines alike, is read with LF line endings,
  # so a CRLF copy counts as the same content. Two runs that hash to the same value are the same review:
  # the later run reuses the earlier verdict instead of dispatching a fresh review, so an unmodified
  # scope is never reviewed twice. A verdict is only valid for the guidelines it was judged against, so
  # when any guideline changes, an otherwise unchanged scope is a new review and the earlier verdict is
  # not reused.

  # Contract:
  # Two calls given the same file list and the same guideline mapping always return the same digest, on any
  # machine and in any process. The file lists must match in order and contents; the mappings must match in
  # layers, layer order and guideline contents. Contents that differ only in CRLF versus LF line endings,
  # in reviewed files or in guideline files, count as identical.

  # Contract:
  # A change in the content of any guideline file yields a different digest, so a verdict reached under the
  # earlier guidelines is never reused.

  # Contract:
  # A different base commit, or a base where there was none, yields a different digest: part of the review judges
  # the change against its base, so a verdict reached on another change is never reused. A scope reviewed without
  # a base keeps the digest it had before the base entered the key.

  digest = hashlib.sha256()
  for name in files:
    digest.update(name.encode('utf-8'))
    digest.update((repo / name).read_bytes().replace(CRLF, LF))

  # every guideline the verdict was judged against is part of the scope; canon paths are absolute,
  # so only the layer, the file name and the content enter the digest to keep it machine-independent
  for layer, paths in guidelines.items():
    digest.update(NUL + layer.encode('utf-8'))
    for path in paths:
      digest.update(NUL + Path(path).name.encode('utf-8') + NUL)
      digest.update((repo / path).read_bytes().replace(CRLF, LF))

  # the change is judged against its base, so the same files against another base are another review; a scope
  # without a base adds nothing here
  if base is not None:
    digest.update(NUL + ManifestKey.BASE.encode('utf-8') + NUL + base.encode('utf-8'))

  # the digest is the cache key — identical content means the scope is already reviewed
  return digest.hexdigest()


def find_cached(review_dir: Path, key: str) -> Path | None:
  """
  Find findings already produced for this scope key.

  Guarantees:
    - When several stored findings documents match the same scope key, the most
      recently generated one is returned.

  Args:
    review_dir: Directory holding previous manifests and findings.
    key: Scope key of the current review.

  Returns:
    Path of the matching findings file, or None when the scope is not reviewed yet.
  """

  # Contract:
  # When several stored findings documents match the same scope key, the most
  # recently generated one is returned; older matching verdicts are never surfaced.

  # guard: nothing reviewed in this repo so far
  if not review_dir.is_dir():
    return None

  # newest first — a scope reviewed twice keeps the latest verdict, and unreadable files are skipped
  for found in reversed(find_all_matching(review_dir, FINDINGS_PATTERN)):
    try:
      data = json.loads(found.read_text(encoding = 'utf-8'))
    except (OSError, ValueError):
      continue
    if isinstance(data, dict) and data.get(ManifestKey.SCOPE_KEY) == key:
      return found

  # no stored document covers this scope, it has to be reviewed anew
  return None


def load_findings(path: Path) -> list[Finding]:
  """
  Load a findings document written by the reviewer agent.

  Args:
    path: Findings file path.

  Returns:
    The findings list, every item an object; an empty list when the document carries none.

  Raises:
    SystemExit: The file is missing, is not valid JSON, is not a JSON object, or carries findings that are not a
      list of objects; the exit code is 1 and the reason is on stderr, naming the file.
  """
  # guard: a document that cannot be read or parsed holds no verdict
  try:
    data = json.loads(path.read_text(encoding = 'utf-8'))
  except (OSError, ValueError) as error:
    print(f'review: cannot read findings from {path}: {error}', file = sys.stderr)
    raise SystemExit(1) from error

  # guard: only an object can carry the findings list
  if not isinstance(data, dict):
    print(f'review: findings document {path} is not a JSON object: found {type(data).__name__}', file = sys.stderr)
    raise SystemExit(1)

  # a document carrying no findings is a clean review, not a malformed one
  findings = data.get(ManifestKey.FINDINGS)
  if findings is None:
    return []

  # guard: a verdict is rendered finding by finding, so anything but a list of objects cannot be rendered
  if not isinstance(findings, list) or not all(isinstance(item, dict) for item in findings):
    print(f'review: findings document {path} carries {ManifestKey.FINDINGS!r} that is not a list of objects',
          file = sys.stderr)
    raise SystemExit(1)
  return findings


def print_findings(findings: list[Finding]) -> int:
  """
  Print findings in the checker output shape and decide the exit code.

  Guarantees:
    - Returns 1 exactly when at least one finding carries FAIL severity; WARN and INFO
      findings alone never produce a non-zero result.

  Args:
    findings: Findings loaded from the reviewer's document.

  Returns:
    1 when at least one FAIL is present, 0 otherwise.
  """

  # Domain(pytool.checker-severity):
  # # Severity vocabulary and the blocking threshold of a JavaScript review
  # A reviewer is expected to give every finding one severity drawn from a closed three-level
  # vocabulary: informational, warning, or failure. The reading side is tolerant rather than
  # strict: a finding with no severity is taken as a warning, and a value outside the vocabulary
  # is printed as given and ranked as a warning. A phase's overall verdict follows the single worst
  # severity present across all its findings — one failure anywhere blocks the pipeline outright,
  # while a set containing only warnings or informational notes is surfaced without blocking it.

  # Contract:
  # Returns 1 exactly when at least one finding carries FAIL severity; any number of
  # WARN or INFO findings alone never produces a non-zero return.

  # a clean review still prints a summary line
  if not findings:
    print(MSG_CLEAN)
    return 0

  # render every finding in the shape the other checkers use, tracking the worst severity seen
  worst = 0
  for item in findings:
    severity = str(item.get(FindingKey.SEVERITY, Severity.WARN)).upper()
    worst = max(worst, SEVERITY_RANK.get(severity, SEVERITY_RANK[Severity.WARN]))
    print(f"{item.get(FindingKey.FILE, '?')}:{item.get(FindingKey.LINE, 0)}: {severity.lower()}: "
          f"[{item.get(FindingKey.RULE, DEFAULT_RULE)}] {item.get(FindingKey.MESSAGE, '')}")

  # a single FAIL anywhere in the set has to block the pipeline
  counts = f'{len(findings)} finding(s)'
  if worst >= SEVERITY_RANK[Severity.FAIL]:
    print(f'Found blocking guideline issues: {counts}')
    return 1

  # only INFO/WARN survived — surface them without failing the run
  print(f'Found non-blocking guideline issues: {counts}')
  return 0


def write_manifest(repo: Path, files: list[str], key: str,
                   guidelines: dict[str, list[str]], *, base: str | None = None) -> tuple[Path, Path]:
  """
  Write the review manifest for the current scope.

  Guarantees:
    - The `findings_path` recorded in the manifest is exactly where the reviewer agent
      must write its verdict, and the headless dispatch reads the verdict from there.
    - The manifest carries a `base` key exactly when the review is taken against a base commit, holding that
      commit; without the key the reviewed change is the working tree against the last commit.

  Args:
    repo: Repository root.
    files: Repo-relative paths under review.
    key: Scope key of the current review.
    guidelines: Guideline layers mapped to the paths of their guideline files, recorded in the manifest as given.
    base: Commit the reviewed change is diffed against; None means the last commit.

  Returns:
    Manifest path and the findings path the agent is expected to write.
  """
  stamp = datetime.now(UTC).strftime(STAMP_FORMAT)
  review_dir = repo / REVIEW_DIR
  review_dir.mkdir(parents = True, exist_ok = True)

  # the shared timestamp is what pairs a manifest with the findings file written back for it
  manifest_path = review_dir / f'{stamp}.json'
  findings_path = review_dir / f'{stamp}.findings.json'

  # Contract:
  # The `findings_path` recorded in the manifest is the exact path the reviewer agent
  # must write its verdict to, and the headless dispatch reads the verdict from there.

  # the manifest carries everything the reviewer needs, so it discovers nothing on its own
  manifest = {
    ManifestKey.GENERATED: datetime.now(UTC).strftime(GENERATED_FORMAT),
    ManifestKey.REPO: str(repo),
    ManifestKey.SCOPE_KEY: key,
    ManifestKey.FILES: files,
    ManifestKey.GUIDELINES: guidelines,
    ManifestKey.FINDINGS_PATH: str(findings_path.relative_to(repo)),
  }

  # Contract:
  # The manifest carries a `base` key exactly when the review is taken against a base commit, and the key holds
  # that commit. The reviewer agent diffs each file against it; a manifest without the key means the working tree
  # against the last commit.

  # the reviewer reads the change from the same base the scope was built from
  if base is not None:
    manifest[ManifestKey.BASE] = base
  manifest_path.write_text(json.dumps(manifest, indent = 2) + '\n', encoding = 'utf-8')

  # the caller needs both paths to print the dispatch directive and the render command
  return manifest_path, findings_path


def dispatch_headless(repo: Path, manifest_path: Path) -> int:
  """
  Run the reviewer agent through the Claude CLI and render its findings.

  Args:
    repo: Repository root the CLI runs in.
    manifest_path: Manifest the agent reads.

  Returns:
    Exit code from rendering the findings, or 1 when the CLI is unavailable.
  """
  prompt = (f'Dispatch the {REVIEWER_AGENT} agent against the review manifest at '
            f'{manifest_path}. Return nothing; the agent writes its findings file.')

  # the CLI is optional — a machine without it falls back to the manifest workflow
  try:
    result = subprocess.run([*CLAUDE_PROMPT, prompt], cwd = str(repo), check = False)
  except OSError as error:
    print(f'review: headless mode requested but the claude CLI is unavailable: {error}',
          file = sys.stderr)
    return 1

  # guard: the CLI itself failed, there is nothing to render
  if result.returncode != 0:
    print(MSG_HEADLESS_FAILED, file = sys.stderr)
    return 1

  # the manifest is authoritative about where the findings land — never recompute that path
  findings_path = repo / json.loads(manifest_path.read_text(encoding = 'utf-8'))[ManifestKey.FINDINGS_PATH]

  # guard: the agent produced no findings document
  if not findings_path.is_file():
    print(f'review: agent wrote no findings at {findings_path}', file = sys.stderr)
    return 1

  # headless runs render the verdict themselves, there is no operator step in between
  return print_findings(load_findings(findings_path))


def format_from_start(path: Path, start: Path) -> str:
  """
  Write a path the way a command started in a directory has to name it.

  Args:
    path: Absolute path to name.
    start: Directory the command is started in.

  Returns:
    The path relative to `start`, climbing out of it where needed; the absolute path when no relative one
    exists, as between two drives.
  """
  # guard: two drives of one machine share no relative path
  try:
    return os.path.relpath(path, start)
  except ValueError:
    return str(path)


def cmd_review(repo: Path, plugin_root: Path, paths: list[str], base: str | None = None, *,
               start: Path | None = None) -> int:
  """
  Build the manifest for the current scope and print the dispatch directive.

  Guarantees:
    - An unresolvable base ref is refused outright: the run exits 1, prints a diagnostic,
      and writes no manifest, instead of reporting an empty scope.
    - A scope whose content exactly matches a previously reviewed scope reuses that
      review's findings instead of being dispatched again.
    - PENDING_EXIT is returned only for a scope that has just been manifested and not yet
      judged; it is never conflated with the success (0) or failure (1) codes.
    - A review taken against a base ref records the commit that ref names in the manifest, and a verdict
      reached against another base, or against none, is not reused for it.
    - The manifest path and the render command a pending review prints name their files from `start`, so the
      printed command works when it is run from the directory the review was started in.

  Args:
    repo: Repository root.
    plugin_root: Plugin root holding the canonical guidelines.
    paths: Explicit paths, or empty for the current diff.
    base: Git ref the diff is taken against, or None for the last commit.
    start: Directory a relative explicit path is taken from, and the printed paths are written for; None means
      the repository root.

  Returns:
    Process exit code — PENDING_EXIT while the review is undecided, 1 on a FAIL finding,
    1 on an unresolvable base ref, 1 on an explicit path outside the repository, 1 on a reviewed file or a
    guideline that cannot be read, else 0. Each refusal prints one line on stderr naming its cause and writes
    no manifest.

  Raises:
    SystemExit: The findings document stored for an unchanged scope is not a readable findings document.
  """

  # Contract:
  # An unresolvable base ref is refused outright: the run exits 1, prints a
  # diagnostic, and writes no manifest, instead of reporting an empty scope.

  # guard: an unknown ref would diff against nothing and report an empty scope, which reads
  # exactly like "nothing to review" — a typo must fail loudly instead of waiving the phase
  resolved = run_git(repo, *GIT_VERIFY, f'{base}^{{commit}}') if base else []
  if base and not resolved:
    print(f'review: base ref {base!r} does not resolve to a commit', file = sys.stderr)
    return 1

  # a ref may move on, so the commit it names now is what the key and the manifest carry
  base_commit = resolved[0] if resolved else None

  # guard: a path outside the repository is refused by name, since the phase reviews this repository's files only
  try:
    files = resolve_scope(repo, paths, base, start = start)
  except ValueError as error:
    print(f'review: {error}', file = sys.stderr)
    return 1

  # guard: nothing changed, the phase has no work
  if not files:
    print(MSG_NO_SCOPE)
    return 0

  # guard: a reviewed file or a guideline that cannot be read leaves no scope to identify; the guidelines are
  # collected once, so the key hashes exactly the layers the manifest hands the reviewer
  try:
    guidelines = collect_guidelines(repo, plugin_root)
    key = compute_scope_key(repo, files, guidelines, base = base_commit)
  except OSError as error:
    print(f'review: cannot read the review scope: {error}', file = sys.stderr)
    return 1

  # Contract:
  # A scope whose content exactly matches a previously reviewed scope reuses that
  # review's findings instead of being dispatched again.

  # an unchanged scope keeps the findings of its previous review
  cached = find_cached(repo / REVIEW_DIR, key)
  if cached is not None:
    print(f'review: scope unchanged since {cached.name} — reusing findings')
    return print_findings(load_findings(cached))

  # a scope nobody has reviewed yet needs a fresh manifest for the agent to pick up
  manifest_path, findings_path = write_manifest(repo, files, key, guidelines, base = base_commit)

  # headless mode is the only path where this script talks to an agent itself
  if os.environ.get(HEADLESS_ENV) == HEADLESS_VALUE:
    return dispatch_headless(repo, manifest_path)

  # Contract:
  # The manifest path and the render command a pending review prints name their files from the directory the
  # review was started in: `--render` takes its path from the working directory, so the printed command MUST work
  # when it is run from where it was printed, a subdirectory of the repository included.

  # no agent available here — hand the operator the dispatch and render directives verbatim
  print(f'review: PENDING — {len(files)} file(s) in scope')
  print(f'review: manifest {format_from_start(manifest_path, start or repo)}')
  print(f'review: dispatch agent {REVIEWER_AGENT} with that manifest, '
        f'then render its findings:')
  print(f'review:   chk-js review --render {format_from_start(findings_path, start or repo)}')
  print(MSG_UNFINISHED)

  # Domain(pytool.pipeline-idempotency):
  # # Pending JavaScript review outcome
  # A scope that has been prepared for review but not yet judged is neither a pass nor a failure;
  # it reports a distinct pending outcome of its own. This keeps a pipeline gate from mistaking an
  # unreviewed scope for a clean one — the pending state stands until a review actually produces a
  # verdict.

  # Contract:
  # PENDING_EXIT is returned only for a scope that has just been manifested and not yet
  # judged; callers MUST NOT treat it as the success code 0 or the failure code 1.

  # an undecided review must not pass as success, hence a code of its own
  return PENDING_EXIT


def main() -> None:
  """
  Run the requested review action for the repository the caller works in.

  Notes:
    - The repository is the root of the checkout `$LAZY_REPO_ROOT` names, else the one the working directory sits
      in, never the plugin's own tree; a relative path is taken from the working directory.
  """
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(description = 'guideline review phase')
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument('paths', nargs = '*', help = 'paths to review (default: current diff)')
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument('--render', metavar = 'FINDINGS',
                      help = 'render a findings document produced by the reviewer agent')
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument('--base', metavar = 'REF',
                      help = 'diff against this ref instead of the last commit, so a unit of work '
                             'that landed intermediate commits is reviewed whole')
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument('--plugin-root', default = str(Path(__file__).resolve().parent.parent),
                      help = 'plugin root holding the canonical guidelines')
  args = parser.parse_args()

  # render mode only reads an existing document, it never builds a manifest
  if args.render:
    sys.exit(print_findings(load_findings(Path(args.render))))

  # default action — manifest the current scope and report whether the review is still pending
  code = cmd_review(js_locator.query_repo_root(), Path(args.plugin_root).resolve(), args.paths, args.base,
                    start = Path.cwd())
  sys.exit(code)


# entry point when executed as a script rather than imported as a module
if __name__ == '__main__':
  main()
