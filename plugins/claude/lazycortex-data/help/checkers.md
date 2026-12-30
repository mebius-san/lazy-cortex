---
chapter_type: block
summary: "chk-data checks YAML, JSON, JSONC, JSON5, JSON Lines and TOML files in two phases, plus a guideline review that /lazy-data.check-style drives."
diagram_spec:
  - anchor: "The check phases"
    request: "Flow of chk-data all: runs dcf then yml and stops at the first phase that exits non-zero."
    kind_hint: flow
  - anchor: "The review phase"
    request: "Flow of chk-data review: builds a manifest, dispatches the reviewer agent, and renders findings, exiting 2 while pending and 1 on a FAIL."
    kind_hint: flow
  - anchor: "The check-style skill"
    request: "Flow of /lazy-data.check-style wrapping both paths: the chk-data check phases, then the chk-data review phase."
    kind_hint: flow
source_skills:
  - chk
  - dcf.py
  - yml.py
  - data_review.py
  - data_changed_files.py
  - lazy-data.check-style
last_regen: 2026-12-30
source_sha: 1379ad65deead12bd389ffe17c89caefc95e5c19
surface_sha: 0156debe849f47eabaf0e3a1fdc77c40f377f465ca6bb65a55844f1fc0696b97
code_sha: 0bc9105b4b00758771a6cd9091b807e4c2e509e84dba63aca36f62d985c0c7d6
---

# Checkers

Data files drift quietly because the program that reads them forgives almost everything: a key written twice, a `yes` that one parser reads as a string and another as a boolean, a comment glued to the wrong value. This block is the answer to "is this data file right?" — one command, `chk-data`, that holds every YAML, JSON, JSONC, JSON5, JSON Lines and TOML file in the project to the same canon, with one finding format and one waiver mechanism.

## What's in this block

**`chk-data` (the runner).** The single entry point, deployed into the project as `cli/chk-data` by `/lazy-data.install`. It takes a subcommand (`all`, `dcf`, `yml`, `review`), an optional list of files or directories (default: the directory you run it in), `-q`, which you pass on every automated run, and `--format <name>`. The format of a file normally comes from its ending; `--format` names it for a file whose ending names none, with one of `yaml`, `json`, `jsonc`, `json5`, `jsonl` or `toml`. A named file with no known ending and no `--format` is an error. So is a named file that the check phases skip as written by a program (see "Files the checks skip" below). Every phase takes `--format` except `review`. There is no per-format mode and no per-format configuration. A finding prints as `<path>:<line>: note: [<check>] <message>`, and each phase ends with a summary line: `Success: no issues found in <N> source files` or `Found <M> issues in <K> of <N> source files`.

**The `dcf` phase.** The checker shipped with the plugin, Python standard library only. It checks:

- parsing of the JSON family and TOML (a file that does not parse gets exactly one `parse` finding and nothing else);
- duplicate keys in JSON-family objects;
- layout for every format: indentation, line length (in a JSON, JSONC or JSON Lines file a line that holds one string value and nothing else, with an optional key and comma, is accepted at any length because those formats cannot wrap a string; JSON5 has no such exception), blank lines, trailing whitespace and the final newline, JSON object and array layout, TOML `=` spacing and table-header spacing, trailing commas in JSONC and JSON5;
- the text `yamllint disable` anywhere in a data file;
- comments, for the formats that have them (YAML, TOML, JSONC, JSON5): block comments, comment placement, marker and knowledge-block clauses, the language of comment text, `[comment-markup]` (two backticks in a row on a comment line, since inline code in a comment takes a single backtick; a fence of three backticks is allowed, and keys and string values are never read) and `[spec-link]` (a comment that names a spec file by its `.md` path, because the path goes stale when the spec moves; the one allowed pointer is a path followed by `#D-NNN` on the line of a `Decision:` marker comment). `[spec-link]` is off until the project lists its spec directories in the `spec_link_paths` setting. Neither of the two can be waived.

JSON and JSON Lines carry no comments, so they get none of the comment checks. The summary line is the only signal of `dcf` findings; their count never changes its exit status, so the phases after it still run. It exits 1 only when the single file it was given cannot be read or parsed.

**The `yml` phase.** YAML structure through yamllint at the version the plugin pins, run with the canon's own rule set. A project's `.yamllint`, your personal yamllint configuration and the `YAMLLINT_CONFIG_FILE` variable never change that rule set. It switches on anchors, braces and brackets, colons, commas, hyphens, indentation, duplicate keys, octal values and truth values (only `true` and `false`), and leaves everything `dcf` already owns — comments, blank lines, line length, trailing whitespace — switched off so nothing is reported twice. A finding carries yamllint's rule name as its check, for example `[truthy]`. The phase finds yamllint on `PATH` at the pinned version, otherwise through `uvx`; with neither it stops with one line naming the pinned version and both install routes and exits 1. A run with no YAML file to lint never looks for yamllint. `yml` exits 1 when findings are left.

**The guideline review (`chk-data review`).** The rules that depend on meaning — whether a purpose comment states a purpose, whether a key says what its value is, whether an entry carries anything, whether two files doing the same job are written the same way — cannot be proven by a checker. `chk-data review` collects the scope and every guideline layer that applies (the canon plus your project overlay), writes a manifest under `.runtime/lazy-data/review/`, names the `lazy-data.code-reviewer` agent and exits 2 while the review is pending. The scope is the paths you give, otherwise the files changed against `HEAD` plus untracked ones; `--base <ref>` diffs against a ref you choose instead. What your `exclude` globs leave out of checking is still reviewed, and a skipped file is reviewed only when `include` brings it back. The templates that install deploys are reviewed only when you name them, and a path outside the repository is refused. The agent writes its findings as JSON, and `chk-data review --render <findings.json>` prints them with a severity of `fail`, `warn` or `info` and exits 1 when a `fail` is among them. The review is deliberately not part of `all`: one dispatch carries the whole canon, so it runs once at the end of a unit of work.

**The changed-files listing.** The scope of a review (and Step 2 of `/lazy-data.check-style`) comes from the `changed-files` verb of the plugin CLI. It prints, one repository-relative path per line, the files changed against `HEAD` and the untracked files git does not ignore that carry one of the plugin's extensions, leaving out the templates install deploys. A skipped file is listed only when your `include` globs bring it back. Your `exclude` globs remove nothing else from the list, but they keep a skipped file out even when `include` matches it. Before the first commit, every file git holds in its index counts as changed. Outside a git repository, or without `git` on `PATH`, it fails with a one-line message; pass the files explicitly in that case.

**`/lazy-data.check-style`.** The guided pass for a batch of data-file edits, run before you commit. It follows seven ordered steps and reports one outcome line for each: read the canon and your overlays; identify the modified files; a manual review of what no checker can prove (one way of doing a job, nothing empty, honest names, no duplicated values, no leftover aliases, purpose comments, waiver reasons, knowledge blocks, preserved marker comments); the automated `chk-data all -q` checks per file, per directory, then project-wide; the guideline review; fixes; and a re-verify. Which review findings the pass fixes, and how many review rounds it runs, follow the rule of the session or job it runs in: every finding that rule calls for is fixed, and when fixes to review findings landed, the review runs again on the same files, as many rounds as that rule calls for. Findings that remain are listed with their file and line, and the pass never re-enters the fix loop silently. The remaining `WARN` and `INFO` findings are counted per file and put to you as a question whether they are to be fixed too; none is fixed before you answer.

## How they work together

Pick the tool by the moment:

- **After every edit or fix** — `bash ./cli/chk-data all <file> -q`. When more than three files in one directory changed, target the directory. Fix every finding the run reports, including findings that were there before your edit.
- **Before a commit, and after a cycle of fixes** — `bash ./cli/chk-data all -q` from the project root.
- **At the end of a unit of work** — `chk-data review`, then dispatch the reviewer if it exits 2, then render the findings. This is mandatory before the work is called complete.
- **When you want all of that walked for you** — run `/lazy-data.check-style`. It drives the same commands in order and adds the manual read.
- **Debugging one phase** — `chk-data dcf <path> -q` or `chk-data yml <path> -q` runs just that phase.

`chk-data all` runs `dcf`, then `yml`. The first phase that exits non-zero ends the run with its status and says so on standard error: `chk all: FAILED at <phase> — not run: <phases after it>`. The phases it names did not run, so their findings are still unknown; fix what stopped the run and run it again before calling a file clean. A setup error of a phase and a failed yamllint run exit 2; a usage error of the runner exits 1.

**What counts as clean.** The project is left clean: every finding in any file is fixed, or waived where its check allows a waiver, whether or not your change opened that file. The one exception is a data file that code writes, because a hand fix is useless there when the code rewrites the file; the work names that file and the code that writes it. At the final gate, `chk-data all -q` with no path, green means exit 0 and a `Success` summary line from every phase (or findings left only in such code-written files). `dcf` reports its findings in its summary line, never in its exit status, so read the summary lines and do not rely on the exit status alone.

Never run yamllint by hand. Its own defaults are a different rule set, it would read a project's yamllint configuration, and its findings would ignore waivers.

**Waivers.** A finding is silenced by a `waiver: <reason>` comment on the line directly above the line the finding names, in the comment syntax of the format. Within `dcf` only `duplicate-key`, `trailing-comma` and `language` can be waived; every other `dcf` check has no legitimate exception. Every yamllint finding can be waived, except the `[parse]` finding for a YAML file that cannot be read as UTF-8 text. JSON and JSON Lines have no comments, so nothing in them can be waived. The reason must make the data right as written, not explain why the fix was skipped.

**Configuration.** Both phases read the optional `[data.dcf]` table of the `project.toml` nearest to each path, so every path is checked under its own settings. It holds five keys, each optional with a default: `exclude` (globs of files neither phase reads from a directory it walks; default none, but `/lazy-data.install` writes `["tests/**", "specs/**"]` so your test fixtures and the spec catalog in the project root stay out, while a `specs` directory deeper in the tree is still checked), `include` (globs of files to check although they are skipped by default; default empty), `allowed_languages` (default English only), `max_line_length` (default 117) and `spec_link_paths` (the project's spec directories whose `.md` files a comment may not name by path; default empty, which keeps the `spec-link` check off). `/lazy-data.install` seeds the table with the defaults. A file named explicitly on the command line is still checked even when an `exclude` glob matches it, unless it is one of the skipped files below.

**Files the checks skip.** Files that programs write are skipped by default. That covers everything inside `node_modules/` or `vendor/`, and everything inside a folder whose name starts with a dot, such as `.venv/`, `.obsidian/`, `.vscode/`, `.runtime/` or `.logs/`. The two exceptions are `.claude-plugin` and `.github`, so their files are checked. Every `package-lock.json` and `.obsidian.manifest.json` is skipped too, wherever it sits. Folders above your project's root do not count. A walk over a directory passes skipped files over silently, and a check that names one stops with an error.

Your `include` globs bring a skipped file back, counted from the repository root, unless an `exclude` glob also matches it. Both lists are read from the `project.toml` outside the skipped folder, so a skipped folder never brings itself back. Nothing brings back a file git ignores or a file inside `.git/`. The review and the changed-files listing read `include` and `exclude` for skipped files too, and pass over those that stay skipped.

**An existing project and the spec catalog.** A project installed before the spec catalog joined the defaults gets the entry from a migration step that `/lazy-core.setup` applies. The step appends the catalog to your `exclude` list when the list does not name it yet: `specs/**`, or the directory your `spec.vault_root` setting names. Your other entries, comments and layout stay as they were. When the list cannot be extended in place, the step's report names the entry for you to add by hand.

**Never switch a check off to make it pass.** Adding an `exclude` entry, an extra allowed language, a raised line limit, a project yamllint configuration, a tool directive in a file, or a waiver where the data could be fixed instead needs your explicit approval for that exact change. When a check complains, fix the data. When the data is right and the check is wrong, propose a narrow waiver and ask. The reviewer flags a diff that weakens the pipeline, and `/lazy-data.check-style` never changes the `[data.dcf]` settings itself.

**A project runner.** A repository that ships its own check aggregator declares it once under the `data.check_cmd` key; every agent and skill then invokes that runner instead of the plugin wrapper, at every step including `review`. The runner is expected to accept the same verbs (`all`, `dcf`, `yml`, `review`).

## Where this fits

The `hook` block runs the `dcf` phase automatically on each file Claude edits and feeds the findings back as context; `chk-data` is the same checker you run by hand. The rules in the `discipline` block say what the canon requires; this block is what enforces it. The `agents` block holds the reviewer this block dispatches and the two writers that record `Domain(…):` and `Contract:` knowledge blocks, which a missing-block finding sends you to. The wrapper itself and the pinned yamllint are put in place by `/lazy-data.install` (the `install-and-audit` block).

## How a check run flows

### The check phases

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  chkDataAll["chk-data all"]
  runDcfPhase["Run dcf phase"]
  dcfExitCode{"dcf exit code zero?"}
  runYmlPhase["Run yml phase"]
  ymlExitCode{"yml exit code zero?"}
  allPhasesPass["Done: all phases exit zero"]
  stopAtDcf["Fail: stop, dcf exited non-zero"]
  stopAtYml["Fail: stop, yml exited non-zero"]

  chkDataAll -->|start| runDcfPhase
  runDcfPhase -->|finish| dcfExitCode
  dcfExitCode -->|zero| runYmlPhase
  dcfExitCode -->|non-zero| stopAtDcf
  runYmlPhase -->|finish| ymlExitCode
  ymlExitCode -->|zero| allPhasesPass
  ymlExitCode -->|non-zero| stopAtYml

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class chkDataAll entry
  class dcfExitCode guard
  class ymlExitCode guard
  class runDcfPhase action
  class runYmlPhase action
  class allPhasesPass success
  class stopAtDcf error
  class stopAtYml error
```

### The review phase

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  chkDataReview["chk-data review"]
  buildManifest["Build manifest"]
  dispatchReviewer["Dispatch reviewer agent"]
  reviewPending{"Review pending?"}
  renderFindings["Render findings"]
  hasFail{"Any FAIL finding?"}
  exitPending["Exit 2"]
  exitFail["Exit 1"]
  exitClean["Exit without FAIL"]

  chkDataReview -->|start| buildManifest
  buildManifest -->|manifest ready| dispatchReviewer
  dispatchReviewer -->|agent dispatched| reviewPending
  reviewPending -->|yes| exitPending
  reviewPending -->|no| renderFindings
  renderFindings -->|findings shown| hasFail
  hasFail -->|yes| exitFail
  hasFail -->|no| exitClean

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class chkDataReview entry
  class buildManifest action
  class dispatchReviewer action
  class renderFindings action
  class reviewPending guard
  class hasFail guard
  class exitPending error
  class exitFail error
  class exitClean success
```

### The check-style skill

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  identifyFiles["/lazy-data.check-style: identify changed data files"]
  filesFound{"Files found?"}
  noFilesChanged["Report no-files-changed"]
  manualReview["Manual review against the canon"]
  chkDataAll["chk-data all: dcf and yml phases"]
  chkDataReview["chk-data review: lazy-data.code-reviewer agent"]
  findingsOpen{"Any findings or FAIL?"}
  fixFindings["Fix findings in the data files"]
  reverify["Re-verify with chk-data all, re-run review if a FAIL was fixed"]
  verifiedClean{"Verified clean?"}
  reportClean["Report verified-clean"]
  reportRemaining["Report remaining issues"]

  identifyFiles -->|list changed files| filesFound
  filesFound -->|none| noFilesChanged
  filesFound -->|some| manualReview
  manualReview -->|record violations| chkDataAll
  chkDataAll -->|collect dcf and yml findings| chkDataReview
  chkDataReview -->|render findings| findingsOpen
  findingsOpen -->|none| reportClean
  findingsOpen -->|open| fixFindings
  fixFindings -->|apply edits| reverify
  reverify -->|check result| verifiedClean
  verifiedClean -->|clean| reportClean
  verifiedClean -->|issues remain| reportRemaining

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class identifyFiles entry
  class filesFound guard
  class findingsOpen guard
  class verifiedClean guard
  class manualReview action
  class chkDataAll action
  class chkDataReview action
  class fixFindings action
  class reverify action
  class noFilesChanged success
  class reportClean success
  class reportRemaining error
```
