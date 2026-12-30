"""
Host-local subscription-rate-limit readings shared by every token-burning process on this machine.

The records live outside any repository, so a daemon in one checkout, a daemon in another, and the
`lazy-claude` wrapper in a third-party repository all observe the same windows. What they share is the last
reading of each window of an account; whether a reading stops work is decided by each project against its own
settings. One file per window and account keeps a write for one of them from overwriting another; writers of
readings take turns, and the newer reading of a window stays.

A stop by the provider itself, a closed window or paid overage, is also stored as a record directly in the flag
directory: a reader of an earlier version knows only those records and holds on any of them.

Every read failure is fail-open: an unreadable or malformed record is ignored, so it holds nobody, and is
recorded in the error ledger of the repository the caller names, never raised as an exception into
the caller's flow. A later clean pass closes the incident.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
# pylint: disable-next=import-error
from constants import (
  FULL_PERCENT, DaemonKey, IncidentActor, IncidentKey, IncidentKind, IncidentPhase, IncidentResolution,
  IncidentSeverity,
  RateLimitGuardKey, RateLimitRecordKey, RateLimitTrigger, SettingsFile, SettingsKey, StateKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_env import CLAUDE_PROVIDER  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The literal path contract between every writer and reader on this host — daemons in any
# checkout, and the `lazy-claude` wrapper in repositories that know nothing about lazycortex.
FLAG_REL = "lazycortex/rate-limit"
# Subdirectory of the flag directory holding the last reading of every window. A reader of an earlier version
# lists only the files directly in the flag directory, so it never takes a reading for a stop.
READINGS_DIR = "readings"
# File inside the readings directory every writer locks while it replaces a reading.
_LOCK_NAME = ".lock"
# Separator between the window and the account in a record's file name.
_NAME_SEP = "--"
# Stop boundary shipped as the default for every provider: a project starts no job of the provider at or above this
# spent percent of a window.
STOP_AT_PERCENT_DEFAULT = 97.0

# The shortest window the provider enforces, used as the lifetime of a record whose frame
# carried no reset timestamp at all.
FALLBACK_TTL_SEC = 5 * 3600
# Filename stem for a frame that named no window type.
UNKNOWN_KEY = "unknown"
# Prefix opening every diagnostic line this module writes to stderr and the detail of every ledger incident it opens.
STDERR_PREFIX = "rate-limit flag:"
# Incident-key prefix of a failure the flag met for one repository, followed by `<repo name>/<cause>`.
_INCIDENT_PREFIX = "rate-limit-flags:"
# Cause of the incident a flag directory that cannot be located opens.
_CAUSE_DIR_UNLOCATABLE = "flag_dir_unlocatable"
# Cause of the incident a flag directory that cannot be listed opens.
_CAUSE_DIR_UNLISTABLE = "flag_dir_unlistable"
# Cause of the incident a record that cannot be read, parsed or used opens.
_CAUSE_RECORD_UNREADABLE = "flag_record_unreadable"
# Cause of an incident only an earlier version opened, for a record it could not delete; nothing deletes records now.
_CAUSE_RECORD_UNDELETABLE = "flag_record_undeletable"
# The causes a scan of the flag directory can meet, each closed by a scan that meets none of them.
_SCAN_CAUSES = (
  _CAUSE_DIR_UNLOCATABLE, _CAUSE_DIR_UNLISTABLE, _CAUSE_RECORD_UNREADABLE, _CAUSE_RECORD_UNDELETABLE,
)
# Window-type characters accepted into a filename; anything else is filed as unknown rather
# than trusted as a path segment.
_SAFE_KEY_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789_-")


def read_account_identity() -> str:
  """
  Resolve the identity of the account the current process spends tokens under.

  Scopes rate-limit flag records to the account currently spending tokens, so a record raised
  under one account cannot gate a different account sharing the same host.

  Guarantees:
    - Resolution follows a fixed precedence: an explicit token's digest, then the machine
      login's account id, then a shared unknown bucket for a process with neither — so two
      processes spending under the same account always agree on the identity string.
    - Never raises: whatever the state of the machine's login record, the call returns an identity.

  Returns:
    A short stable identity string; never empty, never the raw token.
  """

  # Contract:
  # The identity resolves via a fixed precedence — an explicit token, then the machine
  # login's account id, then a shared unknown bucket — so two processes spending under the
  # same account always resolve to the same identity string on this host.

  # Contract:
  # Resolution NEVER raises: whatever the state of the machine's login record,
  # the call returns an identity.

  # Domain(runtime.job-execution):
  # # Per-account rate-limit scoping
  # Daemons on one host can spend tokens under different accounts, and each account has its own usage windows, so
  # what is measured under one account must not hold a process spending under a different account. The account
  # identity used to scope a window is the effective credential the spending process carries: the digest of an
  # exported token when one is set, else the id of the machine login's account, else a shared bucket for a process
  # with neither. A record written before this scoping existed carries no account identity and stays host-global:
  # whatever it holds, it holds for every process on the host, regardless of the account it spends under.

  # an explicit token is the effective account, whatever the machine login says
  token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
  if token:
    # surrogateescape round-trips the raw bytes of a non-UTF-8 environment value instead of raising
    # waiver: digest-length literal — 12 hex chars are ample for a per-host account set
    return "tok-" + hashlib.sha256(token.encode("utf-8", "surrogateescape")).hexdigest()[:12]

  # ambient login: the account id recorded by the Claude CLI's own config
  try:
    # waiver: external Claude Code config path and field names, not internal keys
    cfg = json.loads((Path.home() / ".claude.json").read_text(encoding = "utf-8"))
    # waiver: external Claude Code config field names, not internal keys
    uuid = str((cfg.get("oauthAccount") or {}).get("accountUuid") or "")
  # ValueError covers both a JSON parse failure and a file that is not valid UTF-8; AttributeError
  # covers a config, or an `oauthAccount` value, that is not an object; RuntimeError is what
  # `Path.home()` raises when no home directory resolves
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

  # Domain(runtime.job-execution):
  # # Shared usage readings of an account
  # What the projects of one account share is the measurement, not the stop. For each usage window, the weekly one
  # and the five-hour one, one host-local place keeps the last reading of the account: the share of the window spent,
  # when the window resets and when the share was measured. Every reading is stored, not only one that reached
  # somebody's limit, whoever took it: a daemon of any checkout, or a wrapper script in a third-party repository. A
  # frame that reports neither a share nor a stop for a window leaves the last reading standing. A reading never
  # gives way to one measured before it, in whatever order the two arrive. The one exception is a stored reading
  # stamped in the future, which is a clock error. A reading counts until its window resets.

  # Contract:
  # The record layout under this directory is one cross-version format, shared with the standalone `lazy-claude`
  # wrapper without an import between the two: readings live in `readings/`, stop records directly in this
  # directory, each file is named `<window>--<account>.json`, and a writer compares and replaces a reading only while
  # it holds an exclusive lock on `readings/.lock`. The fields are `resets_at`, `status`, `is_using_overage`,
  # `writer` and `account`, plus `utilization`, `overage_resets_at` and `measured_at` on a reading, and `trigger`
  # and `written_at` on a stop record. A change on one side MUST be made on the other and MUST stay readable by an
  # earlier version.

  # waiver: environment-variable name, not a domain key
  base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
  return Path(base) / FLAG_REL


def resolve_config(daemon: dict, provider: str = CLAUDE_PROVIDER) -> dict:
  """
  Resolve the guard configuration from a `daemon` settings section.

  Every trigger defaults to enabled and the stop boundary to its shipped default, so a
  section predating the guard — or one a migration has not reached — protects rather than
  exposes the provider's budget.

  Guarantees:
    - Every guard key defaults to its protecting value when the settings section omits it:
      every trigger enabled, and the stop boundary at its shipped default.

  Args:
    daemon: The parsed `daemon` section of `lazy.settings.json`.
    provider: Name of the provider whose stop boundary is resolved; the Claude subscription when omitted.

  Returns:
    A dict carrying every guard key with its effective value — the boolean triggers plus the provider's
    `stop_at_percent` as a float.

  Raises:
    ValueError: If the configured boundaries are not an object, or the provider's boundary is not a percent above 0
      and up to 100.
  """

  # Contract:
  # Every guard key MUST default to its protecting value — triggers enabled, boundary at
  # `STOP_AT_PERCENT_DEFAULT` — whenever the settings section omits it, so an unconfigured
  # or not-yet-migrated project is guarded exactly as a configured one would be.

  # Domain(runtime.job-execution):
  # # Guard defaults protect, never expose
  # A settings section that predates this guard, or one a migration has not yet reached, carries no opinion on any
  # of these keys — and a missing opinion is read as the safest one rather than the loosest. Every trigger defaults
  # to enabled and every provider's stop boundary to its shipped value, so an unconfigured project stops at that
  # share and at a stop by the provider exactly as a configured one would, instead of silently running unguarded
  # until an operator opts in.

  # resolve the guard block, defaulting every key toward protecting the subscription
  raw = daemon.get(DaemonKey.RATE_LIMIT_GUARD)
  block = raw if isinstance(raw, dict) else {}
  return {
    RateLimitGuardKey.ENABLED:            bool(block.get(RateLimitGuardKey.ENABLED, True)),
    RateLimitGuardKey.ON_ALLOWED_WARNING: bool(block.get(RateLimitGuardKey.ON_ALLOWED_WARNING, True)),
    RateLimitGuardKey.ON_REJECTED:        bool(block.get(RateLimitGuardKey.ON_REJECTED, True)),
    RateLimitGuardKey.ON_OVERAGE:         bool(block.get(RateLimitGuardKey.ON_OVERAGE, True)),
    RateLimitGuardKey.STOP_AT_PERCENT:    _resolve_boundary(block.get(RateLimitGuardKey.STOP_AT_PERCENT), provider),
  }


# waiver: `object` is the honest type, the value comes from a settings document as written and is narrowed inside
def _resolve_boundary(boundaries: object, provider: str) -> float:
  """
  Resolve the stop boundary of one provider from the configured boundaries.

  Args:
    boundaries: The `stop_at_percent` value as written in the settings, or None when the settings name none.
    provider: Name of the provider whose boundary is wanted.

  Returns:
    The percent of a window at which the provider's jobs stop; the shipped default when none is set for it.

  Raises:
    ValueError: If the boundaries are not an object, or the provider's boundary is not a percent above 0 and up to
      100.
  """
  # guard: a project that names no boundary stops at the shipped one
  if boundaries is None:
    return STOP_AT_PERCENT_DEFAULT
  path = f"{SettingsKey.DAEMON}.{DaemonKey.RATE_LIMIT_GUARD}.{RateLimitGuardKey.STOP_AT_PERCENT}"

  # guard: boundaries are an object of provider names
  if not isinstance(boundaries, dict):
    raise ValueError(f"{path}: expected an object of provider names, got {boundaries!r}")
  value = boundaries.get(provider, STOP_AT_PERCENT_DEFAULT)

  # guard: a boundary is a percent of the window
  if (number := _read_number(value)) is None or not 0 < number <= FULL_PERCENT:
    raise ValueError(f"{path}.{provider}: expected a percent above 0 and up to 100, got {value!r}")
  return number


def parse_frames(stdout: str) -> list[dict]:
  """
  Extract every rate-limit payload carried by a stream-json stdout buffer.

  Guarantees:
    - A line that fails to parse, or whose payload is not a rate-limit event, is skipped
      rather than raised, so extraction never aborts on one malformed line.

  Args:
    stdout: Raw stdout produced by a `claude -p --output-format stream-json` invocation.

  Returns:
    The payload dicts in the order they appeared; empty when the buffer carries none.
  """

  # Contract:
  # A line that is not valid JSON, or whose payload is not a rate-limit event object, is
  # skipped rather than raised — extraction never aborts on one malformed line.

  # the payloads alone, without the time each was measured
  return [ info for info, _ in _parse_events(stdout) ]


def _parse_events(stdout: str) -> list[tuple[dict, float]]:
  """
  Extract every rate-limit payload of a stream-json buffer with the time it was measured.

  Args:
    stdout: Raw stdout produced by a `claude -p --output-format stream-json` invocation.

  Returns:
    Each payload and its time in epoch seconds, in the order they appeared; the current time stands in for a
    stamp that is absent, unreadable or in the future.
  """

  # every payload is paired with the time it was measured
  found: list[tuple[dict, float]] = []
  for line in stdout.splitlines():
    raw = line.strip()

    # the parse is skipped for every line that cannot be the frame this function wants —
    # a transcript is megabytes and only these few lines carry the marker
    # waiver: external Claude Code stream-json field name, not an internal key
    if not raw or "rate_limit_event" not in raw:
      continue
    try:
      frame = json.loads(raw)
    except json.JSONDecodeError:
      continue

    # only rate-limit events carry a payload this module reads
    # waiver: external Claude Code stream-json field name, not an internal key
    if not isinstance(frame, dict) or frame.get("type") != "rate_limit_event":
      continue
    # waiver: external Claude Code stream-json field name, not an internal key
    info = frame.get("rate_limit_info")

    # guard: the event carried no payload object to read
    if not isinstance(info, dict):
      continue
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
  if info.get("status") == RateLimitTrigger.REJECTED:
    return RateLimitTrigger.REJECTED

  # spend has crossed into paid overage — an absent field means unknown, never "no"
  # waiver: external Claude Code stream-json field name, not an internal key
  if info.get("isUsingOverage") is True:
    return RateLimitTrigger.OVERAGE
  return None


def find_hold(entry: dict, cfg: dict, now: float) -> tuple[str, float] | None:
  """
  Decide whether one stored record keeps a project from starting jobs under its own configuration.

  Guarantees:
    - A trigger disabled in `cfg` is never reported, regardless of the record's contents.
    - The provider's early warning never holds by itself; a record without a measured share never holds on spend.

  Args:
    entry: A stored reading or stop record with a usable reset time.
    cfg: The project's effective guard configuration, as returned by `resolve_config`.
    now: The current time in epoch seconds.

  Returns:
    The trigger that holds the longest and the epoch-second time it lets go, or None when nothing holds.
  """

  # Contract:
  # A trigger disabled in the configuration MUST NEVER be reported, regardless of the record's
  # contents; only a trigger explicitly enabled in `cfg` can hold the project.

  # Contract:
  # The provider's early-warning status NEVER holds by itself: spend holds only when a measured share reaches the
  # project's boundary. An early-warning stop record of an earlier version carries no measured share, so on its
  # own it holds nobody.

  # Domain(runtime.job-execution):
  # # Per-project stop boundary of a provider
  # Every project names, for each provider, the percent of a usage window it may spend up to. Before each job it
  # compares the last live reading of each window of its account with that share: a reading below it lets the job
  # start, and a reading equal to it or above keeps the job waiting, at the latest until the window resets. Each
  # project judges by its own share alone, so projects of one account may name different shares, which gives them
  # priorities: the one with the lowest share stops first and leaves the rest of the window to the others. A changed
  # share takes effect at the next job, with nothing to release. A project that switched this trigger off is not
  # held by its share. The provider's own early warning plays no part, because it comes long before the window is
  # exhausted and is the same for every project. A reading without a measured share never holds a project this way.

  # Domain(runtime.job-execution):
  # # Stops by the provider
  # Only the provider stops every project of an account at once, whatever share each of them allows itself. It does
  # so by closing a window or by starting to bill paid overage. Each of the two holds every project that has not
  # switched that particular trigger off, and lasts until the reset of what it closed.

  resets = float(entry[RateLimitRecordKey.RESETS_AT])

  # paid overage ends on a clock of its own; without a usable one the window's reset bounds it
  overage_resets = _to_number(entry.get(RateLimitRecordKey.OVERAGE_RESETS_AT)) or resets
  boundary = float(cfg[RateLimitGuardKey.STOP_AT_PERCENT]) / FULL_PERCENT
  utilization = _read_number(entry.get(RateLimitRecordKey.UTILIZATION))

  # each enabled trigger is judged on its own, with the time it would let go
  holds = []
  if cfg[RateLimitGuardKey.ON_REJECTED] and entry.get(RateLimitRecordKey.STATUS) == RateLimitTrigger.REJECTED:
    holds.append(( RateLimitTrigger.REJECTED, resets ))
  if cfg[RateLimitGuardKey.ON_OVERAGE] and entry.get(RateLimitRecordKey.IS_USING_OVERAGE) is True:
    holds.append(( RateLimitTrigger.OVERAGE, overage_resets ))
  if cfg[RateLimitGuardKey.ON_ALLOWED_WARNING] and utilization is not None and utilization >= boundary:
    holds.append(( RateLimitTrigger.ALLOWED_WARNING, resets ))

  # the longest one still running decides when work may start again
  return max(( hold for hold in holds if now < hold[1] ), key = lambda hold: hold[1], default = None)


def record_frames(stdout: str, *, writer: str) -> int:
  """
  Share the last reading of every window the rate-limit frames of a session describe.

  Guarantees:
    - Every reading is stored, whatever the settings of the project whose session took it.
    - A stored reading is never replaced by one measured before it, unless the stored one is stamped in the future.
    - A stop by the provider, a closed window or paid overage, is also stored as a record a reader of an earlier
      version holds on; a mere reading never is.

  Notes:
    - Writes under the host-local flag directory and may block while another writer replaces a reading.

  Args:
    stdout: Raw stdout produced by a `claude -p --output-format stream-json` invocation.
    writer: Label identifying the writing process, stored for operator diagnosis.

  Returns:
    The number of rate-limit frames the buffer carried.

  Raises:
    OSError: If a reading or a stop record cannot be written.
  """

  # Contract:
  # Every reading MUST be stored, whatever the guard settings of the project whose session took it: the settings
  # say when that project stops, never what the other projects of the account may know.

  # Contract:
  # A stored reading is NEVER replaced by one of the same window and account measured before it, in whatever order
  # the two are recorded. The one exception is a stored reading stamped in the future: it is a clock error and is
  # replaced.

  # Contract:
  # Only a stop by the provider, a closed window or paid overage, leaves a record directly in the flag directory; a
  # mere reading or an early warning never does, so a reader of an earlier version, which holds on every such
  # record, is not stopped by it.

  # Domain(runtime.job-execution):
  # # Provider stops seen by earlier versions
  # The daemons of one host are not all updated at once, and an earlier version knows only stop records: any such
  # record it finds holds it. A closed window or paid overage is therefore also stored in that older form, so those
  # daemons keep stopping. A mere reading or an early warning is never stored that way, because it would stop an
  # earlier version although the provider has stopped nobody. A current version sets a stop record aside once a
  # reading of the same window has been measured no earlier, and judges the reading alone. An early-warning record
  # left by an earlier version carries no measured share, so it holds no current project.

  events = _parse_events(stdout)

  # guard: the session carried no reading — the account is not worth resolving
  if not events:
    return 0
  account = read_account_identity()
  for info, measured_at in events:
    for window, reading in _build_readings(info, measured_at, writer = writer, account = account).items():
      save_reading(window, reading)

    # a stop by the provider is also left where a reader of an earlier version looks for it
    if (trigger := evaluate_trigger(info)) is not None:
      record(info, trigger, writer = writer, measured_at = measured_at)
  return len(events)


def _build_readings(info: dict, measured_at: float, *, writer: str, account: str) -> dict[str, dict]:
  """
  Turn one rate-limit payload into a reading per window it describes.

  Args:
    info: One rate-limit payload as carried by a stream frame.
    measured_at: The time the payload was measured, in epoch seconds.
    writer: Label identifying the writing process.
    account: The identity of the account the payload describes.

  Returns:
    The reading of each window by window name; a window with neither a utilization nor a stop is left out.
  """
  # every window the payload lists, then the one it is about, whose top-level fields win
  # waiver: external Claude Code stream-json field name, not an internal key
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
    if utilization is None and status != RateLimitTrigger.REJECTED and not overage:
      continue
    # waiver: external Claude Code stream-json field name, not an internal key
    dated = { **info, "resetsAt": entry.get("resetsAt") }
    readings[window] = {
      RateLimitRecordKey.UTILIZATION:       utilization,
      RateLimitRecordKey.RESETS_AT:         _compute_reset(dated, RateLimitTrigger.REJECTED, window),
      RateLimitRecordKey.OVERAGE_RESETS_AT: overage_resets if overage_resets and is_date(overage_resets) else None,
      RateLimitRecordKey.STATUS:            status,
      RateLimitRecordKey.IS_USING_OVERAGE:  overage,
      RateLimitRecordKey.MEASURED_AT:       measured_at,
      RateLimitRecordKey.WRITER:            writer,
      RateLimitRecordKey.ACCOUNT:           account,
    }
  return readings


def save_reading(window: str, reading: dict) -> None:
  """
  Replace the stored reading of one window and account unless the stored one is newer.

  A stored reading stamped in the future is replaced. A reading without a utilization keeps the share stored for a
  window that had not reset when the new reading was measured.

  Notes:
    - Writes under the host-local flag directory and may block while another writer replaces a reading.

  Args:
    window: The window's name, safe as a file-name part.
    reading: The reading to store.

  Raises:
    OSError: If the readings directory cannot be created or the reading cannot be written.
    RuntimeError: If `XDG_CACHE_HOME` is unset or empty and no home directory resolves.
  """
  # waiver: filesystem suffix idiom, not a domain key
  target = flag_dir() / READINGS_DIR / f"{window}{_NAME_SEP}{reading[RateLimitRecordKey.ACCOUNT]}.json"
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
    if isinstance(stored, dict) and (
      reading[RateLimitRecordKey.MEASURED_AT] < _to_number(stored.get(RateLimitRecordKey.MEASURED_AT)) <= time.time()
    ):
      return

    # a stop that names no utilization measured nothing, so the share last measured in the same window stands
    if (
      isinstance(stored, dict) and reading[RateLimitRecordKey.UTILIZATION] is None
      and _to_number(stored.get(RateLimitRecordKey.RESETS_AT)) > reading[RateLimitRecordKey.MEASURED_AT]
    ):
      reading = {
        **reading, RateLimitRecordKey.UTILIZATION: _read_number(stored.get(RateLimitRecordKey.UTILIZATION)),
      }
    _replace_json(target, reading)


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
    # best-effort cleanup before re-raising — nothing on this host ever collects an orphan
    # temp file in the shared flag directory
    try:
      os.unlink(tmp)
    except OSError:
      pass
    raise


def record(info: dict, trigger: str, *, writer: str, measured_at: float | None = None) -> Path:
  """
  Persist one stop by the provider to the host-local flag directory.

  A record whose window has already reopened by the time it lands is written anyway and reported
  on stderr; readers ignore it, so a clock skew degrades to no protection rather than to a
  permanent stop.

  A reset the payload names that cannot be read as a date (for example milliseconds sent as seconds)
  is reported on stderr and treated as absent, so the record carries the fallback expiry instead.

  Guarantees:
    - A written record is visible to every reader running under the same account identity as the writer,
      regardless of which process or checkout wrote it; it stops counting once the window's reset time passes or a
      reading of the same window measured no earlier takes its place.
    - A legacy record carrying no account field stays visible to every reader on this host.
    - A record is filed per (window, account) under the same file-name scheme the `lazy-claude` wrapper
      uses, so two accounts raising the same window never overwrite each other's records.
    - A written record always carries a reset time that can be read as a calendar date; a reset the payload
      names that cannot be read as one is reported on stderr and replaced by the fallback expiry, exactly as
      for a payload with no reset.

  Args:
    info: The rate-limit payload that raised the flag.
    trigger: The trigger token that fired for this payload.
    writer: Label identifying the writing process, stored for operator diagnosis.
    measured_at: The time the payload was measured, in epoch seconds; None for the current time.

  Returns:
    Path to the record file written.

  Raises:
    OSError: If the flag directory cannot be created or the record cannot be written.
  """

  # Contract:
  # A record written here MUST become visible to every reader running under the same account
  # identity as the writer, regardless of which process or checkout wrote it. It stops counting for
  # a reader once the window's reset time passes, or once a reading of the same window measured no
  # earlier takes its place and is judged instead. A legacy record carrying no account field is
  # visible to every reader on this host, whatever account it runs under, on the same terms.

  # Contract:
  # Records are filed per (window, account) under the same file-name scheme the `lazy-claude`
  # wrapper uses, so two accounts raising the same window never overwrite each other's records,
  # and a record either writer stores for a given window and account is the same file.

  # Contract:
  # A record written here MUST carry a reset time that can be read as a calendar date.
  # A reset the payload names that cannot be read as one (overflow, non-finite, out of range,
  # e.g. milliseconds sent as seconds) is reported on stderr and replaced by the fallback expiry,
  # exactly as for a payload with no reset.

  # Domain(runtime.job-execution):
  # # Fallback expiry for a window with no usable reset
  # Not every rate-limit frame names when its window reopens, and not every named time can be
  # trusted: a reset that cannot be read as a calendar date, typically milliseconds sent where
  # seconds are expected, says nothing reliable about the window. Such a reset is rejected,
  # reported on the error stream, and treated exactly like a frame that names none. In either
  # case the stored entry still needs a lifetime, so it is bounded by the shortest window the
  # provider is known to enforce rather than left open-ended — a record that outlives its true
  # window merely blocks work a little longer than necessary, while a record with no expiry at
  # all, or one expiring at an unreadable time, would block it forever.

  now = time.time()

  # the identity is used twice below (record field + filename) and may cost a config read
  account = read_account_identity()

  # the window names the file, the reset bounds the record
  # waiver: external Claude Code stream-json field name, not an internal key
  window = _window_key(info.get("rateLimitType"))
  effective = _compute_reset(info, trigger, window)
  entry = {
    RateLimitRecordKey.RESETS_AT:        effective,
    # waiver: external Claude Code stream-json field name, not an internal key
    RateLimitRecordKey.STATUS:           str(info.get("status") or ""),
    # waiver: external Claude Code stream-json field name, not an internal key
    RateLimitRecordKey.IS_USING_OVERAGE: info.get("isUsingOverage") is True,
    RateLimitRecordKey.TRIGGER:          trigger,
    RateLimitRecordKey.WRITER:           writer,
    RateLimitRecordKey.WRITTEN_AT:       measured_at if measured_at is not None else now,
    RateLimitRecordKey.ACCOUNT:          account,
  }

  # a record born expired protects nothing — say so where the operator will see it
  if effective <= now:
    sys.stderr.write(
      f"{STDERR_PREFIX} record for {window} is already expired on write "
      f"(resets_at={effective}, now={now}) — clock skew?\n"
    )

  # one file per (window, account), in the directory every reader on this host watches —
  # two accounts raising the same window must never overwrite each other's records
  # waiver: filesystem suffix idiom, not a domain key
  target = flag_dir() / f"{window}{_NAME_SEP}{account}.json"
  target.parent.mkdir(parents = True, exist_ok = True)
  _replace_json(target, entry)
  return target


def read_live_records(*, repo: Path) -> list[dict]:
  """
  Read every record that keeps the given project from starting a job on the Claude subscription now.

  Guarantees:
    - An unlocatable or unlistable flag directory, and an unreadable, malformed, or non-object record, or one whose
      reset time is present but not a number naming a calendar date, is recorded in the error ledger of `repo`,
      keyed per repository and cause, and treated as not raised; a record with no reset time is skipped silently.
    - A clean pass closes the incidents an earlier pass or an earlier version opened.
    - A failure to read a record or the flag directory never reaches the caller as an exception.
    - The project's own guard settings decide: another project's boundary never holds this one, and a project
      whose guard is switched off is never held. A changed boundary applies at the next call.
    - A record whose hold has already let go is excluded, regardless of when it was written.
    - A record measured no later than the last release of this project's queue is excluded.
    - A record of a different account identity than the caller's own is excluded;
      a legacy record with no account field stays visible to every reader on this host.

  Notes:
    - Reads the project's settings, its `state.json` and the shared records from disk.
    - Writes to the error ledger of `repo` when a failure of the read appears or clears.

  Args:
    repo: Repository root of the project: its settings and its last release judge the records, and its error ledger
      receives the failures the read meets and holds the incidents it closes.

  Returns:
    The records that hold the project, each with `trigger` naming what holds it and `resets_at` the time it lets
    go; empty when nothing does.

  Raises:
    json.JSONDecodeError: If the project's `lazy.settings.json` or its local overlay is not valid JSON.
    ValueError: If a settings file is not a JSON object, or the guard's stop boundary is unusable.
    OSError: If the project's settings or `state.json` exist and cannot be read.
  """

  # Contract:
  # Every read path treats an unreadable, malformed, or non-object record, and a record whose
  # reset time is present but unusable (not a number, or not representable as a calendar date),
  # as NOT raised, and the read continues. An unlocatable or unlistable flag directory reads as
  # nothing raised. Every such failure is recorded in the error ledger of the `repo` the caller
  # passes, with incidents keyed per repository and cause, and a clean pass closes the incidents
  # an earlier pass or an earlier version opened, the one for an undeletable record included. A
  # record with no reset time is skipped silently. A failure to read a record or the flag
  # directory NEVER propagates as an exception into the caller's flow.

  # Contract:
  # A record MUST stop being reported once its hold lets go: at the window's reset, or for paid
  # overage at the overage's own reset. Expiry alone releases every caller blocked on it, with no
  # action required from any writer.

  # Contract:
  # A record raised under a different account identity than the caller's own is excluded from
  # the result; a legacy record carrying no account field stays visible to every reader on
  # this host, whatever account it runs under.

  # Domain(runtime.job-execution):
  # # Fail-open reading of the rate-limit flag
  # The flag exists to keep automated work from overrunning the operator's subscription, not to
  # act as a hard security boundary. When a record cannot be trusted — missing, unreadable, or
  # malformed — the guard treats the affected window as not raised rather than refusing to
  # proceed, so a broken or corrupted flag degrades to no protection instead of leaving every
  # process on the host stuck waiting on a signal it can no longer read. An unreadable file,
  # text that is not valid structured data, and a record that is not an object are recorded as
  # an incident in the error ledger of the repository that is reading when skipped, and so is
  # any failure to locate or list the directory that holds the records. A record carrying no
  # reopening time has no window to keep closed and is skipped silently. A record whose
  # reopening time is present but is not a number, or is a number no calendar date can hold
  # (overflowing, a millisecond value, infinity, not a number), is recorded and skipped like an
  # unreadable record. Each cause is one incident per repository, and a later clean read closes
  # it, so the ledger shows only what is still broken. An old or corrupted record must never
  # keep a window closed forever, nor stop the reader.

  # Contract:
  # The verdict is the given project's own: its guard settings and its last release judge the shared records, and
  # nothing another project sets, releases or stops at changes it. A project whose guard is switched off is never
  # held. A changed boundary applies at the next call.

  # Contract:
  # A record measured no later than the project's last release is NEVER reported to that project.

  return judge_records(repo, CLAUDE_PROVIDER, read_account_records(read_account_identity(), repo = repo))


def judge_records(repo: Path, provider: str, records: list[dict]) -> list[dict]:
  """
  Pick out of a provider's records those that keep the project from starting its jobs now.

  The verdict follows the project's own guard settings for that provider and its last release.

  Notes:
    - Reads the project's settings and its `state.json`.

  Args:
    repo: Repository root of the project.
    provider: Name of the provider the records describe.
    records: Records of the provider's windows, each with a usable reset time.

  Returns:
    The records that hold the project, each with `trigger` naming what holds it and `resets_at` the time it lets
    go; empty when nothing does or the guard is switched off.

  Raises:
    json.JSONDecodeError: If the project's `lazy.settings.json` or its local overlay is not valid JSON.
    ValueError: If a settings file is not a JSON object, or the provider's stop boundary is unusable.
    OSError: If the project's settings or `state.json` exist and cannot be read.
  """
  cfg = resolve_config(load_section(Path(repo) / SettingsFile.REL, SettingsKey.DAEMON), provider)

  # guard: the guard is switched off in this project — nothing holds it
  if not cfg[RateLimitGuardKey.ENABLED]:
    return []
  now = time.time()
  released_at = _to_number(runtime_state.load(repo).get(StateKey.RATE_LIMIT_RELEASED_AT))
  held: list[dict] = []
  for entry in records:
    # guard: the operator released this project's queue after the record was measured; a project never released
    # dismisses nothing, a record without a time stamp included
    if released_at and _read_measured_at(entry) <= released_at:
      continue
    if (hold := find_hold(entry, cfg, now)) is not None:
      held.append({ **entry, RateLimitRecordKey.TRIGGER: hold[0], RateLimitRecordKey.RESETS_AT: hold[1] })
  return held


def release(repo: Path) -> None:
  """
  Let one project start jobs again although a stored record holds it.

  Guarantees:
    - Only the given project is released; the shared records stay as they are for every other project.
    - A reading measured after the call is judged anew and can hold the project again.

  Notes:
    - Writes the moment of the release to the project's `state.json`.

  Args:
    repo: Repository root of the project whose queue is released.

  Raises:
    OSError: If the project's `state.json` cannot be read or written.
  """

  # Contract:
  # A release covers the given project alone: no shared record is deleted or changed, so every other project of
  # the account stays held. A reading measured after the release is judged anew and can hold the project again.

  # one moment, taken before the write, separates the records the operator dismissed from later ones
  now = time.time()
  runtime_state.update(repo, lambda state: state.__setitem__(StateKey.RATE_LIMIT_RELEASED_AT, now))


def _read_measured_at(entry: dict) -> float:
  """
  Read when a stored record was measured.

  Args:
    entry: A stored reading or stop record.

  Returns:
    The epoch-second time of the measurement; for a stop record the time the stop was measured, or written when no
    measurement time was given. 0.0 when the record names no time.
  """
  return _to_number(entry.get(RateLimitRecordKey.MEASURED_AT, entry.get(RateLimitRecordKey.WRITTEN_AT)))


def read_account_records(account: str, *, repo: Path) -> list[dict]:
  """
  Collect the last word on every window that concerns the given account.

  Args:
    account: The account identity of the reader.
    repo: Repository root whose error ledger receives the failures the scan meets.

  Returns:
    Every usable reading, and every stop record no reading of its window has overtaken, expired ones included, each
    naming its window.
  """
  # RuntimeError is what `Path.home()` raises when no home directory resolves and no
  # cache-home override is set; with no locatable directory nothing can be raised
  try:
    base = flag_dir()
  except RuntimeError as e:
    _record_failure(repo, _CAUSE_DIR_UNLOCATABLE, f"cannot locate the flag directory: {e}")
    return []
  unreadable: list[str] = []
  try:
    readings = dict(_read_directory(base / READINGS_DIR, account, unreadable))
    stops = _read_directory(base, account, unreadable)
  except OSError as e:
    _record_failure(repo, _CAUSE_DIR_UNLISTABLE, f"cannot list {base}: {e}")
    return []

  # the records skipped as unusable reach the ledger; a scan that met no failure closes what earlier ones opened
  if unreadable:
    _record_failure(repo, _CAUSE_RECORD_UNREADABLE, f"ignoring unreadable record(s): {'; '.join(unreadable)}")
    _settle(repo, tuple(cause for cause in _SCAN_CAUSES if cause != _CAUSE_RECORD_UNREADABLE))
  else:
    _settle(repo, _SCAN_CAUSES)

  # a stop record says nothing once a reading of its window was taken no earlier
  live = [
    *readings.items(),
    *( ( window, entry ) for window, entry in stops
       if window not in readings or _read_measured_at(readings[window]) < _read_measured_at(entry) ),
  ]
  return [ { **entry, RateLimitRecordKey.WINDOW: window } for window, entry in live ]


def _read_directory(directory: Path, account: str, unreadable: list[str]) -> list[tuple[str, dict]]:
  """
  Read the usable record files of one directory that concern the given account.

  Args:
    directory: Directory holding one record file per window and account; it need not exist.
    account: The account identity of the reader.
    unreadable: Receives one line per record file skipped as unusable.

  Returns:
    The window name and parsed record of each usable record of the account or without an account, expired ones
    included, in file-name order.

  Raises:
    OSError: If the directory exists and cannot be listed.
  """
  # guard: no writer has ever stored a record here
  if not directory.is_dir():
    return []

  # every record file is read and judged on its own; one bad file never stops the scan
  found: list[tuple[str, dict]] = []
  for name in sorted(os.listdir(directory)):
    # guard: only record files belong to this contract
    # waiver: filesystem suffix idiom, not a domain key
    if not name.endswith(".json"):
      continue
    try:
      entry = json.loads((directory / name).read_text(encoding = "utf-8"))
    # ValueError covers both a JSON parse failure and a file that is not valid UTF-8
    except (OSError, ValueError) as e:
      unreadable.append(f"{name}: {e}")
      continue

    # guard: a record that is not an object cannot carry a window
    if not isinstance(entry, dict):
      unreadable.append(f"{name}: not an object")
      continue
    resets = entry.get(RateLimitRecordKey.RESETS_AT)

    # guard: a record without a reset timestamp has no window to keep closed
    if resets is None:
      continue

    # guard: a reset that is not a number naming a date cannot be compared with the clock — an old
    # or corrupted record is reported and skipped like an unreadable one
    if not isinstance(resets, (int, float)) or not is_date(resets):
      unreadable.append(f"{name}: reset time is not a number naming a date")
      continue

    # another account's window says nothing about this reader's budget; a record
    # without the field predates the scoping and stays visible to everyone
    owner = entry.get(RateLimitRecordKey.ACCOUNT)
    if isinstance(owner, str) and owner and owner != account:
      continue
    # waiver: filesystem suffix idiom, not a domain key
    found.append(( name.removesuffix(".json").partition(_NAME_SEP)[0], entry ))
  return found


def _incident_key(repo: Path, cause: str) -> str:
  """
  Build the key of a repository's incident for one failure cause of the flag.

  Args:
    repo: Repository root whose error ledger holds the incident.
    cause: The failure cause.

  Returns:
    The key `rate-limit-flags:<repo name>/<cause>`.
  """
  return f"{_INCIDENT_PREFIX}{Path(repo).name}/{cause}"


def _record_failure(repo: Path, cause: str, detail: str) -> None:
  """
  Open a repository's incident for one failure the flag met.

  Args:
    repo: Repository root whose error ledger receives the incident.
    cause: The failure cause.
    detail: One line naming what failed.
  """
  error_ledger.record(Path(repo), {
    IncidentKey.INCIDENT: _incident_key(repo, cause),
    IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.DAEMON_ERROR,
    IncidentKey.CAUSE: cause,
    IncidentKey.ACTOR: IncidentActor.DAEMON,
    IncidentKey.SEVERITY: IncidentSeverity.WARN,
    IncidentKey.DETAIL: f"{STDERR_PREFIX} {detail}",
  })


def _settle(repo: Path, causes: tuple[str, ...]) -> None:
  """
  Close a repository's open incidents of the given flag failure causes.

  Notes:
    - Reads the error journal once per cause; writes nothing for an incident that is not open.

  Args:
    repo: Repository root whose error ledger holds the incidents.
    causes: The causes whose step has just succeeded.
  """
  # limit: one journal read per cause on every clean scan, bounded by the journal's retention window; keep an index
  # of open incidents if the scan rate ever makes those reads show
  for cause in causes:
    error_ledger.resolve_if_open(
      Path(repo), _incident_key(repo, cause), resolution = IncidentResolution.AUTO_RECOVERED,
      kind = IncidentKind.DAEMON_ERROR, actor = IncidentActor.DAEMON,
    )


def is_raised(*, repo: Path) -> bool:
  """
  Report whether a rate-limit record keeps the given project from starting a job on the Claude subscription now.

  Args:
    repo: Repository root of the project: its settings and its last release judge the records, and its error ledger
      receives the failures the read meets and holds the incidents it closes.

  Returns:
    True while at least one record of the caller's account, or one without an account, holds the project.

  Raises:
    json.JSONDecodeError: If the project's `lazy.settings.json` or its local overlay is not valid JSON.
    ValueError: If a settings file is not a JSON object, or the guard's stop boundary is unusable.
    OSError: If the project's settings or `state.json` exist and cannot be read.
  """
  return bool(read_live_records(repo = repo))


def read_resets_at(*, repo: Path) -> float | None:
  """
  Report when the last record holding the given project's Claude subscription jobs lets them go.

  Args:
    repo: Repository root of the project: its settings and its last release judge the records, and its error ledger
      receives the failures the read meets and holds the incidents it closes.

  Returns:
    The largest reset timestamp across the records that hold the project, or None when nothing does.

  Raises:
    json.JSONDecodeError: If the project's `lazy.settings.json` or its local overlay is not valid JSON.
    ValueError: If a settings file is not a JSON object, or the guard's stop boundary is unusable.
    OSError: If the project's settings or `state.json` exist and cannot be read.
  """
  raised = read_live_records(repo = repo)

  # guard: nothing raised — there is no reopening to wait for
  if not raised:
    return None
  return max(float(e[RateLimitRecordKey.RESETS_AT]) for e in raised)


def _window_key(raw: object) -> str:
  """
  Derive the file-name part naming a window.

  Args:
    raw: The window type as the provider sent it.

  Returns:
    The window type when it is safe as a path segment, else the unknown stem.
  """
  return raw if isinstance(raw, str) and raw and set(raw) <= _SAFE_KEY_CHARS else UNKNOWN_KEY


def _to_number(value: object) -> float:
  """
  Read a stored field as a finite number.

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


def is_date(value: int | float) -> bool:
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
  # the reset the payload names for the window this trigger closed, as the provider sent it
  resets = _resets_at(info, trigger)

  # guard: a reset no date can hold (milliseconds sent as seconds, overflow, non-finite) is
  # repaired to absent, so every reader can still format the record it lands on
  if resets is not None and not is_date(resets):
    sys.stderr.write(f"{STDERR_PREFIX} ignoring reset {resets!r} for {window} — not representable as a date\n")
    resets = None

  # a frame carrying no reset timestamp still bounds the record — by the shortest window
  return resets if resets is not None else time.time() + FALLBACK_TTL_SEC


def _resets_at(info: dict, trigger: str) -> int | float | None:
  """
  Pick the reset timestamp that describes the window the given trigger closed.

  Args:
    info: One rate-limit payload as carried by a stream frame.
    trigger: The trigger token that fired for this payload.

  Returns:
    The reset timestamp in epoch seconds as the payload carried it, or None when the payload
    carried neither field.
  """
  # waiver: external Claude Code stream-json field name, not an internal key
  window = info.get("resetsAt")
  # waiver: external Claude Code stream-json field name, not an internal key
  overage = info.get("overageResetsAt")

  # Domain(runtime.job-execution):
  # # Two independent reset clocks
  # The provider tracks a plain rate-limit window and a paid-overage window as two separate
  # clocks, each closing and reopening on its own schedule. Which one actually describes the
  # block that just occurred depends on which trigger fired: an overage block is bounded by the
  # overage window reopening, while every other block is bounded by the plain window reopening.

  # an overage trigger is bounded by the overage window, every other trigger by the plain one
  first, second = (overage, window) if trigger == RateLimitTrigger.OVERAGE else (window, overage)
  for value in (first, second):
    # the first field that actually carried a number is the answer
    if isinstance(value, (int, float)):
      return value
  return None
