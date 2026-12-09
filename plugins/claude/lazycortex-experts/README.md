# lazycortex-experts

Generic lifecycle experts (interpreter, use-case-writer, designer, architect, ui-designer, planner, implementer, data-implementer, docs-writer, debugger, reviewer, tester, editor) plus fiction-writer and fiction-editor agents, a starter set of domain aspects (claude-plugin, game-dev, dotfiles, obsidian-plugin, data-pipeline, sci-fi, fantasy), and five cross-cutting aspects (discipline, research, tech-writing, terms, structure). Building blocks — compose specialists in lazy.settings.json[experts] with one agent + one or more aspects.

## Why this plugin

LazyCortex experts run as queued jobs through `lazycortex-core`'s expert runtime. Each one specializes via two layers: the **agent** (persona) and the **aspect** (domain knowledge composed into the system prompt). `lazycortex-experts` ships the generic agents and domain aspects you compose into specialists by hand-authoring `lazy.settings.json[experts]` entries.

## Who it's for

- LazyCortex users who want a starting set of generic experts spanning the whole lifecycle — interpret a free-form request into a gap-free brief, write a design spec from that brief, design the code structure that spec implies, write an implementation plan from that design, then carry the plan into code with test-first execution, root-cause debugging, review, and mechanism-grounded testing.
- Plugin / domain authors who want to ship aspect files that layer their expertise on top of these generic agents instead of authoring a fresh agent per domain.

## Blocks

- **install-and-audit** — Bootstrap `lazycortex-experts` in your project. `/lazy-experts.install` seeds agent-model tiers for the generic agents from `lazycortex-core`'s defaults and composes experts per the class map — technical classes seed every engineering role with the mandatory cross-cutting aspects (discipline, research, tech-writing, terms, structure), fiction classes (sci-fi, fantasy) seed fiction-writer and fiction-editor with discipline + research only; a re-run appends any mandatory cross-cutting aspect an existing entry lacks. It asks for classes only when no domain-class experts exist yet (system experts seeded by sibling plugins don't count), and checks system-expert completeness against the sibling-plugin registry, reporting gaps without seeding them. `/lazy-experts.audit` is the read-only counterpart: it checks that the class map's roles still resolve to shipped agents, that the aspect references exist, and that every seeded entry still points at an agent and a set of aspects this plugin ships — reporting findings and never writing. `/lazy-core.doctor` runs it as part of its cross-plugin sweep. Members: lazy-experts.install, lazy-experts.audit.
- **design-time-agents** — Seven agents that run before any code is written. Each is persona-only; the protocol comes from whichever routine dispatches the job. `lazy-experts.interpreter` turns a free-form request into a gap-free brief, `lazy-experts.use-case-writer` writes formal use cases from it, `lazy-experts.designer` states what is being built and why, `lazy-experts.ui-designer` settles the interface with HTML mockups beside the document, `lazy-experts.architect` designs the code structure the design implies, `lazy-experts.researcher` answers a research asset's question with a sourced report, and `lazy-experts.planner` breaks that into an ordered implementation plan. Members: lazy-experts.interpreter, lazy-experts.use-case-writer, lazy-experts.designer, lazy-experts.ui-designer, lazy-experts.architect, lazy-experts.planner, lazy-experts.researcher.
- **execution-stage-agents** — Nine agents that carry approved work into deliverables. `lazy-experts.developer` follows a plan test-first, `lazy-experts.data-implementer` writes data files straight from a content design, `lazy-experts.docs-writer` writes user-facing documentation from the design, `lazy-experts.debugger` explains a failure before fixing it, `lazy-experts.reviewer` judges a change without editing it, `lazy-experts.tester` exercises what actually runs, `lazy-experts.fiction-writer` produces literary prose from an outline, and the two editors correct prose someone else has already written without touching what it says — `lazy-experts.editor` on technical documents, `lazy-experts.fiction-editor` on literary text. Members: lazy-experts.developer, lazy-experts.data-implementer, lazy-experts.docs-writer, lazy-experts.debugger, lazy-experts.reviewer, lazy-experts.tester, lazy-experts.editor, lazy-experts.fiction-writer, lazy-experts.fiction-editor.
- **aspects** — Domain aspect files plus five cross-cutting aspects, composed into the generic agents via `lazy.settings.json[experts][<expert>].aspects[]`. Domain members (operator picks per project): lazy-experts.claude-plugin-aspect, lazy-experts.game-dev-aspect, lazy-experts.dotfiles-aspect, lazy-experts.obsidian-plugin-aspect, lazy-experts.data-pipeline-aspect, lazy-experts.software-product-aspect, lazy-experts.sci-fi-aspect, lazy-experts.fantasy-aspect. Cross-cutting: lazy-experts.discipline-aspect and lazy-experts.research-aspect (auto-composed onto every seeded expert), lazy-experts.tech-writing-aspect, lazy-experts.terms-aspect, and lazy-experts.structure-aspect (auto-composed onto technical-class experts only; fiction classes never carry them).
- **composition** — How to assemble a concrete specialist (e.g. `game.designer`, `claude-plugin.planner`) by pairing one agent with one or more aspects in `lazy.settings.json[experts]`. No skills in this block — it's documentation only.

## Requirements

- **Claude Code** with plugin support.
- `lazycortex-core` plugin (declared dependency) — supplies the expert runtime, aspect resolver, and agent-model wizard.

## Quick start

1. Install the marketplace and enable the plugin (`/plugin install lazycortex-experts@lazycortex`).
2. Run `/lazy-experts.install` to seed agent-model tiers.
3. Compose your first specialist in `<repo>/.claude/lazy.settings.json`:
   ```jsonc
   "experts": {
     "_version": 1,
     "claude-plugin.designer": {
       "agent": "lazycortex-experts:lazy-experts.designer",
       "aspects": ["lazycortex-experts:lazy-experts.claude-plugin-aspect"]
     }
   }
   ```
4. Wire a routine elsewhere (consumer-side, or via a future `lazycortex-specs` integration) to dispatch jobs to this expert. The plugin itself ships no routines or dispatcher.

## Dependencies

Requires these plugins from the same marketplace:

- [`lazycortex-core`](../lazycortex-core/) — Core skills, agents, and runtime daemon for Claude Code (expert runtime + agent-model routing + settings management)

## Skills

| Skill | Description |
|---|---|
| `lazy-experts.audit` | Run when the operator asks whether this project's expert composition is still sound, or when an expert dispatch fails in a way that smells like config — an agent ref that does not resolve, an aspect a role should not carry. Delegated from `lazy-core.doctor` Phase 3. Read-only; the fix is `/lazy-experts.install`. |
| `lazy-experts.install` | Run when the operator asks to set up lazycortex-experts in a repo or to add or complete an expert class (`claude-plugin`, `game-dev`, `dotfiles`, `obsidian-plugin`, `data-pipeline`, `software-product`, `sci-fi`, `fantasy`), or when an expert dispatch fails because `lazy.settings.json` lacks its `experts` entry or model tier. `/lazy-experts.audit` only checks; this writes. |

## Documentation

Step-by-step walkthroughs, troubleshooting decision-tree, and FAQ for the scenarios above:

- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-experts/help/troubleshooting.md) — Common failure modes during lazycortex-experts setup — symptoms, likely causes, and fixes.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-experts/help/faq.md) — Common questions about installing lazycortex-experts, the class map and role-based aspects, composing specialists, auditing the composition, and the sixteen generic agents' lane boundaries.

## Agents

| Agent | Description |
|---|---|
| `lazy-experts.architect` | Use when approved designs settle what the system should do and `architecture.md` still needs writing or revising — module boundaries, dependency direction, public contract, data migration, cost to callers. Dispatched by the expert runtime or directly. Pick it over the designer when behavior is decided and only code shape is open, over the planner when nothing is sequenced yet. |
| `lazy-experts.data-implementer` | Use when an approved content design settles what an entity is and its data files still need writing into the product's repository, in the project's own schemas. Dispatched by the expert runtime or directly. Pick it over the developer when the design itself is the specification, over the tester when the job is producing data rather than validating it. |
| `lazy-experts.debugger` | Use when something fails, returns a wrong result, or behaves unexpectedly and nobody knows why yet — the cause is explained first, then fixed. Dispatched by the expert runtime or directly. Pick it over the tester when the defect is known and needs a root cause, over the developer when the problem itself is the unknown. |
| `lazy-experts.designer` | Use when a brief is settled and the work needs a scoped design spec stating what is being built and why — not how. Dispatched by the expert runtime or directly. Pick it over the planner when file paths and task lists would be premature, over the interpreter when the gaps in the request are already closed. |
| `lazy-experts.developer` | Use when an ordered implementation plan exists and needs carrying into code task by task, test-first, verified with the repo's own check and test runners. Dispatched by the expert runtime or directly. Pick it over the debugger when the job is building what the plan describes, over the planner when the task breakdown already exists. |
| `lazy-experts.docs-writer` | Use when an approved design settles what the user gets and the product's user-facing documentation still needs writing, straight from the design. Dispatched by the expert runtime or directly. Pick it over the developer when the deliverable is documentation rather than code, over the fiction-writer when it is product docs rather than literary prose. |
| `lazy-experts.editor` | Use when a written document's prose must be brought up to the project's writing canon — shop talk, coined terms, synonym rotation, filler, evaluative epithets, broken language. Dispatched by the expert runtime or directly. Pick it over the reviewer when defects are corrected in place rather than reported; never for literary text, which is the fiction-editor's. |
| `lazy-experts.fiction-editor` | Use when literary text is already drafted and needs an editing pass — rhythm, filter words, dead metaphor, named emotion, point-of-view leaks. Dispatched by the expert runtime or directly. Pick it over the fiction-writer when only the prose is in question, over the editor when the text is a scene rather than a technical document; never to change plot or outcome. |
| `lazy-experts.fiction-writer` | Use when the deliverable is literary text — narrative prose, a scene, dialogue, a lyrical fragment — written from an existing brief or story outline. Dispatched by the expert runtime or directly. Pick it over the fiction-editor when the text does not exist yet; never for technical documents or story architecture, which come from upstream. |
| `lazy-experts.interpreter` | Use when a request is too vague to act on — a free-form ask, a rough note, an old doc, a log — and needs a gap-free structured brief before design starts. Dispatched by the expert runtime or directly. Pick it over the designer when the why and the unknowns are not pinned down yet; it asks its questions in the document and proposes no solution. |
| `lazy-experts.planner` | Use when a design spec exists and the work still needs an ordered, file-level implementation plan with a test command and a rollback procedure. Dispatched by the expert runtime or directly. Pick it over the designer when what to build is decided and only sequencing is missing, over the developer when nothing should be written yet. |
| `lazy-experts.researcher` | Use when an approved research design states the questions and the research report `research.md` still needs writing — findings with sources from specs, code, wiki and the internet. Dispatched by the expert runtime or directly. Pick it over the interpreter when the questions are settled and only the answer is missing, over the designer when nothing is being built. |
| `lazy-experts.reviewer` | Use when a change — a diff, a finished task, a feature branch — needs an independent correctness-and-quality read before it lands, as ranked findings with evidence. Dispatched by the expert runtime or directly. Pick it over the tester when the verdict comes from reading the change rather than running it; it never edits what it reviews. |
| `lazy-experts.tester` | Use when the answer has to come from actually running things — a test plan, a plan execution, a bug report, a minimal reproduction — with the repo's real test mechanisms. Dispatched by the expert runtime or directly. Pick it over the reviewer when reading the code is not enough, over the debugger when the defect still has to be found rather than explained; it never fixes. |
| `lazy-experts.ui-designer` | Use when an approved design needs its user interface settled — screens, states, navigation and interaction in a ui-design document with HTML mockups beside it. Dispatched by the expert runtime or directly. Pick it over the designer when behavior is approved and only the interface is open; never for production frontend code. |
| `lazy-experts.use-case-writer` | Use when a settled brief or request needs formal use cases before design — actors, goals, main and alternative flows, pre- and postconditions, in the actor's language. Dispatched by the expert runtime or directly. Pick it over the designer when requirement scenarios are the deliverable, over the tester when they state what the user needs rather than how it is accepted. |

## Commands

| Command | Description |
|---|---|
| `lazy-experts.help` | Run when the operator asks what lazycortex-experts ships, which generic expert fits a piece of work, or how to assemble a named specialist from persona agents and aspects in `lazy.settings.json[experts]`. |

## Rules

| Rule | Description |
|---|---|
| `lazy-experts.expert-writing.md` | Authoring contract for experts and aspects — what belongs in an aspect, how aspects are assigned to roles, and what goes into an agent's text, a protocol, a skill or a plugin rule instead. |

## Installation

Add the marketplace once, then install this plugin — run inside Claude Code:

```
/plugin marketplace add mebius-san/lazy-cortex
/plugin install lazycortex-experts@lazycortex
/reload-plugins
```

Skills appear as `lazycortex-experts:<skill.name>`.

## Usage

Invoke skills with slash commands:

```
/lazy-experts.audit
/lazy-experts.install
```
