---
chapter_type: faq
summary: "Answers to common questions about setting up and removing scopes, running relinks, mirroring foreign repos, querying the wiki, the terms dictionary, the structure map, the domain-spec tree, the tag-values canon, and the wiki's own writing language."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-wiki.install
  - lazy-wiki.configure
  - lazy-wiki.audit
  - lazy-wiki.query
  - lazy-wiki.relink
  - lazy-wiki.structure
  - lazy-wiki.terms
  - lazy-wiki.domains
  - lazy-wiki.domain-sync
  - lazy-wiki.domain-spec-writer
  - lazy-wiki.knowledge-sweep
  - lazy-wiki.curator
  - lazy-wiki.gatherer
  - lazy-wiki.seeker
  - lazy-wiki.structure-curator
  - lazy-wiki.tag-curator
  - lazy-wiki.terms-curator
source_sha: d7b529cf9b284a7412ca71f48dfa948f4fe136b4
surface_sha: 33157c89bda76210636536305eb87d40610be895dc9cccb62466acad361f1147
code_sha: 4766cc9bbd070cc0764fcb857f7bd1e4410ddeebb772bd680bcfb164e6adbde1
---
# Frequently asked questions

## Do I need to run `/lazy-wiki.install` before anything else?

Yes. `/lazy-wiki.install` seeds the `wiki`, `structure`, and `terms` settings sections in `lazy.settings.json`, seeds agent model tiers for the curators, registers the `wiki.terms-curator`, `wiki.structure-curator`, and `wiki.tag-curator` experts, and copies the navigation rule into your rules directory. The `wiki.curator` expert and the `lazy-wiki.scan`, `lazy-wiki.scan-deletes`, and `lazy-wiki.relink-weekly` routines follow your scopes instead: install registers them while the wiki has at least one scope, and removes them when it has none. The other two routines can outlive the scopes. The daily `lazy-wiki.doctor-apply` pass is also registered for a terms scope, a structure map with at least one depth profile, the domain-spec tree, leftovers of a removed scope, or an open wiki incident. The weekly `lazy-wiki.tag-normalize` is also registered for the domain tree. A project that uses only a terms dictionary or a structure map gets the daily pass the next time you run `/lazy-wiki.install`. Whether your project runs the background daemon decides nothing here — a registered routine fires under `/lazy-runtime.tick` on a checkout with no daemon. On a project with no scope, install prints one line saying the wiki is off and that `/lazy-wiki.configure` adds a scope; it never urges you to add one. The `terms` section is seeded in its current shape, where each terms scope names a dictionary directory; an older section is brought to that shape by the core settings ladder, not by a question. Nothing else in the plugin will work until the `wiki` section exists. The install is idempotent — running it again on an already-configured project is safe and will not overwrite values you have set.

After install, run `/lazy-wiki.configure` to define at least one scope (the set of path globs the wiki covers and the tag axes it narrows to; the topics index is placed beside the covered material without asking). Creating the first scope turns the wiki on: the wizard re-runs install's alignment step, which registers the curator and the routines. `/lazy-wiki.relink` requires at least one configured scope to proceed. `/lazy-wiki.query` does not refuse without one — it says the wiki is turned off in this project and the question is answered from the sources directly.

---

## What is a scope, and how many should I create?

A scope is a named slice of your repository that the wiki tracks independently. Each scope has its own `topics.md` index, its own tag-axis narrowing, and its own anchor tracking which commit has been fully linked. You configure scopes via `/lazy-wiki.configure`.

Create one scope per coherent body of content that you want to navigate independently — for example a `docs` scope over `docs/**/*.md` and a `codebase` scope over `src/**/*.py`. Scopes can coexist in the same repo; `/lazy-wiki.audit` can check all of them in a single run. If your whole project is one unified body of knowledge, a single scope is fine.

---

## `/lazy-wiki.configure` keeps re-asking me for the same scope id — what went wrong?

The id must match `^[a-z][a-z0-9_-]*$` — lowercase letters, digits, hyphens, and underscores, starting with a letter. Uppercase letters, dots, or spaces cause the wizard to re-ask. If you enter a valid id that already exists in `lazy.settings.json`, the wizard asks whether to edit or remove it. Choosing `edit` shows the existing values so you can keep or change them; choosing `remove` is covered in the next question.

---

## How do I remove a wiki scope, and what happens to its documents?

Run `/lazy-wiki.configure`, enter the scope's id, and answer `remove` when the wizard asks whether to edit or remove it. The wizard deletes the scope's entry, skips the per-field questions, cancels the curator jobs the scope still has in the queue, and rewrites the navigation rule's `## Coverage` section without it. The report names how many queued jobs were cancelled. A job that is already running when you remove the scope is refused by the wiki on its own and writes nothing. The wizard leaves the scope's documents and its topics index alone. The daily `lazy-wiki.doctor-apply` routine then clears what the scope left behind: the summaries, connectors and See-also sections in documents no scope covers any more, and the topics index no scope owns. Without the routine, a whole-repo `/lazy-wiki.audit` reports the same leftovers as `retired-node` and `retired-index` findings, and the doctor repair in the audit question below clears them.

Removing the last scope turns the wiki off. The wizard's final step re-runs install's alignment, which removes the scan, prune, and relink routines and the `wiki.curator` expert. `lazy-wiki.doctor-apply` stays while the removed scope's leftovers or an open wiki incident still wait, and for as long as a terms scope, the structure map, or the domain tree exists. `lazy-wiki.tag-normalize` stays for the domain tree. The navigation rule then drops its `## When to query (MANDATORY)` and `## Coverage` sections, and the first scope you create later brings them back.

---

## Does `/lazy-wiki.configure` ask me to skip documents currently under review?

No — that used to be a yes/no question, but the wizard no longer asks it. Every scope now gets the review-skip filter seeded automatically: whenever a scope's `filter.frontmatter` sub-block lacks a `review_active` key, the wizard adds `review_active.not_in = [true]` for you. In a repo that doesn't run `lazycortex-review`, this is harmless — no document ever carries the flag. In a repo that does, it means a document with `review_active: true` in its frontmatter (the same flag `lazycortex-review` sets when a review opens) is left out of the wiki — not classified, not linked, not indexed — until the review closes and the flag is removed, at which point it re-enters the wiki on the next relink.

If you have already set your own predicate on that key by hand in `lazy.settings.json`, the wizard never overwrites it — the auto-seed only fills in the key when it's absent.

The same filter is also seeded into the `lazy-wiki.scan` routine at install time so that the runtime daemon drops review-active documents before they ever reach the curator. Both filters work together — you do not need to configure them separately.

Alongside the review-skip filter, every scope is seeded with `folder_note: false`, also without a question. A note named after its own folder (`sync/sync.md` inside `sync/`) displays as the folder itself under the folder-notes convention, so it is a structural navigation node rather than a document worth curating; excluding it keeps summaries, tags, and See-also sections off your folder tree. One kind of file with such a name is not a folder note: when its frontmatter has a non-empty `spec_doc_type` or `spec_owner_doc`, it is a normal document that lies in a folder with its own further files, and the wiki curates it. Set `folder_note: true` in the scope's `filter` by hand for the opposite selection, or remove the key to curate folder notes alongside everything else. Richer predicates — other frontmatter keys, `in` allow-lists — follow the same schema and are hand-editable in `lazy.settings.json`; the wizard only seeds these two structural defaults.

---

## How do I get the wiki populated for the first time?

Run `/lazy-wiki.relink [<scope-id>]`. On a fresh scope with no anchor, the plan runs in `initial` mode and processes every node matched by the scope's path globs. The wiki curator classifies each node (summary, topic tags, connectors), the index is rebuilt once, and then each node receives its glossed See-also links. Everything is committed in a single atomic commit. For large codebases this may take a while — progress is reported step by step.

The summaries and glosses the curator writes land in the wiki's resolved language — see the language question below for how that's decided.

Subsequent runs are incremental: only nodes touched since the last committed anchor are re-processed.

---

## When should I run `/lazy-wiki.relink` versus waiting for the daemon routines?

`/lazy-wiki.relink` is the right choice when you do not have the runtime daemon running, when you want to force a full or incremental relink right now in your current session, or after a rebase or `reset --hard` that made the previous anchor unreachable. The daemon routines (`lazy-wiki.scan` for per-commit event processing, `lazy-wiki.scan-deletes` for per-commit deletion pruning, and `lazy-wiki.relink-weekly` for the weekly full sweep) handle ongoing maintenance automatically when the lazycortex-core runtime is active — the weekly routine sweeps every configured scope in one pass, reporting one result line per scope, so you never need to trigger it per scope yourself. `/lazy-wiki.relink` is the manual equivalent that works standalone and covers the same ground for one scope at a time in a single dispatch.

---

## `/lazy-wiki.relink` reported `anchor-lost` — is my wiki data damaged?

No. `anchor-lost` means the `wiki_synced_sha` stored in `topics.md` became unreachable — most commonly because of a rebase, `reset --hard`, squash merge, or a shallow clone that pruned the commit. The plan automatically falls back to a content-hash backstop using each node's `wiki_src_hash` field to decide what needs re-processing. After the run completes, a fresh HEAD anchor is recorded and future runs are incremental again. No wiki metadata written to nodes is lost; only the delta detection needed a backstop.

---

## A curator subagent reported an error during `/lazy-wiki.relink` — do I need to restart?

No. When a curator reports an error for a specific node (malformed input, a failed `apply-node`, or a schema violation), `/lazy-wiki.relink` skips that node and continues with the rest. The skipped node is picked up on the next relink. After the run finishes, check the report for any skipped nodes and run `/lazy-wiki.relink` again to re-process them once the underlying issue is resolved.

---

## What happens to See-also links when I delete a wiki node?

Deleting a file that was part of the wiki does not leave dangling links behind. `/lazy-wiki.relink` detects deleted nodes as the `drop[]` set in its plan and, in Step 5, drops any See-also line pointing at the deleted path from every node that still references it, then folds that change into the same commit as the rest of the relink.

If the runtime daemon is active, this happens automatically and independently of a relink: the `lazy-wiki.scan-deletes` routine watches for deleted files on every commit and calls the same prune logic, committing the cleanup on its own as soon as the deletion is detected. Either path also rebuilds `topics.md` so the deleted node's entry disappears from the index. You do not need to manually search for or remove broken links after deleting a file.

---

## What does `/lazy-wiki.query` actually do, and what can it answer?

`/lazy-wiki.query "<question>"` answers questions by traversing the wiki graph — the glossed See-also links and topic index entries written by the curator. It dispatches a seeker subagent per configured scope to pick entry points from `topics.md`, validates those paths, then hands them to a gatherer subagent that walks See-also links, reads relevant node bodies, and synthesises an answer. The large topic index and all traversed node bodies stay in the subagents' contexts and never load into your main session. The answer text itself comes back in the wiki's resolved language (see the language question below) — a `ru`-configured wiki answers in Russian even when you ask in English.

The quality of answers depends on the wiki being well-linked. On a fresh install with no relink completed, seekers will find no entry points and the response will say so.

---

## Why does Claude reach for `/lazy-wiki.query` before it just greps or opens a file I ask about?

Once `/lazy-wiki.install` has synced the navigation rule into your project, any session working in this repo is instructed not to answer a question from its own reading of the sources when the question is about material a configured scope covers — `/lazy-wiki.query` runs first, before Grep, Glob, or opening a file in that scope. This is because a blind grep or a file-by-file read misses the glosses and See-also edges that say which node actually answers the question; the wiki graph is the shortcut around that search.

Which questions count as "covered" is decided by the `## Coverage` section of the installed navigation rule, listing each scope's path globs. `/lazy-wiki.configure` writes that section for you — every time you create or edit a scope, Phase 9 rewrites `## Coverage` with one bullet per configured scope (its globs and any exclusions) so the rule stays in sync with `lazy.settings.json[wiki.scopes]`. You never need to hand-edit the rule file yourself. Files outside every configured scope's globs are unaffected — the session works with them as it always has.

---

## `/lazy-wiki.query` says "The wiki is turned off in this project" — what do I do?

No wiki scope is configured, so there is nothing for the query to traverse. The skill stops after saying so, recommends nothing, and the question is answered from the sources directly. If you want the wiki on, run `/lazy-wiki.configure` to add a scope; if you removed the last scope on purpose, nothing is wrong.

---

## `/lazy-wiki.query` says "no wiki material matched this question" — why?

There are two common causes. First, the topics index for the relevant scope may not exist yet — run `/lazy-wiki.relink` to build it. Second, the question may use terms that do not appear in any topic tag or summary in the index; try rephrasing with vocabulary closer to how the codebase names concepts. The skill shows you the entry points it attempted (including any paths dropped as not on disk) so you can see what the seeker found.

---

## What does `/lazy-wiki.audit` check, and which findings can it fix automatically?

`<wiki-cli>` stands for the wiki plugin's own `bin/lazycortex-wiki` file, written `"${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki"` inside the plugin's skills — Claude Code substitutes the variable with the root the plugin was loaded from, so no lookup is needed. Outside a skill, use the install path that `~/.claude/plugins/installed_plugins.json` records for the plugin, or `plugins/claude/lazycortex-wiki/` in a checkout that authors it; never pick a copy by scanning the plugin cache, which keeps every version ever installed. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

`/lazy-wiki.audit [<scope-id>]` runs a read-only audit first and groups findings by severity (`PASS`, `INFO`, `WARN`, `FAIL` — a check that ran with nothing wrong is a `PASS`). Fixable findings — `orphan-topic`, `index-desync`, `index-stale`, `see-also-path-base`, `broken-see-also`, `stale-gloss`, and, in a whole-repo run, `retired-node` and `retired-index` — are repaired by rebuilding the topic index (an `index-stale` finding covers a `topics.md` link whose file no longer exists there, and the reverse — a tagged node the index never links, typically after a rename or move), rewriting See-also links onto the canonical path base, dropping broken See-also lines, or refreshing stale glosses. `retired-node` and `retired-index` are the leftovers of a removed scope, reported in a repo-level `retired` section: a document no scope covers any more that still carries curation, and a topics index no scope owns; the repair strips that curation and deletes that index, and it only runs with no scope id — naming a scope does not reach them. A repo with no scopes at all is not an audit error: the run exits 0 and reports only the `retired` and `domains` sections. The skill applies none of them — run `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> doctor <scope-id> --apply` for that repair set, or let the daily `lazy-wiki.doctor-apply` routine do it. The daily routine also rechecks the wiki's open incidents (see the next question).

`see-also-path-base` catches a See-also link written against the wrong path form for the target node (for example, a relative link that no longer matches how the node's canonical path is tracked in the index) — the fix rewrites the link's target to the canonical path without touching its gloss.

Report-only findings (`dangling-at-prefix`, `missing-summary`, `unknown-axis`, `dup-branch`, `broken-wiki-block`, `scope-overlap`, `scope-self-nullified`, `domain-output-in-scope`, and — for any scope carrying a `mirror` block — `mirror-clone-orphaned`, `mirror-dir-missing`, `mirror-paths-uncovered`, `mirror-stale-fetch`, `mirror-local-edit`, `mirror-unreadable`) identify structural issues that require a curator relink, a scope reconfiguration, or a mirror sync to resolve — the audit surfaces them but modifies nothing. `mirror-unreadable` means a mirror file could not be read (an encoding or permissions problem on the file the finding names) or the source listing failed: fix the file's encoding or permissions, or re-fetch the clone when the source listing is what failed. Until the file is readable again the sync skips it and deletes nothing. `dangling-at-prefix` catches a See-also link still written in the old `@<repo-key>/<path>` cross-repo notation whose target now belongs to a mirrored scope and should point at the mirrored node's local path instead. `scope-self-nullified` catches a scope whose `exclude_paths` glob covers everything its `paths` glob admits — every path the scope claims to curate is also excluded, so it indexes nothing and the navigation rule sends every session to an index that stays empty; the finding says that removing the offending exclude glob wakes one curator job for every file the scope then covers, without giving a count, so make that fix on purpose rather than as a typo cleanup.

The same run also audits the terms dictionary (when any terms scope is configured) and the project-structure map (when it is configured or already built), and — when `wiki.domains` is configured — a repo-level `domains` section covering the generated doc tree; see the dedicated questions below for what each of those sections reports.

---

## The wiki left an incident open in the error ledger — do I have to close it myself?

Usually not. The daily `lazy-wiki.doctor-apply` routine ends by rechecking every incident the wiki still holds open, and closes each one whose cause is gone. When only the terms curator can settle a document's terms incident, the routine queues one more curator job for that document. If that job leaves the incident open, it is handed to you with a message that says what to do: edit the document, or queue another curator pass. Without the daemon, run `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> doctor --apply` with no scope id; a run that names a scope does not recheck incidents.

---

## `/lazy-wiki.audit` says "unknown scope" — how do I fix it?

The scope id you passed is not present in `lazy.settings.json[wiki.scopes]`. Either run `/lazy-wiki.configure` to create it, or re-invoke `/lazy-wiki.audit` without a scope argument to audit every configured scope. The wizard asks for a scope id and, for one already on record, offers to edit or remove it.

---

## Can I change the tag axes after the wiki is already built?

The axis vocabulary itself — `wiki.tag_axes` — is repository-wide, not per scope: it is the closed set of coordinate dimensions (`domain`, `kind`, `layer`, and so on) every scope draws from, seeded with the mandatory `doc-kind` axis by `/lazy-wiki.install`. Edit it with `/lazy-wiki.configure vault`. A scope's own `tag_axes` is only a **narrowing** of that vocabulary — an empty or absent list means the scope uses the full vault vocabulary, and a scope can never widen it by naming an axis the vault doesn't declare.

To narrow one scope's axes, run `/lazy-wiki.configure` for that scope and answer Phase 5 with the subset it should use. To grow or shrink the vocabulary itself for every scope at once, run `/lazy-wiki.configure vault` instead — `/lazy-wiki.configure` for a single scope offers only what `wiki.tag_axes` already contains and cannot add a new axis to it. Removing an axis at the vault level is a destructive write: the wizard names how many tagged nodes and narrowing scopes would be orphaned before you confirm it.

Either way, expect a normalization pass on the next relink or on the weekly `lazy-wiki.tag-normalize` routine. On the next `/lazy-wiki.relink` run, Step 2 resolves each scope's effective axis list (vault vocabulary narrowed by the scope), and the tag-canon step dispatches the `wiki.tag-curator` expert to judge a canonical axis-value set for the scope and apply it via the deterministic `tag-apply` verb, which retags the scope and brings the tag-values dictionary in line, consolidating any values that drifted into near-synonyms. Findings of `unknown-axis` from `/lazy-wiki.audit` indicate nodes that carry axis keys not in the current effective set — a relink clears them.

---

## What is the tag-values dictionary, and how does the wiki keep tag values from drifting into synonyms?

Classification happens one node at a time, so near-synonyms accumulate on an axis over time — `food` beside `coffee`, `espresso` beside `coffee/espresso`. The `wiki.tag-curator` expert is the whole-axis pass that catches this: given a surface's tag census (each value's node count and a couple of example summaries), it decides which values mean the same thing, which nest as subtypes of another, and which are genuinely distinct, and writes a gloss for every value the dictionary does not yet record. It then hands both to the deterministic `tag-apply` verb, which retags the surface and rewrites the dictionary and its glosses — the curator never hand-edits a node's tags or the dictionary file.

The consolidated vocabulary is recorded in an advisory dictionary file — `wiki.tags.dictionary` in `lazy.settings.json`, defaulting to `docs/tags.md` when the key is unset. It lists each settled value's gloss per axis, so a later classification pass reuses an existing value instead of coining a rival spelling. It constrains nothing: a classification may still coin a value the dictionary does not list, and the next canon pass records it there.

Two things trigger a canon pass: `/lazy-wiki.relink` runs it for every configured scope (and the `domains` surface when `wiki.domains` is configured) as part of every relink, not only for the scope being relinked, because two surfaces may legitimately spell the same idea differently. The weekly `lazy-wiki.tag-normalize` routine runs the same pass on its own schedule when the runtime daemon is active, surveying every tag surface and dispatching a `wiki.tag-curator` job for each non-empty one.

---

## How do I edit the vault-wide axis vocabulary or the exclusions every scope inherits?

Run `/lazy-wiki.configure vault`. It edits the three repository-wide keys of `lazy.settings.json[wiki]` that no other branch of the wizard reaches: `tag_axes`, the closed vocabulary every scope narrows from (see the tag-axes question above); `exclude`, the glob list unioned into every scope's `exclude_paths` automatically; and `language`, the code the wiki's own writers write in — see the next question for how that resolves. `docs/structure.md` is seeded into `wiki.exclude` by `/lazy-wiki.install` and should stay there — the project-structure map has no frontmatter to defend itself, and without the entry the curator would append a `# See also` block to it. The generated domain-spec tree needs no entry in either scope or vault `exclude` — it is derived from `wiki.domains.output` and excluded from every scope structurally, so `/lazy-wiki.configure` won't let you add it there.

The regular scope branch of `/lazy-wiki.configure` still collects an `exclude_paths` list per scope, but only for exclusions specific to that one scope, on top of what `wiki.exclude` already covers — you never need to repeat the vault-wide list per scope. When a scope's `paths` reach into a spec catalog managed by `lazycortex-specs` (a glob starting with the configured `spec.vault_root`, `specs` by default), the wizard skips the exclude question for that scope entirely — `/lazy-spec.install` seeds the exclusions for the catalog's plan and report working papers, so nothing is collected here.

An exclusion also follows a split document. When a file names an existing owner in `spec_owner_doc`, any pattern that excludes the owner excludes that part too, whatever the part is called.

---

## What language does the wiki write in, and can I set one for the wiki alone?

Every file the wiki rebuilds wholesale — node summaries and topic glosses, a scope's `topics.md`, `docs/structure.md`, `/lazy-wiki.query` answers, and dictionary entries — comes back in one resolved language, decided by a fixed precedence: `wiki.language` wins when it's set, the repository-wide top-level `language` key is the fallback, and `en` is the floor when neither is set. Leaving `wiki.language` unset is the normal case, not a gap — it just means the wiki follows whatever language the rest of the project already writes in.

Set a language for the wiki alone with `/lazy-wiki.configure vault`. Its language step asks whether to inherit the repo-wide language or set one just for the wiki; choosing to set one asks for an ISO 639-1 code (`ru`, `de`, …). A value already on record is never re-asked.

One surface is the exception: the generated domain-spec tree (`wiki.domains`) is not resolved from `wiki.language` at all. It has its own setting, `wiki.domains.language`, which you choose with `/lazy-wiki.configure domains`. Every generated group document is written in that language, and `en` applies when the setting is empty.

---

## `/lazy-wiki.audit` reports `domain-output-in-scope` — is a file being written twice?

No. It means a scope's `paths` glob reaches the generated domain-spec tree, but the tree is excluded from every scope structurally (derived from `wiki.domains.output`, not declared anywhere) — no file actually has two writers. The finding is about the glob claiming coverage it doesn't have: narrow the scope's `paths` via `/lazy-wiki.configure` so what the scope declares matches what it actually curates.

---

## What do the other findings in `/lazy-wiki.audit`'s `domains` section mean?

When `wiki.domains` is configured, the audit adds a repo-level `domains` section reporting on the generated doc tree independently of any wiki scope's findings. `domain-group-unknown` means code carries a `Domain(<group>)` marker whose group is not in the dictionary — edit the dictionary by hand to add it, or run `/lazy-wiki.knowledge-sweep`, which settles the groups without asking, writes them into the dictionary, refiles the markers under them, and reports the groups so you can overrule a name or a boundary; the sweep is the better route whenever several groups surface at once or markers sit parked under `Domain(unfiled):`. `domain-dictionary-missing` means the file `wiki.domains.dictionary` names doesn't exist — seed an empty skeleton via `/lazy-wiki.configure domains`, or build a populated one with `/lazy-wiki.knowledge-sweep` when the code already carries domain knowledge to draw from. `domain-doc-unknown` means a doc under the output tree belongs to a group the dictionary no longer lists (typically a rename that stranded it) — the next `/lazy-wiki.domain-sync` or domain routine drops it as an unlisted removal automatically; restore the group key in the dictionary instead if you want the doc back. `domain-gloss-missing` means a group's `## <group>` heading in the dictionary has no one-line gloss underneath — add one; without it the writer has only the code's `Domain(…)` blocks to synthesise the doc's overview from. `domain-hash-stale` means the generated tree is out of date with the code that feeds it — run `/lazy-wiki.domain-sync` or wait for the routine. `domain-routine-mismatch` means the registered domain routines don't match what `/lazy-wiki.install` would register — re-run it. `domain-tag-axis-unknown` means a generated doc carries a `wiki/<axis>/…` tag whose axis `wiki.tag_axes` doesn't declare — the same fix as a wiki scope's `unknown-axis` finding: declare the axis via `/lazy-wiki.configure vault`, or regenerate the doc via `/lazy-wiki.domain-sync` so it drops the stale tag (the doc is always regenerated, never hand-edited for this).

---

## How do I add a second repository to a scope's See-also links?

You don't link out to it — you mirror it. A See-also link written as `@<repo-key>/<path>` is a retired cross-repo notation: `/lazy-wiki.query`'s gatherer treats any link starting with `@` as dead and reports it unresolved, and `/lazy-wiki.audit` flags every surviving one as `dangling-at-prefix`, telling you whether to rewrite it to the mirrored node's local path or drop it. To bring the other repository's markdown into a scope, run `/lazy-wiki.configure mirror` (next question): its files sync under a local `mirror_path` and become ordinary nodes with ordinary local See-also links.

---

## How do I mirror a foreign repo's documentation into the wiki, instead of just linking out to it?

Run `/lazy-wiki.configure mirror` against an existing scope — the `mirror` block nests inside a scope's own entry, so the scope must already exist; create one first with `/lazy-wiki.configure` if none does. You provide the source repository's git URL, an optional branch (blank follows the source's default), one or more `source_paths` globs of markdown to pull in (only `.md` files under them are mirrored), an optional `exclude` for source service files you don't want curated — put a generated index like the source's own `domains.md` here, so it doesn't become a pointless curation target — and `mirror_path`, the directory in your vault where the mirrored files land (required, no default). The wizard then adds `<mirror_path>/**` to the scope's own `paths` automatically, so the mirrored files become ordinary wiki nodes without a second edit.

The sync itself — `Bash("${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> mirror-sync <scope-id>)` run by hand, or the `lazy-wiki.mirror-sync.<scope-id>` schedule routine registered by re-running `/lazy-wiki.install` afterwards — clones the source into a gitignored runtime directory, copies the matched files under `mirror_path`, and commits. The git-watch `lazy-wiki.scan` routine then picks up the changed files for curation exactly like any other node; there is no second curation channel.

Mirror bodies are overwritten on every sync, so a hand-edit to a mirrored node's content does not survive the next run — only the pin keys (operator-authored node state) carry over. `/lazy-wiki.audit` reports drift on a mirrored scope separately — see the audit question above for the `mirror-*` findings — and a See-also link still written in the old `@<repo-key>/<path>` cross-repo notation for content that is now mirrored locally shows up there as `dangling-at-prefix`.

---

## Is it safe to re-run `/lazy-wiki.install` on a project that is already set up?

Yes. `/lazy-wiki.install` is idempotent, but "idempotent" means different things for different pieces of what it writes. Settings sections (`wiki`, `structure`, `terms`) and agent model overrides are seeded only when absent, reporting `seeded` or `already-present`; expert definitions are the same shape, reporting `seeded` or `kept-local` — none of these four is ever replaced once it exists, with two narrow additions for experts: an existing wiki expert entry that carries no `priority` key gets one (`500`, which queues the wiki experts behind every other expert's ready jobs), reported as `experts.<expert-key>/priority: seeded`, one line per existing entry; and an existing entry that carries no `plugins` key gets the list of plugins that expert's work names (so a job loads only those plugins' skills, agents, and rules instead of every enabled plugin's), reported as `experts.<expert-key>/plugins: seeded`. A `priority` or `plugins` list you already have on record is yours and is reported `kept`, never rewritten. The `wiki.curator` expert and the five wiki routines are the exception to "seeded when absent": install decides them from what your project has configured, as the first question describes, so it seeds or registers what is needed and removes what is not, reporting `removed`, `unregistered` or `absent` for what it dropped. Routine entries are not absent-only: registration is a reconcile, so a routine already on record still has its plugin-managed keys (things like `git_author`, `command`, and the request/filter shape) corrected on every run, while cadence knobs you've tuned by hand (`interval_sec`, `timeout_sec`, `priority`, `hooks_enabled`) are left alone. Each routine reports `registered` (newly created), `refreshed` (managed keys corrected), or `unchanged`. On every run install also brings the three structure-scan routines' `path_filter` current without a question — it is derived from the `structure` section and from the dictionary directories of your terms scopes (which the map never describes), so a routine registered before a terms scope named its directory is healed on the next install. Routines that only apply when you've configured the matching feature — the domain pair, and a scope's mirror-sync routine — report `skipped-no-domains` or `skipped-no-mirrors` instead when that feature isn't set up. The one interactive prompt you may still see is around a genuine conflict — an existing `lazy.settings.json` value that contradicts a value the install requires; when nothing in your settings contradicts what's shipped, install proceeds without asking.

---

## Does the weekly full sweep relink every scope, or do I need one per scope?

One weekly run covers every configured scope. The `lazy-wiki.relink-weekly` routine calls the plugin's full-sweep sub-command with no scope id, which passes over every scope registered in `lazy.settings.json[wiki.scopes]` and prints one result line per scope. You do not need to configure or trigger the sweep separately for each scope — adding a new scope via `/lazy-wiki.configure` is enough for it to be picked up on the next weekly run.

---

## What is the terms dictionary, and how do I set one up?

It is one directory per configured "terms scope", holding one markdown file per term. The file's `# <term>` title line is a concept the project has agreed on a single name for, and the text under it is the definition. The point is that a concept never grows a second name: a writer consults the dictionary before coining a word, because after a document ships a synonym can no longer be recalled from it. Documents point at a term with a wikilink `[[<dir>/<stem>|<text>]]`, where `<dir>/<stem>` is the term file's path without `.md`, so a reader can follow any use of a term to its definition.

Set one up with `/lazy-wiki.configure terms`. You are asked which documents the dictionary serves (a `paths` glob — a document under it may consult the dictionary) and `source_exclude` — the documents the dictionary still serves but never takes terms from (the standard tool-report globs, and optionally plan documents, so build journals don't pollute the dictionary with one-off wording). The dictionary directory itself is not asked about: a first run takes the shipped default `docs/terms`, creates it with an empty `.gitkeep` so git tracks it, and never touches it if it already exists. Edit mode keeps the directory on record and refuses to move it, because every document of the scope links to the term files at their current path and a move would leave those links pointing at nothing. The wiki keeps every dictionary directory out of the wiki scan, the structure watch, the term sources and the curator's link edits on its own, so you add no exclusion for it. The wizard refuses an id whose `paths` overlap another terms scope's, since one document can only belong to one dictionary, registers a per-scope `lazy-wiki.terms-scan-<id>` routine, and queues a first curator sweep over the scope's existing documents so the dictionary fills without waiting for a commit.

The terms dictionary is distinct from the tag-values dictionary — a terms scope names concepts in prose, while `wiki.tags.dictionary` (`docs/tags.md` by default) canonises `wiki/<axis>/<value>` tags. They serve different curators and are never the same file.

---

## My terms scope still has a single-file dictionary — how do I move to the directory form?

Until the dictionary is migrated, the wiki code serves nothing from that scope, and `/lazy-wiki.configure terms` says so and refuses to migrate it itself. Run `/lazy-core.setup`: its migration step converts a scope that still carries a legacy single-file dictionary into a dictionary directory with one file per term. The audit's `config` finding for such a scope names the same route, and also offers the `terms-migrate` verb directly: `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> terms-migrate --repo <repo-root>`, after which you commit what it changed, because the verb commits nothing.

---

## Term files in my dictionary mix capitalised and lower-case titles — how do I bring them to one canon?

A term's title line, and the file name derived from it, follow the letter case of the term's language: an English term starts every word with a capital, a Russian term only its first word, and a proper name inside a term keeps its own capital. The terms curator writes every new title in that canon. A dictionary written by an earlier release kept whatever case a document used, so both kinds can sit side by side. Run `/lazy-core.setup`: its migration step recases every dictionary that is already a directory of term files, renames the term files whose names break the canon, and moves the links to them onto the new names with their display text kept, so no sentence a reader sees changes. Commit what it changed afterwards.

On a case-insensitive checkout git may not notice a case-only rename of a tracked file. The migration then moves that file back: its name stays, its title is still cased, and the links to it keep pointing at the name it has. Documents under an open review are updated too; a document the scope excludes from link editing is left as it is.

---

## When a document is approved and uses a term differently, which one wins — the document or the dictionary?

The approved document. A document the operator approved (`spec_stage: approved` in its frontmatter) that says a term means something other than its dictionary definition has changed the term's meaning, and the terms curator rewrites the definition to match, dropping the old sense instead of merging it in. This keeps writers from copying a stale definition into every document they regenerate afterwards. A definition stays short, but it may describe a mechanism when that is what the thing is.

---

## Can I run the wiki commands from a subproject that has its own settings file?

Yes. Commands that read the wiki settings (`/lazy-wiki.configure`, `/lazy-wiki.query`, `/lazy-wiki.domains`, `/lazy-wiki.domain-sync`, `/lazy-wiki.install`) look for the nearest `.claude/lazy.settings.json` from the working directory upward, never beyond the checkout, and fall back to the checkout's root when none is nearer. Scopes, the domain tree, and the paths in them are then relative to that directory. The sections the runtime daemon reads (`experts`, `agent_models`, and `routines`) always stay in the checkout root's settings, because one daemon serves the whole checkout. Run `/lazy-wiki.install` from the subproject to seed its own sections; it keeps the daemon-read ones at the root for you.

---

## How do I look up a term, or check a name before I use it?

Run `/lazy-wiki.terms` from inside a document you are writing — it matches the document's own path against the configured terms scopes and answers from the winning scope's dictionary. It has two modes: look up one term's exact definition, or check a name you are about to coin against what the dictionary already has, so you can reuse an existing term instead of inventing a synonym for it.

Checking a name is more than a yes/no match against the dictionary's headings. A dictionary term is a name, not an ordinary word, so the skill draws distinctions a plain lookup would miss. When a dictionary entry already names your concept but under its qualified form, and you were about to write only its bare head word — `field` where the dictionary already has `input field` — you take the qualified term; the bare word is the everyday meaning the qualified form exists to escape, not a shorter synonym for it. When the reverse happens — a dictionary entry is itself a bare common word chosen to stand for a project entity, the kind of heading a reader could mistake for its everyday meaning — you write the qualified form in your own document instead, with the link target the file-name rule builds for that qualified form, and you do not name the bare title anywhere in the document. The terms curator later renames the dictionary title to the qualified form, and your link then resolves; the dictionary itself is not yours to edit. A name that matches a neighbouring concept rather than yours means picking a different word and making the difference readable from your own text.

Besides the two lookup modes it can list the terms that serve a document — every term of the scope with its link target — so a writer can bring every use of a term in the document up to a link, including text it did not change. Every answer carries the term's link target, `<dir>/<file name without .md>`; for a term the dictionary does not carry yet, the target is built from the term by the file-name rule, and the link stays unresolved until the curator adds the term. A document matching one of the scope's `link_exclude` globs keeps its text verbatim: the skill answers with words and definitions only and returns no link target. When no dictionary serves the document at all — no terms scope matches its path, or the matching scope has not been migrated from a single file — the skill says so out loud rather than answering with silence.

Outside the list mode it returns only the matching entries, never the whole dictionary, and it never writes anything — entering, renaming, or linking a term is the terms curator's job, done later by reading the finished document.

---

## `/lazy-wiki.audit` flags `divergence`, `dead`, `format`, or `legacy` findings for a terms scope — what do they mean?

The terms section of `/lazy-wiki.audit` first checks format and configuration by reading, then dispatches the terms curator in report mode to compare the dictionary against the documents it serves. `divergence` means a document uses a different word than the dictionary's canonical one for a concept the curator recognises; `duplicate` means two dictionary entries describe the same concept and should be merged under the name the corpus actually uses; `dead` means a defined term no longer occurs anywhere in the served documents; `missing` covers a concept the corpus uses that the dictionary has not captured yet. Every meaning finding is presented and decided one at a time, never applied in a batch.

The reading-based findings have their own routes:

- `format` — a term file whose name does not match the stem its title gives, two files that differ only in letter case, or a definition longer than three lines or split into two paragraphs. Rename the file, keep one of the pair, or rewrite the definition; these are hand edits of the term file.
- `config` — a scope with no dictionary directory named, overlapping scope globs, a missing terms-scan routine, or one whose `path_filter` no longer matches the scope's `paths`. Fix it through `/lazy-wiki.configure terms`. A scope still carrying a legacy single-file dictionary takes the migration route in the question above. A dictionary directory that does not exist yet is only an `INFO`: it appears with the first term.
- `legacy` — a document still carries a `## Terms` heading in a scope that already uses a dictionary directory. Its lines go once the curator has passed the document: run `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> terms-sweep --dispatch --repo <daemon checkout> <document path>` in the checkout where the daemon runs, or, without a daemon, the same command followed by `/lazy-runtime.tick --drain`. A document under an open review round waits until the review ends. A document excluded as a term source is reported as `INFO` instead, and the `terms-migrate` verb removes such a section whole.

Once you've decided a `divergence` in the dictionary's favour, one CLI verb performs that half mechanically: `Bash("${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> terms-apply <document> --from "<the document's word>" --to "<the dictionary's term>")` does a whole-word substitution in the document's prose only, leaving frontmatter, code fences, inline code, link targets, and the `# See also` block untouched. It refuses outright on a document currently under review (`review_active: true`) or inside an upstream mirror tree, since editing either breaks what that mechanism exists to protect. The other side of a `divergence` (rename or widen the dictionary's term instead), `missing`, `duplicate`, and `dead` remain hand edits of the term files; the audit itself writes neither the dictionary nor the document.

---

## What is `docs/structure.md`, and how do I build it?

It is one file per repository — a compact, model-written map of what lives where and where new work belongs, distinct from the per-scope wiki topic indexes. Configure it with `/lazy-wiki.configure structure`: you define `depth_profiles` (named classes of path globs, each at depth `file`, `dir`, or `brief` — controlling how much detail that part of the tree gets) and `exclude` globs the map must never describe (`docs/structure.md` itself is always included automatically, since a map describing itself would loop). The wizard's last step checks whether `docs/structure.md` already exists and, if not, builds it for you by running `/lazy-wiki.structure rebuild` on your behalf — you never leave the wizard with the scan routines registered against a map that doesn't exist yet. Run `/lazy-wiki.structure rebuild` yourself any time afterwards to force a full resync.

The directory and file descriptions the rebuild writes land in the wiki's resolved language too (see the language question above); directory names, file names, and glob patterns themselves always stay verbatim, whatever language the descriptions are in.

Any agent that needs to know where something lives (an architect deciding where a new file belongs, an expert asking "where does X live in this repo") should query it with `/lazy-wiki.structure query [<path>]` rather than reading the file directly — the query returns just the slice under `<path>`, never the whole map.

---

## Does the structure map stay current on its own, or do I need to rebuild it by hand?

`/lazy-wiki.configure structure` registers three git-watch routines — one for new files, one for deletions, and one for renames — that dispatch the structure curator to update just the affected entries as commits land. The background daemon fires these routines on its own, and on a checkout without a daemon `/lazy-runtime.tick` fires them. The scan routine deliberately does not watch content edits to existing files: the map describes the shape of the tree, not what's inside each file, so rewriting a file in place never removes it from the map — the file's own line just goes stale, which is what the `divergence` finding below exists to catch (dispatching an expert job on every content edit used to queue dozens of no-op jobs per commit wave).

Without the daemon, the map updates when you run `/lazy-runtime.tick`, or when you force a full resync with `/lazy-wiki.structure rebuild`. The structure section of `/lazy-wiki.audit` also flags drift (`missing-dir`, `missing-file`, `dead-entry`, `divergence`, `depth`) you can act on by hand or by rebuilding. A `config` finding there that says the map is reachable by the wiki is fixed once for the whole vault via `/lazy-wiki.configure vault` (putting `docs/structure.md` back into `wiki.exclude`), not by editing any one scope; the same section also flags a `config` finding when the three routines are registered but `docs/structure.md` itself is missing — every incremental dispatch would fail until you run `/lazy-wiki.structure rebuild` once, though `/lazy-wiki.configure structure`'s own last step already prevents this from happening on a fresh setup.

One structure finding is a FAIL rather than a drift report: `structure-watch-filter` compares the three routines' `path_filter` against what the current `structure` section derives, and fails when it has drifted or when a routine still carries a `group_globs` or `group` key — a routine with no filtering, or one grouped per file, dispatches one expert job per changed path instead of one per tick, which on a large refactor commit turns into hundreds of dispatches costing an evening's budget on jobs that answer "nothing to do". When the routine is already registered and only its `path_filter` drifted, re-running `/lazy-wiki.install` is the lighter fix — its Step 8 reconciles that one key on each of the three structure-scan routines straight from the `structure` section it just wrote (and from your terms scopes' dictionary directories), no question asked, and `lazy-core.autocheckup` applies the same repair unattended when it finds this finding in the wiki audit. `/lazy-wiki.configure structure` still works and covers more ground — it is the one that re-registers a routine that is missing outright, not merely drifted. A lingering `group_globs` or boolean `group` key is neither skill's business — that one is fixed by the core `routine-migrate --apply` verb. Either way you never compose `path_filter` by hand.

---

## What are the domain-spec tree and `Domain(…)` markers?

`wiki.domains` (configured via `/lazy-wiki.configure domains`) generates a tree of documentation — `docs/domains/` by default — synthesised from `Domain(…)` markers annotated on code, grouped by a dictionary of accepted group keys. Each group gets its own folder, opened by a folder note named like the folder: an overview of what the group covers plus a `Documents` list. Inside the folder sits one document per `Domain(…)` block. Every block document carries `Principles`, `Mechanics`, and `Related` sections, with behaviour verified against the annotated code; `Contracts` (for attributed `Contract:` blocks), `Discrepancies` (where the comment and the code disagree — the code is the truth there), and `Unfinished` (the `TODO` / `TMP` notes the block carries) appear only when the block has such content. A `domains.md` index at the top lists the groups and flags the documents that carry discrepancies.

Query the generated tree with `/lazy-wiki.domains group <group-key> [<doc-slug>] [<section>]` or `/lazy-wiki.domains term "<text>"`. With only a group key you get the folder note's overview and its document list; add a `<doc-slug>` (a document's file name without `.md`, taken from that list) to read one document, and a `<section>` to read just one of its `##` sections (`Principles`, `Mechanics` and `Related` always exist; `Contracts`, `Discrepancies` and `Unfinished` only when the document has such content). A `<section>` is meaningful only together with a `<doc-slug>`. The query never returns a whole document or the whole tree, mirroring how `/lazy-wiki.structure query` works over the project-structure map.

Each generated file — folder note and block document alike — also carries `wiki/<axis>/<value>` tags in its own frontmatter, drawn from the same repository-wide `wiki.tag_axes` vocabulary the wiki scopes use, and reusing a value already settled in the tag-values dictionary where one fits. You never set these by hand — the domain-spec writer chooses them from the group's `Domain(…)` blocks, carrying forward any tags a file already had rather than re-minting them on every regeneration.

Setting up `wiki.domains` for the first time only asks you for the code globs to scan; the dictionary path (`docs/guidelines/domain-groups.md`) and the output directory (`docs/domains`) are taken from their shipped defaults without a question, and the dictionary is seeded from a skeleton template the first time it's missing. The language of the generated docs — an ISO 639-1 code — is proposed from a sample of the vault's own authored docs and asked once; moving either path, or changing the language, afterwards is an `/lazy-wiki.configure domains` edit-mode run, not a fresh-setup question. The domain tree has this language setting of its own, `wiki.domains.language`, and it does not read or follow `wiki.language`.

---

## How do I regenerate the domain-spec tree, and do I need the background daemon?

Run `/lazy-wiki.domain-sync` — it works entirely inside your current session, with no daemon required. It computes what changed since the last generation, dispatches the domain-spec writer per changed group — which rewrites the group's folder note and only the documents that are out of date: their `Domain(…)` block changed, or a file named in their `Discrepancies` section changed — removes docs whose block or group no longer exists or was renamed out of the dictionary, repairs moved anchors and dead `Related` links, drops a `Discrepancies` item from a still-current document when the item quotes nothing or quotes a claim the code comment no longer makes (a document left with no item loses the section, its discrepancy tag and its place in the index's list of discrepancies, without being regenerated), rebuilds the `domains.md` index, and makes one commit. The run's report also lists every discrepancy and every unfinished note the writers found, each with its anchor in the code. An optional group key limits the run to that group. If a group's writer returns a missing or empty file, none of that group's files are landed and the run moves on to the next group, so a folder note never describes documents that were not rewritten. A group whose code files cannot all be read is held back, and the report names the group and the unreadable files. If your project does run the background daemon, the same regeneration happens automatically: a git-watch routine reacts per commit, and a weekly routine does a full sweep, which also rewrites a document whose `Discrepancies` section still lists a claim its comment makes. Finished writer jobs are landed by a routine that takes only as many per pass as fit within its time limit; the rest wait, finished, for the next pass, so a large regeneration may complete over several passes — `/lazy-wiki.domain-sync` is the manual equivalent for a checkout without it, or for right after a `/lazy-wiki.knowledge-sweep` backfill.

---

## Can I rewrite a domain document that counts as current?

Yes, with `--force` on `/lazy-wiki.domain-sync`. It takes three forms: `--force <document path>` for one document, `--force <group-key>` for every document of a group, and `--force --all` for the whole tree. The document path is relative to the directory that holds `.claude/lazy.settings.json`. A bare `--force` is refused with the three forms named, so it never falls back to the whole tree.

Every form also rewrites the folder note of each group it touches, and any document of that group that is out of date anyway. Add `--daemon` to any form to queue the documents for the runtime daemon instead of writing them in your session. When the daemon runs in another checkout, nothing is queued; the report names that host and path, and you run the same command there.

---

## Do the generated domain docs' tags get consolidated the same way scope tags do?

Yes. The generated domain-doc tree is treated as its own reserved tag surface — `domains` — alongside every configured wiki scope. A relink's tag-canon step (and the weekly `lazy-wiki.tag-normalize` routine) passes over every surface including `domains` when `wiki.domains` is configured, so the `wiki.tag-curator` expert judges and consolidates the domain docs' axis values into the same `docs/tags.md` dictionary a wiki scope's values land in — a value settled on one surface is available for the other to reuse, though each surface is still judged on its own, since two surfaces may legitimately spell the same idea differently. The one difference from a wiki scope: the `domains` surface has no topics index, so its canon pass never rebuilds one.

If a generated doc carries a `wiki/<axis>/…` tag whose axis is not declared in `wiki.tag_axes`, `/lazy-wiki.audit`'s domains section reports it as a report-only `WARN` finding naming the axis and the first doc carrying it — the fix is the same as for a wiki scope's `unknown-axis` finding: either declare the axis via `/lazy-wiki.configure vault`, or regenerate the doc via `/lazy-wiki.domain-sync` so it drops the stale tag.

---

## What does `/lazy-wiki.knowledge-sweep` do, and does it work for languages other than Python?

It backfills and grows the domain-groups dictionary. The sweep reads the code that the globs of `wiki.domains` name, in whatever language each file is written, and collects the parked `Domain(unfiled):` blocks. It clusters them by subject, settles the finest sensible cut of groups, writes the accepted groups into the dictionary (creating the dictionary when the repo has none), and has the language plugin that owns each file write or refile the `Domain(<group>):` and `Contract:` blocks. It then verifies the result and commits. Every group it adds or renames is reported back so you can overrule a name or a boundary afterwards.

It needs `wiki.domains` configured (`/lazy-wiki.configure domains`) and at least one language plugin enabled for the code those globs name. A file that no enabled language plugin claims, or one a language plugin cannot parse, is reported with its reason and left unmarked; the sweep never treats such a file as holding no knowledge. The sweep and the dictionary check used to live in the Python plugin and were Python-only; they now belong to the wiki plugin and are language-neutral.

---

## `/lazy-wiki.domain-sync` reports `unknown_groups` — what do I do?

It means code carries `Domain(<group>)` markers whose group key is not listed in the domain-groups dictionary, so that group's doc is skipped this run rather than generated under an unrecognised name. Either add the group to the dictionary by hand and re-run, or run `/lazy-wiki.knowledge-sweep` before the next sync. The sweep settles the groups without asking, writes them into the dictionary, refiles the markers under them, and reports the groups so you can overrule a name or a boundary. The sweep is the better route when several groups turn up at once, when markers sit under `Domain(unfiled):`, or after a dictionary rename left the old group name behind in the code.

---

## `/lazy-wiki.domain-sync` reports `untitled_blocks` — what do I do?

Each `Domain(…)` block becomes one document, named after the block's title. A block that does not open with a `# # <title>` line has no title, so it gets no document this run. Add the title line to the block in the code and re-run `/lazy-wiki.domain-sync`.

---

## `/lazy-wiki.domains` says "not a document of" a group — why?

The `<doc-slug>` you passed names no file in that group's folder. Query the group with just its key to get the folder note's `Documents` list, take the slug from there, and ask again.
