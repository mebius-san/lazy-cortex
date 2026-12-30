---
description: Documentation-block rules (class, method, accessor, field, type definition, module) with their pattern galleries, for plain JavaScript projects that adopt these conventions.
size-waiver: "read whole by whoever writes or reviews a documentation block — `lazy-js.code-reviewer` and every documentation-writing agent need the rules, the blockers and the galleries together"
---
# Documentation Standards
<!-- when: unsure what counts as a documentation block, or which file rules on it -->

Documentation-block rules (class, method, accessor, field, type definition, module) with their
pattern galleries, for plain JavaScript projects that adopt these conventions. Comments — purpose
comments and guard clauses, marker comments, contract comments, and Domain comments — live in the
sibling `lazy-js.comment-guidelines.md`.

A **documentation block** is the JSDoc comment `/** … */` glued above the class, function, method,
accessor, field or type definition it documents. It has two parts: **prose** — a summary, a scope
paragraph and named sections — and, below it, **tags** (`@param`, `@returns`, …). The tags carry the
types: they are the only type annotations of a plain JavaScript source, and the `tsc` phase of
`chk-js` checks them.

## LLM Output Contract — Documentation Block Overrides

### Zero-Tolerance Blockers
<!-- when: about to write or finish any documentation block: what must never appear in it -->

- Zero-tolerance blockers (must never appear):
  - Removing a correct `@param`, `@returns`, `@yields`, `@throws`, `@template` or `@type` tag that matches the code, or removing a correct field comment or field block from a field the class declares.
  - Adding Notes that restate the summary, list private internals (e.g., `#idxType`, `_crdType`), mention storage or backing fields, or contain obvious tautologies (“Stores X.”, “Keeps Y.”).
  - Migrating content from `@template`, `@param`, `@returns`, `@yields`, `@throws` to Notes, or writing any of them as a prose section (`Args:`, `Returns:`, `Yields:`, `Raises:`, `Type Parameters:`).
  - Starting section text in the same column as the section name.
  - Adding any custom section or any tag that is not described in these guidelines.
  - Skipping mandatory sections and tags when criteria are met.
  - Keeping any empty line before the Summary section or at the end of the documentation block.
  - Listing fields in a class block — an `Attributes:` section, `@property` / `@member` / `@field` tags, or prose that walks through the fields — regardless of perceived importance or documentation value. Fields are documented at their declarations.
  - Naming a private field (`#name`) or a protected field (`_name`) in the Summary, Scope, Responsibilities or Guarantees of a public class or member.
  - Adding a documentation block to a function that is defined inside another function or method.
  - Adding `TODO:`, `TMP:` or any other information about work in progress if the class or method is not finished yet.
  - Adding `DBG:`, `ref:`, `Domain(…):` or any other special comments or tags in the documentation block.
  - Adding `@param`, `@returns`, or `@yields` to a getter, or `@returns` to a setter or a constructor.
  - Writing a tag without its braced type where the schema gives it one, or restating the type in the description (“A string with …”, “Array of …”).
  - Adding implementation steps in Summary or Scope, e.g., “It validates…,” “It sets up…,” “It assigns…,” or “with the given X and Y…”, or a Summary that chains imperative steps (“Enter …, install …, and render …”) instead of stating one caller-visible outcome.
  - Mentioning private internal components or backing storage in Scope or Notes unless explicitly part of the public API — whether by a `#private` or `_protected` name or by the component's role (filter, cache, handler, registry, buffer, dispatcher).
  - Rewriting Scope to include algorithms, loops, or call sequences instead of caller-visible guarantees. Narration phrases such as “interpolates X through Y”, “iterates over”, “by combining”, “under the hood”, “internally”, “sourced from”, “extended with” mark it.
  - Adding speculative future plans (“Future additions can be added”, “Could be extended with”); they are not a caller contract.
  - A Summary of a constructor or of a platform-named method (`toString`, `toJSON`, `[Symbol.iterator]`, `[Symbol.dispose]`) that only restates the name (“Create a new instance”, “Convert to JSON”, “Return the iterator”, “Dispose the object”) with no caller-visible purpose.
  - Grounding a rule in an example from another module (`as X does in path/to/module.js`) in `Subclassing`, `Notes`, or `Guarantees`; a documentation block states the rule and stops.
  - Exceeding the line length limit (what `"${LAZYCORTEX_PYTHON:-python3}" <js-cli> config-get jscf --key max_line_length` prints; `<js-cli>` is the plugin's `bin/lazycortex-js` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_js_locator.py root lazycortex-js` prints).

### Preserving, Omitting and Normalizing Sections
<!-- when: editing an existing documentation block, or unsure whether to keep, move or omit a section -->

- Preservation rules:
  - When editing an existing documentation block, keep all valid parts intact unless they are: Probably wrong or Do not describe the current code or describe it incorrectly or Violate these guidelines.
  - Do not remove existing **Guarantees** sections from method blocks unless they are factually wrong or contradict the current code behavior.
  - Do not remove or weaken sentences that describe caller-visible invariants or postconditions (for example, index alignment between frame states, turns, and chapter entities), unless they are clearly incorrect.
  - When in doubt whether an existing sentence describes an internal algorithm or a caller-visible guarantee, treat it as a guarantee and keep it, preferably under **Guarantees**, but do not create any new guarantees based on the implementation.
  - If a block currently places a caller-visible invariant or postcondition in **Notes** (for example, that lists are kept in sync and share the same indices), you may move that bullet into a **Guarantees** section instead of deleting it. The content must remain semantically equivalent or stricter.
  - An existing inventory sentence is not a caller-visible invariant. Compress it to the kind of answer it enumerates; never extend it with the new item.
  - Never change the type inside a tag's braces while editing prose. A type is code: `tsc` checks it, and a change to it is a code change, not a documentation fix.
- No-filler rules:
  - If there is nothing meaningful to add to a particular section, omit that section.
  - If you can't determine something from the code do not generate it based on your imagination, omit it.
  - If a function is defined inside another function or method, do not add a documentation block to it.
- No-change rules:
  - If a section violates the rules, normalize and fix it, but do not delete or move it.
  - Always keep a section if it exists, unless it is empty or redundant.

### Special Comments Met in the Documented Code
<!-- when: the code being documented carries TODO, TMP, DBG, opt, limit, Decision, ref or Domain comments -->

- `TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `guard:`, `limit:`, `Decision:`, `Domain(…):` and other special comments interpretation rules:
  - Treat any code or comments marked with `TMP:` as non-existent for the purposes of documentation, behavior description, and refactoring suggestions. Do not mention `TMP:` blocks or derive documented behavior from them.
  - Treat any code region marked with `TODO:` as if it were already fully and correctly implemented. Do not mention missing implementation, stubs, placeholders, or the need to finish `TODO:` blocks in documentation blocks, Notes, or any other generated text, even if the underlying code is incomplete.
  - Treat `opt:` comments as optimization annotations naming the assumption a performance-driven choice rests on. Never carry that assumption into the documentation block — document what the code does, not what its cache relies on. Do not alter or remove them.
  - Treat `limit:`-marked code as complete and correct as written. Never describe it as incomplete, temporary, provisional, or in need of the named upgrade, and never carry the ceiling into the documentation block — document exactly what the code does today. Do not alter or remove the comments.
  - Treat `Decision:`-marked code as settled as written. Do not silently revisit the recorded choice, and never carry the rationale into the documentation block — document what the code does, not why the fork was taken. Do not alter or remove the comments.
  - `ref:` comments are source references that point to related code, classes, constants, or `Domain(…)` groups elsewhere in the codebase. They serve only as human-readable traceability links and never reach a documentation block. Do not alter or remove them.
  - Ignore any comments or tags like `DBG:`, `Domain(…):` in the code for the documentation generation or modification process.

### Change Rules
<!-- when: an existing block has a wrong section or tag order, a missing tag or one big Scope -->

- Change Rules:
  - If you can convert one big Scope section into the correct sections, do it.
  - If you can add meaningful missing sections, do it.
  - You must fix the section order and the tag order if they are wrong.
  - You must fix or change the section if it violates the guidelines or if its usage is wrong.
  - You must add missed `@template`, `@param`, `@returns`, `@yields`, or `@throws` tags, and a missed field comment or field block.

### Style Rules
<!-- when: wording and indenting block text, or writing a formula, math or inline code in a block or comment -->

- Style rules:
  - Use complete sentences and end them with periods.
  - Keep paragraphs short and task-oriented.
  - Avoid redundant sections when there is nothing meaningful to add.
  - Start section text with two spaces of indentation relative to the section title.
  - Keep every text line within the line length limit (what `"${LAZYCORTEX_PYTHON:-python3}" <js-cli> config-get jscf --key max_line_length` prints).
  - Use single backticks for inline code; double backticks are another markup's flavour and are never used.
  - No LaTeX or math markup anywhere in JavaScript source — documentation blocks and ALL comments alike: `Domain(...)` blocks, `Contract:` blocks, `Decision:` markers, and plain `//` comments. Forbidden in any block section and in any comment: `$...$` / `$$...$$` inline and block math, `\(...\)` / `\[...\]` delimiters, and backslash commands (`\frac`, `\sum`, `\in`, `\leq`, `\geq`, `\cdot`, `\times`, `\alpha`–`\omega`, `\sqrt`, `\mathbb`, etc.). Write formulas in plain prose with backticked identifiers and unicode operators where needed (e.g. "the effective factor is `1 - r`, with `r` in `[-1, 1]`"). Source is read in the editor by humans and by JavaScript tooling, neither of which renders math; producing Obsidian-compatible LaTeX from these plain-text formulas belongs to the markdown-assembly tooling, at build time.

## Documentation Blocks
<!-- when: starting a documentation block: what needs one, its delimiters, position, waiver lines, tag order -->
- Coverage: All classes, functions, methods, getters and setters must have documentation blocks — `#private` and `_protected` ones included — and so must every enum and every type definition. Fields are covered by the Field Documentation rules below.
- Style: A documentation block is a JSDoc comment. `/**` and `*/` each stand on a line of their own, and every line between them starts with ` * ` (a bare ` *` for an empty line). A block that would fit on one line is still three lines.
  - The one single-line form is a bare type annotation: `/** @type {T} */` above a local variable, or in front of a parenthesized expression as a cast. It holds the one tag and nothing else; it is an annotation, not a documentation block, and none of the rules below apply to it.
- Placement: The block is glued to what it documents — no blank line between ` */` and the declaration — and stands outside the body. The blank lines the coding canon asks for between members come before the block.
  - The only lines that may stand between a block and its declaration are the declaration's own `// waiver:` line, its `// eslint-disable-next-line` directive and its `// @ts-expect-error` directive — any of them, each at most once, in that order: a directive applies to the line below it, so it cannot stand above the block. The block stays glued across them, and `tsc` still reads its types. Any other comment there, the three in another order, and any empty line detach the block.
- Focus: Describe externally visible behavior and purpose. Omit internal algorithms and implementation details.
- Layout: prose first, tags last.
  - Prose: the Summary, the Scope paragraph, then the named sections in their fixed order. A named section is a `Name:` line followed by an indented body.
  - Tags: one group after the prose, separated from it by exactly one empty line, with no empty line inside the group.
  - Tag order, fixed: `@abstract`, `@protected`, `@override`, `@deprecated`, `@template`, `@extends`, `@implements`, `@typedef` or `@callback`, `@type`, `@property`, `@param`, `@returns`, `@yields`, `@throws`. No other tag is used — in particular none of the aliases and visibility tags JSDoc also knows (`@return`, `@arg`, `@yield`, `@exception`, `@prop`, `@private`, `@public`, `@static`, `@example`, `@see`).
```js
/**
 * Summary sentence.
 *
 * Scope paragraph.
 *
 * Guarantees:
 *   - One guarantee.
 *
 * Notes:
 *   - One caveat.
 *
 * @template T - What it stands for.
 * @param {string} name - Description.
 * @returns {number} Description.
 * @throws {RangeError} If the value is out of range.
 */
```

### Tag Forms, Typing and Summary Line
<!-- when: writing a tag line, its type or description, a code name in prose, or the first sentence of a block -->

- Tag forms:
  - `@abstract`, `@protected`, `@override`: the bare tag.
  - `@deprecated`: one sentence naming what to use instead.
  - `@template`: `@template Name - Description.`, or `@template {Bound} Name - Description.` for a bounded parameter.
  - `@extends {Base<Args>}`, `@implements {Protocol}`, `@type {T}`, `@typedef {T} Name`, `@callback Name`: no description.
  - `@property`: `@property {T} name - Description.`
  - `@param`: `@param {T} name - Description.`; an optional parameter is written `[name]`.
  - `@returns` / `@yields`: `@returns {T} Description.` — concise prose only.
  - `@throws`: `@throws {ErrorClass} If <condition>.`
  - A description that does not fit its line continues on the next lines, indented two spaces relative to the tag.
- Typing: The type lives in the tag's braces and nowhere else. The description never restates it — not its name, not “optional”, not “or `null`” as a bare echo of `| null`; it says what the value means, and what `null` means when the type allows it.
- Identifiers: In narrative text, wrap code identifiers in backticks (e.g., `ClassName`, `methodName`, `module.func(arg)`). In a tag, the name after the braces must match code exactly, with no backticks or extras; wrap other identifiers in backticks within the description.
- Practical rule: If the identifier is the tag's own name, do not wrap it. Elsewhere, wrap it in backticks.
- Summary line rules:
  - The first line is a single, complete sentence that starts with a capital letter and uses the imperative mood.
  - Leave one blank line after the summary before any additional details.
  - Examples: Good — “Parse the input and return a normalized table”. Bad — “parses the input and returns a normalized table”.

## Class Documentation
<!-- when: writing the Summary or Scope of a class, enum or protocol, or ordering the sections of its block -->
- Keep the following order of sections when they exist: Summary, Scope, Responsibilities, Guarantees, Subclassing, Notes — plus any project-registered sections at their configured positions — then the tags `@abstract`, `@deprecated`, `@template`, `@extends`, `@implements`. Fix the order if it is wrong.
- Summary line.
  - Summary is mandatory. If non-compliant, normalize it; do not delete or move. Always keep a Summary section for every class.
  - The first line is a noun phrase: “Planner for nightly batch jobs.”
  - Avoid “This class …”.
  - Style:
    - This section must not have an empty line before it.
    - This section must not have a title.
- Scope:
  - For all cases:
    - Do not mention any input arguments or parameters in the Scope section.
    - Do not mention base classes or inheritance details.
    - Omit internal algorithms, data structures, and implementation notes.
    - In Summary and Scope, name no methods (say what the class does, not which methods do it), no API or protocol wiring, and no architecture jargon that tells a caller nothing about the class.
    - Omit the title 'Scope' for this section.
    - These rules override external style guides where they conflict.
    - For enums describe what the enum represents and how it is used by callers but do not use particular enum members in the description and to make descriptions more general. Description must be invariant to the addition or removal of enum members.
    - Name the kind of answer the class gives, never the list of its answers. A sentence that walks through every measure, field, axis, case or branch the class handles, one by one, is an inventory of its members, not a description of behaviour; the field declarations and the methods' own documentation blocks carry the items. The test: adding one more method, field or case must not require editing the Scope. A sentence with four or more parallel how/whether/what clauses is the usual sign.
  - For a common case:
    - Describe what the class represents and how it is used by callers.
  - For abstract bases and protocols:
    - Describe the purpose and role of the class in the system.
    - Omit internal algorithms, data structures, and implementation details.
  - Style:
    - This section must have an empty line before it.
    - This section must not have a title.

### Responsibilities of a Class
<!-- when: a class coordinates others, has side effects, or is an abstract base: listing its duties -->

- Responsibilities:
  - Allow this section only and only if there are meaningful caller-visible responsibilities to document based on the class code and behavior.
  - Typical triggers include:
    - The class orchestrates or coordinates other components, workflows, or main loops (e.g. planners, managers, controllers).
    - The class performs visible side effects beyond returning values, such as I/O, logging, event emission, registry updates, DOM writes, or scheduling.
    - The class exposes multiple public methods whose interplay forms a caller-visible contract not obvious from names alone.
    - The class participates in asynchronous execution, shares state between event handlers, or runs across workers, where caller expectations must be set.
    - The class is an abstract base or a protocol and defines required behaviors for implementers.
    - The class uses caching or lazy evaluation that changes when and how results appear to callers.
  - What to include:
    - High-level duties the class fulfills, observable behaviors, side effects, and guarantees to callers. Describe the “what”, not the “how”.
  - What to exclude:
    - Algorithms, data structures, and micro-flow details.
  - Style:
    - Must be a bulleted list, even for a single item.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by a hyphen, and a space.
    - Must be indented under the section; do not use bullets at column zero.
    - The section must have an empty line before it.

### Guarantees of a Class
<!-- when: a class keeps an invariant, ordering, immutability or lifecycle state that callers rely on -->

- Guarantees:
  - Allow this section only and only if there are meaningful caller-visible guarantees to document based on the class code and behavior.
  - Typical triggers include:
    - Any relationship between public fields must always hold, including bounds, units, shapes, or cross-field dependencies.
    - The class guarantees ordering, uniqueness, identity stability, or immutability across calls.
    - The class defines an equality method, an ordering comparison, or exposes keys/ids that underpin equality or lookup semantics.
    - The class promises iteration order, stability of results, or determinism given fixed inputs and seed.
    - The class maintains caches, memoized values, or derived views whose validity depends on explicit conditions or invalidation rules.
    - The class claims to be safe under overlapping asynchronous calls, reentrant, or confined to one execution context, or becomes immutable (frozen) after construction.
    - The class has lifecycle states (e.g. initialized → active → closed) with conditions that must hold in each state.
    - The class serializes/deserializes data and relies on schema or version constraints that must remain consistent.
    - Numeric domains, ranges, or unit constraints must always be satisfied in public fields or results.
    - External resource handles (e.g. attached element, open session) must obey “attached/not-attached” or “open/closed” invariants visible to callers.
  - What to include:
    - Conditions that must always hold after construction and across method calls, including relationships between fields, ordering guarantees, identity/uniqueness constraints, and concurrency guarantees. Include only statements that are testable.
  - What to exclude:
    - One-off preconditions or optional behaviors.
  - Style:
    - Must be a bulleted list, even for a single item.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by a hyphen, and a space.
    - Must be indented under the section; do not use bullets at column zero.
    - The section must have an empty line before it.

### Subclassing Section of a Class
<!-- when: a class is meant to be extended, or already has derived classes -->

- Subclassing:
  - Required by default for extensible classes.
    - Add only if the project has derived classes from this class or if the class is designed for inheritance (not final).
    - Omit for final classes not intended for inheritance.
    - Omit for all enums because they are not subclassable.
  - What to include:
    - Subclassing guidelines for extensible types.
    - Initializations that must be performed in derived classes.
    - Important protected or public fields that need to be set in derived classes to change the behavior.
    - Fields, protected and public, that must be initialized in derived classes.
    - Initialization order dependencies in complex hierarchies.
  - What to exclude:
    - Restatements of responsibilities, guarantees, or general usage notes unrelated to inheritance.
    - `#private` members: a subclass cannot reach them.
  - Style:
    - Must be a bulleted list, even for a single item.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by a hyphen, and a space.
    - Must be indented under the section; do not use bullets at column zero.
    - The section must have an empty line before it.

### Project-Registered Sections
<!-- when: a class block has a section outside the canon, or extra_docstring_sections is being set -->

- Project-registered sections:
  - A project may register additional class-block sections in its `package.json` via `"lazy-js"` → `"jscf"` → `"extra_docstring_sections"`: an array of objects, each with the keys `"name"` (the section name), `"style"` (`"bulleted"`, `"definition"` or `"plain"`), an order anchor `"after"` or `"before"`, and the optional flag `"ref_exempt": true` for a section whose body carries `ref:` lines consumed by project tooling; `"${LAZYCORTEX_PYTHON:-python3}" <js-cli> config-get jscf --key extra_docstring_sections` prints the registered ones.
  - The content rules for such sections live in the project overlay (`docs/guidelines/js/documenting_guidelines.md`), not in this canon. The checker enforces only order, list style, and the `ref_exempt` shield.
  - Order anchors (`"after"` / `"before"`) must name a built-in section or a previously declared entry; an unresolved anchor appends the section at the end of the prose order. A registered section is prose and always stands above the tags.
  - Registered sections with `"style": "definition"` are skipped by the private-name narrative check (D9), like the tag lines.

### Notes of a Class
<!-- when: a class has a caveat for callers: mutability, caching, cost, serialization, compatibility -->

- Notes:
  - Allow this section only and only if there is something meaningful to add based on the class code and behavior.
  - What to include:
    - Caller-visible caveats.
    - Performance implications.
    - Compatibility constraints.
    - Serialization format hints.
    - Environment assumptions.
  - What to exclude: Restatements of responsibilities or invariants.
  - Boundaries:
    - Errors and their triggers belong under `@throws`.
    - Do not restate returned values or iteration behavior; keep those in `@returns` or `@yields`.
    - Do not list public fields; they are documented at their declarations.
    - A deprecation is the `@deprecated` tag, never a note.
  - Style:
    - Must be a bulleted list, even for a single item.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by a hyphen, and a space.
    - Must be indented under the section; do not use bullets at column zero.
    - The section must have an empty line before it.
  - Allowed (caller-visible) only:
    - Mutability and concurrency caveats.
    - Caching or laziness and invalidation triggers.
    - Performance or cost at a high level (e.g. “O(n) on first access.”).
    - Lifecycle, serialization, or compatibility constraints.
  - Prohibited:
    - Internal storage details (backing arrays, typed-array kinds, private names like `#idxType`, `_crdType`).
    - Restating the summary or duplicating the field documentation.
    - Repeating types or annotations in prose.

### Class Tags, Fields and Interface Bases
<!-- when: a class is abstract, generic, a protocol or implements one, or its block is about to list fields -->

- `@abstract`:
  - Mandatory on a class that is never instantiated directly, and on each of its abstract methods.
- `@template` (the type parameters):
  - Mandatory when the class has any type parameters.
  - Add this tag only if the class is generic and has type parameters.
  - What to include:
    - Type parameters and their constraints: the bound goes in the braces, the meaning in the description.
  - What to exclude:
    - Private internals, and the bound restated in words.
  - Style:
    - One tag per type parameter, in declaration order.
    - `@template Name - Description.` — a noun phrase that ends with a period.
- `@extends` and `@implements`:
  - `@extends {Base<Args>}` is written only when the base class is generic and the type arguments must be stated; the `extends` clause says everything else.
  - `@implements {Protocol}` is mandatory when the class is written to satisfy a structural interface (a `Protocol` type definition); `tsc` then verifies that it does.
- Fields (what replaces an attribute list):
  - A class block carries no attribute list of any kind. Every field is declared in the class body and documented there — see Field Documentation below — so the description sits beside the declaration, the type beside the name, and neither can drift from the code.
  - The private-attribute ban carries over as two rules: the class block never names a `#private` or `_protected` field outside **Subclassing** and **Notes** (and `#private` nowhere at all), and a field's own comment is written for the maintainer of the class when the field is private and for the caller when it is public.
  - Enum members follow the same rule: each member is documented at the member (see Enum Documentation).
- Interface / abstract base / protocol specifics:
  - Start with “Interface base for …” or “Abstract base for …” or “Protocol for …”.
  - State behavioral contracts, not implementations.
- See the Class Documentation Patterns and Good Examples section below.
- See the Bad Class Documentation Examples section below.

## Method Documentation
<!-- when: writing the Summary or Scope of a method, constructor or function, or ordering its sections -->
- These rules cover methods, the `constructor`, and module-level functions.
- Keep the following order of sections when they exist: Summary, Scope, Guarantees, Overriding, Notes, then the tags `@abstract`, `@protected`, `@override`, `@deprecated`, `@template`, `@param`, `@returns`, `@yields`, `@throws`. Fix the order if it is wrong.
- Summary line.
  - Summary is mandatory. If non-compliant, normalize it; do not delete or move. Always keep a Summary section for every method.
  - Use imperative mood: “Compute…”, “Select…”, “Return…”, “Update…”, “Remove…”, etc.
  - Avoid “This method …”.
  - Style:
    - This section must not have an empty line before it.
    - This section must not have a title.
- Scope.
  - Describe what the method guarantees to the caller and why it exists. Do not narrate internal steps that achieve it.
  - Do not mention private components or storage (trainers, managers, caches, configs, registries) unless they are part of the public API contract.
  - Do not mention any input arguments or parameters in the Scope section.
  - Omit internal algorithms, data structures, and micro-flow details.
  - Name the kind of answer the method gives, never the list of its answers. A sentence that walks through every measure, field, axis, case or branch the method handles, one by one, is an inventory of its members, not a description of behaviour; the `@param` tags and the called members' own documentation blocks carry the items. The test: adding one more method, field or case must not require editing the Scope. A sentence with four or more parallel how/whether/what clauses is the usual sign.
  - The `describe` / `it` / `test` callbacks of a test file are functions defined inside a call and carry no documentation block at all; the title string is their summary.
  - These rules override external style guides where they conflict.
  - Style:
    - This section must have an empty line before it.
    - This section must not have a title.

### Guarantees of a Method
<!-- when: a method promises ordering, alignment, determinism or a resulting state, or has a Contract: block -->

- Guarantees:
  - Allow this section only and only if the method provides caller-visible guarantees about its results, outputs, or the resulting state that are not obvious from the name and signature.
    - Never derive new **Guarantees** items from the method implementation body, control flow, or concrete field usage.
    - Only describe guarantees that are explicitly defined by the public protocol:
      - The function or method signatures and their tag types.
      - The owning class or interface documentation block and public API description.
      - Explicit comments marked with `Contract:` in the code.
    - Do not restate implementation details such as “returns `this.isPermanent`”, “iterates over all items”, or “runs in O(1)” unless they are explicitly required by the documented protocol or a `Contract:` comment.
    - If no explicit protocol-level guarantees are available, do not invent or expand the **Guarantees** section. Omit this section entirely or keep only the guarantees that already exist in the block.
    - When editing an existing **Guarantees** section, you may reformat or clarify sentences, but you must not strengthen, weaken, or extend the contract beyond what is already stated in the source block or `Contract:` comments.
  - Typical triggers include:
    - The method establishes or maintains stable relationships between collections, such as index alignment between entity lists and corresponding states, steps, or other per-entity data.
    - The method guarantees ordering, uniqueness, or determinism of returned values given the same inputs and seed.
    - The method ensures consistency between multiple objects or views after it completes (for example, lengths of related lists always match; item i in one list refers to the same domain object as item i in another list).
    - The method maintains invariants on numeric ranges, units, or validity of public fields or results.
    - The method moves the owning object to a new lifecycle state with clearly defined invariants (e.g. fully initialized, attached, closed).
  - What to include:
    - Stable, testable postconditions that must hold after a successful call, among them determinism under fixed inputs and seed and the ordering of return values or mutated structures.
    - Cross-collection or cross-object invariants that callers rely on to interpret data correctly (for example, index relationships, alignment, or synchronization).
    - Lifecycle and validity guarantees about the resulting state visible to callers.
    - Do not infer guarantees from the method body or internal control flow. The **Guarantees** section must be based only on the public protocol: the method signature, class or interface documentation, and explicit `Contract:` comments in the code.
  - What to exclude:
    - One-off preconditions that are better expressed in **Notes** or `@throws`.
    - Internal algorithms, loops, or data structures are used to achieve the guarantees.
    - Restatements of return types or trivial facts that follow from the signature.
    - Everything, on a `#private` method or a non-exported module-level function: a private helper carries no **Guarantees** section (see *Contract Comments* in `lazy-js.comment-guidelines.md`).
  - Style:
    - Must be a bulleted list, even for a single item.
    - Each line must start with an indent of exactly two spaces relative to the
      section title, followed by a hyphen, and a space.
    - Must be indented under the section; do not use bullets at column zero.
    - The section must have an empty line before it.

### Overriding Section of a Method
<!-- when: a method overrides a base member and changes its rules, or must or must not call super -->

- Overriding:
  - Allow this section only if the method overrides a base class or protocol and has special rules or conditions.
  - What to include:
    - Differences from the base contract: strengthened or weakened preconditions, postconditions, and guarantees.
    - Changes in side effects, ordering, performance characteristics, or external interactions relative to the base method.
    - Requirements to call or not call the `super` method, and what is guaranteed before or after that call.
    - Compatibility notes for substitutability, and versioning or migration guidance for implementers.
    - Extension points or hooks that subclasses must preserve.
  - What to exclude:
    - Restating the base behavior without changes.
    - Parameter lists or return details; keep those in `@param` and `@returns` or `@yields`.
    - Internal algorithms or micro-flow details.
  - Style:
    - Must be a bulleted list, even for a single item.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by a hyphen, and a space.
    - Must be indented under the section; do not use bullets at column zero.
    - The section must have an empty line before it.

### Notes of a Method
<!-- when: a method needs a precondition, mutates state, does I/O, logs, caches, waits or uses timers or globals -->

- Notes:
  - Allow this section only and only if there is something meaningful to add based on the method code and behavior.
  - Mandatory when:
    - Any requirement beyond the tag types must hold to avoid runtime errors or undefined behavior.
    - The object must be in a specific lifecycle state (e.g., initialized, open, attached, not disposed) for the call to be valid.
    - Inputs must satisfy content constraints such as non-emptiness, ordering, uniqueness, bounds, shapes, or units.
    - External resources must exist or be available, such as an open session, connected database, attached element, or valid handle.
    - Caller context must provide permissions, ownership, or an execution context (main thread vs worker, browser vs Node, sync vs async) guarantee.
    - Feature flags, configuration keys, or environment conditions must be enabled or set.
    - Concurrency constraints must hold, such as “no overlapping calls,” “must be awaited before the next call,” or “reentrant safe only if X.”
    - Caches or lazy fields are created, updated, or invalidated, and their new validity conditions must be stated.
    - External effects must have occurred, such as an event emitted, a file written, a transaction committed, or a job scheduled.
    - Resource or lifecycle state must advance deterministically, including handles being opened, closed, attached, or released.
    - Concurrency-related guarantees must hold after completion, such as no pending timers, no unsettled promises left behind, or idempotent final state.
    - The method mutates any public object state or externally visible state, including registries, shared models, or the DOM.
    - The method performs I/O, networking, database access, inter-process calls, or enqueues work on schedulers or event buses.
    - The method logs, emits metrics or traces, or interacts with observability backends visible to operators.
    - The method consumes randomness, advances RNG state, or otherwise introduces nondeterminism observable to callers.
    - The method touches global singletons, `globalThis`, environment variables, process-wide configuration, locale, or time sources.
    - The method updates, invalidates, or warms caches or lazy fields in ways visible to callers.
    - The method registers or removes listeners, starts or clears timers, or yields to the event loop in a caller-observable way.
    - The method can block, wait, throttle, or trigger backoff that affects caller timing.
  - What to include:
    - Preconditions about inputs, lifecycle, or context that must hold before the call.
    - Observable mutations and external interactions that occur during the call.
    - Caller-facing caveats, performance implications, compatibility, or idempotency.
    - List state mutations, I/O, logging, cache updates, RNG consumption, and interaction with global singletons.
    - State concurrency or reentrancy constraints if relevant.
  - What to exclude:
    - Stable postconditions and invariants that always hold after a successful call, including determinism, ordering, index alignment and cross-collection synchronization. These belong in the **Guarantees** section, not **Notes**.
    - Preconditions that throw; those belong under `@throws`.
    - Internal algorithms, data structures, and micro-flow details.
    - Do not restate returned values or iteration behavior; keep those in `@returns` or `@yields`.
    - Do not list parameters; keep those in `@param`.
  - Style:
    - Must be a bulleted list, even for a single item.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by a hyphen, and a space.
    - Must be indented under the section; do not use bullets at column zero.
    - The section must have an empty line before it.

### Modifier, Template and Parameter Tags of a Method
<!-- when: documenting parameters or an options object, or a method that is abstract, protected or an override -->

- Modifier tags:
  - `@abstract`: mandatory on a method the base class declares for subclasses to implement — a body that only throws.
  - `@protected`: mandatory on every `_name` member; `tsc` then reports an access from outside the class and its subclasses.
  - `@override`: mandatory on every member that overrides a base-class member; `tsc` verifies the base class has it.
  - `@deprecated`: only with the sentence that names the replacement.
- `@template`:
  - Mandatory when the function has type parameters of its own; same form as on a class.
- `@param` (the arguments):
  - Mandatory when the method has any parameters: one tag per parameter, in signature order, under the parameter's own name.
  - What to include:
    - Each parameter’s meaning, units, accepted ranges, shapes, what an absent value means, and behavioral impact.
    - Mention defaults only if behavior changes materially.
  - What to exclude:
    - The type in words and redundant restatements of parameter names.
  - Style:
    - One tag per parameter as `@param {T} name - Description.`
    - Keep sentences short and precise.
    - No bullets, dashes, or other prefixes in front of a tag.
    - The options object (see Parameter Design in `lazy-js.coding-guidelines.md`) is documented as one head line and one line per option, in signature order: the head line is `@param {object} [options]`, with no hyphen and no description, and each option is `@param {T} [options.name] - Description.` The name `options` is fixed.
    - A rest parameter is `@param {...T} name - Description.`
  - Exception: When a parameter accepts several types and the method behaves differently for each, the description ends with a colon and continues as a bullet list with one line per type, indented two spaces relative to the tag.

### Return, Yield and Throw Tags of a Method
<!-- when: a method returns, yields or throws, is async, or is an abstract declaration of one that does -->

- `@returns`:
  - Mandatory exactly when the method returns a value — a `return` with an expression in its own body.
  - Omit the tag when the method returns nothing: `@returns {void}` is never written, and an `async` method that resolves with nothing has no `@returns` either. `tsc` infers both.
  - Never on a `constructor`.
  - An `@abstract` declaration has no body to infer from, so it states `@returns` whenever its implementations return a value.
  - What to include:
    - The semantic meaning of the returned value, units, shape, ordering guarantees, and special cases such as `null`.
  - What to exclude:
    - The type in words. For an `async` method the description says what the promise resolves with, not that a promise is returned.
  - Style:
    - `@returns {T} Description.` — one concise sentence; a longer description continues on indented lines.
- `@yields`:
  - Mandatory when the method yields values.
  - Use instead of `@returns` for generators: the braces hold the type of one yielded item, and `tsc` infers the generator type from the body.
  - Include emission order, termination conditions, and whether items are unique or cached.
  - An `@abstract` generator declaration has no body to infer from: it documents the sequence in `@returns {Generator<T, void, void>}` with the description `@yields` would carry, and has no `@yields`.
  - Style:
    - `@yields {T} Description.`
- `@throws`:
  - Mandatory when the method can throw.
  - List errors that can propagate to callers and the precise conditions that trigger them. An `async` method lists the errors its promise rejects with.
  - Exclude internal guard errors that cannot reach the caller.
  - Whether an error can reach the caller is judged by the method's own code paths and contract, and by the guarantees the called members state in their contracts — never by another member's current implementation. An entry whose `throw` today's body of a called getter or method happens to make unreachable stays; see the check rule in `### Code Quality Rules` of `lazy-js.coding-guidelines.md`.
  - Style:
    - `@throws {ErrorClass} If <condition>.` — one tag per error class.
    - No bullets, dashes, or other prefixes in front of a tag.
- See the Method Documentation Patterns and Good Examples section below.
- See the Bad Method Documentation Examples section below.

## Property Documentation
<!-- when: documenting a get accessor -->
- Use these rules for all `get` accessors.
- Use the method block rules for getters unless they are overwritten below.
- Summary:
  - A noun phrase or a single sentence naming what the property represents, as for a field — not an imperative.
- `@type`:
  - Mandatory: `@type {T}` states the type of the property and takes the place `@returns` has on a method.
- `@param`:
  - Must be omitted.
- `@returns`:
  - Must be omitted.
- `@yields`:
  - Must be omitted.
- See the Property Documentation Patterns and Good Examples section below.

## Property Setter Documentation
<!-- when: documenting a set accessor -->
- Use these rules for all `set` accessors.
- Every writable property must provide a separate documentation block on its setter with a `@param` tag for the assigned value.
- Use the method block rules for setters unless they are overwritten below.
- `@returns`:
  - Must be omitted.
- `@type`:
  - Must be omitted; the getter carries it.
- See the Property Documentation Patterns and Good Examples section below.

## Field Documentation
<!-- when: declaring a class field or a module-level constant: a // comment or a block, and which tags -->
- Use these rules for every field declared in a class body — instance or `static`, public, `_protected` or `#private` — and for every module-level constant. They take the place of an attribute list in the class block.
- A field is documented in one of two forms:
  - A **field block** — a documentation block above the declaration — when the type must be stated because the initializer does not already state it exactly, when the description needs a Scope paragraph, and always for a `_protected` field, which needs its `@protected` tag.
  - A **field comment** — one capitalized `//` comment above the declaration, per the comment canon — in every other case: the initializer states the type (`#count = 0`, `static MINUTE_MS = 60_000`) and one sentence says what the field holds.
- Field block:
  - Summary: a noun phrase naming what the field holds. Mandatory.
  - Scope: optional — units, allowed ranges, the default and what it means, mutability (read-only or writable), and what `null` means when the type allows it.
  - No named sections.
  - Tags: `@protected`, `@override`, `@deprecated`, `@type`, in that order, and no others. `@override` stands on a field that overrides a field of the base class, as on a method; `@type` is written unless the initializer states the type exactly.
- What to exclude:
  - The type in words, and the name of the field restated as its description (“The count.” above `#count`).
  - How and where the class uses the field; a method's behaviour belongs in that method's block.
- Enum members and the members of a frozen constant object are documented the same way, by a field comment above each member (see Enum Documentation).

## Enum Documentation
<!-- when: declaring an enum, its members or its paired type -->
- An enum is a frozen object of constants paired with a type definition of the same name (see Enums in `lazy-js.coding-guidelines.md`). Both carry a documentation block.
- The block of the container follows the class rules: a noun-phrase Summary, an optional Scope that stays invariant to the addition or removal of members, optional **Notes**; no **Subclassing**, no tags.
- Every member carries a field comment on the line above it, saying what choosing that member means. The members are not listed in the container's block.
- The block of the paired type definition is a Summary of the form “One member of `RunMode`.” and the `@typedef` tag.

## Type Definition Documentation
<!-- when: writing a @typedef, a @callback or a structural interface -->
- Use these rules for `@typedef` and `@callback` blocks. A type definition has no declaration to be glued to: its block stands alone, separated by blank lines.
- Summary: a noun phrase explaining what the type stands for; a structural interface starts with “Protocol for …”. Mandatory.
- Scope and **Notes**: optional, under the class rules.
- An object shape lists its properties one per line: `@typedef {object} Name`, then `@property {T} name - Description.` for each, in the order callers read them. The description follows the Field Documentation rules.
- A callback: `@callback Name`, then `@param` and `@returns` under the method rules.
- A type definition with type parameters puts its `@template` tags before the `@typedef` or `@callback` tag.

## Module Documentation
<!-- when: opening an index.js or another module with a block that describes the file -->
- Use these rules for the module documentation block the coding canon requires in every `index.js` and permits in any other module.
- Summary: one sentence describing the purpose of the package or file. An optional extended description of 1–3 sentences follows after an empty line.
- No named sections and no tags.
- The block is followed by a blank line; it is glued to nothing.
- It never enumerates the contents by name — no submodule listings and no prose naming the contained classes one by one — and never duplicates the contract prose of the classes inside.
- The type-only import block (`@import` tags, see Import Guidelines in `lazy-js.coding-guidelines.md`) is not documentation: it has no Summary and none of these rules apply to it.

## Prohibited and Allowed Patterns
<!-- when: checking one tag line against short right and wrong forms -->
- Prohibited:
  - ` * Args:` / ` * Returns:` / ` * Yields:` / ` * Raises:` / ` * Attributes:` as prose sections.
  - `@param key - ...` (no type) and `@param {string} key ...` (no hyphen).
  - `@param {string} key - A string with the lookup key.` (the type restated).
  - `@returns {Item} - ...` (a hyphen where no name precedes it), `@return {Item} ...`, `@returns {void}`.
  - `@throws If the shape is invalid.` (no error class).
  - `/** Return the found item. */` above a function (a single-line documentation block).
- Allowed:
  - `@param {string} key - Lookup key of the item.`
  - `@returns {Item | null} The found item, or nothing when no item carries the key.`
  - `@yields {Chunk} Each chunk in read order.`
  - `@throws {RangeError} If the shape is invalid.`
  - `/** @type {string[]} */` above `const parts = [];` (a bare type annotation of a local).

## Pre-Return Self-Check
<!-- when: a documentation block is written and about to be called done -->
Before a documentation block counts as done, walk all 9 checks on every block written or edited. Most of them are invisible to a linter. Each check re-reads the block against a rule stated above.

1. **WHAT, not HOW.** Re-read each Summary and Scope sentence and delete whatever answers “how does it work?”; keep what answers “what does the caller get?” (*Documentation Blocks*, Focus).
2. **No call sequences in Summary** — the chained-imperative-steps blocker of the *LLM Output Contract*.
3. **No private internals in prose** — the private-components blocker of the *LLM Output Contract*.
4. **No algorithm narration in Scope** — the Scope-algorithms blocker and its narration phrases in the *LLM Output Contract*.
5. **No speculative future plans** — the future-plans blocker of the *LLM Output Contract*.
6. **No tautological constructor or platform-method Summary** — the name-restating-Summary blocker of the *LLM Output Contract*.
7. **`@returns` iff a returned value** — *Method Documentation* `@returns` and `@yields`; getters carry `@type` and omit both (*Property Documentation*).
8. **No field list in a class block** — *Class Documentation* Fields; every field is documented at its declaration (*Field Documentation*).
9. **No inventory in Scope** — the inventory test of *Class Documentation* and *Method Documentation* Scope.

## Checker Mapping
<!-- when: a jscf finding on a documentation block, by check or id, needs its rule -->
The `jscf` phase of `chk-js` proves the presence and the shape of a block; whether its sentences say anything true is the review phase's call. The check is the name a finding line carries in square brackets. Every row rides `check_docstrings`; `check_docstring_content` switches off four of them alone — D2, D5, D7 and D9. No waiver lifts a finding of this table, apart from the grounding-phrase, language and banned-type findings of its last row.

The rows apply to a module block and to a type-definition block as to any other; a type-only import block and a bare `/** @type {T} */` annotation are measured for line length only.

### Presence and text of a block
<!-- when: asking what jscf proves about where a documentation block stands, its summary, its sentences or its banned content -->

| Rule | What `jscf` proves | Check | Findings |
|---|---|---|---|
| Presence | A block on every module-level class, function (one bound to a module-level `const` included) and enum, and on every method, constructor and accessor of a module-level class; a field comment or a field block on every field of such a class and on every module-level constant; a comment on the line above every enum member; a module block at the top of every index file. | `doc-presence` | `DOC_BLOCK_MISSING`, `FIELD_NO_COMMENT`, `CONSTANT_NO_COMMENT`, `ENUM_MEMBER_NO_COMMENT`, `DOC_MODULE_BLOCK_MISSING` |
| Placement | A block is glued to its declaration, across nothing but the declaration's waiver line and its `eslint-disable-next-line` and `@ts-expect-error` directives; none stands on a function defined inside another function; a module block and a type-definition block are set apart by empty lines. | `doc-placement` | `DOC_BLOCK_DETACHED`, `DOC_BLOCK_INNER_FUNCTION`, `DOC_MODULE_NOT_SET_APART`, `DOC_TYPEDEF_NOT_SET_APART` |
| D1 | `/**` and `*/` stand on lines of their own; the bare `@type` annotation is the one single-line form; every line between them starts with ` * `. | `doc-delimiters` | `D1_SINGLE_LINE`, `D1_OPENING_TEXT`, `D1_CLOSING_TEXT`, `DOC_LINE_LEADER` |
| Line length | No line of a block is longer than the limit, type-only import blocks and bare annotations included (also under `check_line_length`). | `line-length` | `DOC_LINE_TOO_LONG` |
| Summary | A block has a Summary of one line followed by an empty line; it starts with a capital, ends with a period and does not open with “This class”, “This method” or “This function”. | `doc-summary` | `DOC_NO_SUMMARY`, `DOC_SUMMARY_NOT_SET_APART`, `DOC_SUMMARY_CASE`, `DOC_SUMMARY_NO_PERIOD`, `DOC_SUMMARY_SELF_REFERENCE` |
| Sentences | Every Scope paragraph, bullet item and tag description ends with a period (a colon in front of a list is accepted). | `doc-sentence-period` | `DOC_SCOPE_NO_PERIOD`, `DOC_BULLET_NO_PERIOD`, `DOC_TAG_NO_PERIOD` |
| D2 | No field list in a class block: no `Attributes:` section and no `@property` / `@member` / `@field` tag outside a type definition. | `doc-field-list` | `D2_FIELD_LIST` |
| D4 | `@returns` is present exactly when the body returns a value, `@yields` exactly when it yields — a function bound to a constant included; neither on an accessor or a constructor. | `doc-returns` | `D4_MISSING_RETURNS`, `D4_EXTRA_RETURNS`, `D4_MISSING_YIELDS`, `D4_EXTRA_YIELDS` |
| D5 | No phrase the project lists under `banned_docstring_phrases`. | `doc-banned-phrase` | `D5_BANNED_PHRASE` |
| D7 | No marker (`TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `guard:`, `limit:`, `waiver:`, `Decision:`, `Contract:`, `Domain(…):`) inside a block. | `doc-marker` | `D7_MARKER` |
| D9 | No `#private` or `_protected` name in the Summary, Scope, Responsibilities or Guarantees of a public class or member. | `doc-hidden-name` | `D9_HIDDEN_NAME` |

### Sections and tags of a block
<!-- when: asking what jscf proves about the sections, tags, formatting or language of a documentation block -->

| Rule | What `jscf` proves | Check | Findings |
|---|---|---|---|
| Order | Sections in their fixed order, tags in theirs, all prose above all tags. | `doc-section-order` | `DOC_SECTION_ORDER` |
| Per-kind content | Each kind of block — class, function, method, constructor, getter, setter, field and constant, enum, module, type definition — takes only its own sections and tags; a `Title:` line that names no section of the canon or of `extra_docstring_sections` is reported; a prose title that stands for a tag (`Args:`, `Returns:`) is reported. | `doc-kind-content` | `DOC_SECTION_NOT_ALLOWED`, `DOC_TAG_NOT_ALLOWED`, `DOC_CUSTOM_SECTION`, `DOC_TITLE_FOR_TAG`, `FIELD_TAG` |
| Formatting | Bulleted sections are bulleted and a definition section is not; section text is indented exactly two spaces under its title. | `doc-section-format` | `DOC_SECTION_NOT_BULLETED`, `DOC_LABEL_BULLETED`, `DOC_SECTION_INDENT` |
| Blank lines | An empty line before every section and one between the prose and the tags; none after `/**`, before `*/` or between tags. | `doc-blank-lines` | `DOC_EMPTY_AFTER_OPENING`, `DOC_EMPTY_BEFORE_CLOSING`, `DOC_SECTION_NOT_SET_APART`, `DOC_TAGS_NOT_SET_APART`, `DOC_EMPTY_BETWEEN_TAGS` |
| Tag set | No tag outside the closed set. | `doc-tag-set` | `DOC_UNKNOWN_TAG` |
| Tag forms | A tag has its braced type, its name and its hyphen where the schema gives them, and no bullet in front; the options head line carries no description; `@deprecated` has its sentence; `@extends`, `@implements`, `@type`, `@typedef` and `@callback` take no description; `@throws` reads `{ErrorClass} If …`; a continuation line is indented two spaces under its tag. | `doc-tag-form` | `DOC_TAG_NO_TYPE`, `DOC_TAG_FORM`, `DOC_TAG_STRAY_HYPHEN`, `DOC_TAG_PREFIXED`, `DOC_OPTIONS_HEAD`, `DOC_DEPRECATED_NO_SENTENCE`, `DOC_TAG_NO_DESCRIPTION`, `DOC_THROWS_NO_IF`, `DOC_TAG_CONTINUATION_INDENT` |
| `@param` | One tag per parameter, under its name, in signature order; a destructured parameter is `options` and one `[options.key]` per option, in order; a parameter with a default is written `[name]`. | `doc-param` | `DOC_PARAM_MISSING`, `DOC_PARAM_UNKNOWN`, `DOC_PARAM_DUPLICATE`, `DOC_PARAM_ORDER`, `DOC_PARAM_NOT_OPTIONAL` |
| Accessors | A getter has `@type` and no `@param` / `@returns` / `@yields`; a setter has one `@param` and no `@returns`; a constructor has no `@returns`. | `doc-accessor` | `GETTER_NO_TYPE`, `GETTER_BANNED_TAG`, `SETTER_ONE_PARAM`, `SETTER_BANNED_TAG`, `CONSTRUCTOR_BANNED_TAG` |
| Modifier tags | `@protected` stands on every `_name` member and on no other; `@abstract` stands on a method whose whole body is one `throw` in an abstract class, on no `#private` member and on no method with another body; a class with an abstract member carries `@abstract`. A member whose block carries `@override` is not judged for `@protected` and `@abstract`. | `doc-modifier-tag` | `DOC_PROTECTED_MISSING`, `DOC_PROTECTED_NO_PREFIX`, `DOC_ABSTRACT_MISSING`, `DOC_ABSTRACT_BODY`, `DOC_ABSTRACT_PRIVATE`, `DOC_ABSTRACT_CLASS` |
| Type definitions | A block defines one type, named in PascalCase; `@property` stands only under `@typedef {object}`, `@param` and `@returns` only under `@callback`; the type definition paired with an enum has the Summary “One member of `X`.”. | `doc-typedef` | `DOC_TYPEDEF_COUNT`, `DOC_TYPEDEF_NAME`, `DOC_TYPEDEF_NO_NAME`, `DOC_PROPERTY_NOT_OBJECT`, `DOC_PARAM_NOT_CALLBACK`, `DOC_ENUM_TYPEDEF_SUMMARY` |
| Narration | None of the implementation-detail openers (“It validates”, “Internally,”, “Under the hood”, …) in the Summary or Scope. | `doc-narration` | `DOC_NARRATION` |
| Restated type | A description does not open with the type its braces hold (“A string …”, “Array of …”). | `doc-type-restated` | `DOC_TYPE_RESTATED` |
| Markup and language | Single backticks only; no LaTeX; no grounding phrase; the scripts of `allowed_languages`; none of the banned types. These are mapped in `lazy-js.comment-guidelines.md` and `lazy-js.coding-guidelines.md`. | `comment-markup`, `grounding-phrase`, `language`, `type-ban` | `DOUBLE_BACKTICK`, `LATEX_MARKUP`, `GROUNDING_PHRASE`, `LANGUAGE_DOC`, `TYPE_ANY`, `TYPE_STAR`, `TYPE_QUESTION`, `TYPE_FUNCTION`, `TYPE_OBJECT` |

### Documentation Rules Left to `tsc` and the Review
<!-- when: reviewing blocks for what jscf does not prove, or a tsc error on a type, @override or @protected -->

What the `tsc` phase proves:

- **Truth of every type**, and a parameter left without one.
- **Presence of `@override`**: the shipped base configuration sets `noImplicitOverride`, so an overriding member without the tag is a `tsc` error, and so is the tag on a member the base class does not declare.
- **What a written `@protected` or `@implements` promises**: an access from outside the class hierarchy, a class that does not satisfy its protocol.

What only the review phase judges (`chk-js review`, the checklist of `lazy-js.code-reviewer`):

- **Presence where syntax does not decide** — a `@throws` tag for an error that reaches the caller; `@implements` on a class written to satisfy a protocol; `@abstract` on a class that has no abstract member and is still never instantiated; `@protected` and `@abstract` on a member that carries `@override`; the blocks and comments of declarations nested in a function; the member comments of a frozen constant object that is no enum.
- **The mood and the substance of a Summary** — imperative for a method, a noun phrase for a class or a field; a Summary that chains steps instead of stating one outcome, or that only restates the name. A chain of steps cannot be told from a list of nouns by syntax.
- **Identifiers in prose** — a code identifier without its backticks; a product name with an inner capital looks the same to a checker.
- **A restated type in other words** — “optional” or “or `null`” as a bare echo of the braces.
- **Everything else about meaning** — an inventory, algorithm narration without one of the listed openers, a private component named by its role, speculative plans, a hollow guarantee, a guarantee derived from the body, a section whose trigger holds and that is missing.
- **The preservation rules** — what an edit of an existing block removed, weakened or strengthened, and a type changed inside a tag's braces while editing prose.

### Elided Bodies in the Galleries
<!-- when: a copied gallery example reports a missing or extra @returns or @yields -->

The galleries below elide method bodies as `// ...`. D4 reads the body, so a copied example reports its `@returns` or `@yields` until the body is written.


# Documentation Patterns and Good Examples

## Class Documentation Patterns and Good Examples
<!-- when: looking for a template or sample of a well-formed class block with its fields -->
```js
// ----------------------------------------------------------------------------------------
/**
 * <Noun-phrase summary.>
 *
 * <What the class represents and how callers use it. Omit internals.>
 *
 * Responsibilities:
 *   - <Verb-led, caller-visible behaviors.>
 *   - <Additional duties, effects, orchestration points.>
 *
 * Guarantees:
 *   - <Always-true conditions, ordering or identity constraints, determinism, or concurrency safety.>
 *   - <Cache or lifecycle invariants that must hold across calls.>
 *
 * Subclassing:
 *   - <Required initializations in derived classes.>
 *   - <Fields that must be set or overridden to change behavior.>
 *   - <Initialization order dependencies in complex hierarchies.>
 *
 * Notes:
 *   - <Caller-visible caveats, performance, compatibility, serialization, or environment assumptions.>
 *   - <Lifecycle considerations.>
 *
 * @abstract
 * @deprecated <What to use instead.>
 * @template {Bound} BoundType - <What the parameter stands for.>
 * @extends {<Base<Args>>}
 * @implements {<Protocol>}
 */
export class BaseClassBlockTemplate
{
  /**
   * <Noun phrase: what the field holds.>
   *
   * <Units or range if relevant, default, mutability, and what `null` means.>
   *
   * @type {<T>}
   */
  publicField;

  // What the field holds, in one sentence; its initializer states the type.
  #count = 0;
}



// ----------------------------------------------------------------------------------------
/**
 * Planner that converts goals and context into concrete actions.
 *
 * Accepts high-level goals and the current resource snapshot from callers, and produces scheduled actions
 * suitable for execution by the worker layer.
 *
 * Responsibilities:
 *   - Prioritize goals and expand them into executable actions visible to callers.
 *   - Maintain a stable action queue interface and emit updates when priorities change.
 *
 * Guarantees:
 *   - Produces a deterministic action sequence for identical inputs and seed.
 *   - Preserves action identity and ordering once published to callers until explicitly invalidated.
 *   - Exposes a stable iteration order over pending actions.
 *
 * Subclassing:
 *   - Override the goal-expansion hook to introduce domain-specific actions.
 *   - Initialize or override scoring weights to adjust decision preferences.
 *   - If adding caches, define explicit invalidation triggers and call the base invalidation routine first.
 *
 * Notes:
 *   - Uses lazy recomputation; first access may be O(n) while subsequent reads are amortized O(1).
 *   - Instances are intended for use from one execution context at a time.
 *   - Serialized form is versioned; consumers must respect the embedded schema version.
 *
 * @template {FeatureVector} FeatureVectorType - The concrete feature vector type used to encode an action.
 */
export class ActionPlanner
{
  /**
   * Action points left for the current turn.
   *
   * Never negative; refilled at the start of every turn.
   */
  #points = 0;

  /**
   * Feature vectors of the pending actions, index-aligned with them.
   *
   * @protected
   * @type {FeatureVectorType[]}
   */
  _features = [];

  // Number of turns planned so far.
  #turnCount = 0;
}



// ----------------------------------------------------------------------------------------
/**
 * Weights a load balancer gives to the signals it uses to pick a backend.
 *
 * These weights shape how traffic spreads across backends as load changes. Each weight
 * can shift routing decisions in subtle or dramatic ways depending on its current value.
 *
 * Guarantees:
 *   - All weights lie within the range [0, 1], where:
 *     - 0 means the signal is ignored entirely and has no effect on backend selection.
 *     - 1 means the signal dominates backend selection, often overriding every other signal.
 */
export class BalancerWeightsInit extends BaseInit
{
  /**
   * Weight of the backend's recent response time.
   *
   * A high latency weight steers traffic away from slow backends.
   *
   * @type {number}
   */
  latency;

  /**
   * Weight of the backend's remaining capacity.
   *
   * A high capacity weight steers traffic toward lightly loaded backends.
   *
   * @type {number}
   */
  capacity;

  // ...
}



// ----------------------------------------------------------------------------------------
/**
 * Abstract base for sinks that receive processed batches.
 *
 * Subclassing:
 *   - Implement the write step and, when the sink buffers, the batch-end hook.
 *
 * @abstract
 */
export class BaseSink
{
  // ...
}
```

## Method Documentation Patterns and Good Examples
<!-- when: looking for a template or sample of a well-formed method, constructor or generator block -->
```js
  /**
   * <Write an imperative one-line summary.>
   *
   * <Describe caller-visible purpose and rationale. Omit algorithms and internals.>
   *
   * Guarantees:
   *   - <Stable postconditions: determinism under fixed inputs and seed, ordering, cross-collection alignment.>
   *
   * Overriding:
   *   - <Include only if special override rules apply. State whether to call super and how contracts change.>
   *   - <List strengthened or weakened preconditions, postconditions, guarantees, and side-effect differences.>
   *   - <Note substitutability, and extension points to preserve.>
   *
   * Notes:
   *   - <State caller preconditions beyond types, required lifecycle or context, and environment needs.>
   *   - <List observable mutations, external I/O, events, and caching changes.>
   *   - <Document concurrency constraints, reentrancy, waiting, and performance caveats.>
   *
   * @abstract
   * @protected
   * @override
   * @deprecated <What to use instead.>
   * @template <T> - <What the parameter stands for.>
   * @param {<T>} param1 - <Meaning, units, accepted ranges or shapes, what `null` means, and behavioral impact.>
   * @param {<A | B>} param2 - <If behavior differs by type, end the sentence with a colon and list the types:>
   *   - `<A>`: <Behavior for A.>
   *   - `<B>`: <Behavior for B.>
   * @param {object} [options]
   * @param {<T>} [options.name] - <One line per option; mention the default only if behavior materially changes.>
   * @returns {<T>} <Semantic meaning of the value, units, shape or ordering guarantees, and special cases.>
   * @yields {<T>} <Item meaning, emission order, termination conditions, and uniqueness or caching.>
   * @throws {<ErrorClass>} <If: the exact condition, and whether changes may be partially applied.>
   */
  methodBlockTemplate(param1, param2, { name = null } = {}) {
    // ...
  }


  /**
   * Generate the next actions based on goals and available points.
   *
   * Select actions that advance active goals while respecting action points from the caller's perspective.
   *
   * Guarantees:
   *   - Order is stable across runs with identical context and seed.
   *
   * @yields {BaseAction} Actions in execution order until points are exhausted.
   * @throws {RangeError} If no valid targets are available.
   */
  *listNextActions() {
    // ...
  }


  /**
   * Create the value from whichever input format the caller holds.
   *
   * @param {string | number | number[] | RangeValue | null} init - Input to start from:
   *   - `string`: Parsed and imported field by field.
   *   - `number`: Imported as a single numeric value.
   *   - `number[]`: Two values for a range, or three values for a range with a weight.
   *   - `RangeValue`: Copied from the other instance.
   *   - `null`: Default initialization.
   */
  constructor(init) {
    // ...
  }


  /**
   * Describe the planner as the plain object a save file stores.
   *
   * @returns {{ points: number, pending: number[] }} The remaining points and the cost of each pending action.
   */
  toJSON() {
    // ...
  }


  /**
   * Select the matching items.
   *
   * Guarantees:
   *   - Keeps the input order.
   *
   * @param {Item[]} items - Items to choose from.
   * @param {object} [options]
   * @param {ItemPredicate | null} [options.predicate] - Extra test an item must pass; `null` accepts every
   *   active item.
   * @param {Logger | null} [options.logger] - Receiver of one line per rejected item.
   * @returns {Item[]} The items the predicate accepts.
   */
  select(items, { predicate = null, logger = null } = {}) {
    // ...
  }


  /**
   * Write the pending actions to the save file.
   *
   * Notes:
   *   - Replaces the file on disk.
   *
   * @param {string} filePath - Path of the save file; a relative path is resolved against the working directory.
   * @throws {Error} If the file cannot be written.
   */
  async saveAsync(filePath) {
    // ...
  }


  /**
   * Write one record to the sink.
   *
   * @abstract
   * @param {string} record - Record to write.
   * @returns {number} Bytes the sink accepted.
   */
  write(record) {
    throw new Error(`expected an implementation of write, got a base call for ${record}`);
  }


  /**
   * Hook run once after every batch is processed.
   *
   * Guarantees:
   *   - Called exactly once per batch, after all records are written.
   *
   * @protected
   * @override
   */
  _onBatchEnd() {
    // ...
  }
```

## Property Documentation Patterns and Good Examples
<!-- when: looking for a template or sample of a well-formed getter or setter block -->
```js
  /**
   * <Noun-phrase or single-sentence summary of what this property represents.>
   *
   * <Scope: Describe why callers use this property and what it represents at a high level.>
   *
   * Guarantees:
   *   - <Post-access guarantees: stability and determinism under fixed seeds.>
   *
   * Overriding:
   *   - <State how this overrides the base contract: stricter/looser guarantees, ordering, or side effects.>
   *   - <State whether calling super is required anywhere in the access path (rare for getters).>
   *
   * Notes:
   *   - <Lifecycle or context preconditions required for access (e.g., "Requires an open connection.").>
   *   - <Observable interactions such as cache warm/invalidations triggered by the first access.>
   *   - <Concurrency restrictions (e.g., "Not safe to read while an update is awaited.").>
   *   - <Performance caveats (e.g., "O(V) on cold access; O(1) after cache is warm.").>
   *
   * @type {<T>}
   * @throws {<ErrorClass>} <If: the condition under which reading this property throws.>
   */
  get propertyBlockTemplate() {
    // ...
  }


  /**
   * Bounding rectangle of the shape.
   *
   * Notes:
   *   - Computed lazily and cached until geometry mutates.
   *   - O(V) on first access where V is vertex count; O(1) thereafter.
   *
   * @type {Rect}
   */
  get bounds() {
    // ...
  }


  /**
   * Parent node, or `null` if detached.
   *
   * Notes:
   *   - Updated by the setter; do not mutate from outside.
   *   - Access is O(1).
   *
   * @type {SceneNode | null}
   */
  get parent() {
    // ...
  }


  /**
   * Set the parent node.
   *
   * Reparents this node under the given parent and updates bidirectional links.
   *
   * Notes:
   *   - Updates both sides of the relationship and invalidates ancestry caches.
   *   - Emits a `reparented` event if the parent actually changes.
   *
   * @param {SceneNode | null} value - New parent node, or `null` to detach.
   * @throws {RangeError} If assigning would create a cycle in the scene graph.
   * @throws {Error} If the node is sealed and cannot be reparented.
   */
  set parent(value) {
    // ...
  }
```

## Field, Enum and Type Definition Patterns and Good Examples
<!-- when: looking for a sample of a module block, enum, typedef, callback or constant -->
```js
/**
 * Compute targets for the nightly batch jobs.
 *
 * Reads the job calendar and tells the scheduler which jobs are due.
 */

import { RunContext } from "./run-context.js";

/**
 * @import { Item } from "./item.js"
 */


/**
 * How strictly a run treats a recoverable problem.
 *
 * Callers pass one member to choose the reaction; the run compares against the members and never against
 * their values.
 */
export const RunMode = Object.freeze({
  // A recoverable problem stops the run.
  STRICT: "strict",
  // A recoverable problem is recorded and the run goes on.
  LENIENT: "lenient",
});

/**
 * One member of `RunMode`.
 *
 * @typedef {typeof RunMode[keyof typeof RunMode]} RunMode
 */

/**
 * Protocol for objects that find a route between two cells.
 *
 * @typedef {object} PathfinderProtocol
 * @property {(src: number, dst: number) => number[]} findRoute - Finds the cells of a route, source first.
 * @property {number} maxCost - Highest route cost the finder accepts, in movement points.
 */

/**
 * Decides whether an item belongs to a selection.
 *
 * @callback ItemPredicate
 * @param {Item} item - Item under test.
 * @returns {boolean} `true` when the item is selected.
 */

// Longest wait between two attempts, in milliseconds.
const MAX_DELAY_MS = 30_000;

/**
 * Tests every selection applies before a caller's own predicate, in the order they run.
 *
 * @type {readonly ItemPredicate[]}
 */
export const BASE_PREDICATES = Object.freeze([]);
```


# Bad Examples

## Bad Class Documentation Examples
<!-- when: looking for samples of what is wrong in a class block -->
```js
/**
 * This the the bad example of the class block.
 *
 * Responsibilities:
 *   Text must be bulleted under the section;
 * - Text must be indented under the section;
 *
 * Guarantees:
 *   Text must be bulleted under the section;
 * - Text must be indented under the section;
 *
 * Subclassing:
 *   Text must be bulleted under the section;
 * - Text must be indented under the section;
 *
 * Notes:
 *   Text must be bulleted under the section;
 * - Text must be indented under the section;
 * @template T The tags must be separated from the prose by an empty line, and the name needs its hyphen;
 *
 * Type Parameters:
 *   T: A type parameter is a tag, never a prose section, and no prose follows a tag.
 */
export class Template
{
  // ...
}
```

A field list in the class block (Self-Check 8). The fields are documented at their declarations, and a private one is never named in the block:
```js
/**
 * Progress bar of a long operation.
 *
 * Attributes:
 *   total: Number of steps.
 *   #count: Current progress count.
 *
 * @property {number} total - Number of steps.
 */
```

## Bad Method Documentation Examples
<!-- when: looking for samples of what is wrong in a method block -->
```js
  /**
   * This the the bad example of the method block.
   *
   * Notes:
   *   Text must be bulleted under the section;
   * - Text must be indented under the section;
   *
   * Args:
   *   value: A parameter is a tag, never a prose section;
   *
   * @throws {RangeError} If: the tags are out of order — `@throws` comes last;
   *
   * @param value - A tag needs its braced type, and no empty line separates two tags;
   * - @param {SceneNode} value - A tag must not have any bullets, dashes, or other prefixes;
   * @param {SceneNode} value A tag needs the hyphen after the name;
   * @param {SceneNode} value - A scene node object. The type must not be restated in words;
   * @returns {void}
   */
  setParent(value) {
    // ...
  }
```

Tautological platform-method Summary, chained steps, a private internal, no `@returns`, single-line form (Self-Check 6, 2, 3, 7); the good form of `toJSON` is in the method good examples:
```js
  /** Convert to JSON, read the #pending queue, and map every action to its cost. */
  toJSON() {
    // ...
  }
```

Algorithm narration in Scope (Self-Check 1, 4); the good form of `select` is in the method good examples:
```js
  /**
   * Select the matching items.
   *
   * Walks the array, applies the predicate to each element, and accumulates
   * matches into a result list which is returned at the end.
   *
   * @param {Item[]} items - Items to choose from.
   * @returns {Item[]} The items the predicate accepts.
   */
  select(items) {
    // ...
  }
```

A `@returns {void}`, an options head line with a filler description, and an option without its `options.` path:
```js
  /**
   * Launch the tale.
   *
   * @param {object} [options] - Optional settings.
   * @param {Database | null} [db] - Database to record the launch in.
   * @returns {void}
   */
  launch({ db = null } = {}) {
    // ...
  }
```

## Bad Property Documentation Examples
<!-- when: looking for a sample of what is wrong in a getter block -->
```js
  /**
   * Return the parent node.
   *
   * @returns {SceneNode | null} A getter carries `@type`; this tag must not appear in getter blocks.
   */
  get parent() {
    // ...
  }
```
