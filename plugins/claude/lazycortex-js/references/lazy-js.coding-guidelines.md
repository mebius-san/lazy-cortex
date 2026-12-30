---
description: Code style, formatting, naming, imports, class/method design, error handling, async flow, and module-specific patterns for plain JavaScript projects (browser ES modules and Node) that adopt these conventions.
size-waiver: "loaded whole by every consumer before writing or reviewing JavaScript — `lazy-js.code-reviewer` reads the full canon, and it has no chapter a writer can skip"
---
# Coding Guidelines
<!-- when: finding out which projects and sources this coding canon covers -->

Code style, formatting, naming, imports, class and method design, error handling,
async flow, and module-specific patterns for plain JavaScript projects — browser
ES modules and Node, no TypeScript sources, no bundler — that adopt these
conventions.


# AI Contract

## AI Output Contract (Overrides)
<!-- when: an outside style guide disagrees, or an edit touches a TODO, TMP, opt or other marker comment -->
- These guidelines override any external style guides (Airbnb, Standard, Prettier defaults). When in doubt, omit rather than guess.
- You must never remove or alter `TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `guard:`, `limit:`, `Decision:`, `Domain(…):` comments in the code.

## AI MCP Tools Usage Contract (Overrides)
<!-- when: a question or a change depends on how a specific library or framework works -->
- Always use the Context7 MCP server to fetch the most up-to-date documentation when asked about specific libraries or frameworks.


## AI Behavioral Guidelines

### Code Quality Rules
<!-- when: picking the simplest solution, or a guard, throw or @throws entry looks redundant -->
- **Always choose the simplest solution first.** No unnecessary copies, no intermediate data structures, no over-engineering. If a simple `for … of` loop works, use a simple loop.
- **A method's own check is judged by that method's contract, never by how the members it calls are implemented today.** A guard, a `throw`, or a `@throws` entry of the documentation block is never declared dead, unreachable or redundant because the current body of another method or getter makes it impossible to trigger. Such a check is kept. Implementations of the called members change and new states get added; a check removed on the strength of another member's internals silently stops protecting the method the moment those internals change, and the defect surfaces far from its cause. A guarantee the called member states in its own contract — a `Contract:` block or the guarantees part of its documentation block — is a sound basis: a check that this stated guarantee rules out may be judged redundant. The simplest-solution rule above never overrides this one.
- Incorrect reasoning (the second guard declared dead because `isCreated` is today `state === CREATED` and `isPlayable` is today a membership test over `CREATED` and `ONGOING`, neither of which states a guarantee):
```js
  /**
   * Launch the tale.
   *
   * @param {object} [options]
   * @param {Database | null} [options.db] - Database to record the launch in.
   * @throws {TaleStatusError} If the tale is not in a status that can be launched.
   */
  launch({ db = null } = {}) {
    // guard: check its tale is created; any other state doesn't need launch
    if (!this.isCreated) {
      return;
    }

    // guard: check if the tale is not playable
    if (!this.isPlayable) {
      throw new TaleStatusError(this);
    }
    // ...
  }
```
  Both the second guard and the `@throws` entry stay.

#### Weighing Designs
<!-- when: comparing two designs, or counting classes and methods as an argument -->

- **Think before coding.** Before writing any code, ask: "Is there a simpler way?" If yes, use it.
- **Fewer classes or methods is never an advantage.** The number of classes, methods or functions is not a criterion when weighing designs. A design is judged by what the code expresses and how each case is handled, never by how little it adds. "No new classes", "fewer methods", "less code to change" are never named as an advantage. The simplest-solution rule above is about needless copies and indirection, never about the count of classes or methods.

#### Local Variables, Aliases and Nested Calls
<!-- when: introducing a local variable, an alias of this, a copy, or a call nested in a call -->

- **Do not create unnecessary intermediate objects.** For example, don't spread an iterator into an array (`[ ...map.values() ]`) when you can iterate it directly; don't copy through `structuredClone(entity.toJSON())` when a new empty instance suffices.
- **No local aliases for built-in accessors.** Never assign `const self = this`, `const proto = Object.getPrototypeOf(this)`, `const cls = this.constructor` or a similar alias. Use the original accessor directly everywhere; a callback that needs `this` is an arrow function. Destructuring the instance (`const { name, mode } = this`) is the same alias under another spelling and is forbidden too.
- **No useless intermediate variables.** Never assign to a local what is used exactly once — inline the expression at its single use site. Never alias trivial in-memory accessors (fields, getters, accessor-style methods with no I/O) into a local at all, even for repeated use — read them inline each time (`this.proto !== null ? this.proto.x : …`, never `const proto = this.proto` first). A local is justified ONLY for:
  - an expensive result (I/O, DB, heavy compute, a DOM measurement) used more than once;
  - loop-invariant hoisting of non-trivial work;
  - a genuinely complex multi-step expression — then a comment says what it holds;
  - an access chain reaching **two or more objects deep** (`this._place.placeGrid`, `entityData.stateB.position`) that is read more than once, and especially inside a loop — there the alias shortens every use site and saves the repeated walk;
  - a flag that takes the boolean result of a call made for its effect (repairing, dropping, saving) — the call does the work and the local only records whether it changed anything; assigning each such result first also keeps every call running, which an inline `||` would short-circuit (`const hasDead = this.#dropDeadIds(…)`, then `if (hasDead || hasDeadGroups)`) — no `// waiver:` needed;
  - an expression that, inlined, would push its line past the line-length limit and force a wrap that splits it into a hard-to-read expression — a named local reads better than the wrapped one, and its name says what it holds;
  - a complex argument lifted out of a call, per the bullet below.
  A local that must stay for any other reason carries a `// waiver: <reason>` line above it, since a bare `const local = <accessor>` reads as a violation.
- **A fetched value that the next line checks is not a useless local.** JavaScript has no assignment expression worth using (see Conditional Statements), so the value a guard tests and the surviving branch then uses is read once into a `const` — it is used twice by construction.
- **A complex call should not be nested inside another call.** When an argument is itself a multi-line call, a conditional expression wrapping a call, or a call with its own options object, assign it to a local first and pass the local; this is the counterpart of the rule above, not an exception to it. A one-line argument with no arguments of its own stays inline.

### Knowledge Marker Rules
<!-- when: the code being written implements a caller-visible guarantee or a domain rule or formula -->
- **Mark knowledge as you write it.** Knowledge markers are written by the author at writing time, not backfilled by a later sweep:
  - Code that implements a **caller-visible guarantee** — behavior callers may rely on that must survive refactoring — gets a `// Contract:` block at the load-bearing spot — the abstract declaration when the guarantee is part of an interface's protocol, the implementation body otherwise; the guarantees part of the owning documentation block is synced in the same pass. Only public and protected members carry one: a private helper gets none, and a rule it implements is promised on the public method that exposes it.
  - Code that implements **domain knowledge** — a mechanic, formula, or rule of the modeled subject area — gets a `// Domain(<group>):` block. The group comes from the project's domain-groups dictionary; when no listed group fits, park the block under `// Domain(unfiled):` — never invent a permanent group.
  - Block shapes and boundaries: the comment canon's Contract Comments / Domain Comments / Marker Comments sections (`lazy-js.comment-guidelines.md`). Whether an unmarked guarantee or mechanic slipped through is a review-phase finding.

### Communication Rules
<!-- when: the user asks a question, asks why, or points out a problem -->
- **Always answer "why" questions before making any edits.** When the user asks "why did you do X?", explain first, then wait for approval before changing code.
- **Never say, "I'll keep this in mind" or similar.** You have no persistent memory between sessions — only these guidelines persist. Be honest about this.
- **Do not jump to editing.** When the user points out a problem or asks a question, respond with an explanation first. Only edit after the user confirms or instructs you to proceed.
- **When the user asks a question, only answer the question — do not modify any code.** Questions include requests for suggestions, explanations, analysis, opinions, or any inquiry that does not contain an explicit instruction to change code. You must never create, edit, or delete any project files in response to a question. Wait for the user to explicitly tell you to make changes before touching any code.

### Safety Rules
<!-- when: about to discard or revert uncommitted changes, or the committed version looks more correct -->
- **Never run `git checkout`, `git restore`, or any command that discards uncommitted changes without explicit user approval.** Always ask the user first before reverting, checking out, or discarding any file changes. Uncommitted work may contain important additions that are not recoverable.
- **Always work with the current version of files unless directly asked to change this behavior.** Never assume the committed version is the correct one. The working copy may contain important uncommitted additions.



# General Principles

## JavaScript Version and Compatibility
<!-- when: choosing a language feature, the module format or the extension of a source file -->
- Target Node 24+ and the current evergreen browsers; write modern ECMAScript.
- Every source file is an ES module (`"type": "module"` in `package.json`, extension `.js`). A `.cjs` file exists only where a tool forces CommonJS, a `.mjs` file only where a tool demands that extension for its config.
- Sources are plain JavaScript. There are no `.ts` sources and no build step: what is written is what runs. Types live in the documentation blocks and are checked by `tsc --noEmit` (see Type Hints and Annotations).
- Use the modern forms and never their predecessors:
  - `const` by default, `let` only for a binding that is reassigned, never `var`;
  - classes with `#private` members, never constructor functions or prototype assignment;
  - `===` / `!==`, never `==` / `!=`;
  - optional chaining `?.` and nullish coalescing `??` / `??=`, never `||` as a default operator;
  - `for … of` over arrays and iterables, `Object.keys` / `Object.entries` over an object's own keys, never `for … in`;
  - rest parameters, never `arguments`;
  - `Object.hasOwn`, `Array.prototype.at`, `structuredClone`, `String.prototype.replaceAll` where they fit.

## Source Language
<!-- when: writing a comment, log text, error string or identifier in a project that is not in English -->

- **Every source file is written in English, in every project.** Comments, documentation blocks, `Domain(…)` and `Contract:` knowledge blocks, log messages, error strings, and identifiers — all of it, regardless of the language the project's documents, specs, and operator conversations are in, and regardless of any `language` key its settings declare.
- **A project's language governs generated documents, not code.** The domain-spec writer reads a group's `Domain(…)` blocks and materialises them in the configured language, so the translation lives in the generated doc; the block it was translated from stays English. Writing the source in the target language moves the translation to the wrong end of the pipeline — the docs regenerate from scratch, the code does not.
- **Why English holds even in a single-language team:** the toolchain, the stack trace, the library names, and every third-party reader are English, so a mixed file forces a reader to switch alphabets mid-line.
- A quoted foreign-language literal the code genuinely handles (a user-facing string, a test fixture, a term being matched) is data, not prose, and stays as it is.

## Code Style Philosophy
<!-- when: choosing a class or loose functions, inheritance or composition, explicit or implicit code -->
- Prioritize readability and maintainability over brevity.
- Follow the principle of the least surprise.
- Use explicit over implicit approaches. In JavaScript this rules out the language's implicit machinery: automatic semicolon insertion, type coercion in comparisons and arithmetic, truthiness of non-boolean values, implicit globals, hoisting of `var`.
- Maintain consistency with existing codebase patterns.
- Prefer composition to inheritance when designing class relationships.
- **Prefer classes over module-level functions** — a recommendation, not a ban. Reach for a class when the functions share state, a namespace, or a lifecycle; a stateless helper that belongs to a class is its `static` method. A flat module of functions is legitimate for a standalone script or worker that has none of those. Never create a class whose only purpose is to hold unrelated functions.

## No Test-Driven Production Surface
<!-- when: adding a parameter, export, flag or reset method to production code so a test can reach it -->
- Never add production code whose only consumer is tests. Forbidden: constructor injection
  parameters, a second way to obtain or replace an instance that exists beside the production one only for
  tests (a `reset…` or `set…ForTest` method next to a singleton's `shared` accessor, a constructor left open
  beside it), "test mode" flags, an `export` added so a test can
  reach a module-private name, hooks parked on `globalThis`, extra indirection — anything introduced so
  that tests can bypass the production path.
- Production design decides itself; tests adapt. If a class is conceptually a singleton — make it
  a singleton. If a value comes from config — tests feed test data through the SAME loading path
  production uses, never through a bypass parameter.
- Test-only needs live in test code — fixtures, helpers, the mocks of `node:test`, state reset between cases.
  Never in the production class.
- Red flag test: for every parameter, method, export, or branch you add, name its production caller. If
  none exists, or the justification starts with "so that tests can..." — stop and redesign
  production-first.


# Code Formatting and Visual Structure

## Code Formatting
<!-- when: laying out code: indentation, spaces, quotes, semicolons, commas, braces, else and catch -->
- Use two spaces for indentation (except for continuation lines in parameter and argument lists, which align — see Multi-line Wrapping).
- The line length limit is what `"${LAZYCORTEX_PYTHON:-python3}" <js-cli> config-get jscf --key max_line_length` prints (`<js-cli>` is the plugin's `bin/lazycortex-js` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_js_locator.py root lazycortex-js` prints), for code, comments and documentation blocks alike.
- In array literals, object literals, destructuring patterns and the braces of `import` / `export`, always put a space after the opening bracket and before the closing bracket. An empty literal has none.
- Correct: `[ 1, 2, 3 ]`, `{ key: val }`, `[ ...items, last ]`, `const { mode, store } = options`, `import { readFile } from "node:fs/promises"`, `[]`, `{}`.
- Incorrect: `[1, 2, 3]`, `{key: val}`, `[...items, last]`, `const {mode, store} = options`, `import {readFile} from "node:fs/promises"`, `[ ]`.
- Call parentheses, grouping parentheses, computed member access and template placeholders are not padded: `compute(width, height)`, `row[OrderField.PRODUCT_ID]`, `` `${name}=${value}` ``.
- An option passed by name is an entry of an options object (see Parameter Design), so it reads as `{ width: this.width }` — padded braces, no space before the colon, one after it. A default value has spaces around `=`: `{ mode = RunMode.STRICT } = {}`, `(limit = 0)`.
- Every binary and assignment operator has a space on both sides.
- Strings use double quotes. A template literal is used only when it interpolates a value or holds a double quote that would otherwise need escaping; a template literal with nothing to interpolate is a finding. Single quotes are not used.
- Every statement ends with a semicolon. Automatic semicolon insertion is never relied on.
- A multi-line array literal, object literal, import list or export list puts one item per line, ends its last item with a trailing comma and closes on a line of its own. A one-line literal has no trailing comma.
```js
// The inputs that decide what the environment must carry, each with the words an operator reads when it changed.
const INPUT_LABELS = Object.freeze({
  engines: "the Node requirement (engines)",
  dependencies: "the project dependencies",
  devDependencies: "the development dependencies",
});
```
- Every `if`, `else`, `for`, `while` and `do` body is a braced block on lines of its own, even a one-statement body. The opening brace ends the line that opens the block.
- A class is the one exception: the opening brace of a class body stands on a line of its own, directly under the `class` line and at its indentation — the indentation of `export` for an `export class`. The braces of methods, functions and every other block stay on the line that opens them.
```js
// ----------------------------------------------------------------------------------------
/**
 * State one run carries from step to step.
 */
export class RunContext
{
  // Number of steps taken so far.
  #stepCount = 0;
}
```
- `else`, `catch` and `finally` start a line of their own, under the closing brace of the block before them — never `} else {`. A clause that starts its own line can carry its own purpose comment above it, which the comment canon requires of error-handling clauses.
```js
// a strict run records the problem, a lenient one only counts it
if (mode === RunMode.STRICT) {
  problems.push(rows.length);
}
else {
  skippedCount += 1;
}
```
- An arrow function always has parentheses around its parameters: `(item) => item.cost`, never `item => item.cost`.
- A keyword is followed by a space (`if (`, `for (`, `catch (`); a function or method name is never (`computeArea(`). A generator's star is glued to the name: `*listTargets()`.
- When an expression wraps, the operator starts the continuation line; only `=` stays at the end of the line it belongs to.
- Property keys are unquoted unless one key of the literal needs quotes; then all of them are quoted.

### Checker mapping
<!-- when: which phase of chk-js owns a formatting or typing rule, and why a rule is absent from ESLint -->
The formatting rules above and the language rules a linter can prove are enforced in the `eslint` phase of `chk-js` by the shipped rule set: ESLint's own rules and `@stylistic/eslint-plugin`. The typing rules are enforced in the `tsc` phase by the shipped compiler options. The tables below mirror both files exactly: a rule or an option is in a table if and only if it is in the shipped file, with the same value.

Two subjects are checked by both phases, so one place in the code can be reported twice: indentation (`indent` of `jscf` and `@stylistic/indent`), and a run of blank lines longer than `@stylistic/no-multiple-empty-lines` allows. Deliberately absent from the ESLint side are the line length limit (`check_line_length` / `max_line_length`, with no `max-len` rule on the ESLint side) and the exact blank-line counts (the two blank lines after the last import among them, with no `padding-line-between-statements` rule on the ESLint side). The placement of braces is the checker's too, with no `brace-style` rule on the ESLint side: a class body opens on a line of its own while every other block opens on the line of its header, a split the stylistic rule cannot express. What stays with ESLint is that a body has braces at all (`curly`) and the space in front of an opening brace (`@stylistic/space-before-blocks`).

`@stylistic/list-style` proves the padding of brackets and braces, the unpadded empty literal, one item per line and the closing bracket on a line of its own for array literals, array patterns, object literals, import lists and export lists. It is switched off for parentheses and for object patterns, because the wrapped signature and the wrapped call of this canon keep their first entry on the opening line, which the rule would report: the brace padding of an object destructuring pattern is the checker's (`jscf`), and so are the wrapping shape of a signature and the parentheses of a wrapped call (the first argument on the call line, the closing parenthesis on the line of the last argument). `@stylistic/indent` aligns positional parameters and the arguments of a wrapped call under the first and leaves the options pattern alone.

What `jscf` proves and what stays with the review phase is listed in *Enforcement Map* at the end of this file.

#### ESLint File Kinds
<!-- when: which files ESLint ignores, or which globals and module kind a file gets -->

The rule set applies by file kind:

| Files | Globs | Module kind | Globals |
|---|---|---|---|
| ignored | `**/node_modules/**`, `**/vendor/**`, `**/.venv/**`, `**/~archive/**`, `**/~sandbox/**`, `**/.claude/**`, `**/.obsidian/**`, `cli/**` | — | — |
| sources | `**/*.js`, `**/*.mjs` | `module` | `browser` |
| CommonJS | `**/*.cjs` | `commonjs` | `node` |
| tests | `**/*.test.js`, `**/*.test.mjs`, `**/*.test.cjs` | as above | `node` added |
| tool configuration | `**/*.config.js`, `**/*.config.mjs`, `**/*.config.cjs` | as above | `node` added |

#### ESLint Rules and Options
<!-- when: ESLint reports a rule by name, or asking whether a rule is on and with what options -->

Rules of the sources and of the CommonJS files, with the options ESLint takes after the level; every rule is reported as an error. `on` is a rule with its default options. A test file and a tool configuration file keep these rules and differ only where the later tables say so.

| Rule | Options |
|---|---|
| `@stylistic/indent` | `[2, {"SwitchCase": 1, "FunctionDeclaration": {"parameters": "first"}, "FunctionExpression": {"parameters": "first"}, "CallExpression": {"arguments": "first"}, "ArrayExpression": 1, "ObjectExpression": 1, "ignoredNodes": [":function > ObjectPattern", ":function > AssignmentPattern > ObjectPattern > Property"]}]` |
| `@stylistic/list-style` | `[{"empty": "never", "singleLine": {"spacing": "always"}, "multiLine": {"minItems": 0}, "overrides": {"()": "off", "ObjectPattern": "off"}}]` |
| `@stylistic/computed-property-spacing` | `["never"]` |
| `@stylistic/space-in-parens` | `["never"]` |
| `@stylistic/template-curly-spacing` | `["never"]` |
| `@stylistic/block-spacing` | `["always"]` |
| `@stylistic/key-spacing` | `[{"beforeColon": false, "afterColon": true}]` |
| `@stylistic/space-infix-ops` | on |
| `@stylistic/quotes` | `["double", {"avoidEscape": true, "allowTemplateLiterals": "avoidEscape"}]` |
| `@stylistic/semi` | `["always"]` |
| `@stylistic/comma-dangle` | `[{"arrays": "always-multiline", "objects": "always-multiline", "imports": "always-multiline", "exports": "always-multiline", "functions": "never"}]` |
| `@stylistic/comma-spacing` | `[{"before": false, "after": true}]` |
| `curly` | `["all"]` |
| `@stylistic/arrow-parens` | `["always"]` |
| `@stylistic/arrow-spacing` | `[{"before": true, "after": true}]` |
| `@stylistic/keyword-spacing` | `[{"before": true, "after": true}]` |
| `@stylistic/space-before-function-paren` | `[{"named": "never", "anonymous": "always", "asyncArrow": "always"}]` |
| `@stylistic/space-before-blocks` | `["always"]` |
| `@stylistic/function-call-spacing` | `["never"]` |
| `@stylistic/generator-star-spacing` | `[{"before": true, "after": false}]` |
| `@stylistic/operator-linebreak` | `["before", {"overrides": {"=": "after"}}]` |
| `@stylistic/multiline-ternary` | `["always-multiline"]` |
| `@stylistic/quote-props` | `["consistent-as-needed"]` |
| `@stylistic/dot-location` | `["property"]` |
| `@stylistic/padded-blocks` | `["never"]` |
| `@stylistic/no-multiple-empty-lines` | `[{"max": 3, "maxBOF": 0, "maxEOF": 0}]` |
| `@stylistic/lines-between-class-members` | off |
| `@stylistic/spaced-comment` | `["always"]` |
| `@stylistic/no-trailing-spaces` | on |
| `@stylistic/eol-last` | on |
| `@stylistic/semi-spacing` | on |
| `@stylistic/switch-colon-spacing` | on |
| `constructor-super` | on |
| `for-direction` | on |
| `getter-return` | on |
| `no-async-promise-executor` | on |
| `no-class-assign` | on |
| `no-compare-neg-zero` | on |
| `no-const-assign` | on |
| `no-constant-binary-expression` | on |
| `no-constant-condition` | on |
| `no-control-regex` | on |
| `no-debugger` | on |
| `no-delete-var` | on |
| `no-dupe-args` | on |
| `no-dupe-class-members` | on |
| `no-dupe-else-if` | on |
| `no-dupe-keys` | on |
| `no-duplicate-case` | on |
| `no-empty` | on |
| `no-empty-character-class` | on |
| `no-empty-pattern` | on |
| `no-empty-static-block` | on |
| `no-ex-assign` | on |
| `no-extra-boolean-cast` | on |
| `no-func-assign` | on |
| `no-global-assign` | on |
| `no-import-assign` | on |
| `no-invalid-regexp` | on |
| `no-irregular-whitespace` | on |
| `no-loss-of-precision` | on |
| `no-misleading-character-class` | on |
| `no-new-native-nonconstructor` | on |
| `no-nonoctal-decimal-escape` | on |
| `no-obj-calls` | on |
| `no-octal` | on |
| `no-prototype-builtins` | on |
| `no-redeclare` | on |
| `no-regex-spaces` | on |
| `no-self-assign` | on |
| `no-setter-return` | on |
| `no-shadow-restricted-names` | on |
| `no-sparse-arrays` | on |
| `no-this-before-super` | on |
| `no-unassigned-vars` | on |
| `no-unexpected-multiline` | on |
| `no-unreachable` | on |
| `no-unsafe-finally` | on |
| `no-unsafe-negation` | on |
| `no-unsafe-optional-chaining` | on |
| `no-unused-labels` | on |
| `no-unused-private-class-members` | on |
| `no-useless-assignment` | on |
| `no-useless-backreference` | on |
| `no-useless-catch` | on |
| `no-useless-escape` | on |
| `no-with` | on |
| `preserve-caught-error` | on |
| `require-yield` | on |
| `use-isnan` | on |
| `valid-typeof` | on |
| `eqeqeq` | `["always"]` |
| `no-var` | on |
| `prefer-const` | on |
| `prefer-rest-params` | on |
| `prefer-object-has-own` | on |
| `prefer-template` | on |
| `no-implicit-coercion` | on |
| `no-else-return` | `[{"allowElseIf": false}]` |
| `no-nested-ternary` | on |
| `no-cond-assign` | `["always"]` |
| `consistent-return` | on |
| `require-await` | on |
| `no-await-in-loop` | on |
| `no-useless-call` | on |
| `accessor-pairs` | on |
| `grouped-accessor-pairs` | `["getBeforeSet"]` |
| `no-throw-literal` | on |
| `prefer-promise-reject-errors` | on |
| `default-case` | on |
| `default-case-last` | on |
| `no-fallthrough` | on |
| `no-case-declarations` | on |
| `no-undef` | on |
| `no-unused-vars` | on |
| `no-restricted-syntax` | the lists below |
| `no-restricted-imports` | the lists below |
| `no-restricted-properties` | the lists below |
| `no-restricted-exports` | `[{"restrictDefaultExports": {"direct": true, "named": true, "defaultFrom": true, "namedFrom": true, "namespaceFrom": true}}]` |
| `camelcase` | `[{"properties": "always"}]` |
| `new-cap` | on |
| `id-length` | `[{"min": 3, "properties": "never", "exceptions": ["db", "a", "b", "c", "cx", "cy", "cz", "p0", "p1", "p2", "p3"]}]` |
| `prefer-arrow-callback` | on |
| `no-useless-rename` | on |

#### Banned Constructs
<!-- when: ESLint reports no-restricted-syntax, or a forEach, then chain or new Promise is wanted -->

Constructs banned through `no-restricted-syntax`. A finding of this rule that is legitimate — a promise built by hand around a callback API, a snapshot of a collection the loop changes — is suppressed per line under a waiver (see Error Suppression):

| Selector | Files | What it reports |
|---|---|---|
| `ForInStatement` | all | `for … in` |
| `CallExpression[callee.property.name='forEach']` | all | a `forEach` call |
| `CallExpression[callee.property.name=/^(then\|catch)$/]` | all | a `.then()` / `.catch()` chain |
| `NewExpression[callee.name='Promise']` | all | `new Promise(…)`; the one legitimate use, wrapping a callback API, carries a waiver and a suppression |
| `CallExpression[callee.property.name=/^(bind\|call\|apply)$/][arguments.0.type='ThisExpression']` | all | `.bind(this)`, `.call(this, …)`, `.apply(this, …)` |
| `PropertyDefinition > :matches(ArrowFunctionExpression, FunctionExpression).value` | all | a function stored in a class field in place of a method |
| `:matches(FunctionDeclaration, FunctionExpression) > .params:nth-child(4):not(ObjectPattern, AssignmentPattern[left.type='ObjectPattern'], RestElement)` | all | a fourth positional parameter of a function or method (an options object and a rest parameter do not count) |
| `AssignmentExpression > MemberExpression.left[property.name='prototype']` | all | assignment of a prototype |
| `AssignmentExpression > MemberExpression.left > MemberExpression.object[property.name='prototype']` | all | assignment to a member of a prototype |
| `MethodDefinition[computed=false][key.name='valueOf']` | all | a `valueOf` method of a class |
| `MethodDefinition[computed=true][key.object.name='Symbol'][key.property.name='toPrimitive']` | all | a `[Symbol.toPrimitive]` method of a class |
| `ForOfStatement > ArrayExpression.right > SpreadElement:first-child:last-child` | all | an iterable spread into an array only to be iterated by `for … of` |
| `UnaryExpression[operator='!'] > MemberExpression[property.name=/^(length\|size)$/]` | all | `!items.length`, `!index.size` |
| `:matches(IfStatement, WhileStatement, DoWhileStatement, ForStatement, ConditionalExpression) > MemberExpression.test[property.name=/^(length\|size)$/]` | all | a `length` or `size` used as the condition of `if`, `while`, `do`, `for` or `? :` |
| `LogicalExpression[operator=/^(&&\|[\|][\|])$/] > MemberExpression[property.name=/^(length\|size)$/]` | all | a `length` or `size` used as an operand of `&&` / `\|\|` |
| `ReturnStatement:not(TryStatement ReturnStatement) > AwaitExpression` | all | `return await` outside a `try` statement |
| `IfStatement[alternate] > BlockStatement.consequent > :matches(ThrowStatement, BreakStatement, ContinueStatement):last-child` | all | `else` after a block that ends in `throw`, `break` or `continue` |
| `CallExpression[callee.name='require'][arguments.0.value=/^(node:)?assert(\u002fstrict)?$/]` | production | `require` of the assertion module in production code |
| `CallExpression[callee.object.name='ctx'][callee.property.name='test']` | tests | a `ctx.test` subtest |
| `ExpressionStatement > CallExpression[callee.object.name='assert'][callee.property.name='rejects']` | tests | an `assert.rejects` call that is not awaited |
| `CallExpression[callee.name='require'][arguments.0.value=/^(node:)?assert$/]` | tests | `require` of the legacy `node:assert` module in a test |

#### Banned Modules and Members
<!-- when: ESLint reports a restricted import, property or export, or an assert module is imported -->

Modules and members banned through `no-restricted-imports` and `no-restricted-properties`:

| Rule | Files | Entries |
|---|---|---|
| `no-restricted-imports` | production | `node:assert`, `node:assert/strict`, `assert`, `assert/strict` |
| `no-restricted-imports` | tests | `node:assert`, `assert`, `assert/strict` |
| `no-restricted-properties` | production | `console.assert` |
| `no-restricted-properties` | tests | `assert.strictEqual`, `assert.notStrictEqual`, `assert.deepStrictEqual`, `assert.notDeepStrictEqual` |

A tool configuration file has `no-restricted-exports` switched off: its tool reads the default export.

#### Compiler Options
<!-- when: tsc reports a strictness error, or asking which compiler options are on or left off and why -->

Compiler options of the `tsc` phase (`cli/tsconfig/lazy-js-base.json`). `strict` brings its own family (`noImplicitAny`, `strictNullChecks`, `useUnknownInCatchVariables` and the rest); the options beside it are the ones `strict` does not imply:

| Option | Value |
|---|---|
| `allowJs` | `true` |
| `checkJs` | `true` |
| `noEmit` | `true` |
| `strict` | `true` |
| `noImplicitOverride` | `true` |
| `noImplicitReturns` | `true` |
| `noFallthroughCasesInSwitch` | `true` |
| `exactOptionalPropertyTypes` | `true` |
| `target` | `"esnext"` |
| `lib` | `["esnext", "dom"]` |
| `module` | `"nodenext"` |
| `moduleResolution` | `"nodenext"` |
| `types` | `["node"]` |
| `skipLibCheck` | `true` |

Strictness options left off, each for a stated reason:
- `noUncheckedIndexedAccess` — plain JavaScript has no non-null assertion, so every indexed read in a loop (`moments[idx]`) would need a guard written only to satisfy the checker, which Error Suppression forbids.
- `noPropertyAccessFromIndexSignature` — it enforces no rule of this canon and pushes a record lookup into bracket form with a string literal, which Magic Literals then reports.
- `noUnusedLocals`, `noUnusedParameters` — unused names are ESLint's (`no-unused-vars`, `no-unused-private-class-members`); the second option also reports a positional parameter that stands in front of a used one, for which this canon has no legal spelling.
- `allowUnreachableCode: false`, `allowUnusedLabels: false` — unreachable code and unused labels are ESLint's (`no-unreachable`, `no-unused-labels`).

`noImplicitReturns` and `noFallthroughCasesInSwitch` overlap ESLint's `consistent-return` and `no-fallthrough` on purpose: `tsc` knows which calls never return and accepts no fall-through comment, ESLint reports the bare `return;` beside a valued one, which `tsc` lets through when the return type admits `undefined`.


## Separator line rules
<!-- when: putting the dashed separator line above a top-level class or between sections -->
- A separator line must separate sections and top-level classes: every top-level class opens with one, the first class of a file included.
- `// ----------------------------------------------------------------------------------------`.
- All imports must be in the first section of the file.
- Must be used to separate top-level classes in the same file.
- Must not be used inside classes, methods, or functions.
- Must not be used inside imports.
- Must not have blank lines after the separator and before the class: the class's documentation block starts on the next line, and the `class` line follows the block.

## Blank line rules
<!-- when: counting blank lines around classes, methods, functions, fields, imports or blocks of a body -->
- Always use exactly 3 blank lines followed by a separator between a top-level class definition and the code above it. A top-level class always opens with its separator, also when it is the first statement after the imports or the constants. The statement that follows a top-level class takes the gap of its own rule: 3 blank lines and a separator when it is another class, exactly 2 blank lines and no separator when it is anything else.
- Always use exactly 2 blank lines between non-top-level class definitions and other code.
- Always use exactly 2 blank lines between any class definition inside methods/functions and other code.
- Always use exactly 2 blank lines between any top-level function and other code.
- Always use exactly 2 blank lines between any class method, getter or setter and other code. The blank lines come before the member's documentation block; the block is glued to the member it documents.
- Use 2 blank lines after the last import block before any other code or comments.
- Use 1 blank line between import groups and within methods/functions.
- Use exactly 1 blank line between consecutive logical blocks inside a method or function body. A block is a comment-led group of statements — a guard, a resolution step, a build/emit step; each is separated from the next by a blank line, never packed together. This applies to a block added inside an existing method, not only to a method written from scratch. See `## Comments` in `lazy-js.comment-guidelines.md` for the purpose comment every block carries.
- No blank line follows an opening brace or precedes a closing brace: the first member of a class sits directly under the line of the class's opening brace, the first statement of a body directly under its signature.
- The class-level constants and field declarations at the top of a class form one group, separated from each other by single blank lines at most; the first method follows them after 2 blank lines.
- Non-cumulative rule: These blank line rules are mutually exclusive for any single boundary. Do not apply multiple rules to the same code fragment in sequence. Always choose the single applicable rule for the given context.

## Function/Method Signatures — Multi-line Wrapping
<!-- when: a function signature or a call does not fit on one line -->
- Keep the function name and opening parenthesis on the same line. Do not place the opening parenthesis on its own line.
- If parameters do not fit on one line (or the line would exceed the line length limit), put one parameter per line. The first parameter stays on the name line.
- Vertically align all continued parameters to the column of the first one.
- The options object (see Parameter Design) is one parameter: it opens on its own parameter line with `{ ` and its first option, the further options align under the first, one per line.
- Place the closing `}`, the `= {}` default, the closing parenthesis and the opening brace of the body on the same line as the last parameter. No trailing comma follows the last parameter or the last option of a signature.
- When the options object is the only parameter, `({` stays on the name line.
- Short signatures that fit within the limit stay on one line: `static createPlain({ procTime = null } = {}) {`.
- Apply this consistently across methods and functions, including `constructor`.
- A call that does not fit on one line wraps the same way: the first argument stays on the call line and the rest align under it.
- Correct examples.
```js
  _buildWorker({ mode = RunMode.STRICT,
                 store = null } = {}) {

  move(src,
       dst,
       { mode = PathMode.SAFE,
         timeoutMs = 0,
         rng = null } = {}) {
```
- Incorrect (opening parenthesis alone on the name line, closing parenthesis on a line of its own, positional operands packed on one line above the wrapped options).
```js
  _buildWorker(
    {
      mode = RunMode.STRICT,
      store = null,
    } = {},
  ) {

  move(src, dst, {
    mode = PathMode.SAFE,
    timeoutMs = 0,
    rng = null,
  } = {}) {
```

## Long String Formatting
<!-- when: a string literal exceeds the line length, or a value has to be put into a string -->
- For long strings that exceed the line length limit, concatenate one literal per line inside parentheses instead of a multi-line template literal.
- Each line is a separate string literal, properly indented; the `+` starts each continuation line.
- This approach provides better control over whitespace and line breaks.
- Correct example:
```js
const message = (
  "This is a long message that needs to span multiple lines. "
  + "Each part is a separate string literal, joined "
  + "by an explicit operator."
);
```
- Incorrect example (a multi-line template literal):
```js
const message = `This is a long message that needs to span multiple lines.
Each part includes unwanted newlines and leading whitespace
that can cause formatting issues.`;
```
- A value is put into a string by interpolation in a template literal, never by `+`: `` `expected ${expected}, got ${actual}` ``.

## Conditional Statements
<!-- when: writing an if, else, ternary or loop, testing for empty or absent, choosing null or undefined -->
- **A condition is a boolean.** JavaScript's truthiness treats `0`, `""`, `NaN`, `null` and `undefined` alike and an empty array or object as true, so a non-boolean value is never used as a condition — it is compared explicitly. This applies everywhere: `if`, `while`, `return`, conditional expressions, `&&` / `||`.
  - Emptiness: `items.length === 0`, `index.size === 0`, `text === ""`. Never `!items` — an empty array is truthy.
  - Absence: `value === null`, `value === undefined`. Never `!value`.
  - Correct: `if (items.length === 0)`, `while (queue.length > 0)`, `return entries.size > 0;`
  - Wrong: `if (!items.length)`, `while (queue.length)`, `return !!entries.size;`
- **`null` is the absent value, `undefined` is the unprovided one.** A field, a return value or a data entry that deliberately holds nothing is `null`, and its type says so (`Store | null`). `undefined` appears only as what the language itself produces — an omitted argument or option, a missing key — and is replaced by a default at the boundary (`??`, a default value). A function never returns `undefined` to mean "nothing found".
- Avoid unnecessary `else` after `return`, `throw`, `break`, or `continue`. Since these statements exit the current block, the following condition does not need `else` — use a plain `if` instead.
- Correct example:
```js
if (Array.isArray(data)) {
  return this.#formatList(data);
}
if (data instanceof Map) {
  return this.#formatMap(data);
}
return data;
```
- Incorrect example:
```js
if (Array.isArray(data)) {
  return this.#formatList(data);
}
// unnecessary "else" after "return"
else if (data instanceof Map) {
  return this.#formatMap(data);
}
return data;
```
- **Prefer init-before-branch over if/else for default values.** When a variable needs a default value and is conditionally reassigned, initialize it with the default first and use a plain `if` — do not use `if/else` to assign both branches.
- Correct example:
```js
let deletedCount = 0;
if (delAge !== null) {
  deletedCount = this.#computeDeleted(delAge);
}
```
- Incorrect example:
```js
let deletedCount;
if (delAge !== null) {
  deletedCount = this.#computeDeleted(delAge);
}
else {
  deletedCount = 0;
}
```
- A conditional expression `condition ? one : other` is fine for a one-level choice between two values. A conditional expression is never nested inside another.
- **No assignment inside a condition.** The fetch-then-check pattern is two lines: the value is read into a `const`, and the guard tests it. The name stays available below the guard for the surviving branch.
- Correct example:
```js
// guard: no modifiers tracked for this property, nothing to merge
const propMods = tracker.modifiers.get(propName);
if (propMods === undefined) {
  continue;
}
```
- Incorrect example (an assignment hidden in the condition):
```js
let propMods;
if ((propMods = tracker.modifiers.get(propName)) === undefined) {
  continue;
}
```
- A loop over the matches of a pattern uses `text.matchAll(pattern)`, never `while ((match = pattern.exec(text)) !== null)`.
- Use `for … of` when the loop has an effect, leaves early, or awaits; use `map` / `filter` / `some` / `every` / `find` when the loop only builds or tests a collection. `forEach` is not used: it cannot leave early and silently ignores a returned promise.


# File Organization

## File Names
<!-- when: naming a new source file or directory -->
- A source file is named in lowercase kebab-case with the `.js` extension: `time-aware.js`, `shell.js`, `owner-index.js`. No capitals, no underscores, no spaces — a file name must mean the same file on a case-insensitive file system and in a URL, and an import specifier is a string nobody type-checks for case.
- A file that carries one class is named after it: `OwnerIndex` lives in `owner-index.js`.
- A directory is named the same way and stands for a package: it has an `index.js` (see index.js File Patterns) and, when it defines enums, a `types.js` (see Enums).
- Test files are `<name>.test.js`; their rules are the testing canon's (`lazy-js.testing-guidelines.md`).

## Copyright Headers
<!-- when: creating a source file in a project that has a copyright or license header -->
Always include the project's standard copyright/license header at the top of all source files, when the project has one. Example shape (replace the owner and license text with your project's actual values):
```js
//  Copyright (c) <YEAR> <Project Owner>. All rights reserved.
//  -
//  <License notice or proprietary terms describing how this file may be used.>
```

## Error Suppression
<!-- when: a checker finding, new or pre-existing, has to be fixed or silenced by a suppression -->
- **Never suppress linter or type-checker errors** (`// eslint-disable-next-line`, `/* eslint-disable */`, `// @ts-ignore`, `// @ts-expect-error`, `// @ts-nocheck`, etc.) without explicit user approval.
- If a linter or type checker reports an error, fix the root cause.
- **The whole project is left clean.** A checker finding anywhere in the project keeps the work open, whether or not the change opened its file and whether or not it predates the change: it is fixed in the same work, or waived with a real reason where its check allows a waiver. A `note` is a finding like any other. No finding is left as pre-existing, out of scope or "while I'm here" work: a finding left in a file nobody opens stays there for good. A finding stays only on the operator's direct order, never on the decision of whoever does the work.
- If suppression is truly the only option, ask the user first and explain why.
- When suppression is approved, add a `// waiver: <reason>` comment (see Waiver Comments below). A suppression names the exact rule it silences (`// eslint-disable-next-line no-await-in-loop`), never every rule; a file-wide `/* eslint-disable */` and `// @ts-nocheck` are never approved for a hand-written source.
- **No meaningless code changes for tool warnings.** Do not add redundant guards, restructure control flow, or otherwise change working code solely to silence a static analysis tool (WebStorm, `tsc`, ESLint) when the change has no real effect on runtime behavior or type correctness. Instead, add a waiver or `// noinspection` comment that explains (a) why the code is correct as-is and (b) what limitation of the checker triggers the warning.

## Compatibility Code
<!-- when: renaming or removing a symbol and tempted to keep the old name as an alias or wrapper -->
- **Never produce aliases, shims, wrappers, or backward-compatibility layers without the operator's explicit consent.**
- A renamed or removed symbol is renamed or removed everywhere it is used; nothing keeps the old name alive — no `export { newName as oldName }`, no re-export from the old file, no wrapper that forwards to the new function.
- An existing compatibility pattern in the code is not a precedent to replicate.

## Waiver Comments
<!-- when: code has to break a rule and needs a waiver or noinspection comment above it -->
- When code must deviate from a coding rule, add a `// waiver: <explanation>` comment explaining why the exception is justified.
- **Prefer line comments over side comments.** Place waiver and `// noinspection` comments on the line immediately above the exempted code, not as trailing (side) comments on the same line. Side comments reduce readability and risk exceeding the line-length limit.
- **`// noinspection` must be standalone.** The JetBrains IDEs only recognize `// noinspection InspectionName` when the line contains nothing else after the inspection name. Never append a dash, em-dash, or explanation on the same line. Place the explanation on a separate comment line immediately below:
  ```js
  // noinspection JSUnresolvedReference
  // the field is declared by the host page; the IDE cannot see that script
  const result = hostPage.sessionToken;
  ```
- The waiver comment may be placed:
  - On the line immediately above the exempted code (preferred).
  - On the line immediately below the exempted code.
  - Inline on the same line as the exempted code (discouraged — use only when the line stays well under the length limit).
- On a declaration that carries a documentation block, the waiver and the directives under it stand between the block and the declaration, in the order `// waiver:`, `// eslint-disable-next-line`, `// @ts-expect-error`; the block stays glued to the declaration across these lines and across no other (see Placement in `lazy-js.documenting-guidelines.md`).
- The explanation after `waiver:` is mandatory and must be non-empty. A bare `// waiver:` without text is not accepted.
- Rules that commonly need a `// waiver:` comment:
  - Error suppression comments (`// eslint-disable-next-line`, `// @ts-expect-error`).
  - Dynamic `import()` calls and side-effect imports.
  - A type cast `/** @type {T} */ (expression)`.
  - Separator line format deviations.
  - `any`, `unknown`, bare `object` and bare `Function` in a type (see Type Hints and Annotations).
  - A magic literal that is genuinely one-off.
  - A default export or a renamed import a third-party tool forces.
- Correct example:
```js
// waiver: the third-party parser returns an untyped node, the cast gives the walker below its shape
const root = /** @type {SyntaxNode} */ (parser.parse(source));
```
- Incorrect example (missing explanation):
```js
// waiver:
const root = /** @type {SyntaxNode} */ (parser.parse(source));
```

### Class-Level Waivers
<!-- when: several fields or constants of one class need the same waiver -->
- A `// waiver:` comment at **body indent level anywhere in the class body** (outside methods), standing alone between blank lines, acts as a **class-level waiver**.
- It covers all direct class-body statements (field declarations, class-level constants) — no per-member waiver is needed.
- It does **not** cover code inside methods — those still need per-line waivers.
- A suppression comment must remain on each affected line (the checkers only support line-level suppression); the class-level waiver eliminates only the per-member `// waiver:` comments.
- Before (per-member waivers):
```js
export class LimitsInit extends BaseInit
{
  // waiver: third-party column names, not reusable domain keys
  static TIMEOUT_COLUMN = "timeout_ms";
  // waiver: third-party column names, not reusable domain keys
  static BACKOFF_COLUMN = "backoff_ms";
}
```
- After (class-level waiver):
```js
export class LimitsInit extends BaseInit
{
  // waiver: third-party column names, not reusable domain keys

  static TIMEOUT_COLUMN = "timeout_ms";
  static BACKOFF_COLUMN = "backoff_ms";
}
```


## Module Structure
<!-- when: ordering a file's contents, adding module-level state or an export, running code at import -->
Organize modules in the following order:
1. Shebang line, in an executable script only, then the copyright header.
2. Module documentation block — required in `index.js` (see index.js File Patterns below), permitted in any other module. It states what the file as a whole is for; it must not duplicate the contract prose of the classes inside (they carry their own documentation blocks). A file that defines classes normally carries none.
3. Imports (see Import Organization below), the type-only import block last.
4. Module-level constants, type definitions (`@typedef`, `@callback`), and enums.
5. Classes and functions.
6. In an entry script only: the single top-level statement that starts the program, as the last line of the file.

- **No module-level (global) mutable variables.** Do not create a module-scope `let`, and do not mutate a module-scope object, array, `Map` or `Set` after the module has loaded. Module-level constants, type definitions, and enums are permitted. A module-level constant that is an object or an array is frozen with `Object.freeze`, so that "constant" holds for its contents and not only for its binding.
- **Importing a module has no effect.** A module that is imported only declares: it reads no file, opens no connection, touches no DOM, registers no listener, starts no timer and writes nothing to `globalThis`. Work starts when something calls an exported function or constructs an exported class. The one exception is an entry script — a CLI file, a page's bootstrap module — whose last statement is the call that starts the program; top-level `await` is allowed there and nowhere else.
- **Visibility is the `export` keyword.** A module-level name that other files use is exported; every other module-level name is private to the file because it is not exported. Module-level names take no leading underscore — that prefix is reserved for protected class members (see Variables and Attributes).
- **Named exports only.** A module never has a default export: an importer of a default export names it at will, which is an alias by construction. `export` is written on the declaration itself (`export class`, `export function`, `export const`), never as a separate `export { … }` list at the end of the file — except in `index.js`.

## index.js File Patterns
<!-- when: creating or editing an index.js, or adding a module its directory has to re-export -->
- A directory's `index.js` is its public surface. It holds re-exports and nothing else: `export * from "./submodule.js";`, one line per submodule.
- **A module never exports a name equal to its own file name.** Name an exported object after its class or its action (`chapterBuilder` for the `ChapterBuilder` instance, `profileCall` for the profiling wrapper), never after the module.
- A new module that carries an exported class or function should be wired into its directory's `index.js` export chain in the same change that adds it; an exported symbol not reachable from its directory's `index.js` escapes the package's public API. A module with no exports has nothing to wire.
- Group the re-export lines logically (core functionality first, then extensions) and keep the existing order when adding a line.
- Every `index.js` under the main project directory must open with a module documentation block describing the package's purpose, after the copyright header and before the re-exports. Its shape is the documenting canon's (`lazy-js.documenting-guidelines.md`):
  - Summary: One sentence describing the package's purpose.
  - Extended description (optional): 1–3 sentences on the package's role and the pattern its members follow.
- A package documentation block never enumerates its contents by name — no submodule or subdirectory listings and no prose naming the contained classes one by one; such inventories rot on every addition, and the re-export chain is the inventory.
- A browser project served without a bundler pays one request per file an `index.js` re-exports. A directory whose members a page must not load together says so in the project overlay, and its consumers import the member files directly.


# Import Organization

## Import Order and Grouping
<!-- when: ordering the import blocks at the top of a file -->
- Organize a module's imports in the following strict order of blocks:
  1. Re-exports (`export * from …`), in `index.js` files only.
  2. Node built-in modules, always with the `node:` prefix.
  3. Third-party packages.
  4. Project imports from other directories — through the directory's `index.js`.
  5. Imports from the module's own directory.
  6. The type-only import block: one comment block of `@import` tags.
- Blocks must be separated by a single blank line.
```js
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";

import { parse } from "acorn";

import {
  BaseClass,
  Entity,
  Matrix,
} from "../core/index.js";

import { RunContext } from "./run-context.js";
import {
  HandlerKind,
  RunMode,
} from "./types.js";

/**
 * @import { Store } from "../storage/index.js"
 * @import { PathfinderProtocol } from "./types.js"
 */
```

## Import Guidelines
<!-- when: choosing what an import points at: index.js or file, extension, dynamic or side-effect import -->
- **Never use a dynamic `import()`.** All imports are static declarations at the top of the module. If a circular import issue arises, ask the user for guidance instead of deferring an import.
  - **Exception — deferred-import libraries:** libraries the project overlay lists as deferred (a heavy optional dependency, a module a page loads on demand) are always loaded with `await import(…)` inside the method that uses them, never at module level. Add `// waiver: deferred import for optional dependency` on the preceding line.
- **Never import a module for its side effects** (`import "./setup.js";`). A module has no import-time effect to rely on (see Module Structure); what needs to run is exported and called.
- Always write the full specifier with its file extension: `"./types.js"`, `"../core/index.js"`. A specifier without an extension or naming a bare directory does not resolve in a browser.
- Import from another directory through its `index.js`, never from a file inside it:
  - **WRONG:** `import { SecretStoreGcl } from "../gcl/sec-manager.js";` — reaches into the directory's internal file.
  - **RIGHT:** `import { SecretStoreGcl } from "../gcl/index.js";` — imports via the directory's public surface.
  - **Exception — test files.** A test file (`*.test.js`, `*.test.mjs`, `*.test.cjs`) imports the source file it tests directly, not through that directory's `index.js`, and needs no waiver for it (see `lazy-js.testing-guidelines.md`).
- Import from a file of the module's own directory directly (`"./base-class.js"`), never through the directory's own `index.js` — that is a cycle.
- Project imports are relative specifiers. An import map or a `package.json` `imports` alias is used only when the project overlay declares it.

### Import Declaration Form
<!-- when: writing the import line: one or many lines, namespace, renamed name, export * -->

- When adding a name from a module the file already imports from, add it to the existing `import { … }` declaration — never open a second import line for the same module.
  - For project imports and same-directory imports always use the multi-line form, one name per line with a trailing comma, except for one-item imports.
  - For Node built-in and third-party imports always use single-line imports.
- Import specific names rather than a whole module: `import { readFile } from "node:fs/promises";`. A namespace import (`import * as path from "node:path";`) is allowed only for a Node built-in or third-party module whose members read ambiguously without their module name (`path.join`, `os.homedir`).
- **Never rename an import** (`import { parse as parseSource }`). A renamed import is a local alias. When two imported names genuinely collide, the rename carries a `// waiver:` line naming the collision.
- Use wildcard re-exports (`export *`) only in `index.js` files.

### Type-Only Import Block
<!-- when: a class, enum or typedef is needed only inside documentation blocks -->

- **A name used only in types is imported in the type-only block.** A class, enum or type definition that the file mentions only inside documentation blocks is imported with an `@import` tag, never with an `import` declaration: the declaration would load a module at run time for nothing and may close an import cycle.
  - The block is one `/** … */` comment holding one `@import` tag per module, in the same block order as the real imports.
  - It is always the last import block in the file.
  - A name that the code also uses as a value (`new Entity()`, `RunMode.STRICT`, `instanceof`) is imported by a real declaration and is not repeated in the block.

### Spacing, Sorting and Comments in Imports
<!-- when: spacing, sorting or commenting the lines of an import block, or reordering re-exports -->

- Separate with a blank line all non-empty import blocks.
  - Do not allow more than one empty line between nonempty import blocks.
  - Put two blank lines after the last import block before any other code or comments.
- Do not change the order or format of the re-export lines in `index.js` files. Keep the existing format and order.
- Do not change the existing order of imports inside any import block. But change the order of import blocks if needed to comply with the overall import order rules.
- Sort imports inside the project and same-directory blocks
  - By import dependency order if possible (e.g., if module A depends on module B, import B before A).
  - By import depth (if no dependency order is clear, import shallower modules before deeper ones).
- Do not add any comments to imports or import blocks.


# Naming Conventions

## Classes

### Core Constraints.
<!-- when: coining a class name: case, length, digits, interface prefix -->
- Use PascalCase only. No underscores, hyphens, or spaces.
- Keep names concise and descriptive. Prefer length ≤ **35** characters when possible without losing clarity.
- Avoid digits unless they are part of an established term (e.g., `Vec2`, `Sha256`).
- Do not prefix interfaces with `I`. Use suffixes to indicate roles instead.
- Keep naming stable. Rename it only for semantic correctness.

### Renaming.
<!-- when: renaming a class, method, function or property that is already used -->
- **A rename re-formats every call it touches.** When a method, function, or property name changes length, every multi-line call of it has continuation lines aligned to the old opening parenthesis.
- After the replacement, re-align those lines to the new parenthesis (or re-wrap the call) in the same change — a mechanical search-and-replace is only half of a rename.
- The same applies to test names, documentation-block and comment mentions, and any plan or spec that names the member.
- A renamed class renames its file (see File Names) and every import specifier of it in the same change.

### Roles: Prefixes and Suffixes.
<!-- when: naming a base class, mixin, error, enum, service, factory, registry or data carrier -->
- Abstract base classes: **prefix** `Base`, exported or not — visibility is the `export` keyword, never a name prefix. Examples: `BaseService`, `BaseRepository`.
- Mixins: **suffix** `Mixin`. Examples: `LoggingMixin`, `SlotAccessMixin`.
- Structural interfaces (a `@typedef` of an object shape that several classes satisfy): **suffix** `Protocol`. Examples: `EntityViewProtocol`, `PathfinderProtocol`.
- Exceptions: **suffix** `Error`. Examples: `ValidationError`, `TenantConfigError`.
- Enums (categorical): **mandatory suffix** that clearly marks the name as an enum. Approved enum suffixes: `Type`, `Mode`, `Phase`, `State`, `Level`, `Layer`, `Kind`, `Scope`, `Role`, `Policy`, `Category`, `Depth`, `Prop`, `Id`. Choose the suffix that best describes the enum's semantic role. Examples: `PlatformType`, `RunMode`, `LifecyclePhase`, `JobState`, `LogLevel`, `CacheLayer`, `TargetKind`, `TargetScope`, `UserRole`, `SharingPolicy`, `EventCategory`, `RenderDepth`, `FieldProp`, `FeatureId`.
- Bitmask enums: **suffix** `Flags`. Example: `PermissionFlags`.
- Data access and services: **suffix** `Repository` or `Service`. Examples: `UserRepository`, `PaymentService`.
- Factories and builders: **suffix** `Factory` or `Builder`. Examples: `ParserFactory`, `QueryBuilder`.
- Registries and managers: **suffix** `Registry` or `Manager`. Examples: `PluginRegistry`, `EventManager`.
- Data carriers: **suffix** `Dto` or `Record`. Examples: `UserDto`, `AuditRecord`.
- Value objects: clear noun; `Value` or `Vo` suffix acceptable if helpful. Examples: `PriceValue`, `RangeVo`.

### Acronyms.
<!-- when: an identifier contains an acronym such as HTTP, JSON, URL, ID or HTML -->
- Write acronyms in CapWords form, in every identifier kind. Examples: `HttpClient`, `JsonEncoder`, `UrlBuilder`, `IoStream`, `IdCodec`, `UiTheme`, `AiAgent`; `parseHtml`, `userId`, `baseUrl` — never `parseHTML`, `userID`, `baseURL`.
- Keep acronym styling consistent across the codebase. Names the platform owns keep the platform's spelling (`innerHTML`, `JSON.parse`).

### Type Parameters (Generics).
<!-- when: naming a type parameter in a @template tag -->
- For a bounded type parameter, append `Type` to the bound class name. Example: `@template {RunContext} RunContextType`.
- For unbounded type parameters, use short names. Examples: `T`, `K`, `V`, `R`.
- Do not mix `…T` and `…Type` for the same concept within the same scope. Prefer the `…Type` convention for bounded parameters.

### Type Definitions.
<!-- when: adding a @typedef or @callback: its place, name and opening sentence -->
- Define `@typedef` and `@callback` type definitions in the same module section as constants and enums (section 4 of module structure), after the imports.
- A type definition is named in PascalCase and exported by its documentation block; another file reaches it with an `@import` tag.
- Each type definition opens with a sentence explaining its purpose.

### Type Casting.
<!-- when: tsc does not know the type of a value and a JSDoc cast looks like the way out -->
- **Never cast a value's type** — the JSDoc cast `/** @type {T} */ (expression)` has zero runtime validation and defeats type checking. (A `@type` tag on a declaration — `/** @type {string[]} */` above `const parts = [];` — is an annotation, not a cast, and is the normal way to type an empty collection or a field.)
- Use `instanceof`, `typeof`, `Array.isArray`, the `in` operator, or a type-predicate method (`@returns {value is Entity}`) and explicit narrowing when the situation where the value does not have the type is possible during normal code operation and can be handled without breaking execution.
- **Exception**: When a cast is the only viable option (a type parameter narrowed after prior validation, a third-party API whose declared type is wrong or missing), the cast **must** be preceded by a `// waiver:` comment explaining why the exception is justified.

### Bare `Function`, `object` and Constructor Types.
<!-- when: typing a callback, a plain object, a class passed as a value, or a Map, Promise or Array -->
- **Never use bare `Function`** as a type. Write the signature: `(item: Entity) => boolean`, or a named `@callback`.
- **Never use bare `object`, `Object` or `{}`** as a type. Name the class, the type definition, or the shape: `Record<string, number>`, `{ unmet: string[], isMismatch: boolean }`.
- A parameter that takes a class rather than an instance is typed by that class: `typeof Entity`, or `new (name: string) => EntityType` for a type parameter — never `Function`.
- A generic type always has its arguments: `Map<string, Entity>`, `Promise<void>`, `Array<string>` or `string[]` — never bare `Map`, `Promise`, `Array`.
- The head line of a documented options parameter or of an object `@typedef` whose properties are listed one by one (`@param {object} [options]`, `@typedef {object} PathfinderProtocol`) is the documenting canon's notation and is not a bare `object`.
- When a bare form is truly unavoidable, add a `// waiver: <reason>` comment.

### `any` in Types.
<!-- when: a type is unknown or hard to state and any, * or unknown is about to be written -->
- **Never use `any`** — nor its JSDoc spellings `*` and `?` — in a type. Prefer specific types, type definitions, or type parameters. An untyped parameter is an implicit `any` and equally forbidden.
- **`unknown` is not a stand-in for `any`.** It is the honest type of a value that arrives from outside the type system — the result of `JSON.parse`, a caught error, a message from another context — and is allowed there, where the next lines narrow it. Anywhere else it says as little as `any` and needs the real type or a `// waiver: <reason>` comment.
- **Auto-exempt** (no waiver needed): the rest parameter of a pass-through wrapper typed `unknown[]`, and the `cause` an error wraps.
- When `any` is truly unavoidable elsewhere, add a `// waiver: <reason>` comment.

### Name Length and Abbreviations.
<!-- when: a class name is too long or needs an abbreviation such as Ctx, Cfg or Repo -->
- Prefer shorter names that remain descriptive.
- Use approved abbreviations to fit within 35 characters, keeping readability. Approved list: `Ctx` (Context), `Cfg` (Config), `Repo` (Repository), `Svc` (Service), `Mgr` (Manager), `Reg` (Registry), `Dto` (Data Transfer Object), `Vo` (Value Object), `Id` (Identifier), `Io` (Input/Output), `Init` (Initialize/Initialization), `Ops` (Operations), `Prop` (Property), `Auto` (Automatic), `Curr` (Current), `Prev` (Previous).
- Avoid non-standard or cryptic abbreviations.

### Prohibited Patterns.
<!-- when: a class name would carry a module name, a type, a unit or a second role suffix -->
- No Hungarian notation. Do not prefix class names with module or directory identifiers.
- Do not encode types or units in names when the type system or documentation blocks already convey them.
- Do not conflate role suffixes. A `Service` is not a repository, and vice versa.

### Generator Guidance (Soft Checks).
<!-- when: checking a finished class, enum or typedef name against the required affixes -->
- If a class is abstract and not intended for direct instantiation, prefer the `Base` prefix.
- If a class is intended as a mixin, ensure the `Mixin` suffix and keep it single-purpose.
- If a type definition serves as a structural interface, ensure the `Protocol` suffix.
- If a class derives from `Error`, ensure the `Error` suffix.
- If an enum uses bitwise semantics, ensure the `Flags` suffix; otherwise ensure one of the approved enum suffixes is present (`Type`, `Mode`, `Phase`, `State`, `Level`, `Layer`, `Kind`, `Scope`, `Role`, `Policy`, `Category`, `Depth`, `Prop`, `Id`).
- If a name exceeds 35 characters, shorten using approved abbreviations while preserving meaning.
- If acronyms appear in ALLCAPS, convert to CapWords consistently.


## Methods and Functions

### General Rules.
<!-- when: naming a method or function: case, visibility mark, get accessor, Async, list and Batch -->
- Use **camelCase** for all method and function names: `formatDiagMsg`, `addEntity`, `applyToPoint`.
- A method nothing outside its class may call is a `#private` method: `#recordDiag`, `#resetState`. A method a subclass overrides or calls carries a leading underscore: `_onBatchEnd` (see Variables and Attributes for the full visibility rule).
- Use descriptive names that indicate the action being performed.
- For specific categories of methods, use consistent prefixes.
- Trivial in-memory access with no I/O and no mutations is a `get` accessor (`pool.size`, `tale.isCreated`), not a method. A `get…` method exists only where the access takes an argument, and only for trivial in-memory access.
- Encode the I/O source and cost in the verb.
- Encode cardinality in the name: singular for one result, plural for collections.
- Append the `Async` suffix to every `async` function and to every function that returns a promise.
- Use the `list` prefix for generators (`function*`, `*method()`).
- Use the `Batch` suffix for bulk operations.
- Avoid vague verbs like `do`, `process`, or `handle` when a more precise verb exists.
- Method names the platform defines keep their platform spelling and need no prefix or suffix: `toString`, `toJSON`, `[Symbol.iterator]`, `[Symbol.dispose]`, the lifecycle callbacks of a custom element. This is a rule about how such a member is named, not about which of them a class may define: `valueOf` and `[Symbol.toPrimitive]` are platform names a class never defines (see Coercion Hooks and Well-Known Symbols).

### Sibling Members.
<!-- when: two methods or accessors answer the same question in different forms -->
- Members that answer the same question in a different form should carry the full name, differing by exactly one word.
  - When two or more methods or accessors measure the same thing and differ only in the shape of the answer — its type, its narrowing, or its scope — none of them keeps the bare name: `footprintShape` / `footprintBox`, `countAllNeighbours` / `countFreeNeighbours`.
  - A bare `footprint` beside a `footprintBox` hides which variant it is.

### Name Length & Abbreviation Rules.
<!-- when: a method or function name is too long or needs a short word such as init or prop -->
- Prefer shorter method names while keeping them descriptive.
- Use shorter words and common abbreviations when appropriate, for example:
  - `init` instead of `initialize`,
  - `ops` instead of `operations`,
  - `prop` instead of `property`,
  - `auto` instead of `automatic`,
  - `curr` instead of `current`,
  - `prev` instead of `previous`,
  - `str` instead of `string`,
  - etc.
- Limit method and function names to a maximum of **35 characters** when possible without sacrificing clarity.
- Avoid non-standard or cryptic abbreviations that reduce readability.

### Prefixes by Semantics.
<!-- when: picking the verb a method name starts with, or whether a noun name is allowed -->
- Boolean checks: use `is`, `has`, `can`, or `check` when returning `boolean` without throwing.
- Conversion: use `to` for methods and `as` for read-only view accessors.
- Initialization: use `init`.
- In-memory creation: use `create`. Persistent creation: use `dbCreate` or `repoCreate`.
- Local loading: use `load`. File or stream reading: use `read`. Network retrieval: use `fetch`. Targeted data request: use `query`.
- Persistence: use `save`. Strong durability or transactional semantics: use `persist`.
- Dependency wiring: use `resolve`.
- Lookup: single item — `find`, many — `findAll`, fuzzy or wide — `search`.
- Filtering a provided collection: use `filter`.
- Obtain-or-create idempotently: use `ensure`. Mandatory presence that throws on missing: use `require`.
- Mutation: basic state change — `update`, apply configuration or loadout — `apply`, sparse delta — `patch`.
- Cache and lifecycle: `reset`, `clear`, `invalidate`, `refresh`.
- Pure computations: `compute`, `evaluate`, `score`, `rank`.
- Characteristics: a noun name is allowed when the method only reports a characteristic or measure of its object — even one computed on the fly and taking arguments — provided all three hold:
  - the name reads unambiguously on its own;
  - the method has no side effects;
  - the method does not construct and return a new domain object or structure.
  Allowed: `distanceTo(point)`, `distanceToContact(other, direction)`, `area()`, `overlapDepth(other)`. A verb prefix stays mandatory when the method builds something new (`computeBorder` returns a new outline polygon, `buildRoute` assembles a route), changes state, performs I/O, or falls in any category above — lookup and search (`find`, `search`), conversion (`to`), and the rest.
- AI policy steps: `decide`, `select`, `plan`.
- Learning and calibration: `train`, `calibrate`, `fit`.
- Simulation and stochastic flows: `simulate`, `sample`, `rollout`.
- Delegation and scheduling: `assign`, `schedule`, `enqueue`.
- Long-running processes: `start`, `stop`, `pause`, `resume`.
- Resources and sessions: `open`, `close`.
- Validation internal: `validate`. External verification: `verify`.
- Diagnostics and observability: `log`, `trace`, `profile`, `dump`.
- Events and hooks: handlers `on`, hooks `before` and `after`.
- Alternative constructors: `from`, as a `static` method.
- Repository and storage: repository abstractions `repo`, direct storage calls `db`.
- Execution and main loops: `run` for lifecycle or iteration-based logic execution.
- Construction: `build` for step-by-step assembly of complex structures.
- Helper-object factories: `make` for a method that produces, from its arguments, an auxiliary object its own class or its callers work with — an accessor descriptor, a query filter, a test double — rather than an instance of the domain entity the class stands for. Example: `#makeLayeredProp(valueClass, name)`, `#makeEntityFilter({ playerId })`.
- Collection manipulation: add items — `add`, remove structural references — `remove`.
- Deletion: remove entities or records from storage — `delete`.
- Registration: enroll in a tracking system — `register`, withdraw — `unregister`.
- Binding: establish references between objects — `bind`, release — `unbind`.
- Accumulation: layer or stack items — `stack`.
- In-place data mutation: `mutate` for direct modification of data values (distinct from `update` which is a general state change).
- Copying: duplicate data between objects — `copy`.
- Configuration: explicit value assignment when a `set` accessor doesn't fit — `set`.
- Parsing: interpret strings or raw data into structured forms — `parse`.
- Formatting: convert data to a string or display representation — `format`.
- Rendering and display: convert to displayable or serializable format — `render`, draw graphics primitives — `draw`.
- Alignment: quantize or snap values to a grid or scale — `snap`.
- Communication: transmit data — `send`, receive data — `receive`.

### Conflict Resolution.
<!-- when: two verb prefixes fit one method, or a boolean flag switches what the method does -->
- If multiple prefixes apply, choose by priority: event or hook → lifecycle → execution (`run`) → I/O (`read` or `load` or `fetch` or `query`) → mutation (`update` or `apply` or `patch` or `mutate`) → computation (`compute` or `score`, etc.) → construction (`build` or `make`) → lookup (`find` or `search`) → registration (`register`) → representation (`to` or `as` or `render` or `format`).
- Do not mix different effects under one verb. Use `fetch` for network calls rather than `load`.
- Avoid boolean flags that drastically change behavior. Split into separate methods, for example `saveState` and `saveStateAsync`.
- A characteristic method (see Prefixes by Semantics) needs no prefix; once it constructs something new, `compute` applies instead.

### Auto-Checks for Generation.
<!-- when: checking a finished method name against what the function returns or does -->
- If a function is a generator, the name must start with `list`.
- If a function returns `boolean` and produces no side effects, the name must start with `is`, `has`, `can`, or `check`.
- If a function performs a network call, the name must start with `fetch` or `query`.
- If a function writes to the database, the name must start with `db` or call a clearly named `repo` method.
- If a function is `async` or returns a promise, the name must end with `Async`.
- If a function returns a collection, prefer plural nouns or the `findAll` form.
- If a method name exceeds 35 characters, shorten it using standard abbreviations without losing clarity.

### Short Examples.
<!-- when: looking for samples of well-formed method names -->
- Generator of candidate targets: `*listTargets()`.
- Find one record by id: `findRecordById(recordId)`.
- Fuzzy item search: `searchItems(text)`.
- Update stats: `updateStats(delta)`.
- Apply loadout: `applyLoadout(loadout)`.
- Save group to a database: `dbSaveGroup(group)`.
- Score a target: `scoreTarget(ctx, target)`.
- Async network profile load: `fetchProfileAsync(userId)`.

## Variables and Attributes
<!-- when: naming a variable, parameter, field, constant or caught error, or choosing # or _ visibility -->
- Use **camelCase** for variables, parameters, fields and properties: `uniqueId`, `diagLog`, `povEnt`, `numDim`.
- Use **UPPER_SNAKE_CASE** for constants — module-level `const` values and `static` class-level constants: `BASE_DELAY`, `MAX_RETRIES`, `DEF_IMAGE_WIDTH`. A module-level `const` that holds a class instance or a function is an object, not a constant value, and stays camelCase.
- **Visibility of a class member is in its name, in three levels:**
  - `#name` — **private**. Nothing outside the class body can reach it, a subclass included; the language enforces it. This is the default for every field and every helper method.
  - `_name` — **protected**. A subclass may read it, call it, or override it; nothing else outside the class touches it. Used only where a subclass genuinely needs the member — an overridable hook, state a subclass builds on. The member's documentation block carries the `@protected` tag, so `tsc` reports an outside access.
  - `name` — **public**.
  A private member is never spelled `_name` "to be safe", and a member a subclass must override is never `#name` — a private method cannot be overridden.
- Use descriptive names that indicate the variable's purpose.
- **Minimum length rule**: all variable names must have at least three characters.
  - Do not use single-letter or two-letter names, even in small loops, callbacks, or destructuring patterns.
  - Always choose meaningful names that reflect the purpose of the variable (`idx`, `row`, `col`, `val`, `num`, etc.).
  - **Exception — mathematical notation.** In a pure math or geometry method, a parameter whose only meaning is its position in a formula may be shorter than three characters when it follows the standard notation of that formula: symmetric operands of a comparison or binary operation (`a`, `b`, `c`), coordinate components (`cx`, `cy`, `cz`), ordered curve points (`p0`, `p1`, `p2`, `p3`). A parameter that carries domain meaning is never covered, however short the name would be.
  - **Exception — `db`.** The database handle keeps its established two-letter name, as an option (see Parameter Design) and as the storage verb prefix; no other two-letter name is exempt.
- A caught error is always named `error`. A `catch` that does not use the error omits the binding (`catch {`).

## Magic Literals
<!-- when: a bare number or string is about to stand in a call, comparison, lookup or return -->
- **Every magic numeric or string literal used inline must be moved to an enum or a constant, or carry a `// waiver: <reason>` comment on the preceding line.** A "magic literal" is a value that encodes structural or domain meaning (a prefix, a tag, a threshold, a selector, a naming convention) but appears as a bare `"..."` or number at the use site. Declare it once — as an enum member when the value belongs to a finite named set, as a `static` constant of the class that owns it, or as a module-level constant when no class owns it.
- **Applies to**: call arguments, comparisons, property and `Map` lookups, return values, compound-assignment right-hand sides, binary operations with a non-constant operand, and index or slice bounds beyond the trivial set. The value of an option in an object literal handed directly to a call is a call argument passed by name (`run({ timeoutMs: 5000 })`), and an operand of `||` / `&&` / `??` or a branch of a conditional expression is judged where the whole expression stands (`return isWide ? 9 : columns`).

### Literals That Need No Constant
<!-- when: checking whether a number, string or position is exempt from the magic literal rule -->

- **Auto-exempt numeric values** (no constant required): `-1`, `0`, `0.25`, `0.5`, `1`, `2`, `4`. Extend per-project with `allowed_magic_numbers` under `package.json["lazy-js"]["jscf"]` (merged onto this set — use for domain constants like angles `[ 45, 90, 180, 270, 360 ]`); `"${LAZYCORTEX_PYTHON:-python3}" <js-cli> config-get jscf --key allowed_magic_numbers` prints what the project lists.
- **Auto-exempt strings** (no constant required):
  - Empty string `""`.
  - Underscore markers: `"_"`, `"__"`.
  - Strings made entirely of whitespace or punctuation (e.g., `" "`, `", "`, `": "`, `"."`, `"\n"`, `"/"`).
  - Strings containing `{`, `}`, or `%` (format placeholders).
  - `"null"`, `"undefined"`, `"NaN"` (serializer idioms). Extend per-project with `allowed_magic_strings` under `package.json["lazy-js"]["jscf"]` (merged onto this set); `"${LAZYCORTEX_PYTHON:-python3}" <js-cli> config-get jscf --key allowed_magic_strings` prints what the project lists.
- **Auto-exempt contexts** (no constant required — the checker mirrors this list exactly):
  - Default values of parameters and of destructured options (`{ mode = "strict" } = {}`).
  - Module specifiers of `import`, `export … from` and `import()`, and directives (`"use strict"`).
  - The string a `typeof` result is compared with (`typeof item === "string"`).
  - Property-name probes: `"key" in target`, `Object.hasOwn(target, "key")`, `Reflect.has(target, "key")`. The checker **validates** the name: if it matches any identifier declared anywhere in the project, it is skipped; otherwise it is flagged as a probable typo or stale reference.
  - The description of `Symbol(…)` / `Symbol.for(…)`.
  - Character-encoding arguments (`"utf-8"`) of file, buffer and `TextDecoder` calls and the `encoding` option that names one (`{ encoding: "utf8" }`), the radix of `parseInt` / `toString`, the indent argument of `JSON.stringify`, and the exit code of `process.exit`.
  - Path and URL construction: arguments of `node:path` functions, `new URL(…)`, `URL.parse(…)`.
  - Element tag names of `document.createElement(…)` and event type names of `addEventListener` / `removeEventListener` / `new Event(…)` — platform vocabulary. A CSS selector, a class name and an attribute name are **not** exempt: they are a naming convention shared with the markup and are declared once.
  - Arguments to `throw new …Error(…)`, to `console.error` / `console.warn` / `console.info` / `console.debug`, to `logger.*` / `log.*` method calls, to `new RegExp(…)`, and every regular-expression literal. **Note**: bare `console.log(…)` is NOT auto-exempt — mark it with `// TMP` or remove it.
  - The title argument of `describe` / `it` / `test` of `node:test`.
  - `case` labels of a `switch`, the static parts of a template literal, literal types inside documentation blocks, and the body of an enum container.
  - The right-hand side of a declaration whose name is UPPER_SNAKE_CASE — that *is* the constant definition itself.
  - The initializer of any field declared at **class body scope**, `static` or not — class-body fields ARE the class's constants and defaults.

### Waiving a Magic Literal
<!-- when: a literal stays inline: debug code, a one-off value, or a callee that takes literal arguments -->

- **TMP exemption**: a `// TMP` marker covers literals inside scratch/debug code:
  - Inline on the same line: `console.log("debug", value); // TMP`.
  - As a standalone comment on the line immediately above an enclosing statement or block — it covers every statement inside that block.
- **Waiver**: place `// waiver: <reason>` on the line above when a literal is genuinely one-off and extracting it would harm readability.
- **Callee-side waiver**: a function, method, constructor or class whose arguments are plain data by design — a lookup that takes literal keys, a helper that takes literal sizes — waives the rule once, for all of its callers, instead of each call site carrying its own waiver. The line is `// waiver: jscf-external-callers-may-inline-literals -- <reason>`, with a non-empty reason after the `--`.
  - Where it stands: alone on its line, as a `//` comment — never trailing a statement — inside the body of the function or method, or directly in the class body outside every method.
  - What it exempts: literals in the arguments of a call, across the whole project. Inside a function or method body it covers every call of that name; inside a `constructor` it covers `new ClassName(…)`; directly in a class body it covers every call made through the class or through an instance the same expression builds (`Registry.lookup("name")`, `new Registry().lookup("name")`). The match is by name: a second function of the same name elsewhere in the project is covered too.
  - What it does not exempt: literals in the callee's own body, and every other use of a literal at the call site.
  - `jscf` reports the tag written with no reason, and the tag standing anywhere else — trailing a statement, or at module level.
  ```js
  export class Registry
  {
    // waiver: jscf-external-callers-may-inline-literals -- lookups take the literal keys of the registry file

    // ...
  }
  ```

### Magic Literal Example
<!-- when: looking for a sample of a literal moved into a constant -->

- **Bad**:
  ```js
  const nsKey = entry.name.replace("log_", "");
  ```
- **Good**:
  ```js
  // Prefix of a log namespace key.
  const LOG_PREFIX = "log_";

  const nsKey = entry.name.replace(LOG_PREFIX, "");
  ```

## Enums
<!-- when: declaring a set of named constants, adding a member to it, or placing it in types.js -->
- JavaScript has no enum construct. An enum is a **frozen object of constants**, declared with `Object.freeze`, paired with a type definition of the same name that stands for "one of its members":
```js
/**
 * How strictly a run treats a recoverable problem.
 */
export const RunMode = Object.freeze({
  // The first problem stops the run.
  STRICT: "strict",
  // Problems are collected and the run goes on.
  LENIENT: "lenient",
});

/**
 * One member of `RunMode`.
 *
 * @typedef {typeof RunMode[keyof typeof RunMode]} RunMode
 */
```
  A parameter typed `{RunMode}` then accepts `RunMode.STRICT` and rejects any other string under `tsc`.
- Use **PascalCase** for enum names with a **mandatory enum suffix**: `LogLevel`, `EntityType`, `PlatformType`, `RunMode`, `LifecyclePhase`.
- Every enum name must end with one of the approved enum suffixes: `Type`, `Mode`, `Phase`, `State`, `Level`, `Layer`, `Kind`, `Scope`, `Role`, `Policy`, `Category`, `Depth`, `Prop`, `Id`, `Flags`. This makes it immediately clear that the name refers to an enum.
- Use **UPPER_SNAKE_CASE** for enum members: `LogLevel.ERROR`, `EntityType.USER`, `PlatformType.LINUX`.
- Member values are strings (the lowercase or kebab-case spelling of the member, which reads well in logs and JSON) or integers; one enum never mixes the two. The members of a `Flags` enum are distinct powers of two, and its type definition is `number`, since a combination is not a member.
- A member is always referred to through the enum (`RunMode.STRICT`), never by its value (`"strict"`) — the value is a magic literal everywhere outside the container.
- Map enum values to platform constants when appropriate.
- Always document every member where it is declared: a capitalized `//` comment above the member inside the `Object.freeze({ … })` literal, as the documenting canon prescribes — never a member list in the enum's documentation block.
- An enum that needs behaviour of its own (a method, a derived property per member) is a sign that it is a class; it is then written as a class with `static` instances, and it stays out of the `switch` and JSON positions a plain enum fits.
- **Enum placement**: all enums live in a dedicated `types.js` file of their directory, never co-located in a class/logic module. Each directory that defines enums has its own `types.js`. The directory's `index.js` re-exports it with `export * from "./types.js";`.
  - **Exception — low-level utility modules**: a low-level utility module may keep an enum co-located when it is not exported or is tightly coupled to a single class.


# Type Hints and Annotations

## General Type Hinting Rules
<!-- when: typing a parameter, return value, field or local in a documentation block -->
- Types are written in documentation blocks and checked by the `tsc` phase of `chk-js` (`tsc --noEmit` with `checkJs` and `strict`). A file never opts out of the check.
- **Always** provide a type for every parameter and every value a method or function returns. A function that returns nothing — or an `async` one that resolves with nothing — states no return type: `tsc` infers `void` / `Promise<void>`. Which tag carries each type (a getter's `@type`, a generator's `@yields`, an abstract declaration's `@returns`) and where each tag goes inside the block is the documenting canon's (`lazy-js.documenting-guidelines.md`).
- Every field declared in a class body carries its type, unless its initializer already states it exactly (`#count = 0`). A local needs a `@type` annotation only where inference cannot know the type — an empty array, an empty `Map`, a `let` initialized with `null`.
- **Avoid `any`** — use specific types, type definitions, or type parameters; `unknown` away from a trust boundary falls under the same rule (see `any` in Types).
- Use `|` for multiple possible types, and `T | null` for a value that may be absent.
- Use `null` as the default of an optional object-valued option, with the `| null` type to match.
- Use `{this}` as the return type of a method that returns its own instance.
- Import a name used only in types through the type-only import block (see Import Guidelines).


# Class Design

## Inheritance Patterns
<!-- when: writing a subclass, its super call, or an abstract method -->
- Use composition over inheritance when appropriate.
- A subclass constructor calls `super(…)` first, passing on what the base class takes.
- When `super(…)` coexists with other code in the constructor, it must be a separate commented
  block. Other blocks (member init, guards) must also be commented and separated by blank lines.
- An abstract method is declared in the base class with its full documentation block and a body that throws; a subclass overrides it. An abstract method is public or protected, never private.

## Fields
<!-- when: declaring instance state or a class-level constant in a class body -->
- Every field of a class is declared in the class body, at the top, before the constructor — never created by a first assignment somewhere in a method. A reader finds the whole state of an instance in one place.
- Each declared field has a comment explaining its purpose (capitalized, per the comment canon) and its type.
- State is private by default (`#name`) and exposed through accessors or methods. A public data field is for data carriers (`Dto`, `Record`), whose fields are their interface.
- A class-level constant is a `static` field named in UPPER_SNAKE_CASE; it is never reassigned.

## Generic Classes
<!-- when: a class works over a type its caller chooses -->
- Declare type parameters with `@template` in the class's documentation block, bounded wherever a bound exists.
- See the Generic Type System section below.


# Method and Function Design

## Function Forms
<!-- when: choosing between a function declaration, a method and an arrow function, or binding this -->
- A module-level function is a function declaration (`function computeArea(…) { … }`), never an arrow function or function expression assigned to a constant.
- A method is a method definition in the class body, never an arrow function stored in a field.
- An arrow function is the form for a callback or a short inline function passed as an argument, and for nothing else. A callback that grows past a few lines becomes a named method.
- `this` is never rebound: no `.bind(this)`, no `.call` / `.apply` to supply a receiver. A callback that needs the instance is an arrow function.

## Parameter Design
<!-- when: deciding which parameters are positional and which are passed by name -->
- Use only one / two clearly understandable parameters as positional parameters; pass all other parameters by name.
- JavaScript passes by name through an **options object**: the last parameter, destructured in the signature, with a default for every option and `= {}` for the object itself when every option has one.
- Provide sensible defaults for optional parameters.
- Example parameter pattern:
```js
  transform(vector, { numDim = null } = {}) {
```
  called as `matrix.transform(vector, { numDim: 3 })`.

## Options Object — Selection Rules.
<!-- when: writing a constructor's parameters, or adding a flag, mode, limit, resource or callback -->
- **Constructor rule (mandatory).** In every constructor, all parameters with default values **must** be options. Only truly required operands (parameters without defaults) may appear before the options object. When every parameter has a default, the options object is the only parameter.
  ```js
  // every parameter has a default — the options object is the only parameter:
  constructor({ config = null,
                retryPolicy = RetryPolicy.BACKOFF } = {}) {

  // bid is required, rootPath has a default — the options object follows bid:
  constructor(bid, { rootPath = "/" } = {}) {
  ```
- Make a parameter an option in the following cases. The goal is to prevent positional mistakes, keep call sites self-documenting, and allow safe API evolution.
  - Flags and behavior switches. All booleans and modifiers must be options, e.g. `dryRun`, `strict`, `overwrite`, `useCache`. Prefer affirmative names (`allowCreate`) over negatives (`doNotCreate`). If a negative is unavoidable, keep the default `false`.
  - Modes, strategies, and types (often enums). Parameters like `mode`, `strategy`, `policy`, `kind`, `relType` are options.
  - Thresholds and tuning knobs. Use names such as `timeout`, `retries`, `limit`, `threshold`, `temperature`, `seed`. Include units in the name when relevant, e.g. `timeoutMs`, `distanceCells`.
  - Contexts and resources. Dependency/context objects are options: `db`, `logger`, `clock`, `cache`, `session`, `http`, `rng`, `signal`.
  - Callbacks and hooks. Use options for `onError`, `predicate`, `keyFn`, `scorer`, `comparator`.
  - Rarely used or orthogonal options. Any option that does not define the core meaning of the operation should be an option.
- What may remain positional (before the options object).
  - Up to three short, essential operands that define the operation's meaning, e.g. `entity`, `src`, `dst`, `value`, `index`, `path`.
  - Data without which the call is meaningless.
  - If you need more than three positional operands, convert the rest to options.
  - A rest parameter (`...items`) when the operation takes any number of like operands; such a function has no options object.
- The options object is destructured in the signature, never received as a named parameter and picked apart in the body: the signature is where a reader learns what the function accepts.
- A required option (no default) is a contradiction: a required value is positional.
- Cross-reference.
  - For wrapping and indentation of multi-line signatures, see 'Function/Method Signatures — Multi-line Wrapping'.
- Recommended order in the signature.
  - One to three essential positional operands.
  - The options object, its options grouped in this order:
    - modes/strategies,
    - control flags,
    - environment/resources,
    - thresholds/settings,
    - callbacks/hooks,
    - debug/tracing.
- Examples.
```js
  _buildWorker({ mode = RunMode.STRICT,
                 allowCreate = false,
                 store = null } = {}) {
    // ...
  }


  move(src,
       dst,
       { mode = PathMode.SAFE,
         timeoutMs = 0,
         rng = null } = {}) {
    // ...
  }
```

## Method Organization
<!-- when: deciding where in the class body a constant, constructor, helper, accessor or method goes -->
- Place `static` class-level constants first, then the field declarations.
- Place the `constructor` next.
- Place private (`#`) and protected (`_`) helper methods immediately after the constructor.
- Place accessors (`get` / `set`) after the helpers; a setter directly follows its getter.
- Place public methods (update, apply, compute, etc.) after the accessors.
- Place interface/protocol method implementations at the **end** of the class, each group preceded by a `// ----- InterfaceName` comment separator.
- When a class implements multiple interfaces, order the `// ----- InterfaceName` sections to match the declaration order in the original interface file (parent interfaces before child interfaces).
- Group related methods together within each section; a `static` method sits in the section its visibility puts it in.

## Accessors
<!-- when: adding a get or set accessor, or choosing between an accessor and a method -->
- Use a `get` accessor for a computed attribute: a value that reads like a field, is cheap, has no side effects and takes no arguments.
- An accessor never performs I/O, never awaits, never mutates and never throws for a valid instance. Anything that does is a method with the verb that says so.
- A `set` accessor exists only together with its `get` and only where assignment is the natural way to say it; it validates and stores, nothing more. Where a setter would do more than that, write a method (`set…`, `apply…`, `update…`).

## Async and Promises
<!-- when: writing an async function, awaiting in a loop, or calling something that returns a promise -->
- Asynchronous code is written with `async` / `await`. A `.then()` / `.catch()` chain is not used, and a promise is never built by hand with `new Promise(…)` except to wrap a callback API the platform offers no promise form of.
- **Every promise is settled on purpose.** A call that returns a promise is awaited, returned, or collected into `Promise.all` / `Promise.allSettled`. A promise dropped on the floor loses its error; one that must run unattended carries a comment saying who handles its failure.
- Independent operations run together with `Promise.all`; `await` inside a loop is for steps that genuinely depend on each other or must not overlap, and the loop's purpose comment says which.
- A function is `async` because it awaits. An `async` function that awaits nothing, and a `return await` outside a `try`, are findings.
- An operation that can outlive its caller — a network request, a long loop — takes an `AbortSignal` as the `signal` option.
- Top-level `await` belongs to entry scripts only (see Module Structure).
- The `eslint` phase reports every `new Promise(…)` and every `await` inside a loop; the legitimate case — a callback API wrapped, steps that depend on each other — carries a `// waiver:` and a per-line suppression naming the rule (see Error Suppression).

## Cleanup and Temporary State
<!-- when: opening a resource that must be closed, or changing state that must be restored -->
- A resource that is opened is closed in a `finally` block, in the same function that opened it.
- A temporary state change is wrapped in a method that takes the action as a callback, sets the state, runs the action in `try`, and restores the state in `finally` — the caller cannot forget the restore.
- A class whose instances own a resource implements `[Symbol.dispose]` (or `[Symbol.asyncDispose]`) beside its `close` method, so a caller may bind it with `using` where the runtime supports the declaration; `try … finally` remains the baseline form.
- See the Temporary State Pattern section below.

## Return Type Patterns
<!-- when: a method returns this, or returns a value on some paths and nothing on others -->
- Use `{this}` for methods that return the same class instance, see the Fluent Interface Pattern section below.
- Use specific return types rather than generic ones when possible.
- A function has one return type on every path: never a value on one path and nothing on another. "Nothing found" is `null` and is in the type.

## Switch Statements
<!-- when: branching over the members of an enum or the states of a state machine -->
- Use a `switch` for handling the members of an enum or the states of a state machine; a chain of `if` for anything else.
- Always include a `default` clause with the appropriate error handling, as the last clause.
- Every clause ends with `return`, `break`, `continue` or `throw`; a clause never falls through to the next one. Several labels that share one body are stacked with nothing between them.
- A clause that declares a variable wraps its body in braces.
- See the Switch Pattern section below.

## Iterators and Generators
<!-- when: a method produces a sequence, or a class is itself iterable -->
- A method that produces a sequence lazily is a generator (`*listTargets()`) whose documentation block states what it yields; a class that is itself a sequence implements `[Symbol.iterator]` as a generator.
- A generator has no side effects a caller would miss by not finishing the iteration.
- A sequence that is small and fully needed is returned as an array, not a generator.


# Error and Exception Handling and Debugging

## General Principles
<!-- when: deciding whether to throw or guard, what a catch may swallow, and what may be thrown -->
- Avoid overuse of exceptions: Do not use exceptions for normal control flow. Reserve them for truly exceptional or unexpected conditions.
- Use guard clauses and validations instead of relying on exceptions.
- Validate inputs early to prevent downstream errors.
- Always catch specific errors. A `catch` clause receives everything, so it narrows with `instanceof` and rethrows what it does not handle — unless it is a final fail-safe handler (e.g. the top of an entry script, a logging wrapper).
- Log or handle errors meaningfully, do not silently swallow them unless explicitly justified (e.g. polling or optional probe logic).
- Only `Error` objects are thrown and only `Error` objects reject a promise — never a string, a number or a plain object.

## When try ... catch is Recommended
<!-- when: deciding whether an operation deserves a try block at all -->
- Operations involving external dependencies where failure is expected and must be handled gracefully.
- Parsing or type conversion with uncertain input.
- Errors due to file absence, permissions, or network state should be caught and handled.
- Third-party APIs with inconsistent error signaling, especially when catching known error patterns.
- Final safety wrappers (top-level handlers), when catching errors globally (e.g. main loop or service entrypoint).
- For the proper way to handle errors, see the Try ... Catch ... Pattern section below.

## Additional Rules
<!-- when: a catch would wrap or intercept an error early, or a promise is returned from inside try -->
- Don't catch and ignore silently.
- Don't catch too early: Let low-level errors bubble up if the caller can handle it better.
- Don't wrap errors unnecessarily unless you're adding semantic context or abstracting layer details.
- An `await` inside `try` is how a rejected promise reaches the `catch`; a promise returned without `await` from inside a `try` escapes it.

## Custom Exceptions
<!-- when: choosing the class of a thrown error, or wrapping another error as its cause -->
- Use a built-in error class (`TypeError`, `RangeError`, `SyntaxError`, `Error`) whenever one fits the case.
- Always provide a short, clear error message with relevant context.
- When wrapping another error, pass it as the cause — `new ConfigError(message, { cause: error })` — to preserve the cause chain.
- Use `error` as the name of a caught error to maintain consistency.

## Error Messages
<!-- when: wording the message of a thrown error -->
- Use descriptive error messages that include expected vs actual values.
- Include parameter names and context in error messages.
- Start an error message with a small letter and end it without a period, like a log message.
- See the Error Context Pattern section below.

## Broad exception warning handling
<!-- when: writing a catch that takes every error or does not bind it -->
- When intentionally using a broad handler that does not bind or use the error (`catch {`), state in the comment above the clause why everything is caught.
- Prefer catching specific errors whenever possible; use broad handlers only when justified.
- Even in case of broad handling, always provide a comment explaining why the code exists and what it is intended to do.
- Even in case of broad handling, prefer to log the error or provide a warning message to avoid silent failures if the failure is unexpected and is not the intended behavior.

## Exception Logging
<!-- when: deciding whether and at what level a caught error is logged -->
- When catching errors, log a message with the error details to aid in debugging.
- Use error / warning log levels based on the severity of the issue.
- Do not log any message if the error is expected and is the intended behavior.
- See the Try ... Catch ... Pattern section below.

## Error Logging
<!-- when: writing a log message or choosing between the project logger and console -->
- Use the project's logger for consistent logging; `console` is the logger of a project that defines none.
- Include stack traces for debugging when appropriate: pass the error object itself to the logger, not only its message.
- Provide different log levels: error, warning, info, debug.
- Start all log messages with a small letter and end them without a period.



# Code Patterns and Good Examples

## Type-Only Import Pattern
<!-- when: looking for a sample of an import block that ends with @import tags -->
```js
import { RunContext } from "./run-context.js";

/**
 * @import { Entity } from "../core/index.js"
 * @import { Place } from "./place.js"
 */
```

## Generic Type System
<!-- when: looking for a sample of a class with a @template parameter -->
```js
// ----------------------------------------------------------------------------------------
/**
 * Scope that collects the subjects a decision is taken over.
 *
 * @template {Subject} SubjectType - Class of the subjects the scope collects.
 */
export class DecisionScope
{
  /**
   * Class of the subjects this scope builds.
   *
   * @type {new () => SubjectType}
   */
  #subjectClass;


  /**
   * Create a scope over one subject class.
   *
   * @param {new () => SubjectType} subjectClass - Class of the subjects to build.
   */
  constructor(subjectClass) {
    // the class is fixed for the scope's lifetime
    this.#subjectClass = subjectClass;
  }


  /**
   * Build the subjects of the scope.
   *
   * @returns {SubjectType[]} The subjects, in build order.
   */
  build() {
    return [ new this.#subjectClass() ];
  }
}
```

## Singleton Pattern
<!-- when: a class must have exactly one instance per process -->
```js
// ----------------------------------------------------------------------------------------
/**
 * Process-wide store of computed values.
 */
export class Cache
{
  /**
   * The one instance of the process, created on first use.
   *
   * @type {Cache | null}
   */
  static #shared = null;


  /**
   * Create the one instance.
   *
   * @throws {Error} If the instance already exists.
   */
  constructor() {
    // guard: a second instance would split the store in two
    if (Cache.#shared !== null) {
      throw new Error("expected a single Cache, use Cache.shared");
    }
  }


  /**
   * The process-wide cache.
   *
   * @type {Cache}
   */
  static get shared() {
    // first use creates the instance
    Cache.#shared ??= new Cache();
    return Cache.#shared;
  }
}
```

## Deferred Import Pattern
<!-- when: looking for a sample of a heavy library loaded inside a method with await import -->
```js
  /**
   * Render the report as a chart.
   *
   * @param {Report} report - Report to draw.
   */
  async renderChartAsync(report) {
    // the charting library is heavy and only this view needs it
    // waiver: deferred import for optional dependency
    const { drawChart } = await import("../vendor/charting/index.js");
    drawChart(this.#canvas, report.rows);
  }
```

## Temporary State Pattern
<!-- when: looking for a sample of a method that sets state, runs a callback and restores it -->
```js
  /**
   * Run an action with another log level.
   *
   * @template R - Type of what the action returns.
   * @param {LogLevel} level - Level in force while the action runs.
   * @param {() => R} action - Action to run.
   * @returns {R} What the action returns.
   */
  runWithLogLevel(level, action) {
    // the previous level comes back whatever the action does
    const prevLevel = this.#currLevel;
    this.#currLevel = level;
    try {
      return action();
    }
    finally {
      this.#currLevel = prevLevel;
    }
  }
```

## Fluent Interface Pattern
<!-- when: looking for a sample of a chainable method that returns this -->
```js
  /**
   * Scale the transformation in place.
   *
   * @param {number} factor - Factor applied to every axis.
   * @returns {this} The transformation, for chaining.
   */
  applyScale(factor) {
    // every axis shares the factor
    this.#matrix = this.#matrix.map((cell) => cell * factor);
    return this;
  }

// Usage: transform.applyScale(2).applyShift(offset).applyTurn(angle)
```

## Generic Exception Pattern
<!-- when: looking for a sample of a project error class with extra context and a cause -->
```js
// ----------------------------------------------------------------------------------------
/**
 * Project-specific error thrown where callers need to catch this case separately from the built-in errors.
 */
export class SpecialError extends Error
{
  /**
   * Name of the object the error belongs to, for diagnostics.
   *
   * @type {string}
   */
  owner;


  /**
   * Record the owner and the reason.
   *
   * @param {string} owner - Name of the object the error belongs to, for diagnostics.
   * @param {string} message - Why the operation failed.
   * @param {object} [options]
   * @param {unknown} [options.cause] - The error this one wraps.
   */
  constructor(owner, message, { cause = undefined } = {}) {
    // call parent with the error message and the wrapped cause
    super(message, { cause });

    // the class name heads every printed stack
    this.name = SpecialError.name;

    // store owner context for diagnostics
    this.owner = owner;
  }
}
```

## Error Context Pattern
<!-- when: looking for a sample of a throw whose message gives expected and actual values -->
```js
// include context in error messages
if (isConditionFailed) {
  throw new RangeError(`expected ${expected}, got ${actual} for parameter '${paramName}'`);
}
```

## Try ... Catch ... Pattern
<!-- when: looking for a sample of try, catch with instanceof and rethrow, and finally -->
```js
try {
  // code that may throw any error
  await this.#sendBatchAsync(batch);
}
// a failed send is reported and the rest is not ours to judge
catch (error) {
  // guard: anything but the known failure travels on to the caller
  if (!(error instanceof SpecialError)) {
    throw error;
  }
  logger.error(`a specific error occurred: ${error.message}`, error);
}
// the batch leaves the queue whether it was sent or not
finally {
  this.#queue.delete(batch.id);
}
```

## Switch Pattern
<!-- when: looking for a sample of a switch with a throwing default -->
```js
// a switch with comprehensive error handling
switch (entityType) {
  // known entity type
  case EntityType.KNOWN_TYPE:
    return this.#formatKnownType(entity);

  // in the case of an unknown entity type
  default:
    throw new RangeError(`unsupported entity type: ${entityType}`);
}
```

## Calculation and DOM Application Split
<!-- when: code computes something and also reads or writes the page -->
- Code that decides is kept apart from code that touches the page. A calculation class takes plain values and returns plain values — no `document`, no `window`, no element — so it runs unchanged under `node:test`. A thin application class reads what the calculation needs from the DOM, calls it, and writes the result back.
- The application class reads everything first and writes afterwards; reads and writes of layout are never interleaved in a loop.
- Selectors, class names and attribute names the application class uses are constants (see Magic Literals).
```js
// ----------------------------------------------------------------------------------------
/**
 * Wording of a moment relative to now.
 */
export class RelativeTime
{
  // Milliseconds in one minute.
  static MINUTE_MS = 60_000;


  /**
   * Describe how long ago a moment was.
   *
   * @param {number} thenMs - Moment to describe, in epoch milliseconds.
   * @param {number} nowMs - Current moment, in epoch milliseconds.
   * @returns {string} The wording, such as `3 min ago`.
   */
  static formatAge(thenMs, nowMs) {
    // whole minutes, never negative for a clock that runs slightly behind
    return `${Math.max(0, Math.floor((nowMs - thenMs) / RelativeTime.MINUTE_MS))} min ago`;
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Keeper of the relative times shown on a page.
 */
export class RelativeTimeView
{
  // Attribute that holds an element's moment, in epoch milliseconds.
  static EPOCH_ATTR = "data-epoch-ms";

  // Selector of the elements that show a relative time; it matches only elements carrying the attribute.
  static TIME_SELECTOR = "time[data-epoch-ms]";

  /**
   * Root the view looks for time elements under.
   *
   * @type {ParentNode}
   */
  #root;


  /**
   * Create a view over a part of the page.
   *
   * @param {ParentNode} root - Root the view looks for time elements under.
   */
  constructor(root) {
    // the root is fixed for the view's lifetime
    this.#root = root;
  }


  /**
   * Rewrite every relative time under the root.
   *
   * @param {number} nowMs - Current moment, in epoch milliseconds.
   */
  refresh(nowMs) {
    // read every moment first, then write every wording
    const elements = [ ...this.#root.querySelectorAll(RelativeTimeView.TIME_SELECTOR) ];
    const moments = elements.map((element) => Number(element.getAttribute(RelativeTimeView.EPOCH_ATTR)));
    for (const [ idx, element ] of elements.entries()) {
      element.textContent = RelativeTime.formatAge(moments[idx], nowMs);
    }
  }
}
```

## Coercion Hooks and Well-Known Symbols
<!-- when: adding toString, toJSON, valueOf or equality, or an operation on two instances -->
- JavaScript has no operator overloading. An operation on two objects is a named method (`vector.scale(2)`, `price.add(other)`); a class never defines `valueOf` or `[Symbol.toPrimitive]` to make `+`, `*` or `<` appear to work on its instances, because the result of such an expression depends on coercion rules a reader has to recall.
- `toString` is implemented where an instance has one obvious display form, `toJSON` where it has one obvious serialized form; both are documented and tested like any public method.
- Equality of two instances is a method (`isEqualTo(other)`); `===` on objects is identity and is used only to mean identity.
- A method that combines two operands checks the other operand with a guard and throws `TypeError` for an unsupported one:
```js
  /**
   * Scale this vector by a number.
   *
   * @param {number} factor - Factor applied to every component.
   * @returns {Vector} The scaled vector.
   * @throws {TypeError} If `factor` is not a finite number.
   */
  toScaled(factor) {
    // guard: only a finite number scales a vector
    if (!Number.isFinite(factor)) {
      throw new TypeError(`expected a finite number for parameter 'factor', got ${factor}`);
    }
    return new Vector(this.#components.map((component) => component * factor));
  }
```

## Data Carrier Classes
<!-- when: writing a Dto or Record, or passing a plain object literal between modules -->
- A data carrier (`Dto`, `Record`) is a class whose public fields are its interface: every field is declared in the class body with its type, the constructor takes them as options, and the instance is frozen at the end of the constructor.
- A plain object literal is a data carrier only at a boundary — parsed JSON, the options of a call, a message. Inside the project, data that travels between modules has a class or a type definition with a name.
- When a carrier builds its fields from caller-supplied types, guard the construction with `try … catch` and rethrow as a clear error that keeps the cause.
```js
// ----------------------------------------------------------------------------------------
/**
 * Whether an environment meets the project's requirements.
 */
export class UsabilityRecord
{
  /**
   * One line per requirement the environment does not meet.
   *
   * @type {readonly string[]}
   */
  unmet;

  /**
   * Whether the interpreter falls outside the version the project asks for.
   *
   * @type {boolean}
   */
  isInterpreterMismatch;


  /**
   * Record a verdict.
   *
   * @param {object} [options]
   * @param {readonly string[]} [options.unmet] - One line per unmet requirement.
   * @param {boolean} [options.isInterpreterMismatch] - Whether the interpreter is outside the asked version.
   */
  constructor({ unmet = [], isInterpreterMismatch = false } = {}) {
    // the fields are the record's whole content
    this.unmet = Object.freeze([ ...unmet ]);
    this.isInterpreterMismatch = isInterpreterMismatch;

    // a record never changes after it is built
    Object.freeze(this);
  }


  /**
   * Whether the environment can run the checks: every requirement met and an interpreter the project accepts.
   *
   * @type {boolean}
   */
  get isUsable() {
    return this.unmet.length === 0 && !this.isInterpreterMismatch;
  }
}
```


# Enforcement Map
<!-- when: finding which file or phase says who enforces a rule -->

Who enforces the rules of this file. The `eslint` and `tsc` phases are listed rule by rule in *Checker mapping* above; this section adds what the `jscf` phase of `chk-js` proves, by the name of the check a finding line carries in square brackets and by the ids of its findings, and what is left to the review phase (`chk-js review`, the checklist of `lazy-js.code-reviewer`). A rule of this file that neither place gives to a checker is the review phase's. The comment rules are mapped in `lazy-js.comment-guidelines.md`, the documentation-block rules in `lazy-js.documenting-guidelines.md`, the test rules in `lazy-js.testing-guidelines.md`; the switches, the waiver mechanics and the line-length exemptions are in `lazy-js.checking-guidelines.md`.

## Rules Proven by `jscf`
<!-- when: jscf reports a check or finding id, or asking what jscf proves for a section -->

### Layout rules proven by `jscf`
<!-- when: asking what jscf proves about formatting, language, separators, blank lines or signatures -->

| Section | What `jscf` proves | Check | Findings |
|---|---|---|---|
| Code Quality Rules | No alias of the instance: `= this`, a destructuring of `this`, `this.constructor` or `Object.getPrototypeOf(this)` bound to a local name. | `this-alias` | `THIS_ALIAS` |
| Source Language | Comments, documentation blocks, declared identifiers and the texts of thrown errors and of logger calls use the scripts of `allowed_languages`. | `language` | `LANGUAGE_COMMENT`, `LANGUAGE_DOC`, `LANGUAGE_IDENTIFIER`, `LANGUAGE_MESSAGE` |
| Code Formatting | The line length; no tab and no lone space as indentation; a statement, a class member or a `case` that opens its line stands two spaces deeper than the line that opens its block; the braces of an object destructuring pattern are padded; an opening brace ends the line that opens its block, nothing follows it on that line, a closing brace stands on a line of its own, `else` / `catch` / `finally` start a line of their own, and the opening brace of a class stands alone under the `class` line at its indentation. | `line-length`, `indent`, `pattern-spacing`, `brace-style` | `LINE_TOO_LONG`, `DOC_LINE_TOO_LONG`, `INDENT_TABS`, `INDENT_ONE_SPACE`, `INDENT_DEPTH`, `PATTERN_BRACE_SPACING`, `BRACE_OPENING_LINE`, `BRACE_BODY_LINE`, `BRACE_CLOSING_LINE`, `BRACE_CLAUSE_LINE`, `CLASS_BRACE` |
| Long String Formatting | No multi-line template literal that interpolates nothing; a concatenation over several lines stands in parentheses. | `long-string` | `TEMPLATE_MULTILINE_PLAIN`, `CONCAT_NO_PARENTHESES` |
| Separator line rules | Every top-level class opens with a separator glued above its documentation block; the separator has its width; none stands inside a class, a function or the imports, and none between a top-level class and a statement below it that is no class. | `separator-line` | `CLASS_NO_SEPARATOR`, `SEPARATOR_WIDTH`, `SEPARATOR_INSIDE`, `IMPORT_SEPARATOR`, `SEPARATOR_AFTER_CLASS` |
| Blank line rules | Three blank lines above the separator of a top-level class; two below a top-level class before a statement that is no class; two around a top-level function, around a class declared inside a function and above a method, getter or setter; one at most between two fields; one between two blocks of a body; the gaps of the import block. | `blank-line-gap`, `import-gap` | `CLASS_GAP`, `CLASS_GAP_AFTER`, `FUNCTION_GAP_BEFORE`, `FUNCTION_GAP_AFTER`, `NESTED_CLASS_GAP`, `MEMBER_SPACING`, `FIELD_SPACING`, `BLOCK_GAP`, `IMPORT_HEADER_GAP`, `IMPORT_GAP_MISSING`, `IMPORT_GAP_EXTRA`, `IMPORT_CODE_GAP` |
| Signatures | The shape of a wrapped signature and of its options object, arrow functions with wrapped parameters included; a wrapped call keeps its first argument on the call line and closes on the line of its last argument. | `signature-shape` | `CALL_FIRST_ARGUMENT`, `CALL_CLOSING`, `SIGNATURE_FIRST_PARAM`, `SIGNATURE_ONE_PER_LINE`, `SIGNATURE_CLOSING`, `SIGNATURE_TRAILING_COMMA`, `OPTIONS_FIRST_OPTION`, `OPTIONS_ONE_PER_LINE`, `OPTIONS_CLOSING`, `OPTIONS_TRAILING_COMMA` |

### File, module and import rules proven by `jscf`
<!-- when: asking what jscf proves about file names, waivers, module structure, index files or imports -->

| Section | What `jscf` proves | Check | Findings |
|---|---|---|---|
| File Names | A file name and a directory name are lowercase words joined by hyphens; a file whose top level declares exactly one class and no function is named after the class. | `file-name` | `FILE_NAME`, `DIRECTORY_NAME`, `FILE_CLASS_NAME` |
| Error Suppression, Waiver Comments | See *Checker Mapping* in `lazy-js.comment-guidelines.md`. | `suppression`, `marker-clause` | `SUPPRESSION`, `SUPPRESSION_NO_RULE`, `SUPPRESSION_BANNED`, `NOINSPECTION_NOT_STANDALONE`, `NOINSPECTION_NO_REASON`, `MARKER_NO_CLAUSE` |
| Module Structure | No module-scope `let`; a module-level object or array literal is frozen; no leading underscore on a module-level name; constants, enums and type definitions stand above the first class or function; `export` is written on the declaration; a module-level function is a declaration. | `module-structure` | `MODULE_LET`, `MODULE_UNFROZEN`, `MODULE_UNDERSCORE`, `MODULE_ORDER`, `EXPORT_LIST`, `FUNCTION_AS_CONST` |
| index.js File Patterns | An index file holds re-exports only; no export is named after its own file; `export *` stands in an index file only. | `index-reexport` | `INDEX_NOT_REEXPORT`, `EXPORT_NAMED_AS_FILE`, `WILDCARD_REEXPORT` |
| Import Organization | Block order and gaps; every import above the first code statement; no comment in the import block; the one-line and multi-line forms, one name per line; one declaration per module; the `node:` prefix; the file extension; another directory through its index file and the own directory never through it; no side-effect, renamed, dynamic or in-function import; a namespace import only of a built-in or third-party module; an alias only when `allowed_import_aliases` lists it; one type-only block, in block order, holding exactly the names only types use. | `import-order`, `import-comment`, `import-layout`, `import-duplicate`, `import-specifier`, `import-index`, `import-form`, `type-only-import` | `IMPORT_ORDER`, `IMPORT_BELOW_CODE`, `IMPORT_COMMENT`, `IMPORT_MULTI_LINE`, `IMPORT_ONE_LINE`, `IMPORT_NAME_PER_LINE`, `IMPORT_DUPLICATE_MODULE`, `BUILTIN_NO_PREFIX`, `SPECIFIER_NO_EXTENSION`, `IMPORT_PAST_INDEX`, `IMPORT_OWN_INDEX`, `SIDE_EFFECT_IMPORT`, `RENAMED_IMPORT`, `DYNAMIC_IMPORT`, `LOCAL_IMPORT`, `IMPORT_NAMESPACE`, `IMPORT_ALIAS`, `IMPORT_TYPE_BLOCK_SPLIT`, `IMPORT_TYPE_ORDER`, `IMPORT_TYPE_ONLY_NAME`, `IMPORT_TYPE_AS_VALUE` |

### Naming, type and class rules proven by `jscf`
<!-- when: asking what jscf proves about names, types, literals, enums, class members, parameters or error handling -->

| Section | What `jscf` proves | Check | Findings |
|---|---|---|---|
| Classes (naming) | A class name is PascalCase; an acronym is in CapWords form in a declared name; a class whose block carries `@abstract` has the `Base` prefix; a class that extends an error class has the `Error` suffix; a bounded type parameter is named after its bound with `Type`; a name stays within 35 characters. | `class-name-case`, `role-prefix-suffix`, `type-param-name`, `name-length` | `CLASS_NAME_CASE`, `ACRONYM_CASE`, `BASE_PREFIX`, `ERROR_SUFFIX`, `TYPE_PARAM_NAME`, `NAME_TOO_LONG` |
| Type Casting, Bare types, `any` | No cast, no `any` and its spellings, no bare `Function` or `object` in a type without a waiver. | `type-cast`, `type-ban` | `TYPE_CAST`, `TYPE_ANY`, `TYPE_STAR`, `TYPE_QUESTION`, `TYPE_FUNCTION`, `TYPE_OBJECT` |
| Methods and Functions (naming) | A generator carries the `list` prefix and a function that is `async` the `Async` suffix, a function stored in a constant or a field included. | `function-prefix-suffix` | `GENERATOR_PREFIX`, `ASYNC_SUFFIX` |
| Variables and Attributes | A module-level `const` or a never-reassigned `static` field that holds a primitive, a pattern or a frozen literal is UPPER_SNAKE_CASE; a caught error is named `error`. | `constant-case`, `catch-binding-name` | `CONSTANT_CASE`, `CATCH_BINDING_NAME` |
| Magic Literals | A literal in one of the judged positions is a constant, an enum member or waived; a probed property name occurs in the project; the callee-side waiver is well placed and has a reason. | `magic-literal` | `MAGIC_LITERAL`, `PROBE_NAME_MISSING`, `CALLERS_WAIVER_MISPLACED`, `CALLERS_WAIVER_NO_REASON` |
| Enums | An enum has an approved suffix, UPPER_SNAKE members, a `@typedef` of its name in the file, values of one kind, powers of two under a `Flags` name, and — when exported — a `types.js` file around it. | `enum-shape` | `ENUM_SUFFIX`, `ENUM_MEMBER_CASE`, `ENUM_NO_TYPEDEF`, `ENUM_MIXED_VALUES`, `ENUM_FLAGS_VALUE`, `ENUM_PLACEMENT` |
| Inheritance Patterns | `super(…)` beside other code is its own commented block. | `super-call-block` | `SUPER_CALL_BLOCK` |
| Fields, Method Organization | A field assigned through `this` is declared in the class body; fields stand above the methods, `static` constants above instance fields, the constructor above the methods. | `field-declared`, `member-order` | `FIELD_UNDECLARED`, `FIELD_BELOW_METHOD`, `MEMBER_ORDER_STATIC`, `CONSTRUCTOR_ORDER` |
| Parameter Design, Options Object | A constructor parameter with a default is an option; a positional parameter has no boolean default; the options object is the last parameter, has `= {}`, gives every option a default and is destructured in the signature. | `constructor-default-param`, `positional-flag`, `options-object` | `CONSTRUCTOR_DEFAULT_PARAM`, `POSITIONAL_FLAG`, `OPTIONS_NOT_LAST`, `OPTIONS_NO_DEFAULT`, `OPTION_REQUIRED`, `OPTIONS_NOT_DESTRUCTURED` |
| Error handling | A `catch` with an empty body is waived; a `catch {` has its comment; the message of a thrown error and of a logger call starts with a small letter and ends without a period. | `silent-catch`, `clause-comment`, `message-form` | `SILENT_CATCH`, `CATCH_NO_COMMENT`, `MESSAGE_CAPITAL`, `MESSAGE_PERIOD` |

## How `jscf` Recognises Enums and Options Objects
<!-- when: jscf treats an object as an enum or a parameter as an options object unexpectedly -->

How `jscf` recognises two things the language has no syntax for:

- **An enum** is a module-level `const` initialised by `Object.freeze({ … })` that has a `@typedef` of its name in the file, or whose name is PascalCase and either ends in an approved suffix or has only UPPER_SNAKE keys with string or number values.
- **An options object** is a destructured parameter with at least one defaulted property.

## Rules Left to the Review Phase
<!-- when: reviewing code for what no linter, tsc or jscf check reports -->

What `jscf` does not judge in the sections above, and the review phase does:

- **Code Formatting** — a line that holds a URL and the content lines of a multi-line template literal are not measured.
- **What the linter proves only in part** — a non-boolean condition other than a `length` or `size` and other than a `!!` coercion; `??` against `||` as a default; `null` against `undefined` as the absent value; init-before-branch; the choice between `for … of` and a collection method; a `switch` over anything but an enum or a state; a receiver supplied through `.bind` / `.call` / `.apply` with anything but `this`; an arrow function held in a local constant; a `return await` in a function nested inside a `try`; the mathematical short names outside a pure math method; a bare `console.log` with no `// TMP` marker and no literal argument.
- **Copyright Headers** — the presence of the project's header.
- **File Names** — whether a directory of sources has its `index.js`.
- **Module Structure** — a module-scope `Map`, `Set` or object mutated after load; work done at import time; top-level `await` outside an entry script; a `.cjs` or `.mjs` file no tool forces and a `.ts` source.
- **Imports** — the order of imports inside the project and own-directory blocks, by dependency and then by depth.
- **Naming** — every role suffix but `Error` and the enum suffixes (`Mixin`, `Protocol`, `Repository`, `Service`, `Factory`, `Builder`, `Registry`, `Manager`, `Dto`, `Record`); the short name of an unbounded type parameter; the prefix a method carries for what it does, apart from `list` and `Async`; cardinality in a name; sibling members; a `get…` method that should be an accessor; `unknown` away from a trust boundary.
- **Class and member design** — which visibility level a member needs; public data fields outside a data carrier; the order of helpers, accessors and public methods and the `// ----- InterfaceName` sections; composition against inheritance; the rules of data carriers, coercion hooks and operand checks.
- **Parameter design** — which parameters without a boolean default are flags, modes, thresholds, resources or callbacks; the order of the options; affirmative names and units.
- **Async, cleanup, iterators, errors** — a promise that is dropped; the `signal` option; cleanup in `finally`; generator side effects; exceptions used for control flow; what a `catch` narrows and rethrows; the content of an error message and of a log line.
- **Code quality** — a useless intermediate variable, an alias of a field or getter, a complex call nested in a call, a method's own check declared dead on the strength of another member's body.
- **No Test-Driven Production Surface, Compatibility Code, Error Suppression** — a production surface that exists for a test, a compatibility shim, a change made only to silence a tool, and whether a waiver's reason is real.
- **AI Output Contract** — a marker comment removed or altered by a change: the reviewer reads the diff.

## Rules No Phase Checks
<!-- when: asking which rules of the coding canon no check and no review can see -->

Three groups of rules in this file are checked by no phase of `chk-js`, because they leave no trace in the files a check or a review reads: the *Communication Rules* and the *Safety Rules* of the AI Behavioral Guidelines, and the *AI MCP Tools Usage Contract*. They govern the session that writes the code.
