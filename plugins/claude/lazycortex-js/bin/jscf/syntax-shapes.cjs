const { NodeType } = require("./types.cjs");

/**
 * @import { SourceFile } from "./source.cjs"
 * @import { AstNode, NodeOf } from "./types.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * Reader of the syntax-tree shapes several rules ask about: bound names, exports, frozen values and type names.
 */
class SyntaxShapes
{
  // Receiver and method of the call that freezes a value.
  static FREEZE_OWNER = "Object";
  // Method of that receiver which freezes a value.
  static FREEZE_METHOD = "freeze";

  // Names a CommonJS file exports through.
  static MODULE = "module";
  // Name of the object a CommonJS file exports through.
  static EXPORTS = "exports";

  // Pattern of a tag that defines a type, capturing whether it is a typedef or a callback.
  static TYPE_TAG_RE = /@(typedef|callback)\b/g;

  // Pattern of the name that opens a text.
  static LEADING_NAME_RE = /^\s*([\w$]+)/;

  // Brackets that open and close the type of a typedef.
  static BRACE_OPEN = "{";
  // Bracket that closes the type of a typedef.
  static BRACE_CLOSE = "}";


  /**
   * Read the name a node spells.
   *
   * @param {AstNode | null | undefined} node - Any node, or none.
   * @returns {string | null} The name of an identifier or of a private name, without its `#`; `null` for
   *   anything else.
   */
  static nameOf(node) {
    const isName = node?.type === NodeType.IDENTIFIER || node?.type === NodeType.PRIVATE_IDENTIFIER;
    return isName ? node.name : null;
  }


  /**
   * Unwrap the declaration an export statement carries.
   *
   * @param {AstNode} statement - Top-level statement.
   * @returns {AstNode} The exported declaration, or the statement itself when it exports none.
   */
  static declarationOf(statement) {
    if (statement.type === NodeType.EXPORT_NAMED || statement.type === NodeType.EXPORT_DEFAULT) {
      return statement.declaration ?? statement;
    }
    return statement;
  }


  /**
   * List the names one entry of an object pattern declares.
   *
   * @param {NodeOf<"Property" | "RestElement">} entry - Property of the pattern, or its rest element.
   * @returns {string[]} The names the value of the property binds, or the rest element itself.
   */
  static #boundBy(entry) {
    return SyntaxShapes.bindingNames(entry.type === NodeType.PROPERTY ? entry.value : entry);
  }


  /**
   * List the names a binding pattern declares.
   *
   * @param {AstNode | null | undefined} pattern - Target of a declaration, a parameter or an element of either.
   * @returns {string[]} The names, in source order; empty for a hole of an array pattern.
   */
  static bindingNames(pattern) {
    switch (pattern?.type) {
      // a plain name
      case NodeType.IDENTIFIER:
        return [ pattern.name ];

      // a destructured object: each property binds its value, a rest element its argument
      case NodeType.OBJECT_PATTERN:
        return pattern.properties.flatMap(SyntaxShapes.#boundBy);

      // a destructured array
      case NodeType.ARRAY_PATTERN:
        return pattern.elements.flatMap((element) => SyntaxShapes.bindingNames(element));

      // a default value and a rest element wrap the pattern that binds
      case NodeType.ASSIGNMENT_PATTERN:
        return SyntaxShapes.bindingNames(pattern.left);

      case NodeType.REST_ELEMENT:
        return SyntaxShapes.bindingNames(pattern.argument);

      // anything else binds nothing
      default:
        return [];
    }
  }


  /**
   * Tell whether an expression is a call of `Object.freeze`.
   *
   * @param {AstNode | null | undefined} node - Expression to test.
   * @returns {boolean} `true` for `Object.freeze(…)`.
   */
  static isFreezeCall(node) {
    // guard: only a method call can be the freezing one
    if (node?.type !== NodeType.CALL_EXPRESSION || node.callee.type !== NodeType.MEMBER_EXPRESSION) {
      return false;
    }
    const { object, property, computed } = node.callee;
    return !computed && object.type === NodeType.IDENTIFIER && object.name === SyntaxShapes.FREEZE_OWNER
      && property.type === NodeType.IDENTIFIER && property.name === SyntaxShapes.FREEZE_METHOD;
  }


  /**
   * Tell whether an expression is the `module.exports` of a CommonJS file.
   *
   * @param {AstNode} node - Expression to test.
   * @returns {boolean} `true` for `module.exports`.
   */
  static #isModuleExports(node) {
    return node.type === NodeType.MEMBER_EXPRESSION && !node.computed
      && node.object.type === NodeType.IDENTIFIER && node.object.name === SyntaxShapes.MODULE
      && node.property.type === NodeType.IDENTIFIER && node.property.name === SyntaxShapes.EXPORTS;
  }


  /**
   * Collect the names a CommonJS assignment exports.
   *
   * @param {NodeOf<"AssignmentExpression">} assignment - Assignment expression at the top level of a file.
   * @param {Map<string, number>} names - Map the names are added to, each with its line.
   */
  static #collectCommonJsExports(assignment, names) {
    // the whole surface at once: `module.exports = { First, Second }`
    const { left, right } = assignment;
    if (SyntaxShapes.#isModuleExports(left) && right.type === NodeType.OBJECT_EXPRESSION) {
      for (const property of right.properties) {
        if (property.type === NodeType.PROPERTY && !property.computed && property.key.type === NodeType.IDENTIFIER) {
          names.set(property.key.name, property.loc.start.line);
        }
      }
      return;
    }

    // guard: anything but a named member of the surface exports nothing by name
    if (left.type !== NodeType.MEMBER_EXPRESSION || left.computed) {
      return;
    }

    // one name at a time: `module.exports.First = …` or `exports.First = …`
    const isBareExports = left.object.type === NodeType.IDENTIFIER && left.object.name === SyntaxShapes.EXPORTS;
    if (isBareExports || SyntaxShapes.#isModuleExports(left.object)) {
      const { property } = left;
      const isNamed = property.type === NodeType.IDENTIFIER || property.type === NodeType.PRIVATE_IDENTIFIER;
      names.set(isNamed ? property.name : "", assignment.loc.start.line);
    }
  }


  /**
   * Collect the names a file exports.
   *
   * @param {SourceFile} source - File to read.
   * @returns {Map<string, number>} Each exported name with the line that exports it, for a module and for a
   *   CommonJS file alike.
   */
  static exportedNames(source) {
    const names = new Map();
    for (const statement of source.ast.body) {
      // a CommonJS file exports by assignment
      const expression = statement.type === NodeType.EXPRESSION_STATEMENT ? statement.expression : null;
      if (expression !== null && expression.type === NodeType.ASSIGNMENT_EXPRESSION) {
        SyntaxShapes.#collectCommonJsExports(expression, names);
      }

      // guard: only a named export statement exports names of a module
      if (statement.type !== NodeType.EXPORT_NAMED) {
        continue;
      }

      // the declaration the statement carries, then the names it lists
      const declared = statement.declaration?.type === NodeType.VARIABLE_DECLARATION
        ? statement.declaration.declarations.flatMap((declarator) => SyntaxShapes.bindingNames(declarator.id))
        : SyntaxShapes.bindingNames(statement.declaration?.id);
      for (const name of declared) {
        names.set(name, statement.loc.start.line);
      }
      for (const specifier of statement.specifiers) {
        const { exported } = specifier;
        const name = exported.type === NodeType.IDENTIFIER ? exported.name : String(exported.value);
        names.set(name, specifier.loc.start.line);
      }
    }
    return names;
  }


  /**
   * List the nodes that lie inside a node, the node itself included.
   *
   * @param {SourceFile} source - File the node belongs to.
   * @param {AstNode} node - Node whose subtree is listed.
   * @returns {AstNode[]} The nodes of the subtree, parents before their children.
   */
  static nodesInside(source, node) {
    return source.nodes.filter((inner) => inner.start >= node.start && inner.end <= node.end);
  }


  /**
   * Drop the braced type a text opens with.
   *
   * @param {string} text - Text that follows a `@typedef` tag.
   * @returns {string} The text after the closing brace of the type, or the text itself when it opens with no brace.
   */
  static #skipBracedType(text) {
    // guard: a tag with no braced type has nothing to drop
    const opening = text.trimStart();
    if (!opening.startsWith(SyntaxShapes.BRACE_OPEN)) {
      return text;
    }

    // the type ends where its first brace is closed, inner braces counted
    let depth = 0;
    for (let idx = 0; idx < opening.length; idx += 1) {
      if (opening[idx] === SyntaxShapes.BRACE_OPEN) {
        depth += 1;
      }
      else if (opening[idx] === SyntaxShapes.BRACE_CLOSE) {
        depth -= 1;
      }
      if (depth === 0) {
        return opening.slice(idx + 1);
      }
    }
    return "";
  }


  /**
   * List the types a documentation block defines.
   *
   * @param {string} text - Text of the block, between its delimiters.
   * @returns {string[]} Name of each `@typedef` and `@callback` of the block, in source order.
   */
  static typeNamesOf(text) {
    const names = [];
    for (const match of text.matchAll(SyntaxShapes.TYPE_TAG_RE)) {
      // the name follows the tag, after the braced type when the tag states one
      const rest = SyntaxShapes.#skipBracedType(text.slice(match.index + match[0].length));
      const found = SyntaxShapes.LEADING_NAME_RE.exec(rest);
      if (found !== null) {
        names.push(found[1]);
      }
    }
    return names;
  }
}


module.exports.SyntaxShapes = SyntaxShapes;
