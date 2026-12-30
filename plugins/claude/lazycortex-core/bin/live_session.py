"""
Start of a live Claude session for a test job, in a sandbox of its own.

A session cannot log in from inside the sandbox of a daemon job, so this one command runs outside it. Everything the
job can write is untrusted here: the test repository, the working copy, the temporary folders and the environment.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  ClaudeSettingsKey,
  DaemonKey,
  LiveSessionFile,
  PluginFile,
  SandboxKey,
  SettingsFile,
  SettingsKey,
  SupervisorKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import daemon_registry  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from link_trust import is_job_writable, query_stable_path  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_local_only_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from live_session_access import (  # pylint: disable=import-error
  SessionAccess,
  SessionRefusedError,
  read_json_object,
  resolve_path,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import live_session_repo  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import plugin_locator  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import provider_env  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import sandbox_scope  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from types import FrameType

  from collections.abc import Iterator


# The exit code that says no session was started
REFUSED_EXIT = 78
# The start of the one line that names the reason
_REFUSED_LINE = "lazy-live-session: refused: {}"
_USAGE = "usage: lazy-live-session <repository> <request> [<key file>]"
# The words of a call without and with a key file
_CALL_LENGTHS = ( 2, 3 )
# What a shell adds to the number of the signal that ended a program
_SIGNAL_EXIT_BASE = 128
# The folder of the running sessions is open to its owner alone
_PRIVATE_MODE = 0o700

# The program a session is, and the search path used besides the caller's
_CLAUDE = "claude"
_FIXED_PATH = ( "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin" )
_USER_BIN = ".local/bin"
# The variable the launcher hands the caller's own search path over in
CALLER_PATH_ENV = "LAZYCORTEX_CALLER_PATH"
_PATH_ENV = "PATH"
_TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"
_CONFIG_DIR_ENV = "CLAUDE_CONFIG_DIR"
# The variables of the caller a session keeps
_PASSED_ENV = ( "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL" )
# What every session is given besides: no self-update, and no file watcher program started by git
_ADDED_ENV = {
  "DISABLE_AUTOUPDATER": "1",
  "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.fsmonitor", "GIT_CONFIG_VALUE_0": "false",
}

# The folder throwaway repositories and key files live under, home-relative
_TMP_ROOT = "tmp"
# The core plugin's name in the install registry
_CORE_PLUGIN = "lazycortex-core"
_MARKETPLACE_SEP = "@"
# Claude Code's own files: the plugin records of a configuration folder and the marketplace a source tree declares
_CLAUDE_DIR = ".claude"
_PLUGINS_DIR = "plugins"
_KNOWN_MARKETPLACES = "known_marketplaces.json"
_INSTALLED_PLUGINS = "installed_plugins.json"
_MARKETPLACE_REL = ".claude-plugin/marketplace.json"
# The date a marketplace record carries; nothing reads it, but a record without one is not accepted
_RECORD_DATE = "2026-01-01T00:00:00.000Z"
# The env file the token is looked up in first
_TOKEN_FILE = "~/.claude/.env"
# The git call that lists the working trees of a checkout, line by line since git before 2.36 knows no `-z` here, and
# the start of each line that names one
_LIST_TREES = ( "worktree", "list", "--porcelain" )
_WORKTREE_PREFIX = "worktree "
_ENCODING = "utf-8"

# Places with keys and logins no session reads, whatever the operator declares
_SECRET_PATHS = (
  "~/.ssh", "~/.aws", "~/.azure", "~/.config", "~/.docker", "~/.gnupg", "~/.kube", "~/.netrc", "~/.git-credentials",
  "~/.npmrc", "~/.pypirc", "~/.claude.json", "~/.claude/.credentials.json", _TOKEN_FILE, "~/Library/Keychains",
)


def filter_path(value: str, untrusted: list[str]) -> str:
  """
  Drop the folders a job could plant a program in from a search path.

  Args:
    value: The search path.
    untrusted: Places a job can write.

  Returns:
    A search path of the folders that really lie outside those places, each where it really lies, in their order and
    without repeats; an entry that is not absolute is dropped.
  """
  # a link on the way could be turned elsewhere after the check, so the folder is judged and named where it lies
  real = [ os.path.realpath(entry) for entry in value.split(os.pathsep) if os.path.isabs(entry) ]
  return os.pathsep.join(entry for entry in dict.fromkeys(real) if not is_job_writable(entry, untrusted))


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class SessionPlugin:
  """
  One plugin a session loads.

  Attributes:
    root: Root of the plugin.
    name: The plugin's name from its manifest.
    version: The plugin's version from its manifest.
    marketplace: The marketplace the plugin belongs to, if any.
    source: Where that marketplace is, in the form Claude Code records it.
  """

  # Root of the plugin
  root: Path
  # The plugin's name from its manifest
  name: str
  # The plugin's version from its manifest
  version: str
  # The marketplace the plugin belongs to
  marketplace: str | None
  # Where that marketplace is, in the form Claude Code records it
  source: dict[str, object]

  @property
  def key(self) -> str:
    """
    The plugin's id in Claude Code's settings and records.
    """
    return self.name if self.marketplace is None else f"{self.name}{_MARKETPLACE_SEP}{self.marketplace}"


# ----------------------------------------------------------------------------------------
class SessionHost:
  """
  The checkout a live session is started for, and what this machine holds for it.

  Attributes:
    worktree: Root of the working tree the command runs in.
    checkout: Main checkout of that working tree.
    access: The access the operator declares for the checkout.
    untrusted: Places a job of any daemon on this machine, or any program, can write.
  """

  def __init__(self, start: Path) -> None:
    """
    Settle the checkout and its declared access.

    Args:
      start: Directory the command runs in.

    Raises:
      SessionRefusedError: If the checkout is not one this machine runs lazycortex for, the operator did not consent,
        the running code could have been written by a job, or git or a settings file cannot be read.
      OSError: If the directory of the supervisor units cannot be listed.
    """
    self.worktree = plugin_locator.query_checkout_toplevel(start).resolve()
    self.checkout = plugin_locator.query_main_checkout(start).resolve()
    trees = self._query_trees()
    self.access = SessionAccess.load(self.checkout)

    # the jobs' places, and the shared temporary folders any program may fill
    self.untrusted = [ *self._query_job_places(trees), str(self.tmp_root), "/tmp/claude",
                       f"/tmp/claude-{os.getuid()}" ]
    self._check_core()

  @property
  def tmp_root(self) -> Path:
    """
    The folder throwaway repositories and key files live under.
    """
    return Path.home() / _TMP_ROOT

  def _query_trees(self) -> set[Path]:
    """
    List the working trees of the checkout, refusing a checkout this machine was never set up for.

    Returns:
      The resolved root of every working tree the checkout lists, its own included.

    Raises:
      SessionRefusedError: If no install record and no daemon unit names the checkout, the checkout does not list the
        working tree as its own, or git cannot read the checkout.
      OSError: If the directory of the supervisor units cannot be listed.
    """

    # Domain(runtime.authorization):
    # # Whose access a test session gets
    # The access of a session belongs to a checkout, and a job can make up a repository with any settings it likes.
    # So the checkout counts only when something outside the job's reach names it: a plugin install made for that
    # very project, or an installed daemon. A linked working tree counts for its main checkout only when the main
    # checkout lists it, since a job can also forge the link that points from the tree to the checkout.

    records = plugin_locator.read_eligible_records(self.checkout, Path.home()).get(_CORE_PLUGIN, [])
    # waiver: external Claude Code registry field name, not an internal key
    installed = any(record.get("projectPath") for record in records)

    # guard: neither an install for this project nor a daemon unit — the repository may be made up
    if not installed and self.checkout not in daemon_registry.read_unit_roots():
      raise SessionRefusedError(f"{self.checkout} is not a checkout lazycortex is installed for")

    # every working tree the checkout itself lists
    trees = { Path(line.removeprefix(_WORKTREE_PREFIX)).resolve()
              for record in live_session_repo.read_git(self.checkout, *_LIST_TREES) for line in record.split("\n")
              if line.startswith(_WORKTREE_PREFIX) }

    # guard: a tree the checkout does not list only claims to belong to it
    if self.worktree not in trees:
      raise SessionRefusedError(f"{self.worktree} is not a working tree of {self.checkout}")
    return trees

  def _query_job_places(self, trees: set[Path]) -> list[str]:
    """
    List the places a job of this repository or of any daemon installed on this machine can write.

    Args:
      trees: Root of every working tree the checkout lists.

    Returns:
      The places, each named once.

    Raises:
      SessionRefusedError: If the sandbox settings of a working tree or of a daemon's checkout cannot be read.
      OSError: If the directory of the supervisor units cannot be listed.
    """
    # a job can hide its working tree from git's list but not from the installed units, so every unit counts; a
    # settings file nobody can read refuses the session, since a job could break it to hide where it writes
    places: list[str] = []
    for tree in sorted({ self.checkout, *trees, *daemon_registry.read_unit_roots() }):
      try:
        places += [ str(tree), *sandbox_scope.query_write_scope(tree) ]
      except (OSError, ValueError) as error:
        raise SessionRefusedError(f"the sandbox settings of {tree} cannot be read: {error}") from error
    return list(dict.fromkeys(places))

  def _check_core(self) -> None:
    """
    Refuse to run from a place a job can write.

    Raises:
      SessionRefusedError: If the running core plugin lies in one.
    """

    # Domain(runtime.job-execution):
    # # Nothing a job wrote starts a test session
    # A test session is started outside the confinement of the job that asks for it. The code that starts it and the
    # session's own program must therefore lie outside every place that job can write, with links followed. A job
    # can hide which working tree it belongs to, so the places of every daemon installed on the machine count, along
    # with those of every working tree of the project. Where each may write follows from the operator's settings.

    root = Path(__file__).resolve().parents[1]

    # guard: code outside the sandbox comes from the installed plugin alone
    if is_job_writable(root, self.untrusted):
      raise SessionRefusedError(f"the lazycortex-core plugin runs from {root}, which a job can write")

  def find_claude(self) -> tuple[str, str]:
    """
    Find the Claude Code program.

    Returns:
      Its path, which no job can turn elsewhere, then the search path a session runs with.

    Raises:
      SessionRefusedError: If the program is not found, or a job could have written it.
    """
    asked = [
      os.environ.get(CALLER_PATH_ENV, ""), os.environ.get(_PATH_ENV, ""), str(Path.home() / _USER_BIN), *_FIXED_PATH,
    ]
    path = filter_path(os.pathsep.join(asked), self.untrusted)
    found = shutil.which(_CLAUDE, path = path)
    program = query_stable_path(found, self.untrusted) if found is not None else None

    # guard: the program itself, links followed, must be out of a job's reach too
    if program is None or is_job_writable(program, self.untrusted):
      raise SessionRefusedError("the claude program is not found outside the places a job can write")
    return program, path

  def read_token(self) -> tuple[str, list[str]]:
    """
    Take the login token the daemon settings name.

    The value comes from env files alone, never from the process environment, because the calling job must not choose
    the login.

    Guarantees:
      - The token appears in no message.

    Notes:
      - Reads the local settings overlay and the env files; an env file that cannot be read is passed over.

    Returns:
      The token, then the env files it was looked for in.

    Raises:
      SessionRefusedError: If the settings name no token, or no readable env file holds it.
      OSError: If the local settings overlay cannot be read.
      ValueError: If the local settings overlay is not valid JSON or its top level is not a JSON object.
    """

    # Contract:
    # The token is returned to the caller alone: it MUST NEVER appear in a message, a refusal included.

    # Domain(runtime.authorization):
    # # Which login a test session runs on
    # A test session runs on the login the project's daemon is told to use, never on whatever login the machine
    # happens to have. The operator names that login in the machine's own untracked settings. Its value is looked
    # for in the personal environment file of Claude Code first, then in the environment files listed for the
    # daemon's service, and the first file that holds it wins. Without a named login, or without a value for it, no
    # session starts.

    daemon = load_local_only_section(self.checkout / SettingsFile.REL, SettingsKey.DAEMON)
    name = daemon.get(DaemonKey.TOKEN_ENV) if isinstance(daemon, dict) else None

    # guard: without a name there is nothing to look for
    if not isinstance(name, str) or not name:
      raise SessionRefusedError("daemon.token_env in the local settings of the checkout names no token")

    # the same files the daemon takes its own environment from
    supervisor = daemon.get(DaemonKey.SUPERVISOR)
    listed = supervisor.get(SupervisorKey.ENV_FILES) if isinstance(supervisor, dict) else None
    files = [ _TOKEN_FILE, *(str(entry) for entry in ( listed if isinstance(listed, list) else [] )) ]
    for file in files:
      try:
        # the files alone are asked: the environment belongs to the calling job, which must not choose the login
        token = provider_env.read_env_file(Path(os.path.expanduser(os.path.expandvars(file))), name)
      except (OSError, ValueError):
        # an unreadable file holds no token for us; its content must not reach a message
        continue
      if token:
        return token, files
    raise SessionRefusedError(f"the token {name} is not found in {', '.join(files)}")

  def resolve_plugin(self, entry: str) -> SessionPlugin:
    """
    Find one declared plugin and check it.

    Args:
      entry: `<name>@<marketplace>` for an installed plugin, else a path in the working tree.

    Returns:
      The plugin.

    Raises:
      SessionRefusedError: If the plugin is not installed for the checkout, lies outside the working tree, is not a
        plugin, brings a service, or a JSON file that describes it cannot be read.
    """

    # Domain(runtime.job-execution):
    # # Which plugins a test session loads
    # The operator names the plugins of a test session. Each one is either a plugin installed for that very project,
    # from the marketplace it was named with, or a plugin from the working copy under test, which a link may not lead
    # out of. A plugin that brings a service of its own, such as a language server or a monitor, is refused, because
    # the service would run beside the session and outside its sandbox.

    if _MARKETPLACE_SEP in entry:
      marketplace: str | None = entry.partition(_MARKETPLACE_SEP)[2]
      root = self._find_installed(entry)
      known = read_json_object(Path.home() / _CLAUDE_DIR / _PLUGINS_DIR / _KNOWN_MARKETPLACES).get(str(marketplace))
      source = known if isinstance(known, dict) else {}
    else:
      root = ( self.worktree / entry ).resolve()

      # guard: a link in the working tree must not lead out of it
      if not root.is_relative_to(self.worktree):
        raise SessionRefusedError(f"the plugin {entry} lies outside {self.worktree}")
      # waiver: external marketplace manifest field name, not an internal key
      declared = read_json_object(self.worktree / _MARKETPLACE_REL).get("name")
      marketplace = declared if isinstance(declared, str) and declared else None
      source = {
        # waiver: external Claude Code marketplace record shape, not internal keys
        "source": { "source": "directory", "path": str(self.worktree) }, "installLocation": str(self.worktree),
      }

    # a plugin is judged where it really lies, whatever named it
    live_session_repo.check_plugin(root)
    manifest = read_json_object(root / PluginFile.MANIFEST_DIR / PluginFile.MANIFEST)
    return SessionPlugin(
      root = root, name = str(manifest.get(PluginFile.NAME, root.name)),
      version = str(manifest.get(PluginFile.VERSION, "")), marketplace = marketplace, source = source,
    )

  def _find_installed(self, entry: str) -> Path:
    """
    Find the install of a plugin this checkout uses.

    Args:
      entry: The plugin's `<name>@<marketplace>` id.

    Returns:
      Resolved root of the install.

    Raises:
      SessionRefusedError: If the registry records no such install for the checkout.
    """
    root = plugin_locator.installed_plugin_root(entry.partition(_MARKETPLACE_SEP)[0], self.checkout, Path.home())
    registry = plugin_locator.read_registry(Path.home()) or {}
    plugins = registry.get(_PLUGINS_DIR, registry)
    records = plugins.get(entry) if isinstance(plugins, dict) else None

    # guard: the same name from another marketplace is another plugin
    # waiver: external Claude Code registry field name, not an internal key
    if root is None or not any(isinstance(item, dict) and item.get("installPath") == str(root)
                               for item in ( records if isinstance(records, list) else [] )):
      raise SessionRefusedError(f"the plugin {entry} is not installed for {self.checkout}")
    return root.resolve()


# ----------------------------------------------------------------------------------------
class LiveSession:
  """
  One live Claude session in a throwaway repository.
  """

  def __init__(self, host: SessionHost, repo: Path, request: str, *, key_file: str | None = None) -> None:
    """
    Check everything the session is given.

    Args:
      host: The checkout the session is started for.
      repo: The throwaway repository.
      request: The text the session is given.
      key_file: Path of the key file, if the call names one.

    Raises:
      SessionRefusedError: If the request, the repository, the access it asks for, the key file or a plugin is not
        accepted.
    """
    # guard: a request that looks like an option would be read as one
    if not request.strip() or request.startswith("-"):
      raise SessionRefusedError("the request must be a text that does not start with a dash")
    live_session_repo.check_repository(repo, host.tmp_root)
    if host.access.mark is not None:
      live_session_repo.check_mark(repo, host.access.mark)

    # everything below works on the place the repository really is
    self._host = host
    self._repo = repo.resolve()
    self._request = request
    self._key = None if key_file is None else self._resolve_key(key_file)
    self._hosts, self._write = host.access.narrow(self._repo)
    self._plugins = [ host.resolve_plugin(entry) for entry in host.access.plugins ]

  def _resolve_key(self, entry: str) -> Path:
    """
    Check the key file.

    Args:
      entry: Its path as the call names it.

    Returns:
      Its resolved path.

    Raises:
      SessionRefusedError: If the project uses no key file, the path names an unknown user, or it is not a file under
        the temporary folder.
    """

    # Domain(runtime.authorization):
    # # A test session is handed only a throwaway key
    # A product that needs a key of its own gets one in a test session only when the operator has named the variable
    # that tells the session where the key file is. The file must lie in the folder for throwaway files, with links
    # followed, so that a job cannot hand the session a real key from elsewhere on the machine.

    # guard: without a declared variable the session could not find the file
    if self._host.access.key_env is None:
      raise SessionRefusedError("live_session declares no key_env, so a key file is not accepted")
    path = Path(resolve_path(entry, Path.cwd()))

    # guard: a link must not hand the session a real key from elsewhere
    if not path.is_file() or not path.is_relative_to(self._host.tmp_root.resolve()):
      raise SessionRefusedError(f"the key file must be a file under {self._host.tmp_root}")
    return path

  def _build_settings(self, config: Path, token_files: list[str]) -> dict[str, object]:
    """
    Build the settings that confine the session.

    Args:
      config: The session's configuration folder.
      token_files: Env files the login token is looked for in; the session may read none of them.

    Returns:
      The settings `claude` is given on its command line.

    Raises:
      SessionRefusedError: If a settings file of the repository cannot be read.
    """

    # Domain(runtime.job-execution):
    # # How a test session is confined
    # The session runs in a sandbox of its own, which it can neither leave nor start without. Commands write in the
    # test repository and in the further places settled for it within what the operator allows, and reach only the
    # hosts settled the same way. Places with keys and logins are closed to commands and to the session's own file
    # tools alike, and the login the session runs on is hidden from its commands. Hooks, servers of tools, web tools
    # and commands embedded in skills are off, because they would run outside the sandbox. A plugin the repository
    # switches on but the operator did not name stays off.

    access = self._host.access
    named = [ os.path.expanduser(os.path.expandvars(entry)) for entry in [ *_SECRET_PATHS, *token_files ] ]

    # a closed place that is a link is closed at its real location too, or it could be read there
    secrets = list(dict.fromkeys(
      place for entry in [ *named, *access.deny_read ] for place in ( entry, os.path.realpath(entry) )))
    roots = [ str(plugin.root) for plugin in self._plugins ]
    keys = [] if self._key is None else [ str(self._key) ]
    names = { plugin.key for plugin in self._plugins }
    enabled = live_session_repo.read_enabled_plugins(self._repo)
    write = [ str(self._repo), *self._write ]
    # waiver: external Claude Code settings field names and permission rules, not internal keys
    return {
      SettingsKey.SANDBOX: {
        SandboxKey.ENABLED: True,
        "failIfUnavailable": True,
        "autoAllowBashIfSandboxed": True,
        "allowUnsandboxedCommands": False,
        SandboxKey.EXCLUDED_COMMANDS: [],
        "network": {
          "allowedDomains": self._hosts, "strictAllowlist": True, "allowLocalBinding": access.local_binding,
        },
        "filesystem": {
          "allowRead": [ *write, *roots, str(config / _PLUGINS_DIR), *access.read, *keys ],
          "allowWrite": write,
          "denyRead": secrets,
        },
        "credentials": { "envVars": [ { "name": _TOKEN_ENV, "mode": "deny" } ] },
      },
      "disableAllHooks": True,
      "disableSkillShellExecution": True,
      "includeGitInstructions": False,
      "allowedMcpServers": [],
      ClaudeSettingsKey.AUTO_MEMORY_ENABLED: False,
      ClaudeSettingsKey.ENABLED_PLUGINS: { key: value and key in names for key, value in enabled.items() },
      ClaudeSettingsKey.PERMISSIONS: {
        "blockWritesOutsideWorkingDirectories": True,
        "allow": [
          "Bash", "Skill", "Agent", *(f"Edit(/{entry}/**)" for entry in write),
          *(f"Read(/{entry}/**)" for entry in [ *write, *roots, *access.read ]),
          *(f"Read(/{entry})" for entry in keys),
        ],
        "deny": [
          "WebFetch", "WebSearch",
          *(f"Read(/{entry})" for entry in secrets), *(f"Read(/{entry}/**)" for entry in secrets),
        ],
      },
    }

  def _write_config(self, config: Path) -> None:
    """
    Record the plugins of a marketplace as installed for the repository in a configuration folder.

    Args:
      config: The folder.

    Raises:
      OSError: If a record cannot be written.
    """
    # a plugin with dependencies loads only when the marketplace that holds them is known
    listed = [ plugin for plugin in self._plugins if plugin.marketplace is not None ]
    # waiver: external Claude Code marketplace and registry record shapes, not internal keys
    known = { plugin.marketplace: { "lastUpdated": _RECORD_DATE, **plugin.source, "autoUpdate": False }
              for plugin in listed if plugin.source }
    records = { plugin.key: [ {
      "scope": "project", "projectPath": str(self._repo), "installPath": str(plugin.root), "version": plugin.version,
    } ] for plugin in listed }

    # both files sit where Claude Code looks for them
    folder = config / _PLUGINS_DIR
    folder.mkdir()
    installed = { "version": 2, "plugins": records }
    for name, document in ( ( _KNOWN_MARKETPLACES, known ), ( _INSTALLED_PLUGINS, installed ) ):
      ( folder / name ).write_text(json.dumps(document, indent = 2) + "\n", encoding = _ENCODING)

  def run(self) -> int:
    """
    Run the session to its end.

    Guarantees:
      - The login token reaches `claude` in one environment variable, never on its command line.
      - The configuration folder does not outlive the session, whether it ends by itself or is asked to stop.

    Notes:
      - The session writes to the standard output and error of this process.
      - Configuration folders that killed sessions left behind are removed too.

    Returns:
      The exit code of `claude`, or 128 plus the number of the signal that killed it.

    Raises:
      SessionRefusedError: If the program or the token is not found, the program cannot be started, no configuration
        folder can be made, or a settings file of the repository cannot be read.
      OSError: If the configuration folder cannot be filled, or a local settings overlay cannot be read.
      ValueError: If the local settings overlay of the checkout cannot be parsed.
      SystemExit: If the process is asked to stop while the session runs.
    """

    # Contract:
    # The token MUST travel in the environment of `claude` alone, never in an argument, where every program of the
    # machine could read it.

    # Contract:
    # The configuration folder of a session MUST NOT outlive it, whether the session ends by itself or is asked to
    # stop.

    claude, path = self._host.find_claude()
    token, token_files = self._host.read_token()
    env = { name: os.environ[name] for name in _PASSED_ENV if name in os.environ }
    env |= { **_ADDED_ENV, _PATH_ENV: path, _TOKEN_ENV: token }
    if self._key is not None and self._host.access.key_env is not None:
      env[self._host.access.key_env] = str(self._key)

    # the configuration folder lives exactly as long as the session
    with _open_config() as config:
      self._write_config(config)
      env[_CONFIG_DIR_ENV] = str(config)
      # waiver: command-line arguments of the external `claude` program, not reusable domain keys
      command = [
        claude, "-p", "--permission-mode", "dontAsk", "--strict-mcp-config", "--setting-sources", "project",
        "--no-session-persistence", "--settings", json.dumps(self._build_settings(config, token_files)),
      ]
      for plugin in self._plugins:
        command += [ "--plugin-dir", str(plugin.root) ]
      try:
        done = subprocess.run([ *command, "--", self._request ], env = env, cwd = self._repo,
                              stdin = subprocess.DEVNULL, check = False)
      except OSError as error:
        raise SessionRefusedError(f"claude cannot be started: {error.strerror}") from error
    return done.returncode if done.returncode >= 0 else _SIGNAL_EXIT_BASE - done.returncode


def _is_running(pid: str) -> bool:
  """
  Tell whether a process still runs.

  Args:
    pid: Its number as text.

  Returns:
    `False` when no such process exists or the text is no number.
  """
  try:
    os.kill(int(pid), 0)
  except PermissionError:
    return True
  except (ProcessLookupError, ValueError, OverflowError):
    return False
  return True


def _stop(signum: int, _frame: FrameType | None) -> None:
  """
  Turn a request to stop into an ordinary exit, so the cleanup runs.

  Args:
    signum: Number of the signal.

  Raises:
    SystemExit: Always, with the exit code a shell gives for the signal.
  """
  raise SystemExit(_SIGNAL_EXIT_BASE + signum)


@contextlib.contextmanager
def _open_config() -> Iterator[Path]:
  """
  Provide a fresh configuration folder and remove it afterwards.

  Notes:
    - Also removes the folders of sessions that were killed before they could clean up.

  Yields:
    The folder.

  Raises:
    SessionRefusedError: If the folder cannot be made.
  """
  state = Path.home() / LiveSessionFile.STATE_DIR
  try:
    state.mkdir(parents = True, exist_ok = True, mode = _PRIVATE_MODE)
    # a folder's name starts with the number of the process that made it
    for name in os.listdir(state):
      if not _is_running(name.partition("-")[0]):
        shutil.rmtree(state / name, ignore_errors = True)
    config = Path(tempfile.mkdtemp(prefix = f"{os.getpid()}-", dir = state)).resolve()
  except OSError as error:
    raise SessionRefusedError(f"no configuration folder can be made in {state}: {error.strerror}") from error

  # a stop request must reach the cleanup below
  previous = { number: signal.signal(number, _stop) for number in ( signal.SIGTERM, signal.SIGHUP ) }
  try:
    yield config
  finally:
    for number, handler in previous.items():
      signal.signal(number, handler)
    shutil.rmtree(config, ignore_errors = True)


def cmd_live_session(argv: list[str]) -> int:
  """
  Run the `live-session` verb: one request to one live session in a throwaway repository.

  A file that cannot be read or written, or whose content cannot be parsed, is answered with a refusal like any other
  reason that stops the call.

  Guarantees:
    - A refusal starts no session, prints one line that starts with `lazy-live-session: refused:` and names the
      reason to standard error, and returns `REFUSED_EXIT`.

  Notes:
    - A session that starts writes to the standard output and error of this process.

  Args:
    argv: The repository, the request and, for a project that uses one, the key file.

  Returns:
    The exit code of the session, or `REFUSED_EXIT` when none was started.

  Raises:
    SystemExit: If the process is asked to stop while the session runs.
  """

  # Contract:
  # A refusal MUST start no session, print one line that starts with `lazy-live-session: refused:` to standard error
  # and return `REFUSED_EXIT`. A tester tells by that line and that code a limit of the environment from a failure of
  # the product.

  try:
    # guard: the call has two words, or three with a key file
    if len(argv) not in _CALL_LENGTHS:
      raise SessionRefusedError(_USAGE)
    repo, request, *rest = argv
    key_file = rest[0] if rest else None
    place = Path(resolve_path(repo, Path.cwd()))
    return LiveSession(SessionHost(Path.cwd()), place, request, key_file = key_file).run()
  # a file that cannot be read or written stops the call before the session starts, so it is a refusal too; Python
  # 3.12 raises `RuntimeError` for a looping link
  except ( SessionRefusedError, OSError, RuntimeError, ValueError ) as refusal:
    # a reason of several lines, such as git's own, still makes one line
    print(_REFUSED_LINE.format(" ".join(str(refusal).split())), file = sys.stderr)
    return REFUSED_EXIT
