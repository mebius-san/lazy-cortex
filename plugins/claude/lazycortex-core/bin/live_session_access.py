"""
Access an operator declares for the live Claude sessions of a checkout's test jobs.

The declaration is the `live_session` section of the untracked `lazy.settings.local.json`. It is the ceiling of every
session: the repository a job prepares may ask for less, never for more.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import LiveSessionKey, SettingsFile, SettingsKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_local_only_section  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterable


# The keys each block of the section may carry; anything else is a typo or an access nobody grants
_SECTION_KEYS = frozenset({
  LiveSessionKey.ENABLED, LiveSessionKey.PLUGINS, LiveSessionKey.NETWORK, LiveSessionKey.FILESYSTEM,
  LiveSessionKey.KEY_ENV, LiveSessionKey.REPO_MARK, SettingsKey.VERSION,
})
_NETWORK_KEYS = frozenset({ LiveSessionKey.ALLOWED_DOMAINS, LiveSessionKey.ALLOW_LOCAL_BINDING })
_FILESYSTEM_KEYS = frozenset({ LiveSessionKey.ALLOW_READ, LiveSessionKey.ALLOW_WRITE, LiveSessionKey.DENY_READ })
_MARK_KEYS = frozenset({ LiveSessionKey.MARK_FILE, LiveSessionKey.MARK_KEY })

# The names of the two blocks a test repository asks in, for the messages
_ASKED_NETWORK = f"{SettingsKey.SANDBOX}.{LiveSessionKey.NETWORK}"
_ASKED_FILESYSTEM = f"{SettingsKey.SANDBOX}.{LiveSessionKey.FILESYSTEM}"

# What starts a variable in a path; one left after expansion names a variable that is not set
_VARIABLE_SIGN = "$"

# The wildcard of a host pattern, and the form of it Claude Code itself understands
_WILDCARD = "*"
_SUBDOMAIN_PREFIX = "*."

# The shape of a variable name the operator may choose for the key file
_VARIABLE_NAME = re.compile(r"[A-Z][A-Z0-9_]*")
# The start of the variables Claude Code, git and the dynamic loader read, none of which may carry a job's path
_RESERVED_PREFIXES = ( "ANTHROPIC_", "CLAUDE", "DISABLE_", "DYLD_", "GIT_", "LAZY", "LC_", "LD_", "NODE_", "PYTHON" )
# The variables a session is given anyway
_RESERVED_NAMES = frozenset({ "HOME", "USER", "LOGNAME", "PATH", "SHELL", "LANG", "TMPDIR", "BASH_ENV", "ENV" })


# ----------------------------------------------------------------------------------------
class SessionRefusedError(Exception):
  """
  Reason a live session is not started.
  """


def read_json_object(path: Path) -> dict[str, object]:
  """
  Read a JSON object from a file.

  Args:
    path: File to read.

  Returns:
    The object, empty when the file does not exist.

  Raises:
    SessionRefusedError: If the file cannot be read or does not hold a JSON object.
  """
  # guard: an absent file declares nothing
  if not path.exists():
    return {}

  # an unreadable file is a refusal, never an empty declaration
  try:
    # waiver: stdlib encoding idiom
    loaded = json.loads(path.read_text(encoding = "utf-8"))
  except (OSError, ValueError) as error:
    raise SessionRefusedError(f"{path} cannot be read: {error}") from error

  # guard: only an object carries keys
  if not isinstance(loaded, dict):
    raise SessionRefusedError(f"{path} is not a JSON object")
  return loaded


def _read_block(parent: dict[str, object], key: str, known: frozenset[str], where: str) -> dict[str, object]:
  """
  Take one nested object of a declaration and check its keys.

  Args:
    parent: The object that holds the block.
    key: Name of the block.
    known: The keys the block may carry.
    where: Dotted name of the parent, for the message.

  Returns:
    The block, empty when it is absent.

  Raises:
    SessionRefusedError: If the block is not an object or carries an unknown key.
  """
  block = parent.get(key, {})

  # guard: a block of another type cannot be read as one
  if not isinstance(block, dict):
    raise SessionRefusedError(f"{where}.{key} is not an object")
  _check_keys(block, known, f"{where}.{key}")
  return block


def _check_keys(block: dict[str, object], known: frozenset[str], where: str) -> None:
  """
  Refuse an object that carries a key nobody reads.

  Args:
    block: The object to check.
    known: The keys it may carry.
    where: Dotted name of the object, for the message.

  Raises:
    SessionRefusedError: If the object carries an unknown key.
  """
  # guard: an unread key would leave the operator believing in an access or a ban that does not exist
  if (extra := sorted(set(block) - known)):
    raise SessionRefusedError(f"{where} carries unknown keys: {', '.join(extra)}")


def _read_strings(block: dict[str, object], key: str, where: str) -> list[str]:
  """
  Take one list of non-blank strings of a declaration.

  Args:
    block: The object that holds the list.
    key: Name of the list.
    where: Dotted name of the object, for the message.

  Returns:
    The entries in order, empty when the list is absent.

  Raises:
    SessionRefusedError: If the value is not a list of non-blank strings.
  """
  found = block.get(key, [])

  # guard: a value of another shape is refused rather than read as nothing
  if not isinstance(found, list) or not all(isinstance(item, str) and item.strip() for item in found):
    raise SessionRefusedError(f"{where}.{key} is not a list of strings")
  return found


def is_host_covered(host: str, patterns: Iterable[str]) -> bool:
  """
  Tell whether the declared hosts cover one host.

  Args:
    host: The host asked for, or a wildcard entry.
    patterns: The declared entries.

  Returns:
    `True` when an entry equals the host, a leading `*.` entry names a domain above it, or an entry with a `*`
    elsewhere matches it with one run of characters without a dot; a host that holds `*` itself is covered only by an
    equal entry.
  """

  # Domain(runtime.authorization):
  # # Which hosts a test session may reach
  # The operator declares the hosts for all sessions of a project, and one test repository may ask for some of them.
  # A leading wildcard stands for every host below a domain, at any depth. A wildcard inside a name stands for the
  # part that changes with every deployment of a staging server, so it never crosses a dot into another domain. A
  # repository cannot ask for a wildcard of its own: only the very entry the operator declared passes.

  asked = host.lower()
  for pattern in ( entry.lower() for entry in patterns ):
    # an equal entry covers anything, a wildcard included
    if asked == pattern:
      return True

    # guard: a wildcard is covered by nothing but itself
    if _WILDCARD in asked:
      continue

    # a leading wildcard reaches every depth, any other one stays inside its part of the name
    tail = pattern.removeprefix(_SUBDOMAIN_PREFIX)
    lead = r".+\." if tail != pattern else ""
    if re.fullmatch(lead + re.escape(tail).replace(r"\*", r"[^.]*"), asked):
      return True
  return False


def _expand_home(entry: str) -> Path:
  """
  Replace the leading `~` of a path as written with the home folder it names.

  Args:
    entry: The path as written.

  Returns:
    The path, relative when it was written so.

  Raises:
    SessionRefusedError: If the path names the home folder of a user this machine does not know.
  """
  try:
    return Path(entry).expanduser()
  except RuntimeError as error:
    raise SessionRefusedError(f"no home folder is known for the path {entry}") from error


def resolve_ban(entry: str) -> str:
  """
  Bring a place the operator closes to an absolute path.

  Notes:
    - Reads the process environment to expand the variables.

  Args:
    entry: Place as written, optionally with a leading `~` and variables.

  Returns:
    The absolute path, its links not followed.

  Raises:
    SessionRefusedError: If the place is relative, still holds a `$` after expansion, as an unset variable leaves
      one, or names an unknown user.
  """
  path = _expand_home(os.path.expandvars(entry))

  # guard: a ban that names no certain place would close nothing
  if not path.is_absolute() or _VARIABLE_SIGN in str(path):
    raise SessionRefusedError(f"live_session closes a place that is not an absolute path: {entry}")
  return str(path)


def resolve_path(entry: str, base: Path | None = None) -> str:
  """
  Bring a declared path to the location it really names.

  Notes:
    - Variables in the path are not expanded.
    - Reads the file system to follow the links.

  Args:
    entry: Path as written, optionally with a leading `~`.
    base: Directory a relative path is taken from; with `None`, a relative path is refused.

  Returns:
    The absolute path with every symlink followed.

  Raises:
    SessionRefusedError: If the path is relative and no base is given, or it names an unknown user.
  """
  path = _expand_home(entry)

  # guard: a relative path of the operator's section has nothing to be relative to
  if not path.is_absolute() and base is None:
    raise SessionRefusedError(f"live_session names a relative path: {entry}")
  return str(( path if base is None else base / path ).resolve())


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class SessionAccess:
  """
  Access the operator declares for the live sessions of one checkout.

  Attributes:
    plugins: The plugins a session loads, as written.
    hosts: The hosts a session may reach, wildcards included.
    local_binding: Whether commands of a session may listen on local ports.
    read: Resolved paths a session may read besides its repository and plugins.
    write: Resolved paths a session may write besides its repository.
    deny_read: Places with keys and logins the operator adds to the closed ones, as absolute paths.
    key_env: The variable a session finds the path of its key file in, if the project uses one.
    mark: The file and the key that mark a repository as a test one, if the project demands a mark.
  """

  # The plugins a session loads, as written
  plugins: tuple[str, ...]
  # The hosts a session may reach, wildcards included
  hosts: tuple[str, ...]
  # Whether commands of a session may listen on local ports
  local_binding: bool
  # Resolved paths a session may read besides its repository and plugins
  read: tuple[str, ...]
  # Resolved paths a session may write besides its repository
  write: tuple[str, ...]
  # Places with keys and logins the operator adds to the closed ones, as absolute paths
  deny_read: tuple[str, ...]
  # The variable a session finds the path of its key file in
  key_env: str | None
  # The file and the key that mark a repository as a test one
  mark: tuple[str, str] | None

  @classmethod
  def load(cls, checkout: Path) -> SessionAccess:
    """
    Read the access from the local settings overlay of a checkout.

    Guarantees:
      - Only the local overlay counts; the tracked settings file never grants anything.
      - Access is granted only when `enabled` is the literal `true`.
      - A key the declaration does not define refuses the session; it is never skipped.

    Notes:
      - Reads the local overlay, the file system to follow links, and the environment to expand the closed places.

    Args:
      checkout: Root of the checkout.

    Returns:
      The declared access.

    Raises:
      SessionRefusedError: If the settings cannot be read, the operator did not consent, a key is unknown, or a value
        is not acceptable.
    """

    # Contract:
    # Only the untracked local overlay grants a session access. A job can write the tracked settings file, so that
    # file MUST NEVER grant a session anything.

    # Contract:
    # Access is granted only when `enabled` is the literal `true`; any other value MUST be refused.

    # Contract:
    # A key the declaration does not define MUST refuse the session rather than be skipped, so the operator never
    # believes in an access or a ban that does not exist.

    # Domain(runtime.authorization):
    # # Only the operator opens test sessions
    # A project has test sessions only after its operator has consented with a plain yes in the machine's own
    # untracked settings. A job can write the tracked settings, so nothing there grants anything. Beside the
    # consent the operator declares what every session gets at most: the plugins, the hosts, the places to read and
    # write, and whether its commands may listen on local ports. A declaration with an entry that nothing reads
    # stops the session, so the operator never believes in a grant or a ban that does not exist.

    name = SettingsKey.LIVE_SESSION
    try:
      section = load_local_only_section(checkout / SettingsFile.REL, name)
    except (OSError, ValueError) as error:
      raise SessionRefusedError(f"the settings of {checkout} cannot be read: {error}") from error

    # guard: no literal consent, no session
    if not isinstance(section, dict) or section.get(LiveSessionKey.ENABLED) is not True:
      raise SessionRefusedError(f"live sessions are not allowed for {checkout}: the operator allows them with "
                                "/lazy-core.install")

    # the blocks of the section, each with the keys it may carry
    _check_keys(section, _SECTION_KEYS, name)
    network = _read_block(section, LiveSessionKey.NETWORK, _NETWORK_KEYS, name)
    filesystem = _read_block(section, LiveSessionKey.FILESYSTEM, _FILESYSTEM_KEYS, name)
    binding = network.get(LiveSessionKey.ALLOW_LOCAL_BINDING, False)

    # guard: a switch that is not a boolean says nothing certain
    if not isinstance(binding, bool):
      switch = f"{LiveSessionKey.NETWORK}.{LiveSessionKey.ALLOW_LOCAL_BINDING}"
      raise SessionRefusedError(f"{name}.{switch} is not a boolean")

    # every list in its declared order
    files = f"{name}.{LiveSessionKey.FILESYSTEM}"
    return cls(
      plugins = tuple(_read_strings(section, LiveSessionKey.PLUGINS, name)),
      hosts = tuple(_read_strings(network, LiveSessionKey.ALLOWED_DOMAINS, f"{name}.{LiveSessionKey.NETWORK}")),
      local_binding = binding,
      read = tuple(resolve_path(item) for item in _read_strings(filesystem, LiveSessionKey.ALLOW_READ, files)),
      write = tuple(resolve_path(item) for item in _read_strings(filesystem, LiveSessionKey.ALLOW_WRITE, files)),
      deny_read = tuple(resolve_ban(item) for item in _read_strings(filesystem, LiveSessionKey.DENY_READ, files)),
      key_env = cls._read_key_env(section),
      mark = cls._read_mark(section),
    )

  @staticmethod
  def _read_key_env(section: dict[str, object]) -> str | None:
    """
    Take the name of the key file variable.

    Args:
      section: The `live_session` section.

    Returns:
      The variable name, or `None` when the section names none.

    Raises:
      SessionRefusedError: If the value is not a free variable name.
    """
    name = section.get(LiveSessionKey.KEY_ENV)

    # guard: a project without a key file names no variable
    if name is None:
      return None

    # guard: a variable the session or its tools read already cannot carry a path the job chose
    if (not isinstance(name, str) or not _VARIABLE_NAME.fullmatch(name) or name in _RESERVED_NAMES
        or name.startswith(_RESERVED_PREFIXES)):
      raise SessionRefusedError(f"live_session.{LiveSessionKey.KEY_ENV} is not a usable variable name: {name!r}")
    return name

  @staticmethod
  def _read_mark(section: dict[str, object]) -> tuple[str, str] | None:
    """
    Take the mark a test repository must carry.

    Args:
      section: The `live_session` section.

    Returns:
      The repository-relative file and its key, or `None` when the section demands no mark.

    Raises:
      SessionRefusedError: If the mark is not an object, carries an unknown key, or names no file or no key.
    """
    # guard: a project without a mark accepts every repository under the temporary root
    if LiveSessionKey.REPO_MARK not in section:
      return None
    mark = _read_block(section, LiveSessionKey.REPO_MARK, _MARK_KEYS, SettingsKey.LIVE_SESSION)
    file, key = mark.get(LiveSessionKey.MARK_FILE), mark.get(LiveSessionKey.MARK_KEY)

    # guard: half a mark would be read as no demand at all
    if not isinstance(file, str) or not file or not isinstance(key, str) or not key:
      raise SessionRefusedError(f"live_session.{LiveSessionKey.REPO_MARK} must name a file and a key")
    return file, key

  def narrow(self, repo: Path) -> tuple[list[str], list[str]]:
    """
    Settle the hosts and the extra write paths of a session in one repository.

    Guarantees:
      - Every returned host is covered by a declared one, and every returned path, with links followed, lies in the
        repository or in a declared write path.
      - A request beyond the declared access is refused, never trimmed.
      - A repository whose local overlay has a `sandbox` section gets no host and no write path that the section does
        not ask for.

    Args:
      repo: Resolved root of the test repository.

    Returns:
      The hosts, then the resolved write paths. A repository whose local overlay has a `sandbox` section gets exactly
      what that section asks for; any other gets every declared write path and every declared host Claude Code
      understands.

    Raises:
      SessionRefusedError: If the repository asks for a host or a path outside the declared access, or its lists
        cannot be read.
    """

    # Contract:
    # Every returned host is covered by a declared one, and every returned path, with links followed, lies in the
    # repository or in a declared write path.

    # Contract:
    # A request for a host or a path beyond the declared access MUST be refused, never trimmed.

    # Contract:
    # A repository whose local overlay has a `sandbox` section gets no host and no write path that the section does
    # not ask for; a list it omits is empty.

    # Domain(runtime.authorization):
    # # A test repository asks for less, never for more
    # The operator's declaration is the ceiling of every test session. A repository that declares no access of its
    # own, as one before the installation of the tested product, gets every host and every write place of the
    # ceiling, except hosts with a wildcard inside a name, which the session's own program does not understand. One
    # that does declare gets exactly the hosts and write places it asks for, as a real project would run. A request
    # above the ceiling stops the session instead of being cut down, so the test never passes on access nobody
    # gave.

    asked = read_json_object(repo / SettingsFile.LOCAL_REL).get(SettingsKey.SANDBOX)

    # guard: no declaration of its own — the whole ceiling, less the patterns only this module understands
    if asked is None:
      known = [ host for host in self.hosts if _WILDCARD not in host.removeprefix(_SUBDOMAIN_PREFIX) ]
      return known, list(self.write)

    # guard: a declaration of another type cannot be compared with the ceiling
    if not isinstance(asked, dict):
      raise SessionRefusedError("the sandbox section of the repository is not an object")
    blocks = { key: asked.get(key, {}) for key in ( LiveSessionKey.NETWORK, LiveSessionKey.FILESYSTEM ) }
    for key, block in blocks.items():
      # guard: a block of another type cannot be compared either
      if not isinstance(block, dict):
        raise SessionRefusedError(f"sandbox.{key} of the repository is not an object")

    # what the repository asks for, each path at the location it really names
    hosts = _read_strings(blocks[LiveSessionKey.NETWORK], LiveSessionKey.ALLOWED_DOMAINS, _ASKED_NETWORK)
    entries = _read_strings(blocks[LiveSessionKey.FILESYSTEM], LiveSessionKey.ALLOW_WRITE, _ASKED_FILESYSTEM)
    write = [ resolve_path(entry, repo) for entry in entries ]

    # guard: a host above the ceiling stops the session
    if (extra := [ host for host in hosts if not is_host_covered(host, self.hosts) ]):
      raise SessionRefusedError(f"the repository asks for hosts live_session does not allow: {', '.join(extra)}")

    # guard: a path above the ceiling stops it too
    roots = [ str(repo.resolve()), *self.write ]
    if (extra := [ entry for entry, path in zip(entries, write, strict = True)
                   if not any(Path(path).is_relative_to(root) for root in roots) ]):
      raise SessionRefusedError(f"the repository asks to write outside live_session: {', '.join(extra)}")
    return hosts, write
