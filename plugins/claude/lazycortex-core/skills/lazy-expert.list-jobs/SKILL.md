---
name: lazy-expert.list-jobs
description: "Run when the operator asks what the expert queue is doing — whether a job has finished, whether the daemon is busy, which experts have work outstanding, or to recover a job_id they lost. Optional filters by expert name and by status."
allowed-tools: Read, Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(mkdir -p *), Bash(date -u *), Write, AskUserQuestion, Agent
---
# Expert List Jobs

List all jobs in the expert queue, sorted oldest-first by age. Supports optional filters for expert name and status (`queued`, `active`, `cancelled`, `dead`, `done`, `deferred`, `failed`). Output is a tabular summary of `{expert, job_id, status, age_sec}`.

### Job status enum

| Filesystem signature | `status` |
|---|---|
| `READY` only (no `PID`) | `queued` |
| `READY` + `PID` (no `DEAD`, no `response.json`) | `active` |
| `CANCELLED` exists (outranks every other marker) | `cancelled` |
| `DEAD` exists | `dead` |
| `DONE` + `response.json` (outcome reports finished work — neither `error` nor `deferred`) | `done` |
| `DONE` + `response.json` (outcome is the reserved `deferred` token — work postponed, input untouched) | `deferred` |
| `DONE` + `response.json` (outcome == error, or missing / malformed) | `failed` |

Use the `--status` filter with any of these values to scope the listing. A `deferred` job answers neither the `done` nor the `failed` filter — ask for `deferred` explicitly to list postponed work.

## Execution discipline (MANDATORY — read before any action)

This skill has 3 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Validate inputs`
   - `Step 2 — List jobs`
   - `Step 3 — Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". No-ops count only if they emit an explicit outcome (`asserted`, `unchanged`, `skipped-per-user-choice`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 1 — Validate inputs

All inputs are optional:
- `expert` (string) — filter to one expert.
- `status` (string) — filter to one of `queued`, `active`, `cancelled`, `dead`, `done`, `deferred`, or `failed`.

If `status` is provided but not one of these seven values → abort: "status must be one of: queued, active, cancelled, dead, done, deferred, failed. Got: `<value>`."

Outcome: `validated` or `aborted`.

## Step 2 — List jobs

Run the core `list-jobs` verb, passing each filter as a flag and omitting a flag whose filter is empty (all seven enum values are handled natively):

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" list-jobs --expert '<expert>' --status '<status>')
```

It prints a JSON list of `{expert, job_id, path, status, age_sec}`; `age_sec` is seconds since the oldest of the job's `DONE` / `DEAD` / `READY` markers. A `queued` entry also carries `blocked_by` when the pump is not serving it: the reason of the standing halt, or `uncommitted_changes` when the working tree is dirty with no halt. An entry whose job was dispatched with a `parallel` object carries that object.

Sort the result list by `age_sec` descending (oldest first).

Outcome: `listed` or `empty`.

## Step 3 — Report

One line per task in the canonical list, with its outcome word. A missing line is a bug.

If no jobs found, print: "No jobs found" (with the active filters if any) — outcome `empty`.

Otherwise print a table:

```
expert                  job_id          status   age_sec
---------               --------        ------   -------
<expert>                <job_id>        <status> <age_sec>
```

When any entry carries `parallel`, print one line per such entry under the table: "`<job_id>` may run in parallel; changes paths: `<paths>`; keys: `<keys>`", with `none` for an empty or absent list. The mark does not affect the launch yet, so never say that the job runs ahead of the queue.

When any entry carries `blocked_by`, print under the table: "The queue is not being served: `<blocked_by>`. Run `/lazy-runtime.recover`." Never describe such a queue as working.

## Failure modes

- **"status must be one of: queued, active, cancelled, dead, done, deferred, failed"** — caller passed an unsupported status value → use one of the seven valid values.
- **"No jobs found"** — the jobs base directory is absent or empty → confirm that jobs have been dispatched and `.experts/.jobs/` exists.
- **`.experts/.jobs/` missing** — expert runtime not bootstrapped in this repo → run `/lazy-core.install`.
