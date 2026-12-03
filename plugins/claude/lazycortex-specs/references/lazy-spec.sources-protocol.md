---
name: lazy-spec.sources-protocol
version: 1
description: Contract for external references a spec doc carries — source attribution, source-code links, and product dependencies, with forward-only frontmatter as source of truth.
---
# Sources protocol — attribution, code links, dependencies

Every external reference a spec doc carries goes through one of three channels. They share a single principle: forward-only links in frontmatter as source of truth, optional body-rendering as a projection.

- **Source attribution** (Part 1) — `spec_source_requests` + `spec_source_docs` → `# Sources` H1 section. Records *which inputs contributed* (requests) and *which docs to read alongside* (source-docs).
- **Source-code links** (Part 2) — `lazy-spec.source-url` primitive. Root links from a spec doc to files of the product's code in the same repository.
- **Product dependencies** (Part 3) — `products[<key>].dependencies` config + `lazy-spec.resolve-dependency` primitive. Informational metadata about upstream products and external tools.

## Part 1 — Source attribution (`spec_source_*` + `# Sources` section)

How an asset (and each of its authored docs) records which external inputs contributed to it AND which reference documents accompany it. Two `spec_source_*` frontmatter keys are sources of truth; the body's `# Sources` H1 section is a human-readable projection of both.

The pattern is cross-spec — every stage-bearing authored doc at every level (asset-level `design.md`, `use-cases.md`, `ui-design.md`, `test-plan.md`, `bug.md`, `research.md` and its `research-design` sibling, a release's `code-plan.md`, plus product-level and content-root `vision.md`, `use-cases.md`, `design.md`, `ui-design.md`, `tech.md`, and the product root's `architecture.md`) and the asset's status folder-note carry the same attribution shape. The opt-in `code-report.md` / `test-report.md` journals carry neither key — they are execution logs, not sourced deliverables. Today two source kinds contribute — requests (via `lazy-spec.request-apply`) and source-docs (via `lazy-spec.create-asset` at scaffold time + `lazy-spec.refresh-sources` later); the body shape is designed so additional source kinds (external links, RFCs, tickets) can land alongside them without restructuring.

### Frontmatter — `spec_source_requests`

A list of path-qualified wikilinks pointing at request files in the vault-root `requests/` inbox. Forward-only — the reverse link (request → asset) lives in the request's terminal status callout body, not as a separate field.

Lives on:
- every stage-bearing authored spec doc (the full stage-bearing set of [file-roles](./lazy-spec.file-roles-protocol.md) § Frontmatter fields — `vision`, `system-vision`, `use-cases`, `system-use-cases`, `design`, `system-design`, `system-architecture`, `ui-design`, `system-ui-design`, `code-plan`, `test-plan`, `system-test-plan`, `bug`, `system-tech`, `content-design`, `research-design`, `research-report`) — the per-doc subset of requests that contributed to THIS doc;
- the asset's status folder-note — the union of every request that has ever attached to the asset.

`[]` when the doc / asset was created directly (no request origin).

`lazy-spec.audit` validates the forward link: every wikilink resolves to an existing request file under the vault-root `requests/` inbox. Unresolvable wikilinks are a FAIL finding.

### Frontmatter — `spec_source_docs`

A list of path-qualified wikilinks pointing at reference documents that any agent processing this document should see as context. Distinct from `spec_source_requests`: requests record *provenance* (where the doc's content came from); source-docs record *companion references* (what the doc relies on or relates to).

Lives on every stage-bearing authored spec doc (the same full stage-bearing set as `spec_source_requests` above). Folder-note (status file) does NOT carry `spec_source_docs` — it's a managed status artifact with gates and `# History`, not content with companion references. `code-report.md` / `test-report.md` carry neither `spec_source_docs` nor `spec_source_requests`.

Defaults are written by `lazy-spec.create-asset` at scaffold time. The operator may extend or trim the list manually.

Wikilinks MUST be **path-qualified** (e.g. `[[<spec_path>/<slug>/design]]` for an asset at the product root, `[[<spec_path>/<folder>/<slug>/design]]` for one under a group folder, not bare `[[design]]`) because asset slugs and doc basenames repeat across the vault — bare `[[design]]` is ambiguous. A content-root document, or any target whose short form is not unique, takes the vault form (`[[specs/vision]]`) — [file-roles](./lazy-spec.file-roles-protocol.md) § Wikilinks owns both forms and the resolution order.

Consumers (read-only):
- `lazycortex-review` dispatcher resolves each wikilink and names the resolved file as a `context` input the expert reads in place (read-only), at the path it has when the job runs;
- `lazy-wiki` curator and `lazy-spec.audit` may read `spec_source_docs` for their own cross-referencing.

`lazy-spec.audit` validates: every wikilink resolves to an existing file in the vault. Unresolvable wikilinks are a FAIL finding.

### Body — `# Sources` H1 section

An H1 section at the end of every populated authored doc body. It is a container; sub-sections under it carry the actual entries grouped by source kind.

```markdown
# Sources
#protected/spec/sources

## Requests
<!-- auto:spec-requests:start -->
- [[<request-wikilink>|<display>]] — <YYYY-MM-DD>
<!-- auto:spec-requests:end -->

## Docs
<!-- auto:spec-docs:start -->
- [[<doc-wikilink>|<display>]]
<!-- auto:spec-docs:end -->
```

Three layers of ownership, each load-bearing:

| Layer | Role |
|---|---|
| H1 heading `# Sources` | Section boundary; visible in the doc outline, sibling of `# History` (the lazy-review historian's audit section). The container itself carries no managed inner content — it just hosts the per-kind sub-sections below. |
| Owner tag `#protected/spec/sources` on the first content line | Cross-plugin signal honoured by `lazy-review.finalize` — the entire section survives finalize byte-for-byte. Specs is the only writer of the section's contents; foreign plugins must not touch it. |
| Per-sub-section HTML markers `<!-- auto:spec-<kind>:start --> / :end -->` | Mechanical rewrite boundary scoped to one sub-section. Each automated source kind gets its own marker pair; the writer for that kind owns ONLY the bytes between its pair. Sub-sections without markers (operator-authored kinds, e.g. a hand-curated `## External links`) are preserved untouched and may freely coexist with auto-managed sub-sections under the same `# Sources` container. |

#### `## Requests` sub-section — projection from frontmatter

The bullet list between `<!-- auto:spec-requests:start --> / :end -->` is a deterministic projection of `spec_source_requests`:

- one bullet per wikilink, in the same order as the frontmatter list;
- bullet format: `- [[<request-wikilink>|<display>]] — <YYYY-MM-DD>` where the date is the day the wikilink first appeared in the frontmatter;
- duplicates dedupe on the wikilink (the date stays from the first appearance).

`lazy-spec.request-apply` is the writer. On every attach or spawn enactment:
1. update the doc's frontmatter `spec_source_requests` (append the request wikilink if not already present);
2. re-project the `## Requests` sub-section from the now-current frontmatter list — rewriting only the bytes between the request-kind markers.

The `refresh-sources` verb behind `lazy-spec.refresh-sources` is the second writer: on demand it re-projects `## Requests` from the frontmatter list in the same format, so a sub-section edited by hand comes back in line with its source of truth.

Frontmatter is the source of truth; the body sub-section is a projection. A doctor check (planned) verifies the two are in sync.

#### `## Docs` sub-section — projection from frontmatter

The bullet list between `<!-- auto:spec-docs:start --> / :end -->` is a deterministic projection of `spec_source_docs`:

- one bullet per wikilink, in the same order as the frontmatter list;
- bullet format: `- [[<doc-wikilink>|<display>]]` (no date — docs are stable references, not point-in-time events);
- the `<display>` default is shape-aware so the rendered bullet reads sensibly without operator rewrites:
  - product-level docs (`<spec_path>/<role>`) render as `<product> — product <role>` (e.g. `[[<spec_path>/design|<product> — product design]]`);
  - sibling-asset docs (`<spec_path>/<…>/<slug>/<role>`, the asset folder at any depth under the product root — the second-to-last segment of the path) render as `<slug> — <role>` (e.g. `[[<spec_path>/<slug>/design|<slug> — design]]` for an asset at the product root, `[[<spec_path>/<folder>/<slug>/design|<slug> — design]]` under a group folder);
  - any other shape falls back to the bare last segment of the wikilink path.
  The operator may rewrite the display to a more meaningful gloss (e.g. `[[<spec_path>/design|<chapter>: product spec]]`) and the writer preserves these operator-edited displays across re-projections by matching on the wikilink path (the bytes left of the `|`);
- duplicates dedupe on the wikilink path.

Writers:
- `lazy-spec.create-asset` at scaffold time — writes the default `spec_source_docs` per doc-role AND emits the initial `## Docs` sub-section with the projected bullets.
- the `refresh-sources` verb, which `lazy-spec.refresh-sources` calls on demand — re-projects the `## Docs` sub-section from the current `spec_source_docs` frontmatter list in the format above, preserving operator-edited displays.

Frontmatter is the source of truth; the body sub-section is a projection. A doctor check (planned) verifies the two are in sync.

#### Future sub-sections — extensibility

Other source kinds may land alongside `## Requests` under the same `# Sources` container. Two shapes are allowed:

- **Auto-managed** — the kind's writer ships its own HTML-marker pair (`<!-- auto:spec-<kind>:start --> / :end -->`) and its own frontmatter source of truth, mirroring the `## Requests` shape one-for-one.
- **Operator-authored** — the kind carries no markers and no frontmatter; the operator edits the sub-section's prose directly. Specs's writers never rewrite an unmarked sub-section.

Both shapes coexist freely under one `# Sources` container — the protected tag on the H1 covers the section as a whole, the per-sub-section markers define which bytes belong to which writer.

### Attribution lifecycle

- **First populating attach** — the writer creates the `# Sources` container + `## Requests` sub-section with the first bullet.
- **Subsequent attaches** — the writer updates frontmatter and re-projects the `## Requests` bullet list. The container, the protected tag, and any other sub-sections are left untouched.
- **Re-running on the same (request → doc) pair** — no-op (wikilink dedupe in the frontmatter list).
- **Doc finalize / asset gate transitions** — `# Sources` persists. The section is part of the asset's permanent audit trail, parallel to `# History`.

### Attribution doctor checks

`lazy-spec.audit` enforces the contracts above:

- `spec_source_requests` wikilinks resolve to existing request files (forward-link integrity);
- `spec_source_docs` wikilinks resolve to existing files in the vault (forward-link integrity);
- when the `## Requests` sub-section exists, its bullet list matches the doc's `spec_source_requests` order and content (projection consistency);
- when the `## Docs` sub-section exists, its bullet list matches the doc's `spec_source_docs` order and content (projection consistency);
- the H1 `# Sources` section carries the `#protected/spec/sources` owner tag on its first content line (ownership integrity).

### Attribution writers

| Writer | Owns |
|---|---|
| `lazy-spec.request-apply` | frontmatter `spec_source_requests` on the touched docs + the asset's folder-note; the `## Requests` sub-section between its marker pair. |
| `lazy-spec.create-asset` | frontmatter `spec_source_docs` on every authored doc it scaffolds; the initial `## Docs` sub-section between its marker pair. |
| `lazy-spec.refresh-sources` (the `refresh-sources` verb) | re-projection of the `## Docs` and `## Requests` sub-sections from the current `spec_source_docs` / `spec_source_requests` frontmatter lists. |
| Future per-kind writers | their respective frontmatter key + the matching `## <Kind>` sub-section between their own marker pair. |
| Operator | manual edits to `spec_source_docs` frontmatter (extension / trimming the list); the `<display>` text in `## Docs` bullets (preserved across re-projections); unmarked sub-sections inside `# Sources` (manual entries the operator chooses to track outside any automated projection); prose appended below the `# Sources` container; everything outside the section. |

No other writer touches the `# Sources` container or its `#protected/spec/sources` tag.

## Part 2 — Source-code links

A product's code lives in the same repository as the spec catalog, so a spec doc links to code with a plain in-repo markdown link. The vault never contains source-code symlinks and never a forge URL into its own code.

**Format**: a code link is written from the repository root with a leading `/` and points at a FILE — `[flip_gate.py](/plugins/claude/lazycortex-specs/bin/flip_gate.py)`. The `lazy-spec.source-url` primitive builds it: given a repo-relative file path it returns `[<basename>](/<path>)`. Obsidian opens a root link to a code or markdown file, but reads a link to a folder as a new note and creates it; a folder is therefore named in text in backticks (`` `plugins/claude/lazycortex-specs/bin/` ``), never linked, and `lazy-spec.source-url` returns that backticked form for a folder path.

**Display-text conventions** (`[display](/<path>)` in prose) are the writing skill's own choice; the primitive's default display is the file's basename.

**Rules**:
- Always the root form with a leading `/` — never a path relative to the doc, never a forge URL
- Files only — a folder is named in backticks without a link
- Never include line-number fragments (`#L42`); file path + symbol name is enough (see global rule "No line numbers in generated registries or docs")
- The `<path>` is relative to the repository root, not relative to the product's `source.paths`
- A link always points at the file in the current tree; nothing pins it to a branch, and nothing rewrites it after a branch merges. A spec mirror in another repository (`spec.upstream`) carries the link as written, and there it does not resolve

**Where source links belong** — see [file-roles](./lazy-spec.file-roles-protocol.md). Source links are permitted in `tech` files (product-level `tech.md`), `code-plan` / `test-plan` files, and the `## Related code / logs` section of a `bug` file. They are FORBIDDEN in any `design` file, and — mirroring `design`'s own rule — FORBIDDEN in `architecture.md` too. Behavior/design docs describe WHAT, and the architecture doc describes the code's SHAPE (module boundaries, dependency direction) without pinning it to specific lines of already-written code; source references belong with the code-level `tech` / plan docs.

## Part 3 — Dependencies & prerequisites

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-specs/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-specs/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

A product MAY declare upstream dependencies in its `dependencies` array under `products[<key>]` in `lazy.settings.json` (resolved via the `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> resolve-product` primitive — see [config-protocol](./lazy-spec.config-protocol.md)):

```json
"dependencies": [
  { "product": "server-tester-chapter" },
  { "external": { "name": "<external-tool-name>", "spec_url": "https://…", "dev_url": "https://github.com/…" } }
]
```

- `product` — internal, by product compound-key (resolved via `resolve-product`).
- `external` — `name`, `spec_url` (user-facing doc / external spec), `dev_url` (source repository).

Each dep entry resolves to `{kind, spec_link, dev_link?, code_paths?, local_spec_path?}` via the shared primitive `lazy-spec.resolve-dependency`:

- `product` entries: `kind: internal-product`, `spec_link` = path-qualified wikilink to the dep's `<spec_path>/design`, `local_spec_path` = the dep's `spec_path`, `code_paths` = the dep's own `source.paths` as backticked paths (never links: a folder link makes Obsidian create a note; unset for a design-only product), `dev_link` = unset — the dep's code is in this repository and the `spec_link` carries the navigation.
- `external` entries: `kind: external`, `spec_link` = `spec_url` (plain URL), `dev_link` = `dev_url`, `local_spec_path` = unset.

### Informational only

Nothing automatically checks or enforces dependency capability — the `dependencies` array is informational metadata consumed by `lazy-spec.resolve-dependency` when other skills (`lazy-spec.product-config`, import classification) need to classify or link deps. No gate reads it.
