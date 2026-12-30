"""
Teardown of expert sessions that outlived the pump which spawned them.

An expert spawn runs in its own process session, so killing its pump leaves it running. The pump's
dead-scan and the daemon's routine-timeout path both use these helpers to find and stop such spawns,
and to give the sessions of a killed pump's open jobs time to finish before they are stopped.
"""
from __future__ import annotations

import os
import signal
import time

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import commit_guard  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import JOBS_BASE, JobMarker  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# Grace between SIGTERM and SIGKILL when tearing down a spawn's process group.
KILL_GRACE_SEC = 5.0
# How long a killed pump's still-running sessions get to finish on their own before they are torn down.
SETTLE_GRACE_SEC = 60.0
# How often a settling bundle's process table is read again while its sessions are given time to finish.
_SETTLE_POLL_SEC = 1.0
# Markers that close a bundle: its session, if any, is no longer the killed pump's to settle.
_CLOSED_MARKERS = ( JobMarker.DONE, JobMarker.DEAD, JobMarker.CANCELLED )


def kill_pid_group(pid: int) -> bool:
  """
  Terminate the process group of a process this pump did not spawn, escalating SIGTERM to SIGKILL.

  A group the system refuses to signal, because it holds only an exited process, ends the escalation.

  Notes:
    - Signals a process group outside this process and never the caller's own group.
    - Blocks for up to two grace windows, one after SIGTERM and one after SIGKILL.

  Args:
    pid: Process identifier whose whole group is torn down.

  Returns:
    True when at least one signal reached the group, False when the process was already gone
    or sits in the pump's own group.
  """
  # guard: the process is already gone — there is no group left to signal
  try:
    pgid = os.getpgid(pid)
  except ProcessLookupError:
    return False

  # guard: never signal the pump's own group — the target is always a spawn in its own session
  if pgid == os.getpgid(0):
    return False

  # each signal gets the grace window to take effect before the next one is sent
  signalled = False
  for sig in (signal.SIGTERM, signal.SIGKILL):
    # guard: the group vanished between signals, or holds only an exited process the system refuses to signal —
    # nothing left to escalate to
    try:
      os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError):
      return signalled
    signalled = True

    # the grace window: poll for the process to disappear before escalating to the next signal
    deadline = time.monotonic() + KILL_GRACE_SEC
    while time.monotonic() < deadline:
      # the process is gone — the signal did its job
      if not commit_guard.is_pid_alive(pid):
        return True
      # waiver: 0.05s is the liveness poll cadence, same floor the watchdog read loop uses
      time.sleep(0.05)
  return True


def kill_spawns_of(jdir: Path) -> int:
  """
  Terminate every process of a job that outlived its pump, its descendants included.

  Notes:
    - Reads the host process table through `ps` and signals process groups outside this process, never the
      pump itself.
    - Blocks for up to two kill grace windows per signalled process group.

  Args:
    jdir: Absolute directory of the job.

  Returns:
    The number of processes signalled; zero when the job has none or the process table cannot be read.
  """
  # every process of the job is stopped with its group; none is found when the process table cannot be read
  killed = 0
  for pid in commit_guard.find_spawn_pids(jdir) or []:
    if kill_pid_group(pid):
      killed += 1
  return killed


def settle_claims_of(repo: Path, claimant_pid: int, *, grace_sec: float = SETTLE_GRACE_SEC) -> list[str]:
  """
  Give the sessions of every open job claimed by a killed pump time to finish, then tear down the rest.

  Notes:
    - Reads the host process table through `ps` and signals process groups outside this process.
    - Blocks for up to the grace window per claimed bundle, plus the kill grace windows of its torn-down groups.

  Args:
    repo: Repository root whose expert job tree is searched.
    claimant_pid: Process identifier of the killed pump, as its claim marker records it.
    grace_sec: Seconds each claimed bundle's sessions get to finish before they are torn down.

  Returns:
    The `<expert>/<job>` keys of the jobs whose session had to be torn down.
  """

  # Domain(runtime.job-execution):
  # # A killed pump's sessions are settled before the next tick
  # An expert session runs in its own process session, so killing its pump on a routine timeout leaves the
  # session running unsupervised. Every open job the killed pump had claimed first gets a grace window in which
  # its session may finish and write its answer; whatever still runs at the end of the window is torn down.
  # When the host's process table cannot be read, the job is left to the dead-scan instead of waited on.

  # every open claim of the killed pump is settled in turn
  killed: list[str] = []
  for jdir in _claimed_bundles(repo, claimant_pid):
    # a bundle whose session had to be stopped is reported by its expert and job
    if _settle_bundle(jdir, grace_sec):
      killed.append(f"{jdir.parent.name}/{jdir.name}")
  return killed


def has_running_job(repo: Path) -> bool:
  """
  Report whether some expert job of a checkout is running right now.

  Guarantees:
    - A bundle counts as running only while the process that claimed it is alive; a claim by a gone process, or
      one that names no process, never counts.

  Args:
    repo: Repository root whose expert job tree is searched.

  Returns:
    True when a bundle is activated, not closed, and claimed by a process that is alive.
  """

  # Contract:
  # A bundle counts as running ONLY while the process that claimed it is alive: a claim by a gone process, or
  # one that names no process, NEVER counts, so a dead job never holds back work that waits for running jobs.

  base = repo / JOBS_BASE

  # one live open claim is enough
  return any(
    _is_running(base / expert / job) for expert in _list_dir(base) for job in _list_dir(base / expert)
  )


def _is_running(jdir: Path) -> bool:
  """
  Report whether a bundle is activated, open, and claimed by a live process.

  Args:
    jdir: Candidate bundle directory.

  Returns:
    True when the job is running; a claim marker that names no process counts as no claim.
  """
  # guard: a bundle never activated, or already closed, is not running
  if not (jdir / JobMarker.READY).exists() or any((jdir / marker).exists() for marker in _CLOSED_MARKERS):
    return False

  # the claim counts only while its claimant lives
  try:
    return commit_guard.is_pid_alive(int((jdir / JobMarker.PID).read_text(encoding = "utf-8")))
  except (OSError, ValueError):
    # no claim, or a marker that holds no process id
    return False


def _claimed_bundles(repo: Path, claimant_pid: int) -> list[Path]:
  """
  List the open job bundles whose claim marker names a given claimant.

  Args:
    repo: Repository root whose expert job tree is searched.
    claimant_pid: Process identifier the claim marker must hold.

  Returns:
    The bundle directories, in name order of expert then job.
  """
  # guard: a repository without a job tree has no claims
  base = repo / JOBS_BASE
  if not base.is_dir():
    return []

  # every `<expert>/<job>` directory whose claim names the claimant and which no marker closed yet
  bundles: list[Path] = []
  for expert in _list_dir(base):
    for job in _list_dir(base / expert):
      jdir = base / expert / job
      if _is_open_claim(jdir, claimant_pid):
        bundles.append(jdir)
  return bundles


def _list_dir(path: Path) -> list[str]:
  """
  List a directory's entry names in name order, treating a directory that cannot be listed as empty.

  Args:
    path: Directory to list.

  Returns:
    The entry names, sorted; empty when the path is not a directory, vanished, or cannot be read.
  """
  # a directory that vanished or cannot be read holds nothing to settle
  try:
    return sorted(os.listdir(path))
  except OSError:
    return []


def _is_open_claim(jdir: Path, claimant_pid: int) -> bool:
  """
  Return whether a bundle is claimed by a given claimant and not yet closed.

  Args:
    jdir: Candidate bundle directory.
    claimant_pid: Process identifier the claim marker must hold.

  Returns:
    True when the claim marker holds exactly that identifier and no closing marker exists.
  """
  # guard: a closed bundle's session is no longer the claimant's to settle
  if any((jdir / marker).exists() for marker in _CLOSED_MARKERS):
    return False

  # the claim marker must name the claimant; an unreadable or garbled marker names nobody
  try:
    return (jdir / JobMarker.PID).read_text(encoding = "utf-8").strip() == str(claimant_pid)
  except (OSError, ValueError):
    # a marker whose bytes are not text names no claimant either
    return False


def _settle_bundle(jdir: Path, grace_sec: float) -> bool:
  """
  Wait for a bundle's sessions to finish within a grace window, then tear down those still running.

  Notes:
    - Reads the host process table through `ps` and signals process groups outside this process.
    - Blocks for up to the grace window, plus the kill grace windows of its torn-down groups.

  Args:
    jdir: The claimed bundle directory.
    grace_sec: Seconds the sessions get to finish.

  Returns:
    True when at least one session was still running at the end of the window and was signalled.
  """
  # the process table is read again every poll interval until no session is left or the window closes
  deadline = time.monotonic() + grace_sec
  while True:
    pids = commit_guard.find_spawn_pids(jdir)
    # guard: no session is left, or the process table cannot be read and the dead-scan takes the job over
    if not pids:
      return False
    remaining = deadline - time.monotonic()
    # guard: the window is over; whatever still runs is torn down
    if remaining <= 0:
      break
    time.sleep(min(_SETTLE_POLL_SEC, remaining))

  # every session left is torn down; the bundle counts once any of them was signalled
  signalled = [ kill_pid_group(pid) for pid in pids ]
  return any(signalled)
