"""
Install phase implementations for /lazy-js.install.

CLI: `python3 js_install_phases.py phase<N> <consumer_repo_dir> [--outside-git]` runs the named phase
against the consumer repo. The root must be an absolute path to a checkout's root, or to a directory outside git
when `--outside-git` is given; `phase6` instead takes the settings root, which may be any directory inside the
checkout. Phases are idempotent; safe to re-run.

Phases:
  Numbered phases cover the consumer's rules, tool wrappers and checker configs, `package.json`, overlay
  guidelines, expert registration and installed modules; each phase's own docstring states its effect.

Scaffold-template sync is not a phase: the install skill runs the core CLI verb `scaffold sync-plugin` for the
templates.
"""
from __future__ import annotations

import abc
import contextlib
import copy
import enum
import json
import os
import re
import shutil
import stat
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
import js_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import js_pch  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# A value read from a JSON document
type JsonValue = dict[str, JsonValue] | list[JsonValue] | str | int | float | bool | None

# Location of the plugin tree (this file lives at .../bin/js_install_phases.py)
# Allow override via env (Claude Code sets CLAUDE_PLUGIN_ROOT; consumer install → cache path, not dev source).
# Default fallback resolves to .../plugins/claude/lazycortex-js, the parent of this bin/.
# Single assignment so PLUGIN_ROOT reads as the module constant it is.
_env_root = os.environ.get("CLAUDE_PLUGIN_ROOT")
PLUGIN_ROOT = Path(_env_root).resolve() if _env_root else _BIN.parent

# The consumer's project file, at the repository root
PACKAGE_NAME = "package.json"
# The consumer's tracked settings file, relative to the repository root
SETTINGS_REL = ".claude/lazy.settings.json"
# The text encoding of every file a phase reads or writes
ENCODING = "utf-8"
# The line ending a phase writes when the file it edits shows none of its own
LF = "\n"
# The plugin directory that holds the shipped templates
TEMPLATES_REL = "templates"
# The fewest command-line words a run needs: the script, the phase and the consumer directory
ARGC_MIN = 3


# ----------------------------------------------------------------------------------------
class State(enum.StrEnum):
  """
  The outcome words a receipt reports for one item.

  Attributes:
    INSTALLED: The item was absent and has been written.
    REFRESHED: The item differed from its shipped source and has been replaced.
    EXTENDED: The item was present and gained what it lacked.
    UNCHANGED: The item was already as it should be and was not written.
    KEPT_LOCAL: The item is present with a value of the consumer's own and was left alone.
    MANUAL_EDIT: The item could not be edited safely and is left to the operator.
    SKIPPED: The item was not attempted because an earlier one stopped the phase.
    FAILED: A write of the item did not land.
  """

  INSTALLED = "installed"
  REFRESHED = "refreshed"
  EXTENDED = "extended"
  UNCHANGED = "unchanged"
  KEPT_LOCAL = "kept-local"
  MANUAL_EDIT = "manual-edit"
  SKIPPED = "skipped"
  FAILED = "failed"


# ----------------------------------------------------------------------------------------
class RepoRootCheck:
  """
  The check a repository root given on the command line passes before any install phase runs.

  Attributes:
    OUTSIDE_GIT_FLAG: Command-line flag that allows a root outside every git repository.
    REFUSAL: Refusal line template, formatted with the argument as received and the reason.
    REASON_RELATIVE: Reason given for a root that is not an absolute path.
    REASON_MISSING: Reason given for a root that names no existing directory.
    REASON_SUBDIR: Reason template for a root inside a checkout that is not its root, given the checkout root.
    REASON_NO_GIT: Reason given for a root outside every git repository when the flag is absent.
    arg: The root argument exactly as received.
    outside_git: Whether the caller allowed a directory outside every git repository.
    nested: Whether any directory inside a checkout is accepted, not only the checkout's root.
  """

  # Command-line flag that allows a root outside every git repository
  OUTSIDE_GIT_FLAG = "--outside-git"
  # Refusal line printed on standard error, formatted with the argument as received and the reason
  REFUSAL = "refused repo root '{arg}': {reason}"
  # Reason for a root that is not an absolute path
  REASON_RELATIVE = "not an absolute path"
  # Reason for a root that names no existing directory
  REASON_MISSING = "no such directory"
  # Reason for a root inside a checkout that is not its root, formatted with the checkout root
  REASON_SUBDIR = "a subdirectory of the checkout rooted at {top}, not its root"
  # Reason for a root outside every git repository without the flag
  REASON_NO_GIT = "not inside a git repository; pass --outside-git to install outside git"


  def __init__(self, arg: str, *, outside_git: bool = False, nested: bool = False) -> None:
    """
    Hold one root argument and the allowances the caller gave for it.

    Args:
      arg: The root argument exactly as received.
      outside_git: Whether a directory outside every git repository is accepted.
      nested: Whether any directory inside a checkout is accepted, not only the checkout's root.
    """
    self.arg = arg
    self.outside_git = outside_git
    self.nested = nested


  def query_refusal(self) -> str | None:
    """
    Return why the root is refused, or nothing when it is accepted.

    Guarantees:
      - A root is accepted only when it is an absolute path naming an existing directory that is the root of a git
        checkout, or any directory inside a checkout when `nested` is set, or a directory outside every git
        repository when `outside_git` is set; every other root is refused.
      - The check never writes: no file or directory is created anywhere, whatever the argument.

    Returns:
      The refusal line naming the argument and the reason, or None for an accepted root.
    """

    # Contract:
    # A root is accepted only when it is an absolute path naming an existing directory that is the root of a git
    # checkout, or any directory inside a checkout when `nested` is set, or a directory outside every git repository
    # when `outside_git` is set. Every other root is refused. Setting `outside_git` never relaxes the checkout rules
    # for a directory that lies inside a checkout.

    # Contract:
    # The check never writes. No file or directory is created anywhere, whatever the argument, so a refused root
    # leaves the filesystem exactly as it was.

    # the root argument, still unresolved, so a relative spelling stays visible
    path = Path(self.arg)

    # guard: a relative root would resolve against whatever directory the caller happens to run in
    if not path.is_absolute():
      return self.REFUSAL.format(arg = self.arg, reason = self.REASON_RELATIVE)

    # guard: a root that does not exist would be created by the first write
    if not path.is_dir():
      return self.REFUSAL.format(arg = self.arg, reason = self.REASON_MISSING)

    # outside every git repository the root stands only with the caller's explicit allowance
    if (top := js_locator.find_checkout_toplevel(path)) is None:
      return None if self.outside_git else self.REFUSAL.format(arg = self.arg, reason = self.REASON_NO_GIT)

    # inside a checkout the root is its toplevel, unless the phase accepts any directory within it
    if self.nested or top == path.resolve():
      return None
    return self.REFUSAL.format(arg = self.arg, reason = self.REASON_SUBDIR.format(top = top))


# ----------------------------------------------------------------------------------------
class BaseInstallPhase(abc.ABC):
  """
  Base of the install phases: one idempotent installation step against a consumer repository.

  Responsibilities:
    - Hold the consumer repository the phase works on.
    - Land a file's bytes whole or not at all, and tell whether they landed.

  Subclassing:
    - Implement `run` to perform the phase and return its exit code.
    - Pass `consumer_dir` to the base initializer so the phase knows the repository it works on.

  Attributes:
    consumer_dir: Root directory of the consumer repository being installed into.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the phase to the consumer repository it installs into.

    Args:
      consumer_dir: Root directory of the consumer repository being installed into.
    """
    self.consumer_dir: Path = consumer_dir


  @abc.abstractmethod
  def run(self) -> int:
    """
    Run the phase and print its receipt.

    Returns:
      0 on success, 1 when the phase reports a failure.
    """


  @staticmethod
  def _write_verified(target: Path, body: bytes) -> bool:
    """
    Write bytes to a file and confirm the file holds them.

    Guarantees:
      - The target either ends up holding exactly the given bytes or stays as it was, never a part of them.
      - The answer is True only after the target was read back and found to hold the bytes.

    Notes:
      - A target that is a symbolic link is written through: the file it names is replaced, the link stays.
      - An existing file keeps its permission bits.

    Args:
      target: File to create or replace; its parent directories are created when missing.
      body: The bytes the file must hold afterwards.

    Returns:
      True when the file was read back and holds exactly `body`, False when any step failed.
    """

    # Contract:
    # The target either ends up holding exactly the given bytes or stays as it was, never a part of them. The
    # answer is True only after the target was read back and found to hold the bytes.

    # the file a link names is the one replaced, so the consumer's link survives
    real = target.resolve()
    scratch = real.with_name(f".{real.name}.{os.getpid()}.tmp")

    # the bytes land in a scratch file beside the target and replace it in one step; a step that fails leaves
    # the target as it was and removes the scratch file
    try:
      real.parent.mkdir(parents = True, exist_ok = True)
      scratch.write_bytes(body)
      if real.exists():
        shutil.copymode(real, scratch)
      os.replace(scratch, real)
      return real.read_bytes() == body
    except OSError:
      with contextlib.suppress(OSError):
        scratch.unlink(missing_ok = True)
      return False


  def _mirror(self, source: Path, target: Path) -> State:
    """
    Reconcile one shipped file with its copy in the consumer.

    Notes:
      - Writes the copy when it is absent or differs from the shipped file; an identical copy is left untouched.

    Args:
      source: The shipped file.
      target: The consumer's copy.

    Returns:
      `installed`, `unchanged`, `refreshed`, or `failed` when the shipped file cannot be read, the existing copy
      cannot be read, or the write does not land. A copy that cannot be read is left as it is.
    """

    # Domain(install.reconciliation):
    # # Shipped-file reconciliation states
    # A file the plugin ships is fully install-owned: reconciliation never blends shipped
    # and existing content, it either leaves a byte-identical file untouched or replaces it
    # wholesale. The three settled outcomes — freshly created, already identical, replaced
    # because it drifted — are distinct from a failure outcome that only fires when a write
    # does not actually land: the target is read back after writing, and any mismatch there
    # downgrades an apparently completed install step to a failure instead of reporting
    # success on unverified disk state.

    # guard: a shipped file that cannot be read has nothing to mirror
    try:
      shipped = source.read_bytes()
    except OSError:
      return State.FAILED

    # an absent copy is installed
    if not target.exists():
      return State.INSTALLED if self._write_verified(target, shipped) else State.FAILED

    # guard: a copy that cannot be read cannot be compared, nor read back after a write, so it is never replaced
    try:
      existing = target.read_bytes()
    except OSError:
      return State.FAILED

    # an identical copy is left as it is
    if existing == shipped:
      return State.UNCHANGED

    # a differing copy is refreshed, an outcome only once the copy actually holds the shipped bytes
    return State.REFRESHED if self._write_verified(target, shipped) else State.FAILED


# ----------------------------------------------------------------------------------------
class Phase1MirrorRules(BaseInstallPhase):
  """
  Install phase that mirrors the plugin's shipped rule files into the consumer's `.claude/rules/`
  directory.

  Responsibilities:
    - Write every shipped rule file to the consumer's rules directory and print a JSON receipt naming each
      rule's outcome.

  Guarantees:
    - Leaves any consumer rule file not shipped by the plugin untouched.
    - Verifies each write by re-reading the target before reporting a successful outcome.

  Attributes:
    RULE_SUFFIX: Filename suffix that marks a shipped file as a rule.
    SOURCE_REL: Plugin directory that holds the shipped rule files.
    TARGET_REL: Consumer directory that receives the mirrored rule files, relative to the repository root.
    source_dir: Directory holding the plugin's shipped rule files.
    target_dir: Consumer's rules directory that receives the mirrored files.
  """

  RULE_SUFFIX = ".md"
  SOURCE_REL = "rules"
  TARGET_REL = ".claude/rules"


  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the phase to the consumer repository and name both rule directories.

    Args:
      consumer_dir: Root directory of the consumer repository being installed into.
    """
    # the base keeps the consumer repository
    super().__init__(consumer_dir = consumer_dir)

    # the shipped rules and where their mirrors go
    self.source_dir: Path = PLUGIN_ROOT / self.SOURCE_REL
    self.target_dir: Path = consumer_dir / self.TARGET_REL


  def run(self) -> int:
    """
    Mirror every shipped rule into the consumer's rules directory.

    Guarantees:
      - Writes only files the plugin ships; any other file already in the consumer's rules directory is left
        untouched.
      - Reports a rule as installed or refreshed only after its target has been read back and found to hold
        the shipped bytes; a write that does not verify is reported as failed and the run returns 1.
      - A plugin tree that carries no rule is a broken install, never an empty one: nothing is written, the
        receipt gains an `error` naming the directory searched, and the run returns 1.

    Notes:
      - Prints a JSON receipt to stdout mapping each rule filename to `installed`, `unchanged`,
        `refreshed`, or `failed`.

    Returns:
      0 when every rule verified successfully, 1 when at least one write failed verification or the plugin
      tree carries no rule.
    """

    # Contract:
    # Only files shipped by the plugin under its rules directory are ever written to the
    # consumer's rules directory; any other file already present there is left untouched.

    # Contract:
    # A rule is reported as installed or refreshed only after its target has been read back and
    # found to hold the shipped bytes; a write that does not verify is reported as failed, and
    # the run then returns 1.

    # Contract:
    # A plugin tree that carries no rule is a broken install, NEVER an empty one: nothing is written, the
    # receipt gains an `error` naming the directory searched, and the run returns 1. The install skill stops
    # on that exit code.

    # the rules the plugin tree carries; a tree without the directory carries none
    shipped: list[str] = []
    if self.source_dir.is_dir():
      shipped = sorted(name for name in os.listdir(self.source_dir) if name.endswith(self.RULE_SUFFIX))

    # guard: no rule to mirror means the plugin itself is incomplete, and the run must not read as a success
    if not shipped:
      error = f"the plugin carries no rule file under {self.source_dir}; update or reinstall the plugin"
      print(json.dumps({ "phase": "phase1", "rules": {}, "error": error }, indent = 2))
      return 1

    # every shipped rule is reconciled with its mirror
    states = { name: self._mirror(self.source_dir / name, self.target_dir / name) for name in shipped }
    print(json.dumps({ "phase": "phase1", "rules": states }, indent = 2))

    # an unverified write must not read as a successful mirror, so it decides the exit code
    return 1 if State.FAILED in states.values() else 0


# ----------------------------------------------------------------------------------------
class Phase2Wrappers(BaseInstallPhase):
  """
  Install phase that deploys the plugin's wrapper scripts and shared checker files into the consumer's `cli/`
  directory.

  The copies are byte-for-byte, and the consumer's `.gitignore` is kept listing the installed modules.

  Responsibilities:
    - Write each shipped file to the consumer's `cli/` directory when it is absent or differs.
    - Add the installed-modules line to `.gitignore` when no spelling of it is present, and drop the trailing
      slash of a line that ignores the modules as a directory only.
    - Print one JSON receipt naming the outcome of every file and of the ignore line.

  Guarantees:
    - Leaves a `.gitignore` that already ignores `node_modules` without a trailing slash byte-for-byte untouched.
    - Leaves a copy that already equals its shipped source unwritten.
    - Reports each file's outcome (`installed`, `unchanged`, `refreshed` or `failed`) in one JSON receipt.
    - Verifies each write by re-reading the target before reporting a successful outcome.

  Attributes:
    WRAPPERS: Pairs of a shipped file's path in the plugin and its file name under the consumer's `cli/` directory.
    TARGET_REL: Consumer directory the copies land in, relative to the repository root.
    GITIGNORE_NAME: File name of the ignore file at the repository root.
    IGNORE_LINE: Line install appends to the ignore file.
    IGNORE_SPELLINGS: Every spelling of the line that already ignores the installed modules, a linked directory
      included.
    IGNORE_DIR_ONLY: Every spelling that ignores the installed modules as a directory only.
    DIR_ONLY_SLASH: Pattern of the trailing slash that makes a line directory-only, with what follows it.
    DIR_ONLY_KEPT: Replacement that drops the slash `DIR_ONLY_SLASH` matched and keeps what follows it.
    IGNORE_ENSURED: Receipt word for an ignore line that was appended, or rewritten from a directory-only one.
    IGNORE_PRESENT: Receipt word for an ignore file that already ignored the installed modules.
    target_dir: Directory receiving the wrapper scripts, the plugin locator and the base configs.
    gitignore: The consumer's `.gitignore` file.
  """

  WRAPPERS = (
    ( "templates/cfg-wrapper.sh", "cfg-js" ),
    ( "templates/chk-wrapper.sh", "chk-js" ),
    ( "templates/tst-wrapper.sh", "tst-js" ),
    ( "templates/prf-wrapper.sh", "prf-js" ),
    ( "bin/js_locator.py", "cortex/lazy_js_locator.py" ),
    ( "templates/eslint-base.config.mjs", "eslint/lazy-js-base.mjs" ),
    ( "templates/tsconfig-base.json", "tsconfig/lazy-js-base.json" ),
  )

  # The consumer directory the copies land in, and the ignore file at the repository root
  TARGET_REL = "cli"
  GITIGNORE_NAME = ".gitignore"

  # The line install appends, and every spelling of it that already ignores the installed modules. The line has
  # no trailing slash: a pattern that ends in one names directories only, and the installed modules of a job
  # worktree arrive as a symbolic link, which git would then report as untracked
  IGNORE_LINE = "node_modules"
  IGNORE_SPELLINGS = ( "node_modules", "/node_modules" )

  # The spellings an earlier install wrote or a consumer chose that ignore a directory only, and the trailing slash
  # that makes them so, with the white space and the line ending after it
  IGNORE_DIR_ONLY = ( "node_modules/", "/node_modules/" )
  DIR_ONLY_SLASH = re.compile(r"/(\s*)\Z")
  DIR_ONLY_KEPT = r"\1"

  # The two outcomes of the ignore line besides a failed write
  IGNORE_ENSURED = "ensured"
  IGNORE_PRESENT = "already-present"


  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the phase to the consumer repository and name its `cli/` directory and ignore file.

    Args:
      consumer_dir: Root directory of the consumer repository being installed into.
    """
    # the base keeps the consumer repository
    super().__init__(consumer_dir = consumer_dir)

    # where the copies go, and the ignore file that must list the installed modules
    self.target_dir: Path = consumer_dir / self.TARGET_REL
    self.gitignore: Path = consumer_dir / self.GITIGNORE_NAME


  def run(self) -> int:
    """
    Deploy the shipped wrapper files into the consumer's `cli/` directory and ensure the installed modules are
    ignored.

    Guarantees:
      - Leaves a `.gitignore` that already ignores `node_modules` without a trailing slash byte-for-byte
        untouched.
      - Writes each shipped file only when it is absent or differs from its shipped source; a copy already
        byte-identical to its source is never rewritten.
      - Prints one JSON receipt with the keys `phase` (`phase2`), `wrappers` and `gitignore`: `wrappers` maps
        each target file name to `installed`, `unchanged`, `refreshed` or `failed`, and `gitignore` is
        `ensured`, `already-present` or `failed`.
      - Reports a file as installed or refreshed only after its target has been read back and found to hold
        the shipped bytes; a write that does not verify is reported as failed and the run returns 1.

    Returns:
      0 when every write verified, 1 when at least one write failed verification.
    """

    # Contract:
    # Each shipped file is written only when it is absent or its bytes differ from the
    # shipped source; a copy byte-identical to its source is never rewritten, so a re-run
    # over current copies touches nothing in the consumer's tracked `cli/` directory.

    # Contract:
    # The single printed JSON receipt has the keys `phase` (`phase2`), `wrappers` and
    # `gitignore`. `wrappers` maps each target file name to `installed` when the file was
    # absent, `refreshed` when its bytes differed, `unchanged`, or `failed` when the written
    # copy does not hold the shipped bytes; `gitignore` is `ensured`, `already-present` or
    # `failed`. Callers parse this structure.

    # Contract:
    # A file is reported as installed or refreshed only after its target has been read back and
    # found to hold the shipped bytes; a write that does not verify is reported as failed, and
    # the run then returns 1.

    # The shipped files are path-agnostic: deployed verbatim, they resolve the active plugin install at exec
    # time through the deployed locator, so no path is substituted here. Bytes, not text, so no host turns
    # LF into CRLF: bash rejects a CRLF script.
    receipt = {
      target_name: self._mirror(PLUGIN_ROOT / source_rel, self.target_dir / target_name)
      for source_rel, target_name in self.WRAPPERS
    }

    # one JSON receipt covers every copy and the ignore line
    gitignore = self._ensure_modules_gitignored()
    print(json.dumps({ "phase": "phase2", "wrappers": receipt, "gitignore": gitignore }, indent = 2))

    # an unverified write must not read as a successful deploy, so it decides the exit code
    return 1 if State.FAILED in ( *receipt.values(), gitignore ) else 0


  def _ensure_modules_gitignored(self) -> str:
    """
    Make the consumer's `.gitignore` ignore `node_modules`, a symbolic link of that name included.

    Notes:
      - Appends `node_modules` when no line ignores the modules.
      - A line that ignores them as a directory only (`node_modules/`, `/node_modules/`) loses its trailing slash
        where it stands; every other byte of the file stays as it was.

    Returns:
      `ensured` when the line was appended or a directory-only line was rewritten, `already-present` when the
      file already ignored the installed modules without a trailing slash, `failed` when the file could not be
      read or the write did not land.
    """

    # Domain(install.reconciliation):
    # # Gitignore line reconciliation
    # Once a line that ignores the installed modules whatever their kind is present anywhere in the consumer's
    # ignore file, install leaves that file byte-for-byte untouched — presence is an exact trimmed-line match, not
    # a content search, so a broader pattern that happens to also ignore the same path still triggers a fresh
    # append. When the line is genuinely absent, it is appended after a trailing newline is guaranteed on any
    # prior content, never inserted elsewhere. One older spelling is repaired instead of kept: a line that ignores
    # the modules as a directory only does not cover modules that arrive as a link, as they do in an isolated
    # working copy of a job, so that line loses its trailing slash where it stands and nothing else in the file
    # changes. No second line is ever added beside one that names the modules.

    # guard: an ignore file that cannot be read as text is never written to; the line endings are kept as they are
    try:
      existing = self.gitignore.read_bytes().decode(ENCODING) if self.gitignore.exists() else ""
    except (OSError, UnicodeDecodeError):
      return State.FAILED
    lines = existing.splitlines(keepends = True)

    # an ignore file that already lists the modules without a trailing slash stays byte-for-byte
    if any(line.strip() in self.IGNORE_SPELLINGS for line in lines):
      return self.IGNORE_PRESENT

    # a directory-only line is repaired in place, the first one when there are several
    dir_only = next(( index for index, line in enumerate(lines) if line.strip() in self.IGNORE_DIR_ONLY ), None)
    if dir_only is not None:
      lines[dir_only] = self.DIR_ONLY_SLASH.sub(self.DIR_ONLY_KEPT, lines[dir_only], count = 1)
      landed = self._write_verified(self.gitignore, "".join(lines).encode(ENCODING))
      return self.IGNORE_ENSURED if landed else State.FAILED

    # append the line after a guaranteed trailing newline
    prefix = existing if existing == "" or existing.endswith(LF) else existing + LF
    landed = self._write_verified(self.gitignore, ( prefix + self.IGNORE_LINE + LF ).encode(ENCODING))
    return self.IGNORE_ENSURED if landed else State.FAILED


# ----------------------------------------------------------------------------------------
class HomeWrappersPhase(BaseInstallPhase):
  """
  Install phase that deploys the plugin's command wrappers into the invoking user's `$HOME/.local/bin`.

  The wrappers find the repository's own `cli/` wrapper from the caller's directory, and they are the only files
  this plugin marks executable.

  Guarantees:
    - Reasserts the executable bit on every wrapper every run, even when its content
      is already current.

  Attributes:
    TEMPLATES: Pairs of a shipped wrapper's file name under the plugin's templates and its installed command name.
    TARGET_REL: Directory of the user's own commands, relative to the home directory.
    target_dir: Directory receiving the wrappers.
  """

  TEMPLATES = (
    ( "cfg-home-wrapper.sh", "cfg-js" ),
    ( "chk-home-wrapper.sh", "chk-js" ),
    ( "tst-home-wrapper.sh", "tst-js" ),
    ( "prf-home-wrapper.sh", "prf-js" ),
  )

  # The directory of the user's own commands, relative to the home directory
  TARGET_REL = ".local/bin"


  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the phase and name the directory of the invoking user's own commands.

    Args:
      consumer_dir: Root directory of the consumer repository; the wrappers land outside it.
    """
    # the base keeps the consumer repository
    super().__init__(consumer_dir = consumer_dir)

    # `HOME` outranks the platform home directory, so the wrappers land in the `~/.local/bin` the invoking shell
    # resolves (Git Bash on Windows sets `HOME` apart from the user profile)
    self.target_dir: Path = Path(os.environ.get("HOME") or Path.home()) / self.TARGET_REL


  def run(self) -> int:
    """
    Deploy every wrapper and mark each one executable.

    Guarantees:
      - The executable bit is reasserted on every wrapper every run, even when its content is already current,
        so a git client that stripped it is corrected without a content change.

    Notes:
      - Prints one JSON receipt mapping each wrapper to `installed`, `unchanged`, `refreshed` or `failed`.

    Returns:
      0 when every wrapper is in place and executable, 1 when a write or the mode change failed.
    """
    receipt: dict[str, State] = {}
    for template, name in self.TEMPLATES:
      # the shipped wrapper is reconciled with its copy
      target = self.target_dir / name
      state = self._mirror(PLUGIN_ROOT / TEMPLATES_REL / template, target)

      # Contract:
      # The executable bit is reasserted on every wrapper every run, even when its
      # content is already current, so a git client that stripped it is corrected without
      # requiring a content change.

      # a copy that is in place is made executable; one whose mode cannot be changed is not a usable command
      if state != State.FAILED:
        try:
          target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except OSError:
          state = State.FAILED
      receipt[name] = state

    # one receipt, and a failure anywhere fails the phase
    print(json.dumps({ "phase": "phase2b", "wrappers": receipt }, indent = 2))
    return 1 if State.FAILED in receipt.values() else 0


# ----------------------------------------------------------------------------------------
class JsonObjectSpan:
  """
  Where one object of a JSON text sits, as the offsets an insertion needs.

  Attributes:
    start: Offset of the object's opening brace.
    end: Offset of the object's closing brace.
    first_key: Offset of the first member's key, or None for an empty object.
    last_end: Offset just past the last member's value, or None for an empty object.
    members: Offset of each member's value, by key.
  """

  def __init__(self, *, start: int, end: int, first_key: int | None, last_end: int | None,
               members: dict[str, int]) -> None:
    """
    Record the offsets of one object.

    Args:
      start: Offset of the object's opening brace.
      end: Offset of the object's closing brace.
      first_key: Offset of the first member's key, or None for an empty object.
      last_end: Offset just past the last member's value, or None for an empty object.
      members: Offset of each member's value, by key.
    """
    self.start: int = start
    self.end: int = end
    self.first_key: int | None = first_key
    self.last_end: int | None = last_end
    self.members: dict[str, int] = members


# ----------------------------------------------------------------------------------------
class JsonTextEditor:
  """
  Editor that adds members to the objects of a JSON text and leaves every other byte as it is.

  Responsibilities:
    - Insert one new member into the object a key path names, in the layout the text already uses.

  Guarantees:
    - No character outside the inserted member, and the one separator in front of it, is changed, added or
      removed: key order, indentation, line endings and the trailing newline of the text survive.

  Attributes:
    DEFAULT_UNIT: Indentation level used when the text shows none of its own.
    CRLF: Windows line ending.
    WHITESPACE: Characters JSON allows between tokens.
    OPEN: Character that opens an object.
    CLOSE: Character that closes an object.
    COMMA: Character that separates members.
    text: The JSON text, as edited so far.
    newline: Line ending the text uses.
    unit: One level of indentation the text uses.
  """

  DEFAULT_UNIT = "  "
  CRLF = "\r\n"
  WHITESPACE = " \t\r\n"
  OPEN, CLOSE, COMMA = "{", "}", ","


  def __init__(self, text: str) -> None:
    """
    Prepare the editor over a JSON text whose top level is an object.

    Args:
      text: Valid JSON text with an object at the top level.
    """
    # the text every insertion edits
    self.text: str = text

    # the layout the text already uses decides the layout of what is inserted
    self.newline: str = self.CRLF if self.CRLF in text else LF
    self.unit: str = self._read_indent(self._scan(self._skip_space(0))) or self.DEFAULT_UNIT


  def insert(self, path: tuple[str, ...], key: str, value: JsonValue) -> None:
    """
    Add one member to the object a key path names, after its last member.

    Guarantees:
      - Only the new member and the one separator in front of it are written into the text; every other
        character — key order, indentation, line endings, the trailing newline — stays exactly as it was.

    Notes:
      - Updates `text` in place.

    Args:
      path: Keys leading from the top-level object to the object that gains the member; empty for the top level.
      key: Key of the new member, which the object must not carry yet.
      value: Value of the new member.

    Raises:
      KeyError: The path names a key that does not exist.
      ValueError: The path leads to a value that is not an object.
    """

    # Contract:
    # Only the new member and the one separator in front of it are written into the text; every other
    # character — key order, indentation, line endings, the trailing newline — stays exactly as it was.

    # walk the path down to the object that gains the member
    span = self._scan(self._skip_space(0))
    for step in path:
      span = self._scan(span.members[step])
    label = json.dumps(key, ensure_ascii = False) + ": "

    # an object laid out one member per line gains the member on a line of its own
    indent = self._read_indent(span)
    if indent is not None and span.last_end is not None:
      addition = self.COMMA + self.newline + indent + label + self._render(value, indent)
      self.text = self.text[:span.last_end] + addition + self.text[span.last_end:]
      return

    # an object written on one line gains the member on that line
    if span.last_end is not None:
      addition = self.COMMA + " " + label + json.dumps(value, ensure_ascii = False)
      self.text = self.text[:span.last_end] + addition + self.text[span.last_end:]
      return

    # an empty object of a one-line text stays on its line
    if LF not in self.text.strip():
      body = label + json.dumps(value, ensure_ascii = False)
      self.text = self.text[:span.start + 1] + body + self.text[span.end:]
      return

    # an empty object of a multi-line text opens up, its member one level deeper than its own line
    outer = self._read_line_indent(span.start)
    inner = outer + self.unit
    body = self.newline + inner + label + self._render(value, inner) + self.newline + outer
    self.text = self.text[:span.start + 1] + body + self.text[span.end:]


  def locate(self, path: tuple[str, ...]) -> tuple[int, int]:
    """
    Find where the value a key path names sits in the text.

    Args:
      path: Keys leading from the top-level object to the value; at least one.

    Returns:
      Offset of the value's first character and the offset just past its last one.

    Raises:
      KeyError: The path names a key that does not exist.
      ValueError: The path leads through a value that is not an object.
    """
    # each step enters the object the previous one ended at
    start = self._skip_space(0)
    for step in path:
      start = self._scan(start).members[step]
    return start, json.JSONDecoder().raw_decode(self.text, start)[1]


  def _render(self, value: JsonValue, indent: str) -> str:
    """
    Write a value as JSON text whose continuation lines sit at the given indentation.

    Args:
      value: The value to write.
      indent: Indentation of the line the value starts on.

    Returns:
      The value's text, in the text's own indentation unit and line ending.
    """
    lines = json.dumps(value, indent = self.unit, ensure_ascii = False).split(LF)
    return ( self.newline + indent ).join(lines)


  def _read_indent(self, span: JsonObjectSpan) -> str | None:
    """
    Read the indentation of an object's members when its first member starts a line of its own.

    Args:
      span: The object.

    Returns:
      The whitespace in front of the first member's key, or None when the object is empty or its first member
      shares the line of the opening brace.
    """
    # guard: an empty object has no member to read the layout from
    if span.first_key is None:
      return None

    # the first member starts its own line when only whitespace with a line break separates it from the brace
    gap = self.text[span.start + 1:span.first_key]
    return gap.rsplit(LF, 1)[1] if LF in gap else None


  def _read_line_indent(self, offset: int) -> str:
    """
    Read the indentation of the line an offset sits on.

    Args:
      offset: Offset inside the text.

    Returns:
      The leading whitespace of that line.
    """
    line = self.text[self.text.rfind(LF, 0, offset) + 1:offset]
    return line[:len(line) - len(line.lstrip(self.WHITESPACE))]


  def _skip_space(self, offset: int) -> int:
    """
    Find the first offset at or after the given one that holds no whitespace.

    Args:
      offset: Offset to start from.

    Returns:
      Offset of the next character that is not whitespace.
    """
    while self.text[offset] in self.WHITESPACE:
      offset += 1
    return offset


  def _scan(self, start: int) -> JsonObjectSpan:
    """
    Measure the object that starts at an offset.

    Args:
      start: Offset of a value in the text.

    Returns:
      The offsets of the object's braces and members.

    Raises:
      ValueError: The value at the offset is not an object.
    """
    # guard: only an object has members to add to
    if self.text[start] != self.OPEN:
      raise ValueError(f"expected an object at offset {start}")

    # walk the members: a key, a colon, a value, an optional comma
    decoder = json.JSONDecoder()
    members: dict[str, int] = {}
    first_key: int | None = None
    last_end: int | None = None
    offset = self._skip_space(start + 1)
    while self.text[offset] != self.CLOSE:
      # the key is a string, whose end the decoder finds
      key, key_end = decoder.raw_decode(self.text, offset)
      first_key = offset if first_key is None else first_key

      # the value follows the colon, and the decoder finds its end too
      value_start = self._skip_space(self._skip_space(key_end) + 1)
      members[key] = value_start
      last_end = decoder.raw_decode(self.text, value_start)[1]

      # a comma leads to the next member, anything else is the closing brace
      offset = self._skip_space(last_end)
      if self.text[offset] == self.COMMA:
        offset = self._skip_space(offset + 1)
    return JsonObjectSpan(start = start, end = offset, first_key = first_key, last_end = last_end, members = members)


# ----------------------------------------------------------------------------------------
class Phase3Package(BaseInstallPhase):
  """
  Install phase that bootstraps the consumer's `package.json` with the checker tools and the plugin's settings,
  and creates the project's own ESLint and TypeScript config files.

  Creates `package.json` when the consumer has none; an existing one only gains what it lacks.

  Guarantees:
    - Never changes a value the consumer has already set; a tool pinned at another version is reported, not
      replaced.
    - Never changes a byte of an existing `package.json` outside the members it inserts.
    - Never writes an edit of an existing `package.json` that does not read back as the intended content; the
      file stays as it was and the receipt names the hand edit.
    - Never touches an `eslint.config.mjs` or `tsconfig.json` the consumer already has.
    - Idempotent: re-running leaves every file byte-identical once nothing is missing.

  Attributes:
    TEMPLATE_REL: Shipped defaults file, relative to the plugin root.
    R_PACKAGE: Receipt key of the outcome for the file as a whole.
    R_FILES: Receipt key of the outcomes of the project's config files.
    R_MANUAL: Receipt key of the notes naming the edits left to the operator.
    PCH_KEY: Key of the optional inspections settings object.
    PCH_ENV: Environment flag that asks for the optional inspections settings.
    K_NAME: `package.json` key of the package name.
    K_PRIVATE: `package.json` key that marks the package private.
    K_TYPE: `package.json` key of the module type.
    K_ENGINES: `package.json` key of the runtime requirements.
    K_NODE: Key of the Node requirement inside `engines`.
    K_DEPS: `package.json` key of the runtime dependencies.
    K_DEV_DEPS: `package.json` key of the development dependencies.
    K_SETTINGS: `package.json` key of the plugin's settings object.
    K_JSCF: Key of the format checker's settings inside the plugin's settings object.
    CONFIG_FILES: Names of the project's own config files, each with the name of the shipped template it is
      created from.
    NAME_INVALID: Pattern of the characters an npm package name does not accept.
    NAME_LEAD: Characters an npm package name never starts with.
    NAME_MAX: Longest npm package name, in characters.
    NAME_FALLBACK: Package name used when nothing valid is left of a directory name.
    NEW_INDENT: Indentation, in spaces, of a `package.json` this phase creates.
    target: Path to the consumer's `package.json` file.
    template: Path to the plugin's file of shipped defaults.
    manual_edits: Notes naming each skipped edit the operator must make by hand.
  """

  # The shipped defaults, relative to the plugin root
  TEMPLATE_REL = "templates/package-defaults.json"

  # The receipt keys this phase reads back while it builds the receipt
  R_PACKAGE, R_FILES, R_MANUAL = "package", "files", "manual_edits"

  # The optional settings object and the environment flag that asks for it
  PCH_KEY, PCH_ENV = "pch", "LAZY_JS_ENABLE_PCH"

  # The `package.json` keys this phase reads or writes
  K_NAME, K_PRIVATE, K_TYPE, K_ENGINES, K_NODE = "name", "private", "type", "engines", "node"
  K_DEPS, K_DEV_DEPS, K_SETTINGS, K_JSCF = "dependencies", "devDependencies", "lazy-js", "jscf"

  # The project's own config files, each created when absent from the shipped template named beside it; a
  # template never carries the name of the file it becomes, so no tool takes it for the config of the plugin tree
  CONFIG_FILES = { "eslint.config.mjs": "eslint-project.mjs.template", "tsconfig.json": "tsconfig-project.json" }

  # An npm package name: lowercase, URL-safe, at most 214 characters, never led by a dot or an underscore
  NAME_INVALID = re.compile(r"[^a-z0-9._~-]+")
  NAME_LEAD = "._-"
  NAME_MAX = 214
  NAME_FALLBACK = "project"

  # The indentation of a `package.json` this phase creates
  NEW_INDENT = 2


  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the phase to the consumer repository and name its project file and the shipped defaults.

    Args:
      consumer_dir: Root directory of the consumer repository being installed into.
    """
    # the base keeps the consumer repository
    super().__init__(consumer_dir = consumer_dir)

    # the consumer's project file, the shipped defaults, and the edits left to the operator
    self.target: Path = consumer_dir / PACKAGE_NAME
    self.template: Path = PLUGIN_ROOT / self.TEMPLATE_REL
    self.manual_edits: list[str] = []


  def run(self) -> int:
    """
    Create or complete the consumer's `package.json` and create its missing config files.

    Guarantees:
      - Every run prints exactly one JSON receipt to stdout, whether anything was written or not.
      - The receipt carries `phase` set to `phase3`, the outcome of the file as a whole and of each item the phase
        handles, the module type the file declares or null, and `manual_edits`, one note per edit left to the
        operator.
      - A value the consumer's `package.json` already carries is never changed: only members an object lacks are
        added, after its last member.
      - A checker tool the project already declares keeps the version the consumer wrote; a version other than the
        shipped one is reported as `kept-local` with both versions.
      - Re-running leaves `package.json` byte-identical once nothing is missing.
      - An edit that does not parse back to exactly the intended content is never written: the file stays as it
        was and the receipt names the hand edit.
      - An existing `eslint.config.mjs` or `tsconfig.json` is never compared or written, whatever it holds.

    Notes:
      - A `package.json` that is not valid JSON, or whose top level is not an object, is never written and no
        config file is created: every item is `manual-edit` or `skipped`, with one note naming the cause.

    Returns:
      0 when no write failed, 1 when a write did not land; an edit left to the operator does not fail the phase.
    """

    # Contract:
    # Every run ends by printing exactly one JSON receipt to stdout. The receipt carries `phase` set to
    # `phase3`; `package`; `devDependencies`; `kept_local`; `engines`; `settings`; `files`; `type`; and
    # `manual_edits`, a list of notes, one per edit left to the operator, empty when none is owed. The install
    # skill parses it to pick its outcome and relays each note as written.

    # Contract:
    # A value the consumer's `package.json` already carries is never changed: only members an object lacks are
    # added, after its last member. A checker tool the project already declares — among its development
    # dependencies or its runtime dependencies — keeps the version the consumer wrote; a version other than the
    # shipped one is reported as `kept-local` with both versions.

    # Contract:
    # Re-running this phase leaves `package.json` byte-identical once nothing is missing, and an edit whose
    # result does not parse back to exactly the intended content is never written: the file stays as it was
    # and the receipt names the hand edit.

    # Contract:
    # An `eslint.config.mjs` or `tsconfig.json` the consumer already has is never compared or written,
    # whatever it holds.

    # Domain(install.reconciliation):
    # # Project-file completion
    # The project file belongs to the consumer. When there is none, install writes a complete one. When there
    # is one, install only adds what is missing — a checker tool the development dependencies do not list, the
    # runtime requirement when none is stated, a setting the plugin's settings do not carry — and never
    # replaces a value that is there. A checker tool the consumer pinned at another version stays at that
    # version and is reported with both versions, so the operator decides. Whatever the consumer wrote, at any
    # depth, outranks the shipped default, and where an addition cannot be made without guessing at the
    # consumer's layout nothing is written and the operator is told which edit to make by hand.

    # the shipped defaults, with the optional inspections settings only when the install skill asks for them
    defaults: dict[str, JsonValue] = json.loads(self.template.read_text(encoding = ENCODING))
    settings = defaults[self.K_SETTINGS]
    if isinstance(settings, dict) and not os.environ.get(self.PCH_ENV):
      settings.pop(self.PCH_KEY, None)

    # a consumer without a project file gets a complete one, any other gains what it lacks
    receipt = self._merge(defaults) if self.target.exists() else self._create(defaults)

    # the project's own config files are created only when the project file is in order
    blocked = receipt[self.R_PACKAGE] in ( State.MANUAL_EDIT, State.FAILED )
    receipt[self.R_FILES] = {
      name: State.SKIPPED if blocked else self._create_config(name) for name in self.CONFIG_FILES
    }
    receipt[self.R_MANUAL] = self.manual_edits
    print(json.dumps({ "phase": "phase3", **receipt }, indent = 2))

    # a write that did not land decides the exit code; an edit left to the operator does not
    failed = receipt[self.R_PACKAGE] == State.FAILED or State.FAILED in receipt[self.R_FILES].values()
    return 1 if failed else 0


  def _create_config(self, name: str) -> State:
    """
    Create one of the project's own config files from its shipped template when the project has none.

    Args:
      name: File name of the config file in the project root.

    Returns:
      `installed` when the file was created, `unchanged` when the project already has one, `failed` when the
      write did not land.
    """

    # the consumer's own file is authoritative and stays as it is
    if ( self.consumer_dir / name ).exists():
      return State.UNCHANGED
    return self._mirror(PLUGIN_ROOT / TEMPLATES_REL / self.CONFIG_FILES[name], self.consumer_dir / name)


  def _create(self, defaults: dict[str, JsonValue]) -> dict:
    """
    Write a complete `package.json` for a consumer that has none.

    Args:
      defaults: The shipped defaults.

    Returns:
      The receipt sections for a created file.
    """
    # the project is named after its directory; everything else is the shipped default
    data: dict[str, JsonValue] = { self.K_NAME: self.build_package_name(self.consumer_dir.name), **defaults }
    body = json.dumps(data, indent = self.NEW_INDENT, ensure_ascii = False) + LF
    state = State.INSTALLED if self._write_verified(self.target, body.encode(ENCODING)) else State.FAILED

    # every item shares the outcome of the one write
    tools = defaults[self.K_DEV_DEPS]
    settings = defaults[self.K_SETTINGS]
    return {
      self.R_PACKAGE: state,
      "devDependencies": dict.fromkeys(tools if isinstance(tools, dict) else {}, state),
      "kept_local": {},
      "engines": state,
      "settings": dict.fromkeys(settings if isinstance(settings, dict) else {}, state),
      "type": defaults.get(self.K_TYPE),
    }


  @classmethod
  def build_package_name(cls, directory_name: str) -> str:
    """
    Turn a directory name into a valid npm package name.

    Args:
      directory_name: Name of the project's directory.

    Returns:
      The name in lowercase with every run of characters npm does not accept replaced by a hyphen, without a
      leading dot, underscore or hyphen, cut to npm's length limit; `project` when nothing is left.
    """
    name = cls.NAME_INVALID.sub("-", directory_name.lower()).lstrip(cls.NAME_LEAD)[:cls.NAME_MAX].rstrip("-")
    return name or cls.NAME_FALLBACK


  def _merge(self, defaults: dict[str, JsonValue]) -> dict:
    """
    Add what an existing `package.json` lacks, never changing a value it carries.

    Notes:
      - Writes the file only when something was added; a file that cannot be read as a JSON object, or an edit
        that cannot be made in place, adds a note to `manual_edits` instead.

    Args:
      defaults: The shipped defaults.

    Returns:
      The receipt sections for an existing file.
    """
    tools = defaults[self.K_DEV_DEPS]
    settings = defaults[self.K_SETTINGS]

    # guard: a file that is not UTF-8 JSON with an object at the top leaves nothing to merge into
    try:
      original = self.target.read_bytes().decode(ENCODING)
      data = json.loads(original)
      if not isinstance(data, dict):
        raise ValueError("the top level is not an object")
    except (OSError, ValueError) as error:
      self.manual_edits.append(f"{PACKAGE_NAME} cannot be read as a JSON object ({error}) — fix it, then re-run")
      return {
        self.R_PACKAGE: State.MANUAL_EDIT,
        "devDependencies": dict.fromkeys(tools if isinstance(tools, dict) else {}, State.MANUAL_EDIT),
        "kept_local": {},
        "engines": State.MANUAL_EDIT,
        "settings": dict.fromkeys(settings if isinstance(settings, dict) else {}, State.MANUAL_EDIT),
        "type": None,
      }

    # every addition is made in the text and mirrored in the parsed data the result must equal
    editor = JsonTextEditor(original)
    expected = copy.deepcopy(data)
    kept_local: dict[str, dict[str, JsonValue]] = {}
    receipt: dict = {
      self.R_PACKAGE: State.UNCHANGED,
      "devDependencies": self._merge_tools(editor, expected, tools if isinstance(tools, dict) else {}, kept_local),
      "kept_local": kept_local,
      "engines": self._merge_object(editor, expected, (), self.K_ENGINES, defaults[self.K_ENGINES])[self.K_NODE],
      "settings": self._merge_settings(editor, expected, settings if isinstance(settings, dict) else {}),
      "type": data.get(self.K_TYPE),
    }

    # nothing was missing, so the file is not written at all
    if editor.text == original:
      return receipt

    # guard: an edit that does not read back as the intended content is dropped whole
    try:
      sound = json.loads(editor.text) == expected
    except ValueError:
      sound = False
    if not sound:
      self.manual_edits.append(f"{PACKAGE_NAME} could not be edited in place — add the missing entries by hand")
      receipt[self.R_PACKAGE] = State.MANUAL_EDIT
      return receipt

    # the edited text replaces the file in one step
    landed = self._write_verified(self.target, editor.text.encode(ENCODING))
    receipt[self.R_PACKAGE] = State.EXTENDED if landed else State.FAILED
    return receipt


  def _merge_tools(self, editor: JsonTextEditor, expected: dict[str, JsonValue], tools: dict[str, JsonValue],
                   kept_local: dict[str, dict[str, JsonValue]]) -> dict[str, State]:
    """
    Add each checker tool the project does not declare to its development dependencies.

    Args:
      editor: Editor over the file's text.
      expected: Parsed content the edited text must equal, updated with every addition.
      tools: The shipped tools, each with its pinned version.
      kept_local: Receipt section that gains one entry per tool the consumer pinned at another version.

    Returns:
      The outcome per tool.
    """

    # what the project declares already, development dependencies first
    declared: dict[str, JsonValue] = {}
    for field in ( self.K_DEPS, self.K_DEV_DEPS ):
      section = expected.get(field)
      if isinstance(section, dict):
        declared.update(section)

    # a declared tool is judged by its version, an undeclared one is to be added
    states: dict[str, State] = {}
    missing: dict[str, JsonValue] = {}
    for name, version in tools.items():
      if name not in declared:
        missing[name] = version
      elif declared[name] == version:
        states[name] = State.UNCHANGED
      else:
        states[name] = State.KEPT_LOCAL
        kept_local[name] = { "local": declared[name], "shipped": version }

    # the missing tools join the development dependencies, each with the outcome of that addition
    added = self._merge_object(editor, expected, (), self.K_DEV_DEPS, missing)
    return { name: states.get(name, added.get(name, State.UNCHANGED)) for name in tools }


  def _merge_settings(self, editor: JsonTextEditor, expected: dict[str, JsonValue],
                      settings: dict[str, JsonValue]) -> dict[str, State]:
    """
    Add each key the plugin's settings object lacks, and each key its `jscf` object lacks.

    Args:
      editor: Editor over the file's text.
      expected: Parsed content the edited text must equal, updated with every addition.
      settings: The shipped settings.

    Returns:
      The outcome per shipped settings key.
    """
    # the settings object gains its missing keys, the format checker's settings among them when absent
    present = expected.get(self.K_SETTINGS)
    had_jscf = isinstance(present, dict) and self.K_JSCF in present
    states = self._merge_object(editor, expected, (), self.K_SETTINGS, settings)

    # guard: format-checker settings that were just added whole, or could not be reached, are complete as reported
    jscf = settings.get(self.K_JSCF)
    if not had_jscf or not isinstance(jscf, dict):
      return states

    # format-checker settings the consumer already has gain only the keys they lack
    inner = self._merge_object(editor, expected, ( self.K_SETTINGS, ), self.K_JSCF, jscf)
    if State.MANUAL_EDIT in inner.values():
      states[self.K_JSCF] = State.MANUAL_EDIT
    elif State.INSTALLED in inner.values():
      states[self.K_JSCF] = State.EXTENDED
    return states


  def _merge_object(self, editor: JsonTextEditor, expected: dict[str, JsonValue], path: tuple[str, ...], key: str,
                    wanted: JsonValue) -> dict[str, State]:
    """
    Add an object to its parent when absent, or the members it lacks when present.

    Notes:
      - A present value that is not an object is left alone and a note naming the keys to add by hand joins
        `manual_edits`.

    Args:
      editor: Editor over the file's text.
      expected: Parsed content the edited text must equal, updated with every addition.
      path: Keys leading from the top level to the parent object.
      key: Key of the object inside its parent.
      wanted: The members the object must carry, each with its shipped value.

    Returns:
      The outcome per wanted member: `installed` when it was added, `unchanged` when the consumer already
      carries it, `manual-edit` when it could not be added.
    """

    # guard: nothing is wanted, so nothing is added and nothing is reported
    if not isinstance(wanted, dict) or not wanted:
      return {}

    # the parent the object lives in, in the parsed data
    parent: JsonValue = expected
    for step in path:
      parent = parent[step] if isinstance(parent, dict) else None

    # guard: a parent that is not an object cannot be reached
    if not isinstance(parent, dict):
      return dict.fromkeys(wanted, State.MANUAL_EDIT)

    # an absent object is added whole
    if key not in parent:
      editor.insert(path, key, wanted)
      parent[key] = copy.deepcopy(wanted)
      return dict.fromkeys(wanted, State.INSTALLED)

    # guard: a value of another shape leaves nowhere to add the members
    current = parent[key]
    if not isinstance(current, dict):
      where = ".".join(( *path, key ))
      self.manual_edits.append(
        f"`{where}` in {PACKAGE_NAME} is not an object — add {', '.join(map(json.dumps, wanted))} by hand")
      return dict.fromkeys(wanted, State.MANUAL_EDIT)

    # a present object gains only the members it lacks
    states: dict[str, State] = {}
    for name, value in wanted.items():
      states[name] = State.UNCHANGED
      if name not in current:
        editor.insert(( *path, key ), name, value)
        current[name] = copy.deepcopy(value)
        states[name] = State.INSTALLED
    return states


# ----------------------------------------------------------------------------------------
class Phase4Pch(BaseInstallPhase):
  """
  Install phase that probes for the JetBrains `inspect.sh` launcher and reports its availability.

  Guarantees:
    - The probe is the one the inspection run itself uses, so the phase reports ready exactly when
      `chk-js pch` would find its launcher on this host.

  Attributes:
    READY: Status line printed when a launcher is found, with a slot for its path.
    MISSING: Warning printed when no launcher is found.
  """

  READY = "pch-ready: inspect.sh found at {inspect_sh}"
  MISSING = ("pch-missing-inspect-sh: chk-js pch needs a JetBrains IDE — install WebStorm or PyCharm, or set "
             "WEBSTORM_HOME / PYCHARM_HOME (warn only).")


  def run(self) -> int:
    """
    Check whether an IDE launcher the inspection run can use is on this host and print one status line.

    Guarantees:
      - Reports ready exactly when the inspection run's own engine finder locates a launcher; an `inspect.sh`
        that finder does not look at never makes the phase ready.

    Returns:
      0 always; absence of a launcher is a warning, not a failure.
    """

    # Contract:
    # The phase reports ready exactly when the inspection run's own engine finder locates a launcher, so the
    # install, the audit and `chk-js pch` MUST agree on one host; an `inspect.sh` that finder does not look
    # at never makes the phase ready.

    # the same finder the inspection run and the audit ask
    engine = js_pch.find_engine()
    print(self.MISSING if engine is None else self.READY.format(inspect_sh = engine.inspect_sh))
    return 0


# ----------------------------------------------------------------------------------------
class Phase5Overlay(BaseInstallPhase):
  """
  Install phase that creates per-topic guideline overlay stub files under the
  consumer's `docs/guidelines/js/` directory.

  Guarantees:
    - Never overwrites an overlay file the consumer has already created for a topic.

  Attributes:
    TOPICS: Guideline topics that each get an overlay stub.
    TARGET_REL: Consumer directory that receives the stub files, relative to the repository root.
    target_dir: Consumer's overlay directory that receives the stub files.
  """

  TOPICS = ( "coding", "documenting", "testing", "checking" )
  TARGET_REL = "docs/guidelines/js"


  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the phase to the consumer repository and name its overlay directory.

    Args:
      consumer_dir: Root directory of the consumer repository being installed into.
    """
    # the base keeps the consumer repository
    super().__init__(consumer_dir = consumer_dir)

    # where the overlay stubs go
    self.target_dir: Path = consumer_dir / self.TARGET_REL


  def run(self) -> int:
    """
    Write a stub overlay file for each topic that does not already exist.

    Guarantees:
      - An overlay file the consumer has already created for a topic is never overwritten, regardless of its
        contents.
      - Every run prints exactly one JSON receipt to stdout.
      - The receipt carries `phase` set to `phase5` and `overlays`, mapping each topic overlay filename to
        `installed` when this run wrote the stub, `unchanged` when the file already existed, or `failed` when
        the write did not land.

    Returns:
      0 when every missing stub was written, 1 when a write failed.
    """

    # Contract:
    # Every run ends by printing exactly one JSON receipt to stdout. The receipt carries `phase` set to
    # `phase5` and `overlays`, mapping the filename of each topic overlay the phase handles to
    # `installed` when this run wrote the stub, `unchanged` when the file already existed, or `failed` when
    # the write did not land. The install skill derives its outcome from it.

    # every topic gets a stub unless the consumer already has one, and its state goes into the receipt
    states: dict[str, State] = {}
    for topic in self.TOPICS:
      target = self.target_dir / f"{topic}_guidelines.md"

      # Contract:
      # An overlay file the consumer has already created for a topic is never overwritten
      # by this phase, regardless of its contents.

      # guard: never clobber a consumer-authored overlay
      if target.exists():
        states[target.name] = State.UNCHANGED
        continue
      landed = self._write_verified(target, self.build_stub_content(topic).encode(ENCODING))
      states[target.name] = State.INSTALLED if landed else State.FAILED

    # the receipt names every overlay's outcome, and a failed write fails the phase
    print(json.dumps({ "phase": "phase5", "overlays": states }, indent = 2))
    return 1 if State.FAILED in states.values() else 0


  @classmethod
  def build_stub_content(cls, topic: str) -> str:
    """
    Compose the overlay stub body for a guideline topic.

    Args:
      topic: The guideline topic the stub is for.

    Returns:
      The exact text install writes as the topic's overlay stub: a markdown header and orientation comments.
    """

    # the header names the topic, the comments point at the canon
    return (
      f"# Project additions to {topic} guidelines\n"
      "\n"
      f"<!-- This file is read by lazy-js.* agents/skills after the canon. -->\n"
      f"<!-- Canon lives at ${{CLAUDE_PLUGIN_ROOT}}/references/lazy-js.{topic}-guidelines.md. -->\n"
      "<!-- Add project-specific deltas below; on conflict they override the canon. -->\n"
    )


# ----------------------------------------------------------------------------------------
class BaseSettingsPhase(BaseInstallPhase, abc.ABC):
  """
  Base of the phases that record a value in the consumer's `lazy.settings.json`.

  Responsibilities:
    - Read the settings file, tolerating an absent or empty one.
    - Write the settings file whole and tell whether the write landed.

  Subclassing:
    - Implement `run` to record the phase's value in the settings file and return its exit code.
    - Read the settings through `_load_settings` and write them through `_write_settings`.

  Attributes:
    settings: Path to the consumer's `.claude/lazy.settings.json` file.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the phase to the consumer repository and name its settings file.

    Args:
      consumer_dir: Root directory of the consumer repository being installed into.
    """
    # the base keeps the consumer repository
    super().__init__(consumer_dir = consumer_dir)

    # the tracked settings file the phase records into
    self.settings: Path = consumer_dir / SETTINGS_REL


  def _load_settings(self) -> dict[str, JsonValue]:
    """
    Read the consumer's tracked settings file, tolerating an absent or empty file.

    Returns:
      The parsed settings mapping, or an empty mapping when the file is missing or blank.

    Raises:
      ValueError: The file is not valid JSON, or its top level is not an object.
      OSError: The file cannot be read.
    """
    # guard: absent settings file → empty mapping (first-write path)
    if not self.settings.exists():
      return {}
    data = json.loads(self.settings.read_text(encoding = ENCODING) or "{}")

    # guard: settings of another shape have no section to record into
    if not isinstance(data, dict):
      raise ValueError("the top level is not an object")
    return data


  def _write_settings(self, data: dict[str, JsonValue]) -> bool:
    """
    Persist `data` as the consumer's tracked settings file.

    Args:
      data: The full settings mapping to write.

    Returns:
      True when the file was read back and holds the written settings.
    """
    return self._write_verified(self.settings, ( json.dumps(data, indent = 2) + LF ).encode(ENCODING))


# ----------------------------------------------------------------------------------------
class Phase6EnvSource(BaseSettingsPhase):
  """
  Install phase that records `js.env_source` in the consumer's `lazy.settings.json`
  when the repo ships a recognised environment-bootstrap script.

  `js.env_source` names a shell script that `chk-js` / `tst-js` source before a checker runs, so a project that
  exports secret paths or provider credentials from its own wrapper keeps working under the plugin runners.

  Guarantees:
    - Never overwrites a `js.env_source` value already on record.
    - Auto-records a detected script only when exactly one candidate is found; multiple
      candidates are reported without being recorded.

  Notes:
    - The outcome is reported on stdout as a status word, followed by the recorded path or the candidate list
      when one applies; an explicit choice passed through `LAZY_JS_ENV_SOURCE` is recorded in place of
      detection.

  Attributes:
    CANDIDATES: Paths, relative to the repository root, of the scripts detection recognises.
    OVERRIDE_ENV: Environment variable that carries an explicit choice of script.
    SECTION: Settings section that holds the value.
    KEY: Key of the value inside its section.
    ALREADY_SET: Status word for a value already on record.
    NO_CANDIDATE: Status word for a repository with no recognised script.
    MULTIPLE: Head of the status word that lists several recognised scripts.
  """

  CANDIDATES = ( "cli/env", ".env.sh", "scripts/env.sh" )
  OVERRIDE_ENV = "LAZY_JS_ENV_SOURCE"
  SECTION, KEY = "js", "env_source"

  # The status words that carry no path of their own, and the head of the one that lists the candidates
  ALREADY_SET, NO_CANDIDATE, MULTIPLE = "env-source-already-set", "env-source-no-candidate", "env-source-multiple: "


  def run(self) -> int:
    """
    Record the environment-source script in the consumer's settings and print an outcome word.

    Guarantees:
      - Once `js.env_source` is recorded, a later install run never overwrites it.
      - `js.env_source` is auto-recorded only when detection finds exactly one candidate script; multiple
        candidates are reported and never auto-recorded.

    Returns:
      0 when the value was recorded or nothing had to be written; 1 when the settings file cannot be read or
      the write did not land.
    """

    # Contract:
    # Once `js.env_source` is recorded, a later install run never overwrites it,
    # however auto-detection would resolve today.

    # Domain(install.reconciliation):
    # # Environment-source detection precedence
    # A value already on record for this setting is treated as final and is never reconsidered
    # by a later install, however detection would resolve today. Only when nothing is recorded
    # yet does detection run at all, and even then an explicit choice always outranks whatever
    # auto-detection would have found. Auto-detection itself only ever commits a value when
    # exactly one recognised candidate exists; finding several is reported without picking one,
    # leaving the ambiguity for a human to resolve rather than silently guessing.

    # guard: settings that cannot be read are never written over
    try:
      data = self._load_settings()
    except (OSError, ValueError) as error:
      print(f"env-source-failed: {SETTINGS_REL} cannot be read ({error})")
      return 1

    # guard: a recorded value is authoritative — never overwrite it
    section = data.get(self.SECTION)
    if isinstance(section, dict) and self.KEY in section:
      print(self.ALREADY_SET)
      return 0

    # an explicit choice made by the operator outranks anything auto-detection would find
    found = [ candidate for candidate in self.CANDIDATES if ( self.consumer_dir / candidate ).is_file() ]
    chosen = os.environ.get(self.OVERRIDE_ENV) or ( found[0] if len(found) == 1 else "" )

    # guard: nothing to offer — leave settings untouched
    if not chosen and not found:
      print(self.NO_CANDIDATE)
      return 0

    # Contract:
    # `js.env_source` is auto-recorded only when detection finds exactly one candidate
    # script; multiple candidates are reported and never auto-recorded.

    # guard: several candidates and no choice — report the ambiguity without recording any of them
    if not chosen:
      print(self.MULTIPLE + ",".join(found))
      return 0

    # the chosen script joins the section, every other section carried through as it is
    data[self.SECTION] = { **( section if isinstance(section, dict) else {} ), self.KEY: chosen }
    if not self._write_settings(data):
      print(f"env-source-failed: {SETTINGS_REL} could not be written")
      return 1
    print(f"env-source-recorded: {chosen}")
    return 0


# ----------------------------------------------------------------------------------------
class Phase7Expert(BaseSettingsPhase):
  """
  Install phase that registers the code-reviewer agent as an expert in the consumer's
  `lazy.settings.json`.

  Guarantees:
    - Refreshing an existing expert entry touches only its install-managed fields (`agent`,
      `aspects`); every other field, including operator-set ones, is left untouched.
    - Registering or refreshing the entry never alters any other expert or top-level
      section of the settings file.

  Attributes:
    EXPERTS_SECTION: Settings section that holds the experts.
    EXPERT_KEY: Key of the reviewer's entry inside the experts section.
    EXPERT_ENTRY: Shipped form of the reviewer's entry.
    MANAGED_FIELDS: Entry fields the install owns and corrects whenever they drift.
    ALREADY: Status word for an entry that needed nothing.
  """

  EXPERTS_SECTION = "experts"
  EXPERT_KEY = "js.code-reviewer"
  # The reviewer is a mechanical expert: a file list in, findings out, no state carried between
  # dispatches. An aspect is prompt text prepended to every job, so one here is paid for on every
  # review and repaid on none.
  EXPERT_ENTRY: dict[str, JsonValue] = {
    "agent": "lazycortex-js:lazy-js.code-reviewer",
    "aspects": [],
    "git_author": {
      "name": "JavaScript Code Reviewer",
      "email": "js.code-reviewer@bot.invalid",
    },
  }

  # Domain(install.reconciliation):
  # # Managed versus operator-owned entry fields
  # A registered entry is split at the field level: some fields belong to the plugin and are
  # silently corrected back to the shipped values whenever they drift, while every other field
  # is the operator's own and is never touched once the entry exists. This lets an operator
  # freely edit their own fields without an install step ever reverting them, while a plugin
  # upgrade that changes its own managed fields still reaches every existing consumer without
  # requiring a fresh registration.

  # Install-managed fields: this phase's own writing, refreshed on drift. `git_author`
  # is the operator's to set once registered — it is seeded on first registration only.
  MANAGED_FIELDS = ( "agent", "aspects" )

  # The status word for an entry that needed nothing
  ALREADY = "expert-already-registered"


  def run(self) -> int:
    """
    Ensure the reviewer expert entry exists and its install-managed fields are current.

    Guarantees:
      - Registering or refreshing the entry never alters any other expert entry or any other top-level section
        of the settings file; both are carried through unchanged.
      - Refreshing an existing entry rewrites only its install-managed fields (`agent`, `aspects`); every other
        field on the entry, including operator-set ones, is left exactly as recorded.

    Returns:
      0 when the entry is registered, refreshed or already whole; 1 when the settings file cannot be read or
      the write did not land.
    """

    # Contract:
    # Registering or refreshing the reviewer expert entry never alters any other expert
    # entry or any other top-level section of the settings file; both are carried through
    # unchanged.

    # guard: settings that cannot be read are never written over
    try:
      data = self._load_settings()
    except (OSError, ValueError) as error:
      print(f"expert-failed: {SETTINGS_REL} cannot be read ({error})")
      return 1

    # guard: a settings file with no experts section yet starts from an empty mapping
    experts = data.get(self.EXPERTS_SECTION)
    if not isinstance(experts, dict):
      experts = {}
    data[self.EXPERTS_SECTION] = experts

    # no entry on record yet — register a full copy of the shipped one; a present one is checked field by field
    outcome = f"expert-registered: {self.EXPERT_KEY}"
    entry: JsonValue = copy.deepcopy(self.EXPERT_ENTRY)
    if self.EXPERT_KEY in experts:
      outcome = f"expert-refreshed: {self.EXPERT_KEY}"
      entry = experts[self.EXPERT_KEY]

      # guard: a malformed existing entry (not a mapping) is replaced by a fresh one to refresh into
      if not isinstance(entry, dict):
        entry = {}

      # every install-managed field already matches the shipped form, so nothing is written
      if all(field in entry and entry[field] == self.EXPERT_ENTRY[field] for field in self.MANAGED_FIELDS):
        print(self.ALREADY)
        return 0

      # Contract:
      # Refreshing an existing expert entry rewrites only its install-managed fields
      # (`agent`, `aspects`); every other field on the entry, including operator-set ones,
      # is left exactly as recorded.

      # correct only the plugin-owned fields; every other field (operator's own) stays as recorded
      for field in self.MANAGED_FIELDS:
        entry[field] = copy.deepcopy(self.EXPERT_ENTRY[field])

    # the entry joins the experts, every other one carried through as it is
    experts[self.EXPERT_KEY] = entry
    if not self._write_settings(data):
      print(f"expert-failed: {SETTINGS_REL} could not be written")
      return 1
    print(outcome)
    return 0


# ----------------------------------------------------------------------------------------
class Phase8ModulesRefresh(BaseInstallPhase):
  """
  Install phase that brings the project's installed modules, and those of this host's daemon checkout, up to
  date.

  Responsibilities:
    - Configure the consumer's `node_modules` when it is missing or stale, and leave a fresh one untouched.
    - Find the checkout this host's runtime daemon runs in, from the repository's daemon gate, and do the same
      for its `node_modules` when that is a different directory.
    - Print one JSON receipt naming the outcome for both, with the failure output of any refresh that failed.

  Guarantees:
    - Installed modules are fresh by the configure command's rule: the checker tools are present and the stamp
      matches the current requirement inputs; fresh modules are never changed.
    - A failed refresh, and a daemon checkout that cannot be determined, are reported in the receipt and make the
      phase exit 1; neither is ever dropped.

  Attributes:
    K_PROJECT: Receipt key of the project section.
    K_DAEMON: Receipt key of the daemon section.
    K_ROOT: Receipt key of the section's root directory.
    K_MODULES: Receipt key of the section's installed modules.
    K_STATE: Receipt key of the section's outcome.
    K_DETAIL: Receipt key of the section's failure output.
    K_GATE: Receipt key of the daemon gate verdict.
    K_CHECKOUT: Receipt key of the daemon checkout.
    STATE_FRESH: Outcome token for modules found fresh.
    STATE_CONFIGURED: Outcome token for modules configured now.
    STATE_FAILED: Outcome token for modules that could not be configured.
    STATE_SHARED: Daemon outcome token for modules that are the project's own.
    STATE_MISSING: Daemon outcome token for a daemon checkout that is gone.
    STATE_SAME: Daemon outcome token for a daemon running in this checkout.
    STATE_NONE: Daemon outcome token for no daemon checkout on this host.
    GATE_OTHER: Daemon gate verdict for a daemon running in another checkout.
    GATE_HERE: Daemon gate verdict for a daemon running in this checkout.
    GATE_INVALID: Daemon gate verdict for an invalid gate shape.
    CORE_PLUGIN: Name of the core plugin that owns the gate verb.
    CORE_CLI_REL: Path of the core command line inside the core plugin root.
    GATE_ARGV: Command-line arguments that run the gate verb.
    GATE_STATE: Field name of the verdict in the gate verb's JSON answer.
    GATE_PATH: Field name of the checkout path in the gate verb's JSON answer.
    ENV_REPO_ROOT: Name of the environment variable that names the repository a refresh works in.
    ENV_PROJECT_DIR: Name of the environment variable a refresh clears.
    MODULES_NAME: Directory name, at a checkout's root, of its installed modules.
    CFG_ARGV: The shell runner and the configurator's flag a refresh runs it with.
    CFG_TIMEOUT_SEC: Seconds the configurator may run before its refresh counts as failed.
    GATE_TIMEOUT_SEC: Seconds the gate verb may run before the daemon section counts as failed.
  """

  # Receipt keys: the two sections and their fields
  K_PROJECT, K_DAEMON = "project", "daemon"
  K_ROOT, K_MODULES, K_STATE, K_DETAIL, K_GATE, K_CHECKOUT = "root", "modules", "state", "detail", "gate", "checkout"
  # Refresh outcomes: the modules were fresh, were configured now, or could not be configured
  STATE_FRESH, STATE_CONFIGURED, STATE_FAILED = "fresh", "configured", "failed"
  # Daemon outcomes besides a refresh: the modules are the project's own, the checkout is gone, the daemon runs
  # in this checkout, or no daemon checkout on this host
  STATE_SHARED, STATE_MISSING, STATE_SAME, STATE_NONE = "shared", "missing", "same", "none"
  # The daemon gate verdicts of the core `daemon-run-here check` verb this phase acts on
  GATE_OTHER, GATE_HERE, GATE_INVALID = "not-this-checkout", "run-here", "invalid-shape"
  # The core plugin, its CLI inside the plugin root, and the gate verb's command line
  CORE_PLUGIN = "lazycortex-core"
  CORE_CLI_REL = Path("bin") / "lazycortex-core"
  GATE_ARGV = ( "daemon-run-here", "check", "--json", "--cwd" )
  # The gate verb's JSON fields
  GATE_STATE, GATE_PATH = "state", "path"
  # The environment names a refresh sets or clears, so cfg resolves the intended project
  ENV_REPO_ROOT, ENV_PROJECT_DIR = "LAZY_REPO_ROOT", "CLAUDE_PROJECT_DIR"
  # The installed modules always sit at the checkout root
  MODULES_NAME = "node_modules"
  # The configurator is a bash script run through the shell, never through its exec bit
  CFG_ARGV = ( "bash", str(_BIN / "cfg"), "--if-stale" )
  # Seconds the configurator (which may install the modules) and the gate verb may run before they count as failed
  CFG_TIMEOUT_SEC, GATE_TIMEOUT_SEC = 600, 120


  def _refresh(self, checkout: Path) -> tuple[str, str]:
    """
    Bring one checkout's installed modules up to date by the same rule the project's runners apply.

    Notes:
      - Configures the modules when they are missing or stale; fresh modules are left untouched.

    Args:
      checkout: Root of the checkout whose modules are refreshed.

    Returns:
      The outcome, `fresh`, `configured` or `failed`, and the failure output (empty unless it failed). A configurator
      that does not finish in time is `failed`.
    """
    # cfg resolves its project from the repo-root variable, never from a session's project directory
    env = { key: value for key, value in os.environ.items() if key != self.ENV_PROJECT_DIR }
    env[self.ENV_REPO_ROOT] = str(checkout)

    # guard: a cfg that cannot be started is a failed refresh, reported with the reason
    try:
      done = subprocess.run(self.CFG_ARGV, cwd = checkout, env = env, capture_output = True, text = True,
                            check = False, timeout = self.CFG_TIMEOUT_SEC)
    except OSError as error:
      return self.STATE_FAILED, str(error)
    except subprocess.TimeoutExpired:
      return self.STATE_FAILED, f"cfg did not finish within {self.CFG_TIMEOUT_SEC} seconds"

    # cfg names the outcome on its last stdout line
    answer = done.stdout.strip().splitlines()[-1:]

    # guard: a non-zero exit or any other answer is a failure, reported with cfg's stderr
    if done.returncode != 0 or answer not in ( [ self.STATE_FRESH ], [ self.STATE_CONFIGURED ] ):
      return self.STATE_FAILED, done.stderr.strip()
    return answer[0], ""


  def _refresh_daemon(self, own_modules: Path) -> dict[str, str | None]:
    """
    Refresh the installed modules of this host's daemon checkout when they differ from the project's own.

    Notes:
      - A daemon checkout that is not on disk is reported, never created.

    Args:
      own_modules: The project's own installed modules, already refreshed.

    Returns:
      The daemon section of the receipt: the gate verdict, the checkout, its modules, the outcome and the
      failure detail. A gate verb that does not answer in time yields a failed section.
    """
    section: dict[str, str | None] = { self.K_GATE: None, self.K_CHECKOUT: None, self.K_MODULES: None,
                                       self.K_STATE: self.STATE_FAILED, self.K_DETAIL: "" }

    # guard: without the core CLI's answer the daemon checkout cannot be determined, and that is reported
    try:
      core, _stage = js_locator.plugin_root(self.CORE_PLUGIN, self.consumer_dir,
                                            sibling_base = PLUGIN_ROOT.parent)
      done = subprocess.run(
          [ sys.executable, str(core / self.CORE_CLI_REL), *self.GATE_ARGV, str(self.consumer_dir) ],
          capture_output = True, text = True, check = False, timeout = self.GATE_TIMEOUT_SEC)
      gate = json.loads(done.stdout) if done.returncode == 0 else None
    except (js_locator.PluginNotFoundError, OSError, ValueError) as error:
      section[self.K_DETAIL] = str(error)
      return section
    except subprocess.TimeoutExpired:
      section[self.K_DETAIL] = f"the daemon gate verb did not answer within {self.GATE_TIMEOUT_SEC} seconds"
      return section

    # guard: a refused or unreadable answer names no checkout; the verb's own output is the report
    if not isinstance(gate, dict):
      section[self.K_DETAIL] = done.stderr.strip() or done.stdout.strip()
      return section

    # the gate verdict the rest of the decision rests on
    section[self.K_GATE] = gate.get(self.GATE_STATE)

    # the daemon runs in this very checkout, whose modules were refreshed already
    if gate.get(self.GATE_STATE) == self.GATE_HERE:
      section[self.K_STATE] = self.STATE_SAME
      return section

    # guard: the gate verb reports an invalid `daemon.run_here` shape, so the daemon checkout cannot be determined
    if gate.get(self.GATE_STATE) == self.GATE_INVALID:
      section[self.K_DETAIL] = f"daemon.run_here gate verdict: {self.GATE_INVALID}"
      return section

    # no daemon checkout on this host
    if gate.get(self.GATE_STATE) != self.GATE_OTHER or not isinstance(gate.get(self.GATE_PATH), str):
      section[self.K_STATE] = self.STATE_NONE
      return section

    # the checkout this host's daemon runs in, as the gate names it
    checkout = Path(gate[self.GATE_PATH]).expanduser().resolve()
    section[self.K_CHECKOUT] = str(checkout)

    # guard: a gate naming a checkout that is not on disk is reported, never created
    if not checkout.is_dir():
      section[self.K_STATE] = self.STATE_MISSING
      return section

    # modules the project shares with the daemon checkout were refreshed already
    modules = ( checkout / self.MODULES_NAME ).resolve()
    section[self.K_MODULES] = str(modules)
    if modules == own_modules:
      section[self.K_STATE] = self.STATE_SHARED
      return section

    # the daemon checkout's own modules, refreshed the same way
    section[self.K_STATE], section[self.K_DETAIL] = self._refresh(checkout)
    return section


  def run(self) -> int:
    """
    Bring the project's installed modules and the daemon checkout's installed modules up to date.

    Guarantees:
      - Modules that are fresh by the configure command's rule (checker tools present, stamp matching the current
        requirement inputs) are never changed.
      - A failed refresh, and a daemon checkout that cannot be determined, appear in the receipt with their own
        output and make the phase exit 1; neither is ever dropped.

    Notes:
      - Prints one JSON receipt to stdout with a `project` section and a `daemon` section.

    Returns:
      0 when nothing failed, 1 when a refresh failed or the daemon checkout could not be determined.
    """

    # Domain(install.reconciliation):
    # # An install brings the environment up to date
    # Every install run checks the project's environment and, when it is missing or out of date, sets it up from
    # the project's requirements; an environment that is current is left exactly as it is. The checkout the
    # repository's runtime daemon uses on this host has its own environment when it lives elsewhere, and it is
    # checked and set up the same way, since the jobs the daemon runs only ever use the environment they find. A
    # setup that fails is reported with its own output and fails the step; it is never passed over.

    # Contract:
    # Modules that are fresh by the configure command's rule (checker tools present, stamp matching the current
    # requirement inputs) MUST never be changed.

    # Contract:
    # A failed refresh, and a daemon checkout that cannot be determined, MUST appear in the receipt with their own
    # output and make the phase exit 1; neither is ever dropped. The install skill reads the exit code as the step's
    # outcome.

    # the project's own modules first
    own_modules = ( self.consumer_dir / self.MODULES_NAME ).resolve()
    state, detail = self._refresh(self.consumer_dir)
    project = { self.K_ROOT: str(self.consumer_dir), self.K_MODULES: str(own_modules), self.K_STATE: state,
                self.K_DETAIL: detail }

    # then the daemon checkout this host's gate names
    daemon = self._refresh_daemon(own_modules)

    # one receipt, and a failure anywhere fails the phase
    print(json.dumps({ self.K_PROJECT: project, self.K_DAEMON: daemon }))
    return 1 if self.STATE_FAILED in ( project[self.K_STATE], daemon[self.K_STATE] ) else 0


def main() -> int:
  """
  Dispatch a single named phase against a consumer repository directory.

  Guarantees:
    - A refused root ends the command with exit status 2 before any phase runs.
    - A refused root writes nothing: the consumer's filesystem is left exactly as it was.

  Notes:
    - Reads the phase name, the consumer directory and an optional `--outside-git` flag from the command line.
    - A refused root prints one line on standard error.

  Returns:
    The phase's own exit code — 0 on success, 1 when the phase reports a failure — or 2 on a usage error, an
    unknown phase name or a refused root.
  """
  # guard: argv shape — need at least phase + consumer-dir
  if len(sys.argv) < ARGC_MIN:
    print(f"usage: {sys.argv[0]} phase<N> <consumer_repo_dir> [--outside-git]", file = sys.stderr)
    return 2

  # every phase name the install skill may dispatch, mapped to its runner
  phases: dict[str, type[BaseInstallPhase]] = {
    "phase1": Phase1MirrorRules,
    "phase2": Phase2Wrappers,
    "phase2b": HomeWrappersPhase,
    "phase3": Phase3Package,
    "phase4": Phase4Pch,
    "phase5": Phase5Overlay,
    "phase6": Phase6EnvSource,
    "phase7": Phase7Expert,
    "phase8": Phase8ModulesRefresh,
  }

  # guard: an unknown phase name is a usage error, not a phase to run
  if (handler := phases.get(sys.argv[1])) is None:
    print(f"unknown phase: {sys.argv[1]!r}; supported: {sorted(phases)}", file = sys.stderr)
    return 2

  # Contract:
  # A refused root ends the command with exit status 2 before any phase runs. Nothing is written anywhere, so a
  # refused root leaves the consumer's filesystem exactly as it was.

  # judge the root argument; the settings-root phase may take any directory inside the checkout
  check = RepoRootCheck(sys.argv[2], outside_git = RepoRootCheck.OUTSIDE_GIT_FLAG in sys.argv[3:],
                        nested = handler is Phase6EnvSource)
  # guard: a relative, missing or misplaced root, or one outside git without the flag, is refused unwritten
  if (refusal := check.query_refusal()) is not None:
    print(refusal, file = sys.stderr)
    return 2

  # the named phase runs against the consumer repository, and its exit code is the script's
  return handler(consumer_dir = Path(sys.argv[2]).resolve()).run()


if __name__ == "__main__":
  sys.exit(main())
