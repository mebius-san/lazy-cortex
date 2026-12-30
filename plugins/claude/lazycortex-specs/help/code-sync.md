---
chapter_type: block
summary: "Keep specs aligned with the code: sync the tree, gap-scan for undocumented capabilities, and refresh a document's source lists."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How the skills relate"
  request: "Decision-tree showing when to reach for lazy-spec.sync-with-code, lazy-spec.coverage or lazy-spec.refresh-sources — inputs are 'code changed since last sync', 'looking for capabilities the spec tree never documented' and 'a document's source lists in frontmatter were hand-edited or its # Sources bullets no longer match them'; outputs are document rewrites, created and deleted assets, assets marked done and stage-correction proposals (sync proposes no gates), gap-candidate reports with proposed category and slug, and re-projected # Sources lists."
source_skills:
  - lazy-spec.sync-with-code
  - lazy-spec.coverage
  - lazy-spec.refresh-sources
source_sha: d675387891318f645dbfcd564820d3d8c2053507
surface_sha: 74c1aebd580a934edb842e32022cb2435937ff96010f99647c24bb0cbd1eeb85
code_sha: bc691d39cf24f801bd074be528fdf01707ce6a4af42ed4073e6464b91f38eee2
---
# Keeping specs aligned with source code

Specs drift from code as soon as the first commit lands without a corresponding update — and some capabilities never get a spec at all. The code-sync block gives you three targeted tools: one that brings the spec tree back in line with the code, one that finds capabilities the spec tree never picked up in the first place, and one that keeps a document's visible source list matching its frontmatter. The first two prevent the documentation-decay loop where a document silently describes behavior the product no longer has, spec gates stall because nobody noticed the code already shipped, and whole features sit undocumented because nothing ever prompted a retro-spec.

Sync and coverage require a code-bound product — a product with a `source` binding in `lazy.settings.json[products]`, naming the paths of this repository its code lives under. On a design-only product (specs ahead of code, no source paths), they no-op until you add its source paths via `/lazy-spec.product-config`. Refreshing a document's source lists needs no code binding.

## What's in this block

**`/lazy-spec.sync-with-code`** is the skill that makes the spec tree match the code. The code is the truth: whatever an authored document says that the code no longer does is rewritten, whatever the code does that no document says is written down, a code unit no asset covers gets an asset, and an asset whose code is gone is deleted. You can aim it at three scopes: with no argument it covers the whole tree (every product that carries a `source` binding); with a product key, or a source path under one, it covers that product and every product nested under it; with an asset (a status folder-note path, an asset directory, or a product plus a product-relative path) it reconciles that one asset against its owning product's code. Pass `--full` to compare every document in scope with the current code instead of only what recent commits touched; a product with no sync checkpoint yet always runs full.

For each product it finds the last-synced commit and lists every commit since then that touched the product's configured source paths — following the source tree through renames, so commits made before it was moved into those paths are not lost. A product whose checkpoint already equals HEAD is reported as already synced, and a product with no commits in its window as having no changes; both drop out of the rest of the run. Read-only agents then compare the product's documents with the code and report what drifted, what the code does that no document describes, what code no asset covers, which assets describe code that is gone, and which recorded decisions the code abandoned. The documents covered are the vision, design, architecture, use-cases and ui-design documents, the product `tech.md`, each status folder-note's one-line summary, and `decisions.md`. Writers then edit the affected sections in place, in the language each document is already written in. A document's History records only what was taken out: one line for each statement removed because the code no longer does it, naming what was removed and why. A statement that was only corrected or added leaves no History line. A fact goes into the document at its own height: what an asset does into that asset's documents, what the product does as a whole into the product's, and the stack, versions and platforms into `tech.md` — which never receives architecture narrative. Source links appear only in `tech.md`, as root links to files.

Beyond rewriting, a sync run:

- **Links dictionary terms.** In every document a writer edits, each term of the repository's terms dictionary that appears in the prose is written as a link to its term file, in the rewritten sections and in the rest of the document alike.
- **Refreshes diagrams, never adds them.** Only a diagram whose own heading was just rewritten is redrawn; a rewritten section with no diagram gets none.
- **Creates assets for uncovered code.** Each feature-sized unit of code that no asset describes is scaffolded as a new feature asset, with its documents authored from the code, each born as a draft. You review the new folders in the run's diff rather than answering a question per candidate.
- **Deletes assets whose code is gone.** An asset none of whose described behavior exists in the code any more is removed; an asset with only part of its behavior gone is rewritten instead. A folder holding a nested asset that is not itself gone is reported, not deleted.
- **Marks abandoned decisions obsolete.** A recorded decision the code no longer follows is marked obsolete through the decisions registry — the record of what was chosen is never edited by hand.
- **Scaffolds missing folder-notes.** A folder with authored documents but no status folder-note gets one. A folder that belongs to a single document split into parts, and anything inside it, gets none. If the asset type cannot be told from the enclosing folder, you are asked once.
- **Marks implemented assets done.** After the documents are rewritten, diagrams refreshed and uncovered assets created, an asset whose code implements everything its documents describe is marked done: every stage-bearing document reaches `approved` (a parked one leaves `deferred` for `draft` first; a cancelled one is left alone), its design gate and its released gate close, its note gets a History line recording that the code implements it, and its state reads `done`. This creates no release, opens none and sets no version tag — it records only that the code exists. An asset whose code implements only part of what its documents describe keeps every status it has. A cancelled asset and an asset you answered `leave` for are never marked. An asset with no status folder-note gets one scaffolded in the same run and then receives its verdict before the run ends. If a document refuses its stage change, the reason is reported and that asset's gates are not flipped.
- **Ends only when every covered asset has a verdict.** Each asset the run compared with the code is either marked done or kept as it stands for a named reason: it is only partly implemented (with what is missing), it has no code, you chose to leave it, or a document refused its stage change. A deferred asset needs a verdict like any other. Released and cancelled assets, releases and research need none. While any verdict is missing, the run neither ends nor commits; it goes back to compare and settle those assets. The report lists every kept asset with its reason.
- **Proposes stage corrections, never gates.** No release gate is proposed by sync: every release gate except `spec_released` is derived, and the release's coordinator closes it. The `spec_released` gate of an asset the code fully implements is closed by sync itself when it marks the asset done, as above. A document whose stage is objectively wrong against the code (missing entirely, or `draft` on a feature that has fully shipped) gets a stage-correction proposal. The change goes through `/lazy-spec.set-stage` after you confirm; the skill never edits the stage itself.
- **Leaves protected and cancelled material alone.** Sections other plugins own (the Sources, See also and Review log blocks, and every other protected section) stay byte-for-byte, apart from the History lines the sync adds. A cancelled asset is not reported on and not touched.
- **Asks only where it must.** Beyond the approved-asset and target-design questions below, it asks when the scope argument matches several products or none, when a folder-note has to be scaffolded for a folder whose asset type cannot be told, and once per proposed stage correction (`confirm` or `skip`).
- **Runs the spec audit** at the end and reports its findings next to the diff, without fixing them.

An asset that holds an approved document is never touched silently. When the code disagrees with an approved asset, the skill asks once for the whole asset: `update` applies every finding for it and keeps each document's stage, `leave` skips the asset this run (a later `--full` run finds the same drift and asks again).

The same applies to an asset whose documents state a reviewed target design that the code has not reached yet — a recorded decision promoted from an approved design, which the code contradicts, together with the document sections that state the same design. The code may simply be behind a design someone reviewed, so the skill asks once per asset, whatever its stages read: `update` brings the asset in line with the code and marks its design records obsolete, `keep` leaves the asset untouched, lists it in the report as ahead of the code, and asks again on the next run that finds it. A reviewed design is never rewritten to match the code without your `update`.

Nothing a run wrote is committed until you have read the diff — rewrites, created and deleted assets, obsoleted decisions and the sync checkpoint alike — and said yes. A commit you allowed in advance still waits until every covered asset has its verdict. A diff you reject is reverted path by path, checkpoint included, so the next sync sees the same window again.

A bug or a change that the run marked done does not stay among the open ones. After the commit it moves into a `released/` folder beside them, and links to it follow. Features, content and research never move. The move waits while a review or a job is working on the asset, or while files it would touch have uncommitted changes; the daemon's daily cleanup picks it up at the latest.

**`/lazy-spec.coverage`** is the gap-scanner. Where sync keeps already-documented assets truthful, coverage looks for capabilities the code already has that no asset documents at all, and reports them for you to act on one by one. Run it with a product key when you want to know "what's missing from the specs" or "gap-scan this product against its code." It reads the code side from two existing knowledge maps — the project's structure map and its domain-group tree, each queried for a bounded slice, never swallowed whole — and the spec side from the product's existing asset folders, found by their status folder-notes. For the domain-group tree it takes only the groups the product's own source actually carries a domain block for, and reads each group's named mechanics and caller-visible contracts as capabilities the code already commits to; a group the code carries but the tree has not synced yet is noted as unsynced rather than silently dropped. It compares the two with judgment (a reworded but equivalent capability still counts as covered), then reports uncovered capabilities with a proposed asset type and slug: `feature` by default, `bug` when the evidence is a defect note rather than a capability, `change` when it is an increment on an already-documented asset; when another asset type the product declares plausibly fits, it is noted as an alternative for you to pick at the question. It is read-only by default: for each gap it asks one question, offering to materialize a retro-spec via `/lazy-spec.create-from-code` (only for `feature` gaps of a code-bound product), to print an `[!asset-proposal]` block you paste into a living doc yourself, or to skip; it never writes to the spec tree without you confirming each one, and a skipped gap leaves no trace and is reported again on the next run. On a product whose structure map is not synced or not configured, it falls back to a shallow scan of the source tree's immediate subdirectories that carry their own entry point (a package init, an index file, a manifest, or a skill or agent file), so it still returns something rather than reporting nothing. When there is no code-side signal at all, it says so plainly and reports no gaps instead of a false "fully covered".

**`/lazy-spec.refresh-sources`** keeps the `# Sources` block of one spec document in step with its frontmatter. The frontmatter keys `spec_source_docs` and `spec_source_requests` are the source of truth; the `## Docs` and `## Requests` bullet lists in the body are rebuilt from them. Run it after you edit either key by hand, or when the bullets no longer match. It takes one document per call: `/lazy-spec.refresh-sources <file-path>`. A bullet that already exists is kept as it is, so the display text you wrote and the date a request was first listed survive. A bullet whose target you removed from the frontmatter is dropped. The block is created when the document has none, nothing outside it changes, and a document already in step is left untouched. The skill commits nothing, so the edit is yours to commit. It works on authored documents that carry a stage, such as a vision, design, bug, plan or `tech.md`. It refuses a folder-note (`folder-note`), and a document without a stage, such as a test or code report (`no-source-docs`).

## How they work together

Sync and coverage share the same code-bound product record and complement each other along the reactive/proactive line. `sync-with-code` is reactive — it translates commits landing into a spec update. `coverage` is proactive — it doesn't wait for an event; you periodically ask whether the spec tree is missing something the code has had all along, and decide what to do about each gap. (`sync-with-code` also creates assets for uncovered code, without per-candidate questions; reach for `coverage` when you want to see and choose the gaps first.) `refresh-sources` stands apart from both: it compares nothing with the code and only rebuilds a document's source lists.

The canonical end-of-sprint rhythm is to run sync first, then periodically coverage. Run `/lazy-spec.sync-with-code <product>` to bring the sprint's changes into the documents (approve them by reading the diff before the commit) and confirm any stage corrections it proposes. Run `/lazy-spec.coverage <product>` less often — after a stretch of code growth, or whenever you suspect the spec tree has fallen behind not just in staleness but in completeness.

You can also run either in isolation. Sync is for any moment source code has moved — mid-sprint, after a hotfix, after a revert. Coverage is for any moment you want a gap-scan rather than a truthfulness check — it never touches an existing asset's content, only proposes new ones.

**First sync.** A product with no sync checkpoint yet runs full: every document of the product is compared with the current code, whatever changed when. Once the run is committed, the checkpoint records HEAD and later runs only look at newer commits. An old checkpoint file left under the previous naming convention is renamed automatically on first read.

**Newly authored docs are born as drafts.** When a sync run creates a document rather than editing one — a new asset's documents, for instance — it lands at `spec_stage: draft`. The sync run writes that stage and its `spec/draft` tag itself, in the same still-uncommitted edit that creates the file, so the born-draft state is part of the diff you review. The code of such an asset already exists, so the same run then marks the asset done: its documents move on to `approved` and its gates close, all still uncommitted until you allow the commit. A document the run only edits keeps whatever stage it already carried, unless its asset is marked done.

**Syncing one asset instead of a whole product.** Pass an asset to `/lazy-spec.sync-with-code` and it reconciles just that asset's documents against the current code, with the owning product supplying the source binding and language. A bug asset is accepted too. An asset scope always runs full on its one asset and writes no checkpoint. A narrow request shortens nothing: syncing one asset, asking about a single change, or asking for the commit itself still compares the code with the documents and runs every step. Run it on demand before you trust an old design doc, for instance as an optional pre-step while you drive the asset with `/lazy-spec.drive`.

**Nested products.** A product owns its spec subtree minus every nested product's subtree; each nested product is its own unit of work, so no document is reconciled twice.

**An approved asset keeps showing the same drift.** You answered `leave` for it in an earlier run. Re-run with `--full` and answer `update`.

**When no spec exists yet.** Sync reconciles an existing spec tree. For code with no spec at all, start with `/lazy-spec.create-from-code` instead.

**A run refuses or does nothing.** A product key that is not registered is refused; register it through `/lazy-spec.product-config` and run again. A design-only product is skipped until you add its source paths the same way. A repository with no commit yet has no HEAD to record, so make the first commit first.

**After sync, review the audit output.** `sync-with-code` runs `/lazy-spec.audit` at the end of each run and reports findings without auto-fixing. Review them as a follow-up step before you allow the commit.

**Coverage refuses an unregistered product.** If the product key has no record in `lazy.settings.json[products]`, `coverage` refuses and names the key; register it through `/lazy-spec.product-config` and run again. With no product named, it asks which registered product to scan.

**Coverage reports `structure-absent`, `structure-not-configured` or `domains-not-configured`.** The structure map has no entry for the product's source paths yet, or the structure map or the domain-group tree is not built or configured for this repository. The scan still runs, and when it is the structure map that is missing or unconfigured, it falls back to the shallow scan of the source tree; for richer signal, run `/lazy-wiki.structure rebuild`, or `/lazy-wiki.configure domains` followed by `/lazy-wiki.domain-sync`.

**Coverage needs a code-bound product too.** A design-only product has no code side to gap-scan — `coverage` reports "no code binding — nothing to gap-scan" and stops. Add its source paths via `/lazy-spec.product-config` first if the product does have code behind it. This also applies to a nested product: coverage reads its visible asset types from its ancestor products, but a source binding is never inherited — a nested product needs source paths of its own to be code-bound, even when its parent already has them.

## Where this fits

The gates block provides the `/lazy-spec.flip-gate` and `/lazy-spec.set-stage` primitives that `sync-with-code` relies on: stages move for the corrections it proposes and for documents reaching `approved`, and gates close for an asset it marks done.

The source-links block provides the root-link primitive `sync-with-code` relies on. Every source link produced during sync goes through `/lazy-spec.source-url` — a root link to a file, never to a folder.

`coverage`'s code-side signal comes from the project's structure map and domain-group tree (maintained outside this plugin) — when neither is configured, it still runs on a shallower fallback scan, but a richer map produces sharper gap candidates. When it does propose a retro-spec, materializing it through `/lazy-spec.create-from-code` reuses the authoring block's own scaffolding — coverage never writes an asset directly.

The **asset-to-release** walkthrough traces one asset from creation through its stages and gates to release, with a sync run as part of that journey.

## How the skills relate

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  specNeedsAttention["Spec tree needs attention"]
  whichInput{"Which input do you have?"}
  syncWithCode["lazy-spec.sync-with-code"]
  specCoverage["lazy-spec.coverage"]
  refreshSources["lazy-spec.refresh-sources"]
  syncOutputs["Document rewrites, created and deleted assets, assets marked done, stage-correction proposals (sync proposes no gates)"]
  gapReports["Gap-candidate reports with proposed category and slug"]
  projectedSources["Re-projected # Sources lists"]

  specNeedsAttention -->|check input| whichInput
  whichInput -->|"code changed since last sync"| syncWithCode
  whichInput -->|"looking for capabilities the spec tree never documented"| specCoverage
  whichInput -->|"a document's source lists in frontmatter were hand-edited or its # Sources bullets no longer match them"| refreshSources
  syncWithCode -->|produces| syncOutputs
  specCoverage -->|reports| gapReports
  refreshSources -->|writes| projectedSources

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class specNeedsAttention entry
  class whichInput guard
  class syncWithCode,specCoverage,refreshSources action
  class syncOutputs,gapReports,projectedSources success
```
