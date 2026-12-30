---
chapter_type: walkthrough
summary: "From a clean checkout to your first dashboard panel — install the runtime daemon with metrics enabled, produce traffic, install the shipper, verify the pipeline."
last_regen: 2026-12-30
diagram_spec:
  - anchor: "Install the runtime and set up the daemon"
    request: "Sequence diagram: operator → lazy-core.install installs the runtime layer (.experts/, expert registry, routines), auto-registers any expert candidates found and seeds daemon.enabled=false silently, asking nothing about the daemon; operator then runs lazy-core.daemon-setup, which asks whether to enable the daemon (yes, writes daemon.enabled=true), asks whether this checkout drives it (yes, maps this host to this checkout in run_here), checks the inbox ownership guard, on macOS asks whether the daemon starts at login or at boot (the choice is written as daemon.supervisor.start_at_boot into the gitignored local overlay), then installs the launchd or systemd supervisor (for a start at boot nothing is installed until the operator runs the printed sudo command)."
    kind_hint: sequence
  - anchor: "Enable the metrics endpoint"
    request: "Sequence diagram: with the supervisor step done, lazy-core.daemon-setup asks the operator whether to enable the Prometheus metrics endpoint for this checkout; operator says yes; the skill allocates a free port sequentially from 9464, writes enabled+repo_label into the tracked lazy.settings.json, writes the allocated port into this checkout's gitignored local overlay, and regenerates the scrape-targets file."
    kind_hint: sequence
  - anchor: "Produce a metrics tick"
    request: "Sequence diagram: operator restarts the daemon with the core daemon-unit restart verb so the one-shot metrics.init() picks up the new setting and the daemon now exposes /metrics on the allocated loopback port; scheduled routine ticks already move the tick counters with no job queued; operator dispatches an expert job via /lazy-expert.dispatch-job; the lazy-expert.pump routine picks up the job, runs the expert, and the runs counter lazycortex_runtime_routine_runs_total for lazy-expert.pump increments."
    kind_hint: sequence
  - anchor: "Ship and verify metrics"
    request: "Sequence diagram: operator runs /lazy-observe.install which pre-flight-checks for an already-covered host, finds none, walks the agent-kind/URL/auth wizard, renders agent config + service unit covering every metrics-enabled daemon on the host, loads the supervised service; agent scrapes /metrics and remote_writes to operator's Prometheus; operator runs /lazy-observe.audit; the audit verifies service active + local /metrics reachable for every daemon + agent self-metrics show successful remote_write + observer URL reachable + WAL bounded; final state: charts populated in operator's Grafana."
    kind_hint: sequence
source_skills:
  - lazy-core.install
  - lazy-core.daemon-setup
  - lazy-expert.dispatch-job
  - lazy-observe.install
  - lazy-observe.audit
source_sha: f20de49f0dbc27a2ad1ab8c23ac1963199dcf037
surface_sha: c69cd23a7d79db233840dbeae0c2f371a7eea1e0836f9e1fed06ea66815308b8
code_sha: 67d2c0fdcd4ed6f5e86de29e6a4df1401e04a8cbbf5db8a636b328c3eadcca02
---
# Ship your first runtime metric to a self-hosted Prometheus stack

You have a fresh checkout. You want runtime metrics from this repo flowing into your own Prometheus or Grafana stack so you can chart routine throughput, error rates, queue depth, and Anthropic token spend. This walkthrough takes you from zero to a populated dashboard, end to end.

## What you need

- **A fresh `lazycortex` repo** (or one where you haven't yet run `/lazy-core.install`). The walkthrough creates state under `.experts/` and `.claude/lazy.settings.json`.
- **A registered expert to produce traffic in Step 2.** `/lazy-core.install` registers experts automatically and asks no questions — it scans for agent files carrying `expert_protocol:` frontmatter (project `.claude/agents/`, user `~/.claude/agents/`, and the plugin cache) and registers every one it finds. On a truly fresh checkout with no custom agents, nothing is registered for you to manually dispatch traffic to — author a minimal agent file with `expert_protocol:` frontmatter before Step 1, or substitute an expert you've already registered elsewhere when you reach Step 2.
- **A Prometheus-compatible `remote_write` endpoint** you already operate — Grafana Cloud, self-hosted Prometheus, Mimir, VictoriaMetrics, anything that accepts the standard remote_write protobuf. This walkthrough does not stand up the observer side.
- **`grafana-alloy` or `otelcol-contrib`** on your `$PATH`. Install via `brew install grafana/grafana/alloy` (macOS) or your distro's package (Linux). The install skill prints the right command if missing.
- **A bearer token or basic-auth credential** for your observer's `remote_write` endpoint, ready to paste into the install wizard.

## The journey

### Step 1 — Install lazycortex-core, then enable the daemon and metrics

Run `/lazy-core.install` first. It installs the runtime layer whole — `.experts/`, the expert registry, every built-in routine — and asks nothing about a daemon: on a repo with no runtime config yet it seeds `daemon.enabled` as `false` silently. Expert registration asks no questions either: the skill silently registers every candidate it finds carrying `expert_protocol:` frontmatter, plus two built-in candidates it always adds regardless of scan results — the runtime doctor expert and the autocheckup expert (each is dispatched by its own routine, not something you invoke manually for traffic).

A background daemon — and the metrics endpoint it serves in-process — only come from a deliberate opt-in, and that is a separate skill. Run `/lazy-core.daemon-setup`. It works through seven ordered steps and ends with a report that has one outcome line per step:

1. **Resolve the repo.** A silent check that you are inside a git repository and that `/lazy-core.install` has already run here. If the runtime layer is missing it stops with a pointer back to `/lazy-core.install`.
2. **Daemon enabled gate.** With `daemon.enabled` at `false` it asks *"Enable a background daemon for this repo?"* Answer yes — the skill flips the flag itself.
3. **Run-here gate.** It asks *"Drive the daemon from THIS checkout on this machine?"* Answer yes — that records `daemon.run_here` as a hostname-to-checkout map pointing at this machine and this path. The named checkout must be a git-only clone outside Dropbox (for example `~/lazy-runtime/<repo>`); the daemon refuses to start under a Dropbox folder.
4. **Inbox ownership guard.** A read-only check that no other project on this host drives the same inbox directory. A collision stops the skill before any supervisor is installed; resolve it by pointing the other project's `daemon.run_here` elsewhere, then re-run.
5. **Supervisor install.** On macOS, while no choice is on record, it first asks *"When should the daemon start: once you log in, or at boot without a login?"* **At login** needs no password, and after a reboot the daemon waits until you log in. **At boot** runs without a login, but the skill installs nothing itself: it prints one command with `sudo`, which you run in a terminal of your own before re-running `/lazy-core.daemon-setup`. Before a login, a daemon started at boot cannot reach the login keychain or login apps, so give it the Claude token through `daemon.supervisor.env_files` or `login_shell`. The step then installs the platform supervisor unit (launchd on macOS, systemd on Linux) for this checkout and starts it, unless it is waiting for your `sudo` command. Once the unit is in place, the same step silently turns off plugin auto-update in this checkout: a daemon job is a Claude Code session, and sessions update plugins on their own at start, so the lock keeps the daemon checkout on the plugin version you rolled out. It asks nothing and writes only the gitignored `.claude/settings.local.json`, so there is nothing to commit for it. The report names it as `autoupdate-locked` (or `autoupdate-already-locked` on a re-run). If the tracked `.claude/settings.json` forces auto-update back on, the report says so and you remove that setting there.
6. **Provision metrics.** Because a supervisor now runs here, the skill asks one more question: *"Enable the Prometheus `/metrics` endpoint for this checkout's daemon?"* Answer yes. It allocates a free port sequentially from `9464` (reusing this checkout's already-recorded port on any later re-run), writes `enabled` and a human-readable `repo_label` (default: the folder name) into the tracked `lazy.settings.json`, and stores the actual allocated port only in this checkout's gitignored local overlay — a port free on one machine can be taken on another, so it never travels through git. It also regenerates the host scrape-targets file. The report line for this step reads `metrics-enabled port=<port> label=<label> scrape-targets=<count>` — note the port, you need it next.
7. **Checks inside the daemon sandbox.** The skill runs your installed check and test commands exactly as a daemon job would, confined by this checkout's sandbox, so a missing permission shows up now instead of as a failed job later. It starts a real Claude session, spends model tokens and runs every check and test suite, so it takes minutes. It reports `checks-pass`, `checks-denied` or `checks-failed`; a denied project path is something you grant in this checkout's local settings, and the skill never writes the grant for you. With no language plugin wrappers installed it reports `no-checks`, which is fine for this walkthrough.

Every answer is remembered, so re-running the skill never re-asks a recorded question. The daemon gates and the metrics choice go into the tracked `lazy.settings.json`. The login-or-boot choice (`daemon.supervisor.start_at_boot`) belongs to this machine and goes into the gitignored `.claude/lazy.settings.local.json`. When any step wrote the tracked file, the report ends with a reminder to commit it — it carries the daemon gates and the metrics design to every clone.

The supervisor was loaded in step 5, before the metrics question was answered, and `metrics.init()` only runs once at process start. So restart the daemon once the skill has finished to pick up the setting:

```
"${LAZYCORTEX_PYTHON:-python3}" <core-cli> daemon-unit restart --repo-root <checkout>
```

`<core-cli>` is the core plugin's `bin/lazycortex-core` file, and `<checkout>` is the checkout that drives the daemon. The command needs no password and works for a daemon started at login or at boot. It cuts off a job the daemon is running, so restart while no job is in progress. If you chose a start at boot and have not yet run the printed `sudo` command, run it first.

Verify locally: `curl -fsS http://127.0.0.1:<port>/metrics | head` should show lines starting with `lazycortex_runtime_`. If you see nothing, re-check the daemon-setup report for the metrics step's outcome and the supervisor logs.

### Step 2 — Produce some traffic

The metrics endpoint is up, and tick counters already grow as the daemon runs its scheduled routines. An idle tick is not real work, though: that is what `lazycortex_runtime_routine_runs_total` counts. Dispatch a single job to the expert you registered before Step 1 to give the daemon some work:

```
/lazy-expert.dispatch-job <expert-name>
```

Where `<expert-name>` is the registry key of the custom expert that Step 1's automatic scan registered for you: the agent name without a leading `lazy-`. The skill refuses an unregistered name, and the payload it submits must carry `kind`, `role` and `request` fields. The pump routine picks up the READY job within `polling_interval_sec` (default 5), runs the expert, records a `lazycortex_runtime_routine_runs_total{routine="lazy-expert.pump"}` increment, and writes a tokens record under `.logs/lazy-core/runtime/tokens.jsonl`.

Once the job has finished, run `curl -fsS http://127.0.0.1:<port>/metrics | grep runs_total`. The `lazy-expert.pump` series should read `1` or higher.

### Step 3 — Install the shipper

Run `/lazy-observe.install`. The skill first checks, read-only, whether metric collection is already covered on this host — an installed lazycortex-observe service, a running scraper process, or a live connection to a daemon's metrics port. On a clean host this reports clear and the wizard proceeds to the four questions below.

If a collector already covers the host, the outcome depends on which one: our own previously-installed lazycortex-observe shipper is left untouched (re-run with `--force-standalone` to re-render it anyway), and the run skips straight to the Grafana provisioning described below; a foreign collector already scraping this host — an existing Prometheus, otelcol, or Alloy instance — switches the run into integrate mode automatically instead, no questions asked. In integrate mode the wizard below is skipped entirely: the skill regenerates the Prometheus file_sd scrape-targets file, prints the one-time `file_sd_configs` snippet for you to add to your existing stack, and then provisions the Grafana dashboard and alert rules like any other run. Pass `--integrate-only` to force that mode explicitly even on a clean host, or `--force-standalone` to install the shipper despite detected coverage.

Assuming a clean host, the wizard asks four things in sequence (one `AskUserQuestion` each, in operator-driven order):

1. **Agent kind** — pick **Grafana Alloy** if your stack is Grafana-centric, **OpenTelemetry Collector** otherwise. Both emit identical Prometheus series, so the choice is reversible.
2. **`remote_write` URL** — paste your observer's endpoint (e.g. `https://prometheus-prod-XX-prod-eu-west-X.grafana.net/api/prom/push`).
3. **Auth kind** — bearer token, basic auth, or none.
4. **Token source** — write to a 0600 file at `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.token` OR source from the `LAZYCORTEX_OBSERVE_TOKEN` env var. File is the default; env is for containers / secret-manager-injected setups.

After answering, the skill renders the agent config covering every metrics-enabled daemon on this host — if you later run several checkouts on the same machine, one shipper instance ships all of them, no re-install needed — plus the platform-appropriate service unit (launchd plist on macOS, systemd user unit on Linux), loads it via `launchctl bootstrap` / `systemctl --user enable --now`, and runs a smoke test. If everything passes you'll see `up` in the report.

Right after the smoke test, install also looks for a Grafana provisioning directory on this host — an entry already recorded in your answer file, the config of a running `grafana server` process, or one of the packaged `grafana.ini` locations — and copies the shipped `lazycortex-runtime.json` dashboard straight into it, so the dashboard shows up in Grafana with no manual import. Grafana's own file provider reloads that directory on its own interval, so nothing else needs restarting. On a host with no local Grafana, or one whose provisioning tree the probe can't find, this step reports `skipped-no-grafana` and changes nothing — you can still import the dashboard by hand (see After you're done), or record the directory yourself as `grafana_dashboards_dir` in `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml` and re-run install to pick it up.

The same run then deploys the plugin's alert rules (install's alert-rules step). It writes one file, `lazycortex-runtime.yaml`, into Grafana's alerting provisioning directory, found the same way as the dashboards directory. The file installs two rules. `LazyCortexCriticalIncident` fires once for each open critical incident, such as a stopped daemon, a dead job or a daemon error, and closes when the incident closes. A daemon stopped by a subscription limit lifts the stop itself, so it raises no alert. `LazyCortexNoMetricsScraped` fires when Prometheus cannot read a daemon's metrics, which would leave the first rule blind. The file also tells Grafana to delete the rules that earlier plugin versions installed, on the same restart. The rules query your Prometheus data source by its UID, which the step finds on its own: it reads the data sources provisioned beside the alerting directory and takes the single `prometheus` one, or the one marked as default. The step reports one of four outcomes:

- `installed` or `unchanged` — the rules are in place. Grafana reads alert rules only at startup, so restart Grafana once for them to take effect. Grafana also sends an alert only to the contact point its notification policy names, and setting that up is yours.
- `skipped-no-grafana` — no local alerting directory was found, so nothing changed. If your Grafana is on this host but the probe cannot find it, record the directory as `grafana_alerting_dir` in `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml` and re-run install.
- `skipped-no-datasource` — the alerting directory exists but no single Prometheus data source with a `uid` was found beside it. Record its UID as `grafana_datasource_uid` in the same file and re-run install.

Both Grafana steps run in every mode — on a clean host, in integrate mode, and when your own shipper was already installed and left untouched — so a plugin update reaches Grafana on a plain re-run of `/lazy-observe.install`. Only the shipper itself (config, service unit, agent binary check, service load) is skipped in the last two cases.

### Step 4 — Verify end to end

Run `/lazy-observe.audit`. The skill runs through 9 ordered steps — reading its answer file, then seven read-only checks (service unit loaded, agent process up, local `/metrics` reachable for every daemon on this host, agent's self-metrics show successful `remote_write`, observer URL reachable, WAL directory bounds, Grafana alert rules current), then rendering the report — and reports each check as `PASS` / `INFO` / `WARN` / `FAIL` with a one-line fix on any non-`PASS` result.

Expected output: all `PASS`, with `Step 5 — Agent self-metrics show successful remote_write` at `rate=N/min` (N > 0). If `Step 5` is `WARN zero-rate` your agent is up but not delivering — the audit will name the likely cause (token expired / observer unreachable / WAL recovering). `Step 7 — WAL directory bounds` may report `INFO empty` instead of `PASS` on a fresh install — nothing has accumulated in the WAL yet, and there's nothing to act on. `Step 8 — Grafana alert rules current` compares the installed `lazycortex-runtime.yaml` with what install would write now: `PASS current` is the goal, `INFO skipped-no-grafana` means there is no local Grafana to check, `INFO removed` means `/lazy-observe.uninstall` retired the rules on purpose (re-running install brings them back), and `WARN missing` or `WARN stale` means a daemon halt could alert nobody — run `/lazy-observe.install` again, then restart Grafana. `WARN skipped-no-datasource` points to the `grafana_datasource_uid` fix described in Step 3.

## After you're done

If Step 3 auto-provisioned the dashboard (a local Grafana provisioning directory was found), it's already showing up in your Grafana — nothing else to do. Otherwise, open your observer's UI (Grafana, Mimir Explore, etc.) and query `lazycortex_runtime_routine_ticks_total` — at least one series should show data — then import `plugins/claude/lazycortex-observe/dashboards/lazycortex-runtime.json` into Grafana by hand for the shipped list-centric dashboard: a Daemons table up top (one row per repo — a single Status column reading `OK` / `WORK` / `HALTED` / `PAUSED` / `LIMIT` / `OFFLINE`, where `WORK` flags a dirty tree blocking dispatch over an uncommitted working tree, `PAUSED` reflects the daemon-pause semaphore, `LIMIT` marks a daemon stopped by a rate limit or holding its queue because every waiting job's provider is stopped, and `OFFLINE` marks a daemon halted because the git remote is unavailable or a local git command failed, a Queue column carrying the whole repo's expert queue standing on disk right now — queued plus active jobs summed across every expert, a live snapshot rather than a period total — plus failed/dead jobs and errors with red backgrounds), a full-width Open jobs timeseries right under it broken out by expert × repo (queued and active over the selected period, sized so the legend table under it stays readable), an Open incidents by group table showing one row per group of like incidents, with its severity, a Count, and the age of its newest event, a Routines table with per-routine Ticks / Runs / Errors / Busy time / Cost columns (Runs counts only ticks that actually dispatched something, separate from the scheduler's raw tick cadence; gradient bars sit on Errors, Busy time, and Cost), a Providers table showing how much of each provider's limits is spent and whether its jobs wait now, an Experts table below that (one row per expert × repo — Jobs / Done / Failed / Dead / Deferred / Errors / Busy time / Cost over the selected period, drawn from the same attempt log the pump writes to `jobs.jsonl`, so you can see which expert is chewing through retries before it shows up as an open or problem job), and a token section closing the page with a per-expert breakdown table — one row per expert × repo, Input / Output / Cache read / Cache write / Total — plus expert/model/repo/kind donuts (model names drop the `claude-` prefix) — all driven by a single `period` selector instead of the time picker. Every Cost column is an estimate. Claude tokens are priced at Anthropic list rates per model family (fable/mythos $10, opus $5, sonnet-5 $2, sonnet-4 $3, haiku $1 per 1M input tokens; output 5x, cache read 0.1x, cache write 1.25x that rate). The shipped GPT and Kimi provider models are priced at their own rates. A row with tokens from any other model shows `unpriced` instead of a cost. If Step 3 installed the alert rules into your local Grafana, they are already active after a Grafana restart. For a Prometheus-based alerting setup, add `plugins/claude/lazycortex-observe/alerts/lazycortex-runtime.rules.yml` to your Prometheus `rule_files` glob instead. Either way you get the same two shipped alerts: `LazyCortexCriticalIncident` (critical, one alert per open critical incident; for a stopped daemon it names the cause and points you at `/lazy-runtime.recover`) and `LazyCortexNoMetricsScraped` (warning, Prometheus has not been able to read a daemon's metrics for 10 minutes; it points you at `/lazy-observe.audit`).

Re-run `/lazy-observe.audit` periodically (e.g. weekly) to catch slow drift — token rotation gone wrong, WAL accumulation past the configured `max_age`, observer endpoint changes. The skill is read-only, so it's safe to run as often as you want.

To tear down: `/lazy-observe.uninstall` unloads the service and removes the rendered configs, and retires the Grafana alert rules. Operator-private state under `${XDG_CONFIG_HOME:-~/.config}/lazycortex/` is preserved by default — re-installing later picks up the same answers without re-prompting.

## How it flows

### Install and enable metrics

This phase shows how the two core skills install the runtime layer, enable the daemon, and turn on its metrics endpoint on an allocated port.

#### Install the runtime and set up the daemon

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant operator as Operator
  participant coreInstall as lazy-core.install
  participant daemonSetup as lazy-core.daemon-setup
  participant checkout as This checkout
  participant supervisor as launchd or systemd supervisor

  operator->>coreInstall: run lazy-core.install
  coreInstall->>checkout: install runtime layer (.experts/, expert registry, routines), auto-register expert candidates found, seed daemon.enabled=false silently
  Note over operator,coreInstall: asks nothing about the daemon
  operator->>daemonSetup: run lazy-core.daemon-setup
  daemonSetup-->>operator: ask whether to enable the daemon
  operator->>daemonSetup: yes, enable the daemon
  daemonSetup->>checkout: write daemon.enabled=true
  daemonSetup-->>operator: ask whether this checkout drives it
  operator->>daemonSetup: yes, this checkout drives it
  daemonSetup->>checkout: map this host to this checkout in run_here
  daemonSetup->>checkout: check the inbox ownership guard
  opt on macOS
    daemonSetup-->>operator: ask whether the daemon starts at login or at boot
    operator->>daemonSetup: choose login or boot
    daemonSetup->>checkout: write daemon.supervisor.start_at_boot into the gitignored local overlay
  end
  alt start at boot
    daemonSetup-->>operator: print the sudo command
    Note over operator,supervisor: nothing is installed until the operator runs the printed sudo command
  else start at login or not macOS
    daemonSetup->>supervisor: install the launchd or systemd supervisor
  end
```

#### Enable the metrics endpoint

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant operator as Operator
  participant daemonSetup as lazy-core.daemon-setup
  participant trackedSettings as lazy.settings.json (tracked)
  participant localOverlay as Local overlay (gitignored)
  participant scrapeTargets as Scrape-targets file

  Note over operator,daemonSetup: Supervisor step done
  daemonSetup->>operator: Enable the Prometheus metrics endpoint for this checkout?
  operator-->>daemonSetup: yes
  daemonSetup->>daemonSetup: Allocate a free port sequentially from 9464
  daemonSetup->>trackedSettings: Write enabled + repo_label
  daemonSetup->>localOverlay: Write the allocated port
  daemonSetup->>scrapeTargets: Regenerate the scrape-targets file
```

### Produce a metrics tick

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant operator as Operator
  participant daemon as Daemon
  participant expertPump as lazy-expert.pump routine
  participant expert as Expert

  operator->>daemon: restart with the core daemon-unit restart verb
  daemon->>daemon: one-shot metrics.init() picks up the new setting
  Note over daemon: exposes /metrics on the allocated loopback port
  loop scheduled routine ticks, no job queued
    daemon->>daemon: move the tick counters
  end
  operator->>daemon: dispatch expert job via /lazy-expert.dispatch-job
  daemon->>expertPump: run scheduled routine tick
  expertPump->>expertPump: pick up the job
  expertPump->>expert: run the expert
  expert-->>expertPump: expert run finished
  expertPump-->>daemon: routine run finished
  daemon->>daemon: increment lazycortex_runtime_routine_runs_total for lazy-expert.pump
```

This phase shows how restarting the supervisor exposes `/metrics` and how one dispatched expert job increments the metrics counter.

### Ship and verify metrics

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant operator as Operator
  participant observeInstall as /lazy-observe.install
  participant metricsAgent as Metrics agent + service
  participant prometheus as Operator's Prometheus
  participant observeAudit as /lazy-observe.audit
  participant grafana as Operator's Grafana

  operator->>observeInstall: run install
  observeInstall->>observeInstall: pre-flight check for already-covered host
  Note over observeInstall: none found, continue
  observeInstall->>operator: wizard asks agent-kind, URL, auth
  operator-->>observeInstall: answers
  observeInstall->>metricsAgent: render agent config + service unit for every metrics-enabled daemon
  observeInstall->>metricsAgent: load supervised service
  loop each scrape interval
    metricsAgent->>metricsAgent: scrape /metrics
    metricsAgent->>prometheus: remote_write samples
  end
  operator->>observeAudit: run audit
  observeAudit->>metricsAgent: verify service active + local /metrics reachable for every daemon
  observeAudit->>metricsAgent: read self-metrics for successful remote_write and bounded WAL
  observeAudit->>prometheus: check observer URL reachable
  observeAudit-->>operator: audit report
  grafana->>prometheus: query metrics
  Note over grafana,prometheus: charts populated in operator's Grafana
```

This phase shows how the shipper is installed, forwards the scraped metrics to your Prometheus, and is verified by the audit until your Grafana charts fill in.
