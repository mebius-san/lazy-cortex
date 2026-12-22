---
description: Markup style critical reminders + Verification Order for HTML, Jinja templates and CSS. Triggers on HTML, template and CSS files.
paths:
  - "**/*.html"
  - "**/*.htm"
  - "**/*.html.j2"
  - "**/*.html.jinja"
  - "**/*.html.jinja2"
  - "**/*.css"
---
# Markup style (LLM-read)

Critical reminders for any HTML page, Jinja template, fragment or stylesheet. One canon covers them all: a page without template tags is a template that uses none. Read the canon before a non-trivial change: `${CLAUDE_PLUGIN_ROOT}/references/lazy-html.markup-guidelines.md` and `lazy-html.css-guidelines.md` beside it. Project deltas live in `${CLAUDE_PROJECT_DIR}/docs/guidelines/html/markup_guidelines.md` and `css_guidelines.md` (overlays — read after the canon, override on conflict). Comments — syntax per file kind, purpose comments, markers, waivers, `Contract:` and `Domain(…):` blocks — have their own reminders in the sibling rule `lazy-html.comments.md`.

## Top-violated rules

- **2-space indentation, lines within `max_line_length`** — the limit `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> config-get hcf --key max_line_length` prints. Elements and template blocks nest in one ladder: the body of `{% for %}` / `{% if %}` / `{% block %}` is indented like element content.
- **A fragment has one root**; a page's `<head>` goes charset, viewport, title, stylesheets, scripts.
- **CSS selectors chain at most three compounds; a vendor prefix needs a waiver.**
- **No inline `style`** unless its value carries a template expression — style through a class.
- **Characters or named references** (`&mdash;`), never numeric ones (`&#9881;`).
- **Names are kebab-case, at least three characters, English**: classes, ids, custom properties.
- **Template names are snake_case, at least three characters**: `{% set %}` targets, macros and their parameters, blocks, loop variables, import aliases — never `i`, `x`, `item`.
- **Template order**: `{% extends %}`, then `{% import %}` / `{% from %}`, then `{% set %}`, macros, blocks; an import never sits inside a block or a macro.
- **One space on each side of `=`** in `{% set %}` and in keyword arguments.
- **CSS: one declaration per line, one selector per line**, `}` alone on its line, one space after the colon.
- **CSS declarations go outside in**: position and layout, box model, typography, visual, motion.
- **Colour literals only in custom-property declarations**; every other rule reads `var(--…)`.
- **`!important` and a duplicated property need a waiver.**
- **A wrapped opening tag** aligns its attributes under the first one and keeps `>` on the last attribute's line.
- **Every element is closed, every `{% endblock %}` names its block, every `<button>` states its `type`.**
- **A waiver comment is the only exemption**, never `djlint:off`; its placement and reach are in `lazy-html.comments.md`.
- **The whole project is left clean**: a finding in any file, opened by the change or not, older than the change or not, keeps the work open until it is fixed or waived with a real reason where its check allows a waiver. A finding stays only on the operator's direct order, never on the decision of whoever does the work.
- **Source is English** — comments and names; visible text is data in the product's language.

## Verification Order

The moment of the work decides the scope of each run. Step 1, the local check, runs after every task and every fix. Step 2, the whole-project check, runs when the implementation is complete, after each cycle of review and fixes, and before any commit. Step 3 is the guideline review and runs on its own cadence — see § Guideline-review cadence. Step 4 is the final gate: it runs once, at the very end.

| Moment | Check |
|---|---|
| After every task or fix | local (step 1) |
| Implementation complete; after a cycle of review and fixes | whole project (step 2) |
| Before any commit | whole project (step 2) |
| Final gate (step 4) | whole project |

**Project-runner precedence.** The project may declare its own runner: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get html --key check_cmd --scope merged` prints it, `null` when none is declared. A declared runner replaces `chk-html` at every step below. A project rule or a `docs/guidelines/html/*.md` overlay declaring its own runner has the same effect; only the command differs, never the order. `<core-cli>` and `<html-cli>` are the `bin/lazycortex-core` and `bin/lazycortex-html` files under the roots `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_html_locator.py root <plugin>` prints for `lazycortex-core` and `lazycortex-html`.

1. **`chk-html all <file> -q`** — the local check: both phases on the files edited, after every task and every fix. For a change of more than three files in the same directory run `chk-html all <dir>/ -q` instead. This is the inner loop — fix every finding before moving on, including the ones that were already there before the edit: a changed file leaves the loop clean as a whole, not clean only on its new lines.
2. **`chk-html all -q`** — the whole-project check, run from the project root: when the implementation is complete, after each cycle of review and fixes, and before any commit — not after a single task or fix. No further work until clean.
3. **`chk-html review`** — guideline review of the change by the `lazy-html.code-reviewer` agent. Covers what `hcf` and `djl` cannot prove: whether a purpose comment states a purpose, naming semantics, overlay conformance — the rules the canon marks "judged in review". The command prints a manifest and a dispatch directive and **exits 2 while the review is pending**. **You** dispatch the agent it names, then render its findings with `chk-html review --render <findings.json>`. A `FAIL` finding blocks the commit exactly as a checker finding does. Skipping this step because "the checkers are green" is a violation: the checkers do not cover these rules, and it is **not** part of `chk-html all`.
4. **Final gate** — once, when the whole work is finished: `chk-html all -q` with no path, from the project root. It starts only when nothing is left open: the implementation is complete, the review has run as many rounds as the rule of the session or the job calls for, and every fix is done. Never after a single task, a single fix, or one review round, and never as a pre-commit step. Read the full output; a filtered view (`head`, `grep`, `tail`) hides findings. Green means exit 0 and a `Success` summary line from every phase — `hcf` reports its findings in the summary line, never in the exit status; anything red keeps the work open and is reported with the failing names, never presented as passing or dismissed as pre-existing.

Invoke the runner as `bash ./cli/chk-html`. Full semantics, every check and the config keys: `${CLAUDE_PLUGIN_ROOT}/references/lazy-html.checking-guidelines.md`.

## Guideline-review cadence

One review dispatch carries the entire guideline canon regardless of how many files it judges — cost is fixed per run, not per file, and per-file runs prove less because each sees only its own file. Batch the scope; do not run the phase per edit.

- **Recommended** — run `chk-html review` at the end of a logical piece of work, and after a subagent cycle that produced substantial markup. "Substantial" is the author's call; a one-line fix does not earn its own dispatch, a new page or template does.
- **MANDATORY** — run it at the end of a full cycle of planned work: the last step of a plan, before reporting the plan complete. A plan whose final step did not run the review is not finished, and saying so in a summary is not a substitute for running it.
- **Scope the diff to the work, not to the last commit.** The default scope is the working tree against `HEAD`, so a unit of work with intermediate commits would only get its tail reviewed. Pass `chk-html review --base <ref>` naming the commit the work started from (for a branch, its merge-base with the integration branch) so the whole unit is reviewed at once.

## Hard prohibitions

- **Never run `djlint` directly** — `chk-html` applies the canon's rule set and the waiver mechanism; a direct run reports a different set.
- **Never disable or relax a check without explicit user approval given in this conversation for that exact change** — `exclude`, `allowed_languages`, `max_line_length`, `spec_link_paths` in `[html.hcf]` of `project.toml`, a djLint config file, a tool directive. Fix the markup; when the check is wrong, propose a narrow waiver and ask.
- **Name only the project's runner when telling the user how to run checks** — `chk-html` or the runner `html.check_cmd` declares. No alternative suggestions (`or run djlint directly`), no `optional` variants, no environment-setup lines beside it.
- **Always pass `-q` to `chk-html`.**
- **Never leave a pending review undecided.** `chk-html review` exiting `2` means a scope has been manifested and nobody has reviewed it. Close it one of two ways: dispatch `lazy-html.code-reviewer` with the manifest and render its findings, or — when you cannot dispatch it in the current context, for any reason including a standing prohibition on invoking agents — ask the operator via `AskUserQuestion` what to do with this scope. Moving on and mentioning the pending review in a summary is the violation, not the fix.
- **The review runs as many rounds as the rule of the session or the job calls for.**
- **Never restyle the code inside `<script>` by these rules** — it follows the project's JavaScript canon.
