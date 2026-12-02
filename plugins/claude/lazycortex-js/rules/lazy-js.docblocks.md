---
description: JavaScript documentation-block discipline — use the lazy-js.docblock-writer agent. Triggers on **/*.js, **/*.mjs, **/*.cjs.
paths:
  - "**/*.js"
  - "**/*.mjs"
  - "**/*.cjs"
---
# JavaScript documentation blocks (LLM-read)

Critical documentation-block reminders for any `.js` / `.mjs` / `.cjs` file. A documentation block is the JSDoc comment `/** … */` glued above a class, function, method, accessor, field or type definition: prose first, tags last. Read the full canon at `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.documenting-guidelines.md` before writing or editing any block; project-specific deltas live at `${CLAUDE_PROJECT_DIR}/docs/guidelines/js/documenting_guidelines.md` (overlay — read after canon, overrides on conflict). The comment side of the canon — the `Domain(...)`, `Contract:`, and marker-comment rules the clauses below lean on — lives in the sibling `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.comment-guidelines.md`.

## Top documentation-block rules

- **`/**` and `*/` each on their own line** — a block that would fit on one line is still three lines. The one single-line form is a bare type annotation, `/** @type {T} */`, which is not a documentation block.
- **The block is glued to its declaration** — no blank line between `*/` and the member; a function defined inside another function, and the `describe` / `test` callbacks of a test file, carry none.
- **Describe external behaviour only** in the Summary and Scope — no implementation details, no internal algorithms, no narration of "how it works", no call sequences, no `#private` or `_protected` names.
- **No inventories in Summary / Scope** — name the kind of answer, never walk through every measure, field or case the body handles; an existing inventory is compressed, not extended.
- **Types live in the tag's braces and nowhere else** — `@param {T} name - Description.`, `@returns {T} Description.`, `@throws {ErrorClass} If <condition>.` The description never restates the type. A type is code that `tsc` checks: never change it while editing prose.
- **Tags, not prose sections** — never `Args:` / `Returns:` / `Raises:` / `Attributes:`; never the aliases `@return`, `@arg`, `@exception`; never `@returns {void}`. A getter carries `@type` and no `@param` / `@returns`; a constructor has no `@returns`.
- **No field list in a class block** — every field is documented at its declaration, by a field comment or a field block.
- **Modifier tags are mandatory where they apply** — `@protected` on every `_name` member, `@override` on every overriding member, `@abstract` on a declaration subclasses implement.
- **Domain comments** (`Domain(...)` blocks): no code references (class / method / variable names); describe domain concepts only.
- **No LaTeX anywhere in JavaScript source** — documentation blocks and ALL comments alike (`Domain(...)`, `Contract:`, `Decision:`, plain `//` comments). Formulas are plain prose with backticked identifiers and unicode operators (e.g. "the effective factor is `1 - r`, with `r` in `[-1, 1]`").
- **Single backticks for inline code** in documentation blocks and Domain comments — never double backticks.
- **Special-comment preservation** — `TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `guard:`, `limit:`, `Decision:`, and `Domain(...)` comments must never be removed, reworded, or relocated when editing surrounding blocks, and none of them is written inside a block. Treat `TMP:`-marked code as non-existent and `TODO:`-marked code as already implemented when writing the Summary / Scope of a containing artifact; treat `limit:`-marked code as complete as written — never describe it as incomplete or in need of the named upgrade, and never carry the ceiling into the block; treat `Decision:`-marked code as settled as written — never carry the rationale into the block.

Full rules + per-kind schemas (Class / Method / Property / Field / Enum / Type Definition / Module), Zero-Tolerance Blockers, Preservation Rules, and the Pre-Return Self-Check: `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.documenting-guidelines.md`.

## Hard prohibitions

- **Never write documentation blocks manually — use the `lazy-js.docblock-writer` agent.** The agent enforces the full canon (section and tag ordering, Zero-Tolerance Blockers, the semantic Pre-Return Self-Check, special-comment handling, overlay merging with `${CLAUDE_PROJECT_DIR}/docs/guidelines/js/documenting_guidelines.md`) which is too long to load into this rule body. Writing blocks by hand from session-memory of the canon reliably violates at least one Self-Check clause; dispatch the agent and let it own the result.
- **Never silently strip or rewrite `TODO:` / `TMP:` / `DBG:` / `ref:` / `opt:` / `guard:` / `limit:` / `Decision:` / `Domain(...)` markers** while touching surrounding blocks — they are caller-visible invariants, not noise.
- **Never use double backticks for inline code** in documentation blocks, Domain comments, or any other JavaScript-file prose; the project's flavour is single-backtick only.
