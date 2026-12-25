---
chapter_type: block
summary: "The PostToolUse hook that checks the format of every JavaScript file Claude edits and shows violations to the next turn inline."
diagram_spec:
  anchor: "How one edit flows through the hook"
  request: "Decision-tree of one Edit or Write tool call through the check-style hook: not a JavaScript file or no project means silent exit; file gone means silent exit; node missing or older than 24 or format checker missing means one context line saying the check did not run; checker fails to parse or times out means silent exit; checker prints violations means they are returned as additional context; clean or excluded file means silent exit."
source_skills:
  - lazy-js.check-style.sh
  - hooks.json
last_regen: 2026-12-25
source_sha: 66a521c0084cf75317c2ba71834294c340455cfd
surface_sha: 7c9b03ee3bf11c79748ef2debe17686de518422dbe7ffcc7103e95fe19d7b11d
---
# Hook: format feedback on every JavaScript edit

When Claude edits JavaScript, the first time it learns about a style slip should be seconds after the edit, not at the end of the task when the whole gate runs. This block is the PostToolUse hook that closes that gap. Every time Claude writes or edits a `.js`, `.mjs` or `.cjs` file, the plugin runs its format checker on that one file and hands any violations back to Claude as extra context, so the next turn sees them next to the edit that caused them.

The hook is advisory. It never blocks an edit, never changes a file and never touches the git index.

## What's in this block

**The hook manifest (`hooks.json`).** Declares one PostToolUse hook that fires on `Edit` and `Write` tool calls, with a 30-second ceiling. It registers itself when the plugin is enabled. There is no install step for it, `/lazy-js.install` does not write it, and nothing is added to your `settings.json`. Disable the plugin and the hook is gone with it.

**The hook script (`lazy-js.check-style.sh`).** The command the manifest runs. It narrows the call to JavaScript files, runs the plugin's format checker (`jscf`) on the touched file from your project root, and returns what it finds. The format checker covers blank lines, separators, comments and markers, naming, magic literals and line length: the same first step of the `chk-js all` gate, applied to one file right after the edit. The checker needs only Node, not `node_modules`, so the hook works in a repo whose dependencies are not installed yet.

## How they work together

On every edit Claude makes, the hook decides one of the outcomes below. Only the first two produce visible output.

- **The file has violations.** The hook returns a message that starts `Style violations in <file>:` followed by each violation line, the file named relative to your project. Claude reads it as additional context on its next turn and fixes the file without you asking.
- **The check could not run.** If `node` is missing, or older than Node 24, the hook returns one line saying the style check of that file did not run and that Node.js 24 or newer is needed. If the plugin's format checker file is missing, the line says to update or reinstall the plugin. These are the only cases where the hook tells you something went wrong.
- **Everything else is silent.** A clean file, a file under a path the project excludes, a tool call that is not an edit of a JavaScript file, a file that is already gone, a file that does not parse (usually an edit in progress), a checker that fails to start or runs out of time: the hook prints nothing and exits successfully.

Exclusions are honored. Paths the project lists as excluded for the format checker, and `node_modules`, are skipped, so the hook agrees with what `chk-js all` would report for the same file. To change that list, use the plugin's install and audit flow rather than editing the project config by hand; see the `install-and-audit` block.

The hook is the fast inner loop, not the gate. It checks format only, one file at a time. Types, lint and the guideline review stay with `chk-js` (see the `checkers` block), and a green hook is not a substitute for `chk-js all -q` before you commit. `/lazy-js.check-style` is the manual, fuller pass: it reviews a change against the guidelines and re-runs the gate.

Inside a daemon-run job that restricts which hooks may run, the hook runs only if it is named `lazy-js.check-style`; otherwise it exits at once without calling `git` or `node`. In an ordinary interactive session no such restriction exists and the hook always runs.

## Where this fits

The hook is the first of three layers that enforce the same discipline. The path-scoped rules in the `discipline` block tell Claude how to write before it writes; this hook reports slips immediately after each edit; `chk-js all` and `tst-js` verify the whole change at the end. The three share one format checker, so a violation the hook reports is the same one the gate would report later.

## How one edit flows through the hook

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  isJsInProject{"JavaScript file inside a project?"}
  fileExists{"File still exists?"}
  toolchainReady{"Node 24 or newer and format checker present?"}
  checkerCompletes{"Checker parses and finishes in time?"}
  hasViolations{"Checker prints violations?"}

  silentNotJs["Silent exit, not a JavaScript file or no project"]
  silentFileGone["Silent exit, file gone"]
  contextNotRun["One context line, check did not run"]
  silentCheckerFailed["Silent exit, checker failed to parse or timed out"]
  violationsReturned["Violations returned as additional context"]
  silentCleanOrExcluded["Silent exit, clean or excluded file"]

  isJsInProject -->|no| silentNotJs
  isJsInProject -->|yes| fileExists
  fileExists -->|no| silentFileGone
  fileExists -->|yes| toolchainReady
  toolchainReady -->|no| contextNotRun
  toolchainReady -->|yes| checkerCompletes
  checkerCompletes -->|no| silentCheckerFailed
  checkerCompletes -->|yes| hasViolations
  hasViolations -->|yes| violationsReturned
  hasViolations -->|no| silentCleanOrExcluded

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px

  class isJsInProject guard
  class fileExists guard
  class toolchainReady guard
  class checkerCompletes guard
  class hasViolations guard
  class silentNotJs success
  class silentFileGone success
  class silentCheckerFailed success
  class violationsReturned success
  class silentCleanOrExcluded success
  class contextNotRun error
```
