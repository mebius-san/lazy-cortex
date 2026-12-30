#!/usr/bin/env python3

from __future__ import annotations

import argparse
import enum
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import Literal


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import data_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_changed_files import (  # noqa: E402
  ChangedFileLister,
  ChangedFilesError,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_files import (  # noqa: E402
  CheckSetupError,
  FileLister,
)


# One finding as the reviewer agent writes it: file, line, severity, rule, message.
type Finding = dict[str, object]

# The plugin tree this file ships in: the parent of its `bin/`.
PLUGIN_ROOT = _BIN.parent

# The plugin manifest, relative to the plugin root, and the keys that declare the languages it provides.
_MANIFEST_REL = Path(".claude-plugin") / "plugin.json"

_KEY_PROVIDES = "provides_languages"
_KEY_EXTENSIONS = "extensions"

# The agent dispatched to perform the review, and the command that renders what it wrote.
REVIEWER_AGENT = "lazycortex-data:lazy-data.code-reviewer"
RENDER_COMMAND = "chk-data review --render"

# Repo-relative directory that holds the manifests and the findings documents.
REVIEW_DIR = Path(".runtime") / "lazy-data" / "review"

# Exit codes: a decided review with no FAIL, a FAIL finding or a refused run, and a review nobody has judged yet.
EXIT_OK = 0
EXIT_FAILED = 1
PENDING_EXIT = 2

# Exit code of a wrong command line and of a run with no repository to work in, the code the aggregator uses for
# both.
EXIT_USAGE = 2

# Guideline layers as (directory, file-name pattern): the canon inside the plugin, then the project's own.
CANON_LAYER = ( "references", "lazy-data.*-guidelines.md" )
OVERLAY_LAYER = ( "docs/guidelines/data", "*.md" )
RULES_LAYER = ( ".claude/rules", "*.md" )

# Project-wide note files, read as the last layer.
PROJECT_NOTES = ( "CLAUDE.md", ".claude/CLAUDE.md" )

# The fence of a rule file's frontmatter, and the two keys of it that declare the scope of the rule.
_FRONTMATTER_FENCE = "---"
_ALWAYS_LOADED_KEY = "always_loaded"
_PATHS_KEY = "paths"

# Name patterns of the files in the review directory, and the two timestamp shapes: the one that pairs a manifest
# with its findings document, and the one recorded inside the manifest.
_FINDINGS_SUFFIX = ".findings.json"
_MANIFEST_SUFFIX = ".json"
_STAMP_FORMAT = "%Y-%m-%d_%H-%M-%S"
_GENERATED_FORMAT = "%Y-%m-%d %H:%M:%S UTC"

# The git program, and the query that resolves a base ref.
_GIT = "git"
_GIT_IN_DIR = "-C"
_GIT_VERIFY = ( "rev-parse", "--verify", "--quiet" )

# The Claude CLI call of a headless dispatch, and the environment switch that asks for one.
_CLAUDE = "claude"
_CLAUDE_PROMPT_FLAG = "-p"
_HEADLESS_ENV = "CHK_REVIEW"
_HEADLESS_VALUE = "headless"

# Encoding of every file read and written, the handler that keeps a file name that is not valid text as it is on
# disk, and the handler that reads a rule file with a bad byte instead of losing its declared scope.
_ENCODING = "utf-8"
_DECODE_AS_IS = "surrogateescape"
_DECODE_REPLACED = "replace"

# Encoding a rule file is read in: UTF-8 with a leading byte order mark, when the file has one, left out.
_RULE_ENCODING = "utf-8-sig"

# Line endings: content is hashed with LF endings.
_CRLF = b"\r\n"
_LF = b"\n"

# Width and byte order of the length every hashed field is prefixed with.
_LENGTH_BYTES = 8
_LENGTH_ORDER: Literal["big"] = "big"

# The paths that stand for the aggregator's default target rather than for a named path.
_DOT_PATHS = ( ".", "./" )

# The rule name printed for a finding that cites none, and the placeholders of a finding with no file or line.
_DEFAULT_RULE = "guideline"
_UNKNOWN_FILE = "?"
_UNKNOWN_LINE = 0

# Indent of a written manifest.
_JSON_INDENT = 2

# Fixed lines of the output.
_MSG_CLEAN = "Success: no guideline issues found"
_MSG_NO_SCOPE = "review: SKIPPED — no changed data files in scope"
_MSG_HEADLESS_FAILED = "headless dispatch failed"
_MSG_RENDER_WITH_SCOPE = "review: --render takes a findings document only; paths and --base do not go with it"
_MSG_NO_CLAUDE ="headless mode requested but the claude CLI is not on PATH"
_MSG_UNFINISHED = ( "review: a pending review is unfinished work — dispatch the agent, or ask the operator "
                    "what to do with this scope." )


# ----------------------------------------------------------------------------------------
class Layer(enum.StrEnum):
  """
  The guideline layers a data review is judged against, in precedence order.

  Attributes:
    CANON: The guidelines shipped with the plugin.
    OVERLAY: The project's own additions to the canon.
    RULES: The repository rule files whose declared scope reaches data files.
    PROJECT_NOTES: The project-wide note files.
  """

  CANON = "canon"
  OVERLAY = "overlay"
  RULES = "rules"
  PROJECT_NOTES = "project_notes"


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

  GENERATED = "generated"
  REPO = "repo"
  SCOPE_KEY = "scope_key"
  FILES = "files"
  GUIDELINES = "guidelines"
  FINDINGS_PATH = "findings_path"
  BASE = "base"
  FINDINGS = "findings"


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

  FILE = "file"
  LINE = "line"
  SEVERITY = "severity"
  RULE = "rule"
  MESSAGE = "message"


# ----------------------------------------------------------------------------------------
class Severity(enum.StrEnum):
  """
  The severities a finding may carry.

  Attributes:
    INFO: An observation that calls for no action.
    WARN: A divergence that does not block.
    FAIL: A violation that blocks.
  """

  INFO = "INFO"
  WARN = "WARN"
  FAIL = "FAIL"


# Severity ordering: the highest one present decides the exit code.
SEVERITY_RANK: dict[str, int] = { Severity.INFO: 0, Severity.WARN: 1, Severity.FAIL: 2 }


# ----------------------------------------------------------------------------------------
class ReviewError(Exception):
  """
  Error for a review that cannot be carried out.
  """

  pass


# ----------------------------------------------------------------------------------------
class GitQuery:
  """
  Questions put to git about one repository.

  Answers whether a ref names a commit, and which commit. A machine without git, or a git that fails, gives no
  answer instead of an error.
  """

  def __init__(self, repo: Path) -> None:
    """
    Prepare to query one repository.

    Args:
      repo: Root of the repository every query runs in.
    """

    # the repository every query runs in
    self._repo: Path = repo

  def run(self, *args: str) -> str | None:
    """
    Run one git query in the repository and return its output.

    Notes:
      - Starts the `git` program.

    Args:
      args: Git arguments following the program name.

    Returns:
      The text git printed, or None when git is absent, cannot be started or reports a failure.
    """

    # guard: a machine without git answers no query
    if shutil.which(_GIT) is None:
      return None

    # a git that cannot be started answers nothing either
    try:
      done = subprocess.run([ _GIT, _GIT_IN_DIR, str(self._repo), *args ], capture_output = True, check = False)
    except OSError:
      return None

    # guard: git reported a failure, nothing usable on its output
    if done.returncode != 0:
      return None
    return done.stdout.decode(_ENCODING, errors = _DECODE_AS_IS)

  def is_commit(self, ref: str) -> bool:
    """
    Tell whether a ref names a commit.

    Notes:
      - Starts the `git` program.

    Args:
      ref: Ref to check.

    Returns:
      True when the ref resolves to a commit; False when it does not, or when git cannot answer.
    """

    return self.find_commit(ref) is not None

  def find_commit(self, ref: str) -> str | None:
    """
    Find the commit a ref names now.

    Notes:
      - Starts the `git` program.

    Args:
      ref: Ref to resolve.

    Returns:
      The full hash of the commit; None when the ref names no commit, or when git cannot answer.
    """

    # git prints the hash of the commit on one line; no output is no commit
    found = ( self.run(*_GIT_VERIFY, f"{ref}^{{commit}}") or "" ).strip()
    return found or None


# ----------------------------------------------------------------------------------------
class ScopeResolver:
  """
  Resolver of the data files a review covers.

  Turns the paths a caller names, or the changes of the working tree when none are named, into the repository's
  data files a review judges.
  """

  def __init__(self, repo: Path) -> None:
    """
    Prepare to resolve the scope of reviews in one repository.

    Notes:
      - Reads the plugin manifest from disk.

    Args:
      repo: Root of the repository, which reviewed paths are relative to.

    Raises:
      CheckSetupError: If the plugin manifest that declares the file extensions cannot be read or declares no
        language.
    """

    # the root reviewed paths are relative to
    self._repo: Path = repo.resolve()

    # the lister that knows the plugin's extensions, and the one that names what changed
    self._lister: FileLister = FileLister(self._repo)
    self._changed: ChangedFileLister = ChangedFileLister(self._repo)

  def resolve(self, paths: list[str], base: str | None = None, *, start: Path | None = None) -> list[str]:
    """
    Resolve the data files a review covers.

    Guarantees:
      - The returned paths are relative to the repository root, deduplicated and sorted, whichever source produced
        them.
      - When paths are given they alone decide the scope: the changed set is never added to them.

    Notes:
      - Reads the file system, and runs `git` to find the changed files and to list a named directory.
      - Only for a file the built-in rule skips, reads the nearest `project.toml`, whose `include` may bring it back.

    Args:
      paths: Files and directories the caller names; empty, or only a bare `.` or `./`, means the files the working
        tree changed.
      base: Ref the changes are taken against; None means the last commit. Used only when no path is named.
      start: Directory a relative named path is read against; None means the repository root.

    Returns:
      The repo-relative paths of the files to review.

    Raises:
      ReviewError: If a named path lies outside the repository, whether or not it exists, or the changed files
        cannot be listed.
      CheckSetupError: If a named path inside the repository does not exist, the `project.toml` at the root of the
        repository decides on a skipped file and cannot be read, or the plugin's scaffold manifest cannot be read
        while the changed files are listed.
    """

    # Domain(datatool.scan-scope):
    # # Which files a data review covers
    # A review covers either the paths the caller names or, when none is named, every data file changed since
    # a base point together with every new file not tracked yet. The base point is the last commit unless the
    # caller moves it back to where a unit of work started, so work that landed several commits is reviewed
    # whole; before the first commit every staged file counts as changed. Only files carrying one of the
    # extensions the plugin declares for its languages are reviewed. A file that programs write is reviewed only
    # when the project's include globs bring it back, and the templates install deploys into the project and
    # replaces on every run are reviewed only when named. What the checker settings exclude from checking is
    # still reviewed, except a file that programs write, which an exclude glob keeps out. A bare
    # current-directory marker handed down by an outer pipeline counts as no path named, not as a request to
    # review the entire tree. A path outside the repository is refused whether or not it exists, because a
    # review belongs to one repository.

    # Contract:
    # The returned paths are relative to the repository root, deduplicated and sorted, whichever source
    # produced them. When paths are given they alone decide the scope: the changed set is never added to them.

    # a bare '.' is the aggregator's default target, not a request to review the whole tree
    explicit = [ raw for raw in paths if raw not in _DOT_PATHS ]

    # named paths decide the scope alone
    if explicit:
      named = [ ( start or self._repo ) / raw for raw in explicit ]

      # guard: a review covers this repository's files only, so a path that leaves it is refused before any listing
      if (outside := [ str(path) for path in named if not path.resolve().is_relative_to(self._repo) ]):
        raise ReviewError(f"path outside the repository {self._repo}: {', '.join(outside)}")
      return [ target.rel for target in self._lister.find_all_targets(named)
               if target.path.is_relative_to(self._repo) ]

    # the changed set is the one the changed-files verb lists; a git that cannot answer is an error, never an empty
    # scope that reads as nothing to review
    try:
      return self._changed.find_all_changed(base)
    except ChangedFilesError as error:
      raise ReviewError(str(error)) from error


# ----------------------------------------------------------------------------------------
class RuleScope:
  """
  Judge of which repository rule files govern data files.

  Reads the scope a rule file declares in its frontmatter and compares it with the file extensions the plugin
  declares for its languages.
  """

  def __init__(self, *, manifest: Path | None = None) -> None:
    """
    Prepare to judge rule files against the extensions a plugin manifest declares.

    Notes:
      - Reads the plugin manifest from disk.

    Args:
      manifest: Plugin manifest that declares the languages and their extensions; None means the manifest of this
        plugin.

    Raises:
      ReviewError: If the manifest cannot be read, or declares no language or no extension.
    """

    # the pattern of a glob that names a data file, built from the extensions the manifest declares
    self._glob_re: re.Pattern[str] = self._compile(manifest or PLUGIN_ROOT / _MANIFEST_REL)

  @staticmethod
  def _compile(manifest: Path) -> re.Pattern[str]:
    """
    Build the pattern that recognizes a glob naming a data file.

    Notes:
      - Reads the plugin manifest from disk.

    Args:
      manifest: Plugin manifest that declares the languages and their extensions.

    Returns:
      The pattern, case-insensitive, that matches a glob ending in one of the declared extensions.

    Raises:
      ReviewError: If the manifest cannot be read, or declares no language or no extension.
    """

    # the manifest of the plugin is one JSON object
    try:
      provides = json.loads(manifest.read_text(encoding = _ENCODING)).get(_KEY_PROVIDES)
    except (OSError, ValueError, AttributeError) as error:
      raise ReviewError(f"cannot read {manifest}: {error}") from error

    # guard: a manifest that declares no language names no data file
    if not isinstance(provides, dict) or not provides:
      raise ReviewError(f"{manifest} declares no `{_KEY_PROVIDES}`")

    # a glob reaches a data file through the last part of an extension
    endings = sorted({ re.escape(str(extension).lower().rpartition(".")[2])
                       for entry in provides.values() if isinstance(entry, dict)
                       for extension in entry.get(_KEY_EXTENSIONS, ()) })

    # guard: languages without a single extension name no data file
    if not endings:
      raise ReviewError(f"{manifest} declares no `{_KEY_EXTENSIONS}`")

    # the ending stands after a dot or as one alternative of a brace group, and is never the start of a longer one
    return re.compile(rf"(?:\.|[{{,])\s*(?:{'|'.join(endings)})(?![A-Za-z0-9])", re.IGNORECASE)

  def is_rule_for_data(self, text: str) -> bool:
    """
    Decide whether a rule file governs data files.

    Args:
      text: Full content of the rule file.

    Returns:
      True when the frontmatter carries the always-loaded key, or its declared paths name a glob of a data
      extension; False otherwise, including when the body alone mentions data files.
    """

    # Domain(datatool.scan-scope):
    # # Which rule files a data review is judged against
    # A rule file of the repository joins the guidelines of a data review only when its declared scope says
    # so: its frontmatter carries the always-loaded marker, or its declared paths name a file with one of the
    # extensions the plugin declares for its languages. The marker counts by being present: its value is the
    # reason for loading the rule everywhere, never a switch. A path for a longer extension that only starts
    # the same way names no data file. A rule whose text merely mentions data files, without declaring
    # that scope, stays out.

    # a fence is a line that holds the fence and nothing else
    lines = text.splitlines()

    # guard: no frontmatter at all, the rule declares no scope
    if not lines or lines[0] != _FRONTMATTER_FENCE:
      return False

    # guard: unterminated frontmatter, the rule declares no scope
    if _FRONTMATTER_FENCE not in lines[1:]:
      return False

    # only the always-loaded key and the paths key declare a scope, and only the frontmatter is read, never the body
    in_paths = False
    for line in lines[1:lines.index(_FRONTMATTER_FENCE, 1)]:
      # a top-level key opens a new entry and closes the list of paths above it
      if line and not line[0].isspace() and not line.startswith("-"):
        key, _sep, value = line.partition(":")

        # an always-loaded rule governs every file
        if key.strip() == _ALWAYS_LOADED_KEY:
          return True
        in_paths = key.strip() == _PATHS_KEY

        # an inline value carries its globs on the key line
        if in_paths and self._glob_re.search(value):
          return True
        continue

      # a list item under the paths key is one declared glob
      if in_paths and self._glob_re.search(line):
        return True
    return False


# ----------------------------------------------------------------------------------------
class GuidelineLayers:
  """
  Collector of the guideline layers a data review is judged against.

  Gathers the guideline files of every layer, from the canon the plugin ships to the project's own notes, so the
  reviewer reads them in precedence order.
  """

  def __init__(self, repo: Path, plugin_root: Path, *, rule_scope: RuleScope | None = None) -> None:
    """
    Prepare to collect the guideline layers of one repository.

    Notes:
      - Reads the plugin manifest from disk when no rule scope is given.

    Args:
      repo: Root of the repository that holds the project's layers.
      plugin_root: Absolute root of the plugin tree that holds the canon.
      rule_scope: Judge of which rule files govern data; None means one built from the plugin manifest.

    Raises:
      ReviewError: If a rule scope has to be built and the plugin manifest cannot be read, or declares no language
        or no extension.
    """

    # the repository that holds the project's layers, and the plugin tree that holds the canon
    self._repo: Path = repo
    self._plugin_root: Path = plugin_root

    # the judge of which rule files govern data
    self._rule_scope: RuleScope = rule_scope or RuleScope()

  @staticmethod
  def find_all_matching(base: Path, pattern: str) -> list[Path]:
    """
    List the files of one flat directory whose names match a pattern.

    Notes:
      - Reads the file system.

    Args:
      base: Directory to list.
      pattern: Pattern applied to the file name.

    Returns:
      The matching files in name order; empty when the directory is absent.

    Raises:
      OSError: If the directory exists but cannot be listed.
    """

    # guard: the directory of the layer does not exist here
    if not base.is_dir():
      return []

    # a stable order keeps the manifest built from this listing reproducible
    return sorted(base / name for name in os.listdir(base)
                  if fnmatch.fnmatch(name, pattern) and ( base / name ).is_file())

  def collect(self) -> dict[str, list[str]]:
    """
    Collect every guideline layer the reviewer must read, canon first.

    Guarantees:
      - The returned mapping keeps the order canon, overlay, rules, project notes; a layer later in that order takes
        precedence over an earlier one where their guidance conflicts.
      - A layer with no file is absent, except the canon, which is always present.

    Notes:
      - Reads the file system, and the text of every rule file.

    Returns:
      Layer name mapped to the paths of its files: absolute for the canon, repo-relative for every other layer.

    Raises:
      OSError: If a layer directory cannot be listed or a rule file cannot be read.
    """

    # Domain(datatool.lint-pipeline):
    # # Guideline layers of a data review
    # A data review is judged against up to four layers of guidelines, read in a fixed order: the canon the
    # plugin ships, then the project's own additions to it, then the repository rule files that govern data,
    # then the project-wide notes. Where a later layer repeats or contradicts an earlier one, the later layer
    # wins: a project narrows or replaces a canon rule by adding to its own layer, never by editing the canon.
    # A layer with no file is left out.

    # Contract:
    # The returned mapping keeps the order canon, overlay, rules, project notes; a layer later in that order
    # takes precedence over an earlier one where their guidance conflicts. A layer with no file is absent,
    # except the canon, which is always present.

    # the canon ships with the plugin and is named by absolute path
    layers: dict[str, list[str]] = {
      Layer.CANON: [ str(found) for found in self.find_all_matching(self._plugin_root / CANON_LAYER[0],
                                                                    CANON_LAYER[1]) ],
    }

    # the project's additions to the canon
    if (overlay := [ found.relative_to(self._repo).as_posix()
                     for found in self.find_all_matching(self._repo / OVERLAY_LAYER[0], OVERLAY_LAYER[1]) ]):
      layers[Layer.OVERLAY] = overlay

    # the rule files whose declared scope reaches data
    if (rules := [ found.relative_to(self._repo).as_posix()
                   for found in self.find_all_matching(self._repo / RULES_LAYER[0], RULES_LAYER[1])
                   if self._rule_scope.is_rule_for_data(found.read_text(encoding = _RULE_ENCODING,
                                                                           errors = _DECODE_REPLACED)) ]):
      layers[Layer.RULES] = rules

    # the project-wide notes are the last layer
    if (notes := [ name for name in PROJECT_NOTES if ( self._repo / name ).is_file() ]):
      layers[Layer.PROJECT_NOTES] = notes
    return layers


# ----------------------------------------------------------------------------------------
class ReviewStore:
  """
  Store of the review manifests and findings documents of one repository.

  Identifies a review by the content it judged, so a scope that was already reviewed is found again, and writes
  the manifests the reviewer agent works from.
  """

  def __init__(self, repo: Path) -> None:
    """
    Prepare to keep the reviews of one repository.

    Args:
      repo: Root of the repository that reviewed paths are relative to.
    """

    # the repository reviewed paths are relative to, and the directory its reviews are kept in
    self._repo: Path = repo
    self._review_dir: Path = repo / REVIEW_DIR

  def compute_scope_key(self, files: list[str], guidelines: dict[str, list[str]], *, base: str | None = None) -> str:
    """
    Compute the key that identifies one review scope by its content.

    Guarantees:
      - The same file list with the same contents and the same guideline mapping with the same contents give the
        same key on any machine and in any process.
      - Contents that differ only in CRLF versus LF line endings count as the same.
      - A change in the content of any reviewed file or any guideline file gives a different key.
      - Two scopes that differ in where a path ends and its content begins never share a key.
      - A different base commit, or a base where there was none, gives a different key; a scope without a base
        keeps the key it had before the base entered the key.

    Notes:
      - Reads every reviewed file and every guideline file.

    Args:
      files: Repo-relative paths under review.
      guidelines: Guideline layers mapped to the paths of their files, as handed to the reviewer.
      base: Commit the reviewed change is diffed against; None means the last commit.

    Returns:
      The hex digest of the scope.

    Raises:
      OSError: If a reviewed file or a guideline file cannot be read.
    """

    # Domain(datatool.lint-pipeline):
    # # What makes two data reviews the same review
    # A review is identified by the content it judged: the path and the text of every reviewed file, and the
    # layer, the name and the text of every guideline it was judged against. It is never identified by a time
    # or by a description of the scope. Text is compared with its line endings unified, so a copy that differs
    # only in line endings is the same text. A run whose content matches an earlier review is that review, and
    # takes its verdict instead of asking for a new one. A verdict holds only for the guidelines it was reached
    # under: when any of them changes, the same files are a new review.

    # Contract:
    # The same file list with the same contents and the same guideline mapping with the same contents give the
    # same key on any machine and in any process; contents that differ only in CRLF versus LF line endings count
    # as the same. A change in the content of any reviewed file or any guideline file gives a different key.
    # Two scopes that differ in where a path ends and its content begins never share a key.

    # Contract:
    # A different base commit, or a base where there was none, gives a different key: part of the review judges
    # the change against its base, so a verdict reached on another change is never reused. A scope reviewed
    # without a base keeps the key it had before the base entered the key.

    # every reviewed file enters by its path and its content, after the count of the files
    fields: list[bytes] = [ str(len(files)).encode(_ENCODING) ]
    for name in files:
      fields.extend(( name.encode(_ENCODING, errors = _DECODE_AS_IS),
                      ( self._repo / name ).read_bytes().replace(_CRLF, _LF) ))

    # a canon path is absolute, so a guideline enters by its layer and the count of its files, then by the name
    # and the content of each file
    for layer, paths in guidelines.items():
      fields.extend(( layer.encode(_ENCODING), str(len(paths)).encode(_ENCODING) ))
      for path in paths:
        fields.extend(( Path(path).name.encode(_ENCODING), ( self._repo / path ).read_bytes().replace(_CRLF, _LF) ))

    # the change is judged against its base, so the same files against another base are another review; a scope
    # without a base adds nothing here
    if base is not None:
      fields.extend(( ManifestKey.BASE.encode(_ENCODING), base.encode(_ENCODING) ))

    # each field is prefixed by its length, so no content can pass for the end of one field and the start of the
    # next
    digest = hashlib.sha256()
    for field in fields:
      digest.update(len(field).to_bytes(_LENGTH_BYTES, _LENGTH_ORDER) + field)
    return digest.hexdigest()

  def find_cached(self, key: str) -> Path | None:
    """
    Find the findings document already stored for a scope key.

    Guarantees:
      - When several stored findings documents carry the same scope key, the one generated last is returned.
      - A stored document that cannot be read is passed over, never raised.

    Notes:
      - Reads the stored findings documents from disk.

    Args:
      key: Scope key of the review.

    Returns:
      The path of the matching findings document, or None when the scope was not reviewed yet.

    Raises:
      OSError: If the review directory exists but cannot be listed.
    """

    # Contract:
    # When several stored findings documents carry the same scope key, the one generated last is returned.
    # A stored document that cannot be read is passed over, never raised.

    # guard: nothing was reviewed in this repository so far
    if not self._review_dir.is_dir():
      return None

    # newest first, since the name of a document starts with the time it was asked for
    for name in sorted(os.listdir(self._review_dir), reverse = True):
      # guard: a manifest is not a verdict
      if not name.endswith(_FINDINGS_SUFFIX):
        continue

      # a document that cannot be read holds no verdict
      try:
        data = json.loads(( self._review_dir / name ).read_text(encoding = _ENCODING))
      except (OSError, ValueError):
        continue
      if isinstance(data, dict) and data.get(ManifestKey.SCOPE_KEY) == key:
        return self._review_dir / name
    return None

  def write_manifest(self, files: list[str], key: str, guidelines: dict[str, list[str]], *,
                     base: str | None = None) -> tuple[Path, Path]:
    """
    Write the review manifest of a scope for the reviewer agent.

    Guarantees:
      - The `findings_path` the manifest records is the exact path, relative to the repository root, the reviewer
        writes its verdict to; it sits in the review directory beside the manifest and shares its name stem, the
        time stamp.
      - The manifest carries a `base` key exactly when the review is taken against a base commit, holding the
        hash of that commit.

    Notes:
      - Creates the review directory when it is absent, and writes the manifest file into it.

    Args:
      files: Repo-relative paths under review.
      key: Scope key of the review.
      guidelines: Guideline layers mapped to the paths of their files, recorded in the manifest as given.
      base: Commit the reviewed change is diffed against; None means the last commit.

    Returns:
      The path of the manifest and the path the reviewer is to write its findings document to.

    Raises:
      OSError: If the review directory or the manifest cannot be written.
    """

    # Contract:
    # The `findings_path` the manifest records is the exact path, relative to the repository root, the reviewer
    # writes its verdict to; it sits in the review directory beside the manifest and shares its name stem, the
    # time stamp.

    # Contract:
    # The manifest carries a `base` key exactly when the review is taken against a base commit, and the key holds
    # the hash of that commit, so the reviewer reads the change from the same base the scope was built from.

    # the shared time stamp is what pairs a manifest with the findings document written back for it
    now = datetime.now(UTC)
    stem = now.strftime(_STAMP_FORMAT)
    manifest_path = self._review_dir / f"{stem}{_MANIFEST_SUFFIX}"
    findings_path = self._review_dir / f"{stem}{_FINDINGS_SUFFIX}"

    # the manifest carries everything the reviewer needs, so it discovers nothing on its own
    manifest: dict[str, object] = {
      ManifestKey.GENERATED: now.strftime(_GENERATED_FORMAT),
      ManifestKey.REPO: str(self._repo),
      ManifestKey.SCOPE_KEY: key,
      ManifestKey.FILES: files,
      ManifestKey.GUIDELINES: guidelines,
      ManifestKey.FINDINGS_PATH: findings_path.relative_to(self._repo).as_posix(),
    }

    # the reviewer reads the change from the same base the scope was built from
    if base is not None:
      manifest[ManifestKey.BASE] = base
    self._review_dir.mkdir(parents = True, exist_ok = True)
    manifest_path.write_text(json.dumps(manifest, indent = _JSON_INDENT) + "\n", encoding = _ENCODING)
    return manifest_path, findings_path


# ----------------------------------------------------------------------------------------
class FindingsDocument:
  """
  Reader and printer of the findings document a reviewer agent writes.

  Turns a verdict stored as a document into the lines other checkers print and into an exit code.
  """

  @staticmethod
  def load(path: Path) -> list[Finding]:
    """
    Load the findings of a findings document.

    Notes:
      - Reads the document from disk.

    Args:
      path: Path of the findings document.

    Returns:
      The findings, each one an object; empty when the document carries none.

    Raises:
      ReviewError: If the document cannot be read or parsed, is not a JSON object, or carries findings that are not
        a list of objects.
    """

    # guard: a document that cannot be read or parsed holds no verdict
    try:
      data = json.loads(path.read_text(encoding = _ENCODING))
    except (OSError, ValueError) as error:
      raise ReviewError(f"cannot read findings from {path}: {error}") from error

    # guard: only an object can carry the list of findings
    if not isinstance(data, dict):
      raise ReviewError(f"findings document {path} is not a JSON object: found {type(data).__name__}")

    # guard: a document with no findings is a clean review
    if (findings := data.get(ManifestKey.FINDINGS)) is None:
      return []

    # guard: a verdict is rendered finding by finding
    if not isinstance(findings, list) or not all(isinstance(entry, dict) for entry in findings):
      raise ReviewError(f"findings document {path} carries `{ManifestKey.FINDINGS}` that is not a list of objects")
    return findings

  @staticmethod
  def print_all(findings: list[Finding]) -> int:
    """
    Print findings in the shape the other checkers use and decide the exit code.

    Guarantees:
      - Returns 1 exactly when at least one finding carries the severity FAIL; WARN and INFO findings alone, in any
        number, return 0.

    Notes:
      - Prints one line per finding and a summary line to standard output.

    Args:
      findings: Findings loaded from the document of the reviewer.

    Returns:
      1 when at least one finding is a FAIL, 0 otherwise.
    """

    # Domain(datatool.lint-pipeline):
    # # Severity of a review finding and the exit code of a rendered review
    # A reviewer gives every finding one of three severities: an observation, a divergence that does not
    # block, or a violation that blocks. The reading side is tolerant: a finding with no severity is taken as
    # a divergence, and a severity outside the three is printed under its own name and weighed as a divergence. The
    # verdict of the whole review follows its worst finding: one blocking violation fails the run, while any
    # number of divergences and observations is shown without failing it.

    # Contract:
    # Returns 1 exactly when at least one finding carries the severity FAIL; WARN and INFO findings alone,
    # in any number, return 0.

    # guard: a clean review still prints its summary line
    if not findings:
      print(_MSG_CLEAN)
      return EXIT_OK

    # every finding prints in the shape the other checkers use, and the worst severity is kept
    worst = SEVERITY_RANK[Severity.INFO]
    for finding in findings:
      severity = str(finding.get(FindingKey.SEVERITY, Severity.WARN)).upper()
      worst = max(worst, SEVERITY_RANK.get(severity, SEVERITY_RANK[Severity.WARN]))
      print(f"{finding.get(FindingKey.FILE, _UNKNOWN_FILE)}:{finding.get(FindingKey.LINE, _UNKNOWN_LINE)}: "
            f"{severity.lower()}: [{finding.get(FindingKey.RULE, _DEFAULT_RULE)}] "
            f"{finding.get(FindingKey.MESSAGE, '')}")

    # guard: one FAIL anywhere blocks
    if worst >= SEVERITY_RANK[Severity.FAIL]:
      print(f"Found blocking guideline issues: {len(findings)} finding(s)")
      return EXIT_FAILED

    # only WARN and INFO are left: shown, not failed
    print(f"Found non-blocking guideline issues: {len(findings)} finding(s)")
    return EXIT_OK


# ----------------------------------------------------------------------------------------
class ReviewPhase:
  """
  Guideline review phase of the data runner.

  Prepares the review of the data files in scope for the reviewer agent, reuses the verdict of an earlier review
  of the same content, and reports a review nobody has judged yet as pending.

  Responsibilities:
    - Write the review manifest and print the directives that dispatch the reviewer and render its findings.
    - Dispatch the reviewer itself through the Claude CLI when headless mode is requested in the environment.
    - Report every refusal as one line on standard error and the failure code.
  """

  def __init__(self, repo: Path, plugin_root: Path, *, start: Path | None = None) -> None:
    """
    Prepare the review phase of one repository.

    Args:
      repo: Root of the repository under review.
      plugin_root: Absolute root of the plugin tree that holds the canon.
      start: Directory a relative named path is read against, and the printed manifest and findings paths are
        relative to; None means the repository root.
    """

    # the repository under review, and the plugin tree that holds the canon
    self._repo: Path = repo.resolve()
    self._plugin_root: Path = plugin_root

    # the directory a relative path is read against and the printed paths lead from
    self._start: Path = start or self._repo

    # where the manifests and the verdicts of this repository are kept
    self._store: ReviewStore = ReviewStore(self._repo)

  def run(self, paths: list[str], base: str | None = None) -> int:
    """
    Run the review phase for a scope and return its exit code.

    Guarantees:
      - A run that cannot be carried out — a base ref that resolves to no commit, a named path that does not exist
        or lies outside the repository, the plugin manifest, the `project.toml` at the root of the repository
        when it decides on a skipped file, a reviewed file, a guideline or a stored findings document that cannot be
        read — returns 1 with one line on standard error naming the cause, and writes no manifest.
      - A headless dispatch that fails returns 1 with one line on standard error naming the cause; the manifest
        written for it stays.
      - A scope whose content matches a scope reviewed before takes the findings of that review and writes no new
        manifest.
      - PENDING_EXIT is returned only for a scope that was just manifested and not judged; it is never the code of
        a clean review and never the code of a failed one.

    Notes:
      - Prints the outcome to standard output, writes a manifest for a scope not reviewed before, and starts the
        Claude CLI when headless mode is requested through `CHK_REVIEW`.

    Args:
      paths: Files and directories to review; empty, or only a bare `.` or `./`, means the files the working tree
        changed.
      base: Ref the changes are taken against; None means the last commit.

    Returns:
      0 for a review with no FAIL or with no file in scope, 1 for a FAIL finding or a refused run, and 2 for a
      scope whose review is still pending.
    """

    # Contract:
    # A run that cannot be carried out — a base ref that resolves to no commit, a named path that does not exist
    # or lies outside the repository, the plugin manifest, the `project.toml` at the root of the repository when
    # it decides on a skipped file, a reviewed file, a guideline or a stored findings document that cannot be
    # read — returns 1 with one line on standard error naming the cause, and writes no manifest. A headless
    # dispatch that fails returns 1 with one line on standard error naming the cause; the manifest written for
    # it stays.

    # Contract:
    # A scope whose content matches a scope reviewed before takes the findings of that review and writes no
    # new manifest.

    # Contract:
    # PENDING_EXIT is returned only for a scope that was just manifested and not judged; it is never the code
    # of a clean review and never the code of a failed one.

    # every refusal is one line and the failure code
    try:
      return self._run(paths, base)
    except (ReviewError, CheckSetupError, OSError) as error:
      print(f"review: {error}", file = sys.stderr)
      return EXIT_FAILED

  def _run(self, paths: list[str], base: str | None) -> int:
    """
    Carry out the review phase for a scope.

    Notes:
      - Prints the outcome to standard output, writes a manifest for a scope not reviewed before, and starts the
        Claude CLI when headless mode is requested through `CHK_REVIEW`.

    Args:
      paths: Files and directories to review; empty, or only a bare `.` or `./`, means the files the working tree
        changed.
      base: Ref the changes are taken against; None means the last commit.

    Returns:
      0 for a review with no FAIL or with no file in scope, 1 for a FAIL finding, and 2 for a pending review.

    Raises:
      ReviewError: If the base ref resolves to no commit, a named path lies outside the repository, the plugin
        manifest cannot be read or declares no language or extension, a findings document cannot be read or carries
        no list of findings, or a headless dispatch fails.
      CheckSetupError: If the plugin manifest cannot be read or declares no language, a named path inside the
        repository does not exist, the `project.toml` at the root of the repository decides on a skipped file and
        cannot be read, or the plugin's scaffold manifest cannot be read while the changed files are listed.
      OSError: If a reviewed file, a guideline, a directory to list or the manifest cannot be read or written, or
        the Claude CLI cannot be started.
    """

    # guard: an unknown ref would diff against nothing and read as "nothing to review"
    base_commit = GitQuery(self._repo).find_commit(base) if base else None
    if base and base_commit is None:
      raise ReviewError(f"base ref {base!r} does not resolve to a commit")

    # the scope decides everything below: the key, the manifest and whether an earlier verdict applies
    files = ScopeResolver(self._repo).resolve(paths, base, start = self._start)

    # guard: nothing to review, the phase has no work
    if not files:
      print(_MSG_NO_SCOPE)
      return EXIT_OK

    # the layers are collected once, so the key covers exactly what the manifest hands the reviewer
    guidelines = GuidelineLayers(self._repo, self._plugin_root).collect()
    # a ref may move on, so the commit it names now is what the key and the manifest carry
    key = self._store.compute_scope_key(files, guidelines, base = base_commit)

    # opt: the scope key covers the content of every reviewed file and of every guideline layer, so a change to any
    # of them yields another key and never reuses a stale verdict
    # guard: an unchanged scope keeps the verdict it already has
    if (cached := self._store.find_cached(key)) is not None:
      print(f"review: scope unchanged since {cached.name} — reusing findings")
      return FindingsDocument.print_all(FindingsDocument.load(cached))

    # a scope nobody reviewed yet gets a manifest for the agent to pick up
    manifest_path, findings_path = self._store.write_manifest(files, key, guidelines, base = base_commit)

    # the headless switch is the only way this phase starts an agent itself
    if os.environ.get(_HEADLESS_ENV) == _HEADLESS_VALUE:
      return self._dispatch_headless(manifest_path, findings_path)

    # the caller gets the dispatch and the render directives word for word
    print(f"review: PENDING — {len(files)} file(s) in scope")
    print(f"review: manifest {Path(os.path.relpath(manifest_path, self._start)).as_posix()}")
    print(f"review: dispatch agent {REVIEWER_AGENT} with that manifest, then render its findings:")
    print(f"review:   {RENDER_COMMAND} {Path(os.path.relpath(findings_path, self._start)).as_posix()}")
    print(_MSG_UNFINISHED)

    # Domain(datatool.lint-pipeline):
    # # A data review that waits for its verdict
    # A scope that was prepared for review and not judged yet is neither a pass nor a failure: it ends with an
    # outcome of its own. A gate therefore never takes an unreviewed scope for a clean one, and the state
    # stands until a review gives a verdict.

    # an undecided review is neither success nor failure
    return PENDING_EXIT

  def _dispatch_headless(self, manifest_path: Path, findings_path: Path) -> int:
    """
    Dispatch the reviewer agent through the Claude CLI and render its findings.

    Notes:
      - Starts the `claude` program and waits for it to end.

    Args:
      manifest_path: Manifest the agent reads.
      findings_path: Path the agent writes its findings document to.

    Returns:
      The exit code of rendering the findings the agent wrote.

    Raises:
      ReviewError: If the Claude CLI is not on the path, fails, or the agent writes no readable findings document.
      OSError: If the Claude CLI cannot be started.
    """

    # guard: the Claude CLI is not installed on this machine
    if shutil.which(_CLAUDE) is None:
      raise ReviewError(_MSG_NO_CLAUDE)

    # the agent reads the manifest and writes the findings document it names
    prompt = ( f"Dispatch the {REVIEWER_AGENT} agent against the review manifest at {manifest_path}. "
               "Return nothing; the agent writes its findings file." )
    done = subprocess.run([ _CLAUDE, _CLAUDE_PROMPT_FLAG, prompt ], cwd = self._repo, check = False)

    # guard: the CLI failed, there is nothing to render
    if done.returncode != 0:
      raise ReviewError(_MSG_HEADLESS_FAILED)

    # guard: the agent wrote no findings document
    if not findings_path.is_file():
      raise ReviewError(f"agent wrote no findings at {findings_path}")
    return FindingsDocument.print_all(FindingsDocument.load(findings_path))


def main(argv: list[str] | None = None) -> int:
  """
  Run the review phase, or render a findings document, from the command line.

  Notes:
    - Prints to standard output and standard error, and, unless a findings document is only rendered, may write a
      manifest.

  Args:
    argv: Command-line arguments without the program name; None means the arguments of the process.

  Returns:
    The exit code of the phase: 0 for a review or a rendered document with no FAIL finding and for a scope with no
    file, 1 for a FAIL finding or a refused run, 2 for a pending review, for a findings document given together
    with a scope, and for a repository that cannot be resolved.

  Raises:
    SystemExit: If the command line cannot be parsed or asks for its help text.
  """

  # the command line of the phase
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "chk-data review", description = "Guideline review phase of chk-data.")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("paths", nargs = "*",
                      help = "files or directories to review, taken as given: `.` is the whole project "
                             "(default: the files changed against the last commit plus untracked ones)")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--render", metavar = "FINDINGS", help = "render a findings document the reviewer agent wrote")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--base", metavar = "REF", help = "diff against this ref instead of the last commit")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--plugin-root", default = str(PLUGIN_ROOT), help = "plugin root that holds the canon")
  args = parser.parse_args(argv)

  # guard: rendering reads one document and takes no scope, so a scope given with it is a wrong command line
  if args.render and ( args.paths or args.base ):
    print(_MSG_RENDER_WITH_SCOPE, file = sys.stderr)
    return EXIT_USAGE

  # render mode only reads a document that exists; it builds no manifest
  if args.render:
    try:
      return FindingsDocument.print_all(FindingsDocument.load(Path(args.render)))
    except ReviewError as error:
      print(f"review: {error}", file = sys.stderr)
      return EXIT_FAILED

  # guard: without a repository there is no place to run the phase in
  try:
    phase = ReviewPhase(data_locator.query_repo_root(), Path(args.plugin_root).resolve(), start = Path.cwd())
  except OSError as error:
    print(f"review: cannot resolve the repository: {error}", file = sys.stderr)
    return EXIT_USAGE

  # the default action manifests the current scope and says whether its review is still pending
  return phase.run(args.paths, args.base)


# entry point when the file is run as a script
if __name__ == "__main__":
  sys.exit(main())
