---
chapter_type: walkthrough
summary: "Dispatch lazy-python.test-writer against a new class and get a test file that covers all nine Paranoid-Testing categories, verified by tst-py."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How test-writer walks a class"
  request: "Sequence diagram showing: user invokes lazy-python.test-writer for a target class; agent reads plugin canon (testing-guidelines, checking-guidelines, coding-guidelines, comment-guidelines) then project overlay (testing_guidelines.md, checking_guidelines.md, coding_guidelines.md, comment_guidelines.md) then CLAUDE.md ## Testing section; agent identifies test targets (init paths, public methods, properties, documented guarantees, exceptions, operator overloads, Contract: blocks, Domain(...): blocks, opt: clauses); agent writes test file covering all 9 Paranoid-Testing categories; agent runs chk-py per file then chk-py all then tst-py on the module. Show the guideline read order (canon first, overlay second, CLAUDE.md ## Testing third) and the three-step toolchain verification."
source_skills:
  - lazy-python.test-writer
  - lazy-python.testing-guidelines
  - tst
source_sha: d0aad815c4a48db1596691caaf9e2439b8f7535f
surface_sha: 3ab94b7f52608a102de9566aae6999cad1d3f51deb26234518bf6cced281ba52
code_sha: 84a605fd7fa2dd7da50660c70498adc0a6e5c97880573adc3bd5b7ee99821fdf
---
# Generate tests that cover all nine Paranoid-Testing categories for a new class

You've written a new class and it needs tests. The challenge isn't writing any tests — it's writing tests with a consistent shape: one that covers every corner the guidelines demand, names methods correctly, uses the right base class, and passes `chk-py` before `tst-py` ever runs. `lazy-python.test-writer` is the agent that does this: on every dispatch it reads the plugin's canonical testing, checking, coding, and comment guidelines, then reads your project's overlay for each of them, then walks all nine Paranoid-Testing categories — driven by documented behavior in the docstrings and by the knowledge markers embedded in the code itself (`Contract:`, `Domain(…):`, `opt:`) — before producing the file.

This walkthrough takes you from a freshly written class to a verified test file that satisfies every coverage requirement.

## Outcome

After completing this walkthrough you have:

- A test file at the mirrored path (e.g. `src/mymodule/widget.py` → `tests/mymodule/test_widget.py`) that covers all nine Paranoid-Testing categories.
- The file passing `chk-py all -q` (style + type clean) and `tst-py <module> -q`. If a test correctly reflects the documented behavior but the implementation does not satisfy it, that test stays red on purpose, carries no `skip` / `skipif` / `xfail` marker, and the agent's report ends with `Status: blocked` instead of `Status: done`.

## What you need

- `lazycortex-python` installed in your repo (`/lazy-python.install` completed). This deploys `chk-py` and `tst-py` into `cli/` — the tracked copies carry no executable bit on purpose, since a mode-blind git client (obsidian-git on Android, some Windows checkouts) can strip it silently on pull, so run them through the interpreter: `bash ./cli/chk-py` and `bash ./cli/tst-py` from the repo root. Install's Step 2b additionally deploys `~/.local/bin/chk-py` and `~/.local/bin/tst-py`, next to the `cfg-py` and `prf-py` wrappers it puts there too — these are the only files this plugin ever marks executable, since they live outside any git-tracked tree and no mode-blind sync can touch their mode bit. Each one walks up from your current directory to the nearest `cli/chk-py` / `cli/tst-py` and runs it through `bash`, so once `~/.local/bin` is on your `$PATH`, the bare `chk-py` / `tst-py` commands used throughout this walkthrough work from anywhere under the repo.
- A Python class whose public API has docstrings, and — where applicable — knowledge markers in its method bodies. The agent derives every testable claim from docstrings (Summary, Guarantees, Args, Returns, Raises) and from `Contract:` blocks, `Domain(…):` blocks, and `opt:` clauses wherever they appear. A class without docstrings produces shallow tests; a class with a cache or a documented formula but no marker on it simply skips the categories those markers drive — that's not a failure, just nothing to anchor to. If the class has no docstrings yet, dispatch `lazy-python.docstring-writer` first.
- Your source tree following the standard mirrored layout (`src/<module>/<file>.py` → `tests/<module>/test_<file>.py`). The agent mirrors the source tree to place the generated test file. Keep the `test_` prefix: pytest's default file pattern, which install leaves unchanged, does not collect `widget.py` when `tst-py` runs a directory. If your project uses a different layout, declare it in `docs/guidelines/python/testing_guidelines.md`.
- `docs/guidelines/python/testing_guidelines.md` present (created by `/lazy-python.install` Step 5). If it does not exist, re-run `/lazy-python.install` — Step 5 is idempotent and creates the stub without touching other installation artifacts. Overlays written by an older plugin version live directly under `docs/guidelines/`; the agent no longer reads them there. Run `/lazy-core.setup`, which applies the plugin's `002-adopt-python-overlays` migration step and settles each topic. An old overlay moves into `docs/guidelines/python/` when the new path is free, and replaces the file there when that file is only the install stub. An old overlay that is itself only the stub is removed. Both files stay only when both carry real content; `/lazy-python.audit` keeps reporting that pair until you merge it into the new file and delete the old one.
- If your project bootstraps secrets or provider credentials from its own shell script before tests can run, make sure `/lazy-python.install` has recorded it — the skill's Step 7 detects a bootstrap script (`cli/env`, `.env.sh`, or `scripts/env.sh`) and records it as `python.env_source` automatically. With that in place, `chk-py` and `tst-py` source the script before running, so the agent's own verification step and your later `tst-py` runs never execute against a half-configured environment.

## The journey

### Step 1 — Confirm your class has docstrings and knowledge markers

Open the production class file and check that each public method and the class itself has a docstring. The agent reads:

- The class-level docstring for `Guarantees` bullets — each one becomes its own test.
- Each method's `Args`, `Returns`, and `Raises` sections — each `Raises` entry gets a `pytest.raises` test; each `Returns` description drives happy-path assertions.
- Every `Contract:` block in the file — including one the class inherits from an interface declaration, whose own docstring only points at the interface — becomes a test per guarantee.
- Every `Domain(…):` block — the agent works two or three inputs through the formula or rule by hand and asserts the code matches, never reading the expected value off the implementation. `Domain(unfiled):` counts the same; an unfiled group parks the block's name, not its test.
- Every `opt:` clause on a cache, memo, or precomputed table — the agent writes a test that violates the assumption the clause names (the cached input changes after the first call, the source a table was built from moves) and asserts the result stays correct or the cache is dropped.

A method whose body is only a placeholder under a `# TODO:` comment is a stub, and the agent writes no test for it: a test asserting the placeholder value would restate the stub and need rewriting the day the method is implemented. If a test method has to exist anyway, it stays empty under a `# TODO:` comment naming the stub it waits for.

A class with only stub docstrings (`"""TODO"""`) gives the agent nothing to anchor to for categories 1–7. Sparse docstrings produce correspondingly sparse tests, and a cache or documented formula with no marker on it skips categories 8 and 9 entirely.

If the docstrings are thin, stop here and run:

```
Use the lazy-python.docstring-writer agent to write docstrings for src/mymodule/widget.py
```

Come back to this walkthrough once the docstrings are substantive.

### Step 2 — Check the testing overlay declares your base class

Open `docs/guidelines/python/testing_guidelines.md`. Find (or add) the section that maps production-class categories to test base classes. A typical entry looks like:

```markdown
## Base test classes

- Plain classes: inherit from `BaseTest` (module: `tests.base`).
- Model classes (those inheriting from `Model`): inherit from `ModelBaseTest` (module: `tests.model_base`).
- Plugin classes (those inheriting from `Plugin`): inherit from `PluginBaseTest` (module: `tests.plugin_base`).
```

The agent reads this mapping in Step 1 of its own execution (the `## Testing` section of your `CLAUDE.md` is the other place a project may declare it). If neither names a base class for the class's category, the agent uses a `<YourBaseTest>` placeholder and names the missing mapping in its report — you then have to substitute the real base class by hand. Writing the mapping in advance gives you a finished file on the first dispatch.

The same overlay folder can also carry `coding_guidelines.md` and `comment_guidelines.md`. The agent reads those too, because a test file follows the same code style as any source file and the comment guidelines define the `Contract:`, `Domain(…):`, and `opt:` markers the marker-derived tests come from.

You are editing a plain Markdown file that belongs to your project. Write natural-language prose; the agent interprets it the same way it interprets the canonical guidelines.

### Step 3 — Dispatch the agent

Invoke the agent and name the target class or file:

```
Use the lazy-python.test-writer agent to write tests for src/mymodule/widget.py
```

Or target a specific class by name:

```
Use the lazy-python.test-writer agent to write tests for the Widget class in src/mymodule/widget.py
```

The agent's very first action is to write out a step ledger — one line per step, each marked `pending` — before any file read or write. It then re-emits each line as `in_progress` when it enters the step and `completed` when it leaves, so you can follow its progress and a dropped step is visible.

The agent then runs its seven ordered steps:

1. **Read guidelines** — reads the plugin canon (`lazy-python.testing-guidelines.md`, `lazy-python.checking-guidelines.md`, `lazy-python.coding-guidelines.md`, `lazy-python.comment-guidelines.md`), then your project overlay (the matching `testing_guidelines.md`, `checking_guidelines.md`, `coding_guidelines.md`, and `comment_guidelines.md` under `docs/guidelines/python/`, whichever exist), then the `## Testing` section of `CLAUDE.md`. Overlay rules win over the canon on conflict. Outcome: `guidelines-loaded`.
2. **Read production class** — reads the full source file, including `Contract:`, `Domain(…):`, and `opt:` markers in method bodies, and the interface's `Contract:` blocks when the class implements one. Outcome: `read`.
3. **Identify test targets** — enumerates `__init__` paths, public methods, properties, documented guarantees, documented exceptions, operator overloads, and every `Contract:` block, `Domain(…):` block, and `opt:` clause found in Step 2. Outcome: `<N>-targets`.
4. **Write tests** — writes the test file covering all 9 Paranoid-Testing categories (see Step 4 below for what that means). Outcome: `<N>-tests-written`.
5. **Add class and method docstrings** — ensures every test class starts with `"Test unit for "` and every test method starts with `"Test that "`. Outcome: `done` or `already-present`.
6. **Handle implementation-vs-spec mismatches** — if a test correctly reflects documented behavior but the implementation does not satisfy it yet, the agent leaves that test in the run and red — no `skip`, `skipif`, or `xfail` marker, which the `lazy-python.failing-tests` rule forbids without your yes — and names the divergence in its report. It does not delete the test, bend it to match the implementation, or fix production code. Outcome: `none` or `<N>-mismatches-flagged`.
7. **Verify with toolchain** — runs `chk-py all <test_file>.py -q`, then `chk-py all -q` for the full project, then `tst-py <module> -q`. Guideline review (`chk-py review`) is not a step of `chk-py all` at all — it runs on its own cadence, and the agent never touches it; that decision is left to you (see Step 6). Outcome: `clean`, `<N>-violations-fixed`, or `<N>-left-red` — the last only when Step 6 flagged mismatches: the checkers ran, and the `<N>` flagged tests stay red on purpose.

The report then lists one line per step with its outcome word and ends with a `Status: done | blocked` line. It reads `blocked` whenever Step 6 flagged any mismatch, and `done` otherwise.

Watch for the Step 3 outcome line. It tells you the exact test targets the agent found — if the count is lower than you expect, the missing targets are likely undocumented methods or unmarked knowledge blocks.

### Step 4 — Understand what nine-category coverage means

The agent does not stop after happy-path tests. It walks all nine Paranoid-Testing categories for the class:

1. **Happy path** — every public method and property called with valid arguments. At least one test per public surface.
2. **Wrong / invalid arguments** — `None`, wrong types, empty strings, empty collections, negative numbers, zero where a positive value is expected. At least two per method that accepts arguments.
3. **Boundary values** — `min`, `max`, one-beyond-boundary, single-element collections, `float('inf')`, `float('nan')` where applicable. At least two per method with numeric or collection parameters.
4. **Error conditions** — every `Raises` entry in the docstring gets its own `pytest.raises(ExceptionType, match = "...")` test. The agent tests the exact exception type and matches the message pattern.
5. **State transitions** — if the class has lifecycle states (e.g. initialized → active → closed), the agent tests valid transitions and attempts invalid ones.
6. **Operator overloading** — if the class defines `__add__`, `__matmul__`, `__eq__`, or any other operator, the agent tests with wrong operand types and expects `TypeError` via Python's `NotImplemented` protocol.
7. **Documented guarantees and contracts** — every bullet in the class's `Guarantees` docstring section, and every `Contract:` block (including one inherited from an interface declaration), becomes its own test method.
8. **Domain mechanics** — every `Domain(…):` block stating a formula or rule gets a test whose expected values are worked out by hand from the block for two or three inputs, never read off the implementation.
9. **Optimization assumptions** — every `opt:` clause gets a test that violates the named assumption and asserts the result stays correct or the cache is dropped. This is the test that catches a cache outliving the code it was built for.

Categories 1–3 come from the public API surface. Categories 4–7 come from the docstring and the `Contract:` blocks in the code. Categories 8–9 come from the `Domain(…):` and `opt:` markers in the code — a class with no caches, memoized formulas, or documented mechanics naturally produces nothing in those two categories, and that is not a gap to chase.

### Step 5 — Review the generated file

After the agent completes, open the test file at the mirrored path. Check:

- **File name**: the file is `tests/<module>/test_<file>.py`. A file without the `test_` prefix is not collected by `tst-py`, so a green run says nothing about it.
- **Naming**: test class is `Test<ProductionClassName>`, test method names are at most 37 characters, no production class name repeated in method names.
- **Coverage**: scan the nine categories above. Each category should have at least the minimums the guidelines require, where the source has markers or docstring sections to drive it.
- **Tests left red**: any test the agent named in its report as failing against the current implementation (Step 6 outcome `<N>-mismatches-flagged`, `Status: blocked`). These are not errors in the test file — they are signals that the production code does not yet satisfy its own documented contract. Decide whether to fix the implementation or update the docstring; once the fix lands, the test goes green with nothing to remove. The always-loaded `lazy-python.failing-tests` rule governs how you settle it: judge which side is wrong before touching either, and never bend correct code to satisfy an outdated test. Strengthening a test is free. Weakening one needs a ground: a behavior change you approved, an approved plan that names the change, or a contract or consumer the test checks. A test marked `DO NOT RELAX` or `INSTANT FAIL` changes only with your yes naming it, and so does any exclusion from the run, a new `skip` / `skipif` / `xfail` marker included.
- **Assertion messages**: every `assert` statement should carry an f-string message showing both expected and actual values.
- **Public contract through the public API**: the agent may test a private helper directly, but public and protected behavior is never covered only through private helpers.
- **Stubs**: a method that is only a placeholder under a `# TODO:` comment has no test asserting its placeholder value; at most an empty test method waits under a `# TODO:` comment naming the stub.
- **No tests of defaults or tuning values**: a test that checks a field's default, a `_def_*` class constant, or a number read from a config restates the data instead of proving behavior. The canon forbids it; the agent feeds the value in through the data or a loaded config and asserts what the code does with it.
- **Assertion form and docstrings**: plain `assert x == y` (never `self.assertEqual`), empty-collection checks through implicit booleanness (`assert not items, ...`, never `== []`), floats rather than ints in math tests, and a comment on every hardcoded magic number. The class docstring is a multi-line-quote summary starting with `Test unit for `, each method's starts with `Test that `; a single-line `"""..."""` form is flagged.
- **Format checks on the test file**: it passes the same `pcf` format checks as production code — the scaffold's import layout, an annotation on every test method (`tmp_path: Path`, `-> None`), and a `Returns:` section on every helper.
- **Rule waivers**: if a test breaks a coding rule because the check itself needs a private helper or internal state that no public surface reaches, the violation carries a `# waiver:` comment on the line above naming the rule and the reason, and the checker suppression sits on the violating line, never file-wide. A violation that merely saves effort is fixed instead.
- **Isolation and cost**: the canonical testing guidelines (which the agent reads in Step 1) require that a test never writes to a resource it does not own — the working tree, your home directory, user caches and config, a real database — and points anything the code resolves from the environment (`HOME`, `XDG_CACHE_HOME`, a connection string) at a test-owned target, usually through `monkeypatch.setenv` or `tmp_path`. Tests share no mutable data and pass in any order, so the suite stays safe to run in parallel. Tests call the code in-process, build expensive shared setup once and clone it, set timeouts and retry delays to their minimum instead of sleeping, and stay under 0.5 s per unit test. A test that breaks one of these is a finding to fix, not to accept.

### Step 6 — Run the suite yourself

The agent ran `tst-py <module> -q` in Step 7. Run it again to confirm the suite is still green in your shell:

```bash
tst-py mymodule -q
```

`tst-py` is the project-local wrapper deployed into `cli/` by `/lazy-python.install`, layered over the plugin's shipped `tst` runner. It takes a directory name under `tests/`, not a file path and not a dotted name — usually the top-level one that matches your source module (e.g. `mymodule` for `src/mymodule/`). `tst` scopes pytest to `tests/<module>/`, and a subdirectory path works the same way: `tst-py mymodule/subpackage` runs `tests/mymodule/subpackage/`. You need that form for a nested source tree, because the pytest settings install adds (`norecursedirs = "*"`) keep pytest from descending into subdirectories on its own; a project that already set `norecursedirs` keeps its own value and behavior. `tst-py all` and a bare `tst-py` (no module argument) are the same whole-suite run over `tests/`, which under those settings collects the files directly in `tests/`, such as aggregator files. Pass a name that has no matching `tests/<module>/` directory and `tst-py` refuses up front, naming the modules that exist under `tests/`, instead of handing pytest a path that isn't there.

If your project declares `python.env_source` (see "What you need" above), `tst-py` sources that script automatically before running pytest — no extra step needed on your part.

If your project aggregates its suites through re-export shims (a `test_all.py` that star-imports every package, plus per-package shim files re-exporting a package's own test classes), the new test class the agent just wrote may get collected twice — once through its own module, once through the aggregator. `tst-py` deduplicates this automatically via its bundled pytest plugin: no setting to enable, nothing to configure. When it removes at least one duplicate you'll see a one-line summary in the output:

```
[lazy-python] deduplicated N re-exported test items
```

If your project has no such shims, no key ever repeats and the line never prints — the run behaves exactly as before.

Inside a git checkout, `tst-py` also never collects tests from a path git ignores — installed third-party packages and build output inside the tested tree stay out of the run — while a path you name on the command line is still collected. `chk-py` treats a directory you name the same way: it checks the Python files under it minus whatever git ignores, and a file you name explicitly is always checked. So the new test file must not sit under an ignored path if you want the agent's verification to reach it.

Every `tst-py` run also loads a CPU-yield plugin. It lowers the priority of the whole pytest process tree (niceness on POSIX, the below-normal priority class on Windows) and caps the automatic worker count of `pytest-xdist` at all CPUs but two, so several test runs going at once — yours and the agent's, or a few agents' — leave the machine responsive. It needs no setting and changes no result, only how politely the run shares the machine.

Three environment variables change how `tst-py` runs; with none of them set, everything above applies unchanged:

- `LAZYCORTEX_TOOL_PYTEST` — the path to the pytest executable to use. The project-venv check is skipped, because you have chosen the environment, and that executable's directory goes first on `PATH` the way an activated venv would put it. A path that names no file is refused before anything runs.
- `LAZYCORTEX_TST_PASSTHROUGH_PY` — set to anything but empty or `0`, it makes `tst-py` the thin endpoint of a project's own test runner that calls it. Every argument goes to pytest exactly as given: no module-name check, no added `-q`, no help shortcut, and the re-export dedup plugin is not loaded, so precisely the tests the caller selects run. Only the CPU-yield plugin is added. You will not need this for the walkthrough above; it matters only if your own runner wraps `tst-py`.
- `LAZYCORTEX_JOB_CACHE_DIR` — you do not set this one: the daemon sets it on every expert job, which runs confined to its checkout and the daemon's write root. When it is non-empty, `tst-py` sends pytest's cache (through an added `-o cache_dir=<dir>/pytest` option that beats the project's own `cache_dir`) and the caches of the other wrapped tools (bytecode, mypy, ruff, pylint, uv) into subdirectories of that directory, so a test run inside a job never writes outside what the job may touch. `chk-py` honours the same variable. Outside a job it is absent and your project's own cache settings apply exactly as before.

The agent's own verification runs `chk-py all` twice (Step 7) but never touches guideline review — `chk-py review` is not a step of `all`; it runs on its own cadence, mandatory at the end of a full unit of planned work and recommended after any subagent cycle that produced substantial Python (a new test file qualifies). Run it yourself once the dispatch is done: `chk-py review --base <ref>` naming the commit your work started from, so a multi-commit unit of work gets reviewed in full instead of only its tail. The command prints a manifest and exits `2` while the review is pending — dispatch `lazy-python.code-reviewer` against that manifest, then render its findings with `chk-py review --render <findings.json>`; a `FAIL` finding blocks the commit exactly like a `pcf` FAIL. Its checks reach categories no automated checker proves on the file the agent just wrote — docstring quality, contract consistency between the new tests and the production signatures they exercise, whether a changed `Contract:`, `Domain(…):`, or `opt:` block got a matching test change, and preservation of any `TODO:` / `TMP:` / `DBG:` / `ref:` markers. Skipping this step leaves the guideline layer — the rules no AST-based checker can prove, like naming semantics and your own overlay clauses — unchecked. `/lazy-python.check-style` (Steps 3–4) covers the same manual-review categories plus the automated `chk-py` gate for a batch of edits, but it does not run `chk-py review` either — that phase is invoked directly, on its own cadence, not through any wrapping skill.

A green run, with the agent's report ending in `Status: done`, means the class is fully covered and the implementation satisfies its contract. A red run, with the report ending in `Status: blocked` and an `<N>-left-red` verification outcome, means the agent found `<N>` divergences between the docstring contract and the implementation. The run fails on exactly those tests, and the class is not done until you settle each one.

### Step 7 — Iterate as the class evolves

When you add a new public method to the class later, dispatch the agent again:

```
Use the lazy-python.test-writer agent to add tests for the new render() method in src/mymodule/widget.py
```

The agent re-reads the guidelines on every dispatch. It will add new test methods alongside the existing ones rather than regenerating the entire file.

## After you're done

The test file lives at the mirrored path and is a stable contract. The `lazy-python.tests.md` rule (auto-loaded on any `tests/**/*.py` edit) reminds Claude to use `lazy-python.test-writer` whenever future edits to the test file are needed — Claude does not hand-edit test files when the agent is available.

When a test in that file later fails, the `lazy-python.failing-tests` rule (loaded with any Python source) applies: Claude decides whether the code or the test is wrong, and asks you when it is unsure. It may strengthen a test freely, weakens one only on a named ground, and asks you when there is none. It never takes a failing test out of the run with `--deselect`, `-k "not ..."`, `--ignore`, a narrowed `testpaths`, or a new `skip` marker without your yes. A job with no operator leaves such a test failing and finishes as blocked.

Run `/lazy-python.audit` at any time to confirm the full installation is intact. Check 7 (`Overlay scaffolding headers`) tells you whether `testing_guidelines.md` and its three sibling overlay files still open with the canonical header; the audit does not validate overlay content beyond that.

Two canon policies shape later work on the file. When a bug turns up in the class, the fix starts with a failing test: dispatch the agent to write a regression test, run it against the unchanged code, confirm it fails for the reported cause, and only then change production code. The test lands as one more method under the existing test class, named for the behavior it pins — no `test_bug_1234.py` and no separate regression directory. And when a contract change you approved forces a test edit, a purely mechanical adaptation (a renamed parameter, a changed constructor argument) needs no extra approval and keeps every assertion semantically identical. Changing an expected value, softening an assertion, or deleting a test is a weakening: it needs a ground, such as that approved change, and the ground is named in the commit message or the build's journal entry. Only a test marked `DO NOT RELAX` or `INSTANT FAIL` requires your explicit yes naming the test.

If a future dispatch produces tests that contradict your project's conventions, the fix is a more explicit rule in `docs/guidelines/python/testing_guidelines.md`, not a hand-edit to the test file. The overlay is re-read on every dispatch; updating it takes effect immediately.

If your project uses an aggregate test file pattern (one file that validates many sibling classes via auto-discovery rather than individual per-class files), declare that pattern in your testing overlay. The agent reads the overlay before deciding whether to create a new file or skip a class it detects is already covered. Separately, `tst-py`'s automatic dedup (Step 6 above) handles the double-collection this pattern causes at run time — the two mechanisms address different problems: the overlay controls whether the agent writes a new file at all, dedup controls whether an already-written class gets counted twice when the suite runs.

Track `docs/guidelines/python/testing_guidelines.md` in version control. When a teammate dispatches the agent and gets tests that violate your project's base-class mapping, the shared overlay is the single place to fix it.

## How test-writer walks a class

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant testWriter as lazy-python.test-writer
  participant pluginCanon as Plugin canon
  participant projectOverlay as Project overlay
  participant claudeMd as CLAUDE.md
  participant toolchain as Toolchain

  user->>testWriter: invoke for a target class

  Note over testWriter,claudeMd: Read order - canon first, overlay second, CLAUDE.md Testing section third
  testWriter->>pluginCanon: 1. read testing-guidelines, checking-guidelines,<br/>coding-guidelines, comment-guidelines
  pluginCanon-->>testWriter: plugin canon
  testWriter->>projectOverlay: 2. read testing_guidelines.md, checking_guidelines.md,<br/>coding_guidelines.md, comment_guidelines.md
  projectOverlay-->>testWriter: project overlay
  testWriter->>claudeMd: 3. read the Testing section
  claudeMd-->>testWriter: Testing section

  testWriter->>testWriter: identify test targets
  Note over testWriter: init paths, public methods, properties,<br/>documented guarantees, exceptions, operator overloads,<br/>Contract: blocks, Domain(...): blocks, opt: clauses
  testWriter->>testWriter: write test file covering all 9 Paranoid-Testing categories

  Note over testWriter,toolchain: Three-step toolchain verification
  testWriter->>toolchain: 1. run chk-py per file
  toolchain-->>testWriter: per-file check result
  testWriter->>toolchain: 2. run chk-py all
  toolchain-->>testWriter: full check result
  testWriter->>toolchain: 3. run tst-py on the module
  toolchain-->>testWriter: module test result
```
