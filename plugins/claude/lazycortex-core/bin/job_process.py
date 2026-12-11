from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# ----------------------------------------------------------------------------------------
class _File:
  """
  Names of the files one watched process keeps under the job's process directory.

  Attributes:
    DIR: The directory under the job dir that holds every watched process's files.
    STATE: Suffix of the file recording the started process: its name, pid, log and watcher pid.
    LOG: Suffix of the file the process's output goes to.
    STOP: Suffix of the file whose appearance asks the watcher to stop the process.
    DONE: Suffix of the file the watcher writes once the process is gone.
    ERROR: Suffix of the file the watcher writes when the process could not be started.
    TMP: Suffix of a state file still being written.
  """

  # the directory under the job dir that holds every watched process's files
  DIR = "processes"
  # the file recording the started process: its name, pid, log and watcher pid
  STATE = ".json"
  # the file the process's output goes to
  LOG = ".log"
  # the file whose appearance asks the watcher to stop the process
  STOP = ".stop"
  # the file the watcher writes once the process is gone
  DONE = ".done"
  # the file the watcher writes when the process could not be started
  ERROR = ".error"
  # a state file still being written
  TMP = ".tmp"


# ----------------------------------------------------------------------------------------
class _Key:
  """
  JSON keys of the state file and of the printed reports.

  Attributes:
    NAME: The process's name.
    PID: The process's pid.
    LOG: The path of the process's log.
    WATCHER: The watcher's pid.
    EXIT: The process's exit code.
    STOPPED: Names of the processes that are gone.
    RUNNING: Names of the processes still running.
  """

  # the process's name
  NAME = "name"
  # the process's pid
  PID = "pid"
  # the path of the process's log
  LOG = "log"
  # the watcher's pid
  WATCHER = "watcher"
  # the process's exit code
  EXIT = "exit"
  # names of the processes that are gone
  STOPPED = "stopped"
  # names of the processes still running
  RUNNING = "running"


# ----------------------------------------------------------------------------------------
class _Cmd:
  """
  Subcommands and flags of the command line.

  Attributes:
    START: Start a command under a watcher.
    STOP: Stop watched processes and wait until they are gone.
    WATCH: Run the watcher itself; started by `start`, never by hand.
    DIR: The job dir flag.
    NAME: The process name flag.
    TIMEOUT: The stop timeout flag.
    COMMAND: The command positional.
    PROG: The verb's name in usage lines.
    SUB: The attribute the chosen subcommand is parsed into.
    SEPARATOR: The token that ends the flags and starts the command.
  """

  # start a command under a watcher
  START = "start"
  # stop watched processes and wait until they are gone
  STOP = "stop"
  # run the watcher itself; started by `start`, never by hand
  WATCH = "watch"
  # the job dir flag
  DIR = "--dir"
  # the process name flag
  NAME = "--name"
  # the stop timeout flag
  TIMEOUT = "--timeout"
  # the command positional
  COMMAND = "command"
  # the verb's name in usage lines
  PROG = "job-process"
  # the attribute the chosen subcommand is parsed into
  SUB = "sub"
  # the token that ends the flags and starts the command
  SEPARATOR = "--"


# A process name: safe as a file name, never a hidden file or a path
_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# Seconds between two looks at a watched process or its files
_POLL_SECONDS = 0.2
# Seconds `start` waits for the watcher to report the process started
_START_WAIT_SECONDS = 10.0
# Seconds the watcher gives the process group to end after SIGTERM before SIGKILL
_TERM_GRACE_SECONDS = 10.0
# The default number of seconds `stop` waits for every process to be gone
_DEFAULT_STOP_TIMEOUT = 30.0


# ----------------------------------------------------------------------------------------
class JobProcessError(Exception):
  """
  A watched process could not be started or stopped as asked.
  """


# ----------------------------------------------------------------------------------------
class JobProcesses:
  """
  Background processes of one expert job, each run under a watcher that stops it when asked through a file.

  A job's sandbox lets a command signal only processes started by the same Bash call, so a process that must
  outlive its call cannot be stopped by its pid from a later one. The watcher starts with the process, in the same
  call, and stops it when the job asks.

  Responsibilities:
    - Start a named command in the background and report its pid and log path.
    - Stop one or every started process through its group, and report which are gone and which still run.
    - Keep each process's files under the job dir's process directory, where a later call finds them.

  Attributes:
    root: The process directory under the job dir that holds every watched process's files.
  """

  def __init__(self, *, job_dir: Path) -> None:
    """
    Bind the processes to one job dir.

    Args:
      job_dir: The job dir whose process directory holds the watched processes' files.
    """
    # every file of every watched process lives under this one directory
    self.root: Path = job_dir / _File.DIR

  def start(self, name: str, command: list[str]) -> dict:
    """
    Start a command in the background under a watcher and return once it runs.

    Notes:
      - Launches a detached watcher that runs the command in its own process group, output going to a log file.
      - Removes the files an earlier run of the same name left under the process directory.
      - Blocks until the watcher reports the command started, for at most a fixed number of seconds.

    Args:
      name: The process's name inside the job.
      command: The command and its arguments.

    Returns:
      The started process: its name, pid and log path.

    Raises:
      JobProcessError: If the name is invalid, a process of that name still runs, no command is given, or the
        command cannot be started.
    """

    # guard: a name that is not a plain file name would escape the process directory
    if not _NAME_RE.fullmatch(name):
      raise JobProcessError(f"invalid process name {name!r}: use letters, digits, '.', '_' and '-'")
    # guard: there is nothing to start without a command
    if not command:
      raise JobProcessError("no command given after --")
    # guard: one name stands for one running process
    if self._is_running(name):
      raise JobProcessError(f"process {name!r} is still running; stop it first")

    # the files of an earlier run under this name go, so the reports below are this run's
    self.root.mkdir(parents = True, exist_ok = True)
    for suffix in (_File.STATE, _File.STOP, _File.DONE, _File.ERROR, _File.LOG):
      self._path(name, suffix).unlink(missing_ok = True)

    # the watcher runs detached in its own session, inheriting this call's sandbox together with the process
    with open(os.devnull, "rb") as devnull_in, open(os.devnull, "wb") as devnull_out:
      # waiver: the watcher outlives this call by design; `start` only polls it and never closes it in a block
      watcher = subprocess.Popen(  # pylint: disable=consider-using-with
        [ sys.executable, str(Path(__file__).resolve()), _Cmd.WATCH, _Cmd.DIR, str(self.root.parent), _Cmd.NAME,
          name, _Cmd.SEPARATOR, *command ],
        stdin = devnull_in, stdout = devnull_out, stderr = devnull_out, start_new_session = True)

    # wait until the watcher reports the process started, or reports why it could not
    deadline = time.monotonic() + _START_WAIT_SECONDS
    while time.monotonic() < deadline:
      if (state := self._read_state(name)) is not None:
        return { _Key.NAME: name, _Key.PID: state[_Key.PID], _Key.LOG: state[_Key.LOG] }
      if (error := self._path(name, _File.ERROR)).is_file():
        raise JobProcessError(error.read_text(encoding = "utf-8").strip())
      if watcher.poll() is not None:
        raise JobProcessError(f"the watcher of {name!r} exited with code {watcher.returncode} before starting it")
      time.sleep(_POLL_SECONDS)

    # the watcher never answered: stop it so nothing is left behind
    watcher.kill()
    raise JobProcessError(f"process {name!r} did not start within {_START_WAIT_SECONDS:g} seconds")

  def watch(self, name: str, command: list[str]) -> int:
    """
    Run a command until it ends by itself or a stop is requested, then end its whole process group.

    Notes:
      - Blocks for as long as the command runs; meant to run as the detached watcher `start` launches.
      - On a stop request or the command's exit, sends SIGTERM to the whole group and SIGKILL after a grace period.
      - Writes the log, state, done and error files of the named process under the process directory.

    Args:
      name: The process's name inside the job.
      command: The command and its arguments.

    Returns:
      Process exit code: 0 once the process is gone, 1 when it could not be started.
    """

    # the process gets its own group, so a stop reaches every child it starts
    log = self._path(name, _File.LOG)
    try:
      with open(log, "wb") as out, open(os.devnull, "rb") as devnull_in:
        # waiver: the process runs until the stop request, far past this block; the loop below waits on it
        child = subprocess.Popen(command,  # pylint: disable=consider-using-with
                                 stdin = devnull_in, stdout = out, stderr = subprocess.STDOUT,
                                 start_new_session = True)
    except OSError as error:
      self._path(name, _File.ERROR).write_text(f"cannot start {command[0]!r}: {error}\n", encoding = "utf-8")
      return 1

    # the state file appears whole, so `start` never reads half of it
    state = { _Key.NAME: name, _Key.PID: child.pid, _Key.LOG: str(log), _Key.WATCHER: os.getpid() }
    tmp = self._path(name, _File.STATE + _File.TMP)
    tmp.write_text(json.dumps(state), encoding = "utf-8")
    tmp.replace(self._path(name, _File.STATE))

    # wait for the stop request or for the process to end by itself
    stop = self._path(name, _File.STOP)
    while not stop.exists() and child.poll() is None:
      time.sleep(_POLL_SECONDS)

    # the whole group gets SIGTERM and the grace period to end; the command is reaped as soon as it exits
    self._signal_group(child.pid, signal.SIGTERM)
    deadline = time.monotonic() + _TERM_GRACE_SECONDS
    while time.monotonic() < deadline and (child.poll() is None or self._has_group(child.pid)):
      time.sleep(_POLL_SECONDS)

    # whatever of the group outlived the grace period goes by force
    self._signal_group(child.pid, signal.SIGKILL)
    child.wait()

    # the done file is the job's proof the process is gone
    self._path(name, _File.DONE).write_text(json.dumps({ _Key.EXIT: child.returncode }), encoding = "utf-8")
    return 0

  def stop(self, name: str | None, timeout: float) -> dict:
    """
    Ask watched processes to stop and wait until each is gone.

    Guarantees:
      - The names in both lists of the report are sorted.

    Notes:
      - Writes a stop file for every named or started process that still runs.
      - Blocks until every one is gone or the timeout passes.

    Args:
      name: The one process to stop, or None for every process started under the job dir.
      timeout: Seconds to wait for every process to be gone.

    Returns:
      The sorted names of the processes that are gone and of those still running.

    Raises:
      JobProcessError: If the named process was never started under the job dir.
    """

    # the processes asked for: the one named, else every one that was started
    names = self._list_names()
    if name is not None:
      # guard: a name never started has nothing to stop
      if name not in names:
        raise JobProcessError(f"no process {name!r} was started under {self.root.parent}")
      names = [ name ]

    # every process still running gets its stop request
    for each in names:
      if self._is_running(each):
        self._path(each, _File.STOP).touch()

    # wait until every one is gone or the time is up
    deadline = time.monotonic() + timeout
    while any(self._is_running(each) for each in names) and time.monotonic() < deadline:
      time.sleep(_POLL_SECONDS)

    # each name lands on exactly one side
    running = sorted(each for each in names if self._is_running(each))
    return { _Key.STOPPED: sorted(set(names) - set(running)), _Key.RUNNING: running }

  def _path(self, name: str, suffix: str) -> Path:
    """
    Return the path of one file of a watched process.

    Args:
      name: The process's name.
      suffix: The file's suffix from `_File`.

    Returns:
      The file's path under the process directory.
    """
    return self.root / f"{name}{suffix}"

  def _list_names(self) -> list[str]:
    """
    List the names of every process started under the job dir.

    Returns:
      The names, sorted; empty when nothing was started.
    """

    # guard: no process directory means nothing was ever started
    if not self.root.is_dir():
      return []

    # a state file marks a process that started
    return sorted(entry[:-len(_File.STATE)] for entry in os.listdir(self.root) if entry.endswith(_File.STATE))

  def _read_state(self, name: str) -> dict | None:
    """
    Read the state file of a watched process.

    Args:
      name: The process's name.

    Returns:
      The recorded state, or None when the process has not started.
    """

    # guard: no state file means the process has not started
    path = self._path(name, _File.STATE)
    if not path.is_file():
      return None

    # the file is written whole, so a present one parses
    state = json.loads(path.read_text(encoding = "utf-8"))
    return state if isinstance(state, dict) else None

  def _is_running(self, name: str) -> bool:
    """
    Tell whether a watched process, or its watcher, is still alive.

    Args:
      name: The process's name.

    Returns:
      True while the process or its watcher runs; False once the watcher reported it gone, or both are dead.
    """

    # guard: a process that never started, or whose watcher reported it gone, does not run
    state = self._read_state(name)
    if state is None or self._path(name, _File.DONE).is_file():
      return False

    # a watcher killed from outside leaves no done file: then the pids decide
    return any(self._is_alive(state.get(key)) for key in (_Key.PID, _Key.WATCHER))

  @staticmethod
  def _is_alive(pid: object) -> bool:
    """
    Tell whether a pid names a live process, including one this sandbox may not signal.

    Args:
      pid: The pid as recorded in the state file.

    Returns:
      True when the process exists.
    """

    # guard: a missing or malformed pid names no process
    if not isinstance(pid, int) or pid <= 0:
      return False

    # signal 0 only asks; a refusal still proves the process exists
    try:
      os.kill(pid, 0)
    except ProcessLookupError:
      return False
    except PermissionError:
      return True
    return True

  @staticmethod
  def _signal_group(pid: int, sig: signal.Signals) -> None:
    """
    Send a signal to the process group a watched process leads, if any member is left.

    Args:
      pid: The process's pid, which is also its group id.
      sig: The signal to send.
    """

    # a group that is already empty, or holds only exited members the system refuses to signal, needs nothing
    try:
      os.killpg(pid, sig)
    except (ProcessLookupError, PermissionError):
      pass

  @staticmethod
  def _has_group(pid: int) -> bool:
    """
    Tell whether any member of the process group a watched process leads is still alive.

    Args:
      pid: The process's pid, which is also its group id.

    Returns:
      True while the group has a member that can still be signalled.
    """

    # signal 0 only asks; an empty group, or one of exited members only, answers with a refusal
    try:
      os.killpg(pid, 0)
    except (ProcessLookupError, PermissionError):
      return False
    return True


def _parse(argv: list[str]) -> argparse.Namespace:
  """
  Parse the command line of the `job-process` verb.

  Args:
    argv: The argument tail after the verb.

  Returns:
    The parsed arguments.
  """

  # one subcommand each for starting, stopping, and the watcher `start` launches
  parser = argparse.ArgumentParser(prog = _Cmd.PROG)
  subs = parser.add_subparsers(dest = _Cmd.SUB, required = True)
  for sub in (_Cmd.START, _Cmd.WATCH):
    each = subs.add_parser(sub)
    each.add_argument(_Cmd.DIR, required = True, type = Path)
    each.add_argument(_Cmd.NAME, required = True)
    each.add_argument(_Cmd.COMMAND, nargs = argparse.REMAINDER)
  stop = subs.add_parser(_Cmd.STOP)
  stop.add_argument(_Cmd.DIR, required = True, type = Path)
  stop.add_argument(_Cmd.NAME, default = None)
  stop.add_argument(_Cmd.TIMEOUT, type = float, default = _DEFAULT_STOP_TIMEOUT)

  # the command after `--` arrives with the separator in front
  args = parser.parse_args(argv)
  command = getattr(args, _Cmd.COMMAND, None)
  if command and command[0] == _Cmd.SEPARATOR:
    args.command = command[1:]
  return args


def main(argv: list[str]) -> int:
  """
  Run one `job-process` subcommand: start a watched process, stop watched processes, or be the watcher.

  Args:
    argv: The argument tail after the verb.

  Returns:
    Process exit code: 0 on success, 1 when a process could not be started or stopped as asked.
  """

  # the processes of the named job dir
  args = _parse(argv)
  processes = JobProcesses(job_dir = args.dir)

  # the watcher runs until its process is gone
  if args.sub == _Cmd.WATCH:
    return processes.watch(args.name, args.command)

  # start and stop print one JSON object; a refusal prints one error line
  try:
    if args.sub == _Cmd.START:
      print(json.dumps(processes.start(args.name, args.command)))
      return 0
    report = processes.stop(args.name, args.timeout)
  except JobProcessError as error:
    print(f"error: {error}", file = sys.stderr)
    return 1

  # the stop report, and success only when nothing is left running
  print(json.dumps(report))
  return 0 if not report[_Key.RUNNING] else 1


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
