---
chapter_type: block
summary: The chk-js, tst-js and cfg-js runners that gate every JavaScript change, and how they find and install node_modules.
diagram_spec:
  anchor: "How a check run flows"
  request: "The chk-js all pipeline: jscf, then cmp, then tsc, then eslint, aborting at the first failing phase; tsc and eslint first verify node_modules and install it through cfg-js unless protected mode or bootstrap-fallback false forbids it; review and pch sit outside the pipeline as standalone phases; tst-js is a separate runner that needs only node."
source_skills:
  - cfg
  - chk
  - tst
  - js_pch.py
  - js_review.py
  - jscf.cjs
  - modules_check.py
  - modules_spec.py
last_regen: 2026-12-02
source_sha: ac13f4604a9e7363bd3c5120df42fe38ec9cf1b9
surface_sha: 85bed42f29cb8ff475437c5d00aabb3a243c5a1fcc39f85308129182dd78c30a
---
# Checkers: one gate for format, syntax, types, lint and tests

JavaScript without a build step has no compiler to say a change is wrong, so the plugin gives you three runners that do. `chk-js` checks code, `tst-js` runs the tests, and `cfg-js` installs the project's `node_modules`. Install plants them in your repo's `cli/` folder, so one command means the same thing for you, for Claude and for CI.

## What's in this block

**`chk-js`** is the checker. `chk-js all` runs the gate in a fixed order and stops at the first phase that fails:

- `jscf` is the plugin's own JavaScript code-format checker. It covers blank lines and separators, comments and knowledge markers, naming, magic literals and line length. It needs only Node, not `node_modules`.
- `cmp` is a `node --check` syntax pass over every `.js`, `.mjs` and `.cjs` file. It also needs only Node.
- `tsc` type-checks the plain JavaScript through its documentation blocks, using your project's `tsconfig.json`. Path arguments are not passed on: the tsconfig decides what is checked.
- `eslint` applies the shipped rule set through your project's `eslint.config.mjs`.

Inside a git checkout, a directory you name stands for the files git knows below it, tracked or untracked but not ignored. A gitignored file is checked only when you name it yourself. When a phase fails, a closing `chk all:` line names it and every phase that did not run after it. The default path is `.`, and `-q` is accepted and changes nothing.

Two phases are standalone. They are deliberately not part of `all`:

- `chk-js review` is the guideline review. It resolves its scope: the current diff plus untracked files, explicit paths, or `--base <ref>` to cover everything since a work-start ref. It writes a manifest and names the `lazy-js.code-reviewer` agent to run against it. It never calls an LLM itself, and it exits 2 while the review is pending. You dispatch the agent, then render its findings with `chk-js review --render <findings.json>`. A FAIL finding blocks the commit like any checker failure; a WARN does not. A scope identical to an earlier review is not manifested again, and its stored findings are rendered. Setting `CHK_REVIEW=headless` makes the command run the agent itself, which suits CI.
- `chk-js pch <file>` runs JetBrains offline inspections through WebStorm or PyCharm. It starts a headless IDE, so it is slow. It is skipped with exit 0 unless the project enables it with a `pch` entry in its `lazy-js` settings, which `/lazy-js.install` sets when it finds a JetBrains IDE.

**`tst-js`** runs the `node:test` suites. `tst-js` and `tst-js all` run every `*.test.js`, `*.test.mjs` and `*.test.cjs` file under `tests/`. `tst-js <module>` runs only `tests/<module>/`. It needs Node and nothing else: it never reads `package.json` or `node_modules`, and it never installs anything. Output is quiet. Passing tests print nothing, each failure prints in full, and one summary line follows, such as `1 failed, 14 passed in 0.42s`. Tests slower than half a second are listed as `SLOW` lines after it, for information only. A scope with no test file, or test files that define no test, exits 5 instead of passing silently. An unknown module is refused, and the message lists the modules that exist. The run lowers its own priority and leaves two CPUs free, so several concurrent runs do not freeze the machine. Calling it from a subdirectory runs the same suite as from the repo root.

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
- When a checker complains and the code is right, fix the root cause or ask. Weakening the `jscf` settings, `tsconfig.json` or `eslint.config.mjs` to silence a phase needs your explicit approval, and so does excluding a test from the run.

The `jscf` exclude list in your project settings is seeded by `/lazy-js.install` (`~archive`, `~sandbox`, `tests`, `vendor/`, `.venv`, `.claude`, `.obsidian/`). Naming an excluded directory on the command line, as in `chk-js jscf tests/<module>/`, checks it anyway for that run.

## Where this fits

`/lazy-js.install` plants the three wrappers and the shared ESLint and TypeScript base configs, and `/lazy-js.audit` checks they are wired up; both are covered in the install-and-audit chapter. The rules that say what `jscf`, `tsc` and `eslint` enforce live in the discipline chapter, and the agents that fix findings and perform the review live in the agents chapter.

If your repo has its own check and test aggregator, you can declare it once as `js.check_cmd` and `js.test_cmd`. Claude then uses it in place of `chk-js` and `tst-js`, including for the review phase. If a bootstrap script sets up your environment, `js.env_source` makes `chk-js` and `tst-js` source it before they run; `/lazy-js.install` records it when it finds a recognised script. `review` does not source it.

## How a check run flows

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  startChkJsAll["chk-js all"]
  runJscf["Run jscf"]
  runCmp["Run cmp"]
  verifyNodeModules{"node_modules present for tsc and eslint?"}
  installAllowed{"Install allowed?"}
  installViaCfgJs["Install node_modules through cfg-js"]
  runTsc["Run tsc"]
  runEslint["Run eslint"]
  pipelineDone["Pipeline done"]
  abortPipeline["Abort at failing phase"]
  standalonePhases["review and pch: standalone phases outside the pipeline"]
  tstJsRunner["tst-js: separate runner, needs only node"]

  startChkJsAll -->|start| runJscf
  runJscf -->|jscf passes| runCmp
  runJscf -->|jscf fails| abortPipeline
  runCmp -->|cmp passes| verifyNodeModules
  runCmp -->|cmp fails| abortPipeline
  verifyNodeModules -->|present| runTsc
  verifyNodeModules -->|missing| installAllowed
  installAllowed -->|allowed| installViaCfgJs
  installAllowed -->|protected mode or bootstrap-fallback false| abortPipeline
  installViaCfgJs -->|installed| runTsc
  runTsc -->|tsc passes| runEslint
  runTsc -->|tsc fails| abortPipeline
  runEslint -->|eslint passes| pipelineDone
  runEslint -->|eslint fails| abortPipeline

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  classDef sub fill:#2e2240,stroke:#7e63a8,color:#fff
  class startChkJsAll entry
  class runJscf action
  class runCmp action
  class verifyNodeModules guard
  class installAllowed guard
  class installViaCfgJs action
  class runTsc action
  class runEslint action
  class pipelineDone success
  class abortPipeline error
  class standalonePhases sub
  class tstJsRunner sub
```
