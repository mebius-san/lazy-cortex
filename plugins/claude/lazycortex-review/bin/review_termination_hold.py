from __future__ import annotations

import signal
from contextlib import contextmanager

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from types import FrameType

  from collections.abc import Iterator


# The text a termination carries, for the worker's stderr line and the traceback of an uncaught one
_TERMINATED_TEXT = "terminated by SIGTERM"


# ----------------------------------------------------------------------------------------
class WorkerTerminated(BaseException):
  """
  The worker received SIGTERM and stops.

  A `BaseException`, so the broad `except Exception` boundaries of the worker do not swallow it and every rollback
  that catches it still runs.
  """


# ----------------------------------------------------------------------------------------
class TerminationHold:
  """
  SIGTERM handler that stops the worker with `WorkerTerminated`, held back while a step that must land whole runs.

  Installed once by a worker's entry point. Code whose step must land whole wraps it in a hold, so a
  termination that arrives meanwhile is raised only after the step.
  """

  # Domain(review.coordinator):
  # # A stopped worker never leaves a document written and uncommitted
  # The runtime asks a worker that ran past its time to stop before it kills it, and gives it a short grace to
  # finish. A commit under way and the request to a writer finish first, and the worker stops right after.
  # Anywhere else it stops at once. A review document it had begun to change is put back when no writer was asked
  # yet, and committed as it stands when one was. A document left written but uncommitted would leave the
  # repository dirty, and the runtime halts every routine of the repository on a dirty tree.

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
