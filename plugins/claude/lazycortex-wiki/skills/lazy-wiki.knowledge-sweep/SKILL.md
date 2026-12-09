---
name: lazy-wiki.knowledge-sweep
description: "Run when the operator asks to update or grow the domain-groups dictionary — 'add these groups', 'the dictionary is missing half our domains', 'file the unfiled blocks' — when parked `Domain(unfiled):` findings have piled up, or to backfill a repo that just adopted domain markers, in any language. Pick it over a language plugin's domain-writer agent when the dictionary itself must change, not one block."
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, Agent
user-invocable: true
---
# Knowledge sweep — backfill domain and contract markers

Sweeps the code the domain tooling reads, whatever language each file is written in, so existing code catches up with the knowledge-marker discipline: domain mechanics get `Domain(<group>):` blocks, caller-visible guarantees on public and protected members get `Contract:` blocks. The blocks themselves are written by the domain-writer and contract-writer agents of the language plugin that owns each file; this skill owns the dictionary, the scope, the refiling of headers and the commit. It builds the domain-groups dictionary first when the repo has none. Prerequisite: `wiki.domains` is configured (`/lazy-wiki.configure domains`) and at least one language plugin is enabled for the code its globs name.

## Execution discipline (MANDATORY — read before any action)

This skill has 8 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Resolve dictionary`
   - `Step 2 — Grow the dictionary from parked knowledge`
   - `Step 3 — Enumerate files`
   - `Step 4 — Dispatch writers`
   - `Step 5 — Consolidate the dictionary`
   - `Step 6 — Consolidate the contracts`
   - `Step 7 — Verify`
   - `Step 8 — Commit`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means the step's logic ran AND emitted a one-word outcome. A step the run skips must be marked explicitly with the outcome that justified the skip (`no-files`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly skipped with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 1 — Resolve dictionary

Before any edit, resolve the dictionary, the sweep scope and the pre-run snapshot in one call — pass the explicit paths the operator gave the skill, none otherwise:

```bash
"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" knowledge-sweep scope [<path>...]
```

It prints one JSON line: `dictionary` (the path every later step and dispatch uses), `dictionary_exists`, `files` and `source` (the scope Step 3 reports), and `snapshot`. The snapshot records which scope files and dictionary were already dirty, so Step 8 never commits the operator's own edits. Every later verb reads the scope and the dictionary from it.

Read the dictionary when it exists; note its absence when it does not. Either way Step 2 is what fills it — starting from the existing groups, or from nothing.

Outcome: `dictionary-read` or `dictionary-absent`.

## Step 2 — Grow the dictionary from parked knowledge

Always runs. `Domain(unfiled):` blocks accumulate because no listed group fit, and they keep surfacing as checker findings until the dictionary grows to hold them. Walking straight to the writers with an unchanged dictionary would re-park every one of them.

1. **Collect.** "The sources" everywhere in this step means the scope Step 1 resolved, so the candidate groups describe the code the sweep will actually mark. Run `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" knowledge-sweep inventory`: its `unfiled` list carries every parked block with its file, line, title and body. Also read the sources' subject-area vocabulary — module, package and directory names, recurring domain nouns in documentation comments — so a repo with no markers yet still yields candidates.
2. **Read what the inventory could not learn.** The same answer lists two kinds of file whose blocks are NOT in `blocks`, and neither is ever treated as holding none:
   - `unanswered` — no language plugin answered for the file (`reason` says why; `groups` lists the groups its raw text still names, or is null when nothing can be known). Report each one to the operator with its reason. When the reason is that no enabled language plugin claims the file, the route is enabling a language plugin for that kind of file; the sweep neither marks nor refiles it.
   - `not_refilable` — the file's language plugin read it but could not parse it (`headers` counts the block headers it still made out). Report each one; the file is refiled only after it parses again.
3. **Cluster.** Group the parked blocks by the subject area they describe, not by file, module or language. Each cluster is one candidate group: a dot-hierarchy name, a one-line gloss, and the parked blocks it would absorb.
4. **Settle the cut.** Do not ask. Take the finest cut the clusters justify: one group per subject a reader would open separately, and no group merged with another merely to keep the count down. Blocks that share a subject share a group even when they sit in different packages or languages; blocks that do not, do not. Report the cut you settled on, with the blocks under each group, so the operator can overrule a name or a boundary afterwards. A cluster too thin or too ambiguous to name honestly stays parked, and the report says which and why.
5. **Write.** Write every accepted group with `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" knowledge-sweep dictionary-apply <ops.json>`, the ops file holding `{"add": [{"group": "<group>", "gloss": "<gloss>"}]}`; the verb owns the entry format and creates the file when Step 1 reported `dictionary-absent`. A `refused` result names the broken name in `reason` — fix the name and re-run.
6. **Reconcile unknown groups.** A block can carry a group that is simply not in the dictionary — a typo, or a name invented at the keyboard. Re-run the `inventory` verb after the write: its `unknown_groups` map lists every `Domain(<group>):` whose group is neither `unfiled` nor listed in the dictionary as it now stands. Settle each one yourself: add it with `dictionary-apply` when the name is sound under the naming law, or rename it into the listed group it duplicates — carried into Step 4 as a `rename=<old>-><new>` instruction. Report every add and every rename so the operator can overrule it.

An ops or plan file for a verb is written with `Write` to the session's scratch directory, outside the worktree, and passed by path.

The dictionary is the operator's registry, so every name this step writes is reported back in full and stays theirs to overrule. When nothing is parked and no candidate survives, the dictionary is left untouched.

Outcome: `<N>-groups-added`, `<K>-groups-renamed`, `dictionary-unchanged`, or `nothing-parked`.

## Step 3 — Enumerate files

The scope is the `files` list Step 1's `scope` call printed: the tracked files the `wiki.domains.code` globs match — exactly the files the domain scan reads — narrowed to the explicit paths when the operator named any. No language's own exclusion list applies.

Report its `source` (`explicit` or `domains-globs`) — the operator has to know whether a file missing from the sweep simply lies outside the configured globs.

Then learn which language plugin owns each file. Resolve `<core-cli>`, the core plugin's `bin/lazycortex-core` file, once: `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" core-cli` prints its path. Then `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> language-providers --cwd <repo-root>` lists every enabled language plugin with the file extensions it claims; a file belongs to the plugin claiming the longest extension its name ends with. A file no plugin claims is one of Step 2's `unanswered` files and gets no writer.

Empty scope → outcome `no-files`; mark Steps 4 through 8 skipped with that same outcome and go to the Report.

Outcome: `<N>-files-enumerated-<explicit|domains-globs>`.

## Step 4 — Dispatch writers

For each file that has a language plugin, dispatch that plugin's two writer agents, found as `<core-plugin-root>/references/lazy-core.language-provider-contract.md` § 2.7 names them (read that clause; `<core-plugin-root>` is the directory two levels above `<core-cli>`): the plugin's domain writer (domain mechanics; validates groups against the dictionary, parks unmatched knowledge under `Domain(unfiled):`, refiles existing `unfiled` blocks when the dictionary now has a fitting group) and its contract writer (caller-visible guarantees on public and protected members only — never propose a contract for a private helper, and never pass one to the writer as a target). Batch dispatches — up to 4 parallel agents, the domain writer and the contract writer for the same file never concurrently (both edit it).

- A language plugin that ships no such agent has no writer, as § 2.7 states: its files stay unmarked — report the plugin and its files, never substitute another language's agent, and go on.
- Files listed under `unanswered` or `not_refilable` get no dispatch.

The agents read their language's canon and the dictionary themselves on every dispatch, so the prompt carries only what they cannot resolve alone:

- **Every dispatch** — the file path and `dictionary=<the dictionary path Step 1's scope call printed>`; the resolved path wins over the agent's conventional fallback.
- **Every domain-writer dispatch** — `refile=true`, which is what licenses the agent to re-pick a group for the file's already-parked blocks against the grown dictionary and rewrite their header lines. Without the token it only ever writes new blocks and Step 2's growth reaches nothing that is already parked.
- **Renames accepted in Step 2** — one `rename=<old>-><new>` token per renamed group, on the domain-writer dispatch for each file that uses it.

A file where an agent finds nothing to mark is a legitimate no-op.

Outcome: `<N>-files-swept`.

## Step 5 — Consolidate the dictionary

Always runs when Step 4 wrote anything. Each writer saw one file or one package and proposed a group from it; nobody saw the corpus. Divergence that no single dispatch could notice lives only at this scale, and it is the operator's dictionary that inherits it.

Collect every block and group from a fresh `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" knowledge-sweep inventory` — each block's file, line, title and group, plus the listed groups. Do not re-read the code: this step judges the set of groups, never the knowledge inside a block.

Then put the corpus through five checks, in order:

1. **Synonyms** — two candidates naming one subject (`geo.grid` against `geo.grids`, `routing` against `network.routing`) collapse into one name.
2. **Overloaded groups** — a group whose blocks split into two unrelated subjects is cut in two. Judge by what the block titles say, not by how many there are.
3. **Thin groups** — a group holding a single block is folded into its nearest neighbour, unless the subject is genuinely separate and the operator says to keep it.
4. **Naming law** — every surviving name is re-checked: drawn from the vocabulary the code itself uses and not colliding with a word the codebase spends on another subject, at least two dot-separated segments, the first naming the subject area and the second the topic inside it, plus whatever the dictionary's own prose adds — reserved prefixes, singular against plural. A single-segment name is always a defect at this step, never a style choice: it names an area with no topic, or a topic with no area. Candidates from independent dispatches routinely disagree on depth; settle it here.
5. **Glosses** — each surviving group's one-line gloss is rewritten to match what it actually ended up holding.

Do not ask. Settle the consolidated cut yourself and apply it, then report it in full — every surviving group, its gloss, and the blocks under it — so the operator can overrule a name or a boundary against a finished result. Keep the cut fine: consolidation removes divergence between independently proposed names, it does not merge subjects that a reader would look up separately.

On that cut, write the groups with `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" knowledge-sweep dictionary-apply <ops.json>` (`add`, `rename`, `remove`, `gloss`), then refile with `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" knowledge-sweep refile-headers <plan.json>`, the plan holding `{"renames": {"<old>": "<new>"}, "assign": [{"path": "<file>", "line": <n>, "group": "<group>"}]}` — `renames` for a whole group that moved, `assign` for the blocks of a group that was cut in two. The verb rewrites only the group name inside each header, in any language, and writes nothing at all when one header is refused. Its answer lists under `unanswered` and `not_refilable` the scope files it left alone: a renamed group one of them still names stays under its old name there, so report those files with the rename. A non-empty `leftover_originals` lists put-aside copies of the files' previous content the verb could not delete after the refile landed: the refile succeeded, the files are untracked leftovers outside the scope and Step 8 never commits them — show the operator every path and tell them these files can be deleted. A block whose body must change goes to its language plugin's domain writer as an ordinary dispatch naming that block explicitly — never `refile=true`, which leaves a body untouched.

Outcome: `<N>-groups-final`, `<M>-blocks-refiled`, or `nothing-written` when Step 4 produced no blocks.

## Step 6 — Consolidate the contracts

Always runs when Step 4's contract half wrote anything. Each contract writer saw one file and judged its guarantees in isolation; the defects that survive that view — divergent phrasings of one guarantee, blocks a sibling already carries, blocks the canon excludes — live only at corpus scale.

Collect every `Contract:` block from a fresh `inventory` call (blocks of kind `contract`, with file, line and guarantee text) — the ones the sweep wrote plus the pre-existing blocks of the same classes for parity reference. Judge the set of guarantees, never re-derive them from the code: a writer already verified each block against its implementation. The one lookup this step does make is the audience check below — who overrides or calls a block's owner is a fact of the tree, not of the block.

Then put the corpus through three checks, in order:

1. **Canon exclusions** — a block its language's comment canon rejects (presentation details such as exact message text or output formatting, signature-obvious facts, implementation details) is removed together with the documentation line it backs.
2. **Sibling parity** — one guarantee stated across sibling classes converges to one phrasing, and moves to the base class when the base is what enforces it.
3. **Redundancy** — two blocks carrying one guarantee are folded ONLY when they address the same consumer. Audiences differ by surface: a public method speaks to external callers, a protected hook to the subclasses that override or call it, a base class to every subclasser, and a private helper carries no block at all. Before folding anything, grep for overrides and callers of the candidate copy's owner: a block on a hook that any subclass overrides, or on a surface with its own readers, stays even when its text matches another block word for word. Fold only a copy whose readers already read the surviving block.

Do not ask. Settle the cut yourself and apply it, then report it in full — every removed and reworded block with its file and symbol — so the operator can overrule against a finished result. Removal or rewording of a block is a contract edit: dispatch the owning language plugin's contract writer per affected file with the explicit list of blocks to remove or rewrite — the settled cut is the approval the canon's treatment rules require. A pure wording alignment that changes no guarantee may be applied directly in one pass.

Outcome: `<N>-blocks-removed, <M>-blocks-reworded`, or `contracts-consistent`, or `nothing-written` when Step 4's contract half produced no blocks.

## Step 7 — Verify

Run the check gate of every language the sweep touched, over the touched files: the command that language plugin's installed rule names for checking code (a project override wins when configured: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get <lang> --key check_cmd --scope merged --cwd <repo-root>` prints it, `<lang>` being the language's settings section and `null` meaning no override). Writers verify their own edits per dispatch, Step 5's `refile-headers` rewrote only header lines, and Step 6's edits were re-checked by their own dispatches, so this pass catches only cross-file fallout. Fix regressions the sweep itself introduced; anything that was there before is reported, not fixed.

Outcome: `verified-clean`, `<N>-issues-remain`, or `gate-absent` when a touched language ships no gate to run.

## Step 8 — Commit

```bash
"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" knowledge-sweep commit
```

The verb commits, under the operator identity, the scope files and the dictionary the run changed against Step 1's snapshot; it prints `status`, `sha`, `paths`, `held` and `reason`.

- `committed` — the commit is what wakes the domain-spec generation routine in repos that run one: group hashes changed, the affected docs regenerate. On a checkout without a daemon, tell the operator to run `/lazy-wiki.domain-sync` next.
- `commit-skipped` — git is mid-merge, rebase, cherry-pick or revert; report `paths` instead.
- `noop` — nothing the run changed is left to commit; report it as an information line.
- `refused` — the step fails with `reason`.

A non-empty `held` lists files the operator already had dirty before the run and the run changed too; they stay out of the commit, and the report lists them under `held` with the instruction to commit them by hand. In a repository with no commit yet every existing file counts as dirty before the run, so only the files the sweep created are committed and the marked sources are listed under `held`.

Outcome: `committed`, `commit-skipped`, `noop`, or `refused-<reason>`.

## Report

One line per task in the canonical list above, each with its outcome word. A missing line is a bug. Under the lines, list every `unanswered` and `not_refilable` file with its reason, and every language plugin that ships no writer agent.

## Failure modes

- **Step 1 answers `refused` with `domains_unconfigured`** — the settings carry no `wiki.domains` section, or it lists no code glob, so there is no scope to sweep → run `/lazy-wiki.configure domains`, then start again.
- **A verb answers `refused` with `provider_failed`** — a language plugin's call failed as a whole, or the enabled language plugins could not be listed; the answer names the plugin and its error → fix that plugin (its own audit skill says what is wrong) and re-run the verb. Nothing was written.
- **A verb answers `refused` with a `reason` of its own** — `dictionary-apply`: `reserved_group`, `single_segment`, `invalid_name`, `duplicate_group`, `unknown_group`, `invalid_gloss`; `refile-headers`: `unlisted_group`, `reserved_group`, `no_domain_header`, `conflicting_assign`, `file_changed` (a header's line no longer holds the header the verb read), `unaddressable_header` (a header's line holds several `Domain(…):` forms or a stray carriage return, so it cannot be told by its line). Nothing was written; `refile-headers` lists every refused header under `refused` → correct the ops or plan, or the file, and re-run.
- **A verb answers `refused` with `no_snapshot`** — Step 1's `scope` call did not run in this checkout, or Step 8 already consumed the snapshot → re-run from Step 1.
- **`refile-headers` answers `refused` with `file_unwritable`** — the file system refused a write; `detail` names the file. The new contents are staged before any file changes, so a full disk changes nothing. When the failure came later, the answer lists under `restored` the files put back to their original content, under `left_rewritten` every file that could not be put back, and under `missing` every file that no longer exists → first of all, for each `missing` entry: the file at `path` is gone and its content is kept in the file `original` names — tell the operator both paths and the entry's `error` and have them move `original` back to `path` before anything else is done; never do it for them. With `missing` and `left_rewritten` both empty nothing changed: fix the cause and re-run the verb. For each `left_rewritten` entry the file at `path` holds the new header and its original content is kept in the file `original` names: tell the operator both paths and the entry's `error`, and have them move `original` over `path` (or delete `original` to keep the rewrite) before the verb is re-run — never do it for them, and never run Step 8 while a `missing` or `left_rewritten` entry is unresolved.
- **A verb answers `refused` with `dictionary_unreadable`, `dictionary_unwritable`, `snapshot_unwritable`, `git_unavailable` or `os_error`** — the file system or git refused the operation named in `detail`; nothing was written → fix the cause `detail` names and re-run the verb.
- **Step 8 answers `refused` with `staged_content`** — the index holds staged content, which belongs to the operator → they commit or unstage it, then Step 8 re-runs `commit`.
- **Step 2 proposes no candidate groups** — nothing is parked under `Domain(unfiled):` and the sources carry no recognizable subject-area vocabulary yet → the operator names groups to add, or the sweep runs against the dictionary as it stands.
- **A writer marks knowledge under `Domain(unfiled):`** — expected, not an error: no listed group fit → the block surfaces on every check until it is filed, and the next sweep offers its cluster again.
