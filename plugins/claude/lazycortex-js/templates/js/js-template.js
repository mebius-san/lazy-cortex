// This template encodes lazy-js.coding-guidelines.md § Module Structure + § Import Organization.
// A file that defines classes carries NO module documentation block — each class documents itself.
// A directory's index.js holds re-exports only and opens with a module documentation block instead.
// Replace placeholders, delete this authoring comment block and every import line you do not need,
// and start filling in real content. The project's copyright header, when it has one, goes first.

// Node built-in modules, with the node: prefix (block 2)
// import { readFile } from "node:fs/promises";

// third-party packages (block 3)
// import { parse } from "acorn";

// project imports from other directories, through their index.js (block 4)
// import {
//   BaseClass,
// } from "../core/index.js";

// imports from this file's own directory (block 5)
// import { ExampleMode } from "./types.js";

// the type-only import block, one documentation comment of @import tags, always last (block 6)
//   @import { ExampleProtocol } from "./types.js"


// <WHAT_THIS_CONSTANT_HOLDS>.
const DEF_EXAMPLE_LIMIT = 8;



// ----------------------------------------------------------------------------------------
/**
 * <CLASS_SUMMARY_ONE_SENTENCE>.
 *
 * <CLASS_EXTENDED_DESCRIPTION_OPTIONAL>.
 */
export class JsTemplate
{
  /**
   * <WHAT_THIS_FIELD_HOLDS>.
   *
   * @type {string}
   */
  #name;

  /**
   * <WHAT_THIS_FIELD_HOLDS>.
   *
   * @type {number}
   */
  #limit;


  /**
   * <CONSTRUCTOR_SUMMARY_ONE_SENTENCE>.
   *
   * @param {string} name - <PARAM_DESCRIPTION>.
   * @param {object} [options]
   * @param {number} [options.limit] - <OPTION_DESCRIPTION>.
   */
  constructor(name, { limit = DEF_EXAMPLE_LIMIT } = {}) {
    // <WHY_THESE_MEMBERS_EXIST>
    this.#name = name;
    this.#limit = limit;
  }


  /**
   * <ACCESSOR_SUMMARY_NOUN_PHRASE>.
   *
   * @type {boolean}
   */
  get isWithinLimit() {
    return this.#name.length <= this.#limit;
  }
}
