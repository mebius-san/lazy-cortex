---
chapter_type: block
summary: "The markup canon Claude follows on every HTML, template and CSS file — two always-on rules plus the reference guidelines behind them."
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
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: c4d1e357daa6dbb8b337df550855557dfda79292410d72a0635935cbb5258af4
code_sha: 2d73c3813cd7167add33bce4c7f8051c6e38fbe9275c1c5e6c0a5d47bddfc09e
---
# Markup discipline: one canon for pages, templates and CSS

Markup drifts because the browser accepts almost anything. This block is the part of `lazycortex-html` that tells Claude, and anyone reading along, what good markup looks like in your project. Open or edit an HTML page, a Jinja template, a template fragment or a stylesheet, and the rules load into the session without any command from you. One canon covers all of them: a page with no template tags is a template that happens to use none, and CSS is held to the same standard whether it sits in a `.css` file or in a `<style>` element.

The block has two layers. Two short rules carry the reminders Claude breaks most often. Four reference guidelines, plus an index, hold the full canon and are read before any non-trivial change.

## What's in this block

**`lazy-html.style` (rule).** Loads on every `.html`, `.htm`, `.html.j2`, `.html.jinja`, `.html.jinja2` and `.css` file. It lists the most-violated markup and CSS rules, the order in which to verify work, the cadence of the guideline review, and the hard prohibitions. The reminders include:

- two-space indentation and lines within the configured length limit (`max_line_length` in the `[html.hcf]` table of `project.toml`, 117 characters by default);
- one root per fragment, and a fixed order inside `<head>`;
- no inline `style` unless its value is a template expression;
- characters or named references such as `&mdash;`, never numeric ones;
- kebab-case class and id names, and snake_case template names, each at least three characters;
- template order: `extends`, then imports, then `set`, macros and blocks, with one space on each side of `=` in `{% set %}` and keyword arguments;
- a wrapped opening tag aligned under its first attribute, every element closed, every `{% endblock %}` named, every `<button>` carrying a `type`;
- in CSS, one declaration and one selector per line, declarations ordered from outside in, selectors chaining at most three compounds;
- colour literals only inside custom-property declarations;
- a waiver for `!important`, a duplicated property or a vendor prefix.

**`lazy-html.comments` (rule).** Loads on the same files and covers everything about comments:

- which syntax a file takes: `{# … #}` in a template, `<!-- … -->` in a plain page, `/* … */` in CSS;
- the basics every comment follows: it stands on lines of its own, it is in English, inline code in it is wrapped in a single backtick (never a run of two), and it never names a spec file by its path, so it states the rule instead;
- the purpose comment every block after a blank line starts with;
- the markers `TODO:`, `TMP:`, `DBG:`, `ref:`, `guard:`, `opt:`, `limit:`, `Decision:` and `waiver:`, each of which needs a clause after the colon;
- how a waiver is placed and how far it reaches;
- the `Domain(…):` and `Contract:` knowledge blocks.

**`lazy-html.markup-guidelines` (reference).** The full canon for HTML and Jinja:

- layout, wrapped opening tags and blank lines;
- the structure of a complete page and of a template (`extends`, imports, `set`, macros, blocks);
- naming for classes, ids and template names, with macro names starting with a verb and loop variables named after their item;
- inline styles, character references, behaviour hooks and the accessibility floor;
- spacing and quoting inside template tags.

Each rule is marked with the check that enforces it, or flagged as judged in review.

**`lazy-html.css-guidelines` (reference).** The same treatment for CSS:

- one thing per line, including a long comma-separated value split over lines;
- the top-to-bottom structure of a stylesheet, and the outside-in declaration order in a table of five groups: position and layout, box model, typography, visual, motion;
- named values: colours, and sizes, durations and layers that more than one rule uses;
- custom-property naming by category (`--color-…`, `--space-…`, `--font-…`, `--radius-…`, `--shadow-…`, `--layer-…`, `--duration-…`);
- the rules of use for `!important`, duplicate properties, selector depth (also inside `:is()`, `:not()`, `:where()` and `:has()`) and vendor prefixes.

**`lazy-html.comment-guidelines` (reference).** The long form of the comments rule: every marker with its meaning, the waiver mechanism, the exact format of `Domain(…):` and `Contract:` blocks with examples in each comment syntax, and two rules about what a comment may contain: inline code is wrapped in a single backtick, never a run of two, and a comment never names a spec file by its path.

**`lazy-html.checking-guidelines` (reference).** How the markup checker behaves:

- the two phases, `hcf` and `djl`, and every check of `hcf`, with a note on which ones accept a waiver. Two of those checks concern comment content: `comment-markup` reports a run of exactly two backticks in a comment, and `spec-link` reports a path to a `.md` file under one of your spec directories in a comment. Neither accepts a waiver. A mention of a spec in words, without a path, is left to the review phase, and the one allowed link is the `<path>#D-NNN` token on the line of a `Decision:` marker;
- how the output reads: one line per finding, a summary line per phase, and the exit status of each phase;
- the verification order and the guideline review phase, including what the review judges;
- the djLint rule set the canon uses, waivers, the optional `[html.hcf]` table of `project.toml` (`exclude`, `allowed_languages`, `max_line_length` and `spec_link_paths`) and the optional `html.check_cmd` project-runner setting.

**`lazy-html.guidelines-index` (reference).** The entry point. It says which file to read for which job: markup and comment guidelines for pages and templates, CSS and comment guidelines for stylesheets, the checking guidelines for running checks. It also states the boundaries below.

## How they work together

The rules are the always-on layer. Because they are path-scoped, they cost nothing in sessions that never touch markup. When Claude is about to make a non-trivial change, the rules point it to the reference guidelines. When a project has its own conventions, they live in two overlay files, `docs/guidelines/html/markup_guidelines.md` and `css_guidelines.md`, which the plugin's install step creates as stubs. An overlay is read after the canon file it refines and wins on conflict. An overlay never switches a check off. An overlay section may open with `<!-- when: … -->`, which names the case it is needed in. It may also open with `<!-- overrides: … -->`, which names the canon heading it changes when its own heading differs.

Which file to reach for:

- **Writing or changing a page, template or fragment:** the markup and comment guidelines.
- **Writing or changing CSS:** the CSS and comment guidelines.
- **Running or interpreting checks:** the checking guidelines.
- **Reviewing markup:** the first three files.

### The order work is verified in

The style rule fixes when each check runs, so that scope matches the moment of the work:

1. **After every task or fix:** `bash ./cli/chk-html all <file> -q`, both phases on the files just edited. When more than three files in one directory changed, point it at the directory instead. Every finding is fixed before moving on, including ones that were there before the edit.
2. **When the implementation is complete, after each cycle of review and fixes, and before any commit:** `bash ./cli/chk-html all -q` from the project root, with no path.
3. **The guideline review:** `bash ./cli/chk-html review`, covered below.
4. **The final gate:** once, when all work is finished and nothing is left open (the implementation is complete, the review has run as many rounds as the rule of the session or the job calls for, and every fix is done), the whole-project run again. It never follows a single task, a single fix or one review round. Claude reads its full output rather than a filtered view. Green means exit 0 and a `Success` summary line from every phase, because the `hcf` phase reports its findings in the summary line, not in its exit status.

The `spec-link` check is opt-in. It runs only when `spec_link_paths` lists your spec directories (for example `docs/specs/`); with the key absent or empty it is off, and nothing is assumed by default.

A project that ships its own check aggregator can declare it through the `html.check_cmd` setting. That command then replaces `chk-html` at every step above, the review included; the order stays the same.

Some files are never checked: files git ignores, `node_modules/`, `.venv/`, `vendor/`, `.obsidian/` and `*.min.css`. The install step also seeds `exclude = ["specs/**"]`, so the spec catalog in the project root, interface mockups included, stays out of the check, while a `specs` directory deeper in the tree is still checked. A file you name explicitly in a `chk-html` command is checked even when an `exclude` entry matches it. A project installed before the catalog entry existed gets it when you run `/lazy-core.setup`, which adds the directory `spec.vault_root` names, else `specs`; if it cannot extend your list in place, it names the entry for you to add by hand.

### The guideline review

The checkers prove form. They cannot tell whether a purpose comment states a purpose, whether a name says what the element is, whether repeated markup should be one macro, whether a waiver's reason holds, or whether the change moved a marker comment. The review phase covers those.

- `chk-html review` collects the files in scope, every guideline layer that applies and the project overlays, then names the `lazy-html.code-reviewer` agent to dispatch. Without `CHK_REVIEW=headless` in the environment, the command calls no model and exits with status 2 while the review is pending.
- With `CHK_REVIEW=headless` set, the command starts the reviewer itself through the `claude` CLI and prints the findings in one pass. The run fails with status 1 when `claude` is not on `PATH`, the call fails, or no findings file is written.
- Claude dispatches that agent, which only reports findings and never edits. The findings are rendered with `chk-html review --render <findings.json>`. Each line carries a severity, printed as `fail`, `warn` or `info`. The command exits 1 when a `FAIL` is among them, and a `FAIL` blocks the commit exactly as a checker finding does.
- One review carries the whole canon, so it runs per unit of work, not per edit. It is recommended at the end of a logical piece of work and after a subagent cycle that produced substantial markup. It is mandatory at the end of a full cycle of planned work: a plan whose last step skipped the review is not finished.
- By default the review looks at the working tree against `HEAD`. For work with intermediate commits Claude passes `--base <ref>` naming the commit the work started from, so the whole unit is reviewed together. Paths given to the command replace that default scope.
- When the reviewed files, the guidelines and the base commit are unchanged since an earlier review with findings on file, the command prints those findings again instead of asking for a new review.
- A pending review is never left undecided. Either the agent is dispatched, or, when it cannot be dispatched in the current context, Claude asks you what to do with that scope. Mentioning the pending review in a summary does not count.
- The review runs as many rounds as the rule of the session or the job calls for. Claude does not stop after one round on its own judgment, and it does not declare findings pre-existing or acceptable to get out of one.

### Rules that bind Claude's behaviour

A few rules in the canon bind Claude's behaviour, and no tool run can see them:

- The whole project is left clean. A finding in any file keeps the work open, whether or not the change opened it and whether or not it is older than the change. It is fixed, or waived with a real reason where its check allows a waiver. A finding stays only when you order it directly; whoever does the work never decides to leave one.
- `chk-html` is always run with `-q`: `bash ./cli/chk-html all -q`.
- When Claude tells you how to run the checks, it names only the project's runner: no alternatives, no optional variants.
- djLint is never run by hand, because its own defaults are a different rule set and ignore waivers.
- No check is disabled or relaxed without your explicit approval for that exact change. That covers an `exclude` entry, an extra allowed language, a raised line limit, a spec directory taken out of `spec_link_paths`, a djLint config file in the project and a tool directive. Removing a spec directory from `spec_link_paths` counts as relaxing a check, because it silences `spec-link` for that directory. When the markup is right and the check is wrong, Claude proposes a narrow waiver and asks.
- A waiver comment is the only exemption mechanism. Tool directives such as `djlint:off` are not used.
- Checks that never accept a waiver include indentation, line length, blank lines, whitespace, purpose comments, marker clauses, `comment-markup` (double backticks) and `spec-link` (spec paths in comments). The markup has to change instead.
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
