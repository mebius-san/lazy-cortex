---
description: JavaScript style critical reminders + Verification Order. Triggers on **/*.js, **/*.mjs, **/*.cjs.
paths:
  - "**/*.js"
  - "**/*.mjs"
  - "**/*.cjs"
size-waiver:
  reason: "loaded by a read of any `.js` / `.mjs` / `.cjs` file; the style reminders, the Verification Order and the hard prohibitions are needed together at every edit, and a split would hide the half that was not read"
  max_bytes: 14336
---
# JavaScript style (LLM-read)

Critical JavaScript-discipline reminders for any `.js` / `.mjs` / `.cjs` file. Read the full canon at `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.coding-guidelines.md` before making non-trivial changes; project-specific deltas live at `${CLAUDE_PROJECT_DIR}/docs/guidelines/js/coding_guidelines.md` (overlay — read after canon, overrides on conflict).

## Top-violated style rules

- **2-space indentation**, **line length within `max_line_length`** (the limit `"${LAZYCORTEX_PYTHON:-python3}" <js-cli> config-get jscf --key max_line_length` prints), **double quotes**, **a semicolon after every statement**.
- **Spaces inside brackets and braces**: `[ 1, 2 ]`, `{ key: val }`, `import { readFile } from "node:fs/promises"`; an empty literal has none. Call parentheses are not padded.
- **Braces on every body; `else` / `catch` / `finally` start a line of their own**, never `} else {`. A class's `{` stands on its own line under `class`; every other brace ends its line.
- **Modern forms only** — `const` by default, never `var`; `===`; `??` / `?.`, never a defaulting `||`; `for … of`, never `for … in` or `forEach`; ES modules with full specifiers (`"./types.js"`).
- **A condition is a boolean** — `items.length === 0`, `value === null`; never `!items`, `!value`, `!!x`. `null` is the absent value; `undefined` only what the language produces.
- **Constructor options rule**: every parameter with a default is an option of the destructured options object, the last parameter (`{ mode = RunMode.STRICT } = {}`). Flags, modes, thresholds, resources and callbacks are options everywhere.
- **Visibility is in the name**: `#name` private (the default), `_name` protected with a `@protected` tag, `name` public. Module-level names take no underscore; visibility there is `export`.
- **Named exports only**, written on the declaration. No default export, no renamed import, no import for side effects, no dynamic `import()` (exception: deferred-import libraries per the overlay).
- **No bare `Function` / `object` / `{}`, no `any`** (`*`, `?`) in a type; `unknown` only at a trust boundary (waiver required to exempt). Every parameter and every returned value is typed in the documentation block.
- **No type cast** — `/** @type {T} */ (expr)` needs a waiver; narrow with `instanceof` / `typeof` / `Array.isArray`.
- **Prefer classes over module-level functions** — a recommendation, not a ban. Reach for a class when the functions share state, a namespace, or a lifecycle; a flat module of functions is legitimate for a standalone script or worker that has none of those. Never create a class whose only purpose is to hold unrelated functions.
- **Importing a module has no effect, and no module-level mutable state** — no module-scope `let`; a constant object or array is frozen. Enums are frozen objects in the directory's `types.js`.
- **Every field is declared in the class body**, with its comment and type; none appears by a first assignment in a method.
- **Async**: `async` / `await`, never `.then()` chains; every promise awaited, returned or collected; the `Async` suffix on every function that returns a promise.
- **Guard clauses**: every guard `if` needs a `// guard:` comment on the preceding line.
- **Marker comments carry a clause** — `// opt: <assumption>` for a performance-driven choice, naming what outside the marked lines keeps it correct (every cache, memo, or precomputed table gets one), `// limit: <ceiling>, <upgrade path>` for a deliberate simplification correct at current scale, `// Decision: <chose X, not Y> — <why>` for a real fork neither covers. A bare marker is a `jscf` finding; whether the clause names a real ceiling or fork is the review phase's call. Full marker set: `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.comment-guidelines.md`.
- **Knowledge markers are written proactively** — a significant promise on a public or protected member gets a `// Contract:` block (never on a `#private` helper) with the guarantees of its documentation block synced in the same pass; a domain mechanic, formula, or rule gets a `// Domain(<group>):` block per the project's domain-groups dictionary (`Domain(unfiled):` when no listed group fits — never invent one). Marked at writing time, not left for a later sweep; parked `Domain(unfiled):` blocks are refiled by `/lazy-wiki.knowledge-sweep`. Every `Contract:`, `Domain(…):`, and `opt:` block is also a test target: the test takes its expectation from the block, never from the implementation, and an `opt:` test violates the named assumption.
- **A tool asking for its own marker gets the canon's** — write the canon marker that fits (`limit:` / `opt:` / `Decision:` / `TODO:` / `TMP:` / `guard:`); when nothing fits, keep the tool's marker and tell the user which one you kept and why.
- **No local aliases** — no `const self = this`, no destructuring of `this`, no alias of a field or getter.
- **No useless intermediate variables** — inline anything used once. Justified only for expensive results reused, loop-invariant hoisting, complex multi-step expressions, an access chain two or more objects deep read more than once, a flag recording the result of a call made for its effect, a value a guard checks and the next lines use, an expression that inlined would overrun the line limit, or a complex argument lifted out of a call.
- **Waiver comment** (`// waiver: <reason>`) required for any rule exemption — on the line above, not as a side comment. `// noinspection` stands alone on its line; the explanation goes on the line below.
- **No meaningless code changes for tool warnings** — when code is correct but a checker complains, add a waiver explaining why the code is right and what the checker's limitation is; never restructure working code just to silence a tool.
- **The whole project is left clean, every finding included** — a checker finding anywhere in the project keeps the work open, whether or not the change opened its file and whether or not it predates the change: it is fixed in the same work, or waived with a real reason where its check allows a waiver. A `note:` line is a finding like any other; no finding is left as pre-existing, out of scope or someone else's. A finding stays only on the operator's direct order, never on the decision of whoever does the work.
- **Every code block carries a purpose comment** — a block is any chunk after a blank line inside a body; `// waiver:` is not a purpose comment. `jscf` proves the comment is there; the review phase judges whether it says anything. A constructor's `super(…)` is its own commented block.
- **Read the full guides before adding an entity or refactoring** — before adding a class, enum, module, or directory, and before any move / rename / split / restructure. The trigger is the act itself, never your own judgement that the change is "trivial". These reminders may lag the guides; on conflict the guides win.
- **No compatibility shims without consent** — no alias, wrapper or re-export for a renamed or removed symbol unless the operator asked for it.
- **No production code for tests alone** — no injection parameter, test-mode flag or extra `export` whose only caller is a test.

## Verification Order

The moment of the work decides the scope of each run.

| Moment | Check | Tests |
|---|---|---|
| After every task or fix | local (step 1) | local (step 3) |
| Implementation complete; after a cycle of review and fixes | whole project (step 2) | local (step 3) |
| Before any commit | whole project (step 2) | local (step 3) |
| Final gate (step 5) | whole project | whole suite |

**Project-runner precedence.** The project may declare its own runner: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get js --key <key> --scope merged` prints it for the keys `check_cmd` and `test_cmd`, `null` when none is declared. A declared runner replaces `chk-js` / `tst-js` at every step below. A project rule or a `docs/guidelines/js/*.md` overlay declaring its own runner has the same effect; only the command differs, never the order. `<core-cli>` and `<js-cli>` are the `bin/lazycortex-core` and `bin/lazycortex-js` files under the roots `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_js_locator.py root <plugin>` prints for `lazycortex-core` and `lazycortex-js`.

1. **`chk-js all <file>.js -q`** — the local check (jscf + cmp + tsc + eslint), after every task and every fix, on the files edited; for more than 3 files in one directory, `chk-js all <module-dir>/ -q`. Fix every violation before moving on, including the ones that were there before your edit. `jscf` findings are `note:` lines that leave the exit code at 0 — read the output.
2. **`chk-js all -q`** — the whole-project check: when the implementation is complete, after each cycle of review and fixes, and before any commit — not after a single task or fix. No further work until clean.
3. **`tst-js <module> -q`** — the local tests of the affected module(s), **only** after the check that precedes it is clean. Pass the bare module name (`core`, `billing`), never a path or a file. `tst-js` without a module runs the whole suite, and that form belongs to step 5 alone.
4. **`chk-js review`** — guideline review of the change by the `lazy-js.code-reviewer` agent, covering what no checker proves: whether a purpose comment states a purpose, logical-block separation, naming semantics, overlay conformance. The command prints a manifest and a dispatch directive and **exits 2 while the review is pending**. **You** dispatch the agent it names, then render its findings with `chk-js review --render <findings.json>`. A `FAIL` finding blocks the commit. It is **not** part of `chk-js all`, and green checkers are no reason to skip it.
5. **Final gate** — once, when the whole work is finished: `chk-js all -q` with no path and `tst-js -q` with no module. It starts only when nothing is left open: the implementation is complete, the review has run as many rounds as the rule of the session or the job calls for, and every fix is done. Never after a single task, a single fix, or one review round, and never as a pre-commit step. Read the full output of both; a filtered view (`head`, `grep`, `tail`) hides failures in code the change reaches indirectly. Green means both exit 0 and `jscf` ends with a `Success` summary line and printed no `note:` line — `jscf` reports its findings in its output, never in the exit status; anything red keeps the work open and is reported with the failing names, never presented as passing or dismissed as pre-existing.

Full check semantics + config keys: `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.checking-guidelines.md`.

## Guideline-review cadence

One review dispatch carries the entire guideline canon regardless of how many files it judges — cost is fixed per run, not per file. Batch the scope; do not run the phase per edit.

- **Recommended** — at the end of a logical piece of work, and after a subagent cycle that produced substantial JavaScript. A one-line fix does not earn its own dispatch, a new module does.
- **MANDATORY** — at the end of a full cycle of planned work: the last step of a plan, before reporting the plan complete. Saying so in a summary is not a substitute for running it.
- **Scope the diff to the work, not to the last commit.** The default scope is the working tree against `HEAD`; pass `chk-js review --base <ref>` naming the commit the work started from (for a branch, its merge-base with the integration branch) so the whole unit is reviewed at once.

## Hard prohibitions

- **Never run `eslint` / `tsc` / `node --check` directly** — all style/type validation goes through `chk-js`, which runs the pipeline in order with shared config. `chk-js pch <file>` (JetBrains IDE inspections) is outside `all` and runs only by hand: an expert job never runs it.
- **Never run `node --test` directly** — use `tst-js`. The wrapper verifies the environment, refuses an empty scope and prints a stable summary.
- **Never run `node --cpu-prof` / `node --prof` or another profiler directly** — profile through `prf-js <script> [args]`, which runs the program at low priority and prints a summary.
- **Name only the project's runners when telling the user how to run tests or checks** — `chk-js` / `tst-js` or the declared runner. No alternative suggestions, no environment-setup lines beside them.
- **`-q` on `chk-js` / `tst-js`: accepted, changes nothing** — both runners are quiet by themselves; the flag keeps one command line across the language plugins.
- **Never disable or relax a checker rule without explicit user approval given in this conversation for that exact change** — `package.json["lazy-js"]["jscf"]` overrides, `check_*` set to `false`, `exclude` lists; a rule switched off, an `ignores` entry or a per-path override in `eslint.config.mjs`; `exclude`, a narrowed `include` or a relaxed strictness option in `tsconfig.json`; an edit to the install-managed bases under `cli/eslint/` and `cli/tsconfig/`; disabling a hook or a checker phase. The same holds per line (`// eslint-disable-next-line`, `// @ts-expect-error`); `/* eslint-disable */`, `// @ts-ignore` and `// @ts-nocheck` are never written. Fix the root cause; if the code is right and the checker is wrong, propose a narrow waiver and ask. Existing suppressions are not precedent.
- **Never fix a bug before a test reproduces it.** The test runs red against the unchanged code first, failing for the cause the report describes. When a unit test genuinely cannot reach the defect (environment wiring, DOM-only code, a real external system), say so, name how you verified the fix instead, and keep that verification reproducible. Full policy: `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.testing-guidelines.md` *Fixing a Bug*.
- **Never leave a pending review undecided.** `chk-js review` exiting `2` means a scope has been manifested and nobody has reviewed it. Dispatch `lazy-js.code-reviewer` with the manifest and render its findings, or — when you cannot dispatch it in the current context — ask the operator what to do with this scope. Moving on and mentioning the pending review in a summary is the violation, not the fix.
- **The review runs as many rounds as the rule of the session or the job calls for.**
- **Never write a source file in a language other than English** — comments, documentation blocks, `Domain(…)` / `Contract:` blocks, log and error strings, identifiers, whatever language the project's documents are in. The translation lives in the generated docs; the source stays English.
