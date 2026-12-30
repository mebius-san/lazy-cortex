# lazycortex-data

YAML, JSON and TOML data-file discipline as a plugin: one canon and one chk-data checker for data files, plus the YAML, JSON and TOML language provider for other lazycortex plugins. Installs once per repo via /lazy-data.install.

## Why this plugin

Data files drift quietly, because the program that reads them forgives almost everything. A JSON file collects a key written twice and nobody sees which value wins, a YAML file says `yes` where one parser reads a string and another a boolean, a TOML file loses the spacing that made its tables readable, and the comment that explained a setting ends up glued to the value it no longer describes. No linter objects, so nobody notices until a deploy reads the wrong value.

`lazycortex-data` is the data-file discipline layer for projects that use `lazycortex-core`. It ships one canon for YAML, JSON, JSONC, JSON5, JSON Lines and TOML, and one checker, `chk-data`, that holds every such file in its scope to it with one code path. A hook runs the checker's `dcf` phase on each data file Claude edits, a reviewer agent judges what no checker can prove, and two writer agents record the knowledge the data alone cannot say. The plugin is also the language provider for YAML, JSON and TOML, so the knowledge blocks written in data-file comments reach the wiki like the ones written in code.

## Who it's for

- **Projects whose behaviour lives in configuration** — service settings, pipelines, CI workflows, deployment manifests — and want those files held to the same standard as their code.
- **Teams that keep fixtures and seed data in the repository** and want them checked like any other source file.
- **Maintainers** who review Claude-authored data files and want the conventions enforced before the review, not during it.

## Blocks

- **install-and-audit** — Bootstrap and verify the plugin in a project. `/lazy-data.install` mirrors the `lazy-data.style` and `lazy-data.comments` rules, deploys the `chk-data` wrapper into `cli/` and the launcher into `~/.local/bin`, scaffolds the overlay stubs under `docs/guidelines/data/`, syncs the file templates, installs the pinned yamllint with `uv tool install` when it is not on `PATH` (never in protected mode), seeds the model tiers of the plugin's agents, registers the reviewer as the expert `data.code-reviewer` and adds the `[data.dcf]` table to `project.toml`. It asks nothing and is safe to re-run. `/lazy-data.audit` is the read-only counterpart: fourteen checks over the rule mirror, the references, the plugin tree, the wrappers, the overlays, the scaffold registry, the hook manifest, yamllint, the expert entry, the agent tiers and the checker settings. Members: lazy-data.install, lazy-data.audit, data_install_phases.py, data_audit_checks.py.
- **discipline** — Two path-scoped rules that load on data files — `lazy-data.style` for layout, format and the verification order, `lazy-data.comments` for comment syntax, purpose comments, markers, waivers and knowledge blocks in the formats that have comments — plus the reference guidelines behind them: YAML, JSON, TOML, comments and checking. Members: lazy-data.style, lazy-data.comments, lazy-data.yaml-guidelines, lazy-data.json-guidelines, lazy-data.toml-guidelines, lazy-data.comment-guidelines, lazy-data.checking-guidelines, lazy-data.guidelines-index.
- **checkers** — `chk-data`, the one command that checks data files. Its `dcf` phase is shipped with the plugin and checks parsing of the JSON family and TOML, duplicate keys of the JSON family and layout for every format, and comments for YAML, TOML, JSONC and JSON5; its `yml` phase runs yamllint at a pinned version with the canon's rule set, whatever yamllint configuration the project keeps. Both phases share one finding format and one `waiver:` mechanism. The guideline review is a third phase that is deliberately not part of `all`: `chk-data review` collects the scope (the paths given, else the files changed against `HEAD` plus untracked ones, or a diff against `--base <ref>`) and every guideline layer that applies, writes a manifest under `.runtime/lazy-data/review/`, names the `lazy-data.code-reviewer` agent and exits 2 while the review is pending; `chk-data review --render <findings.json>` prints the agent's findings and exits 1 on a `FAIL`. `/lazy-data.check-style` pairs the checker run and the review with a read of the changed files against the canon. Members: chk, dcf.py, yml.py, data_review.py, data_changed_files.py, lazy-data.check-style.
- **agents** — Three dispatched agents that read the canon and the project overlay before acting. `lazy-data.code-reviewer` is the review phase's agent: it reads the manifest `chk-data review` builds, judges each file against the rules the canon marks as judged in review, and writes its findings as JSON; it never edits the files it reviews. `lazy-data.domain-writer` writes `Domain(<group>):` blocks — a rule of the product the data encodes — with the group taken from the project's domain-groups dictionary and `Domain(unfiled):` when no group fits. `lazy-data.contract-writer` writes `Contract:` blocks — a promise other code builds on. Both writers write into YAML, TOML, JSONC and JSON5 only and place the block above the entry it describes. Members: lazy-data.code-reviewer, lazy-data.domain-writer, lazy-data.contract-writer.
- **hook** — A PostToolUse hook fired on every `Edit` and `Write`. It registers from the plugin's `hooks/hooks.json` when the plugin is enabled, with no install step. For a file that carries one of the plugin's extensions, other than one a program writes (tool dot-folders, dependency folders, lock files) and `include` does not bring back, it runs the `dcf` phase on that file and returns the findings as context for the next turn. It never blocks the edit, stays silent on a clean file, and skips a path the `exclude` setting in `[data.dcf]` of `project.toml` names. Members: lazy-data.check-style.sh, hooks.json, data_check_style_hook.py.
- **knowledge** — The language provider for YAML, JSON and TOML. The `knowledge-blocks` verb of the plugin CLI finds `Contract:` and `Domain(…):` blocks in `#`, `//` and `/* */` comments and ties each to the entry it describes, so the wiki's domain tooling reads data files without parsing them. Members: lazycortex-data, data_blocks.py.
- **scaffold** — File skeletons synced into `.claude/templates/data/` by install and registered with `lazy-core.scaffold`, so a new file starts from the canon's structure: one template per format — `yaml-template.yaml` (for `.yaml` and `.yml`), `toml-template.toml`, `json-template.json`, `jsonc-template.jsonc`, `json5-template.json5`, `jsonl-template.jsonl`. Members: data/yaml-template.yaml, data/toml-template.toml, data/json-template.json, data/jsonc-template.jsonc, data/json5-template.json5, data/jsonl-template.jsonl, data/scaffold.entries.json.
- **overlay** — Per-project additions to the canon in `docs/guidelines/data/yaml_guidelines.md`, `json_guidelines.md` and `toml_guidelines.md`, scaffolded as stubs by install. Read after the canon and overriding it on conflict. Documentation only — no shipped files. Members: lazy-data.install, lazy-data.yaml-guidelines, lazy-data.json-guidelines, lazy-data.toml-guidelines.

## Walkthroughs

- **install-and-first-check** — Bootstrap the plugin and see what the canon says about the data files already in the project. Path: `/lazy-data.install` → `chk-data all -q` → `/lazy-data.check-style` on one file to bring it clean.

## Requirements

- **Claude Code** with plugin support.
- **lazycortex-core** — installed and enabled.
- **Python 3.12+** — the checker, the hook and the language provider are Python, standard library only.
- **yamllint** at the version the plugin pins — installed by `/lazy-data.install` through `uv`, found on `PATH`, or run through `uvx`. Only the `yml` phase needs it.
- **git** — the review phase and the `changed-files` verb read the changed files from it.

## Quick start

1. Run `/lazy-data.install` in the project.
2. Run `bash ./cli/chk-data all -q` to see every finding in the project's data files.
3. Run `/lazy-data.check-style` after a batch of data-file edits, before committing.

## Dependencies

Requires these plugins from the same marketplace:

- [`lazycortex-core`](../lazycortex-core/) — Core skills, agents, and runtime daemon for Claude Code (expert runtime + agent-model routing + settings management)

## Skills

| Skill | Description |
|---|---|
| `lazy-data.audit` | Run when the operator asks whether YAML, JSON and TOML checking is wired up correctly, or when it silently isn't working — `chk-data` missing or failing to launch, a `lazy-data.*` rule absent from `.claude/rules/`, yamllint not found, the edit hook not declared, or the reviewer expert not firing. Read-only; a finding names its repair route, most often a re-run of `/lazy-data.install`. |
| `lazy-data.check-style` | Use when the user asks to review, check, or clean up YAML, JSON, JSONC, JSON5, JSONL or TOML files they just changed — 'check my config', 'review these data files against our guidelines', 'is this file ready to commit'. Run it after a batch of data edits and before committing: it pairs a read of the files against the canon with the `chk-data` gate and the guideline review. |
| `lazy-data.install` | Run when the operator asks to set up data-file checking (YAML, JSON, TOML) in a repo, after a lazycortex-data update, when `chk-data` isn't on hand in a repo that should have it, or when `/lazy-data.audit` reports a missing rule, wrapper, overlay stub, scaffold entry, yamllint or reviewer expert. |

## Documentation

Step-by-step walkthroughs, troubleshooting decision-tree, and FAQ for the scenarios above:

- [install-and-first-check](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-data/help/walkthroughs/install-and-first-check.md) — Install data-file checking, see what the canon says about the YAML, JSON and TOML files already in the project, and bring one file clean.
- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-data/help/troubleshooting.md) — Common failure modes of lazycortex-data install and check-style — symptoms, likely causes, and fixes.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-data/help/faq.md) — Short answers about how lazycortex-data checks YAML, JSON and TOML files, what runs automatically, and which agent or command to reach for.

## Agents

| Agent | Description |
|---|---|
| `lazy-data.code-reviewer` | Use when new or changed YAML, JSON, JSONC, JSON5, JSONL or TOML files need judging against the `lazy-data.*` guidelines and the project overlay — 'review config/routes.yaml against our guidelines'. Dispatched when `chk-data review` prints a manifest, or directly with a file list. Reports findings only and never edits; `/lazy-data.check-style` is the check-and-clean-up pass. |
| `lazy-data.contract-writer` | Use when a promise other code builds on in a YAML, TOML, JSONC or JSON5 file needs a `Contract:` block — 'record that the loader reads this key', a key another program reads, a field a consumer relies on, a value other files must keep; a new promise or a reworded one. Pick it over domain-writer when the knowledge is a promise to other code, not a product rule. |
| `lazy-data.domain-writer` | Use when a product rule that a YAML, TOML, JSONC or JSON5 file carries needs a `Domain(…):` block — what a setting means for the product, in which order entries apply, under which condition — or an existing block after the rule changed, or when parked `Domain(unfiled):` blocks must be refiled (`refile=true`). Pick it over contract-writer for a product rule, not a promise to other code. |

## Commands

| Command | Description |
|---|---|
| `lazy-data.help` | Run when the operator asks what lazycortex-data enforces, how YAML, JSON and TOML files are checked in this repo, or which command runs the data-file checks. |

## Rules

| Rule | Description |
|---|---|
| `lazy-data.comments.md` | Comment critical reminders for YAML, TOML, JSONC and JSON5 — comment syntax per format, purpose comments, markers, waivers, Contract and Domain knowledge blocks. Triggers on the data files that have comments. |
| `lazy-data.style.md` | Data-file style critical reminders + Verification Order for YAML, JSON, JSONC, JSON5, JSON Lines and TOML. Triggers on data files. |

## Hooks

| Hook | Trigger | Description |
|---|---|---|
| `lazy-data.check-style` | `Edit\|Write` | PostToolUse hook for lazy-data. |

## Installation

Add the marketplace once, then install this plugin — run inside Claude Code:

```
/plugin marketplace add mebius-san/lazy-cortex
/plugin install lazycortex-data@lazycortex
/reload-plugins
```

Skills appear as `lazycortex-data:<skill.name>`.

## Usage

Invoke skills with slash commands:

```
/lazy-data.audit
/lazy-data.check-style
/lazy-data.install
```
