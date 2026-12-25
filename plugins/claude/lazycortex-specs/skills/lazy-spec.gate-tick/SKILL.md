---
name: lazy-spec.gate-tick
description: "Dispatched per status folder-note by the daemon's `lazy-spec.gate-tick` md-scan routine; not for direct use."
execution-discipline-waiver: "Documents a pure script (bin/gate_tick.py) dispatched by the daemon — there is no Claude-side execution to discipline."
---
# Gate Tick

`bin/gate_tick.py` is a pure, script-only worker — it makes **no Claude calls** and decides nothing. It is invoked once per matched status folder-note by the `lazy-spec.gate-tick` `md-scan` routine, registered under `routines` with `command: ["lazycortex-specs", "gate-tick"]`. The daemon globs the matching folder-notes, applies the routine's frontmatter filter, and runs the worker as a blocking subprocess per match.

**What moved out of this file.** Every sequencing decision this worker used to make — sibling-doc stage promotion, gate readiness, downward reconciliation, the launch-checkbox ladder (hang / remove / dispatch), and change-cascade dispatch — now belongs to `spec.asset-coordinator`, per `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.coordination-playbook.md`. This worker keeps only the mechanical concerns no LLM needs to be woken for: the two described below, and the landing of a finished coherence check (`coherence-apply`) and of a finished search for what a feature needs from other products (`requires-apply`). The gate rules — the shapes the coordinator's decisions produce — live in `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.gate-rules.md`; read it for what a healthy gate state looks like; read the playbook for who decides to reach it.

## What it does per tick

**Active-job polling.** When the runtime sidecar tracks an `active_job` for the asset, the worker checks that job's bundle for a terminal marker (`DONE` / `DEAD` / `CANCELLED`) before doing anything else. No marker yet → falls through to the structural check below untouched, and so does an asset that tracks no job at all.

- `DONE` clears the key and writes nothing into the folder-note. The worker opens no review itself: for a release's jobs (`Build`, `Test`), the coordinator opens the review on the document the job just wrote (the release's `code-report.md` / `test-report.md`) on the `job-done` wake this same poll raises.
- `CANCELLED` clears the key and writes nothing into the folder-note; no further follow-up.
- `DEAD` clears the key, sets `spec_halted: true`, and appends a persistent `[!failure]` callout to `# Gates` — un-halting is a manual operator act, out of scope for this worker. It does NOT drop any launch checkbox; the coordinator owns the checkbox layer entirely and reconciles it on its next wake.

**Structural note-check.** The worker subprocesses `note-check` on the same folder-note and folds its violations (an unrecognized or mistyped frontmatter key, a missing or misordered required section from the canonical roster) into the tick's own result — read-only. Repairing a violation is `spec.asset-coordinator`'s job, through its pen for body sections and `note-set-key` for frontmatter; this worker never fixes anything itself.

A no-op tick (no terminal marker yet, note structurally clean) reports `{"action": "noop"}`. The `lazy-spec.asset-coordinator-watch` routine (`coordinator_dispatch.py`) is this worker's own sibling routine, not a step of this tick — it wakes `spec.asset-coordinator` on its own schedule, independently of when this worker runs.

## CLI

```
"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" gate-tick <asset_note> [--today YYYY-MM-DD]
```

`--today` overrides the date stamped into callouts (used by tests). Normal runs read the current UTC date.
