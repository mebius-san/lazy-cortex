const nodeModule = require("node:module");
const path = require("node:path");

const { BaseCheck } = require("./base-check.cjs");
const { Messages } = require("./messages.cjs");
const { SourceFile } = require("./source.cjs");
const { SyntaxShapes } = require("./syntax-shapes.cjs");
const {
  ImportGroupKind,
  NodeType,
} = require("./types.cjs");

/**
 * @import { AstNode, NodeOf } from "./types.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * One entry of the import block of a module.
 */
class ImportEntry
{
  /**
   * Block the entry belongs to.
   *
   * @type {ImportGroupKind}
   */
  group;

  /**
   * Module specifier the entry names, or an empty string for the type-only block.
   *
   * @type {string}
   */
  specifier;

  /**
   * First line of the entry.
   *
   * @type {number}
   */
  startLine;

  /**
   * Last line of the entry.
   *
   * @type {number}
   */
  endLine;

  /**
   * Pairs of the name a module exports and the name the file binds it to.
   *
   * @type {Array<[ string, string ]>}
   */
  names;

  /**
   * Whether the entry binds no name at all.
   *
   * @type {boolean}
   */
  isSideEffect;

  /**
   * Whether the entry re-exports every name of its module.
   *
   * @type {boolean}
   */
  isWildcard;

  /**
   * Whether the entry binds every name of its module under one name.
   *
   * @type {boolean}
   */
  isNamespace;

  /**
   * Line of each name the entry lists between braces, in source order.
   *
   * @type {number[]}
   */
  nameLines;

  /**
   * Tags of a type-only block, each with the module it names, the names it binds and its line.
   *
   * @type {Array<{ specifier: string, names: string[], line: number }>}
   */
  tags;


  /**
   * Record one entry of the import block.
   *
   * @param {ImportGroupKind} group - Block the entry belongs to.
   * @param {string} specifier - Module specifier the entry names.
   * @param {{ startLine: number, endLine: number }} span - Lines the entry covers.
   * @param {object} [options]
   * @param {Array<[ string, string ]>} [options.names] - Pairs of exported and bound name.
   * @param {boolean} [options.isSideEffect] - Whether the entry binds no name.
   * @param {boolean} [options.isWildcard] - Whether the entry re-exports every name.
   * @param {boolean} [options.isNamespace] - Whether the entry binds the whole module under one name.
   * @param {number[]} [options.nameLines] - Line of each name listed between braces.
   * @param {Array<{ specifier: string, names: string[], line: number }>} [options.tags] - Tags of a type-only
   *   block.
   */
  constructor(group,
              specifier,
              span,
              { names = [],
                isSideEffect = false,
                isWildcard = false,
                isNamespace = false,
                nameLines = [],
                tags = [] } = {}) {
    // where the entry is and what it names
    this.group = group;
    this.specifier = specifier;
    this.startLine = span.startLine;
    this.endLine = span.endLine;

    // what the entry binds
    this.names = names;
    this.isSideEffect = isSideEffect;
    this.isWildcard = isWildcard;
    this.isNamespace = isNamespace;
    this.nameLines = nameLines;
    this.tags = tags;
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Reader of the import block of a module: the declarations at its top and the type-only block after them.
 */
class ImportBlockReader
{
  // Prefix of a Node built-in module, and the built-in names that may be written without it.
  static NODE_PREFIX = "node:";
  // Names of the Node built-in modules, as they are written without the prefix.
  static BUILTIN_NAMES = new Set(nodeModule.builtinModules);

  // Prefix of a specifier that stays in the module's own directory, and of an import-map alias.
  static OWN_DIR_PREFIX = "./";
  // Prefix of a specifier that goes through an import-map alias.
  static ALIAS_PREFIX = "#";

  // Pattern of a relative or absolute path specifier.
  static PATH_SPECIFIER_RE = /^(?:\.{1,2}\/|\/)/;

  // Name of the function a CommonJS file imports with.
  static REQUIRE = "require";

  // Pattern of a documentation block that holds type-only imports, and of one such import inside it.
  static TYPE_BLOCK_RE = /@import\b/;
  // Pattern of one `@import` tag, capturing what it binds and the module it names.
  static TYPE_IMPORT_RE = /@import\s+([^\n]*?)\s*\bfrom\s+["']([^"']+)["']/g;

  // Pattern of one name a type-only import binds, capturing the name it is bound to.
  static TYPE_NAME_RE = /(?:[\w$*]+\s+as\s+)?([\w$]+)\s*(?:,|\}|$)/g;

  /**
   * File the block is read from.
   *
   * @type {SourceFile}
   */
  #source;

  /**
   * Entries of the import block, in source order.
   *
   * @type {ImportEntry[]}
   */
  entries = [];

  /**
   * Imports that stand below the first statement of code, in source order.
   *
   * @type {ImportEntry[]}
   */
  lateEntries = [];

  /**
   * Line of the first statement that is not an import, or `null` when the file holds imports only.
   *
   * @type {number | null}
   */
  firstCodeLine = null;


  /**
   * Read the import block of a file.
   *
   * @param {SourceFile} source - File the block is read from.
   */
  constructor(source) {
    // the declarations first, then the type-only block, which only counts above the first code line
    this.#source = source;
    this.#readStatements();
    this.#readTypeBlocks();
    this.entries.sort((one, other) => one.startLine - other.startLine);
  }


  /**
   * Classify a module specifier into its import block.
   *
   * @param {string} specifier - Module specifier, as written.
   * @returns {ImportGroupKind} Block the specifier belongs to.
   */
  static classify(specifier) {
    // a built-in module, with or without its prefix
    const isBuiltin = specifier.startsWith(ImportBlockReader.NODE_PREFIX)
      || ImportBlockReader.BUILTIN_NAMES.has(specifier);
    if (isBuiltin) {
      return ImportGroupKind.NODE;
    }

    // a path stays in the module's own directory when nothing but a file name follows `./`
    if (ImportBlockReader.PATH_SPECIFIER_RE.test(specifier)) {
      const isOwnDir = specifier.startsWith(ImportBlockReader.OWN_DIR_PREFIX)
        && !specifier.slice(ImportBlockReader.OWN_DIR_PREFIX.length).includes(path.posix.sep);
      return isOwnDir ? ImportGroupKind.LOCAL : ImportGroupKind.PROJECT;
    }

    // an alias of the project's import map is a project import, any other bare name a package
    const isAlias = specifier.startsWith(ImportBlockReader.ALIAS_PREFIX);
    return isAlias ? ImportGroupKind.PROJECT : ImportGroupKind.THIRD_PARTY;
  }


  /**
   * Read the specifier a `require` call names.
   *
   * @param {AstNode | null | undefined} node - Expression to read.
   * @returns {string | null} Specifier the call names, or `null` for anything that is not such a call.
   */
  static requiredSpecifier(node) {
    // a member read of the module, as in `require("x").y`, imports from the same module
    const call = node?.type === NodeType.MEMBER_EXPRESSION ? node.object : node;
    const isRequire = call?.type === NodeType.CALL_EXPRESSION && call.arguments.length === 1
      && SyntaxShapes.nameOf(call.callee) === ImportBlockReader.REQUIRE;
    const first = isRequire && call?.type === NodeType.CALL_EXPRESSION ? call.arguments[0] : null;
    return first?.type === NodeType.LITERAL && typeof first.value === "string" ? first.value : null;
  }


  /**
   * Read the names an import declaration binds.
   *
   * @param {NodeOf<"ImportDeclaration">} statement - Import declaration.
   * @returns {Array<[ string, string ]>} Pairs of the exported name and the bound name; a default or namespace
   *   import pairs the bound name with itself.
   */
  static #importedNames(statement) {
    return statement.specifiers.map((specifier) => {
      // guard: a default and a namespace import take the module under the bound name alone
      if (specifier.type !== NodeType.IMPORT_SPECIFIER) {
        return [ specifier.local.name, specifier.local.name ];
      }
      const { imported } = specifier;
      const taken = imported.type === NodeType.IDENTIFIER ? imported.name : String(imported.value);
      return [ taken, specifier.local.name ];
    });
  }


  /**
   * Read the names one entry of a destructured `require` binds.
   *
   * @param {NodeOf<"Property" | "RestElement">} entry - Property of the pattern, or its rest element.
   * @returns {[ string, string ]} The property read and the bound name; empty for a shape that names none.
   */
  static #requiredPair(entry) {
    // guard: a rest element takes what is left under one name
    if (entry.type !== NodeType.PROPERTY) {
      const rest = SyntaxShapes.nameOf(entry.argument) ?? "";
      return [ rest, rest ];
    }

    // a default wraps the name the property is bound to
    const { value } = entry;
    const bound = value.type === NodeType.ASSIGNMENT_PATTERN ? value.left : value;
    return [ SyntaxShapes.nameOf(entry.key) ?? "", SyntaxShapes.nameOf(bound) ?? "" ];
  }


  /**
   * Read the names a CommonJS declaration binds from the module it requires.
   *
   * @param {NodeOf<"VariableDeclarator">} declarator - Declarator initialised by `require`.
   * @returns {Array<[ string, string ]>} Pairs of the property read and the bound name.
   */
  static #requiredNames(declarator) {
    // guard: a plain binding takes the whole module under one name
    if (declarator.id.type !== NodeType.OBJECT_PATTERN) {
      const whole = SyntaxShapes.nameOf(declarator.id) ?? "";
      return [ [ whole, whole ] ];
    }
    return declarator.id.properties.map(ImportBlockReader.#requiredPair);
  }


  /**
   * Turn a top-level statement into an entry of the import block.
   *
   * @param {AstNode} statement - Top-level statement.
   * @returns {ImportEntry | null} The entry, or `null` for a statement that imports nothing.
   */
  static entryOf(statement) {
    const span = { startLine: statement.loc.start.line, endLine: statement.loc.end.line };
    switch (statement.type) {
      // a module import
      case NodeType.IMPORT_DECLARATION: {
        const specifier = String(statement.source?.value ?? "");
        const names = ImportBlockReader.#importedNames(statement);
        const listed = statement.specifiers.filter((item) => item.type === NodeType.IMPORT_SPECIFIER);
        return new ImportEntry(ImportBlockReader.classify(specifier), specifier, span, {
          names,
          isSideEffect: names.length === 0,
          isNamespace: statement.specifiers.some((item) => item.type === NodeType.IMPORT_NAMESPACE_SPECIFIER),
          nameLines: listed.map((item) => item.loc.start.line),
        });
      }

      // a re-export of a whole module, or of names of one
      case NodeType.EXPORT_ALL:
        return new ImportEntry(ImportGroupKind.REEXPORT,
                               String(statement.source?.value ?? ""),
                               span,
                               { isWildcard: true });

      case NodeType.EXPORT_NAMED:
        return statement.source === null || statement.source === undefined
          ? null
          : new ImportEntry(ImportGroupKind.REEXPORT, String(statement.source.value), span);

      // a CommonJS import: one binding initialised by `require`
      case NodeType.VARIABLE_DECLARATION: {
        const specifier = statement.declarations.length === 1
          ? ImportBlockReader.requiredSpecifier(statement.declarations[0].init)
          : null;
        const target = statement.declarations[0].id;

        // guard: a declaration that requires nothing is code
        if (specifier === null) {
          return null;
        }
        const bound = target.type === NodeType.OBJECT_PATTERN ? target.properties : [];
        return new ImportEntry(ImportBlockReader.classify(specifier), specifier, span, {
          names: ImportBlockReader.#requiredNames(statement.declarations[0]),
          nameLines: bound.map((property) => property.loc.start.line),
        });
      }

      // a CommonJS import made for its effects
      case NodeType.EXPRESSION_STATEMENT: {
        const specifier = ImportBlockReader.requiredSpecifier(statement.expression);
        // guard: a statement that requires nothing is code
        if (specifier === null) {
          return null;
        }
        return new ImportEntry(ImportBlockReader.classify(specifier), specifier, span, { isSideEffect: true });
      }

      // nothing else imports
      default:
        return null;
    }
  }


  /**
   * Collect the entries the statements at the top of the file make up.
   */
  #readStatements() {
    for (const statement of this.#source.ast.body) {
      // guard: a directive such as `"use strict"` is neither an import nor code
      if (statement.type === NodeType.EXPRESSION_STATEMENT && typeof statement.directive === "string") {
        continue;
      }

      // the first statement that imports nothing ends the block
      const entry = ImportBlockReader.entryOf(statement);
      if (entry === null) {
        this.firstCodeLine ??= statement.loc.start.line;
        continue;
      }

      // an import below that statement is read all the same, and kept apart from the block
      if (this.firstCodeLine === null) {
        this.entries.push(entry);
      }
      else if (entry.group !== ImportGroupKind.REEXPORT) {
        this.lateEntries.push(entry);
      }
    }
  }


  /**
   * Read the tags of a type-only import block.
   *
   * @param {string} text - Text of the block, between its delimiters.
   * @param {number} startLine - Line the block opens on.
   * @returns {Array<{ specifier: string, names: string[], line: number }>} Each tag with the module it names, the
   *   names it binds and its line.
   */
  static #readTags(text, startLine) {
    return [ ...text.matchAll(ImportBlockReader.TYPE_IMPORT_RE) ].map((match) => ({
      specifier: match[2],
      names: [ ...match[1].matchAll(ImportBlockReader.TYPE_NAME_RE) ].map((found) => found[1]),
      line: startLine + text.slice(0, match.index).split(SourceFile.LINE_BREAK_RE).length - 1,
    }));
  }


  /**
   * Collect the type-only import blocks that stand above the first code line.
   */
  #readTypeBlocks() {
    for (const comment of this.#source.comments) {
      // guard: only a standalone block of `@import` tags above the code is part of the import block
      const isAboveCode = this.firstCodeLine === null || comment.startLine < this.firstCodeLine;
      const isTypeBlock = comment.isDoc && comment.isStandalone
        && ImportBlockReader.TYPE_BLOCK_RE.test(comment.text);
      if (!isAboveCode || !isTypeBlock) {
        continue;
      }
      const span = { startLine: comment.startLine, endLine: comment.endLine };
      const tags = ImportBlockReader.#readTags(comment.text, comment.startLine);
      /** @type {Array<[ string, string ]>} */
      const names = tags.map((tag) => [ tag.specifier, tag.specifier ]);
      this.entries.push(new ImportEntry(ImportGroupKind.TYPE_ONLY, "", span, { names, tags }));
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rules about the import block of a module: its order, its blank lines and the form of each import.
 */
class ImportBlockCheck extends BaseCheck
{
  /**
   * Name of each import block in a finding.
   *
   * @type {ReadonlyMap<number, string>}
   */
  static GROUP_NAMES = new Map([
    [ ImportGroupKind.REEXPORT, "re-export" ],
    [ ImportGroupKind.NODE, "node" ],
    [ ImportGroupKind.THIRD_PARTY, "third-party" ],
    [ ImportGroupKind.PROJECT, "project" ],
    [ ImportGroupKind.LOCAL, "local" ],
    [ ImportGroupKind.TYPE_ONLY, "type-only" ],
  ]);

  /**
   * Blocks whose multi-name imports are written one name per line.
   *
   * @type {ReadonlySet<number>}
   */
  static MULTI_LINE_GROUPS = new Set([ ImportGroupKind.PROJECT, ImportGroupKind.LOCAL ]);

  /**
   * Blocks whose imports stay on one line.
   *
   * @type {ReadonlySet<number>}
   */
  static ONE_LINE_GROUPS = new Set([ ImportGroupKind.NODE, ImportGroupKind.THIRD_PARTY ]);

  // Pattern of the file name of a directory's public surface.
  static INDEX_FILE_RE = /^index\.(?:js|mjs|cjs)$/;

  // Pattern of a specifier that names a JavaScript file.
  static SCRIPT_FILE_RE = /\.(?:js|mjs|cjs)$/;

  // Pattern of a separator line, and of the text of a comment that instructs a tool.
  static SEPARATOR_RE = /^\/\/ ---/;
  // Pattern of the text of a comment that instructs a tool.
  static DIRECTIVE_RE = /^\s*(?:waiver:|noinspection\b|eslint-|@ts-)/;

  // Number of blank lines between two blocks, and between the import block and the code.
  static BLOCK_GAP = 1;
  // Number of blank lines between the import block and the code.
  static CODE_GAP = 2;

  /**
   * Blocks whose entries import a module at run time.
   *
   * @type {ReadonlySet<number>}
   */
  static REAL_GROUPS = new Set([
    ImportGroupKind.NODE,
    ImportGroupKind.THIRD_PARTY,
    ImportGroupKind.PROJECT,
    ImportGroupKind.LOCAL,
  ]);

  // Setting that lists the import aliases a project declares.
  static KEY_ALIASES = "allowed_import_aliases";

  /**
   * Import block of the file under check.
   *
   * @type {ImportBlockReader}
   */
  #block;


  /**
   * Bind the rule to a file and read its import block.
   *
   * @param {ConstructorParameters<typeof BaseCheck>} args - File, settings and waivers, as the base class takes
   *   them.
   */
  constructor(...args) {
    // call parent with the file, the settings and the waivers
    super(...args);

    // every rule below reads the same block
    this.#block = new ImportBlockReader(this._source);
  }


  /**
   * Whether the settings switch the rules on.
   *
   * @override
   * @type {boolean}
   */
  get isEnabled() {
    return this._config.check_imports !== false;
  }


  /**
   * Whether the file under check is the public surface of its directory.
   *
   * @type {boolean}
   */
  get #isIndexFile() {
    return ImportBlockCheck.INDEX_FILE_RE.test(path.basename(this._source.filePath));
  }


  /**
   * Check the blank line between the header comment of the file and its first import.
   */
  #checkHeaderSpacing() {
    // the header is the run of line comments the file opens with, below a hashbang line if there is one
    const first = this.#block.entries[0];
    let headerEnd = this._source.lineText(1).startsWith("#!") ? 1 : 0;
    const headerStart = headerEnd + 1;
    while (this._source.isCommentOnly(headerEnd + 1) && this._source.lineCommentAt(headerEnd + 1) !== null) {
      headerEnd += 1;
    }

    // guard: no header, or a comment run that is a waiver glued to the first import
    const header = this._source.lineCommentAt(headerEnd);
    const isDirective = header !== null && ImportBlockCheck.DIRECTIVE_RE.test(header.text);
    if (headerEnd < headerStart || isDirective) {
      return;
    }

    // a module documentation block may stand between the header and the imports; the gap is measured below it
    let gapStart = headerEnd;
    for (const comment of this._source.comments) {
      const isModuleDoc = comment.isBlock && comment.isStandalone && comment.startLine > gapStart
        && comment.endLine < first.startLine
        && this._source.countBlankBetween(gapStart, comment.startLine) === comment.startLine - gapStart - 1;
      if (isModuleDoc) {
        gapStart = comment.endLine;
        break;
      }
    }

    // only blank lines count; anything else between the header and the first import ends the gap
    let found = 0;
    while (gapStart + found + 1 < first.startLine && this._source.isBlank(gapStart + found + 1)) {
      found += 1;
    }
    if (found !== ImportBlockCheck.BLOCK_GAP) {
      this._report(first.startLine, Messages.IDS.IMPORT_HEADER_GAP, { found });
    }
  }


  /**
   * Check that the blocks follow each other in the canonical order.
   */
  #checkOrder() {
    /** @type {number} */
    let floor = ImportGroupKind.REEXPORT;
    for (const entry of this.#block.entries) {
      // a block below the highest one seen so far is the backwards step the rule forbids
      if (entry.group < floor) {
        const { GROUP_NAMES } = ImportBlockCheck;
        const names = { group: GROUP_NAMES.get(entry.group) ?? "", floor: GROUP_NAMES.get(floor) ?? "" };
        this._report(entry.startLine, Messages.IDS.IMPORT_ORDER, names);
      }
      floor = Math.max(floor, entry.group);
    }
  }


  /**
   * Check that exactly one blank line separates two different blocks.
   */
  #checkBlockGaps() {
    for (const [ idx, entry ] of this.#block.entries.entries()) {
      // guard: spacing is prescribed at a block boundary only
      const prev = idx > 0 ? this.#block.entries[idx - 1] : null;
      if (prev === null || prev.group === entry.group) {
        continue;
      }

      // the boundary carries one blank line, never none and never more
      const found = this._source.countBlankBetween(prev.endLine, entry.startLine);
      const group = ImportBlockCheck.GROUP_NAMES.get(entry.group) ?? "";
      if (found === 0) {
        this._report(entry.startLine, Messages.IDS.IMPORT_GAP_MISSING, { group });
      }
      else if (found > ImportBlockCheck.BLOCK_GAP) {
        this._report(entry.startLine, Messages.IDS.IMPORT_GAP_EXTRA, { found, group });
      }
    }
  }


  /**
   * Check that two blank lines separate the import block from the code below it.
   */
  #checkCodeGap() {
    // guard: a file of imports only has no code to be set apart from
    if (this.#block.firstCodeLine === null) {
      return;
    }

    // the gap ends at the first line that is not blank: a separator, a comment or the code itself
    const lastLine = this.#block.entries[this.#block.entries.length - 1].endLine;
    let found = 0;
    while (this._source.isBlank(lastLine + found + 1) && lastLine + found + 1 < this.#block.firstCodeLine) {
      found += 1;
    }
    if (found !== ImportBlockCheck.CODE_GAP) {
      this._report(lastLine + found + 1, Messages.IDS.IMPORT_CODE_GAP, { found });
    }
  }


  /**
   * Check the form of one import: its lines, its names and its specifier.
   *
   * @param {ImportEntry} entry - Entry to judge.
   */
  #checkEntry(entry) {
    // a re-export of everything belongs to the public surface of a directory
    const line = entry.startLine;
    if (entry.isWildcard && !this.#isIndexFile) {
      this._report(line, Messages.IDS.WILDCARD_REEXPORT);
    }
    if (entry.isSideEffect) {
      this._reportUnlessWaived(line, Messages.IDS.SIDE_EFFECT_IMPORT);
    }

    // several names from the project go one per line; a built-in or a package stays on one line
    const isOneLine = entry.startLine === entry.endLine;
    const { specifier } = entry;
    const names = entry.names.map(([ exported ]) => exported).join(", ");
    if (ImportBlockCheck.MULTI_LINE_GROUPS.has(entry.group) && entry.names.length > 1 && isOneLine) {
      this._report(line, Messages.IDS.IMPORT_MULTI_LINE, { names, specifier });
    }
    if (ImportBlockCheck.ONE_LINE_GROUPS.has(entry.group) && !isOneLine) {
      this._report(line, Messages.IDS.IMPORT_ONE_LINE, { specifier });
    }

    // a list wrapped over several lines gives every name a line of its own, between the braces
    const linesAbove = [ entry.startLine, ...entry.nameLines ];
    const isPacked = entry.nameLines.some((nameLine, idx) => nameLine === linesAbove[idx])
      || entry.nameLines.at(-1) === entry.endLine;
    if (ImportBlockCheck.MULTI_LINE_GROUPS.has(entry.group) && !isOneLine && isPacked) {
      this._report(line, Messages.IDS.IMPORT_NAME_PER_LINE, { specifier });
    }

    // the whole of a project module is never bound under one name
    if (entry.isNamespace && ImportBlockCheck.MULTI_LINE_GROUPS.has(entry.group)) {
      this._reportUnlessWaived(line, Messages.IDS.IMPORT_NAMESPACE, { specifier });
    }

    // a renamed import is a local alias
    for (const [ exported, bound ] of entry.names) {
      if (exported !== bound && entry.group !== ImportGroupKind.TYPE_ONLY) {
        this._reportUnlessWaived(line, Messages.IDS.RENAMED_IMPORT, { exported, bound });
      }
    }
    this.#checkSpecifier(entry);
  }


  /**
   * Check the module specifier of one import.
   *
   * @param {ImportEntry} entry - Entry to judge.
   */
  #checkSpecifier(entry) {
    // a built-in module is always named with its prefix
    const { specifier, startLine } = entry;
    if (ImportBlockReader.BUILTIN_NAMES.has(specifier) && !specifier.startsWith(ImportBlockReader.NODE_PREFIX)) {
      this._report(startLine, Messages.IDS.BUILTIN_NO_PREFIX, { specifier });
    }

    // an alias of an import map is used only when the settings declare it
    const listed = this._config[ImportBlockCheck.KEY_ALIASES];
    /** @type {unknown[]} */
    const aliases = Array.isArray(listed) ? listed : [];
    const isAlias = specifier.startsWith(ImportBlockReader.ALIAS_PREFIX);
    if (isAlias && !aliases.some((alias) => typeof alias === "string" && specifier.startsWith(alias))) {
      this._report(startLine, Messages.IDS.IMPORT_ALIAS, { specifier });
    }

    // guard: only a path specifier has an extension and a directory to judge
    if (!ImportBlockReader.PATH_SPECIFIER_RE.test(specifier)) {
      return;
    }
    if (path.posix.extname(specifier) === "") {
      this._report(startLine, Messages.IDS.SPECIFIER_NO_EXTENSION, { specifier });
      return;
    }

    // another directory is entered through its index file, the module's own directory never is
    const isIndex = ImportBlockCheck.INDEX_FILE_RE.test(path.posix.basename(specifier));
    const isScript = ImportBlockCheck.SCRIPT_FILE_RE.test(specifier);
    const isIndexRuleOn = this._config.check_index_imports !== false;
    if (isIndexRuleOn && entry.group === ImportGroupKind.PROJECT && isScript && !isIndex) {
      this._reportUnlessWaived(startLine, Messages.IDS.IMPORT_PAST_INDEX, { specifier });
    }
    if (entry.group === ImportGroupKind.LOCAL && isIndex) {
      this._reportUnlessWaived(startLine, Messages.IDS.IMPORT_OWN_INDEX, { specifier });
    }
  }


  /**
   * Check that no import is deferred into the code.
   */
  #checkDeferred() {
    for (const node of this._source.nodes) {
      // a dynamic import is deferred wherever it stands
      if (node.type === NodeType.IMPORT_EXPRESSION) {
        this._reportUnlessWaived(node.loc.start.line, Messages.IDS.DYNAMIC_IMPORT);
      }

      // a `require` call inside a function is the CommonJS spelling of the same
      const isLocalRequire = node.type === NodeType.CALL_EXPRESSION
        && SyntaxShapes.nameOf(node.callee) === ImportBlockReader.REQUIRE
        && this._source.functionAround(node) !== null;
      if (isLocalRequire) {
        this._reportUnlessWaived(node.loc.start.line, Messages.IDS.LOCAL_IMPORT);
      }
    }
  }


  /**
   * Check that no import stands below the first statement of code.
   */
  #checkPlacement() {
    for (const entry of this.#block.lateEntries) {
      this._reportUnlessWaived(entry.startLine, Messages.IDS.IMPORT_BELOW_CODE);
    }
  }


  /**
   * Check that no module is imported by two declarations, nor by two tags of the type-only block.
   */
  #checkDuplicates() {
    // the declarations, wherever they stand
    const declared = new Map();
    for (const entry of [ ...this.#block.entries, ...this.#block.lateEntries ]) {
      // guard: a re-export and the type-only block import nothing at run time
      if (!ImportBlockCheck.REAL_GROUPS.has(entry.group)) {
        continue;
      }
      const { specifier, startLine } = entry;
      if (declared.has(specifier)) {
        this._report(startLine, Messages.IDS.IMPORT_DUPLICATE_MODULE, { specifier, first: declared.get(specifier) });
      }
      else {
        declared.set(specifier, startLine);
      }
    }

    // the tags of the type-only block
    const tagged = new Map();
    for (const { specifier, line } of this.#block.entries.flatMap((entry) => entry.tags)) {
      if (tagged.has(specifier)) {
        this._report(line, Messages.IDS.IMPORT_DUPLICATE_MODULE, { specifier, first: tagged.get(specifier) });
      }
      else {
        tagged.set(specifier, line);
      }
    }
  }


  /**
   * Check that the type-only imports stand in one block, its tags in the order of the import blocks.
   */
  #checkTypeBlocks() {
    const blocks = this.#block.entries.filter((entry) => entry.group === ImportGroupKind.TYPE_ONLY);
    for (const [ idx, block ] of blocks.entries()) {
      // every tag goes into the first block
      if (idx > 0) {
        this._report(block.startLine, Messages.IDS.IMPORT_TYPE_BLOCK_SPLIT);
      }

      // inside a block a tag never steps back to an earlier group
      /** @type {number} */
      let floor = ImportGroupKind.REEXPORT;
      for (const tag of block.tags) {
        const group = ImportBlockReader.classify(tag.specifier);
        if (group < floor) {
          const { GROUP_NAMES } = ImportBlockCheck;
          const names = { group: GROUP_NAMES.get(group) ?? "", floor: GROUP_NAMES.get(floor) ?? "" };
          this._report(tag.line, Messages.IDS.IMPORT_TYPE_ORDER, names);
        }
        floor = Math.max(floor, group);
      }
    }
  }


  /**
   * Check that no separator and no comment stands inside the import block.
   */
  #checkInterior() {
    const first = this.#block.entries[0].startLine;
    const last = this.#block.entries[this.#block.entries.length - 1].endLine;
    for (const comment of this._source.comments) {
      // guard: a comment outside the block, the type-only block itself, and a waiver or a tooling directive
      const isInside = comment.startLine >= first && comment.endLine <= last;
      const isTypeBlock = comment.isDoc && ImportBlockReader.TYPE_BLOCK_RE.test(comment.text);
      if (!isInside || isTypeBlock || ImportBlockCheck.DIRECTIVE_RE.test(comment.text)) {
        continue;
      }

      // a separator divides sections, and the imports are one section
      const isSeparator = ImportBlockCheck.SEPARATOR_RE.test(this._source.lineText(comment.startLine).trimStart());
      this._report(comment.startLine, isSeparator ? Messages.IDS.IMPORT_SEPARATOR : Messages.IDS.IMPORT_COMMENT);
    }
  }


  /**
   * Look for every problem of the import block.
   *
   * @override
   */
  run() {
    // deferred and misplaced imports are judged even in a file with no import block
    this.#checkDeferred();
    this.#checkPlacement();
    this.#checkDuplicates();

    // guard: no import block, nothing else to judge
    if (this.#block.entries.length === 0) {
      return;
    }
    this.#checkHeaderSpacing();
    this.#checkOrder();
    this.#checkBlockGaps();
    this.#checkTypeBlocks();
    this.#checkInterior();
    for (const entry of this.#block.entries) {
      this.#checkEntry(entry);
    }
    this.#checkCodeGap();
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a name used only in types is imported in the type-only block, and a name used as a value is not.
 *
 * A name an import declaration binds, which no code of the file refers to and a documentation block mentions,
 * belongs in an `@import` tag. A name an `@import` tag binds, which the code refers to and the file declares
 * nowhere, has no value at run time and belongs in an import declaration.
 */
class TypeOnlyImportCheck extends BaseCheck
{
  // Fields of a node an identifier hangs on when it names a member rather than a value.
  static NAME_KEYS = new Set([ "property", "key" ]);

  /**
   * Node types whose identifiers bind an import and are no use of it.
   *
   * @type {ReadonlySet<string>}
   */
  static IMPORT_SPECIFIER_TYPES = new Set([
    NodeType.IMPORT_SPECIFIER,
    NodeType.IMPORT_DEFAULT_SPECIFIER,
    NodeType.IMPORT_NAMESPACE_SPECIFIER,
  ]);

  // Pattern that finds the characters a regular expression reads as syntax, and what replaces each.
  static ESCAPE_RE = /[.*+?^${}()|[\]\\]/g;
  // Replacement that puts a backslash in front of a matched character.
  static ESCAPED = "\\$&";

  /**
   * Import block of the file under check.
   *
   * @type {ImportBlockReader}
   */
  #block;


  /**
   * Bind the rule to a file and read its import block.
   *
   * @param {ConstructorParameters<typeof BaseCheck>} args - File, settings and waivers, as the base class takes
   *   them.
   */
  constructor(...args) {
    // call parent with the file, the settings and the waivers
    super(...args);

    // both halves of the rule read the same block
    this.#block = new ImportBlockReader(this._source);
  }


  /**
   * Whether the settings switch the rule on.
   *
   * @override
   * @type {boolean}
   */
  get isEnabled() {
    return this._config.check_imports !== false;
  }


  /**
   * Import declarations of the file, wherever they stand.
   *
   * @type {ImportEntry[]}
   */
  get #declarations() {
    const everywhere = [ ...this.#block.entries, ...this.#block.lateEntries ];
    return everywhere.filter((entry) => ImportBlockCheck.REAL_GROUPS.has(entry.group));
  }


  /**
   * Collect the names the code of the file refers to as values.
   *
   * @returns {Set<string>} Every identifier outside the import declarations that is not the name of a member.
   */
  #collectValueNames() {
    const declarations = this.#declarations;
    const names = new Set();
    for (const node of this._source.nodes) {
      // guard: only an identifier refers to a name
      if (node.type !== NodeType.IDENTIFIER) {
        continue;
      }

      // guard: the declaration that binds an import is not a use of it
      const line = node.loc.start.line;
      const parent = this._source.parentOf(node);
      const isBinding = TypeOnlyImportCheck.IMPORT_SPECIFIER_TYPES.has(parent?.type ?? "")
        || declarations.some((entry) => entry.startLine <= line && line <= entry.endLine);
      if (isBinding) {
        continue;
      }

      // guard: the name of a member is not a reference, unless it is the local side of an exported name
      const isExportName = parent?.type === NodeType.EXPORT_SPECIFIER;
      const isMemberName = TypeOnlyImportCheck.NAME_KEYS.has(this._source.keyOf(node) ?? "")
        && !(parent !== null && "computed" in parent && parent.computed);
      const isLocalSide = parent?.type === NodeType.EXPORT_SPECIFIER && parent.local === node;
      if ((isMemberName || isExportName) && !isLocalSide) {
        continue;
      }
      names.add(node.name);
    }
    return names;
  }


  /**
   * Collect the names the file itself declares.
   *
   * @returns {Set<string>} Every name bound by a variable, a parameter, a function, a class, a `catch` clause or
   *   an import declaration.
   */
  #collectDeclaredNames() {
    const names = new Set(this.#declarations.flatMap((entry) => entry.names.map(([ , bound ]) => bound)));
    for (const node of this._source.nodes) {
      // the targets a node binds: its own name, its parameters, its declared pattern
      const targets = [
        ...(SourceFile.isFunction(node) || SourceFile.isClass(node) ? [ node.id ?? null ] : []),
        ...(SourceFile.isFunction(node) ? node.params : []),
        ...(node.type === NodeType.VARIABLE_DECLARATOR ? [ node.id ] : []),
        ...(node.type === NodeType.CATCH_CLAUSE ? [ node.param ] : []),
      ];
      for (const name of targets.flatMap((target) => SyntaxShapes.bindingNames(target))) {
        names.add(name);
      }
    }
    return names;
  }


  /**
   * Tell whether a documentation block of the file mentions a name.
   *
   * @param {string} name - Name to look for.
   * @returns {boolean} `true` when a documentation block other than the type-only block spells the name as a
   *   whole word.
   */
  #isMentionedInDocs(name) {
    const escaped = name.replace(TypeOnlyImportCheck.ESCAPE_RE, TypeOnlyImportCheck.ESCAPED);
    const pattern = new RegExp(`(?<![\\w$.#])${escaped}(?![\\w$])`);
    const docs = this._source.comments.filter((comment) => comment.isDoc);
    return docs.some((comment) => !ImportBlockReader.TYPE_BLOCK_RE.test(comment.text) && pattern.test(comment.text));
  }


  /**
   * Look for names imported on the wrong side of the type-only block.
   *
   * @override
   */
  run() {
    // a declared import that only the documentation blocks mention
    const valueNames = this.#collectValueNames();
    for (const entry of this.#declarations) {
      for (const [ , name ] of entry.names) {
        if (name !== "" && !valueNames.has(name) && this.#isMentionedInDocs(name)) {
          this._reportUnlessWaived(entry.startLine, Messages.IDS.IMPORT_TYPE_ONLY_NAME, { name });
        }
      }
    }

    // a type-only import the code uses as a value, with no declaration of the name in the file
    const declaredNames = this.#collectDeclaredNames();
    for (const tag of this.#block.entries.flatMap((entry) => entry.tags)) {
      for (const name of tag.names) {
        if (valueNames.has(name) && !declaredNames.has(name)) {
          this._reportUnlessWaived(tag.line, Messages.IDS.IMPORT_TYPE_AS_VALUE, { name });
        }
      }
    }
  }
}


module.exports.ImportEntry = ImportEntry;
module.exports.ImportBlockReader = ImportBlockReader;
module.exports.ImportBlockCheck = ImportBlockCheck;
module.exports.TypeOnlyImportCheck = TypeOnlyImportCheck;
