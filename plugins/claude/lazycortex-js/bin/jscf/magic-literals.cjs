// waiver: the vendored parser is one file kept byte-identical to its release, so it has no index to go through
const acorn = require("../vendor/acorn/acorn.js");

// waiver: bin/ holds entry scripts, not a package; the shared source lister is one, so it has no index
const { SourceTree } = require("../source-tree.cjs");

const { BaseCheck } = require("./base-check.cjs");
const { Messages } = require("./messages.cjs");
const { SourceFile } = require("./source.cjs");
const { SyntaxShapes } = require("./syntax-shapes.cjs");
const { NodeType } = require("./types.cjs");

/**
 * @import { AstNode, FunctionNode, NodeOf } from "./types.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * Reader of the callee-side waiver that lets the callers of a function or a class inline literals.
 *
 * The waiver is a line comment standing alone inside a function body or directly inside a class body, written
 * `// waiver: jscf-external-callers-may-inline-literals -- <reason>`.
 */
class CallersWaiver
{
  // Tag that marks the waiver.
  static TAG = "jscf-external-callers-may-inline-literals";

  // Pattern of a comment text that carries the tag with a reason, and of one that mentions the tag at all.
  static STRICT_RE = /^\s*waiver:\s*jscf-external-callers-may-inline-literals\s*--\s*\S/;
  // Pattern of a comment text that mentions the tag at all.
  static ANY_RE = /waiver:\s*jscf-external-callers-may-inline-literals\b/;

  // Kind of the method definition that is a constructor.
  static KIND_CONSTRUCTOR = "constructor";

  /**
   * Names of the functions and methods whose bodies carry the waiver.
   *
   * @type {Set<string>}
   */
  tails = new Set();

  /**
   * Names of the classes whose bodies carry the waiver directly.
   *
   * @type {Set<string>}
   */
  classes = new Set();

  /**
   * Lines of the comments that carry the tag in a wrong place.
   *
   * @type {number[]}
   */
  misplacedLines = [];

  /**
   * Lines of the comments that carry the tag without a reason.
   *
   * @type {number[]}
   */
  emptyReasonLines = [];


  /**
   * Read the callee-side waivers of one file.
   *
   * @param {SourceFile} source - File to read.
   */
  constructor(source) {
    const scopes = CallersWaiver.#collectScopes(source);
    for (const comment of source.comments) {
      // guard: a comment that does not mention the tag is not a waiver of this kind
      if (comment.isBlock || !CallersWaiver.ANY_RE.test(comment.text)) {
        continue;
      }

      // the tag stands alone on its line and carries a reason
      const line = comment.startLine;
      if (!comment.isLeading) {
        this.misplacedLines.push(line);
        continue;
      }
      if (!CallersWaiver.STRICT_RE.test(comment.text)) {
        this.emptyReasonLines.push(line);
        continue;
      }

      // the innermost body around the tag owns it; a tag outside every body is misplaced
      const owners = scopes.filter((scope) => scope.start <= line && line <= scope.end);
      if (owners.length === 0) {
        this.misplacedLines.push(line);
        continue;
      }
      const owner = owners.reduce((best, scope) => (scope.end - scope.start < best.end - best.start ? scope : best));
      for (const name of owner.names) {
        (owner.isClass ? this.classes : this.tails).add(name);
      }
    }
  }


  /**
   * List the bodies a waiver can stand in.
   *
   * @param {SourceFile} source - File to read.
   * @returns {Array<{ start: number, end: number, isClass: boolean, names: string[] }>} Each function body and
   *   class body with the lines it spans and the names its waiver exempts.
   */
  static #collectScopes(source) {
    const scopes = [];
    for (const node of source.nodes) {
      // a class body exempts the calls made through the class
      const parent = source.parentOf(node);
      if (parent === null) {
        continue;
      }
      if (node.type === NodeType.CLASS_BODY) {
        const owner = SourceFile.isClass(parent) ? parent.id ?? null : null;
        const names = owner !== null ? [ owner.name ] : [];
        scopes.push({ start: node.loc.start.line, end: node.loc.end.line, isClass: true, names });
        continue;
      }

      // guard: only a function with a statement body can hold the comment
      if (!SourceFile.isFunction(node) || node.body.type !== NodeType.BLOCK_STATEMENT) {
        continue;
      }
      const span = { start: node.body.loc.start.line, end: node.body.loc.end.line, isClass: false };
      scopes.push({ ...span, names: CallersWaiver.#namesOf(source, node, parent) });
    }
    return scopes;
  }


  /**
   * Read the names a function is called by.
   *
   * @param {SourceFile} source - File the function belongs to.
   * @param {FunctionNode} node - Function.
   * @param {AstNode} parent - Parent of the function.
   * @returns {string[]} Its own name; for a constructor, the name of its class.
   */
  static #namesOf(source, node, parent) {
    // guard: a function that is not a method is called by its own name, when it has one
    if (parent.type !== NodeType.METHOD_DEFINITION) {
      const own = node.id ?? null;
      return own !== null ? [ own.name ] : [];
    }

    // a constructor is called through the name of its class
    if (parent.kind === CallersWaiver.KIND_CONSTRUCTOR) {
      const body = source.parentOf(parent);
      const classNode = body === null ? null : source.parentOf(body);
      const owner = classNode !== null && SourceFile.isClass(classNode) ? classNode.id ?? null : null;
      return owner !== null ? [ owner.name ] : [];
    }
    const name = SourceFile.memberName(parent);
    return name === null ? [] : [ name ];
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Project-wide facts the magic-literal rule asks about: the identifiers in use and the callee-side waivers.
 */
class ProjectIndex
{
  // Field of a token that holds what the token spells.
  static VALUE_KEY = "value";

  // Labels of the token types that spell a name.
  static NAME_LABELS = new Set([ "name", "privateId" ]);

  // Options the tokenizer and the parser are run with.
  static TOKENIZER_OPTIONS = Object.freeze({ ecmaVersion: "latest", sourceType: "module", allowHashBang: true });

  /**
   * Path under a project root from which a file is never an excluded one beyond the hardcoded set.
   *
   * @type {readonly string[]}
   */
  static NO_EXCLUDES = Object.freeze([]);

  // Identifiers of each project root scanned so far.
  // opt: memoised per root -- valid while no source file of the project changes during one run
  static #identCache = new Map();

  // Callee-side waivers of each project root scanned so far.
  // opt: memoised per root -- valid while no source file of the project changes during one run
  static #waiverCache = new Map();


  /**
   * Collect every name token of the source files under a project root.
   *
   * Notes:
   *   - The first call for a root reads every source file under it and runs `git` as blocking subprocesses to
   *     list them.
   *   - The answer is kept per root for the life of the process: a later call for the same root returns the same
   *     set without reading the files again, so a change to them in between is not seen.
   *
   * @param {string} rootDir - Project root.
   * @returns {Set<string>} Identifiers, private names and keywords that occur in code, comments and strings
   *   left out.
   */
  static identifiersOf(rootDir) {
    // guard: a root scanned before answers from the memo
    const known = ProjectIndex.#identCache.get(rootDir);
    if (known !== undefined) {
      return known;
    }

    // every file contributes what it tokenizes to before its first error
    const names = new Set();
    for (const filePath of SourceTree.listFiles(rootDir, ProjectIndex.NO_EXCLUDES)) {
      try {
        for (const token of acorn.tokenizer(SourceTree.readText(filePath) ?? "", ProjectIndex.TOKENIZER_OPTIONS)) {
          /** @type {unknown} */
          const spelled = Reflect.get(token, ProjectIndex.VALUE_KEY);
          if (ProjectIndex.NAME_LABELS.has(token.type.label) && typeof spelled === "string") {
            names.add(spelled);
          }
          else if (typeof token.type.keyword === "string") {
            names.add(token.type.keyword);
          }
        }
      }
      // a file the tokenizer gives up on keeps the names read so far
      catch (error) {
        // guard: anything but a syntax error is a defect of the checker and travels on
        if (!(error instanceof SyntaxError)) {
          throw error;
        }
      }
    }
    ProjectIndex.#identCache.set(rootDir, names);
    return names;
  }


  /**
   * Collect the callee-side waivers of the source files under a project root.
   *
   * Notes:
   *   - The first call for a root reads every source file under it and runs `git` as blocking subprocesses to
   *     list them.
   *   - The answer is kept per root for the life of the process: a later call for the same root returns the same
   *     sets without reading the files again, so a change to them in between is not seen.
   *
   * @param {string} rootDir - Project root.
   * @returns {{ tails: Set<string>, classes: Set<string> }} Names of the functions and of the classes whose
   *   callers may inline literals.
   */
  static waiversOf(rootDir) {
    // guard: a root scanned before answers from the memo
    const known = ProjectIndex.#waiverCache.get(rootDir);
    if (known !== undefined) {
      return known;
    }

    // only a file that mentions the tag is parsed
    const merged = { tails: new Set(), classes: new Set() };
    for (const filePath of SourceTree.listFiles(rootDir, ProjectIndex.NO_EXCLUDES)) {
      const text = SourceTree.readText(filePath) ?? "";
      if (!text.includes(CallersWaiver.TAG)) {
        continue;
      }
      try {
        const waiver = new CallersWaiver(new SourceFile(text, filePath));
        merged.tails = merged.tails.union(waiver.tails);
        merged.classes = merged.classes.union(waiver.classes);
      }
      // a file that does not parse grants no waiver
      catch (error) {
        // guard: anything but a syntax error is a defect of the checker and travels on
        if (!(error instanceof SyntaxError)) {
          throw error;
        }
      }
    }
    ProjectIndex.#waiverCache.set(rootDir, merged);
    return merged;
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that a number or string with a meaning is declared once, as an enum member or a constant.
 *
 * A literal is judged where a bare value stands on its own: a call argument, the value of an option handed to a
 * call, a comparison, a computed property, a returned value, the right side of a compound assignment and an
 * operand of an arithmetic operation. An operand of `||` or `&&` and a branch of a conditional expression stand
 * where the whole expression stands. The exempt values and contexts are the ones the coding canon lists.
 */
class MagicLiteralCheck extends BaseCheck
{
  // Numbers that are never magic.
  static TRIVIAL_NUMBERS = Object.freeze([ -1, 0, 0.25, 0.5, 1, 2, 4 ]);

  // Strings that are never magic: underscore markers and serializer idioms.
  static TRIVIAL_STRINGS = Object.freeze([ "_", "__", "null", "undefined", "NaN" ]);

  // Pattern of a string made of whitespace and punctuation only, and of one that carries a format placeholder.
  static PUNCT_ONLY_RE = /^[^\p{L}\p{N}_]+$/u;
  // Pattern of a string that carries a format placeholder.
  static PLACEHOLDER_RE = /[{}%]/;

  // Longest literal shown whole in a finding, and what replaces the rest of a longer one.
  static MAX_DISPLAY = 40;
  // Text that stands for the cut part of a long literal in a finding.
  static ELLIPSIS = "...";

  // Operators that compare, and the two that turn a number literal into a signed one.
  static COMPARE_OPERATORS = new Set([ "===", "!==", "==", "!=", "<", "<=", ">", ">=", "in", "instanceof" ]);
  // Operators that turn a number literal into a signed one.
  static SIGN_OPERATORS = new Set([ "-", "+" ]);

  // Assignment operators that set a value rather than combine one.
  static PLAIN_ASSIGNMENTS = new Set([ "=", "??=", "||=", "&&=" ]);

  // Operators the rule reads by name.
  static OP_MINUS = "-";
  // Operator that probes an object for a property.
  static OP_IN = "in";
  // Operator that names the type of a value.
  static OP_TYPEOF = "typeof";

  // Fields of a node a literal can hang on.
  static KEY_ARGUMENTS = "arguments";
  // Field that holds the value of a `return` or of a unary operation.
  static KEY_ARGUMENT = "argument";
  // Field that holds the property of a member access.
  static KEY_PROPERTY = "property";
  // Field that holds the body of a function.
  static KEY_BODY = "body";
  // Field that holds the right side of an operation or of an assignment.
  static KEY_RIGHT = "right";
  // Field that holds the left side of an operation.
  static KEY_LEFT = "left";
  // Field that holds the initializer of a declaration.
  static KEY_INIT = "init";
  // Field that holds the value of a property or of a class field.
  static KEY_VALUE = "value";
  // Field that holds the condition of a conditional expression.
  static KEY_TEST = "test";

  // Logical operators that yield one of their operands, so a literal operand stands where the operation does.
  static CHOICE_OPERATORS = new Set([ "||", "&&", "??" ]);

  /**
   * Node types that call something with arguments.
   *
   * @type {ReadonlySet<string>}
   */
  static CALL_TYPES = new Set([ NodeType.CALL_EXPRESSION, NodeType.NEW_EXPRESSION ]);

  // Name of the option that states a character encoding.
  static ENCODING_OPTION = "encoding";

  // Pattern of a name written in upper snake case, the name of a constant.
  static CONSTANT_NAME_RE = /^_*[A-Z][A-Z0-9_]*$/;

  // Pattern that finds the identifiers a probed property name is made of.
  static IDENT_RE = /[A-Za-z_$#][\w$]*/g;

  // Receivers whose method calls log, and the console methods that do.
  static LOGGER_NAMES = new Set([ "logger", "log" ]);
  // Name of the console object.
  static CONSOLE = "console";
  // Console methods that report rather than print.
  static CONSOLE_METHODS = new Set([ "error", "warn", "info", "debug" ]);

  // Callees every literal inside which is exempt, by the name the call ends in.
  static EXEMPT_CALLEES = new Set([ "RegExp", "require" ]);

  // The call that builds an enum container.
  static ENUM_OWNER = "Object";
  // Method of that object which freezes an enum container.
  static ENUM_BUILDER = "freeze";

  // Callees whose literal arguments are exempt at one position: `<receiver>.<name>` or a bare `<name>`.
  static ARGUMENT_RULES = Object.freeze([
    Object.freeze({ receiver: "Symbol", name: null, index: 0 }),
    Object.freeze({ receiver: "Symbol", name: "for", index: 0 }),
    Object.freeze({ receiver: "URL", name: null, index: null }),
    Object.freeze({ receiver: "URL", name: "parse", index: null }),
    Object.freeze({ receiver: "path", name: "*", index: null }),
    Object.freeze({ receiver: "document", name: "createElement", index: 0 }),
    Object.freeze({ receiver: "*", name: "addEventListener", index: 0 }),
    Object.freeze({ receiver: "*", name: "removeEventListener", index: 0 }),
    Object.freeze({ receiver: "Event", name: null, index: 0 }),
    Object.freeze({ receiver: "describe", name: null, index: 0 }),
    Object.freeze({ receiver: "it", name: null, index: 0 }),
    Object.freeze({ receiver: "test", name: null, index: 0 }),
    Object.freeze({ receiver: "describe", name: "*", index: 0 }),
    Object.freeze({ receiver: "it", name: "*", index: 0 }),
    Object.freeze({ receiver: "test", name: "*", index: 0 }),
    Object.freeze({ receiver: "parseInt", name: null, index: 1 }),
    Object.freeze({ receiver: "Number", name: "parseInt", index: 1 }),
    Object.freeze({ receiver: "*", name: "toString", index: 0 }),
    Object.freeze({ receiver: "JSON", name: "stringify", index: 2 }),
    Object.freeze({ receiver: "process", name: "exit", index: 0 }),
  ]);

  // Word that stands for any receiver or any method in an argument rule.
  static ANY = "*";

  // Calls that probe a property by its name, given as their second argument.
  static PROBE_RULES = Object.freeze([
    Object.freeze({ receiver: "Object", name: "hasOwn" }),
    Object.freeze({ receiver: "Reflect", name: "has" }),
  ]);

  // Names of character encodings, exempt as a direct argument of any call.
  static ENCODINGS = new Set([
    "utf-8",
    "utf8",
    "utf-16le",
    "utf16le",
    "ucs2",
    "ucs-2",
    "ascii",
    "latin1",
    "binary",
    "base64",
    "base64url",
    "hex",
  ]);

  /**
   * Root of the project the file belongs to, or `null` when no package file was found.
   *
   * @type {string | null}
   */
  #projectRoot;

  /**
   * Numbers never reported, the built-in set widened by the settings.
   *
   * @type {Set<number>}
   */
  #trivialNumbers;

  /**
   * Strings never reported, the built-in set widened by the settings.
   *
   * @type {Set<string>}
   */
  #trivialStrings;


  /**
   * Bind the rule to a file and merge the allowed values of the settings.
   *
   * @param {ConstructorParameters<typeof BaseCheck>} args - File, settings and waivers, as the base class takes
   *   them.
   */
  constructor(...args) {
    // call parent with the file, the settings and the waivers
    super(...args);

    // the settings widen the built-in sets, they never replace them
    const { allowed_magic_numbers: numbers, allowed_magic_strings: strings, project_root: root } = this._config;
    this.#projectRoot = typeof root === "string" ? root : null;
    this.#trivialNumbers = new Set([
      ...MagicLiteralCheck.TRIVIAL_NUMBERS,
      ...(Array.isArray(numbers) ? numbers.filter((value) => typeof value === "number") : []),
    ]);
    this.#trivialStrings = new Set([
      ...MagicLiteralCheck.TRIVIAL_STRINGS,
      ...(Array.isArray(strings) ? strings.filter((value) => typeof value === "string") : []),
    ]);
  }


  /**
   * Whether the settings switch the rule on.
   *
   * @override
   * @type {boolean}
   */
  get isEnabled() {
    return this._config.check_magic_literal !== false;
  }


  /**
   * Read the name a callee expression ends in.
   *
   * @param {AstNode} callee - Callee of a call or of a `new` expression.
   * @returns {string | null} Name of the function or method, or `null` for a callee with no name.
   */
  static tailOf(callee) {
    // a bare name is its own tail
    if (callee.type === NodeType.IDENTIFIER) {
      return callee.name;
    }

    // a member access ends in its property, unless the property is computed
    return callee.type === NodeType.MEMBER_EXPRESSION && !callee.computed
      ? SyntaxShapes.nameOf(callee.property)
      : null;
  }


  /**
   * Read the name a callee expression starts from.
   *
   * @param {AstNode} callee - Callee of a call or of a `new` expression.
   * @returns {string | null} Name of the object a member access is made on, the name itself for a bare callee,
   *   or `null` for a receiver that is not a plain name.
   */
  static receiverOf(callee) {
    const receiver = callee.type === NodeType.MEMBER_EXPRESSION ? callee.object : callee;
    return receiver.type === NodeType.IDENTIFIER ? receiver.name : null;
  }


  /**
   * Tell whether a call is made through a logger.
   *
   * @param {AstNode} callee - Callee of the call.
   * @returns {boolean} `true` for a method of `logger` or `log`, however the receiver is reached, and for the
   *   console methods that report rather than print.
   */
  static isLoggerCall(callee) {
    // guard: a logger call is a method call
    if (callee.type !== NodeType.MEMBER_EXPRESSION) {
      return false;
    }

    // the console reports through four of its methods; `console.log` stays a finding
    if (MagicLiteralCheck.receiverOf(callee) === MagicLiteralCheck.CONSOLE) {
      return MagicLiteralCheck.CONSOLE_METHODS.has(MagicLiteralCheck.tailOf(callee) ?? "");
    }

    // any hop of the receiver chain named like a logger marks the call
    /** @type {AstNode} */
    let curr = callee.object;
    while (curr.type === NodeType.MEMBER_EXPRESSION) {
      if (MagicLiteralCheck.LOGGER_NAMES.has(SyntaxShapes.nameOf(curr.property) ?? "")) {
        return true;
      }
      curr = curr.object;
    }
    return curr.type === NodeType.IDENTIFIER && MagicLiteralCheck.LOGGER_NAMES.has(curr.name);
  }


  /**
   * Tell whether a rule of the callee tables names a callee.
   *
   * @param {{ receiver: string, name: string | null }} rule - Rule of a callee table.
   * @param {AstNode} callee - Callee of a call or of a `new` expression.
   * @returns {boolean} `true` when the receiver and the method of the callee are the ones the rule names.
   */
  static isRuleMatch(rule, callee) {
    // a rule without a method names a bare callee
    if (rule.name === null) {
      return callee.type === NodeType.IDENTIFIER && callee.name === rule.receiver;
    }

    // guard: a rule with a method names a member access
    if (callee.type !== NodeType.MEMBER_EXPRESSION) {
      return false;
    }
    const isReceiver = rule.receiver === MagicLiteralCheck.ANY
      || MagicLiteralCheck.receiverOf(callee) === rule.receiver;
    return isReceiver && (rule.name === MagicLiteralCheck.ANY || MagicLiteralCheck.tailOf(callee) === rule.name);
  }


  /**
   * Tell whether the receiver of a call is a class whose body carries the callee-side waiver.
   *
   * @param {AstNode} callee - Callee of the call.
   * @param {Set<string>} classes - Names of the waived classes.
   * @returns {boolean} `true` when the call chain starts at such a class or at an instance built from it.
   */
  static isWaivedReceiver(callee, classes) {
    // walk down the chain to the expression it starts from
    /** @type {AstNode} */
    let curr = callee;
    while (curr.type === NodeType.MEMBER_EXPRESSION) {
      curr = curr.object;
    }

    // the chain starts at the class itself, or at a call or construction of it
    const start = curr.type === NodeType.CALL_EXPRESSION || curr.type === NodeType.NEW_EXPRESSION
      ? MagicLiteralCheck.tailOf(curr.callee)
      : MagicLiteralCheck.tailOf(curr);
    return callee.type === NodeType.MEMBER_EXPRESSION && start !== null && classes.has(start);
  }


  /**
   * Tell whether a call exempts a literal found under one of its arguments.
   *
   * @param {NodeOf<"CallExpression" | "NewExpression">} call - Call or `new` expression.
   * @param {AstNode} child - Argument of the call the literal sits in.
   * @param {AstNode} literal - The literal, or the signed number it is part of.
   * @returns {boolean} `true` when the callee is one the canon lists and the literal sits where it exempts.
   */
  #isExemptByCall(call, child, literal) {
    // callees that exempt everything inside their arguments
    const { callee } = call;
    const tail = MagicLiteralCheck.tailOf(callee);
    const isEnum = MagicLiteralCheck.receiverOf(callee) === MagicLiteralCheck.ENUM_OWNER
      && tail === MagicLiteralCheck.ENUM_BUILDER;
    if (MagicLiteralCheck.EXEMPT_CALLEES.has(tail ?? "") || isEnum || MagicLiteralCheck.isLoggerCall(callee)) {
      return true;
    }

    // a callee that waived its own callers, by name or through its class
    if (this.#projectRoot !== null) {
      const waivers = ProjectIndex.waiversOf(this.#projectRoot);
      if (waivers.tails.has(tail ?? "") || MagicLiteralCheck.isWaivedReceiver(callee, waivers.classes)) {
        return true;
      }
    }

    // guard: the remaining rules exempt a literal that is itself an argument
    if (child !== literal) {
      return false;
    }
    const index = call.arguments.findIndex((argument) => argument === child);
    /** @type {(rule: typeof MagicLiteralCheck.ARGUMENT_RULES[number]) => boolean} */
    const isListed = (rule) => (rule.index === null || rule.index === index)
      && MagicLiteralCheck.isRuleMatch(rule, callee);
    const isEncoding = MagicLiteralCheck.ENCODINGS.has(MagicLiteralCheck.#textOf(literal) ?? "");
    return isEncoding || MagicLiteralCheck.ARGUMENT_RULES.some(isListed);
  }


  /**
   * Tell whether an expression is made of literals only.
   *
   * @param {AstNode} node - Operand of an operation.
   * @returns {boolean} `true` for a literal, a template literal and an operation that joins two such operands,
   *   as a long text written one literal per line is.
   */
  static isLiteralText(node) {
    // guard: a literal and a template literal are text by themselves
    if (node.type === NodeType.LITERAL || node.type === NodeType.TEMPLATE_LITERAL) {
      return true;
    }
    return node.type === NodeType.BINARY_EXPRESSION && MagicLiteralCheck.isLiteralText(node.left)
      && MagicLiteralCheck.isLiteralText(node.right);
  }


  /**
   * Tell whether an ancestor of a literal exempts it.
   *
   * @param {AstNode} ancestor - Ancestor to judge.
   * @param {AstNode} child - Node on the path from the literal that hangs on the ancestor.
   * @param {AstNode} literal - The literal, or the signed number it is part of.
   * @returns {boolean} `true` when the ancestor marks the literal as something other than a magic value.
   */
  #isExemptByAncestor(ancestor, child, literal) {
    const key = this._source.keyOf(child);
    switch (ancestor.type) {
      // the message of an error
      case NodeType.THROW_STATEMENT:
        return true;

      // a default value of a parameter or of a destructured option
      case NodeType.ASSIGNMENT_PATTERN:
        return key === MagicLiteralCheck.KEY_RIGHT;

      // the definition of a constant, and the initializer of a class field
      case NodeType.VARIABLE_DECLARATOR:
        return key === MagicLiteralCheck.KEY_INIT && ancestor.id.type === NodeType.IDENTIFIER
          && MagicLiteralCheck.CONSTANT_NAME_RE.test(ancestor.id.name);

      case NodeType.PROPERTY_DEFINITION:
        return key === MagicLiteralCheck.KEY_VALUE;

      // a character encoding stated as an option
      case NodeType.PROPERTY:
        return key === MagicLiteralCheck.KEY_VALUE && child === literal && !ancestor.computed
          && SyntaxShapes.nameOf(ancestor.key) === MagicLiteralCheck.ENCODING_OPTION
          && MagicLiteralCheck.ENCODINGS.has(MagicLiteralCheck.#textOf(literal) ?? "");

      // an argument of a callee the canon lists
      case NodeType.CALL_EXPRESSION:
      case NodeType.NEW_EXPRESSION:
        return key === MagicLiteralCheck.KEY_ARGUMENTS && this.#isExemptByCall(ancestor, child, literal);

      // no other ancestor exempts
      default:
        return false;
    }
  }


  /**
   * Tell whether a literal stands in a position where a bare value is judged.
   *
   * @param {AstNode} literal - The literal, or the signed number it is part of.
   * @returns {boolean} `true` for the positions the canon applies the rule to.
   */
  #isFlagPosition(literal) {
    // a literal one of whose operations or branches may yield it stands where that whole expression stands
    let judged = literal;
    for (const ancestor of this._source.listAncestors(literal)) {
      const isOperand = ancestor.type === NodeType.LOGICAL_EXPRESSION
        && MagicLiteralCheck.CHOICE_OPERATORS.has(ancestor.operator);
      const isBranch = ancestor.type === NodeType.CONDITIONAL_EXPRESSION
        && this._source.keyOf(judged) !== MagicLiteralCheck.KEY_TEST;
      if (!isOperand && !isBranch) {
        break;
      }
      judged = ancestor;
    }

    // the position is read off what the expression hangs on
    const parent = this._source.parentOf(judged);
    const key = this._source.keyOf(judged);
    if (parent === null) {
      return false;
    }
    switch (parent.type) {
      // the value of an option handed to a call, which is how an argument is passed by name
      case NodeType.PROPERTY: {
        const holder = this._source.parentOf(parent);
        const owner = holder === null ? null : this._source.parentOf(holder);
        return key === MagicLiteralCheck.KEY_VALUE && holder !== null && owner !== null
          && holder.type === NodeType.OBJECT_EXPRESSION && MagicLiteralCheck.CALL_TYPES.has(owner.type)
          && this._source.keyOf(holder) === MagicLiteralCheck.KEY_ARGUMENTS;
      }

      // an argument of a call
      case NodeType.CALL_EXPRESSION:
      case NodeType.NEW_EXPRESSION:
        return key === MagicLiteralCheck.KEY_ARGUMENTS;

      // either side of a comparison, or an operand whose other operand is not literal text or a literal number
      case NodeType.BINARY_EXPRESSION: {
        const other = key === MagicLiteralCheck.KEY_LEFT ? parent.right : parent.left;
        return MagicLiteralCheck.COMPARE_OPERATORS.has(parent.operator) || !MagicLiteralCheck.isLiteralText(other);
      }

      // a computed property, a returned value, the value of an arrow function
      case NodeType.MEMBER_EXPRESSION:
        return key === MagicLiteralCheck.KEY_PROPERTY && parent.computed;

      case NodeType.RETURN_STATEMENT:
        return key === MagicLiteralCheck.KEY_ARGUMENT;

      case NodeType.ARROW_FUNCTION:
        return key === MagicLiteralCheck.KEY_BODY;

      // the right side of an assignment that combines
      case NodeType.ASSIGNMENT_EXPRESSION:
        return key === MagicLiteralCheck.KEY_RIGHT && !MagicLiteralCheck.PLAIN_ASSIGNMENTS.has(parent.operator);

      // a plain assignment, an element of a literal, a property value: the name around it gives the meaning
      default:
        return false;
    }
  }


  /**
   * Tell whether a literal is the string a `typeof` result is compared with.
   *
   * @param {AstNode} literal - The literal.
   * @returns {boolean} `true` when the other side of its comparison is a `typeof` expression.
   */
  #isTypeofOperand(literal) {
    // guard: only a comparison has another side
    const parent = this._source.parentOf(literal);
    if (parent === null || parent.type !== NodeType.BINARY_EXPRESSION) {
      return false;
    }
    const other = parent.left === literal ? parent.right : parent.left;
    return other.type === NodeType.UNARY_EXPRESSION && other.operator === MagicLiteralCheck.OP_TYPEOF;
  }


  /**
   * Tell whether a literal names a property that is probed for.
   *
   * @param {AstNode} literal - The literal.
   * @returns {boolean} `true` for the left side of `in` and for the name given to `Object.hasOwn` or `Reflect.has`.
   */
  #isPropertyProbe(literal) {
    // the left side of the `in` operator
    const parent = this._source.parentOf(literal);
    if (parent === null) {
      return false;
    }
    if (parent.type === NodeType.BINARY_EXPRESSION) {
      return parent.operator === MagicLiteralCheck.OP_IN && parent.left === literal;
    }

    // the second argument of a probing call
    return parent.type === NodeType.CALL_EXPRESSION && parent.arguments[1] === literal
      && MagicLiteralCheck.PROBE_RULES.some((rule) => MagicLiteralCheck.isRuleMatch(rule, parent.callee));
  }


  /**
   * Tell whether a `TMP` marker covers a literal.
   *
   * @param {AstNode} literal - The literal, or the signed number it is part of.
   * @returns {boolean} `true` for a marker on the literal's line, on the line above it, or on the line above any
   *   statement or expression around it.
   */
  #hasTmpCoverage(literal) {
    // the literal's own line and the line above it
    const line = literal.loc.start.line;
    if (this._waivers.isTmpLine(line) || this._waivers.isTmpLine(line - 1)) {
      return true;
    }

    // the line above each construct around the literal
    for (const ancestor of this._source.listAncestors(literal)) {
      if (this._waivers.isTmpLine(ancestor.loc.start.line - 1)) {
        return true;
      }
    }
    return false;
  }


  /**
   * Report a probed property name that occurs nowhere in the project.
   *
   * @param {AstNode} literal - The literal that names the property.
   */
  #checkProbedName(literal) {
    // guard: without a project root there is no index to check the name against
    if (this.#projectRoot === null) {
      return;
    }
    const known = ProjectIndex.identifiersOf(this.#projectRoot);
    const probed = (MagicLiteralCheck.#textOf(literal) ?? "").match(MagicLiteralCheck.IDENT_RE) ?? [];
    const missing = probed.filter((name) => !known.has(name));
    if (missing.length > 0) {
      const names = missing.map((name) => `'${name}'`).join(", ");
      this._report(literal.loc.start.line, Messages.IDS.PROBE_NAME_MISSING, { names });
    }
  }


  /**
   * Tell whether a value is one of the values that are never magic.
   *
   * @param {string | number} value - Value of the literal, with its sign.
   * @returns {boolean} `true` for a trivial number and for an empty, trivial, punctuation-only or placeholder
   *   string.
   */
  #isTrivial(value) {
    // guard: a number is trivial by membership alone
    if (typeof value === "number") {
      return this.#trivialNumbers.has(value);
    }
    return value === "" || this.#trivialStrings.has(value) || MagicLiteralCheck.PUNCT_ONLY_RE.test(value)
      || MagicLiteralCheck.PLACEHOLDER_RE.test(value);
  }


  /**
   * Read the text of a string literal.
   *
   * @param {AstNode} node - Any node.
   * @returns {string | null} Text a literal holds; `null` for any other node and any other literal.
   */
  static #textOf(node) {
    return node.type === NodeType.LITERAL && typeof node.value === "string" ? node.value : null;
  }


  /**
   * Judge one literal of the tree.
   *
   * @param {NodeOf<"Literal">} node - A literal node.
   */
  #checkLiteral(node) {
    // guard: only strings and numbers can be magic; a regular expression is a pattern, not a value
    const raw = node.value;
    if ((typeof raw !== "string" && typeof raw !== "number") || node.regex !== undefined) {
      return;
    }

    // a sign in front of a number belongs to the number
    const parent = this._source.parentOf(node);
    const signed = typeof raw === "number" && parent !== null && parent.type === NodeType.UNARY_EXPRESSION
      && MagicLiteralCheck.SIGN_OPERATORS.has(parent.operator)
      ? parent
      : null;
    const literal = signed ?? node;
    const value = signed !== null && signed.operator === MagicLiteralCheck.OP_MINUS ? -Number(raw) : raw;

    // guard: a trivial value, a position that is not judged, or the operand of `typeof`
    if (this.#isTrivial(value) || !this.#isFlagPosition(literal) || this.#isTypeofOperand(literal)) {
      return;
    }

    // guard: an ancestor that marks the literal as a message, a default, a constant or a listed argument
    /** @type {AstNode} */
    let child = literal;
    for (const ancestor of this._source.listAncestors(literal)) {
      if (this.#isExemptByAncestor(ancestor, child, literal)) {
        return;
      }
      child = ancestor;
    }

    // guard: the author exempted the line, or marked the code as temporary
    if (this._waivers.has(node.loc.start.line) || this.#hasTmpCoverage(literal)) {
      return;
    }

    // a probed property name is validated against the project instead of being reported as magic
    if (typeof value === "string" && this.#isPropertyProbe(literal)) {
      this.#checkProbedName(literal);
      return;
    }
    this._report(node.loc.start.line, Messages.IDS.MAGIC_LITERAL, { literal: MagicLiteralCheck.displayOf(value) });
  }


  /**
   * Spell a literal the way a finding shows it.
   *
   * @param {string | number} value - Value of the literal, with its sign.
   * @returns {string} The value as source text, a long string shown by its opening characters.
   */
  static displayOf(value) {
    const isLong = typeof value === "string" && value.length > MagicLiteralCheck.MAX_DISPLAY;
    const shown = isLong ? `${value.slice(0, MagicLiteralCheck.MAX_DISPLAY)}${MagicLiteralCheck.ELLIPSIS}` : value;
    return JSON.stringify(shown);
  }


  /**
   * Report the callee-side waivers of the file that are malformed or misplaced.
   */
  #checkCallersWaivers() {
    const waiver = new CallersWaiver(this._source);
    for (const line of waiver.misplacedLines) {
      this._report(line, Messages.IDS.CALLERS_WAIVER_MISPLACED);
    }
    for (const line of waiver.emptyReasonLines) {
      this._report(line, Messages.IDS.CALLERS_WAIVER_NO_REASON);
    }
  }


  /**
   * Look for magic literals and for malformed callee-side waivers.
   *
   * @override
   */
  run() {
    this.#checkCallersWaivers();
    for (const node of this._source.nodes) {
      if (node.type === NodeType.LITERAL) {
        this.#checkLiteral(node);
      }
    }
  }
}


module.exports.CallersWaiver = CallersWaiver;
module.exports.ProjectIndex = ProjectIndex;
module.exports.MagicLiteralCheck = MagicLiteralCheck;
