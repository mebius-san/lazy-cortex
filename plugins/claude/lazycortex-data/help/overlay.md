---
chapter_type: block
summary: "Per-project overlay guidelines under docs/guidelines/data/ refine the YAML, JSON and TOML canon; install scaffolds them and they win on conflict."
diagram_spec:
  anchor: "How an overlay is read"
  request: "Flow of guideline layers from the plugin canon through the project overlay, the project rules and CLAUDE.md, showing each later layer overriding the earlier one, with install scaffolding the overlay stubs once; the reviewer agent reads all four layers, while the writer agents read only the plugin canon (its comment guidelines) and the project overlay, and have no edge from the project rules or CLAUDE.md"
source_skills:
  - lazy-data.install
  - lazy-data.yaml-guidelines
  - lazy-data.json-guidelines
  - lazy-data.toml-guidelines
last_regen: 2026-12-30
source_sha: 1379ad65deead12bd389ffe17c89caefc95e5c19
surface_sha: 556d5b5f4a3e577da445384e5b39ae7b68d173031e262c3146c867e5cd6d30a3
code_sha: cb0e886ebe0c392757c6f94b1c0c38bcbfa678a4242c81ce96f4451d718d4b16
---

# Project overlays

The plugin ships one canon for your data files, but every project has a few conventions of its own: a key order for service configs, a naming scheme for CI jobs, a stricter limit on line length for a particular file. The overlay block is the place for those. It is three short Markdown files in your repository, one per format, that refine the canon without touching the plugin. Nothing is shipped for you to maintain: the plugin only scaffolds the empty stubs, and the content is yours.

## What's in this block

**`docs/guidelines/data/yaml_guidelines.md`**, **`json_guidelines.md`** and **`toml_guidelines.md`** are the three overlay files. The YAML overlay refines the YAML canon, the TOML overlay the TOML canon, and the JSON overlay the canon for the whole JSON family (JSON, including `.webmanifest` files, which are strict JSON, plus JSONC, JSON5 and JSON Lines). Each is plain Markdown. Write your project's additions in it as ordinary guideline prose, in the same shape the canon uses: a clause, and what it requires.

**`lazy-data.yaml-guidelines`**, **`lazy-data.json-guidelines`** and **`lazy-data.toml-guidelines`** are the canon files each overlay refines. An overlay is always read after the canon file of its topic, so it can be short: state only where your project differs, not what the canon already says.

**`lazy-data.install`** is what puts the overlays in place. Its overlay step writes a stub for each of the three files that is absent. A stub opens with the header `Project additions to <topic> guidelines` and carries three comment lines: that the lazy-data agents and skills read the file after the canon, where the canon lives, and that anything you add below overrides it on conflict. An overlay that already exists is yours and install leaves it byte for byte, whatever it contains. Re-running install never overwrites your additions.

## How they work together

The layers a guideline review draws on are ordered from weakest to strongest, and a later layer wins on a conflict:

1. the plugin canon;
2. your overlay under `docs/guidelines/data/`;
3. your own rules under `.claude/rules/` that scope themselves to data files;
4. `CLAUDE.md`.

A later layer can narrow a clause, replace it or switch it off. It never adds a new item to the checklist the reviewer works from, and a clause your project has overridden is never reported as a violation.

The overlay is read by more than one kind of reader, and they do not all read the same layers:

- **The review.** `lazy-data.code-reviewer` collects every overlay file into the review manifest that `chk-data review` writes, reads all four layers, and judges the files against them.
- **The check-and-clean-up pass.** `/lazy-data.check-style` reads the canon and then the overlays on every run.
- **Your sessions.** The `lazy-data.style` rule, which loads on data files, tells a session that the overlays are read after the canon and override it on conflict.
- **The writers.** `lazy-data.domain-writer` and `lazy-data.contract-writer` read the canon's comment guidelines and the overlays that are present before they write a block. The domain writer also reads your domain-groups dictionary.
- **Expert jobs.** The plugin declares the canon and the overlays as guidelines for architect, planner, developer, reviewer, debugger and ui-designer jobs, so a job in one of those roles receives your additions too.

The checker's own settings are the other way a project is configured, and they stay separate: an overlay is guidance, not configuration.

### Linking a section to the canon

A job receives its guideline files in sections, with a table of contents. An overlay section whose heading matches a canon heading is delivered together with that canon section, and your text wins on conflict. Two optional HTML comments steer this. Each goes on a line of its own, right after the section's heading and before its text:

- `<!-- when: <case> -->` names the case in which the section is needed, in the words of the work. The table of contents shows it; a section without one is listed by its heading.
- `<!-- overrides: <canon heading> -->` links a section with a different heading to the canon section it changes. When the canon repeats that heading, name the enclosing headings too, outermost first, joined by ` > `.

A section that matches no canon section is still delivered, on its own and marked as your project's. A marker that names no heading, or several, never loses the section.

Two limits matter:

- **An overlay never switches a check off.** The checks of the `dcf` and `yml` phases are configuration, and loosening one (an `exclude` entry, an extra allowed language, a higher line limit) needs your explicit approval for that exact change. A narrow `waiver:` comment in the data file is the way to accept one known finding. Writing "ignore this check" into an overlay does nothing to the checker.
- **An overlay is not a schema.** The canon governs layout, structure, comments and the names of keys. What a key means and which keys a file must hold belong to the program that reads the file, so put those in its own schema or documentation.

One more use is worth knowing. When your project keeps its own check aggregator, a runner declared in an overlay replaces `chk-data` at every step of the verification order, the same as a runner declared in the settings. The command is the only thing that changes, never the order. If both a settings key and an overlay name a runner, they must name the same command.

Reach for the overlay like this:

- **A convention only your project has** (an ordering of keys, a naming scheme, a stricter rule for one directory) — write it in the overlay of that format.
- **A canon clause that does not fit your project** — narrow or replace that clause in the overlay, naming it, so the reviewer stops reporting it.
- **A check that blocks a file that is right as written** — do not use the overlay. Ask for the narrow waiver or the configuration change, and approve it for that case only.
- **A rule about what the data means** — record it as a `Domain(<group>):` block next to the entry through the writer agents, not in the overlay.

## Where this fits

The overlay is the project-side half of the discipline block: the canon and the two path-scoped rules say how data files are written everywhere, and the overlay says how they are written here. The stubs come from the install step described in the install-and-audit chapter. `/lazy-data.audit` checks two things about them. One check confirms that each file exists and opens with its header: re-run `/lazy-data.install` to get a missing stub, and restore a missing header by hand, because install never touches a file that holds your text. Another, Check 24, warns when an `overrides` marker names a canon heading that is missing or repeated; correct the marker in your overlay. The reviewer that applies the overlay is described in the agents chapter, and the review phase that collects it in the checkers chapter.

## How an overlay is read

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  installStep["install"]
  pluginCanon["plugin canon"]
  projectOverlay["project overlay"]
  projectRules["project rules"]
  claudeMd["CLAUDE.md"]
  reviewerAgent["reviewer agent"]
  writerAgents["writer agents"]

  installStep -->|scaffolds stubs once| projectOverlay
  pluginCanon -->|overridden by| projectOverlay
  projectOverlay -->|overridden by| projectRules
  projectRules -->|overridden by| claudeMd

  pluginCanon -->|read by| reviewerAgent
  projectOverlay -->|read by| reviewerAgent
  projectRules -->|read by| reviewerAgent
  claudeMd -->|read by| reviewerAgent

  pluginCanon -->|comment guidelines read by| writerAgents
  projectOverlay -->|read by| writerAgents

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class installStep entry
  class pluginCanon action
  class projectOverlay action
  class projectRules action
  class claudeMd action
  class reviewerAgent success
  class writerAgents success
```
