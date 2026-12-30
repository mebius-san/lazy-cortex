---
description: Docstring rules (class, method, property) with their pattern galleries, for Python projects that adopt these conventions.
size-waiver: "loaded whole by every consumer before writing docstrings — `lazy-python.docstring-writer` reads the full canon on every run, and it has no chapter a writer can skip"
---
# Documentation Standards
<!-- when: looking up which check enforces a docstring rule, or where the comment rules live -->

Docstring rules (class, method, property) with their pattern galleries, for
Python projects that adopt these conventions. Comments — purpose comments and
guard clauses, marker comments, contract comments, and Domain comments — live
in the sibling `lazy-python.comment-guidelines.md`.

Where a rule names a check (check `doc-returns`), the `pcf` phase of `chk-py` enforces it; a rule with no
check is judged in review. `lazy-python.checking-guidelines.md` lists every check.

## LLM Output Contract — Docstring Overrides
<!-- when: about to write or finish any docstring: what must never appear in it or be dropped from it -->
- Zero-tolerance blockers (must never appear):
  - Removing a correct public field from the Attributes section when it exists in the source or the code (assigned to `self.<name>` in `__init__` or declared as a public class variable).
  - Adding Notes that restate the summary, list private internals (e.g., `_idx_dtype`, `_crd_dtype`), mention storage or backing fields, or contain obvious tautologies (“Stores X.”, “Keeps Y.”).
  - Migrating content from Attributes, Args, Returns, Yields, Raises to Notes.
  - Starting section text in the same column as the section name.
  - Adding any custom section that is not described in these guidelines.
  - Skipping mandatory sections when criteria are met.
  - Keeping any empty line before the Summary section of at the end of the docstring.
  - Adding private attributes (starting with underscore) to the **Attributes** section of any docstring, regardless of perceived importance or documentation value, unless the project's declared escape hatch covers them (see *Class Documentation*).
  - Adding any property to the **Attributes** section of any docstring, regardless of perceived importance or documentation value.
  - Adding docstring to methods that are defined inside other methods or functions.
  - Adding `TODO:`, `TMP:` or any other information about work in progress if the class or method is not finished yet.
  - Adding `DBG:`, `ref:`, `Domain(…):` or any other special comments or tags in the docstring or comments.
  - Adding sections **Args**, **Returns**, or **Yields** to any property method created with `@property` decorator (check `doc-accessor`).
  - Adding implementation steps in Summary or Scope, e.g., “It validates…,” “It sets up…,” “It assigns…,” or “with the given X and Y…”, or a Summary that chains imperative steps (“Enter …, install …, and render …”) instead of stating one caller-visible outcome.
  - Mentioning private internal components or backing storage in Scope or Notes unless explicitly part of the public API — whether by a name with a leading underscore or by the component's role (filter, cache, handler, registry, buffer, dispatcher).
  - Rewriting Scope to include algorithms, loops, or call sequences instead of caller-visible guarantees. Narration phrases such as “interpolates X through Y”, “iterates over”, “by combining”, “under the hood”, “internally”, “sourced from”, “extended with” mark it.
  - Adding speculative future plans (“Future additions can be added”, “Could be extended with”); they are not a caller contract.
  - A dunder Summary that only restates the dunder (“Initialize the instance”, “Enter the context manager”, “Exit the context manager”) with no caller-visible purpose.
  - Grounding a rule in an example from another module (`as X does in path/to/module.py`) in `Subclassing`, `Notes`, or `Guarantees`; a docstring states the rule and stops.
  - Exceeding the line-length limit (what `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> config-get pcf --key max_line_length` prints; `<python-cli>` is the plugin's `bin/lazycortex-python` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_python_locator.py root lazycortex-python` prints).

### Editing or Leaving Out Docstring Text
<!-- when: changing or removing existing docstring text, or unsure a section or nested function needs any -->

- Preservation rules:
  - When editing an existing docstring, keep all valid parts intact unless they are: Probably wrong or Do not describe the current code or describe it incorrectly or Violate these guidelines.
  - Do not remove existing **Guarantees** sections from method docstrings unless they are factually wrong or contradict the current code behavior.
  - Do not remove or weaken sentences that describe caller-visible invariants or postconditions (for example, index alignment between frame states, turns, and chapter entities), unless they are clearly incorrect.
  - When in doubt whether an existing sentence describes an internal algorithm or a caller-visible guarantee, treat it as a guarantee and keep it, preferably under **Guarantees**, but do not create any new guarantees based on the implementation.
  - If a docstring currently places a caller-visible invariant or postcondition in **Notes** (for example, that lists are kept in sync and share the same indices), you may move that bullet into a **Guarantees** section instead of deleting it. The content must remain semantically equivalent or stricter.
  - An existing inventory sentence is not a caller-visible invariant. Compress it to the kind of answer it enumerates; never extend it with the new item.
- No-filler rules:
  - If there is nothing meaningful to add to a particular section, omit that section.
  - If you can't determine something from the code do not generate it based on your imagination, omit it.
  - If a method is defined inside another method or function, do not add a docstring to it.
- No-change rules:
  - If a section violates the rules, normalize and fix it, but do not delete or move it. 
  - Always keep a section if it exists, unless it is empty or redundant.

### Documenting Code That Carries Markers
<!-- when: the code being documented carries TODO, TMP, DBG, ref, opt, limit, Decision or Domain comments -->

- `TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `guard:`, `limit:`, `Decision:`, `Domain(…):` and other special comments interpretation rules:
  - Treat any code or comments marked with `TMP:` as non-existent for the purposes of documentation, behavior description, and refactoring suggestions. Do not mention `TMP:` blocks or derive documented behavior from them.
  - Treat any code region marked with `TODO:` as if it were already fully and correctly implemented. Do not mention missing implementation, stubs, placeholders, or the need to finish `TODO:` blocks in docstrings, Notes, or any other generated text, even if the underlying code is incomplete.
  - Treat `opt:` comments as optimization annotations naming the assumption a performance-driven choice rests on. Never carry that assumption into the docstring — document what the code does, not what its cache relies on. Do not alter or remove them.
  - Treat `limit:`-marked code as complete and correct as written. Never describe it as incomplete, temporary, provisional, or in need of the named upgrade, and never carry the ceiling into the docstring — document exactly what the code does today. Do not alter or remove the comments.
  - Treat `Decision:`-marked code as settled as written. Do not silently revisit the recorded choice, and never carry the rationale into the docstring — document what the code does, not why the fork was taken. Do not alter or remove the comments.
  - `ref:` comments are source references that point to related code, classes, constants, or `Domain(…)` groups elsewhere in the codebase. They are stripped automatically when docstring sections are read during generation, so they serve only as human-readable traceability links. Do not alter or remove them.
  - Ignore any comments or tags like `DBG:`, `Domain(…):` in the docstring or comments for the docstring generation or modification process.

### Restructuring and Styling Sections
<!-- when: adding, reordering or indenting docstring sections, or writing a formula in one or in a comment -->

- Change Rules:
  - If you can convert one big Scope section into the correct sections, do it.
  - If you can add meaningful missing sections, do it.
  - You must fix the section order if it is wrong.
  - You must fix or change the section if it violates the guidelines or if its usage is wrong.
  - You must add missed Attributes, Args, Returns, Yields, or Raises.
- Style rules:
  - Use complete sentences and end them with periods.
  - Keep paragraphs short and task-oriented.
  - Avoid redundant sections when there is nothing meaningful to add.
  - Start section text with two spaces of indentation relative to the section title.
  - Keep every text line within the line-length limit (what `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> config-get pcf --key max_line_length` prints) (check `line-length`).
  - No LaTeX or math markup anywhere in Python source — docstrings and ALL comments alike: `Domain(...)` blocks, `Contract:` blocks, `Decision:` markers, and plain `#` comments. Forbidden in any docstring section and in any comment: `$...$` / `$$...$$` inline and block math, `\(...\)` / `\[...\]` delimiters, and backslash commands (`\frac`, `\sum`, `\in`, `\leq`, `\geq`, `\cdot`, `\times`, `\alpha`–`\omega`, `\sqrt`, `\mathbb`, etc.). Write formulas in plain prose with backticked identifiers and unicode operators where needed (e.g. "the effective factor is `1 - r`, with `r` in `[-1, 1]`"). Source is read in the editor by humans and by Python tooling, neither of which renders math; producing Obsidian-compatible LaTeX from these plain-text formulas belongs to the markdown-assembly tooling, at build time.

## Docstrings
<!-- when: writing any docstring: who needs one, quotes, section layout, private names, banned phrases -->
- Coverage: All classes, functions, methods, and properties must have docstrings.
- Style: Use Google/Sphinx-style docstrings. Add a newline after the opening quotes.
- Quotes: the opening and the closing triple quote each sit on a line of their own, with no docstring text on either line, so even a one-sentence docstring takes three lines. The compact one-line form, text after the opening quotes, and text before the closing quotes are each a finding (check `doc-delimiters`).
- Sections: the sections of a docstring follow the order its kind lays down below (check `doc-section-order`); every section after the Summary has an empty line before it (check `doc-blank-lines`); a bulleted section (Responsibilities, Guarantees, Subclassing, Notes, Overriding) holds only `- ` items and their continuation lines, and a definition section (Attributes, Args, Raises, Type Parameters) never puts a bullet on a label (check `doc-section-format`).
- Returns: a function or method whose signature declares a return type other than `None` documents the value in a Returns section, or a Yields section for a generator. An explicit `-> None`, a `NoReturn` / `Never` annotation, a property and a dunder method need neither; a function without a return annotation is not judged (check `doc-returns`).
- What, not how: Summary and Scope, and everything above the first standard section, say what the class or method guarantees and why it exists, never the steps it takes; a mechanical verb chain ("It validates", "It iterates", "Internally, …", "Under the hood") narrates the algorithm. A section the project registers itself does not end that span (check `doc-narration`).
- Private names: a docstring of a caller-facing host — a public name or a dunder method — names no leading-underscore internal in its narrative prose; Subclassing, Overriding, Notes, every definition section and a project's reference-exempt section are exempt, and so is a private token inside a string literal or a template placeholder. An `Attributes:` section lists no private label unless the project exempts it (check `doc-hidden-name`).
- Markers: a docstring carries none of the comment markers — `TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `guard:`, `limit:`, `Decision:` at the start of a line, `Domain(…):`. A definition label that shares a marker's name, a project's reference-exempt section, and a marker token in backticks are not marker uses (check `doc-marker`).
- Banned phrases: a project may list in `[tool.pcf] banned_docstring_phrases` — the list `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> config-get pcf --key banned_docstring_phrases` prints — substrings that never appear anywhere in a docstring body, the Summary included. The match is a plain case-sensitive substring test, so the list holds phrases with no other legitimate reading in that project's vocabulary; a section the project declared reference-exempt is exempt from it (check `doc-banned-phrase`).

### Docstring Wording and Identifiers
<!-- when: wording a summary line, naming code in backticks, or labelling an Args or Raises entry -->

- Focus: Describe externally visible behavior and purpose. Omit internal algorithms and implementation details.
- Sections (when applicable): `Attributes`, `Args`, `Returns`, `Raises`, `Yields`.
  - Attributes: `name: description`. Separate public and private with an empty line.
  - Args: `name: description`.
  - Returns / Yields: concise prose only.
  - Raises: `exception class name: description`.
- Typing: Do not include types in any section. Types belong to the signature only.
- Identifiers: In narrative text, wrap code identifiers in backticks (e.g., `ClassName`, `method_name`, `module.func(arg)`). In definition lists (`Args:`, `Parameters:`, `Attributes:`), the item label must match code exactly, with no backticks or extras; wrap other identifiers in backticks within the description.
- Practical rule: If the identifier is the list label at line start, do not wrap it. Elsewhere, wrap it in backticks.
- Summary line rules:
  - The first line is a single, complete sentence that starts with a capital letter and uses the imperative mood.
  - Leave one blank line after the summary before any additional details.
  - Examples: Good — “Parse the input and return a normalized DataFrame”. Bad — “parses the input and returns a normalized dataframe”.

## Class Documentation
<!-- when: starting a class or enum docstring: the order of its sections and the summary line -->
- Keep the following order of sections when they exist: Summary, Scope, Responsibilities, Guarantees, Subclassing, Notes, Type Parameters, Attributes — plus any project-registered sections at their configured positions. Fix the order if it is wrong.
- Summary line.
  - Summary is mandatory. If non-compliant, normalize it; do not delete or move. Always keep a Summary section for every class.
  - The first line is a noun phrase: “Planner for nightly batch jobs.”
  - Avoid “This class …”.
  - Style:
    - This section must not have an empty line before it.
    - This section must not have a title.

### Class Scope
<!-- when: writing the paragraph after the summary of a class, ABC or enum docstring -->

- Scope:
  - For all cases:
    - Do not mention any input arguments or parameters in the Scope section.
    - Do not mention base classes or inheritance details.
    - Omit internal algorithms, data structures, and implementation notes.
    - In Summary and Scope, name no methods (say what the class does, not which methods do it), no API or protocol wiring, and no architecture jargon that tells a caller nothing about the class.
    - Omit the title 'Scope' for this section.
    - These rules override external style guides where they conflict.
    - For enums describe what the enum represents and how it is used by callers but do not use particular enum members in the description and to make descriptions more general. Description must be invariant to the addition or removal of enum members.
    - Name the kind of answer the class gives, never the list of its answers. A sentence that walks through every measure, field, axis, case or branch the class handles, one by one, is an inventory of its members, not a description of behaviour; the Attributes section and the methods' own docstrings carry the items. The test: adding one more method, field or case must not require editing the Scope. A sentence with four or more parallel how/whether/what clauses is the usual sign.
  - For a common case:
    - Describe what the class represents and how it is used by callers.
  - For ABCs/Protocols:
    - Describe the purpose and role of the class in the system.
    - Omit internal algorithms, data structures, and implementation details.
  - Style:
    - This section must have an empty line before it.
    - This section must not have a title.

### Class Responsibilities
<!-- when: a class coordinates others, has side effects or caches, and may need Responsibilities -->

- Responsibilities:
  - Allow this section only and only if there are meaningful caller-visible responsibilities to document based on the class code and behavior.
  - Typical triggers include:
    - The class orchestrates or coordinates other components, workflows, or main loops (e.g. planners, managers, controllers).
    - The class performs visible side effects beyond returning values, such as I/O, logging, event emission, registry updates, or scheduling.
    - The class exposes multiple public methods whose interplay forms a caller-visible contract not obvious from names alone.
    - The class participates in concurrency, async execution, or multithreaded contexts where caller expectations must be set.
    - The class is an ABC or Protocol and defines required behaviors for implementers.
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

### Class Guarantees
<!-- when: a class keeps an invariant, order or lifecycle state and may need Guarantees -->

- Guarantees:
  - Allow this section only and only if there are meaningful caller-visible guarantees to document based on the class code and behavior.
  - Typical triggers include:
    - Any relationship between public fields must always hold, including bounds, units, shapes, or cross-field dependencies.
    - The class guarantees ordering, uniqueness, identity stability, or immutability across calls.
    - The class defines `__eq__`, `__hash__`, ordering comparisons, or exposes keys/ids that underpin equality or lookup semantics.
    - The class promises iteration order, stability of results, or determinism given fixed inputs and seed.
    - The class maintains caches, memoized values, or derived views whose validity depends on explicit conditions or invalidation rules.
    - The class claims thread-safety, reentrancy, or single-thread confinement, or becomes immutable after construction.
    - The class has lifecycle states (e.g. initialized → active → closed) with conditions that must hold in each state.
    - The class serializes/deserializes data and relies on schema or version constraints that must remain consistent.
    - Numeric domains, ranges, or unit constraints must always be satisfied in public attributes or results.
    - External resource handles (e.g. attached device, open session) must obey “attached/not-attached” or “open/closed” invariants visible to callers.
  - What to include:
    - Conditions that must always hold after construction and across method calls, including relationships between attributes, ordering guarantees, identity/uniqueness constraints, and thread-safety guarantees. Include only statements that are testable.
  - What to exclude:
    - One-off preconditions or optional behaviors.
  - Style:
    - Must be a bulleted list, even for a single item.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by a hyphen, and a space.
    - Must be indented under the section; do not use bullets at column zero.
    - The section must have an empty line before it.

### Class Subclassing
<!-- when: a class is meant to be inherited from and may need Subclassing -->

- Subclassing:
  - Required by default for extensible classes. 
    - Add only if the project has derived classes from this class or if the class is designed for inheritance (not final).
    - Omit for final classes not intended for inheritance.
    - Omit for all enums because they are not subclassable.
  - What to include:
    - Subclassing guidelines for extensible types.
    - Initializations that must be performed in derived classes.
    - Important private or public fields that need to be set in derived classes to change the behavior.
    - Attribute fields, private and public, that must be initialized in derived classes.
    - Initialization order dependencies in complex hierarchies.
  - What to exclude:
    - Restatements of responsibilities, guarantees, or general usage notes unrelated to inheritance.
  - Style:
    - Must be a bulleted list, even for a single item.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by a hyphen, and a space.
    - Must be indented under the section; do not use bullets at column zero.
    - The section must have an empty line before it.

### Project-Registered Sections of a Class
<!-- when: a class docstring has or needs a section the project itself defines -->

- Project-registered sections:
  - A project may register additional class-docstring sections in its `pyproject.toml` via `[tool.pcf] extra_docstring_sections` (section name, list style, order anchor, optional `ref_exempt` flag for sections whose body carries `# ref:` lines consumed by project tooling); `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> config-get pcf --key extra_docstring_sections` prints the registered ones.
  - The content rules for such sections live in the project overlay (`docs/guidelines/python/documenting_guidelines.md`), not in this canon. The checker enforces only order, list style, and the `ref_exempt` shield.
  - Order anchors (`after` / `before`) must name a built-in section or a previously declared entry; an unresolved anchor appends the section at the end of the order.
  - Registered sections with `style = "definition"` are skipped by the private-name narrative check (check `doc-hidden-name`), like the built-in definition sections (`Attributes`, `Args`, `Raises`, `Type Parameters`).

### Class Notes
<!-- when: a class has a performance, thread-safety or compatibility caveat for its callers -->

- Notes:
  - Allow this section only and only if there is something meaningful to add based on the class code and behavior.
  - What to include: 
    - Caller-visible caveats.
    - Performance implications.
    - Compatibility constraints.
    - Serialization format hints.
    - Deprecations.
    - Environment assumptions.
  - What to exclude: Restatements of responsibilities or invariants.
  - Boundaries:
    - Exceptions and their triggers belong under **Raises**.
    - Do not restate returned values or iteration behavior; keep those in **Returns** or **Yields**.
    - Do not list public fields; keep those in **Attributes**.
  - Style:
    - Must be a bulleted list, even for a single item.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by a hyphen, and a space.
    - Must be indented under the section; do not use bullets at column zero.
    - The section must have an empty line before it.
  - Allowed (caller-visible) only:
    - Mutability and thread-safety caveats.
    - Caching or laziness and invalidation triggers.
    - Performance or cost at a high level (e.g. “O(n) on first access.”).
    - Lifecycle, serialization, or compatibility constraints.
    - Deprecations.
  - Prohibited:
    - Internal storage details (backing arrays, dtypes, private names like `_idx_dtype`, `_crd_dtype`).
    - Restating the summary or duplicating **Attributes**.
    - Repeating types or annotations in prose.

### Class Type Parameters
<!-- when: documenting the type parameters of a generic class -->

- Type Parameters:
  - Mandatory when the class has any type parameters.
  - Add this section only if the class is a Generic template and has type parameters.
  - What to include: 
    - Type parameters and their constraints.
  - What to exclude: 
    - Private internals and type annotations.
  - Style:
    - Do not include type annotations.
    - For a common case:
      - A line per item, noun phrase, ends with a period.
    - Must be indented under the section; do not use bullets at column zero.
    - Must not have any bullets, dashes, or other prefixes.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by the attribute name, colon, and space.
    - The section must have an empty line before it.

### Class Attributes
<!-- when: listing public fields or enum members in a class docstring -->

- Attributes:
  - Mandatory when the class has any attributes to show.
  - What to include:
    - Public fields that callers read or set.
      - Instance fields assigned in `__init__` as `self.name` without a leading underscore (public).
      - Public class variables without a leading underscore (public).
    - Private members or properties only when the project declares a documented escape hatch for them (see the project overlay; enforced via the `pcf` settings `d2_exempt_marker_attrs` for marker attributes and `d2_exempt_attr_names` for the private labels a project allows in `Attributes`, each printed by `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> config-get pcf --key <key>`).
    - Mention meaning, units, allowed ranges, defaults, mutability (read-only or writable), and whether `None` is possible.
    - All enum members.
  - What to exclude: 
    - All private fields (starting with an underscore), both class-level and those created in the `__init__` method, unless covered by the project's declared escape hatch.
    - Any property (public or private) methods created with `@property` decorator, unless covered by the project's declared escape hatch.
    - Type annotations.
  - Style:
    - Do not include type annotations.
    - For a common case:
      - A line per item, noun phrase, ends with a period.
    - Must be indented under the section; do not use bullets at column zero.
    - Must not have any bullets, dashes, or other prefixes.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by the attribute name, colon, and space.
    - The section must have an empty line before it.
    - Separate public and private attributes with an empty line if private attributes are included.

### Interfaces, ABCs and Protocols
<!-- when: opening the docstring of an interface, ABC or Protocol -->

- Interface / ABC / Protocol specifics:
  - Start with “Interface base for …” or “Abstract base for …” or “Protocol for …”.
  - State behavioral contracts, not implementations.
- See the Class Documentation Patterns and Good Examples section below.
- See the Bad Class Documentation Examples section below.

## Method Documentation
<!-- when: starting a method or function docstring: the order of its sections and the summary line -->
- Keep the following order of sections when they exist: Summary, Scope, Guarantees, Overriding, Notes, Args, Returns, Yields, Raises. Fix the order if it is wrong.
- Summary line.
  - Summary is mandatory. If non-compliant, normalize it; do not delete or move. Always keep a Summary section for every method.
  - Use imperative mood: “Compute…”, “Select…”, “Return…”, “Update…”, “Remove…”, etc.
  - Avoid “This method …”.
  - Style:
    - This section must not have an empty line before it.
    - This section must not have a title.

### Method Scope
<!-- when: writing the paragraph after the summary of a method docstring -->

- Scope.
  - Describe what the method guarantees to the caller and why it exists. Do not narrate internal steps that achieve it.
  - Do not mention private components or storage (trainers, managers, caches, configs, registries) unless they are part of the public API contract.
  - Do not mention any input arguments or parameters in the Scope section.
  - Omit internal algorithms, data structures, and micro-flow details.
  - Name the kind of answer the method gives, never the list of its answers. A sentence that walks through every measure, field, axis, case or branch the method handles, one by one, is an inventory of its members, not a description of behaviour; the Args section and the called members' own docstrings carry the items. The test: adding one more method, field or case must not require editing the Scope. A sentence with four or more parallel how/whether/what clauses is the usual sign.
  - Omit a Scope section for test methods named `test_...` from test classes.
  - These rules override external style guides where they conflict.
  - Style:
    - This section must have an empty line before it.
    - This section must not have a title.

### Method Guarantees
<!-- when: a method promises ordering, determinism or a resulting state, or has a Contract comment -->

- Guarantees:
  - Allow this section only and only if the method provides caller-visible guarantees about its results, outputs, or the resulting state that are not obvious from the name and signature.
    - Never derive new **Guarantees** items from the method implementation body, control flow, or concrete attribute usage.
    - Only describe guarantees that are explicitly defined by the public protocol:
      - The function or method signatures and their type hints.
      - The owning class or interface docstring and public API description.
      - Explicit comments marked with `Contract:` in the code.
    - Do not restate implementation details such as “returns `self.is_permanent`”, “iterates over all items”, or “runs in O(1)” unless they are explicitly required by the documented protocol or a `Contract:` comment.
    - If no explicit protocol-level guarantees are available, do not invent or expand the **Guarantees** section. Omit this section entirely or keep only the guarantees that already exist in the docstring.
    - When editing an existing **Guarantees** section, you may reformat or clarify sentences, but you must not strengthen, weaken, or extend the contract beyond what is already stated in the source docstring or `Contract:` comments.
  - Typical triggers include:
    - The method establishes or maintains stable relationships between collections, such as index alignment between entity lists and corresponding states, steps, or other per-entity data.
    - The method guarantees ordering, uniqueness, or determinism of returned values given the same inputs and seed.
    - The method ensures consistency between multiple objects or views after it completes (for example, lengths of related lists always match; item i in one list refers to the same domain object as item i in another list).
    - The method maintains invariants on numeric ranges, units, or validity of public attributes or results.
    - The method moves the owning object to a new lifecycle state with clearly defined invariants (e.g. fully initialized, attached, closed).
  - What to include:
    - Stable, testable postconditions that must hold after a successful call, among them determinism under fixed inputs and seed and the ordering of return values or mutated structures.
    - Cross-collection or cross-object invariants that callers rely on to interpret data correctly (for example, index relationships, alignment, or synchronization).
    - Lifecycle and validity guarantees about the resulting state visible to callers.
    - Do not infer guarantees from the method body or internal control flow. The **Guarantees** section must be based only on the public protocol: the method signature, class or interface documentation, and explicit `Contract:` comments in the code.
  - What to exclude:
    - One-off preconditions that are better expressed in **Notes** or **Raises**.
    - Internal algorithms, loops, or data structures are used to achieve the guarantees.
    - Restatements of return types or trivial facts that follow from the signature.
  - Style:
    - Must be a bulleted list, even for a single item.
    - Each line must start with an indent of exactly two spaces relative to the
      section title, followed by a hyphen, and a space.
    - Must be indented under the section; do not use bullets at column zero.
    - The section must have an empty line before it.

### Method Overriding
<!-- when: a method overrides a base method and changes its contract or its use of super -->

- Overriding:
  - Allow this section only if the method overrides a base class or protocol and has special rules or conditions.
  - What to include:
    - Differences from the base contract: strengthened or weakened preconditions, postconditions, and guarantees.
    - Changes in side effects, ordering, performance characteristics, or external interactions relative to the base method.
    - Requirements to call or not call `super()`, and what is guaranteed before or after that call.
    - Compatibility notes for LSP, deprecations, and versioning or migration guidance for implementers.
    - Extension points or hooks that subclasses must preserve.
  - What to exclude:
    - Restating the base behavior without changes.
    - Parameter lists or return details; keep those in **Args** and **Returns** or **Yields**.
    - Internal algorithms or micro-flow details.
  - Style:
    - Must be a bulleted list, even for a single item.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by a hyphen, and a space.
    - Must be indented under the section; do not use bullets at column zero.
    - The section must have an empty line before it.

### Method Notes
<!-- when: a method has preconditions, mutates state, does I/O, logs, blocks or uses randomness -->

- Notes:
  - Allow this section only and only if there is something meaningful to add based on the method code and behavior.
  - Mandatory when:
    - Any requirement beyond type annotations must hold to avoid runtime errors or undefined behavior.
    - The object must be in a specific lifecycle state (e.g., initialized, open, attached, not disposed) for the call to be valid.
    - Inputs must satisfy content constraints such as non-emptiness, ordering, uniqueness, bounds, shapes, or units.
    - External resources must exist or be available, such as an open session, connected database, attached device, or valid handle.
    - Caller context must provide permissions, ownership, thread confinement, or execution context (sync vs async) guarantees.
    - Feature flags, configuration keys, or environment conditions must be enabled or set.
    - Concurrency constraints must hold, such as “no concurrent writers,” “must be called from the main thread,” or “reentrant safe only if X.”
    - Caches or lazy fields are created, updated, or invalidated, and their new validity conditions must be stated.
    - External effects must have occurred, such as an event emitted, a file written, a transaction committed, or a job scheduled.
    - Resource or lifecycle state must advance deterministically, including handles being opened, closed, attached, or released.
    - Concurrency-related guarantees must hold after completion, such as locks released, no leaked tasks, or idempotent final state.
    - The method mutates any public object state or externally visible state, including registries or shared models.
    - The method performs I/O, networking, database access, inter-process calls, or enqueues work on schedulers or event buses.
    - The method logs, emits metrics or traces, or interacts with observability backends visible to operators.
    - The method consumes randomness, advances RNG state, or otherwise introduces nondeterminism observable to callers.
    - The method touches global singletons, environment variables, process-wide configuration, locale, or time sources.
    - The method updates, invalidates, or warms caches or lazy fields in ways visible to callers.
    - The method acquires or releases locks, influences thread affinity, or yields to an event loop in a caller-observable way.
    - The method can block, sleep, throttle, or trigger backoff that affects caller timing.
  - What to include:
    - Preconditions about inputs, lifecycle, or context that must hold before the call.
    - Observable mutations and external interactions that occur during the call.
    - Caller-facing caveats, performance implications, compatibility, deprecations, or idempotency.
    - List state mutations, I/O, logging, cache updates, RNG consumption, and interaction with global singletons.
    - State thread-safety or reentrancy constraints if relevant.
  - What to exclude:
    - Stable postconditions and invariants that always hold after a successful call, including determinism, ordering, index alignment and cross-collection synchronization. These belong in the **Guarantees** section, not **Notes**.
    - Preconditions that raise exceptions; those belong under **Raises**.
    - Internal algorithms, data structures, and micro-flow details.
    - Do not restate returned values or iteration behavior; keep those in **Returns** or **Yields**.
    - Do not list parameters; keep those in **Args**.
  - Style:
    - Must be a bulleted list, even for a single item.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by a hyphen, and a space.
    - Must be indented under the section; do not use bullets at column zero.
    - The section must have an empty line before it.

### Method Args
<!-- when: describing the parameters of a method, those of several types included -->

- Args:
  - Mandatory when the method has any parameters.
  - What to include:
    - Each parameter’s meaning, units, accepted ranges, shapes, nullability, and behavioral impact.
    - Mention defaults only if behavior changes materially.
  - What to exclude:
    - Type annotations and redundant restatements of parameter names.
  - Style:
    - One line per parameter as `name: description`.
    - Keep sentences short and precise.
    - Must be indented under the section; do not use bullets at column zero.
    - Must not have any bullets, dashes, or other prefixes.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by the argument name, colon, and space.
    - The section must have an empty line before it.
  - Exception: Use a type annotation for the parameter if it can have different types, and for each type the method has different behaviour. In this case, use a bullet list with one line per type.

### Method Returns and Yields
<!-- when: describing what a method returns or a generator yields -->

- Returns:
  - Mandatory when the method has any return value except `None`.
  - Omit this section if the method does not return a value or returns `None`.
  - What to include:
    - The semantic meaning of the returned value, units, shape, ordering guarantees, and special cases such as `None`.
  - What to exclude:
    - Type annotations.
  - Style:
    - One concise sentence or a short bullet list.
    - Must be indented under the section; do not use bullets at column zero.
    - Each line must start with an indent of exactly two spaces relative to the section title.
    - The section must have an empty line before it.
- Yields:
  - Mandatory when the method yields values.
  - Use instead of Returns: for iterators and generators.
  - Include emission order, termination conditions, and whether items are unique or cached.
  - Style:
    - Must be indented under the section; do not use bullets at column zero.
    - Must not have any bullets, dashes, or other prefixes.
    - Each line must start with an indent of exactly two spaces relative to the section title.
    - The section must have an empty line before it.

### Method Raises
<!-- when: listing the exceptions a method can raise, or dropping one from the list -->

- Raises:
  - Mandatory when the method can raise exceptions.
  - List exceptions that can propagate to callers and the precise conditions that trigger them.
  - Exclude internal guard exceptions that cannot reach the caller.
  - Whether an exception can reach the caller is judged by the method's own code paths and contract, and by the guarantees the called members state in their contracts — never by another member's current implementation. An entry whose `raise` today's body of a called property or method happens to make unreachable stays; see the check rule in `### Code Quality Rules` of `lazy-python.coding-guidelines.md`.
  - Style:
    - Must be indented under the section; do not use bullets at column zero.
    - Must not have any bullets, dashes, or other prefixes.
    - Each line must start with an indent of exactly two spaces relative to the section title, followed by the exception name, colon, and space.
    - The section must have an empty line before it.
- See the Method Documentation Patterns and Good Examples section below.
- See the Bad Method Documentation Examples section below.

## Property Documentation
<!-- when: documenting a getter decorated with property -->
- Use these rules for all methods decorated with `@property`.
- Use the method docstring rules for properties unless they are overwritten below.
- Args:
  - Must be omitted.
- Returns:
  - Must be omitted.
- Yields:
  - Must be omitted.
- See the Property Documentation Patterns and Good Examples section below.

## Property Setter Documentation
<!-- when: documenting the setter of a writable property -->
- Use these rules for all methods decorated with `@*.setter`.
- Every writable property must provide a separate docstring on its setter with an Args: section.
- Use the method docstring rules for properties unless they are overwritten below.
- Returns:
  - Must be omitted.
- See the Property Documentation Patterns and Good Examples section below.

## Prohibited and Allowed Patterns
<!-- when: unsure whether an Args, Returns, Yields or Raises entry may name a type -->
- Prohibited:
  - Args:\n key (str): ....
  - Returns:\n Iterator[Item]: ....
  - Yields:\n Item: ....
- Allowed:
  - Args:\n key: ....
  - Returns:\n The found item.
  - Yields:\n Each chunk in read order.
  - Raises:\n ValueError: If the shape is invalid.

## Pre-Return Self-Check
<!-- when: a docstring is written or edited and is about to count as done -->
Before a docstring counts as done, walk all 9 checks on every docstring written or edited. Most of them are invisible to a linter. Each check re-reads the docstring against a rule stated above.

1. **WHAT, not HOW.** Re-read each Summary and Scope sentence and delete whatever answers “how does it work?”; keep what answers “what does the caller get?” (*Docstrings*, Focus).
2. **No call sequences in Summary** — the chained-imperative-steps blocker of the *LLM Output Contract*.
3. **No private internals in prose** — the private-components blocker of the *LLM Output Contract*.
4. **No algorithm narration in Scope** — the Scope-algorithms blocker and its narration phrases in the *LLM Output Contract*.
5. **No speculative future plans** — the future-plans blocker of the *LLM Output Contract*.
6. **No tautological dunder Summary** — the dunder-Summary blocker of the *LLM Output Contract*.
7. **Returns iff a non-`None` return** — *Method Documentation* Returns and Yields; properties omit both (*Property Documentation*).
8. **No private attributes in `Attributes:`** — *Class Documentation* Attributes, unless the project's declared escape hatch covers the label.
9. **No inventory in Scope** — the inventory test of *Class Documentation* and *Method Documentation* Scope.

# Documentation Patterns and Good Examples

## Class Documentation Patterns and Good Examples
<!-- when: looking for a sample of a well-formed class docstring -->
```python
class TemplateForAnyClassDocstring:
  """
  <Noun-phrase summary.>

  <What the class represents and how callers use it. Omit internals.>

  Responsibilities:
    - <Verb-led, caller-visible behaviors.>
    - <Additional duties, effects, orchestration points.>

  Guarantees:
    - <Always-true conditions, ordering or identity constraints, determinism, or thread-safety.>
    - <Cache or lifecycle invariants that must hold across calls.>

  Subclassing:
    - <Required initializations in derived classes.>
    - <Fields that must be set or overridden to change behavior.>
    - <Initialization order dependencies in complex hierarchies.>

  Notes:
    - <Caller-visible caveats, performance, compatibility, serialization, or environment assumptions.>
    - <Deprecations or lifecycle considerations.>

  Attributes:
    public_attr: Description with meaning, units/range if relevant, default, and mutability.
    second_attr: Description with meaning, units/range if relevant, default, and mutability.
    
    long_attr:
      First line of the description.
      Second line of the description.
  """


class ExampleForAnyClassDocstring(Generic[FeatureVectorType]):
  """
  Planner that converts goals and context into concrete actions.

  Accepts high-level goals and the current resource snapshot from callers, and produces scheduled actions suitable 
  for execution by the worker layer.

  Responsibilities:
    - Prioritize goals and expand them into executable actions visible to callers.
    - Maintain a stable action queue interface and emit updates when priorities change.

  Guarantees:
    - Produces a deterministic action sequence for identical inputs and seed.
    - Preserves action identity and ordering once published to callers until explicitly invalidated.
    - Exposes a stable iteration order over pending actions.

  Subclassing:
    - Override the goal-expansion hook to introduce domain-specific actions.
    - Initialize or override scoring weights to adjust decision preferences.
    - If adding caches, define explicit invalidation triggers and call the base invalidation routine first.

  Notes:
    - Uses lazy recomputation; first access may be O(n) while subsequent reads are amortized O(1).
    - Thread confinement: instances are intended for single-threaded use by default.
    - Serialized form is versioned; consumers must respect the embedded schema version.

  Type Parameters:
    FeatureVectorType: The concrete feature vector type used to encode this action.

  Attributes:
    public_attr: Description with units or range if relevant.
    second_attr: Description with units or range if relevant.
  """


class ExampleForInitDerivedClass(BaseInit):
  """
  Load Balancing Weights Initialization Class

  Represents the relative weights a load balancer gives to the signals it uses to pick a backend.
  These weights shape how traffic spreads across backends as load changes. Each weight
  can shift routing decisions in subtle or dramatic ways depending on its current value.

  Guarantees:
    - All weights must lie within the range [0, 1], where:
      - 0 means the signal is ignored entirely and has no effect on backend selection.
      - 1 means the signal dominates backend selection, often overriding every other signal.

  Attributes:
    latency:
      Weight of the backend's recent response time.
      A high latency weight steers traffic away from slow backends.

    capacity:
      Weight of the backend's remaining capacity.
      A high capacity weight steers traffic toward lightly loaded backends.
  """
```

## Method Documentation Patterns and Good Examples
<!-- when: looking for a sample of a well-formed method, __init__ or __enter__ docstring -->
```python
def method_docstring_template(...):
  """
  <Write an imperative one-line summary.>

  <Describe caller-visible purpose and rationale. Omit algorithms and internals.>

  Guarantees:
    - <Stable postconditions: determinism under fixed inputs and seed, ordering, cross-collection alignment.>.

  Overriding:
    - <Include only if special override rules apply. State whether to call super() and how contracts change.>.
    - <List strengthened or weakened preconditions, postconditions, guarantees, and ordering or side-effect differences.>.
    - <Note LSP compatibility, deprecations, and extension points to preserve.>.

  Notes:
    - <State caller preconditions beyond types, required lifecycle or context, and feature flags or environment needs.>.
    - <List observable mutations, external I/O, events, and caching changes.>.
    - <Document concurrency constraints, thread safety, reentrancy, blocking, and performance caveats.>.

  Args:
    param1: <Meaning, units, accepted ranges or shapes, nullability, and behavioral impact.>.
    param2: <Keep one line per parameter; mention defaults only if behavior materially changes.>.
    # If behavior differs by type, replace the line above with the typed variant below:
    # paramX:
    #   - typeA: <Behavior for typeA.>.
    #   - typeB: <Behavior for typeB.>.

  Returns:
    <Semantic meaning of the value, units, shape or ordering guarantees, and special cases.>.

  Yields:
    <Item meaning, emission order, termination conditions, and uniqueness or caching.>.

  Raises:
    ExceptionType: <Exact condition that triggers this exception and whether it may partially apply changes.>.
    AnotherError: <Condition.>.
  """


def method_docstring_example(self) -> Iterator[BaseAction]:
  """
  Generate the next actions based on goals and available points.

  Select actions that advance active goals while respecting action points from the caller's perspective.

  Guarantees:
    - Order is stable across runs with identical context and seed.

  Yields:
    Actions in execution order until points are exhausted.

  Raises:
    ValueError: If no valid targets are available.
  """


def __init__(self, init: float | dict[str, Any] | list[float] | str | Self | None = None):
  """
  Create the value from whichever input format the caller holds.

  Args:
    init:
      - str: Parse and convert into a dictionary.
      - dict[str, Any]: Validate and import mapping fields.
      - list[float]: Provide two values for a range or three values for a range with a comment.
      - float: Import as a single numeric value.
      - Self: Copy values from another instance.
      - None: Use default initialization.
  """


def __enter__(self) -> _ProgressBar:
  """
  Activate the progress bar and start suppressing competing log output.

  Returns:
    The active progress bar handle.
  """


def select(self, items: list[Item]) -> list[Item]:
  """
  Select the matching items.

  Guarantees:
    - Keeps the input order.

  Returns:
    The items the predicate accepts.
  """
```

## Property Documentation Patterns and Good Examples
<!-- when: looking for a sample of a well-formed property or setter docstring -->
```python
@property
def property_docstring_template(self) -> T:
  """
  <Noun-phrase or single-sentence summary of what this property represents.>

  <Scope: Describe why callers use this property and what it represents at a high level.>

  Guarantees:
    - <Post-access guarantees: stability and determinism under fixed seeds.>

  Overriding:
    - <State how this overrides the base contract: stricter/looser guarantees, ordering, or side effects.>
    - <State whether calling super() is required anywhere in the access path (rare for getters).>
    - <LSP notes, deprecations, migration guidance for implementers.>

  Notes:
    - <Lifecycle or context preconditions required for access (e.g., "Requires an open connection.").>
    - <Observable interactions such as cache warm/invalidations triggered by the first access.>
    - <Concurrency guarantees or restrictions (e.g., "Not thread-safe; external synchronization is required.").>
    - <Performance caveats (e.g., "O(V) on cold access; O(1) after cache is warm.").>

  Raises:
    ValueError: <Condition under which reading this property raises ValueError.>
    RuntimeError: <Condition under which reading this property raises RuntimeError.>
    FileNotFoundError: <If access touches filesystem and a file is missing.>
  """

@property
def property_docstring_example(self) -> "Rect":
  """
  Bounding rectangle of the shape.

  Notes:
    - Computed lazily and cached until geometry mutates.
    - O(V) on first access where V is vertex count; O(1) thereafter.
  """
  
@property
def property_get_set_example(self) -> "Node | None":
  """
  Parent node, or None if detached.

  Notes:
    - Updated by the setter; do not mutate from outside.
    - Access is O(1).
  """

@property_get_set_example.setter
def property_get_set_example(self, value: "Node | None") -> None:
  """
  Set the parent node.

  Reparents this node under the given parent and updates bidirectional links.

  Notes:
    - Updates both sides of the relationship and invalidates ancestry caches.
    - Not thread-safe; external synchronization is required.
    - Emits a 'reparented' event if the parent actually changes.

  Args:
    value: New parent node, or None to detach.

  Raises:
    ValueError: If assigning would create a cycle in the scene graph.
    RuntimeError: If the node is sealed and cannot be reparented.
  """
```


# Bad Examples

## Bad Class Documentation Examples
<!-- when: looking for a sample of a malformed class docstring -->
```python
class Template:
  """
  This the the bad example of the class docstring.
  
  Responsibilities:
    Text must be bulleted under the section;
  - Text must be indented under the section;

  Guarantees:
    Text must be bulleted under the section;
  - Text must be indented under the section;

  Subclassing:  
    Text must be bulleted under the section;
  - Text must be indented under the section;

  Notes:
    Text must be bulleted under the section;
  - Text must be indented under the section;

  Attributes:
  public_attr: Must be indentet under the section;
    - second_attr: Must not have any bullets, dashes, or other prefixes.
  """
```

Private attributes in `Attributes:` (Self-Check 8, when no declared escape hatch covers them). Omit the section when no public attribute qualifies:
```
Attributes:
  _bar: the bar being filtered.
  _count: current progress count.
```

## Bad Method Documentation Examples
<!-- when: looking for a sample of a malformed method docstring -->
```python
def parent(self, value: "Node | None") -> None:
  """
  This the the bad example of the method docstring.
  
  Notes:
    Text must be bulleted under the section;
  - Text must be indented under the section;
  
  Args:
  value: Text must be indentet under the section;
    - value: Text must not have any bullets, dashes, or other prefixes.
    
  Raises:
  ValueError: Text must be indentet under the section;
    - ValueError: Text must not have any bullets, dashes, or other prefixes.
  
  Yields:
  Text must be indentet under the section;
    - Text must not have any bullets, dashes, or other prefixes.

  Returns:
  Text must be indentet under the section;
    - Text must not have any bullets, dashes, or other prefixes.
  """
```

Tautological dunder Summary, chained steps, a private internal, no `Returns:`, single-line form (Self-Check 6, 2, 3, 7); the good form of `__enter__` is in the method good examples:
```python
def __enter__(self) -> _ProgressBar:
  """Enter the context manager, install log filter, and render the initial state."""
```

Algorithm narration in Scope (Self-Check 1, 4); the good form of `select` is in the method good examples:
```python
def select(self, items: list[Item]) -> list[Item]:
  """
  Select the matching items.

  Walks the iterable, applies the predicate to each element, and accumulates
  matches into a result list which is returned at the end.
  """
```

## Bad Property Documentation Examples
<!-- when: looking for a sample of a malformed property docstring -->
```python
@property
def parent(self) -> str:
  """
  This the the bad example of the property docstring.
  
  Returns:
    This section must not appear in property docstrings.
  """
```
