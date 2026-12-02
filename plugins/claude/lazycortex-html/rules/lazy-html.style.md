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

- **2-space indentation, 117-char lines.** Elements and template blocks nest in one ladder: the body of `{% for %}` / `{% if %}` / `{% block %}` is indented like element content.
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
- **A touched file is brought fully clean, old findings included.**
- **Source is English** — comments and names; visible text is data in the product's language.

## Verification Order

1. **`chk-html all <file> -q`** after every task or fix; the directory when more than three files in it changed.
2. **`chk-html all -q`** when the implementation is complete and before any commit.

Invoke the runner as `bash ./cli/chk-html`. Full semantics, every check and the config keys: `${CLAUDE_PLUGIN_ROOT}/references/lazy-html.checking-guidelines.md`.

## Hard prohibitions

- **Never run `djlint` directly** — `chk-html` applies the canon's rule set and the waiver mechanism; a direct run reports a different set.
- **Never disable or relax a check without explicit user approval given in this conversation for that exact change** — `html.exclude`, `html.allowed_languages`, `html.max_line_length`, a djLint config file, a tool directive. Fix the markup; when the check is wrong, propose a narrow waiver and ask.
- **Always pass `-q` to `chk-html`.**
- **Never restyle the code inside `<script>` by these rules** — it follows the project's JavaScript canon.
