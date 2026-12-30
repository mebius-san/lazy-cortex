from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from xml.sax.saxutils import escape

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  DaemonKey, IncidentActor, IncidentKey, IncidentKind, IncidentPhase, IncidentSeverity, IncidentState, RuntimeFile,
  SettingsFile, SettingsKey, SupervisorKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from install_cli import compute_repo_id, evaluate_run_here  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_install_phases import resolve_unit_interpreter  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_repo_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import spawn_teardown  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from system_service import SYSTEM_DOMAIN, SystemService, UnitAction  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable


# The shipped supervisor templates the unit is rendered from.
# waiver: shipped template location relative to this bin/ dir, fixed by the plugin layout
_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates" / "runtime"
# The launchd template file name.
_PLIST_TEMPLATE = "com.lazycortex.runtime.plist"
# The launchd template of a service started at boot.
_SYSTEM_PLIST_TEMPLATE = "com.lazycortex.runtime.system.plist"
# The systemd template file name.
_SERVICE_TEMPLATE = "lazy-core-runtime.service"
# The launchd label of a checkout's unit, by repo id.
_LAUNCHD_LABEL = "com.lazycortex.runtime.{}"
# The systemd unit name of a checkout's unit, by repo id.
_SYSTEMD_UNIT = "lazy-core-runtime-{}.service"
# The shim file every unit runs; flags are injected right after it.
_SHIM_MARKER = "lazy.runtime.sh"
# The plist key holding the environment of a launchd unit.
_PLIST_ENVIRONMENT = "EnvironmentVariables"
# The environment variable naming the interpreter, in a unit and in the operator's local Claude Code settings.
_PYTHON_ENV = "LAZYCORTEX_PYTHON"
# The gitignored Claude Code settings file holding the operator's interpreter pin.
_LOCAL_SETTINGS_REL = Path(".claude") / "settings.local.json"
# The key that opens a systemd unit's start command.
_EXEC_START = "ExecStart="
# The key that sets one environment variable in a systemd unit.
_ENVIRONMENT = "Environment="
# The assignment the unit carries for the interpreter the shim runs the daemon with.
_PYTHON_ASSIGNMENT = "LAZYCORTEX_PYTHON="
# The indent of one `ProgramArguments` element in the launchd template.
_PLIST_ARG_INDENT = " " * 8
# The macOS platform name, whose supervisor is launchd.
_DARWIN = "darwin"
# The Linux platform name, whose supervisor is systemd.
_LINUX = "linux"
# The decode mode for a tool's captured output, so stray bytes never fail the verb.
# waiver: stdlib decode-error mode, not a domain constant
_DECODE_ERRORS = "replace"
# The shim flag that gives the daemon a login-equivalent environment.
_FLAG_LOGIN_SHELL = "--login-shell"
# The shim flag that sources one environment file.
_FLAG_ENV_FILE = "--env-file"
# The shim flag that prefers in-repo plugin sources over the cache.
_FLAG_DEV_MODE = "--dev-mode"
# What the ledger says of a checkout whose daemon waits for the operator's command
_NO_DAEMON_REASON = "no daemon is loaded; run /lazy-core.daemon-setup and the command it prints"
# The error-ledger incident a failed supervisor reload opens, by repo id
_RELOAD_INCIDENT = "daemon-unit:{}"
# The stable cause of that incident
_RELOAD_FAILED_CAUSE = "unit_reload_failed"
# The resolution recorded when a later reload loads the unit again
_RELOAD_RESOLUTION = "reloaded"
# Seconds between two probes while a booted-out launchd label drains; short, since a quick exit is the common case
_BOOTOUT_POLL_INTERVAL = 0.5
# Seconds a booted-out launchd label may take to disappear: well above the ~5 s after which a bootout was seen to
# SIGKILL an instance ignoring SIGTERM (the unit sets no ExitTimeOut, whose default is system-defined), so only a
# wedged label reaches it
_BOOTOUT_DRAIN_TIMEOUT = 30.0
# Seconds launchd may take to start a daemon again: it spaces two starts of one service 10 s apart by default, so
# this leaves room for that pause and a slow start
_RESPAWN_TIMEOUT = 60.0
# The line of a launchd label's description that names the running process
_PID_LINE = re.compile(r"^\s*pid = (\d+)$", re.MULTILINE)



# ----------------------------------------------------------------------------------------
class _Cmd:
  """
  Supervisor tool names and their command words, as `launchctl` and `systemctl` spell them.

  Attributes:
    LAUNCHCTL: The launchd control tool.
    SYSTEMCTL: The systemd control tool.
    USER: The systemd switch selecting the user service manager.
    UNLOAD: The launchd word that stops and forgets a plist by path.
    PRINT: The launchd word that describes a loaded label.
    BOOTOUT: The launchd word that removes a label from a domain.
    BOOTSTRAP: The launchd word that loads a plist into a domain.
    KICKSTART: The launchd word that starts a loaded label.
    KILL_FIRST: The `kickstart` flag that ends the running instance first.
    LOAD: The legacy launchd word that loads a plist by path, the fallback when bootstrap keeps failing.
    WRITE_ENABLED: The `load` flag that also clears a plist's disabled mark.
    DISABLE: The systemd word that stops enabling a unit at login.
    NOW: The systemd switch that also stops or starts the unit at once.
    IS_ACTIVE: The systemd word that reports whether a unit runs.
    DAEMON_RELOAD: The systemd word that rereads unit files.
    ENABLE: The systemd word that starts a unit at login.
    RESTART: The systemd word that restarts a unit.
  """

  # The launchd control tool.
  LAUNCHCTL = "launchctl"
  # The systemd control tool.
  SYSTEMCTL = "systemctl"
  # The systemd switch selecting the user service manager.
  USER = "--user"
  # The launchd word that stops and forgets a plist by path.
  UNLOAD = "unload"
  # The launchd word that describes a loaded label.
  PRINT = "print"
  # The launchd word that removes a label from a domain.
  BOOTOUT = "bootout"
  # The launchd word that loads a plist into a domain.
  BOOTSTRAP = "bootstrap"
  # The launchd word that starts a loaded label.
  KICKSTART = "kickstart"
  # The `kickstart` flag that ends the running instance first.
  KILL_FIRST = "-k"
  # The legacy launchd word that loads a plist by path, the fallback when bootstrap keeps failing.
  LOAD = "load"
  # The `load` flag that also clears a plist's disabled mark.
  WRITE_ENABLED = "-w"
  # The systemd word that stops enabling a unit at login.
  DISABLE = "disable"
  # The systemd switch that also stops or starts the unit at once.
  NOW = "--now"
  # The systemd word that reports whether a unit runs.
  IS_ACTIVE = "is-active"
  # The systemd word that rereads unit files.
  DAEMON_RELOAD = "daemon-reload"
  # The systemd word that starts a unit at login.
  ENABLE = "enable"
  # The systemd word that restarts a unit.
  RESTART = "restart"



# ----------------------------------------------------------------------------------------
class UnitState:
  """
  Outcome words of a supervisor-unit action.

  Attributes:
    INSTALLED: No unit was on disk; it was written.
    REFRESHED: The unit on disk differed; it was rewritten.
    UNCHANGED: The unit on disk already carried the rendered bytes.
    DEFERRED: A change is due, but a job is running; nothing was changed and the daemon was asked to sync later.
    AWAITING_OPERATOR: A change of the service started at boot is due, and only the operator's command can make it.
    RELEASED: The unit started at login is gone.
    DRAINED: The supervisor knows the unit no more.
    REMOVED: The unit was removed.
    ABSENT: There was no unit to remove.
    RESTARTED: The daemon was restarted.
    RUNNING: A daemon runs under the unit.
    LOADED: The supervisor has the unit but runs no daemon at the moment.
    STOPPED: The supervisor does not have the unit.
    REFUSED: The checkout is not the one the daemon may run in on this host; nothing was touched.
    FAILED: A write, a removal or a supervisor command did not succeed.
  """

  # No unit was on disk; it was written.
  INSTALLED = "installed"
  # The unit on disk differed; it was rewritten.
  REFRESHED = "refreshed"
  # The unit on disk already carried the rendered bytes.
  UNCHANGED = "unchanged"
  # A change is due, but a job is running; nothing was changed and the daemon was asked to sync later.
  DEFERRED = "deferred"
  # A change of the service started at boot is due, and only the operator's command can make it.
  AWAITING_OPERATOR = "awaiting-operator"
  # The unit started at login is gone.
  RELEASED = "released"
  # The supervisor knows the unit no more.
  DRAINED = "drained"
  # The unit was removed.
  REMOVED = "removed"
  # There was no unit to remove.
  ABSENT = "absent"
  # The daemon was restarted.
  RESTARTED = "restarted"
  # A daemon runs under the unit.
  RUNNING = "running"
  # The supervisor has the unit but runs no daemon at the moment.
  LOADED = "loaded"
  # The supervisor does not have the unit.
  STOPPED = "stopped"
  # The checkout is not the one the daemon may run in on this host; nothing was touched.
  REFUSED = "refused"
  # A write, a removal or a supervisor command did not succeed.
  FAILED = "failed"



# ----------------------------------------------------------------------------------------
class UnitSyncError(Exception):
  """
  A supervisor-unit action stopped before it finished.

  Attributes:
    reason: One-line explanation of why the action stopped.
    refused: Whether the action was refused before anything was touched, rather than failing midway.
  """

  def __init__(self, reason: str, *, refused: bool = False) -> None:
    """
    Record why the action stopped.

    Args:
      reason: One-line explanation printed in the verb's report.
      refused: Whether the action was refused before touching anything, rather than failing midway.
    """
    # the message is the reason the report carries
    super().__init__(reason)

    # a refusal and a failure are reported under different states
    self.reason: str = reason
    self.refused: bool = refused



# ----------------------------------------------------------------------------------------
class SupervisorUnit:
  """
  The launchd or systemd unit that supervises one checkout's runtime daemon on this host.

  Responsibilities:
    - Decide whether this checkout may carry a unit on this host.
    - Keep the unit file current and make the supervisor run it.
    - Tell the operator the command for a change only they may make, that of a service started at boot.

  Notes:
    - Writes and removes files under the user's unit directory and runs the supervisor's command-line tool.
    - Reloading the supervisor restarts the supervised daemon.

  Attributes:
    root: Checkout the daemon runs in.
    platform: The host platform name, as `sys.platform` reports it.
    home: Home directory the unit directory lives under.
    repo_id: Identifier that keeps two same-named checkouts apart in unit names.
    service: The launchd service that starts this checkout's daemon at boot; used on macOS only.
  """

  def __init__(self, root: Path, *, platform: str, home: Path) -> None:
    """
    Bind the unit to a checkout, a platform and a home directory.

    Args:
      root: Checkout the daemon runs in.
      platform: The host platform name, as `sys.platform` reports it.
      home: Home directory the unit directory lives under.
    """
    # the checkout and the host the unit belongs to
    self.root: Path = root
    self.platform: str = platform
    self.home: Path = home

    # the per-checkout id keeps two same-named checkouts apart
    self.repo_id: str = compute_repo_id(root)

    # the same label names the unit in either launchd domain, so the two are told apart by domain alone
    self.service: SystemService = SystemService(root, _LAUNCHD_LABEL.format(self.repo_id), home = home)

  @property
  def is_launchd(self) -> bool:
    """
    Whether the unit is a launchd agent rather than a systemd user unit.
    """
    return self.platform == _DARWIN

  @property
  def unit_path(self) -> Path:
    """
    Location of this checkout's unit file on this host.
    """
    # waiver: external launchd / systemd user-unit directories, fixed by the supervisors
    if self.is_launchd:
      return self.home / "Library" / "LaunchAgents" / f"{_LAUNCHD_LABEL.format(self.repo_id)}.plist"
    # waiver: external systemd user-unit directory, fixed by the supervisor
    return self.home / ".config" / "systemd" / "user" / _SYSTEMD_UNIT.format(self.repo_id)

  @property
  def legacy_path(self) -> Path:
    """
    Location of a unit named by the checkout's basename alone, as an older install wrote it.
    """
    # the legacy name drops the hash, so the basename alone identified the checkout
    if self.is_launchd:
      return self.unit_path.with_name(f"{_LAUNCHD_LABEL.format(self.root.name)}.plist")
    return self.unit_path.with_name(_SYSTEMD_UNIT.format(self.root.name))

  def require_gate(self) -> None:
    """
    Refuse a checkout the daemon may not run in on this host.

    Notes:
      - Reads the checkout's settings and the host's name; writes nothing.

    Raises:
      UnitSyncError: A refusal, when the platform has no supported supervisor, the settings cannot be read, the
        daemon is not enabled, or `daemon.run_here` does not name this host and exactly this checkout.
    """
    # guard: only launchd and systemd are templated
    if self.platform not in (_DARWIN, _LINUX):
      raise UnitSyncError(f"unsupported platform: {self.platform}", refused = True)

    # the gates are read from the settings; a file that cannot be read authorizes nothing
    try:
      enabled = load_section(self.root / SettingsFile.REL, SettingsKey.DAEMON).get(DaemonKey.ENABLED)
      gate = evaluate_run_here(self.root)
    # guard: settings that cannot be read authorize nothing, so the checkout is refused
    except (OSError, ValueError) as error:
      raise UnitSyncError(f"settings unreadable: {error}", refused = True) from error

    # guard: a daemon that is not enabled gets no unit
    if enabled is not True:
      raise UnitSyncError("daemon.enabled is not true", refused = True)

    # guard: only the checkout this host's entry names may carry the unit
    # waiver: gate outcome token of `evaluate_run_here`, not a reusable domain key
    if gate != "run-here":
      raise UnitSyncError(f"daemon.run_here does not name this host and this checkout ({gate})", refused = True)

  def read_options(self) -> tuple[bool, list[str], bool]:
    """
    Read the unit options from the operator's supervisor settings.

    Guarantees:
      - Dev mode is on only when `daemon.supervisor.dev_mode` is the JSON literal `true`; absent or any other
        value leaves it off and the daemon runs from the installed plugins.
      - Dev mode is never derived from the checkout's contents.

    Notes:
      - Reads the supervisor options from the checkout's local settings overlay only; a value in the tracked
        settings file is ignored. Writes nothing.

    Returns:
      Whether a login shell is requested, the environment files in order, and whether dev mode is on.

    Raises:
      OSError: If a settings file cannot be read.
      ValueError: If a settings file is not valid JSON.
    """
    # the operator's supervisor block; a malformed value is off or empty
    block = self.read_block(self.root)
    env_files = block.get(SupervisorKey.ENV_FILES)
    env_files = [ str(entry) for entry in env_files ] if isinstance(env_files, list) else []

    # both switches are the operator's: only the literal true turns either on
    return block.get(SupervisorKey.LOGIN_SHELL) is True, env_files, self.read_dev_mode(self.root)

  @staticmethod
  def read_block(root: Path) -> dict:
    """
    Read the checkout's `daemon.supervisor` settings block.

    Notes:
      - Reads the block from the checkout's local settings overlay only; a block in the tracked settings file is
        ignored. Writes nothing.

    Args:
      root: Checkout root whose local settings overlay is read.

    Returns:
      The supervisor block; empty when it is absent or is not an object.

    Raises:
      OSError: If a settings file cannot be read.
      ValueError: If a settings file is not valid JSON.
    """
    # a missing block, or one that is not an object, holds no options
    block = load_section(root / SettingsFile.REL, SettingsKey.DAEMON).get(DaemonKey.SUPERVISOR)
    return block if isinstance(block, dict) else {}

  @staticmethod
  def read_dev_mode(root: Path) -> bool:
    """
    Tell whether the operator switched dev mode on for the checkout.

    Guarantees:
      - Dev mode is on only when `daemon.supervisor.dev_mode` is the JSON literal `true`; absent or any other
        value leaves it off, so the daemon runs from the installed plugins.
      - Dev mode is never derived from the checkout's contents.

    Notes:
      - Reads the switch from the checkout's local settings overlay only; a value in the tracked settings file is
        ignored. Writes nothing.

    Args:
      root: Checkout root whose local settings overlay is read.

    Returns:
      True when dev mode is on.

    Raises:
      OSError: If a settings file cannot be read.
      ValueError: If a settings file is not valid JSON.
    """

    # Contract:
    # Dev mode MUST be on only when `daemon.supervisor.dev_mode` is the JSON literal `true`; absent, or any other
    # value (a string, a number, null, false), keeps it off, so the daemon runs from the installed plugins. It is
    # NEVER derived from what the checkout contains.

    # only the literal true switches it on
    return SupervisorUnit.read_block(root).get(SupervisorKey.DEV_MODE) is True

  @staticmethod
  def read_start_at_boot(root: Path) -> bool:
    """
    Tell whether the operator chose to start the checkout's daemon at boot instead of at login.

    Guarantees:
      - True only when `daemon.supervisor.start_at_boot` is the JSON literal `true`; absent or any other value
        keeps the start at login.
      - An installed daemon never changes the way it starts by itself.

    Notes:
      - Reads the switch from the checkout's local settings overlay only; a value in the tracked settings file is
        ignored. Writes nothing.

    Args:
      root: Checkout root whose local settings overlay is read.

    Returns:
      True when the daemon starts at boot.

    Raises:
      OSError: If a settings file cannot be read.
      ValueError: If a settings file is not valid JSON.
    """

    # Contract:
    # The start at boot MUST be on only when `daemon.supervisor.start_at_boot` is the JSON literal `true` in the
    # local overlay; an installed daemon NEVER changes the way it starts by itself.

    # only the literal true switches it on
    return SupervisorUnit.read_block(root).get(SupervisorKey.START_AT_BOOT) is True

  def render(self, *, login_shell: bool, env_files: list[str], dev_mode: bool, at_boot: bool = False) -> str:
    """
    Render the unit file from the shipped template for this checkout.

    Notes:
      - Reads the shipped template, the checkout's local settings and, for a service started at boot, the installed
        plist; writes nothing.
      - The interpreter in the unit depends on the environment and search path of the running process.

    Args:
      login_shell: Whether the shim gets a login-equivalent environment.
      env_files: Environment files the shim sources, in order.
      dev_mode: Whether the shim runs the daemon from the checkout's plugin sources.
      at_boot: Whether the unit is the launchd service started at boot rather than the one started at login.

    Returns:
      The unit file's text.

    Raises:
      OSError: If the shipped template or the local settings cannot be read, or the home directory's owner cannot be
        looked up.
      ValueError: If the local settings that pin the interpreter are not valid JSON.
    """
    # the shim flags, in the order the shim reads them
    flags: list[str] = [ _FLAG_LOGIN_SHELL ] if login_shell else []
    for path in env_files:
      flags += [ _FLAG_ENV_FILE, path ]
    if dev_mode:
      flags.append(_FLAG_DEV_MODE)

    # the interpreter the unit exports is resolved once for either template
    interpreter = self._keep_interpreter(resolve_unit_interpreter(self.root), at_boot = at_boot)
    if self.is_launchd:
      return self._render_plist(flags, interpreter, at_boot = at_boot)
    return self._render_service(flags, interpreter)

  def _keep_interpreter(self, resolved: str, *, at_boot: bool) -> str:
    """
    Choose between the interpreter resolved now and the one the installed service already names.

    Notes:
      - For a service started at boot, reads the installed plist and the checkout's local settings, and checks on
        disk that the recorded interpreter can be run; writes nothing.

    Args:
      resolved: Interpreter resolved for the unit now.
      at_boot: Whether the unit is the service started at boot.

    Returns:
      The installed service's interpreter while it still runs and the operator pinned none; else the resolved one.

    Raises:
      OSError: If the local settings cannot be read.
      ValueError: If the local settings are not valid JSON.
    """

    # Domain(install.reconciliation):
    # # A service that needs a password keeps an interpreter that still works
    # Refreshing a service started at boot costs the operator a password, and a routine update of the tools must not.
    # Such a service therefore keeps the interpreter it was installed with for as long as that interpreter can be
    # run, even when a newer one is found. It changes only when the old one is gone or the operator named another
    # one for this checkout. A daemon started at login costs nothing to refresh, so it always takes the newest.

    # a unit the verb rewrites by itself always takes the interpreter of the moment
    content = self.service.read() if at_boot else None

    # guard: no service is installed whose interpreter could be kept
    if content is None:
      return resolved
    kept = (content.get(_PLIST_ENVIRONMENT) or {}).get(_PYTHON_ENV)

    # guard: the recorded interpreter is gone, so the service needs the new one
    if not isinstance(kept, str) or not os.access(kept, os.X_OK):
      return resolved

    # an interpreter that still works is no reason to ask for a password, unless the operator pinned another one
    path = self.root / _LOCAL_SETTINGS_REL
    settings = json.loads(path.read_text(encoding = "utf-8")) if path.exists() else {}
    # waiver: external Claude Code settings field name, not an internal key
    return resolved if (settings.get("env") or {}).get(_PYTHON_ENV) else kept

  def _render_plist(self, flags: list[str], interpreter: str, *, at_boot: bool) -> str:
    """
    Render the launchd plist with the shim flags as their own argument elements.

    Notes:
      - Reads the shipped template and, for a service started at boot, looks up the account that owns the home
        directory; writes nothing.

    Args:
      flags: Shim flags in injection order.
      interpreter: Absolute interpreter the unit exports.
      at_boot: Whether the plist is the service started at boot.

    Returns:
      The plist text.

    Raises:
      OSError: If the shipped template cannot be read, or the home directory's owner cannot be looked up.
    """
    # a service started at boot has no login behind it, so its account and home are written out
    text = (_TEMPLATE_DIR / (_SYSTEM_PLIST_TEMPLATE if at_boot else _PLIST_TEMPLATE)).read_text(encoding = "utf-8")
    if at_boot:
      try:
        text = text.replace("{USER}", escape(self.home.owner())).replace("{HOME}", escape(str(self.home)))
      # guard: a home owned by no known account names nobody the service could run as
      except KeyError as error:
        raise OSError(f"no account owns {self.home}") from error

    # every substituted value is XML text, so it is escaped
    text = text.replace("{REPO_ROOT}", escape(str(self.root))).replace("{REPO_ID}", escape(self.repo_id))
    text = text.replace("{PYTHON}", escape(interpreter))

    # each flag becomes its own argument element right after the shim's
    lines = text.split("\n")
    after = next(index for index, line in enumerate(lines) if _SHIM_MARKER in line) + 1
    lines[after:after] = [ f"{_PLIST_ARG_INDENT}<string>{escape(flag)}</string>" for flag in flags ]
    return "\n".join(lines)

  def _render_service(self, flags: list[str], interpreter: str) -> str:
    """
    Render the systemd service with the shim flags on its start command.

    Notes:
      - Reads the shipped template; writes nothing.

    Args:
      flags: Shim flags in injection order.
      interpreter: Absolute interpreter the unit exports.

    Returns:
      The service text.

    Raises:
      OSError: If the shipped template cannot be read.
    """
    # the plain substitutions; the checkout path in the start command is handled word by word below
    text = (_TEMPLATE_DIR / _SERVICE_TEMPLATE).read_text(encoding = "utf-8")
    text = text.replace("{REPO_NAME}", self.root.name)

    # systemd splits an environment assignment on whitespace, so an interpreter path with a space is quoted whole
    python_line = f"{_ENVIRONMENT}{_PYTHON_ASSIGNMENT}{{PYTHON}}"
    if any(char.isspace() for char in interpreter):
      text = text.replace(python_line, f'{_ENVIRONMENT}"{_PYTHON_ASSIGNMENT}{interpreter}"')
    text = text.replace("{PYTHON}", interpreter)
    lines = text.split("\n")

    # systemd splits the start command on whitespace, so each word is substituted on its own, the flags follow
    # the shim's word, and a word holding a space is double-quoted
    for index, line in enumerate(lines):
      if line.startswith(_EXEC_START):
        words: list[str] = []
        for word in line[len(_EXEC_START):].split():
          words.append(word.replace("{REPO_ROOT}", str(self.root)))
          words += flags if _SHIM_MARKER in word else []
        lines[index] = _EXEC_START + " ".join(f'"{word}"' if " " in word else word for word in words)

    # every other line takes the checkout path verbatim: systemd reads the rest of such a line as one value
    return "\n".join(lines).replace("{REPO_ROOT}", str(self.root))

  def migrate_legacy(self) -> bool:
    """
    Remove this checkout's unit left under the basename-only name, unloading it first.

    Guarantees:
      - A unit of another checkout under the same basename, including a checkout nested inside this one, is never
        unloaded or deleted; ownership is an exact match of the unit's working directory, never a substring.

    Notes:
      - Runs the supervisor's tool to stop the legacy unit, then deletes its file.

    Returns:
      True when a legacy unit of this checkout was removed, False when none was there.

    Raises:
      UnitSyncError: A failure, when the legacy unit file cannot be read or removed, or the supervisor's tool is
        not installed.
    """

    # Contract:
    # A unit that belongs to another checkout with the same basename, including a checkout nested inside this one,
    # is never unloaded or deleted. Ownership is an exact match of the unit's working directory, never a substring.

    # guard: no legacy unit of this checkout is there to remove
    if not self._owns_legacy():
      return False

    # the old unit is stopped before its file goes; a non-zero exit means it was not loaded
    if self.is_launchd:
      _run([ _Cmd.LAUNCHCTL, _Cmd.UNLOAD, str(self.legacy_path) ])
    else:
      _run([ _Cmd.SYSTEMCTL, _Cmd.USER, _Cmd.DISABLE, _Cmd.NOW, self.legacy_path.name ])

    # the file goes once the unit is stopped
    try:
      self.legacy_path.unlink()
    except OSError as error:
      raise UnitSyncError(f"cannot remove legacy unit {self.legacy_path}: {error}") from error
    return True

  def _owns_legacy(self) -> bool:
    """
    Report whether a unit under the basename-only name exists and belongs to this checkout.

    Notes:
      - Reads the legacy unit file; changes nothing.

    Returns:
      True when the legacy unit's working directory is exactly this checkout.

    Raises:
      UnitSyncError: A failure, when the legacy unit file cannot be read.
    """
    # guard: no legacy unit, or one that is the current unit itself
    if self.legacy_path == self.unit_path or not self.legacy_path.is_file():
      return False

    # a legacy unit is this checkout's only when its working directory is exactly this checkout, spelled as the
    # template renders it; a substring would also match a checkout nested inside this one
    working_directory = (
      f"<key>WorkingDirectory</key><string>{escape(str(self.root))}</string>" if self.is_launchd
      else f"WorkingDirectory={self.root}"
    )
    try:
      text = self.legacy_path.read_text(encoding = "utf-8", errors = _DECODE_ERRORS)
    # guard: a legacy unit that cannot be read cannot be judged, so the sync stops rather than guess
    except OSError as error:
      raise UnitSyncError(f"cannot read legacy unit {self.legacy_path}: {error}") from error

    # a same-named unit of a different checkout is not this one's
    return any(line.strip() == working_directory for line in text.splitlines())

  def write(self, text: str) -> str:
    """
    Put the rendered unit on disk unless it already holds these bytes.

    Notes:
      - Creates the unit directory if needed and writes the unit file; an equal file is not rewritten.

    Args:
      text: The rendered unit file.

    Returns:
      The outcome word: installed, refreshed or unchanged.

    Raises:
      UnitSyncError: A failure, when the unit file cannot be read, written or verified.
    """
    # the unit on disk is compared byte for byte; an equal one is never rewritten
    existing = self._read_unit()

    # a unit already carrying these bytes is left as it is
    if existing == text.encode("utf-8"):
      return UnitState.UNCHANGED

    # the write counts only once a second read proves the bytes landed
    try:
      self.unit_path.parent.mkdir(parents = True, exist_ok = True)
      runtime_state.atomic_write_text(self.unit_path, text)
      landed = self.unit_path.read_bytes() == text.encode("utf-8")
    except OSError as error:
      raise UnitSyncError(f"cannot write unit {self.unit_path}: {error}") from error

    # guard: a write that did not verify is a failure, never a sync
    if not landed:
      raise UnitSyncError(f"unit {self.unit_path} does not hold the rendered bytes after the write")
    return UnitState.REFRESHED if existing is not None else UnitState.INSTALLED

  def _read_unit(self) -> bytes | None:
    """
    Read the unit file as it stands on disk.

    Notes:
      - Reads the unit file; changes nothing.

    Returns:
      The file's bytes; None when there is no unit file.

    Raises:
      UnitSyncError: A failure, when the unit file cannot be read.
    """
    try:
      return self.unit_path.read_bytes() if self.unit_path.exists() else None
    except OSError as error:
      raise UnitSyncError(f"cannot read unit {self.unit_path}: {error}") from error

  def query_loaded(self) -> bool:
    """
    Report whether the supervisor currently has this checkout's unit loaded or active.

    Notes:
      - Runs the supervisor's query command; changes nothing.

    Returns:
      True when launchd knows the label, or systemd reports the unit active.

    Raises:
      UnitSyncError: A failure, when the supervisor's tool is not installed.
    """
    return self._query_loaded_as(self.unit_path)

  def _find_loaded(self) -> Path | None:
    """
    Find the unit of the start at login the supervisor has loaded, under its current or its basename-only name.

    Notes:
      - Runs the supervisor's query command and may read the legacy unit file; changes nothing.

    Returns:
      The unit file's location; None when neither is loaded.

    Raises:
      UnitSyncError: A failure, when the supervisor's tool is not installed or the legacy unit cannot be read.
    """
    if self.query_loaded():
      return self.unit_path
    return self.legacy_path if self._owns_legacy() and self._query_loaded_as(self.legacy_path) else None

  def _query_loaded_as(self, path: Path) -> bool:
    """
    Report whether the supervisor has the unit of a given file loaded or active.

    Notes:
      - Runs the supervisor's query command; changes nothing.

    Args:
      path: Unit file whose name identifies the unit.

    Returns:
      True when launchd knows the label, or systemd reports the unit active.

    Raises:
      UnitSyncError: A failure, when the supervisor's tool is not installed.
    """
    # launchd prints a loaded label and fails on an unknown one; the plist file is named after its label. Only the
    # domain of the start at login is asked here
    if self.is_launchd:
      return _run([ _Cmd.LAUNCHCTL, _Cmd.PRINT, f"gui/{os.getuid()}/{path.stem}" ]).returncode == 0
    return _run([ _Cmd.SYSTEMCTL, _Cmd.USER, _Cmd.IS_ACTIVE, path.name ]).returncode == 0

  def _defer(self, text: str) -> bool:
    """
    Put a due unit change off while the supervised daemon may be running a job.

    Notes:
      - Reads the checkout's job tree and unit files, and may run the supervisor's query command.
      - Leaves the reload request in the checkout's `.runtime/` directory when the change is put off.
      - Closes the checkout's open reload incident when the current unit is found loaded.

    Args:
      text: The rendered unit file.

    Returns:
      True when the change was put off and nothing of the unit may be touched now.

    Raises:
      UnitSyncError: A failure, when a unit file cannot be read, the reload request cannot be written, or the
        supervisor's tool is not installed.
    """
    # limit: a job claimed between this check and the reload is still cut off, have the daemon alone reload if it
    # bites
    # guard: no job runs, so a reload interrupts nothing
    if not spawn_teardown.has_running_job(self.root):
      return False

    # guard: neither the unit file nor a legacy unit would change
    legacy = self._owns_legacy()
    if self._read_unit() == text.encode("utf-8") and not legacy:
      return False

    # guard: no loaded unit of this checkout, so there is no daemon to interrupt and none to take the request;
    # a daemon still running under the legacy name counts, since removing that unit stops it
    loaded = self.query_loaded()
    if not loaded and not (legacy and self._query_loaded_as(self.legacy_path)):
      return False

    # the daemon makes the change itself once no job runs
    self._leave_reload_request()

    # a current unit found loaded proves an earlier failed reload is over
    if loaded:
      self._close_reload_incident()
    return True

  def reload(self) -> None:
    """
    Make the supervisor run the unit as it now stands on disk.

    Guarantees:
      - A reload either leaves the unit loaded or raises; a failure opens one error-ledger incident for the
        checkout, and a later reload that loads the unit closes it.

    Notes:
      - Runs supervisor commands that restart the supervised daemon.
      - A launchd reload blocks, up to a bounded time, until the old instance has gone.
      - Writes the checkout's error ledger when a reload fails, or when it succeeds after one that failed.

    Raises:
      UnitSyncError: A failure, when launchd still reports the old unit loaded when the wait for it to go ends,
        launchd reports the unit not loaded after the reload, a systemd command exits non-zero, or the supervisor's
        tool is not installed.
    """

    # Contract:
    # A reload either leaves the unit loaded or raises; a failure opens one error-ledger incident for the
    # checkout, and a later reload that loads the unit closes it.

    # the supervisor's own reload, whose failure the ledger records before it propagates
    try:
      self._reload_supervisor()
    except UnitSyncError as error:
      self._open_reload_incident(error.reason)
      raise

    # a reload that loaded the unit closes the incident an earlier failed one left open
    self._close_reload_incident()

  def _reload_supervisor(self) -> None:
    """
    Run the supervisor commands that load the unit as it now stands on disk.

    Notes:
      - Runs supervisor commands that restart the supervised daemon.
      - A launchd reload blocks, up to a bounded time, until the old instance has gone.

    Raises:
      UnitSyncError: A failure, when launchd still reports the old unit loaded when the wait for it to go ends,
        launchd reports the unit not loaded afterwards, a systemd command exits non-zero, or the supervisor's tool
        is not installed.
    """

    # Domain(install.reconciliation):
    # # A launchd reload drains the old instance, then falls back before it gives up
    # Unloading a unit returns while the old daemon is still exiting. During that teardown launchd still reports
    # the label as present, loading the unit fails with an input/output error, and the legacy load can report
    # success by exit code although it failed. A reload that loaded and checked right away would see the dying
    # instance, count as done, and leave nothing running seconds later.
    # So after unloading, the reload waits until launchd no longer knows the label, checking at a short interval.
    # The wait is bounded by a ceiling set well above the time launchd takes to force-kill an instance that ignores
    # the stop signal, so only a wedged label ever reaches it. A label still present at the ceiling fails the reload
    # rather than loading over it.
    # Once the label is gone, a refused load can still clear on a second try, so the reload tries the modern
    # load, then once more, then the legacy load by path. It counts as done only once launchd reports the label
    # loaded, which by then reflects the new instance.

    # launchd keeps an old plist in memory, so the label is booted out first; a non-zero exit means not loaded
    if self.is_launchd:
      domain = f"gui/{os.getuid()}"
      _run([ _Cmd.LAUNCHCTL, _Cmd.BOOTOUT, f"{domain}/{_LAUNCHD_LABEL.format(self.repo_id)}" ])

      # bootout returns while the old instance still exits; nothing is loaded until the label is gone
      self._wait_gone(self.query_loaded)

      # bootstrap, once more, then the legacy load by path, stopping at the first that exits cleanly
      failures: list[str] = []
      for args in ( [ _Cmd.LAUNCHCTL, _Cmd.BOOTSTRAP, domain, str(self.unit_path) ],
                    [ _Cmd.LAUNCHCTL, _Cmd.BOOTSTRAP, domain, str(self.unit_path) ],
                    [ _Cmd.LAUNCHCTL, _Cmd.LOAD, _Cmd.WRITE_ENABLED, str(self.unit_path) ] ):
        done = _run(args)
        if done.returncode == 0:
          break
        failures.append(f"{' '.join(args)} exited {done.returncode}: {(done.stderr or done.stdout).strip()}")

      # guard: the reload counts only once launchd reports the label loaded
      if not self.query_loaded():
        raise UnitSyncError("; ".join(failures) or f"{_LAUNCHD_LABEL.format(self.repo_id)} not loaded after reload")
      return

    # systemd rereads the unit, enables it at login, and restarts it on the new bytes
    _run_checked([ _Cmd.SYSTEMCTL, _Cmd.USER, _Cmd.DAEMON_RELOAD ])
    _run_checked([ _Cmd.SYSTEMCTL, _Cmd.USER, _Cmd.ENABLE, self.unit_path.name ])
    _run_checked([ _Cmd.SYSTEMCTL, _Cmd.USER, _Cmd.RESTART, self.unit_path.name ])

  def _wait_gone(self, query: Callable[[], bool]) -> None:
    """
    Wait until launchd no longer knows a unit that was booted out.

    Notes:
      - Runs the query repeatedly and blocks, up to a bounded time, until the unit is gone.

    Args:
      query: Reports whether launchd still knows the unit.

    Raises:
      UnitSyncError: A failure, when the unit is still there at the ceiling, or launchd's tool is not installed.
    """
    deadline = time.monotonic() + _BOOTOUT_DRAIN_TIMEOUT
    while query():
      # guard: a label still present at the ceiling is wedged, and loading over it would fail or lie
      if time.monotonic() >= deadline:
        raise UnitSyncError(
          f"{_LAUNCHD_LABEL.format(self.repo_id)} still loaded {_BOOTOUT_DRAIN_TIMEOUT:g}s after bootout")
      time.sleep(_BOOTOUT_POLL_INTERVAL)

  def _open_reload_incident(self, reason: str) -> None:
    """
    Open the checkout's error-ledger incident for a reload that left the unit unloaded.

    Notes:
      - Appends an event to the checkout's error ledger.

    Args:
      reason: Why the reload failed, carried as the incident's detail.
    """
    # the incident is keyed on the checkout, so every failed reload of it folds into one
    error_ledger.record(self.root, {
      IncidentKey.INCIDENT: _RELOAD_INCIDENT.format(self.repo_id), IncidentKey.PHASE: IncidentPhase.OPENED,
      IncidentKey.KIND: IncidentKind.DAEMON_ERROR, IncidentKey.CAUSE: _RELOAD_FAILED_CAUSE,
      IncidentKey.SEVERITY: IncidentSeverity.CRIT, IncidentKey.ACTOR: IncidentActor.SUPERVISOR_UNIT,
      IncidentKey.DETAIL: " ".join(reason.split()),
    })

  def _close_reload_incident(self) -> None:
    """
    Close the checkout's reload incident when one is open.

    Notes:
      - Reads the checkout's error ledger and appends a resolved event only when the incident is open.
    """
    key = _RELOAD_INCIDENT.format(self.repo_id)

    # guard: a ledger that cannot be read leaves the incident as it is, since reporting never breaks the work
    try:
      rows = error_ledger.read_incidents(self.root, state = IncidentState.OPEN)
    except (OSError, ValueError):
      return

    # guard: no open incident for this checkout, so a sync that finds the unit loaded writes nothing
    if not any(row.get(IncidentKey.INCIDENT) == key for row in rows):
      return

    # the unit is loaded again, so the incident closes
    error_ledger.resolve(self.root, key, resolution = _RELOAD_RESOLUTION)

  def sync(self) -> dict[str, str | bool | list[str] | None]:
    """
    Bring this checkout's unit current on this host, reloading the supervisor only when that is needed.

    Guarantees:
      - A refused checkout is left untouched: nothing is written or reloaded, and the gate reads only its settings.
      - A unit already holding the rendered bytes is never rewritten, and a loaded one is never reloaded.
      - A tracked file of the checkout is never written.
      - A sync that leaves the unit loaded, reloaded or not, closes the checkout's open reload incident.
      - A service started at boot is never installed, refreshed or removed here; the report carries the operator's
        command for it, and no other daemon of the checkout is loaded while that service is there.
      - When a job of the checkout runs under a loaded unit as a due change is judged, the change is put off: no
        unit file is touched, the daemon is not restarted, and it is left a request to sync later.

    Notes:
      - Reads settings and the shipped template, writes or removes unit files, and runs supervisor commands.
      - A due change of the service started at boot puts the rendered plist aside under the operator's home for the
        operator's command.
      - A change put off leaves a reload request in the checkout's `.runtime/` directory; a sync that brings the unit
        current removes it.
      - A reload restarts the supervised daemon; one that fails opens an error-ledger incident for the checkout.
      - A change that waits for the operator while no daemon of the checkout is loaded opens the same incident.
      - A launchd reload, or the removal of a login unit left beside the service started at boot, blocks up to a
        bounded time until the old instance has gone.

    Returns:
      The report mapping: the outcome word prefixed by the supervisor kind, the unit path, the repo id, the
      options the unit was rendered with, whether a legacy unit was removed, whether the supervisor was
      reloaded, whether the daemon starts at boot, the command only the operator can run, None when none is due,
      and whether the supervisor has a daemon of the checkout loaded.

    Raises:
      UnitSyncError: When the sync is refused, or a step of it fails.
    """

    # Contract:
    # A refused checkout is left untouched: nothing is written or reloaded, and the gate reads only its settings.

    # Contract:
    # A unit already holding the rendered bytes is never rewritten, and a loaded one is never reloaded.

    # Contract:
    # A tracked file of the checkout is never written.

    # Contract:
    # A sync that leaves the unit loaded, reloaded or not, closes the checkout's open reload incident.

    # Contract:
    # A due change is never made when, at the moment it is judged, a job of the checkout runs under a loaded unit: no
    # unit file is written or removed, no supervisor command stops or restarts the daemon, and the daemon is left a
    # reload request.

    # Contract:
    # A service started at boot is NEVER installed, refreshed or removed by this call, which asks for no password:
    # the report carries the command for the operator, and the daemon that runs goes on. While such a service is
    # installed or loaded, no other daemon of the checkout is EVER loaded.

    # Domain(install.reconciliation):
    # # A supervisor is restarted only when its unit changed or it is not running
    # A running daemon is the project's live worker, and restarting it interrupts whatever job it is driving. The
    # unit is therefore re-rendered on every run but compared with what is installed, and the supervisor is told
    # to reload only when the installed unit changed or nothing is running it. Only the checkout the project names
    # for this host may carry a unit at all.
    # A change that falls due while a loaded daemon may be running a job waits: nothing of the unit is touched and
    # a request is left for the daemon. The daemon has the change made between two passes, when no job of its own
    # runs, and starts no work beside it. With no daemon loaded there is nothing to interrupt, so the change is
    # made at once.

    # the gate comes first: a refused checkout is never touched
    self.require_gate()

    # the options and the rendered unit, then the legacy unit of this checkout leaves before the new one lands
    try:
      login_shell, env_files, dev_mode = self.read_options()
      at_boot = self.is_launchd and self.read_start_at_boot(self.root)
      text = self.render(login_shell = login_shell, env_files = env_files, dev_mode = dev_mode, at_boot = at_boot)
    except (OSError, ValueError) as error:
      raise UnitSyncError(f"cannot render the unit: {error}") from error

    # a service started at boot, wanted or still there, is the operator's to change
    unit_path, command = self.unit_path, None
    if at_boot or self._has_service():
      unit_path = self.service.path
      legacy, reloaded = self._owns_legacy(), False
      state, command = self._sync_service(text if at_boot else None)
      legacy = legacy and state == UnitState.UNCHANGED

    # a change that would cut a running job off waits for the daemon to ask for it again
    elif self._defer(text):
      state, legacy, reloaded = UnitState.DEFERRED, False, False
    else:
      legacy = self.migrate_legacy()

      # the unit is written only when it differs, and the supervisor reloads only for a new unit or a stopped one
      state = self.write(text)
      reloaded = state != UnitState.UNCHANGED or not self.query_loaded()
      if reloaded:
        self.reload()
      else:
        # a unit found loaded without a reload, loaded by the operator or at login, closes an incident left open
        self._close_reload_incident()

      # the unit is current, so a request an earlier sync left has nothing more to ask for
      self._drop_reload_request()

    # only a unit that waits for the operator may leave the checkout without a daemon
    alive = command is None or self._query_service_loaded() or self._find_loaded() is not None

    # the report names the supervisor kind with the outcome
    # waiver: CLI report fields and supervisor-kind prefixes read by the calling skills, not reusable domain keys
    return {
      "state": f"{'launchd' if self.is_launchd else 'systemd'}-{state}", "unit": str(unit_path),
      "repo_id": self.repo_id, "login_shell": login_shell, "env_files": env_files, "dev_mode": dev_mode,
      "legacy_removed": legacy, "reloaded": reloaded, "start_at_boot": at_boot, "operator_command": command,
      "daemon_loaded": alive,
    }

  def _leave_reload_request(self) -> None:
    """
    Leave the daemon a request to sync its unit between two passes, when no job of its own runs.

    Notes:
      - Creates the request file in the checkout's `.runtime/` directory.

    Raises:
      UnitSyncError: A failure, when the request cannot be written.
    """
    request = self.root / RuntimeFile.RELOAD_PENDING
    try:
      request.parent.mkdir(parents = True, exist_ok = True)
      request.touch()
    except OSError as error:
      raise UnitSyncError(f"cannot write reload request {request}: {error}") from error

  def _drop_reload_request(self) -> None:
    """
    Remove the request an earlier sync left for the daemon.

    Notes:
      - Deletes the request file from the checkout's `.runtime/` directory, if it is there.

    Raises:
      UnitSyncError: A failure, when the request cannot be removed.
    """
    try:
      (self.root / RuntimeFile.RELOAD_PENDING).unlink(missing_ok = True)
    except OSError as error:
      raise UnitSyncError(f"cannot remove reload request: {error}") from error

  def _sync_service(self, text: str | None) -> tuple[str, str | None]:
    """
    Judge the service started at boot and prepare what the operator has to do about it.

    Notes:
      - Runs the supervisor's query commands.
      - Puts the rendered plist aside for the operator's command when that command installs it.
      - Beside a current, loaded service, stops and removes a unit started at login and drops the plist and the
        reload request left earlier; while a job runs under a loaded login unit, leaves the daemon a request to do
        it later instead.
      - Opens the checkout's reload incident when no daemon of it is loaded, and closes it when one is.
      - Blocks, up to a bounded time, while a stopped daemon exits.

    Args:
      text: The rendered plist; None when the operator wants the daemon started at login again.

    Returns:
      The outcome word, and the command for the operator; None when the service is current and loaded.

    Raises:
      UnitSyncError: A failure, when the legacy unit file cannot be read, a file cannot be written or removed, a
        unit does not unload, or launchd's tool is not installed.
    """
    loaded = self._query_service_loaded()
    try:
      # a current service is all the checkout needs, so whatever an earlier way of starting left behind goes
      if text is not None and loaded and self.service.is_current(text):
        # guard: the daemon left behind may be running a job, which is not cut off
        if spawn_teardown.has_running_job(self.root) and self._find_loaded() is not None:
          self._leave_reload_request()
          self._close_reload_incident()
          return UnitState.DEFERRED, None
        self._release()
        self.service.unstage()
        self._drop_reload_request()
        self._close_reload_incident()
        return UnitState.UNCHANGED, None

      # the plist waits outside every place a job may write until the operator installs it
      if text is not None:
        self.service.stage(text)
    except OSError as error:
      raise UnitSyncError(f"cannot prepare the service started at boot: {error}") from error

    # with neither service loaded the checkout has no daemon until the operator acts, which the ledger records
    if loaded or self._find_loaded() is not None:
      self._close_reload_incident()
    else:
      self._open_reload_incident(_NO_DAEMON_REASON)
    command = self.service.compose_install(text) if text is not None else self.service.compose_removal(resync = True)
    return UnitState.AWAITING_OPERATOR, command

  def _query_service_loaded(self) -> bool:
    """
    Report whether launchd has this checkout's service started at boot loaded.

    Notes:
      - Runs launchd's query command; changes nothing.

    Returns:
      True when launchd knows the label in the domain of the start at boot.

    Raises:
      UnitSyncError: A failure, when launchd's tool is not installed.
    """
    return _run([ _Cmd.LAUNCHCTL, _Cmd.PRINT, self.service.target ]).returncode == 0

  def _has_service(self) -> bool:
    """
    Report whether this checkout has a service started at boot, installed or loaded.

    Notes:
      - On macOS, checks for the plist file and may run launchd's query command; changes nothing.

    Returns:
      True when its plist is there or launchd knows it; always False where the supervisor is not launchd.

    Raises:
      UnitSyncError: A failure, when launchd's tool is not installed.
    """
    return self.is_launchd and (self.service.is_installed() or self._query_service_loaded())

  def _release(self) -> bool:
    """
    Unload and remove this checkout's own unit, the one the operator's account carries.

    Notes:
      - Runs the supervisor's commands and deletes unit files.
      - Stops the daemon even while it runs a job.
      - Under launchd, blocks up to a bounded time until the daemon has exited.

    Returns:
      True when a unit was unloaded or removed, False when there was none.

    Raises:
      UnitSyncError: A failure, when the legacy unit file cannot be read, the unit does not unload, its file cannot
        be removed, or the supervisor's tool is not installed.
    """
    # a unit under the basename-only name is this checkout's daemon too
    released = self.migrate_legacy()
    if released and self.is_launchd:
      self._wait_gone(lambda: self._query_loaded_as(self.legacy_path))

    # the current unit is unloaded, and its daemon has exited before anything else happens
    if self.is_launchd and self.query_loaded():
      _run([ _Cmd.LAUNCHCTL, _Cmd.BOOTOUT, f"gui/{os.getuid()}/{self.unit_path.stem}" ])
      self._wait_gone(self.query_loaded)
      released = True

    # guard: no unit file is left to remove
    if not self.unit_path.is_file():
      return released

    # systemd forgets the unit by its file, so it is stopped before the file goes; a host without systemd runs none
    if not self.is_launchd and shutil.which(_Cmd.SYSTEMCTL) is not None:
      _run([ _Cmd.SYSTEMCTL, _Cmd.USER, _Cmd.DISABLE, _Cmd.NOW, self.unit_path.name ])
    try:
      self.unit_path.unlink()
    except OSError as error:
      raise UnitSyncError(f"cannot remove unit {self.unit_path}: {error}") from error
    return True

  def release(self) -> dict[str, str | None]:
    """
    Take away the unit started at login, so that the service started at boot can take over.

    Guarantees:
      - Nothing is touched while a job of the checkout runs.
      - The daemon has exited and its unit file is gone when the call returns.

    Notes:
      - Runs the supervisor's commands and deletes the unit files.
      - Blocks, up to a bounded time, until the daemon has exited.

    Returns:
      The report mapping.

    Raises:
      UnitSyncError: A failure, when a job is running, the legacy unit file cannot be read, the unit does not
        unload, its file cannot be removed, or the supervisor's tool is not installed.
    """

    # Contract:
    # Nothing is touched while a job of the checkout runs. When the call returns, the old daemon has exited and its
    # unit file is gone, so it comes back neither now nor after a reboot.

    # limit: a job claimed between this check and the unload is still cut off, have the daemon alone reload if it
    # bites
    # guard: a job is running, and the operator's command stops here with everything as it was
    if spawn_teardown.has_running_job(self.root):
      raise UnitSyncError("an expert job is running; run the command again once it has ended")
    self._release()
    return self._report(UnitState.RELEASED)

  def drain(self) -> dict[str, str | None]:
    """
    Wait until launchd knows this checkout's label no more, whichever way it was started.

    Notes:
      - On macOS, runs launchd's query command repeatedly and blocks up to a bounded time; changes nothing.

    Returns:
      The report mapping.

    Raises:
      UnitSyncError: A failure, when the label is still there at the ceiling, or launchd's tool is not installed.
    """
    # systemd stops a unit before its command returns, so there is nothing to wait for
    if self.is_launchd:
      self._wait_gone(lambda: self._query_service_loaded() or self.query_loaded())
    return self._report(UnitState.DRAINED)

  def remove(self) -> dict[str, str | None]:
    """
    Leave this checkout without a unit on this host.

    Notes:
      - Stops the daemon even while it runs a job: a checkout that may not carry a unit must not go on working.
      - Runs the supervisor's commands and deletes unit files and the plist left for the operator's command.
      - Under launchd, blocks up to a bounded time until the daemon has exited.

    Returns:
      The report mapping; it carries the operator's command when a service started at boot is there.

    Raises:
      UnitSyncError: A failure, when the legacy unit file cannot be read, the unit does not unload, a file cannot be
        removed, or the supervisor's tool is not installed.
    """
    released = self._release()

    # a service started at boot is the operator's to remove
    if self._has_service():
      return self._report(UnitState.AWAITING_OPERATOR, command = self.service.compose_removal(resync = False))
    try:
      self.service.unstage()
    except OSError as error:
      raise UnitSyncError(f"cannot remove {self.service.staged_path}: {error}") from error
    return self._report(UnitState.REMOVED if released else UnitState.ABSENT)

  def restart(self) -> dict[str, str | None]:
    """
    Restart this checkout's daemon under the unit it has.

    Guarantees:
      - No password is needed, whichever way the daemon was started.

    Notes:
      - Runs the supervisor's commands; the process of a service started at boot is signalled instead.
      - A job the daemon is running is cut off.
      - Blocks, up to a bounded time, until a service started at boot runs again.

    Returns:
      The report mapping.

    Raises:
      UnitSyncError: A failure, when the legacy unit file cannot be read, the supervisor's tool is not installed, no
        unit is loaded, the supervisor refuses, the process may not be signalled, or the daemon does not come back.
    """

    # Contract:
    # A restart NEVER needs a password: a service started at boot runs as the operator, so its process is stopped
    # with an ordinary signal and launchd, which keeps the service alive, starts it again.

    # the service started at boot is not the operator's to restart through launchd
    if self._has_service() and self._query_service_loaded():
      self._restart_service()
      return self._report(UnitState.RESTARTED)

    # a stopped systemd unit may still be started; launchd restarts only what it has loaded
    path = self._find_loaded()
    if not self.is_launchd:
      _run_checked([ _Cmd.SYSTEMCTL, _Cmd.USER, _Cmd.RESTART, (path or self.unit_path).name ])
    # guard: nothing is loaded that could be restarted
    elif path is None:
      raise UnitSyncError(f"{self.unit_path.stem} is not loaded")
    else:
      _run_checked([ _Cmd.LAUNCHCTL, _Cmd.KICKSTART, _Cmd.KILL_FIRST, f"gui/{os.getuid()}/{path.stem}" ])
    return self._report(UnitState.RESTARTED)

  def _restart_service(self) -> None:
    """
    End the process of the service started at boot and wait for launchd to start it again.

    Notes:
      - Signals the daemon's process to end, by force if it does not, so a running job is cut off.
      - Runs launchd's query command repeatedly and blocks up to a bounded time.

    Raises:
      UnitSyncError: A failure, when launchd's tool is not installed, the process may not be signalled, or no new
        one appears in time.
    """
    # a process that ignores the request is ended by force, exactly as launchd itself would do
    old = self._query_pid(self.service.target)
    if old is not None:
      self._signal(old, signal.SIGTERM)
      if self._wait_new_pid(old, _BOOTOUT_DRAIN_TIMEOUT, or_none = True) == old:
        self._signal(old, signal.SIGKILL)

    # guard: launchd did not bring the daemon back
    if self._wait_new_pid(old, _RESPAWN_TIMEOUT) in ( None, old ):
      raise UnitSyncError(
        f"{self.service.label} did not start again; run `sudo launchctl kickstart -k {self.service.target}`")

  def _signal(self, pid: int, number: signal.Signals) -> None:
    """
    Send a signal to the daemon's process.

    Notes:
      - Sends an operating-system signal to another process.

    Args:
      pid: Process to signal.
      number: Signal to send.

    Raises:
      UnitSyncError: A failure, when the process belongs to another user.
    """
    try:
      os.kill(pid, number)
    except ProcessLookupError:
      # the process ended by itself, which is what the signal was for
      return
    except PermissionError as error:
      raise UnitSyncError(
        f"process {pid} is not yours; run `sudo launchctl kickstart -k {self.service.target}`") from error

  def _wait_new_pid(self, old: int | None, timeout: float, *, or_none: bool = False) -> int | None:
    """
    Wait until the service started at boot runs under another process than before.

    Notes:
      - Runs launchd's query command repeatedly and blocks until the timeout at most.

    Args:
      old: Process it ran under; None when it ran none.
      timeout: Seconds to wait at most.
      or_none: Whether the old process being gone is enough.

    Returns:
      The process launchd names when the wait ends; None when it names none.

    Raises:
      UnitSyncError: A failure, when launchd's tool is not installed.
    """
    deadline = time.monotonic() + timeout
    while True:
      pid = self._query_pid(self.service.target)

      # the answer is in, or the time is up
      if (pid is None and or_none) or pid not in ( None, old ) or time.monotonic() >= deadline:
        return pid
      time.sleep(_BOOTOUT_POLL_INTERVAL)

  @staticmethod
  def _query_pid(target: str) -> int | None:
    """
    Read the process launchd runs a label under.

    Notes:
      - Runs launchd's query command; changes nothing.

    Args:
      target: The launchd service target.

    Returns:
      The process id; None when the label is not loaded or runs no process.

    Raises:
      UnitSyncError: A failure, when launchd's tool is not installed.
    """
    # limit: launchd documents this output as no interface, so a changed format reads as no process; ask for the
    # process another way if a macOS release drops the line
    done = _run([ _Cmd.LAUNCHCTL, _Cmd.PRINT, target ])
    match = _PID_LINE.search(done.stdout) if done.returncode == 0 else None
    return int(match.group(1)) if match else None

  def query_status(self) -> dict[str, str | int | bool | None]:
    """
    Report which unit supervises this checkout on this host and whether its daemon runs.

    Notes:
      - Runs the supervisor's query commands; changes nothing.

    Returns:
      The report mapping: the state word, the supervisor domain that has the unit, whether a unit file is there,
      the daemon's process when the supervisor names it, the unit path and the repo id.

    Raises:
      UnitSyncError: A failure, when the legacy unit file cannot be read or the supervisor's tool is not installed.
    """
    domain, path, pid = None, self.unit_path, None
    if self.is_launchd and self._query_service_loaded():
      domain, path, pid = SYSTEM_DOMAIN, self.service.path, self._query_pid(self.service.target)
    elif (loaded := self._find_loaded()) is not None:
      path = loaded
      # waiver: supervisor domain words of the report, not reusable domain keys
      domain = "gui" if self.is_launchd else "user"
      pid = self._query_pid(f"gui/{os.getuid()}/{path.stem}") if self.is_launchd else None
    elif self.is_launchd and self.service.is_installed():
      path = self.service.path

    # a loaded unit without a process is between two starts
    state = UnitState.LOADED if domain else UnitState.STOPPED
    if pid is not None or (domain and not self.is_launchd):
      state = UnitState.RUNNING
    # waiver: CLI report fields read by the calling skills, not reusable domain keys
    return {
      "state": state, "domain": domain, "installed": path.is_file(), "pid": pid, "unit": str(path),
      "repo_id": self.repo_id,
    }

  def report_status(self) -> dict[str, str | int | bool | None]:
    """
    Report the status together with whether a change of the service started at boot waits for the operator.

    Notes:
      - Reads settings and the shipped template and runs the supervisor's query commands; changes nothing.

    Returns:
      The status mapping with one more field: True when only the operator's command brings the unit current, None
      when the settings or the template cannot be read.

    Raises:
      UnitSyncError: A failure, when the legacy unit file cannot be read or the supervisor's tool is not installed.
    """
    try:
      awaiting = self._check_awaiting()
    except (OSError, ValueError):
      awaiting = None
    # waiver: CLI report field read by the calling skills, not a reusable domain key
    return { **self.query_status(), "awaiting_operator": awaiting }

  def _check_awaiting(self) -> bool:
    """
    Check whether the service started at boot differs from what the operator asked for.

    Notes:
      - On macOS, reads settings, the shipped template and the installed plist, and runs launchd's query command;
        changes nothing.

    Returns:
      True when it has to be installed, refreshed, loaded or removed.

    Raises:
      OSError: If the settings or the shipped template cannot be read, or the home directory's owner cannot be
        looked up.
      ValueError: If the settings are not valid JSON.
      UnitSyncError: A failure, when launchd's tool is not installed.
    """
    # guard: only launchd starts a daemon in two ways
    if not self.is_launchd:
      return False

    # settings that cannot be read say nothing about what is wanted, so they are read before the gate judges them
    load_section(self.root / SettingsFile.REL, SettingsKey.DAEMON)
    login_shell, env_files, dev_mode = self.read_options()

    # a checkout that may not carry a unit wants no service either
    try:
      self.require_gate()
      wanted = self.read_start_at_boot(self.root)
    except UnitSyncError:
      wanted = False

    # guard: a service nobody wants is there to be removed, or there is none and nothing to do
    if not wanted:
      return self._has_service()
    text = self.render(login_shell = login_shell, env_files = env_files, dev_mode = dev_mode, at_boot = True)
    return not (self._query_service_loaded() and self.service.is_current(text))

  def _report(self, state: str, *, command: str | None = None) -> dict[str, str | None]:
    """
    Build the report of an action other than the sync.

    Args:
      state: The outcome word.
      command: The command only the operator can run, when one is due.

    Returns:
      The report mapping.
    """
    # waiver: CLI report fields read by the calling skills, not reusable domain keys
    return { "state": state, "unit": str(self.unit_path), "repo_id": self.repo_id, "operator_command": command }


def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
  """
  Run one supervisor command and capture its output.

  Notes:
    - Spawns a subprocess and blocks until it exits, with no time limit; a non-zero exit is not an error here.

  Args:
    args: The command line, its tool first.

  Returns:
    The finished process.

  Raises:
    UnitSyncError: A failure, when the tool is not installed on this host.
  """
  # guard: a host without the supervisor's tool cannot carry the unit
  if shutil.which(args[0]) is None:
    raise UnitSyncError(f"{args[0]} not found")
  return subprocess.run(args, capture_output = True, text = True, check = False, encoding = "utf-8",
                        errors = _DECODE_ERRORS)


def _run_checked(args: list[str]) -> None:
  """
  Run one supervisor command that must succeed.

  Notes:
    - Spawns a subprocess and blocks until it exits, with no time limit.

  Args:
    args: The command line, its tool first.

  Raises:
    UnitSyncError: A failure, when the tool is not installed on this host, or the command exits non-zero; the reason
      of the latter carries its output.
  """
  done = _run(args)

  # guard: a failed supervisor command is reported with what it printed, never swallowed
  if done.returncode != 0:
    raise UnitSyncError(f"{' '.join(args)} exited {done.returncode}: {(done.stderr or done.stdout).strip()}")


def is_daemon_alive(root: Path) -> bool:
  """
  Report whether the supervisor runs a daemon of a checkout, whichever way it was started.

  Notes:
    - Runs the supervisor's query commands; changes nothing.

  Args:
    root: Checkout root.

  Returns:
    True while the supervisor runs a daemon process; False when it runs none or the host has no supervisor.

  Raises:
    UnitSyncError: A failure, when a unit of the checkout is there but cannot be read.
  """
  unit = SupervisorUnit(root, platform = sys.platform, home = Path.home())

  # guard: a host without a supervisor has nothing that could be running the daemon
  if shutil.which(_Cmd.LAUNCHCTL if unit.is_launchd else _Cmd.SYSTEMCTL) is None:
    return False
  # waiver: field of the status report, not a reusable domain key
  return unit.query_status()["state"] == UnitState.RUNNING


def cmd_daemon_unit(argv: list[str]) -> int:
  """
  Run the `daemon-unit` subcommand: act on the checkout's supervisor unit and print one JSON line.

  Guarantees:
    - A refusal or a failure exits 1 and prints one JSON line carrying `state` (`refused` or `failed`) and `reason`.

  Notes:
    - Prints one JSON line to standard output.
    - Performs the action's file writes, supervisor commands, process signals and error-ledger events for the
      resolved checkout.
    - A launchd reload, release, drain, removal or restart blocks, up to a bounded time, while the old instance goes
      or the new one starts.

  Args:
    argv: Argument vector after the subcommand name (the action word and `--repo-root`).

  Returns:
    Process exit code: 0 when the action succeeded, its change was put off until a running job ends, or it waits
    for the operator's command; 1 when it was refused or failed.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """

  # Contract:
  # A refusal or a failure exits 1 and prints one JSON line carrying `state` (`refused` or `failed`) and `reason`.

  # the verb's command line: the action word and the checkout the unit belongs to
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core daemon-unit")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("action", choices = [
    UnitAction.SYNC, UnitAction.RELEASE, UnitAction.DRAIN, UnitAction.REMOVE, UnitAction.RESTART, UnitAction.STATUS,
  ])
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--repo-root", default = None, help = "Checkout the daemon runs in (default: cwd)")
  args = parser.parse_args(argv)

  # the unit belongs to the named checkout on this host
  unit = SupervisorUnit(query_repo_root(args.repo_root), platform = sys.platform, home = Path.home())

  # what each action word runs
  actions = {
    UnitAction.SYNC: unit.sync, UnitAction.RELEASE: unit.release, UnitAction.DRAIN: unit.drain,
    UnitAction.REMOVE: unit.remove, UnitAction.RESTART: unit.restart, UnitAction.STATUS: unit.report_status,
  }

  # a refusal and a failure are both reported as one JSON line and a non-zero exit
  try:
    # guard: this code lies where the user can write, so on macOS root never runs it
    if unit.is_launchd and os.geteuid() == 0:
      raise UnitSyncError("run this as the user the daemon runs as, not as root", refused = True)
    report = actions[args.action]()
  except UnitSyncError as error:
    # waiver: CLI report fields read by the calling skills, not reusable domain keys
    print(json.dumps({
      "state": UnitState.REFUSED if error.refused else UnitState.FAILED, "reason": error.reason,
      "unit": str(unit.unit_path), "repo_id": unit.repo_id,
    }))
    return 1

  # the report is the verb's whole output
  print(json.dumps(report))
  return 0
