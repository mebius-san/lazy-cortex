---
description: The chk-data runner for YAML, JSON, JSONC, JSON5, JSON Lines and TOML — its phases, every check, the verification order, configuration and waivers.
---
# Checking Data Files
<!-- when: looking for the command that checks YAML, JSON or TOML files -->

`chk-data` is the one command that checks data files. It runs the same phases over every format the plugin covers; there is no per-format mode and no per-format configuration.

## Toolchain
<!-- when: yamllint is missing or about to be run by hand, or which phase checks what is unclear -->

| Phase | What it checks | Engine |
|---|---|---|
| `dcf` | Parsing of the JSON family and TOML, duplicate keys, layout, comments and the format rules of the canon, for every format. | Shipped with the plugin; Python standard library only. |
| `yml` | Structure of YAML: anchors, flow brackets, colons, commas, hyphens, duplicate keys, octal values, indentation and truth values. | yamllint, at the version the plugin pins. |

Both phases run through `chk-data`, which applies the canon's rule set and one waiver mechanism to both. yamllint is never run by hand: its own defaults are a different rule set, it reads a project's own yamllint configuration, and its findings would ignore waivers.

`chk-data` finds yamllint in this order: a `yamllint` on `PATH` at the pinned version, then `uvx yamllint==<pinned version>`. With neither, the `yml` phase stops with one line that names the pinned version and both install routes and exits 1; it never passes silently. A run with no YAML file to lint does not look for yamllint.

## Commands
<!-- when: typing a chk-data command, or reading its output lines and exit code -->

Run from the project root.

- `bash ./cli/chk-data all <path> -q` — both phases over a file or a directory.
- `bash ./cli/chk-data all -q` — both phases over the directory the runner is started in; from the project root, the whole project.
- `bash ./cli/chk-data dcf <path> -q` and `bash ./cli/chk-data yml <path> -q` — one phase.

Without a path the runner checks `.`, the directory it is started in: every file under it that carries one of the plugin's extensions and is not left out (§ Configuration). With several paths, `dcf` runs once per path and the first path that fails ends the run with its exit code; `yml` runs once over all of them and lints only the YAML files among them. `-q` is mandatory in every automated run.

A finding prints as `<path>:<line>: note: [<check>] <message>`, the path relative to the directory the runner is started in. A finding of `yml` carries yamllint's rule name as its check (`[truthy]`); the one exception is a YAML file that cannot be read as UTF-8 text, which `yml` does not hand to yamllint and reports as `[parse]` itself. Each phase ends with a summary line: `Success: no issues found in <N> source files`, or `Found <M> issues in <K> of <N> source files`, each noun in the singular when its number is 1 (`Found 1 issue in 1 of 1 source file`). For `dcf` the summary line is the only signal of findings: their presence or count never changes its exit status, because a non-zero status from the first phase would stop the run and hide the results of the phases after it. `dcf` exits 1 only when the single file it is named cannot be read or parsed. `yml` exits 1 when findings are left. `chk-data all` runs `dcf`, then `yml`; the first phase that exits non-zero ends the run with its status and says so on standard error: `chk all: FAILED at <phase> — not run: <phases after it>`, or `chk all: FAILED at <phase>` for the last one. A setup error of a phase, and a yamllint run that fails, exit 2; a usage error of the runner exits 1.

## Verification order (MANDATORY)
<!-- when: a data file changed, a commit is next, or the work is done: which check to run -->

After changing data files, **always** verify in this order, with the scope the moment of the work calls for:

| Moment | Check |
|---|---|
| After every task or fix | local (step 1) |
| Implementation complete; after a cycle of review and fixes | whole project (step 2) |
| Before any commit | whole project (step 2) |
| Final gate (step 4) | whole project |

Every step goes through the runner — `chk-data` runs both phases with the canon's rule set and one waiver mechanism; running yamllint directly reports a different set. `-q` is mandatory on every invocation. A project that declares `data.check_cmd` runs that command instead at every step (§ Project runner).

1. **Local check — both phases on each changed file**, after every task and every fix:
   ```bash
   bash ./cli/chk-data all <file> -q
   ```
   If more than three files in the same directory changed, target the directory instead of one-by-one — `bash ./cli/chk-data all <dir>/ -q`. A changed file leaves the loop clean as a whole: findings that were there before the edit are fixed in the same pass.
2. **Whole-project check**, from the project root, when the implementation is complete, after each cycle of review and fixes, and before any commit — not after a single task or fix:
   ```bash
   bash ./cli/chk-data all -q
   ```
3. **Guideline review**: run the reviewer phase once the checks are clean — it covers what no checker can (whether a purpose comment states a purpose, whether a key says what its value is, whether an entry carries anything, guideline conformance):
   ```bash
   bash ./cli/chk-data review
   ```
   Unlike steps 1-2, this one does not belong in the edit loop: it runs at the end of a logical piece of work, and is mandatory at the end of a full cycle of planned work. See `## Guideline review phase` below.
4. **Final gate** — once, when the whole work is finished: `chk-data all -q` with no path, from the project root. It starts only when nothing is left open: the implementation is complete, the review has run as many rounds as the rule of the session or the job calls for, and every fix is done. Never after a single task, a single fix, or one review round, and never as a pre-commit step. Read the full output; a filtered view (`head`, `grep`, `tail`) hides findings. Green means exit 0 and a `Success` summary line from every phase, or findings left only in data files that code writes, each named with the code that writes it — `dcf` reports its findings in the summary line, never in the exit status; anything red keeps the work open and is reported with the failing names, never presented as passing or dismissed as pre-existing.
   ```bash
   bash ./cli/chk-data all -q
   ```

## Checks of the `dcf` phase
<!-- when: dcf reported a finding: what the check id means and whether it can be waived -->

| Check | Finding | Waivable |
|---|---|---|
| `parse` | A JSON, JSONC, JSON5, JSON Lines or TOML file that does not parse — in strict JSON and JSON Lines also a comment, a trailing comma, `NaN`, `Infinity`, a control character inside a string, or anything but whitespace after the top-level value; in JSON Lines a blank line; a file of any format, YAML included, that cannot be read as UTF-8 text. A YAML file that can be read never gets this finding: its syntax is the `yml` phase's. | no |
| `indent` | A tab in leading whitespace; in the JSON family, a line that starts with a value, a key, a comment or a closing bracket and is not indented two spaces for every bracket open at its start, one level fewer when it starts by closing one; a line of a JSON Lines file outside the first column; in TOML, a line inside an array or an inline table not indented two spaces per bracket open at its start, counted from the line the outermost bracket opened on. In YAML only the tab: nesting depth is the `yml` phase's `indentation`. | no |
| `line-length` | A line longer than the limit, unless the overflow is one token without whitespace, or the line of a JSON, JSONC or JSON Lines file holds one string value and nothing else: an optional key with its colon, the string, an optional comma. | no |
| `blank-lines` | Two blank lines in a row; a blank line at the start of a file of more than one line; a blank line directly before a line that starts by closing a bracket. | no |
| `whitespace` | Trailing whitespace; a file that does not end with exactly one newline. | no |
| `duplicate-key` | A key written twice in one object of the JSON family, compared after its escapes are resolved. | yes |
| `json-layout` | Two members of an object written over several lines on one line; a space before the colon of a member, or not exactly one after it, in every object of the JSON family, one-line objects and JSON Lines lines included; an array of values that hold no other value spread over lines when it fits the line limit on one line at its column. | no |
| `trailing-comma` | A comma after the last member of an object or the last item of an array in JSONC or JSON5. | yes |
| `toml-layout` | An `=` of a key-value pair, inside an inline table too, without exactly one space on each side; a table header or array-of-tables header, other than the first of the file, not preceded by a blank line above the comment lines directly over it. | no |
| `tool-directive` | The text `yamllint disable`, in any form and any letter case, anywhere in a data file of any format: in a comment, a string value, the content of a block scalar. | no |
| `block-comment` | A block that follows a blank line and does not start with a comment of its own lines — a `waiver:` line is not one; a comment run whose first line is neither a marker nor part of a knowledge block and starts with a capital letter. | no |
| `comment-placement` | A comment that shares its line with data. | no |
| `marker-clause` | A marker with nothing after its colon; a `limit:` clause without a comma between the ceiling and the upgrade path; a `Decision:` thesis without a dash (`—`, or `-` with whitespace before it and whitespace or the end of the line after it) between the choice and the reason; a `Contract:` line that carries text after the colon, or one with no text below it; a `Domain(…):` whose group has fewer than two segments, or a segment that is not a lowercase letter followed by lowercase letters, digits and hyphens, or whose first text line is not a `# Title`; a `Domain(unfiled):` block; a `Contract:` or `Domain(…):` block not separated by a blank line from what stands above and below it. | no |
| `language` | A letter outside the allowed languages in a comment. | yes |
| `spec-link` | A path to a `.md` file in a comment whose start is one of the directories `spec_link_paths` lists, with or without its trailing slash and ignoring a leading `./`; one finding per path. The `<path>#D-NNN` token on the line of a `Decision:` marker passes. Off while `spec_link_paths` is empty or absent. | no |
| `comment-markup` | A run of exactly two backticks in a comment. A triple-backtick fence passes. | no |

### Comment checks by format
<!-- when: which formats get comment checks, and whether keys and string values are read by them -->

The comment checks — `block-comment`, `comment-placement`, `marker-clause`, `language`, `spec-link`, `comment-markup` — run for YAML, TOML, JSONC and JSON5. JSON and JSON Lines have no comments and get none of them. Keys and string values are never read by these checks.

### The `spec-link` check
<!-- when: spec-link reports a .md path in a data comment, or stays silent on one -->

The spec-link rule is opt-in. `spec-link` reads the `dcf` setting `spec_link_paths`, a list of the project's spec directories such as `["docs/specs/"]`, printed by `"${LAZYCORTEX_PYTHON:-python3}" <data-cli> config-get dcf --key spec_link_paths`; absent or empty, the check is off, and nothing is assumed by default. It reports every path to a `.md` file under one of those directories that appears in a comment of any form the format has, one finding per path. A directory matches as the whole start of the path, with or without its trailing slash: a directory met in the middle of a path, or whose name only begins like a listed one, does not count. The `<path>#D-NNN` token of a `Decision:` marker passes on the marker's own line. A mention of a spec in words, without a path, stays the review phase's call.

### Text the layout checks skip
<!-- when: a block scalar or multi-line string has layout the checker would normally report -->

The content of a YAML literal or folded block scalar, of a TOML multi-line string and of a JSON5 string continued over a line break is the author's own layout: the lines between its first and its last line are not checked, and its last line is checked only after the closing quotes.

### A file that does not parse
<!-- when: a data file gets a parse finding, or its other findings and waivers have vanished -->

A JSON, JSONC, JSON5, JSON Lines or TOML file that does not parse gets exactly one `parse` finding, on the line the parser names or on line 1, and no other finding: its layout and its comments cannot be read with certainty, and no waiver is read from its raw text. A YAML file the checker's own reading cannot follow gets only the checks that read lines — a tab in the indentation, trailing whitespace, the end of the file, line length and `tool-directive` — and no comment check.

### A named file of no known ending
<!-- when: checking a file whose extension names no data format, or one in a skipped folder -->

A file's ending decides its format; `.webmanifest` is strict JSON. A file named on the command line whose ending names no format is never skipped in silence: `chk-data` stops with a setup error (exit 2) that tells you to name the format. `--format <name>` (`yaml`, `json`, `jsonc`, `json5`, `jsonl` or `toml`) makes such a file be checked as that format. A named file the built-in rule skips (§ Configuration) is refused the same way, with or without the option; a walk of a directory passes such files over in silence. The option applies only to a named file of no known ending: a file with a known ending keeps its own format, and a file of an unknown ending met while walking a directory is still skipped.

### Line ends of a YAML file
<!-- when: a YAML file has carriage returns or other unusual line ends -->

A YAML file is checked whatever its line ends: a line feed, a carriage return with or without a line feed after it, and the other characters YAML counts as a line end. Every finding of both phases names the line the YAML parser counts. The `yml` phase hands yamllint a copy of such a file with plain line feeds and puts the file's own path into the findings; the file on disk is never changed.

## Guideline review phase
<!-- when: running chk-data review, rendering its findings, or a review is still pending -->

`chk-data all` proves form. The rules that depend on meaning — the list under "What the review judges" below, each judged in review, and the comment rules `lazy-data.comment-guidelines.md` marks "judged in review" — belong to the review phase:

- `bash ./cli/chk-data review [<path> ...]` collects the scope (the paths given, else the files changed against `HEAD` plus untracked ones; `--base <ref>` diffs against that ref instead) and every guideline layer that applies, writes a manifest, and names the `lazy-data.code-reviewer` agent to dispatch. By default it calls no model and exits 2 while the review is pending. `CHK_REVIEW=headless` makes it run the reviewer itself through the Claude CLI and render the findings in the same run.
- The agent reads the manifest, judges each file against the list below, and writes its findings as JSON. It never edits the files it reviews.
- `bash ./cli/chk-data review --render <findings.json>` prints the findings in the common format with their severity in lower case (`fail`, `warn`, `info`) and exits 1 when a `FAIL` is among them.
- The phase is not part of `all`: one dispatch carries the whole canon, so it runs once at the end of a unit of work, and is mandatory before that work is reported complete. A pending review is never passed over: the agent is dispatched, or the operator is asked what to do with the scope.

### What the review judges
<!-- when: judging data files in review, or self-checking keys, entries and comments before it -->

What the review judges:

- whether two files that do the same job are written the same way. Judged in review.
- whether a key, a table or an entry carries anything, or is empty, unused or kept "for later". Judged in review.
- whether a key names what its value is rather than how one consumer uses it, and whether the keys of one kind in one file share one casing style. Judged in review.
- whether one value is written in two places of one file, or in two files one consumer reads, where the format itself does not need the repeat. Judged in review.
- whether a renamed key was renamed everywhere, or an alias of the old name was left behind. Judged in review.
- whether a purpose comment states the purpose of its block;
- whether a waiver's reason makes the data right as written;
- whether a `Contract:` records a promise something builds on and states what the other side may rely on rather than how the data delivers it, and whether a `Domain(…):` block describes the product without naming keys, tables or files;
- whether a `Domain(…):` group is listed in the project's domain-groups dictionary, and whether a knowledge block sits above the entry it describes;
- whether the change removed, reworded or moved a marker comment that was there before it, switched off or narrowed a check (an `exclude` entry, an extra allowed language, a raised line limit), or added a waiver where the data could be fixed instead.

### Process obligations of the canon
<!-- when: about to report data file work complete: the steps no tool verifies -->

The process obligations of the canon — run `chk-data` after every task and before every commit, pass `-q`, leave the whole project clean (a data file that code writes may keep its findings), never run yamllint by hand, dispatch the writer agents for knowledge blocks, finish a unit of work with the review — bind whoever does the work. No run of a tool can see them; `/lazy-data.check-style` walks them step by step, and the reviewer reports a diff that shows one broken.

## Rule set of the `yml` phase
<!-- when: yml reported a yamllint rule, or a yamllint rule seems to be missing or switched off -->

yamllint runs with the configuration the plugin ships, passed explicitly; a project's `.yamllint`, the user's own configuration and the `YAMLLINT_CONFIG_FILE` variable never change it. Its findings print under yamllint's rule names (`[colons]`). Every rule switched on reports at the error level:

| Rule | Change | Why |
|---|---|---|
| `anchors` | on | An alias names an anchor declared above it. |
| `braces`, `brackets` | on | No space inside the braces and brackets of a flow mapping or sequence. |
| `colons` | on | No space before a colon, at most one after it. |
| `commas` | on | No space before a comma, exactly one after it. |
| `hyphens` | on | At most one space after the hyphen of a sequence item. |
| `indentation` | on | Two spaces per level, and a sequence is indented under its key. |
| `key-duplicates` | on | A key appears once in one mapping. |
| `octal-values` | on | No implicit (`010`) or explicit (`0o10`) octal number: a reader takes it for a decimal one. |
| `truthy` | on | The only truth values are `true` and `false`, in values and keys alike: `yes`, `on` and `True` read differently in different YAML versions. |
| `comments`, `comments-indentation` | off | Comments are `dcf`'s `block-comment`, `comment-placement` and `marker-clause`. |
| `empty-lines` | off | Blank lines are `dcf`'s `blank-lines`. |
| `line-length` | off | Line length is `dcf`'s `line-length`, which accepts an overflow of one unbreakable token. |
| `new-line-at-end-of-file`, `trailing-spaces` | off | Whitespace is `dcf`'s `whitespace`. |
| `document-start`, `document-end` | off | A file of one document needs no `---` and no `...`. |
| `empty-values` | off | An empty value is valid YAML; whether a key carries anything is judged in review. |
| `float-values` | off | No canon rule on how a float is written. |
| `key-ordering` | off | The order of keys is the author's. |
| `new-lines` | off | Line ends are handled by the phase itself (§ Line ends of a YAML file). |
| `quoted-strings` | off | No canon rule on quoting a string. |

## Waivers
<!-- when: deciding whether a chk-data finding can be silenced by a waiver comment -->

A finding is silenced by a `waiver: <reason>` comment on the line directly above the line the finding names, in the comment syntax of the format. `lazy-data.comment-guidelines.md` § Waivers holds the full rule. Every yamllint finding of the `yml` phase can be waived; its `[parse]` finding for a YAML file that cannot be read as UTF-8 text cannot. A check of `dcf` marked "no" in the table above ignores waivers. JSON and JSON Lines have no comments, so nothing in them can be waived.

## Configuration
<!-- when: setting exclude, include, allowed_languages, max_line_length or spec_link_paths in project.toml -->

The runner reads the optional `[data.dcf]` table of the `project.toml` nearest to each path it is given, at or above that path and never above the repository root, so every path is checked under its own settings. Both phases read it: `yml` takes its files and its `exclude` from the same table and states its rule set itself (§ Rule set of the `yml` phase). The edit hook looks it up from the edited file. The review phase and the changed-files listing read only `include`, with the `exclude` that overrules it, from the `project.toml` nearest to each such file and outside the skipped folder it sits in. Every key is optional, and an absent key means the default. The value in effect for a key is what `"${LAZYCORTEX_PYTHON:-python3}" <data-cli> config-get dcf --key <key>` prints, defaults included; `<data-cli>` is the plugin's `bin/lazycortex-data` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_data_locator.py root lazycortex-data` prints.

```toml
[data.dcf]
exclude = ["fixtures/**", "docs/export/**"]
include = [".chezmoidata/**"]
allowed_languages = ["english"]
max_line_length = 117
spec_link_paths = ["docs/specs/"]
```

- `exclude` — path globs, relative to the repository root, of files neither phase reads from a directory it walks, on top of the files that are never checked (below); no entry brings those back. A file named explicitly on the command line is still checked. Default: none; `/lazy-data.install` writes `["tests/**", "specs/**"]`, so the project's test fixtures and its spec catalog stay out, while a `specs` directory deeper in the tree is still checked.
- `include` — path globs, relative to the repository root, of files the built-in rule below skips and this project wants checked, such as `[".chezmoidata/**"]`. It applies to every run: a whole project, a named file, the review, the changed files and the edit hook. A path that both lists match is not checked: `exclude` wins. For a skipped file both lists come from the `project.toml` nearest to it and outside its skipped folder, whatever path the run was given, and the `exclude` the run itself works under applies on top to every file met under a directory and to every file the edit hook checks. When that `project.toml` cannot be read, the run stops if it lies at the root of the project; one further down brings nothing back. No entry brings back a file git ignores or anything inside `.git/`. Default: `[]`.
- `allowed_languages` — languages whose letters the `language` check accepts, by name (`english`, `russian`, `greek`, …). Default: `["english"]`.
- `max_line_length` — the limit of `line-length`. Default: 117.
- `spec_link_paths` — the project's spec directories whose `.md` files a comment may not name by path (`spec-link`). Default: `[]`, the check is off.

Some files are written by programs, so their form is not the project's to fix, and they are never checked unless `include` names them:

- every file inside a folder whose name starts with a dot, at any depth, such as `.claude/`, `.obsidian/` or `.venv/`; the folders `.claude-plugin/` and `.github/` are the two exceptions, because people write their files;
- every file inside `node_modules/` or `vendor/`, at any depth;
- `package-lock.json` and `.obsidian.manifest.json`, wherever they sit. `package.json`, `pyproject.toml` and `project.toml` are checked.

Files inside `.git/` are never checked, and a walk of a directory never takes a file git ignores. The folders are counted from the root of the file's project: the one the run works in or a linked worktree of it, and for a file elsewhere its checkout, or outside git the nearest directory with a `project.toml`. A project that itself lies inside a skipped folder so keeps its files when a run works in it or names it, though a walk of a directory above does not list them; outside git, a file with no `project.toml` above it is judged by its whole path when the run works elsewhere; a submodule counts as a part of the repository around it. A file named explicitly on the command line is checked even when git ignores it or an `exclude` glob matches it, but never when the list above skips it and `include` does not name it.

## Project runner (`data.check_cmd`)
<!-- when: the project has its own check command, or data.check_cmd is being declared -->

A repo that ships its own check aggregator declares it once, so every agent and skill invokes the project's runner instead of the plugin wrapper:

```json
{
  "data": {
    "check_cmd": "./cli/chk"
  }
}
```

- **The key is optional.** Absent → `chk-data` is used, which is the default for a repo with no aggregator of its own.
- **A declared runner is authoritative.** It replaces the wrapper at every step of the Verification order, including the `review` phase (`<check_cmd> review`). A local aggregator carries project configuration the plugin wrapper does not see; falling back to `chk-data` when `check_cmd` is set produces misleading results.
- **The subcommand vocabulary is unchanged** — a project runner is expected to accept the same verbs (`all`, `dcf`, `yml`, `review`), delegating to the plugin where it has no implementation of its own.
- This key supersedes a runner declaration written in prose in a project rule or a `docs/guidelines/data/*.md` overlay; when both exist, they must name the same command.

## Never disable or relax a check without explicit approval (MANDATORY)
<!-- when: tempted to exclude a file, raise a limit or add a waiver because a check complains -->

Switching a check off instead of fixing what it reports is a serious violation. Without the operator's explicit approval, given for that exact change in the current conversation, nothing is added or changed that suppresses or weakens the pipeline: an `exclude` entry, an extra allowed language, a raised line limit, a yamllint config file in the project, a tool directive in a file. A waiver comment needs the same approval when the data could be fixed instead.

When a check complains: fix the data. When the data is right and the check is wrong, propose a narrow waiver and ask.
