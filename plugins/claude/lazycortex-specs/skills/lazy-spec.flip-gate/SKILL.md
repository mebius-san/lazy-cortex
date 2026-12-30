---
name: lazy-spec.flip-gate
description: "Run when the operator declares an asset's progression gate reached or wants one walked back — 'design is approved', 'tests pass now', 'this is released', 'un-flip spec_released'. Interactive by default (one confirm question); non-interactive callers such as `spec.asset-coordinator` pass `--auto`."
execution-discipline-waiver: "Thin confirm-then-subprocess wrapper over bin/flip_gate.py — the flip is unconditional in the primitive; no multi-phase orchestration where step-skip can hide."
---
# Flip a Gate

Thin Claude wrapper over the gate-flip primitive `bin/flip_gate.py`. The gate rules — which gates a note carries, their ladder and every refusal — live in `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.gate-rules.md`, and what the primitive mutates in `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.lifecycle-protocol.md`. This skill never restates either.

**The flip is unconditional.** The primitive checks no readiness condition. Its refusals, each with a `reason` and the action it calls for, are listed in `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.flip-gate-refusals.md`; this skill reports them as they come. The cancel itself, `spec_cancelled` turned on, also stops the review of the asset's documents and removes their banners through the review plugin's `strip-status` verb (no commit), moves its staged documents — the start document (`design.md`, `bug.md`) included — to `cancelled`, on a release repaints the members with `spec_design_done: true` `awaiting-release` and wakes them, and cancels the asset's running job last, recording it as `last_job` with `outcome: cancelled`, `unlanded: true` and `retired_by_cancel: true`, in the same commit; a refused cancel writes nothing; a cancel refused or crashed after it has killed the job leaves `active_job` null, that job recorded as `last_job` with `outcome: cancelled`, raises `pending_wake: job-done`, and names it as `killed_job` in the result. The un-cancel returns each document the cancel marked to the stage it had — `empty`, `deferred` and `rejected` as they were, `draft` and `approved` to `draft`, an `approved` one with its review opened at the writer round — resumes the reviews it marked, turns off every derived gate whose document it took out of `approved` — on a release a `code-plan.md` taken out of `approved` turns off `spec_plan_done`, `spec_develop_done`, `spec_tests_passing` and `spec_built`, a `test-plan.md` alone `spec_tests_passing` and `spec_built` — on a release sets `spec_rebuild_owed` for a `Build` job and `spec_retest_owed` for a `Test` job only when it is the job this cancel retired — a `last_job` carrying `retired_by_cancel: true` and `unlanded: true` whose `job_id` equals the release's `spec_build_job` or `spec_test_job` — and drops that stamp; an earlier unlanded failure (a refused landing, a dead job) carries no stamp and keeps waiting for the operator's `Rebuild` or `Test` tick, and repaints the members with `spec_design_done: true` `in-release` and wakes them, then wakes the asset's own coordinator; a refused un-cancel writes nothing. On a note whose `spec_cancelled` was raised or lowered by hand, the call in the same direction finishes that cancel or un-cancel in place without rewriting the flag; that one call is the whole repair (`${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.flip-gate-refusals.md`). Deciding WHEN a gate is ready to move is `spec.asset-coordinator`'s job, reasoning from `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.coordination-playbook.md`; this skill (and the primitive underneath it) trusts whoever called it to have already made that call. The operator confirmation in step 2 below exists precisely because a human invoking this skill directly has not necessarily gone through that reasoning — the confirmation is the human's own check, not a stand-in for a removed precondition.

## Input

1. **Asset** — a status folder-note path, asset directory, or any path/slug the product resolver can map to one asset folder under `<spec_path>` at any depth. Resolve the product per `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.config-protocol.md` → Resolving a Product, then narrow to the single asset directory.
2. **Gate** — one of `spec_design_done`, `spec_plan_done`, `spec_develop_done`, `spec_tests_passing`, `spec_built`, `spec_released`, or `spec_cancelled`, the gate that freezes the ladder, which abandons the asset together with its documents. The four middle gates exist on a `release` note only: on a design-only note (every other `spec_asset_type`, or none) the primitive refuses to turn one on — `spec_released` there is the write of the release that carries the asset, and only a repair ever calls `--off` on a stale middle key.
3. **`--off`** (optional) — regress the gate true→false instead of flipping it on.
4. **`--auto`** (optional) — skip the confirmation question (`spec.asset-coordinator` and other non-interactive callers pass this). Without it, this is an interactive operator action.

## Process

### 1. Resolve the asset

Map the input to exactly one asset directory. If the input is ambiguous (matches more than one product or asset), prompt the operator to pick via `AskUserQuestion` (options = the candidate asset directories) — context first: where (`/lazy-spec.flip-gate · Step 1 — Resolve the asset`), found (the candidate asset directories `<input>` matched), why asking (the flip targets exactly one asset), answers (one option per directory — the flip proceeds on it; nothing persisted); header "Asset", question "Which asset does `<input>` mean for flipping `<gate>`?", each option's description its product and category. If nothing resolves, refuse with a message naming the input.

### 2. Confirm the flip

Unless `--auto` was passed, ask a single `AskUserQuestion` to confirm:

```
Context (print before asking):
- Where: /lazy-spec.flip-gate · Step 2 — Confirm the flip; target <asset-dir>/<slug>.md
- Found: <gate> currently <true | false>; the other gates <the note's other gate booleans>; spec_cancelled false
- Why asking: flipping a gate is the recorded progression signal, and the primitive performs the mutation unconditionally once confirmed — it does not itself check whether the gate's usual readiness condition holds; a release's build gate (`spec_develop_done` / `spec_tests_passing` / `spec_built`) or `spec_released` asserts that external work (an accepted report / green tests / merge / the closing of the release) actually happened, and this confirmation is the human's own check
- Answers: `yes` — runs the flip now, the asset advances one notch along its ladder (or regresses when `--off`), the folder-note's `spec_<gate>_at` stamp records the moment (dropped on `--off`), no history line; on `spec_cancelled` turned on, `yes` also stops every review in the asset folder and removes its banner, moves every staged document — the start document included — to `cancelled`, on a release repaints the members with `spec_design_done: true` `awaiting-release` and wakes them, and cancels the running job last, all in one commit or not at all; on `spec_cancelled --off`, `yes` returns each document the cancel marked to the stage it had (`empty`, `deferred`, `rejected` as they were; `draft` and `approved` to `draft`, an `approved` one with its review opened at the writer round) resumes the reviews it marked, turns off every derived gate whose document it took out of `approved`, and wakes the asset's coordinator (on a release, also turning off `spec_develop_done`, `spec_tests_passing` and `spec_built` when `code-plan.md` left `approved` — `spec_tests_passing` and `spec_built` when only `test-plan.md` did — setting `spec_rebuild_owed` for a `Build` job and `spec_retest_owed` for a `Test` job only when it is the job this cancel retired — `last_job` stamped `retired_by_cancel: true`, `unlanded: true`, its `job_id` equal to `spec_build_job` or `spec_test_job` — and dropping that stamp, repainting the members with `spec_design_done: true` `in-release` and waking them); `no` — no-op, asset unchanged (`skipped-per-user-choice`). See: `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.lifecycle-protocol.md`, `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.coordination-playbook.md`
AskUserQuestion: header "Flip <gate>", question "Flip <gate> to <true | false> on <product>/<path>?", options `yes` / `no`, each with a one-sentence consequence.
```

On `no` → exit no-op (outcome `skipped-per-user-choice`). On `yes` → continue.

### 3. Subprocess the primitive

Run `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" flip-gate <asset_dir> <gate>`, appending `--off` when regressing. Do NOT pass `--auto` from the interactive path — `--auto` is only for the non-interactive callers that skipped step 2. Report the primitive's result verbatim: on success, the flipped gate and new value; on refusal, its `reason` as it stands — do NOT retry or work around it.

## Output

- The resolved asset directory.
- The flip outcome: `flipped` (gate + new value) or `refused` (primitive's message) or `skipped-per-user-choice`.
- On `spec_cancelled`, the result keys as the primitive prints them: on the cancel `cancelled` (documents moved to `cancelled`), `stopped` (documents whose review was stopped) and `refused` (each `{doc, reason}` left where it was), plus `killed_job` — the `last_job` record — on a refused or crashed cancel that had already killed the asset's running job; on the un-cancel `drafted` (documents returned to `draft`), `restored` (documents returned to `empty`, `deferred` or `rejected`), `resumed` (documents whose review was re-opened, the fresh writer-round reviews of documents recorded at `approved` included) and `refused`. On either value, and on a flip of `spec_released`, `moved_to` names the folder a bug or a change moved to; report it, since the asset is found there from now on.

## Failure modes

- **`/lazy-spec.flip-gate` refuses with a `reason`** — the flip is malformed (a gate off the note's ladder) or frozen (a cancelled asset, a release that cannot be cancelled or reopened); nothing was written → act on the reason as `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.flip-gate-refusals.md` says, then flip again.
- **`/lazy-spec.flip-gate` cannot resolve the asset** — the input maps to zero or more than one asset → pass an unambiguous asset directory or slug.
- **A gate was flipped that shouldn't have been** — the primitive trusted the caller; there is no precondition to have caught it. Flip it back with `--off` (the same refusals apply), then check `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.gate-rules.md` § 3 for what closes the gate before flipping forward again.
