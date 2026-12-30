"""
Usage reading of a ChatGPT subscription: asks the `codex` app server how much of each window the account has spent.

The question costs no tokens. The login lives in a directory of its own, which only `codex` itself reads.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import rate_limit_flag  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import FULL_PERCENT, EnvVar, RateLimitRecordKey, RateLimitTrigger  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import IO


# The program that answers for the subscription
_CODEX = "codex"
# The shortest time between two questions about one login, failed ones included
POLL_SEC = 15 * 60
# How long one question may take, the program's start included
_TIMEOUT_SEC = 20.0
# How long the reader of the output may take to end after the program was stopped (seconds)
_READER_WAIT_SEC = 1.0
# The directory of the marks telling when each login was last asked
_ATTEMPT_DIR = "codex"
# The window names readings are stored under, by the window's length in minutes
_WINDOWS = { 10080: "seven_day", 300: "five_hour" }
# The label stored as the writer of a reading
_WRITER = "codex-usage"
# The identifier of the one request whose answer is read
_READ_ID = 2
# Variables of the calling process that carry other accounts' credentials
_FOREIGN_VARS = (
  "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY",
  EnvVar.DAEMON_TOKEN_MARK,
)


# ----------------------------------------------------------------------------------------
class CodexUsageError(Exception):
  """
  Failure to learn how much of a ChatGPT subscription is spent.
  """
  pass


def resolve_identity(codex_home: str) -> str:
  """
  Name the account that a login directory stands for in the shared readings.

  Args:
    codex_home: Path of the login directory; `~` is allowed.

  Returns:
    The same name for every spelling of one directory.
  """

  # every project naming one login directory shares one reading, whatever way the path is spelled
  resolved = os.path.realpath(os.path.expanduser(codex_home))
  # waiver: digest-length literal, ample for the logins of one host
  return "cdx-" + hashlib.sha256(resolved.encode("utf-8", "surrogateescape")).hexdigest()[:12]


def refresh(codex_home: str, *, secret_vars: tuple[str, ...] = ()) -> bool:
  """
  Ask how much of a ChatGPT subscription is spent and share the answer as readings.

  Guarantees:
    - The login files in the given directory are never read here: only the program that owns them opens them.
    - No credential of another account, `secret_vars` included, reaches the program.

  Notes:
    - Runs `codex` and blocks until it answers or the time limit passes.
    - Writes the mark of the attempt and the readings to the host's cache directory.

  Args:
    codex_home: Path of the login directory; `~` is allowed.
    secret_vars: Names of further environment variables the program must not receive.

  Returns:
    True when the question was asked and answered, False when the login was asked too recently to ask again.

  Raises:
    CodexUsageError: If the program is missing, does not start, refuses or does not answer, the login directory does
      not exist, or the answer names no usable window.
    OSError: If the mark or a reading cannot be written, or the login directory cannot be examined.
    RuntimeError: If the cache directory cannot be determined or the reading thread cannot start.
  """

  # Contract:
  # The login files in the given directory are NEVER read here: only the program that owns them opens them.
  # No credential of another account, `secret_vars` included, reaches the program.

  # Domain(runtime.providers):
  # # The spent percent of a ChatGPT subscription
  # The provider of a ChatGPT subscription is asked for its usage through its own program, under a login of its
  # own that the runtime's jobs share. The answer lists the plan's windows, and a window is known by its length
  # alone, because a plan may put its week in either place. The question is asked once in a quarter of an hour per
  # account, whatever the number of projects on the machine; between the questions the last answer stands.

  account = resolve_identity(codex_home)

  # guard: the login was asked a short while ago, by this checkout or another one
  if not _take_turn(account):
    return False
  now = time.time()
  for window, reading in _build_readings(_ask(codex_home, secret_vars), account, now).items():
    rate_limit_flag.save_reading(window, reading)
  return True


def _take_turn(account: str) -> bool:
  """
  Claim the right to question one login now.

  Args:
    account: The account name of the login.

  Returns:
    True when the turn is taken and the mark renewed, False when the last attempt is too recent or another caller is
    taking the turn.

  Raises:
    OSError: If the mark cannot be read or written.
    RuntimeError: If the cache directory cannot be determined.
  """
  mark = rate_limit_flag.flag_dir() / _ATTEMPT_DIR / account
  mark.parent.mkdir(parents = True, exist_ok = True)
  with open(mark, "a", encoding = "utf-8") as stream:
    # guard: another checkout is taking this very turn
    try:
      fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
      return False
    age = time.time() - mark.stat().st_mtime

    # guard: a login asked a short while ago; a fresh mark is empty, and one stamped in the future holds nobody back
    if mark.stat().st_size and 0 <= age < POLL_SEC:
      return False

    # the turn is taken before the question, so a failing one is not repeated on every pass either
    stream.truncate(0)
    stream.write(".")
    stream.flush()
  return True


def _ask(codex_home: str, secret_vars: tuple[str, ...]) -> dict:
  """
  Put the usage question to a `codex` app server started for it.

  Args:
    codex_home: Path of the login directory.
    secret_vars: Names of further environment variables the program must not receive.

  Returns:
    The result of the answer.

  Raises:
    CodexUsageError: If the program is missing or does not start, the directory does not exist, or no usable answer
      arrives.
    OSError: If the login directory cannot be examined.
    RuntimeError: If the reading thread cannot start.
  """
  home = Path(os.path.expanduser(codex_home))

  # guard: without the program nobody can answer
  if (binary := shutil.which(_CODEX)) is None:
    raise CodexUsageError(f"{_CODEX} not found on PATH")

  # guard: the program would start on a directory of its own making, with no login in it
  if not home.is_dir():
    raise CodexUsageError(f"login directory {codex_home} does not exist")

  # the program gets its own login and no credential of any other account
  env = { name: value for name, value in os.environ.items() if name not in _FOREIGN_VARS + secret_vars }
  # waiver: environment-variable name, not a domain key
  env["CODEX_HOME"] = str(home)
  try:
    # waiver: the process outlives this statement, it is talked to below and always reaped there
    proc = subprocess.Popen(  # pylint: disable=consider-using-with
      # waiver: the program's own subcommand name, not a domain key
      [ binary, "app-server" ], env = env, cwd = str(home), stdin = subprocess.PIPE, stdout = subprocess.PIPE,
      stderr = subprocess.DEVNULL, text = True, encoding = "utf-8", errors = "replace",
      # a group of its own lets a launcher be stopped together with the program it started
      start_new_session = True,
    )
  except OSError as error:
    raise CodexUsageError(f"{_CODEX} did not start: {error}") from error

  # the answer is waited for within one deadline, and the program is stopped whatever came of it
  lines: queue.Queue[str | None] = queue.Queue()
  reader = threading.Thread(target = _pump_lines, args = (proc.stdout, lines), daemon = True)
  try:
    reader.start()
    return _exchange(proc, lines)
  finally:
    _stop(proc, reader)


def _stop(proc: subprocess.Popen[str], reader: threading.Thread) -> None:
  """
  Kill a started app server with everything it started, and release its pipes.

  A process that outlived the kill and still holds the output is named on stderr, and the output is left unclosed.

  Args:
    proc: The started app server, the leader of its own process group.
    reader: The thread reading the server's output, started or not.
  """
  # the whole group goes: a launcher's child would outlive it and keep the output open
  try:
    os.killpg(proc.pid, signal.SIGKILL)
  except (ProcessLookupError, PermissionError):
    proc.kill()
  proc.wait()
  _close_pipe(proc.stdin)

  # closing a pipe waits for whoever reads it, so the output is closed only once its reader is done
  if reader.ident is not None:
    reader.join(_READER_WAIT_SEC)

  # guard: something outside the group still holds the output; its reader is left behind rather than waited for
  if reader.is_alive():
    # waiver: diagnostic text, not a domain constant
    sys.stderr.write("codex-usage: a process of the app server outlived it and still holds its output\n")
    return
  _close_pipe(proc.stdout)


def _exchange(proc: subprocess.Popen[str], lines: queue.Queue[str | None]) -> dict:
  """
  Hold the conversation with a running app server within one deadline.

  Args:
    proc: The started app server, with pipes on its input and output.
    lines: Queue that receives the server's output line by line.

  Returns:
    The result of the usage request.

  Raises:
    CodexUsageError: If the server goes away, refuses or does not answer in time.
  """
  deadline = time.monotonic() + _TIMEOUT_SEC

  # the greeting, its confirmation and the question
  # waiver: external JSON-RPC method and field names of the codex app server, not internal keys
  requests = (
    { "id": 1, "method": "initialize", "params": { "clientInfo": { "name": "lazycortex", "version": "1" } } },
    { "method": "initialized" },
    { "id": _READ_ID, "method": "account/rateLimits/read", "params": { "excludeResetCreditDetails": True } },
  )
  _send(proc, requests[0])
  _read_answer(lines, 1, deadline)
  for request in requests[1:]:
    _send(proc, request)
  return _read_answer(lines, _READ_ID, deadline)


def _send(proc: subprocess.Popen[str], message: dict) -> None:
  """
  Write one message to the app server.

  Args:
    proc: The running app server.
    message: The message to send.

  Raises:
    CodexUsageError: If the process has no input pipe or the write fails.
  """

  # guard: the process was started with a pipe on its input
  if proc.stdin is None:
    raise CodexUsageError("app server has no input")
  try:
    proc.stdin.write(json.dumps(message) + "\n")
    proc.stdin.flush()
  except OSError as error:
    raise CodexUsageError(f"app server went away: {error}") from error


def _read_answer(lines: queue.Queue[str | None], request_id: int, deadline: float) -> dict:
  """
  Wait for the answer to one request.

  Args:
    lines: The server's output lines, ended by `None`.
    request_id: The identifier of the request.
    deadline: The moment to give up, on the monotonic clock.

  Returns:
    The answer's result, empty when it is not an object.

  Raises:
    CodexUsageError: If the time runs out, the output ends or the server refuses the request.
  """
  while True:
    try:
      line = lines.get(timeout = max(0.0, deadline - time.monotonic()))
    except queue.Empty as error:
      raise CodexUsageError(f"no answer within {_TIMEOUT_SEC:g}s") from error

    # guard: the program ended without answering
    if line is None:
      raise CodexUsageError("app server ended without an answer")
    try:
      message = json.loads(line)
    except ValueError:
      continue

    # guard: notifications and other requests' answers are passed over
    # waiver: external JSON-RPC field names, not internal keys
    if not isinstance(message, dict) or message.get("id") != request_id or "method" in message:
      continue

    # guard: a refusal, passed on in the program's own words
    # waiver: external JSON-RPC field name, not an internal key
    if "error" in message:
      # waiver: external JSON-RPC field names, not internal keys
      detail = message["error"].get("message") if isinstance(message["error"], dict) else message["error"]
      raise CodexUsageError(f"app server refused: {detail}")
    # waiver: external JSON-RPC field name, not an internal key
    result = message.get("result")
    return result if isinstance(result, dict) else {}


def _pump_lines(pipe: IO[str] | None, lines: queue.Queue[str | None]) -> None:
  """
  Move the lines of a pipe into a queue and mark the end with `None`.

  Args:
    pipe: The pipe to read, or `None` for none.
    lines: The queue that receives the lines.
  """

  # the reader ends with the pipe, closed by the caller at the latest
  try:
    for line in pipe or ():
      lines.put(line)
  except (OSError, ValueError):
    pass
  lines.put(None)


def _close_pipe(pipe: IO[str] | None) -> None:
  """
  Close a pipe, reporting a failure to stderr instead of raising it.

  Args:
    pipe: The pipe to close, or `None` when none was opened.
  """

  # guard: nothing was opened
  if pipe is None:
    return

  # a request left unsent in the buffer has nobody to go to
  try:
    pipe.close()
  except OSError as error:
    sys.stderr.write(f"codex-usage: closing the app server's pipe failed: {error}\n")


def _build_readings(result: dict, account: str, now: float) -> dict[str, dict]:
  """
  Turn the answer of the app server into readings of the windows.

  Args:
    result: The result of the usage request.
    account: The account name the readings belong to.
    now: The time of the measurement in epoch seconds.

  Returns:
    The readings by window name.

  Raises:
    CodexUsageError: If the answer carries no rate limits or no usable weekly or five-hour window.
  """
  # waiver: external codex app-server field name, not an internal key
  limits = result.get("rateLimits")

  # guard: an answer without limits says nothing about the account
  if not isinstance(limits, dict):
    raise CodexUsageError("the answer carries no rate limits")

  # an account at its limit has the window that ran out closed, which the percent of each window tells
  # waiver: external codex app-server field names, not internal keys
  is_closed = limits.get("rateLimitReachedType") is not None

  # a plan may put its weekly window in either place, so only the window's length tells which one it is
  readings: dict[str, dict] = {}
  # waiver: external codex app-server field names, not internal keys
  for entry in (limits.get("primary"), limits.get("secondary")):
    # guard: the plan has no window in this place
    if not isinstance(entry, dict):
      continue
    # waiver: external codex app-server field name, not an internal key
    minutes = entry.get("windowDurationMins")

    # guard: a window of a length nobody judges by
    if not isinstance(minutes, int) or minutes not in _WINDOWS:
      continue
    # waiver: external codex app-server field names, not internal keys
    used, resets = entry.get("usedPercent"), entry.get("resetsAt")

    # guard: a window without a share or a reset cannot be judged
    if (
      not isinstance(used, (int, float)) or isinstance(used, bool)
      or not isinstance(resets, (int, float)) or isinstance(resets, bool) or not rate_limit_flag.is_date(resets)
    ):
      continue

    # the closed window is the one spent to the end
    is_spent = is_closed and used >= FULL_PERCENT
    readings[_WINDOWS[minutes]] = {
      RateLimitRecordKey.UTILIZATION:       used / FULL_PERCENT,
      RateLimitRecordKey.RESETS_AT:         float(resets),
      RateLimitRecordKey.OVERAGE_RESETS_AT: None,
      RateLimitRecordKey.STATUS:            RateLimitTrigger.REJECTED if is_spent else "allowed",
      RateLimitRecordKey.IS_USING_OVERAGE:  False,
      RateLimitRecordKey.MEASURED_AT:       now,
      RateLimitRecordKey.WRITER:            _WRITER,
      RateLimitRecordKey.ACCOUNT:           account,
    }

  # guard: a plan with no window of a known length leaves the percent unknown, which the operator has to see
  if not readings:
    raise CodexUsageError("the answer names no weekly or five-hour window")
  return readings
