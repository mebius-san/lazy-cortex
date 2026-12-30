---
chapter_type: walkthrough
summary: "Have lazy-js.test-writer produce a test file for a new class from the testing guidelines, then verify it with chk-js and tst-js."
diagram_spec:
  anchor: "Test-writing flow at a glance"
  request: "Sequence of the journey: you dispatch lazy-js.test-writer for a class; it reads the guidelines, overlays and the production file, identifies targets, writes the test file, adds comments, flags contract mismatches (a test that follows the documented contract and fails stays red), then runs chk-js on the test file, chk-js on the whole project, and tst-js on the module, fixing violations in its own test file along the way. Final outcomes: Status blocked only when a contract mismatch was flagged; Status done otherwise, even if violations were found and fixed; when a step cannot be carried out at all, it ends with error: <exact text> instead of a report."
source_skills:
  - lazy-js.test-writer
  - lazy-js.testing-guidelines
  - tst
last_regen: 2026-12-30
source_sha: d0aad815c4a48db1596691caaf9e2439b8f7535f
surface_sha: b071d5cf2f753b1d1c0b02353742d1eca33927b03ef62bc01019434462c8166b
code_sha: ac1c815ff35ccebe5b3b3346d7c477912ab015b3b171afa9e9bebf4ede5cd2ec
---
# Write tests for a new class

You have just written a JavaScript class and want a test file that follows the project's testing conventions instead of a handful of ad-hoc cases. This journey hands that job to the `lazy-js.test-writer` agent, which writes the tests from the `lazy-js.testing-guidelines` canon (plus your overlay), and then proves the result with the plugin's own runners, `chk-js` and `tst-js`.

## Outcome

- One new test file for your class, at the mirrored path under `tests/<module>/`, named after the source file with `.test` before the extension (`src/billing/invoice.js` becomes `tests/billing/invoice.test.js`).
- Tests that cover all nine categories of the paranoid testing strategy: happy path, invalid arguments, boundary values, error conditions, state transitions, operand checks and coercion hooks, documented guarantees, domain mechanics, and optimization assumptions.
- A test file that passes `chk-js` like production code and runs green under `tst-js`, or, where a test follows the documented contract and the code does not, a clearly named red test and a `blocked` report.
- Production code untouched. The agent writes test files only.

## What you need

- lazycortex-js installed in the repo, with `/lazy-js.install` already run, so the `cli/chk-js` and `cli/tst-js` wrappers exist, `node_modules` is in place, and the overlay stubs under `docs/guidelines/js/` are scaffolded. If you have not done that yet, start with the install-and-audit chapter.
- The class you want tested, saved in its source file and carrying its documentation blocks. The agent treats the documentation blocks as the specification, so a class with a missing or vague block gets vague tests. Any `Contract:`, `Domain(...)` and `opt:` markers in the file each produce at least one test.
- Optionally, your project overlay `docs/guidelines/js/testing_guidelines.md` and a `## Testing` section in `CLAUDE.md`. The agent reads both after the canon and lets the overlay win on conflict. The overlay is also where a project declares its shared test support modules.

## The journey

### 1. Decide what the agent will test

Pick one production file. The agent writes one test file per source file, so a request such as "write tests for Parser" maps to one class and one `tests/<module>/parser.test.js`. If your class extends an abstract base or satisfies a type definition, you do not need to mention it; the agent reads those declarations itself because their `Contract:` blocks bind your implementation.

### 2. Dispatch `lazy-js.test-writer`

Ask Claude to write tests for the class, for example "write tests for `Parser` in `src/parsing/parser.js`". The request matches the agent's purpose, so Claude dispatches `lazy-js.test-writer`. Because the agent never modifies production code, the dispatching session commits the new test file together with the code it covers.

The agent opens its answer with a ledger of seven steps, each marked `pending`, and updates each line as it works. You can follow the run against that list.

### 3. The agent reads the canon and your class

The first two steps happen before anything is written:

- **Read guidelines.** It reads the testing, checking, coding, documenting and comment guidelines shipped with the plugin, then your overlays under `docs/guidelines/js/`, then the `## Testing` section of your `CLAUDE.md`. It re-reads all of them on every run; nothing is assumed from memory.
- **Read production class.** It reads your source file in full, any base class or type definition it satisfies, and the existing test file for that source if there is one, so nothing is written twice.

### 4. The agent walks the test categories

This is the part that replaces ad-hoc cases. In the next steps the agent:

- **Identifies test targets** from the coverage minimums and the nine categories: the constructor paths, every public method and accessor, at least two edge cases and two error conditions per method, a test for every `@throws` entry, and a test per `Contract:`, `Domain(...)` and `opt:` marker. It also names what it deliberately leaves out, such as stubs, asserted defaults and tuning values, and code that needs a DOM or other browser-only object.
- **Writes the tests** with the `node:test` runner and `node:assert/strict`, with no third-party framework or mocking library. The rules it follows include these:
  - one `describe` per class, titled with the class name, never nested;
  - titles of at most 37 characters in the `subject` or `subject: variation` shape, without repeating the class name;
  - shared setup in `make`-prefixed builder functions that clean up through `ctx.after`, not `beforeEach` / `afterEach` hooks;
  - a descriptive message on every assertion;
  - fractional values in numeric tests, compared within a named tolerance;
  - temporary files in a directory the test creates and removes itself, and mocked clocks instead of real waits.
- **Adds comments**: a `// Test unit for ClassName.` line above the `describe` and a `// Test that ....` line above every `test`, plus a documentation block on every builder and helper.

### 5. The agent handles mismatches

Expected values come from your documentation blocks and knowledge markers, never from reading the implementation. If a test that follows the documented contract fails against your code, the agent does not bend the test and does not skip it. The test stays in the run, red, and the agent names it in its report and finishes `blocked`. You then decide which side drifted: fix the code if it broke a contract still in force, or change the documentation and test together if the contract changed on purpose. If it is unclear which side is wrong, the guidelines say to ask rather than edit either side.

### 6. The agent verifies with the toolchain

It runs, in order, and fixes what it finds in its own test file:

1. `chk-js all <test-file> -q` for each new test file. This run is the only one that checks test files with `jscf`, because a whole-project run excludes `tests`. `jscf` findings appear as `note:` lines that do not change the exit code, so the agent reads the output.
2. `chk-js all -q` for the whole project.
3. `tst-js <module> -q` for the new tests, with a bare module name and no file path or extension.

If your repo declares its own aggregator as `js.check_cmd` / `js.test_cmd`, the agent uses that in place of the plugin runners.

Verification gate: the steps above end in `clean`, in `N-violations-fixed` after the agent corrected its own findings, or in `N-left-red` when the flagged contract mismatches from step 5 stay red on purpose. When a step cannot be carried out at all, such as a runner that cannot start or a missing production file, the agent ends with `error: <exact text>` instead of a partial report.

### 7. Read the report

The report has one line per ledger step with its outcome word, then a final `Status: done` or `Status: blocked` line. The status reads `blocked` only when step 5 flagged a contract mismatch, so at least one contract-following test is red on purpose. It reads `done` otherwise, including when the agent found and fixed violations in its own test file. Treat that as a finding about your code or its documentation, not as a failure of the run.

### 8. Run the suite yourself

Confirm the result with the same command a teammate or CI would use:

```
tst-js <module> -q
```

Passing tests print nothing, and one summary line follows, such as `1 failed, 14 passed in 0.42s`. If the agent left a test red, you see it here in full. Two other signals matter:

- Tests slower than half a second are listed as `SLOW` lines after the summary. They do not change the exit code, but the guidelines treat a slow unit test as a finding, usually a real wait or an out-of-process call that should be mocked.
- Exit code `5` means the scope has no JavaScript test file, or the files hold no test, so a run that executed nothing is never reported green. Check the path: the file must be `tests/<module>/<source>.test.js`, not directly in `tests/`.

## After you're done

- **Commit the test file with the class it covers.** The agent leaves the test file in your working tree uncommitted on purpose.
- **Ask for the guideline review when you are ready.** The agent does not run it; `/lazy-js.check-style` does, pairing it with the full `chk-js` and `tst-js` gate.
- **Fix bugs test-first.** When a defect turns up later, the guidelines ask for a failing regression test before the fix. Put it as one more `test` under the existing `describe`, titled for the behaviour it pins, in the same test file.
- **Treat existing tests as protected.** Strengthening a test is free. Weakening one, meaning softening, retargeting or deleting an assertion, changing its expected value, or deleting a test, needs a recorded ground: a behaviour change you approved, an approved plan that names the change, or a contract or consumer the test checks. The ground is named in the commit message or the build's journal entry. Without a ground, the proposed diff and the reason are shown to you first. Mechanical edits that follow a contract change you approved, such as a renamed parameter, are fine.
- **Taking a test out of the run always needs your approval.** Using `skip`, `todo` or `only`, running with a name-pattern or shard flag, renaming a file so it no longer ends in `.test.js`, or reporting a subset as the suite requires your approval naming the test. A test marked `DO NOT RELAX` or `INSTANT FAIL` changes only with your approval naming that test.
- **Tune the conventions through the overlay.** To declare shared test support modules, a DOM test environment, or a project logger's temporary-level method, edit `docs/guidelines/js/testing_guidelines.md`. It is your project's own document, and the next dispatch reads it after the canon.

## Test-writing flow at a glance

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant you as You
  participant testWriter as lazy-js.test-writer
  participant sources as Guidelines, overlays and production file
  participant testFile as Test file
  participant runners as chk-js and tst-js

  you->>testWriter: dispatch for a class
  testWriter->>sources: read guidelines, overlays and the production file
  sources-->>testWriter: contents
  Note over testWriter: identifies targets
  testWriter->>testFile: writes the test file
  testWriter->>testFile: adds comments
  Note over testWriter,testFile: flags contract mismatches - a test that follows the documented contract and fails stays red
  testWriter->>runners: chk-js on the test file
  testWriter->>runners: chk-js on the whole project
  testWriter->>runners: tst-js on the module
  runners-->>testWriter: results and violations
  testWriter->>testFile: fixes violations in its own test file along the way
  alt a step cannot be carried out at all
    testWriter-->>you: error: exact text, instead of a report
  else contract mismatch flagged
    testWriter-->>you: report with Status blocked
  else no contract mismatch flagged
    testWriter-->>you: report with Status done, even if violations were found and fixed
  end
```
