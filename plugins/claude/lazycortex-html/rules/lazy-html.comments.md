---
description: Comment critical reminders for HTML, Jinja templates and CSS — comment syntax per file kind, purpose comments, markers, waivers, Contract and Domain knowledge blocks. Triggers on HTML, template and CSS files.
paths:
  - "**/*.html"
  - "**/*.htm"
  - "**/*.html.j2"
  - "**/*.html.jinja"
  - "**/*.html.jinja2"
  - "**/*.css"
---
# Markup comments (LLM-read)

Critical reminders of the comment canon for any HTML page, Jinja template, fragment or stylesheet. Read the canon before writing or changing a comment: `${CLAUDE_PLUGIN_ROOT}/references/lazy-html.comment-guidelines.md`. Markup, CSS and checking reminders live in the sibling rule `lazy-html.style.md`.

## Comment syntax

- **A template — a file that holds any template tag**: `{# … #}`.
- **A plain page — a file with no template tag**: `<!-- … -->`.
- **CSS, in a file or in a `<style>` element**: `/* … */`.
- **An HTML comment in a template**: only for text the browser must receive, and then it carries a waiver.
- **A comment stands on lines of its own**, never on a line with markup or CSS.
- **Comments are English**, whatever language the page shows.
- **Inline code is wrapped in a single backtick**, never a run of two; a triple-backtick fence is allowed.
- **A comment never names a spec file by its path** — state the rule; the `<path>#D-NNN` token on the line of a `Decision:` marker is the one allowed link.

## Purpose comments

- **Every block after a blank line starts with a purpose comment.** A closing line — a closing tag, `{% end… %}`, `{% else %}`, a closing `}` — starts no block and takes none.
- **It says what the block is for**, never restates the tags, in one line when possible, starting with a lowercase letter.
- **`waiver:` is not a purpose comment.** A block that needs both has the purpose comment first and the waiver below it. Every other marker opens a block.
- **The content of `<script>`, `<pre>` and `<textarea>`** is outside this rule.

## Markers

Every marker carries a clause after the colon; a bare marker is a finding.

- `TODO: <what is missing>` — unfinished work or a planned change.
- `TMP: <what and until when>` — temporary markup that must go before the work is done.
- `DBG: <what it shows>` — diagnostic markup used during development.
- `ref: <where>` — a pointer to related markup, styles or code elsewhere.
- `guard: <what is rejected>` — directly above an `{% if %}` that protects the markup below from a missing or empty value; an `{% if %}` that chooses between two regular outcomes takes a plain purpose comment.
- `opt: <assumption>` — a performance-driven choice; names what outside the marked lines keeps it correct.
- `limit: <ceiling>, <upgrade path>` — a deliberate simplification correct at the current scale.
- `Decision: <chose X, not Y> — <why>` — a recorded fork; the reason continues on the following comment lines.
- `waiver: <reason>` — an intentional exception from a rule of the canon.

## Waivers

- **Placement**: on the line directly above the line a finding names. Comment lines between the waiver and that line belong to the same comment run and do not break the reach.
- **Reach**: one line. A tag wrapped over several lines is covered by a waiver above its first line.
- **Reason**: says why the markup is right as written; an empty reason grants nothing.
- **Never waivable**: indentation, line length, blank lines, whitespace, purpose comments, marker clauses, double backticks and spec paths in comments.
- **The only exemption mechanism**: tool directives such as `djlint:off` are not used.

## Knowledge blocks

- **Shape**: the header line opens the block, the text follows on the lines below — inside one comment, or as a run of one-line comments.
- **Separation**: a blank line separates the block from the markup around it and from any other comment; the start of the file and the opening line of the enclosing node count as a separation above.
- **Placement**: above the construct it describes — the next element, template block or CSS rule — with one blank line between them; that construct then opens with its own purpose comment. A block inside a `{% macro %}` describes the whole macro.
- **`Domain(<group>):`** — a rule of the product the markup implements. The first text line is the title, `# Title`. The text names no class, id, macro or file.
- **The group** is lowercase with at least two dot-separated segments and comes from the project's domain-groups dictionary. A group is never invented: with no fitting group the block is written `Domain(unfiled):` and is reported until it is refiled.
- **`Contract:`** — a promise other code builds on and a plausible edit could silently break. The marker stands alone on its line; the text states what the other side may rely on, never how the markup delivers it. A promise nobody builds on, or one no realistic edit can break, is not written.

```html
{#
  Domain(shop.checkout):
  # Order summary
  The summary lists every line of the order with its price, then the total.
#}

{# order summary #}
<div class="order-summary">
  …
</div>
```

## Hard prohibitions

- **Never remove, reword or move a marker already in a file** without the operator's approval.
- **Never write a `Domain(…):` block by hand — dispatch `lazy-html.domain-writer`**; for a `Contract:` block dispatch `lazy-html.contract-writer`.

## Enforcement

The `hcf` phase of `chk-html` reports `comment-kind`, `comment-placement`, `block-comment`, `marker-clause`, `tool-directive`, `language`, `comment-markup` and, when `spec_link_paths` lists the project's spec directories, `spec-link`. Whether a purpose comment states a purpose, whether a `guard:` marks a protective condition, whether a waiver's reason holds and what a knowledge block says are judged in review.
