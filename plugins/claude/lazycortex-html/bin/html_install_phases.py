#!/usr/bin/env python3
"""
Install phases of the lazycortex-html plugin.

CLI: `html_install_phases.py <phase> <repo-root>` runs one named phase against a consumer repository and prints
one JSON receipt line. Every phase is idempotent and safe to re-run.
"""

from __future__ import annotations

from typing import Protocol, TypeAlias

import json
import os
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
# pylint: disable-next=import-error,wrong-import-position
from djl import (  # noqa: E402
  DJLINT_VERSION,
  DjlintLocator,
)


# A value of a settings file.
_Json: TypeAlias = dict | list | str | float | bool | None

# The plugin tree this file ships in: the parent of its `bin/`.
PLUGIN_ROOT = _BIN.parent

# Where the plugin keeps its rules, and where a consumer keeps the mirrors of them.
RULES_REL = Path("rules")
RULES_TARGET_REL = Path(".claude") / "rules"
RULE_SUFFIX = ".md"

# The files install deploys into a consumer's `cli/`: the source inside the plugin, and the name of the copy.
CLI_REL = Path("cli")
WRAPPER_NAME = "chk-html"
LOCATOR_NAME = "lazy_html_locator.py"
WRAPPER_SOURCE_REL = Path("templates") / "chk-wrapper.sh"
LOCATOR_SOURCE_REL = Path("bin") / "html_locator.py"
CLI_FILES = ( ( WRAPPER_SOURCE_REL, WRAPPER_NAME ), ( LOCATOR_SOURCE_REL, LOCATOR_NAME ) )

# The launcher a person types: its source inside the plugin, and where it lands under the home directory.
HOME_WRAPPER_SOURCE_REL = Path("templates") / "chk-home-wrapper.sh"
HOME_BIN_REL = Path(".local") / "bin"

# The mode of the launcher: the only file the plugin marks executable.
_HOME_WRAPPER_MODE = 0o755

# The environment variable that names the home directory.
_HOME_ENV = "HOME"

# Where a consumer keeps its overlay guidelines, and each overlay: its file, its topic and the canon it refines.
OVERLAYS_REL = Path("docs") / "guidelines" / "html"
OVERLAYS = (
  ( "markup_guidelines.md", "markup guidelines", "lazy-html.markup-guidelines.md" ),
  ( "css_guidelines.md", "CSS guidelines", "lazy-html.css-guidelines.md" ),
)

# The header every overlay opens with, before its topic.
OVERLAY_HEADER = "# Project additions to "

# Encoding of an overlay stub.
_ENCODING = "utf-8"

# The states of a file a phase handles.
STATE_INSTALLED = "installed"
STATE_UNCHANGED = "unchanged"
STATE_REFRESHED = "refreshed"
STATE_FAILED = "failed"

# The state of an expert entry the phase added.
STATE_REGISTERED = "registered"

# The states of the djLint probe, and the state of a djLint the phase installed.
DJLINT_ON_PATH = "path"
DJLINT_VIA_UVX = "uvx"
DJLINT_MISSING = "missing"
DJLINT_INSTALLED = "installed"

# The installer of the pinned djLint: its program, the arguments in front of the requirement, and the package.
_UV = "uv"
_UV_INSTALL = ( "tool", "install" )
_DJLINT_PACKAGE = "djlint"

# How long the installer may run, in seconds: it downloads the linter and what it depends on.
_INSTALL_TIMEOUT_SEC = 600

# The environment variable of protected mode, and the values that leave it off.
_PROTECTED_ENV = "LAZYCORTEX_PROTECTED"
_PROTECTED_OFF = ( "", "0" )

# The settings file of a consumer, and the section that registers experts.
SETTINGS_REL = Path(".claude") / "lazy.settings.json"
SETTINGS_EXPERTS = "experts"

# The reviewer expert: its key, the agent it runs, and where the plugin keeps its agents.
EXPERT_KEY = "html.code-reviewer"
AGENT_PREFIX = "lazycortex-html:"
EXPERT_AGENT = AGENT_PREFIX + "lazy-html.code-reviewer"
AGENTS_REL = Path("agents")
AGENT_SUFFIX = ".md"

# Fields of an expert entry.
EXPERT_FIELD_AGENT = "agent"
_EXPERT_FIELD_ASPECTS = "aspects"
_EXPERT_FIELD_AUTHOR = "git_author"

# The fields of the entry the plugin owns, with their shipped values: the reviewer takes a file list and gives
# findings, so it runs with no aspect.
_EXPERT_MANAGED: dict[str, _Json] = { EXPERT_FIELD_AGENT: EXPERT_AGENT, _EXPERT_FIELD_ASPECTS: [] }

# The identity the reviewer commits under, seeded when the entry is first registered and the operator's afterwards.
_EXPERT_AUTHOR: dict[str, _Json] = { "name": "HTML Code Reviewer", "email": "html.code-reviewer@bot.invalid" }

# Indentation of the settings file as the phase writes it.
_SETTINGS_INDENT = 2

# Names of the phases.
_PHASE_RULES = "rules"
_PHASE_WRAPPERS = "wrappers"
_PHASE_HOME_WRAPPER = "home-wrapper"
_PHASE_OVERLAYS = "overlays"
_PHASE_DJLINT = "djlint"
_PHASE_EXPERT = "expert"

# Keys of a receipt.
_KEY_PHASE = "phase"
_KEY_RULES = "rules"
_KEY_WRAPPERS = "wrappers"
_KEY_OVERLAYS = "overlays"
_KEY_STATE = "state"
_KEY_VERSION = "version"
_KEY_EXPERT = "expert"

# Exit codes: a phase that did its work, one whose write did not verify, and a wrong command line.
_EXIT_OK = 0
_EXIT_FAILED = 1
_EXIT_USAGE = 2

# How many arguments the command line takes: the phase and the repository root.
_ARG_COUNT = 2


# ----------------------------------------------------------------------------------------
class _InstallPhase(Protocol):
  """
  Protocol for one install phase.

  Performs one idempotent install step against a consumer repository and reports its outcome as an exit code.
  """

  # waiver: Protocol type-stubs (`...` body) need no docstring; adding one re-trips pcf D1.
  # pylint: disable=missing-function-docstring  # Protocol type-stubs carry no docstrings

  def __init__(self, *, consumer_dir: Path) -> None: ...

  def run(self) -> int: ...


# ----------------------------------------------------------------------------------------
class FileMirror:
  """
  Mirror of shipped files in a consumer's tree.

  Brings a file the plugin owns to the shipped bytes and says what it took.
  """

  @staticmethod
  def sync_bytes(body: bytes, target: Path) -> str:
    """
    Bring a target file to the shipped bytes.

    Guarantees:
      - A target that already holds the shipped bytes is never written.
      - A write is reported as `installed` or `refreshed` only after the target was read back and found to hold the
        shipped bytes; a write that fails or does not verify is reported as `failed`.

    Notes:
      - Creates the directory of the target and writes the target.

    Args:
      body: Bytes of the shipped file.
      target: File to bring to those bytes.

    Returns:
      `installed` for a target that was absent, `unchanged` for one already identical, `refreshed` for one that
      differed, `failed` when the write did not land.
    """

    # Contract:
    # A target that already holds the shipped bytes is NEVER written. A write is reported as `installed`
    # or `refreshed` only after the target was read back and found to hold the shipped bytes; a write that
    # fails or does not verify is reported as `failed`.

    # an absent target is installed, a differing one refreshed, an identical one left as it is
    try:
      if not target.exists():
        state = STATE_INSTALLED
      elif target.read_bytes() == body:
        return STATE_UNCHANGED
      else:
        state = STATE_REFRESHED

      # the write is an outcome only once the target holds the shipped bytes
      target.parent.mkdir(parents = True, exist_ok = True)
      target.write_bytes(body)
      return state if target.read_bytes() == body else STATE_FAILED
    # a target that cannot be read or written did not take the shipped bytes
    except OSError:
      return STATE_FAILED

  @staticmethod
  def print_receipt(phase: str, key: str, states: dict[str, str]) -> int:
    """
    Print the receipt of a phase that handles files and tell its exit code.

    Notes:
      - Writes one JSON line to standard output.

    Args:
      phase: Name of the phase.
      key: Key the states are reported under.
      states: State of each file the phase handled, by its name.

    Returns:
      1 when a file is `failed`, 0 otherwise.
    """

    # one line names the outcome of every file; an unverified write decides the exit code
    print(json.dumps({ _KEY_PHASE: phase, key: states }))
    return _EXIT_FAILED if STATE_FAILED in states.values() else _EXIT_OK


# ----------------------------------------------------------------------------------------
class RulesPhase:
  """
  Install phase that mirrors the plugin's rules into the consumer's `.claude/rules/`.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the phase for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository the rules are mirrored into
    self.consumer_dir: Path = consumer_dir

  def run(self) -> int:
    """
    Mirror every shipped rule into the consumer's rules directory.

    Guarantees:
      - Only the rules the plugin ships are written; any other file of the consumer's rules directory is left
        untouched.

    Notes:
      - Writes rule files and prints one JSON receipt line to standard output.

    Returns:
      0 when every rule is in place, 1 when a write did not verify.

    Raises:
      OSError: If the plugin's rules directory or a shipped rule cannot be read.
    """

    # Contract:
    # Only the rules the plugin ships are written; any other file of the consumer's rules directory is
    # left untouched.

    # every shipped rule goes to the file of the same name
    source_dir = PLUGIN_ROOT / RULES_REL
    target_dir = self.consumer_dir / RULES_TARGET_REL
    states = {
      name: FileMirror.sync_bytes((source_dir / name).read_bytes(), target_dir / name)
      for name in sorted(os.listdir(source_dir)) if name.endswith(RULE_SUFFIX)
    }
    return FileMirror.print_receipt(_PHASE_RULES, _KEY_RULES, states)


# ----------------------------------------------------------------------------------------
class WrappersPhase:
  """
  Install phase that deploys the `chk-html` wrapper and the plugin locator it runs into the consumer's `cli/`.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the phase for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository the wrapper is deployed into
    self.consumer_dir: Path = consumer_dir

  def run(self) -> int:
    """
    Deploy the wrapper and the locator, each a verbatim copy of its shipped source.

    Notes:
      - Writes the two files and prints one JSON receipt line to standard output.

    Returns:
      0 when both copies are in place, 1 when a write did not verify.

    Raises:
      OSError: If a shipped source cannot be read.
    """

    # bytes, not text, so no host turns LF into CRLF: bash rejects a CRLF script
    states = {
      name: FileMirror.sync_bytes((PLUGIN_ROOT / source_rel).read_bytes(), self.consumer_dir / CLI_REL / name)
      for source_rel, name in CLI_FILES
    }
    return FileMirror.print_receipt(_PHASE_WRAPPERS, _KEY_WRAPPERS, states)


# ----------------------------------------------------------------------------------------
class HomeWrapperPhase:
  """
  Install phase that writes the `chk-html` launcher into `~/.local/bin`.

  The launcher is the only file the plugin marks executable: it lives outside every repository, so no git client
  can strip the bit.

  Attributes:
    consumer_dir: Root of the consumer repository.
    target_dir: Directory that receives the launcher.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the phase.

    Args:
      consumer_dir: Root of the consumer repository, which the launcher does not depend on.
    """

    # the launcher installs to a place that does not depend on the repository
    self.consumer_dir: Path = consumer_dir

    # `HOME` outranks the platform home directory, so the launcher lands where the invoking shell looks
    self.target_dir: Path = Path(os.environ.get(_HOME_ENV) or Path.home()) / HOME_BIN_REL

  def run(self) -> int:
    """
    Write the launcher and mark it executable.

    Guarantees:
      - The executable mode is set on every run that leaves the launcher in place, whether or not the content was
        written, so a launcher whose mode was changed is corrected without a content change.
      - A launcher whose mode cannot be set is reported as `failed`.

    Notes:
      - Writes the launcher, changes its mode and prints one JSON receipt line to standard output.

    Returns:
      0 when the launcher is in place and executable, 1 when the write did not verify or the mode could not be set.

    Raises:
      OSError: If the shipped launcher cannot be read.
    """

    # the launcher is a verbatim copy of its shipped source
    target = self.target_dir / WRAPPER_NAME
    state = FileMirror.sync_bytes((PLUGIN_ROOT / HOME_WRAPPER_SOURCE_REL).read_bytes(), target)

    # Contract:
    # The executable mode is set on every run that leaves the launcher in place, whether or not the content
    # was written, so a launcher whose mode was changed is corrected without a content change. A launcher
    # whose mode cannot be set is reported as `failed`.

    # the mode is set whenever the launcher is there; one that cannot take it is not usable
    if state != STATE_FAILED:
      try:
        target.chmod(_HOME_WRAPPER_MODE)
      except OSError:
        state = STATE_FAILED
    return FileMirror.print_receipt(_PHASE_HOME_WRAPPER, _KEY_WRAPPERS, { WRAPPER_NAME: state })


# ----------------------------------------------------------------------------------------
class OverlaysPhase:
  """
  Install phase that scaffolds the overlay guideline stubs under the consumer's `docs/guidelines/html/`.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the phase for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository the stubs are written into
    self.consumer_dir: Path = consumer_dir

  def run(self) -> int:
    """
    Write the stub of every overlay that is absent.

    Guarantees:
      - An overlay file that already exists is never written, whatever it holds.

    Notes:
      - Writes the absent stubs and prints one JSON receipt line to standard output.

    Returns:
      0 when every overlay is in place, 1 when a stub could not be written.

    Raises:
      OSError: If whether an overlay file exists cannot be told.
    """

    # Contract:
    # An overlay file that already exists is NEVER written, whatever it holds: the overlay is the
    # consumer's own.

    # each overlay gets its stub unless the consumer already has the file
    states: dict[str, str] = {}
    for name, topic, canon in OVERLAYS:
      target = self.consumer_dir / OVERLAYS_REL / name
      states[name] = STATE_UNCHANGED
      if not target.exists():
        states[name] = FileMirror.sync_bytes(self.build_stub(topic, canon).encode(_ENCODING), target)
    return FileMirror.print_receipt(_PHASE_OVERLAYS, _KEY_OVERLAYS, states)

  @staticmethod
  def build_stub(topic: str, canon: str) -> str:
    """
    Compose the stub of an overlay.

    Args:
      topic: Topic of the overlay, as its header names it.
      canon: File name of the canon reference the overlay refines.

    Returns:
      The text of the stub: the header and one sentence that says what the file is.
    """

    return (
      f"{OVERLAY_HEADER}{topic}\n"
      "\n"
      f"This file refines `{canon}`, the canon the lazycortex-html plugin ships, and is read after it.\n"
    )


# ----------------------------------------------------------------------------------------
class DjlintPhase:
  """
  Install phase that makes the pinned djLint a program on `PATH` and reports how it would run.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the phase.

    Args:
      consumer_dir: Root of the consumer repository, which the phase does not depend on.
    """

    # the phase looks at the machine, not at the repository
    self.consumer_dir: Path = consumer_dir

  def run(self) -> int:
    """
    Install the pinned djLint when it is not on `PATH`, and print how it would run.

    Guarantees:
      - With a `djlint` at the pinned version on `PATH`, nothing is installed.
      - In protected mode nothing is installed, whatever the machine holds.

    Notes:
      - Runs the probe of the `djl` phase, may run `uv tool install` for the pinned version,
        writes the failure of an install to standard error, and prints one JSON receipt line to standard output.

    Returns:
      0 in every state: a djLint that is missing or could not be installed is reported, not a failed install.
    """

    # Contract:
    # With a `djlint` at the pinned version on `PATH`, nothing is installed. In protected mode nothing is
    # installed, whatever the machine holds.

    # Domain(htmltool.lint-pipeline):
    # # How the pinned linter reaches the machine
    # Installing the markup tooling makes the pinned version of the external linter a program of the
    # machine, so a check run starts it directly instead of fetching it. The install happens only when the
    # pinned version is not already there and the machine has the tool installer; a machine in protected
    # mode is only looked at. The outcome is one of four: the pinned version was already there, it was
    # installed now, it is still fetched on demand by the runner, or nothing can run it.

    # how the linter would run before anything is installed
    state = self.probe_state()

    # an install counts only when the pinned linter is on PATH afterwards
    if state != DJLINT_ON_PATH and self._install() and self.probe_state() == DJLINT_ON_PATH:
      state = DJLINT_INSTALLED

    # one line names the outcome and the pin
    print(json.dumps({ _KEY_PHASE: _PHASE_DJLINT, _KEY_STATE: state, _KEY_VERSION: DJLINT_VERSION }))
    return _EXIT_OK

  @staticmethod
  def is_protected() -> bool:
    """
    Tell whether protected mode is on.

    Notes:
      - Reads the process environment.

    Returns:
      True when `LAZYCORTEX_PROTECTED` is set to anything but an empty value or `0`.
    """

    return os.environ.get(_PROTECTED_ENV, "") not in _PROTECTED_OFF

  def _install(self) -> bool:
    """
    Install the pinned djLint as a tool of the user.

    Notes:
      - Runs `uv tool install` for the pinned version, waits for it to end, and writes the failure of a run to
        standard error.
      - Gives up on an installer that does not end within a fixed timeout.

    Returns:
      True when the installer ran and succeeded; False in protected mode, without `uv` on `PATH`, and when the
      installer could not be started, did not finish in time or failed.
    """

    # guard: protected mode installs nothing
    if self.is_protected():
      return False

    # guard: without the installer nothing can be installed
    if (installer := shutil.which(_UV)) is None:
      return False

    # the installer places the linter in the tool directory of the user
    try:
      result = subprocess.run([ installer, *_UV_INSTALL, f"{_DJLINT_PACKAGE}=={DJLINT_VERSION}" ],
                              capture_output = True, text = True, check = False, timeout = _INSTALL_TIMEOUT_SEC)
    # an installer that cannot be started or does not end installed nothing
    except (OSError, subprocess.SubprocessError) as error:
      sys.stderr.write(f"html_install_phases.py: {_UV} did not install {_DJLINT_PACKAGE}: {error}\n")
      return False

    # a failed install is reported in the installer's own words
    if result.returncode != 0:
      sys.stderr.write(result.stderr)
      return False
    return True

  @staticmethod
  def probe_state() -> str:
    """
    Tell how the pinned djLint would run on this machine.

    Notes:
      - Runs the probe of the `djl` phase.

    Returns:
      `path` for a `djlint` on `PATH` at the pinned version, `uvx` when it runs through `uvx`, `missing` when
      neither is there.
    """

    # neither a pinned djlint nor a runner that fetches one
    if (command := DjlintLocator.find_command()) is None:
      return DJLINT_MISSING

    # the linter's own command is one word; the runner takes the pinned requirement as a second one
    return DJLINT_ON_PATH if len(command) == 1 else DJLINT_VIA_UVX


# ----------------------------------------------------------------------------------------
class ExpertPhase:
  """
  Install phase that registers the reviewer agent as an expert in the consumer's settings file.

  Attributes:
    consumer_dir: Root of the consumer repository.
    settings_path: The settings file the expert is registered in.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the phase for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository whose settings register the expert
    self.consumer_dir: Path = consumer_dir

    # the settings file of that repository
    self.settings_path: Path = consumer_dir / SETTINGS_REL

  def run(self) -> int:
    """
    Register the reviewer expert, or bring the fields the plugin owns in its entry up to date.

    Guarantees:
      - No other expert and no other section of the settings file changes its value.
      - In an entry that already exists as an object only the fields the plugin owns are written; every other field
        stays as recorded. An entry that is not an object is replaced by one that holds only those fields.
      - A settings file that cannot be read as a JSON object, or whose experts section is not an object, is never
        written.

    Notes:
      - Writes the settings file only when the entry changes, and then rewrites it whole as JSON indented by two
        spaces, so its own layout is not kept.
      - Prints one JSON receipt line to standard output.

    Returns:
      0 when the entry is in place, 1 when the settings file could not be read or written.
    """

    # Contract:
    # No other expert and no other section of the settings file changes its value. In an entry that
    # already exists as an object only the fields the plugin owns are written; every other field stays as
    # recorded. An entry that is not an object is replaced by one that holds only those fields. A settings
    # file that cannot be read as a JSON object, or whose experts section is not an object, is NEVER
    # written.

    # one line names the expert and what happened to its entry
    state = self._register()
    print(json.dumps({ _KEY_PHASE: _PHASE_EXPERT, _KEY_EXPERT: EXPERT_KEY, _KEY_STATE: state }))
    return _EXIT_FAILED if state == STATE_FAILED else _EXIT_OK

  def _register(self) -> str:
    """
    Bring the expert entry of the settings file to the shipped form.

    Notes:
      - Reads the settings file and writes it when the entry changes.

    Returns:
      `registered` for an entry that was absent, `unchanged` for one whose plugin-owned fields are current,
      `refreshed` for one that had them completed or corrected or was replaced, `failed` when the settings file
      cannot be read as a JSON object, holds an experts section that is not an object, or could not be written.
    """

    # a repository with no settings file starts from an empty one
    try:
      data: _Json = json.loads(self.settings_path.read_text(encoding = _ENCODING)) \
        if self.settings_path.exists() else {}
    # settings that cannot be read are the operator's to repair
    except (OSError, ValueError):
      return STATE_FAILED

    # guard: the settings file is one object
    if not isinstance(data, dict):
      return STATE_FAILED

    # guard: an experts section of another shape is the operator's to repair
    if not isinstance(experts := data.get(SETTINGS_EXPERTS, {}), dict):
      return STATE_FAILED

    # an absent entry is registered whole; one on record has only the plugin-owned fields brought up to date
    if EXPERT_KEY not in experts:
      experts[EXPERT_KEY] = { **_EXPERT_MANAGED, _EXPERT_FIELD_AUTHOR: dict(_EXPERT_AUTHOR) }
      state = STATE_REGISTERED
    else:
      # an entry of another shape carries no field of the operator to keep
      entry = experts[EXPERT_KEY] if isinstance(experts[EXPERT_KEY], dict) else {}

      # guard: every plugin-owned field is current, so nothing is written
      if all(name in entry and entry[name] == value for name, value in _EXPERT_MANAGED.items()):
        return STATE_UNCHANGED
      experts[EXPERT_KEY] = { **entry, **_EXPERT_MANAGED }
      state = STATE_REFRESHED

    # the write is an outcome only once the file holds the new settings
    data[SETTINGS_EXPERTS] = experts
    text = json.dumps(data, indent = _SETTINGS_INDENT, ensure_ascii = False) + "\n"
    written = FileMirror.sync_bytes(text.encode(_ENCODING), self.settings_path)
    return STATE_FAILED if written == STATE_FAILED else state


def main(argv: list[str]) -> int:
  """
  Run one named install phase against a consumer repository.

  Notes:
    - Prints the receipt of the phase to standard output, and a usage line to standard error on a wrong command
      line.

  Args:
    argv: Command-line arguments, without the program name: the phase and the repository root.

  Returns:
    The exit code of the phase, 1 when a shipped file or the consumer's tree cannot be read, or 2 on a wrong
    command line or an unknown phase.
  """

  # every phase the install skill may run
  phases: dict[str, type[_InstallPhase]] = {
    _PHASE_RULES: RulesPhase,
    _PHASE_WRAPPERS: WrappersPhase,
    _PHASE_HOME_WRAPPER: HomeWrapperPhase,
    _PHASE_OVERLAYS: OverlaysPhase,
    _PHASE_DJLINT: DjlintPhase,
    _PHASE_EXPERT: ExpertPhase,
  }

  # guard: the command line names a known phase and a repository root
  if len(argv) != _ARG_COUNT or argv[0] not in phases:
    sys.stderr.write(f"usage: html_install_phases.py <{'|'.join(phases)}> <repo-root>\n")
    return _EXIT_USAGE

  # the phase runs against the repository; a shipped file that cannot be read means an incomplete plugin tree
  try:
    return phases[argv[0]](consumer_dir = Path(argv[1]).resolve()).run()
  except OSError as error:
    sys.stderr.write(f"html_install_phases.py: {error}\n")
    return _EXIT_FAILED


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
