---
description: The chk-html runner for HTML, Jinja templates and CSS — its phases, every check, the verification order, configuration and waivers.
---
# Checking Markup
<!-- when: looking for the command that checks HTML, Jinja templates or CSS -->

`chk-html` is the one command that checks markup. It runs the same phases and the same checks over a complete page, a Jinja template, a fragment and a stylesheet; there is no per-kind mode and no per-kind configuration.

## Toolchain
<!-- when: djLint is missing or about to be run by hand, or which phase checks what is unclear -->

| Phase | What it checks | Engine |
|---|---|---|
| `hcf` | Layout, comments, naming and the CSS rules of the canon. | Shipped with the plugin; Python standard library only. |
| `djl` | Structure of HTML and template tags, attribute rules, the accessibility floor. | djLint, at the version the plugin pins. |

Both phases run through `chk-html`, which applies the canon's rule set and one waiver mechanism to both. djLint is never run by hand: its own defaults are a different rule set, and its findings would ignore waivers.

`chk-html` finds djLint in this order: a `djlint` on `PATH` at the pinned version, then `uvx djlint==<pinned version>`. With neither, the `djl` phase stops with one line that names the pinned version and both install routes; it never passes silently.

## Commands
<!-- when: typing a chk-html command, or reading its output lines and exit code -->

Run from the project root.

- `bash ./cli/chk-html all <path> -q` — both phases over a file or a directory.
- `bash ./cli/chk-html all -q` — both phases over the directory the runner is started in; from the project root, the whole project.
- `bash ./cli/chk-html hcf <path> -q` and `bash ./cli/chk-html djl <path> -q` — one phase.

Without a path the runner checks `.`, the directory it is started in: every file under it that carries one of the plugin's extensions and is not ignored by git. With several paths, `hcf` runs once per path and the first path that fails ends the run with its exit code; `djl` runs once over all of them. `-q` is mandatory in every automated run.

A finding prints as `<path>:<line>: note: [<check>] <message>`, the path relative to the directory the runner is started in. Each phase ends with a summary line: `Success: no issues found in <N> source files`, or `Found <M> issues in <K> of <N> source files`, each noun in the singular when its number is 1 (`Found 1 issue in 1 of 1 source file`). For `hcf` the summary line is the only signal of findings: their presence or count never changes its exit status, because a non-zero status from the first phase would stop the run and hide the results of the phases after it. `hcf` exits 1 only when the single file it is named cannot be read or parsed. `djl` exits 1 when findings are left. `chk-html all` runs `hcf`, then `djl`; the first phase that exits non-zero ends the run with its status and says so on standard error: `chk all: FAILED at <phase> — not run: <phases after it>`, or `chk all: FAILED at <phase>` for the last one. A setup error of a phase exits 2, a usage error of the runner 1.

## Verification order (MANDATORY)
<!-- when: markup or CSS changed, a commit is next, or the work is done: which check to run -->

After changing markup, **always** verify in this order, with the scope the moment of the work calls for:

| Moment | Check |
|---|---|
| After every task or fix | local (step 1) |
| Implementation complete; after a cycle of review and fixes | whole project (step 2) |
| Before any commit | whole project (step 2) |
| Final gate (step 4) | whole project |

Every step goes through the runner — `chk-html` runs both phases with the canon's rule set and one waiver mechanism; running djLint directly reports a different set. `-q` is mandatory on every invocation. A project that declares `html.check_cmd` runs that command instead at every step (§ Project runner).

1. **Local check — both phases on each changed file**, after every task and every fix:
   ```bash
   bash ./cli/chk-html all <file> -q
   ```
   If more than three files in the same directory changed, target the directory instead of one-by-one — `bash ./cli/chk-html all <dir>/ -q`. A changed file leaves the loop clean as a whole: findings that were there before the edit are fixed in the same pass.
2. **Whole-project check**, from the project root, when the implementation is complete, after each cycle of review and fixes, and before any commit — not after a single task or fix:
   ```bash
   bash ./cli/chk-html all -q
   ```
3. **Guideline review**: run the reviewer phase once the checks are clean — it covers what no checker can (whether a purpose comment states a purpose, whether a name says what the element is, whether a block is the simplest that works, guideline conformance):
   ```bash
   bash ./cli/chk-html review
   ```
   Unlike steps 1-2, this one does not belong in the edit loop: it runs at the end of a logical piece of work, and is mandatory at the end of a full cycle of planned work. See `## Guideline review phase` below.
4. **Final gate** — once, when the whole work is finished: `chk-html all -q` with no path, from the project root. It starts only when nothing is left open: the implementation is complete, the review has run as many rounds as the rule of the session or the job calls for, and every fix is done. Never after a single task, a single fix, or one review round, and never as a pre-commit step. Read the full output; a filtered view (`head`, `grep`, `tail`) hides findings. Green means exit 0 and a `Success` summary line from every phase — `hcf` reports its findings in the summary line, never in the exit status; anything red keeps the work open and is reported with the failing names, never presented as passing or dismissed as pre-existing.
   ```bash
   bash ./cli/chk-html all -q
   ```

## Checks of the `hcf` phase
<!-- when: hcf reported a finding: what the check id means and whether it can be waived -->

### Layout and comment checks of `hcf`
<!-- when: an hcf finding names a check on indentation, lines, blank lines, a comment or a marker -->

| Check | Finding | Waivable |
|---|---|---|
| `indent` | A tab in leading whitespace; a line that opens a node and is not two spaces deeper than the line that opened its parent; a closing line outside the column of its opening line; a comment line outside the column a node would take in its place; a continuation line of a selector list outside the column of its first selector; a continuation line of a wrapped CSS value not two spaces deeper than its property. | no |
| `line-length` | A line longer than the limit, unless the overflow is one token without whitespace. | no |
| `blank-lines` | Two blank lines in a row; a blank line directly after an opening line or directly before a closing line of the same node; two CSS rules with no blank line between them; a blank line between two declarations of one rule. | no |
| `whitespace` | Trailing whitespace; a file that does not end with exactly one newline. | no |
| `tag-wrap` | A wrapped opening tag that would fit the line limit on one line; a wrapped opening tag whose first attribute is not on the line of the tag name; a continuation line of an opening tag not aligned under the first attribute; a closing `>` alone on its line. | no |
| `block-comment` | A block that follows a blank line and does not start with a purpose comment — a `waiver:` line is not one; a comment run whose first line is neither a marker nor part of a knowledge block and starts with a capital letter. | no |
| `comment-placement` | A comment that shares its line with markup or CSS. | no |
| `comment-markup` | A run of exactly two backticks in a comment, in any comment syntax. | no |
| `spec-link` | A path to a `.md` file under one of the directories `spec_link_paths` lists, in a comment of any syntax; the `<path>#D-NNN` token on the line of a `Decision:` marker passes. | no |
| `marker-clause` | A marker with nothing after its colon; a `limit:` clause without a comma between the ceiling and the upgrade path; a `Decision:` thesis without a dash (`—` or `-`) between the choice and the reason; a `guard:` comment whose next non-comment line is not an `{% if %}` or `{% elif %}`; a `Contract:` line that carries text after the colon, or one with no text below it; a `Domain(…):` whose group has fewer than two segments, or a segment that is not lowercase letters, digits and hyphens, or whose first text line is not a `# Title`; a `Domain(unfiled):` block; a `Contract:` or `Domain(…):` block not separated by a blank line from what stands above and below it. | no |
| `tool-directive` | The text `djlint:off` or `djlint:on`, in any letter case, anywhere in the file: in a comment of any syntax, in a `{% comment %}` block, in a template expression. | no |
| `comment-kind` | An HTML comment in a file that holds template tags. | yes |

### Markup and template checks of `hcf`
<!-- when: an hcf finding names a check on an element, an attribute, the head, a name or a template tag -->

| Check | Finding | Waivable |
|---|---|---|
| `element-close` | An element left without its closing tag; a closing tag that closes nothing. An element opened under one template condition and closed under another is reported at both places. | no |
| `attribute-quote` | An attribute value without quotes; a value in single quotes that holds no double quote. | no |
| `head-order` | In `<head>`: a `<meta charset>` that is not the first element, a viewport `<meta>` after the `<title>`, a `<title>` after a stylesheet or a script, a stylesheet after a script. | no |
| `fragment-root` | A file that is neither a complete page, nor a template that extends another, nor a file of macros, and holds more than one root element or template block; a file of macros — a file whose first top-level node after imports, sets and comments is a `{% macro %}` — that holds a top-level element, text or block besides its macros. | yes |
| `language` | A letter outside the allowed languages in a comment, a class name, an id or a custom property name. | yes |
| `name-format` | A class, id or custom property that is not kebab-case or is shorter than three characters; a custom property whose first word is not one of the categories `color`, `space`, `font`, `radius`, `shadow`, `layer`, `duration`. | yes |
| `template-name` | A name a template defines — a `{% set %}` target, a macro or one of its parameters, a block, a loop variable, an import alias, a `{% with %}` target, a `{% call(…) %}` parameter — that is not snake_case or is shorter than three characters; a loop variable named `item`. | yes |
| `template-spacing` | An `=` of a `{% set %}` or of a keyword argument inside a template tag without exactly one space on each side. | no |
| `template-quote` | A string literal inside a template tag in single quotes, unless the tag sits inside a double-quoted attribute value; a string literal in double quotes inside such a value. | no |
| `template-end-name` | An `{% endblock %}` or `{% endmacro %}` that does not name what it closes, or names something else. | no |
| `template-order` | An `{% import %}` or `{% from %}` inside a block or a macro, or after a `{% set %}`, a macro, a block or any markup; two import statements on one line; a top-level macro after a top-level block; a top-level `{% set %}` after a top-level macro or block. | no |
| `inline-style` | A `style` attribute whose value carries no template expression. | yes |
| `numeric-entity` | A numeric character reference. | yes |

### CSS checks of `hcf`
<!-- when: an hcf finding names a check that starts with css- -->

| Check | Finding | Waivable |
|---|---|---|
| `css-layout` | Two declarations on one line; two selectors on one line; a declaration without its `;`; a `{` not at the end of the selector line or not after exactly one space; a `}` not alone on its line; a space before the colon or not exactly one after it; a value wrapped over lines with two of its comma-separated parts on one line. | no |
| `css-order` | A declaration whose property group comes before the group of an earlier declaration of the same rule; an `@import` after a rule. | yes |
| `css-selector-depth` | A selector that chains more than three compound selectors, the selectors inside `:is()`, `:not()`, `:where()` and `:has()` each judged on their own. | yes |
| `css-vendor-prefix` | A vendor prefix on a property, a value, an at-rule or a pseudo-element. | yes |
| `css-colour-literal` | A hex colour, a named colour or a colour function outside the declaration of a custom property. | yes |
| `css-important` | `!important`. | yes |
| `css-duplicate-property` | A property declared twice in one rule. | yes |

### Text the `hcf` phase skips
<!-- when: script, pre or textarea content, or double backticks in visible text, while hcf runs -->

The content of `<script>`, `<pre>` and `<textarea>` is not checked by `hcf`.

The comment-markup rule reads comments only. In visible text and in attribute values a run of two backticks can be content the page shows, so `hcf` never judges it there; a triple-backtick fence in a comment passes.

### The `spec-link` check
<!-- when: spec-link reports a .md path in a markup comment, or stays silent on one -->

The spec-link rule is opt-in. `hcf`'s `spec-link` check reads the `hcf` setting `spec_link_paths`, a list of the project's spec directories such as `["docs/specs/"]`, printed by `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> config-get hcf --key spec_link_paths`; absent or empty, the check is off, and nothing is assumed by default. It reports every path to a `.md` file under one of those directories that appears in a comment of any syntax, one finding per path. A directory matches as the whole start of the path, with or without its trailing slash, and a leading `./` on either side is ignored. Visible text, attribute values and template expressions are never scanned. The `<path>#D-NNN` token on the line of a `Decision:` marker passes. A mention of a spec in words, without a path, stays the review phase's call.

## Guideline review phase
<!-- when: running chk-html review, rendering its findings, or a review is still pending -->

`chk-html all` proves form. The rules that depend on meaning — each canon file marks them "judged in review" — belong to the review phase:

- `bash ./cli/chk-html review [<path> ...]` collects the scope (the paths given, else the files changed against `HEAD` plus untracked ones; `--base <ref>` diffs against that ref instead) and every guideline layer that applies, writes a manifest, and names the `lazy-html.code-reviewer` agent to dispatch. By default it calls no model and exits 2 while the review is pending. `CHK_REVIEW=headless` makes it run the reviewer itself through the Claude CLI and render the findings in the same run.
- The agent reads the manifest, judges each file against the list below, and writes its findings as JSON. It never edits the files it reviews.
- `bash ./cli/chk-html review --render <findings.json>` prints the findings in the common format with their severity in lower case (`fail`, `warn`, `info`) and exits 1 when a `FAIL` is among them.
- The phase is not part of `all`: one dispatch carries the whole canon, so it runs once at the end of a unit of work, and is mandatory before that work is reported complete. A pending review is never passed over: the agent is dispatched, or the operator is asked what to do with the scope.

### What the review judges
<!-- when: judging markup or CSS in review, or self-checking names, structure and comments before it -->

What the review judges:

- whether a purpose comment states the purpose of its block, and whether a `guard:` marks a protective condition;
- whether a name says what the thing is: a class or id named for the look, a macro name that does not start with a verb, a loop variable not named after its item;
- whether markup that repeats should be one macro or one fragment, and whether an element carries anything;
- whether a `{% set %}` names a value used once, and whether an alias of a renamed macro or block was left behind;
- whether the blocks of a template follow the order of its parent;
- whether a stylesheet goes from the general to the specific, and whether a media rule sits below the group it adjusts;
- whether a size, a duration or a layer used by several rules deserves a custom property;
- whether an id selector is justified, and whether a rule is still used by any markup;
- whether a waiver's reason makes the markup right as written;
- whether a `Contract:` records a promise something builds on and states what the other side may rely on rather than how the markup delivers it, and whether a `Domain(…):` block describes the product without naming markup;
- whether a `Domain(…):` group is listed in the project's domain-groups dictionary, and whether a knowledge block sits above the construct it describes;
- whether two files that do the same job are written the same way;
- whether the change removed, reworded or moved a marker comment that was there before it, switched off or narrowed a check (an `exclude` entry, an extra allowed language, a raised line limit), or added a waiver where the markup could be fixed instead.

### Process obligations of the canon
<!-- when: about to report markup work complete: the steps no tool verifies -->

The process obligations of the canon — run `chk-html` after every task and before every commit, pass `-q`, leave the whole project clean, never run djLint by hand, dispatch the writer agents for knowledge blocks, finish a unit of work with the review — bind whoever does the work. No run of a tool can see them; `/lazy-html.check-style` walks them step by step, and the reviewer reports a diff that shows one broken.

## Rule set of the `djl` phase
<!-- when: djl reported a djLint rule, or a djLint rule seems to be missing or switched off -->

djLint runs with the `jinja` profile. Its findings print under their own codes (`[H025]`). The canon's rule set is djLint's default set with these changes:

| Code | Change | Why |
|---|---|---|
| `H018` | on | A void element ends with `>`. |
| `H008`, `H011` | off | Attribute quoting is `hcf`'s `attribute-quote`, which accepts single quotes around a value that holds double quotes. |
| `T002` | off | Quotes of template strings are `hcf`'s `template-quote`, which knows the attribute a tag sits in. |
| `H014` | off | Blank lines are `hcf`'s `blank-lines`. |
| `H015` | off | A heading followed by inline content on its line is valid layout. |
| `H020` | off | An empty element is a legitimate slot that a script or a partial update fills. |
| `H021` | off | Inline styles are `hcf`'s `inline-style`, which accepts a template-driven value. |
| `H023` | off | Named references are allowed; numeric ones are `hcf`'s `numeric-entity`. |
| `H030` | off | A meta description is a publishing concern, not a property of every page. |
| `J004`, `J018` | off | The `url_for` pattern belongs to one web framework, not to markup. |

## Waivers
<!-- when: deciding whether a chk-html finding can be silenced by a waiver comment -->

A finding of either phase is silenced by a `waiver: <reason>` comment on the line directly above the line the finding names, in the comment syntax the place calls for. `lazy-html.comment-guidelines.md` § Waivers holds the full rule. A check marked "no" in the table above ignores waivers.

## Configuration
<!-- when: setting exclude, allowed_languages, max_line_length or spec_link_paths in project.toml -->

The runner reads the optional `[html.hcf]` table of the `project.toml` nearest to each path it is given, at or above that path and never above the repository root, so every path is checked under its own settings. The edit hook looks it up from the edited file. The review phase reads no settings. Every key is optional, and an absent key means the default. The value in effect for a key is what `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> config-get hcf --key <key>` prints, defaults included; `<html-cli>` is the plugin's `bin/lazycortex-html` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_html_locator.py root lazycortex-html` prints.

```toml
[html.hcf]
exclude = ["vendor/**", "docs/export/**"]
allowed_languages = ["english"]
max_line_length = 117
spec_link_paths = ["docs/specs/"]
```

- `exclude` — path globs, relative to the project root, of files neither phase reads. Default: none; `/lazy-html.install` writes `["specs/**"]`, so the project's spec catalog stays out, while a `specs` directory deeper in the tree is still checked. Files git ignores, `node_modules/`, `.venv/`, `vendor/`, `.obsidian/` and `*.min.css` are always left out.
- `allowed_languages` — languages whose letters the `language` check accepts, by name (`english`, `russian`, `greek`, …). Default: `["english"]`.
- `max_line_length` — the limit of `line-length`. Default: 117.
- `spec_link_paths` — the project's spec directories, relative to the project root, whose `.md` files no comment may name (`spec-link`). Default: none, which turns the check off.

## Project runner (`html.check_cmd`)
<!-- when: the project has its own check command, or html.check_cmd is being declared -->

A repo that ships its own check aggregator declares it once, so every agent and skill invokes the project's runner instead of the plugin wrapper:

```json
{
  "html": {
    "check_cmd": "./cli/chk"
  }
}
```

- **The key is optional.** Absent → `chk-html` is used, which is the default for a repo with no aggregator of its own.
- **A declared runner is authoritative.** It replaces the wrapper at every step of the Verification order, including the `review` phase (`<check_cmd> review`). A local aggregator carries project configuration the plugin wrapper does not see; falling back to `chk-html` when `check_cmd` is set produces misleading results.
- **The subcommand vocabulary is unchanged** — a project runner is expected to accept the same verbs (`all`, `hcf`, `djl`, `review`), delegating to the plugin where it has no implementation of its own.
- This key supersedes a runner declaration written in prose in a project rule or a `docs/guidelines/html/*.md` overlay; when both exist, they must name the same command.

## Never disable or relax a check without explicit approval (MANDATORY)
<!-- when: tempted to exclude a file, raise a limit or add a waiver because a check complains -->

Switching a check off instead of fixing what it reports is a serious violation. Without the operator's explicit approval, given for that exact change in the current conversation, nothing is added or changed that suppresses or weakens the pipeline: an `exclude` entry, an extra allowed language, a raised line limit, a spec directory taken out of `spec_link_paths`, a djLint config file in the project, a tool directive in a file. A waiver comment needs the same approval when the markup could be fixed instead.

When a check complains: fix the markup. When the markup is right and the check is wrong, propose a narrow waiver and ask.
