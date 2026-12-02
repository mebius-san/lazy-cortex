/**
 * Shared enums and type definitions of the `jscf` checker.
 */

/**
 * @import { AnyNode, Node, SourceLocation } from "../vendor/acorn/acorn.js"
 */


/**
 * Position of one end of a source span.
 *
 * @typedef {{ line: number, column: number }} SourcePoint
 */

/**
 * A type of the parser with a location on every node in it.
 *
 * The parser's own types leave `loc` optional; the checker always asks for locations, so every node of the tree
 * it reads carries one. The type keeps everything else as the parser declares it.
 *
 * @template T - A node type of the parser, a list of them, or any value a node holds.
 * @typedef {T extends Node
 *   ? { [K in keyof T as Exclude<K, "loc">]: Located<T[K]> } & { loc: SourceLocation }
 *   : T extends ReadonlyArray<infer ItemType> ? Array<Located<ItemType>> : T} Located
 */

/**
 * One node of the syntax tree the parser builds, of any kind.
 *
 * @typedef {Located<AnyNode>} AstNode
 */

/**
 * The nodes of the kinds named, which a check has once it has compared `type`.
 *
 * @template {AnyNode["type"]} KindType - Node types to pick.
 * @typedef {Extract<AstNode, { type: KindType }>} NodeOf
 */

/**
 * Root of a syntax tree.
 *
 * @typedef {NodeOf<"Program">} ProgramNode
 */

/**
 * A function in any of its three forms.
 *
 * @typedef {NodeOf<"FunctionDeclaration" | "FunctionExpression" | "ArrowFunctionExpression">} FunctionNode
 */

/**
 * A class, declared or written as a value.
 *
 * @typedef {NodeOf<"ClassDeclaration" | "ClassExpression">} ClassNode
 */

/**
 * A member of a class body that carries a key.
 *
 * @typedef {NodeOf<"MethodDefinition" | "PropertyDefinition">} MemberNode
 */

/**
 * One problem the checker reports for a source line, under the name of the check that found it.
 *
 * @typedef {{ line: number, check: string, message: string }} Finding
 */

/**
 * Effective settings of one checker run, keyed by the names `package.json` uses.
 *
 * @typedef {Record<string, unknown>} ConfigValues
 */

/**
 * Syntax-tree node types the checks tell apart.
 */
const NodeType = Object.freeze({
  // The file as a whole.
  PROGRAM: "Program",
  // A braced list of statements.
  BLOCK_STATEMENT: "BlockStatement",
  // A static initialization block of a class.
  STATIC_BLOCK: "StaticBlock",
  // The braced member list of a class.
  CLASS_BODY: "ClassBody",
  // A class declared as a statement.
  CLASS_DECLARATION: "ClassDeclaration",
  // A class written where a value is expected.
  CLASS_EXPRESSION: "ClassExpression",
  // A method, an accessor or the constructor of a class.
  METHOD_DEFINITION: "MethodDefinition",
  // A field of a class.
  PROPERTY_DEFINITION: "PropertyDefinition",
  // A function declared as a statement.
  FUNCTION_DECLARATION: "FunctionDeclaration",
  // A function written where a value is expected; the body of a method is one.
  FUNCTION_EXPRESSION: "FunctionExpression",
  // An arrow function.
  ARROW_FUNCTION: "ArrowFunctionExpression",
  // A `const`, `let` or `var` statement.
  VARIABLE_DECLARATION: "VariableDeclaration",
  // One binding of a variable statement.
  VARIABLE_DECLARATOR: "VariableDeclarator",
  // An expression that stands as a statement.
  EXPRESSION_STATEMENT: "ExpressionStatement",
  // A `return`.
  RETURN_STATEMENT: "ReturnStatement",
  // A `throw`.
  THROW_STATEMENT: "ThrowStatement",
  // An `if`, with its `else` when it has one.
  IF_STATEMENT: "IfStatement",
  // A `switch`.
  SWITCH_STATEMENT: "SwitchStatement",
  // One `case` or `default` arm of a `switch`.
  SWITCH_CASE: "SwitchCase",
  // A `try` with its handler and finalizer.
  TRY_STATEMENT: "TryStatement",
  // The `catch` handler of a `try`.
  CATCH_CLAUSE: "CatchClause",
  // A counted `for` loop.
  FOR_STATEMENT: "ForStatement",
  // A `for … in` loop.
  FOR_IN_STATEMENT: "ForInStatement",
  // A `for … of` loop.
  FOR_OF_STATEMENT: "ForOfStatement",
  // A `while` loop.
  WHILE_STATEMENT: "WhileStatement",
  // A `do … while` loop.
  DO_WHILE_STATEMENT: "DoWhileStatement",
  // A statement behind a label.
  LABELED_STATEMENT: "LabeledStatement",
  // An `import` statement.
  IMPORT_DECLARATION: "ImportDeclaration",
  // A dynamic `import(…)`.
  IMPORT_EXPRESSION: "ImportExpression",
  // One named binding of an `import` statement.
  IMPORT_SPECIFIER: "ImportSpecifier",
  // An `export` of a declaration or of a list of names.
  EXPORT_NAMED: "ExportNamedDeclaration",
  // An `export default`.
  EXPORT_DEFAULT: "ExportDefaultDeclaration",
  // An `export * from`.
  EXPORT_ALL: "ExportAllDeclaration",
  // A function or method call.
  CALL_EXPRESSION: "CallExpression",
  // A constructor call with `new`.
  NEW_EXPRESSION: "NewExpression",
  // A property read, dotted or bracketed.
  MEMBER_EXPRESSION: "MemberExpression",
  // An optional chain, `a?.b`.
  CHAIN_EXPRESSION: "ChainExpression",
  // An arithmetic operation or a comparison of two operands.
  BINARY_EXPRESSION: "BinaryExpression",
  // An operator applied to one operand, such as `!` or `typeof`.
  UNARY_EXPRESSION: "UnaryExpression",
  // An assignment, plain or compound.
  ASSIGNMENT_EXPRESSION: "AssignmentExpression",
  // An increment or a decrement.
  UPDATE_EXPRESSION: "UpdateExpression",
  // A binding with a default value.
  ASSIGNMENT_PATTERN: "AssignmentPattern",
  // A destructuring of an object.
  OBJECT_PATTERN: "ObjectPattern",
  // A `yield`.
  YIELD_EXPRESSION: "YieldExpression",
  // A template literal.
  TEMPLATE_LITERAL: "TemplateLiteral",
  // A plain name.
  IDENTIFIER: "Identifier",
  // A `#private` name.
  PRIVATE_IDENTIFIER: "PrivateIdentifier",
  // The `this` keyword.
  THIS_EXPRESSION: "ThisExpression",
  // A literal value: a string, a number, a boolean, `null` or a regular expression.
  LITERAL: "Literal",
  // A `&&`, `||` or `??` operation.
  LOGICAL_EXPRESSION: "LogicalExpression",
  // A ternary, `test ? one : other`.
  CONDITIONAL_EXPRESSION: "ConditionalExpression",
  // An `await`.
  AWAIT_EXPRESSION: "AwaitExpression",
  // An object literal.
  OBJECT_EXPRESSION: "ObjectExpression",
  // An array literal.
  ARRAY_EXPRESSION: "ArrayExpression",
  // A destructuring of an array.
  ARRAY_PATTERN: "ArrayPattern",
  // One entry of an object literal or of an object pattern.
  PROPERTY: "Property",
  // A rest binding, `...names`.
  REST_ELEMENT: "RestElement",
  // A spread of a value, `...values`.
  SPREAD_ELEMENT: "SpreadElement",
  // The default binding of an `import` statement.
  IMPORT_DEFAULT_SPECIFIER: "ImportDefaultSpecifier",
  // The `* as name` binding of an `import` statement.
  IMPORT_NAMESPACE_SPECIFIER: "ImportNamespaceSpecifier",
  // One name of an `export { … }` list.
  EXPORT_SPECIFIER: "ExportSpecifier",
});

/**
 * One member of `NodeType`.
 *
 * @typedef {typeof NodeType[keyof typeof NodeType]} NodeType
 */

/**
 * Import blocks of a module, in the order the canon puts them.
 */
const ImportGroupKind = Object.freeze({
  // Re-exports of other modules.
  REEXPORT: 0,
  // Modules built into Node.
  NODE: 1,
  // Installed packages.
  THIRD_PARTY: 2,
  // Modules of the project outside the file's own directory.
  PROJECT: 3,
  // Modules of the file's own directory.
  LOCAL: 4,
  // The block of type-only `@import` tags.
  TYPE_ONLY: 5,
});

/**
 * One member of `ImportGroupKind`.
 *
 * @typedef {typeof ImportGroupKind[keyof typeof ImportGroupKind]} ImportGroupKind
 */

/**
 * Kinds of a declaration a documentation block is written for.
 */
const DocHostKind = Object.freeze({
  // A class.
  CLASS: "class",
  // A function that is no member of a class.
  FUNCTION: "function",
  // A method of a class.
  METHOD: "method",
  // The constructor of a class.
  CONSTRUCTOR: "constructor",
  // A `get` accessor.
  GETTER: "getter",
  // A `set` accessor.
  SETTER: "setter",
  // A field of a class.
  FIELD: "field",
  // A module-level constant.
  CONSTANT: "constant",
  // A frozen object of named constants.
  ENUM: "enum",
  // The file as a whole, for its module block.
  MODULE: "module",
  // A type a `@typedef` or `@callback` block defines.
  TYPE_DEFINITION: "type definition",
});

/**
 * One member of `DocHostKind`.
 *
 * @typedef {typeof DocHostKind[keyof typeof DocHostKind]} DocHostKind
 */

module.exports.NodeType = NodeType;
module.exports.ImportGroupKind = ImportGroupKind;
module.exports.DocHostKind = DocHostKind;
