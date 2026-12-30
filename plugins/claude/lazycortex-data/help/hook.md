---
chapter_type: block
summary: "A hook that runs the dcf style check on every YAML, JSON or TOML file Claude edits and hands the findings back, without ever blocking the edit."
diagram_spec:
  anchor: "How a single edit is handled"
  request: "Decision flow of the PostToolUse hook: an Edit or Write call arrives; stop silently if the daemon allow-list omits the hook, the file is gone, the file is not a data kind, or an exclude glob matches; otherwise run dcf with a time limit; a clean file prints nothing, findings become context for the next turn, a missing checker or unusable settings becomes a one-line notice, an unreadable file or a timeout ends silently. The edit is never blocked."
source_skills:
  - lazy-data.check-style.sh
  - hooks.json
  - data_check_style_hook.py
last_regen: 2026-12-30
source_sha: 1379ad65deead12bd389ffe17c89caefc95e5c19
surface_sha: 096ad88d549294ba1d08c6b59526cdb9059b9da3a5ce5444df067f8fd88554e5
code_sha: ccc5adba81c910f2d56c81239043d0fef0cf31bb747999f38c1076dcb5fc2338
---

# Style check on every edit

A data file that Claude has just rewritten is the cheapest moment to catch a duplicate key, a mis-indented block or a comment glued to the wrong value. This block is the hook that does it for you: after every `Edit` or `Write` on a data file, the style checker runs on that one file and anything it finds reaches Claude as context for its next turn. You do not run anything and you are never interrupted.

## What's in this block

**`hooks/hooks.json`** registers the hook with Claude Code. It declares one `PostToolUse` entry with the matcher `Edit|Write` and a 30-second limit. Because the manifest ships inside the plugin, the hook is active as soon as the plugin is enabled. There is no install step and nothing is written to your `settings.json`.

**`hooks/lazy-data.check-style.sh`** is the thin entry point the manifest runs. Its one job of its own is the daemon gate: when the environment variable `LAZYCORTEX_HOOKS_ALLOW_LIST` is set and does not name `lazy-data.check-style`, it exits at once, before anything else starts. With the variable unset, the hook runs as described below. After the gate it hands the hook payload to the Python body under the plugin interpreter, so the hook needs no JSON tool and no virtual environment.

**`bin/data_check_style_hook.py`** decides what to do with the edit. It reads which file was written and finds the project: the directory named by `CLAUDE_PROJECT_DIR`, or, when that is not set, the root of the checkout the session works in. With no project directory at all, the hook does nothing. It then checks that the file is one the plugin reads: its name ends in `.yaml`, `.yml`, `.json`, `.webmanifest`, `.jsonc`, `.json5`, `.jsonl` or `.toml`, and it is not a file that programs write. Those are the files inside `node_modules`, `vendor` or a folder whose name starts with a dot (such as `.venv`, `.obsidian` or `.claude`), plus `package-lock.json` and `.obsidian.manifest.json`. The `.claude-plugin` and `.github` folders are the exception, and their files are checked. A file reached through a link is judged by the file the link resolves to. For a file that qualifies, it runs the `dcf` phase of the checker on it and passes the findings back to Claude, reported with paths relative to the project.

## How they work together

When Claude edits a data file, the manifest fires the shim, the shim passes the gate, and the Python body runs `dcf` on that single file. Three outcomes are possible:

- **Clean file.** Nothing is printed and the turn carries on untouched.
- **Findings.** Each finding is returned under a heading naming the file ("Style violations in ..."), so Claude sees them as context for its next turn and can fix them without you asking. These are the same finding lines `chk-data` prints.
- **The check could not run.** If the plugin is missing its checker, or the checker cannot start on the project's settings, Claude gets a single line saying the style check of that file did not run and why, so a silent gap does not pass for a clean file.

The hook never blocks an edit and never changes a file or the git index. A file that is gone, a file the checker cannot read or parse (an edit that is still in progress), a checker that fails to start as a process, and a checker that runs out of time all end quietly with no output. The checker itself is limited to 10 seconds, which keeps the hook inside the 30-second limit of the manifest.

To bring one of the skipped files into the check, name it in the `include` globs of the `[data.dcf]` table in `project.toml`. An `exclude` glob that matches the same path still wins, and a file git ignores stays skipped.

To keep a path out of the on-edit check, use the `exclude` globs in the `[data.dcf]` table of the nearest `project.toml`; the hook honours them. This differs from naming a file to `chk-data` by hand: a file you name explicitly is still checked, while an edit under an excluded path is checked by nothing. The `[data.dcf]` table is added by `/lazy-data.install`, and `/lazy-data.audit` verifies the hook manifest. The list that install writes holds `tests/**` and `specs/**`, so an edit to a test fixture, or to a mockup or data sample in the spec catalog at the project root, is not checked; a `specs` directory deeper in the tree still is. A project set up before the catalog entry existed gets it from `/lazy-core.setup`.

The hook runs only the `dcf` phase: parsing of the JSON family and TOML, duplicate keys, layout and comments. The `yml` phase (yamllint) and the guideline review are not part of it. For those, run `chk-data all -q` or `/lazy-data.check-style`, described in the checkers block.

## Where this fits

The hook is the automatic edge of the checkers block: it applies the same `dcf` phase and the same finding format to each edit as it happens, while `chk-data` and `/lazy-data.check-style` cover whole-project runs on demand. The rules the findings come from are the ones described in the discipline block, and install and audit wire up and verify the `[data.dcf]` settings and the hook manifest.

## How a single edit is handled

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  editOrWriteArrives["Edit or Write call arrives"]
  allowListHasHook{"Hook in daemon allow-list?"}
  fileExists{"File still exists?"}
  isDataKind{"File is a data kind?"}
  excludeGlobMatches{"Exclude glob matches?"}
  runDcf["Run dcf with time limit"]
  dcfOutcome{"dcf outcome?"}
  stopSilently["Stop silently, edit never blocked"]
  findingsContext["Findings become context for next turn"]
  oneLineNotice["One-line notice"]

  editOrWriteArrives -->|PostToolUse fires| allowListHasHook
  allowListHasHook -->|listed| fileExists
  allowListHasHook -->|omitted| stopSilently
  fileExists -->|present| isDataKind
  fileExists -->|gone| stopSilently
  isDataKind -->|data kind| excludeGlobMatches
  isDataKind -->|other kind| stopSilently
  excludeGlobMatches -->|no match| runDcf
  excludeGlobMatches -->|match| stopSilently
  runDcf -->|dcf returns| dcfOutcome
  dcfOutcome -->|clean file| stopSilently
  dcfOutcome -->|findings| findingsContext
  dcfOutcome -->|missing checker or unusable settings| oneLineNotice
  dcfOutcome -->|unreadable file or timeout| stopSilently

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef sub fill:#2e2240,stroke:#7e63a8,color:#fff
  class editOrWriteArrives entry
  class allowListHasHook guard
  class fileExists guard
  class isDataKind guard
  class excludeGlobMatches guard
  class dcfOutcome guard
  class runDcf action
  class findingsContext action
  class oneLineNotice sub
  class stopSilently success
```
