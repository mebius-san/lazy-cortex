"""
Host-local subscription-rate-limit flag shared by every token-burning process on this machine.

The flag lives outside any repository, so a daemon in one checkout, a daemon in another, and the
`lazy-claude` wrapper in a third-party repository all observe the same windows. One file per
rate-limit window and account keeps writers of different windows or accounts from ever contending;
two writers of the same window and account race harmlessly, since both describe the same window.

Every read failure is fail-open: an unreadable or malformed record is treated as not raised and
recorded in the error ledger of the repository the caller names, never raised as an exception into
the caller's flow. A later clean pass closes the incident.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
# pylint: disable-next=import-error
from constants import (
  DaemonKey, IncidentActor, IncidentKey, IncidentKind, IncidentPhase, IncidentResolution, IncidentSeverity,
  RateLimitGuardKey, RateLimitRecordKey, RateLimitTrigger,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The literal path contract between every writer and reader on this host — daemons in any
# checkout, and the `lazy-claude` wrapper in repositories that know nothing about lazycortex.
FLAG_REL = "lazycortex/rate-limit"
# Warning-trigger stop threshold shipped as the default: a warning frame halts only at or
# above this share of the window (operator decision, 2026-08-19).
WARNING_THRESHOLD_DEFAULT = 0.9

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
# Cause of the incident a live record that cannot be deleted opens.
_CAUSE_RECORD_UNDELETABLE = "flag_record_undeletable"
# The causes a scan of the flag directory can meet, each closed by a scan that meets none of them.
_SCAN_CAUSES = ( _CAUSE_DIR_UNLOCATABLE, _CAUSE_DIR_UNLISTABLE, _CAUSE_RECORD_UNREADABLE )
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
  # Daemons on one host can spend tokens under different accounts, and each account has its own
  # usage windows, so a window raised by one account must not gate a process spending under a
  # different account. The account identity used to scope a window is the effective credential
  # the spending process carries: the digest of an exported token when one is set, else the id of
  # the machine login's account, else a shared bucket for a process with neither. A record written
  # before this scoping existed carries no account identity and stays host-global, gating every
  # process on the host regardless of the account it spends under.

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
  Return the host-local directory holding one record file per rate-limit window and account.

  Returns:
    Absolute path to the flag directory, which need not exist yet.
  """

  # Domain(runtime.job-execution):
  # # Host-wide rate-limit window flag
  # The rate-limit guard keeps one shared, host-local flag directory rather than a per-repository
  # or per-process one. A daemon running out of one checkout, a daemon running out of a different
  # checkout, and a wrapper script in a third-party repository that knows nothing about this
  # project all read and write the same directory, so a window closed by any one of them is seen
  # as closed by every other token-burning process sharing the host and spending under the same
  # account, while a record written before per-account scoping existed stays visible to every
  # process on the host regardless of account.

  # waiver: environment-variable name, not a domain key
  base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
  return Path(base) / FLAG_REL


def resolve_config(daemon: dict) -> dict:
  """
  Resolve the guard configuration from a `daemon` settings section.

  Every trigger defaults to enabled and the warning threshold to its shipped default, so a
  section predating the guard — or one a migration has not reached — protects rather than
  exposes the subscription.

  Guarantees:
    - Every guard key defaults to its protecting value when the settings section omits it:
      every trigger enabled, and the warning threshold at its shipped default.

  Args:
    daemon: The parsed `daemon` section of `lazy.settings.json`.

  Returns:
    A dict carrying every guard key with its effective value — the boolean triggers plus the
    float `warning_utilization_threshold`.
  """

  # Contract:
  # Every guard key MUST default to its protecting value — triggers enabled, threshold at
  # `WARNING_THRESHOLD_DEFAULT` — whenever the settings section omits it, so an unconfigured
  # or not-yet-migrated project is guarded exactly as a configured one would be.

  # Domain(runtime.job-execution):
  # # Guard defaults protect, never expose
  # A settings section that predates this guard, or one a migration has not yet reached, carries
  # no opinion on any of these keys — and a missing opinion is read as the safest one rather than
  # the loosest. Every trigger defaults to enabled and the warning threshold to its shipped value,
  # so an unconfigured project stops spending on a raised window exactly as a configured one
  # would, instead of silently running unguarded until an operator opts in.

  # resolve the guard block, defaulting every key toward protecting the subscription
  raw = daemon.get(DaemonKey.RATE_LIMIT_GUARD)
  block = raw if isinstance(raw, dict) else {}
  return {
    RateLimitGuardKey.ENABLED:            bool(block.get(RateLimitGuardKey.ENABLED, True)),
    RateLimitGuardKey.ON_ALLOWED_WARNING: bool(block.get(RateLimitGuardKey.ON_ALLOWED_WARNING, True)),
    RateLimitGuardKey.ON_REJECTED:        bool(block.get(RateLimitGuardKey.ON_REJECTED, True)),
    RateLimitGuardKey.ON_OVERAGE:         bool(block.get(RateLimitGuardKey.ON_OVERAGE, True)),
    RateLimitGuardKey.WARNING_UTILIZATION_THRESHOLD:
        float(block.get(RateLimitGuardKey.WARNING_UTILIZATION_THRESHOLD, WARNING_THRESHOLD_DEFAULT)),
  }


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

  found: list[dict] = []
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
    found.append(info)
  return found


def evaluate_trigger(info: dict, cfg: dict) -> str | None:
  """
  Decide whether a rate-limit payload trips the guard under the given configuration.

  Guarantees:
    - A trigger disabled in `cfg` is never reported as fired, regardless of the payload's contents.

  Args:
    info: One rate-limit payload as carried by a stream frame.
    cfg: The effective guard configuration, as returned by `resolve_config`.

  Returns:
    The trigger token that fired, or None when the payload is benign or its trigger is disabled.
  """

  # Contract:
  # A trigger disabled in the configuration MUST NEVER be reported as fired, regardless of the
  # payload's contents; only a trigger explicitly enabled in `cfg` can produce a non-None result.

  # waiver: external Claude Code stream-json field name, not an internal key
  status = info.get("status")

  # Domain(runtime.job-execution):
  # # Warning-trigger stop threshold
  # The provider marks a frame as an allowed warning long before the window is actually
  # exhausted, so treating every such frame as a stop signal would halt work far earlier than
  # necessary. The guard instead stops only once the measured utilization reaches a configured
  # share of the window, letting work continue through the early portion of a warning window and
  # stopping only as the window's true exhaustion approaches.

  # a warning stops the daemon only at a measured utilization at or above the
  # threshold — the provider marks frames `allowed_warning` long before exhaustion, and a
  # frame with no reading never stops (unknown is not at-threshold)
  if status == RateLimitTrigger.ALLOWED_WARNING and cfg.get(RateLimitGuardKey.ON_ALLOWED_WARNING, True):
    # waiver: external Claude Code stream-json field name, not an internal key
    utilization = info.get("utilization")
    threshold = float(cfg.get(RateLimitGuardKey.WARNING_UTILIZATION_THRESHOLD, WARNING_THRESHOLD_DEFAULT))
    if isinstance(utilization, (int, float)) and float(utilization) >= threshold:
      return RateLimitTrigger.ALLOWED_WARNING
    return None

  # a window already closed stops the daemon
  if status == RateLimitTrigger.REJECTED and cfg.get(RateLimitGuardKey.ON_REJECTED, True):
    return RateLimitTrigger.REJECTED

  # spend has crossed into paid overage — an absent field means unknown, never "no"
  # waiver: external Claude Code stream-json field name, not an internal key
  if info.get("isUsingOverage") is True and cfg.get(RateLimitGuardKey.ON_OVERAGE, True):
    return RateLimitTrigger.OVERAGE
  return None


def record(info: dict, trigger: str, *, writer: str) -> Path:
  """
  Persist one raised window to the host-local flag directory.

  A record whose window has already reopened by the time it lands is written anyway and reported
  on stderr; readers ignore it, so a clock skew degrades to no protection rather than to a
  permanent stop.

  A reset the payload names that cannot be read as a date (for example milliseconds sent as seconds)
  is reported on stderr and treated as absent, so the record carries the fallback expiry instead.

  Guarantees:
    - A written record stays visible to every reader running under the same account identity as
      the writer, until the window's reset time passes, regardless of which process or checkout
      wrote it.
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

  Returns:
    Path to the record file written.

  Raises:
    OSError: If the flag directory cannot be created or the record cannot be written.
  """

  # Contract:
  # A record written here MUST become visible to every reader running under the same account
  # identity as the writer, and remains visible until the window's reset time passes, regardless
  # of which process or checkout wrote it. A legacy record carrying no account field stays
  # visible to every reader on this host, whatever account it runs under.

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
  # case the raised flag still needs a lifetime, so it is bounded by the shortest window the
  # provider is known to enforce rather than left open-ended — a record that outlives its true
  # window merely blocks work a little longer than necessary, while a record with no expiry at
  # all, or one expiring at an unreadable time, would block it forever.

  now = time.time()

  # the identity is used twice below (record field + filename) and may cost a config read
  account = read_account_identity()

  # the reset the payload names for the window this trigger closed, as the provider sent it
  resets = _resets_at(info, trigger)

  # guard: a reset no date can hold (milliseconds sent as seconds, overflow, non-finite) is
  # repaired to absent, so every reader can still format the record it lands on
  if resets is not None and not is_date(resets):
    sys.stderr.write(
      f"{STDERR_PREFIX} ignoring reset {resets!r} for {_window_key(info)} — not representable as a date\n"
    )
    resets = None

  # a frame carrying no reset timestamp still bounds the record — by the shortest window
  effective = resets if resets is not None else now + FALLBACK_TTL_SEC
  entry = {
    RateLimitRecordKey.RESETS_AT:        effective,
    # waiver: external Claude Code stream-json field name, not an internal key
    RateLimitRecordKey.STATUS:           str(info.get("status") or ""),
    # waiver: external Claude Code stream-json field name, not an internal key
    RateLimitRecordKey.IS_USING_OVERAGE: info.get("isUsingOverage") is True,
    RateLimitRecordKey.TRIGGER:          trigger,
    RateLimitRecordKey.WRITER:           writer,
    RateLimitRecordKey.WRITTEN_AT:       now,
    RateLimitRecordKey.ACCOUNT:          account,
  }

  # a record born expired protects nothing — say so where the operator will see it
  if effective <= now:
    sys.stderr.write(
      f"{STDERR_PREFIX} record for {_window_key(info)} is already expired on write "
      f"(resets_at={effective}, now={now}) — clock skew?\n"
    )

  # one file per (window, account), in the directory every reader on this host watches —
  # two accounts raising the same window must never overwrite each other's records
  # waiver: filesystem suffix idiom, not a domain key
  target = flag_dir() / f"{_window_key(info)}--{account}.json"
  target.parent.mkdir(parents = True, exist_ok = True)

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
  return target


def read_live_records(*, repo: Path) -> list[dict]:
  """
  Read every record whose window has not yet reopened.

  Guarantees:
    - An unlocatable or unlistable flag directory, and an unreadable, malformed, or non-object record, or one whose
      reset time is present but not a number naming a calendar date, is recorded in the error ledger of `repo`,
      keyed per repository and cause, and treated as not raised; a record with no reset time is skipped silently.
    - A clean pass closes the incidents an earlier pass opened.
    - A read failure never reaches the caller as an exception.
    - A record whose window has already reopened is excluded, regardless of when it was written.
    - A record raised under a different account identity than the caller's own is excluded;
      a legacy record with no account field stays visible to every reader on this host.

  Args:
    repo: Repository root whose error ledger receives the failures the read meets and holds the incidents it closes.

  Returns:
    The unexpired records; empty when nothing is raised, the directory is absent, or every
    record on disk is expired or unreadable.
  """

  # Contract:
  # Every read path treats an unreadable, malformed, or non-object record, and a record whose
  # reset time is present but unusable (not a number, or not representable as a calendar date),
  # as NOT raised, and the read continues. An unlocatable or unlistable flag directory reads as
  # nothing raised. Every such failure is recorded in the error ledger of the `repo` the caller
  # passes, with incidents keyed per repository and cause, and a clean pass closes the incidents
  # an earlier pass opened. A record with no reset time is skipped silently. A read failure
  # NEVER propagates as an exception into the caller's flow.

  # Contract:
  # A record MUST stop being reported as raised once its window's reset time passes; expiry
  # alone releases every caller blocked on it, with no action required from any writer.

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

  # the reader's own identity decides which accounts' windows gate it
  return [ entry for _, entry in _scan_live_records(read_account_identity(), repo = repo) ]


def clear_live_records(account: str | None, *, repo: Path) -> list[str]:
  """
  Delete every live rate-limit flag record that gates the given account.

  A live record of the account and a live record carrying no account are both deleted. A record of another
  account, an expired record, and an unreadable or malformed record stay on disk.

  Guarantees:
    - A record owned by another account, an expired record, and an unreadable record are never deleted.
    - With `account` as None, only live records carrying no account are deleted.
    - A deletion that fails never raises; it is recorded in the error ledger of `repo`, keyed per repository and
      cause, and that record stays on disk. A clear that deletes everything it found closes the incident.

  Notes:
    - Removes record files from the flag directory.
    - A record whose deletion failed keeps gating its readers.

  Args:
    account: The account identity whose live records are deleted, or None to delete only the records carrying none.
    repo: Repository root whose error ledger receives the failures the clear meets and holds the incidents it closes.

  Returns:
    The sorted file names of the deleted records; empty when nothing was deleted or no flag directory exists.
  """

  # Contract:
  # A record owned by another account, an expired record, and an unreadable or malformed record are NEVER
  # deleted, so another daemon on the same host spending under another account keeps its flag. With no
  # account given, only live records carrying no account are deleted.

  # Contract:
  # A failed deletion NEVER raises into the caller; it is recorded in the error ledger of the `repo` the
  # caller passes, with the incident keyed per repository and cause, and that record stays on disk. A clear
  # that deletes everything it found closes the incident an earlier clear opened.

  cleared: list[str] = []
  undeletable: list[str] = []
  for path, _ in _scan_live_records(account, repo = repo):
    # a record that cannot be removed keeps gating its readers, so the failure is named, not hidden
    try:
      os.unlink(path)
    except OSError as e:
      undeletable.append(f"{path.name}: {e}")
      continue
    cleared.append(path.name)

  # a failed deletion reaches the ledger; a clear that deleted all it found closes the incident an earlier one opened
  if undeletable:
    _record_failure(repo, _CAUSE_RECORD_UNDELETABLE, f"cannot delete record(s): {'; '.join(undeletable)}")
  else:
    _settle(repo, ( _CAUSE_RECORD_UNDELETABLE, ))
  return cleared


def _scan_live_records(account: str | None, *, repo: Path) -> list[tuple[Path, dict]]:
  """
  Collect every record whose window has not yet reopened and that gates the given account.

  Args:
    account: The account identity of the reader, or None for a reader that only legacy records gate.
    repo: Repository root whose error ledger receives the failures the scan meets.

  Returns:
    The path and parsed record of each live record of the given account or carrying no account, in file-name
    order; empty when the directory is absent or unreadable.
  """

  # RuntimeError is what `Path.home()` raises when no home directory resolves and no
  # cache-home override is set; with no locatable directory nothing can be raised
  try:
    base = flag_dir()
  except RuntimeError as e:
    _record_failure(repo, _CAUSE_DIR_UNLOCATABLE, f"cannot locate the flag directory: {e}")
    return []

  # guard: no writer has ever raised the flag on this host — a clean scan
  if not base.is_dir():
    _settle(repo, _SCAN_CAUSES)
    return []
  now = time.time()

  # every record file is read and judged on its own; one bad file never stops the scan
  raised: list[tuple[Path, dict]] = []
  try:
    names = sorted(os.listdir(base))
  except OSError as e:
    _record_failure(repo, _CAUSE_DIR_UNLISTABLE, f"cannot list {base}: {e}")
    return []
  unreadable: list[str] = []
  for name in names:
    # guard: only record files belong to this contract
    # waiver: filesystem suffix idiom, not a domain key
    if not name.endswith(".json"):
      continue
    try:
      entry = json.loads((base / name).read_text(encoding = "utf-8"))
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

    # a window that has already reopened is no longer live
    if now >= float(resets):
      continue

    # another account's window says nothing about this reader's budget; a record
    # without the field predates the scoping and stays visible to everyone
    owner = entry.get(RateLimitRecordKey.ACCOUNT)
    if isinstance(owner, str) and owner and owner != account:
      continue
    raised.append(( base / name, entry ))

  # the records skipped as unusable reach the ledger; a scan that met no failure closes what earlier ones opened
  if unreadable:
    _record_failure(repo, _CAUSE_RECORD_UNREADABLE, f"ignoring unreadable record(s): {'; '.join(unreadable)}")
    _settle(repo, ( _CAUSE_DIR_UNLOCATABLE, _CAUSE_DIR_UNLISTABLE ))
  else:
    _settle(repo, _SCAN_CAUSES)
  return raised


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
  Report whether a rate-limit window of the caller's own account is currently closed on this host.

  Args:
    repo: Repository root whose error ledger receives the failures the read meets and holds the incidents it closes.

  Returns:
    True while at least one unexpired record exists that belongs to the caller's account or carries no account.
  """
  return bool(read_live_records(repo = repo))


def read_resets_at(*, repo: Path) -> float | None:
  """
  Report when the last currently-closed window reopens.

  Args:
    repo: Repository root whose error ledger receives the failures the read meets and holds the incidents it closes.

  Returns:
    The largest reset timestamp across unexpired records, or None when nothing is raised.
  """
  raised = read_live_records(repo = repo)

  # guard: nothing raised — there is no reopening to wait for
  if not raised:
    return None
  return max(float(e[RateLimitRecordKey.RESETS_AT]) for e in raised)


def _window_key(info: dict) -> str:
  """
  Derive the record filename stem naming the window a payload describes.

  Args:
    info: One rate-limit payload as carried by a stream frame.

  Returns:
    The window type when the payload names one safe to use as a filename, else the unknown stem.
  """
  # waiver: external Claude Code stream-json field name, not an internal key
  raw = info.get("rateLimitType")

  # guard: absent or non-string window type files under the shared unknown stem
  if not isinstance(raw, str) or not raw:
    return UNKNOWN_KEY

  # guard: a window type outside the safe alphabet would become an unsafe path segment
  if not set(raw) <= _SAFE_KEY_CHARS:
    return UNKNOWN_KEY
  return raw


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
