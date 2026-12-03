#!/usr/bin/env python3

from __future__ import annotations

import bisect
import enum
import os
import re
from dataclasses import dataclass, field

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import Callable, Iterator


# Separator between the canonical forms of the tokens of one owner.
_CANON_SEP = "\x1f"

# The fences of a template comment.
_TPL_COMMENT_OPEN = "{#"
_TPL_COMMENT_CLOSE = "#}"

# The opening delimiters of a template expression and of a template statement.
_TPL_EXPR_OPEN = "{{"
_TPL_STMT_OPEN = "{%"

# The fences of a markup comment and of a style comment.
_HTML_COMMENT_OPEN = "<!--"
_HTML_COMMENT_CLOSE = "-->"
_CSS_COMMENT_OPEN = "/*"
_CSS_COMMENT_CLOSE = "*/"

# The openers of the opaque markup declarations, and the ends of a character-data section and of a tag.
_CDATA_OPEN = "<![CDATA["
_CDATA_CLOSE = "]]>"
_DECL_OPENERS = ( "<!", "<?" )
_TAG_OPEN = "<"
_TAG_CLOSE = ">"
_SELF_CLOSE = "/>"

# The quote characters of a string literal and of an attribute value.
_QUOTES = ( "'", '"' )
_DOUBLE_QUOTE = '"'

# The sign that makes a `set` statement an inline assignment, not a block.
_ASSIGN_SIGN = "="

# Statement names with a meaning of their own: the opaque block and its end, the inline-or-block assignment, the
# prefix every block end carries, and the blocks that name the constructs inside them.
_STMT_RAW = "raw"
_STMT_ENDRAW = "endraw"
_STMT_SET = "set"
_STMT_MACRO = "macro"
_END_PREFIX = "end"
_NAMED_BLOCKS = ( "block", _STMT_MACRO )

# Statement names the template language itself defines as blocks: each always needs its end statement.
_KNOWN_BLOCKS = frozenset({
  "block", _STMT_MACRO, "for", "if", "call", "filter", "with", "autoescape", _STMT_RAW, "trans", _STMT_SET,
})

# The openers of the three template constructs.
_TPL_OPENERS = ( "{#", "{{", "{%" )

# Elements that never hold content, so their tag opens no scope.
_VOID_TAGS = frozenset({
  "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr",
})

# Elements whose text keeps its whitespace in the canonical form.
_VERBATIM_TAGS = frozenset({ "pre", "textarea" })

# A string literal with backslash escapes, as template expressions and style sheets write it.
_STRING_RE = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"", re.DOTALL)

# Where the search for the end of a template expression and of a template statement stops.
_EXPR_STOP_RE = re.compile(r"['\"]|\}\}")
_STMT_STOP_RE = re.compile(r"['\"]|%\}")

# The head of a template statement, capturing its name, and the same head capturing the word after the name.
_STMT_NAME_RE = re.compile(r"\{%[-+]?\s*([A-Za-z_]\w*)")
_STMT_LABEL_RE = re.compile(r"\{%[-+]?\s*\w+\s+([A-Za-z_]\w*)")

# The statement that ends an opaque block.
_ENDRAW_RE = re.compile(r"\{%[-+]?\s*endraw\s*[-+]?%\}")

# The heads of an open tag and of a close tag, capturing the tag name; a template construct glued to the
# name is no part of it.
_OPEN_TAG_RE = re.compile(r"<([A-Za-z][^\s/>{]*)")
_CLOSE_TAG_RE = re.compile(r"</([A-Za-z][^\s/>{]*)")

# Where the search for the end of a tag stops, and where the search for the end of a quoted value stops.
_TAG_STOP_RE = re.compile(r"[>'\"]|\{[{%#]")
_VALUE_STOP_RES = { "'": re.compile(r"'|\{[{%#]"), '"': re.compile(r"\"|\{[{%#]") }

# The end of a line, as an editor and git count lines: a line feed, with the carriage return before it when
# there is one. No other character ends a line, a lone carriage return included.
_NEWLINE_RE = re.compile(r"\r?\n")

# A run of whitespace.
_SPACE_RE = re.compile(r"\s+")

# The opening fence of a comment of any of the three kinds as a reading without context sees it, and the closing
# fence each one is ended by.
_LOOSE_OPEN_RE = re.compile(r"<!--|\{#|/\*")
_LOOSE_CLOSERS = { "<!--": "-->", "{#": "#}", "/*": "*/" }

# The opening fence of a comment, with the whitespace-control mark a template comment may glue to it and the
# second asterisk a documentation comment of a style sheet opens with.
_FENCE_OPEN_RE = re.compile(r"<!--|\{#[-+]?|/\*\*(?!/)|/\*")

# A markup comment closed right after its opening fence: complete and empty, whatever follows it.
_HTML_ABRUPT_RE = re.compile(r"<!---?>")

# The closing fence of a comment by the first two characters of its opening fence; a markup comment closed right
# after its opening fence leaves only the end of that fence behind it.
_FENCE_CLOSE_RES = {
  "<!": re.compile(r"(?:-->|^->|^>)\Z"),
  "{#": re.compile(r"[-+]?#\}\Z"),
  "/*": re.compile(r"\*/\Z"),
}

# The leading asterisk of a line inside a style comment, with its indentation and at most one space after it.
_STAR = "*"
_STAR_RE = re.compile(r"[ \t]*\* ?")

# The two characters around a whitespace run when both belong to words.
_WORD_PAIR_RE = re.compile(r"\w\w")

# A template construct inside an open tag, and a quoted attribute value by its quote character: both are atomic
# parts of the item they stand in.
_TAG_TPL_RE = re.compile(r"\{#.*?#\}|\{\{.*?\}\}|\{%.*?%\}", re.DOTALL)
_TAG_QUOTED_RES = {
  "'": re.compile(r"'(?:\{#.*?#\}|\{\{.*?\}\}|\{%.*?%\}|[^'])*'", re.DOTALL),
  '"': re.compile(r"\"(?:\{#.*?#\}|\{\{.*?\}\}|\{%.*?%\}|[^\"])*\"", re.DOTALL),
}

# A template comment inside a tag, an attribute with a value, a bare attribute name, a lone template construct.
_TPL_COMMENT_RE = re.compile(r"\{#.*?#\}", re.DOTALL)
_ATTR_RE = re.compile(r"([^\s=\"'{]+)\s*=\s*(.*)", re.DOTALL)
_BARE_NAME_RE = re.compile(r"[^\s=\"'{]+")
_TPL_PARTS_RE = re.compile(r"(\{[{%][-+]?)(.*?)([-+]?[%}]\})", re.DOTALL)

# A whole template expression or statement inside an attribute value: it ends at the first closing delimiter outside
# its string literals, the way the tokenizer finds the end; a quote that opens no whole literal is an ordinary
# character.
_TPL_SPAN_RE = re.compile(
  r"\{\{(?:(?>'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|['\"])|(?!\}\})[^'\"])*\}\}"
  r"|\{%(?:(?>'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|['\"])|(?!%\})[^'\"])*%\}",
  re.DOTALL,
)

# Spaces a style sheet allows around a comma, after a colon and around a selector combinator.
_CSS_COMMA_RE = re.compile(r"\s*,\s*")
_CSS_COLON_RE = re.compile(r":\s+")
_CSS_COMBINATOR_RE = re.compile(r"\s*([>+~])\s*")
_CSS_COMBINATOR_KEEP = r"\1"

# The head of a resource reference of a style sheet, up to the first character of its address.
_CSS_URL_RE = re.compile(r"(?<![\w-])url\(\s*", re.IGNORECASE)
_CSS_URL_CLOSE = ")"

# The parts of a style text that stand as written in its canonical form: a string literal and an unquoted
# resource reference.
_CSS_VERBATIM_RE = re.compile(
  r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|(?<![\w-])url\(\s*(?!['\"\s])[^)]*\)",
  re.DOTALL | re.IGNORECASE,
)

# The pieces a script is read in: a string or template literal, a regular-expression literal, a word or a number,
# a line comment and a block comment.
_JS_STRING_RE = re.compile(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`(?:[^`\\]|\\.)*`", re.DOTALL)
_JS_REGEX_RE = re.compile(r"/(?:[^/\\\n\[]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/[A-Za-z]*")
_JS_WORD_RE = re.compile(r"[A-Za-z_$][\w$]*|\d[\w.]*")
_JS_LINE_COMMENT_RE = re.compile(r"//[^\n]*")
_JS_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)

# The quote characters of a script, the slash a regular-expression literal opens with, and the fences of its
# two kinds of comment.
_JS_QUOTES = ( "'", '"', "`" )
_JS_SLASH = "/"
_JS_COMMENT_OPENERS = ( "//", "/*" )

# Words of a script after which a slash opens a regular-expression literal, and the characters that end a value,
# after which a slash divides.
_JS_PREFIX_WORDS = frozenset({
  "return", "typeof", "instanceof", "in", "of", "new", "delete", "void", "throw", "case", "do", "else", "yield",
  "await",
})
_JS_VALUE_ENDS = ( ")", "]", "}" )


# ----------------------------------------------------------------------------------------
class ScanMode(enum.Enum):
  """
  Syntax a span of a source file is read in.

  Decides which constructs may open inside the span and what kind of token plain text there becomes.

  Attributes:
    MARKUP: Markup with template constructs.
    SCRIPT: Body of a script element, which is opaque but still open to template constructs.
    PLAIN: Body of a text-only element, which holds template constructs and no markup.
    STYLE: Body of a style element, read as a style sheet with template constructs.
    SHEET: Standalone style sheet, which holds no template constructs.
  """

  MARKUP = enum.auto()
  SCRIPT = enum.auto()
  PLAIN = enum.auto()
  STYLE = enum.auto()
  SHEET = enum.auto()


# ----------------------------------------------------------------------------------------
class TokenKind(enum.Enum):
  """
  Kind of a token of a source file.

  Decides how a token takes part in the structure of the file and in its canonical form.

  Attributes:
    TEXT: Plain text of markup.
    COMMENT: Comment of any of the three kinds.
    OPEN_TAG: Open tag of an element.
    CLOSE_TAG: Close tag of an element.
    STATEMENT: Template statement.
    EXPRESSION: Template expression.
    DECLARATION: Opaque markup declaration: a document type, a character-data section or a processing instruction.
    SCRIPT: Text of a script body.
    CSS_TEXT: Text of a style sheet between its braces and semicolons.
    CSS_OPEN: Opening brace of a style rule.
    CSS_CLOSE: Closing brace of a style rule.
    CSS_END: Semicolon that ends a style declaration.
  """

  TEXT = enum.auto()
  COMMENT = enum.auto()
  OPEN_TAG = enum.auto()
  CLOSE_TAG = enum.auto()
  STATEMENT = enum.auto()
  EXPRESSION = enum.auto()
  DECLARATION = enum.auto()
  SCRIPT = enum.auto()
  CSS_TEXT = enum.auto()
  CSS_OPEN = enum.auto()
  CSS_CLOSE = enum.auto()
  CSS_END = enum.auto()


# ----------------------------------------------------------------------------------------
class NodeKind(enum.Enum):
  """
  Kind of a construct in the outline of a source file.

  Decides how a construct nests and what a comment placed before it describes.

  Attributes:
    ROOT: The whole file.
    ELEMENT: Markup element, a void or self-closed one that holds nothing included.
    BLOCK: Template block closed by its end statement.
    RULE: Style rule with braces.
    LEAF: Construct that holds nothing: a declaration, a script chunk, a template statement that opens no block, an
      expression or a style item.
  """

  ROOT = enum.auto()
  ELEMENT = enum.auto()
  BLOCK = enum.auto()
  RULE = enum.auto()
  LEAF = enum.auto()


# Scan modes that read style-sheet syntax.
_CSS_MODES = ( ScanMode.STYLE, ScanMode.SHEET )

# The kind of a text chunk in each scan mode.
_TEXT_KINDS = {
  ScanMode.MARKUP: TokenKind.TEXT,
  ScanMode.SCRIPT: TokenKind.SCRIPT,
  ScanMode.PLAIN: TokenKind.TEXT,
  ScanMode.STYLE: TokenKind.CSS_TEXT,
  ScanMode.SHEET: TokenKind.CSS_TEXT,
}

# Where a text chunk may end in each scan mode: the first character of anything that is not text there.
_TEXT_STOP_RES = {
  ScanMode.MARKUP: re.compile(r"[<{]"),
  ScanMode.SCRIPT: re.compile(r"\{"),
  ScanMode.PLAIN: re.compile(r"\{"),
  ScanMode.STYLE: re.compile(r"[{};'\"/]|(?<![\w-])url\(", re.IGNORECASE),
  ScanMode.SHEET: re.compile(r"[{};'\"/]|(?<![\w-])url\(", re.IGNORECASE),
}

# Scan modes of the body of an element whose content is not markup.
_BODY_SCAN_MODES = ( ScanMode.SCRIPT, ScanMode.PLAIN, ScanMode.STYLE )

# Elements whose body is not markup, with the mode the body is read in.
_BODY_MODES = {
  "script": ScanMode.SCRIPT,
  "style": ScanMode.STYLE,
  "textarea": ScanMode.PLAIN,
  "title": ScanMode.PLAIN,
}

# The start of the close tag that ends each such body.
_BODY_END_RES = { name: re.compile("</" + name, re.IGNORECASE) for name in _BODY_MODES }

# Bodies that must be closed for the file to parse: their content is another language.
_CLOSED_BODIES = ( "script", "style" )

# The single-character tokens of a style sheet.
_CSS_MARKS = { "{": TokenKind.CSS_OPEN, "}": TokenKind.CSS_CLOSE, ";": TokenKind.CSS_END }

# Token kinds that are comments or separators and add nothing to a canonical form.
_SILENT_KINDS = ( TokenKind.COMMENT, TokenKind.CSS_END )

# Token kinds whose canonical form is their text with whitespace runs collapsed.
_COLLAPSED_KINDS = ( TokenKind.TEXT, TokenKind.DECLARATION )

# Token kinds of the template constructs.
_TPL_KINDS = ( TokenKind.STATEMENT, TokenKind.EXPRESSION )

# Token kinds after which a style text no longer belongs to the selector of a rule: a semicolon, a closing brace
# and a tag of the markup the style sheet stands in.
_ITEM_ENDS = ( TokenKind.CSS_END, TokenKind.CSS_CLOSE, TokenKind.OPEN_TAG, TokenKind.CLOSE_TAG )


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class Token:
  """
  Piece of a source file located by character offsets.

  Attributes:
    kind: What the token is.
    start: Offset of its first character.
    end: Offset right after its last character.
    name: Lowercased tag name of a tag, statement name of a template statement, empty otherwise.
    is_leaf: Whether an open tag opens no scope: a void element or a self-closed tag.
    is_css: Whether the token was read as part of a style sheet.
  """

  # What the token is
  kind: TokenKind

  # Offset of its first character, and the offset right after its last one
  start: int
  end: int

  # Lowercased tag name of a tag, statement name of a template statement
  name: str = ""

  # Whether an open tag opens no scope: a void element or a self-closed tag
  is_leaf: bool = False

  # Whether the token was read as part of a style sheet
  is_css: bool = False


# ----------------------------------------------------------------------------------------
@dataclass(eq = False)
class Node:
  """
  Construct of the outline of a source file, located by token indexes.

  Attributes:
    kind: What the node is.
    start: Index of its first token.
    end: Index of its last token.
    name: Tag name of an element, statement name of a template block, empty otherwise.
    label: Name a template block or macro gives to the construct it holds, empty otherwise.
    parent: Node that holds this one, None for the root.
    children: Nodes this one holds, in file order.
  """

  # What the node is
  kind: NodeKind

  # Index of its first token, and of its last one
  start: int
  end: int

  # Tag name of an element, statement name of a template block
  name: str = ""

  # The name a template block or macro gives to the construct it holds
  label: str = ""

  # The node that holds this one, absent for the root
  parent: Node | None = None

  # The nodes this one holds, in file order
  children: list[Node] = field(default_factory = list)


# ----------------------------------------------------------------------------------------
class MarkupParseError(Exception):
  """
  Error for a source file whose constructs cannot be split or nested.

  Attributes:
    offset: Offset of the construct that cannot be read, None when the error names no place.
  """

  def __init__(self, message: str, *, offset: int | None = None) -> None:
    """
    Record what cannot be read and where.

    Args:
      message: What is wrong with the file.
      offset: Offset of the construct that cannot be read, None when the error names no place.
    """

    # the message is the whole text of the error
    super().__init__(message)

    # where the unreadable construct begins
    self.offset: int | None = offset


# ----------------------------------------------------------------------------------------
class MarkupTokenizer:
  """
  Splitter of a markup, template or style-sheet text into tokens.

  Reads one text and produces the tokens that cover it in file order, comments of all three kinds included.
  """

  def __init__(self, text: str, *, is_css: bool = False) -> None:
    """
    Prepare to split a text into tokens.

    Args:
      text: Text to split.
      is_css: Whether the text is a standalone style sheet rather than markup.
    """

    # the text to split, and whether it is a standalone style sheet
    self._text: str = text
    self._is_css: bool = is_css

    # the tokens found so far, in file order
    self._tokens: list[Token] = []

    # whether the scan stands inside an opaque block, where no template construct is read
    self._is_literal: bool = False

  def parse_tokens(self) -> list[Token]:
    """
    Split the text into tokens.

    Guarantees:
      - The tokens cover the text in file order, except that a template comment written between the attributes of
        an open tag comes right before the token of that tag, which spans it; every comment of the three kinds is
        a token of its own.
      - Text that only looks like a comment is never a comment token: inside a template expression or statement,
        a template comment inside an opaque block, inside a quoted attribute value, a script, a text-only element,
        a style string or an unquoted resource reference of a style sheet.
      - A construct with no end, or one that runs past the end of the element body it stands in, raises instead of
        yielding a token.

    Returns:
      The tokens in file order, each template comment of an open tag right before the tag.

    Raises:
      MarkupParseError: If a construct, a quoted value or a script or style body has no end, or a construct runs past
        the end of the element body it stands in.
    """

    # Contract:
    # The tokens cover the text in file order, except that a template comment written between the attributes
    # of an open tag comes right before the token of that tag, which spans it; every comment of the three
    # kinds is a token of its own.
    # Text that only looks like a comment — inside a template expression or statement, a template comment
    # inside an opaque block, inside a quoted attribute value, a script, a text-only element, a style string
    # or an unquoted resource reference of a style sheet — is never a comment token.
    # A construct with no end, or one that runs past the end of the element body it stands in, raises
    # instead of yielding a token.

    # a style sheet is read as one, anything else as markup with template constructs
    self._tokens = []
    self._is_literal = False
    self._scan_span(0, len(self._text), ScanMode.SHEET if self._is_css else ScanMode.MARKUP)
    return self._tokens

  def _scan_span(self, start: int, limit: int, mode: ScanMode) -> int:
    """
    Split one span of the text into tokens.

    Args:
      start: Offset the span begins at.
      limit: Offset the span ends at.
      mode: Syntax the span is read in.

    Returns:
      The offset reading stopped at, never before `limit`.

    Raises:
      MarkupParseError: If a construct inside the span has no end, or runs past the end of the element body it
        stands in.
    """

    # walk the span: a construct ends the text chunk before it, anything else extends the chunk
    pos = chunk = start
    while pos < limit:
      found = self._read_construct(pos, mode, limit)

      # plain text: jump to the next character that may open a construct
      if found is None:
        stop = _TEXT_STOP_RES[mode].search(self._text, pos + 1, limit)
        pos = stop.start() if stop else limit
        continue

      # a construct that yields tokens closes the chunk; a style string yields none and stays inside it
      tokens = found[1]
      if tokens:
        self._add_text(chunk, pos, mode)
        self._tokens.extend(tokens)
        chunk = found[0]
      pos = found[0]

      # an element whose body is not markup: the body is read in its own mode up to the close tag
      if mode is ScanMode.MARKUP and tokens and self._has_body(tokens[-1]):
        pos = chunk = self._scan_span(pos, self._find_body_end(tokens[-1], limit), _BODY_MODES[tokens[-1].name])

      # an opaque block: its body is read in the same mode with template constructs off, up to its end statement
      if tokens and tokens[-1].kind is TokenKind.STATEMENT and tokens[-1].name == _STMT_RAW:
        pos = chunk = self._scan_opaque(tokens[-1], limit, mode)

    # the text left after the last construct
    self._add_text(chunk, limit, mode)
    return max(pos, limit)

  def _scan_opaque(self, opener: Token, limit: int, mode: ScanMode) -> int:
    """
    Split the body of an opaque block, and the statement that ends it, into tokens.

    Args:
      opener: Statement that opens the block.
      limit: Offset the span the block stands in ends at.
      mode: Syntax the block stands in.

    Returns:
      The offset after the end statement of the block.

    Raises:
      MarkupParseError: If the block has no end statement inside the span it stands in.
    """

    # guard: an opaque block with no end swallows the rest of the span
    if (closer := _ENDRAW_RE.search(self._text, opener.end, limit)) is None:
      raise MarkupParseError(f"opaque block at offset {opener.start} is never closed", offset = opener.start)

    # the body is read with template constructs off, whatever they look like
    self._is_literal = True
    self._scan_span(opener.end, closer.start(), mode)
    self._is_literal = False

    # the end statement is a token of its own
    self._tokens.append(Token(TokenKind.STATEMENT, closer.start(), closer.end(), name = _STMT_ENDRAW,
                              is_css = mode in _CSS_MODES))
    return closer.end()

  def _add_text(self, start: int, end: int, mode: ScanMode) -> None:
    """
    Record a text token for a chunk, unless the chunk is empty.

    Args:
      start: Offset of the chunk's first character.
      end: Offset right after the chunk's last character.
      mode: Syntax the chunk was read in, which decides the kind of the token.
    """

    # an empty chunk is no token
    if end > start:
      self._tokens.append(Token(_TEXT_KINDS[mode], start, end, is_css = mode in _CSS_MODES))

  @staticmethod
  def _has_body(token: Token) -> bool:
    """
    Tell whether a token opens an element whose body is not markup.

    Args:
      token: Token to inspect.

    Returns:
      True for an open tag of a script, style or text-only element that holds content, False otherwise.
    """

    return token.kind is TokenKind.OPEN_TAG and not token.is_leaf and token.name in _BODY_MODES

  def _find_body_end(self, tag: Token, limit: int) -> int:
    """
    Find where the body of an element that is not markup ends.

    Args:
      tag: Open tag of the element.
      limit: Offset the span the element stands in ends at.

    Returns:
      The offset of the close tag that ends the body, or the end of the span for a text-only element left open.

    Raises:
      MarkupParseError: If a script or a style element is never closed.
    """

    closer = _BODY_END_RES[tag.name].search(self._text, tag.end, limit)

    # guard: a script or a style sheet with no close tag cannot be told from the markup after it
    if closer is None and tag.name in _CLOSED_BODIES:
      raise MarkupParseError(f"<{tag.name}> at offset {tag.start} is never closed", offset = tag.start)
    return closer.start() if closer else limit

  def _is_cut_short(self, found: tuple[int, list[Token]], limit: int) -> bool:
    """
    Tell whether a construct opens a script or a style element whose close tag lies past the end of its span.

    Args:
      found: Offset after the construct with the tokens it yields.
      limit: Offset the span the construct stands in ends at.

    Returns:
      True for the open tag of a script or a style element with no close tag inside the span, False otherwise.
    """

    # only a script or a style element must be closed; a text-only element left open runs to the end of the span
    tag = found[1][-1] if found[1] else None
    if tag is None or not self._has_body(tag) or tag.name not in _CLOSED_BODIES:
      return False
    return _BODY_END_RES[tag.name].search(self._text, found[0], limit) is None

  def _read_construct(self, pos: int, mode: ScanMode, limit: int) -> tuple[int, list[Token]] | None:
    """
    Read the construct that opens at an offset.

    Args:
      pos: Offset to read at.
      mode: Syntax the offset is read in.
      limit: Offset the span being read ends at.

    Returns:
      The offset after the construct with the tokens it yields, or None when plain text stands there.

    Raises:
      MarkupParseError: If the construct has no end, or ends after the body it stands in.
    """

    # Domain(htmltool.marker-grammar):
    # # Which constructs a markup file is split into
    # A markup file is read left to right, and template constructs are recognised first: in text, inside
    # a tag, inside a script and inside an embedded style sheet. A template comment, expression and
    # statement each end at their own closing delimiter, which is looked for outside the string literals
    # they hold. Inside the body of a script, of a style element and of a text-only element an opening
    # delimiter starts a template construct only when the construct ends inside that same body; otherwise
    # it is plain text of the body, as a hash selector right after a brace is in a minified style sheet.
    # Between the statement that opens an opaque block and the one that ends it template constructs are
    # switched off: the body is read as the markup, script or style it stands in, so a markup comment
    # there is a comment, a template comment there is plain text, and a markup construct the end of the
    # block cuts short is plain text too, a script or a style element whose close tag lies past the end of
    # the block included. Markup comes next: a comment ends at the first closing fence, and one closed
    # right after its opening fence is complete and empty, whatever follows it; a document type, a
    # character-data section and a processing instruction are opaque; a tag ends at the first closing
    # bracket outside its quoted values and template constructs, and a quote opens a quoted value only
    # right after the equals sign, so an apostrophe inside an unquoted value is a plain character. The body
    # of a script is opaque and belongs to another language, so no comment of that language is ever read;
    # the body of a style element is a style sheet; the body of a text-only element holds no markup comments.
    # In a style sheet an unquoted resource reference is opaque up to its closing parenthesis: no comment,
    # string or brace is read inside it. A standalone style sheet holds no template constructs at all.

    # inside an opaque block only the syntax of the mode is read, and whatever does not end there is text
    if self._is_literal:
      try:
        found = self._read_plain(pos, mode)
      except MarkupParseError:
        return None
      return found if found is not None and found[0] <= limit and not self._is_cut_short(found, limit) else None

    # in markup a template construct is read wherever its opening delimiter stands
    is_template = mode is not ScanMode.SHEET and self._text.startswith(_TPL_OPENERS, pos)
    if is_template and mode is ScanMode.MARKUP:
      return self._read_template(pos, is_css = False)

    # in a body that is not markup it is one only when it ends inside that body
    if is_template and (found := self._read_enclosed(pos, limit, is_css = mode in _CSS_MODES)) is not None:
      return found

    # then the syntax of the mode itself
    found = self._read_plain(pos, mode)

    # guard: a construct that runs past the end of the body it stands in
    if found is not None and found[0] > limit:
      raise MarkupParseError(f"construct at offset {pos} is not closed inside its body", offset = pos)
    return found

  def _read_plain(self, pos: int, mode: ScanMode) -> tuple[int, list[Token]] | None:
    """
    Read the construct of the mode's own syntax that opens at an offset, template constructs aside.

    Args:
      pos: Offset to read at.
      mode: Syntax the offset is read in.

    Returns:
      The offset after the construct with the tokens it yields, or None when plain text stands there.

    Raises:
      MarkupParseError: If the construct has no end.
    """

    # a style sheet and markup have constructs of their own
    if mode in _CSS_MODES:
      return self._read_css_construct(pos)
    if mode is ScanMode.MARKUP:
      return self._read_html_construct(pos)

    # a script body and a text-only body are opaque: nothing in them is a construct, a script comment included
    # limit: a script body is another language's code and is not scanned, a nested language needs a request
    # shape of the provider contract that carries source text
    return None

  def _read_enclosed(self, pos: int, limit: int, *, is_css: bool) -> tuple[int, list[Token]] | None:
    """
    Read a template construct that must end inside the body it opens in.

    Args:
      pos: Offset of the opening delimiter.
      limit: Offset the body ends at.
      is_css: Whether the body is a style sheet.

    Returns:
      The offset after the construct with its token, or None when it has no end inside the body.
    """

    # a construct with no end at all is none either
    try:
      found = self._read_template(pos, is_css = is_css)
    except MarkupParseError:
      return None
    return found if found[0] <= limit else None

  def _read_template(self, pos: int, *, is_css: bool) -> tuple[int, list[Token]]:
    """
    Read the template comment, expression or statement that opens at an offset.

    Args:
      pos: Offset of the opening delimiter.
      is_css: Whether the construct stands in a style sheet.

    Returns:
      The offset after the construct with its one token.

    Raises:
      MarkupParseError: If the construct or a string literal inside it has no end.
    """

    # a comment and an expression are told by their opening delimiter
    end = self._skip_template(pos)
    if self._text.startswith(_TPL_COMMENT_OPEN, pos):
      return self._make_single(TokenKind.COMMENT, pos, end, is_css)
    if self._text.startswith(_TPL_EXPR_OPEN, pos):
      return self._make_single(TokenKind.EXPRESSION, pos, end, is_css)

    # a statement is named by its first identifier
    head = _STMT_NAME_RE.match(self._text, pos)
    return end, [ Token(TokenKind.STATEMENT, pos, end, name = head.group(1) if head else "", is_css = is_css) ]

  @staticmethod
  def _make_single(kind: TokenKind, start: int, end: int, is_css: bool = False) -> tuple[int, list[Token]]:
    """
    Build the result of a construct that is exactly one token.

    Args:
      kind: Kind of the token.
      start: Offset of its first character.
      end: Offset right after its last character.
      is_css: Whether the token is part of a style sheet.

    Returns:
      The end offset with a list holding the token.
    """

    return end, [ Token(kind, start, end, is_css = is_css) ]

  def _read_css_construct(self, pos: int) -> tuple[int, list[Token]] | None:
    """
    Read the style-sheet construct that opens at an offset.

    Args:
      pos: Offset to read at.

    Returns:
      The offset after the construct with its tokens, no token for a string literal or a resource reference, or
      None when text stands there.

    Raises:
      MarkupParseError: If a comment, a string literal or an unquoted resource reference has no end.
    """

    # a comment is a token of its own
    if self._text.startswith(_CSS_COMMENT_OPEN, pos):
      end = self._find_end(_CSS_COMMENT_CLOSE, pos + len(_CSS_COMMENT_OPEN), pos)
      return self._make_single(TokenKind.COMMENT, pos, end, is_css = True)

    # a string stays inside its text chunk: it may hold comment fences, braces and semicolons
    if self._text[pos] in _QUOTES:
      return self._skip_string(pos), []

    # so does a resource reference: a quoted address is the string read next, an unquoted one is opaque up to
    # its closing parenthesis
    if (head := _CSS_URL_RE.match(self._text, pos)) is not None:
      is_quoted = self._text.startswith(_QUOTES, head.end())
      return head.end() if is_quoted else self._find_end(_CSS_URL_CLOSE, head.end(), pos), []

    # a brace or a semicolon is a token; anything else is text
    if (kind := _CSS_MARKS.get(self._text[pos])) is not None:
      return self._make_single(kind, pos, pos + 1, is_css = True)
    return None

  def _read_html_construct(self, pos: int) -> tuple[int, list[Token]] | None:
    """
    Read the markup construct that opens at an offset.

    Args:
      pos: Offset to read at.

    Returns:
      The offset after the construct with its tokens, or None when the offset opens no markup construct.

    Raises:
      MarkupParseError: If the construct has no end.
    """

    # guard: only an angle bracket opens a markup construct
    if not self._text.startswith(_TAG_OPEN, pos):
      return None

    # a comment closed right after its opening fence is complete and empty
    if (abrupt := _HTML_ABRUPT_RE.match(self._text, pos)) is not None:
      return self._make_single(TokenKind.COMMENT, pos, abrupt.end())

    # any other comment ends at the first closing fence
    if self._text.startswith(_HTML_COMMENT_OPEN, pos):
      end = self._find_end(_HTML_COMMENT_CLOSE, pos + len(_HTML_COMMENT_OPEN), pos)
      return self._make_single(TokenKind.COMMENT, pos, end)

    # a character-data section, a document type and a processing instruction are opaque
    if self._text.startswith(_CDATA_OPEN, pos):
      return self._make_single(TokenKind.DECLARATION, pos, self._find_end(_CDATA_CLOSE, pos, pos))
    if self._text.startswith(_DECL_OPENERS, pos):
      return self._make_single(TokenKind.DECLARATION, pos, self._find_end(_TAG_CLOSE, pos, pos))

    # a close tag, then an open tag; an angle bracket that opens neither is text
    if (head := _CLOSE_TAG_RE.match(self._text, pos)) is not None:
      end = self._find_end(_TAG_CLOSE, head.end(), pos)
      return end, [ Token(TokenKind.CLOSE_TAG, pos, end, name = head.group(1).lower()) ]
    if (head := _OPEN_TAG_RE.match(self._text, pos)) is not None:
      return self._read_open_tag(pos, head)
    return None

  def _read_open_tag(self, pos: int, head: re.Match[str]) -> tuple[int, list[Token]]:
    """
    Read an open tag together with the template comments written between its attributes.

    Args:
      pos: Offset of the tag's opening bracket.
      head: Match of the tag head, which names the tag.

    Returns:
      The offset after the tag with its tokens: the comments inside it first, then the open tag.

    Raises:
      MarkupParseError: If the tag, a quoted value or a template construct inside it has no end.
    """

    # the tag ends at the first closing bracket outside its quoted values and template constructs
    comments: list[Token] = []
    cur = head.end()
    while (hit := _TAG_STOP_RE.search(self._text, cur)) is not None:
      # the closing bracket: the tag is complete, and the comments written inside it go before it
      if hit.group() == _TAG_CLOSE:
        name = head.group(1).lower()
        is_leaf = name in _VOID_TAGS or self._text.startswith(_SELF_CLOSE, hit.end() - len(_SELF_CLOSE))
        return hit.end(), [ *comments, Token(TokenKind.OPEN_TAG, pos, hit.end(), name = name, is_leaf = is_leaf) ]

      # a quoted value is skipped whole; a quote that follows no equals sign is a plain character
      if hit.group() in _QUOTES:
        is_value = TagReader.is_value_quote(self._text, hit.start(), head.end())
        cur = self._skip_value(hit.start()) if is_value else hit.end()
        continue

      # inside an opaque block the opening delimiter of a template construct is a plain character
      if self._is_literal:
        cur = hit.end()
        continue

      # a template construct is skipped whole; a template comment between the attributes is a real comment
      cur = self._skip_template(hit.start())
      if hit.group() == _TPL_COMMENT_OPEN:
        comments.append(Token(TokenKind.COMMENT, hit.start(), cur))
    raise MarkupParseError(f"tag at offset {pos} is never closed", offset = pos)

  def _skip_value(self, pos: int) -> int:
    """
    Find the end of a quoted attribute value.

    Args:
      pos: Offset of the opening quote.

    Returns:
      The offset after the closing quote.

    Raises:
      MarkupParseError: If the value or a template construct inside it has no end.
    """

    # the closing quote is the first one outside the template constructs the value holds
    cur = pos + 1
    while (hit := _VALUE_STOP_RES[self._text[pos]].search(self._text, cur)) is not None:
      if hit.group() == self._text[pos]:
        return hit.end()
      cur = hit.end() if self._is_literal else self._skip_template(hit.start())
    raise MarkupParseError(f"attribute value at offset {pos} is never closed", offset = pos)

  def _skip_template(self, pos: int) -> int:
    """
    Find the end of a template comment, expression or statement.

    Args:
      pos: Offset of the construct's opening delimiter.

    Returns:
      The offset after the closing delimiter.

    Raises:
      MarkupParseError: If the construct or a string literal inside it has no end.
    """

    # a template comment ends at its first closing fence, whatever it holds
    if self._text.startswith(_TPL_COMMENT_OPEN, pos):
      return self._find_end(_TPL_COMMENT_CLOSE, pos + len(_TPL_COMMENT_OPEN), pos)

    # an expression and a statement end at their closing delimiter outside the string literals they hold
    stop_re = _EXPR_STOP_RE if self._text.startswith(_TPL_EXPR_OPEN, pos) else _STMT_STOP_RE
    cur = pos + len(_TPL_EXPR_OPEN)
    while (hit := stop_re.search(self._text, cur)) is not None:
      if hit.group() not in _QUOTES:
        return hit.end()
      cur = self._skip_string(hit.start())
    raise MarkupParseError(f"template construct at offset {pos} is never closed", offset = pos)

  def _skip_string(self, pos: int) -> int:
    """
    Find the end of a string literal.

    Args:
      pos: Offset of the opening quote.

    Returns:
      The offset after the closing quote.

    Raises:
      MarkupParseError: If the literal has no closing quote.
    """

    # guard: a string literal with no closing quote
    if (literal := _STRING_RE.match(self._text, pos)) is None:
      raise MarkupParseError(f"string literal at offset {pos} is never closed", offset = pos)
    return literal.end()

  def _find_end(self, closer: str, pos: int, start: int) -> int:
    """
    Find the end of a construct by its closing delimiter.

    Args:
      closer: Closing delimiter to look for.
      pos: Offset the search starts at.
      start: Offset the construct began at, named in the error.

    Returns:
      The offset after the closing delimiter.

    Raises:
      MarkupParseError: If the delimiter does not occur.
    """

    # guard: a construct with no closing delimiter
    if (found := self._text.find(closer, pos)) < 0:
      raise MarkupParseError(f"construct at offset {start} is never closed with `{closer}`", offset = start)
    return found + len(closer)


# ----------------------------------------------------------------------------------------
class CanonicalForm:
  """
  Layout-independent text of the tokens of a markup file.

  Gives each token a normalised text that ignores layout and comments, so that equal markup has equal text.
  """

  @classmethod
  def render(cls, token: Token, raw: str, *, is_verbatim: bool = False, is_selector: bool = False) -> str | None:
    """
    Render the canonical form of a token.

    Guarantees:
      - The form of a token is unchanged by re-indentation and by line position, except the text of an element
        that keeps its whitespace, an attribute value and a string, template or regular-expression literal, which
        are taken as written; a comment has no form.
      - The form changes when a tag name, an attribute, a text, a template construct or a style declaration changes.

    Args:
      token: Token to render.
      raw: Source text of the token.
      is_verbatim: Whether the token stands in an element that keeps the whitespace of its text.
      is_selector: Whether the token is style text in the selector of a rule, where the spaces around a combinator
        sign are dropped; it changes nothing for any other token.

    Returns:
      The canonical text, or None when the token has no form.
    """

    # Contract:
    # The form of a token is unchanged by re-indentation and by line position, except the text of an element
    # that keeps its whitespace, an attribute value and a string, template or regular-expression literal,
    # which are taken as written; a comment has no form.
    # It changes when a tag name, an attribute, a text, a template construct or a style declaration changes.

    # Domain(htmltool.marker-grammar):
    # # The canonical form of markup
    # The fingerprint of a piece of markup is taken from a form that ignores layout. Comments of all three
    # kinds are left out. In text, every run of whitespace counts as one space and the text is trimmed, and
    # text that is only whitespace is left out; inside an element that preserves whitespace the text stands
    # as written. An open tag is its lowercased name followed by its attributes, one space apart: attribute
    # names are lowercased, a value keeps its text as written and is put in double quotes whether it was
    # quoted or not, unless it holds a double quote or is an unquoted value of nothing, and a self-closing
    # slash is dropped; a template comment between the attributes or inside a value is left out. A close
    # tag is its lowercased name. A template expression or statement keeps its delimiters and
    # whitespace-control marks as written, and loses all whitespace outside its string literals except one
    # space between two words; it takes this same form wherever it stands, inside an attribute value as well
    # as outside a tag. An opaque declaration counts every whitespace run as one space. A script body counts
    # every run of whitespace, line comments and block comments outside its string, template and
    # regular-expression literals as one space, while those literals stand as written; a script whose string
    # or template literal or block comment cannot be followed to its end only has its whitespace runs
    # counted as one space, comments kept.
    # In a style sheet whitespace runs count as one space, the spaces around a comma and after a colon are
    # dropped, and so are the spaces around a child or sibling combinator in the selector of a rule; in a
    # declaration value the same signs keep their spaces. Braces stand as written and semicolons are left
    # out; a string literal and an unquoted resource reference stand as written.

    # a comment and a style separator add nothing
    if token.kind in _SILENT_KINDS:
      return None

    # text of a whitespace-preserving element stands as written; other text is collapsed, and dropped when blank
    if token.kind is TokenKind.TEXT and is_verbatim:
      return raw
    if token.kind in _COLLAPSED_KINDS:
      return cls._collapse(raw) or None

    # a script and a style text keep their literals as written
    if token.kind is TokenKind.SCRIPT:
      return cls._render_script(raw) or None
    if token.kind is TokenKind.CSS_TEXT:
      return cls._render_style(raw, is_selector = is_selector) or None

    # tags and template constructs have forms of their own; a style brace stands as written
    if token.kind is TokenKind.OPEN_TAG:
      return cls._render_tag(raw, token.name)
    if token.kind is TokenKind.CLOSE_TAG:
      return f"</{token.name}>"
    if token.kind in _TPL_KINDS:
      return cls._render_template(raw)
    return raw

  @staticmethod
  def _collapse(raw: str) -> str:
    """
    Collapse every whitespace run of a text into one space and trim it.

    Args:
      raw: Text to collapse.

    Returns:
      The collapsed text.
    """

    return _SPACE_RE.sub(" ", raw).strip()

  @staticmethod
  def _squeeze_style(gap: str, *, is_selector: bool) -> str:
    """
    Normalise a stretch of style text that holds no string literal and no resource reference.

    Args:
      gap: Text to normalise.
      is_selector: Whether the text stands in the selector of a rule, where a combinator sign separates selectors.

    Returns:
      The text with each whitespace run as one space and no space around a comma or after a colon; in a selector also
      no space around a combinator sign.
    """

    # each run of whitespace is one space, and the spaces a style sheet does not need are dropped
    spaced = _CSS_COLON_RE.sub(":", _CSS_COMMA_RE.sub(",", _SPACE_RE.sub(" ", gap)))

    # a combinator sign separates selectors only in a selector; in a value it is an operator and keeps its spaces
    return _CSS_COMBINATOR_RE.sub(_CSS_COMBINATOR_KEEP, spaced) if is_selector else spaced

  @classmethod
  def _render_style(cls, raw: str, *, is_selector: bool) -> str:
    """
    Render a style text with its string literals and unquoted resource references as written.

    Args:
      raw: Source text of the style text.
      is_selector: Whether the text stands in the selector of a rule.

    Returns:
      The canonical text, trimmed.
    """

    # the literals stand as written; the text between them is normalised
    pieces: list[str] = []
    cur = 0
    for literal in _CSS_VERBATIM_RE.finditer(raw):
      pieces.extend(( cls._squeeze_style(raw[cur:literal.start()], is_selector = is_selector), literal.group() ))
      cur = literal.end()
    pieces.append(cls._squeeze_style(raw[cur:], is_selector = is_selector))
    return "".join(pieces).strip()

  @classmethod
  def _render_script(cls, raw: str) -> str:
    """
    Render a script text without its comments, with its literals as written.

    Args:
      raw: Source text of the script text.

    Returns:
      The canonical text, trimmed; the trimmed text with only its whitespace runs collapsed when a string or
      template literal or a block comment of the script has no end in it.
    """

    # limit: a small reader of literals and comments, not a script parser; a real tokenizer of the script
    # language if a slash after a closing brace or a nested template literal has to be told apart
    pieces: list[str] = []
    is_operand = True
    pos = 0
    while pos < len(raw):
      # a whitespace run and a comment are one space, once
      if raw[pos].isspace() or raw.startswith(_JS_COMMENT_OPENERS, pos):
        gap = _SPACE_RE.match(raw, pos) or _JS_LINE_COMMENT_RE.match(raw, pos) \
          or _JS_BLOCK_COMMENT_RE.match(raw, pos)

        # guard: a block comment with no end — the script cannot be followed
        if gap is None:
          return cls._collapse(raw)
        if pieces and pieces[-1] != " ":
          pieces.append(" ")
        pos = gap.end()
        continue

      # a literal stands as written; a slash opens one only where an operand is expected
      found = cls._match_script_literal(raw, pos, is_operand = is_operand)

      # guard: a quote that opens a literal with no end — the script cannot be followed
      if found is None and raw[pos] in _JS_QUOTES:
        return cls._collapse(raw)

      # after a literal an operator follows; a word says by itself whether an operand follows it, and any
      # other character does by whether it ends a value
      if found is not None:
        piece, is_operand = found.group(), False
      elif (word := _JS_WORD_RE.match(raw, pos)) is not None:
        piece, is_operand = word.group(), word.group() in _JS_PREFIX_WORDS
      else:
        piece, is_operand = raw[pos], raw[pos] not in _JS_VALUE_ENDS
      pieces.append(piece)
      pos += len(piece)
    return "".join(pieces).strip()

  @staticmethod
  def _match_script_literal(raw: str, pos: int, *, is_operand: bool) -> re.Match[str] | None:
    """
    Match the string, template or regular-expression literal of a script that opens at an offset.

    Args:
      raw: Source text of the script text.
      pos: Offset to match at.
      is_operand: Whether an operand is expected at the offset, so that a slash opens a literal there.

    Returns:
      The match of the whole literal, or None when no literal opens there or the literal has no end.
    """

    # a quote opens a string or a template literal; a slash a regular expression, where an operand may stand
    if raw[pos] in _JS_QUOTES:
      return _JS_STRING_RE.match(raw, pos)
    if raw[pos] == _JS_SLASH and is_operand:
      return _JS_REGEX_RE.match(raw, pos)
    return None

  @classmethod
  def _render_tag(cls, raw: str, name: str) -> str:
    """
    Render an open tag as its name followed by its normalised attributes.

    Args:
      raw: Source text of the tag.
      name: Lowercased tag name.

    Returns:
      The canonical text of the tag, without a self-closing slash and without template comments.
    """

    # the items between the tag name and the closing bracket, the self-closing slash left out
    head = _OPEN_TAG_RE.match(raw)
    tail = len(_SELF_CLOSE) if raw.endswith(_SELF_CLOSE) else len(_TAG_CLOSE)
    spans = TagReader.find_all_item_spans(raw, head.end() if head else 0, len(raw) - tail)

    # each item in its own form; a template comment between the attributes is left out like any comment
    items = ( cls._render_item(_TPL_COMMENT_RE.sub("", raw[start:end])) for start, end in spans )
    return f"<{' '.join([ name, *( item for item in items if item ) ])}>"

  @classmethod
  def _render_item(cls, item: str) -> str:
    """
    Render one item between the name and the end of an open tag.

    Args:
      item: Source text of an attribute, a bare attribute name or a lone template construct.

    Returns:
      The canonical text of the item.
    """

    # an attribute with a value: lowercased name, normalised quotes
    if (attr := _ATTR_RE.fullmatch(item)) is not None:
      return f"{attr.group(1).lower()}={cls._render_value(attr.group(2))}"

    # a bare attribute name is lowercased; a template construct takes its own form
    if _BARE_NAME_RE.fullmatch(item):
      return item.lower()
    return cls._render_template(item)

  @classmethod
  def _render_value(cls, value: str) -> str:
    """
    Render an attribute value with its template constructs normalised and double quotes where it can take them.

    Args:
      value: Source text of the value, quotes included.

    Returns:
      The value with each template expression and statement in its own form, in double quotes whether it was
      quoted or not, unless it is empty and unquoted or holds a double quote.
    """

    # a template expression or statement inside the value takes the form it has anywhere else, and ends where it
    # ends anywhere else: at its closing delimiter outside its string literals
    value = _TPL_SPAN_RE.sub(lambda found: cls._render_template(found.group()), value)

    # the value without the quotes it was written in, when it has them
    is_quoted = len(value) > 1 and value[0] in _QUOTES and value[-1] == value[0]
    inner = value[1:-1] if is_quoted else value

    # guard: a value that holds a double quote, and an unquoted value of nothing, keep their form
    if _DOUBLE_QUOTE in inner or not (is_quoted or inner):
      return value
    return f"{_DOUBLE_QUOTE}{inner}{_DOUBLE_QUOTE}"

  @classmethod
  def _render_template(cls, raw: str) -> str:
    """
    Render a template expression or statement without the whitespace outside its string literals.

    Args:
      raw: Source text of the construct.

    Returns:
      The canonical text, or the text as written when it is not one whole expression or statement.
    """

    # guard: not one whole expression or statement — nothing to normalise
    if (parts := _TPL_PARTS_RE.fullmatch(raw)) is None:
      return raw

    # string literals stand as written; whitespace between them is squeezed
    opener, body, closer = parts.groups()
    pieces: list[str] = []
    cur = 0
    for literal in _STRING_RE.finditer(body):
      pieces.extend(( _SPACE_RE.sub(cls._pick_gap, body[cur:literal.start()]), literal.group() ))
      cur = literal.end()
    pieces.append(_SPACE_RE.sub(cls._pick_gap, body[cur:]))
    return f"{opener}{''.join(pieces)}{closer}"

  @staticmethod
  def _pick_gap(gap: re.Match[str]) -> str:
    """
    Choose the text a whitespace run is squeezed into.

    Args:
      gap: Match of the whitespace run.

    Returns:
      One space between two word characters, an empty text elsewhere.
    """

    # one space survives only between two word characters, where it separates two words
    edges = gap.string[max(gap.start() - 1, 0):gap.start()] + gap.string[gap.end():gap.end() + 1]
    return " " if _WORD_PAIR_RE.fullmatch(edges) else ""


# ----------------------------------------------------------------------------------------
class CommentReader:
  """
  Reader of the comment lines of a text.

  Maps 1-based line numbers to the content of comment lines, with comment fences and decoration removed.
  """

  def __init__(self, text: str) -> None:
    """
    Prepare to read comment lines from a text.

    Args:
      text: Text the comments are read from.
    """

    # the text the comments are read from
    self._text: str = text

    # opt: the offsets every line starts and ends at are computed once — the text is fixed at construction
    self._starts: list[int] = [ 0, *( newline.end() for newline in _NEWLINE_RE.finditer(text) ) ]
    self._ends: list[int] = [ *( newline.start() for newline in _NEWLINE_RE.finditer(text) ), len(text) ]

  def line_of(self, offset: int) -> int:
    """
    Return the line an offset sits on.

    Args:
      offset: Offset of a character of the text.

    Returns:
      The 1-based line number.
    """

    return bisect.bisect_right(self._starts, offset)

  def read_all_lines(self, spans: list[tuple[int, int]]) -> dict[int, str]:
    """
    Read the comment lines that a set of comments gives, judged line by line.

    Guarantees:
      - A source line is a comment line when everything on it, whitespace aside, lies inside the given comments;
        a line that holds anything else gives no line, while the other lines of the same comment still do.
      - Every source line a comment spans is counted, a line that holds only a fence included, with an empty
        content.
      - Several comments alone on one line give one comment line: their non-empty contents joined by one space.

    Args:
      spans: Start and end offsets of the comments, none overlapping another.

    Returns:
      The content of each comment line by its 1-based line number.
    """

    # Contract:
    # A source line is a comment line when everything on it, whitespace aside, lies inside the given
    # comments; a line that holds anything else gives no line, while the other lines of the same comment
    # still do. Every source line a comment spans is counted, a line that holds only a fence included,
    # with an empty content. Several comments alone on one line give one comment line: their non-empty
    # contents joined by one space.

    # Domain(htmltool.marker-grammar):
    # # What a comment line is in markup
    # A comment line is a source line that holds comments and nothing else: everything on it, whitespace
    # aside, lies inside comment constructs. So each line is judged by itself. A comment written on one
    # line gives one line; a comment over several lines gives one comment line per source line it spans,
    # the first and the last included even when they hold nothing but a fence, and a blank line inside
    # the comment is an empty comment line. When the first or the last line of a comment over several
    # lines also holds markup, only that line is no comment line, and the other lines of the comment still
    # are. Two comments that stand alone on one line give one comment line, whose content is their
    # contents joined by one space. The fences are those of a markup comment, of a template comment
    # together with a whitespace-control mark glued to them, and of a style comment, whose opening fence
    # may carry a second asterisk.

    # the content each comment gives to each line it spans, and the line with its comments blanked out, so the
    # offsets of a later comment on the same line still hold
    pieces: dict[int, list[str]] = {}
    rests: dict[int, str] = {}
    for start, end in spans:
      for line, content in enumerate(self._split_contents(start, end), self.line_of(start)):
        shift = self._starts[line - 1]
        low = max(start, shift) - shift
        high = min(end, self._ends[line - 1]) - shift
        rest = rests.get(line, self._text[shift:self._ends[line - 1]])
        rests[line] = rest[:low] + " " * (high - low) + rest[high:]
        pieces.setdefault(line, []).append(content)

    # a line with nothing outside its comments is a comment line
    return { line: " ".join(filter(None, found)) for line, found in pieces.items() if not rests[line].strip() }

  def read_lines(self, start: int, end: int) -> dict[int, str]:
    """
    Read the lines of one comment.

    Guarantees:
      - A comment that shares its first or its last line with anything but whitespace yields no line at all.
      - Each returned content carries no comment fence, no trailing whitespace and none of the comment's layout:
        one space after the opening fence, the indentation shared by the inner lines and, in a style comment whose
        inner lines all open with one, the leading asterisk are removed; the rest is verbatim.
      - In a comment over several lines, a first line with nothing after the opening fence and a last line with
        nothing before the closing fence yield no line.

    Args:
      start: Offset of the comment's first character.
      end: Offset right after the comment's last character.

    Returns:
      The content of each comment line by its 1-based line number, empty when the comment yields no line.
    """

    # Contract:
    # A comment that shares its first or its last line with anything but whitespace yields no line at all.
    # Each returned content carries no comment fence, no trailing whitespace and none of the comment's layout:
    # one space after the opening fence, the indentation shared by the inner lines and, in a style comment
    # whose inner lines all open with one, the leading asterisk are removed; the rest is verbatim.
    # In a comment over several lines, a first line with nothing after the opening fence and a last line
    # with nothing before the closing fence yield no line.

    # Domain(htmltool.marker-grammar):
    # # When a comment stands on lines of its own
    # A comment stands on lines of its own when nothing but whitespace comes before its opening fence on
    # its first line and nothing but whitespace after its closing fence on its last line. Such a comment
    # is a construct of the layout in its own right: it takes a place among the constructs around it. Its
    # text begins on the first of its lines that holds more than a fence and ends on the last such line,
    # so a first line with nothing after the opening fence and a last line with nothing before the closing
    # fence are no part of the text. A comment that shares its first or its last line with markup has no
    # lines of its own at all.

    # where the line the comment begins on starts, and where the line it ends on stops
    first = self.line_of(start)
    line_end = self._ends[self.line_of(end) - 1]

    # guard: a comment sharing a line with markup describes nothing by itself
    if self._text[self._starts[first - 1]:start].strip() or self._text[end:line_end].strip():
      return {}

    # guard: a span that opens with no comment fence holds no comment
    if not (contents := self._split_contents(start, end)):
      return {}

    # a comment on one line is one comment line; over several lines a first and a last line that hold only a
    # fence are no lines of its text
    lines = dict(enumerate(contents, first))
    if len(contents) > 1 and not contents[0]:
      del lines[first]
    if len(contents) > 1 and not contents[-1]:
      del lines[first + len(contents) - 1]
    return lines

  def read_loose_lines(self) -> dict[int, str]:
    """
    Read the comment lines of the text, found without regard to its structure.

    Guarantees:
      - No comment is hidden by what stands before it: a comment that lies inside another reading of a comment
        still gives its lines, and where two readings give one line the innermost one is returned.
      - An opening fence with no closing fence gives its own line only, never the lines after it.

    Returns:
      The content of each comment line by its 1-based line number.
    """

    # Contract:
    # No comment is hidden by what stands before it: a comment that lies inside another reading of a
    # comment still gives its lines, and where two readings give one line the innermost one is returned.
    # An opening fence with no closing fence gives its own line only, never the lines after it.

    # Domain(htmltool.marker-grammar):
    # # How comments are found in a file that cannot be parsed
    # A file that cannot be parsed, or is not valid text, is read without context: every opening fence of
    # the three kinds of comment is taken as a possible comment that lasts to the first closing fence of
    # its kind. Such a reading cannot tell a real fence from one inside a string or an attribute value, so
    # it must never lose a comment to a false one: a possible comment that begins inside another one is
    # read as well, and a line both of them cover takes the content the inner one gives it. An opening
    # fence with no closing fence after it is no comment that runs to the end of the file: only its own
    # line, from the fence on, is read as a comment. The reading may therefore name more comment lines
    # than the file really holds, and never fewer.

    # each layer of possible comments is read by itself, the outer ones first, so an inner one has the last word
    lines: dict[int, str] = {}
    for layer in self._find_loose_layers():
      lines.update(self.read_all_lines(layer))
    return lines

  def find_all_loose_spans(self) -> list[tuple[int, int]]:
    """
    Find the comments of the text without regard to its structure.

    Returns:
      The start and end offsets of every possible comment, the layers one after another with the outermost first
      and each layer in file order, so a comment that begins inside another comes after it; spans may overlap
      or nest. An opening fence with no closing fence gives a span that ends with its line.
    """

    # the layers one after another, so a comment that begins inside another comes after it
    return [ span for layer in self._find_loose_layers() for span in layer ]

  def _find_loose_layers(self) -> list[list[tuple[int, int]]]:
    """
    Find every possible comment of the text, sorted into layers of comments that do not overlap.

    Returns:
      The layers, outermost first, each a list of start and end offsets in file order; a comment that begins
      inside one of an earlier layer stands in a later layer.
    """

    # every opening fence is a possible comment: up to its first closing fence, or to the end of its line
    spans: list[tuple[int, int]] = []
    for opener in _LOOSE_OPEN_RE.finditer(self._text):
      # a markup comment closed right after its opening fence is complete as it stands
      if (abrupt := _HTML_ABRUPT_RE.match(self._text, opener.start())) is not None:
        spans.append(abrupt.span())
        continue

      # any other one lasts to the first closing fence of its kind
      closer = _LOOSE_CLOSERS[opener.group()]
      found = self._text.find(closer, opener.end())
      line_end = self._ends[self.line_of(opener.start()) - 1]
      spans.append(( opener.start(), found + len(closer) if found >= 0 else line_end ))

    # a layer takes, in file order, each comment that begins after the previous one it took has ended; the
    # rest go to the next layer
    layers: list[list[tuple[int, int]]] = []
    while spans:
      layer: list[tuple[int, int]] = []
      inner: list[tuple[int, int]] = []
      for span in spans:
        ( layer if not layer or span[0] >= layer[-1][1] else inner ).append(span)
      layers.append(layer)
      spans = inner
    return layers

  def _split_contents(self, start: int, end: int) -> list[str]:
    """
    Split one comment into the content of each source line it spans.

    Args:
      start: Offset of the comment's first character.
      end: Offset right after the comment's last character.

    Returns:
      One content per source line, fences and decoration removed, in file order; empty when the span opens with
      no comment fence.
    """

    # Domain(htmltool.marker-grammar):
    # # What the content of a comment line is
    # The content of a comment line is its text without the decoration of the comment. The opening and the
    # closing fence are removed, a whitespace-control mark glued to a template fence and the second
    # asterisk of a style comment that opens with two included. The first line loses at most one space
    # after the opening fence. Trailing whitespace is always dropped, a line that held only a fence is
    # empty, and everything else stays as written, a second-level mark the author wrote on purpose
    # included.

    # the text of the span, fences included
    raw = self._text[start:end]

    # guard: a span that opens with no comment fence holds no comment
    if (opener := _FENCE_OPEN_RE.match(raw)) is None:
      return []

    # the text between the fences, line by line; an unterminated comment has no closing fence to drop
    parts = _NEWLINE_RE.split(_FENCE_CLOSE_RES[raw[:2]].sub("", raw[opener.end():]))
    is_starred = raw.startswith(_CSS_COMMENT_OPEN)
    return [ parts[0].removeprefix(" ").rstrip(), *self._strip_layout(parts[1:], is_starred = is_starred) ]

  @staticmethod
  def _strip_layout(parts: list[str], *, is_starred: bool) -> list[str]:
    """
    Strip the layout from the lines of a comment that follow its first line.

    Args:
      parts: Source text of each line after the first, the closing fence already removed.
      is_starred: Whether the comment is of the kind whose lines may each open with an asterisk.

    Returns:
      The content of each line, without its layout and without trailing whitespace.
    """

    # Domain(htmltool.marker-grammar):
    # # What is layout inside a comment over several lines
    # The lines of a comment after its first one carry layout that is no part of their content. In a style
    # comment whose lines all open with an asterisk, blank lines aside, the asterisk is decoration: each
    # line loses its indentation, the asterisk and at most one space after it. When even one line opens
    # with something else, an asterisk is content, such as the mark of a list item, and stays. Lines
    # without that decoration lose the indentation they all share, blank lines aside, and a line indented
    # deeper keeps the difference.

    # the lines that hold text decide what is layout
    solid = [ part for part in parts if part.strip() ]

    # every such line opens with an asterisk: it goes with the indentation before it and one space after it
    if is_starred and solid and all(part.lstrip().startswith(_STAR) for part in solid):
      return [ _STAR_RE.sub("", part, count = 1).rstrip() for part in parts ]

    # otherwise the shared indentation goes, and a blank line is left empty
    indent = len(os.path.commonprefix([ part[:len(part) - len(part.lstrip())] for part in solid ]))
    return [ part[indent:].rstrip() for part in parts ]


# ----------------------------------------------------------------------------------------
class MarkupOutline:
  """
  Outline of the constructs of a tokenized source file.

  Places each comment in the structure of the file, so the construct it describes, the text of that construct and the
  named blocks around the comment can be told.
  """

  def __init__(self, text: str, tokens: list[Token]) -> None:
    """
    Build the outline of a tokenized text.

    Args:
      text: Text the tokens were read from.
      tokens: Tokens of the text, in file order.

    Raises:
      MarkupParseError: If template blocks or style braces do not balance.
    """

    # the text and its tokens, in file order
    self._text: str = text
    self._tokens: list[Token] = tokens

    # the tree under construction: its root, the nodes still open, and the style item not yet closed
    self._root: Node = Node(NodeKind.ROOT, 0, len(tokens) - 1)
    self._stack: list[Node] = [ self._root ]
    self._pending: Node | None = None

    # how many style braces are open
    self._depth: int = 0

    # where each comment token sits: the node holding it and the position its next sibling takes
    self._anchors: dict[int, tuple[Node, int]] = {}

    # the elements that ended with no close tag of their own, and the close tags that closed nothing
    self._unclosed: list[Node] = []
    self._strays: list[int] = []

    # the canonical form of each token, absent for a token that has none
    self._forms: list[str | None] = []

    # the statement names that open a block: those the template language defines as blocks, and any other
    # whose end statement the file holds somewhere
    self._block_names: frozenset[str] = _KNOWN_BLOCKS | frozenset(
      token.name.removeprefix(_END_PREFIX) for token in tokens
      if token.kind is TokenKind.STATEMENT and self._is_end(token.name)
    )

    # what each kind of token does to the tree; text does nothing
    self._handlers: dict[TokenKind, Callable[[int, Token], None]] = {
      TokenKind.COMMENT: self._on_comment,
      TokenKind.SCRIPT: self._on_script,
      TokenKind.DECLARATION: self._on_leaf,
      TokenKind.OPEN_TAG: self._on_open_tag,
      TokenKind.CLOSE_TAG: self._on_close_tag,
      TokenKind.STATEMENT: self._on_statement,
      TokenKind.EXPRESSION: self._on_expression,
      TokenKind.CSS_TEXT: self._on_css_text,
      TokenKind.CSS_END: self._on_css_end,
      TokenKind.CSS_OPEN: self._on_css_open,
      TokenKind.CSS_CLOSE: self._on_css_close,
    }

    # the tree is built once; a file whose template blocks or style braces do not balance has none
    self._build()

  @property
  def root(self) -> Node:
    """
    Node that stands for the whole file and holds every construct of it.
    """

    return self._root

  @property
  def unclosed_elements(self) -> list[Node]:
    """
    Elements that can hold content and ended with no close tag of their own, in the order they ended.
    """

    return self._unclosed

  @property
  def stray_closers(self) -> list[int]:
    """
    Indexes of the close tags that closed no open element, in file order.
    """

    return self._strays

  def canonical_of(self, comment: int) -> str:
    """
    Return the canonical form of the construct a comment describes.

    Guarantees:
      - The form covers the owner of the comment and nothing outside it, and holds no comment text, except the
        comments of a script whose string or template literal or block comment has no end.

    Args:
      comment: Index of a comment token.

    Returns:
      The canonical forms of the owner's tokens in file order, joined by a separator character.
    """

    # Contract:
    # The form covers the owner of the comment and nothing outside it, and holds no comment text, except
    # the comments of a script whose string or template literal or block comment has no end.

    # the forms of the owner's tokens, in file order
    owner = self._find_owner(comment)
    return _CANON_SEP.join(form for form in self._forms[owner.start:owner.end + 1] if form is not None)

  def symbol_of(self, comment: int) -> str | None:
    """
    Return the symbol of the named template blocks around a comment.

    Guarantees:
      - The symbol names every named template block and macro around the comment, outermost first, joined with dots,
        and is None when none holds it.
      - The construct that follows the comment is never part of the symbol.

    Args:
      comment: Index of a comment token.

    Returns:
      The dotted symbol, or None when no named block holds the comment.
    """

    # Contract:
    # The symbol names every named template block and macro around the comment, outermost first, joined
    # with dots, and is None when none holds it. The construct that follows the comment is never part of it.

    # the names of the enclosing named blocks, innermost first
    labels = [ node.label for node in self._list_named(self._anchors[comment][0]) ]
    return ".".join(reversed(labels)) or None

  @staticmethod
  def _is_end(name: str) -> bool:
    """
    Tell whether a statement name ends a template block.

    Args:
      name: Name of a template statement.

    Returns:
      True for a name made of the end prefix and a block name.
    """

    return name.startswith(_END_PREFIX) and name != _END_PREFIX

  @staticmethod
  def _list_scopes(node: Node) -> Iterator[Node]:
    """
    List a node and every node around it.

    Args:
      node: Node to start from.

    Yields:
      The node, then each node that holds the previous one, up to the root.
    """

    # the node itself, then every node around it up to the root
    scope: Node | None = node
    while scope is not None:
      yield scope
      scope = scope.parent

  @classmethod
  def _list_named(cls, node: Node) -> Iterator[Node]:
    """
    List the named template blocks and macros that hold a node, the node itself included.

    Args:
      node: Node to start from.

    Yields:
      Each named block and macro from the innermost one outwards.
    """

    # a block or a macro that carries a name, from the node outwards
    for scope in cls._list_scopes(node):
      if scope.kind is NodeKind.BLOCK and scope.name in _NAMED_BLOCKS and scope.label:
        yield scope

  def _find_owner(self, comment: int) -> Node:
    """
    Find the construct a comment describes.

    Args:
      comment: Index of a comment token.

    Returns:
      The innermost named template block or macro around the comment, else the construct that follows it, else
      the construct that holds it.
    """

    # Domain(htmltool.marker-grammar):
    # # Which markup a comment block describes
    # A comment block written anywhere inside a named template block or a template macro describes that
    # whole construct, the innermost one when they nest: a named block and a macro are the functions of a
    # template, and the name the block is known by is the name of the same construct. Outside every named
    # block and macro a comment describes what follows it, so the block belongs to the next construct at
    # the same level of nesting: the next element, template block, template statement or expression,
    # script, declaration, style rule or style declaration. When nothing follows at that level, the block
    # describes the construct that holds it, and at the top level of the file, the whole file. Text is never
    # described by itself, and a block spanning several comments is placed by its last one.

    # inside a named block or a macro the innermost such construct owns the comment
    parent, position = self._anchors[comment]
    if (named := next(self._list_named(parent), None)) is not None:
      return named

    # otherwise the construct right after the comment, else the one holding it
    return parent.children[position] if position < len(parent.children) else parent

  def _build(self) -> None:
    """
    Build the tree and the canonical form of every token.

    Raises:
      MarkupParseError: If a template block or a style brace is never closed, or an end statement or a closing brace
        matches nothing.
    """

    # Domain(htmltool.marker-grammar):
    # # How markup nests
    # An open tag starts an element that lasts to its close tag; a void element and a self-closed tag hold
    # nothing. A close tag ends the nearest open element of its name together with the elements opened
    # inside it; a close tag with no such element is ignored, so omitted and stray end tags never make a
    # file unreadable. A statement the template language defines as a block always opens one and needs
    # its end statement: a named block, a macro, a loop, a condition, a call, a filter, a scope, an
    # escaping switch, an opaque block and a translation. A statement the language does not know opens a
    # block only when the file holds its end statement somewhere, and stands alone otherwise. An
    # assignment statement opens a block only when it assigns nothing inline. The end statement
    # ends its block and every element left open inside it, and a close tag never reaches an element across
    # the boundary of an open block. A block ended by the wrong statement, ended twice or never ended makes
    # the file unparsable, and so do style braces that do not balance. In a style sheet an item starts at
    # its first text, ends at a semicolon as a declaration, or becomes a rule at an opening brace and lasts
    # to the matching closing one. Text and comments are not constructs.

    # each token gets its canonical form, then shapes the tree
    selectors = self._find_selector_texts()
    for idx, token in enumerate(self._tokens):
      is_verbatim = any(node.name in _VERBATIM_TAGS for node in self._stack if node.kind is NodeKind.ELEMENT)
      self._forms.append(CanonicalForm.render(token, self._text[token.start:token.end], is_verbatim = is_verbatim,
                                              is_selector = idx in selectors))
      if (handler := self._handlers.get(token.kind)) is not None:
        handler(idx, token)

    # a style item still pending at the end of the file ends at the last token
    last = len(self._tokens) - 1
    self._close_item(last)

    # guard: a template block still open at the end of the file
    if (block := next(( node for node in self._stack if node.kind is NodeKind.BLOCK ), None)) is not None:
      raise MarkupParseError("a template block is never closed", offset = self._tokens[block.start].start)

    # guard: a style brace still open at the end of the file
    if self._depth:
      rule = next(( node for node in reversed(self._stack) if node.kind is NodeKind.RULE ), None)
      raise MarkupParseError("a style brace is never closed",
                             offset = self._tokens[rule.start].start if rule is not None else None)

    # whatever else is still open lasts to the end of the file; an element among it was never closed
    for node in self._stack:
      node.end = last
      if node.kind is NodeKind.ELEMENT:
        self._unclosed.append(node)

  def _find_selector_texts(self) -> set[int]:
    """
    Find the style texts that stand in the selector of a rule.

    Returns:
      The indexes of the style texts that belong to the selector of a rule.
    """

    # walking back from the end, a style text is a selector when the first construct after it that ends a style
    # item is an opening brace; comments and template constructs end nothing
    selectors: set[int] = set()
    is_before_open = False
    for idx in range(len(self._tokens) - 1, -1, -1):
      kind = self._tokens[idx].kind
      if kind is TokenKind.CSS_OPEN:
        is_before_open = True
      elif kind is TokenKind.CSS_TEXT and is_before_open:
        selectors.add(idx)
      elif kind in _ITEM_ENDS:
        is_before_open = False
    return selectors

  def _add_node(self, kind: NodeKind, idx: int, *, name: str = "", label: str = "") -> Node:
    """
    Add a construct to the innermost one still open.

    Args:
      kind: What the construct is.
      idx: Index of its first token.
      name: Tag name or statement name of the construct.
      label: Name a template block gives to the construct it holds.

    Returns:
      The new node.
    """

    # a new construct belongs to the innermost one still open
    node = Node(kind, idx, idx, name = name, label = label, parent = self._stack[-1])
    self._stack[-1].children.append(node)
    return node

  def _find_open(self, kind: NodeKind, name: str) -> Node | None:
    """
    Find the nearest open construct of a kind and a name, never passing an open template block.

    Args:
      kind: Kind of construct to look for.
      name: Name of the construct to look for.

    Returns:
      The node, or None when none is reachable.
    """

    # the nearest open node of that kind and name; the search never passes an open template block
    for node in reversed(self._stack):
      if node.kind is kind and node.name == name:
        return node
      if node.kind is NodeKind.BLOCK:
        return None
    return None

  def _pop_through(self, node: Node, idx: int) -> None:
    """
    Close a construct and everything opened inside it.

    Args:
      node: Open construct to close.
      idx: Index of the token that closes it.
    """

    # a style item left open inside what is being closed ends just before the closer
    cut = self._stack.index(node)
    if self._pending is not None and self._pending.parent in self._stack[cut:]:
      self._close_item(idx - 1)

    # everything opened inside the node ends just before the closer, the node itself at the closer; an
    # element among what ends this way never met a close tag of its own
    for inner in self._stack[cut + 1:]:
      inner.end = idx - 1
      if inner.kind is NodeKind.ELEMENT:
        self._unclosed.append(inner)
    node.end = idx
    del self._stack[cut:]

  def _close_item(self, last: int) -> None:
    """
    End the open style item, if there is one.

    Args:
      last: Index of the item's last token.
    """

    # the open style item, when there is one, ends at the given token
    if self._pending is not None:
      self._pending.end = last
      self._pending = None

  def _extend_item(self, idx: int) -> None:
    """
    Start a style item at a token, or extend the open one to it.

    Args:
      idx: Index of the token.
    """

    # the first text at a level starts a style item; later tokens extend it
    if self._pending is None:
      self._pending = self._add_node(NodeKind.LEAF, idx)
    self._pending.end = idx

  def _on_comment(self, idx: int, _token: Token) -> None:
    """
    Record where a comment sits in the structure.

    Args:
      idx: Index of the token.
      _token: The token, not needed.
    """

    self._anchors[idx] = ( self._stack[-1], len(self._stack[-1].children) )

  def _on_leaf(self, idx: int, _token: Token) -> None:
    """
    Add a token as a construct that holds nothing.

    Args:
      idx: Index of the token.
      _token: The token, not needed.
    """

    self._add_node(NodeKind.LEAF, idx)

  def _on_script(self, idx: int, _token: Token) -> None:
    """
    Add a script chunk as a construct, unless it holds nothing but whitespace and comments.

    Args:
      idx: Index of the token.
      _token: The token, not needed.
    """

    # a script chunk of nothing but whitespace and comments is no construct
    if self._forms[idx] is not None:
      self._add_node(NodeKind.LEAF, idx)

  def _on_open_tag(self, idx: int, token: Token) -> None:
    """
    Add the element an open tag starts.

    Args:
      idx: Index of the token.
      token: The open tag.
    """

    # an element that can hold content stays open until its close tag
    node = self._add_node(NodeKind.ELEMENT, idx, name = token.name)
    if not token.is_leaf:
      self._stack.append(node)

  def _on_close_tag(self, idx: int, token: Token) -> None:
    """
    Close the element a close tag names, if there is one.

    Args:
      idx: Index of the token.
      token: The close tag.
    """

    # a close tag with no open element of its name changes nothing in the tree and is only remembered
    if (element := self._find_open(NodeKind.ELEMENT, token.name)) is not None:
      self._pop_through(element, idx)
    else:
      self._strays.append(idx)

  def _on_statement(self, idx: int, token: Token) -> None:
    """
    Open, close or add the construct a template statement stands for.

    Args:
      idx: Index of the token.
      token: The statement.

    Raises:
      MarkupParseError: If an end statement ends no open block.
    """

    # an end statement closes the innermost open block, which must be its own
    if self._is_end(token.name):
      # guard: an end statement whose block is not the innermost open one
      if (block := self._find_open(NodeKind.BLOCK, token.name.removeprefix(_END_PREFIX))) is None:
        raise MarkupParseError(f"`{token.name}` at offset {token.start} ends no open block", offset = token.start)
      self._pop_through(block, idx)
      return

    # a block statement opens a scope; an assignment with an inline value is not one
    raw = self._text[token.start:token.end]
    if token.name in self._block_names and not (token.name == _STMT_SET and _ASSIGN_SIGN in _STRING_RE.sub("", raw)):
      label = _STMT_LABEL_RE.match(raw) if token.name in _NAMED_BLOCKS else None
      self._stack.append(self._add_node(NodeKind.BLOCK, idx, name = token.name,
                                        label = label.group(1) if label else ""))
      return

    # any other statement is a construct of its own, or part of the style item it is written in
    if token.is_css and self._pending is not None:
      self._pending.end = idx
      return
    self._add_node(NodeKind.LEAF, idx)

  def _on_expression(self, idx: int, token: Token) -> None:
    """
    Add a template expression as a construct, or as part of the style item it is written in.

    Args:
      idx: Index of the token.
      token: The expression.
    """

    # in a style sheet an expression is part of an item; in markup it is a construct of its own
    if token.is_css:
      self._extend_item(idx)
      return
    self._add_node(NodeKind.LEAF, idx)

  def _on_css_text(self, idx: int, _token: Token) -> None:
    """
    Start or extend a style item with a text, unless the text is only whitespace.

    Args:
      idx: Index of the token.
      _token: The token, not needed.
    """

    # whitespace between items starts nothing
    if self._forms[idx] is not None:
      self._extend_item(idx)

  def _on_css_end(self, idx: int, _token: Token) -> None:
    """
    End the open style item at a semicolon.

    Args:
      idx: Index of the token.
      _token: The token, not needed.
    """

    self._close_item(idx)

  def _on_css_open(self, idx: int, _token: Token) -> None:
    """
    Turn the open style item into a rule that lasts to the matching closing brace.

    Args:
      idx: Index of the token.
      _token: The token, not needed.
    """

    # the item the brace follows becomes a rule and stays open until the matching brace
    rule = self._pending if self._pending is not None else self._add_node(NodeKind.LEAF, idx)
    rule.kind = NodeKind.RULE
    rule.end = idx
    self._pending = None
    self._stack.append(rule)
    self._depth += 1

  def _on_css_close(self, idx: int, token: Token) -> None:
    """
    Close the innermost open style rule at a closing brace.

    Args:
      idx: Index of the token.
      token: The closing brace.

    Raises:
      MarkupParseError: If the brace closes nothing.
    """

    # a declaration with no semicolon ends before the brace
    self._close_item(idx - 1)
    self._depth -= 1

    # guard: a closing brace with no opening one
    if self._depth < 0:
      raise MarkupParseError(f"style brace at offset {token.start} closes nothing", offset = token.start)

    # the brace closes the innermost open rule, never one across an open template block
    if (rule := self._find_open(NodeKind.RULE, "")) is not None:
      self._pop_through(rule, idx)


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class TagItem:
  """
  Item written between the name and the end of an open tag, located by character offsets.

  Attributes:
    start: Offset of its first character.
    end: Offset right after its last character.
    name: Lowercased attribute name, empty for a lone template construct and any other item whose name is not plain.
    value: Attribute value without its quotes, None for a bare name and for an item with an empty name.
    value_start: Offset of the first character of the value, zero when there is no value.
  """

  # Offset of its first character, and the offset right after its last one
  start: int
  end: int

  # Lowercased attribute name, empty for a lone template construct and any other item whose name is not plain
  name: str = ""

  # Attribute value without its quotes, absent for a bare name and for an item with an empty name
  value: str | None = None

  # Offset of the first character of the value
  value_start: int = 0


# ----------------------------------------------------------------------------------------
class TagReader:
  """
  Reader of the attributes of an open tag.

  Splits an open tag into the items written after its name, each with its place in the file.
  """

  @staticmethod
  def parse_items(text: str, tag: Token) -> list[TagItem]:
    """
    Split an open tag into the items written after its name.

    Args:
      text: Text the tag was read from.
      tag: Open tag to split.

    Returns:
      The attributes, bare names and lone template constructs of the tag, in file order.
    """

    # the span between the tag name and the closing bracket, the self-closing slash left out
    raw = text[tag.start:tag.end]
    head = _OPEN_TAG_RE.match(raw)
    tail = len(_SELF_CLOSE) if raw.endswith(_SELF_CLOSE) else len(_TAG_CLOSE)

    # each item is an attribute with a value, a bare name, or a template construct standing alone
    items: list[TagItem] = []
    for low, high in TagReader.find_all_item_spans(raw, head.end() if head else 0, len(raw) - tail):
      start = tag.start + low
      end = tag.start + high

      # an attribute with a value: the quotes, when it has them, are not part of the value
      if (attr := _ATTR_RE.fullmatch(raw[low:high])) is not None:
        value = attr.group(2)
        quoted = int(len(value) > 1 and value[0] in _QUOTES and value[-1] == value[0])
        items.append(TagItem(start, end, name = attr.group(1).lower(),
                             value = value[quoted:len(value) - quoted],
                             value_start = start + attr.start(2) + quoted))
        continue

      # a bare name is an attribute with no value; anything else is a template construct
      is_bare = _BARE_NAME_RE.fullmatch(raw[low:high]) is not None
      items.append(TagItem(start, end, name = raw[low:high].lower() if is_bare else ""))
    return items

  @staticmethod
  def is_value_quote(text: str, pos: int, floor: int) -> bool:
    """
    Tell whether a quote inside an open tag opens a quoted attribute value.

    Args:
      text: Text the tag stands in.
      pos: Offset of the quote.
      floor: Offset the tag's items begin at, before which nothing is looked at.

    Returns:
      True when the quote follows an equals sign, whitespace aside; False for a quote that is a plain character
      of a name or of an unquoted value.
    """

    return text[floor:pos].rstrip().endswith(_ASSIGN_SIGN)

  @staticmethod
  def find_all_item_spans(raw: str, start: int, end: int) -> list[tuple[int, int]]:
    """
    Find the items written between the name and the end of an open tag.

    Guarantees:
      - Items are separated by whitespace that stands outside template constructs and quoted values; a quote opens
        a quoted value only right after an equals sign, so a quote inside an unquoted value splits nothing.
      - Whitespace on either side of the equals sign of an attribute separates nothing: the name, the sign and
        the value are one item.

    Args:
      raw: Text that holds the tag.
      start: Offset the items begin at, right after the tag name.
      end: Offset the items end at, before the closing bracket.

    Returns:
      The start and end offsets of each item, in file order.
    """

    # Contract:
    # Items are separated by whitespace that stands outside template constructs and quoted values; a quote
    # opens a quoted value only right after an equals sign, so a quote inside an unquoted value splits
    # nothing. Whitespace on either side of the equals sign of an attribute separates nothing: the name,
    # the sign and the value are one item.

    # walk the span: whitespace separates items, and an item runs to the next whitespace outside its atomic parts
    spans: list[tuple[int, int]] = []
    pos = start
    while pos < end:
      # whitespace between items
      if raw[pos].isspace():
        pos += 1
        continue

      # one item: a template construct and a quoted value are taken whole, anything else character by character;
      # the first equals sign after the start of the item assigns its value
      low = pos
      assign_end = None
      while pos < end:
        # whitespace before the equals sign, or between the sign and the value, stays inside the item
        if raw[pos].isspace():
          after = end - len(raw[pos:end].lstrip())
          is_before = assign_end is None and after < end and raw[after] == _ASSIGN_SIGN
          if not (is_before or (pos == assign_end and after < end)):
            break
          pos = after
          continue

        # the sign that assigns the value
        if raw[pos] == _ASSIGN_SIGN and assign_end is None and pos > low:
          assign_end = pos + 1

        # a quoted value and a template construct are taken whole
        is_value = raw[pos] in _QUOTES and TagReader.is_value_quote(raw, pos, start)
        whole = _TAG_QUOTED_RES[raw[pos]].match(raw, pos, end) if is_value else _TAG_TPL_RE.match(raw, pos, end)
        pos = whole.end() if whole is not None else pos + 1
      spans.append(( low, pos ))
    return spans


# ----------------------------------------------------------------------------------------
class MarkupSource:
  """
  Text of a markup, template or style-sheet file with its lines, its tokens and its outline.

  Answers where an offset sits in the lines of the file and which token covers it. A file that cannot be parsed
  keeps its lines and its comments and carries the error instead of an outline.

  Attributes:
    is_css: Whether the file is a standalone style sheet rather than markup.
    lines: Lines of the file without their terminators.
    root: Node that stands for the whole file, None when the file cannot be parsed.
    error: Error that stopped the parsing, None for a file that parses.
    unclosed_elements: Elements that ended with no close tag of their own.
    stray_closers: Indexes of the close tags that closed no open element.
    comments: Reader of the comment lines of the file.
  """

  def __init__(self, text: str, *, is_css: bool = False) -> None:
    """
    Read a text into its lines, its tokens and its outline.

    Args:
      text: Text of the file.
      is_css: Whether the file is a standalone style sheet rather than markup.
    """

    # the text of the file, read-only because the line starts below are computed from it once,
    # and whether it is a standalone style sheet
    self._text: str = text
    self.is_css: bool = is_css

    # the lines without their terminators; the empty piece after the last terminator is no line
    self.lines: list[str] = _NEWLINE_RE.split(text)
    if not self.lines[-1]:
      self.lines.pop()

    # opt: the offset every line starts at is computed once — the text is fixed at construction
    self._starts: list[int] = [ 0, *( newline.end() for newline in _NEWLINE_RE.finditer(text) ) ]

    # the comment lines are read from the same text
    self.comments: CommentReader = CommentReader(text)

    # the tokens, read-only because the lookup order below is computed from them once, the outline, absent
    # when the file does not parse, and the error that says why
    self._tokens: tuple[Token, ...] = ()
    self.root: Node | None = None
    self.error: MarkupParseError | None = None

    # the elements that ended with no close tag of their own, and the close tags that closed nothing
    self.unclosed_elements: list[Node] = []
    self.stray_closers: list[int] = []
    try:
      tokens = MarkupTokenizer(text, is_css = is_css).parse_tokens()
      self._tokens = tuple(tokens)
      outline = MarkupOutline(text, tokens)
      self.root = outline.root
      self.unclosed_elements = outline.unclosed_elements
      self.stray_closers = outline.stray_closers
    # a file that does not parse keeps whatever was read before the failure
    except MarkupParseError as error:
      self.error = error

    # opt: the tokens ordered by their start offset are computed once — the token tuple is fixed at construction
    self._order: list[int] = sorted(range(len(self._tokens)), key = lambda idx: self._tokens[idx].start)
    self._token_starts: list[int] = [ self._tokens[idx].start for idx in self._order ]

  @property
  def text(self) -> str:
    """
    Text of the file, fixed for the lifetime of the source.
    """

    return self._text

  @property
  def tokens(self) -> tuple[Token, ...]:
    """
    Tokens of the file in file order, each template comment of an open tag right before the tag, empty when the text
    cannot be split, fixed for the lifetime of the source.
    """

    return self._tokens

  @property
  def comment_spans(self) -> list[tuple[int, int]]:
    """
    Start and end offsets of every comment of the file.

    For a parsed file these are the comment tokens in file order, none inside another. A file whose text cannot
    be split gives every possible comment a reading without context finds.

    Notes:
      - In that case a comment that begins inside another is listed after it, so a reader that lets later spans
        win gives the inner reading the last word.
    """

    # guard: no tokens — the comments are found without regard to the structure
    if not self.tokens:
      return self.comments.find_all_loose_spans()
    return [ ( token.start, token.end ) for token in self.tokens if token.kind is TokenKind.COMMENT ]

  def line_of(self, offset: int) -> int:
    """
    Return the line an offset sits on.

    Args:
      offset: Offset of a character of the text.

    Returns:
      The 1-based line number.
    """

    return bisect.bisect_right(self._starts, offset)

  def column_of(self, offset: int) -> int:
    """
    Return the column an offset sits in.

    Args:
      offset: Offset of a character of the text.

    Returns:
      The 0-based count of characters between the start of the line and the offset.
    """

    return offset - self._starts[self.line_of(offset) - 1]

  def find_content_start(self, line: int) -> int | None:
    """
    Find where the content of a line begins.

    Args:
      line: 1-based line number.

    Returns:
      The offset of the first character of the line that is not whitespace, or None for a blank line.
    """

    # guard: a line of nothing but whitespace has no content
    if not (content := self.lines[line - 1].lstrip()):
      return None
    return self._starts[line - 1] + len(self.lines[line - 1]) - len(content)

  def indent_of(self, line: int) -> int:
    """
    Return the width of the leading whitespace of a line.

    Args:
      line: 1-based line number.

    Returns:
      The count of whitespace characters before the content of the line.
    """

    return len(self.lines[line - 1]) - len(self.lines[line - 1].lstrip())

  def find_token_at(self, offset: int) -> int | None:
    """
    Find the token that covers an offset.

    Args:
      offset: Offset of a character of the text.

    Returns:
      The index of the innermost token that covers the offset, or None when no token does.
    """

    # a comment written inside a tag is a token of its own within the span of the tag, so the nearest token
    # that starts at or before the offset may end before it: the search then steps back to the one around it
    position = bisect.bisect_right(self._token_starts, offset) - 1
    while position >= 0:
      if self.tokens[self._order[position]].end > offset:
        return self._order[position]
      position -= 1
    return None
