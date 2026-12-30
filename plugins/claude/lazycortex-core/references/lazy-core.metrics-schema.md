---
description: The daemon's optional Prometheus `/metrics` surface — the `daemon.metrics` settings block, multi-daemon port allocation on one host, and the closed metric and label vocabulary.
---
# lazy-core.metrics — the daemon's Prometheus surface

§ 12 of `lazy-core.runtime-schema.md`, extracted and read on demand: open this file when turning metrics on for a checkout, allocating a port on a host that runs several daemons, or reading a metric or label name off a dashboard. Its main consumer is the `lazycortex-observe` plugin. A `§ N` cross-reference below that names no file names a section of the parent.

## 12. Metrics

The daemon can serve a Prometheus-format `/metrics` HTTP endpoint covering routine throughput, error rates, tick durations, queue depth, halt status, and Anthropic API token usage. Off by default — opt in by adding a `metrics` block to the flat `daemon` section (`daemon.metrics`).

### Settings

| Field | Type | Default | Description |
|---|---|---|---|
| `enabled` | bool | `false` | Master switch. When false the metrics module is dormant — `import metrics` is free, no HTTP server runs. |
| `bind` | string | `"127.0.0.1"` | Listening address. **Default is loopback** — never expose off-host without an explicit operator decision. |
| `port` | int | `9464` | TCP port. `0` lets the OS pick (used in tests). On multi-daemon hosts the install skill allocates ports sequentially from 9464 and records each checkout's port in the **local overlay** (`lazy.settings.local.json`) — a port is a per-host operational fact and must not travel to other machines through the tracked file. |
| `repo_label` | string or null | `null` | Override for the `repo` label. Default is the human-readable `<basename>` — the checkout directory name verbatim (this is the key operators tell daemons apart by on dashboards); when the directory name falls outside the label charset `[A-Za-z0-9._-]`, a 12-char SHA1 prefix of `git remote get-url origin` is used instead. |
| `daemon_name` | string or null | `null` | Override for the `daemon_name` label. Default constant `"lazycortex-runtime"`. **The daemon never reads `os.uname()`** — operator hostname must not leak into the metric stream. |

### Example

```json
{
  "daemon": {
    "metrics": {
      "enabled": true,
      "bind": "127.0.0.1",
      "port": 9464
    }
  }
}
```

Restart the daemon to flip enablement on or off. Settings are reloaded inside the loop for routine hot-reload, but `metrics.init()` runs once at startup.

### Multi-daemon on one host

Several checkouts can each run their own daemon on one machine; every metrics-enabled daemon needs its own port. The pieces that make this hands-off:

`<core-cli>` stands for the core plugin's `bin/lazycortex-core` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-core/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-core/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

- **Registry** — the supervisor units themselves (`com.lazycortex.runtime.<REPO_ID>.plist` / `lazy-core-runtime-<REPO_ID>.service`) are the source of truth for "all daemons on this host". `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> daemon-list` prints them joined with each repo's `daemon.metrics` settings.
- **Port allocation** — `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> metrics-alloc-port --repo-root <path>` hands out the first free port from 9464 upward, skipping ports recorded by other daemons and ports that fail a live bind probe; a repo's already-recorded port is reused, unless a second registered daemon records the same one — a port that arrived by config copy rather than by allocation is not the repo's to keep, and the asking checkout is moved. The install skill runs this when enabling metrics.
- **Scrape targets file** — `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> metrics-scrape-file` writes `${XDG_CONFIG_HOME:-~/.config}/lazycortex/scrape-targets.json` in Prometheus `file_sd` format: one `{"targets": ["127.0.0.1:<port>"], "labels": {"repo": "<label>"}}` entry per metrics-enabled daemon, nothing else (no paths, no hostnames). Point an existing Prometheus at it once with `file_sd_configs` and new daemons appear without further edits.
- **Port conflict at startup** — when the configured port is already bound, the daemon records a `daemon_error` incident with cause `metrics_port_conflict` (naming the holder: pid, command, and the owning repo when it is another registered daemon) and **keeps running without metrics**. The incident (`daemon:<repo>/metrics_port_conflict`) closes on a later start that binds the port or runs with metrics off. A taken port never restart-loops the dispatch engine; the fix is re-running the install's metrics step (or editing the local-overlay port) and restarting the daemon.

### Metric shape

Closed label vocabulary — values come from a fixed enum, never from raw exception text, file paths, branch names, commit shas, hostnames, or any user-supplied string. The one exception is the `incident` label of `lazycortex_runtime_critical_incident_opened_timestamp`: it names a single incident, and its series count is bounded by the critical incidents open at the moment. The `repo` label disambiguates daemon instances; the constant `daemon_name` keeps operator identity out.

```
# Counters
lazycortex_runtime_routine_ticks_total{routine,repo,status}
lazycortex_runtime_routine_runs_total{routine,repo}
lazycortex_runtime_routine_errors_total{routine,repo,reason}
lazycortex_runtime_tokens_total{routine,repo,expert,model,kind}
lazycortex_runtime_expert_jobs_total{expert,repo,outcome}
lazycortex_runtime_daemon_halts_total{repo,reason,triggered_by}
lazycortex_runtime_incidents_total{repo,kind,cause}

# Histograms
lazycortex_runtime_routine_tick_duration_seconds{routine,repo}
lazycortex_runtime_expert_job_duration_seconds{expert,repo}

# Gauges
lazycortex_runtime_routine_last_tick_timestamp{routine,repo}
lazycortex_runtime_queue_depth{expert,repo,state}
lazycortex_runtime_daemon_halted{repo,reason,triggered_by}
lazycortex_runtime_daemon_paused{repo}
lazycortex_runtime_dirty_tree{repo}
lazycortex_runtime_rate_limit_deferred{repo}
lazycortex_runtime_provider_spent_percent{repo,provider,window}
lazycortex_runtime_provider_stopped{repo,provider}
lazycortex_runtime_open_incidents{repo,kind,cause,source,state,severity}
lazycortex_runtime_open_incidents_last_event_timestamp{repo,kind,cause,source,state,severity}
lazycortex_runtime_critical_incident_opened_timestamp{repo,kind,cause,source,incident}
lazycortex_runtime_up
lazycortex_runtime_build_info{version,daemon_name,repo}
```

`status` ∈ `{ok, error, timeout, crash}`. `state` ∈ `{queued, active, done, deferred, failed, dead, cancelled}` — the same classification `expert_runtime` applies to a bundle, read from the job dirs at scrape time; only `queued` and `active` are work the pump will still do, the other five are terminal and linger until their retention window elapses. `kind` ∈ `{input, output, cache_read, cache_write}`. `model` on `tokens_total` is the model name the token log recorded, with every `/` replaced by `_` so a provider-routed model (`rt-openai/gpt-5.1` → `rt-openai_gpt-5.1`) is counted rather than skipped; a record without a model counts as `unknown`. `outcome` ∈ `{done, failed, deferred, dead, error}` — per job attempt, aggregated from the pump's `.logs/lazy-core/runtime/jobs.jsonl`; `deferred` marks an attempt that deliberately left the work undone with its input untouched, `error` marks an attempt that failed transiently and left the job queued for retry, the other three are terminal. A cancelled job, whether the pump cancelled it at claim or `cancel-job` stopped it while it ran, is written to `jobs.jsonl` with `outcome: cancelled` and is not counted here, nor in the duration histogram: it is neither a success nor a failure, and `queue_depth{state="cancelled"}` shows it. Every `failed` attempt is also in the error ledger as a `job_error` incident keyed on its job, wherever the job ran, and every `dead` one as a `job_dead` incident, so an alert that reads the ledger sees every failure this counter counts.

`dirty_tree` is 1 while the daemon's pre-iteration check finds uncommitted changes and routine dispatch is silently paused (the operator may be mid-edit); it drops back to 0 on the first iteration after the tree settles. This is the only externally visible trace of the silent skip — it is not a halt and records no incident.

`rate_limit_deferred` is 1 while this project's expert pump has jobs waiting and every one of them waits for its provider, and 0 otherwise: a queue in which one provider is held and another serves reads 0. Such a wait never halts a daemon. The gauge is read from the pump's deferral marker (`.runtime/rate-limit-deferred.json`) on every daemon iteration: a marker whose `resets_at` has passed, or a missing or malformed one, reads 0.

`provider_spent_percent` is the spent percent of one window of one provider, 0–100 and above when a limit is overrun. `provider` is `claude` or a name of the checkout's `providers`; `window` ∈ `{seven_day, five_hour}`, an API with a weekly limit having only `seven_day`. A window with no known percent has no series. `provider_stopped` is 1 while this project's jobs of the provider wait, because a window is closed or spent to the project's `stop_at_percent`, or because of a refusal or an outage, and 0 otherwise; daemons of one account judge the same percent by their own boundaries, so one may read 1 while another reads 0. Both are rebuilt at most every 30 seconds; a character of the name outside the label charset becomes `_`, a provider whose entry cannot be used has no series, and one whose boundary, account file or ledger cannot be read is stopped with no percent. A provider stop opens incidents of its own, each of kind `daemon_error` and severity `warn`:

- `provider-hold:<repo>/<provider>`, cause `provider_refused` or `provider_outage`: the provider refused a run or did not answer (`lazy-core.state-schema.md` § 9). It closes at the provider's first clean run. A spent or closed window opens none.
- `provider-usage:<repo>/<provider>`, cause `provider_usage_unknown`: a ChatGPT login could not be asked for its spent percent. Its jobs go on; routines with `run_when` on it do not run. It closes at the next answer.
- `pump:<repo>/provider_unusable/<provider>`, cause `provider_unusable`: its `stop_at_percent`, the accounts file or its ledger cannot be used, so its jobs wait. It closes at the provider's first clean run.
- `pump:<repo>/spend_unrecorded/<provider>`, cause `spend_unrecorded`: a session's spend could not be added to its account, so the counted spend is too low. It closes at the provider's next session that is counted.

`daemon_paused` is 1 while the operator's local pause semaphore (`.runtime/daemon.pause`) is present and the daemon skips whole iterations — no git sync, no routine dispatch — and 0 once it is gone. It is not a halt and records no incident; the queue-depth and other disk-derived gauges keep refreshing during the pause.

`incidents_total` counts error-ledger incidents once each, at the event that opens them — triage and resolution events of the same incident are not counted again. It is aggregated at scrape time from the ledger journal. `kind` is one of the ledger's incident kinds (`{job_dead, job_error, routine_error, daemon_halt, daemon_error, worktree_task_error, unpinned_model, plugin_error}`); `cause` is the incident's stable cause constant, and an entry whose cause falls outside the label charset `[A-Za-z0-9._-]` is skipped rather than counted.

`open_incidents` and `open_incidents_last_event_timestamp` describe the error-ledger incidents that are not closed yet, republished on every daemon iteration from the same fold `error-list` reads. One series is one group of incidents that share `repo`, `kind`, `cause`, `source`, `state` and `severity`: `open_incidents` is the number of incidents in the group, and the timestamp gauge is the Unix time of the newest event among them. `state` ∈ `{open, needs_operator}`; `severity` ∈ `{info, warn, error, crit}`, and an event written before levels existed carries the level its kind and cause give; a group whose incidents have all closed is dropped, never left at 0. `source` is the expert of an incident that names one, else its routine, else empty (a daemon halt). A `kind`, `cause` or `source` value outside the label charset `[A-Za-z0-9._-]` becomes `unlabelable`, so the incident is still counted. Incident keys and `detail` are not exported by these two gauges; `error-list` shows them.

`critical_incident_opened_timestamp` carries one series per not-yet-closed incident of severity `crit`, so an alert can report each one once. Its value is the Unix time at which the incident opened, and `cause` and `source` are the cause and the expert or routine it opened with: a later event of the incident changes none of them, and the series disappears when the incident closes. An incident reopened after a closing, or one whose kind changed (a failed job that later died), counts from that event. `incident` is the incident key with every character outside the label charset replaced by `.` (`job:software.editor/j1` reads `job.software.editor.j1`). A `rate_limit` halt, which only a state file of an earlier core still holds, is `info` and never appears here.

`routine_runs_total` counts only non-idle ticks: a tick whose routine type reports an explicit `dispatched_count` of 0 (an inbox / md-scan / git poll that matched nothing) increments `ticks_total` but not `runs_total`. Ticks from types that report no dispatch count always count as runs. `ticks_total` is the scheduler heartbeat; `runs_total` is the real-work rate.

A `routine` value that starts with `_` (`_daemon_pause`, `_git_pre`, `_daemon_token`) names a record the daemon writes about itself, never a routine. A clean service record produces no routine series at all. A failed one still counts in `ticks_total`, `runs_total`, `routine_errors_total` and the duration histogram, so its error reason and the error rate stay visible. No service record ever sets `routine_last_tick_timestamp`: nothing schedules it, so its silence is not staleness. The daemon's pause is visible in `daemon_paused` instead.

The `reason` label is metric-specific:

- On `routine_errors_total` (routine tick failures): `{timeout, resolve, subprocess_error, unexpected, git_pre_failed, git_post_failed, external_dir_broken, routine_config_invalid}`. `routine_config_invalid` is the one value that marks a permanently broken entry rather than a failed run — it never clears on its own and needs a settings edit.
- On `daemon_halts_total` / `daemon_halted` (gauge): `{uncommitted_changes, git_pull_diverged, git_push_failed, git_remote_unavailable, git_local_failed, git_rebase_not_started, suspected_loop, inbox_collision, routine_config_invalid, config_violation, rate_limit, forbidden_commit}` — the twelve halt reasons of `lazy-core.state-schema.md` § 9. Every halt writer goes through `record_halt` — the daemon's own halts and the pump's dirty-tree and forbidden-commit halts alike — and `daemon_halts_total` moves exactly once per halt block, whoever wrote it: in the writer's process when it has metrics, otherwise in the daemon the first time it observes the block: a writer without metrics sets the block's `metric_pending` mark (`lazy-core.state-schema.md` § 9), and the daemon counts only a block carrying that mark, removing it in the same step. A block without the mark — counted by its writer, or written before the mark existed — never moves the counter on observation. The `reason` label is the block's own reason, so it tracks that list and not the `HaltReason` enum, which is missing `config_violation`; the value is a fixed token either way, never raw exception text.

### Shipping to a Prometheus + Grafana stack

The endpoint is local-only by default. To ship metrics to a self-hosted observer, install the public `lazycortex-observe` plugin — it ships generic Grafana Alloy / OpenTelemetry Collector templates, launchd / systemd service units, a Grafana dashboard JSON, and Prometheus alert rules. The plugin is observer-server-blind: no hostnames, tokens, or operator-private identifiers in any shipped file. Operator-private values live in `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml` and the `LAZYCORTEX_OBSERVE_TOKEN` env var.

Versioned independently of `lazycortex-core` via the file's `version:` frontmatter. Bump the contract's version when the schema changes; experts re-read it on next dispatch (no daemon restart needed).
