## Why this plugin

Markup drifts faster than code, because the browser accepts almost anything. Templates grow unindented loop bodies, pages collect inline styles, stylesheets repeat the same colour in forty rules, and comments that explain the internals ship to every visitor. No linter objects, so nobody notices until the file is unreadable.

`lazycortex-html` is the markup discipline layer for projects that use `lazycortex-core`. It ships one canon for HTML pages, Jinja templates, template fragments and CSS, and one checker, `chk-html`, that holds every such file to it with one code path: a page without template tags is a template that uses none. A hook runs the checker on every edited file, a reviewer agent judges what no checker can prove, and two writer agents record the knowledge the markup alone cannot say. The plugin is also the language provider for HTML and CSS, so the knowledge blocks written in markup comments reach the wiki like the ones written in code.

## Who it's for

- **Projects that render HTML from Jinja templates** — Flask, FastAPI and similar backends — and want templates held to the same standard as their Python.
- **Teams that keep HTML mockups in a spec catalog** and want them checked like any other source file.
- **Maintainers** who review Claude-authored markup and want the conventions enforced before the review, not during it.

## Blocks

- **install-and-audit** — Bootstrap and verify the plugin in a project. `/lazy-html.install` mirrors the `lazy-html.style` and `lazy-html.comments` rules, deploys the `chk-html` wrapper into `cli/` and the launcher into `~/.local/bin`, scaffolds the overlay stubs under `docs/guidelines/html/`, syncs the file templates, installs the pinned djLint with `uv tool install` when it is not on `PATH` (never in protected mode), seeds the model tiers of the plugin's agents and registers the reviewer as the expert `html.code-reviewer`. It asks nothing and is safe to re-run. `/lazy-html.audit` is the read-only counterpart: ten checks over the rule mirror, the references, the plugin tree, the wrappers, the overlays, the scaffold registry, djLint, the checker settings, the hook manifest and the expert entry. Members: lazy-html.install, lazy-html.audit, html_install_phases.py, html_audit_checks.py.
- **discipline** — Two path-scoped rules that load on every HTML, template and CSS file — `lazy-html.style` for markup, CSS and the verification order, `lazy-html.comments` for comment syntax, purpose comments, markers, waivers and knowledge blocks — plus the reference guidelines behind them: markup, CSS, comments and checking. Members: lazy-html.style, lazy-html.comments, lazy-html.markup-guidelines, lazy-html.css-guidelines, lazy-html.comment-guidelines, lazy-html.checking-guidelines, lazy-html.guidelines-index.
- **checkers** — `chk-html`, the one command that checks markup. Its `hcf` phase is shipped with the plugin and checks layout, comments, naming and the CSS rules; its `djl` phase runs djLint at a pinned version with the canon's rule set. Both phases share one finding format and one `waiver:` mechanism, and both treat a page, a template, a fragment and a stylesheet alike. The guideline review is a third phase that is deliberately not part of `all`: `chk-html review` collects the scope (the paths given, else the files changed against `HEAD` plus untracked ones, or a diff against `--base <ref>`) and every guideline layer that applies, writes a manifest under `.runtime/lazy-html/review/`, names the `lazy-html.code-reviewer` agent and exits 2 while the review is pending; `chk-html review --render <findings.json>` prints the agent's findings and exits 1 on a `FAIL`. `/lazy-html.check-style` pairs the checker run and the review with a read of the changed files against the canon. Members: chk, hcf.py, djl.py, html_review.py, html_changed_files.py, lazy-html.check-style.
- **agents** — Three dispatched agents that read the canon and the project overlay before acting. `lazy-html.code-reviewer` is the review phase's agent: it reads the manifest `chk-html review` builds, judges each file against the rules the canon marks as judged in review, and writes its findings as JSON; it never edits the files it reviews. `lazy-html.domain-writer` writes `Domain(<group>):` blocks — a rule of the product the markup implements — with the group taken from the project's domain-groups dictionary and `Domain(unfiled):` when no group fits. `lazy-html.contract-writer` writes `Contract:` blocks — a promise other code builds on. Both writers pick the comment syntax the file takes and place the block above the construct it describes. Members: lazy-html.code-reviewer, lazy-html.domain-writer, lazy-html.contract-writer.
- **hook** — A PostToolUse hook fired on every `Edit` and `Write`. It registers from the plugin's `hooks/hooks.json` when the plugin is enabled, with no install step. For a file that carries one of the plugin's extensions it runs the `hcf` phase on that file and returns the findings as context for the next turn. It never blocks the edit, stays silent on a clean file, and skips a path the `exclude` setting in `[html.hcf]` of `project.toml` names. Members: lazy-html.check-style.sh, hooks.json, html_check_style_hook.py.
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
