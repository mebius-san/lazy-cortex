---
chapter_type: block
summary: "Associative Q&A over the wiki graph — /lazy-wiki.query runs in dispatcher mode (seeker + gatherer subagents) when the Agent tool is available, and agentless mode otherwise."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How the query pipeline works"
  request: "Sequence diagram showing /lazy-wiki.query dispatching one seeker per scope in parallel to read topics.md and return entry points, then dispatching a single gatherer to traverse See-also links depth-first and return a synthesised answer block back to the skill, which presents the answer and entry-point seed to the user."
source_skills:
  - lazy-wiki.query
  - lazy-wiki.seeker
  - lazy-wiki.gatherer
source_sha: 2991a5978a5433e8169dbadfbbe395d95ebf5f50
surface_sha: 261313674b82bd2d47d8fb75fbca6ec62bf029f874f7ba1a2983b5e6071691e1
code_sha: 04a66559aa6ca8ecda326df080b512f73af4ca38a2858702b78920e39f18b0f5
---
# Wiki query

Asking a question about your codebase or documentation through `/lazy-wiki.query` gives you a synthesised, citation-backed answer sourced from the wiki graph — without loading the full topic catalog or every traversed document into your conversation. The skill runs in one of two modes, chosen automatically by whether the executing agent has the `Agent` tool: **dispatcher mode**, where a `lazy-wiki.seeker` picks entry points per scope and a `lazy-wiki.gatherer` traverses from them, keeping the large topic catalog and traversed node bodies in their own isolated contexts; and **agentless mode**, where the same lookup happens directly in the executing agent's own context because there is no subagent to hand it off to. Either way, you get back a grounded answer plus the entry points it started from, written in your project's configured language.

## What's in this block

- **`/lazy-wiki.query`** is the one entry point you call. It reads your wiki scopes, resolves the answer language, decides between dispatcher and agentless mode, validates what the seekers return, and presents the final answer together with the entry points it started from. It announces its four steps as a ledger so a skipped step is visible.
- **`lazy-wiki.seeker`** is the scope-level pick-list agent. One runs per configured scope, reads only that scope's `topics.md`, and returns a short ranked list of entry points (around eight at most) with a gloss and a one-line reason for each. It never opens node files or answers the question, and it may legitimately return nothing.
- **`lazy-wiki.gatherer`** is the traversal-and-synthesis agent. A single one runs per query, starts from the validated entry points, follows glossed See-also links (and backlinks when needed), and returns a grounded answer with a sources list. It is read-only and writes nothing.

You only ever call the skill. The two agents are dispatched by it and are never run by hand.

## When you'd use this

- Getting a concise explanation of a concept that is spread across multiple wiki nodes in your codebase.
- Finding out which modules, services, or documents relate to a given topic without manually reading the topic index.
- Tracking down the authoritative source for a design decision recorded in the wiki.
- Asking follow-up questions about your project's architecture using the curated, maintained knowledge layer rather than raw grep.
- Before falling back to grep or opening files by hand in a scope the wiki covers — once a wiki scope is installed, the shipped `lazy-wiki.navigation` rule makes `/lazy-wiki.query` mandatory first, not just convenient.

## How it fits together

You invoke `/lazy-wiki.query "<question>"`. Before anything else the skill finds the nearest directory at or above your working directory (within the checkout) that holds `.claude/lazy.settings.json`, and reads the wiki scopes declared there. If the file is missing or no scope is configured, the wiki counts as turned off in this project: the skill answers "The wiki is turned off in this project: no wiki scopes are configured.", recommends nothing, skips the remaining steps and stops. The question itself is not refused — when you still need an answer, it is answered from the sources directly instead of through the wiki. Otherwise it then resolves your project's configured answer language once, then decides which mode it's running in: if the agent executing it can call the `Agent` tool — the main session, or a subagent whose own tool list carries it — it runs **dispatcher mode**. If it's a one-shot context with no further fan-out capability (an expert job, or a subagent dispatched without `Agent`), it runs **agentless mode**, doing the same lookup itself because there's nowhere else to put it.

### Dispatcher mode

**Phase 1 — Seeking entry points.** The skill reads your wiki scope configuration and, for each scope that has a `topics_index` on disk, dispatches a `lazy-wiki.seeker` subagent in parallel. Each seeker receives the question, the resolved language, and the absolute path to its scope's `topics.md`. It reads that index — a structured tree of axis/value/node entries, each with a one-line summary — and returns the nodes most relevant to the question, ranked by apparent relevance with a short reason for each match — a short list of strong candidates (around eight at most), not the whole catalog. When the index shows a state badge on an entry, such as `[spec_stage: draft]`, the seeker copies it in front of the gloss, so you can see a node's state without opening it. The seeker never opens node files, follows links, or answers the question; it works entirely from the one index it was given, and an empty result is a valid outcome when nothing in that scope is relevant. When multiple scopes are configured, all seekers run simultaneously and their results are merged.

The skill then validates every returned path on disk and rebases it to a repo-relative form. Any path that doesn't exist on disk is dropped and noted so you can see what the seeker suggested but couldn't deliver.

**Phase 2 — Traversal and synthesis.** With the validated entry points in hand, the skill dispatches a single `lazy-wiki.gatherer` subagent, passing the same resolved language along. The gatherer opens each entry-point node in turn, scans its `# See also` section, and decides — from the gloss text alone — whether a linked node is relevant enough to follow. Glosses are one-line descriptions of the link target, maintained by the curator; they let the gatherer skip whole branches without reading them. Each link is resolved against the folder of the node that contains it, not the repository root. The gatherer is read-only and grounded: every claim in its answer traces to a node it actually read. It follows relevant links depth-first up to roughly three hops from any seed, also running backlink searches (grep) when "what points to this node" matters for the question. Once the frontier stabilises it writes a synthesised answer with inline source links, then a sources list naming every node it read. When a source's entry point carried a badge, the sources line repeats it after the link (for example `[spec_stage: draft]`), so you know the state of what the answer cites. If nothing relevant turns up, the answer says so plainly and the sources list is empty.

**Presenting the result.** The skill surfaces the gatherer's answer and sources verbatim, and appends the entry-point seed — path, gloss, and scope for each point — plus any dropped paths. You can see exactly where the traversal started and whether anything was filtered out.

Your session context sees only the entry-point list and the final answer — the seeker's `topics.md` catalog and the gatherer's traversed node bodies stay in their own isolated subagent contexts.

### Agentless mode

When there's no `Agent` tool to dispatch a seeker or gatherer to, the executing context does the same two steps itself: it reads each configured scope's `topics.md` directly and picks the entry points a seeker would, then reads those nodes and follows their glossed See-also links (falling back to a grep-based backlink search when needed) the way a gatherer would — bounded to what the question needs rather than an exhaustive walk. It keeps any state badge with the entry point's gloss and repeats it in the sources line, as the subagents do. It synthesises the same answer-plus-sources shape, in the same resolved language, and presents it the same way. Nothing about the output changes; only where the traversal happens does.

If no scope has a topic index on disk, or if no entry points are found, the skill does not compose the no-results message itself — it asks the wiki CLI for it, passing the resolved language: `"${LAZYCORTEX_PYTHON:-python3}" <path-to-wiki-cli> text query-no-results --lang <code>`. Whatever that command returns is what you see, so the wording stays centralised in one place instead of drifting between the two modes; a configured language with no phrasing of its own for this message comes back in English rather than as an empty or missing string. This applies in either mode — dispatcher and agentless both route through the same lookup.

## Common adjustments

- **Reading state badges.** If your scope's topic index lists a frontmatter key as a badge, entries carry it as `[<key>: <value>]` (for example `[spec_stage: draft]`). The badge travels with the entry point and the cited source, so a draft document is visibly a draft in the answer. Which keys appear is set per scope, but `/lazy-wiki.configure` does not ask for them: it carries an existing list over untouched and gives a new scope none. The list is seeded by a sibling plugin's install (the spec catalog's install seeds `spec_stage`) or written by hand.
- **Progress ledger.** The skill announces its four steps — load wiki config, resolve entry points, gather answer, present answer and seed — and marks each one as it runs, so a skipped step shows up. A step with nothing to do reports an explicit outcome such as `no-entry-points`; when no wiki scope is configured, the first step reports `no-scopes` and the other three are marked `skipped-wiki-off`.

- **Multiple scopes.** If your project has several wiki scopes (e.g. one for source, one for docs), dispatcher mode runs a seeker per scope in parallel; agentless mode reads each scope's index in turn. Run `/lazy-wiki.configure` to add, edit, or remove scopes and their `topics_index` paths.
- **Index out of date.** Both modes draw entry points only from `topics.md`. If a recently added node hasn't been indexed yet, it won't appear as an entry point. Run `/lazy-wiki.relink <scope-id>` to bring that scope's index up to date, or wait for the scheduled wiki routines. `/lazy-wiki.relink` is the daemon-free way to do this in-session. Each run handles one scope, which you name or pick when asked: it classifies and links the nodes changed since that scope was last synced, rebuilds its `topics.md`, and commits the result under your identity. Use it when you don't run the runtime daemon, or want to force a refresh right before a query.
- **Content from another repository.** A See-also link written as `@<repo-key>/…` is a retired cross-repo notation — the gatherer treats any link starting with `@` as dead and reports it unresolved rather than guessing at a target. To bring another repository's markdown into a scope so it participates in traversal normally, mirror it instead. `/lazy-wiki.configure mirror` only registers the mirror: it records the source repository and a local `mirror_path` on the scope, and adds `<mirror_path>/**` to the scope's `paths`. The clone and the file sync happen when the `mirror-sync` command runs, either by hand as `"${LAZYCORTEX_PYTHON:-python3}" <path-to-wiki-cli> mirror-sync <scope-id>` or through the routine that re-running `/lazy-wiki.install` registers. Each synced file is then an ordinary local node with ordinary local See-also links. `/lazy-wiki.audit` flags any surviving `@<repo-key>/…` link as `dangling-at-prefix` and tells you whether to rewrite it to the mirrored node's local path or drop it.
- **Answer language.** The skill resolves your project's configured language once, before dispatching anything, and hands that code to every seeker and gatherer it dispatches — a subagent can't read your settings for itself. The presented answer, the no-results fallback (sourced from the wiki CLI's canonical text table rather than composed by the skill), and the seeker/gatherer prose all come back in that language, with a language carrying no phrasing of its own falling back to English; paths, tags, frontmatter keys, and quoted identifiers stay verbatim regardless. The wiki's own language wins over the repository-wide one. `/lazy-wiki.configure vault` can set a wiki-specific language while none is recorded; it does not ask again about a recorded one.
- **Running inside an expert job or a subagent without fan-out.** These contexts have no `Agent` tool, so `/lazy-wiki.query` automatically falls back to agentless mode — nothing to configure. It's the same lookup, just without the isolated seeker/gatherer contexts, because there's no downstream context to protect.
- **Deciding whether a question is covered.** The `lazy-wiki.navigation` rule that ships with the plugin carries a `## Coverage` section listing each scope's `paths` globs; `/lazy-wiki.configure` rewrites that section whenever a scope is created or edited. That's what lets any agent working in the repo tell — without opening the wiki — whether your question falls inside a scope the wiki curates. When it does, the rule requires `/lazy-wiki.query` to run before Grep, Glob, or opening a file directly; grepping the scope blind, opening nodes one by one to find the relevant one, and answering from memory of an earlier session are each called out as the violation the rule forbids. Outside a covered scope, work continues normally.

## How the query pipeline works

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant skill as /lazy-wiki.query
  participant seekerA as Seeker — scope A
  participant seekerB as Seeker — scope B
  participant gatherer as Gatherer

  user->>skill: query + scopes

  Note over skill: dispatch seekers in parallel

  skill->>seekerA: read topics.md for scope A
  skill->>seekerB: read topics.md for scope B

  seekerA-->>skill: entry points — scope A
  seekerB-->>skill: entry points — scope B

  Note over skill: all entry points collected

  skill->>gatherer: traverse See-also links depth-first from entry points

  loop depth-first traversal
    gatherer->>gatherer: follow See-also link — load next node
  end

  gatherer-->>skill: synthesised answer block

  skill-->>user: answer block + entry-point seeds
```


## See also

- [curation](curation.md) — how nodes get their summaries, tags, and See-also glosses that the query block depends on.
- [domains](domains.md) — questions about a rule, mechanic or formula written as a `Domain(…)` comment in code are answered from the generated domain tree through `/lazy-wiki.domains`, not from a wiki scope; `/lazy-wiki.knowledge-sweep` (covered there) is what backfills those comments and their dictionary, and it plays no part in `/lazy-wiki.query`.
- [audit](audit.md) — check for missing summaries, stale glosses, or broken See-also links that would degrade query results.
