---
chapter_type: block
summary: "Per-project overlay guidelines under docs/guidelines/data/ refine the YAML, JSON and TOML canon; install scaffolds them and they win on conflict."
diagram_spec:
  anchor: "How an overlay is read"
  request: "Flow of guideline layers from the plugin canon through the project overlay, the project rules and CLAUDE.md, showing each later layer overriding the earlier one, with install scaffolding the overlay stubs once and the reviewer and writer agents reading the layers"
source_skills:
  - lazy-data.install
  - lazy-data.yaml-guidelines
  - lazy-data.json-guidelines
  - lazy-data.toml-guidelines
last_regen: 2026-12-17
source_sha: 12cb59ea7c664cc888564ce039b7416d002b8f26
surface_sha: 556d5b5f4a3e577da445384e5b39ae7b68d173031e262c3146c867e5cd6d30a3
---

# Project overlays

The plugin ships one canon for your data files, but every project has a few conventions of its own: a key order for service configs, a naming scheme for CI jobs, a stricter limit on line length for a particular file. The overlay block is the place for those. It is three short Markdown files in your repository, one per format, that refine the canon without touching the plugin. Nothing is shipped for you to maintain: the plugin only scaffolds the empty stubs, and the content is yours.

## What's in this block

**`docs/guidelines/data/yaml_guidelines.md`**, **`json_guidelines.md`** and **`toml_guidelines.md`** are the three overlay files. The YAML overlay refines the YAML canon, the TOML overlay the TOML canon, and the JSON overlay the canon for the whole JSON family (JSON, including `.webmanifest` files, which are strict JSON, plus JSONC, JSON5 and JSON Lines). Each is plain Markdown. Write your project's additions in it as ordinary guideline prose, in the same shape the canon uses: a clause, and what it requires.

**`lazy-data.yaml-guidelines`**, **`lazy-data.json-guidelines`** and **`lazy-data.toml-guidelines`** are the canon files each overlay refines. An overlay is always read after the canon file of its topic, so it can be short: state only where your project differs, not what the canon already says.

**`lazy-data.install`** is what puts the overlays in place. Its overlay step writes a stub for each of the three files that is absent. A stub opens with the header `Project additions to <topic> guidelines` and carries three comment lines: that the lazy-data agents and skills read the file after the canon, where the canon lives, and that anything you add below overrides it on conflict. An overlay that already exists is yours and install leaves it byte for byte, whatever it contains. Re-running install never overwrites your additions.

## How they work together

The layers a data-file check or review draws on are ordered from weakest to strongest, and a later layer wins on a conflict:

1. the plugin canon;
2. your overlay under `docs/guidelines/data/`;
3. your own rules under `.claude/rules/` that scope themselves to data files;
4. `CLAUDE.md`.

A later layer can narrow a clause, replace it or switch it off. It never adds a new item to the checklist the reviewer works from, and a clause your project has overridden is never reported as a violation.

The readers of the overlay are the three agents. The `lazy-data.code-reviewer` collects every overlay file into the review manifest that `chk-data review` writes, and judges the files against the canon first and the overlay second. The `lazy-data.domain-writer` and `lazy-data.contract-writer` read the overlays when they are present before they write a block. The install step and the checker's own settings are the other way a project is configured, and they stay separate: an overlay is guidance, not configuration.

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

The overlay is the project-side half of the discipline block: the canon and the two path-scoped rules say how data files are written everywhere, and the overlay says how they are written here. The stubs come from the install step described in the install-and-audit chapter, and its audit check on overlays confirms that each file exists and opens with its header; a missing header is repaired by hand, because install never touches a file that holds your text. The reviewer that applies the overlay is described in the agents chapter, and the review phase that collects it in the checkers chapter.

## How an overlay is read

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  pluginCanon["Plugin canon"]
  projectOverlay["Project overlay"]
  projectRules["Project rules"]
  claudeMd["CLAUDE.md"]
  installScaffold["Install"]
  reviewerAgent["Reviewer agent"]
  writerAgent["Writer agent"]

  pluginCanon -->|overridden by| projectOverlay
  projectOverlay -->|overridden by| projectRules
  projectRules -->|overridden by| claudeMd
  installScaffold -->|stubs once| projectOverlay
  pluginCanon -->|read by| reviewerAgent
  projectOverlay -->|read by| reviewerAgent
  projectRules -->|read by| reviewerAgent
  claudeMd -->|read by| reviewerAgent
  pluginCanon -->|read by| writerAgent
  projectOverlay -->|read by| writerAgent
  projectRules -->|read by| writerAgent
  claudeMd -->|read by| writerAgent

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef sub fill:#2e2240,stroke:#7e63a8,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef service fill:#1e4a5f,stroke:#4abce2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  class pluginCanon entry
  class projectOverlay action
  class projectRules action
  class claudeMd action
  class installScaffold guard
  class reviewerAgent service
  class writerAgent service
```
