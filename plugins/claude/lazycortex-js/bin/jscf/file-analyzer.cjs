const { BraceStyleCheck } = require("./brace-style-check.cjs");
const {
  BlockMarkerBoundaryCheck,
  CacheMarkerCheck,
  ClauseCommentCheck,
  ContractBodyCheck,
  DomainShapeCheck,
  DoubleBacktickCheck,
  IndentationCheck,
  LanguageCheck,
  LineLengthCheck,
  LongStringCheck,
  MarkerClauseCheck,
  MessageFormCheck,
  NoinspectionCheck,
  PatternSpacingCheck,
  PurposeCommentCheck,
  SeparatorCheck,
  SilentCatchCheck,
  SuppressionCheck,
  UnfiledDomainCheck,
} = require("./code-format.cjs");
const {
  CommentCapitalCheck,
  GroundingPhraseCheck,
  LatexMarkupCheck,
  PlainBlockCommentCheck,
  SpecLinkCheck,
} = require("./comment-forms.cjs");
const { JscfConfig } = require("./config.cjs");
const {
  DocBlockCheck,
  DocPresenceCheck,
} = require("./doc-blocks.cjs");
const {
  FileNameCheck,
  IdentifierCaseCheck,
  RoleNameCheck,
  ThisAliasCheck,
} = require("./identifiers.cjs");
const {
  ImportBlockCheck,
  TypeOnlyImportCheck,
} = require("./imports.cjs");
const {
  BodySpacingCheck,
  CallShapeCheck,
  FieldSpacingCheck,
  MemberSpacingCheck,
  NamingCheck,
  SignatureShapeCheck,
  TopLevelSpacingCheck,
} = require("./layout.cjs");
const { MagicLiteralCheck } = require("./magic-literals.cjs");
const { SourceFile } = require("./source.cjs");
const {
  ClassShapeCheck,
  EnumCheck,
  ModuleStructureCheck,
  ParameterDesignCheck,
} = require("./structure.cjs");
const { TestFileCheck } = require("./test-file-check.cjs");
const { TypeBanCheck } = require("./type-bans.cjs");
const { WaiverIndex } = require("./waiver-index.cjs");

/**
 * @import { BaseCheck } from "./base-check.cjs"
 * @import { ConfigValues, Finding } from "./types.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * Runner of every enabled rule over one source file.
 */
class FileAnalyzer
{
  // Rules of the code-format family, in the order their findings are listed for one line.
  static CODE_FORMAT_CHECKS = Object.freeze([
    LineLengthCheck,
    IndentationCheck,
    PatternSpacingCheck,
    LongStringCheck,
    SilentCatchCheck,
    SuppressionCheck,
    NoinspectionCheck,
    DoubleBacktickCheck,
    PlainBlockCommentCheck,
    CommentCapitalCheck,
    LatexMarkupCheck,
    GroundingPhraseCheck,
    SpecLinkCheck,
    MarkerClauseCheck,
    CacheMarkerCheck,
    ContractBodyCheck,
    UnfiledDomainCheck,
    DomainShapeCheck,
    LanguageCheck,
    MessageFormCheck,
    BlockMarkerBoundaryCheck,
    PurposeCommentCheck,
    ClauseCommentCheck,
    FileNameCheck,
    IdentifierCaseCheck,
    RoleNameCheck,
    ThisAliasCheck,
    TypeBanCheck,
    SeparatorCheck,
    MemberSpacingCheck,
    TopLevelSpacingCheck,
    BodySpacingCheck,
    SignatureShapeCheck,
    CallShapeCheck,
    BraceStyleCheck,
    NamingCheck,
    FieldSpacingCheck,
    ModuleStructureCheck,
    EnumCheck,
    ClassShapeCheck,
    ParameterDesignCheck,
    TestFileCheck,
  ]);

  // Setting that holds the longest line accepted.
  static KEY_MAX_LENGTH = "max_line_length";

  // Rule families, each with the setting that switches it off, in the order their findings are listed.
  static FAMILIES = Object.freeze([
    Object.freeze({ setting: "check_imports", checks: Object.freeze([ ImportBlockCheck, TypeOnlyImportCheck ]) }),
    Object.freeze({ setting: "check_docstrings", checks: Object.freeze([ DocBlockCheck, DocPresenceCheck ]) }),
    Object.freeze({ setting: "check_magic_literal", checks: Object.freeze([ MagicLiteralCheck ]) }),
    Object.freeze({ setting: "check_code_format", checks: FileAnalyzer.CODE_FORMAT_CHECKS }),
  ]);


  /**
   * Check one file against every enabled rule.
   *
   * @param {string} text - Full text of the file.
   * @param {string} filePath - Path of the file.
   * @param {ConfigValues} config - Settings in force for the file.
   * @returns {Finding[]} The problems found, in ascending line order.
   * @throws {SyntaxError} If the text is not JavaScript.
   */
  static analyze(text, filePath, config) {
    // Contract:
    // A text that does not parse raises `SyntaxError` to the caller; the error is never turned into an empty or
    // partial list of findings.

    // one parse and one waiver index serve every rule
    const source = new SourceFile(text, filePath);
    const waivers = new WaiverIndex(source);

    // a limit that is not a whole number leaves the default in force
    const limit = Number.isInteger(config.max_line_length) ? config.max_line_length : JscfConfig.DEF_MAX_LINE_LENGTH;
    const effective = { ...config, [FileAnalyzer.KEY_MAX_LENGTH]: limit };

    // every family runs unless its setting is off, every rule unless its own setting is
    const findings = [];
    for (const family of FileAnalyzer.FAMILIES) {
      // guard: the whole family is switched off
      if (effective[family.setting] === false) {
        continue;
      }
      for (const CheckClass of family.checks) {
        /** @type {BaseCheck} */
        const check = new CheckClass(source, effective, waivers);
        if (check.isEnabled) {
          check.run();
          findings.push(...check.findings);
        }
      }
    }

    // Contract:
    // The findings are returned in ascending line order; findings of one line keep the order of the rules.

    // the sort is stable, so one line's findings stay in rule order
    return findings.sort((one, other) => one.line - other.line);
  }
}


module.exports.FileAnalyzer = FileAnalyzer;
