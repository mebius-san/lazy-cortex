"""
Stdlib-only Prometheus metrics for the lazycortex-core runtime daemon.

Every label value is meant to come from a closed, declared set, and keeping to that set is the caller's duty.
Values derived from raw user input, raw exception text, file paths, job ids, branch names, commit shas, or
hostnames do not belong in a label. The module itself rejects only values with characters outside the plain
set `[A-Za-z0-9._-]` (spaces, path separators, free-form text); a value built from allowed characters passes
whatever it names. The one exception is the `incident` label of
`lazycortex_runtime_critical_incident_opened_timestamp`: it carries an incident key, a job id among them, with
each character outside the plain set replaced by `.`. Its series count is bounded by the critical incidents open
at the moment, and a series goes away when its incident closes. The `daemon_name` label is intentionally a constant — operator identity (hostname) must
not leak into metric streams.

The module is inert until `init()` is called: the daemon invokes it only when
`daemon.metrics.enabled` is true, so importing this module is free
when metrics are disabled.

The text exposition format follows the OpenMetrics spec
(https://prometheus.io/docs/instrumenting/exposition_formats/) so the daemon does
not need to pull in the `prometheus-client` third-party dependency.
"""
from __future__ import annotations

import calendar
import hashlib
import json
import re
import subprocess
import threading
import time
from wsgiref.simple_server import WSGIRequestHandler, make_server

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  HaltReason, IncidentKey, IncidentKind, IncidentPhase, IncidentSeverity, IncidentState, JobLogOutcome, JobMarker,
  JobStatus, MetricLabel, MetricStateKey, RateLimitRecordKey, RuntimeFile,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from job_response import classify_response, is_job_bundle, read_response  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable, Iterable
  from pathlib import Path
  from wsgiref.simple_server import WSGIServer

  # waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
  from provider_usage import UsageRow  # pylint: disable=import-error


_LABEL_VALUE_RE = re.compile(r"^[A-Za-z0-9._-]+\Z")
# The label of an open-incident group naming the expert or routine the incidents came from
_SOURCE = "source"
# The labels of an open-incident group, in render order
_OPEN_INCIDENT_LABELS = ( "repo", "kind", "cause", _SOURCE, "state", "severity" )
# The labels of one open critical incident, in render order
_CRITICAL_INCIDENT_LABELS = ( "repo", "kind", "cause", _SOURCE, "incident" )
# A character an incident key or a provider name may hold and a label value may not
_LABEL_FOREIGN_RE = re.compile(r"[^A-Za-z0-9._-]")
# The character an incident key carries in a label in place of a foreign one
_LABEL_FILLER = "."
# The label value an open-incident group carries in place of a value outside the label charset
_UNLABELABLE = "unlabelable"
# The folded incident states that count as not yet closed
_UNCLOSED_STATES = frozenset({ IncidentState.OPEN, IncidentState.NEEDS_OPERATOR })
# The UTC timestamp format of an error-ledger event
_LEDGER_TS_FMT = "%Y-%m-%dT%H:%M:%SZ"
# The field of an incident row carrying its newest event's timestamp
_LEDGER_TS = "ts"
# The fields of an incident row naming when, why and in which expert or routine its current opening began
_LEDGER_OPENED_TS = "opened_ts"
_LEDGER_OPENED_CAUSE = "opened_cause"
_LEDGER_OPENED_SOURCE = "opened_source"
# Why a label value is refused; the stable tail of every rejection message.
LABEL_REJECT_REASON = "closed-vocabulary guard rejects values outside [A-Za-z0-9._-]"
# The leading character of a record name the daemon writes about itself rather than about a routine.
SERVICE_RECORD_PREFIX = "_"
# Rejection message for a label value outside the allowed set, filled with the label name and its value.
LABEL_REJECT_TEMPLATE = "label {label!r} got value {value!r} — " + LABEL_REJECT_REASON


def _validate_label_value(label: str, value: str) -> None:
  """
  Validate that a label value belongs to the closed character set.

  Args:
    label: Name of the label being validated, used in the error message.
    value: Candidate value to validate.

  Raises:
    ValueError: If `value` contains characters outside `[A-Za-z0-9._-]`.
  """

  # Domain(runtime.metrics):
  # # Closed-vocabulary metric label values
  # Every metric label value must be drawn from a fixed, declared vocabulary rather than raw
  # operator- or user-controlled text — a job id, a file path, a commit hash, a branch name, or
  # free-form exception text would each multiply the number of distinct label combinations a metrics
  # backend has to track, without bound. A hostname is kept out for the same reason and for a second
  # one besides: it would let the machine running a daemon leak into a stream meant to describe only
  # the software's behavior. Keeping to the fixed vocabulary is the duty of whoever supplies the
  # value; the gate itself only checks that a value uses a restricted set of plain characters, so
  # free-form text, spaces and path separators are caught, while a value built from allowed
  # characters passes whatever it names. A value outside that character set is rejected outright,
  # never sanitized, so a violation is caught at the call site instead of entering the metric
  # stream in a mangled form.
  # One label is the exception: the one that names a single open critical incident. It carries the
  # incident's key with every character outside the plain set replaced, not rejected, because an open
  # critical incident must always raise its alert. Its distinct values are still bounded, by the critical
  # incidents open at the moment, and a value goes away when its incident closes.

  # guard: closed-vocabulary check rejects anything outside the allowed character set
  if not _LABEL_VALUE_RE.match(value):
    raise ValueError(LABEL_REJECT_TEMPLATE.format(label = label, value = value))


def _format_labels(labels: dict[str, str]) -> str:
  """
  Render a label dict as the Prometheus exposition-format label block.

  Args:
    labels: Mapping of label names to label values.

  Returns:
    Empty string when `labels` is empty; otherwise a `{name="value",...}` block
    with keys sorted for deterministic output.
  """
  # guard: empty label set renders as no block at all
  if not labels:
    return ""

  # sort keys for deterministic output (tests + diff stability)
  pairs = []
  for key in sorted(labels):
    # waiver: Prometheus label-value escape sequence, not a domain constant
    val = str(labels[key]).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    pairs.append(f'{key}="{val}"')
  return "{" + ",".join(pairs) + "}"


def _format_value(value: float) -> str:
  """
  Render a numeric metric value for the Prometheus exposition format.

  Args:
    value: Numeric value to render.

  Returns:
    Integer form when the value is whole; `repr` form otherwise so non-integer
    floats round-trip without precision loss.
  """
  # integer-valued floats render as bare integers for cleaner output
  if value == int(value):
    return str(int(value))
  return repr(value)


class _Counter:
  """
  Monotonically increasing Prometheus counter with a fixed label schema.

  Attributes:
    name: Metric name as it appears in the exposition output.
    help: Human-readable description rendered as the `# HELP` line.
    labelnames: Tuple of label names accepted by this counter; every `inc` call
      must provide values for exactly these labels.
    values: Mapping from label-value tuples to the accumulated counter value.
  """


  def __init__(self, name: str, help_text: str, labelnames: tuple[str, ...]):
    """
    Initialize the counter with a fixed name, help string, and label schema.

    Args:
      name: Metric name as it appears in the exposition output.
      help_text: Human-readable description rendered as the `# HELP` line.
      labelnames: Tuple of label names accepted by this counter.
    """
    self.name = name
    self.help = help_text
    self.labelnames = labelnames
    self.values: dict[tuple[str, ...], float] = {}


  def inc(self, label_values: dict[str, str], amount: float = 1.0) -> None:
    """
    Increment the counter series identified by the given label values.

    Args:
      label_values: Mapping providing a value for every label declared in `labelnames`.
      amount: Quantity to add to the current series value.

    Raises:
      ValueError: If any label value fails the closed-vocabulary check.
      KeyError: If `label_values` is missing one of the declared label names.
    """
    for label in self.labelnames:
      _validate_label_value(label, label_values[label])
    key = tuple(label_values[name] for name in self.labelnames)
    self.values[key] = self.values.get(key, 0.0) + amount


  def clear(self) -> None:
    """
    Remove every recorded series, resetting the counter to its pre-observation state.

    A counter is monotonic against a stable source; when the source itself is rewritten
    (a pruned journal), the accumulated series describes events that are gone and must be
    rebuilt rather than continued.
    """
    self.values = {}


  def render(self) -> list[str]:
    """
    Render the counter as Prometheus exposition-format lines.

    Returns:
      A list of lines beginning with `# HELP` and `# TYPE` headers, followed by
      one line per label-value combination present in the counter.
    """
    out = [ f"# HELP {self.name} {self.help}", f"# TYPE {self.name} counter" ]
    for key, val in self.values.items():
      label_str = _format_labels(dict(zip(self.labelnames, key, strict=False)))
      out.append(f"{self.name}{label_str} {_format_value(val)}")
    return out


class _Gauge:
  """
  Prometheus gauge holding a settable numeric value per label combination.

  Attributes:
    name: Metric name as it appears in the exposition output.
    help: Human-readable description rendered as the `# HELP` line.
    labelnames: Tuple of label names accepted by this gauge; an empty tuple
      means the gauge has a single unlabelled series.
    empty_ok: Label names that may carry an empty value, which the exposition emits as `label=""`.
    values: Mapping from label-value tuples to the current gauge value.
  """


  def __init__(self, name: str, help_text: str, labelnames: tuple[str, ...] = (), *,
               empty_ok: tuple[str, ...] = ()):
    """
    Initialize the gauge with a fixed name, help string, and label schema.

    Args:
      name: Metric name as it appears in the exposition output.
      help_text: Human-readable description rendered as the `# HELP` line.
      labelnames: Tuple of label names accepted by this gauge; default is no labels.
      empty_ok: Label names that may carry an empty value, which the exposition emits as `label=""`;
        every other label value must still meet the label charset.
    """
    self.name = name
    self.help = help_text
    self.labelnames = labelnames
    self.empty_ok = empty_ok
    self.values: dict[tuple[str, ...], float] = {}


  def set(self, label_values: dict[str, str] | None, value: float) -> None:
    """
    Set the gauge series identified by the given label values to `value`.

    Args:
      label_values: Mapping providing a value for every label declared in `labelnames`,
        or None for an unlabelled gauge. A label named in `empty_ok` may be the empty string.
      value: New value to record for the series.

    Raises:
      ValueError: If any label value, other than an empty value on an `empty_ok` label, fails the
        closed-vocabulary check.
      KeyError: If `label_values` is missing one of the declared label names.
    """
    label_values = label_values or {}
    for label in self.labelnames:
      # an empty value is allowed only on a label declared for it; it is emitted as `label=""`, which Prometheus
      # reads as the absent label
      if label in self.empty_ok and label_values[label] == "":
        continue
      _validate_label_value(label, label_values[label])
    key = tuple(label_values[name] for name in self.labelnames)
    self.values[key] = float(value)


  def clear(self) -> None:
    """
    Remove every recorded series so subsequent renders emit only the headers.
    """
    self.values = {}


  def render(self) -> list[str]:
    """
    Render the gauge as Prometheus exposition-format lines.

    Returns:
      A list of lines beginning with `# HELP` and `# TYPE` headers, followed by
      one line per label-value combination present in the gauge.
    """
    out = [ f"# HELP {self.name} {self.help}", f"# TYPE {self.name} gauge" ]
    for key, val in self.values.items():
      label_str = _format_labels(dict(zip(self.labelnames, key, strict=False)))
      out.append(f"{self.name}{label_str} {_format_value(val)}")
    return out


_BUCKETS = (0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0)


def _bucket_label(bucket: float) -> str:
  """
  Render a histogram bucket boundary as the string used in the `le` label.

  Args:
    bucket: Bucket upper-bound value.

  Returns:
    Integer string when the boundary is whole; `repr` form otherwise.
  """
  # whole-number bucket boundaries render as bare integers
  if bucket == int(bucket):
    return str(int(bucket))
  return repr(bucket)


class _Histogram:
  """
  Prometheus histogram with a fixed bucket schedule and a fixed label schema.

  Attributes:
    name: Metric name as it appears in the exposition output.
    help: Human-readable description rendered as the `# HELP` line.
    labelnames: Tuple of label names accepted by this histogram.
    values: Mapping from label-value tuples to a `[bucket_counts, sum, count]`
      list. `bucket_counts` has one slot per entry in `_BUCKETS` plus a trailing
      `+Inf` slot that accumulates every observation.
  """


  def __init__(self, name: str, help_text: str, labelnames: tuple[str, ...]):
    """
    Initialize the histogram with a fixed name, help string, and label schema.

    Args:
      name: Metric name as it appears in the exposition output.
      help_text: Human-readable description rendered as the `# HELP` line.
      labelnames: Tuple of label names accepted by this histogram.
    """
    self.name = name
    self.help = help_text
    self.labelnames = labelnames

    # key = label tuple; value = [bucket_counts, sum, count]
    self.values: dict[tuple[str, ...], list] = {}


  def observe(self, label_values: dict[str, str], value: float) -> None:
    """
    Record one observation against the histogram series identified by `label_values`.

    Args:
      label_values: Mapping providing a value for every label declared in `labelnames`.
      value: Observed numeric value.

    Raises:
      ValueError: If any label value fails the closed-vocabulary check.
      KeyError: If `label_values` is missing one of the declared label names.
    """
    for label in self.labelnames:
      _validate_label_value(label, label_values[label])
    key = tuple(label_values[name] for name in self.labelnames)

    # guard: lazily initialize the per-key bucket state on first observation
    if key not in self.values:
      # trailing +1 slot is the +Inf bucket
      self.values[key] = [ [ 0 ] * (len(_BUCKETS) + 1), 0.0, 0 ]
    buckets, total_sum, total_count = self.values[key]
    for idx, bucket in enumerate(_BUCKETS):
      if value <= bucket:
        buckets[idx] += 1

    # +Inf bucket accumulates every observation regardless of magnitude
    buckets[-1] += 1
    self.values[key] = [ buckets, total_sum + value, total_count + 1 ]


  def render(self) -> list[str]:
    """
    Render the histogram as Prometheus exposition-format lines.

    Returns:
      A list of lines beginning with `# HELP` and `# TYPE` headers, followed by
      per-bucket, cumulative-sum, and observation-count lines for each label-value combination.
    """
    out = [ f"# HELP {self.name} {self.help}", f"# TYPE {self.name} histogram" ]
    for key, (buckets, total_sum, total_count) in self.values.items():
      base_labels = dict(zip(self.labelnames, key, strict=False))
      for idx, bucket in enumerate(_BUCKETS):
        lbls = { **base_labels, "le": _bucket_label(bucket) }
        out.append(f"{self.name}_bucket{_format_labels(lbls)} {buckets[idx]}")
      inf_lbls = { **base_labels, "le": "+Inf" }
      out.append(f"{self.name}_bucket{_format_labels(inf_lbls)} {buckets[-1]}")
      out.append(f"{self.name}_sum{_format_labels(base_labels)} {_format_value(total_sum)}")
      out.append(f"{self.name}_count{_format_labels(base_labels)} {total_count}")
    return out


# Module-level state — populated by init().
# waiver: module-level mutable state, one per process by design — the daemon's recorders and its exporter thread
# share one registry
_state: dict = {}


def is_enabled() -> bool:
  """
  Return whether the metrics module has been initialized.

  Returns:
    True after a successful `init` call; False otherwise.
  """
  return bool(_state.get(MetricStateKey.INITIALIZED))


def init(repo_label: str, version: str, daemon_name: str) -> None:
  """
  Initialize module state so subsequent `record_*` calls produce metrics.

  Must be called before any other module-level recording function. The
  `daemon_name` label is constant per repo; passing a hostname or other
  per-machine identifier here violates the closed-vocabulary contract.

  Args:
    repo_label: Per-repo identifier used as the value of the `repo` label.
    version: Version of the lazycortex-core plugin reported via `build_info`.
    daemon_name: Constant identifier of the running daemon (never the hostname).

  Raises:
    ValueError: If any argument fails the closed-vocabulary label check.
  """
  _validate_label_value(MetricLabel.REPO, repo_label)
  _validate_label_value(MetricLabel.VERSION, version)
  _validate_label_value(MetricLabel.DAEMON_NAME, daemon_name)

  # latch the label values every later record_* call stamps onto its samples
  _state[MetricStateKey.INITIALIZED] = True
  _state[MetricStateKey.REPO] = repo_label
  _state[MetricStateKey.VERSION] = version
  _state[MetricStateKey.DAEMON_NAME] = daemon_name
  _state[MetricStateKey.LOCK] = threading.Lock()

  # register every metric family up front so a scrape before the first tick still exposes them
  _state[MetricStateKey.TICKS] = _Counter(
    # waiver: external Prometheus metric name and HELP text, not internal keys
    "lazycortex_runtime_routine_ticks_total",
    # waiver: external Prometheus HELP text, not a domain constant
    "Routine ticks dispatched by the runtime daemon.",
    ("repo", "routine", "status"),
  )
  _state[MetricStateKey.RUNS] = _Counter(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_routine_runs_total",
    # waiver: external Prometheus HELP text, not a domain constant
    "Routine ticks that performed real work (dispatched at least one item, or a type that always works).",
    ("repo", "routine"),
  )
  _state[MetricStateKey.ERRORS] = _Counter(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_routine_errors_total",
    # waiver: external Prometheus HELP text, not a domain constant
    "Routine ticks that ended in error.",
    ("repo", "routine", "reason"),
  )
  _state[MetricStateKey.TOKENS] = _Counter(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_tokens_total",
    # waiver: external Prometheus HELP text, not a domain constant
    "Anthropic API tokens consumed by routine subprocesses.",
    ("repo", "routine", "expert", "model", "kind"),
  )
  _state[MetricStateKey.DURATION] = _Histogram(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_routine_tick_duration_seconds",
    # waiver: external Prometheus HELP text, not a domain constant
    "Routine tick duration in seconds.",
    ("repo", "routine"),
  )
  _state[MetricStateKey.LAST_TICK] = _Gauge(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_routine_last_tick_timestamp",
    # waiver: external Prometheus HELP text, not a domain constant
    "Unix timestamp of the most recent tick for this routine.",
    ("repo", "routine"),
  )
  _state[MetricStateKey.QUEUE_DEPTH] = _Gauge(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_queue_depth",
    # waiver: external Prometheus HELP text, not a domain constant
    "Expert queue depth by state — populated at scrape time from .experts/.jobs/.",
    ("repo", "expert", "state"),
  )
  _state[MetricStateKey.UP] = _Gauge(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_up",
    # waiver: external Prometheus HELP text, not a domain constant
    "1 if the daemon's metrics endpoint is up.",
    (),
  )
  _state[MetricStateKey.DAEMON_HALTED] = _Gauge(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_daemon_halted",
    # waiver: external Prometheus HELP text, not a domain constant
    "1 if the daemon has halted on a dirty working tree, 0 otherwise.",
    ("repo", "reason", "triggered_by"),
  )
  _state[MetricStateKey.DAEMON_PAUSED] = _Gauge(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_daemon_paused",
    # waiver: external Prometheus HELP text, not a domain constant
    "1 while the operator's local pause semaphore is present, 0 otherwise.",
    ("repo",),
  )
  _state[MetricStateKey.BUILD_INFO] = _Gauge(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_build_info",
    # waiver: external Prometheus HELP text, not a domain constant
    "Static metadata for the running daemon (constant value 1).",
    ("repo", "version", "daemon_name"),
  )
  _state[MetricStateKey.HALT_COUNT] = _Counter(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_daemon_halts_total",
    # waiver: external Prometheus HELP text, not a domain constant
    "Cumulative number of times the daemon has halted.",
    ("repo", "reason", "triggered_by"),
  )
  _state[MetricStateKey.DIRTY_TREE] = _Gauge(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_dirty_tree",
    # waiver: external Prometheus HELP text, not a domain constant
    "1 while the daemon skips routine dispatch because the working tree has uncommitted changes.",
    ("repo",),
  )
  _state[MetricStateKey.RATE_LIMIT_DEFERRED] = _Gauge(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_rate_limit_deferred",
    # waiver: external Prometheus HELP text, not a domain constant
    "1 while every waiting job's provider is stopped and the expert queue is deferred, 0 otherwise.",
    ("repo",),
  )
  _state[MetricStateKey.PROVIDER_SPENT] = _Gauge(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_provider_spent_percent",
    # waiver: external Prometheus HELP text, not a domain constant
    "Spent percent of each usage window of a provider; absent while it is unknown.",
    ("repo", "provider", "window"),
  )
  _state[MetricStateKey.PROVIDER_STOPPED] = _Gauge(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_provider_stopped",
    # waiver: external Prometheus HELP text, not a domain constant
    "1 while the provider's jobs wait for its window, its limit or an outage to pass, 0 otherwise.",
    ("repo", "provider"),
  )
  _state[MetricStateKey.EXPERT_JOBS] = _Counter(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_expert_jobs_total",
    # waiver: external Prometheus HELP text, not a domain constant
    "Expert job attempts by outcome, aggregated from the pump's job log.",
    ("repo", "expert", "outcome"),
  )
  _state[MetricStateKey.EXPERT_JOB_DURATION] = _Histogram(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_expert_job_duration_seconds",
    # waiver: external Prometheus HELP text, not a domain constant
    "Wall-clock duration of one expert job attempt in seconds.",
    ("repo", "expert"),
  )
  _state[MetricStateKey.INCIDENTS] = _Counter(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_incidents_total",
    # waiver: external Prometheus HELP text, not a domain constant
    "Incidents opened in the error ledger, by kind and cause.",
    ("repo", "kind", "cause"),
  )

  # the open-incident gauges are republished whole from the ledger fold on every refresh
  _state[MetricStateKey.OPEN_INCIDENTS] = _Gauge(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_open_incidents",
    # waiver: external Prometheus HELP text, not a domain constant
    "Error-ledger incidents not yet closed, per group of repo, kind, cause, source, state and severity.",
    _OPEN_INCIDENT_LABELS, empty_ok = ( _SOURCE, ),
  )
  _state[MetricStateKey.OPEN_INCIDENTS_LAST] = _Gauge(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_open_incidents_last_event_timestamp",
    # waiver: external Prometheus HELP text, not a domain constant
    "Unix timestamp of the newest event among the not-yet-closed incidents of each group.",
    _OPEN_INCIDENT_LABELS, empty_ok = ( _SOURCE, ),
  )
  _state[MetricStateKey.CRITICAL_INCIDENTS] = _Gauge(
    # waiver: external Prometheus metric name, not a domain constant
    "lazycortex_runtime_critical_incident_opened_timestamp",
    # waiver: external Prometheus HELP text, not a domain constant
    "Unix timestamp at which each not-yet-closed critical incident opened.",
    _CRITICAL_INCIDENT_LABELS, empty_ok = ( _SOURCE, ),
  )

  # the two constant series carry no per-tick data, so they are set once at init
  _state[MetricStateKey.UP].set(None, 1)
  _state[MetricStateKey.BUILD_INFO].set(
    { MetricLabel.REPO: repo_label, MetricLabel.VERSION: version, MetricLabel.DAEMON_NAME: daemon_name }, 1,
  )

  # token_offset is populated by aggregate_tokens_from_log on each scrape
  _state[MetricStateKey.TOKEN_OFFSET] = 0

  # jobs_offset is populated by aggregate_jobs_from_log on each scrape
  _state[MetricStateKey.JOBS_OFFSET] = 0

  # incidents_offset is populated by aggregate_incidents_from_ledger on each scrape
  _state[MetricStateKey.INCIDENTS_OFFSET] = 0

  # the open-incident gauges have been folded from no ledger yet
  _state[MetricStateKey.OPEN_INCIDENTS_STAMP] = None


def _resolve_status(exit_code: int, error: str | None) -> tuple[str, str | None]:
  """
  Map a routine subprocess outcome to a (status, reason) label pair.

  Args:
    exit_code: Exit code reported by the routine subprocess.
    error: Optional error tag reported by the runtime daemon. The daemon's broad
      `except` wraps the original message as `"resolve: ..."` or `"unexpected: ..."`;
      this function matches those prefixes.

  Returns:
    A `(status, reason)` tuple. `status` is one of `"ok"`, `"timeout"`, `"error"`,
    `"crash"`; `reason` is None when status is `"ok"` and a closed-set string otherwise.
  """

  # Domain(runtime.metrics):
  # # Routine tick outcome classification
  # Every completed routine tick is classified into exactly one of four outcomes: a clean run, a
  # timeout, an error, or a crash. Errors are further split into named reasons — an invalid registry
  # entry, an external directory that turned out broken, a git step that failed before or after the
  # routine ran, or the routine's own resolution step failing — so a dashboard can tell a
  # configuration problem apart from a transient one. Anything that fails to match a known reason
  # still counts as an error rather than disappearing from the metrics, under a generic catch-all
  # reason.

  # a clean exit is ok with no reason
  if exit_code == 0:
    return ("ok", None)
  # waiver: cross-module daemon error tag, not an internal key
  if error == "timeout":
    return ("timeout", "timeout")

  # a registry entry rejected by its own schema is its own axis, not a failed run
  if error is not None and error.startswith(HaltReason.ROUTINE_CONFIG_INVALID):
    return ("error", HaltReason.ROUTINE_CONFIG_INVALID)
  # waiver: cross-module daemon error-tag prefix, not an internal key
  if error is not None and error.startswith("external_dir_broken"):
    # waiver: cross-module daemon error tag, not an internal key
    return ("error", "external_dir_broken")
  # the daemon logs a failed sync step as "git_pre failed: <git's message>" / "git_post failed: <...>"
  # waiver: cross-module daemon error-tag prefix, not an internal key
  if error is not None and error.startswith("git_pre failed"):
    # waiver: closed-set metric reason, not an internal key
    return ("error", "git_pre_failed")
  # waiver: cross-module daemon error-tag prefix, not an internal key
  if error is not None and error.startswith("git_post failed"):
    # waiver: closed-set metric reason, not an internal key
    return ("error", "git_post_failed")
  if exit_code == -1 and error is not None:
    # the daemon's broad except wraps the original message as
    # "resolve: ..." or "unexpected: ..." — match the prefix
    # waiver: cross-module daemon error-tag prefix, not an internal key
    if error.startswith("resolve:"):
      return ("error", "resolve")
    # waiver: cross-module daemon error-tag prefix, not an internal key
    if error.startswith("unexpected:"):
      return ("crash", "unexpected")
  return ("error", "subprocess_error")


def record_tick(
    routine: str, exit_code: int, duration_sec: float, error: str | None,
    dispatched: int | None = None,
) -> None:
  """
  Record one completed routine tick across the relevant counters, histogram, and gauge.

  Notes:
    - A name starting with `SERVICE_RECORD_PREFIX` is a daemon service record, not a routine.
    - A clean service record (its exit code maps to status `ok`) records nothing at all.
    - A failed service record records ticks, runs, errors, and duration like a routine tick,
      but never the last-tick gauge.
    - Records for real routines are unaffected.

  Args:
    routine: Routine name, or a daemon service record name; must satisfy the closed-vocabulary
      label check.
    exit_code: Exit code reported by the routine subprocess.
    duration_sec: Wall-clock duration of the tick in seconds.
    error: Optional error tag from the runtime daemon, in the format described
      by `_resolve_status`.
    dispatched: Number of items the tick dispatched, when the routine type reports
      one. `0` marks the tick as idle; None (type reports no count) counts as a run.

  Raises:
    ValueError: If `routine` fails the closed-vocabulary label check.
  """
  # guard: metrics are off — recording is a no-op
  if not is_enabled():
    return
  _validate_label_value(MetricLabel.ROUTINE, routine)
  repo = _state[MetricStateKey.REPO]
  status, reason = _resolve_status(exit_code, error)

  # Domain(runtime.metrics):
  # # Daemon service records are not routine ticks
  # A name that starts with an underscore marks a record the daemon writes about itself — a pause,
  # a git sync step, a token refresh — never a routine. A clean service record leaves no routine
  # series at all. A failed one still counts as a tick with its error, so the error reasons and the
  # error rate keep reporting it. No service record ever sets the last-tick time, because nothing
  # schedules it and its silence means nothing.

  # a record about the daemon itself is told apart from a routine by its name alone
  service = routine.startswith(SERVICE_RECORD_PREFIX)

  # guard: a clean service record is no routine tick
  if service and reason is None:
    return

  # every series touched by one tick moves under a single lock hold
  with _state[MetricStateKey.LOCK]:
    _state[MetricStateKey.TICKS].inc(
      { MetricLabel.REPO: repo, MetricLabel.ROUTINE: routine, MetricLabel.STATUS: status })

    # Domain(runtime.metrics):
    # # Run versus idle-heartbeat ticks
    # A tick counts as a run only when it did real work. A routine type that reports how many items
    # it dispatched marks its own idle ticks with a dispatched count of zero, and those never count
    # as runs; a routine type that reports no count at all is assumed to have worked every time it
    # ran. This keeps the run-rate metric meaningful for routines that mostly find nothing to do,
    # instead of it tracking the same number as the raw tick count.

    # A tick is a "run" unless its routine type reported an explicit zero dispatch count —
    # scan/inbox/git ticks that matched nothing are the idle heartbeat, not real work.
    if dispatched is None or dispatched > 0:
      _state[MetricStateKey.RUNS].inc(
        { MetricLabel.REPO: repo, MetricLabel.ROUTINE: routine })
    if reason is not None:
      _state[MetricStateKey.ERRORS].inc(
        { MetricLabel.REPO: repo, MetricLabel.ROUTINE: routine, MetricLabel.REASON: reason })
    _state[MetricStateKey.DURATION].observe(
      { MetricLabel.REPO: repo, MetricLabel.ROUTINE: routine }, float(duration_sec))
    if not service:
      _state[MetricStateKey.LAST_TICK].set(
        { MetricLabel.REPO: repo, MetricLabel.ROUTINE: routine }, time.time())


def record_daemon_halt(reason: str, triggered_by: str) -> None:
  """
  Record that the daemon has halted, raising the gauge and incrementing the halt counter.

  Args:
    reason: Closed-set string identifying why the daemon halted.
    triggered_by: Closed-set string identifying the trigger of the halt.

  Raises:
    ValueError: If `reason` or `triggered_by` fails the closed-vocabulary label check.
  """
  # guard: metrics are off — recording is a no-op
  if not is_enabled():
    return
  repo = _state[MetricStateKey.REPO]
  with _state[MetricStateKey.LOCK]:
    labels = { MetricLabel.REPO: repo, MetricLabel.REASON: reason, "triggered_by": triggered_by }
    _state[MetricStateKey.DAEMON_HALTED].set(labels, 1)
    _state[MetricStateKey.HALT_COUNT].inc(labels)


def clear_daemon_halt() -> None:
  """
  Clear every recorded daemon-halted series so subsequent scrapes show no halt.

  The cumulative `halt_count` counter is left intact — only the live gauge is cleared.
  """
  # guard: metrics are off — recording is a no-op
  if not is_enabled():
    return
  with _state[MetricStateKey.LOCK]:
    _state[MetricStateKey.DAEMON_HALTED].clear()


def set_paused_gauge(paused: bool) -> None:
  """
  Reflect whether the operator's local pause semaphore is currently present.

  Safe to call on every daemon iteration: the gauge simply tracks the caller's latest
  semaphore check, so scrapes read 1 for exactly as long as the pause lasts and 0 after
  it lifts.

  Args:
    paused: Whether the pause semaphore exists right now.
  """
  # guard: metrics are off — recording is a no-op
  if not is_enabled():
    return
  repo = _state[MetricStateKey.REPO]
  with _state[MetricStateKey.LOCK]:
    _state[MetricStateKey.DAEMON_PAUSED].set({ MetricLabel.REPO: repo }, 1 if paused else 0)


def set_halt_gauge(reason: str | None, triggered_by: str | None) -> None:
  """
  Reconcile the daemon-halted gauge with the caller's view of the on-disk halt state.

  Unlike `record_daemon_halt`, this touches only the live gauge and never the cumulative
  `halt_count` counter, so it is safe to call on every daemon iteration without inflating
  the halt total. The gauge always reflects only the current halt state: a stale label set
  from an earlier halt never persists once the reason or trigger changes, and the gauge is
  left empty when the caller reports no active halt.

  Notes:
    - No-op when the metrics module has not been initialized.

  Args:
    reason: Closed-set halt-reason for the active halt, or None when no halt is in effect.
    triggered_by: Closed-set trigger for the active halt, or None when no halt is in effect.

  Raises:
    ValueError: If `reason` or `triggered_by` fails the closed-vocabulary label check.
  """
  # guard: metrics are off — recording is a no-op
  if not is_enabled():
    return
  with _state[MetricStateKey.LOCK]:
    _state[MetricStateKey.DAEMON_HALTED].clear()

    # guard: no active halt block — leave the gauge empty after clearing
    if reason is None or triggered_by is None:
      return
    repo = _state[MetricStateKey.REPO]
    labels = { MetricLabel.REPO: repo, MetricLabel.REASON: reason, "triggered_by": triggered_by }
    _state[MetricStateKey.DAEMON_HALTED].set(labels, 1)


def set_dirty_tree_gauge(dirty: bool) -> None:
  """
  Reflect whether the daemon is currently skipping routine dispatch over a dirty working tree.

  Safe to call on every daemon iteration: the gauge simply tracks the caller's latest
  pre-iteration tree check, so scrapes see 1 for exactly as long as the silent-skip
  condition holds and 0 once the tree settles.

  Notes:
    - No-op when the metrics module has not been initialized.

  Args:
    dirty: True when the pre-iteration working-tree check found uncommitted changes.
  """
  # guard: metrics are off — recording is a no-op
  if not is_enabled():
    return
  with _state[MetricStateKey.LOCK]:
    repo = _state[MetricStateKey.REPO]
    _state[MetricStateKey.DIRTY_TREE].set({ MetricLabel.REPO: repo }, 1 if dirty else 0)


def set_rate_limit_deferred_from_marker(repo_root: Path) -> None:
  """
  Reflect whether the expert pump is deferring the queue under the rate-limit guard.

  The gauge tells an operator that every queued job of this repository waits for its provider to let go. Such a wait
  records no halt, so the halt state does not show it.

  Guarantees:
    - The gauge reads 1 only while the marker exists and names a reopening time still in the future.
    - A missing, unreadable or malformed marker, or one whose window has already reopened, reads 0.

  Notes:
    - No-op when the metrics module has not been initialized.

  Args:
    repo_root: Absolute path to the repository root.
  """
  # guard: metrics are off — reading the marker is wasted work
  if not is_enabled():
    return

  # the pump keeps the marker only while it defers; its reopening time bounds a marker left behind
  deferred = False
  try:
    # waiver: stdlib encoding idiom
    marker = json.loads((repo_root / RuntimeFile.RATE_LIMIT_DEFERRED).read_text(encoding = "utf-8"))
    resets = float(marker[RateLimitRecordKey.RESETS_AT])
    deferred = resets > time.time()
  except (OSError, ValueError, TypeError, KeyError):
    pass

  # publish the flag for this repo
  with _state[MetricStateKey.LOCK]:
    repo = _state[MetricStateKey.REPO]
    _state[MetricStateKey.RATE_LIMIT_DEFERRED].set({ MetricLabel.REPO: repo }, 1 if deferred else 0)


def set_provider_usage(rows: Iterable[UsageRow]) -> None:
  """
  Publish the spent percent and the stopped state of every provider of this repository.

  A window or a provider missing from the rows leaves no sample behind.

  Notes:
    - No-op when the metrics module has not been initialized.
    - A provider name is published with every character a label cannot carry replaced by `_`.

  Args:
    rows: One row per provider, the whole set of them.
  """
  # guard: metrics are off
  if not is_enabled():
    return

  # both gauges are rebuilt whole, so a window that reset and a provider that is gone leave no stale sample
  with _state[MetricStateKey.LOCK]:
    repo = _state[MetricStateKey.REPO]
    spent, stopped = _state[MetricStateKey.PROVIDER_SPENT], _state[MetricStateKey.PROVIDER_STOPPED]
    spent.clear()
    stopped.clear()
    for row in rows:
      # an operator may name a provider with characters a label cannot carry
      labels = { MetricLabel.REPO: repo, MetricLabel.PROVIDER: _LABEL_FOREIGN_RE.sub("_", row.provider) }
      stopped.set(labels, 1 if row.stopped else 0)
      for window, percent in row.spent.items():
        spent.set({ **labels, MetricLabel.WINDOW: window }, percent)


# --- Render + HTTP -----------------------------------------------------------

CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"


def render() -> bytes:
  """
  Render every registered metric as a single Prometheus exposition document.

  Notes:
    - Reads every metric under the module lock that every writer holds, so a scrape never sees a half-rebuilt
      gauge; it blocks while a writer holds that lock.

  Returns:
    UTF-8 encoded exposition document, or an empty byte string when the module
    has not been initialized.
  """
  # guard: metrics are off — render an empty document
  if not is_enabled():
    return b""

  # the scrape runs on the server thread, so it reads the metrics under the lock every writer holds
  lines: list[str] = []
  with _state[MetricStateKey.LOCK]:
    for key in (
      MetricStateKey.UP, MetricStateKey.BUILD_INFO, MetricStateKey.TICKS, MetricStateKey.RUNS,
      MetricStateKey.ERRORS, MetricStateKey.TOKENS, MetricStateKey.DURATION, MetricStateKey.LAST_TICK,
      MetricStateKey.QUEUE_DEPTH, MetricStateKey.EXPERT_JOBS, MetricStateKey.EXPERT_JOB_DURATION,
      MetricStateKey.INCIDENTS, MetricStateKey.OPEN_INCIDENTS, MetricStateKey.OPEN_INCIDENTS_LAST,
      MetricStateKey.CRITICAL_INCIDENTS, MetricStateKey.DAEMON_HALTED, MetricStateKey.DAEMON_PAUSED,
      MetricStateKey.HALT_COUNT, MetricStateKey.DIRTY_TREE, MetricStateKey.RATE_LIMIT_DEFERRED,
      MetricStateKey.PROVIDER_SPENT, MetricStateKey.PROVIDER_STOPPED,
    ):
      metric = _state.get(key)

      # guard: metric not yet registered — skip silently
      if metric is None:
        continue
      lines.extend(metric.render())
  # waiver: stdlib encoding idiom
  return ("\n".join(lines) + "\n").encode("utf-8")


def _wsgi_app(environ: dict, start_response: Callable[..., object]) -> list[bytes]:
  """
  Serve the Prometheus exposition document for the `/metrics` and root endpoints.

  Args:
    environ: WSGI environ dict supplied by the server.
    start_response: WSGI start-response callable supplied by the server.

  Returns:
    A list containing one byte string — the exposition body for known paths or
    a short `404\\n` for everything else.
  """
  # guard: unknown path — return 404 without rendering metrics
  # waiver: external WSGI environ field name and route paths, not internal keys
  if environ.get("PATH_INFO", "/") not in ("/metrics", "/"):
    # waiver: external HTTP status line and content-type header, not domain constants
    start_response("404 Not Found", [ ("Content-Type", "text/plain; charset=utf-8") ])
    return [ b"404\n" ]
  body = render()
  # waiver: external HTTP status line, not a domain constant
  start_response("200 OK", [
    ("Content-Type", CONTENT_TYPE),
    ("Content-Length", str(len(body))),
  ])
  return [ body ]


class _QuietRequestHandler(WSGIRequestHandler):
  """
  Request handler for the exposition endpoint that keeps scrapes out of the process's stderr.

  Behaves identically to the stdlib handler in every respect except the per-request access line, which is
  dropped rather than written.

  Notes:
    - The endpoint is scraped on a fixed interval forever, and the supervisor captures the daemon's
      stderr to a file nobody rotates, so one access line per scrape is an unbounded write of
      information already carried by the exposition document itself.
    - Warnings and errors the stdlib raises through `log_error` are untouched and still surface.
  """

  # waiver: the parameter name is the stdlib handler's own signature, kept verbatim so the override
  # stays substitutable; renaming it to dodge the builtin shadowing would diverge from the base class
  def log_message(self, format: str, *args: object) -> None:  # pylint: disable=redefined-builtin
    """
    Discard one access-log line.

    Args:
      format: Printf-style template the stdlib handler would have written.
      args: Values the template interpolates.
    """


def expose(bind: str = "127.0.0.1", port: int = 9464) -> WSGIServer:
  """
  Start a background HTTP server that serves the Prometheus exposition document.

  Args:
    bind: Interface address to bind the server to.
    port: TCP port to listen on; pass 0 to let the OS choose a free port.

  Returns:
    The `WSGIServer` instance; callers may inspect `.server_port` (useful when
    `port=0`) and may store the reference to shut the server down later.

  Raises:
    RuntimeError: If called before `init()`.
  """
  # guard: refuse to expose metrics that have not been initialized
  if not is_enabled():
    raise RuntimeError("metrics.expose() called before metrics.init()")
  server = make_server(bind, port, _wsgi_app, handler_class = _QuietRequestHandler)
  # waiver: fixed background-thread name, not a domain constant
  thread = threading.Thread(target = server.serve_forever, name = "lazycortex-metrics", daemon = True)
  thread.start()
  _state[MetricStateKey.SERVER] = server
  _state[MetricStateKey.SERVER_THREAD] = thread
  return server


# --- Repo-label resolver ----------------------------------------------------

def resolve_repo_label(repo_root: Path, override: str | None) -> str:
  """
  Resolve a stable, low-cardinality `repo` label for the given checkout.

  Args:
    repo_root: Absolute path to the repository root.
    override: Explicit label provided by configuration; when non-empty, returned as-is.

  Returns:
    The override when supplied; otherwise the directory name verbatim (human-readable, casing
    preserved — this is the key operators tell daemons apart by on dashboards);
    otherwise, when the directory name falls outside the label charset, the first 12 hex
    chars of the SHA-1 of the `origin` remote URL.
  """

  # Domain(runtime.metrics):
  # # Repo label resolution for dashboards
  # The `repo` label is how an operator tells one daemon apart from another on a shared dashboard, so
  # it is chosen for readability first: the checkout's own directory name, casing preserved, whenever
  # that name is itself safe to use as a label value. A directory name outside the allowed label
  # characters falls back to a short hash of the repository's `origin` remote URL, which is stable
  # across renames of the same checkout but unreadable on its own — a deliberate trade against the
  # alternative of refusing to label the repo at all.

  # an explicit override wins
  if override:
    return override
  candidate = repo_root.name

  # the readable default is used only when it satisfies the closed label charset
  if _LABEL_VALUE_RE.match(candidate):
    return candidate
  try:
    rc = subprocess.run(
      ["git", "remote", "get-url", "origin"],
      cwd = str(repo_root), capture_output = True, text = True, check = False, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    )
    if rc.returncode == 0:
      url = rc.stdout.strip()
      if url:
        # waiver: stdlib encoding idiom
        return hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
  except FileNotFoundError:
    # git binary not present on PATH — fall through to the last-resort constant
    pass
  # waiver: last-resort label for a checkout with an unlabelable name and no origin remote
  return "unnamed"


# --- Queue-depth filesystem scan --------------------------------------------

def set_queue_depth_from_filesystem(repo_root: Path) -> None:
  """
  Populate the `queue_depth` gauge from the on-disk shape of the expert job dirs.

  Scans `<repo_root>/.experts/.jobs/<expert>/<job>/` and emits one gauge series
  per `(expert, state)` combination. The gauge is cleared before re-populating
  so jobs that have been removed disappear from the next scrape.

  Guarantees:
    - Every call replaces the `queue_depth` gauge's full contents with this scan's result; an
      `(expert, state)` pair with no matching job directory in this scan does not survive into
      the next scrape.

  Args:
    repo_root: Absolute path to the repository root.
  """
  # guard: metrics are off — scanning the filesystem is wasted work
  if not is_enabled():
    return

  # `constants.JOBS_BASE` is the source of truth: `.experts/.jobs`
  # waiver: filesystem path idiom, not domain constants
  base = repo_root / ".experts" / ".jobs"

  # guard: no jobs directory — clear the gauge and bail
  if not base.exists():
    with _state[MetricStateKey.LOCK]:
      _state[MetricStateKey.QUEUE_DEPTH].clear()
    return

  # the queue depth is recounted from the job dirs rather than tracked incrementally
  counts: dict[tuple[str, str], int] = {}
  for expert_dir in base.iterdir():
    # guard: skip non-directory entries beside expert dirs
    if not expert_dir.is_dir():
      continue
    expert = expert_dir.name

    # guard: skip names that would expand label cardinality outside the closed set
    if not _LABEL_VALUE_RE.match(expert):
      continue
    for job_dir in expert_dir.iterdir():
      # guard: only real bundles are queue entries — a harness sidecar dropped beside them is not
      if not is_job_bundle(job_dir):
        continue
      state = _classify_job_state(job_dir)
      counts[(expert, state)] = counts.get((expert, state), 0) + 1

  # Contract:
  # Every call replaces the queue_depth gauge's full contents with this scan's result; an
  # (expert, state) pair with no matching job directory in this scan does not survive into
  # the next scrape.

  # republish the gauge from scratch so (expert, state) pairs that vanished stop being exported
  repo = _state[MetricStateKey.REPO]
  with _state[MetricStateKey.LOCK]:
    _state[MetricStateKey.QUEUE_DEPTH].clear()
    for (expert, state), num in counts.items():
      _state[MetricStateKey.QUEUE_DEPTH].set(
        { MetricLabel.REPO: repo, "expert": expert, "state": state }, num,
      )


def _classify_job_state(job_dir: Path) -> str:
  """
  Classify an expert job directory into its lifecycle state label.

  The state is read from the job's on-disk markers and response, so the metric matches the runtime's own view of
  each job.

  Args:
    job_dir: Path to the job directory under `.experts/.jobs/<expert>/`.

  Returns:
    One of `cancelled`, `queued`, `active`, `dead`, `done`, `deferred`, or `failed`.
  """
  # cancellation is a terminal operator decision and outranks every other marker —
  # a cancelled bundle keeps its READY, so without this branch it reads as pending work the
  # pump will never take, and the queue depth reports a backlog that does not exist
  if (job_dir / JobMarker.CANCELLED).exists():
    return JobStatus.CANCELLED

  # DEAD outranks every other marker — a job the runtime abandoned is nothing else
  if (job_dir / JobMarker.DEAD).exists():
    return JobStatus.DEAD

  # a finished job is classified by its response rather than by the marker alone
  if (job_dir / JobMarker.DONE).exists():
    # only an explicit finished outcome counts as done; a missing, malformed, or
    # outcome-less response is a failure the dashboard must show, not hide, and
    # postponed work gets its own state so it cannot hide inside either bucket
    return classify_response(read_response(job_dir))

  # READY without DEAD or DONE is still in the queue — only a PID file makes it active
  if (job_dir / JobMarker.READY).exists():
    if (job_dir / JobMarker.PID).exists():
      return JobStatus.ACTIVE
    return JobStatus.QUEUED

  # fallback for partial / in-flight job dirs
  return JobStatus.QUEUED


# --- Token aggregation ------------------------------------------------------

# Tokens are recorded into <repo>/.logs/lazy-core/runtime/tokens.jsonl by
# the expert pump. This module reads from a checkpointed offset stored
# in `_state[MetricStateKey.TOKEN_OFFSET]`, which lives in this process only.

# Separator a provider-routed model name carries (`rt-openai/gpt-5.1`), and its label-safe stand-in.
_MODEL_PROVIDER_SEP = "/"
_MODEL_PROVIDER_SEP_LABEL = "_"


def _model_label_value(model: str) -> str:
  """
  Map a token-log model name onto the label character set.

  Args:
    model: Model name as the token log recorded it.

  Returns:
    `model` with every provider separator `/` replaced by `_`.
  """
  # a provider-routed model is a closed, declared name, not free text — normalise its separator so
  # the record is counted instead of being dropped by the label charset check
  return model.replace(_MODEL_PROVIDER_SEP, _MODEL_PROVIDER_SEP_LABEL)


def aggregate_tokens_from_log(repo_root: Path) -> None:
  """
  Fold new entries from the expert-pump token log into the `tokens` counter.

  Reads `<repo_root>/.logs/lazy-core/runtime/tokens.jsonl` starting from the
  byte offset recorded in module state and advances the offset to the end of
  the file. A `/` in the model name is normalised to `_` so provider-routed
  models are counted. Malformed lines and entries with label values still
  outside the closed set are skipped silently so a corrupt suffix does not
  poison the counter.

  Args:
    repo_root: Absolute path to the repository root.
  """
  # guard: metrics are off — skip the log read entirely
  if not is_enabled():
    return
  # waiver: filesystem path idiom (token-log location), not domain constants
  log_path = repo_root / ".logs" / "lazy-core" / "runtime" / "tokens.jsonl"

  # guard: no token log yet — nothing to aggregate
  if not log_path.exists():
    return
  offset = _state.get(MetricStateKey.TOKEN_OFFSET, 0)
  repo = _state[MetricStateKey.REPO]
  # waiver: stdlib file-mode idiom
  with log_path.open("rb") as f:
    f.seek(offset)
    for raw in f:
      try:
        # waiver: stdlib encoding idiom
        rec = json.loads(raw.decode("utf-8"))
      except (UnicodeDecodeError, json.JSONDecodeError):
        # malformed line — skip without poisoning the counter
        continue

      # guard: a line that is valid JSON but not an object carries no record
      if not isinstance(rec, dict):
        continue
      # waiver: external token-log JSON field name and default, not internal keys
      routine = rec.get("routine") or "expert-pump"
      # waiver: external token-log JSON field name and default, not internal keys
      model = _model_label_value(rec.get("model") or "unknown")

      # the log's `expert` field names the actual consumer; older lines predate the field
      # waiver: external token-log JSON field name and default, not internal keys
      expert = rec.get("expert") or "unknown"

      # guard: closed-vocabulary check rejects entries with unsafe label values
      if not _LABEL_VALUE_RE.match(routine) or not _LABEL_VALUE_RE.match(model) or not _LABEL_VALUE_RE.match(expert):
        continue
      for kind, key in (
        ("input", "input_tokens"),
        ("output", "output_tokens"),
        ("cache_read", "cache_read"),
        ("cache_write", "cache_write"),
      ):
        num = rec.get(key) or 0
        if num:
          # the scrape reads the counter on the server thread, so the write takes the metrics lock
          with _state[MetricStateKey.LOCK]:
            _state[MetricStateKey.TOKENS].inc(
              {
                MetricLabel.REPO: repo, MetricLabel.ROUTINE: routine, MetricLabel.EXPERT: expert,
                MetricLabel.MODEL: model, MetricLabel.KIND: kind,
              },
              amount = float(num),
            )
    offset = f.tell()
  _state[MetricStateKey.TOKEN_OFFSET] = offset


# --- Job aggregation ----------------------------------------------------------

# Job attempts are recorded into <repo>/.logs/lazy-core/runtime/jobs.jsonl by
# the expert pump. This module reads from a checkpointed offset stored in
# `_state[MetricStateKey.JOBS_OFFSET]` (process-local, same lifecycle as the
# token-log offset above).

# Decision: `cancelled` is left out, not counted under a label of its own — a cancelled job is neither a success nor
# a failure, and every ratio a dashboard builds over all outcomes would count it as a missed success; the
# queue-depth gauge already shows cancelled jobs

# The outcomes that count as a job attempt
_JOB_LOG_OUTCOMES = frozenset({
  JobLogOutcome.DONE, JobLogOutcome.FAILED, JobLogOutcome.DEFERRED, JobLogOutcome.DEAD,
  JobLogOutcome.ERROR,
})


def aggregate_jobs_from_log(repo_root: Path) -> None:
  """
  Fold new entries from the expert-pump job log into the per-expert job metrics.

  Consumes only entries appended since the previous call, so repeated scrapes never
  double-count a record. Each record increments the expert-jobs counter by outcome;
  records carrying a duration also feed the job-duration histogram.

  Notes:
    - Malformed lines, unknown outcomes, and entries with label values outside the closed
      set are skipped silently, so a corrupt log suffix never poisons the counters.
    - A cancelled job is no attempt: its record moves neither metric.

  Args:
    repo_root: Absolute path to the repository root.
  """
  # guard: metrics are off — skip the log read entirely
  if not is_enabled():
    return
  # waiver: filesystem path idiom (job-log location), not domain constants
  log_path = repo_root / ".logs" / "lazy-core" / "runtime" / "jobs.jsonl"

  # guard: no job log yet — nothing to aggregate
  if not log_path.exists():
    return
  offset = _state.get(MetricStateKey.JOBS_OFFSET, 0)
  repo = _state[MetricStateKey.REPO]
  # waiver: stdlib file-mode idiom
  with log_path.open("rb") as f:
    f.seek(offset)
    for raw in f:
      try:
        # waiver: stdlib encoding idiom
        rec = json.loads(raw.decode("utf-8"))
      except (UnicodeDecodeError, json.JSONDecodeError):
        # malformed line — skip without poisoning the counters
        continue

      # guard: a line that is valid JSON but not an object carries no record
      if not isinstance(rec, dict):
        continue
      # waiver: external job-log JSON field names, not internal keys
      expert = rec.get("expert") or ""
      # waiver: external job-log JSON field names, not internal keys
      outcome = rec.get("outcome") or ""

      # guard: closed-vocabulary checks reject entries with unsafe or unknown label values
      if outcome not in _JOB_LOG_OUTCOMES or not _LABEL_VALUE_RE.match(expert):
        continue
      # waiver: external job-log JSON field name, not an internal key
      duration = rec.get("duration_sec")

      # the scrape reads both metrics on the server thread, so the writes take the metrics lock
      with _state[MetricStateKey.LOCK]:
        _state[MetricStateKey.EXPERT_JOBS].inc(
          { MetricLabel.REPO: repo, MetricLabel.EXPERT: expert, MetricLabel.OUTCOME: outcome },
        )
        if isinstance(duration, (int, float)):
          _state[MetricStateKey.EXPERT_JOB_DURATION].observe(
            { MetricLabel.REPO: repo, MetricLabel.EXPERT: expert }, float(duration),
          )
    offset = f.tell()
  _state[MetricStateKey.JOBS_OFFSET] = offset


# --- Incident aggregation -----------------------------------------------------

# Incidents are appended to <repo>/.runtime/errors.jsonl by the error ledger. Only the
# event that opens an incident is counted: the later triage / resolution events describe
# the same incident and would inflate the rate a dashboard alerts on.

# derived from the vocabulary class rather than re-listed, so a kind added there reaches
# the counter instead of being silently dropped by a stale copy
_INCIDENT_KINDS = frozenset(
  value for name, value in vars(IncidentKind).items()
  if not name.startswith("_") and isinstance(value, str)
)


def aggregate_incidents_from_ledger(repo_root: Path) -> None:
  """
  Fold newly opened error-ledger incidents into the incident counter.

  Consumes only journal entries appended since the previous call, so repeated scrapes
  never double-count an incident. Without this the ledger is visible to `error-list` and
  to an operator reading the journal, but invisible to a dashboard, which is where an
  autonomous runtime's failures have to surface.

  Notes:
    - Retention rewrites the journal in place, dropping aged events. A journal shorter
      than the previous read position is therefore a rewrite, not a truncation error: the
      counter is rebuilt from the surviving events rather than resumed from a position
      that no longer exists. The series steps down at that point, which every rate and
      increase query already handles as a counter reset.
    - Malformed lines, non-opening phases, unknown kinds, and entries whose cause falls
      outside the closed label character set are skipped silently, so neither a corrupt
      journal suffix nor a caller-invented cause poisons the counter or its cardinality.

  Args:
    repo_root: Absolute path to the repository root.
  """
  # guard: metrics are off — skip the journal read entirely
  if not is_enabled():
    return

  # the ledger owns the journal path; a repo that never failed has no file at all
  journal = repo_root / error_ledger.JOURNAL_REL

  # guard: no journal yet — nothing has failed in this repo
  if not journal.exists():
    return

  # resume where the previous scrape stopped so nothing is counted twice
  offset = _state.get(MetricStateKey.INCIDENTS_OFFSET, 0)
  repo = _state[MetricStateKey.REPO]

  # a journal that shrank was rewritten by retention — the stored position points into a
  # file that no longer exists, so rebuild the series from what survived the prune
  if journal.stat().st_size < offset:
    with _state[MetricStateKey.LOCK]:
      _state[MetricStateKey.INCIDENTS].clear()
    offset = 0

  # read the journal as bytes so the offset checkpoint survives multi-byte causes
  # waiver: stdlib file-mode idiom
  with journal.open("rb") as f:
    f.seek(offset)
    for raw in f:
      try:
        # waiver: stdlib encoding idiom
        rec = json.loads(raw.decode("utf-8"))
      except (UnicodeDecodeError, json.JSONDecodeError):
        # malformed line — skip without poisoning the counter
        continue

      # guard: a line that is valid JSON but not an object carries no record
      if not isinstance(rec, dict):
        continue

      # Domain(runtime.incidents):
      # # Incident counting counts only the opening event
      # An incident is counted once, at the moment it opens. The same incident produces further
      # journal events as it is triaged and eventually resolved, but those describe an incident a
      # dashboard has already seen — counting them again would inflate the rate an alert fires on
      # for the one incident that happens to get worked on more than once.

      # only the opening event counts as one incident
      if rec.get(IncidentKey.PHASE) != IncidentPhase.OPENED:
        continue
      kind = rec.get(IncidentKey.KIND) or ""
      cause = rec.get(IncidentKey.CAUSE) or ""

      # guard: closed-vocabulary checks reject unknown kinds and unsafe cause values
      if kind not in _INCIDENT_KINDS or not _LABEL_VALUE_RE.match(cause):
        continue
      # the scrape reads the counter on the server thread, so the write takes the metrics lock
      with _state[MetricStateKey.LOCK]:
        _state[MetricStateKey.INCIDENTS].inc(
          { MetricLabel.REPO: repo, MetricLabel.KIND: kind, MetricLabel.CAUSE: cause },
        )
    offset = f.tell()

  # checkpoint the read so the next scrape starts past everything counted here
  _state[MetricStateKey.INCIDENTS_OFFSET] = offset


# waiver: an incident row's field is untyped JSON, any value or None; Any is banned, object is the honest type
def _to_incident_label(value: object) -> str:
  """
  Turn one field of an incident into an incident gauge's label value.

  Args:
    value: The field as the ledger fold gives it.

  Returns:
    The value itself when it meets the label charset, the empty string for a missing field, and
    `unlabelable` otherwise.
  """
  # guard: a missing field is an empty label
  if not value:
    return ""
  text = str(value)
  return text if _LABEL_VALUE_RE.match(text) else _UNLABELABLE


# waiver: an incident row's field is untyped JSON, any value or None; Any is banned, object is the honest type
def _parse_ledger_ts(stamp: object) -> float:
  """
  Read an error-ledger event timestamp as Unix seconds.

  Args:
    stamp: The event's `ts` field.

  Returns:
    The Unix seconds, or 0 when the field is missing or malformed.
  """
  try:
    return float(calendar.timegm(time.strptime(str(stamp), _LEDGER_TS_FMT)))
  except ValueError:
    return 0.0


def _query_ledger_stamp(repo_root: Path) -> tuple[tuple[int, int, int] | None, ...]:
  """
  Read the file identity of the error ledger: its journal and its snapshot.

  Args:
    repo_root: Absolute path to the repository root.

  Returns:
    For the journal and the snapshot in turn, their size, modification time and status-change time in
    nanoseconds, or `None` for a file that cannot be read.
  """
  # each file's size and times; a missing or unreadable file reads as absent
  stamps: list[tuple[int, int, int] | None] = []
  for rel in ( error_ledger.JOURNAL_REL, error_ledger.SNAPSHOT_REL ):
    try:
      info = (repo_root / rel).stat()
    except OSError:
      stamps.append(None)
      continue
    stamps.append(( info.st_size, info.st_mtime_ns, info.st_ctime_ns ))
  return tuple(stamps)


def refresh_open_incidents_from_ledger(repo_root: Path) -> None:
  """
  Republish the incident gauges from the error ledger as it stands now.

  Publishes one series per group of not-yet-closed incidents that share repo, kind, cause, source, state and
  severity, so a dashboard can show the open incidents as a table. `lazycortex_runtime_open_incidents` holds the
  number of incidents in the group; `lazycortex_runtime_open_incidents_last_event_timestamp` holds the Unix time
  of the group's newest event. `lazycortex_runtime_critical_incident_opened_timestamp` holds one series per
  not-yet-closed incident of severity `crit`, valued with the Unix time its current opening began, so each such
  incident can be alerted on by itself. Incidents are folded the way `error-list` folds them.

  Guarantees:
    - Every call replaces the full contents of all three incident gauges with the current ledger's result; a
      group whose incidents have all closed does not survive into the next scrape and is never left at 0, so the
      total and the table of open incidents never count closed incidents.
    - `lazycortex_runtime_critical_incident_opened_timestamp` carries exactly one series per not-yet-closed
      incident of severity `crit`, its `source` label taken from the event the current opening began with. A
      later event of the same kind, a triage or a repeat naming another expert included, never changes the
      series' labels or value, and the series is gone once the incident closes.
    - A ledger that cannot be read never raises into the caller; all three incident gauges are left empty.

  Notes:
    - Only incidents in the `open` and `needs_operator` states count.
    - The source of an incident is its expert, else its routine, else empty. The group gauges take it from the
      incident's newest event; the critical gauge takes it from the event the current opening began with.
    - A field value outside the label charset is published as `unlabelable`. The `incident` label is the
      exception: each of its characters outside the charset is published as `.`.
    - Reads the error ledger from disk; does nothing when metrics are off.
    - Returns at once, leaving the published series as they were, while the ledger is unchanged since the
      previous fold.

  Args:
    repo_root: Absolute path to the repository root.
  """

  # Domain(runtime.incidents):
  # # Open incidents are grouped, one row per group
  # The operator's table of open incidents shows groups, never single incidents. Incidents fall into one group
  # when they share the repository, the class, the cause, the source, the state and the severity. The source is
  # the expert of a job and the routine of a routine, and it is empty for a daemon halt, which belongs to
  # neither. Only incidents not yet closed are shown: those still open and those waiting for the operator, and
  # the two states never share a group. Severity splits groups too, so an incident of another level never hides
  # inside a group of a milder one, and the table shows the level of each row by colouring its severity cell
  # alone. Each group reports how many incidents it holds and when its newest event happened, so the table can
  # say how long ago that was. The keys and the details of single incidents stay out of the table; they remain
  # with the terminal listing. An incident whose text falls outside the characters a label may carry is not
  # dropped, as it is when incidents are counted at opening: it is grouped under a placeholder value, because an
  # open incident must never vanish from the table for the shape of its text.

  # guard: metrics are off — skip the ledger read entirely
  if not is_enabled():
    return

  # Contract:
  # A ledger that cannot be read never raises into the caller; all three incident gauges are left empty.

  # opt: assumes the fold changes only when the ledger journal or its snapshot file changes; the identity covers
  # size, modification and status-change time of both, so any write, rewrite or permission change refolds
  stamp = _query_ledger_stamp(repo_root)

  # a ledger as it was at the previous fold leaves the published groups as they are
  if stamp == _state.get(MetricStateKey.OPEN_INCIDENTS_STAMP):
    return

  # the ledger changed: remember the files this fold reads
  _state[MetricStateKey.OPEN_INCIDENTS_STAMP] = stamp

  # the same fold `error-list` reads; an unreadable ledger publishes no group at all
  # limit: a changed ledger is refolded whole, which retention keeps to a few thousand events; keep a running
  # fold over the appended lines if the journal grows past that
  try:
    rows = error_ledger.read_incidents(repo_root)
  except (OSError, ValueError):
    rows = []

  # one group per repo, kind, cause, source, state and severity: its incident count and its newest event
  counts: dict[tuple[str, str, str, str, str, str], int] = {}
  newest: dict[tuple[str, str, str, str, str, str], float] = {}

  # every critical incident on its own: when it opened
  opened: dict[tuple[str, str, str, str, str], float] = {}
  for row in rows:
    # only incidents not yet closed are on the operator's table
    if row.get(IncidentKey.STATE) not in _UNCLOSED_STATES:
      continue
    key = ( _state[MetricStateKey.REPO], _to_incident_label(row.get(IncidentKey.KIND)),
            _to_incident_label(row.get(IncidentKey.CAUSE)),
            _to_incident_label(row.get(IncidentKey.EXPERT) or row.get(IncidentKey.ROUTINE)),
            str(row.get(IncidentKey.STATE)), _to_incident_label(row.get(IncidentKey.SEVERITY)) )
    counts[key] = counts.get(key, 0) + 1
    newest[key] = max(newest.get(key, 0.0), _parse_ledger_ts(row.get(_LEDGER_TS)))

    # Domain(runtime.incidents):
    # # Every critical incident is also reported on its own
    # Every incident of the highest level, `crit`, that is not yet closed is reported one by one, besides being
    # counted in its group. Each report carries the time, the cause and the source, an expert or a routine, that
    # the incident opened with, so the operator gets one alert per incident, and that alert closes when the
    # incident closes. A later event of the same class, a triage among them, changes none of the three, even when
    # it names another cause or source, so the same incident never looks like a new one.

    # a critical incident keeps the cause and the source it opened with, so no later event makes it another series
    if row.get(IncidentKey.SEVERITY) == IncidentSeverity.CRIT:
      repo, kind, *_ = key
      opened[( repo, kind, _to_incident_label(row.get(_LEDGER_OPENED_CAUSE)),
               _to_incident_label(row.get(_LEDGER_OPENED_SOURCE)),
               _LABEL_FOREIGN_RE.sub(_LABEL_FILLER, str(row.get(IncidentKey.INCIDENT))) )] = \
        _parse_ledger_ts(row.get(_LEDGER_OPENED_TS))

  # Contract:
  # Every call replaces the full contents of all three incident gauges with the current ledger's result; a group
  # whose incidents have all closed does not survive into the next scrape and is never left at 0, so the total
  # and the table of open incidents never count closed incidents.

  # Contract:
  # `lazycortex_runtime_critical_incident_opened_timestamp` MUST carry exactly one series per not-yet-closed
  # incident of severity `crit`, its `source` label taken from the event the current opening began with. A later
  # event of the same kind, a triage or a repeat naming another expert included, NEVER changes the series' labels
  # or value, and the series is gone once the incident closes.

  # republish every gauge from scratch so a group whose incidents all closed stops being exported
  with _state[MetricStateKey.LOCK]:
    _state[MetricStateKey.OPEN_INCIDENTS].clear()
    _state[MetricStateKey.OPEN_INCIDENTS_LAST].clear()
    _state[MetricStateKey.CRITICAL_INCIDENTS].clear()
    for group, num in counts.items():
      labels = dict(zip(_OPEN_INCIDENT_LABELS, group, strict = True))
      _state[MetricStateKey.OPEN_INCIDENTS].set(labels, num)
      _state[MetricStateKey.OPEN_INCIDENTS_LAST].set(labels, newest[group])
    for single, since in opened.items():
      labels = dict(zip(_CRITICAL_INCIDENT_LABELS, single, strict = True))
      _state[MetricStateKey.CRITICAL_INCIDENTS].set(labels, since)
