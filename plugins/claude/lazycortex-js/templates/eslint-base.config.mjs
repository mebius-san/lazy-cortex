// Shipped ESLint rule set of the lazycortex-js plugin.
// Managed by /lazy-js.install, which mirrors it to cli/eslint/lazy-js-base.mjs — edit the project's own
// eslint.config.mjs, never this copy: the next install run replaces it.
//
// The rules encode the formatting and language rules of lazy-js.coding-guidelines.md that a linter can prove.
// The line length limit, the exact blank-line counts (the blank lines after the imports among them), separator
// lines, the placement of braces, the wrapping shape of a signature and the comment rules belong to the jscf
// phase of chk-js and are deliberately absent here. Two subjects are checked by both phases, so one place in the
// code can be reported twice: indentation, and a run of blank lines longer than MAX_BLANK_LINES.

import stylistic from "@stylistic/eslint-plugin";
import globals from "globals";


// Shortest identifier the guidelines allow.
const MIN_NAME_LENGTH = 3;

// Most consecutive blank lines anywhere in a file: the three in front of a top-level class separator.
const MAX_BLANK_LINES = 3;

// Level every rule of the set is reported at.
const LEVEL = "error";

// Paths no check ever enters: installed packages, third-party code, environments, parked code, the settings
// directories of tools and install-managed mirrors.
const IGNORED_PATHS = Object.freeze([
  "**/node_modules/**",
  "**/vendor/**",
  "**/.venv/**",
  "**/~archive/**",
  "**/~sandbox/**",
  "**/.claude/**",
  "**/.obsidian/**",
  "cli/**",
]);

// Source files: ES modules that run in a browser.
const SOURCE_FILES = Object.freeze([ "**/*.js", "**/*.mjs" ]);

// Files a tool forces to be CommonJS.
const COMMONJS_FILES = Object.freeze([ "**/*.cjs" ]);

// Test files, which run under node:test.
const TEST_FILES = Object.freeze([ "**/*.test.js", "**/*.test.mjs", "**/*.test.cjs" ]);

// Configuration files of the tools, whose shape the tool dictates.
const CONFIG_FILES = Object.freeze([ "**/*.config.js", "**/*.config.mjs", "**/*.config.cjs" ]);

// Names shorter than the minimum that stay legal: the database option and the standard notation of a formula.
const SHORT_NAME_EXCEPTIONS = Object.freeze([ "db", "a", "b", "c", "cx", "cy", "cz", "p0", "p1", "p2", "p3" ]);

// Formatting rules, in the order of the guidelines' checker mapping.
const FORMAT_RULES = Object.freeze({
  "@stylistic/indent": [ LEVEL, 2, {
    SwitchCase: 1,
    FunctionDeclaration: { parameters: "first" },
    FunctionExpression: { parameters: "first" },
    CallExpression: { arguments: "first" },
    ArrayExpression: 1,
    ObjectExpression: 1,
    ignoredNodes: [ ":function > ObjectPattern", ":function > AssignmentPattern > ObjectPattern > Property" ],
  } ],
  // Object patterns and parentheses are switched off: the wrapped signature and the wrapped call of the guidelines
  // keep their first entry on the opening line, which the rule would report. The brace padding of an object
  // pattern and the wrapping shape of a signature and of a call are the jscf phase's.
  "@stylistic/list-style": [ LEVEL, {
    empty: "never",
    singleLine: { spacing: "always" },
    multiLine: { minItems: 0 },
    overrides: { "()": "off", "ObjectPattern": "off" },
  } ],
  "@stylistic/computed-property-spacing": [ LEVEL, "never" ],
  "@stylistic/space-in-parens": [ LEVEL, "never" ],
  "@stylistic/template-curly-spacing": [ LEVEL, "never" ],
  "@stylistic/block-spacing": [ LEVEL, "always" ],
  "@stylistic/key-spacing": [ LEVEL, { beforeColon: false, afterColon: true } ],
  "@stylistic/space-infix-ops": LEVEL,
  "@stylistic/quotes": [ LEVEL, "double", { avoidEscape: true, allowTemplateLiterals: "avoidEscape" } ],
  "@stylistic/semi": [ LEVEL, "always" ],
  "@stylistic/comma-dangle": [ LEVEL, {
    arrays: "always-multiline",
    objects: "always-multiline",
    imports: "always-multiline",
    exports: "always-multiline",
    functions: "never",
  } ],
  "@stylistic/comma-spacing": [ LEVEL, { before: false, after: true } ],
  "curly": [ LEVEL, "all" ],
  "@stylistic/arrow-parens": [ LEVEL, "always" ],
  "@stylistic/arrow-spacing": [ LEVEL, { before: true, after: true } ],
  "@stylistic/keyword-spacing": [ LEVEL, { before: true, after: true } ],
  "@stylistic/space-before-function-paren": [ LEVEL, { named: "never", anonymous: "always", asyncArrow: "always" } ],
  "@stylistic/space-before-blocks": [ LEVEL, "always" ],
  "@stylistic/function-call-spacing": [ LEVEL, "never" ],
  "@stylistic/generator-star-spacing": [ LEVEL, { before: true, after: false } ],
  "@stylistic/operator-linebreak": [ LEVEL, "before", { overrides: { "=": "after" } } ],
  "@stylistic/multiline-ternary": [ LEVEL, "always-multiline" ],
  "@stylistic/quote-props": [ LEVEL, "consistent-as-needed" ],
  "@stylistic/dot-location": [ LEVEL, "property" ],
  "@stylistic/padded-blocks": [ LEVEL, "never" ],
  "@stylistic/no-multiple-empty-lines": [ LEVEL, { max: MAX_BLANK_LINES, maxBOF: 0, maxEOF: 0 } ],
  "@stylistic/lines-between-class-members": "off",
  "@stylistic/spaced-comment": [ LEVEL, "always" ],
  "@stylistic/no-trailing-spaces": LEVEL,
  "@stylistic/eol-last": LEVEL,
  "@stylistic/semi-spacing": LEVEL,
  "@stylistic/switch-colon-spacing": LEVEL,
});

// Correctness rules: every non-formatting rule of ESLint's recommended set that the language rules below do not
// already carry with stricter options, named one by one because the package that bundles them is not installed.
const CORRECTNESS_RULES = Object.freeze({
  "constructor-super": LEVEL,
  "for-direction": LEVEL,
  "getter-return": LEVEL,
  "no-async-promise-executor": LEVEL,
  "no-class-assign": LEVEL,
  "no-compare-neg-zero": LEVEL,
  "no-const-assign": LEVEL,
  "no-constant-binary-expression": LEVEL,
  "no-constant-condition": LEVEL,
  "no-control-regex": LEVEL,
  "no-debugger": LEVEL,
  "no-delete-var": LEVEL,
  "no-dupe-args": LEVEL,
  "no-dupe-class-members": LEVEL,
  "no-dupe-else-if": LEVEL,
  "no-dupe-keys": LEVEL,
  "no-duplicate-case": LEVEL,
  "no-empty": LEVEL,
  "no-empty-character-class": LEVEL,
  "no-empty-pattern": LEVEL,
  "no-empty-static-block": LEVEL,
  "no-ex-assign": LEVEL,
  "no-extra-boolean-cast": LEVEL,
  "no-func-assign": LEVEL,
  "no-global-assign": LEVEL,
  "no-import-assign": LEVEL,
  "no-invalid-regexp": LEVEL,
  "no-irregular-whitespace": LEVEL,
  "no-loss-of-precision": LEVEL,
  "no-misleading-character-class": LEVEL,
  "no-new-native-nonconstructor": LEVEL,
  "no-nonoctal-decimal-escape": LEVEL,
  "no-obj-calls": LEVEL,
  "no-octal": LEVEL,
  "no-prototype-builtins": LEVEL,
  "no-redeclare": LEVEL,
  "no-regex-spaces": LEVEL,
  "no-self-assign": LEVEL,
  "no-setter-return": LEVEL,
  "no-shadow-restricted-names": LEVEL,
  "no-sparse-arrays": LEVEL,
  "no-this-before-super": LEVEL,
  "no-unassigned-vars": LEVEL,
  "no-unexpected-multiline": LEVEL,
  "no-unreachable": LEVEL,
  "no-unsafe-finally": LEVEL,
  "no-unsafe-negation": LEVEL,
  "no-unsafe-optional-chaining": LEVEL,
  "no-unused-labels": LEVEL,
  "no-unused-private-class-members": LEVEL,
  "no-useless-assignment": LEVEL,
  "no-useless-backreference": LEVEL,
  "no-useless-catch": LEVEL,
  "no-useless-escape": LEVEL,
  "no-with": LEVEL,
  "preserve-caught-error": LEVEL,
  "require-yield": LEVEL,
  "use-isnan": LEVEL,
  "valid-typeof": LEVEL,
});

// Constructs the guidelines ban in every file and no stock rule names: a selector and the words of its finding.
const SYNTAX_BANS = Object.freeze([
  { selector: "ForInStatement", message: "iterate Object.keys / Object.entries, never for … in" },
  {
    selector: "CallExpression[callee.property.name='forEach']",
    message: "use for … of, or map / filter / some / every / find; forEach is not used",
  },
  {
    selector: "CallExpression[callee.property.name=/^(then|catch)$/]",
    message: "write async / await; a .then() / .catch() chain is not used",
  },
  {
    selector: "NewExpression[callee.name='Promise']",
    message: "a promise is built by hand only to wrap a callback API with no promise form, under a waiver",
  },
  {
    selector: "CallExpression[callee.property.name=/^(bind|call|apply)$/][arguments.0.type='ThisExpression']",
    message: "this is never rebound; a callback that needs the instance is an arrow function",
  },
  {
    selector: "PropertyDefinition > :matches(ArrowFunctionExpression, FunctionExpression).value",
    message: "a method is a method definition in the class body, never a function stored in a field",
  },
  {
    selector: (
      ":matches(FunctionDeclaration, FunctionExpression) > .params:nth-child(4)"
      + ":not(ObjectPattern, AssignmentPattern[left.type='ObjectPattern'], RestElement)"
    ),
    message: "at most three positional operands; the rest are options of the options object",
  },
  {
    selector: "AssignmentExpression > MemberExpression.left[property.name='prototype']",
    message: "write a class; a prototype is never assigned",
  },
  {
    selector: "AssignmentExpression > MemberExpression.left > MemberExpression.object[property.name='prototype']",
    message: "write a class; a prototype is never assigned",
  },
  {
    selector: "MethodDefinition[computed=false][key.name='valueOf']",
    message: "a class never defines valueOf; an operation on two objects is a named method",
  },
  {
    selector: "MethodDefinition[computed=true][key.object.name='Symbol'][key.property.name='toPrimitive']",
    message: "a class never defines [Symbol.toPrimitive]; an operation on two objects is a named method",
  },
  {
    selector: "ForOfStatement > ArrayExpression.right > SpreadElement:first-child:last-child",
    message: "iterate the iterable directly; it is not spread into an array only to be iterated",
  },
  {
    selector: "UnaryExpression[operator='!'] > MemberExpression[property.name=/^(length|size)$/]",
    message: "a condition is a boolean; compare the length or size with a number",
  },
  {
    selector: (
      ":matches(IfStatement, WhileStatement, DoWhileStatement, ForStatement, ConditionalExpression)"
      + " > MemberExpression.test[property.name=/^(length|size)$/]"
    ),
    message: "a condition is a boolean; compare the length or size with a number",
  },
  {
    selector: "LogicalExpression[operator=/^(&&|[|][|])$/] > MemberExpression[property.name=/^(length|size)$/]",
    message: "a condition is a boolean; compare the length or size with a number",
  },
  {
    selector: "ReturnStatement:not(TryStatement ReturnStatement) > AwaitExpression",
    message: "return the promise itself; return await belongs inside a try only",
  },
  {
    selector: (
      "IfStatement[alternate] > BlockStatement.consequent"
      + " > :matches(ThrowStatement, BreakStatement, ContinueStatement):last-child"
    ),
    message: "no else after throw, break or continue; what follows the block needs a plain if at most",
  },
]);

// Constructs banned in production code only: assertions belong to tests.
const PRODUCTION_SYNTAX_BANS = Object.freeze([
  {
    selector: "CallExpression[callee.name='require'][arguments.0.value=/^(node:)?assert(\\u002fstrict)?$/]",
    message: "assertions are only allowed in tests; use a guard clause that throws",
  },
]);

// Constructs banned in test files only.
const TEST_SYNTAX_BANS = Object.freeze([
  {
    selector: "CallExpression[callee.object.name='ctx'][callee.property.name='test']",
    message: "ctx.test subtests are not used; the title of a test carries its subject and variation",
  },
  {
    selector: "ExpressionStatement > CallExpression[callee.object.name='assert'][callee.property.name='rejects']",
    message: "assert.rejects returns a promise; await it",
  },
  {
    selector: "CallExpression[callee.name='require'][arguments.0.value=/^(node:)?assert$/]",
    message: "require the strict module node:assert/strict; the legacy node:assert module is not used",
  },
]);

// Modules production code never imports: every spelling of the assertion module.
const PRODUCTION_IMPORT_BANS = Object.freeze([
  "node:assert",
  "node:assert/strict",
  "assert",
  "assert/strict",
].map((name) => ({ name, message: "assertions are only allowed in tests; use a guard clause that throws" })));

// Modules a test file never imports: the legacy spellings of the assertion module.
const TEST_IMPORT_BANS = Object.freeze([
  "node:assert",
  "assert",
  "assert/strict",
].map((name) => ({ name, message: "import the strict module by its full name: node:assert/strict" })));

// Assertion methods a test file never calls: under the strict module the short spellings compare strictly.
const TEST_PROPERTY_BANS = Object.freeze([
  [ "strictEqual", "equal" ],
  [ "notStrictEqual", "notEqual" ],
  [ "deepStrictEqual", "deepEqual" ],
  [ "notDeepStrictEqual", "notDeepEqual" ],
].map(([ property, replacement ]) => ({
  object: "assert",
  property,
  message: `use assert.${replacement}; the strict module compares strictly`,
})));

// Language rules: the modern forms, the conditions, the functions, the switch shape, the errors and the names.
const LANGUAGE_RULES = Object.freeze({
  "eqeqeq": [ LEVEL, "always" ],
  "no-var": LEVEL,
  "prefer-const": LEVEL,
  "prefer-rest-params": LEVEL,
  "prefer-object-has-own": LEVEL,
  "prefer-template": LEVEL,
  "no-implicit-coercion": LEVEL,
  "no-else-return": [ LEVEL, { allowElseIf: false } ],
  "no-nested-ternary": LEVEL,
  "no-cond-assign": [ LEVEL, "always" ],
  "consistent-return": LEVEL,
  "require-await": LEVEL,
  "no-await-in-loop": LEVEL,
  "no-useless-call": LEVEL,
  "accessor-pairs": LEVEL,
  "grouped-accessor-pairs": [ LEVEL, "getBeforeSet" ],
  "no-throw-literal": LEVEL,
  "prefer-promise-reject-errors": LEVEL,
  "default-case": LEVEL,
  "default-case-last": LEVEL,
  "no-fallthrough": LEVEL,
  "no-case-declarations": LEVEL,
  "no-undef": LEVEL,
  "no-unused-vars": LEVEL,
  "no-restricted-syntax": [ LEVEL, ...SYNTAX_BANS, ...PRODUCTION_SYNTAX_BANS ],
  "no-restricted-imports": [ LEVEL, { paths: [ ...PRODUCTION_IMPORT_BANS ] } ],
  "no-restricted-properties": [ LEVEL, {
    object: "console",
    property: "assert",
    message: "assertions are only allowed in tests; use a guard clause that throws",
  } ],
  "no-restricted-exports": [ LEVEL, {
    restrictDefaultExports: { direct: true, named: true, defaultFrom: true, namedFrom: true, namespaceFrom: true },
  } ],
  "camelcase": [ LEVEL, { properties: "always" } ],
  "new-cap": LEVEL,
  "id-length": [ LEVEL, { min: MIN_NAME_LENGTH, properties: "never", exceptions: [ ...SHORT_NAME_EXCEPTIONS ] } ],
  "prefer-arrow-callback": LEVEL,
  "no-useless-rename": LEVEL,
});

// Rules a test file takes in place of the production ones: the bans of its own, with the shared ones repeated
// because a later block replaces the options of a rule.
const TEST_RULES = Object.freeze({
  "no-restricted-syntax": [ LEVEL, ...SYNTAX_BANS, ...TEST_SYNTAX_BANS ],
  "no-restricted-imports": [ LEVEL, { paths: [ ...TEST_IMPORT_BANS ] } ],
  "no-restricted-properties": [ LEVEL, ...TEST_PROPERTY_BANS ],
});


// Plugins every block of rules needs.
const PLUGINS = Object.freeze({ "@stylistic": stylistic });

export default [
  { ignores: [ ...IGNORED_PATHS ] },
  {
    files: [ ...SOURCE_FILES ],
    languageOptions: { ecmaVersion: "latest", sourceType: "module", globals: { ...globals.browser } },
    plugins: PLUGINS,
    rules: { ...FORMAT_RULES, ...CORRECTNESS_RULES, ...LANGUAGE_RULES },
  },
  {
    files: [ ...COMMONJS_FILES ],
    languageOptions: { ecmaVersion: "latest", sourceType: "commonjs", globals: { ...globals.node } },
    plugins: PLUGINS,
    rules: { ...FORMAT_RULES, ...CORRECTNESS_RULES, ...LANGUAGE_RULES },
  },
  {
    files: [ ...TEST_FILES ],
    languageOptions: { globals: { ...globals.node } },
    rules: { ...TEST_RULES },
  },
  {
    files: [ ...CONFIG_FILES ],
    languageOptions: { globals: { ...globals.node } },
    rules: { "no-restricted-exports": "off" },
  },
];
