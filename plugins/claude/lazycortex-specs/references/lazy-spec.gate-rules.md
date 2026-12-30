---
name: lazy-spec.gate-rules
description: The gate rules every coordinator job carries — which gates each note role carries, the ladder order and gate precedence, what closes each asset gate and who writes it, and derived versus operator-signal gates.
---
# Gate rules

Every coordinator job carries this file in its input; a job woken on a release note also carries `lazy-spec.release-gate-rules.md`, a job woken on a level note `lazy-spec.level-gate-rules.md`. Playbooks, protocols, skills and agents link here and never restate these rules. No code checks a closing condition: `spec.asset-coordinator` and `spec.catalog-coordinator` apply them, and `lazy-spec.audit` reports a gate that reads true while its condition does not hold. The `flip-gate` mechanics (commit, `spec_<gate>_at` stamp, run log, `--halt`) are `lazy-spec.lifecycle-protocol.md`'s, "The single mutation channel".

## 1. Gates per note role

- **Asset of any type but `release`** (`spec_role: status`): `spec_design_done`, `spec_released`, `spec_cancelled`. The type is design-only; `spec_plan_done`, `spec_develop_done`, `spec_tests_passing` and `spec_built` are absent from the note.
- **`release`** (`spec_role: status`): the six ladder gates `spec_design_done`, `spec_plan_done`, `spec_develop_done`, `spec_tests_passing`, `spec_built`, `spec_released`, and `spec_cancelled`. `spec_design_done` is true from creation.
- **Level note** (`spec_role: catalog` or `product`): `spec_vision_done`, `spec_use_cases_done`, `spec_design_done`, `spec_ui_design_done`, `spec_tech_done`, and `spec_halted`, which is no gate. A level note carries no `spec_cancelled` and no `spec_released`: a level is not abandoned and not shipped.
- **`spec_cancelled`** is the gate that freezes the ladder: while it is true no other gate moves (`lazy-spec.flip-gate-refusals.md`).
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
- **Level gates** have no ladder (`lazy-spec.level-gate-rules.md`).

## 3. When each asset gate closes and who writes it

| Gate | Note | Closes when | Written by |
|---|---|---|---|
| `spec_design_done` | design-only | the type's start document (`start_doc` of the type record: `design.md`, a bug's `bug.md`) reaches `spec_stage: approved` | the coordinator, `flip-gate --auto` |
| `spec_released` | release, and each member of `spec_includes` the close releases | the operator's `Close release` tick runs `release-close`, which also adds the version tag | `release-close` |
| `spec_released` | `research` | `research.md` reaches `approved` (approved-with-concerns counts); no release, version or tag | the coordinator, `flip-gate --auto` |
| `spec_released` | design-only, in a `spec-only` product | the operator's explicit word, a ticked `[!question]` option or a `# Coordinator commands` entry, once the start document is approved (`lazy-spec.spec-only-playbook.md`) | the coordinator, `flip-gate` |
| `spec_released` | design-only, its code implementing it in full | `lazy-spec.sync-with-code` Step 11 finds the code complete; no release, version or tag, one `# History` line | `flip-gate <asset> spec_released --no-commit` |
| `spec_cancelled` | any status note | the operator cancels the asset, or the product coordinator cancels an open release whose every member is cancelled or released (`lazy-spec.catalog-playbook.md` § 5) | `flip-gate <asset> spec_cancelled` |

- **A release note's own gates** — `spec_design_done`, `spec_plan_done`, `spec_develop_done`, `spec_tests_passing`, `spec_built` — close by `lazy-spec.release-gate-rules.md`, which a job woken on a release note carries beside this file.
- **A parked document** (`spec_stage: deferred`) closes nothing: it is neither an approval nor an absence.
- **A condition stops holding**: turn the gate off with `flip-gate --off --auto` on the wake that sees it — a start document back at a stage other than `approved`, a release build reopened.
- **A re-approved start document** of a released asset of any type but `research` — its `spec_approved_at` above the note's `spec_released_at` — turns `spec_released` off; the asset waits for the next release.
- **A re-approved `design.md` of a research asset** leaves the gates and the approved `research.md` as they are.
- **A re-approval** lowers no other gate: a gate another document closed stays closed.
- **`release-close`** releases members selectively. A cancelled member is skipped. A member whose start document is not `approved`, or whose start document or `ui-design.md` was approved after the release's `spec_impl_build_at`, gets the tag and stays unreleased; such a member reading `spec_design_done: true` is painted `awaiting-release`.
- **Stage promotion runs first**: on every wake, `promote-approved` runs before any gate is evaluated, so the gates read the promoted stages.

## 4. Derived and operator-signal gates

- **Derived**: `spec_design_done`, `spec_plan_done`, `spec_develop_done`, `spec_tests_passing`, `spec_built`, and all five level gates. Flip with `flip-gate --auto` the moment the condition holds and `--off --auto` the moment it stops holding; no operator input.
- **Operator signal**: `spec_released`. It needs an operator gesture or an outside fact, per its rows in § 3.
- **Exception**: a research asset's `spec_released` is derived from the approval of `research.md`.
- **`spec_released` is the readiness flag** on every status note: `true` means released and ready for a downstream consumer, absent or `false` means not ready. On a release note `spec_built` means the build is tested and merged and the release is not yet closed.
- **No script branches on the kind**: it is the coordinator's and `lazy-spec.audit`'s vocabulary.

## 5. Level gates

Moved to `lazy-spec.level-gate-rules.md`: which document closes each level gate, and why the five keep no ladder. A job woken on a level note carries that file beside this one.

## 6. `flip-gate` refusals

Moved to `lazy-spec.flip-gate-refusals.md`: every refusal with its verbatim reason, and how the verb finishes a cancel or un-cancel made by hand. No job carries that file; read `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.flip-gate-refusals.md` when a `flip-gate` call is refused or fails, and before repairing a cancel or un-cancel made by hand.
