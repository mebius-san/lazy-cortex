"""
Staging-window mutex for concurrent Claude Code sessions sharing one checkout.

The lock file `lazy-git.lock` lives in the repository's shared git directory, so every linked worktree reaches the
same one, and is written atomically as JSON.
Public surface: session and holder identification, config loading, lock inspection, and acquire, release and break
operations. Defaults are module-level constants; consumer overrides go through `.claude/lazy.settings.json[git]`.
"""
from __future__ import annotations

from typing import Literal, TypeAlias

import json
import os
import random
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import plugin_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# --- Defaults -----------------------------------------------------------------

DEFAULT_ENABLED = True
DEFAULT_MUTEX_ENABLED = True
DEFAULT_PATHSPEC_ENABLED = True
DEFAULT_WAIT_SECONDS = 30.0
DEFAULT_MAX_HOLD_SECONDS = 600.0
DEFAULT_MAX_IDLE_SECONDS = 300.0
POLL_MIN_MS = 100
POLL_MAX_MS = 500

LOCK_FILENAME = "lazy-git.lock"  # under the repository's shared git directory

# Win32 constants for the Windows process-liveness probe.
_WINDOWS_OS_NAME = "nt"
_KERNEL32 = "kernel32"
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_ERROR_ACCESS_DENIED = 5
_STILL_ACTIVE = 259

# Repo-relative settings file and the section of it this module reads its configuration from.
_SETTINGS_REL = ".claude/lazy.settings.json"
_SECTION = "git"

# Refusal diagnostic for an acquire blocked by a live peer, filled with the peer's branch, pid,
# lock age in seconds and the seconds left before the lock passes the age threshold.
REFUSAL_TEMPLATE = (
  "Another Claude session is staging on branch {branch} "
  "(PID {pid}, started {age}s ago). Wait briefly and retry, "
  "or run `/lazy-core.git-unlock` to break the lock manually. "
  "(Auto-break in {age_left}s if the index stays idle.)"
)

# --- Type aliases -------------------------------------------------------------

# Categorical outcome of an acquire attempt.
AcquireStatus: TypeAlias = Literal[
  "acquired",
  "reentered",
  "waited_then_acquired",
  "broke_then_acquired",
  "refused",
]
# Why a conditional release did or did not remove the lock.
ReleaseReason: TypeAlias = Literal["released", "index_not_empty", "not_our_lock", "no_lock"]
# Why a peer's lock may be broken, or `held` when it may not.
BreakReason: TypeAlias = Literal["dead_pid", "different_host", "stale_and_idle", "held"]

# --- Types --------------------------------------------------------------------

@dataclass(frozen = True)
class StagingConfig:
  """
  Tunable configuration for the staging-window mutex and the pathspec commit discipline.

  The two behaviours are independent flags under one master kill-switch. `pathspec_enabled`
  supersedes the mutex on the agent path rather than composing with it — an intent-to-add entry
  would otherwise take a lock that the "index empty after commit" release check can never clear.

  Attributes:
    enabled: Master kill-switch; when false the guard is silent and every acquire call returns
      immediately.
    mutex_enabled: Whether the staging-window mutex is active.
    pathspec_enabled: Whether commits are required to name their paths explicitly, leaving the
      index to the operator.
    wait_seconds: Maximum time an acquire call will poll before returning a refused result.
    max_hold_seconds: Age threshold beyond which a held lock becomes eligible for the
      stale-and-idle break rule.
    max_idle_seconds: Index-idle threshold combined with `max_hold_seconds` to qualify a lock
      for the stale-and-idle break rule.
  """

  # Domain(runtime.git-safety):
  # # Pathspec discipline supersedes the staging mutex
  # A repository operates under exactly one of two independent behaviours for keeping
  # concurrent sessions from clobbering each other's staged changes: a staging-window
  # mutex, or a pathspec discipline that requires every commit to name its own files and
  # otherwise leaves the index alone. When both would apply, pathspec discipline wins
  # outright rather than combining with the mutex, because the mutex's release condition
  # is an empty index after a commit — a commit that only registers a new path without
  # staging its content can never make that condition true, so composing the two would
  # leave every session that adds a new file holding a lock nobody ever releases.

  enabled: bool = DEFAULT_ENABLED
  mutex_enabled: bool = DEFAULT_MUTEX_ENABLED
  pathspec_enabled: bool = DEFAULT_PATHSPEC_ENABLED
  wait_seconds: float = DEFAULT_WAIT_SECONDS
  max_hold_seconds: float = DEFAULT_MAX_HOLD_SECONDS
  max_idle_seconds: float = DEFAULT_MAX_IDLE_SECONDS


@dataclass(frozen = True)
class LockState:
  """
  Snapshot of an existing staging lock on disk.

  Attributes:
    session_id: Identifier of the Claude Code session that holds the lock.
    pid: Process id of the holding Claude Code session, used by the dead-pid break rule.
    host: Hostname of the holder, used by the different-host break rule.
    branch: Branch the holder is staging onto, surfaced in refusal messages.
    started_at: Wall-clock epoch seconds (UTC) when the lock was first acquired.
    last_index_mtime: Mtime of the holder's index at acquire time, used by the stale-and-idle rule.
    index_path: Absolute index file of the checkout that acquired the lock; empty for a lock written before the
      field existed.
  """
  session_id: str
  pid: int
  host: str
  branch: str
  started_at: float          # epoch seconds (UTC)
  last_index_mtime: float    # epoch seconds
  index_path: str = ""


@dataclass(frozen = True)
class AcquireResult:
  """
  Outcome of an acquire attempt.

  Attributes:
    status: Categorical outcome of the attempt.
    held_by_us: True when the lock is held by the caller after the attempt completes.
    peer: Lock state of the previous holder when one was observed during the attempt.
    break_reason: Reason a peer lock was broken, present only on `broke_then_acquired`.
    waited_seconds: Total wall-clock time spent polling before the attempt returned.
    message: Human-readable diagnostic, populated on refusals and disabled-mutex paths.
  """
  status: AcquireStatus
  held_by_us: bool
  peer: LockState | None = None
  break_reason: str | None = None
  waited_seconds: float = 0.0
  message: str = ""


@dataclass(frozen = True)
class ReleaseResult:
  """
  Outcome of a conditional release attempt.

  Attributes:
    released: True when the lock was deleted by this call.
    reason: Categorical explanation of the outcome.
  """
  released: bool
  reason: ReleaseReason


def _lock_path(repo_root: Path) -> Path:
  """
  Return the canonical path to the staging lock file for the given repository.

  Args:
    repo_root: Absolute path to the root of the repository.

  Returns:
    Path to `lazy-git.lock` in the repository's shared git directory, which a linked worktree shares with the main
    checkout; under `<repo_root>/.git/` when git names no such directory.
  """

  # Domain(runtime.git-safety):
  # # One staging lock per repository
  # A repository has exactly one staging lock, however many working copies of it exist. The lock is kept in the
  # git directory that every linked worktree shares with the main checkout, so a session staging in any worktree
  # contends for the same lock as a session staging in any other: all of them commit into one history. Each
  # checkout, though, stages into an index of its own, so the lock also records the index of the checkout that
  # holds it. That index, not the index of whichever checkout later asks, shows whether the holder is still staging.

  # one lock per repository: every worktree reaches the same file in the shared git directory
  # waiver: git path idiom, not a domain constant
  return (plugin_locator.find_git_common_dir(repo_root) or repo_root / ".git") / LOCK_FILENAME


# --- Session ID ---------------------------------------------------------------

def resolve_session_id(hook_session_id: str | None = None) -> str:
  """
  Resolve a stable identifier for the current Claude Code session.

  The identifier is opaque and is only ever compared for equality between sessions sharing
  the same lock file. A non-empty session id from a Claude Code hook payload wins; callers with
  no hook payload get an identifier derived from their Claude Code session process.

  Guarantees:
    - The returned identifier is a non-empty string, compared only for equality between
      sessions sharing the same lock file.
    - A non-empty `hook_session_id` is returned verbatim, ahead of every other source, so every hook
      event of one session resolves to the same owner and only that session releases the lock.
    - With `hook_session_id` set to `None` or an empty string, the result is `pid:<N>`, where `<N>` is
      the pid of the Claude Code session process the caller runs in; the environment is never read.

  Args:
    hook_session_id: The `session_id` from a Claude Code hook payload; `None` or empty when the caller has no
      hook payload.

  Returns:
    A non-empty string identifying the current session.
  """

  # Contract:
  # The returned identifier is opaque and MUST only be compared for equality between
  # sessions sharing the same lock file; it is always a non-empty string.
  # A non-empty session id taken from a hook payload MUST be returned verbatim, ahead of
  # every other source, so that every hook event of one session resolves to the same
  # owner and only that session releases the lock. With no session id or an empty one,
  # the result is `pid:<N>`, where `<N>` is the pid of the Claude Code session process the
  # caller runs in; the environment is never read.

  # Domain(runtime.git-safety):
  # # Staging lock holder identity
  # A staging lock records its holder as an opaque identifier that is only ever compared
  # for equality between sessions sharing one lock file; it carries no meaning beyond
  # "the same session or not". The identifier favors the session identifier the hosting
  # harness hands to a hook along with each event; every lifecycle-hook event carries it.
  # No identifier is ever read from the environment. A caller that has no such event gets an
  # identity derived from the session's own process: the nearest ancestor process that is
  # itself a Claude Code process, and only when there is none, the immediate parent process.
  # Because every hook event of one session carries the same identifier, the session that
  # opened the staging window is the only one that can close it, and two sessions contend
  # even when they share an ancestor process. A session that already holds the lock and
  # requests it again is recognized purely by this identity match and re-enters without
  # waiting or contending.

  # the session id a hook payload carries names the session directly and wins
  if hook_session_id:
    return hook_session_id

  # without a payload, the session's own process names it
  return f"pid:{resolve_holder_pid()}"


def resolve_holder_pid() -> int:
  """
  Return the process id of the Claude Code session the caller runs in.

  Guarantees:
    - The result is the pid of the Claude Code session process the caller runs in, so a hook and a Bash
      tool call of one session both get the same value, and it can be compared with the pid a lock
      records for its holder.

  Returns:
    The pid of the nearest Claude Code ancestor process, or the parent process id when none is found.
  """

  # Contract:
  # The result is the pid of the Claude Code session process the caller runs in, never the
  # short-lived process that made the call. A hook and a Bash tool call of one session MUST
  # both get the same value, so that the status report can match a lock's recorded holder
  # against its own session and the dead-holder rule can judge the session itself.

  ancestor = _find_claude_ancestor_pid()

  # a located Claude Code ancestor process outlives every hook and tool call of its session
  if ancestor is not None:
    return ancestor
  return os.getppid()


def _find_claude_ancestor_pid() -> int | None:
  """
  Locate the closest ancestor process whose argv[0] is a Claude Code binary.

  The walk is best-effort and operates on macOS and Linux only; the search is bounded so
  the function never loops forever on a malformed process tree.

  Returns:
    The process id of the matching ancestor, or None when no match was found.
  """
  pid = os.getppid()

  # bounded walk; never recurse forever even on cyclic / malformed process tables
  # waiver: inline numeric/default literal, not a domain constant
  for _ in range(20):
    # guard: reached the init / kernel process boundary
    if pid <= 1:
      return None
    try:
      argv0 = subprocess.check_output(
        [ "ps", "-p", str(pid), "-o", "command=" ],
        text = True, stderr = subprocess.DEVNULL, encoding = "utf-8",
        # waiver: stdlib decode-error mode, not a domain constant
        errors = "replace",
      ).strip().split()

      # the ancestor whose argv[0] resolves to a Claude Code binary is the one sought
      if argv0 and Path(argv0[0]).name in ("claude", "claude-code"):
        return pid
      parent = subprocess.check_output(
        [ "ps", "-p", str(pid), "-o", "ppid=" ],
        text = True, stderr = subprocess.DEVNULL, encoding = "utf-8",
        # waiver: stdlib decode-error mode, not a domain constant
        errors = "replace",
      ).strip()
      pid = int(parent)
    except (subprocess.CalledProcessError, ValueError, FileNotFoundError):
      return None
  return None


# --- Lock file IO -------------------------------------------------------------

def _read_lock(repo_root: Path) -> LockState | None:
  """
  Return the lock state currently persisted for the given repository.

  Args:
    repo_root: Absolute path to the root of the repository.

  Returns:
    The parsed lock state, or None when no lock file exists or the file is unreadable.
  """
  path = _lock_path(repo_root)
  try:
    raw = json.loads(path.read_text(encoding = "utf-8"))
  except (FileNotFoundError, json.JSONDecodeError, ValueError):
    return None
  try:
    return LockState(
      # waiver: lock-file schema field name, single-source set in the lock writer, not a reusable cross-module key
      session_id = str(raw["session_id"]),
      # waiver: lock-file schema field name, single-source set in the lock writer, not a reusable cross-module key
      pid = int(raw["pid"]),
      # waiver: lock-file schema field name, single-source set in the lock writer, not a reusable cross-module key
      host = str(raw["host"]),
      # waiver: lock-file schema field name, single-source set in the lock writer, not a reusable cross-module key
      branch = str(raw["branch"]),
      # waiver: lock-file schema field name, single-source set in the lock writer, not a reusable cross-module key
      started_at = float(raw["started_at"]),
      # waiver: lock-file schema field name, single-source set in the lock writer, not a reusable cross-module key
      last_index_mtime = float(raw["last_index_mtime"]),
      # waiver: lock-file schema field name, single-source set in the lock writer, not a reusable cross-module key
      index_path = str(raw.get("index_path", "")),
    )
  except (KeyError, TypeError, ValueError):
    return None


def _write_lock(repo_root: Path, state: LockState) -> None:
  """
  Persist a lock state for the given repository.

  The write is crash-safe: an interrupted call leaves any previously existing lock file
  intact. The directory that holds the lock file is created when missing.

  Args:
    repo_root: Absolute path to the root of the repository.
    state: Lock state to persist.

  Raises:
    OSError: If the lock file or its parent directory cannot be written.
  """
  path = _lock_path(repo_root)
  path.parent.mkdir(parents = True, exist_ok = True)
  payload = {
    "session_id": state.session_id,
    "pid": state.pid,
    "host": state.host,
    "branch": state.branch,
    "started_at": state.started_at,
    "last_index_mtime": state.last_index_mtime,
    "index_path": state.index_path,
  }
  # waiver: stdlib idiom, not a domain constant
  fd, tmp = tempfile.mkstemp(dir = str(path.parent), prefix = ".lazy-git-", suffix = ".tmp")
  # noinspection PyBroadException
  try:
    # waiver: stdlib idiom, not a domain constant
    with os.fdopen(fd, "w", encoding = "utf-8") as f:
      json.dump(payload, f, indent = 2, sort_keys = True)
      f.write("\n")
    os.replace(tmp, path)
  except Exception:
    # best-effort cleanup of the temp file before re-raising the original failure
    try:
      os.unlink(tmp)
    except OSError:
      pass
    raise


def _delete_lock(repo_root: Path) -> None:
  """
  Remove the staging lock file for the given repository.

  The call is idempotent: a missing file is not an error.

  Args:
    repo_root: Absolute path to the root of the repository.
  """
  try:
    _lock_path(repo_root).unlink()
  except FileNotFoundError:
    pass


# --- Git state helpers --------------------------------------------------------

def _index_is_empty(repo_root: Path) -> bool:
  """
  Report whether the git index for the given repository currently has no staged changes.

  Args:
    repo_root: Absolute path to the root of the repository.

  Returns:
    True when the index is empty (no staged entries), False otherwise.
  """
  # `--no-optional-locks` skips the stat-cache refresh that would otherwise write to
  # `.git/index.lock`. Read-only inspection of the index doesn't need the lock.
  rc = subprocess.run(
    [ "git", "--no-optional-locks", "-C", str(repo_root),
      "diff", "--cached", "--quiet" ],
    capture_output = True, check = False,
  ).returncode
  return rc == 0


def _current_branch(repo_root: Path) -> str:
  """
  Return the symbolic name of the current branch for the given repository.

  Args:
    repo_root: Absolute path to the root of the repository.

  Returns:
    The branch name, or the literal `HEAD` when the repository is in a detached state or
    the probe fails.
  """
  try:
    return subprocess.check_output(
      [ "git", "-C", str(repo_root), "rev-parse", "--abbrev-ref", "HEAD" ],
      text = True, stderr = subprocess.DEVNULL, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    ).strip()
  except subprocess.CalledProcessError:
    # waiver: git ref vocabulary, not a domain constant
    return "HEAD"


def _find_index_file(repo_root: Path) -> Path:
  """
  Return the index file of a checkout, which a linked worktree keeps in its own git directory.

  Args:
    repo_root: Absolute path to the root of the checkout.

  Returns:
    The checkout's index file, whether or not it exists; under `<repo_root>/.git/` when git names no git directory.
  """
  # waiver: git path idiom, not a domain constant
  return (plugin_locator.find_git_dir(repo_root) or repo_root / ".git") / "index"


def _read_mtime(path: Path) -> float:
  """
  Return a file's modification time as epoch seconds.

  Args:
    path: The file.

  Returns:
    The file's mtime, or `0.0` when it does not exist.
  """
  # guard: a missing file reads as never modified
  try:
    return path.stat().st_mtime
  except FileNotFoundError:
    return 0.0


def read_holder_index_mtime(repo_root: Path, state: LockState) -> float:
  """
  Return the modification time of the index the lock holder stages into.

  Args:
    repo_root: Absolute path to the root of the checkout asking.
    state: The lock state on disk.

  Returns:
    The mtime of the holder's recorded index; the asking checkout's own index for a lock that records none; `0.0`
    when that file does not exist.
  """
  # the holder's own index, or the asking checkout's for a lock written before the record existed
  return _read_mtime(Path(state.index_path)) if state.index_path else _read_index_mtime(repo_root)


def _read_index_mtime(repo_root: Path) -> float:
  """
  Return the modification time of a checkout's own git index as epoch seconds.

  Args:
    repo_root: Absolute path to the root of the checkout.

  Returns:
    The epoch-seconds mtime of the checkout's index, or `0.0` when the file does not exist.
  """
  return _read_mtime(_find_index_file(repo_root))


# --- Inspect ------------------------------------------------------------------

def inspect(repo_root: Path) -> LockState | None:
  """
  Return the current lock state for the given repository.

  Args:
    repo_root: Absolute path to the root of the repository.

  Returns:
    The parsed lock state when a lock file exists and is readable, otherwise None.
  """
  return _read_lock(repo_root)


# --- Break-the-lock rules -----------------------------------------------------

def is_pid_alive(pid: int) -> bool:
  """
  Report whether the given process id refers to a running process.

  On POSIX the probe signal-checks the pid and treats a permission refusal as alive, since
  the process exists but the current user lacks permission to signal it. On Windows the
  probe never sends a signal — it queries the process instead, and treats access denied or
  an unreadable exit status as alive.

  Args:
    pid: Process id to probe.

  Returns:
    True when the process is reachable, False otherwise.
  """
  # on Windows os.kill with a non-CTRL signal terminates the process instead of probing it
  if os.name == _WINDOWS_OS_NAME:
    return _pid_alive_windows(pid)
  try:
    os.kill(pid, 0)
  except ProcessLookupError:
    return False
  except PermissionError:
    # process exists but the current user is not permitted to signal it
    return True
  except OSError:
    return False
  return True


def _pid_alive_windows(pid: int) -> bool:
  """
  Report whether the given process id refers to a running process.

  Access denied on the query handle counts as alive, and an unreadable exit status counts
  as alive too.

  Args:
    pid: Process id to probe.

  Returns:
    True when the process is reachable, False otherwise.
  """
  # open a query-only handle; ctypes is imported here so the POSIX hot path never loads it
  # waiver: this probe runs only on Windows; a module-level ctypes import would load it on every git command
  # the POSIX hook path handles
  import ctypes  # pylint: disable=import-outside-toplevel
  # waiver: type: ignore — typeshed declares WinDLL only for win32; this branch runs only there
  kernel32 = ctypes.WinDLL(_KERNEL32, use_last_error = True)  # type: ignore[attr-defined]
  handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
  # guard: no handle — access denied still means the process exists, any other error means it does not
  if not handle:
    # waiver: type: ignore — typeshed declares get_last_error only for win32; this branch runs only there
    return ctypes.get_last_error() == _ERROR_ACCESS_DENIED  # type: ignore[attr-defined]

  # read the exit code through the open handle, closing it whatever happens
  try:
    code = ctypes.c_ulong()
    # guard: the exit code is unreadable — an open handle proves the process object exists
    if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
      return True
    # limit: a process that exited with code 259 reads as alive (the stale-and-idle rule still breaks its lock),
    # probe with WaitForSingleObject(handle, 0) instead if that ever matters
    return code.value == _STILL_ACTIVE
  finally:
    kernel32.CloseHandle(handle)


def evaluate_break(
  repo_root: Path,
  state: LockState,
  cfg: StagingConfig,
  now: float,
) -> tuple[bool, BreakReason]:
  """
  Decide whether a held lock qualifies for auto-break under the configured rules.

  Rules are applied in fixed order: dead pid, different host, stale-and-idle. The first
  matching rule wins; when none match the lock is considered actively held. The stale-and-idle rule judges the
  index of the checkout that holds the lock, not the index of the checkout that asks.

  Args:
    repo_root: Absolute path to the root of the checkout that asks.
    state: The lock state currently observed on disk.
    cfg: Configuration that supplies the stale-and-idle thresholds.
    now: Current wall-clock epoch seconds, supplied by the caller for testability.

  Returns:
    A pair of `(breakable, reason)` where `breakable` is True iff one of the rules matched
    and `reason` identifies the matching rule (or `held` when none matched).
  """

  # Domain(runtime.git-safety):
  # # Auto-break rules for a held staging lock
  # A held lock is broken automatically under three conditions, tried in a fixed order,
  # where the first match decides the outcome. A lock whose holding session no longer runs
  # on this machine is broken immediately; the session is judged by its long-lived process,
  # never by the short-lived hook process that happened to write the lock. A lock recorded
  # by a different machine than the one now asking is broken immediately too, since a
  # dead-process check only means something on the machine that owns the process table.
  # Otherwise a lock becomes breakable only once it has both been held past a configured
  # age threshold and shows no recent staging activity — the index of the checkout that
  # holds the lock has not advanced past where it stood when last observed, and has stayed
  # unchanged past a configured idle threshold — so a holder that is still actively staging
  # keeps its lock no matter how long the staging window is open. A lock written before the
  # holder's index was recorded is judged by the index of the checkout that asks.

  # rule 1, dead PID: the holder process no longer exists on this host
  if not is_pid_alive(state.pid):
    return True, "dead_pid"

  # rule 2, different host: the holder recorded a different host than the current one
  if state.host != socket.gethostname():
    return True, "different_host"

  # rule 3, stale-and-idle: the lock's age decides whether idleness is examined at all
  age = now - state.started_at

  # only a holder past the configured max-hold age can be stale
  if age > cfg.max_hold_seconds:
    current_index_mtime = read_holder_index_mtime(repo_root, state)

    # the index has not moved past last_index_mtime AND mtime itself is stale
    index_idle = (
      current_index_mtime <= state.last_index_mtime
      and (now - max(current_index_mtime, state.last_index_mtime)) > cfg.max_idle_seconds
    )

    # an index idle long enough declares the holder abandoned
    if index_idle:
      return True, "stale_and_idle"
  return False, "held"


def break_lock(repo_root: Path) -> bool:
  """
  Force-delete the staging lock file for the given repository.

  The call is idempotent: invoking it when no lock exists is a no-op that returns False.

  Guarantees:
    - The lock file is deleted unconditionally, regardless of which session holds it, its
      staleness, or the auto-break eligibility rules.

  Args:
    repo_root: Absolute path to the root of the repository.

  Returns:
    True when a lock file existed and was removed, False when no lock file was present.
  """

  # Contract:
  # The lock file is deleted unconditionally, regardless of which session holds it, its
  # staleness, or the auto-break eligibility rules — ownership is never checked.

  # whether a lock existed is recorded before the delete makes it unanswerable
  existed = _lock_path(repo_root).exists()
  _delete_lock(repo_root)
  return existed


# --- Acquire ------------------------------------------------------------------

def _new_lock_state(repo_root: Path, session_id: str) -> LockState:
  """
  Build a fresh lock state describing the holding session.

  Args:
    repo_root: Absolute path to the root of the repository.
    session_id: Identifier of the Claude Code session that will own the lock.

  Returns:
    A `LockState` populated with the session process id, hostname, branch, and index mtime.
  """

  # Domain(runtime.git-safety):
  # # Staging lock holder process
  # A staging lock records, as its holder process, the long-lived process of the session
  # that took it, never the short-lived process that performed the acquisition. The
  # acquiring process exits before the session's next call, so recording it would make the
  # dead-holder rule fire on every peer at once and the lock would never hold. Judging the
  # session's own process keeps the dead-holder rule meaning what it says: the lock is
  # broken only when the holding session itself is gone. A status report run inside a
  # session has no hook event to read the session identifier from, so it recognizes the
  # lock as its own by matching the recorded host and holder process against its own
  # session process.

  return LockState(
    session_id = session_id,
    pid = resolve_holder_pid(),
    host = socket.gethostname(),
    branch = _current_branch(repo_root),
    started_at = time.time(),
    last_index_mtime = _read_index_mtime(repo_root),
    index_path = str(_find_index_file(repo_root)),
  )


def acquire(
  repo_root: Path,
  session_id: str,
  cfg: StagingConfig,
) -> AcquireResult:
  """
  Attempt to acquire the staging lock for the given repository and session.

  When the lock is held by a live peer the call polls with jittered backoff until either
  the lock can be taken, the peer becomes breakable, or the configured wait deadline
  expires. Re-entry from the same session is a no-op that returns immediately.

  Guarantees:
    - When the guard's master switch (`enabled`) is off, the call succeeds immediately without
      reading or writing the lock file on disk. `mutex_enabled` and `pathspec_enabled` are not
      consulted here; the caller decides whether the mutex row applies before asking.
    - A session that already holds the lock re-enters immediately without waiting or
      rewriting the lock file.
    - A lock written by a successful acquisition records as its holder pid the pid of the caller's Claude
      Code session process, never the short-lived process that performed the acquisition.
    - A refused attempt never modifies the lock file; the peer's lock is left exactly as
      observed.

  Args:
    repo_root: Absolute path to the root of the repository.
    session_id: Identifier of the Claude Code session requesting the lock.
    cfg: Configuration that supplies the wait deadline and break thresholds.

  Returns:
    An `AcquireResult` describing the outcome of the attempt.
  """

  # Contract:
  # When the guard's master switch (`enabled`) is off, the call succeeds immediately without
  # reading or writing the lock file on disk. `mutex_enabled` and `pathspec_enabled` are not
  # consulted here; the caller decides whether the mutex row applies before asking.

  # Contract:
  # A lock written by a successful acquisition records as its holder pid the pid of the
  # caller's Claude Code session process, never the short-lived process that performed the
  # acquisition, so that the dead-holder rule judges the session itself.

  # guard: the guard's master switch is off in this repository — fast-path success
  if not cfg.enabled:
    # waiver: AcquireStatus token, single-source set in the AcquireStatus Literal, not a reusable cross-module key
    return AcquireResult(status = "acquired", held_by_us = True,
                         # waiver: one-off human-facing message
                         message = "staging lock disabled (git.enabled=false)")

  # Domain(runtime.git-safety):
  # # Waiting for a live staging lock
  # When the staging lock is held by a peer that is not yet eligible to be broken, a
  # session does not fail immediately; it polls with a short randomized delay between
  # attempts for up to a configured wait budget. Only once that budget runs out, with the
  # peer still live and still not stale, does the request come back refused instead of
  # acquired — and the refusal names how much longer the lock has to be held before it passes
  # the age threshold, after which it is broken automatically if the index also stays idle.
  # The idle threshold is not part of that figure, so a caller can decide whether to wait it
  # out or break the lock by hand.

  # poll-loop bookkeeping: when to give up, how long we have waited, and whether this is the first look
  deadline = time.time() + cfg.wait_seconds
  waited = 0.0
  first_pass = True

  # the acquire loop retries until the lock is taken, broken as stale, or the deadline passes
  while True:
    existing = _read_lock(repo_root)

    # no current holder, claim the lock immediately
    if existing is None:
      _write_lock(repo_root, _new_lock_state(repo_root, session_id))
      status: AcquireStatus = "acquired" if first_pass else "waited_then_acquired"
      return AcquireResult(status = status, held_by_us = True, waited_seconds = waited)

    # Contract:
    # A session that already holds the lock re-enters it immediately without waiting or
    # rewriting the lock file.

    # a lock already held by the requesting session is re-entered
    if existing.session_id == session_id:
      # waiver: AcquireStatus token, single-source set in the AcquireStatus Literal, not a reusable cross-module key
      return AcquireResult(status = "reentered", held_by_us = True, waited_seconds = waited)

    # held by a peer — check whether it is breakable
    breakable, reason = evaluate_break(repo_root, existing, cfg, now = time.time())

    # a peer lock that qualifies for auto-break under the configured rules is broken and claimed
    if breakable:
      _delete_lock(repo_root)
      _write_lock(repo_root, _new_lock_state(repo_root, session_id))
      return AcquireResult(
        # waiver: AcquireStatus token, single-source set in the AcquireStatus Literal,
        # not a reusable cross-module key
        status = "broke_then_acquired", held_by_us = True,
        break_reason = reason, peer = existing, waited_seconds = waited,
      )

    # Contract:
    # A refused attempt never modifies the lock file; the peer's lock is left exactly as
    # observed.

    # held by a live peer — check the deadline
    now = time.time()

    # a wait deadline reached without acquiring the lock refuses the attempt
    if now >= deadline:
      return AcquireResult(
        # waiver: AcquireStatus token, single-source set in the AcquireStatus Literal,
        # not a reusable cross-module key
        status = "refused", held_by_us = False, peer = existing, waited_seconds = waited,
        message = _refusal_message(existing, cfg, now),
      )

    # sleep with jitter, then retry
    # waiver: inline numeric/default literal, not a domain constant
    sleep_s = min(random.randint(POLL_MIN_MS, POLL_MAX_MS) / 1000.0, max(0.0, deadline - now))
    time.sleep(sleep_s)
    waited += sleep_s
    first_pass = False


def _refusal_message(peer: LockState, cfg: StagingConfig, now: float) -> str:
  """
  Compose a human-readable diagnostic for a refused acquire attempt.

  Args:
    peer: Lock state of the holder that caused the refusal.
    cfg: Configuration whose `max_hold_seconds` informs the auto-break hint.
    now: Current wall-clock epoch seconds.

  Returns:
    A single-line message naming the peer branch, pid, age, and the time remaining until
    the lock passes the age threshold.
  """
  age = int(now - peer.started_at)
  age_left = max(0, int(cfg.max_hold_seconds - age))
  return REFUSAL_TEMPLATE.format(branch = peer.branch, pid = peer.pid, age = age, age_left = age_left)


# --- Release ------------------------------------------------------------------

def release_if_index_empty(repo_root: Path, session_id: str) -> ReleaseResult:
  """
  Release the staging lock for the given session only when the index is now empty.

  The release is conditional on two facts: the lock must currently be held by the supplied
  session, and the git index for the repository must contain no staged entries. When
  either precondition fails the lock is left untouched.

  Guarantees:
    - The lock file is deleted only when the caller's session holds it and the git index
      has no staged entries; otherwise it is left completely unchanged.

  Args:
    repo_root: Absolute path to the root of the repository.
    session_id: Identifier of the Claude Code session requesting the release.

  Returns:
    A `ReleaseResult` describing whether the lock was deleted and why.
  """

  # Contract:
  # The lock file is deleted only when the caller's session holds it and the git index
  # has no staged entries; on either check failing, the lock file is left completely
  # unchanged.

  # Domain(runtime.git-safety):
  # # Conditional release of the staging lock
  # A session never simply drops its own lock; release happens only when its own staged
  # changes have actually left the index, and only for the session recorded as the
  # current holder. A release attempt made by any other session, or made while staged
  # changes still remain, leaves the lock exactly as it was — the empty index is the
  # caller-visible signal that the staging window this lock protects has genuinely closed.

  state = _read_lock(repo_root)

  # no lock file currently exists for this repository
  if state is None:
    # waiver: release-outcome reason token, not an internal key
    return ReleaseResult(released = False, reason = "no_lock")

  # a lock held by a different session must not be released
  if state.session_id != session_id:
    # waiver: release-outcome reason token, not an internal key
    return ReleaseResult(released = False, reason = "not_our_lock")

  # an index that still has staged entries keeps the staging window open
  if not _index_is_empty(repo_root):
    # waiver: release-outcome reason token, not an internal key
    return ReleaseResult(released = False, reason = "index_not_empty")
  _delete_lock(repo_root)
  # waiver: release-outcome reason token, not an internal key
  return ReleaseResult(released = True, reason = "released")


# --- Config -------------------------------------------------------------------

def load_config(repo_root: Path) -> StagingConfig:
  """
  Load staging-mutex configuration from the repository's lazy settings.

  Reads the `git` section of `.claude/lazy.settings.json` at the root of the checkout the given
  directory sits in, never a nested project's own file, when present; missing keys fall back to
  module-level defaults. A malformed settings file produces a fully default configuration rather
  than an error.

  Guarantees:
    - A missing, unreadable, or malformed settings file never raises; the call always
      returns a fully populated `StagingConfig`.

  Args:
    repo_root: Absolute path to the root of the repository, or any directory inside its checkout.

  Returns:
    A `StagingConfig` reflecting the merged configuration.
  """

  # Contract:
  # A missing, unreadable, or malformed settings file NEVER raises; the call always
  # returns a fully populated StagingConfig, falling back to module-level defaults for
  # any section or key that cannot be read.

  # the `git` section governs the checkout's one shared index, so it lives at the checkout's root
  settings_path = plugin_locator.query_checkout_toplevel(repo_root) / _SETTINGS_REL
  section: dict = {}

  # a settings file present for this repository supplies the staging section
  if settings_path.exists():
    # inline the lazy_settings import so the helper has zero hard dependency on
    # lazy_settings being importable. Hooks are short-lived and import latency matters;
    # defer to first use.
    # noinspection PyBroadException
    try:
      sys.path.insert(0, str(Path(__file__).parent))
      # waiver: lazy_settings is imported inside this try so any failure to load it falls back to the raw
      # JSON read below; a module-level import would break this never-raising loader at load time
      # waiver: sibling module resolved at runtime via the sys.path.insert above; mypy cannot see that path
      import lazy_settings  # type: ignore  # pylint: disable=import-error
      section = lazy_settings.load_section(settings_path, _SECTION)
    except Exception:
      # noinspection PyBroadException
      try:
        section = json.loads(settings_path.read_text(encoding = "utf-8")).get(_SECTION, {})
      except Exception:
        section = {}
    finally:
      try:
        sys.path.remove(str(Path(__file__).parent))
      except ValueError:
        pass
  # a section of the wrong shape (a list, a scalar) carries no readable key
  if not isinstance(section, dict):
    section = {}
  try:
    return _config_from_section(section)
  except (TypeError, ValueError):
    # a key holding a value of the wrong type falls the whole section back to defaults
    return _config_from_section({})


def _config_from_section(section: dict) -> StagingConfig:
  """
  Build a `StagingConfig` from one settings section, defaulting each absent key.

  Args:
    section: The `git` section of the settings file.

  Returns:
    A `StagingConfig` with every field populated.

  Raises:
    TypeError: A key holds a value that cannot convert to its field type.
    ValueError: A key holds a string that cannot convert to its field type.
  """
  return StagingConfig(
    # waiver: lock config-section field name, paired with its DEFAULT_* constant
    enabled = bool(section.get("enabled", DEFAULT_ENABLED)),
    # waiver: lock config-section field name, paired with its DEFAULT_* constant
    mutex_enabled = bool(section.get("mutex_enabled", DEFAULT_MUTEX_ENABLED)),
    # waiver: lock config-section field name, paired with its DEFAULT_* constant
    pathspec_enabled = bool(section.get("pathspec_enabled", DEFAULT_PATHSPEC_ENABLED)),
    # waiver: lock config-section field name, paired with its DEFAULT_* constant
    wait_seconds = float(section.get("wait_seconds", DEFAULT_WAIT_SECONDS)),
    # waiver: lock config-section field name, paired with its DEFAULT_* constant
    max_hold_seconds = float(section.get("max_hold_seconds", DEFAULT_MAX_HOLD_SECONDS)),
    # waiver: lock config-section field name, paired with its DEFAULT_* constant
    max_idle_seconds = float(section.get("max_idle_seconds", DEFAULT_MAX_IDLE_SECONDS)),
  )
