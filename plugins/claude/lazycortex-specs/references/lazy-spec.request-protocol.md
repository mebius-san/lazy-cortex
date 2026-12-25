---
name: lazy-spec.request-protocol
version: 3
description: Format contract for requests in requests/ — the file form and the folder form with attachments, the incoming folder another repository delivers a request to, frontmatter shape across the request lifecycle, the archive an applied request moves to, the status mirror tag, and the terminal status callout.
---
# Request file format

Contract for files in `<vault-root>/requests/`. The `lazy-spec.request-open` and `lazy-spec.request-apply` md-scan command-routines (deterministic Python primitives) together with `spec.catalog-coordinator`, running its routing mode on the catalog root note, are the sole writers of frontmatter and the terminal status callout. `spec.asset-coordinator` — the persona that owns each individual asset's status folder-note — never receives a Routing wake and never writes into a request's `# Routing` section. `lazy-spec.request-apply` (`${CLAUDE_PLUGIN_ROOT}/bin/apply_request.py`) is the single primitive that enacts a routing decision — attaching to an existing entity or scaffolding a new one are both branches inside it, not separate dispatched skills. `lazy-spec.request-classify` and `lazy-spec.request-find-candidates` remain standalone read-only primitives the coordinator composes in this mode. `lazy-spec.create-request` writes the body-only initial file. `lazy-spec.audit` reads this reference to validate request-file structure.

## Location

Vault-wide inbox: every open request lives in `<content-root>/requests/`, where `<content-root>` is `<settings-dir>/<spec.vault_root>` (default `<settings-dir>/specs`). A request takes one of two forms:

- **A file** — `requests/<name>.md`.
- **A folder** — `requests/<name>/`, holding the note `<name>.md` and attachments beside it: pictures, PDFs, tables, further markdown files, in subfolders too. The note is the request; everything this contract says of a request file holds for it.

Nothing else there is a request: not the inbox note `requests/requests.md`, not an attachment, not an `.md` file whose name differs from its folder's, not a note nested deeper than `requests/<name>/<name>.md`. The name is unique across both forms: a file and a folder of one name never stand side by side as two requests. Links name the note by its path, `[[<content-root>/requests/<name>/<name>]]` for a folder.

**Attachments belong to the operator.** An expert working from the request opens them and never edits, renames, moves or deletes one, and no routine writes to them. Hidden files (`.DS_Store`) are not attachments. The expert receives the list as `context/request-attachments.json`: `requests`, one entry per request that has attachments, each with `request` and `attachments` as repo-relative paths, and an `instruction` when the list is not empty. The list arrives on the review of the request itself and on the review of every document whose `spec_source_requests` names the request.

 Per-product `<product>/requests/` subfolders are NOT used — a request may target multiple products and per-product placement would require duplication. The `request/<status>` mirror tag (see "Status mirror tag" below) tells the statuses apart in a search; the place tells a request that waits for work from one already applied.

### The incoming folder

A sender outside this repository never writes into `requests/`: a file that appears there uncommitted halts the runtime. It leaves the request in the incoming folder, which git ignores, and the `lazy-spec.request-incoming` routine makes it a request. The folder is `<content-root>/requests/.incoming` unless `spec.request_incoming_dir` names another place (`lazy-spec.config-protocol.md`). Nothing in it, its `_quarantine/` included, is a request.

**What the sender delivers** — a folder `<name>/` directly in the incoming folder:

- **The note** `<name>/<name>.md`, UTF-8, with frontmatter. `request_id` is required: an id of the sender's own, unique per delivery and unchanged when the same delivery is sent again. `request_supplement_to` is added when the delivery supplements an earlier request, and holds the `request_id` of that request.
- **Attachments** beside the note, in subfolders too. A symlink or a git repository inside the folder is refused. Hidden files are not carried over.
- **The manifest** `<name>/.folder-manifest.json`, written last, in the format of the core `inbox` routine: `{"files": [{"path", "size", "sha256"}]}` over every other file of the folder. Until the folder matches its manifest nobody takes it.

**What becomes of a complete delivery**, in one tick, one commit, with a clean tree after it:

- **A new `request_id`**: the folder becomes `requests/<name>/`, or the first free `<name>-2`, `<name>-3`, … with its note renamed along, and its review is opened. `request_id` and the sender's other keys stay; `request_status`, `request_class`, every `spec_*` and `review_*` key and every `request/*` tag of the sender are replaced by the catalog's own.
- **A `request_id` the catalog already holds**, the archive and landed supplements included: nothing is created, and the delivered folder is removed.
- **A supplement to a request not applied yet**: every file, the supplement's note included, lands in `requests/<request>/<name>/` as attachments. The request's own note does not change. The request has the folder form; a single-file request takes no supplement.
- **A supplement to an applied request**: a new request, with a line under its title that links to the applied one.
- **A supplement to a request that still waits in the incoming folder**: it waits there too.
- **Anything else** — no note, no `request_id`, an unknown or circular `request_supplement_to`, a file git ignores, a review or a commit that fails: the catalog stays as it was, the folder moves to `_quarantine/errors/` inside the incoming folder, and an incident carries the reason. The incident closes when the folder leaves the quarantine: deleted, or repaired and moved back.

### The archive

An applied request lives in `<content-root>/requests/archive/`, whatever its outcome: accepted, accepted with `reference` lines alone, or rejected. `lazy-spec.request-apply` moves it there and is the only writer of the archive, apart from the plugin's migration step for requests applied before the archive existed.

- **The name.** The request takes the name of the block's `request name=<slug>` line (§ Routing-block grammar), else keeps its own. Both forms keep their shape: `requests/archive/<name>.md`, or `requests/archive/<name>/<name>.md` with the attachments beside the note. A folder moves whole, and the folder and its note take the new name together. A folder without a note beside a single-file request, which holds what that request's experts returned, moves and is renamed with it.
- **A taken name.** A file or a folder of the archive that holds the name keeps it; the request takes the first free `<name>-2`, `<name>-3`, … Nothing in the archive is ever overwritten. The names `archive` and `requests` are reserved and count as taken.
- **One move, one commit.** The path changes once, before any link to the request is written, and the move rides the apply commit. A pass that fails before its commit puts the request back unchanged.
- **Links follow.** Every path-qualified wikilink to the request under the content root is rewritten in the same commit, and so is the `spec_upstream_request` of the upstream unit that raised it. Relative links that the move would break, the request's own among them, are rewritten too. Attachments of a folder request are not edited.
- **Nothing processes the archive.** `open-request` and `apply-request` answer `not-a-request` on everything in it. Its requests still count in the inbox statistics, and experts still receive their attachments.

The inbox folder-note `requests/requests.md` is always present and committed — `lazy-spec.install` seeds it and the install contract keeps it tracked — so `requests/` is a tracked directory even when no request files have been created yet.

## Frontmatter

### After `lazy-spec.request-open` touches the file (initial)

```yaml
---
spec_role: request                  # static; identifies file kind
request_status: draft               # draft | accepted | rejected
request_class: unknown              # feature | change | bug | task | spec | plan | feedback | unknown
review_active: true                 # review loop opens immediately on first touch
review_round: 1
review_approved: false
review_phase: main                  # written by review's own opener, not by this routine
review_main_done: false             # written by review's own opener, not by this routine
tags:
  - request/draft                   # mirror of request_status (see "Status mirror tag")
---
```

`<review-cli>` stands for the review plugin's `bin/lazycortex-review` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-review/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-review/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

**Two writers, not one.** `lazy-spec.request-open` writes only the request half — `spec_role`, `request_status`, `request_class`, `tags` — and then delegates the review half to `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> start --no-commit` as a subprocess. The five `review_*` keys above are that opener's output, and all five are what the routine then requires before it treats the file as fully opened: a file carrying only three of them is `partial`, not opened. The file also gets a `> [!hint] Waiting …` banner above the body — the review loop is live from first touch, not a later transition.

### Inside review (before finalize)

The initial shape plus review-loop reserved keys managed by the dispatcher (`review_active`, `review_round`, `review_approved`, plus dispatcher-optional fields the consumer routine declares). These keys are dispatcher-owned — request-handling skills and any other authoring agent MUST NOT mutate them; overlays touching them are dropped on collect by the dispatcher.

### Post-finalize, pre-apply (apply-gate window)

Finalize strips all transient `review_*` keys and stamps a single terminal discriminator (`review_result: approved | approved-with-concerns`). The file still carries `request_status: draft` — it is waiting for the apply-gate `lazy-spec.request-apply` md-scan command-routine (the Python worker at `${CLAUDE_PLUGIN_ROOT}/bin/apply_request.py`) to fire:

```yaml
---
spec_role: request
request_status: draft               # still draft; apply-gate flips it next
request_class: unknown              # still unknown — router does not write frontmatter
review_result: approved             # or approved-with-concerns
tags:
  - request/draft
---
```

The `lazy-spec.request-apply` routine matches exactly this shape via `filter: { frontmatter: { request_status: { in: [draft] }, review_result: { in: [approved, approved-with-concerns] } } }`. Until apply fires, no other routine sees this file as actionable (the `lazy-spec.request-open` routine excludes it via `review_result: [null]`).

### Terminal (post-apply)

```yaml
---
spec_role: request
request_status: accepted            # or rejected
request_class: change               # resolved by apply from the routing prose verbatim
review_result: approved             # preserved as durable record
tags:
  - request/accepted                # mirror updates in lock-step with request_status
---
```

The body retains the original human-authored content as audit trail. A status callout above the title carries each target wikilink (written by the apply worker at `${CLAUDE_PLUGIN_ROOT}/bin/apply_request.py`); the routing scaffold is stripped — no `# Routing` section, no separate back-link list. The `# History` section (review-loop chronicle) survives.

The `lazy-spec.request-open` routine populates the request half of the first-touch frontmatter — `spec_role`, `request_status: draft`, `request_class: unknown`, `tags: [request/draft]` — and delegates the review half to `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> start --no-commit`, which writes all five `review_*` keys (`review_active`, `review_round`, `review_approved`, `review_phase`, `review_main_done`) plus the Waiting banner above the body. All five are required before the routine reads the file as opened rather than `partial`. The class stays `unknown` throughout the review loop; the apply worker overwrites it post-finalize when it stamps the terminal markers, reading the class verbatim from the verdict the router settled into its terminal section prose (see `${CLAUDE_PLUGIN_ROOT}/bin/apply_request.py`).

## Status mirror tag

`request_status: <value>` ⇒ `tags: [..., request/<value>, ...]`.

Same convention as `spec_stage` (see `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.doc-stage-protocol.md` → "Status mirror tag"). Hierarchical Obsidian tags — searchable both by parent (`#request` matches all) and by leaf (`#request/accepted` matches only accepted).

Lock-step rules:

- The request-handling subsystem (`lazy-spec.request-open` + `lazy-spec.request-apply` md-scan command-routines) is the only writer of both `request_status:` and the `request/<value>` tag.
- Every status transition rewrites both fields in one edit. Defensive sweep on rewrite: strip every prior `request/*` tag entry first, then append the new one.
- Other tags (topic, user-applied) are preserved untouched.
- `lazy-spec.audit` validates that the tag matches the field; mismatch is a finding.

The tag enables Obsidian queries without parsing frontmatter values: `#request/draft` for the active inbox, `#request/accepted` for processed (attached and/or spawned), `#request/rejected` for refused intake.

## Body distribution rules

The request body is **never copied into an entity's docs, whole or in sections** — and nothing is seeded in its place. What lands on a target at apply time is attribution only: the folder-note's `## Source requests` bullet, plus the `spec_source_requests` frontmatter link on an attach target's primary doc; the full request stays exactly one file — the request itself — and reaches the entity's own main writer through that doc's own review job context, not through a document-assembly step. Five points define the whole model:

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-specs/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-specs/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

1. **The coordinator routes, it does not describe or distribute.** `spec.catalog-coordinator`, in its routing mode, writes only verbs and structural fields into the structured routing-decision block — kind, slug, `product=`, `path=`, `targets=`, `drop=`. It never splits the request body into sections, copies prose into a target doc, or writes a per-target description for anyone to seed — writers read the request itself, never a re-telling.
2. **The worker attributes, it never seeds prose.** `lazy-spec.request-apply` (the deterministic Python primitive, `${CLAUDE_PLUGIN_ROOT}/bin/apply_request.py`) records where the request landed and nothing more:
   - **Spawn target** — the asset folder and its status folder-note alone are scaffolded (plus the group note when missing); no authored documents are created and no review opens. The folder-note gets its `## Source requests` bullet; per-document attribution arrives later, when the coordinator's launch checkboxes create each doc via the `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> seed-doc <product> <folder-note-path> --doc <name>:<type>` primitive — one doc from the type's template chain, at stage `empty`, with the folder-note's `spec_source_requests` copied into the doc's frontmatter.
   - **Attach target** — attribution is the whole delta: `ensure_source_request` stamps `spec_source_requests` (plus the `## Requests` body projection) on the target's **primary doc** — the entity's main authored doc (`design.md` for feature/change, `bug.md` for bug; see "Primary doc" below) — the folder-note gets its `## Source requests` bullet, and the primary doc re-enters review via `start`, a fresh writer round. The only other effect is the deletion of the documents the attach line's `drop=` names; no gate is ever flipped. No callout, no delta text — the existing doc content is never rewritten or extended.
3. **The doc's own main writer builds the real text, from the source, in its own review job.** The primary doc enters (or re-enters) review exactly as any other doc does. When that review job dispatches its class's main writer, the writer's job context is not limited to guideline files — `context_from_frontmatter` (a class-config key consumed by the `lazycortex-review` dispatcher, wired for the `design` and `bug` classes) resolves every wikilink in the doc's own `spec_source_requests` frontmatter list to a file and names it as a `context` input the writer reads in place. The main writer reads the linked request file(s) directly and builds the doc's real prose from that first-hand source — there is no seeded pointer or description to start from; the request itself is the material. **A request whose body names an upstream unit** (`- Unit: \`upstream/<repo-key>/<mount>/<unit-path>\``, `lazy-spec.upstream-tick`'s own Phase C shape) does not leave the writer to infer the unit's material from that line alone — the request body carries its own `## Material` section (`upstream_tick.py`'s `_render_request_body`), a concrete Read instruction naming the unit's `source/` (current upstream state) and `processed/` (last processed snapshot) paths verbatim. That section is the deterministic hook: the request travels to the writer whole (point 2's own contract), so the instruction sitting in the body the writer already reads is what closes the chain, not an assumption that the writer will follow the `- Note:` link and guess the directory layout on its own.
4. **Attribution is what makes step 3 possible.** The `spec_source_requests` frontmatter list (per "Attribution" below) is not just an audit trail — it is the literal input `context_from_frontmatter` reads to decide which files join the writer's context. An unresolvable entry (a wikilink that no longer points at a file) becomes a warning in the job's result, never a silent drop.
5. **This applies uniformly to spawn and attach; there is no separate distribution model for either.** Both paths land the same folder-note `## Source requests` bullet at apply time; what differs is only when the per-document `spec_source_requests` stamp arrives — an attach stamps its existing primary doc directly (`ensure_source_request`), a spawn's documents each inherit the folder-note's list at their own `seed-doc` creation (a spawn scaffolds only the empty folder + note first, via the `scaffold-asset` CLI primitive).

### Routing-block grammar

The router's structured `<!-- routing-decision ... -->` comment (inside the request's `# Routing` section) carries one decision per line:

```
request name=<slug>
spawn <kind> <slug> [product=<key>] [path=<dir>] [targets=<path>[,<path>...]]
spawn-product key=<key> path=<spec_path> :: <description>
attach <repo-relative-folder-note-path | level-doc-path> [drop=<file>[,...]]
reference <repo-relative-folder-note-path>
```

The optional fields on a spawn line are order-independent — any, all, or none.

- **`request name=<slug>`** — the name the request itself takes when apply moves it to the archive (§ The archive). Lowercase latin words, digits and hyphens, no extension. The line is optional: absent, the request keeps its name. It names no target, so a block holding only this line is still a rejection. A value outside that shape is ignored: the request keeps its name and the apply run's JSON summary carries a warning. The first valid line wins.
- **`spawn-product key=<key> path=<spec_path> :: <description>`** — registers a new product. Both fields are required and so is the `:: <description>` (one or two sentences naming what the product is) — this is the one line of the grammar where the description is read rather than ignored, since no target document exists yet to carry the intent. Any other field on the line is refused: the apply run exits with an error and persists nothing. Apply wires no review classes for the product — the vault's shared classes cover its documents, and product-specific reviewers are added later as `<kind>@<key>` classes through `/lazy-review.configure`. Apply writes `products[<key>]` with the given `spec_path` and no `source` block (a request only ever spawns a design-only product; a code binding is added later through `/lazy-spec.product-config` in edit mode), scaffolds the folder and its `spec_role: product` level note, seeds `vision.md` at stage `empty` with the request attributed onto it, and opens that document's review. An unregistered `key` whose `path` already exists is a hard apply-time refusal, never a silent merge — with one exception, which is how a product nests: a folder inside a registered product's own tree whose folder-note carries no `spec_role` at all — a plain group folder — is that product's ground, and a spawn lands on it. A folder-note declaring any role refuses instead: `spec_role: product` is a foreign product, and `spec_role: status` is an asset whose own folder no product may sit on top of. So does any occupied folder no registered product encloses. A nested product inherits its ancestors' effective record, so apply writes `language` onto it only when no product above it already supplies one, and it writes no `asset_types` / `guidelines` dictionaries at all — an empty one would read as a declaration and cut the product off from that chain. Apply touches no routine: the `lazy-spec.asset-coordinator-watch` watch covers every path under the content root, so the spawned product joins it by lying there. The line carries no precondition of its own — a request may spawn a product at any time, whatever state the catalog root's own ladder is in.
- **`attach` also accepts a level document.** Besides an asset's folder-note, an `attach` line may name a system document loose at a product root or at the content root (`vision.md` / `design.md` / `tech.md`, plus `use-cases.md` / `ui-design.md` at a product root). Apply stamps `spec_source_requests` onto that document directly and reopens its review — a level note carries no `## Source requests` section, so there is no intermediate stamp on the note and no status folder-note is looked for.
- **No `:: <description>` on any other line, no `docs=`, no `tools=`.** An older request may carry a trailing `:: <description>` on a `spawn` / `attach` / `reference` line, or a `docs=<name>:<type>[,…]` or `tools=<tool>[,…]` field on a spawn line — each is tolerated at parse time and ignored: nothing is seeded from any of them, and a spawn line names no documents (documents come later, from the coordinator's launch checkboxes, per point 2 above). Writers read the request itself, never a re-telling.
- **`product=<key>`** — recognised on any spawn line, in either order relative to `targets=`. Names the product this one target spawns into, so a single request can fan out across several products in one apply run (a design that decomposes into work for more than one product's own spec tree). Absent, the apply worker falls back to its own single-product default (the first product key registered, alphabetically) — correct on a single-product vault, a silent wrong guess on a multi-product one, so the router states it explicitly on every spawn line once more than one product is registered. An unregistered `product=` value is a hard apply-time failure, never a silent fallback.
- **`path=<dir>`** — optional on any spawn line; names the PLACE the asset lands. Absent, the target type's `default_path` decides. A hint on write only — nothing ever resolves an asset's type back out of the folder it ended up in.
- **`drop=<file>[,...]`** — rides on an `attach` line only. Names the documents to remove from the existing target when the request is folded into it — the attach drop list (`lazy-spec.attach-drop-playbook.md` → the drop steps), supplied by the TARGET type's playbook and never derived by the apply worker. Each name is a bare sibling filename (no path separator, no `:`), never the asset's status folder-note or its start document, and `drop=` is refused on a level-document target; an invalid name aborts the whole apply with nothing dropped. The named documents are deleted and nothing else is undone: no gate is flipped, whatever the asset type. An attach line with no `drop=` means exactly "drop nothing": no job is cancelled and every file stays on disk. Absence is a decision, not an omission to be filled in.
- **`attach` or a `change` spawn onto an existing asset is the operator's tick.** For every existing asset the request would modify, the routing `[!question]` offers both lines — `attach <folder-note-path>` and `spawn change <slug> targets=<asset>` — each with a one-line consequence, and the ticked option is the line the block carries for apply. The router may recommend one but never removes either. The `routing-fold` verb carries the tick into the block, replacing any line the block held for that asset; apply folds a ticked routing question it still finds the same way before it reads the block. Apply never refuses an attach because of implementation signals; the attach refusals that remain are a halted or cancelled target and a path that does not resolve.
- **`targets=<path>[,...]`** — recognised only on a `change`-kind spawn line; each token is a product-relative path of any depth — a bare slug for an asset at the product root, `<folder>/<slug>` under a group folder, more segments for one nested deeper. Names the existing assets the new change asset's design cascades into once its own design is approved (see `lazy-spec.change-cascade-protocol.md`). Ignored (treated as absent) on every other kind/verb. Each token is validated against the product's asset tree at apply time; an unresolvable token is excluded from what gets written to `spec_targets` and surfaces as a warning in the apply run's JSON summary (stdout) — never a silent drop and never a hard failure of the whole apply pass. It does not become a `# History` line — the doc's `# History` is a different mechanism (the review-loop chronicle).
- **`reference <path>`** — names an existing asset the router judges already implements the request. Applying it writes `spec_targets` onto the REQUEST's own frontmatter (reusing the same list-typed key `targets=` writes onto a change's folder-note — one mechanism, not two) and touches nothing else — the target record holds only the wikilink, never the body: no scaffold, no doc seed, no `spec_source_requests` attribution, no review opened on the referenced asset. A request whose routing decision is entirely `reference` lines is still a full accept, not a rejection.
- Multiple `spawn` / `spawn-product` / `attach` / `reference` lines are allowed in one block (a request may fan out to several targets). Dedup is per `(kind, slug)` for spawn, per `key` for spawn-product, and per path for attach / reference (each its own set) — first occurrence wins.
- A line without a recognised `request` / `spawn` / `spawn-product` / `attach` / `reference` verb, or a blank line, is silently skipped — the router may mix structured decisions with operator-readable notes in the same block.

### Primary doc

"Primary doc" names the one authored doc every entity kind treats as its main target for request attribution: `design.md` for `feature` / `change`, `bug.md` for `bug`. It replaces the older informal abbreviation this contract used before attribution replaced whole-body distribution — that older term is gone from code and docs alike; use "primary doc" (English) / «основной док» (Russian prose).

### Per-class entity-doc applicability

Not every class spawns/attaches the same set of docs:

| Target entity kind | Has design.md | Has test-plan.md (opt-in) | Has bug.md |
|---|---|---|---|
| feature | yes | yes | no |
| change | yes | yes | no |
| bug | no | yes | yes |

Assets carry no per-asset `tech.md`, `architecture.md` or `code-plan.md` — feature/change are `design.md` plus the opt-in `test-plan.md`, bug is `bug.md` plus the same opt-in `test-plan.md`; a `code-plan.md` exists only on a release. Product-level architecture lives in `architecture.md` (`system-architecture`) at the product root, beside the product's `tech.md`; neither is ever a request-distribution target. No document — primary doc or opt-in sibling — is ever created from a request directly: every authored doc is created by the coordinator's launch checkboxes via `seed-doc`, following the launch-checkbox ladder (`lazy-spec.launch-checkbox-protocol.md`), never by request distribution. A request's attribution lands on the primary doc — at attach time when the doc exists, at the doc's own `seed-doc` creation on a spawned asset.

### Attribution — `# Sources` body section + `spec_source_requests` frontmatter

`lazy-spec.request-apply` records the contributing request in two synchronized places on an attach target's primary doc (`ensure_source_request`); on a spawned asset, each document instead inherits the folder-note's `spec_source_requests` list into its frontmatter at its own `seed-doc` creation. The two places:

- **Frontmatter** — appends the request wikilink to the doc's `spec_source_requests` list (source of truth, and the literal input `context_from_frontmatter` reads per point 4 above).
- **Body** — re-projects the `## Requests` H2 sub-section inside the `# Sources` H1 container at the end of body. The sub-section is rewritten between its `<!-- auto:spec-requests:start --> / :end -->` markers; container, owner tag (`#protected/spec/sources`), and any other sub-sections are left untouched.

Re-running apply on the same (request → doc) pair is a no-op (dedupe on wikilink uniqueness in the frontmatter list). Multi-request overlap on the same primary doc is attributed sequentially — each request's wikilink joins the list, each contributes its own row to the `## Requests` projection — and it is the doc's own main writer, reading every linked request in place, as a `context` input, on its next review round, who reconciles overlapping asks into one coherent doc. Per-line provenance in body prose is intentionally not preserved; provenance lives in `# Sources` at the request-grain.

The full attribution contract — frontmatter source-of-truth, body projection, H1 container shape, per-sub-section HTML markers, lifecycle, doctor checks, extensibility for additional source kinds — lives in [source-attribution](./lazy-spec.sources-protocol.md). A reference Python implementation of the marker manipulation primitives lives at `plugins/claude/lazycortex-specs/bin/spec_markers.py` (file is named `spec_markers.py` rather than `markers.py` to avoid a mypy duplicate-module conflict with lazycortex-wiki/bin/markers.py; the exposed class is `Markers`).

## Class taxonomy

`request_class` is an **open set**. It splits into two groups:

### 1. Closed meta classes (plugin-fixed, describe the shape / intent of the request)

| Class      | Meaning                                                                                                                             | Attach to                                  | Spawn                                   |
|------------|-------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------|-----------------------------------------|
| `task`     | Single discrete action without broader design intent ("rename foo", "add endpoint").                                                | any asset type                             | —                                       |
| `spec`     | Body already looks like a finished design doc.                                                                                       | feature / any operator-defined type        | any declared asset type                 |
| `plan`     | Body is an implementation plan (`## Phases` / `## Tasks`, `superpowers:writing-plans` shape).                                         | feature / change / any operator-defined    | any declared asset type                 |
| `feedback` | Opinion / observation without a concrete ask.                                                                                       | any existing entity                        | —                                       |
| `unknown`  | Classifier could not decide.                                                                                                         | —                                          | — (specialist asks via clarifying callout to disambiguate) |

Spawn is not a fixed word list: `apply_request.py` validates a spawn line's asset type against the shipped declarations plus whatever every registered product declares, so an operator's own type is spawnable without touching the worker. The spawn line carries the decision the worker never guesses — optional `path=` (else the type's `default_path`). It names no documents: a spawn scaffolds only the folder and its status folder-note, and every doc is created later by the coordinator's launch checkboxes via `seed-doc` (a legacy `docs=` field is tolerated and ignored).

### 2. Asset types (open set: shipped plus operator-defined)

Shipped: the types declared in `references/lazy-spec.asset-types.json` — `feature`, `change`, `bug`, `content`, `research`. Operator-defined: any keys of the product record's `asset_types` (typical examples for non-software products — `characters`, `scenes`, `chapters`), merged along the product's ancestor chain and then over the shipped set, key-by-key. A type's folder is its `default_path`, not its name, and it is a place rather than a fact — the asset's kind is the `spec_asset_type` key on its status folder-note.

| Class                                          | Meaning                                                                                | Attach                                                                  | Spawn                                                                                                              |
|------------------------------------------------|-----------------------------------------------------------------------------------------|--------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------|
| `feature`                                      | Desired NEW behaviour at the product level.                                            | the product root (`default_path` `"."`)                                   | the product root (`default_path` `"."`)                                                                               |
| `change`                                       | Modification to existing behaviour; the body names what to change.                     | `changes` folder                                                          | `changes` folder                                                                                                      |
| `bug`                                          | Defect: reproduction steps, observed-vs-expected, stack trace.                         | `bugs` folder                                                             | `bugs` folder                                                                                                         |
| *operator-defined* (`characters`, `scenes`, …) | An asset of a type declared by the operator on this product.                           | works today, via an explicit `[[path]]` wikilink to the existing asset    | supported — the worker validates the kind against the product's declared types and scaffolds into the type's folder |

Bug-class requests can attach only to existing `bug` entities (not to features); the bug describes the problem and gets its own lifecycle.

A `plan`-class request that names no existing feature / change can spawn one — same attribution model as every other spawn (§ above): the new entity starts as a folder and folder-note alone, its primary doc (`design.md`) and any opt-in `test-plan.md` sibling arriving only via the launch checkboxes, and the request body itself is never copied into any doc. The new entity still goes through its own review cycle to validate the spec.

The full valid set is resolved **dynamically** by `lazy-spec.request-classify`: the closed meta group (fixed) plus the asset types visible on the target product (or the union across every configured product when the request is not yet pinned to one). When the operator declares a new asset type via `lazy-spec.add-asset-type`, the classifier sees it on the next dispatch — no rubric update needed.

## Lifecycle invariants

The request walks three stages: the `lazy-spec.request-open` routine opens it (naked → draft frontmatter), the review loop runs (operator clarifies via review-cycle, `spec.catalog-coordinator` settles class + routing into its terminal section in its routing mode), the `lazy-spec.request-apply` worker applies it post-finalize — see `${CLAUDE_PLUGIN_ROOT}/bin/apply_request.py` for the apply implementation (self-contained Python primitive: input shape, completion sequence, terminal markers, side-effect bounds all live in the script body).

- A request file is created body-only (`lazy-spec.create-request` writes no frontmatter; `lazy-spec.request-open` adds minimal frontmatter on first scan). A request delivered through the incoming folder gets the same frontmatter from `lazy-spec.request-incoming` (§ The incoming folder).
- The request-handling subsystem is the SOLE writer of `spec_role`, `request_status`, `request_class`, and the `request/<value>` tag. Other skills / agents / humans MUST NOT mutate these. `lazy-spec.request-open` writes the minimal set at open; the `lazy-spec.request-apply` worker writes the terminal set (including `request_class`) at apply. The router (`spec.catalog-coordinator`, in its routing mode) writes only its own section body and never touches frontmatter.
- `request_status` transitions: `draft → accepted` OR `draft → rejected`. Both terminal — a request file in any terminal status is an audit record; there is no path back without manual operator intervention.
- `source_requests` on every spawned / attached folder-note resolves to an existing request file. Forward-only link — the reverse direction (request → spawned entities) lives in the terminal status callout body, not as a separate body section.
- The request stays in `<content-root>/requests/` until it is applied; apply moves it to `<content-root>/requests/archive/` once, a folder with everything in it (§ The archive). Nothing moves it again.
- The `lazy-spec.request-open` md-scan routine uses the composite filter `review_active: {in: [null], not_in: []} + review_result: {in: [null], not_in: []}` to match files that have not yet entered the review loop; the `lazy-spec.request-apply` routine uses `request_status: {in: ["draft"], not_in: []} + review_result: {in: ["approved", "approved-with-concerns"], not_in: []}` to match post-finalize files ready for apply. Terminal-state files (`request_status` ∈ `accepted | rejected`) are silent — no filter matches them. Both routines also see the attachments' `.md` files, the inbox note and the single-file requests of the archive; the worker answers `not-a-request` on them and writes nothing.
