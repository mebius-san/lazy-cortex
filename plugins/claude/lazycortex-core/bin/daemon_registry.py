"""
Host-local registry of lazycortex runtime daemons, derived from installed supervisor units.

Every checkout that runs the daemon leaves a supervisor unit behind — a launchd plist
`com.lazycortex.runtime.<REPO_ID>.plist` on macOS, in the operator's own unit directory or, for a daemon started at
boot, in the machine's, or a systemd user unit
`lazy-core-runtime-<REPO_ID>.service` on Linux. Both embed the checkout's absolute path in
the ExecStart shim invocation (`<REPO_ROOT>/.claude/bin/lazy.runtime.sh`). This module reads
those units back and joins each one with its repo's `daemon.metrics` settings, producing the
single source of truth for "all daemons on this machine" — no separate database is kept.

A unit that cannot be read or resolved is skipped and recorded in the error ledger of the
repository that asks; a later enumeration that no longer meets the failure closes it. Enumeration
never fails as a whole because one unit is malformed.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

# waiver: bare-name sibling imports (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  DaemonKey, IncidentActor, IncidentKey, IncidentKind, IncidentPhase, IncidentResolution, IncidentSeverity,
  MetricsNet, SettingsFile, SettingsKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import metrics  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import system_service  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# waiver: external launchd artifact naming, not internal keys
_PLIST_PREFIX = "com.lazycortex.runtime."
# waiver: external launchd artifact naming, not internal keys
_PLIST_SUFFIX = ".plist"
# waiver: external systemd artifact naming, not internal keys
_SERVICE_PREFIX = "lazy-core-runtime-"
# waiver: external systemd artifact naming, not internal keys
_SERVICE_SUFFIX = ".service"
# waiver: sys.platform token, not a domain constant
_DARWIN = "darwin"
# waiver: regex group name local to this module's shim pattern
_ROOT_GROUP = "root"
# waiver: atomic-write sibling-file idiom, not a domain constant
_TMP_SUFFIX = ".tmp"
# waiver: subprocess wall-clock cap in seconds for a best-effort probe
_LSOF_TIMEOUT_SEC = 10
# Incident-key prefix of a unit the registry skipped, followed by `<repo name>/<cause>` of the asking repository.
_INCIDENT_PREFIX = "daemon-registry:"
# Cause of the incident a supervisor unit file that cannot be read opens.
_CAUSE_UNIT_UNREADABLE = "unit_unreadable"
# Cause of the incident a supervisor unit that names no repository root opens.
_CAUSE_UNIT_UNPARSEABLE = "unit_unparseable"
# Cause of the incident a unit whose repository no longer exists opens.
_CAUSE_REPO_MISSING = "repo_missing"
# Cause of the incident a unit's repository settings that cannot be read or parsed open.
_CAUSE_SETTINGS_UNREADABLE = "settings_unreadable"
# Cause of the incident a unit's metrics port that is not a number opens.
_CAUSE_PORT_UNREADABLE = "metrics_port_unreadable"
# Every cause an enumeration can meet, each closed by an enumeration that meets it no more.
_CAUSES = (
  _CAUSE_UNIT_UNREADABLE, _CAUSE_UNIT_UNPARSEABLE, _CAUSE_REPO_MISSING, _CAUSE_SETTINGS_UNREADABLE,
  _CAUSE_PORT_UNREADABLE,
)

# The shim path baked into every supervisor unit; the prefix before it is the repo root.
# Plist form:   <string>/abs/repo/.claude/bin/lazy.runtime.sh</string>
# Systemd form: ExecStart=/abs/repo/.claude/bin/lazy.runtime.sh /abs/repo
_SHIM_RE = re.compile(
  r'(?:<string>|ExecStart=)"?(?P<root>.+?)/\.claude/bin/lazy\.runtime\.sh',
)


# ----------------------------------------------------------------------------------------
class RegistryRow:
  """
  Keys of one daemon row as returned by `enumerate_local_daemons`.

  The same names form the external JSON contract of the `daemon-list` CLI subcommand.

  Attributes:
    REPO_ID: The supervisor unit's `<REPO_ID>` segment.
    REPO_ROOT: The absolute repo-root path extracted from the unit.
    REPO_LABEL: The resolved `repo` metric label for the daemon.
    METRICS_ENABLED: Whether the repo's `daemon.metrics.enabled` flag is on.
    BIND: The metrics endpoint bind address.
    PORT: The metrics endpoint TCP port.
  """

  # The supervisor unit's `<REPO_ID>` segment.
  REPO_ID = "repo_id"
  # The absolute repo-root path extracted from the unit.
  REPO_ROOT = "repo_root"
  # The resolved `repo` metric label for the daemon.
  REPO_LABEL = "repo_label"
  # Whether the repo's `daemon.metrics.enabled` flag is on.
  METRICS_ENABLED = "metrics_enabled"
  # The metrics endpoint bind address.
  BIND = "bind"
  # The metrics endpoint TCP port.
  PORT = "port"


# ----------------------------------------------------------------------------------------
class HolderKey:
  """
  Keys of the port-holder dict returned by `find_holder`.

  Attributes:
    PID: The listening process id.
    COMMAND: The listening process command name.
    REPO_ROOT: The registered daemon repo holding the port, when the listener is one of ours.
  """

  # The listening process id.
  PID = "pid"
  # The listening process command name.
  COMMAND = "command"
  # The registered daemon repo holding the port, when the listener is one of ours.
  REPO_ROOT = "repo_root"


def _xdg_config_home() -> Path:
  """
  Resolve the XDG config home directory for the current user.

  Notes:
    - Reads the process environment.

  Returns:
    The value of `$XDG_CONFIG_HOME` when set, otherwise `~/.config`.
  """
  # an explicit XDG override wins over the home-relative default
  # waiver: external XDG env-var name, not a domain constant
  if (env := os.environ.get("XDG_CONFIG_HOME")):
    return Path(env)
  # waiver: XDG default directory name, not a domain constant
  return Path.home() / ".config"


def scrape_targets_path() -> Path:
  """
  Return the canonical location of the host's Prometheus scrape-targets file.

  Notes:
    - Reads the process environment; touches no file.

  Returns:
    Absolute path `<XDG config home>/lazycortex/scrape-targets.json`.
  """
  return _xdg_config_home() / MetricsNet.SCRAPE_TARGETS_REL


def _unit_dir(platform: str) -> Path:
  """
  Return the directory holding the current user's own supervisor units for the given platform.

  Notes:
    - Reads the process environment; touches no unit file.

  Args:
    platform: A `sys.platform`-style token; `darwin` selects launchd, anything else systemd.

  Returns:
    `~/Library/LaunchAgents` on macOS; `<XDG config home>/systemd/user` otherwise.
  """
  # macOS keeps per-user launchd agents in a fixed home-relative location
  if platform == _DARWIN:
    # waiver: macOS filesystem layout names, not domain constants
    return Path.home() / "Library" / "LaunchAgents"
  # waiver: systemd user-unit filesystem layout names, not domain constants
  return _xdg_config_home() / "systemd" / "user"


def _unit_paths(platform: str) -> list[Path]:
  """
  List the lazycortex supervisor unit files of the current user on this host.

  Notes:
    - Lists the unit directories; on macOS also reads the plists of the services started at boot and looks up the
      owner of the home directory.

  Args:
    platform: A `sys.platform`-style token, as in `_unit_dir`.

  Returns:
    Unit files sorted by name, one per unit name; empty when no unit directory exists.

  Raises:
    OSError: If a directory of the units cannot be listed.
  """
  # systemd keeps every unit of the user in one directory
  if platform != _DARWIN:
    return sorted(_list_units(_unit_dir(platform), _SERVICE_PREFIX, _SERVICE_SUFFIX))

  # a checkout met in both directories is one daemon, and the unit started at boot stands for it
  units = { path.name: path for path in _list_units(_unit_dir(platform), _PLIST_PREFIX, _PLIST_SUFFIX) }
  for path in _list_units(system_service.SYSTEM_DIR, _PLIST_PREFIX, _PLIST_SUFFIX):
    if system_service.is_own_unit(path, home = Path.home()):
      units[path.name] = path
  return [ units[name] for name in sorted(units) ]


def _list_units(base: Path, prefix: str, suffix: str) -> list[Path]:
  """
  List the unit files of one directory that follow a naming convention.

  Notes:
    - Lists the directory; changes nothing.

  Args:
    base: Directory to list.
    prefix: What a unit's file name starts with.
    suffix: What a unit's file name ends with.

  Returns:
    The matching files in no particular order; empty when the directory does not exist.

  Raises:
    OSError: If the directory cannot be listed.
  """
  # guard: no unit directory means no daemon was installed there
  if not base.is_dir():
    return []
  return [ base / name for name in os.listdir(base) if name.startswith(prefix) and name.endswith(suffix) ]


def parse_repo_root_from_unit(text: str) -> str | None:
  """
  Extract the repository root path from a supervisor unit's body.

  Args:
    text: Full text of a launchd plist or systemd service unit.

  Returns:
    The absolute repo-root string preceding the `/.claude/bin/lazy.runtime.sh` shim path,
    or None when the unit does not contain the shim invocation.
  """
  match = _SHIM_RE.search(text)

  # guard: unit without the shim path is not a lazycortex runtime unit
  if match is None:
    return None
  return match.group(_ROOT_GROUP)


def read_unit_roots(platform: str | None = None) -> set[Path]:
  """
  Collect the checkouts the installed supervisor units run a daemon for.

  Notes:
    - Lists the unit directories and reads the unit files; writes nothing.
    - A unit that cannot be read or names no checkout is left out, and nothing is recorded about it.

  Args:
    platform: A `sys.platform`-style token; the running platform when omitted.

  Returns:
    The resolved root of each checkout.

  Raises:
    OSError: If the directory of the units cannot be listed.
  """
  platform = platform or sys.platform
  roots: set[Path] = set()
  for path in _unit_paths(platform):
    try:
      root = parse_repo_root_from_unit(path.read_text(encoding = "utf-8"))
    except (OSError, UnicodeDecodeError):
      continue
    if root is not None:
      roots.add(Path(root).resolve())
  return roots


def _repo_id_from_unit_name(name: str, platform: str) -> str:
  """
  Recover the `<REPO_ID>` segment from a supervisor unit filename.

  Args:
    name: Unit filename, e.g. `com.lazycortex.runtime.Money-1a2b3c4d.plist`.
    platform: A `sys.platform`-style token, as in `_unit_dir`.

  Returns:
    The identifier between the platform prefix and suffix.
  """
  if platform == _DARWIN:
    return name[len(_PLIST_PREFIX):-len(_PLIST_SUFFIX)]
  return name[len(_SERVICE_PREFIX):-len(_SERVICE_SUFFIX)]


def enumerate_local_daemons(platform: str | None = None, *, repo: Path) -> list[dict]:
  """
  Enumerate every lazycortex runtime daemon installed on this host.

  Each daemon is paired with its repo's merged `daemon.metrics` settings (tracked file plus
  local overlay). Daemons that cannot be resolved are skipped, and the failure is recorded in the
  error ledger of the asking repository. None of the repos involved belongs to the caller, so one
  unreadable neighbour never fails the enumeration.

  Guarantees:
    - A single unit that cannot be read or parsed, or whose repo no longer exists or has
      unreadable settings, is skipped rather than aborting the whole call.
    - Every skipped unit, whatever made it unusable, is recorded in the error ledger of the asking `repo`, one
      incident per cause; an enumeration that no longer meets a cause closes that cause's incident.
    - A unit started at boot that does not name the asking user, or cannot be read far enough to tell, is not that
      user's and is not recorded as a skipped unit.
    - The returned list is always sorted by unit name.

  Notes:
    - Reads the unit files and each checkout's settings, and may run `git` in a checkout to label it.
    - Appends to the error ledger of the asking `repo` when a unit is skipped or an open incident is closed.

  Args:
    platform: Optional `sys.platform` override; defaults to the current platform.
    repo: Root of the asking repository, whose error ledger receives the skipped units and holds the incidents a
      clean enumeration closes.

  Returns:
    One dict per daemon with the `RegistryRow` keys, sorted by unit name.

  Raises:
    OSError: If a directory of the units cannot be listed.
  """

  # Contract:
  # A single unit that cannot be read or parsed, or whose repo no longer exists or has
  # unreadable settings, is skipped rather than aborting the whole call; the result is
  # always whatever subset of units could be successfully resolved.

  # Contract:
  # Every skipped unit is recorded in the error ledger of the asking `repo`, one incident per
  # cause, whatever made the unit unusable: an unreadable unit file, a unit that names no repo
  # root, a repo that no longer exists, unreadable settings, or a metrics port that is not a
  # number. An enumeration that no longer meets a cause closes that cause's incident. A unit started at boot that
  # does not name the asking user, or cannot be read far enough to tell, is not that user's and is no skipped unit.

  # Contract:
  # The returned list is always sorted by unit name.

  # Domain(runtime.metrics):
  # # Host daemon registry derived from supervisor units
  # The list of runtime daemons on a host is never kept in a database of its own; it is
  # recovered afresh each time by reading every installed supervisor unit and reading back the
  # checkout path each one was set up for. On macOS the units started at login and those started
  # at boot are read alike; of the latter, only the ones that run as the asking user count. The
  # checkout path is the join key into the checkout's own settings, so a daemon's identity and its
  # metrics configuration always stay in step with whichever checkout currently owns the unit, even
  # after the checkout moves or its settings change — there is nothing else to keep synchronized.

  platform = platform or sys.platform
  rows: list[dict] = []

  # each skipped unit, filed under its cause, for the ledger once the walk is done
  skipped: dict[str, list[str]] = { cause: [] for cause in _CAUSES }
  for path in _unit_paths(platform):
    name = path.name

    # guard: a unit file that cannot be read has no repo root to join — skip it
    try:
      text = path.read_text(encoding = "utf-8")
    except (OSError, UnicodeDecodeError) as e:
      skipped[_CAUSE_UNIT_UNREADABLE].append(f"{name}: {e}")
      continue
    root_str = parse_repo_root_from_unit(text)

    # guard: unit without a parseable repo root cannot be joined with settings — skip, never crash
    if root_str is None:
      skipped[_CAUSE_UNIT_UNPARSEABLE].append(f"{name}: no shim path")
      continue
    repo_root = Path(root_str)

    # guard: repo deleted while its unit lingered — settings are gone, skip
    if not (repo_root / SettingsFile.REL).is_file():
      skipped[_CAUSE_REPO_MISSING].append(f"{root_str}: {name}")
      continue

    # guard: settings that cannot be read or parsed carry no metrics configuration — skip the unit
    try:
      daemon_cfg = load_section(repo_root / SettingsFile.REL, SettingsKey.DAEMON)
    except (OSError, ValueError) as e:
      skipped[_CAUSE_SETTINGS_UNREADABLE].append(f"{root_str}: {e}")
      continue
    metrics_cfg = daemon_cfg.get(DaemonKey.METRICS) or {}

    # guard: a port that does not resolve to a number is an unreadable setting
    try:
      port = int(metrics_cfg.get(DaemonKey.PORT, MetricsNet.PORT_BASE))
    except (TypeError, ValueError) as e:
      skipped[_CAUSE_PORT_UNREADABLE].append(f"{root_str}: {e}")
      continue
    rows.append({
      RegistryRow.REPO_ID: _repo_id_from_unit_name(name, platform),
      RegistryRow.REPO_ROOT: str(repo_root),
      RegistryRow.REPO_LABEL: metrics.resolve_repo_label(repo_root, metrics_cfg.get(DaemonKey.REPO_LABEL)),
      RegistryRow.METRICS_ENABLED: bool(metrics_cfg.get(DaemonKey.ENABLED)),
      # waiver: inline network default literal shared with runtime_daemon, not a domain constant
      RegistryRow.BIND: metrics_cfg.get(DaemonKey.BIND, "127.0.0.1"),
      RegistryRow.PORT: port,
    })

  # every cause the walk met reaches the asking repository's ledger; a cause it met no more is closed
  for cause, units in skipped.items():
    if units:
      _record_skip(repo, cause, "; ".join(units))
    else:
      _settle_skip(repo, cause)
  return rows


def _incident_key(repo: Path, cause: str) -> str:
  """
  Build the key of the asking repository's incident for one cause of a skipped unit.

  Args:
    repo: Repository root whose error ledger holds the incident.
    cause: The cause the unit was skipped for.

  Returns:
    The key `daemon-registry:<repo name>/<cause>`.
  """
  return f"{_INCIDENT_PREFIX}{Path(repo).name}/{cause}"


def _record_skip(repo: Path, cause: str, units: str) -> None:
  """
  Open the asking repository's incident for the units an enumeration skipped for one cause.

  Notes:
    - Appends an event to the repository's error ledger; a repeat within a short window is dropped.

  Args:
    repo: Repository root whose error ledger receives the incident.
    cause: The cause the units were skipped for.
    units: The skipped units with their errors, on one line.
  """
  error_ledger.record(Path(repo), {
    IncidentKey.INCIDENT: _incident_key(repo, cause),
    IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.DAEMON_ERROR,
    IncidentKey.CAUSE: cause,
    IncidentKey.ACTOR: IncidentActor.DAEMON,
    IncidentKey.SEVERITY: IncidentSeverity.WARN,
    IncidentKey.DETAIL: f"daemon registry skipped unit(s): {units}",
  })


def _settle_skip(repo: Path, cause: str) -> None:
  """
  Close the asking repository's open incident for one cause an enumeration no longer meets.

  Notes:
    - Reads the error journal and appends a resolved event only when the incident is open.

  Args:
    repo: Repository root whose error ledger holds the incident.
    cause: The cause the enumeration met no more.
  """
  # limit: one journal read per cause on every enumeration, bounded by the journal's retention window; keep an index
  # of open incidents if the enumeration rate ever makes those reads show
  error_ledger.resolve_if_open(
    Path(repo), _incident_key(repo, cause), resolution = IncidentResolution.AUTO_RECOVERED,
    kind = IncidentKind.DAEMON_ERROR, actor = IncidentActor.DAEMON,
  )


def find_holder(port: int, registry: list[dict] | None = None, *, repo: Path) -> dict | None:
  """
  Best-effort identification of the process currently listening on a TCP port.

  Uses `lsof` to find the listener and cross-references the daemon registry so a conflict
  with another lazycortex daemon is reported with its repo path.

  Guarantees:
    - Never raises because `lsof` is missing, times out, or produces unexpected output;
      such conditions resolve to no holder found instead.

  Notes:
    - Runs `lsof` and blocks until it answers or times out.
    - With a listener found and `registry` omitted, reads the host's supervisor units and writes the error ledger of
      `repo` as an enumeration does.

  Args:
    port: TCP port to inspect.
    registry: Optional pre-computed `enumerate_local_daemons()` result; computed when omitted.
    repo: Root of the asking repository, whose error ledger receives the units skipped while `registry` is computed.

  Returns:
    A dict with the `HolderKey` keys (`repo_root` present only when the port belongs to a
    registered daemon); None when no listener is found or `lsof` is unavailable.

  Raises:
    OSError: If `registry` is omitted and a directory of the units cannot be listed.
  """

  # Contract:
  # This call never raises because `lsof` is missing, times out, or produces unexpected
  # output; any such condition resolves to no holder found rather than propagating.

  # Domain(runtime.metrics):
  # # Distinguishing a registered daemon from a foreign listener
  # A port occupied by one of this host's own registered daemons is not a conflict — it is
  # simply that daemon's metrics endpoint doing its job. Naming the listener as a conflict is
  # meaningful only once it has been checked against the registry: a listener whose port
  # matches a metrics-enabled row belongs to that row's checkout, and every listener whose port
  # matches nothing in the registry is a stranger to the fleet.

  # a command name that is not valid UTF-8 is decoded with replacement characters rather than raising
  try:
    proc = subprocess.run(
      # waiver: external lsof CLI flags, not domain constants
      ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fpc"],
      capture_output = True, text = True, check = False, timeout = _LSOF_TIMEOUT_SEC, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    )
  except (FileNotFoundError, subprocess.TimeoutExpired):
    # lsof missing or wedged — holder identification is best-effort only
    return None
  pid: int | None = None
  command: str | None = None
  for line in proc.stdout.splitlines():
    # lsof -F output: `p<pid>` and `c<command>` field lines
    # waiver: external lsof -F field-prefix letters, not domain constants
    if line.startswith("p") and pid is None:
      try:
        pid = int(line[1:])
      except ValueError:
        continue
    # waiver: external lsof -F field-prefix letters, not domain constants
    elif line.startswith("c") and command is None:
      command = line[1:]

  # guard: no listener on the port
  if pid is None:
    return None
  # waiver: fallback command name for a listener lsof could not name
  holder: dict = { HolderKey.PID: pid, HolderKey.COMMAND: command or "unknown" }
  registry = registry if registry is not None else enumerate_local_daemons(repo = repo)
  for row in registry:
    if row[RegistryRow.METRICS_ENABLED] and row[RegistryRow.PORT] == port:
      holder[HolderKey.REPO_ROOT] = row[RegistryRow.REPO_ROOT]
      break
  return holder


def write_scrape_targets_file(out: Path | None = None, registry: list[dict] | None = None, *, repo: Path) -> dict:
  """
  Write the Prometheus file_sd scrape-targets file covering every metrics-enabled daemon.

  The file is server-blind: each entry carries only the address the local scraper reaches the
  daemon at, with the daemon's port and the `repo` label — no repo paths, no credentials.

  Guarantees:
    - Every written entry carries the address the local Prometheus scraper on this host can reach
      the daemon at (loopback for a daemon bound to a wildcard address, the bound address
      otherwise), the daemon's port, and the `repo` label; it never carries a repository path or
      a credential.
    - The file is replaced atomically; a reader never observes a partially written file.

  Notes:
    - Writes the file, creating its directory if needed; a file that already holds the same content is left alone.
    - With `registry` omitted, reads the host's supervisor units and writes the error ledger of `repo` as an
      enumeration does.

  Args:
    out: Optional output path; defaults to `scrape_targets_path()`.
    registry: Optional pre-computed `enumerate_local_daemons()` result; computed when omitted.
    repo: Root of the asking repository, whose error ledger receives the units skipped while `registry` is computed.

  Returns:
    A dict with `path` (the written file), `count` (number of targets), and `targets`
    (the file content that was written).

  Raises:
    OSError: If the file cannot be read or written, or `registry` is omitted and a directory of the units cannot be
      listed.
  """

  # Contract:
  # Every written entry carries the address the local Prometheus scraper on this host can
  # reach the daemon at (loopback for a daemon bound to a wildcard address, the bound address
  # otherwise), the daemon's port, and the `repo` label; it never carries a repository path
  # or a credential.

  # Contract:
  # The scrape-targets file is replaced atomically; a concurrent reader never observes a
  # partially written file.

  # Domain(runtime.metrics):
  # # Server-blind scrape targets named by their reachable address
  # The scrape-targets file names only what a collector needs to reach a daemon's metrics
  # endpoint — never a repository path or a credential. A daemon bound to every interface is
  # named by its loopback address rather than its wildcard bind, because the file only ever
  # describes how this same host's own collector reaches a daemon that lives on it. A daemon
  # bound to one specific address is not reachable on loopback, so it is named by exactly the
  # address the operator configured, whatever that address is.

  registry = registry if registry is not None else enumerate_local_daemons(repo = repo)
  targets = []
  for row in registry:
    # daemons without metrics contribute no scrape target
    if not row[RegistryRow.METRICS_ENABLED]:
      continue

    # a wildcard bind is scraped over loopback; anything else is scraped at its bind address
    # waiver: inline network literals, not domain constants
    address = "127.0.0.1" if row[RegistryRow.BIND] in ("0.0.0.0", "::") else row[RegistryRow.BIND]
    targets.append({
      # waiver: external Prometheus file_sd schema field names, not internal keys
      "targets": [f"{address}:{row[RegistryRow.PORT]}"],
      # waiver: external Prometheus file_sd schema field names, not internal keys
      "labels": { "repo": row[RegistryRow.REPO_LABEL] },
    })
  path = out or scrape_targets_path()
  path.parent.mkdir(parents = True, exist_ok = True)
  body = json.dumps(targets, indent = 2) + "\n"

  # a file already carrying this content is left alone, so every repo's install run
  # regenerating the host-wide file never churns it when nothing changed
  if path.is_file() and path.read_text(encoding = "utf-8") == body:
    # waiver: external JSON contract field names of the metrics-scrape-file CLI, not internal keys
    return { "path": str(path), "count": len(targets), "targets": targets }
  tmp = path.with_suffix(path.suffix + _TMP_SUFFIX)
  tmp.write_text(body, encoding = "utf-8")
  os.replace(tmp, path)
  # waiver: external JSON contract field names of the metrics-scrape-file CLI, not internal keys
  return { "path": str(path), "count": len(targets), "targets": targets }
