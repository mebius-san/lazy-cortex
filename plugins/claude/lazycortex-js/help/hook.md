---
chapter_type: block
summary: "The PostToolUse hook that checks the format of the JavaScript files Claude edits and shows violations to the next turn inline."
diagram_spec:
  anchor: "How one edit flows through the hook"
  request: "Decision-tree of one Edit or Write tool call through the check-style hook: not a JavaScript file, or no project directory can be determined, means silent exit, while a JavaScript file outside the project is still checked, so the first decision is about the file type and a known project directory and never about the file lying inside the project; file gone means silent exit; node missing or older than 24 or format checker missing means one context line saying the check did not run; checker fails to parse or times out means silent exit; checker prints violations means they are returned as additional context; clean or excluded file means silent exit."
source_skills:
  - lazy-js.check-style.sh
  - hooks.json
last_regen: 2026-12-30
source_sha: a5adc623ddf1618075224da9a3af5f400e84447e
surface_sha: 7c9b03ee3bf11c79748ef2debe17686de518422dbe7ffcc7103e95fe19d7b11d
code_sha: 9e814981dfc10d42384a81ffc98193a673122078d2571b9cbd7c0d0d2e178e95
---
# Hook: format feedback on every JavaScript edit

When Claude edits JavaScript, the first time it learns about a style slip should be seconds after the edit, not at the end of the task when the whole gate runs. This block is the PostToolUse hook that closes that gap. Every time Claude writes or edits a `.js`, `.mjs` or `.cjs` file, the plugin runs its format checker on that one file and hands any violations back to Claude as extra context, so the next turn sees them next to the edit that caused them.

The hook is advisory. It never blocks an edit, never changes a file and never touches the git index.

## What's in this block

**The hook manifest (`hooks.json`).** Declares one PostToolUse hook that fires on `Edit` and `Write` tool calls, with a 30-second ceiling. It registers itself when the plugin is enabled. There is no install step for it, `/lazy-js.install` does not write it, and nothing is added to your `settings.json`. Disable the plugin and the hook is gone with it.

**The hook script (`lazy-js.check-style.sh`).** The command the manifest runs. It narrows the call to JavaScript files, runs the plugin's format checker (`jscf`) on the touched file from your project root, and returns what it finds. It is the same checker that forms the first phase of the `chk-js all` gate, applied to one file right after the edit. The checker needs only Node, not `node_modules`, so the hook works in a repo whose dependencies are not installed yet.

What it reports covers these areas:

1. Layout: indentation, blank lines, separators, braces, call and signature shape, and line length.
2. Comments and knowledge markers, including `Contract:` and `Domain(…)` blocks.
3. Documentation blocks: whether JSDoc is present where it is required, and what it says.
4. Import blocks and type-only imports.
5. Naming, including file and directory names, and magic literals.
6. Code design rules such as module and class structure, parameter design, banned types, suppressions, silent `catch` blocks and test-file conventions.

Your project's `jscf` settings can switch some of these off, and they apply to the hook too.

## How they work together

On every edit Claude makes, the hook decides one of the outcomes below. Only the first two produce visible output.

- **The file has violations.** The hook returns a message that starts `Style violations in <file>:` followed by each violation line, the file named relative to your project. A JavaScript file outside the project is checked too, and is named by its absolute path. Claude reads it as additional context on its next turn and fixes the file without you asking.
- **The check could not run.** If `node` is missing, or older than Node 24, the hook returns one line saying the style check of that file did not run and that Node.js 24 or newer is needed. If the plugin's format checker file is missing, the line says to update or reinstall the plugin. These are the only cases where the hook tells you something went wrong.
- **Everything else is silent.** A clean file, a file under a path the project excludes, a tool call that is not an edit of a JavaScript file, a file that is already gone, a call for which no project directory can be determined, a file that does not parse (usually an edit in progress), a checker that fails to start or runs out of time: the hook prints nothing and exits successfully.

Exclusions are honored. The hook skips `node_modules` and the paths your project lists as excluded for the format checker. To change that list, use the plugin's install and audit flow rather than editing the project config by hand; see the `install-and-audit` block.

The hook and the gate do not always look at the same files:

1. A gitignored file is checked by the hook when Claude edits it, because the hook names the file. `chk-js all` run on a directory lists only the files git knows there, so it never reports that file, unless the directory you name is itself ignored as a whole.
2. A file under an excluded path stays silent in the hook. `chk-js all` still checks it when you name that file or its excluded directory on the command line. The seeded exclude list includes `tests`, so run the gate on your test directory to have test files checked.

The hook is the fast inner loop, not the gate. It checks format only, one file at a time. Types, lint and the guideline review stay with `chk-js` (see the `checkers` block), and a green hook is not a substitute for `chk-js all -q` before you commit. `/lazy-js.check-style` is the manual, fuller pass: it reviews a change against the guidelines and re-runs the gate.

Inside a daemon-run job that restricts which hooks may run, the hook runs only if it is named `lazy-js.check-style`; otherwise it exits at once without calling `git` or `node`. In an ordinary interactive session no such restriction exists and the hook always runs.

## Where this fits

The hook is the first of three layers that enforce the same discipline. The path-scoped rules in the `discipline` block tell Claude how to write before it writes; this hook reports slips immediately after each edit; `chk-js all` and `tst-js` verify the change at the end. The hook and the gate share one format checker and its project settings. They can differ in which files they look at, as described above.

## How one edit flows through the hook

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  toolCall["One Edit or Write tool call"]
  checkScope{"JavaScript file and project directory known?"}
  checkFileExists{"File still exists?"}
  checkToolchain{"Node 24 or newer and format checker present?"}
  checkerResult{"Checker result?"}
  silentExit["Silent exit"]
  notRunContext["One context line: the check did not run"]
  returnViolations["Return violations as additional context"]

  toolCall -->|enter check-style hook| checkScope
  checkScope -->|no| silentExit
  checkScope -->|yes, inside or outside project| checkFileExists
  checkFileExists -->|file gone| silentExit
  checkFileExists -->|yes| checkToolchain
  checkToolchain -->|node missing, node older than 24, or checker missing| notRunContext
  checkToolchain -->|yes, run checker| checkerResult
  checkerResult -->|fails to parse or times out| silentExit
  checkerResult -->|prints violations| returnViolations
  checkerResult -->|clean or excluded file| silentExit

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px

  class toolCall entry
  class checkScope,checkFileExists,checkToolchain,checkerResult guard
  class returnViolations action
  class silentExit success
  class notRunContext error
```
