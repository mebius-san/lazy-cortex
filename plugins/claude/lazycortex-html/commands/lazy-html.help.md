---
description: "Run when the operator asks what lazycortex-html enforces, how HTML, Jinja templates and CSS are checked in this repo, or which command runs the markup checks."
execution-discipline-waiver: "static help text — no executable steps"
---
Output the block below verbatim to the user. Do not summarize, rephrase, or add commentary. Do not invoke any tools. Do not log this run.

---

**lazycortex-html** — markup discipline as a plugin: one canon and one checker for HTML pages, Jinja templates, template fragments and CSS, plus the HTML and CSS language provider for other lazycortex plugins. Install once per repo via `/lazy-html.install`.

**Skills** (invoke as `/<name>` or via Skill tool):

- `lazy-html.install` — quiet install: mirrors the rules, deploys the `chk-html` wrapper into `cli/` and the launcher into `~/.local/bin`, scaffolds `docs/guidelines/html/` overlay stubs, syncs the file templates, installs the pinned djLint, seeds the agents' model tiers, registers the reviewer expert. Asks nothing. Idempotent.
- `lazy-html.audit` — read-only health report: rule mirror, references, plugin artifacts, the `chk-html` wrappers, overlay stubs, scaffold registry, djLint, checker settings, the edit hook, the reviewer expert.
- `lazy-html.check-style` — seven-step review of changed markup: reads the canon and the overlay, inspects what no checker can prove, runs `chk-html`, runs the guideline review, fixes, re-verifies.

**Agents** (dispatch via the Agent tool):

- `lazy-html.code-reviewer` — judges changed markup against the canon and the project overlay where the rule depends on meaning. Dispatched when `chk-html review` prints a manifest; reports findings and never edits. Registered by install as the expert `html.code-reviewer`.
- `lazy-html.domain-writer` — writes a `Domain(<group>):` block for a rule of the product the markup implements, in the comment syntax the file takes, with the group checked against the project's domain-groups dictionary.
- `lazy-html.contract-writer` — writes a `Contract:` block for a promise other code builds on: an id a script selects, a block a child template fills, the arguments of a macro, a custom property other stylesheets redefine.

**Checker** (run from the project root):

- `bash ./cli/chk-html all <path> -q` — both phases over a file or a directory; without a path, the directory it is started in.
- `hcf` phase — layout, comments, naming and the CSS rules; shipped with the plugin.
- `djl` phase — structure of HTML and template tags, attribute rules, the accessibility floor; djLint at the pinned version with the canon's rule set.
- `bash ./cli/chk-html review [<path> ...]` — the guideline review phase, not part of `all`: collects the changed files and the guideline layers into a manifest, names the reviewer agent and exits 2 while the review is pending; `--base <ref>` diffs against that ref; `--render <findings.json>` prints the agent's findings and exits 1 on a `FAIL`.
- A finding is silenced only by a `waiver: <reason>` comment on the line above it.

**Hook** (registered automatically):

- `lazy-html.check-style` — after every `Edit` or `Write` of a file with one of the plugin's extensions, runs the `hcf` phase on that file and hands its findings back as context. It never blocks the edit, says nothing about a clean file and skips a path under `exclude` in `[html.hcf]` of `project.toml`.

**Rules** (loaded automatically):

- `lazy-html.style` — markup and CSS critical reminders + Verification Order. Triggers on HTML, template and CSS files.
- `lazy-html.comments` — comment reminders: which syntax per file kind, purpose comments, markers, waivers, knowledge blocks. Triggers on the same files.

**References** (the canon):

- `lazy-html.guidelines-index` — entry point.
- `lazy-html.markup-guidelines` — HTML and Jinja templates.
- `lazy-html.css-guidelines` — CSS.
- `lazy-html.comment-guidelines` — purpose comments, markers, waivers, `Contract:` and `Domain(…):` blocks.
- `lazy-html.checking-guidelines` — `chk-html`, every check, the review phase, configuration.

**File templates** (a new file starts from one):

- `markup-template.html` — a complete page; `jinja-template.html` — a Jinja template, also for any `.html` under `templates/`; `fragment-template.html` — a fragment under `partials/`; `stylesheet-template.css` — a stylesheet.

**Plugin CLI:**

- `knowledge-blocks` verb — the language provider: returns the marker blocks written in `<!-- -->`, `{# #}` and `/* */` comments of markup and CSS files, each tied to the markup it describes.
- `changed-files` verb — prints the changed and untracked files that carry one of the plugin's extensions, one per line.

<!-- help-block:start -->
**Documentation:**

- [install-and-first-check](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-html/help/walkthroughs/install-and-first-check.md) — Install lazycortex-html, run the whole-project markup check once, then bring one file clean with the guided check-style pass.
- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-html/help/troubleshooting.md) — Common failures when installing lazycortex-html and checking markup with chk-html and check-style — symptoms, likely causes, fixes.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-html/help/faq.md) — Quick answers about setting up, running and understanding markup checks with lazycortex-html.

Offline copy at `~/.claude/plugins/cache/.../plugins/claude/lazycortex-html/help/`.
<!-- help-block:end -->

See `README.md` in the plugin for full scenarios and examples.
