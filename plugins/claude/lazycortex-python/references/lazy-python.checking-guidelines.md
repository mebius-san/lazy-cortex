---
description: CLI tools, verification order, and formatter/type-checker/linter configurations for Python projects that adopt these conventions.
---
# Code Checking and QA Tools
<!-- when: finding out what the checking guidelines cover -->

CLI commands, tool configurations, and verification order
for Python projects that adopt these conventions.

## Toolchain
<!-- when: unsure which wrapper runs ruff, mypy, pylint, pytest or cProfile, or where its settings live -->

| Tool   | Purpose                                  | Run by                    |
|--------|------------------------------------------|---------------------------|
| ruff   | Fast linter + style enforcement          | `chk-py`                  |
| mypy   | Static type checking                     | `chk-py`                  |
| pylint | Deep static analysis                     | `chk-py`                  |
| pytest | Test runner                              | `tst-py`                  |
| cProfile | Profiler                               | `prf-py`                  |
| py_compile | Fast syntax / bytecode-compile check | `chk-py` (the `cmp` phase) |

These are the tools the wrappers drive, not commands to type: every one of them runs inside `chk-py` / `tst-py` / `prf-py`, in pipeline order and with shared config. Run the wrappers from the project root; tool configuration lives in `pyproject.toml` under `[tool.ruff]`, `[tool.ruff.lint]`, `[tool.mypy]`, `[tool.pylint]`, and `[tool.pytest.ini_options]`.

## Verification order after changes (MANDATORY)
<!-- when: code has changed and it is time to choose which checks and tests to run -->

After making code changes, **always** verify in this order, with the scope the moment of the work calls for:

| Moment | Check | Tests |
|---|---|---|
| After every task or fix | local (step 1) | local (step 3) |
| Implementation complete; after a cycle of review and fixes | whole project (step 2) | local (step 3) |
| Before any commit | whole project (step 2) | local (step 3) |
| Final gate (step 5) | whole project | whole suite |

Every step goes through the wrappers — `chk-py` orchestrates the canonical pipeline (`pcf` + `toi` + `cmp` + `mypy` + `ruff` + `pylint` + `pyc`) in order with shared config, and `tst-py` applies the project's pytest args and venv; calling the underlying tools directly skips earlier phases and produces misleading findings. `-q` is mandatory on every invocation.

1. **Local check — lint + type-check each changed file**, after every task and every fix:
   ```bash
   bash ./cli/chk-py all <file>.py -q
   ```
   If more than three files in the same module changed, target the module directory instead of one-by-one — `bash ./cli/chk-py all <module-dir>/ -q`.
2. **Whole-project check — full-project lint + type-check**, when the implementation is complete, after each cycle of review and fixes, and before any commit — not after a single task or fix:
   ```bash
   bash ./cli/chk-py all -q
   ```
3. **Local tests**: run the affected modules only **after** the check that precedes them passes, by bare module name — never a path, never a `.py` file:
   ```bash
   bash ./cli/tst-py <module> -q
   ```
   This is the only test run after a task, after a fix, when the implementation is complete, after a cycle of review and fixes, and before a commit. `tst-py` without a module runs the whole suite, and that form belongs to step 5 alone.

Do not run tests before lint and type-check are clean — typing errors mask test failures and create wasted iteration.

### Review Step and Final Gate
<!-- when: tests pass and the work is close to finished: the review step and the whole-suite run -->

4. **Guideline review**: run the reviewer phase once the tests pass — it covers what no checker can (comment density, block structure, naming semantics, guideline conformance):
   ```bash
   bash ./cli/chk-py review
   ```
   Unlike steps 1-3, this one does not belong in the edit loop: it runs at the end of a logical piece of work, and is mandatory at the end of a full cycle of planned work. See `## Guideline review phase` below.

5. **Final gate** — once, when the whole work is finished: `chk-py all -q` with no path and `tst-py -q` with no module argument, the whole project and the whole suite. It starts only when nothing is left open: the implementation is complete, the review has run as many rounds as the rule of the session or the job calls for, and every fix is done. Never after a single task, a single fix, or one review round, and never as a pre-commit step. A whole-suite run started while a finding or a defect is still open is wasted: the fix that follows invalidates it. Read the full output of both; a filtered view (`head`, `grep`, `tail`) hides failures in code the change reaches indirectly. Green means both exit 0 and every phase that ends with a summary line (`pcf`, `toi`, `mypy`) ends with `Success` — `pcf` reports its findings in the summary line, never in the exit status; anything red keeps the work open and is reported with the failing names, never presented as passing or dismissed as pre-existing.
   ```bash
   bash ./cli/chk-py all -q
   bash ./cli/tst-py -q
   ```

## Never disable or relax checker rules without explicit approval (MANDATORY)
<!-- when: about to edit checker settings, an exclude list or a hook so that a finding goes away -->

Silently switching off a check instead of fixing the violations it reports is a serious violation. Never add, extend, or modify anything that suppresses or weakens the checker pipeline without the user's explicit approval, given for that exact change, in the current conversation:

- `[tool.pcf]` / `[tool.toi]` overrides, `check_* = false`, `exclude` / `ignore` lists in `pyproject.toml`;
- pylint / mypy / ruff per-path or per-directory overrides;
- disabling a hook, a checker phase, or a whole subcommand.

This extends the per-line suppression rule (`# type: ignore`, `# noqa`, `# pylint: disable`, `# waiver:` all require approval) to whole-file and whole-directory scopes, where the damage is worse — every future violation in that scope is silently skipped.

When a checker complains: fix the root cause. If the code is right and the checker is wrong, propose a narrowly-scoped waiver and ask. Existing suppressions are not precedent and must not be replicated.

## Checks of the `pcf` phase
<!-- when: reading pcf output: finding format, summary line, exit status, what waivable means -->

`pcf` prints every finding as `<path>:<line>: note: [<check>] <message>` and closes the run with one summary line: `Success: no issues found in <N> source files`, or `Found <M> issues in <K> of <N> source files`; each noun agrees with the number before it (`1 issue`, `1 source file`). `pcf` exits 0 whatever it finds: a finding never changes the exit status, which is 1 only when an explicitly targeted single file fails to parse, so a `pcf` finding never turns `chk-py` red. The summary line, not the exit status, says whether `pcf` is clean, and a finding is still work: it is fixed, or waived where its check allows, before the work is done. The canon files tie a rule to its check by writing the check name (check `indent`). A check marked waivable accepts a `# waiver: <reason>` covering the finding's line; the others never do.

### Table of `pcf` Checks
<!-- when: a pcf finding names a check: what it reports and whether a waiver is allowed -->

| Check | Finding | Waivable |
|---|---|---|
| `line-length` | A code, comment or docstring line longer than `max_line_length`; outside docstrings, a line carrying a URL and a line that starts with a string literal's opening quote are exempt. | no |
| `indent` | A tab in leading whitespace; a one-space indentation step. | no |
| `language` | A letter in a comment or a docstring that belongs to no language of `allowed_languages`. | yes |
| `block-comment` | A block after a blank line inside a function body whose first line is not a purpose comment; a directive such as `# waiver:` is not one. | no |
| `marker-clause` | A marker (`opt:`, `limit:`, `Decision:` and the rest) with nothing after its colon; a `Contract:` line with no guarantee text below it; a `Domain(unfiled):` block; a `Contract:`, `Domain(…):` or `Decision:` block glued to code or to a foreign comment above it, or whose body touches the code below it. | no |
| `cache-marker` | A function or property under a `functools` cache decorator with no `# opt:` clause in the comment block above the decorators. | yes |
| `import-order` | An import block after a block ranked below it, at module level or inside the `if TYPE_CHECKING:` block; in an `__init__.py`, a wildcard import before the `__future__` import or after another import. | no |
| `import-form` | A local (in-function) import; an unnamed relative import (`from . import X`); a wildcard import outside `__init__.py`; an import from an ancestor package, absolute or relative. | local and ancestor imports |
| `import-gap` | A missing or extra blank line between import blocks, inside the `if TYPE_CHECKING:` block, before `from typing import TYPE_CHECKING` or between it and the block; not exactly one blank line between the copyright header and the imports; not exactly two blank lines after the imports. | no |
| `import-layout` | A project or local import of several names not written in the multi-line parenthesised form. | no |
| `import-header` | A file other than `__init__.py` without `from __future__ import annotations` or without an `if TYPE_CHECKING:` block; `TYPE_CHECKING` imported together with other typing names; `from typing import TYPE_CHECKING` not standing directly above its block. | no |
| `magic-literal` | A magic numeric or string literal outside the exempt values and positions; a name-reference string that names nothing in the project; a `pcf-external-callers-may-inline-literals` callers-waiver that is misplaced or has no reason. | yes, except the callers-waiver findings |
| `silent-catch` | A broad handler (`Exception`, `BaseException`, a tuple holding either, a bare `except:`) whose body is `pass` alone. | yes |
| `suppression` | A `# type: ignore`, `noqa`, `# pylint: disable` or `# pylint: disable-next` comment without a waiver. | yes |
| `separator-line` | A separator comment line with a dash count other than 88. | yes |
| `comment-markup` | A run of exactly two backticks on any line. | no |
| `type-cast` | A `typing.cast()` call. | yes |
| `type-ban` | A bare `type`, `type[object]` or `type[Any]`; `Any` outside `*args` / `**kwargs` and dunder methods. | yes |
| `assert` | A statement-leading `assert` in code the project checks for it (`check_assert`). | yes |
| `doc-delimiters` | A one-line docstring; text on the line of the opening or of the closing triple quote. | no |
| `doc-returns` | A function or method declaring a non-`None` return type with neither a Returns nor a Yields section. | no |
| `doc-banned-phrase` | A phrase of `banned_docstring_phrases` anywhere in a docstring body. | no |
| `doc-marker` | A comment marker (`TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `guard:`, `limit:`, `Decision:`, `Domain(…):`) inside a docstring. | no |
| `doc-hidden-name` | A private name in the narrative of a caller-facing docstring; a private label in an `Attributes:` section the project does not exempt. | no |
| `doc-section-order` | A docstring section before one its kind ranks earlier. | no |
| `doc-section-format` | A non-bulleted line in a bulleted section; a bulleted label in a definition section. | no |
| `doc-blank-lines` | A section header with no empty line before it. | no |
| `doc-narration` | An implementation-detail phrase in the Summary, the Scope or any text above the first standard section. | no |
| `doc-accessor` | A property docstring with an Args, Returns or Yields section. | no |

### The Check of the `toi` Phase
<!-- when: a finding is tagged type-only-import -->

The `toi` phase has one check, `type-only-import`: an import whose name is used only inside annotations, and, under `-v`, an empty-reason waiver on such an import. It prints its findings in the same line format and the same summary line as `pcf`.

### Entries of the exclude lists (`pcf`, `toi`, `pch`)
<!-- when: a path must be left out of pcf, toi or pch, or an exclude entry matches too much -->

- An entry of `exclude` in `[tool.pcf]`, `[tool.toi]` or `[tool.pch]` is a substring of a path, so `trials/` leaves out a `trials` directory at any depth.
- An entry that starts with `/` covers that path from the directory of the `pyproject.toml` only: `/specs/` is the `specs` directory in the project root, and `tests/specs/` is still checked. Written without the closing slash, `/specs` also covers `specs_old.py` beside it.
- A path named on the command line is checked although an entry covers it.
- The seeded lists of `mypy`, `ruff`, `pylint`, `toi`, `pcf` and `pch` leave out the project's spec catalog in the root, each in its own tool's spelling: `^specs/`, `./specs`, `^specs/.+`, and `/specs/` for the last three.

## Guideline review phase
<!-- when: deciding whether the guideline review is due now -->

`chk review` is the LLM-side counterpart to the deterministic checkers. `pcf` and `toi` validate what an AST walk can prove; the review phase validates what it cannot — whether a purpose comment actually states a purpose, logical-block separation, naming semantics by prefix, guideline conformance of new or changed code.

**The phase is not part of `chk all`.** One dispatch carries the whole guideline canon — canon, project overlay, every applicable rule file — regardless of how many files it judges, so the cost is fixed per run rather than per reviewed file. Running it inside the edit loop pays that fixed cost on every batch and re-reviews the same file as often as it is touched; batching the scope pays it once. The cadence that follows from this:

- **Recommended**: at the end of a logical piece of work, and after a subagent cycle that produced a substantial amount of Python.
- **Mandatory**: at the end of a full cycle of planned work — the last step of a plan, before the plan is reported complete.
- A green `chk all` is not evidence that the review ran. Nothing in the deterministic pipeline covers these rules.

### Rules Shared Between `pcf` and the Review
<!-- when: a purpose comment or cache marker passes pcf but may still fail the review -->

The purpose-comment rule is split across the two halves. **Presence** is structural and belongs to `pcf`: its `check_block_comments` check (on by default, `[tool.pcf] check_block_comments = false` to disable) flags any block inside a function body whose first line after the blank separator is not a comment, counting `# waiver:` / `# noqa` / `# type:` / `# pylint:` / `# fmt:` / `# noinspection` as directives rather than purpose comments. **Meaningfulness** stays with the review phase: a mechanical presence gate cannot tell `# advance past the header` from `# return the result` above `return result`, and under pressure it breeds the latter. A repo that goes green on `pcf` still needs the review pass over the comments it just grew.

The cache-marker rule is split the same way. `pcf` flags a function or property under a `functools` cache decorator (`cache`, `lru_cache`, `cached_property`) whose comment block directly above the decorator stack carries no `# opt: <assumption>`; a `# waiver: <reason>` covering the first decorator line, with the reach every waiver has, exempts it. Hand-rolled memo dicts and precomputed tables, and whether the clause names the real assumption, stay with the review phase.

### Source-Language and Spec-Link Checks
<!-- when: a language or spec-link finding appears, or allowed_languages or spec_link_paths needs setting -->

The source-language rule is checked the same way, and needs the same second half. `pcf`'s `check_language` check (on by default) reads the `pcf` setting `allowed_languages` — a list of language names, default `["english"]`, printed by `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> config-get pcf --key allowed_languages` (`<python-cli>` is the plugin's `bin/lazycortex-python` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_python_locator.py root lazycortex-python` prints) — and reports any letter in a comment or a docstring belonging to no listed language. Admission is by unicode script, so one entry covers every language written in that script and `russian`, `greek`, `arabic`, `chinese`, `japanese`, `korean` and their siblings are available by name; an unrecognised name narrows the check rather than widening it. Punctuation, digits, symbols, and separator-line drawing belong to no script and always pass, and **string literals are never scanned** — a quoted foreign word is data the code handles. One finding per line names the first offending letter; `# waiver: <reason>` above the line exempts it. What the checker cannot see is prose that is grammatically English but reads as a transliteration, which stays the review phase's call.

The spec-link rule is opt-in. `pcf`'s `spec-link` check reads the `pcf` setting `spec_link_paths`, a list of the project's spec directories such as `["docs/specs/"]`, printed by `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> config-get pcf --key spec_link_paths`; absent or empty, the check is off, and nothing is assumed by default. It reports every path to a `.md` file under one of those directories that appears in a comment or a docstring, one finding per path. A directory matches as the whole start of the path, with or without its trailing slash, and string literals are never scanned. The `<path>#D-NNN` token of a `Decision:` marker passes. Code whose subject is spec paths gets `spec_link_paths = []` in `[tool.pcf.overrides]` for its own paths. A mention of a spec in words, without a path, stays the review phase's call.

### Running the Review
<!-- when: running chk review: its scope, base ref, exit status 2 and rendering of findings -->

- `chk review` builds a manifest (changed files + every applicable guideline layer) and prints the dispatch directive for the `lazy-python.code-reviewer` agent. It does not call the agent itself; it exits `2` while the review is pending, which fails any CI job that runs it.
- **A pending review is a decision, not a status line.** Exit `2` means the scope has been manifested and nobody has reviewed it yet. Resolve it by dispatching the named agent and rendering its findings, or — when dispatching is not possible in the current context — by asking the operator what to do with this scope. Neither an agent-dispatch prohibition nor a green checker run is grounds for passing over it silently; report the blocker and ask.
- Default scope with no arguments: the current diff against `HEAD` plus untracked `*.py`. With arguments: the given paths. `--base <ref>` diffs against that ref instead of `HEAD`, so a unit of work that landed intermediate commits is reviewed whole rather than from its last commit; an unresolvable ref fails the run instead of silently reporting an empty scope.
- The agent writes its findings back as JSON; `chk review --render <findings.json>` prints them in the same severity format as `pcf` and exits non-zero on the highest severity found. A `FAIL` finding blocks the commit, as an unfixed `pcf` finding does; a `WARN` does not.
- `CHK_REVIEW=headless` makes `chk review` invoke the agent itself (`claude -p`) and render in one pass — for CI, opt-in, never the default.

## Ruff
<!-- when: running or configuring ruff, the rf phase -->

- Fast linter written in Rust; covers most format rules plus a large slice of pylint / pyflakes / isort.
- Catches import order, unused names, and the pyflakes / pycodestyle slice of the style canon.
- Phase `rf` of `chk-py`; it runs in the `all` sequence after `mypy` and before `pylint`. Run the phase alone as `chk-py rf <path> -q`.
- Configuration lives under `[tool.ruff]` and `[tool.ruff.lint]` in `pyproject.toml`.
- The phase reports findings only; fixes are made by hand in the source.

## MyPy
<!-- when: running or configuring mypy, or a protected-access error appears -->

- Strict static type checking. Catches type-narrowing mistakes ruff/pylint miss.
- Configuration in `[tool.mypy]` in `pyproject.toml`.
- Phase `mypy` of `chk-py`, run alone as `chk-py mypy <path> -q`. The first run on a cold cache is slow; subsequent runs are fast.
- The `protected-access` error code comes from the mypy plugin `cli/mypy/protected_access.py`, which install places next to `chk-py`. It fires on an access to a `_member` from a class outside the owner's hierarchy; dunder and sunder names, the namedtuple API of a namedtuple class, and files on a path listed in `[tool.protected_access] exempt_paths` (by default `**/tests/**/*.py`, every file under a `tests` directory inside the project) are exempt.
- Suppress it only per line, as `# type: ignore[protected-access]  # <reason>`; the `<reason>` states why the access is legitimate.

## PyLint
<!-- when: running or configuring pylint -->

- Deeper analysis than ruff (control-flow inspection, attribute-existence checks, doc / naming rules).
- Slower than ruff; it is the last phase of the `all` sequence, so trivial style errors are already gone when it runs.
- Configuration in `[tool.pylint]` in `pyproject.toml`.
- Phase `pylint` of `chk-py`, run alone as `chk-py pylint <path> -q`.

## Py-compile
<!-- when: checking only that files parse and compile, the cmp phase -->

- Fast syntax / bytecode-compile check of every `.py` file under the given paths.
- Phase `cmp` of `chk-py`, third in the `all` sequence; run alone as `chk-py cmp <path> -q` to confirm "this parses and compiles" without running the test suite or the heavy type-check phases.
- Does NOT perform type checking, style linting, or import availability validation.
- Writes no bytecode into the project tree: the compiled files go to a scratch directory that is removed afterwards.

## Stray bytecode (pyc)
<!-- when: the pyc phase reports a __pycache__ directory, or Python is started with -I -->

Python keeps bytecode next to the code, in `__pycache__/`, unless `PYTHONPYCACHEPREFIX` sends it elsewhere. A synced working copy (Dropbox and the like) then carries that bytecode to every machine.

- A call of Python with `-I` passes `-X pycache_prefix="$PYTHONPYCACHEPREFIX"`: `-I` ignores every `PYTHON*` variable, and without the flag the bytecode lands next to the code.
- The project venv carries `00-lazy-python-bytecode.pth` in its `site-packages`, written by `cfg-py` and by `/lazy-python.install`: at every start of the venv's interpreter, `-I` included, it sets the bytecode prefix to `${XDG_CACHE_HOME:-$HOME/.cache}/python-bytecode` unless one is already set. A run of another interpreter is not covered; the `pyc` phase catches what it leaves.
- Phase `pyc` of `chk-py`, last in the `all` sequence; run alone as `chk-py pyc -q`. It checks the whole project, whatever paths are given.
- The phase fails on every `__pycache__` directory of the project outside `.git/`, `node_modules/`, the venv (`.venv/`, or `[tool.lazy-python].venv` when it lies inside the project), a directory git ignores as a whole, a nested repository or submodule, and the paths of `[tool.mypy].exclude`, `[tool.ruff].exclude`, `[tool.ruff].extend-exclude` and `[tool.pylint].ignore`. An entry without `/` matches a path component by name; an entry with `/` matches a project-relative path prefix, and a leading `./`, ruff's way to name a path of the project root, is read the same way.
- The failure lists the directories and names the cause; with `PYTHONPYCACHEPREFIX` unset it also advises setting it. Fix the call that wrote them, then delete the directories.
- `stray-pycache-check = false` under `[tool.lazy-python]` in `pyproject.toml` turns the phase off; absent or `true`, it runs.

## Type-only imports (toi)
<!-- when: running the toi phase or reading its output -->

- Detects imports referenced **only** inside type annotations — candidates for a `if TYPE_CHECKING:` block. Invoked as `chk toi <path>` (project runner) and in the `all` sequence.
- Scans directories (pass a directory, not a single file); reports one `note` per finding at the import statement's line, tagged `[type-only-import]`, and closes the run with the summary line of `pcf` (§ Checks of the `pcf` phase). A file that uses `TYPE_CHECKING` without `from __future__ import annotations` gets a `warning:` line of its own, which the summary does not count.

### Waiver comments
<!-- when: toi flags an import that is needed at runtime -->

Some imports *look* type-only but must stay at runtime — any library that resolves annotations at runtime makes them statically invisible to `toi` (`inspect.signature(eval_str = True)`, `typing.get_type_hints`, pydantic, FastMCP / FastAPI parameter schemas). Silence a false positive with the ecosystem-standard `# waiver: <reason>` comment (same convention as `pcf`):

- **Above the import** — `# waiver: <reason>` on the line directly above silences that import. For a multi-line `from x import ( … )`, a waiver above the `from x import (` header silences **every** name in the block; a waiver above a single name inside the parens silences **only that name**.
- **Inline on a name** — a trailing `# waiver: <reason>` to the right of a name inside the parens silences **only that name**; inline on the `from x import (` header silences the whole block.
- **Multi-line reason** — the `# waiver:` line plus any contiguous `#` comment lines directly below it form one waiver block.
- **Non-empty reason required** — a bare `# waiver:` with no reason does **not** silence the finding (consistent with `pcf` and `lazy-core.audit`, where an empty waiver is a failure).
- **Reporting** — silenced findings are quiet by default; `chk toi <path> -v` (verbose) prints a `waived: N` count and flags any empty-reason `# waiver:` markers as `invalid waiver`.

```python
# waiver: EntityFieldValue is resolved at runtime by FastMCP (inspect.signature
# eval_str=True) to build the tool schema; a TYPE_CHECKING-only import would raise
# NameError the moment the tool is registered
from myapp.core import (
  DataIoMode,
  EntityFieldValue,   # (silenced by the block-header waiver above)
  EntityOps,
)
```

## PyTest
<!-- when: running tests with tst-py: a module, the whole suite, or a refused module name -->

- Run by `tst-py`; the runner activates the venv and sources the project environment itself.
- `tst-py` runs the suite of the nearest directory holding a `tests/` directory, searched from the current directory up to the checkout root, and starts pytest in that directory.
- Configuration in `[tool.pytest.ini_options]` in `pyproject.toml`.
- Invocations:
  - All tests under a module:        `tst-py <module> -q` (the `tests/<module>/` directory)
  - The whole suite:                 `tst-py -q`, or `tst-py all -q`
- The module is the only filter: `tst-py` takes one module name and no file, class, method, or keyword selector. A module name with no `tests/<module>/` directory is refused, and the refusal lists the modules that exist.

### A project's own runner calling `tst-py`
<!-- when: writing a project test runner that calls tst-py -->

A project that keeps its own test runner (`python.test_cmd`) calls `tst-py` from it instead of calling pytest, so the plugins `tst-py` loads into pytest reach that project too. Two environment variables, set by the calling runner, shape that call; with neither set `tst-py` behaves as described above.

- `LAZYCORTEX_TST_PASSTHROUGH_PY` — set to anything but empty or `0`, it turns on passthrough mode: every argument goes to pytest as given, with no module check, no `-q` and no help shortcut. The calling runner owns what is run and what is refused. The only addition is the CPU-yield plugin (`-p _pytest_cpu_yield`); the re-export dedup plugin is not loaded, so the tests the caller selects are exactly the tests that run.
- `LAZYCORTEX_TOOL_PYTEST` — the path to the pytest executable to run. The venv resolver is skipped, because the caller has chosen its environment, and the directory of that executable goes first on `PATH`. A path that names no file is refused before anything runs.

Passthrough mode is for a runner, never for an agent: an agent runs the project's declared runner, or `tst-py <module> -q` when none is declared.

## Re-export shim de-duplication (automatic)
<!-- when: tests are collected twice through a test_all.py or shim files -->

`tst-py <module>` scopes a run at the directory level, to `tests/<module>/`. In repositories that aggregate their suites through **re-export shims** — a `test_all.py` that star-imports every package, plus per-package shim files that re-export a package's own test classes — each test class is then collected **twice**: once through its own shim and once through the aggregator. Double collection doubles the reported test count and can produce false failures when the repeated instances share mutable state between runs.

The runner loads a small pytest plugin (`bin/_pytest_dedup.py`, injected via `-p _pytest_dedup`) that removes these duplicates automatically — no setting to enable.

### How it works
<!-- when: a test was wrongly dropped or kept by the de-duplication plugin -->

- On `pytest_collection_modifyitems` the plugin builds a key for each item from the **collected class** — its defining module (`cls.__module__`), qualified name (`cls.__qualname__`), and the item name (`item.name`, which already carries any parametrization suffix) — never from the node id. A duplicate's node id differs (it is reached through a different shim file), but the class object is shared by reference across every shim, so its `__module__` / `__qualname__` always point at the module where the class is *defined* and both copies share one key. Tests written as module-level functions (no class) fall back to a function-based key (`function.__module__` / `function.__qualname__` / `item.name`).
- Keying on the **class**, not the test function, is essential: an inherited test method is a single function object shared by every subclass, so a function-based key would wrongly collapse distinct subclasses (e.g. `TestA(Base)` and `TestB(Base)` both inheriting `Base.test_x`) into one and drop all but the first. The collected class differs per subclass, so the class-based key keeps them apart.
- The first item collected for each key survives; every later duplicate is de-selected (`pytest_deselected` + removal from the item list). The surviving instance is the first in collection order, so run order stays stable and predictable.
- Items that are neither a class method nor a plain function (e.g. `DoctestItem`, which exposes no `cls` or `function`) are skipped and never de-duplicated.

### Seeing it in the output
<!-- when: a deduplicated line appears in the test output, or is missing -->

When at least one duplicate is removed, the plugin prints one summary line:

```
[lazy-python] deduplicated N re-exported test items
```

In a repository **without** re-export shims no key ever repeats, so the plugin is a no-op: the collected-test count is unchanged and the summary line is not printed. Parametrized tests are never collapsed — different parameters yield different keys.

## CPU yield (automatic)
<!-- when: a test run is slow or low in priority, or choosing the xdist worker count -->

A test run is background work, and several runs started at once from different sessions must not starve the machine. The runner loads a second small pytest plugin (`bin/_pytest_cpu_yield.py`, injected via `-p _pytest_cpu_yield`) — no setting to enable.

- **Lowered priority.** Every pytest process — the controller and each xdist worker — lowers its own scheduling priority, and the subprocesses the tests spawn inherit it. On macOS and Linux the process raises its niceness to `10`; on Windows it moves to the below-normal priority class. A process already running at a lower priority keeps it, and a refusal by the system never fails the run.
- **Capped automatic worker count.** With `-n auto` (or `-n logical`) xdist gets one worker per CPU minus two, and never fewer than one. From Python 3.13 the CPUs counted are those available to the process; an older interpreter counts every CPU of the machine. An explicit `-n <number>` is taken as given, and so is a count named in the `PYTEST_XDIST_AUTO_NUM_WORKERS` environment variable.

## Profiling (`prf-py`)
<!-- when: code is slow and needs a profile of a script or module -->

- Run by `prf-py`; the runner activates the venv and sources the project environment itself, and the program runs in the directory the command is started from.
- Invocations:
  - A script:   `prf-py <script> [arg ...]`
  - A module:   `prf-py -m <module> [arg ...]`
- The program runs under `cProfile`. After its own output comes a summary sorted by cumulative time, capped at the 30 costliest functions. No profile file is left in the working directory.
- Everything after the script or the module name goes to the program as given, `-q` and `--help` included.
- The profiled program runs at low priority, by the same measure as a test run (*CPU yield* above), and every process it starts inherits it. Low priority stretches the wall-clock time on a loaded machine, so compare functions within one run rather than absolute times between runs.
- Exit codes: `0` the program ended, `1` the program raised an exception or the run could not start (its cause is on stderr). `cProfile` does not pass on the code of a `sys.exit(<code>)`.

### A project's own runner calling `prf-py`
<!-- when: writing a project profiling command that calls prf-py -->

A project that profiles through its own command calls `prf-py` from it instead of calling the profiler, so the low priority reaches that project too. `LAZYCORTEX_PRF_PASSTHROUGH_PY`, set by the calling command to anything but empty or `0`, turns on passthrough mode: every argument goes to `python -m cProfile` as given, with no check, no help shortcut and no added summary. The only addition is the lowered priority. Passthrough mode is for a runner, never for an agent.

## Performance / property-based tests
<!-- when: adding a performance test or a hypothesis test -->

- Use `hypothesis` for property-based testing when appropriate.
- Place performance tests under `tests/pf/` and run them on demand with `tst-py pf -q`.

## Project environment bootstrap (`python.env_source`)
<!-- when: tests or checkers fail because environment variables are not set -->

Some projects must set up their environment before tests or checkers run — export a secret-store path, resolve provider credentials, extend `PYTHONPATH`. When that bootstrap lives in the project's own shell script, the plugin runners (`chk-py` / `tst-py`) source it automatically so pytest and the checkers see a fully-configured environment. Without it, a project whose tests read the environment (AI-provider clients, secret resolvers) runs half-configured — client constructors fail, provider tests error, and unrelated tests fail falsely.

### How to set it
<!-- when: setting python.env_source to a bootstrap script -->

Set `python.env_source` in the repo's `.claude/lazy.settings.json` to the bootstrap script's path, relative to the repo root:

```json
{
  "python": {
    "env_source": "cli/env"
  }
}
```

`lazy-python.install` records this automatically when the repo ships a recognised bootstrap script (`cli/env`, `.env.sh`, or `scripts/env.sh`) — and asks which to use when more than one is present. For any other path, or to add it later, set the key by hand: it is a plain string under a `python` section, and the runners pick it up on the next invocation.

### Semantics
<!-- when: a runner aborts on python.env_source, or its script loads at the wrong moment -->

- Resolved relative to the current working directory (the same cwd that scopes `tests/<module>/`), so run the runners from the repo root.
- Sourced **after** the venv is active and **before** pytest / the checker is exec'd, in the same shell — the script's `export`s are inherited by the checker / test process.
- Key absent, `null`, or empty → no bootstrap runs; behaviour is byte-identical to not setting it.
- Key set but the file is missing → the runner aborts non-zero, naming the key and the resolved path, rather than running in a half-configured environment. Fix the path or remove the key.

The script is a repo-declared file sourced into the runner's shell — the same trust boundary as running the repo's own tests and `conftest` code; it adds no new trust surface.

## Project runners (`python.check_cmd`, `python.test_cmd`)
<!-- when: the project has its own check or test command, or needs one declared -->

A repo that ships its own check / test aggregator declares it once, so every agent and skill invokes the project's runner instead of the plugin wrappers:

```json
{
  "python": {
    "check_cmd": "./cli/chk",
    "test_cmd": "./cli/tst"
  }
}
```

- **Both keys are optional.** Absent → `chk-py` / `tst-py` are used, which is the default for a repo with no aggregator of its own.
- **A declared runner is authoritative.** It replaces the wrapper at every step of the Verification order, including the `review` phase (`<check_cmd> review`). A local aggregator carries project configuration the plugin wrapper does not see; falling back to `chk-py` when `check_cmd` is set produces misleading results.
- **The subcommand vocabulary is unchanged** — a project runner is expected to accept the same verbs (`all`, `pcf`, `toi`, `review`, …), delegating to the plugin where it has no implementation of its own.
- These keys supersede runner declarations written in prose in a project rule or a `docs/guidelines/python/*.md` overlay; when both exist, they must name the same command.
