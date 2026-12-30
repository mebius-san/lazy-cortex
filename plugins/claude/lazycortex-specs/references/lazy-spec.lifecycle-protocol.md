---
name: lazy-spec.lifecycle-protocol
version: 7
description: Asset progression contract — the recorded `spec_asset_type` fact and the status folder-note's frontmatter, the cancel and un-cancel, the gate-flip mechanics, the `gate-tick` poller, the halt reasons and the attach-drop summary; the gate rules (gate sets, ladder, closing conditions, `flip-gate` refusals, level gates) live in `lazy-spec.gate-rules`, and per-file spec_stage, the launch-checkbox ladder and the change cascade in the sibling `lazy-spec.doc-stage-protocol` / `lazy-spec.launch-checkbox-protocol` / `lazy-spec.change-cascade-protocol`, each under a stub here. Which checkbox exists, what a label dispatches and how a cascade is ordered belongs to the type playbooks, applied by `spec.asset-coordinator`.
---
# Asset lifecycle protocol — per-file stages and gates

Asset progression is tracked at two levels that feed each other:

- **Per-file `spec_stage`** on every authored doc whose type is declared with `stages: true` (`lazy-spec.doc-stage-protocol.md` § Applies to). Closed set: `empty | draft | approved | rejected | cancelled | deferred`. The append-only report journals of a release (`code-report.md` / `test-report.md`), and the opt-in `decisions.md` registry, carry no `spec_stage` — they sit outside this whole layer (see `lazy-spec.doc-stage-protocol.md` § Applies to).
- **Flat gates** on the status folder-note — the asset's overall progress: a design-only note (every type but `release`) carries `spec_design_done`, `spec_released` and `spec_cancelled`; a `release` note carries the six ladder gates through `S0..S6` and `spec_cancelled` (`lazy-spec.gate-rules.md` § 1).

**Who decides, who executes.** `spec.asset-coordinator` (agent + expert record, reasoning from its playbooks) is the SOLE judge of every sequencing decision this protocol used to hardcode — which sibling doc to promote, which gate's precondition currently holds, which launch checkbox to hang or dispatch, whether and how a change cascades. It acts only through a small set of primitives that remain script-level and unconditional on call: `lazy-spec.set-stage` (per-file stage), `lazy-spec.flip-gate` (gate booleans — no sequencing precondition of its own; its refusals are `lazy-spec.flip-gate-refusals.md`), `lazy-spec.gate-tick`'s worker (a pure poller now, no decisions), and the `note-set-key` / `note-check` verbs (`${CLAUDE_PLUGIN_ROOT}/skills/lazy-spec.audit/SKILL.md`'s sibling primitives, documented in `${CLAUDE_PLUGIN_ROOT}/bin/note_ops.py`). Anything below that reads like a rule the SYSTEM enforces is, since the coordinator's arrival, a rule the COORDINATOR follows, declared by the asset's type playbook (`asset_types.<name>.playbook`) — marked "playbook, not code" wherever the distinction matters. The shapes (frontmatter keys, callout formats, the launch-marker record) are still exact contracts; the workflow that decides when to apply them lives in the playbooks, never here.

## Part 1 — Per-file `spec_stage` (authored docs)

**Moved out — read `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.doc-stage-protocol.md`** for the per-file stage layer: the `spec_stage` frontmatter and its `spec/<stage>` mirror tag, the closed six-value set (`empty | draft | approved | rejected | cancelled | deferred`), which document types carry a stage (§ Applies to), the mapping to lazycortex-review flags, the transitions (§ Transitions — the asset cancel and un-cancel, parking, the moves that lower an approved document), and `lazy-spec.set-stage` as the single mutator (§ The single mutator), through which the coordinator's stage promotion also runs.

## Part 2 — Gates (asset progression)

### Frontmatter

The status folder-note carries the asset's recorded type and its gate booleans; which gates each note carries is `lazy-spec.gate-rules.md` § 1. A design-only note:

```yaml
spec_asset_type: feature                       # the asset's type; `unknown` is the sentinel, never a guess
spec_design_done: false
spec_released: false
spec_cancelled: false
spec_state: draft                              # derived; the coordinator's, read by the iconize registry
```

A `release` note carries its gates plus `spec_version` and `spec_includes` (`lazy-spec.status-note-protocol.md` Part 4), the build record the coordinator writes through `note-set-key` — `spec_build`, `spec_build_at`, `spec_impl_build`, `spec_impl_build_at`, `spec_test_dispatched_at`, `spec_build_job`, `spec_test_job`, `spec_rebuild_owed`, `spec_retest_owed`, `spec_build_continued` (the number of the build that was continued once by itself, because its report was silent about tasks of the plan), every moment ISO 8601 UTC `YYYY-MM-DDTHH:MM:SSZ` — and the keys `release-version` writes beside `spec_version`: `spec_version_pinned`, true once the operator set the whole version (`--set`), and, in a product whose `release.version_scheme` is `delta`, `spec_version_base`, the version the release builds on.

There is no `gates:` dict, no `stage:` on the folder-note, no `awaits_human:`, and no `## Workflow` section — these keys are the entire model.

**`spec_state` is derived, not recorded.** It is the one key here no gate or row reasons with: the coordinator writes it on the same wake that rebuilds `# Status brief`, and it has two consumers — the iconize registry, which paints the asset folder from it, and the container counters `summary_render` writes on a product or group folder-note (`lazy-spec.layout-protocol.md`, "The container tallies read `spec_state`"). Besides the coordinator, four writers paint it: `lazy-spec.sync-with-code` writes `done` on an asset whose code implements it in full, in the run's own commit; `release-scaffold` paints the members it includes `in-release`, `release-close` paints the members it releases `done` and those it leaves `awaiting-release`, and the cancel and the un-cancel of a release repaint its members `awaiting-release` and `in-release`; each repainted member's `release-member` wake then lets its coordinator write the value again. Legal values are `draft`, `in-review`, `implementation`, `testing`, `deferred`, `waits-operator`, `awaiting-release`, `in-release`, `done` (`spec_keys.py::AssetState`); `spec_halted` and `spec_cancelled` paint over it from their own keys rather than taking a value of their own. Two of the values are not derivable from this note at all — `in-review` lives as `review_active` on a sibling document, and `implementation` / `testing` track a job in the gitignored runtime sidecar — which is why the key exists instead of a matcher computing the state itself. A plain gate flip never writes it as a side effect.

**`spec_asset_type` is a recorded fact, not an inference.** It names one type declared under `products[<key>].asset_types` (over the shipped defaults in `references/lazy-spec.asset-types.json`), and it is what resolves the asset's type playbook. The sentinel `unknown` — and an absent key, which reads the same — means the type has not been determined yet; nothing downstream guesses it. The asset's FOLDER is a place, not a fact: where the operator filed the thing takes no part in resolving what it is, and a legally-typed asset may sit anywhere in the catalog, nested inside another asset included.

**The asset's boundary is its status folder-note** — the folder whose folder-note carries `spec_role: status`. A nested asset is its own asset with its own status note and its own gates, never a part of the asset it sits inside.

**The note carries no build fact.** Nothing on a status note, and nothing on its asset type, says who builds the asset: `spec_asset_type` chooses the type playbook and the start document only. An asset is part of its product and is built inside the release that ships it, by the product's release implementer with the product's specialists; every type but `release` is design-only and runs no build of its own.

**Cross-asset tokens are paths relative to the product's `spec_path`.** A `spec_targets` token (`lazy-spec.change-cascade-protocol.md`) is a path from `spec_path` down to the asset's own folder, so every asset is addressed by its full path from `spec_path`; for an asset sitting at the product root that path is its bare slug, and never a folder it does not actually sit under.

### Linear map S0..S6

The ladder order and the gate-precedence rule are `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.gate-rules.md` § 2.

### Gate readiness

What closes each asset gate, when it goes back off and who writes it is `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.gate-rules.md` § 3.

### Derived vs human-signal gates

Which gates are derived and which wait for an operator signal is `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.gate-rules.md` § 4.

### Cancel and un-cancel

While `spec_cancelled` is true no other gate moves (`lazy-spec.flip-gate-refusals.md`). The cancel, `flip-gate <asset> spec_cancelled`, sets the flag, stops the review of the asset's documents, moves its staged documents to `cancelled`, marking each with the stage it had and stripping its `#status/<state>` callout through the review plugin's `strip-status` verb (no commit) (`lazy-spec.doc-stage-protocol.md` § Transitions), clears the note's `pending_wake`, and cancels the asset's running job last, recording it as `last_job` with `outcome: cancelled`, `unlanded: true` and `retired_by_cancel: true`, in one commit; a refused cancel writes nothing (`lazy-spec.flip-gate-refusals.md`). A cancel refused or crashed after it has killed the job leaves `active_job` null, that job recorded as `last_job` with `outcome: cancelled`, raises `pending_wake: job-done`, and names it as `killed_job` in the result. `spec_cancelled` is written only through this verb; a cancel or un-cancel made by hand is finished by one `flip-gate` call in the direction of the hand edit, the flag left as it is (`lazy-spec.flip-gate-refusals.md`). On an old catalog, an asset cancelled before the cancel took its documents with it keeps them at their old stages; the `cancel-sweep` verb (migration step `010`) applies the cancel to them, the flag left as it is, and goes on past an asset it cannot sweep: an asset the cancel refused is listed under `refused`, its entry carrying the cancel's per-document `refused` list, and the run exits 1; an asset whose sweep failed is listed under `failed` with its error, and the run exits 2. The un-cancel, `flip-gate <asset> spec_cancelled --off`, clears the flag, returns only the marked documents to the stage each had — `empty`, `deferred` and `rejected` as they were, `draft` and `approved` to `draft`, an `approved` one with its review opened at the writer round — resumes only the marked reviews (`lazy-spec.doc-stage-protocol.md` § Transitions), turns off every derived gate whose document it took out of `approved` — on a release, a `code-plan.md` taken out of `approved` turns off `spec_plan_done`, `spec_develop_done`, `spec_tests_passing` and `spec_built`, a `test-plan.md` alone `spec_tests_passing` and `spec_built` — and on a release sets `spec_rebuild_owed` for a `Build` job and `spec_retest_owed` for a `Test` job only when it is the job this cancel retired — a `last_job` carrying `retired_by_cancel: true` and `unlanded: true` whose `job_id` equals the release's `spec_build_job` or `spec_test_job` — and drops that stamp; an earlier unlanded failure (a refused landing, a dead job) carries no stamp and keeps waiting for the operator's `Rebuild` or `Test` tick, in one commit, then wakes the asset's own coordinator; a refused un-cancel writes nothing (`lazy-spec.flip-gate-refusals.md`), and the asset then follows its normal path. A cancelled bug or change moves to `cancelled/` and an un-cancelled one back; the result then carries the new folder as `moved_to` (`lazy-spec.layout-protocol.md` Part 1, "A finished bug or change leaves the ones in work").

### The single mutation channel — `lazy-spec.flip-gate`

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-specs/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-specs/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

`bin/flip_gate.py` (driven by the `/lazy-spec.flip-gate` skill, and called directly by `spec.asset-coordinator` through the `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> flip-gate` CLI verb) is the writer every gate flip goes through. Three other writers touch gate keys, none of them a flip:

- `release-close` writes `spec_released` and its moment on the release and on each member it releases.
- `note-set-key` accepts every gate key on any note and checks none of the refusals of `lazy-spec.flip-gate-refusals.md`; it serves a structural repair only, never an ordinary flip.
- `migrate-readiness` rewrites `spec_built` and `spec_released` when it moves a note off the retired `spec_draft` key.

The flip is unconditional on call:

1. Reads the folder-note frontmatter.
2. Refuses, before anything is written, with one of the reasons of `lazy-spec.flip-gate-refusals.md` — no sequencing precondition check.
3. Rewrites the gate boolean in frontmatter.
4. Writes `spec_<gate>_at` (an unquoted ISO 8601 UTC datetime) beside a gate turning true and removes it when the gate turns false. Nothing is written to `# Gates` or `# History`; the reason (`--reason`, prefixed `auto:` under `--auto`) is recorded in the run log only.
5. **Atomic git commit of the folder-note edit** under `lazy-spec.flip-gate@bot.invalid` (subject `lazy-spec.flip-gate: <gate> → <true|false> on <asset>`). Without this commit the daemon's next iteration trips its dirty-tree-skip guard and silently halts every routine on the asset. Defensive skip when the asset is not inside a git repository (test-fixture path) — the file write remains but the commit step is no-op. `--no-commit` leaves the write for the caller to commit; `lazy-spec.sync-with-code` Step 11 uses it.
6. Writes a run log under `.logs/claude/lazy-spec.flip-gate/`.

There is no post-flip cascade anymore — a forward flip of `spec_design_done` does not itself open review on a plan document. Opening that review is now a coordinator decision executed as an ordinary launch-checkbox dispatch (`lazy-spec.launch-checkbox-protocol.md`), ordered by the playbooks, not a side effect wired into the flip primitive.

CLI: `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> flip-gate <asset_dir> <gate> [--off] [--auto] [--reason TEXT] [--no-commit]`, or `flip-gate <asset_dir> --halt <reason>` for a halt (Part 5).

### `flip-gate` refusals

Every refusal reason of `flip-gate`, the cancel and the un-cancel included, is `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.flip-gate-refusals.md`.

### The `gate-tick` md-scan worker — a pure poller, no decisions

`bin/gate_tick.py` is dispatched per matched status folder-note by the `lazy-spec.gate-tick` `md-scan` routine, same as before. It performs exactly two concerns now, both mechanical:

1. **Active-job polling.** An asset whose runtime sidecar tracks an `active_job` has that job bundle's terminal marker (`DONE` / `DEAD` / `CANCELLED`, read file-wise from the `lazycortex-core` job-runtime layout, never imported cross-plugin) checked before anything else. Every marker clears the tracked job and raises `pending_wake: job-done` in its place — both sidecar writes, so that half costs no commit. `DONE` and `CANCELLED` write nothing into the folder-note: the raised flag is the whole wake, and the `lazy-spec.collect` postman dispatches the coordinator on it directly, with no commit behind it. `DEAD` sets `spec_halted: true`, journals the halt, and appends a persistent `[!failure]` callout to `# Gates` — un-halting is a manual operator act, out of scope for this worker. The dead bundle stays unconsumed, and its incident in the core error ledger stays open, while the halt stands. The `lazy-spec.collect` sweep consumes the bundle, which closes the incident, which the note's sidecar row keeps under `dead_jobs`, once the operator lifts the halt, another job of the same label is recorded on the note, the asset is released or cancelled, or the note is gone (`dead_jobs.py`). The coordinator's own tracked job (`coordinator_job`) is polled the same way and retired, never halting the asset; a dead one leaves no line on the note, its incident in the core error ledger being the record, and the next coordinator job of the note that completes consumes the dead bundle and closes it; when its retirement finds a ticked launch row still standing in `# Gates` while no `active_job` is tracked and the note is neither halted nor cancelled, it raises `pending_wake: tick-pending`, which the postman delivers like `job-done` (the `tick-pending` token of `CoordinatorTrigger`). A job that itself ran on `tick-pending` raises none.

**This worker opens no review.** Opening review on any freshly-written document, a job's report included, is a `lazy-review.submit` call made by the coordinator on the `job-done` wake this very pass raises — never a follow-up wired into the poller.
2. **Structural note-check.** `note_ops.note_check`'s violations (an unrecognized or mistyped frontmatter key, a missing or misordered required section) are folded into the tick's own result — read-only; repairing what it finds is the coordinator's job, through its pen and `note-set-key`, never this worker's.

Everything this worker used to decide — sibling-doc stage promotion, gate readiness, the launch-checkbox ladder, downward reconciliation, change-cascade dispatch — is gone from this file entirely; it is `spec.asset-coordinator`'s decision. A no-op tick (no terminal marker yet, note structurally clean) returns `{"action": "noop"}`.

CLI: `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> gate-tick <asset_note> [--today YYYY-MM-DD]`.

## Part 2b — Level gates (catalog root and product root)

The gates of a level note (`spec_role: catalog` or `product`) and what closes each are `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.level-gate-rules.md`.

## Part 3 — Launch checkboxes (operator-triggered dispatch)

**Moved out — read `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.launch-checkbox-protocol.md`** for the wire shape of the checkbox layer in `# Gates`: the `spec_halted` key and the runtime `active_job` marker, the open label set, the grouped `[!gate]` callout shape, the review-launch block, the fixed dispatch wire (§ Dispatch — `target_doc`, expert resolution, guidelines context, dedup key, guards), the `Close release` freeze point, and the wake hops between notes. Which labels exist and what a tick dispatches stays the playbooks'.

## Part 4 — Change cascade (`spec_targets`)

**Moved out — read `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.change-cascade-protocol.md`** for the cascade's wire shape: the `spec_targets` / `spec_cascade_done` / `spec_cascade_targets_done` keys on a change asset's status note, the virtual dispatch labels a cascade job rides on, the cascade job's `target_doc` into another asset's folder, and the `MERGE_CONFLICT` halt a reported conflict raises. The order of the cascade's phases belongs to the `change` type's playbook.

## Part 5 — Halt reasons (closed four-item set)

`spec_halted: true` is set exclusively by `flip_gate.halt_asset` / `flip_gate.halt_asset_text` — the single writer, regardless of which component calls it. Every caller passes a `reason` string drawn verbatim from the closed `HaltReason` class in `${CLAUDE_PLUGIN_ROOT}/bin/spec_keys.py`; no caller composes or invents a new phrase. The reason lands byte-for-byte in the `# Gates` callout (`> [!failure] asset halted: <reason>`). The `# History` line repeats it unless the reason names a job: then the line says in plain words which work broke off, and the job id stays in the callout. Reproduced here exactly as the class defines them, in declaration order:

| # | `HaltReason` member | Phrase (verbatim) | Fired by |
|---|---|---|---|
| 1 | `JOB_DIED` | `job {job_id} ({label}) died` (format template, `job_id`/`label` substituted) | `gate_tick.py` (`apply_job_marker`) — an asset's active job bundle carries a `DEAD` terminal marker. |
| 2 | `MERGE_CONFLICT` | `change delta could not be applied cleanly to the feature docs` | `spec.asset-coordinator`, via `flip-gate --halt` — a change-cascade job reports `conflict: true` (`lazy-spec.change-cascade-protocol.md`; `lazy-spec.expert-signals-protocol.md`) folding its delta into a target doc. |
| 3 | `PLAN_DROP_PARTIAL` | `plan drop left the asset half-cleaned` | `enact_decision.py` (`_drop_attached_docs`, Part 6) on an attach drop step failure; `spec.asset-coordinator`, via `flip-gate --halt`, on a cascade's own document-drop failure or a vanished cascade target (`lazy-spec.change-cascade-protocol.md`). |
| 4 | `GATE_PRECEDENCE` | `later gate true while an earlier gate is false` | The operator, by hand — the escalation `lazy-spec.audit` names as the alternative to turning the orphaned later gate back off on a gate-precedence FAIL. |

(The split-repo push-question / import-drift reasons — `DESIGN_DRIFT_ON_PUSH`, `IMPORT_DRIFT`, `NO_PUSH_ACCESS`, `PUSH_UNDELIVERED`, `IMPORTED_EDITED` — were removed with the `push_question.py` / `import_specs.py` channel they served.)

Un-halting (`spec_halted: false`) is always a manual operator edit — no worker ever clears the flag on its own. While `spec_halted: true`, the coordinator's own reasoning hangs no checkbox and dispatches no cascade job, but the gate booleans themselves are left exactly as they were — `spec_halted` silences the automation layers built on top of the gates, never the gates.

## Part 6 — Attach drop (a request attaching with documents to drop)

**Conditional chapter — read `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.attach-drop-playbook.md` when a request's routing resolves to an ATTACH target whose attach line names documents in `drop=`, BEFORE any of them is deleted.** An attach never flips a gate, for any asset type: `spec_design_done` and `spec_released` keep their values — and so do `spec_plan_done`, `spec_develop_done`, `spec_tests_passing` and `spec_built`, which exist on a release note only — and `spec_released` turns off only later, on re-approval of the start document. What the `enact-decision` verb does before seeding the attach delta is delete the documents the attach line's own `drop=` names, so the request does not land on top of in-flight planning work a fresh design change is about to revise. Whether a request attaches at all, rather than spawning a change that names the asset via `targets=`, is the operator's tick on the request's routing `[!question]`; the verb never refuses an attach because of implementation signals. The extracted Part carries the unconditional halted- and cancelled-target refusals, and the ordered steps — cancel the active job, stop review, drop the named documents, seed and reopen review through `start` — each with the halt-and-abort rule that governs a failure at that step. An attach with an empty `drop=` deletes nothing and cancels nothing, and this summary is all this Part contributes.

## A narrated example — design approved → a launch checkbox dispatches

**Moved out — read `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.lifecycle-example.md`** for the end-to-end narration: one asset walked from a review approval through stage promotion, the gate flip, checkbox reconciliation, the operator's tick, dispatch, `job-done`, and the next approve — every link a `spec.asset-coordinator` decision over an unconditional primitive, and every operator arrow a full commit-push-pull round trip. It illustrates the shapes this protocol contracts; nothing normative lives there.
