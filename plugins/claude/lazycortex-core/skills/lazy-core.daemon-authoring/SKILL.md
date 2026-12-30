---
name: lazy-core.daemon-authoring
description: "Use when a new daemon, cron job, or periodic process that calls an LLM is being written in any repository — before the first line of its launch command exists. Walks the routine-vs-standalone decision, wires every LLM call through the rate-limit-guarded `lazy-claude` wrapper, and hands over a launchd skeleton for the standalone case."
allowed-tools: Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion, Agent
---
# Daemon Authoring

Guides the authoring of a new periodic process that spends LLM tokens, so it is born with the host's subscription rate-limit guard instead of being migrated onto it later. Prerequisite: `lazy-core.install` has run on this host at least once, so `~/.local/bin/lazy-claude` exists.

## Execution discipline (MANDATORY — read before any action)

This skill has 4 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Routine or standalone daemon`
   - `Step 2 — Wire LLM calls through lazy-claude`
   - `Step 3 — Supervisor skeleton`
   - `Step 4 — Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". No-ops count only if they emit an explicit outcome (`asserted`, `unchanged`, `skipped-per-user-choice`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 1 — Routine or standalone daemon

First question, always: does this need to be a separate daemon at all?

Check whether the target repository is driven by the lazycortex runtime — `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get routines --verbatim --cwd <repo>)` prints its `routines` section and not `null`, or a `com.lazycortex.runtime.*` supervisor unit exists for the checkout. If it is, the answer is a **routine**: register the periodic work via `/lazy-routine.register` (type `subprocess`, `schedule`, `git`, `inbox`, or `md-scan`) and let the existing daemon drive it — it already carries the rate-limit guard, serial scheduling, git discipline, and the error ledger. Do not write a second daemon next to a running one.

A routine reports its failures through the runtime, never through a mechanism of its own: a failed run exits non-zero and the daemon records it in the error ledger, and a failure an exit code cannot express goes into the ledger through the core CLI verb `error-record`. A routine keeps no error file, no error sidecar and no alerting of its own.

If the repository is not under the lazycortex runtime (or the process must outlive/precede it), proceed as a **standalone daemon**.

When the situation is ambiguous — an existing runtime but a workload that arguably needs its own lifecycle — confirm the choice:

```
Context (print before asking):
- Where: /lazy-core.daemon-authoring · Step 1 — Routine or standalone daemon; target repo `<repo>`, workload `<what the process does>`
- Found: <`.claude/lazy.settings.json` has a `routines` section | supervisor unit `com.lazycortex.runtime.<label>` present> — the checkout is runtime-driven; the workload <reason it may need its own lifecycle: must outlive/precede the daemon, …>
- Why asking: a routine reuses the daemon's rate-limit guard, serial scheduling, and git discipline; a second daemon beside a running one is justified only by a lifecycle the runtime cannot provide — the operator knows which
- Answers: `Routine` — register via `/lazy-routine.register`, Steps 2–3 skipped; `Standalone daemon` — LLM calls wired through `lazy-claude`, supervisor skeleton handed over. Not persisted; asked once per authoring run
AskUserQuestion: header "Routine or daemon", question "Repo `<repo>` already runs the lazycortex runtime — register `<workload>` as a routine, or write it as a standalone daemon?", options `Routine` / `Standalone daemon` with the descriptions above.
```

Outcome: `routine` (registered or handed to `/lazy-routine.register`) or `standalone`.

## Step 2 — Wire LLM calls through lazy-claude

Skip when Step 1 ended `routine` (outcome `skipped-routine-path`).

Every LLM invocation the daemon makes MUST go through the wrapper, by absolute path:

```
~/.local/bin/lazy-claude
```

- **Absolute path, never the bare word** — launchd and cron hand the process their own minimal `PATH`; a bare `lazy-claude` resolves to nothing there.
- **`exit 75` is not an error.** It means a window of the Claude subscription is closed or at least 97 percent spent, and the call was refused before any tokens burned. The daemon treats it as a quiet skip: end the tick, try again on the next schedule, log at most one info line. Retrying in a loop or alerting on 75 defeats the guard.
- **`exit 69`** means no real `claude` executable was found on PATH — that IS an error worth surfacing.
- **Prefer `--output-format stream-json --verbose` for headless calls.** A streaming caller does not only read the shared readings — it adds those of its own runs, so every other daemon on the host learns the window state sooner. A plain-text `-p` call gets the pre-call protection but contributes nothing back.
- Interactive use is unaffected: without `-p`/`--print` the wrapper replaces itself with the real `claude` untouched.
- Turning the guard off for one daemon = putting the bare word `claude` back in its launch command. The wrapper itself has no configuration.

Outcome: `wired` or `skipped-routine-path`.

## Step 3 — Supervisor skeleton

Skip when Step 1 ended `routine` (outcome `skipped-routine-path`).

For a macOS standalone daemon, start the plist from this skeleton (adjust label, interval, paths):

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.<owner>.<name></string>
  <key>ProgramArguments</key><array>
    <string>/bin/sh</string><string>-c</string>
    <string>exec "$HOME/repos/<repo>/bin/<daemon>.sh"</string>
  </array>
  <key>StartInterval</key><integer>900</integer>
  <key>EnvironmentVariables</key><dict>
    <key>PATH</key><string>/usr/local/bin:/usr/bin:/bin</string>
  </dict>
  <key>StandardOutPath</key><string>/tmp/<name>.out.log</string>
  <key>StandardErrorPath</key><string>/tmp/<name>.err.log</string>
</dict></plist>
```

Rules the skeleton encodes:

- **Own `PATH`** — set it explicitly; the wrapper is still called by absolute path on top of that, but the real `claude` and any tools the daemon shells out to must be reachable.
- **`StartInterval` over `KeepAlive`** for periodic work — a tick process that exits beats a long-lived loop; use `KeepAlive` only for a process that genuinely must stay resident.
- **Logs to fixed files** — launchd captures stdout/stderr only when told where; without these keys failures are invisible.
- **Failures go to the error ledger** — the daemon calls the core CLI verb `error-record` through the interpreter, from its repository root, with `bin/lazycortex-core` taken from the core plugin's `installPath` in `~/.claude/plugins/installed_plugins.json`. It passes `--kind plugin_error`, a short stable `--cause` defined once in its own code, a stable `--incident` key, and the changing details in `--detail`. When the failed step succeeds, it closes the incident with `--resolve`; a failure about one file also names it in `--subject`, so the incident closes when the file is gone. It keeps no error file and no alerting of its own: the ledger's metrics and alerts carry the failure.
- **State** lives in the daemon's own repo or under `${XDG_CACHE_HOME:-$HOME/.cache}/<name>/` — never in the plist directory, never in `/tmp` (wiped on reboot).

Linux equivalent: a systemd user timer + service pair with the same properties (explicit `Environment=PATH=…`, journal logging, `ExecStart` by absolute path).

Outcome: `skeleton-delivered` or `skipped-routine-path`.

## Step 4 — Report

One line per task in the canonical list, with its outcome word. A missing line is a bug.

## Failure modes

- **Every headless call of the new daemon exits 75 immediately** — the last reading under `${XDG_CACHE_HOME:-$HOME/.cache}/lazycortex/rate-limit/readings/` shows a window of the Claude subscription closed or at least 97 percent spent, a boundary fixed for the wrapper; the daemon is healthy → wait for the window to reset, or inspect the readings to see who took them and until when they count.
- **The daemon exits 69 under launchd but works in a shell** — the plist's `PATH` does not reach the real `claude` binary → add its directory to the `EnvironmentVariables` `PATH` key.
- **`~/.local/bin/lazy-claude` is missing** — `lazy-core.install` has not run on this host since the wrapper shipped → run `/lazy-core.install` (any repo) and re-check.
