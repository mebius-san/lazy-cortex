---
description: Markup canon for HTML pages, Jinja templates and template fragments — layout, structure, naming, attributes and template tags.
---
# Markup Standards
<!-- when: unsure whether the markup canon covers a file, or which phase enforces a markup rule -->

The rules below apply to every file that holds HTML: a complete page, a Jinja template, a fragment under `partials/`, a file of macros. Where a rule names a check in backticks (`indent`), the `hcf` phase of `chk-html` enforces it; a rule with a code such as `H025` is enforced by the `djl` phase; a rule with neither is judged in review. `lazy-html.checking-guidelines.md` lists every check.

## Philosophy
<!-- when: considering a wrapper element, an omitted closing tag, or a second way to do the same markup -->

- Explicit over implicit: every element is closed, every attribute value is quoted, every block is named at its end.
- One way to write a thing. Two files that do the same job read the same. Judged in review.
- The simplest structure that carries the content. An element that carries nothing — no semantics, no style hook, no behaviour hook — is removed. Judged in review.
- The source is written for the next reader of the file, never for the browser: the browser accepts almost anything. This is the principle behind every rule below, not a rule of its own.

## Layout

### Indentation (`indent`)
<!-- when: indenting nested elements, Jinja blocks, else branches or comments -->

- Two spaces per level. No tab character anywhere in leading whitespace.
- A line that opens a node — an element, a Jinja block statement, a CSS rule or declaration — is indented exactly two spaces deeper than the line that opened its parent. A node at the top of the file starts in column one.
- HTML elements and Jinja block statements nest in one ladder: the body of `{% for %}`, `{% if %}`, `{% block %}`, `{% macro %}` is indented like the content of an element.
- A closing tag or an `{% end… %}` statement on its own line sits in the column of the line that opened it. `{% else %}` and `{% elif %}` sit in the column of their `{% if %}`.
- No element is exempt: the children of `<html>`, `<head>` and `<body>` are indented too.
- A comment line sits in the column of the node it precedes.

Correct:

```html
<ul class="party-list">
  {% for party in parties %}
    <li class="party-item">{{ party.name }}</li>
  {% endfor %}
</ul>
```

Wrong — the loop body sits in the column of the loop:

```html
<ul class="party-list">
  {% for party in parties %}
  <li class="party-item">{{ party.name }}</li>
  {% endfor %}
</ul>
```

### Line length (`line-length`)
<!-- when: a markup line is too long: a URL, an SVG path or a long attribute value -->

- At most `max_line_length` characters — the limit `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> config-get hcf --key max_line_length` prints (`<html-cli>` is the plugin's `bin/lazycortex-html` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_html_locator.py root lazycortex-html` prints).
- A line whose overflow is one unbreakable token — a URL, a data URI — is accepted as it is. Everything else is wrapped, a long attribute value included: an SVG path continues on the next lines inside its quotes.

### Wrapping an opening tag (`tag-wrap`)
<!-- when: an opening tag with many attributes does not fit on one line -->

- A tag that fits the line stays on one line.
- A tag that does not fit keeps its name and first attribute on the first line. Every following line holds attributes only, aligned under the first attribute.
- The closing `>` sits on the line of the last attribute, never alone.

```html
<input type="radio" name="party_id"
       value="{{ party.entity_id }}" id="party-{{ party.entity_id }}"
       hx-post="/tester/chapter/select/party">
```

### Blank lines and whitespace (`blank-lines`, `whitespace`)
<!-- when: setting blank lines between markup blocks or at the edges of an element -->

- Exactly one blank line separates two logical blocks. Two blank lines in a row never occur.
- No blank line directly after an opening line or directly before a closing line of the same node.
- No trailing whitespace. The file ends with exactly one newline.

### Tags and attributes
<!-- when: writing a tag: letter case, attribute quotes, void elements, closing tags, repeats -->

- Tag names and attribute names are lowercase (`H009`, `H010`).
- Every attribute value is quoted with double quotes, with no space around `=` (`attribute-quote`, `H012`). A value that itself contains double quotes — a JSON payload — takes single quotes and a waiver is not needed.
- A void element ends with `>`, never with `/>` (`H018`). Every other element has its closing tag, including `<p>`, `<li>`, `<td>` and `<html>`, and no closing tag stands without its element (`element-close`, `H025`).
- An attribute appears once per tag (`H037`).

## File structure

### A complete page
<!-- when: creating a full HTML page or adding a meta, title, stylesheet or script to its head -->

1. `<!DOCTYPE html>` on the first line (`H007`).
2. `<html>` with a `lang` attribute (`H005`, `H055`).
3. `<head>`: `<meta charset>` first, then the viewport, then `<title>` (`H016`), then stylesheets, then scripts (`head-order`).
4. `<body>`.

### A template (`template-order`)
<!-- when: creating a Jinja template, partial or macro file, or placing extends, import, set or block -->

1. `{% extends %}` first, when the template extends another (`T041`).
2. `{% import %}` and `{% from %}` statements, one per line, directly below.
3. `{% set %}` statements that name the constants of the file.
4. `{% macro %}` definitions.
5. `{% block %}` definitions, in the order the parent declares them; that order is judged in review, because the check reads one file.

- A template that extends another holds nothing outside its blocks (`T042`).
- An `{% endblock %}` and an `{% endmacro %}` name what they close: `{% endblock content %}`, `{% endmacro render_card %}` (`template-end-name`).
- An `{% import %}` never sits inside a block or a macro.
- A fragment holds one root construct: one element or one template block (`fragment-root`). A fragment that needs two roots is two fragments. A file of macros holds macros only (`fragment-root`) and is not a fragment.

### No duplication
<!-- when: about to copy markup, or to reuse a block name or a static id in one file -->

- Markup that repeats with different data is one macro or one included fragment, never a copy. Judged in review.
- A block name is used once per template (`T043`). A static `id` is used once per file (`H053`).

## Naming

### Classes and ids (`name-format`)
<!-- when: naming a class or an id in markup -->

- kebab-case: lowercase words joined by single hyphens (`panel-header`, `skill-card`).
- At least three characters. A one- or two-letter class (`b`, `hd`) names nothing.
- A name says what the element is, never how it looks: `price-total`, not `red-bold`. Judged in review.
- A class token or id that contains a template expression (`party-{{ party.entity_id }}`) is data and is not checked.

### Template names (`template-name`)
<!-- when: naming a Jinja variable, macro, parameter, block, loop variable or import alias -->

- Every name a template defines is snake_case, at least three characters: a `{% set %}` target, a macro and its parameters, a block, a loop variable, an import alias, a `{% with %}` target, a `{% call(…) %}` parameter. A leading underscore marks a macro private to its file.
- A macro name starts with a verb that says what it produces: `render_skill_card`, `format_price`. Judged in review.
- Loop variables are named after the item (`for party in parties`), never `i`, `x` or `item`. The check rejects the short names and `item`; whether the name fits the item is judged in review.

### Language (`language`)
<!-- when: the page is shown in another language and names, ids or comments are being written -->

- Class names, ids and comments are English, whatever language the page shows. Visible text is data and is written in the language of the product.

## Attributes and values

### No inline styles (`inline-style`)
<!-- when: about to put a style attribute on an element -->

A `style` attribute is a magic literal: a value with no name, repeated wherever it is needed. Styling goes through a class.

- Allowed without a waiver: a `style` whose value carries a template expression, because the value is data only the template knows (`style="width: {{ percent }}%"`).
- Everything else needs a class, or a waiver that says why this value cannot have one.

### Character references (`numeric-entity`)
<!-- when: inserting a special character or an HTML entity -->

- A character is written as itself (`—`) or as its named reference (`&mdash;`).
- A numeric reference (`&#9881;`, `&#x2699;`) is a magic number and is not used.

### Behaviour hooks
<!-- when: adding a button, a link to an external site or a javascript: URL -->

- `javascript:` URLs are not used (`H019`).
- A `<button>` states its `type` (`H043`): a button without one submits the form around it.
- External links use `https` (`H022`).

### Accessibility floor
<!-- when: adding an image, label, iframe, tabindex, ARIA attribute or nested interactive element -->

The `djl` phase holds a page to a floor it can verify: `alt` on images (`H013`), a label that points at a real id (`H042`), no positive `tabindex` (`H046`), valid ARIA names and roles (`H048`, `H051`), no nested interactive elements (`H054`), a `title` on an `<iframe>` (`H045`).

## Template tags
<!-- when: writing Jinja expressions: spacing, quotes, set, disabled code, or renaming a macro or block -->

- One space inside the delimiters: `{{ value }}`, `{% if ready %}` (`T001`, `T032`).
- One space on each side of `=` in a keyword argument and in `{% set %}` (`template-spacing`): `{{ render_card(card, compact = true) }}`, `{% set page_size = 20 %}`.
- Strings inside template tags use double quotes, except inside a double-quoted attribute value, where they use single quotes (`template-quote`).
- A statement keyword never sits in an output tag (`T044`): `{% if %}`, not `{{ if }}`.
- A template tag inside an HTML comment still runs; code is disabled with a template comment (`T045`).
- No `{% set %}` for a value used once; the expression goes where it is used. Judged in review.
- No compatibility leftovers: a renamed macro or block is renamed everywhere, and no alias of the old name stays behind. Judged in review.

## AI output contract
<!-- when: markup work ends with chk-html findings left, or an edit touches a marker comment in markup -->

- The whole project is left clean: every finding `chk-html` reports in any file is fixed, or waived with a real reason where its check allows a waiver, whether or not the change opened that file or introduced the finding. A finding stays only on the operator's direct order, never on the decision of whoever does the work.
- A check is never switched off, narrowed or waived to make a finding go away. A waiver states why the markup is right as written.
- Marker comments already in a file are never removed, reworded or moved.
