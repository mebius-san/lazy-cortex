#!/usr/bin/env python3
"""
Icon callbacks answered by one long-lived interpreter instead of a process per note.

`CallbackSession` is the worker's side: it launches this same file once per Python callback script and passes it one
request per note. Run as a script, the file is the other side: it executes the callback for every request as if it had
just been launched, with its own standard input, output and exit code. A callback in another language, or one that ends
its interpreter, is launched as a process of its own for every request.
"""

from __future__ import annotations

import atexit
import json
import os
import runpy
import site
import subprocess
import sys
import tempfile
import threading
import traceback
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import IO, Self
  from types import TracebackType


class _Wire:
  """
  Keys of the one-line JSON messages the session and its host exchange.

  Attributes:
    INPUT: The text the callback reads from its standard input.
    CODE: The callback's exit code.
    STDOUT: The text the callback wrote to its standard output.
    STDERR: The text the callback wrote to its standard error.
  """

  # The text the callback reads from its standard input
  INPUT = "input"
  # The callback's exit code
  CODE = "code"
  # The text the callback wrote to its standard output
  STDOUT = "stdout"
  # The text the callback wrote to its standard error
  STDERR = "stderr"


# The encoding of the messages and of what a callback reads and writes, and how undecodable output is read
_ENCODING, _DECODE_ERRORS = "utf-8", "replace"
# The standard descriptors a callback reads and writes through, in order: input, output, error
_STANDARD_FDS = ( 0, 1, 2 )


# ----------------------------------------------------------------------------------------
# The worker's side
# ----------------------------------------------------------------------------------------

class CallbackSession:
  """
  The callbacks of one worker run, each Python script kept loaded between its requests.

  Used as a context manager; the interpreters it keeps loaded end with the `with` block.

  Guarantees:
    - A callback that ran past its time once is never waited for again in the same session.

  Notes:
    - A script that ends its interpreter cannot stay loaded and is launched anew for every request.
  """

  def __init__(self, cwd: Path):
    """
    Prepare a session; no process is started until the first request.

    Args:
      cwd: The directory every callback runs in.
    """
    self._cwd = cwd
    # the running host of each command line
    self._hosts: dict[tuple[str, ...], subprocess.Popen[bytes]] = {}
    # the command lines whose script ends its interpreter, launched anew for every request
    self._unhosted: set[tuple[str, ...]] = set()
    # the command lines that ran past their time in this session
    self._timed_out: set[tuple[str, ...]] = set()

  def __enter__(self) -> Self:
    """
    Open the session for a `with` block, at whose end the loaded interpreters are stopped.

    Returns:
      The session itself.
    """
    return self

  def __exit__(self, kind: type[BaseException] | None, error: BaseException | None,
               trace: TracebackType | None) -> None:
    """
    End every host the session started.

    Args:
      kind: The class of the exception leaving the block, or None.
      error: The exception leaving the block, or None.
      trace: Its traceback, or None.
    """
    for host in self._hosts.values():
      self._end(host)
    self._hosts.clear()

  def is_timed_out(self, argv: list[str]) -> bool:
    """
    Report whether a callback already ran past its time in this session.

    Args:
      argv: The callback's command line.

    Returns:
      True when an earlier request of that command line timed out in the session.
    """
    return tuple(argv) in self._timed_out

  def run(self, argv: list[str], payload: str, timeout: float) -> subprocess.CompletedProcess[str]:
    """
    Answer one request with the callback.

    Guarantees:
      - A callback that ran past its time once is never waited for again in the session; every later request of
        it fails at once.

    Notes:
      - Starts processes and blocks until the callback answers or its time is up.
      - A callback that ends its interpreter, or leaves a thread running, is executed twice for the first request
        that meets it, and that request may take up to twice `timeout`.

    Args:
      argv: The callback's command line; its first item is the interpreter and its last the script.
      payload: The text the callback reads from its standard input.
      timeout: Seconds the callback may take.

    Returns:
      The callback's exit code and its output, those of a launch of its own unless a library module it uses kept
      something from an earlier request.

    Raises:
      subprocess.TimeoutExpired: When the callback took longer, now or earlier in the session.
      OSError: When the callback cannot be started.
    """

    # Contract:
    # A callback that ran past its time once MUST NEVER be waited for again in the same session; every later
    # request of it raises `subprocess.TimeoutExpired` at once, so one hanging callback costs a run one wait.

    # guard: the callback already hung once, and waiting for it on every note would use up the run's time
    key = tuple(argv)
    if key in self._timed_out:
      raise subprocess.TimeoutExpired(argv, timeout)
    try:
      # only an existing script of this very interpreter can be served by a host
      if argv[0] == sys.executable and key not in self._unhosted and Path(argv[-1]).is_file():
        answer = self._ask(key, payload, timeout)
        if answer is not None:
          return answer

        # the script ended its interpreter, so it is launched on its own from now on
        self._unhosted.add(key)
      return subprocess.run(argv, input = payload, cwd = self._cwd, capture_output = True, text = True,
                            timeout = timeout, check = False, encoding = _ENCODING, errors = _DECODE_ERRORS)
    except subprocess.TimeoutExpired:
      self._timed_out.add(key)
      raise

  def _ask(self, key: tuple[str, ...], payload: str, timeout: float) -> subprocess.CompletedProcess[str] | None:
    """
    Pass one request to the host of a script, starting the host when none runs.

    Args:
      key: The callback's command line.
      payload: The text the callback reads from its standard input.
      timeout: Seconds the callback may take.

    Returns:
      The callback's exit code and output, or None when the host ended without an answer.

    Raises:
      subprocess.TimeoutExpired: When the callback took longer.
      OSError: When the host cannot be started.
    """
    # the host runs this very file, with the interpreter flags the script asks for
    host = self._hosts.get(key)
    if host is None:
      # waiver: the process outlives this call and is ended by `_end`, so no `with` block can own it
      # pylint: disable-next=consider-using-with
      host = subprocess.Popen([ *key[:-1], str(Path(__file__).resolve()), key[-1] ], cwd = self._cwd,
                              stdin = subprocess.PIPE, stdout = subprocess.PIPE, stderr = subprocess.DEVNULL)
      self._hosts[key] = host

    # the host is killed at the time limit, which ends the read below
    has_expired = threading.Event()

    def _expire() -> None:
      has_expired.set()
      host.kill()

    # the request goes out and the answer is waited for under that limit
    timer = threading.Timer(timeout, _expire)
    timer.start()
    line = b""
    try:
      if host.stdin is not None and host.stdout is not None:
        host.stdin.write(json.dumps({ _Wire.INPUT: payload }).encode(_ENCODING) + b"\n")
        host.stdin.flush()
        line = host.stdout.readline()
    # waiver: a host that ended early closes its pipe; the missing answer below says so
    except OSError:
      pass
    finally:
      timer.cancel()

    # an answer that arrived whole counts, whatever the timer did meanwhile
    if line.endswith(b"\n"):
      answer = json.loads(line)
      if has_expired.is_set():
        self._end(self._hosts.pop(key))
      return subprocess.CompletedProcess(list(key), answer[_Wire.CODE], answer[_Wire.STDOUT], answer[_Wire.STDERR])

    # the host is gone, either stopped at the time limit or ended by the script itself
    self._end(self._hosts.pop(key))
    if has_expired.is_set():
      raise subprocess.TimeoutExpired(list(key), timeout)
    return None

  @staticmethod
  def _end(host: subprocess.Popen[bytes]) -> None:
    """
    End one host and release its pipes.

    Args:
      host: The host's process.
    """
    host.kill()
    host.wait()
    for stream in ( host.stdin, host.stdout ):
      # a pipe with an unsent request fails to flush on close, and the request no longer matters
      try:
        if stream is not None:
          stream.close()
      # waiver: the host is dead, so an unflushed request is nobody's loss
      except OSError:
        pass


# ----------------------------------------------------------------------------------------
# The host's side
# ----------------------------------------------------------------------------------------

def _run_script(script: str, payload: str) -> dict[str, int | str]:
  """
  Execute a callback script once, with standard streams of its own.

  Notes:
    - The process's standard descriptors and `sys` streams stay redirected after the call.
    - What the script changes in the import path, arguments, working directory or environment stays changed.

  Args:
    script: Path of the callback script.
    payload: The text the script reads from its standard input.

  Returns:
    The answer message: the exit code and what the script and its child processes wrote.
  """
  with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
    source.write(payload.encode(_ENCODING))
    source.flush()
    source.seek(0)

    # the descriptors themselves are redirected, so a child process of the script writes to the same place
    for stream, fd in zip(( source, out, err ), _STANDARD_FDS, strict = True):
      os.dup2(stream.fileno(), fd)
    sys.stdin, sys.stdout, sys.stderr = _open_standard()

    # the script runs as the main module and ends the way a launched one would
    code = 0
    try:
      # waiver: Python's own name of the main module
      runpy.run_path(script, run_name = "__main__")
    except SystemExit as stop:
      # a text exit status is printed and means failure, as the interpreter itself treats it
      if isinstance(stop.code, str):
        sys.stderr.write(f"{stop.code}\n")
      code = stop.code if isinstance(stop.code, int) else int(stop.code is not None)
    # waiver: a launched script reports any uncaught exception as a traceback and exit 1, and so does the host
    except BaseException:  # pylint: disable=broad-exception-caught
      traceback.print_exc()
      code = 1

    # guard: only an ending interpreter stops the threads of a script in the right order, so this one ends unanswered
    if threading.active_count() > 1:
      os._exit(1)

    # an interpreter that ends runs the exit hooks first
    # waiver: the public interface offers no way to run the hooks while the interpreter goes on
    atexit._run_exitfuncs()  # pylint: disable=protected-access

    # what is still buffered belongs to the answer
    for writer in ( sys.stdout, sys.stderr ):
      writer.flush()

    # a POSIX system hands on only the low byte of an exit code
    # waiver: stdlib platform name
    if os.name == "posix":
      # waiver: the low byte, the width POSIX gives an exit code
      code &= 0xFF
    return { _Wire.CODE: code, _Wire.STDOUT: _read_back(out), _Wire.STDERR: _read_back(err) }


def _open_standard() -> tuple[IO[str], IO[str], IO[str]]:
  """
  Open fresh text streams over the standard descriptors.

  Returns:
    The input, output and error streams; closing one leaves its descriptor open.
  """
  source, out, err = _STANDARD_FDS
  # waiver: the streams become the standard ones of the script and outlive this call, so no `with` block can own them
  # pylint: disable=consider-using-with
  return (open(source, encoding = _ENCODING, closefd = False),
          # waiver: stdlib open-mode idiom
          open(out, "w", encoding = _ENCODING, closefd = False),
          # waiver: stdlib open-mode and error-mode idioms
          open(err, "w", encoding = _ENCODING, errors = "backslashreplace", closefd = False))


def _read_back(stream: IO[bytes]) -> str:
  """
  Read what was written to a redirected stream.

  Args:
    stream: The file the descriptor was redirected to.

  Returns:
    The whole content as text, undecodable bytes replaced and every line break read as a newline.
  """
  stream.seek(0)
  return stream.read().decode(_ENCODING, _DECODE_ERRORS).replace("\r\n", "\n").replace("\r", "\n")


def _find_library_folders() -> tuple[str, ...]:
  """
  Find the folders of the interpreter's own library and of the installed packages.

  Returns:
    The folders, each with a trailing separator.
  """
  folders = [ sys.prefix, sys.base_prefix, sys.exec_prefix, *site.getsitepackages(), site.getusersitepackages() ]
  return tuple(os.path.join(os.path.realpath(folder), "") for folder in folders)


def _drop_modules(keep: set[str], library: tuple[str, ...]) -> None:
  """
  Forget the modules a callback imported from outside the library, so its next request imports them anew.

  Args:
    keep: Names of the modules that stay whatever their place; every other module that stays joins them.
    library: Folders whose modules stay loaded, each with a trailing separator.
  """
  for name in sys.modules.keys() - keep:
    module = sys.modules[name]

    # a folder without an `__init__.py` is a module with no file of its own, only a search path
    source = getattr(module, "__file__", None) or next(iter(getattr(module, "__path__", ())), None)
    if source and not os.path.realpath(source).startswith(library):
      del sys.modules[name]
    else:
      # a module that stays is not looked at again after the next request
      keep.add(name)


def serve(script: str) -> int:
  """
  Answer requests with one callback script until the session closes the pipe.

  Notes:
    - Meant for a process of its own, whose standard streams, import path and arguments it takes over.
    - Library modules the script imports stay loaded from one request to the next; its own modules do not.

  Args:
    script: Path of the callback script.

  Returns:
    Process exit code, always 0.
  """
  # the pipes to the session move to descriptors no callback sees
  # waiver: stdlib open-mode idiom
  with open(os.dup(0), "rb") as requests, open(os.dup(1), "wb") as answers:
    # a launched script finds its own folder first on the import path, not the host's
    sys.path[0] = str(Path(script).resolve().parent)
    sys.argv = [ script ]
    path, cwd, env = list(sys.path), Path.cwd(), dict(os.environ)
    own, library = set(sys.modules), _find_library_folders()

    # opt: library modules stay loaded between requests, which holds while none of them keeps the vault's content
    for line in requests:
      answer = _run_script(script, json.loads(line)[_Wire.INPUT])
      answers.write(json.dumps(answer).encode(_ENCODING) + b"\n")
      answers.flush()

      # what one request changed in the process never reaches the next
      sys.path[:] = path
      sys.argv = [ script ]
      _drop_modules(own, library)
      os.chdir(cwd)
      if dict(os.environ) != env:
        os.environ.clear()
        os.environ.update(env)
  return 0


if __name__ == "__main__":
  sys.exit(serve(sys.argv[1]))
