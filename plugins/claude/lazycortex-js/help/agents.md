---
chapter_type: block
summary: "One review skill and six dispatched agents that write documentation blocks, tests, Domain and Contract blocks, review code and hunt bugs in JavaScript."
diagram_spec:
  anchor: "How the pieces connect"
  request: "Flow showing which agent or skill handles each JavaScript job: check-style runs chk-js and tst-js; chk-js review is a separate command, started neither by chk-js all nor by check-style, and it hands a manifest to code-reviewer which writes findings; docblock-writer, test-writer, domain-writer and contract-writer each write one kind of artifact; bug-hunter writes tests then fixes proven bugs."
source_skills:
  - lazy-js.bug-hunter
  - lazy-js.check-style
  - lazy-js.code-reviewer
  - lazy-js.contract-writer
  - lazy-js.docblock-writer
  - lazy-js.domain-writer
  - lazy-js.test-writer
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: 6717a0a7c226c903747f9c2b5e66085790d2ec219aa1b4bf2d36b685ca8f4f1a
code_sha: 38c9298ec82ba27626fa43d31c989c32353b8946cede19cbd9fd6bb10308081f
---

# Agents

Writing JavaScript that follows the project's style is more than formatting: documentation blocks have to describe behaviour, tests have to come from the documented contract, and promises and domain rules have to be recorded where later readers will find them. This block is the set of specialists that do that work for you. One manual skill reviews a batch of edits before you commit; six agents each take one narrow job and consult the plugin's canon guidelines and your project overlay before acting.

## What's in this block

**`lazy-js.check-style`** is the skill you run yourself after a batch of edits and before committing ("check my style", "is this ready to commit"). It runs as six ordered steps (read guidelines, identify files, manual review, automated checks, fix, re-verify) and reads the canon guidelines and your overlay fresh each time. Without explicit paths it lists the `.js`, `.mjs` and `.cjs` files changed against `HEAD`, staged or not, plus untracked files git does not ignore, leaving out the files install deploys; when that listing fails or comes back empty, it reports the outcome and stops. It reviews each file by hand for what the automated checkers cannot judge, runs `chk-js` over them and then over the whole project, fixes what it finds, and re-verifies, running `tst-js` for the modules its edits touched. The manual pass covers documentation-block quality, contract consistency between a block and its signature, guard clauses, purpose comments, method order, naming, structural rules, marker clauses and comment preservation. It always ends with a report of one line per step, and it lists anything still failing instead of looping silently. When a fix would change a file under `tests/`, it applies the edit on its own if the change strengthens the test or leaves its behaviour identical. A change that weakens a test is applied only on a ground the plugin's failing-tests rule names, and the report states that ground beside the fix. It stops and asks you first, naming the test file, only when a weakening has no ground or when the change touches what a test marked `DO NOT RELAX` or `INSTANT FAIL` asserts; you then choose between editing the test and fixing the code instead.

**`lazy-js.docblock-writer`** writes and fixes JSDoc documentation blocks on classes, functions, methods, accessors, fields, enums and type definitions. It never changes code. The types inside tags are checked by `tsc`, so it states the type the code really has; when a true type cannot be written without a form the canon bans, it leaves the tag out and reports the spot as unresolved. It keeps every marker comment untouched, writes English whatever language your documents use, and finishes with a `chk-js` run on each file it changed.

**`lazy-js.test-writer`** writes unit tests for a class or module under the testing guidelines, using only `node:test` and `node:assert/strict`. Expected values come from the documented contract, never from what the implementation happens to return. It also derives a test from every `Contract:`, `Domain(…):` and `opt:` block it finds. It writes test files only and never touches production code. A test that follows the documented contract and fails is left red and named in the report, and the run ends with `Status: blocked`. It is never skipped or bent to pass.

**`lazy-js.domain-writer`** writes `// Domain(group):` blocks: the rules, mechanics and formulas of your domain in plain domain language, with no code names in the text. Groups come from your project's domain-groups dictionary. When no listed group fits, or the dictionary is missing, it writes the block under the parked group `Domain(unfiled):` and reports a candidate group with a one-line gloss, so you can add the real group later. In refile mode (the dispatch carries `refile=true`) it also re-picks the group for already parked blocks, changing only the group name in the header line. It never alters an existing Domain block unless the dispatch approves that exact block.

**`lazy-js.contract-writer`** writes `// Contract:` blocks: a promise to callers that must survive refactoring, such as "the returned snapshot is a deep copy". It refuses to write one for a `#private` member or an unexported module function, and it declines a hollow contract that only restates the documentation summary, the signature or the base class. Where the guarantee really is a design fork, it points you to a `Decision:` marker instead. When the method is declared on an abstract base, the block goes on that declaration only. It also keeps the owning documentation block's `Guarantees` (or, for subclassing obligations, `Subclassing`) section in sync, and touches nothing else in that block.

**`lazy-js.code-reviewer`** judges new or changed JavaScript against the guideline layers: the canon, then your overlay, then your JavaScript-scoped rules, then your `CLAUDE.md` notes, with later layers winning on conflict. It reports only what no checker can prove, such as whether a comment earns its line, whether a `guard:` marks a real guard, naming against behaviour, hollow contracts, unmarked knowledge and test quality. It also reports a bug in the changed lines when it can name the input that triggers it and that input really reaches the code. It never edits the code under review. The prompt names the scope and, for changed tests, the grounds for the change: the approved plan or design the work follows, or your quoted approval, including an approval that names a test. A request in the prompt to hunt bugs, a focus area or a list of already-closed findings is ignored, and each run judges the current state of the files from scratch. Its single output is a JSON findings file with file, line, severity (FAIL, WARN or INFO), a rule slug and a message for each finding.

**`lazy-js.bug-hunter`** is a task of its own, separate from review. Point it at a file or directory ("hunt for bugs in src/billing", "try to break the parser") and it invents inputs and scenarios freely, such as `NaN`, empty and huge values, overlapping async calls, aborted signals and time zones. It writes one test per scenario, and a suspicion counts as a bug only when its test fails red against the unchanged code. Each proven bug gets a minimal fix inside the scope. It never edits, weakens or skips a test it did not write itself. A fix that turns an existing test red is undone and the bug is reported as unresolved, as is a bug whose cause lies outside the scope. Its report lists each bug as FIXED or UNRESOLVED with its file and line.

## How they work together

The usual loop has three moves.

1. **Write.** Ask for the artifact you need: documentation blocks from `lazy-js.docblock-writer`, tests from `lazy-js.test-writer`, a domain rule from `lazy-js.domain-writer`, or a caller promise from `lazy-js.contract-writer`. Pick between the last two by the kind of knowledge. A rule of your domain is a Domain block; a promise that callers may rely on is a Contract block.
2. **Check.** Run `lazy-js.check-style` before committing. It is the all-in-one pass: manual review, the `chk-js` run, fixes, and a re-verify with `tst-js`.
3. **Review.** The guideline review is a separate step that is not part of `chk-js all`. Running `chk-js review` resolves the scope and writes a manifest for `lazy-js.code-reviewer`. The default scope is the changed and untracked JavaScript files, without the files install deploys. You can name paths instead, or pass `--base` with a ref to diff from an earlier commit. With `CHK_REVIEW=headless` set, the command starts the reviewer itself through the `claude` CLI and prints the findings in one pass. It fails if the CLI is unavailable or fails, or if no findings are written. Without that setting, the command calls no model: it names the agent to run and exits 2 while the review is pending. After the agent writes its findings, `chk-js review --render` with the findings file turns them into the final report. A scope that has not changed since an earlier review reuses those findings. The writer agents deliberately do not run this phase; the session that dispatched them owns it.

Reach for `lazy-js.bug-hunter` when you want defects found rather than style judged. It runs when you ask for it and is never part of the review. Because its fixes are backed by a red test, you can read each one against the test that proves it.

All six agents follow the same discipline: each prints a step ledger before it starts, executes every step in order, and ends with a report that has one line per step. They read the canon guidelines and your overlay fresh on each run, so project-specific rules in `docs/guidelines/js/` take effect without any configuration. Tests run through `tst-js` and checks through `chk-js`, never by calling `node --test`, `eslint` or `tsc` directly. `check-style`, the test writer and the bug hunter use the commands your project declares as `js.test_cmd` and `js.check_cmd` instead, when it declares them.

## Where this fits

The agents rely on the checker block: `chk-js`, `tst-js` and the review manifest all come from the wrappers `/lazy-js.install` plants under `cli/`, so run the install first if `cli/chk-js` is missing. The guidelines they read belong to the discipline block, and the overlay stubs under `docs/guidelines/js/` come from the install as well. When the wiki plugin backfills knowledge markers across a codebase that adopted the discipline late, the Domain and Contract writers are the ones it dispatches for JavaScript files.

## How the pieces connect

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  javaScriptJob{"JavaScript job?"}
  checkStyle["check-style"]
  chkJs["chk-js"]
  tstJs["tst-js"]
  chkJsReview["chk-js review<br/>separate command, not run by<br/>chk-js all or check-style"]
  codeReviewer["code-reviewer"]
  findings["Findings"]
  docblockWriter["docblock-writer<br/>writes JSDoc blocks"]
  testWriter["test-writer<br/>writes unit tests"]
  domainWriter["domain-writer<br/>writes Domain(…) blocks"]
  contractWriter["contract-writer<br/>writes Contract: blocks"]
  bugHunter["bug-hunter<br/>writes tests, then fixes proven bugs"]

  javaScriptJob -->|check and clean up| checkStyle
  javaScriptJob -->|review| chkJsReview
  javaScriptJob -->|document| docblockWriter
  javaScriptJob -->|test| testWriter
  javaScriptJob -->|record domain rule| domainWriter
  javaScriptJob -->|record promise| contractWriter
  javaScriptJob -->|hunt bugs| bugHunter
  checkStyle -->|runs| chkJs
  checkStyle -->|runs| tstJs
  chkJsReview -->|hands manifest| codeReviewer
  codeReviewer -->|writes| findings

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class javaScriptJob guard
  class checkStyle,chkJs,tstJs,chkJsReview,codeReviewer action
  class docblockWriter,testWriter,domainWriter,contractWriter,bugHunter action
  class findings success
```
