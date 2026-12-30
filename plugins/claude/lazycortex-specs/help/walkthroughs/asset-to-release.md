---
chapter_type: walkthrough
summary: "Take one spec asset from a blank slate through its approved design to the closing of the product release that carries it."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How the journey flows"
  request: "Sequence diagram showing the lifecycle of one asset: lazy-spec.create-asset scaffolds and authors the asset, lazy-spec.set-stage marks the design approved, lazy-spec.flip-gate closes spec_design_done, the operator ticks Start release, then ticks Build and the release coordinator derives spec_develop_done once the build report is accepted, the operator ticks Test and a release tests the product, lazy-spec.sync-with-code reconciles code reality, and the operator's Close release tick sets the asset's spec_released."
source_skills:
  - lazy-spec.create-asset
  - lazy-spec.set-stage
  - lazy-spec.flip-gate
  - lazy-spec.sync-with-code
source_sha: d675387891318f645dbfcd564820d3d8c2053507
surface_sha: edfa6e36a0cf9e3a67f0e6d5eb4cf423150f589f7d8ba699db48f6d172abfdfa
code_sha: 572d16e9203803262eb664772953085e3d9955f44094bbe23478619b84d597c2
---
# How do I take an asset from creation all the way to release?

This walkthrough is for anyone who has a product registered in the spec system and wants to carry a single asset — a feature, change, or bug — through its complete lifecycle: from a blank scaffold to the closing of a product release that carries it. Four skills divide the work: `lazy-spec.create-asset` builds the scaffold and authors the docs; `lazy-spec.set-stage` records when a doc moves from draft to approved; `lazy-spec.flip-gate` advances the flat readiness gates; and `lazy-spec.sync-with-code` keeps the spec current with code commits and proposes stage corrections grounded in what actually landed. The implementation itself happens in a release of the product, which you move forward with ticks on the folder-notes: `Start release`, `Build`, `Test` and `Close release`.

## Outcome

After completing this journey you have:

- A fully authored spec folder for the asset (`vision.md` approved when you opted into one — the shipped `feature` and `change` types offer it as an opt-in `Write vision` row, and a mandatory vision applies only to a type that declares it — plus `design.md` approved, and the asset's test cases in `test-plan.md` when you chose to write them).
- Both of the asset's gates, `spec_design_done` and `spec_released`, set to `true` in its status folder-note, and the version tag of the release that shipped it.
- Approval moments on the docs and gates (`spec_approved_at`, `spec_<gate>_at`) stamped in frontmatter, plus one commit per step. `lazy-spec.create-asset`, `lazy-spec.set-stage` and `lazy-spec.flip-gate` append no `# History` line to the folder-note — that journal is reserved for the coordinator's own commands, expert-job outcomes, and answered questions. `lazy-spec.sync-with-code` adds a line to a document only when it removes a statement from it, and one to the folder-note only when it marks an asset done (Step 5).
- For a bug or a change, a new place for the folder: once released, it moves to the `released/` folder beside the open ones, such as `bugs/released/<slug>/`.

## What you need

- `lazycortex-specs` installed (`/lazy-spec.install` already run).
- A product registered in `lazy.settings.json[products]` via `/lazy-spec.product-config`.
- For the sync and release phases: the product must have a `source` binding — `source.paths` naming where its code lives in this repository. Releases belong to the outermost product in a chain that declares one.
- For the release phase: a release implementer for that product — the expert who leads every build. `/lazy-spec.product-config` asks about it in its release settings.
- For the release rows: a runtime daemon running in the project, which hangs the rows and acts on your ticks. Without one, `/lazy-spec.drive <note-path>` walks a note by hand.
- The asset type you want to create (`feature`, `change`, `bug`, `content`, `research`, or a type the product declares itself) must be valid for the product — either one of the plugin's shipped types or declared via `/lazy-spec.add-asset-type`. A `research` asset is finished by the approval of its report and never travels in a release.

## The journey

### Step 1 — Create the asset

Run `/lazy-spec.create-asset <product> <asset-type> <slug> [--path <dir>]`, where `<product>` is the compound key for your registered product, `<asset-type>` is `feature`, `change`, `bug`, or an operator-declared type, and `<slug>` is a lowercase-with-hyphens name for this asset. `--path` names the folder under the product root the asset lands in; leave it off and the type's own `default_path` decides. When you name no folder and your request suggests the asset belongs next to something else, the skill asks once where it should land; the answer can be any folder under the product's spec path, including a folder inside another asset.

`lazy-spec.create-asset` opens a wizard (2–5 questions, one at a time) to gather scope, behavior, and edge-case detail for the category. Before scaffolding, it also settles the document set for the type: a mandatory definition document REPLACES the type's own start doc when the type declares one — no shipped type does; only a type you declare with a mandatory vision seeds `vision.md` this way, so its goals are approved before `design.md` even exists — and a multiSelect question offers whichever opt-in documents the type playbook allows (`vision.md` where it is opt-in, e.g. a `feature` or a `change`; `use-cases.md`; `ui-design.md`), each with a one-line description of what it's for. Declining one leaves it available as a later launch checkbox, never a gap. For a `change`, one clarifying question also asks which existing asset(s) it modifies — the answer is recorded as `spec_targets` on the freshly-scaffolded folder-note, and once the change's own design is approved, that design cascades into each named target's own docs. After you answer, it scaffolds the asset folder at `<spec_path>/<slug>/` by default, or at `<spec_path>/<folder>/<slug>/` when the type or the caller named a folder, and authors every doc the resolved set named, each starting at `draft` stage: `vision.md` standing in for the start doc on a mandatory-vision type (only one you declared — `design.md` isn't created yet), or the type's own start doc directly otherwise (`design.md` for a `feature` or a `change`, `bug.md` for a `bug`), plus any opt-in documents you selected. It also fills in the folder-note's `# Summary` précis and commits the folder-note together with everything the scaffold seeded (including a group folder-note when the asset is the first in its folder, and every container note above the asset that the scaffold recounted so the new asset is counted there at once), so the asset enters history whole. Any real decision fork the clarification settled lands in the authored prose as a `[!decision]` callout, ready to transfer into the product's `decisions.md` once you approve the doc it lives in (Step 2 below). Every term from the repository's terms dictionary that appears in the authored prose is written as a link to its term file, and a term the doc introduces is defined once at its first use. The scaffold draws no diagrams of its own — once a doc's prose is settled, ask for one explicitly via `/lazy-diagram.draw` if it needs a picture. The folder-note (`<slug>.md`) is created with its gates (`spec_design_done`, `spec_released`) at `false` and an empty `# History` H1 section — scaffolding and per-file stage seeding are not journaled events, so nothing is appended there yet. `test-plan.md` — the asset's test cases — stays opt-in in a stronger sense: the scaffold never creates it, and a `Write test-plan` row offers it once the design is approved. Plans, code and reports belong to the release (Steps 4–6).

**Verification gate:** confirm the asset folder exists, the doc Step 1 actually seeded carries `spec_stage: draft` — `vision.md` for a type that declares a mandatory vision (`design.md` doesn't exist yet; Step 2 below is what creates it), or the type's own start doc otherwise, which for the shipped `feature`, `change` and `bug` types is `design.md` or `bug.md` — the folder-note's `# Summary` précis is filled in (not a placeholder), and the folder-note lists its gates as `false`.

If the skill refuses naming an unknown product, run `/lazy-spec.product-config` to register it, then re-invoke. If it refuses naming an unknown category, run `/lazy-spec.add-asset-type` to declare it, then re-invoke. A refusal saying the type has no playbook, or declares no start document, means the type's declaration is incomplete: complete it with `/lazy-spec.add-asset-type`, then re-invoke. A refusal saying the target folder already exists means an asset with that slug is already there: pick another slug, or work the existing asset. A released or cancelled bug or change keeps its slug taken, so a new one cannot repeat it: pick another slug, or reopen the finished one. The slugs `released` and `cancelled` are reserved for the folders of finished assets. A refusal naming an invalid `--target` token means a named target was empty or stepped through `.` or `..`: pass each target as `<folder>/<slug>` from the product root.

### Step 2 — Review and approve the design doc

If Step 1 seeded a mandatory `vision.md` in place of the start doc (only a type you declared with a mandatory vision does this), review and approve it first: read `vision.md` and iterate on its prose (the skill authored a first draft; refinement is yours), then run:

```
/lazy-spec.set-stage <vision.md path> approved
```

Approving the vision is what unblocks `design.md` — the playbook holds the design doc back until the vision is approved. If a daemon runs in this project, `spec.asset-coordinator` would ordinarily have seeded `design.md` — at `spec_stage: draft` — the moment it saw the vision approved, through its own launch row; this step is what you'd otherwise wait for. Continue with the rest of this step once `design.md` exists.

For a type with no mandatory vision (every shipped type: `feature`, `change`, `bug`), `design.md` — or the type's own start doc — already exists from Step 1; skip straight to reviewing it below. If you opted into a `vision.md` on such a type anyway, review and approve it the same way, on its own schedule — `vision.md` and `design.md` advance independently, each through its own `set-stage` call, so approving one never forces the other.

`design.md` describes the intended behavior only — it never writes in "not yet supported" or half-built code paths as if they were spec limitations. If a section feels narrower than you expected, that's an explicit scope decision from the wizard answers, not a reflection of what the code currently does.

Read `design.md` and iterate on its prose as needed (the skill authored a first draft; refinement is yours). When the design is ready for implementation, run:

```
/lazy-spec.set-stage <design.md path> approved
```

`lazy-spec.set-stage` rewrites `spec_stage: approved` in the frontmatter, mirrors the `spec/approved` tag in lock-step, and stamps `spec_approved_at: <ISO 8601 UTC datetime>` on `design.md` itself. It writes files and commits nothing of its own: every path it touched (the document, its attachments, the container notes, the decision registries) travels in the commit of whoever called it. A refusal writes nothing and is reported as it stands; never work around it by editing the frontmatter by hand. No history line is written — `# History` journals operator commands, expert-job outcomes, answered questions and halts, one bullet each under `#### YYYY-MM-DD` day headings. It accepts only the closed set `empty | draft | approved | rejected | cancelled | deferred`; anything outside that set is rejected with a clear error, and the retired values `review`, `done` and `wtr` are refused the same way. `deferred` is a special case in that set — it parks a document out of the automation's reach (no gate reads it, nothing edits it further) and has exactly two ways out: `draft` brings it back, `cancelled` abandons it. You won't need it for a straight run through this journey, but if you ever need to shelve `design.md` mid-flight, `/lazy-spec.set-stage <design.md path> deferred` is how; `spec.asset-coordinator` and every gate proposal ignore the doc until you un-park it.

Approving `design.md` carries three side effects along, none of which need a separate step from you (every path they touch rides in the commit of whoever called `lazy-spec.set-stage`):

- **Attachments cascade.** Every markdown attachment of `design.md` picks up `spec_stage: approved` too, attachments of those attachments included. One that is mid-review is skipped, and its own review cycle owns it until that finishes. A document with attachments is a folder named after it, so `design.md` then lives at `design/design.md` with its files beside it.
- **The enclosing container notes refresh.** The enclosing group note (`bugs/bugs.md`), or the product note for an asset sitting at the product root, refreshes its stats: its bucket counts update to reflect the new stage. A plain grouping folder between the asset and the product is transparent to the tally, so every such shelf above the asset is refreshed too, up to and including the product note. Only the catalog root's own note is never refreshed from below.
- **Decisions promote automatically.** If `design.md` carries any `[!decision]` callouts, approving it transfers them into the product's `decisions.md` — each callout in `design.md` becomes a reference link, and a `**Supersedes.**` command on one of them stamps the superseded decision's own file `superseded-by`.

`lazy-spec.set-stage` refuses a few requests rather than guess:

- **Open decision-candidates.** Approving a document that still carries a `[!decision-candidate]` callout is refused with the line number. Fold the callout through the document's review first; never delete it by hand.
- **Attachments.** An attachment (a doc carrying `spec_owner_doc`) mirrors its owner's stage, so set the stage on the owner instead.
- **Parked documents.** A `deferred` document accepts only `draft` or `cancelled`.
- **Cancelling a mandatory document.** `cancelled` is accepted only on a system tech document, a `code-plan` or a `test-plan`. On any other file, `design.md` included, the request is refused with "cancelled not allowed on <file>".
- **A misplaced `--restamp`.** The optional `--restamp` flag is valid only together with `approved`; it rewrites `spec_approved_at` on a document that is already approved (the coordinators use it when a document comes out of a review approved again). With any other stage it is refused.
- **Stage-less types.** A document whose type carries no stage (for example a code report, a test report, or `decisions.md`) has nothing to set.
- **Untyped or undeclared documents.** A document that carries no `spec_doc_type`, or whose type the product's scope does not declare, is refused. Give the document its type (or fix the typo in it) and re-run; a refusal never leaves a half-written stage behind.
- **A cancelled, halted or released owner.** If the decision transfer on approval is refused because the owning asset is cancelled, halted or released, nothing is written and the document keeps its previous stage; the reason is reported as it stands.

**Verification gate:** open `design.md`'s frontmatter and confirm `spec_stage: approved` and a `spec_approved_at` stamp are present.

### Step 3 — Flip the design-done gate

With the design doc approved, `spec_design_done` is ready to advance:

```
/lazy-spec.flip-gate <asset> spec_design_done
```

`lazy-spec.flip-gate` asks one confirmation question (naming the asset and gate, and explaining what the flip signals). On yes, it subprocesses the primitive, which writes `spec_design_done: true` on the folder-note and stamps `spec_design_done_at` beside it, unconditionally — the primitive itself no longer checks whether `design.md` is actually `approved`, so if you jump ahead here, nothing stops you; go back and finish Step 2 first if you skipped it. The flip is refused only for an unknown gate name, a gate the note's own ladder does not carry, opening one of the four middle gates (`spec_plan_done`, `spec_develop_done`, `spec_tests_passing`, `spec_built`) on a design-only asset, or any flip on a cancelled asset (the one exception is un-cancelling it). A flip you regret is walked back with `--off`, then re-checked against what the gate really requires. (If a daemon runs in this project, `spec.asset-coordinator` would ordinarily have flipped this gate on its own the moment it saw `design.md` approved — this step is what you'd otherwise wait for.)

### Step 4 — Start a release, build it and test it

With `spec_design_done` closed, the asset's own ladder is done: it is design-only, and from here it waits for a release. Its folder-note shows it as awaiting a release, and it stands in the delta of the product that owns releases. A `change` joins the delta only after its approved design has been folded into the assets it targets.

**Start the release.** On that product's folder-note the coordinator hangs a `Start release` row while the delta is non-empty and no release is open. Two things also hold the row down, and the product's `# Status brief` names whichever applies:

1. The product's `architecture.md` does not yet cover an approved design in the delta. Tick `Revise architecture` on the product note (or `Write architecture` when the document does not exist) and approve the result. A product that declares it carries no architecture document skips this.
2. The product or an asset in the delta has an open conflict between approved documents. Close it on the note that carries it.

Tick `Start release`: the product coordinator creates `releases/NNNNN/` (for example `releases/00001/`) with a status note of its own, lists your asset among the release's included assets, derives the version, and wakes the release. Your asset now shows as in a release.

The version is composed from the release's own numbers, not from its contents. The second number is the release's number and the third is the number of its last build, so release `00001` reads `0.1.0` before its first build. A product whose version scheme is `delta` follows the content of the release instead. To change the first number or choose the whole version yourself, write it as a line under `# Coordinator commands` on the release note. A version lower than the product's previous one is refused.

**Optional: a release plan.** You can say which assets go into which release, in plain text, in the product's `releases/plan.md`: a section per release under its own heading, or simply a paragraph per release, with the current release on top and later ones below. Both forms are read the same way. A new plan has a template that lays out the sections, and the plan's frontmatter holds only its icon, which is no part of the plan. Name assets in your own words, or describe kinds of them, such as all bugs. You never need links or keys, and your wording is never edited for you. The coordinator reads it after each edit and asks you a question when a line is ambiguous or when no release takes an asset. A release then carries only what the plan puts in it, so an asset planned for a later release waits. A release can also wait for a feature another product has to release first. The `# Release plan` section of `releases/releases.md` shows what each release holds and what it waits for. A product without `plan.md` puts everything that is ready into the next release.

**Build.** Everything about implementation happens on the release's note, never on the asset's. A build needs an approved `code-plan.md`: tick `Write code-plan`, then review and approve the plan. You can waive the plan for all of a product's releases with a line in its `# Coordinator rules`, or for one release by setting its plan to `cancelled`. When the plan is settled, tick `Build`. The product's release implementer builds the whole product as one job, orders material outside its own role from the product's specialists, writes and runs the automated tests, and journals the work in the release's `code-report.md`. When the product names version files, the build writes the release's version into them; `/lazy-spec.product-config` sets those files and the version scheme. If the report of a finished build says nothing about a task of the plan, the build is continued once by itself with the missed tasks.

Before the build reports, it runs every checker of the project over the whole project, in every language, including languages the build did not touch. A checker that reports a finding, fails or cannot run fails the build, even when the finding is in a file the build never opened. Such a build never reaches review, and `# Status brief` names the failure.

A successful build's report goes into review. You decide once: accept it as it is, or have it fixed by your remarks.

**Test.** Once the report is accepted and the build's branch is merged, tick `Test`. The tester runs the product on a local instance that it brings up itself, and records the run in `test-report.md`. If you want a release test plan first, tick `Write test-plan` and approve it before `Test`; a release is tested with or without one. The plugin deploys nothing anywhere.

When something changes while the release is open, such as a re-approved design or a red test run you accepted, the release note hangs `Rebuild` or `Test` again. Nothing is rebuilt or retested without your tick, apart from a run or build you have already asked for and that waits for its plan or was interrupted by a cancel.

You can steer how the build and the test run work with your own rules, written in plain prose. Put them under a `# Build rules` heading (for the build) or a `# Test rules` heading (for the test run) on the product note, on any folder note above the release, or on the release note itself. The releases folder note carries both empty sections from the start, and a migration step adds them to ones created earlier. Every note whose section holds text travels with the job, and the deepest note wins over a shallower one. For rules that apply across the whole vault, the `spec.build_rules` and `spec.test_rules` settings name a document of rules, which sits beneath every note-level section. These rules say how the work is done, such as how many review rounds to run or which findings may stay open. They never say what the product should do, because the spec and the guidelines hold that. `/lazy-spec.audit` warns when a configured rules document does not exist.

The release's gates close on their own as the work lands: `spec_plan_done` once `code-plan.md` is approved or waived; `spec_develop_done` once `code-report.md` is accepted and the build's branch is merged; `spec_tests_passing` once an accepted `test-report.md` shows a green run; and `spec_built` once the tests pass and the branch is merged. A failure you chose to leave to a bug for a later release does not count against the run.

Both journals, `code-report.md` and `test-report.md`, land in the release folder with the same frontmatter every spec document carries: its role and document type, the product tag, pinned wiki topics and the type icon. That is why they show their icon in the vault and appear in tag and topic views. Journals a release wrote before you updated the plugin lack those keys; the migration step that `/lazy-core.setup` runs after an update heals them in place, keeping every key they already carry (review keys included) and leaving the body untouched.

**Verification gate:** the asset's folder-note still carries only `spec_design_done: true` and `spec_released: false`, and the release note under `releases/NNNNN/` lists the asset among its included assets.

### Step 5 — Sync with code after the build

Once the release's build has landed on the default branch, run:

```
/lazy-spec.sync-with-code <product>
```

`lazy-spec.sync-with-code` treats the code as the truth. It walks the commits since the last sync, and brings every authored document in scope in line with what the code now does: `vision.md`, `design.md`, `architecture.md`, `use-cases.md`, `ui-design.md`, the product `tech.md`, and each folder-note's `# Summary` précis. A statement the code made false is rewritten, behavior no document described is written down, and edits are made in place section by section. Design, vision, use-cases and ui-design documents never gain source links or code names; `tech.md` holds the product's technical requirements and infrastructure decisions (stack, platforms, runtime floors, external dependencies, constraints, boundaries). Every statement in it that the code contradicts is reported as drift and rewritten to match the code, and a new stack-level fact the code introduces, such as a new external tool or runtime requirement, is added. A code change that alters no requirement never touches `tech.md`, and the document never turns into a list of functions, verbs or files. Terms from the repository's terms dictionary stay linked to their term files in the prose the sync rewrites. If the product's source tree was moved, the sync follows the move, so commits made under the old location still count toward the window. A document's `# History` records only what was taken out: each statement the sync removes, because the code no longer does it, gets one line naming what was removed and why. A document that was only corrected or added to gets no line. When a rewrite lands under a heading that already carries a diagram, sync redraws that diagram to match; it never draws one where none existed.

Beyond rewrites, the same run creates an asset for a feature-sized code unit no asset covers (every document it creates is born at `spec_stage: draft`, and because its code already exists the run then marks the new asset done), deletes an asset whose code is gone, and marks a recorded decision obsolete when the code abandoned it. Before touching an asset that holds an approved document, it asks once for the whole asset: `update` applies every finding and keeps each document's stage, `leave` skips the asset until a later `--full` run asks again. An asset whose documents state a reviewed target design that the code has not reached yet is asked the same way, once per asset and whatever its stages read: `update` brings the asset in line with the code and marks its design records obsolete, `keep` leaves it untouched and listed in the report as ahead of the code, to be asked again on the next run that finds it. Sync never rewrites a reviewed target design without your `update`. A folder that has authored documents but no status folder-note gets one scaffolded with its gates `false` (asking you for the asset type when the folder does not settle it). The new note gets no `# History` line for that. In the same run the asset gets its verdict like any other: marked done, or kept for a reason. A folder that belongs to a single document gets no status note.

Nothing is committed until you have read the whole diff and said yes; you approve the run as a whole, never edit by edit. The sync proposes no release gate: every release gate except `spec_released` is derived, and the release's coordinator closes it on its own, so the sync never asks you to flip `spec_develop_done` and never invokes `lazy-spec.flip-gate` for a release. If a document's `spec_stage` is plainly wrong against the code (for example a design still `draft` for a feature that has fully shipped), it proposes the correction the same way and applies it through `lazy-spec.set-stage` only on your yes. After the run it executes `/lazy-spec.audit` and reports its findings next to the diff without fixing them. The checkpoint `.state/lazy-spec.sync-<product>.json` is rewritten as part of the same uncommitted change set, so it rides in the commit you approve; a diff you reject is reverted path by path, checkpoint included, so the next sync sees the same window again. A first sync with no checkpoint, or a run with `--full`, compares every document with the current code instead of only what the commit window touched.

Statuses follow the code the same way the text does. After the documents are rewritten and the new assets created, the sync marks done every design-only, not yet released asset whose described behaviour the code implements in full: its documents reach `approved` (a document parked at `deferred` first goes back to `draft`; a `cancelled` one is left alone), `spec_design_done` and `spec_released` close with their `_at` stamps, a line in the folder-note's `# History` records that the code implements the asset, and `spec_state` reads `done`. This creates no release, opens none and sets no version tag — it only records that the code exists. An asset your open release carries is judged too: if the build implemented it in full, it reads released already here, and closing the release then adds the version tag. A bug or change marked done moves to `released/` after you commit the run; the daemon moves it, or you can run the plugin's runtime cleanup. An asset that is only partly implemented (reported as partial, with what is missing) keeps every status it has, and so do a cancelled asset and an asset you answered `leave` for. A `deferred` document does not excuse an asset from being judged.

The run cannot end while an unreleased asset it covered is neither marked done nor kept for a reason, such as partly implemented (with what is missing), no code, left by you, or a refused stage change. Releases, research assets and cancelled assets need no verdict. The report names every kept asset with its reason. This holds for a narrow run on a single asset too, and before any commit of the run, even one you allowed in advance.

All of this stays in the same uncommitted change set you approve with the diff. The normal route for an asset you plan to ship stays the release in Steps 4 and 6, which also gives it a version tag.

**Verification gate:** the release note reads `spec_develop_done: true` — closed by the release's coordinator, not by the sync — and `spec_tests_passing: true` once its test report is accepted.

To sync just this one asset, run `/lazy-spec.sync-with-code <asset>` (a status folder-note path, an asset directory, or `<product> <product-relative-path>`) instead of the bare product key. Asset mode always runs full on that one asset against its owning product's code, reconciles the documents the asset carries and its folder-note précis the same way, and writes no checkpoint. A bug asset is accepted too. Other scopes are the whole tree (no argument, every code-bound product) or a product together with the products nested under it.

Any document a sync run creates from scratch (rather than edits) is written by the sync itself at `spec_stage: draft` (with the matching `spec/draft` tag); the marking described above then approves it, since its code already exists. Documents the run merely edits keep the stage they carry, unless their asset is marked done.

### Step 6 — Close the release

Once `spec_built` closes, a `Close release` row hangs on the release note. It stays down while a rebuild or a repeated test run is owed, or while a version file reads another version than the release. Tick it on its own: ticked together with `Rebuild`, `Test` or a `Review` row, it starts nothing, both boxes are cleared, and `# Status brief` asks for one.

Closing deploys nothing. It stops any review still open in the release folder, marks the release `spec_released: true`, and gives every included asset that was built from its current design `spec_released: true` with its `spec_released_at` stamp and the release's version tag `release/<x-y-z>`. It writes no version file; it only checks that the files the product names read the release's version. All of it lands in one commit. From that commit the release is frozen: any later edit goes into the next release. Each bug and change it released then moves to `released/`, in a commit of its own, and the links to it follow. An asset with a document under review or a job at work stays put until both are over.

Closing ships exactly what was built and tested. An asset whose `design.md` or `ui-design.md` was approved again after the last build gets the version tag but stays unreleased, and waits for the next release. The same happens to an asset whose start document is no longer approved. A cancelled asset is skipped. A refused close leaves nothing behind.

**Verification gate:** your asset's folder-note reads `spec_design_done: true` and `spec_released: true`, each with its `_at` stamp, and carries the release's version tag.

## After you're done

The asset is now released. Its folder-note carries its two `true` gates, each stamped with its `_at` moment, and the tag of the version that shipped it. Apart from the line sync adds when it marks the asset done, no `# History` line on the asset's folder-note accumulated from this journey; the audit trail is those stamps plus the commit each step made along the way.

To revisit the asset, re-approve its `design.md` after a revision: a re-approved start document of a released asset turns its `spec_released` off, and the asset waits for the next release while the released version keeps its tag. A bug or change that loses the mark moves back from `released/` to the ones in work. `/lazy-spec.set-stage <doc> draft` re-opens a doc for editing. A doc parked with `/lazy-spec.set-stage <doc> deferred` comes back the same way — `draft` unparks it, and `cancelled` is its only other exit. Each operation updates the matching stamp and lands in its own commit, so the audit trail stays complete.

To abandon an asset instead of releasing it, run `/lazy-spec.flip-gate <asset> spec_cancelled`. After your confirmation it stops the reviews of the asset's documents, moves its staged documents to `cancelled` and cancels its running job, all in one commit or not at all; every other gate flip on a cancelled asset is refused. A cancelled bug or change then moves to the `cancelled/` folder beside the open ones, and the result names the new place as `moved_to`. `/lazy-spec.flip-gate <asset> spec_cancelled --off` un-cancels it, returning each document to the stage it had, except that an approved one comes back as `draft` with its review open again. A closed release is frozen and cannot be cancelled.

Run `/lazy-spec.audit <product>` periodically to catch drift: missing stage mirrors, stale links, gate inconsistencies, or docs that gained new content without a stage transition.

## How the journey flows

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant operator as Operator
  participant specSkills as lazy-spec skills
  participant asset as Asset
  participant releaseCoordinator as Release coordinator
  participant release as Release

  specSkills->>asset: lazy-spec.create-asset scaffolds and authors the asset
  specSkills->>asset: lazy-spec.set-stage marks the design approved
  specSkills->>asset: lazy-spec.flip-gate closes spec_design_done
  operator->>release: ticks Start release
  operator->>releaseCoordinator: ticks Build
  Note over releaseCoordinator: build report accepted
  releaseCoordinator->>asset: derives spec_develop_done
  operator->>release: ticks Test
  release->>release: tests the product
  specSkills->>asset: lazy-spec.sync-with-code reconciles code reality
  operator->>asset: Close release tick sets spec_released
```
