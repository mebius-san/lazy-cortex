---
name: lazy-wiki.structure
description: "Use when an agent doing research (an architect deciding where a new file belongs, any expert asking 'where does X live in this repo') needs the project's structure map, or when the operator asks to resync `docs/structure.md` after files moved. `query [<path>]` returns just the slice under `<path>`; `rebuild` rewrites the map."
research: true
allowed-tools: Read, Write, Edit, Glob, Grep, Agent, AskUserQuestion, Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(git ls-files *), Bash(git add -N *), Bash(git commit *), Bash(git rev-parse *), Bash(ls *), Bash(mkdir -p *), Bash(date -u *)
---
# lazy-wiki.structure

One file per repository, `docs/structure.md` — a compact map of what lives where and where new work belongs, written for a model to read, not for a human to browse. Incremental upkeep belongs to the `lazy-wiki.structure-scan*` routines dispatching the `lazy-wiki.structure-curator` expert (wired by `/lazy-wiki.configure structure`); this skill's `rebuild` mode is the wholesale resync for the initial build, a map that drifted before the routines existed, or a hand edit that bypassed them. Query the map through this skill rather than reading the file directly — it can be large, and a caller only ever needs one slice of it.

## Execution discipline (MANDATORY — read before any action)

This skill has 4 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Phase 1 — Load structure config`
   - `Phase 2 — Resolve mode and target`
   - `Phase 3 — Rebuild the map`
   - `Phase 4 — Answer a query`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means the step's logic ran AND an outcome word was produced. The phase that does not match the resolved mode is marked `skipped` with outcome `skipped-per-mode` — not left `pending`.
3. **Do not reach the Log step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.**
4. **The Log step is a structural verifier.** Its output MUST contain one line per task above.

## Phase 1 — Load structure config

Resolve `<settings-root>`, the directory whose settings configure the map, via `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/wiki_locator.py" settings-root)` — the nearest directory holding `.claude/lazy.settings.json` from the working directory upward within its checkout, the checkout's root when none is nearer.

Resolve `<core-cli>`, the core plugin's `bin/lazycortex-core` file, with `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" core-cli --repo <settings-root>)` (exit 1 with an `error:` line means core is not installed — stop and say so), then run `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get structure --scope merged --cwd <settings-root>)` (local scalars override tracked, arrays union). It prints the `structure` section: `depth_profiles` (map of class name → `{paths: [<glob>, ...], depth: "file"|"dir"|"brief"}`) and `exclude` (array of glob strings never described).

If the `structure` key is absent entirely, abort: *"No `structure` section — run `/lazy-wiki.install` first."* An absent or empty `depth_profiles` is valid, not an error: every directory resolves to `unclassified` until `/lazy-wiki.configure structure` populates the classes.

Resolve the language the map's own prose is written in, once, here: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" resolve-language --repo <settings-root>)`. Carry the returned code into every `Agent(subagent_type: "Explore", …)` fan-out prompt of Phase 3 step 4 as `language=<code>` — a dispatched subagent cannot read the settings for itself — and write the directory and file descriptions you compose yourself in it. Directory names, file names, and glob patterns stay verbatim.

Outcome: `loaded` or `no-section`.

## Phase 2 — Resolve mode and target

Parse the invocation: `/lazy-wiki.structure rebuild` or `/lazy-wiki.structure query [<path>]`. `<path>` is a repo-relative directory (or file) path; omitted means "top-level only" — the root-level bullets of the map, not the whole tree.

Neither keyword given → ask.

Context (print before asking):
- Where: /lazy-wiki.structure · Phase 2 — Resolve mode and target; target `docs/structure.md`
- Found: the invocation carried no mode; map `<present|absent>`; `depth_profiles` classes on record `<n>`
- Why asking: the mode is the caller's intent, and `rebuild` rewrites and commits a tracked file
- Answers: `rebuild` — Phase 3 walks the tracked tree, rewrites `docs/structure.md`, commits it; `query` — Phase 4 returns one slice and writes nothing, then asks for the path; not persisted, asked on every mode-less invocation
AskUserQuestion: header "Structure mode", question "Rebuild the structure map `docs/structure.md` from the tracked tree, or query a slice of it?", options `rebuild` / `query` with those descriptions. On `query`, follow up — header "Query path", question "Repo-relative path to slice out of `docs/structure.md` (blank for the top level)?", free text (blank allowed).

Outcome: `resolved: <rebuild|query>`.

## Phase 3 — Rebuild the map

**mode=rebuild only.** If the resolved mode is `query`, mark this task `skipped` with outcome `skipped-per-mode` and proceed to Phase 4.

1. Enumerate the tracked tree: `Bash(git ls-files)`. Drop every path matching a glob in `exclude` (this always includes `docs/structure.md` itself — describing the map inside the map is meaningless).
2. Take every directory's depth from `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" structure-resolve --all --repo <settings-root>)`. It prints `{"paths": [{"path", "depth"}], "map_present"}`, one entry per directory the map describes, with exclusions already applied; a non-zero exit is reported and the rebuild stops. The class rule lives once, in that verb, so a rebuild and the curator's incremental entries cannot disagree on a depth. `unclassified` is a distinct case, not a `dir`-depth class (step 3 below).
3. Describe by depth:
   - **`file`** — one entry for the directory (its one-line role) plus one nested entry per **load-bearing** file underneath (entry point, registry, contract, a config whose semantics aren't obvious from its name) — judge "load-bearing" yourself, do not enumerate every file.
   - **`dir`** — one line for the directory, one to two sentences, no per-file lines.
   - **`unclassified`** — the directory line itself renders exactly like `dir` (one line, one to two sentences), but individual FILES underneath still get a per-file line by the SAME load-bearing judgment `file` depth uses — an unclassified directory is not exempt from surfacing its own entry points and registries just because nobody assigned it a class.
   - **`brief`** — one line for the directory, half a sentence (e.g. `tests for `<module>``), nothing else.
   Source the description from what the content already says — a module docstring, a `description:` frontmatter key, a file header, a directory's own README — before writing anything from scratch.
4. **Fan-out on a large tree.** When more than roughly 12 top-level tracked directories exist, split them into batches of at most 4 and dispatch one `Agent(subagent_type: "Explore", mode: "dontAsk", ...)` per directory in a batch, in a single message per batch (never more than 4 concurrent dispatches — `lazy-core.skill-writing § 5`). Each agent reads only its assigned subtree, is handed the depths the verb returned for it and `language=<code>` from Phase 1, and returns the markdown lines for it per step 3's shape — nothing else enters this session's context. Splice the returned blocks together, sorted by path. A small tree (≤ 12 top-level directories) is walked directly, no fan-out.
5. Assemble the entries into one nested markdown list in exactly the entry form, nesting and sibling order `structure-apply` places an entry in, so an incremental curate and a rebuild agree on every line, and `Write` it to `docs/structure.md`. No frontmatter, no generated-index preamble: the file is markdown, self-explanatory, nothing else.
6. Commit: if `docs/structure.md` did not exist before this run, `Bash(git add -N docs/structure.md)` first (new-file registration, per `lazy-core.git` — never a plain `git add`); then `Bash(git commit -m "docs(structure): rebuild project structure map" -- docs/structure.md)`.

Outcome: `rebuilt: <directory-count> directories` or `skipped-per-mode`.

## Phase 4 — Answer a query

**mode=query only.** If the resolved mode is `rebuild`, mark this task `skipped` with outcome `skipped-per-mode` and proceed to Logging.

`Bash(ls -d docs/structure.md)` — present when the command lists it; absent when it fails with "No such file or directory" → answer *"No structure map yet — run `/lazy-wiki.structure rebuild` first."* and stop here (outcome `no-map`).

Empty `<path>` (top-level query) → `Read` only the first, unindented level of bullets — the directories directly under the repo root — and return that list. Never read the whole file.

Non-empty `<path>` → escape it for `Grep` (`[ ] ( ) { } * + ? | ^ $ \ .` each need a backslash before substitution — `Grep` has no fixed-string mode) and locate the bullet whose path matches. `Grep` for that line plus every following line indented deeper than it (`-A`, stop at the first line back at the same or shallower indentation — the block belongs to that directory and everything nested under it). No match → *"`<path>` is not in the map — it may be new, excluded, or the map is stale; run `/lazy-wiki.structure rebuild`."*, not an error.

Return only the matched slice to the caller. Never paste the full `docs/structure.md` into the response or into this session's context.

Outcome: `answered: <path-or-top-level>` or `no-match` or `no-map`.

## Rules for the caller of a query

- The map says where a kind of thing belongs: place new work there.
- The map offers two plausible homes: name the choice and the reason in the document you write.
- The map's entry contradicts what is on disk: trust the disk, and write nothing about the stale entry; the curator and `rebuild` own the repair.
- The answer is `no-map`, or no `structure` section, and the caller is an expert job or a subagent: ground the same answer by reading the tree (`Glob` the relevant subtree, `Read` its entry points) and write nothing about the missing map in the document.
- The caller wants the whole map: query the top level, then a slice; never `Read` `docs/structure.md` whole.
- The caller is not this skill's `rebuild` mode or the structure curator: never write to `docs/structure.md`, not to enter a file about to be created and not to fix a stale entry.

## Report

One line per task in the canonical list, with its outcome word.

## Failure modes

- **Aborts: "No `structure` section"** — `lazy.settings.json` has no `structure` key → run `/lazy-wiki.install`, then re-run.
- **Query reports "No structure map yet"** — `docs/structure.md` was never built → run `/lazy-wiki.structure rebuild`.
- **Query reports "`<path>` is not in the map"** — the path is new, `exclude`d, or the map predates it → run `/lazy-wiki.structure rebuild` to resync, or check `exclude` in `lazy.settings.json[structure]`.
