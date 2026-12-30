"""
Termination of a worker: SIGTERM as an exception, held back around a commit, and a child process that ends with it.
"""
from __future__ import annotations

import signal
import subprocess
from contextlib import contextmanager

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from types import FrameType

  from collections.abc import Iterator
  from pathlib import Path


# The text a termination carries, for the worker's stderr line and the traceback of an uncaught one
_TERMINATED_TEXT = "terminated by SIGTERM"
# How a child's output is read: UTF-8, undecodable bytes replaced, so odd output never raises
_ENCODING = "utf-8"
_DECODE_ERRORS = "replace"


# ----------------------------------------------------------------------------------------
class WorkerTerminated(BaseException):
  """
  The worker received SIGTERM and stops.

  A `BaseException`, so the broad `except Exception` boundaries of the worker do not swallow it and every rollback
  that catches `BaseException` still runs.
  """


# ----------------------------------------------------------------------------------------
class TerminationHold:
  """
  SIGTERM handler that stops the worker with `WorkerTerminated`, held back while a write and its commit finish.

  Installed once by a worker's entry point; code that writes a file and commits it wraps both in a hold, so a
  termination arriving meanwhile is raised only after the commit.
  """

  # The number of open holds; a termination arriving while any is open waits for the last to close
  _depth: int = 0
  # Whether a termination arrived during an open hold and is owed when the last one closes
  _pending: bool = False

  @classmethod
  def install(cls) -> None:
    """
    Make SIGTERM raise `WorkerTerminated` in the main thread, or once the open holds close.

    Notes:
      - Must be called from the main thread.
    """
    # the handler replaces the default, which ends the process with no rollback at all
    signal.signal(signal.SIGTERM, cls._on_term)

  @classmethod
  @contextmanager
  def hold(cls) -> Iterator[None]:
    """
    Hold back a termination until the block ends.

    Guarantees:
      - A SIGTERM that arrives inside the block does not interrupt it; `WorkerTerminated` is raised when the
        outermost open hold exits.
      - Holds nest; only the outermost exit raises the held termination.
      - Without `install` the hold changes nothing.

    Yields:
      Nothing; the caller's block runs while the hold is open.

    Raises:
      WorkerTerminated: When a SIGTERM arrived inside the outermost hold, at its exit.
    """

    # Contract:
    # A SIGTERM inside an open hold NEVER interrupts the block; it is raised as `WorkerTerminated` when the
    # outermost hold exits, so a write and its commit inside the hold either both land or the block's own
    # failure handling runs.

    # the block runs with the termination held back
    cls._depth += 1
    try:
      yield
    finally:
      cls._depth -= 1

      # the last hold to close raises a termination that arrived while it was open
      if cls._depth == 0 and cls._pending:
        cls._pending = False
        raise WorkerTerminated(_TERMINATED_TEXT)

  @classmethod
  def _on_term(cls, _signum: int, _frame: FrameType | None) -> None:
    """
    Raise the termination now, or mark it owed while a hold is open.

    Args:
      _signum: The signal number.
      _frame: The interrupted frame.

    Raises:
      WorkerTerminated: When no hold is open.
    """
    # guard: an open hold finishes its block first and raises on exit
    if cls._depth:
      cls._pending = True
      return
    raise WorkerTerminated(_TERMINATED_TEXT)


def run_child(argv: list[str], *, cwd: Path, input_text: str) -> subprocess.CompletedProcess[str]:
  """
  Run a child process that ends together with the worker.

  Guarantees:
    - A termination of the worker reaches the child as SIGTERM, and the call returns only after the child has ended,
      so nothing the child writes lands after the worker is gone.

  Args:
    argv: The child's command line.
    cwd: The directory the child runs in.
    input_text: The text given on the child's standard input.

  Returns:
    The finished child with its exit code and its output, undecodable bytes replaced.

  Raises:
    WorkerTerminated: When the worker received SIGTERM while the child ran; the child has ended by then.
    OSError: When the child cannot be started.
  """

  # Contract:
  # A termination of the worker reaches the child as SIGTERM, and the call returns or raises only after the child
  # has ended, so nothing the child writes lands after the worker is gone.

  # a termination while the child starts waits until the child is known, so it is never left behind; a session of its
  # own keeps a signal sent to the worker's group from reaching the child twice
  child: subprocess.Popen[str] | None = None
  try:
    with TerminationHold.hold():
      # waiver: the process must stay reachable after a termination breaks the wait below, which a `with` block that
      # waits on its own exit does not allow
      child = subprocess.Popen(  # pylint: disable=consider-using-with
          argv, cwd = cwd, stdin = subprocess.PIPE, stdout = subprocess.PIPE, stderr = subprocess.PIPE, text = True,
          encoding = _ENCODING, errors = _DECODE_ERRORS, start_new_session = True,
      )
    stdout, stderr = child.communicate(input_text)
  # waiver: broad catch -- an interrupt of any kind must end the child too; the error is re-raised unchanged
  except BaseException:
    # guard: a child that never started leaves nothing to stop
    if child is None:
      raise

    # the child rolls back or finishes its commit on its own; the worker leaves only after it
    with TerminationHold.hold():
      child.terminate()
      child.communicate()
    raise
  return subprocess.CompletedProcess(argv, child.returncode, stdout, stderr)
