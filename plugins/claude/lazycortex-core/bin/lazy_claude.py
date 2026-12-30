#!/usr/bin/env python3

"""
Drop-in `claude` wrapper giving third-party daemons the subscription rate-limit guard.

A standalone daemon replaces the word `claude` in its launch command with the installed copy of
this wrapper (`~/.local/bin/lazy-claude`) and gains two behaviours: a headless call of an account
whose rate-limit window is closed or nearly spent, or which is running paid overage, is refused with the distinctive
exit code 75 before any tokens burn, and a headless call that streams JSON stores the readings it sees in the
host-local flag directory, stamped with the caller's account, for every reader under that account.
Interactive sessions pass straight through — the guard never refuses the operator.

The wrapper is self-contained: it imports nothing from the plugin tree and carries its own copy of
the flag contract of `rate_limit_flag.py` — the flag directory, the per-window-and-account record
files, the account-identity resolution, and the reading rules. Windows of another account never
refuse the call; records without an account stay host-global. Unlike the runtime, the wrapper
carries no configuration — it always reads and always writes the flag, all triggers active, at the
runtime's default stop boundary — and its writes never raise. Switching a daemon back to the
bare `claude` word is the off switch.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# Decision: duplicate the flag contract of `rate_limit_flag.py` here, not import it — install copies
# this single file out of the plugin to a stable host path, where no sibling module is importable

# The contract code a trained daemon reads as "rate limit — skip this tick quietly"; an untrained
# one sees an error, which is honest too. Mirrors BSD sysexits EX_TEMPFAIL.
EXIT_RATE_LIMITED = 75
# BSD sysexits EX_UNAVAILABLE: PATH holds no real `claude` to wrap.
EXIT_NO_CLAUDE = 69
# The literal path contract shared with `rate_limit_flag.py` — the host-local flag directory.
FLAG_REL = "lazycortex/rate-limit"
# Subdirectory of the flag directory holding the last reading of every window, shared with `rate_limit_flag.py`.
READINGS_DIR = "readings"
# File inside the readings directory every writer locks while it replaces a reading.
_LOCK_NAME = ".lock"
# Window utilization at or above which a reading holds the call — the runtime's shipped default.
WARNING_THRESHOLD = 0.97
# Lifetime of a record whose frame carried no reset timestamp — the shortest provider window.
FALLBACK_TTL_SEC = 5 * 3600
# Filename stem for a frame that named no window type.
UNKNOWN_KEY = "unknown"
# Window-type characters accepted into a filename; anything else files as unknown.
_SAFE_KEY_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789_-")
# The wrapped executable's bare name, looked up on PATH.
_CLAUDE = "claude"
# Argument tokens that mark a headless (non-interactive) invocation.
_HEADLESS_TOKENS = ("-p", "--print")
# Argument token whose value selects the output format.
_OUTPUT_FORMAT_TOKEN = "--output-format"
# The output-format value whose stream this wrapper can read frames from.
_STREAM_JSON = "stream-json"
# Writer label stored on every record this wrapper writes.
_WRITER = "lazy-claude"
# The provider status of a closed window.
_REJECTED = "rejected"
# Separator between the window and the account in a record's file name, shared with `rate_limit_flag.py`.
_NAME_SEP = "--"
# Record field holding the account identity, shared with `rate_limit_flag.py`.
_ACCOUNT_FIELD = "account"
# Prefix opening every diagnostic line this wrapper writes to stderr.
STDERR_PREFIX = "lazy-claude:"


def read_account_identity() -> str:
  """
  Resolve the identity of the account the current process spends tokens under.

  Names the budget a rate-limit window belongs to, so a record written for one account is recognised by
  every reader running under that same account.

  Guarantees:
    - Resolution follows a fixed precedence: an explicit token's digest, then the machine login's account id,
      then a shared unknown bucket — so two processes spending under the same account, wrapper or runtime,
      always agree on the identity string.
    - Never raises: whatever the state of the machine's login record, the call returns an identity.

  Returns:
    A short stable identity string; never empty, never the raw token.
  """

  # Contract:
  # The identity resolves via a fixed precedence — an explicit token, then the machine
  # login's account id, then a shared unknown bucket — so two processes spending under the
  # same account, wrapper or runtime, always resolve to the same identity string on this host.

  # Contract:
  # Resolution NEVER raises: whatever the state of the machine's login record,
  # the call returns an identity.

  # an explicit token is the effective account, whatever the machine login says
  # waiver: external Claude Code environment-variable name, not a domain key
  token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
  if token:
    # surrogateescape round-trips the raw bytes of a non-UTF-8 environment value instead of raising
    # waiver: digest-length literal shared with rate_limit_flag.py, duplicated by the standalone contract
    return "tok-" + hashlib.sha256(token.encode("utf-8", "surrogateescape")).hexdigest()[:12]

  # ambient login: the account id recorded by the Claude CLI's own config
  try:
    # waiver: external Claude Code config path and field names, not internal keys
    cfg = json.loads((Path.home() / ".claude.json").read_text(encoding = "utf-8"))
    # waiver: external Claude Code config field names, not internal keys
    uuid = str((cfg.get("oauthAccount") or {}).get("accountUuid") or "")
  # ValueError covers both a JSON parse failure and a file that is not valid UTF-8; AttributeError
  # covers a config that is not an object; RuntimeError is what `Path.home()` raises when no home
  # directory resolves
  except (OSError, ValueError, AttributeError, RuntimeError):
    uuid = ""

  # a recorded login account names the bucket by its id
  if uuid:
    # waiver: digest-length literal — see above
    return "acc-" + uuid[:12]

  # no token, no login record — every such process shares one bucket
  return UNKNOWN_KEY


def flag_dir() -> Path:
  """
  Return the host-local directory holding the rate-limit records of every window and account.

  Guarantees:
    - The record layout under the directory is one cross-version format, shared by the runtime and the standalone
      `lazy-claude` wrapper.

  Returns:
    Absolute path to the flag directory, which need not exist yet.

  Raises:
    RuntimeError: If `XDG_CACHE_HOME` is unset or empty and no home directory resolves.
  """

  # Contract:
  # The record layout under this directory is one cross-version format, shared with `rate_limit_flag.py`
  # without an import between the two: readings live in `readings/`, stop records directly in this directory, each
  # file is named `<window>--<account>.json`, and a writer compares and replaces a reading only while it holds an
  # exclusive lock on `readings/.lock`. The fields are `resets_at`, `status`, `is_using_overage`, `writer` and
  # `account`, plus `utilization`, `overage_resets_at` and `measured_at` on a reading, and `trigger` and
  # `written_at` on a stop record. A change on one side MUST be made on the other and MUST stay readable by an
  # earlier version.

  # waiver: environment-variable name, not a domain key
  base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
  return Path(base) / FLAG_REL


def is_raised() -> bool:
  """
  Report whether a rate-limit record on this host holds a headless call of the caller's account.

  Fail-open: an unreadable or malformed record, or one with an unusable reset time, never blocks the
  call — it is reported on stderr and skipped, and nothing is written to any error ledger.

  Guarantees:
    - Never raises: an unreadable or malformed record, or one whose reset time is present but not a
      number naming a calendar date, is reported on stderr naming the record file and treated as
      absent, and the call still returns a verdict; a record with no reset time is skipped silently.
    - A record raised under a different account identity than the caller's own never gates the call;
      a record carrying no account field is judged for every caller on this host.
    - A measured share of 0.97 or more holds the call whatever status the provider gave it; a record without a
      measured share never holds on spend.
    - A stop record holds nothing once a reading of its window measured no earlier exists.

  Returns:
    True while at least one record of the caller's account, or one without an account, holds the call: its window is
    closed or spent to 0.97 and has not reset, or its paid overage is still running.
  """

  # Contract:
  # An unreadable or malformed record, and a record whose reset time is present but unusable
  # (not a number, or not representable as a calendar date), never blocks the call; it is
  # reported on stderr naming the record file and treated as absent instead of raising. A record
  # with no reset time is skipped silently.

  # Contract:
  # A record raised under a different account identity than the caller's own never gates
  # the call; a record carrying no account field is judged for every caller on this host,
  # whatever account it runs under.

  # Contract:
  # A measured share at or above `WARNING_THRESHOLD`, the runtime's shipped default, MUST hold the call whatever
  # status the provider gave it. The early-warning status alone NEVER holds: a record without a measured share does
  # not hold on spend.

  # Contract:
  # A stop record holds nothing once a reading of the same window measured no earlier exists; the reading alone is
  # judged instead.

  # Domain(runtime.job-execution):
  # # Guard of a caller without settings
  # A third-party daemon that calls through the standalone wrapper belongs to no configured project, so it has no
  # threshold of its own and no trigger to switch off. It is held once 97% of a window is spent, the shipped default,
  # and also by a closed window and by paid overage. An operator's release concerns one project, so it dismisses
  # nothing for such a caller: it waits until what holds it resets, or until a newer reading of the window no longer
  # holds it.

  # RuntimeError is what `Path.home()` raises when no home directory resolves and no
  # cache-home override is set; with no locatable directory nothing can hold the call
  try:
    base = flag_dir()
  except RuntimeError as error:
    sys.stderr.write(f"{STDERR_PREFIX} cannot locate the flag directory: {error}\n")
    return False
  now = time.time()

  # the last reading of each window of the caller's own account decides first
  own = read_account_identity()
  readings = dict(_read_records(base / READINGS_DIR, own))
  if any(_is_holding(reading, now) for reading in readings.values()):
    return True

  # a stop record holds until its reset, unless a reading taken no earlier says how the window stands now
  # waiver: record field names shared with rate_limit_flag.py, duplicated by the standalone contract
  return any(
    _is_holding(entry, now) for window, entry in _read_records(base, own)
    if window not in readings
    or _to_number(readings[window].get("measured_at")) < _to_number(entry.get("written_at"))
  )


def _read_records(directory: Path, own: str) -> list[tuple[str, dict]]:
  """
  Read the usable record files of one directory that concern the given account.

  Args:
    directory: Directory holding one record file per window and account; it need not exist.
    own: The account identity of the caller.

  Returns:
    The window name and parsed record of each usable record of the account or without an account, expired ones
    included, in file-name order.
  """
  # the directory itself may be out of reach, which reads as nothing stored
  try:
    # guard: no writer has ever stored a record here
    if not directory.is_dir():
      return []
    names = sorted(os.listdir(directory))
  except OSError as error:
    sys.stderr.write(f"{STDERR_PREFIX} cannot list {directory}: {error}\n")
    return []

  # every record file is read and judged on its own; one bad file never stops the scan
  found: list[tuple[str, dict]] = []
  for name in names:
    # guard: only record files belong to this contract
    # waiver: filesystem suffix idiom, not a domain key
    if not name.endswith(".json"):
      continue
    try:
      entry = json.loads((directory / name).read_text(encoding = "utf-8"))
    # ValueError covers both a JSON parse failure and a file that is not valid UTF-8
    except (OSError, ValueError) as error:
      sys.stderr.write(f"{STDERR_PREFIX} ignoring unreadable record {name}: {error}\n")
      continue

    # guard: a record that is not an object carries no window — reported so a broken writer is visible
    if not isinstance(entry, dict):
      sys.stderr.write(f"{STDERR_PREFIX} ignoring malformed record {name}\n")
      continue
    # waiver: record field name shared with rate_limit_flag.py, duplicated by the standalone contract
    resets = entry.get("resets_at")

    # guard: a record without a reset timestamp holds nothing up
    if resets is None:
      continue

    # guard: a reset that is not a number naming a date cannot be compared with the clock — reported so
    # a broken writer is visible, then skipped
    if not isinstance(resets, (int, float)) or not _is_date(resets):
      sys.stderr.write(f"{STDERR_PREFIX} ignoring record {name}: reset time is not a number naming a date\n")
      continue

    # another account's window says nothing about this caller's budget; a record
    # without the field predates the scoping and stays visible to everyone
    owner = entry.get(_ACCOUNT_FIELD)
    if isinstance(owner, str) and owner and owner != own:
      continue
    # waiver: filesystem suffix idiom, not a domain key
    found.append(( name.removesuffix(".json").partition(_NAME_SEP)[0], entry ))
  return found


def _is_holding(record: dict, now: float) -> bool:
  """
  Report whether one record stops a headless call at the given moment.

  Args:
    record: A stored reading or stop record with a usable reset time.
    now: The current time in epoch seconds.

  Returns:
    True while the window is closed or spent to the threshold and has not reset, or paid overage is running.
  """
  # waiver: record field names shared with rate_limit_flag.py, duplicated by the standalone contract
  resets = float(record["resets_at"])
  # waiver: record field name shared with rate_limit_flag.py, duplicated by the standalone contract
  spent = _to_number(record.get("utilization")) >= WARNING_THRESHOLD
  # waiver: record field name shared with rate_limit_flag.py, duplicated by the standalone contract
  if now < resets and (record.get("status") == _REJECTED or spent):
    return True

  # paid overage reopens on a clock of its own; without a usable one the window's reset bounds it
  # waiver: record field names shared with rate_limit_flag.py, duplicated by the standalone contract
  overage_resets = _to_number(record.get("overage_resets_at")) or resets
  # waiver: record field name shared with rate_limit_flag.py, duplicated by the standalone contract
  return record.get("is_using_overage") is True and now < overage_resets


def _to_number(value: object) -> float:
  """
  Read a stored or received field as a finite number.

  Args:
    value: The field's value, of any type.

  Returns:
    The number, or 0.0 when the value is absent, not a number, or not finite.
  """
  number = _read_number(value)
  return number if number is not None else 0.0


def _read_number(value: object) -> float | None:
  """
  Read a field as a finite number, telling an unusable value from a zero.

  Args:
    value: The field's value, of any type.

  Returns:
    The number, or None when the value is absent, not a number, or not finite.
  """
  # guard: neither text nor a flag is a measurement
  if not isinstance(value, (int, float)) or isinstance(value, bool):
    return None

  # an integer beyond the float range is as unusable as an infinity
  try:
    number = float(value)
  except OverflowError:
    return None
  return number if math.isfinite(number) else None


def parse_frames(text: str) -> list[dict]:
  """
  Extract every rate-limit payload carried by a stream-json buffer or line.

  Args:
    text: Raw stream-json output, one or more lines.

  Returns:
    The payload dicts in the order they appeared; empty when the text carries none.
  """
  return [ info for info, _ in _parse_events(text) ]


def _parse_events(text: str) -> list[tuple[dict, float]]:
  """
  Extract every rate-limit payload of a stream-json text with the time it was measured.

  Args:
    text: Raw stream-json output, one or more lines.

  Returns:
    Each payload and its time in epoch seconds, in the order they appeared; the current time stands in for a
    stamp that is absent, unreadable or in the future.
  """
  found: list[tuple[dict, float]] = []
  for line in text.splitlines():
    raw = line.strip()

    # the parse is skipped for every line that cannot be the frame this function wants
    # waiver: external Claude Code stream-json field name, not an internal key
    if not raw or "rate_limit_event" not in raw:
      continue
    try:
      frame = json.loads(raw)
    except json.JSONDecodeError:
      continue

    # only rate-limit events carry a payload this wrapper reads
    # waiver: external Claude Code stream-json field name, not an internal key
    if not isinstance(frame, dict) or frame.get("type") != "rate_limit_event":
      continue
    # waiver: external Claude Code stream-json field name, not an internal key
    info = frame.get("rate_limit_info")
    if isinstance(info, dict):
      # waiver: external Claude Code stream-json field name, not an internal key
      found.append(( info, _read_stamp(frame.get("written_at")) ))
  return found


def _read_stamp(raw: object) -> float:
  """
  Read a frame's own time stamp.

  Args:
    raw: The stamp as the frame carried it, an ISO 8601 text when present.

  Returns:
    The stamp in epoch seconds, or the current time when it is absent, unreadable or in the future.
  """
  now = time.time()

  # guard: a frame of an older Claude Code carries no stamp
  if not isinstance(raw, str):
    return now
  try:
    stamp = datetime.fromisoformat(raw)
    return min(now, (stamp if stamp.tzinfo is not None else stamp.replace(tzinfo = UTC)).timestamp())
  except (ValueError, OverflowError, OSError):
    return now


def evaluate_trigger(info: dict) -> str | None:
  """
  Decide whether a rate-limit payload reports a stop by the provider.

  Args:
    info: One rate-limit payload as carried by a stream frame.

  Returns:
    The trigger token of the stop, or None when the provider still serves the account within its window.
  """
  # the provider status that closes a window
  # waiver: external Claude Code stream-json field name, not an internal key
  if info.get("status") == _REJECTED:
    return _REJECTED

  # spend has crossed into paid overage — an absent field means unknown, never "no"
  # waiver: external Claude Code stream-json field name, not an internal key
  if info.get("isUsingOverage") is True:
    # waiver: trigger token shared with rate_limit_flag.py, duplicated by the standalone contract
    return "overage"
  return None


def save_readings(text: str) -> None:
  """
  Store the last reading of every window the rate-limit frames of a stream-json text describe.

  Guarantees:
    - Never raises: a failure to write is reported on stderr and swallowed.
    - Every reading is offered to the shared store, with no threshold or trigger filtering it.
    - A stored reading is never replaced by one measured before it, unless the stored one is stamped in the future.
    - A stop by the provider, a closed window or paid overage, is also stored as a record a reader of an earlier
      version holds on; a mere reading never is.

  Notes:
    - Writes under the host-local flag directory and may block while another writer replaces a reading.

  Args:
    text: Raw stream-json output, one or more lines.
  """

  # Contract:
  # This function NEVER raises into the process it guards; a write failure is reported on stderr and swallowed.

  # Contract:
  # Every reading MUST be stored whether or not it reaches any threshold: other projects of the account judge it by
  # their own settings.

  # Contract:
  # A stored reading is NEVER replaced by one of the same window and account measured before it, in whatever order
  # the two are recorded. The one exception is a stored reading stamped in the future: it is a clock error and is
  # replaced.

  # Contract:
  # Only a stop by the provider, a closed window or paid overage, leaves a record directly in the flag directory; a
  # mere reading or an early warning never does, so a reader of an earlier version, which holds on every such
  # record, is not stopped by it.

  events = _parse_events(text)

  # guard: the text carries no reading — the account is not worth resolving
  if not events:
    return
  account = read_account_identity()
  for info, measured_at in events:
    for window, reading in _build_readings(info, measured_at, account).items():
      _save_reading(window, reading)

    # a stop by the provider is also left where a reader of the previous version looks for it
    if (trigger := evaluate_trigger(info)) is not None:
      save_record(info, trigger, measured_at = measured_at)


def _build_readings(info: dict, measured_at: float, account: str) -> dict[str, dict]:
  """
  Turn one rate-limit payload into a reading per window it describes.

  Args:
    info: One rate-limit payload as carried by a stream frame.
    measured_at: The time the payload was measured, in epoch seconds.
    account: The identity of the account the payload describes.

  Returns:
    The reading of each window by window name; a window with neither a utilization nor a stop is left out.
  """
  # every window the payload lists, then the one it is about, whose top-level fields win
  # waiver: external Claude Code stream-json field names, not internal keys
  listed = info.get("unifiedWindows")
  windows = {
    _window_key(name): entry for name, entry in listed.items() if isinstance(entry, dict)
  } if isinstance(listed, dict) else {}
  # waiver: external Claude Code stream-json field name, not an internal key
  own = _window_key(info.get("rateLimitType"))
  windows[own] = {
    **windows.get(own, {}),
    # waiver: external Claude Code stream-json field names, not internal keys
    **{ key: info[key] for key in ("status", "utilization", "resetsAt") if info.get(key) is not None },
  }

  # overage belongs to the account, so every window of the payload carries it
  # waiver: external Claude Code stream-json field name, not an internal key
  overage = info.get("isUsingOverage") is True
  # waiver: external Claude Code stream-json field name, not an internal key
  overage_resets = _to_number(info.get("overageResetsAt"))

  # one reading per window that has something to say
  readings: dict[str, dict] = {}
  for window, entry in windows.items():
    # waiver: external Claude Code stream-json field name, not an internal key
    utilization = _read_number(entry.get("utilization"))
    # waiver: external Claude Code stream-json field name, not an internal key
    status = str(entry.get("status") or "")

    # guard: nothing was measured and nothing is closed, so the last reading stands
    if utilization is None and status != _REJECTED and not overage:
      continue
    # waiver: record field names, a fixed cross-writer contract; "resetsAt" is the provider's
    dated = { **info, "resetsAt": entry.get("resetsAt") }
    readings[window] = {
      "utilization": utilization,
      "resets_at": _compute_reset(dated, _REJECTED, window),
      "overage_resets_at": overage_resets if overage_resets and _is_date(overage_resets) else None,
      "status": status,
      "is_using_overage": overage,
      "measured_at": measured_at,
      "writer": _WRITER,
      _ACCOUNT_FIELD: account,
    }
  return readings


def _save_reading(window: str, reading: dict) -> None:
  """
  Replace the stored reading of one window and account unless the stored one is newer.

  A stored reading stamped in the future is replaced. A reading without a utilization keeps the share stored for a
  window that had not reset when the new reading was measured. Any failure to store the reading is reported on stderr
  and swallowed.

  Notes:
    - Writes under the host-local flag directory and may block while another writer replaces a reading.

  Args:
    window: The window's name, safe as a file-name part.
    reading: The reading to store.
  """
  # noinspection PyBroadException
  try:
    # waiver: filesystem suffix idiom, shared with rate_limit_flag.py
    target = flag_dir() / READINGS_DIR / f"{window}{_NAME_SEP}{reading[_ACCOUNT_FIELD]}.json"
    target.parent.mkdir(parents = True, exist_ok = True)

    # the comparison and the replace are one step under the lock, so a slower writer never undoes a newer reading
    # waiver: stdlib file-mode idiom
    with open(target.parent / _LOCK_NAME, "a", encoding = "utf-8") as lock:
      fcntl.flock(lock, fcntl.LOCK_EX)
      try:
        stored = json.loads(target.read_text(encoding = "utf-8"))
      except (OSError, ValueError):
        stored = None

      # guard: a newer reading is stored; one stamped in the future is a clock error and is replaced
      # waiver: record field name shared with rate_limit_flag.py, duplicated by the standalone contract
      if isinstance(stored, dict) and reading["measured_at"] < _to_number(stored.get("measured_at")) <= time.time():
        return

      # a stop that names no utilization measured nothing, so the share last measured in the same window stands
      # waiver: record field names shared with rate_limit_flag.py, duplicated by the standalone contract
      if (
        isinstance(stored, dict) and reading["utilization"] is None
        and _to_number(stored.get("resets_at")) > reading["measured_at"]
      ):
        # waiver: record field name shared with rate_limit_flag.py, duplicated by the standalone contract
        reading = { **reading, "utilization": _read_number(stored.get("utilization")) }
      _replace_json(target, reading)
  # waiver: the guard must never take down the daemon it protects, whatever the write failure was
  # pylint: disable-next=broad-exception-caught
  except Exception as error:
    sys.stderr.write(f"{STDERR_PREFIX} cannot write rate-limit reading: {error}\n")


def _replace_json(target: Path, entry: dict) -> None:
  """
  Write one record file in a single atomic step, leaving no temporary file behind on a failure.

  Args:
    target: The record file; its directory exists.
    entry: The record to store.

  Raises:
    OSError: If the record cannot be written.
  """
  # atomic replace so a concurrent reader never sees a half-written record
  # waiver: temp-file naming idiom, not a domain constant
  fd, tmp = tempfile.mkstemp(prefix = ".flag.", suffix = ".tmp", dir = str(target.parent))
  # noinspection PyBroadException
  try:
    # waiver: stdlib file-mode idiom
    with os.fdopen(fd, "w", encoding = "utf-8") as fh:
      json.dump(entry, fh, indent = 2)
    os.replace(tmp, target)
  except Exception:
    # best-effort cleanup before surfacing the failure — nothing on this host ever
    # collects an orphan temp file in the shared flag directory
    try:
      os.unlink(tmp)
    except OSError:
      pass
    raise


def _window_key(raw: object) -> str:
  """
  Derive the file-name part naming a window.

  Args:
    raw: The window type as the provider sent it.

  Returns:
    The window type when it is safe as a path segment, else the unknown stem.
  """
  return raw if isinstance(raw, str) and raw and set(raw) <= _SAFE_KEY_CHARS else UNKNOWN_KEY


def _compute_reset(info: dict, trigger: str, window: str) -> float:
  """
  Compute when the stop a trigger names ends.

  Args:
    info: One rate-limit payload as carried by a stream frame.
    trigger: The trigger token the reset is wanted for.
    window: The window's name, used in the diagnostic line.

  Returns:
    The reset time in epoch seconds; the fallback expiry when the payload names none that can be read as a date.
  """
  # an overage trigger is bounded by the overage window, every other trigger by the plain one
  # waiver: external Claude Code stream-json field names, not internal keys
  order = ("overageResetsAt", "resetsAt") if trigger == "overage" else ("resetsAt", "overageResetsAt")
  resets = next(( info[key] for key in order if isinstance(info.get(key), (int, float)) ), None)

  # guard: a reset no date can hold (milliseconds sent as seconds, overflow, non-finite) is
  # repaired to absent, so every reader can still format the record it lands on
  if resets is not None and not _is_date(resets):
    sys.stderr.write(f"{STDERR_PREFIX} ignoring reset {resets!r} for {window} — not representable as a date\n")
    resets = None
  return resets if resets is not None else time.time() + FALLBACK_TTL_SEC


def save_record(info: dict, trigger: str, *, measured_at: float | None = None) -> None:
  """
  Persist one stop by the provider to the host-local flag directory.

  Best-effort: a write failure is reported on stderr and swallowed — the guard must never take
  down the daemon it protects.

  A reset the payload names that cannot be read as a date (for example milliseconds sent as seconds)
  is reported on stderr and treated as absent, so the record carries the fallback expiry instead.

  Guarantees:
    - Never raises: a write failure of any kind is reported on stderr and swallowed instead of
      propagating to the caller.
    - A failed write leaves no temporary file behind in the flag directory.
    - A written record carries the writer's account identity, so it reaches every reader running under the same
      account, wrapper or runtime, and no reader of another; it stops counting once the window's reset time passes
      or a reading of the same window measured no earlier takes its place.
    - A record is filed per (window, account) under the same file-name scheme the runtime uses, so two accounts
      raising the same window never overwrite each other's records.
    - A written record always carries a reset time that can be read as a calendar date; a reset the payload
      names that cannot be read as one is reported on stderr and replaced by the fallback expiry, exactly as
      for a payload with no reset.

  Args:
    info: The rate-limit payload that raised the flag.
    trigger: The trigger token that fired for this payload.
    measured_at: The time the payload was measured, in epoch seconds; None for the current time.
  """

  # Contract:
  # A write failure of any kind is reported on stderr and swallowed; this function never raises
  # and never takes down the process that called it.

  # Contract:
  # A failed write leaves no temporary file behind in the shared flag directory.

  # Contract:
  # A written record carries the writer's account identity, so it reaches every reader running
  # under the same account, wrapper or runtime, and no reader of another. It stops counting once
  # the window's reset time passes, or once a reading of the same window measured no earlier takes
  # its place.

  # Contract:
  # Records are filed per (window, account) under the same file-name scheme the runtime uses,
  # so two accounts raising the same window never overwrite each other's records, and a record
  # the wrapper writes is the same file the runtime would write for that window and account.

  # Contract:
  # A record written here MUST carry a reset time that can be read as a calendar date.
  # A reset the payload names that cannot be read as one (overflow, non-finite, out of range,
  # e.g. milliseconds sent as seconds) is reported on stderr and replaced by the fallback expiry,
  # exactly as for a payload with no reset.

  now = time.time()

  # the window names the file, the reset bounds the record
  # waiver: external Claude Code stream-json field name, not an internal key
  window = _window_key(info.get("rateLimitType"))
  effective = _compute_reset(info, trigger, window)

  # a record born expired protects nothing — the warning is the only clock-skew signal a
  # third-party daemon's host ever emits
  if effective <= now:
    sys.stderr.write(
      f"{STDERR_PREFIX} record for {window} is already expired on write "
      f"(resets_at={effective}, now={now}) — clock skew?\n"
    )

  # the identity is used twice below (record field + filename) and may cost a config read
  account = read_account_identity()

  # field names shared with rate_limit_flag.py, duplicated by the standalone contract
  # waiver: record and stream-json field names, a fixed cross-writer contract
  entry = {
    "resets_at": effective,
    # waiver: external Claude Code stream-json field name, not an internal key
    "status": str(info.get("status") or ""),
    # waiver: external Claude Code stream-json field name, not an internal key
    "is_using_overage": info.get("isUsingOverage") is True,
    "trigger": trigger,
    "writer": _WRITER,
    "written_at": measured_at if measured_at is not None else now,
    _ACCOUNT_FIELD: account,
  }
  # noinspection PyBroadException
  try:
    # one file per (window, account), named exactly as rate_limit_flag.py names it — two accounts
    # raising the same window must never overwrite each other's records
    # waiver: filesystem suffix idiom and record-name separator, shared with rate_limit_flag.py
    target = flag_dir() / f"{window}{_NAME_SEP}{account}.json"
    target.parent.mkdir(parents = True, exist_ok = True)
    _replace_json(target, entry)
  # waiver: the guard must never take down the daemon it protects, whatever the write failure was
  # pylint: disable-next=broad-exception-caught
  except Exception as error:
    sys.stderr.write(f"{STDERR_PREFIX} cannot write rate-limit flag: {error}\n")


def _is_date(value: int | float) -> bool:
  """
  Report whether an epoch-seconds value can be turned into a calendar date.

  Args:
    value: Candidate reset timestamp in epoch seconds.

  Returns:
    True when the value names a representable UTC date; False for an overflowing, non-finite,
    or out-of-range value.
  """
  try:
    datetime.fromtimestamp(float(value), tz = UTC)
  except (OverflowError, ValueError, OSError):
    return False
  return True


def find_real_claude() -> str | None:
  """
  Locate the real `claude` executable by scanning PATH, excluding this wrapper itself.

  Returns:
    Absolute path to the first `claude` on PATH that is not this script, or None when PATH
    holds no other candidate.
  """
  own = Path(sys.argv[0]).resolve()
  # waiver: environment-variable name, not a domain key
  for entry in os.environ.get("PATH", "").split(os.pathsep):
    # guard: an empty PATH entry historically means "current directory" — never a claude home
    if not entry:
      continue
    candidate = Path(entry) / _CLAUDE

    # only an executable file that is not this very wrapper qualifies
    if not candidate.is_file() or not os.access(candidate, os.X_OK):
      continue

    # PATH may list the wrapper's own directory first — never wrap ourselves
    if candidate.resolve() == own:
      continue
    return str(candidate)
  return None


def is_headless(argv: list[str]) -> bool:
  """
  Report whether an argument vector marks a headless `claude -p` / `--print` invocation.

  Args:
    argv: The argument vector after the program name.

  Returns:
    True when a headless token is present.
  """
  return any(token in _HEADLESS_TOKENS for token in argv)


def is_stream_json(argv: list[str]) -> bool:
  """
  Report whether the caller asked for stream-json output.

  Both argument spellings are recognised: the two-token `--output-format stream-json` and the
  single-token `--output-format=stream-json`.

  Args:
    argv: The argument vector after the program name.

  Returns:
    True when the stream-json output format is requested.
  """
  for idx, arg in enumerate(argv):
    if arg == _OUTPUT_FORMAT_TOKEN and idx + 1 < len(argv) and argv[idx + 1] == _STREAM_JSON:
      return True
    if arg == f"{_OUTPUT_FORMAT_TOKEN}={_STREAM_JSON}":
      return True
  return False


def run_streaming(real: str, argv: list[str]) -> int:
  """
  Run a stream-json headless call, forwarding its output while reading rate-limit frames.

  Stdout lines are forwarded verbatim as they arrive, so the caller's own stream parsing is
  unaffected; the rate-limit readings the stream carries are shared with the host.

  Guarantees:
    - Every stdout line reaches the caller unmodified and as soon as it arrives, before
      any rate-limit frame inspection runs on it.

  Args:
    real: Absolute path to the real `claude` executable.
    argv: The argument vector after the program name, forwarded unchanged.

  Returns:
    The child's exit code.
  """

  # Contract:
  # Every stdout line is written to the caller verbatim and immediately, unaffected by
  # the frame inspection that runs after it.

  # stdin, stderr, and the exit code pass through untouched; only stdout is tapped
  with subprocess.Popen([ real, *argv ], stdout = subprocess.PIPE, text = True, encoding = "utf-8",
    # waiver: stdlib decode-error mode, not a domain constant
    errors = "replace") as proc:
    # PIPE above guarantees a stream; the check narrows the Optional for the reader loop
    if proc.stdout is not None:
      # forward each line as it arrives, feeding the flag from the same bytes
      for line in proc.stdout:
        sys.stdout.write(line)
        sys.stdout.flush()
        save_readings(line)
    proc.wait()
    return proc.returncode


def main(argv: list[str]) -> int:
  """
  Dispatch one wrapper invocation: passthrough, refuse, or stream-and-record.

  Guarantees:
    - An interactive (non-headless) invocation always passes straight through with no
      rate-limit check; only a headless call is ever subject to refusal.

  Args:
    argv: The argument vector after the program name.

  Returns:
    The exit code to terminate with; interactive calls never return (the process is replaced).
  """
  real = find_real_claude()

  # guard: no real claude anywhere on PATH — nothing to wrap
  if real is None:
    # waiver: one-off human-facing message
    sys.stderr.write(f"{STDERR_PREFIX} no `claude` executable found on PATH\n")
    return EXIT_NO_CLAUDE

  # Domain(runtime.job-execution):
  # # Guard scope: headless calls only
  # The rate-limit guard protects unattended, automated calls from burning tokens against a closed or nearly spent
  # window — it was never meant to stand between an operator and their own interactive session. An interactive
  # invocation always passes straight through with no check at all; only a headless, non-interactive call is ever
  # subject to refusal, since that is the shape every unattended daemon actually uses to spend tokens on its own.

  # Contract:
  # An interactive (non-headless) invocation always passes straight through with no
  # rate-limit check at all; only a headless call is ever subject to refusal.

  # Interactive session: replace this process outright — no pre-check, no pipe, no TTY breakage.
  # The guard never refuses the operator their own session.
  if not is_headless(argv):
    os.execv(real, [ real, *argv ])

  # guard: headless under a raised flag — refuse before any tokens burn
  if is_raised():
    # waiver: one-off human-facing message
    sys.stderr.write(f"{STDERR_PREFIX} rate-limit flag raised — skipping headless call\n")
    return EXIT_RATE_LIMITED

  # a stream-json caller shares its frames with the host; a text caller just runs
  if is_stream_json(argv):
    return run_streaming(real, argv)
  return subprocess.run([ real, *argv ], check = False).returncode


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
