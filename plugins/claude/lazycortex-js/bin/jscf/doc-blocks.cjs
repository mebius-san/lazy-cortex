const path = require("node:path");

const { BaseCheck } = require("./base-check.cjs");
const { ImportBlockReader } = require("./imports.cjs");
const { Messages } = require("./messages.cjs");
const { SourceFile } = require("./source.cjs");
const { SyntaxShapes } = require("./syntax-shapes.cjs");
const {
  DocHostKind,
  NodeType,
} = require("./types.cjs");

/**
 * @import { SourceComment } from "./source.cjs"
 * @import { AstNode, FunctionNode, NodeOf } from "./types.cjs"
 */


/**
 * One declaration a documentation block is written for, or the place a block glued to nothing takes.
 *
 * @typedef {object} DocHost
 * @property {DocHostKind} kind - Kind of the declaration.
 * @property {string} name - Name of the declaration, as findings show it.
 * @property {AstNode | null} node - Node that makes the declaration; `null` for a block glued to nothing.
 * @property {FunctionNode | null} func - Function the declaration defines; `null` when it defines none.
 * @property {AstNode | null} owner - Class a member belongs to; `null` for anything but a class member.
 * @property {boolean} isInner - Whether the declaration is a function defined inside another function.
 * @property {boolean} isTopLevel - Whether it stands at module level, or is a member of a class that does.
 */

/**
 * Type a tag states in its braces, with what the tag carries after it.
 *
 * @typedef {object} DocTagType
 * @property {string | null} type - Text between the braces; `null` when the tag opens with none or they never close.
 * @property {string} rest - Text that follows the closing brace on its line; the whole head for a tag with no type.
 * @property {number} consumed - Number of lines below the tag the type runs over.
 * @property {boolean} isUnclosed - Whether the braces open and never close.
 */


// ----------------------------------------------------------------------------------------
/**
 * One section of a documentation block: a named prose section or a tag with its continuation lines.
 */
class DocSection
{
  // Pattern of the braced type a tag opens with, capturing the type and the text after it.
  static BRACED_RE = /^\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}\s*(.*)$/;

  // Pattern of the name that follows the type of a tag, capturing the name and the text after it.
  static NAMED_RE = /^(\[[^\]]+\]|[\w$.]+)\s*(.*)$/;

  // Character a braced type opens with.
  static TYPE_OPEN = "{";

  /**
   * Name of the section: the title of a prose section, or the tag with its `@`.
   *
   * @type {string}
   */
  name;

  /**
   * Whether the section is a tag.
   *
   * @type {boolean}
   */
  isTag;

  /**
   * Index of the line the section opens on, among the lines of its block.
   *
   * @type {number}
   */
  index;

  /**
   * Text of the opening line after the tag; empty for a prose section.
   *
   * @type {string}
   */
  head;

  /**
   * Lines that follow the opening line and belong to the section.
   *
   * @type {string[]}
   */
  body = [];


  /**
   * Record the opening of a section.
   *
   * @param {string} name - Title of the prose section, or the tag with its `@`.
   * @param {number} index - Index of the opening line among the lines of the block.
   * @param {object} [options]
   * @param {boolean} [options.isTag] - Whether the section is a tag.
   * @param {string} [options.head] - Text of the opening line after the tag.
   */
  constructor(name, index, { isTag = false, head = "" } = {}) {
    // the body is filled as the lines below the opening are read
    this.name = name;
    this.isTag = isTag;
    this.index = index;
    this.head = head;
  }


  /**
   * Whether a line below the opening line carries text.
   *
   * @type {boolean}
   */
  get hasBody() {
    return this.body.some((line) => line.trim() !== "");
  }


  /**
   * Split the opening of a tag into its braced type and what follows it.
   *
   * @returns {DocTagType} The type, the text after it and the lines the type runs over.
   */
  splitType() {
    // guard: a tag that opens with no brace states no type
    if (!this.head.startsWith(DocSection.TYPE_OPEN)) {
      return { type: null, rest: this.head, consumed: 0, isUnclosed: false };
    }

    // a type wrapped over several lines closes its braces further down
    let text = this.head;
    for (let consumed = 0; consumed <= this.body.length; consumed += 1) {
      const braced = DocSection.BRACED_RE.exec(text);
      if (braced !== null) {
        return { type: braced[1], rest: braced[2], consumed, isUnclosed: false };
      }
      text = `${text} ${(this.body[consumed] ?? "").trim()}`;
    }
    return { type: null, rest: "", consumed: this.body.length, isUnclosed: true };
  }
}



// ----------------------------------------------------------------------------------------
/**
 * One parameter, as a signature declares it or as a `@param` tag documents it.
 */
class DocParam
{
  // Name the canon fixes for a destructured parameter.
  static OPTIONS_NAME = "options";

  // Character that separates the parts of a dotted tag name.
  static PATH_SEPARATOR = ".";

  // Character that sets off a default inside a bracketed tag name.
  static DEFAULT_SEPARATOR = "=";

  // Bracket an optional tag name opens with.
  static OPTIONAL_OPEN = "[";

  // Pattern of the brackets around an optional tag name.
  static BRACKETS_RE = /^\[|\]$/g;

  /**
   * Name of the parameter; a tag of one option carries the dotted path.
   *
   * @type {string}
   */
  name;

  /**
   * Whether the signature gives the parameter a default, or the tag writes its name in brackets.
   *
   * @type {boolean}
   */
  isOptional;

  /**
   * Names a destructured parameter binds, in order; `null` when the options are not judged one by one.
   *
   * @type {string[] | null}
   */
  keys;

  /**
   * Index of the tag among the lines of its block; `-1` for a parameter read from a signature.
   *
   * @type {number}
   */
  index;


  /**
   * Record one parameter.
   *
   * @param {string} name - Name of the parameter.
   * @param {object} [options]
   * @param {boolean} [options.isOptional] - Whether it has a default or a bracketed name.
   * @param {string[] | null} [options.keys] - Names a destructured parameter binds; `null` leaves them unjudged.
   * @param {number} [options.index] - Index of the tag among the lines of its block.
   */
  constructor(name, { isOptional = false, keys = null, index = -1 } = {}) {
    // a signature fills the keys, a tag fills the index
    this.name = name;
    this.isOptional = isOptional;
    this.keys = keys;
    this.index = index;
  }


  /**
   * Whether the name is a dotted path into another parameter.
   *
   * @type {boolean}
   */
  get isDotted() {
    return this.name.includes(DocParam.PATH_SEPARATOR);
  }


  /**
   * Name of the parameter a dotted path starts from; the name itself otherwise.
   *
   * @type {string}
   */
  get root() {
    return this.name.split(DocParam.PATH_SEPARATOR)[0];
  }


  /**
   * Read one parameter of a signature.
   *
   * @param {AstNode} param - Parameter node of a function.
   * @returns {DocParam | null} The parameter, a destructured one under the fixed name; `null` for a shape no tag
   *   names, such as an array pattern.
   */
  static fromSignature(param) {
    // a default and a rest marker wrap the binding
    const isOptional = param.type === NodeType.ASSIGNMENT_PATTERN;
    const inner = param.type === NodeType.ASSIGNMENT_PATTERN ? param.left : param;
    const rest = inner.type === NodeType.REST_ELEMENT ? inner.argument : null;
    const target = rest ?? inner;
    if (target.type === NodeType.IDENTIFIER) {
      return new DocParam(target.name, { isOptional });
    }

    // guard: only an object pattern has a documented form
    if (target.type !== NodeType.OBJECT_PATTERN) {
      return null;
    }

    // the options are judged one by one when each binds a plain name
    /** @type {string[]} */
    const keys = [];
    for (const prop of target.properties) {
      if (prop.type === NodeType.PROPERTY && !prop.computed && prop.key.type === NodeType.IDENTIFIER) {
        keys.push(prop.key.name);
      }
    }
    const isPlain = keys.length === target.properties.length;
    return new DocParam(DocParam.OPTIONS_NAME, { isOptional, keys: isPlain ? keys : null });
  }


  /**
   * Read the parameter a `@param` tag documents.
   *
   * @param {DocSection} tag - The tag.
   * @returns {DocParam | null} The parameter; `null` when the name of the tag cannot be read.
   */
  static fromTag(tag) {
    // guard: a tag whose type never closes, or that names nothing, cannot be compared
    const parts = tag.splitType();
    const named = DocSection.NAMED_RE.exec(parts.rest);
    if (parts.isUnclosed || named === null) {
      return null;
    }

    // brackets and a default are not part of the name
    const name = named[1].replace(DocParam.BRACKETS_RE, "").split(DocParam.DEFAULT_SEPARATOR)[0].trim();
    return new DocParam(name, { isOptional: named[1].startsWith(DocParam.OPTIONAL_OPEN), index: tag.index });
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Reader of the declarations of a file that documentation blocks are written for.
 */
class DocHostReader
{
  // Pattern of a block that is a bare type annotation.
  static ANNOTATION_RE = /^\*\s*@type\s*\{[^\n]*\}\s*$/;

  // Pattern of a block that defines a type.
  static DEFINITION_RE = /^\s*\*?\s*@(?:typedef|callback)\b/m;

  // Pattern of a block that lists type-only imports.
  static IMPORT_RE = /^\s*\*?\s*@import\b/m;

  /**
   * Kinds of a method definition, each with the kind of declaration it documents.
   *
   * @type {ReadonlyMap<string, DocHostKind>}
   */
  static METHOD_KINDS = new Map([
    [ "constructor", DocHostKind.CONSTRUCTOR ],
    [ "get", DocHostKind.GETTER ],
    [ "set", DocHostKind.SETTER ],
    [ "method", DocHostKind.METHOD ],
  ]);

  // Name shown for a member whose key is computed.
  static COMPUTED_NAME = "[computed]";

  // Name shown for a declaration that binds a pattern instead of one name.
  static PATTERN_NAME = "[destructured]";

  // Name shown for the module block.
  static MODULE_NAME = "module";

  // Object whose method freezes an enum.
  static FREEZE_OWNER = "Object";

  // Method that freezes an enum.
  static FREEZE_METHOD = "freeze";

  // Pattern of an enum name: PascalCase, which a constant written in capitals is not.
  static ENUM_NAME_RE = /^[A-Z][A-Za-z0-9]*[a-z][A-Za-z0-9]*$/;

  // Pattern of the suppression that may stand directly above a declaration, under its block.
  static SUPPRESSION_RE = /^\s*eslint-disable-next-line\b/;

  // Pattern of the expected type error that may stand directly above a declaration, under its suppression.
  static EXPECTED_ERROR_RE = /^\s*@ts-expect-error\b/;

  // Pattern of the waiver that may stand under a block, above the suppression when there is one.
  static WAIVER_RE = /^\s*waiver:/;

  /**
   * Node types that export the declaration they carry.
   *
   * @type {ReadonlySet<string>}
   */
  static EXPORT_TYPES = new Set([ NodeType.EXPORT_NAMED, NodeType.EXPORT_DEFAULT ]);


  /**
   * Tell whether a statement stands at module level, an `export` in front of it included.
   *
   * @param {SourceFile} source - File the node belongs to.
   * @param {AstNode} node - Statement to test.
   * @returns {boolean} `true` for a statement of the file itself.
   */
  static isModuleLevel(source, node) {
    const parent = source.parentOf(node);
    const holder = parent !== null && DocHostReader.EXPORT_TYPES.has(parent.type) ? source.parentOf(parent) : parent;
    return holder !== null && holder.type === NodeType.PROGRAM;
  }


  /**
   * Find the literal of an enum a declaration freezes.
   *
   * @param {NodeOf<"VariableDeclaration">} node - Variable declaration.
   * @returns {NodeOf<"ObjectExpression"> | null} The object literal of a PascalCase name bound to
   *   `Object.freeze({ … })`; `null` for any other declaration.
   */
  static enumLiteral(node) {
    // guard: an enum is one PascalCase name
    const declarator = node.declarations[0];
    const init = declarator.init;
    const isNamed = declarator.id.type === NodeType.IDENTIFIER
      && DocHostReader.ENUM_NAME_RE.test(declarator.id.name);
    if (!isNamed || init?.type !== NodeType.CALL_EXPRESSION) {
      return null;
    }

    // the name is bound to a frozen object literal
    const callee = init.callee;
    const isFreeze = callee.type === NodeType.MEMBER_EXPRESSION && callee.object.type === NodeType.IDENTIFIER
      && callee.object.name === DocHostReader.FREEZE_OWNER && callee.property.type === NodeType.IDENTIFIER
      && callee.property.name === DocHostReader.FREEZE_METHOD;
    return isFreeze && init.arguments[0]?.type === NodeType.OBJECT_EXPRESSION ? init.arguments[0] : null;
  }


  /**
   * Describe the declaration a variable statement makes.
   *
   * @param {SourceFile} source - File the node belongs to.
   * @param {NodeOf<"VariableDeclaration">} node - Variable declaration.
   * @param {DocHost} base - Facts every declaration of the node shares.
   * @returns {DocHost | null} A function, an enum or a module-level constant; `null` for a local, a loop binding
   *   and an import.
   */
  static #describeBinding(source, node, base) {
    // a function bound to a name is a function wherever it stands
    const declarator = node.declarations[0];
    const name = declarator.id.type === NodeType.IDENTIFIER ? declarator.id.name : DocHostReader.PATTERN_NAME;
    if (declarator.init !== null && declarator.init !== undefined && SourceFile.isFunction(declarator.init)) {
      const isInner = source.functionAround(node) !== null;
      return { ...base, kind: DocHostKind.FUNCTION, name, func: declarator.init, isInner };
    }

    // guard: a local, a loop binding and an import are not declarations a block documents
    if (!base.isTopLevel || ImportBlockReader.requiredSpecifier(declarator.init) !== null) {
      return null;
    }
    const kind = DocHostReader.enumLiteral(node) === null ? DocHostKind.CONSTANT : DocHostKind.ENUM;
    return { ...base, kind, name };
  }


  /**
   * Describe the declaration a node makes, when it is one a block documents.
   *
   * @param {SourceFile} source - File the node belongs to.
   * @param {AstNode} node - Any node of the tree.
   * @returns {DocHost | null} The declaration, or `null` for a node no block documents.
   */
  static describe(source, node) {
    /** @type {DocHost} */
    const base = {
      kind: DocHostKind.CONSTANT,
      name: "",
      node,
      func: null,
      owner: null,
      isInner: false,
      isTopLevel: DocHostReader.isModuleLevel(source, node),
    };
    switch (node.type) {
      // a class and a function are named by their identifier
      case NodeType.CLASS_DECLARATION:
        return { ...base, kind: DocHostKind.CLASS, name: node.id?.name ?? "" };

      case NodeType.FUNCTION_DECLARATION: {
        const isInner = source.functionAround(node) !== null;
        return { ...base, kind: DocHostKind.FUNCTION, name: node.id?.name ?? "", func: node, isInner };
      }

      // a member is named by its key and stands as high as its class does
      case NodeType.METHOD_DEFINITION:
      case NodeType.PROPERTY_DEFINITION: {
        const holder = source.parentOf(node);
        const owner = holder === null ? null : source.parentOf(holder);
        const kind = node.type === NodeType.METHOD_DEFINITION
          ? DocHostReader.METHOD_KINDS.get(node.kind) ?? DocHostKind.METHOD
          : DocHostKind.FIELD;
        return {
          ...base,
          kind,
          name: SourceFile.memberName(node) ?? DocHostReader.COMPUTED_NAME,
          func: node.type === NodeType.METHOD_DEFINITION ? node.value : null,
          owner,
          isTopLevel: owner !== null && owner.type === NodeType.CLASS_DECLARATION
            && DocHostReader.isModuleLevel(source, owner),
        };
      }

      // a variable statement is named by its first binding
      case NodeType.VARIABLE_DECLARATION:
        return DocHostReader.#describeBinding(source, node, base);

      // nothing else carries a documentation block
      default:
        return null;
    }
  }


  /**
   * Find the line the statement of a declaration opens on, an `export` in front of it included.
   *
   * @param {SourceFile} source - File the node belongs to.
   * @param {AstNode} node - Node that makes the declaration.
   * @returns {number} Line number, counted from one.
   */
  static startLine(source, node) {
    const line = node.loc.start.line;
    return source.statementStartOf(line) ?? line;
  }


  /**
   * Tell whether a comment is a block written for a declaration.
   *
   * @param {SourceComment} comment - A documentation comment.
   * @returns {boolean} `false` for a bare type annotation, a type definition and a type-only import block.
   */
  static isHostBlock(comment) {
    return !DocHostReader.ANNOTATION_RE.test(comment.text) && !DocHostReader.DEFINITION_RE.test(comment.text)
      && !DocHostReader.IMPORT_RE.test(comment.text);
  }


  /**
   * Find the documentation block glued above a declaration.
   *
   * @param {SourceFile} source - File the node belongs to.
   * @param {AstNode} node - Node that makes the declaration.
   * @returns {SourceComment | null} The block, or `null` when none is glued above or the comment there is an
   *   annotation, a type definition or an import block; a waiver line, a suppression of the next line and an
   *   expected type error may stand in between, in that order.
   */
  static blockAbove(source, node) {
    // each of these lines binds to the line below it, so it stands under the block; read from the bottom up
    /** @type {(above: number, pattern: RegExp) => boolean} */
    const isComment = (above, pattern) => source.isCommentOnly(above)
      && pattern.test(source.lineCommentAt(above)?.text ?? "");
    let line = DocHostReader.startLine(source, node);
    const patterns = [ DocHostReader.EXPECTED_ERROR_RE, DocHostReader.SUPPRESSION_RE, DocHostReader.WAIVER_RE ];
    for (const pattern of patterns) {
      if (isComment(line - 1, pattern)) {
        line -= 1;
      }
    }
    const comment = source.docBlockAbove(line);
    return comment !== null && DocHostReader.isHostBlock(comment) ? comment : null;
  }


  /**
   * Tell whether a statement is a directive such as "use strict".
   *
   * @param {AstNode} statement - Statement of the file.
   * @returns {boolean} `true` for an expression statement the parser marked as a directive.
   */
  static #isDirective(statement) {
    return statement.type === NodeType.EXPRESSION_STATEMENT && typeof statement.directive === "string";
  }


  /**
   * Find the module block of a file.
   *
   * @param {SourceFile} source - File to read.
   * @returns {SourceComment | null} The first documentation block above the first statement, directives left
   *   out, that documents no declaration; `null` when the file has none.
   */
  static findModuleBlock(source) {
    // guard: no block stands above the first statement; a directive such as "use strict" is not one
    const first = source.ast.body.find((statement) => !DocHostReader.#isDirective(statement)) ?? null;
    const limit = first === null ? Number.POSITIVE_INFINITY : first.loc.start.line;
    /** @type {(comment: SourceComment) => boolean} */
    const isCandidate = (comment) => comment.isDoc && comment.isStandalone && DocHostReader.isHostBlock(comment);
    const block = source.comments.find(isCandidate);
    if (block === undefined || block.endLine >= limit) {
      return null;
    }

    // a block glued to the first statement documents that statement when it is a declaration
    const target = first === null ? null : SyntaxShapes.declarationOf(first);
    const isTaken = target !== null && DocHostReader.describe(source, target) !== null
      && DocHostReader.blockAbove(source, target) === block;
    return isTaken ? null : block;
  }
}



// ----------------------------------------------------------------------------------------
/**
 * One documentation block together with the declaration it documents.
 */
class DocBlock
{
  // Pattern of the leader a line of a block opens with.
  static LEADER_RE = /^\s*\*? ?/;

  // Pattern of the star that follows the opening delimiter.
  static OPENING_STAR_RE = /^\*/;

  // Pattern of a line that opens a tag, capturing the tag and the text after it.
  static TAG_RE = /^\s*(@[A-Za-z]+)\b\s*(.*)$/;

  // Pattern of a line that is the title of a prose section.
  static TITLE_RE = /^\s*([A-Z][A-Za-z ]*):\s*$/;

  // Pattern of the visibility prefix of a private or protected name.
  static HIDDEN_NAME_RE = /^[#_]/;

  // Tag that defines a type by its shape.
  static TAG_TYPEDEF = "@typedef";

  // Tag that defines the type of a function.
  static TAG_CALLBACK = "@callback";

  /**
   * The comment that holds the block.
   *
   * @type {SourceComment}
   */
  comment;

  /**
   * Kind of the declaration the block documents.
   *
   * @type {DocHostKind}
   */
  kind;

  /**
   * Name of the declaration, as findings show it.
   *
   * @type {string}
   */
  name;

  /**
   * Node that makes the declaration, or `null` for a block glued to nothing.
   *
   * @type {AstNode | null}
   */
  node;

  /**
   * Function the declaration defines, or `null` when it defines none.
   *
   * @type {FunctionNode | null}
   */
  func;

  /**
   * Class the documented member belongs to, or `null` for anything but a class member.
   *
   * @type {AstNode | null}
   */
  owner;

  /**
   * Lines of the block as written, the comment delimiters left out.
   *
   * @type {string[]}
   */
  rawLines;

  /**
   * Lines of the block without their leaders; the first holds what follows the opening delimiter.
   *
   * @type {string[]}
   */
  lines;

  /**
   * Sections of the block, in source order.
   *
   * @type {DocSection[]}
   */
  sections = [];


  /**
   * Read a documentation block.
   *
   * @param {SourceComment} comment - The comment that holds the block.
   * @param {DocHost} host - The declaration it documents.
   * @param {ReadonlySet<string>} titles - Titles of the prose sections a block may carry.
   */
  constructor(comment, host, titles) {
    // what the block documents
    this.comment = comment;
    this.kind = host.kind;
    this.name = host.name;
    this.node = host.node;
    this.func = host.func;
    this.owner = host.owner;

    // the text of each line without the comment syntax around it
    this.rawLines = comment.text.split(SourceFile.LINE_BREAK_RE);
    /** @type {(idx: number) => RegExp} */
    const leaderOf = (idx) => (idx === 0 ? DocBlock.OPENING_STAR_RE : DocBlock.LEADER_RE);
    this.lines = this.rawLines.map((raw, idx) => raw.replace(leaderOf(idx), ""));
    this.#readSections(titles);

    // a type definition is named by the tag that defines it
    if (this.kind === DocHostKind.TYPE_DEFINITION) {
      this.name = this.definedName ?? this.definitions[0]?.name ?? host.name;
    }
  }


  /**
   * Split the lines of the block into its sections.
   *
   * @param {ReadonlySet<string>} titles - Titles of the prose sections a block may carry.
   */
  #readSections(titles) {
    for (const [ idx, line ] of this.lines.entries()) {
      // a tag or a known title opens a section; any other line continues the one above it
      const tag = DocBlock.TAG_RE.exec(line);
      const title = DocBlock.TITLE_RE.exec(line);
      if (tag !== null) {
        this.sections.push(new DocSection(tag[1], idx, { isTag: true, head: tag[2] }));
      }
      else if (title !== null && titles.has(title[1])) {
        this.sections.push(new DocSection(title[1], idx));
      }
      else if (this.sections.length > 0) {
        this.sections[this.sections.length - 1].body.push(line);
      }
    }
  }


  /**
   * Whether the documented declaration is visible to callers.
   *
   * @type {boolean}
   */
  get isPublic() {
    return !DocBlock.HIDDEN_NAME_RE.test(this.name);
  }


  /**
   * Index of the line the first section opens on, or the number of lines when the block has no section.
   *
   * @type {number}
   */
  get introEnd() {
    return this.sections.length > 0 ? this.sections[0].index : this.lines.length;
  }


  /**
   * Index of the first line that carries text, or `-1` for a block with none.
   *
   * @type {number}
   */
  get summaryIndex() {
    return this.lines.findIndex((line) => line.trim() !== "");
  }


  /**
   * Whether the block opens with a Summary rather than with a section or a tag.
   *
   * @type {boolean}
   */
  get hasSummary() {
    const index = this.summaryIndex;
    return index >= 0 && !this.sections.some((section) => section.index === index);
  }


  /**
   * Tags of the block that define a type, in source order.
   *
   * @type {DocSection[]}
   */
  get definitions() {
    const tags = new Set([ DocBlock.TAG_TYPEDEF, DocBlock.TAG_CALLBACK ]);
    return this.sections.filter((section) => section.isTag && tags.has(section.name));
  }


  /**
   * Name of the type the first definition tag of the block defines, or `null` when it names none.
   *
   * @type {string | null}
   */
  get definedName() {
    // guard: the block defines no type
    const definition = this.definitions[0];
    if (definition === undefined) {
      return null;
    }

    // the name follows the braced type of a `@typedef` and the tag itself of a `@callback`
    const named = DocSection.NAMED_RE.exec(definition.splitType().rest);
    return named === null ? null : named[1];
  }


  /**
   * Find the line of the file a line of the block stands on.
   *
   * @param {number} index - Index among the lines of the block.
   * @returns {number} Line number in the file, counted from one.
   */
  lineOf(index) {
    return this.comment.startLine + index;
  }


  /**
   * Collect the sections that are one tag.
   *
   * @param {string} tag - Tag with its `@`.
   * @returns {DocSection[]} Every occurrence of the tag, in source order.
   */
  tagsNamed(tag) {
    return this.sections.filter((section) => section.isTag && section.name === tag);
  }


  /**
   * Tell whether the block carries a tag.
   *
   * @param {string} tag - Tag with its `@`.
   * @returns {boolean} `true` when the tag occurs at least once.
   */
  hasTag(tag) {
    return this.tagsNamed(tag).length > 0;
  }


  /**
   * Find the section a line of the block belongs to.
   *
   * @param {number} index - Index among the lines of the block.
   * @returns {DocSection | null} The section, or `null` for a line of the Summary or the Scope.
   */
  sectionAt(index) {
    return this.sections.findLast((section) => section.index <= index) ?? null;
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rules about the documentation blocks of a file, glued above a declaration or standing alone.
 *
 * The rules prove the shape of a block: its delimiters, its Summary, its sections and tags, their order and
 * form, what the signature and the kind of declaration ask of it, and the words a block must not carry. Whether
 * its sentences say anything true is left to review.
 */
class DocBlockCheck extends BaseCheck
{
  // Prose sections of a block, in their fixed order.
  static PROSE_ORDER = Object.freeze([ "Responsibilities", "Guarantees", "Subclassing", "Overriding", "Notes" ]);

  // Tags of a block, in their fixed order; `@callback` shares the place of `@typedef`.
  static TAG_ORDER = Object.freeze([
    "@abstract",
    "@protected",
    "@override",
    "@deprecated",
    "@template",
    "@extends",
    "@implements",
    "@typedef",
    "@type",
    "@property",
    "@param",
    "@returns",
    "@yields",
    "@throws",
  ]);

  // Tags that take the place of another tag in the fixed order.
  static TAG_ALIASES = new Map([ [ "@callback", "@typedef" ] ]);

  // Tags that state a type in braces.
  static TYPED_TAGS = new Set([
    "@extends",
    "@implements",
    "@typedef",
    "@type",
    "@property",
    "@param",
    "@returns",
    "@yields",
    "@throws",
  ]);

  // Tags whose name is followed by a hyphen and a description.
  static HYPHEN_TAGS = new Set([ "@param", "@property", "@template" ]);

  // Tags whose description follows the type directly.
  static PLAIN_TAGS = new Set([ "@returns", "@yields", "@throws" ]);

  // Tags that are written bare, with nothing after them.
  static BARE_TAGS = new Set([ "@abstract", "@protected", "@override" ]);

  // Tags that state a type and take no description.
  static UNDESCRIBED_TAGS = new Set([ "@extends", "@implements", "@type" ]);

  // Tags that carry a description, which ends with a period and wraps with a fixed indent.
  static DESCRIBED_TAGS = new Set([
    "@deprecated",
    "@template",
    "@property",
    "@param",
    "@returns",
    "@yields",
    "@throws",
  ]);

  // Tags whose description says what a typed value means.
  static VALUE_TAGS = new Set([ "@property", "@param", "@returns", "@yields" ]);

  // Tag of an abstract class or method.
  static TAG_ABSTRACT = "@abstract";

  // Tag of a protected member.
  static TAG_PROTECTED = "@protected";

  // Tag of a member that overrides one of its base class.
  static TAG_OVERRIDE = "@override";

  // Tag that names what replaces a deprecated declaration.
  static TAG_DEPRECATED = "@deprecated";

  // Tag that states the type of a property or a field.
  static TAG_TYPE = "@type";

  // Tag of one property of an object type definition.
  static TAG_PROPERTY = "@property";

  // Tag of one parameter.
  static TAG_PARAM = "@param";

  // Tag of the returned value.
  static TAG_RETURNS = "@returns";

  // Tag of the yielded values.
  static TAG_YIELDS = "@yields";

  // Tag of one error a call can throw.
  static TAG_THROWS = "@throws";

  // Tags that list the fields of a class.
  static FIELD_LIST_TAGS = new Set([ "@property", "@member", "@field", "@var" ]);

  // Prose title that lists the fields of a class.
  static FIELD_LIST_TITLE = "Attributes";

  // Prose titles that stand where a tag belongs.
  static TAG_TITLES = new Map([
    [ "Args", "@param" ],
    [ "Returns", "@returns" ],
    [ "Yields", "@yields" ],
    [ "Raises", "@throws" ],
    [ "Type Parameters", "@template" ],
  ]);

  // Tags a field block may carry.
  static FIELD_TAGS = new Set([ "@protected", "@override", "@deprecated", "@type" ]);

  /**
   * Tags an accessor and a constructor must not carry, by the kind of the declaration.
   *
   * @type {ReadonlyMap<DocHostKind, string[]>}
   */
  static BANNED_TAGS = new Map([
    [ DocHostKind.GETTER, [ "@param", "@returns", "@yields" ] ],
    [ DocHostKind.SETTER, [ "@returns", "@yields", "@type" ] ],
    [ DocHostKind.CONSTRUCTOR, [ "@returns", "@yields" ] ],
  ]);

  /**
   * Finding that reports such a tag, by the kind of the declaration.
   *
   * @type {ReadonlyMap<DocHostKind, string>}
   */
  static BANNED_TAG_IDS = new Map([
    [ DocHostKind.GETTER, Messages.IDS.GETTER_BANNED_TAG ],
    [ DocHostKind.SETTER, Messages.IDS.SETTER_BANNED_TAG ],
    [ DocHostKind.CONSTRUCTOR, Messages.IDS.CONSTRUCTOR_BANNED_TAG ],
  ]);

  /**
   * Built-in prose sections the block of each kind of declaration may carry.
   *
   * @type {ReadonlyMap<DocHostKind, Set<string>>}
   */
  static KIND_SECTIONS = new Map([
    [ DocHostKind.CLASS, new Set([ "Responsibilities", "Guarantees", "Subclassing", "Notes" ]) ],
    [ DocHostKind.FUNCTION, new Set([ "Guarantees", "Notes" ]) ],
    [ DocHostKind.METHOD, new Set([ "Guarantees", "Overriding", "Notes" ]) ],
    [ DocHostKind.CONSTRUCTOR, new Set([ "Guarantees", "Overriding", "Notes" ]) ],
    [ DocHostKind.GETTER, new Set([ "Guarantees", "Overriding", "Notes" ]) ],
    [ DocHostKind.SETTER, new Set([ "Guarantees", "Overriding", "Notes" ]) ],
    [ DocHostKind.CONSTANT, new Set() ],
    [ DocHostKind.ENUM, new Set([ "Notes" ]) ],
    [ DocHostKind.MODULE, new Set() ],
    [ DocHostKind.TYPE_DEFINITION, new Set([ "Notes" ]) ],
  ]);

  /**
   * Tags the block of each kind of declaration may carry; a field block has its own finding.
   *
   * @type {ReadonlyMap<DocHostKind, Set<string>>}
   */
  static KIND_TAGS = new Map([
    [ DocHostKind.CLASS, new Set([ "@abstract", "@deprecated", "@template", "@extends", "@implements" ]) ],
    [ DocHostKind.FUNCTION, new Set([ "@deprecated", "@template", "@param", "@returns", "@yields", "@throws" ]) ],
    [
      DocHostKind.METHOD,
      new Set([
        "@abstract",
        "@protected",
        "@override",
        "@deprecated",
        "@template",
        "@param",
        "@returns",
        "@yields",
        "@throws",
      ]),
    ],
    [ DocHostKind.CONSTRUCTOR, new Set([ "@deprecated", "@param", "@throws" ]) ],
    [ DocHostKind.GETTER, new Set([ "@abstract", "@protected", "@override", "@deprecated", "@type", "@throws" ]) ],
    [ DocHostKind.SETTER, new Set([ "@abstract", "@protected", "@override", "@deprecated", "@param", "@throws" ]) ],
    [ DocHostKind.CONSTANT, new Set([ "@deprecated", "@type" ]) ],
    [ DocHostKind.ENUM, new Set() ],
    [ DocHostKind.MODULE, new Set() ],
    [
      DocHostKind.TYPE_DEFINITION,
      new Set([ "@template", "@typedef", "@callback", "@property", "@param", "@returns" ]),
    ],
  ]);

  /**
   * Kinds of declaration whose block may carry the sections a project registers.
   *
   * @type {ReadonlySet<DocHostKind>}
   */
  static REGISTERED_SECTION_KINDS = new Set([
    DocHostKind.CLASS,
    DocHostKind.FUNCTION,
    DocHostKind.METHOD,
    DocHostKind.CONSTRUCTOR,
    DocHostKind.GETTER,
    DocHostKind.SETTER,
  ]);

  /**
   * Kinds of declaration whose tags are compared with a signature.
   *
   * @type {ReadonlySet<DocHostKind>}
   */
  static SIGNATURE_KINDS = new Set([
    DocHostKind.FUNCTION,
    DocHostKind.METHOD,
    DocHostKind.CONSTRUCTOR,
    DocHostKind.SETTER,
  ]);

  /**
   * Kinds of class member that can be abstract.
   *
   * @type {ReadonlySet<DocHostKind>}
   */
  static ABSTRACT_KINDS = new Set([ DocHostKind.METHOD, DocHostKind.GETTER, DocHostKind.SETTER ]);

  // Sections whose prose may name what a subclass or an advanced caller reaches into.
  static HIDDEN_NAME_SECTIONS = new Set([ "Subclassing", "Overriding", "Notes" ]);

  // List style of a section whose body is bullet items.
  static STYLE_BULLETED = "bulleted";

  // List style of a section whose body is labels with their definitions.
  static STYLE_DEFINITION = "definition";

  // List style of a section whose body is free prose.
  static STYLE_PLAIN = "plain";

  // Pattern of a bullet item.
  static BULLET_RE = /^\s*- /;

  // Pattern of a bullet in front of a definition label.
  static LABEL_BULLET_RE = /^\s*[-*] /;

  // Pattern that captures the leading spaces of a line.
  static INDENT_RE = /^ */;

  // Number of spaces section text and a tag continuation are indented by.
  static TEXT_INDENT = 2;

  // Pattern of a description introduced by a hyphen.
  static HYPHEN_RE = /^- \S/;

  // Pattern of a hyphen where none belongs.
  static STRAY_HYPHEN_RE = /^-(?:\s|$)/;

  // Pattern of the hyphen that introduces a description.
  static HYPHEN_LEAD_RE = /^-\s*/;

  // Type of the head line of an options parameter, which takes no description.
  static HEAD_TYPE = "object";

  // Pattern of the name of the options parameter in its head line.
  static OPTIONS_NAME_RE = /^\[?options\]?$/;

  // Pattern of a tag with a bullet or a dash in front of it, capturing the tag.
  static PREFIXED_TAG_RE = /^\s*[-*•]\s+(@[A-Za-z]+)\b/;

  // Source of the pattern of an opener that narrates how the code works instead of what it gives.
  static NARRATION_SOURCE = (
    "(?:^\\s*|\\.\\s+)(It validates|It sets up|It assigns|It creates|It checks|It iterates|It loops|It calls"
    + "|It initializes|It processes|It parses|It computes|It builds|It constructs|It fetches|It reads|It writes"
    + "|It updates|It modifies|It deletes|It removes|It stores|It caches|It converts|Internally,|Under the hood"
    + "|This method internally|The implementation|This class internally)(?!\\w)"
  );

  // Pattern of an opener that narrates how the code works instead of what it gives, capturing the opener.
  static NARRATION_RE = new RegExp(DocBlockCheck.NARRATION_SOURCE);

  // Pattern of a marker inside prose.
  static MARKER_RE = /\b(TODO|TMP|DBG|ref|opt|guard|limit|waiver|Domain\s*\([^)]*\)):/;

  // Pattern of the two markers recognised only at the start of a line.
  static LEADING_MARKER_RE = /^\s*(Decision|Contract):/;

  // Pattern of a private or protected name in prose.
  static HIDDEN_TOKEN_RE = /(?<![\w$.])(#[A-Za-z_$][\w$]*|_[a-z][\w$]*)\b/g;

  // Characters in front of a name that mark it as a quoted value or a template placeholder.
  static VALUE_LEADS = new Set([ "'", "\"", "{" ]);

  // Mark that wraps inline code.
  static BACKTICK = "`";

  // Pattern of a line between the delimiters that opens with the star leader.
  static LINE_LEADER_RE = /^\s*\*(?: |$)/;

  // Pattern of a Summary that starts with a lowercase letter.
  static LOWER_START_RE = /^\p{Ll}/u;

  // Pattern of a Summary that opens by naming its own kind, capturing the opener.
  static SELF_REFERENCE_RE = /^(This (?:class|method|function))\b/;

  // Mark a sentence ends with.
  static PERIOD = ".";

  // Pattern of the end of a paragraph or list item: a period, or a colon that introduces a list.
  static SENTENCE_END_RE = /[.:]$/;

  // Pattern of a text that ends with a placeholder of a scaffold template, which is filled in later.
  static PLACEHOLDER_END_RE = /<[^<>]+>$/;

  // Pattern of a short title line that names no known section, capturing the title.
  static CUSTOM_TITLE_RE = /^([A-Z][A-Za-z]*(?: [A-Za-z]+){0,2}):\s*$/;

  // Pattern of the condition a thrown error is documented with.
  static CONDITION_RE = /^If\b/;

  // Source of the pattern of a description that opens by naming a type.
  static RESTATED_SOURCE = (
    "^(?<opener>(?:An?|The) (?<named>string|number(?! of\\b)|boolean|array|list|object|function|map|set|promise)"
    + "|(?<counted>Array|List|Map|Set|Promise) of)\\b"
  );

  // Pattern of a description that opens by naming a type, capturing the opener and the type word in it.
  static RESTATED_RE = new RegExp(DocBlockCheck.RESTATED_SOURCE, "i");

  // Pattern a braced type matches when it is the type a word of a description names.
  static RESTATED_TYPES = new Map([
    [ "string", /\bstring\b/ ],
    [ "number", /\b(?:number|bigint)\b/ ],
    [ "boolean", /\bboolean\b/ ],
    [ "array", /\[\]|\bArray\b|^\s*\[/ ],
    [ "list", /\[\]|\bArray\b|^\s*\[/ ],
    [ "object", /\bobject\b|^\s*\{/ ],
    [ "function", /=>|\bFunction\b/ ],
    [ "map", /\bMap\b/ ],
    [ "set", /\bSet\b/ ],
    [ "promise", /\bPromise\b/ ],
  ]);

  // Pattern of the name of a type definition.
  static TYPE_NAME_RE = /^[A-Z][A-Za-z0-9]*$/;

  // Pattern of the name of an index file.
  static INDEX_FILE_RE = /^index\.(?:js|mjs|cjs)$/;

  // Name shown for a documentation comment that documents nothing the rules know.
  static UNOWNED_NAME = "[unattached]";

  // Name shown for the type-only import block.
  static IMPORT_NAME = "@import";

  // Prefix of a private name.
  static PRIVATE_PREFIX = "#";

  // Prefix of a protected name.
  static PROTECTED_PREFIX = "_";

  /**
   * Titles of the prose sections, in order, the built-in ones joined by the project's.
   *
   * @type {string[]}
   */
  #proseOrder = [ ...DocBlockCheck.PROSE_ORDER ];

  /**
   * Titles of the sections whose body is a bulleted list.
   *
   * @type {Set<string>}
   */
  #bulleted = new Set(DocBlockCheck.PROSE_ORDER);

  /**
   * Titles of the project sections whose body is a list of labels.
   *
   * @type {Set<string>}
   */
  #definitions = new Set();

  /**
   * Titles of the project sections whose body belongs to project tooling.
   *
   * @type {Set<string>}
   */
  #refExempt = new Set();

  /**
   * Functions that return a value from their own body.
   *
   * @type {Set<AstNode>}
   */
  #returning = new Set();

  /**
   * Functions that yield from their own body.
   *
   * @type {Set<AstNode>}
   */
  #yielding = new Set();

  /**
   * Names of the enums the file declares.
   *
   * @type {Set<string>}
   */
  #enumNames = new Set();

  /**
   * Block of every documented class, by the node of the class.
   *
   * @type {Map<AstNode, DocBlock>}
   */
  #classBlocks = new Map();

  /**
   * Name findings show for every documentation comment a block was read from.
   *
   * @type {Map<SourceComment, string>}
   */
  #blockNames = new Map();


  /**
   * Bind the rules to a file and merge the project's sections.
   *
   * @param {ConstructorParameters<typeof BaseCheck>} args - File, settings and waivers, as the base class takes
   *   them.
   */
  constructor(...args) {
    // call parent with the file, the settings and the waivers
    super(...args);

    // the project's sections join the built-in ones
    const extra = this._config.extra_docstring_sections;
    for (const entry of Array.isArray(extra) ? extra : []) {
      this.#registerSection(entry);
    }
  }


  /**
   * Tell whether a value read from the settings is an object with named fields.
   *
   * @param {unknown} value - Value to test.
   * @returns {value is Record<string, unknown>} `true` for an object that is not `null`.
   */
  static #isRecord(value) {
    return typeof value === "object" && value !== null;
  }


  /**
   * Count the spaces a line opens with.
   *
   * @param {string} line - Line of a block, without its leader.
   * @returns {number} Number of leading spaces.
   */
  static #indentOf(line) {
    const lead = DocBlockCheck.INDENT_RE.exec(line);
    return lead === null ? 0 : lead[0].length;
  }


  /**
   * Register one project section.
   *
   * @param {unknown} entry - Entry of the `extra_docstring_sections` setting.
   */
  #registerSection(entry) {
    // guard: a malformed entry is skipped, a typo in the settings must not stop the check
    /** @type {Map<string, Set<string>>} */
    const styles = new Map([
      [ DocBlockCheck.STYLE_BULLETED, this.#bulleted ],
      [ DocBlockCheck.STYLE_DEFINITION, this.#definitions ],
      [ DocBlockCheck.STYLE_PLAIN, new Set() ],
    ]);
    if (!DocBlockCheck.#isRecord(entry)) {
      return;
    }
    const name = typeof entry.name === "string" ? entry.name : "";
    const titles = styles.get(typeof entry.style === "string" ? entry.style : "");
    if (name === "" || this.#proseOrder.includes(name) || titles === undefined) {
      return;
    }

    // the section stands after or before its anchor, or last when the anchor names no known section
    const afterAt = typeof entry.after === "string" ? this.#proseOrder.indexOf(entry.after) : -1;
    const beforeAt = typeof entry.before === "string" ? this.#proseOrder.indexOf(entry.before) : -1;
    const position = afterAt >= 0 ? afterAt + 1 : beforeAt;
    this.#proseOrder.splice(position >= 0 ? position : this.#proseOrder.length, 0, name);
    titles.add(name);
    if (entry.ref_exempt === true) {
      this.#refExempt.add(name);
    }
  }


  /**
   * Tell whether a text ends as a sentence does.
   *
   * @param {string} text - Text of a line, trimmed at its end.
   * @param {object} [options]
   * @param {boolean} [options.isListLead] - Whether a colon that introduces a list ends the text as well.
   * @returns {boolean} `true` for a final period, an accepted colon, and a template placeholder still to fill.
   */
  static #isEnded(text, { isListLead = false } = {}) {
    const isSentence = isListLead ? DocBlockCheck.SENTENCE_END_RE.test(text) : text.endsWith(DocBlockCheck.PERIOD);
    return isSentence || DocBlockCheck.PLACEHOLDER_END_RE.test(text);
  }


  /**
   * Whether the settings switch the content rules on.
   *
   * @type {boolean}
   */
  get #isContentChecked() {
    return this._config.check_docstring_content !== false;
  }


  /**
   * Describe the place a block glued to nothing takes.
   *
   * @param {DocHostKind} kind - Kind of the block: the module block or a type definition.
   * @returns {DocHost} A host with no declaration behind it.
   */
  static #standaloneHost(kind) {
    return {
      kind,
      name: DocHostReader.MODULE_NAME,
      node: null,
      func: null,
      owner: null,
      isInner: false,
      isTopLevel: true,
    };
  }


  /**
   * Read the documentation blocks of the file.
   *
   * @returns {DocBlock[]} Each block glued above a class, a function, a class member or a module-level
   *   declaration, then the type definition blocks and the module block; bare type annotations, type-only import
   *   blocks and a block above a function defined inside another function are left out.
   */
  #readBlocks() {
    const titles = new Set([
      ...this.#proseOrder,
      DocBlockCheck.FIELD_LIST_TITLE,
      ...DocBlockCheck.TAG_TITLES.keys(),
    ]);
    const blocks = [];
    const owned = new Set();
    for (const node of this._source.nodes) {
      // guard: only a declaration carries a block
      const host = DocHostReader.describe(this._source, node);
      if (host === null) {
        continue;
      }
      if (host.kind === DocHostKind.ENUM) {
        this.#enumNames.add(host.name);
      }

      // the block is glued above the statement the declaration opens; one block documents one declaration
      const comment = DocHostReader.blockAbove(this._source, node);
      if (comment !== null && !owned.has(comment) && !host.isInner) {
        owned.add(comment);
        blocks.push(new DocBlock(comment, host, titles));
      }
    }

    // the blocks glued to nothing: every type definition, and the one module block
    const moduleBlock = DocHostReader.findModuleBlock(this._source);
    for (const comment of this._source.comments) {
      const isDefinition = comment.isDoc && comment.isStandalone && DocHostReader.DEFINITION_RE.test(comment.text);
      if (isDefinition || comment === moduleBlock) {
        const kind = isDefinition ? DocHostKind.TYPE_DEFINITION : DocHostKind.MODULE;
        blocks.push(new DocBlock(comment, DocBlockCheck.#standaloneHost(kind), titles));
      }
    }
    return blocks;
  }


  /**
   * Record which functions return a value and which yield, each from its own body.
   */
  #indexFunctionResults() {
    for (const node of this._source.nodes) {
      // an arrow function with a value for a body returns that value
      const isReturn = node.type === NodeType.RETURN_STATEMENT && node.argument !== null;
      if (node.type === NodeType.ARROW_FUNCTION && node.expression === true) {
        this.#returning.add(node);
      }
      const owner = this._source.functionAround(node);
      if (owner !== null && (isReturn || node.type === NodeType.YIELD_EXPRESSION)) {
        (isReturn ? this.#returning : this.#yielding).add(owner);
      }
    }
  }


  /**
   * Check that no line of a documentation comment is longer than the limit.
   */
  #checkLineLengths() {
    const limit = Number(this._config.max_line_length);
    for (const comment of this._source.comments) {
      // guard: a comment beside code is measured with its code line
      if (!comment.isDoc || !comment.isStandalone) {
        continue;
      }

      // a comment no block was read from is named by what it is
      const isImport = DocHostReader.IMPORT_RE.test(comment.text);
      const isAnnotation = DocHostReader.ANNOTATION_RE.test(comment.text);
      const fallback = isAnnotation ? DocBlockCheck.TAG_TYPE : DocBlockCheck.UNOWNED_NAME;
      const name = this.#blockNames.get(comment) ?? (isImport ? DocBlockCheck.IMPORT_NAME : fallback);
      for (let line = comment.startLine; line <= comment.endLine; line += 1) {
        const length = [ ...this._source.lineText(line) ].length;
        if (length > limit) {
          this._report(line, Messages.IDS.DOC_LINE_TOO_LONG, { limit, name, length });
        }
      }
    }
  }


  /**
   * Check that every line between the delimiters of a block opens with the star leader.
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkLeader(block) {
    for (const [ idx, raw ] of block.rawLines.entries()) {
      const isInner = idx > 0 && idx < block.rawLines.length - 1;
      if (isInner && !DocBlockCheck.LINE_LEADER_RE.test(raw)) {
        this._report(block.lineOf(idx), Messages.IDS.DOC_LINE_LEADER, { name: block.name });
      }
    }
  }


  /**
   * Check that the delimiters of a block stand on lines of their own (D1).
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkDelimiters(block) {
    // guard: the whole block on one line
    const { startLine, endLine } = block.comment;
    const { name } = block;
    if (startLine === endLine) {
      this._report(startLine, Messages.IDS.D1_SINGLE_LINE, { name });
      return;
    }

    // text beside either delimiter shares its line
    if (block.lines[0].trim() !== "") {
      this._report(startLine, Messages.IDS.D1_OPENING_TEXT, { name });
    }
    if (block.lines[block.lines.length - 1].trim() !== "") {
      this._report(endLine, Messages.IDS.D1_CLOSING_TEXT, { name });
    }
  }


  /**
   * Check the empty lines of a block: around its content, above its sections and around its tags.
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkEmptyLines(block) {
    // guard: a block on one or two lines has no inner lines to judge
    const { name } = block;
    const last = block.lines.length - 1;
    if (last < 2) {
      return;
    }

    // no empty line pads the content; a line outside the block counts as empty
    /** @type {(idx: number) => boolean} */
    const isEmpty = (idx) => (block.lines[idx] ?? "").trim() === "";
    if (isEmpty(1)) {
      this._report(block.lineOf(1), Messages.IDS.DOC_EMPTY_AFTER_OPENING, { name });
    }
    if (isEmpty(last - 1) && last > 2) {
      this._report(block.lineOf(last - 1), Messages.IDS.DOC_EMPTY_BEFORE_CLOSING, { name });
    }

    // every prose section is set apart from the lines above it
    for (const section of block.sections) {
      if (!section.isTag && !isEmpty(section.index - 1)) {
        this._report(block.lineOf(section.index),
                     Messages.IDS.DOC_SECTION_NOT_SET_APART,
                     { section: section.name, name });
      }
    }
    this.#checkTagSpacing(block, isEmpty);
  }


  /**
   * Check the empty lines around the tags of a block.
   *
   * @param {DocBlock} block - Block to judge.
   * @param {(idx: number) => boolean} isEmpty - Tells whether a line of the block is empty.
   */
  #checkTagSpacing(block, isEmpty) {
    // guard: a block without tags has no tag group
    const firstTag = block.sections.find((section) => section.isTag);
    if (firstTag === undefined) {
      return;
    }

    // exactly one empty line stands between the prose and the tags
    const hasProse = block.lines.slice(1, firstTag.index).some((line) => line.trim() !== "");
    const isSetApart = isEmpty(firstTag.index - 1) && !isEmpty(firstTag.index - 2);
    if (hasProse && !isSetApart) {
      this._report(block.lineOf(firstTag.index), Messages.IDS.DOC_TAGS_NOT_SET_APART, { name: block.name });
    }

    // no empty line stands inside the tag group
    for (let idx = firstTag.index + 1; idx < block.lines.length - 2; idx += 1) {
      if (isEmpty(idx)) {
        this._report(block.lineOf(idx), Messages.IDS.DOC_EMPTY_BETWEEN_TAGS, { name: block.name });
      }
    }
  }


  /**
   * Rank a section in the fixed order of a block.
   *
   * @param {DocSection} section - Section to rank.
   * @returns {number} Its place, every prose section before every tag; `-1` for a tag no block uses.
   */
  #rankOf(section) {
    // guard: prose sections keep their own order, in front of the tags
    if (!section.isTag) {
      return this.#proseOrder.indexOf(section.name);
    }
    const tagAt = DocBlockCheck.TAG_ORDER.indexOf(DocBlockCheck.TAG_ALIASES.get(section.name) ?? section.name);
    return tagAt < 0 ? tagAt : this.#proseOrder.length + tagAt;
  }


  /**
   * Check that the sections and tags of a block stand in their fixed order.
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkOrder(block) {
    let prev = null;
    for (const section of block.sections) {
      // guard: a title that stands where a tag belongs, or a tag no block uses, has no place to be ranked at
      const rank = this.#rankOf(section);
      if (rank < 0) {
        if (section.isTag) {
          this._report(block.lineOf(section.index),
                       Messages.IDS.DOC_UNKNOWN_TAG,
                       { tag: section.name, name: block.name });
        }
        continue;
      }

      // a lower place after a higher one is the out-of-order pair
      if (prev !== null && rank < this.#rankOf(prev)) {
        this._report(block.lineOf(section.index),
                     Messages.IDS.DOC_SECTION_ORDER,
                     { section: section.name, other: prev.name, name: block.name });
      }
      prev = section;
    }
  }


  /**
   * Check the list style of one prose section.
   *
   * @param {DocBlock} block - Block the section belongs to.
   * @param {DocSection} section - Prose section to judge.
   */
  #checkListStyle(block, section) {
    // a bulleted section holds items and their continuation lines only
    let isInItem = false;
    for (const [ idx, line ] of section.body.entries()) {
      // guard: the style of the section is not a list of bullets
      if (!this.#bulleted.has(section.name)) {
        break;
      }
      if (line.trim() === "") {
        isInItem = false;
      }
      else if (DocBlockCheck.BULLET_RE.test(line)) {
        isInItem = true;
      }
      else if (!isInItem) {
        this._report(block.lineOf(section.index + idx + 1),
                     Messages.IDS.DOC_SECTION_NOT_BULLETED,
                     { section: section.name, name: block.name });
        break;
      }
    }

    // a definition section never puts a bullet in front of a label
    const labels = section.body.filter((line) => line.trim() !== "");
    for (const [ idx, line ] of section.body.entries()) {
      const isLabelBullet = this.#definitions.has(section.name) && line.trim() !== ""
        && DocBlockCheck.#indentOf(line) === DocBlockCheck.#indentOf(labels[0])
        && DocBlockCheck.LABEL_BULLET_RE.test(line);
      if (isLabelBullet) {
        this._report(block.lineOf(section.index + idx + 1),
                     Messages.IDS.DOC_LABEL_BULLETED,
                     { section: section.name, name: block.name });
        break;
      }
    }
  }


  /**
   * Check that the text of one prose section is indented under its title.
   *
   * @param {DocBlock} block - Block the section belongs to.
   * @param {DocSection} section - Prose section to judge.
   */
  #checkSectionIndent(block, section) {
    // the first line stands exactly two spaces in from the title, no later line stands further out
    const floor = DocBlockCheck.#indentOf(block.lines[section.index]) + DocBlockCheck.TEXT_INDENT;
    let isFirst = true;
    for (const [ idx, line ] of section.body.entries()) {
      // guard: an empty line has no indent to judge
      if (line.trim() === "") {
        continue;
      }
      if (DocBlockCheck.#indentOf(line) < floor || (isFirst && DocBlockCheck.#indentOf(line) !== floor)) {
        this._report(block.lineOf(section.index + idx + 1),
                     Messages.IDS.DOC_SECTION_INDENT,
                     { section: section.name, name: block.name });
        break;
      }
      isFirst = false;
    }
  }


  /**
   * Check that every item of a bulleted section ends its sentence.
   *
   * @param {DocBlock} block - Block the section belongs to.
   * @param {DocSection} section - Prose section to judge.
   */
  #checkItemEnds(block, section) {
    // guard: only a bulleted section the project tooling does not own holds sentences in items
    if (!this.#bulleted.has(section.name) || this.#refExempt.has(section.name)) {
      return;
    }

    // an item ends on the line above the next bullet, the next empty line or the end of the section
    const body = [ ...section.body, "" ];
    let last = -1;
    for (const [ idx, line ] of body.entries()) {
      const isBreak = line.trim() === "" || DocBlockCheck.BULLET_RE.test(line);
      if (isBreak && last >= 0 && !DocBlockCheck.#isEnded(body[last].trimEnd(), { isListLead: true })) {
        this._report(block.lineOf(section.index + last + 1),
                     Messages.IDS.DOC_BULLET_NO_PERIOD,
                     { section: section.name, name: block.name });
      }
      last = line.trim() === "" ? -1 : idx;
    }
  }


  /**
   * Check the form of one tag: its braced type, its name and its hyphen.
   *
   * @param {DocBlock} block - Block the tag belongs to.
   * @param {DocSection} tag - Tag to judge.
   */
  #checkTagForm(block, tag) {
    // guard: a tag that states a type opens with it
    const line = block.lineOf(tag.index);
    const params = { tag: tag.name, name: block.name };
    const braced = DocSection.BRACED_RE.exec(tag.head);
    const isTyped = DocBlockCheck.TYPED_TAGS.has(tag.name);
    if (isTyped && braced === null) {
      // a type wrapped over several lines closes its braces further down and is not judged here
      if (!tag.head.startsWith(DocSection.TYPE_OPEN)) {
        this._report(line, Messages.IDS.DOC_TAG_NO_TYPE, params);
      }
      return;
    }

    // a description follows its type directly, with no hyphen
    const afterType = braced === null ? tag.head : braced[2];
    if (DocBlockCheck.PLAIN_TAGS.has(tag.name) && DocBlockCheck.STRAY_HYPHEN_RE.test(afterType)) {
      this._report(line, Messages.IDS.DOC_TAG_STRAY_HYPHEN, params);
    }

    // guard: only a tag that names something is followed by a hyphen
    if (!DocBlockCheck.HYPHEN_TAGS.has(tag.name)) {
      return;
    }

    // the head line of the options parameter is the one named tag without a description
    const named = DocSection.NAMED_RE.exec(afterType);
    const isOptionsHead = named !== null && braced !== null && braced[1].trim() === DocBlockCheck.HEAD_TYPE
      && DocBlockCheck.OPTIONS_NAME_RE.test(named[1]);
    if (isOptionsHead && named[2] !== "") {
      this._report(line, Messages.IDS.DOC_OPTIONS_HEAD, params);
      return;
    }
    const isHead = named !== null && named[2] === "" && braced !== null
      && braced[1].trim() === DocBlockCheck.HEAD_TYPE;
    if (named === null || (!isHead && !DocBlockCheck.HYPHEN_RE.test(named[2]))) {
      this._report(line, Messages.IDS.DOC_TAG_FORM, params);
    }
  }


  /**
   * Check that a tag which takes no description carries none, and that a deprecation carries one.
   *
   * @param {DocBlock} block - Block the tag belongs to.
   * @param {DocSection} tag - Tag to judge.
   * @param {DocTagType} parts - Type of the tag and what follows it.
   */
  #checkTagSilence(block, tag, parts) {
    // what stands after the tag, its type and its name, on the opening line and below it
    const isDefinition = tag.name === DocBlock.TAG_TYPEDEF || tag.name === DocBlock.TAG_CALLBACK;
    const named = isDefinition ? DocSection.NAMED_RE.exec(parts.rest) : null;
    const trailing = named === null ? parts.rest : named[2];
    const hasText = trailing !== "" || tag.body.slice(parts.consumed).some((line) => line.trim() !== "");

    // a bare tag, a type-only tag and a definition tag end where their form ends
    const line = block.lineOf(tag.index);
    const isSilent = DocBlockCheck.BARE_TAGS.has(tag.name) || isDefinition
      || (DocBlockCheck.UNDESCRIBED_TAGS.has(tag.name) && parts.type !== null);
    if (isSilent && hasText && !parts.isUnclosed) {
      this._report(line, Messages.IDS.DOC_TAG_NO_DESCRIPTION, { tag: tag.name, name: block.name });
    }
    if (tag.name === DocBlockCheck.TAG_DEPRECATED && !hasText) {
      this._report(line, Messages.IDS.DOC_DEPRECATED_NO_SENTENCE, { name: block.name });
    }
  }


  /**
   * Check the lines a tag description continues on: their indent and the period that ends the description.
   *
   * @param {DocBlock} block - Block the tag belongs to.
   * @param {DocSection} tag - Tag to judge.
   * @param {string} description - Text of the description on the line the type closes on.
   */
  #checkTagContinuation(block, tag, description) {
    // a continuation stands two spaces in; the lines under a bullet of a type list stand two further
    const parts = tag.splitType();
    const params = { tag: tag.name, name: block.name };
    let hasBullet = false;
    let last = -1;
    let isAligned = true;
    for (const [ idx, line ] of tag.body.entries()) {
      // guard: the lines of a wrapped type and empty lines are not description
      if (idx < parts.consumed || line.trim() === "") {
        continue;
      }
      const isDeeper = hasBullet && DocBlockCheck.#indentOf(line) === 2 * DocBlockCheck.TEXT_INDENT;
      if (isAligned && DocBlockCheck.#indentOf(line) !== DocBlockCheck.TEXT_INDENT && !isDeeper) {
        this._report(block.lineOf(tag.index + idx + 1), Messages.IDS.DOC_TAG_CONTINUATION_INDENT, params);
        isAligned = false;
      }
      hasBullet ||= DocBlockCheck.BULLET_RE.test(line);
      last = idx;
    }

    // the description ends with a period on its last line
    const closing = last >= 0 ? tag.body[last].trim() : description;
    const closingAt = tag.index + Math.max(last + 1, parts.consumed);
    if (closing !== "" && !DocBlockCheck.#isEnded(closing)) {
      this._report(block.lineOf(closingAt), Messages.IDS.DOC_TAG_NO_PERIOD, params);
    }
  }


  /**
   * Check the description of one tag: that it is there or absent as the form says, and how it is worded.
   *
   * @param {DocBlock} block - Block the tag belongs to.
   * @param {DocSection} tag - Tag to judge.
   */
  #checkTagText(block, tag) {
    // guard: only a tag with a description has wording to judge, and an unclosed type hides where it starts
    const parts = tag.splitType();
    this.#checkTagSilence(block, tag, parts);
    if (!DocBlockCheck.DESCRIBED_TAGS.has(tag.name) || parts.isUnclosed) {
      return;
    }

    // the description follows the type, and the name and its hyphen where the tag names something
    const named = DocBlockCheck.HYPHEN_TAGS.has(tag.name) ? DocSection.NAMED_RE.exec(parts.rest) : null;
    const description = (named === null ? parts.rest : named[2]).replace(DocBlockCheck.HYPHEN_LEAD_RE, "");
    const line = block.lineOf(tag.index + parts.consumed);
    const isThrows = tag.name === DocBlockCheck.TAG_THROWS && parts.type !== null;
    if (isThrows && !DocBlockCheck.CONDITION_RE.test(parts.rest)) {
      this._report(line, Messages.IDS.DOC_THROWS_NO_IF, { name: block.name });
    }

    // a description says what the value means, never what type it has
    const restated = DocBlockCheck.VALUE_TAGS.has(tag.name) && parts.type !== null
      ? DocBlockCheck.RESTATED_RE.exec(description)
      : null;
    const groups = restated?.groups ?? {};
    const braced = DocBlockCheck.RESTATED_TYPES.get((groups.named ?? groups.counted ?? "").toLowerCase());
    if (braced !== undefined && parts.type !== null && braced.test(parts.type)) {
      this._report(line,
                   Messages.IDS.DOC_TYPE_RESTATED,
                   { tag: tag.name, name: block.name, phrase: groups.opener ?? "" });
    }
    this.#checkTagContinuation(block, tag, description);
  }


  /**
   * Check the formatting of the sections and tags of a block.
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkFormatting(block) {
    // a tag stands at the start of its line, with no bullet or dash in front of it
    for (const [ idx, line ] of block.lines.entries()) {
      const prefixed = DocBlockCheck.PREFIXED_TAG_RE.exec(line);
      const section = block.sectionAt(idx);
      if (prefixed !== null && (section === null || section.isTag)) {
        this._report(block.lineOf(idx), Messages.IDS.DOC_TAG_PREFIXED, { tag: prefixed[1], name: block.name });
      }
    }

    // each section has the form of its kind
    for (const section of block.sections) {
      // a tag has its form; a title that stands where a tag belongs is reported with the tag to use
      if (section.isTag) {
        this.#checkTagForm(block, section);
        this.#checkTagText(block, section);
      }
      else if (DocBlockCheck.TAG_TITLES.has(section.name)) {
        const tag = DocBlockCheck.TAG_TITLES.get(section.name) ?? "";
        this._report(block.lineOf(section.index),
                     Messages.IDS.DOC_TITLE_FOR_TAG,
                     { section: section.name, name: block.name, tag });
      }
      else {
        this.#checkListStyle(block, section);
        this.#checkSectionIndent(block, section);
        this.#checkItemEnds(block, section);
      }
    }
  }


  /**
   * Check that a block carries only the sections and tags its kind of declaration takes.
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkKindContent(block) {
    // a short title line that names no known section is a section the canon does not have
    const { name, kind } = block;
    for (let idx = Math.max(block.summaryIndex, 0) + 1; idx < block.introEnd; idx += 1) {
      const title = DocBlockCheck.CUSTOM_TITLE_RE.exec(block.lines[idx]);
      if (title !== null && block.lines[idx - 1].trim() === "") {
        this._report(block.lineOf(idx), Messages.IDS.DOC_CUSTOM_SECTION, { section: title[1], name });
      }
    }

    // guard: a field block has its own finding for what it may hold
    const sections = DocBlockCheck.KIND_SECTIONS.get(kind);
    const tags = DocBlockCheck.KIND_TAGS.get(kind);
    if (sections === undefined || tags === undefined) {
      return;
    }
    const banned = DocBlockCheck.BANNED_TAGS.get(kind) ?? [];
    for (const section of block.sections) {
      // a tag another rule reports is left to that rule: an unknown one, a field list, a banned one
      const line = block.lineOf(section.index);
      const isReported = this.#rankOf(section) < 0 || banned.includes(section.name)
        || (DocBlockCheck.FIELD_LIST_TAGS.has(section.name) && kind !== DocHostKind.TYPE_DEFINITION);
      if (section.isTag && !isReported && !tags.has(section.name)) {
        this._report(line, Messages.IDS.DOC_TAG_NOT_ALLOWED, { tag: section.name, kind, name });
      }

      // a built-in section belongs to some kinds, a registered one to every kind that takes named sections
      const isBuiltIn = DocBlockCheck.PROSE_ORDER.includes(section.name);
      const isAllowed = isBuiltIn
        ? sections.has(section.name)
        : DocBlockCheck.REGISTERED_SECTION_KINDS.has(kind);
      if (!section.isTag && this.#rankOf(section) >= 0 && !isAllowed) {
        this._report(line, Messages.IDS.DOC_SECTION_NOT_ALLOWED, { section: section.name, kind, name });
      }
    }
  }


  /**
   * Check that the paragraphs between the Summary and the first section end their sentences.
   *
   * @param {DocBlock} block - Block to judge.
   * @param {boolean} isWrapped - Whether the Summary runs on into the first paragraph.
   */
  #checkScopeEnds(block, isWrapped) {
    // a paragraph ends on the line above an empty line or above the first section
    let last = -1;
    let isSkipped = isWrapped;
    for (let idx = block.summaryIndex + 1; idx <= block.introEnd; idx += 1) {
      // guard: a line of text continues the paragraph
      const isBreak = idx === block.introEnd || block.lines[idx].trim() === "";
      if (!isBreak) {
        last = idx;
        continue;
      }
      const isOpen = last >= 0 && !DocBlockCheck.#isEnded(block.lines[last].trimEnd(), { isListLead: true });
      if (isOpen && !isSkipped) {
        this._report(block.lineOf(last), Messages.IDS.DOC_SCOPE_NO_PERIOD, { name: block.name });
      }
      isSkipped = isSkipped && last < 0;
      last = -1;
    }
  }


  /**
   * Check the Summary of a block: that it is there, on one line, a capitalised sentence that ends with a period.
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkSummary(block) {
    // guard: a block that opens with a section or a tag has no Summary to judge
    const { name } = block;
    if (!block.hasSummary) {
      this._report(block.comment.startLine, Messages.IDS.DOC_NO_SUMMARY, { name });
      return;
    }

    // the Summary is one line, set apart from whatever follows it
    const first = block.summaryIndex;
    const text = block.lines[first].trim();
    const next = block.lines[first + 1];
    const isWrapped = next !== undefined && next.trim() !== ""
      && !block.sections.some((section) => section.index === first + 1);
    if (isWrapped) {
      this._report(block.lineOf(first + 1), Messages.IDS.DOC_SUMMARY_NOT_SET_APART, { name });
    }

    // it is a sentence: a capital first, a period last
    if (DocBlockCheck.LOWER_START_RE.test(text)) {
      this._report(block.lineOf(first), Messages.IDS.DOC_SUMMARY_CASE, { name });
    }
    if (!isWrapped && !DocBlockCheck.#isEnded(text)) {
      this._report(block.lineOf(first), Messages.IDS.DOC_SUMMARY_NO_PERIOD, { name });
    }

    // it says what the declaration is or does, not what kind of thing it is
    const opener = DocBlockCheck.SELF_REFERENCE_RE.exec(text);
    if (opener !== null) {
      this._report(block.lineOf(first), Messages.IDS.DOC_SUMMARY_SELF_REFERENCE, { name, phrase: opener[1] });
    }
    this.#checkScopeEnds(block, isWrapped);
  }


  /**
   * Check that a block lists no fields (D2).
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkFieldList(block) {
    // guard: the properties of an object type are its definition, not a field list
    if (block.kind === DocHostKind.TYPE_DEFINITION) {
      return;
    }
    for (const section of block.sections) {
      const isFieldList = section.isTag
        ? DocBlockCheck.FIELD_LIST_TAGS.has(section.name)
        : section.name === DocBlockCheck.FIELD_LIST_TITLE;
      if (isFieldList) {
        this._report(block.lineOf(section.index),
                     Messages.IDS.D2_FIELD_LIST,
                     { section: section.name, name: block.name });
      }
    }
  }


  /**
   * Check that a function documents what it returns and yields, and nothing else (D4).
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkResults(block) {
    // guard: only a function or method with a body of its own is judged; an abstract one has no body to read
    const { func } = block;
    const isJudged = (block.kind === DocHostKind.FUNCTION || block.kind === DocHostKind.METHOD)
      && !block.hasTag(DocBlockCheck.TAG_ABSTRACT);
    if (!isJudged || func === null) {
      return;
    }

    // each tag is present exactly when the body does what the tag documents; a generator documents its items only
    const line = block.comment.startLine;
    const isReturning = this.#returning.has(func) && !func.generator;
    const isYielding = this.#yielding.has(func);
    /** @type {Array<[ string, boolean, string, string ]>} */
    const pairs = [
      [ DocBlockCheck.TAG_RETURNS, isReturning, Messages.IDS.D4_MISSING_RETURNS, Messages.IDS.D4_EXTRA_RETURNS ],
      [ DocBlockCheck.TAG_YIELDS, isYielding, Messages.IDS.D4_MISSING_YIELDS, Messages.IDS.D4_EXTRA_YIELDS ],
    ];
    for (const [ tag, isDone, missingId, extraId ] of pairs) {
      const isDocumented = block.hasTag(tag);
      if (isDone && !isDocumented) {
        this._report(line, missingId, { name: block.name });
      }
      else if (!isDone && isDocumented) {
        this._report(line, extraId, { name: block.name });
      }
    }
  }


  /**
   * Check the tags an accessor, a constructor and a field may and must carry.
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkKindTags(block) {
    // tags the kind of declaration never carries
    const line = block.comment.startLine;
    const { name } = block;
    const bannedId = DocBlockCheck.BANNED_TAG_IDS.get(block.kind);
    for (const tag of DocBlockCheck.BANNED_TAGS.get(block.kind) ?? []) {
      if (bannedId !== undefined && block.hasTag(tag)) {
        this._report(line, bannedId, { name, tag });
      }
    }

    // a getter states its type, a setter documents the one value it takes
    if (block.kind === DocHostKind.GETTER && !block.hasTag(DocBlockCheck.TAG_TYPE)) {
      this._report(line, Messages.IDS.GETTER_NO_TYPE, { name });
    }
    if (block.kind === DocHostKind.SETTER && block.tagsNamed(DocBlockCheck.TAG_PARAM).length !== 1) {
      this._report(line, Messages.IDS.SETTER_ONE_PARAM, { name });
    }

    // guard: the remaining rule is the field's
    if (block.kind !== DocHostKind.FIELD) {
      return;
    }
    for (const section of block.sections) {
      const isAllowed = section.isTag && (DocBlockCheck.FIELD_TAGS.has(section.name) || this.#rankOf(section) < 0);
      if (!isAllowed && !DocBlockCheck.FIELD_LIST_TAGS.has(section.name)) {
        this._report(block.lineOf(section.index), Messages.IDS.FIELD_TAG, { name, section: section.name });
      }
    }
  }


  /**
   * Check the tags of a type definition block: one definition, a PascalCase name, the lines that fit it.
   *
   * @param {DocBlock} block - Type definition block to judge.
   */
  #checkDefinition(block) {
    // one block defines one type
    const [ definition, ...extras ] = block.definitions;
    const { name } = block;
    for (const extra of extras) {
      this._report(block.lineOf(extra.index), Messages.IDS.DOC_TYPEDEF_COUNT, { name });
    }

    // the definition names its type, in PascalCase
    const line = block.lineOf(definition.index);
    const defined = block.definedName;
    if (defined === null) {
      this._report(line, Messages.IDS.DOC_TYPEDEF_NO_NAME, { tag: definition.name });
    }
    else if (!DocBlockCheck.TYPE_NAME_RE.test(defined)) {
      this._report(line, Messages.IDS.DOC_TYPEDEF_NAME, { name: defined });
    }

    // properties belong to an object type, parameters and a result to a callback
    const isObject = definition.name === DocBlock.TAG_TYPEDEF
      && definition.splitType().type?.trim() === DocBlockCheck.HEAD_TYPE;
    const isCallback = definition.name === DocBlock.TAG_CALLBACK;
    for (const section of block.sections) {
      const isSignature = section.name === DocBlockCheck.TAG_PARAM || section.name === DocBlockCheck.TAG_RETURNS;
      if (section.name === DocBlockCheck.TAG_PROPERTY && !isObject) {
        this._report(block.lineOf(section.index), Messages.IDS.DOC_PROPERTY_NOT_OBJECT, { name });
      }
      if (section.isTag && isSignature && !isCallback) {
        this._report(block.lineOf(section.index), Messages.IDS.DOC_PARAM_NOT_CALLBACK, { tag: section.name, name });
      }
    }

    // the type paired with an enum of the same name has one fixed Summary
    const summary = block.hasSummary ? block.lines[block.summaryIndex].trim() : null;
    const isPaired = defined !== null && this.#enumNames.has(defined) && summary !== null;
    if (isPaired && summary !== `One member of \`${defined}\`.`) {
      this._report(block.lineOf(block.summaryIndex), Messages.IDS.DOC_ENUM_TYPEDEF_SUMMARY, { name: defined });
    }
  }


  /**
   * Check that a block glued to nothing stands apart from the code around it.
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkStandalone(block) {
    // the module block is followed by an empty line
    const { startLine, endLine } = block.comment;
    const isLast = endLine >= this._source.lines.length;
    const isOpenBelow = isLast || this._source.isBlank(endLine + 1);
    if (block.kind === DocHostKind.MODULE && !isOpenBelow) {
      this._report(endLine, Messages.IDS.DOC_MODULE_NOT_SET_APART);
    }

    // guard: the remaining rules are the type definition's
    if (block.kind !== DocHostKind.TYPE_DEFINITION) {
      return;
    }
    if (!isOpenBelow || (startLine > 1 && !this._source.isBlank(startLine - 1))) {
      this._report(startLine, Messages.IDS.DOC_TYPEDEF_NOT_SET_APART, { name: block.name });
    }
    this.#checkDefinition(block);
  }


  /**
   * Compare the names a block documents with the names it should, and report every difference.
   *
   * @param {DocBlock} block - Block the tags belong to.
   * @param {string[]} expected - Names the signature declares, in order.
   * @param {DocParam[]} written - Tags that document them, in source order.
   */
  #compareParams(block, expected, written) {
    // a tag documents a declared name, once
    const { name } = block;
    const seen = new Set();
    let isClean = true;
    for (const param of written) {
      const isKnown = expected.includes(param.name);
      if (!isKnown || seen.has(param.name)) {
        const finding = isKnown ? Messages.IDS.DOC_PARAM_DUPLICATE : Messages.IDS.DOC_PARAM_UNKNOWN;
        this._report(block.lineOf(param.index), finding, { param: param.name, name });
        isClean = false;
      }
      seen.add(param.name);
    }

    // every declared name has its tag
    for (const param of expected) {
      if (!seen.has(param)) {
        this._report(block.comment.startLine, Messages.IDS.DOC_PARAM_MISSING, { param, name });
        isClean = false;
      }
    }

    // the same names in another order: the first tag out of place is reported
    const misplaced = written.find((param, idx) => param.name !== expected[idx]);
    if (isClean && misplaced !== undefined) {
      this._report(block.lineOf(misplaced.index),
                   Messages.IDS.DOC_PARAM_ORDER,
                   { param: misplaced.name, expected: expected[written.indexOf(misplaced)], name });
    }
  }


  /**
   * Check the `@param` tags of a block against the signature: one tag per parameter, under its name, in order.
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkParams(block) {
    // guard: only a declaration with a signature is judged; a setter is judged once it documents its one value
    const tags = block.tagsNamed(DocBlockCheck.TAG_PARAM);
    const { func } = block;
    const isJudged = DocBlockCheck.SIGNATURE_KINDS.has(block.kind)
      && (block.kind !== DocHostKind.SETTER || tags.length === 1);
    if (!isJudged || func === null) {
      return;
    }

    // guard: a parameter no tag can name, or a tag whose name cannot be read, leaves the comparison out
    const declared = func.params.map((param) => DocParam.fromSignature(param)).filter((param) => param !== null);
    const written = tags.map((tag) => DocParam.fromTag(tag)).filter((param) => param !== null);
    if (declared.length !== func.params.length || written.length !== tags.length) {
      return;
    }

    // the parameters themselves; a dotted tag belongs to the parameter its path starts from
    const names = declared.map((param) => param.name);
    const roots = written.filter((param) => !param.isDotted);
    /** @type {(param: DocParam) => boolean} */
    const isOwned = (param) => names.includes(param.root) || roots.some((root) => root.name === param.root);
    const orphans = written.filter((param) => param.isDotted && !isOwned(param));
    this.#compareParams(block, names, [ ...roots, ...orphans ].sort((one, other) => one.index - other.index));

    // a parameter with a default is written as optional; the options of a destructured one are judged by name
    for (const param of declared) {
      const tag = roots.find((root) => root.name === param.name);
      if (tag !== undefined && param.isOptional && !tag.isOptional) {
        this._report(block.lineOf(tag.index),
                     Messages.IDS.DOC_PARAM_NOT_OPTIONAL,
                     { param: param.name, name: block.name });
      }
      if (tag !== undefined && param.keys !== null) {
        const options = written.filter((option) => option.isDotted && option.root === param.name);
        this.#compareParams(block, param.keys.map((key) => `${param.name}.${key}`), options);
      }
    }
  }


  /**
   * Check the modifier tags syntax decides: `@protected` by the name of a member, `@abstract` by its body.
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkModifiers(block) {
    // guard: only a named class member has a visibility and a body to judge
    const { name } = block;
    const line = block.comment.startLine;
    const isMember = block.owner !== null && name !== DocHostReader.COMPUTED_NAME;
    if (!isMember) {
      return;
    }

    // a member new to its class is protected exactly when its name says so; an override inherits its visibility
    const isOverride = block.hasTag(DocBlockCheck.TAG_OVERRIDE);
    const isPrefixed = name.startsWith(DocBlockCheck.PROTECTED_PREFIX);
    const isTagged = block.hasTag(DocBlockCheck.TAG_PROTECTED);
    if (!isOverride && isPrefixed && !isTagged) {
      this._report(line, Messages.IDS.DOC_PROTECTED_MISSING, { name });
    }
    if (!isOverride && !isPrefixed && isTagged) {
      this._report(line, Messages.IDS.DOC_PROTECTED_NO_PREFIX, { name });
    }

    // guard: only a method or an accessor can be abstract
    const { func, owner } = block;
    if (!DocBlockCheck.ABSTRACT_KINDS.has(block.kind) || func === null || owner === null) {
      return;
    }
    const statements = func.body.type === NodeType.BLOCK_STATEMENT ? func.body.body : [];
    const isThrowOnly = statements.length === 1 && statements[0].type === NodeType.THROW_STATEMENT;
    const isPrivate = name.startsWith(DocBlockCheck.PRIVATE_PREFIX);
    const classBlock = this.#classBlocks.get(owner) ?? null;
    const isClassAbstract = classBlock !== null && classBlock.hasTag(DocBlockCheck.TAG_ABSTRACT);

    // a method that only throws in an abstract class is one a subclass implements
    if (!block.hasTag(DocBlockCheck.TAG_ABSTRACT)) {
      if (isThrowOnly && isClassAbstract && !isOverride && !isPrivate) {
        this._report(line, Messages.IDS.DOC_ABSTRACT_MISSING, { name });
      }
      return;
    }

    // an abstract method is reachable, does nothing but throw, and makes its class abstract
    if (isPrivate) {
      this._report(line, Messages.IDS.DOC_ABSTRACT_PRIVATE, { name });
    }
    else if (!isThrowOnly) {
      this._report(line, Messages.IDS.DOC_ABSTRACT_BODY, { name });
    }
    if (classBlock !== null && !isClassAbstract && !isPrivate) {
      this._report(classBlock.comment.startLine,
                   Messages.IDS.DOC_ABSTRACT_CLASS,
                   { name: classBlock.name, method: name });
    }
  }


  /**
   * Tell whether a line of a block belongs to a section project tooling owns.
   *
   * @param {DocBlock} block - Block the line belongs to.
   * @param {number} index - Index of the line among the lines of the block.
   * @returns {boolean} `true` inside a section registered with `ref_exempt`.
   */
  #isRefExempt(block, index) {
    const section = block.sectionAt(index);
    return section !== null && this.#refExempt.has(section.name);
  }


  /**
   * Check that a block carries no phrase the project bans (D5).
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkBannedPhrases(block) {
    const phrases = this._config.banned_docstring_phrases;
    for (const phrase of Array.isArray(phrases) ? phrases : []) {
      // guard: an empty or malformed entry bans nothing
      if (typeof phrase !== "string" || phrase === "") {
        continue;
      }
      for (const [ idx, line ] of block.lines.entries()) {
        if (line.includes(phrase) && !this.#isRefExempt(block, idx)) {
          this._report(block.lineOf(idx), Messages.IDS.D5_BANNED_PHRASE, { name: block.name, phrase });
        }
      }
    }
  }


  /**
   * Check that the Summary and the Scope of a block narrate no implementation.
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkNarration(block) {
    for (const [ idx, line ] of block.lines.slice(0, block.introEnd).entries()) {
      const match = DocBlockCheck.NARRATION_RE.exec(line);
      if (match !== null) {
        this._report(block.lineOf(idx), Messages.IDS.DOC_NARRATION, { name: block.name, phrase: match[1] });
      }
    }
  }


  /**
   * Tell whether a marker found in a line is quoted as inline code.
   *
   * @param {string} line - Line the marker stands in.
   * @param {RegExpExecArray} match - Match of the marker.
   * @returns {boolean} `true` when backticks wrap the marker, which then names the syntax instead of using it.
   */
  static #isQuotedMarker(line, match) {
    // an odd number of backticks in front of the marker means a span of inline code is open there
    return line.slice(0, match.index).split(DocBlockCheck.BACKTICK).length % 2 === 0;
  }


  /**
   * Check that a block carries no comment marker (D7).
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkMarkers(block) {
    for (const [ idx, line ] of block.lines.entries()) {
      // guard: a section project tooling owns is not prose
      if (this.#isRefExempt(block, idx)) {
        continue;
      }

      // a label of a definition section may be named like a marker
      const section = block.sectionAt(idx);
      const isLabelLine = section !== null && this.#definitions.has(section.name);
      const match = DocBlockCheck.MARKER_RE.exec(line) ?? DocBlockCheck.LEADING_MARKER_RE.exec(line);
      const isLabel = match !== null && isLabelLine && line.trimStart().startsWith(match[0].trimStart());
      if (match === null || isLabel || DocBlockCheck.#isQuotedMarker(line, match)) {
        continue;
      }
      this._report(block.lineOf(idx), Messages.IDS.D7_MARKER, { marker: match[0].trim(), name: block.name });
    }
  }


  /**
   * Check that the caller-facing prose of a public declaration names no hidden member (D9).
   *
   * @param {DocBlock} block - Block to judge.
   */
  #checkHiddenNames(block) {
    // guard: the block of a private or protected declaration is written for its maintainer
    if (!block.isPublic) {
      return;
    }
    const listed = this._config.private_name_allowlist;
    const allowed = new Set(Array.isArray(listed) ? listed : []);
    for (const [ idx, line ] of block.lines.entries()) {
      // guard: tags, label lists and the sections written for subclass authors may name hidden members
      const section = block.sectionAt(idx);
      const isSkipped = section !== null && (section.isTag || DocBlockCheck.HIDDEN_NAME_SECTIONS.has(section.name)
        || this.#definitions.has(section.name) || this.#refExempt.has(section.name));
      if (isSkipped) {
        continue;
      }

      // one report per line; a quoted value and a template placeholder are not references
      /** @type {(match: RegExpExecArray) => boolean} */
      const isReference = (match) => !allowed.has(match[1])
        && !DocBlockCheck.VALUE_LEADS.has(line[match.index - 1]);
      const hidden = [ ...line.matchAll(DocBlockCheck.HIDDEN_TOKEN_RE) ].find(isReference);
      if (hidden !== undefined) {
        this._report(block.lineOf(idx), Messages.IDS.D9_HIDDEN_NAME, { hidden: hidden[1], name: block.name });
      }
    }
  }


  /**
   * Look for every problem of the documentation blocks of the file.
   *
   * @override
   */
  run() {
    // every block is read first: a member is judged against the block of its class
    this.#indexFunctionResults();
    const blocks = this.#readBlocks();
    for (const block of blocks) {
      this.#blockNames.set(block.comment, block.name);
      if (block.kind === DocHostKind.CLASS && block.node !== null) {
        this.#classBlocks.set(block.node, block);
      }
    }

    // the rules of one block
    for (const block of blocks) {
      // the shape of the block
      this.#checkLeader(block);
      this.#checkDelimiters(block);
      this.#checkOrder(block);
      this.#checkFormatting(block);
      this.#checkEmptyLines(block);
      this.#checkSummary(block);
      this.#checkNarration(block);

      // what the declaration asks of the block
      this.#checkKindContent(block);
      this.#checkKindTags(block);
      this.#checkStandalone(block);
      this.#checkParams(block);
      this.#checkModifiers(block);
      this.#checkResults(block);

      // guard: the content rules are switched off
      if (!this.#isContentChecked) {
        continue;
      }
      this.#checkFieldList(block);
      this.#checkBannedPhrases(block);
      this.#checkMarkers(block);
      this.#checkHiddenNames(block);
    }

    // the rules of the file as a whole
    if (this._config.check_line_length !== false) {
      this.#checkLineLengths();
    }
    const isIndex = DocBlockCheck.INDEX_FILE_RE.test(path.basename(this._source.filePath));
    if (isIndex && !blocks.some((block) => block.kind === DocHostKind.MODULE)) {
      this._report(1, Messages.IDS.DOC_MODULE_BLOCK_MISSING);
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rules about where documentation must stand and where it must not.
 *
 * A block or a comment is owed to every declaration the canon asks one for; none stands above a function
 * defined inside another function, and none is glued to nothing.
 */
class DocPresenceCheck extends BaseCheck
{
  // Source of the pattern of a comment that annotates or directs instead of describing.
  static NOT_DESCRIPTION_SOURCE = (
    "^\\s*(?:(?:waiver|opt|limit|ref|guard|TODO|TMP|DBG|Decision|Contract):|Domain\\s*\\(|noinspection\\b"
    + "|eslint-|@ts-|prettier-ignore\\b|-{10,}|$)"
  );

  // Pattern of a comment that annotates or directs instead of describing what stands below it.
  static NOT_DESCRIPTION_RE = new RegExp(DocPresenceCheck.NOT_DESCRIPTION_SOURCE);

  /**
   * Kinds of declaration that take a documentation block, never a mere comment.
   *
   * @type {ReadonlySet<DocHostKind>}
   */
  static BLOCK_KINDS = new Set([
    DocHostKind.CLASS,
    DocHostKind.FUNCTION,
    DocHostKind.METHOD,
    DocHostKind.CONSTRUCTOR,
    DocHostKind.GETTER,
    DocHostKind.SETTER,
    DocHostKind.ENUM,
  ]);

  // Prefix of a protected name.
  static PROTECTED_PREFIX = "_";

  // Pattern of a text made of whitespace only.
  static BLANK_RE = /^\s*$/;


  /**
   * Tell whether a describing comment is glued above a line.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {boolean} `true` when the run of comments directly above holds a `//` comment that is neither a
   *   marker nor a tooling directive.
   */
  #hasComment(line) {
    for (let above = this._source.leadStart(line); above < line; above += 1) {
      const comment = this._source.lineCommentAt(above);
      if (comment !== null && !DocPresenceCheck.NOT_DESCRIPTION_RE.test(comment.text)) {
        return true;
      }
    }
    return false;
  }


  /**
   * Check that every member of an enum carries a comment on the line above it.
   *
   * @param {AstNode} node - Declaration of the enum.
   * @param {string} name - Name of the enum.
   */
  #checkMembers(node, name) {
    const literal = node.type === NodeType.VARIABLE_DECLARATION ? DocHostReader.enumLiteral(node) : null;
    for (const member of literal?.properties ?? []) {
      // guard: a spread brings members documented elsewhere
      if (member.type !== NodeType.PROPERTY) {
        continue;
      }

      // a member that shares its line with other code has no line above it to carry a comment
      const { line, column } = member.loc.start;
      const isAlone = DocPresenceCheck.BLANK_RE.test(this._source.lineText(line).slice(0, column));
      if (!isAlone || !this.#hasComment(line)) {
        const { key } = member;
        const spelled = key.type === NodeType.LITERAL ? String(key.value) : DocHostReader.COMPUTED_NAME;
        const shown = key.type === NodeType.IDENTIFIER ? key.name : spelled;
        this._report(line, Messages.IDS.ENUM_MEMBER_NO_COMMENT, { member: shown, name });
      }
    }
  }


  /**
   * Check that one declaration carries the documentation its kind takes.
   *
   * @param {DocHost} host - Declaration to judge.
   */
  #checkHost(host) {
    // guard: a function defined inside another function carries no block at all
    const { kind, name, node } = host;
    if (node === null) {
      return;
    }
    const line = DocHostReader.startLine(this._source, node);
    const block = DocHostReader.blockAbove(this._source, node);
    if (host.isInner) {
      if (block !== null) {
        this._report(block.startLine, Messages.IDS.DOC_BLOCK_INNER_FUNCTION, { name });
      }
      return;
    }

    // guard: a declaration nested in a function or in a block of statements is not judged
    if (!host.isTopLevel) {
      return;
    }

    // a class, a function, a method, an accessor and an enum take a block
    if (DocPresenceCheck.BLOCK_KINDS.has(kind)) {
      if (block === null) {
        this._report(line, Messages.IDS.DOC_BLOCK_MISSING, { kind, name });
      }
      if (kind === DocHostKind.ENUM) {
        this.#checkMembers(node, name);
      }
      return;
    }

    // guard: a block documents the field or the constant; whether it carries its tags is the block rules' call
    if (block !== null) {
      return;
    }

    // a protected field takes a block for its tag; any other field and a constant take at least a comment
    if (kind === DocHostKind.FIELD && name.startsWith(DocPresenceCheck.PROTECTED_PREFIX)) {
      this._report(line, Messages.IDS.DOC_PROTECTED_MISSING, { name });
    }
    else if (!this.#hasComment(line)) {
      const finding = kind === DocHostKind.FIELD ? Messages.IDS.FIELD_NO_COMMENT : Messages.IDS.CONSTANT_NO_COMMENT;
      this._report(line, finding, { name });
    }
  }


  /**
   * Look for every declaration left without its documentation, and every block that documents nothing.
   *
   * @override
   */
  run() {
    // the declarations
    for (const node of this._source.nodes) {
      const host = DocHostReader.describe(this._source, node);
      if (host !== null) {
        this.#checkHost(host);
      }
    }

    // a block followed by an empty line is glued to nothing; only the module block stands that way
    const moduleBlock = DocHostReader.findModuleBlock(this._source);
    for (const comment of this._source.comments) {
      const isBlock = comment.isDoc && comment.isStandalone && DocHostReader.isHostBlock(comment);
      if (isBlock && comment !== moduleBlock && this._source.isBlank(comment.endLine + 1)) {
        this._report(comment.startLine, Messages.IDS.DOC_BLOCK_DETACHED);
      }
    }
  }
}


module.exports.DocSection = DocSection;
module.exports.DocParam = DocParam;
module.exports.DocHostReader = DocHostReader;
module.exports.DocBlock = DocBlock;
module.exports.DocBlockCheck = DocBlockCheck;
module.exports.DocPresenceCheck = DocPresenceCheck;
