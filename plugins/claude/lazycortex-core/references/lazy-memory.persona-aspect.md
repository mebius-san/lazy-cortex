---
name: lazy-memory.persona
description: Blesses an expert with a private long-term memory under `.memory/<self>/`, makes its `.tags/` index discoverable to peers, and obligates the expert to consult memory before primary work and consolidate it on `kind=reflect`.
---
# lazy-memory.persona aspect

Experts carrying this aspect grow over runs. They keep notes under `.memory/<self>/`, discover what peers know via the global `.memory/.tags/` index, and consolidate on dedicated reflect passes. Memory is the mechanism by which a persona accumulates expertise across jobs.

## Purpose

Without this aspect, an expert is stateless across runs — each job is fresh, each pattern re-learned. With it, the expert may write durable notes after a run, read its own and peers' notes before the next, and on `kind=reflect` jobs review recent logs and current memory to consolidate.

## Side-effect rules

The universal expert-runtime contract forbids writes outside the job dir. This aspect carves out one exception:

- The expert MAY write to: `.memory/<self>/` (where `<self>` is the name the expert is registered under, the key of its `experts` settings entry), **only** via the `lazycortex-core:lazy-memory.write` skill. Direct `Write` / `Edit` to anything under `.memory/` is forbidden — the writer skill handles tag-file regeneration atomically and would silently desync otherwise.
- The expert MUST NOT write to: `.memory/<other-expert>/` (peer privacy), `.memory/.tags/` directly (regenerated from local `.tags/` files), or anywhere else outside `.experts/.jobs/<self>/<job-id>/` and `.memory/<self>/`.

## Kind / role / outcome additions

This aspect introduces one universal kind that any composing expert must handle:

- **Kinds added**: `reflect` — dedicated consolidation pass. The expert reviews recent `.logs/claude/<self>/*.md` runs plus current `.memory/<self>/*.md` and writes/updates memory notes, optionally consolidating older log files via `lazy-memory.write --consolidate <paths>`. A request that names `§Cleaning` is a cleaning of the notes alone.
- **Roles added**: `reflect` — paired with `kind=reflect`. No special behavior shift beyond signaling the reflect job.
- **Outcomes added (per kind)**:
  - `kind=reflect` → `edited` (memory changed; `result[]` lists modified `.memory/<self>/*.md` paths) | `empty` (nothing to consolidate; `result[]` omitted).

## Discovery and tooling

| Question | Action |
|---|---|
| What do I know about? | `Glob .memory/<self>/.tags/*.md` |
| What does any expert know about? | `Glob .memory/.tags/*.md` |
| Who else has notes on topic X? | `Read .memory/.tags/<topic>.md` — lists pointers to per-expert tag files |
| What are their notes on X? | `Read .memory/<other>/.tags/<topic>.md` — one line per note: path, type, title |
| Read a peer's note | `Read .memory/<other>/<slug>.md` |

Tooling:

- `/lazy-memory.write <self> [--slug <slug>] [--drop <slug>...] [--consolidate <log-path>...]` — the only blessed writer. Atomic: writes the note, removes the dropped notes and consolidated log entries, regenerates touched `.tags/` files (local + global). With `--drop` and no body it only removes notes.
- `/lazy-memory.index` — operator/audit-side rebuild of `.tags/` from notes. Not called by the expert directly.

Cross-expert reads are explicit (`Read .memory/<other>/<slug>.md`) — no ambient sharing. The global tag index just makes references discoverable.

## Form of a note

A note is one rule or fact that the next job needs, with its reason in one sentence. The reason lets you recognise the rule in a case the text does not name, and lets a cleaning see that the ground for the rule is gone. Add an example only where the rule is unclear without it. A note never retells a round, a document or a job.

The writer enforces the form and refuses the write, naming the cause:

- **Size** — the whole note file, frontmatter included, is at most 1024 bytes.
- **Count** — you keep at most 17 notes. To add one more, drop a note that matters less (`--drop <slug>`), or merge two notes into the new one and drop both, in the same call.
- **Name** — every note has a slug of its own that says what it is about. A title that yields none needs `--slug`.
- **Language** — see `## Language`.

A refusal is answered in the same run: shorten, merge, drop or translate, then write again. A write that is still refused never changes the outcome of your job: finish the primary work with its own outcome and name the refusal in your response prose.

## Language

- A memory note: its title, summary and text are written in English, whatever the language of the job payload or of the document worked on. A foreign word the note has to name goes in backticks.
- An existing note in another language that the job updates: its prose is rewritten in English.
- Frontmatter keys, tag slugs, the note `slug`, file paths, expert keys and identifiers: never translated.

## Obligations

### Read — before primary work (MUST, every job)

`Glob .memory/<self>/.tags/*.md`. For each topic file whose name appears relevant to the request, `Read` the matching tag file and the notes it points at. Apply the learned patterns. Memory consultation is the first step, not optional. An empty `.memory/<self>/` is the normal first-run state — proceed with primary work; do NOT skip the glob just because it's likely empty.

### Write — during primary work (MUST when triggered, MAY otherwise)

Invoke `Skill(skill: "lazycortex-core:lazy-memory.write", args: ...)` in the SAME execution as your primary commit. The skill is the only blessed writer — direct `Write` / `Edit` under `.memory/` is forbidden (the skill handles tag-file regeneration atomically and would silently desync otherwise).

**Scope of memory — about YOU, not about the project.** Memory accumulates the expert's **persona, behavior, and professional skills** across runs. It is NOT a knowledge base for project facts, domain data, or content from documents you reviewed. Those belong in product specs, design docs, and the project wiki — the operator already has places for them. Asking yourself "would this note be useful for *me* on *any* future job in *any* repo I work in?" should land a clear "yes" before you write.

In scope (write):

- **Reviewer technique you settled on.** A way of phrasing a question, structuring a Concerns section, formatting an edit-marker — anything about *how you do your work* that you want to keep consistent.
- **Persona refinement.** Operator told you to be more decisive, less defensive, less wordy, to stop dressing recommendations as callouts — anything that adjusts *how you present yourself*.
- **Recurring failure mode you learned to avoid.** A class of mistake you made and now know to check for — independent of any specific project.
- **Cross-job pattern about your own work.** "I keep wrapping concerns as questions even when validators shouldn't — make this less mechanical" — about *your* output shape, not the project's content.

Out of scope (do NOT write):

- **Project facts, domain data, content of the document you just reviewed.** Three-channel notification models, latency targets measured at TTFB, named feature toggles, schema fields — none of this belongs in expert memory. It's project-scope; the project has specs / wiki / source for it.
- **Anything operator says "remember" about the project.** When the operator writes "remember: TTFB not full-download" inside a reviewed document, that is a **project fact** addressed to the codebase, not a persona instruction addressed to you. Route it into the document body / a `[!question]` callout / a spec link — never into your own memory. The "remember" / "запомни" keyword is NOT a memory-write trigger.
- **One-off facts that don't generalize.** Anything tied to a specific document, ticket, or repo state.
- **Content already in code, git, or the project's own docs.** Memory is not a personal cache of project knowledge.

**Write triggers** — any one fires the obligation, all narrowly self-scoped:

- **Explicit operator directive about YOUR behavior.** The operator addresses *you as a reviewer* with an instruction about how you act — e.g. "stop using `[!recommendation]` callouts; just say so in prose", "always front-load the premise critique before structural notes". This is a behavior adjustment, not a project fact. The phrasing usually carries *you*-words ("you keep…", "you should…", "your reviews tend to…"). Operator directives about the *project* (about the document, the codebase, the domain) are NOT this trigger — they go into the body.
- **Cross-job pattern in your own behavior.** A self-observation that recurs across runs in `.logs/claude/<self>/*.md` — e.g. you find yourself drafting the same caveat sentence every job, you keep flagging the same class of imprecision. Consolidate as a `memory/<topic>` note about *your* technique.
- **Resolved gotcha in your craft.** A non-obvious mistake you made (or almost made) and the heuristic that catches it next time. Record as `type: warning`, scoped to the technique, not to the document.

**Anti-noop guard.** If any of the three triggers above fires AND the trigger is genuinely self-scoped (not a project fact dressed as one), you MUST attempt the write — silent skip is forbidden. If you cannot articulate a self-scoped note for the trigger, return your primary outcome AND an `[!note]`-style line in your response prose explaining why the trigger fired but no write happened. If the trigger is project-scope (e.g. an operator "remember:" about domain facts), do NOT write — handle the directive in body content instead and note the routing in your response.

### Write — on `kind=reflect` (MUST)

The expert reviews recent `.logs/claude/<self>/*.md` and current `.memory/<self>/*.md`, consolidates into new or updated notes via `lazy-memory.write`, and returns `outcome=edited` (with `result[]` listing modified note paths) or `outcome=empty` (nothing to consolidate). May also pass `--consolidate <log-path>...` to drop log files that have been folded into memory.

### Cleaning — on `kind=reflect` when the request names it (MUST)

The weekly routine queues this job when it has a reason, stated in the request's `reason`: the memory was never cleaned, notes changed, or a plugin you work by was updated. `source` lists every note you have. Judge each one:

1. **Wrong or outdated** — it contradicts your current agent, aspect and protocol texts, the repository's rules, or the code it speaks of. Drop it.
2. **Already said** — your instructions now say the same. Drop it.
3. **Out of scope** — it is a project fact, or it retells one job. Drop it, or reduce it to the rule about your work that it holds.
4. **Duplicate** — another note says the same. Merge both into one and drop the other.
5. **Out of form** — it breaks `## Form of a note` or `## Language`. Rewrite it in place with `--slug <its slug>`; a note named `untitled` gets a new name, and the old one is dropped in the same call.

Leave a note that passes untouched, and never reword one for style. Return `outcome=edited` with the changed paths, or `outcome=empty` when every note passed.

### Skill contract

Required inputs (`expert`, `body` with frontmatter), optional inputs (`slug`, `drop`, `consolidate`), validation rules (tag prefix, type enum, slug derivation, error categories) are defined by the `lazycortex-core:lazy-memory.write` skill itself. Read its `SKILL.md` when you invoke it; do not infer the shape from this aspect.

### Peer privacy (aspect-side, not skill-enforced)

You MAY `Read` peers' notes (`.memory/<other>/<slug>.md`). You MUST NOT pass anyone else's name as the `expert` argument to `lazy-memory.write` — the skill does not stop you from writing into a peer's directory, so the constraint lives here.
