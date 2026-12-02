const { Messages } = require("./messages.cjs");

/**
 * @import { SourceFile } from "./source.cjs"
 * @import { ConfigValues, Finding } from "./types.cjs"
 * @import { WaiverIndex } from "./waiver-index.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * One rule of the checker, run over one source file.
 *
 * Subclassing:
 *   - A subclass overrides `run` and reports each problem through `_report` or `_reportUnlessWaived`.
 *
 * @abstract
 */
class BaseCheck
{
  /**
   * File under check.
   *
   * @protected
   * @type {SourceFile}
   */
  _source;

  /**
   * Settings in force for the file.
   *
   * @protected
   * @type {ConfigValues}
   */
  _config;

  /**
   * Waivers of the file.
   *
   * @protected
   * @type {WaiverIndex}
   */
  _waivers;

  /**
   * Problems found so far.
   *
   * @type {Finding[]}
   */
  findings = [];


  /**
   * Bind the rule to a file.
   *
   * @param {SourceFile} source - File under check.
   * @param {ConfigValues} config - Settings in force for the file.
   * @param {WaiverIndex} waivers - Waivers of the file.
   */
  constructor(source, config, waivers) {
    // one rule instance serves one file
    this._source = source;
    this._config = config;
    this._waivers = waivers;
  }


  /**
   * Whether the settings switch the rule on.
   *
   * @type {boolean}
   */
  get isEnabled() {
    return true;
  }


  /**
   * Look for the problems the rule covers.
   *
   * @abstract
   * @throws {Error} If a subclass leaves the method as the base class declares it.
   */
  run() {
    throw new Error(`expected ${this.constructor.name} to override run`);
  }


  /**
   * Record a problem no waiver can lift.
   *
   * @protected
   * @param {number} line - Line the problem is reported on.
   * @param {string} messageId - Id of the finding in the message catalog.
   * @param {Record<string, string | number>} [params] - Value of each placeholder of the message, by its name.
   */
  _report(line, messageId, params = {}) {
    // guard: one problem is reported once, however many nodes of the line show it
    const message = Messages.format(messageId, params);
    if (this.findings.some((finding) => finding.line === line && finding.message === message)) {
      return;
    }
    /** @type {Readonly<Record<string, string>>} */
    const checkById = Messages.CHECK_BY_ID;
    this.findings.push({ line, check: checkById[messageId], message });
  }


  /**
   * Record a problem unless a waiver covers its line.
   *
   * @protected
   * @param {number} line - Line the problem is reported on.
   * @param {string} messageId - Id of the finding in the message catalog; its text carries the waiver hint.
   * @param {Record<string, string | number>} [params] - Value of each placeholder of the message, by its name.
   */
  _reportUnlessWaived(line, messageId, params = {}) {
    // guard: the author declared the exemption
    if (this._waivers.has(line)) {
      return;
    }
    this._report(line, messageId, params);
  }
}


module.exports.BaseCheck = BaseCheck;
