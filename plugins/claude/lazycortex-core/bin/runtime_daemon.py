"""
Generic per-repo serial runtime daemon.

Drives one repository's routine schedule on a single timeline. Routines registered in `lazy.settings.json`
are evaluated each iteration; eligible ones dispatch sequentially, log their result, and update last-run
state. Health is guarded by pre-iteration git sync, post-iteration push, dirty-tree skip, and loop
detection on bot-author commits. Retry policy lives in routine implementations, not in the daemon.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
# pylint: disable-next=import-error
from plugin_locator import find_checkout_toplevel, find_git_common_dir, installed_plugin_root, query_repo_root
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import commit_guard  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import cron  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import daemon_registry  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import metrics  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import provider_usage  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import expert_runtime  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import incident_closers  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import routine_state_cleanup  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_gc  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_dirs import is_cache_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from rights_commits import RightsFileCommitError, refuse_rights_files  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from routine_commands import RoutineCommandGate  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
# pylint: disable-next=import-error
from routine_types import (
  RoutineConfigError, RoutineProviderError, dispatch_routine, is_schedule_due, validate_routine_entry,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from inbox_guard import check_inbox_collision  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import index_guard  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from worktree_tasks import WorktreeTaskManager  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from code_fingerprint import CodeFingerprint  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from rate_limit_flag import is_date  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  PUMP_ROUTINE, DaemonKey, DiscardedCommitKey, EnvVar, GitConfigKey, HaltKey, HaltReason, IncidentActor,
  IncidentKey, IncidentKind, IncidentPhase, IncidentResolution, IncidentSeverity, IncidentState, InboxGuardKey,
  JobConfigKey, PluginFile, RoutineKey, RoutineType, RuntimeFile, SettingsFile, SettingsKey, StateKey,
  TickResultKey,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


POST_TICK_MAX_PUSH_ATTEMPTS = 3
# Sleeps between retries of a remote-touching git command whose failure looks like a transport
# blip. One entry per retry, so the command runs len()+1 times at worst and costs sum() seconds.
REMOTE_RETRY_BACKOFF_SEC = ( 2.0, 5.0, 10.0 )
# Backoff before re-attempting a local git command that lost a race for `.git/index.lock` — held
# for the fraction of a second another writer of the same checkout (an expert job commit) needs.
LOCAL_LOCK_RETRY_BACKOFF_SEC = ( 0.5, 1.5 )
# Substrings that mark a failed local git invocation as index-lock contention rather than an
# answer git computed. Both must appear in stderr: the lock path and the create failure.
_GIT_LOCK_PATH_MARKER = "index.lock"
_GIT_LOCK_CREATE_MARKERS = ( "File exists", "Unable to create" )
# Git's own state directories for an unfinished rebase, one per rebase backend; either one present
# means a rebase started and stopped, none means no rebase is underway.
_GIT_REBASE_STATE_DIRS = ( "rebase-merge", "rebase-apply" )
# Substrings that mark a git failure as unreachable-remote rather than a refusal git computed.
# Matched case-insensitively against stderr. A non-fast-forward rejection deliberately matches
# none of these — it is an answer from a reachable remote and must surface on the first attempt.
_GIT_TRANSPORT_MARKERS = (
  "could not resolve host",
  "could not read from remote repository",
  "unable to access",
  "connection timed out",
  "connection refused",
  "connection reset",
  "network is unreachable",
  "no route to host",
  "operation timed out",
  "temporary failure in name resolution",
  "ssh: connect to host",
  "kex_exchange_identification",
  "remote end hung up unexpectedly",
  "early eof",
  "rpc failed",
  "broken pipe",
  "timed out",
)
# Default wall-clock cap for the operator's post-push hook; overridable via daemon.git.post_push_timeout_sec
DEFAULT_POST_PUSH_TIMEOUT_SEC = 30
# Hourly throttle for runtime-log + worktree cleanup (seconds).
_CLEANUP_INTERVAL_SEC = 3600
# How often the provider gauges are taken anew (seconds), and when each checkout's were last taken
_PROVIDER_GAUGES_SEC = 30.0
_provider_gauges_at: dict[Path, float] = {}
# Filename shape every dated journal in this ecosystem writes, wherever under `.logs/` it lives.
_DATED_LOG_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.jsonl\Z")
# Supervisor stdout/stderr captures — no date in the name, and the supervisor holds their fd open.
_CAPTURE_LOG_NAMES = frozenset({ "launchd.err.log", "launchd.out.log" })
# Size at which a supervisor capture is trimmed, and the tail kept when it is.
_CAPTURE_LOG_MAX_BYTES = 1024 * 1024
_CAPTURE_LOG_TAIL_BYTES = 256 * 1024

# How many characters of a failed routine's failure text its incident keeps — taken from the end
_ROUTINE_DETAIL_CHARS = 200

# The pause between daemon passes when `daemon.polling_interval_sec` is absent or unusable
_DEFAULT_POLLING_INTERVAL_SEC = 5.0

# Causes of the daemon's own `daemon_error` incidents, each closed by the success of the step that failed
# An exception the iteration, the authorisation re-check or the publish judgement survived
_CAUSE_INTERNAL_EXCEPTION = "internal_exception"
# A startup step that raised before the loop began
_CAUSE_STARTUP_EXCEPTION = "startup_exception"
# A failure of the loop tail between two passes
_CAUSE_LOOP_TAIL_EXCEPTION = "loop_tail_exception"
# A failure of the hourly housekeeping
_CAUSE_CLEANUP_FAILED = "cleanup_failed"
# A failure to pin the daemon's git-hook filter
_CAUSE_HOOK_FILTER_EXCEPTION = "hook_filter_exception"
# An unusable polling interval the daemon replaced with its default
_CAUSE_POLLING_INTERVAL_INVALID = "polling_interval_invalid"
# A metrics port another process already holds
_CAUSE_METRICS_PORT_CONFLICT = "metrics_port_conflict"
# A checkout refused because it lies inside a Dropbox folder
_CAUSE_DROPBOX_DENIED = "dropbox_denied"
# A machine or checkout `daemon.run_here` does not authorise
_CAUSE_RUN_HERE_DENIED = "run_here_denied"
# A requested unit sync that could not be started or did not succeed
_CAUSE_PENDING_RELOAD_FAILED = "pending_reload_failed"
# A commit in the way of the checkout that tracks a file rights are read from
_CAUSE_RIGHTS_FILE = "rights_file_in_commit"
# Cause of the incident of a routine whose command the shared settings may not name
_CAUSE_COMMAND_REFUSED = "routine_command_refused"
# Seconds between two checks of a running unit sync; a stop request ends the wait at once
_RELOAD_POLL_SEC = 0.2
# Incident-key prefix of a worktree-sweep failure
_SWEEP_INCIDENT_PREFIX = "worktree:sweep/"
# Incident-key prefix of a routine failure
_ROUTINE_INCIDENT_PREFIX = "routine:"
# A tick faster than this with no work done is treated as quiet (not log-worthy).
_QUIET_TICK_MAX_SEC = 1.5
# Dirty-tree halt messages truncate the path list to this many lines.
_MAX_DIRTY_PATH_LINES = 50
# The entry whose presence in a folder makes it a git checkout: a directory, or a file in a linked worktree.
_GIT_DIR = ".git"
# The environment variable naming the directories git never looks in when it searches upward for a checkout.
_GIT_CEILING_ENV = "GIT_CEILING_DIRECTORIES"
# The environment variable that lets git's upward search cross onto another filesystem. Git reads it as a
# boolean: unset, empty, one of the false words in any letter case, or an integer zero keeps the search on one
# filesystem; the true words and every non-zero integer let it cross, and any other value makes git refuse to run.
_GIT_ACROSS_FS_ENV = "GIT_DISCOVERY_ACROSS_FILESYSTEM"
_GIT_FALSE_WORDS = ( "", "false", "no", "off" )
# An integer zero as git parses it: leading whitespace, a sign, zero in octal or hexadecimal digits, and one unit
# suffix. Nothing may follow, and no other digit form is zero.
_GIT_ZERO_PATTERN = re.compile(r"[ \t\n\v\f\r]*[+-]?(?:0+|0[xX]0+)[kKmMgG]?")
# The one line that stands for the dirt of a tree git could not report. Like the truncation line it starts
# with the mark of a line that names no path, so a caller that recovers dirty paths passes it over.
UNREADABLE_TREE_LINE = "... (the working tree could not be read: git status failed)"
# Home-relative root of the Claude Code plugin cache; layout is <registry>/<plugin>/<version>/bin/<plugin>.
PLUGIN_CACHE_REL = ".claude/plugins/cache"
# The main loop's termination event — module-level because the signal handlers set it and the main loop waits on it.
# waiver: module-level mutable state, one per process by design — the signal handlers set it and the main loop
# waits on it
_STOP_EVENT = threading.Event()

# limit: the open daemon-error causes are read from the ledger once per process and then tracked in memory, so a
# cause another process (a manual tick) opens is closed only after this daemon restarts; read the ledger per pass if
# that ever matters
# The open daemon-error causes of each repository this process drives, read once from the ledger and kept current
# by every record and close this process makes.
# waiver: module-level mutable state, one per process by design — every daemon guard records through one entry point
_OPEN_DAEMON_CAUSES: dict[Path, set[str]] = {}
# The refused routine commands this process last settled with the journal, by repository, then by routine name.
# waiver: module-level mutable state, one per process by design — the pass that reads the registry is its one writer
_REFUSED_ROUTINES: dict[Path, dict[str, str]] = {}
# The daemon-error causes recorded during the current pass of each repository, which a later step of that pass never
# closes.
# waiver: module-level mutable state, one per process by design — the loop clears it at the start of every pass
_PASS_DAEMON_CAUSES: dict[Path, set[str]] = {}

# The variable every spawn reads its OAuth token from, and the marker recording which value the daemon
# itself exported there — a SHA-256 digest, never the token, so it survives an in-place restart safely
# waiver: Claude Code's own environment-variable name, not a domain key
_OAUTH_TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"
_TOKEN_MARK_ENV = EnvVar.DAEMON_TOKEN_MARK


LOOP_DETECT_THRESHOLD = 5
"""
Threshold for the per-(author, patch-id) loop-detection halt rule.

Halt when any single (bot-email, patch-id) signature accumulates this many commits within the
detection window — i.e. the bot keeps re-committing the *same diff*. Sized so a busted state machine
caps its damage at a few spawns before a human shows up. Overridable via
`daemon.loop_detect_threshold` in settings.
"""

LOOP_DETECT_WINDOW_FACTOR = 4
"""
Default multiplier applied to threshold to derive the commit-history window size.

`loop_detect_window = loop_detect_threshold * LOOP_DETECT_WINDOW_FACTOR` unless overridden by
`daemon.loop_detect_window` in settings.
"""

# Reason recorded when a per-pass re-check finds a settings file it cannot read.
_UNREADABLE_RUN_HERE = "daemon.run_here unreadable: settings file empty or not valid JSON"
# Wait before the confirming re-read of a settings file found unreadable mid-save.
_REGATE_REREAD_SEC = 1.0
# Stderr announcement of a halt, filled with the halt reason and the moment the daemon idles until.
HALT_ANNOUNCE_TEMPLATE = "DAEMON HALTED ({reason}) — idle until {until}\n"
# Seconds per unit suffix of a duration string such as `7d` or `30m`.
_DURATION_UNITS = { "s": 1, "m": 60, "h": 3600, "d": 86400 }
# Usage text the script prints for `-h` / `--help`.
_USAGE = (
  "Usage: runtime_daemon.py [<repo-root>]\n\n"
  "Drive the lazycortex runtime daemon at the root of the checkout <repo-root> sits in\n"
  "(default: the checkout $LAZY_REPO_ROOT, else the current directory, sits in)."
)


class GitPullDivergedError(RuntimeError):
  """
  Raised when the daemon's pre-iteration git sync detects divergent histories.

  Signals that local `HEAD` and `origin/<branch>` share a common ancestor that is neither side, meaning
  both ends carry commits the other does not, in a repository whose daemon pulls but never pushes. Such
  a daemon has no publish that would replay the local commits, so they are the operator's to place.
  """


class GitPushFailedError(RuntimeError):
  """
  Raised when the daemon's post-iteration push exhausts every retry.

  Signals that the routine commit cannot be published to `origin/<branch>`. Either an operator is
  pushing into the daemon's branch (rare and indicative of a coordination bug) or the push is refused
  for non-race reasons such as authentication, force-protection, or permission.
  """


class GitRebaseNotStartedError(RuntimeError):
  """
  Raised when the unpublished commits can be neither replayed onto origin nor discarded.

  Signals that the replay did not start, stopped for a reason other than a content conflict, or met a
  conflict whose discard could not be journalled — for example an untracked file in the daemon's checkout
  sits where a commit must land, or another rebase is already underway. The commits stay local and the
  daemon halts until an operator clears the cause. The message names the cause, with git's own error
  output when git reported one.
  """


def _git_common_dir(repo_root: Path) -> Path:
  """
  Resolve the git directory shared by a checkout and every worktree linked to it.

  Args:
    repo_root: Absolute path to the repository.

  Returns:
    Absolute path to the common git directory — `<repo>/.git` in an ordinary checkout, the
    originating checkout's git directory when `repo_root` is a linked worktree.

  Raises:
    FileNotFoundError: When the path does not exist.
    subprocess.CalledProcessError: When git cannot answer for this path — no repository, or no git.
  """
  # guard: a path that does not exist fails instead of resolving to something
  if not repo_root.is_dir():
    raise FileNotFoundError(f"no such repository directory: {repo_root}")

  # the shared locator names the directory, absolute, whichever worktree asks
  found = find_git_common_dir(repo_root)

  # guard: git cannot answer for this path, which every caller treats as a failed git command
  if found is None:
    # waiver: git CLI vocabulary, not domain constants
    raise subprocess.CalledProcessError(128, [ "git", "rev-parse", "--git-common-dir" ])
  return found


def _operator_hooks_dir(repo_root: Path) -> Path:
  """
  Resolve the hook directory git would consult for this checkout without the daemon's override.

  Args:
    repo_root: Absolute path to the repository.

  Returns:
    Absolute path to the operator's hook directory: the configured `core.hooksPath` when set,
    otherwise git's own default inside the common git directory.

  Raises:
    subprocess.CalledProcessError: When the fallback needs the common git directory and git cannot
      answer for this path.
  """
  # the read runs with this process's own pin stripped: git counts environment-config slots as
  # config, so a daemon restarted through `os.execv` would otherwise read back its own filtered
  # directory as if the operator had configured it
  proc = subprocess.run(
    [ "git", "config", "--get", EnvVar.GIT_HOOKS_PATH ],
    cwd = repo_root, capture_output = True, text = True, check = False,
    env = strip_hooks_path(dict(os.environ)), encoding = "utf-8",
    # waiver: stdlib decode-error mode, not a domain constant
    errors = "surrogateescape",
  )
  configured = proc.stdout.strip()

  # with no override configured git falls back to its own default location
  if not configured:
    # waiver: filesystem path idiom, not a domain constant
    return _git_common_dir(repo_root) / "hooks"
  return (repo_root / configured).resolve()


def _rebuild_hook_dir(repo_root: Path, allowed: list[str]) -> Path:
  """
  Rebuild the filtered hook directory the daemon points git at, and return its path.

  Only the operator hooks named in `allowed` are linked into it, so a hook the operator has not
  vetted never runs under the daemon. Symlinks rather than copies: an operator edit to a vetted
  hook takes effect without a rebuild. The directory is rebuilt from scratch on every call, so a
  name dropped from the allow-list stops running on the next loop pass.

  Args:
    repo_root: Absolute path to the repository.
    allowed: Hook filenames the operator has vetted for daemon runs.

  Returns:
    Absolute path to the rebuilt directory. It is empty — and therefore runs nothing — when the
    allow-list is empty or names only hooks the operator's directory does not carry.

  Raises:
    subprocess.CalledProcessError: When git cannot answer for this path.
    OSError: When the directory cannot be rebuilt or a link cannot be created.
  """

  # Domain(runtime.git-safety):
  # # Only vetted operator git hooks run under the daemon
  # Every git operation the autonomous runtime performs — its own and every routine's — reads
  # hooks from a filtered directory the runtime controls, never from the operator's real hook
  # directory directly. Only hook names the operator has explicitly named as safe for automated
  # runs are linked into that filtered directory; every other hook the checkout carries, vetted
  # or not for interactive use, simply does not exist as far as the automated runtime's git is
  # concerned. The one exception is the operator's own post-push command: it is the operator's
  # script, so it is run with the filter lifted and sees the operator's real hook configuration.
  # The runtime re-reads the vetted list on every pass of its own loop and rebuilds
  # the filtered directory from scratch whenever that list changed since the previous pass, or
  # whenever the set of vetted hooks actually present in the operator's hook directory changed,
  # or whenever the operator pointed git at a different hook directory altogether — so a vetted
  # hook added later, or a moved hook directory, takes effect on the very next pass, without a
  # restart and without anyone having to clean up a stale link by hand.

  # a from-scratch rebuild is what makes a dropped allow-list entry stop running
  # waiver: filesystem path idiom, not a domain constant
  hook_dir = _git_common_dir(repo_root) / "lazy-hooks"
  shutil.rmtree(hook_dir, ignore_errors = True)
  hook_dir.mkdir(parents = True, exist_ok = True)

  # every vetted name is linked from wherever git would have found it unfiltered; the list is an
  # operator's, so a name repeated in it must not abort the rebuild
  source_dir = _operator_hooks_dir(repo_root)
  for name in dict.fromkeys(allowed):
    source = source_dir / name

    # guard: the allow-list may name a hook this checkout does not carry
    if not source.is_file():
      continue
    (hook_dir / name).symlink_to(source)
  return hook_dir


def pin_hooks_path(hook_dir: Path) -> None:
  """
  Pin `core.hooksPath` for this process and everything it spawns, without touching any config file.

  Uses git's environment-config channel so the override travels by inheritance and leaves the
  operator's own repository config untouched.

  Guarantees:
    - Re-pinning replaces the daemon's own slot rather than appending, so an in-place restart that carries the
      environment never accumulates a duplicate slot.

  Args:
    hook_dir: Absolute path git should read hooks from.
  """

  # Contract:
  # Re-pinning replaces the daemon's own slot rather than appending — an `os.execv`
  # restart carries the environment, so appending would grow a duplicate slot on every restart.

  # the pin joins whatever config slots the environment already carries
  count = int(os.environ.get(EnvVar.GIT_CONFIG_COUNT) or 0)
  slot = count

  # an earlier pin in this process's environment is replaced in place — appending would leave the
  # stale slot behind, and the last one wins only by accident of ordering
  for index in range(count):
    if os.environ.get(f"{EnvVar.GIT_CONFIG_KEY}{index}") == EnvVar.GIT_HOOKS_PATH:
      slot = index
      break

  # the slot is written last so a partially-built pin is never visible to a spawn
  os.environ[f"{EnvVar.GIT_CONFIG_KEY}{slot}"] = EnvVar.GIT_HOOKS_PATH
  os.environ[f"{EnvVar.GIT_CONFIG_VALUE}{slot}"] = str(hook_dir)
  os.environ[EnvVar.GIT_CONFIG_COUNT] = str(max(count, slot + 1))


def strip_hooks_path(env: dict[str, str]) -> dict[str, str]:
  """
  Return a copy of `env` with the daemon's `core.hooksPath` pin removed.

  Callers hand this to a process that must see the operator's own hook configuration rather than the
  daemon's filtered directory: the post-push hook, and this module's own read of the operator's
  `core.hooksPath`. The remaining slots are renumbered because git rejects the whole command line
  when `GIT_CONFIG_COUNT` names a slot that does not exist.

  Guarantees:
    - Only numbered config slots are dropped; the variables that name config files (`GIT_CONFIG_GLOBAL`,
      `GIT_CONFIG_SYSTEM`, `GIT_CONFIG_NOSYSTEM`) are kept, so the spawn never falls back to the machine's own
      git configuration.

  Args:
    env: Environment mapping to sanitize.

  Returns:
    A new mapping carrying every other config slot, densely renumbered.
  """
  count = int(env.get(EnvVar.GIT_CONFIG_COUNT) or 0)

  # guard: no environment config in play — nothing to strip
  if count <= 0:
    return dict(env)

  # every slot except the daemon's own pin survives, in its original order
  kept = [
    ( env.get(f"{EnvVar.GIT_CONFIG_KEY}{index}"), env.get(f"{EnvVar.GIT_CONFIG_VALUE}{index}") )
    for index in range(count)
    if env.get(f"{EnvVar.GIT_CONFIG_KEY}{index}") != EnvVar.GIT_HOOKS_PATH
  ]

  # Contract:
  # Only numbered slots are dropped. `GIT_CONFIG_GLOBAL` / `GIT_CONFIG_SYSTEM` /
  # `GIT_CONFIG_NOSYSTEM` name config FILES, and removing them would silently fall the spawn back to
  # the machine's own git configuration.

  # the survivors are renumbered from zero: git refuses the whole command line on an index gap
  slot_names = { EnvVar.GIT_CONFIG_COUNT } | {
    f"{prefix}{index}"
    for prefix in ( EnvVar.GIT_CONFIG_KEY, EnvVar.GIT_CONFIG_VALUE )
    for index in range(count)
  }
  out = { k: v for k, v in env.items() if k not in slot_names }
  for index, ( key, value ) in enumerate(kept):
    out[f"{EnvVar.GIT_CONFIG_KEY}{index}"] = key or ""
    out[f"{EnvVar.GIT_CONFIG_VALUE}{index}"] = value or ""
  out[EnvVar.GIT_CONFIG_COUNT] = str(len(kept))
  return out


def _read_plugin_version() -> str:
  """
  Read the running plugin's version string from its shipped manifest.

  Returns:
    The `"version"` value from this plugin's `plugin.json`, or the literal `"unknown"` when the file
    is missing or malformed. The fallback is chosen to satisfy the `[A-Za-z0-9._-]` label format
    required by the metrics module.
  """
  # the plugin root is the parent of this file's `bin/` directory
  plugin_json = Path(__file__).resolve().parent.parent / PluginFile.MANIFEST_DIR / PluginFile.MANIFEST
  try:
    return json.loads(plugin_json.read_text(encoding = "utf-8"))[PluginFile.VERSION]
  except (FileNotFoundError, KeyError, json.JSONDecodeError):
    # waiver: stdlib idiom, not a domain constant
    return "unknown"


def _init_metrics_if_enabled(repo_root: Path) -> None:
  """
  Bring up the metrics endpoint when settings turn it on.

  Reads daemon settings once before the main loop starts. Metrics initialization is one-shot — the
  operator must restart the daemon to flip enablement on or off, even though the routine registry
  itself is hot-reloaded inside the loop.

  Notes:
    - When metrics are disabled in settings, the call returns without side effects.
    - When enabled, metrics are initialized with the resolved labels and exposed on the configured
      bind address and port.
    - When the configured port is already bound, the daemon records a `metrics_port_conflict`
      incident naming the current holder and keeps running without metrics — a taken port must
      never restart-loop the dispatch engine.
    - A `metrics_port_conflict` incident left by an earlier start is closed as `auto_recovered` when metrics are
      disabled or the port binds.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
  """
  settings_path = repo_root / SettingsFile.REL
  daemon = load_section(settings_path, SettingsKey.DAEMON)
  metrics_cfg = daemon.get(DaemonKey.METRICS, {})

  # guard: metrics opt-in not set — no port is wanted, so an earlier conflict no longer matters
  if not metrics_cfg.get(DaemonKey.ENABLED):
    _settle_daemon_cause(repo_root, _CAUSE_METRICS_PORT_CONFLICT)
    return
  repo_label = metrics.resolve_repo_label(repo_root, metrics_cfg.get(DaemonKey.REPO_LABEL))
  metrics.init(
    repo_label = repo_label,
    version = _read_plugin_version(),
    daemon_name = metrics_cfg.get(DaemonKey.DAEMON_NAME) or "lazycortex-runtime",
  )
  # waiver: inline numeric/default literal, not a domain constant
  port = int(metrics_cfg.get(DaemonKey.PORT, 9464))
  try:
    metrics.expose(
      # waiver: inline numeric/default literal, not a domain constant
      bind = metrics_cfg.get(DaemonKey.BIND, "127.0.0.1"),
      port = port,
    )
  except OSError as e:
    _record_metrics_port_conflict(repo_root, port, e)
    return

  # the port was bound, so an earlier conflict is over
  _settle_daemon_cause(repo_root, _CAUSE_METRICS_PORT_CONFLICT)


def compute_sleep(time_until_next: float, polling_interval_sec: float) -> float:
  """
  Compute the daemon's between-iteration sleep duration.

  Args:
    time_until_next: Seconds until the next routine becomes due.
    polling_interval_sec: Maximum sleep allowed before re-evaluating the schedule.

  Returns:
    A non-negative number of seconds; the smaller of `time_until_next` and `polling_interval_sec`,
    clamped to zero when either value is negative.
  """
  return max(0.0, min(time_until_next, polling_interval_sec))


def due_routines(now: float,
                 registry: dict,
                 last_run: dict,
                 *,
                 repo_root: Path,
                 system_stuck: bool = False) -> list[tuple[str, dict]]:
  """
  Return routines that are eligible to run right now, sorted by ascending priority.

  Guarantees:
    - Routines tied on priority are returned in the registry's own insertion order.
    - One routine whose schedule cannot be evaluated never stops the others: it is recorded in the error ledger as
      a broken routine entry, under the incident the registry validator opens for one, and skipped for that pass,
      and the other due routines are still returned.

  Args:
    now: Current wall-clock timestamp in seconds since the epoch.
    registry: Routine registry as loaded from `lazy.settings.json[routines]`, keyed by routine name.
    last_run: Mapping of routine name to its last successful run timestamp.
    repo_root: Absolute path to the repository whose error ledger receives the routine entries that cannot be
      evaluated.
    system_stuck: When true, the daemon is halted or the working tree is dirty; only routines marked
      with `ignore_halt: true`, plus the built-in expert pump, survive the filter so recovery
      routines and the jobs they dispatch can still run.

  Returns:
    A list of `(name, cfg)` pairs ordered by `priority` ascending.
  """

  # Domain(runtime.daemon-loop):
  # # Ordering and filtering the work eligible to run right now
  # Among every routine whose schedule has come due, the ones that run first are decided by an
  # explicit priority ranking the operator assigns per routine, with ties broken by the order the
  # routines were registered in — never by how urgently a routine is overdue. While the system is
  # in trouble — halted, or sitting on an unreviewed dirty tree — the eligible set narrows
  # sharply: only routines the operator has deliberately marked as safe to run through trouble
  # survive, so a recovery routine can still triage the very condition that is blocking
  # everything else, while ordinary work waits for the trouble to clear. The queue-driving
  # pump counts as one of those, because the recovery routine's own work is dispatched as a
  # queued job and reaches nothing without it.

  out = []
  for name, cfg in registry.items():
    # filter out normal routines while system is stuck; recovery routines stay, and so does
    # the pump — the halt-exempt jobs reach their spawn through it and nowhere else
    halt_exempt = cfg.get(RoutineKey.IGNORE_HALT, False) or name == PUMP_ROUTINE

    # a stuck system (halted or dirty tree) runs only its halt-exempt routines
    if system_stuck and not halt_exempt:
      continue
    if cfg.get(RoutineKey.TYPE) == RoutineType.SCHEDULE:
      try:
        # a schedule is due once a fire time of its expression has passed since its last run
        if is_schedule_due(name, cfg, now, last_run.get(name, 0)):
          out.append((name, cfg))
      except cron.CronError as error:
        # one routine's schedule that cannot be evaluated is that routine's own fault: it is recorded as
        # the broken entry it is and stepped over for this pass, and the routines after it are still judged
        _record_routine_config_invalid(repo_root, name, str(error))
    # waiver: inline numeric/default literal, not a domain constant
    elif now - last_run.get(name, 0) >= cfg.get(RoutineKey.INTERVAL_SEC, 5):
      out.append((name, cfg))

  # Contract:
  # Routines tied on priority are returned in the registry's own insertion order; how
  # overdue a routine is never decides a priority tie.

  # Contract:
  # One routine whose schedule cannot be evaluated NEVER stops the others: it is recorded in the error ledger
  # as the broken routine entry it is, under the same incident the registry validator opens for a broken
  # entry, and skipped for that pass, and the other due routines are still returned.

  # sort the eligible routines by ascending priority
  # waiver: inline numeric/default literal, not a domain constant
  out.sort(key = lambda item: item[1].get(RoutineKey.PRIORITY, 100))
  return out


def time_until_next_due(now: float, registry: dict, last_run: dict) -> float:
  """
  Compute seconds until the soonest routine becomes due.

  Args:
    now: Current wall-clock timestamp in seconds since the epoch.
    registry: Routine registry as loaded from `lazy.settings.json[routines]`, keyed by routine name.
    last_run: Mapping of routine name to its last successful run timestamp.

  Returns:
    The minimum number of seconds until any routine becomes due. Returns `float("inf")` when the
    registry is empty. May be negative when a routine is already overdue.
  """
  candidates = []
  for n, cfg in registry.items():
    if cfg.get(RoutineKey.TYPE) == RoutineType.SCHEDULE:
      # schedule routines wake up to be re-checked on each tick; the daemon's polling_interval_sec
      # floor keeps the loop honest
      # waiver: inline numeric/default literal, not a domain constant
      candidates.append(60.0)
    else:
      # waiver: inline numeric/default literal, not a domain constant
      candidates.append(last_run.get(n, 0) + cfg.get(RoutineKey.INTERVAL_SEC, 5) - now)
  return min(candidates) if candidates else float("inf")


def _loop_detect_check(
  repo_root: Path,
  state: dict,
  settings_path: Path,
) -> None:
  """
  Run the post-iteration loop-detect safety net against recent commit history.

  Halts the daemon when a single (bot-email, patch-id) signature accumulates commits at or above the
  configured threshold within the detection window — i.e. the same bot keeps committing the *same
  diff*. Bot identities are resolved from `experts.<name>.git_author.email` and
  `routines.<name>.git_author.email` in `lazy.settings.json` — deterministic command routines carry
  the same `git_author` block as experts, so a routine cycling on its own diff halts like an expert.
  Operator commits never trigger the rule because humans are not in either registry. Commit volume
  alone never trips it: a bot that touches one file hundreds of times with a different change each
  time is making progress, while a diff that lands unchanged over and over — directly, or as one leg
  of an A/B oscillation — is cycling by definition.

  Notes:
    - Skipped when not in a git repo, when the threshold is set below 2, or when no bot identities
      are registered across experts and routines.
    - Commits with an empty diff carry no patch-id and are ignored by the rule.
    - The check costs three git invocations and buffers the window's full patch text in memory.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    state: In-memory copy of the daemon's persisted state, mutated in place when a halt is recorded.
    settings_path: Absolute path to `lazy.settings.json`.
  """

  # Domain(runtime.daemon-loop):
  # # Halting a routine that keeps repeating its own diff
  # An autonomous routine that keeps committing exactly the same change over and over, under one
  # of the runtime's own recognised identities, is not making progress — it is stuck in a loop a
  # buggy state machine walked into, and left alone it would keep spending on itself forever. The
  # signal is content, not volume: a routine that touches the same file many times with a
  # different result each time is working normally, while the same diff landing repeatedly from
  # the same identity is cycling by definition, however that identity is spread across several
  # routines or experts. Once one identity's repeated diff crosses a configured count within a
  # recent stretch of history, the whole runtime halts rather than letting the cycle continue,
  # capping the damage at a handful of repeats before a human is pulled in. A commit that changes
  # nothing at all is not counted toward the rule — idle noise costs nothing, and halting the
  # runtime over it would cost more than it saves.

  daemon = load_section(settings_path, SettingsKey.DAEMON)
  threshold = int(daemon.get(DaemonKey.LOOP_DETECT_THRESHOLD, LOOP_DETECT_THRESHOLD))

  # guard: rule disabled via configuration
  if threshold < 2:
    return
  # waiver: "loop_detect_window" is a settings key string, not a magic literal
  window = int(daemon.get("loop_detect_window", threshold * LOOP_DETECT_WINDOW_FACTOR))
  # noinspection PyBroadException
  try:
    experts = load_section(settings_path, SettingsKey.EXPERTS)
    routines = load_section(settings_path, SettingsKey.ROUTINES)
  except Exception:
    return
  bot_emails: set[str] = set()

  # one loop over both registries — the entry shape (`git_author.email`) is identical in each
  for registry in ( experts, routines ):
    for nm, entry in registry.items():
      # guard: skip the version key and any non-dict entry
      if nm == SettingsKey.VERSION or not isinstance(entry, dict):
        continue
      # waiver: small internal subkey, not a reusable domain key
      email = ((entry.get(JobConfigKey.GIT_AUTHOR) or {}).get("email") or "").strip()
      if email:
        bot_emails.add(email)

  # guard: no registered bot authors to attribute commits to
  if not bot_emails:
    return

  # limit: the whole window's patch text is buffered in memory, adequate while the window stays in
  # the tens of commits; stream `git log -p` into `git patch-id` through Popen if it ever grows
  # read the patch stream as bytes so a latin-1 or binary diff cannot raise a decode error, hash it
  # by content through `git patch-id --stable` (per-commit `<patch-id> <sha>` output), and pull the
  # author and subject `patch-id` does not report from a second, metadata-only log
  try:
    patches = subprocess.run(
      [ "git", "--no-optional-locks", "log", f"-{window}", "--no-merges", "-p" ],
      cwd = str(repo_root), capture_output = True, check = False,
    )
    meta = subprocess.run(
      [ "git", "--no-optional-locks", "log", f"-{window}", "--no-merges", "--format=%H%x01%ae%x01%s" ],
      cwd = str(repo_root), capture_output = True, text = True, check = False, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    )
    ids = subprocess.run(
      [ "git", "patch-id", "--stable" ],
      cwd = str(repo_root), input = patches.stdout, capture_output = True, check = False,
    )
  except FileNotFoundError:
    return

  # guard: one of the git invocations failed
  if patches.returncode != 0 or meta.returncode != 0 or ids.returncode != 0:
    return

  # index the metadata log by sha so each patch-id line can be attributed and named
  by_sha: dict[str, tuple[str, str]] = {}
  for line in meta.stdout.splitlines():
    sha, _, rest = line.partition("\x01")
    email, _, subject = rest.partition("\x01")
    by_sha[sha.strip()] = ( email.strip(), subject.strip() )

  # tally each bot's diffs by content, keeping the offending subjects for the halt detail
  tally: dict[tuple[str, str], list[str]] = {}
  # waiver: "replace" is a stdlib decode-error mode, not a domain literal
  for line in ids.stdout.decode(errors = "replace").splitlines():
    patch_id, _, sha = line.partition(" ")
    email, subject = by_sha.get(sha.strip(), ( "", "" ))

    # only commits by a registered bot count toward the loop rule
    if email not in bot_emails:
      continue
    subjects = tally.setdefault(( email, patch_id ), [])
    subjects.append(subject)

    # a (bot, patch) signature reaching the threshold means the same diff keeps landing
    if len(subjects) >= threshold:
      _halt_daemon(
        # waiver: daemon error/trigger token, not an internal key
        repo_root, state, HaltReason.SUSPECTED_LOOP, "_loop_detect",
        f"patch-id {patch_id} committed {len(subjects)}x by {email!r} in last {window}: {subjects!r}",
      )
      return


def check_working_tree(repo_root: Path) -> list[str] | None:
  """
  Inspect the daemon repository's working tree for uncommitted changes.

  Guarantees:
    - A tree holding an untracked file is never reported clean, whatever the repository's own
      `status.showUntrackedFiles` setting says. An untracked folder is reported as one line naming the folder, so
      the line cap and the callers that recover dirty paths work on folders, not on every file inside them.
    - `None` is returned only when the tree is known clean: it was read and found clean, or the folder is outside
      every git checkout. A tree inside a checkout that could not be read, because git is unavailable or failed,
      is reported as exactly one line that names no path and starts with the same mark as the truncation line, so
      callers that recover dirty paths pass it over. A folder is inside a checkout when it or any folder above it
      that git's own upward search would reach holds a `.git` entry of any kind, which is not validated. The search
      stops at another device, unless git is told to cross filesystems or the setting that tells it holds a value
      git itself would refuse to read; it also stops at a ceiling directory and at a folder that cannot be looked at.
    - A dirty path whose bytes are not UTF-8 text is reported as a dirty line like any other, with each such byte
      kept as a surrogate escape, the form the file system's own name decoding uses, so a caller can hand the path
      back to the file system or to git unchanged. Such a path never turns the reading into the unreadable-tree
      line and never makes the call raise.
    - Every decision that lets work proceed, or that lifts or skips a halt, reads the tree through this function,
      so a tree that could not be read is never taken for a clean one.

  Notes:
    - Uses `--no-optional-locks` so the stat-cache refresh does not race the index lock — the dirty-
      tree check runs every daemon iteration and without this flag would grab the lock dozens of
      times per minute.
    - Passes `--untracked-files=normal` explicitly, so the repository's own `status.showUntrackedFiles` setting never
      changes what is reported and an untracked folder arrives as a single entry.
    - Uses `core.quotePath=false` so a non-ASCII name arrives as itself rather than as octal byte
      escapes, which a recovery caller would otherwise hand back to git as a literal pathspec.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.

  Returns:
    A list of dirty `git status --porcelain` lines, at most 50 of them, followed by one appended
    truncation sentinel line when more dirt exists. A tree inside a checkout that could not be read yields the single
    unreadable-tree line. Returns `None` for a tree read and found clean and for a folder outside every git checkout.
  """

  # Contract:
  # A tree holding an untracked file is NEVER reported clean, whatever the repository's own
  # `status.showUntrackedFiles` setting says. An untracked folder is reported as one line naming the folder, so
  # the line cap and the callers that recover dirty paths work on folders, not on every file inside them.

  # Contract:
  # `None` is returned ONLY when the tree is known clean: it was read and found clean, or the folder is outside
  # every git checkout. A tree inside a checkout that could not be read, because git is unavailable or failed, is
  # reported as exactly one line that names no path and starts with the same mark as the truncation line, so
  # callers that recover dirty paths pass it over. A folder is inside a checkout when it or any folder above it
  # that git's own upward search would reach holds a `.git` entry of any kind, which is not validated. The search
  # stops at another device, unless git is told to cross filesystems or the setting that tells it holds a value
  # git itself would refuse to read; it also stops at a ceiling directory and at a folder that cannot be looked at.

  # Contract:
  # A dirty path whose bytes are not UTF-8 text is reported as a dirty line like any other. The line carries the path
  # with each such byte kept as a surrogate escape, the form the file system's own name decoding uses, so a caller
  # can hand the path back to the file system or to git unchanged. Such a path NEVER turns the reading into the
  # unreadable-tree line and NEVER makes the call raise.

  # Contract:
  # Every decision that lets work proceed, or that lifts or skips a halt, MUST read the tree through this function,
  # so a tree that could not be read is NEVER taken for a clean one.

  # the tree is read once, and every answer this function gives comes from that one reading
  lines = _read_dirty_lines(repo_root)

  # a tree that could not be read is never reported clean: it is named by the one line that names no path
  if lines is None:
    return [ UNREADABLE_TREE_LINE ]

  # a clean tree, and a folder outside every checkout, report nothing
  if not lines:
    return None

  # a long list is cut, and a last line says so
  if len(lines) > _MAX_DIRTY_PATH_LINES:
    lines = [ *lines[:_MAX_DIRTY_PATH_LINES], "... (truncated, more dirty paths exist)" ]
  return lines


def _read_dirty_lines(repo_root: Path) -> list[str] | None:
  """
  Read the working tree's uncommitted changes from git.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.

  Returns:
    The `git status --porcelain` lines, empty for a clean tree and for a folder outside every git checkout when git
    cannot answer; `None` when, inside a checkout, git is unavailable or fails. A folder is inside a checkout when
    git's own upward search from it finds a `.git` entry. A path whose bytes are not UTF-8 text is returned in its
    line with each such byte kept as a surrogate escape, never refused.
  """
  # a folder outside every git checkout has no tree to protect, so a git that cannot answer there says nothing
  # is uncommitted; inside a checkout the same failure leaves the tree's state unknown
  unread: list[str] | None = None if _is_in_checkout(repo_root) else []
  try:
    rc = subprocess.run(
      [ "git", "--no-optional-locks", "-c", "color.status=never",
        "-c", "core.quotePath=false", "status", "--porcelain", "--untracked-files=normal" ],
      cwd = str(repo_root), capture_output = True, check = False,
    )
  # a git that cannot be launched, for whatever reason, leaves the tree as unread as one that fails
  except OSError:
    return unread

  # guard: git invocation failed
  if rc.returncode != 0:
    return unread

  # the listing is captured as bytes and decoded here, so no byte of a name is rewritten on the way
  raw = rc.stdout.decode(
    "utf-8",
    # waiver: stdlib decode-error mode, not a domain constant
    errors = "surrogateescape",
  ).rstrip("\n")
  return raw.split("\n") if raw else []


def _is_in_checkout(folder: Path) -> bool:
  """
  Tell whether a folder lies inside a git checkout, searching upward the way git does.

  Notes:
    - The search starts from the folder's real place, with links followed.
    - It never looks into the ceiling directory that `GIT_CEILING_DIRECTORIES` names above the folder; the starting
      folder itself is always looked at, even when it is a ceiling.
    - It does not go up into a parent on another device unless `GIT_DISCOVERY_ACROSS_FILESYSTEM` lets it. The
      variable is read as git reads a boolean: unset, empty, `false`, `no` or `off` in any letter case, or an
      integer zero (C syntax: leading whitespace, a sign, octal or hexadecimal zero, one `k`, `m` or `g` suffix)
      keep the search on one device. Every other value lets it cross: the true words, any non-zero integer, and
      also a value git itself would reject, which counts as crossing on purpose so that a checkout is never missed.
    - A `.git` entry of any kind counts and is not validated.
    - `GIT_DIR` is not consulted: with it set git does no search at all, while this function still searches.

  Args:
    folder: The folder to start from.

  Returns:
    True when the folder, or a folder above it that the search reaches, holds a `.git` entry; False when the
    search ends without one, including at a folder that cannot be looked at.
  """
  # git stays on the starting folder's filesystem unless it is told to cross onto others; only a value git reads
  # as false keeps it there, so a value git itself would reject counts as crossing and never hides a checkout
  across = os.environ.get(_GIT_ACROSS_FS_ENV)
  is_crossing = (
      across is not None and across.lower() not in _GIT_FALSE_WORDS and _GIT_ZERO_PATTERN.fullmatch(across) is None
  )

  # the search goes up one folder at a time, from the folder's real place, and ends where git itself stops
  try:
    folder = Path(os.path.realpath(folder))
    ceiling = _find_ceiling(str(folder))
    device = os.stat(folder).st_dev
    while not os.path.lexists(folder / _GIT_DIR):
      parent = folder.parent

      # guard: the root has no folder above it, and a ceiling directory is never looked in
      if parent == folder or str(parent) == ceiling:
        return False

      # guard: a folder on another device belongs to another filesystem, which git does not cross into
      # unless it is told to; the parent is looked at either way, so one that cannot be ends the search
      if os.stat(parent).st_dev != device and not is_crossing:
        return False
      folder = parent
  # a folder that cannot be looked at ends the search like any other boundary
  except OSError:
    return False
  return True


def _find_ceiling(path: str) -> str | None:
  """
  Find the directory git's upward search from a folder never looks in.

  Notes:
    - A relative entry of `GIT_CEILING_DIRECTORIES` is ignored, wherever it stands.
    - An entry before the first empty entry is resolved through its links, and ignored when it cannot be resolved,
      for example when a folder inside it does not exist.
    - An entry after an empty entry is used exactly as written, with no normalisation: less at most one closing
      separator it must be, character for character, a proper ancestor of `path`.
    - A folder is never its own ceiling.

  Args:
    path: The real path of the folder the search starts from.

  Returns:
    The nearest folder above `path` that `GIT_CEILING_DIRECTORIES` names, or `None` when it names none.
  """
  # git drops a relative entry, follows the links of every other entry and drops it when they cannot be followed,
  # until an empty entry says the entries after it are used exactly as written
  entries: list[str] = []
  is_resolving = True
  for entry in os.environ.get(_GIT_CEILING_ENV, "").split(os.pathsep):
    if not entry:
      is_resolving = False
    elif os.path.isabs(entry) and not is_resolving:
      entries.append(entry)
    elif os.path.isabs(entry):
      try:
        entries.append(os.path.realpath(entry, strict = True))
      except OSError:
        continue

  # git compares characters: an entry, less one closing separator, is a ceiling only when the path goes on below
  # it, and the longest such entry is the nearest ceiling
  longest = -1
  for entry in entries:
    length = len(entry) - 1 if entry.endswith(os.sep) else len(entry)
    if path.startswith(entry[:length]) and path[length:length + 1] == os.sep and path[length + 1:]:
      longest = max(longest, length)

  # guard: no entry names a folder above the path
  if longest < 0:
    return None
  return path[:longest] or os.sep


def _halt_daemon(
  repo_root: Path,
  state: dict,
  reason: str,
  triggered_by: str,
  detail: str,
) -> None:
  """
  Record a daemon halt to persistent state, opening its incident only when this call writes the standing halt.

  Writes a `daemon_halted` block into `state.json` when one is not already present, so an earlier
  halt with more specific attribution (e.g. expert + job_id) is kept, and logs the trigger detail
  to the runtime log so the operator running `/lazy-runtime.recover` can correlate the halt with a
  routine result entry. A log that cannot be written is reported on stderr and the halt is still recorded.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    state: In-memory copy of the daemon's persisted state, mutated in place.
    reason: Halt-reason code (e.g. `uncommitted_changes`, `git_pull_diverged`, `suspected_loop`).
    triggered_by: Routine or internal step that surfaced the halt condition.
    detail: Human-readable description routed into the routine log entry.
  """
  # a journal that cannot be written never keeps the halt itself from being recorded
  try:
    _log_routine_result(repo_root, {
      TickResultKey.NAME: triggered_by, TickResultKey.EXIT: -1, TickResultKey.DURATION_SEC: 0.0,
      TickResultKey.ERROR: f"{reason}: {detail}",
    })
  except OSError as e:
    sys.stderr.write(f"runtime daemon: halt {reason} not journalled: {e}\n")

  # guard: keep the earlier, more-specific halt attribution
  if StateKey.DAEMON_HALTED in state:
    return
  block = {
    HaltKey.HALTED_SINCE: time.time(),
    HaltKey.TRIGGERED_BY: triggered_by,
    HaltKey.REASON: reason,
    HaltKey.DIRTY_PATHS: [],
    IncidentKey.EXPERT: None,
    IncidentKey.JOB_ID: None,
  }

  # only a block this call wrote opens an incident; one already on disk is its writer's, and its
  # count is taken by the next observation if that writer could not take it
  if _insert_halt(repo_root, state, block):
    record_halt(repo_root, reason = reason, triggered_by = triggered_by, detail = detail)


def _insert_halt(repo_root: Path, state: dict, block: dict) -> bool:
  """
  Persist a halt block unless one already stands, and mirror the standing block into the in-memory state.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    state: In-memory copy of the daemon's persisted state, mutated in place.
    block: Halt block to persist when no halt stands yet.

  Returns:
    True when this call wrote `block`; False when a halt written by someone else already stood.
  """
  inserted: list[bool] = []

  # inserts the block into the freshly loaded state when no halt stands there, noting the insertion
  def _setdefault(loaded: dict) -> None:
    # guard: a standing block keeps its earlier, more specific attribution
    if StateKey.DAEMON_HALTED in loaded:
      return
    loaded[StateKey.DAEMON_HALTED] = block
    inserted.append(True)

  # atomic read-modify-write, so a halt another writer persisted since our load is never clobbered;
  # callers checking the in-memory state see whichever block now stands
  state[StateKey.DAEMON_HALTED] = runtime_state.update(repo_root, _setdefault)[StateKey.DAEMON_HALTED]
  return bool(inserted)


def _mark_halt_pending(repo_root: Path) -> None:
  """
  Leave the standing halt for the daemon to count, from a process that cannot count it itself.

  Args:
    repo_root: Absolute path to the repository whose standing halt is marked.
  """

  # sets the pending mark on the freshly loaded block when one stands
  def _mark(loaded: dict) -> None:
    # guard: no halt stands, so there is nothing left to count
    if not (halt := loaded.get(StateKey.DAEMON_HALTED)):
      return
    halt[HaltKey.METRIC_PENDING] = True

  # atomic read-modify-write, so the mark never resurrects a block cleared since this process loaded state
  runtime_state.update(repo_root, _mark)


def _count_pending_halt(repo_root: Path) -> None:
  """
  Count the standing halt in the daemon-halt metric once when its writer left the count pending.

  A halt block written by a process without metrics (the expert pump runs as a subprocess) carries
  a pending mark; the daemon, which owns the metrics, counts such a halt when it next observes it.
  A block without the mark is never counted here.

  Args:
    repo_root: Absolute path to the repository whose standing halt is observed.
  """
  # guard: only a process with metrics up can count, and only it may take the pending mark off
  if not metrics.is_enabled():
    return

  # the blocks this call took the mark off, read back for the count once the update has landed
  pending: list[dict] = []

  # takes the pending mark off the standing block, remembering the block for the count
  def _take(loaded: dict) -> None:
    # guard: no halt stands, or no pending mark on it
    if not (halt := loaded.get(StateKey.DAEMON_HALTED)) or not halt.get(HaltKey.METRIC_PENDING):
      return

    # take the pending mark off, so no later observation counts this block again
    halt.pop(HaltKey.METRIC_PENDING)
    pending.append(halt)

  # the mark is taken and the block read in one atomic update, so one block can never be counted twice
  runtime_state.update(repo_root, _take)

  # count each halt whose pending mark this call took
  for halt in pending:
    metrics.record_daemon_halt(
      reason = str(halt.get(HaltKey.REASON)), triggered_by = str(halt.get(HaltKey.TRIGGERED_BY)),
    )


def _halt_on_inbox_collision(repo_root: Path) -> bool:
  """
  Halt the daemon when another checkout on this host drives the same physical inbox.

  Two daemons over one inbox duplicate every dispatch from the first tick, and the duplicated
  work is not automatically reversible, so the daemon refuses to drive it.

  Notes:
    - The check runs once, at startup, and the halt is symmetric and permanent: both checkouts
      halt, and removing the other supervisor unit does not release the survivor — that needs
      an explicit recover. A collision created while a daemon is already running is invisible
      to it until its next start; the newly started daemon is the one that sees it and halts.
    - The return value reports whether a halt was raised, for a caller that wants to branch on
      it; the startup path ignores it, because a halted daemon still enters the loop so
      halt-ignoring routines can triage the halt.

  Args:
    repo_root: Absolute path to the repository the daemon is about to drive.

  Returns:
    True when a halt was raised; False when no collision was found.
  """
  collisions = check_inbox_collision(repo_root)

  # guard: no other daemon shares an inbox with this checkout
  if not collisions:
    return False
  detail = "; ".join(str(c[InboxGuardKey.DETAIL]) for c in collisions)
  state = runtime_state.load(repo_root)
  # waiver: daemon error/trigger token, not an internal key
  _halt_daemon(repo_root, state, HaltReason.INBOX_COLLISION, "run", detail)
  return True


def record_halt(repo_root: Path,
                *,
                reason: str,
                triggered_by: str,
                detail: str,
                expert: str | None = None,
                job_id: str | None = None) -> None:
  """
  Account for a halt block that was just written: open the halt incident and count the halt.

  Every path that writes a fresh `daemon_halted` block calls this once, right after the write, so
  the halt counter and the `halt:<repo>` incident the recover skill reads never depend on which
  component met the condition.

  Guarantees:
    - Opens one `daemon_halt` incident keyed `halt:<repo name>` in the error ledger, with `reason`
      as its cause. A `rate_limit` halt, which lifts itself, is `info`; every other halt is `crit`.
    - Counts the halt once in the daemon-halt counter when metrics are enabled in this process; a
      writer without metrics (the expert pump's subprocess) marks the standing block's count pending
      instead, and the daemon takes it when it next observes the block. Either way the halt is
      counted once, provided the daemon process has metrics enabled; with them off the pending
      count is never taken.
    - The incident carries `expert` and `job_id` when the caller names them and omits both fields
      otherwise.

  Args:
    repo_root: Absolute path to the repository whose halt is being recorded.
    reason: Halt-reason code matching the `daemon_halted.reason` field.
    triggered_by: Routine or internal step that surfaced the halt condition.
    detail: Human-readable description of the condition; cut to 200 characters in the ledger.
    expert: Name of the expert whose run raised the halt, recorded on the incident when given.
    job_id: Identifier of the job whose run raised the halt, recorded on the incident when given.
  """

  # Contract:
  # Opens the `halt:<repo name>` incident of kind `daemon_halt` with `reason` as its cause — the one
  # accounting step every halt writer shares, so the recover skill finds the incident whoever raised
  # the halt. The halt is counted exactly once: here when this process has metrics, otherwise the
  # standing block is marked pending and the daemon counts it on its next observation of the block.
  # The incident carries the `expert` and `job_id` of the job that raised the halt when the caller
  # names them, and omits both fields otherwise.

  # Contract:
  # A `rate_limit` halt MUST be recorded as `info`, and every other halt as `crit`.

  # the halt counter moves once per block: here when this process has metrics, otherwise the block
  # carries the pending mark and the daemon counts it when it next observes the block
  if metrics.is_enabled():
    metrics.record_daemon_halt(reason = reason, triggered_by = triggered_by)
  else:
    _mark_halt_pending(repo_root)

  # the incident is what `lazy-runtime.recover` reads to find and resolve the halt
  incident = {
    IncidentKey.INCIDENT: f"halt:{repo_root.name}", IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.DAEMON_HALT,
    IncidentKey.SEVERITY: error_ledger.derive_severity(IncidentKind.DAEMON_HALT, reason),
    IncidentKey.CAUSE: reason, IncidentKey.ACTOR: triggered_by or IncidentActor.DAEMON,
    IncidentKey.DETAIL: detail[:200],
  }

  # a halt raised by one expert job names that job, so the operator can trace the stop to its run
  if expert is not None:
    incident[IncidentKey.EXPERT] = expert
  if job_id is not None:
    incident[IncidentKey.JOB_ID] = job_id

  # open the halt incident in the error ledger, where the operator and recover find it
  error_ledger.record(repo_root, incident)


def _reconcile_halt_metric(state: dict) -> None:
  """
  Reconcile the daemon-halted gauge with the persisted halt block when metrics are enabled.

  Self-heals a stale gauge reading left over from an external recover or an auto-cleared halt,
  without touching the cumulative halt counter.

  Notes:
    - When metrics are not enabled, the call returns without side effects, so the halt path stays
      independent of the observability subsystem.

  Args:
    state: In-memory copy of the daemon's persisted state; carries the halt block when halted.
  """
  halt = state.get(StateKey.DAEMON_HALTED)
  reason = halt.get(HaltKey.REASON) if halt else None
  triggered_by = halt.get(HaltKey.TRIGGERED_BY) if halt else None
  if metrics.is_enabled():
    metrics.set_halt_gauge(reason = reason, triggered_by = triggered_by)


def _routine_error_detail(result: dict) -> str:
  """
  Render a never-empty failure description for a failed routine tick.

  A routine whose subprocess merely exits non-zero carries its diagnosis in the captured
  output, not in an `error` field — reading `error` alone leaves the incident blank for
  exactly the class of failure that needs reading (a plugin CLI rejecting its arguments).

  Args:
    result: Tick-result record produced by `dispatch_routine`.

  Returns:
    The error text when present, else the captured stderr, else the captured stdout, else
    a description of the exit code.
  """

  # waiver: small internal subkeys, not reusable domain keys
  for key in (TickResultKey.ERROR, "stderr_tail", "stdout_tail"):
    text = str(result.get(key) or "").strip()

    # the first populated channel wins — stderr before stdout, both after an explicit error
    if text:
      return text
  return f"exit {result.get(TickResultKey.EXIT, 0)}"


def _classify_routine_error(err: str) -> str:
  """
  Map a failed routine tick's error text to a closed-set cause string.

  Any error text from a plugin CLI tagged with `compute_inputs_failed` or `config_violation`
  maps to `config_violation` so the daemon can escalate to the class-1 halt path.

  Args:
    err: Failure description text produced for a failed routine tick, as returned by
      `_routine_error_detail`.

  Returns:
    One of `routine_config_invalid`, `config_violation`, `external_dir_broken`, `timeout`,
    `git_pre_failed`, `git_post_failed`, or `error`.
  """
  e = err.lower()

  # a registry entry that fails its own schema is permanently broken, not a transient tick
  # failure — it is worth its own axis on the error counter
  if HaltReason.ROUTINE_CONFIG_INVALID in e:
    return HaltReason.ROUTINE_CONFIG_INVALID

  # a settings-invariant violation escalates to the class-1 halt path
  # waiver: daemon error/trigger token, not an internal key
  if "config_violation" in e or "compute_inputs_failed" in e:
    # waiver: daemon error/trigger token, not an internal key
    return "config_violation"

  # a broken declared external dir is its own cause — the fix is a symlink, not a retry
  # waiver: daemon error/trigger token, not an internal key
  if "external_dir_broken" in e:
    # waiver: daemon error/trigger token, not an internal key
    return "external_dir_broken"

  # timeout is the most specific signal
  # waiver: daemon error/trigger token, not an internal key
  if "timeout" in e:
    # waiver: daemon error/trigger token, not an internal key
    return "timeout"
  # waiver: daemon error/trigger token, not an internal key
  if "git_pre" in e:
    # waiver: daemon error/trigger token, not an internal key
    return "git_pre_failed"
  # waiver: daemon error/trigger token, not an internal key
  if "git_post" in e:
    # waiver: daemon error/trigger token, not an internal key
    return "git_post_failed"
  # waiver: daemon error/trigger token, not an internal key
  return "error"


def list_runnable_routines(repo_root: Path, registry: dict) -> dict:
  """
  List the routines that are left out neither over their provider nor over their command.

  An entry broken in any other way stays in the list.

  Args:
    repo_root: Repository root whose providers the entries are checked against.
    registry: Routine entries keyed by routine name.

  Returns:
    The entries of `registry` that neither a provider problem nor a refused command leaves out.

  Raises:
    ValueError: If a settings file read for the check is not valid JSON or not a JSON object.
    OSError: If a settings file read for the check exists and cannot be read.
  """
  runnable = {}
  gate = RoutineCommandGate(repo = repo_root)
  for name, cfg in registry.items():
    # an entry broken in any other way halts the daemon where it is scheduled, so it is not hidden here
    try:
      validate_routine_entry(name, cfg, repo = repo_root)
    except RoutineProviderError:
      continue
    except RoutineConfigError:
      runnable[name] = cfg
      continue

    # a command nobody may run from the shared settings never comes due
    if gate.find_refusal(name, cfg) is None:
      runnable[name] = cfg
  return runnable


def _filter_valid_routines(repo_root: Path, state: dict, registry: dict) -> dict:
  """
  Keep only the registry entries whose config conforms to their type schema, and halt on the rest.

  Validation used to run only at write time (`lazy-routine.register`, `dispatch-job`), so an entry
  written by hand, seeded by an install skill, or left behind by a schema change was first read by
  the scheduler itself — where a missing required field surfaces as an unhandled exception that ends
  the whole iteration, taking every healthy routine of the repository with it.

  A broken entry never self-heals: it stays broken until the operator edits the settings, so the
  daemon halts rather than skipping it quietly every tick. Routines flagged `ignore_halt` still run
  under the halt, which is what lets the autonomous doctor triage.

  A routine whose provider cannot be used, or whose command may not run, is the exception: it is left out with one
  incident and the daemon is not halted.

  Notes:
    - Each rejected entry opens an incident on its own `routine:<name>` axis and appends a routine
      result to the daemon journal, which is also what carries its metric label; the halt block and
      the halt metric are written once, keeping the first rejected entry's attribution.
    - A routine left out for its provider opens only its incident, once for as long as it stays open.
    - A routine left out for its command holds one incident, closed by the first pass that no longer refuses it.
    - Recording the halt mutates both the passed state mapping and the persisted `state.json`.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    state: In-memory copy of the daemon's persisted state, mutated in place when a halt is recorded.
    registry: Routine registry as loaded from `lazy.settings.json[routines]`, keyed by routine name.

  Returns:
    The subset of `registry` that passed validation and may run; the same mapping when every entry does.
  """
  # the surviving entries the caller schedules against, and why each refused command does not run
  valid = {}
  gate = RoutineCommandGate(repo = repo_root)
  refused: dict[str, str] = {}

  # every entry is judged on its own — one malformed neighbour never disqualifies the rest
  for name, cfg in registry.items():
    try:
      validate_routine_entry(name, cfg, repo = repo_root)

      # a command the shared settings may not name leaves out that routine alone
      if (refusal := gate.find_refusal(name, cfg)) is None:
        valid[name] = cfg
      else:
        refused[name] = refusal

    # a provider the routine cannot use leaves out that routine alone
    except RoutineProviderError as error:

      # Decision: this routine is skipped, not the daemon halted — the providers live in an untracked file of each
      # machine, so a routine pulled ahead of it would otherwise stop everybody's work

      # one incident stands until the routine runs again, however many passes meet the entry
      if f"routine:{name}" not in _open_incident_keys(repo_root):
        _record_routine_config_invalid(repo_root, name, str(error)[:200])
    except RoutineConfigError as error:
      # the schema message names the offending field, and is what the operator ultimately reads
      message = str(error)[:200]

      # the per-routine incident is what `/error-list` and the doctor read; the halt below is one
      # repo-wide event and cannot carry attribution for a second broken entry
      _record_routine_config_invalid(repo_root, name, message)

      # logs the tick result under this routine's name, which is also what carries the metric label —
      # every broken entry increments the error counter, only the first writes the halt block
      _halt_daemon(repo_root, state, HaltReason.ROUTINE_CONFIG_INVALID, name, message)

  # each refusal stands as one incident, closed on the first pass that no longer refuses the routine
  _report_refused_commands(repo_root, refused)

  # the caller schedules against the survivors alone
  return valid


def _report_refused_commands(repo_root: Path, refused: dict[str, str]) -> None:
  """
  Bring the incidents of refused routine commands in line with what this pass refused.

  A refusal that is new or worded differently opens its routine's incident. The incident of a routine that is refused
  no more is closed, one escalated to the operator included.

  Args:
    repo_root: Repository root.
    refused: Refusal text of every refused routine of the whole registry, keyed by routine name.
  """

  # opt: the journal is read when the refusals of this process change, and once at its first pass; a refusal another
  # process recorded or closed meanwhile is met again at the next change
  if _REFUSED_ROUTINES.get(repo_root) == refused:
    return

  # the refusals the journal still holds; the newest report of an incident tells what it stands for, so a triage of
  # it hides nothing
  standing = {
    str(row[IncidentKey.INCIDENT]): str(row[IncidentKey.REPORTED_DETAIL])
    for row in _read_waiting_incidents(repo_root) if row[IncidentKey.REPORTED_CAUSE] == _CAUSE_COMMAND_REFUSED
  }

  # a refusal already standing with the same text is not reported again; the journal keeps the end of a long text
  for name, refusal in refused.items():
    recorded = standing.pop(f"{_ROUTINE_INCIDENT_PREFIX}{name}", None)
    if recorded and refusal.endswith(recorded):
      continue
    error_ledger.record(repo_root, {
      IncidentKey.INCIDENT: f"{_ROUTINE_INCIDENT_PREFIX}{name}", IncidentKey.PHASE: IncidentPhase.OPENED,
      IncidentKey.KIND: IncidentKind.ROUTINE_ERROR, IncidentKey.SEVERITY: IncidentSeverity.ERROR,
      IncidentKey.CAUSE: _CAUSE_COMMAND_REFUSED, IncidentKey.ACTOR: IncidentActor.DAEMON,
      IncidentKey.ROUTINE: name, IncidentKey.DETAIL: refusal,
    })

  # what is left stands for a routine that is refused no more, whoever was asked to look at it
  for key in standing:
    error_ledger.resolve_if_open(
      repo_root, key, resolution = IncidentResolution.AUTO_RECOVERED, needs_operator = True,
      kind = IncidentKind.ROUTINE_ERROR, actor = IncidentActor.DAEMON, routine = key[len(_ROUTINE_INCIDENT_PREFIX):],
    )
  _REFUSED_ROUTINES[repo_root] = dict(refused)


# waiver: event dicts carry mixed-type values; Any is banned; bare dict is the lesser evil
def _read_waiting_incidents(repo_root: Path) -> list[dict]:  # type: ignore[type-arg]
  """
  Read the incidents that are not settled yet: the open ones and those waiting for the operator.

  Args:
    repo_root: Repository root.

  Returns:
    The open incidents, then the ones that need the operator.
  """

  return [
    *error_ledger.read_incidents(repo_root, state = IncidentState.OPEN),
    *error_ledger.read_incidents(repo_root, state = IncidentState.NEEDS_OPERATOR),
  ]


def _record_routine_config_invalid(repo_root: Path, name: str, message: str) -> None:
  """
  Open the incident of a routine whose registry entry cannot be used.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    name: Name of the broken routine.
    message: What makes the entry unusable, naming the offending field or expression.
  """
  detail = f"{HaltReason.ROUTINE_CONFIG_INVALID}: {message}"
  error_ledger.record(repo_root, {
    IncidentKey.INCIDENT: f"routine:{name}", IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.ROUTINE_ERROR,
    IncidentKey.SEVERITY: IncidentSeverity.ERROR,
    IncidentKey.CAUSE: _classify_routine_error(detail), IncidentKey.ACTOR: IncidentActor.DAEMON,
    IncidentKey.ROUTINE: name, IncidentKey.DETAIL: detail[:200],
  })


def _open_incident_keys(repo_root: Path) -> set[str]:
  """
  Collect the key of every incident currently in the open state.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.

  Returns:
    The open incidents' keys; empty when nothing is open.
  """
  return {
    str(row.get(IncidentKey.INCIDENT))
    for row in error_ledger.read_incidents(repo_root, state = IncidentState.OPEN)
    if row.get(IncidentKey.INCIDENT)
  }


def _resolve_routine_incident(repo_root: Path, name: str, open_keys: set[str] | None = None) -> None:
  """
  Close the open incident of one routine after a successful tick.

  A routine incident is opened from a failed tick but has no closing event of its own, so a
  transient failure — a source that came back, a remote that recovered — otherwise stays open
  forever. An incident escalated to `needs_operator` is left untouched: once a human is in the
  loop, closing it is their call.

  Notes:
    - Deciding whether anything is open costs one pass over the whole incident journal, whose
      length grows with the retention window rather than with the number of open incidents.
      A caller closing several routines in one pass reads the open set once and passes it in;
      without it this reads the journal itself.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    name: Routine name whose incident axis is closed.
    open_keys: Pre-read set of open incident keys; read from the ledger when omitted.
  """
  key = f"routine:{name}"
  known = _open_incident_keys(repo_root) if open_keys is None else open_keys

  # guard: nothing open on this axis — a resolved event would invent an incident
  if key not in known:
    return
  error_ledger.resolve(
    # waiver: daemon error/trigger token, not an internal key
    repo_root, key, resolution = "auto_recovered",
    kind = IncidentKind.ROUTINE_ERROR, actor = IncidentActor.DAEMON,
    routine = name,
  )


def _maybe_prune_errors(repo_root: Path) -> None:
  """
  Close the job incidents whose job is already settled and prune the error journal by the retention window.

  Reads `daemon.errors.retention_days` (default 30) and prunes the journal by that window: an incident is
  dropped only when it is closed and its last event is older than the window, and an open or
  needs-operator incident is never pruned by age.

  Args:
    repo_root: Repository root the daemon is driving.
  """
  daemon = load_section(repo_root / SettingsFile.REL, SettingsKey.DAEMON)
  # waiver: inline numeric/default literal, not a domain constant
  retention = int(daemon.get(DaemonKey.ERRORS, {}).get(DaemonKey.RETENTION_DAYS, 30))

  # a job incident whose job is already settled closes first, then the closed ones past the window go
  runtime_gc.close_settled_job_incidents(repo_root)
  error_ledger.prune(repo_root, retention)


def _advance_last_run(repo_root: Path, name: str) -> None:
  """
  Atomically record one routine's last-run timestamp.

  Re-reads the state file and updates only `last_run[name]`, so an intervening write to
  another key by the routine just run (e.g. a git-watch baseline) is never clobbered.

  Args:
    repo_root: Repository root the daemon is driving.
    name: Routine name whose last-run timestamp to advance.
  """

  # re-read state.json and update only this routine's own key
  runtime_state.update(repo_root, lambda s: s.setdefault(StateKey.LAST_RUN, {}).update({name: time.time()}))


def run_iteration(repo_root: Path, *, push: bool = True, only: str | None = None,
                  force_due: bool = False) -> None:
  """
  Execute one full iteration of the daemon's main loop.

  Loads persisted state and settings, performs pre-iteration git sync, dispatches every due routine
  in priority order, performs post-iteration git push, and runs the loop-detect safety net. Idempotent
  on `state.json`.

  Guarantees:
    - A halt a routine wrote in its own process (the expert pump's dirty-tree and forbidden-commit halts)
      keeps its writer's incident and moves the halt metric exactly once: only a block its writer
      marked pending is counted, the first time the daemon observes it; an unmarked block is never
      counted on observation.
    - A failure of one routine, whether its run or the bookkeeping that follows it (the journal line and
      metrics, the count of a pending halt, the closing of its incident on a clean tick, the advance of its
      `last_run` stamp), never keeps the routines after it from running in the same pass; only a halt the pass
      itself records ends the pass early. A bookkeeping failure is recorded as a `daemon_error` incident with
      cause `internal_exception`, and a `last_run` stamp that cannot be written leaves that routine due again
      on the next pass.
    - A failure of the hourly cleanup never stops the pass, and the cleanup's last-run stamp advances whether it
      succeeded or not. A failure of the worktree sweep is recorded as a `worktree_task_error` incident with
      cause `sweep_failed`; any other cleanup failure is recorded as a `daemon_error` incident with cause
      `cleanup_failed`.
    - The hourly cleanup closes, as `auto_recovered`, the `worktree:sweep/<repo>` incident after a sweep that came
      through and the `cleanup_failed` incident after a cleanup that came through. It also closes, as
      `unregistered`, every waiting `routine:<name>` incident whose routine is no longer in the registry, an
      operator-escalated one included; a routine still registered, even with a broken entry, keeps its incident.
    - When unpublished commits conflict with origin, all of them are discarded, whoever authored them, unless
      origin's tip or one of them tracks a file rights are read from; then none is discarded. Before a discard
      the day's runtime journal gets a record with the hash of the discarded tip, every discarded commit
      with its author and subject, and the `git branch` command that restores them; when the record cannot be
      written, nothing is discarded and the daemon halts.
    - A commit that tracks a file rights are read from is neither taken from origin nor pushed to it: the daemon
      NEVER moves the checkout onto it, the untracked local file keeps its bytes, the routines still run and nothing
      halts.
    - Such a refusal stands as one `daemon_error` incident with cause `rights_file_in_commit`, naming the commit and
      the path; repeated passes add nothing, and a pass whose sync meets no such commit closes it.

  Notes:
    - A `routine_error` incident's `detail` keeps the end of the routine's failure text.
    - Before the routines are dispatched, every subscription provider the checkout declares is asked for its usage;
      an unanswered question opens an incident and never stops the pass.
    - When the daemon is halted, the halt is auto-cleared at the start of the iteration in either of
      two cases: an `uncommitted_changes` halt once the tree has become clean, or a `rate_limit` halt
      once `now >= resets_at`. A block whose `resets_at` is missing counts as already expired, and so
      does one whose `resets_at` is not a number or names no representable calendar date; the latter
      is first reported with one stderr line naming the state file. Either case also resolves the
      halt's ledger incident.
    - The pre-iteration git sync is itself skipped while halted on `uncommitted_changes` — its
      base-branch checkout would otherwise silently move a `workspace: branch` job's checkout
      (and any WIP left on it) back to base before the operator ever triages the halt.
    - Commits an earlier pass left unpublished are replayed onto origin's new tip at the start of a pass that
      publishes; a conflict discards them. When a halt stands at that moment, on a manual tick, over an
      uncommitted change to a tracked file, or while a forbidden commit may be among them, they stay as they are
      and the pass publishes nothing. A pass that skips the sync over an `uncommitted_changes` halt, or that finds
      no divergence at its start, still runs its closing publish.
    - Routines flagged `ignore_halt: true` (typically the autonomous doctor) run even while the
      system is stuck so they can triage and fix the halt condition — including, per the point
      above, while the pre-iteration git sync is being skipped.
    - When a routine leaves the tree dirty in a non-stuck system, the daemon records a halt and
      stops dispatching for the remainder of the iteration.
    - A routine whose run moved `HEAD` is published immediately with the same post-iteration git
      step, so that a later routine's push conflict discards only that later routine's own commits
      rather than an earlier routine's already-committed work. The end-of-iteration push at the
      close of the whole iteration still runs afterward — it covers commits that land between
      routines, such as an asynchronous job the pump kicked off.
    - While forbidden-commit records stand in the runtime state, including one a routine raised in its own
      process during this pass, the pass publishes nothing: neither the per-routine publish nor the tail publish.
    - Before the per-routine publish of a run that moved `HEAD`, and always before the tail publish, the claimed jobs
      barred from committing whose claimant is gone are judged, so a commit a killed pump's job left behind is found
      and halts the daemon before anything publishes.
    - A publish is also held while the spawn of such a judged job may still be running, as it may still commit.
    - At the start of an iteration with no standing halt, remaining forbidden-commit records raise the
      `forbidden_commit` halt again.
    - A routine whose command may not run is left out without a halt and holds a `routine_error` incident with cause
      `routine_command_refused`.
    - A commit that tracks a file rights are read from, met by the sync or a publish, halts nothing: it opens one
      `daemon_error` incident with cause `rights_file_in_commit` and is not published, and the routines still run.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    push: Whether the post-iteration git push runs; the manual tick passes False, DEFERRING the
      push — the commits stay on the branch and the next pushing iteration (the daemon's, or a
      later tick with the default) publishes them.
    only: Restrict the registry to this one routine for the iteration, or None for all.
    force_due: Treat the `only` routine as due regardless of its interval — the operator named it
      explicitly, so its schedule does not apply to this run.
  """
  # guard: the operator's local pause semaphore is present — the whole iteration is skipped:
  # no git sync, no routine dispatch, no state mutation. The gauge tracks the semaphore so
  # dashboards read "paused" rather than a silent gap; the loop announces the transition.
  if (repo_root / RuntimeFile.PAUSE).exists():
    metrics.set_paused_gauge(True)

    # a pause stops the work, not the watching — the queue and the journals keep changing on
    # disk (a cancelled job, a hand-edited sidecar, another session's dispatch), so the gauges
    # derived from them are republished even though nothing is dispatched
    _refresh_disk_gauges(repo_root)
    return
  metrics.set_paused_gauge(False)

  # a halt whose writer had no metrics (a manual tick, the pump) left its count pending; it is counted on
  # first sight, before the auto-clear below can lift it, so a halt whose condition already lifted is counted too
  _count_pending_halt(repo_root)

  # not paused — load the persisted state and settle any self-lifting halt before dispatching
  state = runtime_state.load(repo_root)
  halt = state.get(StateKey.DAEMON_HALTED)
  if halt:
    # Auto-clear the two self-lifting halt reasons. A dirty-tree halt lifts once the tree is
    # clean; a rate-limit halt lifts once its window reopens — and a block missing `resets_at`
    # is treated as already expired, since nothing could ever lift it otherwise. Network-shaped
    # git halts (git_remote_unavailable, and git_local_failed raised by a sync step) are cleared
    # by the hourly doctor tick's remote probe instead; git_pull_diverged / git_push_failed /
    # routine_config_invalid require human investigation and stay until /lazy-runtime.recover.
    reason = halt.get(HaltKey.REASON)
    dirty_cleared = reason == HaltReason.UNCOMMITTED_CHANGES and check_working_tree(repo_root) is None
    resets = halt.get(HaltKey.RESETS_AT)
    resets_usable = isinstance(resets, (int, float)) and is_date(resets)

    # an old or corrupted reset that names no date is reported and then treated like a missing one
    if reason == HaltReason.RATE_LIMIT and resets is not None and not resets_usable:
      sys.stderr.write(
        f"runtime daemon: ignoring the rate-limit halt reset in {repo_root / runtime_state.STATE_REL}: "
        "reset time is not a number naming a date\n"
      )
    window_open = reason == HaltReason.RATE_LIMIT and (not resets_usable or time.time() >= float(resets))
    if dirty_cleared or window_open:
      halt = None
      state = runtime_state.update(repo_root, lambda s: s.pop(StateKey.DAEMON_HALTED, None))
      _log_routine_result(repo_root, {
        TickResultKey.NAME: "_auto_recover", TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: 0.0,
        "message": (
          "dirty-tree halt auto-cleared — tree now clean" if dirty_cleared
          else "rate-limit halt auto-cleared — window reopened"
        ),
      })

      # the cleared halt's ledger incident closes with it, so `/error-list` stops reporting a halt
      # the state no longer carries
      error_ledger.resolve(
        # waiver: daemon error/trigger token, not an internal key
        repo_root, f"halt:{repo_root.name}", resolution = "auto_recovered",
        kind = IncidentKind.DAEMON_HALT, actor = IncidentActor.DAEMON,
      )

    # do not early-return on halt — routines with `ignore_halt: true` (typically the autonomous
    # doctor) still need to run so they can triage and fix whatever caused the halt; `due_routines`
    # filters out non-ignore_halt routines based on the `system_stuck` flag

  # a forbidden commit outlives whatever stop came after it: once no halt stands, its halt is raised again
  # waiver: daemon error/trigger token, not an internal key
  if halt is None and commit_guard.reraise(repo_root, triggered_by = "_commit_guard", on_halt = record_halt):
    state = runtime_state.load(repo_root)
    halt = state.get(StateKey.DAEMON_HALTED)

  # reconcile the in-memory halt gauge with the on-disk block on every iteration: the gauge is a
  # set-only signal on the halt path, so a cleared halt (auto-recover above, external recover, or a
  # halt cleared before this reconcile shipped) otherwise stays pinned in Grafana until a restart.
  _reconcile_halt_metric(state)

  # the registry and its last-run ledger drive every dispatch decision taken below
  settings_path = repo_root / SettingsFile.REL
  daemon = load_section(settings_path, SettingsKey.DAEMON)
  registry = load_section(settings_path, SettingsKey.ROUTINES)
  registry.pop(SettingsKey.VERSION, None)

  # every registered routine, a broken entry included, keeps its incidents; the hourly cleanup closes the rest
  entries = dict(registry)
  registered = set(entries)

  # a malformed entry is filtered out before any scheduling decision reads it, and halts the daemon;
  # re-read the halt from the mutated state so this iteration's stuck-system filter sees it
  registry = _filter_valid_routines(repo_root, state, registry)
  halt = state.get(StateKey.DAEMON_HALTED, halt)

  # the spent percent of every asked subscription is brought up to date before anything is judged by it
  provider_usage.refresh(repo_root)

  # the manual tick's named-routine mode: the iteration sees only the routine the operator named
  if only is not None:
    registry = { only: registry[only] } if only in registry else {}

  # The per-routine schedule ledger every dispatch decision below is taken against. Always a
  # detached copy, never an alias into `state` — readers below are read-only and advancement
  # goes through `_advance_last_run`, so an alias would only invite a future write that works
  # in daemon mode and silently no-ops on the forced-manual-tick path.
  last_run = dict(state.get(StateKey.LAST_RUN, {}))

  # an explicitly named routine runs regardless of its interval — only this in-memory view is
  # touched; the persisted ledger advances normally when the dispatch lands
  if only is not None and force_due:
    last_run.pop(only, None)

  # hourly cleanup — throttled via state so the floor on filesystem churn is independent of the
  # loop's polling interval
  last_cleanup = state.get(StateKey.LAST_CLEANUP_AT, 0)
  if time.time() - last_cleanup >= _CLEANUP_INTERVAL_SEC:

    # Contract:
    # A failure of the hourly cleanup never stops the routines of the pass, and the cleanup is not
    # retried on every pass: its last-run stamp advances whether it succeeded or not. A failure of
    # the worktree sweep is recorded as a `worktree_task_error` incident with cause `sweep_failed`;
    # any other cleanup failure is recorded as a `daemon_error` incident with cause `cleanup_failed`.

    # the housekeeping is best-effort — a bad retention setting or an unreadable log must not
    # cost the repository its routines, so whatever it raises is recorded and the pass goes on
    try:
      # waiver: inline numeric/default literal, not a domain constant
      _cleanup_runtime_logs(repo_root, daemon.get(DaemonKey.CLEANUP_RUNTIME_LOG_AFTER, "30d"))

      # prune git worktree bookkeeping + remove crashed-job orphan dirs on the same hourly cadence;
      # the manager is built only here — the sweep is its sole reader in the loop
      mgr = _build_worktree_manager(repo_root, daemon.get(DaemonKey.GIT))
      if mgr is not None:
        try:
          mgr.sweep()
        # an orphan-sweep failure lands in the ledger and never crashes the iteration
        except Exception as e:
          error_ledger.record(repo_root, {
            IncidentKey.INCIDENT: f"{_SWEEP_INCIDENT_PREFIX}{repo_root.name}",
            IncidentKey.PHASE: IncidentPhase.OPENED,
            IncidentKey.KIND: IncidentKind.WORKTREE_TASK_ERROR,
            IncidentKey.SEVERITY: IncidentSeverity.ERROR,
            IncidentKey.CAUSE: "sweep_failed",
            IncidentKey.ACTOR: IncidentActor.DAEMON,
            IncidentKey.DETAIL: str(e)[:200],
          })
        # a sweep that came through closes the incident an earlier failed sweep opened
        else:
          error_ledger.resolve_if_open(
            repo_root, f"{_SWEEP_INCIDENT_PREFIX}{repo_root.name}", resolution = IncidentResolution.AUTO_RECOVERED,
            kind = IncidentKind.WORKTREE_TASK_ERROR, actor = IncidentActor.DAEMON,
          )

      # a routine that left the registry never ticks again, so its incidents are closed here
      _close_unregistered_routines(repo_root, registered)

      # so do the incidents of everything else that is gone: an expert, a queue folder, the checkout's old name
      incident_closers.close_gone_subjects(
        repo_root, registered, load_section(repo_root / SettingsFile.REL, SettingsKey.EXPERTS),
      )

      # an incident of the daemon another process recorded is seen once the open set is read anew
      _OPEN_DAEMON_CAUSES.pop(repo_root, None)

      # its scheduling state goes too, but not while a halt stands: the settings may be the thing being repaired
      if halt is None:
        routine_state_cleanup.drop_unregistered(repo_root, entries)
      _maybe_prune_errors(repo_root)
    # waiver: the cleanup's own boundary catches every failure type on purpose — it reads operator
    # settings and old files, and none of their faults is a reason to skip the routines
    except Exception as e:  # pylint: disable=broad-exception-caught
      _record_daemon_error(repo_root, _CAUSE_CLEANUP_FAILED, e)
    # a cleanup that came through closes the incident an earlier failed one opened
    else:
      _settle_daemon_cause(repo_root, _CAUSE_CLEANUP_FAILED)
    runtime_state.update(repo_root, lambda s: s.__setitem__(StateKey.LAST_CLEANUP_AT, time.time()))

  # the pre-iteration git step brings the tree current before any routine runs — skipped
  # entirely while halted on uncommitted_changes: the tree holds untriaged dirt, and
  # `_git_pre`'s checkout-and-pull would move or merge over it before the operator has seen
  # what is there. Every OTHER halt reason still runs `_git_pre` normally — the tree is
  # presumed clean for them. (Isolated jobs never touch this checkout since the worktree
  # conversion, so a job branch being checked out here is no longer a case that exists.)

  # Contract:
  # When unpublished commits conflict with origin, all of them are discarded, whoever authored them, unless origin's
  # tip or one of them tracks a file rights are read from: then NONE is discarded. Before a discard the day's runtime
  # journal gets a record with the hash of the discarded tip, every discarded commit with its author and subject, and
  # the `git branch` command that restores them; when the record cannot be written, nothing is discarded and the
  # daemon halts.

  # Contract:
  # A commit that tracks a file rights are read from is neither taken from origin nor pushed to it: the daemon NEVER
  # moves the checkout onto it, the untracked local file keeps its bytes, the routines still run and nothing halts.

  # Contract:
  # Such a refusal stands as one `daemon_error` incident with cause `rights_file_in_commit`, naming the commit and
  # the path; repeated passes add nothing, and a pass whose sync meets no such commit closes it.

  # a pass publishes unless its caller defers the push or its unpublished commits have to stay where they are
  publishing = push
  if not (halt and halt.get(HaltKey.REASON) == HaltReason.UNCOMMITTED_CHANGES):
    try:
      # commits an earlier pass left unpublished move onto origin's new tip; while they may not be moved the pass
      # works on them as they stand and publishes nothing, so no conflict can discard them
      if _git_pre(repo_root, daemon.get(DaemonKey.GIT)) and not _replay_unpublished(
        repo_root, daemon[DaemonKey.GIT], allowed = push and halt is None,
      ):
        publishing = False
        halt = _adopt_raised_halt(repo_root, state)
      _settle_daemon_cause(repo_root, _CAUSE_RIGHTS_FILE)
    # the checkout stays where it is and the pass works on it, because the operator's own files are at stake
    except RightsFileCommitError as e:
      _report_rights_commit(repo_root, e)
      publishing = False
    except GitPullDivergedError as e:
      # waiver: daemon error/trigger token, not an internal key
      _halt_daemon(repo_root, state, HaltReason.GIT_PULL_DIVERGED, "_git_pre", str(e))
      return
    except GitRebaseNotStartedError as e:
      # waiver: daemon error/trigger token, not an internal key
      _halt_daemon(repo_root, state, HaltReason.GIT_REBASE_NOT_STARTED, "_git_pre", str(e))
      return
    except Exception as e:
      _log_routine_result(repo_root, {
        TickResultKey.NAME: "_git_pre", TickResultKey.EXIT: -1, TickResultKey.DURATION_SEC: 0.0,
        TickResultKey.ERROR: f"git_pre failed: {e}",
      })
      # waiver: daemon error/trigger token, not an internal key
      _halt_daemon(repo_root, state, _git_halt_reason(e), "_git_pre", str(e))
      return

  # Domain(runtime.git-safety):
  # # Clean working tree required around every tick
  # The working copy is always in one of three states: known clean, known to hold uncommitted
  # changes, or unknown — the version-control tool could not report on it, because it is missing
  # or failed, although the folder is a working copy. An untracked file counts as an uncommitted
  # change whatever the repository's own display settings say, and an untracked folder counts as
  # one change. A folder that is not a working copy at all has nothing to protect and counts as
  # clean. A folder is inside a working copy when the version-control tool's own search upward
  # from it would find one; by default that search does not cross onto another storage device unless the
  # environment tells the tool to, and it does not look into directories the environment marks as a ceiling,
  # so a folder the search cannot reach counts as not a working copy. An unknown copy is never taken for a
  # clean one: work that needs a clean copy does not start on it, and a standing halt over uncommitted
  # changes is lifted only once the copy is known clean.
  # The autonomous runtime never runs routines on a repository whose working tree is not known
  # clean at the start of a cycle of work — dirt could belong to an operator mid-edit or another
  # process in flight, and reading or committing over it would silently discard someone else's
  # work, while a copy nobody could read gives no proof that it is safe. A tree not known clean
  # when a cycle begins simply defers every routine that has not deliberately opted into running
  # through trouble, except the queue-driving pump, which still runs because the recovery routines'
  # work is dispatched as queued jobs; the pump in turn serves only jobs marked as triage of the
  # stuck condition. No halt is recorded, so the cycle resumes cleanly the moment the tree is known clean again.
  # The wait is still not silent: queued jobs held back this way are reported to the operator. A tree left dirty by
  # a routine that started with a clean one is judged differently: that dirt is the routine's own unfinished
  # output, and the runtime halts immediately rather than letting later work build on a half-committed, unreviewed
  # state — unless the routine is itself one of the few trusted to triage trouble. A copy that turns unknown after
  # such a routine ran is treated exactly like leftover changes, since nothing proves the routine left it clean.
  # Only the routines wait: the runtime's own git synchronization at the start of a cycle — repairing the index,
  # switching to the base branch, fetching and fast-forwarding — runs before the tree is looked at and does not
  # depend on it, except while the runtime is already halted over uncommitted changes. One step of it does look:
  # the runtime's own unpublished commits are replayed onto the remote's tip only while no tracked file carries an
  # uncommitted change, and otherwise wait for a later cycle.

  # pre-iteration tree check — daemon does NOT run routines while the working tree has uncommitted
  # changes; the operator may be mid-edit, or another process (a manual git op, a hand-run consumer
  # CLI) may be in flight. Either way, routines like `lazy-review.scan` would read the dirty file,
  # generate output from the WIP state, and commit over the operator's work. Skip silently — no
  # halt, no log spam — so the daemon resumes cleanly the next iteration after the tree settles.
  # EXCEPTION: routines with `ignore_halt: true` (the autonomous doctor) are explicitly designed to
  # triage stuck state and run anyway.
  pre_dirty = check_working_tree(repo_root) is not None
  system_stuck = pre_dirty or (halt is not None)

  # surface the silent skip: without this gauge a dirty-tree pause is invisible on the dashboard
  if metrics.is_enabled():
    metrics.set_dirty_tree_gauge(pre_dirty)

  # select the routines whose interval has elapsed, with the stuck-system filter applied
  now = time.time()
  halted_this_iter = False
  due = due_routines(now, registry, last_run, repo_root = repo_root, system_stuck = system_stuck)

  # one incident-journal pass per iteration instead of one per clean tick: the pass is O(journal
  # length), so reading it per tick would scale every routine's cost with the retention window
  open_incidents = _open_incident_keys(repo_root) if due else set()
  for name, routine_cfg in due:
    head_before = _read_head_sha(repo_root)
    try:
      result = dispatch_routine(repo_root, name, routine_cfg)
    # waiver: any exception a routine lets escape is that routine's failure — the loop must
    # outlive every kind of it, so the catch is deliberately broad
    except Exception as e:  # pylint: disable=broad-exception-caught
      # an exception escaping one routine's dispatch is that routine's failed tick, not the
      # iteration's: letting it propagate would end the iteration here, starving every routine
      # scheduled after it (the expert pump included) with nothing in their own journal to say so
      result = {
        TickResultKey.NAME: name, TickResultKey.EXIT: -1, TickResultKey.DURATION_SEC: 0.0,
        # waiver: daemon error/trigger token, not an internal key
        TickResultKey.ERROR: f"dispatch_exception: {type(e).__name__}: {e}",
      }

    # Contract:
    # A failure of one routine, whether its run or the bookkeeping that follows it — the journal line
    # and metrics, the count of a pending halt, the closing of its incident on a clean tick, and the
    # advance of its `last_run` stamp — never keeps the routines after it from running in the same
    # pass; only a halt the pass itself records ends the pass early. A bookkeeping failure is
    # recorded as a `daemon_error` incident with cause `internal_exception`, and a `last_run` stamp
    # that cannot be written leaves that routine due again on the next pass.

    # the journal line and the metrics are bookkeeping — a failure to write them is reported and
    # never keeps this routine's `last_run` from advancing or the routines after it from running
    try:
      _log_routine_result(repo_root, result)
    # waiver: bookkeeping reaches the journal, the metrics and the disk gauges; whatever any of
    # them raises must not end the iteration
    except Exception as e:  # pylint: disable=broad-exception-caught
      _record_daemon_error(repo_root, _CAUSE_INTERNAL_EXCEPTION, e)

    # Contract:
    # A halt a routine wrote in its own process keeps its writer's incident and moves the halt
    # metric exactly once — the dashboards' halt count must not miss a pump halt nor double it.
    # Only a block its writer marked pending is counted here; an unmarked block was either counted
    # by its writer or predates the mark, and is never counted on observation.

    # a routine running in its own process (the expert pump) may have raised a halt it could not
    # count — its dirty-tree and rate-limit halts alike; it marked the count pending, and the daemon
    # takes it the moment it sees the mark. Like the journal line above, this is bookkeeping: a
    # failure to do it is recorded and never keeps the routines after this one from running
    try:
      _count_pending_halt(repo_root)
    # waiver: the count reads and rewrites the runtime state; whatever that raises must not end the pass
    except Exception as e:  # pylint: disable=broad-exception-caught
      _record_daemon_error(repo_root, _CAUSE_INTERNAL_EXCEPTION, e)

    # a failed routine tick (any type) lands in the error ledger
    if result.get(TickResultKey.EXIT, 0) != 0 or result.get(TickResultKey.ERROR):
      detail = _routine_error_detail(result)
      cause = _classify_routine_error(detail)
      error_ledger.record(repo_root, {
        IncidentKey.INCIDENT: f"routine:{name}", IncidentKey.PHASE: IncidentPhase.OPENED,
        IncidentKey.KIND: IncidentKind.ROUTINE_ERROR,
        IncidentKey.SEVERITY: IncidentSeverity.ERROR,
        IncidentKey.CAUSE: cause, IncidentKey.ACTOR: IncidentActor.DAEMON,
        # the end of the text is kept: a traceback names its cause on its last line
        IncidentKey.ROUTINE: name, IncidentKey.DETAIL: detail[-_ROUTINE_DETAIL_CHARS:],
      })

      # a settings-invariant violation (e.g. `compute_inputs_failed` from a plugin CLI)
      # escalates to a class-1 halt so the operator hits the same `/lazy-runtime.recover` path that
      # handles git divergence / push failure. The routine_error already landed above for visibility.
      # waiver: daemon error/trigger token, not an internal key
      if cause == "config_violation":
        # waiver: daemon error/trigger token, not an internal key
        _halt_daemon(repo_root, state, "config_violation", name, detail[-_ROUTINE_DETAIL_CHARS:])
        halted_this_iter = True
        break
    else:
      # a clean tick closes whatever the previous failed tick opened on this routine's axis; an
      # incident that cannot be closed now is closed by the routine's next clean tick
      try:
        _resolve_routine_incident(repo_root, name, open_incidents)
      # waiver: closing the incident writes the ledger and the state; whatever that raises must not end the pass
      except Exception as e:  # pylint: disable=broad-exception-caught
        _record_daemon_error(repo_root, _CAUSE_INTERNAL_EXCEPTION, e)

    # a `last_run` that cannot be written leaves this routine due again next pass, and never
    # keeps the routines after it from running in this one
    try:
      _advance_last_run(repo_root, name)
    # waiver: the stamp rewrites the runtime state; whatever that raises must not end the pass
    except Exception as e:  # pylint: disable=broad-exception-caught
      _record_daemon_error(repo_root, _CAUSE_INTERNAL_EXCEPTION, e)

    # tree was clean at iteration start; any dirt now is the routine's own output that didn't make
    # it into a commit — that's a contract violation and the daemon halts so the operator can
    # investigate. EXCEPTION: routines with `ignore_halt: true` (doctor) are explicitly designed
    # to handle stuck state — they may intentionally leave dirt (e.g. writing diagnosis.json for
    # human triage). Don't halt on their post-state, and don't re-halt if we're ALREADY in the
    # system-stuck branch (the halt block they're recovering from already exists).
    # the clean-tree contract binds only a routine that is neither recovering nor halt-exempt
    if not (system_stuck or routine_cfg.get(RoutineKey.IGNORE_HALT, False)):
      post_dirty = check_working_tree(repo_root)
      if post_dirty is not None:
        # do not overwrite an existing halt block — pump may have already written a more specific
        # one with expert + job_id attribution
        if StateKey.DAEMON_HALTED not in state:
          block = {
            HaltKey.HALTED_SINCE: time.time(),
            HaltKey.TRIGGERED_BY: name,
            HaltKey.REASON: HaltReason.UNCOMMITTED_CHANGES,
            HaltKey.DIRTY_PATHS: post_dirty,
            IncidentKey.EXPERT: None,
            IncidentKey.JOB_ID: None,
          }

          # a more-specific halt the pump may have written is kept and stays its writer's incident;
          # only a block this check wrote opens one here
          if _insert_halt(repo_root, state, block):
            record_halt(
              repo_root, reason = HaltReason.UNCOMMITTED_CHANGES, triggered_by = name,
              detail = "; ".join(post_dirty),
            )
        halted_this_iter = True
        break

    # a commit a barred job landed waits for the operator: the halt its routine raised in its own process
    # ends the pass before anything publishes it
    if _is_publish_held(repo_root, head_before, triggered_by = name):
      halted_this_iter = True
      break

    # a routine that committed and left the tree clean is published at once, so a later routine's
    # push conflict discards only its own commits and never this one's; the tail push below still
    # covers commits that land between routines (an asynchronous job of the pump, for one). The
    # publish sits after the dirty-tree check above on purpose: a halted iteration never pushes.
    if publishing and head_before is not None and _read_head_sha(repo_root) != head_before:
      if _publish_tick(repo_root, state, daemon.get(DaemonKey.GIT)):
        halted_this_iter = True
        break

  # a halted iteration leaves the tree alone rather than pushing partial work; a manual tick
  # (push=False) never publishes — commits stay local until the operator says otherwise; nor does a pass
  # that could not move the unpublished commits onto origin's tip, nor any pass while a barred job's commit
  # waits for the operator
  # waiver: daemon error/trigger token, not an internal key
  if not halted_this_iter and publishing and not _is_publish_held(repo_root, None, triggered_by = "_git_post"):
    _publish_tick(repo_root, state, daemon.get(DaemonKey.GIT))

  # loop-detect — bound the cost of a buggy state machine that commits forever as the same bot;
  # post-iteration scan: halt the daemon once one registered bot identity (an expert's or a
  # routine's `git_author`) has landed the same diff, by patch-id, the threshold number of times
  # within the recent window. Volume alone never trips it — only the same content repeating does.
  if StateKey.DAEMON_HALTED not in state:
    _loop_detect_check(repo_root, state, settings_path)


def _is_publish_held(repo_root: Path, head_before: str | None, *, triggered_by: str) -> bool:
  """
  Report whether a found forbidden commit keeps the daemon from publishing local commits.

  When `HEAD` moved since `head_before`, or `head_before` is None, every claimed job whose claimant is gone is
  judged first, so a commit a killed pump's job left behind is found before anything publishes it, and a spawn of
  such a job that may still be running holds the publish, as it may still commit.

  Notes:
    - May record forbidden commits, raise the `forbidden_commit` halt and open its incident.
    - A judgement that raises is recorded as a `daemon_error` incident with cause `internal_exception`, and the
      publish is held.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    head_before: The `HEAD` commit before the work whose commits would be published, or None when unknown.
    triggered_by: Routine or step name a raised halt records as its trigger.

  Returns:
    True while a forbidden-commit record stands, while a judged job's spawn may still be running, or when the
    judgement failed; False otherwise.
  """

  # Domain(runtime.git-safety):
  # # A forbidden commit is never published
  # A commit landed by a job that had no right to commit stays in the local checkout until the operator has
  # judged it. Publishing it would hand it to every other clone, and a publish that meets a conflict discards
  # local commits, so either way the operator would lose the choice of keeping or undoing it. The hold lasts
  # until the operator resumes, whatever other stop came and went meanwhile, and a job whose runner was killed
  # before it could judge the run is judged before any publish. A judgement that could not be made holds the
  # publish too.

  # a moved branch may carry a commit of a job whose runner never got to judge it
  try:
    moved = head_before is None or _read_head_sha(repo_root) != head_before
    running = moved and commit_guard.sweep_orphaned(repo_root, triggered_by = triggered_by, on_halt = record_halt)
    return running or commit_guard.is_held(repo_root)
  # waiver: whatever the judgement raises leaves it unmade, and an unmade judgement must hold the publish
  except Exception as error:  # pylint: disable=broad-exception-caught
    _record_daemon_error(repo_root, _CAUSE_INTERNAL_EXCEPTION, error)
    return True


def _read_head_sha(repo_root: Path) -> str | None:
  """
  Read the repository's current `HEAD` commit sha.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.

  Returns:
    The current `HEAD` commit sha, or `None` when the repository has no `HEAD` yet or the
    underlying git invocation fails.
  """
  try:
    return _run_git_capture(repo_root, [ "rev-parse", "HEAD" ])
  except subprocess.CalledProcessError:
    return None


def _publish_tick(repo_root: Path, state: dict, git_cfg: dict | None) -> bool:
  """
  Run the post-tick git publish step and turn any failure into a daemon halt.

  Notes:
    - A `GitPushFailedError` becomes a `git_push_failed` halt and a `GitRebaseNotStartedError` becomes a
      `git_rebase_not_started` halt; any other exception is classified via `_git_halt_reason` and recorded as
      the halt reason.
    - A commit that tracks a file rights are read from halts nothing: it is reported as an incident and stays
      unpublished.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    state: Persisted daemon state, mutated in place with the halt block when publishing fails.
    git_cfg: Sub-section of `daemon.git` from `lazy.settings.json`, or `None` to disable push.

  Returns:
    `True` when the daemon was halted and the caller must stop dispatching further routines this
    iteration; `False` when no halt was needed.
  """
  try:
    _git_post(repo_root, git_cfg)
  # nothing is published and nothing discarded; the routines go on, and the next pass judges the commits again
  except RightsFileCommitError as e:
    _report_rights_commit(repo_root, e)
    return False
  except GitPushFailedError as e:
    # waiver: daemon error/trigger token, not an internal key
    _halt_daemon(repo_root, state, HaltReason.GIT_PUSH_FAILED, "_git_post", str(e))
    return True
  except GitRebaseNotStartedError as e:
    # waiver: daemon error/trigger token, not an internal key
    _halt_daemon(repo_root, state, HaltReason.GIT_REBASE_NOT_STARTED, "_git_post", str(e))
    return True
  except Exception as e:
    _log_routine_result(repo_root, {
      TickResultKey.NAME: "_git_post", TickResultKey.EXIT: -1, TickResultKey.DURATION_SEC: 0.0,
      TickResultKey.ERROR: f"git_post failed: {e}",
    })
    # waiver: daemon error/trigger token, not an internal key
    _halt_daemon(repo_root, state, _git_halt_reason(e), "_git_post", str(e))
    return True
  return False


def _build_worktree_manager(repo_root: Path, git_cfg: dict | None) -> WorktreeTaskManager | None:
  """
  Construct a worktree-task manager from the daemon's git configuration.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    git_cfg: Sub-section of `daemon.git` from `lazy.settings.json`, or `None` when git sync is off.

  Returns:
    A manager bound to `base_branch` and `worktree_root` from the git config, or `None` when no
    git config is present (the daemon then has no base branch to fork from and the worktree
    feature is inert).
  """
  # guard: no git config — worktree jobs need a base branch to fork from; feature stays inert
  if not git_cfg:
    return None
  return WorktreeTaskManager(
    repo_root,
    base_branch = git_cfg[GitConfigKey.BASE_BRANCH],
    # waiver: filesystem path idiom, not a domain constant
    worktree_root = git_cfg.get(GitConfigKey.WORKTREE_ROOT, ".worktrees"),
  )


def _plugin_roots() -> list[Path]:
  """
  Resolve the plugin source roots whose `.py` files the daemon watches for self-restart.

  Returns:
    The directories registered in `LAZYCORTEX_PLUGIN_DIRS` plus the running module's own parent,
    de-duplicated. The running module's parent is always included so the daemon notices changes to
    its own bin directory even when no dev-plugin dirs are configured.
  """
  roots: list[Path] = []
  env = os.environ.get("LAZYCORTEX_PLUGIN_DIRS", "")
  for part in env.split(os.pathsep):
    # waiver: the loop variable is deliberately rebound — each line is normalised in place before use
    part = part.strip()  # noqa: PLW2901

    # cached installs never change in place — a newer version lands in a new directory, which
    # `_newer_core_runner` notices; only dev source trees are worth fingerprinting
    if part and not is_cache_root(Path(part)):
      roots.append(Path(part).resolve())
  roots.append(Path(__file__).resolve().parent)

  # de-dup while preserving order
  seen: set[str] = set()
  out: list[Path] = []
  for r in roots:
    # a root already collected is not collected twice
    if str(r) in seen:
      continue
    seen.add(str(r))
    out.append(r)
  return out


def _newer_core_runner(repo: Path) -> Path | None:
  """
  Resolve the `lazycortex-core` runner the install registry names when it is not the running one.

  Lets a cache-installed daemon notice a newer installed version of core, which a source checkout never needs.
  Only installs made for the repo's main checkout or for the whole user count.

  Args:
    repo: The repository the daemon serves; only installs made for its main checkout or for the user count.

  Returns:
    Path to the registry-named version's runner entrypoint, or `None` when this process runs from a
    source checkout (where the fingerprint is the live mechanism) or already runs the installed version.
  """

  # Domain(runtime.daemon-loop):
  # # Adopting a newer version without an operator restart
  # The autonomous runtime is expected to pick up a newer version of its own core the moment one
  # becomes available, without an operator having to notice and restart it by hand. It looks for
  # that newer version among the installed copies sharing its identity that were made for its own
  # repository or for the whole user, never another project's, and, once it finds
  # one newer than the one it is currently running, restarts itself at the next safe boundary
  # between cycles of work rather than mid-cycle. The check is skipped for as long as the runtime
  # is halted over a condition that needs a human to look at it first — restarting would risk
  # masking the very trouble the operator still needs to see — except for a halt that lifts
  # itself on a timer, which would otherwise strand the runtime on stale code for as long as that
  # timer runs.

  here = Path(__file__).resolve().parent

  # guard: not a plugin-cache install — the own-code fingerprint covers a source checkout
  if PLUGIN_CACHE_REL not in here.as_posix():
    return None
  # waiver: this plugin's own registry name, the one identity the self-restart check is about
  installed = installed_plugin_root("lazycortex-core", repo)

  # guard: the registry records no install, or names the version already running
  if installed is None or installed.resolve() == here.parent:
    return None
  # waiver: filesystem path idiom, not a domain constant
  runner = installed / "bin" / "runner"
  return runner if runner.is_file() else None


def _is_interpreter_gone() -> bool:
  """
  Report whether the standard library this process loaded from has been deleted from disk.

  A package-manager upgrade of Python (Homebrew moving `python@3.14` from one patch release to the
  next) deletes the old release's directory while the daemon still runs from it. The modules
  already imported keep working from memory, but every later import fails, so the process is
  broken without crashing. `os.__file__` points at the resolved release directory, not at the
  stable symlink the supervisor launches through, which makes it the probe for that deletion.

  Returns:
    True when the loaded `os` module's source file no longer exists.
  """
  return not Path(os.__file__).is_file()


def _restart_in_place(new_runner: Path | None = None) -> None:
  """
  Restart the daemon process so it reloads its own updated source.

  Under a supervisor (`LAZYCORTEX_SUPERVISED=1`), exits cleanly so launchd / systemd relaunches the
  process with fresh code. Otherwise replaces the current process image with a fresh interpreter via
  `os.execv`, so the restart works even when no supervisor is present.

  Args:
    new_runner: Runner entrypoint to exec, when the restart is driven by a newer cached plugin
      version rather than an edit of the loaded source. Load-bearing in the unsupervised path:
      re-execing the original argument vector would relaunch the same stale runner and the version
      check would fire again on the very next iteration, restarting forever.

  Raises:
    SystemExit: When running under a supervisor — the supervisor owns the relaunch.
  """
  # under a supervisor (systemd / launchd) — clean exit, it relaunches with fresh code
  if os.environ.get("LAZYCORTEX_SUPERVISED") == "1":
    raise SystemExit(0)

  # unsupervised — replace the process image with a fresh interpreter
  argv = [ str(new_runner), *sys.argv[1:] ] if new_runner is not None else list(sys.argv)
  os.execv(sys.executable, [ sys.executable, *argv ])


def apply_pending_reload(repo_root: Path) -> bool:
  """
  Start the supervisor-unit sync a `daemon-unit sync` put off while a job was running.

  Guarantees:
    - The call does not return while the sync it started is running, unless the daemon has been asked to stop.
    - A request whose sync could not be started stays for a later call.
    - A request left anew while the sync runs is never deleted by this call.

  Notes:
    - Consumes the reload request and starts the sync in a process session of its own; the sync may stop this
      daemon and start a new one.
    - Blocks until the sync exits or this daemon is asked to stop.
    - Records a `daemon_error` incident when the sync cannot be started, which also keeps the request, or when it
      exits non-zero; a later sync that succeeds closes the incident.

  Args:
    repo_root: Repository root the daemon is driving.

  Returns:
    True when a sync was started, False when none was requested or it could not be started.
  """

  # Contract:
  # The call MUST NOT return while the sync it started is running, unless the daemon has been asked to stop,
  # so a caller that goes on drives no work beside that sync.

  # Contract:
  # A request whose sync could not be started MUST stay for a later call.

  # Contract:
  # A request left anew while the sync runs is NEVER deleted by this call.

  request = repo_root / RuntimeFile.RELOAD_PENDING

  # guard: no sync was put off
  if not request.exists():
    return False

  # a systemd service takes every process of its control group down with it, whatever their session, so there the
  # sync gets a scope of its own; it needs no such step where the launcher is absent
  # waiver: systemd's own command line, not domain keys
  launcher = shutil.which("systemd-run")
  scope = [ launcher, "--user", "--scope", "--collect", "--quiet" ] if launcher else []

  # the request goes first, so one the sync leaves anew is never deleted; the sync gets a session of its own,
  # because the supervisor takes this daemon's process group down with it
  try:
    request.unlink()
    # waiver: the sync may outlive this call, because the reload it runs ends this very daemon
    process = subprocess.Popen(  # pylint: disable=consider-using-with
      # waiver: the core CLI's file name and its own command line, not domain keys
      [ *scope, sys.executable, str(Path(__file__).resolve().parent / "lazycortex-core"), "daemon-unit", "sync",
        "--repo-root", str(repo_root) ],
      stdin = subprocess.DEVNULL, start_new_session = True,
    )
  except OSError as e:
    _record_daemon_error(repo_root, _CAUSE_PENDING_RELOAD_FAILED, e)

    # the request is put back for the next pass; one that cannot be is named by the incident just recorded
    try:
      request.touch()
    except OSError:
      pass
    return False

  # no routine may start beside the sync, which either stops this daemon or finishes within its own bounds
  while not _STOP_EVENT.is_set() and process.poll() is None:
    _STOP_EVENT.wait(_RELOAD_POLL_SEC)

  # a finished sync settles or opens the incident; a sync that led to the stop is not judged, because a supervisor
  # may take it down together with this daemon after the restart was already ordered
  if process.returncode == 0:
    _settle_daemon_cause(repo_root, _CAUSE_PENDING_RELOAD_FAILED)
  elif process.returncode is not None and not _STOP_EVENT.is_set():
    _record_daemon_error(repo_root, _CAUSE_PENDING_RELOAD_FAILED,
                         RuntimeError(f"daemon-unit sync exited {process.returncode}"))
  return True


def _record_metrics_port_conflict(repo_root: Path, port: int, e: OSError) -> None:
  """
  Record a loud, named incident for a metrics port that is already bound.

  Identifies the current holder of the port (best-effort, via the daemon registry) so the
  incident tells the operator who to look at, then returns — the caller keeps the daemon
  running without metrics.

  Args:
    repo_root: Repository root the daemon is driving.
    port: The metrics port that failed to bind.
    e: The bind error raised by `metrics.expose`.
  """
  holder = None
  try:
    holder = daemon_registry.find_holder(port, repo = repo_root)
  # waiver: broad except — holder identification is best-effort; a probe failure must not mask the conflict record
  except Exception:  # pylint: disable=broad-except
    holder = None
  # waiver: human-readable fallback token for an unidentified port holder
  holder_text = json.dumps(holder) if holder else "unknown"
  _note_daemon_cause(repo_root, _CAUSE_METRICS_PORT_CONFLICT)
  error_ledger.record(repo_root, {
    IncidentKey.INCIDENT: _daemon_incident_key(repo_root, _CAUSE_METRICS_PORT_CONFLICT),
    IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.DAEMON_ERROR,
    IncidentKey.CAUSE: _CAUSE_METRICS_PORT_CONFLICT,
    IncidentKey.ACTOR: IncidentActor.DAEMON,
    IncidentKey.SEVERITY: IncidentSeverity.WARN,
    IncidentKey.DETAIL: f"metrics port {port} already bound (holder: {holder_text}); daemon runs without metrics",
    # waiver: refs sub-key names of the error-ledger contract, not internal keys
    IncidentKey.REFS: { "port": port, "holder": holder, "error": f"{type(e).__name__}: {e}" },
  })


def resolve_daemon_token(settings_path: Path, *, env_file: Path | None = None) -> str:
  """
  Resolve the daemon's explicit OAuth token and export it for every spawn.

  A daemon without an explicit token runs on whatever account the machine happens to be
  logged into — unpredictable, and it burns a usage window nobody chose. `daemon.token_env`
  names the environment variable holding this daemon's token; it is read from the local settings overlay only,
  and a value in the tracked settings file is ignored.

  Guarantees:
    - An operator-provided value of the named environment variable takes precedence over the env
      file; a value the daemon exported itself, identified by a SHA-256 digest marker it also
      exports, never takes precedence over the env file, including after an in-place restart.
    - The resolved token is exported only under `CLAUDE_CODE_OAUTH_TOKEN`; the marker variable
      never carries the token itself, only a SHA-256 digest of it. The marker is exported only
      beside a value read from the env file or the daemon's own earlier export of one; an
      operator-provided value is exported with no marker, and any stale marker is removed.

  Notes:
    - Sets `CLAUDE_CODE_OAUTH_TOKEN` in the process environment to the resolved token, so the pump's
      spawns and every routine started afterward inherit it.

  Args:
    settings_path: The repository's `lazy.settings.json` path, whose local overlay supplies `daemon.token_env`.
    env_file: The env file consulted after the environment; defaults to `~/.claude/.env`.

  Returns:
    The variable name that was resolved.

  Raises:
    SystemExit: When `daemon.token_env` is absent or blank in the local overlay, or the named variable resolves
      to no value in either source — the daemon must not run on the ambient login.
  """

  # Domain(runtime.authorization):
  # # Explicit credential required, ambient login refused
  # The autonomous runtime must never spend under whichever account happens to be logged into
  # the machine it runs on — that account is unpredictable and the usage it burns was never
  # chosen for this repository. Instead, the operator names an explicit credential source once
  # per repository, and every process the runtime spawns afterward inherits that same resolved
  # credential. A repository with no credential source named, or one that resolves to nothing,
  # refuses to run at all rather than falling back to the ambient login silently.

  var = load_section(settings_path, SettingsKey.DAEMON).get(DaemonKey.TOKEN_ENV)

  # guard: no named variable means the ambient login would be used — refuse loudly
  if not isinstance(var, str) or not var.strip():
    raise SystemExit(
      "lazycortex daemon: daemon.token_env is required — name the environment variable "
      "(seeded in ~/.claude/.env) holding this daemon's OAuth token; running on the "
      "machine's ambient login is refused"
    )
  var = var.strip()
  # waiver: the operator's canonical env file location, a fixed convention
  source_file = env_file if env_file is not None else Path.home() / ".claude" / ".env"
  env_value = os.environ.get(var, "")

  # Contract:
  # An operator-provided value of the named environment variable takes precedence over the env
  # file. A value the daemon exported itself — recognised by the SHA-256 digest marker it exports
  # alongside the token — never takes precedence over the env file, even when that value was
  # carried forward by an in-place restart.

  # a value the daemon exported itself — it survives an in-place restart — never shadows the env
  # file, so a token rotated there reaches the running daemon; an operator's own value still wins
  self_exported = (
    var == _OAUTH_TOKEN_ENV and bool(env_value)
    and os.environ.get(_TOKEN_MARK_ENV) == hashlib.sha256(env_value.encode()).hexdigest()
  )
  # only a value taken from the env file (or the daemon's own earlier export of one) is marked:
  # marking an operator's value would make the next pass read it as self-exported and let the
  # file override it
  if self_exported:
    value = _env_file_value(source_file, var) or env_value
    self_sourced = True
  else:
    value = env_value or _env_file_value(source_file, var)
    self_sourced = not env_value

  # guard: the variable is named but resolves nowhere — a silent ambient fallback here
  # would defeat the gate
  if not value:
    raise SystemExit(
      f"lazycortex daemon: daemon.token_env names {var!r} but it is set neither in the "
      "environment nor in ~/.claude/.env"
    )

  # Contract:
  # The resolved token is exported only under `CLAUDE_CODE_OAUTH_TOKEN`; the accompanying marker
  # variable never carries the token itself, only a SHA-256 digest of it. The marker is exported
  # only beside a value read from the env file, or from the daemon's own earlier export of
  # one; an operator-provided value is exported with no marker, and a stale marker left over
  # from an earlier pass is removed.

  # export the resolved token for every subsequent spawn to inherit, with the digest marker only
  # when the daemon itself sourced the value
  os.environ[_OAUTH_TOKEN_ENV] = value
  if self_sourced:
    os.environ[_TOKEN_MARK_ENV] = hashlib.sha256(value.encode()).hexdigest()
  else:
    os.environ.pop(_TOKEN_MARK_ENV, None)
  return var


def wait_out_halt(repo_root: Path, total_sec: float, polling_sec: float, halted_since: float | None) -> None:
  """
  Wait while a halt stands, ending early once it is lifted or replaced on disk or the daemon is told to stop.

  Guarantees:
    - Returns within one slice of `polling_sec` after the halt block is removed or carries a different
      `halted_since`.
    - Returns at once when the stop event is set.
    - Never waits longer than `total_sec` in total.

  Notes:
    - Blocks the calling thread for at most `total_sec`.

  Args:
    repo_root: Repository root whose `state.json` carries the halt block.
    total_sec: The longest the wait lasts while the halt stands.
    polling_sec: The longest single slice between two reads of the halt block.
    halted_since: The `halted_since` stamp of the halt the wait belongs to.
  """

  # Domain(runtime.incidents):
  # # A waiting halt is re-read every polling interval
  # A halted daemon that waits toward the reopening of a window does not trust what it knew when the wait began.
  # Once per polling interval it reads its halt again from disk. An operator's resume, or a replacement halt
  # raised in the meantime, therefore takes effect within one polling interval, not after the full wait
  # toward the window's reopening.

  # Contract:
  # The wait ends within one slice of at most `polling_sec` after the halt block on disk is removed or carries a
  # different `halted_since`, so an operator's resume lands within one polling interval.

  # Contract:
  # The wait ends at once when the stop event is set, whatever the halt wants.

  # Contract:
  # The wait NEVER lasts longer than `total_sec` in total.

  remaining = total_sec
  while remaining > 0:
    # a stop signal ends the wait at once, whatever the halt wanted
    step = min(polling_sec, remaining)
    if _STOP_EVENT.wait(step):
      return
    remaining -= step

    # a halt lifted by the operator, or replaced by another, ends the wait at the end of this slice; the wait
    # sits outside the loop's guard, so a state file that cannot be read counts as the halt still standing
    try:
      halt = runtime_state.get_halted(repo_root)
    except OSError:
      continue
    if halt is None or halt.get(HaltKey.HALTED_SINCE) != halted_since:
      return


def _refresh_daemon_token(repo_root: Path, settings_path: Path) -> None:
  """
  Re-resolve the daemon's token between iterations, keeping the previous one when that fails.

  Args:
    repo_root: Repository root whose journal receives a failed refresh.
    settings_path: The repository's `lazy.settings.json` path.
  """
  # a refresh failure never stops a running daemon: the token exported earlier stays in force and
  # the journal names the reason, which carries the variable name only, never its value
  try:
    resolve_daemon_token(settings_path)
  # waiver: broad except — a failed refresh of any kind must keep the loop and the previous token alive
  except (SystemExit, Exception) as e:  # pylint: disable=broad-except
    _log_routine_result(repo_root, {
      # waiver: daemon error/trigger token, not an internal key
      TickResultKey.NAME: "_daemon_token", TickResultKey.EXIT: -1, TickResultKey.DURATION_SEC: 0.0,
      TickResultKey.ERROR: f"token not refreshed, previous token kept: {e}",
    })


def _sync_hook_filter(repo_root: Path, settings_path: Path, applied: list[str] | None) -> list[str] | None:
  """
  Bring the daemon's git hook filter in line with the configured allow-list.

  The filtered hook directory is rebuilt whenever the allow-list changes, an allowed hook
  appears or disappears in the operator's hook directory, or `core.hooksPath` now names a
  different directory.

  Args:
    repo_root: Absolute path to the repository.
    settings_path: The repository's `lazy.settings.json` path.
    applied: The allow-list currently in force, or None when none has been applied yet.

  Returns:
    The allow-list in force after the call — `applied` itself when the setting did not change.

  Raises:
    subprocess.CalledProcessError: When git cannot answer for this path.
    OSError: When the filtered directory cannot be rebuilt.
  """
  allowed = list(
    (load_section(settings_path, SettingsKey.DAEMON).get(DaemonKey.GIT) or {}).get(GitConfigKey.ALLOWED_HOOKS) or []
  )

  # the allow-list in force already matches the setting and the links on disk still match
  # the operator's hooks — nothing to rebuild
  if allowed == applied and _hook_links_current(repo_root, allowed):
    return applied
  pin_hooks_path(_rebuild_hook_dir(repo_root, allowed))
  return allowed


def _hook_links_current(repo_root: Path, allowed: list[str]) -> bool:
  """
  Tell whether the filtered hook directory still mirrors the operator's allowed hooks.

  Args:
    repo_root: Absolute path to the repository.
    allowed: Hook filenames the operator has vetted for daemon runs.

  Returns:
    True when every allowed name is linked exactly when the operator's hook directory carries it,
    and every link points into that directory; False when a hook appeared or vanished there, or
    `core.hooksPath` now names another directory.

  Raises:
    subprocess.CalledProcessError: When git cannot answer for this path.
  """
  # a cheap signature: one stat and one readlink per allowed name against the directory git would
  # read hooks from right now
  # waiver: filesystem path idiom, not a domain constant
  hook_dir = _git_common_dir(repo_root) / "lazy-hooks"
  source_dir = _operator_hooks_dir(repo_root)
  for name in dict.fromkeys(allowed):
    source = source_dir / name
    link = hook_dir / name
    linked = link.is_symlink() and Path(os.readlink(link)) == source

    # stale when the link and the operator's hook disagree on whether this name runs, or a link
    # survives that points somewhere other than the operator's current hook directory
    if linked != source.is_file() or ( link.is_symlink() and not linked ):
      return False
  return True


def _refresh_hook_filter(repo_root: Path, settings_path: Path, applied: list[str] | None) -> list[str] | None:
  """
  Sync the git hook filter, recording a failure instead of raising it.

  Notes:
    - A failure is recorded as a `daemon_error` incident with cause `hook_filter_exception`; a filter pinned
      afterwards closes that incident as `auto_recovered`.

  Args:
    repo_root: Absolute path to the repository.
    settings_path: The repository's `lazy.settings.json` path.
    applied: The allow-list currently in force, or None when none has been applied yet.

  Returns:
    The allow-list in force after the call; `applied` unchanged when the sync failed, so the next
    call retries.
  """

  # Decision: pin best-effort rather than abort — a checkout git cannot answer for (no repository,
  # git absent) is a broken environment the operator must see, not a reason to refuse to drive the
  # rest of the runtime. The unpinned start is loud instead: journal line plus a ledger incident.

  try:
    pinned = _sync_hook_filter(repo_root, settings_path, applied)
  # waiver: broad except — the hook filter is best-effort; any failure is journalled and recorded
  except Exception as e:  # pylint: disable=broad-except
    _log_routine_result(repo_root, {
      # waiver: daemon error/trigger token, not an internal key
      TickResultKey.NAME: "_hook_filter", TickResultKey.EXIT: -1, TickResultKey.DURATION_SEC: 0.0,
      TickResultKey.ERROR: f"hook filter not pinned: {e}",
    })
    _record_daemon_error(repo_root, _CAUSE_HOOK_FILTER_EXCEPTION, e)
    return applied

  # a filter pinned again closes the incident an earlier failure opened
  _settle_daemon_cause(repo_root, _CAUSE_HOOK_FILTER_EXCEPTION)
  return pinned


def _env_file_value(env_file: Path, var: str) -> str:
  """
  Read one variable's value from a dotenv-style file.

  Args:
    env_file: The file to read; absent or unreadable reads as empty.
    var: The variable name to look up.

  Returns:
    The value with surrounding quotes stripped, or an empty string when not found.
  """
  try:
    lines = env_file.read_text(encoding = "utf-8").splitlines()
  except OSError:
    return ""
  for line in lines:
    stripped = line.strip()

    # guard: skip comments and blanks
    if not stripped or stripped.startswith("#"):
      continue
    # waiver: dotenv `export ` prefix, a fixed file-format token
    if stripped.startswith("export "):
      # waiver: dotenv `export ` prefix, a fixed file-format token
      stripped = stripped[len("export "):]
    key, sep, value = stripped.partition("=")

    # only an assignment to the requested variable carries its value
    if not sep or key.strip() != var:
      continue
    return value.strip().strip("'\"")
  return ""


def _dropbox_refusal(repo_root: Path) -> str | None:
  """
  Check whether the checkout's real path lies inside a Dropbox folder.

  Args:
    repo_root: Repository root the daemon is about to drive.

  Returns:
    The refusal reason when a component of the resolved path equals `Dropbox`, starts with
    `Dropbox`, or ends with ` Dropbox` (which covers `~/Library/CloudStorage/Dropbox*`); None otherwise.
  """
  here = repo_root.resolve()

  # guard: no path component carries a Dropbox folder name — nothing to refuse
  # waiver: Dropbox folder-naming convention, a fixed external token
  if not any(part.startswith("Dropbox") or part.endswith(" Dropbox") for part in here.parts):
    return None

  # the reason names the resolved path and where the daemon belongs instead
  return (
    f"{str(here)!r} is inside a Dropbox folder; run the daemon in a git-only clone such as "
    "~/lazy-runtime/<repo>"
  )


def _gate_dropbox(repo_root: Path) -> None:
  """
  Refuse to start the daemon in a checkout that lives inside a Dropbox folder.

  Notes:
    - Records a `daemon_error` incident with cause `dropbox_denied` in the repository's error
      ledger and prints the refusal reason to stderr before exiting.

  Args:
    repo_root: Repository root the daemon is about to drive.

  Raises:
    SystemExit: When the resolved path of `repo_root` lies inside a Dropbox folder.
  """

  # Domain(runtime.authorization):
  # # The runtime drives only a git-only checkout
  # Dropbox syncs bytes outside git: it can deliver line-ending rewrites and half-written files from
  # other machines into the tree the runtime commits from. A checkout living in a Dropbox folder is
  # therefore never driven, whatever the host-and-checkout pairing says; the runtime runs only in a
  # clone that git alone keeps up to date. The refusal is final for that process.

  # limit: detects Dropbox folders only by name; other sync clients (iCloud, OneDrive) pass — add their
  # folder shapes to the refusal check if a repository is ever driven from one

  detail = _dropbox_refusal(repo_root)

  # guard: outside every Dropbox folder — nothing to refuse
  if detail is None:
    return

  # reported like the run_here refusal, and likewise without a halt block in the synced `.runtime/`
  _note_daemon_cause(repo_root, _CAUSE_DROPBOX_DENIED)
  error_ledger.record(repo_root, {
    IncidentKey.INCIDENT: _daemon_incident_key(repo_root, _CAUSE_DROPBOX_DENIED),
    IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.DAEMON_ERROR,
    IncidentKey.SEVERITY: IncidentSeverity.CRIT,
    IncidentKey.CAUSE: _CAUSE_DROPBOX_DENIED,
    IncidentKey.ACTOR: IncidentActor.DAEMON, IncidentKey.DETAIL: detail,
  })
  print(f"lazycortex daemon refuses to start: {detail}", file = sys.stderr)
  sys.exit(1)


def _gate_run_here(repo_root: Path) -> None:
  """
  Refuse to start the daemon on a machine or checkout that lacks authorization to run it.

  Lets the daemon continue only when this machine and the checkout it was started against are
  the single pairing authorized for this repository; every other shape halts it, since nothing
  in the runtime reconciles two daemons driving one project — they would duplicate every
  dispatch and overwrite each other's schedule state.

  Notes:
    - Records a `daemon_error` incident with cause `run_here_denied` in the repository's error
      ledger and prints the refusal reason to stderr before exiting.

  Args:
    repo_root: Repository root the daemon is about to drive.

  Raises:
    SystemExit: When `daemon.run_here` is missing, is not a mapping, does not include this
      machine's hostname, or maps it to a checkout other than `repo_root` — including when the
      tracked settings file or the local overlay is empty.
    json.JSONDecodeError: When the tracked settings file or the local overlay holds invalid JSON.
  """

  # Domain(runtime.authorization):
  # # Single authorized host and checkout per repository
  # Exactly one pairing of a machine and a checkout of it is authorized to drive a given
  # repository's autonomous runtime at a time, named explicitly by the operator rather than
  # inferred. Any other machine, or the right machine holding the wrong checkout of the same
  # repository, is refused outright rather than allowed to run alongside the authorized pair —
  # nothing in the runtime reconciles two drivers of one repository, so letting a second one
  # start would duplicate every dispatch and let the two silently overwrite each other's
  # schedule. Authorization is checked once when the runtime starts and again before every pass
  # it drives afterwards; a runtime whose pairing was withdrawn since the previous check stops
  # rather than driving the repository once more. A transient failure to read the configuration
  # during one of the later checks is not itself a withdrawal — the runtime keeps driving the
  # repository under the authorization already granted, and only records the failure. A later
  # check that finds the pairing withdrawn looks once more after a short wait, since a save or a
  # sync client may be replacing the configuration; only a second refusal read from cleanly
  # readable configuration stops the runtime. The
  # refusal at the initial check is permanent for that process; there is no self-recovery,
  # because the fix is always an operator decision about which pairing should actually own the
  # repository.

  detail = _run_here_refusal(repo_root)

  # guard: no refusal — this machine and checkout are the authorised pairing, nothing to report
  if detail is None:
    return

  # the refusal is reported and then final — a halt block would sit in `.runtime/`, which a synced
  # checkout shares with the machine that legitimately owns the daemon
  _note_daemon_cause(repo_root, _CAUSE_RUN_HERE_DENIED)
  error_ledger.record(repo_root, {
    IncidentKey.INCIDENT: _daemon_incident_key(repo_root, _CAUSE_RUN_HERE_DENIED),
    IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.DAEMON_ERROR,
    IncidentKey.SEVERITY: IncidentSeverity.CRIT,
    IncidentKey.CAUSE: _CAUSE_RUN_HERE_DENIED,
    IncidentKey.ACTOR: IncidentActor.DAEMON, IncidentKey.DETAIL: detail,
  })
  print(f"lazycortex daemon refuses to start: {detail}", file = sys.stderr)
  sys.exit(1)


def _run_here_refusal(repo_root: Path) -> str | None:
  """
  Check `daemon.run_here` for this machine and checkout without reporting anything.

  Args:
    repo_root: Repository root the daemon drives.

  Returns:
    None when this machine and checkout are the authorised pairing, else the refusal reason.

  Raises:
    json.JSONDecodeError: When the tracked settings file or the local overlay holds invalid
      JSON — an empty file of either reads as an empty mapping.
  """
  gate = load_section(repo_root / SettingsFile.REL, SettingsKey.DAEMON).get(DaemonKey.RUN_HERE)

  # neither of the two facts the gate is matched against is knowable from the settings alone: the
  # machine, and which of its checkouts of this project the process was actually started in
  host = socket.gethostname().split(".")[0].lower()
  here = repo_root.expanduser().resolve()

  # the operator types a hostname the way their machine prints it, which is not how every other tool
  # spells it — the lookup owns the normalisation rather than the settings file
  mapped = { str(k).strip().lower(): v for k, v in gate.items() }.get(host) if isinstance(gate, dict) else None

  # this machine is mapped, and to this very checkout — the only shape that grants a daemon
  if mapped is not None and Path(str(mapped)).expanduser().resolve() == here:
    return None

  # a boolean, or a bare hostname, cannot say WHICH checkout drives the project: a machine holding
  # several of them would grant every one, and two daemons on one repository reconcile nothing
  return (
    f"daemon.run_here must map hostnames to checkout paths, got {json.dumps(gate)}"
    if not isinstance(gate, dict) else
    f"{host!r} at {str(here)!r} is not the checkout named in daemon.run_here {json.dumps(gate)}"
  
  )


def _has_unreadable_settings(repo_root: Path) -> bool:
  """
  Report whether the tracked settings file is momentarily unreadable.

  Args:
    repo_root: Repository root whose tracked settings file is checked.

  Returns:
    True when the tracked settings file exists and holds only whitespace or is not valid JSON;
    False otherwise, a missing file included.
  """
  # an empty local overlay reads as `{}`, as `load_section` reads it; an invalid one already fails that read
  try:
    # waiver: stdlib encoding idiom
    raw = (repo_root / SettingsFile.REL).read_text(encoding = "utf-8")
  except FileNotFoundError:
    return False

  # an empty file is a save caught between its truncate and its write, so it reads as unreadable
  if not raw.strip():
    return True
  try:
    json.loads(raw)
  except json.JSONDecodeError:
    return True
  return False


def _regate_run_here(repo_root: Path) -> None:
  """
  Re-check `daemon.run_here` for a running daemon, stopping it only on a confirmed revocation.

  Notes:
    - An authorised first read returns immediately, without waiting.
    - Sleeps once for a short wait only after a clean refusal on the first read.
    - Records a `daemon_error` incident when the first read fails to parse, without waiting, or
      when the tracked settings file is still empty or invalid at the confirming read — the
      daemon keeps running either way.
    - Records a `run_here_denied` incident before stopping on a refusal confirmed by the second
      read.

  Args:
    repo_root: Repository root the daemon is driving.

  Raises:
    SystemExit: When a clean refusal on the first read is confirmed by a second read a short
      wait later, from a tracked settings file that reads cleanly.
  """
  # an authorised pairing passes on the first read and never waits; a refusal is looked at once
  # more after a short wait, since a save or a sync client may have the file mid-replace. Only the
  # second read decides: it reports and stops on a clean refusal, and a tracked file still empty or
  # half-written there is a read failure recorded while the granted authorisation stands; a file
  # that fails to parse on the first read is recorded at once, the next pass looks again
  try:
    # guard: the pairing is authorised — nothing to confirm; a file that fails to parse raises here
    # and is recorded below without waiting
    if _run_here_refusal(repo_root) is None:
      return

    # the confirming read after a short wait: a tracked file still empty or half-written is a read
    # failure, never a refusal
    time.sleep(_REGATE_REREAD_SEC)
    # guard: the tracked file still answers nothing — a read failure, recorded below
    if _has_unreadable_settings(repo_root):
      raise ValueError(_UNREADABLE_RUN_HERE)

    # a cleanly read refusal is reported and stops the daemon
    _gate_run_here(repo_root)
  # waiver: broad except — only an explicit refusal (SystemExit) may stop the daemon here
  except Exception as e:  # pylint: disable=broad-except
    _record_daemon_error(repo_root, _CAUSE_INTERNAL_EXCEPTION, e)


# waiver: `object` is the honest type here — the value is whatever JSON the operator typed into
# the settings file, and telling a usable number from anything else is this function's whole job
def _resolve_polling_interval(repo_root: Path, value: object, reported: set[str]) -> float:
  """
  Resolve the daemon's polling interval from its settings value.

  Notes:
    - An absent value yields the default silently; a present but unusable value (anything but a positive finite
      number the daemon's wait accepts) yields the default and is reported once for each distinct value the
      caller's `reported` set has not seen: on stderr, and as a `daemon_error` incident with cause
      `polling_interval_invalid` in the error ledger of `repo_root`.
    - An absent or usable value closes an earlier `polling_interval_invalid` incident as `auto_recovered` and empties
      the caller's `reported` set, so an unusable value set again later is reported and recorded anew.

  Args:
    repo_root: Repository root whose error ledger receives the incident for an unusable value.
    value: The raw `daemon.polling_interval_sec` setting, or None when it is absent.
    reported: The unusable values already reported, owned by the caller; extended for each unusable value
      reported and emptied when the value is absent or usable.

  Returns:
    The interval in seconds, always a positive finite number the daemon's wait accepts; the default when the value
    is absent or unusable.
  """
  # guard: the setting is absent — the default applies, nothing is reported, and an earlier report is settled and
  # forgotten
  if value is None:
    reported.clear()
    _settle_daemon_cause(repo_root, _CAUSE_POLLING_INTERVAL_INVALID)
    return _DEFAULT_POLLING_INTERVAL_SEC

  # guard: only a real positive number the wait accepts is an interval — a string, a boolean, a not-a-number,
  # an infinity or a value past the longest wait would raise inside the loop's wait, and zero would spin it
  # without a pause
  if isinstance(value, bool) or not isinstance(value, ( int, float )) or not 0 < value <= threading.TIMEOUT_MAX:
    # the loop resolves the interval on every pass, so an unusable value is reported once —
    # a line per pass would bury the journal under the operator's one typo
    if repr(value) not in reported:
      reported.add(repr(value))
      message = (
        f"daemon.polling_interval_sec {value!r} is not a positive number the wait accepts — "
        f"using {_DEFAULT_POLLING_INTERVAL_SEC}s"
      )
      sys.stderr.write(f"[daemon] {message}\n")

      # the ledger is the failure channel: a setting the daemon had to ignore is recorded there
      _record_daemon_error(repo_root, _CAUSE_POLLING_INTERVAL_INVALID, ValueError(message))
    return _DEFAULT_POLLING_INTERVAL_SEC

  # a usable value settles the incident an earlier unusable one opened, and the same mistake made again is
  # reported anew
  reported.clear()
  _settle_daemon_cause(repo_root, _CAUSE_POLLING_INTERVAL_INVALID)
  return float(value)


def _daemon_incident_key(repo_root: Path, cause: str) -> str:
  """
  Build the key of the daemon's own incident for one cause.

  Args:
    repo_root: Repository root the daemon is driving.
    cause: The incident's cause.

  Returns:
    The key `daemon:<repo>/<cause>`.
  """
  return f"daemon:{repo_root.name}/{cause}"


def _open_daemon_causes(repo_root: Path) -> set[str]:
  """
  Return the causes of the daemon's own incidents still open for a repository.

  Args:
    repo_root: Repository root the daemon is driving.

  Returns:
    The live set this process keeps current; read from the ledger on first use after each hourly cleanup.
  """
  # opt: the set is read once an hour and kept current by every record and close made through this module;
  # a record made elsewhere is picked up by the next read, a close by the journal check at settle time
  if repo_root not in _OPEN_DAEMON_CAUSES:
    prefix = _daemon_incident_key(repo_root, "")
    _OPEN_DAEMON_CAUSES[repo_root] = {
      key[len(prefix):] for key in _open_incident_keys(repo_root) if key.startswith(prefix)
    }
  return _OPEN_DAEMON_CAUSES[repo_root]


def _note_daemon_cause(repo_root: Path, cause: str) -> None:
  """
  Remember that a daemon-error cause was just recorded, in the open set and in the current pass.

  Args:
    repo_root: Repository root the daemon is driving.
    cause: The cause being recorded.
  """
  # a set not read yet picks the new incident up from the ledger when it is first read
  if repo_root in _OPEN_DAEMON_CAUSES:
    _OPEN_DAEMON_CAUSES[repo_root].add(cause)
  _PASS_DAEMON_CAUSES.setdefault(repo_root, set()).add(cause)


def _settle_daemon_cause(repo_root: Path, cause: str) -> None:
  """
  Close the daemon's own incident of one cause after the step that failed has succeeded.

  Notes:
    - Writes nothing when the incident is not open.

  Args:
    repo_root: Repository root the daemon is driving.
    cause: The cause whose step succeeded.
  """

  # Domain(runtime.incidents):
  # # The daemon's own failures close on recovery
  # Each kind of failure the daemon survives is its own incident, so closing one never hides another. The incident
  # closes when the step that failed succeeds again: a pass that raised nothing, a startup that came through, a
  # housekeeping round that finished, a hook filter that was pinned, a polling interval that is usable again, a
  # metrics port that was bound or is no longer wanted. A failure recorded earlier in the same pass keeps its
  # incident open, since that pass has not proved the step works.

  open_causes = _open_daemon_causes(repo_root)

  # guard: nothing open for this cause — a closing event would invent an incident
  if cause not in open_causes:
    return

  # the journal has the last word: an incident the operator closed by hand meanwhile is not closed a second time
  error_ledger.resolve_if_open(
    repo_root, _daemon_incident_key(repo_root, cause), resolution = IncidentResolution.AUTO_RECOVERED,
    kind = IncidentKind.DAEMON_ERROR, actor = IncidentActor.DAEMON,
  )
  open_causes.discard(cause)


def _close_unregistered_routines(repo_root: Path, registered: set[str]) -> None:
  """
  Close every waiting routine incident whose routine is no longer in the registry.

  Args:
    repo_root: Repository root the daemon is driving.
    registered: Names of every routine in the registry, valid or not.
  """

  # Domain(runtime.incidents):
  # # A removed routine takes its incidents with it
  # A routine incident closes on the routine's next clean tick. A routine that was removed or renamed never ticks
  # again, so its incident is closed when the routine is no longer registered, an operator-escalated one included.
  # A routine still registered keeps its incident, even when its entry is broken, since fixing the entry is what
  # closes it.

  for row in _read_waiting_incidents(repo_root):
    key = str(row.get(IncidentKey.INCIDENT) or "")

    # guard: only a routine incident whose routine left the registry
    if not key.startswith(_ROUTINE_INCIDENT_PREFIX) or key[len(_ROUTINE_INCIDENT_PREFIX):] in registered:
      continue
    error_ledger.resolve(
      repo_root, key, resolution = IncidentResolution.UNREGISTERED,
      kind = IncidentKind.ROUTINE_ERROR, actor = IncidentActor.DAEMON, routine = key[len(_ROUTINE_INCIDENT_PREFIX):],
    )


def _record_daemon_error(repo_root: Path, cause: str, e: Exception) -> None:
  """
  Record a `daemon_error` incident for an exception the daemon survived.

  Every daemon guard (iteration, startup, loop tail) reports through this one entry point, so the incident shape is
  uniform: `incident=daemon:<repo>/<cause>`, `kind=daemon_error`, `actor=daemon`. Each cause is its own incident, so
  recording or closing one never touches another.

  Args:
    repo_root: Repository root the daemon is driving.
    cause: Closed-set cause naming the incident; one of `internal_exception` / `startup_exception` /
      `loop_tail_exception` / `cleanup_failed` / `hook_filter_exception` / `polling_interval_invalid` /
      `pending_reload_failed`.
    e: The caught exception whose type and message land in `detail`.
  """
  _note_daemon_cause(repo_root, cause)
  error_ledger.record(repo_root, {
    IncidentKey.INCIDENT: _daemon_incident_key(repo_root, cause), IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.DAEMON_ERROR,
    IncidentKey.SEVERITY: IncidentSeverity.CRIT,
    IncidentKey.CAUSE: cause, IncidentKey.ACTOR: IncidentActor.DAEMON,
    # waiver: reporting the type name of an arbitrary value; type(x).__name__ is the right idiom here —
    # no class-system object
    IncidentKey.DETAIL: f"{type(e).__name__}: {e}",
    # waiver: refs sub-key name of the error-ledger contract, not an internal key
    IncidentKey.REFS: { "traceback": traceback.format_exc()[-500:] },
  })


def _run_iteration_guarded(repo_root: Path) -> None:
  """
  Run one daemon iteration; on any uncaught exception record `daemon_error` and survive.

  An exception raised anywhere in the iteration never stops the daemon process; it is always recorded in the
  error ledger.

  Notes:
    - A pass that raised nothing and recorded no `internal_exception` closes an earlier `internal_exception`
      incident as `auto_recovered`.

  Args:
    repo_root: Repository root the daemon is driving.
  """
  try:
    run_iteration(repo_root)
  # the daemon must never die silently on an internal exception
  except Exception as e:
    _record_daemon_error(repo_root, _CAUSE_INTERNAL_EXCEPTION, e)
    return

  # a pass that raised nothing and survived no exception proves the daemon works again
  if _CAUSE_INTERNAL_EXCEPTION not in _PASS_DAEMON_CAUSES.get(repo_root, set()):
    _settle_daemon_cause(repo_root, _CAUSE_INTERNAL_EXCEPTION)


def run(repo_root: Path) -> None:
  """
  Run the daemon's main loop against the given repository until terminated, refusing to start when
  this host and checkout are not the ones designated to drive the repository.

  Installs SIGTERM and SIGINT handlers, brings up metrics if configured, then iterates the routine
  schedule indefinitely, sleeping between iterations based on the next-due time and the configured
  polling interval.

  Guarantees:
    - A checkout whose resolved path lies inside a Dropbox folder is refused before any other
      startup step — before the `daemon.run_here` check, token resolution, and metrics bring-up
      — even when `daemon.run_here` authorises this host and checkout.
    - The daemon's own token resolves and exports before any spawn-capable machinery comes up, so
      no routine, hook, or subprocess this process starts ever runs under the machine's ambient
      login instead of the daemon's own token.
    - `daemon.run_here` authorisation is re-checked at the start of every pass; losing it stops
      the daemon before the repository is driven again.
    - A halt present on disk at the end of a pass is in the metrics exposition before that pass
      sleeps, together with the queue, token, job, and incident gauges — never deferred to the
      next iteration.
    - Once a halt is recorded in persisted state, a later halt never overwrites it; the first halt's
      attribution stands until an operator clears it via `/lazy-runtime.recover`.
    - The filtered git-hook directory is rebuilt whenever the configured allow-list changes, an allowed hook
      appears or disappears in the operator's hook directory, or `core.hooksPath` names a different directory.
    - The git index is reset only when every staged path's worktree file is byte-identical to its `HEAD`
      version; genuinely staged content is never discarded and the worktree is never modified by that repair.

  Notes:
    - The daemon's token and its git hook allow-list are both re-read at the start of every pass,
      so a rotated token or an edited allow-list reaches a daemon that runs for days without a
      restart; the filtered hook directory is also rebuilt when an allowed hook file appears or
      disappears in the operator's hook directory, or when `core.hooksPath` now names a different
      directory.
    - `daemon.run_here` authorisation is checked once at startup and again at the start of every
      loop pass; losing it while the daemon is already running stops the daemon with `SystemExit`
      before the repository is driven again. A failure to read the settings file during that
      re-check is not treated as a lost authorisation — the daemon keeps running under the
      authorisation already granted and records a `daemon_error` incident instead.
    - Each `daemon_error` incident is keyed `daemon:<repo>/<cause>`, one per cause, and closes as `auto_recovered`
      when its step succeeds again: `dropbox_denied` and `run_here_denied` once their gates pass,
      `startup_exception` once startup came through, and `loop_tail_exception` after a loop tail that came through.
    - Every pass ends by publishing the on-disk halt state and the disk-derived gauges, so a halt
      a worker raised in its own process reaches the dashboard on the pass that announces it.
    - When the daemon is halted, the loop sleeps for the polling interval directly to avoid a tight
      CPU loop driven by stale `last_run` timestamps — except a `rate_limit` halt, which instead
      sleeps `min(max(resets_at - now, polling_interval_sec), 3600)` so it wakes close to its own
      window reopening; any halted pass ends its sleep within one polling interval once the halt is lifted.
    - The signal handlers set a stop flag that ends the loop after the current iteration completes.
    - A unit sync put off while a job was running is started near the top of a loop pass; one that stops this
      daemon ends the loop before any routine of that pass runs.
    - When the daemon's own loaded source changes (detected by a stable two-read fingerprint), or a
      newer version of the plugin appears in the plugin cache, the process restarts at the iteration
      boundary so it picks up the new code — skipped while any other halt is active, but not for a
      `rate_limit` halt, which lifts itself and would otherwise hold the daemon on stale code for up
      to seven days.

  Args:
    repo_root: Absolute path to the repository the daemon should drive.

  Raises:
    SystemExit: When the resolved checkout path lies inside a Dropbox folder, checked first at startup,
      or when `daemon.run_here` does not designate this host and checkout as the pair that
      drives this repository — checked once at startup and again at the start of every loop pass,
      so losing authorisation while the daemon is running stops it before the next pass drives the
      repository again — or when `daemon.token_env` is absent or blank, or the variable it names
      resolves to no value in either the environment or the env file.
  """
  # The daemon's own git calls and everything it spawns run with optional locks off: a
  # background `git status` otherwise rewrites the shared `.git/index` on nearly every run,
  # and each rewrite is one more chance for a cloud-sync client to race the rename and
  # resurrect a stale index. `setdefault`, so a unit-level override stays authoritative.
  # waiver: environment-variable name, not a domain key
  os.environ.setdefault("GIT_OPTIONAL_LOCKS", "0")

  # every loop-tail settings read resolves against this one path
  settings_path = repo_root / SettingsFile.REL

  # The loop's own termination signal, set by either signal so the current iteration still
  # finishes. An Event rather than a bare flag: the loop tail waits on it instead of sleeping,
  # so a stop lands immediately even mid-way through a rate-limit halt's hour-long wait —
  # a bare `time.sleep` resumes after EINTR (PEP 475) and would hold SIGTERM until it ran out.
  _STOP_EVENT.clear()
  signal.signal(signal.SIGTERM, lambda *_: _STOP_EVENT.set())
  signal.signal(signal.SIGINT, lambda *_: _STOP_EVENT.set())

  # a startup failure (metrics bring-up, fingerprint snapshot, settings migration) must leave a
  # ledger trace rather than a silent dead daemon; the iteration body is guarded separately
  try:

    # Contract:
    # A checkout whose resolved path lies inside a Dropbox folder MUST be refused before any
    # other startup step — before the `daemon.run_here` authorisation check, before token
    # resolution, and before metrics bring-up. The refusal holds even when `daemon.run_here`
    # authorises this host and checkout.

    # a checkout inside a Dropbox folder receives bytes from other machines outside git — refused
    # before any other gate, whatever run_here grants
    _gate_dropbox(repo_root)
    _settle_daemon_cause(repo_root, _CAUSE_DROPBOX_DENIED)

    # the gate is the only thing standing between this checkout and a second daemon driving it from
    # elsewhere, so it is answered before the metrics port is claimed. Inside the startup guard because
    # it reads the settings file: an unparseable one must land in the ledger like any other startup
    # failure, rather than killing the process with a bare traceback
    _gate_run_here(repo_root)
    _settle_daemon_cause(repo_root, _CAUSE_RUN_HERE_DENIED)

    # Contract:
    # `resolve_daemon_token` MUST resolve and export the daemon's token before any spawn-capable
    # machinery comes up; no routine, hook, or subprocess this process starts may ever run under
    # the machine's ambient login instead of the daemon's own token.

    # the explicit-token gate stands right after the host gate: a daemon must never spend
    # under the machine's ambient login, so the token resolves (and exports) before any
    # spawn-capable machinery comes up
    resolve_daemon_token(settings_path)

    # the hook filter is pinned before anything else touches git: from here on every git call this
    # process makes — and every one its routines make — reads hooks from the vetted directory only
    applied_hooks = _refresh_hook_filter(repo_root, settings_path, None)

    # metrics come up only once the git surface is settled
    _init_metrics_if_enabled(repo_root)

    # snapshot the daemon's own loaded source so a later in-place update triggers a clean restart at an
    # iteration boundary; `has_changed()` only fires once a change is stable across two consecutive reads
    fp = CodeFingerprint(roots = _plugin_roots())
    fp.snapshot()

    # refuse to drive a shared inbox — a second daemon on it duplicates every import. Inside the
    # startup guard because it reads the settings of every OTHER checkout registered on this host:
    # a neighbour's unreadable file must land in the ledger, never kill this process before the
    # supervisor's restart policy turns it into a silent crash loop.
    _halt_on_inbox_collision(repo_root)
  except Exception as e:
    _record_daemon_error(repo_root, _CAUSE_STARTUP_EXCEPTION, e)
    raise

  # a startup that came through settles the incident an earlier failed one opened
  _settle_daemon_cause(repo_root, _CAUSE_STARTUP_EXCEPTION)

  # halt-announce cursor: the halted_since value already reported, None while running
  announced_halt_since = None

  # pause-announce cursor: whether the pause already reported, so each transition logs once
  announced_paused = False

  # the unusable polling-interval values already reported, so each one logs once for this run
  polling_reported: set[str] = set()

  # keep serving ticks until a stop is requested; nothing below may take the process down
  while not _STOP_EVENT.is_set():
    # every pass starts with no failure of its own recorded
    _PASS_DAEMON_CAUSES.pop(repo_root, None)

    # Contract:
    # `daemon.run_here` authorisation is re-checked at the start of every pass; losing it stops
    # the daemon with SystemExit before the repository is driven again. A failure to read the
    # settings file during that check is not a revocation: the daemon keeps running on the
    # authorisation already granted and records a daemon_error instead.

    # authorisation is re-checked every pass: a daemon whose host or checkout was dropped from
    # `daemon.run_here` stops here, before driving the repository once more
    _regate_run_here(repo_root)

    # no job of this daemon runs between two passes, so a unit change put off for one is made here
    if apply_pending_reload(repo_root) and _STOP_EVENT.is_set():
      break

    # Contract:
    # The daemon's filtered git-hook directory MUST be rebuilt whenever the configured allow-list
    # changes, an allowed hook appears or disappears in the operator's hook directory, or
    # `core.hooksPath` names a different directory.

    # the token and the hook allow-list are re-read every pass, so a rotated token or an edited
    # allow-list reaches a daemon that runs for days without a restart
    _refresh_daemon_token(repo_root, settings_path)
    applied_hooks = _refresh_hook_filter(repo_root, settings_path, applied_hooks)

    # Contract:
    # Once a halt is recorded in persisted state, a later halt MUST NEVER overwrite it; the first halt's
    # attribution stands until an operator clears it via `/lazy-runtime.recover`.

    # Contract:
    # The daemon MUST reset the git index only when every staged path's worktree file is byte-identical
    # to its `HEAD` version; genuinely staged content is never discarded and the worktree is never
    # modified by that repair.

    # one guarded pass over the routines and the pump
    _run_iteration_guarded(repo_root)
    # the loop tail is guarded too: a failure there lands in the ledger and falls back to a safe sleep
    sleep_s: float = 5.0   # safe default when the tail blows up
    # the halt the pass ends under, when its sleep must end as soon as that halt is lifted
    waited_halt: dict | None = None
    try:
      # restart boundary — after the iteration completed and any commit landed. Two independent
      # triggers: the loaded daemon source no longer matches disk (source checkout), or a newer
      # version of this plugin is cached than the one the process started from (cache install — the
      # update lands in a fresh directory, so the fingerprint sees no byte change). Skip while halted
      # so a restart never masks a halt the operator still needs to see and recover from — except a
      # rate-limit halt, which lifts itself, survives the restart via state.json, and burns no
      # tokens restarting; skipping there would hold the daemon on stale code for up to seven days.
      # A deleted interpreter restarts even while halted: the halt survives in state.json, and a
      # process that can no longer import anything cannot recover from any halt on its own.
      if _is_interpreter_gone():
        try:
          _log_routine_result(repo_root, {
            TickResultKey.NAME: "_self_restart", TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: 0.0,
            "message": f"restart: interpreter stdlib deleted ({Path(os.__file__).parent})",
          })
        finally:
          _restart_in_place()
      restart_halt = runtime_state.load(repo_root).get(StateKey.DAEMON_HALTED)
      if not restart_halt or restart_halt.get(HaltKey.REASON) == HaltReason.RATE_LIMIT:
        newer_runner = _newer_core_runner(repo_root)
        if newer_runner is not None or fp.has_changed():
          _log_routine_result(repo_root, {
            TickResultKey.NAME: "_self_restart", TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: 0.0,
            "message": (
              f"restart: newer cached version {newer_runner.parents[1].name}"
              if newer_runner is not None else "restart: own code changed"
            ),
          })
          _restart_in_place(newer_runner)

      # compute sleep based on latest cfg + last_run state
      daemon = load_section(settings_path, SettingsKey.DAEMON)
      polling = _resolve_polling_interval(
        repo_root, daemon.get(DaemonKey.POLLING_INTERVAL_SEC), polling_reported,
      )
      state = runtime_state.load(repo_root)
      tail_halt = state.get(StateKey.DAEMON_HALTED)

      # announce a pause transition exactly once each way — the paused iterations are
      # otherwise indistinguishable from a hang; the semaphore is the operator's local file,
      # so no settings or commits are involved
      paused = (repo_root / RuntimeFile.PAUSE).exists()
      if paused != announced_paused:
        message = (
            f"daemon paused — semaphore {RuntimeFile.PAUSE} present" if paused
            else "daemon resumed — pause semaphore removed"
        )
        sys.stderr.write(message + "\n")
        _log_routine_result(repo_root, {
          TickResultKey.NAME: "_daemon_pause", TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: 0.0,
          "message": message,
        })
        announced_paused = paused

      # announce a halt exactly once per halt (and its lifting once), on the daemon's own
      # terminal and in the journal — the sleep below is otherwise indistinguishable from a hang
      halt_since = (tail_halt or {}).get(HaltKey.HALTED_SINCE)
      if halt_since != announced_halt_since:
        if tail_halt:
          reason = tail_halt.get(HaltKey.REASON)
          resets = tail_halt.get(HaltKey.RESETS_AT)
          until = "operator recovery"
          if isinstance(resets, (int, float)):
            # a reset no date can hold is shown as the raw number rather than killing the loop
            until = (
              datetime.fromtimestamp(float(resets), tz = UTC).strftime("%Y-%m-%d %H:%M UTC") if is_date(resets)
              else str(resets)
            )
          sys.stderr.write(HALT_ANNOUNCE_TEMPLATE.format(reason = reason, until = until))
          _log_routine_result(repo_root, {
            TickResultKey.NAME: "_daemon_halt", TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: 0.0,
            "message": f"halted ({reason}) until {until}",
          })
        else:
          # waiver: operator-facing stderr line printed at this one site, not a keyed value
          sys.stderr.write("daemon halt lifted — routines resume\n")
          _log_routine_result(repo_root, {
            TickResultKey.NAME: "_daemon_halt", TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: 0.0,
            "message": "halt lifted",
          })
        announced_halt_since = halt_since

      # Contract:
      # A halt present on disk at the end of a pass is in the exposition before that pass sleeps,
      # and so are the disk-derived gauges — the pass that announces a halt publishes it, never
      # the iteration after, which a rate-limit window pushes up to an hour away.

      # the halt is raised by a worker, in its own process, so nothing in this process has seen
      # it yet; the tail publishes it beside the journal line, with the queue and journal gauges
      # that keep changing while the daemon waits
      _reconcile_halt_metric(state)
      _refresh_disk_gauges(repo_root)

      # how long this pass sleeps depends on why nothing was dispatched
      if paused:
        # a paused iteration returns immediately without touching `last_run`, so `compute_sleep`
        # would spin; idle at the polling floor until the operator removes the semaphore
        sleep_s = polling
      elif tail_halt:
        # when halted, `run_iteration` returns immediately without touching `last_run`;
        # `compute_sleep` would otherwise see stale last_run timestamps + short intervals → return 0
        # → tight CPU loop. Sleep the polling floor directly so a halted daemon idles cleanly until
        # the operator runs /lazy-runtime.recover.
        sleep_s = polling
        waited_halt = tail_halt

        # A rate-limit halt sleeps toward its own reopening instead: on `polling_interval_sec: 5` a
        # seven-day window would otherwise cost ~250k wakeups of pure git sync. The hourly cap keeps
        # config edits and self-update lagging by at most an hour; a manual resume ends the wait sooner.
        if tail_halt.get(HaltKey.REASON) == HaltReason.RATE_LIMIT:
          resets = tail_halt.get(HaltKey.RESETS_AT)
          # sleep toward a reset that names a date, never below the polling floor nor past the hourly cap
          if isinstance(resets, (int, float)) and is_date(resets):
            # waiver: inline numeric literal — the one-hour cap documented above
            sleep_s = min(max(float(resets) - time.time(), polling), 3600)
      else:
        registry = load_section(settings_path, SettingsKey.ROUTINES)
        registry.pop(SettingsKey.VERSION, None)
        last_run = state.get(StateKey.LAST_RUN, {})

        # a routine left out for its provider never advances its last run, so it would look overdue forever
        sleep_s = compute_sleep(
          time_until_next_due(time.time(), list_runnable_routines(repo_root, registry), last_run),
          polling,
        )

      # a tail that came through settles the incident an earlier failed tail opened
      _settle_daemon_cause(repo_root, _CAUSE_LOOP_TAIL_EXCEPTION)
    # waiver: explicit SystemExit re-raise documents/guards propagation ahead of the broad `except Exception` below
    except SystemExit:  # pylint: disable=try-except-raise
      # _restart_in_place raises SystemExit under a supervisor; it propagates so the supervisor relaunches
      raise
    # a loop-tail exception lands in the ledger and the loop falls back to the safe-default sleep
    except Exception as e:
      _record_daemon_error(repo_root, _CAUSE_LOOP_TAIL_EXCEPTION, e)

    # The wait sits outside the guard, so every iteration idles exactly once whether or not its
    # tail succeeded. Waiting on the stop event rather than sleeping keeps shutdown immediate: a
    # signal sets the event and the wait returns at once, however long the halt wanted to idle.
    # A halted pass waits in polling slices instead, so an operator's resume lands within one slice.
    if waited_halt is not None:
      wait_out_halt(repo_root, sleep_s, polling, waited_halt.get(HaltKey.HALTED_SINCE))
    else:
      _STOP_EVENT.wait(sleep_s)


def _git_halt_reason(error: Exception) -> str:
  """
  Name the halt reason a failed git sync step records.

  Args:
    error: The exception that escaped `_git_pre` or `_git_post`.

  Returns:
    `HaltReason.GIT_REMOTE_UNAVAILABLE` only when the failure is a git invocation whose stderr
    names an unreachable remote; `HaltReason.GIT_LOCAL_FAILED` for everything else — a halt over
    a local failure must not send recovery after a remote that was never involved.
  """

  # Domain(runtime.git-safety):
  # # Transport failure versus a computed answer
  # A failed git command against the remote is read two different ways depending on what its
  # error text actually says. When the failure carries a transport, DNS, or SSH marker, the
  # remote itself never answered — the command is retried with backoff, because retrying can
  # only help a connection that eventually comes back. Every other failure is an answer the
  # remote computed on purpose — a non-fast-forward rejection, a missing ref, a permission
  # refusal — and it surfaces immediately, since retrying a deliberate refusal only wastes the
  # backoff window. A remote that stays unreachable through the whole backoff window escalates to
  # a halt naming the remote as unavailable, kept apart from a halt over a local failure so
  # recovery is never pointed at a transport that was never involved.

  if isinstance(error, subprocess.CalledProcessError) and _is_transport_failure(error):
    return HaltReason.GIT_REMOTE_UNAVAILABLE
  return HaltReason.GIT_LOCAL_FAILED


def _is_lock_contention(error: subprocess.CalledProcessError) -> bool:
  """
  Decide whether a failed local git invocation lost a race for the shared index lock.

  Args:
    error: The failure raised by the git subprocess.

  Returns:
    `True` when stderr names a held `index.lock` — a transient another writer of the same
    checkout (an expert job committing) releases momentarily; `False` for every failure git
    computed as an answer, which a retry could only repeat.
  """
  # waiver: codec error mode literal — subprocess stderr decode, same idiom as _is_transport_failure
  stderr = (error.stderr or b"").decode(errors = "replace")
  return _GIT_LOCK_PATH_MARKER in stderr and any(m in stderr for m in _GIT_LOCK_CREATE_MARKERS)


def _run_git(repo_root: Path, args: list[str]) -> None:
  """
  Run a git command in the daemon repository and surface its stderr on failure.

  A failure that lost a race for the shared `.git/index.lock` is retried after a short backoff;
  every other failure surfaces on the first attempt.

  Args:
    repo_root: Absolute path to the repository the git command targets.
    args: Argument vector passed to the `git` executable (without the leading `git` token).

  Raises:
    subprocess.CalledProcessError: When the git invocation exits non-zero past the lock retries.
      Stderr is written to the daemon's standard error stream before the exception propagates.
  """
  for backoff in ( *LOCAL_LOCK_RETRY_BACKOFF_SEC, None ):
    try:
      subprocess.run([ "git", *args ], cwd = repo_root, check = True, capture_output = True)
      return
    except subprocess.CalledProcessError as e:
      # guard: only a held index lock earns another attempt — computed answers surface at once
      if backoff is None or not _is_lock_contention(e):
        # waiver: stdlib decode-error mode, not a domain constant
        stderr_text = e.stderr.decode("utf-8", errors = "replace")
        sys.stderr.write(f"git {' '.join(args)} failed:\n{stderr_text}\n")
        raise
      time.sleep(backoff)


def _is_transport_failure(error: subprocess.CalledProcessError) -> bool:
  """
  Decide whether a failed git invocation could not reach the remote at all.

  Args:
    error: The exception raised by the failed git invocation.

  Returns:
    True when stderr carries a transport / DNS / SSH marker, meaning the failure says nothing about
    the repository state and is worth retrying. False for every answer a reachable remote computed
    (non-fast-forward rejection, missing ref, permission denied), which must surface immediately.
  """
  raw = error.stderr or b""
  # waiver: stdlib decode-error mode, not a domain constant
  text = raw.decode(errors = "replace") if isinstance(raw, bytes) else str(raw)
  lowered = text.lower()
  return any(marker in lowered for marker in _GIT_TRANSPORT_MARKERS)


def _run_git_remote(repo_root: Path, args: list[str]) -> None:
  """
  Run a remote-touching git command, retrying with backoff while the remote looks unreachable.

  A single packet-loss moment used to halt the whole daemon loop until an operator or the hourly
  doctor cleared it. Retrying the reachability class only keeps that halt for remotes that are
  genuinely down: any failure the remote itself computed propagates on the first attempt, so the
  caller's own race handling and the divergence halt keep their current timing.

  Args:
    repo_root: Absolute path to the repository the git command targets.
    args: Argument vector passed to the `git` executable (without the leading `git` token).

  Raises:
    subprocess.CalledProcessError: When the command fails for a non-transport reason, or when every
      retry is exhausted with the remote still unreachable.
  """
  slept = 0.0
  for delay in REMOTE_RETRY_BACKOFF_SEC:
    try:
      _run_git(repo_root, args)
    except subprocess.CalledProcessError as e:
      # guard: the remote answered — this is not a blip and must not be retried
      if not _is_transport_failure(e):
        raise
      sys.stderr.write(f"git {' '.join(args)}: remote unreachable, retrying in {delay}s\n")
      time.sleep(delay)
      slept += delay
      continue

    # a retry that had to sleep is reported; a first-attempt success has nothing to report
    if slept:
      _log_routine_result(repo_root, {
        TickResultKey.NAME: "_git_remote_retry", TickResultKey.EXIT: 0,
        TickResultKey.DURATION_SEC: slept,
        TickResultKey.NOTE: f"git {' '.join(args)} recovered after {slept}s of transient failure",
      })
    return

  # Final attempt: whatever it raises is the failure the caller sees.
  _run_git(repo_root, args)


def _run_git_capture(
  repo_root: Path,
  args: list[str],
  # waiver: stdlib decode-error mode, not a domain constant
  errors: str = "replace",
  *,
  raw: bool = False,
) -> str:
  """
  Run a git command in the daemon repository and return its standard output.

  Used for git plumbing queries the daemon needs: a scalar answer such as a sha (`rev-parse`, `merge-base`) or a
  branch name (`rev-parse --abbrev-ref`), or a NUL-separated path list read unstripped.

  Args:
    repo_root: Absolute path to the repository the git command targets.
    args: Argument vector passed to the `git` executable (without the leading `git` token).
    errors: How undecodable bytes in the output are decoded; they are replaced by default, and the caller that
      reads paths asks for surrogate escapes so every byte of a name survives.
    raw: When `True`, the output is returned exactly as git wrote it, with no whitespace removed.

  Returns:
    The command's standard output, with leading and trailing whitespace removed unless `raw` is set.

  Raises:
    subprocess.CalledProcessError: When the git invocation exits non-zero.
  """
  # run git, capture its output as bytes and decode it under the caller's decode-error mode
  proc = subprocess.run([ "git", *args ], cwd = repo_root, check = True, capture_output = True)
  output = proc.stdout.decode("utf-8", errors = errors)

  # a path list keeps every byte of its names, so only a scalar answer is stripped
  return output if raw else output.strip()


def _repair_lagging_index(repo_root: Path) -> None:
  """
  Repair a git index that lagged behind a fast-forward pull, when the repair is provably lossless.

  A fast-forward that races another writer of the shared `.git/index` can leave the index holding
  pre-pull entries while `HEAD` and the worktree already carry the pulled state — `git status` then
  shows phantom staged content nobody staged. The repair runs only under the proven lag signature:
  every staged path's worktree file is identical to its `HEAD` version, so rebuilding the index from
  `HEAD` discards nothing. Any real worktree divergence leaves the index untouched for the operator,
  and the worktree itself is never modified.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
  """

  # staged entries as git reports them — an empty index means the fast-forward landed intact
  # the names are read NUL-delimited, unquoted and byte-safe, so each one names its file exactly
  staged = _run_git_capture(
    repo_root, [ "diff", "--cached", "--name-only", "-z" ],
    # waiver: stdlib decode-error mode, not a domain constant
    errors = "surrogateescape",
    raw = True,
  )
  paths = [ name for name in staged.split("\0") if name ]

  # guard: index clean — nothing lagged
  if not paths:
    return

  # probe the lag signature: the worktree must match HEAD on every staged path, each name taken
  # literally so a glob character in it cannot match another file
  probe = subprocess.run(
    [ "git", "--literal-pathspecs", "diff", "--quiet", "HEAD", "--", *paths ],
    cwd = repo_root, check = False, capture_output = True, text = True, encoding = "utf-8",
    # waiver: stdlib decode-error mode, not a domain constant
    errors = "replace",
  )

  # guard: real worktree divergence — parked operator content, never reset it
  if probe.returncode != 0:
    return

  # signature proven: rebuild the index from HEAD (worktree untouched) and journal the repair
  _run_git(repo_root, [ "reset", "-q" ])
  _log_routine_result(repo_root, {
    TickResultKey.NAME: "_git_pre", TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: 0.0,
    TickResultKey.NOTE: f"lagging index after ff-pull repaired via git reset ({len(paths)} paths)",
  })


def _git_pre(repo_root: Path, git_cfg: dict | None) -> bool:
  """
  Perform the daemon's pre-iteration git synchronization.

  Checks out the operator's base branch without resetting it, then optionally fast-forwards from the
  remote when settings request pull or pull/push. Divergent histories are reported to the caller when the
  daemon publishes, and are an error when it does not. The remote-touching commands absorb a transient
  unreachable remote; only a remote down for the whole backoff window reaches the caller as a failure. A commit that
  tracks a file rights are read from is neither checked out nor pulled.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    git_cfg: Sub-section of `daemon.git` from `lazy.settings.json`, or `None` to disable sync.

  Returns:
    `True` when histories diverged and the unpublished local commits still have to move onto the remote's tip.
    `False` when local needs nothing more.

  Raises:
    GitPullDivergedError: When local `HEAD` and `origin/<base_branch>` have diverged and the settings let the
      daemon pull but not push.
    RightsFileCommitError: When `HEAD`, the commit a checkout of the base branch would take, or, with remote sync on
      and the two sides apart, origin's tip or an unpublished commit tracks a file rights are read from.
    subprocess.CalledProcessError: When an underlying git invocation fails for any other reason.
  """
  # heal a sync-displaced index first — a resurrected pre-commit index would otherwise read
  # as staged content through the whole flow below; the guard is a no-op when nothing happened
  report = index_guard.guard_index(repo_root)
  # waiver: report keys are index_guard's own JSON contract, not this module's constants
  if report.get("restored") or report.get("removed"):
    _log_routine_result(repo_root, {
      TickResultKey.NAME: "_git_pre", TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: 0.0,
      # waiver: report keys are index_guard's own JSON contract, not this module's constants
      TickResultKey.NOTE: f"index-guard: restored={report['restored']} removed={report['removed']}",
    })

  # guard: git sync disabled
  if not git_cfg:
    return False
  base_branch = git_cfg[GitConfigKey.BASE_BRANCH]

  # guard: leaving a commit that tracks a file rights are read from would delete the operator's own
  # waiver: git CLI vocabulary, not a domain constant
  refuse_rights_files(repo_root, "HEAD")

  # move to the operator's base branch — plain checkout, never `-B`: the daemon rides the branch and
  # must not reset it to HEAD; operator commits arrive via the ff-pull below. A no-op checkout still
  # appends a reflog line to .git/logs/HEAD on every tick, and under a file-sync service that growth
  # costs gigabytes per day.
  # opt: checkout skipped when already on the branch — valid while rev-parse --abbrev-ref HEAD names the target
  if _run_git_capture(repo_root, [ "rev-parse", "--abbrev-ref", "HEAD" ]) != base_branch:
    refuse_rights_files(repo_root, _find_checkout_source(repo_root, base_branch))
    _run_git(repo_root, [ "checkout", base_branch ])

  # guard: remote sync not requested
  if git_cfg.get(GitConfigKey.REMOTE_SYNC) not in ( "pull", "pull_push" ):
    return False
  _run_git_remote(repo_root, [ "fetch", "origin", base_branch ])
  local = _run_git_capture(repo_root, [ "rev-parse", "HEAD" ])
  remote = _run_git_capture(repo_root, [ "rev-parse", f"origin/{base_branch}" ])

  # local and remote already in sync leave nothing to do
  if local == remote:
    return False

  # guard: neither origin's tip nor a commit waiting to be published may bring in a file rights are read from
  refuse_rights_files(repo_root, remote, *_query_unpublished(repo_root, remote))
  base = _run_git_capture(repo_root, [ "merge-base", "HEAD", remote ])

  # local is an ancestor of remote → a fast-forward is safe (operator pushed ahead); it goes to the very commit
  # judged above, never to one that reached origin since
  if base == local:
    _run_git(repo_root, [ "merge", "--ff-only", remote ])
    _repair_lagging_index(repo_root)
    return False

  # remote is an ancestor of local — nothing to pull; the unpushed routine commits from a prior
  # tick are _git_post's to push
  if base == remote:
    return False

  # guard: histories diverged and this daemon never pushes, so no step of its own would publish a replay
  # waiver: daemon error/trigger token, not an internal key
  if git_cfg.get(GitConfigKey.REMOTE_SYNC) != "pull_push":
    raise GitPullDivergedError(
      f"local HEAD {local[:8]} and origin/{base_branch} {remote[:8]} have diverged"
    )

  # an earlier pass committed without publishing (the daemon restarted in between) and origin moved on;
  # whether the commits may be moved now is the caller's to decide
  return True


def _find_checkout_source(repo_root: Path, branch: str) -> str:
  """
  Name the ref a checkout of the branch takes its commit from.

  Args:
    repo_root: Repository root.
    branch: Branch name.

  Returns:
    The local branch ref when the branch exists, else the remote tracking ref of origin.
  """

  # git makes a branch it does not have yet from the remote's
  local = f"refs/heads/{branch}"
  try:
    # waiver: git CLI vocabulary, not a domain constant
    _run_git_capture(repo_root, [ "rev-parse", "--verify", "--quiet", local ])
  except subprocess.CalledProcessError:
    return f"refs/remotes/origin/{branch}"
  return local


def _query_unpublished(repo_root: Path, remote: str) -> list[str]:
  """
  List the commits of the checkout that the remote's commit does not reach.

  Args:
    repo_root: Repository root.
    remote: Commit of the remote branch.

  Returns:
    The commit hashes, newest first.

  Raises:
    subprocess.CalledProcessError: If git cannot read either side.
  """

  # waiver: git CLI vocabulary, not a domain constant
  return _run_git_capture(repo_root, [ "rev-list", f"{remote}..HEAD" ]).split()


def _report_rights_commit(repo_root: Path, error: RightsFileCommitError) -> None:
  """
  Open the incident of a commit the checkout must not take or publish.

  The same commit and path are reported once while the incident waits. The cause is kept from being closed later in
  the same pass.

  Args:
    repo_root: Repository root.
    error: Refusal naming the commit and the path.
  """

  # Domain(runtime.git-safety):
  # # The daemon works on beside a refused commit
  # A commit refused for tracking a file rights are read from halts nothing. The checkout stays where it is, routines
  # keep running on it, and nothing is taken from the remote or published, a commit a routine makes meanwhile
  # included. One incident names the commit and the path and stands for as long as the refusal does.
  # The refusal ends on the first pass that finds no such file tracked by the commits it judges. A removal pushed on
  # top clears a bad tip of the remote. A bad commit of the checkout that was never published stays refused even with
  # a removal on top of it, until the operator rewrites it or publishes it himself.

  key = _daemon_incident_key(repo_root, _CAUSE_RIGHTS_FILE)
  _note_daemon_cause(repo_root, _CAUSE_RIGHTS_FILE)

  # guard: this commit is reported already, and one report stands until the checkout may move again
  if any(row[IncidentKey.INCIDENT] == key and str(error) in str(row[IncidentKey.REPORTED_DETAIL])
         for row in _read_waiting_incidents(repo_root)):
    return
  error_ledger.record(repo_root, {
    IncidentKey.INCIDENT: key, IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.DAEMON_ERROR, IncidentKey.SEVERITY: IncidentSeverity.CRIT,
    IncidentKey.CAUSE: _CAUSE_RIGHTS_FILE, IncidentKey.ACTOR: IncidentActor.DAEMON,
    IncidentKey.DETAIL: (f"{error}. The daemon takes and publishes no commits until git no longer tracks it: "
                         f"`git rm --cached {error.path}`, commit, push"),
  })


def _replay_unpublished(repo_root: Path, git_cfg: dict, *, allowed: bool) -> bool:
  """
  Move the commits an earlier pass left unpublished onto origin's tip, when nothing forbids touching them.

  Notes:
    - A real conflict discards the commits exactly as a post-tick publish does (see `_replay_onto_origin`), and
      local is then on origin's tip.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    git_cfg: Sub-section of `daemon.git` from `lazy.settings.json`.
    allowed: Whether this pass may move or discard local commits at all.

  Returns:
    `True` when local no longer diverges from origin. `False` when the commits were left as they stand: the pass
    may not touch them, a tracked file carries an uncommitted change, or a forbidden commit may be among them.

  Raises:
    GitRebaseNotStartedError: When the commits can be neither replayed nor discarded; they stay local.
    RightsFileCommitError: When origin's tip tracks a file rights are read from; the commits stay local.
    subprocess.CalledProcessError: When an underlying git invocation fails for any other reason.
  """

  # Domain(runtime.git-safety):
  # # When unpublished commits wait instead of being replayed
  # Replaying the daemon's unpublished commits may end in discarding them, so at the start of a cycle
  # it happens only when nobody else has a say in them. While a halt stands, an operator has been told
  # that the commits are still there and may be deciding what to do with them. A cycle run by hand
  # promises to leave its commits local. An uncommitted change to a tracked file is somebody's work in
  # progress. A commit by a job that had no right to commit waits for the operator's verdict. In each
  # of these cases the commits stay exactly where they are, the cycle goes on with them without
  # publishing anything and without a halt of its own, and a later cycle replays them once the reason
  # is gone. A tree nobody could read, or one with more uncommitted entries than the check lists, counts
  # as holding such a change. An untracked file does not hold the replay: when it is in the way, git stops
  # and the commits are kept.

  # guard: a halt waits for the operator, or a manual tick runs, and neither may move a local commit
  if not allowed:
    return False

  # guard: somebody is mid-edit on a tracked file, or the tree could not be read; the replay waits. Only an
  # untracked entry is passed over: git stops at one that is in the way, and the commits are kept
  # waiver: git CLI vocabulary, not a domain constant
  if any(not line.startswith("??") for line in check_working_tree(repo_root) or []):
    return False

  # guard: a conflict discards local commits, so none is touched while a barred job's commit may be among them
  # waiver: daemon error/trigger token, not an internal key
  if _is_publish_held(repo_root, None, triggered_by = "_git_pre"):
    return False

  # replayed or discarded, local now stands on origin's tip; the replayed commits are _git_post's to push
  # waiver: daemon error/trigger token, not an internal key
  _replay_onto_origin(repo_root, git_cfg[GitConfigKey.BASE_BRANCH], triggered_by = "_git_pre")
  return True


def _adopt_raised_halt(repo_root: Path, state: dict) -> dict | None:
  """
  Bring a halt written to disk since the state was loaded into the in-memory state.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    state: In-memory copy of the daemon's persisted state; gains the halt block when one stands on disk.

  Returns:
    The halt block that stands now, or `None` when no halt stands.
  """
  # the judgement of a barred job's commit writes its halt straight to disk
  if (halt := runtime_state.get_halted(repo_root)) is not None:
    state[StateKey.DAEMON_HALTED] = halt
  return state.get(StateKey.DAEMON_HALTED)


def _run_post_push_hook(repo_root: Path, git_cfg: dict, branch: str, old_sha: str) -> None:
  """
  Run the operator's post-push hook after a push that advanced the remote, isolated from daemon health.

  The `daemon.git.post_push_hook` shell command, which counts from `.claude/lazy.settings.local.json` alone,
  receives the push context through `LAZY_PUSH_*` environment variables. Every failure mode — non-zero exit,
  timeout, spawn error — is caught and logged as a journal record; nothing propagates to the caller.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    git_cfg: The merged `daemon.git` block; the hook command in it comes from the local overlay alone.
    branch: The branch that was just pushed.
    old_sha: The `origin/<branch>` tip observed before the push.
  """
  cmd = git_cfg.get(GitConfigKey.POST_PUSH_HOOK)

  # guard: hook not configured
  if not cmd:
    return
  # waiver: blanket except is the isolation contract — the hook must never affect daemon health
  try:
    timeout = max(1, int(git_cfg.get(GitConfigKey.POST_PUSH_TIMEOUT_SEC, DEFAULT_POST_PUSH_TIMEOUT_SEC)))
    new_sha = _run_git_capture(repo_root, [ "rev-parse", "HEAD" ])

    # the operator's own script is handed the operator's own hook configuration: the daemon's
    # filter governs what the daemon runs, never what an operator-supplied command sees
    env = {
      **strip_hooks_path(dict(os.environ)),
      "LAZY_PUSH_REPO": str(repo_root),
      "LAZY_PUSH_BRANCH": branch,
      "LAZY_PUSH_REMOTE": "origin",
      "LAZY_PUSH_OLD_SHA": old_sha,
      "LAZY_PUSH_NEW_SHA": new_sha,
    }
    proc = subprocess.run(
      [ "sh", "-c", cmd ], cwd = repo_root, env = env, timeout = timeout,
      check = False, stdout = subprocess.DEVNULL, stderr = subprocess.DEVNULL,
    )

    # a failed hook is journalled for visibility only — no incident, no halt
    if proc.returncode != 0:
      _log_routine_result(repo_root, {
        TickResultKey.NAME: "_post_push_hook", TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: 0.0,
        TickResultKey.ERROR: f"post-push hook exited {proc.returncode}",
      })
  except Exception as exc:
    _log_routine_result(repo_root, {
      TickResultKey.NAME: "_post_push_hook", TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: 0.0,
      TickResultKey.ERROR: f"post-push hook failed: {exc}",
    })


def _git_post(repo_root: Path, git_cfg: dict | None) -> None:
  """
  Perform the daemon's post-iteration publish and settle the consumes it covers.

  Reads the unpushed consumes recorded since the last publish and delegates the actual publish work
  to `_publish_branch`. Once the publish succeeds, those consumes are settled; when the underlying
  publish attempt instead discards the tick because a rebase hit a real content conflict, the
  recorded consumes are rolled back and the affected git-watch cursors are rewound rather than
  settled, and the work simply re-runs on the next tick. A rebase that git refuses to start discards
  nothing: the exception escapes with the consumes neither settled nor rolled back.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    git_cfg: Sub-section of `daemon.git` from `lazy.settings.json`, or `None` to disable push.

  Raises:
    GitPushFailedError: When every retry attempt fails to publish the routine commit to
      `origin/<branch>`.
    GitRebaseNotStartedError: When the unpublished commits can be neither replayed onto origin nor discarded;
      they stay local.
    RightsFileCommitError: When origin's tip or an unpublished commit tracks a file rights are read from; nothing is
      published, and the consumes are neither settled nor rolled back.
    subprocess.CalledProcessError: When an underlying git invocation fails outside the rebase /
      push retry paths.
  """
  # without a publish nothing is ever discarded, so every recorded consume is final as it stands
  # waiver: daemon error/trigger token, not an internal key
  if not git_cfg or git_cfg.get(GitConfigKey.REMOTE_SYNC) != "pull_push":
    expert_runtime.settle_unpushed_consumes(repo_root, expert_runtime.read_unpushed_consumes(repo_root))
    return
  branch = git_cfg[GitConfigKey.BASE_BRANCH]

  # the consumes recorded before this publish are the ones it either settles or rolls back; a
  # consume landing while the push is in flight stays pending for the next publish
  pending = expert_runtime.read_unpushed_consumes(repo_root)

  # a discarded tick already rolled its consumes and cursors back — nothing to settle
  if not _publish_branch(repo_root, git_cfg, branch):
    return
  expert_runtime.settle_unpushed_consumes(repo_root, pending)


def _publish_branch(repo_root: Path, git_cfg: dict, branch: str) -> bool:
  """
  Fetch, compare local against origin, and publish local commits to the branch.

  Each of up to `POST_TICK_MAX_PUSH_ATTEMPTS` attempts re-fetches origin, then either finds local
  and remote already in sync, fast-forward-pushes when local is a strict descendant of origin, or
  rebases local commits onto origin when histories diverged and re-pushes the result. A push race
  (the operator pushed between the fetch and the push) retries the loop. After a push that advances
  the remote, the operator's post-push hook runs (see `_run_post_push_hook`).

  Two retry layers sit here and do not overlap: `_run_git_remote` absorbs an unreachable remote,
  while this function's own loop re-fetches after a push the remote *rejected* because the operator
  moved it. An unreachable remote leaves this loop immediately — re-fetching over a dead transport
  would only burn the remaining attempts.

  Notes:
    - When a rebase stops on a real content conflict with operator commits, the tick is discarded:
      local is hard-reset to origin, the discarded tick's consumed jobs are un-marked via
      `rollback_unpushed_consumes`, and any git-watch cursor the discarded commits had advanced
      past what origin knows is wound back via `_rewind_git_watch_cursors`.
    - When git refuses to start the rebase at all (for example an untracked file in the way),
      nothing is aborted, reset, or discarded; the daemon's commits stay local and the failure
      is raised instead of returned.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    git_cfg: Sub-section of `daemon.git` from `lazy.settings.json`.
    branch: Name of the branch being published.

  Returns:
    `True` when local ends up published, or was already in sync with origin. `False` only when the tick
    was discarded because a rebase stopped on a real content conflict with operator commits.

  Raises:
    GitPushFailedError: When every attempt is exhausted without publishing.
    GitRebaseNotStartedError: When the unpublished commits can be neither replayed onto origin nor discarded;
      its message names the cause.
    RightsFileCommitError: When the branches differ and origin's tip or an unpublished commit tracks a file rights
      are read from; nothing is rebased, discarded or pushed.
    subprocess.CalledProcessError: When an underlying git invocation fails outside the retry paths
      (for example an unreachable remote, which is not retried here since re-fetching over a dead
      transport cannot help).
  """
  # every attempt re-fetches: the operator may have moved origin since the previous one
  for _attempt in range(POST_TICK_MAX_PUSH_ATTEMPTS):
    _run_git_remote(repo_root, [ "fetch", "origin", branch ])
    local = _run_git_capture(repo_root, [ "rev-parse", "HEAD" ])
    remote = _run_git_capture(repo_root, [ "rev-parse", f"origin/{branch}" ])

    # nothing to push while local and remote agree
    if local == remote:
      return True

    # guard: a commit that tracks a file rights are read from is neither taken from origin nor sent there
    refuse_rights_files(repo_root, remote, *_query_unpublished(repo_root, remote))

    # the merge-base tells which of the three history shapes this attempt is dealing with
    base = _run_git_capture(repo_root, [ "merge-base", "HEAD", f"origin/{branch}" ])

    # local is strictly ahead of origin (no operator commits in the gap) → fast-forward push
    if base == remote:
      try:
        _run_git_remote(repo_root, [ "push", "origin", branch ])
      except subprocess.CalledProcessError as e:
        # guard: the remote stayed unreachable across every retry — re-fetching cannot help, so let
        # the caller halt instead of burning the remaining attempts on the same dead transport
        if _is_transport_failure(e):
          raise

        # race: operator pushed between our fetch and our push; retry
        continue
      _run_post_push_hook(repo_root, git_cfg, branch, old_sha = remote)
      return True

    # origin moved forward but contains nothing of ours — our local HEAD became an ancestor
    # of origin between our fetch and now; extremely unlikely but possible if another process
    # already rebased + pushed for us. Just fall through to "no work".
    if base == local:
      return True

    # histories diverged within the tick (operator pushed a commit while the routine was running);
    # a replay that conflicts discards the tick, which leaves nothing to push
    # waiver: daemon error/trigger token, not an internal key
    if not _replay_onto_origin(repo_root, branch, triggered_by = "_git_post"):
      return False

    # rebase clean — push the rebased commits
    try:
      _run_git_remote(repo_root, [ "push", "origin", branch ])
    except subprocess.CalledProcessError as e:
      # guard: unreachable remote — see the fast-forward branch above
      if _is_transport_failure(e):
        raise

      # race again: another operator push slid in between our rebase and our push; retry the whole
      # loop
      continue
    _run_post_push_hook(repo_root, git_cfg, branch, old_sha = remote)
    return True

  # every attempt was consumed without publishing — the caller turns this into a daemon halt
  raise GitPushFailedError(
    f"push to origin/{branch} failed after {POST_TICK_MAX_PUSH_ATTEMPTS} attempts"
  )


def _replay_onto_origin(repo_root: Path, branch: str, *, triggered_by: str) -> bool:
  """
  Move the unpublished local commits onto the fetched tip of origin, or discard them on a real conflict.

  Notes:
    - A discard takes every commit origin does not have, whoever authored it. The day's runtime journal first
      gets the hash of the discarded tip, the list of discarded commits and the command that restores them.
    - A discard hard-resets local to origin and un-marks the consumed jobs recorded since the last publish.
    - Both a replay and a discard wind back every git-watch cursor that sat on a local commit, so its routine
      scans again from the last commit both sides share and may see a replayed commit twice.
    - Nothing is pushed.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    branch: Name of the branch whose histories diverged.
    triggered_by: Name of the sync step the discard is journalled under.

  Returns:
    `True` when the local commits now sit on origin's tip; `False` when they were discarded because the rebase
    stopped on a real content conflict with operator commits.

  Raises:
    GitRebaseNotStartedError: When the rebase onto origin does not start, stops without a content conflict, or
      stops on a conflict whose discard cannot be journalled, or when another rebase is already underway in the
      checkout. The message carries the cause; the local commits are back where they were.
    RightsFileCommitError: When origin's tip tracks a file rights are read from; nothing is rebased or discarded.
    subprocess.CalledProcessError: When git cannot answer about the histories or fails to undo a stopped rebase.
  """

  # Domain(runtime.git-safety):
  # # Operator conflict discards the daemon's own tick
  # An operator commit may land on the branch in the same window as the daemon's own unpublished
  # commits. Publishing finds that, and so does the synchronization at the start of a cycle when the
  # daemon restarted between committing and publishing; both resolve it the same way. Replaying the
  # daemon's commits on top of the operator's is tried first, and they are published if it goes
  # cleanly. A daemon set up only to receive commits never publishes, so there the divergence stops it
  # until an operator places the local commits. When the replay fails, the two causes are told apart
  # by whether the replay stopped on content that both sides touched. If it did, that is a real
  # conflict, and it is never resolved automatically: the branch is reset back to what is
  # published, and every consequence that assumed the discarded commits had landed is unwound: the
  # work items they consumed are marked unconsumed again, and any watch position they had advanced
  # is wound back to the last point both sides agree on. The discard takes every unpublished commit
  # in the checkout, whoever made it, merges included, because the daemon cannot tell its own
  # commits from others; an operator's work reaches that checkout by publishing, never by committing
  # there. The commits are not lost: before the reset the runtime journal of the day records the hash
  # of the discarded tip, the hash, author and subject of every discarded commit, and the command
  # that puts them on a branch again. When that record cannot be written, nothing is discarded and
  # the daemon halts. The published history is never touched, and the discarded work of the daemon
  # runs again on a later cycle against the now-current branch. If the replay could not start, or
  # stopped for any other reason, for example because an untracked file in the checkout sits where a
  # commit must land or because git could not create a commit, it is undone and nothing is discarded:
  # the commits stay local and unpublished, and the daemon halts with git's own reason until an
  # operator clears the cause. A replay somebody else left unfinished in the checkout counts the same
  # way and is never aborted. A replay that went through gives the commits new identities, so a watch
  # position on one of them is wound back too: its routine may see such a commit twice, and never
  # misses the operator's. A watch over another repository keeps its position: nothing moved there.

  # guard: a rebase already underway is the operator's; taken for this one it would be aborted and reset away
  if _query_rebase_in_progress(repo_root):
    raise GitRebaseNotStartedError(f"rebase onto origin/{branch} could not start: another rebase is in progress")
  tip = _run_git_capture(repo_root, [ "rev-parse", f"origin/{branch}" ])
  base = _run_git_capture(repo_root, [ "merge-base", "HEAD", tip ])

  # guard: a fetch by another process may have moved origin since the caller judged it
  refuse_rights_files(repo_root, tip)

  # try to rebase our local commits onto the new origin tip; autostash stays off whatever the operator's git
  # config says, because a stashed edit put back by the abort would be erased by the reset below
  try:
    _run_git(repo_root, [ "rebase", "--no-autostash", tip ])
  except subprocess.CalledProcessError as e:
    # waiver: stdlib decode-error mode, not a domain constant
    stderr = (e.stderr or b"").decode(errors = "replace").strip()

    # guard: git refused to start the rebase (e.g. an untracked file in the way) — nothing was
    # replayed, so nothing is aborted, reset or discarded; the commits stay local and the caller halts
    if not _query_rebase_in_progress(repo_root):
      raise GitRebaseNotStartedError(f"rebase onto origin/{branch} could not start: {stderr}") from e

    # only an unmerged path proves a content conflict; it is read before the abort clears it
    unmerged = _run_git_capture(
      # waiver: git CLI vocabulary and stdlib decode-error mode, not domain constants
      repo_root, [ "ls-files", "-z", "--unmerged" ], errors = "surrogateescape", raw = True,
    )
    _run_git(repo_root, [ "rebase", "--abort" ])

    # guard: the rebase stopped for another reason (an untracked file under a later commit, a commit git could
    # not create) — the abort brought the commits back, and the caller halts
    if not unmerged:
      raise GitRebaseNotStartedError(
        f"rebase onto origin/{branch} stopped without a content conflict: {stderr}"
      ) from e

    # real conflict — record what is about to go, then hard-reset to origin. A git-watch routine rescans
    # from its rewound cursor on the next tick; an interval routine retries at its next interval, its
    # `last_run` having already advanced
    try:
      _journal_discard(repo_root, branch, triggered_by = triggered_by)
    except OSError as error:
      raise GitRebaseNotStartedError(
        f"rebase onto origin/{branch} hit a conflict, and the discard could not be journalled: {error}"
      ) from error
    _run_git(repo_root, [ "reset", "--hard", tip ])

    # the discarded commits carried consumed job results and moved git-watch cursors past what
    # origin knows; both are wound back so the discarded work is landed again rather than lost
    rolled = expert_runtime.rollback_unpushed_consumes(repo_root)
    rewound = _rewind_git_watch_cursors(repo_root, base, triggered_by = triggered_by)
    _log_routine_result(repo_root, {
      TickResultKey.NAME: triggered_by, TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: 0.0,
      TickResultKey.ERROR: "tick discarded: operator-conflict",
      TickResultKey.NOTE: f"rolled back {len(rolled)} consume(s), rewound {len(rewound)} git-watch cursor(s)",
    })
    return False

  # the replay went through — the local commits now sit on origin's tip under new hashes, still unpublished;
  # a cursor left on an old hash would make its routine skip the operator's commits
  _rewind_git_watch_cursors(repo_root, base, triggered_by = triggered_by)
  return True


def _journal_discard(repo_root: Path, branch: str, *, triggered_by: str) -> None:
  """
  Record in the runtime journal the local commits a sync step is about to discard.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    branch: Name of the branch whose local commits origin does not have.
    triggered_by: Name of the sync step the record is journalled under.

  Raises:
    OSError: When the journal cannot be written.
    subprocess.CalledProcessError: When git cannot list the commits.
  """
  tip = _run_git_capture(repo_root, [ "rev-parse", "HEAD" ])

  # hash, author and subject never hold a NUL, so it separates the fields of one commit line; signature lines the
  # operator's git config may ask for would break that format
  lines = _run_git_capture(
    repo_root, [ "log", "--no-show-signature", "--format=%H%x00%an%x00%s", f"origin/{branch}..HEAD" ],
  ).split("\n")
  keys = ( DiscardedCommitKey.SHA, DiscardedCommitKey.AUTHOR, DiscardedCommitKey.SUBJECT )
  _log_routine_result(repo_root, {
    TickResultKey.NAME: triggered_by, TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: 0.0,
    TickResultKey.NOTE: f"discarding {len(lines)} unpublished commit(s) over a conflict with origin/{branch}",
    TickResultKey.DISCARDED_TIP: tip,
    TickResultKey.DISCARDED_COMMITS: [ dict(zip(keys, line.split("\0"), strict = True)) for line in lines ],
    TickResultKey.RESTORE_COMMAND: f"git branch discarded-{tip[:12]} {tip}",
  })


def _query_rebase_in_progress(repo_root: Path) -> bool:
  """
  Tell whether git holds an unfinished rebase in the daemon repository.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.

  Returns:
    `True` when a rebase has started and stopped unfinished; `False` when no rebase is underway.

  Raises:
    subprocess.CalledProcessError: When git cannot resolve its own state paths.
  """
  return any(
    ( repo_root / _run_git_capture(repo_root, [ "rev-parse", "--git-path", marker ]) ).exists()
    for marker in _GIT_REBASE_STATE_DIRS
  )


def _rewind_git_watch_cursors(repo_root: Path, base: str, *, triggered_by: str) -> list[str]:
  """
  Rewind git-watch cursors that no longer point at an ancestor of the new `HEAD`.

  Runs after the unpublished commits were replayed onto origin or discarded. Every
  `git_watch.<name>.last_seen_sha` entry in `state.json` that git confirms is no longer an ancestor of
  the new `HEAD` is rewound to `base`, so the next scan covers the operator's commits together with
  whatever the local range covered. A cursor whose ancestry could not be determined is
  left untouched and its name is recorded in a runtime-log note.

  Notes:
    - The cursor of a routine that watches another checkout through its `repo_dir` is never touched: it names a
      commit of that checkout, which the sync did not move.
    - Besides the runtime-log note, each cursor left unjudged also opens an error-ledger incident
      keyed `routine:<name>` (kind `routine_error`, cause `cursor_probe_failed`), which the
      routine's next clean tick resolves.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    base: Merge-base of local and origin captured before the local commits were moved or discarded.
    triggered_by: Name of the sync step the runtime-log note is journalled under.

  Returns:
    The names of the git-watch entries that were actually rewound; excludes cursors that were
    still reachable from the new `HEAD` and cursors whose ancestry could not be determined. Empty
    when nothing needed rewinding.
  """
  watch = runtime_state.load(repo_root).get(StateKey.GIT_WATCH, {})
  registry = load_section(repo_root / SettingsFile.REL, SettingsKey.ROUTINES)

  # a routine may watch another checkout; its cursor means nothing in this one
  own = find_checkout_toplevel(repo_root)
  foreign = {
    name for name, cfg in registry.items()
    # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
    if isinstance(cfg, dict) and cfg.get("repo_dir") and find_checkout_toplevel(repo_root / cfg["repo_dir"]) != own
  }

  # every other cursor is judged against the new HEAD
  verdicts = {
    name: _is_ancestor_of_head(repo_root, entry[StateKey.LAST_SEEN_SHA])
    for name, entry in watch.items()
    if name not in foreign and isinstance(entry, dict) and entry.get(StateKey.LAST_SEEN_SHA)
  }
  stale = [ name for name, reachable in verdicts.items() if reachable is False ]

  # a cursor git could not judge is left where it is and reported: mid-teardown, a wrong rewind
  # or an abort would cost more than a cursor the routine's own force-push guard already handles
  unjudged = [ name for name, reachable in verdicts.items() if reachable is None ]
  if unjudged:
    _log_routine_result(repo_root, {
      TickResultKey.NAME: triggered_by, TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: 0.0,
      TickResultKey.NOTE: f"cursor probe failed, left untouched: {', '.join(unjudged)}",
    })

    # the sync itself succeeded, but a routine whose cursor could not be judged may now be stalled
    # on a sha HEAD never reaches; the incident sits on the routine's own axis, so its next clean
    # tick resolves it
    for name in unjudged:
      error_ledger.record(repo_root, {
        IncidentKey.INCIDENT: f"routine:{name}", IncidentKey.PHASE: IncidentPhase.OPENED,
        IncidentKey.KIND: IncidentKind.ROUTINE_ERROR,
        IncidentKey.SEVERITY: IncidentSeverity.ERROR,
        # waiver: closed-set incident cause token, not an internal key
        IncidentKey.CAUSE: "cursor_probe_failed", IncidentKey.ACTOR: IncidentActor.DAEMON,
        IncidentKey.ROUTINE: name,
        IncidentKey.DETAIL: (
          f"git could not judge last_seen_sha {watch[name][StateKey.LAST_SEEN_SHA][:8]} after local commits moved"
        ),
      })

  # guard: every judged cursor is still reachable from the new HEAD — nothing was lost
  if not stale:
    return []

  # the merge-base is the last commit both sides share, so scanning from it covers the operator's
  # commits together with whatever the local range covered
  def _rewind(s: dict) -> None:
    for name in stale:
      s.setdefault(StateKey.GIT_WATCH, {}).setdefault(name, {})[StateKey.LAST_SEEN_SHA] = base
  runtime_state.update(repo_root, _rewind)
  return stale


def _is_ancestor_of_head(repo_root: Path, sha: str) -> bool | None:
  """
  Check whether a commit is an ancestor of the repository's current `HEAD`.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    sha: Commit sha to test.

  Returns:
    `True` when `sha` resolves to a commit that is an ancestor of `HEAD`, including `HEAD`
    itself. `False` when `sha` resolves to a commit that is not an ancestor, or when the
    repository cannot resolve `sha` to a commit at all — a pruned or foreign sha can never be
    reached from `HEAD`, so it counts as "not an ancestor". `None` only when git could not run
    the lookup, or could not answer the ancestry question itself.
  """
  # a sha the repository cannot resolve at all (pruned, or minted in another clone) can never be
  # reached from HEAD, so it is answered "not an ancestor" rather than left as a failed probe
  known = subprocess.run(
    [ "git", "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}" ],
    cwd = repo_root, check = False, capture_output = True,
  )
  # waiver: git's documented exit code for an unresolvable `--verify --quiet` name, not a domain constant
  if known.returncode == 1:
    return False

  # guard: git could not even run the lookup — no verdict, the caller leaves the cursor alone
  if known.returncode != 0:
    return None

  # git answers the question with exit 0 / 1; any other code means it could not answer, and that
  # must not read as "not an ancestor" — a healthy cursor would be rewound on a broken probe
  proc = subprocess.run(
    [ "git", "merge-base", "--is-ancestor", sha, "HEAD" ],
    cwd = repo_root, check = False, capture_output = True,
  )
  # guard: git could not answer the ancestry question — no verdict, the caller leaves the cursor alone
  # waiver: git's documented exit code for a negative `--is-ancestor` answer, not a domain constant
  if proc.returncode not in ( 0, 1 ):
    return None
  return proc.returncode == 0


def _parse_duration(s: str) -> float:
  """
  Parse a short duration literal of the form `<number><unit>` into seconds.

  Args:
    s: Duration literal whose final character is one of `s`, `m`, `h`, or `d`, and whose prefix is a
      float-parseable number (e.g. `30d`, `1.5h`).

  Returns:
    The duration expressed in seconds.

  Raises:
    KeyError: When the final character is not a recognized unit.
    ValueError: When the numeric prefix is not parseable as a float.
  """
  return float(s[:-1]) * _DURATION_UNITS[s[-1]]


def _cleanup_runtime_logs(repo_root: Path, max_age: str) -> None:
  """
  Delete dated log files older than the retention window and trim the supervisor's capture files.

  Notes:
    - Every `<YYYY-MM-DD>.jsonl` anywhere under `.logs/` is subject to the window, so a plugin that
      writes its own dated journal is retained without registering itself here.
    - Journals with no date in the name (`tokens.jsonl`, `jobs.jsonl`) are exempt:
      they are append-only ledgers whose age says nothing about which lines are still wanted, and
      operators rotate them.
    - A supervisor capture is trimmed in place rather than deleted. The supervisor holds its file
      descriptor open for the life of the daemon, so unlinking would leave it writing to an inode
      no one can read while the visible file stays empty.
    - Files removed by a concurrent cleanup are silently skipped.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    max_age: Retention duration as a short literal accepted by `_parse_duration` (e.g. `30d`).
  """
  # waiver: filesystem path idiom, not a domain constant
  log_root = repo_root / ".logs"

  # guard: nothing to clean
  if not log_root.exists():
    return
  threshold = time.time() - _parse_duration(max_age)
  for dirpath, _dirnames, filenames in os.walk(log_root):
    for entry in filenames:
      f = Path(dirpath) / entry
      if entry in _CAPTURE_LOG_NAMES:
        _trim_capture_log(f)
        continue

      # guard: an undated journal carries no retention signal in its name
      if not _DATED_LOG_RE.match(entry):
        continue
      try:
        if f.stat().st_mtime < threshold:
          f.unlink()
      except FileNotFoundError:  # raced with another cleanup
        continue


def _trim_capture_log(path: Path) -> None:
  """
  Shrink one oversized supervisor capture file in place, keeping its most recent lines.

  Notes:
    - Below the cap the file is left untouched, so a quiet daemon never rewrites it.
    - The kept tail starts at the first line boundary inside the window, so the file never opens
      mid-line.

  Args:
    path: Absolute path of the capture file to trim.
  """
  try:
    size = path.stat().st_size
  except OSError:
    return

  # guard: still under the cap — nothing to reclaim
  if size <= _CAPTURE_LOG_MAX_BYTES:
    return
  try:
    # waiver: stdlib idiom, not a domain constant
    with path.open("r+b") as f:
      f.seek(size - _CAPTURE_LOG_TAIL_BYTES)
      tail = f.read()
      # waiver: stdlib idiom, not a domain constant
      cut = tail.find(b"\n")

      # guard: the window opened mid-line — drop the partial one
      if cut != -1:
        tail = tail[cut + 1:]
      f.seek(0)
      f.write(tail)
      f.truncate()
  except OSError:
    return


def _is_no_op_log(result: dict) -> bool:
  """
  Decide whether a routine result should be suppressed from the journal as a no-op.

  Short, successful routine ticks that did nothing notable do not deserve a journal entry. Every
  routine runs every few seconds in a healthy daemon; without this filter the jsonl would grow by
  roughly twelve thousand lines a day of repetitive no-ops, exceeding Obsidian's reasonable file-
  size guard.

  Args:
    result: Result record produced by `routine_types.dispatch_subprocess` (or an equivalent routine path).

  Returns:
    True when the record represents a no-op that should be elided from the journal. False when the
    record has a non-zero exit, an error field, a duration above 1.5 seconds, or content that
    signals real activity, such as work processed, dispatched or announced.
  """
  # a non-zero exit is always logged
  if result.get(TickResultKey.EXIT) != 0:
    return False

  # any reported error is always logged
  if result.get(TickResultKey.ERROR):
    return False

  # long runs are always logged
  if result.get(TickResultKey.DURATION_SEC, 0) > _QUIET_TICK_MAX_SEC:
    return False

  # the tick reported its own dispatch count and it dispatched nothing — the same no-op the
  # stdout scan below catches when the count arrives as a JSON tail instead of a result field
  if result.get(TickResultKey.DISPATCHED_COUNT) == 0:
    return True
  # waiver: small internal subkey, not a reusable domain key
  stdout = result.get("stdout_tail") or ""

  # A pump tick that deferred on the rate-limit flag processed nothing, but it is not a no-op —
  # eliding it would leave a checkout waiting out a seven-day window with an empty journal.
  # waiver: external stdout-scan token, not an internal key
  if (
    result.get(TickResultKey.NAME) == PUMP_ROUTINE and "processed=0" in stdout
    # waiver: external stdout-scan token, not an internal key
    and "deferred=" not in stdout
    # a queue held over a dirty tree is announced once and must reach the journal
    # waiver: external stdout-scan token, not an internal key
    and "blocked=" not in stdout
  ):
    return True
  # waiver: external stdout-scan token, not an internal key
  if '"dispatched_count": 0' in stdout:
    return True
  if (
    # waiver: external stdout-scan token, not an internal key
    '"kind": "skip"' in stdout
    # waiver: external stdout-scan token, not an internal key
    and '"kind": "dispatched"' not in stdout
    # waiver: external stdout-scan token, not an internal key
    and '"kind": "banner-repaint"' not in stdout
    # waiver: external stdout-scan token, not an internal key
    and '"kind": "main"' not in stdout
    # waiver: external stdout-scan token, not an internal key
    and '"kind": "history"' not in stdout
    # waiver: external stdout-scan token, not an internal key
    and '"kind": "section"' not in stdout
    # waiver: external stdout-scan token, not an internal key
    and '"kind": "final"' not in stdout
  ):
    return True
  return False


def _log_routine_result(repo_root: Path, result: dict) -> None:
  """
  Append a routine result record to the daemon's daily journal and emit tick metrics.

  Notes:
    - Records classified as no-ops by `_is_no_op_log` are not written to the journal but still
      contribute to tick metrics so observability remains accurate.
    - The journal file path is `.logs/lazy-core/runtime/<UTC-date>.jsonl`.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    result: Result record produced by a routine dispatch.
  """
  if _is_no_op_log(result):
    # metrics still record the tick (zero-duration latency, no error); observability stays accurate
    # without journal spam
    _emit_tick_metrics_if_enabled(repo_root, result)
    return
  # waiver: filesystem path idiom, not a domain constant
  log_dir = repo_root / ".logs/lazy-core/runtime"
  log_dir.mkdir(parents = True, exist_ok = True)
  log_file = log_dir / f"{time.strftime('%Y-%m-%d', time.gmtime())}.jsonl"
  record = { "ts": time.time(), **result }
  # waiver: stdlib idiom, not a domain constant
  with log_file.open("a", encoding = "utf-8") as f:
    f.write(json.dumps(record) + "\n")
  _emit_tick_metrics_if_enabled(repo_root, result)


def _emit_tick_metrics_if_enabled(repo_root: Path, result: dict) -> None:
  """
  Record tick, queue-depth, token, job, and incident metrics when the metrics module is enabled.

  Notes:
    - Metrics are opt-in; when they are not enabled, the call returns without observable cost so a
      disabled daemon pays no overhead here.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    result: Result record produced by a routine dispatch.
  """
  # guard: metrics disabled
  if not metrics.is_enabled():
    return
  raw_dispatched = result.get(TickResultKey.DISPATCHED_COUNT)

  # a command routine with no dispatch count still signals idleness through its stdout — the same
  # no-op classifier the journal elision trusts marks those ticks as zero work, so the runs counter
  # stays a real-work count instead of mirroring ticks for stdout-only routines like the pump
  if raw_dispatched is not None:
    dispatched: int | None = int(raw_dispatched)
  else:
    dispatched = 0 if _is_no_op_log(result) else None

  # one call records the tick, run, error, and duration series together under the metrics lock
  metrics.record_tick(
    routine = result.get(TickResultKey.NAME) or "unknown",
    exit_code = int(result.get(TickResultKey.EXIT, 0)),
    duration_sec = float(result.get(TickResultKey.DURATION_SEC, 0.0)),
    error = result.get(TickResultKey.ERROR),
    dispatched = dispatched,
  )

  # the disk-derived gauges follow every tick, paused or not
  _refresh_disk_gauges(repo_root)


def _refresh_provider_gauges(repo_root: Path) -> None:
  """
  Republish the provider gauges of a checkout, at most once per refresh period.

  Notes:
    - Reads the settings, the runtime state, the usage readings and the spend ledgers; settings that cannot be read
      are named on stderr and leave the gauges as they were.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
  """
  # opt: the verdicts are taken anew only every `_PROVIDER_GAUGES_SEC`; a stop or a spent percent
  # changes over minutes, so a scrape in between loses nothing by reading the last one
  if time.monotonic() - _provider_gauges_at.get(repo_root, -math.inf) < _PROVIDER_GAUGES_SEC:
    return
  _provider_gauges_at[repo_root] = time.monotonic()

  # settings nobody can read are reported by the pass that uses them; the gauges only keep their last values
  try:
    rows = provider_usage.read_rows(repo_root)
  except (OSError, ValueError, TypeError) as error:
    sys.stderr.write(f"provider gauges not refreshed: {error}\n")
    return
  metrics.set_provider_usage(rows)


def _refresh_disk_gauges(repo_root: Path) -> None:
  """
  Republish the gauges derived from disk state, the runtime logs, and the error ledger.

  Notes:
    - Read-only over the job queue and the runtime logs, so a paused daemon calls it as freely as a working one;
      the error ledger gains only the incidents a read of the usage records opens or closes.
    - Metrics are opt-in; when they are not enabled, the call returns without observable cost.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
  """
  # guard: metrics disabled
  if not metrics.is_enabled():
    return
  metrics.set_queue_depth_from_filesystem(repo_root)
  metrics.set_rate_limit_deferred_from_marker(repo_root)
  _refresh_provider_gauges(repo_root)
  metrics.aggregate_tokens_from_log(repo_root)
  metrics.aggregate_jobs_from_log(repo_root)
  metrics.aggregate_incidents_from_ledger(repo_root)
  metrics.refresh_open_incidents_from_ledger(repo_root)


def main(argv: list[str]) -> None:
  """
  Run the daemon against the checkout the command line names, else the one the environment names.

  Serve as the script's command-line entry: a help flag shows the usage text, and any other option is refused
  instead of being taken as a repository path.

  Notes:
    - Prints the usage text to standard output for a help flag, and the refusal message to standard error.

  Args:
    argv: Command-line arguments after the script name.

  Raises:
    SystemExit: Code 0 after printing usage for `-h` / `--help`, code 2 for any other argument starting with `-`.
  """
  # a help flag answers with the usage text and nothing else — no gate runs, nothing is written
  if argv and argv[0] in ("-h", "--help"):
    print(_USAGE)
    sys.exit(0)

  # guard: a flag never doubles as the repository path — taken literally it would make the daemon
  # create `<cwd>/<flag>/.runtime/` just to record its own refusal there
  if argv and argv[0].startswith("-"):
    print(f"unexpected argument: {argv[0]}", file = sys.stderr)
    sys.exit(2)

  # the checkout the positional root sits in, else the environment's or the cwd's when the supervisor starts the
  # daemon inside the checkout
  run(query_repo_root(argv[0] if argv else None))


if __name__ == "__main__":
  main(sys.argv[1:])
