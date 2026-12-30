---
chapter_type: troubleshooting
summary: "Common failure modes across lazycortex-core skills — symptoms, likely causes, and fixes."
last_regen: 2026-12-30
diagram_spec:
  anchor: "Diagnostic flowchart"
  request: "Top-level router for the lazycortex-core troubleshooting entries: one root decision node asking which symptom group the reader is in, branching to ten group nodes and stopping there — no per-entry leaves. The groups are: install-or-setup (Python floor, plugin cache, settings writes, daemon supervisor and run_here map, scaffold registry, generic iteration loops, audit and doctor findings), agent-models (tier routing, scope flags, floor env, duplicate keys, seed data gaps), mcp-or-security (allow-mcp server resolution, mark-public gates, pre-commit hook), git-coordination (staging lock, pathspec discipline), expert-runtime (dispatch payloads, collect and cancel status, preflight validation, spawn timeouts, stream-idle watchdog re-spawns, unpinned models, plugin-path resolution, stale source paths at claim time), routines (register and unregister, name format, protocol offers), daemon-or-runtime (stale daemon, halts and recovery, remote-sync backoff, post-push hook), memory (persona marking, note frontmatter, index and reflect sources, worker import errors), log-clean (log dir resolution), and migration (moving off the retired lazycortex-log plugin). Each group node names the section of this page the reader should jump to; the individual entry headings on the page are the leaves and are not repeated in the diagram."
  kind_hint: decision-tree
source_skills:
  - lazy-core.agent-models
  - lazy-core.agent-models-seed
  - lazy-core.audit
  - lazy-core.daemon-authoring
  - lazy-core.daemon-setup
  - lazy-core.doctor
  - lazy-core.git-status
  - lazy-core.git-unlock
  - lazy-core.install
  - lazy-core.iterate
  - lazy-core.migrate
  - lazy-core.providers
  - lazy-core.scaffold-local
  - lazy-core.scaffold-sync
  - lazy-core.setup
  - lazy-core.slim-context
  - lazy-expert.cancel-job
  - lazy-expert.collect-job
  - lazy-expert.dispatch-job
  - lazy-expert.list-jobs
  - lazy-guard.allow-mcp
  - lazy-guard.check-public
  - lazy-log.clean
  - lazy-memory.index
  - lazy-memory.mark-persona
  - lazy-memory.reflect
  - lazy-memory.write
  - lazy-repo.mark-public
  - lazy-routine.offer-protocols
  - lazy-routine.register
  - lazy-routine.unregister
  - lazy-runtime.doctor
  - lazy-runtime.preflight
  - lazy-runtime.recover
  - lazy-runtime.tick
source_sha: f20de49f0dbc27a2ad1ab8c23ac1963199dcf037
surface_sha: 58c3d50e8a28b560ba636a5db5ec9138e8ba99696e8f43038715646fb37a424b
code_sha: d0419b92e28301c19f7f6a0f07bb586137fd49170186fcc10b596608db1e78d1
---
# Troubleshooting

## Python 3.12 or higher is required but not found

**Symptom**: Running `/lazy-core.install` immediately asks how to install Python, or reports "Python 3.12+ required — re-run /lazy-core.install once installed."

**Likely cause**: The `python3` binary on the current machine is either absent or reports a version below 3.12. Every LazyCortex plugin requires Python 3.12 as a single floor — hook scripts, runtime helpers, and install tooling all depend on it.

**Fix**: Install or upgrade Python 3.12 using the route that matches your machine — `brew install python@3.12 && brew link python@3.12 --force` on macOS, or `pyenv install 3.12 && pyenv global 3.12` on Linux. Run the install command in your own terminal (the skill prints the correct command but never runs system package managers on your behalf). Once the upgrade is in place, re-run `/lazy-core.install`.

---

## A skill or hook fails to run Python after upgrading `lazycortex-core`

**Symptom**: After upgrading `lazycortex-core`, a skill that previously worked fine — installing, dispatching or collecting an expert job, writing or reflecting memory, registering a routine, ticking the runtime, or almost anything else that shells out to Python — fails with a shell error naming a Python path that does not exist, instead of running normally.

**Likely cause**: Every lazycortex skill and hook runs its Python helpers as `"${LAZYCORTEX_PYTHON:-python3}" <script>` instead of relying on the script's own executable bit — that bit means nothing once a git client that is blind to file modes (obsidian-git on Android, a mode-blind Windows checkout) strips it on clone or pull. In an interactive session the variable is normally unset and `python3` resolves from your `PATH`. A path that does not exist therefore comes from somewhere that sets the variable explicitly: an `env.LAZYCORTEX_PYTHON` entry left in `.claude/settings.local.json` by an older install (the step that wrote it is gone), or a shell profile exporting a value copied from another machine.

**Fix**: Delete the `env.LAZYCORTEX_PYTHON` entry from this checkout's `.claude/settings.local.json` (and any export of it in your shell profile) and open a new session — skills and hooks then fall back to `python3` from `PATH`. The daemon's supervisor unit is the one place that legitimately carries an absolute interpreter path, because launchd and systemd start it with a minimal `PATH`. `/lazy-core.daemon-setup` writes the version-neutral `python3` when that is the running interpreter outside a virtualenv (so a minor Python upgrade does not leave the unit pointing at a removed version), and the shim falls back to `python3` on the login `PATH` if the recorded path stops resolving. If the unit still names a stale interpreter, re-run `/lazy-core.daemon-setup` — it re-derives the interpreter and re-renders the unit.

---

## `/lazy-core.install` aborts: plugin not installed or cache empty

**Symptom**: Running `/lazy-core.install` produces an error like "plugin isn't actually installed — enable it first", or "plugin cache is empty — run `/plugin update` first", or (at Step 4) "plugin cache is broken".

**Likely cause**: Either `lazycortex-core@lazycortex` is not in `enabledPlugins` in your `~/.claude/settings.json`, or the marketplace entry for `lazycortex` is missing from `extraKnownMarketplaces`. Alternatively, the plugin is enabled but the local cache has never been populated or was truncated — the `rules/*.md` or `templates/core/` directory is empty or absent.

**Fix**: For a missing or unrecognised plugin, add both blocks to `~/.claude/settings.json`:
```json
{
  "extraKnownMarketplaces": {
    "lazycortex": {
      "source": { "source": "github", "repo": "mebius-san/lazy-cortex" },
      "autoUpdate": true
    }
  },
  "enabledPlugins": {
    "lazycortex-core@lazycortex": true
  }
}
```
Restart Claude Code, then re-run `/lazy-core.install`. For a cache problem, run `/plugin update lazycortex-core@lazycortex` first to restore the full plugin files, then re-run `/lazy-core.install`.

---

## `/lazy-core.install` fails seeding `agent_models` defaults

**Symptom**: `/lazy-core.install` fails at Step 6 with a message like "default-tiers.json missing or invalid at `<path>`; reinstall lazycortex-core".

**Likely cause**: `lazy-core.agent-models/default-tiers.json` inside the plugin cache cannot be read or parsed. This file is the single source of truth for built-in subagent model tiers; the skill refuses to fall back to hardcoded values.

**Fix**: Reinstall `lazycortex-core` by running `/plugin update lazycortex-core@lazycortex`, then re-run `/lazy-core.install`.

---

## Any plugin's install fails seeding agent-model tiers (`sot-missing`, `no-entries`, or `settings-unparseable`)

**Symptom**: Installing any lazycortex plugin — not only `lazycortex-core` — stops during its agent-model tier seeding step with an error like "`sot-missing`", "`no-entries`", or "`settings-unparseable`", instead of finishing silently the way tier seeding normally does.

**Likely cause (`sot-missing`)**: Every plugin's install skill hands its dispatchable agents to `lazy-core.agent-models-seed`, which reads `lazycortex-core`'s `default-tiers.json` as the single source of truth for built-in tiers. If that file can't be found — because `lazycortex-core` itself is missing, only partially cached, or was never installed on this host — the seed step has nothing to read and fails outright rather than guess a tier.

**Likely cause (`no-entries`)**: `lazycortex-core` is installed fine, but `default-tiers.json` simply has no curated tier for the plugin's agents yet — this happens for a newly added or third-party agent that has not been added to the shared defaults.

**Likely cause (`settings-unparseable`)**: The target `lazy.settings.json` is not valid JSON. The seed step leaves the file untouched rather than overwrite something it cannot read.

**Fix (`sot-missing`)**: Install or reinstall `lazycortex-core` (`/plugin update lazycortex-core@lazycortex`, then `/lazy-core.install`) so `default-tiers.json` is present on disk, then re-run the plugin's own install.

**Fix (`no-entries`)**: There is no default to seed — this is not repairable by reinstalling. Run `/lazy-core.agent-models` to pin a tier for the affected agent by hand; the wizard prompts for exactly the entries that have no curated default.

**Fix (`settings-unparseable`)**: Fix the JSON syntax in the settings file by hand, then re-run the plugin's install.

---

## `/lazy-core.install` Step 8 fails: settings.json malformed JSON

**Symptom**: `/lazy-core.install` fails at Step 8 with an error about invalid JSON in one of the four standard settings paths.

**Likely cause**: Step 8 strips stale `lazycortex-log` hook registrations left behind by the plugin's retirement (see the migration note at the end of this page) out of the four standard settings files — project and user `settings.json` / `settings.local.json`. If one of those was hand-edited and now contains invalid JSON, the step cannot read it to check for stale entries.

**Fix**: Open the settings file the error names and fix the JSON syntax error, then re-run `/lazy-core.install`.

---

## `/lazy-core.install` fails writing settings

**Symptom**: `/lazy-core.install` fails at Step 9 with "settings file unwritable".

**Likely cause**: `.claude/lazy.settings.json` or its parent directory has permissions that prevent writing.

**Fix**: Check permissions on `.claude/lazy.settings.json` and the `.claude/` directory. Ensure both are writable by your current user, then re-run `/lazy-core.install`.

---

## `/lazy-core.daemon-setup` fails installing the daemon supervisor

`<repo-id>` below is the checkout's basename followed by a short hash of its absolute path — the unit name is unique per checkout, so two clones of one project never share a unit.

**Symptom**: `/lazy-core.daemon-setup` stops with "run /lazy-core.install first", or Step 5 reports `supervisor-failed` with a reason — a unit that cannot be rendered, a unit that cannot be written, or a `launchctl bootstrap` / `systemctl` refusal.

**Likely cause (no daemon section)**: The repo has no `daemon` section in `.claude/lazy.settings.json`, so the runtime layer was never installed here.

**Likely cause (cannot render the unit)**: The plugin cache does not contain `templates/runtime/com.lazycortex.runtime.plist` (macOS) or `templates/runtime/lazy-core-runtime.service` (Linux) because the cache was only partially downloaded, or `.claude/settings.local.json` is not valid JSON.

**Likely cause (cannot write the unit)**: `~/Library/LaunchAgents/` (macOS) or `~/.config/systemd/user/` (Linux) is not writable.

**Likely cause (launchctl/systemctl refusal)**: The unit was written but the supervisor refused it — `launchctl bootstrap` on macOS, or the systemd user instance on Linux. The skill writes the unit only when its content differs and reloads the supervisor only when it wrote the unit or the unit is not loaded, so a running daemon whose unit did not change is never restarted; on a failure, a running daemon is not restarted onto a unit that did not land. On macOS a refused load is not final on the first try: the skill retries it, then falls back to the legacy `launchctl load -w`, and only reports `supervisor-failed` when both fail. If that leaves the daemon unloaded, the failure is also recorded as an open `daemon-unit:<repo-id>` incident on the repo's error ledger, so it stays visible after the session ends. The next sync that loads the unit closes the incident. A state of `launchd-deferred` or `systemd-deferred` is not a failure: an expert job is running, so the daemon applies the change itself once the job ends.

**Fix (no daemon section)**: Run `/lazy-core.install`, then re-run `/lazy-core.daemon-setup`.

**Fix (cannot render the unit)**: Run `/plugin update lazycortex-core@lazycortex` to restore the full cache, or fix the JSON in `.claude/settings.local.json`, then re-run `/lazy-core.daemon-setup`.

**Fix (cannot write the unit)**: Fix the permissions on the unit directory, then re-run `/lazy-core.daemon-setup`.

**Fix (macOS launchctl)**: Run `launchctl print gui/$UID/com.lazycortex.runtime.<repo-id>` (`system/com.lazycortex.runtime.<repo-id>` for a daemon started at boot) to read the error launchd names, correct it, then re-run `/lazy-core.daemon-setup`. A successful re-run that loads the unit closes the open `daemon-unit:<repo-id>` incident on its own; nothing needs clearing by hand.

**Fix (Linux systemd)**: Run `systemctl --user status lazy-core-runtime-<repo-id>.service` to read the error it names, correct that, then re-run `/lazy-core.daemon-setup`.

---

## `/lazy-core.daemon-setup` reports `launchd-awaiting-operator` and prints a `sudo` command

**Symptom**: On macOS, Step 5 ends with `launchd-awaiting-operator` (or `stray-unit-awaiting-operator`) and prints a command to run yourself. `/lazy-core.audit` may warn that the daemon's service started at boot has to be installed, refreshed or removed.

**Likely cause**: This checkout records `daemon.supervisor.start_at_boot` as `true`, so its unit lives in `/Library/LaunchDaemons/`. Only you can install, change or remove such a unit, because it needs your password. Nothing was changed yet. If the report says the daemon is not loaded, no daemon of this checkout runs until you run the command.

**Fix**: Run the printed command verbatim in a terminal of your own, then re-run `/lazy-core.daemon-setup`. The command can be run again if it broke off. When it stops because an expert job is running, wait for the job and run it again.

---

## The daemon does not run after a reboot, or a daemon started at boot fails its jobs

**Symptom**: On macOS, nothing runs after a reboot until someone logs in. Or the daemon does run before a login, but its jobs fail with "Not logged in" or `Operation not permitted`.

**Likely cause**: By default the daemon starts at login. A daemon started at boot runs before anyone logs in, when the login keychain is locked, login apps such as Dropbox are not running, and macOS may refuse the service its protected folders (Desktop, Documents, Downloads, cloud folders). With FileVault on, nothing starts until someone unlocks the disk.

**Fix**: To start at boot, set `daemon.supervisor.start_at_boot` to `true` in this checkout's `.claude/lazy.settings.local.json`, then re-run `/lazy-core.daemon-setup`. Give the daemon its token through `daemon.supervisor.env_files` or `login_shell` in the same local file, and keep the checkout and its external directories out of protected folders. To go back to the start at login, set the key to `false` and re-run.

---

## Plugin auto-update is not locked in the daemon checkout: `autoupdate-failed`, a preflight FAIL, or `FORCE_AUTOUPDATE_PLUGINS`

**Symptom**: Step 5 of `/lazy-core.daemon-setup` ends with `autoupdate-failed` or with a state ending in `-force-in-tracked`. Or `/lazy-runtime.preflight` reports a repo-level FAIL on plugin auto-update in the daemon checkout, naming the missing keys. Or `/lazy-core.doctor` reports "the tracked settings force plugin auto-update in the daemon checkout".

**Likely cause**: Every expert job is a Claude Code session that updates plugins when it starts, so a daemon checkout must turn plugin auto-update off and receive new plugin versions only through a rollout. The lock lives in the gitignored `.claude/settings.local.json` of the checkout that `daemon.run_here` names for this host. Three things can stop it from landing.

- The local file is not valid JSON, or not a JSON object (`autoupdate-failed`). The skill leaves it exactly as it was.
- The tracked `.claude/settings.json` sets `env.FORCE_AUTOUPDATE_PLUGINS`, which turns updates back on (`-force-in-tracked`). The lock cannot override a tracked setting.
- The lock was never written on this checkout, for example because it was set up before the lock existed. Preflight then reports the missing keys.

On a checkout that is not the one `daemon.run_here` names, the step reports `autoupdate-skipped-not-run-here` and writes nothing. That is expected, not a failure.

**Fix**: For `autoupdate-failed`, repair the JSON in `.claude/settings.local.json` and re-run `/lazy-core.daemon-setup`. For `-force-in-tracked`, remove `env.FORCE_AUTOUPDATE_PLUGINS` from the tracked `.claude/settings.json` yourself; no skill removes it for you. After that, re-run `/lazy-core.daemon-setup`. For a preflight FAIL on a missing lock, accept the lock fix when `/lazy-runtime.preflight` offers it, or run `/lazy-core.doctor`, which applies the same lock on its own. A re-run of `/lazy-core.daemon-setup` also reports `autoupdate-already-locked` once the lock is in place. The settings file is gitignored, so there is nothing to commit.

---

## `/lazy-core.install` Step 7 fails: file exists where `.logs/` or `.runtime/` directory is expected

**Symptom**: `/lazy-core.install` fails at Step 7 with a message like "`.logs/` or `.runtime/` not a directory".

**Likely cause**: A plain file named `.logs` or `.runtime` already exists at the repo root. The bootstrap helper requires these to be directories, not files.

**Fix**: Rename or remove the file by hand from your terminal, then re-run `/lazy-core.install`. The helper will create the directory on retry.

---

## The daemon never starts for this checkout after install

**Symptom**: `/lazy-core.install` completed without errors, but no daemon supervisor is running for this checkout — no plist or systemd unit, and no complaint about it either. Or `/lazy-core.daemon-setup` reports `not-this-host` or `not-this-checkout` without asking anything.

**Likely cause**: `/lazy-core.install` never sets up the daemon. It seeds `daemon.enabled` as `false` and stops there — a project only becomes daemon-supervised once `/lazy-core.daemon-setup` has been run. This is not a bug: with the flag left `false`, every routine, the expert registry, and the runtime plumbing still install and work — they just run on demand via `/lazy-runtime.tick` instead of on a schedule via a background process. Once `daemon.enabled` is `true`, `daemon.run_here` in the same tracked file is a hostname-to-checkout-path map (`{"nexus": "~/lazy-runtime/Money"}`), and a machine or checkout the map does not name gets no supervisor — the daemon refuses to start there. `not-this-host` means this machine's hostname isn't a key in the map at all; `not-this-checkout` means this machine is in the map, but pointed at a different checkout's path than the one you're running from.

**Fix**: Run `/lazy-core.daemon-setup` from the checkout that should drive the project. It asks whether to enable the daemon and, once enabled, whether this checkout drives it, then installs the supervisor. If it reports `not-this-host` or `not-this-checkout` and does not ask, the map already names a different machine or checkout: decide which one should drive the project, point this host's entry at that checkout, then re-run `/lazy-core.daemon-setup` from it. Until the daemon is set up, run due routines and expert jobs by hand with `/lazy-runtime.tick`.

---

## The daemon refuses to start: checkout is inside a Dropbox folder

**Symptom**: The supervisor is installed and `daemon.enabled` is `true`, but the daemon process exits immediately with a message like "refuses to start: ... inside a Dropbox folder", and a `daemon_error` incident with cause `dropbox_denied` appears on the repo's error ledger — regardless of what `daemon.run_here` says.

**Likely cause**: The checkout `daemon.run_here` names sits under a Dropbox-synced path — a component of the resolved checkout path equals `Dropbox`, starts with `Dropbox` (`Dropbox (Personal)`, `~/Library/CloudStorage/Dropbox…`), or ends in ` Dropbox` (`Acme Dropbox`). Dropbox syncs bytes outside git and can bring CRLF files or half-written files in from another machine mid-sync, which the daemon refuses to run against. The guard is unconditional — the daemon never starts inside such a path, no matter how `run_here` is configured.

**Fix**: Clone the project with git to a path outside any Dropbox-synced folder — for example `~/lazy-runtime/<repo>` — then point this host's `daemon.run_here` entry at that clone and re-run `/lazy-core.daemon-setup` from the clone. Until then, run due routines and expert jobs by hand with `/lazy-runtime.tick` from the Dropbox checkout instead.

---

## `/lazy-core.install` never asks whether to use the daemon

**Symptom**: You want this project to run on a schedule via the background daemon, but `/lazy-core.install` never asks the question — not on a first run, not on a re-run.

**Likely cause**: The daemon is not an install-time question at all. `/lazy-core.install` seeds `daemon.enabled` as `false` silently the first time it writes the tracked `daemon` section and never prompts for it. Everything else the runtime layer needs — routines, `.experts/`, the expert registry, the spawn sandbox — installs and works regardless of this flag; the flag gates only the supervisor unit and the metrics endpoint, both of which belong to `/lazy-core.daemon-setup`.

**Fix**: Run `/lazy-core.daemon-setup`. It asks whether to enable the daemon, then which machine and checkout drive the project (`daemon.run_here`) if that map is still empty, and installs the supervisor once both are answered. To change which machine or checkout drives an already-enabled project, edit the `daemon.run_here` entry for that host and re-run `/lazy-core.daemon-setup` — it reacts to the new map state without asking, installing the supervisor where the map now points and removing this checkout's unit anywhere it no longer does.

---

## An old `daemon.run_here` value blocks the daemon after an upgrade

**Symptom**: After upgrading `lazycortex-core`, `/lazy-core.daemon-setup` reports `invalid-shape` for `daemon.run_here` and asks the run-here question again, even though this checkout already answered it once — and the daemon refuses to start until you answer.

**Likely cause**: `daemon.run_here` is recorded on disk as a plain boolean or a bare host list — the shape an older install wrote before the gate became a hostname-to-checkout-path map. Neither a boolean nor a bare hostname can say which checkout on a machine should drive the project (a machine commonly holds more than one clone of the same project), so the daemon refuses to run against the old shape and asks again rather than guess.

**Fix**: Answer the question `/lazy-core.daemon-setup` asks — it writes the correct `{"<hostname>": "<checkout path>"}` map entry, preserving any other machine's entry already on record. Once the map carries this machine and checkout, re-runs proceed silently again.

---

## The daemon refuses to start: `daemon.token_env is required`

**Symptom**: The runtime daemon does not come up after `/lazy-core.daemon-setup` or a supervisor restart -- the process exits immediately with a message like "daemon.token_env is required -- name the environment variable (seeded in `~/.claude/.env`) holding this daemon's OAuth token" or "`daemon.token_env` names `<var>` but it is set neither in the environment nor in `~/.claude/.env`". A checkout whose daemon worked fine before an upgrade now refuses to start at all.

**Likely cause**: The daemon requires its own explicit OAuth token rather than running under whichever account the host happens to be logged into. `daemon.token_env` names the environment variable that holds this daemon's token; without it, or with it pointing nowhere, the daemon refuses to start rather than silently spend under the machine's ambient login. The daemon reads this key only from the gitignored local overlay `.claude/lazy.settings.local.json` of the checkout it runs in — a value in the tracked `.claude/lazy.settings.json` enables nothing, because a job can write the tracked file. An upgrade removes such a tracked value and does not copy it anywhere (see the entry on local-only keys below). This is a required field on every daemon-enabled checkout.

**Fix**: Add the token to `~/.claude/.env` (create the file if it doesn't exist yet) as `<YOUR_VAR_NAME>=<oauth-token>`, then set `daemon.token_env` to that variable's name in the `daemon` block of the daemon checkout's `.claude/lazy.settings.local.json`. If you lost the old name, it is still in the git history of the tracked file. Restart the daemon to pick it up with `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> daemon-unit restart --repo-root <repo-root>`, where `<core-cli>` is the core plugin's `bin/lazycortex-core` file. Each daemon-enabled checkout on a host can name a different variable, so multiple checkouts can spend under different accounts without contending over one shared login.

---

## The daemon starts but the metrics endpoint never comes up

**Symptom**: You enabled Prometheus metrics through `/lazy-core.daemon-setup`, but nothing answers on the recorded port, and the daemon otherwise looks healthy.

**Likely cause**: Another process — often another lazycortex daemon on the same host — is already bound to the port this checkout recorded. The daemon detects the conflict at startup, records an incident naming the holder (pid, command, and the owning repo if it is another registered daemon), and keeps running with metrics disabled rather than retry-looping.

**Fix**: Re-run `/lazy-core.daemon-setup` — its metrics step reuses the recorded port unless a second registered daemon records the same one, and otherwise allocates a free one. Ports are allocated sequentially from 9464, skipping ports already recorded by other checkouts on the same host. Restart the daemon afterward to pick up the new port. To pick a port by hand instead, edit `metrics.port` in this checkout's gitignored `.claude/lazy.settings.local.json`, then restart the daemon.

---

## `/lazy-core.daemon-setup` reports `tracked-port-leaked`, or leaves the tracked settings uncommitted

**Symptom**: The metrics line of the `/lazy-core.daemon-setup` report ends with `tracked-port-leaked=<port>`, or the daemon halts on a dirty working tree soon after the skill finished.

**Likely cause (`tracked-port-leaked`)**: An older install recorded `metrics.port` in the tracked `.claude/lazy.settings.json`. A port that is free on one machine may be taken on another, so the port now lives only in the gitignored local overlay; the skill leaves the old tracked value alone and names it for you.

**Likely cause (uncommitted settings)**: Every answer the skill collects — the daemon gate, the run-here map, the metrics decision — is written into the tracked `.claude/lazy.settings.json` so it travels to every clone. The skill never commits that file; the last line of its report tells you to.

**Fix (`tracked-port-leaked`)**: Remove the `metrics.port` value from the tracked file and commit that change on its own.

**Fix (uncommitted settings)**: Commit the tracked `.claude/lazy.settings.json`, then run `/lazy-runtime.recover` if the daemon already halted on the dirty tree.

---

## `/lazy-core.daemon-setup` Step 7 reports `no-sandbox`, `no-checks`, `probe-failed`, or `checks-failed`

**Symptom**: Step 7 of `/lazy-core.daemon-setup` — the probe that runs every installed check and test command inside the daemon sandbox — ends with a state other than `checks-pass` or `checks-denied`.

**Likely cause (`no-sandbox`)**: The sandbox file for this checkout is absent, or `sandbox.enabled` is `false` in the local overlay `.claude/lazy.settings.local.json`, so there is no confinement to probe.

**Likely cause (`no-checks`)**: No language plugin has installed its `chk-<language>` / `tst-<language>` wrappers under `cli/` in this checkout, so there is nothing to run.

**Likely cause (`probe-failed`)**: The probe session itself could not start; the reason is printed verbatim.

**Likely cause (`checks-failed`)**: A check or test command ran inside the sandbox and failed on its own merits — a failure of the check or the tests, not of the sandbox. A command reported `not-run` means the probe session never ran it, and a `timed_out` note means the session overran its wall time.

**Fix**: For `no-sandbox`, run `/lazy-core.install`, which writes the sandbox file; if the file exists, the switch-off in the local overlay is your own decision on record. For `no-checks`, install the language plugin whose checks you expect. For `probe-failed`, act on the printed reason (often `claude` missing from `PATH` or not authenticated) and re-run `/lazy-core.daemon-setup`. For `checks-failed`, read the printed output tail and fix the check or the tests themselves. For `not-run` or a timeout, re-run the step.

---

## `/lazy-core.install` Step 7 fails: `.gitignore` unwritable

**Symptom**: `/lazy-core.install` fails at Step 7 with an error about `.gitignore` being unwritable.

**Likely cause**: The bootstrap step hit a permission or I/O error while appending the standard ignore lines to `.gitignore` at the repo root — the file or its parent directory is read-only for your current user.

**Fix**: Check permissions on `.gitignore` and the repo root, then re-run `/lazy-core.install`. The step is idempotent — retrying after fixing permissions completes cleanly.

---

## `/lazy-core.install` reports `renormalize: needed`, or `/lazy-core.audit` warns `.gitattributes` doesn't pin LF

**Symptom**: `/lazy-core.install`'s Step 7.5 output includes `renormalize: needed` after reporting `.gitattributes: created` / `updated` / `already-present`. Or, separately, `/lazy-core.audit` reports a WARN like "`.gitattributes` does not pin LF — git may store or check out CRLF text files on some machines".

**Likely cause (`renormalize: needed`)**: Step 7.5 writes `* text=auto eol=lf` as the first rule in `<repo>/.gitattributes` on every run, so every machine — any OS, any `core.autocrlf` — stores and checks out text files with LF. That new rule only governs future writes; it never rewrites content already committed. `renormalize: needed` means git already reports CRLF-stored text files in the index (`git ls-files --eol` shows `i/crlf`), left over from before the rule existed or from a checkout that committed CRLF directly.

**Likely cause (audit WARN)**: `.gitattributes` either doesn't exist yet, or exists but carries no line that reads `* text=auto eol=lf` once stripped — this repo has never run the install step that writes it, or the file was hand-edited and the rule was removed.

**Fix (`renormalize: needed`)**: Run `git add --renormalize .` once from the repo root and commit the result — this is a staging operation and stays yours to run, never something a skill does on your behalf. Re-run `/lazy-core.install` afterward; a clean renormalize reports `not-needed` on the next Step 7.5.

**Fix (audit WARN)**: Run `/lazy-core.install` (or `/lazy-core.setup`) — Step 7.5 writes the rule unconditionally, as the first line of `.gitattributes`, without touching any existing rules already in the file. Re-run `/lazy-core.audit` to confirm the WARN clears.

---

## `/lazy-core.install` Step 9c reports `git: skipped-no-branch`

**Symptom**: Step 9c of `/lazy-core.install` reports `git: skipped-no-branch` in its summary, and the daemon sets up no remote git sync for this checkout.

**Likely cause**: The checkout is on a detached `HEAD` — there is no current branch for the daemon to track, so Step 9c has nothing to derive `daemon.git.base_branch` from.

**Fix**: Check out a branch (`git checkout <branch>`), then re-run `/lazy-core.install`. Until then the daemon does no remote sync at all — it neither commits nor pushes on your behalf.

---

## `/lazy-core.install` Step 9c reports `models: error …`

**Symptom**: Step 9c of `/lazy-core.install` reports `models: error …` in its summary, and the base spend limit is not seeded for this checkout.

**Likely cause**: The `models` section of `.claude/lazy.settings.json` is present but is not an object (for example a list or a string), so install has nowhere to seed the base spend limit and leaves the section untouched.

**Fix**: Make the `models` section an object, or remove it so install can create it, then re-run `/lazy-core.install`.

---

## The daemon commits but never pushes

**Symptom**: The runtime daemon is enabled and clearly running — routine output lands as commits in your checkout — but those commits never show up on the remote, and nothing ever complains about it.

**Likely cause**: Earlier versions of `/lazy-core.install` seeded `daemon.git` as `null` and nothing else ever filled it in, so a daemon-enabled repo with no remote-sync configuration silently committed locally forever. Install now derives both fields when the block is absent — `base_branch` from the checkout's current branch, `remote_sync: pull_push` when an `origin` remote exists — but a repo installed under the older behaviour keeps its already-recorded `git: null` block, since the derivation only fills an absent block and never overwrites a value already on record.

**Fix**: Add a remote if you don't have one yet (`git remote add origin <url>`). If `.claude/lazy.settings.json` still shows `daemon.git` as literally `null`, delete the block so install has something to derive into, then re-run `/lazy-core.install`. `/lazy-core.audit` flags a `null` or incomplete `git` block regardless of whether `daemon.enabled` is set — a manual `/lazy-runtime.tick` commits through the same block a supervised daemon would — and `/lazy-core.doctor` offers a fix (Fix L6) to apply the same derivation directly.

---

## `/lazy-core.install` Step 11 expert wizard skips or flags a candidate

**Symptom**: While registering experts, `/lazy-core.install` Step 11 either shows no candidates at all, or lists one flagged `parse-error` or `protocol-unresolvable` instead of offering it for registration.

**Likely cause ("no candidates found")**: No agent file carrying `expert_protocol:` frontmatter was found under any of the three discovery scopes — there is genuinely nothing to register yet, and the wizard skips itself automatically.

**Likely cause (`parse-error`)**: A candidate agent file's frontmatter is malformed YAML, so the wizard cannot read its declared protocol.

**Likely cause (`protocol-unresolvable`)**: The candidate's `expert_protocol:` value points at a reference the resolver cannot find — the protocol file is missing, or the plugin that ships it isn't installed.

**Fix ("no candidates")**: No action needed — install any plugin that ships an expert agent and re-run.

**Fix (`parse-error`)**: Fix the malformed frontmatter in the flagged agent file, then re-run `/lazy-core.install` to pick it up.

**Fix (`protocol-unresolvable`)**: Verify the protocol file exists at the referenced path, or reinstall the plugin that should ship it (`/plugin update <plugin>@lazycortex`), then re-run `/lazy-core.install`.

---

## `/lazy-core.providers add` aborts without writing a provider

**Symptom**: `/lazy-core.providers add <name>` stops with a validation error and the provider never appears in `/lazy-core.providers list`. `/lazy-core.install` does not ask about providers at all, so this wizard is the only place a provider gets added.

**Likely cause**: The skill's own validation aborted the write before anything reached disk. The reason names the actual defect: a blank `base_url` or `token_env`, a four-tier `models` map missing coverage for `fable`/`opus`/`sonnet`/`haiku`, a `claude-*` literal used as a tier value, a tier value on the interactive `openai/` route, the reserved name `claude`, payment fields that do not fit together (`api` takes `account`, `subscription` takes `codex_home`), an account record that is incomplete (for example a weekly limit without `week_resets_at`, or a model without prices), a `token_env` variable that resolves in neither the environment nor `~/.claude/.env`, or an endpoint that doesn't answer `/v1/models` with 200 for the given token.

**Fix**: Run `/lazy-core.providers add <name>` again and answer its wizard, correcting the field the reason names. Providers are optional: every expert job still works against the Anthropic default with no entry at all.

---

## An expert bound to a provider is refused: "model ... must be one of the tier aliases"

**Symptom**: Dispatching to an expert that has a `provider` set, or running `/lazy-runtime.preflight` for it, fails with a message like "expert ... model ... must be one of the tier aliases".

**Likely cause**: The expert pins its own `model` to something other than a tier alias (`fable`, `opus`, `sonnet`, or `haiku`). A provider-bound expert always names its model through a tier; the provider's own model name belongs in the provider's tier map, not in the expert.

**Fix**: Set the expert's `model` to one of the four tier aliases, or drop it and let the agent's tier apply. Put the provider's real model name into that provider's tier map with `/lazy-core.providers update <name>`.

---

## `/lazy-core.providers` fails: unrecognised mode, unknown provider name, or gitignore missing

**Symptom**: Running `/lazy-core.providers` (or `/lazy-core.providers add|update|remove <name>`) fails immediately with "mode must be one of list|add|update|remove|account|limit", "provider `<name>` is not registered", or "`.claude/lazy.settings.local.json` is not gitignored".

**Likely cause (bad mode)**: The first argument passed is something other than `list` (the default when omitted), `add`, `update`, `remove`, `account`, or `limit`.

**Likely cause (provider not registered)**: `update` or `remove` named a provider that isn't in the registry — usually a typo, or a provider that was already removed. The runtime reads providers only from the gitignored local overlay; an entry sitting in the tracked `providers` block is listed with a warning that it is ignored.

**Likely cause (gitignore missing)**: `.claude/lazy.settings.local.json` was removed from `.gitignore`, or the line was never added. This skill only ever writes provider endpoints and token-variable names into that local overlay — never into the tracked settings file — and refuses to write a machine-local fact into a path git would track.

**Fix (bad mode)**: Re-run with a valid mode — `list`, `add <name>`, `update <name>`, `remove <name>`, `account <account>`, or `limit <name>`.

**Fix (provider not registered)**: Run `/lazy-core.providers list` to see the actual registered names (each tagged `[tracked]` or `[local]`), then retry `update`/`remove` with the correct one — or use `add` if the provider genuinely doesn't exist yet. A `[tracked]` entry is never used and is never copied over; register it with `add` if you want it.

**Fix (gitignore missing)**: Restore the `.gitignore` entry covering `.claude/lazy.settings.local.json`, then re-run `/lazy-core.providers`.

---

## A declared external directory stays absent after install

**Symptom**: You declared an external working directory during `/lazy-core.install`, but the slot in your checkout never gets a symlink and nothing else complains about it.

**Likely cause**: This checkout has no `external_dirs.root` on record and you answered "Leave as is" when Step 12.5 asked — the wizard records `declined` in the checkout's local overlay and never re-asks.

**Fix**: Delete `external_dirs.declined` from `.claude/lazy.settings.local.json`, then re-run `/lazy-core.install` to be asked once more.

---

## `/lazy-core.install` reports `in-place` and links nothing for the external directories

**Symptom**: Step 12.5 of `/lazy-core.install` states `in-place`, asks nothing, and no symlinks are created for your declared external directories.

**Likely cause**: This checkout already holds every declared directory as a real directory, so it is the source the other checkouts link from (typically the interactive copy of the project). Nothing needs linking here, so this is expected.

**Fix**: No action needed. On the checkouts that should link to it, re-run `/lazy-core.install`.

---

## Jobs cannot write in an external directory, or a directory is reported closed to jobs

**Symptom**: Jobs fail with `Operation not permitted` in an external directory. `/lazy-core.install`, `/lazy-core.setup`, `/lazy-core.audit` or `/lazy-runtime.preflight` reports that a directory or link is closed to jobs, naming its path, target and a command.

**Likely cause**: The tracked `external_dirs.paths` lists the directory, but the local overlay does not confirm it, or a symlink stands where a granted directory should be. A job can write both the tracked list and a link, so neither one opens anything. A link that only informs you, such as a project's `.venv`, is reported as `INFO` and needs no action unless a job has to write there.

**Fix**: Run the command the report line carries, in the checkout the daemon runs from. Only you open a directory to jobs; no skill or agent does it for you. Choosing to link directories from a source root at `/lazy-core.install` Step 12.5 confirms the listed ones at the same time.

---

## A test job reports that live sessions are not allowed

**Symptom**: A test report says `lazy-live-session: refused: live sessions are not allowed`, or the live-session command answers `Operation not permitted`.

**Likely cause**: Nobody allowed live sessions for the checkout the daemon runs from. An unattended setup never answers this question for you.

**Fix**: Run `/lazy-core.install` by hand on the daemon's host and answer `Allow` at Step 13.7, or set `live_session.enabled` to `true` in that checkout's `.claude/lazy.settings.local.json`. A session loads no plugin until `live_session.plugins` names one.

---

## A declared external directory is reported "skipped (was missing: PermissionError …)"

**Symptom**: `/lazy-core.install` reports one declared external directory as skipped with a `PermissionError`, while the rest of your declared directories repair normally.

**Likely cause**: The filesystem refused to create the symlink for that one slot — a read-only parent directory, or the slot already held by another process.

**Fix**: Fix the permission on the parent directory (or free the slot), then re-run `/lazy-core.install` — or accept the equivalent fix offer (Fix L4) the next time you run `/lazy-core.doctor`.

---

## The daemon halts with `uncommitted_changes` right after install, and `git status` lists the external directories

**Symptom**: Right after `/lazy-core.install` finishes, the daemon halts on its first tick with reason `uncommitted_changes`, and `git status` shows the external working-directory symlinks it just created as untracked or modified.

**Likely cause**: The symlinked slots are visible to git — either Step 12.5 recorded `ignores-declined` because you declined the `.gitignore` update it offered, or your existing `.gitignore` only covers the directory form of the name (`Data/`) while the slot itself is a symlink, which a directory-only ignore line does not match.

**Fix**: Re-run `/lazy-core.install` and accept the ignore-coverage question this time — it appends the anchored, slashless line (`/Data`) next to whatever is already there, which does match a symlink. Then commit or clean the working tree and run `/lazy-runtime.recover` to clear the halt.

---

## `/lazy-core.daemon-setup` Step 4 reports `inbox-conflict` and no supervisor is installed

**Symptom**: `/lazy-core.daemon-setup` reaches its inbox ownership guard (Step 4), reports `inbox-conflict`, and does not install the daemon supervisor or provision metrics for this checkout.

**Likely cause**: Another checkout already registered on this host runs an inbox routine that resolves to the same physical directory as one you're about to register here. Installing a second supervisor would mean two daemons dispatching every file in that inbox twice. The skill treats this as a refusal, never a warning, and never picks the winner for you.

**Fix**: Decide which checkout should actually drive that inbox. In the tracked `.claude/lazy.settings.json[daemon][run_here]` of the project that should not, remove this host's entry (or empty the map to `{}`), then re-run `/lazy-core.daemon-setup`. The skill reads the map fresh, sees this host/checkout no longer named, and tears down any supervisor unit it already installed there instead of starting one.

---

## `/lazy-core.install` removed a supervisor unit, or a second machine started its own daemon

**Symptom**: `/lazy-core.install` reports `stray-unit-removed` for the supervisor unit of a checkout (or `stray-unit-awaiting-operator` / `stray-unit-failed` when it could not remove it), or — the mirror image — a second machine or checkout has started its own daemon for the same project.

**Likely cause**: `/lazy-core.install` never installs a unit, but it does remove one without asking when `daemon.enabled` is `true` and the tracked `daemon.run_here` map names another host or another checkout instead of this one. A unit for a checkout the project does not name is a leak from a synced overlay or a stale install, and leaving it loaded keeps a duplicate daemon alive. A second daemon on another machine typically means `daemon.run_here` is still a boolean or a bare host list left by an older install, which cannot say which checkout drives the project.

**Fix**: For `stray-unit-awaiting-operator`, the unit starts at boot: run the printed command in your own terminal. For `stray-unit-failed`, act on the printed reason and re-run. If the removal was wrong, point this host's `daemon.run_here` entry at this checkout and re-run `/lazy-core.daemon-setup` to install the unit again. If a second daemon is running, replace the map with a hostname-to-path map naming the one driving checkout (`/lazy-core.daemon-setup` asks and writes it), then re-run it on the others — each removes its own stray unit and never touches a unit that belongs to a different checkout.

---

## Both checkouts' daemons are halted with `inbox_collision`

**Symptom**: Two checkouts on the same host both have their daemons halted with reason `inbox_collision`, and removing the supervisor from one checkout does not clear the halt in the other.

**Likely cause**: The guard is symmetric and permanent by design — each daemon detects the collision independently at its own startup and raises its own halt block, which is state rather than a live probe. Nothing auto-clears it; only a dirty-tree halt self-clears.

**Fix**: Decide which checkout should drive the shared inbox. In the checkout that should not, remove this host's entry from the tracked `.claude/lazy.settings.json[daemon][run_here]` map (or empty it to `{}`). Then run `/lazy-runtime.recover` in the surviving checkout to clear its halt block explicitly — removing the losing checkout's supervisor alone does not do this for you.

---

## `/lazy-core.setup` stops at Step 0

**Symptom**: Running `/lazy-core.setup` halts immediately with `failed: <stderr>`, `failed: snapshot: <stderr>`, or `failed: ignored-keys: <stderr>` on its Step 0 line, and the Step 7 report shows Steps 1–6 as aborted. No child skills run.

**Likely cause (settings migration)**: The settings migration exited non-zero before any installer had a chance to read or write `.claude/lazy.settings.json`. This typically means a migration ladder file under `lazy_settings_migrations/` has a malformed `MIGRATIONS` callable, or the settings file itself is so corrupted that the ladder cannot parse it.

**Likely cause (`snapshot`)**: The record of already-uncommitted files, taken before anything is written, could not be made.

**Likely cause (`ignored-keys`)**: `.claude/lazy.settings.json` could not be read as one JSON object.

**Fix**: Read the captured stderr in the Step 7 report to identify the cause. If the settings file is corrupt, fix the JSON syntax of `.claude/lazy.settings.json`. If the error names a specific migration module, reinstall `lazycortex-core` via `/plugin update lazycortex-core@lazycortex`, then re-run `/lazy-core.setup`.

---

## `/lazy-core.setup` Step 0 prints an `unmigrated:` line and repeats it on every run

**Symptom**: Under the Step 0 line, `/lazy-core.setup` prints one or more lines like `unmigrated: <section> in <overlay path> — …`, and the Step 6 report repeats them beneath Step 0. The run itself continues and the other sections still migrate; the same line comes back every time you run `/lazy-core.setup` again.

**Likely cause**: A section carries no `_version` and its stored data does not reveal which version it is. That is either the `review` section of the tracked `.claude/lazy.settings.json`, or a section of your gitignored `.claude/lazy.settings.local.json` to which the tracked file gives no version (it has no same-named section with content, where a section holding only its `_version` does not count, or its own `review` section is of unknown version). The migration ladder cannot tell which rungs to apply, so it leaves the section exactly as stored and names it again on every run until it is stamped.

**Fix**: Follow the remedy the `unmigrated:` line itself names — stamp `_version` in that section of the file the line names — then re-run `/lazy-core.setup`. Once the section carries a version, the line disappears and the ladder treats the section like any other.

---

## `/lazy-core.setup` reports one or more child skills failed

**Symptom**: `/lazy-core.setup` completes its run but the report shows one or more child skills under the "failed" section with a reason.

**Likely cause**: A child skill (such as `/lazy-core.install`, `/lazy-guard.allow-mcp`, or `/lazy-core.agent-models`) encountered a failure that appears in its own report. `/lazy-core.setup` never aborts the chain on a child failure — it collects all results and surfaces them together.

**Fix**: Read the reason listed per failed child in the setup report. Address the root cause for each (the other entries in this guide cover the most common child failure modes). Then re-run `/lazy-core.setup` — it is idempotent, so children that already succeeded will complete cleanly again and previously-failed ones will be retried. While any child fails, setup writes no version stamp (`not-stamped`), so the project still counts as needing setup.

---

## `/lazy-core.setup` ran a child skill you didn't expect

**Symptom**: `/lazy-core.setup` runs, and among the plugins it installed or reconfigured is one you didn't intend to touch this time.

**Likely cause**: `/lazy-core.setup` has no top-level per-plugin confirmation — it discovers every applicable `<namespace>.install` skill among enabled plugins and runs the whole chain in one pass.

**Fix**: Run `/lazy-core.setup --dry-run` first to preview the full plan before committing to it. If a specific plugin should be skipped going forward, disable that plugin, then re-run `/lazy-core.setup` — every child is idempotent, so re-running after a partial or unwanted pass is safe.

## `/lazy-core.setup` reports a plugin `skipped: plugin not installed for this repo or the user`

**Symptom**: `/lazy-core.setup`'s discovery step lists one of your enabled plugins with `skipped: plugin not installed for this repo or the user` instead of running its install. The same line appears in the report of a non-interactive rollout (`lazy-core.autosetup`) for a repo.

**Likely cause**: `/lazy-core.setup` derives the enabled-plugin set purely from the `enabledPlugins` maps in `.claude/settings.json` and `.claude/settings.local.json`; the machine-wide `~/.claude/plugins/installed_plugins.json` registry, which spans every project on the host, is never an enablement signal. It only supplies where an install lives. A plugin is skipped when it is enabled in this repo's settings (synced from another machine, or another checkout) but no source for it resolves. By default setup runs from the installed plugins, so a skipped plugin has no install recorded for this repo or for the whole user — an install made only for some other project on this host does not count. A repo that carries its own `plugins/claude/<plugin>/` sources does not change that: setup ignores those sources unless a `LAZYCORTEX_PLUGIN_DIRS` export names them or setup itself runs from them, so merely having the folder in the checkout does not prevent the skip.

**Fix**: Run `/plugin install <plugin>@lazycortex` (or `/plugin update`) for this repo or for your user account, then re-run `/lazy-core.setup` — the skipped plugin's install runs on the next pass. If you want setup to use the sources in this checkout instead, name them in a `LAZYCORTEX_PLUGIN_DIRS` export or run setup from those sources. This is not a hard failure; every other enabled plugin's install still completes in the same run.

---

## `/lazy-core.setup` Step 6 reports `failed: dirty` or `failed: commit-refused`

**Symptom**: Setup runs every child successfully, then its stamp step ends with `failed: dirty: <paths>` or `failed: commit-refused: <message>`.

**Likely cause**: A `.state/lazy-core.setup.*.json` stamp file already had uncommitted changes, or git or a hook refused the stamp commit. In the second case the stamps were taken back.

**Fix**: Clear what the message names (commit or discard the stamp file, or resolve what git refused), then re-run `/lazy-core.setup`. Until it stamps, the project still counts as needing setup. A plugin whose skills ran from a session opened before `/plugin update` is stamped with the old version, so restart the session first.

---

## `/lazy-core.iterate` loops without converging, stalls at its cap, or aborts with no target

**Symptom**: A `/lazy-core.iterate` run either keeps cycling without visibly improving anything, stops after hitting its cycle cap while issues remain, makes things visibly worse round over round, or refuses immediately with `aborted-no-target`.

**Likely cause (never converges)**: Every cycle's verification finds the same issue list — nothing is actually changing between rounds. The loop trips its own `repeat` stop condition on cycle 2 and halts rather than spin forever.

**Likely cause (cap reached, issues remain)**: The fixes applied each round were too tentative for the scope, or the target bundles more independent issues than one cycle can plausibly clear.

**Likely cause (regression spiral)**: Each fix is breaking more than it solves — a sign the verification action is over-strict (flagging things that don't actually matter) or that the target is structurally wrong for iteration (e.g. a file that should be deleted, not repeatedly patched).

**Likely cause (`aborted-no-target`)**: The request that kicked off the run was too vague for Step 1 to frame a target — "fix the code", "improve everything" — with nothing concrete to iterate against.

**Fix (never converges)**: Stop and rethink the fix strategy rather than re-running as-is; also check whether the verification action itself is too strict and always re-flags work that is already fine.

**Fix (cap reached)**: Split the target into smaller chunks and re-run each separately, or re-invoke with a higher cycle cap once you're confident the loop is making real progress round over round.

**Fix (regression spiral)**: Stop, revert to the pre-loop baseline, and re-approach by hand — either loosen an over-strict verification action, or address the structural problem the spiral is really pointing at.

**Fix (`aborted-no-target`)**: Re-invoke with a concrete, narrowed target — a specific file, module, or finding list — instead of an open-ended instruction.

---

## `/lazy-core.scaffold-local` fails to resolve the registry or the core CLI

`<core-cli>` stands for the core plugin's `bin/lazycortex-core` file. The skill finds the core plugin in this order: a `LAZYCORTEX_PLUGIN_DIRS` entry, the dev-vault sibling, and last the install recorded for this repo or for the whole user (an install made only for another project is never used). The plugin cache folder is never searched for it: it keeps every version ever installed, so a search can land on an old copy. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

**Symptom**: Running `/lazy-core.scaffold-local` fails immediately with "`registry not found at <path>`", "`cannot resolve core CLI — lazycortex-core not installed`", or "`core CLI not found at <path>`".

**Likely cause (registry not found)**: `.claude/scaffold.registry.json` does not exist in this repo yet — the scaffold registry itself was never initialised.

**Likely cause (core CLI unresolved)**: None of the three places above names `lazycortex-core` for this repo or your user (the skill also prints the `error:` line naming every place searched), or the resolved root holds no `bin/lazycortex-core` file (a stale or partially refreshed plugin cache).

**Fix (registry not found)**: Run `/lazy-core.install` to initialise the scaffold registry, then re-run `/lazy-core.scaffold-local`.

**Fix (core CLI unresolved)**: Install `lazycortex-core` for this repo or for your user account if it is genuinely missing (`/lazy-core.install`), or refresh a stale cache with `/plugin update lazycortex-core@lazycortex`. Then re-run `/lazy-core.scaffold-local`.

---

## `/lazy-core.scaffold-local` rejects an entry, or a registry write / validate step fails

**Symptom**: `/lazy-core.scaffold-local` fails with "`entry … not found in the _local registry map`" while removing an entry, an underlying `scaffold set-entry` / `scaffold drop-entry` call returns `error`, the add is refused with "group `<group>` is supplied by installed plugin `<plugin>`", or the closing `scaffold validate` step reports FAIL-level findings.

**Likely cause (entry not found)**: The entry name passed for removal does not match anything currently registered under the `_local` key.

**Likely cause (group supplied by a plugin)**: The group you chose for the new template is one an installed plugin re-syncs on every install, so your own template there would collide with a shipped namesake.

**Likely cause (set-entry/drop-entry error)**: The core CLI rejected the write — malformed input, or a registry-write failure underneath.

**Likely cause (validate FAIL)**: The registry has a structural problem left over after the write — usually a hand-edit to `.claude/scaffold.registry.json` made outside this skill.

**Fix (entry not found)**: List the current `_local` entries with `scaffold list --registry <regPath>` to see the exact name on record, then retry with that name.

**Fix (group supplied by a plugin)**: Re-invoke `add` with a group name of your own. Removing an entry already filed in such a group is not blocked.

**Fix (set-entry/drop-entry error)**: Read the full error output from the failed call, correct the input it points at, then re-run `/lazy-core.scaffold-local`.

**Fix (validate FAIL)**: Open `.claude/scaffold.registry.json` directly, fix the structural issue the validation output names, and validate again.

---

## A plugin install silently skips scaffold registration, or reports a scaffold-sync collision or error

**Symptom**: A plugin's install skill reports its scaffold-template step as `none` with nothing copied, or reports `collision` or `error` for it instead.

**Likely cause (`none`, nothing copied)**: `/lazy-core.scaffold-sync` runs as an internal step of a plugin's own install (`lazy-core.install` Step 4, `lazy-python.install` Step 6) and found no `templates/*/scaffold.entries.json` manifest to copy — the plugin genuinely ships no authoring templates. This is a normal outcome, not an error.

**Likely cause (`collision`)**: Two of the plugin's own template groups declare the same template path with different globs — an authoring bug in the plugin's own `scaffold.entries.json` manifests, not something this repo's config can fix. Nothing was written; the report's message names the key and both groups.

**Likely cause (`error`)**: The `.claude/scaffold.registry.json` registry in your repo does not parse or carries a structural defect. Nothing was written; the report's message carries the findings.

**Fix (`none`)**: No action needed.

**Fix (`collision`)**: This is a defect in the plugin shipping the colliding manifests, not something to fix locally — report it against that plugin so its `scaffold.entries.json` files are edited to stop overlapping.

**Fix (`error`)**: Fix what the message names in `.claude/scaffold.registry.json`, then re-run the plugin's own install so it re-dispatches `/lazy-core.scaffold-sync`.

---

## `/lazy-core.audit` fails: "lazy.settings.json is not valid JSON"

**Symptom**: Running `/lazy-core.audit` aborts immediately with an error like "lazy.settings.json is not valid JSON".

**Likely cause**: `.claude/lazy.settings.json` was hand-edited and the edit broke JSON syntax — a trailing comma, an unclosed brace, a stray character.

**Fix**: Open the file and fix the syntax error directly, or re-scaffold it from scratch by running `/lazy-core.install` (idempotent — it fills in missing structure without touching anything already valid). Then re-run `/lazy-core.audit`.

---

## `/lazy-core.audit` reports an expert reference that "did not resolve"

**Symptom**: `/lazy-core.audit` flags one of your registered experts with a message like "reference did not resolve" for its `agent` field.

**Likely cause**: The `agent` value in `lazy.settings.json[experts]` uses a format the audit doesn't recognise, or points at an agent that no longer exists — a typo, a plugin that was removed, or an agent file that was deleted.

**Fix**: Check the `agent` field against one of the three recognised formats — `<plugin>:<name>`, `user:<name>`, or a bare `<name>`. If the target agent genuinely no longer exists, re-run `/lazy-core.install` to re-register the expert against a valid agent.

---

## `/lazy-core.audit` flags a routine's `command` or `expert` shape as invalid

**Symptom**: `/lazy-core.audit` reports one of "routine `<name>` names neither a command nor an expert + request", "... names both a command and an expert", "routine `<name>` command refused by the daemon", or "routine `<name>` dispatches unregistered expert `<expert>`" against a routine you registered — even when the plugin or expert it should be reaching looks fine.

**Likely cause**: Every routine names its worker in exactly one of two shapes — a `command` list (a plain subprocess), or an `expert` name paired with a `request` template (an expert-dispatching routine, the shape every curator and coordinator routine ships in). The audit's routine check validates both shapes, not just `command`:
- Carrying **neither** shape, or carrying **both** at once, is always a FAIL — the registry validator only accepts exactly one.
- A `command`-shape routine in the shared `.claude/lazy.settings.json` runs only when an installed plugin declared that command (see the entry on a refused routine command below).
- An `expert`-shape routine's `expert` field must name a key already present in `lazy.settings.json[experts]`; a typo, a removed expert, or a routine registered before the expert was added dispatches to nothing the runtime recognises.

**Fix**: For a routine carrying neither or both shapes, re-register it with the correct one via `/lazy-routine.register --force` — a `command` list, or an `expert` name plus `request` template, never both. For a refused `command`, follow the entry on a refused routine command below. For an unregistered `expert`, either register the missing expert through the `/lazy-core.install` expert wizard, or re-register the routine against an existing expert key with `/lazy-routine.register --force`. Re-run `/lazy-core.audit` to confirm.

---

## A routine does not run: its command is refused

**Symptom**: A routine never runs. `/lazy-core.doctor`, `/lazy-core.audit` or `/lazy-runtime.preflight` says `routine <name> does not run`, and a `routine:<name>` incident with cause `routine_command_refused` is open. The daemon goes on and the other routines run.

**Likely cause**: The command stands in the shared `.claude/lazy.settings.json`, and no installed plugin declared it, or it is not a list of strings. A job or anyone who can push to the repository can change that file, so only declared plugin commands count from it. Your own commands count only from `.claude/lazy.settings.local.json`.

**Fix**: The message names the reason. For a command of your own, run `/lazy-routine.register` for the same name with `--force` in the checkout the daemon runs in; it writes the command to the local file. For a plugin's command, install, enable or update that plugin on the daemon's machine. The program must be a full path, a `~/` path, a name on the daemon's `PATH`, or an installed plugin's name, never a path relative to the checkout. If you do not know the command and nobody here added it, do not allow it: remove the routine with `/lazy-routine.unregister`. The incident closes on the daemon's first pass after the fix.

---

## A routine registered as your own command does nothing

**Symptom**: You registered a command of your own, but it never runs in the daemon and nothing reports an error.

**Likely cause**: A command of your own is written to `.claude/lazy.settings.local.json`, which git does not copy. If you registered it in another checkout than the one `daemon.run_here` names, the daemon never sees it.

**Fix**: Run `/lazy-routine.register` again in the checkout the daemon runs in, on that machine.

---

## `/lazy-core.doctor` flags a routine as failing its type schema, or reports a retired grouping shape

**Symptom**: `/lazy-core.doctor` reports a FAIL like "`routine <name> does not conform to its type schema — daemon halts on read`", or more specifically "`retired grouping shape on routines[<name>] (<key>) — the unit of work is the group key: "all" | "file" | "dir" | [globs]`" against an entry in `.claude/lazy.settings.json[routines]`. The runtime daemon itself may independently halt with reason `routine_config_invalid` naming the same routine.

**Likely cause (schema mismatch)**: The routine's config doesn't match the schema for its declared `type` — an unknown field, a missing required one, or a value of the wrong shape. A broken entry is invisible until the daemon actually reads it; entries written by hand, seeded by an older plugin install, or left behind by a schema change are exactly the ones no write-time validator ever caught. Two related findings do not halt the daemon and only leave the routine out: `cannot use its provider` (the routine's `provider` is undeclared or invalid, or `run_when` is set on a provider paid per token) and `command refused` (see the entry on a refused routine command).

**Likely cause (retired grouping shape)**: A `git`-type routine's `group` field is still a plain boolean, or the entry still carries the retired `group_globs` key — both predate the current unit-of-work shape, which is the string `"all"` (the default), `"file"`, `"dir"`, or a list of directory globs.

**Fix (schema mismatch)**: Either hand-edit the entry in `.claude/lazy.settings.json` to match the type's schema (the finding's `detail:` names the exact field), or re-register the routine from scratch with `/lazy-routine.register --force`. `/lazy-core.doctor` only reports this finding — it never rewrites the entry for you.

**Fix (retired grouping shape)**: Run `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> routine-migrate --apply` — the migrate verb rewrites `group: false` to `"file"`, `group: true` to `"dir"`, and drops `group_globs` so the whole-tick default takes over. `<core-cli>` stands for `lazycortex-core`'s own `bin/lazycortex-core` file, run through the interpreter because the file carries no exec bit. Re-run `/lazy-core.doctor` to confirm the FAIL clears.

---

## `/lazy-core.audit` reports the daemon liveness check as WARN right after a fresh install

**Symptom**: `/lazy-core.audit`'s daemon liveness check (Agent D) reports WARN on the very first run after `/lazy-core.install`, even though nothing appears broken.

**Likely cause**: This is expected — the daemon supervisor was just installed by `/lazy-core.daemon-setup` and has not been started yet, so there is no live process or recent log line for the check to confirm against.

**Fix**: Install and start the daemon's unit with `/lazy-core.daemon-setup`, then re-run `/lazy-core.audit` once the daemon has had a chance to write its first log line.

---

## `/lazy-core.audit` silently reports nothing for the expert runtime section

**Symptom**: Agent D of `/lazy-core.audit` produces no output at all for expert runtime / daemon findings, even though experts are configured in `lazy.settings.json`.

**Likely cause**: `${CLAUDE_PLUGIN_ROOT}/bin` did not resolve in the current environment (a sandboxed session, or a plugin path that failed to expand), so the audit's Python helper (`lazy_settings.py`) could never be imported.

**Fix**: Confirm `${CLAUDE_PLUGIN_ROOT}` resolves to the actual plugin install path in your session, and that `bin/lazy_settings.py` exists at that path. If the plugin cache looks intact but the variable still doesn't resolve, restart Claude Code and re-run `/lazy-core.audit`.

---

## `/lazy-core.audit` reports that expert jobs get no execution environment in their worktrees

**Symptom**: `/lazy-core.audit` (or the expert-runtime part of `/lazy-core.doctor`) prints an `[INFO]` line under "Worktree environment" like "expert(s) `<keys>` run in job worktrees that get no execution environment — `daemon.git.worktree_links` and `daemon.git.worktree_bootstrap_cmd` are both empty". Jobs of those experts may fail because the project's virtual environment or other ignored files are missing.

**Likely cause**: An expert configured to work on its own branch runs each job in a fresh git worktree that holds tracked files only. Anything git-ignored — a virtual environment, for example — reaches the worktree only through the daemon's worktree link list or its bootstrap command, and neither is set.

**Fix**: Re-run the install of the plugin that provides the environment (for Python projects, `/lazy-python.install`) — it adds its own links. If your environment comes from elsewhere, follow the `fix:` line the audit prints: list the git-ignored paths the jobs need in `daemon.git.worktree_links`, or set `daemon.git.worktree_bootstrap_cmd`. The bootstrap command is read only from the local overlay `.claude/lazy.settings.local.json` of the daemon's checkout; a value in the tracked file is ignored. Re-run `/lazy-core.audit` to confirm the line is gone. Experts that do not work on their own branch never trigger this finding.

---

## `/lazy-core.audit` flags a reference file as over its size budget

**Symptom**: `/lazy-core.audit` reports a finding like "reference `<N>` KB over the 25|50 KB budget — split per lazy-core.reference-writing § 4.1, or declare `size-waiver:` when the file is genuinely read whole" against a file under `.claude/references/*.md`, `$HOME/.claude/references/*.md`, or `plugins/claude/*/references/*.md`.

**Likely cause**: Reference docs (protocols, schemas, contracts under `references/`) carry the same size discipline as rules — over 25 KB is a WARN, over 50 KB is a FAIL. A reference that grew past the threshold without anyone noticing is the usual cause; the audit measures every reference's byte size on every run, whether or not it changed recently.

**Fix**: Split the file along a natural section boundary — move the material no single reader needs together into a sibling reference, leaving a short numbered pointer behind, per `lazy-core.reference-writing § 4.1`. If the file is genuinely read whole by its one consumer and splitting would only fragment that reading, add `size-waiver: "<reason naming the reader>"` to its frontmatter instead — a boolean or empty value (`size-waiver: true`, `size-waiver: ""`) is itself flagged as an invalid-waiver finding and does not suppress the size finding, so the reason must be a real string. `/lazy-core.audit` only reports; it does not split or waive the file for you.

---

## `/lazy-core.audit` or `/lazy-core.slim-context` flags a description as too long, or carrying an example block

**Symptom**: `/lazy-core.audit` (in its always-loaded section) or the scan in `/lazy-core.slim-context` reports one or more findings like "`description <chars> chars over its 400 ceiling`", "`description <chars> chars over its 150 ceiling`", "`description carries an <example> block`", or, as a FAIL, "`description <chars> chars over the 1024 field limit`", each naming the skill, agent, or command file. The report also carries a `descriptions_total` line next to the always-loaded total.

**Likely cause**: Every session lists the description of every skill, agent, and command on every turn, so the field has its own length budget: at most 400 characters, and a single sentence of at most 150 characters for a skill or agent that is only ever called by name from another one. A description that narrates wake conditions, inputs, and outputs, or embeds `<example>` blocks, is paid for by every session and read by no router. Past 1024 characters it also breaks the field limit of the skill format. The `descriptions_total` figure is the sum of all these descriptions; it is a separate measurement and never counts toward the always-loaded total, so a large value there does not mean the startup budget is blown.

**Fix**: Shorten the flagged description in its own file until the finding clears: say when the artifact should fire (or, for a caller-triggered one, who calls it) and stop. Move example blocks and detailed behaviour into the body of the file, where they cost nothing until the artifact runs. Neither `/lazy-core.audit` nor `/lazy-core.slim-context` rewrites a description for you. Re-run `/lazy-core.audit` to confirm. Descriptions of plugins installed outside this repository are not yours to shorten — they are listed by Claude Code, measured by nobody here, and no repair in this repository reduces them.

---

## `/lazy-core.audit` warns "description states no invocation condition"

**Symptom**: `/lazy-core.audit` reports "`description states no invocation condition`" against a skill, agent, or command file, even though the description is short.

**Likely cause**: The description explains what the artifact does or how it works but never says when to use it. A router choosing between artifacts decides by condition — "Run when …", "Use when …", "Dispatched by …" — so a description that only describes mechanism gives it nothing to match on, and the artifact is skipped when it should fire. Length is not judged here; the length and `<example>` findings are a separate check.

**Fix**: Rewrite the description to open with the invocation condition — the situation in which the operator or a caller should reach for it — followed by, at most, a short note on how it differs from its nearest sibling. Re-run `/lazy-core.audit` to confirm the WARN clears. The audit only reports; it never edits the description.

---

## `/lazy-core.doctor` flags a line as "embeds code"

**Symptom**: `/lazy-core.doctor` reports a FAIL like "`<path>:<line> embeds code (<kind>) — move it into a plugin CLI verb or a bin/ script with its own test`" against one of your own rules, skills, agents, or reference files.

**Likely cause**: The flagged line hands an interpreter its program inline instead of naming a script on disk (`kind: interpreter` — an inline `python3 -c "..."` block, for example), runs a shell script inside a fence or a `Bash(...)` call (`kind: shell-script`), or embeds a program fence directly in the skill body (`kind: code-fence`). Every LazyCortex plugin CLI verb and its own test exist precisely so an instruction can name a tested primitive instead of carrying logic that only ever gets exercised when a session happens to run it.

**Fix**: Move the flagged logic into a `bin/` script or a plugin CLI verb with its own test, and rewrite the flagged instruction to call it by name instead of embedding the program. Re-run `/lazy-core.doctor` to confirm the FAIL clears; this check is read-only and does not move the code for you.

---

## `/lazy-core.doctor` flags a line as "runs a plugin CLI without the interpreter"

**Symptom**: `/lazy-core.doctor` reports a WARN like "`<path>:<line> runs a plugin CLI without the interpreter — the file carries no exec bit and no plugin bin/ is on PATH, so the call exits 126 on any checkout a mode-blind git client touched and under every headless spawn; spell it `"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> <verb>`" against one of your own rules, skills, agents, commands, hooks, or reference files.

**Likely cause**: The flagged line runs a plugin CLI directly instead of through the interpreter — as a bare command name, as a path to the CLI file on its own, or through a shell variable holding that path. Every plugin CLI ships with no executable bit and is never on `PATH`; such a call exits 126 the moment a mode-blind git client (obsidian-git on Android, a mode-blind Windows checkout) has ever touched the file, and under any headless spawn regardless of git history.

**Fix**: Rewrite the flagged line to run the CLI through the interpreter — `"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> <verb>` — using the exact path the finding names. Re-run `/lazy-core.doctor` to confirm the WARN clears; this check is read-only and does not rewrite the line for you.

---

## `/lazy-core.doctor` Fix L1 fails: the unit is not loaded or not found

**Symptom**: `/lazy-core.doctor` offers to restart the daemon, but the fix reports `restart-attempted` with a reason such as "is not loaded" or "Unit not found".

**Likely cause**: No supervisor unit is installed or loaded for this checkout — `/lazy-core.daemon-setup` was never run here, or was interrupted before its supervisor step.

**Fix**: Run `/lazy-core.daemon-setup` in the checkout that drives the daemon, then re-run `/lazy-core.doctor` to confirm the daemon restarts cleanly. If the reason names a `sudo` command, run it yourself in a terminal.

---

## `/lazy-core.doctor` can't clean up a dead job: Permission denied

**Symptom**: `/lazy-core.doctor` identifies a dead expert job and offers to remove its directory, but the fix fails with "Permission denied".

**Likely cause**: The job directory was created by a different user or process and the current user lacks write permission to remove it.

**Fix**: Remove the job directory by hand from your terminal with the appropriate permissions (`sudo rm -rf` or `chown` first, depending on your setup), then re-run `/lazy-core.doctor` to confirm the job no longer shows as dead.

---

## `/lazy-core.doctor` can't unregister a refused routine, or the routine keeps coming back

**Symptom**: `/lazy-core.doctor` offers to unregister a routine whose command is refused, but the fix fails with "settings file not writable" — or the fix succeeds, but the same routine reappears the next time you run `/lazy-core.doctor`.

**Likely cause (not writable)**: The settings file holding the routine is read-only or the current process lacks write permission.

**Likely cause (reappears)**: The routine is one a plugin re-adds automatically on every install — running `/lazy-core.install` again after the removal restores it because the plugin's default-routines bootstrap doesn't know it was deliberately removed.

**Fix (not writable)**: Fix the file's permissions, then re-run `/lazy-core.doctor`.

**Fix (reappears)**: If you don't want the routine at all, re-run `/lazy-core.install` and decline the relevant routine at the prompt (where the install flow offers one), rather than removing it after the fact via `/lazy-core.doctor`.

---

## `/lazy-core.doctor` skips its expert-runtime section even though experts are configured

**Symptom**: Running `/lazy-core.doctor` skips its expert-runtime health section entirely, even though `lazy.settings.json` clearly has experts configured.

**Likely cause**: The skip guard for this section only clears when it finds a non-empty `experts` section or a non-empty `external_dirs.paths` list — if your settings file stores this configuration somewhere non-standard, the guard misses it.

**Fix**: Run `/lazy-core.audit` directly — Agent D surfaces the same expert-runtime findings without the skip guard, so you can confirm what doctor missed.

---

## `/lazy-core.doctor` reports a `provider_*` FAIL finding

**Symptom**: `/lazy-core.doctor` reports one of `provider_unknown`, `provider_billing_invalid`, `provider_endpoint_incomplete`, `provider_tier_gap`, `provider_claude_literal`, or `provider_reserved_route` against your project's provider configuration.

**Likely cause**: This check takes the `providers` block from the gitignored local overlay alone — the runtime ignores a tracked `providers` section — and validates it with the same rules the runtime applies at expert-dispatch time, so a passing check here can never drift from what actually happens at spawn. `provider_unknown` means an expert's or a routine's `provider` field is neither `claude` nor a name in that block — a typo, a provider removed from this machine's local overlay while still assigned, or a provider that is only recorded in the tracked file and is therefore ignored. The others mirror `/lazy-core.providers`'s own field validation: `provider_billing_invalid` (the payment fields do not fit together: `api` takes `account`, `subscription` takes `codex_home`), `provider_endpoint_incomplete` (a blank `base_url` or `token_env`), `provider_tier_gap` (the four-tier `models` map is missing one of `fable`/`opus`/`sonnet`/`haiku`), `provider_claude_literal` (a tier value is a `claude-*` model name, which cannot route through a foreign endpoint or the local proxy), and `provider_reserved_route` (a tier value starts with `openai/`, the proxy's route for your own interactive key).

**Fix**: For `provider_unknown`, either register the missing provider with `/lazy-core.providers add <name>` or point the `provider` field at one that already exists. For the others, run `/lazy-core.providers update <name>` and correct the field the finding names; for `provider_reserved_route`, name the model by its runtime route, such as `rt-openai/<model>`. The wizard re-validates before writing, so a corrected entry clears the finding on the next doctor run. `/lazy-core.doctor` only surfaces these findings; it does not write the fix for you.

---

## `/lazy-core.doctor` reports `provider_token_missing`

**Symptom**: `/lazy-core.doctor` reports a WARN finding like "`provider_token_missing: providers.<name>.token_env=<var>`".

**Likely cause**: The `token_env` variable name recorded for that provider does not resolve in either the current environment or `~/.claude/.env` — the same two places the runtime checks when an expert actually dispatches against that provider. The entry itself is structurally valid; only the credential is missing right now.

**Fix**: Export the named variable in your shell, or add it to `~/.claude/.env`, then re-run `/lazy-core.doctor` to confirm the warning clears. If the variable name itself is wrong, run `/lazy-core.providers update <name>` to correct `token_env`.

---

## `provider_unusable`, `provider_unlimited`, or "no weekly limit" for a provider

**Symptom**: `/lazy-core.doctor` reports `provider_unusable` or `provider_unlimited`, `/lazy-core.audit` or `/lazy-core.setup` reports that a provider has no weekly limit, or a provider row carries an error such as "the account is not declared in ~/.claude/lazy.settings.json" or "no price for [...]".

**Likely cause (unlimited)**: The provider is paid per token and its account sets no weekly limit, so its spend is counted and never stops it.

**Likely cause (error)**: The provider names an account this machine has no record of, or the account has a limit but a model of the provider has no price.

**Fix**: Run `/lazy-core.providers account <account>` and give the limit, its reset moment and the four prices per model. Leave the limit out if you do not want spend to stop the provider. The numbers are yours; no skill proposes them.

---

## Jobs of one provider wait in the queue

**Symptom**: Jobs of one provider stay queued while others run. `/lazy-core.providers list` shows `jobs wait until <time>`, `/lazy-runtime.preflight` shows "probe skipped — rate limit" for its experts, or a `provider-hold:<repo>/<provider>` warning is open. The daemon is not halted.

**Likely cause (spent)**: The provider's window is closed, or its spent percent reached this project's `stop_at_percent` (97 when none is set).

**Likely cause (refused or unreachable)**: A run ended non-zero after HTTP 429 retries (an exhausted balance, quota or suspended key), which holds the provider for 30 minutes. A network failure or server error holds it for 5 minutes, or 30 when it repeats in a row.

**Fix**: Usually nothing: the next try ends the hold and its warning when the provider accepts requests again. Refill the balance or restore the key if it refused. To spend more of the window, run `/lazy-core.providers limit <provider>`. To try at once after you reset or refilled the limit, run `/lazy-runtime.recover`. Spend from sessions you start by hand is not counted in an API's percent.

---

## A provider shows "percent unknown", or no job starts because of a boundary setting

**Symptom**: `/lazy-core.providers list` shows `percent unknown`, a `provider-usage:<repo>/<provider>` warning is open, or `/lazy-runtime.tick` reports `stopped: guard_invalid`.

**Likely cause (percent unknown)**: The ChatGPT login of a subscription provider does not answer, or `codex` is not installed. Its jobs still go on, but routines with `run_when` on it do not run.

**Likely cause (`guard_invalid`)**: No ready job may start and some provider cannot be judged: its `stop_at_percent` is not a percent above 0 and up to 100, or the accounts file or an account's ledger cannot be read.

**Fix**: For an unknown percent, log that account in again with `CODEX_HOME=<dir> codex login`, naming its `codex_home` directory, or install `codex`. For `guard_invalid`, correct what the stderr line names; `/lazy-core.providers limit <provider>` sets a valid boundary.

---

## `/lazy-core.doctor` reports a `settings.language-not-a-code` or `settings.language-review-key` finding

**Symptom**: `/lazy-core.doctor` reports a WARN like "`<key> holds "<value>", not an ISO 639-1 code`" or an INFO like "`review.language is present but no longer read`" against `.claude/lazy.settings.json`.

**Likely cause (`settings.language-not-a-code`)**: One of the settings schema's language keys — the root `language`, `spec.language`, `wiki.language`, `wiki.domains.language`, or a `products[<key>].language` entry — holds a free-form name (`russian`, `english`) instead of the ISO 639-1 code the code that reads it compares against. When the value plainly names a language (`russian`, `english`), the finding's `detail:` carries the ISO 639-1 code of that language (`ru`, `en`) as a proposed rewrite; a value that names no language is reported with `detail: no known mapping` and left for you to correct by hand.

**Likely cause (`settings.language-review-key`)**: `review.language` is still present in `.claude/lazy.settings.json`, but review no longer reads that key at all — it is dead configuration, not a functional problem.

**Fix (`settings.language-not-a-code`)**: Re-run `/lazy-core.doctor` and accept the rewrite it offers for a value that names a language — it corrects the key to the right ISO 639-1 code after you confirm. For a value with no known mapping, edit that key in `.claude/lazy.settings.json` by hand to the correct code (`ru`, `en`, etc.), then re-run `/lazy-core.doctor` to confirm the WARN clears.

**Fix (`settings.language-review-key`)**: Accept the removal `/lazy-core.doctor` offers, or delete `review.language` from `.claude/lazy.settings.json` yourself — it has no effect either way.

---

## `/lazy-core.doctor` reports a routine missing its mandatory protocol

**Symptom**: `/lazy-core.doctor` reports a WARN like "`routine <name> is missing its mandatory protocol <id> — its jobs write markdown with no style contract`" against a coordinator or wiki routine.

**Likely cause**: Routines whose jobs write markdown into your vault must carry a protocol that fixes the prose shape — the review and spec coordinator-watch routines carry their coordination playbook, and the wiki scan, relink and domain routines carry the core markdown-prose protocol. A plugin's install seeds it. A routine you edited by hand, or a settings file restored from before the plugin shipped the seed, lacks it. Only routines actually registered here are checked.

**Fix**: Nothing to decide — doctor appends the missing protocol itself during the run and lists it under `### Applied`. The step only adds; protocols you attached yourself are untouched. Optional protocols are never checked or added by doctor; attach those with `/lazy-routine.offer-protocols`.

---

## `/lazy-core.doctor` reports a name outside the naming canon, a dead key, or an off-canon bot identity

**Symptom**: `/lazy-core.doctor` reports a WARN like "`<kind> <current> is outside the naming canon (-> <canonical>)`", "`expert key <current> carries a plugin namespace`", "`dead key <key> in <where>`", or "`bot identity <email> is off the @bot.invalid canon`".

**Likely cause (naming canon)**: Settings or files written before a plugin adopted the dot-namespace canon still carry the old form — a routine key without the owning plugin's `lazy-*` namespace, an unrecognised hook short name, a customised template under its pre-namespace file name, or an expert key that wrongly gained a plugin namespace (expert keys stay `<domain>.<role>`).

**Likely cause (dead key)**: `isolate` or `allow_merge` inside a routine block, or `daemon.git.max_concurrent_tasks`, belonged to a retired feature; the runtime ignores them with a warning.

**Likely cause (bot identity)**: A `git_author` email on an expert or routine does not end in `@bot.invalid`, the domain that loop detection and the coordinators' operator-versus-bot checks rely on.

**Fix**: Re-run `/lazy-core.doctor`. A canon rename is applied in place without a prompt — the settings key, or the file moved to its canonical name, never deleted and never replaced by a fresh default. For an expert key, the derived `git_author` and every routine naming that expert move with it, and a renamed routine keeps its last-run record so it does not fire an unscheduled pass. A name whose owning plugin cannot be resolved is left alone. A dead key is deleted only after you accept the offer, and only that key goes, never the routine around it. A bot identity is rewritten to the canonical domain with the local part kept, also after you accept.

---

## `/lazy-core.doctor` reports a sanitizer routine that is not registered

**Symptom**: `/lazy-core.doctor` reports a WARN "`sanitizer routine <name> is not registered`" for `lazy-core.autocheckup`, `lazy-memory.cleanup`, `lazy-review.sanitize`, or `lazy-wiki.doctor-apply`.

**Likely cause**: The state sanitizers run only when their routines are registered, and an install that predates them leaves the repo unsanitized. The check applies per plugin: `lazycortex-core` always, `lazycortex-review` when it has a `review` section, and `lazycortex-wiki` when it has at least one wiki scope. It stays silent when the daemon is disabled or the owning plugin is disabled or unconfigured.

**Fix**: Accept the offer doctor makes, which re-runs the owning plugin's install (`/lazy-core.install`, `/lazy-review.install`, or `/lazy-wiki.install`), or run that install yourself, then re-run `/lazy-core.doctor`.

---

## `/lazy-core.doctor` reports a plugin marketplace that is not declared in project settings

**Symptom**: `/lazy-core.doctor` reports a WARN "`<plugin>@<marketplace> enabled but marketplace not declared in project settings`".

**Likely cause**: The project enables a plugin, but its marketplace is registered only globally on your machine. On a fresh clone or another machine the plugin is silently never loaded.

**Fix**: Re-run `/lazy-core.doctor`; when the marketplace source resolves from your user settings or known marketplaces, doctor copies the source block into the project settings file that enables the plugin and touches nothing else. When the finding says `source unknown`, doctor cannot invent a marketplace source — supply it yourself, then re-run.

---

## `/lazy-core.doctor` reports an MCP permission entry that "will never match"

**Symptom**: `/lazy-core.doctor` reports a WARN "`MCP permission entry will never match — wildcards/braces are not expanded`", quoting an entry such as `mcp__github__*`, and the tools of that server keep prompting.

**Likely cause**: Claude Code matches permission entries as exact strings. A wildcard or brace expansion in an `mcp__` entry is a silent no-op, so every call falls through to the per-call prompt.

**Fix**: Run `/lazy-guard.allow-mcp <server>`. It reads the server's real tool list and writes concrete, risk-sorted entries to the right settings file.

---

## `/lazy-core.doctor` reports a plugin as outdated, or says content findings were suppressed

**Symptom**: `/lazy-core.doctor` reports a WARN "`plugin <name>@<marketplace> is outdated (<installed> -> <latest>)`", and an INFO line says content findings on that plugin's rules were suppressed.

**Likely cause**: The marketplace holds a different version than the one installed. In a repo that only consumes plugins, doctor holds back content findings on that plugin's rule copies, because the upgrade overwrites them. A plugin whose version either side does not carry is never reported.

**Fix**: Doctor runs the plugin update itself and lists the version change under `### Applied`. The new files take effect only after you restart the session, and a minor version bump also needs the plugin's install (`/<namespace>.install`) run after that restart. Then re-run `/lazy-core.doctor` to surface any content findings that were held back.

---

## `/lazy-core.doctor` lists a spec-catalog repair that did not apply, or an orphaned gate

**Symptom**: In the Spec section, `/lazy-core.doctor` shows a FAIL quoting a repair message, or offers an (ask) fix for a gate that is true while an earlier gate is false.

**Likely cause (repair did not apply)**: Doctor's mechanical spec repairs, run before the spec audit, each have exactly one correct result and are applied without a question. A finding that stayed unapplied carries in its message the reason the repair could not land.

**Likely cause (orphaned gate)**: A later gate is true while an earlier one is false. Two repairs are valid, so doctor never picks one: turn the later gate off, or halt the asset.

**Fix**: Clear the reason the message names and re-run `/lazy-core.doctor`. For an orphaned gate, pick the repair you want from the offered fixes. The audit part of the section is read-only; carry out each finding's repair route yourself.

---

## `/lazy-core.agent-models` fails with "invalid --scope value"

**Symptom**: Running `/lazy-core.agent-models` (or `/lazy-core.slim-context` Phase 7) produces an error about an unrecognised flag.

**Likely cause**: A flag other than `--scope=auto`, `--scope=project`, `--scope=global`, or `--dry-run` was passed to the skill. Any unrecognised token causes an immediate fail.

**Fix**: Re-run with a valid flag. Valid scope values are `auto` (default), `project`, and `global`. Example: `/lazy-core.agent-models --scope=project`.

---

## An agent dispatches to the default model despite a tier being configured

**Symptom**: An agent you assigned a tier via `/lazy-core.agent-models` (e.g. `opus`) runs on the default model instead.

**Likely cause**: The tier value stored in `lazy.settings.json` is not one of the recognised tier strings (`haiku`, `sonnet`, `opus`, `fable`). A typo (e.g. `"sonnet-3-7"`, `"claude-opus"`) causes the hook to treat the entry as unset and fall through to the default model. The hook emits a warning to stderr but never blocks the dispatch.

**Fix**: Run `/lazy-core.agent-models` to review and correct the entries. The skill fills only missing entries by default — to replace an incorrect value, remove the bad entry from `lazy.settings.json` first (the skill will then detect it as missing and prompt you to fill it in), or run `/lazy-core.doctor` which flags unrecognised tier values as a configuration error and offers to fix them.

---

## An agent's model tier changes on its own after upgrading a plugin

**Symptom**: You never touched an agent's tier in `agent_models`, but after `/plugin update` and a re-run of that plugin's install (or `/lazy-core.setup`), the tier recorded for one of its agents now differs from what it was before.

**Likely cause**: Every tier a plugin's install seeds is written as an object — `{"tier": <value>, "seeded_from": <value>}` — never a bare string, where `seeded_from` records the shipped default in force at the moment it was written. As long as `tier` still equals `seeded_from` (nobody has edited that entry since it was seeded), a reseed silently rewrites both fields to whatever `lazycortex-core`'s `default-tiers.json` now recommends — a stale shipped default is not treated as the operator's choice, so this is expected behaviour, not a bug. The moment `tier` and `seeded_from` diverge — because you, or the `/lazy-core.agent-models` wizard, changed the value by hand — the entry becomes a pin, and every future reseed leaves it untouched (`kept-local`) regardless of what the shipped default says.

**Fix**: No action needed if you want the current shipped recommendation — this is intended. If you want to keep a specific tier permanently regardless of future plugin updates, pin it explicitly with `/lazy-core.agent-models`; the wizard's write makes `tier` diverge from `seeded_from`, and the entry stops moving on every later reseed.

---

## `LAZY_AGENT_MODEL_FLOOR` has no effect

**Symptom**: You set `LAZY_AGENT_MODEL_FLOOR` in your environment to cap the maximum model tier, but agents still dispatch at a higher tier than intended.

**Likely cause**: The env var value is not one of the recognised tier names (`haiku`, `sonnet`, `opus`, `fable`). The hook logs a warning to stderr and ignores an unrecognised floor value entirely.

**Fix**: Confirm the value of `LAZY_AGENT_MODEL_FLOOR` in your shell environment (`echo $LAZY_AGENT_MODEL_FLOOR`). Correct it to one of `haiku`, `sonnet`, `opus`, or `fable`, then restart Claude Code so the hook picks up the updated environment.

---

## A dispatch string appears in multiple `agent_models` groups and routes unexpectedly

**Symptom**: An agent routes to an unexpected model tier. Inspecting `lazy.settings.json` reveals the same dispatch string listed under two different group keys with different tier values.

**Likely cause**: The `model-router` hook flattens all groups at load time. When the same dispatch string appears in more than one group, the last group processed wins and a warning is emitted to stderr.

**Fix**: Run `/lazy-core.agent-models` to audit the current state. After the skill reports, remove the duplicate entry from the group where it should not appear — the skill writes only missing entries and will not remove duplicates automatically. Running `/lazy-core.doctor` will also flag cross-group duplicate keys as a configuration error.

---

## An agent pinned via `/lazy-core.agent-models` doesn't route on daemon dispatches

**Symptom**: You pinned a tier for an expert's agent through `/lazy-core.agent-models`, confirmed the entry landed in `agent_models` in `lazy.settings.json`, but jobs dispatched to that expert by a routine still resolve to no explicit model, or a different tier than you expected.

**Likely cause**: The expert runtime resolves `agent_models` from the **project-scope** `lazy.settings.json` only — a headless daemon dispatch never sees the global file (`~/.claude/lazy.settings.json`), even though the interactive `lazy-core.model-router` hook does merge global under project. If the entry landed in the global file — because the owning plugin's install scope was global, or because a scope flag routed it there — the daemon-facing resolver never reads it.

**Fix**: Re-run `/lazy-core.agent-models`. The wizard now detects when a dispatch string matches an `experts.<name>.agent` entry (or the built-in doctor dispatch, `lazycortex-core:lazy-runtime.doctor`) in the current repo, and routes that entry to the project-scope file automatically regardless of its group — re-running moves any existing global-only pin into scope. If you hand-edited `lazy.settings.json`, move the entry from the global file into the project's `.claude/lazy.settings.json[agent_models]` yourself.

---

## A non-interactive rollout leaves some agent-model tiers or MCP entries unresolved

**Symptom**: A repo processed by a non-interactive rollout (no one answering prompts) comes back with some `agent_models` entries or MCP `allow`/`ask` entries applied, and others still missing — the run's own report lists the leftovers as `needs-interactive`.

**Likely cause**: Both `/lazy-core.agent-models` and `/lazy-guard.allow-mcp` only auto-apply, without a user channel, the subset of decisions that are already recorded rather than guessed. For `/lazy-core.agent-models`, that means curated tiers from `default-tiers.json` (Batch 1) land automatically, while agents with no curated tier (Batches 2 and 3) have no safe default to pick and are left missing. For `/lazy-guard.allow-mcp`, that means new `allow`/`ask` entries at a scope the skill can already infer from existing entries, and preload-hook merges into a hook that already exists, apply automatically — while an undetermined scope, an `allow`→`ask` reversal, a cross-scope leak, or the initial "install the preload hook at all?" decision all require a person's judgment and are reported rather than guessed.

**Fix**: Run the interactive form of the skill directly to clear the remainder — `/lazy-core.agent-models` for the still-missing agent tiers, or `/lazy-guard.allow-mcp <server>` for the still-open MCP scope, reversal, or leak-cleanup decisions — and answer the prompts once. Both skills are idempotent: entries already applied by the non-interactive pass are left untouched, and only the reported `needs-interactive` items re-prompt.

---

## `/lazy-core.agent-models` keeps re-offering tiers for a plugin you removed from this repo

**Symptom**: Batches 2/3 of `/lazy-core.agent-models` repeatedly prompt for model tiers on agents belonging to a plugin you disabled or stripped from this repo's `enabledPlugins`, even though you skip that batch every time — the same agents come back on the next run.

**Likely cause**: Agent discovery (Step 3) originally kept a plugin's agents in scope purely from `~/.claude/plugins/installed_plugins.json`'s install-scope record (a `user` install, or a `project` / `local` one for this repo's main checkout — a subdirectory or linked worktree maps to it). That machine-wide registry records *where a plugin was ever installed*, not whether this repo still wants it — so a repo that removed the plugin from `enabledPlugins` (tracked or local overlay) kept the stale project-scope record, and every one of that plugin's agents was re-seeded into the missing list on every run.

**Fix**: Run `/plugin update lazycortex-core@lazycortex` to pick up the enablement filter — Step 3 now also drops any plugin whose merged `enabledPlugins["<plugin>@<marketplace>"]` isn't `true` for this repo, so a disabled plugin's agents stop being offered. Re-run `/lazy-core.agent-models` to confirm the batch no longer includes them. Re-enabling the plugin later makes its agents reappear normally on the next run.

---

## `/lazy-core.agent-models` prunes a `<plugin>:<skill-name>`-shaped `agent_models` entry

**Symptom**: An `agent_models` entry keyed like `superpowers:brainstorming` — a plugin-namespaced key naming a skill rather than an agent — disappears the next time `/lazy-core.agent-models` runs, reported among the stale entries removed, even though the skill itself still works fine.

**Likely cause**: The `lazy-core.model-router` hook only matches `Agent(subagent_type: …)` dispatches; a skill invoked through the `Skill` tool is never routed through `agent_models` at all, so a skill-shaped key could never actually steer anything. The staleness check in Step 4 used to leave such keys alone because it could not prove a skill's non-existence the way it proves an agent file is gone; it no longer exempts them — if the owning plugin's cache has no `agents/<stem>.md` for that stem, the key is pruned under the same "agent was deleted" proof as any other stale entry. `lazycortex-core` 9.4.4 also dropped the five built-in `superpowers:*` keys from `default-tiers.json` for the same reason — none of them were live routes.

**Fix**: No action needed — a pruned skill-shaped key was inert and controlled nothing. If you actually want to pin a model tier for something a superpowers skill dispatches, find the real `Agent(subagent_type: "<name>")` call it makes and pin that agent's own dispatch string instead — `/lazy-core.agent-models` will offer it normally once it is discovered.

---

## MCP tools keep prompting for permission after running `/lazy-guard.allow-mcp`

**Symptom**: You ran `/lazy-guard.allow-mcp` for a server but Claude Code still asks for permission every time a tool from that server is called.

**Likely cause 1**: The permissions were written to `settings.json` (tracked) but Claude Code applies permissions from `settings.local.json` (gitignored). The skill defaults to `settings.local.json`; if you have a `settings.json` entry for the same tool, the two files may conflict.

**Likely cause 2**: The server's tools fall into the "medium-risk / skip" bucket — these are intentionally left out of both `allow` and `ask` lists so Claude Code prompts once per call for the user to decide in context. This is the intended behaviour for tools in that bucket.

**Fix for cause 1**: Re-run `/lazy-guard.allow-mcp` — it will detect the cross-scope duplicates and strip the redundant entries from the tracked `settings.json` automatically after per-entry confirmation.

**Fix for cause 2**: If you want the tool always allowed without a prompt, run `/lazy-guard.allow-mcp` again and explicitly override the classifier for that tool when prompted.

---

## `/lazy-guard.allow-mcp` stops: server not found or server not loaded

**Symptom**: Running `/lazy-guard.allow-mcp <server-name>` produces an error like "server not found — discovered servers are: …", or the server is defined but skipped with "server isn't loaded — restart Claude Code and re-run".

**Likely cause (not found)**: The server name passed as input is not defined in `~/.mcp.json` or `./.mcp.json` at this scope. Either the name is misspelled or the server definition has not been added yet.

**Likely cause (not loaded)**: The server is defined in `.mcp.json` but has zero matching `mcp__<server>__*` tools visible in the current session. The server may have failed to start, or the session predates its definition. The skill never invents tool names.

**Fix (not found)**: Check the server name against the list shown in the error. Correct the typo or add the server entry to the appropriate `.mcp.json` file, then re-run `/lazy-guard.allow-mcp`.

**Fix (not loaded)**: Restart Claude Code so the server loads and its tools become visible in the session, then re-run `/lazy-guard.allow-mcp`.

---

## `/lazy-repo.mark-public` Step 4 won't proceed: FAIL findings still unresolved

**Symptom**: `/lazy-repo.mark-public` halts at Step 4 with a message that FAIL findings remain.

**Likely cause**: At least one secret-class (category A) finding from the Step 2 audit was not resolved during Step 3. The skill requires every FAIL finding to be encrypted, template-ized, or redacted before it will write the waiver file or proceed to the GitHub visibility flip.

**Fix**: Return to Step 3 and choose a resolution strategy for each outstanding FAIL finding — encrypt the value, replace it with a template placeholder, or redact it from the file. Once all FAIL findings are gone, re-run `/lazy-repo.mark-public` to continue from Step 4 (the skill is idempotent and will resume cleanly).

---

## `/lazy-repo.mark-public` Step 5 fails: `gh` not on PATH or unauthenticated

**Symptom**: The GitHub visibility flip at Step 5 of `/lazy-repo.mark-public` does not run, with an error about `gh` not being found or requiring login.

**Likely cause**: GitHub CLI (`gh`) is not installed on the current machine, or `gh auth login` has not been run.

**Fix**: Install GitHub CLI (`brew install gh` on macOS, or see [cli.github.com](https://cli.github.com)) and run `gh auth login`. Then execute `gh repo edit --visibility public` manually from the repo root when ready. The security audit and waiver file created by earlier steps remain valid — no need to re-run the full flow.

---

## The pre-commit hook doesn't fire on commits

**Symptom**: You commit to a public repo and Claude Code does not scan staged changes.

**Likely cause 1**: `.guard-public.json` is missing from the repo root. The pre-commit hook uses the presence of this file as the opt-in signal — without it, scanning is disabled.

**Likely cause 2**: You committed with a chained or flag-form command — `git add . && git commit -m "..." && git push`, `git -C <dir> commit`, or `cd <dir> && git commit` — on a plugin version older than this fix. Earlier versions of the `lazy-guard.check-public` hook only recognized a `Bash` command that literally started with `git commit`, so any chained invocation slipped through unscanned even with `.guard-public.json` present.

**Fix for cause 1**: Run `/lazy-repo.mark-public`. The skill creates `.guard-public.json` at the repo root with the correct schema, which is the opt-in signal that activates the hook. From the next commit onward, every `git commit` triggers the scan automatically.

**Fix for cause 2**: Run `/plugin update lazycortex-core@lazycortex` to pick up the current hook, which detects `git commit` anywhere in the command — chained or flag-prefixed — not just at the start. Restart any open Claude Code sessions afterward; hook registrations are held in memory for the session's lifetime.

---

## Git staging is refused: "another Claude session is staging…"

**Symptom**: A `git add`, `git commit`, or equivalent staging call is refused with a message naming another Claude Code session as the current staging holder, even though you don't see another session obviously active.

**Likely cause**: The per-repo staging lock (`lazy-git.lock` in the repository's shared git directory, `<main checkout>/.git/lazy-git.lock` — the same file from a linked worktree) is held by a session whose PID is dead, on a different host, or has sat idle past the staleness threshold — the hook's auto-break heuristics only release the lock once one of those conditions is confirmed, so a genuinely-recent hold on the same host is (correctly) treated as still in progress and blocks new staging. This applies only when the repo runs the staging-window mutex row of `lazy-core.git-guard`.

**Fix**: Run `/lazy-core.git-status` to see who holds the lock, how long it has been held, and whether the break-the-lock heuristics already consider it breakable. If the report shows it should already be breakable, retry the git operation — the hook re-evaluates on the next call. If the lock is genuinely stuck (the holder confirmed abandoned, heuristics not yet satisfied), run `/lazy-core.git-unlock`; it shows the same holder details and asks for confirmation before force-clearing the lock.

---

## A `git commit`, `git add`, `git rm`, or `git mv` is refused: "the git index belongs to the operator"

**Symptom**: A `git commit` (bare, `-a`/`-am`, `.`, `:/`, or a directory pathspec), a `git add` that would stage file content, a `git rm`, a `git mv`, or an `mcp__git__git_add` / `mcp__git__git_commit` call is refused with a `lazy-core.git-guard` deny message saying the git index belongs to the operator and naming the required explicit-pathspec form.

**Likely cause**: The repo's default git-guard row is the pathspec discipline — the shared index is treated as operator territory, not session scratch space. Under this row, `git add` may only register a path with `-N` (no content staged); `git rm` and `git mv` are refused outright because both auto-stage as a side effect; a commit must name every path explicitly (`-- <path> <path>`) — never bare, `-a`/`-am`, `.`, `:/`, or a directory pathspec; and the MCP `git_add` / `git_commit` tools are refused unconditionally because neither can carry a pathspec at all.

**Fix**: Rephrase into the canonical form the deny message names — never retry verbatim and never bypass with `--no-verify`. For a new file, run `git add -N <path>` to register it, then commit with `git commit -m "..." -- <path> <path>`. For a rename or delete, use a plain Bash `mv` / `rm` in the worktree (never `git mv` / `git rm`), then commit the old and new paths explicitly. Switch any MCP git-tool call to the equivalent Bash `git` command. `git reset` stays unrestricted. A bare or broad commit is only accepted mid-merge/rebase/cherry-pick (git itself refuses a partial commit there) or as `--amend` against an already-clean index.

**Likely cause (a legitimate command was refused, pre-5.19.0)**: Two separate parser bugs in `lazy-core.git-guard`, both fixed in core 5.19.0, could deny an already-correct command. First, a quoted multi-paragraph `-m` message containing a blank line was split into two invocations at the newline before quote-balance was checked, so an ordinary `git commit -m "subject\n\nbody"` came back looking unbalanced and got denied outright. Second, `git -C <other-repo> ...` was judged against the *current* repo's guard settings instead of the repository the command actually targets, so a legitimate cross-repo command (for example, a publish mirror sync) was refused as if it touched the shared index here.

**Fix (legitimate command refused)**: Run `/plugin update lazycortex-core@lazycortex` to pick up core 5.19.0 or later, then restart any open Claude Code sessions — hook registrations are held in memory for the session's lifetime. Re-run the same command afterward: a multi-line commit message now parses as one invocation, and a `-C <dir>` command is judged against the repository it actually names rather than the current one.

---

## A correctly-formed commit is still refused: the index isn't clean

**Symptom**: A commit refused by `lazy-core.git-guard` even though the pathspec is explicit and correct, nothing this session staged is involved, and the refusal names the git index as belonging to the operator with an instruction not to touch or reset it.

**Likely cause**: The pathspec-discipline row now checks that the index is actually clean before letting any commit through, not just that the commit call itself uses the right form. A session never stages content of its own, so anything already staged when a commit is attempted belongs to the operator -- parked work-in-progress, or a poisoned index left by something else: a swapped index from a failed partial commit, or a lagging index where a pull, merge, or rebase raced a stage write and left staged paths that already match `HEAD`. The hook polls briefly for the index to clear on its own before denying.

**Fix**: Do not run a git reset on the index yourself. Escalate to the operator -- only they can tell deliberate work-in-progress apart from stray leftover from a failed run or a genuine untrack. Once the operator has resolved it their own way and the index reports clean, retry the commit.

---

## Phantom staged content appears after a cloud-sync client touches the repo

**Symptom**: `git status` suddenly reports staged content nobody staged, or a commit is refused by `lazy-core.git-guard` citing an unclean index — right after the working tree passed through a machine running Dropbox, iCloud Drive, or a similar sync client, with no session actually mid-commit. A file named `index (<name>'s conflicted copy <date>)` sits beside `.git/index` inside `.git/`.

**Likely cause**: A cloud-sync client raced git's own rename-replace write of `.git/index` and resolved the conflict by keeping an older index under the live name while stashing the newer one — the version git actually wrote last, parked staging included — under a `... conflicted copy ...` filename. `git status` then reads the resurrected older index and reports content nobody staged. Both `lazy-core.git-guard`'s pre-flight and the runtime daemon's own pre-tick git sync heal this automatically before judging anything: they restore the newest conflicted copy over the live index and remove the litter, so the symptom is usually gone by the time you look. The heal judges by content against `HEAD`, not by file timestamp — an ordinary `git status` rewrites the live index and would make a resurrected stale copy look newest by mtime alone, so the guard instead restores the newest signature-valid copy only when that copy stages nothing beyond `HEAD` while the live index does stage something beyond it. When neither the copy nor the live index agrees with `HEAD`, both are genuinely different staged states nothing here can rank, so the guard leaves everything untouched (reported as `ambiguous`) rather than pick one by guesswork. The heal only fires when no git operation is mid-flight (`index.lock` absent).

**Fix**: Retry the git command once — the guard heals on the next pre-flight and the phantom content disappears on its own. If it persists (an `index.lock` is stuck, the newest copy fails the signature check, or the report comes back `ambiguous`), run `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> index-guard` from the repo root to heal by hand; it prints a report of what it restored and removed. Never hand-copy or delete the `... conflicted copy ...` file yourself — the guard's content-against-`HEAD` comparison protects any legitimately parked staging that a manual copy could otherwise clobber. On an `ambiguous` report, inspect both states by hand (`git diff --cached` against each index file) before deciding which one to keep.

---

## A routine's expert spawns keep timing out or the job dies doing nothing

**Symptom**: A routine (inbox, schedule, git, or md-scan) that dispatches to an expert never produces a result — the job sits until it eats the routine's wall timeout and dies, with no useful output in `response.json`. `/lazy-expert.collect-job` eventually reports `status: failed` or the job never leaves `active`.

**Likely cause**: Expert spawns run headless and hermetic (`claude -p ... --strict-mcp-config`) — by default an expert loads no MCP servers at all, only the ones declared per-expert via `mcp_config` in `lazy.settings.json[experts]`. If one of those declared servers hangs on initialization (a stdio server waiting on a socket that never connects, a remote server that needs interactive auth) or fails to spawn, the whole `claude -p` invocation stalls until the routine's timeout kills it. The expert never gets to write a response, so the job looks like it silently died.

**Fix**: Run `/lazy-runtime.preflight` (optionally `/lazy-runtime.preflight <expert-name>` to target one expert). It emulates the same spawn the pump uses, with a trivial prompt that does no real work, and reports each declared MCP server's status — `connected`, `timed-out`, `auth-required`, or `spawn-failed`. For a timed-out or failing server it offers to drop the server from that expert's `mcp_config` (the expert then spawns hermetically without it) or, for a server that needs interactive login, prints the exact `claude mcp login <name>` command to run by hand before re-running. Re-run `/lazy-runtime.preflight` after applying a fix to confirm the expert is launchable, then re-dispatch the routine.

---

## Every expert spawn goes silent for the whole idle window on macOS

**Symptom**: Every expert job on a macOS host starts and then produces nothing — no transcript, no session file, no output — until the idle window runs out and the job is killed. A manual `claude -p` run in the same checkout works fine. `/lazy-runtime.preflight` may report a `fail` line for the checkout above the expert table.

**Likely cause**: A `permissions.additionalDirectories` entry points into a location macOS protects behind a consent prompt — `~/Downloads`, `~/Desktop`, `~/Documents`, iCloud, or `/Volumes`. An interactive session can answer that prompt. A headless expert spawn cannot, so it blocks at startup waiting for an answer nobody gives. Before each spawn, the runtime strips such an entry from the checkout's local overlay, `.claude/settings.local.json`, on its own, and preflight only warns about it there. An entry in the tracked `.claude/settings.json` is not stripped, and preflight fails on it. An entry in `~/.claude/settings.json` is flagged as a failure for any expert whose `setting_sources` includes `user`.

**Fix**: Run `/lazy-runtime.preflight` and read the `fail` line it names. Remove the protected-location entry from the tracked `.claude/settings.json`, or point it at a directory outside the protected locations. If the entry sits in `~/.claude/settings.json`, either clean it there or drop `user` from the affected expert's `setting_sources`. Re-run `/lazy-runtime.preflight` to confirm the `fail` is gone, then re-dispatch the job.

---

## A live expert job gets killed and re-spawned while it's still working

**Symptom**: An expert job — especially one dispatched to an `opus`-tier agent producing a long response — gets killed and re-spawned partway through, sometimes several times in a row, even though the process was still working and never actually froze.

**Likely cause**: The daemon's pump kills and re-spawns an expert's process group after `daemon.stream_idle_timeout_sec` seconds of stdout silence, treating a silent stream as a frozen one. An `opus`-tier expert composing a long document can legitimately think in silence for minutes, which the watchdog can't tell apart from a genuine freeze. Versions of `lazycortex-core` before this fix shipped (and seeded via `/lazy-core.install`) a 90-second default, which routinely fired on a live opus job — up to `stream_max_retries` times in a row before the job was left with a transient error. The shipped default is now 900 seconds. A `daemon` section that still carries exactly the old seeded literal `90` is raised to `900` automatically the next time settings are migrated; any other explicit value you set yourself, including one you happened to also pick as `90`, is left untouched, since the migration only recognises its own former seed by matching the literal, not the key's mere presence.

**Fix**: If you never set `stream_idle_timeout_sec` yourself, no action is needed beyond being on a current `lazycortex-core` — the migration applies the next time `lazy.settings.json` is read (for example, on the next `/lazy-core.install` or `/lazy-core.setup` run, or the daemon's own next tick). If you deliberately set a low value and are now dispatching long-thinking `opus` jobs, raise `daemon.stream_idle_timeout_sec` in `.claude/lazy.settings.json` yourself — 900 seconds is the current shipped default and a reasonable floor for opus-tier work.

---

## An expert (or the built-in doctor) runs on an unexpected, unpinned model

**Symptom**: A dispatched job — including the daemon's own built-in health-check routine — appears to run on whatever model your interactive CLI happens to default to on that machine, rather than the tier you configured. There is no error; the daemon's spend or behaviour just looks inconsistent across machines or over time.

**Likely cause**: The dispatch resolved to no explicit model pin — no per-expert `model` override and no matching entry for the agent's dispatch string in `agent_models`. Every dispatchable agent, including the daemon's built-in doctor, is expected to resolve an explicit tier; when it can't, the spawn silently inherits the CLI's ambient default instead of failing loudly. The runtime records a best-effort `unpinned_model` incident on the repo's error ledger the first time this happens for a given expert, but nothing on the surface blocks the dispatch itself.

**Fix**: Run `/lazy-runtime.preflight` — it emulates the same spawn and reports a FAIL with a `pin-model` fix offer for any expert that resolves no model; accept the fix to pin a tier directly into the project's `agent_models`. For the built-in doctor routine specifically, re-run `/lazy-core.install` — its install step seeds the doctor's own expert entry (agent reference plus a `sonnet` default tier) into the project scope, which is what the runtime reads for that dispatch.

---

## `/lazy-runtime.preflight` has nothing to validate

**Symptom**: Running `/lazy-runtime.preflight` reports "No expert-shape routines carry an expert to validate" and exits without probing anything.

**Likely cause**: Every registered routine is either `command`-shape (a plain subprocess, no expert dispatch) or targets a cross-repo expert (`expert@<repo>`) rather than an expert local to the repo you ran the preflight from. The skill only emulates spawns for experts it can actually launch from the current repo.

**Fix**: Register an `expert`-shape routine first via `/lazy-routine.register`, or run `/lazy-runtime.preflight` from inside the repo that actually owns the expert you want to validate.

---

## `/lazy-runtime.preflight` reports every server `timed-out` at once

**Symptom**: The preflight report shows every declared MCP server for an expert as `timed-out`, even servers that normally connect fine.

**Likely cause**: The probe hit its 90-second wall budget on the whole spawn, not on one individual server — this usually means the `claude -p` invocation itself never got going, most often because `claude` isn't on `PATH` in the environment the preflight ran in, or the CLI isn't authenticated.

**Fix**: Confirm `claude` resolves and works by hand: run `claude -p "hi"` directly in your terminal. If that hangs or errors, fix the underlying `claude` CLI setup (PATH, authentication) first, then re-run `/lazy-runtime.preflight`.

---

## `/lazy-runtime.preflight` shows a provider message instead of server statuses

**Symptom**: For an expert bound to a `provider`, the preflight table shows a message in the server-statuses cell and no MCP server was probed.

**Likely cause**: The pump would refuse that job before spawning it — the provider entry does not validate, its `token_env` variable resolves in neither the environment nor `~/.claude/.env`, its account cannot be used, or a `stop_at_percent`, the accounts file or the ledger is unusable.

**Fix**: Act on what the message names. Correct the provider entry with `/lazy-core.providers update <name>`, the account with `/lazy-core.providers account <account>`, or the boundary with `/lazy-core.providers limit <name>`, or export the token variable (or add it to `~/.claude/.env`), then re-run `/lazy-runtime.preflight`.

---

## `/lazy-runtime.preflight` warns "plugin-dir resolution was best-effort"

**Symptom**: The preflight report includes a note that plugin-dir resolution was best-effort, and a server that should be fine shows up as failing.

**Likely cause**: The preflight ran interactively with no `LAZYCORTEX_PLUGIN_DIRS` environment variable set, and it found neither an in-repo plugin source (read only when `daemon.supervisor.dev_mode` is `true`) nor a plugin installed for this repo or your user to confirm the probe against, so a probe failure may be a false negative.

**Fix**: Treat a failure alongside this warning as unconfirmed. Re-run the same expert under the daemon (which always exports `LAZYCORTEX_PLUGIN_DIRS`), or export `LAZYCORTEX_PLUGIN_DIRS` yourself before running `/lazy-runtime.preflight` interactively, then confirm the result.

---

## `/lazy-runtime.preflight` can't apply a fix: tree is mid-merge or mid-rebase

**Symptom**: `/lazy-runtime.preflight` identifies a broken `mcp_config` entry and proposes a fix, but refuses to apply it, citing that it cannot commit the settings change right now.

**Likely cause**: The repo is mid-merge, mid-rebase, or otherwise has git in a transactional state. The skill will not write and commit a settings change while a git transaction is in progress, to avoid interleaving with it.

**Fix**: Finish or abort the in-progress git transaction (`git merge --continue`/`--abort`, `git rebase --continue`/`--abort`), then re-run `/lazy-runtime.preflight` to apply the fix.

---

## `/lazy-runtime.preflight` reports every expert `ok` but a `fail` line sits above the table

**Symptom**: `/lazy-runtime.preflight` reports every individual expert as `ok`, but a `fail` line appears above the per-expert table and the overall run does not pass.

**Likely cause**: Each expert is individually launchable, but the checkout as a whole is not. The `fail` line names the reason: another daemon on this host already drives one of the same inboxes (so every file would be dispatched twice), plugin auto-update is not locked in the daemon checkout, a routine's command is refused, or a directory is closed to jobs.

**Fix**: For an inbox, remove this host's entry from the tracked `.claude/lazy.settings.json[daemon][run_here]` map in the checkout that must not drive the shared inbox (or empty the map to `{}`). For the other lines, see the matching entry on this page. Then re-run `/lazy-runtime.preflight` to confirm.

---

## An expert job fails with `Operation not permitted` even though `/lazy-runtime.preflight` reports it as launchable

**Symptom**: An expert job fails with `Operation not permitted`, but `/lazy-runtime.preflight` for that expert reports everything fine — no missing MCP server, no unresolvable agent, no bad `mcp_config` path.

**Likely cause**: The sandbox records only its own sources: the checkout, the daemon's write root, the plugin cache, on macOS the host's temporary directory, the paths the local overlay declares, and the external directories the overlay confirms. Confinement is checked against the resolved path. A symlink inside a writable place, or one standing where a source should be, is never followed, because a job could create or redirect it.

**Fix**: Run `/lazy-runtime.preflight`. For a missing entry it offers a `sandbox` fix; accept it, or run `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> sandbox-sync --repo-root "$PWD"`. For a directory closed to jobs, run the command the finding prints. A project path that none of the sources names (a key file, a tool's config directory, a working directory outside the tree) is declared in the local overlay `.claude/lazy.settings.local.json` of the daemon's checkout, under `sandbox.filesystem.allowRead` for a path a job only reads and `allowWrite` for one it writes; the next job picks it up. A tool cache or temporary file needs no grant — the plugin's wrapper must send it into the job's cache directory or `TMPDIR`.

---

## A job ends `blocked` with `sandbox_denied`, and re-dispatching it answers `already-queued`

**Symptom**: An expert job finishes with `outcome: error`, category `sandbox_denied`, and a message starting with `blocked:` that names refused paths and a check or test command. A `job_error` incident with cause `sandbox_denied` is open on the error ledger, and every re-dispatch of the same work answers `already-queued`. `/lazy-core.doctor` reports a FAIL quoting the expert, the job, and the paths; `/lazy-core.daemon-setup` states `checks-denied` for its Step 7 probe.

**Likely cause**: The job ran a plugin's check or test wrapper (`chk-<language>`, `tst-<language>`) and the sandbox refused a write to an absolute path, outside what the sandbox grants. The runtime closes such a job as blocked instead of letting the expert carry on or retrying it. A blocked job waits for you: it is never retired automatically, so it keeps its dedup key and every re-dispatch under that key answers `already-queued`. A refusal is over, and does not block the job, when the same check with the same arguments later ran clean in that job; a refusal a different command met does not block it either. One special case is a command listed in `sandbox.excludedCommands`: it works only as a call of its own, so chaining it with `&&`, `;`, `|` or a newline leaves it confined and refused. The job's prompt names those commands before the first one runs.

**Fix**: Read the refused paths in the message (or in the doctor finding). A tool cache or temporary file needs no grant — report it as a defect of the plugin whose wrapper wrote there. For a project path, declare it in the local overlay `.claude/lazy.settings.local.json` of the daemon's checkout under `sandbox.filesystem.allowRead` (read only) or `allowWrite`. Then release the blocked job with `/lazy-expert.cancel-job`, so its pipeline can dispatch the work again. To find such a gap before the first job does, run `/lazy-core.daemon-setup` or `/lazy-core.doctor`: each probes every installed check and test command inside the daemon sandbox exactly as a job would (this spends model tokens and runs every check and test suite, so it takes minutes). A probe result of `fail` is a failure of the check or the tests themselves, not of the sandbox.

---

## `/lazy-core.audit` or `/lazy-core.setup` says a tracked key "enables nothing"

**Symptom**: `/lazy-core.audit` warns "`<key>` is recorded in the tracked file, where it enables nothing", or `/lazy-core.setup` prints an `ignored:` line. After an upgrade, a daemon may refuse to start, a supervisor unit may have lost its login shell and env files, a worktree job its bootstrap, nothing runs after a push, an expert bound to a provider fails at dispatch, a job runs with the default sandbox, or declared external directories are not linked.

**Likely cause**: A job can write the tracked `.claude/lazy.settings.json`, so these keys count only from the gitignored `.claude/lazy.settings.local.json`: the whole `sandbox` section, `daemon.git.worktree_bootstrap_cmd`, `daemon.git.post_push_hook`, `daemon.git.allowed_hooks`, the whole `daemon.supervisor` block, `daemon.token_env`, the whole `providers` section, the whole `live_session` section, `external_dirs.root` and `external_dirs.confirmed`. The upgrade removes them from the tracked file and copies nothing into the local one.

**Fix**: For each key you want, check in git who wrote it, then set it yourself in the local file of the checkout that needs it; for jobs and the daemon that is the checkout the daemon runs from. The removed values stay in the git history of the tracked file, and the report shows a removed post-push command in full. Providers are registered again with `/lazy-core.providers add`, and `live_session` is answered at `/lazy-core.install`. If the key is still in the tracked file, run `/lazy-core.setup`, which removes it.

---

## `/lazy-core.audit` or `/lazy-runtime.preflight` fails on `allowUnsandboxedCommands`

**Symptom**: `/lazy-core.audit`'s expert-runtime section (Agent D) or `/lazy-runtime.preflight` reports a FAIL finding like "sandbox `allowUnsandboxedCommands` is not recorded `false`, so a command the sandbox blocks is retried unsandboxed" against `.runtime/sandbox.settings.json`.

**Likely cause**: Claude Code defaults `allowUnsandboxedCommands` to `true` when the key is absent from the sandbox file. Under that default, a command the sandbox blocks is silently retried without confinement, subject only to the ordinary permission check — which a bare `Bash` allow entry already passes — so a confined expert spawn could still write or delete outside its granted scope on the retry. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> sandbox-sync` now writes this key `false` whenever it is missing, but a checkout whose sandbox file predates this fix keeps the old absent (defaulting-to-`true`) state until the sync runs again.

**Fix**: Run `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> sandbox-sync --repo-root "$PWD"` — or accept the equivalent fix `/lazy-runtime.preflight` offers — to write `allowUnsandboxedCommands: false` into `.runtime/sandbox.settings.json`. The switch is read only from the local overlay `.claude/lazy.settings.local.json` (`sandbox.allowUnsandboxedCommands`); a value in the tracked file is ignored. If the finding persists because the overlay records `true` on purpose, that is your own decision on record: the audit and preflight checks report it but never flip it back on your behalf — remove the key or set it to `false` in the overlay yourself to clear the finding. The same overlay-only rule holds for `sandbox.enabled`.

---

## `/lazy-expert.dispatch-job` fails: experts directory not initialised

**Symptom**: Running `/lazy-expert.dispatch-job` produces an error like "`.experts/` not initialised — run `/lazy-core.install` first."

**Likely cause**: The expert runtime has not been bootstrapped for this repo. `/lazy-expert.dispatch-job` requires the `.experts/` directory layout to exist before it can write job files.

**Fix**: Run `/lazy-core.install`. When the wizard asks whether to bootstrap runtime/experts, answer yes. The install skill creates `.experts/`, writes `lazy.settings.json[experts]`, and bootstraps the required directory layout. Then re-run `/lazy-expert.dispatch-job`.

---

## `/lazy-expert.dispatch-job` rejects the payload or expert name

**Symptom**: `/lazy-expert.dispatch-job` aborts immediately with "payload missing required field(s): kind, role" (or `request`), or with "`<expert_name>` is not registered in `lazy.settings.json[experts]`".

**Likely cause (missing fields)**: The payload dict is missing one or more of the three standard fields — `kind`, `role`, and `request` — that every expert protocol requires.

**Likely cause (not registered)**: The `expert_name` argument does not match any key in `lazy.settings.json[experts]`. The expert was never added during install, the name contains a typo, or the settings file was manually edited and the entry was lost.

**Fix (missing fields)**: Add the missing fields to your payload. All three must be present: `kind`, `role`, and `request`.

**Fix (not registered)**: Verify the expert name against `lazy.settings.json[experts]`. If the expert is missing, register it via the `/lazy-core.install` expert wizard. Then re-dispatch with the correct `expert_name`.

---

## `/lazy-expert.dispatch-job` routes to the wrong expert silently

**Symptom**: A job dispatched appears to complete without error, but the result is missing or seems to have been processed by the wrong worker. Running `/lazy-expert.list-jobs` shows the job under an unexpected expert key.

**Likely cause**: The `expert_name` argument contains a typo that does not match any key in `lazy.settings.json[experts]`. If the job was queued under a key the settings do not list, no agent can be found for it, so it waits in the queue and opens a `job_error` incident with cause `agent_unavailable` (see the entry on a job that stays queued).

**Fix**: Run `/lazy-expert.list-jobs` to see all active job directories and confirm which expert key the job landed under. Cancel the misrouted job with `/lazy-expert.cancel-job`, then re-dispatch with the correct `expert_name`.

---

## `/lazy-expert.dispatch-job` fails with a `JSONDecodeError` on the protocols or io argument

**Symptom**: `/lazy-expert.dispatch-job` raises a `JSONDecodeError` pointing at the protocols argument or the io argument instead of dispatching the job.

**Likely cause (protocols argument)**: The protocols argument was passed as something other than a JSON array literal — a bare comma-separated string, a single unquoted name, or an empty string instead of `'[]'`.

**Likely cause (io argument)**: The `source`/`context` io argument was passed as something other than a JSON object literal — the skill's argparse-style invocation expects a JSON-serializable string for both arguments, not a bare path or comma list.

**Fix (protocols argument)**: Pass a JSON array literal — `'[]'` for no protocols, or `'["plugin:protocol-name"]'` to attach one — then re-dispatch with the corrected argument.

**Fix (io argument)**: Pass a JSON object literal — `'{}'` for none, or `'{"source": [{"path": "docs/spec.md"}]}'` to name source/context files — then re-dispatch with the corrected argument. Each entry is a `{"path": "..."}` object, never a bare string.

---

## `/lazy-expert.dispatch-job` refuses a `source`, `context`, or `result` entry: "entries must be {"path": "<string>"} objects"

**Symptom**: `/lazy-expert.dispatch-job` returns an error saying that `source` / `context` / `result` entries must be `{"path": "<string>"}` objects, and no job is queued.

**Likely cause**: One of the entries was passed as a bare string (`"docs/spec.md"`) or as an object without a string `path`. Every entry of those lists must be a path object, the same shape path entries have in a job's request and response files.

**Fix**: Write each `source` / `context` entry as `{"path": "<repo-relative path>"}` (an optional `description` may sit beside `path`), and each `result` entry as `{"path": "result/<filename>"}`. If you hold text that no file carries, pass it as `source_inline` / `context_inline` instead, then re-dispatch.

---

## `/lazy-expert.dispatch-job` fails with `FileNotFoundError` or `ModuleNotFoundError`

**Symptom**: `/lazy-expert.dispatch-job` fails with a Python `FileNotFoundError` or `ModuleNotFoundError` instead of returning a job_id.

**Likely cause**: `${CLAUDE_PLUGIN_ROOT}/bin` did not resolve in the current environment, or `expert_runtime.py` is absent from it — the same class of plugin-path resolution failure that affects other core skills in a sandboxed session or a partially downloaded plugin cache.

**Fix**: Verify `lazycortex-core` is installed (`/lazy-core.install`) and that `${CLAUDE_PLUGIN_ROOT}` resolves to the actual plugin install path in your session. If the cache looks intact but the variable still doesn't resolve, restart Claude Code and re-dispatch.

---

## A dispatched job fails `logical`: "declared path … does not exist at claim time"

**Symptom**: A job dispatched via `/lazy-expert.dispatch-job` fails with a `logical` error naming a declared path that "does not exist at claim time".

**Likely cause**: A `source` or `context` file named in the dispatch disappeared in the window between dispatch and the daemon pump actually claiming the job, and no commit removed it — the runtime resolves those paths only when it claims the job, not at dispatch time. A path that a commit did remove is not an error: a removed `source` file cancels the job, and a removed `context` file is left out while the job runs.

**Fix**: Re-dispatch pointing at the path the file lives at now, or — when no file will reliably hold the content by the time the job is claimed — pass the content directly via `source_inline` / `context_inline` instead of a file path. If the job can legitimately run without that file, mark the entry `"optional": true` — a path missing at claim is then left out and the job runs; without the flag a missing path fails the job.

---

## A job fails with "the model refused the prompt as too long"

**Symptom**: A job fails with a `logical` error saying the model refused the prompt as too long. It is not retried.

**Likely cause**: The job's prompt is larger than the model accepts. The same input would make the same prompt, so the job is closed for good.

**Fix**: Dispatch a smaller job with `/lazy-expert.dispatch-job`: name fewer `source`, `context` or `guidelines` files, and drop `embed: true` from large inline texts.

---

## `/lazy-expert.dispatch-job` refuses `parallel`, or prints `warnings`

**Symptom**: Dispatch returns an error naming `parallel`, or queues the job and prints `warnings` beside its `job_id`.

**Likely cause (`parallel`)**: It is not an object, has a key besides `paths` and `keys`, holds a value that is not a non-empty string, or names an absolute path or one outside the repository.

**Likely cause (`warnings`)**: A file named in `guidelines` could not be cut into pieces.

**Fix**: Name files by their path from the repository root and put anything outside it in `keys`. A warning needs no action: the job is queued, and the expert reads that file whole.

---

## A job shows `cancelled` although nobody cancelled it

**Symptom**: `/lazy-expert.list-jobs` reports a job as `cancelled`, `/lazy-expert.collect-job` keeps answering `pending`, and no error or incident was raised.

**Likely cause**: A commit removed a `source` document the job was dispatched over before the job started. The document is gone, so there is nothing left to work on, and the runtime cancels the job quietly.

**Fix**: Nothing is required if the document was removed on purpose. If it was moved or renamed, dispatch again with `/lazy-expert.dispatch-job`, naming the new path.

---

## A job stays `queued` and never starts

**Symptom**: A job sits in the `queued` state while jobs behind it run, and the error ledger holds one `job_error` incident with cause `agent_unavailable` for it.

**Likely cause**: The job's expert has no agent the runtime can resolve, for example because the plugin that ships the agent is not installed yet, a rename is half done, or the expert is not listed in the settings. The job waits without spending an attempt. The `hold.json` file in the job's folder names the job and the reason. A different case is an expert listed without any `agent` value: that entry is broken, and the job fails with `config.json: missing agent`.

**Fix**: Install the plugin that ships the agent (`/plugin install <plugin>@lazycortex`), or register the expert through the `/lazy-core.install` expert wizard. The job then starts on its own with the expert's current settings, and the incident closes. If the job is no longer wanted, release it with `/lazy-expert.cancel-job`.

---

## `/lazy-expert.dispatch-job` refuses a `source_inline`, `context_inline`, or `protocols` value

**Symptom**: `/lazy-expert.dispatch-job` returns an error about an inline value or a protocol entry, and no job is queued.

**Likely cause**: A `source_inline` / `context_inline` value must be either the text itself or an object `{"text": "<text>", "embed": true}`. An object without a string `text`, with an `embed` that is not a boolean, or with any other key is refused, as is any other value type. A `protocols` entry must be a reference string or `{"ref": "<reference>", "embed": true}`.

**Fix**: Pass plain text, or an object carrying exactly `text` (a string) and optionally `embed` (`true` or `false`). With `embed: true` the expert receives the text in its prompt at claim; with plain text it only finds the file in the job's `source/` or `context/` folder under the name you gave it. Then re-dispatch.

---

## `/lazy-expert.collect-job` returns `status: missing` or cancel reports "Job not found"

**Symptom**: `/lazy-expert.collect-job` reports `status: missing`, or `/lazy-expert.cancel-job` reports "Job `<job_id>` not found for expert `<expert_name>`."

**Likely cause**: The job directory does not exist — it was never created (the dispatch failed silently), it was already removed, or the `job_id` / `expert_name` was mistyped.

**Fix**: Verify the `job_id` and `expert_name` match exactly what `/lazy-expert.dispatch-job` returned. Run `/lazy-expert.list-jobs` to see all active jobs and confirm whether the job was dispatched. If the job is absent, re-dispatch with the correct payload and expert name.

---

## `/lazy-expert.collect-job` reports `status: pending` forever for a job you cancelled

**Symptom**: You ran `/lazy-expert.cancel-job` for a job and it confirmed "cancelled — executor stopped", but polling that same job afterward with `/lazy-expert.collect-job` keeps reporting `status: pending` instead of ever settling.

**Likely cause**: Cancelling a job stops its executor and stamps a `CANCELLED` marker on the bundle, but the bundle directory — request, response, transcript, result — is deliberately kept on disk for post-mortem rather than removed, and cancellation never writes the `DONE` marker. `/lazy-expert.collect-job` only distinguishes `missing`, `pending`, `done`, and `failed`; a cancelled bundle with no `DONE` marker reads as `pending` indefinitely.

**Fix**: Use `/lazy-expert.list-jobs` to check the job's real state instead — a cancelled job is reported there with `status: cancelled`. Treat that as the terminal answer for a cancelled job; `/lazy-expert.collect-job` will never resolve it out of `pending`.

---

## `/lazy-expert.collect-job` reports `status: failed` with a malformed response

**Symptom**: `/lazy-expert.collect-job` returns `status: failed` and the error output suggests the expert's `response.json` is unreadable or contains invalid JSON.

**Likely cause**: The expert agent wrote an invalid JSON response, or a crash mid-write left `response.json` in a truncated state. The collect skill reads this file directly and raises `json.JSONDecodeError` if it cannot parse it.

**Fix**: Inspect the file at `.experts/.jobs/<expert>/<job_id>/response.json` directly to see what the expert wrote. If the file is corrupt, the job cannot be recovered — cancel it with `/lazy-expert.cancel-job` and re-dispatch with the same payload.

---

## A job never reaches `done`, and an inbox stops draining

**Symptom**: A job dispatched to an expert never settles — `/lazy-expert.collect-job` keeps reporting `pending`, then eventually `failed`. If the job came from an `inbox`-type routine, new files stop moving out of that routine's input directory entirely; they just pile up.

**Likely cause**: The expert's `response.json` never wrote an `outcome` field. The runtime treats `outcome` as the one field every expert response must carry, and a response missing it is rejected outright rather than accepted. The first rejection keeps the job queued — the bad response is discarded, and the next spawn is told what was wrong with the previous attempt. A second response that still omits `outcome` fails the job for good and opens a `job_error` incident on the repo's error ledger. The usual root cause is a protocol file (`.claude/references/*-protocol.md`) that tells its expert to write some status field of its own — `status`, `state` — in place of `outcome`. Every job dispatched under that protocol hits the same rejection, and because a routine's queue is worked one job at a time, a stuck expert pauses the routine feeding it — for an inbox routine, that shows up as the input directory no longer draining.

**Fix**: Run `/lazy-core.doctor` — its expert-runtime section names the offending protocol file directly, as a `protocol_envelope` finding ("protocol `<name>` overrides the response envelope: `<detail>`"). Edit that protocol file so its response-shape section documents `outcome` (with whichever values your protocol needs) instead of a rival `status`/`state` field. A job that already failed with a `job_error` incident does not retry itself — once the protocol is fixed, re-dispatch it with `/lazy-expert.dispatch-job`.

---

## A dead job's edits are gone from the working tree, or the queue is held by a dirty tree

**Symptom**: Uncommitted changes a job was making disappeared after it died. Or jobs stay `queued`, and `/lazy-expert.list-jobs` shows "The queue is not being served: uncommitted_changes".

**Likely cause (edits gone)**: When a job dies in the middle of an edit on the shared checkout, the runtime saves the changes as a patch in the job's folder and returns the tree to the last commit, so the queue goes on. The whole uncommitted state of that checkout goes into the patch; ignored files stay.

**Likely cause (queue held)**: The working tree is dirty and no halt is recorded, for example from an edit of your own. No ordinary job starts over it.

**Fix (edits gone)**: The patch is in `.experts/.jobs/<expert>/<job_id>/`. Inspect it there before you use any of it; a retried job starts from the last commit. If the tree could not be cleaned, the daemon halts with `uncommitted_changes` naming the reason.

**Fix (queue held)**: Run `/lazy-runtime.recover`, which lists the dirty paths and the waiting jobs and walks you through commit, stash or discard.

---

## `/lazy-expert.list-jobs` rejects the status filter

**Symptom**: Running `/lazy-expert.list-jobs` with a `status` argument fails immediately with "status must be one of: queued, active, cancelled, dead, done, deferred, failed."

**Likely cause**: The value passed to the `status` filter is not one of the seven recognised strings. Common mistakes include `pending` (old vocabulary), `IN_PROGRESS`, `DONE` (uppercase), `ready`, or `CANCELLED` (uppercase — the filter is case-sensitive).

**Fix**: Use one of the seven valid filter values: `queued`, `active`, `cancelled`, `dead`, `done`, `deferred`, or `failed`. A `deferred` job (work postponed, input untouched) answers neither the `done` nor the `failed` filter, so ask for `deferred` explicitly. To see all jobs regardless of status, omit the `status` argument entirely.

---

## `/lazy-routine.register` fails: name format, already registered, or unknown type

**Symptom**: Running `/lazy-routine.register` fails with "routine names must be `<plugin>.<verb>[.<scope>]` format", "routine `<name>` already registered. Use `--force` to overwrite", "unknown type 'X'", "missing required field(s)", "`<inbox_dir>` is not gitignored", or "`.claude/lazy.settings.json` unwritable".

**Likely cause (name format)**: The `name` argument does not split into two or three non-empty dot-separated parts — `<plugin>.<verb>` or `<plugin>.<verb>.<scope>`. The optional third segment is for a routine registered once per scope (for example `lazy-wiki.mirror-sync.<scope-id>`); a name with one, zero, or more than three dot-separated parts, or with any empty part, is rejected.

**Likely cause (already registered)**: A routine with the same name is already present in the routine settings. The skill refuses to silently overwrite. A related refusal says the name is in `.claude/lazy.settings.json` with other settings: your own command goes to the local file, but the shared file already holds that name with something the new routine lacks.

**Likely cause (unknown type)**: The `type` field is not one of `subprocess`, `inbox`, `schedule`, `git`, or `md-scan`.

**Likely cause (missing fields)**: The configuration dict is missing one or more fields required by the routine type's schema.

**Likely cause (inbox not gitignored)**: An `inbox`-type routine's working directory is tracked by git rather than gitignored. The wizard refuses to register a routine whose scratch area would otherwise pollute your commits.

**Likely cause (unwritable)**: `.claude/lazy.settings.json` does not exist (the expert runtime was never bootstrapped) or the file has permissions that prevent writing.

**Fix (name format)**: Rename the routine to follow the `<plugin>.<verb>` convention, for example `notes.backup` for a routine of your own (never start it with `lazy-`) — or add a third `<scope>` segment when registering one instance per scope, for example `lazy-wiki.mirror-sync.spec-catalog`.

**Fix (already registered)**: Re-run with `--force` to overwrite, or run `/lazy-routine.unregister <name>` first. For the "other settings" refusal, unregister the name and register again.

**Fix (unknown type)**: Correct the `type` to one of the five supported values.

**Fix (missing fields)**: Add the missing fields; run `/lazy-routine.register` in wizard mode (without a pre-built `cfg` dict) to be prompted for each required field in order.

**Fix (inbox not gitignored)**: Add the inbox directory to `.gitignore` — the wizard offers to do this for you at the prompt — or point the routine at a directory that already lives outside version control.

**Fix (unwritable)**: Run `/lazy-core.install` to bootstrap the file. If the file exists but is read-only, fix its permissions, then re-run `/lazy-routine.register`.

---

## `/lazy-routine.register` rejects `provider`, `model`, or `run_when`

**Symptom**: Registration fails with "run_when is not allowed for provider", "model must be one of [...]", "unknown condition", a range message under `run_when`, a message naming the provider, or "not allowed here — the pump runs the jobs of every provider".

**Likely cause**: A provider paid per token has no subscription window for `run_when` to use; `model` on a routine takes a tier only; the rule is malformed; the provider is not registered in this checkout or is invalid; or one of the three was set on `lazy-expert.pump`.

**Fix**: Use `fable`, `opus`, `sonnet` or `haiku` as `model`. Drop `run_when` or name a subscription provider; to run always, leave `run_when` out rather than empty. Check the provider with `/lazy-core.providers list`, then `add` or `update`. Set these keys on the routine that queues the jobs or on its expert, never on the pump.

---

## `/lazy-routine.unregister` refuses to remove `lazy-expert.pump` or `lazy-runtime.doctor`

**Symptom**: Running `/lazy-routine.unregister lazy-expert.pump` (or `lazy-runtime.doctor`) fails with a message saying the routine is a built-in and that removing it breaks the runtime.

**Likely cause**: The skill protects two built-in routines from accidental removal: `lazy-expert.pump`, which processes expert jobs, and `lazy-runtime.doctor`, which repairs stuck jobs and halts. Without the pump, expert jobs queue indefinitely; without the doctor, stuck jobs and halts wait for you.

**Fix**: If removal is intentional, pass the `--force` flag: `/lazy-routine.unregister lazy-expert.pump --force`. That routine's work stops until it is re-registered. To restore it later, re-run `/lazy-core.install` — the install skill re-registers the built-in routines.

---

## `/lazy-routine.offer-protocols` offers nothing, or reports `routine_absent`

**Symptom**: Running `/lazy-routine.offer-protocols` completes without offering any protocol even though candidates exist, or fails with "`routine_absent`".

**Likely cause (nothing offered)**: This is a correct silent drop, not a bug — a candidate protocol either judged irrelevant to the `--context` you passed, or already present in the routine's `protocols` list, is dropped without comment on purpose.

**Likely cause (`routine_absent`)**: The `--routine` named does not exist yet in `.claude/lazy.settings.json` — it hasn't been registered (via `/lazy-routine.register`), or a daemon-disabled gate unregistered it since.

**Likely cause (an installed plugin's protocol is missing)**: Protocols from installed plugins come from the highest version recorded for the whole user or for this repo's main checkout; a plugin installed only for another project on this host offers nothing here.

**Fix (nothing offered)**: No action needed if the drop matches your expectation. If a protocol from an installed plugin is missing, install that plugin for this repo or your user account (`/plugin install <plugin>@lazycortex`). If a protocol you expected is missing, pass a `--context` string that names what the routine actually does — the relevance judgment reads the protocol's own `description` against it.

**Fix (`routine_absent`)**: Register the routine first with `/lazy-routine.register`, confirm it is still present (it survives any daemon-gate unregister), then re-run `/lazy-routine.offer-protocols`.

---

## A git-type routine skips a commit you expected it to see

**Symptom**: A `git`-type routine — including one of the daemon's own built-in git-watching routines — never fires on a commit that clearly touches files inside its `watch` mode and `path_filter`. The commit shows up fine in `git log`, but the routine's cursor moves right past it as if it carried no relevant changes at all.

**Likely cause**: The commit's message carries the trailer `Lazy-Watch: skip` at its end. Every `git`-type routine treats such a commit as invisible, regardless of `watch` mode (`new_commits`, `new_files`, `changed_files`, `deleted_files`, `renamed_files`), `path_filter`, or `group` — its items are dropped and the routine's cursor advances past it. This is a deliberate per-commit opt-out, typically used on housekeeping commits (a version bump, a folder-note rewrite, a changelog pass) that would otherwise fire every registered watcher for a change nobody wants acted on.

**Fix**: If the commit should have been watched, the trailer was added by mistake at commit time — there is no way to make a routine retroactively re-see a commit its cursor has already passed; the next commit that touches the same files fires normally. If you want a certain kind of commit to stay invisible to every git-type routine going forward, end its commit message with a trailer line reading exactly `Lazy-Watch: skip` (a blank line, then the trailer, at the very end of the message) — this is a plain git commit-message convention, not a file any skill owns.

---

## The runtime daemon appears stale after install

**Symptom**: `/lazy-core.doctor` reports "runtime daemon appears stale" even after running `/lazy-core.daemon-setup` and installing the supervisor. Re-running the doctor immediately after install still shows the same warning.

**Likely cause 1**: On macOS, the unit file was written but has not been loaded yet. `/lazy-core.daemon-setup` reloads the supervisor whenever it rewrote the unit or the unit is not loaded, so a re-run loads it. A daemon set to start at boot waits for you to run the printed `sudo` command.

**Likely cause 2**: The daemon started successfully but has not yet written a JSONL log line — this takes up to one polling interval (`polling_interval_sec`, default 5 seconds). The liveness check uses log recency as one of its signals.

**Fix for cause 1**: Run `/lazy-core.doctor`. When it reports the daemon as stalled, accept the "Restart via supervisor" fix offer (Fix L1), which needs no password. If it reports that the unit is not loaded, run `/lazy-core.daemon-setup`.

**Fix for cause 2**: Wait one polling cycle (5 seconds by default), then re-run `/lazy-core.doctor` to confirm the daemon is now live.

---

## `/lazy-runtime.recover` reports "Daemon was not halted"

**Symptom**: You run `/lazy-runtime.recover` expecting to clear a halt, and it prints "Daemon was not halted. Every held provider was released; waiting jobs start on the next pump tick."

**Likely cause**: No halt is on record. The skill still runs its resume step, so it is not a pure no-op: it releases every provider held for this project, which was the usual reason jobs were waiting. If the tree is dirty with no halt, the skill says so instead and walks you through the cleanup.

**Fix**: Usually nothing more is needed. If the limit was not really reset, or the provider still refuses, it is held again. To let the project use more of a window, raise its boundary with `/lazy-core.providers limit <provider>`. If jobs still do not start, check the pump's entries in `.logs/lazy-core/runtime/<date>.jsonl`, or re-run `/lazy-core.doctor`.

---

## The runtime daemon halted and cleanup left the tree still dirty

**Symptom**: Running `/lazy-runtime.recover` reports "working tree still dirty; refusing to resume" even after you chose a cleanup mode (commit, stash, or discard).

**Likely cause**: The cleanup operation did not produce a fully clean working tree. This can happen when a submodule has dirty state that `git checkout -- .` or `git stash` does not cover, when a routine left behind untracked files that the chosen mode did not address, or when the cleanup itself raised an error mid-run and left the tree partially cleaned.

**Fix**: Run `git status` manually to see what remains dirty. Resolve any outstanding files by hand — commit them, stash them, or discard them as appropriate — then re-invoke `/lazy-runtime.recover`. The skill re-reads the halt state and re-attempts the resume once the tree is clean.

---

## `/lazy-runtime.recover` requires a commit message or reports unparseable state file

**Symptom**: Running `/lazy-runtime.recover` and choosing "commit" as the cleanup mode fails with "commit mode requires a non-empty message", or the skill fails with a message about `.runtime/state.json` being unparseable or corrupt.

**Likely cause (empty message)**: The commit mode prompt was answered with an empty string or the message field was omitted.

**Likely cause (unparseable state)**: The state file was partially written during a crash or interrupted cleanup, leaving it in a truncated JSON state.

**Fix (empty message)**: Re-invoke `/lazy-runtime.recover`, choose "commit" again, and supply a non-empty commit message when prompted. The default suggestion is `<triggered_by>: recover from halt`.

**Fix (unparseable state)**: The daemon itself treats an unparseable state file as "not halted" and resumes automatically on its next polling iteration. If you want to force the issue, delete `.runtime/state.json` from your terminal (the daemon recreates it on the next iteration), then confirm the daemon is live via `/lazy-core.doctor`.

---

## A remote-sync halt re-fires immediately after `/lazy-runtime.recover`

**Symptom**: You confirmed the repair through `/lazy-runtime.recover` for a `git_pull_diverged`, `git_push_failed`, or `git_remote_unavailable` halt, but the daemon halts again on the very next tick with the same reason. A `git_pull_diverged` halt is raised only when `daemon.git.remote_sync` is `pull`; under `pull_push` the daemon replays its unpublished commits onto origin itself.

**Likely cause**: `/lazy-runtime.recover` on the manual-fix path only clears the halt block — it does not itself run any git commands. If the underlying network issue, divergence, or push rejection was not fully resolved before you confirmed, the daemon's next pre-tick remote sync re-detects the same failure and halts again. A `git_remote_unavailable` halt specifically is no longer raised on a brief network blip — the daemon now retries a remote-touching command through a short backoff ladder (2s, then 5s, then 10s) before giving up, and logs a routine-result note when a retry recovers. Seeing this halt therefore means the remote stayed unreachable for the whole ~17-second window, not just a moment; a transient blip shorter than that now resolves silently mid-tick and never reaches you as a halt at all.

**Fix**: Re-inspect the actual git state from your terminal: run `git fetch origin <branch>` to test reachability, `git log --oneline HEAD origin/<branch>` to check for divergence, or `git push origin <branch>` to observe the push rejection message. Resolve the root cause first, then re-run `/lazy-runtime.recover` and confirm once the situation is genuinely clear.

**Update — `git_remote_unavailable` can clear itself**: Once a `git_remote_unavailable` halt has stood for about an hour, the daemon's hourly health-check tick re-probes the remote directly (`git ls-remote --heads origin`) before doing anything else, and clears the halt on its own the moment the remote answers — no `/lazy-runtime.recover` run required. This self-heal is scoped to `git_remote_unavailable` only; `git_pull_diverged` and `git_push_failed` still need the manual fetch/log/push inspection above followed by an explicit `/lazy-runtime.recover` confirmation, since only a person can judge whether a divergence or rejection is genuinely resolved.

---

## The daemon halts with `rate_limit`

**Symptom**: `/lazy-runtime.recover` shows a halt with reason `rate_limit`.

**Likely cause**: An earlier version of `lazycortex-core` wrote this halt. A spent window, a refusal or an outage now holds only the jobs of one provider and never halts the daemon (see the entry on jobs waiting in the queue).

**Fix**: Nothing is required — the daemon lifts the halt itself at the recorded `resets_at` time. To resume sooner, run `/lazy-runtime.recover`; this also releases every held provider.

---

## `/lazy-runtime.recover` reports a `git_local_failed` halt

**Symptom**: `/lazy-runtime.recover` (or the daemon's own state file) reports a halt with reason `git_local_failed`, but network, VPN, and `git remote -v` all look fine -- there is clearly nothing wrong with reaching the remote.

**Likely cause**: The daemon now tells apart a purely local git failure during its pre- or post-tick sync from a genuine remote-reachability problem, instead of folding every non-network git failure into `git_remote_unavailable` and sending the operator to chase a network issue that was never the cause. A held `.git/index.lock` that outlasted the daemon's own short retry backoff, a bad ref, or a checkout-permission error now surfaces honestly as `git_local_failed`. A transient lock contention -- racing an expert job's own commit, for instance -- is retried in place first and never reaches a halt at all; only a lock still held past that backoff halts.

**Fix**: Often none needed: when the halt's `triggered_by` is a sync step (`_git_pre` / `_git_post`), the hourly doctor tick probes the remote once the halt is an hour old and resumes the daemon by itself if git answers — this covers the common case of a network failure whose stderr the transport classifier didn't recognise. If it persists past that, inspect the checkout directly with `git status`. If `.git/index.lock` is present and you've confirmed no other process actually holds it, remove it by hand. Resolve whatever the local failure was -- a bad ref, a checkout permission problem -- then run `/lazy-runtime.recover` to clear the halt.

---

## `/lazy-runtime.recover` reports a `git_rebase_not_started` halt

**Symptom**: `/lazy-runtime.recover` (or the daemon's state file) reports a halt with reason `git_rebase_not_started`, raised by the sync step before or after a tick.

**Likely cause**: The daemon found commits on origin that the checkout lacks, and git could not replay the local commits onto them for a reason other than a content conflict — an untracked file sits where a file from origin must land, another rebase is already in progress, or git could not create a commit (no identity, a failing signer). The same halt is raised when a real conflict was met but the discard could not be written to the journal. Nothing was discarded: the local commits are still unpublished. The cause is in the halt detail.

**Fix**: Read the detail with `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> error-list --kind daemon_halt`, or from the newest `.logs/lazy-core/runtime/<date>.jsonl` record named `_git_pre` or `_git_post`. Act on the cause it names: move, commit, or delete the file in the way; fix the git identity or signing; or make `.logs/lazy-core/runtime/` writable. For another rebase in progress, first look in `git reflog` for commits made during its pause and put them on a branch, then run `git rebase --abort` and redo that rebase. Confirm that `git rebase origin/<branch>` goes through or stops only on a content conflict (undo a stopped one with `git rebase --abort`). This halt never clears itself, because a reachable remote says nothing about it; run `/lazy-runtime.recover` once the cause is gone.

---

## Unpublished commits disappeared from the branch after a sync

**Symptom**: Commits that had not reached origin, yours or the daemon's, are no longer on the branch. The daemon did not halt, and its journal says `tick discarded: operator-conflict`.

**Likely cause**: Origin had moved on, and replaying the unpublished commits onto it hit a real content conflict. The daemon then drops every unpublished commit, whoever made it, merges included, and goes on from origin. The routines redo their work on a later tick.

**Fix**: Nothing is needed for routine output. To get the commits back, find the record in `.logs/lazy-core/runtime/<date>.jsonl` that carries `discarded_tip`, `discarded_commits`, and `restore_command`, and run the restore command. It creates a branch at the discarded tip, and it works while git still keeps the unreferenced commits.

---

## The daemon's local commits stay unpushed while origin has moved on

**Symptom**: The branch and origin have diverged, `remote_sync` is `pull_push`, no halt for the divergence appears, and nothing is pushed.

**Likely cause**: The sync before a tick holds back its replay while a halt stands, on a manual tick, while a tracked file has an uncommitted change, while a commit from a job that was barred from committing waits for you, or while the job of a killed pump may still be running.

**Fix**: Remove the reason that applies: commit or discard your changes, or clear the standing halt with `/lazy-runtime.recover`. A later daemon iteration replays the commits and pushes them.

---

## `/lazy-runtime.recover` reports a `suspected_loop` halt

**Symptom**: `/lazy-runtime.recover` (or the daemon's state file) reports a halt with reason `suspected_loop`, and resuming the daemon halts it again with the same reason almost immediately.

**Likely cause**: The daemon's loop detector found one identical diff (matched by `git patch-id --stable`) committed `daemon.loop_detect_threshold` times (default 5) by the same registered-bot author within the last `daemon.loop_detect_window` commits (default threshold × 4) — a sign that a routine or expert is re-committing the same change over and over instead of making progress. The offending patch-id, the bot's email, and the repeated commit subjects are recorded in the halt's incident.

**Fix**: Read the incident with `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> error-list --kind daemon_halt`, or the newest `.logs/lazy-core/runtime/<date>.jsonl` record named `_loop_detect`. Match the bot email against `experts.<name>.git_author.email` and `routines.<name>.git_author.email` in `.claude/lazy.settings.json` to identify the producer, then inspect its recent commits (`git log --oneline --author=<email>`). What to do next is a judgment call: fix the bug in whatever produces the repeated diff, unregister the routine with `/lazy-routine.unregister <name>`, or accept the pattern and raise `daemon.loop_detect_threshold` / narrow `daemon.loop_detect_window` so it stops tripping. Resuming alone does not hold — the detector re-tallies the same commit window on the very next iteration, so unless the repeated commits actually leave that window, the daemon halts again with the same reason within seconds. Confirm your fix actually changed the pattern before running `/lazy-runtime.recover` again.

---

## `/lazy-runtime.recover` reports a `config_violation` halt

**Symptom**: `/lazy-runtime.recover` reports a halt with reason `config_violation`, naming a routine whose `command` is driven by another plugin's CLI.

**Likely cause**: A routine tick exited with output the daemon recognised as a settings-invariant violation — the routine's `command` (a subprocess driven by the plugin that owns it) printed `config_violation` or `compute_inputs_failed` instead of completing normally. The daemon escalates this straight to a halt rather than retrying, because config a CLI rejects once will be rejected identically on every future tick.

**Fix**: Read the rejection text from the routine's own `routine:<triggered_by>` incident, or the halt detail, via `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> error-list` — the newest `.logs/lazy-core/runtime/<date>.jsonl` record named after the routine carries the raw tick output too. Fix whatever the text names: since the CLI belongs to the plugin the routine drives, the setting at fault usually lives in that plugin's own settings section rather than the routine entry itself — re-registering the routine with `/lazy-routine.register --force` only helps when the message points at the routine entry directly. Reproduce the routine's `command` by hand to confirm the fix before resuming with `/lazy-runtime.recover`.

---

## The daemon's post-push hook doesn't seem to fire, or fires but nothing happens

**Symptom**: You configured `daemon.git.post_push_hook`, but the automation it is meant to trigger (a deploy, a notification, anything downstream of a push) never appears to run — with no error surfaced anywhere in the daemon's normal output, and the daemon itself keeps ticking normally.

**Likely cause**: The command counts only from `.claude/lazy.settings.local.json` of the daemon's checkout; one in the tracked file enables nothing. The hook is also deliberately isolated from the daemon's own health. A non-zero exit, a timeout past `post_push_timeout_sec` (30 seconds by default), or a spawn failure is recorded as a `_post_push_hook` entry in the daemon's journal at `.logs/lazy-core/runtime/<date>.jsonl` — it never halts the daemon, retries the push, or fails the tick, so nothing about the daemon's visible behaviour signals a hook failure. It is also possible the hook simply never fired: it only runs immediately after a push that actually advances `origin/<base_branch>` — an in-sync tick, the already-published fallthrough, and a discarded rebase-conflict retry all skip it on purpose.

**Fix**: Confirm the command is in the local file of the daemon's checkout. Then check today's journal file at `.logs/lazy-core/runtime/<date>.jsonl` for a `_post_push_hook` record — its error message names the exit code, "timeout", or the underlying spawn failure. Reproduce the command by hand with `sh -c "<your command>"`, exporting the same five environment variables the daemon sets — `LAZY_PUSH_REPO`, `LAZY_PUSH_BRANCH`, `LAZY_PUSH_REMOTE`, `LAZY_PUSH_OLD_SHA`, `LAZY_PUSH_NEW_SHA` — to see the actual failure. Fix the command, or raise `post_push_timeout_sec` in the `daemon.git` block of `lazy.settings.json` if it legitimately needs more than 30 seconds. If no `_post_push_hook` record appears for a tick where you expected one, confirm a push actually advanced `origin/<base_branch>` on that tick (`git log origin/<base_branch>`) before assuming the hook itself is broken.

---

## The daemon stops pulling and pushing: a commit tracks a file "only the operator of this machine may write"

**Symptom**: A critical incident says a commit tracks a file only the operator of this machine may write. Routines keep running, but the daemon takes nothing from the remote and publishes nothing. No halt is recorded.

**Likely cause**: Some commit puts `.claude/lazy.settings.local.json`, `.claude/settings.local.json` or the sandbox file under git. These files grant rights on your machine, so the daemon refuses any commit that tracks one.

**Fix**: In your own terminal, run `git rm --cached <path>` for the named path, commit and push. A bad commit of the daemon's own checkout that was never published stays refused even with a removal on top, until you rewrite it or publish it yourself.

---

## `/lazy-runtime.tick` refuses saying the daemon is running

**Symptom**: Running `/lazy-runtime.tick` (with or without `--drain`, or a named routine) refuses immediately, telling you the daemon is running.

**Likely cause**: The checkout's supervisor unit already holds a live daemon. A concurrent manual tick would race that daemon over the working tree, the git index, and the job queue, so the skill refuses outright rather than risk the collision.

**Fix**: Either let the running daemon do the work, or take its unit down first. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> daemon-unit status --repo-root <repo-root>` names the domain and the unit; then run `launchctl bootout <domain>/<label>` on macOS (with `sudo` for a daemon started at boot) or `systemctl --user stop <unit>` on Linux, and re-run `/lazy-runtime.tick`. Alternatively, run the tick from a checkout that has no daemon supervisor installed.

---

## `/lazy-runtime.tick <name>` refuses with "unknown routine"

**Symptom**: Running `/lazy-runtime.tick <routine-name>` fails, and the refusal lists the routines that are actually registered.

**Likely cause**: The name passed does not match any key in `lazy.settings.json[routines]` — a typo, or a routine that was never registered (or was already unregistered).

**Fix**: Check the refusal's listed names against what you intended to run. Pick one of those, or register the routine first via `/lazy-routine.register`, then re-run `/lazy-runtime.tick <name>`.

---

## `/lazy-runtime.tick` summary reports `halted: true`

**Symptom**: The JSON summary `/lazy-runtime.tick` prints ends with `halted: true`, and no further routines ran that pass.

**Likely cause**: A routine halted the runtime mid-tick — a dirty working tree, a remote-sync failure, or a forbidden commit. A held provider never halts the runtime. This is the same halt state the daemon itself would raise; `/lazy-runtime.tick` surfaces it rather than pushing through. A summary that says `stopped: rate_limited` without a halt means every waiting job runs on a held provider (`/lazy-core.providers list` shows which).

**Fix**: Run `/lazy-runtime.recover` to see the halt reason explained and clear it. Until it clears, subsequent ticks run cleanly but skip every routine that isn't marked `ignore_halt`.

---

## A new daemon's headless calls all exit 75 immediately

**Symptom**: You followed `/lazy-core.daemon-authoring` to wire a new standalone daemon through `~/.local/bin/lazy-claude`, but every headless call exits 75 right away and no tokens are spent.

**Likely cause**: Exit 75 is not an error — it means a window of the Claude subscription is closed or at least 97 percent spent, and the wrapper refused the call before burning any tokens. This boundary is fixed for the wrapper. The last reading sits under `${XDG_CACHE_HOME:-$HOME/.cache}/lazycortex/rate-limit/readings/`. The daemon is healthy; retrying in a loop or alerting on 75 defeats the point of the guard.

**Fix**: Wait for the window to reset — the daemon's own next scheduled tick picks the work back up. To see until when the reading counts, inspect the records in that folder. For the lazycortex runtime's own expert queue, if you have already reset the subscription limit and do not want to wait, run `/lazy-runtime.recover`: it releases the held providers of this project.

---

## A new daemon exits 69 under launchd but works fine in a shell

**Symptom**: A standalone daemon wired via `/lazy-core.daemon-authoring` runs correctly when you invoke its script by hand in a terminal, but exits 69 when launchd or systemd runs it.

**Likely cause**: Exit 69 means the wrapper found no real `claude` executable on `PATH` — and launchd/cron hand a process their own minimal `PATH`, not your shell's. If the plist's `EnvironmentVariables` `PATH` key (or the systemd unit's `Environment=PATH=…` line) doesn't include the directory `claude` actually lives in, the wrapper can't find it even though it's called by absolute path.

**Fix**: Add the directory containing the real `claude` binary to the plist's `EnvironmentVariables` `PATH` key (or the systemd unit's `Environment=PATH=…` line), then reload the supervisor unit.

---

## `/lazy-core.daemon-authoring` can't find `~/.local/bin/lazy-claude`

**Symptom**: Following `/lazy-core.daemon-authoring` to wire a new daemon, the wrapper path `~/.local/bin/lazy-claude` the skill tells you to call doesn't exist on this host.

**Likely cause**: `/lazy-core.install` has not run on this host since the `lazy-claude` wrapper shipped — it's the install skill that places the wrapper, not `/lazy-core.daemon-authoring` itself.

**Fix**: Run `/lazy-core.install` once against any repo on this host (the wrapper is host-level, not per-repo), then re-check `~/.local/bin/lazy-claude` and continue with `/lazy-core.daemon-authoring`.

---

## `/lazy-memory.write` or `/lazy-memory.reflect` rejects the expert as not marked persona

**Symptom**: Running `/lazy-memory.write` or `/lazy-memory.reflect` aborts with "`<expert>` is not marked persona; run `/lazy-memory.mark-persona <expert>` first."

**Likely cause**: The expert's entry in `lazy.settings.json[experts]` does not carry `lazycortex-core:lazy-memory.persona-aspect` in its `aspects[]`. Both skills refuse to proceed unless the expert has opted into the memory subsystem.

**Fix**: Run `/lazy-memory.mark-persona <expert>`. The skill appends the persona aspect to that one expert's entry and is idempotent — re-running on an already-marked expert returns `already-marked` with no change. Then retry the original skill.

---

## `/lazy-memory.write` rejects the note: frontmatter invalid or consolidate path out of scope

**Symptom**: Running `/lazy-memory.write` fails with "frontmatter-invalid: missing required field: summary" (or `title`, `tags`, `type`), "frontmatter-invalid: tag must be prefixed `memory/`", or "consolidate-out-of-scope: `<path>`" or "consolidate-not-a-file: `<path>`".

**Likely cause (frontmatter)**: The note body is missing one or more required frontmatter fields, or at least one `tags` entry does not carry the `memory/` prefix.

**Likely cause (consolidate)**: The path passed via `--consolidate` does not live under `.logs/` or `.memory/`. The skill only allows consolidation of paths in those two directories. A `consolidate-not-a-file` refusal means the path names a folder.

**Fix (frontmatter)**: Add the missing field or correct the tag prefix. Every tag must read `memory/<topic>`. The `type` field must be one of `persona | rule | example | warning | fact`. Once the frontmatter is valid, re-run `/lazy-memory.write` with the corrected note body.

**Fix (consolidate)**: Remove the out-of-scope path from the `--consolidate` list and retry. Files outside `.logs/` or `.memory/` must be removed manually. For a folder, pass each file in it as its own `--consolidate`.

---

## `/lazy-memory.write` refuses a note: `note-too-long`, `memory-full`, `note-not-english`, or `slug-missing`

**Symptom**: `/lazy-memory.write` returns one of these four refusals and no file changes.

**Likely cause (`note-too-long`)**: The whole note file, frontmatter included, is over 1024 bytes. A note is one rule or fact with its reason in one sentence, not the retelling of a job.

**Likely cause (`memory-full`)**: The write would take the expert past 17 notes. The message lists the notes the expert has now.

**Likely cause (`note-not-english`)**: The title, summary, or text holds letters of a non-Latin script outside backticks.

**Likely cause (`slug-missing`)**: The title yields no usable file name, or the `--slug` value is not words joined by dashes.

**Fix (`note-too-long`)**: Shorten the note to the rule and its reason, then write again.

**Fix (`memory-full`)**: In the same call, remove a note that matters less with `--drop <slug>`, or merge two notes into the new one and drop both. Replacing an existing note with `--slug <its slug>` and removing notes are always allowed.

**Fix (`note-not-english`)**: Write the note in English, and put any foreign word you must quote in backticks.

**Fix (`slug-missing`)**: Pass `--slug <words-joined-by-dashes>` naming what the note is about.

---

## `/lazy-memory.write` refuses a `--drop`: `drop-missing` or `drop-conflict`

**Symptom**: A call with `--drop` fails with "`drop-missing: <slug>`" or "`drop-conflict: <slug>`", and nothing is removed or written.

**Likely cause (`drop-missing`)**: The expert has no note under that slug.

**Likely cause (`drop-conflict`)**: The same call both writes a note and removes it.

**Fix (`drop-missing`)**: Take the slug from the expert's tag index under `.memory/<expert>/.tags/`.

**Fix (`drop-conflict`)**: To replace a note, pass only `--slug <its slug>` and leave it out of `--drop`.

---

## An expert's memory notes disappeared, or the weekly cleanup reports `memory-not-committed`

**Symptom**: The folder `.memory/<expert>/` is gone or holds fewer notes than before. Or the `lazy-memory.cleanup` routine fails and lists `memory-not-committed` for an expert.

**Likely cause (folder gone)**: The weekly cleanup removes the memory of a registered expert that is not marked persona, in one commit. Folders under names that no expert is registered by are only reported, never removed.

**Likely cause (fewer notes)**: A cleaning job dropped notes that were outdated, already covered by the expert's instructions, or duplicated.

**Likely cause (`memory-not-committed`)**: The cleanup wanted to remove that expert's memory, but the folder holds files git has no committed copy of. It leaves the folder whole rather than lose them.

**Fix (notes wanted back)**: The removed notes are in git history; `git log --diff-filter=D -- .memory/<expert>/` shows the commit that removed them. Run `/lazy-memory.mark-persona <expert>` if the expert should keep a memory, restore the files from the commit before the removal, and commit them.

**Fix (`memory-not-committed`)**: Commit or delete the files the message lists, or mark the expert persona if it should keep them.

---

## `/lazy-memory.write` fails with "commit-failed"

**Symptom**: `/lazy-memory.write` reaches the commit step but fails with "commit-failed: git add -N returned …" or "commit-failed: git commit returned …".

**Likely cause**: A pre-commit hook rejected the change, or git was busy with another Claude Code session's lock (`lazy-core.git-guard`) and the write couldn't commit. The note and its tag files stay changed in the worktree, unstaged — nothing of the write is left in the index.

**Fix**: Resolve the underlying cause — wait for the other session to finish, or check the `.git/lazy-git.lock` timestamp to gauge how long it has been held. Then re-run `/lazy-memory.write` — the write is idempotent when the note body is unchanged, so it will complete cleanly on retry. Alternatively commit those paths yourself with an explicit pathspec (`git commit -m "..." -- <path> <path>`).

---

## `/lazy-memory.index` fails: ".memory/" not present

**Symptom**: Running `/lazy-memory.index` aborts immediately with "`.memory/` not present".

**Likely cause**: The memory subsystem has not been bootstrapped for this repo. The `.memory/` directory is created by `/lazy-core.install` when you accept the expert runtime wizard — if install was skipped or never run, the directory does not exist.

**Fix**: Run `/lazy-core.install`. When the wizard asks whether to bootstrap runtime/experts, answer yes — the install skill creates `.memory/` and bootstraps the directory layout. Then re-run `/lazy-memory.index`.

---

## `/lazy-memory.index` fails with an import error

**Symptom**: `/lazy-memory.index` fails with a Python import error instead of completing its recovery pass.

**Likely cause**: `${CLAUDE_PLUGIN_ROOT}/bin/memory_runtime.py` is missing from the resolved plugin path — a partially downloaded or stale `lazycortex-core` cache.

**Fix**: Reinstall `lazycortex-core` via `/plugin update lazycortex-core@lazycortex`, then re-run `/lazy-memory.index`.

---

## `/lazy-memory.reflect` reports no source files found

**Symptom**: `/lazy-memory.reflect` completes but reports `source_count: 0` and the expert returns `outcome=empty`.

**Likely cause**: The expert has no recent run logs under `.logs/claude/<expert>/` and no existing memory notes under `.memory/<expert>/`. The reflect job has nothing to consolidate.

**Fix**: Dispatch a few normal jobs to the expert first (via `/lazy-expert.dispatch-job`) so it accumulates run logs. Once at least one run log exists, `/lazy-memory.reflect` will find something to consolidate. The default window is the last 30 days — if logs exist but are older, pass `--days <N>` with a larger value.

---

## `/lazy-memory.mark-persona` rejects the expert name

**Symptom**: Running `/lazy-memory.mark-persona <expert>` fails with "`<expert>` is not registered in `lazy.settings.json[experts]`."

**Likely cause**: The name passed to the skill is either a typo or the expert was never registered.

**Fix**: Verify the expert name against `lazy.settings.json[experts]`. If the expert does not yet exist, register it via `/lazy-core.install` — the wizard prompts for a name, agent reference, and optional protocols/aspects. Then re-run `/lazy-memory.mark-persona`.

---

## `/lazy-log.clean` aborts or Step 1 fails

**Symptom**: Running `/lazy-log.clean` aborts immediately with ".logs/claude/ absent", or exits at Step 1 with "failed: `<reason>`".

**Likely cause (absent)**: The run-log directory does not exist yet — no skill has produced a run log in this repo.

**Likely cause (Step 1 failed)**: The canonical-name resolver script (`bin/resolve_canonical.py` in the core plugin) errored — typically because `CLAUDE_PLUGIN_ROOT` is unset, Python is missing, or the script produced malformed JSON.

**Fix (absent)**: Nothing needs tidying yet, so no action is required. Only a skill that opts in to run logging writes into `.logs/claude/`; the directory appears the first time one of them runs in this repo (for example `/lazy-diagram.draw`). A read-only check such as `/lazy-core.audit` writes no log and will not create it. Once a logging skill has run, re-run `/lazy-log.clean`.

**Fix (Step 1)**: Check the reason string in the error. Ensure `lazycortex-core` is properly installed by re-running `/lazy-core.install`. If the error mentions Python, verify that `python3` resolves to 3.12 or higher in the current shell environment.

---

## `/lazy-core.setup` or `/lazy-core.migrate` reports a step `failed` or `blocked`

**Symptom**: The migration part of a `/lazy-core.setup` run (or a direct `/lazy-core.migrate`) lists a step as `failed: dirty: <paths>`, `failed: commit-refused: <message>`, `failed: snapshot-missing: <file>`, `failed: outside-writes: <paths>`, `failed: plugin-root: <stderr>`, `failed: step <k>: <stderr>`, `failed: not-done: <condition>`, a stamp line `failed: dirty: .state/lazy-core.migrated.<plugin>.json` or `failed: commit-refused: <message>`, or a failed step followed by the same plugin's later steps as `blocked`.

**Likely cause (`dirty`)**: Uncommitted work sits on paths the step rewrites, so it did not start. Under `/lazy-core.setup` these are paths that were already uncommitted before the setup run, since the install chain's own writes are committed first.

**Likely cause (`commit-refused` or `snapshot-missing` on the install chain)**: The files the install chain changed could not be committed before the steps ran, so steps writing them end `failed: dirty`.

**Likely cause (`commit-refused` on a step)**: The git guard or a hook refused the step's commit, typically because the index holds staged content. The skill rolled the step's changes back and blocked the plugin's later steps.

**Likely cause (`failed` / `blocked`)**: A command in the step failed (`step <k>`, numbered within the step) or its completion check did not hold (`not-done`). A `not-done` line also appears when the checking command itself crashed and gave no answer; its error text follows. The step's own changes were rolled back.

**Likely cause (`plugin-root`)**: The step belongs to a plugin whose install location could not be resolved, so nothing was written. The plugin is missing or only partly installed on this machine.

**Likely cause (stamp `dirty` or `commit-refused`)**: Once every step of a plugin has been applied, the run records the migrated version in `.state/lazy-core.migrated.<plugin>.json` and commits it. Uncommitted edits on that file, or a refused commit, leave the plugin unstamped.

**Likely cause (`outside-writes`)**: The step changed files it did not declare. The skill rolled back every path the step changed and left your earlier uncommitted work alone.

**Fix**: Commit or discard the changes on the paths the message names (or clear what the refusal names), then re-run `/lazy-core.setup`, which offers the step again. The plugin stays unstamped until every step ends `applied` or `not-applicable`. For `outside-writes`, report the step to the plugin's maintainer; the plugin stays unstamped until a fixed step applies. For `plugin-root`, run `/plugin update <plugin>@lazycortex` to restore the plugin, then re-run `/lazy-core.setup`. For a stamp `dirty` or `commit-refused`, commit or discard the changes the message names and re-run `/lazy-core.setup`; the plugin is stamped on that run. When the migration part ends `failed: repo-root: <stderr>`, the run is not inside a git repository: start it from the project checkout.

---

## `/lazy-core.migrate` reports a step `not-applicable`, or an `invalid` row

**Symptom**: `/lazy-core.migrate` lists a step as `not-applicable`, or lists an `invalid` row, or its planning phase ends `failed: <reason>`.

**Likely cause (`not-applicable`)**: A command of the step exited with the "nothing to do here" code — something the step needs is absent in this repository, such as a feature that is not configured. Anything the step changed was rolled back and the plugin's later steps still ran.

**Likely cause (`invalid`)**: A step file, a stamp file, or a step condition could not be read or judged. This includes a check that crashed (an uncaught exception, a module that does not import, a killed process): it is reported as broken and kept for the next run, never read as "nothing to migrate".

**Likely cause (planning failed)**: The planning step refused, usually because `.claude/lazy.settings.json` is not valid JSON.

**Fix (`not-applicable`)**: Nothing to fix. A step whose territory is absent from the project, such as a spec catalog or a terms dictionary that is not configured, is left out of the plan and does not appear in the report at all. The step does not keep the plugin from being stamped, and once the plugin is stamped the step is not offered again, even if the missing piece is configured later.

**Fix (`invalid`)**: Update the plugin. A broken stamp file under `.state/` can be deleted, and the next run re-judges every step.

**Fix (planning failed)**: Fix the settings file's JSON and re-run `/lazy-core.migrate`.

---

## Migrated from `lazycortex-log` (since core 3.0.0)

`lazycortex-log` was retired and its artifacts absorbed into `lazycortex-core`. If you see commit-hook errors like:

```
Hook error: python3 "${CLAUDE_PLUGIN_ROOT}/lazycortex-log/hooks/lazy-log.commit-recorder.py": No such file
```

…recover with:

1. `/lazy-core.setup` — its install step strips the orphan registrations from the four standard settings files.
2. **Restart any open sessions** — Claude Code holds hook registrations in memory; existing sessions keep failing until restarted.

New sessions start cleanly. Core no longer ships a commit-recorder hook at all: the commit journal it wrote was dropped, and the history agents read the run logs under `.logs/claude/` and git instead. A repository that ran the hook keeps a leftover `.logs/commits.jsonl` and its lock file that nothing reads any more; `/lazy-core.migrate` removes both.

---

## Diagnostic flowchart

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  symptomGroup{"Which symptom group are you in?"}

  installOrSetup["install-or-setup: jump to the install-or-setup section"]
  agentModels["agent-models: jump to the agent-models section"]
  mcpOrSecurity["mcp-or-security: jump to the mcp-or-security section"]
  gitCoordination["git-coordination: jump to the git-coordination section"]
  expertRuntime["expert-runtime: jump to the expert-runtime section"]
  routines["routines: jump to the routines section"]
  daemonOrRuntime["daemon-or-runtime: jump to the daemon-or-runtime section"]
  memory["memory: jump to the memory section"]
  logClean["log-clean: jump to the log-clean section"]
  migration["migration: jump to the migration section"]

  symptomGroup -->|install or setup| installOrSetup
  symptomGroup -->|model tiers or flags| agentModels
  symptomGroup -->|mcp or security gates| mcpOrSecurity
  symptomGroup -->|staging lock or pathspec| gitCoordination
  symptomGroup -->|expert jobs or dispatch| expertRuntime
  symptomGroup -->|routine registration| routines
  symptomGroup -->|daemon or runtime halt| daemonOrRuntime
  symptomGroup -->|memory notes or index| memory
  symptomGroup -->|log directory| logClean
  symptomGroup -->|retired lazycortex-log| migration

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class symptomGroup guard
  class installOrSetup success
  class agentModels success
  class mcpOrSecurity success
  class gitCoordination success
  class expertRuntime success
  class routines success
  class daemonOrRuntime success
  class memory success
  class logClean success
  class migration success
```
