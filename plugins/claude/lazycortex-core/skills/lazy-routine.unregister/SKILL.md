---
name: lazy-routine.unregister
description: "Run when the operator asks to stop a daemon routine for good, or before re-registering one with a different shape (register refuses to overwrite). Idempotent on a name that is not registered; refuses to remove the built-in `lazy-expert.pump` without `--force`."
allowed-tools: Read, Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(mkdir -p *), Bash(date -u *), Write, AskUserQuestion, Agent
---
# Routine Unregister

Remove a named routine through the `routine-unregister` verb: from the shared settings file and from this machine's local one, whichever hold it. Idempotent — unregistering a routine that does not exist is a no-op (INFO, not an error). Protects the built-in routines in `PROTECTED_ROUTINES` (`bin/expert_runtime.py`) — `lazy-expert.pump` and `lazy-runtime.doctor` — from accidental removal unless `--force` is passed.

## Execution discipline (MANDATORY — read before any action)

This skill has 4 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Validate inputs`
   - `Step 2 — Built-in protection check`
   - `Step 3 — Verify registration`
   - `Step 4 — Unregister routine`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". No-ops count only if they emit an explicit outcome (`asserted`, `unchanged`, `skipped-per-user-choice`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 1 — Validate inputs

Required inputs:
- `name` (string) — routine name to remove.

Optional inputs:
- `--force` (flag) — required to remove `lazy-expert.pump`.

`name` must be a non-empty string. If absent → abort: "`name` is required."

Outcome: `validated` or `aborted`.

## Step 2 — Built-in protection check

The protected set is `PROTECTED_ROUTINES` in `bin/expert_runtime.py`: `lazy-expert.pump` (the expert pump) and `lazy-runtime.doctor` (the runtime doctor). If `name` is in that set:
- If `--force` is NOT set → abort: "`<name>` is a built-in routine (`lazy-expert.pump` processes expert jobs, `lazy-runtime.doctor` repairs stuck jobs and halts); removing it breaks the runtime. Pass `--force` to override."
- If `--force` IS set → warn: "WARNING: removing `<name>`. Its work stops until the routine is re-registered or `/lazy-core.install` is re-run." Then proceed.

Outcome: `allowed`, `force-override`, or `aborted`.

## Step 3 — Verify registration

Load the flat `routines` section and check if `name` is present (the section IS the routines map — each key is a routine name, with `_version` the lone reserved key):

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" routine-show '<name>')
```

It prints `absent`, or `present` followed by the entry JSON on a second line.

If `absent` → print "INFO: routine `<name>` not found — nothing to unregister." and exit with outcome `already-absent`.

Outcome: `present` or `already-absent`.

## Step 4 — Unregister routine

Run the core `routine-unregister` verb (prints `unregistered`; an error line with exit 1 otherwise):

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" routine-unregister '<name>')
```

Print: "unregistered routine `<name>`."

Outcome: `unregistered` or `error`.

## Failure modes

- **"`lazy-expert.pump` is the built-in expert pump"** — attempting to remove the pump without `--force` → pass `--force` only if intentional; expert jobs will stop processing until re-registered.
- **"`.claude/lazy.settings.json` unwritable"** — file permissions issue → verify the file exists and is writable; run `/lazy-core.install` if the file is absent.
