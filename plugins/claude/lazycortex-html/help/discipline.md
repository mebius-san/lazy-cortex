---
chapter_type: block
summary: The markup canon Claude follows on every HTML, template and CSS file — two always-on rules plus the reference guidelines behind them.
diagram_spec:
  anchor: "How the canon layers load"
  request: "Show what Claude reads when it touches an HTML, template or CSS file: the two path-scoped rules load automatically, they point to four reference guidelines read before a non-trivial change, and the project overlay under docs/guidelines/html is read last and overrides the canon on conflict."
source_skills:
  - lazy-html.checking-guidelines
  - lazy-html.comment-guidelines
  - lazy-html.comments
  - lazy-html.css-guidelines
  - lazy-html.guidelines-index
  - lazy-html.markup-guidelines
  - lazy-html.style
last_regen: 2026-12-02
source_sha: 56db5207d6853233715997d17008016c5aac1d0e
surface_sha: c7c454e17d88e57050c062a22f984ba04d7ac8f1c70b982c3598b4245e6eb600
---
# Markup discipline: one canon for pages, templates and CSS

Markup drifts because the browser accepts almost anything. This block is the part of `lazycortex-html` that tells Claude, and anyone reading along, what good markup looks like in your project. Open or edit an HTML page, a Jinja template, a template fragment or a stylesheet, and the rules load into the session without any command from you. One canon covers all of them: a page with no template tags is a template that happens to use none, and CSS is held to the same standard whether it sits in a `.css` file or in a `<style>` element.

The block has two layers. Two short rules carry the reminders Claude breaks most often. Four reference guidelines, plus an index, hold the full canon and are read before any non-trivial change.

## What's in this block

**`lazy-html.style` (rule).** Loads on every `.html`, `.htm`, `.html.j2`, `.html.jinja`, `.html.jinja2` and `.css` file. It lists the most-violated markup and CSS rules, the order in which to verify work, and the hard prohibitions. The reminders include:

- two-space indentation and lines of at most 117 characters;
- one root per fragment, and a fixed order inside `<head>`;
- no inline `style` unless its value is a template expression;
- kebab-case class and id names, and snake_case template names, each at least three characters;
- one declaration per line in CSS, ordered from outside in;
- colour literals only inside custom-property declarations;
- a waiver for `!important`, a duplicated property or a vendor prefix.

**`lazy-html.comments` (rule).** Loads on the same files and covers everything about comments:

- which syntax a file takes: `{# … #}` in a template, `<!-- … -->` in a plain page, `/* … */` in CSS;
- the purpose comment every block after a blank line starts with;
- the markers `TODO:`, `TMP:`, `DBG:`, `ref:`, `guard:`, `opt:`, `limit:`, `Decision:` and `waiver:`, each of which needs a clause after the colon;
- how a waiver is placed and how far it reaches;
- the `Domain(…):` and `Contract:` knowledge blocks.

**`lazy-html.markup-guidelines` (reference).** The full canon for HTML and Jinja:

- layout, wrapped opening tags and blank lines;
- the structure of a complete page and of a template (`extends`, imports, `set`, macros, blocks);
- naming for classes, ids and template names;
- inline styles, character references and the accessibility floor;
- spacing and quoting inside template tags.

Each rule is marked with the check that enforces it, or flagged as judged in review.

**`lazy-html.css-guidelines` (reference).** The same treatment for CSS:

- one thing per line;
- the top-to-bottom structure of a stylesheet, and the outside-in declaration order in a table;
- named values: colours, and sizes, durations and layers that more than one rule uses;
- custom-property naming by category (`--color-…`, `--space-…`, and so on);
- the rules of use for `!important`, duplicate properties, selector depth and vendor prefixes.

**`lazy-html.comment-guidelines` (reference).** The long form of the comments rule: every marker with its meaning, the waiver mechanism, and the exact format of `Domain(…):` and `Contract:` blocks with examples in each comment syntax.

**`lazy-html.checking-guidelines` (reference).** How the markup checker behaves:

- the two phases, `hcf` and `djl`, and every check of `hcf`;
- the verification order and the guideline review phase;
- the djLint rule set the canon uses, waivers, and the optional `html` configuration section.

**`lazy-html.guidelines-index` (reference).** The entry point. It says which file to read for which job: markup and comment guidelines for pages and templates, CSS and comment guidelines for stylesheets, the checking guidelines for running checks. It also states the boundaries below.

## How they work together

The rules are the always-on layer. Because they are path-scoped, they cost nothing in sessions that never touch markup. When Claude is about to make a non-trivial change, the rules point it to the reference guidelines. When a project has its own conventions, they live in two overlay files, `docs/guidelines/html/markup_guidelines.md` and `css_guidelines.md`, which the plugin's install step creates as stubs. An overlay is read after the canon file it refines and wins on conflict. An overlay never switches a check off.

Which file to reach for:

- **Writing or changing a page, template or fragment:** the markup and comment guidelines.
- **Writing or changing CSS:** the CSS and comment guidelines.
- **Running or interpreting checks:** the checking guidelines.
- **Reviewing markup:** the first three files.

A few rules in the canon bind Claude's behaviour, and no tool run can see them:

- A touched file is brought fully clean, including findings that were there before your edit.
- `chk-html` is always run with `-q`, on the changed file after each task and on the whole project before a commit: `bash ./cli/chk-html all -q`.
- djLint is never run by hand, because its own defaults are a different rule set and ignore waivers.
- No check is disabled or relaxed without your explicit approval for that exact change. That covers an `exclude` entry, an extra allowed language and a raised line limit. When the markup is right and the check is wrong, Claude proposes a narrow waiver and asks.
- A waiver comment is the only exemption mechanism. Tool directives such as `djlint:off` are not used.
- Marker comments already in a file are never removed, reworded or moved without your approval.
- Claude never writes a `Domain(…):` block by hand. It dispatches `lazy-html.domain-writer`, and for a `Contract:` block `lazy-html.contract-writer`.

## Where this fits

The rules state what the canon asks. The `checkers` block proves the form, and the `agents` block covers what a checker cannot prove: whether a purpose comment states a purpose, whether a name says what the element is, whether a waiver's reason holds. The `overlay` block is where your project adds its own conventions. The `install-and-audit` block mirrors the two rules into your project's `.claude/rules/` and scaffolds the overlay stubs.

Two boundaries apply throughout:

- The code inside a `<script>` element follows your project's JavaScript canon. This canon governs only where the element sits and how it is indented.
- Visible text and attribute values are data in the product's language. The canon governs names, structure and comments, which are always English.

## How the canon layers load

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  claudeTouchesFile["Claude touches an HTML, template or CSS file"]
  rulesLoad["Two path-scoped rules load automatically"]
  nonTrivialChange{"Non-trivial change?"}
  proceedOnRules["Change proceeds on the two rules alone"]
  readGuidelines["Read the four reference guidelines"]
  readOverlay["Read the project overlay under docs/guidelines/html last"]
  overlayConflicts{"Overlay conflicts with canon?"}
  overlayWins["Overlay overrides the canon"]
  canonStands["Canon applies as written"]

  claudeTouchesFile -->|match path| rulesLoad
  rulesLoad -->|point to guidelines| nonTrivialChange
  nonTrivialChange -->|trivial| proceedOnRules
  nonTrivialChange -->|non-trivial| readGuidelines
  readGuidelines -->|then read| readOverlay
  readOverlay -->|compare| overlayConflicts
  overlayConflicts -->|conflict| overlayWins
  overlayConflicts -->|no conflict| canonStands

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class claudeTouchesFile entry
  class nonTrivialChange guard
  class overlayConflicts guard
  class rulesLoad action
  class proceedOnRules action
  class readGuidelines action
  class readOverlay action
  class overlayWins success
  class canonStands success
```
