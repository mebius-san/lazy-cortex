# lazycortex-html

HTML, Jinja template and CSS discipline as a plugin: one canon and one chk-html checker for pages, templates and stylesheets, plus the HTML and CSS language provider for other lazycortex plugins. Installs once per repo via /lazy-html.install.

## Why this plugin

Markup drifts faster than code, because the browser accepts almost anything. Templates grow unindented loop bodies, pages collect inline styles, stylesheets repeat the same colour in forty rules, and comments that explain the internals ship to every visitor. No linter objects, so nobody notices until the file is unreadable.

`lazycortex-html` is the markup discipline layer for projects that use `lazycortex-core`. It ships one canon for HTML pages, Jinja templates, template fragments and CSS, and one checker, `chk-html`, that holds every such file to it with one code path: a page without template tags is a template that uses none. A hook runs the checker's `hcf` phase on edited markup and style files, a reviewer agent judges what no checker can prove, and two writer agents record the knowledge the markup alone cannot say. The plugin is also the language provider for HTML and CSS, so the knowledge blocks written in markup comments reach the wiki like the ones written in code.

## Who it's for

- **Projects that render HTML from Jinja templates** — Flask, FastAPI and similar backends — and want templates held to the same standard as their Python.
- **Teams that keep HTML mockups in a spec catalog** and want them left out of the project-wide check. `/lazy-html.install` excludes `specs/**` when the project has no `exclude` list yet, and a mockup named explicitly is still checked.
- **Maintainers** who review Claude-authored markup and want the conventions enforced before the review, not during it.

## Blocks

- **install-and-audit** — Bootstrap and verify the plugin in a project. `/lazy-html.install` mirrors the `lazy-html.style` and `lazy-html.comments` rules, deploys the `chk-html` wrapper into `cli/` and the launcher into `~/.local/bin`, scaffolds the overlay stubs under `docs/guidelines/html/`, syncs the file templates, installs the pinned djLint with `uv tool install` when it is not on `PATH` (never in protected mode), seeds the model tiers of the plugin's agents and registers the reviewer as the expert `html.code-reviewer`. It asks nothing and is safe to re-run. `/lazy-html.audit` is the read-only counterpart: fourteen checks over the rule mirror, the references, the plugin tree, the wrappers, the overlay headers and links, the scaffold registry, the hook manifest, djLint, the expert entry, the agent model tiers, the checker settings and the per-user launcher. Members: lazy-html.install, lazy-html.audit, html_install_phases.py, html_audit_checks.py.
- **discipline** — Two path-scoped rules that load on every HTML, template and CSS file — `lazy-html.style` for markup, CSS and the verification order, `lazy-html.comments` for comment syntax, purpose comments, markers, waivers and knowledge blocks — plus the reference guidelines behind them: markup, CSS, comments and checking. Members: lazy-html.style, lazy-html.comments, lazy-html.markup-guidelines, lazy-html.css-guidelines, lazy-html.comment-guidelines, lazy-html.checking-guidelines, lazy-html.guidelines-index.
- **checkers** — `chk-html`, the one command that checks markup. Its `hcf` phase is shipped with the plugin and checks layout, comments, naming and the CSS rules; its `djl` phase runs djLint at a pinned version with the canon's rule set. Both phases share one finding format and one `waiver:` mechanism, and both treat a page, a template and a fragment alike; a stylesheet is checked by `hcf` only. The guideline review is a third phase that is deliberately not part of `all`: `chk-html review` collects the scope (the paths given, else the files changed against `HEAD` plus untracked ones, or a diff against `--base <ref>`) and every guideline layer that applies, writes a manifest under `.runtime/lazy-html/review/`, names the `lazy-html.code-reviewer` agent and exits 2 while the review is pending (with `CHK_REVIEW=headless` it runs that agent itself through the `claude` CLI); `chk-html review --render <findings.json>` prints the agent's findings and exits 1 on a `FAIL`. `/lazy-html.check-style` pairs the checker run and the review with a read of the changed files against the canon. Members: chk, hcf.py, djl.py, html_review.py, html_changed_files.py, lazy-html.check-style.
- **agents** — Three dispatched agents that read the canon and the project overlay before acting. `lazy-html.code-reviewer` is the review phase's agent: it reads the manifest `chk-html review` builds, judges each file against the rules the canon marks as judged in review, and writes its findings as JSON; it never edits the files it reviews. `lazy-html.domain-writer` writes `Domain(<group>):` blocks — a rule of the product the markup implements — with the group taken from the project's domain-groups dictionary and `Domain(unfiled):` when no group fits. `lazy-html.contract-writer` writes `Contract:` blocks — a promise other code builds on. Both writers pick the comment syntax the file takes and place the block above the construct it describes, or inside a `{% macro %}` when it describes the whole macro. Members: lazy-html.code-reviewer, lazy-html.domain-writer, lazy-html.contract-writer.
- **hook** — A PostToolUse hook fired on every `Edit` and `Write`. It registers from the plugin's `hooks/hooks.json` when the plugin is enabled, with no install step. For a file that carries one of the plugin's extensions, other than a `*.min.css` file or a file under `node_modules/`, `.venv/`, `vendor/` or `.obsidian/`, it runs the `hcf` phase on that file and returns the findings as context for the next turn. It never blocks the edit, stays silent on a clean file, and skips a path the `exclude` setting in `[html.hcf]` of `project.toml` names. Members: lazy-html.check-style.sh, hooks.json, html_check_style_hook.py.
- **knowledge** — The language provider for HTML and CSS. The `knowledge-blocks` verb of the plugin CLI finds `Contract:` and `Domain(…):` blocks in `<!-- -->`, `{# #}` and `/* */` comments and ties each to the element, template block or CSS rule it describes, so the wiki's domain tooling reads markup without parsing it. Members: lazycortex-html, html_blocks.py.
- **scaffold** — File skeletons synced into `.claude/templates/html/` by install and registered with `lazy-core.scaffold`, so a new file starts from the canon's structure: `markup-template.html` for a complete page, `jinja-template.html` for a Jinja template (the template extensions, and any `.html` under a `templates/` directory), `fragment-template.html` for a fragment under `partials/`, `stylesheet-template.css` for a stylesheet. Members: html/markup-template.html, html/jinja-template.html, html/fragment-template.html, html/stylesheet-template.css, html/scaffold.entries.json.
- **overlay** — Per-project additions to the canon in `docs/guidelines/html/markup_guidelines.md` and `css_guidelines.md`, scaffolded as stubs by install. Read after the canon and overriding it on conflict. Documentation only — no shipped files.

## Walkthroughs

- **install-and-first-check** — Bootstrap the plugin and see what the canon says about the markup already in the project. Path: `/lazy-html.install` → `chk-html all -q` → `/lazy-html.check-style` on one file to bring it clean.
## Requirements

- **Claude Code** with plugin support.
- **lazycortex-core** — installed and enabled.
- **Python 3.12+** — the checker, the hook and the language provider are Python, standard library only.
- **djLint** at the version the plugin pins — installed by `/lazy-html.install` through `uv`, found on `PATH`, or run through `uvx`. Only the `djl` phase needs it.
- **git** — the review phase and the `changed-files` verb read the changed files from it.

## Quick start

1. Run `/lazy-html.install` in the project.
2. Run `bash ./cli/chk-html all -q` to see every finding in the project's markup.
3. Run `/lazy-html.check-style` after a batch of markup edits, before committing.

## Dependencies

Requires these plugins from the same marketplace:

- [`lazycortex-core`](../lazycortex-core/) — Core skills, agents, and runtime daemon for Claude Code (expert runtime + agent-model routing + settings management)

## Skills

| Skill | Description |
|---|---|
| `lazy-html.audit` | Run when the operator asks whether markup checking is wired up correctly, or when it silently isn't working — `chk-html` missing or failing to launch, a `lazy-html.*` rule absent from `.claude/rules/`, djLint not found, the edit hook or the reviewer expert not firing. Read-only; a finding that asks for an action names its repair route, most often a re-run of `/lazy-html.install`. |
| `lazy-html.check-style` | Use when the user asks to review, check, or clean up HTML pages, Jinja templates or CSS they just changed — 'check my markup', 'review these templates against our guidelines', 'is this page ready to commit'. Run it after a batch of markup edits and before committing: it pairs a read of the files against the canon with the `chk-html` gate and the guideline review. |
| `lazy-html.install` | Run when the operator asks to set up markup checking in a repo, after a lazycortex-html update, when `chk-html` isn't on hand in a repo that should have it, or when `/lazy-html.audit` reports a missing rule, wrapper, overlay stub, scaffold entry, djLint or reviewer expert. |

## Documentation

Step-by-step walkthroughs, troubleshooting decision-tree, and FAQ for the scenarios above:

- [install-and-first-check](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-html/help/walkthroughs/install-and-first-check.md) — Install lazycortex-html, run the whole-project markup check once, then bring one file clean with the guided check-style pass.
- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-html/help/troubleshooting.md) — Common failures when installing lazycortex-html and checking markup with chk-html and check-style — symptoms, likely causes, fixes.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-html/help/faq.md) — Quick answers about setting up, running and understanding markup checks with lazycortex-html.

## Agents

| Agent | Description |
|---|---|
| `lazy-html.code-reviewer` | Use when new or changed HTML pages, Jinja templates or CSS need judging against the `lazy-html.*` guidelines and the project overlay — 'review templates/shop/cart.html against our guidelines'. Dispatched when `chk-html review` prints a manifest, or directly with a file list. Reports findings only and never edits; `/lazy-html.check-style` is the check-and-clean-up pass. |
| `lazy-html.contract-writer` | Use when a promise other code builds on in an HTML page, a Jinja template or a stylesheet needs a `Contract:` block — 'record that the tests select this id', an id or data attribute a script or a test selects, a block a child template fills, the arguments of a macro, a custom property other stylesheets redefine; a new promise or a reworded one. Pick it over domain-writer when the knowledge is a promise to other code, not a product rule. |
| `lazy-html.domain-writer` | Use when a product rule that an HTML page, a Jinja template or a stylesheet implements needs a `Domain(…):` block — 'document what the order summary shows next to its markup', what a screen shows, in which order, under which condition, or an existing block after the rule changed — or when parked `Domain(unfiled):` blocks must be refiled (dispatch with `refile=true`). Pick it over contract-writer when the knowledge is a product rule, not a promise other code builds on. |

## Commands

| Command | Description |
|---|---|
| `lazy-html.help` | Run when the operator asks what lazycortex-html enforces, how HTML, Jinja templates and CSS are checked in this repo, or which command runs the markup checks. |

## Rules

| Rule | Description |
|---|---|
| `lazy-html.comments.md` | Comment critical reminders for HTML, Jinja templates and CSS — comment syntax per file kind, purpose comments, markers, waivers, Contract and Domain knowledge blocks. Triggers on HTML, template and CSS files. |
| `lazy-html.style.md` | Markup style critical reminders + Verification Order for HTML, Jinja templates and CSS. Triggers on HTML, template and CSS files. |

## Hooks

| Hook | Trigger | Description |
|---|---|---|
| `lazy-html.check-style` | `Edit\|Write` | PostToolUse hook for lazy-html. |

## Installation

Add the marketplace once, then install this plugin — run inside Claude Code:

```
/plugin marketplace add mebius-san/lazy-cortex
/plugin install lazycortex-html@lazycortex
/reload-plugins
```

Skills appear as `lazycortex-html:<skill.name>`.

## Usage

Invoke skills with slash commands:

```
/lazy-html.audit
/lazy-html.check-style
/lazy-html.install
```
