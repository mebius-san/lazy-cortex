const { BaseCheck } = require("./base-check.cjs");
const { ImportBlockReader } = require("./imports.cjs");
const { Messages } = require("./messages.cjs");
const { SourceFile } = require("./source.cjs");
const { SyntaxShapes } = require("./syntax-shapes.cjs");
const { NodeType } = require("./types.cjs");

/**
 * @import { AstNode, FunctionNode, NodeOf } from "./types.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * Rule that two blank lines stand in front of every method, getter and setter of a class.
 *
 * The blank lines come before the member's documentation block; the first member of a class needs none.
 */
class MemberSpacingCheck extends BaseCheck
{
  // Number of blank lines in front of a method.
  static EXPECTED = 2;

  // Name shown for a member whose key is computed.
  static COMPUTED_NAME = "[computed]";


  /**
   * Look for methods that are not preceded by exactly two blank lines.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      // guard: only the members of a class body are judged, and never the first one
      const parent = this._source.parentOf(node);
      const isLaterMethod = node.type === NodeType.METHOD_DEFINITION && parent?.type === NodeType.CLASS_BODY
        && parent.body[0] !== node;
      if (!isLaterMethod) {
        continue;
      }

      // the blank lines are counted above the comments glued to the member
      const found = this._source.countBlankAbove(this._source.leadStart(node.loc.start.line));
      if (found !== MemberSpacingCheck.EXPECTED) {
        const name = SourceFile.memberName(node) ?? MemberSpacingCheck.COMPUTED_NAME;
        this._report(node.loc.start.line,
                     Messages.IDS.MEMBER_SPACING,
                     { expected: MemberSpacingCheck.EXPECTED, name, found });
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that the fields at the top of a class form one group, with one blank line between them at most.
 *
 * The blank lines are counted above the comments glued to a field; the two blank lines in front of the first
 * method belong to the rule about methods.
 */
class FieldSpacingCheck extends BaseCheck
{
  // Largest number of blank lines between two fields.
  static MAX_GAP = 1;

  // Name shown for a field whose key is computed.
  static COMPUTED_NAME = "[computed]";


  /**
   * Look for fields set apart from the field above them by more than one blank line.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      // guard: only a class body holds fields
      if (node.type !== NodeType.CLASS_BODY) {
        continue;
      }
      for (const [ idx, member ] of node.body.entries()) {
        // guard: the gap is judged between two fields only
        const isFieldPair = idx > 0 && member.type === NodeType.PROPERTY_DEFINITION
          && node.body[idx - 1].type === NodeType.PROPERTY_DEFINITION;
        if (!isFieldPair) {
          continue;
        }
        const found = this._source.countBlankAbove(this._source.leadStart(member.loc.start.line));
        if (found > FieldSpacingCheck.MAX_GAP) {
          const name = SourceFile.memberName(member) ?? FieldSpacingCheck.COMPUTED_NAME;
          this._report(member.loc.start.line,
                       Messages.IDS.FIELD_SPACING,
                       { expected: FieldSpacingCheck.MAX_GAP, name, found });
        }
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that top-level classes and functions are set apart by the canonical blank lines.
 *
 * A top-level class opens with a separator line glued above its documentation block, and with three blank lines
 * above the separator when it follows other code; a top-level function has two blank lines on each side, and so
 * has whatever follows a class and is not a class. The gap after
 * the import block belongs to the import rules and is not judged here.
 */
class TopLevelSpacingCheck extends BaseCheck
{
  // Pattern of a separator line.
  static SEPARATOR_RE = /^\/\/ -{10,}\s*$/;

  // Number of blank lines above the separator of a class.
  static CLASS_GAP = 3;
  // Number of blank lines around a top-level function, and below a class that no class follows.
  static FUNCTION_GAP = 2;


  /**
   * Unwrap the declaration an export statement carries.
   *
   * @param {AstNode} statement - Top-level statement.
   * @returns {AstNode} The exported declaration, or the statement itself when it exports none.
   */
  static declarationOf(statement) {
    return SyntaxShapes.declarationOf(statement);
  }


  /**
   * Tell whether a top-level statement belongs to the import block.
   *
   * @param {AstNode} statement - Top-level statement.
   * @returns {boolean} `true` for every statement the import rules read as an entry of the import block.
   */
  static isImport(statement) {
    return ImportBlockReader.entryOf(statement) !== null;
  }


  /**
   * Judge the lines above a top-level class.
   *
   * @param {AstNode} statement - Statement that declares the class.
   * @param {AstNode | null} prev - Statement above it, or `null` for a class that opens the file.
   */
  #checkClass(statement, prev) {
    // the separator opens the comments glued above the class
    const declared = TopLevelSpacingCheck.declarationOf(statement);
    const name = SourceFile.isClass(declared) ? declared.id?.name ?? "" : "";
    const lead = this._source.leadStart(statement.loc.start.line);
    if (!TopLevelSpacingCheck.SEPARATOR_RE.test(this._source.lineText(lead))) {
      this._report(statement.loc.start.line, Messages.IDS.CLASS_NO_SEPARATOR, { name });
      return;
    }

    // guard: a class that opens the file has no gap to count, and the one below the imports follows their rules
    if (prev === null || TopLevelSpacingCheck.isImport(prev)) {
      return;
    }
    const found = this._source.countBlankAbove(lead);
    if (found !== TopLevelSpacingCheck.CLASS_GAP) {
      this._report(lead, Messages.IDS.CLASS_GAP, { expected: TopLevelSpacingCheck.CLASS_GAP, name, found });
    }
  }


  /**
   * Judge the two blank lines between a top-level statement and the statement above it.
   *
   * @param {AstNode} statement - Statement the gap ends at.
   * @param {string} findingId - Id of the finding for the function or the class the gap belongs to.
   * @param {string} name - Name of that function or class.
   */
  #checkGapAbove(statement, findingId, name) {
    const found = this._source.countBlankAbove(this._source.leadStart(statement.loc.start.line));
    if (found !== TopLevelSpacingCheck.FUNCTION_GAP) {
      this._report(statement.loc.start.line,
                   findingId,
                   { expected: TopLevelSpacingCheck.FUNCTION_GAP, name, found });
    }
  }


  /**
   * Report a separator line between a top-level class and a statement below it that is no class.
   *
   * @param {AstNode} classStatement - Statement that declares the class.
   * @param {AstNode} statement - Statement below it.
   * @param {string} name - Name of the class.
   */
  #checkNoSeparator(classStatement, statement, name) {
    for (let line = classStatement.loc.end.line + 1; line < statement.loc.start.line; line += 1) {
      if (TopLevelSpacingCheck.SEPARATOR_RE.test(this._source.lineText(line))) {
        this._report(line, Messages.IDS.SEPARATOR_AFTER_CLASS, { name });
      }
    }
  }


  /**
   * Look for top-level classes and functions with the wrong lines around them.
   *
   * @override
   */
  run() {
    const statements = this._source.ast.body;
    for (const [ idx, statement ] of statements.entries()) {
      // a class brings its own separator and gap, wherever it stands
      const prev = idx > 0 ? statements[idx - 1] : null;
      const declaration = TopLevelSpacingCheck.declarationOf(statement);
      if (declaration.type === NodeType.CLASS_DECLARATION) {
        this.#checkClass(statement, prev);
        continue;
      }

      // guard: the first statement has nothing above it, and the gap below the imports follows their rules
      if (prev === null || TopLevelSpacingCheck.isImport(prev)) {
        continue;
      }

      // a separator below a class opens another class and nothing else
      const prevDeclaration = TopLevelSpacingCheck.declarationOf(prev);
      if (prevDeclaration.type === NodeType.CLASS_DECLARATION) {
        this.#checkNoSeparator(prev, statement, prevDeclaration.id?.name ?? "");
      }

      // a function is set apart from what is above it; what follows a function or a class, from that
      if (declaration.type === NodeType.FUNCTION_DECLARATION) {
        this.#checkGapAbove(statement, Messages.IDS.FUNCTION_GAP_BEFORE, declaration.id?.name ?? "");
      }
      else if (prevDeclaration.type === NodeType.FUNCTION_DECLARATION) {
        this.#checkGapAbove(statement, Messages.IDS.FUNCTION_GAP_AFTER, prevDeclaration.id?.name ?? "");
      }
      else if (prevDeclaration.type === NodeType.CLASS_DECLARATION) {
        this.#checkGapAbove(statement, Messages.IDS.CLASS_GAP_AFTER, prevDeclaration.id?.name ?? "");
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that one blank line, never more, separates the blocks of a function body.
 *
 * A class declared inside a function is the exception: it is set apart by exactly two blank lines.
 */
class BodySpacingCheck extends BaseCheck
{
  // Number of blank lines around a class declared inside a function.
  static CLASS_GAP = 2;


  /**
   * Find the statement that precedes a statement in its own list.
   *
   * @param {AstNode} statement - Statement to look up.
   * @returns {AstNode | null} The statement above it in the same list, or `null` for the first one.
   */
  #previousSibling(statement) {
    // a statement hangs on the list of a block, a class body or the file, or on the list of a `switch` arm
    const parent = this._source.parentOf(statement);
    /** @type {AstNode[]} */
    let siblings = [];
    if (parent?.type === NodeType.SWITCH_CASE) {
      siblings = parent.consequent;
    }
    else if (parent?.type === NodeType.PROGRAM || parent?.type === NodeType.BLOCK_STATEMENT
      || parent?.type === NodeType.STATIC_BLOCK || parent?.type === NodeType.CLASS_BODY) {
      siblings = parent.body;
    }
    const idx = siblings.indexOf(statement);
    return idx > 0 ? siblings[idx - 1] : null;
  }


  /**
   * Look for runs of blank lines inside function bodies that are longer than the canon allows.
   *
   * @override
   */
  run() {
    for (const statement of this._source.statements) {
      // guard: module-level code, class members and the first statement of a list are not judged
      const isInBody = this._source.functionAround(statement) !== null
        && this._source.parentOf(statement)?.type !== NodeType.CLASS_BODY;
      const prev = isInBody ? this.#previousSibling(statement) : null;
      if (prev === null) {
        continue;
      }

      // a nested class is set apart by two blank lines, any other pair of blocks by one at most
      const lead = this._source.leadStart(statement.loc.start.line);
      const found = this._source.countBlankAbove(lead);
      const isAroundClass = statement.type === NodeType.CLASS_DECLARATION
        || prev.type === NodeType.CLASS_DECLARATION;
      if (isAroundClass && found !== BodySpacingCheck.CLASS_GAP) {
        this._report(lead, Messages.IDS.NESTED_CLASS_GAP, { expected: BodySpacingCheck.CLASS_GAP, found });
      }
      else if (!isAroundClass && found > 1) {
        this._report(lead, Messages.IDS.BLOCK_GAP, { found });
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a signature wrapped over several lines has the canonical shape.
 *
 * The first parameter stays on the name line, every further parameter opens a line of its own, the options
 * object lists one option per line aligned under the first, and the closing brace, the closing parenthesis and
 * the opening brace of the body stay on the line of the last parameter, with no trailing comma. The column of
 * a continued positional parameter is left to the linter.
 */
class SignatureShapeCheck extends BaseCheck
{
  // Pattern of a comma that directly follows a parameter or an option.
  static TRAILING_COMMA_RE = /^\s*,\s*(?:[)}]|$)/;

  // Name shown for a function that has none.
  static ANONYMOUS = "<anonymous>";


  /**
   * Read the name and the name line of a function.
   *
   * @param {FunctionNode} node - Function declaration or function expression.
   * @returns {{ name: string, line: number }} Name shown in findings and the line its parameter list opens on.
   */
  #describe(node) {
    // a method is named by its key, which also marks where the parameter list opens
    const parent = this._source.parentOf(node);
    if (parent?.type === NodeType.METHOD_DEFINITION) {
      return { name: SourceFile.memberName(parent) ?? SignatureShapeCheck.ANONYMOUS, line: parent.key.loc.end.line };
    }

    // a function stored in a variable is named by the variable
    const own = node.id ?? null;
    if (parent?.type === NodeType.VARIABLE_DECLARATOR && parent.id.type === NodeType.IDENTIFIER && own === null) {
      return { name: parent.id.name, line: node.loc.start.line };
    }
    return own !== null
      ? { name: own.name, line: own.loc.end.line }
      : { name: SignatureShapeCheck.ANONYMOUS, line: node.loc.start.line };
  }


  /**
   * Tell whether a comma directly follows a node.
   *
   * @param {AstNode} node - Last parameter or last option.
   * @returns {boolean} `true` when a comma follows it and nothing but a closing bracket follows the comma.
   */
  #hasTrailingComma(node) {
    const { line, column } = node.loc.end;
    return SignatureShapeCheck.TRAILING_COMMA_RE.test(this._source.lineText(line).slice(column));
  }


  /**
   * Judge the options object of a wrapped signature.
   *
   * @param {NodeOf<"ObjectPattern">} pattern - Object pattern that destructures the options.
   * @param {string} name - Name of the function, for the findings.
   */
  #checkOptions(pattern, name) {
    // guard: an options object written on one line, or an empty one, has no shape to judge
    const options = pattern.properties;
    if (options.length === 0 || pattern.loc.start.line === pattern.loc.end.line) {
      return;
    }

    // the first option stays on the line that opens the object
    const first = options[0];
    if (first.loc.start.line !== pattern.loc.start.line) {
      this._report(first.loc.start.line, Messages.IDS.OPTIONS_FIRST_OPTION, { name });
    }

    // every further option opens its own line, under the first
    for (const [ idx, option ] of options.entries()) {
      const isMisplaced = idx > 0 && (option.loc.start.line === options[idx - 1].loc.start.line
        || option.loc.start.column !== first.loc.start.column);
      if (isMisplaced) {
        this._report(option.loc.start.line, Messages.IDS.OPTIONS_ONE_PER_LINE, { name });
      }
    }

    // the object closes on the line of its last option, with no comma in between
    const last = options[options.length - 1];
    if (pattern.loc.end.line !== last.loc.end.line) {
      this._report(pattern.loc.end.line, Messages.IDS.OPTIONS_CLOSING, { name });
    }
    if (this.#hasTrailingComma(last)) {
      this._report(last.loc.end.line, Messages.IDS.OPTIONS_TRAILING_COMMA, { name });
    }
  }


  /**
   * Judge one parameter list.
   *
   * @param {FunctionNode} node - Function whose parameters are judged.
   */
  #checkSignature(node) {
    // an arrow function may wrap its body alone, so its parameters decide; elsewhere the opening brace does
    const { name, line } = this.#describe(node);
    const params = node.params;
    const isWrapped = node.type === NodeType.ARROW_FUNCTION
      ? params[0].loc.start.line !== line || params[params.length - 1].loc.end.line !== line
      : node.body.loc.start.line !== line;

    // guard: a signature that fits on its name line is not wrapped
    if (!isWrapped) {
      return;
    }

    // the first parameter stays on the name line, every further one opens a line of its own
    if (params[0].loc.start.line !== line) {
      this._report(params[0].loc.start.line, Messages.IDS.SIGNATURE_FIRST_PARAM, { name });
    }
    for (const [ idx, param ] of params.entries()) {
      if (idx > 0 && param.loc.start.line === params[idx - 1].loc.start.line) {
        this._report(param.loc.start.line, Messages.IDS.SIGNATURE_ONE_PER_LINE, { name });
      }
    }

    // the list and the body opening close on the line of the last parameter, with no comma in between
    const last = params[params.length - 1];
    const hasBlockBody = node.body.type === NodeType.BLOCK_STATEMENT;
    if (hasBlockBody && node.body.loc.start.line !== last.loc.end.line) {
      this._report(node.body.loc.start.line, Messages.IDS.SIGNATURE_CLOSING, { name });
    }
    if (this.#hasTrailingComma(last)) {
      this._report(last.loc.end.line, Messages.IDS.SIGNATURE_TRAILING_COMMA, { name });
    }

    // the options object has a shape of its own
    for (const param of params) {
      const pattern = param.type === NodeType.ASSIGNMENT_PATTERN ? param.left : param;
      if (pattern.type === NodeType.OBJECT_PATTERN) {
        this.#checkOptions(pattern, name);
      }
    }
  }


  /**
   * Look for wrapped signatures that break the canonical shape.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      if (SourceFile.isFunction(node) && node.params.length > 0) {
        this.#checkSignature(node);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a call wrapped over several lines keeps the shape of a wrapped signature.
 *
 * The first argument stays on the line of the opening parenthesis and the closing parenthesis on the line the
 * last argument ends on. A call around one argument that spans lines by itself, an object literal or a callback,
 * has that shape already. The column of a continued argument is left to the linter.
 */
class CallShapeCheck extends BaseCheck
{
  /**
   * Look for wrapped calls that break the canonical shape.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      // guard: only a call with arguments has a shape to judge
      const isCall = node.type === NodeType.CALL_EXPRESSION || node.type === NodeType.NEW_EXPRESSION;
      if (!isCall || node.arguments.length === 0) {
        continue;
      }

      // the opening parenthesis follows the callee, the closing one ends the call
      const first = node.arguments[0];
      if (first.loc.start.line !== node.callee.loc.end.line) {
        this._report(first.loc.start.line, Messages.IDS.CALL_FIRST_ARGUMENT);
      }
      if (node.loc.end.line !== node.arguments[node.arguments.length - 1].loc.end.line) {
        this._report(node.loc.end.line, Messages.IDS.CALL_CLOSING);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rules about the names of classes, functions and methods that a syntax tree can decide.
 *
 * A name is at most 35 characters long, an `async` function or one documented as returning a promise ends in
 * `Async`, and a generator starts with `list`.
 */
class NamingCheck extends BaseCheck
{
  // Longest name the canon accepts.
  static MAX_LENGTH = 35;

  // Suffix of an asynchronous function, and pattern of a generator name.
  static ASYNC_SUFFIX = "Async";
  // Pattern of the name of a generator.
  static GENERATOR_NAME_RE = /^[#_]*list(?:$|[A-Z0-9_])/;

  // Pattern of the visibility prefix of a member name.
  static VISIBILITY_RE = /^[#_]+/;

  // Pattern of a documentation block that declares a promise as the return value.
  static PROMISE_RETURN_RE = /@returns?\s*\{\s*Promise\b/;

  // Kind of the method definition that is a constructor.
  static KIND_CONSTRUCTOR = "constructor";

  // Names the platform defines, which take no suffix: the lifecycle callbacks of a custom element.
  static PLATFORM_NAMES = new Set([
    "connectedCallback",
    "disconnectedCallback",
    "adoptedCallback",
    "attributeChangedCallback",
  ]);


  /**
   * Describe a node that declares a named class, function or method.
   *
   * @param {AstNode} node - Any node of the tree.
   * @returns {{ name: string, line: number, func: FunctionNode | null } | null} Its name, the line it starts on and
   *   the function it declares, or `null` for a node that declares none of the three.
   */
  #describe(node) {
    switch (node.type) {
      // a class has a name and no function of its own
      case NodeType.CLASS_DECLARATION:
        return node.id !== null ? { name: node.id.name, line: node.loc.start.line, func: null } : null;

      case NodeType.FUNCTION_DECLARATION:
        return node.id !== null ? { name: node.id.name, line: node.loc.start.line, func: node } : null;

      // a method is named by its key; a computed key is a platform name
      case NodeType.METHOD_DEFINITION: {
        const name = SourceFile.memberName(node);
        return name === null ? null : { name, line: node.loc.start.line, func: node.value };
      }

      // a function stored in a variable or in a field is named by what holds it
      case NodeType.VARIABLE_DECLARATOR: {
        const func = node.init ?? null;
        const name = SyntaxShapes.nameOf(node.id);
        const isNamedFunction = func !== null && SourceFile.isFunction(func) && name !== null;
        return isNamedFunction ? { name, line: node.loc.start.line, func } : null;
      }

      case NodeType.PROPERTY_DEFINITION: {
        const func = node.value ?? null;
        const name = SourceFile.memberName(node);
        const isNamedFunction = func !== null && SourceFile.isFunction(func) && name !== null;
        return isNamedFunction ? { name, line: node.loc.start.line, func } : null;
      }

      // nothing else declares a name these rules cover
      default:
        return null;
    }
  }


  /**
   * Tell whether a function is asynchronous by its keyword or by its documentation.
   *
   * @param {FunctionNode} func - Function to judge.
   * @param {number} line - Line its declaration starts on.
   * @returns {boolean} `true` for an `async` function and for one documented as returning a promise.
   */
  #isAsync(func, line) {
    const doc = this._source.docBlockAbove(this._source.statementStartOf(line) ?? line);
    return func.async || (doc !== null && NamingCheck.PROMISE_RETURN_RE.test(doc.text));
  }


  /**
   * Look for names that break the length cap, the `Async` suffix or the `list` prefix.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      // guard: only a named class, function or method is judged
      const described = this.#describe(node);
      if (described === null) {
        continue;
      }

      // the cap counts the name as it is spoken, without its visibility prefix
      const { name, line, func } = described;
      const length = name.replace(NamingCheck.VISIBILITY_RE, "").length;
      if (length > NamingCheck.MAX_LENGTH) {
        this._reportUnlessWaived(line, Messages.IDS.NAME_TOO_LONG, { name, limit: NamingCheck.MAX_LENGTH, length });
      }

      // guard: a class and a platform callback take neither prefix nor suffix
      if (func === null || NamingCheck.PLATFORM_NAMES.has(name)) {
        continue;
      }

      // a generator is a `list…`, an asynchronous function an `…Async`
      if (func.generator && !NamingCheck.GENERATOR_NAME_RE.test(name)) {
        this._reportUnlessWaived(line, Messages.IDS.GENERATOR_PREFIX, { name });
      }
      const isNamedAsync = name.endsWith(NamingCheck.ASYNC_SUFFIX);
      const isConstructor = node.type === NodeType.METHOD_DEFINITION
        && node.kind === NamingCheck.KIND_CONSTRUCTOR;
      if (!isConstructor && this.#isAsync(func, line) && !isNamedAsync) {
        this._reportUnlessWaived(line, Messages.IDS.ASYNC_SUFFIX, { name });
      }
    }
  }
}


module.exports.MemberSpacingCheck = MemberSpacingCheck;
module.exports.FieldSpacingCheck = FieldSpacingCheck;
module.exports.TopLevelSpacingCheck = TopLevelSpacingCheck;
module.exports.BodySpacingCheck = BodySpacingCheck;
module.exports.SignatureShapeCheck = SignatureShapeCheck;
module.exports.CallShapeCheck = CallShapeCheck;
module.exports.NamingCheck = NamingCheck;
