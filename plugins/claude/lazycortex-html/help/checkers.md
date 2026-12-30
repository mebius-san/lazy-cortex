---
chapter_type: block
summary: "One command, chk-html, checks pages, templates, fragments and stylesheets in two phases plus a guideline review, and /lazy-html.check-style drives the whole pass."
diagram_spec:
  - anchor: "The mechanical check"
    request: "Flow of a markup check: chk-html all runs the hcf phase and then the djl phase; hcf findings never stop the run, but a phase that exits non-zero ends it, so djl does not run when hcf cannot start or cannot read or parse the one named file; findings of both phases share one format and waivers"
  - anchor: "The guideline review"
    request: "Flow of a guideline review: chk-html review is a separate step: a scope reviewed before unchanged reuses its findings, otherwise it writes a manifest and, by default, exits 2 while pending, the lazy-html.code-reviewer agent writes findings JSON, and chk-html review --render prints them and exits 1 on a FAIL; with CHK_REVIEW=headless the command starts the reviewer itself through the claude CLI and prints the findings in one pass"
source_skills:
  - lazy-html.check-style
  - chk
  - djl.py
  - hcf.py
  - html_changed_files.py
  - html_review.py
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: b8a9093c1255d9a31f6288f778b51e9ab178d7e37ca3e771a9edbe728a93b723
code_sha: 6c36a85cb1de97aaa64552c43754db24204e7fc224930eaf6aa7e7caa3c75a7c
---
# Checking markup with one command

Markup drifts quietly: the browser accepts almost anything, so nobody notices an unindented loop body, an inline style or a colour repeated in forty rules until the file is unreadable. This block is how you find out. `chk-html` is the one command that checks HTML pages, Jinja templates, template fragments and CSS, and `/lazy-html.check-style` is the guided pass that wraps it with a read of the files and a judgement review.

A page without template tags is simply a template that uses none, so there is no per-kind mode and no per-kind configuration. A page, a template, a fragment and a stylesheet are all checked by the same command, print findings in the same format and are silenced by the same waiver mechanism. The one difference is that djLint never reads a stylesheet, so CSS is judged by the `hcf` phase.

## What's in this block

**`chk-html all`** runs the two mechanical phases in sequence, `hcf` then `djl`. Findings from `hcf` never stop the run, so one run shows both phases' findings. The run ends early only when a phase exits non-zero: `hcf` does so when the one file it was given cannot be read or parsed, or when it cannot start, and `djl` does so when it leaves findings or cannot start. The command then exits with that phase's status and prints `chk all: FAILED at <phase> — not run: <phases>` on standard error. The phases named there did not run, so their findings are still unknown: fix what stopped the run and run it again before judging a file clean. A usage error of the command itself exits 1. A phase that cannot start its run exits 2, while `djl` without its pinned djLint exits 1. Pass `-q` in every automated run. Without a path it checks every file in the project that carries one of the plugin's extensions and that git does not ignore; with a path it checks that file or directory. You can also run one phase alone with `chk-html hcf` or `chk-html djl`. The `chk-html` wrapper is deployed into your project's `cli/` folder by `/lazy-html.install`; run it as `bash ./cli/chk-html ...`.

**The `hcf` phase** ships with the plugin and needs nothing installed beyond Python. It checks layout (indentation, line length, blank lines, trailing whitespace, how an opening tag wraps), comments (every block that follows a blank line starts with a purpose comment, markers carry their clause, comments do not share a line with markup, no comment holds a run of exactly two backticks, and, when your project lists its spec directories, no comment names a `.md` file under them), naming (kebab-case classes, ids and custom properties, snake_case template names, an allowed-languages check), template conventions (quote style, spacing around `=`, ordering of imports, macros and sets, named `endblock` and `endmacro`) and the CSS rules (one declaration per line, no hex or named colours outside a custom property, no `!important`, no vendor prefixes, no duplicate properties, bounded selector depth, declaration order). Each finding prints as `<path>:<line>: note: [<check>] <message>`.

**The `djl` phase** runs djLint at the version the plugin pins, under the canon's own rule set rather than djLint's defaults. It covers the structure of HTML and template tags, attribute rules and the accessibility floor. It finds djLint on `PATH` at the pinned version first, then through `uvx`. With neither, it stops with one line naming the pinned version, so a missing tool never passes silently. `/lazy-html.install` installs the pinned djLint with `uv` when it is available. Never run djLint by hand: its defaults are a different rule set and its findings would ignore your waivers.

**`chk-html review`** is the third phase and is deliberately not part of `all`. It judges what depends on meaning: whether a purpose comment states a purpose, whether a name says what an element is rather than how it looks, whether repeated markup should be one macro, whether a stylesheet goes from the general to the specific, whether a waiver's reason holds. It collects the scope (the paths you give, otherwise the files changed against `HEAD` plus untracked ones; `--base <ref>` diffs against a ref you name instead, which is how a multi-commit unit of work is reviewed whole), gathers every guideline layer that applies, writes a manifest under `.runtime/lazy-html/review/`, names the `lazy-html.code-reviewer` agent to dispatch, and exits 2 while the review is pending. On this default path the command calls no model. With `CHK_REVIEW=headless` set in the environment, it starts the reviewer itself through the `claude` CLI, prints the findings in one pass and exits 1 when a `FAIL` is among them; it also exits 1 when that CLI is missing or fails, or no findings file appears. A scope whose files and guidelines are unchanged since an earlier review reuses those findings instead of asking again. On the default path, `chk-html review --render <findings.json>` then prints what the agent wrote, with a severity of `FAIL`, `WARN` or `INFO`, and exits 1 when a `FAIL` is among them. A review with nothing in scope, or one decided with no `FAIL`, exits 0. A bare `.` counts as no path, so `chk-html review` and `chk-html review .` both review the diff. `--render` takes the findings file alone; combining it with a path or `--base` is a usage error (exit 2).

**The changed-files listing** is the plugin's `changed-files` verb. It prints the changed and untracked files that carry one of the plugin's extensions, one repo-relative path per line, relative to `HEAD`. Deleted files, minified stylesheets, dependency and vendor folders and the templates `/lazy-html.install` deploys into your project are left out. Your project's `exclude` list is not applied here: an excluded file that changed is listed, and `/lazy-html.check-style` checks and reviews it. That skill uses the listing to find its scope when you name no files; the listing needs a git repository.

**`/lazy-html.check-style`** is the guided pass you run after a batch of markup edits and before committing. It works through seven steps and reports one outcome line per step: read the canon and your project overlays; identify the modified files; review them manually for what no checker can prove (purpose comments, names, repeated structure, values that deserve a custom property, waiver reasons, knowledge blocks, preserved markers); run `chk-html all` on the files and then on the whole project; run the guideline review; fix what remains; re-verify. Findings are fixed in the markup, never by switching a check off or narrowing one. Code inside a `<script>` element is left as it is. When a `Contract:` or `Domain(…):` block is missing, the pass dispatches `lazy-html.contract-writer` or `lazy-html.domain-writer` to write it instead of writing it by hand.

## How they work together

Day to day you rarely type the phases yourself. The edit hook, covered in its own block, runs the `hcf` phase on each file Claude edits and feeds findings back as context. When you want the full picture, run `bash ./cli/chk-html all <file> -q` on one file, or on the directory when more than three files in it changed, and `bash ./cli/chk-html all -q` for the whole project before you commit. A file you touched leaves the loop clean as a whole, including findings that were there before your edit.

A green `chk-html all` proves form only. Reach for `/lazy-html.check-style` when you want the judged rules covered too: it adds the manual read and the review phase, dispatches `lazy-html.code-reviewer` for you when the review is pending, and carries back into the fix step every finding that the rule of your session or job calls to fix. That same rule decides how many review rounds run: after fixes land, the review runs again on the same files for as many rounds as the rule calls for. Findings the rule does not call to fix are not fixed on their own: the report counts them per file as `WARN` and `INFO` and asks you whether to fix those too, and none is touched before you answer.

If the review is pending and the agent cannot be dispatched where you are working, the pass asks you what to do. You can leave the manifest for a session that can dispatch it, or skip the review for this run; a pending review is never passed over silently.

When a check complains, fix the markup. Where the markup is right as written and the check is not, write a `waiver: <reason>` comment on the line directly above the offending line, in the comment syntax the place calls for. The reason must be real; an empty one silences nothing. Checks the canon marks as not waivable (indentation, line length, blank lines, tag wrapping, purpose comments, element closing and the tool-directive check, among others) ignore waivers. The text `djlint:off` is itself a finding.

## Common adjustments

Both phases read the optional `[html.hcf]` table of the `project.toml` nearest to each path, so every path is checked under its own settings. It holds four keys, each optional with a default: `exclude` (path globs neither phase reads; default none, but `/lazy-html.install` writes `["specs/**"]` so the spec catalog in the project root stays out, while a `specs` directory deeper in the tree is still checked), `allowed_languages` (default English only), `max_line_length` (default 117) and `spec_link_paths` (the project's spec directories, such as `docs/specs/`; default none, which turns the `spec-link` check off). With `spec_link_paths` set, `hcf` reports every path to a `.md` file under one of those directories that appears in a comment, one finding per path; the `<path>#D-NNN` token on the line of a `Decision:` marker passes, and a mention of a spec in words without a path is left to the review phase. The `comment-markup` check, which reports a run of exactly two backticks in a comment, needs no setting. Neither check honours waivers. Files in `node_modules/`, `.venv/`, `vendor/` and `.obsidian/`, and `*.min.css`, are never checked. A run over a directory also skips git-ignored files. A file you name explicitly is checked even when an exclude glob matches it. Treat these keys as a last resort: adding an exclude, allowing another language, raising the line limit or taking a spec directory out of `spec_link_paths` weakens the pipeline, and the canon requires your explicit approval for that exact change. The review flags a diff that does it quietly.

A project installed before the spec catalog joined the defaults gets the entry from a migration step that `/lazy-core.setup` applies. The step appends the catalog to your `exclude` list when the list does not name it yet: `specs/**`, or the directory your `spec.vault_root` setting names. Your other entries, comments and layout stay as they were. When the list cannot be extended in place, the step's report names the entry for you to add by hand.

To review a whole unit of work that spans several commits, pass `--base <ref>` naming the commit the work started from. To review specific files or a directory rather than the diff, name them: `chk-html review <path>`.

## Where this fits

The rules that define what these checks enforce are in the discipline block, the edit hook that runs `hcf` automatically is in the hook block, and the reviewer agent and the knowledge-block writers are in the agents block. `/lazy-html.install` deploys the wrapper and the pinned djLint; `/lazy-html.audit` verifies both are in place.

## How a check run flows

### The mechanical check

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  runChkHtmlAll["chk-html all"]
  runHcfPhase["hcf phase"]
  hcfExitsNonZero{"hcf phase exits non-zero?"}
  runDjlPhase["djl phase"]
  runEnds["Run ends, djl does not run"]
  sharedFindings["Findings in one format, with waivers"]

  runChkHtmlAll -->|runs| runHcfPhase
  runHcfPhase -->|exits| hcfExitsNonZero
  hcfExitsNonZero -->|yes: cannot start, or cannot read or parse the one named file| runEnds
  hcfExitsNonZero -->|no: findings never stop the run| runDjlPhase
  runHcfPhase -->|reports| sharedFindings
  runDjlPhase -->|reports| sharedFindings

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px

  class runChkHtmlAll entry
  class hcfExitsNonZero guard
  class runHcfPhase,runDjlPhase action
  class sharedFindings success
  class runEnds error
```

### The guideline review

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  runReview["chk-html review"]
  scopeUnchanged{"Scope reviewed before unchanged?"}
  reuseFindings["Reuse its findings"]
  headlessMode{"CHK_REVIEW=headless?"}
  runHeadless["Start the reviewer through the claude CLI and print the findings in one pass"]
  writeManifest["Write a manifest"]
  exitPending["Exit 2 while pending"]
  codeReviewer["lazy-html.code-reviewer writes findings JSON"]
  renderFindings["chk-html review --render prints findings"]
  failFound{"Any FAIL?"}
  exitFail["Exit 1"]
  renderPassed["No FAIL exit"]

  runReview -->|check scope| scopeUnchanged
  scopeUnchanged -->|yes| reuseFindings
  scopeUnchanged -->|no| headlessMode
  headlessMode -->|yes| runHeadless
  headlessMode -->|no, by default| writeManifest
  writeManifest -->|report pending| exitPending
  exitPending -->|dispatch reviewer| codeReviewer
  codeReviewer -->|render| renderFindings
  renderFindings -->|check severity| failFound
  failFound -->|yes| exitFail
  failFound -->|no| renderPassed

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px

  class runReview entry
  class scopeUnchanged,headlessMode,failFound guard
  class reuseFindings,runHeadless,writeManifest,exitPending,codeReviewer,renderFindings action
  class renderPassed success
  class exitFail error
```

