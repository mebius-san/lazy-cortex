const { BaseCheck } = require("./base-check.cjs");
const { Messages } = require("./messages.cjs");
const { SourceFile } = require("./source.cjs");
const { NodeType } = require("./types.cjs");

/**
 * @import { AstNode, NodeOf, SourcePoint } from "./types.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * Rules about the lines braces stand on.
 *
 * The opening brace of a block ends the line that opens the block, the body starts on the line below it, and the
 * closing brace stands on a line of its own; `else`, `catch` and `finally` start a line of their own below the
 * closing brace before them. A class is the one exception: the opening brace of its body stands alone on the line
 * under the class header, at the column of the word `class`, or of `export` when the class is exported; the brace
 * of a class expression is aligned with the indentation of the line the expression opens on. A block that stands
 * as a statement of its own, and the braces of a literal, are not judged.
 */
class BraceStyleCheck extends BaseCheck
{
  /**
   * Node types that wrap a class declaration in an export.
   *
   * @type {ReadonlySet<string>}
   */
  static EXPORT_TYPES = new Set([ NodeType.EXPORT_NAMED, NodeType.EXPORT_DEFAULT ]);

  // Character that opens a block.
  static OPENING = "{";

  // Keywords that open a clause below a closing brace.
  static KEYWORD_ELSE = "else";
  // Keyword that opens the handler of a `try`.
  static KEYWORD_CATCH = "catch";
  // Keyword that opens the clause that always runs.
  static KEYWORD_FINALLY = "finally";

  // Word a class finding names when the brace is aligned under the class itself.
  static WORD_CLASS = "the word 'class'";
  // Word a class finding names when the brace is aligned under the export of the class.
  static WORD_EXPORT = "the word 'export'";

  // Words a class finding uses when the brace is aligned with the line a class expression opens on.
  static WORD_LINE = "the indentation of the line that holds 'class'";

  // Name shown for a class that has none.
  static ANONYMOUS = "<anonymous>";

  // Pattern of a text made of whitespace only.
  static BLANK_RE = /^\s*$/;


  /**
   * Find the opening brace at or after a position.
   *
   * @param {SourcePoint} from - Position the search starts at.
   * @returns {SourcePoint} Position of the first opening brace found, or `from` itself when the file holds none
   *   after it.
   */
  #findOpening(from) {
    for (let line = from.line; line <= this._source.lines.length; line += 1) {
      // the first line is searched from the starting column, every further one from its start
      const skipped = line === from.line ? from.column : 0;
      const found = this._source.lineText(line).indexOf(BraceStyleCheck.OPENING, skipped);
      if (found >= 0) {
        return { line, column: found };
      }
    }
    return from;
  }


  /**
   * Judge the lines of one pair of braces.
   *
   * @param {SourcePoint} opening - Position of the opening brace.
   * @param {number} closingLine - Line of the closing brace.
   * @param {AstNode[]} children - Statements or members between the braces.
   * @param {object} [options]
   * @param {boolean} [options.isClass] - Whether the braces are those of a class body, whose opening brace has a
   *   rule of its own.
   */
  #checkPair(opening, closingLine, children, { isClass = false } = {}) {
    // the opening brace ends the line that opens the block
    const before = this._source.lineText(opening.line).slice(0, opening.column);
    if (!isClass && BraceStyleCheck.BLANK_RE.test(before)) {
      this._report(opening.line, Messages.IDS.BRACE_OPENING_LINE);
    }

    // guard: empty braces hold nothing to place
    const first = children.at(0);
    const last = children.at(-1);
    if (first === undefined || last === undefined) {
      return;
    }

    // the body starts below the opening brace and ends above the closing one
    if (first.loc.start.line === opening.line) {
      this._report(opening.line, Messages.IDS.BRACE_BODY_LINE);
    }
    if (last.loc.end.line === closingLine) {
      this._report(closingLine, Messages.IDS.BRACE_CLOSING_LINE);
    }
  }


  /**
   * Report a clause keyword that stands on the line of the closing brace before it.
   *
   * @param {AstNode} block - Block the clause follows.
   * @param {string} keyword - Keyword that opens the clause.
   */
  #checkClause(block, keyword) {
    // guard: a body that is not a block has no closing brace to share a line with
    if (block.type !== NodeType.BLOCK_STATEMENT) {
      return;
    }
    const { line, column } = block.loc.end;
    if (this._source.lineText(line).slice(column).trimStart().startsWith(keyword)) {
      this._report(line, Messages.IDS.BRACE_CLAUSE_LINE, { keyword });
    }
  }


  /**
   * Judge the opening brace of a class body.
   *
   * @param {NodeOf<"ClassBody">} classBody - Body of the class.
   */
  #checkClassBrace(classBody) {
    // guard: a class body always hangs on a class
    const classNode = this._source.parentOf(classBody);
    if (classNode === null || !SourceFile.isClass(classNode)) {
      return;
    }

    // an exported class aligns its brace with the export, a declared one with the word `class`, and a class
    // expression with the indentation of the line it opens on
    const holder = this._source.parentOf(classNode);
    const text = this._source.lineText(classNode.loc.start.line);
    let column = text.length - text.trimStart().length;
    let anchor = BraceStyleCheck.WORD_LINE;
    if (holder !== null && BraceStyleCheck.EXPORT_TYPES.has(holder.type)) {
      column = holder.loc.start.column;
      anchor = BraceStyleCheck.WORD_EXPORT;
    }
    else if (classNode.type === NodeType.CLASS_DECLARATION) {
      column = classNode.loc.start.column;
      anchor = BraceStyleCheck.WORD_CLASS;
    }

    // the header ends with the base class, with the name, or with the word `class` itself
    const headerEnd = (classNode.superClass ?? classNode.id ?? null)?.loc.end.line ?? classNode.loc.start.line;
    const opening = classBody.loc.start;
    if (opening.line !== headerEnd + 1 || opening.column !== column) {
      const name = classNode.id?.name ?? BraceStyleCheck.ANONYMOUS;
      this._report(opening.line, Messages.IDS.CLASS_BRACE, { name, anchor });
    }
  }


  /**
   * Judge one node that carries braces or a clause.
   *
   * @param {AstNode} node - Any node of the tree.
   */
  #checkNode(node) {
    switch (node.type) {
      // a block that belongs to a statement or a function; one that stands alone in a list is not judged
      case NodeType.BLOCK_STATEMENT:
        if (!this._source.isStatement(node)) {
          this.#checkPair(node.loc.start, node.loc.end.line, node.body);
        }
        break;

      // a static block opens after its keyword
      case NodeType.STATIC_BLOCK:
        this.#checkPair(this.#findOpening(node.loc.start), node.loc.end.line, node.body);
        break;

      // a class body, whose opening brace has a place of its own
      case NodeType.CLASS_BODY:
        this.#checkClassBrace(node);
        this.#checkPair(node.loc.start, node.loc.end.line, node.body, { isClass: true });
        break;

      // the braces of a switch open after what it switches over
      case NodeType.SWITCH_STATEMENT:
        this.#checkPair(this.#findOpening(node.discriminant.loc.end), node.loc.end.line, node.cases);
        break;

      // the clauses that follow a closing brace
      case NodeType.IF_STATEMENT:
        if (node.alternate !== null) {
          this.#checkClause(node.consequent, BraceStyleCheck.KEYWORD_ELSE);
        }
        break;

      case NodeType.TRY_STATEMENT:
        if (node.handler !== null) {
          this.#checkClause(node.block, BraceStyleCheck.KEYWORD_CATCH);
        }
        if (node.finalizer !== null) {
          this.#checkClause(node.handler?.body ?? node.block, BraceStyleCheck.KEYWORD_FINALLY);
        }
        break;

      // nothing else carries braces the rules place
      default:
        break;
    }
  }


  /**
   * Look for braces and clause keywords that stand on the wrong line.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      this.#checkNode(node);
    }
  }
}


module.exports = {
  BraceStyleCheck,
};
