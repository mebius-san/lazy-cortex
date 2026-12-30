---
name: lazy-wiki.audit
description: "Run when the operator asks to check the wiki's health, or when the wiki misbehaves — `/lazy-wiki.query` misses covered material or returns entries that no longer exist, See-also links point at moved nodes, the topic index disagrees with the disk, or documents and the terms dictionary use different words for one concept. Read-only: it reports and leaves the repairs to the operator."
allowed-tools: Read, Grep, Glob, Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" doctor *), Bash(date -u *), Bash(git rev-parse *), Bash(git ls-files *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Agent
---
# lazy-wiki.audit

Run the integrity audit over one wiki scope (or every configured scope) and present the findings grouped by severity. **The audit never repairs anything.** Findings the `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" doctor --apply` CLI can repair (rebuild the topic index — orphan-topic, index-desync, index-stale; rewrite See-also targets written against a non-canonical path base — see-also-path-base; drop broken See-also lines — broken-see-also; refresh stale glosses — stale-gloss; clear what a removed scope left in documents no scope covers and delete a topics index no scope owns — retired-node, retired-index, reported in a repo-level `retired` section of a whole run) are labelled `(fixable)` and the report names that command as their route; the scheduled `lazy-wiki.doctor-apply` routine runs the same command with `--commit`. All other findings carry a per-finding repair route naming the skill or command that owns it — including the mirror checks (a scope's `mirror` block vs the mirror directory, `paths` coverage of `mirror_path`, a stale source clone, local edits a sync would erase) and the dangling-`@`-prefix check that catches leftover pre-mirror cross-repo links. When `wiki.domains` is configured (or, without it, a domain routine is registered or code carries `Domain(…)` blocks with no dictionary to validate them), the audit also prints a repo-level `domains` section. When `terms.scopes` carries any scope, the run adds a `terms` section per scope: format and configuration judged here by reading, meaning findings dispatched to the terms curator in `report` mode.

Invocation: `/lazy-wiki.audit [<scope-id>]`

Prerequisites: `/lazy-wiki.install` has run and at least one `wiki.scopes` entry is configured.

This skill follows the shared audit contract at `plugins/claude/lazycortex-core/references/lazy-core.audit-contract.md`: the audit only reads, the severity vocabulary is `PASS` / `INFO` / `WARN` / `FAIL` and nothing else, every finding carries its own repair route in the same line, and no finding estimates what running that route would change.

Fix/waive orchestration over these findings belongs to `/lazy-core.doctor`, which delegates to this audit and drives whatever loop the operator wants; this skill only measures.

## Execution discipline (MANDATORY — read before any action)

This skill has 3 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Phase 1 — Run the audit`
   - `Phase 2 — Audit the terms scopes + the structure map`
   - `Phase 3 — Present findings`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means the step's logic ran AND an outcome word was produced. No-ops must emit an explicit outcome (`asserted`, `unchanged`, `clean`, …).
3. **Do not reach the Log step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.**
4. **The Log step is a structural verifier.** Its output MUST contain one line per task above.

## Phase 1 — Run the audit

Run the read-only audit — never pass `--apply`, in this phase or any other. The CLI's repair mode is the operator's to run, not this skill's.

`Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" doctor <scope-id>)` when the operator named a scope, or `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" doctor)` to audit every configured scope.

The command prints findings grouped per scope and severity (`FAIL` / `WARN` / `INFO`; a check that ran with nothing wrong is a `PASS`), tags each fixable finding `(fixable)`, and ends with a grand-total count. It exits 0 when the audit ran, with no scope configured too — then only the `retired` and `domains` sections can carry findings; a non-zero exit means the named scope id is unknown or an audit failed — surface that message to the operator and stop (do not proceed to later phases).

Outcome: `audited`.

## Phase 2 — Audit the terms scopes + the structure map

The terms dictionary has no audit verb of its own — this phase is the whole check. Resolve `<core-cli>`, the core plugin's `bin/lazycortex-core` file, with `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" core-cli)` (exit 1 with an `error:` line means core is not installed — stop and say so), then run the four calls below, each `--scope merged` (merged the runtime's way: local scalars replace tracked, arrays union). Each check names the call that feeds it:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get terms --scope merged)
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get routines --scope merged)
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get structure --scope merged)
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get wiki --scope merged)
```

- `terms` feeds the terms scopes (`dir`, `paths`, `legacy_file`, `link_exclude`, `source_exclude`).
- `routines` feeds the `lazy-wiki.terms-scan-<id>` routine and its `path_filter`, and the three `lazy-wiki.structure-scan*` routines and their `watch`.
- `structure` feeds `depth_profiles` and `exclude` (including `docs/structure.md` and `.memory/**`).
- `wiki` feeds the scope-self-nullified check (`paths`, `exclude_paths` of each `wiki.scopes` entry) and the repository-wide `wiki.exclude` check.

No `terms` section or an empty `scopes` map → state `no-terms-scopes` and move on; that is not a finding.

For each terms scope, run both halves. Nothing here writes.

**Format and configuration — judged here, by reading.** They are simple, but no program computes them. The dictionary is the scope's `dir`: one markdown file per term, the term on the file's `# ` title line, its definition below. List the term files with `Bash(git ls-files -- '<dir>/*.md')` and read their titles with `Grep` for `^# ` over `<dir>`.

- `config` `INFO` — the scope's `dir` names a directory that does not exist: report it as "the dictionary is empty: its directory appears with the first term". Git keeps no empty directory; nothing is to be repaired.
- `config` — the scope names no `dir` at all (the wiki code serves nothing from it); the scope still carries `legacy_file`, so its dictionary was never migrated from one file to a directory and the wiki code serves nothing from it — route: `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" terms-migrate --repo <repo-root>`, then commit what it changed (the verb commits nothing), or `/lazy-core.setup`, whose migration step runs the same verb and commits; two terms scopes' `paths` globs overlap (one document must belong to one dictionary); the scope's `lazy-wiki.terms-scan-<id>` routine is absent, or its `path_filter` no longer matches the scope's `paths`.
- `format` — a term file whose name is not the stem its title gives under the dictionary's file-name rule (the rule `/lazy-wiki.terms` spells out; links are built from the title, so such a file is never found by them); two term files whose names differ only in letter case (one of them is unreachable on a case-insensitive file system); a definition longer than three physical lines; a definition made of two paragraphs separated by a blank line — the migration writes one when it joins two terms that gave one file name, or when it carries over a long definition of the old dictionary, and either way the curator is to rewrite it into one definition.
- `legacy` — in a scope that names a `dir` and no `legacy_file`, a document still carries a `## Terms` heading outside a code fence (`Grep` for `^##\s+Terms\s*$`, case-insensitive, over the scope's `paths`). Its lines go once the curator has passed the document, so the route is one curator job for it: `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" terms-sweep --dispatch --repo <daemon checkout> <document path>`, run in the checkout where the daemon runs, because the queue of another checkout is never seen by the daemon; without a daemon, the same command in this checkout followed by `/lazy-runtime.tick --drain`. Never with `--mark`: the verb refuses a marker for a sweep limited to paths. A document whose frontmatter has `review_active: true` waits for its review to end, since the job leaves it untouched until then. Skip a document whose text belongs to someone else: one under a mirror tree, a folder note (a file named after its folder with no `spec_doc_type` in its frontmatter), one inside a dictionary directory or the generated domain tree, and one matching the scope's `link_exclude` (its text is kept verbatim). A document matching the scope's `source_exclude` that still carries the section is reported as `INFO` instead: no curator job ever takes it — the route is `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" terms-migrate --repo <repo-root>`, which removes such a section whole, whatever terms it names, then a commit of what it changed (the verb commits nothing).

**Meaning — dispatched, one per scope.** Send `lazy-wiki.terms-curator` in `report` mode with the `Agent` tool, naming the scope id, the dictionary directory, the scope's `paths`, and its `source_exclude` in the prompt. There is no job dir on this path. It returns `divergence`, `missing`, `duplicate`, and `dead` findings and writes nothing.

**Then the structure map.** One check here does run a CLI, and it is the only hard failure this section can raise.

**Watch filtering — FAIL, checked in code.** Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> structure-watch-config --check --repo "<repo-root>")
```

`<wiki-cli>` stands for this plugin's own `bin/lazycortex-wiki` file, "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" — Claude Code substitutes the variable with the root this skill's plugin was loaded from, so no lookup is needed. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> <verb>`: the file carries no exec bit and is not on `PATH`. The command derives the `path_filter` the three structure-scan routines must carry and compares it against what is registered, and also flags a routine still carrying the retired `group_globs` key or any `group` key. A non-zero exit means at least one routine watches something the map does not describe, or splits one tick's changes into several jobs where it should dispatch one job carrying every changed path. Report every entry of its `drift` object as `FAIL structure-watch-filter: <routine> <key> expected <expected>, found <actual>`, and name the fix by key — a `path_filter` drift is refreshed by re-running `/lazy-wiki.install` (its Step 8 reconciles that key on every registered structure-scan routine, and `lazy-core.autocheckup` applies the same repair unattended), a lingering `group_globs` / `group` key by the core `routine-migrate --apply` verb, and either by `/lazy-wiki.configure structure`, which re-registers the drifted routines whole.

This one is a FAIL and not a WARN because the cost is unbounded. A routine with no filtering dispatches expert jobs for trees the map never describes, and a routine grouped per file or per directory splits one tick into many jobs, each loading the settings and the map before it can answer that there was nothing to do; a single large refactor commit turns into hundreds of dispatches, which is how an account's whole budget goes in one evening. Every other finding in this section describes a map that is wrong. This one describes a map that is expensive to keep right, which is worse.

**A scope that excludes everything it covers — WARN.** For each entry of `wiki.scopes`, test whether every path its `paths` globs admit is also matched by one of its `exclude_paths` globs. A scope in that state is switched off: it indexes nothing, its declared `topics_index` is never built, and every session the navigation rule sends to that index finds nothing there. Report it as `WARN scope-self-nullified: <id> — every path <paths> admits is excluded by <glob>`. Say in the finding that removing the offending glob wakes a curator job for every file the scope then covers, so the repair is made deliberately rather than as a typo cleanup. Give no count: a finding states what is, not what a repair nobody has run would cost.

The rest of the section judges configuration and content, and writes nothing. From the `structure` call take the section; `depth_profiles` empty AND `docs/structure.md` absent → state `no-structure` and move on. Otherwise, two halves, nothing written:

- **Configuration — judged here.** `.memory/**` missing from the section's own `exclude` (an expert's memory note is a tracked file landed by its own commit, so the scan is woken by the runtime's own output; the git watch subtracts the tree in code as well, and the missing entry still means the curator would answer a job it should never have been given); `docs/structure.md` missing from the section's own `exclude` (the curator's commit would wake the scan in a loop); two `depth_profiles` classes' globs overlapping (first-by-key-order wins on a shared path — the precedence should be chosen, not discovered); any of the three routines `lazy-wiki.structure-scan` / `lazy-wiki.structure-scan-deletes` / `lazy-wiki.structure-scan-renames` absent, or carrying the wrong `watch` (`new_files` / `deleted_files` / `renamed_files` respectively — `changed_files` on the scan routine is the retired pre-v7 shape that queued one expert job per content edit); any of the three routines registered while `docs/structure.md` does not exist (every incremental dispatch fails `logical` until `/lazy-wiki.structure rebuild` creates the map); `docs/structure.md` missing from the repository-wide `wiki.exclude` while some wiki scope's `paths` cover it (the map has no frontmatter to defend itself, and the exclusion is the vault's, not any one scope's).
- **Map vs tree — dispatched.** Send `lazy-wiki.structure-curator` in `report` mode with the `Agent` tool, naming the map path and the `exclude` in the prompt; the curator takes every depth from `structure-resolve --all` itself. No job dir on this path. It returns `missing-dir`, `missing-file`, `dead-entry`, `divergence`, and `depth` findings and writes nothing. Skip the dispatch when `docs/structure.md` does not exist — report that single fact instead (the fix is `/lazy-wiki.structure rebuild`).

Outcome: `terms-audited` / `no-terms-scopes` plus `structure-audited` / `no-structure`.

## Phase 3 — Present findings

Summarise the captured output for the operator: the per-scope counts by severity — `PASS`, `INFO`, `WARN`, `FAIL`, and no other word — and a short list of the concrete findings (check name, node path, message). Every finding is one line carrying its own repair route, and a route shared by a whole class of findings is repeated on each of that class's lines rather than collected into a section of its own; the report ends with the findings and has no recommendations block. This skill runs none of the routes it names.

Call out which findings the CLI repairs for you (`orphan-topic`, `index-desync`, `index-stale`, `see-also-path-base`, `broken-see-also`, `stale-gloss` — route: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" doctor <scope-id> --apply)`; `retired-node`, `retired-index` — route: the same command without a scope id, which strips the curation and deletes the index; which rebuilds the index, rewrites the path-base See-also targets, drops the broken lines and refreshes the glosses, leaving the rewritten files uncommitted in the worktree; the scheduled `lazy-wiki.doctor-apply` routine runs the same command with `--commit`) versus which need a hand repair (`dangling-at-prefix`, `missing-summary`, `unknown-axis`, `dup-branch`, `broken-wiki-block`, `scope-overlap`, the mirror checks `mirror-clone-orphaned`, `mirror-dir-missing`, `mirror-paths-uncovered`, `mirror-stale-fetch`, `mirror-local-edit`, `mirror-unreadable`, and every check in the `domains` section: `domain-blocks-unvalidated`, `domain-dictionary-missing`, `domain-doc-unknown`, `domain-gloss-missing`, `domain-group-unknown`, `domain-hash-stale`, `domain-output-in-scope`, `domain-routine-mismatch`, `domain-tag-axis-unknown`). For a `dangling-at-prefix` finding, name the repair route: rewrite the link to the mirrored node's local path (when a mirror scope covers the target) or drop the line. For the mirror findings: register or remove the scope's `mirror` block via `/lazy-wiki.configure mirror` (`mirror-clone-orphaned`), run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" mirror-sync <scope-id>)` by hand or wait for the `lazy-wiki.mirror-sync` routine (`mirror-dir-missing`, `mirror-stale-fetch`, `mirror-local-edit` — local edits are overwritten by that sync, so salvage them first), add `<mirror_path>/**` to the scope's `paths` (`mirror-paths-uncovered`), fix the encoding or the permissions of the file the finding names, or re-fetch the clone when the finding says the source listing failed (`mirror-unreadable` — the sync skips that file and deletes nothing until it is readable again). For the domain findings, name the repair route — two of them carry a second route the operator is more likely to want:

- `domain-group-unknown` — edit the dictionary by hand to add the group, **or** run `/lazy-wiki.knowledge-sweep`, which grows the dictionary with the operator and refiles the blocks under the groups it accepts. The sweep is the route whenever several groups are reported at once or the blocks are parked under `Domain(unfiled):`.
- `domain-dictionary-missing` — seed an empty skeleton via `/lazy-wiki.configure domains`, **or** run `/lazy-wiki.knowledge-sweep`, which builds a populated dictionary from the code's own domain vocabulary. The sweep is the route for a repo whose code already carries domain knowledge; the skeleton is for a repo starting from nothing.
- `domain-blocks-unvalidated` — code carries `Domain(…)` blocks, in any language an enabled language plugin reads, and no dictionary exists to validate their groups; the finding counts the blocks and the files. With `wiki.domains` configured it stands beside `domain-dictionary-missing`: run `/lazy-wiki.knowledge-sweep`, which builds the dictionary from those blocks. Without `wiki.domains` it is the only domain finding an unconfigured repo can get besides a leftover routine: run `/lazy-wiki.configure domains` first, then `/lazy-wiki.knowledge-sweep`. A repo whose code files no knowledge yet never gets it.
- `domain-doc-unknown` — edit the dictionary (a group renamed there strands its old doc). A markdown doc under the output tree whose group the dictionary no longer lists is dropped by the next `/lazy-wiki.domain-sync` or domain routine and reported there as an unlisted removal; anything else under the tree (a non-markdown file, a hand-added directory) stays until the operator removes it.
- `domain-gloss-missing` — add the group's one-line gloss under its `## <group>` heading in the dictionary; without it the index line stays bare and the writer has only the blocks to synthesise the overview from.
- `domain-hash-stale` — run `/lazy-wiki.domain-sync` or wait for the routine.
- `domain-output-in-scope` — a wiki scope's globs reach the domain output tree, which is excluded from every scope structurally (the exclusion is derived from `wiki.domains.output`, not declared anywhere). No file is contested and no curator ever touches the tree; what the finding reports is a glob that claims more than the scope covers. Narrow the scope's `paths` via `/lazy-wiki.configure` so the coverage says what it actually is — there is nothing to exclude, and handing the tree to the wiki is not an option the settings offer.
- `domain-routine-mismatch` — re-run `/lazy-wiki.install`.
- `domain-tag-axis-unknown` — a generated domain doc carries a `wiki/<axis>/...` tag whose axis is not in `wiki.tag_axes`; the finding names the axis and the carrying doc. Either register the axis via `/lazy-wiki.configure` when the vault means to use it, or fix the writer's tagging so it stops minting one — the doc itself is regenerated, so hand-editing its tags is never the repair.

Then the terms findings from Phase 2. Which side of a finding is right is always the operator's decision, and this audit writes neither the dictionary nor the document; once they have decided a `divergence` in the dictionary's favour, one CLI verb performs that half mechanically (below), and every other repair is a hand edit. Two things are never edited whichever repair the operator picks, so say so with the finding: a document whose frontmatter has `review_active: true` (an edit from outside the job counts against the open review round) and anything under an upstream mirror tree (editing a mirror breaks the drift detection it exists for).

- `divergence` — the document and the dictionary name one concept with different words → rename in the document, or widen/rename the term; report both sides (the word the document uses, the term the dictionary carries) so the operator can pick, and never pick for them. Once they have picked the dictionary's side, `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" terms-apply <document> --from "<the document's word>" --to "<the dictionary's term>")` performs that substitution — whole-word, in prose only, leaving frontmatter, code fences, inline code, link targets and the `# See also` block alone, and refusing outright on a document under an open review round or inside a mirror tree. Name the command with the finding; never run it — the direction is the operator's to give, and this audit writes nothing. The other side of the decision (rename or widen the term) stays a hand edit of the term file, and a renamed file takes the links pointing at it along by hand.
- `missing` — the document introduces a project entity the dictionary does not carry → add the term file.
- `duplicate` — two terms describe one concept → merge them, keeping the name the corpus actually uses, and point the links of the dropped one at the kept one.
- `dead` — no document links to the term or uses its word → delete its term file, or leave it when the concept is real and simply unwritten yet.
- `format` — rename the term file to the stem its title gives, keep one of two files that differ only in case, or rewrite the definition into one of at most three lines; a hand edit of the term file.
- `config` — fix the scope through `/lazy-wiki.configure terms`; a missing or diverged routine is that wizard's job too. A scope still carrying `legacy_file` takes the `terms-migrate` route its finding names.
- `legacy` — the `terms-sweep` route its finding names, in the daemon's checkout; the `INFO` line for a document excluded as a term source names a hand edit.

And the structure findings, with per-finding routes:

- `missing-dir` / `missing-file` / `dead-entry` / `divergence` / `depth` — run `/lazy-wiki.structure rebuild` for a wholesale resync, or fix the single entry by hand in `docs/structure.md`; a lone finding rarely earns a full rebuild.
- structure `config` — fix through `/lazy-wiki.configure structure` (profiles, exclude, routines); a map left reachable by the wiki is fixed once for the whole vault by putting `docs/structure.md` back into `wiki.exclude` via `/lazy-wiki.configure vault`, not scope by scope.

If neither phase found anything, report "scope clean".

Outcome: `presented` or `clean`.

## Report

One line per task in the canonical list, with its outcome word. A missing line is a bug.

## Failure modes

- **`/lazy-wiki.audit` reports "unknown scope '<id>'"** — the scope id is not in `lazy.settings.json[wiki.scopes]` → run `/lazy-wiki.configure` to create it, or re-invoke with a known id.
- **`/lazy-wiki.audit` reports `domain-output-in-scope`** — a scope's `paths` glob reaches the generated domain-spec tree; the tree is excluded from every scope structurally, so the glob claims nothing there and no file has two writers → narrow the glob via `/lazy-wiki.configure` so the scope's coverage matches what it curates.
