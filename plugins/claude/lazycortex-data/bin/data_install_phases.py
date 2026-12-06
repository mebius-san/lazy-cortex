#!/usr/bin/env python3
"""
Install phases of the lazycortex-data plugin.

CLI: `data_install_phases.py <phase> <repo-root> [--outside-git]` runs one named phase against a consumer
repository and prints its receipt. The root must be an absolute path to a checkout's root, or to a directory outside
git when `--outside-git` is given. Every phase is idempotent and safe to re-run.
"""

from __future__ import annotations

from typing import Protocol, TypeAlias

import json
import os
import shutil
import subprocess
import sys
import tomllib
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
import data_locator  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from yml import (  # noqa: E402
  YAMLLINT_VERSION,
  YamllintLocator,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_atomic_write import AtomicWriter  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_files import (  # noqa: E402
  PROJECT_FILE,
  TABLE_LANGUAGE,
  TABLE_TOOL,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_project_file import (  # noqa: E402
  STATE_APPENDED as TABLE_APPENDED,
  STATE_CREATED as TABLE_CREATED,
  STATE_EXTENDED as TABLE_EXTENDED,
  STATE_UNCHANGED as TABLE_UNCHANGED,
  ProjectFileError,
  ProjectTable,
)


# A value of a settings file.
_Json: TypeAlias = dict | list | str | float | bool | None

# The plugin tree: `CLAUDE_PLUGIN_ROOT` when Claude Code sets it (a consumer install runs from the cache), else the
# parent of this file's `bin/`.
_env_root = os.environ.get("CLAUDE_PLUGIN_ROOT")
PLUGIN_ROOT = Path(_env_root).resolve() if _env_root else _BIN.parent

# Where the plugin keeps its rules, and where a consumer keeps the mirrors of them.
RULES_REL = Path("rules")
RULES_TARGET_REL = Path(".claude") / "rules"
RULE_SUFFIX = ".md"

# The files install deploys into a consumer's `cli/`: the source in the plugin, and the copy's path under `cli/`.
CLI_REL = Path("cli")
WRAPPER_NAME = "chk-data"
LOCATOR_REL = "cortex/lazy_data_locator.py"
WRAPPER_SOURCE_REL = Path("templates") / "chk-wrapper.sh"
LOCATOR_SOURCE_REL = Path("bin") / "data_locator.py"
CLI_FILES = ( ( WRAPPER_SOURCE_REL, WRAPPER_NAME ), ( LOCATOR_SOURCE_REL, LOCATOR_REL ) )

# The launcher a person types: its source inside the plugin, and where it lands under the home directory.
HOME_WRAPPER_SOURCE_REL = Path("templates") / "chk-home-wrapper.sh"
HOME_BIN_REL = Path(".local") / "bin"

# The mode of the launcher: the only file the plugin marks executable.
_HOME_WRAPPER_MODE = 0o755

# The environment variable that names the home directory.
_HOME_ENV = "HOME"

# Where a consumer keeps its overlay guidelines, the topics they refine, and each overlay: its file, its topic and
# the canon it refines, all named after the topic.
OVERLAYS_REL = Path("docs") / "guidelines" / "data"
OVERLAY_TOPICS = ( "yaml", "json", "toml" )
OVERLAYS = tuple(( f"{topic}_guidelines.md", topic, f"lazy-data.{topic}-guidelines.md" ) for topic in OVERLAY_TOPICS)

# The header every overlay opens with, before its topic.
OVERLAY_HEADER = "# Project additions to "

# Encoding of an overlay stub.
_ENCODING = "utf-8"

# The states of a file a phase handles.
STATE_INSTALLED = "installed"
STATE_UNCHANGED = "unchanged"
STATE_REFRESHED = "refreshed"
STATE_FAILED = "failed"

# The outcome lines of the expert phase: an entry added, one corrected, one already current, a settings file the
# phase cannot extend.
_EXPERT_REGISTERED = "expert-registered: {key}"
_EXPERT_REFRESHED = "expert-refreshed: {key}"
_EXPERT_ALREADY = "expert-already-registered"
_EXPERT_FAILED = "expert-failed"

# The states of the settings table in the project file: added whole, completed, already complete, left to the
# operator.
STATE_EXTENDED = "extended"
STATE_MANUAL_EDIT = "manual-edit"

# The states of the yamllint probe, and the state of a yamllint the phase installed.
YAMLLINT_ON_PATH = "path"
YAMLLINT_VIA_UVX = "uvx"
YAMLLINT_MISSING = "missing"
YAMLLINT_INSTALLED = "installed"

# The installer of the pinned yamllint: its program, the arguments in front of the requirement, and the package.
_UV = "uv"
_UV_INSTALL = ( "tool", "install" )
_YAMLLINT_PACKAGE = "yamllint"

# How long the installer may run, in seconds: it downloads the linter and what it depends on.
_INSTALL_TIMEOUT_SEC = 600

# The environment variable of protected mode, and the values that leave it off.
_PROTECTED_ENV = "LAZYCORTEX_PROTECTED"
_PROTECTED_OFF = ( "", "0" )

# The settings file of a consumer, and the section that registers experts.
SETTINGS_REL = Path(".claude") / "lazy.settings.json"
SETTINGS_EXPERTS = "experts"

# The reviewer expert: its key, the agent it runs, and where the plugin keeps its agents.
EXPERT_KEY = "data.code-reviewer"
AGENT_PREFIX = "lazycortex-data:"
EXPERT_AGENT = AGENT_PREFIX + "lazy-data.code-reviewer"
AGENTS_REL = Path("agents")
AGENT_SUFFIX = ".md"

# Fields of an expert entry.
EXPERT_FIELD_AGENT = "agent"
_EXPERT_FIELD_ASPECTS = "aspects"
_EXPERT_FIELD_AUTHOR = "git_author"

# The fields of the entry the plugin owns, with their shipped values: the reviewer takes a file list and gives
# findings, so it runs with no aspect.
EXPERT_MANAGED: dict[str, _Json] = { EXPERT_FIELD_AGENT: EXPERT_AGENT, _EXPERT_FIELD_ASPECTS: [] }

# The identity the reviewer commits under, seeded when the entry is first registered and the operator's afterwards.
_EXPERT_AUTHOR: dict[str, _Json] = { "name": "Data Code Reviewer", "email": "data.code-reviewer@bot.invalid" }

# The shipped defaults of the project settings file, relative to the plugin root.
PROJECT_DEFAULTS_REL = Path("templates") / "project-defaults.toml"

# Indentation of the settings file as the phase writes it.
_SETTINGS_INDENT = 2

# Names of the phases, numbered as the Python plugin numbers the phase that does the same job.
_PHASE_RULES = "phase1"
_PHASE_WRAPPERS = "phase2"
_PHASE_HOME_WRAPPER = "phase2b"
_PHASE_PROJECT = "phase3"
_PHASE_OVERLAYS = "phase5"
_PHASE_EXPERT = "phase7"
_PHASE_YAMLLINT = "phase8"

# Keys of a receipt.
_KEY_PHASE = "phase"
_KEY_RULES = "rules"
_KEY_WRAPPERS = "wrappers"
_KEY_OVERLAYS = "overlays"
_KEY_STATE = "state"
_KEY_VERSION = "version"
_KEY_SECTIONS = "sections"
_KEY_MANUAL = "manual_edits"

# The settings table as the receipt of the project phase names it.
_SECTION_NAME = f"{TABLE_LANGUAGE}.{TABLE_TOOL}"

# What the table writer reports, as the receipt of the project phase words it: a table added, whether the file was
# created for it or not, is installed.
_TABLE_STATES = {
  TABLE_CREATED: STATE_INSTALLED,
  TABLE_APPENDED: STATE_INSTALLED,
  TABLE_EXTENDED: STATE_EXTENDED,
  TABLE_UNCHANGED: STATE_UNCHANGED,
}

# Indentation of a printed receipt.
_RECEIPT_INDENT = 2

# Exit codes: a phase that did its work, one whose write did not verify, and a wrong command line.
_EXIT_OK = 0
_EXIT_FAILED = 1
_EXIT_USAGE = 2

# The usage line of a command line that names no phase or no repository root.
_MSG_USAGE = "usage: data_install_phases.py phase<N> <consumer_repo_dir> [--outside-git]\n"

# How many arguments the command line takes at least: the phase and the repository root.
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
      - Creates the directory of the target and replaces the target in one step, so it never holds a part of the
        shipped bytes.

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

      # the write lands whole or not at all, and is an outcome only once the target holds the shipped bytes
      return state if AtomicWriter.write_verified(target, body) else STATE_FAILED
    # a target that cannot be read or written did not take the shipped bytes
    except OSError:
      return STATE_FAILED

  @staticmethod
  def print_receipt(phase: str, key: str, states: dict[str, str]) -> int:
    """
    Print the receipt of a phase that handles files and tell its exit code.

    Notes:
      - Writes one indented JSON receipt to standard output.

    Args:
      phase: Name of the phase.
      key: Key the states are reported under.
      states: State of each file the phase handled, by its name.

    Returns:
      1 when a file is `failed`, 0 otherwise.
    """

    # one line names the outcome of every file; an unverified write decides the exit code
    print(json.dumps({ _KEY_PHASE: phase, key: states }, indent = _RECEIPT_INDENT))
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
      - Writes rule files and prints one JSON receipt to standard output.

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
  Install phase that deploys the `chk-data` wrapper and the plugin locator it runs into the consumer's `cli/`.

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
      - Writes the two files and prints one JSON receipt to standard output.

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
  Install phase that writes the `chk-data` launcher into `~/.local/bin`.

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
      - Writes the launcher, changes its mode and prints one JSON receipt to standard output.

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
  Install phase that scaffolds the overlay guideline stubs under the consumer's `docs/guidelines/data/`.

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
      - Writes the absent stubs and prints one JSON receipt to standard output.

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
    for name, topic, _canon in OVERLAYS:
      target = self.consumer_dir / OVERLAYS_REL / name
      states[name] = STATE_UNCHANGED
      if not target.exists():
        states[name] = FileMirror.sync_bytes(self.build_stub_content(topic).encode(_ENCODING), target)
    return FileMirror.print_receipt(_PHASE_OVERLAYS, _KEY_OVERLAYS, states)

  @staticmethod
  def build_stub_content(topic: str) -> str:
    """
    Compose the stub of a topic's overlay.

    Guarantees:
      - The text is byte-stable: a stub an earlier install wrote is recognised only by equality with it.

    Args:
      topic: The guideline topic, in lower case, as the overlay's file name starts with it.

    Returns:
      The text of the stub: the header naming the topic and the comment lines that name the canon it refines.
    """

    # Contract:
    # The returned text stays byte-stable. Stubs written by earlier installs are recognised only by equality with
    # it, so a change to the text makes every old stub read as consumer-authored content and owes a migration
    # step.

    # the header names the topic, the comments point at the canon
    return (
      f"{OVERLAY_HEADER}{topic} guidelines\n"
      "\n"
      "<!-- This file is read by lazy-data.* agents/skills after the canon. -->\n"
      f"<!-- Canon lives at ${{CLAUDE_PLUGIN_ROOT}}/references/lazy-data.{topic}-guidelines.md. -->\n"
      "<!-- Add project-specific deltas below; on conflict they override the canon. -->\n"
    )


# ----------------------------------------------------------------------------------------
class YamllintPhase:
  """
  Install phase that makes the pinned yamllint a program on `PATH` and reports how it would run.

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
    Install the pinned yamllint when it is not on `PATH`, and print how it would run.

    Guarantees:
      - With a `yamllint` at the pinned version on `PATH`, nothing is installed.
      - In protected mode nothing is installed, whatever the machine holds.

    Notes:
      - Runs the probe of the `yml` phase, may run `uv tool install` for the pinned version,
        writes the failure of an install to standard error, and prints one JSON receipt to standard output.

    Returns:
      0 in every state: a yamllint that is missing or could not be installed is reported, not a failed install.
    """

    # Contract:
    # With a `yamllint` at the pinned version on `PATH`, nothing is installed. In protected mode nothing is
    # installed, whatever the machine holds.

    # Domain(datatool.lint-pipeline):
    # # How the pinned linter reaches the machine
    # Installing the data tooling makes the pinned version of the external linter a program of the
    # machine, so a check run starts it directly instead of fetching it. The install happens only when the
    # pinned version is not already there and the machine has the tool installer; a machine in protected
    # mode is only looked at. The outcome is one of four: the pinned version was already there, it was
    # installed now, it is still fetched on demand by the runner, or nothing can run it.

    # how the linter would run before anything is installed
    state = self.probe_state()

    # an install counts only when the pinned linter is on PATH afterwards
    if state != YAMLLINT_ON_PATH and self._install() and self.probe_state() == YAMLLINT_ON_PATH:
      state = YAMLLINT_INSTALLED

    # one line names the outcome and the pin
    print(json.dumps({ _KEY_PHASE: _PHASE_YAMLLINT, _KEY_STATE: state, _KEY_VERSION: YAMLLINT_VERSION },
                     indent = _RECEIPT_INDENT))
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
    Install the pinned yamllint as a tool of the user.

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
      result = subprocess.run([ installer, *_UV_INSTALL, f"{_YAMLLINT_PACKAGE}=={YAMLLINT_VERSION}" ],
                              capture_output = True, text = True, check = False, timeout = _INSTALL_TIMEOUT_SEC)
    # an installer that cannot be started or does not end installed nothing
    except (OSError, subprocess.SubprocessError) as error:
      sys.stderr.write(f"data_install_phases.py: {_UV} did not install {_YAMLLINT_PACKAGE}: {error}\n")
      return False

    # a failed install is reported in the installer's own words
    if result.returncode != 0:
      sys.stderr.write(result.stderr)
      return False
    return True

  @staticmethod
  def probe_state() -> str:
    """
    Tell how the pinned yamllint would run on this machine.

    Notes:
      - Runs the probe of the `yml` phase.

    Returns:
      `path` for a `yamllint` on `PATH` at the pinned version, `uvx` when it runs through `uvx`, `missing` when
      neither is there.
    """

    # neither a pinned yamllint nor a runner that fetches one
    if (command := YamllintLocator.find_command()) is None:
      return YAMLLINT_MISSING

    # the linter's own command is one word; the runner takes the pinned requirement as a second one
    return YAMLLINT_ON_PATH if len(command) == 1 else YAMLLINT_VIA_UVX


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
      - Prints one outcome line to standard output: `expert-registered: <key>`, `expert-refreshed: <key>`,
        `expert-already-registered` or `expert-failed`.

    Returns:
      0 when the entry is in place, 1 when the settings file could not be read or written.
    """

    # Contract:
    # No other expert and no other section of the settings file changes its value. In an entry that
    # already exists as an object only the fields the plugin owns are written; every other field stays as
    # recorded. An entry that is not an object is replaced by one that holds only those fields. A settings
    # file that cannot be read as a JSON object, or whose experts section is not an object, is NEVER
    # written.

    # one line names what happened to the entry
    line = self._register()
    print(line)
    return _EXIT_FAILED if line == _EXPERT_FAILED else _EXIT_OK

  def _register(self) -> str:
    """
    Bring the expert entry of the settings file to the shipped form.

    Notes:
      - Reads the settings file and writes it when the entry changes.

    Returns:
      The outcome line: `expert-registered: <key>` for an entry that was absent, `expert-already-registered` for
      one whose plugin-owned fields are current, `expert-refreshed: <key>` for one that had them completed or
      corrected or was replaced, `expert-failed` when the settings file cannot be read as a JSON object, holds an
      experts section that is not an object, or could not be written.
    """

    # a repository with no settings file starts from an empty one
    try:
      data: _Json = json.loads(self.settings_path.read_text(encoding = _ENCODING)) \
        if self.settings_path.exists() else {}
    # settings that cannot be read are the operator's to repair
    except (OSError, ValueError):
      return _EXPERT_FAILED

    # guard: the settings file is one object
    if not isinstance(data, dict):
      return _EXPERT_FAILED

    # guard: an experts section of another shape is the operator's to repair
    if not isinstance(experts := data.get(SETTINGS_EXPERTS, {}), dict):
      return _EXPERT_FAILED

    # an absent entry is registered whole; one on record has only the plugin-owned fields brought up to date
    if EXPERT_KEY not in experts:
      experts[EXPERT_KEY] = { **EXPERT_MANAGED, _EXPERT_FIELD_AUTHOR: dict(_EXPERT_AUTHOR) }
      line = _EXPERT_REGISTERED.format(key = EXPERT_KEY)
    else:
      # an entry of another shape carries no field of the operator to keep
      entry = experts[EXPERT_KEY] if isinstance(experts[EXPERT_KEY], dict) else {}

      # guard: every plugin-owned field is current, so nothing is written
      if all(name in entry and entry[name] == value for name, value in EXPERT_MANAGED.items()):
        return _EXPERT_ALREADY
      experts[EXPERT_KEY] = { **entry, **EXPERT_MANAGED }
      line = _EXPERT_REFRESHED.format(key = EXPERT_KEY)

    # the write is an outcome only once the file holds the new settings
    data[SETTINGS_EXPERTS] = experts
    text = json.dumps(data, indent = _SETTINGS_INDENT, ensure_ascii = False) + "\n"
    written = FileMirror.sync_bytes(text.encode(_ENCODING), self.settings_path)
    return _EXPERT_FAILED if written == STATE_FAILED else line


# ----------------------------------------------------------------------------------------
class ProjectPhase:
  """
  Install phase that creates the consumer's project settings file or completes the data checker's table in it.

  Attributes:
    consumer_dir: Root of the consumer repository.
    project_path: The project settings file of that repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the phase for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository whose project settings file is completed
    self.consumer_dir: Path = consumer_dir

    # the project settings file at its root
    self.project_path: Path = consumer_dir / PROJECT_FILE

  def run(self) -> int:
    """
    Add to the runner's table of the project settings file every shipped key it lacks.

    Guarantees:
      - A value the file already holds is never changed, and every other table and comment of the file stays
        byte-for-byte.
      - A file that cannot be completed without guessing at its layout is never written; the receipt names the edit
        left to the operator.

    Notes:
      - Reads the shipped defaults, writes the project settings file when a key is missing, and prints one JSON
        receipt to standard output: the state of the settings table (`installed`, `extended`, `unchanged`,
        `manual-edit` or `failed`) and the edits left to the operator.

    Returns:
      0 when the table is complete or the edit is left to the operator, 1 when the write did not land.

    Raises:
      OSError: If the shipped defaults cannot be read.
    """

    # Contract:
    # A value the project settings file already holds is never changed, and every other table and comment of the
    # file stays byte-for-byte: the file is the consumer's and other tools share it. A file that cannot be
    # completed without guessing at its layout is NEVER written; the receipt names the edit left to the operator.

    # the shipped table, key by key in the order the template gives
    defaults = tomllib.loads((PLUGIN_ROOT / PROJECT_DEFAULTS_REL).read_text(encoding = _ENCODING))
    values = defaults[TABLE_LANGUAGE][TABLE_TOOL]

    # the table gains what it lacks; a file the writer cannot judge is the operator's, one it cannot write failed
    notes: list[str] = []
    try:
      state = _TABLE_STATES[ProjectTable(self.project_path).complete(values)[0]]
    except ProjectFileError as error:
      state = STATE_MANUAL_EDIT
      notes.append(f"{error}; add the keys {', '.join(values)} of `[{_SECTION_NAME}]` by hand")
    except OSError:
      state = STATE_FAILED

    # the receipt names the table's outcome and the edits left to the operator
    print(json.dumps({ _KEY_PHASE: _PHASE_PROJECT, _KEY_SECTIONS: { _SECTION_NAME: state }, _KEY_MANUAL: notes },
                     indent = _RECEIPT_INDENT))
    return _EXIT_FAILED if state == STATE_FAILED else _EXIT_OK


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


  def __init__(self, arg: str, *, outside_git: bool = False) -> None:
    """
    Hold one root argument and the allowances the caller gave for it.

    Args:
      arg: The root argument exactly as received.
      outside_git: Whether a directory outside every git repository is accepted.
    """
    self.arg = arg
    self.outside_git = outside_git


  def query_refusal(self) -> str | None:
    """
    Return why the root is refused, or nothing when it is accepted.

    Guarantees:
      - A root is accepted only when it is an absolute path naming an existing directory that is the root of a git
        checkout, or a directory outside every git repository when `outside_git` is set; every other root is
        refused.
      - The check never writes: no file or directory is created anywhere, whatever the argument.

    Returns:
      The refusal line naming the argument and the reason, or None for an accepted root.
    """

    # Contract:
    # A root is accepted only when it is an absolute path naming an existing directory that is the root of a git
    # checkout, or a directory outside every git repository when `outside_git` is set. Every other root is
    # refused. Setting `outside_git` never relaxes the checkout rules for a directory that lies inside a checkout.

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
    if (top := data_locator.find_checkout_toplevel(path)) is None:
      return None if self.outside_git else self.REFUSAL.format(arg = self.arg, reason = self.REASON_NO_GIT)

    # inside a checkout the root must be its toplevel
    if top == path.resolve():
      return None
    return self.REFUSAL.format(arg = self.arg, reason = self.REASON_SUBDIR.format(top = top))


# ----------------------------------------------------------------------------------------
def main(argv: list[str]) -> int:
  """
  Run one named install phase against a consumer repository.

  Guarantees:
    - A refused root ends the command with exit status 2 before any phase runs.
    - A refused root writes nothing: the consumer's filesystem is left exactly as it was.

  Notes:
    - Prints the receipt of the phase to standard output, and a usage line or the refusal line of a rejected root
      to standard error.

  Args:
    argv: Command-line arguments, without the program name: the phase, the repository root and, optionally,
      `--outside-git` to accept a root outside every git repository; other later arguments are ignored.

  Returns:
    The exit code of the phase, 1 when a shipped file or the consumer's tree cannot be read, or 2 on a wrong
    command line, an unknown phase or a refused root.
  """

  # every phase the install skill may run
  phases: dict[str, type[_InstallPhase]] = {
    _PHASE_RULES: RulesPhase,
    _PHASE_WRAPPERS: WrappersPhase,
    _PHASE_HOME_WRAPPER: HomeWrapperPhase,
    _PHASE_OVERLAYS: OverlaysPhase,
    _PHASE_YAMLLINT: YamllintPhase,
    _PHASE_EXPERT: ExpertPhase,
    _PHASE_PROJECT: ProjectPhase,
  }

  # guard: the command line names a phase and a repository root
  if len(argv) < _ARG_COUNT:
    sys.stderr.write(_MSG_USAGE)
    return _EXIT_USAGE

  # guard: an unknown phase name is a usage error, not a phase to run
  if argv[0] not in phases:
    sys.stderr.write(f"unknown phase: {argv[0]!r}; supported: {sorted(phases)}\n")
    return _EXIT_USAGE

  # Contract:
  # A refused root ends the command with exit status 2 before any phase runs. Nothing is written anywhere, so a
  # refused root leaves the consumer's filesystem exactly as it was.

  # judge the root argument with the allowance the command line gives
  check = RepoRootCheck(argv[1], outside_git = RepoRootCheck.OUTSIDE_GIT_FLAG in argv[2:])
  # guard: a root that is relative, missing, inside a checkout but not its root, or outside git unallowed is refused
  if (refusal := check.query_refusal()) is not None:
    sys.stderr.write(refusal + "\n")
    return _EXIT_USAGE

  # the phase runs against the repository; a shipped file that cannot be read means an incomplete plugin tree
  try:
    return phases[argv[0]](consumer_dir = Path(argv[1]).resolve()).run()
  except OSError as error:
    sys.stderr.write(f"data_install_phases.py: {error}\n")
    return _EXIT_FAILED


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
