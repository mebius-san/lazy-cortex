---
chapter_type: walkthrough
summary: "Install data-file checking, see what the canon says about the YAML, JSON and TOML files already in the project, and bring one file clean."
diagram_spec:
  anchor: "Journey at a glance"
  request: "Sequence of the first-check journey: /lazy-data.install, then chk-data all -q over the project, then /lazy-data.check-style on one file (manual review, chk-data, guideline review, fixes, re-verify), ending in a clean whole-project run."
source_skills:
  - lazy-data.install
  - chk
  - lazy-data.check-style
last_regen: 2026-12-30
source_sha: 1379ad65deead12bd389ffe17c89caefc95e5c19
surface_sha: e2b1517d4c1ac7974fdd2754841ae1697e5bc91a9254a232cf0011b9156bedcf
code_sha: e7b0da7ba55bb7410d901d1e796b9b6e5be0cb673fa6993b81d619bf137e2f3b
---

# Install and first check

You have a project full of YAML, JSON and TOML files that nobody has held to a standard, and you want to know how far they are from the canon. This walkthrough takes you from a repository with no data-file checking to a first honest report on every data file the check covers, and then brings one file all the way clean so you know what a finished file looks like.

## Outcome

- The plugin's two rules load whenever Claude opens a data file, the `chk-data` wrapper is in `cli/`, and a pinned yamllint is available.
- You have seen the full list of findings the canon raises against your existing data files.
- One file of your choice passes the manual read, the `chk-data` gate and the guideline review, and the whole-project run no longer reports it.

## What you need

- Claude Code with `lazycortex-core` and `lazycortex-data` installed and enabled.
- A git repository. The review phase and the changed-files listing read the changed files from git.
- Python 3.12 or newer; the checker is standard library only.
- `uv` on `PATH` is recommended. Install uses it to place the pinned yamllint; without it, the YAML structure phase has nothing to run until you add `uv`.

## The journey

1. **Install the plugin.** Run `/lazy-data.install` in the project. It asks you nothing and works through nine steps, printing one outcome line for each: it mirrors the `lazy-data.style` and `lazy-data.comments` rules into `.claude/rules/`, deploys `cli/chk-data` and its locator, installs the `~/.local/bin/chk-data` launcher, scaffolds overlay stubs under `docs/guidelines/data/`, syncs the file templates, installs the pinned yamllint, seeds the agents' model tiers, registers the reviewer expert, and completes the `[data.dcf]` table of `project.toml`.

2. **Verify the install.** Read the outcome lines before moving on.
   - A path warning on the launcher step means `~/.local/bin` is not on your `PATH`. Nothing is broken: use `bash ./cli/chk-data` in the steps below.
   - `yamllint-via-uvx` means `chk-data` will fetch yamllint on demand. `yamllint-missing` means neither yamllint nor `uv` was found; install `uv` and re-run `/lazy-data.install` (it is safe to re-run), otherwise the YAML structure phase cannot run.
   - `project-manual-edit` means install could not add its keys to `project.toml`: the file does not parse, or it defines `data` or `data.dcf` in a form a key cannot be added to. Make the edit the note names and re-run.

   If you want a read-only confirmation instead of reading the outcome lines, run `/lazy-data.audit`.

3. **Take the baseline.** From the project root, run:

   ```
   bash ./cli/chk-data all -q
   ```

   `all` runs the `dcf` phase (parsing, duplicate keys, layout, comments) and then the `yml` phase (YAML structure through yamllint). Each finding prints as `path:line: note: [check] message`, and each phase ends with a summary line, either `Success: no issues found in N source files` or `Found M issues in K of N source files`. On a project that has never been checked, expect a long list. That is the point of this step: it is the distance between your files and the canon, not a failure of the install.

   Some files stay out of this report.

   - **Your own exclusions.** The `exclude` list that install writes into `[data.dcf]` of `project.toml` is `["tests/**", "specs/**"]`. Neither phase therefore reads your test fixtures or the `specs` directory in the project root, where a spec catalog with its mockups and data samples lives by default. A `specs` directory deeper in the tree is still checked, and so is an excluded file you name on the command line. If your table already had its own `exclude` list, install leaves it as it was.
   - **Built-in skips.** `chk-data` also skips everything inside `node_modules`, `vendor` and folders whose name starts with a dot, except `.claude-plugin` and `.github`. It skips `package-lock.json` and `.obsidian.manifest.json` too. Naming such a file does not check it: the run stops with an error. An `include` pattern in `[data.dcf]` brings skipped files back, unless git ignores them or an `exclude` pattern matches them.

4. **Read the stop line, if there is one.** A phase that exits non-zero ends the run and names itself on standard error.
   - `chk all: FAILED at dcf — not run: yml` means `dcf` could not start, or the one file you named cannot be read or parsed. The YAML structure findings are still unknown. Fix what stopped the run, then run the command again.
   - `chk all: FAILED at yml` has nothing after it, because `yml` is the last phase. It also appears when the only cause is that findings are left, which is normal for a first baseline.
   - If the `yml` phase stops with a line naming the pinned yamllint version, go back to step 2.

5. **Pick one file.** Choose a single data file with a handful of findings, ideally one you are about to change anyway. A small file keeps this first pass short; the same steps apply to every other file later.

6. **Run the guided pass on it.** Run `/lazy-data.check-style` and name the file. Without a path it takes the files changed against `HEAD` plus untracked ones, so either name the file or make sure it is the one that has changed. It works through seven ordered steps and prints an outcome word for each:
   - reads the canon and your overlays;
   - identifies the files;
   - reads each one for what no checker can prove: one way of doing a job, nothing empty, honest key names, no duplicated values, no leftover aliases, purpose comments that state a purpose, waivers whose reason makes the data right as written, knowledge blocks, preserved marker comments;
   - runs `chk-data all <file> -q`, then the whole project;
   - runs the guideline review: `chk-data review` writes a manifest and exits 2 while the review is pending, the skill dispatches the `lazy-data.code-reviewer` agent, and the findings are rendered with a severity of `FAIL`, `WARN` or `INFO`;
   - fixes each manual issue, each checker finding and each review finding that the rule of your session calls to fix; the rest are counted per file for the report;
   - re-verifies, and runs the review again on the same files when review findings were fixed, for as many rounds as that rule calls for. Findings that remain are listed with their file and line; the fix loop is not re-entered silently.

7. **Fix what the pass finds, the right way.** Each finding is fixed in the data file. A `waiver: <reason>` comment on the line above is allowed only where the data is right as written; the reason must say why, not why the fix was skipped. A check is never switched off to make a file pass: no `exclude` entry, extra language or raised line limit is added to make a finding go away. If a `Domain(…):` or `Contract:` block is missing, the skill dispatches the matching writer agent rather than writing it by hand.

8. **Decide on the leftovers.** Review findings that the rule of your session did not call to fix are not fixed automatically. The report counts them per file as `WARN` and `INFO` totals and asks you whether to fix those too; nothing more is touched until you answer.

9. **Confirm the file is clean.** The skill ends with a re-verify. Run the baseline again yourself:

   ```
   bash ./cli/chk-data all -q
   ```

   The file you worked on should no longer appear in the output. The findings that remain belong to other files, and each of those can go through the same pass.

   If `/lazy-data.check-style` ended with `review-pending`, the reviewer agent could not be dispatched from that session. Dispatch `lazy-data.code-reviewer` with the manifest path the command printed, from a session that can, then run `bash ./cli/chk-data review --render <findings.json>` on the findings it writes.

## After you're done

- **From now on the hook does part of the work.** After Claude edits a data file the check covers, the `dcf` phase runs on that file and its findings come back as context for the next turn. It checks nothing for a file `chk-data` skips, or for a path an `exclude` pattern matches, such as `tests/**` and `specs/**`. It never blocks an edit and stays silent on a clean file.
- **Repeat the pass on the next file**, or on a directory: `bash ./cli/chk-data all <dir>/ -q`. Run `/lazy-data.check-style` after each batch of data edits and before committing.
- **New files** start from the canon: the templates install synced into `.claude/templates/data/` give each format its skeleton.
- **Your own rules** go in the overlay stubs under `docs/guidelines/data/`. Install never overwrites them.
- **After every plugin update**, re-run `/lazy-data.install`; it is idempotent and refreshes what the plugin owns. If something stops working, `/lazy-data.audit` names the repair route.
- **`/lazy-core.setup` completes the exclusions.** Re-running install does not change an `exclude` list that is already there. `/lazy-core.setup` applies migration steps that append `tests/**` and your spec catalog (`specs/**`, or the directory `spec.vault_root` names) to a list that lacks them, and keep your other entries and comments. This matters for a fresh install too: install always writes `specs/**`, so a catalog that `spec.vault_root` puts elsewhere is checked until `/lazy-core.setup` appends it. If a list cannot be extended in place, the setup report names the entry for you to add by hand.

## Journey at a glance

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  lazyDataInstall["/lazy-data.install"]
  chkDataAll["chk-data all -q over the project"]
  checkStyleFile["/lazy-data.check-style on one file"]
  manualReview["Manual review"]
  chkDataFile["chk-data on the file"]
  guidelineReview["Guideline review"]
  applyFixes["Apply fixes"]
  reVerify{"File re-verified clean?"}
  wholeProjectRun["chk-data all -q over the whole project"]
  wholeRunClean{"Run clean?"}
  cleanRun["Clean whole-project run"]

  lazyDataInstall -->|install done| chkDataAll
  chkDataAll -->|pick one file| checkStyleFile
  checkStyleFile -->|start| manualReview
  manualReview -->|then run checker| chkDataFile
  chkDataFile -->|then judge| guidelineReview
  guidelineReview -->|findings| applyFixes
  applyFixes -->|re-run| reVerify
  reVerify -->|no| applyFixes
  reVerify -->|yes| wholeProjectRun
  wholeProjectRun -->|check result| wholeRunClean
  wholeRunClean -->|clean| cleanRun
  wholeRunClean -->|findings remain| checkStyleFile

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class lazyDataInstall entry
  class chkDataAll action
  class checkStyleFile action
  class manualReview action
  class chkDataFile action
  class guidelineReview action
  class applyFixes action
  class reVerify guard
  class wholeProjectRun action
  class wholeRunClean guard
  class cleanRun success
```
