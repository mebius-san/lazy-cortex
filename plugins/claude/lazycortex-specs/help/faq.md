---
chapter_type: faq
summary: "FAQ on products, assets, design docs, gates, release plans, build and test rules, requests, decisions, and lookups."
last_regen: 2026-12-25
no_diagram: true
source_skills:
  - lazy-spec.install
  - lazy-spec.product-config
  - lazy-spec.audit
  - lazy-spec.create-asset
  - lazy-spec.create-feature
  - lazy-spec.create-change
  - lazy-spec.create-bug
  - lazy-spec.create-from-code
  - lazy-spec.create-request
  - lazy-spec.add-asset-type
  - lazy-spec.record-decision
  - lazy-spec.flip-gate
  - lazy-spec.gate-tick
  - lazy-spec.set-stage
  - lazy-spec.sync-with-code
  - lazy-spec.coverage
  - lazy-spec.upstream-run
  - lazy-spec.source-url
  - lazy-spec.lookup
  - lazy-spec.asset-coordinator
  - lazy-spec.catalog-coordinator
  - lazy-spec.coherence-checker
  - lazy-spec.drive
  - lazy-spec.refresh-sources
  - lazy-spec.request-classify
  - lazy-spec.request-find-candidates
  - lazy-spec.resolve-dependency
source_sha: 33c02e3cf6346aafb72f2fbf4e399d03c4d45e22
surface_sha: a7939cc9e007ea6548ecb0f7d8c5c6fd0d9fe087f2e8f804df60dfde63f11718
---
# Frequently asked questions

## Do I need to run anything before registering my first product?

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file — the copy that `~/.claude/plugins/installed_plugins.json` records as installed for `lazycortex-specs@lazycortex`, or `plugins/claude/lazycortex-specs/` in a checkout that authors the plugin. Never locate it by searching the plugin cache: the cache keeps every version ever installed, so a search can land on a stale copy. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

Yes — run `/lazy-spec.install` once per project (or once globally, if you want the plugin available everywhere). It ensures the per-type template-override directories exist, seeds the repo's authoring language (asks only if none is on record), registers the `lazy-spec.gate-tick` and `lazy-spec.asset-coordinator-watch` daemon routines — the pair that clears finished job markers / structurally checks each note and hands operator activity to `spec.asset-coordinator`, which is what actually decides and flips gates — and wires the requests-inbox runtime (open / intake / apply routines, the incoming folder other repositories deliver to, the request-routing expert, and its review class) at project scope. It also copies the release plan template into your `.claude/templates/specs/` directory and registers it, so a new plan starts from it. At project scope it also seeds a draft of the **vault spec** — the project-wide `vision.md` at the spec content-root, seeded through `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> seed-doc` from the `system-vision` type's template — whenever neither it nor a pre-existing `design.md` without a vision (the legal pre-vision state, migrated by the operator by hand) is already there; this file is now mandatory groundwork, not an optional nicety, because `/lazy-spec.product-config` refuses to register your first product while both are absent — the split into products is a consequence of the repo-wide spec. It's idempotent — re-running it is always safe and never overwrites config you've customized since. When `lazycortex-wiki` is installed, install also keeps your requests out of the terms dictionary's link pass: a request under the vault's `requests/` folder is your own text and stays verbatim, so install asks the wiki to mark that folder as excluded from term links on the terms scope that covers the catalog. The seed only fills the setting when it is absent — a scope that already carries its own exclusion list is left as it stands — and install reports `seeded`, `kept` or `no-scope` for it. It also retires the old one-document `research` review class, no longer seeds classes for `data-report` / `docs-report`, and wires the release code-plan class to hand its writer the product's specialist list, the project's check and test commands and the chain of products that own the document, with the designer (and, for a product that has interface material, the ui-designer) validating that the plan covers the designs' decisions and the architect validating that every decision of the plan about the shape of the code stands in the architecture; a validator whose own document is the one at fault can send that document to be fixed instead of the plan. Every seeded review class now receives the product chain as job context, the classes whose document is a record of work (test plans, build and test reports, bugs) carry the work-journal playbook, and a class whose `main` writer slot was left empty because no interpreter expert was registered yet is backfilled on a later run once one appears. Install never asks about products — it only reports whether one is already registered. Registering your first product is a separate, explicit `/lazy-spec.product-config` run, whenever you're ready.

Beyond the two routines named above, install registers the rest of the daemon's set the same way: `lazy-spec.asset-coordinator-deletes` (hands a commit that deletes a spec document to the coordinator, so the owning folder-note stops listing rows for a document that is gone), `lazy-spec.release-plan-watch` (wakes a product's note when you edit its release plan, see the question on release plans below), `lazy-spec.collect` (delivers finished expert jobs promptly), `lazy-spec.runtime-gc` (a daily clean-up of per-note runtime rows whose note was deleted or moved, which also closes the plugin's reported incidents once their matter is over, such as one about a deleted document or an ended review), `lazy-spec.request-incoming` (turns a delivery in the incoming folder into a request, see the question on requests from another repository below), and, only when an upstream source is configured, `lazy-spec.upstream-tick`. None of them waits on the daemon: a checkout that never starts one can still run them with `/lazy-runtime.tick`. Install also mirrors the plugin's own rules into `.claude/rules/`, seeds the agent-model tiers for the three spec agents (`spec.asset-coordinator`, `spec.catalog-coordinator`, `spec.coherence-checker`), and, when `lazycortex-wiki` is installed, makes `product` and `category` available as classification axes and seeds the spec catalog's wiki scope with sensible defaults. It never asks whether to wire a part of the plugin: an enabled plugin is installed whole, and the only question it can ask is the authoring language, and only when none is on record.

Re-running install after a plugin update is how existing routines catch up. A routine that is already registered is refreshed, never skipped: the values the plugin owns (the file mask, the filter, the worker) are corrected to the shipped ones, while your own cadence and priority settings stay as you set them. The one case that cannot be merged mechanically is a routine recorded in an older shape; install then shows both versions and asks which survives. The same run also repairs older catalogs in place: it types untyped documents, backfills each asset's kind, renames the retired `dev-plan` / `dev-report` document types to `code-plan` / `code-report`, and migrates the old readiness flag to `spec_released`. These repairs write into your working tree and commit nothing; commit them yourself after reading the diff. Changes a new version needs in what you already have, such as renamed settings or moved requests, are migration steps that `/lazy-core.setup` runs after you update.

---

## I updated the plugin and the settings or notes still say `spec.coordinator`. What do I do?

The expert that owns each asset's status folder-note is now `spec.asset-coordinator`; it was `spec.coordinator`. Its two routines are now `lazy-spec.asset-coordinator-watch` and `lazy-spec.asset-coordinator-deletes`. Run `/lazy-core.setup` after the update. Its migration step renames the expert, its model tier and both routines in your project and user settings, signs the open questions in your notes under the new name, and moves the daemon's state and queued jobs. It commits nothing, so read the diff and commit it yourself.

Do not leave it half done: the old and the new routine would both run, an answer to a question signed the old way would wake nobody, and a queued job would fail. If the step stops because a job is still running, nothing was written; let the daemon finish that job or cancel it, then run setup again. If the step reports that this host is not the one the daemon runs on, pull the change on the daemon's machine and run the same migration there, so its state and queued jobs move too: `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-asset-coordinator --cwd <repo-root>`.

---

## `/lazy-spec.install` stopped with `aborted:vault-root-not-subdir`. What do I change?

Install requires the spec catalog to live in a sub-directory of the repository. The `vault_root` value of the `spec` settings section is the repository root itself (`.`), an absolute path, or a path that climbs out through `..`. Install stops before writing anything and asks nothing. Move the catalog into a sub-directory (the default is `specs`), point the spec setting's `vault_root` at that directory, and re-run `/lazy-spec.install`. An absent `vault_root` counts as the default and passes.

---

## What is a "product" and do I need one before I can create any assets?

Yes — a product must be registered first. A product is the top-level unit in the spec system: it has a folder path in the vault, optional source paths naming where its code lives in this repository, a language setting that controls what language the plugin uses for narrative prose, and an optional per-product `asset_types` declaration that extends the kinds of asset the plugin ships with, and, on a product that owns releases, a `release` section naming who builds it.

Run `/lazy-spec.product-config` to register a new product. The wizard asks for the product's folder name, its place in the vault, the language, whether there is source code to bind, any dependencies, an icon, optional per-role guideline paths, whether to declare asset types of its own, the workflow mode, and — for a product that owns releases — the release implementer, its specialists, and the version manifest. Which expert writes each document kind is not a wizard question: `/lazy-spec.install` seeds one review class per kind, wired to the experts you have registered. Every product gets an icon — decline the question and the wizard falls back to a default (`LiPackage`) rather than leaving the folder-note unpainted. Once the product is saved, `/lazy-spec.create-feature`, `/lazy-spec.create-change`, `/lazy-spec.create-bug`, and the universal `/lazy-spec.create-asset` will accept it by name — attempting to create an asset under an unregistered product refuses with a message pointing you back to `/lazy-spec.product-config`. The folder name itself has one restriction: it can't be `vision`, `design`, `ui-design`, `tech`, `use-cases`, or `decisions` — those are the product-level docs that live loose at the product root, and a product folder of the same name would collide with its own folder-note; the wizard refuses the name and `/lazy-spec.audit` flags it if it slips through some other way.

---

## Can a product contain another product?

Yes. A product's `spec_path` may sit under another product's `spec_path` — a **nested product** is a full product record of its own (its own `products[<key>]` entry, its own level note carrying `spec_role: product`, its own five level gates, its own vision/design/tech trio), just registered at a folder inside a parent product's tree instead of at the vault content-root. Ownership of any path belongs to the innermost product — the one with the longest matching `spec_path` — so the parent never claims a nested product's own documents or assets.

Register one directly with `/lazy-spec.product-config`'s caller form — `create <key> at <spec_path> source <path>` — or let `/lazy-spec.create-from-code` decide per semantic area while it documents a code-bound product: for each area it found, it asks whether the area becomes a **nested product** (its own registered product, its candidates landing at that product's root), a **group folder** (an ordinary container under this product, no registration), or **flat** (candidates land straight at this product's root like any other). Only the first of the three creates a new `products[<key>]` entry.

A nested product doesn't have to declare everything itself. Whatever key it leaves unset — `language`, `mode`, `asset_types`, `guidelines` — is read through its ancestor chain: `asset_types` merges key-by-key from the outermost ancestor down to the product's own, `guidelines` is a per-role ordered union along the same chain — beginning with the catalog-wide `spec.guidelines` set that every product inherits, then the enclosing products', then its own — and `language` / `mode` take the nearest declaration. `source`, `dependencies`, `icon`, and `color` are never inherited — those describe this one product, not its lineage. `/lazy-spec.product-config`'s own wizard steps reflect this: any step whose key the nested product already carries through inheritance is skipped with outcome `inherited` rather than asked again, though edit mode still lets you declare a local override, which wins. The same innermost-wins rule governs review routing — a nested product's own review-class override outranks its ancestor's.

This is a different thing from a **nested asset** — an ordinary feature/change/bug/etc. placed inside another asset's own folder via `--path`, still owned by the same product. A nested product is a whole extra product with its own gates; a nested asset is still just one asset, wherever it happens to sit.

The parent stays aware of a nested product too: once a nested product's own document is approved, the coherence check compares it with the system documents of its parent (see the question on conflicts below), and the parent's own asset/product counter reports every nested product as a separate `N products` count rather than folding its assets into the parent's own tally.

---

## Can I generate a product's spec from an existing codebase instead of writing it by hand?

Yes, for a product that is already registered with a source binding. Run `/lazy-spec.create-from-code <product>` — it scans the source in parallel, then authors the product's `vision.md` (goals and value, from the code's evidenced outcomes) when one doesn't already exist, followed by a behaviour-only product design doc and a narrow product tech doc naming the stack and platforms read off the manifests (the tech doc carries only `Stack`, `Platforms` and the managed `# Sources` block — no terms list). Every document it writes links the repository's dictionary terms to their term files rather than defining them inline. It also surfaces feature-candidates it found in the code and, per candidate, asks whether to scaffold a full feature (`/lazy-spec.create-asset` with `--empty` for the folder and the start doc, which is then written from the same scan — no further questions; the shipped `feature` declares its vision opt-in, so no `vision.md` is seeded, and only a type declared with a mandatory vision gets one seeded and written beside the start doc), or skip it.

The skill requires the product to already carry a `source` binding — register that first with `/lazy-spec.product-config`. On a design-only product (no source attached) it no-ops rather than guessing at code that isn't wired in.

---

## What is `system-design` / `system-tech`, and is there a spec for the whole project, not just one product?

Yes, at three levels. Every asset type that carries a `vision` contract gets its own `vision.md` — goals, value, one-screen "what this is and for whom" (the asset's goals live ONLY here) — ahead of `design.md`, which opens with a reference back to the sibling vision instead of restating goals. The same vision-then-design pairing repeats one level up, at the product root, and one level further up still, at the vault's content-root (the `spec.vault_root` setting, default `specs/`), describing the whole project above every individual product. This is the **vault spec**, and `vision.md` is now its anchor: `/lazy-spec.install` seeds a draft there automatically (project scope only, through `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> seed-doc` from the `system-vision` type's template) whenever neither it nor a pre-vision `design.md` already exists, and `/lazy-spec.product-config` refuses to register a product while both are absent — the split into products is a consequence of the repo-wide spec. A `design.md` present without a sibling `vision.md` is the legal pre-vision state (a vault migrated before the vision document existed); the plugin never seeds over it, only the operator migrates it by hand. `/lazy-spec.audit` flags a vault carrying neither file as `[WARN] vault-spec-missing`, and a pre-vision vault as `[INFO] pre-vision vault`; re-run `/lazy-spec.install` to seed the missing draft.

Every product's own `design.md` + `tech.md` pair — loose at the product root, not inside any asset folder — is typed `system-design` / `system-tech` rather than the asset-level `design` type feature/change/bug docs carry; the same three-doc set (`vision.md`, `design.md`, `tech.md`) can also exist loose at the content-root, typed `system-vision` / `system-design` / `system-tech` exactly like the product-root copy. The content-root `tech.md` half stays entirely optional and is never auto-created — write it by hand, copying the plugin's own `spec.vault/tech.md` template (the content-root variant, carrying the same narrow Stack / Platforms sections as the product-level `spec.product/tech.md` template, minus the per-product frontmatter) whenever the project wants one. Both `design.md` and `tech.md` at either level are optional too — a level with nothing but an approved vision is a complete, honest state, not a gap to fill. A product root may also carry `ui-design.md`, typed `system-ui-design`: the product's shared look — design system, recurring screen patterns, navigation skeleton — that each asset's own `ui-design.md` refines. It is optional like the other two, hangs a `Write ui-design` checkbox on the product note once the vision is approved, and has no content-root counterpart. The same holds for a product root's `use-cases.md`, typed `system-use-cases`: the product's actors and the scenarios that cross its assets, which each asset's own `use-cases.md` refines. It hangs a `Write use-cases` checkbox once the vision is approved, and once it exists the product's `design.md` review waits until it is approved or cancelled — the vision → use-cases → design reading chain of a feature, one level up. The content root's own opt-in `use-cases.md` stays typed `use-cases` and outside the level ladder.

Review-wise, a `system-designer` expert writes both the `system-vision` and `system-design` classes (each covering the product-root and content-root copy), and an `architect` expert writes the `system-tech` class, distinct from the asset-level `designer` (writes a feature/change/bug's own `vision.md` and `design.md`) and from `architect`'s other job of revising the product's `architecture.md` code-structure document — a `Revise architecture` row on the product note, ticked by you before a release starts, not a step of the release build. `system-vision` (like the asset-level `vision` class) carries no validators — the writer and the operator close the loop — while `system-design` keeps an `architect_review` validation slot, same as the asset-level `design` class. The `ui-designer` writes the `system-ui-design` class alongside the asset-level `ui-design` class, the architect validating both; the `use-case-writer` writes the `system-use-cases` class alongside the asset-level `use-cases` class, the designer validating both. These review classes are seeded by `/lazy-spec.install` from the experts you have registered. `/lazy-spec.create-from-code <product>` still scaffolds the product-level `vision.md` → `design.md` → `tech.md` trio for a code-bound product (see above) — the content-root, project-wide `vision.md` gets its draft from `/lazy-spec.install` instead, and `tech.md` at that level still has no dedicated creation skill.

---

## What is the difference between a feature, a change, and a bug?

All three are assets — they share the same design-only gate ladder and folder layout — but the problem they capture is different. A **feature** describes new behaviour that does not yet exist. A **change** is the atomic modification of something that already exists: a rename, a constraint relaxation, a behaviour adjustment. A **bug** describes a defect: what was supposed to happen, what happened instead, and how to reproduce it.

The document layout differs too. Features and changes get `design.md` (no `bug.md`); bugs get `bug.md` (no `design.md`, and no `vision.md` either — the shipped `bug` type declares no vision contract at all). A feature's and a change's `vision` contract are both `opt-in` — `vision.md` is offered via a multi-select question at scaffold time, alongside `use-cases.md` / `ui-design.md`, and can still be added later if declined up front; no shipped type makes it mandatory. Either way, the scaffold seeds only what the type's contract calls for — the asset's `test-plan.md` (its test cases) is opt-in, authored later, never part of the scaffold, and plans, code and reports belong to the release that ships the asset. `/lazy-spec.create-feature`, `/lazy-spec.create-change`, and `/lazy-spec.create-bug` are thin wrappers that pin the asset type and delegate to the universal `/lazy-spec.create-asset`, which asks type-scaled clarifying questions and authors the prose; it draws no diagrams — ask for one afterwards with `/lazy-diagram.draw`.

A change asks one extra, optional question while it is scaffolded: which existing assets it modifies. Pick any number from the product's assets, or none for a cross-cutting or infrastructure-only change. The answers are recorded on the change's folder-note as its targets, and once the change's own design is approved, the coordinator folds that design into each named target's own `design.md` / `test-plan.md` through the same writers that normally author those documents — the target's own review loop then carries the folded document like any other. If you later approve the change's `design.md` again with new content, the cascade reopens: every target is folded again, and `# Status brief` says the design was revised and the cascade restarted. A re-approval with unchanged content reopens nothing.

Where an asset lands defaults differently per type, too: a `feature`, `content`, or `research` asset defaults straight to the product root, while only `bug` and `change` default to a folder of their own (`bugs/`, `changes/`) that appears the first time an asset actually lands in it. Either way it is only a default — pass `--path <dir>` to place any asset anywhere under the product, including inside another asset's own folder.

---

## How do spec documents treat terms from the terms dictionary?

When a repository keeps a terms dictionary (the wiki plugin's terms scope), every skill that writes spec prose — `/lazy-spec.create-asset` and its wrappers, `/lazy-spec.create-from-code`, and the writers `/lazy-spec.sync-with-code` dispatches — writes each dictionary term as a link to its term file, on every use, and defines a term the document introduces once at its first use. No spec document carries its own list of term definitions; the definition lives in the term's file. `/lazy-spec.sync-with-code` applies this to the whole document it edits, not only to the sections it rewrote. Folder-notes and documents the terms scope keeps verbatim, such as your requests, take no term links; and without the wiki plugin or a dictionary serving the document, terms stay plain text.

A writer may link a new term before the dictionary's curator has created its file. `/lazy-spec.audit` knows this: a link whose target lies inside a configured terms dictionary directory is not reported as a broken target when the file is not there yet.

---

## Is there a built-in asset type for research — one that ends at an answer instead of shipped code?

Yes. `research` ships alongside `feature` / `change` / `bug` / `content` as one of the plugin's built-in asset types — you don't need to declare it with `/lazy-spec.add-asset-type` first. Create one with `/lazy-spec.create-asset <product> research <slug>`; there is no thin `create-research` wrapper, the same way there's none for `content`.

A research asset is design-only, as every asset type except `release` is — its note carries `spec_design_done`, `spec_released` and `spec_cancelled` — and its definition half is a `design.md` typed `research-design` — the questions (each with a hypothesis as its second sentence when you already expect an answer), the goals, the scope, what's already known, and the approach the researcher is expected to take — written by the designer and validated by the researcher in a "Researcher review" section. Its work half is the report the `Start research` row launches, `research.md` (`spec_doc_type: research-report`), carries the method, findings, options, and an explicit verdict on each hypothesis; it's the only authored document allowed to cite external URLs, and once approved it's treated as ordinary content, never rewritten afterward. `spec_released` closes when `research.md` is approved: no release carries a research asset, it enters no release delta and gets no version tag, and the approved report is visible downstream at once.

The `researcher` expert writes `research.md` under the `research-report` review class (no validators) and validates `research-design`; `/lazy-spec.install` seeds both classes. The type declares no `vision.md`: the questions, the goals and the decision that depends on the answers live in the research design itself. Work that grows out of a research asset always lands as a brand-new asset — proposed via `[!asset-proposal]` and citing the report by a wikilink — never as a mutation of the research asset itself; a conclusion that turns out wrong gets a fresh research asset citing the old one, not a rewrite of the approved report.

---

## Does every asset get a `vision.md`, or is it optional?

Depends on the asset's declared type. A type's `vision` contract is one of three shapes: `mandatory` (`vision.md` is seeded automatically ahead of `design.md`, and the `Write design` checkbox does not even appear until `vision.md` reaches `approved` — no shipped type declares it, a type you declare yourself can), `opt-in` (the shipped `feature`, `change` and `content` types — offered through a multi-select question at scaffold time alongside `use-cases.md` / `ui-design.md`, and can still be added later), or absent entirely (the shipped `bug` and `research` types declare no vision at all — a `bug.md` captures repro/observed/expected, not goals, and a research design carries its own question and goals). `vision.md` covers `Overview / Goals / Requirements / Value Proposition / Design Concept` — the asset's goals live ONLY here, never restated in `design.md`, which opens instead with a reference back to the sibling vision and covers what the asset does in behaviour terms. `Requirements` states the obligations the solution must satisfy — each one a single, verifiable statement free of implementation detail (the canonical shape behind the section is "condition, subject, action, object, constraint" per ISO/IEC/IEEE 29148, the same standard `design.md`'s own sections now cite inline) — never a to-do list of tasks. `design.md` does not restate or "work within" those requirements as its own section; instead it carries a separate `## Constraints` section of its own, holding a different thing entirely — facts of the environment and decisions taken elsewhere (a platform limit, a prior architectural commitment) that narrow the design's freedom, distinct from the needs the vision's `Requirements` obliges it to satisfy. `vision.md` carries no `Risks` section: risks are worked in the sibling `design.md`'s own `## Risks` section instead, stating what could sink the design and what it does about each. Both `/lazy-spec.create-asset` (and its thin wrappers `create-feature` / `create-change` / `create-bug`) and `/lazy-spec.create-from-code` author `vision.md` first when the type calls for it, and both mark any genuine decision fork the vision or design settles as an inline `[!decision]` callout, ready to `promote` into the decisions registry once the doc is approved.

---

## Can I add use-cases or a UI-design pass to a feature or change?

Yes, on both feature and change assets. `use-cases.md` (written by the use-case-writer) captures actor-level scenarios — main and alternative flows in the user's own language, no system internals — and `ui-design.md` (written by the ui-designer) settles screens, states, and interaction decisions, with self-contained HTML mockups attached beside it; neither ships production code. Both are opt-in: neither is part of `/lazy-spec.create-asset`'s scaffold, and each appears only once its own launch checkbox (`Write use-cases`, `Write ui-design`) is ticked — unless the product or the asset declares it mandatory.

Both hold the step after them, and `vision.md` (where the type declares it) holds ahead of both. The reading chain is `vision → use-cases → design → tech`: a document's review proceeds only once every EXISTING upstream sibling in that chain has reached `approved` — an absent opt-in document never blocks, so a change that declined `vision.md` and `use-cases.md` goes straight to `design.md`. Concretely: on an asset whose type declares a mandatory vision (no shipped type does — only a type you declare that way), the `Write design` checkbox does not even appear until `vision.md` is `approved` — the coordinator seeds and starts the vision itself, on the asset's first wake, ahead of any checkbox. Once `design.md` exists, it is not dispatched (or continued) while a `use-cases.md` sibling exists and hasn't yet reached `approved` or `cancelled` — the use cases are meant to settle before the behaviour they describe is written down for good. The screens are meant to be settled before the release's implementer builds to serve them. Once each gap closes, dispatch resumes as an ordinary launch-checkbox job, no special-casing.

Each window closes on its own schedule: `vision.md` itself closes the moment `spec_design_done` closes (a late goals revision past that point is a change asset's business, not this asset's own definition half), `Write use-cases` closes at the same point, while `Write ui-design` and `Write test-plan` stay open after the design's approval for as long as their document does not exist — even while the asset is already in an open release, where a new or re-approved `ui-design.md` or `test-plan.md` hangs `Rebuild` on the release note. Past the design window a further vision or use-case revision belongs to a new change asset, not a reopening of this one. An edit landing on `vision.md`, `use-cases.md`, or `ui-design.md` after the document it feeds has already approved triggers no automatic rewrite — the coordinator drops an `[!attention]` callout into the downstream document and names the edit in `# Status brief`, leaving the decision to fold it in with you.

`/lazy-spec.install` seeds the `use-cases` / `system-use-cases` / `ui-design` / `system-ui-design` review classes the same way it seeds every other doc-kind class, wired to your registered use-case-writer and ui-designer experts.

---

## Does every review class get an editor, and can I decline one?

Yes, but only on nine prose classes: `vision`, `system-vision`, `use-cases`, `system-use-cases`, `design`, `system-design`, `content-design` (the design of a content asset), `research-design`, and `research-report`. On each of them the editor stands second in the class's `main` writers — after the author, before the document reaches you — bringing the author's drafted prose up to the project's writing canon (terminology, tone, phrasing) in every main round. The editor is the one role that is never a reason to omit a class: when no editor expert is registered, `/lazy-spec.install` seeds those nine classes with their author alone, and a re-run adds the editor once one appears in the registry. The remaining classes — journals, plans, `request`, `bug`, `system-tech`, `system-architecture`, and the two ui-design classes — never carry an editor at all; a journal is only appended to, and the rest are lists or structure where an editing pass buys little per dispatch.

---

## Can the plugin track non-software work — characters, scenes, chapters?

Yes, as long as the asset type has been declared on the product. Run `/lazy-spec.add-asset-type <product> <type>` — a wizard that settles the type's key and whether it stands alone or aliases an existing type's playbook, its icon and optional color, the one document a fresh asset of it starts from, the folder new assets land in, and — unless it aliases another type — the playbook the coordinator works assets of that type under. It writes all of that into `products[<key>].asset_types.<type>`, plus (only if you choose to write your own playbook rather than borrow a shipped one) a playbook stub under `.claude/references/`. It creates **nothing else** — no type folder, no folder-note, no templates. The folder appears the first time an asset of that type is scaffolded. Once declared, `/lazy-spec.create-asset <product> <type> <slug>` accepts it; naming a type that has not been declared is refused, with the refusal naming the type and the product and pointing you at `/lazy-spec.add-asset-type`.

Once a type exists on the product, `/lazy-spec.create-asset` scales its clarifying questions to it, grounded in the type's playbook rather than in templates of its own — a type needs none, because every document resolves from the plugin's per-doc-type base templates. The result behaves identically to a feature: the same design-only gates, the same folder-note shape, the same review flow. The asset's kind is the `spec_asset_type` key on its own status folder-note, not the folder it sits in, so assets of a type may be placed anywhere under the product — including inside another asset's folder. A type's docs are covered automatically by the product's existing behaviour-keyed review classes (their globs already span every asset folder) — declaring a type never touches `review.classes`.

---

## What are the gates and how do they advance?

Every asset but a release is design-only: its status folder-note carries `spec_design_done`, `spec_released` and the `spec_cancelled` overlay, and nothing else. `spec_design_done` is **derived** — it closes once the asset's start document (`design.md`, or a bug's `bug.md`) reaches `spec_stage: approved`. The asset then waits for a release (`awaiting-release`, `in-release` once an open release lists it), and `spec_released` is set when you tick `Publish` on the release that carries it. Implementation, plans and tests happen only in a release, whose folder is `releases/<NNNNN>/` (five digits) — each time `spec.catalog-coordinator` enacts a ticked `Start release` row it creates the next numbered folder and moves the closed releases still sitting in `releases/` into `releases/archive/`, so only the open release stays at the top of the folder — and only a release note carries the full ladder of six gates: `spec_design_done` (true from creation), `spec_plan_done`, `spec_develop_done`, `spec_tests_passing`, `spec_built`, and `spec_released`, each requiring every earlier one. Its plan gate is derived: it closes once the release's `code-plan.md` is approved or cancelled, or the product's `# Coordinator rules` waive the code plan — an absent `code-plan.md` without that waiver keeps it open, and the build waits until you tick `Write code-plan` or declare the waiver. Its develop and tests gates close on accepted reports and a merged build; `spec_built` marks the build as tested and merged but not yet published; `spec_released` is set when you tick `Publish`. Deciding when a gate is ready, and calling `/lazy-spec.flip-gate` to move it, is `spec.asset-coordinator`'s job — it wakes on a commit that changes the asset's folder-note, clears its active-job marker, or lands a review approval on one of the asset's own docs once that commit reaches the daemon's own checkout, reasons from its playbook set, and narrates what it's waiting on in `# Status brief`. Because the daemon typically runs in a different checkout than the one you edit in, a wake needs your gesture committed AND pushed first, and the coordinator's own answer needs its commit pushed and pulled back to you — not an instant round trip. To flip a gate manually yourself, run `/lazy-spec.flip-gate <asset> <gate>`; the skill confirms with you, then the primitive performs the flip unconditionally (it does not check the gate's readiness itself — it refuses only an unknown gate name, a gate the note's own ladder does not carry, opening a middle gate on a design-only note, and any flip on a cancelled asset other than the un-cancel itself). The `spec_cancelled` overlay is the one gate that does more than a boolean flip; see the question on cancelling an asset below.

---

## How do I move an asset forward — do I edit the gate frontmatter directly?

No. Gate frontmatter is managed entirely by `/lazy-spec.flip-gate` (interactive, or `spec.asset-coordinator` calling it non-interactively once it decides a gate is ready — `lazy-spec.gate-tick` itself no longer touches a gate at all). Editing it by hand bypasses the side-effect the primitive writes on every flip — the `spec_<gate>_at` moment stamped beside the gate (and dropped on `--off`), which the coordinator's staleness rule reads. The gate's own state lives only in the frontmatter boolean now; the flip's reason (with an `auto:` mark when the coordinator called it) is recorded in the run log, not in a note callout on the folder-note itself. Always use `/lazy-spec.flip-gate` for a manual flip; pass `--off` to regress a gate.

Similarly, a doc's per-file stage (`spec_stage` on `vision.md`, `use-cases.md`, `design.md`, `ui-design.md`, `test-plan.md`, `bug.md`, a release's `code-plan.md`) is always changed through `/lazy-spec.set-stage`, never by hand-editing frontmatter. That skill rewrites `spec_stage`, mirrors the matching `spec/<stage>` tag in the same edit, and on an approval stamps `spec_approved_at` on the doc — the writes never happen separately. No history line is written: `# History` is reserved for what you commanded, what the experts finished, what you answered, and halts. Every stage write also cascades to the doc's own markdown attachments (files carrying `spec_owner_doc` back to it) — an attachment has no lifecycle of its own, so its `spec_stage` is always a mirror of its owner's, updated in the same commit, except while the attachment sits in its own review. Landing `approved` on a living doc (a type carrying `stages: true` and `append_only: false` — `design.md`, `bug.md`, `tech.md`, `architecture.md`, and the vision docs) also triggers the decision-promotion primitive automatically, lifting any inline `[!decision]` blocks into the sibling `decisions.md` registry in the same step.

---

## Does `/lazy-spec.set-stage` also touch a doc's markdown attachments?

Yes, automatically. A markdown attachment — a file carrying `spec_owner_doc` pointing back at the doc, e.g. a note an expert dropped beside `design.md` — has no per-file stage of its own: `/lazy-spec.set-stage` cascades the new `spec_stage` and its `spec/<stage>` tag onto every sibling attachment in the same commit, skipping only an attachment that is currently in its own review (the coordinator re-stamps that one once its review finalizes). You can't target an attachment directly — running the skill on one refuses with "document is an attachment of `<owner>`" and points you at the owner document instead.

---

## What does the `deferred` stage do, and how do I get a parked document moving again?

`deferred` is a sixth `spec_stage` value alongside `empty | draft | approved | rejected | cancelled` — a park, not a review outcome. Run `/lazy-spec.set-stage <doc> deferred` on any stage-bearing document, at asset level or at a product/vault system-document level, and nothing acts on it automatically afterward: no gate closes on it, the coordinator never promotes it by review result, replaces it, or edits it, and the wiki, when that plugin is installed, keeps it in view: the wiki scope covering your catalog curates `draft`, `deferred` and `approved` documents alike (`/lazy-spec.install` seeds that default for the scope), and the topics index shows `[spec_stage: <stage>]` beside each entry, so a parked document reads as parked without being opened. A document that `/lazy-spec.sync-with-code` creates from scratch is not parked: it is born `draft`, and an asset the code implements in full is then marked done (see the question on that skill below).

A committed edit to a parked document that changes its frontmatter or its folder-note wakes its owning coordinator the same as any operator edit — the folder-note's gates and status brief stay current — but the document's own content is left alone. An edit that changes only the body text of an asset's document (the status folder-note and the two report journals excepted) wakes nobody. There are two ways out. `draft` brings it back: either tick the `Review <doc>` row on the folder note (ticking it on a parked document moves it to `draft` and opens its review in one action), or run `/lazy-spec.set-stage <doc> draft` yourself. The `Review <doc>` row is not special to parked documents: the coordinators hang one for every reviewable document that is outside review, in any stage except `cancelled`, and take it down while a review is running. A tick on a document that has no prose yet — only the untouched template — launches nothing: the box is unticked, the stage stays where it was, and `# Status brief` says the document is still empty and waits for your text. `/lazy-spec.set-stage <doc> cancelled` abandons it where it sits — except an asset's start document (`design.md`, `bug.md`), which is cancelled only together with its asset (see the question on cancelling an asset below). Asking for any other stage on a parked document — `approved`, `rejected`, `empty` — is refused.

When every stage-bearing document under an asset ends up parked this way, the asset's own folder-note picks up a matching asset-level state, `spec_state: deferred` — decided purely from the documents' own stages, whatever else the note happens to hang (an open launch row, a pending question, or nothing at all) — and its folder paints grey instead of the orange `waits-operator` colour: a parked backlog reads differently at a glance from an asset that's genuinely waiting on you to act. One live (non-parked) document among the rest is enough to put the asset back on the ordinary state table, where the parked documents simply close nothing. This `spec_state` value is distinct from the per-document `spec_stage: deferred` described above — one is the asset's own derived status (what the coordinator and the icon registry read), the other is a single document's park state — and `/lazy-spec.audit` treats both as legal, unrelated values.

---

## Why is my product's folder orange in the tree?

The product's own note carries one signal, `waits-operator`, so the tree shows which product is waiting on you. It is raised whenever any asset the product counts, at any depth of its group folders, or any release in its `releases/` folder is in the `waits-operator` state. Nested products and cancelled children take no part. The product folder then paints `#fdba74` instead of its own colour (the neutral grey, or the colour you gave it in `/lazy-spec.product-config`). Once nothing under it waits on you, the signal is removed on the next refresh of the product note's counter region and the folder returns to its own colour. No other signal ever reaches a product note, and the catalog's own note never carries one. Open the asset or release that waits to see what it asks of you.

---

## I ran `/lazy-spec.flip-gate` but the gate refuses to flip. What is blocking it?

For an ordinary gate the primitive refuses in four cases only. `spec_cancelled: true` freezes every gate in either direction except the un-cancel itself — run `/lazy-spec.flip-gate <asset> spec_cancelled --off` first, then flip. A gate name outside both ladders is refused as unknown, a gate the note's own ladder does not carry (an asset gate on a level note, or the reverse) is refused, and opening `spec_plan_done`, `spec_develop_done` or `spec_tests_passing` on any note but a release's is refused, since a design-only asset has no such gate. Gate readiness is not enforced by the primitive itself; it will flip whatever you ask, so an out-of-order flip is a mistake it will not catch for you. Before flipping by hand, wait instead — if the underlying condition genuinely isn't met yet, `spec.asset-coordinator` won't have flipped it either, and its reasoning (surfaced in the asset's `# Status brief`) says why.

---

## What happens when I cancel an asset or a release, and can I undo it?

Cancel with `/lazy-spec.flip-gate <asset> spec_cancelled` — the overlay abandons the asset together with its documents, in one commit or not at all. The run stops every review in the asset's folder and removes its banners, moves every staged document — the start document (`design.md` or `bug.md`) included — to `cancelled`, and cancels the asset's running job last, recording it as the last job with outcome `cancelled`. On a release it also repaints the member assets as design-done and awaiting a release, and wakes them. A cancelled asset's gates are frozen; the one flip it still accepts is the un-cancel.

`/lazy-spec.flip-gate <asset> spec_cancelled --off` undoes it. Each document the cancel marked returns to the stage it had: `empty`, `deferred` and `rejected` as they were, `draft` back to `draft`, and `approved` back to `draft` with its review reopened at the writer round, so the document is re-approved rather than silently trusted. Reviews the cancel stopped resume, and every derived gate whose document left `approved` turns off again.

The cancel is refused, with nothing written, when the asset's running job could not be cancelled or a review in the folder could not be stopped — find the job with `/lazy-expert.list-jobs` or the review with `/lazy-review.status`, settle it, and cancel again. A published release is frozen and a release in `releases/archive/` is closed history, so neither can be cancelled or restored; the un-cancel is also refused while another release of the same product is open, since only one release is open per product at a time. When every member of an open release is cancelled or released, the catalog coordinator cancels that release itself; if the cancel is refused, the release stays open, the reason lands in its `# Status brief`, and the attempt repeats on the next wake.

An asset's start document is never cancelled alone: `/lazy-spec.audit` reports a `cancelled` start document under an asset that is not cancelled as a FAIL, and the same for an asset flagged cancelled whose folder still holds a staged document not at `cancelled` or one still in review — the flag was written without the cancel that carries the documents with it. A product's `architecture.md` can never be `cancelled`, and `/lazy-spec.audit` fails it always.

---

## Why did my asset's `spec_design_done` gate flip on its own?

`spec_design_done` is a derived gate, not something you flip by hand. Once `design.md` (or `bug.md`) reaches `spec_stage: approved` and that approval commit has reached the daemon's own checkout, `spec.asset-coordinator` wakes directly off that approval — the daemon also watches sibling docs, not only the asset's own status folder-note, so approving `design.md` reaches the coordinator on its own, no other folder-note activity or manual nudge required. The coordinator promotes it via `/lazy-spec.set-stage`, sees the corresponding gate's readiness now holds, and calls `/lazy-spec.flip-gate --auto` itself. The same mechanism closes a release's `spec_plan_done` once the release's `code-plan.md` is approved or cancelled, or the product's `# Coordinator rules` waive the code plan (an absent plan without that waiver does not settle it). The flip itself is committed under the coordinator's own identity and only becomes visible in your own checkout once you pull it back. A release's develop and tests gates close on the accepted reports of its build, and an asset's `spec_released` on the release's `Publish` tick, as does the release's own. `lazy-spec.gate-tick`, the background daemon worker, is uninvolved in any of this — it only polls active-job markers and structurally checks the note. It does not open reviews either: when a release's build or test job finishes, the coordinator opens the review on the report the job wrote (`code-report.md`, `test-report.md`) on the `job-done` wake that same poll raises.

---

## I re-approved a document. Why did the documents written from it stay approved?

Because a re-approval never sends another document back to work. A `ui-design.md` or a `test-plan.md` stays `approved` when the `design.md` it was written from is re-approved, and the gate it closed stays closed. The one gate a re-approval does turn off is the asset's own `spec_released`: when the start document (`design.md`, or a bug's `bug.md`) of an already released asset is re-approved, the coordinator turns `spec_released` off and the asset waits for the next release with its new document — the released version keeps the tag it shipped with. A `research` asset is the exception: its re-approved `design.md` leaves `spec_released` as it is. What catches a real disagreement is the coherence check described in the next question: it compares the re-approved document with its approved neighbours and hangs a conflict only where two documents actually promise incompatible things. Apart from that, a gate turns off on its own only when a document that closed it re-enters review or is rejected, so it is no longer `approved`.

---

## What is the fuchsia folder and the `## Conflicts` group in `# Gates`?

After every approval and re-approval of a document, the coordinator runs a coherence check: the `spec.coherence-checker` agent reads the approved document and its approved neighbours and lists every contradiction it finds — two documents promising incompatible things, never a gap, an omission or a difference in detail. The neighbours are the documents the wiki links to and from it, together with the system documents of its product, the parent product and the nested products. Without a wiki scope over the spec catalog only those system documents are compared, and `/lazy-spec.audit` reports an INFO suggesting a wiki scope. Only contradictions the approved document is part of are reported. Draft documents are not compared, and released assets are compared like any other.

Each conflict hangs as a `[!warning] Conflict with …` callout in the `## Conflicts` group of `# Gates`: the title links the documents it disagrees with, the body is one sentence naming the contradiction (written in the language configured for the approved document's product, not necessarily the language the documents happen to be written in), and two boxes follow. The callout hangs on the folder-note of every document involved, each time on behalf of the document that lives in that folder. A folder with an open conflict turns fuchsia; only a halted asset's red outranks it.

- Tick **`Resolve here`** to take down that one conflict and send that one document back to its writer with the conflict as the instruction, then through its review. The other documents are not touched; once the document is approved again, it is checked again.
- Tick **`Not a conflict`** to take down that one conflict and its copies on the other notes; any other conflict between the same documents stays. The pair is not raised again until one of the two documents is re-approved.

A conflict blocks nothing — no gate, no row, no `Rebuild`, no `Publish`. It only marks the place where two documents disagree until you resolve or dismiss it.

---

## Can I ask `spec.asset-coordinator` something directly, or does it only react to gate transitions?

Yes, two ways, both on the asset's own folder-note. Write anything into its `# Coordinator commands` section and the coordinator treats it as an operator instruction the next time it wakes on that asset — it unfolds your ask into a numbered mini-plan in the same section, marking each step's progress, and once every step finishes (or one fails and the chain locks) clears the plan and lands a single `# History` line saying what the command did or where it stopped. A command runs even on a halted asset — halt only silences automatic dispatch, never a direct instruction.

The second way is answering one of the coordinator's own `[!question]` callouts — tick the option you want and it acts on that answer, then removes the callout and records the choice in `# History`. Both surfaces are the coordinator's own pen; you never need to hand-edit the rest of the note to get its attention. When a decision doesn't follow unambiguously from its playbook and the rule layers in scope, the coordinator does not guess or act "just in case" — it raises exactly this kind of `[!question]` with concrete options and stops on that asset until your tick.

A product folder-note and every container folder-note under it (`bugs/`, `changes/`, and any folder you add or name with `--path`) may also each carry their own `# Coordinator rules` section. Features, content and research assets sit straight in the product root. The coordinator reads the whole chain top-down (playbook, then the level note of every enclosing product, outermost first, then the product's own, then every container note down to the asset, then the asset's own `# Coordinator rules`) before it decides anything on that asset. Writing a constraint at the product or container level applies it to every asset underneath without repeating it on each one; leaving the section empty (or absent) is normal until you actually need a group-wide rule.

Request routing — deciding whether a submitted request attaches to an existing asset or spawns a new one — is handled by a sibling persona, `spec.catalog-coordinator`, not by `spec.asset-coordinator`; see the requests-inbox question below for how that works.

---

## I ticked two options on a coordinator question, or both boxes on a conflict callout. What happens?

Nothing is applied. The options of one question exclude each other, so a question ticked more than once is no answer: the coordinator unticks every option of it, keeps the question in place, writes one line under the options (in the note's language) saying that several options were ticked and none was applied, and records no history line. A conflict callout works the same way: with both `Resolve here` and `Not a conflict` ticked, neither fires, both boxes are cleared and a line asks you to tick one. The one exception to counting is a request's routing question, which offers an attach and a spawn for each existing asset: one tick per asset is an answer, and only two ticks that settle the same asset contradict each other. The coordinators clear contradicting ticks on any wake that finds them, including a wake that another, singly ticked question further down raised. Tick one option and commit again.

When you tick several rows in `# Gates` that do not contradict one another (for example two launch rows), they are not a problem: the coordinator enacts them top to bottom in the order they stand in the note, and takes off any row whose precondition no longer holds once it gets there.

---

## A release's build report is waiting on me. What can I decide?

A finished build (or a continuation of one) submits the release's `code-report.md` into review with the release implementer as its writer, so the report is discussed with the expert that built it. You decide once: accept the report as it is, or fix it by your remarks. Accepting closes the release's `spec_develop_done` gate and merges the build's branch. A fix comes back in one of two forms. `sent-back` means the implementer reworks the last build: a continuation is dispatched on the same branch with the report's discussion as its task, and the build keeps its number. `sent-to-plan` means the build is not reworked: the coordinator returns `code-plan.md` to `draft`, reopens its review with your remarks on that build, turns `spec_plan_done` off, and once the plan is approved again starts a new build from that unmerged branch, with no `Rebuild` tick needed from you. A continuation that fails (an error, a dead or cancelled job) does not fail the build: the build stays open with its branch, `# Status brief` names the failure, and the `Rebuild` that follows closes it. On a published or cancelled release a fix is refused and nothing is dispatched; the change goes into the next release. The testing stage writes a report only (`test-report.md`) and puts nothing into the repository.

---

## A release plan came back as `sent-to-source`. What happens to it?

A validator of a release's `code-plan.md` or `test-plan.md` found that the plan decides something its own source document does not hold, and that the plan's variant is the better one. The plan is right and the document the validator judges by must change: the architect's `architecture.md`, the designer's `design.md` of an included asset or of the product, or the ui-designer's `ui-design.md`. The review closes on its own with `review_result: sent-to-source`, with no gesture from you, and keeps only the validation sections that asked for the fix; each names the document to change and the plan's variant.

The release's coordinator then writes one `[!todo]` command into each named document, telling its writer to take the plan's variant in, and opens that document's review at the writer round. A document already under review gets the command alone. When every named document is approved again and out of review, the coordinator submits the plan for review again: you approve it once more, and every validator checks it against the documents as they now stand. If a kept section names no document, or names one that does not exist, nothing is written or submitted; `# Status brief` names the section and the plan's review is yours to fix by hand.

---

## Can I drive an asset through its gates without the daemon running?

Yes — run `/lazy-spec.drive <asset-note-path>` (or a bare product-relative path token of any depth — a slug on its own for an asset at the product root; with no argument at all it lists every live asset and asks you to pick one). It is a no-daemon session orchestrator: on a checkout where the runtime daemon isn't acting on this asset, it drives the whole ladder in one continuous session by reading the same `lazy-spec.coordination-playbook.md` law `spec.asset-coordinator` follows under the daemon. You speak a word — tick a checkbox, answer a `[!question]`, write a `# Coordinator commands` line — and the skill translates it into the exact gesture an operator would make (never a decision of its own), commits it, wakes the coordinator through the same CLI the daemon's git-watch routine uses, and pumps whatever expert job results to completion with a local manual pump, looping until the ladder settles. It refuses to start while a live daemon could act on the same checkout — the two are mutually exclusive against the same asset, never run in parallel.

The note you point it at doesn't have to be an asset's own status note — a product's level folder-note or the catalog root's own level note work too, and the session then drives that LEVEL through its five level gates under `spec.catalog-coordinator` instead of the asset ladder; the dialog loop (tick / answer / command) and the daemon-liveness refusal work identically either way. Before ticking a box whose dispatch reads `design.md`, you can run `/lazy-spec.sync-with-code <asset>` first as a pre-step — its asset mode (see the next question) reconciles that asset's documents with the current code before you commit to trusting them mid-session. Re-running `/lazy-spec.drive` on the same note always resumes rather than restarts — it settles anything left over from an interrupted session (a job that finished while nobody was watching, uncommitted hand-edits) before showing you the next menu.

---

## How do I record a design decision, and does the plugin write `decisions.md` for me?

Never by hand-editing `decisions.md` — always through `/lazy-spec.record-decision`, an interactive wrapper over four operations: `add` a new entry, `supersede` an older one with a new entry that marks it superseded, `obsolete` an existing entry with a reason, or `promote` — transfer decision blocks already written inline in a `vision.md` / `design.md` / `bug.md` / `tech.md` / `architecture.md` body out into a sibling `decisions.md` registry. `decisions.md` itself lives at one of three levels, resolved along a placement ladder: `<asset_dir>/decisions.md` for a feature/change/bug's own forks, `<spec_path>/decisions.md` for a product-wide decision, or `<content-root>/decisions.md` for a decision about the project as a whole (the system pair, or a cross-product concern) — the file need not exist yet at any level; the first record lazily creates it. Before recording a new decision, the skill holds you to a three-part weight test: a real fork existed, reversing it is expensive, and the "why" is unrecoverable from the artifact itself — a cheap, reversible, or self-explanatory detail isn't worth a record; per `spec.decisions.md`, the justification belongs only in the decision record, never restated in the surrounding design prose.

Most decision blocks never need the manual `add` path. `/lazy-spec.create-asset` and `/lazy-spec.create-from-code` already mark a genuine fork the clarification or the code evidence settles — while authoring `vision.md`, `design.md`, or the product-level docs — as an inline `[!decision] <thesis> #spec/decision` callout whose body is the justification in plain prose — no `Why` / `Rejected` labels, no list of alternatives — right where the fork was made. `promote` then happens automatically too: once a living doc (`vision.md`, `design.md`, `bug.md`, `tech.md`, `architecture.md`) is approved via `/lazy-spec.set-stage`, that step calls the same promote operation itself, lifting those inline blocks into the sibling registry without you running `/lazy-spec.record-decision` at all — the manual path exists for adding a decision straight into the registry, or for promoting a doc that skipped the usual approve step. A `promote` call refuses on a plan or report (neither originates decisions), and on a cancelled, halted, or released asset.

---

## Why did `/lazy-spec.set-stage` refuse to approve my document with a "decision-candidate" message, or why does `/lazy-spec.audit` flag an approved doc as carrying an unfolded one?

An expert producing code, data, or a report may drop a `[!decision-candidate]` callout in that report when it takes a product call the job wasn't told to make ("used X instead of Y") — a signal for you to accept or reject, never a decision applied on its own. An expert writing a document under review never raises one: it asks a `[!question]` about a product fork instead, and settles calls about the document itself on its own. A candidate reaches a living document only when the coordinator carries an accepted one over from a report. Asking `/lazy-spec.set-stage <doc> approved` on a document that still carries the callout, ticked or not, is refused outright: approving would ship a questionnaire instead of a settled document. Fold it first — a document still inside its own review loop takes the candidate through the loop's ordinary rounds (your tick reopens the round, the writer folds the verdict, the loop's own finalize refuses the doc while a candidate remains); a document already finalized needs its review reopened at the writer round (`/lazy-review.start`) so the writer can fold the carried, already-answered callout before you set the stage again. `/lazy-spec.audit` catches the same gap after the fact: "Unfolded candidate in an approved document" (FAIL) on any living doc, or any document carrying `review_result: approved` / `approved-with-concerns`, that reached that state with a `[!decision-candidate]` still in its body — this check is scoped to living docs; the same marker in a tool's report (`code-report.md`, `test-report.md`, …) is a standing to-do, not a finding. A sibling check, "Unmaterialized asset proposal in an approved document" (WARN), catches the matching gap for an `[!asset-proposal]` callout the coordinator's post-acceptance materialization never picked up — wake the asset's coordinator with a `# Coordinator commands` line naming the proposal to get it scaffolded, linked, or reopened.

---

## What does `/lazy-spec.sync-with-code` actually change?

It brings the spec tree in line with the code, which it treats as the truth. The scope is the whole tree (no argument: every registered product that has a source binding), one product together with the products nested under it (a product key, or a source path under one), or a single asset (its status folder-note, its directory, or `<product> <product-relative-path>`). For a product the run reads the source commits that landed since the last sync; `--full` compares every document in scope with the current code instead, and a product with no checkpoint yet always runs full.

Per product it reconciles every authored document: `vision.md`, `design.md`, `architecture.md`, `use-cases.md`, `ui-design.md`, the product `tech.md` and each folder-note's one-line `# Summary` description. A statement the code made false is corrected, and behaviour no document described is written down, in the language the document is already written in. Beyond that it creates an asset for a feature-sized unit of code that no asset covers, deletes an asset whose code is gone, and marks a recorded decision the code has abandoned as obsolete (through the decisions registry, never by editing `decisions.md`). Hand-written sections such as goals and principles are touched only to correct a statement that is now false, and design, vision, use-cases and ui-design documents never gain source URLs or code names. `tech.md` stays inside its stack, versions and platforms sections — what the manifests and configuration prove — and never receives architecture narrative. A code-level change nothing user-visible follows from lands in no document.

Before touching an asset that holds an approved document, it asks once for the whole asset (never once per document): `update` applies every finding with the approved documents keeping their stage, `leave` skips the asset this run, and a later `--full` run finds the same drift and asks again.

An asset can also be ahead of the code rather than behind it: a recorded decision promoted from an approved design, together with the document sections that state the same design, describes behaviour the code has not reached yet. Rewriting those to match the code would discard a reviewed design, so the run asks once per such asset, whatever its documents' stages read: `update` brings the asset in line with the code and marks its design records obsolete, `keep` leaves the asset untouched this run and lists it in the report as ahead of the code. The question is asked again on the next run that finds the same gap, so a design the code is still working toward is never rewritten without your `update`. Nothing else is asked per edit.

Nothing is committed on its own. The run leaves every rewrite, created or deleted asset, obsoleted decision and sync checkpoint uncommitted, shows you a summary and the diff of every path it wrote, and commits only after you have read it and said yes as a whole; a rejected diff is reverted path by path, checkpoints included, so the next sync sees the same window again. Any document the run creates from scratch is born `draft` (`spec_stage: draft` with the matching tag), because its code already exists. Statuses then follow the code: the scan labels each design-only, not yet released asset `[DONE]` (the code implements every behaviour its documents describe) or `[PARTIAL]`. Every `[DONE]` asset and every asset the run created is marked done: its documents are approved, its design gate and its released gate close, its history records a line saying the code implements it, and its `spec_state` reads `done`. No release, version or tag is created for it. A `[PARTIAL]` asset, a cancelled asset and an asset you answered `leave` for keep their statuses. A document the run only edits keeps its stage until then.

The run cannot pass over an asset in silence, even when you ask for a single asset. Every unreleased asset it covered ends either marked done or kept as it is for a named reason: partly implemented, no code, left by you, or a refused stage change. A `deferred` asset needs that verdict like any other. Until each one has it, the run neither finishes nor commits, and its report lists every kept asset with its reason. Releases, research and cancelled assets need no verdict. Diagrams are refreshed, never created: a fence is redrawn only when the heading directly above it was rewritten.

It proposes no gate flip: every release gate except `spec_released` is derived and closed by the coordinator, and a design-only asset's `spec_released` is the done-marking described above. It does propose a `spec_stage` correction when a document's stage is objectively wrong against the code — always via a confirmation, never silently. A folder holding authored documents but no status folder-note gets one scaffolded, asking only which asset type it is when that cannot be read from where it sits. The skill no-ops on a design-only product that has no source binding, and it always finishes by running `/lazy-spec.audit` so you see whether the sync introduced any structural issues.

Given one feature, change or bug asset instead of a product key, `/lazy-spec.sync-with-code <asset>` runs the same reconciliation on just that asset, always in full, against the owning product's code, and writes no checkpoint. It has no scheduled routine of its own; it runs on demand, as a pre-step inside `/lazy-spec.drive`, or as a check `spec.asset-coordinator` makes before a gate-flip or status-brief decision that depends on code state.

---

## How do I find capabilities my code already has that the spec tree doesn't cover yet?

Run `/lazy-spec.coverage <product>` on a code-bound product. It reads the code side from two existing knowledge maps — the structure map and the domain-group tree, each queried for bounded slices rather than swallowed whole — compares that against what the spec tree already documents (every status folder-note's `# Summary` line), and reports uncovered capabilities as a gap list, each with a proposed category (`feature` by default, `bug` when the evidence looks like a defect, `change` when it modifies an already-documented asset) and a proposed slug.

Nothing is written to the spec tree without you confirming it — per gap, you're asked whether to materialize it via `/lazy-spec.create-from-code`, get a printed `[!asset-proposal]` block to paste into a living doc yourself, or skip it. On a design-only product (no source binding) it reports plainly that there's nothing to gap-scan rather than inventing a comparison. When neither knowledge map is configured for the repo yet, it still runs a shallow fallback scan over the source tree so the report isn't empty for no reason.

---

## Can I pull design content from another repo instead of writing everything locally?

Yes, via the `spec` settings section's `upstream` sub-key — a configured foreign git repo mirrors into `upstream/<repo-key>/` outside your product hierarchy. Every mirrored unit gets its own note with a live status (`new` / `drifted` / `in-review` / `postponed` / `processed` / …); ticking its `# Actions` checkbox turns the current state into a request that the usual review-and-routing loop carries into as many asset spawns, attaches, or `reference` links as the design actually needs, in whichever products it belongs to. Run `/lazy-spec.upstream-run` to force a fetch/detect pass now — it mirrors and diffs every configured unit, opens a request for any unit whose checkbox was ticked in a prior commit, and unfreezes an `in-review` unit once its linked request's review has concluded — or let the daemon-registered `lazy-spec.upstream-tick` routine do the same pass on a schedule; running the skill by hand and waiting for the routine produce identical results. It never dispatches an expert job itself — a landed request enters the standard review pipeline on its own schedule. Configuration is a hand-edit of the `spec` settings section's `upstream` sub-key.

If the summary says the pass failed, it names which part: `units_failed` or `sources_failed` lists a unit or a source that raised (its message is in `errors`; every other unit and source was still handled, and the next pass retries the failed one), and `writes_failed` means the `upstream/` folder's own note (`root-note`) or the resume position (`cursor`) could not be written, usually a read-only or full disk. Free the path and run the pass again — until the cursor is written, every pass starts from the same unit. A failure of this kind makes the run exit with a non-zero status; a plain per-source fetch failure is still only listed in `errors`.

---

## What is the requests inbox and how does an idea become an asset?

The vault-root `requests/` folder is the intake inbox. Run `/lazy-spec.create-request` with a raw idea; the skill asks three to five wizard questions to clarify scope, outcome, and constraints, then writes a body-only Markdown file at `requests/<slug>.md` — or, when you hand it files with the idea, a folder request (see the next question). It never sets frontmatter itself, that lands automatically once the request enters the review loop. Once the request is applied it moves to `requests/archive/`.

Once the request body is approved during review, `spec.catalog-coordinator` wakes at the terminal group of that review cycle and takes over the routing. That is the sibling persona that runs on the catalog root — the level note sitting above every registered product — rather than on any one asset, because only from there is every product visible at once; `spec.asset-coordinator`, which owns each individual asset's own status folder-note, never receives that wake and never writes into a request's `# Routing` section. The routing coordinator first labels the idea's class, then searches the vault for plausible attach targets — ranking existing features/changes/bugs by how closely their own design or bug doc overlaps the request's wording and title — and always surfaces its proposed routing from that search — spawn a new asset, attach to an existing one, mark an asset that already covers it as the reference (with its reasoning stated in the same block), or a mix — as an explicit `[!question]` confirmation you tick before anything is materialized. You can also edit the proposed routing block directly instead of just accepting or rejecting it.

The option you tick on that routing question is the decision that gets applied. On the coordinator's next wake each ticked line is moved into the request's routing-decision block, replacing any line the block held for the same asset, and the answered question is retired; if you approve the request before that wake, the apply step folds a ticked question it still finds the same way before it reads the block. So a tick is never lost, and the block carries only settled lines. Ticking two options that settle the same asset contradicts itself and applies neither — see the question on contradicting ticks above. A request that was rejected tells you how to re-open it; once re-opened it keeps only the `request/draft` tag, not its earlier accepted or rejected one.

Applying the decision never seeds document prose anywhere. A **spawn** creates only the asset's folder and its status folder-note, carrying the request's attribution — no `vision.md`, no `design.md`, no review opened yet. Every document the asset gets, `vision.md` and `design.md` included, is created later, one launch-checkbox tick at a time: ticking a `Write <doc>` checkbox seeds an empty skeleton at stage `empty`, copies the folder-note's request attribution onto it, and opens review on it. An **attach** works the other way — it stamps the request's attribution onto the existing target's own primary doc (`design.md` for a feature/change, `bug.md` for a bug) and re-opens review on that doc, without touching its existing content. Either way, the request body itself is never copied into any doc, whole or in sections — the doc's own review writer reads the linked request directly from its job context when it drafts the real prose. A **reference** decision writes nothing onto the target at all — it just links the request to the asset that already covers it. The whole pipeline runs without you hand-editing any frontmatter.

---

## Can a request come with pictures, PDFs or other files?

Yes. A request takes one of two forms: a single file `requests/<name>.md`, or a folder `requests/<name>/` holding the note `<name>.md` with attachments beside it, subfolders included. Pass the files to `/lazy-spec.create-request` and it builds the folder for you, copying the files so the originals stay where they are. You can also build the folder by hand; the note must carry the folder's name.

The attachments stay yours: experts open them and never edit, rename, move or delete one. The experts who review the request receive the list of its attachments, and so do the experts who later write documents attributed to it. `/lazy-spec.audit` warns about a folder in `requests/` that has no note of its own name, because nobody opens it as a request, and fails when a file and a folder hold the same name.

If you set the project up before folder requests existed and yours is never picked up, run `/lazy-core.setup`: its migration step teaches the request routines and the review classes the folder form.

---

## Can another repository send a request into my catalog?

Yes, through the incoming folder. A sender outside your repository must not write into `requests/`, because an uncommitted file appearing there halts the runtime. It leaves its delivery in `requests/.incoming/` under the catalog instead, which git ignores. `/lazy-spec.install` creates the folder and registers the `lazy-spec.request-incoming` routine that watches it. Re-run install after a plugin update to get both. To put the folder somewhere else, even outside the repository, set `spec.request_incoming_dir` and re-run install. The requests folder itself, a folder around it and a place in its archive are refused.

A delivery is a folder `<name>/` directly in the incoming folder. It holds the note `<name>.md`, any attachments, and a `.folder-manifest.json` written last that lists the path, size and SHA-256 of every other file. The note's frontmatter needs a `request_id`, unique per delivery and unchanged when the sender sends the same delivery again. Nothing takes the folder until it matches its manifest.

A complete delivery becomes a request under `requests/`, committed, with its review opened. A `request_id` the catalog already holds creates nothing. A delivery whose `request_supplement_to` names an earlier folder request that is not applied yet joins it as attachments. If that request was already applied, the delivery becomes a new request that links to it. A delivery that cannot be taken moves to `_quarantine/errors/` inside the incoming folder, and an incident carries the reason. Delete it, or repair it and move it back, and the incident closes. `/lazy-spec.audit` reports an incoming folder that is missing, not ignored by git, in a refused place, or not the one the routine watches.

---

## Where did my request go after it was applied?

It moved to `requests/archive/`, whatever the outcome: accepted, accepted as a reference only, or rejected. `requests/` therefore shows only what still waits for work. A folder request moves whole. The routing block may carry a `request name=<slug>` line that renames the request on the way; without it the request keeps its name. A name the archive already holds gets a `-2`, `-3` suffix, and nothing there is overwritten. Links to the request in your spec catalog are rewritten in the same commit.

Nothing processes the archive. To re-open a rejected request, move it back to `requests/`, set `request_status: draft` and delete `review_result`; the open routine then starts its review again. Requests applied before the archive existed are moved by a migration step that `/lazy-core.setup` runs after you update.

---

## An expert proposed a new asset and I accepted it. What does the new asset start with?

When an expert's `[!asset-proposal]` callout asks to create an asset and you accept it, the coordinator makes the asset's folder and its status folder-note and nothing more: no document is seeded and no review is opened. The new note is linked to the document the proposal stood in, its `# Summary` opens with the description the proposal gave, and the new asset's own coordinator is woken right after the commit, even when the asset belongs to another product than the release that raised it, so its first `Write` row appears. From there the asset follows the usual path: each document is launched by ticking its own checkbox. An asset that an earlier version of the plugin left bare is linked and woken by a migration step that `/lazy-core.setup` runs after you update.

---

## How should a spec doc link to code? My link opens an empty note instead of the file.

A product's code lives in the same repository as its spec catalog, so a code link is a plain in-repo link written from the repository root with a leading `/` — `[chapter.py](/src/chapter.py)` — and it points at a file. A link to a folder makes Obsidian create a new, empty note of that name; name a folder in backticks instead (`` `src/chapter/` ``). The `lazy-spec.source-url` primitive builds every link the skills write in exactly this form. Run `/lazy-spec.audit <product>` to find the ones that don't follow it: it reports root links to folders, root links to files that no longer exist, and leftover forge URLs pointing into this repository, each with its fix.

A root link always opens the file as it is in the current tree. In a spec mirror pulled into another repository, where the code is not copied, the link does not resolve.

---

## `/lazy-spec.audit` is reporting "old-model artifact" on my status folder-note. What does that mean?

An older version of the plugin used a `gates:` dict, a `stage:` key, an `awaits_human:` field, or a `## Workflow` section on asset folder-notes. The current model uses flat boolean fields directly on the folder-note frontmatter — `spec_design_done` and `spec_released` on every asset, plus `spec_plan_done`, `spec_develop_done` and `spec_tests_passing` on a release note only — plus the `spec_cancelled` overlay. `lazy-spec.audit` treats any of the old-model fields as a hard error rather than trying to migrate them — there is no migration path, only a strip.

Run `/lazy-spec.audit <product>` — it names each obsolete field and the verb that strips it (`"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> note-drop-key <asset_dir> <key>` for an unrecognised `spec_*` key); the audit itself writes nothing.

---

## `/lazy-spec.audit` reports a `state-*` finding on an asset. What does it mean and how do I clear it?

An asset's status folder-note carries a `spec_state` token (`draft`, `in-review`, `awaiting-release`, `in-release`, `implementation`, `testing`, `done`, `waits-operator`, `deferred`) that the owning coordinator rewrites on every wake that rewrites `# Status brief`. The audit reports a FAIL when that token contradicts the asset's documents or gates: `state-not-deferred` / `state-deferred-live` (every document is parked but the state is not `deferred`, or the state is `deferred` while a document is not parked), `state-not-in-review` / `state-in-review-idle` (a document is in review but the state says otherwise, or the state says `in-review` with no review running), and `state-not-done` / `state-done-unreleased` (`spec_released` is true but the state is not `done`, or the state is `done` without `spec_released`). A cancelled asset gets none of these.

Never set `spec_state` by hand. Run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> doctor --apply`: it queues one coordinator recheck per asset, and the coordinator rewrites the state from the current documents and gates on its next wake. The audit itself writes nothing.

---

## `/lazy-spec.audit` warns about an "unsigned agent callout". What is missing?

Every `[!question]`, `[!decision-candidate]`, `[!asset-proposal]`, `[!note]`, `[!info]` or `[!attention]` callout an agent writes ends with a signature: a blank `>` line, then `> — <expert name>`. The audit raises a WARN naming the file, the line and the callout type when a spec document or folder-note under a product's spec folder holds one of these without it. Code fences and sections owned by another plugin are not scanned, and a `[!todo]` command or any other callout type never needs a signature. The signature is what tells the loop whose callout it is: until it is there, the review loop leaves every move on that callout to its coordinator's model, and an unsigned question from the spec coordinator wakes no one when you tick it. When you know who wrote the callout, add the signature yourself. The audit only reports and writes nothing.

---

## `/lazy-spec.audit` reports a `spec_doc_type` FAIL on a product or catalog folder-note. How do I clear it?

A folder-note never carries `spec_doc_type` — not an asset's status note, not a product's or the catalog root's own level note. Both directions are the same finding: the key missing from an authored document, or the key present on a note that must not have one. Run `Bash("${LAZYCORTEX_PYTHON:-python3}" <specs-cli> doctor --apply)` — the repair verb `/lazy-spec.audit` itself names as the fix for this finding. The audit only reports and never writes, so the repair is yours to run. In one walk of the catalog `doctor --apply` fixes the missing key on authored documents and strips a stray key off every level note that carries one; the same verb also repairs the other drift the audit reports (a missing `spec_asset_type`, a stage tag out of step with its stage, a `spec_conflicted` flag that disagrees with the callouts, a level note short of its schema). A stray key on a level note usually means an earlier release derived a type from the `product` / `catalog` role and wrote it onto the note itself, which no level-note schema has room for. For a single note, `Bash("${LAZYCORTEX_PYTHON:-python3}" <specs-cli> note-drop-key <note_dir> spec_doc_type)` does the same strip without touching the rest of the catalog — it's the exact verb `spec.asset-coordinator` and `spec.catalog-coordinator` reach for themselves the moment their own structural check spots the stray key, so a level note under an active coordinator often clears itself before you ever need to run `doctor --apply`. Re-run `/lazy-spec.audit` afterwards to confirm the finding is gone.

---

## Why did an unrecognized `spec_*` key disappear from my folder-note's frontmatter on its own?

`spec.asset-coordinator` (for an asset's status note) and `spec.catalog-coordinator` (for a product or catalog-root level note) now clear it for you, the moment their own structural check reports the key as unrecognized. This closes a gap that used to leave the litter in place: the coordinator could see a stray key but had nothing in its toolset that could take it back off, so all it could do was name a "repair route" in `# Status brief` that fixed nothing on its own. It only ever removes a key that genuinely qualifies — one in the `spec_` namespace that the schema does not recognize — and refuses on a key the schema does know (that key carries real state, and state is set, never dropped) or on any key outside the `spec_` namespace at all, since another worker owns those.

You don't need to run anything yourself: the cleanup lands as an ordinary commit the next time the coordinator wakes on that note. `/lazy-spec.audit` still catches the same class of stray key on a note that isn't currently under an active coordinator wake — its report points you at the same fix.

---

## Where does a note's one-line description come from, and why did it stay blank (or show a placeholder) on a product with no assets yet?

Every product root note, the catalog root note, and every asset status note carries a one-line description in its `# Summary` section — one plain sentence saying what the product, the vault, or the asset IS, drawn from `vision.md`, never a statement of state (that's `# Status brief`'s job). It's written by whichever coordinator already owns that note: `spec.asset-coordinator` writes an asset's line directly under the section's explainer, and `spec.catalog-coordinator` writes the product-root or catalog-root précis between that section's `<!-- spec:precis:start -->` / `<!-- spec:precis:end -->` markers. Either one writes it the first time it wakes and finds the line empty, and rewrites it later only once the note's actual subject changed — a wake that only moves a gate or a stage leaves the line untouched.

Group containers (`bugs/`, `changes/`, and any folder you add or name with `--path`) and the vault-root `requests/` inbox note carry no description at all, only a `<!-- spec:stats:* -->` counter — a collection has no subject of its own to describe, only a count of what's inside it. Features, content and research assets sit straight in the product root. That counter reads through the group folders below it: an asset you filed under `bugs/` is counted on the product root's line just like one sitting loose there, and the group folder itself is never counted as an asset. A nested product is the one thing that stops the reading — it shows up whole in the line's trailing `N products` segment, outside the asset total, and its own assets are counted on its own note.

If a product's `# Summary` still shows nothing, or an old English placeholder, the coordinator that owns it has simply never woken on that note — a product registered with no assets under it yet is the common case, since nothing has committed a reason for `spec.catalog-coordinator` to look at it. The description used to be written as a side effect of `/lazy-spec.refresh-sources`, which only ever ran when a doc's Sources needed re-projecting — so a product with nothing to refresh never got one written, and the note sat on its placeholder indefinitely. That side effect is gone: `/lazy-spec.refresh-sources` now touches only the one doc's own `# Sources` container and nothing else, so the description is exclusively the owning coordinator's to write. To get it filled in, give the coordinator a reason to wake — commit something under the asset, or on the product's own note or system docs — or run `/lazy-spec.drive` to walk the note in a no-daemon session.

`/lazy-spec.audit` checks the section's shape, not its wording: the product root's `# Summary` MUST carry both the précis marker and the stats marker, every other container MUST carry the stats marker alone (a leftover précis marker there is a WARN — a category was never meant to have one), and an asset note carries neither marker at all, since its description is a plain line rather than a marked region.

---

## How do I get an answer from the spec tree without loading whole documents into context?

Run `/lazy-spec.lookup` with a query and an optional anchor — a product key, a vault-relative path, or a product-relative path token of any depth (a bare slug at the product root). It walks the spec tree in three bounded directions from that anchor — up toward the vault root (the asset's own summary, then the owning product's design/tech docs), down through materialized asset links, across to sibling assets and backlinks — and returns matching paths with a one-line excerpt each, never a whole document. This is the primitive an expert's research pass, a subagent gathering context before writing, or you asking "where does X live in specs" should reach for instead of grepping the tree by hand; it works from inside a one-shot dispatch too, since it never fans out to further subagents itself. With no anchor at all it falls back to a vault-wide search on the query token.

---

## Can I decide which assets go into which release?

Yes. Write a release plan in plain text in `<spec_path>/releases/plan.md`, on the product that owns releases. A new plan starts from the plugin's template, with a section per release under its own heading; a plain paragraph per release is read the same way. Put the active release on top and the next ones below. Name assets in your own words, or describe kinds of them, such as "all bugs". The file needs no links or tables, and the plugin never asks you to rewrite your text. Its frontmatter holds only the plan's icon and is no part of the plan. Delete the template's authoring-notes block, because every line left in the file is read as part of the plan. For a plan written before plans had icons, run `/lazy-core.setup`: its migration step adds the icon and leaves your text as it is. A product without the file works as before: the next release takes every approved asset that is ready.

Commit the file (and push it, when the daemon runs in another checkout), and `spec.catalog-coordinator` translates it once. From then on the current release takes only what the plan puts in it, and an asset approved later joins by the same conditions, so "all bugs" also covers a bug approved tomorrow. Assets of later releases are still written and reviewed as usual; only their code waits. An asset named outright wins over a kind, and between equals the release standing higher in the text wins.

You are asked in two cases. When a line can be read two ways, or names something that cannot be matched to one asset, the product note gets a `[!question]` and no new asset joins a release until you answer. When an approved asset fits no release of the plan, a question offers the current release, each later one, or leaving it outside the plan; your answer is stored without touching your text.

The plugin keeps a `# Release plan` section in `releases/releases.md` showing what each release holds now and what it waits for. When a release is published, its passage leaves `plan.md` by itself.

---

## Why is there no `Start release` row on my product?

The row hangs only while there is something to release and no release is open, and three more things can hold it down. The product's `architecture.md` is behind an approved design (tick `Revise architecture`, or `Write architecture` when the document does not exist). A coherence conflict is open on the product or on an asset waiting to be released. Or the release plan is in the way: it has not been translated yet, or the release waits for another one. `# Status brief` on the product note names which of these applies.

In a product with a release plan, the plugin also looks for the features of other products that an approved feature cannot work without. The release waits until those are released or cancelled, and `# Status brief` names the asset, the needed feature, and the release of the other product that carries it. The search runs once per approved text, so a feature that another product adds later is found only after your asset's start document is changed and approved again. The wait holds only the start: an asset the plan puts into an already open release joins its `Rebuild` as usual.

Releases that wait for each other in a circle can never start. You get one `[!question]` per circle, offering to move a named asset to another release or to release without it.

---

## Who builds a release, and how do I change the experts that make code, data or documentation?

A release is built as one product, never asset by asset: nothing on an asset or its type says who builds it. The product's release implementer leads the build and makes the material of its own role itself; every other material — code, data files, user-facing documentation, interface mockups, literary text — it orders from the product's **specialists**, one expert per role. The specialist list is derived each time from the experts you have registered, so a new expert of a known role joins on its own. `/lazy-spec.product-config` shows the list in its release step (edit mode works on an existing product), and there you can name another expert for a role, change the material a role makes, switch a role off, or add a kind of material the plugin does not ship; only the roles you change are written, every other role stays derived. The release code-plan writer receives the same list, so a plan can name which role makes each task.

---

## `/lazy-spec.audit` reports `specialists-unresolved` on my product. What now?

On a product that owns releases the audit asks for the specialist list, and a non-zero answer is a FAIL because every build of that product refuses until it is fixed. The finding quotes the reason: a malformed override, an override naming an expert that is not registered, one role held by two experts, or an expert whose aspects are not a list of keys. Run `/lazy-spec.product-config <product>` and settle the specialists in its release step, or register the missing expert; then re-run `/lazy-spec.audit`.

---

## `/lazy-spec.audit` reports a stale `spec_tools` key, or a retired `data-report` / `docs-report` document. What now?

Assets no longer carry a tool set: implementation belongs to the release, and its journal is `code-report.md` alone. A status folder-note that still carries `spec_tools` is reported as stale, and the audit names the repair, the `migrate-spec-tools` verb of the specs CLI, run through the interpreter with `--cwd <repo-root>`. A document typed `data-report` or `docs-report` is reported as a type that is no longer shipped: move its content into the release's `code-report.md`, or declare the type yourself under the product's document types if you still want it.

---

## A release's `code-report.md` or `test-report.md` shows no icon and is missing from tag and topic views. How do I fix it?

An earlier version of the plugin landed a release's build and test journals exactly as the job wrote them, so a journal could carry none of the keys every spec document carries: no `spec_role`, no `spec_doc_type`, no product tag, no `wiki_pinned_topics`, no `iconize_icon`. Without them the type's icon never matches, a journal parked for you shows no icon at all, and the tag and topic views leave it out. Journals landing now get the same frontmatter a freshly seeded document of that type carries, and a type that has no stages never receives `spec_stage` or `spec_source_requests`.

Journals already on disk are healed by the `migrate-journals` verb of the specs CLI, run through the interpreter with `--cwd <repo-root>`: `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-journals --cwd <repo-root>`. It keeps every key a journal already has, review keys included, and leaves the body untouched. `/lazy-core.setup` runs it for you as migration step 015 after you update the plugin; the same verb with `--check` exits 1 once no `code-report.md` or `test-report.md` in a release folder lacks `spec_role`.

---

## How do I tell a release's build or test run how to work — review rounds, which findings may stay open?

Write the rules down as operator text, in one of two places. The first is the product's releases group note, `releases/releases.md`: it carries a `# Build rules` section for the build and a `# Test rules` section for the test run, each beside `# Coordinator rules` and each empty until you write into it. The same two sections may appear on any product note, container note or release note. The second is a vault-wide document: the `spec.build_rules` and `spec.test_rules` settings each name a repo-relative path to a document of rules that applies to every release in the vault. Both settings are optional; absent means no vault-wide rules.

Every time the coordinator dispatches a release's `Build` or `Test` job, or continues one, it collects the layers that hold text, outermost first: the vault-wide document, then the notes of the enclosing products and the owning product, the container notes down to the release, and the release note itself. A note whose section is empty contributes nothing. The job reads them as rules for how the work goes, never as rules for the material: what the code or data must look like stays with the guidelines, and the tester's criteria stay with the test plan. A deeper layer wins over a shallower one, and every layer wins over the job's own defaults.

A releases group note written before this version has neither section. Run `/lazy-core.setup` after updating the plugin: its migration step 019 adds each missing section, with its tag, right after `# Coordinator rules`, keeps any section already there, and commits nothing. If the migration stops, the message names the releases note it could not read or write, or one with a code fence left open above the place the sections go; settle that note and run it again. `/lazy-spec.audit` warns with "Rule document not found" when `spec.coordination_rules`, `spec.build_rules` or `spec.test_rules` names a path that is not a file; the build or the test run then gets no vault-wide rules from it until the setting is corrected or the document is created.

---

## Which checkers does a release build run, and can one finding in an unrelated file fail it?

Yes, it can. Before a build, or a continuation of one, reports success, the implementer runs every checker of the project over the whole project: each `cli/chk-<language>` wrapper and each check command your project settings declare. A checker runs even when the build changed no file of its language. A finding anywhere fails the build, including one in a file another expert wrote, such as a mockup or an attachment in the spec catalog. A checker that cannot run fails the build too.

The build's entry in `code-report.md` names each checker, what it checked and how it ended. A failed build keeps its branch, so fix what the entry reports and tick `Rebuild`. A finding stays only on your direct order, or under an exception the language's own style rule grants; the entry then quotes your order or names the exception.

---

## A test run came back red on a defect. Who decides whether it is fixed in this release, and does it hold the release?

You decide, by ticking one task line under the bug proposal in the red run's entry of `test-report.md` once the report is accepted. For a defect with no bug yet the lines are, in order: fix it in this release right away with no bug asset; make the bug asset and fix it in this release; make the bug asset for a later release. For a defect that matches an existing bug (the coordinator searches every product's bugs, not only the release's own) there are two: fix the existing bug in this release, or leave the defect to the existing bug. The lines are written in the report's language, so the coordinator tells them by order and meaning. A bug of another product may be listed in this release too; while it is, that product's own release does not take it.

Ticking more than one line fires none of them, and ticking none leaves `# Status brief` naming the defect while the next `Rebuild` waits for your choice. A bug the open release of another owner already lists is refused for this release; the note's history names the release that carries it, and you choose again.

Choosing to leave the defect to a bug lets the release ship with a known defect. A test that failed only on such a defect, with the bug listed as deferred in the release, carries a `known defect` mark and no longer holds `spec_tests_passing`. A test that failed on that defect and on anything else stays red.

---

## A release build failed. Is the work lost, and what does the next build start from?

No. A failed build is still a build: its `code-report.md` carries the failed run's entry, and its branch stays. The next build continues from that branch rather than starting afresh, and the branch is kept until a later build continues it or you discard it. Throwing the work away is your decision, written as a line in the release note's `# Coordinator commands`; the coordinator then marks the last build's work discarded.

---

## My product has no code — do I need releases at all?

No. Set `/lazy-spec.product-config`'s workflow-mode step to `spec-only` (edit mode works on an existing product too) and the product runs no releases at all — no `Start release` row, no build, no `architecture.md` revision. Every asset still stops once its start document is approved, and the coordinator releases it on your own word instead of a `Publish` tick.
