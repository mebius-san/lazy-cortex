const { BaseCheck } = require("./base-check.cjs");
const { Messages } = require("./messages.cjs");

/**
 * @import { SourceComment } from "./source.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * One type expression written after a tag of a documentation block.
 */
class TaggedType
{
  // Pattern of the comment-line leader that a type wrapped over several lines carries inside it.
  static LEADER_RE = /\n\s*\*/g;

  /**
   * Name of the tag the type follows, without its `@`.
   *
   * @type {string}
   */
  tag;

  /**
   * Text of the type, without its outer braces and without comment-line leaders.
   *
   * @type {string}
   */
  text;

  /**
   * Line of the file the type opens on.
   *
   * @type {number}
   */
  line;

  /**
   * Text of the documentation block that follows the type.
   *
   * @type {string}
   */
  rest;


  /**
   * Record one type expression.
   *
   * @param {string} tag - Name of the tag the type follows.
   * @param {string} rawText - Text between the outer braces, as the block spells it.
   * @param {{ line: number, rest: string }} place - Line of the file the type opens on, and the text of the
   *   block that follows the type.
   */
  constructor(tag, rawText, place) {
    // the leaders of a wrapped type are comment syntax, not part of the type
    this.tag = tag;
    this.text = rawText.replace(TaggedType.LEADER_RE, "\n").trim();

    // where the type stands in its block
    this.line = place.line;
    this.rest = place.rest;
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Rule that the types of documentation blocks never erase what the type checker would prove.
 *
 * Reports `any` and its spellings `*` and `?`, a bare `Function`, a bare `object`, `Object` or `{}`, and the
 * cast written as a `@type` block in front of a parenthesised expression.
 */
class TypeBanCheck extends BaseCheck
{
  // Pattern that finds a tag followed by the brace that opens its type.
  static TAG_RE = /@(\w+)\s*\{/g;

  // Brace that opens a type and nests inside one.
  static OPEN = "{";

  // Brace that closes a type.
  static CLOSE = "}";

  // Line terminator counted to place a type on its line.
  static NEWLINE = "\n";

  // Pattern of `any` as a word of a type.
  static ANY_RE = /\bany\b/;

  // Pattern of the star that spells `any`.
  static STAR_RE = /\*/;

  // Pattern of a question mark that stands where a whole type is expected.
  static QUESTION_RE = /(?:^|[<,|(])\s*\?\s*(?:$|[>,|)])/;

  // Pattern of a bare `Function`.
  static FUNCTION_RE = /\bFunction\b/;

  // Pattern of a bare `object` or `Object`.
  static OBJECT_RE = /\b[oO]bject\b(?!\s*[.<])/;

  // Pattern of the empty object type.
  static EMPTY_OBJECT_RE = /\{\s*\}/;

  // Pattern of a type that is the word `object` and nothing else.
  static OBJECT_ONLY_RE = /^object$/;

  // Name the canon fixes for the options parameter.
  static OPTIONS_NAME = "options";

  // Tag of a parameter, whose `object` head line is the notation for options listed one by one.
  static TAG_PARAM = "param";

  // Tag of a type definition, whose `object` head line is the notation for properties listed one by one.
  static TAG_TYPEDEF = "typedef";

  // Pattern that reads the name a `@param` documents.
  static PARAM_NAME_RE = /^\s*\[?([\w$]+)/;

  // Pattern of a `@property` tag further down the block.
  static PROPERTY_TAG_RE = /@prop(?:erty)?\b/;

  // Pattern of the text of a block that holds one `@type` tag and nothing else.
  static CAST_BLOCK_RE = /^\*\s*@type\s*\{[\s\S]*\}\s*$/;

  // Pattern of the code that follows a cast block: an opening parenthesis.
  static CAST_TARGET_RE = /^\s*\(/;


  /**
   * List the type expressions of a documentation block.
   *
   * @param {SourceComment} comment - Documentation block to read.
   * @yields {TaggedType} Each type that follows a tag, in source order.
   */
  static *listTypes(comment) {
    for (const match of comment.text.matchAll(TypeBanCheck.TAG_RE)) {
      // the type runs to the brace that balances the opening one
      const open = match.index + match[0].length;
      let depth = 1;
      let close = open;
      while (close < comment.text.length && depth > 0) {
        const char = comment.text[close];
        depth += Number(char === TypeBanCheck.OPEN) - Number(char === TypeBanCheck.CLOSE);
        close += 1;
      }

      // guard: a type whose braces never balance is not read
      if (depth > 0) {
        continue;
      }
      const line = comment.startLine + comment.text.slice(0, open).split(TypeBanCheck.NEWLINE).length - 1;
      const place = { line, rest: comment.text.slice(close) };
      yield new TaggedType(match[1], comment.text.slice(open, close - 1), place);
    }
  }


  /**
   * Tell whether a bare `object` is the head line of properties listed one by one.
   *
   * @param {TaggedType} type - Type that is the word `object`.
   * @returns {boolean} `true` for a `@typedef` followed by `@property` tags and for a `@param` whose options
   *   are documented below it.
   */
  static isObjectHead(type) {
    // an object type definition lists its properties in the tags that follow
    if (type.tag === TypeBanCheck.TAG_TYPEDEF) {
      return TypeBanCheck.PROPERTY_TAG_RE.test(type.rest);
    }

    // guard: no other tag has a head-line notation
    const name = type.tag === TypeBanCheck.TAG_PARAM ? TypeBanCheck.PARAM_NAME_RE.exec(type.rest) : null;
    if (name === null) {
      return false;
    }

    // the name `options` is fixed for the options parameter and marks its head line by itself
    if (name[1] === TypeBanCheck.OPTIONS_NAME) {
      return true;
    }

    // any other object parameter is a head line when one `@param` per property follows, named
    // `<parameter>.<property>`
    return type.rest.split(TypeBanCheck.NEWLINE).some((line) => line.includes(`@${type.tag} `)
      && (line.includes(` ${name[1]}.`) || line.includes(`[${name[1]}.`)));
  }


  /**
   * Report what one type expression erases.
   *
   * @param {TaggedType} type - Type to judge.
   */
  #checkType(type) {
    // `any` and its two spellings
    if (TypeBanCheck.ANY_RE.test(type.text)) {
      this._reportUnlessWaived(type.line, Messages.IDS.TYPE_ANY);
    }
    if (TypeBanCheck.STAR_RE.test(type.text)) {
      this._reportUnlessWaived(type.line, Messages.IDS.TYPE_STAR);
    }
    if (TypeBanCheck.QUESTION_RE.test(type.text)) {
      this._reportUnlessWaived(type.line, Messages.IDS.TYPE_QUESTION);
    }

    // the bare forms that name no signature and no shape
    if (TypeBanCheck.FUNCTION_RE.test(type.text)) {
      this._reportUnlessWaived(type.line, Messages.IDS.TYPE_FUNCTION);
    }
    const isBareObject = TypeBanCheck.OBJECT_RE.test(type.text) || TypeBanCheck.EMPTY_OBJECT_RE.test(type.text);
    const isHeadLine = TypeBanCheck.OBJECT_ONLY_RE.test(type.text) && TypeBanCheck.isObjectHead(type);
    if (isBareObject && !isHeadLine) {
      this._reportUnlessWaived(type.line, Messages.IDS.TYPE_OBJECT);
    }
  }


  /**
   * Look for erasing types and casts in the documentation blocks of the file.
   *
   * @override
   */
  run() {
    for (const comment of this._source.comments) {
      // guard: types live in documentation blocks only
      if (!comment.isDoc) {
        continue;
      }
      for (const type of TypeBanCheck.listTypes(comment)) {
        this.#checkType(type);
      }

      // a `@type` block directly in front of a parenthesis casts the expression inside it
      const isCast = TypeBanCheck.CAST_BLOCK_RE.test(comment.text)
        && TypeBanCheck.CAST_TARGET_RE.test(comment.after);
      if (isCast) {
        this._reportUnlessWaived(comment.endLine, Messages.IDS.TYPE_CAST);
      }
    }
  }
}


module.exports.TaggedType = TaggedType;
module.exports.TypeBanCheck = TypeBanCheck;
