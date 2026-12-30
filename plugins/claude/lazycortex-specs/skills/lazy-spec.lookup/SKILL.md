---
name: lazy-spec.lookup
description: "Use when an agent doing research over the spec tree, or the operator asking where something lives in specs or what depends on it, needs a bounded slice around a product or asset — a question or token plus an optional anchor, returning matching paths with short excerpts, never whole documents."
research: true
---
# lazy-spec.lookup

Answers one question against the spec tree (`specs/` by default) without loading whole documents into the caller's context. Given a query token and an optional anchor (a product key, a vault-relative path, or a product-relative path of any depth), it walks the tree in three bounded directions — up toward the vault root, down through the assets its documents link to, across to siblings and backlinks — and returns matched paths with one-line excerpts. The executing agent NEVER dispatches `Agent`-tool subagents for this walk: every step is a direct `Read` / `Glob` / `Grep` in the caller's own context, so the skill works inside a one-shot dispatch (an expert job, a review specialist) that has no budget for sub-dispatch overhead.

## Execution discipline (MANDATORY — read before any action)

This skill has 3 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Phase 1 — Resolve anchor and query`
   - `Phase 2 — Walk the spec tree`
   - `Phase 3 — Assemble matches`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". No-ops count only if they emit an explicit outcome (`refused: <reason>`, `assembled: 0`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Phase 1 — Resolve anchor and query

Parse the invocation: a free-form question or token, plus an optional anchor — a product key (a registered key of the `products` section), a vault-relative path already inside the content-root (e.g. `specs/specs/spec-lookup`), or a bare `<slug>` or `<folder>/<slug>` token — the asset's path relative to the product root — understood relative to a product key given alongside it. Such a token leaves out the `released/` and `cancelled/` folders of finished bugs and changes: when nothing lies at `bugs/<slug>`, look at `bugs/released/<slug>` and `bugs/cancelled/<slug>`, the same in any group folder.

1. Resolve the anchor through the plugin CLI — `by-key` for a product key, `by-path` for a vault-relative path:

   ```
   Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" resolve-product by-key <product-key>)
   Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" resolve-product by-path <vault-relative-path>)
   ```

   Each prints one `{"key": ..., "record": ...}` JSON line and exits 0 whether or not anything resolved, so a `null` record is the refusal signal points 3–5 act on, never an exception to catch. `spec_path` comes off the returned record.

   Neither verb carries the content root. Read `spec.vault_root` — the content-root every vault-relative path resolves against — from the core CLI's `spec` section, defaulting to `specs` when the section declares no such key:

   ```
   Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get spec)
   ```

   **Resolve `<core-cli>` once, before that call.** It is the core plugin's `bin/lazycortex-core` file; `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" core-cli)` prints its absolute path — this plugin's own resolver tries the daemon's `$LAZYCORTEX_PLUGIN_DIRS`, then the dev-vault sibling `plugins/claude/lazycortex-core/`, then the install `~/.claude/plugins/installed_plugins.json` records; exit 1 with an `error:` line means core is not installed — abort and say so. Hold the absolute path and run the verb through the interpreter — never as a bare command: the file carries no exec bit and no plugin `bin/` is on `PATH`.
2. No anchor given → treat the query as vault-wide: every subsequent step greps `<vault_root>/**/*.md` instead of a scoped subtree. No `resolve-product` call is needed.
3. Anchor is a bare product key → `resolve-product by-key <key>`; take `spec_path` off the record. A `null` record means the key is not registered — refuse, naming the key and listing the registered ones (`"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get products`, its top-level keys minus the `_version` marker).
4. Anchor is already a `<vault_root>/...` path → `Glob` to confirm it resolves to a folder or a `.md` file, refusing with a clear "not found under the vault" message otherwise, then `resolve-product by-path <path>` to attribute it to its owning product and take that product's `spec_path` for the sibling and backlink walks. A `null` record means no registered product covers the path — the path anchor still stands, it just scopes those walks to the vault instead of a product root.
5. Anchor names a bare `<slug>` or `<folder>/<slug>` token → require a product key alongside it (point 3's resolution); refuse when neither is resolvable.

Outcome: `resolved: <product-anchor|path-anchor|vault-wide>` or `refused: <reason>`.

## Phase 2 — Walk the spec tree

Three independent directions, each bounded by the anchor Phase 1 resolved — never the whole tree in one sweep.

### Up — anchor toward the vault root

- Asset anchor (an asset folder under `<spec_path>` at any depth): `Read` the asset's status folder-note `<slug>.md`, keep its `# Summary` line.
- Product anchor (an asset anchor's owning product, or a bare product key): `Read` `<spec_path>/design.md` and `<spec_path>/tech.md`, keep only the paragraph(s) mentioning the query token — never the whole file.
- Still nothing found → `Grep` the query token across `<vault_root>/**/*.md`, excluding paths already covered above (the vault-wide fallback).

### Down — materialized asset links

- `Grep` the anchor's authored docs that exist — an asset's `design.md` / `bug.md`, and for a product anchor the product's own `<spec_path>/architecture.md` — for path-qualified wikilinks (`[[<path>|...]]`) pointing at another asset under the same product tree: a materialized `[!asset-proposal]` link (`lazy-spec.asset-creation-playbook.md`). `Read` each target's `# Summary`.

### Across — siblings and backlinks

- Sibling assets: `Glob` the anchor's own parent folder — the folder the anchor asset sits in, which is the product root itself when the asset sits loose there — for sibling `<slug>/` directories, the finished bugs and changes in its `released/` and `cancelled/` subfolders included; for an anchor that lies in one of these two, start from the folder that holds them. For a product-only anchor, `Glob` the product root and every folder under it at any depth instead, keeping the directories whose folder-note carries `spec_role: status`. `Grep` each sibling's authored docs and status note for the query token, keeping only the ones that actually match.
- Backlinks: `Grep` the query token — and, when the anchor is a path, the anchor's own vault-relative path as a literal wikilink target — across `<vault_root>/**/*.md`, excluding the anchor's own files. Keep one line of context per hit.
- `spec_targets`: when the anchor is an asset whose status folder-note carries `spec_targets` (a change asset), `Read` each named target's `# Summary`, a finished one from the `released/` or `cancelled/` folder it lies in.

Outcome: `walked: up=<n> down=<n> across=<n>`.

## Phase 3 — Assemble matches

1. Deduplicate by path — a file reached from two directions keeps only its first-found excerpt.
2. Trim every excerpt to the one line or `# Summary` sentence that justified the match — never the surrounding paragraph, never the whole file.
3. Group the output by direction (`Up` / `Down` / `Across`), one `<path> — <excerpt>` line per match.
4. No matches anywhere → say so plainly, naming the anchor and the query token, rather than returning an empty list silently.

Outcome: `assembled: <n> matches` or `assembled: 0`.

## Report

One line per task in the canonical list, with its outcome word.

## Failure modes

- **`/lazy-spec.lookup` refuses: anchor not found** — the given product key isn't in `lazy.settings.json[products]`, or the given path doesn't resolve under the vault root → correct the key/path, or register the product via `/lazy-spec.product-config`.
- **`/lazy-spec.lookup` refuses: a product-relative path without a product** — a product-relative anchor was given with no product key to resolve it against → pass the product key alongside it, or use the full vault-relative path instead.
