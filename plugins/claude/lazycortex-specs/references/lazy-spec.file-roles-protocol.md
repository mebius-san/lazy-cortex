---
name: lazy-spec.file-roles-protocol
version: 6
description: What a spec document IS — the open `spec_doc_type` set, the closed `spec_role` set and its path constraints, the non-role files (requests, upstream unit notes, attachments), role-only filenames, the mandatory body header, and the path-qualified wikilink form.
---
# File-roles protocol — document type, roles, naming, header, wikilinks

Parts 2 and 3 of the [layout protocol](./lazy-spec.layout-protocol.md), split out at 75 KB and kept under their original numbers so existing `Part N` citations still resolve. What a document IS — its declared type, its role in the closed set, the path it is legal at, the filename it must take, the header it opens with, and the link form that reaches it. Where those files SIT is the layout protocol's Part 1; what an asset's status folder-note and a level note look like inside is the [status-note protocol](./lazy-spec.status-note-protocol.md)'s Parts 4 and 4b. The abstraction height each design level holds is the [doc-height protocol](./lazy-spec.doc-height-protocol.md)'s contract.

## Part 2 — File roles

### Document type

A document's **type** is the `spec_doc_type` frontmatter key, and the set of legal values is **open**, declared rather than enumerated. Two layers declare:

- the plugin, in `references/lazy-spec.doc-types.json` — the shipped types, that file being the only count of them;
- a product, under `products[<key>].doc_types` in `.claude/lazy.settings.json` — merged along the product's ancestor chain and then over the shipped set, key-by-key, so a product may flip one flag of a type an ancestor or the shipped set declares without restating the rest.

A declaration carries three independent boolean flags, each defaulting to `false`, plus an optional `template`:

- `stages` — the document carries `spec_stage`, and is the only kind `lazy-spec.set-stage` accepts;
- `review` — the document goes through the review loop under a class of the same name;
- `append_only` — the file is only ever appended to, never rewritten.

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-specs/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-specs/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

Validation everywhere is "a declaration for this type exists", never "this name is in the enum". `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> doc-type` is the one reader: `of <file>`, `resolve <type> --product <key>`, `list --product <key>`, `backfill`.

Three consequences worth stating outright:

- **The basename of an authored document carries no semantics.** `pricing.md` with `spec_doc_type: design` is a design document; the filename is free.
- **Two documents of the same type in one asset are legal.** Nothing keys off uniqueness of a name.
- **`spec_role` is not replaced by this.** It remains the role/placement key — the status folder-note is `spec_role: status` and has no type at all, and the pins, decisions, and path checks still read it. A document carrying both keys must have them agree; agreement is by family, not literal equality — role `vision` agrees with types `vision` AND `system-vision`, role `design` agrees with types `design`, `system-design`, `content-design` AND `research-design`, role `tech` agrees with type `system-tech`, role `research` agrees with type `research-report`, every other shipped type agrees only with the role of its own name.

### Roles

The `spec_role` frontmatter key is a **closed set** of nineteen values.

- Sixteen mark the catalog's own documents and notes: `vision`, `use-cases`, `design`, `architecture`, `ui-design`, `code-plan`, `test-plan`, `code-report`, `test-report`, `bug`, `research`, `tech`, `decisions`, `status`, `product`, `catalog`. A plugin-owned spec doc carries exactly one of these, and the table below says what content each allows.
- Three mark intake files outside every `<spec_path>`: `request` (§ Request files), `upstream-unit` and `upstream-source` (§ Upstream unit notes). Each follows its own protocol, not the table below.
- Any other value, a removed role included (§ Removed roles), is a defect `lazy-spec.audit` reports.

Of the sixteen, the last three are folder-note roles rather than document roles — `status` marks an asset's folder-note, and `product` / `catalog` mark the two LEVEL notes ([status-note](./lazy-spec.status-note-protocol.md) Part 4b). None of the three carries a per-file `spec_stage`; each carries gates instead.

The last column records today's defaults only — the authority on whether a document carries `spec_stage` is the `stages` flag of its type's declaration, not this table.

| `spec_role` | Purpose | May contain source links? | Per-file `spec_stage`? (see the type's `stages` flag) |
|------|---------|--------------------------|-------------------|
| `vision` | The goals of an asset or a level; sections per its template. Goals live ONLY here; the sibling design opens with a reference to it. Three levels: content-root (`vision.md`, the mandatory vault spec, typed `system-vision`), product root (`<spec_path>/vision.md`, seeded at product creation, typed `system-vision`), and asset folders per the type's `vision` contract (typed `vision`) — never on a bug | **No** | **Yes** |
| `use-cases` | Opt-in requirements scenarios written before the behavior settles — WHO needs what of the system, in the actor's own language, with no system internals; sections per its template. Three levels: content-root (`use-cases.md` — the system's actors and cross-product scenarios, type `use-cases`), product root (`<spec_path>/use-cases.md` — the product's actors and cross-feature scenarios that the assets' own use cases refine, type `system-use-cases`), and feature/change asset folders (type `use-cases`); never on a bug | **No** | **Yes** |
| `design` | WHAT the system does (feature/change/operator-defined-asset doc); sections per its template | **No** | **Yes** |
| `architecture` | The product's standing code-structure design — the SHAPE of the code, not the behavior; sections per its template. System-level only: `architecture.md` loose at the root of a product that owns releases (type `system-architecture`), owned by the product coordinator and kept current with the approved designs by the product note's `Revise architecture` row, never by a release build. No asset carries one | **No** | **Yes** |
| `ui-design` | Opt-in interface design, sections per its template, with the HTML mockups filed as attachments in its attachment folder `ui-design/`. On a feature or change asset (type `ui-design`), or loose at a product root as the product's shared look (type `system-ui-design`); never on a bug, never at the content-root | **No** | **Yes** |
| `tech` | Technical specification, sections per its template. System-level only (`tech.md` at a product root, or loose at the content-root as the project-wide spec; type `system-tech`) — no per-asset `tech.md` | **Yes** | **Yes** |
| `code-plan` | Opt-in development plan of a release, sections per its template. Written by the planner from the start documents of the included assets and the product's `architecture.md`; only in a release folder | **Yes** | **Yes** |
| `test-plan` | Three documents under one role: the product's standing test instructions at its root (type `system-test-plan`); an asset's test cases on a feature, change or bug (type `test-plan`, hung by `Write test-plan`, reviewed and approved like `design.md`, in no gate); and the release's composed plan (type `test-plan`, the release testing stage's) the tester assembles from the other two and the regression. Unit tests belong to the release implementer's build, not here | **Yes** | **Yes** |
| `code-report` | Append-only working journal of a release's builds, one `#### build <n>` entry per implementer run, the newest first, written during execution, never after the fact. Carries no per-file stage — it is not reviewed or approved; only in a release folder | No | **No** |
| `test-report` | Append-only working journal of a release's test runs, one `#### build <n>` entry per run, the newest first. Same no-stage, no-review contract as `code-report`; only in a release folder | No | **No** |
| `bug` | Report doc for a bug, sections per its template. No companion `design` or `tech` — a bug folder ships only `bug.md` plus whichever quartet members are opt-in-authored | **Yes** (only in the `## Related code / logs` section) | **Yes** |
| `research` | The research report — the researcher's deliverable on a research asset, sections per its template. The only authored doc where arbitrary external references are allowed — in `## Sources` and beside the finding that cites them; every other row's links are root links to source-code files of this repository, not external references. Its questions live in the sibling `design.md` typed `research-design` | **Yes** (only in `## Sources` and inline beside a finding) | **Yes** |
| `status` | Asset folder-note: lifecycle state as flat gate booleans (`spec_design_done`…`spec_released` + `spec_cancelled`), `# Gates` callouts (H1), `# History` log (H1). See [lifecycle](./lazy-spec.lifecycle-protocol.md) | **No** | No — carries **gates**, not a per-file stage |
| `product` | Product-root LEVEL note (`<spec_path>/<leaf>.md`): the five level gates plus `spec_halted`, and the coordinator's own body sections. Owns the five system documents loose at that product root. See [status-note](./lazy-spec.status-note-protocol.md) Part 4b | **No** | No — carries **level gates** |
| `catalog` | Catalog-root LEVEL note (`<content-root>/<basename>.md`): the same five level gates and the same sections, owning the three system documents (`vision.md` / `design.md` / `tech.md`) loose at the content root — the content root carries no `ui-design.md`, and its opt-in `use-cases.md` (type `use-cases`) is no ladder document — plus the split into products. Exactly one per vault. See [status-note](./lazy-spec.status-note-protocol.md) Part 4b | **No** | No — carries **level gates** |
| `decisions` | Opt-in append-only registry of accepted decisions — project-level (`<content-root>/decisions.md`), product-level (`<spec_path>/decisions.md`), or asset-level (the asset's own folder — `<spec_path>/<slug>/decisions.md` for a root-placed asset, `<spec_path>/<folder>/<slug>/decisions.md` when the operator or the type's `default_path` named a folder). Never scaffolded; created lazily by the `decide` primitive on its first record. Carries no `spec_stage`, no `review_active` — it never enters review | **No** | No — not stage-bearing, not gated |

A file that violates its role (e.g., a source link in a `design` file) is a hard violation caught by `lazy-spec.audit`.

**Per-file stage vs gates.** A document carries a per-file `spec_stage` when its type's declaration says `stages: true`; the shipped types with the flag and the stage rules are [doc-stage](./lazy-spec.doc-stage-protocol.md) § Applies to and § Transitions. `code-report` and `test-report` are authored docs too, but carry **no** `spec_stage` — they are append-only journals, never opted into review, and play no role in any gate precondition. `decisions` carries no `spec_stage` either, for the same reason — it is an append-only registry, never opted into review, and plays no role in any gate. The `status` role carries the asset's **flat gate booleans** instead (it is a folder marker, not an authored doc) — see [gate-rules](./lazy-spec.gate-rules.md).

**Path constraints.** `status` files are only permitted at an asset folder-note path (the asset's own folder — `<spec_path>/<slug>/<slug>.md` for a root-placed asset, `<spec_path>/<folder>/<slug>/<slug>.md` when the operator or the type's `default_path` named a folder) — never at the product root. `bug` files are only permitted under `<spec_path>/bugs/<slug>/`. `architecture` files are only permitted loose at the root of a product (type `system-architecture`) — never in an asset folder; `ui-design` files are permitted in a feature's or a change's own folder and additionally loose at the product root (type `system-ui-design`, the product's shared look) — NEVER under `bugs/<slug>/` and NEVER at the content-root; `use-cases` files are additionally permitted loose at the product root (type `system-use-cases`) and at the content-root (type `use-cases`), and still NEVER under `bugs/<slug>/`; `vision` files follow the same three levels — asset folders per the type's `vision` contract, the product root, and the content-root — and are NEVER under `bugs/<slug>/`. `design.md`, and the opt-in `vision.md` / `use-cases.md` / `ui-design.md` / `test-plan.md` (test cases) / `decisions.md`, live in an asset folder; `code-plan.md`, `code-report.md`, `test-report.md` and the release's `test-plan.md` live in a release folder (`releases/<NNNNN>/`, or `releases/archive/<NNNNN>/` once archived) only; the product-level `vision.md` + `design.md` + `tech.md` + opt-in `ui-design.md` + `use-cases.md` + `architecture.md` + `test-plan.md` + `decisions.md` are loose at the product root; the project-wide `vision.md` + `design.md` + `tech.md` + opt-in `use-cases.md` + `decisions.md` are loose at the content-root and are the ONLY spec docs legal there — an asset-typed doc at the content-root is a defect.

### Removed roles

The following roles no longer exist — do not author them, do not reference them:

- **`layout`** — there is no Excalidraw layout doc/role.
- **`human-tasks`** — there is no plugin-managed human-attention dashboard.
- **`changelog`** — history lives in each document's `# History` section and in the status folder-note's.
- **`plan`** — a release's plan is `code-plan`, its test plan `test-plan`.
- **`*-index`** (`spec-index`, `features-index`, `changes-index`, `bugs-index`, `requests-index`, `backlog-index`) — container index dataview is **operator-zone**, not a plugin role. The plugin defines no `*-index` role.

### Operator-zone folder-notes carry no `spec_role`

Group folder-notes (`bugs/bugs.md`, `<spec_path>/<group>/<group>.md`, …) are **operator-zone** — same-name-as-folder folder-notes the plugin does not own. They carry **NO `spec_role`** key. The plugin writes only the managed `iconize_icon` / `iconize_color` keys (and reads a group folder-note's `description`); their bodies are operator-owned. See [layout](./lazy-spec.layout-protocol.md) Part 1.

Three same-name-as-folder folder-notes DO carry a `spec_role`: the asset status folder-note (`spec_role: status`), the product-root level note (`spec_role: product`), and the catalog-root level note (`spec_role: catalog`). The product root was operator-zone before the level coordinator existed; it is now a plugin-owned note whose `# Coordinator rules` and `# Summary` stay operator-authored inside a plugin-owned shape — `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> catalog-note backfill` is what brings an older one across, adding what it lacks and rewriting nothing.

### Request files

A request file is free-form user intake captured before classification: `<content-root>/requests/<slug>.md`, or `<content-root>/requests/<slug>/<slug>.md` when the request is a folder with attachments; once applied, the same under `<content-root>/requests/archive/`. The attachments beside the note carry no role, no owner key and no registry row; they are the operator's, and experts only read them. It carries `spec_role: request`, one of the three intake roles in § Roles, and is otherwise governed by [request-format](./lazy-spec.request-protocol.md): its own `request_*` frontmatter and lifecycle.

### Upstream unit notes

A unit note (`<repo-root>/upstream/<repo-key>/<mount>/<unit-path>/<unit-slug>.md`) carries `spec_role: upstream-unit`. A configured source's own repo-level folder-note (`<repo-root>/upstream/<repo-key>/<repo-key>.md`) carries `spec_role: upstream-source`: its fetch status and a live summary of its units. Both are intake roles of § Roles, with their own frontmatter and lifecycle documented in [config-protocol](./lazy-spec.config-protocol.md) Part 5, not the role table above. Unlike every other folder documented here, the `upstream/` mirror tree is a sibling of the content-root at the repository root, not a subtree of it — a mirrored external source is not vault content until Phase C's request accepts it in.

### Attachments

An **attachment** is any file in an asset folder that is neither one of the canonical authored docs nor the status folder-note — a mockup, a diagram, a stylesheet, a data file, an additional prose chapter. It is returned by the expert writing the document it belongs to, through that job's own `result/`, and put in place and committed by the collector — the same channel the document itself takes. It carries no `spec_role` of its own.

**Placement.** Decided by the collector from where the owner document lands; the expert names only the basename. The owner's folder is the asset folder — `<spec_path>/<slug>/` for a root-placed asset, `<spec_path>/<folder>/<slug>/` when the operator or the type's `default_path` named a folder — see [layout](./lazy-spec.layout-protocol.md) Part 1.

- **A markdown attachment** is a spec document of its own, reviewed and staged with its owner: it sits flat beside its owner, and its `spec_owner_doc` names that sibling.
- **Any other attachment** — a picture, a mockup, a stylesheet, a data file — sits in the owner's attachment folder, a sub-folder named after the owner document: `ui-design/` for the mockups of `ui-design.md`, `code-report/` for the files of `code-report.md`.
- **An attachment of `test-report.md`** sits one level deeper, in the folder of the build whose `#### build <k>` entry first links it: `test-report/build-<k>/`. One nothing links goes into the folder of the newest entry; with no entry at all, into `test-report/`. A later build never replaces an earlier build's file, so every entry keeps showing its own run.
- **Links.** The document's links to its attachments are rewritten to those paths when it lands — a `result/<file>` link always, a bare neighbour name on a line of the build entry the file landed under. The collector of the review round places an attachment of a spec document by the same rule.

**Naming.** Free. Nothing keys off an attachment's basename.

**A markdown attachment carries two authored frontmatter keys**, both written by the creating expert at creation time, plus one derived key nobody authors:

| Key | Value | What it decides |
|-----|-------|-----------------|
| `spec_owner_doc` | basename of a sibling document, e.g. `design.md` | Who owns the file: only the job whose own result document is that owner may write to it. It also marks the file as not participating in the asset's gates. |
| `spec_doc_type` | a declared type name — see § Document type | What kind of document the file is: its review class, resolved exactly as for any other typed document. Its stage is not the type's: a markdown attachment mirrors its owner's stage whatever the type's `stages` flag says. |
| `spec_stage` | mirror of the owner's `spec_stage` | Derived, never authored: an attachment has no lifecycle of its own, so its stage always copies the owner's. Written by the `set-stage` verb's cascade on every owner stage change and by the coordinator's `promote-approved` call, which owns the catch-up; the cascade passes over an attachment in its own review, so a review's file stays untouched until it finalizes. The attachment's own review verdict lives only in `review_result` and never feeds its stage. |

The authored two record different facts and are not one fact under two names. A document with a type and no owner is an ordinary asset document; a document with both is an attachment; a document with an owner and no type is a defect the coordinator escalates. The `set-stage` verb refuses an attachment as a direct target, so the mirror keeps exactly two writers, the cascade and the coordinator.

**A non-markdown attachment carries no frontmatter at all**, so there is nowhere in the file to record who owns it. Its ownership is recorded instead by the coordinator, in the status folder-note's `# Attachments` section — see [status-note](./lazy-spec.status-note-protocol.md) Part 4.

## Part 3 — File naming, header section, wikilinks

### File naming

Filenames are **role-only** — a plugin-owned spec doc's basename is its role, nothing else — with two folder-note exceptions (status + operator folder-notes carry the parent folder's name) and the request slug exception:

| Role | Filename | Allowed under |
|------|----------|---------------|
| `vision` | `vision.md` | content-root (mandatory vault spec), product root `<spec_path>/` (seeded at product creation), or an asset folder per the type's `vision` contract — never on a bug |
| `use-cases` | `use-cases.md` | content-root (type `use-cases`), product root `<spec_path>/` (product-level use cases, type `system-use-cases`), the feature asset's own folder, or `<spec_path>/changes/<slug>/` (type `use-cases`) — opt-in requirements-scenario doc at every level, never on a bug |
| `design` | `design.md` | content-root (project-wide, type `system-design`), product root `<spec_path>/` (product-level, type `system-design`), the asset's own folder — `<spec_path>/<slug>/` for a root-placed asset, `<spec_path>/<folder>/<slug>/` when the operator or the type's `default_path` named a folder (any folder except `bugs`; type `design`, `content-design` on a content asset, or `research-design` on a research asset) |
| `architecture` | `architecture.md` | the product root `<spec_path>/` ONLY, type `system-architecture` — never in an asset folder |
| `ui-design` | `ui-design.md` | product root `<spec_path>/` (product-level shared look, type `system-ui-design`), the feature asset's own folder, or `<spec_path>/changes/<slug>/` (type `ui-design`) — opt-in interface doc, never on a bug, never at the content-root |
| `tech` | `tech.md` | content-root (project-wide) or product root `<spec_path>/` — always type `system-tech` |
| `bug` | `bug.md` | `bugs/<slug>/` (bug-report doc; bugs omit design/tech/architecture) |
| `research` | `research.md` | an asset folder whose status folder-note carries `spec_asset_type: research`, beside that asset's `design.md` (typed `research-design`) |
| `code-plan` | `code-plan.md` | a release folder `<spec_path>/releases/<NNNNN>/` ONLY, archived under `releases/archive/` (opt-in plan of the release's build) |
| `test-plan` | `test-plan.md` | a feature's, change's or bug's own folder (the asset's test cases, type `test-plan`), a release folder `<spec_path>/releases/<NNNNN>/`, archived under `releases/archive/` (the release's composed plan, type `test-plan`), or the product root `<spec_path>/` (type `system-test-plan`) |
| `code-report` | `code-report.md` | a release folder `<spec_path>/releases/<NNNNN>/` ONLY, archived under `releases/archive/` (build journal, one entry per build) |
| `test-report` | `test-report.md` | a release folder `<spec_path>/releases/<NNNNN>/` ONLY, archived under `releases/archive/` (append-only test journal) |
| `status` | `<slug>.md` (matches parent asset folder name) | the asset's own folder — `<spec_path>/<slug>/` for a root-placed asset, `<spec_path>/<folder>/<slug>/` when the operator or the type's `default_path` named a folder |
| `decisions` | `decisions.md` | content-root (project-level), product root `<spec_path>/` (product-level), the asset's own folder — `<spec_path>/<slug>/` for a root-placed asset, `<spec_path>/<folder>/<slug>/` when the operator or the type's `default_path` named a folder (asset-level) — opt-in, never scaffolded, lazily created by the `decide` primitive |
| `product` | `<product>.md` (matches parent folder name) | product root `<spec_path>/` |
| `catalog` | `<basename>.md` (matches the content-root folder name) | content-root |
| group folder-note (no role) | `<group>.md` (matches parent folder name) | group folder root |
| request | `<slug>.md` | `<content-root>/requests/` (vault-wide inbox), or its own folder `<content-root>/requests/<slug>/` when the request carries attachments; `<content-root>/requests/archive/` once applied |

- No scope suffix, no name prefix, no underscores. `design.md` is just `design.md` everywhere.
- **Exception: the `status` role uses a filename matching its parent asset folder** — `chapter-log/chapter-log.md`, `changes/rename-chapter-log/rename-chapter-log.md`. This is the Obsidian folder-note convention: clicking the folder opens this file, and the file itself is hidden in the file tree. An asset folder without its status folder-note has no lifecycle state — `lazy-spec.audit` flags it.
- **Exception: level notes and group folder-notes also use the folder-note convention** — `<spec_path>/<product>.md` and the catalog root's note carry `spec_role: product` and `spec_role: catalog`; `bugs/bugs.md` and `<spec_path>/<group>/<group>.md` are operator-zone, carry NO `spec_role` and only the managed `iconize_*` keys plus `description` — see Part 2.
- **Exception: an attachment's filename is free.** An attachment is not a role-bearing document — it carries `spec_owner_doc` and `spec_doc_type` instead of a `spec_role`, and nothing reads its basename. See Part 2 § Attachments.
- **Exception: a `request` file uses a user-controlled `<slug>.md` filename.** The slug IS the identity; a request folder takes the same slug as the note inside it. Slugs are lowercase-with-hyphens, unique across the content-root `requests/` inbox, files and folders together, and separately across its `archive/`, where apply may rename the request. See [request-format](./lazy-spec.request-protocol.md).
- Folder names carry identity: group folders and asset folders use lowercase-with-hyphens; the same is recommended for product folders (the plugin reads no meaning from folder names above `spec_path`).
- **Reserved product slugs.** A product folder MUST NOT be named `vision`, `use-cases`, `design`, `ui-design`, `architecture`, `test-plan`, `tech` or `decisions`: its folder-note (`<product>.md`) would then collide with the product-level doc of that name that sits loose at the product root. `lazy-spec.audit` flags a product slug in this reserved set.
- Basenames intentionally collide across the vault (every feature and every change has a `design.md`). Collisions are disambiguated by path (in file references) and by the in-file header section (when reading).

### Header section (mandatory in every authored spec doc)

Because filenames are role-only, every authored spec doc carries a structured body header identifying its product / asset and role. Skills generate this header when they create a file; `lazy-spec.audit` enforces it.

**Frontmatter fields** (the keys the plugin reads / writes):

| Field | Applies to | Value |
|-------|-----------|-------|
| `tags` | every file | list of tag paths (includes the product tag `product/<spec_path>` + the `spec/<stage>` mirror for stage-bearing docs) |
| `spec_role` | every plugin-owned spec doc, request file and upstream note | one value of the closed set in § Roles. Group folder-notes carry NO `spec_role` — see Part 2 |
| `spec_stage` | stage-bearing authored docs ([doc-stage](./lazy-spec.doc-stage-protocol.md) § Applies to) | per-file lifecycle stage, one of `empty | draft | approved | rejected | cancelled | deferred`; mirrored to a `spec/<stage>` tag |
| `spec_design_done` | `status` files only | bool gate — see [gate-rules](./lazy-spec.gate-rules.md) |
| `spec_plan_done` | `status` files of a `release` only | bool gate |
| `spec_develop_done` | `status` files of a `release` only | bool gate |
| `spec_tests_passing` | `status` files of a `release` only | bool gate |
| `spec_built` | `status` files of a `release` only | bool gate — tests pass and the build is merged, not yet published |
| `spec_run_passing` | `test-report` files only | bool — the last test run passed; the tester writes it with its run entry, and every `flip-gate` of the release's `spec_tests_passing` overwrites it with the gate's value — see [test job](./lazy-spec.test-job.md) |
| `spec_released` | `status` files only | bool gate — published and ready for a downstream consumer |
| `spec_cancelled` | `status` files only | bool gate — freezes the ladder while true; `flip-gate <asset> spec_cancelled --off` un-cancels |
| `spec_source_requests` | every stage-bearing authored doc (`vision`, `system-vision`, `use-cases`, `system-use-cases`, `design`, `system-design`, `system-architecture`, `ui-design`, `system-ui-design`, `code-plan`, `test-plan`, `system-test-plan`, `bug`, `system-tech`, `content-design`, `research-design`, `research-report`) AND `status` folder-notes | per-doc subset on authored docs / asset-wide union on the folder-note. List of path-qualified wikilinks to request files that contributed (`[]` when created directly). Forward-only; the reverse link lives in the request body. The body's `# Sources` section is a projection of this key — see [sources](./lazy-spec.sources-protocol.md) Part 1. `code-report` / `test-report` carry neither key — they are execution journals, not sourced deliverables |
| `spec_source_docs` | every stage-bearing authored doc | per-doc list of path-qualified wikilinks to companion reference documents. See [sources](./lazy-spec.sources-protocol.md) Part 1 |
| `iconize_icon` | every folder-note (product / group / asset status) | managed iconize identifier the plugin writes from config — see [layout](./lazy-spec.layout-protocol.md) Part 1 |
| `iconize_color` | product roots, intake shelves, and asset status folder-notes — never an ordinary group folder-note | managed iconize color the plugin writes from config — see [config](./lazy-spec.config-protocol.md) § Container colour |
| `description` | group folder-notes only | operator-authored prose explaining the group; the plugin only READS it |
| `wiki_pinned_topics` | files written by a template-rendering site (`scaffold_asset.py`, `lazy-spec.create-from-code`, `lazy-spec.sync-with-code`), the `pins` verb, and `decisions.md` (written by the `decide` primitive at creation) | list of `wiki/<axis>/<value>` tag paths pinning the file's `doc-kind` (and, on asset-level files, `product` / `category`) axis values so the wiki curator's classification never overrides them. Wiki reads this key only — it never writes it |

Request files carry their own `request_*` frontmatter (see [request-format](./lazy-spec.request-protocol.md)), not the keys above.

**Body header**: immediately after frontmatter, every authored doc starts with:

```markdown
# <Title> — <role>
```

- `<Title>` is the display name — the product name, asset slug, or status name depending on role.
- There is NO breadcrumb line — that form is removed. Ancestry is carried by the file's path and frontmatter, not by a body line.
- Body content follows.

Example for `Server/Tester/chapter/chapter-log/design.md`:

```markdown
---
tags:
  - tester/chapter
  - spec/draft
spec_role: design
spec_stage: draft
spec_source_requests: []
---

# chapter-log — design

## Summary
…
```

### Wikilinks

All inter-doc references MUST use **path-qualified** wikilinks with explicit display text:

```
[[<target>|<display text>]]
```

The target is a path without `.md` and without a leading slash, and it names exactly one file. Obsidian resolves a target from the **vault root** — the settings-dir holding `.claude/lazy.settings.json` — taking the file at that exact path first and otherwise any file whose path ends with the target. Two forms follow:

- **Short form** — the path from the spec content-root (`spec.vault_root`, default `specs`): `[[core/design|core design]]` for `specs/core/design.md`. The catalog's usual form, legal only while it names one file: it has a `/`, no file sits at `<vault-root>/<target>.md`, and no other spec document's path ends with `/<target>.md`.
- **Vault form** — the full path from the vault root, content-root segment included: `[[specs/core/design|core design]]`. Always unambiguous, and required wherever the short form is not unique:
  - a document sitting at the content-root itself — `[[specs/vision|vision]]`, `[[specs/decisions#D-001 — <thesis>|D-001]]`;
  - a short form another vault path shadows — with a product at `specs/specs/`, its vision is `[[specs/specs/vision|vision]]`, because `[[specs/vision]]` is the content-root's own vision;
  - a short form that is the tail of another document's path — `[[specs/experts/vision|vision]]` beside a nested `specs/core/experts/vision.md`.

Code and audit resolve a target the way Obsidian does: `<vault-root>/<target>.md` when it exists, else `<content-root>/<target>.md`. Every link the plugin writes goes through `spec_paths.build_wikilink_target`, which emits the short form when it is unique and the vault form otherwise.

- Display text is required — it's what the reader sees.
- Bare wikilinks like `[[design]]` or `[[code-plan]]` are FORBIDDEN because role-only basenames collide by design (every feature has a `design.md`). `lazy-spec.audit` flags a bare wikilink and an ambiguous short form alike.

Examples, with the content-root at `specs/`:

- `[[Server/Tester/chapter/design|chapter design]]`
- `[[Server/Tester/chapter/chapter-log/design|chapter-log design]]`
- `[[Server/Tester/chapter/chapter-log/code-plan|chapter-log code-plan]]`
- `[[Server/Tester/chapter/changes/rename-chapter-log/design|rename-chapter-log design]]`
- `[[specs/vision|vision]]` — the content-root's own vision

A **term link** points outside the catalog: at a term's file in a terms dictionary directory, in the vault form from the vault root (`[[<dir>/<stem>|<display text>]]`, the display text being the term as the sentence uses it). The file may not exist yet — a link to a new term stays unresolved until the dictionary's curator enters it, and `lazy-spec.audit` does not report it as a broken target. How and where a term is linked is `lazycortex-core`'s `references/lazy-core.markdown-prose.md` § Terms.

Asset folder names are NOT required to be globally unique across products — the wikilink path disambiguates them. Request slugs, by contrast, are unique across the single content-root `requests/` inbox, files and folders together, and separately across its `archive/`.

## Characteristic lines

A file other than this one that holds two or more of these lines retells the role rules:

- `May contain source links`
- `Reserved product slug`
- `agrees with types`
- `upstream-source`
- `human-tasks`
