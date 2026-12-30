---
name: lazy-pilot.upstream-run
description: "Run when the operator asks to fetch upstream sources now, check what changed in a configured `pilot.upstream` source, or force a pass without waiting for the next `lazy-pilot.upstream-tick` schedule tick. The manual counterpart of that routine, for a session without the daemon too — same verb, same result."
---
# Upstream Run

Run one full upstream tick over every source configured under the `upstream` key of the `pilot` settings section, and report what it found. The `lazy-pilot.upstream-tick` routine `/lazy-pilot.install` registers calls the same verb on a schedule, so running this skill and waiting for the routine give the same result.

One tick runs three phases. It mirrors and diffs each unit and derives its status, hanging an operator checkbox on `new` and `drifted`; it opens a body-only request for every unit whose checkbox was ticked in an earlier commit; it releases an `in-review` unit once the review of its request has concluded. It never dispatches an expert job and never opens a review: a request that landed waits until the `open-request` command is run on it by hand.

## Execution discipline (MANDATORY — read before any action)

This skill has 2 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step.

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. Canonical list:
   - `Step 1 — Run the tick`
   - `Step 2 — Render the summary`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.**
3. **Do not finalise until the ledger shows every prior task `completed`.**

## Step 1 — Run the tick

Run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-pilot" upstream-tick)`. It prints one JSON object:

`{"units_ordered": <n>, "units_visited": <n>, "units_touched": <n>, "statuses": {"<status>": <n>, ...}, "errors": [<message>, ...]}`

Three keys appear only when something failed:

- `units_failed` — units that raised while being advanced;
- `sources_failed` — sources whose planning or source note raised;
- `writes_failed` — the pass's own bookkeeping writes: `root-note`, the seed of the `pilot/upstream/` folder's note, and `cursor`, the position the next pass resumes from.

The exit code is `0` when none of the three is present and `1` otherwise. A source that could not be fetched is reported in `errors` and never aborts the others. Parse the JSON on either exit code.

Outcome: `ran:<units_touched>/<units_ordered>`.

## Step 2 — Render the summary

| Field | Value |
|---|---|
| Units considered | `<units_ordered>` |
| Units visited this pass | `<units_visited>` |
| Units with new work | `<units_touched>` |

Below the table, list `statuses`, one line per status present: `new`, `drifted`, `processed`, `orphaned`, `invalid`, `excluded`, `postponed`, `in-review`.

- `units_touched` is above `0` → say which units now carry a checkbox: a unit that turned `new` or `drifted` has a `Take into work` / `Process update` row on its own note under `pilot/upstream/<repo-key>/<mount>/<unit-path>/`. Ticking it and running this pass again, or waiting for the next tick, opens a request in `pilot/requests/` and moves the unit to `in-review`. The review of that request starts only when `open-request` is run on its note.
- `units_visited` is below `units_ordered` → the pass spent its `max_units_per_tick` budget; the next run goes on from where this one stopped.
- `errors` is not empty → list each message. The units of that source stand as the last successful fetch left them.
- `units_failed`, `sources_failed` or `writes_failed` is present → say that the pass failed and list each key with its entries. Everything not named there was handled normally.
- `units_ordered` is `0` → say that no source is configured, or none has a matching unit directory, and point at `${CLAUDE_PLUGIN_ROOT}/references/lazy-pilot.upstream-config-schema.md`.

Outcome: `rendered`.

## Failure modes

- **Every count is `0`** — no source is configured, or a mount's `units` glob matches nothing in the source → add a source per `${CLAUDE_PLUGIN_ROOT}/references/lazy-pilot.upstream-config-schema.md`, or widen the glob.
- **An entry shows up in `errors`** — the source's `url` or `branch` was unreachable, or an existing clone's `origin` differs from the configured `url` → fix the configuration or the clone by hand; the clone is never re-pointed automatically.
- **The pass exits `1` and names `writes_failed`** — the folder's own note or the resume position could not be written, usually a read-only or full disk → free the path and run the pass again. Until the cursor is written every pass starts from the same unit.
- **The pass exits `1` and names `units_failed` or `sources_failed`** — one unit or source raised; its message is in `errors` → the next pass retries it.
- **A unit stays `new` with no checkbox** — its mirrored root note (`source/<unit>.md`) carries `spec_role: status` without `spec_released: true` → nothing to fix: such a unit gets no checkbox until its source releases the asset.

## Key Rules

- **No questions.** The verb is shared with the unattended routine, so the manual path behaves the same without operator input.
- **Never dispatches an expert.** Routing a request that landed is the review's own job.
- **Repeating is safe.** With nothing changed upstream, every processed unit reads `processed` again.
