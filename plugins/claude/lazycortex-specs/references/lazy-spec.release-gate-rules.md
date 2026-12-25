---
name: lazy-spec.release-gate-rules
description: When each gate of a release note closes and who writes it — `spec_design_done` from creation, then `spec_plan_done`, `spec_develop_done`, `spec_tests_passing` and `spec_built` — with what counts as an accepted report and what holds the later gates down.
---
# Release gate rules

Taken from `lazy-spec.gate-rules.md` § 3: the rows and clauses that only a release note reads. A `spec.asset-coordinator` job woken on a release note carries this file in its input beside `lazy-spec.gate-rules.md`; `spec_released` and `spec_cancelled` of a release close as that file's § 3 says.

| Gate | Note | Closes when | Written by |
|---|---|---|---|
| `spec_design_done` | release | true from creation | `release-scaffold`, from the template |
| `spec_plan_done` | release | `code-plan.md` is `approved` or `cancelled`, or the owner's `# Coordinator rules` waive the code plan | the coordinator, `flip-gate --auto` |
| `spec_develop_done` | release | `code-report.md` is accepted while it holds the `#### build <spec_impl_build>` entry, and the branch `build-<spec_impl_build>` is merged | the coordinator, `flip-gate --auto` |
| `spec_tests_passing` | release | `test-report.md` is accepted while it holds the current build's entry, and the newest run of that entry is green, a known defect aside (below); a repeated run of the same build turns it off at its `Test` tick, and it closes again by that run (`lazy-spec.release-type.md`, Tests, "A repeated run"); a product whose `# Coordinator rules` waive testing closes it together with `spec_develop_done` | the coordinator, `flip-gate --auto` |
| `spec_built` | release | `spec_tests_passing` is closed and the branch `build-<spec_impl_build>` is merged | the coordinator, `flip-gate --auto` |

- **An accepted report** has `review_result` `approved` or `approved-with-concerns` and `review_active` not `true`. A report journal carries no stage, so its verdict is never compared with a build key: `lazy-review.submit` clears an older verdict, and a verdict present after the build's report was submitted belongs to that build.
- **A known defect does not hold `spec_tests_passing`.** A test of the current run — the newest run of the current build's entry (`lazy-spec.test-job.md`, "The runs of a build") — that failed only on defects the release leaves to bugs counts as not red. Its line names each defect in one of two ways (`lazy-spec.test-job.md`): the mark `known defect: [[<bug>]]` for a bug the release already left for later when the run began, and the token `defect: <slug>` for a defect proposed in the run itself. The line counts only when every bug it links is an existing bug asset listed in the release's `spec_deferred`, and every slug it names is the folder of exactly one such bug. The operator's choice to leave a defect to a bug lands in `spec_deferred` once the report that proposed it is accepted, so that choice alone turns the tests of the current run that failed on the defect not red, with no further run and no `Rebuild`. A choice to fix the defect in this release leaves them red. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> known-defects <release-note>` checks every mark and token of the current run; a line it does not count leaves its test red. A test that failed on such a defect and on anything that is no defect left to a bug is red.
- **A `test-plan.md` present in the release folder** keeps `spec_tests_passing` down until it is `approved` or `cancelled`.
- **A `code-plan.md` returned to `draft`** keeps every later release gate down, even while an earlier build's report and branch would satisfy them.
- **`release-publish`** refuses a release whose `spec_plan_done`, `spec_develop_done`, `spec_tests_passing` or `spec_built` is not true, or whose `spec_rebuild_owed` or `spec_retest_owed` is set (`lazy-spec.release-type.md`, "Release and Publish").

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-specs/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-specs/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`: the file carries no exec bit and is not on `PATH`.
