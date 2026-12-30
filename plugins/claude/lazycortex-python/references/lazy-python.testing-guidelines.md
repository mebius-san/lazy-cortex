---
description: Test structure, naming, assertions, coverage, and test patterns for Python projects that adopt these conventions.
---
# Testing Guidelines
<!-- when: looking up which check enforces a test rule, or whether any does -->

Test structure, naming, assertions, coverage, and test patterns
for Python projects that adopt these conventions.

Where a rule names a check (check `doc-delimiters`), the `pcf` phase of `chk-py` enforces it; a rule with no
check is judged in review. `lazy-python.checking-guidelines.md` lists every check.


## Fixing a Bug (regression-test-first policy)
<!-- when: a bug is about to be fixed, or its regression test needs a place and a name -->
- **A bug fix starts with a failing test, not with the fix.** Write a test that exercises the defect and run it against the unchanged code first; it must fail for the cause the report describes. A test that passes before the fix, or fails for an unrelated reason, has not captured the bug and is not a regression test.
- **Only then change production code.** The fix is done when that test passes and the rest of the affected module's suite stays green.
- **Place the regression test where the canon puts it** — `tests/<module>/…/test_<source>.py` for the source file that carried the defect, as one more method under the existing test class, named for the behaviour it pins (`test_<feature>__<variation>`). No `test_bug_1234.py`, no separate regression directory.
- **When a unit test genuinely cannot reach the defect** — it lives in wiring the environment provides, or reproduces only through a real external system — say so explicitly, name how the fix was verified instead, and keep the verification reproducible by someone else. "Hard to test" and "needs a fixture I'd have to write" are not that case.

## Editing Existing Tests (test-edit policy)
<!-- when: an existing test fails, or its assertion, expected value or call needs changing -->
- **Mechanical adaptation to a user-approved contract change is allowed without asking**: signature / parameter updates, tuple-to-dataclass unpack changes, constructor-argument updates, renames following a production rename. Assertions must stay semantically identical; the reviewer verifies the edit is genuinely mechanical.
- **Strengthening a test is free; weakening one needs a ground.** Weakening is softening, retargeting or deleting an assertion, changing its expected value, or deleting a test. A ground is a behaviour change the user approved, an approved plan that names the change, or a contract or consumer the test checks, and it is named in the commit message or the build's journal entry. A test marked `DO NOT RELAX` or `INSTANT FAIL` changes only with the user's approval naming the test. A failing assertion means one side drifted — decide which first. Code that broke a contract still in force is fixed; a test that encodes a contract the code changed on purpose is rewritten on its ground, or, with no ground, shown to the user with the proposed diff and the reason; the code is never bent back to satisfy it. Unsure which side is wrong — ask, never settle it by editing either side.
- Adding new test files is always allowed.

## Tests from the Documented Contract
<!-- when: working out the expected value of a new test, or a new test fails against the code -->
- Docstrings are the specification; the implementation may be buggy, incomplete, or wrong. A test verifies documented behaviour: each Summary, Scope, Guarantees, Args, Returns and Raises statement is a testable claim.
- Derive expected values from the documented contract, never by reverse-engineering the implementation.
- A test that follows the documented contract and fails is evidence against the code, never a reason to bend the test to it. Whether the code or the documentation drifted is decided under the test-edit policy above.


## Test Directory Structure and file naming
<!-- when: creating a test file: its directory, its name and which source it covers -->
- Mirror the source code structure in the test directory, examples:
  - `src/billing/invoice.py` → `tests/billing/invoice.py`
  - `src/storage/cache/base.py` → `tests/storage/cache/base.py`
- Do not create special test files to make other tests discoverable.
- Do not name test files other than files named in the original source code you are making tests for.
- Do not add any extra files to the test directory that are not directly testing a specific source code file.
- Do not combine tests for different source code files into a single test file.
  - The one exception is an aggregate test file the project overlay declares: a single file that validates many sibling classes of one module (for example through `BaseClass.__subclasses__()` auto-discovery). The overlay names the patterns that qualify; the classes such a file covers need no test file of their own. It sits at the root of the test directory of the module it covers (`tests/<module>/<aggregate>.py` for `src/<module>/`), never in a subfolder.
- Do not add test methods or classes to the files inside the test root folders like `tests/test_*` — those files exist only to combine tests for different source code files into a single test file.
- Use `tests/<module_name>` folders to put test files for a specific module.

## Test Class Inheritance
<!-- when: choosing the base class of a test class -->
- Inherit test classes from the project's base test class (referred to below as `<YourBaseTest>`) — the project-specific base test class appropriate for the class under test. When a project ships specialized base test classes for a given category (entities, data sets, etc.), use those.
- The project overlay (`docs/guidelines/python/testing_guidelines.md` and the `## Testing` section of the project's `CLAUDE.md`) declares which base class goes with which production-class category, for example plain classes versus subclasses of a shared framework base. When the overlay is silent, use the `<YourBaseTest>` placeholder and say that the overlay names no mapping for that category.

## Test Class Naming
<!-- when: naming a test class or an auxiliary subclass made for a test -->
- Name test classes after the production class they test:
  - Example: `TestService`, `TestStore`, `TestRunContext`.
- If you need an auxiliary subclass of a production class for testing another class, name it with numeric suffixes:
  - Example: `Service1`, `Service2`, etc.

## Test Method Naming

### General Rules
<!-- when: naming a test method: prefix, length, double underscore -->
- Always start with `test_`.
- Do **not** repeat the production class name — it is already present in the test class.
- Keep names at most 37 characters long.
- Use double underscores `__` only to separate feature from variation.
- Use docstrings for detail, not long method names.

### Conventions

#### Allowed Patterns
<!-- when: naming a test of __init__, a property, a magic method or a feature -->
- Initialization: `test_init__...`,`test_init`.
- Properties: `test_prop__...`.
- Magic methods: `test_add`, `test_sub`, `test_bool`.
- Functional grouping: `test_feature__case`, `test_feature`.

#### Variation Rule
<!-- when: one feature has several test cases, or only one, and the name may need a variation -->
- Use __variation only if multiple cases exist.
```python
def test_isect__ok(self): ...
def test_isect__fail(self): ...
```

### Examples
<!-- when: looking for a sample of good and bad test method names -->
- Correct:
```python
class TestMatrix(<YourBaseTest>):
  def test_init__def(self): ...
  def test_add(self): ...
  def test_prop__is_valid(self): ...
  def test_spawn__no_proto(self): ...
```
- Wrong (repeating class name in method):
```python
class TestMatrix(<YourBaseTest>):
  def test_matrix_init_with_defaults(self): ...
  def test_matrix_addition(self): ...
  def test_matrix_property_is_valid_yes(self): ...
  def test_matrix_string_representation(self): ...
  def test_matrix_spawn_no_proto(self): ...
```
- Wrong (using __variation without variations):
```python
def test_init__defaults__case1(self): ...
```

## Numeric & Geometry Tests
<!-- when: a test uses numbers in math or geometry, or a hardcoded value -->
- Always use **floats** (not ints) in math/geometry tests unless specifically testing integer behavior.
- A hardcoded magic number carries a comment explaining the value.

## Logging in Tests
<!-- when: the code under test logs warnings or errors, or a test sets the log level -->
- Do **not** wrap test code in `with with_log_level(LogLevel.DEBUG):`.
- If warnings or errors are expected, use: `with with_log_level(LogLevel.CRITICAL):` block to suppress the logs, see the Logging Suppression in Tests Pattern section below.
- When the project exposes no such log-level helper, the overlay declares the equivalent.

## Test Method Docstrings
<!-- when: checking whether a test method needs a docstring -->
- Every test method should have a short descriptive docstring like production code.
- Docstrings should state what behavior is validated, not just restate the method name.

## Assert Statements
<!-- when: writing an assert and its message, or checking that a collection is empty -->
- **Assert statements are only allowed in unit tests.** Never use `assert` in production code — use explicit checks (e.g., `if`/`raise`, guard clauses, or type narrowing) instead.
- Use the plain pytest form `assert x == y`, never `self.assertEqual` or another `unittest` assertion method.
- All assert statements **must** include descriptive messages:
```python
assert isinstance(transform, Matrix), f"expected Matrix instance, got {type(transform)}"
assert np.array_equal(transform.matrix, expected_matrix), f"expected matrix {expected_matrix}, got {transform.matrix}"
assert transform.n_dim == 2, f"expected n_dim=2, got {transform.n_dim}"
```
- Include both expected and actual values in assertion messages when appropriate.
- Use f-strings for dynamic assertion messages.
- The message should clearly indicate what the expected behavior is.
- **Use implicit booleanness for empty sequence/collection checks** (see Conditional Statements in `coding_guidelines.md`). Never write `== []`, `== {}`, or `== ()` — use `not x` / `x` instead:
  - Correct: `assert not items, f"expected [], got {items}"`
  - Correct: `assert items, f"expected non-empty list, got {items}"`
  - Wrong: `assert items == [], ...` (triggers pylint C1803: use-implicit-booleaness-not-comparison)
  - Wrong: `assert items == {}, ...`
  - Wrong: `assert items == (), ...`

## Test Organization
<!-- when: grouping tests into classes, sharing fixtures, annotating tests, or using pytest.raises -->
- One test class per production class; add further test classes only for complex fixture scenarios.
- Group related tests in the same test class.
- Use fixtures for a common test setup.
- Import test generators from the project's `gen` package when it has one; the overlay declares the import path.
- A test file passes the same `pcf` format checks as production code when its directory is checked: the import layout of the Python scaffold template (`from __future__ import annotations`, stdlib imports, the `if TYPE_CHECKING:` block, two blank lines before code; checks `import-header` and `import-gap`), an annotation on every test method (`tmp_path: Path`, `-> None`), and a `Returns:` section on every helper (check `doc-returns`).
- Test error conditions and edge cases with `pytest.raises`:
```python
with pytest.raises(ValueError, match = "Matrix must be square"):
  Matrix(matrix = invalid_matrix)
```

## Test Coverage
<!-- when: deciding how many tests a class needs and whether to test private methods -->
- Aim for comprehensive test coverage.
- Cover `__init__` paths, all public methods, all public properties, and at least **2** edge cases and **2** error conditions per method.
- Test integration between different components.
- Private methods and helpers may be tested directly. Such tests never replace tests of the public contract: public and protected behaviour is always covered through the public API.

## Paranoid Testing Strategy
<!-- when: listing the categories of tests to write for a class -->
Every class under test is covered in **all 9 categories**; none is skipped.

1. **Happy path** — every public method and property with valid arguments; every public method gets at least one happy-path test.
2. **Wrong or invalid arguments** — `None`, wrong types, empty strings, empty collections, negative numbers, zero where a positive value is expected. At least 2 per method that accepts arguments.
3. **Boundary values** — `min`, `max`, one beyond the boundary, single-element collections, `float('inf')` and `float('nan')` where numeric. At least 2 per method with numeric or collection parameters.
4. **Error conditions** — every `Raises` entry of the docstring gets its own test, asserting the exact exception type and matching the message pattern, as in the `pytest.raises` example of *Test Organization*.
5. **State transitions** — when the class has lifecycle states (initialized → active → closed, etc.), test the valid transitions and attempt the invalid ones.
6. **Operator overloading** — when the class defines `__add__`, `__matmul__`, `__eq__`, etc., test wrong operand types and expect the `TypeError` of the `NotImplemented` protocol, as in *Sampling and Randomness Testing Notes*.
7. **Documented guarantees and contracts** — every bullet of a docstring's `Guarantees` section gets its own test; the `Contract:` blocks are covered per *Knowledge-derived tests*.
8. **Domain mechanics** — the `Domain(…):` blocks, per *Knowledge-derived tests*.
9. **Optimization assumptions** — the `opt:` clauses, per *Knowledge-derived tests*.

## Forbidden Test Patterns
<!-- when: about to assert a default, a config number or the result of a stub -->
- Never assert a default or a tuning value. A test that checks a field's default, a `_def_*` class constant, or a number read from a config restates the data instead of proving behaviour; it breaks on every tuning change and catches nothing. Feed the value under test in through the data or a loaded config and assert what the code does with it.
- Never test a stub. A method whose body is a placeholder under a `# TODO:` comment has no behaviour to prove; a test asserting its placeholder value restates the stub, contradicts the documented result and has to be rewritten the day the method is implemented. Write no test for a stub. When a test method must exist anyway, it stays empty under a `# TODO:` comment naming the stub it waits for.

## Isolation and Cost
<!-- when: finding out which isolation and speed rules apply to a suite -->

The requirements fall into three groups by what they protect. Safety and cost apply to every suite. Parallel safety applies where the suite runs in parallel, and costs nothing to follow where it does not.

### Safety — every test, every run
<!-- when: a test writes files, reads HOME or a cache path, or reaches a database or service -->
- A test never writes to a resource it does not own: the working tree, the home directory, the user's caches and config (`~/.cache`, `~/.config`, a tool's own cache such as mypy's), or a real database or service the machine uses for anything else. A test that breaks this damages the developer's environment even when the suite runs one test at a time.
- Code under test often resolves such a resource from the environment — `HOME`, `XDG_CACHE_HOME`, `XDG_CONFIG_HOME`, a connection string, a service URL. The test points every one it reaches at a test-owned target, usually through `monkeypatch.setenv` or the config the code reads. A tool the test runs for real (a linter, a type checker) gets its cache pointed into `tmp_path` the same way.

### Parallel safety — where the suite runs in parallel
<!-- when: tests share a store, depend on order, or change environment variables or globals -->
- Tests share no mutable data. Sharing a store is allowed: one test database for the session, one common scratch directory. What makes it safe is that each test creates its own records under unique keys or names and reads, asserts and removes only those. A test that counts a whole table, truncates it, rewrites every row, or looks a record up by a fixed id collides with any other test running at the same time.
- Every test passes in any order. A test that passes only after another one ran is broken already; parallel runs merely make the order random.
- Global state — environment variables, module-level values, the current directory — is changed only through a mechanism that restores it, `monkeypatch` or its equivalent, so a change in one test never leaks into the next one in the same process.

### Cost — every test
<!-- when: a test starts a process, calls the network, sleeps, has costly setup or runs slowly -->
- In-process over out-of-process. Starting a process, opening a network connection or calling a real service costs tens to hundreds of milliseconds per call, and a suite that does it in every test spends most of its time waiting. A test calls the code under test directly. A subprocess, a network call or a real service belongs only in the tests whose subject is that boundary itself — argument parsing, exit codes, the wire format of a response — and a handful of such tests per boundary is enough.
- Expensive setup shared by many tests is built once and reused. A repository with an initial commit, a database schema, a seeded object graph is prepared once per session and then copied, cloned, or wrapped in a transaction rolled back after each test. Rebuilding it from scratch in every test multiplies its cost by the number of tests. The shared copy is never modified in place; each test works on its own clone or inside its own transaction.
- No real waits. A test of a timeout, a poll interval, a retry delay or a lock wait sets that window to zero or its minimum through the config or the environment variable the code reads. It never sleeps through the production default; when the code offers no way to shorten the window, that missing knob is the defect to fix.
- A unit test slower than 0.5 s is a finding. The suite prints its slowest tests through pytest's `--durations`; a test that shows up there has one of the causes above, and the cause is fixed rather than accepted.

## Rule Waivers in Tests
<!-- when: a test has to touch a private member or break another coding rule -->
- A test may break a coding rule under two conditions that must hold together. First, the violation serves the check itself: the test needs a private helper, a protected member, an internal state, or a submodule path that no public surface reaches. Second, the only alternative is production code that would exist for the test alone — a public re-export, an accessor, a hook that no caller needs. A violation that merely saves effort, or one that a legitimate public surface avoids, is not covered and is fixed like any other.
- Every such violation carries a `# waiver:` comment on the line above naming the rule the test breaks and why the test needs it; the checker suppression the violation requires sits on the violating line itself, never file-wide.

## Knowledge-derived tests
<!-- when: the code under test carries Contract, Domain or opt comments -->
- The knowledge markers in a method body are testable claims, exactly like docstring sections. Each `Contract:` block, each `Domain(…):` block, and each `opt:` clause yields at least one test.
- **`Contract:`** — one test per guarantee, including a block the class inherits from an interface declaration: the implementation's docstring only points at it, so read the interface. The `Guarantees` section mirrors these blocks; it is not a substitute for reading them.
- **`Domain(…):`** — the block is the source of expected values. Work two or three inputs through the formula or rule by hand and assert the code matches; never read the expectation off the implementation. `Domain(unfiled):` counts the same — an unfiled group parks the block's name, not its test.
- **`opt:`** — the clause names the assumption the optimization rests on. The test violates it — change the cached input after the first call, move the source a precomputed table was built from — and asserts the result stays correct or the cache is dropped. A cache with no such test is the classic latent bug: it keeps passing until the code it was built for changes.
- When a change touches a `Contract:`, a `Domain(…):` block, or the body of a function in a file, the tests derived from every marker in that file are the re-verification: the review checks they changed with the markers, and a stale assumption fails its test instead of surviving in silence.

## Sampling and Randomness Testing Notes
<!-- when: testing random output, or an operator given an unsupported type -->
- When testing randomness (e.g., `Sampler.resample()`):
  - Assert value ranges (e.g., uniform samples in [0.0, 1.0]).
  - Prefer probabilistic change assertions (value changed with very high probability) rather than strict equality.
  - Avoid global RNG seeding unless the test explicitly requires a deterministic behavior.
- When testing operator overloading with unsupported types, rely on Python's standard `TypeError` generated via `NotImplemented` protocol. Example:
```python
with pytest.raises(TypeError, match = "unsupported operand type.*@.*Matrix.*str"):
  matrix @ "invalid"
```

## Test class docstrings
<!-- when: writing the docstring of a test class, or its quote form in any test -->
- Every test class should have a docstring describing what is being tested in that class.
- Always start the summary line with `Test unit for ` word.
- Omit any specific section, keep the Summary line only and make it short and simple.
- Test class and test method docstrings use the multi-line quote form *Docstrings* (Style) of `lazy-python.documenting-guidelines.md` requires; a single-line `"""Test unit for X."""` is a finding (check `doc-delimiters`).

## Test method docstrings
<!-- when: wording the summary line of a test method docstring -->
- Every test method should have a short descriptive docstring like production code.
- Docstrings should state what behavior is validated, not just restate the method name.
- Always start the summary line with `Test that ` phrase.
- Omit any specific section, keep the Summary line only and make it short and simple.




# Test Patterns

## Logging Suppression in Tests Pattern
<!-- when: looking for a sample of silencing expected logs in a test -->
```python
with with_log_level(LogLevel.CRITICAL):
  # code that is expected to log warnings or errors
```
