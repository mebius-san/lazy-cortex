---
name: lazy-core.daemon-setup
description: "Use when the operator wants a background daemon to drive this project, wants to move the daemon to another machine or checkout, wants it to start at boot instead of at login on macOS, or wants its Prometheus metrics endpoint — or when the daemon never starts because no supervisor unit was installed. `/lazy-core.install` never touches the daemon; this skill is the one that does."
allowed-tools: Read, Write, AskUserQuestion, Bash(mkdir -p *), Bash(git rev-parse*), Bash(ls *), Bash(grep *), Bash(fdesetup status), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Agent
dirty-tree-waiver: "writes the daemon gates and metrics design into the tracked lazy.settings.json — the operator commits them, as with /lazy-core.install"
---
# Daemon setup

Decide whether a background daemon drives this project and from which checkout, then install or remove its supervisor unit and provision the metrics endpoint the daemon serves. Everything else the runtime needs — routines, `.experts/`, the expert registry, the spawn sandbox — is set up by `/lazy-core.install` and runs by hand through `/lazy-runtime.tick` without any of this. Run `/lazy-core.install` in the repo first.

## Execution discipline (MANDATORY — read before any action)

This skill has 8 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Resolve the repo`
   - `Step 2 — Daemon enabled gate`
   - `Step 3 — Run-here gate`
   - `Step 4 — Inbox ownership guard`
   - `Step 5 — Supervisor install or teardown`
   - `Step 6 — Provision metrics`
   - `Step 7 — Checks inside the daemon sandbox`
   - `Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". No-ops count only if they emit an explicit outcome (`asserted`, `unchanged`, `skipped-per-user-choice`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Decisions are remembered, never re-asked

Every answer this skill collects lands in the tracked `<repo-root>/.claude/lazy.settings.json` and is read first on the next run; a question returns only while nothing is on record. The gates travel with the project to every clone:

- `daemon.enabled` — does a background daemon supervise this project at all. `/lazy-core.install` seeds it `false`; this skill is the one place that offers to flip it.
- `daemon.run_here` — which machine drives the project and from which checkout on it, as a hostname-to-path map (`{"nexus": "~/lazy-runtime/Money"}`). Never a boolean, never a bare host list: the hostname says which machine, the path says which of that machine's checkouts. A machine or checkout the map does not name gets no supervisor, and the daemon refuses to start there. `{}` names nothing at all.
- `daemon.metrics.enabled` — whether the daemon serves its `/metrics` endpoint.

One answer belongs to this checkout on this machine and lands in the gitignored `<repo-root>/.claude/lazy.settings.local.json`:

- `daemon.supervisor.start_at_boot` — macOS only: `true` starts the daemon at boot, before anyone logs in; absent or any other value starts it at login. An installed daemon never changes the way it starts by itself.

Everything derivable is derived, not asked: supervisor kind (from platform), the per-checkout unit id, the interpreter the unit runs.

One key is the operator's alone and this skill neither asks nor writes it: `daemon.supervisor.dev_mode`. The operator sets it to `true` to run the daemon from the checkout's plugin sources; absent, or any other value, the daemon runs from the installed plugins.

The whole `daemon.supervisor` block, `daemon.token_env`, `daemon.git.worktree_bootstrap_cmd`, `daemon.git.post_push_hook`, `daemon.git.allowed_hooks`, the `providers` section, the whole `sandbox` section, the whole `live_session` section, `external_dirs.root` and `external_dirs.confirmed` count only from the local overlay of the daemon's checkout: the daemon runs outside the sandbox and a job can write the tracked settings, so a tracked value of these keys is ignored. Every read of them below is a `settings-get` call with `--scope local`.

## Step 1 — Resolve the repo

`Bash(git rev-parse --show-toplevel)` in cwd. Failure → print `Not inside a git repository — run /lazy-core.install from inside the project first.`, state **not-in-git-repo**, mark Steps 2–7 `skipped-not-in-git-repo`, go to Report.

Hold the path as `<repo-root>`. Then confirm `/lazy-core.install` has run here:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get daemon --cwd <repo-root>)
```

Output `null` → the runtime layer was never installed; print `No daemon section in .claude/lazy.settings.json — run /lazy-core.install first.`, state **core-not-installed**, mark Steps 2–7 `skipped-core-not-installed`, go to Report. Otherwise state **resolved**.

## Step 2 — Daemon enabled gate

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get daemon --key enabled --cwd <repo-root>)
```

- Output `true` → state **enabled** and continue with Step 3. Do NOT ask.
- Output `false` → ask once:

```
Context (print before asking):
- Where: /lazy-core.daemon-setup · Step 2 — Daemon enabled gate; target <repo-root>/.claude/lazy.settings.json (`daemon.enabled`)
- Found: `daemon.enabled` is `false` — the project is ticked by hand through `/lazy-runtime.tick`, no supervisor runs it
- Why asking: whether a background daemon supervises this project is project policy nobody can derive
- Answers: `Yes — enable the daemon` — writes `daemon.enabled = true` into the tracked file now, the next steps pick the driving checkout and install the supervisor; `No — keep ticking by hand` — nothing written, the skill stops here; the flag is the record, so a later run asks again only while it stays `false`
AskUserQuestion:
  header: "Daemon"
  question: "Enable a background daemon for <repo-root>? (today its routines run only when ticked by hand)"
  options:
    - "Yes — enable the daemon" — "Writes `daemon.enabled = true`; continues to choose the driving checkout and install the supervisor."
    - "No — keep ticking by hand" — "Writes nothing; routines keep running through `/lazy-runtime.tick`."
```

  - `Yes` → `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set daemon --key enabled --value true --cwd <repo-root>)`; state **enabled-now** and continue with Step 3.
  - `No` → state **daemon-disabled**, mark Steps 3–7 `skipped-daemon-disabled`, go to Report.

## Step 3 — Run-here gate

Read the map first; ask only when nothing usable is on record.

**The checkout the map names must be a git-only clone outside Dropbox**, such as `~/lazy-runtime/<repo>`. Dropbox syncs bytes outside git and can bring CRLF files and half-written files from other machines, so the daemon refuses to start in any checkout whose resolved path has a component equal to `Dropbox`, starting with `Dropbox` (`Dropbox (Personal)`, `~/Library/CloudStorage/Dropbox…`), or ending in ` Dropbox` (`Acme Dropbox`): it prints a one-line refusal, records a `daemon_error` incident with cause `dropbox_denied`, and exits non-zero — whatever `run_here` says.

The key is compared against `hostname -s` lowercased; the value against the checkout the process runs in, with `~` expanded and both sides resolved, so a symlinked path still matches.

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" daemon-run-here --cwd <repo-root> check)
```

- Output `run-here` → this machine and this checkout are the pair on record. State **run-here**. Do NOT ask.
- Output `not-this-host` → the map is on record and this machine is not in it. State **not-this-host**. Do NOT ask.
- Output `not-this-checkout` → this machine drives a different checkout of the project. State **not-this-checkout** and print the path the map names. Do NOT ask — re-pointing the map is a deliberate edit.
- Output `invalid-shape` → `run_here` is a boolean or a bare host list. Print the offending value and ask the question below — the answer replaces it; the daemon refuses to start until it is replaced.
- Output `unset` → ask once:

```
Context (print before asking):
- Where: /lazy-core.daemon-setup · Step 3 — Run-here gate; target <repo-root>/.claude/lazy.settings.json (`daemon.run_here`)
- Found: `daemon.enabled` is `true`; `daemon.run_here` is `unset` (or `invalid-shape` — offending value: <value>) — no hostname-to-checkout map names a driver
- Why asking: which machine and which checkout drive the daemon is known only to the operator; a wrong guess starts a second daemon on the same project
- Answers: `Yes — this checkout drives it` — maps <hostname> to <repo-root> in the tracked file now and installs a supervisor (launchd on macOS, systemd on Linux); `No — no checkout yet` — records an empty map, nothing starts the daemon until a checkout is named; persisted in the tracked file, never re-asked — change it by editing the map and re-running `/lazy-core.daemon-setup`
AskUserQuestion:
  header: "Run here?"
  question: "Drive the daemon for <repo-root> from THIS checkout on <hostname>? (this names the one checkout that drives it; the daemon refuses to start anywhere else, including a second checkout on this machine)"
  options:
    - "Yes — this checkout drives it" — "Maps this host to this checkout in the tracked `lazy.settings.json` and installs the supervisor."
    - "No — no checkout yet" — "Records an empty map; no supervisor starts anywhere until a checkout is named."
```

  Persist the answer, keeping entries for other machines untouched — `--on` for `Yes`, `--off` for `No` (drops this host from the map, which also replaces an `invalid-shape` value with a map):

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" daemon-run-here --cwd <repo-root> set --on)
```

  - `Yes` → state **run-here**.
  - `No` → state **run-here-declined**.

## Step 4 — Inbox ownership guard

Reached only on **run-here**; any other Step 3 outcome states **not-run-here** here. Two daemons over one physical inbox import every document twice, and the duplicate is not automatically reversible, so the guard runs before any supervisor exists:

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" inbox-check --cwd <repo-root>)
```

The verb prints a JSON list of collisions (each with a `detail`) and exits 1 when it is non-empty.

- Empty list → state **inbox-ok**.
- Any row → a refusal, not a warning. State **inbox-conflict**, print each row's `detail` verbatim, and tell the operator that the two projects' `daemon.run_here` maps must not both name a checkout on this host (the other checkout is named in the finding). Mark Steps 5–7 `skipped-inbox-conflict` and go to Report. Which checkout drives a shared inbox is the operator's decision — never resolve it here.

## Step 5 — Supervisor install or teardown

Pick the branch from Step 3's outcome:

- **run-here** (and Step 4 **inbox-ok**) → 5a, 5b, 5c, then 5e when 5c exited 0.
- **not-this-host** / **not-this-checkout** → 5d (teardown).
- **run-here-declined** → state **supervisor-skipped**.

### 5a. Leave dev-mode to the operator (no questions)

`daemon.supervisor.dev_mode` is the operator's key: `true` runs the daemon from the checkout's plugin sources, absent or any other value runs it from the installed plugins. Never derive it, never ask about it, never write it — whatever the checkout contains. Read it only to report it:

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get daemon --key supervisor/dev_mode --scope local --cwd <repo-root>)
```

Output `true` → state **dev-mode-on**; anything else → state **dev-mode-off**. The unit verb in 5c reads the same key itself.

### 5b. Choose the start at login or at boot (macOS)

Any platform other than macOS → state **start-by-systemd** and continue with 5c. On macOS read the choice first:

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get daemon --key supervisor/start_at_boot --scope local --cwd <repo-root>)
```

The two ways differ in this:

| | At login | At boot |
|---|---|---|
| Unit file | `~/Library/LaunchAgents/com.lazycortex.runtime.<REPO_ID>.plist` | `/Library/LaunchDaemons/com.lazycortex.runtime.<REPO_ID>.plist` |
| launchd domain | `gui/<uid>` | `system`, running as the operator through `UserName` |
| Runs after a reboot | once the operator logs in | at once |
| Install, change, removal | by this skill | by a command the operator runs with their password |
| Restart, plugin update | no password | no password |

Before anyone logs in, a daemon started at boot has none of what a login opens:

- the login keychain is locked, so the Claude token must come from `daemon.supervisor.env_files` or `login_shell`, and a git key must need neither the keychain nor `ssh-agent`;
- apps of the login session, such as Dropbox, do not run, so files they sync may be out of date;
- with FileVault on, nothing starts until someone unlocks the disk;
- macOS may refuse such a service the folders it protects (Desktop, Documents, Downloads, cloud folders) even where it let the daemon started at login in.

- Output `true` → state **start-at-boot**. Do NOT ask.
- Output `false` → state **start-at-login**. Do NOT ask.
- Output `null` → run `Bash(fdesetup status)` and `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" daemon-unit status --repo-root <repo-root>)`, then ask once:

```
Context (print before asking):
- Where: /lazy-core.daemon-setup · Step 5b — Choose the start at login or at boot; target <repo-root>/.claude/lazy.settings.local.json (`daemon.supervisor.start_at_boot`)
- Found: no choice on record; the daemon is <state> in domain <domain>, <installed | not installed>; <fdesetup output>
- Why asking: whether this machine must work without anyone logging in is known only to the operator, and the start at boot needs their password
- Answers: `At login` — writes `false`; the unit goes to ~/Library/LaunchAgents, no password, the daemon stands still after a reboot until someone logs in; `At boot` — writes `true`; the next step prints one command with `sudo` for the operator to run, and until then the daemon stays as it is; persisted for this checkout, never re-asked — change the key and re-run to switch
AskUserQuestion:
  header: "Start"
  question: "When should the daemon of <repo-root> start on <hostname>: once you log in, or at boot without a login?"
  options:
    - "At login" — "No password. After a reboot the daemon waits until you log in."
    - "At boot" — "Runs without a login. You run one `sudo` command; the login keychain and login apps are not available to it before a login."
```

  Persist the answer, `true` for `At boot` and `false` for `At login`:

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set daemon --key supervisor/start_at_boot --value <true|false> --scope local --cwd <repo-root>)
```

  State **start-at-boot** or **start-at-login**.

### 5c. Sync the supervisor unit (CLI)

The unit is rendered, compared and loaded by the core verb, never by hand:

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" daemon-unit sync --repo-root <repo-root>)
```

The verb derives everything itself, read-only: the supervisor kind from the platform (launchd on macOS, systemd on Linux), the per-checkout `<REPO_ID>`, the interpreter the unit exports as `LAZYCORTEX_PYTHON` (the operator's `LAZYCORTEX_PYTHON` pin from `.claude/settings.local.json` while it resolves, else the version-neutral `python3` when it is the running interpreter outside a virtualenv, else the running interpreter), the `login_shell` / `env_files` / `dev_mode` options from the `daemon.supervisor` block of the local overlay (a tracked block is ignored), where only the literal `true` turns `login_shell` or `dev_mode` on. It renders the shipped template with the shim flags, removes this checkout's legacy basename-only unit, writes the unit only when its bytes differ, and reloads the supervisor only when it wrote the unit or the unit is not loaded — a running daemon whose unit did not change is never restarted. It never writes a tracked file.

It prints one JSON line — `state`, `unit`, `repo_id`, `login_shell`, `env_files`, `dev_mode`, `legacy_removed`, `reloaded`, `start_at_boot`, `operator_command`, `daemon_loaded`:

- Exit 0 with `state` **launchd-awaiting-operator** → the unit started at boot has to be installed, refreshed or removed, and only the operator can do that. Nothing was changed. `daemon_loaded` true: the daemon goes on meanwhile; false: no daemon of this checkout runs until the command is run, so say that first. Print `operator_command` verbatim in a code block and tell the operator to run it in a terminal of their own, where `sudo` can ask for the password, and then to re-run `/lazy-core.daemon-setup`. Never run it yourself, never ask for the password, never split or reword the command: it stops the old daemon before the new one starts, runs only tools of the system as root and the plugin's own code as the daemon's user, and can be run again when it broke off. It stops by itself with everything as it was when an expert job is running. When `start_at_boot` is true, `login_shell` is false and `env_files` is empty, add that the daemon will have no Claude token before a login.
- Exit 0 otherwise → `state` is **launchd-installed** / **launchd-refreshed** / **launchd-unchanged** or **systemd-installed** / **systemd-refreshed** / **systemd-unchanged**. State it, appending **-dev-mode** (the operator set `daemon.supervisor.dev_mode` to `true`) / **-login-shell** / **-env-files** / **-at-boot** for each option that is on, **-reloaded** when `reloaded` is true, and **legacy-unit-migrated** when `legacy_removed` is true.
- Exit 0 with `state` **launchd-deferred** or **systemd-deferred** → a change of the unit is due but an expert job is running, and a reload would cut it off. The unit and the running daemon stay as they are, `.runtime/daemon-reload.pending` records the request, and the daemon runs this same sync itself once the job ends. State it and go on; nothing has to be re-run.
- Exit 1 with `state` **refused** → the gates the verb re-checks (`daemon.enabled`, `daemon.run_here` naming this host and this checkout, a supported platform) do not hold; print `reason` and state **supervisor-refused**.
- Exit 1 with `state` **failed** → a write or a supervisor command failed; print `reason` verbatim and state **supervisor-failed**. The running daemon, if any, was not restarted on a unit that did not land. On launchd a failed load is tried again and then by the legacy load before the verb gives up; a daemon left unloaded is also an open `daemon-unit:<repo_id>` incident in the error ledger, closed by the next sync that loads it.

### 5d. Teardown when the map does not name this checkout

A unit for a checkout that must not run here is a leak or a stale install, and leaving it loaded keeps a duplicate daemon alive. Remove this checkout's unit on this host only:

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" daemon-unit remove --repo-root <repo-root>)
```

The verb derives the unit from this checkout's path, so a unit of another checkout is never touched. It prints one JSON line:

- `state` **removed** → state **stray-unit-removed**.
- `state` **absent** → state **no-stray-unit**.
- `state` **awaiting-operator** → a unit started at boot is there. Print `operator_command` as 5c describes and state **stray-unit-awaiting-operator**; that daemon runs until the operator runs the command.
- Exit 1 → print `reason` verbatim and state **stray-unit-failed**.

### 5e. Turn off plugin auto-update in the daemon checkout (CLI)

Reached only when 5c exited 0. Every job is a Claude Code session, and a session updates plugins on its own at start; the daemon checkout gets a new plugin version only through rollout. The core verb writes the lock into the gitignored `.claude/settings.local.json` of this checkout, no question asked:

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" autoupdate-lock --repo-root <repo-root>)
```

It prints one JSON line `{status, path, changed, unfixable}`:

- Exit 0, `status` **locked** → state **autoupdate-locked**, listing `changed`.
- Exit 0, `status` **unchanged** → state **autoupdate-already-locked**.
- Exit 0, `status` **not-daemon-checkout** → state **autoupdate-skipped-not-run-here**.
- `unfixable` non-empty → append **-force-in-tracked** and print it: the tracked `.claude/settings.json` sets `env.FORCE_AUTOUPDATE_PLUGINS`, which turns updates back on and which the operator removes there.
- Exit 1 → print `error` verbatim and state **autoupdate-failed**: the local file is not a JSON object and was left as it was.

The file is gitignored, so there is nothing to commit. Step 5's outcome joins the 5b, 5c and 5e words.

## Step 6 — Provision metrics

Reached only when Step 5c exited 0; otherwise state **skipped-not-run-here**. The endpoint is an HTTP server the daemon serves in-process, so a checkout with no daemon running here has nothing to scrape.

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get daemon --key metrics/enabled --cwd <repo-root>)
```

- Output `true` → on record; do NOT ask, run the three sub-steps below (idempotent: a recorded port is reused, the scrape file is regenerated).
- Output `false` → on record; state **metrics-declined**.
- Output `null` → ask once:

```
Context (print before asking):
- Where: /lazy-core.daemon-setup · Step 6 — Provision metrics; target <repo-root>/.claude/lazy.settings.json (`daemon.metrics`)
- Found: Step 5 installed the supervisor for this checkout; `daemon.metrics.enabled` is `unset` in the tracked file
- Why asking: whether this checkout's daemon is scraped is project policy — nothing on disk says a Prometheus-compatible scraper exists
- Answers: `Yes — enable metrics` — persists `metrics.enabled = true`, `repo_label` (default: folder basename) and `bind` in the tracked file, allocates a free loopback port into the gitignored local overlay, regenerates the host scrape-targets file, all now; `No — this checkout stays unscraped` — persists `metrics.enabled = false` in the tracked file; either answer is on record and never re-asked (edit the key to change it)
AskUserQuestion:
  header: "Metrics?"
  question: "Enable the Prometheus /metrics endpoint for the daemon of <repo-root> on <hostname>?"
  options:
    - "Yes — enable metrics" — "Exposes routine ticks, errors, tokens, queue depth on a loopback HTTP port; the port is picked automatically and recorded per-machine."
    - "No — this checkout stays unscraped" — "Recorded as `metrics.enabled = false`; never re-asked."
```

  - `No` → `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set daemon --key metrics/enabled --value false --cwd <repo-root>)`; state **metrics-declined**.
  - `Yes` → run the three sub-steps:

1. **Allocate the port** (sequential from 9464; the repo's recorded port is reused unless a second registered daemon records the same one):

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" metrics-alloc-port --repo-root <repo-root>)
```

2. **Persist the split** — design intent into the tracked file, the per-host port into the gitignored overlay, since a port free on one machine may be taken on another. One key per call; a key that keeps an existing value is read first and written only when the read prints `null`:

   - `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get daemon --key metrics/port --cwd <repo-root>)` — must print `null`; anything else is a tracked port leaked from an older install, carried into the outcome as `tracked-port-leaked=<port>` for the operator to remove from the tracked file in that repo's own commit.
   - `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set daemon --key metrics/enabled --value true --cwd <repo-root>)`
   - `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get daemon --key metrics/repo_label --cwd <repo-root>)`, and only when it prints `null`: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set daemon --key metrics/repo_label --value '"<repo_label>"' --cwd <repo-root>)` — default: the folder basename verbatim.
   - `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get daemon --key metrics/bind --cwd <repo-root>)`, and only when it prints `null`: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set daemon --key metrics/bind --value '"127.0.0.1"' --cwd <repo-root>)`
   - `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set daemon --key metrics/port --value <allocated port> --scope local --cwd <repo-root>)`

3. **Regenerate the host scrape-targets file**, so an external Prometheus with a `file_sd_configs` pointer picks the daemon up:

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" metrics-scrape-file)
```

State `metrics-enabled port=<port> label=<label> scrape-targets=<count>`, with ` tracked-port-leaked=<port>` appended when sub-step 2 found one.

## Step 7 — Checks inside the daemon sandbox

Reached only when Step 5c exited 0; otherwise state **skipped-not-run-here**. A job runs every check inside the sandbox of this checkout, and a missing permission surfaces as a failed job; this step finds it before the first job does, by running every installed check and test command exactly as a job would:

```bash
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" sandbox-probe --repo-root <repo-root>)
```

The verb starts one `claude -p` session confined exactly as an expert job (the sandbox file of this checkout, a job's settings, a job's environment), runs `bash ./cli/chk-<language> all` and `bash ./cli/tst-<language>` for every wrapper installed under `cli/`, and prints `{repo, sandbox, spawn_error, timed_out, commands}`, one `{command, status, denied_paths, output_tail}` per command. It spends model tokens and runs every check and test suite, so it takes minutes. Read the answer:

- `sandbox` false → state **no-sandbox**; tell the operator `/lazy-core.install` writes the sandbox file, or, when the file exists, that `sandbox.enabled: false` in `.claude/lazy.settings.local.json` switches the confinement off.
- `commands` empty → state **no-checks** (no language plugin installed its wrappers here).
- `spawn_error` set → print it verbatim; state **probe-failed**.
- Otherwise one line per command, `<status> <command>`, and:
  - `denied` → print each path of `denied_paths`. A tool cache or a temporary file needs no grant: the plugin's wrapper must send it into the job's cache directory or `TMPDIR`, so report it as a defect of that plugin. A project path (a key file, a tool config directory, a working directory outside the tree) goes into the local overlay `.claude/lazy.settings.local.json` of this checkout, under `sandbox.filesystem.allowRead` for a path a job only reads and `allowWrite` for one it writes; the next job picks it up. Never write the grant yourself.
  - `fail` → print `output_tail`; this is a failure of the check or the tests themselves, not a sandbox problem — say so.
  - `not-run` → the session never ran the command; print it so the operator reruns the step.
  - `timed_out` true → append that the session overran its wall time.
  State **checks-pass** when every command is `pass`, else **checks-denied** when any is `denied`, else **checks-failed**.

## Report

One line per task in the canonical list, with its outcome word. A missing line is a bug. When any step wrote the tracked `<repo-root>/.claude/lazy.settings.json`, end with one line telling the operator to commit it — it carries the gates to every clone.

## Failure modes

- **`/lazy-core.daemon-setup` stops with "run /lazy-core.install first"** — the repo has no `daemon` section in `.claude/lazy.settings.json` → run `/lazy-core.install`, then re-run.
- **Step 5 states `supervisor-failed` with "cannot render the unit"** — `templates/runtime/com.lazycortex.runtime.plist` or `lazy-core-runtime.service` is missing from the plugin cache, or `.claude/settings.local.json` is not valid JSON → run `/plugin update lazycortex-core@lazycortex` or fix the file, then re-run.
- **Step 5 states `supervisor-failed` with a `launchctl bootstrap` / `systemctl` reason** — the unit was written but the supervisor refused it → `launchctl print gui/$UID/com.lazycortex.runtime.<REPO_ID>` (`system/…` for a start at boot) or `systemctl --user status lazy-core-runtime-<REPO_ID>.service` names the error; correct it and re-run.
- **Step 5 states `launchd-awaiting-operator` on every run** — the printed command was not run, or stopped at a step → run it again in a terminal: it completes whatever is left. When it stops with "an expert job is running", wait for the job and run it again.
- **The daemon does not run after a reboot until someone logs in** — it is started at login → set `daemon.supervisor.start_at_boot` to `true` in `.claude/lazy.settings.local.json` and re-run.
- **A daemon started at boot runs, but its jobs fail with "Not logged in" or `Operation not permitted`** — before a login the keychain is locked, and macOS may refuse the service its protected folders → give the token through `daemon.supervisor.env_files` or `login_shell`, keep the checkout and its external directories out of protected folders, or go back to the start at login by setting the key to `false` and re-running.
- **Step 5 states `autoupdate-failed`** — `.claude/settings.local.json` of the checkout is not valid JSON or not a JSON object → fix the file by hand, then re-run.
- **Step 5 states `supervisor-failed` with "cannot write unit"** — `~/Library/LaunchAgents/` (macOS) or `~/.config/systemd/user/` (Linux) is not writable → fix the permission and re-run; the running daemon was left as it was.
- **Daemon never starts for this checkout** — `daemon.run_here` names a different machine or checkout → point this host's entry at this checkout (`{"<this host>": "<this path>"}`) in the tracked `lazy.settings.json` and re-run.
- **The daemon exits at once with `refuses to start: … inside a Dropbox folder`** — the checkout `run_here` names sits under a Dropbox folder → clone the project with git outside Dropbox (for example `~/lazy-runtime/<repo>`), point this host's entry at the clone, and re-run from the clone.
- **A second machine or checkout started its own daemon for the same project** — the map is a boolean or a bare host list left by an older install → replace it with a hostname-to-path map naming the one driving checkout, and re-run on the others; each removes its stray unit.
- **Step 4 reports `inbox-conflict` and no supervisor is installed** — another checkout on this host drives an inbox that resolves to the same physical directory → point that project's `daemon.run_here` at a checkout on another machine, or empty it to `{}`, then re-run.
- **Step 7 states `checks-denied`** — a check or test command wrote outside what the daemon's sandbox grants → a project path goes into `sandbox.filesystem.allowRead` / `allowWrite` of this checkout's `.claude/lazy.settings.local.json`; a tool cache or temporary file is the wrapper's defect, reported to its plugin, never granted. Re-run `/lazy-core.daemon-setup` to probe again.
- **Both checkouts' daemons are halted with `inbox_collision`** — the halt is symmetric and permanent by design and only a dirty-tree halt auto-clears → take one checkout out of its project's `daemon.run_here`, then run `/lazy-runtime.recover` in the survivor.
