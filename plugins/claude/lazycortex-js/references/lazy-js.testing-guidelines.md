---
description: Test structure, naming, assertions, coverage, and test patterns for plain JavaScript projects that adopt these conventions.
size-waiver: "loaded whole by the `lazy-js.test-writer` agent before it writes any test — every section is a rule the test must meet, and the patterns at the end are the forms it copies"
---
# Testing Guidelines
<!-- when: choosing the test runner, assertion or mocking library -->

Test structure, naming, assertions, coverage, and test patterns
for plain JavaScript projects that adopt these conventions.

Tests run on Node's built-in runner: `node:test` for structure and mocking,
`node:assert/strict` for assertions. No third-party test framework, assertion
library or mocking library is used. Test code is plain JavaScript under the same
coding, documenting and comment canon as production code; this document adds only
what is specific to tests.


## Fixing a Bug (regression-test-first policy)
<!-- when: fixing a bug: what to write before the fix, and where the regression test goes -->
- **A bug fix starts with a failing test, not with the fix.** Write a test that exercises the defect and run it against the unchanged code first; it must fail for the cause the report describes. A test that passes before the fix, or fails for an unrelated reason, has not captured the bug and is not a regression test.
- **Only then change production code.** The fix is done when that test passes and the rest of the affected module's suite stays green.
- **Place the regression test where the canon puts it** — `tests/<module>/…/<source>.test.js` for the source file that carried the defect, as one more `test` under the existing `describe`, titled for the behaviour it pins (`<subject>: <variation>`). No `bug-1234.test.js`, no separate regression directory.
- **When a unit test genuinely cannot reach the defect** — it lives in wiring the environment provides, in code that only applies a result to the DOM, or reproduces only through a real external system — say so explicitly, name how the fix was verified instead, and keep the verification reproducible by someone else. "Hard to test" and "needs a builder I'd have to write" are not that case.

## Editing Existing Tests (test-edit policy)
<!-- when: an existing test fails or has to be changed, weakened, skipped or deleted -->
- **Mechanical adaptation to a user-approved contract change is allowed without asking**: signature / parameter updates, a positional argument that became an option, constructor-argument updates, renames following a production rename. Assertions must stay semantically identical; the reviewer verifies the edit is genuinely mechanical.
- **Strengthening a test is free; weakening one needs a ground.** Weakening is softening, retargeting or deleting an assertion, changing its expected value or validator, or deleting a test. A ground is a behaviour change the user approved, an approved plan that names the change, or a contract or consumer the test checks, and it is named in the commit message or the build's journal entry. A test marked `DO NOT RELAX` or `INSTANT FAIL` changes only with the user's approval naming the test. A failing assertion means one side drifted — decide which first. Code that broke a contract still in force is fixed; a test that encodes a contract the code changed on purpose is rewritten on its ground, or, with no ground, shown to the user with the proposed diff and the reason; the code is never bent back to satisfy it. Unsure which side is wrong — ask, never settle it by editing either side.
- **Taking a test out of the run needs the user's approval naming the test.** The `skip`, `todo` and `only` options of `test` / `describe` (and `test.skip`, `test.todo`, `test.only`, `ctx.skip()`, `ctx.todo()`), the `--test-name-pattern`, `--test-skip-pattern`, `--test-only` and `--test-shard` flags, renaming a file so it no longer ends in `.test.js`, and reporting a subset as the suite are all ways of doing it.
- Adding new test files is always allowed.

## Tests from the Documented Contract
<!-- when: deciding what result a test expects, or the code disagrees with its documentation -->
- Documentation blocks are the specification; the implementation may be buggy, incomplete, or wrong. A test verifies documented behaviour: the summary, the description, the guarantees, and each `@param`, `@returns` and `@throws` statement are testable claims.
- Derive expected values from the documented contract, never by reverse-engineering the implementation.
- A test that follows the documented contract and fails is evidence against the code, never a reason to bend the test to it. Whether the code or the documentation drifted is decided under the test-edit policy above.


## Test Directory Structure and file naming
<!-- when: creating a test file: its folder, its name, and how it imports the source under test -->
- Mirror the source code structure in the test directory. A test file takes the name of its source file with `.test` before the extension, examples:
  - `src/billing/invoice.js` → `tests/billing/invoice.test.js`
  - `src/storage/cache/base-cache.js` → `tests/storage/cache/base-cache.test.js`
- Test files are ES modules named `*.test.js`. The runner also collects `*.test.mjs`; that extension is used only for the test of a `.mjs` source.
- The `tests/` tree may be shared with another language's tests (`test_*.py` beside `*.test.js`). Each runner collects only its own files, and a module directory that holds no JavaScript test is not a green JavaScript run: `tst-js <module>` exits `5` there.
- Do not create special test files to make other tests discoverable.
- Do not name test files other than after the source file you are making tests for.
- Do not add any extra files to the test directory that are not directly testing a specific source code file. The one kind of file that is not a test is the shared test support the project overlay declares (see Test Support).
- Do not combine tests for different source code files into a single test file.
  - The one exception is an aggregate test file the project overlay declares: a single file that validates many sibling classes of one module (for example every class a registry lists). The overlay names the patterns that qualify; the classes such a file covers need no test file of their own. It sits at the root of the test directory of the module it covers (`tests/<module>/<aggregate>.test.js` for `src/<module>/`), never in a subfolder.
- Do not put test files directly into the test root: `tests/*.test.js` belongs to no module, and `tst-js <module>` never runs it.
- Use `tests/<module-name>` folders to put test files for a specific module.
- A test file imports the source file it tests directly (`"../../src/billing/invoice.js"`), never through the directory's `index.js`: a test exercises exactly one source file, and no `index.js` is added to a directory for its tests. `jscf` exempts test files from the import-through-`index.js` rule, so the import needs no waiver. Everything else a test needs from the project comes through the directory's `index.js`, as in production code.

## Test Support
<!-- when: several test files need the same builder or check -->
- JavaScript tests have no base test class: a `describe` is a call, not a class, and nothing is inherited. What a base class would carry — shared builders, shared checks — lives in a test support module of exported functions.
- The project overlay (`docs/guidelines/js/testing_guidelines.md`) declares the support modules, where they sit, and which one goes with which category of production class. When the overlay is silent, a test file keeps its builders as functions of its own, above its `describe`, and says nothing is shared.
- A support module holds builders and checks only. It defines no test, has no import-time effect, and keeps no state between tests.

## `describe` Naming
<!-- when: titling a describe, nesting one, or naming an auxiliary subclass for a test -->
- One `describe` per production class, titled with the class name exactly as the code spells it:
  - Example: `describe("Service", …)`, `describe("Store", …)`, `describe("RunContext", …)`.
- The tests of a module of functions sit under one `describe` titled with the module's file name without its extension: `describe("relative-time", …)`.
- `describe` is never nested, and `ctx.test` subtests are not used: the title of a test already carries its subject and variation.
- If you need an auxiliary subclass of a production class for testing another class, name it with numeric suffixes:
  - Example: `Service1`, `Service2`, etc.

## Test Naming

### General Rules
<!-- when: writing the title of a test -->
- A test is declared with `test`; its alias `it` is not used.
- The title is `<subject>` or `<subject>: <variation>`.
- Do **not** repeat the production class name — it is already the `describe` title.
- Keep titles at most 37 characters long.
- Use the colon-and-space `: ` only to separate subject from variation, once per title.
- The subject is written as the code spells it (`rateFor`, `isValid`); the variation is a few lowercase words.
- Use the comment above the test for detail, not a long title.
- Titles are unique within a `describe`.

### Allowed Patterns
<!-- when: titling a test of the constructor, an accessor, toString or an iterator -->
- Initialization: `init: ...`, `init`.
- Accessors: `prop: ...`, with the accessor name as the variation.
- Platform-defined members: `toString`, `toJSON`, `iterator`.
- Functional grouping: `<feature>: <case>`, `<feature>`.

### Variation Rule
<!-- when: deciding whether a test title needs a part after the colon -->
- Use a variation only if multiple cases exist.
```js
test("isect: ok", () => {
  // ...
});
test("isect: fail", () => {
  // ...
});
```

### Examples
<!-- when: looking for samples of right and wrong test titles -->
- Correct:
```js
describe("Matrix", () => {
  test("init: def", () => {
    // ...
  });
  test("add", () => {
    // ...
  });
  test("prop: isValid", () => {
    // ...
  });
  test("spawn: no proto", () => {
    // ...
  });
});
```
- Wrong (repeating the class name, sentences as titles):
```js
describe("Matrix", () => {
  test("Matrix init with defaults", () => {
    // ...
  });
  test("should add two matrices", () => {
    // ...
  });
  test("matrix property isValid returns true", () => {
    // ...
  });
});
```
- Wrong (a variation without variations, a second separator):
```js
test("init: defaults: case1", () => {
  // ...
});
```

## Numeric & Geometry Tests
<!-- when: a test compares fractional numbers or uses a hardcoded number -->
- JavaScript has one number type, so "a float" is a value with a fractional part. Use such values (`250.5`, `0.125`) in math and geometry tests unless specifically testing integer behaviour: whole numbers hide rounding and truncation mistakes.
- Computed fractional results are compared within a tolerance, never with `assert.equal`: `0.1 + 0.2` is not `0.3`. The tolerance is a named constant of the test file.
```js
// Largest difference two computed prices may have and still count as equal.
const PRICE_EPSILON = 1e-9;

assert.ok(Math.abs(price - expected) < PRICE_EPSILON, `expected price ${expected}, got ${price}`);
```
- A hardcoded magic number carries a comment explaining the value.

## Logging in Tests
<!-- when: the code under test logs warnings or errors while the test runs -->
- Do **not** raise the log level to debug around test code.
- If warnings or errors are expected, suppress them for that test only, see the Logging Suppression in Tests Pattern section below.
- When the project has a logger with a temporary-level method, the overlay declares it; a project whose logger is `console` mocks the `console` method.

## Assertions
<!-- when: writing an assert call: which method, which import, what message, how to test for empty -->
- **Assertions are only allowed in unit tests.** Never import `node:assert` and never call `console.assert` in production code — use explicit checks (a guard clause with `throw`, type narrowing) instead.
- Import the strict module, as the default import: `import assert from "node:assert/strict";`. There `assert.equal` and `assert.deepEqual` compare strictly; the `strictEqual` / `deepStrictEqual` spellings and the legacy `node:assert` module are not used.
- Use `assert.equal` for primitives and identity, `assert.deepEqual` for arrays and plain objects, `assert.ok` for a condition that is already a boolean.
- All assertions **must** include a descriptive message as the last argument:
```js
assert.ok(transform instanceof Matrix, `expected a Matrix instance, got ${transform}`);
assert.deepEqual(transform.cells, expectedCells, `expected cells ${expectedCells}, got ${transform.cells}`);
assert.equal(transform.numDim, 2, `expected numDim=2, got ${transform.numDim}`);
```
- Include both expected and actual values in assertion messages when appropriate. How much of its own diff the runtime prints beside a custom message differs between Node versions, so the message is written to be enough on its own.
- Use template literals for dynamic assertion messages.
- The message should clearly indicate what the expected behaviour is.
- **A condition is a boolean in tests too** (see Conditional Statements in `lazy-js.coding-guidelines.md`). Emptiness and absence are compared explicitly, never left to truthiness:
  - Correct: `assert.equal(items.length, 0, …)` — an expected empty array.
  - Correct: `assert.ok(items.length > 0, …)` — an expected non-empty array.
  - Correct: `assert.equal(found, null, …)` — an expected absent value.
  - Wrong: `assert.ok(!items.length, …)`, `assert.ok(items, …)` — an empty array is truthy.

## Test Organization
<!-- when: setting up a test body: builders, hooks, cleanup, tables of cases, throws and rejects, chk-js -->
- One `describe` per production class; add a further `describe` only for a complex setup scenario.
- Group related tests in the same `describe`.
- **Common setup is a builder function the test calls, never a `beforeEach` / `afterEach` hook.** A hook builds its values for every test whether the test needs them or not, and hands them over through variables shared by the whole file; a reader of one test cannot see what it runs on, and one test's mutation reaches the next. A builder is called by the test that needs it, returns a fresh value, and is visible in the test body. It is named with the `make` prefix.
- A builder that creates something to clean up — a directory, an environment variable, a listener — takes the test context as its parameter and registers the cleanup itself with `ctx.after(…)`. The cleanup runs when the test ends, pass or fail, so no test has to remember it. The test context parameter is named `ctx`.
- `before` / `after` at `describe` level are for one case only: expensive read-only setup built once for many tests (see Isolation and Cost).
- Import test generators from the project's `gen` directory when it has one; the overlay declares the import path.
- A test file passes the same `chk-js` phases as production code: the import layout of the coding canon (Node built-ins, then project imports, the `@import` block last, two blank lines before code), a documentation block with `@param` and `@returns` on every builder and helper, a purpose comment on every block, and the formatting rules. `tsc` and `eslint` always cover the tests. The `jscf` settings install seeds list `tests` under `exclude`, so a whole-project `jscf` run passes the tests by and they are checked when named — `chk-js all tests/<module>/ -q`, or a single test file; that is the local check of every test written or edited. One `jscf` check is off for test files by default: magic literals, since a test compares results with the literals it expects. The callbacks of `describe` and `test` are arrow functions of any length; `async` only when the test awaits.
- One behaviour per test. A loop that declares tests from a table of cases is allowed only when every row is the same behaviour over different values and every generated title is unique; unrelated cases are separate tests.
- Test error conditions and edge cases with `assert.throws`, and a rejected promise with an awaited `assert.rejects`. The expectation is a validator object naming the error class and a pattern the message matches:
```js
assert.throws(() => new Matrix({ cells: invalidCells }),
              { name: "RangeError", message: /matrix must be square/ },
              "expected RangeError for a non-square matrix");

await assert.rejects(store.fetchProfileAsync(unknownId),
                     { name: "ProfileError", message: /unknown profile/ },
                     "expected ProfileError for an unknown id");
```
- `assert.rejects` returns a promise: without `await` the test ends before the check runs.

## Test Coverage
<!-- when: deciding how many tests a class needs and whether to test a protected or private member -->
- Aim for comprehensive test coverage.
- Cover the constructor paths, all public methods, all public accessors, and at least **2** edge cases and **2** error conditions per method.
- Test integration between different components.
- Exported module-level helpers and protected (`_name`) methods may be tested directly. Such tests never replace tests of the public contract: public and protected behaviour is always covered through the public API. A `#private` member cannot be reached from a test and is covered only through the members that use it; nothing is exported, and no accessor is added, to change that (see No Test-Driven Production Surface in `lazy-js.coding-guidelines.md`).

### Unit scope
<!-- when: the code to test needs a DOM, browser history or a service worker -->
- Calculation code — a class that takes plain values and returns plain values — is unit-tested in full; it runs unchanged under `node:test` (see Calculation and DOM Application Split in `lazy-js.coding-guidelines.md`).
- Code that needs a DOM, the browser history, a service worker or another browser-only object is outside unit scope: the runner provides none of them, and a hand-built imitation of `document` proves the imitation. Such code is kept thin enough to have nothing to compute, and a defect in it falls under the last clause of *Fixing a Bug*.
- A project whose overlay adds a DOM environment to its test runs brings that code into unit scope; the overlay names the environment and how a test obtains it.

## Paranoid Testing Strategy
<!-- when: listing the test cases for a class: the nine categories to cover -->
Every class under test is covered in **all 9 categories**; none is skipped.

1. **Happy path** — every public method and accessor with valid arguments; every public method gets at least one happy-path test.
2. **Wrong or invalid arguments** — `null`, `undefined`, wrong types, empty strings, empty collections, negative numbers, zero where a positive value is expected. At least 2 per method that accepts arguments. A deliberately wrong type is a rule waiver (see Rule Waivers in Tests).
3. **Boundary values** — the smallest and largest accepted value, one beyond the boundary, single-element collections, `Infinity`, `-Infinity` and `NaN` where numeric, `Number.MAX_SAFE_INTEGER` where an integer is counted. At least 2 per method with numeric or collection parameters.
4. **Error conditions** — every `@throws` entry of the documentation block gets its own test, asserting the exact error class and matching the message pattern, as in the `assert.throws` example of *Test Organization*.
5. **State transitions** — when the class has lifecycle states (initialized → active → closed, etc.), test the valid transitions and attempt the invalid ones.
6. **Operand checks and coercion hooks** — JavaScript has no operator overloading, so this category covers what stands in its place: a method that combines two operands is called with an unsupported operand and must throw `TypeError`, as in *Operand Checks*; `toString`, `toJSON`, `isEqualTo` and `[Symbol.iterator]`, where the class defines them, are tested like any public method.
7. **Documented guarantees and contracts** — every guarantee the documentation block states gets its own test; the `Contract:` blocks are covered per *Knowledge-derived tests*.
8. **Domain mechanics** — the `Domain(…):` blocks, per *Knowledge-derived tests*.
9. **Optimization assumptions** — the `opt:` clauses, per *Knowledge-derived tests*.

## Forbidden Test Patterns
<!-- when: about to assert a default or constant, test a TODO stub, or mock the class under test -->
- Never assert a default or a tuning value. A test that checks a field's default, a `static` class constant, or a number read from a config restates the data instead of proving behaviour; it breaks on every tuning change and catches nothing. Feed the value under test in through the data or a loaded config and assert what the code does with it. Reading a constant to drive the test — advancing a mocked clock by `SettingsStore.SAVE_DELAY_MS` — is not asserting it.
- Never test a stub. A method whose body is a placeholder under a `// TODO:` comment has no behaviour to prove; a test asserting its placeholder value restates the stub, contradicts the documented result and has to be rewritten the day the method is implemented. Write no test for a stub. When a test must exist anyway, its body stays empty under a `// TODO:` comment naming the stub it waits for.
- Never mock the class under test. A mock replaces a collaborator or a piece of the environment; a test whose subject is mocked proves the mock.

## Isolation and Cost
<!-- when: finding out which tests run in parallel and which isolation rules apply to a suite -->

The requirements fall into three groups by what they protect. Safety and cost apply to every suite. Parallel safety applies where the suite runs in parallel — under `tst-js` it always does: every test file runs in a process of its own, several at a time, while the tests inside one file run one after another.

### Safety — every test, every run
<!-- when: a test touches files, the home directory, a cache, a database or a service -->
- A test never writes to a resource it does not own: the working tree, the home directory, the user's caches and config (`~/.cache`, `~/.config`, a tool's own cache), or a real database or service the machine uses for anything else. A test that breaks this damages the developer's environment even when the suite runs one test at a time.
- Code under test often resolves such a resource from the environment — `HOME`, `XDG_CACHE_HOME`, `XDG_CONFIG_HOME`, a connection string, a service URL. The test points every one it reaches at a test-owned target, through a builder that sets the variable and restores it (see the Temporary Directory and Environment Pattern below) or through the config the code reads. A tool the test runs for real gets its cache pointed into the test's own directory the same way.
- A test's files live in a directory it creates under the system temporary directory with `mkdtempSync` and removes in `ctx.after`.

### Parallel safety — where the suite runs in parallel
<!-- when: tests share a store, or a test changes environment variables, globals, timers or mocks -->
- Tests share no mutable data. Sharing a store is allowed: one test database for the run, one common scratch directory. What makes it safe is that each test creates its own records under unique keys or names and reads, asserts and removes only those. A test that counts a whole table, truncates it, rewrites every row, or looks a record up by a fixed id collides with any other test running at the same time. A fixed file name in the system temporary directory is such a fixed id.
- Every test passes in any order. A test that passes only after another one ran is broken already; parallel runs merely make the order random.
- Global state — environment variables, `process` and `console` members, `globalThis`, timers, the current directory — is changed only through a mechanism that restores it, so a change in one test never leaks into the next one in the same process:
  - `ctx.mock.method(object, name, implementation)`, `ctx.mock.getter(…)`, `ctx.mock.fn(…)` and `ctx.mock.timers.enable(…)` — every mock made through the test context is undone when that test ends;
  - `ctx.after(…)` for anything a mock does not cover, an environment variable above all.
  The `mock` object imported from `node:test` is not tied to a test and restores nothing until `mock.restoreAll()` is called; it is not used in a test body.

### Cost — every test
<!-- when: a test starts a process, waits, builds expensive setup, or is reported as SLOW -->
- In-process over out-of-process. Starting a process, opening a network connection or calling a real service costs tens to hundreds of milliseconds per call, and a suite that does it in every test spends most of its time waiting. A test calls the code under test directly. A subprocess, a network call or a real service belongs only in the tests whose subject is that boundary itself — argument parsing, exit codes, the wire format of a response — and a handful of such tests per boundary is enough.
- Expensive setup shared by many tests is built once and reused. A repository with an initial commit, a database schema, a seeded object graph is prepared once — in a `before` hook of the `describe`, into a variable no test reassigns — and then copied, cloned, or wrapped in a transaction rolled back after each test. Rebuilding it from scratch in every test multiplies its cost by the number of tests. The shared copy is never modified in place; each test works on its own clone or inside its own transaction. `after` releases it.
- No real waits. A test of a timeout, a poll interval, a retry delay or a debounce mocks the clock with `ctx.mock.timers.enable({ apis: [ "setTimeout" ] })` (add `"setInterval"`, `"Date"` as the code needs) and advances it with `ctx.mock.timers.tick(ms)`; where the wait happens outside the process, the test sets that window to zero or its minimum through the config or the environment variable the code reads. It never sleeps through the production default; when the code offers no way to shorten the window, that missing knob is the defect to fix.
- A unit test slower than 0.5 s is a finding. A test that takes that long has one of the causes above, and the cause is fixed rather than accepted. `tst-js` names every such test: one `SLOW <seconds>s <file>:<line>:<column> - <title>` line per test that ran longer than 0.5 s, slowest first, directly below the summary line. The line changes neither the counts nor the exit code — acting on it is the reader's job. Passthrough mode prints no such lines.

## Rule Waivers in Tests
<!-- when: a test has to break a coding rule or pass an argument of a deliberately wrong type -->
- A test may break a coding rule under two conditions that must hold together. First, the violation serves the check itself: the test needs a module-level helper, a protected member, an internal state, a file inside another directory, or an argument of a deliberately wrong type that no public surface provides. Second, the only alternative is production code that would exist for the test alone — an extra `export`, an accessor, a hook that no caller needs. A violation that merely saves effort, or one that a legitimate public surface avoids, is not covered and is fixed like any other.
- Every such violation carries a `// waiver:` comment on the line above naming the rule the test breaks and why the test needs it. The checker suppression the violation requires covers that one line — `// @ts-expect-error` or `// eslint-disable-next-line <rule>` directly above it, under the waiver — never the file. A waiver is not a purpose comment: a block that opens with one still starts with its purpose line.
```js
// the call the type checker rejects is the one the guard has to refuse
// waiver: the wrong type is the case under test, and the type checker rightly rejects the call
// @ts-expect-error
const rateForString = () => ladder.rateFor("250.5");
assert.throws(rateForString,
              { name: "RangeError", message: /finite non-negative number/ },
              "expected RangeError for a string total");
```
- The direct import of the file under test (see Test Directory Structure) is part of the canon and needs no waiver.

## Knowledge-derived tests
<!-- when: the code under test carries a Contract, Domain or opt comment, or a change touches one -->
- The knowledge markers in a method body are testable claims, exactly like the tags of a documentation block. Each `// Contract:` block, each `// Domain(…):` block, and each `// opt:` clause yields at least one test.
- **`Contract:`** — one test per guarantee, including a block the class inherits from an abstract declaration: the implementation's documentation block only points at it, so read the base class. The guarantees part of the documentation block mirrors these blocks; it is not a substitute for reading them.
- **`Domain(…):`** — the block is the source of expected values. Work two or three inputs through the formula or rule by hand and assert the code matches; never read the expectation off the implementation. `Domain(unfiled):` counts the same — an unfiled group parks the block's name, not its test.
- **`opt:`** — the clause names the assumption the optimization rests on. The test violates it — change the cached input after the first call, move the source a precomputed table was built from — and asserts the result stays correct or the cache is dropped. A cache with no such test is the classic latent bug: it keeps passing until the code it was built for changes.
```js
// Test that steps the caller adds later do not change an earned rate.
test("rateFor: steps changed", () => {
  const steps = makeSteps();
  const ladder = new DiscountLadder(steps);
  const rateBefore = ladder.rateFor(250.5);

  // break the assumption of the memo: the caller's list grows a step the total has reached
  steps.push({ minTotal: 200.0, rate: 0.5 });
  const rateAfter = ladder.rateFor(250.5);
  assert.equal(rateAfter, rateBefore, `expected rate ${rateBefore} after the list grew, got ${rateAfter}`);
});
```
- When a change touches a `Contract:`, a `Domain(…):` block, or the body of a function in a file, the tests derived from every marker in that file are the re-verification: the review checks they changed with the markers, and a stale assumption fails its test instead of surviving in silence.

## Operand Checks
<!-- when: testing that a method refuses an unsupported operand with TypeError -->
- When testing a method that combines two operands with an unsupported operand, expect the `TypeError` its guard throws. Example:
```js
assert.throws(() => vector.toScaled(invalidFactor),
              { name: "TypeError", message: /finite number.*'factor'/ },
              "expected TypeError for a factor that is not a number");
```

## Sampling and Randomness Testing Notes
<!-- when: the code under test uses random numbers -->
- When testing randomness (e.g., `sampler.resample()`):
  - Assert value ranges (e.g., uniform samples in [0.0, 1.0)).
  - Prefer probabilistic change assertions (value changed with very high probability) rather than strict equality.
  - Avoid replacing `Math.random` unless the test explicitly requires a deterministic behaviour; then mock it through the test context, and prefer handing the code its `rng` option where it takes one.

## `describe` comments
<!-- when: writing the comment line above a describe -->
- Every `describe` has a comment line directly above it describing what is being tested there. A call is not a documentation-block position, so the comment is a `//` line.
- Always start it with the words `Test unit for `, followed by the name of the class or module, and end it with a period.
- Keep it to that one short line.

## Test comments
<!-- when: writing the comment line above a test -->
- Every `test` has a `//` comment line directly above it, as a production member has its documentation block.
- The comment states what behaviour is validated, not just restates the title.
- Always start it with the phrase `Test that ` and end it with a period.
- Keep it to one short sentence; detail that will not fit belongs in the purpose comments of the test body's blocks.

## Checker Mapping
<!-- when: a checker reports a finding in a test file, or asking which check proves a test rule -->
A test file passes every phase of `chk-js` like production code; the table lists what the checkers prove of the rules of this file. The check is the name a `jscf` finding line carries in square brackets. The `jscf` checks of test files ride `check_code_format`, run on `*.test.js`, `*.test.mjs` and `*.test.cjs`, and no waiver lifts them — but for the two placement findings, which a `// waiver: <reason>` on the first line of the file lifts for a test file that legitimately lies outside a test tree. The seeded `jscf` settings exclude `tests` from a whole-project run, so they fire when the test path is named (see Test Organization).

| Rule | Who proves it | Check | Finding or rule |
|---|---|---|---|
| A test file is under `tests/<module>/`, never directly in the test root | `jscf` | `test-location` | `TEST_OUTSIDE_TESTS`, `TEST_IN_ROOT` |
| `describe` is never nested | `jscf` | `test-nested-describe` | `TEST_NESTED_DESCRIBE` |
| `ctx.test` subtests are not used | `eslint` | — | `no-restricted-syntax` |
| A test is declared with `test`, never `it` | `jscf` | `test-alias-it` | `TEST_ALIAS_IT` |
| A title is at most 37 characters, has one `: ` at most, is unique in its `describe` and does not repeat the `describe` title | `jscf` | `test-title` | `TEST_TITLE_LONG`, `TEST_TITLE_SEPARATOR`, `TEST_TITLE_DUPLICATE`, `TEST_TITLE_REPEATS` |
| No `beforeEach` / `afterEach` | `jscf` | `test-hook` | `TEST_HOOK` |
| The `mock` object imported from `node:test` is not used in a test body | `jscf` | `test-mock-global` | `TEST_MOCK_GLOBAL` |
| `// Test unit for ….` above every `describe`, `// Test that ….` above every `test` | `jscf` | `test-comment` | `TEST_NO_UNIT_COMMENT`, `TEST_NO_TEST_COMMENT` |
| Every assertion carries a message | `jscf` | `assert-message` | `TEST_ASSERT_NO_MESSAGE` |
| `assert.throws` / `assert.rejects` take a validator object with `name` and `message` | `jscf` | `throws-validator` | `TEST_THROWS_VALIDATOR` |
| `assert.rejects` is awaited | `eslint` | — | `no-restricted-syntax` |
| The strict assertion module only; no `…Strict…` spellings | `eslint` | — | `no-restricted-imports`, `no-restricted-properties` |
| No assertion module and no `console.assert` in production code | `eslint` | — | `no-restricted-imports`, `no-restricted-syntax`, `no-restricted-properties` |
| `!items.length` and a `length` / `size` used as a condition | `eslint` | — | `no-restricted-syntax`, `no-implicit-coercion` |
| A test file is type-checked like production code, so a deliberately wrong argument needs its one-line suppression | `tsc` | — | the compiler's own errors |
| A suppression in a test has its waiver and names its rule | `jscf` | `suppression` | `SUPPRESSION`, `SUPPRESSION_NO_RULE`, `SUPPRESSION_BANNED` |
| A test slower than 0.5 s is named | `tst-js` | — | the `SLOW` lines |

### Test Rules Left to the Review Phase
<!-- when: reviewing tests for what no checker reports -->

What only the review phase judges (`chk-js review`, the checklist of `lazy-js.code-reviewer`):

- **Structure and naming** — the mirror of the source path, one source file per test file, no stray file under `tests/`, the rules of a support module, one `describe` per production class titled with its name, a variation only where several cases exist, a comment that says more than the title.
- **The test body** — one behaviour per test, builders in place of hooks and their cleanup through `ctx.after`, `before` / `after` only for expensive read-only setup, expectations taken from the documented contract and from the knowledge blocks, a tolerance for fractional results, what an assertion message says, a non-boolean value handed to `assert.ok`, logging in tests, the two conditions of a rule waiver.
- **Coverage** — the constructor paths and public members, the counts of edge and error cases, the nine categories, a test per `Contract:`, `Domain(…):` and `opt:` block, and the forbidden patterns: an asserted default or tuning value, a tested stub, a mocked subject.
- **Isolation and cost** — resources a test does not own, shared mutable data, order dependence, global state changed without a restoring mechanism, a real wait, an out-of-process call where an in-process one proves the same.
- **The test-edit policy** — a weakened, retargeted or deleted assertion, and a test taken out of the run by an option, a flag, a rename or a checker exclusion.

One rule of this file is checked by no phase: *Fixing a Bug* orders the work — the failing test before the fix — and an order of work leaves no trace in the files a check or a review reads.




# Test Patterns

## Test File Pattern
<!-- when: looking for a sample of a complete test file -->
```js
import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { DiscountLadder } from "../../src/pricing/discount-ladder.js";

/**
 * @import { LadderStep } from "../../src/pricing/discount-ladder.js"
 */


// Largest difference two computed prices may have and still count as equal.
const PRICE_EPSILON = 1e-9;


/**
 * Make the steps of a two-step ladder.
 *
 * @returns {LadderStep[]} The steps, lowest threshold first.
 */
function makeSteps() {
  return [
    { minTotal: 100.0, rate: 0.05 },
    { minTotal: 500.0, rate: 0.125 },
  ];
}


// Test unit for DiscountLadder.
describe("DiscountLadder", () => {
  // Test that a ladder without a step is refused.
  test("init: no steps", () => {
    assert.throws(() => new DiscountLadder([]),
                  { name: "RangeError", message: /at least one step/ },
                  "expected RangeError for an empty list of steps");
  });

  // Test that a total equal to a threshold has reached that step.
  test("rateFor: on threshold", () => {
    const rate = new DiscountLadder(makeSteps()).rateFor(500.0);
    assert.equal(rate, 0.125, `expected rate 0.125 for total 500.0, got ${rate}`);
  });

  // Test that the price is the total less the earned share.
  test("computePrice", () => {
    // 250.5 has reached the 100.0 step only, so 5% comes off: 250.5 * 0.95 = 237.975
    const expected = 237.975;
    const price = new DiscountLadder(makeSteps()).computePrice(250.5);
    assert.ok(Math.abs(price - expected) < PRICE_EPSILON, `expected price ${expected}, got ${price}`);
  });
});
```

## Temporary Directory and Environment Pattern
<!-- when: looking for a sample of a builder that makes a temp directory and sets an env variable -->
```js
/**
 * Make an empty configuration directory and point the store at it for one test.
 *
 * @param {TestContext} ctx - Context of the test that owns the directory.
 * @returns {string} Path of the directory.
 */
function makeConfigHome(ctx) {
  // the directory and the variable belong to this test alone
  const configHome = mkdtempSync(path.join(tmpdir(), SCRATCH_PREFIX));
  const prevValue = process.env[SettingsStore.CONFIG_HOME_VAR];
  process.env[SettingsStore.CONFIG_HOME_VAR] = configHome;

  // the test's end puts the variable back and removes the directory, pass or fail
  ctx.after(() => {
    if (prevValue === undefined) {
      delete process.env[SettingsStore.CONFIG_HOME_VAR];
    }
    else {
      process.env[SettingsStore.CONFIG_HOME_VAR] = prevValue;
    }
    rmSync(configHome, { recursive: true, force: true });
  });

  // the test reads and writes under this path
  return configHome;
}
```
The `TestContext` type comes from the type-only block: `@import { TestContext } from "node:test"`.

## Mocked Clock Pattern
<!-- when: looking for a sample of testing a delay or timeout without waiting -->
```js
// Test that a postponed save reaches the disk only after the delay.
test("saveLater", (ctx) => {
  const configHome = makeConfigHome(ctx);
  ctx.mock.timers.enable({ apis: [ "setTimeout" ] });
  new SettingsStore().saveLater("theme", "dark");

  // one millisecond short of the delay nothing is written yet
  ctx.mock.timers.tick(SettingsStore.SAVE_DELAY_MS - 1);
  assert.ok(!existsSync(path.join(configHome, "theme")), "expected no file before the delay ran out");

  // the last millisecond lets the save through
  ctx.mock.timers.tick(1);
  assert.ok(existsSync(path.join(configHome, "theme")), "expected the file once the delay ran out");
});
```

## Logging Suppression in Tests Pattern
<!-- when: looking for a sample of silencing or counting expected log output -->
```js
// Test that a setting never saved is reported once and read as absent.
test("load: not saved", (ctx) => {
  makeConfigHome(ctx);
  const warn = ctx.mock.method(console, "warn", () => {});
  const value = new SettingsStore().load("theme");
  assert.equal(value, null, `expected null, got ${value}`);
  assert.equal(warn.mock.callCount(), 1, `expected 1 warning, got ${warn.mock.callCount()}`);
});
```
With a project logger that has a temporary-level method (see the Temporary State Pattern in `lazy-js.coding-guidelines.md`), the code expected to log runs inside it instead:
```js
logger.runWithLogLevel(LogLevel.CRITICAL, () => {
  // code that is expected to log warnings or errors
});
```
