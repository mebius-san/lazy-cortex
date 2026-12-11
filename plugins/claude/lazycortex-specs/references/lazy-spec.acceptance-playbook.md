---
description: The work-result acceptance cycle — a build's report discussed and decided once, `sent-back` and `sent-to-plan`, the test report's continuation, the merge on approval, and the job branch as workspace. Slice of the coordination playbook chapter 8, read on every wake of a release note and before any launch-checkbox dispatch or continuation.
---
# Work-result acceptance cycle — conditional slice of the coordination playbook

Extracted from `lazy-spec.coordination-playbook.md` chapter 8. Read this file on every wake of a release note (`spec_asset_type: release`), and before any launch-checkbox `dispatch-job` or any dispatch of a continuation. Every "Chapter N" below names a chapter of that common playbook; every rule of it holds, and the clauses below add to it. Where `lazy-spec.release-type.md` says more about a release, the release playbook wins on workflow (Chapter 3).

A report entering review — opened by the `submit` call on its writing job's `DONE` (`lazy-spec.job-result-playbook.md`) — is not prose being edited: it is a piece of work being accepted.

## A build's report: discussion, then one decision

- A release's `code-report.md` is discussed with the implementer that built it, inside its review. The review closes with one of the operator's two decisions: accept it as it is, or fix it by the remarks; the path of a fix follows from the writer's `plan_verdict` (`lazy-spec.build-job.md`, "The report under review" and "The acceptance cycle").
- While it is discussed, nothing about the report starts work: a remark, a `[!todo] #review/command` and a ticked `#review/send-back` line are text the implementer answers, never a dispatch.
- The fix reaches the coordinator as a document-transition wake naming `code-report.md`:
  - `review_result: sent-back` — owes a continuation of the same build on its branch read from `build-registry get`; its task is the report's discussion block and ticked lines (`lazy-spec.release-type.md`, "A report sent back").
  - `review_result: sent-to-plan` — owes no continuation, only the plan's rewrite and, once the plan is approved again, `report-reject --to-plan` and the next build (`lazy-spec.release-type.md`, "A report sent to the plan"). Exception: on a release whose plan is waived it is handled exactly as `sent-back`.
  - On a published or cancelled release neither dispatches anything (`lazy-spec.release-type.md`, "A closed release takes no fix").

## The test report's continuation

- A release's `test-report.md` keeps the earlier cycle. The operator leaves comments on it through the ordinary review checkbox conveyor, or rejects it — via the review loop itself or via a `# Coordinator commands` entry: dispatch a continuation job to the SAME tester through the ordinary `dispatch-job`, with the bundle of `job-input <release-note> --label Test --continuation` (`lazy-spec.release-type.md`, "The input comes from one command"), with no `branch` and no `--allow-no-commit` (the tester runs on no branch and commits only its scenarios folder). The comments and the existing report ride in `context`; the tester re-runs the checks the remark touches and extends the report.
- A new `DONE` re-submits the report; the cycle repeats until acceptance.

## Every continuation's bookkeeping

- A continuation of a release's `Build` or `Test`, like every dispatch against the release, is followed by `mark-job` and by `note-set-key` of the job id into `spec_build_job` (a `Build` continuation) or `spec_test_job` (a `Test` one).
- It changes no other build key — no `spec_build`, `spec_build_at`, `spec_impl_build*` or `spec_test_dispatched_at` (`lazy-spec.release-type.md`, "The note records the last build").
- A first `Build` and every build that starts a new number never carry `--allow-no-commit`; a `Test` never does.

## The writer of a report

- No writer of a report fixes the work by editing the report's words: a report is a record of what happened.
- The writer of a `code-report.md` under review is its implementer: in that round it answers in the discussion block and changes neither the work nor the build's entry (`lazy-spec.build-job.md`, "The report under review"). The entry is rewritten only by a continuation, from the work it actually did.
- The main writer of a `test-report.md` never rewrites the report in response to comments: a comment on it means the underlying work needs redoing.

## Approve = end of work on the branch

- Approving the report — for a `code-report.md`, the operator's accept decision, whose finalize removes the discussion block — is the terminal act.
- Flip the gate that report answers for with `flip-gate --auto` once its condition in `lazy-spec.release-gate-rules.md` holds: `code-report.md` answers for `spec_develop_done`, `test-report.md` for `spec_tests_passing`. A test run has no branch: approving `test-report.md` merges nothing.
- For a `code-report.md`, also merge the branch — for a release's build the `branch` of `build-registry get`, recorded as accepted with `build-registry close --outcome accepted`, and followed by `build-registry prune` once the merge succeeded — IF merging is permitted.
- Merging is permitted when the expert's own `merge: auto` operational setting (`lazy-core.expert-runtime-schema.md` § Workspace) holds AND no rule layer in scope — vault doc, product rules, asset rules — overrides it to `ask`.
- Permitted: run the merge yourself via `Bash(git merge <branch>)` against the daemon's base branch, ff or no-ff by what the merge actually resolves to, never forced.
- A merge conflict: never resolve it; ask the operator via `[!question]`.
- `merge: ask` (the default) or no expert setting at all: always ask first, even on a clean merge.
- The runtime never merges — `expert_pump.py` only creates, checks out and restores the branch around a spawn. The merge decision and the `git merge` call belong to the coordinator alone.

## Branch as workspace

- The report's implementation work lives on a job-scoped branch, enforced by the runtime whenever the dispatched expert carries `workspace: branch` (`lazy-core.expert-runtime-schema.md` § Workspace). The developer class is seeded with it (`lazy-spec.install` / `lazy-experts.install`); the tester is not — it runs on no branch and commits only its scenarios folder `trials/<product key>/`.
- An ordinary asset: compute the branch name `spec/<product>/<folder>/<slug>` — slash-separated, the product's compound key as its own segment — from the asset's own token at the FIRST launch-checkbox dispatch, and pass it as the payload's `branch` field. Every continuation dispatch for the same asset passes that identical value back; the runtime's create-or-reuse check makes this idempotent, so never track whether the branch already exists.
- The ordinary asset's name is RECOMPUTED, never persisted: renaming an in-flight asset (moving its folder, changing its slug) silently orphans the branch computed under the old name; no reconciliation exists for this.
- A release: each build has its own branch, recorded by the build registry. Read the name with `build-registry open` for a new build and `build-registry get` for a continuation; never recompute it (`lazy-spec.release-type.md`, "Each build runs on its own branch").
- A build's test run has no branch: the tester commits only its scenarios folder, on the tree it is given.
- What happens to the branch after approve — merge, or something else — is the coordinator's call under the merge rules above, not a fixed script outcome.

## `branch` is a capability; only the coordinator activates it

- `workspace: branch` on the expert entry does not force every job onto a branch: the runtime branches only a dispatch whose payload names `branch`.
- The coordinator is the ONLY caller that writes that field, and only for a launch-checkbox dispatch, a release's `Build` dispatches (`lazy-spec.release-type.md`) and their continuations.
- A release's `Build` payload may also carry `branch_from`, the branch a fresh job branch forks from; the runtime ignores it on a continuation.
- The same developer expert also serves ordinary review rewrites of unrelated documents (`review.coordinator`, an independent operator-facing flow). Those dispatches carry no `branch`, so they run on whatever is checked out, exactly as a `workspace: main` expert would, and are never refused for lacking one.
