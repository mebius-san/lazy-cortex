---
description: Registry of markup roles — each callout, marker or tag role mapped to its type and tag, author and mandatory elements; read by audits, never attached to a job.
---
# Markdown: callout and tag registry

One of the parts of the core markdown protocol (`lazy-core.markdown-dispatcher-callouts`, `lazy-core.markdown-expert-signals`, `lazy-core.markdown-prose`, `lazy-core.markdown-edit-markers` with one file per marker style, and `lazy-core.markdown-registry`). This part is the registry the audits read.

Every markup shape an expert or the runtime writes into a document — a callout, a marker, a bare tag — belongs to exactly one **role**: a name protocols, rules, and playbooks reference instead of restating the concrete markup. This registry is the single place that maps each role to its concrete type + tag form, who authors it, and what the block must carry. A protocol or rule names the role; this registry draws it.

Grouped by the surface that writes it. Author is one of the closed set `dispatcher` (a runtime primitive, or the coordinator acting through its closed verb set), `expert` (a writer dispatched against a document), `operator` (a human editing the file by hand).

The rows of the coordinator and of the review writers' own callouts are drawn in `lazy-core.markdown-dispatcher-callouts` (§ Callout and tag registry rows); the expert signals of the spec catalog — decision statement, decision candidate, asset proposal, expert-authored question — in `lazy-core.markdown-expert-signals`. Every callout an agent writes carries its author's signature (`lazy-core.markdown-dispatcher-callouts` § Agent callout signatures); a `dispatcher` row written by a runtime primitive carries none.

## Specs

| Role | Type + tag | Author | Mandatory elements |
|---|---|---|---|
| Decision statement | `[!decision] #spec/decision` | expert (review writer) | thesis-line title; justification prose; optional `**Supersedes.**` line |
| Decision candidate | `[!decision-candidate]` | executing expert | one-line thesis naming the call taken; accept/reject `- [ ]` pair; the author's signature |
| Gate flip record | `[!gate]` (flip form) | dispatcher | gate key, `— flipped <date> (<reason>)` |
| Launch checkbox | `[!gate]` (checkbox form) | dispatcher | the rows' verb as title; one `- [ ] <label>` / `- [x] <label>` line per row; one footer behind a bare `>` |
| Halt notice | `[!failure]` | dispatcher | `asset halted: <reason>` |
| Conflict callout | `[!warning] Conflict with …` in `# Gates` | dispatcher | links to the conflicting documents in the title; a `- [ ] Resolve here` and a `- [ ] Not a conflict` row; a trailing `coherence: inner=` comment naming the inner document |
| Stage mirror tag | `#spec/<stage>` | dispatcher | — |

`[!gate]` carries two forms under one type, not two roles: a flip-record callout the gate primitive appends on every flip, and a launch-checkbox callout holding the rows of one verb, each a checkbox a human ticks to request the next expert job. The two never collide — a flip record's head line names the gate plus `— flipped …`; a checkbox callout's head line is the bare verb its rows share (in an older note, the bare label of its one row), nothing else.

## Requests

| Role | Type + tag | Author | Mandatory elements |
|---|---|---|---|
| Waiting banner | `[!hint] #review/in-process` | dispatcher | title line |
| Accepted notice | `[!success] #status/accepted` | dispatcher | — |
| Rejected notice | `[!warning] #status/rejected` | dispatcher | — |
| Request mirror tags | `#request/draft`, `#request/accepted`, `#request/rejected` | dispatcher | — |

## Review — dispatcher banners

State blocks the dispatcher repaints on every wake; never authored by a writer.

| Role | Type + tag | Author | Mandatory elements |
|---|---|---|---|
| State block: in process | `[!hint] #review/in-process` | dispatcher | title line |
| State block: finalizing | `[!hint] #review/finalizing` | dispatcher | — |
| State block: action needed | `[!caution] #review/action-needed` | dispatcher | — |
| State block: ready to approve | `[!success] #review/ready` | dispatcher | — |

## Review — other dispatcher blocks

| Role | Type + tag | Author | Mandatory elements |
|---|---|---|---|
| No-concerns marker | `[!check]` | dispatcher | — |
| Error block (dispatcher) | `[!error]` | dispatcher | — |

## Memory

Inventory found no live authored use of `[!recommendation]` — the sole match under `plugins/claude/` is an illustrative quote inside `lazy-memory.persona-aspect.md`'s prose, not a writer emitting the shape. No role registered.

## Section ownership

| Role | Type + tag | Author | Mandatory elements |
|---|---|---|---|
| Persistent cross-plugin section | `#protected/<owner>/<region>` as the first content line of an owned H1 | dispatcher (owning plugin) | — |
| Cycle-scoped review section | `#expert/<flat>/<section-id>` as the first content line of an owned H1 | expert (the section's own writer) | — |
