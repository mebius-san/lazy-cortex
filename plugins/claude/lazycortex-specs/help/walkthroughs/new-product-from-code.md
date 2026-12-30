---
chapter_type: walkthrough
summary: "Register a product bound to existing code, generate its design and tech docs from source, then gap-scan for anything missed."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How the skills hand off"
  request: "Sequence diagram showing the three-skill journey: operator runs lazy-spec.product-config to register the product, write settings and seed an empty starter vision.md, then runs lazy-spec.create-from-code to scan source and produce design + tech docs, leaving the existing vision.md untouched (and scaffold any candidate features), then runs lazy-spec.coverage to gap-scan the code against the spec tree and materialize anything missed; show the operator, each skill, and the spec vault as actors, with the key handoff points between them."
source_skills:
  - lazy-spec.product-config
  - lazy-spec.create-from-code
  - lazy-spec.create-feature
  - lazy-spec.coverage
source_sha: d675387891318f645dbfcd564820d3d8c2053507
surface_sha: 8aac4c22a9693105ba928aacfc2d064a9d8bcc6d78feba17cc9df5355608e3a7
code_sha: 0cd4a761cd5f5947441733dbb7eefb80ff6e4fd29ddf8b5e6091d5cbe186c9d4
---
# How do I get specs for a codebase that already exists?

You have a working codebase — a service, a library, an application — and no spec to go with it. This walkthrough starts from the vault spec that has to exist before any product can be registered, then takes you through registering the product in the spec system, generating a behavior-and-source-grounded specification directly from the code, and running a gap-scan to catch anything the auto-generated docs and candidate features missed. Three skills carry the bulk of the work; your job is to answer their wizard questions and review what lands. A fourth, `lazy-spec.create-feature`, comes in if you want to scaffold a feature the code scan didn't already surface.

## Outcome

After completing this walkthrough you will have:

- A project-wide vault spec (`vision.md` at the spec content root — or, for a vault seeded before the vision-document kind existed, a pre-vision `design.md`) confirmed present — either an existing one or a freshly seeded skeleton.
- A product record in `lazy.settings.json[products]` that names the paths of this repository your product's code covers.
- A product `vision.md` — an empty starter that registration seeds, for you to fill with goals, requirements, and value proposition. The code scan writes a vision only when the product has none, so it leaves this starter as it is.
- A `design.md` — behavior-only, no source links, opening with a reference to the sibling vision doc — describing what the product does for its users.
- A `tech.md` — narrow, with root links to the manifests — naming the stack and the platforms.
- Optionally, once your product's `vision.md` approves, a product-root `ui-design.md` — the product's shared look (design system, recurring screen patterns, navigation skeleton) that each asset's own `ui-design.md` refines — available as a `Write ui-design` launch checkbox on the product's folder-note. It is a separate document from the three above: none of this walkthrough's skills author it, and it is optional at the level a `design.md` / `tech.md` are not.
- Optionally a product-level `use-cases.md` — typed `system-use-cases`, a distinct document type from an asset's own `use-cases.md` — actors and cross-feature scenarios, if you opted in when `lazy-spec.create-from-code` asked.
- At least one feature folder under `<slug>/` — at the product root, inside a group folder, or, if you promoted one of the code's semantic areas to its own product, at that nested product's root — holding its folder-note and a `design.md` authored from the code scan — the shipped `feature` type's vision is opt-in, so no `vision.md` is seeded; it stays a `Write vision` launch checkbox on the feature's folder-note.
- A coverage report from `/lazy-spec.coverage` naming any capability the code already has that the generated docs and candidate features didn't pick up — optionally materialized as an additional feature, printed as a pasteable asset-proposal block, or skipped for a later pass.
- Your documents ready for review on the shared review classes `/lazy-spec.install` seeded. To start one, tick its `Review <doc>` row on the folder-note that owns it (the product's, or the feature's). The product wizard asks no per-product reviewer questions. A product-specific reviewer, if you ever want one, is added as a `<kind>@<key>` class through `/lazy-review.configure`.

None of `vision.md`, `design.md`, or `tech.md` gets a diagram automatically — the product-scan skill draws no pictures at all. If you want one, ask for it afterward via `/lazy-diagram.draw` against a heading in any of them.

## What you need

- `lazycortex-specs` installed and running (`/lazy-spec.install` completed at least once in this repo).
- `lazycortex-core` available — it provides the `settings-get` / `settings-set` CLI and the runtime daemon.
- The code you want to document in the same repository as your spec vault — a product's code always lives beside its specs.
- The review experts your documents will meet, registered once for the vault through the shared review classes `/lazy-spec.install` seeds — the product wizard does not ask for them. The roles: **use-case-writer** (asset-level `use-cases.md`, plus the product-root `use-cases.md` typed `system-use-cases`), **designer** (asset-level `design.md`, including a content asset's `content-design`, plus a validation pass on use-cases documents), **system-designer** (the product's own and the project-wide `vision.md` / `design.md`), **architect** (`tech.md`, any `architecture.md`, and a standing validator on every design-shaped doc including `ui-design.md`), **ui-designer** (asset-level and product-root `ui-design.md`), **planner** (`code-plan.md`), **developer** (`code-report.md`), **tester** (`bug.md`, `test-plan.md`, `test-report.md`), **data-writer** (`data-report.md` and content designs; only if your product has them), **researcher** (a research asset's `research.md`; only if you use that asset type), and **editor** (a second prose pass after the author on every vision, design, and use-cases document — the one role you can leave unassigned). If you have not set up experts yet, compose them with `/lazy-experts.install` from the `lazycortex-experts` plugin, then re-run `/lazy-spec.install`: it seeds a review class only once that class's writer is registered.
- `lazycortex-diagram` available *(optional)* — none of this walkthrough's skills draws a diagram on its own; you need the plugin only when you ask for a picture afterwards via `/lazy-diagram.draw`.
- `lazycortex-wiki` available *(optional)* — if its project-structure map (`docs/structure.md`) or domain-group tree is configured for this repo, Step 4's gap-scan reads them for richer signal. Without either, it falls back to a raw scan of your source paths, so this walkthrough works either way.

## The journey

### Step 1 — Confirm the vault spec exists

Before any product can be registered, the spec catalog needs a starting point: a project-wide `vision.md` at the vault's content root (`specs/vision.md` by default), stating the intent and value of the whole project — every product is a consequence of that document, not the other way around. `/lazy-spec.product-config` enforces this: in create mode it checks for `vision.md` — or, for a vault seeded before the vision-document kind existed, a pre-existing `design.md` without a vision (the legal pre-vision state; migrating it to a vision doc is the operator's own call, by hand) — and aborts with `aborted:no-vault-spec` when neither is present, before asking you a single wizard question.

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file — the copy that `~/.claude/plugins/installed_plugins.json` records as installed for `lazycortex-specs@lazycortex`. Never locate it by searching the plugin cache: the cache keeps every version ever installed, so a search can land on a stale copy. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

If `/lazy-spec.install` has already run in this repo, its own seeding step (Step 6.9) already took care of `vision.md` here — either it was `already-present` (your vault already had one) or it wrote a skeleton at stage `empty` (`seeded`), seeded by `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> seed-doc` beside the catalog root's level note with the type's icon and colour already in place, no questions asked. If you have not run `/lazy-spec.install` yet, run it now; the vault-vision seed is part of its normal setup, not a separate step you invoke by hand.

The seeded skeleton is deliberately minimal — presence is the whole gate `/lazy-spec.product-config` checks, not any particular level of completeness. You can flesh it out before or after registering your first product; the review loop picks it up through the standard `system-vision` class either way.

**Verification gate.** `<content-root>/vision.md` exists on disk (content root defaults to `specs/`), in any state, from an empty skeleton to approved. The same document in a folder of its own, `<content-root>/vision/vision.md`, counts too. A vault that predates the vision-document kind may instead carry a pre-vision `<content-root>/design.md` with no vision — either satisfies the gate.

### Step 2 — Register the product with `/lazy-spec.product-config`

Run `/lazy-spec.product-config`. The skill opens a wizard and asks one question at a time.

The key decisions you will make:

- **Product key** — an arbitrary stable string you choose for the record under `products[<key>]` (lowercase-with-hyphens recommended, e.g. `api-gateway`). It is the product's stable identity across config and every skill invocation — it is not derived from the folder path and never changes when the folder moves.
- **Spec path** — the content-root-relative folder where this product's specs will live, any shape you like: a top-level folder, or nested under organizational folders of your own choosing. The wizard offers existing folders as suggestions plus a free-text path. A path whose last segment is a reserved product slug — a name the spec system keeps for its own product-level documents, so the product's folder-note would collide with one — or that already exists on disk when you did not mean to register over it, is refused and asked again.
- **Language** — an optional override of the vault-wide default language for this product's generated prose.
- **Source** — whether this product has source code (it does).
- **Source paths** — the subdirectories of this repository that this product covers. A single path like `src/api` is fine; you can add more paths if the product spans multiple subdirectories. The skill validates that each path exists on disk.
- **Dependencies** — the skill dispatches a read-only scan of your source paths and presents each detected dependency (internal products or external packages) for you to accept or skip, one at a time.
- **Icon** — every product gets one: pick a concrete suggestion or type your own, or decline and the product still gets the default `LiPackage` — a product never ends up icon-less in the file explorer. The product root is also the only ordinary container the wizard paints a colour on (a neutral, state-independent shade); the group folders that appear under it as you add assets carry no colour of their own.
- **Guidelines** (optional) — per-role file paths (plus an optional `*` entry that applies to every role). The paths themselves travel in the `guidelines` field of the job's payload whenever an operator later ticks a launch checkbox on this product's assets or a release job runs, and the expert reads each file in place; the file contents are never copied into the job. A path that does not resolve is not dropped silently: it is reported to the error ledger on every dispatch, so a typo stays visible until you fix it.
- **Asset types** — optional; declare any beyond the shipped feature/change/bug/content/research/release set now, or later via `/lazy-spec.add-asset-type`. The wizard delegates this: declaring a type is a separate run of that skill once the product is fully written and audited.
- **Workflow mode** — `full` (the default: approved assets are implemented, tested and shipped by the product's releases) or `spec-only` (no releases: an asset is released only by an explicit operator word once its start document is approved). Most code-bound products want `full`.
- **Release** — asked only for a product that owns releases (it has source, no enclosing product already declares source, and mode is `full`): the expert that leads every release build (the inherited default, an explicit expert, or a chain of your own), the specialists that expert orders material from (one per role, derived from your registered experts — keep the derived list or change a role), the version files, meaning every file that states the product's version and that each release build writes, and the version numbering (`numbers`, the default, gives `<first number>.<release number>.<build number>`; `delta` lets the coordinator pick which number to raise from what the release carries). Answering `none` to the version files is fine. The plugin deploys nothing, so the wizard asks for no deploy targets. In a new product the specialists question comes after the record is written, once the implementer is known. A nested product ships in its owner's releases and is not asked.

A product nested under another product inherits language, guidelines, asset types, and workflow mode from its ancestors instead of being asked again; you can still declare its own value. A nested product may declare a `source` of its own only when its paths lie inside its parent's source paths — such a source narrows the code area for `sync-with-code` and the audit, and a path outside the parent's is refused.

When the wizard finishes, the skill writes the product record into settings, creates the product folder with its folder-note — now the level note the `spec.catalog-coordinator` owns, carrying `spec_role: product`, the level gates (all starting `false`), and the coordinator's own sections (`# Summary`, `# Gates`, `# Attachments`, `# Status brief`, `# Coordinator rules`, `# Coordinator commands`, `# History`) alongside its précis and stats markers — plus a starter `vision.md` beside the note (an empty seed, skipped when the product already has a `vision.md` or a pre-vision `design.md`). It then runs `/lazy-spec.audit` on the product and reports any issues. No review classes are generated here; your documents ride the shared classes `/lazy-spec.install` seeded.

**Verification gate.** Before continuing, confirm that `lazy-spec.audit` in the report shows no failures. The product folder and its folder-note should exist on disk, carrying `spec_role: product` and its level gates all `false` — group folders are created lazily, the first time an asset lands in one; candidates land straight in the product root unless you chose a group folder or a nested product for their area.

### Step 3 — Generate the spec from code with `/lazy-spec.create-from-code`

Run `/lazy-spec.create-from-code <compound-key>` where `<compound-key>` is the product key the previous step just wrote (e.g. `backend-api-gateway`). The product must be registered and code-bound: for an unregistered key the skill refuses and points you back to `/lazy-spec.product-config`, and for a design-only product (no source paths) it does nothing and tells you to add source paths through `/lazy-spec.product-config` first.

The skill resolves your product's source binding, then fans out four parallel Explore agents to scan the codebase:

- **Agent A** — classes, functions, routes, and their signatures.
- **Agent B** — data structures, constants, and UI or template surfaces.
- **Agent C** — known limitations, TODOs, and imports.
- **Agent D** — candidate features: sub-folders or route groups that cohere as independently nameable units, each tagged with the semantic area of the codebase it belongs to.

Before it writes a single document, the skill groups Agent D's candidates by area and asks you, one area at a time, how that area enters the spec tree:

- **nested product** — the area becomes a product of its own, registered under yours (`<compound-key>-<area>`) with the area's folder as its source path; it inherits your language, experts, asset types, and guidelines unless you give it its own. The skill runs `/lazy-spec.product-config` on your behalf to register it, handing over the key, the spec path, and the area's folder as its source — the wizard asks only for what those leave open, and you don't fill out the whole wizard a second time by hand.
- **group folder** — the area's candidates land together under a folder inside your product; the first one scaffolded seeds the folder's own note.
- **flat** — the area's candidates land at the product root, same as any candidate with no area of its own.

This is a per-area call, not all-or-nothing: a codebase with three semantic areas can end up with one promoted to its own product, one kept as a group folder, and one left flat. The skill flags an area as a likely nested-product candidate when it has its own entry point, two or more candidates, and its own README/docs or test cluster — that flag is a hint for you, never a decision made on your behalf.

After the area decisions are recorded, the skill authors the product's docs in order.

**`vision.md`** comes first, and a `vision.md` that already exists is left untouched. That includes the empty starter `/lazy-spec.product-config` seeded in Step 2, so on this journey you fill it in yourself: what the product is and who it is for, its goals, the hard requirements the solution must not violate, and the value proposition. Write your text before you tick `Review vision.md`, because a tick on a still-empty document starts nothing. Only a product with no vision at all gets one filled from the code survey and marked `draft`. The vision states intent and constraints; the design's own Risks section works out what to do about the risks (see `design.md` below).

**`design.md`** is behavior-only: what the product does, who uses it, and what the user-visible limitations are. It never contains source links or file paths — just observable behavior — and it opens with a reference to the sibling vision doc rather than restating goals and value, which live only in `vision.md`. Where the code shows a genuine fork was taken — a real alternative existed, reversal would be expensive, and the "why" is not recoverable from the code itself — the skill records it inline as a decision callout in the design body; approving the design later promotes these into the product's `decisions.md` automatically. The design also names any area you promoted to a nested product as one of the product's components — what it is for, never its mechanics. This skill draws no diagrams — if you want a picture under `## Behavior` (or a UI subsection you add later), ask for one via `/lazy-diagram.draw` against that heading once the doc exists.

Once `design.md` is written, the skill asks one question: also author the product-level `use-cases.md` — typed `system-use-cases`, distinct from an asset's own `use-cases.md` document type — (actors and cross-feature scenarios) from the same code survey? This is opt-in — decline and the doc is simply never created, with no gap to fix later.

**`tech.md`** is narrow: the stack the product is built with and the platforms it runs on, each entry with its version and a root link to the manifest or configuration file that proves it. It never describes how the code is arranged — that is the product root's own `architecture.md` — and when your project has a content-root `tech.md`, the product's copy names only what differs from it.

In every document it writes, a term from your repository's terms dictionary appears as a link to its term file, and a term the document introduces is defined once at its first use; no document carries a separate section of term definitions.

`lazy-spec.create-from-code` does not author the product-root `ui-design.md`. That document has its own lifecycle: once `design.md` and `tech.md` are written here and `vision.md` approves, a `Write ui-design` checkbox appears on the product's folder-note (the level note `/lazy-spec.product-config` created in Step 2), and ticking it dispatches your registered ui-designer to write it. It is optional — a product with nothing to say about shared screen patterns can leave it unwritten.

Once every doc is written, the skill re-presents Agent D's candidate list — your area decisions are already recorded, so it does not ask those again — and asks what to do with each candidate:

- **scaffold feature** — scaffolds the feature wherever its area was placed: the nested product's root, the group folder, or the product root. `lazy-spec.create-asset` is called with `--empty` for the folder and the start doc, and the skill then writes that `design.md` from the scan it already ran — no `vision.md` is seeded, since the shipped `feature` type's vision is opt-in — you are asked nothing further about a candidate that is already in the code. Pick this for features you want to document now. Scaffolded features leave no trace in `design.md` — the folder-notes aggregate the decomposition catalog.
- **skip** — leaves no trace.

Work through each candidate: you answer every one first, and only then does the skill run the scaffolds, one after another. You do not need to scaffold all of them now — re-run this skill later to see the current candidate list again, or let Step 4's gap-scan catch anything you skipped that still has no spec asset.

Agent D only flags candidates it can already see as coherent units in the code — sub-folders and route groups that already exist there. For a feature you want documented that isn't in the code yet, or that Agent D's scan didn't pick up as its own unit, scaffold it directly instead of waiting on a future run: `/lazy-spec.create-feature <compound-key> <new-slug>` (it passes `--path <dir>` and `--empty` straight through when you give them) pins the asset type to `feature` and hands off to `lazy-spec.create-asset` for its full wizard — 2 to 5 clarifying questions about the feature's scope, an opt-in prompt for `use-cases.md` / `ui-design.md`, and hand-authored prose — since there is no code scan behind it to answer those questions automatically.

**Verification gate.** `design.md` and `tech.md` should exist and carry `spec_stage: draft` (`use-cases.md` too, if you opted in). `vision.md` exists too; the starter from Step 2 stays at `empty`. The design doc must contain no source links. The design and tech docs should carry the default `spec_source_docs` frontmatter and a body `# Sources` section: the design points at the vision and the tech doc, and the tech doc points at the design. Any area you promoted to a nested product should now show up as its own entry under `lazy.settings.json[products]`, with its own level note and a seeded `vision.md`.

### Step 4 — Find what's still missing with `/lazy-spec.coverage`

Run `/lazy-spec.coverage <compound-key>`. This is a read-only gap-scan: it compares what the code visibly does against what the spec tree already documents, and it only ever writes to the vault when you explicitly confirm a single gap — nothing is materialized behind your back.

The skill gathers two independent signals about the code side, both bounded queries rather than a whole-file read:

- If `lazycortex-wiki`'s project-structure map (`docs/structure.md`) is configured for this repo, it queries a bounded slice per `source.paths` entry — a directory role plus per-file lines for load-bearing files.
- If the wiki's domain groups are configured, it greps your source paths for `Domain(...)` blocks, keeps the groups that also appear in the domain-spec tree, and pulls their Mechanics and Contracts excerpts — a Contract entry is a caller-visible guarantee the code already commits to, so it counts as a capability just like a Mechanic does. A group your code carries but the domain tree has not synced yet is noted as `unsynced` in the report rather than silently dropped.
- When neither signal is available (or the structure map has no entry yet for a path), it falls back to a shallow scan of your source paths for sub-folders carrying their own entry point — the same heuristic Agent D used in Step 3, just applied inline rather than through a dispatched agent.

It then compares the combined candidate list against every status folder-note already in the product's asset tree — the same `(type, path, summary)` reading `lazy-spec.lookup` does — and drops anything an existing asset already names or clearly describes, using judgment rather than a literal string match. For everything left over, it proposes a category (`feature` by default, `bug` when the evidence is a hazard or TODO comment naming a defect, `change` when it is an increment on an already-documented asset) and a lowercase-with-hyphens slug; when one of the product's other declared asset types plausibly fits, it is noted as an alternative for you to pick from in the question below.

The report prints one line per phase — resolve, structure-map query, domain-group query, spec-tree enumeration, gap-compute — then the gap list and how many capabilities were already covered. When there is genuinely no code-side signal at all (no structure map, no domain groups, and the fallback scan finds nothing), it says so plainly: that is an honest "nothing to compare against yet", not a bug, and it reports `no-gaps` rather than a false "fully covered".

For each remaining gap, one `AskUserQuestion` at a time offers:

- **materialize via lazy-spec.create-from-code** — offered only for code-bound `feature` gaps; runs `/lazy-spec.create-from-code <compound-key> feature <slug>` in feature mode right away — landing in the group folder you named for the gap when you named one, the product root otherwise. Feature mode calls `lazy-spec.create-asset` with `--empty` for the scaffold and then writes the feature's `design.md` from its own scan of that candidate's files (no `vision.md` — the shipped `feature` type's vision is opt-in), so no clarifying questions are asked about a feature that already exists in the code.
- **print asset-proposal markup** — any category; prints a pasteable proposal block for you to drop into a living doc (`vision.md`, `design.md`, `tech.md`, `architecture.md`) yourself, where the coordinator materializes it once that document is next approved. The skill does not write it into any document itself.
- **skip** — no trace; the gap is re-reported the next time you run `/lazy-spec.coverage`.

**Verification gate.** The report names an outcome for every phase, ending in either `no-gaps` or a gap list whose count matches the number of `AskUserQuestion` rounds you answered. Anything you chose to materialize should exist on disk under `<spec_path>/<slug>/`, under the group folder you chose, or at the nested product's root (when you ran this step against a nested product's own compound-key); anything you chose to print should be sitting in your own paste buffer, not yet landed in any document.

## After you're done

The product is registered and its initial spec is live. From here:

- **Find more gaps** — re-run `/lazy-spec.coverage <compound-key>` whenever the codebase grows; it re-scans the current code state against whatever is already documented and only proposes what's still missing. Re-running `/lazy-spec.create-from-code <compound-key>` also re-surfaces Agent D's current candidate list from Step 3, in case a sub-area you skipped earlier now looks more feature-shaped.
- **Get richer gap-scan signal** — if the coverage report says `structure-absent`, `structure-not-configured`, or `domains-not-configured`, the gap-scan fell back to a raw scan of your source paths. Build the project-structure map with `/lazy-wiki.structure rebuild`, or configure and sync the domain groups through `/lazy-wiki.configure` and `/lazy-wiki.domain-sync`, then re-run `/lazy-spec.coverage <compound-key>`. A design-only product has no code side, so coverage reports "no code binding — nothing to gap-scan" until you add source paths through `/lazy-spec.product-config`.
- **Keep docs in sync with code** — when source changes land, run `/lazy-spec.sync-with-code <compound-key>`. It rewrites what the documents say wrongly or leave out, creates assets for code nothing covers, and deletes assets whose code is gone, asking you first before it touches an approved asset. It also marks each unreleased asset that the code implements in full as done and released, and it does not finish while an asset it covered is neither marked done nor kept for a stated reason. Its edits stay uncommitted until you have read the diff and said yes.
- **Drive assets through their gates** — a feature's own ladder is `spec_design_done`, closed by `spec.asset-coordinator` once its `design.md` is approved (or by you via `/lazy-spec.flip-gate`), then `spec_released`, set when a release that carries it is closed, or by the sync above when the code already implements the feature. Implementation, plans and tests run in a release: tick `Start release` on the product's folder-note when it appears, then `Close release` on the release note once its build and tests are done. Closing deploys nothing. `Start release` waits for approved assets and for an approved `architecture.md` that is newer than their start documents (`Write architecture` or `Revise architecture` on the same note), unless you declare in the note's `# Coordinator rules` that the product carries no architecture document (the `lazy-spec.gate-tick` routine itself only polls jobs and checks note structure).
- **Write the product's shared UI look** — once `vision.md` approves, tick the `Write ui-design` checkbox on the product's folder-note if your product needs one place for its design system, recurring screen patterns, and navigation skeleton; each asset's own `ui-design.md` then refines that shared look rather than inventing its own.
- **Re-run the doc scan** — if the codebase grows significantly, re-run `/lazy-spec.create-from-code <compound-key>` to refresh the design and tech docs. The skill leaves an already-present `vision.md` untouched.
- **Audit checks** — run `/lazy-spec.audit <compound-key>` at any time to audit the product tree for broken links, missing sections, role violations, and source-link staleness. It is read-only and only reports: each finding names the verb, skill, or hand edit that clears it.

## How the skills hand off

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant operator as Operator
  participant productConfig as lazy-spec.product-config
  participant createFromCode as lazy-spec.create-from-code
  participant coverage as lazy-spec.coverage
  participant specVault as Spec vault

  operator->>productConfig: register the product
  productConfig->>specVault: write settings and seed empty starter vision.md
  productConfig-->>operator: product registered
  operator->>createFromCode: run on the registered product
  createFromCode->>createFromCode: scan source
  createFromCode->>specVault: produce design + tech docs
  Note over createFromCode,specVault: existing vision.md left untouched
  createFromCode->>specVault: scaffold any candidate features
  createFromCode-->>operator: docs ready
  operator->>coverage: gap-scan the code against the spec tree
  coverage->>specVault: read the spec tree
  specVault-->>coverage: current spec tree
  coverage->>specVault: materialize anything missed
  coverage-->>operator: coverage result
```
