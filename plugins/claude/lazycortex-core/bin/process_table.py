"""
Reader of the host's process table that asks the kernel itself.

The `ps` tool runs with the superuser's rights, and the sandbox of an expert job refuses to start such a tool. The
kernel answers the same questions directly inside the sandbox: through `sysctl` on macOS and through `/proc` on
Linux. On a system that is not macOS and has no `/proc` directory the table is reported as unreadable.
"""
from __future__ import annotations

from typing import NamedTuple

import ctypes
import os
import struct
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# Where Linux keeps one directory per process.
_PROC_DIR = Path("/proc")
# The state letter Linux gives an exited process nobody reaped yet.
_PROC_ZOMBIE = "Z"
# The value `sys.platform` has on macOS.
_MACOS = "darwin"

# The macOS `sysctl` names: the kernel's process table, whole or for one process, and a process's arguments.
_CTL_KERN = 1
_KERN_PROC = 14
_KERN_PROC_ALL = 0
_KERN_PROC_PID = 1
_KERN_PROCARGS2 = 49
# The size of one macOS process record and the offsets of the fields read from it, on every 64-bit Mac.
_RECORD_SIZE = 648
_STATE_OFFSET = 36
_PID_OFFSET = 40
_PARENT_OFFSET = 560
_GROUP_OFFSET = 564
# The `struct` format of one C int, the type of the numbers read from the kernel's blocks.
_C_INT = "i"
# The state macOS gives an exited process nobody reaped yet.
_STATE_ZOMBIE = 5
# The most bytes macOS hands out for the arguments and the environment of one process.
_ARGS_MAX = 1 << 20
# How many times a table that outgrew its buffer is asked for again, and the records added to the buffer each time.
_TABLE_TRIES = 5
_TABLE_SLACK = 64
# How many integers name the arguments of one process in a `sysctl` call.
_ARGS_NAME_LENGTH = 3


class ProcessRow(NamedTuple):
  """
  One running process as the kernel describes it.

  Attributes:
    pid: Process id.
    parent: Id of the parent process.
    group: Id of the process group.
    arguments: Command line, split into arguments; empty when there is none or the host does not disclose it.
    environment: Environment as `NAME=value` entries; empty when there is none or the host does not disclose it.
  """
  # the process id
  pid: int
  # the id of the parent process
  parent: int
  # the id of the process group
  group: int
  # the command line, one entry per argument; empty when the host does not disclose it
  arguments: tuple[str, ...]
  # the environment as `NAME=value` entries; empty when the host does not disclose it
  environment: tuple[str, ...]


def read_processes() -> list[ProcessRow] | None:
  """
  Read every running process of the host.

  Guarantees:
    - A table that cannot be read, or that does not show this very process with its command line, is reported as
      None, never as an empty or partial list.
    - A process that exited and only waits to be reaped is not listed.

  Notes:
    - macOS may withhold the command line and the environment of another user's process, and the environment of some
      processes of the same user, such as system binaries. Linux may withhold the environment of another user's
      process and of a non-dumpable process of the same user, such as `ssh-agent`. A host may restrict either system
      further. A listed process has each withheld field empty.
    - macOS pads the program path with null bytes, so an empty first argument, like any empty one right after it,
      cannot be told from the padding and is dropped. For each dropped argument, a disclosed environment loses its
      first remaining entry: that entry stands at the end of the arguments and is missing from the environment.

  Returns:
    One row per running process; None when the table cannot be read.
  """

  # Contract:
  # A table that cannot be read, or that does not show this very process with its command line, MUST be reported
  # as None and NEVER as an empty or partial list: a caller takes a missing process for an exited one.

  # Contract:
  # A process that exited and only waits to be reaped is NEVER listed.

  if sys.platform == _MACOS:
    rows = _read_macos(_KERN_PROC_ALL, 0)
  elif _PROC_DIR.is_dir():
    # guard: a directory that refuses its listing is no account of the processes
    try:
      entries = os.listdir(_PROC_DIR)
    except OSError:
      return None

    # one row per numbered directory the host discloses
    rows = [ row for entry in entries if entry.isdigit() and (row := _read_linux(int(entry))) ]
  else:
    return None

  # guard: a table without this process, or one that hides its arguments, hides others too
  if not any(row.pid == os.getpid() and row.arguments for row in rows or []):
    return None
  return rows


def read_process(pid: int) -> ProcessRow | None:
  """
  Read one running process.

  Args:
    pid: The process id.

  Returns:
    The process; None when it is not running or the host does not disclose it.
  """
  if sys.platform == _MACOS:
    rows = _read_macos(_KERN_PROC_PID, pid)
    return rows[0] if rows else None
  return _read_linux(pid)


def _read_linux(pid: int) -> ProcessRow | None:
  """
  Read one process from `/proc`.

  Args:
    pid: The process id.

  Returns:
    The process; None when it exited or `/proc` does not show it.
  """
  folder = _PROC_DIR / str(pid)
  # guard: the process may exit between the listing and this read
  try:
    # waiver: the kernel's own file name, not a domain constant
    stat = (folder / "stat").read_text(encoding = "utf-8", errors = "replace")
  except OSError:
    return None

  # the program name in parentheses may hold spaces and parentheses, so the fields are counted after the last one
  state, parent, group = stat.rpartition(")")[2].split()[:3]

  # guard: an exited process nobody reaped yet is not running
  if state == _PROC_ZOMBIE:
    return None

  # the command line and the environment stand in files of their own
  # waiver: the kernel's own file names, not domain constants
  return ProcessRow(
    pid, int(parent), int(group), _read_entries(folder / "cmdline"), _read_entries(folder / "environ"),
  )


def _read_entries(path: Path) -> tuple[str, ...]:
  """
  Read a `/proc` file of null-terminated entries.

  Args:
    path: The file.

  Returns:
    The entries; none when the host does not let this user read the file.
  """
  try:
    raw = path.read_bytes()
  except OSError:
    return ()
  return tuple(os.fsdecode(entry) for entry in raw.removesuffix(b"\0").split(b"\0")) if raw else ()


def _read_macos(kind: int, argument: int) -> list[ProcessRow] | None:
  """
  Read processes from the macOS kernel.

  Args:
    kind: Which processes to ask for, the whole table or one process.
    argument: The process id when one process is asked for, else 0.

  Returns:
    One row per running process; None when the kernel refused.
  """
  libc = ctypes.CDLL(None, use_errno = True)
  table = _ask_table(libc, kind, argument)
  # guard: a refused table is no account of the processes
  if table is None:
    return None

  # one buffer serves every process: the kernel fills it anew each time
  buffer = ctypes.create_string_buffer(_ARGS_MAX)
  rows: list[ProcessRow] = []
  for start in range(0, len(table) - _RECORD_SIZE + 1, _RECORD_SIZE):
    # guard: an exited process nobody reaped yet is not running
    if table[start + _STATE_OFFSET] == _STATE_ZOMBIE:
      continue
    pid, parent, group = (
      struct.unpack_from(_C_INT, table, start + offset)[0]
      for offset in ( _PID_OFFSET, _PARENT_OFFSET, _GROUP_OFFSET )
    )
    rows.append(ProcessRow(pid, parent, group, *_read_macos_arguments(libc, pid, buffer)))
  return rows


def _ask_table(libc: ctypes.CDLL, kind: int, argument: int) -> bytes | None:
  """
  Ask the macOS kernel for its process records.

  Args:
    libc: The C library.
    kind: Which processes to ask for.
    argument: The process id when one process is asked for, else 0.

  Returns:
    The records, one after another; None when the kernel refused.
  """
  name = (ctypes.c_int * 4)(_CTL_KERN, _KERN_PROC, kind, argument)
  for attempt in range(1, _TABLE_TRIES + 1):
    # the size the table has now, and room for the processes that start before it is read
    size = ctypes.c_size_t(0)
    if libc.sysctl(name, len(name), None, ctypes.byref(size), None, ctypes.c_size_t(0)) != 0:
      return None
    size.value += attempt * _TABLE_SLACK * _RECORD_SIZE
    buffer = ctypes.create_string_buffer(size.value)
    if libc.sysctl(name, len(name), buffer, ctypes.byref(size), None, ctypes.c_size_t(0)) == 0:
      return ctypes.string_at(buffer, size.value)
  return None


def _read_macos_arguments(
    libc: ctypes.CDLL, pid: int, buffer: ctypes.Array[ctypes.c_char],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
  """
  Read the command line and the environment of a macOS process.

  Args:
    libc: The C library.
    pid: The process id.
    buffer: The buffer the kernel fills.

  Returns:
    The arguments and the environment entries, each empty when the kernel does not disclose it.
  """
  name = (ctypes.c_int * _ARGS_NAME_LENGTH)(_CTL_KERN, _KERN_PROCARGS2, pid)
  size = ctypes.c_size_t(len(buffer))
  # guard: another user's process, or one that exited meanwhile, discloses nothing
  if libc.sysctl(name, len(name), buffer, ctypes.byref(size), None, ctypes.c_size_t(0)) != 0:
    return (), ()
  raw = ctypes.string_at(buffer, size.value)

  # guard: a block without the argument count holds nothing to read
  head = struct.calcsize(_C_INT)
  if len(raw) <= head:
    return (), ()
  count = struct.unpack_from(_C_INT, raw)[0]

  # the program path and its padding come first, then the arguments, then the environment up to an empty entry
  entries = raw[head:].partition(b"\0")[2].lstrip(b"\0").split(b"\0")
  environment = entries[count:]
  if b"" in environment:
    environment = environment[:environment.index(b"")]
  return tuple(map(os.fsdecode, entries[:count])), tuple(map(os.fsdecode, environment))
