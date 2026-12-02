const { NodeType } = require("./types.cjs");

/**
 * @import { SourceComment, SourceFile } from "./source.cjs"
 * @import { AstNode, NodeOf } from "./types.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * Answers whether a source line is covered by a `// waiver: <reason>` comment.
 */
class WaiverIndex
{
  // Pattern of the text of a waiver comment that carries a reason.
  static WAIVER_RE = /^\s*waiver:\s*\S/;

  // Pattern of the text of a `TMP` marker comment.
  static TMP_RE = /^\s*TMP\b/;

  /**
   * File the waivers are read from.
   *
   * @type {SourceFile}
   */
  #source;

  /**
   * Class bodies that carry a waiver of their own, each with the lines its members own.
   *
   * @type {Array<{ start: number, end: number, memberLines: Set<number> }>}
   */
  #waivedClasses = [];


  /**
   * Index the waivers of a file.
   *
   * @param {SourceFile} source - File the waivers are read from.
   */
  constructor(source) {
    // the class-level waivers are found once, the line-level ones on demand
    this.#source = source;
    this.#indexClassWaivers();
  }


  /**
   * Tell whether a comment line of a class body stands alone, glued to no member.
   *
   * @param {number} line - Line of the comment.
   * @param {NodeOf<"ClassBody">} classBody - Class body the comment lies in.
   * @returns {boolean} `true` when the run of comment lines around it has a blank line or a brace of the class on
   *   each side.
   */
  #isStandingAlone(line, classBody) {
    // the run of comment lines the comment belongs to
    let top = line;
    while (this.#source.isCommentOnly(top - 1)) {
      top -= 1;
    }
    let bottom = line;
    while (this.#source.isCommentOnly(bottom + 1)) {
      bottom += 1;
    }

    // a blank line or the brace of the class on each side sets the run apart from every member
    const isOpenAbove = this.#source.isBlank(top - 1) || top - 1 === classBody.loc.start.line;
    const isOpenBelow = this.#source.isBlank(bottom + 1) || bottom + 1 === classBody.loc.end.line;
    return isOpenAbove && isOpenBelow;
  }


  /**
   * Find the class bodies that carry a waiver between their members.
   */
  #indexClassWaivers() {
    for (const node of this.#source.nodes) {
      // guard: only a class body can carry a class-level waiver
      if (node.type !== NodeType.CLASS_BODY) {
        continue;
      }

      // a waiver counts for the class when it stands alone outside every member
      /** @type {(line: number, member: AstNode) => boolean} */
      const isOutside = (line, member) => line < member.loc.start.line || line > member.loc.end.line;
      /** @type {(line: number) => boolean} */
      const isOutsideMembers = (line) => node.body.every((member) => isOutside(line, member));
      /** @type {(comment: SourceComment) => boolean} */
      const isOwnWaiver = (comment) => !comment.isBlock && comment.isLeading
        && WaiverIndex.WAIVER_RE.test(comment.text)
        && comment.startLine > node.loc.start.line && comment.startLine < node.loc.end.line
        && isOutsideMembers(comment.startLine) && this.#isStandingAlone(comment.startLine, node);
      const hasOwnWaiver = this.#source.comments.some(isOwnWaiver);
      if (hasOwnWaiver) {
        this.#waivedClasses.push({
          start: node.loc.start.line,
          end: node.loc.end.line,
          memberLines: this.#collectMemberLines(node),
        });
      }
    }
  }


  /**
   * Collect the lines the direct members of a class body own.
   *
   * @param {NodeOf<"ClassBody">} classBody - Class body to read.
   * @returns {Set<number>} Every line of a field and the header lines of a method, never a method body.
   */
  #collectMemberLines(classBody) {
    const memberLines = new Set();
    for (const member of classBody.body) {
      for (let line = member.loc.start.line; line <= this.#source.ownLastLine(member); line += 1) {
        memberLines.add(line);
      }
    }
    return memberLines;
  }


  /**
   * Tell whether a line carries a waiver comment itself.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {boolean} `true` when a line comment on that line is a waiver with a reason.
   */
  isWaiverLine(line) {
    const comment = this.#source.lineCommentAt(line);
    return comment !== null && WaiverIndex.WAIVER_RE.test(comment.text);
  }


  /**
   * Tell whether a line carries a `TMP` marker comment itself.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {boolean} `true` when a line comment on that line is a `TMP` marker.
   */
  isTmpLine(line) {
    const comment = this.#source.lineCommentAt(line);
    return comment !== null && WaiverIndex.TMP_RE.test(comment.text);
  }


  /**
   * Tell whether a waiver sits directly above a line, alone or inside a run of comments.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {boolean} `true` when the line above, or a comment run ending directly above, carries a waiver.
   */
  hasWaiverAbove(line) {
    // the line directly above is the usual place, a trailing comment on a code line included
    let prev = line - 1;
    if (prev >= 1 && this.isWaiverLine(prev)) {
      return true;
    }

    // further up only a run of comment-only lines carries the search
    while (prev >= 1 && this.#source.isCommentOnly(prev)) {
      if (this.isWaiverLine(prev)) {
        return true;
      }
      prev -= 1;
    }
    return false;
  }


  /**
   * Tell whether a line is covered by a waiver.
   *
   * @param {number} line - Line number, counted from one.
   * @returns {boolean} `true` for a waiver on the line, above it, below it, above its statement, above the block
   *   comment it lies in, or at the level of its class.
   */
  has(line) {
    // the single-line positions: on the line, above it, below it
    if (this.isWaiverLine(line) || this.hasWaiverAbove(line) || this.isWaiverLine(line + 1)) {
      return true;
    }

    // a waiver above a statement covers every line of the statement's own text
    const stmtStart = this.#source.statementStartOf(line);
    if (stmtStart !== null && stmtStart !== line && this.hasWaiverAbove(stmtStart)) {
      return true;
    }

    // a line of a block comment is waived above the comment, where a line comment can stand
    const block = this.#source.blockCommentAt(line);
    if (block !== null && block.startLine !== line && this.hasWaiverAbove(block.startLine)) {
      return true;
    }

    // a waiver between the members of a class covers what the members themselves own
    /** @type {(waived: { start: number, end: number, memberLines: Set<number> }) => boolean} */
    const isCovering = (waived) => line > waived.start && line < waived.end && waived.memberLines.has(line);
    return this.#waivedClasses.some(isCovering);
  }
}


module.exports.WaiverIndex = WaiverIndex;
