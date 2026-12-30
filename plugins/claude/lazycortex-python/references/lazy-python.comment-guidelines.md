---
description: Comment canon for Python projects that adopt these conventions — purpose comments and guard clauses, marker comments, contract comments, and Domain comments.
---
# Comment Standards
<!-- when: looking up which check enforces a comment rule, or where the docstring rules live -->

Extracted from `lazy-python.documenting-guidelines.md`, which keeps the
docstring canon; this file carries the comment half — purpose comments and
guard clauses, marker comments, contract comments, and Domain comments for
Python projects that adopt these conventions.

Where a rule names a check (check `marker-clause`), the `pcf` phase of `chk-py` enforces it; a rule with no
check is judged in review. `lazy-python.checking-guidelines.md` lists every check.

## Comments
<!-- when: starting a code block inside a function body, in production code or a test -->
- Always explain why the code exists, not just what it does.
- Add comments to clarify complex logic, algorithms, or transformations.
- Split long or multistep methods into logical sections and comment each section’s purpose.
- **Every code block starts with a purpose comment.** A block is any chunk of code that follows a blank separator line inside a function or method body. Its FIRST line must be a purpose comment (`# <what this block is for>`). This applies to every block, including a single trailing `return x` after a blank line.
  - A `# waiver: ...` line is NOT a purpose comment — it exempts a checker rule, nothing more. When a block needs both, the purpose comment goes first, the waiver below it, then the code.
  - Do not verify this with line-count heuristics ("no more than N uncommented lines") — check every block start after a blank line.
  - Complex logic (branching decisions, math, data reshaping, batching, protocol interplay) is commented in detail — explain the why, not a restatement of the code.
  - Applies to production, tests, and test stubs/fakes equally.
  - `pcf`'s `check_block_comments` enforces the *presence* of the comment (check `block-comment`); whether the comment states a real purpose is the review phase's call. A block that goes green on `pcf` with `# return the result` above `return result` satisfies nothing.

### Backticks and Comment Density
<!-- when: a comment names code in backticks, or deciding whether a line needs a comment -->

- Inline code references in comments, docstrings and `Domain(…)` blocks are wrapped in a single backtick, never the double-backtick pair reStructuredText uses. The rule holds for every line of a source file, code and string literals included; a run of exactly two backticks is the wrong flavour, while a full triple-backtick fence is a different construct and is allowed (check `comment-markup`).
- Use inline comments only when the intent is not obvious.
- Never leave more than five consecutive lines of code inside functions or methods without a comment.
- Do not comment on self-explanatory code (e.g. library imports or simple assignments).
- Prefer meaningful explanations to repeating code in words.

### References, Members and Capitalization
<!-- when: a comment cites a module or spec, sits on a class member or import, or needs its first letter -->

- A comment states a rule; it never grounds the rule in an example from another module. Phrases such as `following the same pattern X follows in path/to/module.py`, `as Y does`, `see Z for the model` are forbidden — the cited code can change or go away, it was never written to be a norm, and a reader who follows it inherits its mistakes. A `# ref:` line is a citation of related code, not an example, and stays.
- A comment or docstring never points at a spec file by its path (`docs/specs/<name>-design.md`). A spec is renamed, split or deleted while the path in the code stays, and the pointer carries the history of a decision into the code instead of the rule itself: state the rule. A `Decision:` marker's `<path>#D-NNN` token is the one allowed link, because it names a decision record (check `spec-link`, on only when the `pcf` setting `spec_link_paths`, printed by `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> config-get pcf --key spec_link_paths`, names the project's spec directories; `<python-cli>` is the plugin's `bin/lazycortex-python` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_python_locator.py root lazycortex-python` prints).
- Each member of the class must have a comment explaining its purpose.
- Capitalization follows position:
  - A comment on a declaration — a class-level attribute, a constant, a module-level name — starts with a capital letter.
  - A block purpose comment, a `# guard:` clause or any other marker clause inside a method or function body starts with a lowercase letter.
  - The text of a `Contract:` or `Domain(…):` block is prose: its `# #` title and each sentence start with a capital letter.
- All inline comments must:
  - Be concise (one sentence when possible).
  - Do not add any comments to any imports and all import sections even if it has more than five lines.

### Guard Comments
<!-- when: an if, case or try rejects or repairs bad input, or a guard comment is being written -->

- Use `# guard: <description>` ONLY for a guard clause: an `if` — or a `match` `case` arm — that protects the code below it from an invalid, missing, or degenerate input or state.
  - Most guards leave early — `return` with or without a value, `continue`, `break`, `raise`, or `sys.exit` — when there is nothing valid to work on.
  - A guard may also repair the state instead of leaving: give a missing value its default, or normalise an input the code below cannot take as is.
  - An `if` that carries the regular work is NOT a guard, whatever its body does — the main path or one of the regular outcomes: the found result, the computed answer, one branch of a dispatch, an accumulation. Give it a plain `# <description>` comment or none.
  - Hard test: ask what the `if` is for. If it shields the code below from bad or missing input or state, it is a guard. If it is part of the work itself, it is not.
  - Whether an `if` is a guard is judged by meaning in the review phase, which reports both a `# guard:` on an `if` that protects nothing and a protective `if` — leaving or repairing — that lacks one; no checker enforces the marker.
  - A `try`/`except` validation whose `except` block exits the scope the same way (e.g. a contract cast that logs and returns on `TypeError`) also qualifies as a guard. Calls that always raise (`pytest.skip`, `sys.exit`) count as exits.
  - Place the guard comment immediately before the `if` statement that performs the check.
  - The description states what the check rejects, literally. Never invent a "skip"/"else" narrative the code does not execute.
  - Keep the description short and focused on what is being validated.
  - Correct:
      # guard: no target position, nothing to move
      if target is None:
        return
  - Correct (a guard that repairs instead of leaving):
      # guard: no explicit limit given, fall back to the configured one
      if limit is None:
        limit = self._default_limit
  - Wrong (accumulation if — not a guard, comment invents a "skip"):
      # guard: skip rows whose order carries no product id
      if row[OrderField.PRODUCT_ID]:
        product_ids.add(row[OrderField.PRODUCT_ID])
  - Right version of the above:
      # collect product ids present on order rows
      if row[OrderField.PRODUCT_ID]:
        product_ids.add(row[OrderField.PRODUCT_ID])
  - Right (main-path exit — not a guard, though the body returns):
      # a cached answer is returned without recomputing it
      if key in self._cache:
        return self._cache[key]

### Purpose Comment Samples
<!-- when: looking for a sample of a good and a bad comment on a code block -->

- Correct:
```python
# convert vector back to original coordinates
inverse_matrix = np.linalg.inv(self.matrix)
transformed_vector = inverse_matrix @ vector
```
- Wrong:
```python
# Convert vector back to original coordinates
inverse_matrix = np.linalg.inv(self.matrix)  # get inverse matrix
transformed_vector = inverse_matrix @ vector  # apply transformation
```

### Comments in Error Handling
<!-- when: an except block logs and then returns or breaks -->

- Error handling blocks that log and `return` / `break` must have **one** comment explaining the problem — not
  a comment per line. A single comment before the block is enough.
- Correct:
```python
# invalid request, can't be fixed by retries
except BadRequestError as error:
  logger.error(f"raise BadRequestError: {error} response: {response}")
  return None
```
- Wrong:
```python
except BadRequestError as error:
  # log error about invalid request
  logger.error(f"raise BadRequestError: {error} response: {response}")
  # this error can't be fixed by retries
  return None
```

## Marker Comments
<!-- when: adding or deleting a TODO, TMP, DBG or ref, or placing any marker block next to code -->
The codebase uses several marker prefixes in comments. Each serves a specific purpose and must never be removed or altered without explicit user approval.

The register of a marker's name encodes its category: CAPS markers (`TODO:`, `TMP:`, `DBG:`) are temporary and die before the work is done; Capitalized markers (`Domain(…):`, `Contract:`, `Decision:`) open standalone knowledge blocks; lowercase markers (`opt:`, `guard:`, `limit:`, `waiver:`, `ref:`) are one-line annotations.

A block marker is **not a comment to the code** — it is a standalone block, separated by an empty line from the surrounding code and from any other comments. Never glue it to a statement in place of the block's purpose comment, and never glue other comments to it: every `#` line adjacent to the block is treated as the block's own text. A `Contract:`, `Domain(…):` or `Decision:` block glued to code or to a foreign comment above it, or whose body touches the code below it, is a finding (check `marker-clause`).
- `TODO:` — marks unfinished work or a planned enhancement that has not been implemented yet.
- `TMP:` — marks temporary code (debugging aids, workarounds, scaffolding) that must be removed before the feature is considered complete.
- `DBG:` — marks diagnostic/debug code blocks used during development to inspect runtime state.
- `ref:` — marks source references pointing to related code, classes, constants, or `Domain(…)` groups elsewhere in the codebase. Stripped automatically during generation; serves only as human-readable traceability links.

### Optimization Marker
<!-- when: adding a cache, memo or precomputed table, or changing code near an opt comment -->

- `opt:` — marks a performance-driven implementation choice whose correctness rests on an assumption about code outside the marked lines. One line; the clause names that assumption, not the speed win.
  - Correct:
      # opt: cached — valid while rows stay immutable after load()
      # opt: index built once — every caller passes the same sorted keys
  - An optimization the surrounding code cannot silently break (a set for membership, a hoisted invariant) needs no marker. One that a change elsewhere can break always gets one — every cache, memo, precomputed table, or value reused across calls is the canonical case: what it stores goes stale the moment its assumption stops holding, and nothing in the code says so without the marker.
  - Every `opt:` earns a test that violates the named assumption and proves the result stays correct or the cache is dropped — see *Knowledge-derived tests* in `lazy-python.testing-guidelines.md`. When a change touches a `Contract:`, a `Domain(…):` block, or the body of a function in a file, every `opt:` in that file is re-checked against the change, by the review and by that test.
  - `pcf` proves the clause is non-empty (check `marker-clause`) and that a `functools` cache decorator (`cache`, `lru_cache`, `cached_property`) has an `opt:` in the comment block directly above it (check `cache-marker`); whether the clause names the real assumption is the review phase's call.

### Limit Marker
<!-- when: leaving a simple solution that stops being adequate at a larger scale -->

- `limit:` — marks a deliberate simplification with a known ceiling: the implementation is correct at the current scale but stops being adequate under the named condition. One line, naming the ceiling and the upgrade path.
  - Correct:
      # limit: global lock, per-account locks if throughput matters
      # limit: O(n²) scan, index it if the list grows past a few hundred
  - Not `TODO:` — the code is finished as written; the marker records a boundary, not unfinished work.
  - Not `opt:` — that annotates a choice made **for** performance; this one annotates a choice made **against** it, knowingly.
  - Not `waiver:` — no checker rule is being broken.
  - `pcf` proves only that the clause is non-empty (check `marker-clause`); whether it names a real ceiling and a real upgrade path is the review phase's call.

### Decision Marker
<!-- when: chose one design over another, or reworking code that carries a Decision comment -->

- `Decision:` — marks a recorded design decision: a real fork where the author chose X over Y and the why is worth keeping next to the code. Hybrid format: the thesis is mandatory on the marker line — `# Decision: <chose X, not Y> — <why>`; rationale or rejected alternatives that do not fit the line continue on the following `#` lines. A short decision stays a single line.
  - Correct:
      # Decision: dict over dataclass — the schema drifts with the config
      # Decision: <product>/<asset>#D-NNN — records are append-only
      # rejected in-place edits: anchors point at heading text,
      # rewriting the thesis breaks every inbound link
  - The multi-line form is a standalone block — separated by an empty line from the surrounding code and from any other comments. Never glue it to a statement in place of the block's purpose comment, and never glue other comments to it: every `#` line adjacent to the block is treated as decision text.
  - A qualified token `<asset-or-product path>#D-NNN` at the start of the clause links the marker to a decision record in the spec catalog. Before reworking code that carries such a link, read the record it points to. A bare `D-NNN` without a path resolves to nothing and does not count as a link.
  - Record a decision only when all three tests hold: a real fork existed (at least two viable options were considered); revisiting is costly (the choice constrains further work, or reverting it touches more than one place); the why is not recoverable from the code and its artifacts. Consequences of an already-recorded decision, repository conventions, and anything dictated by existing code or contracts are not decisions.
  - Not `opt:` — that annotates a choice made **for** performance; this one records a fork with no performance motive.
  - Not `limit:` — that annotates a deliberate simplification with a named ceiling; a decision has no ceiling to name.
  - Not `waiver:` — no checker rule is being broken.
  - The clause is written in English, like every other comment — even when the linked registry record is in another language; the thesis is then a translated paraphrase and the original stays behind the link.
  - `pcf` proves only that the thesis is non-empty (check `marker-clause`); whether it records a real fork with an honest why is the review phase's call.

### Guard, Domain and Waiver Markers
<!-- when: unsure what a guard, Domain or waiver marker stands for or when it is required -->

- `guard:` — marks a guard clause: an `if`, a `case` arm, or an equivalent `try`/`except` validation that protects the code below from an invalid, missing, or degenerate input or state, by leaving early or by repairing the state. Not for the main path, a regular outcome, an accumulation, or a dispatch branch (see guard rules in Comments section above).
- `Domain(…):` — marks documentation comments that describe domain rules, mechanics, algorithms, or other domain-specific concepts (see Domain Comments section below).
- `waiver:` — marks an intentional exception from a coding rule. The comment must explain **why** the exception is justified. Required whenever `typing.cast()` is used (see Type Casting rules) or any other banned pattern is unavoidable.

## Contract Comments
<!-- when: deciding whether a promise to callers is worth a Contract block -->
- `# Contract:` comments mark **significant caller-visible promises** that must survive refactoring.
- Significance — a contract is written only where calling code builds on the promise AND a plausible future change could silently break it. Both halves must hold: a promise nobody builds on is noise, and a promise no realistic edit can break needs no guard. Promises that meet the bar:
  - the order of a result, or which elements it excludes;
  - the precision of a result;
  - an error raised under a named condition that the caller is obliged to handle;
  - an invariant tying several members of one class together;
  - data ownership ("returns a deep copy; mutating it never affects the original"), an override obligation, a lifecycle ordering ("must be called after X"), a coordinate or spatial invariant, a mandated algorithm.
- They are the **source of truth** for docstring `Guarantees` sections — the `Guarantees` section must only contain items that trace back to a `Contract:` comment or the public protocol (see the Method Documentation rules in `lazy-python.documenting-guidelines.md`).

### Hosts of a Contract
<!-- when: a promise sits on a private helper, a protected hook or a public method -->

- Scope — a contract is written only where a caller or a subclass relies on it:
  - public methods, properties, and classes;
  - protected methods (single leading underscore) that subclasses override or call, and abstract or interface declarations;
  - module-level public functions.
- A private helper carries no `Contract:` block and no `Guarantees` section. A private helper is a leading-underscore method or function used only inside its own class or module and never overridden. Its docstring summary states what it does, and a domain rule it implements goes in a `Domain(…):` block. A rule that a caller relies on is stated in the contract of the public method through which it becomes visible. A private helper has one reader, the maintainer of the same class, who reads its code anyway.
- Correct — a private helper gets no contract; the promise lives on the public method that exposes it:
  ```python
  def snapshot(self) -> Self:
      """Return an independent copy of the cache."""

      # Contract:
      # The returned snapshot is a fully independent deep copy;
      # mutating it never affects the original.

      return self._copy_state()

  def _copy_state(self) -> Self:
      """Copy every stored field into a new instance."""
      ...
  ```
- Correct — a protected hook that subclasses override keeps its contract, on the declaration:
  ```python
  def _on_batch_end(self) -> None:
      """Hook run once after every batch is processed."""

      # Contract:
      # Called exactly once per batch, after all records are written;
      # an override may read batch state but never mutates the write queue.

      raise NotImplementedError
  ```

### Contract Text and Hollow Contracts
<!-- when: wording a Contract block, or judging whether an existing one is empty of content -->

- What the text states: the principle of the interaction — what a caller may rely on and what the code on the other side owes it — never how the code delivers it. A contract survives any rewrite of the body that keeps the promise, so it names no internal step, data structure, algorithm, or call sequence. The one exception is a contract whose substance IS a specific method or formula — a mandated algorithm, an exact computation callers depend on — and then the contract names that method or formula and nothing else of the implementation.
- A **hollow contract** is a block that fails the significance test. Any one of five signs makes it hollow:
  1. it restates the docstring's summary line, the signature, or a type hint — "returns a list of entries" on a method typed `-> list[Entry]`, "returns a copy" on a method named `copy`;
  2. it describes how the code is built rather than what is promised — an internal step, a data structure, an algorithm, a call sequence;
  3. any correct implementation satisfies it, so no plausible change can break it;
  4. it copies the base class's or interface's contract verbatim (see placement by layer below);
  5. it sits on a private helper.
  A hollow block is not written, and an existing one is removed together with the `Guarantees` bullet it backs. The docstring's `Guarantees` section is not an input to sign 1: it is derived from the contracts, so it repeats them by design. A real fork with a reason behind it — "X is not done here because Y does it" — is a `Decision:` marker (see Marker Comments), never a contract.
- Wrong — hollow by sign 2; it describes how the property is built, and no caller builds on the rebuild:
  ```python
  @property
  def mode(self) -> Mode:
      """Return the mode the current settings select."""

      # Contract:
      # The mode is rebuilt from the settings on every read
      # and never cached.

      return Mode.from_settings(self._settings)
  ```
- Wrong — a decision wearing a contract's marker; the why belongs on a `Decision:` line, and the caller-visible promise, if any, is the one the docstring already carries:
  ```python
  def copy_from(self, other: Self) -> None:
      """Copy the batch data of ``other`` into this instance."""

      # Contract:
      # The index is not copied because a separate pass
      # recomputes it.

      ...
  ```
- Excluded independently of the significance test:
  - Presentation details: the exact wording or format of human-readable output — exception message text, log lines, pretty-print or repr formatting. These are presentation, not API; pinning them freezes wording that must stay free to change. A contract on such a string is justified only when a caller demonstrably parses it programmatically, and then it names the parsed structure, not the prose.

### Contract Format and Placement
<!-- when: placing a Contract block in a body, or choosing between the interface and its implementation -->

- Format:
  - Place the comment **inside the method or class body**, on its own line, above the code it governs — separated from it (and from everything above) by a blank line, per the standalone-block rule in Marker Comments.
  - Start with `# Contract:` on its own line (no text after the colon); a `Contract:` line with no guarantee text below it is a finding (check `marker-clause`).
  - The guarantee text follows on subsequent `#` comment lines:
    ```python
    # Contract:
    # The returned snapshot is a fully independent deep copy;
    # mutating it never affects the original.
    ```
  - Placement by layer. A guarantee that an interface declares for every implementation is written once, on the abstract declaration in the interface: the block sits inside the abstract method's body, above its `raise NotImplementedError`, and states what every implementation MUST honour. An implementation of that method in a subclass never repeats the block; its docstring `Guarantees` section carries the promise and traces it to the interface's contract. A public or protected method with no interface declaration keeps its contract at the load-bearing spot in its own body.
  - A contract that only one implementation adds on top of the interface's promise, and that callers of that concrete class rely on, goes in that implementation and is not lifted to the interface.

### Treatment of Existing Contracts
<!-- when: changing, deleting or duplicating a Contract block, or syncing Guarantees and tests with it -->

- Treatment rules:
  - Never remove or alter `# Contract:` comments without explicit user approval.
  - When generating or updating a method's docstring `Guarantees` section, include every `Contract:` comment from that method.
  - Every `Contract:` block, including one the class inherits from an interface declaration, becomes at least one test of the implementation — see *Knowledge-derived tests* in `lazy-python.testing-guidelines.md`.
  - When a method carries the same `Contract:` block on both its interface declaration and its implementation, the duplicate on the implementation is a finding: keep the interface's block, drop the implementation's, and keep the implementation's `Guarantees` section pointing at the interface.

## Domain Comments
<!-- when: describing a domain rule or formula in a Domain block: its group, place and wording -->
- Domain comments (`# Domain(group name):`) are special documentation comments that describe domain rules, mechanics, algorithms, or other domain-specific principles.
- The **group name** in parentheses categorizes the comment by topic. **Always use a group listed in the project's domain-groups dictionary** (the path `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get wiki --key domains/dictionary --scope merged` prints, else `docs/guidelines/domain-groups.md`, as the `/lazy-wiki.knowledge-sweep` `scope` verb resolves it — a language-neutral project registry shared by every language's markers; `<core-cli>` is the core plugin's `bin/lazycortex-core` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_python_locator.py root lazycortex-core` prints). Do not invent new groups without explicit user approval.
- The group `unfiled` is **reserved**: it marks a block whose real group is not in the dictionary yet. The sweep's `dictionary-apply` verb refuses to list it (`reason: reserved_group`), and the checker flags every `Domain(unfiled)` block until the operator adds the real group and renames the block (check `marker-clause`).
- Domain comments explain **principles and concepts**, not method implementation details.
- A `Domain(…):` block that states a formula or a rule is the source of expected values in tests: the test works them out by hand from the block, never from the implementation — see *Knowledge-derived tests* in `lazy-python.testing-guidelines.md`.
- Domain comments must always be placed **inside methods or functions**, near the code that implements the described mechanic, or **at class body level** when documenting enum members, class-level constants, or weight mappings that are not tied to a single method. Never place Domain comments between class definitions, above class definitions, or at module level outside a class or function. When a constant or mapping is used by only one method, prefer placing the Domain comment inside that method.
- Never describe what "this method does" or how the code works internally. Instead, describe the underlying domain mechanics, formulas, or rules that the code implements.
- Focus on answering "what are the rules/principles?" rather than "what does the code do?"
- **Never reference code constructs** (class names, method names, variable names, constants, module paths) in Domain comments. Domain comments describe domain concepts and rules in plain language, not code.
- Domain comments are written for human reading and for extraction: the wiki plugin's domain routine turns each block into a document of its own, named by the block's title, and regenerates it whenever the block changes, so a block's wording is published prose, not a private note.

### Domain Block Format and Samples
<!-- when: typing the header, group name, title and body lines of a Domain block, or looking for a sample -->

- Format:
  - Start with `# Domain(group):`.
  - The group name is lowercase and carries at least two dot-separated segments — the subject area, then the topic inside it (`orders.lifecycle`, `geometry.grids`). A single word is never a group name: it names an area with no topic or a topic with no area. The first segment names a subject area, never a package or directory; a segment naming a family of things is plural (`grids`, `shapes`), one activity or quality is singular; a group names a subject, never a formula. Dots lay the group out in the generated documentation tree: every segment is a directory under the configured output root (`docs/domains` unless the project sets its own), and the last one holds the group's folder note and one document per block — `Domain(billing.taxes)` becomes the `billing/taxes/` folder, opened by `taxes.md`.
  - Use `# #` for the title line, as the first line after the header. The title names the block's published document; a block without one gets no document, and two blocks of one group with the same title share one document.
  - Continue with `#` for the body text describing the principles.
- Example format:
```python
# Domain(network.retries):
# # Title of the concept
# Description of the domain mechanics, principles, or rules.
# Additional details about how the system works conceptually.
```
- Correct (describes domain principles):
```python
# Domain(network.retries):
# # Retry backoff
# When a request fails with a transient error, it is sent again after a waiting period.
# Each wait is twice as long as the one before it, starting from the base delay and capped by the
# maximum delay. Once the retry budget is spent, the request is reported as failed and no further
# attempt is made.
```
- Wrong (describes method behavior):
```python
# Domain(network.retries):
# # Retry backoff
# This method checks whether another attempt is allowed. It reads the retry_policy from state
# and compares the attempt counter with max_retries. If the budget is spent, the method sets the
# request_state to FAILED and updates the error log accordingly.
```
