---
chapter_type: walkthrough
summary: "Install lazycortex-html, run the whole-project markup check once, then bring one file clean with the guided check-style pass."
diagram_spec:
  anchor: "The install-and-first-check path"
  request: "Linear path of the first markup check: /lazy-html.install deploys the rules, the chk-html wrapper, the overlay stubs, the file templates and the pinned djLint; chk-html all -q checks the whole project and prints findings or exits 0; /lazy-html.check-style on one file runs the manual read, chk-html all, the guideline review by the lazy-html.code-reviewer agent, the fixes and a re-verify, ending with a clean file"
source_skills:
  - lazy-html.install
  - chk
  - lazy-html.check-style
  - lazy-html.check-style.sh
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: 9af5d3899c9a87442521c01d831bb57cf5db1a6a3edfe4c6070d7527221273a0
code_sha: 40aaa8806fb15c64c830d50ea2e2f21d7623efb6a2ff1fe5499427c361a13bd9
---
# Install the markup checker and run your first check

You have a project with HTML pages, Jinja templates, template fragments or stylesheets, and you want to know what the markup canon says about them. This walkthrough takes you from a project with nothing installed to a first full report, then brings one file clean. Three things do the work: `/lazy-html.install` sets the project up, `chk-html all -q` reports on everything, and `/lazy-html.check-style` fixes markup with the checker and a judgement review working together.

## Outcome

- The canon's rules are loaded whenever Claude touches a page, template or stylesheet in the project.
- `chk-html` runs from the project (`bash ./cli/chk-html`) and from any directory below it, if `~/.local/bin` is on your `PATH`.
- The checker's settings table `[html.hcf]` exists in the project's `project.toml`.
- You have seen every finding in the project's existing markup, grouped by file.
- One file of your choice passes the mechanical checks and the guideline review.
- Edits Claude makes from now on are checked as they happen.

## What you need

- Claude Code with `lazycortex-core` installed and enabled, and `lazycortex-html` enabled in the project.
- Python 3.12 or newer.
- A git repository. The review phase and the changed-files listing read the changed files from git.
- Optional but recommended: `uv` on your `PATH`. The `djl` phase of the checker needs djLint at the version the plugin pins, and the install fetches that version with `uv`. Without `uv` the `hcf` phase still works.

## The journey

### 1. Run the install

Run `/lazy-html.install` in the project. It asks you nothing and is safe to re-run. It works through nine steps and prints one outcome line for each:

1. Mirrors the plugin's two rules (`lazy-html.style` and `lazy-html.comments`) into `.claude/rules/`.
2. Deploys the `chk-html` wrapper into `cli/`, with the copy of the plugin locator it runs.
3. Installs the `~/.local/bin/chk-html` launcher, which finds the nearest `cli/chk-html` above your current directory.
4. Writes the overlay stubs `markup_guidelines.md` and `css_guidelines.md` under `docs/guidelines/html/`, only where they are absent. Anything already there is yours and stays as it is.
5. Syncs the file templates (page, Jinja template, fragment, stylesheet) into `.claude/templates/html/` and registers them, so a new file starts from the canon's skeleton.
6. Installs the pinned djLint with `uv tool install` when it is not on `PATH`. In protected mode it only reports.
7. Seeds the model tiers of the plugin's agents.
8. Registers the code reviewer as the expert `html.code-reviewer`.
9. Creates `project.toml` when it is absent and adds the keys of the `[html.hcf]` table that are missing, with the shipped values. A value already there, every other table and every comment stay as they are.

Check the report before you move on. Every step should carry an outcome word such as `installed`, `unchanged` or `refreshed`. Four outcomes are warnings, not failures:

- `path-warning` on step 3 means `~/.local/bin` is not on your `PATH`. Add it to your shell profile when convenient. `bash ./cli/chk-html` works in the meantime.
- `djlint-via-uvx` on step 6 means the directory `uv` installs tools into is not on `PATH`. Add the directory that `uv tool dir --bin` prints and re-run the install. The checker runs djLint through `uvx` in the meantime.
- `djlint-missing` on step 6 means neither a pinned djLint nor `uv` is available. Install `uv` and re-run. The `hcf` phase works without djLint.
- `project-manual-edit` on step 9 means `project.toml` does not parse, or defines `html` or `html.hcf` in a form a key cannot be added to. The install wrote nothing and names the edit to make; make it and re-run.

If a step reports `failed`, fix the reason it names (usually a file that is not writable, or a settings file that is not valid JSON) and run `/lazy-html.install` again.

Verification gate: `bash ./cli/chk-html all -q` should now start rather than say that the file does not exist. If it says the file does not exist, step 2 did not complete. Re-run the install.

### 2. See what the canon says about your existing markup

Run:

```
bash ./cli/chk-html all -q
```

With no path, it checks the files in the project that carry one of the plugin's extensions and that git does not ignore. It always skips dependency folders (`node_modules`), vendored code (`vendor`), virtual environments (`.venv`), the Obsidian settings folder (`.obsidian`) and minified stylesheets (`*.min.css`). It runs two phases in order: the `hcf` phase (layout, comments, naming, template conventions, CSS rules) and then the `djl` phase (djLint under the canon's rule set). Each finding prints as `<path>:<line>: note: [<check>] <message>`, and each phase ends with a summary line: `Success: no issues found in <N> files` when it is clean, or a count of findings and files when it is not.

The project's spec catalog stays out of this report. The `exclude` list that install writes into `[html.hcf]` of `project.toml` is `["specs/**"]`, so neither phase reads the spec catalog in the project root, with its mockups and data samples. A `specs` directory deeper in the tree is still checked, and so is any file you name on the command line. If your table already had its own `exclude` list, install leaves it as it was.

Read the result by the summary lines first and the exit code second:

- On a whole-project run, the `hcf` phase never changes the exit code because of findings. Its summary line is the signal, so read it even when the run exits 0.
- The `djl` phase exits 1 when findings are left.
- `chk all: FAILED at hcf — not run: djl` on standard error means `hcf` stopped the run. The `djl` findings are still unknown, so fix what stopped `hcf` and run the command again.
- `chk all: FAILED at djl` means `djl` ended with a non-zero status, and there is no later phase to name. It appears when `djl` merely has findings, which its summary line counts. It also appears when `djl` could not run; then an error line on standard error says why. If that line says the pinned djLint is not available, run `/lazy-html.install` again.

Both summary lines clean means nothing is left to fix; skip to step 4. A long list on a project that never had a markup check is normal. Pick one file to start with, ideally one you are changing anyway.

### 3. Bring one file clean

Run `/lazy-html.check-style` with the path of that file. With no path, it takes the files changed against `HEAD` plus untracked ones.

The path sets what is read and reviewed, but not everything that gets fixed. The pass also runs the mechanical check on the whole project and fixes what it reports, in other files too. On a project with a long list from step 2, expect changes well beyond your file. Commit your own work first, so you can read the pass's changes as a separate diff.

The pass prints a ledger of seven steps and reports one outcome per step:

1. Reads the canon from the plugin and your overlays from `docs/guidelines/html/`. An overlay overrides the canon where they conflict.
2. Identifies the files to review.
3. Reads each file for what no checker can prove: whether purpose comments state a purpose, whether names say what an element is rather than how it looks, whether repeated markup should be one macro or one included fragment, whether values used by several rules deserve a custom property, whether waiver reasons hold.
4. Runs `bash ./cli/chk-html all <file> -q`, then the whole project.
5. Runs the guideline review. It collects the scope, dispatches the `lazy-html.code-reviewer` agent, and renders the findings it wrote. The agent only reports; it never edits your files.
6. Fixes what remains, one targeted edit per issue. This covers the manual read's issues, the mechanical findings from your file and from the rest of the project, and the review's `FAIL` findings.
7. Re-verifies on the fixed files and then on the whole project. When review findings were fixed, the review runs again on the same files, for as many rounds as the rule of your session or job calls for.

Three things to expect along the way:

- Findings are fixed in the markup. A `waiver: <reason>` comment is written only when the markup is right as written, and the reason says why. No check is switched off and no setting is changed to make a finding go away.
- If the reviewer agent cannot be dispatched in your session, the pass asks you what to do. You can leave the review pending for a session that can dispatch it, or skip it for this run. It is never passed over silently.
- Which review findings get fixed is decided by the rule of your session or job. The findings it does not call for are not fixed on their own: the report counts the remaining `WARN` and `INFO` findings per file and asks whether you want those fixed too. Nothing happens to them until you answer.

If a missing `Domain(...)` or `Contract:` block is the finding, the pass asks the matching writer agent to write it instead of editing it in by hand.

Verification gate: the step 7 line of the report reads `verified-clean`. If it reads `<N>-issues-remain`, the report lists what is left with its file and line. Look through the diff before you commit, including the files you did not name.

### 4. Confirm the edit hook is watching

Nothing to install: the hook registers itself when the plugin is enabled. To see it work, ask Claude to make a small edit to a page, template or stylesheet in the project. After each `Edit` or `Write` on such a file, the `hcf` phase runs on that file and any finding comes back to Claude as context for the next turn. A clean file prints nothing, and the hook never blocks an edit. A path your project excludes from the checker is skipped.

The hook runs only the `hcf` phase on the one file. It does not replace the whole-project run or the review.

## After you're done

- Repeat step 3 on the next file from your step 2 list, or run `/lazy-html.check-style` after any batch of markup edits and before you commit. It also runs the whole-project check and fixes what that check reports.
- Run `bash ./cli/chk-html all -q` on its own whenever you want the fast mechanical picture. Pass a file or a directory to narrow it.
- Re-run `/lazy-html.install` after every plugin update. It refreshes the mirrored rules, the wrapper and the templates, and leaves your overlays alone.
- Put project-specific additions to the canon in the overlays under `docs/guidelines/html/`. They are read after the canon and override it on conflict.
- If the installed pieces ever look out of step, `/lazy-html.audit` checks them without changing anything.
- An older project gets the spec catalog exclusion from `/lazy-core.setup`. Re-running install does not change an `exclude` list that is already there. `/lazy-core.setup` applies a migration step that appends your spec catalog (`specs/**`, or the directory `spec.vault_root` names) and keeps your other entries and comments. If it cannot extend the list in place, its report names the entry for you to add by hand.

## The install-and-first-check path

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  runInstall["/lazy-html.install"]
  deployArtifacts["Deploy rules, chk-html wrapper, overlay stubs, file templates, pinned djLint"]
  runCheckAll["chk-html all -q checks the whole project"]
  printFindings["Print findings"]
  exitClean["Exit 0"]
  runCheckStyle["/lazy-html.check-style on one file"]
  manualRead["Manual read"]
  runChkHtmlAll["chk-html all"]
  guidelineReview["Guideline review by lazy-html.code-reviewer agent"]
  applyFixes["Apply fixes"]
  reVerify["Re-verify"]
  cleanFile["Clean file"]

  runInstall -->|deploy| deployArtifacts
  deployArtifacts -->|run first check| runCheckAll
  runCheckAll -->|findings| printFindings
  runCheckAll -->|no findings| exitClean
  printFindings -->|take one file| runCheckStyle
  exitClean -->|take one file| runCheckStyle
  runCheckStyle -->|start| manualRead
  manualRead -->|then| runChkHtmlAll
  runChkHtmlAll -->|then| guidelineReview
  guidelineReview -->|report findings| applyFixes
  applyFixes -->|fixed| reVerify
  reVerify -->|pass| cleanFile

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class runInstall entry
  class runCheckStyle entry
  class deployArtifacts action
  class runCheckAll action
  class printFindings action
  class manualRead action
  class runChkHtmlAll action
  class guidelineReview action
  class applyFixes action
  class reVerify action
  class exitClean success
  class cleanFile success
```
