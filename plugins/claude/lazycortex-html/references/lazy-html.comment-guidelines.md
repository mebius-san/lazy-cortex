---
description: Comment canon for HTML, Jinja templates and CSS — which comment syntax to use, purpose comments, marker comments, waivers, and Contract and Domain knowledge blocks.
---
# Comment Standards
<!-- when: unsure whether a markup comment rule is enforced by chk-html or judged in review -->

The comment system is the one the project's other languages use, written in the comment syntax of markup. Where a rule names a check in backticks (`block-comment`), the `hcf` phase of `chk-html` enforces it; a rule without one is judged in review.

## Which comment syntax (`comment-kind`)
<!-- when: adding a comment to a template, plain page or stylesheet: which syntax and which line -->

| Where | Syntax | Why |
|---|---|---|
| A template: a file that holds any template tag | `{# … #}` | A template comment never reaches the browser. |
| A plain page: a file with no template tag | `<!-- … -->` | The only comment HTML has. |
| CSS, in a file or in a `<style>` element | `/* … */` | The only comment CSS has. |

An HTML comment in a template ships to every visitor, with whatever it says about the internals. It is used there only for text the browser must receive — a conditional comment, a marker another tool reads from the rendered page — and then it carries a waiver.

A comment stands on lines of its own. A comment that shares its line with markup or CSS is not used (`comment-placement`).

## Purpose comments (`block-comment`)
<!-- when: starting a chunk of markup or CSS after a blank line, or wording its opening comment -->

- Every logical block starts with a purpose comment. A block is any chunk of markup or CSS that follows a blank line.
- The comment says what the block is for, in one line when possible. It starts with a lowercase letter; a marker and the text of a knowledge block keep their own capitals.
- It explains the role of the block on the page, never restates the tags: `{# transport controls #}`, not `{# a div with buttons #}`.
- A closing line — a closing tag, an `{% end… %}` statement, `{% else %}`, a closing `}` — is not the start of a block and takes no comment.
- A `waiver:` line is not a purpose comment: it exempts a check and says nothing about the block. A block that needs both has the purpose comment first and the waiver below it. Every other marker — `TODO:`, `guard:`, a knowledge block — is a comment and opens a block.
- The check proves the comment is there. Whether it states a real purpose is judged in review.

```html
{# chapter tester #}
<section class="chapter-tester">
  {# selection area #}
  <div class="selection-row">
    …
  </div>

  {# transport controls #}
  <div id="action-buttons-slot">
    {% include "tester/partials/buttons.html" %}
  </div>
</section>
```

The content of `<script>`, `<pre>` and `<textarea>` is outside this rule.

## Marker comments (`marker-clause`)
<!-- when: writing TODO, TMP, DBG, ref, guard, opt, limit or Decision, or editing near a marker -->

A marker is a comment whose text starts with a fixed prefix. The register of the prefix encodes its category: CAPS markers are temporary, Capitalized markers open standalone knowledge blocks, lowercase markers are one-line annotations. A marker already in a file is never removed, reworded or moved without the operator's approval; the review reads the diff for it.

| Marker | Meaning |
|---|---|
| `TODO: <what is missing>` | Unfinished work or a planned change. |
| `TMP: <what and until when>` | Temporary markup that must go before the work is done. |
| `DBG: <what it shows>` | Diagnostic markup used during development. |
| `ref: <where>` | A pointer to related markup, styles or code elsewhere. |
| `guard: <what is rejected>` | Directly above an `{% if %}` that protects the markup below from a missing or empty value. |
| `opt: <assumption>` | A performance-driven choice; the clause names what outside the marked lines keeps it correct. |
| `limit: <ceiling>, <upgrade path>` | A deliberate simplification that is correct at the current scale. |
| `Decision: <chose X, not Y> — <why>` | A recorded fork; the reason continues on the following comment lines. |
| `waiver: <reason>` | An intentional exception from a rule of this canon. |

- Every marker carries a clause after the colon. A bare marker is a finding.
- The clause keeps the shape the table gives it: a `limit:` names the ceiling, a comma, then the upgrade path; a `Decision:` names the choice, a dash, then the reason; a `guard:` stands directly above its `{% if %}` or `{% elif %}`. `marker-clause` checks the shape; what the clause says is judged in review.
- `guard:` marks only a protective condition. An `{% if %}` that chooses between two regular outcomes is not a guard and takes a plain purpose comment. Judged in review.

```html
{# guard: no portrait uploaded, the placeholder block below is skipped #}
{% if hero.portrait_url %}
  <img class="hero-portrait" src="{{ hero.portrait_url }}" alt="{{ hero.name }}">
{% endif %}
```

## Waivers
<!-- when: writing a waiver comment in markup or CSS, or tempted by djlint:off -->

- A waiver is a `waiver: <reason>` comment on the line directly above the line a finding names. Comment lines between the waiver and that line belong to the same comment run and do not break the reach.
- The reason says why the markup is right as written. An empty reason grants nothing.
- A waiver covers one line. A tag wrapped over several lines is covered by a waiver above its first line.
- Indentation, line length, blank lines, whitespace, purpose comments and marker clauses are never waivable: they have no legitimate exception.
- Tool directives such as `djlint:off` are not used (`tool-directive`). The waiver is the only exemption mechanism, so every exemption carries its reason.

```html
{# waiver: the swatch shows a colour the designer is still choosing, it has no class yet #}
<span class="colour-swatch" style="background: #6fb1d3"></span>
```

## Knowledge blocks
<!-- when: placing blank lines around a Contract or Domain block in markup or CSS -->

A knowledge block is a standalone comment block that records what the markup alone cannot say. It is separated by a blank line from the markup around it and from any other comment (`marker-clause`); the start of the file and the opening line of the enclosing node count as a separation above. The project's wiki tooling collects these blocks from every language, so their wording is published prose.

### Format
<!-- when: looking for a sample of a Domain or Contract block in a template or CSS comment -->

The header line opens the block; the lines below it are its text. Both shapes are valid in each comment syntax:

```html
{#
  Domain(shop.checkout):
  # Order summary
  The summary lists every line of the order with its price, then the delivery
  cost, then the total. The total is the only figure shown in bold.
#}
```

```css
/* Contract: */
/* Every colour of the page is read from a custom property of the root rule, */
/* so a theme replaces the palette by redefining those properties alone. */
```

### `Domain(<group>):`
<!-- when: recording a product rule about what a screen shows, or picking its domain group -->

- Describes a rule of the product the markup implements: what a screen shows, in which order, under which condition.
- The group is lowercase with at least two dot-separated segments — the subject area, then the topic, each of lowercase letters, digits and hyphens — and comes from the project's domain-groups dictionary. The shape is checked by `marker-clause`; membership in the dictionary is judged in review. A group is never invented; a block whose group is not in the dictionary yet is written `Domain(unfiled):` and reported until `/lazy-wiki.knowledge-sweep` adds the group and refiles the block.
- The first line of the text is the title, written `# Title`.
- The text names no class, id, macro or file: it describes the product, never the markup. Judged in review.

### `Contract:`
<!-- when: a script, test, child template or other stylesheet relies on an id, block, macro or property -->

- Records a promise other code builds on and a plausible edit could silently break: an id or data attribute a script or a test selects, a block a child template fills, the arguments a macro accepts, a custom property other stylesheets redefine.
- `Contract:` stands alone on its line; the promise follows on the next lines.
- The text states what the other side may rely on, never how the markup delivers it. Judged in review.
- A promise nobody builds on, or one no realistic edit can break, is not written. Judged in review.

```html
{#
  Contract:
  The element with id "chapters-list" is the swap target of the party and
  place selectors: its content is replaced as a whole, so nothing outside
  this fragment may keep a reference to a node inside it.
#}

{# chapter list, replaced on every selection #}
<div class="panel-body" id="chapters-list">
  {% include "tester/partials/chapters.html" %}
</div>
```

### Where a block sits
<!-- when: choosing the element, macro or CSS rule a Contract or Domain block belongs to -->

- A block sits above the construct it describes: the next element, template block or CSS rule after it. One blank line separates the block from that construct, which then opens with its own purpose comment. The separation is checked by `marker-clause`; whether the next construct is the one described is judged in review.
- A block inside a `{% macro %}` describes the whole macro.

## Inline code (`comment-markup`)
<!-- when: putting a class, id or other code name in backticks inside a markup comment -->

Inline code references in comments and knowledge blocks are wrapped in a single backtick, never the double-backtick pair reStructuredText uses. A run of exactly two backticks in a comment is the wrong flavour, while a full triple-backtick fence is a different construct and is allowed. The rule holds for every comment syntax; visible text and attribute values are content the page shows and are not judged.

## Spec paths (`spec-link`)
<!-- when: a markup comment is about to mention a spec file or a decision record -->

A comment never points at a spec file by its path (`docs/specs/<name>-design.md`). A spec is renamed, split or deleted while the path in the markup stays, and the pointer carries the history of a decision into the markup instead of the rule itself: state the rule. A `Decision:` marker's `<path>#D-NNN` token is the one allowed link, because it names a decision record. The check is on only when the `hcf` setting `spec_link_paths`, printed by `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> config-get hcf --key spec_link_paths`, names the project's spec directories; `<html-cli>` is the plugin's `bin/lazycortex-html` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_html_locator.py root lazycortex-html` prints.

## Language (`language`)
<!-- when: the page or project documents are not in English and a comment is being written -->

Comments are English, whatever language the page shows and whatever language the project's documents use. The generated documentation is translated from the blocks; the source stays English.
