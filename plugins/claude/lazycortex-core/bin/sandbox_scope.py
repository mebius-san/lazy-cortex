"""
Filesystem scope of the sandbox that confines expert spawns.

The daemon-owned sandbox settings file is rebuilt from a fixed set of sources — the checkout,
the daemon's write root outside it, the host's per-user temporary directory, the plugin cache,
the caller's own grants, and the paths and external directories the operator names in the checkout's untracked
local settings — never from what the file already records and never from anything a job can write. A confined
spawn is checked against the path the operating system resolves, not the path the allowlist spells, so every
source is also recorded where it really lies, but a symlink a job could have made or redirected opens nothing
and is reported instead. The read-only audit reports how a recorded file falls short of what a rebuild would
record and which links and declared directories stay closed, so a closed directory surfaces as a finding
instead of as a run of jobs that fail on every write. Everything else the file carries — the network allowlist
above all — the operator declares once in the `sandbox` section of the checkout's untracked local settings, and
the same sync lays that declaration over the file; a `sandbox` section in the tracked settings is ignored, since
a job can write it.
"""
from __future__ import annotations

import json
import os
import shlex
import sys
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  ClaudeSettingsFile,
  ClosedLinkKey,
  ClosedLinkKind,
  LiveSessionFile,
  LiveSessionKey,
  RuntimeFile,
  SandboxKey,
  SandboxSyncKey,
  SettingsFile,
  SettingsKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_local_only_section, load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from rights_guard import RightsWriteError, is_routine_process  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from daemon_write_root import DaemonWriteRoot  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from external_dirs import confirmed_paths, declared_paths, source_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from json_canon import render_canonical_json  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from link_trust import LinkTrust, is_covered_by, query_session_temp_dirs  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# Home-relative root of the LazyCortex marketplace's plugin cache; same value as
# runtime_daemon.PLUGIN_CACHE_REL — not imported from there to avoid pulling in the daemon's
# whole dependency graph for one path constant.
_PLUGIN_CACHE_REL = ".claude/plugins/cache"
# Marketplace directory under the plugin cache that holds the LazyCortex plugins
_PLUGIN_CACHE_REGISTRY = "lazycortex"
# The host on which tools keep a per-user temporary directory of their own, apart from TMPDIR
_DARWIN_PLATFORM = "darwin"
# The `confstr` name of that directory, `_CS_DARWIN_USER_TEMP_DIR` from macOS's `<unistd.h>`: Python's
# `os.confstr_names` does not carry it, so the number is passed as is
_CS_DARWIN_USER_TEMP_DIR = 65537
# Repo-relative files a confined spawn may never write: each could widen the next spawn's scope, and without the
# sandbox file itself the next spawn runs unconfined
_DENIED_LOCAL_FILES = (SettingsFile.LOCAL_REL, ClaudeSettingsFile.LOCAL, RuntimeFile.SANDBOX_SETTINGS)
# The core command-line file beside this module, named in the commands a report gives the operator
_CORE_CLI = Path(__file__).resolve().parent / "lazycortex-core"
# Path lists under the `filesystem` block the sync rebuilds on its own instead of taking from the declaration
_MANAGED_PATH_KEYS = (SandboxKey.ALLOW_READ, SandboxKey.ALLOW_WRITE, SandboxKey.DENY_WRITE)
# The confinement switch and the unsandboxed-retry switch, each with the value it takes when the local overlay sets
# none: confined, with no unsandboxed retry
_SWITCH_DEFAULTS = { SandboxKey.ENABLED: True, SandboxKey.ALLOW_UNSANDBOXED: False }
# The two switch keys, taken only from the local overlay
_SWITCH_KEYS = tuple(_SWITCH_DEFAULTS)
# Marks a key one side of a drift comparison does not hold at all, as distinct from holding `None`
_ABSENT = object()


def _expand(path: str | Path) -> str:
  """
  Return one allowlist entry in the absolute literal form the sandbox compares against.

  Args:
    path: Allowlist entry as written, optionally carrying `~` or environment variables.

  Returns:
    The expanded absolute path with no trailing separator, and never resolved through
    symlinks — the literal form is what the confinement grants.
  """
  expanded = Path(os.path.expandvars(str(path))).expanduser()
  return os.path.normpath(str(expanded.absolute()))


def _find_child_links(base: str) -> list[str]:
  """
  List the symlinks directly inside one directory.

  Args:
    base: Absolute path of the directory to scan.

  Returns:
    The absolute path of every immediate symlink child, sorted; empty when the path is not a readable directory or
    holds no symlink.
  """
  # guard: only an existing directory has children to scan, and a listing may still be refused
  try:
    names = sorted(os.listdir(base))
  except OSError:
    return []

  # limit: immediate children only, a symlink deeper in the tree is neither followed nor reported; walk the tree when
  # one has to be
  return [ path for path in (os.path.join(base, name) for name in names) if os.path.islink(path) ]


def _query_host_temp_dirs() -> list[str]:
  """
  List the per-user temporary directories the host hands tools outside TMPDIR.

  Returns:
    On macOS, the per-user Darwin temporary directory in its literal form; empty on any other host, or when the host
    reports no such directory.
  """

  # Domain(runtime.job-execution):
  # # A job may write the host's own per-user temporary directory
  # The confined session replaces the temporary directory a job's commands see with one of its own, and on macOS
  # the system's temporary-file calls ignore that setting altogether and create their files in the user's own
  # temporary directory of the host. Any tool a project adds may create temporary files that way, so no wrapper
  # can redirect them all. The confinement therefore grants the host's per-user temporary directory, unless a link
  # stands in its place. A link inside that directory opens nothing and is not reported, since every program of the
  # user keeps files there.

  # guard: only macOS keeps a per-user temporary directory that its temp-file calls use instead of TMPDIR
  if sys.platform != _DARWIN_PLATFORM:
    return []

  # the host may still decline to name one
  try:
    path = os.confstr(_CS_DARWIN_USER_TEMP_DIR)
  except (OSError, ValueError):
    return []

  # guard: a host that names no directory grants nothing
  if not path:
    return []

  # the spelled form; the caller settles where it really lies
  return [ _expand(path) ]


def settings_path(repo: Path | str) -> Path:
  """
  Return the sandbox settings file of a repository.

  Args:
    repo: Repository root whose runtime directory holds the file.

  Returns:
    Absolute path of `<repo>/.runtime/sandbox.settings.json`, whether or not it exists.
  """
  return Path(repo) / RuntimeFile.SANDBOX_SETTINGS


def _read(path: Path) -> dict:
  """
  Read one sandbox settings file.

  Args:
    path: Absolute path of the settings file.

  Returns:
    The parsed document, or an empty dict when the file is absent or unparseable — an
    unreadable file is replaced rather than merged into, since nothing in it can be trusted.
  """
  # guard: an absent file carries no settings to preserve
  if not path.exists():
    return {}

  # a file that cannot be read or parsed carries nothing worth preserving either
  try:
    # waiver: stdlib encoding idiom
    parsed = json.loads(path.read_text(encoding = "utf-8"))
  except (OSError, json.JSONDecodeError):
    return {}

  # only a JSON object can hold the settings this module reads back
  return parsed if isinstance(parsed, dict) else {}


def _parse_entries(raw: object) -> list[str]:
  """
  Return one allowlist value as the non-blank strings it holds.

  Args:
    raw: The allowlist value as read from a document, of any type.

  Returns:
    The entries as strings, in list order; empty when the value is not a list.
  """
  return [ str(entry) for entry in raw if str(entry).strip() ] if isinstance(raw, list) else []


def _get_recorded(doc: dict, key: str) -> list[str]:
  """
  Return one allowlist as recorded in a sandbox settings document.

  Args:
    doc: Parsed sandbox settings document.
    key: Allowlist field name from `SandboxKey`.

  Returns:
    The recorded entries as strings, in file order; empty when the document records none.
  """
  sandbox = doc.get(SandboxKey.SANDBOX)
  filesystem = sandbox.get(SandboxKey.FILESYSTEM) if isinstance(sandbox, dict) else None
  return _parse_entries(filesystem.get(key) if isinstance(filesystem, dict) else None)


def load_declared(repo: Path | str) -> dict:
  """
  Read the sandbox block the repository's local settings overlay declares for its expert spawns.

  Notes:
    - The `sandbox` section counts only from the local overlay `lazy.settings.local.json` (`LOCAL_ONLY_KEYS`
      names it whole), in Claude Code's own `sandbox` shape; a section in the tracked `lazy.settings.json` is
      ignored, and the section's version sentinel is not part of the block.

  Args:
    repo: Repository root whose settings are read.

  Returns:
    The declared block, empty when the settings declare nothing for the sandbox.

  Raises:
    json.JSONDecodeError: If the tracked settings file or its local overlay is not valid JSON.
  """
  return { key: value for key, value in load_section(Path(repo) / SettingsFile.REL, SettingsKey.SANDBOX).items()
           if key != SettingsKey.VERSION }


def _load_local_paths(repo: Path | str) -> tuple[list[str], list[str]]:
  """
  Read the path allowlists the repository's local settings overlay declares for its expert spawns.

  Args:
    repo: Repository root whose local overlay is read.

  Returns:
    The declared read entries and the declared write entries, as written; both empty when the overlay is
    absent or declares none.

  Raises:
    ValueError: If the local overlay is not valid JSON or its top level is not a JSON object.
  """
  section = load_local_only_section(Path(repo) / SettingsFile.REL, SettingsKey.SANDBOX)
  filesystem = section.get(SandboxKey.FILESYSTEM) if isinstance(section, dict) else None
  filesystem = filesystem if isinstance(filesystem, dict) else {}
  return (_parse_entries(filesystem.get(SandboxKey.ALLOW_READ)),
          _parse_entries(filesystem.get(SandboxKey.ALLOW_WRITE)))


def _load_local_switches(repo: Path | str) -> dict[str, bool]:
  """
  Read the confinement and unsandboxed-retry switches from the repository's local settings overlay.

  Args:
    repo: Repository root whose local overlay is read.

  Returns:
    Both switches keyed by their `sandbox` key: the overlay's boolean when it sets one, else the default
    (`enabled` true, `allowUnsandboxedCommands` false).

  Raises:
    ValueError: If the local overlay is not valid JSON or its top level is not a JSON object.
  """

  # Domain(runtime.preflight):
  # # Only the machine's own settings switch the confinement
  # Whether a job runs confined, and whether a command the confinement refused may be retried outside it, are the
  # two switches that decide whether the confinement exists at all. A job can write the tracked files of its
  # checkout and the confinement file itself, so neither ever sets a switch: only the machine's own untracked
  # settings do, and the job cannot write those. Without a value there, a job runs confined and a refused command
  # is never retried outside the confinement.

  # each switch from the overlay when it is a boolean there, else its default
  section = load_local_only_section(Path(repo) / SettingsFile.REL, SettingsKey.SANDBOX)
  section = section if isinstance(section, dict) else {}
  return { key: section[key] if isinstance(section.get(key), bool) else default
           for key, default in _SWITCH_DEFAULTS.items() }


def _query_live_session_patterns(repo: Path | str) -> list[str]:
  """
  List the command patterns that let a job start a live session outside its confinement.

  Args:
    repo: Repository root whose local overlay is read.

  Returns:
    The launcher's pattern in its home-relative and its absolute spelling; empty unless the local overlay sets
    `live_session.enabled` to `true`.

  Raises:
    ValueError: If the local overlay is not valid JSON or its top level is not a JSON object.
  """
  # guard: only the operator's own literal consent opens the way out
  section = load_local_only_section(Path(repo) / SettingsFile.REL, SettingsKey.LIVE_SESSION)
  if not isinstance(section, dict) or section.get(LiveSessionKey.ENABLED) is not True:
    return []

  # a job may write the command with `~` or with the absolute home path
  launcher = f"{LiveSessionFile.LAUNCHER_DIR}/{LiveSessionFile.LAUNCHER}"
  return [ f"~/{launcher} *", f"{Path.home() / launcher} *" ]


def _split_paths(block: dict) -> tuple[dict, list[str]]:
  """
  Separate the path lists the sync manages from the rest of a declared sandbox block.

  Args:
    block: Declared sandbox block in Claude Code's shape.

  Returns:
    The block without the two path allowlists, the write-deny list and the two switches, then the declared
    write-deny entries; the declared allowlists and switches are dropped, since only the local overlay's own
    reach the file.
  """
  filesystem = block.get(SandboxKey.FILESYSTEM)
  filesystem = dict(filesystem) if isinstance(filesystem, dict) else {}
  filesystem.pop(SandboxKey.ALLOW_READ, None)
  filesystem.pop(SandboxKey.ALLOW_WRITE, None)
  deny = _parse_entries(filesystem.pop(SandboxKey.DENY_WRITE, None))
  rest = { key: value for key, value in block.items() if key not in (SandboxKey.FILESYSTEM, *_SWITCH_KEYS) }

  # a filesystem block that held only the managed lists has nothing left to lay over the file
  if filesystem:
    rest[SandboxKey.FILESYSTEM] = filesystem
  return rest, deny


# ----------------------------------------------------------------------------------------
class _ScopeSources:
  """
  The places the confinement of one checkout grants, each settled to where it really lies.

  Attributes:
    repo: Real location of the checkout.
    write: Write allowlist, each place as spelled and as it really lies.
    read: Read allowlist; everything writable is in it.
    trust: Settled real location of every write place, and the link behind each refusal.
  """

  # Domain(runtime.preflight):
  # # A granted place is recorded as spelled and as it really lies
  # The operating system checks a confined command against the location a path resolves to, never against the text
  # an allowlist entry spells. A place granted only by a spelling that passes through a link would therefore be
  # granted in name only, and every write there would fail. Each granted place is recorded as its source spells it
  # and also where it really lies, unless a wider grant already reaches that location. A checkout named through a
  # link in its own place is recorded only where it really lies. A link inside a granted directory adds nothing to
  # what a job may write. A link directly inside a directory named for reading opens its target to reading, when no
  # job could have made or redirected it.

  def __init__(self, repo: Path | str, *, read: list[str], write: list[str]) -> None:
    """
    Settle every place that the sources of one checkout's confinement name.

    Args:
      repo: Repository root whose settings are read.
      read: Additional paths a confined spawn must be able to read.
      write: Additional paths a confined spawn must be able to write.

    Raises:
      json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
      ValueError: If the local overlay's top level is not a JSON object.
    """
    # the caller names the checkout, so a link in its own place is followed
    spelled_repo = _expand(Path(repo).absolute())
    self.repo: str = os.path.realpath(spelled_repo)

    # the outside directories the operator confirmed, each at its source, whatever the link in the checkout says
    source = source_root(repo)
    self._confirmed: dict[str, str] = {} if source is None else {
      rel: _expand(source / rel) for rel in confirmed_paths(repo)
    }
    self._declared: dict[str, str] = {} if source is None else {
      rel: _expand(source / rel) for rel in declared_paths(repo)
    }

    # every place a job may write, as its source spells it
    local_read, local_write = _load_local_paths(repo)
    self._host_temp: list[str] = _query_host_temp_dirs()
    self._named: list[str] = [ *( _expand(entry) for entry in [ *write, *local_write ] ), *self._confirmed.values() ]
    write_root = _expand(DaemonWriteRoot.for_repo(self.repo).path)
    self._places: list[str] = list(dict.fromkeys([ self.repo, write_root, *self._named, *self._host_temp ]))
    self.trust: LinkTrust = LinkTrust(self._places, open_dirs = query_session_temp_dirs())

    # each settled place as spelled, then where it really lies unless a place above already reaches it
    granted = [ place for place in self._places if self.trust.settled[place] is not None ]
    self.write: list[str] = _join_covered(
      [ spelled_repo, *granted ] if not os.path.islink(spelled_repo) else granted, self._get_real_places())

    # whatever is writable is readable; a read place and the links directly inside it lead only where no job
    # redirects
    cache_root = _expand(Path.home() / _PLUGIN_CACHE_REL / _PLUGIN_CACHE_REGISTRY)
    readable = { place: real for place in [ cache_root, *( _expand(entry) for entry in [ *read, *local_read ] ) ]
                 if (real := self.trust.resolve(place)) is not None }
    linked = [ real for place in readable.values() for link in _find_child_links(place)
               if (real := self.trust.resolve(link)) is not None ]
    self.read: list[str] = _join_covered([ *self.write, *readable ], [ *readable.values(), *linked ])

  def _get_real_places(self) -> list[str]:
    """
    List where the granted write places really lie.

    Returns:
      The real location of every write place that was not refused, in source order.
    """
    return [ real for place in self._places if (real := self.trust.settled[place]) is not None ]

  def find_closed_links(self) -> list[dict[str, str]]:
    """
    List the links and declared directories of the checkout that open nothing to jobs.

    Returns:
      One `ClosedLinkKey` record each: declared directories nobody confirmed, then granted places a link got refused,
      then every other link directly inside a granted place that leads outside the grants.
    """
    real = self._get_real_places()

    # a declared directory the operator has not confirmed, unless another grant already reaches it
    closed = [ self._record(os.path.join(self.repo, rel), source, ClosedLinkKind.EXTERNAL_DIR,
                            self._get_confirm(rel))
               for rel, source in self._declared.items()
               if rel not in self._confirmed and not self._is_reached(source, real) ]

    # a granted place whose position, or the way to it, holds a link a job could have made, unless a grant the
    # operator named reaches where it leads; the checkout reaching it says only that a job moved the directory there
    chosen = [ found for place in self._named if (found := self.trust.settled[place]) is not None ]
    closed += [ self._record(place, place, ClosedLinkKind.NAMED_LINK,
                             f"put the directory itself back in the place of the link {link}, or name the target in "
                             f"{self._get_allow_key()}")
                for place, link in self.trust.refused.items() if not self._is_reached(place, chosen) ]

    # any other link in a granted place; the host's temporary directory is every program's, so its links say nothing
    named = { record[ClosedLinkKey.PATH] for record in closed }
    temp = [ self.trust.settled[place] for place in self._host_temp ]
    links = dict.fromkeys(link for place in real if place not in temp for link in _find_child_links(place))
    closed += [ self._record(link, link, ClosedLinkKind.LINK,
                             f"if a job has to write there, name the target in {self._get_allow_key()}")
                for link in links if link not in named and not self._is_reached(link, real) ]
    return closed

  @staticmethod
  def _is_reached(path: str, real: list[str]) -> bool:
    """
    Report whether a write grant reaches the place a path leads to.

    Args:
      path: Absolute path to follow.
      real: Real locations of the write grants.

    Returns:
      True when one of the grants is that place or lies above it.
    """
    return any(is_covered_by(os.path.realpath(path), place) for place in real)

  @staticmethod
  def _record(path: str, leads: str, kind: str, remedy: str) -> dict[str, str]:
    """
    Build the record of one place that opens nothing to jobs.

    Args:
      path: Absolute path of the link, the declared slot or the refused place.
      leads: Absolute path whose resolved form is the target.
      kind: Kind token from `ClosedLinkKind`.
      remedy: What the operator does to open the place.

    Returns:
      The record, keyed by `ClosedLinkKey`.
    """
    return {
      ClosedLinkKey.PATH: path,
      ClosedLinkKey.TARGET: os.path.realpath(leads),
      ClosedLinkKey.KIND: kind,
      ClosedLinkKey.REMEDY: remedy,
    }

  def _get_allow_key(self) -> str:
    """
    Name the setting that grants a write place by its path.

    Returns:
      The dotted key together with the file that carries it.
    """
    return (f"`{SandboxKey.SANDBOX}.{SandboxKey.FILESYSTEM}.{SandboxKey.ALLOW_WRITE}` of "
            f"{os.path.join(self.repo, SettingsFile.LOCAL_REL)}")

  def _get_confirm(self, rel: str) -> str:
    """
    Build the command that opens one declared directory to jobs.

    Args:
      rel: Declared repo-relative path of the directory.

    Returns:
      The remedy text: the word `run` and then the command line in backticks, its paths quoted for a shell.
    """
    # waiver: a shell command line shown to the operator, not a domain constant
    return (f'run `"${{LAZYCORTEX_PYTHON:-python3}}" {shlex.quote(str(_CORE_CLI))} external-dirs '
            f"--cwd {shlex.quote(self.repo)} confirm -- {shlex.quote(rel)}`")


def _join_covered(spelled: list[str], reached: list[str]) -> list[str]:
  """
  Join allowlist entries with the real locations they lead to.

  Args:
    spelled: Entries as their sources spell them.
    reached: Real locations the entries lead to.

  Returns:
    The spelled entries, then every real location none of the entries before it covers, without duplicates.
  """
  # a location an entry already reaches needs no entry of its own
  scope = list(dict.fromkeys(spelled))
  for target in reached:
    if not any(is_covered_by(target, entry) for entry in scope):
      scope.append(target)
  return scope


def find_changeable_link(repo: Path | str, path: str) -> str | None:
  """
  Find the link that would keep a write grant of one directory closed.

  Args:
    repo: Repository root whose settings are read.
    path: Absolute path of the directory to be granted.

  Returns:
    The real location of a link standing in the directory's place, or of a link a job could have made on the way to
    it; None when nothing stands against the grant.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
    ValueError: If the local overlay's top level is not a JSON object.
  """
  # the directory is settled together with every other write place, as the next rebuild settles it
  return _ScopeSources(repo, read = [], write = [ path ]).trust.refused.get(_expand(path))


def _build_scope(repo: Path | str, read: list[str],
                 write: list[str]) -> tuple[dict, _ScopeSources, list[str]]:
  """
  Derive from its sources everything the sandbox file of a repository must record.

  Args:
    repo: Repository root whose settings are read.
    read: Additional paths a confined spawn must be able to read.
    write: Additional paths a confined spawn must be able to write.

  Returns:
    The declared block without its managed path lists and switches, then the settled places the file must grant
    and the write-deny list it must record. When the local overlay consents to live sessions, the block's
    `excludedCommands` also carries the launcher's patterns.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
    ValueError: If the local overlay's top level is not a JSON object.
  """

  # Domain(runtime.preflight):
  # # The sandbox grants only what the checkout's own sources name
  # The confinement of a job is rebuilt from scratch every time, from a short list of sources: the checkout
  # itself, the one directory outside it where jobs keep their caches and temporary files, the host's own per-user
  # temporary directory, the plugins' own installed copies, and the paths and the outside directories the
  # operator names in the machine's own untracked settings. Nothing else survives a rebuild, so a grant
  # added by hand or left over from an earlier setup disappears instead of staying forever. A job can write the
  # tracked files of its checkout, so nothing the tracked settings or a project file declare for the confinement is
  # ever a source: a job could otherwise widen its own confinement for the next run. For the same reason the
  # untracked settings files of the checkout and the record of the confinement itself are always closed to writing,
  # even though the checkout around them is open: without that record the next job would run unconfined.

  # only the local overlay declares anything: its paths, its confirmed directories, its deny entries and every other
  # key
  rest, declared_deny = _split_paths(load_declared(repo))
  sources = _ScopeSources(repo, read = read, write = write)

  # Domain(runtime.preflight):
  # # The one way out of the confinement for a live session
  # A Claude session started inside the confinement of a job cannot log in, so the one command that starts a session
  # in a confinement of its own runs outside. It is let out only on a checkout whose operator consented in the
  # machine's own settings, and the consent is read afresh on every rebuild: taking it back closes the way out before
  # the next job.

  # the operator's consent adds the launcher of live sessions to the commands the declaration already lets out
  if (patterns := _query_live_session_patterns(repo)):
    rest[SandboxKey.EXCLUDED_COMMANDS] = list(dict.fromkeys(
      [ *_parse_entries(rest.get(SandboxKey.EXCLUDED_COMMANDS)), *patterns ]))

  # the declared deny entries as written, then the files of the checkout that decide the next job's confinement
  roots = dict.fromkeys([ _expand(Path(repo).absolute()), sources.repo ])
  forced_deny = [ os.path.join(root, rel) for root in roots for rel in _DENIED_LOCAL_FILES ]
  return rest, sources, list(dict.fromkeys([ *declared_deny, *forced_deny ]))


def query_write_scope(repo: Path | str) -> list[str]:
  """
  List the places a job of a repository may write, computed from the sources of its confinement.

  Guarantees:
    - The recorded sandbox file is never read, since a job can write it.
    - The result covers every place the repository's own sources let a job write.

  Args:
    repo: Repository root whose settings are read.

  Returns:
    The write allowlist a rebuild would record, then the write places it would leave out for a link, as spelled; all
    in expanded absolute form.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
    ValueError: If the local overlay's top level is not a JSON object.
  """

  # Contract:
  # The answer comes from the sources of the confinement alone; the recorded sandbox file, which a job can write, is
  # NEVER read.

  # Contract:
  # The result covers every place the repository's own sources let a job write, since a caller treats everything
  # outside it as out of a job's reach.

  # a job that runs now keeps a grant the next one loses, and it may take the link away again
  sources = _ScopeSources(repo, read = [], write = [])
  return list(dict.fromkeys([ *sources.write, *sources.trust.refused ]))


def _strip_managed(recorded: dict) -> dict:
  """
  Drop from a recorded sandbox block the keys the sync manages on its own.

  Args:
    recorded: The `sandbox` block as the file records it.

  Returns:
    A copy without the two path allowlists, the write-deny list and the two switches, which are compared
    against the local overlay on their own.
  """
  stripped = { key: value for key, value in recorded.items() if key not in _SWITCH_KEYS }
  filesystem = stripped.get(SandboxKey.FILESYSTEM)
  filesystem = { key: value for key, value in (filesystem.items() if isinstance(filesystem, dict) else ())
                 if key not in _MANAGED_PATH_KEYS }

  # a filesystem block left with nothing but the managed lists is no declaration at all
  if filesystem:
    stripped[SandboxKey.FILESYSTEM] = filesystem
  else:
    stripped.pop(SandboxKey.FILESYSTEM, None)
  return stripped


def _diff_blocks(block: dict, recorded: dict, prefix: str = "") -> list[str]:
  """
  List the leaf keys on which a declared block and a recorded block disagree.

  Args:
    block: The declared block.
    recorded: The recorded block, already stripped of the keys the sync manages.
    prefix: Dotted path of the enclosing keys, empty at the top.

  Returns:
    Dotted key paths, declared keys first in declaration order, then recorded keys the declaration
    no longer names; a dict is walked rather than compared whole, so an empty one has no leaf to
    report.
  """
  keys: list[str] = []
  for key in dict.fromkeys([ *block, *recorded ]):
    value = block.get(key, _ABSENT)
    current = recorded.get(key, _ABSENT)

    # a nested block is compared key by key so the finding names the leaf that differs; a block
    # only one side holds is walked against an empty one, so each of its leaves is named too
    if isinstance(value, dict) or isinstance(current, dict):
      keys += _diff_blocks(value if isinstance(value, dict) else {}, current if isinstance(current, dict) else {},
                          prefix + key + ".")
    elif current != value:
      keys.append(prefix + key)
  return keys


def _find_unrecorded(wanted: list[str], recorded: list[str]) -> list[str]:
  """
  List the entries a rebuild would record that a recorded list lacks.

  Args:
    wanted: Entries a rebuild would record, already expanded.
    recorded: Entries as recorded, in any form.

  Returns:
    The wanted entries whose expanded form no recorded entry spells, in the order of `wanted`.
  """
  expanded = [ _expand(entry) for entry in recorded ]
  return [ entry for entry in wanted if _expand(entry) not in expanded ]


def audit(repo: Path | str) -> dict:
  """
  Report how the recorded sandbox scope of a repository falls short of what a rebuild would record.

  Guarantees:
    - A checkout with no sandbox settings file is reported as absent rather than as a set of
      findings; an empty missing-read or missing-write list from an absent file is not proof of
      full coverage.
    - The missing lists name only the entries the next rebuild would add; a recorded entry a
      rebuild would drop is never reported as missing.
    - Every sandbox key whose recorded value differs from the one a rebuild would record, and every recorded key a
      rebuild would not, is reported as drift; the launcher of live sessions the operator consented to counts among
      the commands a rebuild records. The allowlists a rebuild fills are reported through the missing lists.
    - A recorded confinement or retry switch that differs from the value the local overlay sets, or from
      its default when the overlay sets none, is reported as drift; nothing the tracked settings set is
      ever compared.
    - A recorded file that lacks a write-deny entry a rebuild would add is reported as drift.
    - Every top-level key of the recorded file other than `sandbox` is reported as drift.
    - `closed_links` names, each with its remedy, every write place refused for a link unless a grant the operator
      named reaches where it leads, every unconfirmed declared external directory that has a recorded source no grant
      reaches, and every other link directly inside a granted write place, the host's temporary directory aside, that
      leads outside the grants.
    - With no settings file, every path allowlist the local overlay declares is reported as drift,
      because the missing lists are empty for an absent file.

  Args:
    repo: Repository root whose sandbox settings file and settings are read.

  Returns:
    A result dict carrying `SandboxSyncKey` fields: the file location, whether it exists, the
    recorded confinement and retry switches, the read and write locations a rebuild would grant that the file
    does not record, the keys on which the file and the declaration disagree, and the links and declared
    directories that open nothing to jobs.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
    ValueError: If the local overlay's top level is not a JSON object.
  """

  # Contract:
  # A checkout with no sandbox settings file is reported as absent rather than as a set
  # of findings; a caller must not read an empty missing-read/missing-write list from an
  # absent file as proof of full coverage.

  # Contract:
  # The missing lists name only the entries the next rebuild would add; a recorded entry a
  # rebuild would drop is never reported as missing.

  # Contract:
  # Every sandbox key whose recorded value differs from the one a rebuild would record, and every recorded key a
  # rebuild would not, is reported as drift; the launcher of live sessions the operator consented to counts among the
  # commands a rebuild records. The allowlists a rebuild fills are reported through the missing lists.

  # Contract:
  # A recorded confinement or retry switch that differs from the local overlay's value, or from its
  # default when the overlay sets none, is reported as drift; nothing tracked is ever compared.

  # Contract:
  # A recorded file that lacks a write-deny entry a rebuild would add is reported as drift.

  # Contract:
  # Every top-level key of the recorded file other than `sandbox` is reported as drift.

  # Contract:
  # `closed_links` names, each with its remedy, every write place refused for a link unless a grant the operator
  # named reaches where it leads, every unconfirmed declared external directory that has a recorded source no grant
  # reaches, and every other link directly inside a granted write place, the host's temporary directory aside, that
  # leads outside the grants.

  # Contract:
  # With no settings file, every path allowlist the local overlay declares is reported as drift,
  # because the missing lists are empty for an absent file.

  # what the checkout records today, and whether it records a confinement switch at all
  path = settings_path(repo)
  present = path.exists()
  doc = _read(path)
  sandbox = doc.get(SandboxKey.SANDBOX)
  enabled = sandbox.get(SandboxKey.ENABLED) if isinstance(sandbox, dict) else None
  unsandboxed = sandbox.get(SandboxKey.ALLOW_UNSANDBOXED) if isinstance(sandbox, dict) else None

  # what a rebuild would record, compared key by key with what is recorded
  rest, sources, deny = _build_scope(repo, [], [])
  drift = [ key for key in doc if key != SandboxKey.SANDBOX ]
  drift += _diff_blocks(rest, _strip_managed(sandbox if isinstance(sandbox, dict) else {}))

  # a recorded switch that differs from what the local overlay sets, or its default, is drift
  if present:
    drift += [ key for key, value in _load_local_switches(repo).items()
               if (sandbox.get(key) if isinstance(sandbox, dict) else None) != value ]
  missing_read = _find_unrecorded(sources.read, _get_recorded(doc, SandboxKey.ALLOW_READ)) if present else []
  missing_write = _find_unrecorded(sources.write, _get_recorded(doc, SandboxKey.ALLOW_WRITE)) if present else []

  # a write-deny entry the file lacks is drift; with no file, a path the local overlay declares is drift too,
  # since no missing list reports it then
  if present and _find_unrecorded([ _expand(entry) for entry in deny ], _get_recorded(doc, SandboxKey.DENY_WRITE)):
    drift.append(f"{SandboxKey.FILESYSTEM}.{SandboxKey.DENY_WRITE}")
  if not present:
    local_read, local_write = _load_local_paths(repo)
    drift += [ f"{SandboxKey.FILESYSTEM}.{key}"
               for key, entries in ((SandboxKey.ALLOW_READ, local_read), (SandboxKey.ALLOW_WRITE, local_write))
               if entries ]

  # what the caller reports: where the scope lives, what it grants, and what it fails to grant
  return {
    SandboxSyncKey.PATH: str(path),
    SandboxSyncKey.PRESENT: present,
    SandboxSyncKey.ENABLED: enabled if isinstance(enabled, bool) else None,
    SandboxSyncKey.ALLOW_UNSANDBOXED: unsandboxed if isinstance(unsandboxed, bool) else None,
    SandboxSyncKey.MISSING_READ: missing_read,
    SandboxSyncKey.MISSING_WRITE: missing_write,
    SandboxSyncKey.DRIFT: drift,
    SandboxSyncKey.CLOSED_LINKS: sources.find_closed_links(),
  }


def sync(repo: Path | str, *, read: list[str] | None = None, write: list[str] | None = None) -> dict:
  """
  Rebuild the sandbox scope of a repository from its sources and lay the declared settings over the file.

  Guarantees:
    - The repository root and the daemon write root are included in both the read and the write allowlists, and the
      LazyCortex plugin cache in the read allowlist, whatever the `read` / `write` arguments are. On macOS the
      per-user Darwin temporary directory, in its spelled and its resolved form, is in both allowlists too, and no
      link inside it is followed. Only a link a job could have made or redirected keeps the
      write root, the plugin cache or that temporary directory out.
    - Every location included in the write allowlist is also included in the read allowlist.
    - Each allowlist holds only the repository root, the daemon write root, the host's per-user temporary directory,
      the plugin cache, the caller's paths, the local overlay's declared paths and its confirmed external
      directories, together with where these really lie and, for the read allowlist, where the links directly inside
      a read place lead; a recorded entry from no such source is dropped on the next call.
    - A symlink a job could have made or redirected is never followed into either allowlist, and a write place with
      such a link in its position or on the way to it is not granted at all, not even as spelled.
    - `closed_links` names, each with its remedy, every write place refused for a link unless a grant the operator
      named reaches where it leads, every unconfirmed declared external directory that has a recorded source no grant
      reaches, and every other link directly inside a granted write place, the host's temporary directory aside, that
      leads outside the grants.
    - No key of a `sandbox` section in the tracked settings reaches the file.
    - The local overlay, the Claude Code local settings file of the repository and the sandbox file
      itself are always in the write-deny list.
    - The file holds the `sandbox` block and no other top-level key.
    - Every other key the local overlay declares under `sandbox` is recorded as declared, and no key but
      the confinement switch, the retry switch, the managed path lists and the excluded commands that hold the live
      session launcher's patterns survives undeclared.
    - The live session launcher's patterns are added after the declared excluded commands exactly while the local
      overlay sets `live_session.enabled` to the literal `true`; the tracked settings never cause it.
    - The confinement switch and the unsandboxed-retry switch are always the values the local overlay
      sets, or `true` and `false` when it sets none; a value the tracked settings set or the file
      records is never kept.
    - The file is rewritten only when the document to record differs from what is
      already on disk; a pass that changes nothing leaves the file untouched.
    - In a process the daemon started for a routine a grant passed in `read` or `write` is refused.

  Args:
    repo: Repository root whose sandbox settings are recorded and whose settings are read.
    read: Additional paths a confined spawn must be able to read during this rebuild.
    write: Additional paths a confined spawn must be able to write during this rebuild.

  Returns:
    A result dict carrying `SandboxSyncKey` fields: the file location, whether it existed,
    the confinement switch and the retry switch after the call, the entries each allowlist gained
    and lost against the previous file, the links and declared directories that open nothing to jobs,
    and whether the file was rewritten.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
    RightsWriteError: If a routine's process passes a grant in `read` or `write`.
    ValueError: If the local overlay's top level is not a JSON object.
    OSError: If the runtime directory or the settings file cannot be written.
  """

  # Contract:
  # The repository root and the daemon write root are included in both the read and the write allowlists, and the
  # LazyCortex plugin cache in the read allowlist, whatever the `read` / `write` arguments are. On macOS the
  # per-user Darwin temporary directory, in its spelled and its resolved form, is in both allowlists too, and no
  # link inside it is followed. Only a link a job could have made or redirected keeps the write root, the plugin
  # cache or that temporary directory out.

  # Contract:
  # Every location included in the write allowlist is also included in the read allowlist.

  # Contract:
  # Each allowlist holds only the repository root, the daemon write root, the host's per-user temporary directory,
  # the plugin cache, the caller's paths, the local overlay's declared paths and its confirmed external directories,
  # together with where these really lie and, for the read allowlist, where the links directly inside a read place
  # lead; a recorded entry from no such source is dropped on the next call.

  # Contract:
  # A symlink a job could have made or redirected is NEVER followed into either allowlist, and a write place with
  # such a link in its position or on the way to it is not granted at all, not even as spelled.

  # Contract:
  # `closed_links` names, each with its remedy, every write place refused for a link unless a grant the operator
  # named reaches where it leads, every unconfirmed declared external directory that has a recorded source no grant
  # reaches, and every other link directly inside a granted write place, the host's temporary directory aside, that
  # leads outside the grants.

  # Contract:
  # The file holds the `sandbox` block and no other top-level key, since a spawn takes every key of it as a setting.

  # Contract:
  # No key of a `sandbox` section in the tracked settings reaches the file.

  # Contract:
  # The local overlay, the Claude Code local settings file of the repository and the sandbox file
  # itself are always in the write-deny list.

  # Contract:
  # Every other key the local overlay declares under `sandbox` is recorded as declared, and no key but
  # the confinement switch, the retry switch, the managed path lists and the excluded commands that hold the live
  # session launcher's patterns survives undeclared.

  # Contract:
  # The sync adds the live session launcher's patterns to the excluded commands, after the declared ones, exactly
  # while the local overlay sets `live_session.enabled` to the literal `true`; the tracked settings never cause it.

  # Contract:
  # The confinement switch and the unsandboxed-retry switch are always the local overlay's values,
  # or `true` and `false` when it sets none; a tracked or recorded value is never kept.

  # Contract:
  # The settings file is rewritten only when the document to record differs from what
  # is already on disk; a pass that changes nothing leaves the file untouched.

  # Contract:
  # In a process the daemon started for a routine a grant passed in `read` or `write` is refused and the file
  # stays as it is; a rebuild with no such grant works there, because the pump makes one before every spawn.

  # guard: a routine never widens the confinement of the jobs
  if (read or write) and is_routine_process():
    raise RightsWriteError("a routine cannot grant paths to the sandbox; the operator runs this command")

  # what the checkout records today, snapshot before anything is written
  path = settings_path(repo)
  # waiver: read once, but the write below flips it — the result must report the state the caller met
  present = path.exists()
  doc = _read(path)

  # Decision: the file is derived from its sources, never merged with what it records — a key removed from
  # the settings leaves the file on the next sync, and a grant nobody declares does not outlive the next
  # spawn (operator decision 2026-12-05). The two switches follow the same rule and come from the local
  # overlay alone (operator decision 2026-12-05).

  # what the sources ask for, and what the file records today
  rest, sources, deny = _build_scope(repo, read or [], write or [])
  recorded_read = _get_recorded(doc, SandboxKey.ALLOW_READ)
  recorded_write = _get_recorded(doc, SandboxKey.ALLOW_WRITE)

  # the sandbox block is the declaration; the managed keys are filled in below
  sandbox = dict(rest)
  filesystem = sandbox.get(SandboxKey.FILESYSTEM)
  filesystem = dict(filesystem) if isinstance(filesystem, dict) else {}

  # Decision: the unsandboxed retry is closed by default, not left to Claude Code's default of open —
  # a command the sandbox blocks is otherwise retried with `dangerouslyDisableSandbox` and passes
  # the permission check a checkout that allows bare `Bash` grants, so `rm -rf` outside the write
  # scope fails once and succeeds on the second try; `dontAsk` has nothing to deny there. Only the
  # local overlay may open it.

  # both switches come from the local overlay alone: a job can write the tracked settings and this file
  sandbox.update(_load_local_switches(repo))

  # the managed path lists are recorded exactly as rebuilt
  filesystem[SandboxKey.ALLOW_READ] = sources.read
  filesystem[SandboxKey.ALLOW_WRITE] = sources.write
  filesystem[SandboxKey.DENY_WRITE] = deny
  sandbox[SandboxKey.FILESYSTEM] = filesystem

  # the spawn takes every key of this file as a setting, so nothing but the confinement stays in it
  wanted = { SandboxKey.SANDBOX: sandbox }

  # a pass that changes nothing the file already records leaves it untouched
  changed = doc != wanted
  if changed:
    path.parent.mkdir(parents = True, exist_ok = True)
    # waiver: stdlib encoding idiom
    path.write_text(render_canonical_json(wanted, ensure_ascii = False), encoding = "utf-8")

  # what the caller reports: where the scope lives, and what this pass granted and dropped
  return {
    SandboxSyncKey.PATH: str(path),
    SandboxSyncKey.PRESENT: present,
    SandboxSyncKey.ENABLED: sandbox[SandboxKey.ENABLED],
    SandboxSyncKey.ALLOW_UNSANDBOXED: sandbox[SandboxKey.ALLOW_UNSANDBOXED],
    SandboxSyncKey.ADDED_READ: _find_unrecorded(sources.read, recorded_read),
    SandboxSyncKey.ADDED_WRITE: _find_unrecorded(sources.write, recorded_write),
    SandboxSyncKey.REMOVED_READ: [ entry for entry in recorded_read if _expand(entry) not in sources.read ],
    SandboxSyncKey.REMOVED_WRITE: [ entry for entry in recorded_write if _expand(entry) not in sources.write ],
    SandboxSyncKey.CLOSED_LINKS: sources.find_closed_links(),
    SandboxSyncKey.CHANGED: changed,
  }


def is_confining(repo: Path | str) -> bool:
  """
  Report whether runs of a repository are confined by the sandbox its recorded settings file switches on.

  Args:
    repo: Repository root whose sandbox settings file is read.

  Returns:
    True only when the recorded sandbox settings file exists, parses and has `sandbox.enabled` literally true; False
    when the file is absent or unparseable, or the switch is off or missing.
  """
  # the confinement exists only when the recorded file switches it on
  sandbox = _read(settings_path(repo)).get(SandboxKey.SANDBOX)
  return isinstance(sandbox, dict) and sandbox.get(SandboxKey.ENABLED) is True


def load_granted_write(repo: Path | str) -> list[str]:
  """
  Return the write allowlist the recorded sandbox file of a repository grants.

  Args:
    repo: Repository root whose sandbox settings file is read.

  Returns:
    Every recorded write entry in expanded absolute form, in file order; empty when the file is absent, unreadable
    or records none.
  """
  return [ _expand(entry) for entry in _get_recorded(_read(settings_path(repo)), SandboxKey.ALLOW_WRITE) ]


def load_excluded_commands(repo: Path | str) -> list[str]:
  """
  Return the command patterns the recorded sandbox file of a repository takes out of the confinement.

  Args:
    repo: Repository root whose sandbox settings file is read.

  Returns:
    Every recorded pattern as a string, in file order; empty when the file is absent, unreadable or records none.
  """
  # the patterns sit directly in the sandbox block, beside the switches
  sandbox = _read(settings_path(repo)).get(SandboxKey.SANDBOX)
  return _parse_entries(sandbox.get(SandboxKey.EXCLUDED_COMMANDS) if isinstance(sandbox, dict) else None)


def is_granted(path: str, granted: list[str]) -> bool:
  """
  Report whether a write allowlist reaches a location, as spelled or as resolved through symlinks.

  Args:
    path: Absolute location to test.
    granted: Expanded allowlist entries.

  Returns:
    True when an entry names the location, or a directory above it, in its literal or its resolved form.
  """

  # the confinement checks the resolved path, so a location reached through a symlink counts in either spelling
  forms = { _expand(path), os.path.realpath(_expand(path)) }
  return any(is_covered_by(form, entry) for form in forms for entry in granted)
