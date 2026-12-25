---
description: "Run when the operator asks what lazycortex-wiki can do, how the semantic wiki gets built, curated, or asked a question, or which verb sets up a scope — lists the wiki surface: install / configure / relink / query / audit / domain-sync, plus the curator, seeker, gatherer, and domain-spec-writer agents those skills dispatch."
execution-discipline-waiver: "static help text — no executable steps"
---
Output the block below verbatim to the user. Do not summarize, rephrase, or add commentary. Do not invoke any tools. Do not log this run.

---

**lazycortex-wiki** — curated, LLM-navigable semantic wiki over a markdown+code base. A curator expert maintains one-line summaries, hierarchical topic tags (`wiki/<axis>/<value>` in `tags:`), and glossed See-also links on every node; a topic-index tree (`topics.md`) provides a categorical entry point. Git-watch and weekly full-scan routines keep everything in sync incrementally.

**Skills** (invoke as `/<name>` or via Skill tool):

`<wiki-cli>` stands for the wiki plugin's `bin/lazycortex-wiki` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-wiki/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-wiki/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

- `wiki.install` — bootstrap the plugin: create config directories, register the `wiki` settings section, register the git-watch (changed + deleted files) and weekly-scan routines, compose the `wiki.curator` expert, sync `lazy-wiki.navigation` rule to the consumer's rules directory, then point you at `/lazy-wiki.configure` for the first scope.
- `wiki.configure` — interactive wizard (one question at a time) to create or edit a scope: scope id, path globs (markdown and/or code), optional exclude paths, tag axes, topics-index path. Writes the scope entry to `lazy.settings.json[wiki.scopes]`. Invoked as `/lazy-wiki.configure domains`, configures domain-spec generation instead (`wiki.domains`: code globs, dictionary, output tree, language) and seeds the dictionary skeleton. Invoked as `/lazy-wiki.configure mirror`, registers a `mirror` block on an existing scope (source url/branch, source globs, excludes, mirror directory) so a foreign repo's markdown is mirrored into the vault as ordinary wiki nodes. Invoked as `/lazy-wiki.configure terms`, creates, edits, or removes a terms-dictionary scope (which documents it serves, the dictionary directory with one file per term, which documents are term sources), registers that scope's scan routine, and on creation queues one curator pass over the documents the scope already covers. Invoked as `/lazy-wiki.configure structure`, configures the structure map's depth profiles and exclusions and registers its three scan routines.
- `wiki.relink` — daemon-free relink of one wiki scope: computes the relink plan, dispatches the wiki curator per node, rebuilds `topics.md`, and commits under the operator identity.
- `wiki.query` — associative Q&A over the wiki graph: a thin dispatcher that runs a per-scope `seeker` subagent to pick entry points from `topics.md`, then a single `gatherer` subagent to traverse glossed See-also links and synthesise the answer — keeping the large index and node bodies out of the main session.
- `lazy-wiki.audit` — read-only integrity audit across a scope: orphan topics, broken See-also links, dangling `@`-prefixed links, topic-index desync, missing summaries, stale glosses, unknown axes, near-duplicate axis values, broken `<wiki>` blocks in code, overlapping scopes, mirror wiring (missing mirror dir, uncovered `mirror_path`, stale source clone, local edits a sync would erase); plus repo-level domain checks (missing dictionary, unknown groups/docs, stale `domain_hash`, routine mismatch) and per-scope terms checks (divergent, missing, duplicate, and dead terms, term-file format, scope wiring, documents still carrying a legacy `## Terms` section), plus structure-map checks (map vs tree drift, depth-profile conformance, routine wiring). Run it by hand as `/lazy-wiki.audit` whenever the wiki misbehaves; it writes nothing — each finding names its repair route, and the index/link repairs are `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> doctor --apply` (which the daily `lazy-wiki.doctor-apply` routine already runs).
- `wiki.domain-sync` — daemon-free domain-spec regeneration: computes the domain plan, dispatches the domain-spec writer per changed group, removes orphaned docs, rebuilds `domains.md`, and commits under the operator identity. `--force <document path>`, `--force <group-key>` or `--force --all` rewrites documents that count as current; adding `--daemon` queues them for the runtime daemon instead.
- `wiki.knowledge-sweep` — backfill `Domain(…)` and `Contract:` markers across the code the domain tooling reads, in any language an enabled language plugin covers: grows the domain-groups dictionary from parked `Domain(unfiled):` blocks, dispatches the owning language plugin's writer agents per file, refiles block headers under the settled groups, and commits what the run changed.
- `wiki.domains` — query the generated domain-spec tree for a group's doc section or a term across the whole tree, without loading the whole group doc or the tree into context.
- `wiki.terms` — consult the scope's terms dictionary before naming a concept: look up one term's definition and link target, check a name you are about to coin against the terms already taken, or list every term of a document's scope with its link target so the document's uses of terms can be linked. Never writes to the dictionary.
- `wiki.structure` — resync or query the project-wide structure map (`docs/structure.md`): `rebuild` walks the tracked git tree and rewrites it, `query [<path>]` returns just the slice under `<path>` without loading the whole file into context.

**Agents** (dispatched by skills/routines, not invoked directly):

- `lazy-wiki.curator` — curates each node's summary, topic tags, and See-also links (classify + link phases); applies via `apply-node` and commits.
- `lazy-wiki.seeker` — read-only retrieval: reads one scope's `topics.md` and returns the entry points relevant to a `/lazy-wiki.query` question (paths verbatim).
- `lazy-wiki.gatherer` — traverses the graph from those entry points (See-also + on-demand backlinks), reads only relevant nodes, and synthesises the `/lazy-wiki.query` answer.
- `lazy-wiki.structure-curator` — owns `docs/structure.md`: on `curate`/`rename` it applies one path change to the map and commits; on `report` it returns where the map and the tree have drifted apart. Never edits the files it describes.
- `lazy-wiki.terms-curator` — owns the terms dictionary and the term links in documents: on `curate` it reads a batch of documents, adds, widens, renames, or splits terms, names every use of a term that still lacks a link, and hands the operations to `terms-write`, which writes the term files and the links and commits them together; on `report` it returns where documents and dictionary have drifted apart. It never edits a file itself.
- `lazy-wiki.domain-spec-writer` — writes one domain group per job: a document for each changed `Domain(…)` block (the block in full plus the code-verified behaviour of its mechanism, Related links, discrepancies marked) and the group's folder note, returned as files; dispatched by the domain routines and `/lazy-wiki.domain-sync`, landed and committed by `domain-collect` / `domain-land`.

**Commands**:

- `lazy-wiki.help` — this listing.

**Rules:**

- `lazy-wiki.navigation` — discovery and navigation contract for the curated semantic wiki: when to query it instead of reading sources, how to follow glossed links and find backlinks.
- `lazy-wiki.structure` — pointer to the project-structure map; consult before placing a new file or when asked where something lives in the repo.

**Manual runs** (no daemon needed): mirror sync is a plain CLI call from any session — `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> mirror-sync <scope-id>` fetches the source, syncs the mirror, and commits; `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> mirror-plan <scope-id>` prints the dry-run plan as JSON. The daemon counterpart is the `lazy-wiki.mirror-sync.<scope-id>` schedule routine registered by `/lazy-wiki.install`. `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> terms-apply <document> --from "<word>" --to "<term>"` applies a terminology decision you have already made to one document — whole-word, prose only, never frontmatter, fences, inline code, link targets or the `# See also` block — and refuses on a document under an open review round or inside a mirror tree. `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> terms-sweep --dispatch [--scope <id>] [<path>...]` queues one terms-curator job per directory of the terms scopes' documents (or of one scope's), in the checkout where the daemon runs (elsewhere it queues nothing and names that checkout); without a daemon, `/lazy-runtime.tick --drain` runs the jobs.

<!-- help-block:start -->
**Documentation:**

- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-wiki/help/troubleshooting.md) — Common failure modes across lazycortex-wiki skills — symptoms, likely causes, and fixes.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-wiki/help/faq.md) — Answers to common questions about setting up and removing scopes, running relinks, mirroring foreign repos, querying the wiki, the terms dictionary, the structure map, the domain-spec tree, the tag-values canon, and the wiki's own writing language.

Offline copy at `~/.claude/plugins/cache/.../plugins/claude/lazycortex-wiki/help/`.
<!-- help-block:end -->
