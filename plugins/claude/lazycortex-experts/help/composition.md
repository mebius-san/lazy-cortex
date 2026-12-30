---
chapter_type: block
summary: "Assemble a named specialist by pairing one generic agent with aspects in lazy.settings.json[experts], as the role table assigns them."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-experts.install
source_sha: d7b529cf9b284a7412ca71f48dfa948f4fe136b4
surface_sha: cfeba9c5da43e65dbfa86d1632a91bffd5b7b324211db9269079662cabf7cf7e
code_sha: 2362e6a007b8dcb3dc893be217a97b35f323d442351672e292165bdc59a661bd
---
# Assembling a specialist from agents and aspects

A specialist is a named expert entry you declare in `lazy.settings.json[experts]`. It pairs one generic agent (the persona) with the aspects (the knowledge and discipline layers) its role needs, so the expert runtime can run it as a fully-qualified specialist — without you authoring a fresh agent for each domain or use-case.

The composition pattern has two moving parts. The **agent** supplies the output discipline: the interpreter knows how to structure a gap-free brief, the designer knows how to write a declarative spec, the architect knows how to design a code structure once the behavior is settled, the planner knows how to produce a file-level task list, the use-case-writer knows how to turn a settled brief into formal use cases — actors, goals, main and alternative flows, pre- and postconditions — before any design starts, the ui-designer knows how to settle an approved design's user interface into screens, states, navigation, and interaction decisions backed by self-contained HTML mockups, the developer/debugger/reviewer/tester know their execution-stage disciplines, the data-implementer knows how to turn an approved content design into a product's own data files, the docs-writer knows how to turn an approved design straight into user-facing documentation with no plan in between, the editor knows how to correct an already-drafted technical document's prose in place — shop talk, coined terminology, filler, broken language — without changing what it says, and the fiction-writer knows the craft of narrative prose; the fiction-editor knows the same editing discipline for literary text — rhythm, filter words, dead metaphor, point-of-view leaks — without touching what happens in the scene. The **aspect** supplies the knowledge layer on top: a domain aspect adds what counts as a complete brief for a LazyCortex plugin change, an Obsidian plugin, a data pipeline, a game-design document, or what a science-fiction premise owes the reader; a cross-cutting aspect adds working discipline that applies no matter the domain. Neither layer changes the other's responsibilities; when the expert runtime picks up a job, it puts the text of every aspect directly into the expert's first message, in the order you declare them, so the expert has them in front of it without reading any file.

Aspects are assigned **by role**: an expert carries the aspects that govern its own work and no other. There is no single list that every expert of a class shares.

## When you'd use this

- You want a specialist that does not exist in the entries `/lazy-experts.install` seeds by default — for example a `game-planner-strict` variant with a custom aspect, or a `my-domain.designer` for a domain aspect your own plugin ships.
- You want to combine two domain aspects in one specialist — for instance, a designer that knows both LazyCortex plugin conventions and dotfiles structure because your target project is a plugin that also manages machine config.
- You want to pair the fiction-writer agent with a genre aspect (`sci-fi` or `fantasy`) to get a specialist for a particular kind of literary work, rather than accepting whichever class `/lazy-experts.install` already seeded.
- You want to give a specialist a different model tier than the built-in default.
- You received an aspect from a third-party plugin and want to wire it onto one of the generic agents.

## How it fits together

Start by deciding which generic agent fits the job. Seven agents are design-time: `lazy-experts.interpreter` clarifies a request into a structured brief, `lazy-experts.designer` turns a brief into a declarative design spec, `lazy-experts.architect` takes a settled design and works out the code structure it implies — module boundaries, dependency direction, public contract versus internals — for when the behavior is decided and only the shape of the code is still open, `lazy-experts.planner` turns a design (or an architecture doc) into an ordered implementation plan, `lazy-experts.use-case-writer` turns a settled brief or request into formal use cases — actors, goals, main and alternative flows, pre- and postconditions, written in the actor's language with no system internals — before any design starts, `lazy-experts.ui-designer` takes an approved design and settles its user interface — screens, states, navigation, and interaction decisions — with self-contained HTML mockups laid down beside the document as attachments, never production frontend code, and `lazy-experts.researcher` takes a research asset's approved research design and writes the sourced report that answers its question — routes walked, findings each with a source, compared options, and a conclusion — also serving as the validator of a research design in review. Seven are execution-stage: `lazy-experts.developer` executes a plan test-first, `lazy-experts.data-implementer` writes an approved content design's entity data files into the product's own repository, `lazy-experts.docs-writer` takes an approved design straight to user-facing documentation with no plan in between, `lazy-experts.debugger` investigates a bug to its root cause, `lazy-experts.reviewer` returns ranked findings against a change, `lazy-experts.tester` surveys the testing mechanisms the repository actually ships and works only through them — writing test plans, executing them step by step, filing bug reports, and minimizing failures to steps-to-reproduce — and `lazy-experts.editor` corrects an already-written technical document's prose in place — shop talk, coined terminology, filler, broken language — without changing what it says, never dispatched for literary text. Two are literary: `lazy-experts.fiction-writer` takes a brief or outline and produces narrative prose, dialogue, or lyrical fragments — dispatch it for fiction deliverables, never for technical documents — and `lazy-experts.fiction-editor` takes already-drafted literary text and edits its prose — rhythm, filter words, dead metaphor, point-of-view leaks — without changing what happens in the scene, never dispatched to alter plot or character decisions. Each agent is independently dispatchable — you do not need the whole set to build a specialist.

The specialist entry's key names a **role**, and a role does not always share its agent's basename. `/lazy-experts.install` works from a role table that ships with the plugin. It maps every role to its kind (`technical`, `fiction`, or `common`), the agent it dispatches, whether it takes the class's product aspect, and the aspects it composes, in order. The table seeds fourteen technical roles on every technical class — `designer`, `system-designer`, `architect`, `planner`, `use-case-writer`, `ui-designer`, `developer`, `data-writer`, `docs-writer`, `debugger`, `researcher`, `reviewer`, `tester`, `editor` — plus `fiction-writer` and `fiction-editor` on the two fiction classes, plus one project-wide `interpreter` (see below). Most role names match their agent's own name — `developer` dispatches `lazy-experts.developer` — but two don't: role `data-writer` dispatches `lazy-experts.data-implementer`, and role `system-designer` dispatches `lazy-experts.designer` — the same agent the plain `designer` role dispatches, composed under a second expert key. When you hand-compose a specialist, the role name (the expert key's second segment) and the agent it dispatches are independent choices — they don't have to match.

**The interpreter belongs to the project, not to a class.** Requests are shared by every product, so the table gives the interpreter the kind `common`: `/lazy-experts.install` registers it once, as `common.interpreter`, whatever classes you chose. It carries no product aspect — only `lazy-experts.discipline-aspect` and `lazy-experts.tech-writing-aspect` — and no memory persona aspect. An older install seeded one `<domain>.interpreter` per class. When a re-run finds such an entry it does not seed `common.interpreter` itself and reports `pending-migration`: the plugin's migration step, which `/lazy-core.setup` runs after the install chain, merges the old entries into the single one and repoints the review classes that named them, so your edits to the old entry survive.

Next, pick the aspects that add the knowledge and discipline your specialist needs. Aspects fall into two groups:

- **Domain aspects** name the subject matter. Six are technical — `lazy-experts.claude-plugin-aspect`, `lazy-experts.game-dev-aspect`, `lazy-experts.dotfiles-aspect`, `lazy-experts.obsidian-plugin-aspect`, `lazy-experts.data-pipeline-aspect`, `lazy-experts.software-product-aspect` — and pair with the technical roles. Two are fiction genre aspects — `lazy-experts.sci-fi-aspect`, `lazy-experts.fantasy-aspect` — and pair with `lazy-experts.fiction-writer` or `lazy-experts.fiction-editor`. If another plugin in your project ships a domain aspect, reference it by its plugin-namespace prefix the same way.
- **Cross-cutting aspects** apply regardless of domain. `lazy-experts.discipline-aspect` carries the iron laws (verify before completion, never guess past a gap, no performative agreement, read decisions before starting and never revisit one silently) and `lazy-experts.research-aspect` obliges the expert to actively gather knowledge — the product's own docs, a structure map, a covered wiki scope, the surrounding tree — before writing, rather than treating its dispatched input as the whole of what it may know. `lazy-experts.tech-writing-aspect` bans literary devices and enforces a single-term-per-concept dictionary within a document; it belongs on technical roles that write documents and never on a fiction specialist, because banning metaphor and figurative imagery directly contradicts what `lazy-experts.fiction-writer`'s own persona requires.

Word-choice and placement discipline no longer ship as aspects of this plugin. Routing word choice through the repository's terms dictionary is now the job of the `lazy-wiki.terms` skill, and routing placement questions through the project's structure map belongs to `lazy-wiki.structure`. An entry that still names the old `lazy-experts.terms-aspect` or `lazy-experts.structure-aspect` points at a file that no longer exists; the migration step removes both from every entry.

A further aspect, `lazycortex-core:lazy-memory.persona-aspect`, sits outside both groups — it adds no domain knowledge or working discipline, it opts the specialist into private memory under `.memory/<self>/` via `lazy-memory.write`. The role table gives it only to the roles that author a design or a story: `designer`, `system-designer`, `use-case-writer`, `ui-designer`, `architect`, `fiction-writer`, and `fiction-editor`. The roles that execute what another expert decided, check, or report — `planner`, `researcher`, `docs-writer`, `editor`, `debugger`, `developer`, `data-writer`, `reviewer`, `tester`, and the interpreter — keep no memory. Add the persona aspect to a hand-composed specialist if you want it to accumulate memory across dispatches, and leave it off if you don't.

What each role composes, as `/lazy-experts.install` seeds it (an entry's aspects start with the class's product aspect where the role takes one, then the role's own aspects in this order):

| Role | Takes the class's product aspect | Then composes |
|---|---|---|
| `designer`, `system-designer`, `use-case-writer`, `ui-designer`, `architect` | yes | discipline, research, tech-writing, memory persona |
| `planner` | yes | discipline, research, tech-writing |
| `researcher`, `docs-writer` | no | discipline, research, tech-writing |
| `editor` | no | tech-writing |
| `debugger` | no | discipline, research |
| `developer`, `data-writer` | no | discipline |
| `reviewer`, `tester` | no | none |
| `fiction-writer` | yes (the genre aspect) | discipline, memory persona |
| `fiction-editor` | yes (the genre aspect) | memory persona |
| `interpreter` (once per project) | no | discipline, tech-writing |

A technical class seeds every technical role; a fiction class seeds `fiction-writer` and `fiction-editor`. Neither crosses to the other kind: the technical writing canon bans literary devices that fiction craft needs, and a genre aspect has nothing to say about a plan. Each row also gets the editor of its own kind, because an editing pass over what another expert wrote is a general need — `editor` corrects technical documents against the technical canon, `fiction-editor` edits literary text against the class's genre aspect. `data-writer` (dispatching `lazy-experts.data-implementer`), `docs-writer`, and `researcher` seed on every technical class, not only on the class where each started out: writing entity data against an approved design, writing user-facing documentation, and writing a sourced report are general document-writing genres, not particularities of one domain. When you hand-compose a specialist outside the wizard, follow the same assignment — a specialist given an aspect its role does not compose gets instructions that fight its own agent's work.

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
      "lazycortex-core:lazy-memory.persona-aspect"
    ],
    "can_commit_in_repo": true
  },
  "sci-fi.fiction-writer": {
    "agent": "lazycortex-experts:lazy-experts.fiction-writer",
    "aspects": [
      "lazycortex-experts:lazy-experts.sci-fi-aspect",
      "lazycortex-experts:lazy-experts.discipline-aspect",
      "lazycortex-core:lazy-memory.persona-aspect"
    ]
  },
  "config-plugin.designer": {
    "agent": "lazycortex-experts:lazy-experts.designer",
    "aspects": [
      "lazycortex-experts:lazy-experts.claude-plugin-aspect",
      "lazycortex-experts:lazy-experts.dotfiles-aspect",
      "lazycortex-experts:lazy-experts.discipline-aspect",
      "lazycortex-experts:lazy-experts.research-aspect",
      "lazycortex-experts:lazy-experts.tech-writing-aspect",
      "lazycortex-core:lazy-memory.persona-aspect"
    ],
    "can_commit_in_repo": true
  },
  "claude-plugin.docs-writer": {
    "agent": "lazycortex-experts:lazy-experts.docs-writer",
    "aspects": [
      "lazycortex-experts:lazy-experts.discipline-aspect",
      "lazycortex-experts:lazy-experts.research-aspect",
      "lazycortex-experts:lazy-experts.tech-writing-aspect"
    ],
    "workspace": "branch",
    "can_commit_in_repo": true
  }
}
```

Note that `sci-fi.fiction-writer` carries no `can_commit_in_repo` flag — `fiction-writer` delivers through the review payload channel rather than landing a file in the tree, so it stays without commit rights, same as `interpreter` and `reviewer`. `game.designer`, `config-plugin.designer`, and `claude-plugin.docs-writer` each get `can_commit_in_repo: true` because `/lazy-experts.install` seeds it on every writing role. The flag does not decide how a spec-catalog document is delivered: a designer's document in the catalog goes back through the job's `result/` and a collector puts it in place, whatever the flag says. The flag covers only what lands outside the catalog, such as code, data, or product documentation the expert commits itself. `claude-plugin.docs-writer` additionally gets `workspace: "branch"` because `docs-writer` is one of the roles that changes code or data in the repository and commits it on a job-scoped branch itself.

The entry key (`"game.designer"`, `"sci-fi.fiction-writer"`, `"config-plugin.designer"`, `"claude-plugin.docs-writer"`) becomes the specialist's identity — the name a dispatching routine uses to look up which agent and aspects to load. Keep names lowercase and descriptive, following the marketplace-wide `<domain>.<role>` convention the built-in entries use — dot-separated between domain and role, e.g. `claude-plugin.designer`, `game.planner`, `sci-fi.fiction-writer`, `common.interpreter` (cf. `review.doc_doctor`, `wiki.curator`, `spec.asset-coordinator`). A domain name that carries its own hyphen (`claude-plugin`, `data-pipeline`) keeps that hyphen; only the domain/role boundary uses a dot. Entries that `/lazy-experts.install` seeds also carry a `git_author` — a deterministic bot identity built from the key, such as `Claude Plugin Designer` with the email `claude-plugin.designer@bot.invalid` — so commits attributed to an expert are visibly distinct from yours; the examples above leave it out for brevity. The seeded keys use a short domain for two classes: class `game-dev` becomes `game` (`game.designer`) and class `software-product` becomes `software` (`software.planner`); the other classes keep their own name, and a class this plugin does not list keeps its name verbatim.

When you list more than one aspect, composition is additive: the expert runtime embeds each aspect's text in declaration order, the expert applies all of them, and overlapping obligations stack. Declaration order sets no precedence — no aspect overrides another. In the `config-plugin.designer` example above, the expert owes both the `claude-plugin-aspect` obligations and the `dotfiles-aspect` obligations, whichever is listed first.

## Common adjustments

**Register a model tier.** Every specialist entry should have a model tier so the expert runtime knows which capability class to request. `/lazy-experts.install` already seeds tiers for every generic agent this plugin ships; for anything beyond that, or to change a tier, run `/lazy-core.agent-models` — the skill presents a wizard that writes the `lazy.settings.json[agent_models]` entry for you. Do not edit the `agent_models` section by hand; the skill owns that schema.

**Use `/lazy-experts.install` as a baseline.** If you are building a specialist that is close to one already seeded by the class map, run `/lazy-experts.install` first to register the nearest base class, then add your custom entry alongside it. The install skill never overwrites a field you set on an existing entry, so your custom work is safe. Note that the skill asks which classes to register only on a project with no domain-class entries — system experts seeded by sibling plugins, and the project-wide `common.interpreter`, don't count. Once any domain-class entry exists it derives the class set from them and never re-asks. To add a new class to an already-populated project, register one expert of that class by hand and let a re-run complete the rest of its roles.

**Building a technical specialist by hand.** Mirror the role table: pick one of the fourteen technical roles (`designer`, `system-designer`, `architect`, `planner`, `use-case-writer`, `ui-designer`, `developer`, `data-writer`, `docs-writer`, `debugger`, `researcher`, `reviewer`, `tester`, `editor` — remember `data-writer` dispatches `lazy-experts.data-implementer`, and `system-designer` dispatches `lazy-experts.designer`). For a role the table marks as taking the product aspect, start with a technical domain aspect (`claude-plugin`, `game-dev`, `dotfiles`, `obsidian-plugin`, `data-pipeline`, or `software-product`), then append the role's own aspects in the order of the table above. Append `lazycortex-core:lazy-memory.persona-aspect` last only for the roles whose row carries it. Add `can_commit_in_repo: true` to every role except `interpreter`, `reviewer`, and `editor` — those three deliver through the review payload channel or as findings, so none of them gets commit rights. The `tester` does get the flag: it returns its report through the job's `result/`, but it also commits its reusable run scenarios under `trials/<product key>/` in the tree it runs on, and without the flag those commits never land. Add `workspace: "branch"` on `developer`, `data-writer`, `docs-writer`, and `debugger` — the roles whose job changes code or data in the repository and commits it themselves, on a job-scoped branch. Leave `researcher` and `tester` on the implicit `workspace: main` — the researcher's only product is a catalog document delivered back through the job's `result/`, and the tester commits only its scenarios folder, and only when a run writes or changes a scenario, so an isolated branch that a run reusing its scenarios never commits to would fail the runtime's own branch rule (both still get `can_commit_in_repo: true`). Give the `tester` one more key, `"commit_after_run": ["trials/"]`: a tester run can stop before it commits a scenario it wrote — at its time limit or on a cancel — and the runtime then commits, after every session, the uncommitted files under the prefixes this key names, so a scenario left behind never leaves the tree unclean. No other role carries it.

**What a re-run of `/lazy-experts.install` completes on existing entries.** The install skill never overwrites a field you set, and it never edits an entry's `aspects` at all: an aspect an older install seeded and the role no longer composes is removed by the plugin's migration step, which `/lazy-core.setup` runs after the install chain. A re-run fills the gaps around them. It seeds `can_commit_in_repo: true` on a writing-role or `tester` entry that has no such key at all, and writes `workspace: "branch"` on a `developer`, `data-writer`, `docs-writer`, or `debugger` entry that lacks one. It also seeds `commit_after_run: ["trials/"]` on a `tester` entry that has no such key and no explicit `can_commit_in_repo: false`; any value already there, an empty list included, stays. An explicit `can_commit_in_repo: false` or `workspace: "main"` is your choice and stays. A `researcher` or `tester` entry that still carries `workspace: "branch"` from an earlier install has that stale key removed. On every `developer` entry, existing ones included, a re-run also seeds the session limits `max_budget_usd: 57` and `timeout_sec: 7200`. On every `tester` entry, existing ones included, it seeds a session limit of `timeout_sec: 3600`. A limit you already set stays: a number you changed by hand is kept, and only an untouched seed is refreshed. No other role gets a limit. If you removed `lazy-memory.persona-aspect` from an entry to stop its memory, a re-run does not add it back.

**Building a fiction specialist by hand.** Pair `lazy-experts.fiction-writer` (or `lazy-experts.fiction-editor`, for a specialist that edits already-drafted scenes instead of drafting them) with a genre aspect (`sci-fi` or `fantasy`). For the writer, append `lazy-experts.discipline-aspect`; the editor takes no aspect beyond the genre one. Append `lazycortex-core:lazy-memory.persona-aspect` too if the specialist should grow persistent memory — the seeded entries carry it. Leave `can_commit_in_repo` unset for either role — both deliver through the review payload channel rather than committing a file, same as `interpreter`, `reviewer`, and `editor`. Never add `lazy-experts.tech-writing-aspect` to a fiction specialist — it bans the figurative language the fiction roles exist to write.

**Bring an aspect from another plugin.** The `aspects` array accepts `<plugin-namespace>:<aspect-file-name>` references. An aspect is a markdown file, not a skill: the reference resolves to `references/<aspect-file-name>.md` inside that plugin, so `lazycortex-experts:lazy-experts.game-dev-aspect` names `references/lazy-experts.game-dev-aspect.md`. A reference that resolves to no file fails the job. If a plugin you have installed ships an aspect, check its block documentation for the correct reference string to use here.

**Resolve conflicting aspects.** If two aspects impose contradictory obligations (rare, but possible when layering a domain-specific aspect over a highly opinionated second one), reordering them does not help — order sets no precedence. A contradiction between aspects is a defect in the composition: drop one of the two aspects from the entry, or replace it with one whose obligations agree with the other.

## See also

- The **design-time agents** block (`design-time-agents.md`) and the **execution-stage agents** block (`execution-stage-agents.md`) — describe the generic agents and how the technical-lifecycle agents function as a linear pipeline.
- The **aspects** block (`aspects.md`) — describes the domain aspect files (technical and fiction) and the cross-cutting aspects, and shows what each one obliges the composing agent to do.
- The **install-and-audit** block (`install-and-audit.md`) — bootstraps the plugin and seeds specialist entries per the role table, technical classes vs fiction classes.
