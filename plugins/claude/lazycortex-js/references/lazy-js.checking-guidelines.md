---
description: CLI tools, verification order, and format-checker/type-checker/linter configurations for plain JavaScript projects that adopt these conventions.
size-waiver: "read whole by the `lazy-js.test-writer`, `lazy-js.bug-hunter` and `lazy-js.code-reviewer` agents before they run a check — the verification order, the phases and the runner settings are needed together"
---
# Code Checking and QA Tools
<!-- when: unsure whether this file covers a question about running checks, tests or profiling -->

CLI commands, tool configurations, and verification order
for plain JavaScript projects that adopt these conventions.

## Toolchain
<!-- when: choosing the command that checks, tests or profiles, or tempted to call tsc, eslint or node directly -->

| Tool   | Purpose                                  | Run by                    |
|--------|------------------------------------------|---------------------------|
| jscf    | Format, comment, marker and documentation-block checks of the canon | `chk-js` (the `jscf` phase) |
| `node --check` | Fast syntax check                | `chk-js` (the `cmp` phase) |
| tsc    | Static type checking of plain JavaScript through its documentation blocks | `chk-js` (the `tsc` phase) |
| eslint | Linter + formatting enforcement (`@stylistic/eslint-plugin`) | `chk-js` (the `eslint` phase) |
| `node --test` | Test runner (`node:test`)         | `tst-js`                  |
| `node --cpu-prof` | Profiler                      | `prf-js`                  |

These are the tools the wrappers drive, not commands to type: every one of them runs inside `chk-js` / `tst-js` / `prf-js`, in pipeline order and with shared config. Run the wrappers from the project root; configuration lives in `package.json` under the `"lazy-js"` key (`jscf`, `pch`), in `tsconfig.json`, and in `eslint.config.mjs`, all at the project root.

## Verification order after changes (MANDATORY)
<!-- when: a file, a fix or a task is done and needs its checks and tests; also right before a commit -->

After making code changes, **always** verify in this order, with the scope the moment of the work calls for:

| Moment | Check | Tests |
|---|---|---|
| After every task or fix | local (step 1) | local (step 3) |
| Implementation complete; after a cycle of review and fixes | whole project (step 2) | local (step 3) |
| Before any commit | whole project (step 2) | local (step 3) |
| Final gate (step 5) | whole project | whole suite |

Every step goes through the wrappers — `chk-js` orchestrates the canonical pipeline (`jscf` + `cmp` + `tsc` + `eslint`) in order with shared config, and `tst-js` applies the project's environment, the quiet reporter and the CPU yield; calling the underlying tools directly skips earlier phases and produces misleading findings. `-q` is accepted on every invocation and changes nothing: both runners are quiet by themselves, and the flag only keeps one command line across the language plugins.

1. **Local check — lint + type-check each changed file**, after every task and every fix:
   ```bash
   bash ./cli/chk-js all <file>.js -q
   ```
   If more than three files in the same module changed, target the module directory instead of one-by-one — `bash ./cli/chk-js all <module-dir>/ -q`. The `tsc` phase of a local check still covers the whole project (see `## tsc`).
2. **Whole-project check — full-project lint + type-check**, when the implementation is complete, after each cycle of review and fixes, and before any commit — not after a single task or fix:
   ```bash
   bash ./cli/chk-js all -q
   ```
3. **Local tests**: run the affected modules only **after** the check that precedes them passes, by bare module name — never a path, never a `.js` file:
   ```bash
   bash ./cli/tst-js <module> -q
   ```
   This is the only test run after a task, after a fix, when the implementation is complete, after a cycle of review and fixes, and before a commit. `tst-js` without a module runs the whole suite, and that form belongs to step 5 alone.

Do not run tests before lint and type-check are clean — typing errors mask test failures and create wasted iteration.

### Review step, final gate and incomplete runs
<!-- when: all planned work is done and needs its last review and full run, or chk-js all stopped early -->

4. **Guideline review**: run the reviewer phase once the tests pass — it covers what no checker can (comment density, block structure, naming semantics, guideline conformance):
   ```bash
   bash ./cli/chk-js review
   ```
   Unlike steps 1-3, this one does not belong in the edit loop: it runs at the end of a logical piece of work, and is mandatory at the end of a full cycle of planned work. See `## Guideline review phase` below.

5. **Final gate** — once, when the whole work is finished: `chk-js all -q` with no path and `tst-js -q` with no module argument, the whole project and the whole suite. It starts only when nothing is left open: the implementation is complete, the review has run as many rounds as the rule of the session or the job calls for, and every fix is done. Never after a single task, a single fix, or one review round, and never as a pre-commit step. A whole-suite run started while a finding or a defect is still open is wasted: the fix that follows invalidates it. Read the full output of both; a filtered view (`head`, `grep`, `tail`) hides failures in code the change reaches indirectly. Green means both exit 0 and `jscf` ends with a `Success` summary line and printed no `note:` line — `jscf` reports its findings in its output, never in the exit status; anything red keeps the work open and is reported with the failing names, never presented as passing or dismissed as pre-existing.
   ```bash
   bash ./cli/chk-js all -q
   bash ./cli/tst-js -q
   ```

`chk-js all` stops at the first phase that exits non-zero; the phases after it did not run, and their silence is not a pass. The run says so itself: its last line on stderr starts with `chk all:` and names the failed phase and every phase that did not run after it. `tsc` and `eslint` run from the project's `node_modules`; when it cannot be used, that line reads `chk all: NOT CHECKED — the tsc and eslint phases did not run`, the reason stands above it, a second line names the command that repairs the project, and the exit code is `1`. The `jscf` and `cmp` output above such a line is never the whole verdict.

## Never disable or relax checker rules without explicit approval (MANDATORY)
<!-- when: about to turn off a check, add an exclude or ignore, relax a config, or suppress a finding -->

Silently switching off a check instead of fixing the violations it reports is a serious violation. Never add, extend, or modify anything that suppresses or weakens the checker pipeline without the user's explicit approval, given for that exact change, in the current conversation:

- `package.json["lazy-js"]["jscf"]` overrides, a `check_*` key set to `false`, its `exclude` / `overrides` lists;
- a rule switched off or softened in `eslint.config.mjs`, an `ignores` entry, a per-path override block;
- `exclude` in `tsconfig.json`, a narrowed `include`, `strict` or `checkJs` turned off or any strictness option relaxed;
- an edit to the install-managed bases `cli/eslint/lazy-js-base.mjs` and `cli/tsconfig/lazy-js-base.json`;
- disabling a hook, a checker phase, or a whole subcommand.

This extends the per-line suppression rule (`// eslint-disable-next-line`, `// @ts-expect-error`, `// @ts-ignore`, `// noinspection`, `// waiver:` all require approval; `/* eslint-disable */` and `// @ts-nocheck` are never approved for a hand-written source) to whole-file and whole-directory scopes, where the damage is worse — every future violation in that scope is silently skipped.

When a checker complains: fix the root cause. If the code is right and the checker is wrong, propose a narrowly-scoped waiver and ask. Existing suppressions are not precedent and must not be replicated.

## Guideline review phase
<!-- when: deciding whether the guideline review has to run now, or may wait -->

`chk-js review` is the LLM-side counterpart to the deterministic checkers. `jscf`, `tsc` and `eslint` validate what a syntax tree and a type graph can prove; the review phase validates what they cannot — whether a purpose comment actually states a purpose, logical-block separation, naming semantics by prefix, guideline conformance of new or changed code.

**The phase is not part of `chk-js all`.** One dispatch carries the whole guideline canon — canon, project overlay, every applicable rule file — regardless of how many files it judges, so the cost is fixed per run rather than per reviewed file. Running it inside the edit loop pays that cost on every batch; batching the scope pays it once. The cadence that follows from this:

- **Recommended**: at the end of a logical piece of work, and after a subagent cycle that produced a substantial amount of JavaScript.
- **Mandatory**: at the end of a full cycle of planned work — the last step of a plan, before the plan is reported complete.
- A green `chk-js all` is not evidence that the review ran. Nothing in the deterministic pipeline covers these rules.

### Rules split between `jscf` and the review
<!-- when: jscf is green on comments, markers, caches, language or spec links and you ask what is still unproven -->

The purpose-comment rule is split across the two halves. **Presence** is structural and belongs to `jscf`: its `check_block_comments` check (on by default, `"check_block_comments": false` under `package.json["lazy-js"]["jscf"]` to disable) flags any block inside a function body whose first line after the blank separator is not a `//` comment; `// waiver:`, `// eslint-…`, `// @ts-…` and `// noinspection` are directives, not purpose comments. **Meaningfulness** stays with the review phase: a presence gate cannot tell `// advance past the header` from `// return the result` above `return result;`.

The marker rules are split the same way. `jscf` flags a `// guard:`, `// opt:`, `// limit:`, `// Decision:` or `// waiver:` with nothing after the colon, and two cache shapes left without an `// opt: <assumption>` above them: a class field or module-level binding one of whose name words is `cache`, `caches`, `cached`, `memo` or `memoized`, and a statement that calls a function or method named `memoize` or `memo`. The words of a name are what is left after splitting it at underscores and at camelCase / PascalCase humps, compared without regard to letter case: `resultCache`, `RESULT_CACHE`, `#memoizedTails` and `memoTable` need the marker; `memory`, `memoryUsage`, `memorial` and `cacheable` do not. Every other cache, and whether the clause names the real assumption, stay with the review phase.

The source-language rule is split too. `jscf`'s `check_language` check (on by default) reads the `jscf` setting `allowed_languages` — a list of language names, default `[ "english" ]`, printed by `"${LAZYCORTEX_PYTHON:-python3}" <js-cli> config-get jscf --key allowed_languages` (`<js-cli>` is the plugin's `bin/lazycortex-js` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_js_locator.py root lazycortex-js` prints) — and reports any letter belonging to no listed language in a comment, a documentation block, a declared identifier, and the text of a thrown error or of a logger call. A list that names no known language admits nothing; it never switches the check off. Admission is by unicode script, **no other string literal is scanned** — a quoted foreign-language literal the code handles is data — and a `// waiver: <reason>` exempts a finding. What the checker cannot see is prose that is grammatically English but reads as a transliteration, which stays the review phase's call.

The spec-link rule is opt-in. `jscf`'s `spec-link` check reads the `jscf` setting `spec_link_paths`, a list of the project's spec directories such as `[ "docs/specs/" ]`, printed by `"${LAZYCORTEX_PYTHON:-python3}" <js-cli> config-get jscf --key spec_link_paths`; absent, empty or not a list, the check is off, and nothing is assumed by default. It reports every path to a `.md` file under one of those directories that appears in a line comment, a block comment or a documentation block, one finding per path. A directory matches as the whole start of the path, with or without its trailing slash, and string and template literals are never scanned. The `<path>#D-NNN` token of a `// Decision:` marker passes. Code whose subject is spec paths gets `"spec_link_paths": []` in `overrides` for its own paths. A mention of a spec in words, without a path, stays the review phase's call.

### Running `chk-js review`
<!-- when: starting chk-js review, handling its exit 2, picking its scope or rendering its findings -->

- `chk-js review` builds a manifest (changed files + every applicable guideline layer) under `.runtime/lazy-js/review/` and prints the dispatch directive for the `lazycortex-js:lazy-js.code-reviewer` agent. It does not call the agent itself; it exits `2` while the review is pending, which fails any CI job that runs it.
- **A pending review is a decision, not a status line.** Exit `2` means the scope has been manifested and nobody has reviewed it yet. Resolve it by dispatching the named agent and rendering its findings, or — when dispatching is not possible in the current context — by asking the operator what to do with this scope. Neither an agent-dispatch prohibition nor a green checker run is grounds for passing over it silently; report the blocker and ask.
- Default scope with no arguments: the current diff against `HEAD` plus untracked `*.js` / `*.mjs` / `*.cjs`. With arguments: the given paths. `--base <ref>` diffs against that ref instead of `HEAD`, so a unit of work that landed intermediate commits is reviewed whole rather than from its last commit; an unresolvable ref fails the run instead of silently reporting an empty scope.
- The agent writes its findings back as JSON; `chk-js review --render <findings.json>` prints them and exits `1` when at least one finding is a `FAIL`, else `0`. A `FAIL` finding blocks the commit exactly as a checker failure does; a `WARN` does not.
- A scope whose files and guideline layers are byte-for-byte those of an earlier review is not manifested again: its stored findings are rendered. A scope with no JavaScript file is reported as skipped, exit `0`.
- `CHK_REVIEW=headless` makes `chk-js review` invoke the agent itself (`claude -p`) and render in one pass — for CI, opt-in, never the default.

## jscf
<!-- when: asking which files jscf looks at and which check_* switch owns a rule -->

- The plugin's own checker of the canon, a dependency-free Node script. Phase `jscf` of `chk-js`, first in the `all` sequence; run alone as `chk-js jscf <path> -q`. It needs only `node` and reads `.js`, `.mjs` and `.cjs` files; `node_modules` is always excluded and is the only directory the checker skips by name: a directory of vendored third-party code is listed under `exclude`, since a `vendor` directory can equally be a project's own module.
- Inside a git checkout a directory target covers the files git knows below it — the tracked ones and the untracked ones no ignore rule covers — so a gitignored file is never checked unless it is named itself. Outside a checkout, or without git, the whole tree is walked. The `exclude` setting applies on top in both cases.
- It owns what the linter is not configured for, in four families, each with its switch:
  - `check_imports` — the import blocks and their order, the blank lines around them (one after a copyright header, two after the last import), every import above the first code statement, no separator and no comment inside the block, the one-line and multi-line forms with one name per line, one declaration per module, the `node:` prefix, file extensions, imports through `index.js`, the bans on side-effect, renamed and dynamic imports, a namespace import of a project module, an alias `allowed_import_aliases` does not list, and the type-only block (one block, in block order, holding exactly the names only types use); `check_index_imports` narrows to the one rule that a file of another directory is imported through that directory's `index.js`;
  - `check_docstrings` — documentation blocks: their presence on classes, functions, members, enums and index files and the comment on every field, constant and enum member; shape, section and tag order, empty lines, the Summary, the per-kind sections and tags, tag forms, `@param` against the signature, `@returns` / `@yields` against the body, the modifier tags, accessor, field, module-block and type-definition rules; `check_docstring_content` switches off exactly four content checks and nothing else — field lists (D2, `doc-field-list`), banned phrases (D5, `doc-banned-phrase`), markers (D7, `doc-marker`) and private names (D9, `doc-hidden-name`) in a block;
  - `check_magic_literal` — magic literals;
  - `check_code_format` — everything else: the line length (with `check_line_length`), indentation, blank-line counts and separator lines, the wrapped-signature shape, the comment rules (purpose comments under `check_block_comments`, comment form and capitalization, marker clauses, knowledge blocks), silent `catch`, suppression directives, the type bans (`any`, bare `Function` / `object`, casts), the source language (`check_language`), the form of error and log messages, brace placement, file and directory names, the naming rules, the module-structure, enum, field, member-order and options-object rules, and the test-file rules. Each canon file lists the findings of its own rules in its checker mapping (`lazy-js.coding-guidelines.md` *Enforcement Map*, *Checker Mapping* in the comment, documenting and testing canons).

### Reading `jscf` output
<!-- when: reading jscf finding lines, its summary or exit code, or asking which long lines it measures -->

- The line length is measured on every code line, every line that holds only a `//` comment and every line of a documentation block. Two kinds of line are not measured, because neither can be wrapped without changing what it says: a line that holds a URL (`http://`, `https://`, `file://`) and the content lines of a multi-line template literal. An over-long one is the review phase's.
- A finding is one line, `<relpath>:<line>: note: [<check>] <message>`: the name of the check that reported it stands in square brackets between `note:` and the message. *Checks of the `jscf` phase* below lists every check. A run ends with a summary line that counts the findings and the files, each noun in the number its count asks for: `Success: no issues found in 1 source file`, `Success: no issues found in N source files`, `Found 1 issue in 1 of 1 source file`, `Found X issues in Y of N source files`. A single file named on the command line that the excludes cover ends with `Skipped: 1 excluded source file` instead. **Findings do not change the exit code**: the phase exits `1` only when a single file it was pointed at does not parse, and `2` for a command line it cannot read; a file that does not parse inside a directory is reported on stderr, left out of the count, and the walk goes on. A `jscf` run is clean when it prints no `note:` line — read the output, not the status.

### Configuring `jscf`
<!-- when: looking up or changing a key under lazy-js.jscf in package.json: exclude, overrides, allowed names -->

- Configuration lives in `package.json` under `"lazy-js"` → `"jscf"`, read from the nearest `package.json` at or above the checked path, never above the checkout root. The keys: `max_line_length` (117), the `check_*` switches above (all on), `allowed_languages`, `spec_link_paths` (the spec directories of the `spec-link` check; empty by default), `exclude` (substrings of a path; an entry that starts with `/` is compared with the path from the directory of the `package.json`, so `/specs/` is the `specs` directory in the project root only), `overrides` (per-path settings keyed by a glob or a path prefix; the last match wins), `banned_docstring_phrases`, `allowed_magic_numbers`, `allowed_magic_strings`, `allowed_import_aliases` (the `#` alias prefixes the overlay declares), `private_name_allowlist`, `extra_docstring_sections`; `"${LAZYCORTEX_PYTHON:-python3}" <js-cli> config-get jscf --key <key>` prints the value the checker runs on for any of them. Every one of them except the three `allowed_magic_*` / `allowed_import_aliases` extensions weakens the check and falls under `## Never disable or relax checker rules`.
- What install seeds: `exclude` lists `~archive`, `~sandbox`, `/specs/`, `tests`, `vendor/`, `.venv`, `.claude` and `.obsidian/` — the vendor entry carries its slash because an entry is a substring of a path: `vendor/` matches a `vendor` directory at any depth and no file name, where a bare `vendor` would also drop `src/vendor-api.js`; `/specs/` is the project's spec catalog in the root, and a `specs` directory deeper in the tree is still checked; `.obsidian/` keeps the builds of an Obsidian vault's plugin directory, which the project does not write, out of a run, and a path inside it that is named itself is still checked — and `overrides` switches `check_magic_literal` and `check_index_imports` off for `*.test.js` / `*.test.mjs` / `*.test.cjs` — a test keeps the literals it compares results with, and imports the one source file it exercises directly. An `exclude` entry that names a segment of the path given on the command line is dropped for that run, so `chk-js jscf tests/<module>/` checks the tests a whole-project run passes by.

### Edit hook and waivers of `jscf`
<!-- when: jscf findings appear after an edit, or a waiver comment does not silence a finding -->

- The plugin's `lazy-js.check-style` hook runs `jscf` on a JavaScript file after each edit of it and hands the finding lines to the session as `jscf` prints them; it honours `exclude`, never blocks the edit, and replaces no step of the verification order.
- **Waivers.** A waivable finding says so in its message and is silenced by a `// waiver: <reason>` comment: on the line above (or in the comment run above), inline, on the line below, above the statement, or at class level (see Waiver Comments in `lazy-js.coding-guidelines.md`). A bare `// waiver:` silences nothing and is itself a finding. Not waivable: line length, indentation, marker clauses and the shape and placement of knowledge blocks, purpose comments, the form of a comment on a declaration, LaTeX markup, the import layout, every documentation-block rule, the blank-line rules, the separator rules apart from a separator inside a class or a function, the shape of a wrapped signature, of a wrapped call and of a wrapped concatenation, the order of module sections and of class members, the pairing and value kind of an enum, and the test-file rules apart from the placement of a test file, which a waiver on the first line of the file lifts. The `Waivable` column of *Checks of the `jscf` phase* names the findings a waiver lifts, check by check.

### Checks of the `jscf` phase
<!-- when: a finding shows a check name in square brackets and you need its meaning or whether it is waivable -->

Every finding line names one of these checks. The canon files map their rules to the checks in their checker mapping (`lazy-js.coding-guidelines.md` *Enforcement Map*, *Checker Mapping* in the comment, documenting and testing canons), with the ids of the findings each check reports.

#### Layout checks of `jscf`
<!-- when: a jscf finding names a layout check: line length, indentation, braces, separators, blank lines or a wrapped signature -->

| Check | Finding | Waivable |
|---|---|---|
| `line-length` | A code line, a comment line or a line of a documentation block longer than `max_line_length`. | no |
| `indent` | A tab or a single space as indentation; a statement that opens its line at another depth than two spaces deeper than its enclosing block. | no |
| `pattern-spacing` | A one-line object destructuring pattern without one space after `{` and before `}`; an empty pattern that is not `{}`. | no |
| `brace-style` | An opening brace that starts a line; code after an opening brace on its line; a closing brace that shares its line with the code before it; `else`, `catch` or `finally` on the line of the closing brace before it; the opening brace of a class that does not stand on a line of its own directly under the class header. | no |
| `long-string` | A multi-line template literal with nothing to interpolate; a string concatenation over several lines outside parentheses. | `TEMPLATE_MULTILINE_PLAIN` only |
| `separator-line` | A separator line inside a class or a function, inside the import block, of the wrong width, or below a top-level class in front of a statement that is no class; a top-level class without a separator line glued above its documentation block. | `SEPARATOR_INSIDE` only |
| `blank-line-gap` | The wrong number of blank lines before the separator of a top-level class, after a top-level class, around a top-level function, around a class declared inside a function, before a method, before a field, or between two blocks of a body. | no |
| `import-gap` | The wrong number of blank lines between the copyright comment and the imports, before an import block, or between the imports and the code. | no |
| `signature-shape` | A wrapped signature, options object or call whose first entry left the opening line, that holds two parameters or options on one line, that ends with a trailing comma, or whose closing stands below its last entry. | no |

#### Comment checks of `jscf`
<!-- when: a jscf finding names a check on a comment, a marker, a waiver, a suppression or an error message -->

| Check | Finding | Waivable |
|---|---|---|
| `silent-catch` | A `catch` with an empty body. | yes |
| `suppression` | A comment that silences a linter or the type checker; a directive that names no rule; a directive that is never used (`@ts-ignore`, `@ts-nocheck`, a block `eslint-disable` without a rule); a `// noinspection` that does not stand alone or has no explanation on the line below. | `SUPPRESSION` only |
| `marker-clause` | A marker whose colon ends the comment; a `Decision:` that links a record without its path; a `Contract:` marker with text after its colon, with no guarantee under it, or outside a body; a `Domain(…):` block that is unfiled, has no `// # Title` first line, refers to code, has a group that is not lowercase with at least two dot-separated segments, or stands at module level; a knowledge block glued to the line above or touching the code below. | no |
| `cache-marker` | A cache with no `// opt:` clause naming what it assumes. | no |
| `block-comment` | A block of a function body without a purpose comment on its first line. | no |
| `clause-comment` | A `catch` without a binding and without a comment on the line above it. | no |
| `super-call-block` | A `super(…)` beside other code that is not a block of its own, with a purpose comment above it and a blank line below it. | no |
| `language` | A comment or a documentation block not written in a configured language; an identifier or an error or log message not written in English. | yes |
| `message-form` | An error or log message that starts with a capital letter or ends with a period. | yes |
| `comment-form` | A plain `/* … */` block comment. | yes |
| `comment-capitalization` | A comment on a declaration that does not start with a capital letter or does not end with a period; a comment inside a body that starts with a capital letter; a title or first sentence of a knowledge block that starts with a lowercase letter. | `COMMENT_BODY_CAPITAL` only |
| `comment-markup` | LaTeX markup or double backticks in a comment. | no |
| `spec-link` | A path to a `.md` file under a directory of `spec_link_paths` in a comment or a documentation block, other than the `<path>#D-NNN` token of a `// Decision:` marker. | no |
| `grounding-phrase` | A comment that grounds itself in other code with one of the fixed phrases. | yes |

#### Documentation-block checks of `jscf`
<!-- when: a jscf finding names a check that starts with doc- -->

| Check | Finding | Waivable |
|---|---|---|
| `doc-delimiters` | A documentation block on a single line; text on the line of its opening `/**` or its closing `*/`; a line that does not start with ` * `. | no |
| `doc-summary` | A block with no Summary line; a Summary that is not one line followed by an empty line, does not start with a capital letter, does not end with a period, or opens by naming its own kind. | no |
| `doc-sentence-period` | A paragraph, a bullet item or a tag description that does not end with a period. | no |
| `doc-field-list` | A field list in the documentation block of a class. | no |
| `doc-returns` | A missing `@returns` or `@yields` where the function returns or yields; one where it does not. | no |
| `doc-banned-phrase` | A phrase of `banned_docstring_phrases` in a block. | no |
| `doc-marker` | A comment marker inside a block. | no |
| `doc-hidden-name` | A private or protected name in the documentation block of a public declaration. | no |
| `doc-section-order` | A section or a tag that stands below one it belongs above. | no |
| `doc-tag-set` | A tag no documentation block uses. | no |
| `doc-kind-content` | A section or a tag the kind of the declaration does not take; a title line that names no section a block has; a prose title that stands where a tag belongs; a field block with anything but `@protected`, `@override`, `@deprecated` and `@type`. | no |
| `doc-section-format` | A bulleted section with a line that belongs to no item; a definition section with a bullet in front of a label; section text not indented two spaces under its title. | no |
| `doc-blank-lines` | An empty line after `/**`, before `*/` or between the tags; a section, or the tags, not set apart by one empty line. | no |
| `doc-tag-form` | A tag without its braced type, not in the form `@tag {T} name - Description.`, with a stray hyphen or a prefix in front of it; an options head line with a hyphen or a description; a `@deprecated` that does not say what to use instead; a description on a tag that takes none; a `@throws` that does not read `@throws {ErrorClass} If <condition>.`; a continuation line not indented two spaces relative to its tag. | no |
| `doc-param` | A parameter with no `@param`; a `@param` that names no parameter, repeats one, or breaks the signature order; a parameter with a default whose tag does not name it `[name]`. | no |
| `doc-accessor` | A getter without `@type`; a setter without exactly one `@param`; a getter, setter or constructor that carries a tag its kind never takes. | no |
| `doc-modifier-tag` | A protected member without `@protected`; `@protected` on a name without the `_` prefix; a method of an abstract class that only throws and lacks `@abstract`; `@abstract` on a method whose body is not a single throw, or on a private member; a class with an abstract method that lacks `@abstract`. | no |
| `doc-typedef` | A block that defines a second type; a type definition not named in PascalCase, or a tag that names no type; `@property` outside `@typedef {object}`; `@param` or `@returns` outside `@callback`; the type definition paired with an enum whose Summary is not “One member of `X`.”. | no |
| `doc-narration` | An implementation-detail phrase in a documentation block. | no |
| `doc-type-restated` | A tag description that restates the type. | no |
| `doc-presence` | A class, function, method, accessor or enum with no documentation block; a field or a module-level constant with neither a comment nor a block above it; an enum member with no comment on the line above it; an index file that does not open with a module block. | no |
| `doc-placement` | A documentation block glued to nothing; a block on a function defined inside another function; a module block or a type-definition block not set apart by empty lines. | no |

#### Name, literal and type checks of `jscf`
<!-- when: a jscf finding names a check on a literal, a name, a file name or a type -->

| Check | Finding | Waivable |
|---|---|---|
| `magic-literal` | A number or string with a meaning written inline; a probed name found nowhere in the project; a callee-side `jscf-external-callers-may-inline-literals` waiver that is misplaced or has no reason. | `MAGIC_LITERAL` only |
| `constant-case` | A constant not named in UPPER_SNAKE_CASE. | yes |
| `class-name-case` | A class name not in PascalCase; a name that keeps an acronym in capitals. | yes |
| `role-prefix-suffix` | An abstract class without the `Base` prefix; an error class without the `Error` suffix. | yes |
| `type-param-name` | A bounded type parameter not named after its bound. | yes |
| `catch-binding-name` | A caught error bound to another name than `error`. | yes |
| `this-alias` | A local alias of `this`. | yes |
| `file-name` | A file name or a package directory name not in lowercase kebab-case; a file of a single class not named after it. | yes |
| `type-ban` | `any`, `*`, `?`, a bare `Function` or a bare `object` in a type. | yes |
| `type-cast` | A cast written as `/** @type {T} */ (…)`. | yes |

#### Import and module checks of `jscf`
<!-- when: a jscf finding names a check on an import, an index file or the module level -->

| Check | Finding | Waivable |
|---|---|---|
| `type-only-import` | A second type-only import block; a type-only import out of block order; a name imported by a declaration and used only in documentation blocks; a name of the `@import` block used as a value. | `IMPORT_TYPE_ONLY_NAME`, `IMPORT_TYPE_AS_VALUE` only |
| `import-order` | An import block after a block it belongs below; an import below the first code statement. | `IMPORT_BELOW_CODE` only |
| `import-layout` | A project or local import of several names on one line; a built-in or package import wrapped over several lines; a multi-line import with two names on one line or a name on the line of a brace. | no |
| `import-comment` | A comment inside the import block. | no |
| `import-duplicate` | A second import of a module the file already imports from. | no |
| `import-specifier` | A built-in module without the `node:` prefix; an import specifier with no file extension. | no |
| `import-index` | An import from another directory that does not go through its index file; an import through the index file of the module's own directory. | yes |
| `import-form` | A side-effect, renamed, dynamic or in-function import; a namespace import of a project module; an import alias `allowed_import_aliases` does not list. | all but `IMPORT_ALIAS` |
| `index-reexport` | A wildcard re-export outside an index file; an index file that holds more than re-exports; an export named after its own file. | `INDEX_NOT_REEXPORT`, `EXPORT_NAMED_AS_FILE` only |
| `module-structure` | A module-level `let`; a module-level constant that holds an unfrozen object or array; a module-level name with a leading underscore; a constant, type definition or enum below the first class or function; a separate `export { … }` list; a module-level function stored in a constant. | all but `MODULE_ORDER` |

#### Class and function checks of `jscf`
<!-- when: a jscf finding names a check on an enum, class members, a constructor, an options object or a function name -->

| Check | Finding | Waivable |
|---|---|---|
| `enum-shape` | An enum without an approved suffix, with a member not in UPPER_SNAKE_CASE, without a `@typedef` of its name in its file, or mixing string and number values; a member of a `Flags` enum that is not a power of two of its own; an exported enum declared outside the `types` file of its directory. | all but `ENUM_NO_TYPEDEF`, `ENUM_MIXED_VALUES` |
| `member-order` | A field below a method; a static constant below an instance field; a constructor below a method. | no |
| `field-declared` | A field created by an assignment instead of declared in the class body. | yes |
| `options-object` | An options object that is not the last parameter, or that lacks `= {}` while every option has a default; an option without a default; an options parameter picked apart in the body. | yes |
| `positional-flag` | A positional parameter whose default is a boolean. | yes |
| `constructor-default-param` | A constructor parameter with a default that is not an option. | yes |
| `name-length` | A name longer than the cap. | yes |
| `function-prefix-suffix` | A generator without the `list` prefix; an asynchronous function without the `Async` suffix. | yes |

#### Test checks of `jscf`
<!-- when: a jscf finding names a check on a test file, a test title, a hook, a mock or an assertion -->

| Check | Finding | Waivable |
|---|---|---|
| `test-location` | A test file outside a `tests/<module>/` directory, or directly in the test root. | yes, on the first line of the file |
| `test-nested-describe` | A `describe` inside another `describe`. | no |
| `test-alias-it` | `it` taken from `node:test`. | no |
| `test-title` | A test title longer than the cap, with `: ` more than once, repeating another title of its `describe`, or repeating the `describe` title. | no |
| `test-hook` | A per-test hook taken from `node:test`. | no |
| `test-mock-global` | The `mock` object of `node:test` used in a test body. | no |
| `test-comment` | A `describe` without `// Test unit for <name>.`, or a `test` without `// Test that <behaviour>.`, directly above it. | no |
| `assert-message` | An assertion without a message as its last argument. | no |
| `throws-validator` | An error assertion whose second argument is not a validator object with `name` and `message`. | no |

## cmp
<!-- when: only confirming that a file parses, without type checks or tests -->

- Fast syntax check: `node --check` on the `.js`, `.mjs` and `.cjs` files under the given paths. Inside a git checkout a directory path covers the files git knows below it — the tracked ones and the untracked ones no ignore rule covers; outside a checkout, or without git, the whole tree is walked. Either way the `node_modules`, `.venv`, `~archive`, `~sandbox` and `.obsidian` directories are skipped.
- A file named on the command line is checked as given, gitignored or not, and so is a path inside `.obsidian` or the `.obsidian` directory itself when it is the named path; `node_modules` stays skipped even when named.
- Phase `cmp` of `chk-js`, second in the `all` sequence; run alone as `chk-js cmp <path> -q` to confirm "this parses" without the test suite or the heavy type-check phase. It needs only `node`.
- Does NOT perform type checking, style linting, or import resolution.

## tsc
<!-- when: a tsc error, a tsconfig.json edit, a vendored file in the type check, or a @ts-expect-error -->

- Strict static type checking of plain JavaScript: the TypeScript 7 compiler checks the types written in documentation blocks. Nothing is compiled; the phase runs `tsc --noEmit -p <project>/tsconfig.json`.
- Phase `tsc` of `chk-js`, third in the `all` sequence; run alone as `chk-js tsc -q`.
- **The phase always checks the whole project.** `tsc` takes either a project or a list of files, never both, so path arguments are not passed on: the `include` list of `tsconfig.json` decides what is checked, also in a local check of one file.
- The configuration is split in two files:
  - `cli/tsconfig/lazy-js-base.json` — install-managed, the shipped compiler options: `allowJs`, `checkJs`, `strict`, `noEmit`, `noImplicitOverride`, `noImplicitReturns`, `noFallthroughCasesInSwitch`, `exactOptionalPropertyTypes`, the `esnext` and `dom` libraries, Node module resolution, the Node types; the full table, with the options left off and why, is *Checker mapping* in `lazy-js.coding-guidelines.md`. It is rewritten by `/lazy-js.install` and never edited in the project.
  - `tsconfig.json` at the project root — the project's own, created by install when absent and never rewritten. It extends the base and names the files:
  ```json
  {
    "extends": "./cli/tsconfig/lazy-js-base.json",
    "include": [ "**/*.js", "**/*.mjs", "**/*.cjs" ],
    "exclude": [ "node_modules", "**/vendor", ".venv", "~archive", "~sandbox", ".claude", "**/.obsidian", "cli", "specs" ]
  }
  ```
  A missing `tsconfig.json` or `eslint.config.mjs` fails its phase in one line naming `/lazy-js.install`. Tests are part of `include`: a test file is type-checked like production code. `exclude` keeps `tsc` out of a vendored file only while no source imports it: an imported third-party `.js` file is type-checked unless a declaration file (`.d.ts`) sits beside it. Vendored third-party code therefore ships with its declaration file beside it, and `tsc` then reads the declarations and skips the vendored source — provided the vendor directory is excluded as well. The seeded `"**/vendor"` entry matches a vendor directory at any depth; a bare `"vendor"` would match one at the project root only. The seeded `"**/.obsidian"` entry keeps the plugin builds of an Obsidian vault out of the type check, at any depth.
- Access to a `_protected` member from outside its class hierarchy is reported by `tsc` itself, through the `@protected` tag of the member's documentation block; a `#private` member is enforced by the language. No extra plugin is involved.
- Suppress a finding only per line, with `// @ts-expect-error` directly above the line and a `// waiver: <reason>` above that; `// @ts-ignore` is not used, because it stays silent after the error is gone.

## eslint
<!-- when: an eslint finding, an eslint.config.mjs edit, missing globals, or an eslint-disable directive -->

- Linter and formatting gate: ESLint 10 with a flat config and `@stylistic/eslint-plugin`. It enforces the formatting rules of the coding canon and the language rules a linter can prove; the shipped rules, their options and the constructs banned by selector are listed once, in *Checker mapping* of `lazy-js.coding-guidelines.md`, which mirrors the base rule for rule. The line length, the exact blank-line counts (those after the imports among them), separator lines, the signature wrapping shape and the comment rules are absent from it on purpose: they are `jscf`'s. Indentation and an overlong run of blank lines are checked by both phases, so one place can be reported twice.
- Phase `eslint` of `chk-js`, last in the `all` sequence. Run alone as `chk-js eslint <path> -q`; the paths are passed on. Inside a git checkout a directory target covers the `.js` / `.mjs` / `.cjs` files git knows below it, as in the `jscf` phase — a gitignored file is linted only when it is named itself — and ESLint's own `ignores` apply on top.
- The configuration is split in two files:
  - `cli/eslint/lazy-js-base.mjs` — install-managed, the shipped rule set. It is rewritten by `/lazy-js.install` and never edited in the project.
  - `eslint.config.mjs` at the project root — the project's own thin file, created by install when absent and never rewritten: it imports the base, spreads it into its config array, and adds the project's entries after it, where they win.
- The base treats `.js` / `.mjs` sources as ES modules with browser globals, gives `.cjs` files and test files (`*.test.js`, `*.test.mjs`, `*.test.cjs`) Node globals and the test-only bans, and lets `*.config.*` files keep the default export their tool dictates. A project whose sources run on Node adds the Node globals for them in `eslint.config.mjs`. It ignores `node_modules`, `vendor`, `.venv`, `~archive`, `~sandbox`, `.claude`, `.obsidian` and `cli/`, each at any depth but `cli/`.
- The phase reports findings only; fixes are made by hand in the source.
- Suppress a finding per line, with `// eslint-disable-next-line <rule>` naming the exact rule and a `// waiver: <reason>` above it. A block `/* eslint-disable <rule> */` that names its rules may silence one rule for the whole file under the same waiver, outside test files only; a block that names no rule is never written.

## pch (IDE inspections, optional)
<!-- when: asked to run WebStorm or PyCharm inspections, or chk-js pch -->

- Offline code inspections of a JetBrains IDE (WebStorm or PyCharm), run headless. It starts the IDE and needs it installed, so it is **not** part of `all`; the operator runs it by hand as `chk-js pch <path>`.
- An expert job never runs it. Inside a daemon job (`LAZYCORTEX_JOB_CACHE_DIR` set) the command does not start the IDE: it prints that IDE inspections run only by hand and exits `0`.
- Opt-in per project: the phase runs only when `package.json` has a `"pch"` key under `"lazy-js"`. Without the key it prints that it was skipped and exits `0`.
- Inside a git checkout a finding is kept only when its file is one git knows — tracked, or untracked and covered by no ignore rule — or is the file named as the target; outside a checkout every finding is kept. The `exclude` list under `"pch"` applies on top, its entries read as those of `"jscf"` are. Install seeds that list with `.obsidian/` as its last entry, so the plugin builds of an Obsidian vault yield no finding; a finding in a path that is named itself is still kept.

## Node test runner
<!-- when: running tests with tst-js: naming the module, reading the summary, SLOW lines or exit code 5 -->

- Run by `tst-js`; the suite is the `tests/` tree of the nearest directory, from where the command is started upward, that holds one, never above the checkout's top level (a linked worktree's own root inside a worktree), and node runs from that directory. A subdirectory of a project runs that project's suite; inside a nested subproject with its own `tests/` the subproject's suite runs; outside a git checkout nothing bounds the search. The runner sources the project bootstrap itself.
- **`tst-js` needs `node` and nothing else.** A `node:test` suite runs on the interpreter alone, so the runner never reads `package.json`, never looks at `node_modules` and never installs anything — in protected mode exactly as outside it. A project with no `package.json` runs its suite; so does one whose `node_modules` is missing or out of date. The one requirement is Node 24 or newer on `PATH`: without it the run ends with one line on stderr and exit code `1`.
- Test files are `*.test.js`, `*.test.mjs` and `*.test.cjs` at any depth under `tests/` (`node_modules` excepted). The `tests/` tree may hold another language's tests beside them.
- Invocations:
  - All tests under a module:        `tst-js <module> -q` (the `tests/<module>/` directory)
  - The whole suite:                 `tst-js -q`, or `tst-js all -q`
- The module is the only filter: `tst-js` takes one module name and no file, `describe`, test-name, or pattern selector. A module name with no `tests/<module>/` directory is refused, and the refusal lists the modules that exist.
- **A scope without a test file is not a green run.** `node --test` exits `0` in silence when its globs match nothing, so `tst-js` refuses first: one line on stderr and exit code `5`. Test files that define no test end the same way: a file without a test is not a passing test, a `describe` without a test in it counts nothing, and a run that executed no test prints `no tests ran` and exits `5`. A test file that cannot be loaded is one failed test.
- Output is quiet: nothing for a passing test, every failure in full with what its file printed, then one summary line such as `1 failed, 14 passed in 0.42s`. A test that ran longer than 0.5 s, passing or failing, gets a `SLOW <seconds>s <file>:<line>:<column> - <title>` line directly below the summary, slowest first; the line changes neither the counts nor the exit code.
- Exit codes: `0` every test passed; `1` a test failed, or the run could not start (its cause is on stderr); `5` nothing to run.

### A project's own runner calling `tst-js`
<!-- when: writing or fixing a project test script that should call tst-js instead of node directly -->

A project that keeps its own test runner (`js.test_cmd`) calls `tst-js` from it instead of calling `node --test`, so the CPU yield `tst-js` adds reaches that project too. Two environment variables, set by the calling runner, shape that call; with neither set `tst-js` behaves as described above.

- `LAZYCORTEX_TST_PASSTHROUGH_JS` — set to anything but empty or `0`, it turns on passthrough mode: every argument goes to `node --test` as given, with no module check, no `-q`, no help shortcut, no refusal of an empty scope and no quiet reporter. The calling runner owns what is run and what is refused. The only additions are the CPU-yield preload and the `--test-concurrency` cap, placed before the caller's arguments so a `--test-concurrency` of the caller's own wins.
- `LAZYCORTEX_TOOL_NODE` — the path to the `node` executable to run. The Node 24 floor is not checked, because the caller has chosen its node, and the directory of that executable goes first on `PATH`. A path that names no file is refused before anything runs. `chk-js` honours the same variable.

Passthrough mode is for a runner, never for an agent: an agent runs the project's declared runner, or `tst-js <module> -q` when none is declared.

## CPU yield (automatic)
<!-- when: test runs compete for the CPU, or their priority and concurrency are in question -->

A test run is background work, and several runs started at once from different sessions must not starve the machine. The runner applies two measures — no setting to enable.

- **Lowered priority.** A module preloaded into the runner lowers the scheduling priority of the test-runner process and of every test-file process it starts, and the subprocesses the tests spawn inherit it. On macOS and Linux the process raises its niceness to `10`; on Windows it moves to the below-normal priority class. A refusal by the system never fails the run.
- **Capped concurrency.** `--test-concurrency` is set to the number of CPUs available to the process minus two, and never fewer than one, so that many test files run at once.

## Profiling (`prf-js`)
<!-- when: measuring where a script spends its time with prf-js -->

- Run by `prf-js`; like `tst-js` it needs `node` and nothing else, sources the project bootstrap itself, and runs the program in the directory the command is started from.
- Invocation: `prf-js <script> [arg ...]`. Everything after the script name goes to the program as given, `-q` and `--help` included.
- The program runs under `node --cpu-prof`. After its own output comes a summary: total time (own plus callees), own time, function and `file:line`, sorted by total time, capped at the 30 costliest functions. A program that starts workers or other node processes gets one summary per process. No profile file is left in the working directory.
- The profiled program runs at low priority, by the same measure as a test run (*CPU yield* above), and every process it starts inherits it. Low priority stretches the wall-clock time on a loaded machine, so compare functions within one run rather than absolute times between runs.
- Exit codes: the program's own; `1` when the run could not start, with its cause on stderr.

### A project's own runner calling `prf-js`
<!-- when: writing a project profiling command that should call prf-js -->

A project that profiles through its own command calls `prf-js` from it instead of calling the profiler, so the low priority reaches that project too. `LAZYCORTEX_PRF_PASSTHROUGH_JS`, set by the calling command to anything but empty or `0`, turns on passthrough mode: every argument goes to `node --cpu-prof` as given, with no check, no help shortcut and no added summary. The only addition is the priority preload. `LAZYCORTEX_TOOL_NODE` names the node to run, as for `tst-js`. Passthrough mode is for a runner, never for an agent.

## Performance tests
<!-- when: adding or running a performance test -->

- Place performance tests under `tests/pf/` and run them on demand with `tst-js pf -q`.

## Project environment (`cfg-js`)
<!-- when: node_modules is missing or stale, cfg-js or protected mode stops a run, or the Node version is wrong -->

`tsc` and `eslint` run from the project's own `node_modules`, at the project root (the checkout's top level) and nowhere else. What it must carry is declared in `package.json`: the project's `dependencies` and `devDependencies`, the latter including the checker tools — `eslint`, `@stylistic/eslint-plugin`, `globals`, `typescript`, `@types/node` — which `/lazy-js.install` adds. `jscf`, `cmp` and `tst-js` need only `node`. Node 24 or newer is required.

- **`cfg-js`** installs or updates `node_modules`: `npm ci` when `package-lock.json` exists and agrees with `package.json`, otherwise `npm install`, both with `--no-audit --no-fund`. It then verifies that the checker tools are present and records a stamp in `node_modules/.lazy-js-cfg`, with the per-input digests beside it in `node_modules/.lazy-js-cfg-inputs.json`.
- **The stamp** is a digest of the inputs that decide what `node_modules` must carry: the `dependencies`, `devDependencies`, `engines` and `type` fields of `package.json`, the bytes of `package-lock.json`, `.nvmrc` / `.node-version`, and the tool list. `node_modules` is *fresh* while it carries the tools and the stamp matches; editing an unrelated key of `package.json` (scripts, the `"lazy-js"` settings) keeps it fresh. `cfg-js --if-stale` leaves fresh modules untouched and prints `fresh`, otherwise configures them and prints `configured`.
- **The `tsc`, `eslint` and `pch` phases of `chk-js` ask a weaker question: is `node_modules` usable?** It is when it carries the tools and what is installed meets every declared requirement — the version ranges, `engines.node` and the pinned Node version. Usable modules are put on `PATH` and used as they are.
- **Missing or unusable modules are configured automatically** by those phases, the way `cfg-js` does it, unless one of two things forbids it:
  - `"bootstrap-fallback": false` under `"lazy-js"` in `package.json` — the runner stops and points at `cfg-js`;
  - protected mode.
- **Protected mode** (`LAZYCORTEX_PROTECTED` set to anything but empty or `0`) is for runs that must not install packages. Those phases only verify: a missing or unusable `node_modules` ends the run with exit `1` and a diagnosis on stderr that names the cause and says the operator has to run `cfg-js`. `cfg-js` itself refuses to run in protected mode.
- **A Node the project does not ask for is never repaired by installing.** When the running Node falls outside `engines.node` of `package.json` or misses the version pinned in `.nvmrc` / `.node-version`, `cfg-js` and those phases stop with one line naming the running version and what is required, in protected mode and outside it, and nothing is installed. A pin file that cannot be read (one saved as UTF-16, for instance) stops them the same way, named with its cause. `jscf`, `cmp` and `tst-js` do not read these requirements.
- Every failure of the environment step names its cause on stderr and exits non-zero.

## Project environment bootstrap (`js.env_source`)
<!-- when: tests or checks fail because an environment variable or secret path is not exported -->

Some projects must set up their environment before tests or checkers run — export a secret-store path, resolve provider credentials. When that bootstrap lives in the project's own shell script, the plugin runners (`chk-js` / `tst-js`) source it automatically so the tests and the checkers see a fully-configured environment. Without it, a project whose tests read the environment runs half-configured, and unrelated tests fail falsely.

### How to set it
<!-- when: writing the js.env_source key into lazy.settings.json -->

Set `js.env_source` in the repo's `.claude/lazy.settings.json` to the bootstrap script's path:

```json
{
  "js": {
    "env_source": "cli/env"
  }
}
```

`/lazy-js.install` records this when the repo ships a recognised bootstrap script (`cli/env`, `.env.sh`, or `scripts/env.sh`), asking which to use when more than one is present. For any other path set the key by hand; the runners pick it up on the next invocation.

### Semantics
<!-- when: the js.env_source script is not sourced, is not found, or resolves to the wrong path -->

- The settings file is the nearest `.claude/lazy.settings.json` at or above the runner's start directory, within the checkout; a relative `env_source` is resolved against the directory holding that `.claude/`.
- Sourced **after** `node` and the project environment are settled and **before** the test runner / the checker is started, in the same shell — the script's `export`s are inherited by the checker / test process. The `review` phase does not source it.
- Key absent, `null`, or empty → no bootstrap runs; behaviour is byte-identical to not setting it.
- Key set but the file is missing → the runner aborts non-zero, naming the key and the resolved path, rather than running in a half-configured environment. Fix the path or remove the key.

## Project runners (`js.check_cmd`, `js.test_cmd`)
<!-- when: the repo has its own chk or tst script and you must pick or declare the command to run -->

A repo that ships its own check / test aggregator declares it once, so every agent and skill invokes the project's runner instead of the plugin wrappers:

```json
{
  "js": {
    "check_cmd": "./cli/chk",
    "test_cmd": "./cli/tst"
  }
}
```

- **Both keys are optional.** Absent → `chk-js` / `tst-js` are used, which is the default for a repo with no aggregator of its own.
- **A declared runner is authoritative.** It replaces the wrapper at every step of the Verification order, including the `review` phase (`<check_cmd> review`). A local aggregator carries project configuration the plugin wrapper does not see; falling back to `chk-js` when `check_cmd` is set produces misleading results.
- **The subcommand vocabulary is unchanged** — a project runner is expected to accept the same verbs (`all`, `jscf`, `cmp`, `tsc`, `eslint`, `review`, …), delegating to the plugin where it has no implementation of its own.
- These keys supersede runner declarations written in prose in a project rule or a `docs/guidelines/js/*.md` overlay; when both exist, they must name the same command.
