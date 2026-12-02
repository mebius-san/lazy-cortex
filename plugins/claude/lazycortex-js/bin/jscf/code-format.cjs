const { BaseCheck } = require("./base-check.cjs");
const { CommentPlacement } = require("./comment-forms.cjs");
const { Messages } = require("./messages.cjs");
const { SourceFile } = require("./source.cjs");
const { SyntaxShapes } = require("./syntax-shapes.cjs");
const { NodeType } = require("./types.cjs");

/**
 * @import { SourceComment } from "./source.cjs"
 * @import { AstNode, NodeOf } from "./types.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * Rule that a line of code or of a comment stays within the line-length limit.
 *
 * A line carrying a URL and the content lines of a template literal cannot be wrapped and are not measured; the
 * lines of a documentation block are measured by the documentation rules.
 */
class LineLengthCheck extends BaseCheck
{
  // URL schemes whose lines are exempt from the limit.
  static URL_SCHEMES = Object.freeze([ "http://", "https://", "file://" ]);


  /**
   * Whether the settings switch the rule on.
   *
   * @override
   * @type {boolean}
   */
  get isEnabled() {
    return this._config.check_line_length !== false;
  }


  /**
   * Look for code lines longer than the limit.
   *
   * @override
   */
  run() {
    const limit = Number(this._config.max_line_length);
    for (const [ idx, text ] of this._source.lines.entries()) {
      // guard: documentation blocks, template content and URL lines are not measured
      const line = idx + 1;
      const isDocLine = this._source.isCommentOnly(line) && (this._source.blockCommentAt(line)?.isDoc ?? false);
      const isExempt = isDocLine || this._source.isTemplateLine(line)
        || LineLengthCheck.URL_SCHEMES.some((scheme) => text.includes(scheme));
      if (isExempt) {
        continue;
      }

      // a line is as long as the characters it shows, a surrogate pair counting once
      const length = [ ...text ].length;
      if (length > limit) {
        this._report(line, Messages.IDS.LINE_TOO_LONG, { limit, length });
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that indentation is made of spaces, two to a step.
 *
 * A statement that opens its line stands two spaces deeper than the line that opens the block around it. A
 * continuation line is free to align, so on any other line only a tab and a lone leading space are reported.
 * The inner lines of a block comment and the content lines of a template literal are not code and are skipped.
 */
class IndentationCheck extends BaseCheck
{
  // Character that must not open a line.
  static TAB = "\t";

  // Pattern that captures the spaces a line opens with.
  static LEADING_SPACES_RE = /^ */;

  // Number of spaces of one indentation step.
  static STEP = 2;

  // Pattern of a line that opens with an operator, where the block of a function inside takes its indent from
  // the expression and not from the line.
  static OPERATOR_START_RE = /^\s*[?:&|+\-*/%<>=!,]/;


  /**
   * Find the line whose indent the statements of a block are measured from.
   *
   * @param {AstNode} node - A statement, a class member or a `case` clause.
   * @returns {number | null} The line that opens the construct around the node, or `null` at the top of the file.
   */
  #baseLineOf(node) {
    // guard: the statements of the program stand at the margin
    const holder = this._source.parentOf(node);
    if (holder === null || holder.type === NodeType.PROGRAM) {
      return null;
    }

    // guard: whatever holds statements below the program hangs on a construct of its own
    const owner = this._source.parentOf(holder);
    if (owner === null) {
      return null;
    }

    // a `case` holds its own statements and hangs on its `switch`; a class body hangs on its class
    if (holder.type !== NodeType.BLOCK_STATEMENT) {
      return (holder.type === NodeType.CLASS_BODY ? owner : holder).loc.start.line;
    }

    // a bare block opens itself; a method body opens where the member starts, not at its parameter list
    if (this._source.isStatement(holder)) {
      return holder.loc.start.line;
    }
    const member = SourceFile.isFunction(owner) ? this._source.parentOf(owner) : null;
    const isMember = member !== null
      && (member.type === NodeType.METHOD_DEFINITION || member.type === NodeType.PROPERTY);
    return (isMember && member !== null ? member : owner).loc.start.line;
  }


  /**
   * Report the statements that open their line at another depth than their block gives them.
   */
  #checkDepth() {
    for (const node of this._source.nodes) {
      // guard: only a statement, a member or a `case` that opens its line has a depth of its own
      const { line, column } = node.loc.start;
      const isJudged = this._source.isStatement(node) || node.type === NodeType.SWITCH_CASE;
      if (!isJudged || this._source.lineText(line).slice(0, column).trim() !== "") {
        continue;
      }

      // guard: a base line that opens with a tab or an operator gives no depth to measure from
      const baseLine = this.#baseLineOf(node);
      const baseText = baseLine === null ? "" : this._source.lineText(baseLine);
      if (baseText.startsWith(IndentationCheck.TAB) || IndentationCheck.OPERATOR_START_RE.test(baseText)) {
        continue;
      }
      const baseIndent = (IndentationCheck.LEADING_SPACES_RE.exec(baseText) ?? [ "" ])[0].length;
      const expected = baseLine === null ? 0 : baseIndent + IndentationCheck.STEP;

      // a tab and a lone space have findings of their own
      const isSpaced = !this._source.lineText(line).startsWith(IndentationCheck.TAB) && column !== 1;
      if (isSpaced && column !== expected) {
        this._report(line, Messages.IDS.INDENT_DEPTH, { expected, found: column });
      }
    }
  }


  /**
   * Look for statements at a wrong depth, tab-indented lines and lines indented by a single space.
   *
   * @override
   */
  run() {
    this.#checkDepth();
    for (const [ idx, text ] of this._source.lines.entries()) {
      // guard: blank lines, comment bodies and template content carry no indentation to judge
      const line = idx + 1;
      const block = this._source.blockCommentAt(line);
      const isInsideBlock = block !== null && block.startLine < line;
      if (text.trim() === "" || isInsideBlock || this._source.isTemplateLine(line)) {
        continue;
      }

      // a tab gets its own finding instead of the width check
      if (text.startsWith(IndentationCheck.TAB)) {
        this._report(line, Messages.IDS.INDENT_TABS);
        continue;
      }
      if ((IndentationCheck.LEADING_SPACES_RE.exec(text) ?? [ "" ])[0].length === 1) {
        this._report(line, Messages.IDS.INDENT_ONE_SPACE);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that an object destructuring pattern is padded inside its braces.
 *
 * On one line, one space follows the opening brace and one precedes the closing brace; an empty pattern has
 * none. In a pattern that spans several lines a brace that shares its line with a property is set apart from it
 * by a space; how such a pattern is laid out over its lines is left to the signature rules.
 */
class PatternSpacingCheck extends BaseCheck
{
  // Text of an empty pattern.
  static EMPTY = "{}";

  // Pattern of the text of a padded one-line pattern: one space inside each brace.
  static PADDED_RE = /^\{ \S(?:.*\S)? \}$/;

  // Pattern of the text after an opening brace, and before a closing one, that sets the brace apart.
  static APART_AFTER_RE = /^(?:\s|$)/;

  // Pattern of the text before a closing brace that sets the brace apart.
  static APART_BEFORE_RE = /(?:\s|^)$/;


  /**
   * Look for destructuring patterns with missing or extra spaces inside their braces.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      // guard: only an object pattern is judged here
      if (node.type !== NodeType.OBJECT_PATTERN) {
        continue;
      }

      // a pattern on one line has exactly one space inside each brace, or none when it is empty
      const { start, end } = node.loc;
      if (start.line === end.line) {
        const text = this._source.lineText(start.line).slice(start.column, end.column);
        const isWellFormed = node.properties.length === 0
          ? text === PatternSpacingCheck.EMPTY
          : PatternSpacingCheck.PADDED_RE.test(text);
        if (!isWellFormed) {
          this._report(start.line, Messages.IDS.PATTERN_BRACE_SPACING);
        }
        continue;
      }

      // a wrapped pattern keeps each brace apart from the property beside it
      if (!PatternSpacingCheck.APART_AFTER_RE.test(this._source.lineText(start.line).slice(start.column + 1))) {
        this._report(start.line, Messages.IDS.PATTERN_BRACE_SPACING);
      }
      if (!PatternSpacingCheck.APART_BEFORE_RE.test(this._source.lineText(end.line).slice(0, end.column - 1))) {
        this._report(end.line, Messages.IDS.PATTERN_BRACE_SPACING);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a long string is written as literals joined inside parentheses.
 *
 * A template literal that spans several lines and interpolates nothing is a plain string in the wrong form, and
 * a concatenation of string literals that spans several lines stands inside parentheses. A tagged template is
 * read by its tag and is left alone.
 */
class LongStringCheck extends BaseCheck
{
  // Node type of a template literal handed to a tag function.
  static TAGGED_TYPE = "TaggedTemplateExpression";

  // Operator that joins strings.
  static PLUS = "+";

  // Characters that enclose an expression in parentheses.
  static PAREN_OPEN = "(";

  // Character that closes the parentheses around an expression.
  static PAREN_CLOSE = ")";

  // Pattern of the last character of a text that is not whitespace.
  static LAST_CHAR_RE = /\S(?=\s*$)/;

  // Pattern of the first character of a text that is not whitespace.
  static FIRST_CHAR_RE = /\S/;

  // Width of the fence that opens a comment, and of the one that closes a block comment.
  static FENCE_WIDTH = 2;


  /**
   * Tell whether a node is a concatenation.
   *
   * @param {AstNode | null} node - Any node, or none.
   * @returns {node is NodeOf<"BinaryExpression">} `true` for a binary expression joined by `+`.
   */
  static isConcat(node) {
    return node !== null && node.type === NodeType.BINARY_EXPRESSION && node.operator === LongStringCheck.PLUS;
  }


  /**
   * Tell whether a concatenation joins at least one string literal.
   *
   * @param {AstNode} node - A concatenation.
   * @returns {boolean} `true` when one of the joined operands is a string or a template literal.
   */
  static joinsString(node) {
    // the operands of a chain hang on its left side, the last one on its right
    /** @type {AstNode[]} */
    const operands = [];
    /** @type {AstNode} */
    let chain = node;
    while (LongStringCheck.isConcat(chain)) {
      operands.push(chain.right);
      chain = chain.left;
    }
    operands.push(chain);
    return operands.some((operand) => operand.type === NodeType.TEMPLATE_LITERAL
      || (operand.type === NodeType.LITERAL && typeof operand.value === "string"));
  }


  /**
   * Give the code of a line, every comment on it blanked out.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {string} The line with each character of a comment replaced by a space, as long as the line.
   */
  #codeOf(line) {
    const text = this._source.lineText(line);
    let code = text;
    for (const comment of this._source.comments) {
      // guard: only a comment that touches the line hides part of it
      if (comment.startLine > line || comment.endLine < line) {
        continue;
      }

      // a comment ends where the text after it begins; on its first line it opens its first text line and its
      // fences before that end, two fences when it closes on the same line
      const endColumn = comment.endLine === line ? text.length - comment.after.length : text.length;
      const fences = comment.isBlock && comment.startLine === comment.endLine
        ? LongStringCheck.FENCE_WIDTH * 2
        : LongStringCheck.FENCE_WIDTH;
      const firstText = comment.text.split(SourceFile.LINE_BREAK_RE)[0];
      const startColumn = comment.startLine === line ? endColumn - firstText.length - fences : 0;
      code = code.slice(0, startColumn) + " ".repeat(endColumn - startColumn) + code.slice(endColumn);
    }
    return code;
  }


  /**
   * Find the character that stands before a position, whitespace, line breaks and comments left out.
   *
   * @param {{ line: number, column: number }} point - Position in the file.
   * @returns {string} The character, or an empty string at the top of the file.
   */
  #charBefore(point) {
    let text = this.#codeOf(point.line).slice(0, point.column);
    for (let line = point.line - 1; line >= 1 && text.trim() === ""; line -= 1) {
      text = this.#codeOf(line);
    }
    return LongStringCheck.LAST_CHAR_RE.exec(text)?.[0] ?? "";
  }


  /**
   * Find the character that stands after a position, whitespace, line breaks and comments left out.
   *
   * @param {{ line: number, column: number }} point - Position in the file.
   * @returns {string} The character, or an empty string at the end of the file.
   */
  #charAfter(point) {
    let text = this.#codeOf(point.line).slice(point.column);
    for (let line = point.line + 1; line <= this._source.lines.length && text.trim() === ""; line += 1) {
      text = this.#codeOf(line);
    }
    return LongStringCheck.FIRST_CHAR_RE.exec(text)?.[0] ?? "";
  }


  /**
   * Look for plain template literals over several lines and for wrapped concatenations without parentheses.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      // guard: only what spans several lines is a long string
      const { start, end } = node.loc;
      if (start.line === end.line) {
        continue;
      }

      // a template literal is for interpolation; a tag reads its template its own way
      const parent = this._source.parentOf(node);
      const isPlainTemplate = node.type === NodeType.TEMPLATE_LITERAL && node.expressions.length === 0
        && parent?.type !== LongStringCheck.TAGGED_TYPE;
      if (isPlainTemplate) {
        this._reportUnlessWaived(start.line, Messages.IDS.TEMPLATE_MULTILINE_PLAIN);
      }

      // guard: only the whole chain of a string concatenation is judged, once
      const isWholeChain = LongStringCheck.isConcat(node) && !LongStringCheck.isConcat(parent)
        && LongStringCheck.joinsString(node);
      if (!isWholeChain) {
        continue;
      }
      const isEnclosed = this.#charBefore(start) === LongStringCheck.PAREN_OPEN
        && this.#charAfter(end) === LongStringCheck.PAREN_CLOSE;
      if (!isEnclosed) {
        this._report(start.line, Messages.IDS.CONCAT_NO_PARENTHESES);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a `catch` clause never swallows an error into an empty body.
 */
class SilentCatchCheck extends BaseCheck
{
  /**
   * Look for `catch` clauses whose body holds no statement.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      const isSilent = node.type === NodeType.CATCH_CLAUSE && node.body.body.length === 0;
      if (isSilent && !this._waivers.has(node.loc.start.line)) {
        this._report(node.loc.start.line, Messages.IDS.SILENT_CATCH);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a comment silencing a linter or the type checker carries a waiver and names what it silences.
 *
 * A directive that silences every rule of a whole file, or that stays silent once its error is gone, is reported
 * whatever waiver stands beside it; a file-wide linter directive that names its rules is lifted by a waiver like
 * any other.
 */
class SuppressionCheck extends BaseCheck
{
  // Pattern of a comment text that opens with a suppression directive.
  static DIRECTIVE_RE = /^\*?\s*(eslint-disable(?:-next-line|-line)?|@ts-ignore|@ts-expect-error|@ts-nocheck)\b/;

  // Directives that are never written.
  static BANNED = new Set([ "@ts-ignore", "@ts-nocheck" ]);

  // Linter directive that covers the rest of the file.
  static FILE_WIDE = "eslint-disable";

  // Linter directives, each of which names the rules it silences.
  static RULE_FORMS = new Set([ "eslint-disable", "eslint-disable-line", "eslint-disable-next-line" ]);

  // Pattern of the text after a linter directive that names a rule; a `--` opens the reason, not a rule.
  static RULE_RE = /^\s+(?!--)[^\s*]/;


  /**
   * Look for suppression directives that are banned, name no rule, or have no waiver.
   *
   * @override
   */
  run() {
    for (const comment of this._source.comments) {
      // guard: a comment that opens with no directive suppresses nothing
      const match = SuppressionCheck.DIRECTIVE_RE.exec(comment.text);
      if (match === null) {
        continue;
      }

      // a directive no waiver lifts
      const directive = match[1];
      const hasRule = SuppressionCheck.RULE_RE.test(comment.text.slice(match[0].length));
      if (SuppressionCheck.BANNED.has(directive) || (directive === SuppressionCheck.FILE_WIDE && !hasRule)) {
        this._report(comment.startLine, Messages.IDS.SUPPRESSION_BANNED, { directive });
        continue;
      }

      // a line directive silences the rule it names, never every rule
      if (SuppressionCheck.RULE_FORMS.has(directive) && !hasRule) {
        this._report(comment.startLine, Messages.IDS.SUPPRESSION_NO_RULE, { directive });
      }
      this._reportUnlessWaived(comment.startLine, Messages.IDS.SUPPRESSION, { directive });
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a `// noinspection` line stands alone and is explained on the next line.
 *
 * The IDE reads the directive only when nothing follows the inspection names, so the explanation is a comment
 * line of its own directly below.
 */
class NoinspectionCheck extends BaseCheck
{
  // Pattern of the text of a comment that opens with the directive.
  static DIRECTIVE_RE = /^\s*noinspection\b/;

  // Pattern of the text of a comment that holds the directive, its inspection names and nothing else.
  static STANDALONE_RE = /^\s*noinspection [A-Za-z0-9_]+(?:,\s?[A-Za-z0-9_]+)*\s*$/;


  /**
   * Look for directives with text beside them and for directives nothing explains.
   *
   * @override
   */
  run() {
    for (const comment of this._source.comments) {
      // guard: only a comment that opens with the directive is judged
      if (!NoinspectionCheck.DIRECTIVE_RE.test(comment.text)) {
        continue;
      }

      // the directive fills a line comment of its own
      const isStandalone = !comment.isBlock && comment.isLeading
        && NoinspectionCheck.STANDALONE_RE.test(comment.text);
      if (!isStandalone) {
        this._report(comment.startLine, Messages.IDS.NOINSPECTION_NOT_STANDALONE);
        continue;
      }

      // the explanation is the comment line directly below, and a directive explains nothing
      const below = comment.startLine + 1;
      const reason = this._source.isCommentOnly(below) ? this._source.lineCommentAt(below) : null;
      const hasReason = reason !== null && reason.text.trim() !== ""
        && !PurposeCommentCheck.DIRECTIVE_RE.test(reason.text);
      if (!hasReason) {
        this._report(comment.startLine, Messages.IDS.NOINSPECTION_NO_REASON);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that prose marks inline code with single backticks.
 *
 * Only comments and documentation blocks are read: in code a pair of backticks is an empty template literal.
 */
class DoubleBacktickCheck extends BaseCheck
{
  // Pattern of exactly two backticks, a longer run being a code fence.
  static PAIR_RE = /(?<!`)``(?!`)/;


  /**
   * Look for comment lines that carry a pair of backticks.
   *
   * @override
   */
  run() {
    for (const comment of this._source.comments) {
      for (const [ idx, text ] of comment.text.split(SourceFile.LINE_BREAK_RE).entries()) {
        if (DoubleBacktickCheck.PAIR_RE.test(text)) {
          this._report(comment.startLine + idx, Messages.IDS.DOUBLE_BACKTICK);
        }
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a one-line marker states its clause.
 *
 * The markers are `opt:`, `limit:`, `guard:`, `Decision:` and `waiver:`. A `Decision:` clause links a record
 * only by a qualified token.
 */
class MarkerClauseCheck extends BaseCheck
{
  // Pattern of a marker whose colon ends the comment.
  static EMPTY_RE = /^\s*(opt|limit|guard|Decision|waiver):\s*$/;

  // Pattern of a `Decision:` clause that opens with a record number no path qualifies.
  static BARE_LINK_RE = /^\s*Decision:\s*#?(D-\d+)\b/;


  /**
   * Look for markers that carry no clause and for decision links that resolve to nothing.
   *
   * @override
   */
  run() {
    for (const comment of this._source.comments) {
      // guard: only a line comment carries a marker
      if (comment.isBlock) {
        continue;
      }
      const empty = MarkerClauseCheck.EMPTY_RE.exec(comment.text);
      if (empty !== null) {
        this._report(comment.startLine, Messages.IDS.MARKER_NO_CLAUSE, { marker: empty[1] });
      }

      // a record number alone names no record
      const link = MarkerClauseCheck.BARE_LINK_RE.exec(comment.text);
      if (link !== null) {
        this._report(comment.startLine, Messages.IDS.DECISION_BARE_LINK, { link: link[1] });
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a declared cache names, in an `opt:` marker, what keeps it valid.
 *
 * Two shapes are recognised: a class field or module-level binding whose name has `cache`, `caches`, `cached`,
 * `memo` or `memoized` among its words, and a statement that calls a function or method named `memoize` or `memo`.
 */
class CacheMarkerCheck extends BaseCheck
{
  // Pattern of the text of an `opt:` marker that carries a clause.
  static OPT_RE = /^\s*opt:\s*\S/;

  // Pattern that splits a name into its words: at its separators, where a lower-case letter or a digit meets a
  // capital, and where a run of capitals meets a capitalised word.
  static WORD_SPLIT_RE = /[_#$]+|(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])/;

  // Words that mark a name as the name of a cache.
  static HOLDER_WORDS = new Set([ "cache", "caches", "cached", "memo", "memoized" ]);

  // Names of the functions that turn another function into a cache.
  static WRAPPER_NAMES = new Set([ "memoize", "memo" ]);


  /**
   * Tell whether a name reads as the name of a cache.
   *
   * @param {string} name - Name of a field or binding.
   * @returns {boolean} `true` when one of the words of the name marks a cache.
   */
  static isCacheName(name) {
    /** @type {(word: string) => boolean} */
    const isHolder = (word) => CacheMarkerCheck.HOLDER_WORDS.has(word.toLowerCase());
    return name.split(CacheMarkerCheck.WORD_SPLIT_RE).some(isHolder);
  }


  /**
   * Tell whether the comments glued above a line carry an `opt:` marker with a clause.
   *
   * @param {number} line - Line the comments sit above.
   * @returns {boolean} `true` when one of those comment lines is such a marker.
   */
  #hasOptAbove(line) {
    for (let prev = line - 1; prev >= 1 && this._source.isCommentOnly(prev); prev -= 1) {
      const comment = this._source.lineCommentAt(prev);
      if (comment !== null && CacheMarkerCheck.OPT_RE.test(comment.text)) {
        return true;
      }
    }
    return false;
  }


  /**
   * Name the cache a node declares or builds.
   *
   * @param {AstNode} node - Any node of the tree.
   * @returns {string | null} Name of the class field or module-level binding that reads as a cache, name of the
   *   memoizing function a call names, or `null` for a node that is neither.
   */
  #cacheNameOf(node) {
    // a call of a memoizing function builds a cache wherever it stands
    if (node.type === NodeType.CALL_EXPRESSION) {
      const callee = node.callee.type === NodeType.MEMBER_EXPRESSION ? node.callee.property : node.callee;
      const called = callee.type === NodeType.IDENTIFIER || callee.type === NodeType.PRIVATE_IDENTIFIER
        ? callee.name
        : null;
      return called !== null && CacheMarkerCheck.WRAPPER_NAMES.has(called) ? called : null;
    }

    // a class field holds state for the lifetime of an instance or of the class, a module binding for the module's
    let name = null;
    if (node.type === NodeType.PROPERTY_DEFINITION) {
      name = SourceFile.memberName(node);
    }
    else if (node.type === NodeType.VARIABLE_DECLARATOR && this._source.functionAround(node) === null) {
      name = node.id.type === NodeType.IDENTIFIER ? node.id.name : null;
    }
    return name !== null && CacheMarkerCheck.isCacheName(name) ? name : null;
  }


  /**
   * Look for caches declared without an `opt:` clause.
   *
   * @override
   */
  run() {
    const reported = new Set();
    for (const node of this._source.nodes) {
      // guard: only a cache needs the marker
      const name = this.#cacheNameOf(node);
      if (name === null) {
        continue;
      }

      // the marker stands in the comments above the statement that declares the cache; one finding per statement
      const line = this._source.statementStartOf(node.loc.start.line) ?? node.loc.start.line;
      if (!reported.has(line) && !this.#hasOptAbove(line)) {
        reported.add(line);
        this._report(line, Messages.IDS.CACHE_NO_OPT, { name });
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a `Contract:` block has the canonical shape and stands inside a body.
 *
 * The marker line carries nothing after its colon, the guarantee follows on the next comment line and opens with
 * a capital, and the block stands in the body of a function or of a class.
 */
class ContractBodyCheck extends BaseCheck
{
  // Pattern of the text of a `Contract:` marker, capturing what follows its colon.
  static MARKER_RE = /^\s*Contract:(.*)$/;

  // Name of the marker, as a finding shows it.
  static MARKER_NAME = "Contract";

  // Pattern of a text that opens with a lower-case letter.
  static LOWER_START_RE = /^\s*\p{Ll}/u;


  /**
   * Look for `Contract:` markers with text beside them, with no guarantee below them, or outside every body.
   *
   * @override
   */
  run() {
    const placement = new CommentPlacement(this._source);
    for (const comment of this._source.comments) {
      // guard: only a line comment that opens with the marker is a contract block
      const match = comment.isBlock ? null : ContractBodyCheck.MARKER_RE.exec(comment.text);
      if (match === null) {
        continue;
      }

      // a contract is written where the code it governs is
      if (placement.bodyAround(comment) === null) {
        this._report(comment.startLine, Messages.IDS.CONTRACT_PLACEMENT);
      }

      // guard: text beside the marker is the one finding of a malformed marker line
      if (match[1].trim() !== "") {
        this._report(comment.startLine, Messages.IDS.CONTRACT_MARKER_TEXT);
        continue;
      }

      // the guarantee is prose on the lines below
      const next = this._source.lineCommentAt(comment.startLine + 1);
      if (next === null || next.text.trim() === "") {
        this._report(comment.startLine, Messages.IDS.CONTRACT_NO_BODY);
      }
      else if (ContractBodyCheck.LOWER_START_RE.test(next.text)) {
        this._report(next.startLine, Messages.IDS.KNOWLEDGE_TEXT_CAPITAL, { marker: ContractBodyCheck.MARKER_NAME });
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that no `Domain` block stays filed under the reserved `unfiled` group.
 */
class UnfiledDomainCheck extends BaseCheck
{
  // Pattern of the text of a `Domain` marker filed under the reserved group.
  static UNFILED_RE = /^\s*Domain\s*\(\s*unfiled\s*\)/;


  /**
   * Look for `Domain(unfiled)` markers.
   *
   * @override
   */
  run() {
    for (const comment of this._source.comments) {
      if (!comment.isBlock && UnfiledDomainCheck.UNFILED_RE.test(comment.text)) {
        this._report(comment.startLine, Messages.IDS.UNFILED_DOMAIN);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a `Domain(…):` block has the canonical shape, stands where a mechanic can live and names no code.
 *
 * The group is lower-case with at least two dot-separated segments, the first line under the header is the
 * `// #` title, the title and the first sentence open with a capital, and the block stands in a function body, a
 * class body or an object literal. Of the code constructs a block must not name, the ones a pattern can tell
 * from prose are reported: the phrase that speaks of the method itself, a member read through `this`, and an
 * upper-case constant name.
 */
class DomainShapeCheck extends BaseCheck
{
  // Pattern of the text of a `Domain` marker, capturing its group.
  static MARKER_RE = /^\s*Domain\s*\(([^)]*)\)/;

  // Name of the marker, as a finding shows it.
  static MARKER_NAME = "Domain";

  // Reserved group, which another rule reports.
  static UNFILED = "unfiled";

  // Pattern of a group name: lower-case segments, two or more, joined by dots.
  static GROUP_RE = /^[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)+$/;

  // Pattern of the text of a title line.
  static TITLE_RE = /^\s*# \S/;

  // Pattern of the text of a title that opens with a lower-case letter.
  static LOWER_TITLE_RE = /^\s*# \p{Ll}/u;

  // Pattern of a text that opens with a lower-case letter.
  static LOWER_START_RE = /^\s*\p{Ll}/u;

  // Pattern of a reference to code: the declaration itself, a member of the instance, a constant name.
  static CODE_REFERENCE_RE = (
    /\b[Tt]his (?:method|function|class|getter|setter|constructor)\b|\bthis\.[#\w]+|\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b/
  );


  /**
   * Collect the comment lines glued under the header of a block.
   *
   * @param {SourceComment} header - Comment that opens the block.
   * @returns {SourceComment[]} The line comments that fill the lines directly below, top down.
   */
  #linesUnder(header) {
    const lines = [];
    for (let line = header.startLine + 1; this._source.isCommentOnly(line); line += 1) {
      const comment = this._source.lineCommentAt(line);
      if (comment === null) {
        break;
      }
      lines.push(comment);
    }
    return lines;
  }


  /**
   * Judge the title and the wording of one block.
   *
   * @param {SourceComment} header - Comment that opens the block.
   */
  #checkText(header) {
    // the title is the first line under the header
    const lines = this.#linesUnder(header);
    const hasTitle = lines.length > 0 && DomainShapeCheck.TITLE_RE.test(lines[0].text);
    if (!hasTitle) {
      this._report(header.startLine, Messages.IDS.DOMAIN_NO_TITLE);
    }
    else if (DomainShapeCheck.LOWER_TITLE_RE.test(lines[0].text)) {
      const marker = DomainShapeCheck.MARKER_NAME;
      this._report(lines[0].startLine, Messages.IDS.KNOWLEDGE_TEXT_CAPITAL, { marker });
    }

    // the body is prose: its first sentence opens with a capital
    const body = lines.slice(Number(hasTitle));
    if (body.length > 0 && DomainShapeCheck.LOWER_START_RE.test(body[0].text)) {
      this._report(body[0].startLine, Messages.IDS.KNOWLEDGE_TEXT_CAPITAL, { marker: DomainShapeCheck.MARKER_NAME });
    }

    // a block states the mechanic, never the code that implements it
    for (const comment of body) {
      const match = DomainShapeCheck.CODE_REFERENCE_RE.exec(comment.text);
      if (match !== null) {
        this._report(comment.startLine, Messages.IDS.DOMAIN_CODE_REFERENCE, { reference: match[0] });
      }
    }
  }


  /**
   * Look for `Domain` blocks with a malformed group, without a title, at module level, or naming code.
   *
   * @override
   */
  run() {
    const placement = new CommentPlacement(this._source);
    for (const comment of this._source.comments) {
      // guard: only a line comment that fills its line opens a block
      const match = comment.isBlock || !comment.isLeading ? null : DomainShapeCheck.MARKER_RE.exec(comment.text);
      if (match === null) {
        continue;
      }

      // the reserved group has a finding of its own
      const group = match[1].trim();
      if (group !== DomainShapeCheck.UNFILED && !DomainShapeCheck.GROUP_RE.test(group)) {
        this._report(comment.startLine, Messages.IDS.DOMAIN_GROUP_FORMAT, { group });
      }

      // a mechanic lives in code: a function, a class, or the literal of an enum or a constant
      if (placement.bodyAround(comment) === null && !placement.isInLiteral(comment)) {
        this._report(comment.startLine, Messages.IDS.DOMAIN_PLACEMENT);
      }
      this.#checkText(comment);
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that comments and documentation blocks are written in a configured language.
 *
 * A letter is admitted by the unicode script it belongs to; digits, punctuation and symbols belong to none.
 */
class LanguageCheck extends BaseCheck
{
  // Script names each accepted language name admits.
  static LANGUAGE_SCRIPTS = new Map([
    [ "english", [ "LATIN" ] ],
    [ "latin", [ "LATIN" ] ],
    [ "russian", [ "CYRILLIC" ] ],
    [ "ukrainian", [ "CYRILLIC" ] ],
    [ "cyrillic", [ "CYRILLIC" ] ],
    [ "greek", [ "GREEK" ] ],
    [ "hebrew", [ "HEBREW" ] ],
    [ "arabic", [ "ARABIC" ] ],
    [ "chinese", [ "CJK" ] ],
    [ "japanese", [ "CJK", "HIRAGANA", "KATAKANA" ] ],
    [ "korean", [ "HANGUL" ] ],
  ]);

  // Pattern of the letters of each script the check can name.
  static SCRIPT_PATTERNS = new Map([
    [ "LATIN", /\p{Script=Latin}/u ],
    [ "CYRILLIC", /\p{Script=Cyrillic}/u ],
    [ "GREEK", /\p{Script=Greek}/u ],
    [ "HEBREW", /\p{Script=Hebrew}/u ],
    [ "ARABIC", /\p{Script=Arabic}/u ],
    [ "CJK", /\p{Script=Han}/u ],
    [ "HIRAGANA", /\p{Script=Hiragana}/u ],
    [ "KATAKANA", /\p{Script=Katakana}/u ],
    [ "HANGUL", /\p{Script=Hangul}/u ],
  ]);

  // Name reported for a letter of a script the check cannot name.
  static OTHER_SCRIPT = "OTHER";

  // Pattern of one letter.
  static LETTER_RE = /\p{L}/u;

  // Word a finding shows in place of the admitted languages when the settings list none.
  static NO_LANGUAGES = "none";

  // Languages admitted when the settings carry no usable list.
  static DEF_LANGUAGES = Object.freeze([ "english" ]);

  // Script identifiers and messages are always admitted in, whatever languages the comments may use.
  static CODE_SCRIPT = "LATIN";

  // Pattern of the name of an object that writes a log.
  static LOGGER_NAME_RE = /^(?:console|log|[A-Za-z_$]*[Ll]ogger)$/;

  // Names of the methods that write a log line.
  static LOG_METHODS = new Set([ "log", "debug", "info", "warn", "error", "trace", "fatal" ]);

  /**
   * Languages the settings admit, as written there.
   *
   * @type {string[]}
   */
  #languages;

  /**
   * Scripts the admitted languages are written in.
   *
   * @type {Set<string>}
   */
  #scripts;


  /**
   * Bind the rule to a file and resolve the admitted scripts.
   *
   * @param {ConstructorParameters<typeof BaseCheck>} args - File, settings and waivers, as the base class takes
   *   them.
   */
  constructor(...args) {
    // call parent with the file, the settings and the waivers
    super(...args);

    // a setting that is no list leaves the default in place; a list is taken as written, even an empty one
    const configured = this._config.allowed_languages;
    this.#languages = Array.isArray(configured)
      ? configured.filter((name) => typeof name === "string")
      : [ ...LanguageCheck.DEF_LANGUAGES ];

    // an unknown name admits nothing, so a typo narrows the check; a list that admits no script at all
    // leaves the check on, and every letter of a comment is then reported
    /** @type {(name: string) => readonly string[]} */
    const scriptsOf = (name) => LanguageCheck.LANGUAGE_SCRIPTS.get(name.trim().toLowerCase()) ?? [];
    this.#scripts = new Set(this.#languages.flatMap(scriptsOf));
  }


  /**
   * Whether the settings switch the rule on.
   *
   * @override
   * @type {boolean}
   */
  get isEnabled() {
    return this._config.check_language !== false;
  }


  /**
   * Name the script a letter belongs to.
   *
   * @param {string} letter - One letter.
   * @returns {string} Name of its script, or the catch-all name for a script the check does not list.
   */
  static scriptOf(letter) {
    for (const [ script, pattern ] of LanguageCheck.SCRIPT_PATTERNS) {
      if (pattern.test(letter)) {
        return script;
      }
    }
    return LanguageCheck.OTHER_SCRIPT;
  }


  /**
   * Report the first letter of a comment that no admitted language uses.
   *
   * @param {SourceComment} comment - Comment to read.
   */
  #checkComment(comment) {
    for (const letter of comment.text) {
      // guard: only letters carry a language
      if (!LanguageCheck.LETTER_RE.test(letter)) {
        continue;
      }

      // a whole foreign sentence is one mistake, so the first offending letter ends the scan
      const script = LanguageCheck.scriptOf(letter);
      if (!this.#scripts.has(script)) {
        const finding = comment.isDoc ? Messages.IDS.LANGUAGE_DOC : Messages.IDS.LANGUAGE_COMMENT;
        const languages = this.#languages.join(", ") || LanguageCheck.NO_LANGUAGES;
        const params = { letter, script, languages };
        this._reportUnlessWaived(comment.startLine, finding, params);
        return;
      }
    }
  }


  /**
   * Find the first letter of a text that is written in neither the Latin script nor an admitted one.
   *
   * @param {string} text - Name or message to read.
   * @returns {{ letter: string, script: string } | null} The letter and its script, or `null` for a text every
   *   letter of which is admitted.
   */
  #findForeignLetter(text) {
    for (const letter of text) {
      // guard: only letters carry a language
      if (!LanguageCheck.LETTER_RE.test(letter)) {
        continue;
      }
      const script = LanguageCheck.scriptOf(letter);
      if (script !== LanguageCheck.CODE_SCRIPT && !this.#scripts.has(script)) {
        return { letter, script };
      }
    }
    return null;
  }


  /**
   * Report each identifier that is written in another script, once per name.
   */
  #checkIdentifiers() {
    const seen = new Set();
    for (const node of this._source.nodes) {
      // guard: only a name not judged yet is read
      const isName = node.type === NodeType.IDENTIFIER || node.type === NodeType.PRIVATE_IDENTIFIER;
      if (!isName || seen.has(node.name)) {
        continue;
      }
      seen.add(node.name);
      const foreign = this.#findForeignLetter(node.name);
      if (foreign !== null) {
        const params = { name: node.name, ...foreign };
        this._reportUnlessWaived(node.loc.start.line, Messages.IDS.LANGUAGE_IDENTIFIER, params);
      }
    }
  }


  /**
   * Tell whether a call writes to a log.
   *
   * @param {NodeOf<"CallExpression">} call - A call expression.
   * @returns {boolean} `true` for a call of a logging method on the console or on an object named as a logger.
   */
  static isLogCall(call) {
    // guard: a log is written through a method of the logger
    const callee = call.callee;
    if (callee.type !== NodeType.MEMBER_EXPRESSION || callee.computed) {
      return false;
    }

    // the logger is a plain name, or a member that holds it
    const target = callee.object.type === NodeType.MEMBER_EXPRESSION ? callee.object.property : callee.object;
    const isNamed = target.type === NodeType.IDENTIFIER || target.type === NodeType.PRIVATE_IDENTIFIER;
    return isNamed && LanguageCheck.LOGGER_NAME_RE.test(target.name)
      && LanguageCheck.LOG_METHODS.has(SyntaxShapes.nameOf(callee.property) ?? "");
  }


  /**
   * Report the error and log messages written in another script.
   */
  #checkMessages() {
    for (const node of this._source.nodes) {
      // an error is built where it is thrown; a log line is the argument of a logger call
      /** @type {AstNode[]} */
      let args = [];
      if (node.type === NodeType.THROW_STATEMENT && node.argument?.type === NodeType.NEW_EXPRESSION) {
        args = node.argument.arguments;
      }
      else if (node.type === NodeType.CALL_EXPRESSION && LanguageCheck.isLogCall(node)) {
        args = node.arguments;
      }
      for (const arg of args) {
        // guard: only the fixed text of a message is prose; an interpolated value is data
        let text = null;
        if (arg.type === NodeType.LITERAL && typeof arg.value === "string") {
          text = arg.value;
        }
        else if (arg.type === NodeType.TEMPLATE_LITERAL) {
          text = arg.quasis.map((quasi) => quasi.value.raw).join("");
        }
        const foreign = text === null ? null : this.#findForeignLetter(text);
        if (foreign !== null) {
          this._reportUnlessWaived(arg.loc.start.line, Messages.IDS.LANGUAGE_MESSAGE, foreign);
        }
      }
    }
  }


  /**
   * Look for comments, identifiers and messages written in a language the settings do not admit.
   *
   * @override
   */
  run() {
    for (const comment of this._source.comments) {
      this.#checkComment(comment);
    }
    this.#checkIdentifiers();
    this.#checkMessages();
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that the message of an error or of a log line is written as a message, not as a sentence.
 *
 * The message is the first argument of a `new` expression whose class is `Error` or ends in `Error`, and of a
 * logger call, when that argument is a string, a template literal or a concatenation of them. It opens with a
 * lower-case word and ends without a period. An acronym, a code name or an interpolated value may open a
 * message, and an ellipsis may end one.
 */
class MessageFormCheck extends BaseCheck
{
  // Suffix of the name of an error class.
  static ERROR_SUFFIX = "Error";

  // Pattern of a text that opens with a capitalised plain word.
  static CAPITAL_WORD_RE = /^\s*[A-Z][a-z]+(?![A-Za-z0-9_(.])/;

  // Pattern of a text that ends with one period, which an ellipsis is not.
  static FINAL_PERIOD_RE = /(?<!\.)\.\s*$/;

  // Operator that joins the parts of a message.
  static PLUS = "+";


  /**
   * Tell whether a `new` expression builds an error.
   *
   * @param {NodeOf<"NewExpression">} node - A `new` expression.
   * @returns {boolean} `true` when the class it names is `Error` or ends in `Error`.
   */
  static isErrorBuilt(node) {
    const callee = node.callee.type === NodeType.MEMBER_EXPRESSION ? node.callee.property : node.callee;
    return callee.type === NodeType.IDENTIFIER && callee.name.endsWith(MessageFormCheck.ERROR_SUFFIX);
  }


  /**
   * Read the fixed text a message opens and ends with.
   *
   * @param {AstNode | undefined} arg - First argument of the call.
   * @returns {{ head: string, tail: string } | null} Text of the first and of the last fixed part of the
   *   message, or `null` for an argument that is no message.
   */
  static readEnds(arg) {
    // guard: a call without arguments carries no message
    if (arg === undefined) {
      return null;
    }

    // a concatenation opens with its leftmost part and ends with its rightmost one
    let first = arg;
    while (first.type === NodeType.BINARY_EXPRESSION && first.operator === MessageFormCheck.PLUS) {
      first = first.left;
    }
    const last = arg.type === NodeType.BINARY_EXPRESSION && arg.operator === MessageFormCheck.PLUS ? arg.right : arg;
    const head = MessageFormCheck.#textOf(first, 0);
    const tail = MessageFormCheck.#textOf(last, -1);
    return head === null || tail === null ? null : { head, tail };
  }


  /**
   * Read the fixed text at one end of a string or a template literal.
   *
   * @param {AstNode} node - Part of a message.
   * @param {number} index - Which fixed part of a template to read: `0` for the first, `-1` for the last.
   * @returns {string | null} The text, or `null` for a node that is neither a string nor a template literal.
   */
  static #textOf(node, index) {
    if (node.type === NodeType.LITERAL && typeof node.value === "string") {
      return node.value;
    }
    return node.type === NodeType.TEMPLATE_LITERAL ? node.quasis.at(index)?.value.raw ?? null : null;
  }


  /**
   * Look for messages that open with a capitalised word and for messages that end with a period.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      // guard: only an error being built and a logger call carry a message
      const isError = node.type === NodeType.NEW_EXPRESSION && MessageFormCheck.isErrorBuilt(node);
      const isLog = node.type === NodeType.CALL_EXPRESSION && LanguageCheck.isLogCall(node);
      const isCall = node.type === NodeType.NEW_EXPRESSION || node.type === NodeType.CALL_EXPRESSION;
      const first = isCall ? node.arguments[0] : undefined;
      const ends = isError || isLog ? MessageFormCheck.readEnds(first) : null;
      if (ends === null || first === undefined) {
        continue;
      }

      // a message is not a sentence: no capital to open it and no period to close it
      const line = first.loc.start.line;
      if (MessageFormCheck.CAPITAL_WORD_RE.test(ends.head)) {
        this._reportUnlessWaived(line, Messages.IDS.MESSAGE_CAPITAL);
      }
      if (MessageFormCheck.FINAL_PERIOD_RE.test(ends.tail)) {
        this._reportUnlessWaived(line, Messages.IDS.MESSAGE_PERIOD);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a `Domain(…):`, `Contract:` or `Decision:` marker opens a standalone comment block.
 *
 * The block is separated by a blank line from what surrounds it; the line that opens the enclosing body may
 * stand directly above it, since no blank line follows an opening brace.
 */
class BlockMarkerBoundaryCheck extends BaseCheck
{
  // Pattern of the text of a comment that opens a knowledge block.
  static MARKER_RE = /^\s*(Domain\s*\(|Contract:|Decision:)/;

  // Pattern of a line that ends by opening a body.
  static OPENS_BODY_RE = /\{\s*$/;


  /**
   * Look for knowledge blocks glued to the code or comments around them.
   *
   * @override
   */
  run() {
    for (const comment of this._source.comments) {
      // guard: only a comment that fills its line and opens a block is judged
      if (comment.isBlock || !comment.isLeading || !BlockMarkerBoundaryCheck.MARKER_RE.test(comment.text)) {
        continue;
      }

      // the boundary above: a blank line, the top of the file, or the brace that opens the body
      const line = comment.startLine;
      const marker = `//${comment.text}`.trim();
      const above = this._source.lineText(line - 1);
      if (above.trim() !== "" && !BlockMarkerBoundaryCheck.OPENS_BODY_RE.test(above)) {
        this._report(line, Messages.IDS.BLOCK_MARKER_GLUED_ABOVE, { marker });
      }

      // the boundary below: the block runs over the line comments glued under the marker
      let last = line;
      while (this._source.isCommentOnly(last + 1) && this._source.lineCommentAt(last + 1) !== null) {
        last += 1;
      }
      const below = this._source.lineText(last + 1);
      if (below.trim() !== "") {
        this._report(last, Messages.IDS.BLOCK_MARKER_TOUCHES_BELOW, { marker });
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that every block of code inside a function body opens with a purpose comment.
 *
 * A block is what follows a blank line inside a body. The first statement of a body is exempt when it stands
 * directly under the line that opens the body or under the knowledge blocks that open it, and so is a line that
 * continues the statement above it; a waiver or a tooling directive is not a purpose comment.
 */
class PurposeCommentCheck extends BaseCheck
{
  // Pattern of the text of a comment that instructs a tool instead of stating a purpose.
  static DIRECTIVE_RE = /^\s*(?:waiver:|noinspection\b|eslint-|@ts-|prettier-ignore\b)/;

  // Pattern of a line that continues the statement above it: a clause keyword or a closing bracket.
  static CONTINUATION_RE = /^\s*(?:else\b|catch\b|finally\b|case\b|default\s*:|[)\]}])/;

  /**
   * Node types that carry a documentation block of their own instead of a purpose comment.
   *
   * @type {ReadonlySet<string>}
   */
  static DOCUMENTED_TYPES = new Set([
    NodeType.FUNCTION_DECLARATION,
    NodeType.CLASS_DECLARATION,
    NodeType.METHOD_DEFINITION,
    NodeType.PROPERTY_DEFINITION,
    NodeType.STATIC_BLOCK,
  ]);


  /**
   * Whether the settings switch the rule on.
   *
   * @override
   * @type {boolean}
   */
  get isEnabled() {
    return this._config.check_block_comments !== false;
  }


  /**
   * Tell whether a statement can open a block that needs a purpose comment.
   *
   * @param {AstNode} statement - Statement to judge.
   * @returns {boolean} `true` for a statement of a function body that does not continue the statement above it.
   */
  #isCandidate(statement) {
    // guard: module-level code, class members and nested declarations are out of scope
    const owner = this._source.functionAround(statement);
    if (owner === null || PurposeCommentCheck.DOCUMENTED_TYPES.has(statement.type)) {
      return false;
    }
    return !PurposeCommentCheck.CONTINUATION_RE.test(this._source.lineText(statement.loc.start.line));
  }


  /**
   * Tell whether the first statement of a body stands under the knowledge blocks that open the body.
   *
   * @param {AstNode} statement - Statement to judge.
   * @param {number} top - First line of the comments glued above the statement.
   * @returns {boolean} `true` when the statement is the first of its function body and nothing but knowledge
   *   blocks, each followed by blank lines, stands between the line that opens the body and the statement.
   */
  #isUnderOpeningBlocks(statement, top) {
    // guard: only the first statement of a body can be covered by what opens the body
    const body = this._source.functionAround(statement)?.body ?? null;
    if (body === null || body.type !== NodeType.BLOCK_STATEMENT || body.body[0] !== statement) {
      return false;
    }

    // walk up to the opening line, one comment run at a time
    const openLine = body.loc.start.line;
    let blockCount = 0;
    let line = top - 1;
    while (line > openLine) {
      // the blank lines between two runs
      if (this._source.isBlank(line)) {
        line -= 1;
        continue;
      }

      // guard: anything but a run of line comments is not a knowledge block
      if (!this._source.isCommentOnly(line) || this._source.lineCommentAt(line) === null) {
        return false;
      }
      let first = line;
      while (first - 1 > openLine && this._source.lineCommentAt(first - 1)?.isLeading === true) {
        first -= 1;
      }

      // guard: a run that opens with no block marker is an ordinary comment
      if (!BlockMarkerBoundaryCheck.MARKER_RE.test(this._source.lineCommentAt(first)?.text ?? "")) {
        return false;
      }
      blockCount += 1;
      line = first - 1;
    }
    return blockCount > 0 && !this._source.isBlank(openLine + 1);
  }


  /**
   * Look for blocks that open without a purpose comment.
   *
   * @override
   */
  run() {
    for (const statement of this._source.statements) {
      // guard: a statement that cannot open a block needs no comment
      if (!this.#isCandidate(statement)) {
        continue;
      }

      // guard: without a blank line above its comments the statement continues the block above
      const top = this._source.leadStart(statement.loc.start.line);
      if (top <= 1 || !this._source.isBlank(top - 1) || this.#isUnderOpeningBlocks(statement, top)) {
        continue;
      }

      // the first line of the block must be a line comment that says something
      const head = this._source.isCommentOnly(top) ? this._source.lineCommentAt(top) : null;
      const hasPurpose = head !== null && head.text.trim() !== ""
        && !PurposeCommentCheck.DIRECTIVE_RE.test(head.text);
      if (!hasPurpose) {
        this._report(top, Messages.IDS.NO_PURPOSE_COMMENT);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a bare `catch` and a parent call beside other code carry the comment the canon asks of them.
 *
 * A `catch` that binds no error catches everything, so the line above it says why. A `super(…)` call beside
 * other statements is a block of its own: a purpose comment above it and a blank line below it.
 */
class ClauseCommentCheck extends BaseCheck
{
  // Kind of the method definition that is a constructor.
  static KIND_CONSTRUCTOR = "constructor";

  // Node type of the callee of a parent call.
  static SUPER_TYPE = "Super";


  /**
   * Whether the settings switch the rule on.
   *
   * @override
   * @type {boolean}
   */
  get isEnabled() {
    return this._config.check_block_comments !== false;
  }


  /**
   * Tell whether the line above a line is a purpose comment.
   *
   * @param {number} line - Line the comment sits above.
   * @returns {boolean} `true` when the line directly above holds a line comment that says something and is no
   *   waiver or tooling directive.
   */
  #hasPurposeAbove(line) {
    const head = this._source.isCommentOnly(line - 1) ? this._source.lineCommentAt(line - 1) : null;
    return head !== null && head.text.trim() !== "" && !PurposeCommentCheck.DIRECTIVE_RE.test(head.text);
  }


  /**
   * Judge the parent call of one constructor.
   *
   * @param {NodeOf<"MethodDefinition">} method - A constructor.
   */
  #checkSuperCall(method) {
    // guard: a constructor that only calls its parent has one block, which its documentation covers
    const statements = method.value.body.body;
    if (statements.length <= 1) {
      return;
    }
    for (const [ idx, statement ] of statements.entries()) {
      // guard: only the statement that calls the parent constructor is judged
      const isSuperCall = statement.type === NodeType.EXPRESSION_STATEMENT
        && statement.expression.type === NodeType.CALL_EXPRESSION
        && statement.expression.callee.type === ClauseCommentCheck.SUPER_TYPE;
      if (!isSuperCall) {
        continue;
      }

      // the block is the comment, the call and the blank line that ends it
      const isLast = idx === statements.length - 1;
      const isClosed = isLast || this._source.isBlank(statement.loc.end.line + 1);
      if (!this.#hasPurposeAbove(statement.loc.start.line) || !isClosed) {
        this._report(statement.loc.start.line, Messages.IDS.SUPER_CALL_BLOCK);
      }
    }
  }


  /**
   * Look for bare `catch` clauses and parent calls that lack their comment.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      // a clause that binds no error says above itself why everything is caught
      const isBareCatch = node.type === NodeType.CATCH_CLAUSE && node.param === null;
      if (isBareCatch && !this.#hasPurposeAbove(node.loc.start.line)) {
        this._report(node.loc.start.line, Messages.IDS.CATCH_NO_COMMENT);
      }
      if (node.type === NodeType.METHOD_DEFINITION && node.kind === ClauseCommentCheck.KIND_CONSTRUCTOR) {
        this.#checkSuperCall(node);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a separator line has the canonical width and stands between top-level sections only.
 */
class SeparatorCheck extends BaseCheck
{
  // Pattern of a line shaped like a separator.
  static SHAPE_RE = /^\/\/ -{10,}$/;

  // Pattern of a separator line that is indented.
  static INDENTED_RE = /^\s+\/\/ -{10,}$/;

  // Number of dashes of a well-formed separator.
  static DASH_COUNT = 88;

  // Length of the text in front of the dashes.
  static LEAD_LENGTH = 3;


  /**
   * Look for separator lines of the wrong width or in the wrong place.
   *
   * @override
   */
  run() {
    for (const [ idx, raw ] of this._source.lines.entries()) {
      // guard: only a comment line can be a separator
      const line = idx + 1;
      const text = raw.trimEnd();
      if (this._source.lineCommentAt(line) === null || !this._source.isCommentOnly(line)) {
        continue;
      }

      // an indented separator sits inside a class or a function
      if (SeparatorCheck.INDENTED_RE.test(text)) {
        this._reportUnlessWaived(line, Messages.IDS.SEPARATOR_INSIDE);
        continue;
      }

      // a separator of any other width is malformed, not a variant
      const dashCount = text.length - SeparatorCheck.LEAD_LENGTH;
      const isMalformed = SeparatorCheck.SHAPE_RE.test(text) && dashCount !== SeparatorCheck.DASH_COUNT;
      if (isMalformed && !this._waivers.has(line)) {
        this._report(line, Messages.IDS.SEPARATOR_WIDTH, { found: dashCount, expected: SeparatorCheck.DASH_COUNT });
      }
    }
  }
}


module.exports.LineLengthCheck = LineLengthCheck;
module.exports.IndentationCheck = IndentationCheck;
module.exports.PatternSpacingCheck = PatternSpacingCheck;
module.exports.LongStringCheck = LongStringCheck;
module.exports.SilentCatchCheck = SilentCatchCheck;
module.exports.SuppressionCheck = SuppressionCheck;
module.exports.NoinspectionCheck = NoinspectionCheck;
module.exports.DoubleBacktickCheck = DoubleBacktickCheck;
module.exports.MarkerClauseCheck = MarkerClauseCheck;
module.exports.CacheMarkerCheck = CacheMarkerCheck;
module.exports.ContractBodyCheck = ContractBodyCheck;
module.exports.UnfiledDomainCheck = UnfiledDomainCheck;
module.exports.DomainShapeCheck = DomainShapeCheck;
module.exports.LanguageCheck = LanguageCheck;
module.exports.MessageFormCheck = MessageFormCheck;
module.exports.BlockMarkerBoundaryCheck = BlockMarkerBoundaryCheck;
module.exports.PurposeCommentCheck = PurposeCommentCheck;
module.exports.ClauseCommentCheck = ClauseCommentCheck;
module.exports.SeparatorCheck = SeparatorCheck;
