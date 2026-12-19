---
description: JavaScript test placement, naming, and writing discipline — use the lazy-js.test-writer agent. Triggers on tests/**/*.test.js, tests/**/*.test.mjs and tests/**/*.test.cjs.
paths:
  - "tests/**/*.test.js"
  - "tests/**/*.test.mjs"
  - "tests/**/*.test.cjs"
---
# JavaScript tests (LLM-read)

Critical test-discipline reminders for any `tests/**/*.test.js` file. Tests run on `node:test` with `node:assert/strict`; no third-party test framework. Read the full canon at `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.testing-guidelines.md` before writing or editing any test; project-specific deltas live at `${CLAUDE_PROJECT_DIR}/docs/guidelines/js/testing_guidelines.md` (overlay — read after canon, overrides on conflict).

## Top test placement & naming rules

- **Tests live at `tests/<module>/`** — the test tree mirrors the project's source layout. A class in `<module>/foo/bar.js` has its tests at `tests/<module>/foo/bar.test.js`; no test file sits directly in `tests/`. A test imports the source file it tests directly, not through the directory's `index.js`.
- **Check a test file by naming it** — `chk-js all tests/<module>/ -q`: the seeded `jscf` settings exclude `tests` from a whole-project run.
- **Shared test support is project-specific** — there is no base test class. Which support module of builders goes with which kind of production class is declared in `${CLAUDE_PROJECT_DIR}/docs/guidelines/js/testing_guidelines.md`; the plugin canon hardcodes none.
- **One `describe` per production class, titled with the class name**; never nested, no subtests. A test is declared with `test`, never `it`.
- **Test titles, max 37 chars**: `init`, `prop: <name>`, `<feature>: <variation>`. The colon-and-space separates the subject from the variation, once.
- **A comment line above every call** — `// Test unit for <Class>.` above `describe`, `// Test that <behaviour>.` above `test`.
- **One test per behaviour** — no multi-behaviour tests, no table-driven loop over unrelated cases.
- **No `beforeEach` / `afterEach`** — common setup is a `make…` builder function the test calls; a builder that leaves something behind takes the test context `ctx` and registers its cleanup with `ctx.after(…)`. `before` / `after` only for expensive read-only setup built once.
- **Mocks go through the test context** — `ctx.mock.method`, `ctx.mock.timers`; they are undone when the test ends. The `mock` object imported from `node:test` is not used in a test body.
- **Every assertion carries a message**, with expected and actual values; errors are asserted with `assert.throws` / an awaited `assert.rejects` and a `{ name, message: /…/ }` validator.

Full categories (Paranoid Testing Strategy — 9 mandatory test types, the last three derived from `Contract:`, `Domain(…):`, and `opt:` markers in method bodies), coverage minimums, assertion conventions, builder patterns, unit scope, and project-overlay merging: `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.testing-guidelines.md`.

## Hard prohibitions

- **Never write tests manually — use the `lazy-js.test-writer` agent.** The agent enforces the full canon (Paranoid Testing Strategy 9-category coverage, coverage minimums, assertion conventions, test support per the overlay, special-comment preservation) which is too long to load into this rule body. Hand-writing tests from session-memory of the canon reliably skips at least one of the nine categories; dispatch the agent and let it own the result.
- **A regression test is written before the fix, never after.** A test added once the bug is already fixed proves nothing — it never ran red. Run it against the unchanged code first and watch it fail for the cause the report describes. It lands as one more `test` in the existing `tests/<module>/…/<source>.test.js` for the file that carried the defect, titled for the behaviour it pins — never a `bug-<id>.test.js` or a regression directory. Full policy: the canon's *Fixing a Bug* section.
- **Strengthen an existing test freely; weaken one only on a named ground; never bend code to an outdated test.** The full policy — judging which side is wrong, what counts as a ground, the marked tests that need the user's "yes", what is free, and the ban on excluding a test from the run — is the `lazy-js.failing-tests` rule.
- **Never test a stub** — a method whose body is a placeholder under `// TODO:` gets no test; a test that must exist stays empty under a `// TODO:` naming the stub it waits for.
- **Never add production code for a test** — no extra `export`, accessor or injection parameter; a `#private` member is covered through the members that use it.

## Isolation and cost

Full text with the reasons and the ways to comply: the canon's *Isolation and Cost* section.

### Safety — every test, every run

- **A test never writes to a resource it does not own** — the working tree, the home directory, the user's caches and config, or a real database or service the machine uses for anything else. When the code under test resolves such a resource from the environment, the test points it at a test-owned one.

### Parallel safety — test files run in parallel processes

- **Tests share no mutable data.** A shared test store (a test database, a common scratch directory) is fine when each test creates its own records under unique keys or names and reads, asserts and removes only those; a test never counts, truncates or rewrites a whole collection and never relies on a fixed id or a fixed temporary file name.
- **Every test passes in any order.** No test depends on what an earlier test left behind.
- **Global state is changed only through a mechanism that restores it** — `ctx.mock.*` for methods, getters and timers, `ctx.after(…)` for environment variables and the rest.

### Cost — every test

- **In-process over out-of-process.** A test calls the code under test directly; a subprocess, a network call or a real service is used only where that boundary itself is what the test proves.
- **Expensive setup shared by many tests is built once and reused.** A repository, a database schema, a seeded object graph is prepared once and copied, cloned or rolled back for each test, never rebuilt from scratch in every one.
- **No real waits.** A test of a timeout, poll or retry window mocks the clock with `ctx.mock.timers` or sets the window to zero through config or env; it never sleeps through a production default.
- **A unit test slower than 0.5 s is a finding.** Its cause is one of the above and is fixed rather than accepted. `tst-js` lists each one on a `SLOW …` line below its summary without failing the run; a listed test is fixed, not left.
