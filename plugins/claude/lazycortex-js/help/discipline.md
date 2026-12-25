---
chapter_type: block
summary: "The path-scoped rules and canon guidelines that constrain how Claude writes JavaScript - style, documentation blocks, comments, tests and the check pipeline."
diagram_spec:
  anchor: "How the pieces connect"
  request: "Flow showing the four path-scoped rules (style, docblocks, tests, failing-tests) each loading when a matching file is touched, pointing to the five canon guidelines they summarise (coding, documenting, comment, testing, checking) via the guidelines index, with the project overlay in docs/guidelines/js read after the canon and winning on conflict."
source_skills:
  - lazy-js.checking-guidelines
  - lazy-js.coding-guidelines
  - lazy-js.comment-guidelines
  - lazy-js.docblocks
  - lazy-js.documenting-guidelines
  - lazy-js.failing-tests
  - lazy-js.guidelines-index
  - lazy-js.style
  - lazy-js.testing-guidelines
  - lazy-js.tests
last_regen: 2026-12-25
source_sha: a5adc623ddf1618075224da9a3af5f400e84447e
surface_sha: 892819992799a997e211de7a76cf06d55b8a6c69efbd4a058d8f8186c70fa642
---
# Discipline: how Claude writes JavaScript in your project

Plain JavaScript with no build step has nothing between the editor and the browser to enforce a style. This block is what fills that gap on the writing side. Four short rules load into Claude's context the moment it touches a matching file, and five longer guideline files hold the full canon those rules summarise. The result is that Claude writes JavaScript in one consistent style, documents it the same way every time, writes tests in one shape, and runs the same checks in the same order, without you restating any of it per session.

## What's in this block

**Style rule (`lazy-js.style`).** Loads whenever Claude reads or edits a `.js`, `.mjs` or `.cjs` file. It is the list of the most-violated style points: 2-space indentation, a line limit set by the `max_line_length` setting in your `package.json`, double quotes, semicolons, spaces inside brackets and braces, braces on every body with `else` and `catch` on their own line, `const` by default, strict equality, boolean conditions instead of truthiness tricks, named exports only, visibility in the name (`#private`, `_protected`, public), classes preferred over loose module functions, no module-level mutable state, and `async` / `await` with the `Async` suffix. It also covers marker comments (`opt:`, `limit:`, `Decision:`, `guard:`), the `Contract:` and `Domain(...)` knowledge blocks, and the waiver comment required for any exemption. The same rule carries the Verification Order (below) and the hard prohibitions: never run `eslint`, `tsc`, `node --check` or `node --test` directly, never run a profiler directly (profiling goes through `prf-js <script> [args]`, which runs the program at low priority and prints a summary), never relax a checker rule without your explicit approval for that exact change, never fix a bug before a test reproduces it, and never write a source file in a language other than English. A few further habits ride on the same rule: the whole project is left clean, so a checker finding anywhere keeps the work open, whether or not the change opened its file and whether or not it predates the change (it is fixed, or waived with a real reason where the check allows a waiver, and a `note:` line counts as a finding); no alias, wrapper or re-export is left for a renamed symbol unless you asked for one; no production code (an extra `export`, an injection parameter) exists only for a test; and a pending `chk-js review` is never left undecided.

**Documentation-block rule (`lazy-js.docblocks`).** Loads on the same JavaScript files. It sets the shape of the JSDoc block above every class, function, method, accessor, field and type: `/**` and `*/` on their own lines, the block glued to its declaration, external behaviour only, types only inside the tag braces, tags rather than prose sections, and modifier tags (`@protected`, `@override`, `@abstract`) wherever they apply. Its central instruction is that Claude does not write these blocks by hand: it dispatches the `lazy-js.docblock-writer` agent, which applies the full documenting canon. The rule also protects your markers: `TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `guard:`, `limit:`, `Decision:` and `Domain(...)` comments are never stripped, reworded or relocated while surrounding blocks are edited.

**Test rule (`lazy-js.tests`).** Loads on `tests/**/*.test.js`, `tests/**/*.test.mjs` and `tests/**/*.test.cjs`. Tests run on `node:test` with `node:assert/strict`. The rule fixes where tests live (`tests/<module>/`, mirroring the source tree), one `describe` per production class, `test` rather than `it`, title length and naming, a purpose comment above every call, one behaviour per test, no `beforeEach` / `afterEach`, mocks through the test context, and a message on every assertion. It also sets isolation and cost expectations: a test never writes to a resource it does not own, tests share no mutable data and pass in any order, real waits are replaced by a mocked clock, and a unit test slower than 0.5 seconds is a finding (`tst-js` lists each one on a `SLOW` line below its summary without failing the run). A test file is checked by naming it, `chk-js all tests/<module>/ -q`, because the seeded settings exclude `tests` from a whole-project run. As with docblocks, Claude does not hand-write tests; it dispatches the `lazy-js.test-writer` agent. A regression test is always written before the fix, run red against the unchanged code first. Editing an existing test follows the failing-tests rule: strengthen freely, weaken only on a named ground.

**Failing-tests rule (`lazy-js.failing-tests`).** Loads on JavaScript files and on `package.json`, `eslint.config.mjs` and `tsconfig.json`. A failing test is treated as a question: Claude decides whether the code or the test is wrong, and asks you when unsure. Strengthening a test is free: a stricter assertion, a new case, a more precise expected value, a new test. Weakening one (softening or deleting an assertion, changing its expected value, validator or tolerance, swapping a real collaborator for a mock so the failing path is no longer reached, deleting a test) needs a ground: a behaviour change you approved, an approved plan that names the change, or a contract or consumer the test checks. The ground is named in the commit message or the build's journal entry, and a weakening with no ground is forbidden and goes to you as a question. Tests marked `DO NOT RELAX` or `INSTANT FAIL` change only with your explicit "yes" naming the test; a ground does not replace it. Taking a test out of the run (`skip`, `todo`, `only`, name patterns, renaming the file, excluding tests from the checkers) also needs your "yes" naming that test. Comments, titles, assertion messages, formatting, and renaming or moving test files with every assertion intact are free. In a job with no operator to ask, a test that needs an ungrounded weakening, a marked-test change or an exclusion stays failing and the job finishes as blocked.

**Coding canon (`lazy-js.coding-guidelines`).** The full reference behind the style rule: formatting, separator and blank-line rules, signature wrapping, imports, classes, methods, options objects, magic literals, enums, async flow, error handling and logging, plus pattern galleries. Claude reads it before any non-trivial change, and always before adding a class, enum, module or directory and before any move, rename or split. Its *Enforcement Map* says which rule is checked by which tool.

**Documenting canon (`lazy-js.documenting-guidelines`).** The full reference behind the docblock rule: per-kind schemas for classes, methods, properties, fields, enums, type definitions and modules, the prohibited and allowed patterns, a pre-return self-check, and good and bad examples. The docblock-writer agent reads it whole.

**Comment canon (`lazy-js.comment-guidelines`).** Purpose comments and guard clauses, the marker comments, `Contract:` comments and `Domain(...)` comments. This is where the clause each marker must carry is defined.

**Testing canon (`lazy-js.testing-guidelines`).** The full reference behind the test rule: the regression-test-first and test-edit policies, tests derived from documented contracts, directory structure and naming, assertions, coverage minimums, the Paranoid Testing Strategy with its nine mandatory test types (the last three derived from `Contract:`, `Domain(...)` and `opt:` markers), isolation and cost, and reusable test patterns for temporary directories and mocked clocks.

**Checking canon (`lazy-js.checking-guidelines`).** The toolchain and the verification order: what `jscf`, `cmp`, `tsc` and `eslint` each check, how the guideline review phase works, what the checks leave out (including the spec catalog in the project root, while a `specs` directory deeper in the tree is still checked), how to profile a program with `prf-js`, how `cfg-js` manages `node_modules`, the `js.env_source` bootstrap, and the `js.check_cmd` / `js.test_cmd` project runners.

**Guidelines index (`lazy-js.guidelines-index`).** The entry point to the five canon files. It tells Claude which file to read for which job (writing code, writing docblocks, writing comments, writing tests, running checks, reviewing style) and explains project overlays.

## How they work together

The rules are short on purpose. They load on every matching file, so they carry only the points that get violated most, and each links to the canon file that holds the full text. When a rule and a canon file disagree, the canon wins. The writer agents (`lazy-js.docblock-writer`, `lazy-js.test-writer`) read the canon whole, which is why the rules tell Claude to dispatch them instead of writing from memory.

**The Verification Order.** The style rule sets the order Claude follows after changes, and the checking canon repeats it. The moment of the work decides the scope:

1. After every task or fix, `chk-js all <file>.js -q` on the edited files (or the module directory when more than three files in one directory changed). Fix every violation before moving on, including ones that predate your edit. `jscf` findings are `note:` lines that leave the exit code at 0, so the output has to be read.
2. When the implementation is complete, after each cycle of review and fixes, and before any commit, `chk-js all -q` over the whole project.
3. `tst-js <module> -q` for the affected module, only after the check before it is clean. The module is a bare name, never a path or a file.
4. `chk-js review`, the guideline review. It prints a manifest and exits 2 while the review is pending; Claude dispatches the `lazy-js.code-reviewer` agent and renders its findings with `chk-js review --render <findings.json>`. A `FAIL` finding blocks the commit. It is not part of `chk-js all`, and it is mandatory at the end of a full cycle of planned work. The review runs as many rounds as the rule of the session or the job calls for.
5. The final gate, once, when everything is finished and nothing is left open: the implementation is complete, the review has run as many rounds as the session or job rule calls for, and every fix is done. Then `chk-js all -q` and `tst-js -q` with no path and no module, with the full output read. Green means both exit 0 and `jscf` ends with a `Success` summary line and printed no `note:` line, because `jscf` reports findings in its output rather than its exit status. It is never run after a single task, a single fix or one review round, or as a pre-commit step.

If your repo declares `js.check_cmd` or `js.test_cmd` in `.claude/lazy.settings.json`, that command replaces `chk-js` / `tst-js` at every step; only the command differs, never the order. The `-q` flag is accepted and changes nothing.

**Project overlays.** Your repo adds its own deltas under `docs/guidelines/js/`, one file per canon file it extends: `coding_guidelines.md`, `documenting_guidelines.md`, `testing_guidelines.md`, `checking_guidelines.md`. Claude reads the canon first and the overlay after it, and the overlay wins on conflict. Keep in the overlay only what is specific to your project (a deferred-import library list, an import alias, the test support modules that go with each kind of class), never a restatement of the canon. `/lazy-js.install` scaffolds the stubs.

**Which one do I reach for?** You do not invoke these members directly. They are loaded by Claude when it touches a matching file. To change what Claude does, change the overlay for a project-specific rule; to see what a rule says, read the matching canon file named in the guidelines index.

## Where this fits

The discipline is the writing-side half of the plugin. The `chk-js` and `tst-js` runners and the `jscf` format checker enforce what the rules ask for, the `prf-js` runner is the one route the rules give for profiling, the writer and reviewer agents carry out the work the rules delegate, and `/lazy-js.install` puts the rules into `.claude/rules/` and the overlay stubs into `docs/guidelines/js/`. The discipline is also the JavaScript counterpart of the Python rules shipped by `lazycortex-python`, so a team using both finds the same rule in the same place.

## How the pieces connect

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  matchingFileTouched["Matching file is touched"]
  styleRule["Rule: style"]
  docblocksRule["Rule: docblocks"]
  testsRule["Rule: tests"]
  failingTestsRule["Rule: failing-tests"]
  guidelinesIndex["Guidelines index"]
  codingGuideline["Canon: coding"]
  documentingGuideline["Canon: documenting"]
  commentGuideline["Canon: comment"]
  testingGuideline["Canon: testing"]
  checkingGuideline["Canon: checking"]
  jsOverlay["Project overlay: docs/guidelines/js"]

  matchingFileTouched -->|loads on path match| styleRule
  matchingFileTouched -->|loads on path match| docblocksRule
  matchingFileTouched -->|loads on path match| testsRule
  matchingFileTouched -->|loads on path match| failingTestsRule

  styleRule -->|points to| guidelinesIndex
  docblocksRule -->|points to| guidelinesIndex
  testsRule -->|points to| guidelinesIndex
  failingTestsRule -->|points to| guidelinesIndex

  guidelinesIndex -->|lists| codingGuideline
  guidelinesIndex -->|lists| documentingGuideline
  guidelinesIndex -->|lists| commentGuideline
  guidelinesIndex -->|lists| testingGuideline
  guidelinesIndex -->|lists| checkingGuideline

  codingGuideline -->|read before, overlay wins on conflict| jsOverlay
  documentingGuideline -->|read before, overlay wins on conflict| jsOverlay
  commentGuideline -->|read before, overlay wins on conflict| jsOverlay
  testingGuideline -->|read before, overlay wins on conflict| jsOverlay
  checkingGuideline -->|read before, overlay wins on conflict| jsOverlay

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef service fill:#1e4a5f,stroke:#4abce2,color:#fff
  classDef sub fill:#2e2240,stroke:#7e63a8,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class matchingFileTouched entry
  class styleRule action
  class docblocksRule action
  class testsRule action
  class failingTestsRule action
  class guidelinesIndex service
  class codingGuideline sub
  class documentingGuideline sub
  class commentGuideline sub
  class testingGuideline sub
  class checkingGuideline sub
  class jsOverlay success
```
