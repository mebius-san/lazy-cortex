---
chapter_type: block
summary: The edit hook that runs the markup checker on every edited HTML, template or CSS file and tells Claude what it found, without ever blocking.
source_skills:
  - lazy-html.check-style
  - hooks.json
  - html_check_style_hook.py
  - lazy-html.check-style.sh
diagram_spec:
  anchor: "How one edit is handled"
  request: "Flow of the PostToolUse hook for one Edit or Write call: daemon gate, file kind and exclude filters, hcf run, then either silence or findings returned as context"
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: b14ef69f277190a555053e6e0fb6698d14f210a358cdc9130ae9b39de1889974
code_sha: 5adfcbac76d307ce45d4e62bb28778dbd66cbb8f04c30a9d583556552ce5565d
---

# Hook

Markup drifts quietly, so the plugin checks every file the moment Claude writes it. After each `Edit` or `Write` of an HTML page, Jinja template, fragment or stylesheet, a hook runs the style checker on that one file. If it finds something, Claude sees the findings at the start of its next turn and can fix them while the edit is still fresh. The hook never stops an edit and never changes a file.

## What's in this block

**The hook registration.** The plugin ships a hook manifest that registers a `PostToolUse` hook for the `Edit` and `Write` tools. It takes effect as soon as the plugin is enabled. There is no install step and nothing is written to your project settings. The hook has a 30-second budget, and the checker run inside it is cut off after 10 seconds, so the hook ends on its own terms before the harness would stop it.

**The launcher.** A small shell script receives the hook call and hands it to a Python script run with your project's interpreter (`LAZYCORTEX_PYTHON`, or `python3` when that is unset). The checker needs only the standard library, so the hook needs no virtual environment and no JSON tool.

**The checking script.** This script decides whether the edited file is one the plugin checks, runs the `hcf` phase of the checker on it, and returns whatever it reports. The phase covers layout, comments, naming and the CSS rules. The script is the whole of the hook's behaviour, and every path through it ends quietly without blocking the edit.

**`/lazy-html.check-style`.** The hook is the quick, automatic check. The `/lazy-html.check-style` skill is its deliberate counterpart, which you run after a batch of edits and before committing. It runs the full `chk-html` gate, which also includes the djLint phase. It adds a read of the files for what no checker can prove, and the guideline review by the `lazy-html.code-reviewer` agent. Anything the hook flagged along the way is covered again there.

## How they work together

When Claude edits a file, the hook goes through these steps in order:

1. If the project's hook allow-list (`LAZYCORTEX_HOOKS_ALLOW_LIST`) is set, as it is in daemon-run sessions, and does not name `lazy-html.check-style`, the hook exits at once and nothing runs. With the variable unset the hook runs normally.
2. Anything that is not an `Edit` or `Write`, an unreadable call, or a file that no longer exists is ignored.
3. The file must be a kind the plugin checks: its name ends in `.html`, `.htm`, `.html.j2`, `.html.jinja`, `.html.jinja2` or `.css`. Minified stylesheets are skipped, and so are files inside dependency folders, vendored code, virtual environments and an Obsidian vault's settings folder.
4. A path matched by an `exclude` glob in the `[html.hcf]` table of the nearest `project.toml` is skipped. Unlike a file you name to the checker by hand, an edited file obeys the exclusions of its project. The list that `/lazy-html.install` writes holds `specs/**`, so an edit to a mockup or other markup in the spec catalog at the project root is not checked; a `specs` directory deeper in the tree still is. A project set up before the catalog entry existed gets it from `/lazy-core.setup`.
5. The `hcf` phase runs on the file, with up to 10 seconds to finish.
6. A clean file produces no output at all. A file with findings produces one message, headed "Style violations in" followed by the file's path, then one line per finding. Claude reads it as context for its next turn.

Two situations are reported instead of passed over in silence, each as a single line of context saying that the style check of the file did not run:

- The plugin no longer carries its `hcf` checker. The line tells you to update or reinstall the plugin.
- `hcf` cannot start on the project's settings. The line names the reason, and the fix is whatever it names.

Every other trouble leaves the hook silent: a file that cannot be read or parsed (usually an edit still in progress), a checker process that fails to start, a checker that runs out of time, a session with no project directory to check against, or a plugin manifest that cannot be read. A broken check never gets in the way of an edit.

The hook runs only the `hcf` phase, not djLint and not the guideline review. A clean hook therefore does not mean the file passes everything. Before committing, run `/lazy-html.check-style`, or `bash ./cli/chk-html all -q` for the whole project.

When the hook reports findings, fix the markup rather than switching the check off. The plugin's rules treat an `exclude` entry added to silence a finding as a suppression that needs your explicit approval.

## Where this fits

The hook enforces the same canon that the `discipline` block describes and runs the same `hcf` phase that the `checkers` block documents. The `install-and-audit` block's audit checks that the hook manifest is in place. Because the hook registers with the plugin itself, it keeps working after an update with no re-install.

## How one edit is handled

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  editOrWriteCall["Edit or Write call finishes"]
  daemonGate{"Daemon gate open?"}
  fileKindFilter{"File kind matches?"}
  excludeFilter{"File excluded?"}
  runHcf["Run hcf"]
  findingsCheck{"Findings reported?"}
  staySilent["Silence, no output"]
  returnFindings["Return findings as context"]

  editOrWriteCall -->|fires PostToolUse hook| daemonGate
  daemonGate -->|open| fileKindFilter
  daemonGate -->|closed| staySilent
  fileKindFilter -->|kind matches| excludeFilter
  fileKindFilter -->|kind differs| staySilent
  excludeFilter -->|not excluded| runHcf
  excludeFilter -->|excluded| staySilent
  runHcf -->|finishes| findingsCheck
  findingsCheck -->|none| staySilent
  findingsCheck -->|some| returnFindings

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef sub fill:#2e2240,stroke:#7e63a8,color:#fff
  class editOrWriteCall entry
  class daemonGate guard
  class fileKindFilter guard
  class excludeFilter guard
  class findingsCheck guard
  class runHcf action
  class staySilent success
  class returnFindings sub
```
