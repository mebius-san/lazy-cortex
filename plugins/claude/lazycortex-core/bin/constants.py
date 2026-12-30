"""
Centralized string-literal constants for the lazycortex-core runtime.

The daemon, pump, routine taxonomy, recovery primitives, and the lifecycle
hooks all read and write a fixed vocabulary of dict keys, marker filenames,
and settings-section names. Defining each one here once means a mistyped key
surfaces as an `AttributeError` at import time rather than as silent state
corruption in the running loop.
"""
from __future__ import annotations

from enum import StrEnum

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The canonical email domain for every automatic git identity (experts, routines, deterministic
# CLI bots). RFC 2606 reserves `.invalid`, so the address is undeliverable by construction, and
# consumers that classify commits by the `@bot.` substring recognise it as-is.
BOT_EMAIL_DOMAIN = "@bot.invalid"

# The repository-relative root of the expert job queue: one folder per expert, one bundle per job.
JOBS_BASE = ".experts/.jobs"
# The whole of a window or a budget, in percent
FULL_PERCENT = 100

# The registry name of the routine that spawns one queued expert job per tick.
PUMP_ROUTINE = "lazy-expert.pump"

# Default per-routine subprocess timeout; overridable per-routine via routines[<name>].timeout_sec
DEFAULT_TIMEOUT_SEC = 300

# The environment variable a routine's subprocess receives its declared protocols in.
ROUTINE_PROTOCOLS_ENV = "LAZYCORTEX_ROUTINE_PROTOCOLS"
# Separator inside `ROUTINE_PROTOCOLS_ENV`. Cannot be `:` because protocol IDs are
# `<plugin-name>:<artifact-name>` and already contain colons; no protocol ID carries a semicolon.
ROUTINE_PROTOCOLS_SEP = ";"


# ----------------------------------------------------------------------------------------
class StateKey:
  """
  Top-level keys in the daemon's persisted `state.json`.

  Attributes:
    DAEMON_HALTED: The optional halt-reason block written when the daemon stops.
    DAEMON_PAUSED: The daemon-paused flag key; the pause itself is the `.runtime/daemon.pause` semaphore file.
    GIT_WATCH: The per-`git`-watch baseline-SHA tracking sub-map.
    LAST_RUN: The per-routine last-successful-run timestamp sub-map.
    LAST_SEEN_SHA: The per-watch baseline SHA stored inside a `git_watch` entry.
    FIRST_SEEN_SHA: The commit a watch started from without reading anything before it, stored inside a `git_watch`
      entry; absent from an entry whose place was taken over from another routine.
    FAILED_ITEMS: The per-watch list of items whose `command`-shape worker exited non-zero,
      stored inside a `git_watch` entry; retried before fresh items on the next tick.
    LAST_CLEANUP_AT: The wall-clock timestamp of the last housekeeping pass.
    FORBIDDEN_COMMITS: The list of found forbidden commits, one record per job, kept until the operator resumes.
    RATE_LIMIT_RELEASED_AT: When the operator last released the queue; earlier rate-limit records no longer hold it.
    PROVIDER_HOLDS: The per-provider stops after a refusal or an outage, each with the time it lets go.
  """

  # The optional halt-reason block written when the daemon stops.
  DAEMON_HALTED = "daemon_halted"
  # The daemon-paused flag key; the pause itself is the `.runtime/daemon.pause` semaphore file.
  DAEMON_PAUSED = "daemon_paused"
  # The per-`git`-watch baseline-SHA tracking sub-map.
  GIT_WATCH = "git_watch"
  # The per-routine last-successful-run timestamp sub-map.
  LAST_RUN = "last_run"
  # The per-watch baseline SHA stored inside a `git_watch` entry.
  LAST_SEEN_SHA = "last_seen_sha"
  # The commit a watch started from without reading anything before it, stored inside a `git_watch` entry; absent
  # from an entry whose place was taken over from another routine.
  FIRST_SEEN_SHA = "first_seen_sha"
  # The per-watch list of items whose `command`-shape worker exited non-zero, stored inside a `git_watch` entry;
  # retried before fresh items on the next tick.
  FAILED_ITEMS = "failed_items"
  # The wall-clock timestamp of the last housekeeping pass.
  LAST_CLEANUP_AT = "last_cleanup_at"
  # The list of found forbidden commits, one record per job, kept until the operator resumes.
  FORBIDDEN_COMMITS = "forbidden_commits"
  # When the operator last released the queue; earlier rate-limit records no longer hold it.
  RATE_LIMIT_RELEASED_AT = "rate_limit_released_at"
  # The per-provider stops after a refusal or an outage, each with the time it lets go.
  PROVIDER_HOLDS = "provider_holds"


# ----------------------------------------------------------------------------------------
class JobMarker:
  """
  Marker filenames that encode a job bundle's lifecycle state on disk.

  Attributes:
    READY: Atomic activation marker — the bundle is complete and may be spawned.
    DONE: Producer-side terminal marker — the pump finished processing the job.
    DEAD: Marker for a job whose claimant process died before producing output.

    DEAD_CANDIDATE:
      Timestamped marker recording that a claimed job's claimant process appears dead.
      The dead-scan promotes it to `DEAD` only once it outlives a grace window with
      still no `response.json`.

    CONSUMED: Consumer-side marker — whoever read the response is finished with it.
    CANCELLED: Operator-side terminal marker — the job was cancelled; the bundle stays for forensics.
    PID: Holds the OS process id of the pump worker that claimed the job.
  """

  # Atomic activation marker — the bundle is complete and may be spawned.
  READY = "READY"
  # Producer-side terminal marker — the pump finished processing the job.
  DONE = "DONE"
  # Marker for a job whose claimant process died before producing output.
  DEAD = "DEAD"
  # Timestamped marker recording that a claimed job's claimant process appears dead. The dead-scan promotes it to
  # `DEAD` only once it outlives a grace window with still no `response.json`.
  DEAD_CANDIDATE = "DEAD_CANDIDATE"
  # Consumer-side marker — whoever read the response is finished with it.
  CONSUMED = "CONSUMED"
  # Operator-side terminal marker — the job was cancelled; the bundle stays for forensics.
  CANCELLED = "CANCELLED"
  # Holds the OS process id of the pump worker that claimed the job.
  PID = "PID"


# ----------------------------------------------------------------------------------------
class JobFile:
  """
  Data filenames inside a job bundle directory.

  Attributes:
    REQUEST: The JSON request payload the expert reads.
    RESPONSE: The JSON outcome the expert writes.
    CONFIG: The per-job config snapshot the pump reads at spawn time.
    BASE_MERGE: The record, under the job's `context/`, of the base merge an isolated job's claim made.
  """

  # The JSON request payload the expert reads.
  REQUEST = "request.json"
  # The JSON outcome the expert writes.
  RESPONSE = "response.json"
  # The per-job config snapshot the pump reads at spawn time.
  CONFIG = "config.json"
  # The record, under the job's `context/`, of the base merge an isolated job's claim made into its branch.
  BASE_MERGE = "base-merge.json"


# ----------------------------------------------------------------------------------------
class BaseMergeKey:
  """
  Keys of the base-merge record an isolated job reads from its `context/`.

  Attributes:
    BASE_REF: The merged ref, `origin/<base>` or the local base branch.
    BASE_COMMIT: The commit the merged ref resolved to.
    PRE_MERGE_TIP: The job branch's tip before the merge.
    MERGE_COMMIT: The merge commit, or null when the branch already contained base or was fast-forwarded to it.
    CONFLICTS: The list of paths where base's side replaced the branch's.
    PATH: The path of one conflict entry.
    KIND: The kind of one conflict entry.
  """

  # The merged ref, `origin/<base>` or the local base branch.
  BASE_REF = "base_ref"
  # The commit the merged ref resolved to.
  BASE_COMMIT = "base_commit"
  # The job branch's tip before the merge.
  PRE_MERGE_TIP = "pre_merge_tip"
  # The merge commit, or null when the branch already contained base or was fast-forwarded to it.
  MERGE_COMMIT = "merge_commit"
  # The list of paths where base's side replaced the branch's.
  CONFLICTS = "conflicts"
  # The path of one conflict entry.
  PATH = "path"
  # The kind of one conflict entry.
  KIND = "kind"


# ----------------------------------------------------------------------------------------
class PluginFile:
  """
  Filenames and directory names in a plugin's source layout.

  Attributes:
    MANIFEST: The plugin manifest filename.
    MANIFEST_DIR: The directory that holds the plugin manifest.
    NAME: The plugin-scope key inside the manifest payload.
    VERSION: The version key inside the manifest payload.
    ROUTINES: The filename of the plugin's declaration of its routine commands, beside the manifest.
  """

  # The plugin manifest filename.
  MANIFEST = "plugin.json"
  # The directory that holds the plugin manifest.
  MANIFEST_DIR = ".claude-plugin"
  # The plugin-scope key inside the manifest payload.
  NAME = "name"
  # The version key inside the manifest payload.
  VERSION = "version"
  # The filename of the plugin's declaration of its routine commands, beside the manifest.
  ROUTINES = "routines.json"


# ----------------------------------------------------------------------------------------
class RepoDir:
  """
  Repository-relative directory names owned by the expert runtime.

  Attributes:
    EXPERTS: The root of the per-repo expert work tree.
    JOBS: The job-queue subdirectory under the expert root.
    TAGS: The memory tag-index subdirectory.
  """

  # The root of the per-repo expert work tree.
  EXPERTS = ".experts"
  # The job-queue subdirectory under the expert root.
  JOBS = ".jobs"
  # The memory tag-index subdirectory.
  TAGS = ".tags"


# ----------------------------------------------------------------------------------------
class RoutineKey:
  """
  Keys in a single `routines.<name>` configuration block.

  Attributes:
    NAME: The routine's registered name.
    TYPE: The routine type discriminator (`subprocess`, `git`, `md-scan`, ...).
    COMMAND: The subprocess command vector for the `command` dispatch shape.
    EXPERT: The expert name for the `expert + request` dispatch shape.
    INTERVAL_SEC: The minimum seconds between interval-based ticks.
    TIMEOUT_SEC: The per-tick subprocess timeout in seconds.
    PRIORITY: The ascending per-tick execution-order key.
    PROTOCOLS: The list of protocol identifiers declared by the routine.
    BRANCH: The watched branch for a `git` routine.
    IGNORE_HALT: The flag letting a routine tick even while the daemon is halted.
    INBOX_DIR: The repo-relative directory an inbox routine scans.
    HOOKS_ENABLED: The allow-list of lazycortex hook short names the routine's own subprocess may
      run. Inert on the `expert` dispatch shape, whose session is spawned by the pump routine and
      therefore carries the pump's list.
    GIT_AUTHOR: The git identity block for any commits the routine's own subprocess makes.
    PARALLEL: The object that lets every job of the routine run beside another one and names what the job changes;
      accepted on the `expert` dispatch shape only.
    PROVIDER: The provider the routine's jobs run on, in place of the expert's own.
    MODEL: The model tier the routine's jobs run on, in place of the expert's own.
    RUN_WHEN: The list of condition rules (`RunConditionKey`), one of which must hold for the routine to queue work.
  """

  # The routine's registered name.
  NAME = "name"
  # The routine type discriminator (`subprocess`, `git`, `md-scan`, ...).
  TYPE = "type"
  # The subprocess command vector for the `command` dispatch shape.
  COMMAND = "command"
  # The expert name for the `expert + request` dispatch shape.
  EXPERT = "expert"
  # The minimum seconds between interval-based ticks.
  INTERVAL_SEC = "interval_sec"
  # The per-tick subprocess timeout in seconds.
  TIMEOUT_SEC = "timeout_sec"
  # The ascending per-tick execution-order key.
  PRIORITY = "priority"
  # The list of protocol identifiers declared by the routine.
  PROTOCOLS = "protocols"
  # The watched branch for a `git` routine.
  BRANCH = "branch"
  # The flag letting a routine tick even while the daemon is halted.
  IGNORE_HALT = "ignore_halt"
  # The repo-relative directory an inbox routine scans.
  INBOX_DIR = "inbox_dir"
  # The allow-list of lazycortex hook short names the routine's own subprocess may run. Inert on the `expert`
  # dispatch shape, whose session is spawned by the pump routine and therefore carries the pump's list.
  HOOKS_ENABLED = "hooks_enabled"
  # The git identity block for any commits the routine's own subprocess makes.
  GIT_AUTHOR = "git_author"
  # The object that lets every job of the routine run beside another one and names what the job changes; accepted on
  # the `expert` dispatch shape only.
  PARALLEL = "parallel"
  # The provider the routine's jobs run on, in place of the expert's own.
  PROVIDER = "provider"
  # The model tier the routine's jobs run on, in place of the expert's own.
  MODEL = "model"
  # The list of condition rules (`RunConditionKey`), one of which must hold for the routine to queue work.
  RUN_WHEN = "run_when"


# ----------------------------------------------------------------------------------------
class RunConditionKey:
  """
  Keys of one rule in a routine's `run_when` list; every key a rule carries must hold.

  Attributes:
    SPENT_BELOW: The spent percent of the provider's weekly window is below the value.
    SPENT_ABOVE: The spent percent of the provider's weekly window is above the value.
    DAY_FROM: The first day of the weekly window the rule holds on, 1 being the day that starts at the reset.
    DAY_TO: The last day of the weekly window the rule holds on.
    PACE_BELOW: The spend relative to the elapsed part of the window is below the value; 100 is an even spend.
    PACE_ABOVE: The spend relative to the elapsed part of the window is above the value.
    HOURS_TO_RESET_BELOW: Fewer hours than the value are left to the window's reset.
    HOURS_TO_RESET_ABOVE: More hours than the value are left to the window's reset.
  """

  # The spent percent of the provider's weekly window is below the value.
  SPENT_BELOW = "spent_below_percent"
  # The spent percent of the provider's weekly window is above the value.
  SPENT_ABOVE = "spent_above_percent"
  # The first day of the weekly window the rule holds on, 1 being the day that starts at the reset.
  DAY_FROM = "window_day_from"
  # The last day of the weekly window the rule holds on.
  DAY_TO = "window_day_to"
  # The spend relative to the elapsed part of the window is below the value; 100 is an even spend.
  PACE_BELOW = "pace_below_percent"
  # The spend relative to the elapsed part of the window is above the value.
  PACE_ABOVE = "pace_above_percent"
  # Fewer hours than the value are left to the window's reset.
  HOURS_TO_RESET_BELOW = "hours_to_reset_below"
  # More hours than the value are left to the window's reset.
  HOURS_TO_RESET_ABOVE = "hours_to_reset_above"


# ----------------------------------------------------------------------------------------
class AccountKey:
  """
  Keys of one account in the machine-wide `provider_accounts` section, its prices included.

  Attributes:
    WEEKLY_LIMIT_USD: The dollars the account may spend in one week.
    WEEK_RESETS_AT: Any one moment the account's week resets at, as an ISO 8601 time with an offset.
    PRICES: The prices of the account's models, keyed by the provider's own model name.
    PRICE_INPUT: The price of a million input tokens.
    PRICE_CACHE_READ: The price of a million tokens read from the cache.
    PRICE_CACHE_WRITE: The price of a million tokens written to the cache.
    PRICE_OUTPUT: The price of a million output tokens.
    PRICE_KEYS: Every key a model's price block must carry.
  """

  # The dollars the account may spend in one week.
  WEEKLY_LIMIT_USD = "weekly_limit_usd"
  # Any one moment the account's week resets at, as an ISO 8601 time with an offset.
  WEEK_RESETS_AT = "week_resets_at"
  # The prices of the account's models, keyed by the provider's own model name.
  PRICES = "prices_usd_per_mtok"
  # The price of a million input tokens.
  PRICE_INPUT = "input"
  # The price of a million tokens read from the cache.
  PRICE_CACHE_READ = "cache_read"
  # The price of a million tokens written to the cache.
  PRICE_CACHE_WRITE = "cache_write"
  # The price of a million output tokens.
  PRICE_OUTPUT = "output"
  # Every key a model's price block must carry.
  PRICE_KEYS = ( PRICE_INPUT, PRICE_CACHE_READ, PRICE_CACHE_WRITE, PRICE_OUTPUT )


# ----------------------------------------------------------------------------------------
class DaemonKey:
  """
  Keys in the `daemon` configuration section of `lazy.settings.json`.

  Attributes:
    METRICS: The metrics sub-configuration block.
    ENABLED: The on/off flag inside a sub-block.
    DAEMON_NAME: The daemon-identifier label for metrics.
    BIND: The metrics endpoint bind address.
    PORT: The metrics endpoint TCP port.
    REPO_LABEL: The override for the `repo` metric label.
    LOOP_DETECT_THRESHOLD: The repeated-identical-tick halt threshold.
    TOKEN_ENV: The name of the environment variable holding this daemon's OAuth token.
    ERRORS: The error-ledger sub-configuration block.
    RETENTION_DAYS: The journal-retention window in days.
    GIT: The git-integration sub-configuration block.
    CLEANUP_RUNTIME_LOG_AFTER: The runtime-log retention window.
    CLEANUP_COMPLETED_AFTER: The retention window of a job bundle whose response proves the work finished.
    CLEANUP_FAILED_AFTER: The retention window of every other finished or cancelled job bundle, and the age past
      which the runtime sweep treats misplaced bundles, ownerless runtime files and queued jobs as stale.
    CLEANUP_DEAD_AFTER: The retention window of a job bundle marked dead.
    POLLING_INTERVAL_SEC: The main-loop polling cadence in seconds.
    STREAM_IDLE_TIMEOUT_SEC: Seconds of expert-spawn stdout silence before the watchdog re-spawns it.
    STREAM_MAX_RETRIES: Stall re-spawns the watchdog allows per job run before it fails the job.
    TRANSIENT_MAX_RETRIES: Transient-error budget per job bundle before the pump closes it.
    BUDGET_MAX_RETRIES: Retries per job bundle after its session stopped at its spend limit; absent means none.
    TIME_LIMIT_MAX_RETRIES: Retries per job bundle after its session was stopped at its time limit; absent means one.
    RUN_HERE: The hostname-to-checkout-path mapping deciding whether the daemon starts in this working copy.
    RATE_LIMIT_GUARD: The subscription-rate-limit guard sub-configuration block.
    SUPERVISOR: The supervisor-unit options block the operator records for the daemon's unit.
  """

  # The metrics sub-configuration block.
  METRICS = "metrics"
  # The on/off flag inside a sub-block.
  ENABLED = "enabled"
  # The daemon-identifier label for metrics.
  DAEMON_NAME = "daemon_name"
  # The metrics endpoint bind address.
  BIND = "bind"
  # The metrics endpoint TCP port.
  PORT = "port"
  # The override for the `repo` metric label.
  REPO_LABEL = "repo_label"
  # The repeated-identical-tick halt threshold.
  LOOP_DETECT_THRESHOLD = "loop_detect_threshold"
  # The error-ledger sub-configuration block.
  ERRORS = "errors"
  # The journal-retention window in days.
  RETENTION_DAYS = "retention_days"
  # The git-integration sub-configuration block.
  GIT = "git"
  # The runtime-log retention window.
  CLEANUP_RUNTIME_LOG_AFTER = "cleanup_runtime_log_after"
  # The retention window of a job bundle whose response proves the work finished.
  CLEANUP_COMPLETED_AFTER = "cleanup_completed_after"
  # The retention window of every other finished or cancelled job bundle, and the runtime sweep's staleness age.
  CLEANUP_FAILED_AFTER = "cleanup_failed_after"
  # The retention window of a job bundle marked dead.
  CLEANUP_DEAD_AFTER = "cleanup_dead_after"
  # The main-loop polling cadence in seconds.
  POLLING_INTERVAL_SEC = "polling_interval_sec"
  # The hostname-to-checkout-path mapping deciding whether the daemon starts in this working copy.
  RUN_HERE = "run_here"
  # The subscription-rate-limit guard sub-configuration block.
  RATE_LIMIT_GUARD = "rate_limit_guard"
  # Seconds of expert-spawn stdout silence before the watchdog re-spawns it.
  STREAM_IDLE_TIMEOUT_SEC = "stream_idle_timeout_sec"
  # Stall re-spawns the watchdog allows per job run before it fails the job.
  STREAM_MAX_RETRIES = "stream_max_retries"
  # Transient-error budget per job bundle before the pump closes it.
  TRANSIENT_MAX_RETRIES = "transient_max_retries"
  # Retries per job bundle after its session stopped at its spend limit.
  BUDGET_MAX_RETRIES = "budget_max_retries"
  # Retries per job bundle after its session was stopped at its time limit.
  TIME_LIMIT_MAX_RETRIES = "time_limit_max_retries"
  # The name of the environment variable holding this daemon's OAuth token.
  TOKEN_ENV = "token_env"
  # The supervisor-unit options block the operator records for the daemon's unit.
  SUPERVISOR = "supervisor"



# ----------------------------------------------------------------------------------------
class SupervisorKey:
  """
  Keys in the `daemon.supervisor` sub-configuration block.

  Attributes:
    LOGIN_SHELL: Whether the unit gives the daemon a login-equivalent environment.
    ENV_FILES: The ordered environment files the unit sources before the daemon starts.
    DEV_MODE: Whether the unit runs the daemon from the checkout's plugin sources instead of the installed plugins.
    START_AT_BOOT: Whether macOS starts the daemon at boot instead of at the operator's login.
  """

  # Whether the unit gives the daemon a login-equivalent environment.
  LOGIN_SHELL = "login_shell"
  # The ordered environment files the unit sources before the daemon starts.
  ENV_FILES = "env_files"
  # Whether the unit runs the daemon from the checkout's plugin sources instead of the installed plugins.
  DEV_MODE = "dev_mode"
  # Whether macOS starts the daemon at boot instead of at the operator's login.
  START_AT_BOOT = "start_at_boot"


# ----------------------------------------------------------------------------------------
class RateLimitGuardKey:
  """
  Keys in the `daemon.rate_limit_guard` sub-configuration block.

  Attributes:
    ENABLED: The master on/off switch for the guard.
    ON_ALLOWED_WARNING: Whether a utilization at or above the threshold trips the guard.
    ON_REJECTED: Whether an already-closed window trips the guard.
    ON_OVERAGE: Whether spend having crossed into paid overage trips the guard.
    STOP_AT_PERCENT: The spent percent of a window at or above which the project starts no job, per provider name; a
      reading below it, or one carrying no utilization, never trips the guard.
  """

  # The master on/off switch for the guard.
  ENABLED = "enabled"
  # Whether a utilization at or above the threshold trips the guard.
  ON_ALLOWED_WARNING = "on_allowed_warning"
  # Whether an already-closed window trips the guard.
  ON_REJECTED = "on_rejected"
  # Whether spend having crossed into paid overage trips the guard.
  ON_OVERAGE = "on_overage"
  # The spent percent of a window at or above which the project starts no job, per provider name; a reading below it,
  # or one carrying no utilization, never trips the guard.
  STOP_AT_PERCENT = "stop_at_percent"


# ----------------------------------------------------------------------------------------
class RateLimitTrigger:
  """
  Closed-set trigger tokens naming why a project starts no job.

  The first two are byte-identical to the provider's own `status` values, though only the status of a closed window
  is compared against a frame directly; `OVERAGE` has no status counterpart and is derived from the overage field
  instead.

  Attributes:
    ALLOWED_WARNING: The window is spent to the project's threshold.
    REJECTED: The provider refused the call because the window is closed.
    OVERAGE: The window was passed and spend continues as paid overage.
  """

  # Domain(runtime.job-execution):
  # # Rate-limit window signal classification
  # What keeps a project from starting work is classified into one of three triggers. A closed
  # window is read directly off the billing provider's own status. Spend continuing past the
  # window as paid overage has no matching provider status; it is inferred from a separate
  # overage indicator carried on the same signal. A window spent to the project's own threshold
  # is not the provider's verdict at all: it is the measured share compared with that threshold,
  # whatever status the provider gives the window.

  # The window is spent to the project's threshold.
  ALLOWED_WARNING = "allowed_warning"
  # The provider refused the call because the window is closed.
  REJECTED = "rejected"
  # The window was passed and spend continues as paid overage.
  OVERAGE = "overage"


# ----------------------------------------------------------------------------------------
class RateLimitRecordKey:
  """
  Keys in a per-window reading or stop record under the host-local rate-limit flag directory.

  Attributes:
    RESETS_AT: The epoch-second timestamp at which this window reopens.
    STATUS: The provider status token carried by the frame behind the record.
    IS_USING_OVERAGE: Whether the frame reported spend already running as paid overage.
    TRIGGER: The trigger token of a stop record, or of a record returned as holding a project.
    WRITER: The label of the process that wrote the record.
    WRITTEN_AT: The epoch-second timestamp at which the stop was measured, or written when no measurement time was
      given; stop records only.
    ACCOUNT: The identity of the account whose window the record describes.
    UTILIZATION: The spent share of the window, or None when the provider named none; readings only.
    OVERAGE_RESETS_AT: The epoch-second timestamp at which paid overage ends, or None without overage; readings only.
    MEASURED_AT: The epoch-second timestamp at which the provider's frame was measured; readings only.
    WINDOW: The name of the usage window; carried by a record handed to a caller, never stored in the file.
  """

  # The epoch-second timestamp at which this window reopens.
  RESETS_AT = "resets_at"
  # The provider status token carried by the frame behind the record.
  STATUS = "status"
  # Whether the frame reported spend already running as paid overage.
  IS_USING_OVERAGE = "is_using_overage"
  # The trigger token of a stop record, or of a record returned as holding a project.
  TRIGGER = "trigger"
  # The label of the process that wrote the record.
  WRITER = "writer"
  # The epoch-second timestamp at which the stop was measured, or written when no measurement time was given;
  # stop records only.
  WRITTEN_AT = "written_at"
  # The identity of the account whose window the record describes.
  ACCOUNT = "account"
  # The spent share of the window, or None when the provider named none; readings only.
  UTILIZATION = "utilization"
  # The epoch-second timestamp at which paid overage ends, or None without overage; readings only.
  OVERAGE_RESETS_AT = "overage_resets_at"
  # The epoch-second timestamp at which the provider's frame was measured; readings only.
  MEASURED_AT = "measured_at"
  # The name of the usage window; carried by a record handed to a caller, never stored in the file.
  WINDOW = "window"


# ----------------------------------------------------------------------------------------
class MetricsNet:
  """
  Network-level constants for the daemon's Prometheus metrics endpoint.

  Attributes:
    PORT_BASE: The first port considered when allocating a metrics port for a daemon.
    PORT_CEIL: The last port considered; the allocation range is `PORT_BASE..PORT_CEIL` inclusive.
    SCRAPE_TARGETS_REL: The scrape-targets file location relative to the XDG config home.
  """

  # The first port considered when allocating a metrics port for a daemon.
  PORT_BASE = 9464
  # The last port considered; the allocation range is `PORT_BASE..PORT_CEIL` inclusive.
  PORT_CEIL = 9563
  # The scrape-targets file location relative to the XDG config home.
  # waiver: filesystem path idiom relative to XDG config home, not an internal key
  SCRAPE_TARGETS_REL = "lazycortex/scrape-targets.json"


# ----------------------------------------------------------------------------------------
class GitConfigKey:
  """
  Keys in the `daemon.git` integration sub-configuration block.

  Attributes:
    BASE_BRANCH: The integration base branch.
    WORKTREE_ROOT: The directory isolated job worktrees are created under.
    WORKTREE_BOOTSTRAP_CMD: The shell command run in a fresh job worktree before the spawn.
    WORKTREE_LINKS: The repo-relative paths a fresh job worktree carries from the primary checkout as links.
    REMOTE_SYNC: The remote-sync mode (`pull`, `pull_push`, or off).
    POST_PUSH_HOOK: The operator shell command run after each push that advances origin.
    POST_PUSH_TIMEOUT_SEC: The wall-clock cap on the post-push hook process, in seconds.
    ALLOWED_HOOKS: The operator git-hook filenames allowed to run under the daemon.
  """

  # The integration base branch.
  BASE_BRANCH = "base_branch"
  # The directory isolated job worktrees are created under.
  WORKTREE_ROOT = "worktree_root"
  # The shell command run in a fresh job worktree before the spawn.
  WORKTREE_BOOTSTRAP_CMD = "worktree_bootstrap_cmd"
  # The repo-relative paths a fresh job worktree carries from the primary checkout as links.
  WORKTREE_LINKS = "worktree_links"
  # The remote-sync mode (`pull`, `pull_push`, or off).
  REMOTE_SYNC = "remote_sync"
  # The operator shell command run after each push that advances origin.
  POST_PUSH_HOOK = "post_push_hook"
  # The wall-clock cap on the post-push hook process, in seconds.
  POST_PUSH_TIMEOUT_SEC = "post_push_timeout_sec"
  # The operator git-hook filenames allowed to run under the daemon.
  ALLOWED_HOOKS = "allowed_hooks"


# ----------------------------------------------------------------------------------------
class JobConfigKey:
  """
  Keys in a job bundle's `config.json` snapshot.

  Attributes:
    AGENT: The agent dispatch reference the pump spawns.
    ASPECTS: The resolved aspect references for the spawn.
    ARGUMENTS: The routine-supplied keyword arguments for the expert.
    GIT_AUTHOR: The git identity block for any commits the expert makes.
    MODEL: The model tier pin, or unset to inherit the CLI default.
    CAN_COMMIT_IN_REPO: Whether the expert may write and commit inside the repo it runs in.
    COMMIT_AFTER_RUN: The path prefixes whose uncommitted files the runtime commits after every session of the
      expert, whatever its outcome; unset for none.
    HALT_EXEMPT: Whether the pump still serves this job while the system is halted or dirty;
      written only by a dispatcher whose job is the triage of that very condition.
    ROUTINE: The name of the scheduled routine that queued the job; absent on every other job.
    DISPATCHED_BY: The name of the routine of any type that queued the job, whose provider and model the job takes;
      absent on a job no routine queued.
    PLUGIN_VERSIONS: The versions of the plugins the expert depends on, taken when the job was queued; carried by
      a `reflect` job only.
    ALLOW_NO_COMMIT: Whether an isolated job continuing a branch that existed before its first attempt may finish
      with the branch unmoved when it reports success; a first run on a fresh branch keeps its commit obligation.
      Written only by a dispatcher whose continuation may legitimately have nothing to commit.
    PARALLEL: The object that lets the job run beside another one and names what the job changes (`ParallelKey`);
      written only when the dispatcher passed one.
    MCP_CONFIG: Explicit MCP-config path(s) the spawn loads under strict mode, or unset for none.
    SETTING_SOURCES: Setting scopes the spawn loads (`user`/`project`/`local`), or unset for the hermetic default.
    PLUGINS: The plugins, of any publisher, the expert's session keeps besides its agent's plugin and the core
      plugin, or unset for every `lazycortex-*` plugin the project enables.
    WORKSPACE: The workspace mode (`main`/`branch`) the pump enforces before and after the spawn.
    PROVIDER: The resolved provider block for the spawn, or unset for Anthropic.
  """

  # The agent dispatch reference the pump spawns.
  AGENT = "agent"
  # The resolved aspect references for the spawn.
  ASPECTS = "aspects"
  # The routine-supplied keyword arguments for the expert.
  ARGUMENTS = "arguments"
  # The git identity block for any commits the expert makes.
  GIT_AUTHOR = "git_author"
  # The model tier pin, or unset to inherit the CLI default.
  MODEL = "model"
  # Whether the expert may write and commit inside the repo it runs in.
  CAN_COMMIT_IN_REPO = "can_commit_in_repo"
  # The path prefixes whose uncommitted files the runtime commits after every session of the expert, whatever its
  # outcome; unset for none.
  COMMIT_AFTER_RUN = "commit_after_run"
  # Whether the pump still serves this job while the system is halted or dirty; written only by a dispatcher whose
  # job is the triage of that very condition.
  HALT_EXEMPT = "halt_exempt"
  # Whether an isolated job continuing a branch that existed before its first attempt may finish with the branch
  # unmoved when it reports success; a first run on a fresh branch keeps its commit obligation. Written only by a
  # dispatcher whose continuation may legitimately have nothing to commit.
  ALLOW_NO_COMMIT = "allow_no_commit"
  # The object that lets the job run beside another one and names what the job changes; written only when the
  # dispatcher passed one.
  PARALLEL = "parallel"
  # The versions of the plugins the expert depends on, taken when the job was queued; carried by a `reflect` job
  # only.
  PLUGIN_VERSIONS = "plugin_versions"
  # The name of the scheduled routine that queued the job; absent on every other job.
  ROUTINE = "routine"
  # The name of the routine of any type that queued the job, whose provider and model the job takes; absent on a job
  # no routine queued.
  DISPATCHED_BY = "dispatched_by"
  # Explicit MCP-config path(s) the spawn loads under strict mode, or unset for none.
  MCP_CONFIG = "mcp_config"
  # Setting scopes the spawn loads (`user`/`project`/`local`), or unset for the hermetic default.
  SETTING_SOURCES = "setting_sources"
  # The plugins the expert's session keeps besides its agent's plugin and the core plugin, or unset for every
  # `lazycortex-*` plugin the project enables.
  PLUGINS = "plugins"
  # The workspace mode (`main`/`branch`) the pump enforces before and after the spawn.
  WORKSPACE = "workspace"
  # The resolved provider block for the spawn, or unset for Anthropic.
  PROVIDER = "provider"


# ----------------------------------------------------------------------------------------
class ParallelKey:
  """
  Keys of the `parallel` object of a job, a dispatch bundle and a routine entry.

  Attributes:
    PATHS: The paths and masks, from the repository root, of the files the job changes.
    KEYS: The free-form names of what the job changes besides files.
  """

  # The paths and masks, from the repository root, of the files the job changes.
  PATHS = "paths"
  # The free-form names of what the job changes besides files.
  KEYS = "keys"


# ----------------------------------------------------------------------------------------
class WorkspaceMode:
  """
  `workspace` value tokens an expert entry declares in `lazy.settings.json[experts]`.

  Attributes:
    MAIN: The expert's spawn runs on the daemon's base branch — today's behavior, and the
      default when the key is absent.
    BRANCH: The pump creates or reuses a job-scoped branch before the spawn and restores
      the base branch afterward.
  """

  # The expert's spawn runs on the daemon's base branch — today's behavior, and the default when the key is absent.
  MAIN = "main"
  # The pump creates or reuses a job-scoped branch before the spawn and restores the base branch afterward.
  BRANCH = "branch"


# ----------------------------------------------------------------------------------------
class SettingsKey:
  """
  Section names and the per-section version key in `lazy.settings.json`.

  Attributes:
    VERSION: The per-section schema-version sentinel key.
    DAEMON: The daemon configuration section name.
    ROUTINES: The routine registry section name.
    EXPERTS: The expert registry section name.
    AGENT_MODELS: The agent-model-tier registry section name.
    HOOKS: The lifecycle-hook enablement section name.
    LEGACY_VERSION: The pre-split root-level version key migrations fold away.
    PROVIDERS: The provider configuration section name.
    PROVIDER_ACCOUNTS: The section of the machine-wide settings file holding the accounts of API providers.
    EXTERNAL_DIRS: The externally-sourced working-directory declaration section name.
    SANDBOX: The expert-spawn sandbox declaration section name, in Claude Code's own `sandbox` shape.
    LIVE_SESSION: The section name of the access a test job's live Claude session gets.
    GIT: The staging-guard configuration section name.
    MODELS: The per-session spend-limit section name.
    AUTOUPDATE_LOCK: The section of the local overlay where the auto-update lock records what it copied.
    DAEMON_SECTIONS: The settings sections the daemon reads, always resolved in the checkout toplevel's settings.
  """

  # The per-section schema-version sentinel key.
  VERSION = "_version"
  # The daemon configuration section name.
  DAEMON = "daemon"
  # The routine registry section name.
  ROUTINES = "routines"
  # The expert registry section name.
  EXPERTS = "experts"
  # The agent-model-tier registry section name.
  AGENT_MODELS = "agent_models"
  # The lifecycle-hook enablement section name.
  HOOKS = "hooks"
  # The pre-split root-level version key migrations fold away.
  LEGACY_VERSION = "version"
  # The provider configuration section name.
  PROVIDERS = "providers"
  # The section of the machine-wide settings file holding the accounts of API providers.
  PROVIDER_ACCOUNTS = "provider_accounts"
  # The externally-sourced working-directory declaration section name.
  EXTERNAL_DIRS = "external_dirs"
  # The expert-spawn sandbox declaration section name, in Claude Code's own `sandbox` shape.
  SANDBOX = "sandbox"
  # The section name of the access a test job's live Claude session gets.
  LIVE_SESSION = "live_session"
  # The staging-guard configuration section name, read by the git guard of the checkout's shared index.
  GIT = "git"
  # The per-session spend-limit section name, read when a job is dispatched.
  MODELS = "models"
  # The section of the local overlay where the auto-update lock records what it copied.
  AUTOUPDATE_LOCK = "autoupdate_lock"
  # The settings sections the runtime daemon reads: they live in the checkout root's settings file, never a nested
  # one
  DAEMON_SECTIONS = frozenset({
    DAEMON, ROUTINES, EXPERTS, AGENT_MODELS, PROVIDERS, SANDBOX, LIVE_SESSION, EXTERNAL_DIRS, GIT, MODELS,
  })


# ----------------------------------------------------------------------------------------
class ModelLimitKey:
  """
  Field keys of the `models` settings section and of an expert's own spend limit.

  Attributes:
    MAX_BUDGET_USD: The key naming a per-session spend limit, in dollars.
    PROVIDERS: The key naming the per-provider limits inside the `models` section.
    TIERS: The key naming the per-tier limits inside one provider's block.
  """

  # The key naming a per-session spend limit, in dollars.
  MAX_BUDGET_USD = "max_budget_usd"
  # The key naming the per-provider limits inside the `models` section.
  PROVIDERS = "providers"
  # The key naming the per-tier limits inside one provider's block.
  TIERS = "tiers"


# ----------------------------------------------------------------------------------------
class SeedKey:
  """
  Field keys of an install seed: a settings value recorded together with the shipped default it came from.

  Attributes:
    VALUE: The key holding the value in effect.
    SEEDED_FROM: The key holding the shipped default the value was seeded from.
  """

  # The key holding the value in effect.
  VALUE = "value"
  # The key holding the shipped default the value was seeded from.
  SEEDED_FROM = "seeded_from"


# ----------------------------------------------------------------------------------------
class MemoryFrontmatterKey:
  """
  Required frontmatter keys in a persona-memory note.

  Attributes:
    TITLE: The note's human-facing title.
    TAGS: The list of `memory/`-prefixed topic tags.
    TYPE: The note's closed-set kind discriminator.
    SUMMARY: The one-line note summary.
  """

  # The note's human-facing title.
  TITLE = "title"
  # The list of `memory/`-prefixed topic tags.
  TAGS = "tags"
  # The note's closed-set kind discriminator.
  TYPE = "type"
  # The one-line note summary.
  SUMMARY = "summary"


# ----------------------------------------------------------------------------------------
class IncidentKey:
  """
  Keys on an error-ledger event — those a caller fills in when recording one, plus those the
  ledger derives when listing incidents back.

  Attributes:
    INCIDENT: The stable incident-folding key.
    KIND: The closed-set event kind.
    CAUSE: The closed-set cause string.
    SEVERITY: The event severity.
    EXPERT: The owning expert name, when the incident is job-scoped.
    ROUTINE: The owning routine name, when the incident is routine-scoped.
    PHASE: The lifecycle phase the event records — an incident opening or a later triage.
    ACTOR: The component that recorded the event.
    JOB_ID: The owning job identifier, when the incident is job-scoped.
    DETAIL: The one-line human-readable description.
    REFS: The map of artifact paths an operator needs to inspect the incident.
    STATE: The folded incident state carried on a listing entry.
    SOURCE: The scheduled routine whose run reported the incident.
    RUN: The identifier of that run.
    SUBJECT: The repo-relative path of the file the incident is about.
    REPORTED_CAUSE: The cause of the newest event that opened the incident, carried on a listing entry.
    REPORTED_DETAIL: The description of that event, carried on a listing entry.
  """

  # The stable incident-folding key.
  INCIDENT = "incident"
  # The closed-set event kind.
  KIND = "kind"
  # The closed-set cause string.
  CAUSE = "cause"
  # The event severity.
  SEVERITY = "severity"
  # The owning expert name, when the incident is job-scoped.
  EXPERT = "expert"
  # The owning routine name, when the incident is routine-scoped.
  ROUTINE = "routine"
  # The lifecycle phase the event records — an incident opening or a later triage.
  PHASE = "phase"
  # The component that recorded the event.
  ACTOR = "actor"
  # The owning job identifier, when the incident is job-scoped.
  JOB_ID = "job_id"
  # The one-line human-readable description.
  DETAIL = "detail"
  # The map of artifact paths an operator needs to inspect the incident.
  REFS = "refs"
  # The folded incident state carried on a listing entry.
  STATE = "state"
  # The scheduled routine whose run reported the incident.
  SOURCE = "source"
  # The identifier of that run.
  RUN = "run"
  # The repo-relative path of the file the incident is about.
  SUBJECT = "subject"
  # Fields of a listing entry only: the cause and the detail its newest report gave, which a later triage of the
  # incident does not hide.
  REPORTED_CAUSE = "reported_cause"
  REPORTED_DETAIL = "reported_detail"


# ----------------------------------------------------------------------------------------
class HookKey:
  """
  Keys in a Claude Code lifecycle-hook stdin payload.

  Attributes:
    TOOL_NAME: The tool identifier the hook fired for.
    TOOL_INPUT: The tool's input payload.
    HOOK_EVENT_NAME: The lifecycle event name (`PreToolUse`, `Stop`, ...).
    CWD: The working directory the hook payload reports.
    SESSION_ID: The identifier of the Claude Code session the hook fired in.
  """

  # The tool identifier the hook fired for.
  TOOL_NAME = "tool_name"
  # The tool's input payload.
  TOOL_INPUT = "tool_input"
  # The lifecycle event name (`PreToolUse`, `Stop`, ...).
  HOOK_EVENT_NAME = "hook_event_name"
  # The working directory the hook payload reports.
  CWD = "cwd"
  # The identifier of the Claude Code session the hook fired in.
  SESSION_ID = "session_id"


# ----------------------------------------------------------------------------------------
class EnvVar:
  """
  Environment-variable names the runtime sets on a spawn (and the values it pins for them),
  read back by the hooks, by the tools a job runs, or by the spawned `claude` CLI itself.

  Attributes:
    HOOKS_ALLOW_LIST: The comma-separated allow-list of hook short names that may run. Its
      presence (even empty) puts every lazycortex hook into allow-list mode — only the named
      hooks run; the daemon sets it from the dispatching routine's `hooks_enabled`, and every
      process that routine spawns — expert sessions included — inherits it.
    MAX_SUBAGENT_SPAWN_DEPTH: The `claude` CLI's own subagent-nesting-depth variable name.
    SUBAGENT_SPAWN_DEPTH_PIN: The value this runtime always sets it to, so a change to the CLI's own default never
      changes how deep a headless expert's subagents may nest.
    PROTECTED: The variable that puts the plugins' tools into protected mode, where nothing installs or reconfigures
      the environment.
    PROTECTED_ON: The value every expert job spawn carries for it.
    GIT_CONFIG_COUNT: git's own variable naming how many config slots the environment carries.
    GIT_CONFIG_KEY: Prefix of a slot's config-key variable; the slot index completes the name.
    GIT_CONFIG_VALUE: Prefix of a slot's config-value variable; the slot index completes it.
    GIT_CONFIG_PREFIX: Common prefix of every variable in git's environment-config protocol,
      numbered slots and config-file handles alike.
    GIT_HOOKS_PATH: The git config key naming the directory hooks are read from.
    GIT_EXCLUDES_FILE: The git config key naming the excludes file read after a repository's own ignore files.
    DAEMON_TOKEN_MARK: The marker the daemon exports beside a token it sourced itself — a SHA-256
      digest of that token, never the token.
    TMPDIR: The temporary-directory variable every tool reads; a job's points at its own temporary directory.
    XDG_CACHE_HOME: The cache-home variable tools that follow the XDG layout read; a job's points at the
      checkout's job cache directory.
    JOB_CACHE_DIR: The variable naming the job cache directory of the checkout to the plugins' tool wrappers,
      set on every expert job spawn and absent everywhere else.
    CORE_CLI: The variable naming the core plugin's command-line file to an expert job, set on every expert job
      spawn.
    JOB_DIR: The variable naming the job's bundle directory, set on every expert job spawn; every process the job
      starts inherits it, so the teardown finds one that lost its parent.
    INCIDENT_SOURCE: The scheduled routine whose run the process serves, read by `error-record`; empty for any
      other process the runtime spawns.
    INCIDENT_RUN: The identifier of that run.
    DISPATCHING_ROUTINE: The routine whose command the process runs; every job the process queues is bound to it.
    ROUTINE_PROCESS: The mark of every process the daemon starts for a routine, passed on with its
      environment; a marked process may not change the files that grant rights.
    ROUTINE_PROCESS_ON: The value the daemon sets the mark to.
  """

  # The comma-separated allow-list of hook short names that may run. Its presence (even empty) puts every lazycortex
  # hook into allow-list mode — only the named hooks run; the daemon sets it from the dispatching routine's
  # `hooks_enabled`, and every process that routine spawns — expert sessions included — inherits it.
  HOOKS_ALLOW_LIST = "LAZYCORTEX_HOOKS_ALLOW_LIST"
  # The `claude` CLI's own subagent-nesting-depth variable name.
  MAX_SUBAGENT_SPAWN_DEPTH = "CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH"
  # The value this runtime always pins it to, so a change to the CLI's own default never changes how deep a headless
  # expert's subagents may nest.
  SUBAGENT_SPAWN_DEPTH_PIN = "3"
  # The variable that puts the plugins' tools into protected mode, where nothing installs or reconfigures the
  # environment.
  PROTECTED = "LAZYCORTEX_PROTECTED"
  # The value every expert job spawn carries for it.
  PROTECTED_ON = "1"
  # git's own variable naming how many config slots the environment carries.
  GIT_CONFIG_COUNT = "GIT_CONFIG_COUNT"
  # Prefix of a slot's config-key variable; the slot index completes the name.
  GIT_CONFIG_KEY = "GIT_CONFIG_KEY_"
  # Prefix of a slot's config-value variable; the slot index completes it.
  GIT_CONFIG_VALUE = "GIT_CONFIG_VALUE_"
  # Common prefix of every variable in git's environment-config protocol, numbered slots and config-file handles
  # alike.
  GIT_CONFIG_PREFIX = "GIT_CONFIG_"
  # The git config key naming the directory hooks are read from.
  GIT_HOOKS_PATH = "core.hooksPath"
  # The git config key naming the excludes file read after a repository's own ignore files.
  GIT_EXCLUDES_FILE = "core.excludesFile"
  # The marker the daemon exports beside a token it sourced itself — a SHA-256 digest of that token, never the
  # token.
  DAEMON_TOKEN_MARK = "LAZYCORTEX_DAEMON_TOKEN_SHA256"
  # The temporary-directory variable every tool reads; a job's points at its own temporary directory.
  TMPDIR = "TMPDIR"
  # The cache-home variable tools that follow the XDG layout read; a job's points at the checkout's job cache
  # directory.
  XDG_CACHE_HOME = "XDG_CACHE_HOME"
  # The variable naming the job cache directory of the checkout to the plugins' tool wrappers, set on every expert
  # job spawn and absent everywhere else.
  JOB_CACHE_DIR = "LAZYCORTEX_JOB_CACHE_DIR"
  # The variable naming the core plugin's command-line file to an expert job, set on every expert job spawn.
  CORE_CLI = "LAZYCORTEX_CORE_CLI"
  # The variable naming the job's bundle directory, set on every expert job spawn; every process the job starts
  # inherits it, so the teardown finds one that lost its parent.
  JOB_DIR = "LAZYCORTEX_JOB_DIR"
  # The scheduled routine whose run the process serves, read by `error-record`; empty for any other process.
  INCIDENT_SOURCE = "LAZYCORTEX_INCIDENT_SOURCE"
  # The identifier of that run.
  INCIDENT_RUN = "LAZYCORTEX_INCIDENT_RUN"
  # The routine whose command the process runs; every job the process queues is bound to it.
  DISPATCHING_ROUTINE = "LAZYCORTEX_DISPATCHING_ROUTINE"
  # The mark of every process the daemon starts for a routine, passed on with its environment; a marked process
  # may not change the files that grant rights.
  ROUTINE_PROCESS = "LAZYCORTEX_ROUTINE_PROCESS"
  # The value the daemon sets the mark to.
  ROUTINE_PROCESS_ON = "1"


# ----------------------------------------------------------------------------------------
class HookName:
  """
  Canonical short names identifying each lazycortex-core lifecycle hook to the enablement gate.

  A hook passes its own name to `hook_gate.is_enabled` so a single vocabulary drives both the
  per-routine `hooks_enabled` allow-list and the interactive `hooks.disabled` block-list. The
  names are stable configuration surface — renaming one silently breaks every operator's config.

  Attributes:
    GIT_GUARD: The staging-mutex / dirty-index guard hook.
    MODEL_ROUTER: The subagent model-tier routing hook.
    CHECK_PUBLIC: The public-repo PII / infrastructure scan hook.
    SECRETS_GUARD: The always-on secret scan hook.
    SETTINGS_GUARD: The settings-file edit guard hook.
  """

  # The staging-mutex / dirty-index guard hook.
  GIT_GUARD = "lazy-core.git-guard"
  # The subagent model-tier routing hook.
  MODEL_ROUTER = "lazy-core.model-router"
  # The public-repo PII / infrastructure scan hook.
  CHECK_PUBLIC = "lazy-guard.check-public"
  # The always-on secret scan hook.
  SECRETS_GUARD = "lazy-guard.secrets"
  # The settings-file edit guard hook.
  SETTINGS_GUARD = "lazy-guard.settings"


# ----------------------------------------------------------------------------------------
class HooksKey:
  """
  Keys in the `hooks` configuration block of `lazy.settings.json`.

  Attributes:
    DISABLED: Root-section block-list — hook short names silenced in interactive sessions.
  """

  # Root-section block-list — hook short names silenced in interactive sessions.
  DISABLED = "disabled"


# ----------------------------------------------------------------------------------------
class ToolName:
  """
  Claude Code built-in tool identifiers the hooks match against.

  Attributes:
    AGENT: The subagent-dispatch tool.
  """

  # The subagent-dispatch tool.
  AGENT = "Agent"


# ----------------------------------------------------------------------------------------
class AgentToolInput:
  """
  Keys the model-router reads and writes in an `Agent` tool-input payload.

  Attributes:
    MODEL: The model-tier field the router pins on a subagent spawn.
    SUBAGENT_TYPE: The dispatched subagent's registered name.
  """

  # The model-tier field the router pins on a subagent spawn.
  MODEL = "model"
  # The dispatched subagent's registered name.
  SUBAGENT_TYPE = "subagent_type"


# ----------------------------------------------------------------------------------------
class IncidentPhase:
  """
  Phase value tokens stored on an error-ledger event's `phase` field.

  Attributes:
    OPENED: The phase of the first event that opens an incident.
    TRIAGED: The phase of a triage event that classifies an open incident.
  """

  # The phase of the first event that opens an incident.
  OPENED = "opened"
  # The phase of a triage event that classifies an open incident.
  TRIAGED = "triaged"


# ----------------------------------------------------------------------------------------
class IncidentSeverity:
  """
  Closed-set severity tokens recorded on an error-ledger event's `severity` field.

  Attributes:
    INFO: An incident the runtime is still handling on its own.
    WARN: An incident recorded for attention while the work went on.
    ERROR: An incident that stopped or broke the work it names.
    CRIT: An incident that stopped the daemon or lost a job.
  """

  # An incident the runtime is still handling on its own.
  INFO = "info"
  # An incident recorded for attention while the work went on.
  WARN = "warn"
  # An incident that stopped or broke the work it names.
  ERROR = "error"
  # An incident that stopped the daemon or lost a job.
  CRIT = "crit"


# ----------------------------------------------------------------------------------------
class IncidentKind:
  """
  Closed-set `kind` value tokens recorded on incidents.

  Attributes:
    JOB_DEAD: A job whose claimant process died before producing output.
    JOB_ERROR: A job that completed with an error outcome.
    ROUTINE_ERROR: A routine tick that failed.
    DAEMON_HALT: A daemon-wide halt block.
    DAEMON_ERROR: An unexpected daemon-loop exception.
    WORKTREE_TASK_ERROR: A worktree-task lifecycle failure.
    UNPINNED_MODEL: A dispatch whose model resolved to nothing and fell back to the CLI default.
    PLUGIN_ERROR: An in-band failure a sibling plugin reported through the error-record CLI,
      for a condition neither a job nor a routine result can express.
  """

  # A job whose claimant process died before producing output.
  JOB_DEAD = "job_dead"
  # A job that completed with an error outcome.
  JOB_ERROR = "job_error"
  # A routine tick that failed.
  ROUTINE_ERROR = "routine_error"
  # A daemon-wide halt block.
  DAEMON_HALT = "daemon_halt"
  # An unexpected daemon-loop exception.
  DAEMON_ERROR = "daemon_error"
  # A worktree-task lifecycle failure.
  WORKTREE_TASK_ERROR = "worktree_task_error"
  # A dispatch whose model resolved to nothing and fell back to the CLI default.
  UNPINNED_MODEL = "unpinned_model"
  # An in-band failure a sibling plugin reported through the error-record CLI, for a condition neither a job nor a
  # routine result can express.
  PLUGIN_ERROR = "plugin_error"


# ----------------------------------------------------------------------------------------
class IncidentActor:
  """
  `actor` value tokens naming which subsystem recorded an incident event.

  Attributes:
    DAEMON: The runtime daemon loop itself.
    PUMP: The expert-job pump.
    DOCTOR: The recovery doctor primitives.
    RECOVER: The halt-recovery primitives.
    DISPATCHER: The job-dispatch primitive in the expert runtime.
    RUNTIME_GC: The runtime garbage sweep.
    SUPERVISOR_UNIT: The verb that installs and reloads a checkout's supervisor unit.
    PLUGIN_CLI: Whoever reported through the `error-record` verb.
  """

  # The runtime daemon loop itself.
  DAEMON = "daemon"
  # The expert-job pump.
  PUMP = "pump"
  # The recovery doctor primitives.
  DOCTOR = "doctor"
  # The halt-recovery primitives.
  RECOVER = "recover"
  # The job-dispatch primitive in the expert runtime.
  DISPATCHER = "dispatcher"
  # The runtime garbage sweep.
  RUNTIME_GC = "runtime_gc"
  # The verb that installs and reloads a checkout's supervisor unit.
  SUPERVISOR_UNIT = "daemon_unit"
  # Whoever reported through the `error-record` verb.
  PLUGIN_CLI = "plugin-cli"


# ----------------------------------------------------------------------------------------
class IncidentResolution:
  """
  `resolution` value tokens a closing event folds onto an incident.

  Attributes:
    RESUMED: The halt was cleared by resuming the daemon on a clean tree.
    REVERTED: The halt was cleared by reverting the dirty paths to HEAD.
    AUTO_RECOVERED: The step that failed succeeded again on its own.
    RETIRED: Nothing writes the incident's key any more, so nothing would ever close it.
    UNREGISTERED: The routine the incident names was removed from the registry.
    GONE: The thing the incident names no longer exists.
    PINNED: A later dispatch of the expert resolved a model.
    CONSUMED: The owner of the failed job collected its result.
    CANCELLED: The job the incident names was cancelled.
    RETRIED_OK: A retry of the job finished successfully.
    COMPLETED: The job finished successfully without a retry.
    SUPERSEDED: A later job of the same scheduled routine finished successfully.
    NOT_REPEATED: A later clean run of the scheduled routine did not report the incident again.
  """

  # The halt was cleared by resuming the daemon on a clean tree.
  RESUMED = "resumed"
  # The halt was cleared by reverting the dirty paths to HEAD.
  REVERTED = "reverted"
  # The step that failed succeeded again on its own.
  AUTO_RECOVERED = "auto_recovered"
  # Nothing writes the incident's key any more, so nothing would ever close it.
  RETIRED = "retired"
  # The routine the incident names was removed from the registry.
  UNREGISTERED = "unregistered"
  # The thing the incident names no longer exists.
  GONE = "gone"
  # A later dispatch of the expert resolved a model.
  PINNED = "pinned"
  # The owner of the failed job collected its result.
  CONSUMED = "consumed"
  # The job the incident names was cancelled.
  CANCELLED = "cancelled"
  # A retry of the job finished successfully.
  RETRIED_OK = "retried_ok"
  # The job finished successfully without a retry.
  COMPLETED = "completed"
  # A later job of the same scheduled routine finished successfully.
  SUPERSEDED = "superseded"
  # A later clean run of the scheduled routine did not report the incident again.
  NOT_REPEATED = "not_repeated"


# ----------------------------------------------------------------------------------------
class RecoverMode:
  """
  Cleanup-mode value tokens the halt-recovery `cleanup` primitive accepts.

  Attributes:
    COMMIT: Stage and commit the dirty tree with an operator-supplied message.
    STASH: Push the dirty tree (including untracked) onto the stash.
    DISCARD: Revert tracked changes and remove untracked files.
    ABORT: A no-op shape that leaves the tree untouched.
    MANUAL_FIX: A no-op shape signalling the operator will fix the tree by hand.
  """

  # Stage and commit the dirty tree with an operator-supplied message.
  COMMIT = "commit"
  # Push the dirty tree (including untracked) onto the stash.
  STASH = "stash"
  # Revert tracked changes and remove untracked files.
  DISCARD = "discard"
  # A no-op shape that leaves the tree untouched.
  ABORT = "abort"
  # A no-op shape signalling the operator will fix the tree by hand.
  MANUAL_FIX = "manual-fix"


# ----------------------------------------------------------------------------------------
class IncidentState:
  """
  Folded incident-state value tokens a caller filters error-ledger reads by.

  Attributes:
    OPEN: An incident with no terminal resolution yet.
    NEEDS_OPERATOR: An incident escalated for manual operator action.
    CLOSED: An incident whose last event resolved it.
    ALL: The wildcard selector matching every state.
  """

  # An incident with no terminal resolution yet.
  OPEN = "open"
  # An incident escalated for manual operator action.
  NEEDS_OPERATOR = "needs_operator"
  # An incident whose last event resolved it.
  CLOSED = "closed"
  # The wildcard selector matching every state.
  ALL = "all"


# ----------------------------------------------------------------------------------------
class HaltKey:
  """
  Keys in the daemon's `daemon_halted` block stored in `state.json`.

  Attributes:
    HALTED_SINCE: The wall-clock timestamp at which the halt was raised.
    TRIGGERED_BY: The routine or subsystem name that triggered the halt.
    REASON: The closed-set halt-reason code.
    DIRTY_PATHS: The repository-relative paths reported dirty at halt time.
    RESETS_AT: The epoch-second timestamp a rate-limit halt lifts itself at.
    METRIC_PENDING: Set by a halt writer without metrics; the daemon counts the halt and clears it.
    COMMITS: The `<hash> <subject>` lines of the forbidden commits, or the one line naming why they could not be
      listed.
    CLAIM_HEAD: The commit the work tree stood at when the barred job was claimed.
    JOBS: The `<expert>/<job id>` names of the jobs whose forbidden commits the block lists.
  """

  # The wall-clock timestamp at which the halt was raised.
  HALTED_SINCE = "halted_since"
  # The routine or subsystem name that triggered the halt.
  TRIGGERED_BY = "triggered_by"
  # The closed-set halt-reason code.
  REASON = "reason"
  # The repository-relative paths reported dirty at halt time.
  DIRTY_PATHS = "dirty_paths"
  # The epoch-second timestamp a rate-limit halt lifts itself at.
  RESETS_AT = "resets_at"
  # Set by a halt writer without metrics; the daemon counts the halt and clears it.
  METRIC_PENDING = "metric_pending"
  # The `<hash> <subject>` lines of the forbidden commits, or the one line naming why they could not be listed.
  COMMITS = "commits"
  # The commit the work tree stood at when the barred job was claimed.
  CLAIM_HEAD = "claim_head"
  # The `<expert>/<job id>` names of the jobs whose forbidden commits the block lists.
  JOBS = "jobs"


# ----------------------------------------------------------------------------------------
class HaltReason:
  """
  Closed-set `reason` value tokens written into a `daemon_halted` block.

  Attributes:
    UNCOMMITTED_CHANGES: An expert or routine left the working tree dirty.
    SUSPECTED_LOOP: The loop detector tripped on repeated identical ticks.
    GIT_PULL_DIVERGED: A pre-tick pull found diverged history in a repository the daemon never pushes to.
    GIT_PUSH_FAILED: A post-tick push could not complete.
    GIT_REMOTE_UNAVAILABLE: The git remote could not be reached.
    GIT_LOCAL_FAILED: A local git sync command failed with no remote involved.
    GIT_REBASE_NOT_STARTED: A sync rebase onto origin did not start or stopped without a content conflict, or its
      discard could not be journalled; the local commits are kept and the halt never lifts by itself.
    INBOX_COLLISION: Another checkout on this host drives the same physical inbox.
    ROUTINE_CONFIG_INVALID: A registry entry does not conform to its type schema.
    RATE_LIMIT: The subscription rate-limit window is closed; spawns pause until it reopens.
    FORBIDDEN_COMMIT: A job barred from committing in the repository committed under its expert's identity.
  """

  # An expert or routine left the working tree dirty.
  UNCOMMITTED_CHANGES = "uncommitted_changes"
  # The loop detector tripped on repeated identical ticks.
  SUSPECTED_LOOP = "suspected_loop"
  # A pre-tick pull found diverged history in a repository the daemon never pushes to.
  GIT_PULL_DIVERGED = "git_pull_diverged"
  # A post-tick push could not complete.
  GIT_PUSH_FAILED = "git_push_failed"
  # The git remote could not be reached.
  GIT_REMOTE_UNAVAILABLE = "git_remote_unavailable"
  # A local git sync command failed with no remote involved.
  GIT_LOCAL_FAILED = "git_local_failed"
  # A sync rebase onto origin did not start or stopped without a content conflict, or its discard could not be
  # journalled; the local commits are kept and only an operator can clear what blocks it.
  GIT_REBASE_NOT_STARTED = "git_rebase_not_started"
  # Another checkout on this host drives the same physical inbox.
  INBOX_COLLISION = "inbox_collision"
  # A registry entry does not conform to its type schema.
  ROUTINE_CONFIG_INVALID = "routine_config_invalid"
  # The subscription rate-limit window is closed; spawns pause until it reopens.
  RATE_LIMIT = "rate_limit"
  # A job barred from committing in the repository committed under its expert's identity.
  FORBIDDEN_COMMIT = "forbidden_commit"


# ----------------------------------------------------------------------------------------
class SessionResultFrame:
  """
  Keys and tokens of the stream-json result frame a session ends on.

  Attributes:
    TYPE: Key naming the frame kind.
    SUBTYPE: Key naming the result kind.
    TOTAL_COST_USD: Key holding the session's total spend in dollars.
    RESULT: The `type` value of a result frame.
    ERROR_MAX_BUDGET_USD: The `subtype` value of a session stopped at its spend limit.
    API_ERROR: Key naming the model API's error the session ended on.
    IS_ERROR: Key telling whether the turn the frame closes failed.
    PROMPT_TOO_LONG: The `api_error` value of a session whose prompt the model does not take for its length.
    PROMPT_REFUSALS: Every `api_error` value of a prompt refused for its length.
    PROMPT_REFUSAL_TEXT: The opening of the `result` text of a prompt refused for its length.
  """

  TYPE = "type"
  SUBTYPE = "subtype"
  TOTAL_COST_USD = "total_cost_usd"
  RESULT = "result"
  ERROR_MAX_BUDGET_USD = "error_max_budget_usd"
  API_ERROR = "api_error"
  IS_ERROR = "is_error"
  PROMPT_TOO_LONG = "prompt_too_long"
  PROMPT_REFUSALS = frozenset({ PROMPT_TOO_LONG, "message_over_context_limit" })
  PROMPT_REFUSAL_TEXT = "Prompt is too long"


# ----------------------------------------------------------------------------------------
class SettingsFile:
  """
  Repository-relative paths of the tracked runtime settings file and its local overlay.

  Attributes:
    REL: The repo-relative location of `lazy.settings.json`.
    LOCAL_REL: The repo-relative location of its gitignored local overlay `lazy.settings.local.json`.
  """

  # The repo-relative location of `lazy.settings.json`.
  REL = ".claude/lazy.settings.json"
  # The repo-relative location of its gitignored local overlay `lazy.settings.local.json`.
  LOCAL_REL = ".claude/lazy.settings.local.json"


# ----------------------------------------------------------------------------------------
class ClaudeSettingsFile:
  """
  Locations of the Claude Code settings files an expert spawn loads.

  Attributes:
    PROJECT: The repo-relative tracked project settings file (`project` scope).
    LOCAL: The repo-relative gitignored local overlay (`local` scope).
    USER: The home-relative operator settings file (`user` scope), `~` unexpanded.
  """

  # The repo-relative tracked project settings file (`project` scope).
  PROJECT = ".claude/settings.json"
  # The repo-relative gitignored local overlay (`local` scope).
  LOCAL = ".claude/settings.local.json"
  # The home-relative operator settings file (`user` scope), `~` unexpanded.
  USER = "~/.claude/settings.json"


# ----------------------------------------------------------------------------------------
class ClaudeSettingsKey:
  """
  Keys of a Claude Code settings document the runtime handles.

  Attributes:
    PERMISSIONS: The top-level permissions block.
    ADDITIONAL_DIRECTORIES: The list of extra working directories inside the permissions block.
    CLAUDE_MD_EXCLUDES: The list of instruction-file paths a session leaves unloaded.
    ENABLED_PLUGINS: The map of `<plugin>@<marketplace>` keys to whether the session loads that plugin.
    AUTO_MEMORY_ENABLED: Whether the session loads and writes Claude Code's own per-project memory.
    ENV: The map of environment variables the session runs with.
    EXTRA_KNOWN_MARKETPLACES: The map of marketplace names to the marketplaces the settings declare.
    AUTO_UPDATE: Whether Claude Code updates a declared marketplace and its plugins on its own.
  """

  # The top-level permissions block.
  PERMISSIONS = "permissions"
  # The list of extra working directories inside the permissions block.
  ADDITIONAL_DIRECTORIES = "additionalDirectories"
  # The list of instruction-file paths a session leaves unloaded.
  CLAUDE_MD_EXCLUDES = "claudeMdExcludes"
  # The map of `<plugin>@<marketplace>` keys to whether the session loads that plugin.
  ENABLED_PLUGINS = "enabledPlugins"
  # Whether the session loads and writes Claude Code's own per-project memory.
  AUTO_MEMORY_ENABLED = "autoMemoryEnabled"
  # The map of environment variables the session runs with.
  ENV = "env"
  # The map of marketplace names to the marketplaces the settings declare.
  EXTRA_KNOWN_MARKETPLACES = "extraKnownMarketplaces"
  # Whether Claude Code updates a declared marketplace and its plugins on its own.
  AUTO_UPDATE = "autoUpdate"


# ----------------------------------------------------------------------------------------
class ProjectInstructionFile:
  """
  Paths, relative to a job's working directory, of the instruction files a project carries for sessions.

  Attributes:
    EXPERTS: The project's instructions written for expert jobs.
    ROOT: The project's instructions for the operator's sessions at the project root.
    DOT_CLAUDE: The project's instructions for the operator's sessions under `.claude/`.
    LOCAL: The operator's own untracked project instructions.
    AGENTS: The project's instructions for any coding agent at the project root, which Claude Code reads too.
    DOT_CLAUDE_AGENTS: The project's instructions for any coding agent under `.claude/`, which Claude Code reads too.
    OPERATOR: Every file a session loads the project's operator instructions from, in Claude Code's reading order.
  """

  # The project's instructions written for expert jobs.
  EXPERTS = ".claude/EXPERTS.md"
  # The project's instructions for the operator's sessions at the project root.
  ROOT = "CLAUDE.md"
  # The project's instructions for the operator's sessions under `.claude/`.
  DOT_CLAUDE = ".claude/CLAUDE.md"
  # The operator's own untracked project instructions.
  LOCAL = "CLAUDE.local.md"
  # The project's instructions for any coding agent at the project root, which Claude Code reads too.
  AGENTS = "AGENTS.md"
  # The project's instructions for any coding agent under `.claude/`, which Claude Code reads too.
  DOT_CLAUDE_AGENTS = ".claude/AGENTS.md"
  # Every file a session loads the project's operator instructions from, in Claude Code's reading order.
  OPERATOR = ( ROOT, DOT_CLAUDE, LOCAL, AGENTS, DOT_CLAUDE_AGENTS )


# ----------------------------------------------------------------------------------------
class RuntimeFile:
  """
  Repository-relative paths of daemon-owned files under the `.runtime/` directory.

  Attributes:
    SANDBOX_SETTINGS: The Claude Code settings file that confines expert spawns to the sandbox scope.
    PAUSE: The operator's local pause semaphore — while present, the daemon skips all work.
    CONSUMED_UNPUSHED: The ledger of jobs consumed since the last publish, one `expert/job_id` per line.
    CONSUMED_UNPUSHED_LOCK: The lock file serializing writers of the consumed-since-publish ledger.
    RATE_LIMIT_DEFERRED: The marker remembering which rate-limit window the pump last announced.
    QUEUE_BLOCKED: The marker remembering which dirty paths the pump last announced as holding the queue.
    RELOAD_PENDING: The request for the daemon to bring its supervisor unit current once no job of its own runs.
  """

  # The Claude Code settings file that confines expert spawns to the sandbox scope.
  SANDBOX_SETTINGS = ".runtime/sandbox.settings.json"
  # The operator's local pause semaphore — while present, the daemon skips all work.
  PAUSE = ".runtime/daemon.pause"
  # The ledger of jobs consumed since the last publish, one `expert/job_id` per line.
  CONSUMED_UNPUSHED = ".runtime/consumed-unpushed.log"
  # The lock file serializing writers of the consumed-since-publish ledger.
  CONSUMED_UNPUSHED_LOCK = ".runtime/consumed-unpushed.lock"
  # The marker remembering which rate-limit window the pump last announced.
  RATE_LIMIT_DEFERRED = ".runtime/rate-limit-deferred.json"
  # The marker remembering which dirty paths the pump last announced as holding the queue.
  QUEUE_BLOCKED = ".runtime/queue-blocked.json"
  # The request for the daemon to bring its supervisor unit current once no job of its own runs.
  RELOAD_PENDING = ".runtime/daemon-reload.pending"


# ----------------------------------------------------------------------------------------
class MigrationKey:
  """
  Frontmatter keys of a plugin migration step file — the closed vocabulary a step may carry.

  Attributes:
    SINCE: The plugin version the step was released in; empty until publication.
    SUPERSEDES: The numbers of earlier steps this step cancels.
    APPLIES_WHEN: The predicates that must all hold for the step to apply.
    WRITES: The repo-relative globs the step may create, change, or delete.
    WAKE: Whether the step's commit stays visible to the git watch routines; absent means hidden.
  """

  # The plugin version the step was released in; empty until publication.
  SINCE = "since"
  # The numbers of earlier steps this step cancels.
  SUPERSEDES = "supersedes"
  # The predicates that must all hold for the step to apply.
  APPLIES_WHEN = "applies_when"
  # The repo-relative globs the step may create, change, or delete.
  WRITES = "writes"
  # Whether the step's commit stays visible to the git watch routines; absent means hidden.
  WAKE = "wake"


# ----------------------------------------------------------------------------------------
class MigrationFile:
  """
  Locations of plugin migration steps and of the per-plugin migrated-version stamp.

  Attributes:
    DIR: The directory under a plugin root that holds its migration step files.
    STAMP: The repo-relative stamp file of one plugin, formatted with the plugin name.
  """

  # The directory under a plugin root that holds its migration step files.
  DIR = "migrations"
  # The repo-relative stamp file of one plugin, formatted with the plugin name.
  STAMP = ".state/lazy-core.migrated.{plugin}.json"


# ----------------------------------------------------------------------------------------
class SetupFile:
  """
  Locations of a plugin's record of releases that need setup and of a project's record of the last setup.

  Attributes:
    RELEASES: The file under a plugin root that lists its versions needing setup.
    STAMP: The repo-relative stamp file of one plugin, formatted with the plugin name.
  """

  # The file under a plugin root that lists its versions needing setup.
  RELEASES = ".claude-plugin/setup-releases.json"
  # The repo-relative stamp file of one plugin, formatted with the plugin name.
  STAMP = ".state/lazy-core.setup.{plugin}.json"


# ----------------------------------------------------------------------------------------
class SetupReleaseKey(StrEnum):
  """
  Keys the setup verbs share: the release record's own and those of the JSON documents they print.

  Attributes:
    TRACKED_FROM: The version before the first one the record covers.
    VERSIONS: The versions that need setup.
    NEEDS_SETUP: Whether the released version needs setup.
    REASONS: What decided the answer.
    PATH: A file path.
    WHY: Why a changed path counts.
    NOTE: The line for the release notes.
    STATUS: The outcome word of a call.
    ERROR: The outcome word of a refused call.
    REASON: Why a call was refused.
  """

  # The version before the first one the record covers.
  TRACKED_FROM = "tracked_from"
  # The versions that need setup.
  VERSIONS = "versions"
  # Whether the released version needs setup.
  NEEDS_SETUP = "needs_setup"
  # What decided the answer.
  REASONS = "reasons"
  # A file path.
  PATH = "path"
  # Why a changed path counts.
  WHY = "why"
  # The line for the release notes.
  NOTE = "note"
  # The outcome word of a call.
  STATUS = "status"
  # The outcome word of a refused call.
  ERROR = "error"
  # Why a call was refused.
  REASON = "reason"


# ----------------------------------------------------------------------------------------
class MigrationTerritory:
  """
  Consumer paths a migration step may write.

  The spec catalog root joins them at runtime, and the terms dictionaries join through the `{terms}` token.

  Attributes:
    PREFIXES: Repo-relative directory prefixes (ending in `/`), exact file paths, file paths at any depth
      (starting with `**/`), and directories at any depth (starting with `**/` and ending in `/`) of the territory.
    TERMS_TOKEN: The `writes` entry that stands for every terms dictionary and the documents it serves.
    ANY_DEPTH: The start of an entry that names a file path at any depth.
  """

  # Repo-relative directory prefixes (ending in `/`), exact file paths, file paths at any depth (starting with
  # `**/`), and directories at any depth (starting with `**/` and ending in `/`) of the territory; the bytecode
  # directories hold nothing but what Python rebuilds on its own.
  PREFIXES = ( ".claude/", ".logs/", "cli/", "docs/domains/", "docs/guidelines/", ".state/", "upstream/",
               "pilot/", "docs/structure.md", "pyproject.toml", "package.json", "tsconfig.json", ".obsidian.manifest.json",
               "project.toml", "**/project.toml", "**/.claude/lazy.settings.json", "**/__pycache__/" )
  # The start of an entry that names a file path at any depth.
  ANY_DEPTH = "**/"
  # The `writes` entry that stands for every terms dictionary and the documents it serves.
  TERMS_TOKEN = "{terms}"


# ----------------------------------------------------------------------------------------
class RuntimeGcKind:
  """
  Kinds of garbage the runtime sweep removes, as named in its summary and journal.

  Attributes:
    EXPIRED_JOB: A job bundle past its retention window.
    MISPLACED_JOB: A job bundle sitting directly in the queue root, outside any expert folder.
    OWNERLESS_RUNTIME_FILE: A file in the runtime directory that neither core nor a plugin owns.
  """

  # A job bundle past its retention window.
  EXPIRED_JOB = "expired_job"
  # A job bundle sitting directly in the queue root, outside any expert folder.
  MISPLACED_JOB = "misplaced_job"
  # A file in the runtime directory that neither core nor a plugin owns.
  OWNERLESS_RUNTIME_FILE = "ownerless_runtime_file"


# ----------------------------------------------------------------------------------------
class RuntimeGcKey:
  """
  Keys of the runtime sweep's summary and of its deletion journal lines.

  Attributes:
    DRY_RUN: Whether the sweep only reported what it would remove.
    REMOVED: The removed paths, grouped by garbage kind.
    STUCK_QUEUED: The queued jobs nobody claimed within the staleness age.
    ERRORS: The deletions that failed and the journal records that were lost.
    KIND: The garbage kind of a journal line, a failed deletion, or a lost journal record.
    PATH: The repository-relative path of a journal line or a failed deletion, or the journal path of a lost record.
    ERROR: The error text of a failed deletion or a lost journal record.
    TS: The UTC time of a journal line.
  """

  # Whether the sweep only reported what it would remove.
  DRY_RUN = "dry_run"
  # The removed paths, grouped by garbage kind.
  REMOVED = "removed"
  # The queued jobs nobody claimed within the staleness age.
  STUCK_QUEUED = "stuck_queued"
  # The deletions that failed and the journal records that were lost.
  ERRORS = "errors"
  # The garbage kind of a journal line, a failed deletion, or a lost journal record.
  KIND = "kind"
  # The repository-relative path of a journal line or a failed deletion, or the journal path of a lost record.
  PATH = "path"
  # The error text of a failed deletion or a lost journal record.
  ERROR = "error"
  # The UTC time of a journal line.
  TS = "ts"


# ----------------------------------------------------------------------------------------
class SandboxKey:
  """
  Field names inside the daemon-owned sandbox settings file.

  Attributes:
    SANDBOX: The top-level block that confines an expert spawn.
    ENABLED: The switch that turns the confinement on.
    ALLOW_UNSANDBOXED: The switch that lets a blocked command be retried outside the confinement.
    FILESYSTEM: The block holding the path allowlists.
    ALLOW_READ: The allowlist of paths a confined spawn may read.
    ALLOW_WRITE: The allowlist of paths a confined spawn may write.
    DENY_WRITE: The list of paths a confined spawn may never write, even inside a writable path.
    EXCLUDED_COMMANDS: The command patterns whose calls run outside the confinement.
  """

  # The top-level block that confines an expert spawn.
  SANDBOX = "sandbox"
  # The switch that turns the confinement on.
  ENABLED = "enabled"
  # The switch that lets a blocked command be retried outside the confinement.
  ALLOW_UNSANDBOXED = "allowUnsandboxedCommands"
  # The block holding the path allowlists.
  FILESYSTEM = "filesystem"
  # The allowlist of paths a confined spawn may read.
  ALLOW_READ = "allowRead"
  # The allowlist of paths a confined spawn may write.
  ALLOW_WRITE = "allowWrite"
  # The list of paths a confined spawn may never write, even inside a writable path.
  DENY_WRITE = "denyWrite"
  # The command patterns whose calls run outside the confinement.
  EXCLUDED_COMMANDS = "excludedCommands"


# ----------------------------------------------------------------------------------------
class LiveSessionKey:
  """
  Field names of the `live_session` settings section.

  Attributes:
    ENABLED: The operator's consent to start live sessions outside the sandbox of a job.
    PLUGINS: The plugins a session loads.
    NETWORK: The block holding the reachable hosts.
    ALLOWED_DOMAINS: The hosts a session may reach.
    ALLOW_LOCAL_BINDING: The switch that lets a session's commands listen on local ports.
    FILESYSTEM: The block holding the path lists.
    ALLOW_READ: The paths a session may read besides its repository and plugins.
    ALLOW_WRITE: The paths a session may write besides its repository.
    DENY_READ: The places with keys and logins a session never reads.
    KEY_ENV: The variable a session finds the path of its key file in.
    REPO_MARK: The mark a repository must carry to be accepted.
    MARK_FILE: The JSON file of the repository that holds the mark.
    MARK_KEY: The key of that file that must be true.
  """

  # The operator's consent to start live sessions outside the sandbox of a job.
  ENABLED = "enabled"
  # The plugins a session loads.
  PLUGINS = "plugins"
  # The block holding the reachable hosts.
  NETWORK = "network"
  # The hosts a session may reach.
  ALLOWED_DOMAINS = "allowedDomains"
  # The switch that lets a session's commands listen on local ports.
  ALLOW_LOCAL_BINDING = "allowLocalBinding"
  # The block holding the path lists.
  FILESYSTEM = "filesystem"
  # The paths a session may read besides its repository and plugins.
  ALLOW_READ = "allowRead"
  # The paths a session may write besides its repository.
  ALLOW_WRITE = "allowWrite"
  # The places with keys and logins a session never reads.
  DENY_READ = "denyRead"
  # The variable a session finds the path of its key file in.
  KEY_ENV = "key_env"
  # The mark a repository must carry to be accepted.
  REPO_MARK = "repo_mark"
  # The JSON file of the repository that holds the mark.
  MARK_FILE = "file"
  # The key of that file that must be true.
  MARK_KEY = "key"


# ----------------------------------------------------------------------------------------
class LiveSessionFile:
  """
  Home-relative locations of the live session launcher and of its working folders.

  Attributes:
    LAUNCHER_DIR: The folder install puts the launcher in.
    LAUNCHER: The launcher's file name.
    LOCATOR: The plugin locator the launcher imports, placed beside it.
    STATE_DIR: The folder that holds the configuration folder of each running session.
  """

  # The folder install puts the launcher in.
  LAUNCHER_DIR = ".local/share/lazycortex"
  # The launcher's file name.
  LAUNCHER = "lazy-live-session"
  # The plugin locator the launcher imports, placed beside it.
  LOCATOR = "plugin_locator.py"
  # The folder that holds the configuration folder of each running session.
  STATE_DIR = ".local/state/lazycortex/live-session"


# ----------------------------------------------------------------------------------------
class SandboxSyncKey:
  """
  Field names in the result of a sandbox-allowlist sync or audit.

  Attributes:
    PATH: Absolute location of the sandbox settings file the result describes.
    PRESENT: Whether that file existed before the call.
    ENABLED: The confinement switch as recorded in the file, or null when unrecorded.
    ALLOW_UNSANDBOXED: The unsandboxed-retry switch as recorded in the file, or null when unrecorded.
    ADDED_READ: Read-allowlist entries the rebuilt file grants and the previous file did not.
    ADDED_WRITE: Write-allowlist entries the rebuilt file grants and the previous file did not.
    REMOVED_READ: Read-allowlist entries the previous file recorded and the rebuild dropped.
    REMOVED_WRITE: Write-allowlist entries the previous file recorded and the rebuild dropped.
    MISSING_READ: Read locations a rebuild would grant that the file does not record.
    MISSING_WRITE: Write locations a rebuild would grant that the file does not record.
    DRIFT: Dotted sandbox keys on which the settings' declaration and the file disagree; an undeclared
      switch is never drift.
    CLOSED_LINKS: Links and declared directories that open nothing to jobs, one `ClosedLinkKey` record each.
    CHANGED: Whether the sync rewrote the file.
  """

  # Absolute location of the sandbox settings file the result describes.
  PATH = "path"
  # Whether that file existed before the call.
  PRESENT = "present"
  # The confinement switch as recorded in the file, or null when unrecorded.
  ENABLED = "enabled"
  # The unsandboxed-retry switch as recorded in the file, or null when unrecorded.
  ALLOW_UNSANDBOXED = "allow_unsandboxed"
  # Read-allowlist entries the rebuilt file grants and the previous file did not.
  ADDED_READ = "added_read"
  # Write-allowlist entries the rebuilt file grants and the previous file did not.
  ADDED_WRITE = "added_write"
  # Read-allowlist entries the previous file recorded and the rebuild dropped.
  REMOVED_READ = "removed_read"
  # Write-allowlist entries the previous file recorded and the rebuild dropped.
  REMOVED_WRITE = "removed_write"
  # Read locations a rebuild would grant that the file does not record.
  MISSING_READ = "missing_read"
  # Write locations a rebuild would grant that the file does not record.
  MISSING_WRITE = "missing_write"
  # Dotted sandbox keys on which the settings' declaration and the file disagree; an undeclared switch is never
  # drift.
  DRIFT = "drift"
  # Links and declared directories that open nothing to jobs, one `ClosedLinkKey` record each.
  CLOSED_LINKS = "closed_links"
  # Whether the sync rewrote the file.
  CHANGED = "changed"


# ----------------------------------------------------------------------------------------
class ClosedLinkKey:
  """
  Keys in the record of one link or declared directory that opens nothing to jobs.

  Attributes:
    PATH: Absolute path of the link, of the declared slot or of the refused place.
    TARGET: Absolute resolved place it leads to.
    KIND: The kind token from `ClosedLinkKind`.
    REMEDY: What the operator does to open the place.
  """

  # Absolute path of the link, of the declared slot, or of the refused place.
  PATH = "path"
  # Absolute resolved place it leads to.
  TARGET = "target"
  # The kind token from `ClosedLinkKind`.
  KIND = "kind"
  # What the operator does to open the place.
  REMEDY = "remedy"


# ----------------------------------------------------------------------------------------
class ClosedLinkKind:
  """
  Closed-set kinds of a place that opens nothing to jobs.

  Attributes:
    EXTERNAL_DIR: A declared external directory the operator has not confirmed.
    NAMED_LINK: A granted place whose own position, or the way to it, holds a link a job could have made.
    LINK: Any other link directly inside a granted place that leads outside the grants.
  """

  # A declared external directory the operator has not confirmed.
  EXTERNAL_DIR = "external_dir"
  # A granted place whose own position, or the way to it, holds a link a job could have made.
  NAMED_LINK = "named_link"
  # Any other link directly inside a granted place that leads outside the grants.
  LINK = "link"


# ----------------------------------------------------------------------------------------
class JobArtifact:
  """
  Filenames the runtime writes inside a job bundle directory over the job's attempts.

  Attributes:
    DEAD_JSON: The forensic payload describing a job marked dead.
    DIAGNOSIS_JSON: The doctor's diagnosis written when a job is permanently failed.
    ATTEMPTS: The cumulative attempt-counter file.
    TRANSIENT_ERRORS: The transient-error counter file the retry budget is judged against.
    SPEND_LIMIT_STOPS: The counter file of the job's sessions stopped at their spend limit.
    TIME_LIMIT_STOPS: The counter file of the job's sessions stopped at their time limit.
    SPEND_PARTIAL: The usage frames of the running session of a job on a counted account, kept until they are written
      to the account's ledger.
    SPEND_UNRECORDED: The usage frames of an abandoned session that could not be written to the ledger.
    TRANSCRIPT: The captured stream-json transcript of the expert spawn.
    ERROR_JSON: The per-attempt rejection payload fed back into the next attempt's prompt.
    CLAIM_HEAD:
      The commit the work tree stood at when the pump claimed the job — the tree its
      declared inputs were checked against. A consumer deciding whether the job already
      saw a given commit compares against this, never against the claim's wall-clock time.
    CLAIM_BRANCH_ORIGIN: The record, written at an isolated job's first attempt, of whether its branch existed before
      that attempt; every later attempt reads it instead of judging the branch afresh.
    CLAIM_BRANCH_TIP: The record, written at an isolated job's first attempt, of the commit its branch stood at once
      base was merged in; every later attempt judges the job's own commits against it.
    REPORTED_COMMITS: The hashes of the forbidden commits already reported for the job, one per line.
    HOLD: The record of a queued job that waits for its expert's agent: the job it was reported for and the reason.
    PUBLISH_HELD: The marker that the job's still-running spawn was named in the ledger as holding the publish.
    SPAWNS_GONE: The marker whose time records when no spawn of the orphaned job was proven left running.
    CLAIM_OVERLAPS: The barred orphans of the job's identity whose spawn still ran when the job was claimed.
    WORKTREE_LEFTOVER: The name template of the patch that keeps the uncommitted work an isolated job's earlier
      session left in its worktree; `attempt` is the number of the job's earlier claims.
    TRANSIENT_RESPONSE: The name template under which a claim keeps the transient-error response an earlier attempt
      left; `attempt` is the number of the job's earlier claims.
    SPAWN_SETTINGS: The Claude Code settings file the pump writes before each spawn of the job and names on its
      command line.
    SPAWN_PROMPT: The system-prompt file the pump writes before each spawn of a job whose project carries expert
      instructions: the runtime contract followed by those instructions.
  """

  # The forensic payload describing a job marked dead.
  DEAD_JSON = "dead.json"
  # The doctor's diagnosis written when a job is permanently failed.
  DIAGNOSIS_JSON = "diagnosis.json"
  # The cumulative attempt-counter file.
  ATTEMPTS = "attempts"
  # The transient-error counter file the retry budget is judged against.
  TRANSIENT_ERRORS = "transient_errors"
  # The counter file of the job's sessions stopped at their spend limit.
  SPEND_LIMIT_STOPS = "spend_limit_stops"
  # The usage frames of the running session of a job on a counted account.
  SPEND_PARTIAL = "spend.partial.jsonl"
  # The usage frames of an abandoned session that could not be written to the account's ledger.
  SPEND_UNRECORDED = "spend.unrecorded.jsonl"
  # The counter file of the job's sessions stopped at their time limit.
  TIME_LIMIT_STOPS = "time_limit_stops"
  # The captured stream-json transcript of the expert spawn.
  TRANSCRIPT = "transcript.jsonl"
  # The per-attempt rejection payload fed back into the next attempt's prompt.
  ERROR_JSON = "error.json"
  # The commit the work tree stood at when the pump claimed the job — the tree its declared inputs were checked
  # against. A consumer deciding whether the job already saw a given commit compares against this, never against
  # the claim's wall-clock time.
  CLAIM_HEAD = "claim_head"
  # The record, written at an isolated job's first attempt, of whether its branch existed before that attempt; every
  # later attempt reads it instead of judging the branch afresh.
  CLAIM_BRANCH_ORIGIN = "claim_branch_origin"
  # The record, written at an isolated job's first attempt, of the commit its branch stood at once base was merged
  # in; every later attempt judges the job's own commits against it.
  CLAIM_BRANCH_TIP = "claim_branch_tip"
  # The hashes of the forbidden commits already reported for the job, one per line.
  REPORTED_COMMITS = "reported_commits"
  # The record of a queued job that waits for its expert's agent: the job it was reported for and the reason.
  HOLD = "hold.json"
  # The marker that the job's still-running spawn was named in the ledger as holding the publish.
  PUBLISH_HELD = "publish_held"
  # The marker whose time records when no spawn of the orphaned job was proven left running.
  SPAWNS_GONE = "spawns_gone"
  # The barred orphans of the job's identity whose spawn still ran when the job was claimed.
  CLAIM_OVERLAPS = "claim_overlaps"
  # The name template of the patch that keeps the uncommitted work an isolated job's earlier session left in its
  # worktree; `attempt` is the number of the job's earlier claims.
  WORKTREE_LEFTOVER = "worktree-leftover-{attempt}.patch"
  # The name template under which a claim keeps the transient-error response an earlier attempt left; `attempt` is
  # the number of the job's earlier claims.
  TRANSIENT_RESPONSE = "response.transient-{attempt}.json"
  # The Claude Code settings file the pump writes before each spawn of the job and names on its command line.
  SPAWN_SETTINGS = "spawn.settings.json"
  # The system-prompt file the pump writes before each spawn of a job whose project carries expert instructions: the
  # runtime contract followed by those instructions.
  SPAWN_PROMPT = "spawn.prompt.md"


# ----------------------------------------------------------------------------------------
class JobIODir:
  """
  Auxiliary work-file subdirectory names inside a job bundle directory.

  Attributes:
    SOURCE: The read-only input files the expert consumes.
    CONTEXT: The optional supplementary context files.
    RESULT: The directory the expert writes its output files into.
    GUIDELINES: The pieces the job's guidelines are cut into, with their table of contents.
  """

  # The read-only input files the expert consumes.
  SOURCE = "source"
  # The optional supplementary context files.
  CONTEXT = "context"
  # The directory the expert writes its output files into.
  RESULT = "result"
  # The pieces the job's guidelines are cut into, with their table of contents.
  GUIDELINES = "guidelines"


# ----------------------------------------------------------------------------------------
class JobRequestKey:
  """
  Reserved keys the runtime injects into a job's `request.json` payload.

  Attributes:
    DEDUP_KEY: The optional dedup marker that suppresses duplicate dispatches.
    DEDUP_FINGERPRINT: The optional identity token of the artifact behind the dedup key at dispatch time.
    BRANCH: The job-scoped branch name a `workspace: branch` expert's spawn runs on; a caller
      dispatching a continuation job passes back the value read off the original dispatch so the
      continuation lands on the same branch instead of a fresh one.
    BRANCH_FROM: The branch a fresh job branch forks off instead of the base; ignored when the job branch
      already exists.
    INPUTS: The list of links to the job's inputs, written at dispatch and read by the pump when it claims
      the job.
    GUIDELINES: The guideline files the caller names; a queued job's request keeps only those that stay whole.
  """

  # The optional dedup marker that suppresses duplicate dispatches.
  DEDUP_KEY = "_dedup_key"
  # The optional identity token of the artifact behind the dedup key at dispatch time.
  DEDUP_FINGERPRINT = "_dedup_fingerprint"
  # The job-scoped branch name a `workspace: branch` expert's spawn runs on; a caller dispatching a continuation job
  # passes back the value read off the original dispatch so the continuation lands on the same branch instead of a
  # fresh one.
  BRANCH = "branch"
  # The branch a fresh job branch forks off instead of the base; ignored when the job branch already exists.
  BRANCH_FROM = "branch_from"
  # The list of links to the job's input, written at dispatch and read by the pump when it claims the job.
  INPUTS = "_inputs"
  # The guideline files the caller names; a queued job's request keeps only those that stay whole.
  GUIDELINES = "guidelines"


# ----------------------------------------------------------------------------------------
class JobInputKey:
  """
  Keys in one input link of the list a job's `request.json` carries.

  Attributes:
    KIND: The kind of input the link names.
    REF: The protocol reference of a protocol link.
    PATH: The path of a source or context link.
    EMBED: The mark that the pump puts the file's text into the expert's first message.
    OPTIONAL: The mark that a path missing at claim is skipped rather than failing the job.
    COMMAND: The `[<plugin>, *args]` command whose output the pump writes to the link's path at claim.
    INLINE: The mark that the link names a file of the job directory written at dispatch.
    TEXT: The text of an inline entry a dispatcher names as an object in order to mark it.
  """

  # The kind of input a link names.
  KIND = "kind"
  # The protocol reference of a protocol link.
  REF = "ref"
  # The path of a source or context link.
  PATH = "path"
  # The mark that the pump puts the file's text into the expert's first message.
  EMBED = "embed"
  # The mark that a path missing at claim is skipped rather than failing the job.
  OPTIONAL = "optional"
  # The `[<plugin>, *args]` command whose output the pump writes to the link's path at claim.
  COMMAND = "command"
  # The mark that the link names a file of the job directory written at dispatch.
  INLINE = "inline"
  # The text of an inline entry a dispatcher names as an object in order to mark it.
  TEXT = "text"


# ----------------------------------------------------------------------------------------
class JobInputKind:
  """
  Kinds of input a job's link can name.

  Attributes:
    PROTOCOL: A protocol the job works by.
    ASPECT: An aspect of the expert; added by the pump at claim, never written into a request.
    SOURCE: A source input of the job.
    CONTEXT: A context input of the job.
    GUIDELINES: The table of contents of the job's guidelines.
  """

  # A protocol the job works by.
  PROTOCOL = "protocol"
  # An aspect of the expert; added by the pump at claim, never written into a request.
  ASPECT = "aspect"
  # A source input of the job.
  SOURCE = "source"
  # A context input of the job.
  CONTEXT = "context"
  # The table of contents of the job's guidelines.
  GUIDELINES = "guidelines"


# ----------------------------------------------------------------------------------------
class JobResponseKey:
  """
  Keys in a job's `response.json` outcome payload.

  Attributes:
    OUTCOME: The terminal outcome discriminator the expert writes.
    ERROR: The error sub-object present when the outcome is an error.
    CATEGORY: The error category label inside the error sub-object.
    MESSAGE: The human-readable error message inside the error sub-object.
  """

  # The terminal outcome discriminator the expert writes.
  OUTCOME = "outcome"
  # The error sub-object present when the outcome is an error.
  ERROR = "error"
  # The error category label inside the error sub-object.
  CATEGORY = "category"
  # The human-readable error message inside the error sub-object.
  MESSAGE = "message"


# ----------------------------------------------------------------------------------------
class JobErrorCategory:
  """
  `category` value tokens the pump writes inside a job error payload.

  Attributes:
    LOGICAL: A config-level fault the pump can attribute deterministically.
    TRANSIENT: A spawn-level fault that may succeed on a later retry.
    UNCOMMITTED_CHANGES: A clean exit that left the working tree dirty.
    SANDBOX_DENIED: A run in which the sandbox refused a write of a plugin's check or test command; the job is
      blocked, never retried.
  """

  # A config-level fault the pump can attribute deterministically.
  LOGICAL = "logical"
  # A spawn-level fault that may succeed on a later retry.
  TRANSIENT = "transient"
  # A clean exit that left the working tree dirty.
  UNCOMMITTED_CHANGES = "uncommitted_changes"
  # A run in which the sandbox refused a write of a plugin's check or test command; the job is blocked, never
  # retried.
  SANDBOX_DENIED = "sandbox_denied"


# ----------------------------------------------------------------------------------------
class JobOutcome:
  """
  `outcome` value tokens compared against a `response.json` payload.

  Attributes:
    ERROR: The outcome value marking a job that failed.
    DEFERRED: The outcome value marking work the expert deliberately left undone with its
      input untouched, so a consumer must neither drain the input nor treat it as failed.
  """

  # Domain(runtime.protocols):
  # # Deferred work outcome
  # A finished unit of work may report its outcome as deferred instead of done or failed: the
  # work was deliberately left undone for this round, and whatever it was asked to act on is
  # left exactly as it found it. A deferred outcome is never a failure, and its input must never
  # be treated as consumed — a caller that would otherwise drain or archive the input on
  # completion must recognise deferred as a distinct case that keeps the input live for a later
  # attempt.

  # The outcome value marking a job that failed.
  ERROR = "error"
  # The outcome value marking work the expert deliberately left undone with its input untouched, so a consumer must
  # neither drain the input nor treat it as failed.
  DEFERRED = "deferred"


# ----------------------------------------------------------------------------------------
class JobLogOutcome:
  """
  `outcome` value tokens in the pump's per-attempt job log records.

  Attributes:
    DONE: The attempt finished the job without an error outcome.
    FAILED: The attempt finished the job with an error outcome.
    DEFERRED: The attempt deliberately left the work undone with its input untouched.
    DEAD: The job was marked dead by the dead-job detector.
    ERROR: The attempt failed transiently or logically; the job stays queued for retry.
    CANCELLED: The job was cancelled, at claim or while it ran; the job-attempt metrics leave it out.
  """

  # The attempt finished the job without an error outcome.
  DONE = "done"
  # The attempt finished the job with an error outcome.
  FAILED = "failed"
  # The attempt deliberately left the work undone with its input untouched.
  DEFERRED = "deferred"
  # The job was marked dead by the dead-job detector.
  DEAD = "dead"
  # The attempt failed transiently or logically; the job stays queued for retry.
  ERROR = "error"
  # The job was cancelled, at claim or while it ran; the job-attempt metrics leave it out.
  CANCELLED = "cancelled"


# ----------------------------------------------------------------------------------------
class JobCollectKey:
  """
  Keys in the descriptor dicts that job-collect and job-list return.

  Attributes:
    STATUS: The job's classified lifecycle status.
    RESPONSE: The parsed `response.json` payload carried on a finished job.
    EXPERT: The owning expert name.
    JOB_ID: The job identifier within the expert's queue.
    DEDUP_FINGERPRINT: The dedup fingerprint carried on a reconcilable finished-job entry.
    PATH: The absolute job-directory path.
    DEDUP_KEY: The dedup key carried on a reconcilable finished-job entry.
    CATEGORY: The error category of a failed finished-job entry, absent on a success.
    AGE_SEC: Seconds elapsed since the entry's bundle finished.
    MESSAGE: The error message of a failed finished-job entry, `None` when the response carries none.
    OUTCOME: The outcome tokens of a finished-job entry, in the order the response declares them.
    BLOCKED_BY: The reason a queued job is not being served, absent when nothing holds it.
    PARALLEL: The object the job was queued with that lets it run beside another one, absent on an ordinary job.
    WARNINGS: What a dispatch could not do for the job it queued, absent when there is nothing to tell.
  """

  # The job's classified lifecycle status.
  STATUS = "status"
  # The parsed `response.json` payload carried on a finished job.
  RESPONSE = "response"
  # The owning expert name.
  EXPERT = "expert"
  # The job identifier within the expert's queue.
  JOB_ID = "job_id"
  # The dedup fingerprint carried on a reconcilable finished-job entry.
  DEDUP_FINGERPRINT = "dedup_fingerprint"
  # The absolute job-directory path.
  PATH = "path"
  # The dedup key carried on a reconcilable finished-job entry.
  DEDUP_KEY = "dedup_key"
  # The error category of a failed finished-job entry, absent on a success.
  CATEGORY = "category"
  # Seconds elapsed since the entry's bundle finished.
  AGE_SEC = "age_sec"
  # The error message of a failed finished-job entry, `None` when the response carries none.
  MESSAGE = "message"
  # The outcome tokens of a finished-job entry, in the order the response declares them.
  OUTCOME = "outcome"
  # The reason a queued job is not being served, absent when nothing holds it.
  BLOCKED_BY = "blocked_by"
  # The object the job was queued with that lets it run beside another one, absent on an ordinary job.
  PARALLEL = "parallel"
  # What a dispatch could not do for the job it queued, absent when there is nothing to tell.
  WARNINGS = "warnings"


# ----------------------------------------------------------------------------------------
class JobStatus:
  """
  Classified lifecycle status value tokens for a job bundle.

  Attributes:
    MISSING: The bundle directory does not exist.
    PENDING: The pump has not produced a terminal marker yet.
    QUEUED: The bundle is READY but not yet claimed (no PID).
    ACTIVE: The bundle is READY and claimed (PID present).
    DONE: The bundle finished without an error outcome.
    FAILED: The bundle finished with an error outcome.
    DEFERRED: The bundle finished with the reserved deferred outcome — work postponed, input untouched.
    DEAD: The bundle carries a DEAD marker.
    CANCELLED: The bundle carries a CANCELLED marker — cancelled by the operator.
    ALREADY_QUEUED: Dispatch result token — a live bundle already owns the dedup key.
  """

  # The bundle directory does not exist.
  MISSING = "missing"
  # The pump has not produced a terminal marker yet.
  PENDING = "pending"
  # The bundle is READY but not yet claimed (no PID).
  QUEUED = "queued"
  # The bundle is READY and claimed (PID present).
  ACTIVE = "active"
  # The bundle finished without an error outcome.
  DONE = "done"
  # The bundle finished with an error outcome.
  FAILED = "failed"
  # The bundle finished with the reserved deferred outcome — work postponed, input untouched.
  DEFERRED = "deferred"
  # The bundle carries a DEAD marker.
  DEAD = "dead"
  # The bundle carries a CANCELLED marker — cancelled by the operator.
  CANCELLED = "cancelled"
  # Dispatch result token — a live bundle already owns the dedup key.
  ALREADY_QUEUED = "already-queued"


# ----------------------------------------------------------------------------------------
class TickResultKey:
  """
  Keys in a routine-tick result dict the daemon logs.

  Attributes:
    NAME: The routine name the tick ran for.
    EXIT: The tick exit code (`0` success, non-zero failure).
    DURATION_SEC: The wall-clock duration of the tick in seconds.
    NOTE: An optional non-error status note.
    ERROR: The failure message present when the tick failed.
    DISPATCHED_COUNT: The number of items the tick actually dispatched; absent when the
      routine type does not report one.
    DISCARDED_TIP: The full hash of the local tip a sync step is about to discard.
    DISCARDED_COMMITS: The commits a sync step is about to discard, one object per commit.
    RESTORE_COMMAND: The git command that brings the discarded commits back on a branch of their own.
  """

  # The routine name the tick ran for.
  NAME = "name"
  # The tick exit code (`0` success, non-zero failure).
  EXIT = "exit"
  # The wall-clock duration of the tick in seconds.
  DURATION_SEC = "duration_sec"
  # An optional non-error status note.
  NOTE = "note"
  # The failure message present when the tick failed.
  ERROR = "error"
  # The number of items the tick actually dispatched; absent when the routine type does not report one.
  DISPATCHED_COUNT = "dispatched_count"
  # The full hash of the local tip a sync step is about to discard.
  DISCARDED_TIP = "discarded_tip"
  # The commits a sync step is about to discard, one object per commit.
  DISCARDED_COMMITS = "discarded_commits"
  # The git command that brings the discarded commits back on a branch of their own.
  RESTORE_COMMAND = "restore_command"


# ----------------------------------------------------------------------------------------
class DiscardedCommitKey:
  """
  Keys of one commit in the journal record of a discard.

  Attributes:
    SHA: The full commit hash.
    AUTHOR: The author name.
    SUBJECT: The first line of the commit message.
  """

  # The full commit hash.
  SHA = "sha"
  # The author name.
  AUTHOR = "author"
  # The first line of the commit message.
  SUBJECT = "subject"


# ----------------------------------------------------------------------------------------
class MetricStateKey:
  """
  Keys in the metrics module's process-local registry dict.

  Attributes:
    INITIALIZED: Whether `init` has run.
    REPO: The repo label captured at init.
    VERSION: The plugin version captured at init.
    DAEMON_NAME: The daemon identifier captured at init.
    LOCK: The threading lock guarding metric mutations.
    TICKS: The routine-tick counter instrument.
    RUNS: The non-idle-run counter instrument.
    ERRORS: The routine-error counter instrument.
    TOKENS: The token-consumption counter instrument.
    DURATION: The tick-duration histogram instrument.
    LAST_TICK: The last-tick-timestamp gauge instrument.
    QUEUE_DEPTH: The expert-queue-depth gauge instrument.
    UP: The endpoint-up gauge instrument.
    DAEMON_HALTED: The daemon-halted gauge instrument.
    DAEMON_PAUSED: The operator-pause gauge instrument.
    BUILD_INFO: The build-info gauge instrument.
    HALT_COUNT: The cumulative-halt counter instrument.
    DIRTY_TREE: The dirty-working-tree silent-skip gauge instrument.
    RATE_LIMIT_DEFERRED: The gauge of the pump deferring the queue until a rate-limit window reopens.
    PROVIDER_SPENT: The gauge of the spent percent of each usage window per provider.
    PROVIDER_STOPPED: The gauge of the providers whose jobs wait.
    EXPERT_JOBS: The expert-job-attempt counter instrument.
    EXPERT_JOB_DURATION: The expert-job-attempt duration histogram instrument.
    INCIDENTS: The error-ledger incident counter instrument.
    OPEN_INCIDENTS: The gauge of not-yet-closed error-ledger incidents per group.
    OPEN_INCIDENTS_LAST: The gauge of the newest event time of each not-yet-closed incident group.
    CRITICAL_INCIDENTS: The gauge of the opening time of each not-yet-closed critical incident.
    OPEN_INCIDENTS_STAMP: The file identity of the error ledger the open-incident gauges were last folded from.
    TOKEN_OFFSET: The byte offset into the token log read so far.
    JOBS_OFFSET: The byte offset into the job log read so far.
    INCIDENTS_OFFSET: The byte offset into the error-ledger journal read so far.
    SERVER: The WSGI server object.
    SERVER_THREAD: The server's background thread.
  """

  # Whether `init` has run.
  INITIALIZED = "initialized"
  # The repo label captured at init.
  REPO = "repo"
  # The plugin version captured at init.
  VERSION = "version"
  # The daemon identifier captured at init.
  DAEMON_NAME = "daemon_name"
  # The threading lock guarding metric mutations.
  LOCK = "lock"
  # The routine-tick counter instrument.
  TICKS = "ticks"
  # The non-idle-run counter instrument.
  RUNS = "runs"
  # The routine-error counter instrument.
  ERRORS = "errors"
  # The token-consumption counter instrument.
  TOKENS = "tokens"
  # The tick-duration histogram instrument.
  DURATION = "duration"
  # The last-tick-timestamp gauge instrument.
  LAST_TICK = "last_tick"
  # The expert-queue-depth gauge instrument.
  QUEUE_DEPTH = "queue_depth"
  # The endpoint-up gauge instrument.
  UP = "up"
  # The daemon-halted gauge instrument.
  DAEMON_HALTED = "daemon_halted"
  # The operator-pause gauge instrument.
  DAEMON_PAUSED = "daemon_paused"
  # The build-info gauge instrument.
  BUILD_INFO = "build_info"
  # The cumulative-halt counter instrument.
  HALT_COUNT = "halt_count"
  # The dirty-working-tree silent-skip gauge instrument.
  DIRTY_TREE = "dirty_tree"
  # The gauge of the pump deferring the queue until a rate-limit window reopens.
  RATE_LIMIT_DEFERRED = "rate_limit_deferred"
  # The gauge of the spent percent of each usage window per provider.
  PROVIDER_SPENT = "provider_spent"
  # The gauge of the providers whose jobs wait.
  PROVIDER_STOPPED = "provider_stopped"
  # The expert-job-attempt counter instrument.
  EXPERT_JOBS = "expert_jobs"
  # The expert-job-attempt duration histogram instrument.
  EXPERT_JOB_DURATION = "expert_job_duration"
  # The error-ledger incident counter instrument.
  INCIDENTS = "incidents"
  # The gauge of not-yet-closed error-ledger incidents per group.
  OPEN_INCIDENTS = "open_incidents"
  # The gauge of the newest event time of each not-yet-closed incident group.
  OPEN_INCIDENTS_LAST = "open_incidents_last"
  # The gauge of the opening time of each not-yet-closed critical incident.
  CRITICAL_INCIDENTS = "critical_incidents"
  # The file identity of the error ledger the open-incident gauges were last folded from.
  OPEN_INCIDENTS_STAMP = "open_incidents_stamp"
  # The byte offset into the token log read so far.
  TOKEN_OFFSET = "token_offset"
  # The byte offset into the job log read so far.
  JOBS_OFFSET = "jobs_offset"
  # The byte offset into the error-ledger journal read so far.
  INCIDENTS_OFFSET = "incidents_offset"
  # The WSGI server object.
  SERVER = "server"
  # The server's background thread.
  SERVER_THREAD = "server_thread"


# ----------------------------------------------------------------------------------------
class MetricLabel:
  """
  Prometheus label names attached to runtime metric samples.

  These are the external metric-label vocabulary, distinct from any internal
  dict key that happens to share a spelling (e.g. a `repo` config key).

  Attributes:
    REPO: The repository label.
    ROUTINE: The routine-name label.
    STATUS: The tick-status label.
    REASON: The error-reason label.
    EXPERT: The expert-name label.
    OUTCOME: The job-attempt outcome label.
    MODEL: The model-tier label.
    KIND: The token-kind label, reused for the incident-kind label.
    CAUSE: The incident-cause label.
    VERSION: The plugin-version label.
    DAEMON_NAME: The daemon-identifier label.
    PROVIDER: The provider-name label.
    WINDOW: The usage-window label.
  """

  # The repository label.
  REPO = "repo"
  # The routine-name label.
  ROUTINE = "routine"
  # The tick-status label.
  STATUS = "status"
  # The error-reason label.
  REASON = "reason"
  # The expert-name label.
  EXPERT = "expert"
  # The job-attempt outcome label.
  OUTCOME = "outcome"
  # The model-tier label.
  MODEL = "model"
  # The token-kind label, reused for the incident-kind label.
  KIND = "kind"
  # The incident-cause label.
  CAUSE = "cause"
  # The plugin-version label.
  VERSION = "version"
  # The daemon-identifier label.
  DAEMON_NAME = "daemon_name"
  # The provider-name label.
  PROVIDER = "provider"
  # The usage-window label.
  WINDOW = "window"


# ----------------------------------------------------------------------------------------
class ExternalDirsKey:
  """
  Keys in the `external_dirs` section across both settings layers.

  Attributes:
    PATHS: The tracked list of repo-relative paths that live outside the repository.
    ROOT: The local-overlay absolute path the declared paths point at.
    DECLINED: The local-overlay flag recording that the operator declined to configure a source.
    CONFIRMED: The local-overlay list of declared paths the operator opened to jobs.
  """

  # The tracked list of repo-relative paths that live outside the repository.
  PATHS = "paths"
  # The local-overlay absolute path the declared paths point at.
  ROOT = "root"
  # The local-overlay flag recording that the operator declined to configure a source.
  DECLINED = "declined"
  # The local-overlay list of declared paths the operator opened to jobs.
  CONFIRMED = "confirmed"


# ----------------------------------------------------------------------------------------
class ExternalDirStatus:
  """
  Closed-set diagnosis tokens for one declared external directory.

  Attributes:
    OK: A symlink pointing at the declared source, whose source exists.
    MISSING: Nothing in the declared slot while the source is available.
    DANGLING: A symlink whose target does not exist.
    WRONG_TARGET: A live symlink pointing somewhere other than the declared source.
    NOT_A_SYMLINK: Operator content occupying the declared slot.
    SOURCE_MISSING: Nothing in the slot and no source to link to.
    UNCONFIGURED: Paths declared while no source root is on record for this checkout.
  """

  # A symlink pointing at the declared source, whose source exists.
  OK = "ok"
  # Nothing in the declared slot while the source is available.
  MISSING = "missing"
  # A symlink whose target does not exist.
  DANGLING = "dangling"
  # A live symlink pointing somewhere other than the declared source.
  WRONG_TARGET = "wrong_target"
  # Operator content occupying the declared slot.
  NOT_A_SYMLINK = "not_a_symlink"
  # Nothing in the slot and no source to link to.
  SOURCE_MISSING = "source_missing"
  # Paths declared while no source root is on record for this checkout.
  UNCONFIGURED = "unconfigured"


# ----------------------------------------------------------------------------------------
class ExternalDirFindingKey:
  """
  Keys in one external-directory finding or repair record.

  Attributes:
    PATH: The declared repo-relative path the record describes.
    STATUS: The diagnosis token from `ExternalDirStatus`.
    SOURCE: The absolute source path, or None when no source root is on record.
    GITIGNORED: Whether git ignores the declared path in this repository.
    IGNORE_RULE: The ignore-coverage token from `ExternalDirIgnore`.
    CONFIRMED: Whether the operator opened the directory to jobs on this checkout.
    ACTION: The repair outcome from `ExternalDirAction`, present on repair records only.
  """

  # The declared repo-relative path the record describes.
  PATH = "path"
  # The diagnosis token from `ExternalDirStatus`.
  STATUS = "status"
  # The absolute source path, or None when no source root is on record.
  SOURCE = "source"
  # Whether git ignores the declared path in this repository.
  GITIGNORED = "gitignored"
  # The ignore-coverage token from `ExternalDirIgnore`.
  IGNORE_RULE = "ignore_rule"
  # Whether the operator opened the directory to jobs on this checkout.
  CONFIRMED = "confirmed"
  # The repair outcome from `ExternalDirAction`, present on repair records only.
  ACTION = "action"


# ----------------------------------------------------------------------------------------
class ExternalDirIgnore:
  """
  Closed-set ignore-coverage tokens for one declared external directory.

  Attributes:
    IGNORED: The declared path as it stands is ignored — nothing dirties the tree.
    DIR_ONLY: An ignore rule covers the name as a directory only, so the symlink planted in
      the slot stays visible to git and an anchored slashless rule is missing.
    ABSENT: No ignore rule covers the name in any form.
  """

  # The declared path as it stands is ignored — nothing dirties the tree.
  IGNORED = "ignored"
  # An ignore rule covers the name as a directory only, so the symlink planted in the slot stays visible to git and
  # an anchored slashless rule is missing.
  DIR_ONLY = "dir_only"
  # No ignore rule covers the name in any form.
  ABSENT = "absent"


# ----------------------------------------------------------------------------------------
class ExternalDirAction:
  """
  Closed-set repair outcomes for one declared external directory.

  Attributes:
    LINKED: A missing symlink was created.
    RELINKED: An existing symlink was re-pointed at the declared source.
    UNCHANGED: The declared path already pointed at its source.
    SKIPPED: The state was left untouched and reported to the operator instead.
  """

  # A missing symlink was created.
  LINKED = "linked"
  # An existing symlink was re-pointed at the declared source.
  RELINKED = "relinked"
  # The declared path already pointed at its source.
  UNCHANGED = "unchanged"
  # The state was left untouched and reported to the operator instead.
  SKIPPED = "skipped"


# ----------------------------------------------------------------------------------------
class RoutineType:
  """
  Routine-type discriminator values read by callers outside the type registry.

  Attributes:
    INBOX: The inbox-scanning routine type.
    SCHEDULE: The calendar-scheduled routine type.
  """

  # The inbox-scanning routine type.
  INBOX = "inbox"
  # The calendar-scheduled routine type.
  SCHEDULE = "schedule"


# ----------------------------------------------------------------------------------------
class InboxGuardKind:
  """
  Closed-set finding kinds of the shared-inbox ownership guard.

  Attributes:
    COLLISION: Two checkouts on this host drive one physical inbox.
  """

  # Two checkouts on this host drive one physical inbox.
  COLLISION = "inbox_collision"


# ----------------------------------------------------------------------------------------
class InboxGuardKey:
  """
  Keys in one shared-inbox guard finding.

  Attributes:
    KIND: The finding kind from `InboxGuardKind`.
    ROUTINE: The local routine whose inbox is contested.
    INBOX: The canonical absolute path both checkouts resolve to.
    OTHER_REPO: The absolute repo root of the other checkout driving the same inbox.
    OTHER_ROUTINE: The routine name the other checkout scans it under.
    DETAIL: A one-line human-readable description.
  """

  # The finding kind from `InboxGuardKind`.
  KIND = "kind"
  # The local routine whose inbox is contested.
  ROUTINE = "routine"
  # The canonical absolute path both checkouts resolve to.
  INBOX = "inbox"
  # The absolute repo root of the other checkout driving the same inbox.
  OTHER_REPO = "other_repo"
  # The routine name the other checkout scans it under.
  OTHER_ROUTINE = "other_routine"
  # A one-line human-readable description.
  DETAIL = "detail"


# ----------------------------------------------------------------------------------------
class ReviewClassKey:
  """
  Keys in the `review` section's class list and its per-entry records.

  Attributes:
    CLASSES: The `review.classes` list key.
    CLASS: The class name (a token from `ReviewClassName`).
    PATHS: The glob patterns routing a document to this class.
    EXPERTS: The per-class expert wiring block.
  """

  # The `review.classes` list key.
  CLASSES = "classes"
  # The class name (a token from `ReviewClassName`).
  CLASS = "class"
  # The glob patterns routing a document to this class.
  PATHS = "paths"
  # The per-class expert wiring block.
  EXPERTS = "experts"


# ----------------------------------------------------------------------------------------
class ReviewClassName:
  """
  Closed-set review-class name tokens referenced by the settings migration ladder.

  Attributes:
    LEGACY_PLAN: The pre-v2 class name retired via `DEV_PLAN` in favor of today's `CODE_PLAN`.
    DEV_PLAN: The pre-v9 planner-facing class name that `CODE_PLAN` replaces.
    CODE_PLAN: The planner-facing implementation-plan document class (v8 → v9).
    TEST_PLAN: The tester-facing test-plan document class, mirroring the plan class's experts.
    DEV_REPORT: The pre-v9 implementer-facing class name that `CODE_REPORT` replaces.
    CODE_REPORT: The implementer-facing implementation-report document class (v8 → v9).
    TEST_REPORT: The tester-facing test-report document class.
    DESIGN: The designer-facing design document class.
    BUG: The tester-facing bug-report document class.
  """

  # The pre-v2 class name retired via `DEV_PLAN` in favor of today's `CODE_PLAN`.
  LEGACY_PLAN = "plan"
  # The pre-v9 planner-facing class name that `CODE_PLAN` replaces.
  DEV_PLAN = "dev-plan"
  # The planner-facing implementation-plan document class (v8 → v9).
  CODE_PLAN = "code-plan"
  # The tester-facing test-plan document class, mirroring the plan class's experts.
  TEST_PLAN = "test-plan"
  # The pre-v9 implementer-facing class name that `CODE_REPORT` replaces.
  DEV_REPORT = "dev-report"
  # The implementer-facing implementation-report document class (v8 → v9).
  CODE_REPORT = "code-report"
  # The tester-facing test-report document class.
  TEST_REPORT = "test-report"
  # The designer-facing design document class.
  DESIGN = "design"
  # The tester-facing bug-report document class.
  BUG = "bug"
