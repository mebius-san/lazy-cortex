"""
Knowledge-sweep verbs of lazycortex-wiki, for code written in any language.

Serves the `/lazy-wiki.knowledge-sweep` skill: the verbs that bring the domain and contract knowledge blocks of code
under the domain-groups dictionary and commit what the run changed. No language is parsed here: every block comes
from the language plugin that claims the file.
"""
from __future__ import annotations

from typing import Literal

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import NoReturn


# The flat bin/ directory goes first on sys.path once, so the sibling imports below resolve
_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import domains as _domains  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import language_blocks as _language  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import scope as _scope  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import wiki_locator as _wiki_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The two places a sweep scope can come from, and the outcomes of the commit verb
ScopeSource = Literal["explicit", "domains-globs"]
CommitStatus = Literal["committed", "noop", "commit-skipped", "refused"]

# One refused header of a refile: its path, line, reason and detail
HeaderRefusal = dict[str, str | int]


# The reserved parking group: never a dictionary entry and never a refile target
RESERVED_GROUP = _domains.RESERVED_GROUP

# The commit subject the sweep lands its edits under; fixed, so downstream routines can recognise the commit
COMMIT_SUBJECT = "wiki(domains): backfill Domain/Contract knowledge markers"

# Location of the pre-run snapshot, relative to the checkout root, beside the wiki's other per-checkout runtime files
SNAPSHOT_REL = ".runtime/lazy-wiki/knowledge-sweep.json"

# Scope sources, in precedence order
SOURCE_EXPLICIT: ScopeSource = "explicit"
SOURCE_DOMAINS_GLOBS: ScopeSource = "domains-globs"

# Block kinds the inventory reports: the ids the two markers travel under in a request to the language plugins
KIND_DOMAIN = _domains.MARKER_DOMAIN
KIND_CONTRACT = _domains.MARKER_CONTRACT

# Why a file its language plugin read but could not parse offers no block to refile
REASON_NOT_PARSED = "its language plugin could not parse it"

# Outcomes of the commit verb
STATUS_COMMITTED: CommitStatus = "committed"
STATUS_NOOP: CommitStatus = "noop"
STATUS_SKIPPED: CommitStatus = "commit-skipped"
STATUS_REFUSED: CommitStatus = "refused"

# Refusal codes the code compares or reports outside a raise
REASON_INVALID_INPUT = "invalid_input"
REASON_FILE_CHANGED = "file_changed"
REASON_UNADDRESSABLE = "unaddressable_header"
REASON_STAGED = "staged_content"
REASON_COMMIT_FAILED = "commit_failed"
REASON_OS_ERROR = "os_error"

# One group-name segment: the characters the Domain header pattern admits, minus the dot that separates segments
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_-]+$")

# A line split that keeps each line's own terminator and ends a line at `\n` alone, the way the language provider
# contract counts lines, so a rewrite reproduces the file byte for byte
_LINE_RE = re.compile(r"[^\n]*\n|[^\n]+$")

# A carriage return that ends no line pair: one not followed by a line feed
_LONE_CR_RE = re.compile(r"\r(?!\n)")

# The heading a newly created dictionary opens with, and the heading mark of a group entry
_DICTIONARY_TITLE = "# Domain groups"
_HEADING_PREFIX = "## "

# The two line ends a dictionary is written with
_LF = "\n"
_CRLF = "\r\n"

# Git-dir entries whose presence marks a merge, rebase, cherry-pick, or revert in progress
_TRANSACTION_MARKERS = ( "MERGE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD", "REVERT_HEAD" )

# Exit codes of the CLI
_EXIT_OK = 0
_EXIT_REFUSED = 1
_EXIT_USAGE = 2

# Read from stdin instead of a file, and the name stdin goes by in a refusal
_STDIN_ARG = "-"
_STDIN_NAME = "stdin"

# File encoding used throughout, and the codec error handler that carries a byte that is not UTF-8 through as a
# lone surrogate, which encodes back to it
_ENCODING = "utf-8"
_DECODE_ROUND_TRIP = "surrogateescape"

# The program every repository question goes to, and the text that goes with staged content
_GIT = "git"
_DETAIL_STAGED = "the index holds staged content; commit or unstage it, then re-run `commit`"

# The git commands the sweep runs, each without the paths it ends with
_GIT_LS_ALL = ( "ls-files", "-z", "--cached", "--others", "--exclude-standard" )
_GIT_LS_TRACKED = ( "ls-files", "-z" )
_GIT_LS_UNTRACKED = ( "ls-files", "-z", "--others", "--exclude-standard" )
_GIT_DIFF_HEAD = ( "diff", "--name-only", "--no-renames", "-z", "HEAD" )
_GIT_DIFF_CACHED = ( "diff", "--cached", "--name-only", "-z" )
_GIT_HASH = ( "hash-object", "--" )
_GIT_ADD_INTENT = ( "add", "-N", "--" )
_GIT_COMMIT = ( "commit", "-m", COMMIT_SUBJECT, "--" )
_GIT_HEAD = ( "rev-parse", "HEAD" )
_GIT_VERIFY_HEAD = ( "rev-parse", "--verify", "--quiet", "HEAD" )
_GIT_PATH = ( "rev-parse", "--git-path" )
_PATHS_FOLLOW = "--"

# Suffix of the temp file a write goes through, the mode it is opened in, and the permission bits a rewrite keeps
_TMP_SUFFIX = ".tmp"

# Suffix of the file a rewritten file's previous content is put aside under until the whole refile has landed
_ORIGINAL_SUFFIX = ".orig"
_WRITE_MODE = "w"
_PERMISSION_BITS = 0o7777

# Codec error handler that spells a character that cannot be written as UTF-8 out as an escape
_ENCODE_ESCAPED = "backslashreplace"

# The program name and the description the command-line help prints
_PROG = "lazycortex-wiki knowledge-sweep"
_DESCRIPTION = "lazy-wiki.knowledge-sweep verbs"

# Arguments of the command line and their help lines
_ARG_VERB = "verb"
_ARG_PATHS = "paths"
_ARG_OPS = "ops"
_ARG_PLAN = "plan"
_ARG_REPO = "--repo"
_HELP_SCOPE = "resolve the sweep scope and the dictionary, write the snapshot"
_HELP_PATHS = "explicit repo-relative paths; empty takes everything the code globs match"
_HELP_INVENTORY = "list Domain and Contract blocks in the snapshot's scope"
_HELP_APPLY = "add, rename, remove, or regloss dictionary groups"
_HELP_OPS = "ops JSON file, or - for stdin"
_HELP_REFILE = "rewrite the group in Domain header lines"
_HELP_PLAN = "refile plan JSON file, or - for stdin"
_HELP_COMMIT = "commit what the sweep changed"
_HELP_REPO = "directory inside the target repository (default: $LAZY_REPO_ROOT, then the cwd)"

# Keys of the ops document, of a refile plan, of the snapshot and of the payloads
_OPS_ADD = "add"
_OPS_RENAME = "rename"
_OPS_REMOVE = "remove"
_OPS_GLOSS = "gloss"
_KEY_GROUP = "group"
_KEY_PATH = "path"
_KEY_LINE = "line"
_KEY_OLD = "old"
_KEY_NEW = "new"
_KEY_REASON = "reason"
_KEY_DETAIL = "detail"
_KEY_STATUS = "status"
_KEY_REFUSED = "refused"
_KEY_PLUGIN = "plugin"
_KEY_ERROR = "error"
_KEY_TOUCHED = "touched_paths"
_KEY_RESTORED = "restored"
_KEY_LEFT = "left_rewritten"
_KEY_MISSING = "missing"
_KEY_ORIGINAL = "original"
_PLAN_RENAMES = "renames"
_PLAN_ASSIGN = "assign"
_SNAP_FILES = "files"
_SNAP_SOURCE = "source"
_SNAP_DICTIONARY = "dictionary"
_SNAP_DIRTY = "dirty_before"

# The verbs of the CLI
_VERB_SCOPE = "scope"
_VERB_INVENTORY = "inventory"
_VERB_DICTIONARY_APPLY = "dictionary-apply"
_VERB_REFILE_HEADERS = "refile-headers"
_VERB_COMMIT = "commit"

# The refusal payload of each verb: its own keys, empty, plus the reason
_REFUSAL_KEYS: dict[str, dict[str, object]] = {
  _VERB_SCOPE: { "files": [], "source": None, "dictionary": None, "dictionary_exists": False, "snapshot": None },
  _VERB_INVENTORY: {
    "blocks": [], "groups": {}, "unfiled": [], "unknown_groups": {}, "unanswered": [], "not_refilable": [],
    "warnings": [],
  },
  _VERB_DICTIONARY_APPLY: {
    "added": [], "renamed": [], "removed": [], "reglossed": [], "created": False, "touched_paths": [],
  },
  _VERB_REFILE_HEADERS: {
    "rewritten": [], "touched_paths": [], "unanswered": [], "not_refilable": [], "leftover_originals": [],
  },
  _VERB_COMMIT: { "sha": None, "paths": [], "held": [] },
}


# ----------------------------------------------------------------------------------------
class SweepRefusedError(Exception):
  """
  Refusal of a sweep verb, carrying a machine-readable reason.

  Signals that a verb cannot proceed, either because the repository state forbids it or because an input document is
  malformed.

  Attributes:
    reason: Machine-readable refusal code the skill branches on.
    detail: Human-readable specifics of the refusal.
    extra: Further keys the refusal adds to the verb's answer.
  """

  def __init__(self, reason: str, *, detail: str = "", extra: dict[str, object] | None = None) -> None:
    """
    Create a refusal from a reason code and optional specifics.

    Args:
      reason: Machine-readable refusal code.
      detail: Human-readable specifics of the refusal.
      extra: Further keys the refusal adds to the verb's answer.
    """
    super().__init__(f"{reason}: {detail}" if detail else reason)

    # the machine-readable refusal code the skill branches on, the human-readable specifics, and the further keys
    self.reason: str = reason
    self.detail: str = detail
    self.extra: dict[str, object] = dict(extra or {})


# ----------------------------------------------------------------------------------------
class TargetMissingError(OSError):
  """
  Failure of a file replacement that left the file missing.

  Signals that the new content could not take the file's place and its previous content could not be put back
  either; the previous content is kept under another path.

  Attributes:
    original: Path the file's previous content is kept under.
  """

  def __init__(self, message: str, *, original: Path) -> None:
    """
    Create the failure from what went wrong and where the previous content is.

    Args:
      message: What went wrong, both failures named.
      original: Path the file's previous content is kept under.
    """
    super().__init__(message)

    # where the operator finds the content of the missing file
    self.original: Path = original


# ----------------------------------------------------------------------------------------
@dataclass
class Scope:
  """
  Set of code files a sweep covers, together with where that selection came from.

  Attributes:
    files: Repo-relative paths of the files in scope, sorted.
    source: Origin of the selection: the configured domain code globs, or those globs narrowed by explicit paths.
  """

  files: list[str]
  source: ScopeSource


# ----------------------------------------------------------------------------------------
@dataclass
class Block:
  """
  Knowledge block found in a code file.

  A domain or contract comment block, located by file and line.

  Attributes:
    path: Repo-relative path of the file holding the block.
    line: 1-based line of the block's header.
    kind: Block kind, domain or contract.
    group: Dictionary group named in a domain block's header, `None` for a contract block.
    title: Title line of a domain block, `None` when it has none or the block is a contract.
    body: Block text without the comment decoration.
  """

  path: str
  line: int
  kind: str
  group: str | None
  title: str | None
  body: str


# ----------------------------------------------------------------------------------------
@dataclass
class UnansweredFile:
  """
  Code file in scope whose blocks no language plugin could name.

  Attributes:
    path: Repo-relative path of the file.
    reason: Why nothing was answered for the file, in a few words.
    groups: Groups the file's raw text still names, or `None` when nothing can be known about the file.
  """

  path: str
  reason: str
  groups: list[str] | None


# ----------------------------------------------------------------------------------------
@dataclass
class UnparsedFile:
  """
  Code file in scope its language plugin read but could not parse.

  Attributes:
    path: Repo-relative path of the file.
    reason: Why the file's blocks are not offered for refiling.
    headers: Number of block headers the plugin still made out in the file.
  """

  path: str
  reason: str
  headers: int


# ----------------------------------------------------------------------------------------
@dataclass
class Inventory:
  """
  Knowledge blocks in scope and how they are filed against the dictionary.

  Attributes:
    blocks: Every block in scope order.
    groups: Dictionary groups mapped to their one-line glosses.
    unfiled: Domain blocks parked in the reserved group.
    unknown_groups: Domain blocks filed under a group the dictionary does not list, keyed by that group.
    unanswered: Files in scope whose blocks no language plugin could name.
    not_refilable: Files in scope their language plugin read but could not parse.
    warnings: One line per problem the language plugins reported, in the order met.
  """

  blocks: list[Block]
  groups: dict[str, str]
  unfiled: list[Block]
  unknown_groups: dict[str, list[Block]]
  unanswered: list[UnansweredFile] = field(default_factory = list)
  not_refilable: list[UnparsedFile] = field(default_factory = list)
  warnings: list[str] = field(default_factory = list)


# ----------------------------------------------------------------------------------------
@dataclass
class DictionaryOps:
  """
  Edits requested against the domain-groups dictionary.

  Groups the changes a caller asks for in one request.

  Attributes:
    add: Pairs of a new group name and its gloss.
    rename: Old group name mapped to its new name.
    remove: Names of the groups to drop.
    gloss: Group name mapped to its replacement gloss.
  """

  add: list[tuple[str, str]] = field(default_factory = list)
  rename: dict[str, str] = field(default_factory = dict)
  remove: list[str] = field(default_factory = list)
  gloss: dict[str, str] = field(default_factory = dict)

  @classmethod
  def from_json(cls, data: object) -> DictionaryOps:
    """
    Build the edit set from a decoded ops document.

    Args:
      data: Decoded JSON value, expected to be an object with the optional keys `add`, `rename`, `remove`, `gloss`.

    Returns:
      The validated edit set.

    Raises:
      SweepRefusedError: If the document is not an object, carries an unknown key, or holds a value of the wrong
        shape.
    """
    # guard: the ops document is a JSON object, nothing else
    if not isinstance(data, dict):
      raise SweepRefusedError(REASON_INVALID_INPUT, detail = "ops must be a JSON object")

    # the keys the document carries beyond the four it may carry
    unknown = set(data) - { _OPS_ADD, _OPS_RENAME, _OPS_REMOVE, _OPS_GLOSS }

    # guard: an unknown key is a typo the caller would otherwise never learn about
    if unknown:
      raise SweepRefusedError(REASON_INVALID_INPUT, detail = f"unknown ops keys: {sorted(unknown)}")

    # each `add` entry names a group and its gloss
    add: list[tuple[str, str]] = []
    for entry in _require_list(data.get(_OPS_ADD, []), _OPS_ADD):
      # guard: an add entry is an object carrying both strings
      if not isinstance(entry, dict) or not isinstance(entry.get(_KEY_GROUP), str) \
          or not isinstance(entry.get(_OPS_GLOSS), str):
        raise SweepRefusedError(REASON_INVALID_INPUT, detail = "each add entry needs string `group` and `gloss`")
      add.append(( entry[_KEY_GROUP], entry[_OPS_GLOSS] ))

    # the remaining three keys are plain string maps and a string list
    rename = _require_str_map(data.get(_OPS_RENAME, {}), _OPS_RENAME)
    gloss = _require_str_map(data.get(_OPS_GLOSS, {}), _OPS_GLOSS)
    remove = _require_list(data.get(_OPS_REMOVE, []), _OPS_REMOVE)

    # guard: every removed group is named by a string
    if not all(isinstance(group, str) for group in remove):
      raise SweepRefusedError(REASON_INVALID_INPUT, detail = "remove must list strings")
    return cls(add = add, rename = rename, remove = list(remove), gloss = gloss)

  def is_empty(self) -> bool:
    """
    Report whether the edit set requests no change.

    Returns:
      True when no addition, rename, removal, or gloss replacement is requested.
    """
    return not ( self.add or self.rename or self.remove or self.gloss )


# ----------------------------------------------------------------------------------------
@dataclass
class DictionaryResult:
  """
  Outcome of applying dictionary edits.

  Attributes:
    added: Groups that were added.
    renamed: Renames that were applied, each written as `old->new`.
    removed: Groups that were removed.
    reglossed: Groups whose gloss was replaced.
    created: Whether the dictionary file was created by the run.
    touched_paths: Paths of the files the run wrote.
  """

  added: list[str] = field(default_factory = list)
  renamed: list[str] = field(default_factory = list)
  removed: list[str] = field(default_factory = list)
  reglossed: list[str] = field(default_factory = list)
  created: bool = False
  touched_paths: list[str] = field(default_factory = list)


# ----------------------------------------------------------------------------------------
@dataclass
class Assignment:
  """
  Instruction to file one Domain block under a given group.

  Attributes:
    path: Repo-relative path of the file holding the block.
    line: 1-based line of the block's header.
    group: Group to file the block under.
  """

  path: str
  line: int
  group: str


# ----------------------------------------------------------------------------------------
@dataclass
class RefileResult:
  """
  Outcome of refiling Domain block headers.

  Attributes:
    rewritten: One record per rewritten header, with its path, line, old group, and new group.
    touched_paths: Repo-relative paths of the files the run rewrote.
    unanswered: Repo-relative paths of the files in scope left alone because no language plugin answered for them.
    not_refilable: Repo-relative paths of the files in scope left alone because their language plugin could not
      parse them.
    leftover_originals: Repo-relative paths of put-aside previous contents the run could not delete after the
      refile landed, sorted.
  """

  rewritten: list[dict] = field(default_factory = list)
  touched_paths: list[str] = field(default_factory = list)
  unanswered: list[str] = field(default_factory = list)
  not_refilable: list[str] = field(default_factory = list)
  leftover_originals: list[str] = field(default_factory = list)


# ----------------------------------------------------------------------------------------
@dataclass
class CommitResult:
  """
  Outcome of the commit verb.

  Attributes:
    status: Whether the commit landed, had nothing to commit, was skipped, or was refused.
    sha: Hash of the created commit, `None` when no commit was created.
    paths: Paths the commit carries, or would carry had it not been skipped or refused.
    held: Paths left out because the operator had them dirty before the run and the run changed them again.
    reason: Machine-readable refusal code, `None` unless the commit was refused.
    detail: Human-readable specifics of the refusal, `None` unless the commit was refused.
  """

  status: CommitStatus
  sha: str | None = None
  paths: list[str] = field(default_factory = list)
  held: list[str] = field(default_factory = list)
  reason: str | None = None
  detail: str | None = None


# ----------------------------------------------------------------------------------------
class _SweepArgumentParser(argparse.ArgumentParser):
  """
  Argument parser that reports a command line it cannot read as an invalid input instead of ending the process.
  """

  def error(self, message: str) -> NoReturn:
    """
    Refuse a command line the parser cannot read.

    Overriding:
      - Raises `SweepRefusedError` instead of ending the process the way the base parser does.

    Notes:
      - Prints the usage text on stderr.

    Args:
      message: What the parser found wrong with the command line.

    Raises:
      SweepRefusedError: Always; the reason is `invalid_input` and the detail names the argument problem.
    """
    self.print_usage(sys.stderr)
    raise SweepRefusedError(REASON_INVALID_INPUT, detail = f"command line: {message}")


def _require_list(value: object, key: str) -> list:
  """
  Return a copy of a decoded JSON array, refusing any other value.

  Args:
    value: Decoded JSON value to check.
    key: Name of the document key the value came from, used in the refusal message.

  Returns:
    Copy of the list.

  Raises:
    SweepRefusedError: If the value is not a list.
  """
  # guard: the key holds a JSON array
  if not isinstance(value, list):
    raise SweepRefusedError(REASON_INVALID_INPUT, detail = f"`{key}` must be a list")
  return list(value)


def _require_str_map(value: object, key: str) -> dict[str, str]:
  """
  Return a copy of a decoded JSON object whose keys and values are all strings.

  Args:
    value: Decoded JSON value to check.
    key: Name of the document key the value came from, used in the refusal message.

  Returns:
    Copy of the mapping.

  Raises:
    SweepRefusedError: If the value is not a string-to-string mapping.
  """
  # guard: the key holds a string-to-string map
  if not isinstance(value, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()):
    raise SweepRefusedError(REASON_INVALID_INPUT, detail = f"`{key}` must map strings to strings")
  return dict(value)


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
  """
  Run a git command in the repository and return the finished process.

  Args:
    repo: Directory to run git in.
    args: Git arguments following the `git` executable.
    check: Whether a non-zero exit is a refusal rather than a result to inspect.

  Returns:
    Finished process with its output captured as text; a byte that is not UTF-8 reads as a lone surrogate.

  Raises:
    SweepRefusedError: If git cannot be started (reason `git_unavailable`), or if `check` is set and git exits
      non-zero (reason `git_failed`).
  """

  # Decision: bytes that are not UTF-8 are carried through as lone surrogates, not refused — a refusal would stop
  # every sweep in a repository that merely holds such a file name, while a round-tripping name is still compared,
  # hashed, held back and committed like any other path.

  # run to completion with both streams captured as text; a git that cannot be started refuses the verb
  try:
    proc = subprocess.run(
      [ _GIT, *args ], cwd = str(repo), capture_output = True, text = True, check = False, encoding = _ENCODING,
      errors = _DECODE_ROUND_TRIP,
    )
  except OSError as error:
    raise SweepRefusedError("git_unavailable", detail = f"git cannot be started: {error}") from error

  # guard: a failed git call the caller depends on is a refusal, never a silent empty answer
  if check and proc.returncode != 0:
    raise SweepRefusedError("git_failed", detail = f"git {' '.join(args)}: {proc.stderr.strip()}")
  return proc


def _query_git_paths(repo: Path, *args: str) -> list[str]:
  """
  List the paths a git command prints as NUL-separated output.

  Args:
    repo: Directory to run git in.
    args: Git arguments following the `git` executable.

  Returns:
    Paths in the order git printed them.

  Raises:
    SweepRefusedError: If git cannot be started (reason `git_unavailable`) or exits non-zero (reason `git_failed`).
  """
  # NUL-separated output keeps paths with spaces or non-ASCII characters unquoted
  return [ path for path in _git(repo, *args).stdout.split("\0") if path ]


def _split_lines(text: str) -> list[str]:
  """
  Split text into lines that keep their own terminators, a line ending at a line feed alone.

  Args:
    text: Text to split.

  Returns:
    Lines whose concatenation reproduces the text exactly.
  """
  return _LINE_RE.findall(text)


def _read_text(path: Path) -> str:
  """
  Read a UTF-8 file without translating its line endings.

  Args:
    path: File to read.

  Returns:
    File content as written.

  Raises:
    OSError: If the file cannot be opened or read.
    UnicodeDecodeError: If the file is not valid UTF-8.
  """
  # newline="" keeps CRLF and lone CR as they are, so a rewrite never normalises line endings
  with open(path, encoding = _ENCODING, newline = "") as handle:
    return handle.read()


def _atomic_write(path: Path, text: str) -> None:
  """
  Write text to a file so that a reader never sees a partly written file.

  Notes:
    - Creates missing parent directories.
    - An existing file keeps its permission bits.
    - A failed write leaves the target as it was.

  Args:
    path: File to write.
    text: Full new content, written without line-ending translation.

  Raises:
    OSError: If the parent directories cannot be created or the file cannot be written.
  """
  path.parent.mkdir(parents = True, exist_ok = True)

  # a staged file beside the target, then a rename: a reader never sees a half-written file
  staged = _stage(path, text)
  try:
    os.replace(staged, path)
  # a failed rename leaves the target as it was and no staged file behind
  except BaseException:
    staged.unlink(missing_ok = True)
    raise


def _stage(path: Path, text: str) -> Path:
  """
  Write the new content of a file to a temporary file beside it, leaving the file itself untouched.

  Notes:
    - The staged file carries the permission bits of an existing target.
    - A failed write leaves no staged file behind.

  Args:
    path: File the content is meant for; its directory must exist.
    text: Full new content, written without line-ending translation.

  Returns:
    Path of the staged file.

  Raises:
    OSError: If the staged file cannot be created or written.
  """
  fd, tmp_name = tempfile.mkstemp(dir = str(path.parent), prefix = f".{path.name}.", suffix = _TMP_SUFFIX)
  try:
    with os.fdopen(fd, _WRITE_MODE, encoding = _ENCODING, newline = "") as handle:
      handle.write(text)

    # the staged file takes the target's permission bits, so moving it into place changes none
    if path.exists():
      os.chmod(tmp_name, path.stat().st_mode & _PERMISSION_BITS)
  # a failed write leaves no staged file behind
  except BaseException:
    if os.path.exists(tmp_name):
      os.unlink(tmp_name)
    raise
  return Path(tmp_name)


def _swap(staged: Path, path: Path) -> Path:
  """
  Move a staged file into the place of its target, putting the target's current content aside.

  Notes:
    - The previous content gets a second name by a hard link and one rename puts the staged content in the target's
      place, so the target exists at every instant.
    - Where the file system refuses the hard link, the target is renamed aside instead and is absent until the staged
      file takes its place.
    - Needs no new disk space.
    - A failure that leaves the target present leaves nothing put aside.

  Args:
    staged: The staged file holding the new content.
    path: The file to replace.

  Returns:
    Path the target's previous content was put aside under, beside the target.

  Raises:
    TargetMissingError: If, without a hard link, the staged file could not take the target's place and the previous
      content could not be put straight back, so the target is missing.
    OSError: If the replacement is refused and the target still holds its previous content.
  """
  # a free name beside the target for its previous content
  fd, aside_name = tempfile.mkstemp(dir = str(path.parent), prefix = f".{path.name}.", suffix = _ORIGINAL_SUFFIX)
  os.close(fd)
  aside = Path(aside_name)
  aside.unlink()

  # limit: where the file system offers no hard link the target is renamed aside first and is absent until the
  # staged file takes its place; a copy-aside order would keep it present, at the price of the disk space a refile
  # must not need. Windows adds a second one: the replace below is one call there too, but the Python
  # documentation promises its atomicity as a POSIX requirement only.

  # the previous content gets a second name; the target itself has not moved
  try:
    _link(path, aside)
  except OSError:
    return _swap_by_rename(staged, path, aside)

  # one replace puts the staged content in the target's place, so the target exists at every instant; a refusal
  # leaves the target as it was and drops the second name
  try:
    _move(staged, path)
  except BaseException:
    aside.unlink(missing_ok = True)
    raise
  return aside


def _swap_by_rename(staged: Path, path: Path, aside: Path) -> Path:
  """
  Move a staged file into the place of its target where no hard link can keep the target present.

  Notes:
    - The target is absent between the two renames.
    - A failure that leaves the target present leaves nothing put aside.

  Args:
    staged: The staged file holding the new content.
    path: The file to replace.
    aside: Free path beside the target for its previous content.

  Returns:
    Path the target's previous content was put aside under.

  Raises:
    TargetMissingError: If the staged file could not take the target's place and the previous content could not
      be put straight back, so the target is missing.
    OSError: If a rename is refused and the target still holds its previous content.
  """
  # the previous content steps aside; a refusal leaves the target as it is
  _move(path, aside)

  # the staged content takes the target's place; a refusal brings the previous content straight back
  try:
    _move(staged, path)
  except BaseException as error:
    # a put-back that is refused too leaves the target missing, which the caller must be able to tell apart
    try:
      _move(aside, path)
    except OSError as failure:
      raise TargetMissingError(f"{error}; putting the original back failed too: {failure}", original = aside) \
        from failure
    raise
  return aside


def _link(src: Path, dst: Path) -> None:
  """
  Give a file a second name by a hard link.

  Args:
    src: The existing file.
    dst: The free path that becomes its second name.

  Raises:
    OSError: If the file system refuses the link.
  """
  os.link(src, dst)


def _move(src: Path, dst: Path) -> None:
  """
  Rename a file over a path, replacing a file already there.

  Args:
    src: The file to rename.
    dst: The path it takes.

  Raises:
    OSError: If the rename is refused.
  """
  os.replace(src, dst)


def _drop(path: Path) -> None:
  """
  Delete a file.

  Args:
    path: The file to delete.

  Raises:
    OSError: If the file cannot be deleted.
  """
  path.unlink()


def _restore(original: Path, path: Path) -> None:
  """
  Put a file's previous content back in its place.

  Notes:
    - Works by a rename alone, so it needs no new disk space.

  Args:
    original: Where the previous content was put aside.
    path: The file to restore.

  Raises:
    OSError: If the rename is refused.
  """
  _move(original, path)


def _discard_staged(repo: Path, staged: list[Path]) -> list[str]:
  """
  Delete staged files that will not be moved into place, without ever failing.

  Args:
    repo: Repository root.
    staged: The staged files to delete; one already gone is no failure.

  Returns:
    Repo-relative paths of the staged files that could not be deleted, sorted.
  """
  # each file is tried on its own, so one that cannot be deleted never keeps the others, or the caller, from going on
  stuck: list[str] = []
  for tmp in staged:
    try:
      tmp.unlink(missing_ok = True)
    except OSError:
      stuck.append(_to_repo_rel(repo, tmp))
  return sorted(stuck)


def _to_repo_rel(repo: Path, path: Path) -> str:
  """
  Express a path relative to the repository when it lies inside it.

  Args:
    repo: Repository root.
    path: Path to express.

  Returns:
    Posix repo-relative path, or the path as given when it lies outside the repository.
  """
  # a path inside the repo is reported repo-relative; one outside it stays absolute
  try:
    return path.resolve().relative_to(repo.resolve()).as_posix()
  except ValueError:
    return str(path)


def _is_utf8(text: str) -> bool:
  """
  Tell whether a text can be written as UTF-8.

  Args:
    text: Text to test, possibly carrying lone surrogates from a path whose bytes are not UTF-8.

  Returns:
    True when the text encodes as UTF-8.
  """
  # a lone surrogate, the trace of a byte that was not UTF-8, is the one thing that does not encode
  try:
    text.encode(_ENCODING)
  except UnicodeEncodeError:
    return False
  return True


def _load_config(settings_root: Path) -> _domains.DomainConfig:
  """
  Load the domain configuration the sweep works under.

  Args:
    settings_root: Directory whose `.claude/lazy.settings.json` configures the domain tooling.

  Returns:
    The `wiki.domains` configuration, with at least one code glob.

  Raises:
    SweepRefusedError: If the settings cannot be read, carry no `wiki.domains` section, or list no code glob; the
      reason is `domains_unconfigured`.
  """
  # the settings as the wiki's own domain tooling reads them; settings it cannot read configure nothing
  try:
    cfg = _domains.DomainConfig.load(settings_root)
  except (OSError, ValueError, AttributeError) as error:
    raise SweepRefusedError(
      "domains_unconfigured", detail = f"the settings under {settings_root} cannot be read: {error}",
    ) from error

  # guard: the sweep covers what the domain scan covers, and without the section the scan covers nothing
  if cfg is None:
    raise SweepRefusedError(
      "domains_unconfigured", detail = f"`wiki.domains` is not configured in the settings under {settings_root}",
    )

  # guard: a section that lists no code glob names no file the domain scan reads
  globs = [ glob for glob in cfg.code if isinstance(glob, str) and glob ]
  if not globs:
    raise SweepRefusedError(
      "domains_unconfigured", detail = f"`wiki.domains.code` lists no glob in the settings under {settings_root}",
    )
  cfg.code = globs
  return cfg


def resolve_dictionary(settings_root: Path) -> Path:
  """
  Resolve the domain-groups dictionary location the domain tooling is configured with.

  The returned path is not checked for existence.

  Args:
    settings_root: Directory whose `.claude/lazy.settings.json` configures the domain tooling.

  Returns:
    Path of the dictionary the settings name, a relative one taken from `settings_root`; the conventional location
    under `settings_root` when the settings name none.

  Raises:
    SweepRefusedError: If the domain tooling is not configured; the reason is `domains_unconfigured`.
  """
  cfg = _load_config(settings_root)
  return cfg.repo / cfg.dictionary


def resolve_scope(repo: Path, explicit: list[str], *, settings_root: Path | None = None) -> Scope:
  """
  Select the files a sweep covers.

  The scope is the set of files the configured domain code globs match — the files the domain scan reads — narrowed
  to the explicit paths when any are given.

  Args:
    repo: Repository root.
    explicit: Repo-relative paths named by the operator, empty to take everything the code globs match.
    settings_root: Directory whose `.claude/lazy.settings.json` holds the configured code globs, which are relative
      to it; inside `repo`, and `repo` itself when omitted.

  Returns:
    Scope with its sorted files and the source that won.

  Raises:
    SweepRefusedError: If the domain tooling is not configured (reason `domains_unconfigured`), or if git cannot be
      started (reason `git_unavailable`) or cannot list the files (reason `git_failed`).
  """

  # Domain(repo.file-enumeration):
  # # Where a knowledge sweep looks
  # A sweep covers exactly the code the domain tooling is configured to read: the tracked files its code globs
  # match, whatever language each is written in. No rule of any one language narrows that set, because a file the
  # domain documents are generated from must also be a file whose knowledge can be refiled. When the operator names
  # paths, the sweep keeps only the matched files under those paths, and there a file not yet tracked counts too,
  # as long as it is not ignored. Without configured code globs there is nothing the sweep could cover, and it says
  # so instead of guessing a scope. The winning source is reported, because a file missing from the sweep may
  # simply lie outside the configured globs.

  # the directory the globs are relative to, and the globs themselves
  owner = settings_root or repo
  cfg = _load_config(owner)
  prefix = owner.resolve().relative_to(repo.resolve())

  # the candidates: under explicit paths every file git tracks or sees and does not ignore, else every tracked file
  # of the directory owning the settings, taken back to the repository root
  source: ScopeSource
  if explicit:
    source = SOURCE_EXPLICIT
    candidates = _query_git_paths(repo, *_GIT_LS_ALL, _PATHS_FOLLOW, *explicit)
  else:
    source = SOURCE_DOMAINS_GLOBS
    candidates = [ ( prefix / path ).as_posix() for path in _query_git_paths(owner, *_GIT_LS_TRACKED) ]

  # only what a code glob claims is in scope; a glob is matched against the path as seen from the settings' owner
  matcher = _scope.GlobMatcher()
  lead = "" if prefix == Path() else f"{prefix.as_posix()}/"
  files = sorted({
    path for path in candidates
    if path.startswith(lead) and any(matcher.match(path[len(lead):], glob) for glob in cfg.code)
  })
  return Scope(files = files, source = source)


def read_groups(dictionary: Path) -> dict[str, str]:
  """
  Read the groups a dictionary declares together with their glosses.

  Args:
    dictionary: Path of the dictionary file.

  Returns:
    Group names mapped to gloss text, empty when the file does not exist; a group with no prose has an empty gloss.

  Raises:
    SweepRefusedError: If the file exists and cannot be opened or is not valid UTF-8; the reason is
      `dictionary_unreadable`.
  """
  # the wiki's own dictionary reader; a dictionary it cannot read is a refusal that names the file, never a crash
  try:
    return _domains.DomainDictionary(path = dictionary).read_groups()
  except (OSError, UnicodeDecodeError) as error:
    raise SweepRefusedError("dictionary_unreadable", detail = f"{dictionary}: {error}") from error


def _build_block(rel: str, found: dict) -> Block:
  """
  Build a knowledge block from one block of a language plugin's answer.

  Args:
    rel: Repo-relative path of the file holding the block.
    found: The block as the language plugin reports it.

  Returns:
    The block, with the group and the title of a Domain block taken out of its lines.
  """
  # the header names the kind and, for a Domain block, the group; a leading title line is not body
  header, *body = found[_language.BLOCK_LINES]
  domain = _domains.DOMAIN_HEADER_RE.match(header) if found[_language.BLOCK_MARKER] == KIND_DOMAIN else None
  title = _domains.BLOCK_TITLE_RE.match(body[0]) if domain and body else None
  return Block(
    path = rel,
    line = found[_language.BLOCK_LINE],
    kind = KIND_DOMAIN if domain else KIND_CONTRACT,
    group = domain.group(1) if domain else None,
    title = title.group(1) if title else None,
    body = "\n".join(body[1:] if title else body),
  )


def _describe_unanswered(repo: Path, rel: str, entry: dict | None, reason: str) -> UnansweredFile:
  """
  Describe a file in scope whose blocks no language plugin could name.

  Args:
    repo: Repository root.
    rel: Repo-relative path of the file.
    entry: The language plugin's entry for the file when it reported it cannot read it, else `None`.
    reason: Why no usable answer exists for the file, in a few words.

  Returns:
    The file with its reason and the groups it still shows.
  """
  # a file its own plugin could not read as text still shows the headers the plugin made out
  headers = entry.get(_language.ENTRY_HEADERS) if entry is not None else None
  if headers is not None:
    named = {
      match.group(1)
      for header in headers
      if header[_language.BLOCK_MARKER] == KIND_DOMAIN
      and ( match := _domains.DOMAIN_HEADER_RE.match(header[_language.HEADER_CONTENT]) )
    }
    return UnansweredFile(path = rel, reason = _domains.REASON_UNDECODABLE, groups = sorted(named))

  # nobody answered: the wiki's own search of the raw text bounds what the file may hold
  groups, unknown = _domains.DomainScanner.probe_groups(repo / rel)
  said = reason if entry is None else _domains.REASON_UNOPENED
  return UnansweredFile(
    path = rel, reason = said if unknown is None or unknown == said else f"{said}; {unknown}", groups = groups,
  )


def build_inventory(repo: Path, files: list[str], dictionary: Path) -> Inventory:
  """
  Collect the knowledge blocks of the given files and file them against the dictionary.

  Guarantees:
    - A file whose blocks could not be learnt is never read as holding no block: a file no language plugin answered
      for is listed in `unanswered` with its reason, and a file its language plugin could not parse is listed in
      `not_refilable` with the number of headers the plugin made out; neither contributes a block, so neither is
      ever refiled.

  Notes:
    - Calls each language plugin enabled in the repository at most once, with every file routed to it.

  Args:
    repo: Repository root.
    files: Repo-relative paths of the files in scope.
    dictionary: Path of the dictionary file.

  Returns:
    Inventory of the blocks, the dictionary groups, the parked blocks, the blocks under unlisted groups, and the
    files whose blocks could not be learnt.

  Raises:
    SweepRefusedError: If the language plugins cannot be listed or a language plugin's call fails as a whole
      (reason `provider_failed`, carrying the plugin and its error), or if the dictionary exists and cannot be
      opened or is not valid UTF-8 (reason `dictionary_unreadable`).
  """

  # Contract:
  # A file whose blocks could not be learnt is NEVER read as holding no block. A file no language plugin answered
  # for — none claims it, its plugin left it out or could not read it, or its name cannot be written — is listed in
  # `unanswered` with its reason; a file its language plugin read but could not parse is listed in `not_refilable`
  # with the number of headers the plugin made out. Neither contributes a block, so neither is ever refiled.

  # Domain(wiki.domains):
  # # Which blocks a knowledge sweep may refile
  # The sweep knows no programming language: the language plugins enabled in the repository find the knowledge
  # blocks of every file in scope. It offers a block for refiling only from a file its language plugin both read and
  # parsed. A file the plugin read but could not parse is listed apart and never rewritten, because a reading that
  # could not tell the language's structure can mistake a string for a comment, and a refile must never edit a
  # string. A file no plugin answered for is listed as unanswered with the groups its raw text still names, since
  # what it holds is unknown rather than empty. A language plugin that fails outright stops the sweep instead: its
  # whole share of the scope would otherwise pass for unanswered.

  # a name that is not valid UTF-8 is never sent to a language plugin; every other file is asked about once
  askable = [ rel for rel in files if _is_utf8(rel) ]
  sweep = _language.LanguageBlocks(repo = repo).read(askable, _domains.MARKERS)

  # guard: a provider listing that failed leaves every file without a provider for a reason that is no file's own
  if sweep.listing_error is not None:
    raise SweepRefusedError(
      "provider_failed", detail = sweep.listing_error, extra = { _KEY_PLUGIN: None, _KEY_ERROR: sweep.listing_error },
    )

  # guard: a language plugin whose call failed as a whole answers for none of its files
  for plugin, failure in sweep.failures.items():
    raise SweepRefusedError(
      "provider_failed", detail = f"language plugin {plugin} failed: {failure}",
      extra = { _KEY_PLUGIN: plugin, _KEY_ERROR: failure },
    )

  # every file in scope order: its blocks when its plugin read and parsed it, else the list it belongs on
  blocks: list[Block] = []
  unanswered: list[UnansweredFile] = []
  not_refilable: list[UnparsedFile] = []
  for rel in files:
    entry = sweep.files.get(rel)

    # a file nobody answered for, or its own plugin could not read
    if entry is None or not entry[_language.ENTRY_READABLE]:
      reason = sweep.reasons.get(rel) or _domains.REASON_NO_ENTRY
      spelled = rel if _is_utf8(rel) else rel.encode(_ENCODING, errors = _ENCODE_ESCAPED).decode(_ENCODING)
      described = _describe_unanswered(repo, rel, entry, reason if _is_utf8(rel) else _domains.REASON_ODD_NAME)
      unanswered.append(UnansweredFile(path = spelled, reason = described.reason, groups = described.groups))
      continue

    # a file its plugin read but could not parse offers nothing to refile
    if not entry[_language.ENTRY_PARSED]:
      not_refilable.append(
        UnparsedFile(path = rel, reason = REASON_NOT_PARSED, headers = len(entry[_language.ENTRY_BLOCKS])),
      )
      continue
    blocks.extend(_build_block(rel, found) for found in entry[_language.ENTRY_BLOCKS])

  # the dictionary the blocks are filed against
  groups = read_groups(dictionary)

  # the two broken filings: parked blocks, and blocks under a group the dictionary does not list
  domain_blocks = [ block for block in blocks if block.kind == KIND_DOMAIN and block.group is not None ]
  unknown: dict[str, list[Block]] = {}
  for block in domain_blocks:
    if block.group != RESERVED_GROUP and block.group not in groups:
      unknown.setdefault(str(block.group), []).append(block)
  return Inventory(
    blocks = blocks,
    groups = groups,
    unfiled = [ block for block in domain_blocks if block.group == RESERVED_GROUP ],
    unknown_groups = unknown,
    unanswered = unanswered,
    not_refilable = not_refilable,
    warnings = list(sweep.warnings),
  )


def find_all_domain_blocks(repo: Path, files: list[str] | None = None) -> list[Block]:
  """
  Collect the `Domain(…)` blocks the language plugins find in a set of files.

  Notes:
    - Calls each language plugin enabled in the repository at most once.

  Args:
    repo: Repository root.
    files: Repo-relative paths of the files to read; when omitted, every tracked file some enabled language plugin
      claims.

  Returns:
    The domain blocks in file order; a file whose blocks could not be learnt contributes none.

  Raises:
    SweepRefusedError: If git cannot be started (reason `git_unavailable`) or cannot list the files (reason
      `git_failed`), or if the language plugins cannot be listed or a language plugin's call fails as a whole
      (reason `provider_failed`).
  """
  # with no files named, everything tracked that a language plugin would read; a name that is not valid UTF-8 is
  # never sent to one
  if files is None:
    tracked = [ rel for rel in _query_git_paths(repo, *_GIT_LS_TRACKED) if _is_utf8(rel) ]
    providers = _language.LanguageBlocks(repo = repo)
    files = providers.find_all_claimed(tracked)

    # guard: a provider listing that failed claims nothing, which must not pass for code that holds no block
    if providers.listing_error is not None:
      raise SweepRefusedError(
        "provider_failed", detail = providers.listing_error,
        extra = { _KEY_PLUGIN: None, _KEY_ERROR: providers.listing_error },
      )

  # guard: nothing to read — no language plugin is asked
  if not files:
    return []

  # the blocks as the inventory reads them; which groups a dictionary lists plays no part here
  inventory = build_inventory(repo, files, repo / _domains.DEFAULT_DICTIONARY)
  return [ block for block in inventory.blocks if block.kind == KIND_DOMAIN ]


def _validate_name(group: str) -> None:
  """
  Validate a dictionary group name.

  Args:
    group: Proposed group name.

  Raises:
    SweepRefusedError: If the name is the reserved group, has fewer than two segments, or has an empty or illegal
      segment.
  """

  # Domain(wiki.domains):
  # # What a dictionary group may be called
  # A group name is a dot hierarchy of at least two segments — the subject area, then the topic
  # inside it — each made of the characters a `Domain(…)` header admits. The reserved parking
  # group is never a name the dictionary may list.

  # guard: the reserved parking group is never listed
  if group == RESERVED_GROUP:
    raise SweepRefusedError("reserved_group", detail = f"`{RESERVED_GROUP}` is reserved and never listed")
  segments = group.split(".")

  # guard: a single segment names an area with no topic, or a topic with no area
  if len(segments) < 2:
    raise SweepRefusedError("single_segment", detail = f"`{group}` needs at least two dot-separated segments")

  # guard: every segment is non-empty and made of header-legal characters
  if not all(_SEGMENT_RE.match(segment) for segment in segments):
    raise SweepRefusedError("invalid_name", detail = f"`{group}` has an empty or illegal segment")


def _validate_gloss(group: str, gloss: str) -> None:
  """
  Validate a dictionary group gloss.

  Args:
    group: Group the gloss belongs to, used in the refusal message.
    gloss: Proposed gloss.

  Raises:
    SweepRefusedError: If the gloss is empty or spans more than one line.
  """
  # guard: a gloss is one non-empty line
  if not gloss.strip() or len(gloss.splitlines()) != 1:
    raise SweepRefusedError("invalid_gloss", detail = f"gloss for `{group}` must be one non-empty line")


def _terminator_of(line: str) -> str:
  """
  Return the line end a dictionary line carries.

  Args:
    line: One line of the dictionary, with its line end when it has one.

  Returns:
    The characters that end the line, empty for a last line with no line end.
  """
  # the line without its end, as the dictionary reader cuts it
  bare = line.splitlines()[0] if line else ""
  return line[len(bare):]


def _newline_of(lines: list[str]) -> str:
  """
  Return the line terminator a file uses.

  Args:
    lines: File lines with their terminators.

  Returns:
    CRLF or LF as the first line ended by either shows, LF when no line is.
  """
  # the file's own line terminator, taken from its first line ended by one of the two
  for line in lines:
    if line.endswith(_CRLF):
      return _CRLF
    if line.endswith(_LF):
      return _LF
  return _LF


def _build_entry_map(lines: list[str]) -> dict[str, _domains.DictionaryEntry]:
  """
  Index the dictionary entries by group name.

  Args:
    lines: Dictionary lines with their terminators.

  Returns:
    Entries keyed by group name.

  Raises:
    SweepRefusedError: If a group heading appears more than once.
  """
  entries = _domains.DomainDictionary.locate_entries(lines)
  mapping = { entry.group: entry for entry in entries }

  # guard: a file that lists one heading twice has no single entry to edit
  if len(mapping) != len(entries):
    raise SweepRefusedError("duplicate_group", detail = "the dictionary lists a group heading more than once")
  return mapping


def _require_entry(mapping: dict[str, _domains.DictionaryEntry], group: str) -> _domains.DictionaryEntry:
  """
  Look up the entry of a listed group.

  Args:
    mapping: Entries keyed by group name.
    group: Group to look up.

  Returns:
    Entry of the group.

  Raises:
    SweepRefusedError: If the group is the reserved group or is not listed.
  """
  # guard: the reserved parking group is never an entry an op could edit
  if group == RESERVED_GROUP:
    raise SweepRefusedError("reserved_group", detail = f"`{RESERVED_GROUP}` is reserved and never listed")

  # guard: an op on a group the dictionary does not list has nothing to edit
  if group not in mapping:
    raise SweepRefusedError("unknown_group", detail = f"`{group}` is not listed in the dictionary")
  return mapping[group]


def _is_blank(line: str) -> bool:
  """
  Report whether a line holds only whitespace.

  Args:
    line: Line to test.

  Returns:
    True when the line is empty or whitespace.
  """
  return not line.strip()


def _remove_entry(lines: list[str], entry: _domains.DictionaryEntry) -> list[str]:
  """
  Drop an entry's heading and gloss together with the blank lines that separate it from its neighbours.

  Args:
    lines: Dictionary lines with their terminators.
    entry: Entry to remove.

  Returns:
    Lines without the entry.
  """
  # the entry's own lines: the heading through its gloss
  start = entry.heading
  end = ( entry.gloss if entry.gloss is not None else entry.heading ) + 1

  # the blank lines after it go with it; for the last entry, the blank lines before it instead
  after = end
  while after < len(lines) and _is_blank(lines[after]):
    after += 1
  if after < len(lines):
    end = after
  else:
    while start > 0 and _is_blank(lines[start - 1]):
      start -= 1
  return lines[:start] + lines[end:]


def apply_dictionary(dictionary: Path, ops: DictionaryOps) -> DictionaryResult:
  """
  Apply a set of edits to the dictionary file.

  Guarantees:
    - The edit set is all-or-nothing: if any edit is refused, the file is left exactly as it was.
    - Lines that no edit changes, adds, or removes are written back byte for byte, line endings included.

  Notes:
    - Edits apply in a fixed order: renames, removals, gloss replacements, additions.
    - A missing file is created when an edit adds a group; it opens with the `# Domain groups` heading, then a blank
      line, then the entries.

  Args:
    dictionary: Path of the dictionary file.
    ops: Edits to apply.

  Returns:
    Outcome of the edits; empty, with no file written, when the edit set requests nothing.

  Raises:
    SweepRefusedError: If an edit names the reserved or an unlisted group, gives an invalid name or gloss, or would
      list a group twice; if the existing file cannot be opened or is not valid UTF-8 (reason
      `dictionary_unreadable`); or if the file cannot be written (reason `dictionary_unwritable`), in which case
      the file is left as it was.
  """

  # Contract:
  # The edit set is applied all-or-nothing: when any edit is refused, the dictionary file is left exactly as it was,
  # with no partial result on disk.
  # Every line that no edit changes, adds, or removes is preserved byte for byte, line endings included.

  # guard: no ops leave the file untouched
  if ops.is_empty():
    return DictionaryResult()

  # the file as lines with their terminators, cut where the wiki's dictionary reader cuts them, so every untouched
  # line is written back byte for byte; a missing file starts from the dictionary heading alone
  exists = dictionary.is_file()
  try:
    lines = _read_text(dictionary).splitlines(keepends = True) if exists else [ f"{_DICTIONARY_TITLE}{_LF}" ]
  except (OSError, UnicodeDecodeError) as error:
    raise SweepRefusedError("dictionary_unreadable", detail = f"{dictionary}: {error}") from error
  newline = _newline_of(lines)
  result = DictionaryResult(created = not exists)

  # renames rewrite the heading line only; the gloss stays
  mapping = _build_entry_map(lines)
  for old, new in ops.rename.items():
    entry = _require_entry(mapping, old)
    _validate_name(new)

    # guard: a rename onto a listed group would list it twice
    if new in mapping:
      raise SweepRefusedError("duplicate_group", detail = f"`{new}` is already listed")

    # the heading line takes the new name and keeps its own terminator
    lines[entry.heading] = f"{_HEADING_PREFIX}{new}{_terminator_of(lines[entry.heading])}"
    mapping = _build_entry_map(lines)
    result.renamed.append(f"{old}->{new}")

  # removals drop an entry's heading and gloss, one at a time against the shrinking file
  for group in ops.remove:
    lines = _remove_entry(lines, _require_entry(mapping, group))
    mapping = _build_entry_map(lines)
    result.removed.append(group)

  # gloss edits rewrite the gloss line, or add one under a heading that had none
  for group, text in ops.gloss.items():
    entry = _require_entry(mapping, group)
    _validate_gloss(group, text)
    if entry.gloss is None:
      # a heading that ended the file unterminated gets its line end before the gloss follows it
      if not _terminator_of(lines[entry.heading]):
        lines[entry.heading] += newline
      lines[entry.heading + 1:entry.heading + 1] = [ newline, f"{text}{newline}" ]
    else:
      lines[entry.gloss] = f"{text}{_terminator_of(lines[entry.gloss]) or newline}"
    mapping = _build_entry_map(lines)
    result.reglossed.append(group)

  # additions append at the end, one blank line apart from whatever precedes them
  for group, text in ops.add:
    _validate_name(group)
    _validate_gloss(group, text)

    # guard: a listed group is never added a second time
    if group in mapping:
      raise SweepRefusedError("duplicate_group", detail = f"`{group}` is already listed")

    # the new entry goes last, after a terminated line and one blank line
    if lines and not _terminator_of(lines[-1]):
      lines[-1] += newline
    if lines and not _is_blank(lines[-1]):
      lines.append(newline)
    lines.extend([ f"{_HEADING_PREFIX}{group}{newline}", newline, f"{text}{newline}" ])
    mapping = _build_entry_map(lines)
    result.added.append(group)

  # every op validated: write once
  try:
    _atomic_write(dictionary, "".join(lines))
  except OSError as error:
    raise SweepRefusedError("dictionary_unwritable", detail = f"{dictionary}: {error}") from error
  result.touched_paths = [ str(dictionary) ]
  return result


def _rewrite_header(lines: list[str], rel: str, line_no: int, old: str, new: str) -> HeaderRefusal | None:
  """
  Replace the group name in one Domain header line, in place.

  Args:
    lines: The file's lines with their terminators, a line ending at a line feed alone.
    rel: Repo-relative path of the file, used in a refusal.
    line_no: 1-based line the inventory saw the header on.
    old: Group the inventory saw in the header.
    new: Group to write in its place.

  Returns:
    `None` when the line was rewritten; else the refusal for this header, with its path, line, reason and detail.
  """
  where = f"{rel}:{line_no}"

  # guard: the file no longer reaches the line the header was seen on
  if line_no < 1 or line_no > len(lines):
    return { _KEY_PATH: rel, _KEY_LINE: line_no, _KEY_REASON: REASON_FILE_CHANGED,
             _KEY_DETAIL: f"{where} no longer exists" }
  raw = lines[line_no - 1]

  # guard: a carriage return that ends no line pair makes tools disagree on where this line starts
  if _LONE_CR_RE.search(raw):
    return { _KEY_PATH: rel, _KEY_LINE: line_no, _KEY_REASON: REASON_UNADDRESSABLE,
             _KEY_DETAIL: f"{where} holds a carriage return that ends no line, so the header cannot be told by "
                          f"its line" }

  # every `Domain(<group>):` form on the line, wherever it stands: no comment syntax is assumed
  found = list(_domains.DOMAIN_HEADER_RE.finditer(raw))

  # guard: several headers on one line cannot be told apart by the line alone
  if len(found) > 1:
    return { _KEY_PATH: rel, _KEY_LINE: line_no, _KEY_REASON: REASON_UNADDRESSABLE,
             _KEY_DETAIL: f"{where} holds {len(found)} Domain headers, so none can be told by its line" }

  # guard: the inventory saw one header of this group here; anything else means the file changed underneath
  if not found or found[0].group(1) != old:
    return { _KEY_PATH: rel, _KEY_LINE: line_no, _KEY_REASON: REASON_FILE_CHANGED,
             _KEY_DETAIL: f"{where} no longer holds the `Domain({old}):` header the inventory saw" }

  # only the span of the group name changes; every other byte of the line stays
  lines[line_no - 1] = raw[:found[0].start(1)] + new + raw[found[0].end(1):]
  return None


def refile_headers(repo: Path, files: list[str], dictionary: Path, *,
                   renames: dict[str, str], assign: list[Assignment],
                   inventory: Inventory | None = None) -> RefileResult:
  """
  Move Domain blocks to other dictionary groups by rewriting the group name in their header lines.

  Only the group name inside the header changes.

  Guarantees:
    - The refile is all-or-nothing: a refile that cannot be applied in full is not applied at all.
    - A refused target, assignment or header writes no file.
    - The new content of every file is staged beside it before any file changes, so a write that fails for lack of
      space changes no file.
    - A move into place that fails part-way restores every file already replaced to its original content by a
      rename, and one restore that fails never stops the others.
    - A refused write is always the refusal `file_unwritable`, never a raw `OSError`; it names the file whose write
      failed and carries the lists `restored`, `left_rewritten` and `missing`, all three present in every such
      refusal: the files put back, the files that could not be put back, and the files left missing, the last two
      each with the path its original content is kept under.
    - A file is left with its new content only when the refusal lists it under `left_rewritten`.
    - A file whose replacement failed and whose original could not be put straight back is always listed under
      `missing`, with the path its original content is kept under, and never stops the restores of the other files.
    - While a refile runs, a file being replaced exists at every instant wherever the file system offers hard links
      and renames atomically, as POSIX requires. Two limits remain: on a file system without hard links, on any
      platform, the file is absent until the new content takes its place, and only there can a file end up under
      `missing`; on Windows no gap-free replacement is promised.
    - A put-aside original that cannot be deleted after the refile landed never fails the refile; the result names
      every such file under `leftover_originals`.
    - A header is rewritten only when its line, counted at line feeds alone, holds exactly one `Domain(<group>):`
      form, naming the group the inventory saw there, and no carriage return that ends no line; any other line is
      never written to.

  Args:
    repo: Repository root.
    files: Repo-relative paths of the files in scope.
    dictionary: Path of the dictionary file.
    renames: Old group name mapped to the new one, applied to every block filed under the old group.
    assign: Per-block target groups, taking precedence over renames.
    inventory: The inventory whose headers are refiled; read afresh from `files` when omitted.

  Returns:
    Headers rewritten, files touched, the files in scope left alone because their blocks could not be learnt, and
    the repo-relative paths of the put-aside originals that could not be deleted.

  Raises:
    SweepRefusedError: If a target is the reserved or an unlisted group, an assignment misses a Domain header in
      scope, or one header is assigned two different groups; if a header's line no longer holds the header the
      inventory saw (reason `file_changed`) or cannot be told by its line (reason `unaddressable_header`), each
      such header listed under `refused`; if the dictionary cannot be read (reason `dictionary_unreadable`); if a
      language plugin fails (reason `provider_failed`); or if the filesystem refuses a write (reason
      `file_unwritable`, naming the file), always carrying three lists: `restored`, the paths of the files put back
      to their original content; `left_rewritten`, one entry per file that could not be put back; and `missing`,
      one entry per file left missing. Each entry of the last two holds the file's `path`, the `original` path its
      original content is kept under, and the `error`. The `detail` of that refusal also names every staged file
      that could not be deleted afterwards; such a file never fails the refile by itself.
  """

  # Contract:
  # A refile is applied all-or-nothing: when a target, an assignment or a header is refused, no file is written.
  # The new content of every file is staged beside it before any file changes, so a write that fails for lack of
  # space changes NO file. When moving a staged file into place fails part-way, every file already replaced is
  # put back to its original content by a rename, which needs no new space, and one restore that fails NEVER
  # stops the others. A refused write is ALWAYS the refusal `file_unwritable`, never a raw `OSError`: it names the
  # file whose write failed, lists under `restored` the files put back, and lists under `left_rewritten` every file
  # that could not be put back, each with the path its original content is kept under. A file is left with its
  # new content ONLY when it is listed there. A file whose replacement failed and whose original could not be put
  # straight back either does not exist any more: it is ALWAYS listed under `missing`, with the path its original
  # content is kept under, and it NEVER stops the restores of the other files. All three lists are present in
  # every `file_unwritable` refusal.

  # Contract:
  # While a refile runs, a file being replaced exists at every instant wherever the file system offers hard links
  # and renames atomically, as POSIX requires: its original gets a second name by a hard link and one rename
  # puts the new content in its place. Two named limits remain. On a file system without hard links, on any
  # platform, the file is renamed aside first and is absent until the new content takes its place; only there
  # can a file end up under `missing`. On Windows the replacement is still one rename, but its atomicity is
  # promised for POSIX only, so no gap-free replacement is promised there.

  # Contract:
  # A put-aside original that cannot be deleted after the refile landed NEVER fails the refile: the refile
  # succeeded, and the result names every such file under `leftover_originals`.

  # Contract:
  # A header is rewritten ONLY when its line — counted at line feeds alone, a carriage return before the line feed
  # belonging to the line end — holds exactly one `Domain(<group>):` form, that form names the group the inventory
  # saw there, and the line holds no carriage return that ends no line. Any other line is NEVER written to: a
  # missing form or another group refuses the refile as `file_changed`, several forms or a stray carriage return
  # as `unaddressable_header`.

  # Domain(wiki.domains):
  # # Refiling moves a block, it never rewrites it
  # Refiling a knowledge block changes the group name inside its header and nothing else: the indentation, the
  # comment decoration of whatever language the file is written in, the spacing inside the parentheses, any tags
  # after the colon, the title line, the body, the line ends and a byte order mark stay exactly as written. The
  # header is found on its line by its own form alone, so no comment syntax has to be known. A block may only move
  # to a group the dictionary lists, never back into the reserved parking group. A header whose line cannot be told
  # apart from another — two headers share it, or a stray carriage return makes tools count the lines differently —
  # is not moved at all, and neither is one whose line changed since it was read.

  groups = read_groups(dictionary)

  # every target must be a listed group, and never the parking slot
  for target in [ *renames.values(), *( item.group for item in assign ) ]:
    # guard: the parking slot is never a refile target
    if target == RESERVED_GROUP:
      raise SweepRefusedError("reserved_group", detail = f"`{RESERVED_GROUP}` is never a refile target")

    # guard: a block may only move into a group the dictionary lists
    if target not in groups:
      raise SweepRefusedError("unlisted_group", detail = f"`{target}` is not listed in the dictionary")

  # every Domain header in scope, keyed by its position; a position two headers share holds both
  seen = inventory if inventory is not None else build_inventory(repo, files, dictionary)
  headers: dict[tuple[str, int], list[Block]] = {}
  for block in seen.blocks:
    if block.kind == KIND_DOMAIN and block.path in files:
      headers.setdefault(( block.path, block.line ), []).append(block)

  # the point assignments, each on a real header and none contradicting another
  targets: dict[tuple[str, int], str] = {}
  for item in assign:
    key = ( item.path, item.line )

    # guard: an assignment must land on a Domain header inside the scope
    if key not in headers:
      raise SweepRefusedError(
        "no_domain_header", detail = f"{item.path}:{item.line} is not a Domain header in scope",
      )

    # guard: one line cannot be sent to two groups
    if targets.get(key, item.group) != item.group:
      raise SweepRefusedError(
        "conflicting_assign", detail = f"{item.path}:{item.line} is assigned two different groups",
      )
    targets[key] = item.group

  # the rewrites: an assignment wins over a rename for its block; a position two headers share is refused when
  # any of them would move
  plan: dict[str, list[tuple[int, str, str]]] = {}
  refused: list[HeaderRefusal] = []
  for key, sharing in headers.items():
    moves = [
      ( str(block.group), new ) for block in sharing
      if ( new := targets.get(key) or renames.get(str(block.group)) ) and new != block.group
    ]

    # nothing moves from this position
    if not moves:
      continue

    # guard: two headers the plugin reports on one line cannot be told apart by that line
    if len(sharing) > 1:
      refused.append({
        _KEY_PATH: key[0], _KEY_LINE: key[1], _KEY_REASON: REASON_UNADDRESSABLE,
        _KEY_DETAIL: f"{key[0]}:{key[1]} holds {len(sharing)} Domain headers, so none can be told by its line",
      })
      continue
    plan.setdefault(key[0], []).append(( key[1], *moves[0] ))

  # every edit validated in memory first: rewrite the group-name span of each header line and nothing else
  result = RefileResult(
    unanswered = [ item.path for item in seen.unanswered ],
    not_refilable = [ item.path for item in seen.not_refilable ],
  )
  rewrites: list[tuple[str, str, str]] = []
  for rel in sorted(plan):
    # the file's lines, counted at `\n` alone as the language plugins report them, each with its own terminator
    try:
      original = _read_text(repo / rel)
    except (OSError, UnicodeDecodeError) as error:
      refused.append({
        _KEY_PATH: rel, _KEY_LINE: plan[rel][0][0], _KEY_REASON: REASON_FILE_CHANGED,
        _KEY_DETAIL: f"{rel} can no longer be read as text: {error}",
      })
      continue
    lines = _split_lines(original)

    # each planned header of the file, rewritten in place or refused
    for line_no, old, new in sorted(plan[rel]):
      refusal = _rewrite_header(lines, rel, line_no, old, new)
      if refusal is not None:
        refused.append(refusal)
        continue
      result.rewritten.append({ _KEY_PATH: rel, _KEY_LINE: line_no, _KEY_OLD: old, _KEY_NEW: new })
    rewrites.append(( rel, original, "".join(lines) ))

  # guard: one refused header refuses the whole refile, and every refused header is named
  if refused:
    refused.sort(key = lambda item: ( item[_KEY_PATH], item[_KEY_LINE] ))
    raise SweepRefusedError(
      str(refused[0][_KEY_REASON]), detail = str(refused[0][_KEY_DETAIL]), extra = { _KEY_REFUSED: refused },
    )

  # Decision: the new content of every file is staged first and moved into place by renames, not written over
  # the files one by one with the old text rewritten on failure — rewriting an old text needs new disk space,
  # which is exactly what is missing when a write has just failed for lack of it, so such a restore fails too.
  # Staged this way, a full disk stops the refile before any file changed, and a restore is a rename.

  # stage: the new content of every file beside its target; nothing has changed yet
  staged: list[tuple[str, Path]] = []
  current = ""
  try:
    for rel, _original, text in rewrites:
      current = rel
      staged.append(( rel, _stage(repo / rel, text) ))
  except BaseException as error:
    stuck = _discard_staged(repo, [ tmp for _rel, tmp in staged ])

    # a write the filesystem refused is a refusal naming the file; no file was touched, so none needs restoring
    if isinstance(error, OSError):
      raise SweepRefusedError(
        "file_unwritable",
        detail = f"{current}: {error}" + ( f"; staged files left behind: {', '.join(stuck)}" if stuck else "" ),
        extra = { _KEY_RESTORED: [], _KEY_LEFT: [], _KEY_MISSING: [] },
      ) from error
    raise

  # swap: each staged file takes its target's place, the previous content stepping aside
  swapped: list[tuple[str, Path]] = []
  try:
    for rel, tmp in staged:
      current = rel
      swapped.append(( rel, _swap(tmp, repo / rel) ))
  except BaseException as error:
    # a file the failed swap left missing is named with the path its content is kept under
    missing: list[dict[str, str]] = []
    if isinstance(error, TargetMissingError):
      missing.append({
        _KEY_PATH: current, _KEY_ORIGINAL: _to_repo_rel(repo, error.original), _KEY_ERROR: str(error),
      })

    # every file already swapped is put back; one restore that fails never stops the others
    restored: list[str] = []
    left: list[dict[str, str]] = []
    for rel, aside in reversed(swapped):
      try:
        _restore(aside, repo / rel)
        restored.append(rel)
      except OSError as failure:
        left.append({ _KEY_PATH: rel, _KEY_ORIGINAL: _to_repo_rel(repo, aside), _KEY_ERROR: str(failure) })

    # only now, with every restore attempted, are the staged files that never reached their place dropped
    stuck = _discard_staged(repo, [ tmp for _rel, tmp in staged[len(swapped):] ])

    # guard: any other failure propagates as it is, once the restores were attempted
    if not isinstance(error, OSError):
      raise

    # the refusal names the file whose write failed, the files put back, each file left rewritten and each
    # file left missing
    left.sort(key = lambda item: item[_KEY_PATH])
    kept = "; ".join(f"{item[_KEY_PATH]} (original kept at {item[_KEY_ORIGINAL]})" for item in left)
    gone = "; ".join(f"{item[_KEY_PATH]} (original kept at {item[_KEY_ORIGINAL]})" for item in missing)
    raise SweepRefusedError(
      "file_unwritable",
      detail = (
        f"{current}: {error}"
        + ( f"; missing: {gone}" if missing else "" )
        + ( f"; could not be restored: {kept}" if left else "" )
        + ( f"; staged files left behind: {', '.join(stuck)}" if stuck else "" )
      ),
      extra = { _KEY_RESTORED: sorted(restored), _KEY_LEFT: left, _KEY_MISSING: missing },
    ) from error

  # the refile landed in full: the previous contents put aside are dropped; one that cannot be deleted is named
  # in the result and never fails a refile that succeeded
  for _rel, aside in swapped:
    try:
      _drop(aside)
    except OSError:
      result.leftover_originals.append(_to_repo_rel(repo, aside))
  result.leftover_originals.sort()
  result.touched_paths.extend(rel for rel, _, _ in rewrites)
  return result


def _snapshot_path(repo: Path) -> Path:
  """
  Locate the pre-run snapshot of a checkout.

  Args:
    repo: Repository root.

  Returns:
    Absolute path of the snapshot file, whether or not it exists.
  """
  return repo / SNAPSHOT_REL


def _query_git_dir_path(repo: Path, name: str) -> Path:
  """
  Resolve a path inside the repository's git directory.

  Args:
    repo: Repository root.
    name: Entry name inside the git directory.

  Returns:
    Absolute path of the entry.

  Raises:
    SweepRefusedError: If git cannot be started (reason `git_unavailable`) or exits non-zero (reason `git_failed`).
  """
  path = Path(_git(repo, *_GIT_PATH, name).stdout.strip())
  return path if path.is_absolute() else repo / path


def _query_changed(repo: Path, candidates: list[str]) -> list[str]:
  """
  List the candidate paths that differ from HEAD or are untracked and not ignored.

  Args:
    repo: Repository root.
    candidates: Repo-relative paths to test.

  Returns:
    Sorted subset of the candidates that changed; in a repository with no commit, every candidate git tracks or
    sees and does not ignore.

  Raises:
    SweepRefusedError: If git cannot be started (reason `git_unavailable`) or exits non-zero (reason `git_failed`).
  """

  # Domain(runtime.git-safety):
  # # What counts as changed before a repository's first commit
  # A repository that has no commit yet offers nothing to compare a file against, so every file that exists there
  # counts as changed. Taken before a sweep, that makes every existing file the operator's own unfinished work:
  # its first commit is theirs, and the sweep commits only the files it created itself, reporting the rest it
  # touched as held back.

  # guard: with no commit there is nothing to differ from, so every file git knows or sees is changed
  if _git(repo, *_GIT_VERIFY_HEAD, check = False).returncode != 0:
    known = set(_query_git_paths(repo, *_GIT_LS_ALL))
    return sorted(known & set(candidates))

  # differs from HEAD (staged, unstaged, or intent-to-add) or is untracked and not ignored
  changed = set(_query_git_paths(repo, *_GIT_DIFF_HEAD))
  changed.update(_query_git_paths(repo, *_GIT_LS_UNTRACKED))
  return sorted(changed & set(candidates))


def _query_hashes(repo: Path, paths: list[str]) -> dict[str, str]:
  """
  Hash the current content of files.

  Args:
    repo: Repository root.
    paths: Repo-relative paths to hash.

  Returns:
    Paths mapped to their git object hash, an empty string for a file that no longer exists.

  Raises:
    SweepRefusedError: If git cannot be started (reason `git_unavailable`) or exits non-zero (reason `git_failed`).
  """
  # a deleted file hashes to the empty string
  present = [ path for path in paths if ( repo / path ).is_file() ]
  out = _git(repo, *_GIT_HASH, *present).stdout.split() if present else []
  hashes = dict(zip(present, out, strict = True))
  return { path: hashes.get(path, "") for path in paths }


def _find_all_candidates(snap: dict) -> list[str]:
  """
  List the repo-relative paths a sweep run may change.

  Args:
    snap: Recorded snapshot of the run.

  Returns:
    Sorted scope files plus the dictionary when it lies inside the repository.
  """
  # a dictionary outside the repo is never part of a repo commit
  inside = [ snap[_SNAP_DICTIONARY] ] if not Path(snap[_SNAP_DICTIONARY]).is_absolute() else []
  return sorted({ *snap[_SNAP_FILES], *inside })


def save_snapshot(repo: Path, scope: Scope, dictionary: Path) -> Path:
  """
  Record the scope, the dictionary, and the paths already dirty before a sweep run.

  Notes:
    - Writes the snapshot under the checkout's `.runtime/` directory, which no commit of the sweep ever carries.

  Args:
    repo: Repository root.
    scope: Scope the run covers.
    dictionary: Path of the dictionary file.

  Returns:
    Path of the snapshot file.

  Raises:
    SweepRefusedError: If git cannot be started (reason `git_unavailable`) or exits non-zero (reason `git_failed`),
      or if the snapshot cannot be written (reason `snapshot_unwritable`).
  """
  # what the run may touch, and which of it the operator already had dirty before the run started
  snap: dict[str, object] = {
    _SNAP_FILES: scope.files, _SNAP_SOURCE: scope.source, _SNAP_DICTIONARY: _to_repo_rel(repo, dictionary),
  }
  snap[_SNAP_DIRTY] = _query_hashes(repo, _query_changed(repo, _find_all_candidates(snap)))

  # the snapshot lives beside the wiki's other per-checkout runtime files; every non-ASCII character is escaped,
  # so a path whose bytes are not UTF-8 survives the round trip
  path = _snapshot_path(repo)
  try:
    _atomic_write(path, json.dumps(snap, indent = 2) + "\n")
  except OSError as error:
    raise SweepRefusedError("snapshot_unwritable", detail = f"{path}: {error}") from error
  return path


def load_snapshot(repo: Path) -> dict:
  """
  Load the snapshot the scope verb recorded.

  Args:
    repo: Repository root.

  Returns:
    Decoded snapshot.

  Raises:
    SweepRefusedError: If no snapshot exists, or it cannot be opened, is not valid UTF-8, is not valid JSON, or is
      not the recorded object; the reason is `no_snapshot`.
  """
  path = _snapshot_path(repo)

  # guard: every verb after `scope` works on the scope the snapshot recorded
  if not path.is_file():
    raise SweepRefusedError("no_snapshot", detail = "run the `scope` verb first")

  # the snapshot as one JSON document
  try:
    snap = json.loads(path.read_text(encoding = _ENCODING))
  # a snapshot that cannot be read is as good as none
  except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
    raise SweepRefusedError("no_snapshot", detail = f"snapshot unreadable ({path}): {error}") from error

  # guard: a document that is not the recorded object names no scope and no dictionary
  if not isinstance(snap, dict) or not isinstance(snap.get(_SNAP_FILES), list) \
      or not isinstance(snap.get(_SNAP_DICTIONARY), str):
    raise SweepRefusedError("no_snapshot", detail = f"snapshot unreadable ({path}): not a snapshot")
  return snap


def _is_in_transaction(repo: Path) -> bool:
  """
  Report whether a merge, rebase, cherry-pick, or revert is in progress.

  Args:
    repo: Repository root.

  Returns:
    True when the repository is in the middle of such an operation.

  Raises:
    SweepRefusedError: If git cannot be started (reason `git_unavailable`) or exits non-zero (reason `git_failed`).
  """
  return any(_query_git_dir_path(repo, marker).exists() for marker in _TRANSACTION_MARKERS)


def commit(repo: Path) -> CommitResult:
  """
  Commit the paths the sweep changed, leaving out what the operator already had dirty.

  Notes:
    - A refusal is reported in the result status rather than raised.
    - The snapshot is dropped once the commit lands, has nothing to commit, or is skipped; a refusal keeps it so the
      caller can retry.

  Args:
    repo: Repository root.

  Returns:
    Outcome with the status, the commit hash and the committed paths when it landed, and any held-back paths.

  Raises:
    SweepRefusedError: If git cannot be started (reason `git_unavailable`), or exits non-zero outside the commit
      itself (reason `git_failed`).
  """

  # Domain(runtime.git-safety):
  # # What the sweep commits
  # The sweep commits only what it changed: the files of its scope and its dictionary that differ
  # from HEAD now. A file the operator already had dirty before the run is never swept into the
  # commit — left out silently when the run did not change it, held back and reported when it did.
  # The index belongs to the operator, so staged content refuses the commit, and in a merge,
  # rebase, cherry-pick or revert the commit is skipped and the paths are reported instead.

  # guard: no snapshot, no record of what the run may commit
  try:
    snap = load_snapshot(repo)
  except SweepRefusedError as error:
    return CommitResult(status = STATUS_REFUSED, reason = error.reason, detail = error.detail)

  # the run's changes, minus the operator's own pre-run edits
  dirty_before: dict[str, str] = snap.get(_SNAP_DIRTY, {})
  changed = _query_changed(repo, _find_all_candidates(snap))
  now = _query_hashes(repo, [ path for path in changed if path in dirty_before ])
  held = sorted(path for path, digest in now.items() if digest != dirty_before[path])
  paths = [ path for path in changed if path not in dirty_before ]
  snap_path = _snapshot_path(repo)

  # guard: inside a transaction the commit is the operator's; report what would have gone in
  if _is_in_transaction(repo):
    snap_path.unlink(missing_ok = True)
    return CommitResult(status = STATUS_SKIPPED, paths = paths, held = held)

  # guard: staged content is the operator's and a pathspec commit would still race it; intent-to-add never blocks
  if _query_git_paths(repo, *_GIT_DIFF_CACHED):
    return CommitResult(status = STATUS_REFUSED, paths = paths, held = held, reason = REASON_STAGED,
                        detail = _DETAIL_STAGED)

  # guard: nothing the run changed is left to commit
  if not paths:
    snap_path.unlink(missing_ok = True)
    return CommitResult(status = STATUS_NOOP, held = held)

  # untracked paths enter the index as intent-to-add only, then the commit names every path
  untracked = set(_query_git_paths(repo, *_GIT_LS_UNTRACKED, _PATHS_FOLLOW, *paths))
  if untracked:
    _git(repo, *_GIT_ADD_INTENT, *sorted(untracked))
  proc = _git(repo, *_GIT_COMMIT, *paths, check = False)

  # guard: a refused commit (a hook, a lock) keeps the snapshot so the caller can retry
  if proc.returncode != 0:
    return CommitResult(status = STATUS_REFUSED, paths = paths, held = held, reason = REASON_COMMIT_FAILED,
                        detail = ( proc.stderr or proc.stdout ).strip())

  # the commit landed: record it and drop the snapshot
  snap_path.unlink(missing_ok = True)
  sha = _git(repo, *_GIT_HEAD).stdout.strip()
  return CommitResult(status = STATUS_COMMITTED, sha = sha, paths = paths, held = held)


def _emit(payload: dict) -> None:
  """
  Print a payload as one JSON line on stdout.

  Notes:
    - A payload naming a path whose bytes are not UTF-8 is printed with every non-ASCII character escaped; such a
      path then reads as lone surrogate escapes, which turn back into the path's bytes.

  Args:
    payload: JSON-serialisable result of a verb.
  """
  # the line as it reads best: non-ASCII text left as it is
  line = json.dumps(payload, ensure_ascii = False)

  # a path whose bytes are not text cannot be printed that way: every non-ASCII character is escaped instead
  if not _is_utf8(line):
    line = json.dumps(payload)
  print(line)


def _read_json_arg(arg: str) -> object:
  """
  Decode a JSON document from a file or from stdin.

  Args:
    arg: File path, or `-` to read stdin.

  Returns:
    Decoded JSON value.

  Raises:
    SweepRefusedError: If the document cannot be read, is not valid UTF-8, or is not valid JSON; the refusal is an
      invalid input that names the document.
  """
  # a document that cannot be read, is not text or is not JSON is a malformed input, reported by name
  name = _STDIN_NAME if arg == _STDIN_ARG else arg
  try:
    raw = sys.stdin.read() if arg == _STDIN_ARG else Path(arg).read_text(encoding = _ENCODING)
    return json.loads(raw)
  except OSError as error:
    raise SweepRefusedError(REASON_INVALID_INPUT, detail = f"{name} cannot be read: {error}") from error
  except UnicodeDecodeError as error:
    raise SweepRefusedError(REASON_INVALID_INPUT, detail = f"{name} is not valid UTF-8: {error}") from error
  except json.JSONDecodeError as error:
    raise SweepRefusedError(REASON_INVALID_INPUT, detail = f"{name} is not valid JSON: {error}") from error


def _query_repo_root(arg: str | None) -> Path:
  """
  Find the root of the git checkout a sweep works in.

  Args:
    arg: Directory inside the target repository, or `None` for `$LAZY_REPO_ROOT`, then the working directory.

  Returns:
    Root of the checkout that directory sits in, a linked worktree's own root inside one.

  Raises:
    SweepRefusedError: If git is not on `PATH` (reason `git_unavailable`), or if the directory is not inside a git
      repository (reason `not_a_repo`).
  """
  # guard: nothing below works without git, and its absence is not the same as a directory outside a checkout
  if shutil.which(_GIT) is None:
    raise SweepRefusedError("git_unavailable", detail = "git not found on PATH")

  # the root of the checkout the directory sits in; outside git the locator hands back the directory itself
  root = _wiki_locator.query_repo_root(arg)

  # guard: every verb works inside a git checkout, which only git can name
  if _wiki_locator.find_checkout_toplevel(root) is None:
    raise SweepRefusedError("not_a_repo", detail = f"{arg or root} is not inside a git repository")
  return root


def _snapshot_dictionary(repo: Path, snap: dict) -> Path:
  """
  Resolve the dictionary path a snapshot recorded.

  Args:
    repo: Repository root.
    snap: Recorded snapshot of the run.

  Returns:
    Absolute path of the dictionary.
  """
  path = Path(snap[_SNAP_DICTIONARY])
  return path if path.is_absolute() else repo / path


def _to_json_blocks(blocks: list[Block]) -> list[dict]:
  """
  Convert blocks to JSON-ready dictionaries.

  Args:
    blocks: Blocks to convert.

  Returns:
    One dictionary per block, in order.
  """
  return [ asdict(block) for block in blocks ]


def _cmd_scope(repo: Path, args: argparse.Namespace) -> tuple[int, dict]:
  """
  Resolve the sweep scope and its dictionary and record them for the later verbs.

  Args:
    repo: Repository root.
    args: Parsed command-line arguments.

  Returns:
    Exit code and the JSON payload to print.

  Raises:
    SweepRefusedError: If the domain tooling is not configured (reason `domains_unconfigured`), if git cannot be
      started (reason `git_unavailable`) or cannot resolve the scope (reason `git_failed`), or if the snapshot
      cannot be saved (reason `snapshot_unwritable`).
  """
  # the settings come from the nearest directory holding them within the checkout, a nested project's own included
  settings_root = _wiki_locator.query_settings_root(args.repo)
  scope = resolve_scope(repo, list(args.paths), settings_root = settings_root)
  dictionary = resolve_dictionary(settings_root)
  path = save_snapshot(repo, scope, dictionary)
  return _EXIT_OK, {
    _KEY_STATUS: "ok", "files": scope.files, "source": scope.source,
    "dictionary": _to_repo_rel(repo, dictionary), "dictionary_exists": dictionary.is_file(), "snapshot": str(path),
  }


def _cmd_inventory(repo: Path, _args: argparse.Namespace) -> tuple[int, dict]:
  """
  Report the knowledge blocks of the recorded scope and how they are filed.

  Args:
    repo: Repository root.
    _args: Parsed command-line arguments, unused.

  Returns:
    Exit code and the JSON payload to print.

  Raises:
    SweepRefusedError: If no usable snapshot was recorded (reason `no_snapshot`), if the dictionary exists and
      cannot be opened or is not valid UTF-8 (reason `dictionary_unreadable`), or if a language plugin fails
      (reason `provider_failed`).
  """
  snap = load_snapshot(repo)
  inv = build_inventory(repo, list(snap[_SNAP_FILES]), _snapshot_dictionary(repo, snap))
  return _EXIT_OK, {
    _KEY_STATUS: "ok", "blocks": _to_json_blocks(inv.blocks), "groups": inv.groups,
    "unfiled": _to_json_blocks(inv.unfiled),
    "unknown_groups": { group: _to_json_blocks(blocks) for group, blocks in inv.unknown_groups.items() },
    "unanswered": [ asdict(item) for item in inv.unanswered ],
    "not_refilable": [ asdict(item) for item in inv.not_refilable ],
    "warnings": inv.warnings,
  }


def _cmd_dictionary_apply(repo: Path, args: argparse.Namespace) -> tuple[int, dict]:
  """
  Apply the dictionary edits from the ops document.

  Args:
    repo: Repository root.
    args: Parsed command-line arguments.

  Returns:
    Exit code and the JSON payload to print.

  Raises:
    SweepRefusedError: If the ops are malformed (reason `invalid_input`), if no usable snapshot was recorded (reason
      `no_snapshot`), if an edit is refused, if the existing dictionary cannot be opened or is not valid UTF-8
      (reason `dictionary_unreadable`), or if the dictionary cannot be written (reason `dictionary_unwritable`).
  """
  ops = DictionaryOps.from_json(_read_json_arg(args.ops))
  result = apply_dictionary(_snapshot_dictionary(repo, load_snapshot(repo)), ops)
  payload = asdict(result)
  payload[_KEY_TOUCHED] = [ _to_repo_rel(repo, Path(path)) for path in result.touched_paths ]
  return _EXIT_OK, { _KEY_STATUS: "applied" if result.touched_paths else "noop", **payload, _KEY_REASON: None }


def _parse_refile_plan(data: object) -> tuple[dict[str, str], list[Assignment]]:
  """
  Validate a decoded refile plan and split it into renames and assignments.

  Args:
    data: Decoded JSON value, expected to be an object with the optional keys `renames` and `assign`.

  Returns:
    Group renames and per-block assignments.

  Raises:
    SweepRefusedError: If the plan or one of its entries has the wrong shape.
  """
  # guard: the plan is a JSON object
  if not isinstance(data, dict):
    raise SweepRefusedError(REASON_INVALID_INPUT, detail = "the refile plan must be a JSON object")

  # the whole-group renames the plan asks for
  renames = _require_str_map(data.get(_PLAN_RENAMES, {}), _PLAN_RENAMES)

  # each assignment names a path, a 1-based line, and a group
  assign: list[Assignment] = []
  for entry in _require_list(data.get(_PLAN_ASSIGN, []), _PLAN_ASSIGN):
    # guard: an assignment carries a string path, an integer line, and a string group
    if not isinstance(entry, dict) or not isinstance(entry.get(_KEY_PATH), str) \
        or not isinstance(entry.get(_KEY_LINE), int) or not isinstance(entry.get(_KEY_GROUP), str):
      raise SweepRefusedError(
        REASON_INVALID_INPUT, detail = "each assign entry needs string `path`, integer `line`, string `group`",
      )
    assign.append(Assignment(path = entry[_KEY_PATH], line = entry[_KEY_LINE], group = entry[_KEY_GROUP]))
  return renames, assign


def _cmd_refile_headers(repo: Path, args: argparse.Namespace) -> tuple[int, dict]:
  """
  Rewrite the group in Domain headers according to the refile plan.

  Args:
    repo: Repository root.
    args: Parsed command-line arguments.

  Returns:
    Exit code and the JSON payload to print.

  Raises:
    SweepRefusedError: If the plan is malformed (reason `invalid_input`), if no usable snapshot was recorded (reason
      `no_snapshot`), if a refile is refused, if the dictionary exists and cannot be opened or is not valid UTF-8
      (reason `dictionary_unreadable`), if a language plugin fails (reason `provider_failed`), or if a file cannot
      be written (reason `file_unwritable`).
  """
  renames, assign = _parse_refile_plan(_read_json_arg(args.plan))
  snap = load_snapshot(repo)
  result = refile_headers(repo, list(snap[_SNAP_FILES]), _snapshot_dictionary(repo, snap),
                          renames = renames, assign = assign)
  return _EXIT_OK, {
    _KEY_STATUS: "applied" if result.rewritten else "noop", **asdict(result), _KEY_REASON: None,
  }


def _cmd_commit(repo: Path, _args: argparse.Namespace) -> tuple[int, dict]:
  """
  Commit what the sweep changed.

  Args:
    repo: Repository root.
    _args: Parsed command-line arguments, unused.

  Returns:
    Exit code, non-zero when the commit was refused, and the JSON payload to print.

  Raises:
    SweepRefusedError: If git fails outside the commit itself.
  """
  result = commit(repo)
  return ( _EXIT_REFUSED if result.status == STATUS_REFUSED else _EXIT_OK ), asdict(result)


# The verb table the parser dispatches through
_COMMANDS = {
  _VERB_SCOPE: _cmd_scope,
  _VERB_INVENTORY: _cmd_inventory,
  _VERB_DICTIONARY_APPLY: _cmd_dictionary_apply,
  _VERB_REFILE_HEADERS: _cmd_refile_headers,
  _VERB_COMMIT: _cmd_commit,
}


def _build_parser() -> argparse.ArgumentParser:
  """
  Build the command-line parser with one sub-command per verb.

  Returns:
    Configured argument parser.
  """
  parser = _SweepArgumentParser(prog = _PROG, description = _DESCRIPTION)
  verbs = parser.add_subparsers(dest = _ARG_VERB, required = True, parser_class = _SweepArgumentParser)

  # the reading verbs: the scope snapshot and the block inventory
  scope = verbs.add_parser(_VERB_SCOPE, help = _HELP_SCOPE)
  scope.add_argument(_ARG_PATHS, nargs = "*", help = _HELP_PATHS)
  verbs.add_parser(_VERB_INVENTORY, help = _HELP_INVENTORY)

  # the writing verbs: dictionary edits, header refiles and the commit
  apply = verbs.add_parser(_VERB_DICTIONARY_APPLY, help = _HELP_APPLY)
  apply.add_argument(_ARG_OPS, help = _HELP_OPS)
  refile = verbs.add_parser(_VERB_REFILE_HEADERS, help = _HELP_REFILE)
  refile.add_argument(_ARG_PLAN, help = _HELP_PLAN)
  verbs.add_parser(_VERB_COMMIT, help = _HELP_COMMIT)

  # every verb takes the repo it works on
  for sub in verbs.choices.values():
    sub.add_argument(_ARG_REPO, default = None, help = _HELP_REPO)
  return parser


def main(argv: list[str]) -> int:
  """
  Run the knowledge-sweep command line.

  Notes:
    - Prints exactly one JSON line on stdout describing the outcome.
    - A refused operation reports status `refused` with the verb's own keys, a `reason` and a `detail`; a refusal
      may add keys of its own, such as the refused headers of a refile or the failed language plugin.
    - Status `error` with reason `invalid_input` is reported only for the caller's own malformed input: a command
      line that cannot be read, or an input document that cannot be read, is not UTF-8, is not JSON, or has the
      wrong shape. A command line that cannot be read also gets the usage text on stderr.
    - An operating-system error no other branch classified is a refusal with reason `os_error`, never an invalid
      input.

  Args:
    argv: Command-line arguments without the program name; `--repo` names a directory inside the target repository
      (default: `$LAZY_REPO_ROOT`, then the working directory), and the sweep works in the root of its checkout.

  Returns:
    Exit code: 0 on success, 1 when the operation is refused for any reason, 2 only when the caller's own command
    line or input document is invalid.
  """
  # guard: a command line that cannot be read is the caller's own malformed input, told on the one JSON line
  try:
    args = _build_parser().parse_args(argv)
  except SweepRefusedError as error:
    _emit({ _KEY_STATUS: "error", _KEY_REASON: error.reason, _KEY_DETAIL: error.detail })
    return _EXIT_USAGE

  # dispatch the verb; a refusal becomes a JSON line with the verb's own keys and exit 1
  try:
    repo = _query_repo_root(args.repo)
    code, payload = _COMMANDS[args.verb](repo, args)
  except SweepRefusedError as error:
    code, payload = _EXIT_REFUSED, {
      _KEY_STATUS: STATUS_REFUSED, **_REFUSAL_KEYS[args.verb], **error.extra, _KEY_REASON: error.reason,
      _KEY_DETAIL: error.detail,
    }

    # a malformed input document is an argument error, not a refusal of the operation
    if error.reason == REASON_INVALID_INPUT:
      code, payload = _EXIT_USAGE, {
        _KEY_STATUS: "error", _KEY_REASON: error.reason, _KEY_DETAIL: error.detail,
      }
  # an operating-system error no branch classified is reported as what it is, with its own class and path
  except OSError as error:
    code, payload = _EXIT_REFUSED, {
      _KEY_STATUS: STATUS_REFUSED, **_REFUSAL_KEYS[args.verb], _KEY_REASON: REASON_OS_ERROR,
      _KEY_DETAIL: f"{type(error).__name__}: {error}",
    }
  _emit(payload)
  return code


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
