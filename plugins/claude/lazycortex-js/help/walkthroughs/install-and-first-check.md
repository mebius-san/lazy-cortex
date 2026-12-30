---
chapter_type: walkthrough
summary: "Install the JavaScript tooling in a clean repo, prove the checker stack is wired up, then review your first edit against the guidelines."
diagram_spec:
  anchor: "How the first check flows"
  request: "Sequence of the first-check journey: the user runs /lazy-js.install, which writes rules, cli wrappers, project config and node_modules; the user runs chk-js all -q and reads its output, because a clean baseline is exit 0 with no note: lines (jscf findings are printed as note: lines and still exit 0), and runs tst-js -q, which is refused with exit 1 while the repo has no tests/ directory, as is expected right after the install; the user asks Claude to edit a JavaScript file; Claude's Edit or Write tool call fires the check-style hook, which returns format violations to Claude as context (a file the user edits in their own editor does not fire the hook); the user runs /lazy-js.check-style, which reviews the change, runs chk-js and tst-js, fixes issues and re-verifies; the run ends with zero violations."
source_skills:
  - lazy-js.install
  - chk
  - tst
  - lazy-js.check-style
  - lazy-js.check-style.sh
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: 09c94d6430ab619107758fedf3069d6aaad7ed8ec7cbd8ac943ba39db0370b92
code_sha: aef454776533422326126c1e8960fdf50fffa78e1a6613a650b2958c3f3606b7
---
# Install the plugin and run your first check

This walkthrough is for a repo that has no JavaScript tooling yet. You install the plugin's checker stack with one skill, confirm that the gate runs green on a clean tree, then make a real edit and let the plugin review it. When you finish, you know the wrappers, the rules, the edit hook and the review skill all work in your repo.

## Outcome

- The plugin's rules are loaded from `.claude/rules/` in every session.
- `chk-js`, `tst-js`, `cfg-js` and `prf-js` run from your repo (and, if `~/.local/bin` is on your `PATH`, from anywhere under it).
- `node_modules` holds the checker tools, and your repo has a `package.json`, `eslint.config.mjs` and `tsconfig.json` the checkers build on.
- You have seen a change reviewed end to end and finish with zero violations.

## What you need

- `lazycortex-core` and `lazycortex-js` installed and enabled in the repo.
- Node 24 or newer, with npm. The runners and the format checker run on Node; `cfg-js` installs through npm.
- Python 3.12 or newer, which `/lazy-core.install` resolves. The install does not re-probe it.
- A git repo. You do not need a `package.json` in advance: the install creates one when it is absent and otherwise adds only what is missing.

## The journey

### Step 1 - Install the tooling

Run `/lazy-js.install`. It is quiet and asks you almost nothing. In one pass it:

- mirrors the plugin's four rules into `.claude/rules/`;
- plants the `cfg-js`, `chk-js`, `tst-js` and `prf-js` wrappers under `cli/`, with the shared ESLint and TypeScript base configs, and makes sure `node_modules` is gitignored (`prf-js <script> [args]` profiles a program at low priority and prints a summary);
- installs per-user copies of the four wrappers in `~/.local/bin`;
- creates or completes `package.json` (checker tools, Node requirement, the `lazy-js` settings) and creates `eslint.config.mjs` and `tsconfig.json` if the project has neither; the settings and the `tsconfig.json` it writes leave the spec catalog in `specs/` at the project root out of the checks;
- scaffolds overlay guideline stubs under `docs/guidelines/js/`, syncs the scaffold templates, and registers the `js.code-reviewer` expert;
- brings `node_modules` up to date.

The only question it can raise is which script to record as the environment bootstrap, and only when it finds several candidates. Its report has one line per step with an outcome word such as `installed`, `unchanged` or `refreshed`.

Read the report before moving on. Two lines need your attention if they appear: a `path-warning` means `~/.local/bin` is not on your `PATH`, so type `bash ./cli/chk-js` instead of `chk-js` until you add it yourself (the install never edits your shell configuration); a `package-manual-edit` or `modules-refresh-failed` line names what to fix before you re-run the install, which is safe to repeat.

Verification gate: every step in the report has an outcome, and none is `failed`.

### Step 2 - Run the gate on the clean tree

Run `chk-js all -q`. It runs `jscf`, `cmp`, `tsc` and `eslint` in a fixed order and stops at the first phase that fails. Read the output, not only the exit code. The `jscf` format checker prints each finding as a `<path>:<line>: note: [<check>] <message>` line and still exits 0, so its findings neither stop the run nor fail it. A clean result is exit 0 with no `note:` lines. If the run ends with a `NOT CHECKED` line saying `tsc` and `eslint` did not run, `node_modules` could not be used; run `cfg-js` and check again.

Then run `tst-js -q`. It runs the `node:test` suites under `tests/`. Passing tests print nothing and one summary line follows. The install does not create a `tests/` directory. While your repo has none, `tst-js` refuses with exit 1 and a `tst: no tests/ directory` line, which is expected on a brand-new project. Once `tests/` exists but holds no JavaScript test, the exit code is 5 instead.

Verification gate: `chk-js all -q` exits 0 and prints no `note:` lines, and `tst-js -q` reports no failures (or says there are no tests yet, as described above).

### Step 3 - Edit a JavaScript file

Ask Claude to change or add a `.js`, `.mjs` or `.cjs` file. As soon as Claude writes it with its `Edit` or `Write` tool, the plugin's check-style hook runs the format checker on that one file and passes any violations back as context, so Claude can fix them on its next turn. The hook does not fire for a change you make in your own editor; run `chk-js jscf <file>` to check such a file. The hook registers itself when the plugin is enabled and never blocks an edit. If `node` is missing or older than Node 24, it prints one line saying the check did not run; a clean file is silent, and so is a file under an excluded path such as `tests`.

Silence from the hook is not the verdict. It checks format only, one file at a time.

### Step 4 - Review the change

Run `/lazy-js.check-style`. It works through six steps:

1. Reads the canonical guidelines and your project overlays.
2. Finds the changed JavaScript files from the git diff, or uses the paths you pass. With no changed file it ends at once with `no-files-changed`.
3. Reviews each file by hand for what the checkers cannot see: documentation-block quality, contract consistency, guard clauses, purpose comments, naming, marker clauses and comment preservation.
4. Runs `chk-js all` on the files and then on the whole project.
5. Fixes what it found with minimal edits. If a fix would touch a file under `tests/`, it applies a strengthening, or a change that leaves behaviour identical, without asking. It applies a weakening only on a ground the `lazy-js.failing-tests` rule names, and the report names that ground beside the fix. It stops and asks you first, naming the test file, only for a weakening with no such ground or for any change to what a test marked `DO NOT RELAX` or `INSTANT FAIL` asserts.
6. Re-runs `chk-js all -q` and `tst-js` on the modules it touched.

Verification gate: the final line of its report reads `verified-clean`. If it reads `<N>-issues-remain`, the report lists each remaining issue with its file, line and the checker that raised it; you decide what happens next.

### Step 5 - Confirm zero violations

Run `chk-js all -q` once more yourself. Your change passes the gate when the command exits 0 and prints no `note:` lines. An exit code alone does not tell you this, so a CI job that must reject format findings has to read the output too.

## After you're done

- Re-run `/lazy-js.install` after every plugin update. It refreshes the mirrored rules and wrappers and leaves your own configuration alone.
- Run `/lazy-js.check-style` after each batch of edits and before committing. Run `chk-js all -q` and `tst-js -q` as the gate itself, and read the `chk-js` output for `note:` lines.
- To make the writer agents honor project-specific style, add it to the overlay stubs the install created under `docs/guidelines/js/`.
- If the tooling later seems broken, run `/lazy-js.audit`. It is read-only and names a repair route for each finding.

## How the first check flows

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant installSkill as /lazy-js.install
  participant repo as Repository
  participant runners as chk-js and tst-js
  participant claude as Claude
  participant checkStyleHook as check-style hook

  user->>installSkill: run /lazy-js.install
  installSkill->>repo: write rules, cli wrappers, project config and node_modules
  user->>runners: chk-js all -q
  runners-->>user: exit 0 with no note: lines is a clean baseline
  Note over user,runners: jscf findings are printed as note: lines and still exit 0
  user->>runners: tst-js -q
  runners-->>user: refused with exit 1 while there is no tests/ directory
  Note over user,runners: this refusal is expected right after the install
  user->>claude: edit a JavaScript file
  claude->>checkStyleHook: Edit or Write tool call fires the hook
  checkStyleHook-->>claude: format violations as context
  Note over user,checkStyleHook: a file you edit in your own editor does not fire the hook
  user->>claude: /lazy-js.check-style
  claude->>claude: review the change
  claude->>runners: run chk-js and tst-js
  runners-->>claude: check and test results
  claude->>claude: fix issues and re-verify
  claude-->>user: zero violations
```
