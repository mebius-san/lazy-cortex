const path = require("node:path");

const { BaseCheck } = require("./base-check.cjs");
const { Messages } = require("./messages.cjs");
const { SourceFile } = require("./source.cjs");
const { SyntaxShapes } = require("./syntax-shapes.cjs");
const { NodeType } = require("./types.cjs");

/**
 * @import { AstNode, NodeOf } from "./types.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * Rule that a declared name is written in the case its kind takes.
 *
 * A class name is PascalCase, an acronym inside any declared name is written as a word, and a constant — a
 * module-level `const` or a `static` field that holds a literal or a frozen literal and is never assigned again —
 * is upper-case with underscores. A frozen object literal may also carry the PascalCase name of an enum.
 */
class IdentifierCaseCheck extends BaseCheck
{
  // Pattern of the visibility prefix of a member name.
  static VISIBILITY_RE = /^[#_]+/;

  // Pattern of a PascalCase name.
  static PASCAL_RE = /^[A-Z][A-Za-z0-9]*$/;

  // Pattern of an upper-case name with underscores.
  static UPPER_RE = /^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*$/;

  // Pattern of a name written in capitals, digits and underscores only, which holds no camelCase word.
  static ALL_CAPS_RE = /^[A-Z0-9_]+$/;

  // Pattern of an acronym left in capitals: before the next word, at the end of the name, or before a digit.
  static ACRONYM_RE = /[A-Z]{3,}[a-z]|[A-Z]{2,}(?:[0-9_]|$)/;

  // Names the platform defines, which keep the platform's spelling.
  static PLATFORM_NAMES = new Set([ "toJSON" ]);

  // Kind of a declaration whose bindings are constants.
  static KIND_CONST = "const";

  // Types of the values of a literal that make it a constant value.
  static VALUE_TYPES = new Set([ "string", "number", "boolean", "bigint" ]);

  /**
   * Names of the members the file assigns to after their declaration.
   *
   * @type {Set<string>}
   */
  #assignedMembers = new Set();


  /**
   * List the names a node declares, with the line each one is declared on.
   *
   * @param {AstNode} node - Any node of the tree.
   * @yields {{ name: string, line: number }} Each declared name: of a class, a function, a member, a variable
   *   or a parameter. A destructured name is left out, since the source of the value fixes it.
   */
  static *listDeclared(node) {
    // a class, a function and a variable are named by an identifier
    const isNamed = SourceFile.isClass(node) || SourceFile.isFunction(node)
      || node.type === NodeType.VARIABLE_DECLARATOR;
    if (isNamed && node.id?.type === NodeType.IDENTIFIER) {
      yield { name: node.id.name, line: node.id.loc.start.line };
    }

    // a member is named by its key
    const isMember = node.type === NodeType.METHOD_DEFINITION || node.type === NodeType.PROPERTY_DEFINITION;
    const memberName = isMember ? SourceFile.memberName(node) : null;
    if (memberName !== null) {
      yield { name: memberName, line: node.loc.start.line };
    }

    // guard: only a function declares parameters
    if (!SourceFile.isFunction(node)) {
      return;
    }
    for (const param of node.params) {
      // a default and a rest marker wrap the identifier they bind
      const inner = param.type === NodeType.ASSIGNMENT_PATTERN ? param.left : param;
      const rest = inner.type === NodeType.REST_ELEMENT ? inner.argument : null;
      const target = rest ?? inner;
      if (target.type === NodeType.IDENTIFIER) {
        yield { name: target.name, line: target.loc.start.line };
      }
    }
  }


  /**
   * Tell whether an initializer is a literal value.
   *
   * @param {AstNode | null} init - Initializer of a binding or a field.
   * @returns {boolean} `true` for a string, a number, a boolean, a regular expression, a signed number and a
   *   template literal with nothing to interpolate.
   */
  static isLiteralValue(init) {
    // guard: a declaration without an initializer holds no value yet
    if (init === null) {
      return false;
    }
    switch (init.type) {
      case NodeType.LITERAL:
        return IdentifierCaseCheck.VALUE_TYPES.has(typeof init.value) || init.regex !== undefined;

      case NodeType.UNARY_EXPRESSION:
        return init.argument?.type === NodeType.LITERAL && typeof init.argument.value === "number";

      case NodeType.TEMPLATE_LITERAL:
        return init.expressions.length === 0;

      // anything computed is not a literal
      default:
        return false;
    }
  }


  /**
   * Collect the member names the file assigns to or updates.
   */
  #indexAssignedMembers() {
    for (const node of this._source.nodes) {
      // the target of an assignment, or the operand of an increment
      let target = null;
      if (node.type === NodeType.ASSIGNMENT_EXPRESSION) {
        target = node.left;
      }
      else if (node.type === NodeType.UPDATE_EXPRESSION) {
        target = node.argument;
      }

      // guard: only a member reached by its name is a field of a class
      if (target === null || target.type !== NodeType.MEMBER_EXPRESSION || target.computed) {
        continue;
      }
      const isPrivate = target.property.type === NodeType.PRIVATE_IDENTIFIER;
      const assigned = SyntaxShapes.nameOf(target.property) ?? "";
      this.#assignedMembers.add(`${isPrivate ? SourceFile.PRIVATE_PREFIX : ""}${assigned}`);
    }
  }


  /**
   * Judge the name of one constant.
   *
   * @param {string} name - Name as declared, with its visibility prefix.
   * @param {AstNode | null} init - Initializer of the constant.
   * @param {number} line - Line the constant is declared on.
   */
  #checkConstant(name, init, line) {
    // a frozen object literal is a constant table or an enum; a frozen array is a constant list
    const bare = name.replace(IdentifierCaseCheck.VISIBILITY_RE, "");
    const isFrozen = init !== null && SyntaxShapes.isFreezeCall(init);
    const frozen = isFrozen && init.type === NodeType.CALL_EXPRESSION ? init.arguments[0] ?? null : null;
    const isFrozenObject = frozen !== null && frozen.type === NodeType.OBJECT_EXPRESSION;
    const isFrozenArray = frozen !== null && frozen.type === NodeType.ARRAY_EXPRESSION;

    // guard: a binding of anything else is an object, not a constant value
    if (!IdentifierCaseCheck.isLiteralValue(init) && !isFrozenObject && !isFrozenArray) {
      return;
    }
    const isAccepted = IdentifierCaseCheck.UPPER_RE.test(bare)
      || (isFrozenObject && IdentifierCaseCheck.PASCAL_RE.test(bare));
    if (!isAccepted) {
      this._reportUnlessWaived(line, Messages.IDS.CONSTANT_CASE, { name });
    }
  }


  /**
   * Judge the constants a node declares.
   *
   * @param {AstNode} node - Any node of the tree.
   */
  #checkConstants(node) {
    // a static field is a constant unless the file assigns to it again
    if (node.type === NodeType.PROPERTY_DEFINITION) {
      const name = SourceFile.memberName(node);
      if (node.static && name !== null && !this.#assignedMembers.has(name)) {
        this.#checkConstant(name, node.value ?? null, node.loc.start.line);
      }
      return;
    }

    // guard: only a `const` at module level is a module constant
    if (node.type !== NodeType.VARIABLE_DECLARATION || node.kind !== IdentifierCaseCheck.KIND_CONST) {
      return;
    }
    const isModuleConst = this._source.functionAround(node) === null && this._source.isStatement(node);
    const parent = isModuleConst ? this._source.parentOf(node) : null;
    if (parent === null || (parent.type !== NodeType.PROGRAM && parent.type !== NodeType.EXPORT_NAMED)) {
      return;
    }
    for (const declarator of node.declarations) {
      if (declarator.id.type === NodeType.IDENTIFIER) {
        this.#checkConstant(declarator.id.name, declarator.init ?? null, declarator.loc.start.line);
      }
    }
  }


  /**
   * Look for names written in another case than their kind takes.
   *
   * @override
   */
  run() {
    this.#indexAssignedMembers();
    for (const node of this._source.nodes) {
      // a class name is PascalCase
      const className = SourceFile.isClass(node) ? node.id?.name ?? null : null;
      if (className !== null && !IdentifierCaseCheck.PASCAL_RE.test(className)) {
        this._reportUnlessWaived(node.loc.start.line, Messages.IDS.CLASS_NAME_CASE, { name: className });
      }

      // an acronym is written as a word in every name that holds camelCase words
      for (const { name, line } of IdentifierCaseCheck.listDeclared(node)) {
        const bare = name.replace(IdentifierCaseCheck.VISIBILITY_RE, "");
        const isJudged = !IdentifierCaseCheck.ALL_CAPS_RE.test(bare)
          && !IdentifierCaseCheck.PLATFORM_NAMES.has(bare);
        if (isJudged && IdentifierCaseCheck.ACRONYM_RE.test(bare)) {
          this._reportUnlessWaived(line, Messages.IDS.ACRONYM_CASE, { name });
        }
      }
      this.#checkConstants(node);
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a name carries the prefix or suffix its role fixes.
 *
 * A caught error is named `error`, an abstract class opens with `Base`, a class derived from an error class ends
 * in `Error`, and a bounded type parameter is the name of its bound followed by `Type`.
 */
class RoleNameCheck extends BaseCheck
{
  // Name every caught error is bound to.
  static ERROR_NAME = "error";

  // Words a finding uses for a destructured binding, which has no name of its own.
  static PATTERN_LABEL = "a destructuring pattern";

  // Pattern of the tag that marks a class as abstract.
  static ABSTRACT_TAG_RE = /^\s*\*\s*@abstract\b/m;

  // Pattern of the name an abstract class takes.
  static BASE_NAME_RE = /^Base[A-Z]/;

  // Suffix of the name of an error class.
  static ERROR_SUFFIX = "Error";

  // Suffix of the name of a bounded type parameter.
  static TYPE_SUFFIX = "Type";

  // Pattern of a type parameter bounded by a named class: the bound, then the name of the parameter.
  static TEMPLATE_RE = /@template\s*\{\s*([A-Z][\w$.]*)\s*\}\s*([\w$]+)/g;

  // Separator of the parts of a qualified name.
  static QUALIFIER = ".";

  // Line terminator counted to place a tag on its line.
  static NEWLINE = "\n";


  /**
   * Judge the name a `catch` clause binds the error to.
   *
   * @param {NodeOf<"CatchClause">} clause - A `catch` clause.
   */
  #checkCatch(clause) {
    // guard: a clause without a binding, or with the fixed name, is as the canon writes it
    const param = clause.param ?? null;
    const bound = SyntaxShapes.nameOf(param);
    if (param === null || bound === RoleNameCheck.ERROR_NAME) {
      return;
    }
    const name = param.type === NodeType.IDENTIFIER ? param.name : RoleNameCheck.PATTERN_LABEL;
    this._reportUnlessWaived(clause.loc.start.line, Messages.IDS.CATCH_BINDING_NAME, { name });
  }


  /**
   * Judge the name of a class by what it is and what it derives from.
   *
   * @param {NodeOf<"ClassDeclaration">} node - A class declaration with a name.
   */
  #checkClass(node) {
    // an abstract class says so in its documentation block
    const name = node.id?.name ?? "";
    const line = node.loc.start.line;
    const doc = this._source.docBlockAbove(this._source.statementStartOf(line) ?? line);
    const isAbstract = doc !== null && RoleNameCheck.ABSTRACT_TAG_RE.test(doc.text);
    if (isAbstract && !RoleNameCheck.BASE_NAME_RE.test(name)) {
      this._reportUnlessWaived(line, Messages.IDS.BASE_PREFIX, { name });
    }

    // guard: a class with no parent derives from no error class
    const base = node.superClass ?? null;
    if (base === null) {
      return;
    }
    const parent = base.type === NodeType.MEMBER_EXPRESSION ? base.property : base;
    const isError = parent.type === NodeType.IDENTIFIER && parent.name.endsWith(RoleNameCheck.ERROR_SUFFIX);
    if (isError && !name.endsWith(RoleNameCheck.ERROR_SUFFIX)) {
      this._reportUnlessWaived(line, Messages.IDS.ERROR_SUFFIX, { name });
    }
  }


  /**
   * Judge the bounded type parameters the documentation blocks declare.
   */
  #checkTypeParams() {
    for (const comment of this._source.comments) {
      // guard: type parameters are declared in documentation blocks only
      if (!comment.isDoc) {
        continue;
      }
      for (const match of comment.text.matchAll(RoleNameCheck.TEMPLATE_RE)) {
        const expected = `${match[1].split(RoleNameCheck.QUALIFIER).at(-1)}${RoleNameCheck.TYPE_SUFFIX}`;
        if (match[2] !== expected) {
          const offset = comment.text.slice(0, match.index).split(RoleNameCheck.NEWLINE).length - 1;
          const params = { name: match[2], expected };
          this._reportUnlessWaived(comment.startLine + offset, Messages.IDS.TYPE_PARAM_NAME, params);
        }
      }
    }
  }


  /**
   * Look for names that lack what their role fixes.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      if (node.type === NodeType.CATCH_CLAUSE) {
        this.#checkCatch(node);
      }
      else if (node.type === NodeType.CLASS_DECLARATION && node.id !== null) {
        this.#checkClass(node);
      }
    }
    this.#checkTypeParams();
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that the instance, its class and its prototype are never bound to a local name.
 */
class ThisAliasCheck extends BaseCheck
{
  // Name of the member that holds the class of an instance.
  static CONSTRUCTOR_NAME = "constructor";

  // Name of the object whose method reads the prototype of an instance.
  static PROTOTYPE_OBJECT = "Object";

  // Name of the method that reads the prototype of an instance.
  static PROTOTYPE_METHOD = "getPrototypeOf";

  // Operator of a plain assignment.
  static ASSIGN = "=";


  /**
   * Tell whether an expression is the instance, its class or its prototype.
   *
   * @param {AstNode | null} node - Expression bound to a name.
   * @returns {boolean} `true` for `this`, `this.constructor` and `Object.getPrototypeOf(this)`.
   */
  static isInstanceAccessor(node) {
    // guard: a declaration without an initializer binds nothing
    if (node === null) {
      return false;
    }
    switch (node.type) {
      case NodeType.THIS_EXPRESSION:
        return true;

      case NodeType.MEMBER_EXPRESSION:
        return node.object.type === NodeType.THIS_EXPRESSION && !node.computed
          && SyntaxShapes.nameOf(node.property) === ThisAliasCheck.CONSTRUCTOR_NAME;

      case NodeType.CALL_EXPRESSION:
        return node.callee.type === NodeType.MEMBER_EXPRESSION
          && SyntaxShapes.nameOf(node.callee.object) === ThisAliasCheck.PROTOTYPE_OBJECT
          && SyntaxShapes.nameOf(node.callee.property) === ThisAliasCheck.PROTOTYPE_METHOD
          && node.arguments[0]?.type === NodeType.THIS_EXPRESSION;

      // any other expression is a value of its own
      default:
        return false;
    }
  }


  /**
   * Look for local names bound to the instance, destructuring of the instance included.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      // a declaration binds its initializer, an assignment to a plain name binds its right side
      const isDeclared = node.type === NodeType.VARIABLE_DECLARATOR
        && ThisAliasCheck.isInstanceAccessor(node.init ?? null);
      const isAssigned = node.type === NodeType.ASSIGNMENT_EXPRESSION && node.operator === ThisAliasCheck.ASSIGN
        && node.left.type !== NodeType.MEMBER_EXPRESSION && ThisAliasCheck.isInstanceAccessor(node.right);
      if (isDeclared || isAssigned) {
        this._reportUnlessWaived(node.loc.start.line, Messages.IDS.THIS_ALIAS);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a source file and the directory of a package are named in lowercase kebab-case.
 *
 * A file whose top level declares one class, and no other class or function, is named after that class. A
 * directory is judged on its index file, so one directory gives one finding.
 */
class FileNameCheck extends BaseCheck
{
  // Pattern of a file name: lower-case words joined by hyphens, with dotted parts such as `.test` and `.config`.
  static FILE_RE = /^[a-z0-9]+(?:[-.][a-z0-9]+)*$/;

  // Pattern of a directory name: lower-case words joined by hyphens.
  static DIRECTORY_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

  // Separator of the dotted parts of a file name.
  static DOT = ".";

  // Separator of the words of a kebab-case name.
  static HYPHEN = "-";

  // Stem of the file that stands for its directory.
  static INDEX_STEM = "index";

  // Pattern of the places a PascalCase name splits into words.
  static WORD_BREAK_RE = /(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])/g;

  // Setting that carries the root of the project.
  static KEY_PROJECT_ROOT = "project_root";

  // Line a finding about the file as a whole is reported on.
  static FIRST_LINE = 1;


  /**
   * Spell a PascalCase name in kebab-case.
   *
   * @param {string} name - Name of a class.
   * @returns {string} The words of the name in lower case, joined by hyphens.
   */
  static toKebab(name) {
    return name.replace(FileNameCheck.WORD_BREAK_RE, FileNameCheck.HYPHEN).toLowerCase();
  }


  /**
   * Find the class a file exists to carry.
   *
   * @returns {NodeOf<"ClassDeclaration"> | null} The one class declared at the top level, exported or not,
   *   when the file declares no other class and no function there; `null` otherwise.
   */
  #findOnlyClass() {
    // an export carries the declaration it exports
    const declared = this._source.ast.body
      .map((statement) => (
        statement.type === NodeType.EXPORT_NAMED || statement.type === NodeType.EXPORT_DEFAULT
          ? statement.declaration ?? null
          : statement
      ))
      .filter((node) => node !== null)
      .filter((node) => node.type === NodeType.CLASS_DECLARATION || node.type === NodeType.FUNCTION_DECLARATION);

    // guard: a file of several classes, or of a class beside functions, is named for what it holds together
    const [ only ] = declared;
    const isOnlyClass = declared.length === 1 && only.type === NodeType.CLASS_DECLARATION && only.id !== null;
    return isOnlyClass && only.type === NodeType.CLASS_DECLARATION ? only : null;
  }


  /**
   * Judge the name of the directory an index file stands for.
   *
   * @param {string} filePath - Absolute path of the index file.
   */
  #checkDirectory(filePath) {
    // guard: without a project root the directory may be anything, and the root itself is not a package
    const rootDir = this._config[FileNameCheck.KEY_PROJECT_ROOT];
    const dirPath = path.dirname(filePath);
    if (typeof rootDir !== "string" || path.resolve(rootDir) === dirPath) {
      return;
    }
    const name = path.basename(dirPath);
    if (!FileNameCheck.DIRECTORY_RE.test(name)) {
      this._reportUnlessWaived(FileNameCheck.FIRST_LINE, Messages.IDS.DIRECTORY_NAME, { name });
    }
  }


  /**
   * Look for a malformed file name, a file not named after its one class and a malformed directory name.
   *
   * @override
   */
  run() {
    // the name itself
    const filePath = path.resolve(this._source.filePath);
    const name = path.basename(filePath);
    if (!FileNameCheck.FILE_RE.test(name)) {
      this._reportUnlessWaived(FileNameCheck.FIRST_LINE, Messages.IDS.FILE_NAME, { name });
    }

    // an index file stands for its directory and is named after no class
    const stem = name.split(FileNameCheck.DOT)[0];
    if (stem === FileNameCheck.INDEX_STEM) {
      this.#checkDirectory(filePath);
      return;
    }

    // guard: only a file that carries one class and nothing beside it is named after the class
    const only = this.#findOnlyClass();
    if (only === null) {
      return;
    }
    const className = only.id?.name ?? "";
    const expected = FileNameCheck.toKebab(className);
    if (stem !== expected) {
      const line = this._source.statementStartOf(only.loc.start.line) ?? only.loc.start.line;
      this._reportUnlessWaived(line, Messages.IDS.FILE_CLASS_NAME, { name: className, expected });
    }
  }
}


module.exports.IdentifierCaseCheck = IdentifierCaseCheck;
module.exports.RoleNameCheck = RoleNameCheck;
module.exports.ThisAliasCheck = ThisAliasCheck;
module.exports.FileNameCheck = FileNameCheck;
