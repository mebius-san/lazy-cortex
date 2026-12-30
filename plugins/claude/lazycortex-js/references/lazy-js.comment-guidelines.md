---
description: Comment canon for plain JavaScript projects that adopt these conventions — purpose comments and guard clauses, marker comments, contract comments, and Domain comments.
size-waiver: "read whole by whoever writes or reviews JavaScript comments — `lazy-js.code-reviewer` and every marker-writing agent need the purpose, marker, contract and Domain rules together"
---
# Comment Standards
<!-- when: unsure whether a question about comments belongs to this file or to the documentation-block canon -->

The comment half of the documentation canon, whose documentation-block half is
`lazy-js.documenting-guidelines.md` — purpose comments and guard clauses, marker
comments, contract comments, and Domain comments for plain JavaScript projects
that adopt these conventions.

## Comments
<!-- when: writing a // comment in a function body: a block after a blank line, complex logic, a long run of code -->
- A comment is a `//` line comment. A comment of several lines is several consecutive `//` lines. The `/** … */` form is reserved for documentation blocks and type annotations (`lazy-js.documenting-guidelines.md`), and a plain `/* … */` block comment is not used.
- Always explain why the code exists, not just what it does.
- Add comments to clarify complex logic, algorithms, or transformations.
- Split long or multistep methods into logical sections and comment each section’s purpose.
- **Every code block starts with a purpose comment.** A block is any chunk of code that follows a blank separator line inside a function or method body. Its FIRST line must be a purpose comment (`// <what this block is for>`). This applies to every block, including a single trailing `return value;` after a blank line.
  - A `// waiver: ...` line is NOT a purpose comment — it exempts a checker rule, nothing more. When a block needs both, the purpose comment goes first, the waiver below it, then the code. The same holds for every tooling directive: `// noinspection …`, `// eslint-disable-next-line …`, `// @ts-expect-error`, and a `/** @type {T} */` annotation are not purpose comments.
  - Do not verify this with line-count heuristics ("no more than N uncommented lines") — check every block start after a blank line.
  - Complex logic (branching decisions, math, data reshaping, batching, protocol interplay) is commented in detail — explain the why, not a restatement of the code.
  - Applies to production, tests, and test stubs/fakes equally.
  - `jscf`'s `check_block_comments` enforces the *presence* of the comment; whether the comment states a real purpose is the review phase's call. A block that goes green on `jscf` with `// return the result` above `return result;` satisfies nothing.
- Use inline comments only when the intent is not obvious.
- Never leave more than five consecutive lines of code inside functions or methods without a comment.
- Do not comment on self-explanatory code (e.g. imports or simple assignments).
- Prefer meaningful explanations to repeating code in words.

### Comment Wording, Position and Capitalization
<!-- when: a comment cites other code or a spec, or sits on a member, an import, an else, catch or finally -->

- A comment states a rule; it never grounds the rule in an example from another module. Phrases such as `following the same pattern X follows in path/to/module.js`, `as Y does`, `see Z for the model` are forbidden — the cited code can change or go away, it was never written to be a norm, and a reader who follows it inherits its mistakes. A `// ref:` line is a citation of related code, not an example, and stays.
- A comment or documentation block never points at a spec file by its path (`docs/specs/<name>-design.md`). A spec is renamed, split or deleted while the path in the code stays, and the pointer carries the history of a decision into the code instead of the rule itself: state the rule. A `// Decision:` marker's `<path>#D-NNN` token is the one allowed link, because it names a decision record (check `spec-link`, on only when the `jscf` setting `spec_link_paths`, printed by `"${LAZYCORTEX_PYTHON:-python3}" <js-cli> config-get jscf --key spec_link_paths`, names the project's spec directories; `<js-cli>` is the plugin's `bin/lazycortex-js` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_js_locator.py root lazycortex-js` prints).
- Each member of the class must have a comment explaining its purpose: a method, getter or setter through its documentation block, a field through its field comment or field block (*Field Documentation* in `lazy-js.documenting-guidelines.md`).
- Capitalization follows position:
  - A comment on a declaration — a class field, an enum member, a constant, a module-level name — starts with a capital letter and ends with a period.
  - A block purpose comment, a `// guard:` clause or any other marker clause inside a method or function body starts with a lowercase letter.
  - The text of a `Contract:` or `Domain(…):` block is prose: its `// #` title and each sentence start with a capital letter.
- All inline comments must:
  - Be concise (one sentence when possible).
  - Do not add any comments to any imports and all import sections even if it has more than five lines.
- An `else`, `catch` or `finally` clause starts a line of its own (see Code Formatting in `lazy-js.coding-guidelines.md`); a comment that explains the clause stands on the line above it, between the closing brace of the block before and the clause.

### Guard Clauses
<!-- when: an if, case or try/catch rejects or repairs bad input or state, or a guard: comment is being written -->

- Use `// guard: <description>` ONLY for a guard clause: an `if` — or a `switch` `case` arm — that protects the code below it from an invalid, missing, or degenerate input or state.
  - Most guards leave early — `return` with or without a value, `continue`, `break`, `throw`, or `process.exit` — when there is nothing valid to work on.
  - A guard may also repair the state instead of leaving: give a missing value its default, or normalise an input the code below cannot take as is.
  - An `if` that carries the regular work is NOT a guard, whatever its body does — the main path or one of the regular outcomes: the found result, the computed answer, one branch of a dispatch, an accumulation. Give it a plain `// <description>` comment or none.
  - Hard test: ask what the `if` is for. If it shields the code below from bad or missing input or state, it is a guard. If it is part of the work itself, it is not.
  - Whether an `if` is a guard is judged by meaning in the review phase, which reports both a `// guard:` on an `if` that protects nothing and a protective `if` — leaving or repairing — that lacks one; `jscf` proves only that a `// guard:` states a description.
  - A `try`/`catch` validation whose `catch` block exits the scope the same way (e.g. a parse that logs and returns on `SyntaxError`) also qualifies as a guard. Calls that never return (`process.exit`, a helper typed `never`) count as exits. Inside a `catch`, the `if` that rethrows what the clause does not handle is a guard.
  - Place the guard comment immediately before the `if` statement that performs the check. When the checked value is read into a `const` on the line directly above the `if` (the fetch-then-check pattern of the coding canon), the comment stands above that `const`: the two lines are one guard.
  - The description states what the check rejects, literally. Never invent a "skip"/"else" narrative the code does not execute.
  - Keep the description short and focused on what is being validated.
  - Correct:
    ```js
    // guard: no target position, nothing to move
    if (target === null) {
      return;
    }
    ```
  - Correct (a guard that repairs instead of leaving):
    ```js
    // guard: a relative path is resolved against the root before it is used
    if (!path.isAbsolute(target)) {
      target = path.join(this.#rootDir, target);
    }
    ```
  - Correct (the value is fetched on the line above the check):
    ```js
    // guard: no modifiers tracked for this property, nothing to merge
    const propMods = tracker.modifiers.get(propName);
    if (propMods === undefined) {
      continue;
    }
    ```
  - Wrong (accumulation if — not a guard, comment invents a "skip"):
    ```js
    // guard: skip rows whose order carries no product id
    if (row[OrderField.PRODUCT_ID] !== null) {
      productIds.add(row[OrderField.PRODUCT_ID]);
    }
    ```
  - Right version of the above:
    ```js
    // collect product ids present on order rows
    if (row[OrderField.PRODUCT_ID] !== null) {
      productIds.add(row[OrderField.PRODUCT_ID]);
    }
    ```
  - Right (main-path exit — not a guard, though the body returns):
    ```js
    // a cached answer is returned without recomputing it
    const cached = this.#answers.get(key);
    if (cached !== undefined) {
      return cached;
    }
    ```

### Comment Samples and Error-Handling Blocks
<!-- when: commenting a catch that logs and returns, or looking for a sample of a well-commented block -->

- Correct:
```js
// convert both vectors back to original coordinates
const inverse = this.#matrix.toInverted();
return [ inverse.transform(vector), inverse.transform(normal) ];
```
- Wrong:
```js
// Convert both vectors back to original coordinates
const inverse = this.#matrix.toInverted();  // get inverse matrix
return [ inverse.transform(vector), inverse.transform(normal) ];  // apply transformation
```
- Error handling blocks that log and `return` / `break` must have **one** comment explaining the problem — not
  a comment per line. A single comment before the clause is enough; the guard that rethrows foreign errors keeps
  its own `// guard:` line.
- Correct:
```js
// invalid request, can't be fixed by retries
catch (error) {
  // guard: anything but a rejected request travels on to the caller
  if (!(error instanceof BadRequestError)) {
    throw error;
  }
  logger.error(`request rejected: ${error.message}`, error);
  return null;
}
```
- Wrong:
```js
catch (error) {
  if (!(error instanceof BadRequestError)) {
    throw error;
  }
  // log error about invalid request
  logger.error(`request rejected: ${error.message}`, error);
  // this error can't be fixed by retries
  return null;
}
```

## Marker Comments
<!-- when: placing, changing or removing any marker comment, or leaving a TODO, TMP, DBG or ref line -->
The codebase uses several marker prefixes in comments. Each serves a specific purpose and must never be removed or altered without explicit user approval.

The register of a marker's name encodes its category: CAPS markers (`TODO:`, `TMP:`, `DBG:`) are temporary and die before the work is done; Capitalized markers (`Domain(…):`, `Contract:`, `Decision:`) open standalone knowledge blocks; lowercase markers (`opt:`, `guard:`, `limit:`, `waiver:`, `ref:`) are one-line annotations.

A marker is written in a `//` line comment, in every language of the canon with the same word: `// guard:`, `// opt: …`, `// limit: …`, `// waiver: <reason>`, `// ref:`, `// TODO:`, `// TMP:`, `// DBG:`, `// Decision: …`, `// Contract:`, `// Domain(<group>):`. A marker is never written in a `/* … */` block comment and never inside a documentation block.

A block marker is **not a comment to the code** — it is a standalone block, separated by an empty line from the surrounding code and from any other comments. Never glue it to a statement in place of the block's purpose comment, and never glue other comments to it: every `//` line adjacent to the block is treated as the block's own text. One boundary is specific to JavaScript: the coding canon allows no blank line after an opening brace, so a block that opens a method, function or class body stands directly under the line that opens the body, and the empty line follows only below it.
- `TODO:` — marks unfinished work or a planned enhancement that has not been implemented yet.
- `TMP:` — marks temporary code (debugging aids, workarounds, scaffolding) that must be removed before the feature is considered complete.
- `DBG:` — marks diagnostic/debug code blocks used during development to inspect runtime state.
- `ref:` — marks source references pointing to related code, classes, constants, or `Domain(…)` groups elsewhere in the codebase. Serves only as human-readable traceability links.

### Optimization Markers (`opt:`)
<!-- when: adding a cache, memo, precomputed table or lazy value, or changing code near an opt: line -->

- `opt:` — marks a performance-driven implementation choice whose correctness rests on an assumption about code outside the marked lines. One line; the clause names that assumption, not the speed win.
  - Correct:
    ```js
    // opt: cached — valid while rows stay immutable after load()
    // opt: index built once — every caller passes the same sorted keys
    ```
  - An optimization the surrounding code cannot silently break (a `Set` for membership, a hoisted invariant) needs no marker. One that a change elsewhere can break always gets one — every cache, memo, precomputed table, lazily created value, or value reused across calls is the canonical case: what it stores goes stale the moment its assumption stops holding, and nothing in the code says so without the marker.
  - On a field, the `// opt:` line stands below the field comment and above the declaration; when the field carries a field block, the line stands directly above the block, so the block stays glued to the field.
  - Every `opt:` earns a test that violates the named assumption and proves the result stays correct or the cache is dropped — see *Knowledge-derived tests* in `lazy-js.testing-guidelines.md`. When a change touches a `Contract:`, a `Domain(…):` block, or the body of a function in a file, every `opt:` in that file is re-checked against the change, by the review and by that test.
  - `jscf` proves the clause is non-empty and that two shapes have an `opt:` in the comment run directly above them: a class field or module-level binding one of whose name words is `cache`, `caches`, `cached`, `memo` or `memoized`, and a statement that calls a function or method named `memoize` or `memo`. The words of a name are what is left after splitting it at underscores and at camelCase / PascalCase humps, compared without regard to letter case: `resultCache`, `RESULT_CACHE`, `#memoizedTails` and `memoTable` need the marker; `memory`, `memoryUsage`, `memorial` and `cacheable` do not. The rule goes by word, not by position, so `cacheKey` needs the marker too. JavaScript has no cache decorator to key on, so every other cache — a lazily filled field under another name, a `??=` initialization, a table built in a constructor — is found by the review phase; and whether the clause names the real assumption is the review phase's call in every case.

### Simplification Markers (`limit:`)
<!-- when: knowingly writing a simple version that will stop being enough at a larger scale -->

- `limit:` — marks a deliberate simplification with a known ceiling: the implementation is correct at the current scale but stops being adequate under the named condition. One line, naming the ceiling and the upgrade path.
  - Correct:
    ```js
    // limit: one request at a time, a queue per account if throughput matters
    // limit: O(n²) scan, index it if the list grows past a few hundred
    ```
  - Not `TODO:` — the code is finished as written; the marker records a boundary, not unfinished work.
  - Not `opt:` — that annotates a choice made **for** performance; this one annotates a choice made **against** it, knowingly.
  - Not `waiver:` — no checker rule is being broken.
  - `jscf` proves only that the clause is non-empty; whether it names a real ceiling and a real upgrade path is the review phase's call.

### Decision Markers (`Decision:`)
<!-- when: chose one design over another and the why should stay in the code, or reworking code marked Decision: -->

- `Decision:` — marks a recorded design decision: a real fork where the author chose X over Y and the why is worth keeping next to the code. Hybrid format: the thesis is mandatory on the marker line — `// Decision: <chose X, not Y> — <why>`; rationale or rejected alternatives that do not fit the line continue on the following `//` lines. A short decision stays a single line.
  - Correct:
    ```js
    // Decision: plain object over a class — the schema drifts with the config

    // Decision: <product>/<asset>#D-NNN — records are append-only
    // rejected in-place edits: anchors point at heading text,
    // rewriting the thesis breaks every inbound link
    ```
  - The marker is a standalone block in both forms — separated by an empty line from the surrounding code and from any other comments. Never glue it to a statement in place of the block's purpose comment, and never glue other comments to it: every `//` line adjacent to the block is treated as decision text.
  - A qualified token `<asset-or-product path>#D-NNN` at the start of the clause links the marker to a decision record in the spec catalog. Before reworking code that carries such a link, read the record it points to. A bare `D-NNN` without a path resolves to nothing and does not count as a link.
  - Record a decision only when all three tests hold: a real fork existed (at least two viable options were considered); revisiting is costly (the choice constrains further work, or reverting it touches more than one place); the why is not recoverable from the code and its artifacts. Consequences of an already-recorded decision, repository conventions, and anything dictated by existing code or contracts are not decisions.
  - Not `opt:` — that annotates a choice made **for** performance; this one records a fork with no performance motive.
  - Not `limit:` — that annotates a deliberate simplification with a named ceiling; a decision has no ceiling to name.
  - Not `waiver:` — no checker rule is being broken.
  - The clause is written in English, like every other comment — even when the linked registry record is in another language; the thesis is then a translated paraphrase and the original stays behind the link.
  - `jscf` proves that the thesis is non-empty and that a clause opening with a bare `D-NNN` carries its path; whether it records a real fork with an honest why is the review phase's call.

### Guard, Domain and Waiver Markers
<!-- when: a cast, suppression directive or dynamic import needs a waiver:, or telling guard: from Domain(…): -->

- `guard:` — marks a guard clause: an `if`, a `case` arm, or an equivalent `try`/`catch` validation that protects the code below from an invalid, missing, or degenerate input or state, by leaving early or by repairing the state. Not for the main path, a regular outcome, an accumulation, or a dispatch branch (see guard rules in Comments section above).
- `Domain(…):` — marks documentation comments that describe domain rules, mechanics, algorithms, or other domain-specific concepts (see Domain Comments section below).
- `waiver:` — marks an intentional exception from a coding rule. The comment must explain **why** the exception is justified; a bare `// waiver:` is a `jscf` finding. Where the line may stand, and the class-level form, are in *Waiver Comments* of `lazy-js.coding-guidelines.md`. A waiver is required whenever a banned pattern is unavoidable, and always for:
  - a type cast `/** @type {T} */ (expression)` (see Type Casting rules);
  - a suppression directive of a checker — `eslint-disable`, `eslint-disable-line`, `eslint-disable-next-line`, `@ts-ignore`, `@ts-expect-error`, `@ts-nocheck` — which additionally needs the operator's approval (*Error Suppression* in `lazy-js.coding-guidelines.md`). `jscf` reports a directive that has no waiver beside it, a line directive that names no rule, and — with no waiver able to lift the finding — `@ts-ignore`, `@ts-nocheck` and a block `eslint-disable` that names no rule;
  - a dynamic `import()`.

## Contract Comments
<!-- when: deciding whether a promise to callers deserves a Contract: block, and on which member -->
- `// Contract:` comments mark **significant caller-visible promises** that must survive refactoring.
- Significance — a contract is written only where calling code builds on the promise AND a plausible future change could silently break it. Both halves must hold: a promise nobody builds on is noise, and a promise no realistic edit can break needs no guard. Promises that meet the bar:
  - the order of a result, or which elements it excludes;
  - the precision of a result;
  - an error thrown under a named condition that the caller is obliged to handle;
  - an invariant tying several members of one class together;
  - data ownership ("returns a deep copy; mutating it never affects the original"), an override obligation, a lifecycle ordering ("must be called after X"), a coordinate or spatial invariant, a mandated algorithm.
- They are the **source of truth** for the `Guarantees` sections of documentation blocks — the `Guarantees` section must only contain items that trace back to a `Contract:` comment or the public protocol (see the Method Documentation rules in `lazy-js.documenting-guidelines.md`).
- Scope — a contract is written only where a caller or a subclass relies on it. Visibility is read from the name and the `export` keyword, as the coding canon defines them:
  - public methods, accessors, and classes;
  - protected members (`_name`) that subclasses override or call, and abstract or interface declarations;
  - exported module-level functions.
- A private helper carries no `Contract:` block and no `Guarantees` section. A private helper is a `#name` method — which the language lets nothing outside the class body reach and no subclass override — or a module-level function that is not exported. Its documentation-block summary states what it does, and a domain rule it implements goes in a `Domain(…):` block. A rule that a caller relies on is stated in the contract of the public method through which it becomes visible. A private helper has one reader, the maintainer of the same class, who reads its code anyway.

### Contract Samples for Private Helpers and Protected Hooks
<!-- when: looking for a sample of a contract on a public method over a private helper, or on a protected hook -->

- Correct — a private helper gets no contract; the promise lives on the public method that exposes it:
  ```js
    /**
     * Return an independent copy of the sink.
     *
     * Guarantees:
     *   - The returned snapshot is a fully independent deep copy; mutating it never affects the original.
     *
     * @returns {MemorySink} The copy.
     */
    snapshot() {
      // Contract:
      // The returned snapshot is a fully independent deep copy;
      // mutating it never affects the original.

      return this.#copyState();
    }


    /**
     * Copy every stored record into a new instance.
     *
     * @returns {MemorySink} The new instance.
     */
    #copyState() {
      // ...
    }
  ```
- Correct — a protected hook that subclasses override keeps its contract, on the declaration:
  ```js
    /**
     * Hook run once after every batch is processed.
     *
     * Guarantees:
     *   - Called exactly once per batch, after all records are written.
     *
     * @abstract
     * @protected
     */
    _onBatchEnd() {
      // Contract:
      // Called exactly once per batch, after all records are written;
      // an override may read batch state but never mutates the write queue.

      throw new Error("expected an implementation of _onBatchEnd, got a base call");
    }
  ```

### Contract Wording and Hollow Contracts
<!-- when: wording the text of a Contract: block, or judging whether an existing one is worth keeping -->

- What the text states: the principle of the interaction — what a caller may rely on and what the code on the other side owes it — never how the code delivers it. A contract survives any rewrite of the body that keeps the promise, so it names no internal step, data structure, algorithm, or call sequence. The one exception is a contract whose substance IS a specific method or formula — a mandated algorithm, an exact computation callers depend on — and then the contract names that method or formula and nothing else of the implementation.
- A **hollow contract** is a block that fails the significance test. Any one of five signs makes it hollow:
  1. it restates the documentation block's summary line, the signature, or a tag type — "returns a list of entries" on a method tagged `@returns {Entry[]}`, "returns a copy" on a method named `copy`;
  2. it describes how the code is built rather than what is promised — an internal step, a data structure, an algorithm, a call sequence;
  3. any correct implementation satisfies it, so no plausible change can break it;
  4. it copies the base class's or interface's contract verbatim (see placement by layer below);
  5. it sits on a private helper.
  A hollow block is not written, and an existing one is removed together with the `Guarantees` bullet it backs. The block's `Guarantees` section is not an input to sign 1: it is derived from the contracts, so it repeats them by design. A real fork with a reason behind it — "X is not done here because Y does it" — is a `Decision:` marker (see Marker Comments), never a contract.
- Wrong — hollow by sign 2; it describes how the property is built, and no caller builds on the rebuild:
  ```js
    /**
     * Mode the current settings select.
     *
     * @type {RunMode}
     */
    get mode() {
      // Contract:
      // The mode is rebuilt from the settings on every read
      // and never cached.

      return this.#settings.strict ? RunMode.STRICT : RunMode.LENIENT;
    }
  ```
- Wrong — a decision wearing a contract's marker; the why belongs on a `Decision:` line, and the caller-visible promise, if any, is the one the documentation block already carries:
  ```js
    /**
     * Copy the batch data of `other` into this instance.
     *
     * @param {BatchStore} other - Store to copy from.
     */
    copyFrom(other) {
      // Contract:
      // The index is not copied because a separate pass
      // recomputes it.

      // ...
    }
  ```
- Excluded independently of the significance test:
  - Presentation details: the exact wording or format of human-readable output — error message text, log lines, `toString` or inspection formatting. These are presentation, not API; pinning them freezes wording that must stay free to change. A contract on such a string is justified only when a caller demonstrably parses it programmatically, and then it names the parsed structure, not the prose.

### Contract Format, Placement and Upkeep
<!-- when: placing a Contract: block in a body, interface or override, or editing, removing or testing one -->

- Format:
  - Place the comment **inside the method or class body**, on its own lines, above the code it governs — separated from it by a blank line, and from everything above by a blank line or by the line that opens the body, per the standalone-block rule in Marker Comments. The documentation block stays outside the body, glued to the signature; the contract is the first thing inside.
  - Start with `// Contract:` on its own line (no text after the colon).
  - The guarantee text follows on subsequent `//` comment lines:
    ```js
    // Contract:
    // The returned snapshot is a fully independent deep copy;
    // mutating it never affects the original.
    ```
  - Placement by layer. A guarantee that an interface declares for every implementation is written once, on the abstract declaration in the interface: the block sits inside the abstract method's body, above its `throw`, and states what every implementation MUST honour. An implementation of that method in a subclass never repeats the block; its `Guarantees` section carries the promise and traces it to the interface's contract. A public or protected method with no interface declaration keeps its contract at the load-bearing spot in its own body.
  - A structural interface (a `Protocol` type definition) has no body to hold a block: its promises are stated in the type definition's documentation block, and the contract block is written in the abstract base class that implements the protocol, or in each implementation when no base exists.
  - A contract that only one implementation adds on top of the interface's promise, and that callers of that concrete class rely on, goes in that implementation and is not lifted to the interface.
- Treatment rules:
  - Never remove or alter `// Contract:` comments without explicit user approval.
  - When generating or updating a method's `Guarantees` section, include every `Contract:` comment from that method.
  - Every `Contract:` block, including one the class inherits from an interface declaration, becomes at least one test of the implementation — see *Knowledge-derived tests* in `lazy-js.testing-guidelines.md`.
  - When a method carries the same `Contract:` block on both its interface declaration and its implementation, the duplicate on the implementation is a finding: keep the interface's block, drop the implementation's, and keep the implementation's `Guarantees` section pointing at the interface.
  - `jscf` proves that the marker line carries nothing after its colon, that at least one `//` line of text follows it, and that the block stands inside a function or class body; whether the promise is significant is the review phase's call.

## Domain Comments
<!-- when: code implements a product rule, formula or mechanic: choosing the Domain group, place and content -->
- Domain comments (`// Domain(group name):`) are special documentation comments that describe domain rules, mechanics, algorithms, or other domain-specific principles.
- The **group name** in parentheses categorizes the comment by topic. **Always use a group listed in the project's domain-groups dictionary** (the path `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get wiki --key domains/dictionary --scope merged` prints, else `docs/guidelines/domain-groups.md`, as the `/lazy-wiki.knowledge-sweep` `scope` verb resolves it — a language-neutral project registry shared by every language's markers; `<core-cli>` is the core plugin's `bin/lazycortex-core` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_js_locator.py root lazycortex-core` prints). Do not invent new groups without explicit user approval.
- The group `unfiled` is **reserved**: it marks a block whose real group is not in the dictionary yet. The sweep's `dictionary-apply` verb refuses to list it (`reason: reserved_group`), and the checker flags every `Domain(unfiled)` block until the operator adds the real group and renames the block.
- Domain comments explain **principles and concepts**, not method implementation details.
- A `Domain(…):` block that states a formula or a rule is the source of expected values in tests: the test works them out by hand from the block, never from the implementation — see *Knowledge-derived tests* in `lazy-js.testing-guidelines.md`.
- Domain comments must always be placed **inside methods or functions**, near the code that implements the described mechanic, or **at class body level** when documenting class-level constants or weight mappings that are not tied to a single method, or **inside the literal of an enum or a frozen constant object**, above the members they describe. Never place Domain comments between class definitions, above class definitions, or at module level outside a class, function or such a literal. When a constant or mapping is used by only one method, prefer placing the Domain comment inside that method.
- Never describe what "this method does" or how the code works internally. Instead, describe the underlying domain mechanics, formulas, or rules that the code implements.
- Focus on answering "what are the rules/principles?" rather than "what does the code do?"
- **Never reference code constructs** (class names, method names, variable names, constants, module paths) in Domain comments. Domain comments describe domain concepts and rules in plain language, not code.
- Domain comments are written for human reading and for extraction: the wiki plugin's domain routine turns each block into a document of its own, named by the block's title, and regenerates it whenever the block changes, so a block's wording is published prose, not a private note.

### Domain Block Format and Samples
<!-- when: typing out a Domain(…): block: group name spelling, title line, body, sample blocks -->

- Format:
  - Start with `// Domain(group):`.
  - The group name is lowercase and carries at least two dot-separated segments — the subject area, then the topic inside it (`orders.lifecycle`, `geometry.grids`). A single word is never a group name: it names an area with no topic or a topic with no area. The first segment names a subject area, never a package or directory; a segment naming a family of things is plural (`grids`, `shapes`), one activity or quality is singular; a group names a subject, never a formula. Dots lay the group out in the generated documentation tree: every segment is a directory under the configured output root (`docs/domains` unless the project sets its own), and the last one holds the group's folder note and one document per block — `Domain(billing.taxes)` becomes the `billing/taxes/` folder, opened by `taxes.md`.
  - Use `// #` for the title line, as the first line after the header. The title names the block's published document; a block without one gets no document, and two blocks of one group with the same title share one document.
  - Continue with `//` for the body text describing the principles.
  - The block is a standalone block under the boundary rule of Marker Comments: directly under the line that opens the body or after an empty line, and followed by an empty line.
- Example format:
```js
// Domain(network.retries):
// # Title of the concept
// Description of the domain mechanics, principles, or rules.
// Additional details about how the system works conceptually.
```
- Correct (describes domain principles):
```js
// Domain(network.retries):
// # Retry backoff
// When a request fails with a transient error, it is sent again after a waiting period.
// Each wait is twice as long as the one before it, starting from the base delay and capped by the
// maximum delay. Once the retry budget is spent, the request is reported as failed and no further
// attempt is made.
```
- Wrong (describes method behavior):
```js
// Domain(network.retries):
// # Retry backoff
// This method checks whether another attempt is allowed. It reads the retryPolicy from state
// and compares the attempt counter with maxRetries. If the budget is spent, the method sets the
// requestState to FAILED and updates the error log accordingly.
```

## Checker Mapping
<!-- when: a jscf finding on a comment or marker, by id, needs its rule or whether a waiver lifts it -->
The `jscf` phase of `chk-js` proves the form and the position of a comment; whether its words say anything true is the review phase's call. The check is the name a finding line carries in square brackets; the ids are those of the checker's findings.

| Rule | What `jscf` proves | Check | Finding |
|---|---|---|---|
| Comment form | No plain `/* … */` block comment. | `comment-form` | `PLAIN_BLOCK_COMMENT` |
| Purpose comment | Every block after a blank line inside a function or method body opens with a `//` comment that is no waiver and no tooling directive (`check_block_comments`). The first statement under a `Contract:`, `Domain(…):` or `Decision:` block that opens the body is not asked for one. | `block-comment` | `NO_PURPOSE_COMMENT` |
| Clause comments | A `catch {` without a binding has a purpose comment on the line above the clause; a `catch` with an empty body is reported. | `clause-comment`, `silent-catch` | `CATCH_NO_COMMENT`, `SILENT_CATCH` |
| Constructor blocks | In a constructor with more than one statement, `super(…)` has a purpose comment above it and a blank line below it. | `super-call-block` | `SUPER_CALL_BLOCK` |
| Capitalization by position | The comment glued above a class field, a module-level binding or a member of a constant literal starts with a capital and ends with a period; the first line of a comment run in a body, and a `guard:` / `opt:` / `limit:` / `waiver:` clause there, does not open with a capitalized plain word; the `// #` title and the first text line of a knowledge block open with a capital. | `comment-capitalization` | `COMMENT_DECLARATION_CAPITAL`, `COMMENT_DECLARATION_PERIOD`, `COMMENT_BODY_CAPITAL`, `KNOWLEDGE_TEXT_CAPITAL` |
| Grounding | None of the fixed grounding phrases (“following the same pattern”, “the same pattern as”, “as is done in”, “for the model”, “modelled on”, “by analogy with”) in a comment or a documentation block. | `grounding-phrase` | `GROUNDING_PHRASE` |
| Markup | No LaTeX or math markup, and no double backticks, in any comment. | `comment-markup` | `LATEX_MARKUP`, `DOUBLE_BACKTICK` |
| Language | Every letter of a comment belongs to a script of `allowed_languages` (`check_language`). | `language` | `LANGUAGE_COMMENT` |
| Spec links | No path to a `.md` file under a directory of `spec_link_paths` in a line comment, a block comment or a documentation block, one finding per path; the `<path>#D-NNN` token on the line of a `// Decision:` marker passes. | `spec-link` | `SPEC_LINK_COMMENT`, `SPEC_LINK_DOC` |
| Imports | No comment inside the import block. | `import-comment` | `IMPORT_COMMENT` |
| Marker clauses | `guard:`, `opt:`, `limit:`, `Decision:` and `waiver:` carry text after the colon; a `Decision:` clause that opens with `D-NNN` carries the path in front of it. | `marker-clause` | `MARKER_NO_CLAUSE`, `DECISION_BARE_LINK` |
| Caches | A field or module-level binding with a cache word in its name, and a `memoize` / `memo` call, have an `opt:` in the comment run above. | `cache-marker` | `CACHE_NO_OPT` |
| Block markers | A `Contract:`, `Domain(…):` or `Decision:` block has an empty line (or the line that opens the body) above it and an empty line below it. | `marker-clause` | `BLOCK_MARKER_GLUED_ABOVE`, `BLOCK_MARKER_TOUCHES_BELOW` |
| Contract blocks | Nothing after the colon of the marker line; at least one text line under it; the block stands inside a function or class body. | `marker-clause` | `CONTRACT_MARKER_TEXT`, `CONTRACT_NO_BODY`, `CONTRACT_PLACEMENT` |
| Domain blocks | The group is lowercase with at least two dot-separated segments; the `// #` title is the first line under the header; the block stands inside a function body, a class body or an object literal; the text holds no “this method” wording, no `this.<member>` and no UPPER_SNAKE name; `Domain(unfiled)` is reported until it is refiled. | `marker-clause` | `DOMAIN_GROUP_FORMAT`, `DOMAIN_NO_TITLE`, `DOMAIN_PLACEMENT`, `DOMAIN_CODE_REFERENCE`, `UNFILED_DOMAIN` |
| Markers in documentation blocks | No marker inside a `/** … */` block. | `doc-marker` | `D7_MARKER` |
| Suppression directives | A directive has a waiver beside it and names its rule; `@ts-ignore`, `@ts-nocheck` and a block `eslint-disable` without a rule are reported whatever waiver stands beside them; `// noinspection` stands alone with its explanation on the next line. | `suppression` | `SUPPRESSION`, `SUPPRESSION_NO_RULE`, `SUPPRESSION_BANNED`, `NOINSPECTION_NOT_STANDALONE`, `NOINSPECTION_NO_REASON` |

A waiver lifts `PLAIN_BLOCK_COMMENT`, `COMMENT_BODY_CAPITAL`, `GROUNDING_PHRASE`, `LANGUAGE_COMMENT`, `SILENT_CATCH` and `SUPPRESSION`; no waiver lifts the others.

### Comment Rules Left to the Review
<!-- when: reviewing comments for what no checker proves, or jscf is green and you ask what may still be wrong -->

What the other phases prove: the `eslint` phase, the space after `//` (`@stylistic/spaced-comment`); the `tsc` phase, nothing in this file.

What only the review phase judges (`chk-js review`, the checklist of `lazy-js.code-reviewer`):

- **Whether a comment states a purpose** — a restatement of the code, a label for the syntax, a stale comment; whether complex logic is explained; whether blank lines fall on logical boundaries. Comment density inside a body is judged here, block by block.
- **Guard semantics** — whether a `// guard:` sits on a protective branch, and whether a protective branch lacks one.
- **Marker substance** — whether an `opt:` names the real assumption, a `limit:` a real ceiling and upgrade path, a `Decision:` a real fork; a cache under a name `jscf` does not key on; a clause written in another language than English behind a Latin alphabet.
- **Contract substance** — significance, the five signs of a hollow contract, a block mirrored on a declaration and its implementation, a block on a private helper, a promise or a mechanic left unmarked.
- **Domain substance** — a block that describes the code rather than the subject, a camelCase or PascalCase code name or a backticked code token in its text, a formula used as a group name. Whether the group is listed in the project's dictionary is read by no checker: the `inventory` verb of `/lazy-wiki.knowledge-sweep` lists the unknown groups, and the review phase reports one it meets.
- **Wording `jscf` does not list** — a rule grounded in another module's example in other words than the fixed phrases; the capitalization of a module-level comment that stands on no declaration and of the sentences after the first of a run.
- **Placement and count** — a side comment where the intent is obvious, a comment on self-explanatory code, one comment per line in an error-handling block where a single one above the clause is asked for, a comment that explains an `else` or `finally` clause and does not stand above it.
- **Preservation** — a marker removed or reworded by a change, without approval.
