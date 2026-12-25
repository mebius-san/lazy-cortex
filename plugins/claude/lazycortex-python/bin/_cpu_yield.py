"""
Lowering of the scheduling priority of background runs, such as a test run or a profiling run.

Imported, it offers the lowering to another module. Run as a script with an interpreter's arguments, it runs
the same interpreter with them at the lowered priority, so the program they name and every process that program
starts yield the CPU to the rest of the machine.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# Niceness a background process runs at on POSIX, unless it already runs at a higher one
BACKGROUND_NICENESS = 10

# Windows priority class a background process is moved to
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000

# Windows priority class below the target one; a process already there is left alone
IDLE_PRIORITY_CLASS = 0x00000040


# ----------------------------------------------------------------------------------------
def lower_priority() -> None:
  """
  Lower the scheduling priority of the current process.

  Background work, such as a test run or a profiling run, gives the CPU up to whatever else runs on the machine.

  Guarantees:
    - The priority of the current process is only ever lowered, to a fixed background target rather than by
      a fixed step; a process already at or below that target is left unchanged.
    - A refusal by the system to change the priority never raises.

  Notes:
    - The target is the below-normal priority class on Windows and a niceness of `10` elsewhere.
    - The lowering is best-effort: when the system refuses it, the priority stays as it was.
    - Processes spawned afterwards inherit the lowered priority.
  """

  # Contract:
  # The priority of the current process MUST only ever be lowered, and it is lowered to a fixed
  # background target, never by a fixed step. A process whose priority is already at or below
  # that target is left unchanged.

  # Contract:
  # A refusal by the system to change the priority NEVER raises to the caller.

  # Domain(pytool.host-load):
  # # Test and profiling run priority
  # A test run or a profiling run is background work: it must give the processor up to whatever
  # the operator is doing interactively on the same machine. A cap on the number of parallel
  # workers cannot guarantee that, because several runs started at once from different sessions
  # add up to more runnable processes than the machine has cores. So every process of such a run
  # lowers its own scheduling priority, and everything it spawns inherits the lowered priority. On
  # POSIX the process raises its niceness to `10`; on Windows it moves to the below-normal
  # priority class. The lowering never goes the other way: a process that already runs at a
  # lower priority than the target keeps it.

  # Windows has no niceness: there the process moves to the below-normal priority class
  if sys.platform == "win32":
    # the signatures are declared because ctypes defaults every result to a C `int`, which
    # truncates the 64-bit process handle `GetCurrentProcess` returns
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.GetPriorityClass.argtypes = [ ctypes.c_void_p ]
    kernel32.GetPriorityClass.restype = ctypes.c_ulong
    kernel32.SetPriorityClass.argtypes = [ ctypes.c_void_p, ctypes.c_ulong ]

    # an idle-class process is already below the target; a failed call leaves the priority as it was
    if kernel32.GetPriorityClass(kernel32.GetCurrentProcess()) != IDLE_PRIORITY_CLASS:
      kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)

    # the niceness path below is POSIX-only
    return

  # niceness is relative, so only the missing part up to the target is added; lowering the
  # priority is best-effort and a refusal by the system must never fail the run
  try:
    if (current := os.nice(0)) < BACKGROUND_NICENESS:
      os.nice(BACKGROUND_NICENESS - current)
  except OSError:
    pass


# ----------------------------------------------------------------------------------------
def main(argv: list[str]) -> int:
  """
  Run a program under the current interpreter as background work.

  The program and every process it starts yield the CPU to the rest of the machine.

  Notes:
    - The priority of the current process is lowered.
    - Outside Windows the current process is replaced, so the call does not return.
    - On Windows the call blocks until the interpreter, run as a child process, exits.

  Args:
    argv: Arguments of the interpreter: a script or `-m` and a module, with the program's own arguments.

  Returns:
    The exit code of the interpreter, on Windows only.

  Raises:
    OSError: If the interpreter cannot be started.
  """
  # the priority is lowered first, so the interpreter started below inherits it
  lower_priority()
  command = [ sys.executable, *argv ]

  # outside Windows the interpreter takes this process over, and with it the signals and the exit code
  if sys.platform != "win32":
    os.execv(sys.executable, command)

  # Windows cannot replace a process: a replaced parent would end before its child, so the child is waited for
  return subprocess.call(command)


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
