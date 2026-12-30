---
name: lazy-spec.layout-protocol
version: 8
description: Physical disk layout for spec assets — folder kinds, the open asset-type set, folder-notes, template storage and its six-layer resolution plus one override layer per ancestor product, the sibling topology an author-doc sees, and the canonical writer of every managed key and section.
---
# Layout protocol — folder structure, asset types, templates, sibling topology

Physical disk layout: where every kind of folder and file sits, which asset types may exist and how they are declared, where doc templates come from and in what order they resolve, the relative paths an author-doc's siblings are found at, and who is allowed to write each managed key and body section.

Two neighbours carry what this contract used to hold inline, split out at 75 KB and each keeping its original Part numbers (Parts 2–3, and Parts 4–4b respectively) so existing `Part N` citations still resolve: what a document IS — its type, its role, its filename, its header, its link form — is the [file-roles protocol](./lazy-spec.file-roles-protocol.md); what an asset's status folder-note and a level note look like inside is the [status-note protocol](./lazy-spec.status-note-protocol.md). The three stay inseparable in practice (a doc's path determines its role determines its allowed content determines its body header), and the stubs below point each moved Part at its new home. The abstraction height each design level holds — what the content may elaborate and what it delegates down — is the [doc-height protocol](./lazy-spec.doc-height-protocol.md)'s contract, delivered to review experts through the class's `protocols` list.

## Part 1 — Folder structure

### Folder kinds

**Spec content-root.** All spec content lives under `<settings-dir>/<spec.vault_root>` (default `specs`), where `<settings-dir>` is the directory that holds `.claude/lazy.settings.json` (the repo root). The operator's top-level folders and the **project-wide level docs** — a loose `vision.md` + `design.md` + `tech.md` describing the whole project above every product, typed `system-vision` / `system-design` / `system-tech`, plus the opt-in `use-cases.md` — are direct children of the content-root. No config key declares them. `vision.md` is the **vault spec** and the ONLY mandatory level doc: `/lazy-spec.install` seeds its draft, and `lazy-spec.product-config` refuses to register the first product while it is absent (a pre-existing `design.md` without a vision is accepted as a legal pre-vision state) — the split into products is a consequence of the repo-wide spec. `design.md`, `use-cases.md` and `tech.md` stay optional: their existence is their declaration. The reading chain per level is vision, then opt-in use-cases, then design, then tech — the direction of reading and sourcing (a design's `spec_source_docs` names the sibling vision), enforced at the level-doc scale by operator discipline alone. Vault-relative paths (`spec_path`, wikilinks, tags) are relative to this content-root, not to `<settings-dir>`. See [config](./lazy-spec.config-protocol.md) for the `spec.vault_root` setting.

Two kinds of folders exist under the content-root:

1. **Organizational folders** — everything above a product folder. Their names, nesting, and depth are the operator's own: the plugin dictates no form and derives no meaning from a path segment — a product's identity lives in its `products[<key>]` record and its files' frontmatter, never in where it sits. A product folder may also sit directly at the content-root, with no organizational folders above it.
2. **Product folders** — the folder a registered product's `spec_path` points at (lowercase-with-hyphens recommended for the folder name). A product folder owns everything below it — its assets at the root, any group folders, and any nested product; the only loose files at the product folder level are the product folder-note (see "Folder-notes" below), the product-level docs `vision.md` + `design.md` + `ui-design.md` + `tech.md`, and the opt-in `use-cases.md` + `decisions.md`:
   - `vision.md` + `design.md` + `ui-design.md` + `tech.md` — the product-level docs, loose at the product root (NOT in a subfolder), typed `system-vision` / `system-design` / `system-ui-design` / `system-tech` (`spec_role` stays `vision` / `design` / `ui-design` / `tech`). `ui-design.md` is the product's shared look — design system, recurring screen patterns, navigation skeleton — that the assets' own `ui-design.md` refine; it exists at a product root only, never at the content-root. `vision.md` is seeded by `lazy-spec.product-config` create mode — the seeding is its whole obligation; a pre-existing product with `design.md` and no vision is a legal pre-vision state. `design.md`, `ui-design.md` and `tech.md` stay optional. There is no per-product `docs/` or `spec/` subfolder — the system itself is called "spec", so product-level reference material sits directly at the product root alongside the folder-note. Because the folder-note basename is `<product>.md`, a product slug of `design`, `ui-design` or `tech` would collide with these docs and is therefore forbidden (see [file-roles](./lazy-spec.file-roles-protocol.md) Part 3 naming).
   - `decisions.md` — the product-level decisions registry, loose at the product root. Opt-in and lazily created: it exists only once the `decide` primitive writes a product-level record into it. Its absence is never a defect. No `spec_stage`, no review — see [file-roles](./lazy-spec.file-roles-protocol.md) Part 2.
   - `use-cases.md` — the product-level use cases, loose at the product root, typed `system-use-cases` (`spec_role` stays `use-cases`): the product's actors and cross-feature scenarios, which the assets' own `use-cases.md` refine. Opt-in: the product's level note hangs a `Write use-cases` checkbox once the vision is approved, and absence is never a defect. Stage-bearing and reviewed under its own `system-use-cases` class; once it exists it holds the review of the product's `design.md` until it is approved or cancelled. It exists at a product root as a level document only — the content-root's opt-in `use-cases.md` is typed `use-cases` and stays outside the level ladder.
   - **group folders** — one per folder some asset lands in: the shipped `bugs/`, `changes/` and `releases/` (the only shipped types whose `default_path` names a folder — `feature`, `content` and `research` default to the product root itself, `"."`; `releases/` is created by the product coordinator's first `Start release`, or by the operator who writes `releases/plan.md` before it, and sits outside the container tallies of every level above it, while its own group note counts the releases by state; its `archive/` subfolder, with its own group note `archive/archive.md`, is created by the first release scaffold that moves finished releases into it, and `releases/plan.md` is the operator's own plain-text release plan, a file with no role, no type and no stage, `lazy-spec.release-owner-playbook.md` § 5), every operator-declared type's folder (e.g. `characters/`, `scenes/`), and every folder a caller named with `--path` follow ONE rule. The folder is a place, not a fact: an asset's kind is the `spec_asset_type` key on its own status folder-note, and the folder is created lazily by the first `scaffold-asset` call that lands an asset in it — nothing pre-creates an empty group folder, and a product using no changes has no `changes/`. On that first landing the scaffold also seeds the group folder-note `<folder>/<folder>.md` when none exists: an operator-zone note (protected `# Summary` skeleton plus an empty protected `# Coordinator rules` section — the group-scoped rules layer the coordinator reads between the product's rules and the asset's own — `iconize_icon` from the type's declaration and no `iconize_color` at all — an ordinary container takes only the signal of what it holds per [config](./lazy-spec.config-protocol.md) § Container colour, NO `spec_role`) whose body below the skeleton is the operator's; an already-present note is never rewritten — only its `spec:stats` region and its `spec_signal` key are recounted and, in the `releases/releases.md` of a product, `release-plan render` keeps the `# Release plan` section, on this landing and on every later one, and an asset scaffolded inside another asset's folder seeds nothing (the enclosing folder's own status note is its folder-note). A bug folder carries `bug.md` (the report: summary, repro steps, observed vs expected) plus the opt-in `test-plan.md` (its own test cases) — its plan, code and reports live on the release that ships the fix; it has NO `design.md`, NO `tech.md`, and NO `architecture.md` — no asset carries one; the architecture is the product's root `system-architecture` document.

There is **no `backlog/` folder** (removed), **no `human-tasks.md` loose file** (removed — there is no plugin-managed human-attention dashboard; container index dataview is operator-zone), and **no `changelog.md` loose file** (removed — what a document's reviews turned down or took out is recorded in its `# History` H1 section, which the review keeps, and the events of an asset via the status folder-note's `# History` H1 section, written only through the `note-history` verb and the verbs that halt, release or close — operator commands, answered questions, halts, test runs, releases; never stage moves or gate flips, whose moments live in frontmatter as `spec_approved_at` / `spec_<gate>_at`. There is no separate product-wide changelog).

**A finished bug or change leaves the ones in work.** An asset of type `bug` or `change`, or of a type that names either in `alias_of`, lies where its marks say:

- in its group folder, `bugs/<slug>/`, while it is in work;
- in `bugs/released/<slug>/` once `spec_released` is true;
- in `bugs/cancelled/<slug>/` once `spec_cancelled` is true, whatever `spec_released` reads.

Bugs and changes that lie elsewhere, a type's own folder or the product root included, get the same two subfolders beside them. The asset folder moves whole, and the links to and from it, `spec_includes` and the release plan follow in the same commit. The move is made by the verb that changes the mark: `release-close`, or `flip-gate`, which names the new folder as `moved_to`. A mark taken off brings the asset back. An asset with a document under review, or with a job at work on it, stays where it is until both are over; the `lazy-spec.collect` and `lazy-spec.runtime-gc` routines then move it. Never move such a folder by hand.

The two subfolders are created with their first asset, each with its own group note. The names `released` and `cancelled` are reserved: no asset may take them. A slug stays taken after its asset is finished, so a new bug or change never repeats one from either subfolder. An asset is named by the same token wherever it lies, `bugs/<slug>` and never `bugs/released/<slug>`: `spec_targets`, the release plan's conditions and every verb that takes a `<folder>/<slug>` token read it that way. Features, content and research never move.

**The container tallies read `spec_state`.** The asset counts on a product or group folder-note classify each design-only asset by its `spec_state`: `draft`, `in-review` and `waits-operator` count as in progress; `awaiting-release` and `in-release` count as ready — designed and waiting for, or carried by, a release; `done` counts as released.

**A product folder may contain another product folder.** The inner product's tree is its own: every path under it belongs to the inner product — the longest matching `spec_path` wins — never to the enclosing one.

### Asset types — shipped + operator-defined

Asset types are an **open set**, declared rather than enumerated. Two layers declare:

- **Shipped**: the plugin, in `references/lazy-spec.asset-types.json` — five spawnable types, `feature`, `change`, `bug`, `content`, `research`, and `release`, which no request spawns: the product coordinator creates one under `releases/` on the operator's `Start release` tick. `bug` defaults to `bugs/`, `change` to `changes/` and `release` to `releases/`; `feature`, `content` and `research` default to `"."`, the product root itself. The same file also carries the `catalog` and `product` level entries: they have no `default_path`, nothing spawns into them, and they exist only to give a level note its icon and its playbook.
- **Operator-defined**: a product, under `products[<key>].asset_types` in `.claude/lazy.settings.json` — merged along the product's ancestor chain and then over the shipped set, key-by-key, so a product may replace one field of a type an ancestor or the shipped set declares without restating the rest.

A declaration carries `{ icon, color?, playbook, alias_of?, default_path?, start_doc, vision?, guidelines? }`, and nothing that says who builds an asset of the type. `vision` is the asset-level vision contract — `mandatory` (the coordinator seeds and starts `vision.md` itself on a fresh asset, before the start document), `opt-in` (a `Write vision` launch checkbox), or `none` (the doc is illegal on the type); shipped defaults: `feature`, `change` and `content` opt-in, `bug`, `research` and `release` none; an undeclared field reads as `opt-in`. `start_doc` is the `"<file>:<doc_type>"` token naming the one document a fresh asset of the type is seeded with; `playbook` is the reference `spec.asset-coordinator` loads on every wake of an asset of the type; `alias_of` names a base type whose playbook this one borrows when it declares none of its own — the folder, icon, colour and start document stay the alias's own, and aliases never chain.

A type declared via `/lazy-spec.add-asset-type` is recognised by `lazy-spec.create-asset`, the request classifier of `lazycortex-pilot`, the coordinator, and the review daemon on their next run without a rubric or code edit. The skill writes the declaration and nothing else: **no folder is created on disk**, no folder-note is rendered, and no templates are seeded — the type's folder appears the first time an asset of it is scaffolded, and the operator-zone folder-note is theirs to author. Its design / code-plan / test-plan docs are covered by the shared behavior-keyed review classes (right-anchored `*/design.md` / `*/code-plan.md` / `*/test-plan.md` globs) — no per-type class is created.

An asset folder is `<spec_path>/<folder>/<slug>/`, where `<folder>` is the type's `default_path` unless the caller named another location — or `<spec_path>/<slug>/` when the type defaults to the product root (`"."`). Assets may nest: an asset's boundary is the folder whose folder-note carries `spec_role: status`, so a folder sitting inside another asset's folder is its own asset all the same. It holds:

- the status folder-note `<slug>.md` (`spec_role: status`, flat gates, `spec_asset_type` — see [status-note](./lazy-spec.status-note-protocol.md) Part 4 and [lifecycle](./lazy-spec.lifecycle-protocol.md));
- the document named by the type's `start_doc` — `design.md` for the shipped `feature` / `change` types, for `content` (typed `content-design` there) and for `research` (typed `research-design` there), `bug.md` for `bug`, and `code-plan.md` for `release` — the one type whose start document is opt-in: the product coordinator's `release-scaffold` creates the release note alone, and the plan arrives through the release's own `Write code-plan` row. There is no default layout: a type with no `start_doc` cannot be scaffolded at all;
- never `architecture.md`: the architecture is the product's root document (`system-architecture`), kept current with the approved designs on the product note and revised by no release build;
- `vision.md` per the asset type's `vision` contract — opt-in on a feature, a change and `content` (`Write vision` checkbox, window closes with `spec_design_done`), never on a bug, a research or a release;
- optionally `use-cases.md` and/or `ui-design.md` — feature/change layout only, NEVER on a bug; opt-in the same way as `code-plan.md` / `test-plan.md`, each created only once its launch checkbox is ticked or the product or asset declares it mandatory;
- optionally `test-plan.md` — on a feature, a change or a bug the asset's own test cases (`test-plan`), hung by `Write test-plan`, reviewed and approved like `design.md`, in no gate; on a release the composed plan of the release's testing stage. `code-plan.md` exists in a release folder only;
- `code-report.md` and `test-report.md` — a release folder's execution journals, carrying no `spec_stage`: `code-report.md` holds one `#### build <n>` entry per build, the newest first, rewritten whole by each continuation of that build, and `test-report.md` is append-only, one `#### build <n>` entry per run, the newest first; never in another asset's folder;
- optionally `decisions.md` — opt-in append-only registry of accepted decisions for this asset, never scaffolded, created lazily by the `decide` primitive on its first record; carries no `spec_stage` and plays no role in any gate or review.

There is no per-asset `tech.md` (only the product carries `tech.md` at its root) and no `layout` doc.

### Folder-notes — at every folder

Every folder in the tree carries a folder-note (the Obsidian convention: a note whose basename matches the parent folder; clicking the folder opens it). Three flavours:

| Folder | Folder-note | Kind |
|--------|-------------|------|
| product `<spec_path>/` | `<product>.md` | level note (`spec_role: product`, level gates — [status-note](./lazy-spec.status-note-protocol.md) Part 4b) |
| group folder `<spec_path>/<folder>/` | `<folder>/<folder>.md` | operator-zone (no `spec_role`) |
| finished bugs or changes `<spec_path>/<folder>/released/`, `<spec_path>/<folder>/cancelled/` | `released.md`, `cancelled.md` | operator-zone (no `spec_role`) |
| asset `<spec_path>/<slug>/`, or `<spec_path>/<folder>/<slug>/` | `<slug>.md` | status (`spec_role: status`, flat gates) |

#### Managed icon frontmatter + type description

The plugin WRITES two managed keys into folder-notes from config — `iconize_icon` and `iconize_color` (the Obsidian iconize system paints the folder from these). Every folder-note gets the icon; which of them get a colour is the two-tier container rule in [config](./lazy-spec.config-protocol.md) § Container colour — a product root takes the neutral `#64748b`, and an ordinary group folder-note carries no colour key at all.

The icon values come from `products[<key>].icon` for a product folder-note, and from `asset_types[<name>].icon` for a group folder-note (the shipped types carry theirs in `references/lazy-spec.asset-types.json`: `feature` → `LiRocket`, `change` → `LiRefreshCcw`, `bug` → `LiBug`, `content` → `LiShapes`, `research` → `LiFlaskConical`). For an asset status folder-note both keys come from the asset's own type declaration — `asset_types[<name>].icon` / `.color` — injected at scaffold time; that type colour reaches the asset, never the group folder named by the same type's `default_path`.

A group folder-note may also carry a `description` frontmatter key — the operator's prose explanation of what the folder holds. The plugin **only READS** `description` (and the operator-owned body); it never overwrites operator text. The type's own human explanation is not this key and not any config field — it is the opening chapter of the type's playbook.

#### Operator-zone folder-note bodies

Group folder-note **bodies are operator-zone**: the plugin does not manage them. They carry NO `spec_role`, NO `*-index` role, and NO plugin-managed dataview. The body is a single `# <name>` H1 plus operator-owned prose (a scaffold seeds a one-line HTML comment marking the body operator-owned). If an operator wants a container dashboard (a dataviewjs listing of the assets under that folder), they author it themselves — it is their content, outside the plugin's contract. A product's folder-note is not one of them: it is the product's level note, plugin-owned, with its operator-authored sections inside a plugin-owned shape ([status-note](./lazy-spec.status-note-protocol.md) Part 4b).

### Template storage (per-file + per-product)

Doc templates come from a **linear base keyed on filename** plus **per-context specialisations**. `spec.docs/` holds one template per document filename and serves every context; a `spec.<context>/` folder — an asset type, `product`, or `vault` — carries the structural notes that context owns (`group-note.md`, `level-note.md`; the asset-note is shared by every type from `spec.asset/` except `release`, which carries its own) plus the documents that genuinely differ from the base under the same filename. A document's type is what its template declares in `spec_doc_type`; no declaration names a template file. An asset type needs no template of its own to scaffold a document — the bases cover it — and an edit to a specialisation never affects another context:

```
.claude/templates/
├── spec.docs/                                   ← LINEAR BASE: one template per filename, shared by every context
│   ├── vision.md  use-cases.md  design.md  ui-design.md
│   ├── code-plan.md  test-plan.md  code-report.md  test-report.md
│   ├── bug.md
│   └── research.md                              ← the researcher's report, typed research-report
├── spec.research/                               ← shipped research type
│   └── design.md                                ← <slug>/design.md typed research-design (the base design.md is another document)
├── spec.product/                                ← product-level docs (at the product root) + the level folder-note
│   ├── vision.md                                ← <product>/vision.md typed system-vision
│   ├── use-cases.md                             ← <product>/use-cases.md typed system-use-cases (product root only)
│   ├── design.md                                ← <product>/design.md typed system-design
│   ├── ui-design.md                             ← <product>/ui-design.md typed system-ui-design (product root only)
│   ├── tech.md                                  ← <product>/tech.md typed system-tech
│   ├── architecture.md                          ← <product>/architecture.md typed system-architecture (products that own releases)
│   ├── test-plan.md                             ← <product>/test-plan.md typed system-test-plan (products that own releases)
│   ├── level-note.md                            ← <product>.md level folder-note; `catalog-note backfill` renders it, at a product root and at the catalog root alike
│   └── group-note.md                            ← group folder-note skeleton (product is the "group" of its asset types)
├── spec.vault/                                  ← catalog-root docs; falls through to spec.product/ for everything it does not carry (vision, tech, the level note)
│   └── design.md                                ← content-root design.md typed system-design — the one root document with sections of its own (## Products)
├── spec.feature/                                ← shipped feature type
│   └── design.md                                ← specialisation: the feature design (arc42); the base design.md is the abstract default
├── spec.content/                                ← shipped content type — one record of data written against the project's schema
│   └── design.md                                ← specialisation: the record's definition, field by field
├── spec.change/                                 ← shipped change type
│   ├── design.md                                ← specialisation
│   └── group-note.md                            ← changes/changes.md group folder-note
├── spec.bug/                                    ← shipped bug type (its `start_doc` seeds `bug.md` from the base, not `design.md`)
│   └── group-note.md                            ← bugs/bugs.md group folder-note
├── spec.release/                                ← shipped release type — the one type that carries plans and implementation
│   ├── asset-note.md                            ← <slug>/<slug>.md release status folder-note (the release's own gate set)
│   └── test-plan.md                             ← specialisation: the release test plan the tester composes
└── spec.asset/                                  ← TYPE-AGNOSTIC BASE: what a type with no folder of its own falls back on
    ├── asset-note.md                            ← <slug>/<slug>.md asset status folder-note (gates + # History)
    └── group-note.md                            ← <folder>/<folder>.md group folder-note (operator-zone)
```

Naming convention inside an asset-type template folder:

- **`group-note.md`** — the folder-note for the type's COLLECTION folder (the `<folder>/` itself, e.g. `bugs/bugs.md`). Operator-zone — plugin writes only the managed `iconize_*` keys.
- **`asset-note.md`** — the folder-note for each individual ASSET folder (`<slug>/<slug>.md`). Carries `spec_role: status`, gates, `# Gates`, `# History`. Plugin-managed.
- **`level-note.md`** (`spec.product/` only) — the folder-note for a LEVEL: a product root (`<product>.md`) or the catalog root. Carries `spec_role: product` / `catalog`, the five level gates, `# Gates`, `# Status brief`, `# History`. Plugin-managed, and never instantiated by a scaffold — the `catalog-note backfill` verb owns it ([status-note](./lazy-spec.status-note-protocol.md) Part 4b).
- The named docs (`design.md`, `bug.md`, `tech.md`, `code-plan.md`, `test-plan.md`, `code-report.md`, `test-report.md`) — authored content the operator + lazy-review experts fill in.

**An operator-defined type ships no template folder, and none is seeded for it.** `/lazy-spec.add-asset-type` writes the type's declaration and stops — it copies no files into `.claude/templates/spec.<name>/`. A type with no folder of its own resolves every document from the plugin's linear base (`spec.docs/`) and its status folder-note from the type-agnostic base (`spec.asset/`), which is why a type needs no template to be scaffoldable. An operator who wants a specialisation creates `.claude/templates/spec.<name>/` by hand and drops in the files to override — the resolver picks them up on the next scaffold, with no registration step. A specialisation declares the same `spec_doc_type` the type's `start_doc` names; a file of another type under that name is refused.

Diagram exemplars are owned by the `lazycortex-diagram:lazy-diagram.draw` engine (shipped by the lazycortex-diagram plugin), and this template tree has no say in them. There is **no per-product diagram-exemplar override**: the drawer's input list carries no override key, and its mermaid writer resolves each kind's exemplar from the diagram plugin's own template directory. A product that needs a different diagram house style changes the exemplar the diagram plugin ships; nothing under `.claude/templates/` is consulted for it.

**Template resolution (context plus filename).** When a document is seeded — by `lazy-spec.create-asset`, `seed-doc`, or `catalog-note backfill` — the lookup key is the context the document is created in and its own filename, in this order, first hit wins:

1. **Per-product override** — `.claude/templates/spec.<context>/<compound-key>/<file>.md` (operator-authored variant for one specific product; compound-key matches the product's settings key; the `vault` context has no product layer).
1b. **Ancestor-product override** — the same `.claude/templates/spec.<context>/<compound-key>/<file>.md` path for each ancestor product of the owning one, innermost ancestor first, outermost last. A nested product with no template of its own inherits its parent's, exactly as it inherits the parent's record (`${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.config-protocol.md` § Effective record). A top-level product has no ancestors and this layer is empty.
2. **Consumer context baseline** — `.claude/templates/spec.<context>/<file>.md` (the context-level baseline in the consumer vault — where an operator's own specialisations live, for a shipped type and an operator-defined one alike).
3. **Plugin context baseline** — `${CLAUDE_PLUGIN_ROOT}/templates/spec.<context>/<file>.md` (the plugin-shipped specialisation; exists only where a context genuinely diverges from the base — `spec.feature/design.md`, `spec.content/design.md`, `spec.research/design.md`, the `spec.product/` and `spec.vault/` documents, `spec.change/design.md`, and the `spec.release/` files).
4. **Consumer linear base** — `.claude/templates/spec.docs/<file>.md` (one consumer file for every context that has no specialisation of that filename above it).
5. **Plugin linear base** — `${CLAUDE_PLUGIN_ROOT}/templates/spec.docs/<file>.md`, one template per document filename. Any context or per-product override of the same filename still wins over it; it exists so a context needs no doc template of its own.
6. **Plugin type-agnostic base** — `${CLAUDE_PLUGIN_ROOT}/templates/spec.asset/<file>.md`, the structural notes (`asset-note.md`) every type shares — no type ships a copy of its own. The LAST layer.

**Type check.** After the first hit, the resolver reads the file's own `spec_doc_type` and compares it with the type the caller expects (the type half of `start_doc` / `--doc <name>:<type>`). A file declaring another type is a `logical` refusal naming the file, its type and the expected one — a base `design.md` never stands in for a product's or a research asset's design silently. A file declaring no type (a consumer override written before typing landed) is accepted, and the caller stamps the expected type into the seeded document.

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-specs/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-specs/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

**A custom filename resolves by type.** A document may carry any name (`notes.md` typed `design`); when no layer holds that filename, the resolver walks the same layers again and takes the first template whose `spec_doc_type` is the expected type. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> template resolve --context <ctx> [--product <key>] [--type <t>] <file>` prints the chosen file, its type and its layer — the one way a skill asks for a template path.

When the type declares an `alias_of`, the base type's own three layers (1–3) are consulted after the alias's own three and before layer 4 — an alias-local template outranks every base layer, not only the layer matching its own. The `vault` context falls through to `product` the same way, which is how the two levels share one `level-note.md`.

There is no settings field for this — folder + file presence is the single signal at each layer.

### Generic Layout

All products follow this shape. No concrete names appear in this rule — skills discover products at runtime from the `products` settings section (see [config](./lazy-spec.config-protocol.md) for product registration).

```
<settings-dir>/                              ← repo root (holds .claude/lazy.settings.json)
└── specs/                                   ← content-root (<spec.vault_root>, default "specs")
    ├── vision.md                            ← mandatory vault spec — project-wide vision (system-vision), seeded by /lazy-spec.install
    ├── design.md                            ← optional — project-wide design (system-design)
    ├── tech.md                              ← optional — project-wide tech (system-tech), loose at the content-root
    ├── decisions.md                         ← opt-in — project-level decisions registry, lazily created
    ├── use-cases.md                         ← opt-in — project-level use cases, absence is never a defect
    ├── <operator folders…>/                 ← free-form organizational nesting, operator's own (any depth, or none)
    │   └── …/
    │       └── <product>/                   ← product folder (root of the product's spec_path)
    │           ├── <product>.md             ← product folder-note (operator-zone; managed iconize_icon)
    │           ├── vision.md                ← product-level vision (seeded at product creation)
    │           ├── design.md                ← product-level design (loose at product root)
    │           ├── ui-design.md             ← product-level shared look (loose at product root; product roots only)
    │           ├── tech.md                  ← product-level tech (loose at product root)
    │           ├── decisions.md              ← opt-in — product-level decisions registry, lazily created
    │           ├── use-cases.md              ← opt-in — product-level use cases (system-use-cases), absence is never a defect
    │           ├── architecture.md           ← opt-in — the product's code structure (system-architecture); products that own releases, revised from the product note
    │           ├── test-plan.md              ← opt-in — the product's standing test instructions (system-test-plan); products that own releases
    │           ├── <slug>/                  ← feature asset folder — default_path "." lands it straight at the product root
    │           │   ├── <slug>.md            ← status folder-note (spec_role: status, flat gates)
    │           │   ├── vision.md            ← opt-in on a feature — Write vision checkbox
    │           │   ├── use-cases.md         ← opt-in — present only when authored
    │           │   ├── design.md
    │           │   ├── ui-design.md         ← opt-in — present only when authored
    │           │   ├── test-plan.md         ← opt-in — the feature's test cases (Write test-plan)
    │           │   └── decisions.md         ← opt-in — asset-level decisions registry, lazily created
    │           ├── <nested-product>/        ← a product registered with a spec_path under this one; its own level note, documents and assets; reads this product's rules and documents
    │           ├── changes/
    │           │   ├── changes.md           ← group folder-note (operator-zone); its stats count the finished changes too
    │           │   ├── released/            ← released changes: released.md and one <slug>/ each
    │           │   ├── cancelled/           ← cancelled changes: cancelled.md and one <slug>/ each
    │           │   └── <slug>/              ← change asset folder
    │           │       ├── <slug>.md        ← status folder-note
    │           │       ├── vision.md        ← opt-in on a change — Write vision checkbox
    │           │       ├── use-cases.md     ← opt-in
    │           │       ├── design.md
    │           │       ├── ui-design.md     ← opt-in
    │           │       ├── test-plan.md     ← opt-in — the change's own test cases, after the cascade converges
    │           │       └── decisions.md     ← opt-in — lazily created
    │           ├── bugs/
    │           │   ├── bugs.md              ← group folder-note (operator-zone); its stats count the finished bugs too
    │           │   ├── released/            ← released bugs: released.md and one <slug>/ each
    │           │   ├── cancelled/           ← cancelled bugs: cancelled.md and one <slug>/ each
    │           │   └── <slug>/              ← bug asset folder
    │           │       ├── <slug>.md        ← status folder-note
    │           │       ├── bug.md           ← report: summary, repro steps, observed vs expected (no design.md, no tech.md)
    │           │       ├── test-plan.md     ← opt-in — the bug's test cases
    │           │       └── decisions.md     ← opt-in — lazily created
    │           ├── releases/                ← products that own releases only; outside the container tallies
    │           │   ├── plan.md              ← the operator's plain-text release plan, frontmatter with its icon only; absent when the product plans nothing
    │           │   ├── releases.md          ← group folder-note (operator-zone); its stats count the releases by state; carries `# Build rules` and `# Test rules`
    │           │   ├── archive/             ← finished releases, moved here when the next release is created
    │           │   │   ├── archive.md       ← group folder-note (operator-zone); its stats count the archived releases
    │           │   │   └── <NNNNN>/         ← an archived release folder, same contents as below
    │           │   └── <NNNNN>/             ← release asset folder — the sequence number, zero-padded to five digits
    │           │       ├── <NNNNN>.md       ← status folder-note: the full ladder, spec_version (<major>.<release number>.<build>), spec_includes, tag release/<x-y-z>
    │           │       ├── code-plan.md     ← opt-in — the build's plan (planner)
    │           │       ├── test-plan.md     ← opt-in — the release's composed test plan (tester)
    │           │       ├── code-report.md   ← build journal, one #### build <n> entry per build
    │           │       ├── test-report.md   ← append-only test journal, #### build <n> entries
    │           │       └── decisions.md     ← opt-in — lazily created
    │           └── <folder>/                ← an asset type's folder (its `default_path` under `asset_types`)
    │               ├── <group>.md           ← group folder-note (operator-zone; description + managed iconize_icon)
    │               └── <slug>/              ← asset folder
    │                   ├── <slug>.md        ← status folder-note
    │                   ├── design.md
    │                   └── decisions.md     ← opt-in — lazily created
```

An asset folder of any category may additionally hold **attachments** — files an expert returned alongside the document it was writing (a mockup, a diagram, a data file, an extra prose chapter) and the `land-result` collector placed. They are not drawn in the tree above because they carry no fixed names. They lie in the document's own folder, per the next section. See [file-roles](./lazy-spec.file-roles-protocol.md) Part 2 § Attachments for what an attachment is and which keys it carries.

### A document with further files is a folder

- **A document that needs no further file** is one file, `<name>.md`.
- **A document that has further files** (mockups, pictures, data files, markdown attachments) is a folder `<name>/`: the document is the folder's note `<name>/<name>.md`, and every further file lies inside. A folder named after a document never lies beside that document.
- **Every document of the catalog follows this**: a level document, an asset's document, and an asset's main document too (`bugs/<slug>/bug/bug.md`, never merged with the asset's status note). The one exception is the operator's release plan `releases/plan.md`: it has no type and stays one file.
- **The first further file makes the folder.** The code that puts the file in place first moves the document into its folder, in one commit with every link to the document, every link out of it and the `# Attachments` registry. A document of which nothing but the text is left stays a folder.
- **`history.md` beside the note** is the history of a document split into parts: what its reviews turned down or took out, one history for all the parts. It has no frontmatter, holds the one section `# History` (`#protected/review/history`), and is no document, no attachment and no asset: it carries no role, no type, no stage and no `spec_owner_doc`, never enters review, and gets no line in `# Attachments`. The review loop creates it (`lazy-spec.file-roles-protocol.md`).
- **A document's folder is not an asset.** Its note carries a `spec_doc_type`, which an asset's, a product's and a group's own note never does; that is what tells them apart. `spec_role`, `spec_stage`, review and approval belong to the document and do not change with its form.
- **The document is named by its filename alone** (`spec_owner_doc: ui-design.md`, a `drop=` name, `target_doc`), and both forms answer to it. Everywhere a contract writes `<folder>/<name>.md`, the folder form `<folder>/<name>/<name>.md` is meant as well. In the bin modules `doc_paths.locate` finds the document and `doc_paths.home` the folder of its asset; no code composes the path itself.
- **A report is divided by builds.** `code-report` and `test-report` are folders from the first build on: the note keeps the title, the discussion and the list of builds under `# Parts`, and each build's entry lies in `build-<k>.md` beside it. An entry with further files lies in a folder of its own with them, `build-<k>/build-<k>.md`. A report written before this layout is divided when the next build lands.

## Part 2 — File roles

**Moved out — read `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.file-roles-protocol.md`** for what a document IS: the open `spec_doc_type` set and its two declaring layers, the closed `spec_role` set with its per-role content and stage rules, the path constraints each role is legal under, the removed roles, the operator-zone folder-notes that carry no role at all, and attachments with their `spec_owner_doc` / `spec_doc_type` pair. That file keeps this Part's number.

## Part 3 — File naming, header section, wikilinks

**Moved out — read `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.file-roles-protocol.md`** for role-only filenames and their four exceptions, the reserved product slugs, the frontmatter-field table every authored doc is written against, the mandatory `# <Title> — <role>` body header, and the path-qualified wikilink form bare links are forbidden in favour of. That file keeps this Part's number.

## Part 4 — Status file (folder-note) shape

**Moved out — read `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.status-note-protocol.md`** for the asset status folder-note: its flat-gate frontmatter schema, the seven protected H1 sections in order with their `#protected/spec/<region>` owner tags, the launch-checkbox and `# Attachments` line shapes, and the shared-primitive pointers (`lazy-spec.flip-gate`, `lazy-spec.gate-tick`, `lazy-spec.set-stage`, the source-resolution trio). That file keeps this Part's number.

## Part 4b — Level note (product root and catalog root) shape

**Moved out — read `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.status-note-protocol.md`** for the two LEVEL notes: the `catalog-note backfill` verb that brings both to schema, the four-gate frontmatter, and the seven-section body whose required roster is stricter than a status note's. That file keeps this Part's number.

## Part 5 — Asset sibling topology (from an author-doc's POV)

An author-document lives at `<spec_path>/<slug>/`, or at `<spec_path>/<folder>/<slug>/` when the type or the caller named a folder. Wherever an agent reads or writes an author-doc, sibling and product-level docs are at predictable relative paths. The table is written for a document that is one file; from a document that is a folder's note every path starts one level higher, and a target that is a folder is `<name>/<name>.md`. From a finished bug or change, in `released/` or `cancelled/`, a path to a product-level doc starts one level higher too:

| Target | Relative path from an asset's author-doc |
|--------|-------------------------------------------|
| Sibling `design.md` (or `bug.md` for bug-category) | `./design.md` (or `./bug.md`) |
| Sibling status folder-note | `./<slug>.md` (basename = the parent folder name) |
| Sibling `code-plan.md` (opt-in — may not exist) | `./code-plan.md` |
| Sibling `test-plan.md` (opt-in — may not exist) | `./test-plan.md` |
| Sibling `code-report.md` (opt-in — may not exist) | `./code-report.md` |
| Sibling `test-report.md` (opt-in — may not exist) | `./test-report.md` |
| Sibling `decisions.md` (opt-in — may not exist) | `./decisions.md` |
| Attachment of the document itself (free-named — may not exist) | `./<file>`, the document being its folder's note |
| Product-level `design.md` | `../../design.md` |
| Product-level `tech.md` | `../../tech.md` |
| Product-level `decisions.md` (opt-in — may not exist) | `../../decisions.md` |
| Project-level `decisions.md` (opt-in — may not exist) | `<content-root>/decisions.md` — resolve from the vault root, not by relative hops |

When an agent works over a specific author-doc, the canonical references it needs are usually already listed in that doc's `spec_source_docs` frontmatter — resolving those wikilinks is preferred over reasoning about paths from first principles (the dispatcher names the resolved files as `context` inputs the agent reads in place). See [sources](./lazy-spec.sources-protocol.md) Part 1.

## Part 6 — Canonical writer per artifact (sanity check)

Every plugin-managed artifact in this table has the writers it names, and no other. Any other agent / skill / human writing to a key or section it does not own is a contract violation; `lazy-spec.audit` and `lazy-core.audit` flag this. The sections of a status folder-note and a level note, and who writes each, are `lazy-spec.status-note-protocol.md` Part 4 and Part 4b; `# Gates` and `# History` there have several writers.

| Artifact | Canonical writer |
|----------|------------------|
| `spec_stage` on any author-doc | `lazy-spec.set-stage` (single writer; field changes only through it) |
| `spec_stage` on a markdown attachment | `lazy-spec.set-stage`'s owner cascade, plus the `promote-approved` verb `spec.asset-coordinator` calls each wake, which owns the catch-up — never the creating expert, never a direct `set-stage` call |
| `spec_*_done` gates on a status folder-note | `lazy-spec.flip-gate` (invoked by `spec.asset-coordinator` — with `--auto` for the derived gates, per `lazy-spec.gate-rules.md` § 3) |
| `spec_source_requests` frontmatter + body `## Requests` sub-section | the `enact-decision` verb |
| `spec_source_docs` frontmatter + body `## Docs` sub-section | `lazy-spec.create-asset` (initial scaffold) / the `refresh-sources` verb behind `lazy-spec.refresh-sources` (resync) |
| `iconize_*` on a folder-note | `lazy-spec.create-asset` (asset status), `lazy-spec.product-config` (product / group folder-notes) |
| Body prose of an author-doc | the operator + lazy-review experts (`main` writer, `validation` writers, `terminal` writer per the doc's review-class) — exception: removing a tagged `[!decision]` callout from the body and inserting its registry link in its place is the `promote` operation of the `decide` primitive, regardless of which caller invokes it (`lazy-spec.set-stage`'s approval transition, `/lazy-spec.record-decision promote`, or the coordinator) |
| `# Review log` H1 section (`#protected/review/log`) of an author-doc | the review loop (`lazycortex-review`); it lives while the review runs and is removed at approval |
| `# History` H1 section (`#protected/review/history`) of an author-doc, or `history.md` beside the note of a document split into parts | the review loop when a review ends; `lazy-spec.sync-with-code` through `note-history` when it removed a statement |
| `# Sources` H1 section + the `#protected/spec/sources` owner tag | specs writers (the `enact-decision` verb, `lazy-spec.create-asset`, `lazy-spec.refresh-sources`) — never lazy-review, never operator-bypass |
| `decisions.md` body — all four operations (`add`, `supersede`, `obsolete`, `promote`) | the `decide` primitive (sole writer), except the `#protected/wiki/see-also` H1 section, which is owned by `lazycortex-wiki` per its `#protected/<owner>/<region>` tag |
| `# Attachments` H1 section + the `#protected/spec/attachments` owner tag | `spec.asset-coordinator`'s own pen — written directly, never through a verb |
| `spec_owner_doc` / `spec_doc_type` on an attachment | the expert that writes the file into its job's `result/`, at creation time — never derived or backfilled by another writer, and never edited in place afterwards |
| Body of an attachment | the job whose own result document is the attachment's `spec_owner_doc` — every other role reads it and leaves it alone |
| `wiki_pinned_topics` frontmatter | the file-creation sites that render it into a template (`scaffold_asset.py`, `lazy-spec.create-from-code`, `lazy-spec.sync-with-code`), the `decide` primitive (on `decisions.md` at creation), and the `pins` verb (backfill on existing files) |

Any attempt by an expert or agent to write into a frontmatter key or body section not owned by it per this table is a contract violation.
