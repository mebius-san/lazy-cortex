---
name: lazy-wiki.configure
description: "Use when the user wants to add, change or remove a wiki scope — paths, axes, exclusions, topics index — or to set up domain specs (`domains`), a foreign-repo mirror (`mirror`), a terms dictionary (`terms`), the structure map (`structure`), or the vault-wide wiki keys (`vault`). Defines coverage only; bootstrapping the plugin is `/lazy-wiki.install`."
allowed-tools: Read, Edit, Write, AskUserQuestion, Skill, Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(mkdir -p *), Bash(date *), Bash(git rev-parse*), Bash(git ls-files *), Bash(git add -N *), Bash(git commit *), Bash(mv *), Bash(test *), Bash(ls *), Bash(find *), Bash(rm *), Agent
---
# lazy-wiki.configure

Interactive wizard. Creates or edits a scope entry in `lazy.settings.json[wiki.scopes]` for the current repo, or removes one from it — or, invoked as `/lazy-wiki.configure domains`, the `wiki.domains` section that drives domain-spec generation (see **Domains branch** below) — or, invoked as `/lazy-wiki.configure mirror`, an existing scope's nested `mirror` block that mirrors a foreign repo's markdown into the vault (see **Mirror branch** below) — or, invoked as `/lazy-wiki.configure terms`, a scope of the `terms` section that drives the terms dictionary (see **Terms branch** below) — or, invoked as `/lazy-wiki.configure structure`, the `structure` section that drives the project-structure map (see **Structure branch** below) — or, invoked as `/lazy-wiki.configure vault`, the repository-wide keys of the `wiki` section itself: the axis vocabulary `wiki.tag_axes` every scope narrows from, and the exclusion list `wiki.exclude` every scope inherits (see **Vault branch** below). Each field is collected one question at a time via `AskUserQuestion`. This wizard only collects **genuine project config that cannot be derived** — scope globs, exclude globs, and classification axes. Every path a file lands at is derived and merely announced: the topics index from the scope's own first glob, and the review-skip filter, terms dictionary, domain dictionary, and domain output directory from shipped defaults. Where a generated file sits is a preference an operator changes in edit mode on the day it matters, and asking it at setup, before there is anything in the tree to place it against, buys an answer nobody is equipped to give yet. There is no install-scope question (the wizard always edits the current repo's `lazy.settings.json`) and no environment probe.

**Read-first.** Re-running for an existing scope `id` (or for an existing `wiki.domains` section) enters edit mode: each persisted value is read first, through the `settings-get` calls of the phases below, and shown as the current value; pressing Enter keeps it untouched. A field is re-asked only to let the operator change it — never to re-collect a value already on record.

Prerequisite: `/lazy-wiki.install` has run (the `wiki` settings section exists).

## Execution discipline (MANDATORY — read before any action)

This skill has six mutually exclusive branches; exactly one runs per invocation. The **scope branch** (default) has 10 ordered steps plus Report; the **domains branch** (argument `domains`, or the operator asks to configure domain specs) has 5 ordered steps plus Report; the **mirror branch** (argument `mirror`, or the operator asks to mirror a foreign repo into the wiki) has 5 ordered steps plus Report; the **terms branch** (argument `terms`, or the operator asks to set up a terms dictionary) has 8 ordered steps plus Report; the **structure branch** (argument `structure`, or the operator asks to configure the structure map) has 6 ordered steps plus Report; the **vault branch** (argument `vault`, or the operator asks to edit the axis vocabulary, the repository-wide exclusions, or the wiki's own language) has 5 ordered steps plus Report. The executing agent MUST NOT skip, merge, reorder, or silently omit any step of the chosen branch. To make dropped steps structurally impossible:

1. **Before calling any other tool**, decide the branch from the invocation, then write out the step ledger — one line per step of that branch, each marked `pending` — no merging, no abbreviation, no renaming, and no entries from another branch. The scope branch's canonical list (use these titles verbatim; each other branch's list is in its own section below):
   - `Phase 1 — Verify install + load settings`
   - `Phase 2 — Collect scope id`
   - `Phase 3 — Collect paths globs`
   - `Phase 4 — Collect exclude_paths`
   - `Phase 5 — Collect tag_axes`
   - `Phase 6 — Collect topics_index`
   - `Phase 7 — Collect filter`
   - `Phase 8 — Write back`
   - `Phase 9 — Refresh navigation-rule Coverage`
   - `Phase 10 — Align wiki routines`
   - `Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** Outcomes: `verified` / `collected` / `derived` / `skipped-per-user-choice` / `written` / `removed` / `refreshed` / `unchanged` / `absent` / `aligned` / `report-emitted`.
3. **Do not reach the Report step until every prior task is `completed`.**
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.
5. **Orient before the branch's first `AskUserQuestion`.** Print two to four lines naming what the section governs, which artifact it produces and where that artifact lives, and what the values being collected mean — the vocabulary of the questions ahead (`depth_profiles` classes and their three depths, `source_exclude` versus `exclude_paths`, `tag_axes`, a `mirror` block). An operator who has not read this SKILL.md cannot answer a question phrased in its internal vocabulary, and a guessed answer is written to settings as a decision. Say it once per invocation, before the first question; do not repeat it per question.

## Phase 1 — Verify install + load settings

Resolve `<settings-root>`, the directory whose settings the wizard edits, via `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/wiki_locator.py" settings-root)` — the nearest directory holding `.claude/lazy.settings.json` from the working directory upward within its checkout, the checkout's root when none is nearer. Resolve `<core-cli>` (next paragraph), then run `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get wiki --cwd <settings-root>)`. A file that is absent, or a section that carries only `_version`, means the wiki is not installed — abort: *"Run `/lazy-wiki.install` first."* Hold the printed `wiki` section in memory; any other section the branch needs is read the same way with `settings-get <section> --cwd <settings-root>`.

**Resolve `<core-cli>` once, here.** It is the core plugin's `bin/lazycortex-core` file; `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" core-cli)` prints its absolute path, and an exit 1 with an `error:` line means core is not installed — abort and say so. Every settings write in every branch below goes through it as `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set <section> --key '<a/b>' --value '<json>' --cwd <settings-root>)` (`--delete` in place of `--value` removes the key): the verb rewrites one key and leaves every other key of the file as it was, and refuses an unreadable file instead of overwriting it.

Outcome: `verified`.

## Phase 2 — Collect scope id

Context (print before asking):
- Where: /lazy-wiki.configure · Phase 2 — Collect scope id; target `lazy.settings.json[wiki.scopes]`
- Found: scope ids on record `<ids joined, or none>`
- Why asking: the id names a new scope or picks an existing one to edit — nothing on record derives into a name
- Answers: an existing id — edit mode, persisted values shown, Enter keeps each; a new id — the scope is created in Phase 8 under `wiki.scopes[<id>]`; the id is the key and is never re-asked
AskUserQuestion: header "Scope id", question "Id of the wiki scope to create or edit in `lazy.settings.json[wiki.scopes]` — lowercase letters, digits, hyphens, underscores, e.g. `docs` or `codebase` (existing: `<ids>`)?", options one per existing id (description: its `paths`) plus free text for a new one.

Validate: must match `^[a-z][a-z0-9_-]*$`. Re-ask until valid.

If an entry already exists at `wiki.scopes[<id>]`, ask whether to edit or remove it:

Context (print before asking):
- Where: /lazy-wiki.configure · Phase 2 — Collect scope id; target `lazy.settings.json[wiki.scopes][<id>]`
- Found: scope `<id>` on record with `paths` `<globs>`; scopes on record in all `<count>`
- Why asking: an existing id is either edited or removed, and only the operator knows which
- Answers: `edit` — persisted values shown per field, Enter keeps each; `remove` — the entry is deleted and the scope's queued curator jobs are cancelled in Phase 8, the navigation rule drops it in Phase 9, and the daily `lazy-wiki.doctor-apply` routine then clears the summaries, connectors, See-also sections and the topics index the scope left in its documents; removing the last scope turns the wiki off and Phase 10 removes the wiki routines and the `wiki.curator` expert; not persisted, asked on every run
AskUserQuestion: header "Scope mode", question "Edit wiki scope `<id>` or remove it from `lazy.settings.json[wiki.scopes]`?", options `edit` / `remove` with the descriptions above.

On `edit`, inform the user: *"Entering edit mode for scope `<id>`. Existing values will be shown; press Enter to keep them."* Hold edit-mode flag. On `remove`, hold remove-mode flag and mark Phases 3–7 `skipped-per-user-choice`.

Hold the number of scopes on record before this run as `<before-count>`.

Outcome: `collected` (suffixed `+remove` in remove mode).

## Phase 3 — Collect paths globs

Context (print before asking):
- Where: Phase 3 — Collect paths globs; target scope `<id>`
- Found: new mode — no `paths` on record; edit mode — current `paths`: `<current paths joined>`
- Why asking: which files the wiki covers is project config nothing can derive
- Answers: comma-separated globs — written to `wiki.scopes[<id>].paths` in Phase 8 and rendered into the navigation rule's Coverage in Phase 9; Enter (edit mode) — current list kept; re-asked only on the next edit run
AskUserQuestion: header "Scope paths", question — new mode: "Path glob(s) that define wiki scope `<id>` — comma-separated (e.g. `docs/**/*.md, src/**/*.py`)?"; edit mode: "Path glob(s) for scope `<id>` (current: `<current paths joined>`; comma-separated, Enter to keep)?"; free text.

Split on commas, trim whitespace, discard empty entries. Must have at least one entry; re-ask if empty. Hold as an array.

Outcome: `collected`.

## Phase 4 — Collect exclude_paths

**A spec catalog's excludes are not asked.** When the settings loaded in Phase 1 carry a `spec` section and one of this scope's `paths` globs starts with `<spec.vault_root>/` (default `specs`), skip the question: print one line — *"scope `<id>` covers the spec catalog; its excludes (plan and report working papers) are seeded by `/lazy-spec.install`, nothing to collect here"* — hold the current `exclude_paths` unchanged (new mode: no key) and state outcome `derived`.

Otherwise ask. The `Found` line lists only what is on record; never propose candidate globs derived from reading the tree — an operator who accepts an invented exclusion silently drops nodes from the wiki.

Context (print before asking):
- Where: Phase 4 — Collect exclude_paths; target scope `<id>`
- Found: new mode — no `exclude_paths` on record; edit mode — current: `<current exclude_paths joined or "none">`; repository-wide `wiki.exclude` already carries `<wiki.exclude joined>`
- Why asking: what this scope omits beyond the vault-wide list is project config
- Answers: comma-separated globs — written as `wiki.scopes[<id>].exclude_paths` in Phase 8, rendered into Coverage in Phase 9; blank — no key (new mode) or the key cleared (edit mode); Enter (edit mode) — kept; re-asked only on the next edit run
AskUserQuestion: header "Scope excludes", question — new mode: "Exclude glob(s) to omit from wiki scope `<id>` beyond `wiki.exclude` — comma-separated, or blank for none (e.g. `**/.obsidian/**, **/node_modules/**`)?"; edit mode: "Exclude glob(s) for scope `<id>` (current: `<current exclude_paths joined or "none">`; comma-separated, blank to clear, Enter to keep)?"; free text.

Split on commas, trim, discard empty entries. Empty input means no `exclude_paths` key (or clear existing). Hold as an array (may be empty).

**The scope list is additive on top of `wiki.exclude`.** The section-level `wiki.exclude` list is unioned into every scope's exclusions, so what is collected here is only what this scope excludes *beyond* the repository-wide set — never a repetition of it. Two entries in particular are already covered and must not be re-collected here: `docs/structure.md` (the fixed-path project-structure map, seeded into `wiki.exclude` by `/lazy-wiki.install`), and the generated domain-spec tree, which is derived from `wiki.domains.output` and excluded structurally without being declared anywhere. Edit the repository-wide list itself with `/lazy-wiki.configure vault`.

Outcome: `collected` / `derived`.

## Phase 5 — Collect tag_axes

The axis vocabulary belongs to the repository, not to the scope: `wiki.tag_axes` declares the closed set for the whole vault, and a scope's own `tag_axes` list only **narrows** it to the axes this scope actually uses. A scope can never widen the vocabulary — an axis the repository does not declare is not offered here and cannot be added here.

Read `wiki.tag_axes` from the settings loaded in Phase 1 and offer exactly those axes. An empty vocabulary means there is nothing to narrow — say so, skip the question, hold an empty array, and point at `/lazy-wiki.configure vault`, which is where the vocabulary is authored.

Context (print before asking):
- Where: Phase 5 — Collect tag_axes; target scope `<id>`
- Found: vault vocabulary `wiki.tag_axes`: `<repository tag_axes joined>`; edit mode — current narrowing: `<current tag_axes joined or "all">`
- Why asking: which axes this scope classifies on is the operator's; a scope can only narrow the vault's set
- Answers: a subset — written to `wiki.scopes[<id>].tag_axes`, the curator receives only those; blank — empty array, the scope uses every vault axis; Enter (edit mode) — kept; re-asked only on the next edit run
AskUserQuestion: header "Scope tag axes", question — new mode: "Which of the vault's tag axes does wiki scope `<id>` use — `<repository tag_axes joined>` — comma-separated, or blank for all of them?"; edit mode: "Tag axes for scope `<id>` (vault vocabulary: `<repository tag_axes joined>`; current narrowing: `<current tag_axes joined or "all">`; comma-separated, blank for all, Enter to keep)?"; options one per vault axis (multi-select; description: the `wiki/<axis>/…` tags it governs).

Split on commas, trim, discard empty entries. Lowercase-normalise each axis slug. Drop — and name — any entry outside the vault vocabulary rather than writing it: it would be silently ignored on every dispatch. Blank input means the scope uses the full vocabulary; hold it as an empty array.

Outcome: `collected`.

## Phase 6 — Collect topics_index

**New mode does not ask**: derive the path from the scope's own first `paths` glob — its leading literal directory segments, plus `topics.md`. A scope covering `specs/**/*.md` derives `specs/topics.md`; one covering `docs/**/*.md` derives `docs/topics.md`; a glob with no literal directory prefix at all (`**/*.md`) derives `topics.md` at the repo root. The index belongs beside the material it indexes, which is the only place derivable without an answer. Print one line naming the derived path, outcome `derived`. Moving it is an edit-mode change or a hand edit of `lazy.settings.json`; the file is created on the first full scan either way, so nothing is written now.

Edit mode asks:

Context (print before asking):
- Where: Phase 6 — Collect topics_index; target scope `<id>`
- Found: current: `<current topics_index>` (file `<present|absent>`)
- Why asking: the path is on record and only the operator can decide to move the index
- Answers: a repo-relative path — written to `wiki.scopes[<id>].topics_index`, the existing index file moved there in Phase 8 so its relink anchor survives; Enter — the current value kept; re-asked only on the next edit run
AskUserQuestion (edit mode only): header "Topics index path", question "Topics index path for scope `<id>` (current: `<current topics_index>`; Enter to keep)?"; free text.

Trim whitespace. Must be non-empty; re-ask if blank. The file need not exist yet — it is created on first full scan.

Outcome: `derived` (new mode) / `collected` (edit mode).

## Phase 7 — Collect filter

The per-scope `filter` excludes a node from the wiki on the fly (the node is not curated, not indexed, not linked while it matches). Two sub-filters: `frontmatter` — the common case is standing down on documents currently under review; `folder_note` — a note named after its own folder (`sync/sync.md`) renders as the folder itself under the folder-notes convention, so it is a structural navigation node, not a document to curate. A spec document that lies in a folder of its own name with its attachments (`design/design.md`, `spec_doc_type` in the frontmatter) is a document, never a folder note: the predicate keeps it.

`folder_note: false` is not asked — it is the structural default for every scope. Seed it whenever the key is absent (new scope, or an edit-mode scope whose filter predates it); never overwrite an operator's explicit `true`, which selects folder notes exclusively.

The review-skip half is not asked either. Seed `frontmatter.review_active.not_in = [true]` whenever the sub-filter lacks that key: harmless in a repo without lazycortex-review (no document ever carries the flag) and required in one that runs it (a document under an open review must stay out of the wiki until review closes). Never overwrite an operator's own predicate on that key. Hold the merged filter `{ "frontmatter": { "review_active": { "not_in": [true] } }, "folder_note": false }` over whatever is on record.

`index_badges` is not asked either. It is an optional list of frontmatter keys whose values the topics index shows beside each entry as `[<key>: <value>]`, so a reader sees a node's state without opening it. A sibling plugin's install seeds it — the spec catalog's install seeds `spec_stage` — or the operator writes it by hand; in edit mode it is carried over untouched, and a new scope gets none.

Richer predicates (other frontmatter keys, `in` allow-lists) follow the same schema as a routine's `filter` block, and the operator may edit `lazy.settings.json` by hand to add them — this wizard seeds the two structural defaults and collects nothing.

Outcome: `derived`.

## Phase 8 — Write back

**Remove mode.** Delete the entry: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set wiki --key 'scopes/<id>' --delete --cwd <settings-root>)`. Then cancel the curator jobs the scope still has in the queue: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" cancel-scope-jobs <id> --repo <settings-root>)`. It prints `{"cancelled": [<job ids>]}`; name the count in the report. A job that is already running when the scope goes is refused by the wiki on its own and writes nothing. Leave the scope's documents and topics index alone: the doctor clears them (see Phase 2). Outcome `removed` (suffixed `+<n>-jobs-cancelled` when any job was cancelled); skip the rest of this phase.

Build the scope object:

```json
{
  "paths": ["<...>"],
  "tag_axes": ["<...>"],
  "topics_index": "<path>"
}
```

`tag_axes` is the narrowing held by Phase 5, not a vocabulary of its own — an empty array means the scope uses every axis `wiki.tag_axes` declares. Add `"exclude_paths"` only if the collected array is non-empty. In edit mode carry over `"index_badges"` untouched when the scope on record has it; a new scope gets none. Add `"filter"` as held by Phase 7 — always present, since `folder_note` is seeded there; in edit mode carry over any operator-authored sub-filter the wizard does not collect.

Write it back: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set wiki --key 'scopes/<id>' --value '<scope object as JSON>' --cwd <settings-root>)`.

**A moved index keeps its anchor.** When edit mode changed `topics_index` and the old index file exists while the new path does not, move the file with `Bash(mv <old> <new>)` before anything rebuilds it. The index carries the `wiki_synced_sha` anchor that `/lazy-wiki.relink` plans from, and the next scan rebuilds the index in place, keeping that anchor; an index rebuilt from scratch at the new path would start without it and force a full relink of the scope. The old and the new path ride the same commit as the settings change. When the new path already holds a file, leave both alone and name them in the report.

Outcome: `written` (suffixed `+index-moved` when the index file was moved).

## Phase 9 — Refresh navigation-rule Coverage

The `## Coverage` section of the installed `lazy-wiki.navigation` rule is what every session reads to decide whether a question must route through `/lazy-wiki.query`. It is derived from the scope globs collected above, so it goes stale the moment `paths` or `exclude_paths` change.

Run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" render-navigation-rule --in-place --section coverage --commit --subject "chore(wiki): refresh navigation Coverage for scope <id>" --repo <settings-root>)`. The verb finds the installed rule (the repo's `.claude/rules/`, falling back to `~/.claude/rules/`), replaces only the `## Coverage` section with the bullets its `navigation.render_coverage` renders from `wiki.scopes`, and commits the rule when git tracks it. With no scope left it drops the `## When to query (MANDATORY)` and `## Coverage` sections instead, and the first scope created later brings them back. Read the outcome from the `status` of its one-line JSON: `absent` means the rule was never installed (`/lazy-wiki.install` owns that).

Outcome: `refreshed`, `unchanged`, or `absent`.

## Phase 10 — Align wiki routines

The wiki routines (`lazy-wiki.scan`, `lazy-wiki.scan-deletes`, `lazy-wiki.relink-weekly`, `lazy-wiki.doctor-apply`, `lazy-wiki.tag-normalize`) and the `wiki.curator` expert follow whether the wiki has a scope; `/lazy-wiki.install` aligns them with the scopes on record. Count the scopes on record now with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get wiki --key scopes --cwd <settings-root>)`.

- `<before-count>` was 0 and a scope now exists (the first scope was created), or `<before-count>` was above 0 and none is left (the last scope was removed): invoke `Skill(skill: "lazycortex-wiki:lazy-wiki.install")` and take its Step 8 outcome lines into the report. Install registers the routines and the curator for a first scope; after the last scope it removes them, keeping `lazy-wiki.doctor-apply` while its plan still finds work for it. Outcome `aligned`.
- Any other change: the routines already match. Outcome `unchanged`.

## Domains branch — `/lazy-wiki.configure domains`

Creates or edits `lazy.settings.json[wiki.domains]` — the section that drives domain-spec generation (`Domain(…)` blocks in code → docs under the output tree). Canonical task list for this branch (create these instead of the scope phases, titles verbatim):

- `Domains 1 — Verify install + load settings`
- `Domains 2 — Collect code globs`
- `Domains 3 — Collect dictionary path + seed`
- `Domains 4 — Collect output + language`
- `Domains 5 — Write back + pointers`
- `Report`

### Domains 1 — Verify install + load settings

Same as Phase 1: resolve `<settings-root>`, read the settings through `settings-get`, as Phase 1 does, abort with *"Run `/lazy-wiki.install` first."* when the file or its `wiki` key is missing. If `wiki.domains` already exists, announce edit mode (persisted values shown, Enter keeps them).

Outcome: `verified`.

### Domains 2 — Collect code globs

Context (print before asking):
- Where: Domains 2 — Collect code globs; target `lazy.settings.json[wiki.domains].code`
- Found: new mode — no `wiki.domains` on record; edit mode — current `code`: `<current code joined>`
- Why asking: which source files carry `Domain(…)` blocks is project layout
- Answers: comma-separated globs — written to `wiki.domains.code` in Domains 5, scanned by every domain tick; Enter (edit mode) — kept; re-asked only on the next edit run
AskUserQuestion: header "Domain code globs", question — new mode: "Code glob(s) to scan for `Domain(…)` blocks in this repo — comma-separated (e.g. `src/**/*.py, web/**/*.js`)?"; edit mode: "Code glob(s) for `wiki.domains` (current: `<current code joined>`; comma-separated, Enter to keep)?"; free text.

Split on commas, trim, discard empty entries. Must have at least one entry; re-ask if empty. Hold as an array.

The wiki parses no programming language itself: every file the globs match is read by the enabled language plugin that claims its extension. Run `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> language-providers --cwd <settings-root>)`, where `<core-cli>` is the core plugin's `bin/lazycortex-core` file resolved as Phase 1 resolves it, and compare the `extensions` of its `providers` with the extensions the globs name:

- every extension is claimed → continue;
- an extension no provider claims → tell the operator which one, that the blocks in files of that kind are not read until a language plugin for them is enabled (for example `lazycortex-python` claims `.py`, `lazycortex-js` claims `.js`, `.mjs` and `.cjs`), that the documents of every group such a file names in a `Domain(…)` header are held back meanwhile while a file naming no group holds nothing back, and continue.

Outcome: `collected`.

### Domains 3 — Collect dictionary path + seed

**New mode does not ask**: take the shipped default `docs/guidelines/domain-groups.md`, print one line naming it, outcome `derived`. A different path is an edit-mode change or a hand edit of `lazy.settings.json`. Edit mode asks:

Context (print before asking):
- Where: Domains 3 — Collect dictionary path + seed; target `wiki.domains.dictionary`
- Found: current: `<current dictionary>` (file `<present|absent>`)
- Why asking: the path is on record and only the operator can decide to move it
- Answers: a repo-relative path — written to `wiki.domains.dictionary`; when the file is absent it is created there now holding only its heading, an existing file is never touched; Enter — the current value kept; re-asked only on the next edit run
AskUserQuestion (edit mode only): header "Domain dictionary", question "Dictionary path for `wiki.domains` (current: `<current dictionary>`; Enter to keep)?"; free text.

Then **ensure the dictionary exists** — the configurator owns this guarantee: `Bash(ls -d <settings-root>/<dictionary>)` — present when the command lists it, absent when it fails with "No such file or directory"; when absent, create it holding exactly one line — `Bash(mkdir -p <dictionary-parent-dir>)`, then `Write` `<settings-root>/<dictionary>` with the content `# Domain groups` followed by a newline — and tell the operator the dictionary was created empty. The rules for its groups live in the comment canon and the domain writer of the language plugin that owns the code, not in this file. An existing file is never touched (idempotent; the other creator is `/lazy-wiki.knowledge-sweep`, which builds a populated one).

Outcome: `derived` (new mode) / `collected` (edit mode) + `dictionary-<seeded|already-present>`.

### Domains 4 — Collect output + language

**New mode does not ask** for the output directory: take the shipped default `docs/domains`, print one line naming it, outcome `derived` for this half. Edit mode asks:

Context (print before asking):
- Where: Domains 4 — Collect output + language; target `wiki.domains.output`
- Found: current: `<current output>`; wiki scopes whose globs reach it: `<id: glob, … or none>`
- Why asking: the directory is on record and only the operator can decide to move the generated tree
- Answers: a repo-relative directory — written to `wiki.domains.output`, the tree materialised there by `/lazy-wiki.domain-sync` and the domain routines, excluded from every wiki scope structurally; Enter — the current value kept; re-asked only on the next edit run
AskUserQuestion (output, edit mode only): header "Domain output dir", question "Output directory for `wiki.domains` (current: `<current output>`; Enter to keep)?"; free text.

**Overlap warning:** check every `wiki.scopes` entry's `paths` globs against the chosen output directory; when a glob covers files under it, warn — *"Scope `<id>` glob `<glob>` reaches `<output>`, which is excluded from every scope regardless — the glob claims nothing there. Narrow it so the scope says what it actually covers."* Warn only. The generated tree is derived from this very setting and excluded structurally, so the warning is about a misleading glob, never about a contested file: handing the tree to the wiki is not something a scope can do.

Then the language of the generated docs, as an ISO 639-1 code. Sample a few of the vault's authored spec/doc files to judge the language they are written in and propose its code as the default.

Context (print before asking):
- Where: Domains 4 — Collect output + language; target `wiki.domains.language`
- Found: `<n>` authored docs sampled, written in `<detected>` (code `<detected-code>`); edit mode — current: `<current value>`
- Why asking: the language the generated docs are written in is an editorial choice the sample only suggests
- Answers: an ISO 639-1 code — written to `wiki.domains.language`, every generated group doc is written in it and the group index takes its caption from it; Enter — `<detected-code>` (new mode) or the current value (edit mode); re-asked only on the next edit run
AskUserQuestion (language): header "Domain docs language", question — new mode: "ISO 639-1 code for the generated domain docs under `<output>` (e.g. `ru`, `en`; Enter for `<detected-code>`, the code of the language this vault's specs are written in)?"; edit mode: "ISO 639-1 code for the generated domain docs (current: `<current value>`; Enter to keep)?"; free text.

**Normalise before writing.** Whatever is typed is lowercased and trimmed; a free-form language name (`Russian`, `русский`, `English`) is converted to its code before the write, and the operator is told which code was recorded. A value already on record that is still a free-form name is converted the same way on an edit run — that is the one place the wizard rewrites a value it did not just collect.

Outcome: `collected` (+ `overlap-warned` when the warning fired).

### Domains 5 — Write back + pointers

Build the section and write it as `lazy.settings.json[wiki.domains]`:

```json
{
  "code": ["<...>"],
  "dictionary": "<path>",
  "output": "<path>",
  "language": "<language>"
}
```

`Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set wiki --key 'domains' --value '<section as JSON>' --cwd <settings-root>)`.

Then refresh the `## Domain coverage` section of the installed `lazy-wiki.navigation` rule: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" render-navigation-rule --in-place --section domain-coverage --commit --subject "chore(wiki): refresh navigation Domain coverage" --repo <settings-root>)` — the verb renders the line from `wiki.domains`, touches nothing else in the rule, and reports `absent` when the rule was never installed (`/lazy-wiki.install` owns that).

Print two pointers (no questions):
- *"Run `/lazy-wiki.install` to register the `wiki.domain-writer` expert and the domain routines (daemon repos); `/lazy-wiki.domain-sync` is the manual run."*
- *"To backfill `Domain(…)` markers across existing code — or re-file them after a dictionary change — run `/lazy-wiki.knowledge-sweep`; it covers the code of every language an enabled language plugin reads."*

Outcome: `written`.

## Mirror branch — `/lazy-wiki.configure mirror`

Creates or edits the nested `mirror` block of an **existing** scope in `lazy.settings.json[wiki.scopes][<id>]` — the block that drives `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" mirror-sync <id>`: the source repo is cloned into the gitignored runtime dir and its markdown lands under `mirror_path` as ordinary wiki nodes. Canonical task list for this branch (create these instead of the scope phases, titles verbatim):

- `Mirror 1 — Verify install + pick scope`
- `Mirror 2 — Collect url + branch`
- `Mirror 3 — Collect source_paths + exclude`
- `Mirror 4 — Collect mirror_path`
- `Mirror 5 — Write back + pointers`
- `Report`

### Mirror 1 — Verify install + pick scope

Same as Phase 1: resolve `<settings-root>`, read the settings through `settings-get`, as Phase 1 does, abort with *"Run `/lazy-wiki.install` first."* when the file or its `wiki` key is missing. The scope MUST already exist; when `wiki.scopes` is empty, abort: *"No scopes configured — create one with `/lazy-wiki.configure` first."* Otherwise pick it.

Context (print before asking):
- Where: /lazy-wiki.configure mirror · Mirror 1 — Verify install + pick scope; target `lazy.settings.json[wiki.scopes]`
- Found: configured scopes `<id: paths, …>`; scopes already carrying a `mirror` block: `<ids or none>`
- Why asking: a mirror nests inside exactly one scope, and which one is the operator's choice
- Answers: one option per scope id — its `mirror` block is created in Mirror 5 (edit mode when it already has one: persisted values shown, Enter keeps them); persisted under `wiki.scopes[<id>].mirror`; never re-asked for that block
AskUserQuestion: header "Mirror scope", question "Which configured wiki scope gets the mirror block (`<ids>`)?", options one per scope id (description: its `paths`, and `has mirror` when one is on record).

If the chosen scope already carries a `mirror` block, announce edit mode (persisted values shown, Enter keeps them).

Outcome: `verified`.

### Mirror 2 — Collect url + branch

Context (print before asking):
- Where: Mirror 2 — Collect url + branch; target `wiki.scopes[<id>].mirror.url`
- Found: new mode — none on record; edit mode — current `url`: `<current url>`
- Why asking: the source repository is external config nothing local can derive
- Answers: a git URL — written to `mirror.url`, cloned into the gitignored runtime dir on every sync; Enter (edit mode) — kept; re-asked only on the next edit run
AskUserQuestion (url): header "Mirror source URL", question "Git URL of the repository to mirror into wiki scope `<id>`?" (edit mode: "… (current: `<current url>`; Enter to keep)?"); free text — must be non-empty; re-ask if blank.

Context (print before asking):
- Where: Mirror 2 — Collect url + branch; target `wiki.scopes[<id>].mirror.branch`
- Found: new mode — none on record; edit mode — current `branch`: `<current branch or "source default">`
- Why asking: which branch of `<url>` is the wanted one is the operator's
- Answers: a branch name — written to `mirror.branch`, the clone checks it out; blank — no `branch` key, the clone follows the source's default; Enter (edit mode) — kept
AskUserQuestion (branch): header "Mirror branch", question "Branch of `<url>` to mirror (Enter for the source's default branch)?"; free text.

Outcome: `collected`.

### Mirror 3 — Collect source_paths + exclude

Context (print before asking):
- Where: Mirror 3 — Collect source_paths + exclude; target `wiki.scopes[<id>].mirror.source_paths`
- Found: new mode — none on record; edit mode — current `source_paths`: `<current source_paths joined>`
- Why asking: which markdown of `<url>` is wanted in this vault is per-mirror config
- Answers: comma-separated globs — written to `mirror.source_paths`, only `.md` files under them are mirrored on every sync; Enter (edit mode) — kept; re-asked only on the next edit run
AskUserQuestion (source_paths): header "Mirror source globs", question "Glob(s) of markdown to mirror from `<url>`, relative to the source repo root — comma-separated (e.g. `docs/domains/**`); only `.md` files under them are mirrored?"; free text — must have at least one entry; re-ask if empty.

Context (print before asking):
- Where: Mirror 3 — Collect source_paths + exclude; target `wiki.scopes[<id>].mirror.exclude`
- Found: new mode — none on record; edit mode — current `exclude`: `<current exclude joined or "none">`
- Why asking: which of the source's service files must not become nodes is per-mirror config
- Answers: comma-separated globs — written to `mirror.exclude`, matching files are never mirrored; blank — no `exclude` key; Enter (edit mode) — kept
AskUserQuestion (exclude): header "Mirror excludes", question "Exclude glob(s) under `<source_paths>` of `<url>`, comma-separated, or blank for none — put the source's service files here, e.g. a generated index like `docs/domains/domains.md` that would otherwise become a node and go to pointless curation?"; free text.

Outcome: `collected`.

### Mirror 4 — Collect mirror_path

Context (print before asking):
- Where: Mirror 4 — Collect mirror_path; target `wiki.scopes[<id>].mirror.mirror_path`
- Found: new mode — none on record; edit mode — current `mirror_path`: `<current mirror_path>`; scope `paths` today: `<paths joined>`
- Why asking: where foreign markdown lands in this vault is a layout choice with no default
- Answers: a repo-relative directory — written to `mirror.mirror_path`, files land at `<mirror_path>/<source-relative-path>`, and `<mirror_path>/**` joins the scope's `paths` in Mirror 5; Enter (edit mode) — kept; re-asked only on the next edit run
AskUserQuestion: header "Mirror directory", question "Directory in this vault where the mirror of `<url>` lands for scope `<id>` (repo-relative)?"; free text — **required, no default**; re-ask until non-empty. Files land at `<mirror_path>/<source-relative-path>`.

Outcome: `collected`.

### Mirror 5 — Write back + pointers

Set `lazy.settings.json[wiki.scopes][<id>].mirror` to:

```json
{
  "url": "<url>",
  "branch": "<branch, key omitted when blank>",
  "source_paths": ["<...>"],
  "exclude": ["<...>", "(key omitted when empty)"],
  "mirror_path": "<path>"
}
```

Then add the glob `<mirror_path>/**` to the same scope's `paths` array when it is not already there — the mirror files become nodes only through `paths`, and this wizard owns that wiring (`/lazy-wiki.audit` flags the desync as `mirror-paths-uncovered`). Write both keys: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set wiki --key 'scopes/<id>/mirror' --value '<mirror block as JSON>' --cwd <settings-root>)`, then `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set wiki --key 'scopes/<id>/paths' --value '<paths array as JSON>' --cwd <settings-root>)`. Because `paths` changed, refresh the navigation rule's `## Coverage` exactly as Phase 9 does.

Print two pointers (no questions):
- *"Re-run `/lazy-wiki.install` to register the daemon schedule routine; the manual run is `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" mirror-sync <id>)` from any session — fetch, sync, commit, and the git-watch `lazy-wiki.scan` picks the changed files up for curation."*
- *"Mirror bodies are written by the sync — hand-edits to a mirrored node's body are overwritten; operator state lives in the pin keys and survives."*

Outcome: `written` and `coverage-<refreshed|unchanged|absent>`.

## Terms branch — `/lazy-wiki.configure terms`

Creates or edits one scope of `lazy.settings.json[terms.scopes]` or removes it — the terms dictionary that keeps one concept from growing a second name. A scope declares which documents the dictionary serves, which directory holds it — one markdown file per term — and which of those documents are **not** term sources. The wiki code keeps every dictionary directory out of the wiki scan, the structure watch, the term sources and the curator's link edits on its own; nothing here fences it. Canonical task list for this branch (create these instead of the scope phases, titles verbatim):

- `Terms 1 — Verify install + pick scope + mode`
- `Terms 2 — Collect paths globs`
- `Terms 3 — Derive dictionary directory + create`
- `Terms 4 — Collect source_exclude`
- `Terms 5 — Write back`
- `Terms 6 — Register the scan routine`
- `Terms 7 — Queue the curator sweep`
- `Terms 8 — Pointers`
- `Report`

### Terms 1 — Verify install + pick scope + mode

Same as Phase 1: resolve `<settings-root>`, read the settings through `settings-get`, as Phase 1 does, with the section `terms`: fetch it with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get terms --cwd <settings-root>)` and treat a `_version`-only stub as missing — abort with *"Run `/lazy-wiki.install` first — the `terms` section is missing."* (an absent file reads as the same stub).

Context (print before asking):
- Where: /lazy-wiki.configure terms · Terms 1 — Verify install + pick scope + mode; target `lazy.settings.json[terms.scopes]`
- Found: terms scopes on record `<id: dir, … or none>`
- Why asking: create, edit, or remove is the operator's intent
- Answers: `create` — a new id is collected next, the scope written in Terms 5, its scan routine registered in Terms 6, the curator sweep over its documents queued in Terms 7; `edit` — persisted values shown per field, Enter keeps each, the routine re-registered when `paths` change; `remove` — the entry deleted, its routine unregistered, its sweep marker deleted, the dictionary directory's fate asked in Terms 5; not persisted, asked on every run
AskUserQuestion: header "Terms scope mode", question "Create a new terms scope, edit an existing one, or remove one (existing: `<ids>`)?", options `create` / `edit` / `remove` with the descriptions above. With no scopes on record, `create` is the only option; do not offer the other two.

On `create`, collect the id.

Context (print before asking):
- Where: Terms 1; target `terms.scopes[<id>]`
- Found: ids already taken `<ids or none>`
- Why asking: the id is the scope's settings key and its routine's name suffix; nothing derives it
- Answers: free text — becomes the key `terms.scopes[<id>]` and the routine `lazy-wiki.terms-scan-<id>`; never re-asked
AskUserQuestion: header "Terms scope id", question "Id for the new terms scope (lowercase slug; taken: `<ids>`)?"; free text — must match `^[a-z][a-z0-9_-]*$`, must not collide with an existing id; re-ask on either failure.

On `remove`, jump straight to the removal path in `Terms 5`; `Terms 2`–`Terms 4` are marked `skipped-per-user-choice`.

A scope that still carries `legacy_file` has not had its dictionary migrated from one file to a directory, and the wiki code serves nothing from it until it is. Say so before any question and name the repair — `/lazy-core.setup`, which runs the plugin's migration steps; the wizard never migrates. `edit` carries `legacy_file` over untouched.

Outcome: `verified` + `mode-<create|edit|remove>`.

### Terms 2 — Collect paths globs

Context (print before asking):
- Where: Terms 2 — Collect paths globs; target `terms.scopes[<id>].paths`
- Found: new mode — none on record; edit mode — current `paths`: `<current paths joined>`; other terms scopes' `paths`: `<id: globs, … or none>`
- Why asking: which documents consult this dictionary is per-repo, and one document belongs to one dictionary
- Answers: comma-separated globs — written to `terms.scopes[<id>].paths` in Terms 5, the first glob becomes the scan routine's `path_filter` in Terms 6; a glob overlapping another scope re-asks; Enter (edit mode) — kept; re-asked only on the next edit run
AskUserQuestion: header "Served documents", question — new mode: "Which documents does terms dictionary `<id>` serve — comma-separated globs (e.g. `specs/**/*.md`)? A document under them may consult the dictionary."; edit mode: "Served documents of terms scope `<id>` (current: `<current paths joined>`; comma-separated, Enter to keep)?"; free text.

Split on commas, trim, discard empties; at least one entry, re-ask if empty.

**Refuse an overlap.** Compare the collected globs against every other `terms.scopes` entry's `paths`. When a document could match two scopes, the dictionary that owns it is ambiguous — say which scope collides and on which glob, and re-ask. This is the wizard's rubber; the audit's `config` finding is the second one, for settings written by hand.

Outcome: `collected`.

### Terms 3 — Derive dictionary directory + create

**Nothing is asked here.** New mode takes the shipped default `docs/terms` — a directory in the project's own documentation tree, one markdown file per term. Print one line naming it. `Bash(ls -d <settings-root>/<dir>)` — present when the command lists it, absent when it fails with "No such file or directory"; when absent, `Bash(mkdir -p <settings-root>/<dir>)` and `Write` an empty `<settings-root>/<dir>/.gitkeep`, so git tracks the empty directory; Terms 7 commits it. An existing directory is never touched — its term files are the dictionary.

Edit mode keeps the `dir` on record and never offers to change it. Print one line naming it. When the operator asks to move the dictionary, refuse and say why: every document of the scope links to the term files at their current path, so a moved directory would leave each of those links pointing at nothing and the new dictionary empty. Moving it is a hand job — the files, the setting and every link together.

Outcome: `derived` (new mode) / `kept` (edit mode) + `dictionary-<created|already-present>`.

### Terms 4 — Collect source_exclude

`source_exclude` names the documents the dictionary still **serves** but never **takes terms from**. It is deliberately not the wiki's `exclude_paths`: an excluded document may still consult the dictionary, which is what a test report writer needs.

Seed the array with every build-journal glob, and show them as the default — the dictionary directory needs no entry, since a term file is never a term source:

- `**/code-report.md`, `**/test-report.md` — the release build journals, appended dozens of times per implementation, setting no terminology. The parts of a split report follow the report: the glob that excludes it excludes them. When a product declares its own reviewed document type `append_only: true` under `products[<key>].doc_types`, offer its glob in the same seed; a stage-bearing report such as the `research` type's `research-report` is content and is never offered for exclusion.

Add `<upstream-mirror-glob>/**` to the seed when the repo carries an upstream mirror tree whose files fall under the collected `paths` — mirrored foreign markdown would otherwise fill the dictionary with another studio's vocabulary, and the audit would then report term repairs against mirrors that must not be edited.

Context (print before asking):
- Where: Terms 4 — Collect source_exclude; target `terms.scopes[<id>].source_exclude`
- Found: seed so far `<report globs>`, `<upstream mirror glob when present>`; edit mode — current `source_exclude`: `<current source_exclude joined>`; plan docs under `paths`: `<count>`
- Why asking: whether plan documents set terminology is an editorial choice
- Answers: `yes, take terms from them` — plan docs stay term sources, the seed is written as is; `no, exclude them` — `**/code-plan.md` and `**/test-plan.md` are appended before the write in Terms 5; re-asked only on the next edit run
AskUserQuestion: header "Plan docs as sources", question "Are plan documents (`code-plan.md`, `test-plan.md`) sources of terminology for dictionary `<dir>` of terms scope `<id>`?", options `yes, take terms from them` / `no, exclude them` with the descriptions above. On `no`, add `**/code-plan.md` and `**/test-plan.md` to the array.

Context (print before asking):
- Where: Terms 4 — Collect source_exclude; target `terms.scopes[<id>].source_exclude`
- Found: array so far `<source_exclude joined>`
- Why asking: further documents that consult the dictionary but must not feed it are per-repo
- Answers: comma-separated globs — appended to `source_exclude` before the write in Terms 5; blank — nothing added; re-asked only on the next edit run
AskUserQuestion: header "More source excludes", question "Anything else under `<paths>` to exclude as a term source for scope `<id>` — comma-separated globs, or blank for none?"; free text — append what comes back.

Outcome: `collected`.

### Terms 5 — Write back

**Create / edit.** Set `lazy.settings.json[terms.scopes][<id>]` to:

```json
{
  "paths": ["<...>"],
  "source_exclude": ["<...>"],
  "dir": "<path>"
}
```

In edit mode carry over untouched every key the wizard does not collect — `link_exclude` (seeded by a neighbouring plugin or written by the operator) and `legacy_file` when present.

`Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set terms --key 'scopes/<id>' --value '<scope object as JSON>' --cwd <settings-root>)`.

**Remove.** Count the term files first: `Bash(git ls-files -- '<dir>/*.md')` from `<settings-root>`, and hold the list — the commit below names each path. Delete the `terms.scopes[<id>]` entry with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set terms --key 'scopes/<id>' --delete --cwd <settings-root>)`. Delete the scope's sweep marker: `Bash(ls -d <settings-root>/.state/lazy-wiki.terms-sweep.<id>.json)` — present when the command lists it, absent when it fails with "No such file or directory" — and when present `Bash(rm <settings-root>/.state/lazy-wiki.terms-sweep.<id>.json)` — a marker left behind would tell a later scope under the same id that its sweep already ran. Then ask about the directory.

Context (print before asking):
- Where: Terms 5 — remove path; target `<settings-root>/<dir>`
- Found: `terms.scopes[<id>]` removed from settings; the dictionary directory `<dir>` `<is absent | holds <n> term files>`
- Why asking: deleting the directory is destructive and nothing in settings can restore its terms
- Answers: `keep` — the directory stays in the worktree, no longer served; `delete` — the directory `<settings-root>/<dir>` and every term file in it are removed now, the terms are gone; not persisted
AskUserQuestion: header "Dictionary directory", question "Keep the dictionary directory `<dir>` of removed terms scope `<id>` with its `<n>` term files, or delete it?", options `keep` / `delete` with the descriptions above.

On `delete`, first `Bash(find <settings-root>/<dir> -name .git -print -quit)`: any output means a git repository lives inside the directory — stop the removal, name the path the command printed, and leave the directory as it is. Empty output → `Bash(rm -r <settings-root>/<dir>)`, exactly that directory and nothing above it.

Commit what the removal changed, naming every path: the term files held above and `<dir>/.gitkeep` when `delete` ran and git tracked them, and the marker when git tracked it — `Bash(git commit -m "chore(wiki): remove terms scope <id>" -- <path> <path> …)`. Nothing tracked changed → no commit. The settings removal itself stays uncommitted, as every settings write of this wizard does: a daemon running in another checkout keeps serving the scope until the operator commits and pushes `.claude/lazy.settings.json` and that checkout pulls it — say so in Terms 8.

Outcome: `written` (or `removed`, suffixed `+dictionary-deleted` or `+dictionary-kept`).

### Terms 6 — Register the scan routine

One routine per scope: `path_filter` is a single pathspec string and cannot span a scope's unrelated trees, so a shared scanner is impossible for arbitrary scopes.

Resolve the watched branch with `Bash(git rev-parse --abbrev-ref HEAD)`. Register through the registrar rather than hand-writing JSON — it validates the record's shape:

```
Skill(skill: "lazycortex-core:lazy-routine.register", args: "name=lazy-wiki.terms-scan-<id> type=git watch=changed_files branch=<branch> interval_sec=60 path_filter=<first paths glob> filter.frontmatter.review_active.not_in=[true] filter.folder_note=false expert=wiki.terms-curator protocols=lazycortex-wiki:lazy-wiki.terms-protocol request.kind=curate request.files={paths} timeout_sec=900 --managed type,watch,expert,protocols,request,path_filter")
```

`protocols` is declared on the routine, not on the expert — that is the only channel by which the curator receives its own field contract in the job prompt. The `review_active` filter keeps documents under an open review out of the dictionary: a review can still rewrite or reject them, and a term lifted from a draft would surface as a divergence the moment the review closed.

**One job per tick, not per document.** The routine declares no `group`, so every path one tick observed reaches the curator as one job carrying all of them — the runtime's default unit of work. Documents changed together describe related subjects, so their terms are decided against each other rather than one at a time, and the request above is written against the list shape for exactly that reason.

**Edit mode needs no unregister.** The registration above runs in reconcile mode, so a changed `paths` reaches the routine's `path_filter` on the next run of this branch — the key is one of the plugin's own. **Remove mode** unregisters the routine.

**The daily pass closes this section's incidents.** Run `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> routine-show 'lazy-wiki.doctor-apply' --cwd <settings-root>)`.

- On `absent`, with at least one terms scope on record: invoke `Skill(skill: "lazycortex-wiki:lazy-wiki.install")`, which registers the routine, and take its Step 8 outcome lines into the report.
- On `present`: nothing to do.

Outcome: `registered` / `refreshed` / `unchanged` / `unregistered`.

### Terms 7 — Queue the curator sweep

Create mode only; edit and remove mark this step `skipped-per-user-choice`. The scan routine sees only documents that change from now on. The documents the scope already covers get their terms and their term links only from a curator pass over each of them, so a new scope queues that pass once, now:

Three moves, in this order.

**1. Queue.**

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" terms-sweep --dispatch --mark --scope <id> --repo <settings-root>)
```

The verb queues one curator job per directory of the new scope's documents, no other scope's, and writes the scope's marker `.state/lazy-wiki.terms-sweep.<id>.json`, also when the scope has no documents. Without the marker the plugin's migration would queue the same sweep again on the next `/lazy-core.setup`. Hold its one JSON line and its exit code for move 3.

**2. Commit** what this branch created, naming every path that exists: `<dir>/.gitkeep` when Terms 3 wrote it, and the marker when the verb wrote it. Register each new path with `Bash(git add -N <path>)`, then `Bash(git commit -m "chore(wiki): terms scope <id>" -- <path> <path> …)`. The marker has to reach every checkout, the daemon's included, through git — that is where it stops the migration from queueing the sweep a second time.

**3. Show the answer** of move 1 to the operator:

- `deferred_to` set — the daemon runs in another checkout, whose queue this checkout cannot reach, so nothing was queued here. That checkout does not know the new scope yet: the scope lives in `.claude/lazy.settings.json`, which this wizard writes but never commits. Name the daemon checkout's host and path and the order the operator follows: commit `.claude/lazy.settings.json` (it may hold other edits of theirs — they choose what goes in), push it together with the wizard's commit, `git pull` in the daemon checkout, then run there `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> terms-sweep --dispatch --scope <id> --repo <daemon checkout>`, where `<wiki-cli>` is this plugin's `bin/lazycortex-wiki` as installed in that checkout's Claude Code. Outcome `deferred`.
- `queued` / `already_queued` above zero — the jobs are queued; the daemon runs them one at a time, and without a daemon `/lazy-runtime.tick --drain` does. Outcome `queued`.
- `directories` zero — the scope covers no document yet. Outcome `no-documents`.
- exit 2, with an `error` key — the queueing failed and no marker was written. Show the error; re-running this branch in edit mode does not retry it, the command of move 1 does. Outcome `failed`.

Outcome: `queued` / `deferred` / `no-documents` / `failed` / `skipped-per-user-choice`, suffixed `+committed`.

### Terms 8 — Pointers

Print the pointers of the mode that ran (no questions):
- create, edit, remove — *"`.claude/lazy.settings.json` holds the scope change uncommitted; commit it yourself. A daemon running in another checkout serves the scope as that checkout's settings say until the change reaches it there."*
- create — *"A writing expert consults this dictionary through `/lazy-wiki.terms` and links its own words to the term files; the curator fills the dictionary from finished documents and links every use of a term it finds."*
- create — *"Until the curator jobs of the sweep have run, the documents carry no term links."*

Outcome: `printed`.

## Structure branch — `/lazy-wiki.configure structure`

Creates or edits `lazy.settings.json[structure]` — the section that drives the project-structure map `docs/structure.md`. The map's path is fixed by convention and is not asked. Canonical task list for this branch (create these instead of the scope phases, titles verbatim):

- `Structure 1 — Verify install + load section`
- `Structure 2 — Collect depth_profiles`
- `Structure 3 — Collect exclude`
- `Structure 4 — Write back`
- `Structure 5 — Register the scan routines`
- `Structure 6 — Initial map`
- `Report`

### Structure 1 — Verify install + load section

Resolve `<settings-root>`, read the settings through `settings-get`, as Phase 1 does, with the section `structure`: fetch it with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get structure --cwd <settings-root>)` and treat a `_version`-only stub as missing — abort with *"Run `/lazy-wiki.install` first — the `structure` section is missing."* (an absent file reads as the same stub). A non-empty `depth_profiles` means edit mode: persisted values shown, Enter keeps them.

Outcome: `verified`.

### Structure 2 — Collect depth_profiles

Classes are collected one at a time; after each, ask whether to add another. One context block covers the loop — print it before each iteration's first question, with Found filled from the classes collected so far:

Context (print before asking):
- Where: /lazy-wiki.configure structure · Structure 2 — Collect depth_profiles; target `lazy.settings.json[structure].depth_profiles`
- Found: classes so far `<name: globs → depth, … or none>` (edit mode: the persisted classes); overlapping globs `<pair, … or none>`
- Why asking: which trees the map describes at which depth is per-repo; nothing derives it
- Answers: class name — the key of a new `depth_profiles` entry; globs + depth — that class's `paths` and `depth`, `file` = directory line + per-file lines for load-bearing files, `dir` = directory line only, `brief` = half a line, first class by key order wins on a shared path; `keep` / `change` / `remove` (edit mode) — leave the class, re-collect it, or drop it; `yes` / `no` — collect another class or continue. Written in Structure 4; re-asked only on the next edit run.

Per class, two questions:

- AskUserQuestion: header "Class name", question "Name of the next depth-profile class for the structure map (a short label, e.g. `code`, `specs`, `tests`; taken: `<names>`)?"; free text — must be unique within the section; re-ask on a duplicate.
- AskUserQuestion: header "Class globs + depth", question "Glob(s) for class `<name>`, comma-separated (e.g. `src/**, cli/**`), and its depth — `file` (directory line + per-file lines for load-bearing files), `dir` (directory line only), or `brief` (half a line)?", options `file` / `dir` / `brief` with those descriptions, globs as free text — at least one glob; depth must be one of the three.

Then AskUserQuestion: header "Another class", question "Add another depth-profile class to `structure.depth_profiles` (so far: `<names>`)?", options `yes` / `no`.

**Warn on overlap** between two classes' globs — the first class by key order wins on a shared path, and that precedence should be chosen, not discovered. Warn only; overlap is legal.

Edit mode offers each existing class before offering to add new ones — AskUserQuestion: header "Class `<name>`", question "Keep, change, or remove structure class `<name>` (`<globs>` → `<depth>`)?", options `keep` / `change` / `remove`.

Outcome: `collected`.

### Structure 3 — Collect exclude

Context (print before asking):
- Where: Structure 3 — Collect exclude; target `lazy.settings.json[structure].exclude`
- Found: current `exclude`: `<current exclude joined>` (`docs/structure.md` seeded by install)
- Why asking: which trees the map must not describe is per-repo
- Answers: comma-separated globs — written as `structure.exclude` in Structure 4, `docs/structure.md` kept in it whatever is typed; blank — the default entry alone; re-asked only on the next edit run
AskUserQuestion: header "Map excludes", question "Paths the structure map `docs/structure.md` must not describe — comma-separated globs, or blank to keep just the default (current: `<current exclude joined>`)?"; free text. Always ensure `docs/structure.md` itself is in the array — the one mandatory entry (without it the map describes itself and the curator's own commit wakes the scan in a loop); append it silently when missing. Gitignored trees need no entry: the git watches never see them.

Outcome: `collected`.

### Structure 4 — Write back

Write the collected `depth_profiles` and `exclude` into `lazy.settings.json[structure]`: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set structure --key 'depth_profiles' --value '<depth_profiles as JSON>' --cwd <settings-root>)`, then `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set structure --key 'exclude' --value '<exclude array as JSON>' --cwd <settings-root>)`.

Outcome: `written`.

### Structure 5 — Register the scan routines

Three git routines, one per event class, because one `watch` covers one status set: `new_files` passes only `A`, `deleted_files` only `D`, and a rename under git's default `diff.renames=true` arrives as `R`, which both of those drop — without the third routine a directory rename silently stales the map. (With `diff.renames=false` a rename decomposes into `D`+`A` and lands in the first two — the mechanism degrades to a correct result, not to a breakage.)

The scan routine deliberately does NOT watch modifications (`changed_files` = `A`+`M`): the map describes the tree's shape — what exists where — and a content edit never changes that, so every `M` dispatch cost one expert job with nothing to apply, and a busy commit wave queued them by the dozen. The price is that a per-file description at `file` depth goes stale when its file is rewritten in place; that drift is `report`'s to find (`/lazy-wiki.audit`, the `divergence` finding) and `/lazy-wiki.structure rebuild`'s to repair.

**One derived key decides how much this costs, and it is mandatory.** A dispatch is the expensive unit: the runtime creates a job, the pump spawns a model, and the curator loads the settings and the map before it can decide the path was irrelevant. Every path the routines let through is paid for whether or not the map changes. So the cut is made in the routine, before a job exists, not in the curator afterwards.

- **`path_filter`** — one `:(exclude)<glob>` entry per glob the map does not describe. An excluded tree then produces no item at all, instead of one job per file the curator answers with `noop`.

The unit of work is not derived. The routines run in the runtime's default `group` mode: one job per tick carrying every changed path, which is what the curator's batch `paths` / `old_paths` request expects. A directory move of forty files becomes one dispatch carrying forty paths rather than forty dispatches carrying one each, and it needs no key to say so — a registration that still carries the retired `group_globs`, or any `group`, is drift, and `structure-watch-config --check` flags it.

**Do not compose the value by hand.** It is derived from the section Structure 4 just wrote, and the derivation is code, not judgement — it forces the map's own path into the exclusions whatever the settings say. Read it once:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> structure-watch-config --repo "<settings-root>")
```

where `<wiki-cli>` stands for this plugin's own `bin/lazycortex-wiki` file, "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" — Claude Code substitutes the variable with the root this skill's plugin was loaded from, so no lookup is needed. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> <verb>`: the file carries no exec bit and is not on `PATH`. It prints one JSON object carrying `path_filter`; pass it through verbatim as `<exclude-pathspecs>` below. No grouping key is derived on purpose: the routines run in the runtime's default whole-list mode, one curator job per tick carrying every changed path.

Resolve the watched branch with `Bash(git rev-parse --abbrev-ref HEAD)`. Register each through the registrar, substituting the derived value:

```
Skill(skill: "lazycortex-core:lazy-routine.register", args: "name=lazy-wiki.structure-scan type=git watch=new_files branch=<branch> interval_sec=60 path_filter=<exclude-pathspecs> pair_renames=true filter.frontmatter.review_active.not_in=[true] expert=wiki.structure-curator protocols=lazycortex-wiki:lazy-wiki.structure-protocol request.kind=curate request.paths={paths} request.status={status} timeout_sec=900 --managed type,watch,expert,protocols,request,path_filter,pair_renames")
Skill(skill: "lazycortex-core:lazy-routine.register", args: "name=lazy-wiki.structure-scan-deletes type=git watch=deleted_files branch=<branch> interval_sec=60 path_filter=<exclude-pathspecs> pair_renames=true filter.frontmatter.review_active.not_in=[true] expert=wiki.structure-curator protocols=lazycortex-wiki:lazy-wiki.structure-protocol request.kind=curate request.paths={paths} request.status={status} timeout_sec=900 --managed type,watch,expert,protocols,request,path_filter,pair_renames")
Skill(skill: "lazycortex-core:lazy-routine.register", args: "name=lazy-wiki.structure-scan-renames type=git watch=renamed_files branch=<branch> interval_sec=60 path_filter=<exclude-pathspecs> filter.frontmatter.review_active.not_in=[true] expert=wiki.structure-curator protocols=lazycortex-wiki:lazy-wiki.structure-protocol request.kind=rename request.old_paths={old_paths} request.new_paths={paths} timeout_sec=900 --managed type,watch,expert,protocols,request,path_filter")
```

The added-files and deleted-files routines carry `pair_renames=true` because the rename routine already handles every rename: without it a renamed path would also reach the curator as an addition and a deletion, two extra jobs that, run before the rename job, enter the new path afresh and lose a moved directory's description.

The rename routine carries a **different** `request` because `renamed_files` exposes different placeholders — the two aligned lists `{old_paths}` / `{paths}`, not `{paths}` / `{status}`; a shared template would `KeyError` on substitution and fail the tick on every rename. The `review_active` filter keeps documents under an open review out of the map until the review closes and the file changes one last time; files without frontmatter pass it (`not_in [true]` holds for an absent key).

Every request is written against the list placeholders, never `{path}` / `{old_path}`. A file-level watch carries the list whether one path changed or forty, so one template serves every tick and a later change of the routine's unit of work never invalidates a registration.

**`--managed` is what keeps an old registration current.** The listed keys are this plugin's own knowledge — what it watches, what it dispatches, and the shape of the request it sends. On a routine already registered they are set to the values above whatever the record says, so a repository configured before any of them changed is corrected by this branch rather than left on the old shape. Everything outside the list is the operator's: how often the routine ticks, how long it may run, which hooks it may wake.

`filter` is deliberately absent from that list. The spec plugin's own install patches a stage exclusion into these routines' filter block, and a wiki run that reasserted the block would delete a sibling plugin's work on every pass. `protocols` is in the list: the structure protocol is the curator's wire contract, so every run sets it back to exactly the shipped value, and a protocol an operator attached beside it does not survive a re-run. `git_author` is absent because these three routines carry none: they dispatch an expert, and the identity their commits wear comes from that expert's own registration.

Edit mode needs no special case: re-running this branch re-registers each routine in reconcile mode, which reports `registered`, `refreshed`, or `unchanged` per routine. Verify afterwards with the same command that derived the values, passing `--check`; it compares every registered structure-scan routine against the derivation and exits non-zero naming each difference.

**The daily pass closes this section's incidents.** Run `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> routine-show 'lazy-wiki.doctor-apply' --cwd <settings-root>)`.

- On `absent`: invoke `Skill(skill: "lazycortex-wiki:lazy-wiki.install")`, which registers the routine, and take its Step 8 outcome lines into the report.
- On `present`: nothing to do.

Outcome: `registered` / `refreshed` / `already-present`.

### Structure 6 — Initial map

**Build the initial map when it is missing.** The routines registered in Structure 5 only keep an existing map current — the curator refuses to create one, so a repo that leaves this section without `docs/structure.md` has every incremental dispatch fail with a `logical` error until someone remembers the rebuild. `Bash(test -f docs/structure.md && echo present || echo absent)`; on `absent`, invoke `Skill(skill: "lazycortex-wiki:lazy-wiki.structure", args: "rebuild")` now — never defer it to a printed pointer. Outcome: `map-present` / `map-built`.

Print one pointer (no questions):
- *"Re-run `/lazy-wiki.install` to register the `wiki.structure-curator` expert if it is not on record yet."*

## Vault branch — `/lazy-wiki.configure vault`

Creates or edits the three repository-wide keys of `lazy.settings.json[wiki]` — `tag_axes`, the closed axis vocabulary every scope narrows from; `exclude`, the glob list unioned into every scope's `exclude_paths`; and `language`, the optional ISO 639-1 code the wiki's writers write in. No other branch reaches them: the scope branch only narrows the vocabulary and only adds exclusions on top of this list. Canonical task list for this branch (create these instead of the scope phases, titles verbatim):

- `Vault 1 — Verify install + load section`
- `Vault 2 — Collect tag_axes`
- `Vault 3 — Collect exclude`
- `Vault 4 — Collect language`
- `Vault 5 — Write back`
- `Report`

### Vault 1 — Verify install + load section

Same as Phase 1: resolve `<settings-root>`, read the settings through `settings-get`, as Phase 1 does, abort with *"Run `/lazy-wiki.install` first."* when the file or its `wiki` key is missing. Both keys are seeded by the install, so a section carrying them is the normal case — show each persisted value and let Enter keep it.

Outcome: `verified`.

### Vault 2 — Collect tag_axes

Context (print before asking):
- Where: /lazy-wiki.configure vault · Vault 2 — Collect tag_axes; target `lazy.settings.json[wiki].tag_axes`
- Found: current `tag_axes`: `<current tag_axes joined or "none">`; scopes narrowing to each: `<axis: ids, … or none>`
- Why asking: the closed classification vocabulary is the vault's editorial choice
- Answers: comma-separated slugs — replaces `wiki.tag_axes` in Vault 4 (`doc-kind` kept whatever is typed), every scope without a narrowing speaks the new set at once; Enter — kept; removing an axis triggers the confirmation below; re-asked on every vault run
AskUserQuestion: header "Vault tag axes", question "Tag axes — the closed vocabulary of classification dimensions for the whole vault (current: `<current tag_axes joined or "none">`; comma-separated, Enter to keep)?"; free text.

Split on commas, trim, discard empties, lowercase-normalise each slug. Keep `doc-kind`: it is the mandatory axis `/lazy-wiki.install` unions in, and dropping it here is undone by the next install run. Before writing a set that removes any other axis, name what it costs — every `wiki/<axis>/…` tag already carried by a node on that axis becomes unknown (the audit's `unknown-axis` finding), and every scope narrowing to it silently loses it — then ask whether to proceed.

Context (print before asking):
- Where: Vault 2 — Collect tag_axes; target `wiki.tag_axes`
- Found: axes to be removed `<axes>`; nodes carrying tags on them `<n>`; scopes narrowing to them `<ids or none>`
- Why asking: the write orphans existing classification — destructive, not derivable
- Answers: `proceed` — the reduced list is written in Vault 4, those tags surface as `unknown-axis` findings and the narrowing scopes lose the axis; `cancel` — the current list stays, nothing written; not persisted
AskUserQuestion: header "Remove axes", question "Write `wiki.tag_axes` without `<axes>`, orphaning `<n>` tagged nodes and the narrowing of scopes `<ids>`?", options `proceed` / `cancel` with the descriptions above.

An axis added here becomes available to every scope at once; nothing else has to be edited for a scope to use it, since a scope that declares no narrowing speaks the full vocabulary.

Outcome: `collected`.

### Vault 3 — Collect exclude

Context (print before asking):
- Where: Vault 3 — Collect exclude; target `lazy.settings.json[wiki].exclude`
- Found: current `exclude`: `<current exclude joined or "none">`
- Why asking: which files every scope must leave alone is project config
- Answers: comma-separated globs — replaces `wiki.exclude` in Vault 4 and is unioned into every scope's exclusions (`docs/structure.md` kept whatever is typed); blank — cleared down to that mandatory entry; Enter — kept; re-asked on every vault run
AskUserQuestion: header "Vault excludes", question "Exclude glob(s) no wiki scope may opt out of (current: `<current exclude joined or "none">`; comma-separated, blank to clear, Enter to keep)?"; free text.

Split on commas, trim, discard empties. Keep `docs/structure.md` — the project-structure map is a generated document with no frontmatter to defend itself, and without the entry the curator appends a `# See also` block to it. Do not add the `wiki.domains.output` tree: it is excluded structurally from the setting itself, and an entry here would go stale the moment the output directory moves.

Outcome: `collected`.

### Vault 4 — Collect language

The language wiki writers write in is GENUINE project config — it cannot be derived — so this step keeps its question, but read-first: a language already on record is never re-asked.

**Read first.** Inspect `wiki.language` in the section loaded in Vault 1. If it already carries a non-empty value, state outcome `language-on-record:<code>` and skip the question entirely. Only when the key is absent or empty do you ask.

The effective default is the repository-wide top-level `language`, and `en` below that — leaving `wiki.language` unset is the normal case, not a gap.

Context (print before asking):
- Where: /lazy-wiki.configure vault · Vault 4 — Collect language; target `lazy.settings.json[wiki].language`
- Found: `wiki.language` `<absent | empty>`; repo-wide `language`: `<value or "absent">`
- Why asking: whether the wiki diverges from the repo-wide language is genuine project config that cannot be derived
- Answers: `inherit` — nothing written, outcome `language-inherited`; `set-own` — the follow-up asks the code, written as `wiki.language` in Vault 5, outcome `language-set:<code>`; a value on record is never re-asked (`language-on-record:<code>`)
AskUserQuestion: header "Wiki language", question "Should the wiki write in a different language from the rest of this repo (repo-wide: `<value or "unset, floor en">`)? Pick `set-own` only when wiki notes diverge from everything else.", options `inherit` — leave `wiki.language` unset and follow the repo-wide key / `set-own` — record a language for the wiki alone.

On `set-own`, ask the code:

Context (print before asking):
- Where: Vault 4 — language code; target `wiki.language`
- Found: nothing on record (the operator just chose `set-own`)
- Why asking: the code itself is the config
- Answers: any ISO 639-1 code via "other" — written as `wiki.language` in Vault 5; never re-asked once on record
AskUserQuestion: header "Language code", question "ISO 639-1 code the wiki writes in (e.g. `ru`, `de`)?", free text via "other".

Outcome: `language-on-record:<code>`, `language-inherited`, or `language-set:<code>`.

### Vault 5 — Write back

Write the collected arrays with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set wiki --key 'tag_axes' --value '<array as JSON>' --cwd <settings-root>)` and `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set wiki --key 'exclude' --value '<array as JSON>' --cwd <settings-root>)`, and — only when Vault 4 collected a code (a step that resolved `inherit` writes no key at all) — `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set wiki --key 'language' --value '"<code>"' --cwd <settings-root>)`.

Outcome: `written`.

## Report

One line per task in the canonical list of the branch that ran, with its outcome word. Scope-branch summary line: `scope <id> <created|updated|removed>: paths=<count>, tag_axes=[<axes>], topics_index=<path>, review-skip=<on|off>, folder_note=<value held in the filter>`. Domains-branch summary line: `wiki.domains <created|updated>: code=<count>, dictionary=<path>, output=<path>, language=<code>`. Mirror-branch summary line: `scope <id> mirror <created|updated>: url=<url>, source_paths=<count>, exclude=<count>, mirror_path=<path>`. Terms-branch summary line: `terms scope <id> <created|updated|removed>: paths=<count>, dir=<path>, source_exclude=<count>, routine=<registered|re-registered|unregistered>, sweep=<queued|deferred|no-documents|failed|skipped>`. Structure-branch summary line: `structure <created|updated>: classes=<count>, exclude=<count>, routines=<registered|already-present>`. Vault-branch summary line: `wiki vault updated: tag_axes=[<axes>], exclude=<count>, language=<code | inherited>`.

## Failure modes

- **Phase 1 aborts: "run /lazy-wiki.install first"** — `lazy.settings.json` is absent or missing the `wiki` key → run `/lazy-wiki.install` then re-run this wizard.
- **Phase 2 re-asks on invalid id** — id doesn't match `^[a-z][a-z0-9_-]*$` → enter a valid slug (lowercase letters, digits, hyphens, underscores; must start with a letter).
- **Phase 3 re-asks on empty paths** — at least one path glob is required; blank input is not accepted.
- **Phase 5 offers no axes to pick from** — `wiki.tag_axes` is empty, so there is no vocabulary to narrow and the scope is written without one → run `/lazy-wiki.install` (it unions the mandatory `doc-kind` axis in) or `/lazy-wiki.configure vault` to declare the vocabulary, then re-run this wizard for the scope.
- **Phase 6 re-asks on blank topics_index** — a relative file path is required (the file need not exist yet).
- **Phase 9 reports `absent`** — `render-navigation-rule` found no `lazy-wiki.navigation.md` in either rules directory, so sessions get no coverage trigger → run `/lazy-wiki.install`, then re-run this wizard to fill the section.
- **A write-back step stops on a `settings-set` error** — `lazy.settings.json` could not be read as JSON, and the verb refuses to overwrite it → repair the file by hand, then re-run this wizard.
- **Mirror 1 aborts: "no scopes configured"** — the mirror block nests inside an existing scope → create the scope with `/lazy-wiki.configure` first, then re-run `/lazy-wiki.configure mirror`.
- **Terms 1 aborts: "the `terms` section is missing"** — `lazy.settings.json` predates the terms mechanism → run `/lazy-wiki.install`, then re-run `/lazy-wiki.configure terms`.
- **Terms 2 re-asks on an overlapping glob** — another terms scope already serves a document the new globs would match, and one document belongs to one dictionary → narrow the globs, or edit the colliding scope instead.
- **Terms 3 refuses to move the dictionary directory** — the documents link to the term files at their current path, so a move would break every link → move the files, the `dir` setting and the links together by hand, or keep the directory where it is.
- **Terms 5 stops the removal: a git repository lives inside the dictionary directory** — the directory holds a `.git` → remove it by hand after checking what that repository is, or answer `keep`.
- **Terms 7 reports `failed`** — the curator sweep could not be queued (core unreachable, daemon gate unreadable, a job refused) and no marker was written → fix the cause the error names, then run `terms-sweep --dispatch --mark --scope <id>` by hand and commit the marker it writes.
