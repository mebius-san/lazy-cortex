---
chapter_type: walkthrough
summary: "Adopt the JavaScript discipline in a repo whose code already drifted - install, surface every violation, fix in chunks, then backfill Domain and Contract markers."
diagram_spec:
  anchor: "How the migration flows"
  request: "Flow of migrating an existing JavaScript repo: /lazy-js.install sets up rules, wrappers, config and node_modules; chk-js all -q surveys the repo, where jscf findings are note lines that do not fail the run and the first failing phase of cmp, tsc, eslint stops it; a loop fixes one chunk, checks it with jscf, cmp and eslint on the chunk paths plus tsc on the whole project reading only the chunk findings, runs tests and commits; the loop ends when chk-js all -q exits 0 with no note lines; then /lazy-wiki.knowledge-sweep dispatches lazy-js.domain-writer and lazy-js.contract-writer per file, verifies and commits the markers."
source_skills:
  - lazy-js.install
  - lazy-wiki.knowledge-sweep
  - chk
  - lazy-js.domain-writer
  - lazy-js.contract-writer
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: 8f68494fb35d179e37f4971d8d450cd8764783d4196c7ba41a6b4b1ba41722f2
code_sha: aef454776533422326126c1e8960fdf50fffa78e1a6613a650b2958c3f3606b7
---
# Migrate an existing repo to the JavaScript discipline

This walkthrough is for a repo that already has JavaScript - written before the plugin, with its own style, few documentation blocks and no knowledge markers. You install the checker stack, let the gate list everything that drifts from the canon, clear it in small commits, and then have the writer agents backfill `Domain(...)` and `Contract:` markers across the codebase. The skills involved are `/lazy-js.install`, the `chk-js` runner, and `/lazy-wiki.knowledge-sweep` from `lazycortex-wiki`, which dispatches this plugin's domain-writer and contract-writer agents.

## Outcome

- The plugin's rules, wrappers and project config are in place, and `node_modules` holds the checker tools.
- `chk-js all -q` exits 0 over the whole repo and prints no `note:` finding, with the violations fixed in a series of reviewable commits.
- Domain rules and caller-visible guarantees in the existing code carry `Domain(<group>):` and `Contract:` blocks, filed under groups in the project's domain-groups dictionary.

## What you need

- `lazycortex-core` and `lazycortex-js` installed and enabled. For the last phase, `lazycortex-wiki` as well, with `wiki.domains` configured (`/lazy-wiki.configure domains`) and its globs covering your JavaScript sources.
- Node 24 or newer, with npm.
- A git repo with a clean working tree, so each fix chunk is a commit of its own. You do not need a `package.json` in advance: the install creates one or adds only what is missing and never changes a value you set.
- Time to spare. A repo that never ran a checker can have a long list; the journey is built to be done in pieces.

## The journey

### Step 1 - Install the tooling

Run `/lazy-js.install`. It mirrors the plugin rules into `.claude/rules/`, plants the `cfg-js`, `chk-js`, `tst-js` and `prf-js` wrappers and the shared ESLint and TypeScript base configs under `cli/`, completes `package.json`, creates `eslint.config.mjs` and `tsconfig.json` only if the project has none, scaffolds overlay stubs under `docs/guidelines/js/`, and brings `node_modules` up to date. Existing config files are never rewritten.

The exclude lists that install creates leave out the spec catalog, the `specs` directory in the project root, so the mockups and data samples attached to your specs do not count as project code. A `specs` directory deeper in the tree is still checked. Install never extends a list you already have. If your repo has a spec catalog and its own lists, run `/lazy-core.setup`: it applies a migration step that adds the catalog to the `lazy-js` lists in `package.json` and to `exclude` in `tsconfig.json`, and names any list you have to extend by hand. That step also follows `spec.vault_root` when your catalog lives in another directory.

Read the report. A `package-manual-edit` line names an edit the install would not guess at; make it and re-run, which is safe. A `kept-local` line means a checker tool you pinned at another version stays as you pinned it. If the report says the module type is not `module`, note it: the canon's sources are ES modules, and the install never changes a declared type.

Because the install writes into your tree, commit its result on its own before touching any code. That keeps the later diffs about your code and nothing else.

The commands below are typed as `chk-js`, `tst-js` and `cfg-js`. If your shell does not find them, add `~/.local/bin` to `PATH`, or run the repo copy, for example `bash ./cli/chk-js`.

Verification gate: every line of the report has an outcome and none is `failed`.

### Step 2 - Surface every existing violation

Run `chk-js all -q`. The gate runs four phases in a fixed order: `jscf` (the plugin's code-format checker: blank lines, separators, comments and markers, naming, magic literals, line length), `cmp` (a `node --check` syntax pass), `tsc` (types read from documentation blocks) and `eslint`.

Read the output, not only the exit code. `jscf` reports each finding as a `note:` line and still exits 0, so its findings never stop the gate. It is clean only when it ends with a `Success` line and printed no `note:` line. A failure in `cmp`, `tsc` or `eslint` does stop the run, and a closing `chk all:` line on stderr names the failing phase and every phase that did not run after it.

On a drifted repo expect a long list of `jscf` notes on the first run. That is the real starting point, not an error in the setup. Phases behind a failing one have not run yet, so clearing one phase can reveal findings in the next. If the run ends with a `NOT CHECKED` line saying `tsc` and `eslint` did not run, `node_modules` could not be used; run `cfg-js` and try again.

You can also run a single phase over a single path, for example `chk-js jscf src/billing`, to size one area before you start on it. `tsc` is the exception: it always checks the whole project that `tsconfig.json` describes, whatever path you give. The `jscf`, `cmp` and `eslint` phases look at the files git knows about under a directory, so gitignored files are not scanned unless you name them.

Verification gate: you know which phases report findings and roughly which directories hold them.

### Step 3 - Fix iteratively, in chunks

Pick one directory or one module and work through its findings. Do not use `chk-js all` on the chunk's paths as its gate. Its `tsc` phase checks the whole project, so type errors elsewhere fail the run and keep `eslint` from running on your chunk. Check the chunk phase by phase instead. The loop for each chunk:

1. Run `chk-js jscf src/billing`, `chk-js cmp src/billing` and `chk-js eslint src/billing`, with your chunk's path in place of `src/billing`.
2. Run `chk-js tsc`. It lists errors from the whole project; work only on those in your chunk's files and leave the rest for their own chunks.
3. Fix what these report. Ask Claude to do it, or use `/lazy-js.check-style` after a batch of edits. It reviews the changed files against the guidelines for what the checkers cannot see and fixes minimal issues. It also runs the whole-project gate, so while other chunks are still dirty its report can end with `<N>-issues-remain`.
4. Run `tst-js <module> -q`, with the bare name of the directory under `tests/`, so a style fix does not hide a behavior change.
5. Commit the chunk.

A chunk is done when `jscf` prints no `note:` line for it, `cmp` and `eslint` pass on it, and `tsc` lists no error in its files.

While you work, the edit hook runs the format checker on each JavaScript file Claude writes and returns violations as context, so the next turn fixes them without a full gate run. The hook checks format only; it is not the verdict.

Do not mix a style fix with a behavior fix in one commit. If a test fails, judge which side is wrong before touching either, as the plugin's failing-tests rule requires; a test that asserts old behavior is a decision for you, not something to bend the code around.

Repeat until the gate is clean over the whole repo. Documentation blocks, which `tsc` relies on for types, are written by the `lazy-js.docblock-writer` agent; ask for it by name when a chunk is mostly missing blocks.

Verification gate: `chk-js all -q` with no path exits 0 with no `note:` line, and `tst-js -q` reports no failures.

### Step 4 - Backfill Domain and Contract markers

With a clean gate, run `/lazy-wiki.knowledge-sweep`. You can pass explicit paths to sweep one area first; with none, it takes the files the `wiki.domains` globs match. The sweep:

1. Resolves the domain-groups dictionary and grows it first - a repo with no dictionary gets one, with the finest groups the code's subject areas justify.
2. Enumerates the files and finds which language plugin owns each; `.js`, `.mjs` and `.cjs` files belong to `lazycortex-js`.
3. Dispatches `lazy-js.domain-writer` (domain rules, mechanics and formulas as `Domain(<group>):` blocks, parking what fits no group as `Domain(unfiled):`) and `lazy-js.contract-writer` (caller-visible guarantees on public and protected members as `Contract:` blocks, never on a `#private` helper) for each file. The two never run on the same file at once.
4. Consolidates the dictionary and the contracts across the corpus - merging synonym groups, folding thin ones, aligning sibling phrasings.
5. Runs the check gate over the touched files and commits the scope files and the dictionary it changed.

The sweep reports every group it added or renamed, and every contract it removed or reworded. The dictionary is yours: you can overrule a name or a boundary against the finished result. A file the sweep could not read (no enabled language plugin claims it, or it uses syntax outside standard ECMAScript such as JSX or decorators) is listed with its reason and left unmarked.

Each writer finishes by running `chk-js all <file> -q` on what it changed, so markers it adds must pass the same gate you just cleared.

Verification gate: the sweep's report ends with `verified-clean` for the gate and a commit status of `committed`.

### Step 5 - Confirm the end state

Run `chk-js all -q` and `tst-js -q` once more over the whole repo, and read the output for `note:` lines. In a repo that runs the domain-spec generation routine, the sweep's commit wakes it and the domain documents regenerate; elsewhere, run `/lazy-wiki.domain-sync` to build them.

## After you're done

- Any `Domain(unfiled):` block the sweep left parked keeps showing up as a finding until you file it. Re-run `/lazy-wiki.knowledge-sweep` after the dictionary gains the group, or dispatch `lazy-js.domain-writer` with `refile=true` on one file.
- New code starts from the scaffold templates and is held to the same gate by the hook and by `/lazy-js.check-style` before each commit.
- Run `/lazy-core.setup` after every plugin update. It runs each plugin's install, `/lazy-js.install` among them, which refreshes the mirrored rules and wrappers and keeps every configuration value you have. It then applies any pending migration step, which may add entries to your configuration.
- If the tooling later seems broken, run `/lazy-js.audit`. It is read-only and names a repair route for each finding.
- To add project-specific style on top of the canon, use the overlay stubs the install created under `docs/guidelines/js/`.

## How the migration flows

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  installSetup["/lazy-js.install sets up rules, wrappers, config and node_modules"]
  surveyRepo["chk-js all -q surveys the repo<br/>jscf findings are note lines that do not fail the run<br/>first failing phase of cmp, tsc, eslint stops it"]
  fixChunk["Fix one chunk"]
  checkChunk["Check: jscf, cmp and eslint on the chunk paths<br/>tsc on the whole project, read only the chunk findings"]
  runTests["Run tests"]
  commitChunk["Commit chunk"]
  repoClean{"chk-js all -q exits 0<br/>with no note lines?"}
  knowledgeSweep["/lazy-wiki.knowledge-sweep"]
  dispatchWriters["Dispatch lazy-js.domain-writer and lazy-js.contract-writer per file"]
  commitMarkers["Verify and commit the markers"]

  installSetup -->|survey| surveyRepo
  surveyRepo -->|start loop| fixChunk
  fixChunk -->|check| checkChunk
  checkChunk -->|test| runTests
  runTests -->|commit| commitChunk
  commitChunk -->|recheck repo| repoClean
  repoClean -->|no| fixChunk
  repoClean -->|yes| knowledgeSweep
  knowledgeSweep -->|dispatch| dispatchWriters
  dispatchWriters -->|verify| commitMarkers

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class installSetup entry
  class repoClean guard
  class surveyRepo,fixChunk,checkChunk,runTests,commitChunk,knowledgeSweep,dispatchWriters action
  class commitMarkers success
```
