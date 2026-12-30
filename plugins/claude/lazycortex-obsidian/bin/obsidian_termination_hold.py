"""
SIGTERM handling for the obsidian plugin's routine workers.

The runtime daemon asks a routine that ran past its time to stop with SIGTERM and kills it only after a grace period.
A worker that listens turns the request into `WorkerTerminated`, and holds it back while a write and its commit finish.
"""

from __future__ import annotations

import signal
import threading
from contextlib import contextmanager

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from types import FrameType

  from collections.abc import Iterator


# The text a termination carries, for the worker's result and stderr line
_TERMINATED_TEXT = "terminated by SIGTERM"


# ----------------------------------------------------------------------------------------
class WorkerTerminated(BaseException):
  """
  Request for the worker to stop, raised when it receives SIGTERM.

  The broad `except Exception` boundaries of the worker do not swallow it.
  """


# ----------------------------------------------------------------------------------------
class TerminationHold:
  """
  SIGTERM handler that stops the worker with `WorkerTerminated`, held back while a step that must land whole runs.

  Notes:
    - One state serves the whole process; callers use the class itself and create no instance.
  """

  # The number of open holds; a termination arriving while any is open waits for the last to close
  _depth: int = 0
  # Whether a termination arrived during an open hold and is owed when the last one closes
  _pending: bool = False
  # Whether the worker is already stopping, so a repeated request never interrupts its clean-up
  _stopping: bool = False

  @classmethod
  @contextmanager
  def listen(cls) -> Iterator[None]:
    """
    Turn SIGTERM into `WorkerTerminated` for the time of the block and put the previous handler back afterwards.

    Guarantees:
      - In the main thread, only the first SIGTERM of a block raises `WorkerTerminated`; a later one never
        interrupts the clean-up the first one started.

    Notes:
      - Outside the main thread the block runs with the handler in force unchanged, because a handler can be set
        from the main thread alone.
      - Only the first SIGTERM of a block raises; a later one is ignored while the worker stops.

    Yields:
      Nothing; the caller's block runs while the handler is in force.
    """

    # Contract:
    # In the main thread, only the first SIGTERM of a block raises `WorkerTerminated`; a later one is ignored, so it
    # NEVER interrupts the clean-up the first one started.

    # guard: a handler can be set from the main thread alone
    if threading.current_thread() is not threading.main_thread():
      yield
      return

    # every block starts with no termination seen, whatever an earlier one left behind
    cls._depth, cls._pending, cls._stopping = 0, False, False
    previous = signal.signal(signal.SIGTERM, cls._on_term)
    try:
      yield
    finally:
      # a handler set outside Python reads as None and cannot be put back, so the default stands in for it
      signal.signal(signal.SIGTERM, previous if previous is not None else signal.SIG_DFL)

  @classmethod
  @contextmanager
  def hold(cls) -> Iterator[None]:
    """
    Hold back a termination until the block ends.

    Guarantees:
      - A SIGTERM that arrives inside the block does not interrupt it; `WorkerTerminated` is raised when the
        outermost open hold exits.
      - A write and its commit made inside the block either both land or the block's own failure handling runs.

    Notes:
      - A termination owed at the exit of the outermost hold replaces an exception leaving the block.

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
        cls._pending, cls._stopping = False, True
        raise WorkerTerminated(_TERMINATED_TEXT)

  @classmethod
  def _on_term(cls, _signum: int, _frame: FrameType | None) -> None:
    """
    Raise the termination now, or mark it owed while a hold is open.

    Args:
      _signum: The signal number.
      _frame: The interrupted frame.

    Raises:
      WorkerTerminated: When no hold is open and the worker is not stopping yet.
    """
    # guard: the worker is already stopping, and its clean-up must finish
    if cls._stopping:
      return

    # guard: an open hold finishes its block first and raises on exit
    if cls._depth:
      cls._pending = True
      return
    cls._stopping = True
    raise WorkerTerminated(_TERMINATED_TEXT)
