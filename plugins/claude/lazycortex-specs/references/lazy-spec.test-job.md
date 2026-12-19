---
name: lazy-spec.test-job
description: Playbook of the release's testing stage — the checks of the release running on a local instance and their report, planned in the release's opt-in composed `test-plan`, launched by the operator's `Test` tick on the release note once the release's `spec_develop_done` closes, and closing `spec_tests_passing` with a green accepted `test-report`.
---
# The release testing stage — playbook

This is the playbook of the release's own testing stage, named directly by the release type playbook (`lazy-spec.release-type.md`, "Tests"). Its plan is a `test-plan` document, its journal a `test-report`, its job the `Test` job. Everything below is the law of THIS stage and nothing else.

Testing does **not** go into `spec_develop_done`. It owns the release's `spec_tests_passing` in full: nothing else contributes to that gate, and every release is tested, so a release never reads ready because testing was skipped. The one way past it is an explicit waiver, below. The stage has nothing to do with who builds the release — the release implementer and the product's specialists are the build's business. An asset note carries neither gate — testing is the release's business.

**The test waiver.** Every release is tested by default. A product may waive testing, as it may waive any other step, with a line in its `# Coordinator rules`. Then neither `Write test-plan` nor `Test` hangs on the release note, no tester job is dispatched, and the release's `spec_tests_passing` follows the waiver of `lazy-spec.gate-rules.md` § 3.

## What the stage delivers

The deliverable of the stage is **a run of the checks against the release running on a local instance and the report of it**: the tester runs the existing checks through the repository's own runner, plus any check of its own, against the release running on a local instance it brings up itself, and records the outcome in the `test-report` document. Not an opinion on quality and not a code review — verification by execution. The job runs without a `branch`; its output is `test-report.md`, and the one thing it writes into the product repository is the scenarios folder (The scenarios folder, below). Every automated test that lives in the project is written by the release implementer during the build, by the plan (`lazy-spec.build-job.md`, "Unit tests"), and neither this stage's plan nor its report covers that work.

## The plan

The stage has a plan, a `test-plan` document. It is the **release's** plan, `test-plan.md` in the release folder — a composed document, not the test cases of one asset.

- **Who writes it.** A job in the `tester` role; the expert is the main writer of the `test-plan` review class. The tester assembles it from three sources: the product's root `test-plan.md` (doc type `system-test-plan`, the standing test instructions), the included assets' own `test-plan.md` files, which hold their test cases, and the regression of the parts the release changes and of what directly depends on them, chosen from the root plan's menu of parts; `lazycortex-specs:lazy-spec.release-testing-guidelines` sets what the plan covers. The product's `guidelines` for that role plus its wildcard guidelines travel in the payload's `guidelines`, never in the job's `context`; the expert reads them in place. Result is a document of type `test-plan`.
- **Opt-in semantics.** The plan is available, not mandatory. A release may be tested with no composed `test-plan` at all — the test job then reads the included assets' start documents and their test cases, with the root plan in its context (What is dispatched, below). An absent plan is a normal state, not a finding.
- **A cancelled plan counts as absent.** For this stage the release plan stops holding `Test` and `spec_tests_passing` when `test-plan` is absent, `cancelled` or `approved`. A cancelled plan waives the plan, never the testing: the tester works without a release plan, as when none exists, and `spec_tests_passing` still waits for a green accepted report of the current build. Nor does it close planning: `Write test-plan` hangs over a cancelled plan as over an absent one, and its tick seeds a fresh plan that replaces the cancelled file (When it starts, below). This is where the test plan parts ways with `code-plan.md`, where `cancelled` settles the plan and nothing else is owed.

## The test run inside a release

**No `Start testing` row hangs on any asset note.** Testing is a stage of the release, started by the operator's `Test` tick on the release note; the release coordinator never dispatches the tester without it.

**When it starts.** The `Test` row hangs on the release note once the release's `spec_develop_done` is closed — the build's `code-report.md` has been accepted — and the stage's plan no longer holds it (absent, `cancelled`, or `approved`; a present plan not yet approved keeps the row down, and the release's `# Status brief` says so), and the tester is dispatched on the operator's tick of that row. The row waits for no deploy. The tester runs once for every build, and again for the same build on a test reason, which hangs `Test` without a new build number (`lazy-spec.release-type.md`, "Tests" and "A repeated run"). The `Write test-plan` row hangs from the moment the release is open until the `Test` job of the current build is dispatched, while the release has no `test-plan.md`, or has one at `cancelled`, and testing is not waived; after a `Rebuild` it hangs again for each new build, until that build's `Test` is dispatched. Its tick over a `cancelled` plan seeds a fresh plan that replaces the cancelled file (`seed-doc … --doc test-plan.md:test-plan --replace-cancelled`); until that new plan is written the cancelled one still counts as absent, and `Test` may run without one. Testing never runs before the build is accepted.

**What is dispatched.** The role is `tester`; the expert is resolved mechanically as the main writer of the `test-report` review class. The job's source is the release's `test-plan.md` when it exists and is not `cancelled`, else the included assets' start documents and their test cases — a cancelled plan not yet replaced by a fresh one is never the source. The source, this playbook, the journal `test-report.md` when it exists, and `context/known-defects.json`, the bugs the release's `spec_deferred` lists, stand as text in the job's first message and are not read again. The work-journal protocol `lazycortex-experts:lazy-experts.work-journal-job` is named in `protocols` by its name, and the tester reads it by that name. Context is the design material of the release — every file that lies directly in the folder of the product, its root `test-plan.md` among them, and the included assets' folders, whole —, each named by its path and read when the decision at hand touches it. The coordinator takes the whole input from `job-input <release-note> --label Test` (`lazy-spec.release-type.md`, "The input comes from one command"). About the journal: the job returns the whole journal, every earlier entry and run intact plus its new run, placed as "The runs of a build" (below) says. The product's guidelines for the tester's role and its wildcard guidelines travel in the payload's `guidelines`, not in `context`. A member of `spec_includes` cancelled since it was included is left out of both lists (`lazy-spec.release-type.md`, "Tests", step 1). Result is the release's `test-report.md`. The dispatch names no `branch`: the tester works on what is checked out, returns its report and commits only its scenarios folder. A continuation of the run writes `spec_test_job` on the release note, never `spec_test_dispatched_at` (below).

**The test rules.** The payload's `rules` names the paths the coordinator took from `job-rules <release-note> --kind test`, outermost first: the vault-wide document `spec.test_rules` names, then each product note, container note and the release note whose `# Test rules` section holds text. The whole document and each such section are the operator's rules for how this run works, never criteria for the product, which the plan and the guidelines carry; a deeper layer wins over a shallower one and over this protocol's defaults.

**Where it runs.** Always on a local instance of the release the tester brings up inside its own job, as the product's root `test-plan.md` describes it. The run goes through the **product repository's own runner**; a red run is an outcome the job is obliged to record in the report, never a reason to stop quietly.

**The scenarios folder.** The run's scenarios live in the product repository, in `trials/<product key>/`; the product's standing `test-plan.md` names the folder under Mechanisms, and `lazycortex-specs:lazy-spec.release-testing-guidelines` sets its layout.

- A run starts: it runs the existing scenarios first.
- A behaviour the run must check and no scenario covers: the tester writes a new scenario for it.
- A scenario an approved design change broke: the tester updates it.
- A scenario of a behaviour the product no longer has: the tester deletes it.
- A scenario that fails on a product defect: it stays as it is, and the defect goes to the report.
- A scenario works, or is updated or deleted: the tester commits it at once, with an explicit pathspec under `trials/<product key>/`, so a run stopped by the session limit loses nothing and the next run starts from what is committed.
- A file outside `trials/<product key>/` — product code, unit tests, fakes, any document but the report: the tester never writes or commits it.
- Snapshots, `result.json`, temporary folders: they stay in the job's folder and never enter git.
- A run that only reuses scenarios commits nothing, which is why the job runs without a `branch`.

**The run uses the environment it was given.** The tester sets no environment variable — `VIRTUAL_ENV`, `LAZYCORTEX_PLUGIN_DIRS` or any other —, uses no other virtual environment and no other plugin version, and edits no checker configuration; a workaround an earlier entry of the report records is no exception. A check that cannot run because a plugin, a path or a virtual environment cannot be found is recorded as blocked with its error verbatim, never worked around. A settings problem is fixed by the operator or by the plugin.

**The entry is written for the operator.** Each criterion and each check is verified by what the running product does — a test that exercises it, or the command itself —, never by the existence of a test of a given name. Each check is stated in plain words — what it checked and how it ended —, with no bare tool name left unexplained, no internal name of a plan step and no raw command output in place of a result. The entry never records a plugin path, a plugin version or an environment variable. The tester writes the report's prose in the language `resolve-language` returns for `test-report.md` (`lazy-spec.expert-signals-protocol.md`, "Language"). The list of what was not done holds only checks the current plan owed the run; a step the plan no longer contains is not mentioned.

**A defect of a red run.** Each defect a red run finds in code, data or documentation is one `[!asset-proposal]` of the run, `create`, `link` or `reopen` chosen after the catalog-wide search for an existing bug, as for every bug proposal (`lazy-spec.asset-creation-playbook.md`, "Bugs get a three-way choice"). The callout's `product` field names the product whose code carries the defect, and on `link` / `reopen` the product of the existing bug; a defect in another product's code names that product, so the operator sees that the fix comes from outside this one. On `link` / `reopen` the callout carries, right after `target`, a `link` field with the bug's `link` as `bug-candidates` prints it, so the operator opens the existing bug from the report in one click. The callout ends with task lines the tester leaves unticked, in this order:

- under `create`, three: the first means this release fixes the defect right away and no bug asset is made; the second means a bug asset is made and this release fixes it; the third means a bug asset is made for a later release;
- under `link` or `reopen`, two: the first means this release fixes the existing bug; the second means the defect is left to the existing bug.

The tester writes the lines in the language `resolve-language` returns for `test-report.md`; their meaning and order are fixed, their wording is not. The choice is the operator's: the tester never ticks any line and never leaves a defect of a red run without its proposal.

**Each red test names its defects.** A test that failed on a defect proposed in the run carries, on its line of the run, the token `defect: <slug>` for each such defect: `<slug>` is the proposal's `slug` on `create` and the last segment of its `target` on `link` / `reopen`. The token `defect:` stays as written whatever the report's language. It records during the run which test failed on which defect, so the operator's choice under the proposal settles the test with no further run: once the choice leaves the defect to a bug of the release's `spec_deferred`, the test no longer holds `spec_tests_passing` (`lazy-spec.release-gate-rules.md`). A red test that failed on no proposed defect — a blocked check, a failure of the environment — carries no token.

**A known defect.** A defect that a bug of `context/known-defects.json` already describes gets no proposal. A test that failed only on such defects carries, on its line of the run, the mark `known defect: [[<bug>]]` with each bug's `link`, and the token `known defect:` stays as written whatever the report's language. A test that failed on such a defect and on a defect proposed in the run carries the mark and the token of each proposed defect. A test that failed on such a defect and on anything that is no proposed defect carries no mark. What the mark does to `spec_tests_passing` is `lazy-spec.release-gate-rules.md`'s to say.

**The runs of a build.** Each tester run is recorded in `test-report.md` under the `#### build <k>` entry, `<k>` the `spec_build` value its dispatch names, and opens a `##### run <n>` heading of its own, `<n>` one above the highest run number of that entry, `1` for the first. The first run of build `<k>` opens the entry, placed first, right under the document's title. Every later run of the same build — a repeated run (`lazy-spec.release-type.md`, Tests, "A repeated run") or the redo of a continuation — goes first inside the entry, right under its heading. Earlier entries and earlier runs stay below unchanged. The newest run of the current build's entry is the one `spec_tests_passing` reads. An entry an earlier version wrote without `##### run` headings counts as one run.

**The outcome of the run in the frontmatter.** `spec_run_passing` in the frontmatter of `test-report.md` says whether the last run passed, and the report's icon turns red while it reads `false`. Two writers set it, in this order:

- the tester writes it together with its run: `true` when every test is green or carries the mark of a known defect and no `defect:` token, `false` otherwise — a token names a defect that has no choice of the operator yet —, so a red run shows before the report's review ends;
- every `flip-gate` call on the release's `spec_tests_passing`, forward or `--off`, writes the gate's new value into the same key, over the tester's.

The coordinator's value wins, so the report's colour agrees with the gate `Publish` waits for. A report without the key is painted by its review verdict alone. One active job per release at a time: every `Test` dispatch, and every continuation of the run, is followed at once by `mark-job` with the label `Test`. A `Test` dispatch writes `spec_test_job` and `spec_test_dispatched_at` on the release note; a continuation writes `spec_test_job` alone, never `spec_test_dispatched_at`, so the moment keeps naming the run's own dispatch.

## What "done" means

What closes `spec_tests_passing` is `lazy-spec.release-gate-rules.md`: the report accepted by review and the newest run of the current build's entry green, a known defect aside. The tester's report decides both, and nothing else substitutes for either:

- an accepted but red report does not close the gate — it honestly records that tests do not pass, and hangs `Rebuild` on the release note, whose tick starts the implementer's next build;
- a green but unaccepted report does not close the gate — acceptance has not happened yet.

Testing does not contribute to `spec_develop_done` at all: the test run is neither a term of it nor a condition on it.

## Staleness

The source of this stage's report is `test-plan.md` of the release. A plan re-approved after `test-report.md` was accepted moves nothing by itself: the report keeps its stage-less journal form and the release's gates stay as they are. The re-approval hangs `Test` for the same build; on its tick the next run continues the same expert against the re-approved plan, adds its run to the current build's entry and re-submits the journal.

Changes from below reach the plan through `Test` (`lazy-spec.release-type.md`, Tests, "A repeated run"): re-approved test cases of an included feature — its own `test-plan.md` — hang the row, and its tick returns the release's `test-plan.md` to `draft`, turns `spec_tests_passing` and `spec_built` off, and runs the same build again once the plan is approved. A re-approved design reaches further, through `Rebuild`: the tick returns both release plans to `draft` and turns `spec_develop_done`, `spec_tests_passing` and `spec_built` off together.

## The acceptance cycle

Review of a `test-report` is acceptance of the **verification**, not copy-editing of the report's text.

- An operator's remark on the report means "verify again": the tester re-runs the checks the remark touches against the release running on a local instance and extends the report in the review round. Rewriting the report's conclusions without a new run is a way around the cycle, not through it.
- A redo runs as a **continuation to the same expert**, with `test-report.md` named in its `context`. Like the run's own `Test` dispatch it names no `branch` and commits only the scenarios folder: the run is a checking of the running product, and its report is its result.
- The report only grows: every run iteration gets a run of its own, placed as "The runs of a build" says, and the earlier entries and runs stay below it, never rewritten — the history of red runs is precisely what the report exists to keep.
- A red run caused by a defect in code, data or documentation is fixed by the release implementer in the next build, which the `Rebuild` tick starts: the tester presents the failure, it does not repair the build's work.
