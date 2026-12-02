#!/usr/bin/env node
"use strict";

/**
 * Parser helper of the `knowledge-blocks` verb of the lazycortex-js plugin.
 *
 * Reads one JSON object `{ "sources": [ "<text>", ... ] }` on stdin and prints one JSON line
 * `{ "files": [ <file>, ... ] }` on stdout, one entry per source, in order. An entry is
 * `{ "parsed": false }` for a text that is not JavaScript, else
 * `{ "parsed": true, "comments": [ [ <line>, <is block>, "<text>", <owner index> ], ... ],
 *    "owners": [ [ "<symbol>" | null, "<hex sha256>" ], ... ] }`.
 * A run that cannot answer prints `{ "error": "<why>" }` and exits 1.
 */

const crypto = require("node:crypto");

// waiver: the vendored parser is third-party code kept byte-identical to its release, so it has no index file
const acorn = require("./vendor/acorn/acorn.js");


/**
 * One node of the syntax tree the parser builds: its kind and where it stands in the source text.
 *
 * @typedef {import("./vendor/acorn/acorn.js").Node} SyntaxNode
 */

/**
 * The root node of a parsed source text.
 *
 * @typedef {import("./vendor/acorn/acorn.js").Program} Program
 */

/**
 * The options the parser takes.
 *
 * @typedef {import("./vendor/acorn/acorn.js").Options} ParserOptions
 */

/**
 * One object of a syntax tree read as plain data: any field by its name.
 *
 * @typedef {Readonly<Record<string, unknown>>} TreeRecord
 */

/**
 * One node of the syntax tree whose fields are read by name.
 *
 * @typedef {SyntaxNode & TreeRecord} TreeNode
 */

/**
 * One comment of a source text.
 *
 * @typedef {object} SourceComment
 * @property {boolean} isBlock - Whether the comment is a block comment and not a line comment.
 * @property {string} body - Text of the comment between its fences.
 * @property {number} start - Offset of the comment's first character in the source text.
 * @property {number} end - Offset right after the comment's last character.
 */

/**
 * One construct that owns the comments written inside it.
 *
 * @typedef {object} ScopeOwner
 * @property {TreeNode} node - Node of the construct, the binding around a function or class included.
 * @property {number} depth - Number of scope owners around the construct.
 * @property {string | null} symbol - Qualified name of the innermost named construct, or `null` when none.
 */

/**
 * The step of the walk that lists scope owners: one node, visited under what its place gives it.
 *
 * @callback OwnerVisit
 * @param {TreeNode} node - Node to visit.
 * @param {string | null} symbol - Qualified name of the innermost named construct around the node.
 * @param {number} depth - Number of scope owners around the node.
 * @param {string | null} given - Name a binding around the node hands to it, or `null` when none does.
 * @param {boolean} isClaimed - Whether a binding around the node is already its owner.
 * @returns {void}
 */

/**
 * What a node binds to a name.
 *
 * @typedef {object} Binding
 * @property {string | null} name - Bound name, or `null` when the node spells none.
 * @property {unknown} value - Bound value.
 */

/**
 * The helper's entry for one source text.
 *
 * @typedef {object} FileEntry
 * @property {boolean} parsed - Whether the text is JavaScript the helper could walk.
 * @property {Array<[number, boolean, string, number]>} [comments] - Line, kind, text and owner index of each
 *   standalone comment.
 * @property {Array<[string | null, string]>} [owners] - Symbol and digest of each owner the comments point at.
 */


// Lowest major version of Node the helper runs on.
const NODE_FLOOR = 24;

// Exit code of an answered run.
const EXIT_OK = 0;

// Exit code of a run that cannot answer.
const EXIT_FAILED = 1;

// Keys that hold position or parse-mode facts and never enter the canonical form.
const SKIPPED_KEYS = new Set([ "type", "start", "end", "loc", "range", "sourceType" ]);

// Boolean flags whose `false` renders like their absence, so a flag a later grammar adds leaves the form unchanged.
const NEUTRAL_FALSE_KEYS = new Set([
  "async",
  "await",
  "computed",
  "delegate",
  "expression",
  "generator",
  "method",
  "optional",
  "prefix",
  "shorthand",
  "static",
  "tail",
]);

// Node types that are functions written as an expression or a declaration.
const FUNCTION_TYPES = new Set([ "FunctionDeclaration", "FunctionExpression", "ArrowFunctionExpression" ]);

// Node types that are classes written as an expression or a declaration.
const CLASS_TYPES = new Set([ "ClassDeclaration", "ClassExpression" ]);

// Name the language gives an anonymous function or class that is the default export.
const DEFAULT_NAME = "default";

// Node kind of a literal value.
const TYPE_LITERAL = "Literal";

// Node kind of a plain name.
const TYPE_IDENTIFIER = "Identifier";

// Node kind of a private member name.
const TYPE_PRIVATE_IDENTIFIER = "PrivateIdentifier";

// Node kind of a member access.
const TYPE_MEMBER = "MemberExpression";

// Node kind of the `this` keyword.
const TYPE_THIS = "ThisExpression";

// Node kind of an object literal.
const TYPE_OBJECT = "ObjectExpression";

// Node kind of a default export.
const TYPE_EXPORT_DEFAULT = "ExportDefaultDeclaration";

// Node kind of the empty statement a stray semicolon leaves.
const TYPE_EMPTY = "EmptyStatement";

// Node kinds whose key names a member, so a key written as a quoted string and the bare key mean the same.
const KEYED_TYPES = new Set([ "Property", "MethodDefinition", "PropertyDefinition", "ImportAttribute" ]);

// Field that holds the key of a keyed node.
const KEY_FIELD = "key";

// The two joiner characters an identifier name may hold after its first character.
const IDENTIFIER_JOINERS = String.fromCharCode(0x200c, 0x200d);

// A text that is an identifier name.
const IDENTIFIER_NAME_RE = new RegExp(`^[\\p{ID_Start}$_][\\p{ID_Continue}$${IDENTIFIER_JOINERS}]*$`, "u");

// A text that opens like a number.
const NUMBER_START_RE = /^\d/;

// Key of a node's position record, which holds no node.
const LOC_KEY = "loc";

// Hash the owner digest is taken with.
const DIGEST_HASH = "sha256";

// Encoding of the text the owner digest is taken from.
const DIGEST_INPUT = "utf8";

// Form the owner digest is printed in.
const DIGEST_FORM = "hex";

// Event of the input stream: a chunk arrived.
const STREAM_DATA = "data";

// Event of the input stream: the input ended.
const STREAM_END = "end";

// The character that ends a line as an editor counts lines. A lone carriage return and the Unicode line and
// paragraph separators end no line.
const LINE_FEED = "\n";

// A text made of whitespace only; a carriage return and the Unicode line and paragraph separators are whitespace.
const BLANK_RE = /^\s*$/;


/**
 * Tell why a Node version cannot run the helper.
 *
 * @param {string} version - Version of the running Node, such as `24.1.0`.
 * @returns {string | null} The reason, or null when the version is at or above the floor.
 */
function checkFloor(version) {
  const major = Number.parseInt(version.split(".")[0], 10);
  if (Number.isNaN(major) || major < NODE_FLOOR) {
    return `node ${version} is below the required ${NODE_FLOOR}`;
  }
  return null;
}


/**
 * Tell whether a value is an object whose fields can be read by name.
 *
 * @param {unknown} value - Any value.
 * @returns {value is TreeRecord} True for an object that is neither null nor a list.
 */
function isRecord(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}


/**
 * Tell whether a value is a list.
 *
 * @param {unknown} value - Any value.
 * @returns {value is unknown[]} True for a list, whatever it holds.
 */
function isList(value) {
  return Array.isArray(value);
}


/**
 * Tell whether a value is a text.
 *
 * @param {unknown} value - Any value.
 * @returns {value is string} True for a string.
 */
function isText(value) {
  return typeof value === "string";
}


/**
 * Tell whether a value is a node of the syntax tree.
 *
 * @param {unknown} value - Any value.
 * @returns {value is TreeNode} True for an object that names its kind and its place in the source text.
 */
function isTreeNode(value) {
  return isRecord(value) && isText(value.type) && typeof value.start === "number" && typeof value.end === "number";
}


/**
 * Read the name of a plain or a private identifier node.
 *
 * @param {unknown} value - Any value.
 * @returns {string | null} The name, with its `#` for a private identifier, or null when the value is neither.
 */
function identifierName(value) {
  if (!isRecord(value) || !isText(value.name)) {
    return null;
  }
  if (value.type === TYPE_IDENTIFIER) {
    return value.name;
  }
  return value.type === TYPE_PRIVATE_IDENTIFIER ? `#${value.name}` : null;
}


/**
 * Render a literal node by its meaning, never by its spelling in the source.
 *
 * @param {TreeRecord} node - A `Literal` node.
 * @returns {string} The canonical text of the literal.
 * @throws {TypeError} If the literal holds a value of a kind the canonical form does not support.
 */
function serialiseLiteral(node) {
  const regex = node.regex;
  if (isRecord(regex) && isText(regex.flags)) {
    // the order the flags are written in changes nothing, so they are rendered sorted
    const flags = [ ...regex.flags ].sort().join("");
    return `Literal(regex=${serialise({ pattern: regex.pattern, flags })})`;
  }
  if (typeof node.value === "bigint") {
    return `Literal(bigint=${String(node.value)})`;
  }
  if (isText(node.bigint)) {
    return `Literal(bigint=${node.bigint})`;
  }
  return `Literal(value=${serialise(node.value)})`;
}


/**
 * Give the key of a keyed node in the one form every spelling of the same member name shares.
 *
 * @param {TreeRecord} node - A `Property`, `MethodDefinition`, `PropertyDefinition` or `ImportAttribute` node.
 * @returns {unknown} The bare key for a quoted key that is an identifier name, the number for a quoted key that
 *   spells a number as the language prints it, else the key as written. A computed key is never changed.
 */
function canonicalKey(node) {
  const key = node.key;
  if (node.computed || !isRecord(key) || key.type !== TYPE_LITERAL || !isText(key.value)) {
    return key;
  }
  if (IDENTIFIER_NAME_RE.test(key.value)) {
    return { type: TYPE_IDENTIFIER, name: key.value };
  }
  if (NUMBER_START_RE.test(key.value) && String(Number(key.value)) === key.value) {
    return { type: TYPE_LITERAL, value: Number(key.value) };
  }
  return key;
}


/**
 * Render a syntax-tree value in the canonical form the owner digest is taken from.
 *
 * The form holds node type names and fields in sorted key order. Positions, comments and the spelling of
 * literals are left out, and so is every field that carries no value: null, an empty list, and a boolean
 * flag at false. What a formatter rewrites without changing the code renders alike: a member key written as a
 * quoted string and the bare key, the flags of a regular expression in any order, and a statement list with
 * or without empty statements. An empty statement that is the whole body of a loop or a branch is code and
 * stays.
 *
 * @param {unknown} value - A node, a list of nodes, or a leaf value.
 * @returns {string} The canonical text of the value.
 * @throws {TypeError} If the value is of a kind no syntax tree holds, such as a function, a symbol or a big integer
 *   outside a literal node.
 * @throws {RangeError} If the value nests too deep to walk.
 */
function serialise(value) {
  if (value === null || value === undefined) {
    return "null";
  }
  if (isList(value)) {
    return `[${value.map(serialise).join(",")}]`;
  }
  if (isText(value)) {
    return JSON.stringify(value);
  }
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  if (!isRecord(value)) {
    throw new TypeError(`a syntax tree cannot hold a ${typeof value}`);
  }
  if (value.type === TYPE_LITERAL) {
    return serialiseLiteral(value);
  }

  // every field that carries a value, under its key, in sorted key order
  const kind = isText(value.type) ? value.type : "";
  /** @type {string[]} */
  const parts = [];
  for (const key of Object.keys(value).sort()) {
    // a member key in its shared form, and a list without the empty statements a stray semicolon leaves
    const written = key === KEY_FIELD && KEYED_TYPES.has(kind) ? canonicalKey(value) : value[key];
    const field = isList(written) ? written.filter((item) => !isRecord(item) || item.type !== TYPE_EMPTY) : written;
    const isEmpty = field === null || field === undefined || (isList(field) && field.length === 0);
    if (SKIPPED_KEYS.has(key) || isEmpty || (field === false && NEUTRAL_FALSE_KEYS.has(key))) {
      continue;
    }
    parts.push(`${key}=${serialise(field)}`);
  }
  return `${kind}(${parts.join(",")})`;
}


/**
 * Parse a source text, as a module first and as a script when that fails.
 *
 * @param {string} text - Full text of the source file, without a byte order mark.
 * @returns {{ ast: Program, comments: SourceComment[] }} The tree and every comment of the text.
 * @throws {SyntaxError} If the text parses neither way.
 * @throws {RangeError} If the text nests too deep to parse.
 */
function parseSource(text) {
  // a script may return at its top level, as a CommonJS file does
  /** @type {Array<Pick<ParserOptions, "sourceType" | "allowReturnOutsideFunction">>} */
  const modes = [ { sourceType: "module" }, { sourceType: "script", allowReturnOutsideFunction: true } ];
  /** @type {SyntaxError | null} */
  let failure = null;
  for (const mode of modes) {
    /** @type {SourceComment[]} */
    const comments = [];
    /** @type {ParserOptions} */
    const options = {
      ecmaVersion: "latest",
      allowHashBang: true,
      ...mode,
      onComment: (isBlock, body, start, end) => {
        // a hashbang line reaches the callback like a comment and is not one
        if (!(start === 0 && text.startsWith("#!"))) {
          comments.push({ isBlock, body, start, end });
        }
      },
    };
    try {
      return { ast: acorn.parse(text, options), comments };
    }
    catch (error) {
      if (!(error instanceof SyntaxError)) {
        throw error;
      }
      failure = failure || error;
    }
  }
  throw failure;
}


/**
 * Read the name a property, method or class field is declared under.
 *
 * @param {TreeRecord} node - A `Property`, `MethodDefinition` or `PropertyDefinition` node.
 * @returns {string | null} The name, or null for a computed key.
 */
function keyName(node) {
  const key = node.key;
  if (node.computed || !isRecord(key)) {
    return null;
  }
  if (key.type === TYPE_LITERAL && (isText(key.value) || typeof key.value === "number")) {
    return String(key.value);
  }
  return identifierName(key);
}


/**
 * Read the dotted name an assignment target spells.
 *
 * @param {unknown} node - Left side of an assignment.
 * @returns {string | null} The name with `this` left out, or null when the target is not a plain name chain.
 * @throws {RangeError} If the target chains too many names to walk.
 */
function targetName(node) {
  if (!isRecord(node)) {
    return null;
  }
  if (node.type === TYPE_IDENTIFIER) {
    return identifierName(node);
  }
  const property = identifierName(node.property);
  if (node.type !== TYPE_MEMBER || node.computed || property === null) {
    return null;
  }
  if (isRecord(node.object) && node.object.type === TYPE_THIS) {
    return property;
  }
  const head = targetName(node.object);
  return head === null ? null : `${head}.${property}`;
}


/**
 * Describe how a node binds a value to a name.
 *
 * @param {TreeRecord} node - Any syntax-tree node.
 * @returns {Binding | null} The bound name and value, or null when the node binds nothing.
 * @throws {RangeError} If the assignment target chains too many names to walk.
 */
function bindingOf(node) {
  switch (node.type) {
    case "VariableDeclarator":
      return node.init ? { name: identifierName(node.id), value: node.init } : null;
    case "AssignmentExpression":
      return node.operator === "=" ? { name: targetName(node.left), value: node.right } : null;
    case "Property":
    case "PropertyDefinition":
    case "MethodDefinition":
      return node.value ? { name: keyName(node), value: node.value } : null;
    case "ExportDefaultDeclaration":
      return { name: DEFAULT_NAME, value: node.declaration };
    default:
      return null;
  }
}


/**
 * Tell whether a value is a function or a class of the syntax tree.
 *
 * @param {unknown} value - Any value.
 * @returns {boolean} True for a function or class node, written as an expression or a declaration.
 */
function isScope(value) {
  return isRecord(value) && isText(value.type) && (FUNCTION_TYPES.has(value.type) || CLASS_TYPES.has(value.type));
}


/**
 * Join a qualified name and the name of a construct inside it.
 *
 * @param {string | null} prefix - Qualified name of the construct around, or null at the top.
 * @param {string} name - Name of the construct.
 * @returns {string} The dotted qualified name.
 */
function joinName(prefix, name) {
  return prefix === null ? name : `${prefix}.${name}`;
}


/**
 * List the scope owners of a tree: every function and class, taken together with the name it is bound to.
 *
 * @param {Program} ast - The parsed program.
 * @returns {ScopeOwner[]} The owners, outer ones first.
 * @throws {RangeError} If the tree nests too deep to walk.
 */
function collectOwners(ast) {
  /** @type {ScopeOwner[]} */
  const owners = [];

  // `symbol` is the qualified name of the innermost named construct around the node; `given` is the name a
  // binding around the node hands to it, and `isClaimed` says that binding is already the owner
  /** @type {OwnerVisit} */
  const visit = (node, symbol, depth, given, isClaimed) => {
    let inner = symbol;
    let innerDepth = depth;
    const binding = bindingOf(node);
    if (isScope(node) && !isClaimed) {
      const name = node.id ? identifierName(node.id) : given;
      inner = name ? joinName(symbol, name) : symbol;
      owners.push({ node, depth, symbol: inner });
      innerDepth = depth + 1;
    }
    else if (binding && binding.value && isScope(binding.value) && node.type !== TYPE_EXPORT_DEFAULT) {
      inner = binding.name ? joinName(symbol, binding.name) : symbol;
      owners.push({ node, depth, symbol: inner });
      innerDepth = depth + 1;
    }

    // every child node is visited under the name and the depth its place gives it
    for (const key of Object.keys(node)) {
      const field = node[key];
      for (const child of isList(field) ? field : [ field ]) {
        if (!isTreeNode(child) || key === LOC_KEY) {
          continue;
        }
        if (binding && child === binding.value && isScope(child)) {
          // the bound function or class: owned through its binding, or named `default` by its export
          const isExport = node.type === TYPE_EXPORT_DEFAULT;
          visit(child, isExport ? symbol : inner, innerDepth, isExport ? binding.name : null, !isExport);
        }
        else if (binding && child === binding.value && child.type === TYPE_OBJECT && binding.name) {
          // a named object literal lends its name to the members written in it
          visit(child, joinName(symbol, binding.name), innerDepth, null, false);
        }
        else {
          visit(child, inner, innerDepth, null, false);
        }
      }
    }
  };
  if (isTreeNode(ast)) {
    visit(ast, null, 0, null, false);
  }
  return owners;
}


/**
 * Tell whether a comment stands alone on the source lines it spans.
 *
 * @param {string} text - Full text of the source file.
 * @param {SourceComment} comment - The comment.
 * @returns {boolean} True when nothing but whitespace precedes its opening and follows its closing on the lines
 *   a line feed ends.
 */
function standsAlone(text, comment) {
  const lineStart = text.lastIndexOf(LINE_FEED, comment.start - 1) + 1;
  if (!BLANK_RE.test(text.slice(lineStart, comment.start))) {
    return false;
  }
  const found = text.indexOf(LINE_FEED, comment.end);
  return BLANK_RE.test(text.slice(comment.end, found === -1 ? text.length : found));
}


/**
 * Make a counter of the lines of a text, as a line feed ends them.
 *
 * @param {string} text - Full text of the source file.
 * @returns {(offset: number) => number} The line an offset is on, counted from 1, for offsets asked in
 *   ascending order.
 */
function lineCounter(text) {
  let line = 1;
  let counted = 0;
  return (offset) => {
    // every line feed between the last offset asked for and this one starts a line
    let feed = text.indexOf(LINE_FEED, counted);
    while (feed !== -1 && feed < offset) {
      line += 1;
      counted = feed + 1;
      feed = text.indexOf(LINE_FEED, counted);
    }
    return line;
  };
}


/**
 * Find the node that owns a comment and the symbol the comment sits in.
 *
 * @param {Program} ast - The parsed program.
 * @param {ScopeOwner[]} owners - The scope owners of the program.
 * @param {SourceComment} comment - The comment.
 * @returns {{ node: SyntaxNode, symbol: string | null }} The innermost scope owner holding the comment, else the
 *   top-level statement that holds or follows it, an empty statement never counting, else the program.
 */
function findOwner(ast, owners, comment) {
  let best = null;
  for (const owner of owners) {
    const holds = owner.node.start <= comment.start && comment.end <= owner.node.end;
    if (holds && (best === null || owner.depth > best.depth)) {
      best = owner;
    }
  }
  if (best !== null) {
    return best;
  }
  for (const statement of ast.body) {
    // a stray semicolon is no statement a comment describes
    if (statement.type === TYPE_EMPTY) {
      continue;
    }
    const holds = statement.start <= comment.start && comment.end <= statement.end;
    if (holds || statement.start >= comment.end) {
      return { node: statement, symbol: null };
    }
  }
  return { node: ast, symbol: null };
}


/**
 * Describe one source text: its standalone comments and the owner of each.
 *
 * @param {string} text - Full text of the source file, without a byte order mark.
 * @returns {FileEntry} The entry of the file, `{ parsed: false }` when the text is not JavaScript or nests too
 *   deep to walk.
 * @throws {TypeError} If the syntax tree of the text holds a value of a kind the canonical form does not support.
 */
function describeSource(text) {
  try {
    const { ast, comments } = parseSource(text);
    const scopes = collectOwners(ast);
    /** @type {Map<SyntaxNode, Map<string | null, number>>} */
    const indexes = new Map();
    /** @type {Array<[string | null, string]>} */
    const owners = [];
    /** @type {Array<[number, boolean, string, number]>} */
    const rows = [];
    const lineOf = lineCounter(text);
    for (const comment of comments) {
      if (!standsAlone(text, comment)) {
        continue;
      }
      const owner = findOwner(ast, scopes, comment);
      // one node may own under two symbols: a class owns the comment above it with none, and the one in its body
      // with its own name
      let bySymbol = indexes.get(owner.node);
      if (bySymbol === undefined) {
        bySymbol = new Map();
        indexes.set(owner.node, bySymbol);
      }
      let index = bySymbol.get(owner.symbol);
      if (index === undefined) {
        index = owners.length;
        bySymbol.set(owner.symbol, index);
        const form = serialise(owner.node);
        const digest = crypto.createHash(DIGEST_HASH).update(form, DIGEST_INPUT).digest(DIGEST_FORM);
        owners.push([ owner.symbol, digest ]);
      }
      rows.push([ lineOf(comment.start), comment.isBlock, comment.body, index ]);
    }
    return { parsed: true, comments: rows, owners };
  }
  catch (error) {
    // a text that is not JavaScript, or a tree too deep to walk, is a file the helper cannot parse
    if (error instanceof SyntaxError || error instanceof RangeError) {
      return { parsed: false };
    }
    throw error;
  }
}


/**
 * Answer one request read from stdin.
 *
 * @param {string} raw - The request as JSON text.
 * @returns {{ files: FileEntry[] }} The answer to print.
 * @throws {SyntaxError} If the request is not valid JSON.
 * @throws {TypeError} If the request is not an object whose `sources` is a list of strings, or if the syntax tree
 *   of a source holds a value of a kind the canonical form does not support.
 */
function answer(raw) {
  /** @type {unknown} */
  const request = JSON.parse(raw);
  const sources = isRecord(request) ? request.sources : null;
  if (!isList(sources) || !sources.every(isText)) {
    throw new TypeError("the request must be an object whose `sources` is a list of strings");
  }
  return { files: sources.map((text) => describeSource(text)) };
}


/**
 * Run the helper: one request on stdin, one JSON line on stdout.
 *
 * Notes:
 *   - Writes one JSON line to stdout and sets `process.exitCode`.
 *   - Registers `data` and `end` listeners on `process.stdin`; the answer is written once the input ends.
 *   - On a Node below the floor, writes the error at once and registers no listener.
 */
function main() {
  const failure = checkFloor(process.versions.node);
  if (failure !== null) {
    process.stdout.write(`${JSON.stringify({ error: failure })}\n`);
    process.exitCode = EXIT_FAILED;
    return;
  }
  /** @type {Buffer[]} */
  const chunks = [];
  process.stdin.on(STREAM_DATA, (chunk) => chunks.push(Buffer.from(chunk)));
  process.stdin.on(STREAM_END, () => {
    try {
      process.stdout.write(`${JSON.stringify(answer(Buffer.concat(chunks).toString("utf8")))}\n`);
      process.exitCode = EXIT_OK;
    }
    catch (error) {
      const reason = error instanceof Error && error.message ? error.message : String(error);
      process.stdout.write(`${JSON.stringify({ error: `the parser helper failed: ${reason}` })}\n`);
      process.exitCode = EXIT_FAILED;
    }
  });
}


main();
