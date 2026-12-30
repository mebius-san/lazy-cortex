---
chapter_type: faq
summary: "Common operator questions about installing, running, and maintaining the lazycortex-observe metrics shipper."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-observe.install
  - lazy-observe.uninstall
  - lazy-observe.audit
source_sha: f20de49f0dbc27a2ad1ab8c23ac1963199dcf037
surface_sha: 7879e63eb4fa3db95326687045700c7ff2f82be5f7371c9367b86ab5d35615b1
code_sha: 67d2c0fdcd4ed6f5e86de29e6a4df1401e04a8cbbf5db8a636b328c3eadcca02
---
# Frequently asked questions

## What do I need before running the installer?

One thing unconditionally: `lazycortex-core` 5.12.0 or later (16.1.2 or later for the critical-incident alert), with `daemon.metrics.enabled: true` in your project's `.claude/lazy.settings.json`. `/lazy-core.daemon-setup` sets that up. When the installer goes on to install a shipper, it aborts with `core-metrics-disabled` if no daemon on this host has metrics enabled. A daemon that is enabled but currently stopped is only reported, and the install continues.

Two more, but only on the path where the installer actually installs a shipper. The binary of the agent you pick must be on your PATH: `alloy` or `grafana-alloy` for Grafana Alloy, `otelcol` or `otelcol-contrib` for the OpenTelemetry Collector. If it is missing, the installer prints the install instruction for your platform and stops so you can install it yourself. And you need a Prometheus-compatible `remote_write` URL pointing at an observer you already run (Grafana Cloud, self-hosted Mimir, VictoriaMetrics, etc.) — the plugin does not stand up the observer side.

A host where the pre-flight finds a *foreign* collector already scraping your daemons never installs a shipper: it switches into integrate mode, publishes a scrape-targets file for the stack you already run, and asks nothing — so it needs neither an agent binary nor a `remote_write` URL of its own.

---

## Why did the installer skip the shipper and say collection is already covered on this host?

Before asking a single question, `/lazy-observe.install` checks whether collection already works on this host. It counts an installed lazycortex-observe service, a live connection into one of your daemons' metrics ports, or at least two different scraper processes among `prometheus`, `otelcol`, `alloy`, and `grafana-agent`. One scraper process alone is not enough. What happens next depends on *whose* coverage it found:

`<core-cli>` in this FAQ stands for the core plugin's `bin/lazycortex-core` file, under the `installPath` that `~/.claude/plugins/installed_plugins.json` records for `lazycortex-core`, or in `plugins/claude/lazycortex-core/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

- **Our own shipper is already running** (the detected signals include an installed lazycortex-observe service unit) — the installer prints the signals and **leaves the shipper untouched**: the default on a working standalone install is to not re-render it. It does not abort, though: it skips every shipper step and still goes on to provision the Grafana dashboards and alert rules, so a plugin update reaches Grafana. Re-run with `--force-standalone` to re-render the shipper anyway.
- **A foreign collector is already running** (Prometheus, otelcol, Alloy, or grafana-agent you set up yourself — no observe service unit among the signals) — the installer no longer aborts here. It prints the detected signals and **switches into integrate mode automatically, without asking a single question**: it regenerates a Prometheus `file_sd` scrape-targets file so your existing stack picks up every local lazycortex-core daemon, installs no shipper at all, and records `mode = "integrate"` so future runs stay silent about it. The Grafana dashboards and alert rules are still provisioned in this mode. `/lazy-observe.install --integrate-only` forces this same mode explicitly on any host, and `/lazy-observe.install --force-standalone` installs the shipper anyway, alongside whatever is already running.

---

## I run lazycortex-core in more than one repo on this host. Does one install cover all of them?

Yes. `/lazy-observe.install` covers every metrics-enabled lazycortex-core daemon it finds on the host, not just the one in the repo you ran it from, so a single shipper service serves all of them. To add a new repo later, enable metrics for its daemon with `/lazy-core.daemon-setup`. What happens next depends on your mode:

- **Integrate mode**: the scrape-targets file is regenerated, so your existing stack picks the daemon up.
- **Your own lazycortex-observe shipper**: a plain re-run leaves the shipper untouched, so run `/lazy-observe.install --force-standalone` to re-render its config. Then restart the shipper so it reads the new targets: `launchctl kickstart -k gui/$UID/com.lazycortex.observe` on macOS, or `systemctl --user restart lazycortex-observe.service` on Linux. On macOS the re-run may report that the service is already loaded, which the restart covers.

`/lazy-observe.audit` only reads, so it never adds a daemon for you.

---

## Which agent should I pick — Alloy or otelcol?

Pick **Grafana Alloy** if you're already on the Grafana / Mimir stack. Pick **OpenTelemetry Collector** (`otelcol`) for everything else. Both agents scrape the same loopback endpoints and emit identical metric series shapes, so dashboards and alert rules work unchanged with either. Your choice is genuine config — it's collected once, persisted, and reused silently on every later `/lazy-observe.install` run (you won't be asked again). This question is only asked when a shipper is actually being installed — a host that auto-integrates with a foreign collector never sees it. To switch agents later, see "How do I change my agent kind, remote_write URL, or auth after the first install?" below.

---

## Does the installer set up my Grafana dashboards automatically?

Yes, if this host runs Grafana. `/lazy-observe.install` copies the dashboards this plugin ships into Grafana's provisioning directory, so they show up without a manual import. This happens in every mode: after a fresh shipper install, when your own shipper is already running and left untouched, and in integrate mode alongside a foreign collector. A plain re-run after a plugin update is therefore enough to refresh them. It resolves that directory in this order: a `grafana_dashboards_dir` value already on record, the config of a running `grafana server` process, then Grafana's packaged default locations. Grafana's own file provider reloads the directory on its normal interval — no restart, no import step, no question asked.

If this host has no local Grafana (or the probe can't find its provisioning tree), the step reports `skipped-no-grafana` and moves on — that's expected, not a failure, when your Grafana runs elsewhere. Import `plugins/claude/lazycortex-observe/dashboards/lazycortex-runtime.json` by hand in that case, or record the absolute provisioning path as `grafana_dashboards_dir` in `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml` and re-run the installer to have it deploy automatically next time.

---

## What does the dashboard's Providers table show?

It has one row per provider of each repo: the spent percent of its week, the spent percent of its five-hour window where the provider has one, and whether its jobs are waiting now. `claude` and a ChatGPT subscription report the percent themselves. For an API provider, the percent is the money the runtime's own sessions spent against the account's weekly limit, so sessions you start by hand are not counted. An empty cell means the percent is unknown or the provider has no such window. An API without a weekly limit is never stopped by spend.

---

## Does the installer set up Grafana alert rules too?

Yes, on the same hosts and in the same modes where it sets up dashboards, including the already-covered and integrate paths. After the dashboards, `/lazy-observe.install` writes one file, `lazycortex-runtime.yaml`, into Grafana's alerting provisioning directory, so an open critical incident or a silent scrape target reaches you through Grafana. The file installs two rules. `LazyCortexCriticalIncident` fires once per open critical incident, such as a stopped daemon, a dead job, or a daemon error, and closes when the runtime's error ledger closes the incident. A daemon stopped by a subscription limit lifts the stop itself, so it raises no alert. `LazyCortexNoMetricsScraped` fires when Prometheus cannot read a daemon's metrics, which would leave the first rule blind. The file also tells Grafana to delete the rules that earlier versions of the plugin installed; that takes effect at the same restart. The installer writes no contact point and no notification policy: Grafana sends an alert only to the contact point its notification policy names, and setting that up is yours. Rule UIDs never change, so a re-run updates the rules instead of adding copies.

The rules query your Prometheus data source by its UID, which the installer finds on its own and never asks for. It takes the only Prometheus data source with a `uid` beside the alerting directory, or the one marked default among several. If it cannot single one out this way, the step reports `skipped-no-datasource`; the fix is to record the UID as `grafana_datasource_uid` in `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml` and re-run. A host with no local Grafana reports `skipped-no-grafana`, which is expected, not a failure.

Grafana reads alert rules only at startup. If the rules are installed but Grafana shows none, restart Grafana.

---

## How do I change my agent kind, remote_write URL, or auth after the first install?

Agent kind, remote_write URL, and auth kind are all **read-first**: once `/lazy-observe.install` has collected and persisted a value, every later run reuses it silently — the wizard does not re-ask, and it does not offer a keep-or-overwrite choice either.

To change any of them, run `/lazy-observe.uninstall` first. When it asks about the answer file and token, choose `delete` instead of the default `keep`. That clears `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml` and `observe.token`. Then re-run `/lazy-observe.install` — with nothing on record, the wizard asks every question fresh (agent kind, remote_write URL, auth kind, and a new token if applicable), and the two agents emit identical metric series shapes so dashboards and alerts continue working across the switch.

---

## How do I rotate the bearer token?

Depends on how the token is sourced, which you chose during install:

- **`env` source**: nothing to do in the plugin. Change `LAZYCORTEX_OBSERVE_TOKEN` where your service manager hands it to the agent (for launchd, its `launchctl` environment), then restart the agent process, which reads the token at startup. Exporting it in a shell profile alone does not reach a service that launchd or systemd starts. `/lazy-observe.install` isn't involved.
- **`file` source (0600 file)**: because `auth_kind` is read-first (see above), simply re-running `/lazy-observe.install` will NOT prompt for a new token — it reuses the existing auth config silently. To rotate, run `/lazy-observe.uninstall`, choose `delete` when it asks about the answer file and token, then re-run `/lazy-observe.install`. The fresh wizard asks for auth kind and token again and writes the new 0600 token file.

The token is never written into `observe.toml` or any tracked file; it lives only in the token file or your environment.

---

## The installer says `core-metrics-disabled` even though I set `metrics.enabled: true`. What's wrong?

The installer builds its daemon list from the daemon service units installed on this host and reads each one's checkout settings. `core-metrics-disabled` means none of those checkouts has metrics enabled. Check that you ran `/lazy-core.daemon-setup` on this host, and that the flag is set in the checkout the daemon runs from.

The daemon also has to restart before it serves a newly enabled endpoint. Restart it with `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> daemon-unit restart --repo-root <checkout>`. It needs no password and works for a daemon started at login or at boot. Then re-run the installer.

---

## My observer was offline overnight. Will I lose those metrics?

Not within the agent's WAL (write-ahead log) limits. The Alloy config keeps samples for 12 hours by default and drops older ones. The OpenTelemetry Collector config enables a write-ahead log but sets no age limit. The agent buffers unsent samples in the WAL directory at `~/.local/share/lazycortex/observe/wal/`. Once the observer is back online, the agent drains the WAL automatically — no intervention needed. Run `/lazy-observe.audit` afterwards; if it reports `WARN oversized` on the WAL step, that's informational — it means the backlog was large but the drain is already under way. Do not delete the WAL directory manually unless you are willing to discard those samples.

---

## Can I run the shipper in a container without writing the token to disk?

Yes. When the installer asks for auth kind and token source, choose `env`. The agent will read the token from the `LAZYCORTEX_OBSERVE_TOKEN` environment variable at process start. Inject that variable from your container's secret manager (Kubernetes Secrets, Docker secrets, AWS Secrets Manager, etc.) — the token never lands on disk inside the container image or the WAL directory.

---

## Does uninstalling delete my observer URL and token?

No, not by default. `/lazy-observe.uninstall` removes the running service, the rendered agent config, and the service unit file, and it retires the plugin's Grafana alert rules. Grafana keeps a provisioned rule after its file is deleted, so the uninstaller rewrites the plugin's own `lazycortex-runtime.yaml` into delete entries and leaves the file in place; your own rule files are never touched, and the rules leave Grafana when it restarts. A later `/lazy-observe.install` writes the rules back. It asks whether to also delete the WAL and log directories (default: keep). It then asks separately whether to delete the answer file (`observe.toml`) and the token file — the default there is also keep. If you answer keep, a future `/lazy-observe.install` picks up your existing URL, auth choice, and username automatically and silently — no confirmation question, no re-asking. Choose `delete` only if you want a completely clean slate or need to change a previously-recorded value (see "How do I change my agent kind, remote_write URL, or auth after the first install?" above).

---

## What happens if I run `/lazy-observe.uninstall` on a host where the shipper was never installed?

Nothing breaks. An already-absent target is never an error: the service and config steps report `absent`, and the uninstaller asks about a directory or file only when it exists. A host where the installer ran in integrate mode has no shipper but can still have an answer file and Grafana alert rules. There the uninstaller retires the rules and asks before deleting the answer file.

---

## How do I check whether the pipeline is working end-to-end?

Run `/lazy-observe.audit`. It runs eight checks in sequence and writes nothing — it never restarts a service, edits a config, or touches WAL/answer-file contents, and its report is its only output. The checks: it reads your answer file (or, if that file is absent, checks whether collection is already working on this host anyway — see the next question), confirms the service unit is loaded and the agent process is up, verifies every local lazycortex-core daemon's `/metrics` endpoint contains `lazycortex_runtime_*` series, checks the agent's own self-metrics for a non-zero remote_write success rate (or, in integrate mode, that the scrape-targets file exists and matches the daemon count), reaches out to your observer URL to confirm it's reachable, reports the WAL directory size, and finally compares the Grafana alert rules installed on this host with the ones the installer would write now (`PASS current`, or `WARN missing` / `WARN stale` with the fix: run `/lazy-observe.install`, then restart Grafana; a host with no Grafana is `INFO skipped-no-grafana`; rules you retired with `/lazy-observe.uninstall` show as `INFO removed`, which needs no repair, and `/lazy-observe.install` brings them back; `WARN skipped-no-datasource` means no single Prometheus data source was found, so record its UID as `grafana_datasource_uid` in `observe.toml` and re-run the installer). Each check resolves to `PASS`, `INFO`, `WARN`, or `FAIL` with a one-line suggested fix — `INFO` marks a check that found nothing actionable, such as a WAL directory that hasn't been written to yet. It is safe to run at any time.

---

## The audit reports `WARN covered-unconfigured` instead of `FAIL not-installed`. What's the difference?

`FAIL not-installed` means there is no `observe.toml` answer file and the audit finds nothing collecting this host's metrics. `WARN covered-unconfigured` is a narrower, less urgent finding: when the audit can't find an `observe.toml` answer file, it doesn't stop there — it checks whether metrics are being collected anyway, the same way the installer's pre-flight does. If a foreign collector (Prometheus, otelcol, Alloy, or grafana-agent) is already scraping this host but observe has never recorded that fact, the audit reports `WARN` rather than `FAIL`, because your metrics are, in fact, flowing. The fix in both cases is `/lazy-observe.install` — on a `covered-unconfigured` host it detects the existing coverage and records integrate mode automatically, with no questions asked.

---

## The audit reports `FAIL no-lazycortex-series` even though the endpoint is up. What's happening?

The `/metrics` endpoint answers, but the daemon has not dispatched a routine yet, so it has no `lazycortex_runtime_*` samples. Wait for the first tick, then re-run `/lazy-observe.audit`.

---

## What's the `lazycortex_runtime_incidents_total` series, and what do the new alerts watch?

`lazycortex_runtime_incidents_total` (labeled by `repo`, `kind`, and `cause`) counts incidents opened in the runtime's error ledger — the same journal `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> error-list` reads from. It ships alongside the job outcome series (`lazycortex_runtime_expert_jobs_total`) and queue-depth series (`lazycortex_runtime_queue_depth`) you already had; there's nothing to configure — the shipper forwards it along with the other runtime series.

This release also tightens what counts as a finished job: the runtime is fail-closed, so an expert response that's missing `outcome`, carries an unrecognized value, or otherwise doesn't prove the work completed is now counted `failed` rather than `done` in `expert_jobs_total`. Silence from an expert is a failure, not a free pass.

The alerts do not count this series. Two alerts ship in `plugins/claude/lazycortex-observe/alerts/lazycortex-runtime.rules.yml`. `LazyCortexCriticalIncident` watches `lazycortex_runtime_critical_incident_opened_timestamp`, which carries one series for each critical incident that is still open, so you get one alert per incident and it goes away when the incident closes. `LazyCortexNoMetricsScraped` fires when a lazycortex scrape target has been unreachable for 10 minutes. Each alert's description tells you what to do next: for example, run `/lazy-runtime.recover` for a stopped daemon, or `/lazy-observe.audit` when no metrics arrive. On a host with local Grafana, `/lazy-observe.install` also provisions Grafana alert rules (see "Does the installer set up Grafana alert rules too?" above).

---

## I already have a shipper loaded under the same launchctl label. What do I do?

Run `/lazy-observe.uninstall` first. The uninstaller will call `launchctl bootout` (or `systemctl --user disable` on Linux) to remove the existing service cleanly, then you can re-run `/lazy-observe.install`. If you skipped uninstall and the installer failed with "already loaded", the service may still be running normally — check with `/lazy-observe.audit` before uninstalling to decide whether the existing config is worth keeping.
