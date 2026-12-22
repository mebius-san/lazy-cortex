const { BaseCheck } = require("./base-check.cjs");
const { JscfConfig } = require("./config.cjs");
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
 * Answers where a comment stands: in which function or class body, and whether inside an object literal.
 */
class CommentPlacement
{
  /**
   * Function bodies and class bodies of the file, parents before their children.
   *
   * @type {AstNode[]}
   */
  #bodies = [];

  /**
   * Object literals of the file.
   *
   * @type {AstNode[]}
   */
  #literals = [];


  /**
   * Index the bodies and the object literals of a file.
   *
   * @param {SourceFile} source - File the comments belong to.
   */
  constructor(source) {
    for (const node of source.nodes) {
      // a body is what a function or a class holds its code in
      const parent = source.parentOf(node);
      const isFunctionBody = node.type === NodeType.BLOCK_STATEMENT && parent !== null
        && SourceFile.isFunction(parent);
      if (isFunctionBody || node.type === NodeType.CLASS_BODY || node.type === NodeType.STATIC_BLOCK) {
        this.#bodies.push(node);
      }
      else if (node.type === NodeType.OBJECT_EXPRESSION) {
        this.#literals.push(node);
      }
    }
  }


  /**
   * Tell whether a comment lies inside a node.
   *
   * @param {AstNode} node - Node to test.
   * @param {SourceComment} comment - Comment to place.
   * @returns {boolean} `true` when the comment ends inside the span of the node.
   */
  static #holds(node, comment) {
    return node.start < comment.end && comment.end <= node.end;
  }


  /**
   * Find the innermost function body or class body a comment stands in.
   *
   * @param {SourceComment} comment - Comment to place.
   * @returns {AstNode | null} The body, or `null` for a comment at module level.
   */
  bodyAround(comment) {
    return this.#bodies.findLast((body) => CommentPlacement.#holds(body, comment)) ?? null;
  }


  /**
   * Tell whether a comment stands in the code of a function rather than among the members of a class.
   *
   * @param {SourceComment} comment - Comment to place.
   * @returns {boolean} `true` when the innermost body around the comment belongs to a function.
   */
  isInFunctionBody(comment) {
    const body = this.bodyAround(comment);
    return body !== null && body.type !== NodeType.CLASS_BODY;
  }


  /**
   * Tell whether a comment stands inside an object literal.
   *
   * @param {SourceComment} comment - Comment to place.
   * @returns {boolean} `true` when some object literal of the file holds the comment.
   */
  isInLiteral(comment) {
    return this.#literals.some((literal) => CommentPlacement.#holds(literal, comment));
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a comment is a line comment, never a plain block comment.
 *
 * A documentation block and an inline type annotation are not plain block comments; a block-form directive of
 * the linter is judged by the suppression rule instead.
 */
class PlainBlockCommentCheck extends BaseCheck
{
  // Pattern of the text of a linter directive that only exists in the block form.
  static LINTER_RE = /^\s*eslint-(?:disable|enable)\b/;


  /**
   * Look for block comments that are not documentation blocks.
   *
   * @override
   */
  run() {
    for (const comment of this._source.comments) {
      const isPlain = comment.isBlock && !comment.isDoc && !PlainBlockCommentCheck.LINTER_RE.test(comment.text);
      if (isPlain) {
        this._reportUnlessWaived(comment.startLine, Messages.IDS.PLAIN_BLOCK_COMMENT);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that the first letter of a comment follows its position.
 *
 * A comment on a declaration — a class field, a module-level binding, a member of an object literal that such
 * a field or binding holds — opens with a capital and ends with a period; a comment that opens a run inside a
 * function body, and a marker clause there, opens lower-case. Knowledge blocks, temporary markers and tooling
 * directives are left to their own rules.
 */
class CommentCapitalCheck extends BaseCheck
{
  // Pattern of the text of a comment that opens a knowledge block, carries a temporary marker, or is one of the
  // two sentences the testing canon fixes for a test file.
  static BLOCK_MARKER_RE = /^\s*(?:Domain\s*\(|Contract:|Decision:|TODO:|TMP:|DBG:|Test (?:that|unit for)\b)/;

  // Pattern of the text of a one-line annotation, a tooling directive or a separator, none of which is prose.
  static ANNOTATION_RE = (
    /^\s*(?:(?:waiver|opt|limit|ref|guard):|noinspection\b|eslint-|@ts-|prettier-ignore\b|jscf-|-{10,}\s*$)/
  );

  // Pattern of the text of a tooling directive or a citation, whose wording is not a sentence.
  static DIRECTIVE_RE = /^\s*(?:ref:|noinspection\b|eslint-|@ts-|prettier-ignore\b|jscf-|-{10,}\s*$)/;

  // Pattern of the marker that opens a clause inside a body.
  static CLAUSE_MARKER_RE = /^\s*(?:guard|opt|limit|waiver):\s*/;

  // Pattern of a text that opens with a lower-case letter.
  static LOWER_START_RE = /^\s*\p{Ll}/u;

  // Pattern of a text that opens with a capitalised plain word.
  static CAPITAL_WORD_RE = /^\s*[A-Z][a-z]+(?![A-Za-z0-9_(.])/;

  // Character a declaration comment ends with.
  static PERIOD = ".";

  // Name of the function that loads a CommonJS module, whose bindings are imports and carry no comment.
  static REQUIRE_NAME = "require";

  /**
   * Where the comments of the file stand.
   *
   * @type {CommentPlacement}
   */
  #placement;


  /**
   * Bind the rule to a file and index where its comments stand.
   *
   * @param {ConstructorParameters<typeof BaseCheck>} args - File, settings and waivers, as the base class takes
   *   them.
   */
  constructor(...args) {
    // call parent with the file, the settings and the waivers
    super(...args);

    // one index serves every comment of the file
    this.#placement = new CommentPlacement(this._source);
  }


  /**
   * Tell whether a module-level declaration binds what a module loader returns.
   *
   * @param {NodeOf<"VariableDeclaration">} declaration - A variable declaration.
   * @returns {boolean} `true` when every binding is initialised by a `require` call or a member of one.
   */
  static #isRequire(declaration) {
    return declaration.declarations.every((declarator) => {
      // the loaded module may be narrowed to one of its members
      /** @type {AstNode | null} */
      let init = declarator.init ?? null;
      while (init !== null && init.type === NodeType.MEMBER_EXPRESSION) {
        init = init.object;
      }
      return init !== null && init.type === NodeType.CALL_EXPRESSION && init.callee.type === NodeType.IDENTIFIER
        && init.callee.name === CommentCapitalCheck.REQUIRE_NAME;
    });
  }


  /**
   * Tell whether a property is a member of a constant literal declared at module level or as a class field.
   *
   * @param {AstNode} property - A property of an object literal.
   * @returns {boolean} `true` when nothing but literals and freeze calls stand between the property and the
   *   declaration.
   */
  #isConstantMember(property) {
    for (const ancestor of this._source.listAncestors(property)) {
      // the literal may be nested, and frozen at any level
      const isLiteralPart = ancestor.type === NodeType.OBJECT_EXPRESSION || ancestor.type === NodeType.PROPERTY
        || SyntaxShapes.isFreezeCall(ancestor);
      if (isLiteralPart) {
        continue;
      }

      // the walk ends at what declares the literal
      const isModuleBinding = ancestor.type === NodeType.VARIABLE_DECLARATOR
        && this._source.functionAround(ancestor) === null;
      return isModuleBinding || ancestor.type === NodeType.PROPERTY_DEFINITION;
    }
    return false;
  }


  /**
   * Tell whether a node is a declaration whose comment is a sentence about it.
   *
   * @param {AstNode} node - Any node of the tree.
   * @returns {boolean} `true` for a class field, a module-level binding that is not an import, and a member of a
   *   constant literal.
   */
  #isDeclaration(node) {
    switch (node.type) {
      case NodeType.PROPERTY_DEFINITION:
        return true;

      // a binding is at module level when the program, or an export of it, holds the declaration
      case NodeType.VARIABLE_DECLARATION: {
        const parent = this._source.parentOf(node);
        const isExported = parent !== null && parent.type === NodeType.EXPORT_NAMED;
        const holder = isExported ? this._source.parentOf(parent) : parent;
        return holder !== null && holder.type === NodeType.PROGRAM && !CommentCapitalCheck.#isRequire(node);
      }

      case NodeType.PROPERTY:
        return this.#isConstantMember(node);

      // nothing else is declared with a comment of this kind
      default:
        return false;
    }
  }


  /**
   * Collect the prose lines of the line comments glued above a line.
   *
   * @param {number} line - Line the comments sit above.
   * @returns {SourceComment[]} The comment lines that are sentences, top down; empty when the run holds a
   *   knowledge block or no prose at all.
   */
  #proseAbove(line) {
    // the run ends at the first line that is not a line comment filling its line
    const run = [];
    for (let prev = line - 1; prev >= 1 && this._source.isCommentOnly(prev); prev -= 1) {
      const comment = this._source.lineCommentAt(prev);
      if (comment === null) {
        break;
      }
      run.unshift(comment);
    }

    // guard: a knowledge block above a declaration is not a comment on it
    if (run.some((comment) => CommentCapitalCheck.BLOCK_MARKER_RE.test(comment.text))) {
      return [];
    }

    // a marker or a directive ends the sentence: its clause may run on over the lines below it
    const firstMarker = run.findIndex((comment) => CommentCapitalCheck.ANNOTATION_RE.test(comment.text));
    const prose = firstMarker === -1 ? run : run.slice(0, firstMarker);
    return prose.filter((comment) => comment.text.trim() !== "");
  }


  /**
   * Judge the comment glued above one declaration.
   *
   * @param {AstNode} node - A declaration.
   */
  #checkDeclaration(node) {
    // guard: a declaration without a line comment above it has nothing to judge here
    const isMember = node.type === NodeType.PROPERTY;
    const ownLine = node.loc.start.line;
    const line = isMember ? ownLine : this._source.statementStartOf(ownLine) ?? ownLine;
    const prose = this.#proseAbove(line);
    if (prose.length === 0) {
      return;
    }

    // the sentence opens with a capital and closes with a period
    if (CommentCapitalCheck.LOWER_START_RE.test(prose[0].text)) {
      this._report(prose[0].startLine, Messages.IDS.COMMENT_DECLARATION_CAPITAL);
    }
    const last = prose[prose.length - 1];
    if (!last.text.trimEnd().endsWith(CommentCapitalCheck.PERIOD)) {
      this._report(last.startLine, Messages.IDS.COMMENT_DECLARATION_PERIOD);
    }
  }


  /**
   * Judge one comment line of a function body.
   *
   * @param {SourceComment} comment - A line comment that fills its line.
   */
  #checkBodyComment(comment) {
    // guard: a knowledge block, a temporary marker and a directive are not purpose comments
    const isExempt = CommentCapitalCheck.BLOCK_MARKER_RE.test(comment.text)
      || CommentCapitalCheck.DIRECTIVE_RE.test(comment.text);
    if (isExempt || !this.#placement.isInFunctionBody(comment)) {
      return;
    }

    // guard: only the line that opens a run, and a marker clause anywhere in it, opens a sentence for certain
    const above = this._source.isCommentOnly(comment.startLine - 1)
      ? this._source.lineCommentAt(comment.startLine - 1)
      : null;
    const isClause = CommentCapitalCheck.CLAUSE_MARKER_RE.test(comment.text);
    if (above !== null && !isClause) {
      return;
    }

    // an acronym, a code name or a backticked token may open the sentence; a capitalised plain word may not
    const sentence = comment.text.replace(CommentCapitalCheck.CLAUSE_MARKER_RE, "");
    if (CommentCapitalCheck.CAPITAL_WORD_RE.test(sentence)) {
      this._reportUnlessWaived(comment.startLine, Messages.IDS.COMMENT_BODY_CAPITAL);
    }
  }


  /**
   * Look for comments whose first letter or final period contradicts their position.
   *
   * @override
   */
  run() {
    // the comments on declarations
    for (const node of this._source.nodes) {
      if (this.#isDeclaration(node)) {
        this.#checkDeclaration(node);
      }
    }

    // the comments inside function bodies
    for (const comment of this._source.comments) {
      if (!comment.isBlock && comment.isLeading) {
        this.#checkBodyComment(comment);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that comments and documentation blocks carry no LaTeX markup.
 *
 * Text between single backticks is quoted code and is not read.
 */
class LatexMarkupCheck extends BaseCheck
{
  // Pattern of an inline code span, which is data and not prose.
  static CODE_SPAN_RE = /`[^`]*`/g;

  // Separator of the alternatives of a pattern built from a list.
  static ALTERNATION = "|";

  // Names of the commands that only markup uses.
  static COMMANDS = Object.freeze([
    "frac",
    "sqrt",
    "sum",
    "prod",
    "int",
    "cdot",
    "times",
    "leq",
    "geq",
    "neq",
    "approx",
    "infty",
    "in",
    "notin",
    "alpha",
    "beta",
    "gamma",
    "delta",
    "epsilon",
    "zeta",
    "eta",
    "theta",
    "iota",
    "kappa",
    "lambda",
    "mu",
    "nu",
    "xi",
    "omicron",
    "pi",
    "rho",
    "sigma",
    "tau",
    "upsilon",
    "phi",
    "chi",
    "psi",
    "omega",
    "mathbb",
    "mathrm",
    "mathbf",
  ]);

  // Pattern source that matches any of the command names.
  static COMMAND_SOURCE = LatexMarkupCheck.COMMANDS.join(LatexMarkupCheck.ALTERNATION);

  // Patterns of the markup: a bracket delimiter, a command, an environment, a display delimiter and
  // dollar-delimited math.
  static MARKUP_PATTERNS = Object.freeze([
    /(?<![\w:\\])\\[([\]]/,
    new RegExp(String.raw`(?<![\w:\\])\\(?:${LatexMarkupCheck.COMMAND_SOURCE})(?![A-Za-z])`),
    /(?<![\w:\\])\\(?:begin|end)\{/,
    /\$\$/,
    /(?<![\w$])\$[^\s$][^$]*?[\^_\\=+*/<>-][^$]*?(?<=\S)\$(?![\w{])/,
  ]);


  /**
   * Look for comment lines that carry markup.
   *
   * @override
   */
  run() {
    for (const comment of this._source.comments) {
      for (const [ idx, text ] of comment.text.split(SourceFile.LINE_BREAK_RE).entries()) {
        const prose = text.replace(LatexMarkupCheck.CODE_SPAN_RE, "");
        if (LatexMarkupCheck.MARKUP_PATTERNS.some((pattern) => pattern.test(prose))) {
          this._report(comment.startLine + idx, Messages.IDS.LATEX_MARKUP);
        }
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a comment never grounds what it states in the example of another module.
 *
 * Only the fixed phrases are found; a `ref:` line is a citation and is not read.
 */
class GroundingPhraseCheck extends BaseCheck
{
  // Separator of the alternatives of the pattern.
  static ALTERNATION = "|";

  // Flag that makes the pattern ignore letter case.
  static IGNORE_CASE = "i";

  // Phrases that point at other code as the model to follow, each as a pattern source.
  static PHRASES = Object.freeze([
    "follow(?:s|ing)? the same pattern",
    "the same pattern as",
    "as (?:it is |is )?done in",
    "for the model",
    "modell?ed (?:on|after)",
    "by analogy with",
  ]);

  // Pattern source that matches any of the phrases, as a whole run of words.
  static PHRASE_SOURCE = String.raw`\b(?:${GroundingPhraseCheck.PHRASES.join(GroundingPhraseCheck.ALTERNATION)})\b`;

  // Pattern of any of the phrases, whatever the letter case.
  static PHRASE_RE = new RegExp(GroundingPhraseCheck.PHRASE_SOURCE, GroundingPhraseCheck.IGNORE_CASE);

  // Pattern of the text of a citation line.
  static REF_RE = /^\s*ref:/;


  /**
   * Look for comment lines that carry a grounding phrase.
   *
   * @override
   */
  run() {
    for (const comment of this._source.comments) {
      // guard: a citation names related code without making it a norm
      if (!comment.isBlock && GroundingPhraseCheck.REF_RE.test(comment.text)) {
        continue;
      }
      for (const [ idx, text ] of comment.text.split(SourceFile.LINE_BREAK_RE).entries()) {
        const match = GroundingPhraseCheck.PHRASE_RE.exec(text);
        if (match !== null) {
          this._reportUnlessWaived(comment.startLine + idx, Messages.IDS.GROUNDING_PHRASE, { phrase: match[0] });
        }
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a comment or a documentation block never points at a spec file by its path.
 *
 * A path counts when it names a `.md` file and one of the spec directories of the settings is its whole start; a
 * path followed by a decision-record number on the line of a `Decision:` marker links a decision record and passes.
 * String and template literals are data the code handles and are never read.
 */
class SpecLinkCheck extends BaseCheck
{
  // Setting that lists the spec directories; an empty list switches the rule off.
  static KEY_PATHS = "spec_link_paths";

  // Pattern source of the word characters of a path, any letter or digit included.
  static WORD = String.raw`\p{L}\p{N}_`;

  // Flags of the path pattern: every match of a line, read by code point.
  static PATH_FLAGS = "gu";

  // Pattern source of a path to a `.md` file, capturing the path; no word character, dot, slash or hyphen may
  // stand right before it.
  static PATH_SOURCE = String.raw`(?<![${SpecLinkCheck.WORD}./-])`
    + String.raw`((?:\./)?[${SpecLinkCheck.WORD}.-]+(?:/[${SpecLinkCheck.WORD}.-]+)*\.md)`;

  // Pattern source of what may follow the path: no word character, slash or hyphen, then the decision-record suffix
  // the path may carry, captured.
  static SUFFIX_SOURCE = String.raw`(?![${SpecLinkCheck.WORD}/-])(#D-\d+)?`;

  // Pattern of a path to a `.md` file in prose, capturing the path and the decision-record suffix it may carry.
  static PATH_RE = new RegExp(SpecLinkCheck.PATH_SOURCE + SpecLinkCheck.SUFFIX_SOURCE, SpecLinkCheck.PATH_FLAGS);

  // Pattern of the text of a line comment that is a `Decision:` marker.
  static DECISION_RE = /^\s*Decision:/;

  // Prefix of a path written relative to the current directory.
  static DOT_PREFIX = "./";

  // Pattern of the slashes that end a directory name.
  static TRAILING_SLASH_RE = /\/+$/;

  // Separator that closes a directory name.
  static SLASH = "/";

  /**
   * Spec directories, each ending in exactly one slash.
   *
   * @type {string[]}
   */
  #dirs;


  /**
   * Bind the rule to a file and read the spec directories of its settings.
   *
   * @param {ConstructorParameters<typeof BaseCheck>} args - File, settings and waivers, as the base class takes
   *   them.
   */
  constructor(...args) {
    // call parent with the file, the settings and the waivers
    super(...args);

    // a setting that is no list switches the rule off, an entry that is no string is dropped, and a leading `./`
    // and the trailing slashes of an entry are not part of the directory
    this.#dirs = JscfConfig.readStrings(this._config, SpecLinkCheck.KEY_PATHS)
      .map((entry) => SpecLinkCheck.#withoutDotPrefix(entry.trim()).replace(SpecLinkCheck.TRAILING_SLASH_RE, ""))
      .filter((entry) => entry !== "")
      .map((entry) => `${entry}${SpecLinkCheck.SLASH}`);
  }


  /**
   * Whether the settings switch the rule on.
   *
   * @override
   * @type {boolean}
   */
  get isEnabled() {
    return this.#dirs.length > 0;
  }


  /**
   * Drop the leading `./` of a path.
   *
   * @param {string} text - Path as written.
   * @returns {string} The path without its leading `./`, or the path itself when it has none.
   */
  static #withoutDotPrefix(text) {
    return text.startsWith(SpecLinkCheck.DOT_PREFIX) ? text.slice(SpecLinkCheck.DOT_PREFIX.length) : text;
  }


  /**
   * Look for comment lines that point at a spec file.
   *
   * @override
   */
  run() {
    for (const comment of this._source.comments) {
      // only the line of a `Decision:` marker may carry the decision-record token
      const isDecision = !comment.isBlock && SpecLinkCheck.DECISION_RE.test(comment.text);
      const messageId = comment.isDoc ? Messages.IDS.SPEC_LINK_DOC : Messages.IDS.SPEC_LINK_COMMENT;
      for (const [ idx, text ] of comment.text.split(SourceFile.LINE_BREAK_RE).entries()) {
        for (const match of text.matchAll(SpecLinkCheck.PATH_RE)) {
          // guard: the decision-record token of a `Decision:` marker is the one link the canon allows
          if (isDecision && match[2] !== undefined) {
            continue;
          }

          // a path counts only when one of the spec directories is its whole start
          const filePath = SpecLinkCheck.#withoutDotPrefix(match[1]);
          if (this.#dirs.some((dir) => filePath.startsWith(dir))) {
            this._report(comment.startLine + idx, messageId, { path: filePath });
          }
        }
      }
    }
  }
}


module.exports.CommentPlacement = CommentPlacement;
module.exports.PlainBlockCommentCheck = PlainBlockCommentCheck;
module.exports.CommentCapitalCheck = CommentCapitalCheck;
module.exports.LatexMarkupCheck = LatexMarkupCheck;
module.exports.GroundingPhraseCheck = GroundingPhraseCheck;
module.exports.SpecLinkCheck = SpecLinkCheck;
