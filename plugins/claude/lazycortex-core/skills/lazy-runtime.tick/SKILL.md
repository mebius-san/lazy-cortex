---
name: lazy-runtime.tick
description: "Run when the operator asks to tick the runtime by hand — run the due routines once, drain the queues, or fire one named routine — on a checkout whose daemon is not running. Same primitives and serial order as the daemon; commits like the daemon, never pushes without an explicit word."
allowed-tools: Read, Bash, AskUserQuestion, Agent
---
# Manual Runtime Tick

Runs the daemon's own iteration primitive by hand: every due routine in priority order, then the READY-job queue through the local pump. No parallelism, no own composition — the result is what the daemon would have produced, minus the push. Refuses outright while a live daemon holds the checkout.

## Execution discipline (MANDATORY — read before any action)

This skill has 3 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Parse arguments`
   - `Step 2 — Run the tick`
   - `Step 3 — Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". No-ops count only if they emit an explicit outcome (`asserted`, `unchanged`, `skipped-per-user-choice`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 1 — Parse arguments

The invocation is `/lazy-runtime.tick [<routine-name>] [--drain]`:

- no arguments — ONE daemon iteration: every due routine in priority order (the registered pump routine, when due, processes at most one READY job — exactly the daemon's own single-spawn ceiling);
- `--drain` — repeat iterations, sleeping between them exactly as the daemon would, until no routine is due and the READY queue is empty; stops early on a halt, a dirty tree, a queue in which every job waits for its provider, unusable rate-limit guard settings, or a pass that made no progress;
- `<routine-name>` — run ONLY that routine, ignoring its interval (the operator asked by name); other routines do not run. `--drain` is ignored in this mode.

Any unrecognised flag or extra positional is refused, not dropped.

Outcome: `single`, `drain`, or `named:<routine>`.

## Step 2 — Run the tick

Everything — the live-daemon refusal, the unknown-routine refusal, the iteration loop, the pump drain — is owned by the CLI; the skill only invokes it:

```
Bash(LAZY_REPO_ROOT="$PWD" "${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" runtime-tick [<routine-name>] [--drain])
```

Exit 2 with a `refused:` line on stderr means exactly what it says — surface the line verbatim to the operator and stop; do NOT stop the daemon yourself or retry. Exit 0 prints a JSON summary: `ticks`, `routine`, `dispatched` (named mode only), `ready_left`, `stopped` (`halted` / `dirty_tree` / `rate_limited` / `guard_invalid` / `no_progress` / null), `halted`.

The tick commits exactly as the daemon does (per-routine, bot identities) and DEFERS the push: nothing is published during the run, but the commits stay on the branch and the next pushing iteration — the daemon's own, once restarted — will carry them. If the work must not reach origin, say so to the operator before they restart the daemon.

A non-null `stopped` means the run ended early — name the reason to the operator; `halted` and `dirty_tree` point at `/lazy-runtime.recover`, `rate_limited` means every waiting job runs on a provider that is held — a window closed or spent to this project's `stop_at_percent`, a refusal, or an outage — and the queue resumes when the first of them lets go (`/lazy-core.providers list` shows which), `guard_invalid` means no ready job may start and some provider cannot be judged: its `rate_limit_guard.stop_at_percent` is not a percent above 0 and up to 100, or the accounts file or the account's ledger cannot be read. Its jobs wait until the operator corrects what the stderr line names.

Outcome: `ticked`, `refused-daemon-live`, `refused-unknown-routine`, `refused-bad-args`, or `stopped-early:<reason>`.

## Step 3 — Report

One line per task in the canonical list, with its outcome word, then the CLI's JSON summary rendered as: which routines were due and ran (from the runtime journal `.logs/lazy-core/runtime/<date>.jsonl` tail for this tick's window), how many jobs the pump drained, what was committed (`git log --oneline` for commits made during the run, if any).

## Failure modes

- **`/lazy-runtime.tick` refuses saying the daemon is running** — the checkout's supervisor unit holds a live daemon; a concurrent manual tick would race it over the tree, index, and job queue → take the unit down (`launchctl bootout <domain>/<label>` on macOS, with `gui/<uid>` for a daemon started at login and `sudo` with `system` for one started at boot; `systemctl --user stop <unit>` on Linux; `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" daemon-unit status --repo-root <repo-root>` names the domain and the unit) or run the tick on a checkout without a daemon.
- **`/lazy-runtime.tick <name>` refuses with `unknown routine`** — the name is not in `lazy.settings.json[routines]`; the refusal lists what is registered → pick one of those or register the routine via `/lazy-routine.register`.
- **The summary reports `halted: true`** — a routine halted the runtime mid-tick (dirty tree, remote failure, forbidden commit) → `/lazy-runtime.recover` explains and clears it; subsequent ticks refuse nothing but dispatch no non-`ignore_halt` routines until it clears.
