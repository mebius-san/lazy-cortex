/**
 * The `jscf` checker: the format, comment, marker and documentation-block rules of the JavaScript canon.
 */

module.exports = {
  ...require("./base-check.cjs"),
  ...require("./brace-style-check.cjs"),
  ...require("./cli.cjs"),
  ...require("./code-format.cjs"),
  ...require("./comment-forms.cjs"),
  ...require("./config.cjs"),
  ...require("./doc-blocks.cjs"),
  ...require("./file-analyzer.cjs"),
  ...require("./identifiers.cjs"),
  ...require("./imports.cjs"),
  ...require("./layout.cjs"),
  ...require("./magic-literals.cjs"),
  ...require("./messages.cjs"),
  ...require("./source.cjs"),
  ...require("./source-tree.cjs"),
  ...require("./structure.cjs"),
  ...require("./syntax-shapes.cjs"),
  ...require("./test-file-check.cjs"),
  ...require("./type-bans.cjs"),
  ...require("./types.cjs"),
  ...require("./waiver-index.cjs"),
};
