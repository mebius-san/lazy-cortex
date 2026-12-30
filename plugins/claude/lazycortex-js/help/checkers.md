---
chapter_type: block
summary: "The chk-js, tst-js and cfg-js runners behind every JavaScript change, the prf-js profiler, and how node_modules gets installed."
diagram_spec:
  - anchor: "The phase chain"
    request: "The chk-js all phase chain: jscf, then cmp, then tsc, then eslint, aborting at the first failing phase."
  - anchor: "The node_modules gate"
    request: "The node_modules gate shared by tsc and eslint: first check that node_modules is usable (checker tools present and every requirement in package.json met; the freshness stamp is not consulted). A usable one is used as it is. When it is missing or unusable: stop if the running Node is not the one the project asks for, stop if protected mode is on, stop if bootstrap-fallback is false, otherwise install it through cfg-js and proceed."
  - anchor: "Standalone runners outside the pipeline"
    request: "The runners outside the chk-js all pipeline: review and pch run as standalone phases; tst-js is a separate runner that needs node and Python (to find the nearest tests directory), never node_modules; prf-js is a separate profiling runner that needs node, never node_modules."
source_skills:
  - cfg
  - chk
  - tst
  - prf
  - js_pch.py
  - js_review.py
  - jscf.cjs
  - modules_check.py
  - modules_spec.py
  - prf-summary.mjs
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: 23ba378653e7366030fe4d26048426c7f63371a181004c4f886907ddfd616e4d
code_sha: 69a63bf359a25b6f309956a967c567fb039bbc8b1fe86d885301fc55c00d1e8a
---
# Checkers: one gate for format, syntax, types, lint and tests

JavaScript without a build step has no compiler to say a change is wrong, so the plugin gives you runners that do the job. `chk-js` checks code, `tst-js` runs the tests, `cfg-js` installs the project's `node_modules`, and `prf-js` shows where a slow program spends its time. Install plants them in your repo's `cli/` folder, so one command means the same thing for you, for Claude and for CI.

## What's in this block

**`chk-js`** is the checker. `chk-js all` runs the gate in a fixed order and stops at the first phase that fails:

- `jscf` is the plugin's own JavaScript code-format checker. It covers blank lines and separators, comments and knowledge markers, documentation blocks, naming, magic literals and line length. It needs only Node, not `node_modules`.
- `cmp` is a `node --check` syntax pass over the `.js`, `.mjs` and `.cjs` files under the paths, skipping what the project's `jscf` excludes name. It also needs only Node.
- `tsc` type-checks the plain JavaScript through its documentation blocks, using your project's `tsconfig.json`. Path arguments are not passed on: the tsconfig decides what is checked.
- `eslint` applies the shipped rule set through your project's `eslint.config.mjs`. It lints the same file set `cmp` checks, so a file the `jscf` excludes name is never linted. `jscf` and `eslint` both check indentation and runs of more than three blank lines, so if you run the two phases separately, one place can be reported twice.

Inside a git checkout, a directory you name stands for the files git knows below it, tracked or untracked but not ignored. A gitignored file is checked only when you name it yourself. When a phase fails, a closing `chk all:` line names it and every phase that did not run after it. The default path is `.`, and `-q` is accepted and changes nothing.

Two phases are standalone. They are deliberately not part of `all`:

- `chk-js review` is the guideline review. It resolves its scope: the current diff plus untracked files, explicit paths, or `--base <ref>` to cover everything since a work-start ref. The default scope leaves out the files `/lazy-js.install` deploys and replaces, unless you name one. The command writes a manifest and names the `lazy-js.code-reviewer` agent to run against it. By default it calls no model and exits 2 while the review is pending. You dispatch the agent, then render its findings with `chk-js review --render <findings.json>`. With `CHK_REVIEW=headless` set, the command starts the reviewer itself through the `claude` CLI and prints the findings in one pass, which suits an unattended run. That run exits 1 if the CLI is missing or fails, or if no findings file is written. A FAIL finding blocks the commit like any checker failure; a WARN does not. A scope identical to an earlier review is not manifested again, and its stored findings are rendered.
- `chk-js pch <file>` runs JetBrains offline inspections through WebStorm or PyCharm. It starts a headless IDE, so it is slow. It is skipped with exit 0 unless the project enables it with a `pch` entry in its `lazy-js` settings, which `/lazy-js.install` sets when it finds a JetBrains IDE. It is also skipped with exit 0 inside a daemon expert job, whatever the project settings say: the command prints that IDE inspections run only by hand and never starts the IDE. Inside such a job the checker tools also keep their caches in the job's own cache directory; the checks themselves run the same.

**`tst-js`** runs the `node:test` suites. `tst-js` and `tst-js all` run every `*.test.js`, `*.test.mjs` and `*.test.cjs` file under `tests/`. `tst-js <module>` runs only `tests/<module>/`. It needs Node and Python, and nothing else: Python (`LAZYCORTEX_PYTHON`, default `python3`) only finds the directory that holds your tests, and `tst-js` never reads `package.json` or `node_modules` and never installs anything. The suite it runs is the one in the nearest directory, from where you start upward, that holds a `tests/` folder, never above the root of the checkout. Started from a subdirectory of a project it runs that project's suite, and started inside a nested subproject that has its own `tests/` it runs the subproject's suite, not the root's. With no `tests/` folder in reach it refuses and names where it looked. Output is quiet. Passing tests print nothing, each failure prints in full, and one summary line follows, such as `1 failed, 14 passed in 0.42s`. Tests slower than half a second are listed as `SLOW` lines after it, for information only. A scope with no test file, or test files that define no test, exits 5 instead of passing silently. An unknown module is refused, and the message lists the modules that exist. The run lowers its own priority and leaves two CPUs free, so several concurrent runs do not freeze the machine.

**`prf-js`** profiles a program. `prf-js <script> [arg ...]` runs the script under `node --cpu-prof` from the directory you start it in. Everything after the script name goes to your program as given, `-q` and `--help` included. After the program's own output comes a summary of the 30 costliest functions, sorted by total time. Each row shows total time (the function plus what it calls), own time, the function name and its `file:line`. Worker threads and forked Node processes each get a table of their own. No profile file is left in your project.

Like `tst-js`, `prf-js` never reads `package.json` or `node_modules` and never installs anything. It needs Node 24 or newer. It runs your program at low priority, and so does every process the program starts. A loaded machine therefore stretches the wall-clock time, so compare functions within one run rather than times between runs. The exit code is your program's own. It is 1 when the run could not start, or when a program that ended cleanly left nothing to summarise.

**`cfg-js`** installs `node_modules` from your `package.json`. It runs `npm ci` when `package-lock.json` agrees with `package.json`, otherwise `npm install`. It then verifies the checker tools are present: `eslint`, `@stylistic/eslint-plugin`, `globals`, `typescript` and `@types/node`. `cfg-js --if-stale` leaves fresh modules alone and prints `fresh`, or reinstalls and prints `configured`. Whether modules are fresh depends on a stamp over the inputs that decide what they must carry: dependencies, engines, module type, lockfile, Node pin files and the tool list. Editing an unrelated key such as `scripts` keeps them fresh.

## How they work together

You usually never run `cfg-js` by hand. Before `tsc`, `eslint` or `pch` runs, `chk-js` asks whether `node_modules` is usable: the tools are there and what is installed meets every requirement `package.json` declares. A usable `node_modules` is used as it is. A missing or unusable one is installed the way `cfg-js` does it. The stamp only decides whether `cfg-js --if-stale` reinstalls.

Two things stop the automatic install:

- **Protected mode** (`LAZYCORTEX_PROTECTED` set to anything but empty or `0`). Nothing installs. The runners fail on a missing or unusable `node_modules` and tell you to run `cfg-js` from an interactive session, and `cfg-js` itself refuses to run.
- **`bootstrap-fallback` set to `false`** in the project's `lazy-js` settings. The runner stops and points you at `cfg-js`.

A Node the project does not ask for is never repaired by installing. If the running Node falls outside `engines.node` or the version pinned in `.nvmrc` or `.node-version`, `cfg-js` and the node_modules-dependent phases stop with one line naming the running version and what is required.

When `node_modules` cannot be used, `chk-js all` still runs `jscf` and `cmp`. It then ends with exit 1 and a `NOT CHECKED` line saying `tsc` and `eslint` did not run, so a green top of the output is never mistaken for the verdict.

Reach for the members like this:

- After every edit, run `chk-js jscf` or `chk-js all` on the changed files. The `lazy-js.check-style` hook also runs `jscf` on each edited file.
- Before a commit, run `chk-js all -q` and `tst-js <module> -q`.
- At the end of a unit of work, run `chk-js review`, or `chk-js review --base <ref>` when the work landed in several commits. Dispatch the named agent and render its findings.
- For a one-off IDE inspection, run `chk-js pch <path>`.
- When something is slow, run `prf-js <script>` and start with the functions at the top of the table.
- When a checker complains and the code is right, fix the root cause or ask. Weakening the `jscf` settings, `tsconfig.json` or `eslint.config.mjs` to silence a phase needs your explicit approval, and so does excluding a test from the run.

The `jscf` exclude list in your project settings is seeded by `/lazy-js.install` (`~archive`, `~sandbox`, `/specs/`, `tests`, `vendor/`, `.venv`, `.claude`, `.obsidian/`). The `/specs/` entry is your spec catalog in the project root: it holds documents and their attachments, not your code. An entry that starts with `/` is read from the project root, so a `specs` directory deeper in the tree is still checked. `tsc` leaves the catalog out through the `exclude` of `tsconfig.json`, and `pch` through its own list. A project installed before the catalog was excluded gets the entries when you run `/lazy-core.setup`, which names any list you have to extend by hand. The `cmp` and `eslint` phases follow the `jscf` list, so a directory it names is neither syntax-checked nor linted when you give `chk-js` a parent directory. Naming an excluded directory or file on the command line, as in `chk-js jscf tests/<module>/`, checks it anyway for that run.

## Where this fits

`/lazy-js.install` plants the four wrappers and the shared ESLint and TypeScript base configs, and `/lazy-js.audit` checks they are wired up; both are covered in the install-and-audit chapter. The rules that say what `jscf`, `tsc` and `eslint` enforce live in the discipline chapter, and the agents that fix findings and perform the review live in the agents chapter.

If your repo has its own check and test aggregator, you can declare it once as `js.check_cmd` and `js.test_cmd`. Claude then uses it in place of `chk-js` and `tst-js`, including for the review phase. If a bootstrap script sets up your environment, `js.env_source` makes `chk-js`, `tst-js` and `prf-js` source it before they run; `/lazy-js.install` records it when it finds a recognised script. `review` does not source it.

## How a check run flows

### The chk-js all pipeline

#### The phase chain

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  chkJsAllStart["chk-js all starts"]
  jscfPhase{"jscf passes?"}
  cmpPhase{"cmp passes?"}
  tscPhase{"tsc passes?"}
  eslintPhase{"eslint passes?"}
  allPhasesPassed["Done: all phases passed"]
  chainAborted["Fail: chain aborted at the failing phase"]

  chkJsAllStart -->|run first phase| jscfPhase
  jscfPhase -->|pass| cmpPhase
  jscfPhase -->|fail| chainAborted
  cmpPhase -->|pass| tscPhase
  cmpPhase -->|fail| chainAborted
  tscPhase -->|pass| eslintPhase
  tscPhase -->|fail| chainAborted
  eslintPhase -->|pass| allPhasesPassed
  eslintPhase -->|fail| chainAborted

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class chkJsAllStart entry
  class jscfPhase guard
  class cmpPhase guard
  class tscPhase guard
  class eslintPhase guard
  class allPhasesPassed success
  class chainAborted error
```

#### The node_modules gate

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  runNodeModulesGate["tsc and eslint reach the node_modules gate"]
  checkUsable{"node_modules usable? Checker tools present, every requirement in package.json met, freshness stamp not consulted"}
  checkNodeVersion{"Running Node is the one the project asks for?"}
  checkProtectedMode{"Protected mode on?"}
  checkBootstrapFallback{"bootstrap-fallback is false?"}
  installNodeModules["Install node_modules through cfg-js"]
  proceedWithModules["Proceed with node_modules"]
  stopGate["Stop"]

  runNodeModulesGate -->|check| checkUsable
  checkUsable -->|usable, used as it is| proceedWithModules
  checkUsable -->|missing or unusable| checkNodeVersion
  checkNodeVersion -->|no| stopGate
  checkNodeVersion -->|yes| checkProtectedMode
  checkProtectedMode -->|yes| stopGate
  checkProtectedMode -->|no| checkBootstrapFallback
  checkBootstrapFallback -->|yes| stopGate
  checkBootstrapFallback -->|no| installNodeModules
  installNodeModules -->|proceed| proceedWithModules

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px

  class runNodeModulesGate entry
  class checkUsable,checkNodeVersion,checkProtectedMode,checkBootstrapFallback guard
  class installNodeModules action
  class proceedWithModules success
  class stopGate error
```

### Standalone runners outside the pipeline

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  chkJsAllPipeline["chk-js all pipeline"]
  reviewPhase["review (standalone phase)"]
  pchPhase["pch (standalone phase)"]
  tstJsRunner["tst-js (separate runner)"]
  prfJsRunner["prf-js (separate profiling runner)"]
  nodeRuntime["node"]
  pythonRuntime["Python"]
  nearestTestsDirectory["nearest tests directory"]
  nodeModules["node_modules"]

  chkJsAllPipeline -->|excludes| reviewPhase
  chkJsAllPipeline -->|excludes| pchPhase
  chkJsAllPipeline -->|excludes| tstJsRunner
  chkJsAllPipeline -->|excludes| prfJsRunner
  tstJsRunner -->|needs| nodeRuntime
  tstJsRunner -->|needs| pythonRuntime
  pythonRuntime -->|finds| nearestTestsDirectory
  prfJsRunner -->|needs| nodeRuntime
  tstJsRunner -->|never needs| nodeModules
  prfJsRunner -->|never needs| nodeModules

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class chkJsAllPipeline entry
  class reviewPhase,pchPhase,tstJsRunner,prfJsRunner,nodeRuntime,pythonRuntime,nearestTestsDirectory action
  class nodeModules error
```
