---
chapter_type: troubleshooting
summary: "Common failure modes across lazycortex-specs skills — symptoms, likely causes, and targeted fixes."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-spec.add-asset-type
  - lazy-spec.coverage
  - lazy-spec.create-asset
  - lazy-spec.create-from-code
  - lazy-spec.drive
  - lazy-spec.flip-gate
  - lazy-spec.install
  - lazy-spec.lookup
  - lazy-spec.product-config
  - lazy-spec.record-decision
  - lazy-spec.refresh-sources
  - lazy-spec.resolve-dependency
  - lazy-spec.set-stage
  - lazy-spec.sync-with-code
  - lazy-spec.audit
source_sha: 6d647a5f51881f12a754616b398dba5fac37566c
surface_sha: 19615436178b64629b5a7cc4515a2fc71e7c2e21a5b52701bcfa98326887e563
code_sha: 17bb93b020ff9f9e3f3164aaa36d94ede0d5f4f60509c40ee7e1bec9f945516b
---
# Troubleshooting

In the commands below, `<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file, under the install path that `~/.claude/plugins/installed_plugins.json` records for the plugin. Every verb runs through the interpreter, as shown: the file carries no exec bit and is not on `PATH`.

## `/lazy-spec.install` aborts: plugin not installed

**Symptom**: The install skill aborts immediately, saying `lazycortex-specs@lazycortex` has no entry in `~/.claude/plugins/installed_plugins.json`.

**Likely cause**: The plugin has never been installed on this machine, so the install record holds nothing for it.

**Fix**: Add `"lazycortex-specs@lazycortex": true` to `enabledPlugins` in your `settings.json`, restart Claude Code, then re-run `/lazy-spec.install`.

---

## `/lazy-spec.install` stops with `aborted:vault-root-not-subdir`

**Symptom**: The install run stops at the start with `aborted:vault-root-not-subdir` and writes nothing.

**Likely cause**: The configured spec vault root is `.` (the repository root), an absolute path, or a path that climbs out of the repository through `..`. The spec catalog must live in a sub-directory of the repository.

**Fix**: Move the spec catalog into a sub-directory of the repository (the default is `specs`), point the vault root at that directory, and re-run `/lazy-spec.install`.

---

## `/lazy-spec.install` reports `refreshed` for a routine you already registered

**Symptom**: A repeat install run reports `refreshed` (rather than `unchanged`) for one of the plugin's routines (`lazy-spec.gate-tick`, `lazy-spec.asset-coordinator-watch`, `lazy-spec.asset-coordinator-deletes`, `lazy-spec.release-plan-watch`, `lazy-spec.collect`, or `lazy-spec.runtime-gc`), even though you already ran install before.

**Likely cause**: Re-running `/lazy-spec.install` no longer leaves an existing routine alone — every registration step calls the routine registrar in reconcile mode. Install-managed keys (the routine type, its path mask or `path_filter`, its frontmatter filter, its `command:` worker) are rewritten to the current shipped shape on every run; the keys that are genuinely yours — `interval_sec`, `timeout_sec`, `priority`, `cron`, `branch`, `hooks_enabled`, `ignore_halt`, and a hand-set `group` — are left exactly as they stand. `refreshed` means one of the managed keys had drifted from what the plugin currently ships (an older filter shape, a narrower glob, a stale worker) and reconcile corrected it; `unchanged` means nothing needed correcting. `lazy-spec.collect` is the postman routine that delivers a finished expert job's terminal marker back into the asset's status folder-note.

**Fix**: Nothing to do — a `refreshed` outcome on a managed key is install catching the routine up, not discarding your customization. If you deliberately changed one of the install-managed keys itself (not the operator ones above), that override does not survive reconcile; it is rewritten back to the shipped shape on every run.

---

## `/lazy-spec.install` aborts: `routine <name> already registered`

**Symptom**: An install run aborts partway through, printing `routine <name> already registered` for one of the plugin's routines instead of reporting `registered` / `refreshed` / `unchanged`.

**Likely cause**: The install step that reached this routine called the plain (non-reconcile) registrar instead of passing its `--managed` key list — the plain call refuses outright on a name it already knows, rather than reconciling it. This should not happen on a normal run of the shipped skill; it points at a stale or hand-modified install step.

**Fix**: Re-invoke `/lazy-spec.install` — every shipped step calls the registrar in reconcile mode, so a normal re-run reports `refreshed` or `unchanged` instead of aborting. If the abort persists across re-runs, treat it as a bug in the install skill itself worth reporting rather than something to fix by hand.

---

## A question from the old `spec.coordinator` name gets no reaction after an update

**Symptom**: You answer a coordinator question signed `> — spec.coordinator` and nothing wakes. You may also see a queued job fail, or both the old `lazy-spec.coordinator-watch` / `lazy-spec.coordinator-deletes` routines and the new ones running.

**Likely cause**: The coordinator of assets is now the expert `spec.asset-coordinator`, with the agent `lazy-spec.asset-coordinator`, and its two routines are `lazy-spec.asset-coordinator-watch` and `lazy-spec.asset-coordinator-deletes`. A repository set up earlier still names the old ones in its settings, in the signatures of open questions, and in queued jobs. Re-running `/lazy-spec.install` alone leaves the old entries where they are.

**Fix**: Run `/lazy-core.setup` after updating the plugin, or run `/lazy-core.migrate`. The migration step `034-rename-asset-coordinator` renames the settings keys, signs the open callouts anew, and moves the routine state and job markers. `/lazy-core.migrate` commits each applied step on its own, so read that commit afterwards.

---

## The asset-coordinator rename migration stops on a running job, or reports `not-this-host`

**Symptom**: The migration step `034-rename-asset-coordinator` exits `2` and names a running job. Or it finishes and its `daemon` field reads `not-this-host`.

**Likely cause**: A running job blocks the rename, and nothing is written in that case. `not-this-host` means the daemon runs on another machine, so its state and queued jobs did not move.

**Fix**: For a running job, let the daemon finish it or cancel it with `/lazy-expert.cancel-job`, then run `/lazy-core.migrate` again. For `not-this-host`, push the migration's commit, let the daemon's checkout pull it, then run `/lazy-core.migrate` there.

---

## `/lazy-spec.install` reports `unknown subcommand: ensure-dirs` or `unknown subcommand: move-file`

**Symptom**: An install run stops with `unknown subcommand: ensure-dirs` or `unknown subcommand: move-file`.

**Likely cause**: The installed `lazycortex-core` is older than `lazycortex-specs` and does not carry the verb the install step calls.

**Fix**: Update core with `/plugin update lazycortex-core@lazycortex`, then re-run `/lazy-spec.install`.

---

## `/lazy-spec.install` reports `registered-without-change-gate` for `lazy-spec.gate-tick`

**Symptom**: The install run finishes, but the `lazy-spec.gate-tick` routine is reported as `registered-without-change-gate` rather than `registered`, `refreshed`, or `unchanged`, and install tells you to update `lazycortex-core`.

**Likely cause**: The installed `lazycortex-core` is older than `lazycortex-specs` and does not know the change-gate key the routine ships with, so it rejected the first registration attempt. Install retried without that key. Nothing is lost: without the gate the routine simply scans every live asset status note on every tick instead of skipping unchanged ones.

**Fix**: Update core with `/plugin update lazycortex-core@lazycortex`, then re-run `/lazy-spec.install` so the change gate lands on the routine.

---

## `/lazy-spec.install` reports `settings-unparseable` in Step 6

**Symptom**: The install run reports `settings-unparseable` in Step 6 and does not register the routines.

**Likely cause**: `.claude/lazy.settings.json` is not valid JSON, so install cannot read it.

**Fix**: Repair the JSON syntax error in `.claude/lazy.settings.json` so the file parses again, then re-run `/lazy-spec.install`.

---

## `/lazy-spec.install` refuses to reconcile a routine, asking `merge-shipped` or `keep-local`

**Symptom**: An install run stops on one routine (most often `lazy-spec.asset-coordinator-watch`) with a `RoutineConfigError`-driven question naming a shape conflict, offering `merge-shipped` or `keep-local`.

**Likely cause**: Reconcile can rewrite individual managed keys, but it cannot merge across a genuine shape change — the recorded entry's `type` differs from what's shipped now, or it still carries an older shape (e.g. the `expert:` + `request:` pair where the shipped routine now uses `command:`). That only happens on a checkout whose routine was registered before a later plugin release changed the routine's shape.

**Fix**: Pick `merge-shipped` to unregister the old entry and re-register the shipped shape, carrying your operator keys (schedule, branch, etc.) over from the removed entry — this is the normal choice. Pick `keep-local` only if you deliberately want to keep running the old shape; the conflict question resurfaces on every install run until you resolve it one way or the other. For `lazy-spec.asset-coordinator-watch` you can instead run `/lazy-routine.unregister lazy-spec.asset-coordinator-watch` and re-run `/lazy-spec.install`, which registers the shipped shape fresh.

---

## `/lazy-spec.install` reports `journal-playbook: skipped-no-experts`

**Symptom**: The install run reports `journal-playbook: skipped-no-experts` while seeding the review classes.

**Likely cause**: `lazycortex-experts` is not installed here, so install left the work-journal playbook (`lazy-experts.work-journal-job`) out of the `protocols` of the classes whose document is a record of work: `system-test-plan`, `test-plan`, `code-report`, `test-report` and `bug`. Their writers carry no writing aspect, so without it nothing states how an entry of such a record is worded.

**Fix**: Install `lazycortex-experts`, then re-run `/lazy-spec.install`; a class already on record gains the playbook on that run.

---

## `/lazy-spec.install` reports a failed template sync

**Symptom**: The install run reports a template as `failed`, or the template registry status as `collision` or `error`, with a message. The run goes on with the next step.

**Likely cause**: The release plan template could not be copied into the project's templates or registered there, so a new `releases/plan.md` has no template to start from.

**Fix**: Read the message the run reports, settle what it names, then re-run `/lazy-spec.install`.

---

## A request or upstream command answers that nothing was done

**Symptom**: A routine or a command for requests or for the upstream mirror prints `nothing done, install or update the lazycortex-pilot plugin`. Commands such as `/lazy-spec.create-request` or `/lazy-spec.upstream-run` no longer exist.

**Likely cause**: Requests and the upstream mirror now belong to the `lazycortex-pilot` plugin. A repository set up earlier still names the old commands in its settings, and they only work by handing over to that plugin.

**Fix**: Install or update `lazycortex-pilot`, then run `/lazy-core.setup`. Its commands are `/lazy-pilot.create-request`, `/lazy-pilot.request-classify`, `/lazy-pilot.request-find-candidates` and `/lazy-pilot.upstream-run`. On a repository without that plugin, `/lazy-spec.install` reports `request-attachments: skipped-no-pilot`, which is expected.

---

## The `lazy-spec.request-incoming` routine fails after an update

**Symptom**: The daemon reports a failing `lazy-spec.request-incoming` routine, or the settings still carry `spec.request_incoming_dir` and an empty `requests/.incoming` folder.

**Likely cause**: The plugin no longer takes requests from an incoming folder, so the command that routine runs is gone.

**Fix**: Run `/lazy-core.setup` or `/lazy-core.migrate`. The migration step `036-drop-request-incoming` removes the routine, the setting and the empty folder. A folder that still holds a file is left in place and named in the result. Requests and their archive are not touched.

---

## A document waits for review and no writer ever picks it up

**Symptom**: A seeded or submitted document keeps its Waiting marker, and `/lazy-spec.install` reported fewer review classes than you expected.

**Likely cause**: `/lazy-spec.install` leaves a review class out while the expert that writes that document is not registered. `/lazy-spec.product-config` writes no review class.

**Fix**: Register the missing expert with `/lazy-experts.install`, then re-run `/lazy-spec.install`, which appends the missing class. For a reviewer of one product only, add a `<kind>@<key>` class with `/lazy-review.configure`.

---

## `/lazy-spec.product-config` aborts with `aborted:no-vault-spec`

**Symptom**: Running the wizard in create mode (registering a brand-new product) aborts immediately, saying there is neither a `vision.md` nor a pre-vision `design.md` at the spec content-root.

**Likely cause**: The project-wide vault spec — the content-root `vision.md` that states what the project is, for whom, and what counts as success, the document every product split is a consequence of — hasn't been seeded yet. Registering the first product is gated on that file existing (an older, pre-vision content-root `design.md` with no `vision.md` beside it is also accepted as a legal starting state).

**Fix**: Run `/lazy-spec.install` — its Step 6.9 seeds a draft `vision.md` at the content-root when neither file exists — fill it in, then re-run `/lazy-spec.product-config`.

---

## `/lazy-spec.product-config` does not ask about settings a nested product already has

**Symptom**: You registered a product whose `spec_path` sits inside another product's folder, and the wizard skipped questions it asks for a top-level product (asset types, language, mode), recording them as `inherited`.

**Likely cause**: Products may nest, and the innermost product owns its tree. A `spec_path` under another product's `spec_path` is legal: the wizard resolves the ancestor chain and, for every step whose value the parent already carries, records `inherited` instead of asking. Nothing was skipped by mistake.

**Fix**: If the inherited value is what you want, nothing to do. To give the nested product its own value, re-run `/lazy-spec.product-config` in edit mode on it and declare the value there; an own value wins over the inherited one.

---

## `/lazy-spec.product-config` refuses because the `spec_path` ends in a reserved name

**Symptom**: The wizard rejects the path at Step 2, saying the final path segment collides with a reserved name.

**Likely cause**: The folder leaf of `spec_path` is one of the eight names reserved for the product-root documents themselves: `vision`, `use-cases`, `design`, `ui-design`, `architecture`, `test-plan`, `tech`, `decisions`. The product's folder-note shares that leaf's basename, so it would collide with the like-named document at the product root.

**Fix**: Choose a `spec_path` whose final segment isn't one of those eight names, then re-run `/lazy-spec.product-config`.

---

## `/lazy-spec.product-config` refuses because the product key already exists

**Symptom**: The wizard aborts saying the chosen key is already present in `products`.

**Likely cause**: The product key is an arbitrary string the operator types (lowercase-with-hyphens recommended) — it is not derived from the product's `spec_path` or folder layout — and a product is already registered under that exact key.

**Fix**: If you want to edit the existing product, re-invoke `/lazy-spec.product-config` with that product's key or path — the skill enters edit mode. If you genuinely need a new sibling product, pick a different key.

---

## A release command refuses naming `release.manifest`

**Symptom**: A release is refused with `release.manifest was renamed to release.version_files`, or `/lazy-spec.audit` FAILs the product for it.

**Likely cause**: The single-file setting `release.manifest` became the list `release.version_files`, and every release command refuses a product that still carries the old key.

**Fix**: Run `/lazy-core.setup`. The migration step `037-release-version` renames the setting and keeps a product on its old numbering when the new one would give a lower version.

---

## A release or a build is refused: the version would be below the previous one

**Symptom**: A new release is not created, or a build does not start, with `version <X> would be below the product's previous version <Y>`.

**Likely cause**: A version is composed as `<first number>.<release number>.<build number>` by default, and it never goes down. The previous version is the higher of what the version files and the closed releases state.

**Fix**: Under the default numbering, re-run `/lazy-spec.product-config` in edit mode on the product and answer `delta` to the version numbering question, so the version follows the release's content. Under `delta`, raise the version files that are behind, or set a higher version on the release by a command.

---

## `/lazy-spec.audit` reports `no-version-file`

**Symptom**: An INFO line says a product creates releases but names no `release.version_files`.

**Likely cause**: The version of that product stands in the release note alone, and no build writes it into the product.

**Fix**: If a file of the product states its version, re-run `/lazy-spec.product-config` and tick it at the version files question. Otherwise there is nothing to do.

---

## `/lazy-spec.audit` refuses to check a product

**Symptom**: The audit run stops immediately at Check 0, reporting the product key is not in `lazy.settings.json[products]`.

**Likely cause**: The product key you passed (or resolved from a path) has no registration — it was never created, or the key was mistyped.

**Fix**: Run `/lazy-spec.product-config` to register the product, then re-invoke `/lazy-spec.audit <product>`.

---

## `/lazy-spec.audit` reports a reserved product slug with no fix offered

**Symptom**: Check 0 fails, naming the product folder leaf as `vision`, `use-cases`, `design`, `ui-design`, `architecture`, `test-plan`, `tech`, or `decisions`, and the report names no repair verb for it.

**Likely cause**: The product folder's basename collides with a product-level document of the same name at the product root — a structural naming conflict no verb resolves.

**Fix**: Rename the product's folder (and its `spec_path` entry via `/lazy-spec.product-config` edit mode) to a leaf that isn't `vision`, `use-cases`, `design`, `ui-design`, `architecture`, `test-plan`, `tech`, or `decisions`, then re-run `/lazy-spec.audit`.

---

## `/lazy-spec.audit` FAILs a product's or the catalog root's level note with `unknown-key: spec_doc_type`

**Symptom**: Agent D's `note-check` delegation reports a FAIL naming `unknown-key` on `spec_doc_type` for the product folder-note (`<spec_path>/<leaf>.md`) or the catalog root's own note — even though nothing was hand-edited.

**Likely cause**: An older typing run derived a type from the level note's own `product` / `catalog` role and wrote `spec_doc_type: <role>` onto it — a key no level-note schema has ever declared room for. Only the asset status note and the operator-zone group notes were excluded from typing before this was fixed; a level note slipped through and picked up a stray key that `note-check` now rejects.

**Fix**: Two verbs clear this, and the finding names whichever fits. For the whole catalog in one pass, run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> doctor --apply`, which strips the key off every level note. For a single note, run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> note-drop-key <note_dir> spec_doc_type` directly — the same verb the coordinators reach for to clean up a stray key on their own wake, so a level note under an active coordinator usually self-heals before this audit pass ever reports it. Re-run `/lazy-spec.audit` afterward to confirm the FAIL clears.

---

## `/lazy-spec.audit` runs clean but never fixes anything

**Symptom**: The report lists warnings and errors, but re-checking the product afterward shows nothing changed.

**Likely cause**: `/lazy-spec.audit` is read-only in every invocation — it reports and stops, and it has no apply mode at all. Repair is a separate move you make.

**Fix**: Run the route the report names beside each finding — `/lazy-spec.set-stage` for a stage/tag drift, `/lazy-spec.flip-gate` for a gate (`/lazy-spec.flip-gate <asset> spec_cancelled` for a cancelled asset with documents or reviews left behind), `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> note-set-key` / `note-drop-key` for a frontmatter key, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> doctor --apply` for a missing `spec_doc_type` / `spec_asset_type` / `wiki_pinned_topics` pin, a stage/tag mirror drift, level-note schema drift, a `spec_conflicted` mismatch, or a `journal-frontmatter` finding on a release's build or test journal, `/lazy-spec.sync-with-code` for a stale tech doc, `/lazy-spec.product-config` for a product or repo record, and `doctor --apply` also heals a `state-*` finding (see the entry on those below). `doctor --apply` also handles a `proposal-unmaterialized` finding. Findings with no named verb are hand edits. `/lazy-core.doctor` runs this audit as one of its delegated checks and drives a fix/waive loop over the merged findings if you want one place to work through them.

---

## `/lazy-spec.audit` FAILs an asset with a `state-*` finding

**Symptom**: The report includes a FAIL whose kind starts with `state-`: `state-not-deferred`, `state-deferred-live`, `state-not-in-review`, `state-in-review-idle`, `state-not-done` or `state-done-unreleased`.

**Likely cause**: The asset note's `spec_state` contradicts its documents or gates. For example, every stage-bearing document sits at `deferred` while the state is not `deferred`; the state is `in-review` while no sibling document has `review_active: true` (or the reverse); `spec_released` is true while the state is still an earlier one; or the state is `done` while `spec_released` is not true. A cancelled asset gets none of these six kinds. `spec_state` is never set by hand, so a hand-edited gate or stage is the usual way the two fall out of step.

**Fix**: Run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> doctor --apply`; it queues one coordinator recheck per asset, and the coordinator rewrites `spec_state` from the documents and gates. `recheck-state <asset>` queues one asset by hand. Do not edit `spec_state` yourself. Re-run `/lazy-spec.audit` after the coordinator has woken to confirm the FAIL clears.

---

## A layout or body-shape finding never clears

**Symptom**: You resolved several findings, but a layout or body-shape one (a stray `docs/` subfolder, an old-shape note body, content outside the vault root) is still reported on the next run.

**Likely cause**: No skill and no CLI verb moves or rewrites content that lies outside the vault root, a stray `docs/` subfolder or an old-shape note body. These findings tell you what to move. A folder beside its document and a finished bug or change out of its place are different: each has its own repair below.

**Fix**: Resolve the finding by hand — move the files, rewrite the section — following the instruction the report gives for that specific finding, then re-run `/lazy-spec.audit` to confirm it clears.

---

## `/lazy-spec.audit` FAILs a folder beside a document of its name

**Symptom**: A `folder-beside-document` finding reports a folder `<name>/` lying beside `<name>.md`.

**Likely cause**: A document with further files is now a folder, and the document is that folder's note, `<name>/<name>.md`.

**Fix**: Run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> document-folder <doc>`. It prints the reason when the document has to stay for now, such as an open job or a file already in its place. After an update, `/lazy-core.setup` moves all such documents at once.

---

## A finished bug or change is not where you left it, or the audit reports `asset-place-mismatch`

**Symptom**: A bug or change has left `bugs/<slug>/` or `changes/<slug>/`, or the audit FAILs one whose folder does not match its `spec_released` and `spec_cancelled`.

**Likely cause**: A released one now lies in `released/<slug>/` and a cancelled one in `cancelled/<slug>/` under the same group folder, and a reopened one comes back. Links are rewritten with the move. A mismatch means the move could not be made yet, for example because of an open review or a running job, or has not run.

**Fix**: For a moved asset there is nothing to do. For the finding, run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> runtime-gc`, which also runs daily. If another folder already holds the place, rename either one. For an older repository, run `/lazy-core.setup`.

---

## `/lazy-spec.audit` reports a file above its size limit

**Symptom**: The audit WARNs `oversize`, or FAILs `size-waiver-invalid` or `oversize-unknown`.

**Likely cause**: For `oversize`, a document grew past the limit its type declares. An invalid waiver is a `size-waiver` key with no reason, with no `max_bytes`, or on a document that can be split. `oversize-unknown` means the type's declared limit cannot be read.

**Fix**: A document that can be split into parts needs nothing by hand: the coordinator starts the split when its next review opens. For any other document, put it under review with `/lazy-review.start`, where its author shortens it or says why it cannot be shorter. Remove or complete an invalid waiver, and correct the type declaration named by `oversize-unknown`.

---

## `/lazy-spec.audit` keeps warning that a container folder-note has no `# Coordinator rules` section

**Symptom**: Every audit run reports a WARN naming a container folder-note (e.g. `bugs/bugs.md`) as missing its `# Coordinator rules` section, alongside the same warning for the product folder-note.

**Likely cause**: The rule-chain the coordinator reads before deciding anything on any asset (playbook → vault doc → product note → container notes top-down → asset note) now spans container-level notes too, not just the product root — a container folder-note that has never needed group-wide constraints simply has nothing written yet, which is expected rather than broken.

**Fix**: Nothing is required — this is a WARN, not a FAIL, and an empty section is not owed. If you do want group-scoped constraints for that container, add the empty `# Coordinator rules` section yourself, carrying the `#protected/spec/coordinator-rules` tag the templates use, then author the constraints under it.

---

## `/lazy-spec.audit` reports `vault-spec-missing`

**Symptom**: A doctor run's Check 11 reports `[WARN] vault-spec-missing` — neither the content-root `vision.md` nor a pre-vision `design.md` exists.

**Likely cause**: The catalog was registered before the mandatory-vault-spec contract landed, or `/lazy-spec.install` was never re-run afterward — the content-root `vision.md` that every product split is a consequence of was never seeded. If a content-root `design.md` exists but no `vision.md` sits beside it, doctor reports `[INFO] pre-vision vault` instead — a legal starting state, migrated by hand whenever you're ready, not a WARN.

**Fix**: Re-run `/lazy-spec.install` — its Step 6.9 seeds a draft `vision.md` at the content-root when neither file exists — then fill it in. This is a WARN, not a FAIL: the rest of the catalog keeps working while it's absent.

---

## `/lazy-spec.audit` warns that a rule document was not found

**Symptom**: The report includes a WARN naming one of the settings keys `spec.coordination_rules`, `spec.build_rules` or `spec.test_rules` together with a path, saying the path does not resolve to a file.

**Likely cause**: The key points at a vault-wide rule document that is not in the repository: the file was moved, renamed or never created, or the path is mistyped. The audit looks for the file under the repository root. Until it resolves, the coordinator (for `spec.coordination_rules`), the build (for `spec.build_rules`) or the test run (for `spec.test_rules`) gets no vault-wide rules from it. Nothing else breaks, which is why this is a WARN.

**Fix**: Create the document at the path the finding names, or change that setting so it points at the file that holds the rules, then re-run `/lazy-spec.audit` to confirm the WARN clears. A key you never set is not reported.

---

## A releases note has no `# Build rules` or `# Test rules` section

**Symptom**: You want to write rules for how a release is built or tested, but a product's `releases/releases.md` note has neither a `# Build rules` section nor a `# Test rules` section after its `# Coordinator rules` section.

**Likely cause**: The note was written before these two sections existed. New releases group notes carry both, each with its tag, right after `# Coordinator rules`. The coordinator hands the two sections to the build and test jobs, so an old note without them has nowhere for you to put those rules, and the headings and tags are not yours to type by hand.

**Fix**: Run `/lazy-core.setup` after updating the plugin, or run `/lazy-core.migrate` — both apply the migration step `019-release-rule-sections`, which adds each missing section (a section already there is kept exactly as it is, and nothing else in the note changes). The migration commits the step on its own. To preview the result first, run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-release-rules --check`: exit code 1 means every product's note already carries both sections.

---

## The release-rule-sections migration exits `2` and names a releases note

**Symptom**: The migration step `019-release-rule-sections` (or its `--check` form) exits with code `2` instead of `1`, and standard error names a `releases/releases.md` note.

**Likely cause**: That note cannot be read or written, is not UTF-8 text, or holds a code fence that was opened and never closed above the place the new sections go. Exit `2` is an error under every flag, never a clean result. A note that fails to read refuses the whole run before any note is written; a note that fails to write leaves the notes processed before it already rewritten.

**Fix**: Settle the note the error names — fix its permissions, repair the file's encoding, or close the open code fence — then run the step again (`/lazy-core.migrate`, or the verb named in the previous entry). Notes already rewritten are left as they are, and the re-run adds only what is still missing.

---

## A release plan has no icon

**Symptom**: A product's `releases/plan.md` stands in the file explorer without an icon, while the other documents of the catalog have one.

**Likely cause**: The plan was written before release plans carried an icon.

**Fix**: Run `/lazy-core.setup` after updating the plugin, or run `/lazy-core.migrate`. The migration step `035-release-plan-icon` adds the icon to the frontmatter of every plan that names none and leaves the plan's text as it is. The migration commits the step on its own. If the step exits with code `2`, the catalog or a plan cannot be read; fix what standard error names and run it again.

---

## A release's `code-report.md` or `test-report.md` has no icon and is missing from tag and topic views

**Symptom**: A release's build or test journal shows no icon, or the wrong one, and tag and topic views leave it out. The spec doctor reports a `journal-frontmatter` finding: the journal carries no `spec_role` and lacks the spec frontmatter a fresh seed gives it.

**Likely cause**: The journal was landed by an earlier plugin version, which wrote the job's text as it came. Such a journal has none of the keys every spec document carries: `spec_role`, `spec_doc_type`, the product tag, `wiki_pinned_topics`, `iconize_icon`. Current versions give a landing journal that frontmatter from the start, so only journals already on disk are affected.

**Fix**: Run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> doctor --apply` to heal them with the rest of the catalog, or run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-journals` for the journals alone (add `--dry-run` to preview). The fix keeps every key the journal already has, review keys included, and leaves its body untouched. `/lazy-core.setup` also runs this as a migration step after a plugin update. Re-run `/lazy-spec.audit` to confirm the finding clears.

---

## `/lazy-spec.audit` reports an unfolded decision-candidate in an approved document

**Symptom**: The report includes a FAIL naming a `[!decision-candidate]` callout — ticked or not — still present in a document that is `spec_stage: approved`, or that carries `review_result: approved` / `approved-with-concerns`.

**Likely cause**: The writer round never folded the operator's verdict on the candidate before the document shipped as approved, so the approval carried a live questionnaire forward into the approved text. This check is scoped to living docs — a `[!decision-candidate]` in a tool's report document (`code-report` / `test-report`, or any other declared report type) is a standing to-do, never a finding.

**Fix**: Reopen the document's review at the writer round (`/lazy-review.start`) so the callout is folded into the approved text, then re-run `/lazy-spec.audit` to confirm it clears. Never delete the callout by hand — that hides the debt without resolving it.

---

## `/lazy-spec.audit` warns about an unmaterialized asset proposal in an approved document

**Symptom**: The report includes a WARN `proposal-unmaterialized`: an accepted document still holds an `[!asset-proposal]` callout its coordinator owes an action.

**Likely cause**: The coordinator's materialization after acceptance never ran, or the proposal was added to the document after it was accepted. Until it runs, the proposed asset is never scaffolded and the callout is never replaced with a link.

**Fix**: Run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> doctor --apply`, which wakes the asset's coordinator. A proposal in a system document of a product or of the catalog root is handled on the next wake of its level note; a `# Coordinator commands` line naming the proposal raises that wake.

---

## `/lazy-spec.audit` warns about an unsigned agent callout

**Symptom**: The report includes a WARN naming a file, a line and a callout type (`[!question]`, `[!decision-candidate]`, `[!asset-proposal]`, `[!note]`, `[!info]` or `[!attention]`) that carries no signature.

**Likely cause**: Every one of those callouts must end with a blank `>` line followed by a signature line `> — <expert name>`. A callout without it has no recorded author, so the review loop leaves every move on it to its coordinator's model, and an unsigned question raised by the asset coordinator wakes no one. A `[!todo]` command and every other callout type need no signature and are never reported. Code fences and sections owned by another plugin are not scanned.

**Fix**: Add the author's signature to the callout when you know who wrote it, then re-run `/lazy-spec.audit` to confirm the WARN clears.

---

## `/lazy-spec.audit` FAILs a start document's type

**Symptom**: The report includes a FAIL under "Start document type" naming an asset's `design.md`, most often on a content asset (`spec_asset_type: content`) created before the `content-design` document type existed.

**Likely cause**: The document an asset's type names as its start document must carry that type. A content asset's `design.md` still carries `spec_doc_type: design` from before content assets got their own `content-design` type, so the review loop treats it as an ordinary feature design: the feature-design class reviews it, with the architect as its validator, instead of the content-design class, whose validator is the data writer.

**Fix**: The audit only reports; it names the document and the repair is a hand edit. Set that one frontmatter value, `spec_doc_type`, to `content-design`, then re-run `/lazy-spec.audit` to confirm the FAIL clears.

---

## `/lazy-spec.audit` FAILs a cancelled document

**Symptom**: The report includes a FAIL on an asset's start document (for example `design.md` of a feature, `bug.md` of a bug) carrying `spec_stage: cancelled` while the asset's own note reads `spec_cancelled: false`, or on a product's `architecture.md` carrying `spec_stage: cancelled` at all.

**Likely cause**: An asset is abandoned as a whole, never through the document that defines it alone. A start document is legitimately `cancelled` only together with its asset: when `spec_cancelled` is on, the cancel moves the start document to `cancelled` itself. `/lazy-spec.set-stage` refuses `cancelled` on these documents, so a start document cancelled on its own arrived by a hand edit. A product's `architecture.md` is never cancelled — a level is not cancelled. A `tech` document, an asset's `test-plan.md` and a release's plan documents (`code-plan`, `test-plan`) may legitimately be cancelled.

**Fix**: Move the document out of `cancelled` with `/lazy-spec.set-stage`. If the whole asset is abandoned, cancel it with `/lazy-spec.flip-gate <asset> spec_cancelled`, which carries the documents with it. Then re-run `/lazy-spec.audit`.

---

## `/lazy-spec.audit` FAILs a cancelled asset whose documents or reviews were left behind

**Symptom**: The report includes a FAIL on an asset whose note reads `spec_cancelled: true` while one of its staged documents is not at `cancelled`, or still carries `review_active: true`.

**Likely cause**: The flag was written without the cancel verb. `/lazy-spec.flip-gate <asset> spec_cancelled` is the move that stops the asset's reviews, strips their banners, moves its staged documents to `cancelled`, and cancels its running job in one commit; a hand-set flag skips all of that.

**Fix**: Run `/lazy-spec.flip-gate <asset> spec_cancelled` once. On a note whose flag was already set by hand, that one call finishes the cancel in place without rewriting the flag: it stops the reviews, moves the staged documents to `cancelled` and cancels the running job in one commit. It is not a `doctor --apply` repair. Then re-run `/lazy-spec.audit` to confirm the FAIL clears.

---

## `/lazy-spec.audit` reports a draft document nobody opened for review

**Symptom**: The report includes a FAIL naming a document at `spec_stage: draft` that carries neither `review_active: true` nor a `review_result`.

**Likely cause**: The document was never submitted for review. The one exception the audit makes is a draft whose asset note hangs a `Review <doc>` row in its `# Gates` section — for example a draft an un-cancel just restored — which waits for the next tick and is not a finding.

**Fix**: Submit the document for review (`/lazy-review.submit`, or `/lazy-review.start` when the experts should write it first); the audit only proposes it and never runs it. If the document is meant to wait, park it with `/lazy-spec.set-stage <doc> deferred`.

---

## A content asset's design is never picked up by the `content-design` review class

**Symptom**: A content asset's `design.md` is reviewed by the wrong experts, or a fresh install leaves no review class for content designs.

**Likely cause**: Either the document still carries the old `design` type (see the previous entry), or the `content-design` class was never written to `review.classes` because `/lazy-spec.install` has not been re-run since the type shipped. The class needs a designer and an editor, and its validator is the data writer, so a missing persona also leaves it unassigned.

**Fix**: Register the designer, data writer and editor with `/lazy-experts.install`, then re-run `/lazy-spec.install`, which appends the `content-design` class when no existing entry carries it. Fix any stale `spec_doc_type` the audit reports.

---

## `/lazy-spec.create-asset` refuses naming an unknown product

**Symptom**: The skill prints a refusal naming the product key and suggesting `/lazy-spec.product-config`.

**Likely cause**: The product compound-key you passed has no record in `lazy.settings.json[products]`. The product was never registered, or the key was mistyped.

**Fix**: Run `/lazy-spec.product-config` to register the product, then re-invoke `/lazy-spec.create-asset <product> <type> <slug>`. Verify the compound-key matches exactly what the wizard wrote into config. This applies equally to `/lazy-spec.create-feature`, `/lazy-spec.create-change`, and `/lazy-spec.create-bug` — all three are thin wrappers over `/lazy-spec.create-asset` and refuse the same way.

---

## `/lazy-spec.create-asset` refuses naming an unknown asset type

**Symptom**: The skill rejects the asset type, saying it is neither one of the plugin's shipped declarations nor a key in the product's `asset_types`.

**Likely cause**: You passed a type nothing declares. The shipped set is `feature`, `change`, `bug`, `content`, `research`; anything else must be declared on the product first.

**Fix**: Run `/lazy-spec.add-asset-type <product> <type-name>` to declare the type, then re-invoke `/lazy-spec.create-asset`.

---

## `/lazy-spec.create-asset` ends `refused:logical` with `target folder already exists`

**Symptom**: The skill ends `refused:logical` saying the target folder already exists, and scaffolds nothing.

**Likely cause**: An asset with that slug is already in the product.

**Fix**: Pick another slug, or work the existing asset instead of creating a new one.

---

## `/lazy-spec.create-asset` ends `refused:logical` because of a finished asset or a reserved slug

**Symptom**: The skill ends `refused:logical` with `is taken by a finished asset` or `is reserved for the folder of finished assets`.

**Likely cause**: A released or cancelled bug or change already has that slug, or the slug is `released` or `cancelled`.

**Fix**: Pick another slug. In the first case you can instead reopen the finished one.

---

## `/lazy-spec.create-asset` ends `refused:logical` with `invalid --target token`

**Symptom**: The skill ends `refused:logical` saying the `--target` token is invalid.

**Likely cause**: The `--target` value is empty, has an empty segment, or steps through `.` or `..`.

**Fix**: Pass the target as `<folder>/<slug>` counted from the product root, then re-invoke `/lazy-spec.create-asset`.

---

## `/lazy-spec.create-asset` refuses saying the type has no playbook

**Symptom**: The skill refuses before scaffolding anything, saying the asset type declares neither a `playbook` nor an `alias_of`.

**Likely cause**: The type's declaration under `products[<key>].asset_types` is incomplete — the coordinator would have no law to work an asset of this type under, so the skill refuses to create one rather than leave it stranded.

**Fix**: Complete the declaration via `/lazy-spec.add-asset-type <product> <existing-type-name>` — the wizard resumes at the playbook question — then re-invoke `/lazy-spec.create-asset`.

---

## `/lazy-spec.create-asset` refuses saying the type declares no start document

**Symptom**: The skill refuses, saying the asset type carries no `start_doc` token and there is no default layout to fall back on.

**Likely cause**: The type's declaration under `products[<key>].asset_types` is missing `start_doc` — usually an interrupted `/lazy-spec.add-asset-type` run, or a hand-edited entry.

**Fix**: Re-run `/lazy-spec.add-asset-type <product> <existing-type-name>` and answer the start-document question with a `<file>.md:<doc-type>` pair, then re-invoke `/lazy-spec.create-asset`.

---

## `/lazy-spec.add-asset-type` refuses naming an unknown product

**Symptom**: The skill refuses immediately, naming the product key you passed and pointing at `/lazy-spec.product-config`.

**Likely cause**: The product compound-key has no record in `lazy.settings.json[products]` — the product was never registered, or the key was mistyped.

**Fix**: Run `/lazy-spec.product-config` to register the product, then re-invoke `/lazy-spec.add-asset-type <product> <type-name>`.

---

## `/lazy-spec.add-asset-type` refuses because the type already exists

**Symptom**: The skill rejects the new type name, saying it is already a key in the product's own `asset_types`.

**Likely cause**: A type with that exact name was declared before and carries a `playbook` or an `alias_of` — re-running the skill with the same name does not overwrite it. A declaration that carries neither is not refused: the skill resumes it at the playbook question (see the entry below). Reusing one of the *shipped* names is not a refusal either: that is a per-field override of the shipped type for this product, and the wizard says so plainly before continuing.

**Fix**: Pick a different type name, or edit the existing declaration under `products[<key>].asset_types` directly if you only meant to change its icon, folder, start document, or playbook.

---

## `/lazy-spec.add-asset-type` aborts saying an icon is required

**Symptom**: The wizard aborts after you decline every icon option, saying a type cannot be declared without one.

**Likely cause**: You declined both the iconize suggestion and the emoji fallback without supplying either.

**Fix**: Re-run `/lazy-spec.add-asset-type` and answer the icon question with an iconize icon name or an emoji — nothing is written until an icon is set.

---

## `/lazy-spec.add-asset-type` keeps re-asking for the start document

**Symptom**: The wizard rejects the typed value for the start document and asks the question again instead of continuing.

**Likely cause**: The typed token isn't exactly `<file>.md:<doc-type>` — either it's missing the colon, the left side isn't a `.md` filename, or the doc type on the right isn't declared anywhere the skill can see (neither the plugin's shipped `lazy-spec.doc-types.json` nor the product's own `doc_types`).

**Fix**: Supply a token whose doc type is already declared, or declare the missing doc type on the product first, then answer the question with the corrected `<file>.md:<doc-type>` pair.

---

## The coordinator raises a question saying a newly declared type has no playbook

**Symptom**: After `/lazy-spec.add-asset-type` finishes and an asset of the new type is created, `spec.asset-coordinator` raises a `[!question]` on it saying the type carries no playbook.

**Likely cause**: The declaration got written with neither `playbook` nor `alias_of` set — usually because a prior `/lazy-spec.add-asset-type` run was interrupted between writing the type block and choosing its playbook.

**Fix**: Re-invoke `/lazy-spec.add-asset-type <product> <existing-type-name>` — the wizard resumes at the playbook question and appends the missing field without touching anything already written. The coordinator picks up the fix on the asset's next wake.

---

## `/lazy-spec.create-from-code` refuses an unregistered product or no-ops on a design-only product

**Symptom**: The skill either refuses with "product not registered" or prints "product has no code binding" and stops without writing any files.

**Likely cause**: For the "not registered" case, the product key is not in `products`. For the "design-only" case, the product record exists but has no `source` block naming the paths of its code.

**Fix**: For an unregistered product, run `/lazy-spec.product-config` first. For a design-only product, re-run `/lazy-spec.product-config` in edit mode to add its source paths — the wizard adds the `source.paths` block without clobbering the product's existing `asset_types` declarations or any other field it did not ask about.

---

## `/lazy-spec.record-decision` refuses to record, supersede, obsolete, or promote a decision

**Symptom**: The `decide` primitive refuses with one of: `no such record: D-NNN`, `no such doc`, or `spec_role '<x>' is not a living doc`.

**Likely cause**: The first two are a mismatched target — the id you gave `supersede` or `obsolete` doesn't exist in that file's `## D-NNN` headings, or the path you gave `promote` doesn't exist at all. The third means you pointed `promote` at a document whose role isn't `vision` / `design` / `bug` / `tech` / `architecture` — a plan never promotes (a plan only decomposes decisions already accepted elsewhere) and a report never promotes (it carries decision-candidates, not decisions).

**Fix**: Re-check the id against the file's own headings, or the path itself, for the first two. For the third, put the decision statement in the correct living doc and promote from there — never force a promote against a plan or a report.

---

## `/lazy-spec.record-decision promote` refuses: the owning asset is cancelled, halted, or released

**Symptom**: `promote` refuses unconditionally, naming `spec_cancelled`, `spec_halted`, or `spec_released` as the reason.

**Likely cause**: `promote` checks all three flags before writing anything into the decisions registry — a decision doesn't get promoted out of an asset that is cancelled, currently halted, or already shipped.

**Fix**: Clear the flag first (`/lazy-spec.flip-gate <asset> spec_cancelled --off`, or resolve whatever halted the asset), then re-run `promote`. Nothing forces the transfer — the decision block stays in place, unpromoted, until you do.

---

## `/lazy-spec.record-decision` reports `duplicate: D-NNN`

**Symptom**: The command reports `duplicate: D-NNN` and nothing new appears in the decisions file.

**Likely cause**: This is not a failure — an existing record already carries the same normalized thesis and body as the one you tried to add.

**Fix**: Nothing to fix. If you meant a genuinely different decision, reword it so its thesis is distinguishable from `D-NNN`, then re-run.

---

## I flipped a gate out of order — `/lazy-spec.flip-gate` didn't stop me

**Symptom**: `/lazy-spec.flip-gate <asset> <gate>` succeeded even though the gate's usual precondition (the doc it depends on isn't approved yet, or an earlier gate is still `false`) doesn't actually hold.

**Likely cause**: The primitive no longer checks a gate's readiness before flipping — it performs the mutation unconditionally, refusing only an unknown gate name, a gate the note's own ladder does not carry, opening a middle gate on a design-only note, and any flip on a cancelled asset. Deciding whether a gate is actually ready is `spec.asset-coordinator`'s job when IT calls the primitive (reasoning from `lazy-spec.coordination-playbook.md`); when you call `/lazy-spec.flip-gate` yourself, the interactive confirmation is your own chance to double-check, not a safety net the primitive re-verifies.

**Fix**: Check the readiness table in `lazy-spec.lifecycle-protocol.md` Part 2 for what the gate SHOULD require, then flip it back with `--off` (also unconditional apart from the gate-name, note-ladder and cancelled-asset refusals) if it was flipped prematurely. `spec.asset-coordinator` will re-derive the correct state on its next wake and, for a derived gate (`spec_design_done`, or a release's `spec_plan_done`), may flip it forward again on its own once the actual precondition holds.

---

## `/lazy-spec.flip-gate` refuses with "asset cancelled"

**Symptom**: The gate flip is refused with a message that the asset is cancelled.

**Likely cause**: `spec_cancelled: true` on the asset's status folder-note freezes all gate progression. No flip — on or off — is allowed while an asset is cancelled.

**Fix**: Uncancel the asset by running `/lazy-spec.flip-gate <asset> spec_cancelled --off` if you want to resume it (each document the cancel marked returns to the stage it had; a previously approved one returns to `draft` with its review reopened at the writer round), or leave it cancelled if the work is truly abandoned. After uncancelling, gate flips proceed normally.

---

## `/lazy-spec.flip-gate <asset> spec_cancelled` refuses and writes nothing

**Symptom**: The cancel is refused, saying the asset's running job could not be cancelled or a review in the asset folder could not be stopped.

**Likely cause**: The cancel does everything in one commit or not at all — it stops every review in the asset folder, moves the staged documents to `cancelled`, and cancels the running job last. When one of those steps cannot complete, nothing is left written: reviews already stopped get their bytes back.

**Fix**: Find the job (`/lazy-expert.list-jobs`) or the review (`/lazy-review.status`) the result names, settle it, then cancel again. If the result reports `killed_job`, the running job was already killed before the refusal: the asset has no active job, the job is recorded as cancelled, and the coordinator sees it gone on its next wake.

---

## `/lazy-spec.flip-gate` refuses to cancel or restore a release

**Symptom**: The cancel is refused because the release is already closed, or either direction is refused because the release sits under `releases/archive/`; or the un-cancel is refused because another release of the same owner is open.

**Likely cause**: A closed release is frozen and an archived one is finished history. Only one release is open per product at a time, so a cancelled release cannot be reopened beside another open one.

**Fix**: For a closed or archived release there is nothing to cancel or restore — changes go into the next release. For the open-release conflict, cancel or close the open release first, then un-cancel.

---

## `/lazy-spec.flip-gate` refuses: gate is not on a design-only ladder, or is unknown

**Symptom**: The flip is refused with "gate `<gate>` is not on a design-only ladder", "unknown gate", or "is not on the `<role>` ladder".

**Likely cause**: A middle gate (`spec_plan_done`, `spec_develop_done`, `spec_tests_passing`, `spec_built`) was asked on a note other than a release's. A design-only asset has none of them, because its code lands through a release whose own note carries those gates. Otherwise the gate name is a typo, or belongs to the other ladder (an asset gate on a level note, or a level gate on an asset note).

**Fix**: Pass a gate the note's own ladder carries; for the middle gates, flip them on the release's note.

---

## `/lazy-spec.flip-gate` cannot resolve the asset

**Symptom**: The skill prints a refusal saying the input matches zero or more than one asset.

**Likely cause**: The path or slug you passed is ambiguous — it could map to multiple products or categories — or it does not match any asset folder.

**Fix**: Pass the unambiguous asset directory path (e.g. `Server/products/api/csv-export`).

---

## Ticking `Publish` on a release does nothing

**Symptom**: A release note's `# Gates` still shows a `Publish` row, and ticking it starts nothing.

**Likely cause**: The row that closes a release is now `Close release`. A note that hung the old row before the update keeps it.

**Fix**: Run `/lazy-core.setup` or `/lazy-core.migrate`. The migration step `040-release-close-row` renames the row and keeps its tick, so the coordinator then acts on a ticked one.

---

## `/lazy-spec.drive` refuses to start: a daemon is live

**Symptom**: The skill refuses immediately with `refused-daemon-live`, naming a signal (a running process, the daemon's system unit, or a recent runtime log) that means the runtime daemon could still act on this checkout.

**Likely cause**: `/lazy-spec.drive` drives one asset through its ladder by hand, in the same session, with no daemon in the loop — running it while the daemon is also live risks a job being dispatched twice, once by the daemon and once by the drive session, and the daemon's clean-tree invariant would conflict with the drive session's own uncommitted state.

**Fix**: Stop the daemon, or point it at another checkout with `/lazy-core.daemon-setup` (the skill that owns `daemon.run_here`), before driving by hand. Per the plugin's own contract, going back to daemon mode after a drive session requires the session to close `closed-clean` first — resolve any dirty paths `/lazy-spec.drive` reports at the end of its run before restarting the daemon.

---

## `/lazy-spec.drive`'s dialog loop keeps hitting its 20-iteration ceiling

**Symptom**: The drive loop stops itself after 20 iterations without the ladder settling, and the skill reports this rather than continuing.

**Likely cause**: Either a genuine ladder bug — worth reporting rather than working around — or the asset is caught in a legitimate multi-round cascade that outgrew a single session's patience. The ceiling is a deliberate fixed cap, not a setting to raise.

**Fix**: Re-invoke `/lazy-spec.drive` on the same asset — its resume phase picks up exactly where the loop left off, so a multi-round cascade completes over a couple of re-invocations. If the same asset keeps hitting the ceiling with no progress between runs, that is the ladder bug to report.

---

## `/lazy-spec.drive` reports `no-such-checkbox`, `no-such-question` or `no-such-option`

**Symptom**: A menu pick fails with a gesture result carrying `reason: no-such-checkbox`, `no-such-question` or `no-such-option`.

**Likely cause**: The label or index you picked names nothing on the note any more. The coordinator rewrote the gates section or the question callout after the menu was built.

**Fix**: Rebuild the menu and pick again.

---

## `/lazy-spec.drive` reports `no-such-note`, `no-gates-section` or `no-commands-section`

**Symptom**: A menu pick fails with a gesture result carrying `reason: no-such-note`, `no-gates-section` or `no-commands-section`.

**Likely cause**: The note path is wrong, or the note lacks the section the gesture writes into.

**Fix**: Check the path, or let the coordinator's next wake restore the section, then run the pick again.

---

## `/lazy-spec.drive` aborts: can't find the lazycortex-core CLI

**Symptom**: The skill aborts immediately, saying the `lazycortex-core` CLI cannot be resolved.

**Likely cause**: `lazycortex-core` — the plugin `/lazy-spec.drive` calls to resolve settings and dispatch jobs — could not be found. The skill's first phase exports the session's plugin-directory list, and that list carries the checkout's own plugin sources only when the checkout runs in development mode (`daemon.supervisor.dev_mode` is `true`). Any other checkout gets an empty list, so core is found only through `~/.claude/plugins/installed_plugins.json`. The abort therefore means that file records no `lazycortex-core@lazycortex` entry usable for this project — and, if this is a development checkout, that it is not in development mode — or the first phase's export did not run.

**Fix**: Install or update `lazycortex-core` (`/plugin update lazycortex-core@lazycortex`) so the registry records it. Re-running the skill's first phase alone does not help on a checkout that is not in development mode: it exports nothing for such a checkout, so the install record is the only way core is found. If the checkout is meant to run its own plugin sources, switch it to development mode with `/lazy-core.daemon-setup`, which owns that setting. Then re-invoke `/lazy-spec.drive` on the same asset.

---

## `/lazy-spec.drive` aborts partway through: agent not found

**Symptom**: The drive session gets partway through the ladder, then aborts naming an agent it can't locate for the job it's about to dispatch. The message reads either `agent not found in dev plugin: <ref>` pointing at a plugin source tree, or `agents not found:` pointing at a plugin cache directory.

**Likely cause**: For the first form, the exported dev source directory for that plugin does not carry the agent this job needs. For the second, the installed version of the plugin that should ship that agent predates it — usually because that plugin was updated on another machine or checkout but not the one you're running `/lazy-spec.drive` from.

**Fix**: For the dev-source form, add the agent to that source tree, or drop the stale dev directory from the export. For the cache form, update the plugin that owns the missing agent to its latest published version. Then re-invoke `/lazy-spec.drive` on the same asset — its resume phase picks up exactly where the abort left off.

---

## `/lazy-spec.set-stage` refuses: document carries no `spec_doc_type`

**Symptom**: The skill refuses, saying the target document carries no `spec_doc_type`.

**Likely cause**: Per-file stage now resolves purely from the document's declared type, never from its filename or path — an untyped document (usually predating the type-declaration model, or a hand-created file) has no type key to resolve.

**Fix**: Run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> doc-type backfill` to type every document in the catalog that's missing the key, or add `spec_doc_type` to that one document by hand, then re-invoke `/lazy-spec.set-stage`. If the backfill lists the document under `refused`, see the next entry.

---

## `doc-type backfill` lists a document under `refused`

**Symptom**: The backfill, or the `backfilled` step of `/lazy-spec.install`, ends with `refused: <N>` and names a document's `path` with a `reason`; that document still has no `spec_doc_type`.

**Likely cause**: The backfill types a document from its `spec_role` and from the place it sits in: the content root, a product root, an asset folder (which holds only the roles its asset type holds), or a release folder. A document whose role names no type in that place is deliberately left untouched instead of being typed by guess.

**Fix**: Either move the file to a place its role is legal in, or write its `spec_doc_type` by hand, then re-run the backfill. The report names each refused document and its reason.

---

## `/lazy-spec.set-stage` refuses: type is not declared in this product's scope

**Symptom**: The skill refuses, saying the document's type is not declared in this product's scope — neither the shipped set nor a project-level declaration.

**Likely cause**: The `spec_doc_type` value is a typo, or names a type nobody has declared for this product via `/lazy-spec.add-asset-type`.

**Fix**: Correct the typo, or declare the type under `products[<key>].doc_types` via `/lazy-spec.add-asset-type`, then re-invoke `/lazy-spec.set-stage`.

---

## `/lazy-spec.set-stage` refuses: type carries no `spec_stage`

**Symptom**: The skill refuses, saying the document's type carries no `spec_stage`.

**Likely cause**: The type's declaration exists but is marked `stages: false` — the shipped `code-report`, `test-report`, and `decisions` types (and any project type declaring the same) have no independently-settable stage; their lifecycle is tracked another way.

**Fix**: Nothing to set on that document — its lifecycle isn't per-file-stage-driven. If you expected it to be, check the type's declaration under `products[<key>].doc_types`.

---

## `/lazy-spec.set-stage` refuses: stage isn't in the closed set

**Symptom**: The skill refuses, saying the stage value isn't in the closed set.

**Likely cause**: You passed a stage outside `empty | draft | approved | rejected | cancelled | deferred` — often a leftover from an older model (`review`, `done`, `wtr`).

**Fix**: Pass `draft` and set `review_active: true` for a doc that's currently in review, `approved` once it's accepted, or whichever closed-set value matches your intent.

---

## `/lazy-spec.set-stage` refuses: document carries a decision-candidate

**Symptom**: Requesting `approved` refuses, naming a `[!decision-candidate]` callout at a specific line — ticked or not.

**Likely cause**: Before landing `approved`, the skill now scans the document's body outside code fences for any `[!decision-candidate]` callout. Approving with one still in place would ship an unfolded questionnaire inside the approved text — the same condition `/lazy-spec.audit` flags afterward as an unfolded-candidate FAIL.

**Fix**: Fold the callout through the document's review first — reopen it at the writer round via `/lazy-review.start` — then re-invoke `/lazy-spec.set-stage <doc> approved`. Never delete the callout by hand to clear the refusal.

---

## `/lazy-spec.set-stage` refuses: document is an attachment of `<owner>`

**Symptom**: The skill refuses, saying the target document is an attachment of another document and its stage mirrors the owner's.

**Likely cause**: The file carries `spec_owner_doc`, marking it a markdown attachment — its `spec_stage` is a mirror the owner's own stage cascade writes, never set directly (except while the attachment is itself under active review, when nobody writes the file).

**Fix**: Set the stage on the owner document instead — `/lazy-spec.set-stage <owner-doc> <stage>` cascades the same stage to every sibling attachment (except one currently in review) in the same commit.

---

## `/lazy-spec.set-stage` refuses: document is deferred

**Symptom**: The skill refuses, saying the target document is deferred and cannot take the stage you asked for.

**Likely cause**: The document's `spec_stage` currently reads `deferred` — parked out of sight of the coordinator — and the stage you passed is neither `draft` nor `cancelled`.

**Fix**: Run `/lazy-spec.set-stage <doc> draft` first — `draft` and `cancelled` are the only ways out of `deferred`, and `cancelled` abandons the document instead of bringing it back. Once `draft` lands, the coordinator starts reacting to the document again, and you can move it on to whatever stage you actually intended.

---

## `/lazy-spec.set-stage` refuses to move a cancelled document

**Symptom**: A document at `cancelled` cannot be moved to the stage you asked for.

**Likely cause**: `draft` is the only stage you can set on a cancelled document by hand.

**Fix**: Set it to `draft` first, then move it on. If the whole asset was cancelled, restore it with `/lazy-spec.flip-gate <asset> spec_cancelled --off` instead.

---

## `/lazy-spec.set-stage` refuses: `--restamp` is valid only with `approved`

**Symptom**: The skill refuses, saying `--restamp` is valid only with `approved`.

**Likely cause**: The `--restamp` flag was passed together with a stage other than `approved`.

**Fix**: Drop the flag, or pass `approved`.

---

## `/lazy-spec.set-stage` refuses with a decision-promotion reason

**Symptom**: Requesting `approved` refuses with a reason from the decision-promotion step, and the document keeps its previous stage.

**Likely cause**: Approving a document promotes its decisions, and the owning asset is cancelled, halted, or released, so the promotion is refused. Nothing was written.

**Fix**: Clear the asset's flag first (see the `/lazy-spec.record-decision promote` entry above), then request the stage again; until then commit nothing for that document.

---

## `/lazy-spec.set-stage` refuses: cancelled isn't allowed on this file

**Symptom**: The skill refuses to set `cancelled` on the target file.

**Likely cause**: `design.md` is mandatory for every asset — both the asset-level document (`design` type) and the product-root / content-root pair (`system-design` type) — alongside `bug.md` and the product's `architecture.md`; none of the four can be cancelled individually. Cancellation belongs on `tech.md` (`system-tech` type), `test-plan.md` (no dedicated test cases or test pass needed), or a release's `code-plan.md` (a build that needs no separate plan).

**Fix**: Set `cancelled` on `tech.md`, `test-plan.md`, or a release's `code-plan.md` instead, whichever fits. If the whole asset is abandoned, cancel it at the asset level via `/lazy-spec.flip-gate` instead of a single file.

---

## `/lazy-spec.sync-with-code` refuses or no-ops for a product

**Symptom**: The skill either refuses naming an unregistered product, or reports `design-only` for a product and syncs nothing for it.

**Likely cause**: The product key is missing from `products`, or the product has no `source` block naming the paths of its code. A whole-tree run lists only registered keys and quietly skips design-only products with the `design-only` outcome; a run naming a single design-only product stops with that message.

**Fix**: Register the product via `/lazy-spec.product-config`, or add its source paths in edit mode. Then re-run `/lazy-spec.sync-with-code`.

---

## `/lazy-spec.sync-with-code` never proposes a `spec_develop_done` flip despite landed code

**Symptom**: Commits objectively implementing an open release's included assets are on the default branch, but the sync wizard never surfaces a `spec_develop_done` proposal for the release.

**Likely cause**: `spec_plan_done` doesn't read `true` yet. The skill checks this itself before proposing (`/lazy-spec.flip-gate` no longer double-checks a gate's readiness on its own — see "I flipped a gate out of order" above), so an unmet plan gate silently withholds the proposal rather than surfacing one that would land wrong. A design-only asset never gets this proposal: it has no `spec_develop_done` of its own, and a design-only asset whose code already works is marked done by the sync itself (see the entry on created documents below).

**Fix**: Settle the release's plan — the build's architecture revision must be settled, and the release's `code-plan.md` must reach `spec_stage: approved` or `cancelled`, or the owner's `# Coordinator rules` must waive the code plan. A missing `code-plan.md` does not settle the plan on its own; without that waiver the gate stays open (and `/lazy-spec.audit` reports a true `spec_plan_done` over an absent code plan as a FAIL). Then flip the release's `spec_plan_done` yourself via `/lazy-spec.flip-gate`, or let `spec.asset-coordinator` derive and flip it on its next wake. Re-run `/lazy-spec.sync-with-code` afterward.

---

## `/lazy-spec.sync-with-code` reports `no-head`

**Symptom**: The sync state check reports `reason: no-head` and the run stops.

**Likely cause**: The repository's HEAD is unreadable: there is no commit yet, or the directory is not a git checkout.

**Fix**: Make the first commit (or run from a git checkout), then re-invoke `/lazy-spec.sync-with-code`.

---

## `/lazy-spec.sync-with-code` will not finish or commit: assets have no verdict

**Symptom**: The run's `sync-pending` check exits `1` and lists asset folders, and the run goes back to those assets instead of finishing or committing. This happens even for a sync of a single asset, or when you allowed the commit in advance.

**Likely cause**: Every unreleased asset the sync covered has to end either marked done or left as it is for a named reason. The listed assets have neither yet, for example because they were never compared with the code. Released and cancelled assets, releases, research, and assets of a design-only product with no release owner above it owe no verdict.

**Fix**: Let the run compare each listed asset with the code, then mark it done or keep it with its reason, such as partly implemented, no code, or left by you. An exit code of `2` means something else: a path or an asset name is misspelled, a reason is empty, or the settings cannot be read. Standard error names which; correct it and the check is repeated.

---

## A document `/lazy-spec.sync-with-code` created is already approved and no coordinator or review reacts to it

**Symptom**: After a sync run, an asset the run created (or a document it created inside an asset) exists, but no coordinator wake or review picks it up, and the asset's documents read `approved` while its note reads `spec_design_done: true`, `spec_released: true` and `spec_state: done`.

**Likely cause**: This is by design. Every document the run creates is written at `spec_stage: draft`, and because its code already exists, the run then marks the new asset done: its stage-bearing documents move to `approved` (a `cancelled` one stays), `spec_design_done` and `spec_released` close, the asset's `# History` records, in place of a release tag, a fixed line in the note's language saying that the code implements the asset, and `spec_state` reads `done`. No release, version or tag is created. An asset the scan reports as `[PARTIAL]` (only part of what its documents describe works), a cancelled asset, an asset you answered `leave` for, and an asset with no status folder-note are not marked; they keep the statuses they had (the run gives a note-less folder its status note and then comes back to mark it or record why it stays). Editing an existing document never changes its stage until its asset is marked.

**Fix**: Nothing to do for a `[DONE]` asset. A finished bug or change moves to `released/` once you have committed the run. For a `[PARTIAL]` asset, finish the code and run `/lazy-spec.sync-with-code` again. If a document could not be approved, the run reports the verb's `reason` and leaves that asset's gates alone; settle the reason (see the `/lazy-spec.set-stage` entries) and sync again.

---

## An approved asset keeps showing the same drift after `/lazy-spec.sync-with-code`

**Symptom**: Run after run, the report lists an asset under "approved assets left untouched", and its documents still disagree with the code.

**Likely cause**: Before touching an asset that holds an approved document, the skill asks once for the whole asset whether to bring it in line. You answered `leave`, so the asset was skipped for that run. A later run finds the same drift and asks again.

**Fix**: Re-run `/lazy-spec.sync-with-code <product> --full` (or pass the asset itself) and answer `update`. Every finding of that asset is applied and its approved documents keep their stage.

---

## An asset is reported "ahead of the code" after `/lazy-spec.sync-with-code`

**Symptom**: Run after run, the report lists an asset as ahead of the code, and its design still describes behaviour the code does not have yet. Nothing in it was rewritten.

**Likely cause**: The asset's documents state a target design from review, and the code has not reached it. The skill asks once for the whole asset, whatever its stages read, whether that design still stands, because the code may simply be behind a design someone reviewed. You answered `keep`, so the asset was left untouched this run. A later run that finds the same gap asks again.

**Fix**: If the code is meant to catch up, leave it as it is. If the design was abandoned, re-run `/lazy-spec.sync-with-code` on the product or the asset and answer `update`: the asset is brought in line with the code and its design records are marked obsolete.

---

## `/lazy-spec.sync-with-code` finished but nothing is committed

**Symptom**: The run reports its edits, yet `git status` shows modified, created, or deleted spec files, and the history has no new commit.

**Likely cause**: This is by design. The skill edits freely but commits only after you have read the whole diff and said yes. Declining the commit, or ending the session before answering, leaves the edits in the working tree.

**Fix**: Read the diff, then commit the files yourself if you accept it. Nothing is lost: the edits stay in the working tree until you decide.

---

## `/lazy-spec.coverage` refuses or has nothing to gap-scan

**Symptom**: The skill either refuses naming an unregistered product, or reports "no code binding — nothing to gap-scan" and stops.

**Likely cause**: The product key isn't in `lazy.settings.json[products]`, or the product record has no `source` block — a design-only product has no code to compare the spec tree against.

**Fix**: Register the product via `/lazy-spec.product-config` for the first case. For the second, add its source paths in edit mode if the product does have code; a genuinely design-only product simply has no gap-scan surface, and that is expected rather than an error.

---

## `/lazy-spec.coverage` reports `structure-absent` or `domains-not-configured`

**Symptom**: The gap-scan runs but reports that the structure map or the domain tree isn't built or configured for this repo.

**Likely cause**: `docs/structure.md` hasn't been generated yet, or `lazy-wiki.domains` has no configuration for this project.

**Fix**: Run `lazy-wiki.structure rebuild` and, for richer signal, `/lazy-wiki.configure domains` followed by `lazy-wiki.domain-sync`. Neither is strictly required — the coverage scan still runs against the raw source tree without them, just with less precision.

---

## `/lazy-spec.resolve-dependency` refuses with a malformed dependency entry

**Symptom**: The primitive refuses, naming a dependency entry that lacks a required key.

**Likely cause**: The entry in the product's `dependencies` array doesn't match either of the two documented shapes — it has neither a `product:` nor an `external:` key.

**Fix**: Fix the entry via `/lazy-spec.product-config` (edit mode) so it matches one of the two shapes, then re-invoke `/lazy-spec.resolve-dependency`.

---

## `/lazy-spec.resolve-dependency` refuses: product not found

**Symptom**: The primitive refuses, naming a product key from a dependency entry that doesn't resolve.

**Likely cause**: A `product:` entry points at a key that isn't in `products` — unregistered, or mistyped.

**Fix**: Register the missing product via `/lazy-spec.product-config`, or correct the key spelling in the dependency entry.

---

## `/lazy-spec.lookup` refuses: anchor not found

**Symptom**: A lookup call refuses, naming the anchor you passed and listing the registered product keys instead of returning matches.

**Likely cause**: The anchor you gave isn't a key in `lazy.settings.json[products]`, or a vault-relative path you gave doesn't resolve to a folder or file under the vault root — a typo, or a product that hasn't been registered yet.

**Fix**: Correct the product key or path, or register the product first via `/lazy-spec.product-config`, then re-invoke `/lazy-spec.lookup` with the corrected anchor. A query with no anchor at all always succeeds — it just searches the whole vault instead of a scoped subtree.

---

## `/lazy-spec.lookup` refuses: a product-relative path without a product

**Symptom**: A lookup call refuses, saying a product-relative path anchor was given with no product to resolve it against.

**Likely cause**: A product-relative path (e.g. a bare `csv-export`, or `bugs/crash`) is ambiguous on its own — the same path can exist under more than one product.

**Fix**: Pass the product key alongside the anchor, or give the full vault-relative path instead (e.g. `Server/products/api/csv-export`).

---

## Editing a release plan changes nothing

**Symptom**: You edit a product's `releases/plan.md` and no asset moves into a release. The product note may carry a `[!question]` about the plan, and its `# Status brief` says the plan waits for your answer.

**Likely cause**: Either the text does not settle where something goes (two readings are possible, or a line names something that cannot be matched to one asset), and no new asset joins a release until you answer. Or the `lazy-spec.release-plan-watch` routine is not registered in this repository, so the edit wakes nothing. The routine reacts to commits, and a commit the plugin makes itself wakes nothing.

**Fix**: If there is a question, tick the reading you mean on the product note. Otherwise run `/lazy-spec.install` to register the routine, then commit your edit to the plan. The plan stays plain text; you do not need to rewrite it as links or tables.

---

## `/lazy-spec.refresh-sources` refuses on a non-authored doc

**Symptom**: The skill refuses with `reason: folder-note` or `reason: no-source-docs`.

**Likely cause**: `lazy-spec.refresh-sources` only operates on stage-bearing authored docs — `design.md`, `tech.md`, `code-plan.md`, `test-plan.md`, or `bug.md` — the docs that carry `spec_source_docs` / `spec_source_requests` frontmatter. `folder-note` means you pointed it at a status or level note. `no-source-docs` means the target's document type is undeclared or carries no stages, as with a `code-report.md` / `test-report.md` journal or another file type.

**Fix**: Re-invoke `/lazy-spec.refresh-sources` against one of the five stage-bearing authored docs in that folder.

---

## A note's one-line description stays empty

**Symptom**: The `# Summary` section of a product root, a catalog root, or an asset note shows nothing under its explainer line, or shows an old placeholder.

**Likely cause**: The description is written by the coordinator that owns the note, on a wake. A level or asset that has never been woken — a product registered but carrying no assets, for instance — has never had one written.

**Fix**: Give the coordinator a reason to wake, or run `/lazy-spec.drive` to walk the notes in session mode. A group note (`bugs/`, `changes/`) deliberately carries no description at all — only its counts.
