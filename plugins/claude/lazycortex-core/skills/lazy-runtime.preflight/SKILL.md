---
name: lazy-runtime.preflight
description: "Run before wiring a new expert or MCP server into a live routine, and when a routine's expert spawns keep timing out, die instantly, or never produce a response. Emulates each expert launch with a trivial prompt and proposes a fix, applied only after the operator confirms."
allowed-tools: Read, Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(mkdir -p *), Bash(git rev-parse *), Bash(git commit *), Bash(date -u *), Write, Edit, AskUserQuestion, Agent
---
# Runtime Preflight

Every routine of type inbox / schedule / git / md-scan that carries an `expert` key dispatches that expert as a headless `claude -p` spawn. A malformed spawn config (unresolvable agent, missing aspect / protocol, a bad `mcp_config` path, or an MCP server that hangs / needs auth at init) fails silently at runtime — the job eats the routine's wall timeout and dies. This skill validates each such expert **before** it runs live: it enumerates the target experts, runs static config checks, then emulates the real launch (same command line as the pump, via `expert_pump.build_expert_argv`) with a trivial prompt that does no real work. On a failing expert it proposes a concrete fix and applies it only after the operator confirms.

The heavy lifting is in `${CLAUDE_PLUGIN_ROOT}/bin/expert_preflight.py`, which emits a JSON verdict document. This skill parses that JSON, renders a per-expert table, walks the operator through each proposed fix one question at a time, and logs the run. The bin never mutates settings; every write in this skill is gated on an explicit operator `yes`.

## Execution discipline (MANDATORY — read before any action)

This skill has 4 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Run preflight`
   - `Step 2 — Render verdict table`
   - `Step 3 — Confirm + apply fixes`
   - `Step 4 — Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". No-ops count only if they emit an explicit outcome (`asserted`, `unchanged`, `skipped-per-user-choice`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 1 — Run preflight

Run the bin from the repo root, passing through an optional single-expert argument. When the operator invoked `/lazy-runtime.preflight <name>`, forward `--expert <name>`; otherwise run over every target expert:

```
Bash(LAZY_REPO_ROOT="$PWD" "${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/expert_preflight.py" [--expert <name>])
```

Parse the JSON on stdout. Its shape:

- `experts[]` — one entry per validated expert: `name`, `routine` (the routine whose `provider` and `model` the launch takes, `null` for the expert's own), `static[]` (`{level, message}`), `dynamic` (or `null` when the probe was skipped), `verdict` (`ok` / `fail`), `fixes[]`.
- `repo[]` — checkout-level findings (`{level, message}`) that apply to every expert here: an inbox another daemon on this host already drives (`fail`), a sandbox allowlist that does not record a location its rebuild grants (`fail` for write, `warn` for read), a declared `sandbox` settings section with no sandbox file to carry it (`fail`), a declared sandbox key the file records differently (`warn`), a daemon checkout whose `.claude/settings.local.json` does not turn plugin auto-update off (`fail`), a routine whose command the daemon refuses (`fail`), a `permissions.additionalDirectories` entry under a macOS TCC-gated location (`~/Downloads`, `~/Desktop`, `~/Documents`, iCloud, `/Volumes`) in the tracked `.claude/settings.json` (`fail` — a headless spawn blocks at startup on a consent prompt nobody can answer) or in `.claude/settings.local.json` (`warn` — the pump strips it before each spawn), and either of those two files not parsing as JSON (`fail`). The same gated-entry check runs per expert against `~/.claude/settings.json` when its `setting_sources` includes `user` (`fail` in `static[]`).
- `summary` — one-line count.

The dynamic block, when present, carries `exit`, `duration_s`, `timed_out`, `spawn_error` (a message naming the binary when the `claude` spawn could not start at all — most often because it is not on PATH — or, for an expert bound to a `provider`, the reason the pump would refuse that job before spawning: the provider entry does not validate its token variable resolves nowhere, or its account cannot be used; for any expert, a `stop_at_percent` of its provider, an accounts file or a ledger that cannot be used; else `null`), `agent_resolved`, `servers[]` (`{name, status, detail}` where status ∈ `connected` / `timed-out` / `auth-required` / `spawn-failed` / `pending-approval` / `unknown`), `best_effort_plugin_dirs`, `missing_plugins` (the plugins the expert needs — its agent's plugin, `lazycortex-core` and its `plugins` list — that the probe session did not load; a non-empty list fails the expert; `null` when the session's plugin list could not be read), `user_instructions_leaked` (`true` when the probe session loaded the operator's user-scope `CLAUDE.md` or Claude Code's per-project `MEMORY.md` although the expert has no `user` in `setting_sources` — this fails the expert; `false` when both were left out; `null` when the expert opts into `user` or the session record could not be read), and `project_instructions_leaked` (`true` when the checkout carries `.claude/EXPERTS.md` and the probe session still loaded its `CLAUDE.md`, `.claude/CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md` or `.claude/AGENTS.md` — this fails the expert; `false` when none loaded; `null` when the checkout has no `.claude/EXPERTS.md` or the record could not be read). One other shape exists: `{"skipped": "rate_limit"}` — the account's subscription window is closed or spent to this project's threshold, so the probe (a real `claude` spawn) was deliberately not run; the expert's verdict is unaffected by it. Render it as "probe skipped — rate limit", never as a failure.

The full dynamic probe spawns `claude` per row (up to ~90s each) and may need MCP auth. An expert bound to a `provider` is probed against that provider's endpoint, on the model its job would get and with the provider's token, exactly as the pump would spawn it; a probe of a provider with an account counts in that account's spend. An expert whose own provider is held — a window spent to this project's `stop_at_percent` or closed, a refusal, an outage — is not probed: its `dynamic` is `{"skipped": "rate_limit"}`, while the experts of every other provider are. `experts[]` holds one row for the expert's own `provider` and `model`, with `routine: null`, and one more for each different pair its routines set, with `routine` naming the first of them; each row is probed on its own provider. When the operator wants a fast structural sweep with no spawn, run with `--no-probe` instead — static checks only.

Outcome: `preflight-run` or `no-targets` (empty `experts[]`).

## Step 2 — Render verdict table

Render `repo[]` first, above the table — it is not per-expert, and a `fail` there means every expert below is launchable into a harmful state. One line per finding, prefixed with its `level`:

- `fail` on inbox ownership — another checkout on this host drives the same physical inbox, so every file would be dispatched twice. This is not one of the fixes Step 3 applies: which checkout drives a shared inbox is the operator's decision. Print the finding and state that one of the two projects must stop naming a checkout on this host in its `daemon.run_here`, then re-run.
- `fail` on sandbox `allowWrite` — the file does not record a location its sources grant: the checkout, the daemon write root `${XDG_CACHE_HOME:-~/.cache}/lazy-runtime/<checkout name>/`, on macOS the host's per-user temporary directory, a path the local-overlay setting `sandbox.filesystem.allowWrite` declares, or an external directory `external_dirs.confirmed` names there. A confined spawn is checked against the resolved path, so every write there fails with `Operation not permitted`. The finding carries the repair: `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" sandbox-sync --repo-root <repo>`. Offer it as a Step 3 fix; it rebuilds both allowlists from their sources and drops every recorded entry no source names. The expert pump runs the same rebuild before every job.
- `fail` on sandbox `allowUnsandboxedCommands` not recorded `false` — Claude Code's default lets a command the sandbox blocked be retried unsandboxed, subject only to the permission check a bare `Bash` allow passes, so a confined spawn could still write outside its scope on the second try. The switch counts only from the local-overlay setting `sandbox.allowUnsandboxedCommands`, never from the tracked settings or the file itself; the same `sandbox-sync` call records it closed when the overlay sets none, and a `true` there is the operator's decision — the finding stays until the operator removes it.
- `warn` on sandbox `allowRead` — same cause on the read side; same repair.
- `fail` on sandbox settings declared with no file — the local overlay's `sandbox` declaration (the network allowlist above all) reaches a spawn only through the sandbox file, and none exists, so every spawn runs without it. Same repair: `sandbox-sync` creates the file with the declaration laid over it.
- `fail` on a directory closed to jobs — the tracked `external_dirs.paths` lists it and the local overlay does not confirm it, or a symlink stands where a granted directory should be. A job can write both, so neither opens anything, and every job that works there fails. This is not a Step 3 fix: print the finding with its path, target and command; the operator runs the command in the checkout the daemon runs from.
- `info` on a link that opens nothing to jobs — a symlink in the checkout leads outside what jobs may write, such as a project's `.venv`. Print it; nothing is wrong unless a job has to write there.
- `warn` on a declared sandbox key recorded differently — the expert pump re-derives the file from the declaration before the next spawn, so this is drift between an edit and the next job; the same `sandbox-sync` records it now.
- `fail` on a refused routine command — the finding starts with `routine <name> does not run`: the shared settings name a command no installed plugin declared, so the daemon leaves the routine out. This is not a Step 3 fix: print the finding and `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.routine-commands.md` § 6, which says what to do for each reason.
- `fail` on plugin auto-update in the daemon checkout — the checkout `daemon.run_here` names for this host does not turn Claude Code's plugin auto-update off in `.claude/settings.local.json` (`env.DISABLE_AUTOUPDATER` `"1"`, no `env.FORCE_AUTOUPDATE_PLUGINS`, `autoUpdate: false` on every declared marketplace), so a job session can update the plugins under the running daemon. The finding names the missing keys and carries the repair: `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" autoupdate-lock --repo-root <repo>`. Offer it as a Step 3 fix. The expert pump writes the same lock before every job. A finding naming `env.FORCE_AUTOUPDATE_PLUGINS` in the tracked `.claude/settings.json` has no repair here: print it and state that the operator removes the key from the tracked file.

When `repo[]` is empty, print nothing for it.

If `experts[]` is empty: print "No expert-shape routines carry an expert to validate." plus any `repo[]` findings, and skip to Step 4 with outcome `no-targets`.

Otherwise render one markdown table row per expert:

| expert | verdict | static issues | server statuses | active hooks |
|---|---|---|---|---|

- **expert** — the `name`, followed by ` (routine <routine>)` when the row's `routine` is set.
- **verdict** — `ok` or `fail`.
- **static issues** — the `message` of each `static[]` finding, or `—` when none. Prefix each with its `level` (`fail` / `warn`).
- **server statuses** — `<name>: <status>` per `dynamic.servers[]`, or `—` when the expert declares no MCP servers or the probe was skipped. When `dynamic.spawn_error` is set, print that message in this cell instead — the servers were never probed, and the operator fixes what it names (the binary on PATH, the provider entry, token or account, or the boundary) before anything else.

Below the table, note any expert whose `dynamic.best_effort_plugin_dirs` is true: "plugin-dir resolution was best-effort for <expert> — a probe-only failure there may be a false negative; re-run under the daemon or with `LAZYCORTEX_PLUGIN_DIRS` set to confirm."

Outcome: `table-shown`, `table-shown-repo-blocked` (any `fail` in `repo[]`), or `no-targets`.

## Step 3 — Confirm + apply fixes

Offer the repo-level `sandbox` fix first when `repo[]` carries one, then the repo-level plugin auto-update fix, then, for each expert with `verdict == "fail"`, walk its `fixes[]` in order. **One `AskUserQuestion` per fix — never batch.** With no sandbox or auto-update finding and no failing expert, mark this step `skipped` with outcome `all-ok`.

Branch on each fix's `kind`:

### `drop-mcp-server` — offending server times out / fails to spawn

```
Context (print before asking):
- Where: /lazy-runtime.preflight · Step 3 — Confirm + apply fixes; target `experts.<expert>.mcp_config` → <config file path(s)>
- Found: probe of expert `<expert>` reported MCP server `<name>`: <status> — <detail>
- Why asking: removing a server is a capability change only the operator can weigh against the expert's job
- Answers: `drop` — `<name>` removed from every mcp_config file the expert references, committed in this run, never re-asked; `keep` — no change, the expert stays failing and preflight re-reports it on every run
AskUserQuestion: header "Drop MCP server", question "Drop MCP server `<name>` from expert `<expert>`'s mcp_config in <repo-root>?", options with descriptions.
```

- **drop** — remove server `<name>` from every `mcp_config` file the expert references. The expert spawns hermetically for that server.
- **keep** — leave the config as-is. The expert stays failing until the server is fixed by hand.

On **drop**: locate the offending server. The `target` is `<expert>.mcp_config:<name>`. Get `experts.<expert>.mcp_config` with `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get experts --key <expert>/mcp_config)` (a path string or list). For each referenced config file run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" mcp-config-drop <config-file> <name>)` — the server lives in the MCP-config file the expert points at, not in `lazy.settings.json`. The `mcp-config-drop` verb prints `{"status": "dropped"|"absent", "path"}`; exit 1 (`status: error`) means the file is missing or does not parse and was left alone. Outcome `dropped` when at least one file reports `dropped`. On **keep**: outcome `kept-per-user-choice`.

### `mcp-login` / `pending-approval` — server needs interactive auth

These cannot be auto-fixed (the daemon spawns headless with no TTY). Print the exact instruction, then ask only whether to continue to the next fix:

> Expert `<expert>`'s MCP server `<name>` requires authentication. Run this by hand in a terminal, then re-run `/lazy-runtime.preflight`:
>
>     claude mcp login <name>
>
> (For a headless host: `claude mcp login --no-browser <name>`.)

```
Context (print before asking):
- Where: /lazy-runtime.preflight · Step 3 — Confirm + apply fixes; target expert `<expert>`, MCP server `<name>`
- Found: server `<name>` reported `<auth-required | pending-approval>` — the daemon spawns headless, so no login can happen from this run
- Why asking: nothing on disk changes; the operator decides whether to walk the remaining fixes now or stop and log in first
- Answers: `continue` — next fix; this server stays flagged until the login is done and preflight re-run; `stop` — fix walk ends here, remaining fixes wait for the next run
AskUserQuestion: header "Login required", question "MCP server `<name>` of expert `<expert>` needs `claude mcp login <name>` by hand — continue to the next fix?", options with descriptions.
```

Do not mutate settings for this kind. Outcome `login-instructed`.

### `fix-path` — bad `mcp_config` path

```
Context (print before asking):
- Where: /lazy-runtime.preflight · Step 3 — Confirm + apply fixes; target `experts.<expert>.mcp_config` in .claude/lazy.settings.json
- Found: entry `<path>` <does not exist | does not parse>: <detail>
- Why asking: the right path is project knowledge the probe cannot derive
- Answers: `correct` — one follow-up asks for the replacement repo-relative path, written into `experts.<expert>.mcp_config` and committed in this run, never re-asked; `remove` — bad entry dropped (field cleared if it was the only one), committed in this run, never re-asked; `leave` — no change, the expert stays failing and preflight re-reports it
AskUserQuestion: header "Bad mcp_config path", question "Expert `<expert>`'s mcp_config entry `<path>` <does not exist | does not parse> — how should it be resolved?", options with descriptions.
```

- **correct** — you supply the right repo-relative path; I write it into `experts.<expert>.mcp_config`.
- **remove** — drop the bad path from `experts.<expert>.mcp_config` (or clear the field when it was the only entry).
- **leave** — no change; the expert stays failing.

On **correct**: ask one follow-up via `AskUserQuestion` — Where: same step, target `experts.<expert>.mcp_config`; Found: replacing `<path>`; Why asking: the path is the operator's to supply; Answers: free-form repo-relative path, written and committed in this run. Header "Replacement path", question "Which repo-relative path should replace `<path>` in expert `<expert>`'s mcp_config?". Then write the corrected value with `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set experts --key '<expert>/mcp_config' --value '<json>')`, where `<json>` is the field's new value — the replacement path, or the list with the bad entry replaced. On **remove**: the same verb with the list minus the bad entry, or `settings-set experts --key '<expert>/mcp_config' --delete` when it was the only one. On **leave**: outcome `kept-per-user-choice`. Otherwise outcome `path-fixed`.

### `pin-model` — expert resolves no explicit model

```
Context (print before asking):
- Where: /lazy-runtime.preflight · Step 3 — Confirm + apply fixes; target `agent_models.<group>.<dispatch>` in .claude/lazy.settings.json
- Found: expert `<expert>` (agent `<dispatch>`) resolves no explicit model in either settings scope — headless spawns would inherit the operator's interactive CLI default
- Why asking: a tier is a spend decision and nothing on record says which
- Answers: `pin sonnet` / `pin opus` / `pin haiku` / `pin fable` — that tier written for `<dispatch>` into the project file, committed in this run, never re-asked (change later via /lazy-core.agent-models); `leave` — no change, the expert stays failing and preflight re-reports it
AskUserQuestion: header "Pin model tier", question "Pin a model tier for expert `<expert>` (agent `<dispatch>`) in <repo-root>/.claude/lazy.settings.json?", options with descriptions.
```

- **pin sonnet** (Recommended) — balanced default for routine experts.
- **pin opus** — for heavyweight reasoning experts.
- **pin haiku** — for mechanical/formatting experts.
- **leave** — no change; the expert stays failing.

`pin fable` — the top tier, above opus — is not a listed option because `AskUserQuestion` caps at four; the operator types it as the free-text answer, and it applies like any other `pin <tier>`.

On any **pin**: write the tier as an `agent_models` entry for the expert's `agent` dispatch string into the project `.claude/lazy.settings.json` (group = the agent's plugin domain — plugin name up to the first `-`, e.g. `lazycortex`; `_project` for project-local agents) with `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set agent_models --key '<group>/<dispatch>' --value '"<tier>"')` (the same verb `lazy-core.agent-models` Step 8 uses). Commit per this step's settings-write rules. Outcome `model-pinned`. On **leave**: outcome `kept-per-user-choice`.

### repo-level `sandbox` finding — allowlist misses a location its sources grant

Not an entry in any expert's `fixes[]` — it comes from `repo[]` and is offered once, before the per-expert fixes.

```
Context (print before asking):
- Where: /lazy-runtime.preflight · Step 3 — Confirm + apply fixes; target .runtime/sandbox.settings.json (gitignored daemon state)
- Found: repo-level `<fail | warn>` — sandbox `<allowWrite | allowRead>` does not record `<path>`, which its sources grant; or sandbox `<key>` is declared in `lazy.settings.local.json` and the sandbox file does not record it as declared
- Why asking: the sync rewrites a confinement allowlist — what spawns may touch is the operator's call
- Answers: `record` — `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" sandbox-sync --repo-root "$PWD"` runs now, rebuilds both allowlists from their sources and drops every recorded entry no source names, never re-asked once recorded; `leave` — no change until the expert pump rebuilds the file before the next job
AskUserQuestion: header "Sandbox allowlist", question "Rebuild the expert-spawn sandbox allowlist of <repo-root> so it records `<path>`?", options with descriptions.
```

- **record** (Recommended) — run `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" sandbox-sync`; it rebuilds both allowlists from their sources.
- **leave** — no change; the expert pump rebuilds the file before the next job anyway.

On **record**: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" sandbox-sync --repo-root "$PWD")`. The file is gitignored daemon state, so there is nothing to commit. Outcome `sandbox-synced`. On **leave**: outcome `kept-per-user-choice`.

### repo-level plugin auto-update finding — the daemon checkout does not turn it off

Not an entry in any expert's `fixes[]` — it comes from `repo[]` and is offered once, after the sandbox fix. Only the finding that names `autoupdate-lock` is offered; one naming `env.FORCE_AUTOUPDATE_PLUGINS` in the tracked file was printed in Step 2 and has no fix here.

```
Context (print before asking):
- Where: /lazy-runtime.preflight · Step 3 — Confirm + apply fixes; target <repo-root>/.claude/settings.local.json (gitignored)
- Found: repo-level `fail` — this is the daemon checkout and its local settings miss <the keys the finding names>, so a job session can update the plugins under the running daemon
- Why asking: the lock writes into the operator's local settings file of this checkout
- Answers: `lock` — `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" autoupdate-lock --repo-root "$PWD"` writes the missing keys now and keeps every other key, never re-asked once locked; `leave` — no change until the expert pump writes the same lock before the next job
AskUserQuestion: header "Plugin auto-update", question "Turn plugin auto-update off in the daemon checkout <repo-root>?", options with descriptions.
```

- **lock** (Recommended) — run the `autoupdate-lock` verb; it writes only the lock keys.
- **leave** — no change; the expert pump writes the lock before the next job anyway.

On **lock**: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" autoupdate-lock --repo-root "$PWD")`. It prints `{status, path, changed, unfixable}`; exit 1 prints `{status: "error", error}` — print the error verbatim, the file was left as it was. The file is gitignored, so there is nothing to commit. Outcome `autoupdate-locked`. On **leave**: outcome `kept-per-user-choice`.

**Settings writes.** Every mutation goes through a verb — `settings-set` with `--key` for one nested value, `mcp-config-drop` for one server in an MCP-config file — never a blind overwrite. NEVER mutate any settings file without a confirmed `yes` from the fix's `AskUserQuestion`.

Because a settings edit dirties a tracked file, commit it in the same execution: `git commit -m "fix(runtime): preflight drop/repair <expert> mcp_config" -- .claude/lazy.settings.json` (plus any edited MCP-config file in the same pathspec) — see `lazy-core.skill-writing § 6`. If the tree cannot be committed cleanly (transactional git state), do not write — report the finding and let the operator apply the fix.

Outcome: `dropped`, `path-fixed`, `login-instructed`, `model-pinned`, `sandbox-synced`, `autoupdate-locked`, `kept-per-user-choice`, or `all-ok`.

## Step 4 — Report

Print the summary line from the JSON, then one line per task in the canonical list, each with its outcome word. A missing line is a bug; do not render the report with gaps.

If any expert still fails after applied fixes, remind the operator to re-run `/lazy-runtime.preflight` to confirm the config is now launchable.

Outcome: `reported`.

## Failure modes

- **"No expert-shape routines carry an expert to validate."** — every routine is `command`-shape → nothing to check; register an `expert`-shape routine first.
- **A probe reports every server `timed-out` at once** — the probe hit its 90s wall budget (the whole spawn hung, not one server) → confirm `claude` is on PATH and authenticated (`claude -p "hi"` by hand), then re-run.
- **"plugin-dir resolution was best-effort"** in the table — the preflight ran interactively with no `LAZYCORTEX_PLUGIN_DIRS` and found neither an in-repo plugin source, read only when `daemon.supervisor.dev_mode` is `true`, nor a plugin installed for this repo or the user → a probe-only failure may be a false negative; re-run under the daemon or export `LAZYCORTEX_PLUGIN_DIRS` and confirm.
- **A fix cannot be applied because the tree is mid-merge / rebase** — the skill refuses to write a settings change it cannot commit → finish the git transaction, then re-run `/lazy-runtime.preflight` to apply the fix.
- **Every expert reports `ok` but a `fail` line sits above the table** — the experts are individually launchable; the checkout is not, because another daemon on this host already drives one of its inboxes → take the checkout that must not drive it out of its project's `daemon.run_here`, then re-run.
- **Jobs fail with `Operation not permitted` while the config looks correct** — the path a job writes is none of the sandbox's sources: neither the checkout, nor the daemon write root, nor a path the local overlay `.claude/lazy.settings.local.json` declares under `sandbox.filesystem` → a tool cache belongs in the write root, where the plugins' wrappers send it, and a temporary file in Claude Code's own `TMPDIR` or, on macOS, the host's per-user temporary directory, both of which a job may write; a project path (a key file, a tool config directory, a working directory) goes into the local overlay of the daemon's checkout, `allowRead` for a path a job only reads and `allowWrite` for one it writes, and the next job picks it up.
- **Every expert spawn goes silent for the whole idle window, no transcript, no session file, while a manual `claude -p` in the same checkout works** — a `permissions.additionalDirectories` entry under a TCC-gated location (`~/Downloads` is the usual one) makes the headless spawn block at startup on a macOS consent prompt that only an interactive session can answer → remove the entry from the tracked `.claude/settings.json` (the `repo[]` `fail` names it); a local-overlay entry is stripped by the pump on its own, and a `user`-scope entry means dropping `user` from the expert's `setting_sources` or cleaning `~/.claude/settings.json`.
