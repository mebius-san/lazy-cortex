---
chapter_type: block
summary: Assemble a named specialist by pairing one generic agent with aspects in lazy.settings.json[experts], following the technical/fiction class map.
last_regen: 2026-12-02
no_diagram: true
source_skills:
  - lazy-experts.install
source_sha: 8eac03711be095d86bfc267ea15939ca2a02caeb
surface_sha: 600126cd4630258291cd5174cb0a71981046dc6754ff39920b4024013d15faf2
---
# Assembling a specialist from agents and aspects

A specialist is a named expert entry you declare in `lazy.settings.json[experts]`. It pairs one generic agent (the persona) with one or more aspects (the knowledge and discipline layers) so the expert runtime can produce a fully-qualified specialist system prompt at dispatch time — without you authoring a fresh agent for each domain or use-case.

The composition pattern has two moving parts. The **agent** supplies the output discipline: the interpreter knows how to structure a gap-free brief, the designer knows how to write a declarative spec, the architect knows how to design a code structure once the behavior is settled, the planner knows how to produce a file-level task list, the use-case-writer knows how to turn a settled brief into formal use cases — actors, goals, main and alternative flows, pre- and postconditions — before any design starts, the ui-designer knows how to settle an approved design's user interface into screens, states, navigation, and interaction decisions backed by self-contained HTML mockups, the developer/debugger/reviewer/tester know their execution-stage disciplines, the data-implementer knows how to turn an approved content design into a product's own data files, the docs-writer knows how to turn an approved design straight into user-facing documentation with no plan in between, the editor knows how to correct an already-drafted technical document's prose in place — shop talk, coined terminology, filler, broken language — without changing what it says, and the fiction-writer knows the craft of narrative prose; the fiction-editor knows the same editing discipline for literary text — rhythm, filter words, dead metaphor, point-of-view leaks — without touching what happens in the scene. The **aspect** supplies the knowledge layer on top: a domain aspect adds what counts as a complete brief for a LazyCortex plugin change, an Obsidian plugin, a data pipeline, a game-design document, or what a science-fiction premise owes the reader; a cross-cutting aspect adds working discipline that applies no matter the domain. Neither layer changes the other's responsibilities; at dispatch time the expert runtime lists every aspect in the job prompt in the order you declare them, and the expert reads each one before it starts work.

## When you'd use this

- You want a specialist that does not exist in the entries `/lazy-experts.install` seeds by default — for example a `game-planner-strict` variant with a custom aspect, or a `my-domain.interpreter` for a domain aspect your own plugin ships.
- You want to combine two aspects in one specialist — for instance, a designer that knows both LazyCortex plugin conventions and dotfiles structure because your target project is a plugin that also manages machine config.
- You want to pair the fiction-writer agent with a genre aspect (`sci-fi` or `fantasy`) to get a specialist for a particular kind of literary work, rather than accepting whichever class `/lazy-experts.install` already seeded.
- You want to give a specialist a different model tier than the built-in default.
- You received an aspect from a third-party plugin and want to wire it onto one of the generic agents.

## How it fits together

Start by deciding which generic agent fits the job. Seven agents are design-time: `lazy-experts.interpreter` clarifies a request into a structured brief, `lazy-experts.designer` turns a brief into a declarative design spec, `lazy-experts.architect` takes a settled design and works out the code structure it implies — module boundaries, dependency direction, public contract versus internals — for when the behavior is decided and only the shape of the code is still open, `lazy-experts.planner` turns a design (or an architecture doc) into an ordered implementation plan, `lazy-experts.use-case-writer` turns a settled brief or request into formal use cases — actors, goals, main and alternative flows, pre- and postconditions, written in the actor's language with no system internals — before any design starts, `lazy-experts.ui-designer` takes an approved design and settles its user interface — screens, states, navigation, and interaction decisions — with self-contained HTML mockups laid down beside the document as attachments, never production frontend code, and `lazy-experts.researcher` takes a research asset's approved research design and writes the sourced report that answers its question — routes walked, findings each with a source, compared options, and a conclusion — also serving as the validator of a research design in review. Seven are execution-stage: `lazy-experts.developer` executes a plan test-first, `lazy-experts.data-implementer` writes an approved content design's entity data files into the product's own repository, `lazy-experts.docs-writer` takes an approved design straight to user-facing documentation with no plan in between, `lazy-experts.debugger` investigates a bug to its root cause, `lazy-experts.reviewer` returns ranked findings against a change, `lazy-experts.tester` surveys the testing mechanisms the repository actually ships and works only through them — writing test plans, executing them step by step, filing bug reports, and minimizing failures to steps-to-reproduce — and `lazy-experts.editor` corrects an already-written technical document's prose in place — shop talk, coined terminology, filler, broken language — without changing what it says, never dispatched for literary text. Two are literary: `lazy-experts.fiction-writer` takes a brief or outline and produces narrative prose, dialogue, or lyrical fragments — dispatch it for fiction deliverables, never for technical documents — and `lazy-experts.fiction-editor` takes already-drafted literary text and edits its prose — rhythm, filter words, dead metaphor, point-of-view leaks — without changing what happens in the scene, never dispatched to alter plot or character decisions. Each agent is independently dispatchable — you do not need the whole set to build a specialist.

The specialist entry's key names a **role**, and a role does not always share its agent's basename. `/lazy-experts.install`'s class map seeds fifteen technical roles on every technical class — `interpreter`, `designer`, `system-designer`, `architect`, `planner`, `use-case-writer`, `ui-designer`, `developer`, `data-writer`, `docs-writer`, `debugger`, `researcher`, `reviewer`, `tester`, `editor` — plus `fiction-writer` and `fiction-editor` on the two fiction classes. Most role names match their agent's own name — `developer` dispatches `lazy-experts.developer` — but two don't: role `data-writer` dispatches `lazy-experts.data-implementer`, and role `system-designer` dispatches `lazy-experts.designer` — the same agent the plain `designer` role dispatches, composed under a second expert key. When you hand-compose a specialist, the role name (the expert key's second segment) and the agent it dispatches are independent choices — they don't have to match.

Next, pick the aspects that add the knowledge and discipline your specialist needs. Aspects fall into two groups:

- **Domain aspects** name the subject matter. Six are technical — `lazy-experts.claude-plugin-aspect`, `lazy-experts.game-dev-aspect`, `lazy-experts.dotfiles-aspect`, `lazy-experts.obsidian-plugin-aspect`, `lazy-experts.data-pipeline-aspect`, `lazy-experts.software-product-aspect` — and pair with any of the fifteen technical roles. Two are fiction genre aspects — `lazy-experts.sci-fi-aspect`, `lazy-experts.fantasy-aspect` — and pair with `lazy-experts.fiction-writer` or `lazy-experts.fiction-editor`. If another plugin in your project ships a domain aspect, reference it by its plugin-namespace prefix the same way.
- **Cross-cutting aspects** apply regardless of domain. `lazy-experts.discipline-aspect` carries the iron laws (verify before completion, never guess past a gap, no performative agreement, read decisions before starting and never revisit one silently) and `lazy-experts.research-aspect` obliges the expert to actively gather knowledge — the product's own docs, a structure map, a covered wiki scope, the surrounding tree — before writing, rather than treating its dispatched input as the whole of what it may know; both belong on every specialist you build, technical or fiction. Three more are technical-only: `lazy-experts.tech-writing-aspect` bans literary devices and enforces a single-term-per-concept dictionary within a document, `lazy-experts.terms-aspect` routes word choice through the repository's terms dictionary so two documents written months apart converge on the same word, and `lazy-experts.structure-aspect` routes placement questions ("where does this live, where does new work belong") through the repository's structure map instead of scanning the tree. None of the three belong on a fiction specialist — banning metaphor and figurative imagery directly contradicts what `lazy-experts.fiction-writer`'s own persona requires, and a terms dictionary or a structure map has nothing to say inside a scene. A sixth aspect, `lazycortex-core:lazy-memory.persona-aspect`, sits outside both groups — it adds no domain knowledge or working discipline, it opts the specialist into private memory under `.memory/<self>/` via `lazy-memory.write`. `/lazy-experts.install` composes it onto every seeded entry, technical or fiction; add it to a hand-composed specialist the same way if you want it to accumulate memory across dispatches, and leave it off if you don't.

This technical/fiction split is the same class map `/lazy-experts.install` applies when it seeds specialists automatically: technical classes (`claude-plugin`, `game-dev`, `dotfiles`, `obsidian-plugin`, `data-pipeline`, `software-product`) compose `lazy-experts.discipline-aspect`, `lazy-experts.research-aspect`, `lazy-experts.tech-writing-aspect`, `lazy-experts.terms-aspect`, and `lazy-experts.structure-aspect` onto all fifteen technical-lifecycle roles (`interpreter`, `designer`, `system-designer`, `architect`, `planner`, `use-case-writer`, `ui-designer`, `developer`, `data-writer`, `docs-writer`, `debugger`, `researcher`, `reviewer`, `tester`, `editor`). `data-writer` (dispatching `lazy-experts.data-implementer`) and `docs-writer` both seed on every technical class now, not only where each started out — writing entity/content data files against an approved design turned out to be a general engineering genre rather than a `game-dev` particularity, and a docs-writer specialist no longer needs hand-composing once a technical class is registered; `researcher` seeds on every technical class the same way — writing a sourced report against an approved research design is a document-writing role like `docs-writer`, not confined to a research-specific class; the class map folds all three roles into the standard fifteen. Each row also seeds the editor of its own kind — `editor` reads the technical row's prose canon and corrects technical documents, `fiction-editor` reads the class's genre aspect and edits literary text — because an editing pass over what another expert wrote is a general need rather than a property of one domain; neither crosses to the other row, since the technical canon's bans (no literary devices) contradict fiction craft, and a genre aspect has nothing to say about a plan. Fiction classes (`sci-fi`, `fantasy`) compose `lazy-experts.discipline-aspect` and `lazy-experts.research-aspect` only, onto `fiction-writer` and `fiction-editor`. When you hand-compose a specialist outside the wizard, follow the same split — a technical specialist missing one of the five cross-cutting aspects loses discipline it should have, and a fiction specialist carrying `tech-writing-aspect`, `terms-aspect`, or `structure-aspect` gets instructions that fight its own agent persona.

Declare the entry in `<repo>/.claude/lazy.settings.json` under the `experts` key:

```jsonc
"experts": {
  "_version": 1,
  "game.designer": {
    "agent": "lazycortex-experts:lazy-experts.designer",
    "aspects": [
      "lazycortex-experts:lazy-experts.game-dev-aspect",
      "lazycortex-experts:lazy-experts.discipline-aspect",
      "lazycortex-experts:lazy-experts.research-aspect",
      "lazycortex-experts:lazy-experts.tech-writing-aspect",
      "lazycortex-experts:lazy-experts.terms-aspect",
      "lazycortex-experts:lazy-experts.structure-aspect"
    ],
    "can_commit_in_repo": true
  },
  "sci-fi.fiction-writer": {
    "agent": "lazycortex-experts:lazy-experts.fiction-writer",
    "aspects": [
      "lazycortex-experts:lazy-experts.sci-fi-aspect",
      "lazycortex-experts:lazy-experts.discipline-aspect",
      "lazycortex-experts:lazy-experts.research-aspect"
    ]
  },
  "config-plugin.interpreter": {
    "agent": "lazycortex-experts:lazy-experts.interpreter",
    "aspects": [
      "lazycortex-experts:lazy-experts.claude-plugin-aspect",
      "lazycortex-experts:lazy-experts.dotfiles-aspect",
      "lazycortex-experts:lazy-experts.discipline-aspect",
      "lazycortex-experts:lazy-experts.research-aspect",
      "lazycortex-experts:lazy-experts.tech-writing-aspect",
      "lazycortex-experts:lazy-experts.terms-aspect",
      "lazycortex-experts:lazy-experts.structure-aspect"
    ]
  },
  "claude-plugin.docs-writer": {
    "agent": "lazycortex-experts:lazy-experts.docs-writer",
    "aspects": [
      "lazycortex-experts:lazy-experts.claude-plugin-aspect",
      "lazycortex-experts:lazy-experts.discipline-aspect",
      "lazycortex-experts:lazy-experts.research-aspect",
      "lazycortex-experts:lazy-experts.tech-writing-aspect",
      "lazycortex-experts:lazy-experts.terms-aspect",
      "lazycortex-experts:lazy-experts.structure-aspect"
    ],
    "workspace": "branch",
    "can_commit_in_repo": true
  }
}
```

Note that `sci-fi.fiction-writer` and `config-plugin.interpreter` carry no `can_commit_in_repo` flag — `fiction-writer` and `interpreter` deliver through the review payload channel rather than landing a file in the tree, so they stay without commit rights, same as `reviewer`. `game.designer` and `claude-plugin.docs-writer` each get `can_commit_in_repo: true` because their agents write a document in place; `claude-plugin.docs-writer` additionally gets `workspace: "branch"` because `docs-writer` is one of the roles that changes code or data in the repository and commits it on a job-scoped branch itself.

The entry key (`"game.designer"`, `"sci-fi.fiction-writer"`, `"config-plugin.interpreter"`, `"claude-plugin.docs-writer"`) becomes the specialist's identity — the name a dispatching routine uses to look up which agent and aspects to load. Keep names lowercase and descriptive, following the marketplace-wide `<domain>.<role>` convention the built-in entries use — dot-separated between domain and role, e.g. `claude-plugin.designer`, `game.interpreter`, `sci-fi.fiction-writer` (cf. `review.doc_doctor`, `wiki.curator`, `spec.coordinator`). A domain name that carries its own hyphen (`claude-plugin`, `data-pipeline`) keeps that hyphen; only the domain/role boundary uses a dot. Entries that `/lazy-experts.install` seeds also carry a `git_author` — a deterministic bot identity built from the key, such as `Claude Plugin Designer` with the email `claude-plugin.designer@bot.invalid` — so commits attributed to an expert are visibly distinct from yours; the examples above leave it out for brevity, and also leave out the `lazycortex-core:lazy-memory.persona-aspect` that every seeded entry carries. The seeded keys use a short domain for two classes: class `game-dev` becomes `game` (`game.designer`) and class `software-product` becomes `software` (`software.planner`); the other classes keep their own name, and a class this plugin does not list keeps its name verbatim.

When you list more than one aspect, composition is additive: the expert runtime lists each aspect in declaration order, the expert applies all of them, and overlapping obligations stack. Declaration order sets no precedence — no aspect overrides another. In the `config-plugin.interpreter` example above, the expert owes both the `claude-plugin-aspect` obligations and the `dotfiles-aspect` obligations, whichever is listed first.

## Common adjustments

**Register a model tier.** Every specialist entry should have a model tier so the expert runtime knows which capability class to request. `/lazy-experts.install` already seeds tiers for every generic agent this plugin ships; for anything beyond that, or to change a tier, run `/lazy-core.agent-models` — the skill presents a wizard that writes the `lazy.settings.json[agent_models]` entry for you. Do not edit the `agent_models` section by hand; the skill owns that schema.

**Use `/lazy-experts.install` as a baseline.** If you are building a specialist that is close to one already seeded by the class map, run `/lazy-experts.install` first to register the nearest base class, then add your custom entry alongside it. The install skill never overwrites a field you set on an existing entry, so your custom work is safe. Note that the skill asks which classes to register only on a project with no domain-class entries; once any exist it derives the class set from them and never re-asks. To add a new class to an already-populated project, register one expert of that class by hand and let a re-run complete the rest of its roles.

**Building a technical specialist by hand.** Mirror the class map: pair one of the fifteen technical-lifecycle roles (`interpreter`, `designer`, `system-designer`, `architect`, `planner`, `use-case-writer`, `ui-designer`, `developer`, `data-writer`, `docs-writer`, `debugger`, `researcher`, `reviewer`, `tester`, `editor` — remember `data-writer` dispatches `lazy-experts.data-implementer`, and `system-designer` dispatches `lazy-experts.designer`) with a technical domain aspect (`claude-plugin`, `game-dev`, `dotfiles`, `obsidian-plugin`, `data-pipeline`, or `software-product`), then append `lazy-experts.discipline-aspect`, `lazy-experts.research-aspect`, `lazy-experts.tech-writing-aspect`, `lazy-experts.terms-aspect`, and `lazy-experts.structure-aspect` in that order, same as `/lazy-experts.install` would. Append `lazycortex-core:lazy-memory.persona-aspect` last if the specialist should grow persistent memory — `/lazy-experts.install` adds it automatically to every seeded entry. `data-writer` pairs with any of the six technical domain aspects now, not only `game-dev` — writing entity/content data files against an approved design is a general engineering genre in the current class map, not a `game-dev` particularity. Add `can_commit_in_repo: true` to every role except `interpreter`, `tester`, `reviewer`, and `editor` — `interpreter`, `reviewer`, and `editor` deliver through the review payload channel or as findings, and `tester` returns only its report through the job's `result/`, so none of the four gets commit rights. Add `workspace: "branch"` on `developer`, `data-writer`, `docs-writer`, and `debugger` — the roles whose job changes code or data in the repository and commits it themselves, on a job-scoped branch. Leave `researcher` and `tester` on the implicit `workspace: main` — the researcher's only product is a catalog document and the tester's only product is its report, both delivered back through the job's `result/`, and an isolated branch they never commit to would fail the runtime's own branch rule (the researcher still gets `can_commit_in_repo: true`).

**What a re-run of `/lazy-experts.install` completes on existing entries.** The install skill never overwrites a field you set, but it fills gaps. It appends any missing mandatory cross-cutting aspect to an existing entry's `aspects` list, seeds `can_commit_in_repo: true` on a writing-role entry that has no such key at all, and writes `workspace: "branch"` on a `developer`, `data-writer`, `docs-writer`, or `debugger` entry that lacks one. An explicit `can_commit_in_repo: false` or `workspace: "main"` is your choice and stays. A `researcher` or `tester` entry that still carries `workspace: "branch"` from an earlier install has that stale key removed. On every `developer` entry, existing ones included, a re-run also seeds the session limits `max_budget_usd: 57` and `timeout_sec: 7200`. A limit you already set stays: a number you changed by hand is kept, and only an untouched seed is refreshed. No other role gets a limit. The persona aspect is the exception to the gap-filling: if you removed `lazy-memory.persona-aspect` from an entry to stop its memory, a re-run does not add it back.

**Building a fiction specialist by hand.** Pair `lazy-experts.fiction-writer` (or `lazy-experts.fiction-editor`, for a specialist that edits already-drafted scenes instead of drafting them) with a genre aspect (`sci-fi` or `fantasy`), then append `lazy-experts.discipline-aspect` and `lazy-experts.research-aspect`. Append `lazycortex-core:lazy-memory.persona-aspect` too if the specialist should grow persistent memory. Leave `can_commit_in_repo` unset for either role — both deliver through the review payload channel rather than committing a file, same as `interpreter`, `reviewer`, and `editor`. Never add `lazy-experts.tech-writing-aspect`, `lazy-experts.terms-aspect`, or `lazy-experts.structure-aspect` to a fiction specialist — none of the three have anything useful to say inside a scene.

**Bring an aspect from another plugin.** The `aspects` array accepts any qualified `<plugin-namespace>:<skill-name>` reference. If a plugin you have installed ships an aspect, check its block documentation for the correct reference string to use here.

**Resolve conflicting aspects.** If two aspects impose contradictory obligations (rare, but possible when layering a domain-specific aspect over a highly opinionated second one), reordering them does not help — order sets no precedence. A contradiction between aspects is a defect in the composition: drop one of the two aspects from the entry, or replace it with one whose obligations agree with the other.

## See also

- The **agents** block (`agents.md`) — describes the generic agents, the design-time / execution-stage / literary groupings, and how the technical-lifecycle agents function as a linear pipeline.
- The **aspects** block (`aspects.md`) — describes the domain aspect files (technical and fiction) and the cross-cutting aspects, and shows what each one obliges the composing agent to do.
- The **install-and-audit** block (`install-and-audit.md`) — bootstraps the plugin and seeds specialist entries per the class map, technical classes vs fiction classes.
