---
name: lazy-observe.install
description: "Run when the operator asks to start shipping lazycortex runtime metrics off this host, to point the local daemons at their Prometheus / Mimir, or after `/lazy-observe.audit` reports `not-installed` or `covered-unconfigured`. When a foreign collector already covers the host, it integrates with that collector instead of installing a shipper."
allowed-tools: Read, Write, Edit, Glob, Bash(mkdir -p *), Bash(chmod *), Bash(launchctl *), Bash(systemctl *), Bash(test *), Bash(date *), Bash(brew *), Bash(which *), Bash(curl *), Bash(uname *), Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), AskUserQuestion, Agent
---
# Install lazy-observe

Bring up a Prometheus-format metrics shipper on the current host that scrapes every local lazycortex-core daemon's `/metrics` endpoint and forwards via `remote_write` to the operator's observer (self-hosted Prometheus / Mimir / etc.).

The plugin ships **observer-server-blind** templates only. This skill collects operator-private values (URL, token, basic-auth username, agent kind) at install time and persists them under `${XDG_CONFIG_HOME:-~/.config}/lazycortex/` — never in the plugin tree, never in tracked settings. These are GENUINE config that cannot be derived; the questions stay, but they are **read-first** — a value already on record is reused silently and never re-asked.

**Invocation modes** (from the skill arguments):

- *(no flag)* — full pre-flight: a foreign collector already covering the host switches the run into integrate mode automatically; our own already-installed shipper is left untouched. In every mode the run still provisions the Grafana dashboards and alert rules (Steps 10.5–10.6), so a plugin update reaches Grafana.
- `--integrate-only` — do not install a shipper at all; regenerate the Prometheus file_sd scrape-targets file and print the one-time `file_sd_configs` snippet for the operator's existing Prometheus.
- `--force-standalone` — skip the pre-flight verdict and install the shipper anyway (the findings are still printed).

## File-sync policy (applies to every file this skill renders)

Every file this skill renders or writes (agent config, service unit from shipped templates) follows three cases — no per-file "install?" prompt, no drift wizard:

1. **Absent or unchanged** — target missing, or byte-identical to the freshly-rendered version → write silently. State `rendered` / `unchanged`.
2. **Locally changed but cleanly mergeable** — target diverged, but re-rendering only overwrites the generated region while every operator-owned value is preserved (no contradiction) → render silently. State `rendered`.
3. **Genuine conflict** — the same region was changed both locally and in the freshly-rendered version in ways that cannot be reconciled automatically → the ONLY case that asks. The site that hits one prints the four context items before the call, filled from the run: **Where** — `/lazy-observe.install · Step <N> — <title>`; target the rendered file's path. **Found** — the local region quoted beside the freshly-rendered region. **Why asking** — both sides changed the same region and the skill cannot tell which should survive. **Answers** — `take-rendered` — the rendered region replaces the local one now, operator-owned values elsewhere stay, not re-asked while the file matches the render; `keep-local` — the file stays byte-for-byte, nothing is persisted so the next run asks again while the conflict persists. Then `AskUserQuestion`: header `"<file basename> conflict"`, question `"<file path> has a local change in <region> that the re-render also changes. Take the rendered version or keep the local one?"`, options `take-rendered` / `keep-local` with those descriptions.

"Conflict" means you cannot determine what should survive — not merely "the bytes differ". Re-rendering = overwrite the generated region, preserve operator-owned values; no contradiction → no question.

## Read-first config (never re-ask)

Genuine config (`agent_kind`, `remote_write_url`, `auth_kind`, `basic_auth_username`) lives under `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml`. Before any config question, read that file — `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" read-answers)` prints it as JSON (`{}` when absent): if the value is already on record, reuse it silently and SKIP the question (outcome `kept-existing`). Ask only when nothing is on record. Persist every collected answer back so the next run is silent.

## Execution discipline (MANDATORY — read before any action)

This skill has 15 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 0 — Detect existing coverage (pre-flight)`
   - `Step 0.5 — Integrate-only: publish scrape targets`
   - `Step 1 — Detect host`
   - `Step 2 — Verify lazycortex-core metrics endpoints`
   - `Step 3 — Collect agent kind`
   - `Step 4 — Collect remote_write URL`
   - `Step 5 — Collect auth kind + credentials`
   - `Step 6 — Persist non-secret answers`
   - `Step 7 — Render agent config`
   - `Step 8 — Render + install service unit`
   - `Step 9 — Detect or guide install of agent binary`
   - `Step 10 — Load service + smoke test`
   - `Step 10.5 — Provision Grafana dashboards`
   - `Step 10.6 — Provision Grafana alert rules`
   - `Step 11 — Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it" (e.g. `installed`, `unchanged`, `skipped-per-user-choice`, `aborted`). No-ops count only with an explicit outcome.
3. **Do not reach the Report step until the ledger shows every prior task `completed` or `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 0 — Detect existing coverage (pre-flight)

**Before any question**, check whether metric collection is already working on this host:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" detect-coverage)
```

The probe is read-only and looks at three local signal classes: an installed lazycortex-observe service unit, running scraper processes (prometheus / otelcol / alloy / grafana-agent), and live established connections to the daemons' metrics ports. A lone scraper process does NOT flip the verdict (it may serve something unrelated); an observe unit, an active scrape connection, or two independent process signals do.

- **Verdict `clear`** → state `clear`, mark Step 0.5 `skipped-not-integrate`, continue with Step 1.
- **Verdict `already-covered`, no flag, signals include `observe-service-unit-installed`** → our own shipper already runs here; print the signals and **leave the shipper untouched**: mark Steps 0.5–10 `skipped-already-covered` and continue with Step 10.5. The default action on our own working shipper is to not touch it; `--force-standalone` re-renders it anyway. The Grafana steps 10.5–10.6 still run.
- **Verdict `already-covered`, no flag, no `observe-service-unit-installed` signal** → a foreign collector (local or remote Prometheus / otelcol / alloy) already collects this host's metrics. Coverage in fact, not `observe.toml`, is the state that counts — **switch into integrate mode automatically, without asking a single question**: print the signals, state `auto-integrate`, persist `mode = "integrate"` into `observe.toml` via `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" set-answer mode=integrate)`, continue with Step 0.5.
- **Verdict `already-covered`, `--force-standalone`** → print the signals, state `force-standalone`, continue with Step 1.
- **`--integrate-only`** (any verdict) → state `integrate-mode`, persist `mode = "integrate"` into `observe.toml` via `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" set-answer mode=integrate)`, continue with Step 0.5.

Outcome: `clear` / `already-covered-aborted` / `auto-integrate` / `force-standalone` / `integrate-mode`.

## Step 0.5 — Integrate-only: publish scrape targets

Runs only in integrate mode (explicit `--integrate-only`, or Step 0's `auto-integrate` on a host a foreign collector covers); otherwise `skipped-not-integrate`.

No shipper, no service unit, no agent binary. Regenerate the host's scrape-targets file through the core CLI:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" write-scrape)
```

Then print the one-time snippet the operator adds to their existing Prometheus config (after this single edit, new daemons appear with no further manual changes — the targets file is regenerated by `lazy-core.install` whenever a daemon gains metrics):

```yaml
  - job_name: lazycortex-runtime
    file_sd_configs:
      - files:
          - <path printed by the command above>
        refresh_interval: 30s
```

Mark Steps 1–10 `skipped-integrate-mode` and continue with Step 10.5: the Grafana dashboards and alert rules are provisioned in integrate mode too.

Outcome: `published-<count>-targets` / `skipped-not-integrate`.

## Step 1 — Detect host

Call `uname -s`. Map:

- `Darwin` → use launchd (`com.lazycortex.observe.plist.j2`).
- `Linux` → use systemd user unit (`lazycortex-observe.service.j2`).
- anything else → abort with outcome `unsupported-platform`.

Outcome: `darwin` / `linux` / `unsupported-platform`.

## Step 2 — Verify lazycortex-core metrics endpoints

List every metrics-enabled daemon on this host and probe each endpoint:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" smoke)
```

One line per daemon, `<repo_label> <addr> <True|False>`, then `none-registered` or `done`.

- **No metrics-enabled daemons registered** → no scrape set exists; tell the operator to enable metrics via `/lazy-core.daemon-setup` (its Step 6 provisions the port and label) and abort with outcome `core-metrics-disabled`.
- **Some endpoints down** → the daemons may simply be stopped; report each `repo_label → False` line and continue (the shipper config still covers them; scrapes succeed once the daemon starts).

Outcome: `reachable-<N>-of-<M>` / `core-metrics-disabled`.

## Step 3 — Collect agent kind

Read `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml` first (per Read-first config). If `agent_kind` is already on record, reuse it silently and skip the question (outcome `kept-existing`).

Otherwise print the context, then ask (single question, two options):

```
Context (print before asking):
- Where: /lazy-observe.install · Step 3 — Collect agent kind; target ${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml
- Found: observe.toml <absent | present without agent_kind>; host <darwin|linux> (Step 1); <N> of <M> daemon metrics endpoints reachable (Step 2)
- Why asking: the shipper that scrapes the local daemons and forwards to the observer is operator infrastructure nothing on disk derives
- Answers: `Grafana Alloy` — agent config rendered from alloy.river.j2 (Step 7); recommended for Grafana Cloud / Mimir-stack operators; `OpenTelemetry Collector` — rendered from otelcol.yaml.j2; vendor-neutral, recommended for everyone else. Either is persisted as agent_kind in observe.toml (Step 6) and never re-asked
AskUserQuestion: header "Agent kind", question "Which metrics shipper should run on this host and forward the lazycortex daemons' metrics to your observer?", options `Grafana Alloy` / `OpenTelemetry Collector` with those descriptions.
```

Persist the choice as `agent_kind` ∈ `{alloy, otelcol}`.

Outcome: `alloy` / `otelcol` / `kept-existing`.

## Step 4 — Collect remote_write URL

Read `observe.toml` first. If `remote_write_url` is already on record, reuse it silently and skip the question (outcome `kept-existing`) — do NOT re-prompt to keep-or-overwrite.

Otherwise print the context, then ask (single free-form prompt):

```
Context (print before asking):
- Where: /lazy-observe.install · Step 4 — Collect remote_write URL; target ${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml
- Found: observe.toml <absent | present without remote_write_url>; agent_kind <alloy|otelcol> (Step 3)
- Why asking: the observer's remote_write endpoint is operator infrastructure nothing on disk derives
- Answers: a URL — validated as http(s)://…, persisted as remote_write_url in observe.toml (Step 6), rendered into the agent config (Step 7), never re-asked; a value that does not parse is rejected and asked again
AskUserQuestion: header "remote_write URL", question "What is the Prometheus remote_write endpoint URL of your observer (Prometheus / Mimir / …) that the <agent_kind> shipper on this host should forward to?", free-form answer.
```

Validate that it parses as `http(s)://...`. Persist as `remote_write_url`.

Outcome: `collected` / `kept-existing`.

## Step 5 — Collect auth kind + credentials

Read `observe.toml` first. If `auth_kind` (and `basic_auth_username` when applicable) is already on record, reuse it silently and skip both the kind and source questions (outcome `kept-existing`) — the operator's token continues to be sourced from the env var or 0600 file as previously recorded.

Otherwise print the context, then ask (single question, three options):

```
Context (print before asking):
- Where: /lazy-observe.install · Step 5 — Collect auth kind + credentials; target ${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml
- Found: observe.toml <absent | present without auth_kind>; remote_write_url <url> (Step 4)
- Why asking: how the observer at <url> authenticates remote_write is operator infrastructure nothing on disk derives
- Answers: `Bearer token` — token sourced from the LAZYCORTEX_OBSERVE_TOKEN env var or a 0600 file at ${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.token; a token-source follow-up comes next; `Basic auth` — username collected here, password sourced the same way as bearer; same follow-up; `None` — no auth (e.g. mTLS-fronted observer or in-VPC plain HTTP), no follow-up. Each is persisted as auth_kind in observe.toml (Step 6) and never re-asked; the secret itself is never written there
AskUserQuestion: header "Auth kind", question "How does the observer at <url> authenticate remote_write from this host?", options `Bearer token` / `Basic auth` / `None` with those descriptions.
```

If bearer or basic, print the context, then ask a follow-up for token-source:

```
Context (print before asking):
- Where: /lazy-observe.install · Step 5 — Collect auth kind + credentials; target ${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.token
- Found: auth_kind <bearer|basic> just chosen for <url>; observe.token <present|absent>
- Why asking: the secret must come from somewhere the service unit can read, and only the operator knows where it will live
- Answers: `env` — the operator exports LAZYCORTEX_OBSERVE_TOKEN themselves, nothing written; `file` — one more prompt collects the token value once and the `write-token` subcommand writes it 0600 to observe.token. The source is recorded with the auth answers and never re-asked; the token value is never written into observe.toml
AskUserQuestion: header "Token source", question "Where should the <bearer|basic> secret for <url> come from on this host?", options `env` / `file` with those descriptions.
```

On `file`, prompt for the token value once — context printed first: Where — the same step, target `observe.token`; Found — `observe.token` `<present|absent>`; Why asking — the value is a secret only the operator holds; Answer — written 0600 by `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" write-token <<< '<token>')` (the value travels on stdin, never as an argument), never into the answer file, never re-asked while the file exists — then run that command. Never write the token into the answer file.

Outcome: `bearer-env` / `bearer-file` / `basic-env` / `basic-file` / `none` / `kept-existing`.

## Step 6 — Persist non-secret answers

Persist the collected answers in one call — every pair is merged into what is already on record, and the command prints the resulting file as JSON:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" set-answer agent_kind=<kind> remote_write_url=<url> auth_kind=<kind> mode=<mode> scrape_interval=15s wal_max_age=12h host_kind=<host>)
```

Keys:

- `agent_kind`
- `remote_write_url`
- `auth_kind` ∈ `{bearer, basic, none}`
- `basic_auth_username` (only if auth_kind = basic)
- `mode` ∈ `{standalone, integrate}` (default `standalone`)
- `scrape_interval` (default `15s`)
- `wal_max_age` (default `12h`)
- `host_kind` ∈ `{darwin, linux}`

The scrape-target SET is never stored here — it is derived from the daemon registry (core CLI `daemon-list`) at render time, so daemons added later are picked up by a plain re-run.

The command refuses to write any key named `token` or `LAZYCORTEX_OBSERVE_TOKEN` — defense-in-depth against accidental secret leakage.

Outcome: `persisted` (path: `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml`).

## Step 7 — Render agent config

Render the agent config from the shipped template:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" render-config <template> --target <target> --agent-kind <agent_kind>)
```

- `<template>` = `alloy.river.j2` if `agent_kind=alloy`, else `otelcol.yaml.j2`.
- `<target>` = `${XDG_DATA_HOME:-~/.local/share}/lazycortex/observe/agent.river` or `agent.yaml`.
- The template variables come from the answer file (Step 6); `--agent-kind` adds `scrape_targets_block` — the multi-target lines covering every metrics-enabled daemon on this host. A `--var key=value` pair overrides any variable.
- The command prints `{"path", "outcome"}` with `outcome` = `rendered` / `unchanged` (a target already byte-identical to the fresh render is left untouched).

Apply the File-sync policy to `target`: absent / unchanged → write silently; locally edited but the generated region overwrites cleanly with operator-owned values preserved → render silently; only a genuine conflict asks. No per-file "overwrite?" prompt.

Outcome: `rendered` / `unchanged`.

## Step 8 — Render + install service unit

Two paths by host, both through the same `render-config` subcommand as Step 7 (no `--agent-kind` — a unit file carries no scrape block), each variable passed as a `--var key=value` pair; a list value such as `agent_args` is written as JSON (`--var 'agent_args=["run", "--config", "<path>"]'`):

- **darwin**: `render-config com.lazycortex.observe.plist.j2 --target ~/Library/LaunchAgents/com.lazycortex.observe.plist`. Vars: `agent_binary`, `agent_args`, `rendered_config_path` (from Step 7), `wal_dir`, `log_dir`, `home`, `token_source`, `token_file`.
- **linux**: `render-config lazycortex-observe.service.j2 --target ~/.config/systemd/user/lazycortex-observe.service`. Vars: `agent_binary`, `agent_args`, `rendered_config_path`, `wal_dir`, `log_dir`, `env_file`.

Apply the File-sync policy to the rendered unit file (per Step 7) — silent render on absent / unchanged / cleanly-overwritable, ask only on genuine conflict.

Outcome: `rendered` / `unchanged`.

## Step 9 — Detect or guide install of agent binary

Run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" find-agent <agent_kind>)` — it prints `{"kind", "path"}`, `path` being `null` when no binary is on `PATH`. If missing:

- **darwin**: print `brew install grafana/grafana/alloy` (or `otelcol-contrib`) and abort with outcome `agent-binary-missing-instructions-printed`. Never run `brew install` automatically — operator decides.
- **linux**: print the distro-specific install instruction (Debian/Ubuntu: `apt install grafana-alloy` from Grafana's repo; Fedora: `dnf install ...`). Abort with same outcome.

If present, capture its absolute path and proceed.

Outcome: `present` / `agent-binary-missing-instructions-printed`.

## Step 10 — Load service + smoke test

Load the unit — the command picks launchd or systemd by host and prints `{"ok", "stderr"}`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" load-service)
```

(`--plist <path>` overrides the default `~/Library/LaunchAgents/com.lazycortex.observe.plist` on darwin.)

Then poll for up to 30s until at least one daemon's body contains `lazycortex_runtime`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" wait-metrics --timeout 30)
```

It prints the final `<repo_label> <addr> <True|False>` line per target from Step 2, then `up` or `not-up`. On `not-up`, surface the agent binary's own self-metrics endpoint (Alloy: `http://127.0.0.1:12345/-/ready`; otelcol: `http://127.0.0.1:8888/metrics`) for the operator to debug.

Outcome: `up` / `loaded-but-not-up`.

## Step 10.5 — Provision Grafana dashboards

Copy the dashboards this plugin ships into the host Grafana's provisioning tree, so a dashboard edit reaches Grafana without a manual import:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" deploy-dashboards)
```

The target is resolved in this order (`Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" dashboards-dir)` prints it as `{"dir"}` on its own, for a look before deploying): a `grafana_dashboards_dir` entry in the answer file, the config of a running `grafana server` process, then the packaged `grafana.ini` locations. A relative `provisioning` path resolves against Grafana's homepath, and the target is `<provisioning>/dashboards`.

The step writes dashboard JSON and nothing else — it never creates or edits a provisioning provider, `grafana.ini`, or any other Grafana-owned file. A host with no Grafana provisioning directory is not an error: report the skip and move on. When the operator's Grafana keeps its dashboards somewhere the probe cannot reach, record the absolute path as `grafana_dashboards_dir` in `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml` and re-run.

Grafana's own file provider reloads the directory on its configured interval, so no restart and no import is needed.

Outcome: `installed` / `unchanged` / `skipped-no-grafana`.

## Step 10.6 — Provision Grafana alert rules

Write the plugin's alert rules into the host Grafana's alerting provisioning directory, so an open critical incident of the error ledger or a silent scrape target reaches the operator through Grafana:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" deploy-alerts)
```

It prints `{"outcome", "dir", "file", "datasource_uid", "reason"}`. The directory is found the same way as the dashboards directory, with the subdirectory `alerting` (`Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" alerts-dir)` prints it as `{"dir"}`): a `grafana_alerting_dir` entry in the answer file, the config of a running `grafana server` process, then the packaged `grafana.ini` locations.

The rules query the host's Prometheus data source by its UID, which the step finds itself and never asks for: a `grafana_datasource_uid` entry in the answer file wins; otherwise it reads the `datasources` directory beside the alerting directory and takes the one data source of type `prometheus`, or the one marked `isDefault` among several. Only the `name`, `type`, `uid` and `isDefault` lines of those files are read.

The step writes one file, `lazycortex-runtime.yaml`, and nothing else: no contact point, no notification policy, no `grafana.ini`. Its rule UIDs never change, so a re-run updates the rules instead of adding copies.

It installs two rules. `LazyCortexCriticalIncident` fires once per open incident of severity `crit` — a stopped daemon, a dead job, a daemon error — and closes when the error ledger closes the incident. A daemon stopped by a subscription limit lifts the stop itself, so that incident is `info` and raises no alert. `LazyCortexNoMetricsScraped` fires when Prometheus cannot read a daemon's metrics for 10 minutes, which would leave the first rule blind. The file also carries `deleteRules` entries for the rules earlier versions installed, so Grafana drops them on the same restart. The step installs the rules again on a host where `/lazy-observe.uninstall` retired them.

A host with no Grafana provisioning directory is not an error: report the skip and move on.

Grafana reads alert rules only at startup. On `installed`, tell the operator that the rules take effect after Grafana restarts, and that Grafana sends an alert only to the contact point its notification policy names; setting that up is the operator's.

Outcome: `installed` / `unchanged` / `skipped-no-grafana` / `skipped-no-datasource`.

## Step 11 — Report

Render a markdown report. Severity: `PASS` / `WARN` / `FAIL`. One line per Step 0–10.6 with its outcome word. Include the answer-file path, rendered-config path, service-unit path (or the file_sd snippet in integrate mode), the smoke-test summary, the Grafana dashboards directory and the alert rules file (or each skip reason).

Outcome: `reported`.

## Failure modes

- **`/lazy-observe.install` reports `skipped-no-grafana`** — the probe found no Grafana provisioning directory on this host → cause: Grafana is not installed here, is not running, or keeps its provisioning tree outside the probed locations → fix: record the absolute dashboards directory as `grafana_dashboards_dir`, and the alerting directory as `grafana_alerting_dir`, in `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml` and re-run. A host that renders dashboards in a remote Grafana needs no fix — the skip is correct there.
- **`/lazy-observe.install` reports `skipped-no-datasource` for the alert rules** — the alerting directory exists but no single Prometheus data source with a `uid` was found beside it → cause: no `prometheus` data source is provisioned from a file, it carries no `uid`, or several are provisioned and none is marked `isDefault` → fix: record the data source's UID as `grafana_datasource_uid` in `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml` and re-run.
- **The alert rules are installed but Grafana shows none** — cause: Grafana reads alert rules only at startup → fix: restart Grafana.
- **`/lazy-observe.install` skips the shipper steps saying "collection is already covered on this host"** — the Step 0 pre-flight found our own shipper unit already installed (its signals are listed in the output) → this is the intended default on a working standalone install, and the Grafana dashboards and alert rules are still provisioned; re-run with `--force-standalone` to re-render the shipper anyway. A foreign collector never produces this abort — it auto-switches the run into integrate mode instead.
- **Step 2 aborts: "no metrics-enabled daemons registered"** — no local daemon has `daemon.metrics.enabled: true` → enable metrics via `/lazy-core.install` (its metrics step allocates the port and label), then re-run.
- **Operator already has a different shipper running on the same launchctl label / unit name** — symptom: `bootstrap` / `enable` errors with "already loaded" → cause: previous install or operator-managed copy → fix: run `/lazy-observe.uninstall` first, then re-run install.
- **lazycortex-core daemon down** — symptom: Step 2 returns `core-metrics-disabled` even after enabling `metrics.enabled: true` → cause: daemon not started or not reloaded after settings flip → fix: restart the daemon from its checkout: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> daemon-unit restart --repo-root <checkout>`, where `<core-cli>` is the core plugin's `bin/lazycortex-core` file. It needs no password and works for a daemon started at login or at boot.
- **remote_write 401/403 in agent self-metrics** — symptom: `prometheus_remote_storage_failed_samples_total` non-zero in agent's own scrape → cause: token wrong, expired, or missing scope → fix: rotate via `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" write-token <<< '<new token>')` and reload the service.
