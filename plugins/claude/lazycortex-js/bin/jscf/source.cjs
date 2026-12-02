// waiver: the vendored parser is one file kept byte-identical to its release, so it has no index to go through
const acorn = require("../vendor/acorn/acorn.js");

const { NodeType } = require("./types.cjs");

/**
 * @import { Options } from "../vendor/acorn/acorn.js"
 * @import { AstNode, ClassNode, FunctionNode, MemberNode, NodeOf, ProgramNode, SourcePoint } from "./types.cjs"
 */


/**
 * Receiver of each comment the parser meets.
 *
 * @callback CommentReceiver
 * @param {boolean} isBlock - Whether the comment is a block comment.
 * @param {string} body - Text between the comment delimiters.
 * @param {number} start - Offset of the comment in the file text.
 * @param {number} end - Offset just past the comment.
 * @param {SourcePoint} [startLoc] - Line and column the comment opens on, when the parser tracks locations.
 * @param {SourcePoint} [endLoc] - Line and column the comment closes on, when the parser tracks locations.
 */


// ----------------------------------------------------------------------------------------
/**
 * One comment of a source file, with the facts the checks ask about it.
 */
class SourceComment
{
  // First character of the text of a documentation block, the star that follows its opening.
  static DOC_LEAD = "*";

  // Pattern of a text made of whitespace only.
  static BLANK_RE = /^\s*$/;

  /**
   * Whether the comment is a block comment rather than a line comment.
   *
   * @type {boolean}
   */
  isBlock;

  /**
   * Text between the comment delimiters.
   *
   * @type {string}
   */
  text;

  /**
   * Line the comment opens on, counted from one.
   *
   * @type {number}
   */
  startLine;

  /**
   * Line the comment closes on, counted from one.
   *
   * @type {number}
   */
  endLine;

  /**
   * Offset just past the comment in the file text.
   *
   * @type {number}
   */
  end;

  /**
   * Whether nothing but whitespace precedes the comment on its first line.
   *
   * @type {boolean}
   */
  isLeading;

  /**
   * Text that follows the comment on its last line.
   *
   * @type {string}
   */
  after;


  /**
   * Record one comment the parser reported.
   *
   * @param {boolean} isBlock - Whether the comment is a block comment.
   * @param {string} text - Text between the delimiters.
   * @param {{ startLine: number, endLine: number, end: number }} span - Lines the comment covers and its end offset.
   * @param {object} [options]
   * @param {string} [options.before] - Text of its first line before it.
   * @param {string} [options.after] - Text of its last line after it.
   */
  constructor(isBlock, text, span, { before = "", after = "" } = {}) {
    // what the parser reported
    this.isBlock = isBlock;
    this.text = text;
    this.startLine = span.startLine;
    this.endLine = span.endLine;
    this.end = span.end;

    // what surrounds the comment on its own lines
    this.isLeading = SourceComment.BLANK_RE.test(before);
    this.after = after;
  }


  /**
   * Whether the comment is a documentation block.
   *
   * @type {boolean}
   */
  get isDoc() {
    return this.isBlock && this.text.startsWith(SourceComment.DOC_LEAD);
  }


  /**
   * Whether nothing but whitespace follows the comment on its last line.
   *
   * @type {boolean}
   */
  get isTrailingClean() {
    return SourceComment.BLANK_RE.test(this.after);
  }


  /**
   * Whether the comment fills its lines, with no code beside it.
   *
   * @type {boolean}
   */
  get isStandalone() {
    return this.isLeading && (!this.isBlock || this.isTrailingClean);
  }
}



// ----------------------------------------------------------------------------------------
/**
 * One parsed source file: its lines, comments and syntax tree, indexed for the checks.
 */
class SourceFile
{
  // Pattern of one line terminator, as the parser counts lines: a line feed, a carriage return alone or with the
  // line feed after it, the line separator and the paragraph separator. The lines of a file and the line numbers
  // of the syntax tree agree only while both end a line at the same characters.
  static LINE_BREAK_RE = /\r\n|[\n\r\u2028\u2029]/;

  // Opening of a hashbang line, which the parser reports like a comment.
  static HASHBANG = "#!";

  /**
   * Parse modes tried in order; a script may return at its top level, as a CommonJS file does.
   *
   * @type {ReadonlyArray<Readonly<Partial<Options>>>}
   */
  static PARSE_MODES = Object.freeze([
    Object.freeze({ sourceType: "module" }),
    Object.freeze({ sourceType: "script", allowReturnOutsideFunction: true }),
  ]);

  // Node fields that hold positions, never children.
  static POSITION_KEYS = new Set([ "type", "start", "end", "loc", "range" ]);

  /**
   * Node types that are functions.
   *
   * @type {ReadonlySet<string>}
   */
  static FUNCTION_TYPES = new Set([
    NodeType.FUNCTION_DECLARATION,
    NodeType.FUNCTION_EXPRESSION,
    NodeType.ARROW_FUNCTION,
  ]);

  /**
   * Node types that are classes.
   *
   * @type {ReadonlySet<string>}
   */
  static CLASS_TYPES = new Set([ NodeType.CLASS_DECLARATION, NodeType.CLASS_EXPRESSION ]);

  /**
   * Node types whose `body` list holds statements.
   *
   * @type {ReadonlySet<string>}
   */
  static BODY_OWNER_TYPES = new Set([
    NodeType.PROGRAM,
    NodeType.BLOCK_STATEMENT,
    NodeType.STATIC_BLOCK,
    NodeType.CLASS_BODY,
  ]);

  // Field that holds the statements of a block, a class body and the file itself.
  static BODY_KEY = "body";

  // Field that holds the statements of a switch clause.
  static CONSEQUENT_KEY = "consequent";

  // Prefix that marks a private name.
  static PRIVATE_PREFIX = "#";

  /**
   * Path of the file, as the run was given it.
   *
   * @type {string}
   */
  filePath;

  /**
   * Lines of the file, without their terminators.
   *
   * @type {string[]}
   */
  lines;

  /**
   * Root of the syntax tree.
   *
   * @type {ProgramNode}
   */
  ast;

  /**
   * Every comment of the file, in source order.
   *
   * @type {SourceComment[]}
   */
  comments = [];

  /**
   * Every node of the tree, parents before their children.
   *
   * @type {AstNode[]}
   */
  nodes = [];

  /**
   * Every statement and class member, parents before their children.
   *
   * @type {AstNode[]}
   */
  statements = [];

  /**
   * Parent of every node but the root.
   *
   * @type {Map<AstNode, AstNode>}
   */
  #parents = new Map();

  /**
   * Field of the parent every node hangs on.
   *
   * @type {Map<AstNode, string>}
   */
  #parentKeys = new Map();

  /**
   * Line comment of every line that carries one.
   *
   * @type {Map<number, SourceComment>}
   */
  #lineComments = new Map();

  /**
   * Block comment covering every line that lies inside one.
   *
   * @type {Map<number, SourceComment>}
   */
  #blockLines = new Map();

  /**
   * Lines that hold a comment and nothing else.
   *
   * @type {Set<number>}
   */
  #commentOnlyLines = new Set();

  /**
   * Lines whose opening text is the content of a template literal started above.
   *
   * @type {Set<number>}
   */
  #templateLines = new Set();

  /**
   * First line of the statement every statement line belongs to.
   *
   * @type {Map<number, number>}
   */
  #statementStarts = new Map();


  /**
   * Parse a source text and index it.
   *
   * @param {string} text - Full text of the file.
   * @param {string} filePath - Path of the file, as the run was given it.
   * @throws {SyntaxError} If the text parses neither as a module nor as a script.
   */
  constructor(text, filePath) {
    // the tree and the comments come from one parse
    this.filePath = filePath;
    this.lines = text.split(SourceFile.LINE_BREAK_RE);
    this.ast = this.#parse(text);

    // every lookup the checks make is prepared once
    this.#indexComments();
    this.#indexNodes();
    this.#indexStatements();
  }


  /**
   * Parse the text, as a module first and as a script when that fails.
   *
   * @param {string} text - Full text of the file.
   * @returns {ProgramNode} Root of the syntax tree.
   * @throws {SyntaxError} If the text parses neither way; the error of the module parse is thrown.
   */
  #parse(text) {
    let failure = null;
    for (const mode of SourceFile.PARSE_MODES) {
      // each attempt collects its own comments, so a failed one leaves none behind
      /** @type {SourceComment[]} */
      const collected = [];
      /** @type {CommentReceiver} */
      const onComment = (isBlock, body, start, end, startLoc, endLoc) => {
        // guard: a hashbang line reaches the callback like a comment and is not one
        if (start === 0 && text.startsWith(SourceFile.HASHBANG)) {
          return;
        }

        // guard: the parser is asked for locations, so a comment without them is not one it reported
        if (startLoc === undefined || endLoc === undefined) {
          return;
        }
        const around = {
          before: this.lineText(startLoc.line).slice(0, startLoc.column),
          after: this.lineText(endLoc.line).slice(endLoc.column),
        };
        const span = { startLine: startLoc.line, endLine: endLoc.line, end };
        collected.push(new SourceComment(isBlock, body, span, around));
      };
      try {
        /** @type {Options} */
        const options = { ecmaVersion: "latest", locations: true, allowHashBang: true, onComment, ...mode };
        const ast = acorn.parse(text, options);
        this.comments = collected;
        return SourceFile.#readNode(ast);
      }
      // the first failure is the one reported: a module is what the file is meant to be
      catch (error) {
        // guard: anything but a syntax error is a defect of the checker and travels on
        if (!(error instanceof SyntaxError)) {
          throw error;
        }
        failure ??= error;
      }
    }
    throw failure;
  }


  /**
   * Index the comments by the lines they touch.
   */
  #indexComments() {
    for (const comment of this.comments) {
      // a line comment is found by its line; it fills the line when nothing precedes it
      if (!comment.isBlock) {
        this.#lineComments.set(comment.startLine, comment);
        if (comment.isLeading) {
          this.#commentOnlyLines.add(comment.startLine);
        }
        continue;
      }

      // a block comment covers every line from its opening to its closing
      for (let line = comment.startLine; line <= comment.endLine; line += 1) {
        this.#blockLines.set(line, comment);
        const isFilled = (line > comment.startLine || comment.isLeading)
          && (line < comment.endLine || comment.isTrailingClean);
        if (isFilled) {
          this.#commentOnlyLines.add(line);
        }
      }
    }
  }


  /**
   * Tell whether a value found in the tree is a node.
   *
   * @param {unknown} value - Value held by a field of a node.
   * @returns {value is AstNode} `true` for an object that names its node type and carries its location.
   */
  static #isNode(value) {
    return typeof value === "object" && value !== null && "type" in value && typeof value.type === "string"
      && "loc" in value && typeof value.loc === "object" && value.loc !== null;
  }


  /**
   * Take the tree the parser built as a tree of nodes.
   *
   * @param {unknown} tree - Root the parser returned.
   * @returns {ProgramNode} The same root.
   * @throws {TypeError} If the parser returned something that is not the root of a tree.
   */
  static #readNode(tree) {
    // guard: the parser always returns the root node; anything else is a defect of the vendored copy
    if (!SourceFile.#isNode(tree) || tree.type !== NodeType.PROGRAM) {
      throw new TypeError("expected the parser to return the root of a tree, got something else");
    }
    return tree;
  }


  /**
   * Walk the tree once, recording every node, its parent and the lines template literals fill.
   */
  #indexNodes() {
    // an explicit stack keeps a deep tree from exhausting the call stack
    /** @type {AstNode[]} */
    const pending = [ this.ast ];
    while (pending.length > 0) {
      // guard: the stack was just seen to hold a node
      const node = pending.pop();
      if (node === undefined) {
        break;
      }
      this.nodes.push(node);

      // the lines below the first line of a template literal open with its content, not with code
      if (node.type === NodeType.TEMPLATE_LITERAL) {
        for (let line = node.loc.start.line + 1; line <= node.loc.end.line; line += 1) {
          this.#templateLines.add(line);
        }
      }

      // children are pushed in reverse, so they pop in source order
      /** @type {AstNode[]} */
      const children = [];
      for (const key of Object.keys(node)) {
        // guard: position fields hold no children
        if (SourceFile.POSITION_KEYS.has(key)) {
          continue;
        }
        /** @type {unknown} */
        const held = Reflect.get(node, key);
        /** @type {unknown[]} */
        const items = Array.isArray(held) ? held : [ held ];
        for (const child of items) {
          if (SourceFile.#isNode(child)) {
            this.#parents.set(child, node);
            this.#parentKeys.set(child, key);
            children.push(child);
          }
        }
      }
      pending.push(...children.reverse());
    }
  }


  /**
   * Record the statements of the file and the lines each one owns.
   */
  #indexStatements() {
    // parents come first, so the lines of a nested statement end up with the inner start
    for (const node of this.nodes) {
      // guard: only statements and class members own lines
      if (!this.isStatement(node)) {
        continue;
      }
      this.statements.push(node);
      for (let line = node.loc.start.line; line <= this.ownLastLine(node); line += 1) {
        this.#statementStarts.set(line, node.loc.start.line);
      }
    }
  }


  /**
   * Tell whether a node is a function.
   *
   * @param {AstNode} node - Node to test.
   * @returns {node is FunctionNode} `true` for a function declaration, a function expression and an arrow
   *   function.
   */
  static isFunction(node) {
    return SourceFile.FUNCTION_TYPES.has(node.type);
  }


  /**
   * Tell whether a node is a class.
   *
   * @param {AstNode} node - Node to test.
   * @returns {node is ClassNode} `true` for a class declaration and a class expression.
   */
  static isClass(node) {
    return SourceFile.CLASS_TYPES.has(node.type);
  }


  /**
   * Read the name a class member or an object property is declared under.
   *
   * @param {MemberNode | NodeOf<"Property">} member - A method definition, a field definition or a property.
   * @returns {string | null} The name, with its `#` when private, or `null` for a computed key.
   */
  static memberName(member) {
    // guard: a computed key has no name the checks can read
    if (member.computed) {
      return null;
    }

    // a private name is spelled with its prefix, as the source spells it
    if (member.key.type === NodeType.PRIVATE_IDENTIFIER) {
      return `${SourceFile.PRIVATE_PREFIX}${member.key.name}`;
    }
    return member.key.type === NodeType.IDENTIFIER ? member.key.name : null;
  }


  /**
   * Tell whether a node sits in a statement list or a class body.
   *
   * @param {AstNode} node - Node to test.
   * @returns {boolean} `true` for a statement of a block, a member of a class body and a statement of a switch
   *   clause.
   */
  isStatement(node) {
    // guard: the root has no parent to be listed in
    const parent = this.parentOf(node);
    if (parent === null) {
      return false;
    }

    // a statement hangs on the list of a block, a class body or a switch clause
    const key = this.keyOf(node);
    return (key === SourceFile.BODY_KEY && SourceFile.BODY_OWNER_TYPES.has(parent.type))
      || (key === SourceFile.CONSEQUENT_KEY && parent.type === NodeType.SWITCH_CASE);
  }


  /**
   * Find the last line of a statement's own text, the statements nested in it left out.
   *
   * @param {AstNode} node - A statement or a class member.
   * @returns {number} Last line of a simple statement, or of the header of a compound one.
   */
  ownLastLine(node) {
    switch (node.type) {
      // an export owns what the declaration it carries owns
      case NodeType.EXPORT_NAMED:
      case NodeType.EXPORT_DEFAULT:
        return node.declaration !== null && node.declaration !== undefined
          ? this.ownLastLine(node.declaration)
          : node.loc.end.line;

      // a header ends on the line that opens the body
      case NodeType.FUNCTION_DECLARATION:
      case NodeType.CLASS_DECLARATION:
      case NodeType.FOR_STATEMENT:
      case NodeType.FOR_IN_STATEMENT:
      case NodeType.FOR_OF_STATEMENT:
      case NodeType.WHILE_STATEMENT:
      case NodeType.DO_WHILE_STATEMENT:
      case NodeType.LABELED_STATEMENT:
        return node.body.loc.start.line;

      case NodeType.METHOD_DEFINITION:
        return node.value.body.loc.start.line;

      case NodeType.IF_STATEMENT:
        return node.consequent.loc.start.line;

      case NodeType.TRY_STATEMENT:
        return node.block.loc.start.line;

      case NodeType.SWITCH_STATEMENT:
        return node.discriminant.loc.end.line;

      case NodeType.BLOCK_STATEMENT:
      case NodeType.STATIC_BLOCK:
        return node.loc.start.line;

      // a simple statement owns every line it spans
      default:
        return node.loc.end.line;
    }
  }


  /**
   * Find the parent of a node.
   *
   * @param {AstNode} node - Node to look up.
   * @returns {AstNode | null} The parent, or `null` for the root.
   */
  parentOf(node) {
    return this.#parents.get(node) ?? null;
  }


  /**
   * Find the field of its parent a node hangs on.
   *
   * @param {AstNode} node - Node to look up.
   * @returns {string | null} The field name, or `null` for the root.
   */
  keyOf(node) {
    return this.#parentKeys.get(node) ?? null;
  }


  /**
   * Walk from a node up to the root.
   *
   * @param {AstNode} node - Node the walk starts above.
   * @yields {AstNode} Each ancestor, the nearest first.
   */
  *listAncestors(node) {
    let curr = this.parentOf(node);
    while (curr !== null) {
      yield curr;
      curr = this.parentOf(curr);
    }
  }


  /**
   * Find the nearest function around a node.
   *
   * @param {AstNode} node - Node to look up.
   * @returns {FunctionNode | null} The innermost enclosing function, or `null` at module level.
   */
  functionAround(node) {
    for (const ancestor of this.listAncestors(node)) {
      if (SourceFile.isFunction(ancestor)) {
        return ancestor;
      }
    }
    return null;
  }


  /**
   * Read a line of the file.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {string} Text of the line, or an empty string outside the file.
   */
  lineText(line) {
    return this.lines[line - 1] ?? "";
  }


  /**
   * Tell whether a line is blank.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {boolean} `true` for a line of whitespace that is not content of a template literal.
   */
  isBlank(line) {
    return SourceComment.BLANK_RE.test(this.lineText(line)) && !this.#templateLines.has(line);
  }


  /**
   * Tell whether a line holds a comment and nothing else.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {boolean} `true` for a line filled by a line comment or lying inside a block comment.
   */
  isCommentOnly(line) {
    return this.#commentOnlyLines.has(line);
  }


  /**
   * Tell whether a line opens with content of a template literal started above it.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {boolean} `true` when the start of the line is not code.
   */
  isTemplateLine(line) {
    return this.#templateLines.has(line);
  }


  /**
   * Find the line comment of a line.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {SourceComment | null} The comment, or `null` when the line carries none.
   */
  lineCommentAt(line) {
    return this.#lineComments.get(line) ?? null;
  }


  /**
   * Find the block comment a line lies inside.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {SourceComment | null} The comment, or `null` when the line lies in none.
   */
  blockCommentAt(line) {
    return this.#blockLines.get(line) ?? null;
  }


  /**
   * Find where the comments glued above a line begin.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {number} First line of the run of comment-only lines ending directly above, or `line` without one.
   */
  leadStart(line) {
    let top = line;
    while (top > 1 && this.isCommentOnly(top - 1)) {
      top -= 1;
    }
    return top;
  }


  /**
   * Count the blank lines directly above a line.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {number} Length of the run of blank lines that ends directly above the line.
   */
  countBlankAbove(line) {
    let count = 0;
    while (line - count > 1 && this.isBlank(line - count - 1)) {
      count += 1;
    }
    return count;
  }


  /**
   * Find the documentation block glued above a line.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {SourceComment | null} The documentation block that ends directly above, or `null` without one.
   */
  docBlockAbove(line) {
    const block = this.blockCommentAt(line - 1);
    return block !== null && block.isDoc && block.isStandalone && block.endLine === line - 1 ? block : null;
  }


  /**
   * Count the blank lines between two lines, comments left out.
   *
   * @param {number} afterLine - Line the gap starts below.
   * @param {number} beforeLine - Line the gap ends above.
   * @returns {number} Number of blank lines strictly between the two.
   */
  countBlankBetween(afterLine, beforeLine) {
    let count = 0;
    for (let line = afterLine + 1; line < beforeLine; line += 1) {
      if (this.isBlank(line)) {
        count += 1;
      }
    }
    return count;
  }


  /**
   * Find the first line of the statement a line belongs to.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {number | null} First line of the statement, or `null` for a line no statement owns.
   */
  statementStartOf(line) {
    return this.#statementStarts.get(line) ?? null;
  }
}


module.exports.SourceComment = SourceComment;
module.exports.SourceFile = SourceFile;
