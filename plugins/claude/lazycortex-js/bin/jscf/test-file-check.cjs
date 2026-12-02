const path = require("node:path");

const { BaseCheck } = require("./base-check.cjs");
const { ImportBlockReader } = require("./imports.cjs");
const { Messages } = require("./messages.cjs");
const { SyntaxShapes } = require("./syntax-shapes.cjs");
const { NodeType } = require("./types.cjs");

/**
 * @import { AstNode, NodeOf } from "./types.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * Rules about the shape of a test file, applied to `*.test.js`, `*.test.mjs` and `*.test.cjs` only.
 *
 * A test file sits under `tests/<module>/`. A test is declared with `test`, never `it`; a `describe` is never
 * nested; no per-test hook is taken from the runner, and the runner-wide `mock` object is not used in a test
 * body. A title is at most 37 characters long, separates subject and variation once, is unique in its
 * `describe` and does not repeat the title of that `describe`. Every `describe` and every test has its comment
 * line above it, every assertion carries a message, and an expected error is described by a validator object.
 */
class TestFileCheck extends BaseCheck
{
  // Pattern of the name of a test file.
  static TEST_FILE_RE = /\.test\.(?:js|mjs|cjs)$/;

  // Name of the directory the tests of a project live under.
  static TESTS_DIR = "tests";

  // Module the runner is imported from, and modules the assertions are.
  static RUNNER_MODULE = "node:test";
  // Modules the assertions are imported from.
  static ASSERT_MODULES = new Set([ "node:assert/strict", "node:assert", "assert/strict", "assert" ]);

  // Names the runner exports that the rules tell apart.
  static DESCRIBE = "describe";
  // Name of the function that declares a test.
  static TEST = "test";
  // Alias of that function, which the canon bans.
  static ALIAS = "it";
  // Name of the runner-wide mock object.
  static MOCK = "mock";
  // Names of the hooks that run around every test.
  static HOOK_NAMES = new Set([ "beforeEach", "afterEach" ]);

  // Members of `describe` and `test` that declare a unit or a test with a run option.
  static MODIFIERS = new Set([ "only", "skip", "todo" ]);

  // Name the assertion module is bound to when the file imports it under no other.
  static DEF_ASSERT = "assert";

  // Longest title of a test, and the text that separates its subject from its variation.
  static MAX_TITLE = 37;
  // Text that separates the subject of a title from its variation.
  static SEPARATOR = ": ";

  // Pattern of the comment text above a `describe`, and above a test.
  static UNIT_COMMENT_RE = /^ Test unit for \S.*\.$/;
  // Pattern of the comment text above a test.
  static TEST_COMMENT_RE = /^ Test that \S.*\.$/;

  // Fewest arguments each assertion takes when its last one is a message.
  static MIN_ARGUMENTS = new Map([
    [ "ok", 2 ],
    [ "fail", 1 ],
    [ "equal", 3 ],
    [ "notEqual", 3 ],
    [ "deepEqual", 3 ],
    [ "notDeepEqual", 3 ],
    [ "strictEqual", 3 ],
    [ "notStrictEqual", 3 ],
    [ "deepStrictEqual", 3 ],
    [ "notDeepStrictEqual", 3 ],
    [ "partialDeepStrictEqual", 3 ],
    [ "match", 3 ],
    [ "doesNotMatch", 3 ],
    [ "throws", 3 ],
    [ "rejects", 3 ],
    [ "doesNotThrow", 2 ],
    [ "doesNotReject", 2 ],
  ]);

  // Assertion the module itself is when it is called, by its method name.
  static BARE_ASSERT = "ok";

  // Assertions that expect an error, and the keys the validator of one names.
  static ERROR_ASSERTS = new Set([ "throws", "rejects" ]);
  // Keys the validator of an expected error names.
  static VALIDATOR_KEYS = Object.freeze([ "name", "message" ]);

  // Pattern of the name of a class, as against a constant that holds a validator.
  static CLASS_NAME_RE = /^[A-Z].*[a-z]/;

  // Pattern that finds the characters a regular expression reads as syntax, and what replaces each.
  static ESCAPE_RE = /[.*+?^${}()|[\]\\]/g;
  // Replacement that puts a backslash in front of a matched character.
  static ESCAPED = "\\$&";

  // Fields of a node an identifier hangs on when it names a member rather than a value.
  static NAME_KEYS = new Set([ "property", "key" ]);

  // Line a finding about the file as a whole is reported on.
  static FILE_LINE = 1;

  /**
   * Line of the first test of each title, by the `describe` call the tests stand in.
   *
   * @type {Map<AstNode, Map<string, number>>}
   */
  #titleLines = new Map();

  /**
   * Name the assertion module is bound to in the file.
   *
   * @type {string}
   */
  #assertName = TestFileCheck.DEF_ASSERT;

  /**
   * Name the runner-wide mock object is bound to in the file, or `null` when the file does not import it.
   *
   * @type {string | null}
   */
  #mockName = null;


  /**
   * Whether the file under check is a test file.
   *
   * @override
   * @type {boolean}
   */
  get isEnabled() {
    return TestFileCheck.TEST_FILE_RE.test(path.basename(this._source.filePath));
  }


  /**
   * Tell what a call declares.
   *
   * @param {NodeOf<"CallExpression">} call - Call expression.
   * @returns {string | null} `describe` for a unit, `test` for a test, or `null` for any other call.
   */
  static #kindOf(call) {
    // `describe.only(…)` and `test.skip(…)` declare what the bare call declares
    const { callee } = call;
    const isModified = callee.type === NodeType.MEMBER_EXPRESSION && !callee.computed
      && TestFileCheck.MODIFIERS.has(SyntaxShapes.nameOf(callee.property) ?? "");
    const base = isModified ? callee.object : callee;
    if (base.type !== NodeType.IDENTIFIER) {
      return null;
    }

    // the alias declares a test as well
    if (base.name === TestFileCheck.DESCRIBE) {
      return TestFileCheck.DESCRIBE;
    }
    return base.name === TestFileCheck.TEST || base.name === TestFileCheck.ALIAS ? TestFileCheck.TEST : null;
  }


  /**
   * Read the title a call is given.
   *
   * @param {NodeOf<"CallExpression">} call - Call that declares a unit or a test.
   * @returns {string | null} The title, or `null` when it is not written out as one string.
   */
  static #titleOf(call) {
    // a plain string
    const first = call.arguments[0] ?? null;
    if (first?.type === NodeType.LITERAL && typeof first.value === "string") {
      return first.value;
    }

    // a template literal with nothing to interpolate reads as a string
    const isPlainTemplate = first?.type === NodeType.TEMPLATE_LITERAL && first.expressions.length === 0;
    return isPlainTemplate ? first.quasis[0].value.cooked ?? null : null;
  }


  /**
   * Find the nearest call of one kind around a node.
   *
   * @param {AstNode} node - Node to look up.
   * @param {string} kind - `describe` or `test`.
   * @returns {NodeOf<"CallExpression"> | null} The innermost enclosing call that declares such a unit or
   *   test, or `null`.
   */
  #enclosingCall(node, kind) {
    for (const ancestor of this._source.listAncestors(node)) {
      if (ancestor.type === NodeType.CALL_EXPRESSION && TestFileCheck.#kindOf(ancestor) === kind) {
        return ancestor;
      }
    }
    return null;
  }


  /**
   * Report a test file that stands outside the test tree, or directly in its root.
   */
  #checkPlacement() {
    // guard: without a project root there is no test tree to place the file in
    const root = this._config.project_root;
    if (typeof root !== "string") {
      return;
    }

    // the path is read from the project root, so a directory above the project never counts
    const dirs = path.relative(root, this._source.filePath).split(path.sep).slice(0, -1);
    if (!dirs.includes(TestFileCheck.TESTS_DIR)) {
      this._reportUnlessWaived(TestFileCheck.FILE_LINE, Messages.IDS.TEST_OUTSIDE_TESTS);
    }
    else if (dirs.at(-1) === TestFileCheck.TESTS_DIR) {
      this._reportUnlessWaived(TestFileCheck.FILE_LINE, Messages.IDS.TEST_IN_ROOT);
    }
  }


  /**
   * Read what the file takes from the runner and from the assertion module, reporting the banned names.
   */
  #readImports() {
    const block = new ImportBlockReader(this._source);
    for (const entry of [ ...block.entries, ...block.lateEntries ]) {
      // the assertion module is bound to one name, whatever the file calls it
      if (TestFileCheck.ASSERT_MODULES.has(entry.specifier) && entry.names.length === 1) {
        this.#assertName = entry.names[0][1];
      }

      // guard: only the runner exports the names the rules ban
      if (entry.specifier !== TestFileCheck.RUNNER_MODULE) {
        continue;
      }
      for (const [ exported, bound ] of entry.names) {
        if (exported === TestFileCheck.ALIAS) {
          this._report(entry.startLine, Messages.IDS.TEST_ALIAS_IT);
        }
        if (TestFileCheck.HOOK_NAMES.has(exported)) {
          this._report(entry.startLine, Messages.IDS.TEST_HOOK, { name: exported });
        }
        if (exported === TestFileCheck.MOCK) {
          this.#mockName = bound;
        }
      }
    }
  }


  /**
   * Report a `describe` or a test that has no comment of its kind directly above it.
   *
   * @param {AstNode} call - Call that declares the unit or the test.
   * @param {RegExp} pattern - Pattern the text of the comment follows.
   * @param {string} findingId - Id of the finding for a missing comment.
   */
  #checkComment(call, pattern, findingId) {
    // guard: only a call that is a statement of its own has a line above it to carry the comment
    const statement = this._source.parentOf(call);
    if (statement === null || statement.type !== NodeType.EXPRESSION_STATEMENT) {
      return;
    }

    // the comment is one line of the run glued above the call; a waiver may stand in the same run
    const line = statement.loc.start.line;
    for (let above = this._source.leadStart(line); above < line; above += 1) {
      const comment = this._source.lineCommentAt(above);
      if (comment !== null && pattern.test(comment.text)) {
        return;
      }
    }
    this._report(line, findingId);
  }


  /**
   * Judge one call that declares a test.
   *
   * @param {NodeOf<"CallExpression">} call - The call.
   */
  #checkTest(call) {
    // guard: a title that is computed cannot be read
    this.#checkComment(call, TestFileCheck.TEST_COMMENT_RE, Messages.IDS.TEST_NO_TEST_COMMENT);
    const title = TestFileCheck.#titleOf(call);
    if (title === null) {
      return;
    }

    // the length, and the one separator between subject and variation
    const line = call.loc.start.line;
    const { length } = title;
    if (length > TestFileCheck.MAX_TITLE) {
      this._report(line, Messages.IDS.TEST_TITLE_LONG, { title, limit: TestFileCheck.MAX_TITLE, length });
    }
    if (title.split(TestFileCheck.SEPARATOR).length > 2) {
      this._report(line, Messages.IDS.TEST_TITLE_SEPARATOR, { title });
    }

    // a title is declared once in its `describe`; tests outside every `describe` share the file
    const unit = this.#enclosingCall(call, TestFileCheck.DESCRIBE);
    const scope = unit ?? this._source.ast;
    const known = this.#titleLines.get(scope) ?? new Map();
    this.#titleLines.set(scope, known);
    if (known.has(title)) {
      this._report(line, Messages.IDS.TEST_TITLE_DUPLICATE, { title, first: known.get(title) });
    }
    else {
      known.set(title, line);
    }

    // guard: without a readable `describe` title there is nothing to repeat
    const owner = unit === null ? null : TestFileCheck.#titleOf(unit);
    if (owner === null || owner === "") {
      return;
    }

    // the class name is spelled as the code spells it, so the match is exact and on a whole word
    const escaped = owner.replace(TestFileCheck.ESCAPE_RE, TestFileCheck.ESCAPED);
    if (new RegExp(`(?<![\\w$-])${escaped}(?![\\w$-])`).test(title)) {
      this._report(line, Messages.IDS.TEST_TITLE_REPEATS, { title, owner });
    }
  }


  /**
   * Tell whether an argument describes an expected error as the canon prescribes.
   *
   * @param {AstNode | undefined} node - Second argument of an error assertion.
   * @returns {boolean} `true` for an object literal that names both keys, and for a value held elsewhere that
   *   cannot be read here; `false` for a class, a pattern, a function, a string and a missing argument.
   */
  static #isValidator(node) {
    switch (node?.type) {
      // the validator written in place names the error class and the message pattern
      case NodeType.OBJECT_EXPRESSION: {
        const keys = node.properties.map(TestFileCheck.#keyNameOf);
        return TestFileCheck.VALIDATOR_KEYS.every((key) => keys.includes(key));
      }

      // a constant may hold a validator, a class name never is one
      case NodeType.IDENTIFIER:
        return !TestFileCheck.CLASS_NAME_RE.test(node.name);

      // a value reached through a member or built by a call cannot be read
      case NodeType.MEMBER_EXPRESSION:
      case NodeType.CALL_EXPRESSION:
        return true;

      // a pattern, a function, a string or nothing at all is not a validator
      default:
        return false;
    }
  }


  /**
   * Read the key one entry of an object literal is written under.
   *
   * @param {NodeOf<"Property" | "SpreadElement">} entry - Property of the literal, or a spread into it.
   * @returns {unknown} The name of an identifier key or the value of a literal key; `null` for a spread and
   *   for any other key.
   */
  static #keyNameOf(entry) {
    // guard: a spread names no key
    if (entry.type !== NodeType.PROPERTY) {
      return null;
    }
    const literal = entry.key.type === NodeType.LITERAL ? entry.key.value : null;
    return entry.key.type === NodeType.IDENTIFIER ? entry.key.name : literal;
  }


  /**
   * Judge one call for an assertion without a message or without a validator.
   *
   * @param {NodeOf<"CallExpression">} call - Call expression.
   */
  #checkAssertion(call) {
    // guard: only the assertion module, called itself or through one of its methods, asserts
    const { callee } = call;
    const isBare = callee.type === NodeType.IDENTIFIER && callee.name === this.#assertName;
    const isMethod = callee.type === NodeType.MEMBER_EXPRESSION && !callee.computed
      && callee.object.type === NodeType.IDENTIFIER && callee.object.name === this.#assertName;
    if (!isBare && !isMethod) {
      return;
    }

    // guard: a method the table does not list, or arguments spread from a list, cannot be counted
    const member = callee.type === NodeType.MEMBER_EXPRESSION ? SyntaxShapes.nameOf(callee.property) : null;
    const method = isBare ? TestFileCheck.BARE_ASSERT : member ?? "";
    const minArguments = TestFileCheck.MIN_ARGUMENTS.get(method);
    const hasSpread = call.arguments.some((argument) => argument.type === NodeType.SPREAD_ELEMENT);
    if (minArguments === undefined || hasSpread) {
      return;
    }

    // the message is the last argument, the validator of an expected error the second
    const line = call.loc.start.line;
    const shown = isBare ? this.#assertName : `${this.#assertName}.${method}`;
    if (call.arguments.length < minArguments) {
      this._report(line, Messages.IDS.TEST_ASSERT_NO_MESSAGE, { call: shown });
    }
    if (TestFileCheck.ERROR_ASSERTS.has(method) && !TestFileCheck.#isValidator(call.arguments[1])) {
      this._report(line, Messages.IDS.TEST_THROWS_VALIDATOR, { call: shown });
    }
  }


  /**
   * Judge one call of the file.
   *
   * @param {NodeOf<"CallExpression">} call - Call expression.
   */
  #checkCall(call) {
    switch (TestFileCheck.#kindOf(call)) {
      // a unit: never inside another, and commented
      case TestFileCheck.DESCRIBE:
        if (this.#enclosingCall(call, TestFileCheck.DESCRIBE) !== null) {
          this._report(call.loc.start.line, Messages.IDS.TEST_NESTED_DESCRIBE);
        }
        this.#checkComment(call, TestFileCheck.UNIT_COMMENT_RE, Messages.IDS.TEST_NO_UNIT_COMMENT);
        break;

      case TestFileCheck.TEST:
        this.#checkTest(call);
        break;

      // any other call may be an assertion
      default:
        this.#checkAssertion(call);
        break;
    }
  }


  /**
   * Report the runner-wide mock object used inside a test.
   *
   * @param {AstNode} node - Identifier that spells the name the object is bound to.
   */
  #checkMockUse(node) {
    // guard: the same word as a member of something else, as in `ctx.mock`, is not the imported object
    const parent = this._source.parentOf(node);
    const isMemberName = TestFileCheck.NAME_KEYS.has(this._source.keyOf(node) ?? "") && parent !== null
      && !("computed" in parent && parent.computed);
    if (isMemberName || this.#enclosingCall(node, TestFileCheck.TEST) === null) {
      return;
    }
    this._report(node.loc.start.line, Messages.IDS.TEST_MOCK_GLOBAL);
  }


  /**
   * Look for everything in a test file that breaks the shape the testing canon gives it.
   *
   * @override
   */
  run() {
    this.#checkPlacement();
    this.#readImports();
    for (const node of this._source.nodes) {
      if (node.type === NodeType.CALL_EXPRESSION) {
        this.#checkCall(node);
      }
      else if (node.type === NodeType.IDENTIFIER && node.name === this.#mockName) {
        this.#checkMockUse(node);
      }
    }
  }
}


module.exports.TestFileCheck = TestFileCheck;
