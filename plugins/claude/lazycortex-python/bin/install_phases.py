"""
Install phase implementations for /lazy-python.install.

CLI: `python3 install_phases.py phase<N> <consumer_repo_dir> [--outside-git]` runs the named phase
against the consumer repo. The root must be an absolute path to a checkout's root, or to a directory outside git
when `--outside-git` is given; `phase6` instead takes the settings root, which may be any directory inside the
checkout. Phases are idempotent; safe to re-run.

Phases:
  Numbered phases cover the consumer's rules, tool wrappers, pyproject checker sections, overlay guidelines,
  expert registration and virtual environments; each phase's own docstring states its effect.

Scaffold-template sync and check-style hook registration are not phases: the install skill runs the core CLI
verb `scaffold sync-plugin` for the templates, and the hook registers itself from the plugin's
`hooks/hooks.json` manifest.
"""
from __future__ import annotations

import abc
import contextlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tomllib
from functools import partial
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from toml_array import append_to_array  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from venv_spec import VenvSpec  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pch  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Location of the plugin tree (this file lives at .../bin/install_phases.py)
# Allow override via env (Claude Code sets CLAUDE_PLUGIN_ROOT; consumer install → cache path, not dev source).
# Default fallback resolves to .../plugins/claude/lazycortex-python, the parent of this bin/.
# Single assignment so PLUGIN_ROOT reads as the module constant it is.
_env_root = os.environ.get("CLAUDE_PLUGIN_ROOT")
PLUGIN_ROOT = Path(_env_root).resolve() if _env_root else _BIN.parent

# The consumer's tracked settings file, relative to the repository root
SETTINGS_REL = ".claude/lazy.settings.json"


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
    if (top := python_locator.find_checkout_toplevel(path)) is None:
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


# ----------------------------------------------------------------------------------------
class Phase1MirrorRules(BaseInstallPhase):
  """
  Install phase that mirrors the plugin's shipped rule files into the consumer's `.claude/rules/`
  directory.

  Responsibilities:
    - Write every shipped rule file to the consumer's rules directory and print a JSON receipt
      naming each rule's outcome.

  Guarantees:
    - Leaves any consumer rule file not shipped by the plugin untouched.
    - Verifies each write by re-reading the target before reporting a successful outcome.
    - Treats a plugin tree that carries no rule as a failed install, never an empty one.

  Attributes:
    source_dir: Directory holding the plugin's shipped rule files.
    target_dir: Consumer's rules directory that receives the mirrored files.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    # the base keeps the consumer repository
    super().__init__(consumer_dir = consumer_dir)

    # the shipped rules and where their mirrors go
    self.source_dir: Path = PLUGIN_ROOT / "rules"
    self.target_dir: Path = consumer_dir / ".claude/rules"


  def run(self) -> int:
    """
    Mirror every shipped rule into the consumer's rules directory.

    Guarantees:
      - Reports a rule as installed or refreshed only after its target has been read back and found to hold
        the shipped bytes; a write that does not verify is reported as failed and the run returns 1.
      - A plugin tree that carries no rule is a broken install, never an empty one: nothing is written, the
        receipt gains an `error` naming the directory searched, and the run returns 1.

    Notes:
      - Prints a JSON receipt to stdout mapping each rule filename to `installed`, `unchanged`,
        `refreshed`, or `failed`; when the plugin tree carries no rule, the receipt maps nothing and names the
        directory searched under `error`.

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
      shipped = sorted(name for name in os.listdir(self.source_dir) if name.endswith(".md"))

    # guard: no rule to mirror means the plugin itself is incomplete, and the run must not read as a success
    if not shipped:
      error = f"the plugin carries no rule file under {self.source_dir}; update or reinstall the plugin"
      print(json.dumps({ "phase": "phase1", "rules": {}, "error": error }, indent = 2))
      return 1

    # every shipped rule is reconciled with its mirror
    self.target_dir.mkdir(parents = True, exist_ok = True)
    states = { name: self._mirror(name) for name in shipped }
    print(json.dumps({ "phase": "phase1", "rules": states }, indent = 2))

    # an unverified write must not read as a successful mirror, so it decides the exit code
    if "failed" in states.values():
      return 1
    return 0


  def _mirror(self, name: str) -> str:
    """
    Reconcile a single shipped rule with its target in the consumer's rules directory.

    Notes:
      - Overwrites the target file when its contents differ from the shipped rule.

    Args:
      name: Filename of the shipped rule.

    Returns:
      One of `installed`, `unchanged`, `refreshed`, `failed`.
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

    source = self.source_dir / name
    target = self.target_dir / name
    shipped = source.read_bytes()

    # an absent or stale target is replaced wholesale; only identical bytes are left alone
    if not target.exists():
      state = "installed"
    elif target.read_bytes() == shipped:
      return "unchanged"
    else:
      state = "refreshed"

    # the write is only an outcome once the target actually holds the shipped bytes
    return state if self._write_verified(target, shipped) else "failed"


# ----------------------------------------------------------------------------------------
class Phase2Wrappers(BaseInstallPhase):
  """
  Install phase that writes byte-for-byte copies of the `cfg-py`, `chk-py`, `tst-py` and `prf-py` wrapper scripts,
  the `cortex/lazy_python_locator.py` they and the shim locate the plugin through, and the
  `mypy/protected_access.py` plugin shim into the consumer's `cli/` directory and ensures `.venv` is listed in the
  consumer's `.gitignore`.

  Guarantees:
    - Leaves a `.gitignore` with a `.venv` or `/.venv` line byte-for-byte untouched; a directory-only `.venv/` or
      `/.venv/` line loses its trailing slash in place and nothing else in the file changes.
    - Leaves a copy that already equals its shipped source unwritten.
    - Reports each file's outcome (`installed`, `unchanged`, `refreshed` or `failed`) in one JSON receipt.
    - Verifies each write by re-reading the target before reporting a successful outcome.

  Attributes:
    TARGET_REL: Consumer directory the copies land in, relative to the repository root.
    WRAPPERS: Each shipped source paired with the name its copy takes under the consumer directory.
    IGNORE_LINE: Line install appends to the ignore file.
    IGNORE_SPELLINGS: Every spelling of the line that already ignores the venv, a linked directory included.
    IGNORE_DIR_ONLY: Every spelling that ignores the venv as a directory only.
    DIR_ONLY_SLASH: Pattern of the trailing slash that makes a line directory-only, with what follows it.
    DIR_ONLY_KEPT: Replacement that drops the slash `DIR_ONLY_SLASH` matched and keeps what follows it.
    target_dir: Directory receiving the wrapper scripts, the plugin locator and the shim.
    gitignore: The consumer's `.gitignore` file.
  """

  # The consumer directory the copies land in, and every shipped source with the name its copy takes there
  TARGET_REL = "cli"
  WRAPPERS = (
    ("templates/cfg-wrapper.sh", "cfg-py"),
    ("templates/chk-wrapper.sh", "chk-py"),
    ("templates/tst-wrapper.sh", "tst-py"),
    ("templates/prf-wrapper.sh", "prf-py"),
    ("templates/mypy-protected-access-shim.py", "mypy/protected_access.py"),
    ("bin/python_locator.py", "cortex/lazy_python_locator.py"),
  )

  # The line install appends, and every spelling of it that already ignores the venv. The line has no trailing
  # slash: a pattern that ends in one names directories only, and the venv of a job worktree arrives as a symbolic
  # link, which git would then report as untracked
  IGNORE_LINE = ".venv"
  IGNORE_SPELLINGS = ( ".venv", "/.venv" )

  # The spellings an earlier install wrote or a consumer chose that ignore a directory only, and the trailing slash
  # that makes them so, with the white space and the line ending after it
  IGNORE_DIR_ONLY = ( ".venv/", "/.venv/" )
  DIR_ONLY_SLASH = re.compile(r"/(\s*)\Z")
  DIR_ONLY_KEPT = r"\1"


  def __init__(self, *, consumer_dir: Path) -> None:
    # the base keeps the consumer repository
    super().__init__(consumer_dir = consumer_dir)

    # where the copies land, and the ignore file kept listing the venv
    self.target_dir: Path = consumer_dir / self.TARGET_REL
    self.gitignore: Path = consumer_dir / ".gitignore"


  def run(self) -> int:
    """
    Write the `cfg-py`, `chk-py`, `tst-py` and `prf-py` wrappers, the plugin locator and the
    `mypy/protected_access.py` shim to the consumer's `cli/` directory and update `.gitignore`.

    Guarantees:
      - Leaves a `.gitignore` with a `.venv` or `/.venv` line byte-for-byte untouched; a `.venv/` or `/.venv/` line
        loses its trailing slash in place and nothing else in the file changes; otherwise `.venv` is appended.
      - Writes each shipped file only when it is absent or differs from its shipped source; a copy already
        byte-identical to its source is never rewritten.
      - Prints one JSON receipt reporting each file as `installed`, `unchanged`, `refreshed` or `failed`, and
        the `.gitignore` outcome as `ensured`, `already-present` or `failed`.
      - Reports a file as installed or refreshed only after its target has been read back and found to hold
        the shipped bytes; a write that does not verify is reported as failed and the run returns 1, as does a
        `.gitignore` write that does not land.

    Returns:
      0 when every write verified, 1 when at least one write failed verification.
    """

    # Contract:
    # A `.gitignore` with a line `.venv` or `/.venv` is left byte-for-byte untouched. A line `.venv/` or
    # `/.venv/` is rewritten to drop its trailing slash where it stands, and nothing else in the file changes.
    # Otherwise the line `.venv` is appended.

    # Contract:
    # Each shipped file is written only when it is absent or its bytes differ from the
    # shipped source; a copy byte-identical to its source is never rewritten, so a re-run
    # over current copies touches nothing in the consumer's tracked `cli/` directory.

    # Contract:
    # The single printed JSON receipt has the keys `phase` (`phase2`), `wrappers` and
    # `gitignore`. `wrappers` maps each target file name to `installed` when the file was
    # absent, `refreshed` when its bytes differed, `unchanged`, or `failed` when the written
    # copy does not hold the shipped bytes; `gitignore` is `ensured`, `already-present` or `failed`.
    # Callers parse this structure.

    # Contract:
    # A file is reported as installed or refreshed only after its target has been read back and
    # found to hold the shipped bytes; a write that does not verify is reported as failed, and
    # the run then returns 1. A `.gitignore` write that does not land is reported as `failed` and
    # makes the run return 1 as well.

    self.target_dir.mkdir(parents = True, exist_ok = True)
    receipt: dict[str, str] = {}
    for source_rel, target_name in self.WRAPPERS:
      # The shipped files are path-agnostic: deployed verbatim, they resolve the active
      # plugin install at exec time through the deployed locator. No path is substituted here — that is the
      # whole point (a baked path goes stale on the next plugin update). Bytes, not text, so no
      # host turns LF into CRLF: bash rejects a CRLF script and the audit compares the shim and the locator bytewise.
      target = self.target_dir / target_name
      body = (PLUGIN_ROOT / source_rel).read_bytes()

      # an absent copy is installed, a differing one refreshed, an identical one left as it is
      state = "unchanged"
      if not target.exists():
        state = "installed"
      elif target.read_bytes() != body:
        state = "refreshed"

      # the write is only an outcome once the target actually holds the shipped bytes
      if state != "unchanged" and not self._write_verified(target, body):
        state = "failed"
      receipt[target_name] = state

    # one JSON receipt covers every copy and the ignore line
    gitignore = self._ensure_venv_gitignored()
    print(json.dumps({ "phase": "phase2", "wrappers": receipt, "gitignore": gitignore }, indent = 2))

    # an unverified write must not read as a successful deploy, so it decides the exit code
    if "failed" in ( *receipt.values(), gitignore ):
      return 1
    return 0


  def _ensure_venv_gitignored(self) -> str:
    """
    Make the consumer's `.gitignore` ignore `.venv`, a symbolic link of that name included.

    Notes:
      - Appends `.venv` when no line ignores the venv.
      - A line that ignores it as a directory only (`.venv/`, `/.venv/`) loses its trailing slash where it
        stands; every other byte of the file stays as it was.

    Returns:
      `ensured` when the line was appended or a directory-only line was rewritten, `already-present` when the
      file already ignored the venv without a trailing slash, `failed` when the write did not land.
    """

    # Domain(install.reconciliation):
    # # Gitignore line reconciliation
    # The line install writes ignores the virtual environment whatever its kind, so it carries no trailing slash: a
    # pattern ending in a slash matches directories only, and the environment of an isolated working copy of a job
    # arrives as a link. Once a line without that slash that names the environment, anchored or not, is present
    # anywhere in the consumer's ignore file, install leaves that file byte-for-byte untouched — presence is an
    # exact trimmed-line match, not a content search, so a broader pattern that happens to also ignore the same path
    # still triggers a fresh append. When the line is genuinely absent, it is appended after a trailing newline is
    # guaranteed on any prior content, never inserted elsewhere. One older spelling is repaired instead of kept: a
    # line that ignores the environment as a directory only does not cover it when it arrives as a link, so that
    # line loses its trailing slash where it stands and nothing else in the file changes. No second line is ever
    # added beside one that names the environment.

    # the line endings are kept as they are, so the file is read and written as bytes
    existing = self.gitignore.read_bytes().decode("utf-8") if self.gitignore.exists() else ""
    lines = existing.splitlines(keepends = True)

    # guard: an ignore file that already lists the venv without a trailing slash stays byte-for-byte
    if any(line.strip() in self.IGNORE_SPELLINGS for line in lines):
      return "already-present"

    # a directory-only line is repaired in place, the first one when there are several
    dir_only = next(( index for index, line in enumerate(lines) if line.strip() in self.IGNORE_DIR_ONLY ), None)
    if dir_only is not None:
      lines[dir_only] = self.DIR_ONLY_SLASH.sub(self.DIR_ONLY_KEPT, lines[dir_only], count = 1)
      landed = self._write_verified(self.gitignore, "".join(lines).encode("utf-8"))
      return "ensured" if landed else "failed"

    # append the line after a guaranteed trailing newline
    prefix = existing if existing == "" or existing.endswith("\n") else existing + "\n"
    landed = self._write_verified(self.gitignore, ( prefix + self.IGNORE_LINE + "\n" ).encode("utf-8"))
    return "ensured" if landed else "failed"


# ----------------------------------------------------------------------------------------
class HomeWrappersPhase(BaseInstallPhase):
  """
  Install phase that writes `cfg-py`, `chk-py`, `tst-py` and `prf-py` into `$HOME/.local/bin`.

  These are the only files this plugin ever marks executable: they live outside every
  vault, so no mode-blind git client can strip the bit, and they find the repo's own
  `cli/` wrapper from the caller's directory.

  Guarantees:
    - Reasserts the executable bit on every wrapper that is in place every run, even when its
      content is already current.

  Notes:
    - A wrapper whose write does not land, or whose executable bit cannot be set, fails the phase with exit 1.

  Attributes:
    TEMPLATES: Pairs of a shipped wrapper's file name under the plugin's templates and its installed command name.

    plugin_root: Root directory of the plugin shipping the wrapper templates.
    target_dir: Directory receiving the wrappers.
  """

  TEMPLATES: tuple = (
    ("cfg-home-wrapper.sh", "cfg-py"),
    ("chk-home-wrapper.sh", "chk-py"),
    ("tst-home-wrapper.sh", "tst-py"),
    ("prf-home-wrapper.sh", "prf-py"),
  )


  def __init__(self, *, consumer_dir: Path) -> None:
    # consumer_dir is unused — the home wrappers install to a fixed, repo-independent target
    super().__init__(consumer_dir = consumer_dir)

    # the plugin whose wrapper templates are deployed
    self.plugin_root: Path = PLUGIN_ROOT

    # `HOME` outranks the platform home directory, so the wrappers land in the `~/.local/bin` the invoking shell
    # resolves (Git Bash on Windows sets `HOME` apart from the user profile)
    self.target_dir: Path = Path(os.environ.get("HOME") or Path.home()) / ".local" / "bin"


  def run(self) -> int:
    """
    Deploy every wrapper and mark each one executable.

    Guarantees:
      - The executable bit is reasserted on every wrapper that is in place every run, even when its content is
        already current, so a git client that stripped it is corrected without a content change.

    Notes:
      - Prints one JSON receipt to stdout, with `phase` set to `phase2b` and `wrappers` mapping each command name
        to `installed`, `unchanged`, `refreshed` or `failed`.

    Returns:
      0 when every wrapper is in place and executable, 1 when a write or the mode change failed.
    """
    receipt: dict = {}
    for template, name in self.TEMPLATES:
      # the shipped wrapper and where its copy goes
      src = self.plugin_root / "templates" / template
      dst = self.target_dir / name
      body = src.read_bytes()

      # an absent copy is installed, a differing one refreshed, an identical one left as it is; a write that does
      # not land is failed
      state = "unchanged"
      if not dst.exists():
        state = "installed"
      elif dst.read_bytes() != body:
        state = "refreshed"
      if state != "unchanged" and not self._write_verified(dst, body):
        state = "failed"

      # Contract:
      # The executable bit is reasserted on every wrapper that is in place every run, even
      # when its content is already current, so a git client that stripped it is corrected
      # without requiring a content change.

      # a copy in place gets the exec bit back unconditionally; one whose mode cannot be changed is not a usable
      # command
      if state != "failed":
        try:
          dst.chmod(dst.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except OSError:
          state = "failed"
      receipt[name] = state

    # one receipt, and a failure anywhere fails the phase
    print(json.dumps({ "phase": "phase2b", "wrappers": receipt }, indent = 2))
    return 1 if "failed" in receipt.values() else 0


# ----------------------------------------------------------------------------------------
class Phase3Pyproject(BaseInstallPhase):
  """
  Install phase that bootstraps the consumer's `pyproject.toml` with checker-stack sections
  from the template.

  A repository without a `pyproject.toml` gets one whose `[project]` name derives from the repository directory's
  name. Adds the checker-stack sections (with their nested sub-tables) that the consumer's file is missing,
  and completes the missing sub-keys of any such section the consumer already has. A `[tool.mypy]`
  `plugins` list the consumer already has gains the template's plugin entries it lacks, after the
  consumer's own.

  Guarantees:
    - Never overwrites a sub-key the consumer has already set; a `plugins` list keeps every
      consumer entry, in order.
    - Never writes a file that does not parse as TOML.
    - A `pyproject.toml` write that does not land leaves the file as it was, reports every item it would have
      installed or extended as `failed`, and makes the run return 1.
    - Idempotent: re-running leaves the file byte-identical once every checker section
      carries every template sub-key and the `plugins` value lists every template entry or
      cannot be edited in place.

  Notes:
    - An edit that cannot be made safely — the section has no header line of its own, the
      `plugins` value is not a list, or the edited file would not parse to the intended
      result — is skipped, and the receipt's `manual_edits` list names the edit to make by
      hand.

  Attributes:
    CHECKER_SECTIONS: Checker-stack sections every install merges into the consumer's file.
    OPTIONAL_SECTIONS: Checker-stack sections merged only when their environment flag is set, keyed to the flag name.
    PLUGINS_SECTION: Checker section whose `plugins` list install extends instead of leaving alone.
    PLUGINS_KEY: Key of the list that install extends in that section.
    NAME_INVALID: Pattern of a run of characters that cannot appear in a derived project name.
    NAME_SEPARATOR: Hyphen that replaces each such run.
    NAME_FALLBACK: Project name used when nothing is left of the directory name.
    WRITTEN_STATES: Item states that a write which did not land takes back and reports as failed.
    target: Path to the consumer's `pyproject.toml` file.
    template: Path to the plugin's template file supplying the checker-stack sections.
    manual_edits: Notes naming each skipped edit the operator must make by hand.
  """

  # Always-deployed checker sections. pch is added only when PyCharm is present —
  # it spins up a headless PyCharm and is meaningless without it, so it is deployed
  # only when the install skill sets the matching env flag (see OPTIONAL_SECTIONS + run()).
  CHECKER_SECTIONS = ("pcf", "toi", "pytest", "mypy", "protected_access", "pylint", "ruff", "lazy-python")
  OPTIONAL_SECTIONS = {"pch": "LAZY_PYTHON_ENABLE_PCH"}

  # The checker section and key whose list install extends instead of leaving alone
  PLUGINS_SECTION = "mypy"
  PLUGINS_KEY = "plugins"

  # A project name: lowercase ASCII letters and digits, every other run of characters one hyphen, never led or
  # trailed by one; the fallback when nothing is left
  NAME_INVALID = re.compile(r"[^a-z0-9]+")
  NAME_SEPARATOR = "-"
  NAME_FALLBACK = "project"

  # The states of the items a write that did not land takes back
  WRITTEN_STATES = ( "installed", "extended" )

  # Matches a top-level `key = ...` line (no leading indent) starting a new key's block;
  # an indented continuation line (array/table element) is not a new key.
  _KEY_LINE = re.compile(r"^([A-Za-z0-9_-]+)\s*=")


  def __init__(self, *, consumer_dir: Path) -> None:
    # the base keeps the consumer repository
    super().__init__(consumer_dir = consumer_dir)

    # the consumer's project file, the shipped defaults, and the edits left to the operator
    self.target: Path = consumer_dir / "pyproject.toml"
    self.template: Path = PLUGIN_ROOT / "templates/pyproject-defaults.toml"
    self.manual_edits: list[str] = []


  def run(self) -> int:
    """
    Merge missing checker sections and sub-keys from the template into the consumer's
    `pyproject.toml`.

    Guarantees:
      - Every run prints exactly one JSON receipt to stdout, whether the file was written or nothing changed.
      - The receipt carries `phase` set to `phase3`; `sections`, mapping each checker section to `installed`,
        `extended`, `unchanged`, `manual-edit` or `failed`; `plugins`, the outcome of extending the
        `[tool.mypy]` `plugins` list as `extended`, `unchanged`, `manual-edit` or `failed`; and `manual_edits`,
        one note per edit left to the operator, empty when none is owed.
      - When the `pyproject.toml` write does not land, the file stays as it was, every item this run would have
        reported `installed` or `extended` is reported `failed`, and the run returns 1.

    Notes:
      - An existing file that is not valid TOML, or whose `tool` key is not a table, is never written: every
        section and the `plugins` list are marked `manual-edit`, with one note naming the cause (the parse
        error, or the non-table `tool` key).

    Returns:
      0 when no write failed, 1 when the `pyproject.toml` write did not land; an edit left to the operator does
      not fail the phase.
    """

    # Contract:
    # Every run ends by printing exactly one JSON receipt to stdout, whether the file was written or
    # nothing changed. The receipt carries `phase` set to `phase3`; `sections`, mapping each checker
    # section the phase handles to `installed`, `extended`, `unchanged`, `manual-edit` or `failed`;
    # `plugins`, the outcome of extending the `[tool.mypy]` `plugins` list as `extended`, `unchanged`,
    # `manual-edit` or `failed`; and `manual_edits`, a list of notes, one per edit left to the operator,
    # empty when none is owed. The install skill parses it to pick its outcome and relays each note as
    # written.

    # Domain(install.reconciliation):
    # # Checker-configuration section completion
    # A checker-stack section the consumer's project file already declares is never replaced
    # outright; only the sub-keys it is still missing are inserted into it, leaving every
    # sub-key value the consumer already set exactly as configured. A section that is entirely
    # absent is instead appended as a whole verbatim block, preserving the shipped defaults'
    # own comments and formatting. Both paths converge on the same rule: whatever the consumer
    # has explicitly written, at any granularity, always outranks the shipped default. The one
    # value install extends rather than leaves alone is the list of type-checker plugins: a
    # plugin the product needs must load even beside the consumer's own, so the shipped entry
    # joins the end of that list and every consumer entry keeps its place. Where an edit cannot
    # be made without guessing at the consumer's layout, nothing is written and the operator is
    # told which edit to make by hand.

    # the shipped defaults every merge below draws from
    template_text = self.template.read_text(encoding = "utf-8")

    # a repo with no pyproject yet gets a minimal [project] stanza, named after its directory, to merge onto
    existing_text = f'[project]\nname = "{self.build_project_name(self.consumer_dir.name)}"\nversion = "0.1.0"\n'
    if self.target.exists():
      existing_text = self.target.read_text(encoding = "utf-8")
    original_text = existing_text

    # always-on sections, plus any opt-in section whose env flag is set by the skill
    wanted = list(self.CHECKER_SECTIONS)
    wanted += [ section for section, env in self.OPTIONAL_SECTIONS.items() if os.environ.get(env) ]

    # the consumer's own [tool] sections decide what still has to be merged in
    # guard: a file that does not parse leaves nothing to merge into; the operator repairs it by hand
    try:
      existing_data = tomllib.loads(existing_text)
    except tomllib.TOMLDecodeError as error:
      self.manual_edits.append(
        f"pyproject.toml is not valid TOML ({error}) — fix it, then merge the checker sections")
      self._print_receipt(dict.fromkeys(wanted, "manual-edit"), "manual-edit")
      return 0
    existing_tool = existing_data.get("tool", {})

    # guard: a `tool` key that is not a table leaves nowhere to merge checker sections into
    if not isinstance(existing_tool, dict):
      self.manual_edits.append("`tool` in pyproject.toml is not a table — merge the checker sections by hand")
      self._print_receipt(dict.fromkeys(wanted, "manual-edit"), "manual-edit")
      return 0

    # a missing section is appended whole, while a present one only gets its absent sub-keys completed
    missing = [ section for section in wanted if section not in existing_tool ]

    # Contract:
    # A checker section already present in the consumer's file keeps every sub-key value
    # the consumer has already set; only sub-keys still missing from that section are added.
    # The one value extended rather than kept is the `[tool.mypy]` `plugins` list, under the
    # contract that follows.

    # every wanted section starts unchanged; the merges below record what they did to it
    states = dict.fromkeys(wanted, "unchanged")

    # a section already present may still be a partial write from an older install — complete
    # its own missing sub-keys (never touching a sub-key the consumer already set), in place.
    for section_name in wanted:
      # guard: a wholly-missing section is handled by the whole-block append below
      if section_name in missing:
        continue
      existing_section = existing_tool[section_name]

      # guard: a non-mapping override (rare) has no sub-keys to complete — leave it alone
      if not isinstance(existing_section, dict):
        continue
      template_keys = self._extract_own_keys(template_text, section_name)
      missing_keys = [ key for key in template_keys if key not in existing_section ]

      # guard: every template sub-key is already present — nothing to inject
      if not missing_keys:
        continue
      injected = "\n".join(template_keys[key] for key in missing_keys)
      edited = self._try_edit(
        existing_text, self._insert_after_header(existing_text, section_name, injected),
        partial(self._verify_section_keys, section_name, missing_keys),
        f"[tool.{section_name}] — add the missing keys {', '.join(missing_keys)} by hand",
      )
      states[section_name] = "extended" if edited != existing_text else "manual-edit"
      existing_text = edited

    # Contract:
    # A `plugins` list the consumer already set keeps every entry in its order; the template's
    # missing entries are appended after them, never replacing or reordering one.

    # a consumer `plugins` list gains the shipped plugin it does not list yet
    existing_text, plugins_state = self._extend_plugins(existing_text, template_text)

    # append each missing section's raw template block (comments + formatting preserved), so
    # the consumer's own content stays byte-identical
    for section_name in missing:
      block = self._extract_section_block(template_text, section_name)
      edited = self._try_edit(
        existing_text, existing_text.rstrip() + "\n\n" + block + "\n",
        partial(self._verify_section_keys, section_name, []),
        f"[tool.{section_name}] — copy the section from the plugin's pyproject-defaults.toml by hand",
      )
      states[section_name] = "installed" if edited != existing_text else "manual-edit"
      existing_text = edited

    # Contract:
    # Re-running this phase leaves `pyproject.toml` byte-identical to its prior state once every
    # checker section carries every template sub-key and the `[tool.mypy]` `plugins` value already
    # lists every template entry, or cannot be edited in place — then the hand edit is named in
    # the receipt and nothing is written.

    # Contract:
    # The `pyproject.toml` written here always parses as TOML.

    # Contract:
    # When the `pyproject.toml` write does not land, the file stays as it was, every item this run would have
    # reported `installed` or `extended` is reported `failed`, and the run returns 1. Otherwise the run returns
    # 0, also when edits are left to the operator.

    # write the merged document unless nothing changed in a file that already exists
    landed = True
    if existing_text != original_text or not self.target.exists():
      landed = self._write_verified(self.target, existing_text.encode("utf-8"))

    # guard: an item this run changed did not reach the file when the write did not land, and the run fails
    if not landed:
      states = { name: "failed" if state in self.WRITTEN_STATES else state for name, state in states.items() }
      self._print_receipt(states, "failed" if plugins_state in self.WRITTEN_STATES else plugins_state)
      return 1

    # the receipt names every item's outcome, including the edits left to the operator
    self._print_receipt(states, plugins_state)
    return 0


  @classmethod
  def build_project_name(cls, directory_name: str) -> str:
    """
    Turn a directory name into a project name.

    Args:
      directory_name: Name of the project's directory.

    Returns:
      The name in lowercase with every run of characters other than ASCII letters and digits replaced by one
      hyphen, without a leading or trailing hyphen; `project` when nothing is left.
    """
    name = cls.NAME_INVALID.sub(cls.NAME_SEPARATOR, directory_name.lower()).strip(cls.NAME_SEPARATOR)
    return name or cls.NAME_FALLBACK


  def _print_receipt(self, sections: dict[str, str], plugins: str) -> None:
    """
    Print the phase's JSON receipt to stdout.

    Notes:
      - The receipt also lists the notes recorded for edits left to the operator.

    Args:
      sections: Outcome per checker section.
      plugins: Outcome of extending the consumer's `[tool.mypy]` `plugins` list.
    """
    receipt = { "phase": "phase3", "sections": sections, "plugins": plugins, "manual_edits": self.manual_edits }
    print(json.dumps(receipt, indent = 2))


  def _extend_plugins(self, toml_text: str, template_text: str) -> tuple[str, str]:
    """
    Append the template's `[tool.mypy]` plugin entries to the consumer's existing `plugins` list.

    Notes:
      - A section without a `plugins` key is left to sub-key completion.
      - A `plugins` value that is not a list, or a list that cannot be extended in place, is
        left as written and a note naming the entries to add by hand joins `manual_edits`.

    Args:
      toml_text: Consumer document to extend.
      template_text: Template document supplying the plugin entries.

    Returns:
      A pair of the document and the outcome of the extension. The document is `toml_text` with the missing
      entries appended, or unchanged when none is missing or the list cannot be extended safely. The outcome
      is `extended`, `unchanged` (no list to extend or nothing missing), or `manual-edit`.
    """
    section = tomllib.loads(toml_text).get("tool", {}).get(self.PLUGINS_SECTION)

    # guard: without a `plugins` key, sub-key completion adds the whole template value
    if not isinstance(section, dict) or self.PLUGINS_KEY not in section:
      return toml_text, "unchanged"

    # the consumer's value as written; mypy also reads it as one comma-separated string whose entries count as listed
    current = section[self.PLUGINS_KEY]
    listed = [ entry.strip() for entry in current.split(",") ] if isinstance(current, str) else current

    # the shipped entries the consumer does not list yet
    absent = [
      entry for entry in tomllib.loads(template_text)["tool"][self.PLUGINS_SECTION][self.PLUGINS_KEY]
      if not isinstance(listed, list) or entry not in listed
    ]

    # guard: every shipped entry is already listed
    if not absent:
      return toml_text, "unchanged"

    # the hand edit to name whenever the list cannot be extended in place
    manual = f"[tool.{self.PLUGINS_SECTION}] {self.PLUGINS_KEY} — add {', '.join(map(json.dumps, absent))} by hand"

    # guard: only a list is extended in place; a string or any other value is the operator's to edit
    if not isinstance(current, list):
      self.manual_edits.append(manual)
      return toml_text, "manual-edit"

    # the edit must change nothing but the list, which must read as the old entries plus the new
    expected = tomllib.loads(toml_text)
    expected["tool"][self.PLUGINS_SECTION][self.PLUGINS_KEY] = current + absent
    edited = self._try_edit(
      toml_text, append_to_array(toml_text, self.PLUGINS_SECTION, self.PLUGINS_KEY, values = absent),
      expected.__eq__, manual,
    )
    return edited, "extended" if edited != toml_text else "manual-edit"


  def _try_edit(self, before: str, after: str, check: Callable[[dict], bool], manual: str) -> str:
    """
    Keep an edit only when it changed the document and the result parses to what was intended.

    Notes:
      - A rejected edit adds `manual` to `manual_edits`.

    Args:
      before: Document before the edit.
      after: Document after the edit.
      check: Predicate the parsed edited document must satisfy.
      manual: Description of the edit for the operator to make by hand.

    Returns:
      `after` when the edit is accepted, otherwise `before`.
    """
    try:
      accepted = after != before and check(tomllib.loads(after))
    # a parse error or a missing key both mean the edit did not land as intended
    except (tomllib.TOMLDecodeError, KeyError, TypeError):
      accepted = False

    # a rejected edit is never written; the operator is told what to do instead
    if not accepted:
      self.manual_edits.append(manual)
      return before
    return after


  @staticmethod
  def _verify_section_keys(top_name: str, keys: list[str], data: dict) -> bool:
    """
    Verify that a parsed document has a `[tool.<top_name>]` table carrying the given keys.

    Args:
      top_name: Name of the top-level tool section.
      keys: Keys the section must carry.
      data: Parsed TOML document.

    Returns:
      True when the section is a table holding every key.

    Raises:
      KeyError: The document has no `tool` table or no `[tool.<top_name>]` entry.
      TypeError: `tool` is not a table.
    """
    section = data["tool"][top_name]
    return isinstance(section, dict) and all(key in section for key in keys)


  @classmethod
  def _extract_section_block(cls, toml_text: str, top_name: str) -> str:
    """
    Extract a top-level `[tool.<top_name>]` TOML section and all its nested sub-headers verbatim.

    Comment lines directly above a `[...]` header, with no blank line between them and the header,
    belong to the section that header opens. The extracted block therefore starts with its own
    leading comment lines and never ends with the leading comment lines of the next section.

    Args:
      toml_text: Full TOML document to scan.
      top_name: Name of the top-level tool section to extract, with its nested sub-sections.

    Returns:
      The raw text lines of the matched section, stripped of trailing whitespace.
    """
    target_prefix = f"[tool.{top_name}"
    lines = toml_text.splitlines()
    leads = cls._map_header_leads(lines)
    out: list[str] = []
    in_section = False
    for index, line in enumerate(lines):
      # a header, or a comment line that leads one, flips in/out by whether that header matches the target prefix
      stripped = line.strip()
      header = leads.get(index, stripped if stripped.startswith("[") else None)
      if header is not None:
        in_section = header.startswith(target_prefix)
      if in_section:
        out.append(line)
    return "\n".join(out).rstrip()

  @staticmethod
  def _map_header_leads(lines: list[str]) -> dict[int, str]:
    """
    Map each comment line that leads a `[...]` header to that header.

    A comment line leads a header when it sits directly above it, with no blank line between
    the comment run and the header.

    Args:
      lines: The lines of a TOML document, in source order.

    Returns:
      A mapping of the index of each such comment line to the stripped header it leads.
    """
    # the comment lines directly above a header, with no blank line between, belong to that header
    leads: dict[int, str] = {}
    for index, line in enumerate(lines):
      stripped = line.strip()
      if not stripped.startswith("["):
        continue
      above = index - 1
      while above >= 0 and lines[above].strip().startswith("#"):
        leads[above] = stripped
        above -= 1
    return leads


  @classmethod
  def _extract_own_keys(cls, toml_text: str, top_name: str) -> dict[str, str]:
    """
    Map each key defined directly under `[tool.<top_name>]` to its raw source text, up to
    the first nested `[tool.<top_name>.*]` sub-table.

    Args:
      toml_text: Full TOML document to scan.
      top_name: Name of the top-level tool section whose own keys are extracted.

    Returns:
      An ordered mapping of key name to its raw text, including any multi-line array
      continuations. A leading comment or blank line ahead of the first key is dropped. The raw
      text of the last own key never takes in the leading comment of the next header.
    """
    header = f"[tool.{top_name}]"
    lines = toml_text.splitlines()
    leads = cls._map_header_leads(lines)
    out: dict[str, str] = {}
    in_section = False
    current_key: str | None = None
    current_lines: list[str] = []
    for index, line in enumerate(lines):
      stripped = line.strip()
      if stripped == header:
        in_section = True
        continue

      # lines before the header belong to other sections and are skipped
      if not in_section:
        continue

      # a nested sub-table or the next top-level section, or the comment that leads it, ends this section's own keys
      if stripped.startswith("[") or index in leads:
        break
      if match := cls._KEY_LINE.match(line):
        if current_key is not None:
          out[current_key] = "\n".join(current_lines).rstrip()
        current_key = match.group(1)
        current_lines = [ line ]
      elif current_key is not None:
        current_lines.append(line)
    if current_key is not None:
      out[current_key] = "\n".join(current_lines).rstrip()
    return out


  @classmethod
  def _insert_after_header(cls, toml_text: str, top_name: str, injected: str) -> str:
    """
    Splice raw key lines into a TOML document directly after a top-level tool section's
    header line.

    Args:
      toml_text: Full TOML document to splice into.
      top_name: Name of the top-level tool section whose header is the insertion point.
      injected: Raw key-line text to insert immediately after the header.

    Returns:
      `toml_text` with `injected` spliced in, or unchanged when the header is not found.
    """
    header = f"[tool.{top_name}]"
    lines = toml_text.splitlines(keepends = True)
    for idx, line in enumerate(lines):
      if line.strip() == header:
        insert_at = idx + 1
        return "".join(lines[:insert_at]) + injected + "\n" + "".join(lines[insert_at:])
    return toml_text


# ----------------------------------------------------------------------------------------
class Phase4Pch(BaseInstallPhase):
  """
  Install phase that probes for the PyCharm `inspect.sh` CLI tool and reports its availability.

  Attributes:
    READY: Status line of a host where the launcher was found, formatted with its path.
    MISSING: Status line of a host where no launcher was found.
  """

  # Status line of a host where the launcher was found; its first word is what the install skill reads
  READY = "pch-ready: inspect.sh found at {inspect_sh}"
  # Status line of a host where no launcher was found; its first word is what the install skill reads
  MISSING = ("pch-missing-inspect-sh: chk-py pch needs PyCharm — install PyCharm, or set PYCHARM_HOME "
             "(warn only).")

  def run(self) -> int:
    """
    Check whether the PyCharm launcher the inspection run can use is on this host and print one status line.

    Guarantees:
      - Reports ready exactly when the inspection run's own finder locates a launcher; an `inspect.sh` that
        finder does not look at never makes the phase ready.
      - The status line starts with `pch-ready:` when a launcher is found and with `pch-missing-inspect-sh:`
        when none is.

    Returns:
      0 always; absence of a launcher is a warning, not a failure.
    """

    # Contract:
    # The phase reports ready exactly when the inspection run's own finder locates a launcher, so the install,
    # the audit and `chk-py pch` MUST agree on one host; an `inspect.sh` that finder does not look at never
    # makes the phase ready. The status line starts with `pch-ready:` when a launcher is found and with
    # `pch-missing-inspect-sh:` when none is; the install skill gates the inspection settings on that first word.

    # the same finder the inspection run and the audit ask
    inspect_sh = pch.find_inspect_sh()
    print(self.MISSING if inspect_sh is None else self.READY.format(inspect_sh = inspect_sh))
    return 0


# ----------------------------------------------------------------------------------------
class Phase5Overlay(BaseInstallPhase):
  """
  Install phase that creates per-topic guideline overlay stub files under the
  consumer's `docs/guidelines/python/` directory.

  Guarantees:
    - Never overwrites an overlay file the consumer has already created for a topic.

  Attributes:
    TOPICS: Guideline topics that each get an overlay stub.

    target_dir: Consumer's overlay directory that receives the stub files.
  """

  TOPICS = ("coding", "documenting", "testing", "checking")


  def __init__(self, *, consumer_dir: Path) -> None:
    # the base keeps the consumer repository
    super().__init__(consumer_dir = consumer_dir)

    # where the overlay stubs land
    self.target_dir: Path = consumer_dir / "docs/guidelines/python"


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
    states: dict[str, str] = {}
    for topic in self.TOPICS:
      target = self.target_dir / f"{topic}_guidelines.md"

      # Contract:
      # An overlay file the consumer has already created for a topic is never overwritten
      # by this phase, regardless of its contents.

      # guard: never clobber a consumer-authored overlay
      if target.exists():
        states[target.name] = "unchanged"
        continue
      landed = self._write_verified(target, self.build_stub_content(topic).encode("utf-8"))
      states[target.name] = "installed" if landed else "failed"

    # the receipt names every overlay's outcome, and a failed write fails the phase
    print(json.dumps({ "phase": "phase5", "overlays": states }, indent = 2))
    return 1 if "failed" in states.values() else 0


  @classmethod
  def build_stub_content(cls, topic: str) -> str:
    """
    Compose the stub file body for the given topic.

    Guarantees:
      - Returns exactly the body `Phase5Overlay.run` writes as the topic's stub.
      - The text is byte-stable: stubs written by earlier installs are recognised only by equality with it.

    Args:
      topic: The guideline topic the stub is for.

    Returns:
      The exact text install writes as the topic's overlay stub: a markdown header and orientation comments.
    """

    # Contract:
    # The returned text is exactly the body `Phase5Overlay.run` writes as the topic's stub, and it stays
    # byte-stable. Stubs written by earlier installs are recognised only by equality with it, so a change
    # to the text makes every old stub read as consumer-authored content.

    # the header names the topic, the comments point at the canon
    return (
      f"# Project additions to {topic} guidelines\n"
      "\n"
      f"<!-- This file is read by lazy-python.* agents/skills after the canon. -->\n"
      f"<!-- Canon lives at ${{CLAUDE_PLUGIN_ROOT}}/references/lazy-python.{topic}-guidelines.md. -->\n"
      "<!-- Add project-specific deltas below; on conflict they override the canon. -->\n"
    )


# ----------------------------------------------------------------------------------------
class Phase6EnvSource(BaseInstallPhase):
  """
  Install phase that records `python.env_source` in the consumer's `lazy.settings.json`
  when the repo ships a recognised environment-bootstrap script.

  `python.env_source` names a shell script that `chk-py` / `tst-py` source after the venv is
  active, so a project that exports secret paths or provider credentials from its own wrapper
  keeps working under the plugin runners.

  Guarantees:
    - Never overwrites a `python.env_source` value already on record.
    - Auto-records a detected script only when exactly one candidate is found; multiple
      candidates are reported without being recorded.

  Notes:
    - The outcome is reported on stdout as a status word, followed by the recorded path, the candidate list or the
      failure reason when one applies; an explicit choice passed through `LAZY_PYTHON_ENV_SOURCE` is recorded in
      place of detection.
    - A settings file that cannot be read, or a settings write that does not land, is reported as
      `env-source-failed: <reason>` and fails the phase with exit 1.

  Attributes:
    CANDIDATES: Paths, relative to the repository root, of the scripts detection recognises.
    OVERRIDE_ENV: Environment variable that carries an explicit choice of script.

    settings: Path to the consumer's `.claude/lazy.settings.json` file.
  """

  CANDIDATES = ("cli/env", ".env.sh", "scripts/env.sh")
  OVERRIDE_ENV = "LAZY_PYTHON_ENV_SOURCE"


  def __init__(self, *, consumer_dir: Path) -> None:
    # the base keeps the consumer repository
    super().__init__(consumer_dir = consumer_dir)

    # the consumer's tracked settings file
    self.settings: Path = consumer_dir / SETTINGS_REL


  def run(self) -> int:
    """
    Record the environment-source script in the consumer's settings and print an outcome word.

    Guarantees:
      - Once `python.env_source` is recorded, a later install run never overwrites it.
      - `python.env_source` is auto-recorded only when detection finds exactly one candidate script; multiple
        candidates are reported and never auto-recorded.

    Notes:
      - Prints one status word to stdout: `env-source-already-set`, `env-source-no-candidate`,
        `env-source-multiple: <candidates>`, `env-source-recorded: <path>` or `env-source-failed: <reason>`.
      - Writes the consumer's settings file only when a value is recorded.

    Returns:
      0 when the value was recorded or nothing had to be written; 1 when the settings file cannot be read or the
      write did not land.
    """

    # Contract:
    # Once `python.env_source` is recorded, a later install run never overwrites it,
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
      data = self._load()
    except (OSError, ValueError) as error:
      print(f"env-source-failed: {SETTINGS_REL} cannot be read ({error})")
      return 1

    # guard: a recorded value is authoritative — never overwrite it
    if self._has_env_source(data):
      print("env-source-already-set")
      return 0

    # an explicit choice made by the operator outranks anything auto-detection would find
    override = os.environ.get(self.OVERRIDE_ENV)

    # the skill passes an explicit choice back when it disambiguated multiple candidates; it is recorded as given
    if override:
      return self._record(data, override)

    # auto-detection: probe the conventional bootstrap-script locations
    found = [ candidate for candidate in self.CANDIDATES if (self.consumer_dir / candidate).is_file() ]

    # guard: nothing to offer — leave settings untouched
    if not found:
      print("env-source-no-candidate")
      return 0

    # a single candidate is unambiguous and is recorded as found
    if len(found) == 1:
      return self._record(data, found[0])

    # Contract:
    # `python.env_source` is auto-recorded only when detection finds exactly one candidate
    # script; multiple candidates are reported and never auto-recorded.

    # report the ambiguity without recording any of the candidates
    print("env-source-multiple: " + ",".join(found))
    return 0


  @staticmethod
  def _has_env_source(data: dict) -> bool:
    """
    Report whether an `env_source` key is present under the `python` section.

    Args:
      data: The parsed settings mapping.

    Returns:
      True when the section carries an `env_source` key (any value), otherwise False.
    """
    section = data.get("python")
    return isinstance(section, dict) and "env_source" in section


  def _load(self) -> dict:
    """
    Read the consumer's tracked settings file, tolerating an absent or empty file.

    Returns:
      The parsed settings mapping, or an empty mapping when the file is missing or blank.

    Raises:
      OSError: The settings file cannot be read.
      ValueError: The settings file is not valid UTF-8 JSON, or its top level is not an object.
    """
    # guard: absent settings file → empty mapping (first-write path)
    if not self.settings.exists():
      return {}
    data = json.loads(self.settings.read_text(encoding = "utf-8") or "{}")

    # guard: settings of another shape have no section to record into
    if not isinstance(data, dict):
      raise ValueError("the top level is not an object")
    return data


  def _record(self, data: dict, path: str) -> int:
    """
    Persist `path` as `python.env_source`, leaving every other section as it is.

    Notes:
      - Prints `env-source-recorded: <path>` when the write landed, `env-source-failed: <reason>` when it did not.

    Args:
      data: The already-loaded settings mapping; the value is recorded into it and the whole mapping is written.
      path: Repo-relative (or absolute) path to the environment-bootstrap script to record.

    Returns:
      0 when the value was recorded, 1 when the write did not land.
    """
    section = data.get("python")

    # guard: a missing or non-mapping python section starts from an empty one
    if not isinstance(section, dict):
      section = {}
    section["env_source"] = path
    data["python"] = section

    # guard: a write that did not land is reported failed and fails the phase
    if not self._write_verified(self.settings, ( json.dumps(data, indent = 2) + "\n" ).encode("utf-8")):
      print(f"env-source-failed: {SETTINGS_REL} could not be written")
      return 1
    print(f"env-source-recorded: {path}")
    return 0


# ----------------------------------------------------------------------------------------
class Phase7Expert(BaseInstallPhase):
  """
  Install phase that registers the code-reviewer agent as an expert in the consumer's
  `lazy.settings.json`, so the review phase is dispatchable from the expert runtime as well
  as from the check pipeline.

  Guarantees:
    - Refreshing an existing expert entry touches only its install-managed fields (`agent`,
      `aspects`); every other field, including operator-set ones, is left untouched.
    - Registering or refreshing the entry never alters any other expert or top-level
      section of the settings file.

  Notes:
    - The outcome is reported on stdout as a status word: `expert-registered`, `expert-refreshed`,
      `expert-already-registered` or `expert-failed`. A settings file that cannot be read, or a settings write
      that does not land, is reported as `expert-failed: <reason>` and fails the phase with exit 1.

  Attributes:
    EXPERT_KEY: Key of the reviewer's entry inside the experts section.
    EXPERT_ENTRY: Shipped form of the reviewer's entry.
    MANAGED_FIELDS: Entry fields the install owns and corrects whenever they drift.

    settings: Path to the consumer's `.claude/lazy.settings.json` file.
  """

  EXPERT_KEY = "python.code-reviewer"
  # The reviewer is a mechanical expert: a file list in, findings out, no state carried between
  # dispatches. An aspect is prompt text prepended to every job, so one here is paid for on every
  # review and repaid on none. `aspects` stays install-managed, so a consumer carrying the memory
  # aspect from an earlier release has it removed on the next install run.
  EXPERT_ENTRY: dict[str, str | list[str] | dict[str, str]] = {
    "agent": "lazycortex-python:lazy-python.code-reviewer",
    "aspects": [],
    "git_author": {
      "name": "Python Code Reviewer",
      "email": "python.code-reviewer@bot.invalid",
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
  MANAGED_FIELDS = ("agent", "aspects")


  def __init__(self, *, consumer_dir: Path) -> None:
    # the base keeps the consumer repository
    super().__init__(consumer_dir = consumer_dir)

    # the consumer's tracked settings file
    self.settings: Path = consumer_dir / SETTINGS_REL


  def run(self) -> int:
    """
    Ensure the reviewer expert entry exists and its install-managed fields are current.

    Guarantees:
      - Registering or refreshing the entry never alters any other expert entry or any other top-level section
        of the settings file; both are carried through unchanged.
      - Refreshing an existing entry rewrites only its install-managed fields (`agent`, `aspects`); every other
        field on the entry, including operator-set ones, is left exactly as recorded.

    Notes:
      - Prints one status word to stdout: `expert-registered: <key>`, `expert-refreshed: <key>`,
        `expert-already-registered` or `expert-failed: <reason>`.
      - Writes the consumer's settings file only when the entry is registered or refreshed.

    Returns:
      0 when the entry is registered, refreshed or already whole; 1 when the settings file cannot be read or the
      write did not land.
    """

    # Contract:
    # Registering or refreshing the reviewer expert entry never alters any other expert
    # entry or any other top-level section of the settings file; both are carried through
    # unchanged.

    # guard: settings that cannot be read are never written over
    try:
      data = self._load()
    except (OSError, ValueError) as error:
      print(f"expert-failed: {SETTINGS_REL} cannot be read ({error})")
      return 1
    experts = data.get("experts")

    # guard: a settings file with no experts section yet starts from an empty mapping
    if not isinstance(experts, dict):
      experts = {}

    # no entry on record yet — register a full copy of the template
    if self.EXPERT_KEY not in experts:
      experts[self.EXPERT_KEY] = dict(self.EXPERT_ENTRY)
      data["experts"] = experts
      return self._write(data, f"expert-registered: {self.EXPERT_KEY}")

    # an entry on record is compared field-by-field against the shipped form, not accepted whole
    entry = experts[self.EXPERT_KEY]

    # guard: a malformed existing entry (not a mapping) is replaced by a fresh one to refresh into
    if not isinstance(entry, dict):
      entry = {}

    # guard: every install-managed field already matches the shipped form — nothing to refresh
    if all(entry.get(field) == self.EXPERT_ENTRY[field] for field in self.MANAGED_FIELDS):
      print("expert-already-registered")
      return 0

    # Contract:
    # Refreshing an existing expert entry rewrites only its install-managed fields
    # (`agent`, `aspects`); every other field on the entry, including operator-set ones,
    # is left exactly as recorded.

    # correct only the plugin-owned fields; every other field (operator's own) stays as recorded
    for field in self.MANAGED_FIELDS:
      entry[field] = self.EXPERT_ENTRY[field]
    experts[self.EXPERT_KEY] = entry
    data["experts"] = experts
    return self._write(data, f"expert-refreshed: {self.EXPERT_KEY}")


  def _load(self) -> dict:
    """
    Read the consumer's tracked settings file, tolerating an absent or empty file.

    Returns:
      The parsed settings mapping, or an empty mapping when the file is missing or blank.

    Raises:
      OSError: The settings file cannot be read.
      ValueError: The settings file is not valid UTF-8 JSON, or its top level is not an object.
    """
    # guard: absent settings file → empty mapping (first-write path)
    if not self.settings.exists():
      return {}
    data = json.loads(self.settings.read_text(encoding = "utf-8") or "{}")

    # guard: settings of another shape have no section to record into
    if not isinstance(data, dict):
      raise ValueError("the top level is not an object")
    return data


  def _write(self, data: dict, outcome: str) -> int:
    """
    Persist `data` as the consumer's tracked settings file and print the outcome word.

    Notes:
      - Prints `outcome` when the write landed, `expert-failed: <reason>` when it did not.

    Args:
      data: The full settings mapping to write.
      outcome: The outcome word printed when the write landed.

    Returns:
      0 when the write landed, 1 when it did not.
    """

    # guard: a write that did not land is reported failed and fails the phase
    if not self._write_verified(self.settings, ( json.dumps(data, indent = 2) + "\n" ).encode("utf-8")):
      print(f"expert-failed: {SETTINGS_REL} could not be written")
      return 1
    print(outcome)
    return 0


# ----------------------------------------------------------------------------------------
class Phase8VenvRefresh(BaseInstallPhase):
  """
  Install phase that brings the project venv, and the venv of this host's daemon checkout, up to date.

  Responsibilities:
    - Configure the consumer's target venv when it is missing or stale, and leave a fresh one untouched.
    - Find the checkout this host's runtime daemon runs in, from the repository's daemon gate, and do the same for
      its venv when that venv is a different one.
    - Print one JSON receipt naming the outcome for both, with the failure output of any refresh that failed.

  Guarantees:
    - A venv is fresh by the runners' own rule: the checker tools are present and its stamp matches the current
      requirement inputs; a fresh venv is never changed.
    - A failed refresh, and a daemon checkout that cannot be determined, are reported in the receipt and make the
      phase exit 1; neither is ever dropped.

  Attributes:
    K_PROJECT: Receipt key of the project section.
    K_DAEMON: Receipt key of the daemon section.
    K_ROOT: Receipt key of the section's root directory.
    K_VENV: Receipt key of the section's venv.
    K_STATE: Receipt key of the section's outcome.
    K_DETAIL: Receipt key of the section's failure output.
    K_GATE: Receipt key of the daemon gate verdict.
    K_CHECKOUT: Receipt key of the daemon checkout.
    STATE_FRESH: Outcome token for a venv found fresh.
    STATE_CONFIGURED: Outcome token for a venv configured now.
    STATE_FAILED: Outcome token for a venv that could not be configured.
    STATE_SHARED: Daemon outcome token for a venv that is the project's own.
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
  """

  # Receipt keys: the two sections and their fields
  K_PROJECT, K_DAEMON = "project", "daemon"
  K_ROOT, K_VENV, K_STATE, K_DETAIL, K_GATE, K_CHECKOUT = "root", "venv", "state", "detail", "gate", "checkout"
  # Refresh outcomes: the venv was fresh, was configured now, or could not be configured
  STATE_FRESH, STATE_CONFIGURED, STATE_FAILED = "fresh", "configured", "failed"
  # Daemon outcomes besides a refresh: the venv is the project's own, the checkout is gone, the daemon runs in this
  # checkout, or no daemon checkout on this host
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


  @staticmethod
  def _find_target_venv(checkout: Path) -> Path:
    """
    Name the venv a checkout's runners use.

    Args:
      checkout: Root of the checkout.

    Returns:
      The checkout's target venv, resolved; the conventional `.venv` at the checkout root when its `pyproject.toml`
      cannot be read.
    """
    # guard: an unreadable pyproject.toml is cfg's to report; the default place stands for the name meanwhile
    try:
      return VenvSpec(project_dir = checkout).target_venv().resolve()
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError):
      return (checkout / ".venv").resolve()


  def _refresh(self, checkout: Path) -> tuple[str, str]:
    """
    Bring one checkout's venv up to date by the same rule the project's runners apply.

    Notes:
      - Configures the venv when it is missing or stale; a fresh venv is left untouched.

    Args:
      checkout: Root of the checkout whose venv is refreshed.

    Returns:
      The outcome, `fresh`, `configured` or `failed`, and the failure output (empty unless it failed).
    """
    # cfg resolves its project from the repo-root variable, never from a session's project directory
    env = { key: value for key, value in os.environ.items() if key != self.ENV_PROJECT_DIR }
    env[self.ENV_REPO_ROOT] = str(checkout)

    # guard: a cfg that cannot be started is a failed refresh, reported with the reason
    try:
      # waiver: the shell runner and cfg's own flag, not reusable domain keys
      done = subprocess.run([ "bash", str(_BIN / "cfg"), "--if-stale" ], cwd = checkout, env = env,
                            capture_output = True, text = True, check = False)
    except OSError as error:
      return self.STATE_FAILED, str(error)

    # cfg names the outcome on its last stdout line
    answer = done.stdout.strip().splitlines()[-1:]

    # guard: a non-zero exit or any other answer is a failure, reported with cfg's stderr
    if done.returncode != 0 or answer not in ( [ self.STATE_FRESH ], [ self.STATE_CONFIGURED ] ):
      return self.STATE_FAILED, done.stderr.strip()
    return answer[0], ""


  def _refresh_daemon(self, own_venv: Path) -> dict[str, str | None]:
    """
    Refresh the venv of this host's daemon checkout when it differs from the project's own.

    Notes:
      - A daemon checkout that is not on disk is reported, never created.

    Args:
      own_venv: The project's own target venv, already refreshed.

    Returns:
      The daemon section of the receipt: the gate verdict, the checkout, its venv, the outcome and the failure
      detail.
    """
    section: dict[str, str | None] = { self.K_GATE: None, self.K_CHECKOUT: None, self.K_VENV: None,
                                       self.K_STATE: self.STATE_FAILED, self.K_DETAIL: "" }

    # guard: without the core CLI's answer the daemon checkout cannot be determined, and that is reported
    try:
      core, _stage = python_locator.plugin_root(self.CORE_PLUGIN, self.consumer_dir,
                                                sibling_base = PLUGIN_ROOT.parent)
      done = subprocess.run(
          [ sys.executable, str(core / self.CORE_CLI_REL), *self.GATE_ARGV, str(self.consumer_dir) ],
          capture_output = True, text = True, check = False)
      gate = json.loads(done.stdout) if done.returncode == 0 else None
    except (python_locator.PluginNotFoundError, OSError, ValueError) as error:
      section[self.K_DETAIL] = str(error)
      return section

    # guard: a refused or unreadable answer names no checkout; the verb's own output is the report
    if not isinstance(gate, dict):
      section[self.K_DETAIL] = done.stderr.strip() or done.stdout.strip()
      return section

    # the gate verdict the rest of the decision rests on
    section[self.K_GATE] = gate.get(self.GATE_STATE)

    # the daemon runs in this very checkout, whose venv was refreshed already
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

    # a venv the project shares with the daemon checkout was refreshed already
    venv = self._find_target_venv(checkout)
    section[self.K_VENV] = str(venv)
    if venv == own_venv:
      section[self.K_STATE] = self.STATE_SHARED
      return section

    # the daemon checkout's own venv, refreshed the same way
    section[self.K_STATE], section[self.K_DETAIL] = self._refresh(checkout)
    return section


  def run(self) -> int:
    """
    Bring the project venv and the daemon checkout's venv up to date.

    Guarantees:
      - A venv that is fresh by the runners' own rule (checker tools present, stamp matching the current
        requirement inputs) is never changed.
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
    # A venv that is fresh by the runners' own rule (checker tools present, stamp matching the current requirement
    # inputs) MUST never be changed.

    # Contract:
    # A failed refresh, and a daemon checkout that cannot be determined, MUST appear in the receipt with their own
    # output and make the phase exit 1; neither is ever dropped. The install skill reads the exit code as the step's
    # outcome.

    # the project's own venv first
    own_venv = self._find_target_venv(self.consumer_dir)
    state, detail = self._refresh(self.consumer_dir)
    project = { self.K_ROOT: str(self.consumer_dir), self.K_VENV: str(own_venv), self.K_STATE: state,
                self.K_DETAIL: detail }

    # then the daemon checkout this host's gate names
    daemon = self._refresh_daemon(own_venv)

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
  if len(sys.argv) < 3:
    print(f"usage: {sys.argv[0]} phase<N> <consumer_repo_dir> [--outside-git]", file = sys.stderr)
    return 2

  # the first argument picks which install phase runs
  phase = sys.argv[1]

  # every phase name the install skill may dispatch, mapped to its runner
  phases: dict[str, type[BaseInstallPhase]] = {
    "phase1": Phase1MirrorRules,
    "phase2": Phase2Wrappers,
    "phase2b": HomeWrappersPhase,
    "phase3": Phase3Pyproject,
    "phase4": Phase4Pch,
    "phase5": Phase5Overlay,
    "phase6": Phase6EnvSource,
    "phase7": Phase7Expert,
    "phase8": Phase8VenvRefresh,
  }

  # guard: an unknown phase name is a usage error, not a phase to run
  if (handler := phases.get(phase)) is None:
    print(f"unknown phase: {phase!r}; supported: {sorted(phases)}", file = sys.stderr)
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
