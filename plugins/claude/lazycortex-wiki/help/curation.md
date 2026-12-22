---
chapter_type: block
summary: "Curate wiki nodes with /lazy-wiki.relink or daemon routines: the curator classifies and links, the tag-curator consolidates tag vocabulary."
last_regen: 2026-12-22
diagram_spec:
  anchor: "How the pieces fit together"
  request: "Flow diagram showing /lazy-wiki.relink driving the curation block: (1) relink-plan produces classify[], link[], drop[] lists; (2) curator agent runs classify per node via apply-node; (3) normalize-tags consolidates the tag vocabulary via tag-apply (retag plus dictionary rewrite) — dispatched to the tag-curator agent, once per configured surface; (4) build-index rebuilds topics.md; (5) curator agent runs link per node via apply-node; (6) prune-node drops dangling See-also lines for each path in drop[]; (7) relink-commit commits exactly the paths every writer recorded in a touch ledger (including the tag-values dictionary) plus the scope's index, records the wiki_synced_sha anchor, and leaves unledgered changes out. Show that the curator agent is dispatched twice (classify phase, link phase) and is distinct from the tag-curator agent dispatched for normalize-tags, that prune-node is a deterministic primitive with no agent dispatch, and that the skill owns the single commit."
source_skills:
  - lazy-wiki.relink
  - lazy-wiki.curator
  - lazy-wiki.tag-curator
source_sha: 0b87ad73fdbd763975da7d809423a6817a62ae98
surface_sha: 5bd5600f0e14427c932db0327318d3f51a0ac4ce7adc104d8fddf9d56fc88dd4
---
# Curation

When you run `/lazy-wiki.relink`, you get a fully curated wiki scope without needing the runtime daemon. Every changed node receives a one-line summary and hierarchical topic tags (so it shows up in the scope's topic index), then a See-also section whose entries are glossed with the target's summary (so an agent can judge relevance without opening the target file). Nodes deleted since the last run have their dangling See-also links dropped from the rest of the scope. The entire process runs synchronously in the current Claude Code session and ends with a single atomic commit.

## What's in this block

Three pieces share this work. `/lazy-wiki.relink` is the orchestrator: it computes what to process, fires the right agent for each node or surface, prunes links to deleted nodes, rebuilds the topic index at the right moment, and makes the commit. `lazy-wiki.curator` is the per-node expert: it reads each changed node in place, applies editorial judgment, and writes the result directly to the file via a deterministic primitive — `apply-node` in a session, `apply-batch` on the daemon — and never hand-edits. `lazy-wiki.tag-curator` is the per-surface expert: once all of a run's node writes land, it looks at a scope's (or the domain-doc tree's) whole tag vocabulary at once, decides which values are synonyms or subtypes of one another, and applies that canon via the deterministic `tag-apply` verb, which retags the surface and rewrites the dictionary — a job the classifying curator no longer does. The three pieces are cleanly separated: the skill owns the index rebuilds, the deletion pruning, and the commit (which carries only what this run's writers recorded in a touch ledger); the curator owns every write to node summaries, tags, and links; the tag-curator owns the vocabulary canon and the advisory dictionary that records it. Both curators write in one language throughout a run — resolved once from `wiki.language` if you set it, falling back to the repo-wide `language` key, then English — so a node's summary, its See-also glosses, and the tag-values dictionary never mix languages inside the same relink; existing prose already in another language is never retranslated on a later pass, only newly-written sections follow the resolved language. A widely known English term (URL, e-mail, API) keeps its English spelling in the curator's prose rather than being translated or replaced by a descriptive phrase, so a question that names the term still finds it in the catalog.

`<wiki-cli>` stands for the wiki plugin's `bin/lazycortex-wiki` file — the copy of the plugin your session loaded, which the skill and both agents reach through the plugin root they were started from (`plugins/claude/lazycortex-wiki/` in a checkout that authors the plugin). Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

The same curation logic runs autonomously when the runtime daemon is active. On every commit, the `lazy-wiki.scan` routine watches changed files and feeds each one through `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> process-file` (classify + link for a batch of changed nodes, written and committed through the deterministic `apply-batch` verb). A companion `lazy-wiki.scan-deletes` routine watches for deleted files and feeds each one through `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> prune-node` — a deterministic pass with no curator dispatch at all, since a deleted file has no content left to classify. Vocabulary consolidation runs on its own weekly cadence: the `lazy-wiki.tag-normalize` routine fires `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> tag-tick` every Monday at 06:00, dispatching the `wiki.tag-curator` agent once per configured scope (plus the `domains` surface when `wiki.domains` is configured) to judge that surface's canonical axis-value set, apply it via `tag-apply`, and rewrite the tag-values dictionary. Every Monday at 04:00 the `lazy-wiki.relink-weekly` routine fires `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> relink-all` with no scope id — the scope id is an optional argument, and omitting it walks every configured scope in turn, printing one JSON result line per scope. Each scope's nodes get re-classified and every surface's vocabulary gets re-normalized in the same pass — useful for catching drift and stale links between the two weekly routines and whatever the daily incremental passes missed. Naming a specific scope id still works if you ever run `relink-all` yourself; naming an unknown scope id still exits with an error either way.

## When you'd use this

- You want the LLM-navigable wiki layer in place immediately, without waiting for the background daemon to process a backlog.
- A batch of files changed (code refactor, docs overhaul, imported content) and you want all summaries, tags, and See-also links updated in one go before the next review.
- You are working in a project that runs without the runtime daemon and need the wiki to stay current after each session's changes.
- You need to force a full rescan of a scope — for example after a rebase or a `reset --hard` that orphaned the previous sync anchor.
- A file you deleted was linked from other nodes and you want those dangling See-also lines cleaned up in the same run, not left to rot.
- The daemon is running and you want to understand what it does automatically: classify + link per changed node on each commit, link pruning per deleted node, tag-vocabulary consolidation per surface on its own weekly tick, and a full rescan across every configured scope on the weekly sweep.

## How they work together

You invoke `/lazy-wiki.relink [<scope-id>]`. If you omit the scope id, the skill lists the configured scopes and asks you which to process. Scopes are created and edited with `/lazy-wiki.configure` — see the paths and tag axes you set there, and the topics-index path it derived.

The skill starts by running `relink-plan`, which inspects the `wiki_synced_sha` anchor stored in `topics.md` and returns three path lists — nodes to classify (new or modified), nodes to link (whose summary or neighbours changed), and nodes to drop (deleted since the anchor). The plan operates in one of three modes: `initial` (no anchor yet — process everything), `incremental` (delta from the anchor to HEAD), or `anchor-lost` (the anchor commit became unreachable; the plan falls back to a content-hash backstop). You do not need to choose the mode; the plan decides automatically.

**Classify phase.** Before dispatching, the skill resolves the scope's effective axis list: the repository-wide `wiki.tag_axes` vocabulary — set once per repo, not per scope, via `/lazy-wiki.configure vault` — narrowed to whatever the scope's own `tag_axes` entry names. An absent or empty narrowing means the scope uses the full vault vocabulary; an axis outside the vault's set was never valid to begin with, and one outside the scope's narrowing is not the curator's to assign there. This resolved list, not a scope-local vocabulary, is what gets handed to the curator. For each node in the classify list, the skill dispatches `lazy-wiki.curator` as a synchronous subagent. The curator reads the real node on disk, chooses a `wiki_summary`, `wiki/*` topic tags, and connector phrases, then applies them itself via `apply-node` — which grafts the summary, tags, and connectors into the node's frontmatter or `<wiki>` block. The skill does not touch node content at all.

**What the curator actually decides.** The `wiki_summary` is one sentence describing what the node IS (not what it contains) — it doubles as the gloss shown wherever another node links here, so it is copied verbatim rather than paraphrased at link time. Topic tags are assigned only on the axes that apply to the node, and on each applicable axis the node takes every value that fits it, not just the first one (a node covering several topics or mechanisms carries all of them). Axes that describe every document, such as product, category, or doc-kind where your vocabulary declares them, go on every node. Tags come only from the resolved axis list described above — an axis outside it is not the curator's to assign; when a scope already has classified nodes, the curator anchors to the values already in use for each axis and reuses a fitting one instead of coining a synonym, which is what keeps a scope's tag vocabulary from drifting sideways between individual classify passes (the tag-curator's normalise phase below handles the drift that still accumulates across a whole surface). Alongside the summary and tags, the curator also writes `wiki_connectors` — a handful of short phrases pulled from the node's content that expose linkable facets beyond the one-line summary (key concepts, entities, relationships a *different* node might match on when deciding whether to link here). Connectors are optional and can be empty; they exist purely to widen what a later link pass can find.

**Overriding curation with pins.** You can steer the curator on a specific node by hand, without waiting for it to guess right. Setting `wiki_pinned_topics` or `wiki_unrelated_topics` in a node's frontmatter forces or forbids specific topic tags on the next classify pass; `wiki_pinned_links` or `wiki_unrelated_links` do the same for specific See-also targets on the next link pass. Pins are vetoes: the curator applies them unconditionally in both directions, even against its own judgment. This is the mechanism to reach for when a node keeps losing a tag or a link you know belongs, or keeps picking up one that doesn't.

**Normalise phase.** After all classify writes land, the skill consolidates tag vocabulary across *every* configured surface — every scope in your project, plus the `domains` surface (the generated domain-doc tree) when `wiki.domains` is configured — not only the scope you invoked. A relink is the moment the vault's whole vocabulary gets reconciled, and two surfaces may legitimately spell the same idea differently, so each is judged on its own. For each surface, the skill collects the current census of tag values and dispatches `lazy-wiki.tag-curator` — a different agent from the classifying curator — to judge a canonical axis-value set for that surface alone. The tag-curator examines the collected vocabulary, builds an alias map (merging synonyms, nesting subtypes) and glosses every value the dictionary does not yet record, then hands both to `tag-apply` — which rewrites every affected node's tags on that surface in one pass and brings the advisory tag-values dictionary in line, so a later classify pass reuses a settled value instead of coining a synonym beside it. The dictionary path comes from `wiki.tags.dictionary` in your settings, or `docs/tags.md` when that key is unset. An empty alias map is valid; `tag-apply` skips the retag but still reconciles the dictionary. The verb refuses to write anything when a value that needs a gloss has none, so the tag-curator supplies a gloss for every new value. Every rewrite opens the dictionary file with the same fixed heading and introductory paragraph, and the verb — not the tag-curator — owns that opening, the section layout (one section per axis, one bullet per value), and which entries are kept; the tag-curator only supplies the alias map and the glosses, in the vault's resolved language.

**Index rebuild.** The skill rebuilds `topics.md` once for the relinked scope, after the normalise pass and before linking — this produces the freshly populated catalog the link phase reads. It also rebuilds the index for any *other* configured scope whose normalise pass changed something, so a scope this run only retagged (not classified or linked) isn't left with a stale catalog; the `domains` surface has no topics index and is never rebuilt. The scope's own topics-index file — the path you set for `topics_index` in `/lazy-wiki.configure`, or any file carrying `wiki_role: topics-index` in its frontmatter — is recognised as the index and never treated as a curatable node, so a relink can never write a summary and See-also section into the file the next index rebuild is about to overwrite wholesale.

**Link phase.** For each node in the link list, the skill first computes a ranked shortlist of topic-overlapping candidates, then dispatches the curator to judge them against the node's content. The shortlist is a starting point, never a closed set: the curator verifies those candidates first, but keeps scanning the rest of the `topics.md` catalog for anything the ranking missed — a target the shortlist under-ranked but the node's content plainly justifies is still eligible for See-also, and one the shortlist favored but the content doesn't support gets dropped. Every kept target is glossed from its `topics.md` entry (verbatim summary — no paraphrase) before the `see_also` section is applied via `apply-node`. An empty shortlist means the overlap scorer found nothing close enough for this node yet, not that no related nodes exist — the curator falls back to selecting targets from the full `topics.md` by judgment, the same fallback it uses when no shortlist was computed at all.

**Prune phase.** For each path in the drop list, the skill runs `prune-node` — a deterministic primitive, no curator involved — which drops any dangling See-also line elsewhere in the scope that still points at the now-deleted node. The index rebuild already dropped the node from `topics.md` itself; this phase cleans up the links pointing *at* it.

**Commit.** Every writer of the run — each curator's `apply-node`, each tag-curator's `tag-apply`, every index rebuild and prune — records the paths it wrote in one touch ledger kept outside the repository. At the end the skill calls `relink-commit`, which records the new `wiki_synced_sha` anchor at the `HEAD` the pass ran against and makes a single atomic commit under your operator identity of exactly the ledger's paths plus the scope's index — never a file someone else left changed in your working tree. The verb reports any wiki files that changed outside this run as unledgered; the skill lists them in its report and leaves them uncommitted for you to commit or discard. If an idempotent re-run produced no byte changes, no empty commit is created.

If the curator or tag-curator reports an error for a specific node or surface (malformed input, a refused `apply-node` or `tag-apply`), the skill skips it, continues with the rest, and surfaces the error in the report. The skipped node or surface is picked up on the next relink.

**Daemon paths.** When the runtime daemon is active, curation happens without any `/lazy-wiki.relink` invocation. The `lazy-wiki.scan` routine watches every commit for changed files and calls `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> process-file` for each one — the curator runs in tail-on mode and a job can carry a batch of nodes of one scope and one kind. The curator receives the whole batch as text in its first message, decides every node independently, writes all decisions in a single answer, and hands them to `apply-batch`. That verb checks each decision against its node, writes and commits every node on its own, and chains the linking phase for each classified node; a node it refuses reports its own reason while the rest of the batch still stands. The curator never edits a node by hand and never calls `apply-node` on this path. A batch link job is stricter than an in-session one: See-also targets come only from each node's own candidate list and its pinned links, and `apply-batch` refuses a target outside them. The `lazy-wiki.scan-deletes` routine watches every commit for deleted files and calls `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> prune-node` for each one — no curator dispatch, since there is no content left to judge; it drops dangling See-also links, rebuilds `topics.md`, and commits on its own. The `lazy-wiki.tag-normalize` routine calls `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> tag-tick` every Monday at 06:00, dispatching the `wiki.tag-curator` agent once per configured scope (plus the `domains` surface when configured) — each dispatch judges that surface's canonical axis-value set, applies it via `tag-apply`, and rewrites the tag-values dictionary; this is now the primary mechanism for keeping vocabulary consolidated on a live daemon, running on its own schedule regardless of whether any node changed that week. The `lazy-wiki.relink-weekly` routine calls `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> relink-all` on a cron schedule (Mondays 04:00) with no scope id, so one run sweeps every scope configured in your project — one JSON result line per scope — dispatching a classify job for every node in each scope regardless of change, and running the same per-surface normalise pass `tag-normalize` runs on its own; this routine's job is a full node re-classification, not merely vocabulary drift. All four routines are seeded by `/lazy-wiki.install` and managed by the core runtime; you do not invoke them directly.

## Common adjustments

**Scope not recognised.** If `/lazy-wiki.relink` reports "unknown scope", the scope id is not in your wiki settings. Run `/lazy-wiki.configure` to create or correct it, then re-invoke.

**Anchor lost after a rebase or reset.** The plan detects this automatically and switches to `anchor-lost` mode using a content-hash backstop. The run proceeds normally and records a fresh anchor at the end — you do not need to do anything.

**Tag vocabulary is drifting.** The normalise pass — the `wiki.tag-curator` agent's job, not the classifying curator's — runs automatically on every relink, and it sweeps *every* configured surface (every scope plus the `domains` surface when configured), not just the scope you invoked; two surfaces may legitimately spell the same idea differently, so each is judged on its own. Invoking `/lazy-wiki.relink` on any scope triggers a fresh consolidation pass across the whole vault. On a live daemon you don't even need to invoke a relink — the `lazy-wiki.tag-normalize` routine runs this same per-surface consolidation every Monday at 06:00, independent of the `lazy-wiki.relink-weekly` full rescan, so most projects never need to trigger it by hand. Every consolidation pass also rewrites the advisory tag-values dictionary — `docs/tags.md` by default, or the path set under `wiki.tags.dictionary` in your settings — which records what each canonical value covers so a later classify pass reuses it instead of coining a synonym. The dictionary is maintained entirely by the tag curator; it is not meant to be hand-edited.

**Curator output is in the wrong language.** Every piece of prose a curation pass writes — a `wiki_summary`, a See-also gloss, a connector phrase, the tag-values dictionary — follows one language resolved once per run: `wiki.language` when you set it, otherwise the repo-wide `language` key, otherwise English. Set or change it with `/lazy-wiki.configure vault`. Prose that already exists in another language is never retranslated by a later relink or daemon pass — only sections a curator writes fresh pick up the resolved language, so a scope started before the language was set may carry a mix until its nodes are re-classified. The tag-values dictionary's opening heading and paragraph are the one exception to "freshly written always matches the resolved language": they come from a small set of pre-translated wording rather than being composed by the curator, so a resolved language without its own translation falls back to English for just that heading and paragraph — every gloss and summary elsewhere in the dictionary, and everywhere else in the wiki, still follows your configured language.

**A node keeps losing (or picking up) a tag or a link.** Set the corresponding pin directly in the node's frontmatter — `wiki_pinned_topics` / `wiki_unrelated_topics` for tags, `wiki_pinned_links` / `wiki_unrelated_links` for See-also targets. Pins are vetoes the curator honours unconditionally, so this is the fix when the curator's judgment consistently disagrees with what you know to be right for that node.

**Selecting a specific scope.** Pass the scope id directly: `/lazy-wiki.relink <scope-id>`. The skill skips the interactive prompt.

**Topics index no longer needs a manual exclusion.** You used to have to add the scope's topics-index path to `exclude_paths` in `/lazy-wiki.configure` yourself, or the curator would treat the index as an ordinary node — writing a summary and See-also section into it that the next index rebuild silently erased. The index is now recognised automatically by its configured path or by a `wiki_role: topics-index` frontmatter marker, ahead of every other check, which also covers a renamed index or a neighbouring scope's index caught by the same globs. Any existing `exclude_paths` entry for the index is harmless to keep.

**The report lists unledgered paths.** These are wiki files changed in your working tree that no writer of the run recorded — a hand edit or another session's work. They are left out of the relink commit on purpose; commit or discard them yourself.

**Daemon routines not seeded.** If `lazy-wiki.scan`, `lazy-wiki.scan-deletes`, `lazy-wiki.tag-normalize`, or `lazy-wiki.relink-weekly` are missing from your settings, run `/lazy-wiki.install` — it seeds all four (absent-only, so existing configuration is untouched).

## How the pieces fit together

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  relinkSkill["/lazy-wiki.relink skill"]
  relinkPlan["relink-plan: classify[], link[], drop[]"]
  curatorClassify["curator agent, dispatch 1: classify per node"]
  applyNodeClassify["apply-node: writes classify result, records touch ledger"]
  tagCuratorAgent["tag-curator agent: normalize-tags, once per configured surface"]
  tagApply["tag-apply: retag plus dictionary rewrite, records touch ledger"]
  buildIndex["build-index: rebuild topics.md"]
  curatorLink["curator agent, dispatch 2: link per node"]
  applyNodeLink["apply-node: writes See-also links, records touch ledger"]
  pruneNode["prune-node: deterministic primitive, no agent dispatch, drops dangling See-also lines for each path in drop[]"]
  relinkCommit["relink-commit: skill owns the single commit, exactly the ledgered paths incl. tag-values dictionary plus scope index, unledgered changes left out"]
  syncedShaRecorded["wiki_synced_sha anchor recorded"]

  relinkSkill -->|runs| relinkPlan
  relinkPlan -->|classify list| curatorClassify
  curatorClassify -->|applies via| applyNodeClassify
  applyNodeClassify -->|classify done| tagCuratorAgent
  tagCuratorAgent -->|applies via| tagApply
  tagApply -->|vocabulary consolidated| buildIndex
  buildIndex -->|index rebuilt| curatorLink
  curatorLink -->|applies via| applyNodeLink
  applyNodeLink -->|link done| pruneNode
  pruneNode -->|drop list pruned| relinkCommit
  relinkCommit -->|records anchor| syncedShaRecorded

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef service fill:#1e4a5f,stroke:#4abce2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class relinkSkill entry
  class relinkPlan action
  class curatorClassify service
  class applyNodeClassify action
  class tagCuratorAgent guard
  class tagApply action
  class buildIndex action
  class curatorLink service
  class applyNodeLink action
  class pruneNode action
  class relinkCommit action
  class syncedShaRecorded success
```

## See also

- [install-and-audit](install-and-audit.md) — Bootstrap lazycortex-wiki in your project, compose the wiki.curator expert, and register the scan and weekly routines.
- [query](query.md) — Associative Q&A over the wiki graph built by this block.
