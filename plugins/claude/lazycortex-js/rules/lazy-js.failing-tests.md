---
description: What to do when a JavaScript test fails — judge which side is wrong before touching either, never bend correct code to an outdated test, never edit what a test asserts or exclude it from the run without the user's explicit yes, except to follow a behaviour change the user approved.
paths:
  - "**/*.js"
  - "**/*.mjs"
  - "**/*.cjs"
  - "**/package.json"
  - "**/eslint.config.mjs"
  - "**/tsconfig.json"
---
# Failing tests

A failing test is a question, not an instruction. The answer is the user's whenever it changes what the suite proves.

## 1. Decide which side is wrong

- **The code is wrong** — it breaks a contract that still holds. Fix the code.
- **The test is outdated** — the code changed on purpose and the test still encodes the old contract. Never bend the code to satisfy it. When the user already approved that change, rewrite the test per § 2; otherwise stop, show the test, the intended change it contradicts and the proposed test diff, and ask the user.
- **Unsure which** — ask. Never settle the question by changing either side.

Degrading correct code to turn a test green is forbidden, whatever the form: reverting an intended change, keeping a removed parameter, option, field or code path alive only because a test still uses it, adding a branch for the test's input, hardcoding the expected value.

## 2. Never change what a test asserts without a "yes" naming the test

The line is behaviour, not location. Forbidden without the "yes": editing, weakening or deleting an assertion, its expected value, validator or tolerance; changing a builder or test data so a different scenario runs; replacing a real collaborator with a mock so the failing path is no longer reached; deleting a test or a test file; regenerating tests after a refactor.

Free without asking, because behaviour stays byte-identical: comments, assertion messages, test titles and helper names, formatting; renaming, moving, splitting or merging test files when every assertion survives; repeating a production rename in the tests that import or call the renamed symbol. Adding new test files is always allowed.

Rule of thumb: if the edit could turn a failing test green or a passing one red, it needs the "yes".

**An approved behaviour change carries its tests.** Once the user approved a change to what the code does — a new behaviour or a fix of a wrong one — every test that pins the old behaviour is rewritten to the new one without asking per test, keeping what each case meant. The approval covers the functionality, never the code: a test is never bent to a bug, to a shortcut of the implementation, or to whatever the code happens to do; that is still a stop and a question. Tests marked `DO NOT RELAX` or `INSTANT FAIL` are outside this permission.

## 3. Never take a test out of the run

Forbidden without a "yes" naming the test:

- The `skip`, `todo` and `only` options of `test` / `describe`, and their call forms `test.skip`, `test.todo`, `test.only`, `describe.skip`, `describe.todo`, `describe.only`, `ctx.skip()`, `ctx.todo()`.
- `--test-name-pattern`, `--test-skip-pattern`, `--test-only`, `--test-shard`, passed through a project runner in passthrough mode or written into a `package.json` script the runner calls.
- Renaming or moving a test file so it no longer matches `tests/**/*.test.js` / `*.test.mjs`, or emptying its body.
- Excluding test files from the checkers so a broken test stops being reported: an `exclude` in `tsconfig.json`, an `ignores` entry in `eslint.config.mjs`, an `exclude` under `package.json["lazy-js"]["jscf"]`.
- Running a subset and reporting the suite green.

Being sure the test is wrong is a reason to ask, never a reason to exclude it. The test stays in the run until the user says otherwise.

## 4. Without an operator

A job with no operator in the loop (an expert job, a non-interactive subagent) cannot ask directly. It leaves the test in the run and failing, raises the question through the escalation channel the job already has, and finishes as blocked, never as done.
