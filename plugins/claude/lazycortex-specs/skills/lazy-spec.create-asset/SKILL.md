---
name: lazy-spec.create-asset
description: "Use when the user asks to add a new feature, change, bug — or any operator-declared asset type such as characters / scenes / chapters — to a product that already has a spec. The built-in `lazy-spec.create-feature` / `lazy-spec.create-change` / `lazy-spec.create-bug` skills only pin the type and delegate here; invoke this one directly for every other type."
allowed-tools: Read, Glob, Grep, Bash, Edit, Write, Skill, AskUserQuestion, Agent
---
# Create Asset

Scaffold and author one asset under a registered product. Resolves the product record `products[<key>]`, validates the requested asset type against the shipped declarations plus the product's own `asset_types`, resolves the document the type starts from and the folder the asset lands in, scaffolds the asset folder with its status folder-note and seeded docs, applies per-file start stages, and authors the prose in the product's language. It draws no diagrams — the operator asks for one via `/lazy-diagram.draw`, and the writing experts carry their own figures discipline (`lazy-core.markdown-prose` § Figures). Invoke when a user wants to add a new feature / change / bug — or any operator-declared asset type — to a product that already has a spec.

Folder layout, filenames, status-file shape, and wikilink format are owned by `${CLAUDE_PLUGIN_ROOT}/references/` — this skill never inlines those patterns.

## Execution discipline (MANDATORY — read before any action)

This skill has 7 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. Use these canonical titles verbatim:
   - `Step 1 — Resolve the product`
   - `Step 2 — Validate the asset type`
   - `Step 3 — Ask clarifying questions`
   - `Step 4 — Resolve the start doc + icon`
   - `Step 5 — Scaffold the asset folder`
   - `Step 6 — Author the asset précis`
   - `Step 7 — Author the prose`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". A no-op counts only when it emits an explicit outcome (`skipped-empty-mode`, `unchanged`, `skipped-per-user-choice`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Input

Signature: `<product> <asset-type> <slug> [--path <dir>] [--empty]`.

1. **`<product>`** — the product compound-key (e.g. `dashboards`, `server-tester-chapter`).
2. **`<asset-type>`** — the asset type: one of the plugin's shipped declarations (`feature` / `change` / `bug` / `content` / `research` / `release` — the last is created by the product coordinator's `Start release`, never through this skill), or a key the product declares under `asset_types` (e.g. `characters`, `scenes`).
3. **`<slug>`** — the asset slug, lowercase-with-hyphens. The skill does NOT infer it — the caller passes it.
4. **`--path <dir>`** (optional) — the folder under `spec_path` the asset lands in, relative to the product root; `.` is the product root. When present, Step 2 takes it as the settled placement and asks nothing.
5. **`--empty`** (optional) — scaffold-only mode. Produces the folder-note plus empty-stage authored docs, with no clarifying questions and no prose. The spawn of a request's routing decision never calls it: the `enact-decision` verb scaffolds the folder and its note itself and only attributes the request on the note (`lazy-spec.attach-drop-playbook.md` § The other targets of a decision). An expert's `[!asset-proposal]` is materialized through the `materialize-proposal` verb, never through this skill (`lazy-spec.asset-creation-playbook.md`).

## --empty mode (skip-pattern)

When invoked with `--empty`:

- Step 2 validates the type as usual but asks nothing — its location question is skipped; when the caller named no `--path` the folder falls back to the type's `default_path` (outcome suffix `path-default`), and when the caller named one, that `--path` is the settled placement (outcome suffix `path-given`) exactly as in normal mode.
- Skip Step 3 (no clarifying questions) — emit outcome `skipped-empty-mode`.
- Step 4 still resolves the start doc + icon (the scaffold needs both), and never widens the document set beyond the type's `start_doc`.
- Step 5 (scaffold) runs as usual; `scaffold-asset` seeds the doc's stage itself, as in normal mode — see Step 5. The scaffold seeds ONLY the type's start doc; every further document is opt-in and is never created here (see Step 4).
- Skip Step 6 (no précis) — emit outcome `skipped-empty-mode`.
- Skip Step 7 (no prose) — emit outcome `skipped-empty-mode`.

A caller that owns the prose itself scaffolds with `--empty` and authors afterwards — `lazy-spec.create-from-code`'s feature mode does exactly that, so the clarifying questions of Step 3 and the opt-in-document question of Step 4 are never asked for an asset derived from code, whose answers are in the code already.

`--empty` mode is silent on stdout (no `AskUserQuestion`). The audit trail for empty-mode scaffolds lives in the originating request file's body until the asset's docs are filled and reviewed; no separate changelog entry is needed.

## Step 1 — Resolve the product

Resolve the product's **effective** record through the plugin CLI:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" resolve-product effective <product>)
```

The verb prints one JSON line and exits 0 whether or not the key resolves:

```json
{"key": "<product>", "record": {"spec_path": "...", "language": "...", "asset_types": {}, "source": {}}}
```

- `record` is `null`, or the call fails outright → the product is not registered. Refuse with a message naming `<product>` and suggesting `/lazy-spec.product-config` to register it. Do NOT proceed.
- Otherwise `record` IS the effective record. Capture `spec_path` (required, vault-relative), `language` (default `en` when absent), and `asset_types` (default `{}` when absent — its declarations merge key-by-key over the plugin's shipped ones at `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.asset-types.json`); `source` rides along when the product declares one. Each declared type has the shape `{icon, color?, playbook, alias_of?, default_path?, start_doc}`.

Ask for `effective`, never `by-key`: products nest, a nested product declares only what it overrides, and the raw record would make it look unconfigured for every key its parent declares. What the inheritance merge does — `asset_types` key-by-key then field-by-field outermost first, `language` and every other scalar from the nearest declaration, `source` / `dependencies` / `icon` / `color` never inherited — is `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.config-protocol.md` § Effective record's contract, and this skill never re-derives it. Every later step reads the record this verb returned.

All narrative prose this skill authors (doc bodies) is rendered in the product's `language`. Frontmatter keys/values, fixed section headers (`## Overview`, `## Way to reproduce`, …), wikilinks, and code/URLs stay English. The effective language for any authored doc is the resolved product's `language` field; no separate per-doc resolution step is required.

## Step 2 — Validate the asset type

- **Shipped** — the type appears in `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.asset-types.json`. Always accepted.
- **Anything else** — MUST appear as a key in the resolved product's `asset_types`. If it does not, refuse with a message naming `<asset-type>` and the product, and suggest `/lazy-spec.add-asset-type` to declare it on the product. Do NOT proceed.

Then settle **where the asset lands**. A caller-supplied `--path` is the settled placement: record `path-given` and skip the question. Otherwise, the type's `default_path` is the default and needs no question when the caller named no folder — for the shipped `feature`, `content` and `research` that is the product root itself (`"."`), only `bug` and `change` default to a folder of their own; the operator may put the asset at ANY path under the product's `spec_path`, including a folder inside another asset — a nested asset is an ordinary asset, and its boundary is its own folder-note carrying `spec_role: status`, never its depth. Location is a placement decision, not a fact of the type: type resolution reads `spec_asset_type` off the note and never the path, so nothing downstream breaks when an asset sits somewhere unusual. Ask only when the caller passed no explicit folder AND the request itself suggests the asset belongs next to something else; otherwise take `default_path` silently. Under `--empty` never ask — take the caller's `--path` when given, else `default_path`.

```
Context (print before asking):
- Where: /lazy-spec.create-asset · Step 2 — Validate the asset type; target <spec_path>/<folder>/<slug>/ (or <spec_path>/<slug>/ when the type defaults to the product root)
- Found: type `<asset-type>` declares default_path <default_path>; the request mentions <the asset or folder it seems to belong beside>
- Why asking: placement is a decision, not a fact of the type — the caller named no folder and the request points elsewhere
- Answers: `<default_path>` — scaffold under the type's default folder (`path-default`) (`the product root` when the declaration says `"."`); `other (type a path)` — any folder under spec_path, including inside another asset (`path-chosen`, passed as `--path` in Step 5). Fixed at scaffold, never re-asked
AskUserQuestion: header "Asset folder", question "Where under <product>'s spec_path should `<slug>` (`<asset-type>`) land?", options: the default_path folder first, then `other (type a path)`, each with a description.
```

Record the validated type and the resolved folder for use by later steps. Outcome word: `shipped` or `product-declared`, with suffix `path-default`, `path-chosen` or `path-given`.

## Step 3 — Ask clarifying questions

Skip entirely under `--empty` (outcome `skipped-empty-mode`).

Otherwise ask 2–5 targeted questions via `AskUserQuestion` — ONE question at a time. Every question prints its context first: where (`/lazy-spec.create-asset · Step 3 — Ask clarifying questions`, target `<spec_path>/<folder>/<slug>/<start-doc>`), found (what the invocation and any dispatch prompt already state about the asset, quoted, and the prose section the answer will fill), why asking (that section cannot be authored from what is on record), answers (each option's consequence for the doc's prose — the answer is written into Step 7's prose and, for a `change`'s targets, into `spec_targets`; never re-asked). Per-option copy keeps the concrete example and tradeoff from the wizard-question standard in `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.config-protocol.md` → Wizard-question explanation standard; `question` names the asset and the topic, `header` is the topic. Never ask yes/no questions; offer concrete options with tradeoffs.

Scale the topics to the asset type:

- **`feature`** — scope (in/out), users (who triggers it, how), edge-case behavior the user likely hasn't considered.
- **`change`** — what it was → what it becomes, migration / compatibility from current behavior; also ask, as a separate targeted question, which existing asset(s) this change modifies — offer the product's existing `feature` (and other-type) assets as options, multi-select, explicitly optional (a cross-cutting or infrastructure-only change may name none). The answer becomes `spec_targets` (Step 5 `--target`) — the design cascade in `lazy-spec.change-cascade-protocol.md` folds this change's approved design into each named target's own `design.md` / `test-plan.md` once the change's own design is approved.
- **`bug`** — repro steps, observed-vs-expected, environment (platform / version / data state).
- **any other declared type** — whatever the type's start doc should capture; ground the questions in the prose sections that document will hold, per the type's own playbook.

## Step 4 — Resolve the start doc + icon

**Start doc** — the document set comes from the type's declaration, never from a table in this skill. The declaration's `start_doc` is a `"<file>:<doc_type>"` token (e.g. `design.md:design`, `bug.md:bug`); that ONE document is what the scaffold seeds, except on a type carrying `vision: mandatory` (below). There is no default layout to fall back on: a type declaring no `start_doc` is a broken declaration, and this skill refuses rather than guessing a filename.

**Widening the set is the playbook's call, not this skill's.** `Read` the reference named by the declaration's `playbook` (resolving one `alias_of` hop when the type declares none of its own). A declaration carrying neither `playbook` nor `alias_of` is refused: the coordinator would have no law to work the asset under, so creating it would strand it. Refuse with a message naming the type and pointing at `/lazy-spec.add-asset-type` to complete the declaration. Two widening channels:

- **A mandatory vision replaces the start doc.** When the type record carries `vision: mandatory` (no shipped type does — the shipped `feature`, `change` and `content` declare `vision: opt-in` in `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.asset-types.json`; only an operator-declared type can carry `mandatory`), `vision.md:vision` is seeded INSTEAD of the start doc. The type playbook holds the start doc until the vision is `approved` — the coordinator seeds it later through its own launch row — so seeding both here would put the start doc ahead of the vision it must follow. Any other document the playbook's definition-documents chapter declares unconditionally mandatory joins the doc set as long as the playbook does not gate it on the vision the same way. Under `--empty` this bullet does not apply: the doc set stays the bare start doc, the pre-vision state the playbook leaves to the operator.
- **Opt-in documents are offered, not assumed.** In normal mode (not `--empty`), one `AskUserQuestion` (multiSelect) offers the opt-in documents the playbook allows on this type — `vision.md` (where the contract is `opt-in`, e.g. a feature or a change), `use-cases.md`, `ui-design.md`:

  ```
  Context (print before asking):
  - Where: /lazy-spec.create-asset · Step 4 — Resolve the start doc + icon; target <spec_path>/<folder>/<slug>/
  - Found: seeded doc <start doc <file>:<doc_type>, or vision.md:vision in its place when the type carries `vision: mandatory`>; playbook <playbook-ref> allows opt-in <vision.md | use-cases.md | ui-design.md, …>
  - Why asking: opt-in documents are the operator's call — the playbook allows them, nothing requires them
  - Answers: each selected doc joins the scaffold now with its `spec_doc_type` from the playbook; an unselected one stays opt-in for a later launch checkbox, its absence never a defect. Not re-asked
  AskUserQuestion (multiSelect): header "Opt-in docs", question "Which optional documents should `<slug>` (`<asset-type>`) on <product> be scaffolded with?", one option per allowed doc with a one-line description of what it is for.
  ```

  Selected ones join the doc set with their `spec_doc_type` values from the playbook; declined ones stay opt-in for later launch checkboxes, their absence never a defect.

Every document not named by `start_doc`, the mandatory channel, or the operator's selection stays out — plan and report documents are authored later, by the expert the coordinator dispatches, once there is work to plan or journal — an asset's own `test-plan.md` behind its `Write test-plan` row, the build's plans and journals in the product's release.

There is NO per-asset `tech.md` (removed — only the product carries `tech.md` at its root) and NO `layout` doc/role (removed).

**Icon** — resolve the iconize icon to inject into the status folder-note frontmatter (Step 5) from the same declaration: `asset_types[<asset-type>].icon`, with `color` captured for `iconize_color` when the declaration carries one. An alias borrows only its base's playbook — its icon, colour, folder and start doc stay its own — so never read paint through `alias_of`. A type whose merged declaration names no icon is a broken declaration: refuse, do not invent one.

The status template ships WITHOUT `iconize_icon` / `iconize_color` lines (a dev-vault hook strips placeholder icon values), so this skill INJECTS them.

## Step 5 — Scaffold the asset folder

Invoke the deterministic scaffold primitive via `Bash`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" scaffold-asset <product> <asset-type> <slug> --doc <name>:<spec_doc_type> [--doc ...] [--path <dir>] [--target <folder>/<slug> ...])
```

Pass one `--doc` per document Step 4 resolved — the type's `start_doc` (or the mandatory vision standing in for it) first, then anything the type playbook added. **At least one `--doc` is mandatory**: the primitive has no default layout and a call carrying none is a logical refusal, not an empty scaffold. Pass `--path <dir>` when Step 2 settled on a folder other than the type's `default_path` — the caller's own `--path`, or the operator's answer; omit it to take the default. For a `change` whose Step 3 clarification named the existing assets it modifies, pass one `--target <folder>/<slug>` per named asset — tokens relative to the product's `spec_path`, in the order the operator picked them; the primitive writes them as the folder-note's `spec_targets`, the key `lazy-spec.change-cascade-protocol.md`'s design cascade reads once the change's own `spec_design_done` flips true. No targets named → no `--target`, and the key stays absent (a normal state for a cross-cutting or infrastructure-only change, not a gap).

The primitive (`${CLAUDE_PLUGIN_ROOT}/bin/scaffold_asset.py`) owns the mechanical scaffold work — template resolution (the six-layer chain of `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.layout-protocol.md` plus one override layer per ancestor product: the type's own per-product override → the same override for each ancestor product of that one, innermost ancestor first → the consumer context baseline → the plugin context baseline → the consumer linear base → the plugin linear base → the type-agnostic base; an alias type's own chain outranks its base type's in full), token substitution (`{{product}}`, `{{slug}}`, `{{product_tag}}`, `iconize_icon`, `iconize_color`), file writes (folder-note + the named documents), per-file stage seeding (no history line — scaffolding is not a journaled event), and lazy group-folder seeding — the first asset landing in a group folder seeds its operator-zone group folder-note (icon from the type whose `default_path` names that folder; an ad-hoc folder no declaration names gets a note without iconize keys). It refuses if the target folder already exists; the operator must pick a unique slug.

On success the primitive prints a JSON object to stdout:

```json
{
  "outcome": "success",
  "folder": "specs/<spec_path>/<asset-folder>/<slug>",
  "folder_note": "specs/<spec_path>/<asset-folder>/<slug>/<slug>.md",
  "docs": [{"file": "...design.md", "stage": "draft"}],
  "group_note": "specs/<spec_path>/<asset-folder>/<asset-folder>.md",
  "containers": ["specs/<spec_path>/<asset-folder>/<asset-folder>.md"]
}
```

The `folder`, `folder_note`, `group_note` and `containers` fields are **repo-root-relative** (they include the vault-root prefix, e.g. `specs/`). `group_note` is an empty string when nothing was seeded (the group note already existed, the asset nested inside another asset, or it landed at the product root); when non-empty, the caller MUST fold the path into its commit pathspec — a seeded note left untracked halts the runtime daemon's clean-tree check. `containers` lists every container note above the new asset that the scaffold wrote or recounted (the seeded group note included), so the new asset is counted there at once; the caller MUST fold each into its commit pathspec too — a recounted note left dirty halts the same check. Consumers that need to open a file use `<repo-root>/<folder>`; a wikilink to the asset takes the content-root-relative short form (vault-root prefix omitted) while that form is unique, else the vault form — `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.file-roles-protocol.md` § Wikilinks.

On `outcome: error` (logical failure — folder exists, unknown product, missing template, etc.) propagate the JSON to the caller and abort; do NOT improvise the scaffold inline. Emit outcome word: `scaffolded:<N>` where N is the doc count, or `refused:<error.category>`.

After this step, the folder exists with template-substituted content, `spec_source_docs` defaults populated, `# Sources / ## Docs` projection rendered, and each seeded doc's stage matching its own doc type's default. The folder-note's `# History` section stays empty — scaffolding and seeding are not journaled events.

## Step 6 — Author the asset précis

Skip entirely under `--empty` (outcome `skipped-empty-mode`).

Otherwise author the asset's `# Summary` précis: 1–2 phrases capturing the feature / change / bug essence drawn from the clarification answers (Step 3) and the doc just scaffolded. Write the précis as the section's content in the asset's `<slug>.md` folder-note (the `folder_note` path from the scaffold's JSON output): one plain line directly below the section's engine-owned explainer line, under the `#protected/spec/summary` tag. An asset note carries no `<!-- spec:precis:* -->` markers — those belong to group and product notes (`summary_render.py`); write the line itself, replacing a previous précis line when one is already there, and touch nothing else in the section.

Commit the folder-note together with everything the scaffold seeded, through the verb:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" commit-note <folder_note> --subject "docs(<slug>): author précis" [--path <container> ...] --path <doc> [--path <doc> ...])
```

Pass one `--path` per entry of the scaffold's `containers` (it already names a seeded `group_note`), and one `--path` per `docs[].file` it reported, so the asset enters history whole — a seeded file left out stays untracked and halts the runtime daemon's clean-tree check. The verb commits by explicit pathspec and leaves the operator's index untouched.

Outcome: `precis-authored` or `skipped-empty-mode`.

## Step 7 — Author the prose

Skip entirely under `--empty` (outcome `skipped-empty-mode`).

Otherwise author the authored-doc bodies in the product's language (Step 1), drawing on the Step 3 clarification:

One prose pass per document the scaffold actually seeded, driven by that document's own `spec_doc_type` — never by the asset type. Replace each section's placeholder prose in place, never add or drop sections; the section list belongs to the template the scaffold resolved, and the frontmatter and header stay exactly as the scaffold wrote them.

- **`vision`** — fill `vision.md`'s sections from the clarification, following each section's own template comment.
- **`design`** — rewrite `design.md`'s sections with real content from the clarification. `design.md` describes WHAT, never HOW: no source URLs, repo file paths, or class/function names. It describes the **intended** behavior, not the current code's: existing gaps, half-built paths, or "not yet supported" branches are never written in as limitations, and only an explicit operator decision from the Step 3 clarification — never the state of the code — narrows scope. "It does not do that yet" is a question for the operator, not a fact for the spec.
- **`bug`** — fill `bug.md`'s sections (`## Overview`, `## Way to reproduce`, `## Observed behavior`, `## Expected behavior`, `## Environment`, `## Related code / logs`) from the repro / observed-vs-expected / environment answers.
- **any other seeded doc type** — author it per the sections its own template carries, grounded in the Step 3 clarification and in what the type playbook says that document is for.

In every living doc — an authored doc whose `spec_role` is one `decide promote` accepts (`vision`, `design`, `bug`) — record a real decision fork the clarification settled (per the weight test in `${CLAUDE_PLUGIN_ROOT}/rules/lazy-spec.decisions.md`) as a `[!decision] <thesis> #spec/decision` callout whose body is the justification in plain prose per `lazy-core.markdown-expert-signals` § Decision statement shape — on the document's approve these transfer automatically into the sibling `decisions.md`. A seeded `use-cases.md`, `ui-design.md` or `test-plan.md` carries no `[!decision]` block, because nothing transfers it and `lazy-spec.audit` warns on it; a fork those documents settle goes into the asset's design. Never force a fork that is not there.

Every term of the repository's terms dictionary in an authored doc's prose is written as a link to its term file, and a term the doc introduces is defined by one sentence at its first use. The link mechanics are § Terms of `lazycortex-core`'s `references/lazy-core.markdown-prose.md`, read before the first prose pass.

This skill never authors plan or report documents — they are not part of the scaffold (Step 4/5) and stay out of scope here too.

## Report

One line per task in the canonical list, with its outcome word. A missing line is a bug.

## Failure modes

- **`/lazy-spec.create-asset` ends `refused:logical` naming an unknown product** — `<product>` has no record in `lazy.settings.json[products]` → register it via `/lazy-spec.product-config`, then re-invoke.
- **`/lazy-spec.create-asset` refuses naming an unknown asset type** — `<asset-type>` is neither shipped nor declared in the product's `asset_types` → declare it via `/lazy-spec.add-asset-type`, then re-invoke.
- **`/lazy-spec.create-asset` refuses saying the type has no playbook** — the declaration carries neither `playbook` nor `alias_of`, so the coordinator would have no law to work the asset under → complete the declaration via `/lazy-spec.add-asset-type`, then re-invoke.
- **`/lazy-spec.create-asset` refuses saying the type declares no start document** — the declaration has no `start_doc` token, and there is no default layout to fall back on → add `start_doc` via `/lazy-spec.add-asset-type`, then re-invoke.
- **`/lazy-spec.create-asset` ends `refused:logical` with `target folder already exists`** — an asset with that slug is already there → pick another slug, or work the existing asset.
- **`/lazy-spec.create-asset` ends `refused:logical` with `is taken by a finished asset`** — a released or cancelled bug or change has that slug → pick another slug, or reopen the finished one.
- **`/lazy-spec.create-asset` ends `refused:logical` with `is reserved for the folder of finished assets`** — the slug is `released` or `cancelled` → pick another slug.
- **`/lazy-spec.create-asset` ends `refused:logical` with `invalid --target token`** — a `--target` value is empty, has an empty segment, or steps through `.` / `..` → pass the target as `<folder>/<slug>` from the product root, then re-invoke.
