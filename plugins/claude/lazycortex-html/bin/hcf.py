#!/usr/bin/env python3

from __future__ import annotations

import re
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import Callable, Iterator


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_files import (  # noqa: E402
  CheckRun,
  CheckSettings,
  CheckSetupError,
  TargetFile,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_findings import (  # noqa: E402
  CHECK_PARSE,
  EXIT_CLEAN,
  EXIT_FINDINGS,
  EXIT_SETUP,
  MSG_UNREADABLE,
  SOURCE_ENCODING,
  Finding,
  FindingReport,
  WaiverMap,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_markup import (  # noqa: E402
  MarkupSource,
  Node,
  NodeKind,
  TagItem,
  TagReader,
  Token,
  TokenKind,
)


# Name of the phase, shown in its usage text and in front of a setup error.
_PROG = "hcf"

# The checks of the phase, by the name a finding prints.
CHECK_INDENT = "indent"
CHECK_LINE_LENGTH = "line-length"
CHECK_BLANK_LINES = "blank-lines"
CHECK_WHITESPACE = "whitespace"
CHECK_TAG_WRAP = "tag-wrap"
CHECK_BLOCK_COMMENT = "block-comment"
CHECK_MARKER_CLAUSE = "marker-clause"
CHECK_COMMENT_KIND = "comment-kind"
CHECK_LANGUAGE = "language"
CHECK_SPEC_LINK = "spec-link"
CHECK_COMMENT_MARKUP = "comment-markup"
CHECK_NAME_FORMAT = "name-format"
CHECK_INLINE_STYLE = "inline-style"
CHECK_NUMERIC_ENTITY = "numeric-entity"
CHECK_CSS_LAYOUT = "css-layout"
CHECK_CSS_COLOUR = "css-colour-literal"
CHECK_CSS_IMPORTANT = "css-important"
CHECK_CSS_DUPLICATE = "css-duplicate-property"
CHECK_CSS_ORDER = "css-order"
CHECK_TEMPLATE_NAME = "template-name"
CHECK_TEMPLATE_SPACING = "template-spacing"
CHECK_TEMPLATE_ORDER = "template-order"
CHECK_COMMENT_PLACEMENT = "comment-placement"
CHECK_TOOL_DIRECTIVE = "tool-directive"
CHECK_ELEMENT_CLOSE = "element-close"
CHECK_HEAD_ORDER = "head-order"
CHECK_FRAGMENT_ROOT = "fragment-root"
CHECK_CSS_SELECTOR_DEPTH = "css-selector-depth"
CHECK_CSS_VENDOR = "css-vendor-prefix"
CHECK_ATTRIBUTE_QUOTE = "attribute-quote"
CHECK_TEMPLATE_QUOTE = "template-quote"
CHECK_TEMPLATE_END_NAME = "template-end-name"

# The categories a custom property name starts with.
PROPERTY_CATEGORIES = frozenset({ "color", "space", "font", "radius", "shadow", "layer", "duration" })

# The named colours of CSS, each a colour literal wherever a declaration can carry a colour.
NAMED_COLOURS = frozenset({
  "aliceblue", "antiquewhite", "aqua", "aquamarine", "azure", "beige", "bisque", "black", "blanchedalmond",
  "blue", "blueviolet", "brown", "burlywood", "cadetblue", "chartreuse", "chocolate", "coral", "cornflowerblue",
  "cornsilk", "crimson", "cyan", "darkblue", "darkcyan", "darkgoldenrod", "darkgray", "darkgreen", "darkgrey",
  "darkkhaki", "darkmagenta", "darkolivegreen", "darkorange", "darkorchid", "darkred", "darksalmon",
  "darkseagreen", "darkslateblue", "darkslategray", "darkslategrey", "darkturquoise", "darkviolet", "deeppink",
  "deepskyblue", "dimgray", "dimgrey", "dodgerblue", "firebrick", "floralwhite", "forestgreen", "fuchsia",
  "gainsboro", "ghostwhite", "gold", "goldenrod", "gray", "green", "greenyellow", "grey", "honeydew", "hotpink",
  "indianred", "indigo", "ivory", "khaki", "lavender", "lavenderblush", "lawngreen", "lemonchiffon", "lightblue",
  "lightcoral", "lightcyan", "lightgoldenrodyellow", "lightgray", "lightgreen", "lightgrey", "lightpink",
  "lightsalmon", "lightseagreen", "lightskyblue", "lightslategray", "lightslategrey", "lightsteelblue",
  "lightyellow", "lime", "limegreen", "linen", "magenta", "maroon", "mediumaquamarine", "mediumblue",
  "mediumorchid", "mediumpurple", "mediumseagreen", "mediumslateblue", "mediumspringgreen", "mediumturquoise",
  "mediumvioletred", "midnightblue", "mintcream", "mistyrose", "moccasin", "navajowhite", "navy", "oldlace",
  "olive", "olivedrab", "orange", "orangered", "orchid", "palegoldenrod", "palegreen", "paleturquoise",
  "palevioletred", "papayawhip", "peachpuff", "peru", "pink", "plum", "powderblue", "purple", "rebeccapurple",
  "red", "rosybrown", "royalblue", "saddlebrown", "salmon", "sandybrown", "seagreen", "seashell", "sienna",
  "silver", "skyblue", "slateblue", "slategray", "slategrey", "snow", "springgreen", "steelblue", "tan", "teal",
  "thistle", "tomato", "turquoise", "violet", "wheat", "white", "whitesmoke", "yellow", "yellowgreen",
})

# The properties that can carry a colour: the one whose name is or ends with the first entry, and those whose
# name starts with one of the others.
_COLOUR_SUFFIX = "color"
_COLOUR_PREFIXES = (
  "background", "border", "outline", "box-shadow", "text-shadow", "text-decoration", "fill", "stroke",
  "column-rule", "filter", "backdrop-filter", "scrollbar-color",
)

# A word of a declaration value that may be a named colour, and the functions that mix or pick a colour.
_VALUE_WORD_RE = re.compile(r"(?<![\w-])[A-Za-z]+(?![\w(-])")
_COLOUR_MIX_RE = re.compile(r"(?<![\w-])(?:color-mix|light-dark)\(", re.IGNORECASE)

# The functional pseudo-classes whose arguments are selectors of their own.
_SELECTOR_PSEUDO_RE = re.compile(r":(?:is|not|where|has)\(", re.IGNORECASE)

# The statements that end a named construct, the name such a statement carries, and one segment of a group.
_END_NAMED = frozenset({ "endblock", "endmacro" })
_END_NAME_RE = re.compile(r"\{%[-+]?\s*\w+\s+([^\W\d]\w*)")
_GROUP_SEGMENT_RE = re.compile(r"[a-z][a-z0-9-]*")

# The statements whose targets or parameters are names too, and the marker that is no purpose comment.
_STMT_WITH = "with"
_STMT_CALL = "call"
_CALL_PARAMS_RE = re.compile(r"\s*\(([^()]*)\)")
_WAIVER_HEAD = "waiver:"

# The value of a viewport declaration's name, the attribute that carries it, and the quote characters.
_ATTR_NAME = "name"
_META_VIEWPORT = "viewport"
_SINGLE_QUOTE = "'"
_DOUBLE_QUOTE = '"'
_EQUALS = "="
_HYPHEN = "-"

# The end of a tag closed by its own slash.
_SELF_CLOSE_END = "/>"

# An attribute value in quotes; a template construct inside it is atomic, so a quote it holds ends nothing.
_QUOTED_VALUE_RE = re.compile(
  r"\"(?:\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}|[^\"])*\"|'(?:\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}|[^'])*'",
  re.DOTALL,
)

# The checks a waiver comment silences; every other check has no legitimate exception.
WAIVABLE_CHECKS = frozenset({
  CHECK_COMMENT_KIND, CHECK_FRAGMENT_ROOT, CHECK_LANGUAGE, CHECK_NAME_FORMAT, CHECK_TEMPLATE_NAME,
  CHECK_INLINE_STYLE, CHECK_NUMERIC_ENTITY, CHECK_CSS_ORDER, CHECK_CSS_SELECTOR_DEPTH, CHECK_CSS_VENDOR,
  CHECK_CSS_COLOUR, CHECK_CSS_IMPORTANT, CHECK_CSS_DUPLICATE,
})

# The elements and the attributes the structure checks read.
_TAG_HTML = "html"
_TAG_HEAD = "head"
_TAG_META = "meta"
_TAG_TITLE = "title"
_TAG_LINK = "link"
_TAG_STYLE = "style"
_TAG_SCRIPT = "script"
_ATTR_CHARSET = "charset"
_ATTR_REL = "rel"
_REL_STYLESHEET = "stylesheet"

# The statement that names the parent of a template, and the loop variable that names no item.
_STMT_EXTENDS = "extends"
_LOOP_ITEM = "item"

# The head of a comment line that is a marker or opens a knowledge block, and a directive of the external linter.
_MARKER_HEAD_RE = re.compile(r"(?:TODO|TMP|DBG|ref|guard|opt|limit|Decision|waiver|Contract):|Domain\(")
_DIRECTIVE_RE = re.compile(r"djlint:\s*(?:off|on)\b", re.IGNORECASE)

# The word after the at sign of a style statement, the import statement, and the statements that may come
# before the rules of a sheet.
_AT_WORD_RE = re.compile(r"@[\w-]+")
_AT_IMPORT = "@import"
_AT_LEADING = frozenset({ _AT_IMPORT, "@charset", "@layer" })

# The most compound selectors a selector may chain, a bracket group with no group inside it, and the signs
# that join two compound selectors.
_MAX_COMPOUNDS = 3
_PAREN_GROUP_RE = re.compile(r"\([^()]*\)")
_COMBINATOR_RE = re.compile(r"[>+~]")

# A property, a value or a function that carries the prefix of one browser.
_VENDOR_NAME_RE = re.compile(r"(?<![\w-])-(?:webkit|moz|ms|o)-[\w-]+")

# The groups a rule orders its declarations by, from the outside in: the name of each group and its properties.
# An entry that ends with `*` covers every property that starts with the text before it.
CSS_ORDER_GROUPS = (
  ( "position and layout", (
    "position", "inset", "inset-*", "top", "right", "bottom", "left", "z-index", "display", "flex", "flex-*",
    "grid", "grid-*", "gap", "row-gap", "column-gap", "align-*", "justify-*", "place-*", "order", "float", "clear",
    "overflow", "overflow-*", "visibility",
  ) ),
  ( "box model", (
    "box-sizing", "width", "height", "min-*", "max-*", "aspect-ratio", "margin", "margin-*", "padding",
    "padding-*", "border", "border-*",
  ) ),
  ( "typography", (
    "font", "font-*", "line-height", "letter-spacing", "word-spacing", "text-*", "white-space", "word-break",
    "overflow-wrap", "vertical-align", "list-style", "list-style-*", "color",
  ) ),
  ( "visual", (
    "background", "background-*", "box-shadow", "opacity", "outline", "outline-*", "filter", "backdrop-filter",
    "transform", "transform-*", "cursor", "pointer-events", "user-select",
  ) ),
  ( "motion", (
    "transition", "transition-*", "animation", "animation-*", "will-change",
  ) ),
)

# The sign that ends a prefix entry of the groups, and the vendor prefix of a property name.
_PREFIX_MARK = "*"
_VENDOR_PREFIX_RE = re.compile(r"-[a-z]+-")

# The statements that define names or take part in the order of a template.
_STMT_SET = "set"
_STMT_FOR = "for"
_STMT_MACRO = "macro"
_STMT_BLOCK = "block"
_STMT_IMPORT = "import"
_STMT_FROM = "from"
_IMPORT_NAMES = frozenset({ _STMT_IMPORT, _STMT_FROM })
_SCOPE_NAMES = frozenset({ _STMT_MACRO, _STMT_BLOCK })

# A template expression or statement, and the same with its text after the opening delimiter captured.
_TPL_TAG_RE = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.DOTALL)
_STMT_REST_RE = re.compile(r"\{%[-+]?\s*\w+(.*?)[-+]?%\}", re.DOTALL)

# A string literal inside a template tag.
_TPL_STRING_RE = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"", re.DOTALL)

# An `=` that assigns or names a keyword argument: one that is no part of a comparison.
_ASSIGN_RE = re.compile(r"(?<![=!<>])=(?!=)")

# A snake_case template name, with the leading underscore of a private macro; and a plain identifier.
_TPL_NAME_RE = re.compile(r"_?[a-z][a-z0-9]*(?:_[a-z0-9]+)*")
_IDENTIFIER_RE = re.compile(r"[^\W\d]\w*")

# The pieces of the statements that define names: the targets of a loop, the name and the parameters of a
# macro, the name of a block, the alias of an import, and the word that starts the list of imported names.
_FOR_TARGETS_RE = re.compile(r"(.*?)\sin\s", re.DOTALL)
_MACRO_HEAD_RE = re.compile(r"\s*(\w+)\s*\((.*)\)\s*", re.DOTALL)
_BLOCK_NAME_RE = re.compile(r"\s*(\w+)")
_ALIAS_RE = re.compile(r"\bas\s+(\w+)")
_IMPORT_WORD_RE = re.compile(r"\bimport\b")

# The brackets that nest commas inside one item of a list, the sign of a filter, and the private-name mark.
_NEST_OPEN = "([{"
_NEST_CLOSE = ")]}"
_PIPE = "|"
_UNDERSCORE = "_"

# A line of a wrapped value that only closes a bracket group.
_GROUP_CLOSE_RE = re.compile(r"\)[\s,;)]*")

# Width of one level of indentation.
_INDENT_STEP = 2

# Fewest characters a class, an id or a custom property name may have.
_MIN_NAME_LENGTH = 3

# Elements whose content is another language or keeps its layout, and so is not checked.
_OPAQUE_TAGS = frozenset({ "script", "pre", "textarea" })

# The prefix of a statement that ends a template block, and the statements that continue one.
_END_PREFIX = "end"
_BRANCH_NAMES = frozenset({ "else", "elif" })

# The attributes whose values are checked.
_ATTR_CLASS = "class"
_ATTR_ID = "id"
_ATTR_STYLE = "style"

# What a checked name is called in a finding.
_KIND_CLASS = "class"
_KIND_ID = "id"
_KIND_PROPERTY = "custom property"
_KIND_COMMENT = "comment"

# The openers of the three comment syntaxes that matter to the choice of syntax, and of a template expression.
_HTML_COMMENT_OPEN = "<!--"
_TPL_COMMENT_OPEN = "{#"
_TPL_EXPR_OPEN = "{{"

# The lines that end an open tag when they stand alone.
_TAG_ENDS = frozenset({ ">", "/>" })

# The character a tab is, the closing brace of a style rule, and the sign that opens an at-rule.
_TAB = "\t"
_BRACE_CLOSE = "}"
_AT_SIGN = "@"

# The at-rule that declares a custom property, and the prefix of a custom property name.
_AT_PROPERTY = "@property"
_CUSTOM_PREFIX = "--"

# What may follow a semicolon on its line without being a second declaration: the end of the rule, a comment,
# a template statement or comment, and the close tag of the style element.
_AFTER_END_OK = ( "}", "/*", "{%", "{#", "</" )

# The header of a contract block, the reserved group of a domain block, and the separator of group segments.
_CONTRACT_HEADER = "Contract:"
_UNFILED_GROUP = "unfiled"
_GROUP_SEP = "."

# Character that stands in for masked text: never whitespace, never part of a name.
_FILLER = "\x01"

# A line terminator, and a run of whitespace.
_NEWLINE = "\n"
_LINE_ENDS = ( "\n", "\r\n" )
_SPACE_RE = re.compile(r"\s")
_WORD_RE = re.compile(r"\S+")

# The place of a parse error inside its message, left out of the finding.
_OFFSET_RE = re.compile(r" at offset \d+")

# A template construct of any of the three kinds.
_TPL_RE = re.compile(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", re.DOTALL)

# A numeric character reference, decimal or hexadecimal.
_ENTITY_RE = re.compile(r"&#(?:[xX][0-9a-fA-F]+|\d+);")

# A kebab-case name: lowercase words of letters and digits joined by single hyphens.
_KEBAB_RE = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")

# A marker comment with nothing after its colon, the header of a domain block, and a title line.
_BARE_MARKER_RE = re.compile(r"(TODO|TMP|DBG|ref|guard|opt|limit|Decision|waiver):\s*")
_DOMAIN_RE = re.compile(r"Domain\(([^)]*)\):\s*")
_TITLE_RE = re.compile(r"# \S")

# A path to a `.md` file in prose, optionally followed by a decision-record suffix `#D-NNN`, the group of the path
# and the group of the suffix, and the prefix of a path relative to the current directory.
_SPEC_PATH_RE = re.compile(r"(?<![\w./-])((?:\./)?[\w.-]+(?:/[\w.-]+)*\.md)(?![\w/-])(#D-\d+)?")
_SPEC_PATH_GROUP = 1
_SPEC_RECORD_GROUP = 2
_HERE_PREFIX = "./"
_PATH_SEP = "/"

# A run of exactly two backticks: the inline-code flavour of reStructuredText, not of this canon.
_DOUBLE_BACKTICK_RE = re.compile(r"(?<!\x60)\x60\x60(?!\x60)")

# The markers whose clause has a shape of its own, the dash that parts a decision from its reason, and the
# statement a guard stands above.
_LIMIT_HEAD = "limit:"
_DECISION_HEAD = "Decision:"
_GUARD_HEAD = "guard:"
_DECISION_DASH_RE = re.compile(r"—|\s-(?:\s|$)")
_CONDITION_RE = re.compile(r"\s*\{%[-+]?\s*(?:if|elif)\b")

# The parts of a style sheet that hold no names and no values of their own: strings, comments, template
# constructs and the argument of `url()`; and an attribute selector, which holds no class or id.
_CSS_OPAQUE_RE = re.compile(
  r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|/\*.*?\*/|\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}|url\([^)]*\)",
  re.DOTALL | re.IGNORECASE,
)
_CSS_BRACKET_RE = re.compile(r"\[[^\]]*\]")

# A hex colour as a value token, a colour function, and the importance flag of a declaration.
_HEX_COLOUR_RE = re.compile(r"(?<![\w-])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\w-])")
_COLOUR_FUNCTION_RE = re.compile(r"(?<![\w-])(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(", re.IGNORECASE)
_IMPORTANT_RE = re.compile(r"!\s*important\b", re.IGNORECASE)

# The head of a keyframes at-rule, with or without a vendor prefix.
_KEYFRAMES_RE = re.compile(r"@(?:-[a-z]+-)?keyframes\b", re.IGNORECASE)

# A custom property name, and a class and an id selector.
_CUSTOM_PROPERTY_RE = re.compile(r"(?<![\w-])--([\w-]+)")
_CLASS_SELECTOR_RE = re.compile(r"\.(?!\d)([\w-]+)")
_ID_SELECTOR_RE = re.compile(r"#(?!\d)([\w-]+)")

# The brackets that nest a selector list inside a selector, and the separator of a selector list.
_PAREN_OPEN = "("
_PAREN_CLOSE = ")"
_COMMA = ","
_COLON = ":"
_SPACE = " "

# Messages of the findings that name no value.
_MSG_TAB = "tab in leading whitespace"
_MSG_TRAILING = "trailing whitespace"
_MSG_NO_NEWLINE = "the file does not end with a newline"
_MSG_EXTRA_NEWLINES = "the file ends with more than one newline"
_MSG_DOUBLE_BLANK = "two blank lines in a row"
_MSG_BLANK_AFTER_OPEN = "blank line directly after an opening line"
_MSG_BLANK_BEFORE_CLOSE = "blank line directly before a closing line"
_MSG_COMMENT_CAPITAL = "a purpose comment starts with a capital letter; the canon wants a lowercase one"
_MSG_COMMENT_PLACEMENT = "a comment shares its line with markup or CSS: it stands on lines of its own"
_MSG_BLOCK_NOT_APART_ABOVE = "a knowledge block is not separated by a blank line from what stands above it"
_MSG_BLOCK_NOT_APART_BELOW = "a knowledge block is not separated by a blank line from what stands below it"
_MSG_CHARSET_NOT_FIRST = "`<meta charset>` is not the first element of `<head>`"
_MSG_TITLE_LATE = "`<title>` comes after a stylesheet or a script"
_MSG_SHEET_AFTER_SCRIPT = "a stylesheet comes after a script"
_MSG_FRAGMENT_ROOT = "a fragment holds one root construct: this is a second root"
_MSG_MACRO_FILE_STRAY = "a file of macros holds macros only: this top-level construct is no macro"
_MSG_LOOP_ITEM = "loop variable `item` does not name what the loop walks"
_MSG_SET_AFTER_SCOPE = "a top-level `{% set %}` after a top-level macro or block"
_MSG_IMPORT_LATE = "`@import` after a rule"
_MSG_TAG_FITS = "a wrapped tag that fits the line limit on one line"
_MSG_DECLARATION_BLANK = "blank line between two declarations of one rule"
_MSG_RULES_NO_BLANK ="two rules with no blank line between them"
_MSG_ATTR_UNQUOTED = "attribute value without quotes"
_MSG_ATTR_SINGLE = "attribute value in single quotes that holds no double quote"
_MSG_TPL_SINGLE = "string literal in single quotes inside a template tag"
_MSG_TPL_DOUBLE = "string literal in double quotes inside a template tag of a double-quoted attribute value"
_MSG_TWO_IMPORTS = "two import statements on one line"
_MSG_VIEWPORT_LATE = "the viewport `<meta>` comes after the `<title>`"
_MSG_TWO_PARTS = "two comma-separated parts of a wrapped value on one line"
_MSG_TPL_SPACING ="`=` inside a template tag without exactly one space on each side"
_MSG_MACRO_AFTER_BLOCK = "a top-level `{% macro %}` after a top-level `{% block %}`"
_MSG_TAG_FIRST_ATTR ="the first attribute of a wrapped tag is not on the line of the tag name"
_MSG_CONTRACT_TEXT = "`Contract:` carries text after its colon: the promise goes on the lines below"
_MSG_BRACE_SPACE = "`{` is not preceded by exactly one space"
_MSG_TAG_END_ALONE ="the closing `>` of a wrapped tag stands alone on its line"
_MSG_BLOCK_COMMENT = "a block that follows a blank line does not start with a comment"
_MSG_CONTRACT_EMPTY = "`Contract:` has no text below it"
_MSG_LIMIT_SHAPE = "`limit:` has no comma between the ceiling and the upgrade path"
_MSG_DECISION_SHAPE = "`Decision:` has no dash between the choice and the reason"
_MSG_GUARD_PLACE = "`guard:` does not stand directly above an `{% if %}` or an `{% elif %}`"
_MSG_DOMAIN_UNFILED = "`Domain(unfiled):` block: its group is not in the domain-groups dictionary yet"
_MSG_DOMAIN_TITLE = "the first text line of a `Domain(…):` block is not a `# Title`"
_MSG_COMMENT_KIND = "HTML comment in a file that holds template tags: use `{# … #}`"
_MSG_INLINE_STYLE = "`style` attribute whose value carries no template expression"
_MSG_BRACE_OPEN = "`{` is not at the end of the selector line"
_MSG_BRACE_CLOSE = "`}` is not alone on its line"
_MSG_TWO_DECLARATIONS = "two declarations on one line"
_MSG_TWO_SELECTORS = "two selectors on one line"
_MSG_NO_SEMICOLON = "declaration without its `;`"
_MSG_COLON = "a space before the colon of a declaration, or not exactly one after it"
_MSG_IMPORTANT = "`!important`"
_MSG_COMMENT_MARKUP = "double backticks in a comment: use single backticks for inline code"


# ----------------------------------------------------------------------------------------
class IssueLog:
  """
  Log of what the checks of one file found.

  Collects each distinct issue once, as its line, its check and its message.
  """

  def __init__(self) -> None:
    """
    Start an empty log.
    """

    # the issues found so far, in the order they were found, and the same issues for telling a repeat
    self._issues: list[tuple[int, str, str]] = []
    self._seen: set[tuple[int, str, str]] = set()

  @property
  def issues(self) -> list[tuple[int, str, str]]:
    """
    Issues found so far, each as its 1-based line, its check and its message.
    """

    return self._issues

  def add(self, line: int, check: str, message: str) -> None:
    """
    Record an issue, unless the same one is already there.

    Args:
      line: 1-based line the issue names.
      check: Name of the check.
      message: What is wrong.
    """

    # the same issue on the same line is reported once
    issue = ( line, check, message )
    if issue not in self._seen:
      self._seen.add(issue)
      self._issues.append(issue)


# ----------------------------------------------------------------------------------------
class SourceLayout:
  """
  Layout facts of a parsed file that the checks share.

  Answers where lines and tokens sit in the structure of a parsed file.

  Attributes:
    source: File the facts are about.
    opaque_lines: Lines inside an element whose content is not checked.
    opaque_tokens: Indexes of the tokens inside such an element.
    openers: Construct each token opens, by the index of its first token.
    closers: Construct each closing token closes, by the index of that token.
    owners: Innermost construct each token sits in, by token index.
  """

  def __init__(self, source: MarkupSource) -> None:
    """
    Work out the layout facts of a file.

    Args:
      source: File to describe.
    """

    # the file the facts are about
    self.source: MarkupSource = source

    # the lines and the tokens inside an element whose content is not checked
    self.opaque_lines: set[int] = set()
    self.opaque_tokens: set[int] = set()

    # the construct each token opens and closes, and the innermost construct each token sits in
    self.openers: dict[int, Node] = {}
    self.closers: dict[int, Node] = {}
    self.owners: list[Node | None] = [ None ] * len(source.tokens)

    # the facts are worked out once; a file that does not parse has no constructs
    self._mark_opaque()
    if source.root is not None:
      self._index_nodes(source.root)

  def _mark_opaque(self) -> None:
    """
    Mark the lines and the tokens inside the elements whose content is not checked.
    """

    # each such element is opaque from the line after its open tag to the line before its close tag
    tokens = self.source.tokens
    for idx, token in enumerate(tokens):
      # only an open tag of such an element that can hold content starts an opaque span
      if token.kind is not TokenKind.OPEN_TAG or token.is_leaf or token.name not in _OPAQUE_TAGS:
        continue

      # the span ends at the next close tag of the same name, or at the end of a file that never closes it
      closer = next(( later for later in range(idx + 1, len(tokens))
                      if tokens[later].kind is TokenKind.CLOSE_TAG and tokens[later].name == token.name ),
                    len(tokens))
      end_line = len(self.source.lines) + 1
      if closer < len(tokens):
        end_line = self.source.line_of(tokens[closer].start)
      self.opaque_tokens.update(range(idx + 1, closer))
      self.opaque_lines.update(range(self.source.line_of(token.end - 1) + 1, end_line))

  def _index_nodes(self, root: Node) -> None:
    """
    Record which construct each token opens, closes and sits in.

    Args:
      root: Node that stands for the whole file.
    """

    # a construct is visited before the constructs it holds, so the innermost one is recorded last
    pending = [ root ]
    while pending:
      node = pending.pop()
      for idx in range(node.start, node.end + 1):
        self.owners[idx] = node
      pending.extend(node.children)

      # the whole file opens and closes at no token
      if node.kind is NodeKind.ROOT:
        continue
      self.openers[node.start] = node
      if self._is_closed(node):
        self.closers[node.end] = node

  def _is_closed(self, node: Node) -> bool:
    """
    Tell whether a construct ends at a token that closes it.

    Args:
      node: Construct to inspect.

    Returns:
      True for an element ended by its close tag, a template block ended by its end statement and a style rule
      ended by its closing brace.
    """

    # guard: a construct of one token holds nothing and is closed by nothing
    if node.end == node.start:
      return False

    # each kind of construct has its own closing token
    last = self.source.tokens[node.end]
    if node.kind is NodeKind.ELEMENT:
      return last.kind is TokenKind.CLOSE_TAG and last.name == node.name
    if node.kind is NodeKind.BLOCK:
      return last.kind is TokenKind.STATEMENT and last.name == _END_PREFIX + node.name
    return node.kind is NodeKind.RULE and last.kind is TokenKind.CSS_CLOSE

  def list_nodes(self) -> Iterator[Node]:
    """
    List every construct of the file.

    Yields:
      Each construct once, the whole file left out.
    """

    yield from self.openers.values()

  def is_blank(self, line: int) -> bool:
    """
    Tell whether a line holds nothing but whitespace.

    Args:
      line: 1-based line number.

    Returns:
      True for a line with no content.
    """

    return not self.source.lines[line - 1].strip()

  def find_line_token(self, line: int) -> tuple[int, int] | None:
    """
    Find the token the content of a line begins in.

    Args:
      line: 1-based line number.

    Returns:
      The offset the content begins at with the index of the token that covers it, or None for a blank line and
      for a file with no tokens.
    """

    # guard: a blank line has no content
    if (offset := self.source.find_content_start(line)) is None:
      return None

    # guard: no token covers the offset
    if (idx := self.source.find_token_at(offset)) is None:
      return None
    return offset, idx

  def opening_offset(self, node: Node) -> int:
    """
    Return the offset a construct begins at.

    Args:
      node: Construct to locate.

    Returns:
      The offset of the first character of the construct that is not whitespace.
    """

    # the text of a style sheet starts with the whitespace before the item it holds
    token = self.source.tokens[node.start]
    if token.kind is TokenKind.CSS_TEXT:
      raw = self.source.text[token.start:token.end]
      return token.start + len(raw) - len(raw.lstrip())
    return token.start

  def opening_indent(self, node: Node) -> int:
    """
    Return the indentation of the line a construct begins on.

    Args:
      node: Construct to locate.

    Returns:
      The width of the leading whitespace of that line.
    """

    return self.source.indent_of(self.source.line_of(self.opening_offset(node)))

  def child_indent(self, parent: Node) -> int:
    """
    Return the indentation a line directly inside a construct must have.

    Args:
      parent: Construct that holds the line.

    Returns:
      Zero at the top of the file, else one level deeper than the line the construct begins on.
    """

    # the top of the file starts in the first column; anything else is one level deeper than what holds it
    if parent.kind is NodeKind.ROOT:
      return 0
    return self.opening_indent(parent) + _INDENT_STEP

  def find_brace(self, rule: Node) -> int | None:
    """
    Find the opening brace of a style rule.

    Args:
      rule: Style rule to inspect.

    Returns:
      The index of the brace token, or None when the construct has none.
    """

    tokens = self.source.tokens
    return next(( idx for idx in range(rule.start, rule.end + 1) if tokens[idx].kind is TokenKind.CSS_OPEN ), None)

  def head_end_line(self, node: Node) -> int:
    """
    Return the last line of the opening of a construct.

    Args:
      node: Construct to locate.

    Returns:
      The line of the opening brace of a style rule, else the last line of the first token of the construct.
    """

    # a style rule opens at its brace, anything else at the end of its first token
    tokens = self.source.tokens
    if node.kind is NodeKind.RULE and (brace := self.find_brace(node)) is not None:
      return self.source.line_of(tokens[brace].start)
    return self.source.line_of(tokens[node.start].end - 1)

  def is_inside_tag(self, idx: int) -> bool:
    """
    Tell whether a comment is written between the attributes of an open tag.

    Args:
      idx: Index of a comment token.

    Returns:
      True when the comment lies inside the span of an open tag.
    """

    # the comments of a tag come right before the tag in token order, and the tag begins before them
    tokens = self.source.tokens
    later = idx
    while later < len(tokens) and tokens[later].kind is TokenKind.COMMENT:
      later += 1
    return later < len(tokens) and tokens[later].kind is TokenKind.OPEN_TAG \
      and tokens[later].start < tokens[idx].start


# ----------------------------------------------------------------------------------------
class _BaseChecker:
  """
  Base of the groups of checks that run over one file.

  Holds the state every group of checks shares.

  Subclassing:
    - Build a derived group with the layout facts of the file, the settings of the project and the log the issues
      go to, through this constructor.
  """

  def __init__(self, layout: SourceLayout, settings: CheckSettings, log: IssueLog) -> None:
    """
    Prepare a group of checks for one file.

    Args:
      layout: Layout facts of the file.
      settings: Settings of the project.
      log: Log the issues go to.
    """

    # the file and its layout facts
    self._layout: SourceLayout = layout
    self._source: MarkupSource = layout.source
    self._tokens: tuple[Token, ...] = layout.source.tokens

    # the settings of the project, and the log the issues go to
    self._settings: CheckSettings = settings
    self._log: IssueLog = log

  def _raw(self, token: Token) -> str:
    """
    Return the source text of a token.

    Args:
      token: Token to read.

    Returns:
      The text between the offsets of the token.
    """

    return self._source.text[token.start:token.end]

  def _check_name(self, offset: int, kind: str, name: str, *, prefix: str = "") -> None:
    """
    Check the language and the format of a class, an id or a custom property name.

    Args:
      offset: Offset the name is written at.
      kind: What the name is, as a finding calls it.
      name: The name.
      prefix: Sign written before the name that is not part of it, shown in a finding.
    """

    # Domain(htmltool.markup-discipline):
    # # How classes, ids and custom properties are named
    # A class, an id and a custom property are named in kebab-case: lowercase words of letters and digits,
    # the first starting with a letter, joined by single hyphens. A name is at least three characters long;
    # for a custom property the two leading hyphens are not part of the name. The same rule holds where a
    # name is given in markup and where a style sheet selects or reads it. A name is also written in an
    # allowed language. A name that a template builds from data is not a static name and is not judged.
    # A custom property also says what kind of value it holds: its first word is one of a fixed set of
    # categories — a colour, a space, a font, a radius, a shadow, a layer or a duration. A name inside a
    # script, a preformatted block or a text area is not judged.

    # a letter of a language that is not allowed
    line = self._source.line_of(offset)
    subject = f"{kind} `{prefix}{name}`"
    if (foreign := self._settings.find_foreign_letter(name)) is not None:
      self._log.add(line, CHECK_LANGUAGE, self._format_foreign(subject, foreign))

    # a name that is too short or not kebab-case
    if len(name) < _MIN_NAME_LENGTH or _KEBAB_RE.fullmatch(name) is None:
      self._log.add(line, CHECK_NAME_FORMAT, f"{subject} is not kebab-case or is shorter than three characters")

    # a custom property whose first word names no category
    if kind == _KIND_PROPERTY and name.partition(_HYPHEN)[0] not in PROPERTY_CATEGORIES:
      self._log.add(line, CHECK_NAME_FORMAT,
                    f"{subject} does not start with a category: {', '.join(sorted(PROPERTY_CATEGORIES))}")

  def _format_foreign(self, subject: str, foreign: tuple[str, str]) -> str:
    """
    Format the message of a letter outside the allowed languages.

    Args:
      subject: What holds the letter.
      foreign: The letter with the name of its script.

    Returns:
      The message of the finding.
    """

    allowed = ", ".join(self._settings.allowed_languages)
    return f"{subject} is not written in an allowed language: '{foreign[0]}' is {foreign[1]}, allowed: {allowed}"

  @staticmethod
  def _mask(text: str, pattern: re.Pattern[str]) -> str:
    """
    Replace every match of a pattern with filler of the same length.

    Args:
      text: Text to mask.
      pattern: Pattern of the parts to hide.

    Returns:
      The text with each match replaced, every other character at its own offset.
    """

    return pattern.sub(lambda found: _FILLER * len(found.group()), text)

  def _read_value(self, item: TagItem) -> tuple[str, int, int] | None:
    """
    Read how the value of an attribute is quoted and where it stands.

    Args:
      item: Item of an open tag.

    Returns:
      The opening quote of the value, or the equals sign for a value with no quotes, with the offsets of the first
      character of the value and right after its last one; None for an item that has no value.
    """

    # guard: a bare name and a lone template construct have no value
    equals = self._source.text.find(_EQUALS, item.start, item.end)
    if item.value is None or equals < 0:
      return None

    # the value starts after the whitespace that may follow the equals sign
    first = item.end - len(self._source.text[equals + 1:item.end].lstrip())

    # a quoted value runs to its closing quote, whatever is glued after it; any other value is unquoted
    quoted = _QUOTED_VALUE_RE.match(self._source.text, first, item.end)
    if quoted is None:
      return _EQUALS, first, item.end
    return quoted.group()[0], quoted.start() + 1, quoted.end() - 1

  @staticmethod
  def _split_items(text: str) -> list[str]:
    """
    Split a list at its commas, leaving the commas inside brackets alone.

    Args:
      text: Text of the list.

    Returns:
      The items of the list, in order; joined back with commas they give the text.
    """

    # a comma separates two items only outside every bracket
    items: list[str] = []
    depth = 0
    first = 0
    for position, char in enumerate(text):
      if char in _NEST_OPEN:
        depth += 1
      elif char in _NEST_CLOSE:
        depth -= 1
      elif char == _COMMA and depth == 0:
        items.append(text[first:position])
        first = position + 1
    return [ *items, text[first:] ]


# ----------------------------------------------------------------------------------------
class LineChecker(_BaseChecker):
  """
  Checks that read a file line by line and need no structure.

  Reports the layout defects of a file that hold whether or not it can be parsed.
  """

  def check_lines(self) -> None:
    """
    Check every line of the file, the way the file ends and the directives of the external linter it holds.
    """

    # Domain(htmltool.markup-discipline):
    # # What is checked on every line
    # Three rules hold for a file line by line, whether or not it can be parsed. Leading whitespace holds
    # no tab. No line ends with whitespace, and the file ends with exactly one newline; an empty file has
    # no end to judge. No line is longer than the limit, with one exception: a line whose part beyond the
    # limit holds no whitespace is accepted, because that part is one token that cannot be wrapped. The
    # lines inside a script, a preformatted block and a text area are another language's or the author's
    # own layout and are left alone. A file whose text cannot even be split into its pieces has no known
    # elements, so every one of its lines is checked.

    # each line outside the opaque elements
    limit = self._settings.max_line_length
    for line, text in enumerate(self._source.lines, 1):
      # the content of a script, a preformatted block and a text area is not checked
      if line in self._layout.opaque_lines:
        continue

      # a tab among the leading whitespace
      if _TAB in text[:len(text) - len(text.lstrip())]:
        self._log.add(line, CHECK_INDENT, _MSG_TAB)

      # whitespace after the last character
      kept = text.rstrip()
      if kept != text:
        self._log.add(line, CHECK_WHITESPACE, _MSG_TRAILING)

      # a line over the limit whose overflow could be wrapped
      if len(kept) > limit and _SPACE_RE.search(kept, limit) is not None:
        self._log.add(line, CHECK_LINE_LENGTH, f"line is {len(kept)} characters long, the limit is {limit}")
    self._check_file_end()
    self._check_directives()

  def _check_directives(self) -> None:
    """
    Check that the file holds no directive that switches the external linter off or on.
    """

    # Domain(htmltool.lint-pipeline):
    # # Directives of the external linter
    # The external linter obeys a directive written in a file: from the directive that switches it off to
    # the one that switches it on, or to the end of the file, it reports nothing. It reads the directive
    # in any letter case, with or without a space after its colon, with or without rule codes after it,
    # and wherever it stands in a comment of the page, of the template or of another template language,
    # inside a comment statement, or inside the comment of a template expression. Such a directive would
    # exempt lines without a stated reason, so the text of either directive is a finding wherever the
    # file holds it, in any letter case, and no waiver silences it. The waiver stays the only exemption.

    # the text of either directive, wherever the file holds it
    for found in _DIRECTIVE_RE.finditer(self._source.text):
      self._log.add(self._source.line_of(found.start()), CHECK_TOOL_DIRECTIVE,
                    f"tool directive `{found.group()}`: a waiver is the only exemption")

  def _check_file_end(self) -> None:
    """
    Check that the file ends with exactly one newline.
    """

    # guard: an empty file has no end to check
    if not self._source.text:
      return

    # the last character is a newline, and the line before it is not blank; a file of one newline is one empty
    # line that ends with it
    last = len(self._source.lines)
    if not self._source.text.endswith(_NEWLINE):
      self._log.add(last, CHECK_WHITESPACE, _MSG_NO_NEWLINE)
    elif last > 1 and self._layout.is_blank(last):
      self._log.add(last, CHECK_WHITESPACE, _MSG_EXTRA_NEWLINES)


# ----------------------------------------------------------------------------------------
class LayoutChecker(_BaseChecker):
  """
  Checks of the layout of a parsed file.

  Reports where the layout of a parsed file departs from the layout rules.
  """

  def check_layout(self) -> None:
    """
    Run every layout check over the file.
    """

    self._check_indent()
    self._check_blank_lines()
    self._check_tag_wraps()
    self._check_block_comments()

  def _check_indent(self) -> None:
    """
    Check the indentation of every line that opens or closes a construct or holds text.
    """

    # each line with content outside the opaque elements
    for line in range(1, len(self._source.lines) + 1):
      # guard: an opaque line and a blank one have no indentation to judge
      if line in self._layout.opaque_lines or (found := self._layout.find_line_token(line)) is None:
        continue

      # the width of the leading whitespace the line has
      actual = self._source.indent_of(line)

      # guard: a tab in the indentation is reported by the line checks, and its width cannot be counted
      if _TAB in self._source.lines[line - 1][:actual]:
        continue

      # a line the ladder says nothing about is left alone
      expected = self._expected_indent(*found)
      if expected is not None and actual != expected:
        self._log.add(line, CHECK_INDENT, f"indentation is {actual}, expected {expected}")

  def _expected_indent(self, offset: int, idx: int) -> int | None:
    """
    Work out the indentation a line must have.

    Args:
      offset: Offset the content of the line begins at.
      idx: Index of the token that covers the offset.

    Returns:
      The expected width of the leading whitespace, or None for a line the indentation ladder does not place.
    """

    # Domain(htmltool.markup-discipline):
    # # The indentation ladder
    # Markup elements, template blocks and style rules nest in one ladder of two spaces per level. A line
    # that opens a construct — an element, a template statement or expression, a declaration of the
    # document type, a style rule or a style declaration — is indented two spaces deeper than the line on
    # which the construct holding it begins, and a construct at the top of the file starts in the first
    # column. A line of text is placed the same way, two spaces deeper than the line that opened what holds
    # it. A line that closes a construct — a close tag, an end statement, a closing brace — sits at the
    # indentation of the line that opened it, and so do the else and elif branches of a template block.
    # A comment that stands on lines of its own starts in the column a construct would take in its place,
    # so a purpose comment lines up with what it precedes; only its first line is placed. Depth is always
    # measured from the line where the holder begins, never from an absolute level, so one misplaced line
    # is reported once and does not shift the lines inside it. A line that only continues a wrapped tag,
    # a comment, a template tag or a style value is not placed by the ladder, and neither is a comment
    # written between the attributes of a tag, a line whose indentation holds a tab, nor a line inside a
    # script, a preformatted block or a text area.

    # a line of text is one level deeper than the line that opened what holds it
    token = self._tokens[idx]
    owner = self._layout.owners[idx]
    if token.kind is TokenKind.TEXT:
      return self._layout.child_indent(owner) if owner is not None else None

    # a comment on lines of its own takes the column of a construct in its place
    if token.kind is TokenKind.COMMENT:
      is_placed = token.start == offset and owner is not None and not self._layout.is_inside_tag(idx) \
        and bool(self._source.comments.read_lines(token.start, token.end))
      return self._layout.child_indent(owner) if is_placed and owner is not None else None

    # a closing line sits at the indentation of the line that opened the construct
    if token.start == offset and (closed := self._layout.closers.get(idx)) is not None:
      return self._layout.opening_indent(closed)

    # a line that opens no construct only continues one, and the ladder does not place it
    node = self._layout.openers.get(idx)
    if node is None or node.parent is None or self._layout.opening_offset(node) != offset:
      return None

    # a branch of a template block sits at the indentation of the block
    if token.kind is TokenKind.STATEMENT and token.name in _BRANCH_NAMES and node.parent.kind is NodeKind.BLOCK:
      return self._layout.opening_indent(node.parent)
    return self._layout.child_indent(node.parent)

  def _check_blank_lines(self) -> None:
    """
    Check that no two blank lines follow each other and none hugs the opening or the closing of a construct.
    """

    # Domain(htmltool.markup-discipline):
    # # Where a blank line may stand
    # A blank line separates two logical blocks, and one is always enough: two blank lines never follow
    # each other. A blank line never stands directly after the line that opens a construct nor directly
    # before the line that closes the same construct, because the first and the last line inside a
    # construct belong to it without a gap. The content of a script, a preformatted block and a text area
    # is exempt, down to the constructs nested inside it.

    # two blank lines in a row, outside the opaque elements
    for line in range(2, len(self._source.lines) + 1):
      if line not in self._layout.opaque_lines and self._layout.is_blank(line) and self._layout.is_blank(line - 1):
        self._log.add(line, CHECK_BLANK_LINES, _MSG_DOUBLE_BLANK)

    # a blank line right inside a construct, at its top or at its bottom
    for node in self._layout.closers.values():
      # the content of an opaque element is not checked, and neither is a construct nested inside one
      if (node.kind is NodeKind.ELEMENT and node.name in _OPAQUE_TAGS) or node.start in self._layout.opaque_tokens:
        continue
      self._check_edge_blanks(node)

  def _check_edge_blanks(self, node: Node) -> None:
    """
    Check the first and the last line inside a closed construct for a blank line.

    Args:
      node: Construct ended by its own closing token.
    """

    # the first line inside the construct, and the line its closing token stands on
    first_inner = self._layout.head_end_line(node) + 1
    closer = self._tokens[node.end]
    close_line = self._source.line_of(closer.start)

    # a blank line directly after the opening line
    has_top_blank = first_inner < close_line and self._layout.is_blank(first_inner)
    if has_top_blank:
      self._log.add(first_inner, CHECK_BLANK_LINES, _MSG_BLANK_AFTER_OPEN)

    # a blank line directly before a closing line; a lone blank line inside the construct is reported once
    is_closing_line = self._source.find_content_start(close_line) == closer.start
    last_inner = close_line - 1
    if is_closing_line and last_inner >= first_inner and self._layout.is_blank(last_inner) \
        and not (has_top_blank and last_inner == first_inner):
      self._log.add(last_inner, CHECK_BLANK_LINES, _MSG_BLANK_BEFORE_CLOSE)

  def _check_tag_wraps(self) -> None:
    """
    Check every open tag written over several lines.
    """

    # each open tag outside the opaque elements that does not fit one line
    for idx, token in enumerate(self._tokens):
      if token.kind is TokenKind.OPEN_TAG and idx not in self._layout.opaque_tokens \
          and self._source.line_of(token.start) != self._source.line_of(token.end - 1):
        self._check_tag_wrap(token)

  def _check_tag_wrap(self, tag: Token) -> None:
    """
    Check the continuation lines of one wrapped open tag.

    Args:
      tag: Open tag written over several lines.
    """

    # Domain(htmltool.markup-discipline):
    # # How an opening tag is wrapped
    # A tag that fits the line stays on one line: a wrapped tag whose name and attributes, joined by single
    # spaces at the indentation of the tag, stay within the line limit is a finding on its first line,
    # unless one of its attribute values is itself written over several lines.
    # An opening tag that does not fit one line keeps its name and its first attribute on the first line.
    # A tag whose first attribute starts on a later line is a finding on the line of the tag name. Every
    # following line starts an attribute in the column of the first attribute, so the attributes form one
    # straight column. The closing bracket ends the line of the last attribute and never stands on a line
    # of its own. A line that only continues an attribute value written over several lines starts no
    # attribute and is not aligned. A tag inside a script, a preformatted block or a text area is not
    # judged.

    # the first attribute shares the line of the tag name
    items = TagReader.parse_items(self._source.text, tag)
    first_line = self._source.line_of(tag.start)
    if items and self._source.line_of(items[0].start) != first_line:
      self._log.add(first_line, CHECK_TAG_WRAP, _MSG_TAG_FIRST_ATTR)

    # the tag written on one line: its name and its items joined by single spaces, then its closing bracket
    parts = [ self._source.text[item.start:item.end] for item in items ]
    closing = len(_SELF_CLOSE_END) if self._raw(tag).endswith(_SELF_CLOSE_END) else 1
    width = self._source.column_of(tag.start) + 1 + len(_SPACE.join(( tag.name, *parts ))) + closing
    if width <= self._settings.max_line_length and not any(_NEWLINE in part for part in parts):
      self._log.add(first_line, CHECK_TAG_WRAP, _MSG_TAG_FITS)

    # the column the attributes line up in: that of the first attribute, or the one it would take
    column = self._source.column_of(tag.start) + len(tag.name) + 2
    if items:
      column = self._source.column_of(items[0].start)

    # each following line of the tag
    starts = { item.start for item in items }
    for line in range(first_line + 1, self._source.line_of(tag.end - 1) + 1):
      # guard: a blank line inside the tag starts nothing
      if (offset := self._source.find_content_start(line)) is None:
        continue

      # the closing bracket alone on the last line
      if self._source.text[offset:tag.end] in _TAG_ENDS:
        self._log.add(line, CHECK_TAG_WRAP, _MSG_TAG_END_ALONE)

      # a line that starts an attribute outside the column of the first one
      elif offset in starts and self._source.column_of(offset) != column:
        self._log.add(line, CHECK_TAG_WRAP,
                      f"continuation line starts in column {self._source.column_of(offset) + 1}, "
                      f"the first attribute is in column {column + 1}")

  def _check_block_comments(self) -> None:
    """
    Check that every block after a blank line starts with a comment.
    """

    # each line with content that follows a blank line, outside the opaque elements
    for line in range(2, len(self._source.lines) + 1):
      # guard: only a line right after a blank one starts a block
      if line in self._layout.opaque_lines or not self._layout.is_blank(line - 1):
        continue

      # the first line of the block must be a comment, unless it closes a construct or continues one
      found = self._layout.find_line_token(line)
      if found is not None and not self._is_block_start_legal(*found):
        self._log.add(line, CHECK_BLOCK_COMMENT, _MSG_BLOCK_COMMENT)

  def _is_block_start_legal(self, offset: int, idx: int) -> bool:
    """
    Tell whether a line may follow a blank line as it is.

    Args:
      offset: Offset the content of the line begins at.
      idx: Index of the token that covers the offset.

    Returns:
      True for a comment that stands on lines of its own and does not open with a waiver, for a closing line and
      for a line that only continues a construct; False for any other line.
    """

    # Domain(htmltool.markup-discipline):
    # # The purpose comment of a block
    # A block is any chunk of markup or style that follows a blank line, and every block starts with a
    # comment that says what it is for. The comment stands on lines of its own, in any of the three
    # comment syntaxes; a comment that shares its line with markup does not count. A line that closes a
    # construct — a close tag, an end statement, an else or elif branch, a closing brace — starts no
    # block and needs no comment. A waiver is no purpose comment: it exempts a line from a rule and says
    # nothing of what the block is for, so a block that opens with one still lacks its comment, while
    # any other marker and a knowledge block count. The check proves only that the comment is there,
    # never that it states a real purpose. The lines inside a script, a preformatted block and a text area
    # start no block.

    # a comment counts when it stands on lines of its own and does not open with a waiver
    token = self._tokens[idx]
    if token.kind is TokenKind.COMMENT:
      contents = self._source.comments.read_lines(token.start, token.end)
      return bool(contents) and not contents[min(contents)].startswith(_WAIVER_HEAD)

    # text always starts a block; a style item does where it begins, not where it continues
    if token.kind is TokenKind.TEXT:
      return False
    if token.kind is TokenKind.CSS_TEXT:
      node = self._layout.openers.get(idx)
      return node is None or self._layout.opening_offset(node) != offset

    # a line that continues a tag or a template tag starts nothing; a closing line takes no comment
    if token.start != offset or token.kind in ( TokenKind.CLOSE_TAG, TokenKind.CSS_CLOSE, TokenKind.SCRIPT ):
      return True
    return token.kind is TokenKind.STATEMENT \
      and (token.name in _BRANCH_NAMES or (token.name.startswith(_END_PREFIX) and token.name != _END_PREFIX))


# ----------------------------------------------------------------------------------------
class CommentChecker(_BaseChecker):
  """
  Checks of the comments of a parsed file.

  Reports the comments of a parsed file that break the comment rules.
  """

  def check_comments(self) -> None:
    """
    Run every comment check over the file.
    """

    # the comments outside the opaque elements, by token index
    comments = [ ( idx, token ) for idx, token in enumerate(self._tokens)
                 if token.kind is TokenKind.COMMENT and idx not in self._layout.opaque_tokens ]
    self._check_kinds(comments)
    self._check_placements(comments)
    self._check_languages(comments)
    self._check_markers(comments)
    self._check_spec_links(comments)
    self._check_markup(comments)

  def _check_placements(self, comments: list[tuple[int, Token]]) -> None:
    """
    Check that every comment stands on lines of its own.

    Args:
      comments: Comments of the file, each with its token index.
    """

    # Domain(htmltool.markup-discipline):
    # # Where a comment stands
    # A comment stands on lines of its own, in all three comment syntaxes: nothing but whitespace comes
    # before its opening fence on its first line or after its closing fence on its last line. A comment
    # that shares a line with markup or with a style declaration is a finding, and so is a template
    # comment written between the attributes of a tag. A comment inside a script, a preformatted block or
    # a text area is not judged.

    # a comment that shares a line with markup, or sits between the attributes of a tag
    for idx, token in comments:
      if self._layout.is_inside_tag(idx) or not self._source.comments.read_lines(token.start, token.end):
        self._log.add(self._source.line_of(token.start), CHECK_COMMENT_PLACEMENT, _MSG_COMMENT_PLACEMENT)

  def _check_kinds(self, comments: list[tuple[int, Token]]) -> None:
    """
    Check that a template holds no markup comment.

    Args:
      comments: Comments of the file, each with its token index.
    """

    # Domain(htmltool.markup-discipline):
    # # Which comment syntax a file uses
    # A file that holds any template tag — a statement, an expression or a template comment — is a
    # template, and its comments are template comments, which never reach the browser. A markup comment in
    # such a file ships to every visitor and is a finding, unless a waiver says the browser must receive
    # it. A file with no template tag is a plain page, where the markup comment is the only syntax there
    # is. Style comments are the only syntax of a style sheet and are never judged by this rule, nor is a
    # comment inside a script, a preformatted block or a text area.

    # a file is a template when it holds a statement, an expression or a template comment
    is_template = any(token.kind in ( TokenKind.STATEMENT, TokenKind.EXPRESSION ) for token in self._tokens) \
      or any(self._raw(token).startswith(_TPL_COMMENT_OPEN) for _, token in comments)

    # a plain page has no other comment syntax to use
    if not is_template:
      return

    # every markup comment of the template
    for _, token in comments:
      if self._raw(token).startswith(_HTML_COMMENT_OPEN):
        self._log.add(self._source.line_of(token.start), CHECK_COMMENT_KIND, _MSG_COMMENT_KIND)

  def _check_languages(self, comments: list[tuple[int, Token]]) -> None:
    """
    Check that every comment is written in an allowed language.

    Args:
      comments: Comments of the file, each with its token index.
    """

    # each line of each comment is judged on its own, so a finding names the line of the letter
    for _, token in comments:
      first_line = self._source.line_of(token.start)
      for shift, part in enumerate(self._raw(token).split(_NEWLINE)):
        if (foreign := self._settings.find_foreign_letter(part)) is not None:
          self._log.add(first_line + shift, CHECK_LANGUAGE, self._format_foreign(_KIND_COMMENT, foreign))

  def _check_spec_links(self, comments: list[tuple[int, Token]]) -> None:
    """
    Check that no comment points at a spec file by its path.

    Args:
      comments: Comments of the file, each with its token index.
    """

    # Domain(htmltool.markup-discipline):
    # # Spec paths in comments
    # A comment states a rule itself and never points at the spec file that holds it, because a path to a
    # spec goes stale the moment the spec is moved or renamed and the reader is left with a dead pointer
    # instead of the rule. The check is off until the project lists its spec directories. A path is a spec
    # path only when it names a markdown file and a listed directory is the whole start of it, with or
    # without a trailing slash and ignoring a leading current-directory prefix on either side: a directory
    # that merely appears in the middle of a path, or whose name only begins like a listed one, does not
    # count. Whether the file exists is irrelevant, since the fault is the pointer, not its target. The one
    # pointer the canon allows is the token that links a recorded decision, a path followed by a decision
    # number, and only on the line of a decision marker comment; the same token in any other comment or on
    # a continuation line of a decision is a finding like any other spec path. All three comment syntaxes
    # are read; visible text, attribute values, template expressions and the content of a script, a
    # preformatted block or a text area are never read. One finding is reported per path, on its line.

    # each listed directory with exactly one trailing separator, so a directory only begins like it never matches
    directories = [ name + _PATH_SEP for entry in self._settings.spec_link_paths
                    if (name := entry.strip().removeprefix(_HERE_PREFIX).rstrip(_PATH_SEP)) ]

    # guard: no spec directory is configured, so the check is off
    if not directories:
      return

    # every line of every comment, the line a decision marker opens being the only one that may link a record
    for _, token in comments:
      decisions = { line for line, content in self._source.comments.read_lines(token.start, token.end).items()
                    if content.startswith(_DECISION_HEAD) }
      first_line = self._source.line_of(token.start)
      for shift, part in enumerate(self._raw(token).split(_NEWLINE)):
        for match in _SPEC_PATH_RE.finditer(part):
          path = match.group(_SPEC_PATH_GROUP).removeprefix(_HERE_PREFIX)
          if first_line + shift in decisions and match.group(_SPEC_RECORD_GROUP):
            continue
          if any(path.startswith(directory) for directory in directories):
            self._log.add(first_line + shift, CHECK_SPEC_LINK,
                          f"comment points at the spec file `{path}`: a spec path goes stale when the spec "
                          "moves, state the rule itself")

  def _check_markup(self, comments: list[tuple[int, Token]]) -> None:
    """
    Check that no comment wraps inline code in double backticks.

    Args:
      comments: Comments of the file, each with its token index.
    """

    # Domain(htmltool.markup-discipline):
    # # Single-backtick inline code in comments
    # Inline code in a comment and in a knowledge block is wrapped in a single backtick, never the
    # double-backtick pair that reStructuredText uses for the same purpose. A run of exactly two backticks
    # is the wrong flavour; a full triple-backtick fence is a different construct and is allowed. Only
    # comments are read, in all three syntaxes: in visible text and in an attribute value a run of two
    # backticks can be content the page shows. A comment inside a script, a preformatted block or a text
    # area is not judged. One finding is reported per comment line that carries such a run.

    # each line of each comment is judged on its own, so a finding names the line of the run
    for _, token in comments:
      first_line = self._source.line_of(token.start)
      for shift, part in enumerate(self._raw(token).split(_NEWLINE)):
        if _DOUBLE_BACKTICK_RE.search(part) is not None:
          self._log.add(first_line + shift, CHECK_COMMENT_MARKUP, _MSG_COMMENT_MARKUP)

  def _check_markers(self, comments: list[tuple[int, Token]]) -> None:
    """
    Check the clause of every marker comment and the shape of every knowledge block.

    Args:
      comments: Comments of the file, each with its token index.
    """

    # Domain(htmltool.marker-grammar):
    # # What a marker comment must carry
    # A marker is a comment line that starts with a fixed prefix, and each one carries a clause after its
    # colon: a temporary marker, a reference, a guard, an optimisation note, a limit, a decision and a
    # waiver with nothing after the colon are findings. Three markers also have a shape. A limit names its
    # ceiling and its upgrade path with a comma between them. A decision names its choice and its reason
    # with a dash between them: an em dash, or a hyphen with whitespace before it and whitespace or the end
    # of the line after it, so a hyphen inside a word does not count. A guard stands directly above the
    # condition it marks: the next line below it that is neither blank nor a comment line must open an if
    # or an elif template statement. None of these findings can be waived. A contract block is the
    # exception in form: its
    # header stands alone on its line and the promise follows on the comment lines directly below, so a
    # header that carries text after its colon is a finding, and so is one with no text below it. A
    # domain block names its group in brackets: the group
    # has at least two segments separated by dots, each a lowercase letter followed by lowercase letters,
    # digits and hyphens, the first text line below the header is the title of the
    # block, and a block parked under the reserved unfiled group is reported until it gets a real group.
    # The lines of a block are the adjacent comment lines below its header, up to the next header. A
    # knowledge block stands apart: a blank line separates its run of comment lines from what is above
    # and from what is below, and no other comment is glued to it. The start of the file and the opening
    # line of the construct that holds the block count as a separation above, and the end of the file as
    # a separation below. Any other run of adjacent comment lines is a purpose comment and never starts
    # with a capital letter: its first line is judged, the lines that continue it are not, and a marker
    # and the text of a knowledge block keep their own capitals. A comment inside a script, a
    # preformatted block or a text area is not judged.

    # the content of every comment line that stands on lines of its own, the comment each line belongs to,
    # and the line each comment begins its text on
    contents: dict[int, str] = {}
    covered: dict[int, int] = {}
    openings: list[int] = []
    for idx, token in comments:
      found = self._source.comments.read_lines(token.start, token.end)
      contents.update(found)
      if found and not self._layout.is_inside_tag(idx):
        lines = range(self._source.line_of(token.start), self._source.line_of(token.end - 1) + 1)
        covered.update(dict.fromkeys(lines, idx))
        openings.append(min(found))

    # each line is judged as the marker it opens with, if any; a header also by where its block stands
    block_lines: set[int] = set()
    for line in sorted(contents):
      self._check_marker(line, contents, covered)
      is_header = contents[line] == _CONTRACT_HEADER or _DOMAIN_RE.fullmatch(contents[line]) is not None
      if is_header:
        block_lines.update(( line, *self._list_block_lines(line, contents) ))
      if is_header and line in covered:
        self._check_separation(line, contents, covered)

    # a run of comment lines that is neither a marker nor part of a knowledge block starts with a lowercase
    # letter; only the comment that opens the run is judged, never one that continues it
    for line in openings:
      is_capital = contents[line][:1].isupper() and _MARKER_HEAD_RE.match(contents[line]) is None
      opens_run = self._source.line_of(self._tokens[covered[line]].start) - 1 not in covered
      if is_capital and opens_run and line not in block_lines:
        self._log.add(line, CHECK_BLOCK_COMMENT, _MSG_COMMENT_CAPITAL)

  def _check_separation(self, line: int, contents: dict[int, str], covered: dict[int, int]) -> None:
    """
    Check that a knowledge block is separated from what stands above and below it.

    Args:
      line: 1-based line of the header of the block.
      contents: Content of every comment line by its line number.
      covered: Index of the comment each line of a standalone comment belongs to, by line number.
    """

    # the unbroken run of comment lines the header stands in; an empty line inside a comment ends a run
    # exactly as a blank line of the file does
    first = line
    while first - 1 in covered and contents.get(first - 1) != "":
      first -= 1
    last = line
    while last + 1 in covered and contents.get(last + 1) != "":
      last += 1

    # above: the header opens the run, and the run follows a blank line, the start of the file or the opening
    # line of the construct that holds it
    owner = self._layout.owners[covered[line]]
    is_first_inside = owner is not None and owner.kind is not NodeKind.ROOT \
      and self._layout.head_end_line(owner) == first - 1
    is_header_first = min(text_line for text_line in contents if first <= text_line <= last) == line
    if not is_header_first or not (first == 1 or is_first_inside or self._layout.is_blank(first - 1)):
      self._log.add(line, CHECK_MARKER_CLAUSE, _MSG_BLOCK_NOT_APART_ABOVE)

    # below: a blank line, or the end of the file
    if last < len(self._source.lines) and not self._layout.is_blank(last + 1):
      self._log.add(line, CHECK_MARKER_CLAUSE, _MSG_BLOCK_NOT_APART_BELOW)

  def _check_marker(self, line: int, contents: dict[int, str], covered: dict[int, int]) -> None:
    """
    Check one comment line as the marker it opens with.

    Args:
      line: 1-based line of the comment line.
      contents: Content of every comment line by its line number.
      covered: Index of the comment each line of a standalone comment belongs to, by line number.
    """

    # a marker with nothing after its colon
    content = contents[line]
    if (bare := _BARE_MARKER_RE.fullmatch(content)) is not None:
      self._log.add(line, CHECK_MARKER_CLAUSE, f"marker `{bare.group(1)}:` has nothing after its colon")

    # a limit without the comma between its ceiling and its upgrade path
    elif content.startswith(_LIMIT_HEAD) and _COMMA not in content:
      self._log.add(line, CHECK_MARKER_CLAUSE, _MSG_LIMIT_SHAPE)

    # a decision without the dash between its choice and its reason
    elif content.startswith(_DECISION_HEAD) and _DECISION_DASH_RE.search(content) is None:
      self._log.add(line, CHECK_MARKER_CLAUSE, _MSG_DECISION_SHAPE)

    # a guard that does not stand above the condition it marks
    elif content.startswith(_GUARD_HEAD) and not self._is_above_condition(line, covered):
      self._log.add(line, CHECK_MARKER_CLAUSE, _MSG_GUARD_PLACE)

    # a contract header with no promise below it
    elif content == _CONTRACT_HEADER:
      if not any(contents[below].strip() for below in self._list_block_lines(line, contents)):
        self._log.add(line, CHECK_MARKER_CLAUSE, _MSG_CONTRACT_EMPTY)

    # a contract header that shares its line with the promise
    elif content.startswith(_CONTRACT_HEADER):
      self._log.add(line, CHECK_MARKER_CLAUSE, _MSG_CONTRACT_TEXT)

    # a domain header: its group and its title
    elif (domain := _DOMAIN_RE.fullmatch(content)) is not None:
      self._check_domain(line, domain.group(1), contents)

  def _is_above_condition(self, line: int, covered: dict[int, int]) -> bool:
    """
    Tell whether the first line of code below a comment line opens or continues a condition.

    Args:
      line: 1-based line of the comment line.
      covered: Index of the comment each line of a standalone comment belongs to, by line number.

    Returns:
      True when the next line that is neither blank nor a comment line is an `{% if %}` or an `{% elif %}`.
    """

    # the lines below the comment the line belongs to, past blank lines and further comment lines
    below = self._source.line_of(self._tokens[covered[line]].end - 1) + 1 if line in covered else line + 1
    while below <= len(self._source.lines) and (below in covered or self._layout.is_blank(below)):
      below += 1
    return below <= len(self._source.lines) and _CONDITION_RE.match(self._source.lines[below - 1]) is not None

  def _check_domain(self, line: int, group: str, contents: dict[int, str]) -> None:
    """
    Check the group and the title of a domain block.

    Args:
      line: 1-based line of the header.
      group: Group the header names.
      contents: Content of every comment line by its line number.
    """

    # the reserved group, then a group with fewer than two segments
    if group == _UNFILED_GROUP:
      self._log.add(line, CHECK_MARKER_CLAUSE, _MSG_DOMAIN_UNFILED)
    elif _GROUP_SEP not in group or not all(group.split(_GROUP_SEP)):
      self._log.add(line, CHECK_MARKER_CLAUSE, f"group `{group}` of a `Domain(…):` block has under two segments")

    # a segment that is not lowercase letters, digits and hyphens
    elif not all(_GROUP_SEGMENT_RE.fullmatch(segment) for segment in group.split(_GROUP_SEP)):
      self._log.add(line, CHECK_MARKER_CLAUSE,
                    f"group `{group}` of a `Domain(…):` block has a segment that is not lowercase letters, "
                    "digits and hyphens")

    # the first text line below the header is the title
    rows = self._list_block_lines(line, contents)
    title = next(( contents[below] for below in rows if contents[below].strip() ), "")
    if _TITLE_RE.match(title) is None:
      self._log.add(line, CHECK_MARKER_CLAUSE, _MSG_DOMAIN_TITLE)

  @staticmethod
  def _list_block_lines(line: int, contents: dict[int, str]) -> Iterator[int]:
    """
    List the comment lines of the block a header opens.

    Args:
      line: 1-based line of the header.
      contents: Content of every comment line by its line number.

    Yields:
      The 1-based line of each adjacent comment line below the header, up to the next header.
    """

    # the block runs while the next line is a comment line that opens no block of its own
    current = line + 1
    while current in contents and contents[current] != _CONTRACT_HEADER \
        and _DOMAIN_RE.fullmatch(contents[current]) is None:
      yield current
      current += 1


# ----------------------------------------------------------------------------------------
class TagChecker(_BaseChecker):
  """
  Checks of the tags and the text of a parsed file.

  Reports the attributes and the text of a parsed file that break the tag rules.
  """

  def check_tags(self) -> None:
    """
    Run the attribute and character-reference checks over the file.
    """

    # each open tag and each text outside the opaque elements
    for idx, token in enumerate(self._tokens):
      # the content of a script, a preformatted block and a text area is not checked
      if idx in self._layout.opaque_tokens:
        continue

      # a tag gives its attributes and its values; text gives only its character references
      if token.kind is TokenKind.OPEN_TAG:
        self._check_attributes(token)
        self._check_entities(token)
      elif token.kind is TokenKind.TEXT:
        self._check_entities(token)

  def _check_attributes(self, tag: Token) -> None:
    """
    Check the class, the id and the style attributes of one open tag.

    Args:
      tag: Open tag to check.
    """

    # Domain(htmltool.markup-discipline):
    # # Inline styles
    # A style attribute is a value with no name, repeated wherever it is needed, so styling goes through a
    # class. The one accepted style attribute is the one whose value carries a template expression: that
    # value is data only the template knows and no class can hold it. Any other style attribute is a
    # finding unless a waiver says why the value cannot have a class. A tag inside a script, a
    # preformatted block or a text area is not judged.

    # each attribute that has a value
    for item in TagReader.parse_items(self._source.text, tag):
      # guard: a bare name and a lone template construct carry nothing to check
      if item.value is None:
        continue
      self._check_quoting(item)

      # the static tokens of a class list; a token a template builds is data
      if item.name == _ATTR_CLASS:
        for word in _WORD_RE.finditer(self._mask(item.value, _TPL_RE)):
          if _FILLER not in word.group():
            self._check_name(item.value_start + word.start(), _KIND_CLASS, word.group())

      # a static id
      elif item.name == _ATTR_ID:
        if item.value.strip() and _TPL_RE.search(item.value) is None:
          self._check_name(item.value_start, _KIND_ID, item.value.strip())

      # a style with no template expression
      elif item.name == _ATTR_STYLE and _TPL_EXPR_OPEN not in item.value:
        self._log.add(self._source.line_of(item.start), CHECK_INLINE_STYLE, _MSG_INLINE_STYLE)

  def _check_quoting(self, item: TagItem) -> None:
    """
    Check the quotes of one attribute value.

    Args:
      item: Attribute to check.
    """

    # Domain(htmltool.markup-discipline):
    # # How an attribute value is quoted
    # Every attribute value is written in double quotes. A value with no quotes is a finding, whatever it
    # holds, a template expression included. A value in single quotes is accepted only when it holds a
    # double quote itself, as a data payload does; any other single-quoted value is a finding. An
    # attribute written without a value has nothing to quote, and a tag inside a script, a preformatted
    # block or a text area is not judged.

    # guard: an attribute with no value has nothing to quote
    if (found := self._read_value(item)) is None:
      return

    # a value with no quotes, then a single-quoted value that could take double ones
    opener, first, last = found
    if opener == _EQUALS:
      self._log.add(self._source.line_of(item.start), CHECK_ATTRIBUTE_QUOTE, _MSG_ATTR_UNQUOTED)
    elif opener == _SINGLE_QUOTE and _DOUBLE_QUOTE not in self._source.text[first:last]:
      self._log.add(self._source.line_of(item.start), CHECK_ATTRIBUTE_QUOTE, _MSG_ATTR_SINGLE)

  def _check_entities(self, token: Token) -> None:
    """
    Check a tag or a text for numeric character references.

    Args:
      token: Open tag or text to check.
    """

    # Domain(htmltool.markup-discipline):
    # # Character references
    # A character is written as itself or as its named reference. A numeric reference, decimal or
    # hexadecimal, is a number with no name and is a finding wherever markup holds it: in text and in an
    # attribute value. What a template expression or statement holds is code, not markup, and is not read,
    # and neither is the content of a script, a preformatted block or a text area.

    # every numeric reference outside the template constructs
    for found in _ENTITY_RE.finditer(self._mask(self._raw(token), _TPL_RE)):
      self._log.add(self._source.line_of(token.start + found.start()), CHECK_NUMERIC_ENTITY,
                    f"numeric character reference `{found.group()}`")


# ----------------------------------------------------------------------------------------
class StructureChecker(_BaseChecker):
  """
  Checks of the structure of a parsed file.

  Reports the places where a parsed file breaks the structure rules.
  """

  def check_structure(self) -> None:
    """
    Run every structure check over the file.
    """

    self._check_closings()
    self._check_heads()
    self._check_roots()

  def _check_closings(self) -> None:
    """
    Check that every element is closed by its own tag and every close tag closes an element.
    """

    # Domain(htmltool.markup-discipline):
    # # Every element is closed
    # An element that can hold content ends with its own closing tag; only the void elements, which hold
    # nothing, and a tag closed by its own slash have none. An element that is still open when the
    # element or the template block around it closes, or when the file ends, was left without its closing
    # tag and is a finding on the line of its opening tag. A closing tag that matches no open element is
    # a finding too. A closing tag never reaches across the boundary of a template block, so an element
    # opened in one branch of a condition and closed in another is reported on both lines. The content
    # of a script, a preformatted block and a text area is not read.

    # the elements that ended with no closing tag of their own
    for node in self._source.unclosed_elements:
      if node.start not in self._layout.opaque_tokens:
        self._log.add(self._source.line_of(self._tokens[node.start].start), CHECK_ELEMENT_CLOSE,
                      f"`<{node.name}>` is left without its closing tag")

    # the closing tags that closed nothing
    for idx in self._source.stray_closers:
      if idx not in self._layout.opaque_tokens:
        self._log.add(self._source.line_of(self._tokens[idx].start), CHECK_ELEMENT_CLOSE,
                      f"`</{self._tokens[idx].name}>` closes nothing")

  def _check_heads(self) -> None:
    """
    Check the order of the elements of every document head.
    """

    # each head element outside the opaque elements
    for node in self._layout.list_nodes():
      if node.kind is NodeKind.ELEMENT and node.name == _TAG_HEAD and node.start not in self._layout.opaque_tokens:
        self._check_head(node)

  def _check_head(self, head: Node) -> None:
    """
    Check the order of the elements of one document head.

    Args:
      head: The head element.
    """

    # Domain(htmltool.markup-discipline):
    # # The order of a document head
    # The head of a page declares things in the order the browser needs them: the character set first,
    # then the viewport and the title, then the style sheets, then the scripts. Four breaches are
    # findings: a character-set declaration that is not the first element of the head, a viewport
    # declaration that comes after the title, a title that comes
    # after a style sheet or a script, and a style sheet that comes after a script. A style sheet is a
    # link to one or a style element. The elements are taken in file order wherever template blocks
    # stand between them, and what an element holds is not looked into. A head inside a script, a
    # preformatted block or a text area is not judged.

    # the elements of the head in file order, with what has been seen before each
    has_sheet = False
    has_script = False
    has_title = False
    for position, element in enumerate(self._list_elements(head)):
      items = TagReader.parse_items(self._source.text, self._tokens[element.start])
      attrs = { item.name: item.value or "" for item in items }
      line = self._source.line_of(self._tokens[element.start].start)
      is_sheet = element.name == _TAG_STYLE \
        or (element.name == _TAG_LINK and _REL_STYLESHEET in attrs.get(_ATTR_REL, "").lower().split())

      # the character set after anything, the title after a sheet or a script, a sheet after a script
      if element.name == _TAG_META and _ATTR_CHARSET in attrs and position:
        self._log.add(line, CHECK_HEAD_ORDER, _MSG_CHARSET_NOT_FIRST)
      elif element.name == _TAG_TITLE and (has_sheet or has_script):
        self._log.add(line, CHECK_HEAD_ORDER, _MSG_TITLE_LATE)
      elif is_sheet and has_script:
        self._log.add(line, CHECK_HEAD_ORDER, _MSG_SHEET_AFTER_SCRIPT)

      # the viewport after the title
      is_viewport = element.name == _TAG_META and attrs.get(_ATTR_NAME, "").lower() == _META_VIEWPORT
      if is_viewport and has_title:
        self._log.add(line, CHECK_HEAD_ORDER, _MSG_VIEWPORT_LATE)
      has_sheet = has_sheet or is_sheet
      has_script = has_script or element.name == _TAG_SCRIPT
      has_title = has_title or element.name == _TAG_TITLE

  def _list_elements(self, node: Node) -> Iterator[Node]:
    """
    List the elements a construct holds directly, looking through the template blocks between them.

    Args:
      node: Construct to read.

    Yields:
      Each element in file order; what an element holds is not listed.
    """

    # a template block is transparent: the elements inside it stand where the block stands
    for child in node.children:
      if child.kind is NodeKind.ELEMENT:
        yield child
      elif child.kind is NodeKind.BLOCK:
        yield from self._list_elements(child)

  def _check_roots(self) -> None:
    """
    Check that a fragment holds one root construct.
    """

    # Domain(htmltool.markup-discipline):
    # # One root per fragment
    # A file is a complete page, a template that extends another, a file of macros, or a fragment. A
    # complete page holds the root element of a document; a template that extends another says so. A
    # template statement that opens no block — an import, an inline assignment, an include — and a
    # comment stand beside the roots without being one, while text that is not blank and an expression
    # written at the top level count as a root. A file of macros is a file whose
    # first top-level root is a macro, and it holds macros only: any top-level root that is not a macro,
    # be it an element, text, an expression or a template block, is reported once, on the line where the
    # first such construct starts, at its first character that is not whitespace. Any other markup file is
    # a fragment and holds one root construct: one element or one template block. A fragment with more
    # roots is reported once, on the line of its second root, at its first character that is not
    # whitespace. Both reports stand unless a waiver says why the file must stay as it is. A style sheet
    # is never a fragment.

    # a style sheet, a complete page and a template that extends another are no fragments
    is_fragment = not self._source.is_css and not any(
      (token.kind is TokenKind.OPEN_TAG and token.name == _TAG_HTML)
      or (token.kind is TokenKind.STATEMENT and token.name == _STMT_EXTENDS)
      for token in self._tokens
    )
    if not is_fragment:
      return

    # the roots of the file; a file whose first root is a macro is a file of macros, where the first root that is
    # no macro is the finding, while any other fragment is reported at its second root
    roots = [ idx for idx, token in enumerate(self._tokens) if self._is_root(idx, token) ]
    if roots and self._is_macro(roots[0]):
      strays = [ idx for idx in roots if not self._is_macro(idx) ]
      if strays:
        self._log.add(self._find_root_line(strays[0]), CHECK_FRAGMENT_ROOT, _MSG_MACRO_FILE_STRAY)
    elif len(roots) > 1:
      self._log.add(self._find_root_line(roots[1]), CHECK_FRAGMENT_ROOT, _MSG_FRAGMENT_ROOT)

  def _is_macro(self, idx: int) -> bool:
    """
    Tell whether a token opens a macro.

    Args:
      idx: Index of the token.

    Returns:
      True for a macro statement.
    """

    return self._tokens[idx].kind is TokenKind.STATEMENT and self._tokens[idx].name == _STMT_MACRO

  def _find_root_line(self, idx: int) -> int:
    """
    Find the line a root construct starts on.

    Args:
      idx: Index of the token that starts the root.

    Returns:
      The 1-based line of the first character of the root that is not whitespace.
    """

    # text may open with the line break and the indentation that precede its first word
    token = self._tokens[idx]
    raw = self._raw(token)
    return self._source.line_of(token.start + len(raw) - len(raw.lstrip()))

  def _is_root(self, idx: int, token: Token) -> bool:
    """
    Tell whether a token starts a root construct of the file.

    Args:
      idx: Index of the token.
      token: The token.

    Returns:
      True for an element, a template block and an expression directly at the top level, and for text there that
      is not blank.
    """

    # text at the top level is a root when it is not blank
    root = self._source.root
    if token.kind is TokenKind.TEXT:
      return self._layout.owners[idx] is root and bool(self._raw(token).strip())

    # anything else is a root as an element, a template block or an expression directly at the top level
    node = self._layout.openers.get(idx)
    return node is not None and node.parent is root \
      and (node.kind in ( NodeKind.ELEMENT, NodeKind.BLOCK ) or token.kind is TokenKind.EXPRESSION)


# ----------------------------------------------------------------------------------------
class TemplateChecker(_BaseChecker):
  """
  Checks of the template tags of a parsed file.

  Reports the places where the template tags of a parsed file break the template rules.
  """

  def check_templates(self) -> None:
    """
    Run every template check over the file.
    """

    # each template tag outside the opaque elements, wherever it stands
    for idx, token in enumerate(self._tokens):
      # the content of a script, a preformatted block and a text area is not checked
      if idx in self._layout.opaque_tokens:
        continue

      # a statement is spaced, quoted and names things; an expression is only spaced and quoted
      if token.kind is TokenKind.STATEMENT:
        self._check_spacing(token.start, self._raw(token))
        self._check_quotes(token.start, self._raw(token), is_in_value = False)
        self._check_names(token)
        self._check_end_name(idx, token)
      elif token.kind is TokenKind.EXPRESSION:
        self._check_spacing(token.start, self._raw(token))
        self._check_quotes(token.start, self._raw(token), is_in_value = False)

      # the template tags written inside an open tag, attribute values included
      elif token.kind is TokenKind.OPEN_TAG:
        self._check_tag_templates(token)
    self._check_order()

  def _check_tag_templates(self, tag: Token) -> None:
    """
    Check the template tags written inside one open tag.

    Args:
      tag: Open tag to read.
    """

    # the spans of the attribute values written in double quotes
    values = [ self._read_value(item) for item in TagReader.parse_items(self._source.text, tag) ]
    spans = [ ( found[1], found[2] ) for found in values if found is not None and found[0] == _DOUBLE_QUOTE ]

    # each template tag of the open tag, by whether a double-quoted value holds it
    for found in _TPL_TAG_RE.finditer(self._raw(tag)):
      offset = tag.start + found.start()
      self._check_spacing(offset, found.group())
      self._check_quotes(offset, found.group(), is_in_value = any(first <= offset < last for first, last in spans))

  def _check_quotes(self, offset: int, raw: str, *, is_in_value: bool) -> None:
    """
    Check the quotes of the string literals of one template tag.

    Args:
      offset: Offset the tag begins at.
      raw: Source text of the tag.
      is_in_value: Whether the tag sits inside an attribute value written in double quotes.
    """

    # Domain(htmltool.markup-discipline):
    # # How a string is quoted inside a template tag
    # A string literal inside a template statement or expression is written in double quotes. The one
    # place where that cannot be is a tag that sits inside an attribute value written in double quotes:
    # there the literal takes single quotes, so that it does not end the value. A single-quoted literal
    # anywhere else is a finding, and so is a double-quoted literal inside such a value. A tag with
    # several badly quoted literals is reported once. A tag inside a script, a preformatted block or a
    # text area is not judged.

    # the first literal whose quote does not fit the place of the tag
    wrong = _DOUBLE_QUOTE if is_in_value else _SINGLE_QUOTE
    for literal in _TPL_STRING_RE.finditer(raw):
      if literal.group().startswith(wrong):
        self._log.add(self._source.line_of(offset + literal.start()), CHECK_TEMPLATE_QUOTE,
                      _MSG_TPL_DOUBLE if is_in_value else _MSG_TPL_SINGLE)
        return

  def _check_end_name(self, idx: int, statement: Token) -> None:
    """
    Check that the end of a block or of a macro names what it closes.

    Args:
      idx: Index of the statement.
      statement: Template statement to check.
    """

    # Domain(htmltool.markup-discipline):
    # # The end of a block and of a macro names what it closes
    # The statement that ends a block or a macro repeats the name of what it closes, so the end of a long
    # construct can be read without scrolling to its start. An end statement with no name is a finding,
    # and so is one that names something other than the construct it closes. An end statement inside a
    # script, a preformatted block or a text area is not judged.

    # any other statement names nothing it closes
    if statement.name not in _END_NAMED:
      return

    # guard: an end statement that closes no construct has no name to compare with
    if (closed := self._layout.closers.get(idx)) is None:
      return

    # the name the end statement carries must be the name of what it closes
    name = _END_NAME_RE.match(self._raw(statement))
    if name is None or name.group(1) != closed.label:
      self._log.add(self._source.line_of(statement.start), CHECK_TEMPLATE_END_NAME,
                    f"`{{% {statement.name} %}}` does not name what it closes: `{closed.label}`")

  def _check_spacing(self, offset: int, raw: str) -> None:
    """
    Check the spaces around the assignment signs of one template tag.

    Args:
      offset: Offset the tag begins at.
      raw: Source text of the tag.
    """

    # Domain(htmltool.markup-discipline):
    # # Spaces around an assignment in a template tag
    # Inside a template statement or expression, the sign that assigns a value or names a keyword argument
    # has exactly one space on each side, wherever the tag stands, inside an attribute value too. The
    # signs of a comparison are not assignments, and a sign inside a string literal is text. A tag with
    # several badly spaced signs is reported once. A tag inside a script, a preformatted block or a text
    # area is not judged.

    # the first sign outside the string literals that is not spaced by exactly one space on each side
    masked = self._mask(raw, _TPL_STRING_RE)
    for sign in _ASSIGN_RE.finditer(masked):
      before = masked[:sign.start()]
      after = masked[sign.end():]
      is_spaced = before.endswith(_SPACE) and not before[:-1].endswith(( _SPACE, _TAB, _NEWLINE )) \
        and after.startswith(_SPACE) and not after[1:2].isspace()
      if not is_spaced:
        self._log.add(self._source.line_of(offset + sign.start()), CHECK_TEMPLATE_SPACING, _MSG_TPL_SPACING)
        return

  def _check_names(self, statement: Token) -> None:
    """
    Check every name one template statement defines.

    Args:
      statement: Template statement to check.
    """

    # Domain(htmltool.markup-discipline):
    # # How a template names what it defines
    # Every name a template defines is snake_case — lowercase words of letters and digits joined by single
    # underscores — and at least three characters long: the target of an assignment, a macro and each of
    # its parameters, a block, the variable of a loop, the alias an import gives a template or a name,
    # the value a scope statement names and the parameter a call passes to its block. A
    # loop variable is named after what the loop walks, so the word that only says "item" is rejected. A
    # leading underscore marks a macro private to its file and does not count towards the length. An
    # assignment to an attribute of an existing object defines no name, and a name imported without an
    # alias was defined elsewhere, so neither is judged. Each bad name is reported once, on the line of
    # the statement that defines it. A statement inside a script, a preformatted block or a text area is
    # not judged.

    # a statement of any other kind defines no name
    if (reader := self._name_readers().get(statement.name)) is None:
      return

    # the text after the statement name, with its string literals hidden
    rest = _STMT_REST_RE.fullmatch(self._mask(self._raw(statement), _TPL_STRING_RE))
    names = reader(rest.group(1)) if rest is not None else []

    # each name that is too short or not snake_case
    for name in names:
      if _TPL_NAME_RE.fullmatch(name) is None or len(name.lstrip(_UNDERSCORE)) < _MIN_NAME_LENGTH:
        self._log.add(self._source.line_of(statement.start), CHECK_TEMPLATE_NAME,
                      f"template name `{name}` is not snake_case or is shorter than three characters")

      # a loop variable that names no item
      elif statement.name == _STMT_FOR and name == _LOOP_ITEM:
        self._log.add(self._source.line_of(statement.start), CHECK_TEMPLATE_NAME, _MSG_LOOP_ITEM)

  def _name_readers(self) -> dict[str, Callable[[str], list[str]]]:
    """
    Return the reader of defined names for each statement that defines any.

    Returns:
      The function that reads the defined names out of the text after the statement name, by statement name.
    """

    return {
      _STMT_SET: self._read_set_names,
      _STMT_FOR: self._read_for_names,
      _STMT_MACRO: self._read_macro_names,
      _STMT_BLOCK: self._read_block_names,
      _STMT_IMPORT: _ALIAS_RE.findall,
      _STMT_FROM: self._read_from_names,
      _STMT_WITH: self._read_with_names,
      _STMT_CALL: self._read_call_names,
    }

  @classmethod
  def _read_with_names(cls, rest: str) -> list[str]:
    """
    Read the names a scope statement defines.

    Args:
      rest: Text of the statement after its name, string literals masked.

    Returns:
      The plain name each of its assignments gives a value to.
    """

    # each assignment of the list names what stands before its sign
    names = [ _ASSIGN_RE.split(part, maxsplit = 1)[0].strip() for part in cls._split_items(rest) ]
    return [ name for name in names if _IDENTIFIER_RE.fullmatch(name) ]

  @classmethod
  def _read_call_names(cls, rest: str) -> list[str]:
    """
    Read the parameter names a call statement defines.

    Args:
      rest: Text of the statement after its name, string literals masked.

    Returns:
      The parameters the caller's block takes, or nothing for a call that declares none.
    """

    # a call with parameters opens with their list in brackets, before the macro it calls
    params = _CALL_PARAMS_RE.match(rest)
    return cls._read_with_names(params.group(1)) if params is not None else []

  @classmethod
  def _read_set_names(cls, rest: str) -> list[str]:
    """
    Read the names an assignment statement defines.

    Args:
      rest: Text of the statement after its name, string literals masked.

    Returns:
      The plain names among its targets.
    """

    # the inline form ends its targets at the assignment sign, the block form at a filter or at the end
    targets = _ASSIGN_RE.split(rest, maxsplit = 1)
    return cls._read_targets(targets[0] if len(targets) > 1 else rest.partition(_PIPE)[0])

  @classmethod
  def _read_for_names(cls, rest: str) -> list[str]:
    """
    Read the variables a loop statement defines.

    Args:
      rest: Text of the statement after its name, string literals masked.

    Returns:
      The loop variables.
    """

    targets = _FOR_TARGETS_RE.match(rest)
    return cls._read_targets(targets.group(1)) if targets is not None else []

  @classmethod
  def _read_macro_names(cls, rest: str) -> list[str]:
    """
    Read the name and the parameter names a macro statement defines.

    Args:
      rest: Text of the statement after its name, string literals masked.

    Returns:
      The macro name followed by its parameter names.
    """

    # guard: a macro statement that cannot be read names nothing
    if (head := _MACRO_HEAD_RE.fullmatch(rest)) is None:
      return []

    # a parameter is named by what stands before its default
    params = [ _ASSIGN_RE.split(param, maxsplit = 1)[0].strip() for param in cls._split_items(head.group(2)) ]
    return [ head.group(1), *( param for param in params if _IDENTIFIER_RE.fullmatch(param) ) ]

  @staticmethod
  def _read_block_names(rest: str) -> list[str]:
    """
    Read the name a block statement defines.

    Args:
      rest: Text of the statement after its name, string literals masked.

    Returns:
      The block name, or nothing for a block statement with no name.
    """

    name = _BLOCK_NAME_RE.match(rest)
    return [ name.group(1) ] if name is not None else []

  @staticmethod
  def _read_from_names(rest: str) -> list[str]:
    """
    Read the aliases a statement that imports names defines.

    Args:
      rest: Text of the statement after its name, string literals masked.

    Returns:
      The alias of each imported name that has one.
    """

    # only what follows the import word lists names; a name with no alias is defined elsewhere
    parts = _IMPORT_WORD_RE.split(rest, maxsplit = 1)
    return _ALIAS_RE.findall(parts[1]) if len(parts) > 1 else []

  @classmethod
  def _read_targets(cls, text: str) -> list[str]:
    """
    Read the plain names of a list of assignment targets.

    Args:
      text: Text of the targets, with or without brackets around them.

    Returns:
      Each target that is a plain name; a target that names an attribute or an item defines no name.
    """

    # the brackets of a tuple target only group the names
    flat = text.translate(str.maketrans(_PAREN_OPEN + _PAREN_CLOSE, _SPACE * 2))
    return [ target.strip() for target in flat.split(_COMMA) if _IDENTIFIER_RE.fullmatch(target.strip()) ]

  def _check_order(self) -> None:
    """
    Check the order of the imports, the assignments, the macros and the blocks of a template.
    """

    # Domain(htmltool.markup-discipline):
    # # The order of a template
    # A template reads from what it depends on to what it shows: the template it extends, then its
    # imports, then the assignments that name its constants, then its macros, then its blocks. An import
    # therefore never sits inside a block or a macro, and at the top level of the file it never follows an
    # assignment, a macro, a block or any markup — an element or text. A macro at the top level never
    # follows a block at the top level, and an assignment at the top level never follows a macro or a
    # block. The statement that names the parent template and comments never count as something an
    # import follows. No two imports share a line.

    # walk the file in order, remembering what the top level has held so far
    has_later = False
    has_block = False
    has_scope = False
    import_line = 0
    for idx, token in enumerate(self._tokens):
      node = self._layout.openers.get(idx)

      # an import is judged by where it stands and by what came before it; each has a line of its own
      if token.kind is TokenKind.STATEMENT and token.name in _IMPORT_NAMES and node is not None:
        self._check_import(token, node, has_later)
        if self._source.line_of(token.start) == import_line:
          self._log.add(import_line, CHECK_TEMPLATE_ORDER, _MSG_TWO_IMPORTS)
        import_line = self._source.line_of(token.start)
        continue

      # anything below the top level changes nothing
      kind = self._top_level_kind(idx, token, node)
      if kind is None:
        continue

      # a macro after a block is out of order; everything that counts closes the place of the imports
      if kind == _STMT_MACRO and has_block:
        self._log.add(self._source.line_of(token.start), CHECK_TEMPLATE_ORDER, _MSG_MACRO_AFTER_BLOCK)

      # an assignment after a macro or a block is out of order too
      elif kind == _STMT_SET and has_scope:
        self._log.add(self._source.line_of(token.start), CHECK_TEMPLATE_ORDER, _MSG_SET_AFTER_SCOPE)
      has_block = has_block or kind == _STMT_BLOCK
      has_scope = has_scope or kind in _SCOPE_NAMES
      has_later = True

  def _check_import(self, statement: Token, node: Node, has_later: bool) -> None:
    """
    Check the place of one import statement.

    Args:
      statement: The import statement.
      node: Construct the statement is.
      has_later: Whether the top level already holds an assignment, a macro, a block or markup.
    """

    # an import inside a block or a macro, at any depth
    line = self._source.line_of(statement.start)
    scope = node.parent
    while scope is not None and not (scope.kind is NodeKind.BLOCK and scope.name in _SCOPE_NAMES):
      scope = scope.parent
    if scope is not None:
      self._log.add(line, CHECK_TEMPLATE_ORDER, f"`{{% {statement.name} %}}` inside a block or a macro")

    # an import at the top level after what must follow the imports
    elif node.parent is self._source.root and has_later:
      self._log.add(line, CHECK_TEMPLATE_ORDER,
                    f"`{{% {statement.name} %}}` after a `{{% set %}}`, a macro, a block or markup")

  def _top_level_kind(self, idx: int, token: Token, node: Node | None) -> str | None:
    """
    Tell what a token adds to the top level of the file, as far as the order of a template goes.

    Args:
      idx: Index of the token.
      token: The token.
      node: Construct the token opens, None when it opens none.

    Returns:
      The statement name of a top-level assignment, macro or block, an empty text for top-level markup, or None
      for a token that does not count.
    """

    # text at the top level is markup when it is not blank
    root = self._source.root
    if token.kind is TokenKind.TEXT:
      return "" if self._layout.owners[idx] is root and self._raw(token).strip() else None

    # anything else counts only as a construct that sits directly at the top level
    if node is None or node.parent is not root:
      return None

    # an element is markup; an assignment, a macro and a block are named by their statement
    if node.kind is NodeKind.ELEMENT:
      return ""
    is_named = token.kind is TokenKind.STATEMENT \
      and (token.name == _STMT_SET or (token.name in _SCOPE_NAMES and node.kind is NodeKind.BLOCK))
    return token.name if is_named else None


# ----------------------------------------------------------------------------------------
class StyleChecker(_BaseChecker):
  """
  Checks of the style sheets of a parsed file, standalone or inside a style element.

  Reports the rules and the declarations of a style sheet that break the style rules.
  """

  def check_styles(self) -> None:
    """
    Run every style check over the file.
    """

    # the braces and the semicolons, one by one
    for idx, token in enumerate(self._tokens):
      if token.is_css and idx not in self._layout.opaque_tokens:
        self._check_mark(token)

    # the rules and the items they hold
    for node in self._layout.list_nodes():
      # the constructs of markup, and those inside an opaque element, are not style constructs to check
      if not self._tokens[node.start].is_css or node.start in self._layout.opaque_tokens:
        continue

      # a rule gives its selectors and its repeated properties; an item gives its declaration
      if node.kind is NodeKind.RULE:
        self._check_rule(node)
      elif self._is_item(node):
        self._check_item(node)

    # the imports of every sheet come before its rules, and a blank line stands between two rules
    for parent in ( self._source.root, *self._layout.list_nodes() ):
      if parent is not None and parent.children:
        self._check_import_order(parent)
        self._check_rule_gaps(parent)

  def _check_rule_gaps(self, parent: Node) -> None:
    """
    Check that a blank line stands between two rules that follow each other inside one construct.

    Args:
      parent: Construct whose direct style constructs are read in order.
    """

    # Domain(htmltool.markup-discipline):
    # # A blank line between two rules
    # Two rules of a style sheet never follow each other without a blank line, at the top of a sheet and
    # inside a conditional rule alike. A comment between them does not replace the blank line. Since a
    # block after a blank line opens with its purpose comment, every rule that follows another carries a
    # comment of its own. The first rule inside a conditional rule follows its opening line directly.

    # each rule whose previous sibling is a rule closed by its own brace
    previous: Node | None = None
    for child in parent.children:
      # the constructs of markup, and those inside an opaque element, are not style constructs
      if not self._tokens[child.start].is_css or child.start in self._layout.opaque_tokens:
        continue

      # no blank line anywhere between the closing brace above and the first line of the rule
      if child.kind is NodeKind.RULE and previous is not None:
        first = self._source.line_of(self._layout.opening_offset(child))
        above = self._source.line_of(self._tokens[previous.end].start)
        if not any(self._layout.is_blank(line) for line in range(above + 1, first)):
          self._log.add(first, CHECK_BLANK_LINES, _MSG_RULES_NO_BLANK)
      is_closed_rule = child.kind is NodeKind.RULE and self._tokens[child.end].kind is TokenKind.CSS_CLOSE
      previous = child if is_closed_rule else None

  def _check_import_order(self, parent: Node) -> None:
    """
    Check that no import of a style sheet follows a rule among the constructs one construct holds.

    Args:
      parent: Construct whose direct style constructs are read in order.
    """

    # Domain(htmltool.markup-discipline):
    # # Imports come first in a style sheet
    # A style sheet reads from the general to the specific, and what it imports comes before anything it
    # states itself. An import that follows a rule is a finding; a rule here is anything the sheet holds
    # other than an import, a character-set declaration or a layer statement — a rule with braces, any
    # other statement, a declaration, a template construct. The rest of
    # the top-to-bottom order of a sheet is a matter of judgement and is not checked.

    # walk the style constructs in order, remembering whether a rule has come
    has_rule = False
    for child in parent.children:
      # the constructs of markup, and those inside an opaque element, are not style constructs
      if not self._tokens[child.start].is_css or child.start in self._layout.opaque_tokens:
        continue

      # a statement is named by the word after its at sign; a rule and a declaration have none that counts
      word = ""
      if child.kind is not NodeKind.RULE and self._is_item(child):
        head = _AT_WORD_RE.match(self._read_item(child)[1])
        word = head.group().lower() if head is not None else ""

      # an import after a rule is out of order; anything but the leading statements is a rule
      if word == _AT_IMPORT and has_rule:
        self._log.add(self._source.line_of(self._layout.opening_offset(child)), CHECK_CSS_ORDER, _MSG_IMPORT_LATE)
      has_rule = has_rule or word not in _AT_LEADING

  def _is_item(self, node: Node) -> bool:
    """
    Tell whether a construct is an item of a style sheet: a declaration or a statement with no braces.

    Args:
      node: Construct to inspect.

    Returns:
      True for a construct that holds nothing and begins with style text or a template expression.
    """

    first = self._tokens[node.start]
    return node.kind is NodeKind.LEAF and first.is_css \
      and first.kind in ( TokenKind.CSS_TEXT, TokenKind.EXPRESSION )

  def _check_mark(self, token: Token) -> None:
    """
    Check the line a brace or a semicolon of a style sheet stands on.

    Args:
      token: Token of a style sheet.
    """

    # Domain(htmltool.markup-discipline):
    # # One thing per line in a style sheet
    # A style sheet holds one thing per line. The opening brace of a rule ends the line of its last
    # selector after exactly one space, so nothing follows it and it never starts a line. The closing
    # brace stands alone on its line. Each declaration has a line of its own and ends with a semicolon,
    # the last one of a rule too, so a second declaration after a semicolon is a finding. In a selector
    # list each selector has a line of its own; a comma inside brackets separates arguments, not
    # selectors, and the stops of a keyframe are not a selector list. The colon of a declaration
    # follows the property with no space and is followed by exactly one, or ends the line when the value
    # is wrapped part by part below it.

    # what follows the token on its line
    line = self._source.line_of(token.start)
    rest = self._source.lines[line - 1][self._source.column_of(token.end):].strip()

    # an opening brace that starts its line, or is followed by anything
    if token.kind is TokenKind.CSS_OPEN:
      before = self._source.lines[line - 1][:self._source.column_of(token.start)]
      if rest or not before.strip():
        self._log.add(line, CHECK_CSS_LAYOUT, _MSG_BRACE_OPEN)

      # an opening brace glued to the selector, or pushed away from it
      if before.strip() and not (before.endswith(_SPACE) and not before[:-1].endswith(( _SPACE, _TAB ))):
        self._log.add(line, CHECK_CSS_LAYOUT, _MSG_BRACE_SPACE)

    # a closing brace with company on its line
    elif token.kind is TokenKind.CSS_CLOSE:
      if self._source.lines[line - 1].strip() != _BRACE_CLOSE:
        self._log.add(line, CHECK_CSS_LAYOUT, _MSG_BRACE_CLOSE)

    # a semicolon followed by another declaration
    elif token.kind is TokenKind.CSS_END and rest and not rest.startswith(_AFTER_END_OK):
      self._log.add(line, CHECK_CSS_LAYOUT, _MSG_TWO_DECLARATIONS)

  def _check_rule(self, rule: Node) -> None:
    """
    Check the selectors of a style rule and the properties it declares.

    Args:
      rule: Style rule to check.
    """

    # guard: a construct with no opening brace has no selector to read
    if (brace := self._layout.find_brace(rule)) is None:
      return

    # the text before the brace, with everything that holds no name hidden
    start = self._layout.opening_offset(rule)
    prelude = self._mask(self._source.text[start:self._tokens[brace].start], _CSS_OPAQUE_RE)

    # an at-rule, a pseudo-element or a pseudo-class that carries the prefix of one browser
    for found in _VENDOR_NAME_RE.finditer(prelude):
      self._log.add(self._source.line_of(start + found.start()), CHECK_CSS_VENDOR,
                    f"vendor-prefixed `{found.group()}`")

    # an at-rule has no selectors; the one that declares a custom property names it
    if prelude.startswith(_AT_SIGN):
      if prelude.startswith(_AT_PROPERTY):
        self._check_custom_names(start, prelude)

    # the stops of a keyframe are not a selector list and name nothing
    elif not self._is_keyframe_stop(rule):
      self._check_selectors(start, self._mask(prelude, _CSS_BRACKET_RE))
      self._check_selector_lines(start, self._tokens[brace].start)
    self._check_declarations(rule)

  def _is_keyframe_stop(self, rule: Node) -> bool:
    """
    Tell whether a style rule is a stop of a keyframe animation.

    Args:
      rule: Style rule to inspect.

    Returns:
      True when the rule sits directly inside a keyframes at-rule.
    """

    # a rule at the top of a sheet, or inside a template block or an element, is no stop
    if rule.parent is None or rule.parent.kind is not NodeKind.RULE:
      return False

    # the holder is a keyframes at-rule, with or without a vendor prefix
    return _KEYFRAMES_RE.match(self._source.text, self._layout.opening_offset(rule.parent)) is not None

  def _check_selector_lines(self, start: int, end: int) -> None:
    """
    Check that every line of a selector list starts in the column of its first selector.

    Args:
      start: Offset the selector list begins at.
      end: Offset of the opening brace that ends it.
    """

    # Domain(htmltool.markup-discipline):
    # # How a style sheet continues a line
    # Two things in a style sheet run over several lines, and each has its own column. The second and
    # later selectors of a selector list start in the column of the first selector. A value written over
    # several lines — whether it starts on the line of its property or on the next one — continues two
    # spaces deeper than the line of the property, on every line. A line that only closes a bracket group
    # of the value may also sit in the column of the property. A line that starts with a comment, and a
    # line whose indentation holds a tab, are not placed by this rule.

    # each later line of the list that starts a selector
    column = self._source.column_of(start)
    for line, offset in self._list_continuations(start, end):
      if self._source.column_of(offset) != column:
        self._log.add(line, CHECK_INDENT,
                      f"continuation line of a selector list starts in column {self._source.column_of(offset) + 1}, "
                      f"the first selector is in column {column + 1}")

  def _list_continuations(self, start: int, end: int) -> Iterator[tuple[int, int]]:
    """
    List the lines a piece of a style sheet continues on.

    Args:
      start: Offset the piece begins at.
      end: Offset right after the piece.

    Yields:
      The 1-based line and the offset of its content, for each line after the first whose content begins inside
      the piece with something other than a comment and whose indentation holds no tab.
    """

    # each line after the one the piece begins on, up to the one it ends on
    for line in range(self._source.line_of(start) + 1, self._source.line_of(max(end - 1, start)) + 1):
      offset = self._source.find_content_start(line)

      # a blank line, and a line whose content lies past the end of the piece, continues nothing
      if offset is None or offset >= end:
        continue

      # a comment line and a line indented with a tab are judged by other checks
      idx = self._source.find_token_at(offset)
      is_comment = idx is not None and self._tokens[idx].kind is TokenKind.COMMENT
      if not is_comment and _TAB not in self._source.lines[line - 1][:self._source.indent_of(line)]:
        yield line, offset

  def _check_selectors(self, start: int, prelude: str) -> None:
    """
    Check the names of a selector list and that each selector has a line of its own.

    Args:
      start: Offset the selector list begins at.
      prelude: Text of the selector list, with strings, comments and attribute selectors masked.
    """

    # the class and the id names the selectors use; a name glued to a template construct is data
    for pattern, kind in ( ( _CLASS_SELECTOR_RE, _KIND_CLASS ), ( _ID_SELECTOR_RE, _KIND_ID ) ):
      for found in pattern.finditer(prelude):
        if not prelude.startswith(_FILLER, found.end()):
          self._check_name(start + found.start(), kind, found.group(1))

    # a comma outside brackets separates two selectors: nothing may follow it on its line
    depth = 0
    for position, char in enumerate(prelude):
      if char == _PAREN_OPEN:
        depth += 1
      elif char == _PAREN_CLOSE:
        depth -= 1
      elif char == _COMMA and depth == 0 and prelude[position + 1:].split(_NEWLINE, 1)[0].strip():
        self._log.add(self._source.line_of(start + position), CHECK_CSS_LAYOUT, _MSG_TWO_SELECTORS)
    self._check_selector_depths(start, prelude)

  def _check_selector_depths(self, start: int, prelude: str) -> None:
    """
    Check that no selector of a list chains more compound selectors than the limit.

    Args:
      start: Offset the selector list begins at.
      prelude: Text of the selector list, with strings, comments and attribute selectors masked.
    """

    # Domain(htmltool.markup-discipline):
    # # How deep a selector reaches
    # A selector chains at most three compound selectors, whatever combinators join them: a descendant
    # space, a child, a next-sibling or a later-sibling sign. A compound selector is one run of a type, a
    # class, an id, attribute parts and pseudo-classes with nothing between them. What stands inside the
    # brackets of a pseudo-class is an argument and is not counted. Each selector of a list is judged on
    # its own, and so is each selector given as an argument to a pseudo-class that takes selectors.

    # each selector of the list, split at the commas outside brackets
    position = 0
    for selector in self._split_items(prelude):
      # the argument of a pseudo-class is not part of the chain; a combinator sign separates like a space
      flat = selector
      previous = ""
      while previous != flat:
        previous = flat
        flat = _PAREN_GROUP_RE.sub("", flat)
      count = len(_COMBINATOR_RE.sub(_SPACE, flat).split())

      # a chain longer than the limit, on the line the selector begins on
      if count > _MAX_COMPOUNDS:
        begin = start + position + len(selector) - len(selector.lstrip())
        self._log.add(self._source.line_of(begin), CHECK_CSS_SELECTOR_DEPTH,
                      f"selector chains {count} compound selectors, the limit is {_MAX_COMPOUNDS}")

      # the selectors a pseudo-class takes as its argument are judged the same way
      for pseudo in _SELECTOR_PSEUDO_RE.finditer(selector):
        inner = self._read_group(selector, pseudo.end())
        self._check_selector_depths(start + position + pseudo.end(), inner)
      position += len(selector) + 1

  @staticmethod
  def _read_group(text: str, first: int) -> str:
    """
    Read what stands inside a bracket group.

    Args:
      text: Text that holds the group.
      first: Position right after the opening bracket of the group.

    Returns:
      The text up to the bracket that closes the group, or to the end when nothing closes it.
    """

    # the group ends at the first closing bracket that no bracket opened inside it answers
    depth = 0
    for position in range(first, len(text)):
      if text[position] == _PAREN_OPEN:
        depth += 1
      elif text[position] == _PAREN_CLOSE and depth == 0:
        return text[first:position]
      elif text[position] == _PAREN_CLOSE:
        depth -= 1
    return text[first:]

  def _check_custom_names(self, start: int, masked: str) -> None:
    """
    Check the custom property names a piece of a style sheet holds.

    Args:
      start: Offset the piece begins at.
      masked: Text of the piece, with strings, comments and template constructs masked.
    """

    # each name once per line; a name glued to a template construct is data
    for found in _CUSTOM_PROPERTY_RE.finditer(masked):
      if not masked.startswith(_FILLER, found.end()):
        self._check_name(start + found.start(), _KIND_PROPERTY, found.group(1), prefix = _CUSTOM_PREFIX)

  def _read_item(self, item: Node) -> tuple[int, str, bool]:
    """
    Read the text of an item of a style sheet.

    Args:
      item: Declaration or statement with no braces.

    Returns:
      The offset the item begins at, its text with strings, comments, template constructs and `url()` arguments
      masked, and whether a semicolon ends it.
    """

    # the item runs from its first character to its semicolon, or to its last token when it has none
    start = self._layout.opening_offset(item)
    last = self._tokens[item.end]
    is_ended = last.kind is TokenKind.CSS_END
    end = last.start if is_ended else last.end
    return start, self._mask(self._source.text[start:end], _CSS_OPAQUE_RE), is_ended

  def _check_item(self, item: Node) -> None:
    """
    Check one declaration or statement of a style sheet.

    Args:
      item: Declaration or statement with no braces.
    """

    # Domain(htmltool.markup-discipline):
    # # Named values in a style sheet
    # A colour written as a literal has no name, so it appears only in the declaration of a custom
    # property; every other declaration reads its colour through a custom property. A hex value of three,
    # four, six or eight digits and a colour function are literals in any declaration. A named colour,
    # and a function that mixes colours or picks one by the colour scheme, are literals only where the
    # property can carry a colour; elsewhere such a word is an ordinary keyword or a name. The keywords
    # that take a colour from the context or reset the property are no colour names and never literals.
    # Text inside a string and inside a resource address is not a value and is never read as a colour. The
    # importance flag exempts a declaration from the cascade and is a finding wherever it stands, unless
    # a waiver says what it overrides. A property, a value or a function written with the prefix of one
    # browser is a finding as well, unless a waiver names the browser it serves.

    # the item, and where its property ends; a statement and loose text have no property
    start, masked, is_ended = self._read_item(item)
    colon = masked.find(_COLON)
    is_statement = masked.startswith(_AT_SIGN)
    is_declaration = colon > 0 and not is_statement

    # a declaration or a statement that no semicolon ends
    if not is_ended and (is_declaration or is_statement):
      self._log.add(self._source.line_of(start + len(masked.rstrip()) - 1), CHECK_CSS_LAYOUT, _MSG_NO_SEMICOLON)

    # the custom properties the item declares or reads
    self._check_custom_names(start, masked)

    # a property, a value or a function that carries the prefix of one browser
    for found in _VENDOR_NAME_RE.finditer(masked):
      self._log.add(self._source.line_of(start + found.start()), CHECK_CSS_VENDOR,
                    f"vendor-prefixed `{found.group()}`")

    # a statement and loose text have no colon, no value and no colour to judge
    if not is_declaration:
      return

    # the colon of the declaration, and the lines its value runs over
    self._check_colon(start, masked, colon)
    self._check_value_lines(start, masked)
    self._check_value_parts(start, masked, colon)

    # a colour literal outside the declaration of a custom property
    if not masked.startswith(_CUSTOM_PREFIX):
      self._check_colours(start, masked, colon)

    # the importance flag
    for found in _IMPORTANT_RE.finditer(masked, colon):
      self._log.add(self._source.line_of(start + found.start()), CHECK_CSS_IMPORTANT, _MSG_IMPORTANT)

  def _check_colours(self, start: int, masked: str, colon: int) -> None:
    """
    Check the value of a declaration for colour literals.

    Args:
      start: Offset the declaration begins at.
      masked: Masked text of the declaration.
      colon: Position of the colon in that text.
    """

    # Domain(htmltool.markup-discipline):
    # # What counts as a colour literal
    # Three things are colour literals. A hex value and a colour function are literals in any
    # declaration. A named colour, and a function that mixes colours or picks one by the colour scheme,
    # are literals only where the property can carry a colour: a property whose name is or ends with the
    # word for colour, and the background, border, outline, shadow, text-decoration, fill, stroke,
    # column-rule, filter, backdrop-filter and scrollbar-colour properties. Elsewhere such a word is an
    # ordinary keyword or a name. The keywords that take a colour from the context or reset the property
    # — transparent, the current colour, inherit, initial, unset, revert and none — are no colour names
    # and never literals. The declaration of a custom property is where a literal belongs and is never judged.

    # a hex value and a colour function, in any declaration
    patterns = [ _HEX_COLOUR_RE, _COLOUR_FUNCTION_RE ]

    # a function that mixes or picks colours, and a named colour, where the property can carry a colour
    name = masked[:colon].strip().lower()
    if name.endswith(_COLOUR_SUFFIX) or name.startswith(_COLOUR_PREFIXES):
      patterns.append(_COLOUR_MIX_RE)
      for word in _VALUE_WORD_RE.finditer(masked, colon):
        if word.group().lower() in NAMED_COLOURS:
          self._log.add(self._source.line_of(start + word.start()), CHECK_CSS_COLOUR,
                        f"colour literal `{word.group()}` outside the declaration of a custom property")

    # each literal a pattern finds in the value
    for pattern in patterns:
      for found in pattern.finditer(masked, colon):
        self._log.add(self._source.line_of(start + found.start()), CHECK_CSS_COLOUR,
                      f"colour literal `{found.group()}` outside the declaration of a custom property")

  def _check_value_parts(self, start: int, masked: str, colon: int) -> None:
    """
    Check that a value wrapped over lines holds one comma-separated part per line.

    Args:
      start: Offset the declaration begins at.
      masked: Masked text of the declaration.
      colon: Position of the colon in that text.
    """

    # a value written on one line may hold its parts side by side
    if _NEWLINE not in masked.rstrip():
      return

    # a comma outside brackets ends a part: nothing but the end of the line may follow it
    depth = 0
    for position in range(colon + 1, len(masked)):
      char = masked[position]
      if char == _PAREN_OPEN:
        depth += 1
      elif char == _PAREN_CLOSE:
        depth -= 1
      elif char == _COMMA and depth == 0 and masked[position + 1:].split(_NEWLINE, 1)[0].strip():
        self._log.add(self._source.line_of(start + position), CHECK_CSS_LAYOUT, _MSG_TWO_PARTS)

  def _check_colon(self, start: int, masked: str, colon: int) -> None:
    """
    Check the spaces around the colon of a declaration.

    Args:
      start: Offset the declaration begins at.
      masked: Masked text of the declaration.
      colon: Position of the colon in that text.
    """

    # no space before the colon; after it exactly one, or the end of the line of a value wrapped below
    after = masked[colon + 1:]
    is_after_legal = not after or after.startswith(_LINE_ENDS) \
      or (after.startswith(_SPACE) and not after[1:2].isspace())
    if masked[colon - 1].isspace() or not is_after_legal:
      self._log.add(self._source.line_of(start + colon), CHECK_CSS_LAYOUT, _MSG_COLON)

  def _check_value_lines(self, start: int, masked: str) -> None:
    """
    Check the indentation of the lines a declaration value is wrapped over.

    Args:
      start: Offset the declaration begins at.
      masked: Masked text of the declaration.
    """

    # every later line of the value is one level deeper than the line of the property
    base = self._source.indent_of(self._source.line_of(start))
    for line, offset in self._list_continuations(start, start + len(masked)):
      allowed = { base + _INDENT_STEP }

      # a line that only closes a bracket group may also sit in the column of the property
      if _GROUP_CLOSE_RE.fullmatch(masked[offset - start:].split(_NEWLINE, 1)[0].rstrip()) is not None:
        allowed.add(base)
      if self._source.indent_of(line) not in allowed:
        self._log.add(line, CHECK_INDENT,
                      f"continuation line of a wrapped value is indented by {self._source.indent_of(line)}, "
                      f"expected {base + _INDENT_STEP}")

  def _list_declarations(self, rule: Node) -> Iterator[tuple[int, str]]:
    """
    List the declarations a style rule holds directly.

    Args:
      rule: Style rule to read.

    Yields:
      The 1-based line and the lowercased property name of each declaration, in file order.
    """

    # only the items the rule holds directly; a nested rule and a template block keep their own
    for child in rule.children:
      if not self._is_item(child):
        continue

      # a statement and loose text declare no property
      start, masked, _ = self._read_item(child)
      colon = masked.find(_COLON)
      if colon > 0 and not masked.startswith(_AT_SIGN):
        yield self._source.line_of(start), masked[:colon].strip().lower()

  def _check_declaration_gaps(self, rule: Node) -> None:
    """
    Check that no blank line stands between two declarations of a style rule.

    Args:
      rule: Style rule to check.
    """

    # Domain(htmltool.markup-discipline):
    # # No blank line between the declarations of a rule
    # The declarations of one rule form one block: no blank line stands between two declarations that
    # follow each other, and a comment written after such a blank line does not make it right. A blank
    # line between a declaration and a rule nested beside it is a separation of rules and is not judged
    # here.

    # each pair of declarations the rule holds one right after the other
    previous: Node | None = None
    for child in rule.children:
      is_item = self._is_item(child)
      if is_item and previous is not None:
        above = self._source.line_of(self._layout.opening_offset(previous))
        below = self._source.line_of(self._layout.opening_offset(child))
        for line in range(above + 1, below):
          if self._layout.is_blank(line):
            self._log.add(line, CHECK_BLANK_LINES, _MSG_DECLARATION_BLANK)
      previous = child if is_item else None

  def _check_declarations(self, rule: Node) -> None:
    """
    Check that a style rule declares each property once and orders its declarations by group.

    Args:
      rule: Style rule to check.
    """

    # Domain(htmltool.markup-discipline):
    # # One declaration per property
    # A rule declares a property once: a second declaration of the same property in the same rule is a
    # finding on the later line. A deliberate pair — an old value followed by a new one for browsers that
    # ignore the new — carries a waiver naming the browsers it serves. Declarations in different rules,
    # and in the branches of a template condition, are not compared.

    # Domain(htmltool.markup-discipline):
    # # The order of the declarations of a rule
    # Inside one rule the declarations go from the outside in, through five groups: position and layout,
    # the box model, typography, the visual properties, then motion. A declaration never follows one of a
    # later group, while the order inside a group is free. A property is judged by its name without a
    # vendor prefix. A custom property and a property no group lists belong to no group: they may stand
    # anywhere and never change what the declarations after them are measured against. Each declaration
    # that stands after a later group is a finding of its own.

    # no blank line stands between two declarations that follow each other
    self._check_declaration_gaps(rule)

    # the line each property was first declared on, and the latest group the rule has reached
    seen: dict[str, int] = {}
    reached = 0
    for line, name in self._list_declarations(rule):
      # a property seen before is declared twice
      if name in seen:
        self._log.add(line, CHECK_CSS_DUPLICATE,
                      f"property `{name}` is declared twice in one rule, first on line {seen[name]}")
      seen.setdefault(name, line)

      # a property of an earlier group than one already reached is out of order
      group = self._find_group(name)
      if group is not None and group < reached:
        self._log.add(line, CHECK_CSS_ORDER,
                      f"`{name}` ({CSS_ORDER_GROUPS[group][0]}) follows a declaration of a later group "
                      f"({CSS_ORDER_GROUPS[reached][0]})")
      reached = max(reached, group if group is not None else reached)

  @staticmethod
  def _find_group(name: str) -> int | None:
    """
    Find the group a property belongs to.

    Args:
      name: Lowercased property name.

    Returns:
      The position of the group in the order of a rule, or None for a custom property and for a property no group
      lists.
    """

    # a custom property belongs to no group
    if name.startswith(_CUSTOM_PREFIX):
      return None

    # a vendor prefix does not change what the property is; an exact entry outranks a prefix entry
    plain = _VENDOR_PREFIX_RE.sub("", name, count = 1) if _VENDOR_PREFIX_RE.match(name) else name
    for exact in ( True, False ):
      for position, ( _, entries ) in enumerate(CSS_ORDER_GROUPS):
        for entry in entries:
          is_prefix = entry.endswith(_PREFIX_MARK)
          if (exact and entry == plain) or (not exact and is_prefix and plain.startswith(entry[:-1])):
            return position
    return None


# ----------------------------------------------------------------------------------------
class SourceChecker:
  """
  Checker of one markup, template or style-sheet file.

  Runs every check of the phase over the text of a file and gives the issues no waiver silences.
  """

  def __init__(self, text: str, settings: CheckSettings, *, is_css: bool = False) -> None:
    """
    Prepare to check the text of a file.

    Args:
      text: Text of the file.
      settings: Settings of the project.
      is_css: Whether the file is a standalone style sheet rather than markup.
    """

    # the file read into its lines, tokens and outline, and the settings of the project
    self._source: MarkupSource = MarkupSource(text, is_css = is_css)
    self._settings: CheckSettings = settings

  def find_all_issues(self) -> list[tuple[int, str, str]]:
    """
    Check the file.

    Guarantees:
      - A complete page, a template, a fragment and a style sheet go through the same checks.
      - A file that cannot be parsed gets exactly one `parse` issue, on the line of the problem or on line 1 when
        the problem has no place, and beyond it only the tool-directive check and the checks that read lines: tabs
        in indentation, trailing whitespace and the end of file, line length.
      - An issue of a waivable check is left out when a waiver covers its line; an issue of any other check is
        never left out.

    Returns:
      The issues left after waivers, each as its 1-based line, its check and its message.
    """

    # Contract:
    # A complete page, a template, a fragment and a style sheet go through the same checks. A file that
    # cannot be parsed gets exactly ONE `parse` issue, on the line of the problem or on line 1 when the
    # problem has no place, and beyond it only the checks that read lines: tabs in indentation, trailing
    # whitespace and the end of file, line length, and a tool directive, which is a finding wherever the
    # file holds it. An issue of a waivable check is
    # left out when a waiver covers its line; an issue of any other check is NEVER left out.

    # the line checks need no structure and always run
    layout = SourceLayout(self._source)
    log = IssueLog()
    LineChecker(layout, self._settings, log).check_lines()

    # a file that does not parse is reported once, where the problem is; a file that parses gets every check
    if (error := self._source.error) is not None:
      line = self._source.line_of(error.offset) if error.offset is not None else 1
      log.add(line, CHECK_PARSE, _OFFSET_RE.sub("", str(error)))
    else:
      LayoutChecker(layout, self._settings, log).check_layout()
      CommentChecker(layout, self._settings, log).check_comments()
      TagChecker(layout, self._settings, log).check_tags()
      StructureChecker(layout, self._settings, log).check_structure()
      TemplateChecker(layout, self._settings, log).check_templates()
      StyleChecker(layout, self._settings, log).check_styles()

    # Domain(htmltool.lint-pipeline):
    # # Which checks a waiver may silence
    # A waiver exists for the rules that have a legitimate exception, where the markup can be right as
    # written: the syntax of a comment, a fragment with more than one root, the language of a comment or
    # a name, the format of a class, an id, a custom property or a template name, an inline style, a
    # numeric character reference, the order of a style sheet and of the declarations of a rule, the
    # depth of a selector, a vendor prefix, a colour literal, the importance flag and a repeated
    # property. Every finding of the external linter can be waived too. The rules of form have no
    # exception and ignore waivers: indentation, line length, blank lines, whitespace, the wrapping of a
    # tag, the purpose comment of a block, the place of a comment, the clause and the separation of a
    # marker, a tool directive, the closing of elements, the quotes of an attribute value and of a
    # string in a template tag, the order of a document head, the spacing, the order and the named ends
    # of template tags, the layout of a style sheet, and a file that cannot be parsed.

    # a waiver silences only the checks that have a legitimate exception
    waivers = WaiverMap(self._source)
    return [ issue for issue in log.issues if issue[1] not in WAIVABLE_CHECKS or not waivers.is_waived(issue[0]) ]


def check_file(target: TargetFile, settings: CheckSettings) -> list[Finding]:
  """
  Check one file of a run.

  Notes:
    - Reads the file from disk.

  Args:
    target: File to check.
    settings: Settings of the project.

  Returns:
    The findings of the file; a file that cannot be read as text gives one `parse` finding.
  """

  # a file that is not text cannot be checked, and says so instead of passing
  try:
    text = target.path.read_bytes().decode(SOURCE_ENCODING)
  except (OSError, ValueError):
    return [ Finding(target.rel, 1, CHECK_PARSE, MSG_UNREADABLE) ]

  # every issue of the file under its reported path
  issues = SourceChecker(text, settings, is_css = target.is_css).find_all_issues()
  return [ Finding(target.rel, line, check, message) for line, check, message in issues ]


def main(argv: list[str]) -> int:
  """
  Run the `hcf` phase and print its findings.

  Guarantees:
    - Exits 1 only when the single file the run names cannot be read or parsed; the presence or count of findings
      never changes the exit status, so a run of several phases goes on to the next one.

  Notes:
    - Writes the findings and the summary line to standard output, and a setup error to standard error.

  Args:
    argv: Command-line arguments, without the program name: at most one path, the directory the run works in when
      none is given.

  Returns:
    1 when the single named file cannot be read or parsed, 2 when the run could not start, 0 otherwise.

  Raises:
    SystemExit: If the command line asks for the usage text, after it is printed.
  """

  # Contract:
  # The phase exits 1 only when the single file the run names cannot be read or parsed; the presence or count of
  # findings NEVER changes the exit status, so a run of several phases goes on to the next one.

  # guard: a run that cannot start says why in one line
  try:
    run = CheckRun.parse(argv, prog = _PROG)
  except CheckSetupError as error:
    sys.stderr.write(f"{_PROG}: {error}\n")
    return EXIT_SETUP

  # every file is checked, and the summary line is the signal of the findings
  report = FindingReport(checked = len(run.files))
  findings = [ finding for target in run.files for finding in check_file(target, run.settings) ]
  report.add_findings(findings)
  report.print_all()

  # only a single named file that cannot be read or parsed fails the run
  failed = run.single_file and any(finding.check == CHECK_PARSE for finding in findings)
  return EXIT_FINDINGS if failed else EXIT_CLEAN


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
