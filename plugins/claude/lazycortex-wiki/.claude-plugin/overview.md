## Why this plugin

`lazycortex-wiki` turns a flat markdown- and code-base into a curated, LLM-navigable semantic wiki. On every node (markdown document or code file) a curator expert maintains a one-line summary, hierarchical topic tags, and a glossed See-also section; at the scope level it maintains a topic-index tree. Connections are kept in sync incrementally via two git-watch routines (one reacts to changed nodes per commit; one prunes dangling See-also links when a node is deleted) and a weekly full-scan routine (a rescan for missed changes). The primary consumer is not a human but an LLM agent: glosses let the agent decide whether to open a linked node without opening it, and summaries make graph traversal cheap.

## Who it's for

- Developers and teams who want an LLM-navigable knowledge layer over their codebase or documentation without migrating to a dedicated wiki tool — everything materialises as plain markdown and code comments.
- Developers who want a curator specialist that builds and maintains the wiki incrementally as part of their normal git workflow.

## Blocks

- **curation** — Per-node curator dispatch: curate one node's summary, topic tags, and See-also links; update the topic index. Members: lazy-wiki.relink.
- **query** — Associative Q&A over the wiki graph. `/lazy-wiki.query` dispatches a per-scope `lazy-wiki.seeker` to pick entry points from the topic index, then a single `lazy-wiki.gatherer` to traverse glossed See-also links and synthesise the answer — the large index and node bodies stay in the subagents' contexts. Members: lazy-wiki.query.
- **audit** — Integrity checks across the scope: orphan topics, broken links, missing summaries, stale glosses, unknown axes, overlapping scopes. Members: lazy-wiki.audit.
- **install-and-audit** — Bootstrap lazycortex-wiki in your project: create scope config, register routines, compose the wiki.curator expert, sync the navigation and structure rules. Members: lazy-wiki.install, lazy-wiki.configure, lazy-wiki.audit, lazy-wiki.help.
- **structure** — One repo-wide map, `docs/structure.md`, of what lives where. `/lazy-wiki.structure rebuild` walks the tracked tree and rewrites it; `/lazy-wiki.structure query [<path>]` returns just the slice a caller needs; three git-watch routines dispatch a curator that keeps the map current per commit (added, deleted, and renamed paths — a content edit never changes the tree's shape, so modifications are deliberately not watched), wired by `/lazy-wiki.configure structure`. Members: lazy-wiki.structure.
- **terms** — One dictionary per scope so a concept never grows a second name. A writing expert asks `/lazy-wiki.terms` for the repository's agreed word before coining one; a curator fills the dictionary from finished documents on a git-watch routine, and the terms section of `/lazy-wiki.audit` reports where documents and dictionary have drifted apart. Members: lazy-wiki.terms.
- **domains** — Query the generated domain-spec tree (`docs/domains/` by default, materialized from code's `Domain(…)` markers) for a group's doc section or a term across the whole tree, without loading the whole group doc or the tree. Members: lazy-wiki.domains.

## Requirements

- **Claude Code** with plugin support.
- `lazycortex-core` plugin (declared dependency) — supplies the expert runtime, routine registry, and repo resolver.

## Quick start

1. Install the plugin (`/plugin install lazycortex-wiki@lazycortex`).
2. Run `/lazy-wiki.install` to compose the terms, structure, and tag curator experts, and sync the navigation rule; the wiki routines and the wiki.curator expert are registered once the first scope exists.
3. Run `/lazy-wiki.configure` to create your first scope (paths, tag axes, topics index location).
4. Run `/lazy-wiki.relink <scope-id>` to curate all nodes in the scope and build the initial `topics.md`.
5. From then on the git-watch routine handles incremental updates on each commit automatically where the runtime daemon runs (without it, fire the routines with `/lazy-runtime.tick`).
