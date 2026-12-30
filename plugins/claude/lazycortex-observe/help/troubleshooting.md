---
chapter_type: troubleshooting
summary: "Common failure modes across lazycortex-observe install, uninstall, and audit — symptoms, likely causes, and fixes."
last_regen: 2026-12-30
diagram_spec:
  anchor: "Diagnostic flowchart"
  request: "Decision tree rooted at the operator's situation: top-level branch on whether the shipper is installed at all (answer file present?); if not-installed, branch further on whether the Step 0 pre-flight found an already-covered host (routes to --integrate-only or --force-standalone guidance) versus a genuinely clear host (routes to plain install); if installed, branch on whether the host runs in integrate mode (scrape-targets file present and current vs missing/stale) or standalone mode — standalone then branches on whether the service is active, whether local /metrics is reachable, whether agent self-metrics show successful remote_write (token vs observer-reachability vs WAL-recovery sub-branches), and whether WAL is oversized. Separate top-level branch for uninstall failures (launchctl error 5 vs systemctl unit-not-found). Each leaf cites the troubleshooting entry that resolves it."
  kind_hint: decision-tree
source_skills:
  - lazy-observe.install
  - lazy-observe.uninstall
  - lazy-observe.audit
source_sha: f20de49f0dbc27a2ad1ab8c23ac1963199dcf037
surface_sha: 7879e63eb4fa3db95326687045700c7ff2f82be5f7371c9367b86ab5d35615b1
code_sha: 67d2c0fdcd4ed6f5e86de29e6a4df1401e04a8cbbf5db8a636b328c3eadcca02
---
# Troubleshooting

Some fixes below run a command directly. In them `<core-cli>` is the core plugin's `bin/lazycortex-core` file, `<observe-plugin>` is the installed `lazycortex-observe` plugin directory, and `<checkout>` is the repository whose daemon you mean. Claude Code can run these commands for you.

Re-running `/lazy-observe.install` with no flags on a host where the pre-flight finds the shipper unit (loaded on macOS, active on Linux) only refreshes the Grafana dashboards and alert rules. It does not re-render the agent config, rotate the token, or change the URL or authentication.

---

## Install skips the shipper steps: "collection is already covered on this host"

**Symptom**: `/lazy-observe.install` prints a list of detected signals — specifically an already-installed lazycortex-observe service unit — and asks no questions. It marks the shipper steps (0.5 through 10) `skipped-already-covered`, leaves the running shipper untouched, and carries on to Step 10.5 and Step 10.6, which provision the Grafana dashboards and alert rules. It does not stop at the pre-flight.

**Likely cause**: The Step 0 pre-flight found lazycortex-observe's own shipper unit already registered on this host. Registering a second copy under the same launchctl label / unit name would fail, and touching a working shipper gains nothing, so the skill leaves it alone by default. The Grafana steps still run so that a plugin update reaches your dashboards and alert rules. This only happens for our own already-installed shipper — a foreign collector (Prometheus, otelcol, Alloy, or grafana-agent already scraping this host, with no lazycortex-observe unit of its own) switches the run into integrate mode instead; see the next entry.

**Fix**: Nothing to fix — this is the intended behavior on a host that already runs the shipper. Check the Step 10.5 and Step 10.6 lines in the report to confirm the dashboards and alert rules were provisioned (or skipped for a reason covered in the entries below). If you want to re-render the shipper anyway, for example after a template change, run `/lazy-observe.install --force-standalone`. The forced run reuses the recorded agent kind, URL, and authentication without asking. Its load step does not reload a service that is already loaded, so restart the shipper yourself afterwards: `launchctl kickstart -k gui/$UID/com.lazycortex.observe` on macOS, or `systemctl --user restart lazycortex-observe.service` on Linux. If the service unit file itself changed, a restart is not enough on macOS; run `/lazy-observe.uninstall` and then the install again. On Linux run `systemctl --user daemon-reload` before the restart.

To change a recorded URL, record the new value first with `"${LAZYCORTEX_PYTHON:-python3}" <observe-plugin>/bin/install.py set-answer remote_write_url=<url>`, then run the forced install and restart the shipper.

---

## Install silently switches into integrate mode without asking

**Symptom**: `/lazy-observe.install` with no flags prints detected coverage signals, states outcome `auto-integrate`, writes `mode = "integrate"` into `observe.toml`, and jumps straight to publishing a scrape-targets file — no shipper gets installed and no question is asked.

**Likely cause**: The Step 0 pre-flight found signs of a foreign collector, with no lazycortex-observe service unit present. The signs are a live connection into a daemon's metrics port, or at least two different scraper processes (Prometheus, otelcol, Alloy, grafana-agent) running on the host. Coverage in fact — not whether `observe.toml` exists — is what the pre-flight acts on, so it switches the run into integrate mode automatically instead of asking or aborting.

**Fix**: This is the intended default — a host already covered by another stack gets fed a scrape-targets file, not a second shipper. If you want a dedicated lazycortex-observe shipper anyway, re-run `/lazy-observe.install --force-standalone`.

---

## The audit reports "not-installed"

**Symptom**: `/lazy-observe.audit` immediately returns `FAIL not-installed` and skips all subsequent checks.

**Likely cause**: The answer file at `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml` is absent, and the audit's own coverage probe (the same one install runs) found nothing collecting this host's metrics either. The shipper has never been installed on this host, no foreign collector covers it, or the answer file was deleted during a previous uninstall.

**Fix**: Run `/lazy-observe.install`. It walks through all setup steps and writes the answer file before loading the service.

---

## The audit reports "covered-unconfigured"

**Symptom**: `/lazy-observe.audit` reports `WARN covered-unconfigured` on Step 1 and skips all subsequent checks.

**Likely cause**: The answer file is absent, but the audit's coverage probe found this host is already covered by a foreign collector — collection is working, the audit just has no record of it because install was never run here.

**Fix**: Run `/lazy-observe.install`. It re-detects the same coverage and records integrate mode automatically, without asking any questions.

---

## The audit reports a missing or stale scrape-targets file (integrate mode)

**Symptom**: On a host installed with `/lazy-observe.install --integrate-only`, `/lazy-observe.audit` reports `FAIL scrape-file-missing` or `WARN scrape-file-stale` on Step 5.

**Likely cause**: In integrate mode there is no local shipper — instead the operator's existing Prometheus reads a file_sd scrape-targets file at `${XDG_CONFIG_HOME:-~/.config}/lazycortex/scrape-targets.json`. That file is either missing, or its entry count no longer matches the daemons currently registered on this host (one was added or removed since the file was last generated).

**Fix**: Re-run `/lazy-observe.install --integrate-only`. It regenerates the scrape-targets file from the current daemon registry and prints the `file_sd_configs` snippet again — no other setting changes.

---

## Service unit shows as inactive

**Symptom**: `/lazy-observe.audit` reports `FAIL inactive` on the service-unit check (Step 2). On macOS `launchctl print gui/$UID/com.lazycortex.observe` shows a state other than `running`; on Linux `systemctl --user is-active lazycortex-observe.service` returns `inactive` or `failed`.

**Likely cause**: The agent process crashed at startup or was stopped externally. The service unit is registered but not running.

**Fix**: Check the agent's logs before restarting — on macOS open `~/Library/Logs/lazycortex-observe/`, on Linux run `journalctl --user -u lazycortex-observe.service`. Once you understand the crash reason, restart via `launchctl kickstart -k gui/$UID/com.lazycortex.observe` (macOS) or `systemctl --user restart lazycortex-observe.service` (Linux).

---

## Agent process is gone but service thinks it's running

**Symptom**: `/lazy-observe.audit` reports `FAIL no-pid` on the agent-process check (Step 3). The service unit is loaded and shows an active state, but the actual process has exited.

**Likely cause**: The agent binary crashed after startup — the supervisor has not yet restarted it, or it is crash-looping and the supervisor gave up.

**Fix**: Inspect the agent's stderr log: `~/Library/Logs/lazycortex-observe/` on macOS or `journalctl --user -u lazycortex-observe.service` on Linux. A common cause is a config rendering error. Run `/lazy-observe.install --force-standalone` to regenerate the agent config, then restart the shipper with `launchctl kickstart -k gui/$UID/com.lazycortex.observe` (macOS) or `systemctl --user restart lazycortex-observe.service` (Linux).

---

## Local /metrics endpoint is unreachable

**Symptom**: `/lazy-observe.audit` reports `FAIL endpoint-down` on the local-metrics check (Step 4). `curl http://127.0.0.1:9464/metrics` (or whichever port this host's daemon was allocated) hangs or returns a connection-refused error.

**Likely cause**: The lazycortex-core daemon for that checkout is not running, or runtime metrics are disabled for it. On a host running several lazycortex-core daemons, each gets its own port allocated sequentially from 9464 — check which `repo_label` the audit report flags before restarting the wrong daemon.

**Fix**: Run `/lazy-core.daemon-setup` for the affected checkout and answer "Yes" at its metrics prompt if you haven't already (see `references/lazy-core.metrics-schema.md` for what the setting controls). `/lazy-core.install` never touches the daemon, so it cannot enable this. Then restart that checkout's daemon with `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> daemon-unit restart --repo-root <checkout>`. The restart needs no password, and it cuts off a job the daemon is running.

---

## Metrics endpoint is up but shows no lazycortex series

**Symptom**: `/lazy-observe.audit` reports `FAIL no-lazycortex-series`. The endpoint responds, but the body contains no `lazycortex_runtime_*` series.

**Likely cause**: The lazycortex-core daemon is running but has not yet dispatched a routine. Metrics are only emitted after the first routine tick.

**Fix**: Wait for the first routine tick — usually a few seconds after the daemon starts — then re-run `/lazy-observe.audit`. No config change is needed.

---

## Dashboard shows "No data" in the "Experts" table

**Symptom**: Most panels in the imported Grafana dashboard populate normally, but the "Experts ($period)" table shows no rows ("No data") for one or more repos.

**Likely cause**: This table reads `lazycortex_runtime_expert_jobs_total`, a series that lazycortex-core only started emitting from version 5.17.1 onward. A repo has no rows when its checkout is still on an older lazycortex-core, its daemon hasn't been restarted since upgrading past 5.17.1, or the daemon is current but hasn't attempted an expert job yet — the series only appears after the first expert job attempt.

**Fix**: Confirm the checkout is on lazycortex-core ≥ 5.17.1, then restart that checkout's daemon to pick up the version: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> daemon-unit restart --repo-root <checkout>`. Dispatch or wait for at least one expert job on that checkout — the table populates after the first attempt. If you haven't re-imported the dashboard since it gained this table, re-import `plugins/claude/lazycortex-observe/dashboards/lazycortex-runtime.json`.

---

## Agent is up but delivery rate is zero

**Symptom**: `/lazy-observe.audit` reports `WARN zero-rate` on the agent self-metrics check (Step 5). The agent is running and its self-metrics endpoint is reachable, but `prometheus_remote_storage_succeeded_samples_total` (Alloy) or `otelcol_exporter_sent_metric_points` (otelcol) shows a zero rate.

**Likely cause**: Three common causes: the auth token is wrong or expired; the observer URL is unreachable (Step 6 of the audit will also flag this); or the agent's WAL is still draining from a previous outage.

**Fix**: Check Step 6 of the audit report first — if the observer URL is unreachable, that is the root cause. If the URL is reachable, replace the token as described under "Agent self-metrics show failed remote_write (401 or 403)" below. If the token is valid and the observer is up, the WAL is recovering on its own — wait and recheck.

---

## Agent self-metrics endpoint is not bound

**Symptom**: `/lazy-observe.audit` reports `FAIL self-metrics-down` on the agent self-metrics check (Step 5). The agent process is running but `curl http://127.0.0.1:12345/-/ready` (Alloy) or `curl http://127.0.0.1:8888/metrics` (otelcol) returns a connection error.

**Likely cause**: The rendered agent config has a typo in the self-metrics listener address or port.

**Fix**: Run `/lazy-observe.install --force-standalone`. It re-renders the agent config from the shipped template, using the answers already on disk. Then restart the shipper with `launchctl kickstart -k gui/$UID/com.lazycortex.observe` (macOS) or `systemctl --user restart lazycortex-observe.service` (Linux).

---

## Observer URL is unreachable

**Symptom**: `/lazy-observe.audit` reports `FAIL unreachable` on the observer-URL check (Step 6). `curl -I <remote_write_url>` returns a network error rather than any HTTP response.

**Likely cause**: The observer URL is wrong, the observer is down, or a firewall or DNS change is blocking the connection. The fix is on the operator's infrastructure, not in this plugin.

**Fix**: Verify the URL from outside Claude Code (`curl -I <your_remote_write_url>`). If the observer host is healthy but the URL has changed, record the new one with `"${LAZYCORTEX_PYTHON:-python3}" <observe-plugin>/bin/install.py set-answer remote_write_url=<url>`. Then run `/lazy-observe.install --force-standalone` and restart the shipper with `launchctl kickstart -k gui/$UID/com.lazycortex.observe` (macOS) or `systemctl --user restart lazycortex-observe.service` (Linux). A forced run alone reuses the old URL without asking.

---

## WAL directory is unusually large

**Symptom**: `/lazy-observe.audit` reports `WARN oversized` on the WAL-bounds check (Step 7). The WAL directory at `${XDG_DATA_HOME:-~/.local/share}/lazycortex/observe/wal/` is larger than expected for the configured `wal_max_age`.

**Likely cause**: The observer was offline long enough for the WAL to accumulate more samples than a normal window. Once the observer is back, the agent drains the WAL automatically.

**Fix**: Confirm the observer is reachable (Step 6 of the audit report) and leave the agent running. The WAL drains on its own — do not truncate it manually, as that would drop the buffered samples permanently. Re-run `/lazy-observe.audit` after a few minutes to confirm the size is decreasing.

---

## Install fails with "already loaded" error

**Symptom**: `/lazy-observe.install` fails at Step 10 with a `bootstrap` or `enable` error containing "already loaded" or an equivalent message from launchctl or systemctl.

**Likely cause**: A previous install left a registered service unit under the same label (`com.lazycortex.observe` on macOS or `lazycortex-observe.service` on Linux). The new install cannot register a second copy.

**Fix**: Run `/lazy-observe.uninstall` first to remove the existing registration, then re-run `/lazy-observe.install`. If you only re-rendered the agent config and the unit file did not change, restarting the loaded shipper is enough: `launchctl kickstart -k gui/$UID/com.lazycortex.observe` (macOS) or `systemctl --user restart lazycortex-observe.service` (Linux).

---

## Install fails because no daemon on this host has metrics enabled

**Symptom**: `/lazy-observe.install` aborts at Step 2 with outcome `core-metrics-disabled`. The audit's equivalent is `FAIL no-daemons-registered`.

**Likely cause**: No daemon installed on this host has `daemon.metrics.enabled` on in its repository's settings. A daemon that merely has not been restarted does not cause this; it is still listed, and its endpoint is reported as `False`.

**Fix**: Run `/lazy-core.daemon-setup` for the checkout you want scraped. It installs the daemon's supervisor unit and, when you answer "Yes" at its metrics prompt, enables the endpoint and provisions a port. `/lazy-core.install` never touches the daemon. If you answered "No" earlier, the skill does not ask again. Turn the setting on with `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set daemon --key metrics/enabled --value true --cwd <checkout>`, then run `/lazy-core.daemon-setup` again so it provisions the port. Restart the daemon with `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> daemon-unit restart --repo-root <checkout>`, then re-run `/lazy-observe.install`.

---

## Install reports "loaded-but-not-up"

**Symptom**: `/lazy-observe.install` completes Step 10 with outcome `loaded-but-not-up`.

**Likely cause**: Within 30 seconds of loading the shipper, no local daemon's `/metrics` endpoint served runtime series. This check reads only the daemons on this host; it says nothing about delivery to your observer.

**Fix**: Check that the daemons are running and restart the affected one with `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> daemon-unit restart --repo-root <checkout>`. Then run `/lazy-observe.audit`; its Step 4 names each daemon that does not answer. The agent's own self-metrics are at `http://127.0.0.1:12345/-/ready` (Alloy) or `http://127.0.0.1:8888/metrics` (otelcol).

---

## Agent self-metrics show failed remote_write (401 or 403)

**Symptom**: The agent's self-metrics show `prometheus_remote_storage_failed_samples_total` non-zero, and the agent's log reports 401 or 403 from the observer.

**Likely cause**: The bearer token or basic-auth password is wrong, expired, or missing the required scope for the observer's `remote_write` endpoint. It can also be that the shipper process never received it. Both agent configs read the secret from the `LAZYCORTEX_OBSERVE_TOKEN` environment variable.

**Fix**: Rotate the credential on the observer side. If you keep the secret in the token file, store the new value by feeding it on standard input to `"${LAZYCORTEX_PYTHON:-python3}" <observe-plugin>/bin/install.py write-token`. On macOS the shipped service unit passes only the token file's path, so make sure `LAZYCORTEX_OBSERVE_TOKEN` itself is set in the launchd environment. On Linux, make sure the file named on the unit's `EnvironmentFile=` line supplies `LAZYCORTEX_OBSERVE_TOKEN=<token>`. Then restart the shipper with `launchctl kickstart -k gui/$UID/com.lazycortex.observe` (macOS) or `systemctl --user restart lazycortex-observe.service` (Linux). A plain re-run of the install does not rotate the token, and a forced run does not ask about authentication again.

---

## Install reports "skipped-no-grafana" and dashboards never land in Grafana

**Symptom**: `/lazy-observe.install` completes, but its Step 10.5 line reports outcome `skipped-no-grafana`, and the dashboards under `plugins/claude/lazycortex-observe/dashboards/` never appear in your Grafana instance's dashboard list without a manual import.

**Likely cause**: Step 10.5 tries to auto-provision the shipped dashboards by copying their JSON straight into Grafana's own provisioning directory, resolved in this order: a `grafana_dashboards_dir` value already on record, the config of a running local `grafana server` process, then the packaged `grafana.ini` default locations. None of those probes found a provisioning directory — Grafana isn't installed on this host, isn't running, or keeps its provisioning tree somewhere the probe doesn't check (a remote/hosted Grafana, a container-mounted path, a non-default `grafana.ini`).

**Fix**: A skip here isn't necessarily wrong — a remote or hosted Grafana can't be auto-provisioned from this host at all, and importing `plugins/claude/lazycortex-observe/dashboards/lazycortex-runtime.json` there by hand is the expected path. If Grafana IS local and the probe just missed it, record the absolute dashboards directory with `"${LAZYCORTEX_PYTHON:-python3}" <observe-plugin>/bin/install.py set-answer grafana_dashboards_dir=<dir>`, then re-run `/lazy-observe.install` — Step 10.5 picks it up on the next pass and writes the dashboard JSON directly. Grafana's own file provider reloads the directory on its configured interval, so no restart or manual import is needed after that.

---

## Uninstall fails on macOS with "Input/output error" (exit code 5)

**Symptom**: `/lazy-observe.uninstall` fails at Step 2 with `launchctl bootout` returning exit code 5 and a message containing "Input/output error".

**Likely cause**: macOS updated between the original install and now, leaving a stale plist label registration that launchctl cannot cleanly remove via `bootout`.

**Fix**: Run `launchctl remove com.lazycortex.observe` in your terminal, then re-run `/lazy-observe.uninstall`. The skill treats a clean "not loaded" state as `absent` and completes successfully.

---

## Uninstall on Linux says the unit does not exist

**Symptom**: `/lazy-observe.uninstall` reports that `systemctl --user disable` returned "Unit lazycortex-observe.service does not exist".

**Likely cause**: A previous partial uninstall removed the service unit file before the unit was formally disabled. systemd's unit database is now out of sync.

**Fix**: Run `systemctl --user daemon-reload` in your terminal, then re-run `/lazy-observe.uninstall`. The skill treats a missing unit as `absent` (not an error) and proceeds to clean up any remaining rendered configs.

---

## New alert rules never fire, and the dashboard doesn't show a Deferred column

**Symptom**: You've upgraded lazycortex-observe, but a critical incident in the error ledger raises no `LazyCortexCriticalIncident` alert, or older threshold alerts such as `LazyCortexExpertJobsFailing`, `LazyCortexDeadLetterQueueGrowing`, or `LazyCortexIncidentsOpening` are still listed. Separately, the Grafana dashboard's job tables still show only Jobs/Done/Failed/Dead columns with no Deferred column.

**Likely cause**: The shipped alert rules are now two. `LazyCortexCriticalIncident` fires once per open incident of severity `crit`, and `LazyCortexNoMetricsScraped` fires when Prometheus cannot read a daemon's metrics. They replace the older threshold alerts. Grafana reads alert rules only at startup, and it reflects a dashboard JSON change only after the file is re-provisioned or re-imported. If you upgraded the plugin but did not re-run install or restart Grafana, you are still on the old rule set and panel layout. Nothing looks broken, it is just stale. A host whose Prometheus reads `plugins/claude/lazycortex-observe/alerts/lazycortex-runtime.rules.yml` directly also needs a rule reload.

**Fix**: Run `/lazy-observe.audit`. Its Step 8 reports `WARN stale` when the alert rules Grafana holds differ from the shipped ones, and `WARN missing` when they are not installed at all. Re-run `/lazy-observe.install` (Step 10.6 rewrites the rules and marks the older ones for deletion), then restart Grafana so it loads the change. If your Prometheus loads the rule file itself, reload it (`kill -HUP <pid>`, the `/-/reload` endpoint if `--web.enable-lifecycle` is set, or a service restart) and confirm the two alerts appear on its Alerts/Rules page. For the Deferred column, re-run install if Grafana is local, or re-import `plugins/claude/lazycortex-observe/dashboards/lazycortex-runtime.json` into a remote Grafana.

---

## The audit reports alert rules "missing", "stale" or "skipped-no-datasource"

**Symptom**: `/lazy-observe.audit` reports `WARN missing`, `WARN stale` or `WARN skipped-no-datasource` on Step 8 (Grafana alert rules current). Install may also have reported `skipped-no-datasource` at Step 10.6.

**Likely cause**: `missing` means Grafana is on this host but the plugin's alert rules were never installed, so a daemon halt alerts nobody. `stale` means the installed rules differ from the shipped ones. `skipped-no-datasource` means no single Prometheus data source with a `uid` was found beside Grafana's alerting directory: none is provisioned from a file, it carries no `uid`, or several exist and none is marked default.

**Fix**: For `missing` and `stale`, run `/lazy-observe.install`, then restart Grafana, because it reads alert rules only at startup. Grafana also sends an alert only to the contact point its notification policy names, and setting that up is yours. For `skipped-no-datasource`, record the data source's UID with `"${LAZYCORTEX_PYTHON:-python3}" <observe-plugin>/bin/install.py set-answer grafana_datasource_uid=<uid>` (add `grafana_alerting_dir=<dir>` if the probe missed the alerting directory), then re-run `/lazy-observe.install`. Uninstall retires the alert rules at Step 3.5, and Grafana drops them when it restarts. After an uninstall the audit reports `INFO removed`, not `stale`. That is expected and needs no repair; run `/lazy-observe.install` only if you want the rules back.

---

## Diagnostic flowchart

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  shipperInstalled{Shipper installed - answer file present?}
  preflightCoveredHost{Step 0 pre-flight found already-covered host?}
  coveredHostGuidance[Guidance: use --integrate-only or --force-standalone]
  plainInstall[Guidance: run plain install]
  hostMode{Host runs in integrate mode?}
  scrapeTargetsCurrent{Scrape-targets file present and current?}
  integrateModeHealthy[Integrate mode healthy]
  integrateModeStaleOrMissing[Missing or stale scrape-targets - see troubleshooting: scrape-targets]
  serviceActive{Service active?}
  serviceInactive[Service not active - see troubleshooting: service]
  metricsReachable{Local /metrics reachable?}
  metricsUnreachable[Local /metrics unreachable - see troubleshooting: metrics endpoint]
  remoteWriteOk{Agent self-metrics show successful remote_write?}
  remoteWriteFailure[remote_write failing - check token, observer reachability, WAL recovery]
  walOversized{WAL oversized?}
  walOversizedLeaf[WAL oversized - see troubleshooting: WAL size]
  standaloneHealthy[Standalone mode healthy]
  uninstallFailureType{Uninstall failure type?}
  launchctlError5[launchctl error 5 - see troubleshooting: launchctl error 5]
  systemctlUnitNotFound[systemctl unit not found - see troubleshooting: systemctl unit-not-found]

  shipperInstalled -->|no| preflightCoveredHost
  shipperInstalled -->|yes| hostMode
  preflightCoveredHost -->|covered host found| coveredHostGuidance
  preflightCoveredHost -->|clear host| plainInstall
  hostMode -->|integrate mode| scrapeTargetsCurrent
  hostMode -->|standalone mode| serviceActive
  scrapeTargetsCurrent -->|present and current| integrateModeHealthy
  scrapeTargetsCurrent -->|missing or stale| integrateModeStaleOrMissing
  serviceActive -->|no| serviceInactive
  serviceActive -->|yes| metricsReachable
  metricsReachable -->|no| metricsUnreachable
  metricsReachable -->|yes| remoteWriteOk
  remoteWriteOk -->|no| remoteWriteFailure
  remoteWriteOk -->|yes| walOversized
  walOversized -->|yes| walOversizedLeaf
  walOversized -->|no| standaloneHealthy
  uninstallFailureType -->|launchctl error 5| launchctlError5
  uninstallFailureType -->|systemctl unit not found| systemctlUnitNotFound

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px

  class shipperInstalled guard
  class preflightCoveredHost guard
  class hostMode guard
  class scrapeTargetsCurrent guard
  class serviceActive guard
  class metricsReachable guard
  class remoteWriteOk guard
  class walOversized guard
  class uninstallFailureType guard
  class coveredHostGuidance success
  class plainInstall success
  class integrateModeHealthy success
  class standaloneHealthy success
  class integrateModeStaleOrMissing error
  class serviceInactive error
  class metricsUnreachable error
  class remoteWriteFailure error
  class walOversizedLeaf error
  class launchctlError5 error
  class systemctlUnitNotFound error
```
