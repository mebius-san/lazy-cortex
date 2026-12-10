---
name: lazy-spec.gate-rules
description: The one source of the gate rules — which gates each note role carries, the ladder order and gate precedence, what closes each asset and level gate and who writes it, derived versus operator-signal gates, and every `flip-gate` refusal with its verbatim reason.
---
# Gate rules

Every coordinator job carries this file in its input. Playbooks, protocols, skills and agents link here and never restate these rules. No code checks a closing condition: `spec.coordinator` and `spec.catalog-coordinator` apply them, and `lazy-spec.audit` reports a gate that reads true while its condition does not hold. The `flip-gate` mechanics (commit, `spec_<gate>_at` stamp, run log, `--halt`) are `lazy-spec.lifecycle-protocol.md`'s, "The single mutation channel".

## 1. Gates per note role

- **Asset of any type but `release`** (`spec_role: status`): `spec_design_done`, `spec_released`, `spec_cancelled`. The type is design-only; `spec_plan_done`, `spec_develop_done`, `spec_tests_passing` and `spec_built` are absent from the note.
- **`release`** (`spec_role: status`): the six ladder gates `spec_design_done`, `spec_plan_done`, `spec_develop_done`, `spec_tests_passing`, `spec_built`, `spec_released`, and `spec_cancelled`. `spec_design_done` is true from creation.
- **Level note** (`spec_role: catalog` or `product`): `spec_vision_done`, `spec_use_cases_done`, `spec_design_done`, `spec_ui_design_done`, `spec_tech_done`, and `spec_halted`, which is no gate. A level note carries no `spec_cancelled` and no `spec_released`: a level is not abandoned and not shipped.
- **`spec_cancelled`** is the gate that freezes the ladder: while it is true no other gate moves (§ 6).
- **`spec_halted`** blocks no flip. It silences the automation built on the gates, never the gate values (`lazy-spec.lifecycle-protocol.md` Part 5).

## 2. Ladder order and gate precedence

| State | Meaning | True gates |
|---|---|---|
| S0 | new asset | (none) |
| S1 | design done | `spec_design_done` |
| S2 | plan done | + `spec_plan_done` |
| S3 | develop done | + `spec_develop_done` |
| S4 | tests passing | + `spec_tests_passing` |
| S5 | built | + `spec_built` |
| S6 | released | + `spec_released` |

- **A release note** walks the whole ladder. Each gate closes only while the one before it is true.
- **A design-only note** steps from S1 straight to S6.
- **The order is the coordinator's.** `flip-gate` checks no predecessor and lands an out-of-order forward flip silently, with its stamp.
- **Gate precedence.** A later gate true while an earlier one is false on a release note, or a middle key present at all on any other note, is a `lazy-spec.audit` FAIL. The repair turns the orphaned later gate back off, or the operator halts the asset with `HaltReason.GATE_PRECEDENCE`.
- **A cancelled asset** is exempt from precedence: any gate state under `spec_cancelled: true` is sane.
- **Level gates** have no ladder (§ 5).

## 3. When each asset gate closes and who writes it

| Gate | Note | Closes when | Written by |
|---|---|---|---|
| `spec_design_done` | design-only | the type's start document (`start_doc` of the type record: `design.md`, a bug's `bug.md`) reaches `spec_stage: approved` | the coordinator, `flip-gate --auto` |
| `spec_design_done` | release | true from creation | `release-scaffold`, from the template |
| `spec_plan_done` | release | `code-plan.md` is `approved` or `cancelled`, or the owner's `# Coordinator rules` waive the code plan | the coordinator, `flip-gate --auto` |
| `spec_develop_done` | release | `code-report.md` is accepted while it holds the `#### build <spec_impl_build>` entry, and the branch `build-<spec_impl_build>` is merged | the coordinator, `flip-gate --auto` |
| `spec_tests_passing` | release | `test-report.md` is accepted while it holds the current build's entry, and that entry is green; a product whose `# Coordinator rules` waive testing closes it together with `spec_develop_done` | the coordinator, `flip-gate --auto` |
| `spec_built` | release | `spec_tests_passing` is closed and the branch `build-<spec_impl_build>` is merged | the coordinator, `flip-gate --auto` |
| `spec_released` | release, and each member of `spec_includes` the publish releases | the operator's `Publish` tick runs `release-publish`, which also adds the version tag | `release-publish` |
| `spec_released` | `research` | `research.md` reaches `approved` (approved-with-concerns counts); no release, version or tag | the coordinator, `flip-gate --auto` |
| `spec_released` | design-only, in a `spec-only` product | the operator's explicit word, a ticked `[!question]` option or a `# Coordinator commands` entry, once the start document is approved (`lazy-spec.spec-only-playbook.md`) | the coordinator, `flip-gate` |
| `spec_released` | design-only, its code implementing it in full | `lazy-spec.sync-with-code` Step 11 finds the code complete; no release, version or tag, one `# History` line | `flip-gate <asset> spec_released --no-commit` |
| `spec_cancelled` | any status note | the operator cancels the asset, or the product coordinator cancels an open release whose every member is cancelled or released (`lazy-spec.catalog-playbook.md` § 5) | `flip-gate <asset> spec_cancelled` |

- **An accepted report** has `review_result` `approved` or `approved-with-concerns` and `review_active` not `true`. A report journal carries no stage, so its verdict is never compared with a build key: `lazy-review.submit` clears an older verdict, and a verdict present after the build's report was submitted belongs to that build.
- **A `test-plan.md` present in the release folder** keeps `spec_tests_passing` down until it is `approved` or `cancelled`.
- **A parked document** (`spec_stage: deferred`) closes nothing: it is neither an approval nor an absence.
- **A `code-plan.md` returned to `draft`** keeps every later release gate down, even while an earlier build's report and branch would satisfy them.
- **A condition stops holding**: turn the gate off with `flip-gate --off --auto` on the wake that sees it — a start document back at a stage other than `approved`, a release build reopened.
- **A re-approved start document** of a released asset of any type but `research` — its `spec_approved_at` above the note's `spec_released_at` — turns `spec_released` off; the asset waits for the next release.
- **A re-approved `design.md` of a research asset** leaves the gates and the approved `research.md` as they are.
- **A re-approval** lowers no other gate: a gate another document closed stays closed.
- **`release-publish`** releases members selectively. A cancelled member is skipped. A member whose start document is not `approved`, or whose start document or `ui-design.md` was approved after the release's `spec_impl_build_at`, gets the tag and stays unreleased; such a member reading `spec_design_done: true` is painted `awaiting-release`. `release-publish` refuses a release whose `spec_plan_done`, `spec_develop_done`, `spec_tests_passing` or `spec_built` is not true (`lazy-spec.release-type.md`, "Release and Publish").
- **Stage promotion runs first**: on every wake, `promote-approved` runs before any gate is evaluated, so the gates read the promoted stages.

## 4. Derived and operator-signal gates

- **Derived**: `spec_design_done`, `spec_plan_done`, `spec_develop_done`, `spec_tests_passing`, `spec_built`, and all five level gates. Flip with `flip-gate --auto` the moment the condition holds and `--off --auto` the moment it stops holding; no operator input.
- **Operator signal**: `spec_released`. It needs an operator gesture or an outside fact, per its rows in § 3.
- **Exception**: a research asset's `spec_released` is derived from the approval of `research.md`.
- **`spec_released` is the readiness flag** on every status note: `true` means published and ready for a downstream consumer, absent or `false` means not ready. On a release note `spec_built` means tested and merged, not yet published.
- **No script branches on the kind**: it is the coordinator's and `lazy-spec.audit`'s vocabulary.

## 5. Level gates

- **One document per gate**, loose beside the level note: `spec_vision_done` from `vision.md`, `spec_use_cases_done` from `use-cases.md`, `spec_design_done` from `design.md`, `spec_ui_design_done` from `ui-design.md`, `spec_tech_done` from `tech.md`.
- **All five are derived.** `spec.catalog-coordinator` flips each with `flip-gate --auto` and `--off --auto`; no operator gesture closes one.
- **An absent optional document closes its gate.** `use-cases.md`, `design.md`, `ui-design.md` and `tech.md` are optional: the gate closes when its document is absent or `approved`, and is open only while the document exists at another stage.
- **`vision.md` is mandatory.** `spec_vision_done` closes only on an approved `vision.md`, never on absence.
- **A document leaving `approved`** — freshly seeded or parked — opens its gate: turn it off with `flip-gate --off --auto` on the wake that sees it; it closes again when the review approves the document.
- **No ladder among them.** `vision` gates the launch rows that write the other four documents, never their gate values; any of the other four may close before another or never. `use-cases.md` holding the review of `design.md` on a product root is a hold on a review, never on a gate. No precedence check applies.
- **An undeclared gate.** A level's `# Coordinator rules` may declare that it needs no `use-cases`, `design`, `ui-design` or `tech` document; a `tech.md` or `use-cases.md` at `cancelled` says the same. `use-cases.md` and `ui-design.md` are product-root documents only: on the catalog root their gates read closed on absence. An undeclared gate is never a finding.
- **`architecture.md` and `test-plan.md`** of a level carry no gate.

## 6. `flip-gate` refusals

Source: `bin/flip_gate.py` (`flip_gate`, `_role_refusal`, `_design_only_refusal`) and `bin/asset_uncancel.py` (the module's reason constants); gate sets in `bin/spec_keys.py` (`FLIPPABLE_GATES`, `ROLE_GATES`, `RELEASE_ONLY_GATES`).

- **Any refusal** prints `{"status": "refused", "gate", "reason"}`, exits 1 and writes nothing. Act on the `reason`; never retry the call unchanged.
- **Not a refusal**: a missing note or gate argument (stderr, exit 2); `--halt` (never refused); `spec_halted` (blocks no flip).

A gate flip checks, in this order:

- `unknown gate: <gate>` — the name is none of the eleven: the seven of a status note and the five of a level note, `spec_design_done` shared. Checked before the note is read. Pass a gate the note carries.
- `note role '<role>' carries no gates` — `spec_role` is not `status`, `product` or `catalog`; an empty role reads as `status`. Point the call at a status or level note.
- `gate <gate> is not on the '<role>' ladder` — an asset gate on a level note, or a level gate on a status note. Pass a gate of the note's own role.
- `gate <gate> is not on a design-only ladder` — `spec_plan_done`, `spec_develop_done`, `spec_tests_passing` or `spec_built` turned on on a note whose `spec_asset_type` is not `release`, an untyped note included. Turning one off passes. A design-only asset's code lands through a release.
- `asset is cancelled` — any flip, forward or `--off`, while `spec_cancelled` is true, except the un-cancel `spec_cancelled --off` and a cancel that finishes a cancel made by hand (below). Un-cancel first, then flip.

A cancel (`spec_cancelled`) or un-cancel (`spec_cancelled --off`) checks first:

- `a cancel or un-cancel commits its sweep together and takes no --no-commit` — called with `--no-commit`. Call it without the flag.

A cancel then checks, on a status note not yet cancelled or one whose cancel made by hand left work behind; any other note gets the gate flip's reasons:

- `the release is already published` — a published release is frozen. Changes go into the next release.
- `the release sits in the releases archive` — an archived release is closed history. Changes go into the next release.
- `a review in the asset folder could not be stopped` — `refused` names the first document whose review did not stop. Settle that review (`/lazy-review.status`), then cancel again.
- `the asset's running expert job could not be cancelled` — settle the job (`/lazy-expert.list-jobs`), then cancel again.

An un-cancel checks:

- `asset is not cancelled` — a status note whose `spec_cancelled` is not true and whose documents carry no `spec_cancelled_with_asset` or `spec_review_stopped_with_asset` mark. Nothing to take back; nothing is written and nobody is woken.
- `the release sits in the releases archive` — nothing to restore.
- `another release of the same owner is open` — one release is open per owner at a time. Cancel or publish the open release first.
- the role reasons above, on a note that is not a status note.

A cancel or un-cancel made by hand is finished by the verb, in the same direction as the hand edit; the flag is written only by `flip-gate`, so the repair is that one call and nothing else:

- **A flag raised by hand** — the note reads `spec_cancelled: true` while the cancel's work is left behind: a staged document not at `cancelled`, a review still running, a job still tracked as running, or a pending wake. `flip-gate <asset> spec_cancelled` finishes the cancel in place: it stops the reviews, moves the documents with their `spec_cancelled_with_asset` marks, cancels the job and repaints the release members, all in one commit, without rewriting the flag. It answers `status: flipped`, `value: true`. With nothing left behind it is refused with `asset is cancelled`.
- **A flag lowered by hand** — the note reads `spec_cancelled: false` while documents still carry `spec_cancelled_with_asset` or `spec_review_stopped_with_asset`. `flip-gate <asset> spec_cancelled --off` finishes the un-cancel in place: it returns the documents, resumes the marked reviews and reopens the gates, all in one commit, without rewriting the flag. It wakes as an ordinary un-cancel does and answers `status: flipped`, `value: false`. The release refusals above apply to it as to any un-cancel.

What a refused or failed crossing leaves:

- **A refused cancel** puts the documents it already touched back byte for byte and raises their wakes again; their reviews are not resumed, since they are back as they were.
- **`killed_job`** appears in a refusal only when the cancel had already killed the job and the flip itself was refused afterwards. The review and job refusals never carry it.
- **An exception** in a cancel or un-cancel prints `{"status": "error", "error", "killed_job"?}` and exits 2.

## Characteristic lines

A file other than this one that holds two or more of these lines retells the refusals:

- `unknown gate`
- `carries no gates`
- `is not on the '`
- `is not on a design-only ladder`
- `asset is cancelled`
- `asset is not cancelled`
- `takes no --no-commit`
- `the release is already published`
- `the release sits in the releases archive`
- `a review in the asset folder could not be stopped`
- `the asset's running expert job could not be cancelled`
- `another release of the same owner is open`
