---
description: "Run when the operator asks what lazycortex-data enforces, how YAML, JSON and TOML files are checked in this repo, or which command runs the data-file checks."
execution-discipline-waiver: "static help text — no executable steps"
---
Output the block below verbatim to the user. Do not summarize, rephrase, or add commentary. Do not invoke any tools. Do not log this run.

---

**lazycortex-data** — data-file discipline as a plugin: one canon and one checker for YAML, JSON, JSONC, JSON5, JSONL and TOML files, plus the language provider for those formats for other lazycortex plugins. Install once per repo via `/lazy-data.install`.

**Skills** (invoke as `/<name>` or via Skill tool):

- `lazy-data.install` — quiet install: mirrors the rules, deploys the `chk-data` wrapper into `cli/` and the launcher into `~/.local/bin`, scaffolds `docs/guidelines/data/` overlay stubs, syncs the file templates, installs the pinned yamllint, seeds the agents' model tiers, registers the reviewer expert, completes the `[data.dcf]` table of `project.toml`. Asks nothing. Idempotent.
- `lazy-data.audit` — read-only health report: rule mirror, references, plugin artifacts, the `chk-data` wrappers, overlay stubs, scaffold registry, yamllint, checker settings, the edit hook, the reviewer expert.
- `lazy-data.check-style` — seven-step review of changed data files: reads the canon and the overlay, inspects what no checker can prove, runs `chk-data`, runs the guideline review, fixes, re-verifies.

**Agents** (dispatch via the Agent tool):

- `lazy-data.code-reviewer` — judges changed data files against the canon and the project overlay where the rule depends on meaning. Dispatched when `chk-data review` prints a manifest; reports findings and never edits. Registered by install as the expert `data.code-reviewer`.
- `lazy-data.domain-writer` — writes a `Domain(<group>):` block for a rule of the product a data file implements, in the comment syntax the file takes, with the group checked against the project's domain-groups dictionary.
- `lazy-data.contract-writer` — writes a `Contract:` block for a promise other code builds on: a key a program reads, the shape of a table, a value another file refers to.

**Checker** (run from the project root):

- `bash ./cli/chk-data all <path> -q` — both phases over a file or a directory; without a path, the directory it is started in.
- `dcf` phase — parsing, layout, comments and the data-file rules; shipped with the plugin.
- `yml` phase — structure of YAML files; yamllint at the pinned version with the canon's rule set.
- `bash ./cli/chk-data review [<path> ...]` — the guideline review phase, not part of `all`: collects the changed files and the guideline layers into a manifest, names the reviewer agent and exits 2 while the review is pending; `--base <ref>` diffs against that ref; `--render <findings.json>` prints the agent's findings and exits 1 on a `FAIL`.
- A finding is silenced only by a `waiver: <reason>` comment on the line above it.

**Hook** (registered automatically):

- `lazy-data.check-style` — after every `Edit` or `Write` of a file with one of the plugin's extensions, runs the `dcf` phase on that file and hands its findings back as context. It never blocks the edit, says nothing about a clean file and skips a file programs write and a path under `exclude` in `[data.dcf]` of `project.toml`.

**Rules** (loaded automatically):

- `lazy-data.style` — data-file critical reminders + Verification Order. Triggers on YAML, JSON and TOML files.
- `lazy-data.comments` — comment reminders: which syntax per file kind, purpose comments, markers, waivers, knowledge blocks. Triggers on the same files.

**References** (the canon):

- `lazy-data.guidelines-index` — entry point.
- `lazy-data.yaml-guidelines` — YAML.
- `lazy-data.json-guidelines` — JSON, JSONC, JSON5 and JSONL.
- `lazy-data.toml-guidelines` — TOML.
- `lazy-data.comment-guidelines` — purpose comments, markers, waivers, `Contract:` and `Domain(…):` blocks.
- `lazy-data.checking-guidelines` — `chk-data`, every check, the review phase, configuration.

**File templates** (a new file starts from one):

- `yaml-template.yaml` — a YAML file; `toml-template.toml` — a TOML file; `json-template.json` — a JSON file; `jsonc-template.jsonc` — a JSONC file; `json5-template.json5` — a JSON5 file; `jsonl-template.jsonl` — a JSONL file.

**Plugin CLI:**

- `knowledge-blocks` verb — the language provider: returns the marker blocks written in the comments of YAML, TOML, JSONC and JSON5 files, each tied to the entry it describes.
- `changed-files` verb — prints the changed and untracked files that carry one of the plugin's extensions, one per line.

<!-- help-block:start -->
**Documentation:**

- [install-and-first-check](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-data/help/walkthroughs/install-and-first-check.md) — Install data-file checking, see what the canon says about the YAML, JSON and TOML files already in the project, and bring one file clean.
- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-data/help/troubleshooting.md) — Common failure modes of lazycortex-data install and check-style — symptoms, likely causes, and fixes.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-data/help/faq.md) — Short answers about how lazycortex-data checks YAML, JSON and TOML files, what runs automatically, and which agent or command to reach for.

Offline copy at `~/.claude/plugins/cache/.../plugins/claude/lazycortex-data/help/`.
<!-- help-block:end -->

See `README.md` in the plugin for full scenarios and examples.
