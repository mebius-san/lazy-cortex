---
chapter_type: block
summary: "Project-specific guideline files in docs/guidelines/python/ plus [tool.pcf] declarations in pyproject.toml let you extend the project-neutral canon per repo."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-python.install
  - lazy-python.coding-guidelines
  - lazy-python.documenting-guidelines
  - lazy-python.comment-guidelines
  - lazy-python.testing-guidelines
  - lazy-python.guidelines-index
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: ccabe883939538ecdb51aa4291000990a9ce5ed687ca36a49d486984df72fa2f
code_sha: e8577f1c80fbb415bfcdcfdeeaf47ee38d11edd1d59bb20f07e8286a208f7759
---
# Per-repo overlay guidelines

Every Python project has conventions that belong to it alone — a base test class, a copyright header format, a custom docstring section for domain-specific fields, internal naming prefixes. The overlay convention is how you supply those specifics without forking the plugin or editing files it owns. You add content to `docs/guidelines/python/` files and, where the rule is mechanical rather than prose, to `[tool.pcf]` in `pyproject.toml`. Writer and reviewer agents read canon first, then overlay, on every dispatch; overlay rules win on conflict.

When `/lazy-python.install` runs its Step 5, it scaffolds four stub files under `docs/guidelines/python/` with placeholder headers. You fill them in. The plugin never touches these files again after the initial scaffold — they are yours to maintain.

## What's in this block

**`lazy-python.install`** owns the scaffold. Its Step 5 creates `coding_guidelines.md`, `documenting_guidelines.md`, `testing_guidelines.md`, and `checking_guidelines.md` under `docs/guidelines/python/` — each a stub with a `# Project additions to <topic> guidelines` header — only for files that don't already exist; a stub is never overwritten and the step is silently skipped once all four are present.

**`lazy-python.coding-guidelines`** is the canon that `docs/guidelines/python/coding_guidelines.md` extends: style, formatting, naming, imports, class and method design, error handling, and the copyright-header shape (a placeholder owner/license line you replace with your project's actual text). One clause here is deliberately closed to the overlay: every source file — comments, docstrings, `Domain(…)`/`Contract:` blocks, log and error strings, identifiers — must be written in English, regardless of the language your project's documents or operator conversations use and regardless of any `language` key your settings declare. The overlay tightens or adds rules; it cannot reopen this one, and the `[tool.pcf] allowed_languages` checker key (default `["english"]`) is not a way to do so. The same canon treats an `object` annotation used as a stand-in for `Any` exactly like `Any`: it needs the real type or a `# waiver: <reason>` comment.

**`lazy-python.documenting-guidelines`** is the canon that `documenting_guidelines.md` extends: the fixed class-docstring section order (Summary, Scope, Responsibilities, Guarantees, Subclassing, Notes, Type Parameters, Attributes), plus the hooks the canon leaves for your project to fill — an extra section registered via `[tool.pcf] extra_docstring_sections`, and a private-attribute escape hatch registered via `[tool.pcf] d2_exempt_marker_attrs` (classes that declare a marker attribute) and `[tool.pcf] d2_exempt_attr_names` (private labels allowed in any class's `Attributes` section). The overlay file itself carries the content rules for whatever you register. Several canon rules are worth knowing before you add your own: a Summary or Scope names the kind of answer a class or method gives, never an inventory of its members (a sentence with four or more parallel how/whether/what clauses is the usual sign), so adding one more field or case must not require editing it; Summary and Scope name no methods, no API or protocol wiring, and no narration of how the code works, and a Summary states one caller-visible outcome rather than chaining imperative steps; a dunder Summary says what the caller gets, not that the dunder runs; determinism under fixed inputs and seed, and the ordering of results, belong in `Guarantees`, never in `Notes`; and every enum member is documented, with no exempt placeholder member. The canon ends with a nine-point Pre-Return Self-Check that the docstring writer walks on every docstring it writes or edits, so these rules apply without you restating them in the overlay.

**`lazy-python.comment-guidelines`** is the sibling canon documenting-guidelines was split from for size — purpose comments and guard clauses (a `# guard:` marks an `if` or `case` arm that shields the code below from invalid, missing, or degenerate input or state, whether it exits early or repairs the state; the main path is never a guard, and the review phase judges it by meaning, since no checker enforces the marker), the marker-comment register (`TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `limit:`, `Decision:`, `guard:`, `waiver:`), `# Contract:` blocks, and `Domain(…):` blocks (each block opens with a `# #` title line, because the wiki plugin's domain routine publishes every block as a document of its own named by that title). It has no dedicated overlay stub, although a `comment_guidelines.md` overlay you create yourself is read by several agents (see "How they work together"). It does govern one checker setting, `[tool.pcf] spec_link_paths`: the canon forbids a comment or docstring from pointing at a spec file by its path (a spec is renamed, split or deleted while the path in the code stays, so state the rule itself), with the `<path>#D-NNN` token of a `Decision:` marker as the one allowed link, and the `spec-link` check enforces that only once you list your spec directories there. The other project-specific pointer it defers to is the domain-groups dictionary path (the one `wiki.domains.dictionary` in `.claude/lazy.settings.json` names, else `docs/guidelines/domain-groups.md`), covered under "How they work together" below, where `Domain(…):` group names come from.

**`lazy-python.testing-guidelines`** is the canon that `testing_guidelines.md` extends: the `<YourBaseTest>` placeholder every generated test class inherits from, the nine Paranoid-Testing categories every class under test is covered in (happy path, wrong arguments, boundary values, error conditions, state transitions, operator overloading, documented guarantees and contracts, domain mechanics, optimization assumptions), the rule that tests derive their expected values from the documented contract rather than from the implementation, the rule that a stub (a method whose body is a placeholder under a `TODO:` comment) is never tested — the test method stays empty under a `TODO:` comment naming the stub it waits for — and the log-level suppression pattern (`with_log_level(...)`) tests use around expected warnings or errors. Your overlay is the only place that names the real base class (and which base class goes with which category of production class, alongside the `## Testing` section of your `CLAUDE.md`; when the overlay is silent the writer keeps the `<YourBaseTest>` placeholder and says so), any aggregate test file pattern (the one sanctioned exception to one-test-file-per-source-file, living at the root of that module's test directory), the log-suppression helper your project actually ships (or its equivalent when there is none), and the import path of your `gen` test-generator package, if you have one. What to do when a test fails is not an overlay matter: the always-loaded `lazy-python.failing-tests` rule owns it, and the canon points at it.

**`lazy-python.guidelines-index`** is the entry point tying the canon files together, and its own "Portability notes" section is effectively a pointer at what belongs in your overlay: CLI tool names (`chk`/`tst`/`imp`), the copyright header owner/license text, and the base test class are all called out there as placeholders a project ships in its own overlay rather than in the plugin.

## How they work together

The overlay lives in four files, one per stub topic:

- `docs/guidelines/python/coding_guidelines.md` extends `lazy-python.coding-guidelines.md`
- `docs/guidelines/python/documenting_guidelines.md` extends `lazy-python.documenting-guidelines.md`
- `docs/guidelines/python/testing_guidelines.md` extends `lazy-python.testing-guidelines.md`
- `docs/guidelines/python/checking_guidelines.md` extends `lazy-python.checking-guidelines.md`

`lazy-python.comment-guidelines` is not in this list because no stub is scaffolded for it. You can still create `docs/guidelines/python/comment_guidelines.md` yourself to add project rules for comments and markers. The docstring-writer, the test-writer, and the code-reviewer read it when it exists. Its other project-specific hooks are the `[tool.pcf] spec_link_paths` setting (see "Two overlay mechanisms" below) and the domain-groups pointer below.

`docs/guidelines/` also holds, one level above the overlay folder, a fifth file that is not one of the four stubs: `docs/guidelines/domain-groups.md`, the language-neutral domain-groups dictionary that `Domain(<group>):` knowledge markers draw their group names from (per `lazy-python.comment-guidelines.md`'s Domain Comments section and the `docs/guidelines/domain-groups.md` path it names). `/lazy-python.install` Step 5 does not scaffold it — the dictionary is owned by the wiki plugin's domain tooling and `/lazy-wiki.knowledge-sweep` (a skill of the wiki plugin, not of this one) builds it once `wiki.domains` is configured. Don't mistake it for a fifth overlay stub; it shares the directory, not the mechanism.

The practical workflow: fill in the overlay stub for the topic you care about, add any matching `[tool.pcf]` declaration to `pyproject.toml` if the rule is mechanical, then dispatch a writer or reviewer agent that reads that file (the list is under "How the writer and reviewer agents use it" below). The agent picks up your additions immediately — no flag, no re-install, no changes to the prompt. If you later tighten or extend a rule, re-run the agent against the affected files; it re-reads the overlay on every dispatch and its output will reflect the updated spec.

**Section markers.** An overlay section may open with two optional HTML comments. Each stands on its own line, after the section's heading and before its first text:

```markdown
## Base classes
<!-- when: writing a test class for a data set -->
<!-- overrides: Test Class Inheritance -->
```

They matter for expert jobs, which receive guideline files in pieces, one per section, rather than as whole files.

- `<!-- when: <case> -->` names the case in which the section is needed, in the words of the work. The job's table of contents shows it; a section without one is listed by its heading.
- `<!-- overrides: <heading> -->` names the canon section yours changes, when your heading differs from the canon's. If the canon repeats that heading, add the enclosing headings, outermost first, joined by ` > ` (for example `Classes > General Rules`).

Without an `overrides` marker, your section joins the canon section with the same heading. A section that finds no match can follow your enclosing section, or else it arrives as a separate piece marked as your project's, so nothing you wrote is lost. A marker that names no heading, or several, also leaves the section on its own.

**Overlay cannot loosen the failing-test policy.** `/lazy-python.install` mirrors the plugin's rules, including `lazy-python.failing-tests`, into `.claude/rules/`. It says that a failing test is judged before it is fixed (code wrong, or test outdated); that a unit test may be strengthened freely (a stricter assertion, a new case) but weakened only on a named ground (a behaviour change you approved, an approved plan that names the change, or a contract or consumer the test checks), the ground being recorded with the edit; that a test marked `DO NOT RELAX` or `INSTANT FAIL` changes only with your explicit yes naming the test; and that no test is taken out of the run (deselecting, ignoring, narrowing collection, new skip or xfail markers) without that yes. It is plugin-owned and refreshed on every install; your `docs/guidelines/python/` files add project conventions around it and do not replace it.

Neither writer agent requires the overlay to be present. When `docs/guidelines/python/` does not exist or a topic file is missing, the writer proceeds with the project-neutral canon alone. The reviewer agent behaves the same way — an empty or missing `docs/guidelines/python/` tree just means its `overlay` guideline layer is empty, and it reviews against canon only. The stubs created by `/lazy-python.install` Step 5 are intentionally minimal — add only what differs from the canon.

## When you'd use this

- Your project has a base test class that every test should inherit from, and you want the test-writer agent to use it automatically without being told each time.
- Your copyright header format differs from the example in `lazy-python.coding-guidelines.md` and you want test files written with it and reviews that hold code to it.
- You have internal naming conventions (module prefixes, enum naming patterns, import grouping rules) that extend the shared canon rather than replacing it.
- You want to tighten a rule the canon leaves flexible — for example, mandating a specific maximum function length or disallowing a pattern that is technically allowed by the shared style.
- Your project needs an extra class-docstring section beyond the built-in set (Summary, Scope, Responsibilities, Guarantees, Subclassing, Notes, Type Parameters, Attributes) — for example, to document the accepted input formats of a parser class or field-level semantics that don't fit `Attributes:`. You declare it once in `[tool.pcf] extra_docstring_sections` and describe its content rules in the overlay; the docstring-writer agent then writes it on every dispatch.
- Your project has private attributes or `@property` methods that should legitimately appear in a class's `Attributes:` section — you declare the marker attribute(s) that exempt a class via `[tool.pcf] d2_exempt_marker_attrs` and document the convention in the overlay.
- Your project exposes a log-level suppression helper or a test generator import path that the test-writer agent should use in every test file.
- You want a guideline clause enforced during code review — block-comment discipline, naming semantics, structural placement rules specific to your project — without writing a new automated checker. State it once in the overlay and the code-reviewer agent's "overlay-specific clauses" checklist item picks it up on every review dispatch.

## How it fits together

After `/lazy-python.install` Step 5 runs, each of the four overlay files exists as a stub with the header `# Project additions to <topic> guidelines`. You add content below that header. The stubs are left untouched on re-runs — the installer never overwrites existing overlay content.

This follows the same File-sync policy `/lazy-python.install` applies to every artifact it manages, but the overlay gets the friendliest treatment in it: `pyproject.toml` and the `docs/guidelines/python/*.md` overlays are both consumer-owned config, so a missing stub is a clean, non-contradictory write and an existing stub — however you've edited it — is left alone. A stub versus your edited content is never treated as a conflict; Step 5 never interrupts you with a merge question over these files.

**Two overlay mechanisms, not one.** Docstring conventions split across two places depending on whether the rule is mechanical or prose:

- **`docs/guidelines/python/documenting_guidelines.md`** — the content rules for any extra section you register (what belongs in it, how to phrase it) and any narrative conventions the checker can't enforce mechanically.
- **`pyproject.toml` `[tool.pcf]`** — the mechanical declarations that the checker and the writer agent both need to parse: `extra_docstring_sections` (section name, list style, order anchor, optional `ref_exempt` flag for sections whose body carries `# ref:` lines), `d2_exempt_marker_attrs` (class attribute names whose declaration exempts a class from the private-attributes-in-Attributes check), `d2_exempt_attr_names` (private labels allowed in any class's `Attributes` section), `private_name_allowlist` (private identifiers tolerated in docstring narrative), `banned_docstring_phrases` (substrings that may never appear anywhere in a docstring body, matched case-sensitively; the template ships a starter list you extend with phrases that have no legitimate reading in your vocabulary), `allowed_languages` (the scripts the comment-and-docstring language check admits; the template ships `["english"]`), `spec_link_paths` (the project's spec directories, for example `["docs/specs/"]`; see below), and `init_export_style` (the package-init export layouts your project allows, a list drawn from `"wildcard"` and `"explicit"`; the template ships it as a commented-out example, and with the key absent both layouts pass). The shipped `pyproject-defaults.toml` template ships `extra_docstring_sections`, `d2_exempt_marker_attrs`, and `private_name_allowlist` as commented-out examples under `[tool.pcf]`, while `banned_docstring_phrases` and `allowed_languages` are active there; `d2_exempt_attr_names` is a recognised key you add yourself.

`spec_link_paths` is opt-in: absent or empty, the `spec-link` check is off and nothing is assumed. When you list your spec directories, `chk-py` reports every path to a `.md` file under one of them that appears in a comment or a docstring, one finding per path. A directory matches as the whole start of the path, with or without its trailing slash; string literals are never scanned, and the `<path>#D-NNN` token of a `Decision:` marker passes. Code whose subject is spec paths can set `spec_link_paths = []` in `[tool.pcf.overrides]` for its own paths. A mention of a spec in words, without a path, stays the review phase's call.

`allowed_languages` is a checker setting, not an overlay rule about source language. The coding canon still requires English in every source file, and widening the list does not change that requirement or let an overlay file reopen it; the key only decides which scripts the `language` check stops reporting. Widen it only with your explicit decision, for a project that deliberately accepts the canon departure, and prefer a `# waiver: <reason>` on the line for a one-off foreign term.

**How the writer and reviewer agents use it.** Each reads the plugin canon first, then the overlay files of its topics, where they exist under `docs/guidelines/python/`:

| Agent | Overlay files it reads |
|---|---|
| docstring-writer | `documenting_guidelines.md`, `comment_guidelines.md` |
| test-writer | `testing_guidelines.md`, `checking_guidelines.md`, `coding_guidelines.md`, `comment_guidelines.md` |
| contract-writer, domain-writer | `documenting_guidelines.md` |
| bug-hunter | `testing_guidelines.md`, `coding_guidelines.md`, `checking_guidelines.md` |
| code-reviewer | every `.md` file in the folder, plus Python-scoped `.claude/rules/*.md` and project notes |

Overlay rules win on conflict, and a missing overlay file just means the agent falls back to canon alone. The agents block article covers the per-agent dispatch steps, self-checks, and precedence order in full; this block is about what the overlay files themselves declare.

**How the checker uses it.** `chk-py` applies the mechanical rules from `pyproject.toml` plus the configured checker stack, including whatever `[tool.pcf] extra_docstring_sections`, `d2_exempt_marker_attrs`, `d2_exempt_attr_names`, `private_name_allowlist`, `banned_docstring_phrases`, `allowed_languages`, and `spec_link_paths` you've declared. The checkers skip files git ignores, so generated or vendored paths in your `.gitignore` are not checked. The overlay guideline files are prose conventions for writer and reviewer agents, not checker config. If you introduce a project-specific rule that needs mechanical enforcement beyond the docstring-section machinery, add the corresponding setting to `pyproject.toml` directly (the `[tool.ruff]`, `[tool.mypy]`, or `[tool.pylint]` sections that `/lazy-python.install` bootstrapped).

**Other dispatchers can load canon and overlay too.** The plugin declares the canon references and the overlay paths per job role in its manifest, and a settings guideline list in a consuming plugin may name the canon by plugin key (for example `lazycortex-python:lazy-python.coding-guidelines`) next to a path such as `docs/guidelines/python/coding_guidelines.md`. A key and a path both resolve, so an expert job can read the same canon-then-overlay pair the writer agents read.

**Conflict resolution.** When the overlay repeats a rule from the canon with a different value, the overlay wins. When it adds a new rule not present in the canon, that rule applies in addition. There is no syntax for "delete a canon rule" — to neutralise a canon rule, override it with the exception you want to allow and document the reason in a comment. The one rule the overlay cannot touch at all is the coding canon's English-only source-language requirement — see "What's in this block" above. The `[tool.pcf] allowed_languages` key does not reopen it: it configures what the checker reports, and the canon stays English.

## Common adjustments

**Setting a base test class.** In `docs/guidelines/python/testing_guidelines.md`, add a section that names the base class to inherit from for each test type your project uses (unit tests, integration tests, async tests). If your project has specialized base classes for different categories of production class (entities, data sets, plain classes), map each category to its base class here. The test-writer agent reads this on every dispatch and substitutes the real class name where the canon uses `<YourBaseTest>`; for a category the overlay does not map, it keeps the placeholder and states that no mapping exists.

**Declaring aggregate test file patterns.** In `docs/guidelines/python/testing_guidelines.md`, add a section describing any aggregate test files that validate many sibling classes at once. When declared, the test-writer agent skips individual test files for the covered classes rather than generating per-class files that would duplicate coverage.

**Declaring a log-level suppression helper.** In `docs/guidelines/python/testing_guidelines.md`, name the context manager your project exposes for suppressing expected warning or error logs during tests (e.g. `with_log_level`). The test-writer agent uses this helper in fixture and setup code rather than leaving the generic placeholder. If your project has no such helper, declare the equivalent mechanism there instead.

**Declaring the test-generator import path.** If your project has a `gen` package of test generators, state its import path in `docs/guidelines/python/testing_guidelines.md`; the canon tells the test-writer to import generators from it, and only the overlay knows where it lives.

**Registering an extra class-docstring section.** In `pyproject.toml`, add a `[[tool.pcf.extra_docstring_sections]]` table with `name`, `style` (`"bulleted"`, `"definition"`, or `"plain"`), and an `after` / `before` order anchor naming a built-in section or a previously declared entry (an unresolved anchor appends the section at the end of the order). Set `ref_exempt = true` if the section's body carries `# ref:` lines. Then describe the section's content rules — what belongs in it and how to phrase it — in `docs/guidelines/python/documenting_guidelines.md`. The docstring-writer agent reads both before writing the section and will never invent it in a project that hasn't registered it.

**Declaring the private-attribute escape hatch.** If your project has classes where private fields or `@property` methods should legitimately appear in `Attributes:`, add the marker attribute name(s) to `pyproject.toml` `[tool.pcf] d2_exempt_marker_attrs`. A class is exempt when it declares one of the listed attribute names. To allow specific private labels in every class's `Attributes` section instead, list them in `[tool.pcf] d2_exempt_attr_names`. Document the convention (which marker names exist and what they signal) in `docs/guidelines/python/documenting_guidelines.md`.

**Tightening the copyright header.** In `docs/guidelines/python/coding_guidelines.md`, replace the canonical placeholder header with your project's exact copyright line, license identifier, and any required SPDX header. The test-writer and the bug-hunter read this file, so test files they write follow your header, and the code-reviewer judges files against it. The docstring-writer edits only docstrings and does not read this file.

**Adding a project-specific naming rule.** Add a named section to the relevant overlay file. The heading structure does not need to match the canon, because the agents above read the whole file and merge the rules. A heading that matches the canon's, or an `<!-- overrides: … -->` marker, also lets an expert job deliver your section together with the canon section it changes.

**Adding a rule the checkers can't enforce.** If the convention is judgement-based rather than mechanical (a naming nuance, a structural placement rule, a phrasing convention), it belongs in the overlay prose, not in `pyproject.toml`. The code-reviewer agent picks it up as an overlay-specific clause on its next dispatch — no separate registration step.

**Scaffolding the stubs if they are missing.** If the `docs/guidelines/python/` files were never created — for example, you installed the plugin before Step 5 was added — re-run `/lazy-python.install`. The install wizard is idempotent; Step 5 skips any stub file that already exists and creates only the missing ones. It will not create a stub if all four are already present.

## Upgrading from the old overlay location

Earlier versions scaffolded the overlays directly under `docs/guidelines/` (`docs/guidelines/coding_guidelines.md` and so on). The overlays now live in `docs/guidelines/python/`, so a second language plugin can scaffold its own files without sharing a name with Python. The writer agents, the rules, `/lazy-python.audit` and the `chk-py review` overlay layer read only the new folder, so an overlay left at the old path is invisible to them, and the next `/lazy-python.install` would scaffold empty stubs beside it.

The plugin ships migration steps for this (run by `/lazy-core.setup` after the install chain). Because the install chain has already scaffolded a stub at every new path by the time the migration runs, the step settles each of the four topics by what the two files hold:

- the new path is absent: the old overlay moves there (`moved`);
- the old overlay is only the stub and the new path exists: the old file is removed and the new one stays as it is (`removed-stub`);
- the new path holds only the stub and the old overlay carries real content: the old overlay replaces the stub (`replaced-stub`);
- real content at both paths: both stay in place and the topic reports `kept-both` with the pair, because it cannot tell which one you mean to keep. You merge them yourself and delete the one you do not need; `/lazy-python.audit` keeps reporting the pair until you do;
- the old file is absent: `absent`, nothing changes.

A file with real content is never overwritten. `docs/guidelines/domain-groups.md` and other language-neutral guides stay where they are.

A second step only reports. The moves change files, not text, so a reference to an old overlay path elsewhere in your project (in `.claude/CLAUDE.md`, rules, specs, `pyproject.toml`, code comments, or a guidelines index inside `docs/guidelines/`) keeps pointing at the old location. The step lists every tracked file that still names an old path, with line numbers and the old and new path of each reference, and edits nothing, because that text is yours. You update the references yourself.

## Where this fits

The overlay files are scaffolded by the `install-and-audit` block's `/lazy-python.install` Step 5. The same install run also lists a project venv kept inside the checkout among the paths that isolated job worktrees carry over (its Step 7.7), so `chk-py` and `tst-py` keep working inside a daemon job, and its Step 7.8 brings the project venv up to date; both belong to the install-and-audit block, not to the overlay. The canon they extend lives in the `discipline` block — the six reference guidelines (`coding-guidelines`, `documenting-guidelines`, `comment-guidelines`, `testing-guidelines`, `checking-guidelines`, `guidelines-index`) that writer and reviewer agents load before reading your overlay. The `agents` block is where the docstring-writer, test-writer, domain-writer, contract-writer, and code-reviewer agents live; their full dispatch discipline — including exactly how each one reads canon and overlay together — is described in that block's article. The `add-project-overlay` walkthrough covers the end-to-end flow: scaffold stubs, fill them in, and confirm the delta appears in the next writer-agent dispatch.
