"""
Install-phase verbs for the `lazycortex-core` CLI.

This module backs the subcommands the `lazy-core.install` and `lazy-core.doctor` skills call instead of
embedding Python: running the idempotent bootstrap install phases, managing the host-to-checkout daemon gate,
and keeping the repository's `.gitignore` current.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import DaemonKey, ModelLimitKey, SettingsFile, SettingsKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_repo_root, query_settings_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_install_phases import (  # pylint: disable=import-error
  bootstrap_daemon_git,
  bootstrap_lazy_settings_local_gitignore,
  bootstrap_lazyignore,
  bootstrap_logs_dir,
  bootstrap_memory_dir,
  ensure_expert_permissions,
  ensure_gitattributes_lf,
  ensure_gitignore_lines,
  has_index_crlf,
  install_live_session_launcher,
  migrate_log_hooks,
  record_python_env,
  PermissionOutcome,
  PermissionReportKey,
  resolve_unit_interpreter,
  SETTINGS_LOCAL_JSON_REL,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section, load_tracked_section, save_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from seed_value_cli import SeedValueError, seed as seed_value  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable


# The shipped `.lazyignore` template the lazyignore phase seeds from.
# waiver: shipped template location relative to this bin/ dir, fixed by the plugin layout
_LAZYIGNORE_TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / ".lazyignore"

# The daemon settings install seeds when absent, with their default values.
_DAEMON_DEFAULTS: dict[str, object] = {
  DaemonKey.ENABLED: False,
  DaemonKey.POLLING_INTERVAL_SEC: 5,
  DaemonKey.CLEANUP_COMPLETED_AFTER: "7d",
  DaemonKey.CLEANUP_FAILED_AFTER: "30d",
  DaemonKey.CLEANUP_DEAD_AFTER: "7d",
  DaemonKey.STREAM_IDLE_TIMEOUT_SEC: 900,
  DaemonKey.STREAM_MAX_RETRIES: 3,
}

# The shipped base spend limit of one expert session, in dollars, seeded into `models.max_budget_usd`.
_BASE_MAX_BUDGET_USD = 27

# The Claude Code settings files the retired log-hook commands are stripped from.
# waiver: external Claude Code settings locations, not reusable domain keys
_LOG_HOOK_SETTINGS = ( ".claude/settings.json", ".claude/settings.local.json" )

# Width of the SHA-256 prefix that keeps two same-named checkouts apart in the supervisor unit name
_REPO_ID_HASH_LEN = 8


def _read_short_host() -> str:
  """
  Return this machine's short hostname, lowercased, as the `run_here` gate keys it.

  Returns:
    The hostname up to its first dot, lowercased.
  """
  return socket.gethostname().split(".")[0].lower()


def _run_phase_logs(root: Path, template: Path) -> None:
  """
  Run the logs phase: runtime dirs, the local-settings gitignore slot, and the `.lazyignore` seed.

  Args:
    root: Repository root the phase bootstraps.
    template: Shipped `.lazyignore` template to seed from.
  """
  # waiver: outcome-line labels read by the install skill, not reusable domain keys
  print(".logs/+.runtime/:", bootstrap_logs_dir(root))
  # waiver: outcome-line labels read by the install skill, not reusable domain keys
  print("lazy.settings.local.json:", bootstrap_lazy_settings_local_gitignore(root))
  # waiver: outcome-line labels read by the install skill, not reusable domain keys
  print(".lazyignore:", bootstrap_lazyignore(root, template))


def _run_phase_gitattributes(root: Path) -> None:
  """
  Run the gitattributes phase: pin LF in `.gitattributes`, then say whether the index needs renormalizing.

  Args:
    root: Repository root the phase bootstraps.
  """
  # waiver: outcome-line labels read by the install skill, not reusable domain keys
  print(".gitattributes:", ensure_gitattributes_lf(root))

  # CRLF already in the index is not rewritten by the rule; the operator renormalizes it once
  # waiver: outcome-line label and tokens read by the install skill, not reusable domain keys
  print("renormalize:", "needed" if has_index_crlf(root) else "not-needed")


def _run_phase_log_hooks(root: Path) -> None:
  """
  Run the log-hooks phase: strip retired log-hook commands from project and user settings.

  Args:
    root: Settings root whose `.claude/` settings files are migrated alongside the user's.
  """
  # both scopes are migrated — the retired hooks were installed at whichever scope the plugin was
  for rel in _LOG_HOOK_SETTINGS:
    for base in (root, Path.home()):
      path = base / rel
      print(f"{path}: {migrate_log_hooks(path)}")


def _run_phase_daemon_defaults(root: Path) -> int:
  """
  Run the daemon-defaults phase that seeds the daemon's settings and the base session spend limit.

  Notes:
    - The daemon section is written back only when seeding actually added a key; a run that finds
      every key already present leaves the settings file untouched.
    - The base spend limit is written as an install seed: it follows the shipped default while the operator has not
      changed it and is never overwritten once changed.
    - Prints one outcome line per seeded part.

  Args:
    root: Repository root whose tracked settings receive the seeds.

  Returns:
    Process exit code: 0 when every part was seeded or already present, 1 when the `models` section is not an
    object, reported as `models: error <message>`.

  Raises:
    json.JSONDecodeError: If the tracked settings file is not valid JSON.
  """
  settings = root / SettingsFile.REL

  # Domain(install.reconciliation):
  # # Defaults are seeded only where a key is absent
  # Installing seeds each daemon default only into a key the settings do not carry yet; a value
  # already present is left exactly as it is, whatever it says, so re-running the install never
  # overwrites an operator's choice and the phase is idempotent. The outcome word tells a run that
  # added at least one key apart from one that found everything already present. The routines
  # section follows the same rule: it is created empty only when the file has no such section.

  # seed the absent daemon keys and report whether anything changed
  section = load_tracked_section(settings, SettingsKey.DAEMON)
  # waiver: the snapshot must be taken before the seeding loop mutates the section in place; the outcome
  # word compares the two states, so the copy cannot be inlined at its single read below
  before = dict(section)
  for key, value in _DAEMON_DEFAULTS.items():
    section.setdefault(key, value)

  # a run that seeded nothing leaves the file untouched — a rewrite would only reformat it
  if section != before:
    save_section(settings, SettingsKey.DAEMON, section)
  # waiver: outcome-line labels and tokens read by the install skill, not reusable domain keys
  print("daemon: bootstrapped" if section != before else "daemon: already-present")

  # the git block is seeded by its own bootstrap, which reports its outcome word
  # waiver: outcome-line label read by the install skill, not a reusable domain key
  print("git: " + bootstrap_daemon_git(root))

  # the routines section is seeded empty so the daemon's reader finds a section, not a stub
  if SettingsKey.ROUTINES not in (json.loads(settings.read_text(encoding = "utf-8")) if settings.exists() else {}):
    save_section(settings, SettingsKey.ROUTINES, {})
    # waiver: outcome-line label and token read by the install skill, not reusable domain keys
    print("routines: bootstrapped")
  else:
    # waiver: outcome-line label and token read by the install skill, not reusable domain keys
    print("routines: already-present")

  # the base session spend limit is an install seed: refreshed while untouched, never over the operator's value
  try:
    state = seed_value(settings, SettingsKey.MODELS, [ ModelLimitKey.MAX_BUDGET_USD ], _BASE_MAX_BUDGET_USD)
  except SeedValueError as error:
    # a `models` section the seed cannot read is reported as the phase's outcome, never as a traceback
    # waiver: outcome-line label and token read by the install skill, not reusable domain keys
    print(f"models: error {error}")
    return 1

  # the seed's verdict is the section's outcome
  # waiver: outcome-line label read by the install skill, not a reusable domain key
  print(f"models: {state}")
  return 0


def compute_repo_id(root: Path) -> str:
  """
  Derive the supervisor unit's repo id from the checkout's absolute path.

  Guarantees:
    - The id of a checkout at a given absolute path never changes between runs or versions: installed unit names
      and launchd labels are built from it, and a different id would orphan every unit already installed.

  Args:
    root: Repository root the id names.

  Returns:
    The root's basename joined to the first eight hex digits of the path's SHA-256.
  """

  # Contract:
  # The id of a checkout at a given absolute path never changes between runs or versions: installed unit names and
  # launchd labels are built from it, and a different id would orphan every unit already installed.

  # the basename keeps the unit name readable; the hash keeps two same-named checkouts apart
  absolute = os.path.abspath(root)
  return os.path.basename(absolute) + "-" + hashlib.sha256(absolute.encode()).hexdigest()[:_REPO_ID_HASH_LEN]


# waiver: phase names are the install-phase verb's own vocabulary; every phase takes (root, template)
# waiver: declared below the phase functions it references rather than in the constants section — a
# module-level table cannot forward-reference functions defined later in the file
_PHASES: dict[str, Callable[[Path, Path], None]] = {
  "logs": _run_phase_logs,
  "gitattributes": lambda root, _template: _run_phase_gitattributes(root),
  "log-hooks": lambda root, _template: _run_phase_log_hooks(root),
  "memory-dir": lambda root, _template: print(bootstrap_memory_dir(root)),
  "daemon-git": lambda root, _template: print(bootstrap_daemon_git(root)),
  "repo-id": lambda root, _template: print(compute_repo_id(root)),
  "interpreter": lambda root, _template: print(resolve_unit_interpreter(root)),
  "live-session": lambda root, _template: print(install_live_session_launcher(root, Path.home())),
}
# waiver: phase names are the install-phase verb's own vocabulary
# The phases whose root is the nearest directory holding the settings files they read or write, not the checkout's
# root; the daemon's own settings, permissions and interpreter stay at the checkout's root, where the daemon
# reads them
_SETTINGS_PHASES = frozenset({ "log-hooks" })

# waiver: phase name is the install-phase verb's own vocabulary; kept out of `_PHASES` because it takes `--command`
_PYTHON_ENV_PHASE = "python-env"
# waiver: phase name is the install-phase verb's own vocabulary; kept out of `_PHASES` because it sets the exit code
_PERMISSIONS_PHASE = "permissions"
# waiver: phase name is the install-phase verb's own vocabulary; kept out of `_PHASES` because it sets the exit code
_DAEMON_DEFAULTS_PHASE = "daemon-defaults"


def _run_phase_permissions(root: Path) -> int:
  """
  Run the permissions install phase and report its outcome as one JSON line.

  Notes:
    - Prints the reconciliation report to standard output on success, or a `perms-failed` report carrying the
      settings file path and the reason on failure.

  Args:
    root: Checkout whose `.claude/settings.local.json` receives the block.

  Returns:
    Process exit code: 0 when the block is current, 1 when the settings file could not be read or written.
  """
  # the phase brings the permission block current and keeps its report for the output
  try:
    report = ensure_expert_permissions(root)
  # an unreadable or unwritable settings file fails the phase with the reason, never a silent skip
  except OSError as error:
    print(json.dumps({
      PermissionReportKey.OUTCOME: PermissionOutcome.FAILED,
      PermissionReportKey.PATH: str(root / SETTINGS_LOCAL_JSON_REL),
      PermissionReportKey.MESSAGE: f"cannot update the permission file: {error}",
    }))
    return 1

  # the phase's report is the verb's whole output
  print(json.dumps(report))
  return 0


def cmd_install_phase(argv: list[str]) -> int:
  """
  Run the `install-phase` subcommand: execute one named bootstrap phase and print its outcome.

  Guarantees:
    - The `permissions` phase prints exactly one JSON line; when the settings file cannot be read or written it
      exits 1 and that line carries `outcome` set to `perms-failed`, `path` and `message`.

  Args:
    argv: Argument vector after the subcommand name (phase name, optional `--template`, `--cwd`).

  Returns:
    Process exit code: 0 on success; 1 when the `permissions` phase cannot read or write the settings file,
    after printing a one-line JSON failure report.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
    json.JSONDecodeError: If the tracked settings file, or for `interpreter` the local one, is not valid JSON.
    ValueError: If `live-session` finds no interpreter fit for the launcher, or a settings file it reads is not valid
      JSON or does not hold a JSON object where one is required.
    OSError: If `live-session` cannot read or write a file.
    RightsWriteError: If a routine's process runs a phase that changes a file that grants rights.
  """

  # Contract:
  # The `permissions` phase prints exactly one JSON line to standard output. When the settings file cannot be read
  # or written, the verb exits 1 and that line carries `outcome` set to `perms-failed`, `path` and `message`;
  # the install skill branches on that outcome.

  # the verb's command line: the phase name, the template override, and the repo-root override
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core install-phase")
  # waiver: argparse CLI signature — phase names are this verb's own vocabulary
  parser.add_argument("phase", choices = [ *_PHASES, _PYTHON_ENV_PHASE, _PERMISSIONS_PHASE, _DAEMON_DEFAULTS_PHASE ])
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--template", default = None, help = "Path to the .lazyignore template (logs phase)")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--command", default = None, help = "Interpreter command the probe resolved (python-env)")
  args = parser.parse_args(argv)

  # python-env records the command this process was launched with, so it runs under that interpreter
  if args.phase == _PYTHON_ENV_PHASE:
    # guard: the phase cannot record a command it was not given
    if args.command is None:
      # waiver: argparse-style usage error wording, not a domain key
      parser.error("python-env requires --command")
    # waiver: outcome-line label read by the install skill, not a reusable domain key
    print("python-env:", record_python_env(query_settings_root(args.cwd), args.command, sys.executable))
    return 0

  # the permissions phase reports as JSON and fails the verb when its write does not land; the permissions are the
  # daemon's, so they live at the checkout's root
  if args.phase == _PERMISSIONS_PHASE:
    return _run_phase_permissions(query_repo_root(args.cwd))

  # the daemon-defaults phase fails the verb when the base spend limit cannot be seeded; the daemon's sections live
  # at the checkout's root
  if args.phase == _DAEMON_DEFAULTS_PHASE:
    return _run_phase_daemon_defaults(query_repo_root(args.cwd))

  # the named phase runs against the nearest settings root when it rewrites the session's settings files, else the
  # repository root, and prints its outcome word for the skill to read
  root = query_settings_root(args.cwd) if args.phase in _SETTINGS_PHASES else query_repo_root(args.cwd)
  _PHASES[args.phase](root, Path(args.template) if args.template else _LAZYIGNORE_TEMPLATE)
  return 0


def _normalize_gate(gate: dict[object, object]) -> dict[str, object]:
  """
  Normalize a `daemon.run_here` gate to lowercase, stripped host keys.

  Args:
    gate: The gate mapping as recorded in settings, keyed by host however it was spelled.

  Returns:
    The same entries keyed by the host's short name in lowercase with surrounding whitespace removed.
  """
  return { str(key).strip().lower(): val for key, val in gate.items() }


def evaluate_run_here(root: Path) -> str:
  """
  Classify the `daemon.run_here` gate for this host against the given checkout.

  Args:
    root: Checkout the gate is tested against.

  Returns:
    `unset` when no gate is configured, `invalid-shape` when it is not a mapping,
    `not-this-host` when this host has no entry or its entry is not a non-empty string
    (an empty string, a number, null), which counts as no entry, `run-here` when the entry
    names this checkout, `not-this-checkout` when it names another.

  Raises:
    json.JSONDecodeError: If the tracked settings file is not valid JSON.
  """

  # Domain(runtime.authorization):
  # # One authorized host-and-checkout pair per repository
  # A repository names, per host, the single checkout allowed to run its autonomous runtime. The
  # gate is keyed by the host's short name compared case-insensitively, and the named checkout
  # matches only when both paths resolve to the same location on disk, so a symlinked or
  # differently spelled path to the same directory still counts. A missing gate, a gate that is
  # not a mapping, a host absent from it, and a host mapped to another checkout are four distinct
  # verdicts; only an exact match authorizes a run here.

  # a gate that is missing or not a mapping names no checkout for this host
  if not isinstance(gate := load_section(root / SettingsFile.REL, SettingsKey.DAEMON).get(DaemonKey.RUN_HERE), dict):
    # waiver: CLI outcome tokens read by the install skill, not reusable domain keys
    return "unset" if gate is None else "invalid-shape"

  # a host absent from the gate, or mapped to anything but a non-empty string, never runs a daemon
  if not isinstance(mapped := _normalize_gate(gate).get(_read_short_host()), str) or not mapped:
    # waiver: CLI outcome token read by the install skill, not a reusable domain key
    return "not-this-host"

  # the entry authorizes this checkout only when both paths resolve to the same location
  # waiver: CLI outcome tokens read by the install skill, not reusable domain keys
  return (
    "run-here" if Path(mapped).expanduser().resolve() == root.expanduser().resolve() else "not-this-checkout"
  )


def read_run_here_entry(root: Path) -> tuple[str | None, str | None]:
  """
  Read the `daemon.run_here` entry that names where the daemon of this repository runs.

  Args:
    root: Checkout whose settings hold the gate.

  Returns:
    The host key and the checkout path as recorded, from the usable entries only (a path that is a
    non-empty string): this host's entry when it is usable, else the gate's first usable entry;
    `(None, None)` when the gate is missing, not a mapping, or holds no usable entry.

  Raises:
    ValueError: If the tracked or the local overlay settings file is not valid JSON or its top level is not a JSON
      object.
  """
  gate = load_section(root / SettingsFile.REL, SettingsKey.DAEMON).get(DaemonKey.RUN_HERE)

  # guard: a gate that is missing or not a mapping names no checkout at all
  if not isinstance(gate, dict):
    return None, None

  # only an entry naming a checkout as a non-empty string is usable; any other value names no path
  usable = { host: path for host, path in _normalize_gate(gate).items() if isinstance(path, str) and path }

  # guard: no usable entry, so nothing names where the daemon runs
  if not usable:
    return None, None

  # this host's usable entry wins; without one, the first usable entry names where the daemon runs
  this_host = _read_short_host()
  host = this_host if this_host in usable else next(iter(usable))
  return host, usable[host]


def update_run_here(root: Path, *, enable: bool) -> None:
  """
  Point this host's `daemon.run_here` entry at the given checkout, or drop it.

  Guarantees:
    - Other hosts' entries are preserved; a gate that was not a mapping is replaced by one.

  Args:
    root: Checkout this host's entry names when `enable` is true.
    enable: Whether this host should run the daemon in `root`.

  Raises:
    json.JSONDecodeError: If the tracked settings file is not valid JSON.
  """

  # Contract:
  # Other hosts' entries are preserved; a gate that was not a mapping is replaced by one.

  # the gate is normalized to lowercase host keys so this host's entry is found however it was spelled
  settings = root / SettingsFile.REL
  section = load_tracked_section(settings, SettingsKey.DAEMON)
  prior = section.get(DaemonKey.RUN_HERE)
  gate = _normalize_gate(prior) if isinstance(prior, dict) else {}

  # this host's entry is rewritten to name the checkout, or dropped when the daemon must not run here
  host = _read_short_host()
  if enable:
    gate[host] = str(root.expanduser().resolve())
  else:
    gate.pop(host, None)

  # the normalized gate replaces whatever shape was recorded
  section[DaemonKey.RUN_HERE] = gate
  save_section(settings, SettingsKey.DAEMON, section)


def cmd_daemon_run_here(argv: list[str]) -> int:
  """
  Run the `daemon-run-here` subcommand: `check` prints the gate outcome, `set` rewrites it.

  With `--json`, `check` prints one JSON object with the keys `state`, `host` and `path`: `state` is the gate
  verdict, `host` and `path` name the usable gate entry (one whose path is a non-empty string) the verdict rests
  on, this host's entry when usable, else the gate's first usable entry; an entry whose value is not a non-empty
  string is skipped. Both are null when no usable entry exists (gate missing, not a mapping, or without a usable
  entry).

  Args:
    argv: Argument vector after the subcommand name (`check`, or `set` with `--on` / `--off`,
      plus optional `--cwd` and `--json`).

  Returns:
    Process exit code: 0 on success.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
    json.JSONDecodeError: If the tracked settings file is not valid JSON.
  """
  # the verb's command line: the action word, the direction switch, and the repo-root override
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core daemon-run-here")
  # waiver: argparse CLI signature — action names are this verb's own vocabulary
  parser.add_argument("action", choices = [ "check", "set" ])
  switch = parser.add_mutually_exclusive_group()
  # waiver: argparse CLI signature, not a domain key
  switch.add_argument("--on", dest = "on", action = "store_true", help = "Map this host to this checkout")
  # waiver: argparse CLI signature, not a domain key
  switch.add_argument("--off", dest = "off", action = "store_true", help = "Drop this host from the gate")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--json", dest = "json", action = "store_true", help = "Print the verdict as JSON (check)")
  args = parser.parse_args(argv)
  root = query_repo_root(args.cwd)

  # `check` prints the verdict and never writes; as JSON it also names the gate entry the verdict rests on
  # waiver: action name is this verb's own vocabulary, matched against the argparse choices above
  if args.action == "check":
    state = evaluate_run_here(root)
    host, path = read_run_here_entry(root) if args.json else ( None, None )
    # waiver: CLI outcome fields read by the calling plugin, not reusable domain keys
    print(json.dumps({ "state": state, "host": host, "path": path }) if args.json else state)
    return 0

  # guard: a write must say which way it goes
  if not (args.on or args.off):
    # waiver: argparse-style usage error wording, not a domain key
    parser.error("set requires --on or --off")

  # rewrite the gate and echo the direction the install skill reads back
  update_run_here(root, enable = args.on)
  # waiver: CLI outcome token read by the install skill, not a reusable domain key
  print("on" if args.on else "off")
  return 0


def cmd_gitignore_ensure(argv: list[str]) -> int:
  """
  Run the `gitignore-ensure` subcommand: make sure ignore lines are present in the repo's `.gitignore`.

  Prints a JSON report with the file's state (`created` when the file did not exist) and the lines git
  already tracks, which an ignore line cannot untrack.

  Args:
    argv: Argument vector after the subcommand name (one or more ignore lines, optional `--cwd`).

  Returns:
    Process exit code: `0`.
  """
  # the verb names one or more ignore lines; the repo root follows the dispatcher convention
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-core gitignore-ensure")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("line", nargs = "+")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  args = parser.parse_args(argv)
  root = query_repo_root(args.cwd)

  # the line lands through the one ignore-file writer; a file absent before the call is reported as created
  # waiver: filesystem filename idiom, not a domain constant
  existed = (root / ".gitignore").exists()
  state = ensure_gitignore_lines(root, args.line)

  # an ignore line does not untrack a file git already records, so such a line is named for the caller
  tracked = [
    line for line in args.line
    if subprocess.run(
      [ "git", "ls-files", "--error-unmatch", "--", line ],
      cwd = str(root), capture_output = True, check = False,
    ).returncode == 0
  ]
  # waiver: CLI outcome fields and token read by the calling skill, not reusable domain keys
  print(json.dumps({ "state": state if existed else "created", "tracked": tracked }))
  return 0
