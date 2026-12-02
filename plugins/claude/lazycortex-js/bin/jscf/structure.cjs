const path = require("node:path");

const { BaseCheck } = require("./base-check.cjs");
const { Messages } = require("./messages.cjs");
const { SourceFile } = require("./source.cjs");
const { SyntaxShapes } = require("./syntax-shapes.cjs");
const { NodeType } = require("./types.cjs");

/**
 * @import { AstNode, ClassNode, FunctionNode, NodeOf } from "./types.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * Rules about what stands at the top level of a module and how it is exported.
 *
 * A module holds no `let`, freezes its object and array constants, names nothing with a leading underscore,
 * declares its functions as functions, puts its constants and type definitions above its classes and functions,
 * writes `export` on the declaration, and never exports a name equal to its own file name. An index file holds
 * re-exports only.
 */
class ModuleStructureCheck extends BaseCheck
{
  // Pattern of the file name of a directory's public surface written as a module.
  static INDEX_FILE_RE = /^index\.m?js$/;

  // Pattern of the extension of a source file, the `.test` part of a test file included.
  static EXTENSION_RE = /(?:\.test)?\.(?:js|mjs|cjs)$/;

  // Pattern of a hyphen and the letter it joins on, in a kebab-case file name.
  static HYPHEN_RE = /-([a-z0-9])/g;

  // Pattern of a name written in upper snake case, and of a name that opens with an underscore.
  static CONSTANT_NAME_RE = /^[A-Z][A-Z0-9_]*$/;
  // Pattern of a name that opens with an underscore.
  static UNDERSCORE_RE = /^_/;

  // Pattern of a documentation block that defines a type.
  static TYPE_BLOCK_RE = /@(?:typedef|callback)\b/;

  // Kinds of a variable declaration the rules read by name.
  static KIND_LET = "let";
  // Kind of a declaration that declares a constant.
  static KIND_CONST = "const";

  /**
   * Word a finding uses for each literal a constant must not hold unfrozen.
   *
   * @type {ReadonlyMap<string, string>}
   */
  static LITERAL_WORDS = new Map([
    [ NodeType.OBJECT_EXPRESSION, "object" ],
    [ NodeType.ARRAY_EXPRESSION, "array" ],
  ]);

  // Words a finding uses for what stands below the first class or function.
  static WORD_CONSTANT = "constant";
  // Word a finding uses for a type definition that stands below the first class or function.
  static WORD_TYPE = "type definition";

  /**
   * Node types that store a function in a value.
   *
   * @type {ReadonlySet<string>}
   */
  static FUNCTION_VALUE_TYPES = new Set([ NodeType.ARROW_FUNCTION, NodeType.FUNCTION_EXPRESSION ]);

  /**
   * Node types that declare a class or a function.
   *
   * @type {ReadonlySet<string>}
   */
  static UNIT_TYPES = new Set([ NodeType.CLASS_DECLARATION, NodeType.FUNCTION_DECLARATION ]);

  /**
   * Names of the classes and functions declared above the statement under check.
   *
   * @type {Set<string>}
   */
  #unitNames = new Set();

  /**
   * First line of the first class or function of the module, its comments included, or `null` before one is met.
   *
   * @type {number | null}
   */
  #firstUnitLine = null;


  /**
   * Whether the file under check is the public surface of its directory.
   *
   * @type {boolean}
   */
  get #isIndexFile() {
    return ModuleStructureCheck.INDEX_FILE_RE.test(path.basename(this._source.filePath));
  }


  /**
   * Judge the name of a module-level declaration.
   *
   * @param {string} name - Declared name.
   * @param {number} line - Line of the declaration.
   */
  #checkName(name, line) {
    if (ModuleStructureCheck.UNDERSCORE_RE.test(name)) {
      this._reportUnlessWaived(line, Messages.IDS.MODULE_UNDERSCORE, { name });
    }
  }


  /**
   * Judge how a top-level statement exports.
   *
   * @param {AstNode} statement - Top-level statement.
   */
  #checkExportForm(statement) {
    // an index file re-exports and does nothing else
    const line = statement.loc.start.line;
    const isExport = statement.type === NodeType.EXPORT_ALL || statement.type === NodeType.EXPORT_NAMED;
    const hasSource = "source" in statement && (statement.source ?? null) !== null;
    const isDirective = statement.type === NodeType.EXPRESSION_STATEMENT && typeof statement.directive === "string";
    if (this.#isIndexFile) {
      if (!(isExport && hasSource) && !isDirective) {
        this._reportUnlessWaived(line, Messages.IDS.INDEX_NOT_REEXPORT);
      }
      return;
    }

    // anywhere else `export` is written on the declaration, never as a list of names declared elsewhere
    if (statement.type === NodeType.EXPORT_NAMED && statement.declaration === null && !hasSource) {
      this._reportUnlessWaived(line, Messages.IDS.EXPORT_LIST);
    }
  }


  /**
   * Tell whether a value needs a class or a function declared above it.
   *
   * @param {AstNode} init - Initializer of a module-level constant.
   * @returns {boolean} `true` when the initializer names a class or a function the module declared before it.
   */
  #isBuiltFromUnit(init) {
    /** @type {(inner: AstNode) => boolean} */
    const isUnitName = (inner) => inner.type === NodeType.IDENTIFIER && this.#unitNames.has(inner.name);
    return SyntaxShapes.nodesInside(this._source, init).some(isUnitName);
  }


  /**
   * Judge one variable a top-level declaration declares.
   *
   * @param {NodeOf<"VariableDeclaration">} declaration - Variable declaration.
   * @param {NodeOf<"VariableDeclarator">} declarator - One declarator of it.
   */
  #checkVariable(declaration, declarator) {
    // guard: a destructured target is an import or an unpacking, not a named module-level value
    if (declarator.id.type !== NodeType.IDENTIFIER) {
      return;
    }

    // the name, and the keyword the variable is declared with
    const { name } = declarator.id;
    const line = declarator.loc.start.line;
    this.#checkName(name, line);
    if (declaration.kind === ModuleStructureCheck.KIND_LET) {
      this._reportUnlessWaived(line, Messages.IDS.MODULE_LET, { name });
    }

    // guard: a variable with no value has no form to judge
    const init = declarator.init ?? null;
    if (init === null) {
      return;
    }

    // a function belongs in a function declaration
    if (ModuleStructureCheck.FUNCTION_VALUE_TYPES.has(init.type)) {
      this._reportUnlessWaived(line, Messages.IDS.FUNCTION_AS_CONST, { name });
      return;
    }

    // an object or an array a constant holds is frozen
    const kind = ModuleStructureCheck.LITERAL_WORDS.get(init.type);
    if (declaration.kind === ModuleStructureCheck.KIND_CONST && kind !== undefined) {
      this._reportUnlessWaived(line, Messages.IDS.MODULE_UNFROZEN, { name, kind });
    }

    // a constant or an enum stands above the classes and functions, unless it is built from one of them
    const isEnumLiteral = SyntaxShapes.isFreezeCall(init) && init.type === NodeType.CALL_EXPRESSION
      && init.arguments[0]?.type === NodeType.OBJECT_EXPRESSION;
    const isConstant = ModuleStructureCheck.CONSTANT_NAME_RE.test(name) || isEnumLiteral;
    if (this.#firstUnitLine !== null && isConstant && !this.#isBuiltFromUnit(init)) {
      this._report(line, Messages.IDS.MODULE_ORDER, { kind: ModuleStructureCheck.WORD_CONSTANT, name });
    }
  }


  /**
   * Look for type definitions that stand below the first class or function.
   */
  #checkTypeBlocks() {
    // guard: a module with no class and no function has no order to break
    if (this.#firstUnitLine === null) {
      return;
    }
    for (const comment of this._source.comments) {
      // guard: only a standalone block that defines a type, between the top-level statements, is judged
      const isTypeBlock = comment.isDoc && comment.isStandalone && comment.startLine > this.#firstUnitLine
        && ModuleStructureCheck.TYPE_BLOCK_RE.test(comment.text);
      /** @type {(statement: AstNode) => boolean} */
      const isAround = ({ loc }) => loc.start.line <= comment.startLine && comment.endLine <= loc.end.line;
      const isInside = this._source.ast.body.some(isAround);
      if (!isTypeBlock || isInside) {
        continue;
      }
      for (const name of SyntaxShapes.typeNamesOf(comment.text)) {
        this._report(comment.startLine, Messages.IDS.MODULE_ORDER, { kind: ModuleStructureCheck.WORD_TYPE, name });
      }
    }
  }


  /**
   * Look for an export that carries the name of the file it stands in.
   */
  #checkExportedNames() {
    // guard: an index file exports what its directory holds, under the names of others
    const fileName = path.basename(this._source.filePath);
    if (this.#isIndexFile) {
      return;
    }

    // the file name as an identifier: `chapter-builder.js` reads `chapterBuilder`
    const stem = fileName.replace(ModuleStructureCheck.EXTENSION_RE, "");
    const own = stem.replace(ModuleStructureCheck.HYPHEN_RE, (_whole, letter) => letter.toUpperCase());
    for (const [ name, line ] of SyntaxShapes.exportedNames(this._source)) {
      if (name === own) {
        this._reportUnlessWaived(line, Messages.IDS.EXPORT_NAMED_AS_FILE, { name });
      }
    }
  }


  /**
   * Look for top-level statements that break the structure of a module.
   *
   * @override
   */
  run() {
    for (const statement of this._source.ast.body) {
      // the export form first, then what the statement declares
      this.#checkExportForm(statement);
      const declaration = SyntaxShapes.declarationOf(statement);
      if (declaration.type === NodeType.VARIABLE_DECLARATION) {
        for (const declarator of declaration.declarations) {
          this.#checkVariable(declaration, declarator);
        }
      }

      // guard: only a class or a function opens the part of the module the constants stand above
      if (!ModuleStructureCheck.UNIT_TYPES.has(declaration.type)) {
        continue;
      }
      const name = "id" in declaration ? SyntaxShapes.nameOf(declaration.id) ?? "" : "";
      this.#checkName(name, statement.loc.start.line);
      this.#unitNames.add(name);
      this.#firstUnitLine ??= this._source.leadStart(statement.loc.start.line);
    }
    this.#checkTypeBlocks();
    this.#checkExportedNames();
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rules about enums: frozen objects of constants paired with a type definition of the same name.
 *
 * A module-level constant initialised by `Object.freeze({ … })` is an enum when a `@typedef` of its name stands in
 * the file, or when its name is PascalCase and either ends in an approved enum suffix or every member is an
 * upper-snake-case key with a string or number value. An enum ends in an approved suffix, names its members in
 * upper snake case, has its type definition, never mixes string and number values, holds distinct powers of two
 * when it is a `Flags` enum, and lives in the `types` file of its directory when it is exported.
 */
class EnumCheck extends BaseCheck
{
  // Suffixes that mark a name as an enum, the bitmask one last.
  static SUFFIXES = Object.freeze([
    "Type",
    "Mode",
    "Phase",
    "State",
    "Level",
    "Layer",
    "Kind",
    "Scope",
    "Role",
    "Policy",
    "Category",
    "Depth",
    "Prop",
    "Id",
    "Flags",
  ]);

  // Suffix of an enum whose members are bit masks.
  static FLAGS_SUFFIX = "Flags";

  // Pattern of a PascalCase name, and of an upper-snake-case member name.
  static PASCAL_NAME_RE = /^[A-Z][A-Za-z0-9]*[a-z][A-Za-z0-9]*$/;
  // Pattern of an upper-snake-case member name.
  static MEMBER_NAME_RE = /^[A-Z][A-Z0-9_]*$/;

  // Pattern of the file name enums live in.
  static TYPES_FILE_RE = /^types\.(?:js|mjs|cjs)$/;

  // Kind of the declaration that declares a constant.
  static KIND_CONST = "const";

  // Operators that spell a power of two, and the one that turns a number into a negative one.
  static OP_SHIFT = "<<";
  // Operator that raises a number to a power.
  static OP_POWER = "**";
  // Operator that turns a number into a negative one.
  static OP_MINUS = "-";

  // Types a member value has.
  static TYPE_STRING = "string";
  // Type of a member value written as a number.
  static TYPE_NUMBER = "number";


  /**
   * Read the plain members of the literal an enum is frozen from.
   *
   * @param {NodeOf<"ObjectExpression">} literal - Object literal given to `Object.freeze`.
   * @returns {Array<NodeOf<"Property">>} The properties with a plain name for a key; spreads and computed keys
   *   left out.
   */
  static #membersOf(literal) {
    /** @type {Array<NodeOf<"Property">>} */
    const members = [];
    for (const property of literal.properties) {
      if (property.type === NodeType.PROPERTY && !property.computed && property.key.type === NodeType.IDENTIFIER) {
        members.push(property);
      }
    }
    return members;
  }


  /**
   * Read the value of a member written as a literal.
   *
   * @param {AstNode} node - Value of a member.
   * @returns {string | number | null} Value of the member, a minus sign applied, or `null` for any other
   *   expression.
   */
  static #literalValueOf(node) {
    // a minus sign in front of a number belongs to the number
    const isNegative = node.type === NodeType.UNARY_EXPRESSION && node.operator === EnumCheck.OP_MINUS;
    const literal = isNegative ? node.argument : node;
    const value = literal !== null && literal.type === NodeType.LITERAL ? literal.value : null;
    if (typeof value !== "string" && typeof value !== "number") {
      return null;
    }
    return isNegative ? -Number(value) : value;
  }


  /**
   * Read the number a member of a bitmask enum stands for.
   *
   * @param {AstNode} node - Value of a member.
   * @returns {number | null} Bits the member stands for, a shift or a power of literals worked out, or `null`
   *   for any other expression.
   */
  static #flagValueOf(node) {
    // guard: a number written out stands for itself
    if (node.type !== NodeType.BINARY_EXPRESSION) {
      const value = EnumCheck.#literalValueOf(node);
      return typeof value === "number" ? value : null;
    }

    // a shift and a power are the usual spellings of one bit
    const base = EnumCheck.#literalValueOf(node.left);
    const exponent = EnumCheck.#literalValueOf(node.right);
    if (typeof base !== "number" || typeof exponent !== "number") {
      return null;
    }
    switch (node.operator) {
      // one bit moved left
      case EnumCheck.OP_SHIFT:
        return base << exponent;

      case EnumCheck.OP_POWER:
        return base ** exponent;

      // any other operation is not read
      default:
        return null;
    }
  }


  /**
   * Tell whether a name ends in an approved enum suffix.
   *
   * @param {string} name - Name of a constant.
   * @returns {boolean} `true` when one of the suffixes closes the name.
   */
  static #hasSuffix(name) {
    return EnumCheck.SUFFIXES.some((suffix) => name.endsWith(suffix));
  }


  /**
   * Judge the values of an enum.
   *
   * @param {string} name - Name of the enum.
   * @param {number} line - Line of its declaration.
   * @param {Array<NodeOf<"Property">>} members - Its members.
   */
  #checkValues(name, line, members) {
    // strings and numbers never share one enum
    /** @type {Set<string>} */
    const kinds = new Set(members.map((member) => typeof EnumCheck.#literalValueOf(member.value)));
    if (kinds.has(EnumCheck.TYPE_STRING) && kinds.has(EnumCheck.TYPE_NUMBER)) {
      this._report(line, Messages.IDS.ENUM_MIXED_VALUES, { name });
    }

    // guard: only a bitmask enum has bits to tell apart
    if (!name.endsWith(EnumCheck.FLAGS_SUFFIX)) {
      return;
    }
    const taken = new Set();
    for (const member of members) {
      // guard: a member whose value is not written out cannot be read
      const value = EnumCheck.#flagValueOf(member.value);
      if (value === null) {
        continue;
      }
      const isOwnBit = value > 0 && Number.isInteger(Math.log2(value)) && !taken.has(value);
      if (!isOwnBit) {
        this._reportUnlessWaived(member.loc.start.line,
                                 Messages.IDS.ENUM_FLAGS_VALUE,
                                 { name, member: SyntaxShapes.nameOf(member.key) ?? "" });
      }
      taken.add(value);
    }
  }


  /**
   * Judge one module-level constant frozen from an object literal.
   *
   * @param {NodeOf<"VariableDeclarator">} declarator - Declarator of the constant.
   * @param {Set<string>} typeNames - Names of the types the file defines.
   * @param {Map<string, number>} exported - Names the file exports.
   */
  #checkConstant(declarator, typeNames, exported) {
    // what marks the constant as an enum
    const name = SyntaxShapes.nameOf(declarator.id) ?? "";
    const line = declarator.loc.start.line;
    const init = declarator.init ?? null;
    const first = init !== null && init.type === NodeType.CALL_EXPRESSION ? init.arguments[0] ?? null : null;
    const literal = first !== null && first.type === NodeType.OBJECT_EXPRESSION ? first : null;
    const members = literal === null ? [] : EnumCheck.#membersOf(literal);
    const hasTypedef = typeNames.has(name);
    const hasSuffix = EnumCheck.#hasSuffix(name);
    /** @type {(member: NodeOf<"Property">) => boolean} */
    const isConstant = (member) => EnumCheck.MEMBER_NAME_RE.test(SyntaxShapes.nameOf(member.key) ?? "")
      && EnumCheck.#literalValueOf(member.value) !== null;
    const isAllConstants = literal !== null && members.length > 0
      && members.length === literal.properties.length
      && members.every(isConstant);

    // guard: a frozen map of values that nothing marks as an enum is a plain constant
    const isEnum = hasTypedef || (EnumCheck.PASCAL_NAME_RE.test(name) && (hasSuffix || isAllConstants));
    if (!isEnum) {
      return;
    }

    // the name and the names of the members
    if (!hasSuffix) {
      this._reportUnlessWaived(line, Messages.IDS.ENUM_SUFFIX, { name });
    }
    for (const member of members) {
      const memberName = SyntaxShapes.nameOf(member.key) ?? "";
      if (!EnumCheck.MEMBER_NAME_RE.test(memberName)) {
        this._reportUnlessWaived(member.loc.start.line,
                                 Messages.IDS.ENUM_MEMBER_CASE,
                                 { name, member: memberName });
      }
    }

    // the type that stands for one member, the values, and the file the enum lives in
    if (!hasTypedef) {
      this._report(line, Messages.IDS.ENUM_NO_TYPEDEF, { name });
    }
    this.#checkValues(name, line, members);
    const isInTypesFile = EnumCheck.TYPES_FILE_RE.test(path.basename(this._source.filePath));
    if (exported.has(name) && !isInTypesFile) {
      this._reportUnlessWaived(line, Messages.IDS.ENUM_PLACEMENT, { name });
    }
  }


  /**
   * Look for enums that break the rules of their kind.
   *
   * @override
   */
  run() {
    // the types and the exports of the file are read once
    const docs = this._source.comments.filter((comment) => comment.isDoc);
    const typeNames = new Set(docs.flatMap((comment) => SyntaxShapes.typeNamesOf(comment.text)));
    const exported = SyntaxShapes.exportedNames(this._source);
    for (const statement of this._source.ast.body) {
      // guard: only a constant declaration can declare an enum
      const declaration = SyntaxShapes.declarationOf(statement);
      const isConstant = declaration.type === NodeType.VARIABLE_DECLARATION
        && declaration.kind === EnumCheck.KIND_CONST;
      if (!isConstant) {
        continue;
      }
      for (const declarator of declaration.declarations) {
        const isFrozenLiteral = declarator.id.type === NodeType.IDENTIFIER
          && SyntaxShapes.isFreezeCall(declarator.init)
          && declarator.init?.type === NodeType.CALL_EXPRESSION
          && declarator.init.arguments[0]?.type === NodeType.OBJECT_EXPRESSION;
        if (isFrozenLiteral) {
          this.#checkConstant(declarator, typeNames, exported);
        }
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rules about the members of a class: where its fields are declared and in which order its members stand.
 *
 * Every field is declared in the class body, above the methods; a static constant stands above the instance
 * fields; the constructor is the first method. A class that extends another may assign a field its base class
 * declares, so its assignments are not judged.
 */
class ClassShapeCheck extends BaseCheck
{
  // Pattern of the visibility prefix of a member name, and of a name written in upper snake case.
  static VISIBILITY_RE = /^[#_]+/;
  // Pattern of a name written in upper snake case.
  static CONSTANT_NAME_RE = /^[A-Z][A-Z0-9_]*$/;

  // Kinds of a method definition the rules read by name.
  static KIND_CONSTRUCTOR = "constructor";
  // Kind of the method definition that is a setter.
  static KIND_SETTER = "set";

  // Names shown for a member whose key is computed and for a class that has no name.
  static COMPUTED_NAME = "[computed]";
  // Name shown for a class that has no name.
  static ANONYMOUS = "<anonymous>";

  /**
   * Fields already reported, each as the class it belongs to, its level and its name.
   *
   * @type {Set<string>}
   */
  #reportedFields = new Set();


  /**
   * Judge the order of the members of one class.
   *
   * @param {NodeOf<"ClassBody">} classBody - Body of the class.
   */
  #checkOrder(classBody) {
    let firstMethodName = null;
    let hasInstanceField = false;
    for (const member of classBody.body) {
      // guard: a static block has no name and no place the canon prescribes
      if (member.type === NodeType.STATIC_BLOCK) {
        continue;
      }
      const name = SourceFile.memberName(member) ?? ClassShapeCheck.COMPUTED_NAME;
      const line = member.loc.start.line;
      switch (member.type) {
        // a field stands above every method, a static constant above every instance field
        case NodeType.PROPERTY_DEFINITION: {
          const isConstant = member.static
            && ClassShapeCheck.CONSTANT_NAME_RE.test(name.replace(ClassShapeCheck.VISIBILITY_RE, ""));
          if (firstMethodName !== null) {
            this._report(line, Messages.IDS.FIELD_BELOW_METHOD, { name });
          }
          else if (isConstant && hasInstanceField) {
            this._report(line, Messages.IDS.MEMBER_ORDER_STATIC, { name });
          }
          hasInstanceField = hasInstanceField || !member.static;
          break;
        }

        // the constructor is the first method
        case NodeType.METHOD_DEFINITION:
          if (member.kind === ClassShapeCheck.KIND_CONSTRUCTOR && firstMethodName !== null) {
            this._report(line, Messages.IDS.CONSTRUCTOR_ORDER, { name: firstMethodName });
          }
          firstMethodName ??= name;
          break;

        // nothing else stands in a class body
        default:
          break;
      }
    }
  }


  /**
   * Find the class whose instance, or whose constructor, `this` stands for at a node.
   *
   * @param {AstNode} node - Node inside a class member.
   * @returns {{ classNode: ClassNode, isStatic: boolean } | null} The class and whether the member is static, or
   *   `null` where `this` is not bound by a class.
   */
  #receiverOf(node) {
    for (const ancestor of this._source.listAncestors(node)) {
      // a field initializer and a static block are run with the receiver of their class
      const parent = this._source.parentOf(ancestor);
      if (ancestor.type === NodeType.PROPERTY_DEFINITION || ancestor.type === NodeType.STATIC_BLOCK) {
        const isStatic = ancestor.type === NodeType.STATIC_BLOCK || ancestor.static;
        const classNode = parent === null ? null : this._source.parentOf(parent);
        return classNode === null || !SourceFile.isClass(classNode) ? null : { classNode, isStatic };
      }

      // guard: an arrow function keeps the receiver of the code around it, and other nodes bind none
      if (ancestor.type === NodeType.ARROW_FUNCTION || !SourceFile.isFunction(ancestor)) {
        continue;
      }

      // a method binds its class, any other function binds something else
      const method = parent !== null && parent.type === NodeType.METHOD_DEFINITION ? parent : null;
      const body = method === null ? null : this._source.parentOf(method);
      const classNode = body === null ? null : this._source.parentOf(body);
      return classNode === null || method === null || !SourceFile.isClass(classNode)
        ? null
        : { classNode, isStatic: method.static };
    }
    return null;
  }


  /**
   * Judge an assignment for a field it creates.
   *
   * @param {NodeOf<"AssignmentExpression">} assignment - Assignment expression.
   */
  #checkAssignment(assignment) {
    // guard: only `this.<name> = …` can create a field
    const target = assignment.left;
    if (target.type !== NodeType.MEMBER_EXPRESSION || target.object.type !== NodeType.THIS_EXPRESSION
      || target.computed || target.property.type !== NodeType.IDENTIFIER) {
      return;
    }

    // guard: outside a class there is no body to declare in, and a subclass may assign what its base declares
    const receiver = this.#receiverOf(assignment);
    if (receiver === null || (receiver.classNode.superClass ?? null) !== null) {
      return;
    }

    // a field declaration or a setter of the same level accounts for the assignment
    const { name } = target.property;
    /** @type {(member: NodeOf<"MethodDefinition" | "PropertyDefinition" | "StaticBlock">) => boolean} */
    const isDeclaration = (member) => member.type !== NodeType.STATIC_BLOCK && member.static === receiver.isStatic
      && SourceFile.memberName(member) === name
      && (member.type === NodeType.PROPERTY_DEFINITION || member.kind === ClassShapeCheck.KIND_SETTER);
    const isDeclared = receiver.classNode.body.body.some(isDeclaration);
    const key = `${receiver.classNode.start}:${receiver.isStatic}:${name}`;
    if (isDeclared || this.#reportedFields.has(key)) {
      return;
    }

    // one finding per field, on its first assignment
    this.#reportedFields.add(key);
    const owner = receiver.classNode.id?.name ?? ClassShapeCheck.ANONYMOUS;
    this._reportUnlessWaived(assignment.loc.start.line, Messages.IDS.FIELD_UNDECLARED, { name, owner });
  }


  /**
   * Look for fields created outside the class body and for members that stand out of order.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      if (node.type === NodeType.CLASS_BODY) {
        this.#checkOrder(node);
      }
      else if (node.type === NodeType.ASSIGNMENT_EXPRESSION) {
        this.#checkAssignment(node);
      }
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rules about the parameters of functions and methods that a signature alone decides.
 *
 * In a constructor every parameter with a default is an option; a boolean with a default is an option anywhere.
 * The options object — a destructured parameter with at least one defaulted property — is the last parameter,
 * gives every option a default, and takes `= {}` itself when all of them have one. A parameter named `options`
 * is destructured in the signature, never picked apart in the body.
 */
class ParameterDesignCheck extends BaseCheck
{
  // Names of a parameter that receives the options as one value.
  static OPTION_NAMES = new Set([ "options", "opts" ]);

  // Kinds of a method definition the rules read by name.
  static KIND_CONSTRUCTOR = "constructor";
  // Kind of the method definition that is a setter.
  static KIND_SETTER = "set";

  // Name shown for a method whose key is computed.
  static COMPUTED_NAME = "[computed]";


  /**
   * Describe a node that declares a function whose parameters are judged.
   *
   * @param {AstNode} node - Any node of the tree.
   * @returns {{ owner: string, isConstructor: boolean } | null} Name of the function and whether it is a
   *   constructor, or `null` for a callback, a setter and anything that is not a function.
   */
  #describe(node) {
    // a named function declaration
    if (node.type === NodeType.FUNCTION_DECLARATION && node.id !== null) {
      return { owner: node.id.name, isConstructor: false };
    }

    // guard: of the function expressions only a method is judged, and a setter takes the one value it stores
    const parent = this._source.parentOf(node);
    const isMethod = node.type === NodeType.FUNCTION_EXPRESSION && parent?.type === NodeType.METHOD_DEFINITION
      && parent.kind !== ParameterDesignCheck.KIND_SETTER;
    if (!isMethod || parent === null) {
      return null;
    }
    return {
      owner: SourceFile.memberName(parent) ?? ParameterDesignCheck.COMPUTED_NAME,
      isConstructor: parent.kind === ParameterDesignCheck.KIND_CONSTRUCTOR,
    };
  }


  /**
   * Tell whether a parameter target is an options object.
   *
   * @param {AstNode} target - Parameter, without its default.
   * @returns {boolean} `true` for a destructured object with at least one defaulted property.
   */
  static #isOptionsPattern(target) {
    /** @type {(property: NodeOf<"Property" | "RestElement">) => boolean} */
    const hasDefault = (property) => property.type === NodeType.PROPERTY
      && property.value.type === NodeType.ASSIGNMENT_PATTERN;
    return target.type === NodeType.OBJECT_PATTERN && target.properties.some(hasDefault);
  }


  /**
   * Judge the options object of a signature.
   *
   * @param {AstNode} param - Parameter that holds the options object, with its default when it has one.
   * @param {string} owner - Name of the function.
   * @param {boolean} isLast - Whether the parameter closes the signature.
   */
  #checkOptions(param, owner, isLast) {
    // the options close the signature
    const line = param.loc.start.line;
    const hasDefault = param.type === NodeType.ASSIGNMENT_PATTERN;
    const pattern = param.type === NodeType.ASSIGNMENT_PATTERN ? param.left : param;
    if (!isLast) {
      this._reportUnlessWaived(line, Messages.IDS.OPTIONS_NOT_LAST, { owner });
    }

    // every option has a default; a value the call cannot omit is positional
    /** @type {Array<NodeOf<"Property">>} */
    const required = [];
    for (const property of pattern.type === NodeType.OBJECT_PATTERN ? pattern.properties : []) {
      if (property.type === NodeType.PROPERTY && property.value.type !== NodeType.ASSIGNMENT_PATTERN) {
        required.push(property);
      }
    }
    for (const property of required) {
      const name = SyntaxShapes.bindingNames(property.value).join(", ");
      this._reportUnlessWaived(property.loc.start.line, Messages.IDS.OPTION_REQUIRED, { name, owner });
    }

    // when every option can be left out, so can the object
    if (required.length === 0 && !hasDefault) {
      this._reportUnlessWaived(line, Messages.IDS.OPTIONS_NO_DEFAULT, { owner });
    }
  }


  /**
   * Tell whether the body of a function reads a parameter member by member.
   *
   * @param {FunctionNode} func - Function that takes the parameter.
   * @param {string} name - Name of the parameter.
   * @returns {boolean} `true` when the body reads a member of the parameter or destructures it.
   */
  #isPickedApart(func, name) {
    return SyntaxShapes.nodesInside(this._source, func.body).some((inner) => {
      // a member read: `options.mode`
      if (inner.type === NodeType.MEMBER_EXPRESSION) {
        return inner.object.type === NodeType.IDENTIFIER && inner.object.name === name;
      }

      // a destructuring: `const { mode } = options`
      return inner.type === NodeType.VARIABLE_DECLARATOR && inner.id.type === NodeType.OBJECT_PATTERN
        && inner.init?.type === NodeType.IDENTIFIER && inner.init.name === name;
    });
  }


  /**
   * Judge the parameters of one function.
   *
   * @param {FunctionNode} func - Function whose parameters are judged.
   * @param {string} owner - Name of the function.
   * @param {boolean} isConstructor - Whether the function is a constructor.
   */
  #checkParams(func, owner, isConstructor) {
    for (const [ idx, param ] of func.params.entries()) {
      // the options object has rules of its own
      const hasDefault = param.type === NodeType.ASSIGNMENT_PATTERN;
      const target = param.type === NodeType.ASSIGNMENT_PATTERN ? param.left : param;
      if (ParameterDesignCheck.#isOptionsPattern(target)) {
        this.#checkOptions(param, owner, idx === func.params.length - 1);
        continue;
      }

      // guard: of the other parameters only a plain name is judged
      if (target.type !== NodeType.IDENTIFIER) {
        continue;
      }

      // options received under a name and read member by member belong in the signature
      const { name } = target;
      const line = param.loc.start.line;
      if (ParameterDesignCheck.OPTION_NAMES.has(name) && this.#isPickedApart(func, name)) {
        this._reportUnlessWaived(line, Messages.IDS.OPTIONS_NOT_DESTRUCTURED, { name, owner });
        continue;
      }

      // guard: a parameter with no default is a required operand
      if (!hasDefault) {
        continue;
      }

      // a default makes a constructor parameter an option, and a boolean one a flag anywhere
      if (isConstructor) {
        this._reportUnlessWaived(line, Messages.IDS.CONSTRUCTOR_DEFAULT_PARAM, { name });
      }
      else if (param.type === NodeType.ASSIGNMENT_PATTERN && param.right.type === NodeType.LITERAL
        && typeof param.right.value === "boolean") {
        this._reportUnlessWaived(line, Messages.IDS.POSITIONAL_FLAG, { name, owner });
      }
    }
  }


  /**
   * Look for signatures that break the parameter rules.
   *
   * @override
   */
  run() {
    for (const node of this._source.nodes) {
      const described = this.#describe(node);
      if (described !== null && SourceFile.isFunction(node)) {
        this.#checkParams(node, described.owner, described.isConstructor);
      }
    }
  }
}


module.exports.ModuleStructureCheck = ModuleStructureCheck;
module.exports.EnumCheck = EnumCheck;
module.exports.ClassShapeCheck = ClassShapeCheck;
module.exports.ParameterDesignCheck = ParameterDesignCheck;
