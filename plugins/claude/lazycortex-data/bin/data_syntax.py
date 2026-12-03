#!/usr/bin/env python3

from __future__ import annotations

import bisect
import enum
import os
import re
import tomllib
import unicodedata
from dataclasses import dataclass, field, replace

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import Final, Literal

  from collections.abc import Callable


# The end of a line, as an editor and git count lines: a line feed, with the carriage return before it when
# there is one. No other character ends a line, a lone carriage return included.
_NEWLINE_RE = re.compile(r"\r?\n")

# The line ends a YAML text has besides a line feed: a carriage return no line feed follows, the next-line
# character and the unicode line and paragraph separators.
_YAML_EXTRA_LINE_END_RE = re.compile("\r(?!\n)|[\x85\u2028\u2029]")

# The kinds of a node of a JSON value tree: an object, an array and a value that holds no other.
NODE_OBJECT: Final = "object"
NODE_ARRAY: Final = "array"
NODE_SCALAR: Final = "scalar"

# Whitespace between the tokens of strict JSON and JSONC, and of JSON5: the ECMAScript white space and line
# terminators, the byte order mark and every space separator included.
_JSON_SPACE_RE = re.compile(r"[ \t\n\r]+")
_JSON5_SPACE_RE = re.compile(r"[ \t\n\r\v\f\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]+")

# A blank line of a JSON Lines file: nothing but strict whitespace.
_BLANK_LINE_RE = re.compile(r"[ \t\r]*")

# The fences of a line comment and of a block comment, and the ECMAScript line terminators a line comment ends
# before: a line feed, a carriage return, the line separator and the paragraph separator.
_LINE_COMMENT = "//"
_LINE_TERMINATOR_RE = re.compile(r"[\n\r\u2028\u2029]")
_BLOCK_COMMENT_OPEN = "/*"
_BLOCK_COMMENT_CLOSE = "*/"

# The quote of a strict string, the second quote JSON5 allows, and the backslash that opens an escape.
_DOUBLE_QUOTE = '"'
_SINGLE_QUOTE = "'"
_QUOTES = ( _DOUBLE_QUOTE, _SINGLE_QUOTE )
_BACKSLASH = "\\"

# A run of characters a string holds as written: in strict JSON anything but the quote, the backslash and a control
# character; in JSON5 anything but the quote, the backslash and a line feed or carriage return.
_STRICT_PLAIN_RE = re.compile(r'[^"\\\x00-\x1f]+')
_JSON5_PLAIN_RES = { _DOUBLE_QUOTE: re.compile(r'[^"\\\n\r]+'), _SINGLE_QUOTE: re.compile(r"[^'\\\n\r]+") }

# The single-character escapes of strict JSON, and the ones JSON5 adds.
_STRICT_ESCAPES = {
  '"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t",
}
_JSON5_ESCAPES = { **_STRICT_ESCAPES, "'": "'", "v": "\v" }

# The letters of the escapes that name a character by its code: four hexadecimal digits, and two in JSON5.
_UNICODE_ESCAPE = "u"
_HEX_ESCAPE = "x"
_UNICODE_DIGITS = 4
_HEX_DIGITS = 2
_HEX_BASE = 16
_HEX_RE = re.compile(r"[0-9a-fA-F]+")

# The escape of the null character in JSON5, valid only when no digit follows it, and the digits no JSON5 escape
# may start with or put right after it: the ASCII digits only.
_ASCII_DIGITS = frozenset("0123456789")
_NULL_ESCAPE = "0"
_NULL_CHAR = "\0"

# The line terminators a JSON5 backslash joins to the next line, and the carriage return that pairs with a line feed.
_CONTINUATIONS = ( "\n", "\r", "\u2028", "\u2029" )
_CR = "\r"
_LF = "\n"

# The two halves of a character outside the basic plane, as an escape writes them.
_HIGH_SURROGATES = range(0xD800, 0xDC00)
_LOW_SURROGATES = range(0xDC00, 0xE000)
_SURROGATE_BASE = 0x10000
_SURROGATE_SHIFT = 10
_HIGH_SURROGATE_START = 0xD800
_LOW_SURROGATE_START = 0xDC00

# A number of strict JSON, and of JSON5, which adds signs, hexadecimal, bare decimal points and the non-finite words.
_STRICT_NUMBER_RE = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
_JSON5_NUMBER_RE = re.compile(
  r"[+-]?(?:Infinity|NaN|0[xX][0-9a-fA-F]+|(?:0|[1-9][0-9]*)(?:\.[0-9]*)?(?:[eE][+-]?[0-9]+)?"
  r"|\.[0-9]+(?:[eE][+-]?[0-9]+)?)"
)

# The characters a number may start with, and a character that glued to a number makes it malformed.
_NUMBER_STARTS = frozenset("+-.0123456789")
_NUMBER_TAIL_RE = re.compile(r"[\w.$]")

# The literal words of every dialect, and the non-finite numbers JSON5 writes as words.
_LITERALS = frozenset({ "true", "false", "null" })
_NON_FINITE = frozenset({ "Infinity", "NaN" })

# Characters an identifier may start with beyond the letters, and the joiners it may hold beyond the letters and
# digits.
_IDENTIFIER_SIGNS = ( "$", "_" )
_IDENTIFIER_JOINERS = ( "\u200c", "\u200d" )

# The Unicode categories of an identifier's first character, and the ones its later characters may also be in.
_IDENTIFIER_START_CATEGORIES = frozenset({ "Lu", "Ll", "Lt", "Lm", "Lo", "Nl" })
_IDENTIFIER_PART_CATEGORIES = _IDENTIFIER_START_CATEGORIES | { "Mn", "Mc", "Nd", "Pc" }

# The message of a text whose values are nested deeper than the reader can follow.
_TOO_DEEP = "values are nested too deeply to read"

# The escapes of a double-quoted YAML scalar and of a basic TOML string that stand for one character other than
# the one escaped; every other escaped character stands for itself.
_QUOTED_ESCAPES = {
  "0": "\0", "a": "\a", "b": "\b", "t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r", "e": "\x1b",
  "N": "\x85", "_": "\xa0", "L": "\u2028", "P": "\u2029",
}

# An escape of a double-quoted YAML scalar or a basic TOML string: a character code in two, four or eight
# hexadecimal digits, or one escaped character.
_QUOTED_ESCAPE_RE = re.compile(
  r"\\(?:x(?P<byte>[0-9a-fA-F]{2})|u(?P<short>[0-9a-fA-F]{4})|U(?P<long>[0-9a-fA-F]{8})|(?P<char>.))", re.DOTALL,
)

# The groups of that escape: the hexadecimal digits of a character code in each length, and an escaped character.
_ESCAPE_CODE_GROUPS = ( "byte", "short", "long" )
_ESCAPE_CHAR_GROUP = "char"

# The highest code point a character may have.
_MAX_CODE_POINT = 0x10FFFF

# The character that opens a comment in TOML and YAML, and the spaces that separate tokens on one line.
_HASH = "#"
_BLANKS = " \t"
_TAB = "\t"
_NON_BLANK_RE = re.compile(r"[^ \t]")

# The quotes of TOML's strings: a basic and a literal string on one line, and both over several lines.
_TOML_BASIC_QUOTE = '"'
_TOML_LITERAL_QUOTE = "'"
_TOML_MULTILINE_QUOTES = ( '"""', "'''" )
_TOML_QUOTE_LENGTH = 3

# A multi-line TOML string may end with up to two quotes of its own right before its closing quotes.
_TOML_EXTRA_QUOTES = 2

# The place a TOML parse error names at the end of its message: a line and a column, or the end of the document.
_TOML_PLACE_RE = re.compile(r" \(at (?:line (\d+), column \d+|end of document)\)")

# A bare TOML key, the date a time follows after a space, and any other bare value.
_TOML_BARE_KEY_RE = re.compile(r"[A-Za-z0-9_-]+")
_TOML_DATE_BEFORE_TIME_RE = re.compile(r"\d{4}-\d{2}-\d{2} (?=\d{2}:)")
_TOML_BARE_VALUE_RE = re.compile(r"[^ \t\r\n,\]}#]+")

# The punctuation of TOML: the brackets of tables, arrays and inline tables, the separators of keys and items, and
# the line ends a key-value pair ends at.
_TOML_ARRAY_OPEN = "["
_TOML_ARRAY_CLOSE = "]"
_TOML_TABLE_OPEN = "{"
_TOML_TABLE_CLOSE = "}"
_TOML_ARRAY_HEADER_OPEN = "[["
_TOML_ARRAY_HEADER_CLOSE = "]]"
_TOML_EQUALS = "="
_TOML_DOT = "."
_TOML_LINE_BREAKS = "\r\n"
_CLOSING_BRACKETS = ( "]", "}" )

# The markers of a YAML stream: the start and the end of a document, and a directive.
_YAML_DOCUMENT_MARKERS = ( "---", "..." )
_YAML_DOCUMENT_START = "---"
_YAML_MARKER_LENGTH = 3
_YAML_DIRECTIVE = "%"

# The indicators of YAML's block structure: a sequence entry, an explicit key, and the colon after a key.
_YAML_ENTRY = "-"
_YAML_EXPLICIT_KEY = "?"
_YAML_COLON = ":"

# The quotes of YAML's quoted scalars, and the doubled single quote that stands for one inside a single-quoted one.
_YAML_QUOTES = ( '"', "'" )
_YAML_DOUBLE_QUOTE = '"'
_YAML_SINGLE_QUOTE = "'"

# The brackets of YAML's flow collections, and the characters a quoted scalar inside one may follow.
_YAML_FLOW_OPENERS = ( "[", "{" )
_YAML_FLOW_CLOSERS = ( "]", "}" )
_YAML_FLOW_SCALAR_LEADS = frozenset(" \t\r\n[{,:")

# The characters a comment inside a flow collection may follow: a blank, or the line end before its line.
_YAML_COMMENT_LEADS = frozenset(" \t\r\n")

# The characters a plain YAML key cannot start with: the indicators that open some other node.
_YAML_NON_KEY_STARTS = frozenset("[]{},#&*!|>%@`")

# The header of a block scalar: a literal or folded indicator with an optional indentation and chomping indicator.
_YAML_BLOCK_SCALAR_RE = re.compile(r"[|>](?:[1-9][+-]?|[+-][1-9]?)?(?=[ \t]|$)")

# The indentation indicator of a block scalar header: the content's indentation beyond its owner's.
_YAML_INDENT_INDICATOR_RE = re.compile(r"[1-9]")

# A node property: an anchor or a tag.
_YAML_PROPERTY_RE = re.compile(r"[&!][^ \t]*(?=[ \t]|$)")

# A comment after content on a line: a hash right after a space or a tab.
_YAML_TAIL_COMMENT_RE = re.compile(r"(?<=[ \t])#")


# The languages whose files may hold comments: YAML and TOML with hash comments, JSONC and JSON5 with line and
# block comments.
COMMENT_LANGUAGES = frozenset({ "yaml", "toml", "jsonc", "json5" })

# The languages a data source reads into something other than one document of the JSON family.
_YAML = "yaml"
_TOML = "toml"
_JSONL = "jsonl"

# The opening fences of the comments of each language as a reading without context sees them: a hash in YAML and
# TOML, two slashes and the opening of a block comment in JSONC and JSON5.
_HASH_FENCE_RE = re.compile(r"#")
_SLASH_OPEN_RE = re.compile(r"//|/\*")
_LOOSE_OPEN_RES = {
  _YAML: _HASH_FENCE_RE, _TOML: _HASH_FENCE_RE, "jsonc": _SLASH_OPEN_RE, "json5": _SLASH_OPEN_RE,
}

# The opening fence of a comment in each language, with the second asterisk a block comment may open with, and the
# closing fence of a block comment at the end of its text.
_SLASH_FENCE_RE = re.compile(r"//|/\*\*(?!/)|/\*")
_FENCE_OPEN_RES = {
  _YAML: _HASH_FENCE_RE, _TOML: _HASH_FENCE_RE, "jsonc": _SLASH_FENCE_RE, "json5": _SLASH_FENCE_RE,
}
_BLOCK_FENCE_CLOSE_RE = re.compile(r"\*/\Z")

# The leading asterisk of a line inside a block comment, with its indentation and at most one space after it.
_STAR = "*"
_STAR_RE = re.compile(r"[ \t]*\* ?")


# ----------------------------------------------------------------------------------------
class JsonDialect(enum.Enum):
  """
  Grammar a file of the JSON family is read in.

  Attributes:
    JSON: Strict JSON as RFC 8259 defines it.
    JSONC: JSON with line and block comments and trailing commas.
    JSON5: JSON5 as json5.org defines it.
  """

  JSON = enum.auto()
  JSONC = enum.auto()
  JSON5 = enum.auto()


# The dialect each language of the JSON family with one document per file is read in.
_JSON_DIALECTS = { "json": JsonDialect.JSON, "jsonc": JsonDialect.JSONC, "json5": JsonDialect.JSON5 }


# ----------------------------------------------------------------------------------------
class JsonTokenKind(enum.Enum):
  """
  Kind of a token of a file of the JSON family.

  Attributes:
    OBJECT_OPEN: Opening brace of an object.
    OBJECT_CLOSE: Closing brace of an object.
    ARRAY_OPEN: Opening bracket of an array.
    ARRAY_CLOSE: Closing bracket of an array.
    COLON: Colon between a key and its value.
    COMMA: Comma after a member or an item.
    STRING: Quoted string, a key or a value.
    NUMBER: Number, the non-finite words of JSON5 included.
    LITERAL: One of the words `true`, `false` and `null` written as a value.
    IDENTIFIER: Unquoted key of JSON5.
    COMMENT_LINE: Line comment.
    COMMENT_BLOCK: Block comment.
  """

  OBJECT_OPEN = enum.auto()
  OBJECT_CLOSE = enum.auto()
  ARRAY_OPEN = enum.auto()
  ARRAY_CLOSE = enum.auto()
  COLON = enum.auto()
  COMMA = enum.auto()
  STRING = enum.auto()
  NUMBER = enum.auto()
  LITERAL = enum.auto()
  IDENTIFIER = enum.auto()
  COMMENT_LINE = enum.auto()
  COMMENT_BLOCK = enum.auto()


# The token of each punctuation character.
_PUNCTUATION = {
  "{": JsonTokenKind.OBJECT_OPEN,
  "}": JsonTokenKind.OBJECT_CLOSE,
  "[": JsonTokenKind.ARRAY_OPEN,
  "]": JsonTokenKind.ARRAY_CLOSE,
  ":": JsonTokenKind.COLON,
  ",": JsonTokenKind.COMMA,
}

# The comma between members and items, and the closing character of each kind of closing bracket.
_COMMA = ","
_CLOSING_CHARS = { kind: char for char, kind in _PUNCTUATION.items() }

# Token kinds of a value that holds no other, and of a key.
_SCALAR_KINDS = ( JsonTokenKind.STRING, JsonTokenKind.NUMBER, JsonTokenKind.LITERAL )
_KEY_KINDS = ( JsonTokenKind.STRING, JsonTokenKind.IDENTIFIER )


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class JsonToken:
  """
  Piece of a file of the JSON family located by character offsets.

  Attributes:
    kind: What the token is.
    start: Offset of its first character.
    end: Offset right after its last character.
  """

  # What the token is
  kind: JsonTokenKind

  # Offset of its first character, and the offset right after its last one
  start: int
  end: int


# ----------------------------------------------------------------------------------------
@dataclass
class JsonMember:
  """
  Member of an object: a key with its value.

  Attributes:
    key: Text of the key with its escapes resolved.
    key_start: Offset of the key's first character.
    colon: Offset of the colon after the key.
    value: Value of the member.
  """

  # Text of the key with its escapes resolved, and the offset it is written at
  key: str
  key_start: int

  # Offset of the colon between the key and the value
  colon: int

  # The value of the member
  value: JsonNode


# ----------------------------------------------------------------------------------------
@dataclass
class JsonNode:
  """
  Value of a file of the JSON family, located by character offsets and lines.

  Attributes:
    kind: Whether the value is an object, an array or a value that holds no other.
    start: Offset of its first character.
    end: Offset right after its last character.
    open_line: 1-based line of its first character.
    close_line: 1-based line of its last character.
    members: Members of an object in file order, empty for anything else.
    items: Items of an array in file order, empty for anything else.
    trailing_comma: Offset of the comma after the last member or item, None when there is none.
    value: Text of a value that holds no other, a string's with its quotes removed and its escapes resolved, None for
      an object and an array.
  """

  # Whether the value is an object, an array or a value that holds no other
  kind: Literal["object", "array", "scalar"]

  # Offset of its first character, and the offset right after its last one
  start: int
  end: int

  # Lines of its first and of its last character
  open_line: int
  close_line: int

  # Members of an object and items of an array, in file order
  members: list[JsonMember] = field(default_factory = list)
  items: list[JsonNode] = field(default_factory = list)

  # Offset of the comma after the last member or item
  trailing_comma: int | None = None

  # Text of a value that holds no other, a string's with its quotes removed and its escapes resolved
  value: str | None = None


# ----------------------------------------------------------------------------------------
@dataclass
class JsonDocument:
  """
  Parsed file of the JSON family: its value tree and its tokens.

  Attributes:
    root: Value the file holds.
    tokens: Tokens of the file in file order, comments included.
    comment_spans: Start and end offsets of every comment, in file order.
  """

  # The value the file holds
  root: JsonNode

  # The tokens in file order, and the spans of the comments among them
  tokens: list[JsonToken]
  comment_spans: list[tuple[int, int]]


# ----------------------------------------------------------------------------------------
class DataParseError(Exception):
  """
  Error for a data file that does not parse.

  Attributes:
    line: 1-based line of the construct that cannot be read, None when the error names no place.
  """

  def __init__(self, message: str, *, line: int | None = None) -> None:
    """
    Record what cannot be read and where.

    Args:
      message: What is wrong with the file.
      line: 1-based line of the construct that cannot be read, None when the error names no place.
    """

    # the message is the whole text of the error
    super().__init__(message)

    # where the unreadable construct stands
    self.line: int | None = line


# ----------------------------------------------------------------------------------------
class _LineMap:
  """
  Map from character offsets to editor lines over a span of a text.

  Lines are editor lines: a line feed ends a line, with the carriage return before it; a lone carriage return
  does not.
  """

  def __init__(self, text: str, *, start: int = 0, end: int | None = None, first_line: int = 1) -> None:
    """
    Index the lines of a text, or of a span of it.

    Args:
      text: Text whose lines are indexed.
      start: Offset the span begins at.
      end: Offset the span ends at, None for the end of the text.
      first_line: 1-based line `start` stands on.
    """

    # the line the span starts on
    self._first_line: int = first_line

    # the offset every line of the span starts at and the offset its content ends at, before its line end
    stop = len(text) if end is None else end
    newlines = list(_NEWLINE_RE.finditer(text, start, stop))
    self._starts: list[int] = [ start, *( newline.end() for newline in newlines ) ]
    self._ends: list[int] = [ *( newline.start() for newline in newlines ), stop ]

  def line_of(self, offset: int) -> int:
    """
    Return the line a character offset stands on.

    Args:
      offset: Character offset into the text.

    Returns:
      The 1-based line holding the offset.
    """

    # the line whose start is the last one at or before the offset
    return self._first_line + bisect.bisect_right(self._starts, offset) - 1

  def spans(self) -> list[tuple[int, int]]:
    """
    Return the content span of every line of the span.

    Returns:
      The start offset and the end offset of each line's content, the line end excluded, in file order.
    """

    # the content of each line in file order
    return list(zip(self._starts, self._ends, strict = True))


# ----------------------------------------------------------------------------------------
class JsonParser:
  """
  Reader of a text of the JSON family into its value tree and its tokens.

  Reads one text, or one span of it, in one dialect.
  """

  def __init__(
    self, text: str, dialect: JsonDialect, *, start: int = 0, end: int | None = None, first_line: int = 1,
  ) -> None:
    """
    Bind a parser to a text, or a span of it, and to the grammar it is read in.

    Args:
      text: Text the value is read from.
      dialect: Grammar the text is read in.
      start: Offset the span to read begins at.
      end: Offset the span to read ends at, None for the end of the text.
      first_line: 1-based line `start` stands on.
    """

    # the text, the span of it that holds the value, and the grammar it is read in
    self._text: str = text
    self._start: int = start
    self._end: int = len(text) if end is None else end
    self._dialect: JsonDialect = dialect
    self._is_json5: bool = dialect is JsonDialect.JSON5

    # the lines of the span, for the lines of the nodes
    self._lines: _LineMap = _LineMap(text, start = start, end = self._end, first_line = first_line)

    # the whitespace, the escapes and the plain string runs of the dialect
    self._space_re: re.Pattern[str] = _JSON5_SPACE_RE if self._is_json5 else _JSON_SPACE_RE
    self._escapes: dict[str, str] = _JSON5_ESCAPES if self._is_json5 else _STRICT_ESCAPES

    # the reading position, and the tokens and comment spans found so far
    self._pos: int = start
    self._tokens: list[JsonToken] = []
    self._comment_spans: list[tuple[int, int]] = []

  def parse(self) -> JsonDocument:
    """
    Read the text into its value tree and its tokens.

    Guarantees:
      - The text is accepted exactly when it is one value of the dialect's grammar with nothing but whitespace and,
        where the dialect has them, comments around it.
      - The tokens cover every character of the span that is not whitespace, in file order, comments included; the
        comment spans are the spans of the comment tokens.
      - A key is given as its text with every escape resolved, so two spellings of one key give equal keys.
      - Lines are editor lines: a line feed ends a line, with the carriage return before it; a lone carriage return
        does not.
      - A text the grammar rejects raises the parse error with the line of the construct that cannot be read, the
        opening bracket for an object or array that is never closed; nesting too deep to follow raises it too.

    Returns:
      The value tree with the tokens and comment spans.

    Raises:
      DataParseError: If the text is not one value of the dialect's grammar.
    """

    # Contract:
    # The text is accepted exactly when it is one value of the dialect's grammar with nothing but whitespace
    # and, where the dialect has them, comments around it.
    # The tokens cover every character of the span that is not whitespace, in file order, comments included;
    # the comment spans are the spans of the comment tokens.
    # A key is given as its text with every escape resolved, so two spellings of one key give equal keys.
    # Lines are editor lines: a line feed ends a line, with the carriage return before it; a lone carriage
    # return does not.
    # A text the grammar rejects raises the parse error with the line of the construct that cannot be read,
    # the opening bracket for an object or array that is never closed; nesting too deep to follow raises it
    # too.

    # Domain(datatool.data-discipline):
    # # Which texts a file of the JSON family holds
    # A `.json` file is strict JSON as RFC 8259 defines it: one value with only spaces, tabs, line feeds
    # and carriage returns around it; strings in double quotes with no raw control character and only the
    # escapes of the standard; numbers with no sign but a leading minus, no leading zero, no bare decimal
    # point, no hexadecimal form; no comment, no trailing comma, no `NaN` or `Infinity`. A `.jsonc` file
    # adds line and block comments and a comma after the last member or item, nothing else. A `.json5`
    # file follows json5.org: keys may be unquoted identifiers, letters of any script, `$` and `_` included;
    # strings may take single quotes, escape any character and join lines with a backslash; numbers may be
    # hexadecimal, carry an explicit plus, start or end with a decimal point, or be `Infinity` and `NaN`;
    # every Unicode space separator and the byte order mark count as whitespace; both comment forms and
    # trailing commas are allowed; an escape may not start with an ASCII digit other than a lone `0`. In
    # both dialects with comments a line comment ends at the first line terminator: a line feed, a carriage
    # return, a line separator or a paragraph separator. Duplicate keys are no parse error in any dialect:
    # they are a check of their own, which compares keys after their escapes are resolved.

    # each parse starts afresh, so a parser may be asked twice
    self._pos = self._start
    self._tokens = []
    self._comment_spans = []

    # limit: nesting depth is bounded by the interpreter's recursion limit, an explicit stack if a real file
    # ever nests that deep
    try:
      root = self._read_root()
    except RecursionError as error:
      raise DataParseError(_TOO_DEEP) from error

    # the value with everything read on the way
    return JsonDocument(root = root, tokens = self._tokens, comment_spans = self._comment_spans)

  def _read_root(self) -> JsonNode:
    """
    Read the one value of the span and make sure nothing follows it.

    Returns:
      The value.

    Raises:
      DataParseError: If the span holds no value, holds more than one, or the value does not parse.
    """

    # guard: a span with nothing but whitespace and comments holds no value
    if ( lexed := self._lex(is_key = False) ) is None:
      raise DataParseError("the text holds no value", line = self._lines.line_of(self._start))
    root = self._read_value(lexed)

    # guard: anything after the value is a second value or garbage
    if ( rest := self._lex(is_key = False) ) is not None:
      raise self._error("unexpected content after the value", rest[0].start)
    return root

  def _read_value(self, lexed: tuple[JsonToken, str]) -> JsonNode:
    """
    Read the value that starts with a token.

    Args:
      lexed: First token of the value, with its text as the lexer gives it.

    Returns:
      The value.

    Raises:
      DataParseError: If the token opens no value or the value does not parse.
    """

    # an object and an array hold more tokens
    token = lexed[0]
    if token.kind is JsonTokenKind.OBJECT_OPEN:
      return self._read_object(token)
    if token.kind is JsonTokenKind.ARRAY_OPEN:
      return self._read_array(token)

    # guard: punctuation where a value belongs
    if token.kind not in _SCALAR_KINDS:
      raise self._error(f"expected a value, found '{self._text[token.start:token.end]}'", token.start)

    # a value that holds no other is its own token
    return JsonNode(
      kind = NODE_SCALAR, start = token.start, end = token.end, open_line = self._lines.line_of(token.start),
      close_line = self._lines.line_of(token.end - 1), value = lexed[1],
    )

  def _read_object(self, opener: JsonToken) -> JsonNode:
    """
    Read the members of an object up to its closing brace.

    Args:
      opener: Opening brace of the object.

    Returns:
      The object.

    Raises:
      DataParseError: If a member does not parse, a separator is missing or the object is never closed.
    """

    # the members read so far, and the comma after the last one
    members: list[JsonMember] = []
    comma: int | None = None

    # walk the members: a key, a colon and a value each, separated by commas
    token, key = self._lex_inside(opener, is_key = True)
    while token.kind is not JsonTokenKind.OBJECT_CLOSE:
      # guard: a member starts with its key
      if token.kind not in _KEY_KINDS:
        raise self._error(f"expected a key, found '{self._text[token.start:token.end]}'", token.start)

      # guard: the key and its value are joined by a colon
      colon = self._lex_inside(opener, is_key = False)[0]
      if colon.kind is not JsonTokenKind.COLON:
        raise self._error("expected ':' after the key", colon.start)
      value = self._read_value(self._lex_inside(opener, is_key = False))
      members.append(JsonMember(key = key, key_start = token.start, colon = colon.start, value = value))

      # a closing brace ends the object, a comma brings the next member or the closing brace
      token, comma = self._read_separator(opener, JsonTokenKind.OBJECT_CLOSE)
      if comma is not None:
        token, key = self._lex_inside(opener, is_key = True)

    # a comma right before the closing brace is a trailing comma
    return self._close(opener, token, NODE_OBJECT, members = members, items = [], comma = comma)

  def _read_array(self, opener: JsonToken) -> JsonNode:
    """
    Read the items of an array up to its closing bracket.

    Args:
      opener: Opening bracket of the array.

    Returns:
      The array.

    Raises:
      DataParseError: If an item does not parse, a separator is missing or the array is never closed.
    """

    # the items read so far, and the comma after the last one
    items: list[JsonNode] = []
    comma: int | None = None

    # walk the items, separated by commas
    lexed = self._lex_inside(opener, is_key = False)
    token = lexed[0]
    while token.kind is not JsonTokenKind.ARRAY_CLOSE:
      items.append(self._read_value(lexed))

      # a closing bracket ends the array, a comma brings the next item or the closing bracket
      token, comma = self._read_separator(opener, JsonTokenKind.ARRAY_CLOSE)
      if comma is not None:
        lexed = self._lex_inside(opener, is_key = False)
        token = lexed[0]

    # a comma right before the closing bracket is a trailing comma
    return self._close(opener, token, NODE_ARRAY, members = [], items = items, comma = comma)

  def _read_separator(self, opener: JsonToken, closer: JsonTokenKind) -> tuple[JsonToken, int | None]:
    """
    Read what follows a member or an item: a comma or the closing bracket.

    Args:
      opener: Opening bracket of the object or array.
      closer: Kind of the closing bracket.

    Returns:
      The token read with the offset of the comma, or the closing bracket with None.

    Raises:
      DataParseError: If neither a comma nor the closing bracket follows, or the text ends.
    """

    # guard: members and items are separated by commas, which is checked before anything else is read there
    pos = self._skip_space(self._pos)
    self._pos = pos
    expected = ( _COMMA, _CLOSING_CHARS[closer] )
    if pos < self._end and self._text[pos] not in expected:
      raise self._error(f"expected '{expected[0]}' or '{expected[1]}'", pos)
    token = self._lex_inside(opener, is_key = False)[0]

    # the comma's offset, kept to tell a trailing comma
    return token, token.start if token.kind is JsonTokenKind.COMMA else None

  def _close(
    self, opener: JsonToken, closer: JsonToken, kind: Literal["object", "array"], *, members: list[JsonMember],
    items: list[JsonNode], comma: int | None,
  ) -> JsonNode:
    """
    Build an object or an array once its closing bracket is read.

    Args:
      opener: Opening bracket.
      closer: Closing bracket.
      kind: Whether the node is an object or an array.
      members: Members of an object.
      items: Items of an array.
      comma: Offset of the comma right before the closing bracket, None when there is none.

    Returns:
      The node.

    Raises:
      DataParseError: If a comma before the closing bracket stands where the dialect allows none.
    """

    # guard: a trailing comma needs a dialect that allows one
    if comma is not None and self._dialect is JsonDialect.JSON:
      raise self._error(f"a trailing comma is not allowed in {self._dialect.name}", comma)

    # the node spans both brackets
    return JsonNode(
      kind = kind, start = opener.start, end = closer.end, open_line = self._lines.line_of(opener.start),
      close_line = self._lines.line_of(closer.start), members = members, items = items, trailing_comma = comma,
    )

  def _lex_inside(self, opener: JsonToken, *, is_key: bool) -> tuple[JsonToken, str]:
    """
    Read the next token inside an object or an array.

    Args:
      opener: Opening bracket of the object or array.
      is_key: Whether a key may stand at the position.

    Returns:
      The token with its text, escapes resolved for a string or an identifier.

    Raises:
      DataParseError: If the text ends before the object or array is closed, or the token does not parse.
    """

    # guard: the text ends with the bracket still open
    if ( lexed := self._lex(is_key = is_key) ) is None:
      raise self._error(f"'{self._text[opener.start]}' is never closed", opener.start)
    return lexed

  def _lex(self, *, is_key: bool) -> tuple[JsonToken, str] | None:
    """
    Read the next token of the span after whitespace and comments.

    Args:
      is_key: Whether a key may stand at the position, where a bare word is an identifier.

    Returns:
      The token with its text, escapes resolved for a string or an identifier; None at the end of the span.

    Raises:
      DataParseError: If the token does not parse or the dialect does not allow it.
    """

    # guard: nothing left but whitespace and comments
    if ( pos := self._skip_space(self._pos) ) >= self._end:
      self._pos = pos
      return None

    # the kind of the token is decided by its first character
    char = self._text[pos]
    if char in _PUNCTUATION:
      kind, end, value = _PUNCTUATION[char], pos + 1, char
    elif char in _QUOTES:
      kind = JsonTokenKind.STRING
      end, value = self._read_string(pos)
    elif ( char == _BACKSLASH and is_key ) or self._is_identifier_start(char):
      end, value = self._read_word(pos, is_key = is_key)
      kind = self._word_kind(pos, end, is_key = is_key)
    elif char in _NUMBER_STARTS:
      kind, end = JsonTokenKind.NUMBER, self._read_number(pos)
      value = self._text[pos:end]
    else:
      raise self._error(f"unexpected character U+{ord(char):04X}", pos)

    # the token is recorded in file order
    token = JsonToken(kind = kind, start = pos, end = end)
    self._tokens.append(token)
    self._pos = end
    return token, value

  def _skip_space(self, pos: int) -> int:
    """
    Skip the whitespace and comments that start at an offset, recording each comment.

    Args:
      pos: Offset to skip from.

    Returns:
      The offset of the next character that is neither whitespace nor part of a comment.

    Raises:
      DataParseError: If a comment stands in strict JSON or a block comment is never closed.
    """

    # alternate whitespace runs and comments until something else stands
    while pos < self._end:
      if ( space := self._space_re.match(self._text, pos, self._end) ) is not None:
        pos = space.end()
        continue

      # guard: anything but a comment ends the skip
      if not self._text.startswith(( _LINE_COMMENT, _BLOCK_COMMENT_OPEN ), pos, self._end):
        break

      # guard: strict JSON has no comments
      if self._dialect is JsonDialect.JSON:
        raise self._error("comments are not allowed in JSON", pos)
      pos = self._read_comment(pos)
    return pos

  def _read_comment(self, pos: int) -> int:
    """
    Read the comment that starts at an offset and record it.

    Args:
      pos: Offset of the comment's opening fence.

    Returns:
      The offset right after the comment.

    Raises:
      DataParseError: If a block comment is never closed.
    """

    # a line comment runs up to the first line terminator
    if self._text.startswith(_LINE_COMMENT, pos):
      kind = JsonTokenKind.COMMENT_LINE
      terminator = _LINE_TERMINATOR_RE.search(self._text, pos, self._end)
      end = self._end if terminator is None else terminator.start()
    else:
      # guard: a block comment needs its closing fence inside the span
      close = self._text.find(_BLOCK_COMMENT_CLOSE, pos + len(_BLOCK_COMMENT_OPEN), self._end)
      if close < 0:
        raise self._error("the comment is never closed", pos)
      kind, end = JsonTokenKind.COMMENT_BLOCK, close + len(_BLOCK_COMMENT_CLOSE)

    # the comment is a token of its own and a comment span
    self._tokens.append(JsonToken(kind = kind, start = pos, end = end))
    self._comment_spans.append(( pos, end ))
    return end

  def _read_string(self, pos: int) -> tuple[int, str]:
    """
    Read the quoted string that starts at an offset.

    Args:
      pos: Offset of the opening quote.

    Returns:
      The offset right after the closing quote, with the text of the string with its escapes resolved.

    Raises:
      DataParseError: If the quote is not allowed, the string holds a character it must escape or a malformed
        escape, or it is never closed.
    """

    # guard: strict JSON and JSONC quote strings with double quotes only
    quote = self._text[pos]
    if quote == _SINGLE_QUOTE and not self._is_json5:
      raise self._error(f"single-quoted strings are not allowed in {self._dialect.name}", pos)

    # walk the string: runs of plain characters, escapes, and the closing quote
    plain_re = _JSON5_PLAIN_RES[quote] if self._is_json5 else _STRICT_PLAIN_RE
    parts: list[str] = []
    idx = pos + 1
    while True:
      if ( run := plain_re.match(self._text, idx, self._end) ) is not None:
        parts.append(run.group())
        idx = run.end()

      # guard: the span ends inside the string
      if idx >= self._end:
        raise self._error("the string is never closed", pos)

      # the closing quote ends the string, a backslash opens an escape, anything else must be escaped
      char = self._text[idx]
      if char == quote:
        return idx + 1, "".join(parts)
      if char != _BACKSLASH:
        raise self._error(f"character U+{ord(char):04X} must be escaped in a string", idx)
      idx = self._read_escape(idx, parts)

  def _read_escape(self, pos: int, parts: list[str]) -> int:
    """
    Read the escape that starts at an offset and add the character it stands for.

    Args:
      pos: Offset of the backslash.
      parts: Text of the string so far, extended in place.

    Returns:
      The offset right after the escape.

    Raises:
      DataParseError: If the escape is malformed or the dialect does not allow it.
    """

    # guard: a backslash needs a character after it
    if pos + 1 >= self._end:
      raise self._error("the string is never closed", pos)

    # the escapes of a single character
    char = self._text[pos + 1]
    if char in self._escapes:
      parts.append(self._escapes[char])
      return pos + 2

    # a character code: four hexadecimal digits, with a second escape for a character outside the basic plane
    if char == _UNICODE_ESCAPE:
      code = self._read_code(pos, _UNICODE_DIGITS)
      end = pos + 2 + _UNICODE_DIGITS
      if code in _HIGH_SURROGATES and self._text.startswith(_BACKSLASH + _UNICODE_ESCAPE, end, self._end):
        low = self._read_code(end, _UNICODE_DIGITS)
        if low in _LOW_SURROGATES:
          high_bits = ( code - _HIGH_SURROGATE_START ) << _SURROGATE_SHIFT
          code = _SURROGATE_BASE + high_bits + low - _LOW_SURROGATE_START
          end += 2 + _UNICODE_DIGITS
      parts.append(chr(code))
      return end

    # guard: every other escape belongs to JSON5
    if not self._is_json5:
      raise self._error(f"the escape '\\{char}' is not allowed in {self._dialect.name}", pos)
    return self._read_json5_escape(pos, parts)

  def _read_json5_escape(self, pos: int, parts: list[str]) -> int:
    """
    Read an escape only JSON5 has and add the character it stands for.

    Args:
      pos: Offset of the backslash.
      parts: Text of the string so far, extended in place.

    Returns:
      The offset right after the escape.

    Raises:
      DataParseError: If the escape is malformed.
    """

    # a character code of two hexadecimal digits
    char = self._text[pos + 1]
    if char == _HEX_ESCAPE:
      parts.append(chr(self._read_code(pos, _HEX_DIGITS)))
      return pos + 2 + _HEX_DIGITS

    # a backslash before a line terminator joins the lines and stands for nothing
    if char in _CONTINUATIONS:
      return pos + 2 + len(_LF) if char == _CR and self._text.startswith(_LF, pos + 2, self._end) else pos + 2

    # the null character, unless a digit follows it
    is_digit_next = pos + 2 < self._end and self._text[pos + 2] in _ASCII_DIGITS
    if char == _NULL_ESCAPE and not is_digit_next:
      parts.append(_NULL_CHAR)
      return pos + 2

    # guard: no other digit may be escaped
    if char in _ASCII_DIGITS:
      raise self._error(f"the escape '\\{char}' is not allowed in JSON5", pos)

    # any other character stands for itself
    parts.append(char)
    return pos + 2

  def _read_code(self, pos: int, digits: int) -> int:
    """
    Read the character code of an escape.

    Args:
      pos: Offset of the backslash.
      digits: Number of hexadecimal digits the escape holds.

    Returns:
      The code.

    Raises:
      DataParseError: If the escape does not hold that many hexadecimal digits.
    """

    # guard: exactly the digits the escape takes
    found = _HEX_RE.match(self._text, pos + 2, min(pos + 2 + digits, self._end))
    if found is None or len(found.group()) != digits:
      raise self._error("malformed character escape", pos)
    return int(found.group(), _HEX_BASE)

  def _read_word(self, pos: int, *, is_key: bool) -> tuple[int, str]:
    """
    Read the bare word that starts at an offset.

    Args:
      pos: Offset of its first character.
      is_key: Whether a key may stand at the position, where JSON5 allows escapes in the word.

    Returns:
      The offset right after the word, with its text with escapes resolved.

    Raises:
      DataParseError: If an escape in the word is malformed, not allowed, or stands for a character no identifier
        holds there.
    """

    # walk the word: identifier characters and, in JSON5, their escapes
    parts: list[str] = []
    idx = pos
    while idx < self._end:
      char = self._text[idx]
      end = idx + 1

      # guard: an escaped identifier character belongs to a JSON5 key, and ends any other word
      if char == _BACKSLASH:
        if not is_key:
          break
        if not self._text.startswith(_UNICODE_ESCAPE, idx + 1, self._end):
          raise self._error("malformed escape in a key", idx)
        char = chr(self._read_code(idx, _UNICODE_DIGITS))
        end = idx + 2 + _UNICODE_DIGITS
        if not ( self._is_identifier_start(char) or ( parts and self._is_identifier_part(char) ) ):
          raise self._error("the escape stands for no identifier character", idx)

      # guard: the word ends at the first character no identifier holds there
      elif not ( self._is_identifier_start(char) or ( parts and self._is_identifier_part(char) ) ):
        break
      parts.append(char)
      idx = end

    # the word as the key or the literal it spells
    return idx, "".join(parts)

  def _word_kind(self, start: int, end: int, *, is_key: bool) -> JsonTokenKind:
    """
    Tell what a bare word is at its position.

    Args:
      start: Offset of the word.
      end: Offset right after it.
      is_key: Whether a key may stand at the position.

    Returns:
      The kind of the token the word is.

    Raises:
      DataParseError: If the dialect allows no such word at the position.
    """

    # guard: an unquoted key is JSON5's
    word = self._text[start:end]
    if is_key:
      if not self._is_json5:
        raise self._error(f"unquoted key '{word}' is not allowed in {self._dialect.name}", start)
      return JsonTokenKind.IDENTIFIER

    # the literal words of every dialect
    if word in _LITERALS:
      return JsonTokenKind.LITERAL

    # guard: the non-finite numbers are JSON5's, and no other word is a value
    if word not in _NON_FINITE:
      raise self._error(f"unexpected word '{word}'", start)
    if not self._is_json5:
      raise self._error(f"'{word}' is not allowed in {self._dialect.name}", start)
    return JsonTokenKind.NUMBER

  def _read_number(self, pos: int) -> int:
    """
    Read the number that starts at an offset.

    Args:
      pos: Offset of its first character.

    Returns:
      The offset right after the number.

    Raises:
      DataParseError: If the number is malformed or written in a form the dialect does not allow.
    """

    # a number the dialect's grammar holds, with nothing glued to it
    number_re = _JSON5_NUMBER_RE if self._is_json5 else _STRICT_NUMBER_RE
    if ( found := number_re.match(self._text, pos, self._end) ) is not None and not self._is_glued(found.end()):
      return found.end()

    # guard: a JSON5 number in a dialect that does not have its form
    loose = _JSON5_NUMBER_RE.match(self._text, pos, self._end)
    if loose is not None and not self._is_glued(loose.end()):
      raise self._error(f"the number '{loose.group()}' is not allowed in {self._dialect.name}", pos)
    raise self._error("malformed number", pos)

  def _is_glued(self, pos: int) -> bool:
    """
    Tell whether a character that cannot follow a number stands at an offset.

    Args:
      pos: Offset right after the number.

    Returns:
      Whether a word character, a dot or a dollar sign stands there.
    """

    # a word character or a dot right after the number makes it malformed
    return _NUMBER_TAIL_RE.match(self._text, pos, self._end) is not None

  def _is_identifier_start(self, char: str) -> bool:
    """
    Tell whether a character may start a bare word.

    Args:
      char: The character.

    Returns:
      Whether it is a letter, a letter number, a dollar sign or an underscore.
    """

    # the identifier start characters of ECMAScript
    return char in _IDENTIFIER_SIGNS or unicodedata.category(char) in _IDENTIFIER_START_CATEGORIES

  def _is_identifier_part(self, char: str) -> bool:
    """
    Tell whether a character may continue a bare word.

    Args:
      char: The character.

    Returns:
      Whether it may start one, or is a combining mark, a digit, a connector or a joiner.
    """

    # the identifier part characters of ECMAScript
    return (
      char in _IDENTIFIER_SIGNS or char in _IDENTIFIER_JOINERS
      or unicodedata.category(char) in _IDENTIFIER_PART_CATEGORIES
    )

  def _error(self, message: str, offset: int) -> DataParseError:
    """
    Build the parse error for a construct.

    Args:
      message: What is wrong.
      offset: Offset of the construct.

    Returns:
      The error, naming the construct's line.
    """

    # the error names the line, never the offset
    return DataParseError(message, line = self._lines.line_of(offset))


# ----------------------------------------------------------------------------------------
def parse_lines(text: str) -> list[tuple[int, JsonDocument]]:
  """
  Read a JSON Lines text: one strict JSON value on every line.

  Guarantees:
    - Every line gives one document, paired with its 1-based line; offsets and lines of the document are those of
      the whole text.
    - A blank line, a value that runs past its line, and a line that is not strict JSON raise the parse error with
      that line.

  Args:
    text: Whole text of the file, with one value on every line.

  Returns:
    The document of each line, with its line, in file order.

  Raises:
    DataParseError: If a line is blank or does not hold exactly one strict JSON value.
  """

  # Contract:
  # Every line gives one document, paired with its 1-based line; offsets and lines of the document are
  # those of the whole text.
  # A blank line, a value that runs past its line, and a line that is not strict JSON raise the parse error
  # with that line.

  # Domain(datatool.data-discipline):
  # # Which texts a JSON Lines file holds
  # A `.jsonl` file holds one strict JSON value on every line, with nothing else on the line but JSON
  # whitespace: spaces, tabs and carriage returns. A line ends at a line feed, with the carriage return before
  # it; a lone carriage return ends no line and is whitespace inside it; the line feed after the last line
  # starts no new line. A blank line is not allowed anywhere, and a value may not run onto the next line.
  # Comments, trailing commas and every other JSONC or JSON5 feature are not allowed.

  # walk the lines: the span before each line end, and the text after the last one
  documents: list[tuple[int, JsonDocument]] = []
  ends = [ ( newline.start(), newline.end() ) for newline in _NEWLINE_RE.finditer(text) ]
  if ( ends[-1][1] if ends else 0 ) < len(text):
    ends.append(( len(text), len(text) ))
  start = 0
  for line, ( end, after ) in enumerate(ends, start = 1):
    # guard: a blank line holds no value
    if _BLANK_LINE_RE.fullmatch(text, start, end) is not None:
      raise DataParseError("a blank line is not allowed in JSON Lines", line = line)
    parser = JsonParser(text, JsonDialect.JSON, start = start, end = end, first_line = line)
    documents.append(( line, parser.parse() ))
    start = after

  # the documents in file order
  return documents


# ----------------------------------------------------------------------------------------
def _skip_blanks(text: str, pos: int, end: int | None = None) -> int:
  """
  Skip the spaces and tabs that start at an offset.

  Args:
    text: Text to read.
    pos: Offset to skip from.
    end: Offset the span ends at, None for the end of the text.

  Returns:
    The offset of the first character that is neither a space nor a tab, or the end of the span.
  """

  # the first character that is neither a space nor a tab, or the end of the span
  stop = len(text) if end is None else end
  found = _NON_BLANK_RE.search(text, pos, stop)
  return stop if found is None else found.start()


# ----------------------------------------------------------------------------------------
def _decode_quoted(raw: str) -> str:
  """
  Turn a quoted YAML scalar or TOML string into the text it holds.

  Args:
    raw: The scalar or string as written, with its quotes.

  Returns:
    The text between the quotes, with escapes resolved in a double-quoted scalar or a basic string and a doubled
    single quote collapsed in a single-quoted scalar.
  """

  # a single-quoted YAML scalar and a literal TOML string hold their text as written, a doubled quote aside
  quote, body = raw[0], raw[1:-1]
  if quote == _YAML_SINGLE_QUOTE:
    return body.replace(_YAML_SINGLE_QUOTE * 2, _YAML_SINGLE_QUOTE)

  # a double-quoted scalar and a basic string resolve their escapes
  return _QUOTED_ESCAPE_RE.sub(_resolve_escape, body)


# ----------------------------------------------------------------------------------------
def _resolve_escape(escape: re.Match[str]) -> str:
  """
  Turn one escape of a double-quoted YAML scalar or a basic TOML string into the character it stands for.

  Args:
    escape: Match of the escape.

  Returns:
    The character the escape stands for, or the escape as written when its code is beyond the last code point.
  """

  # an escaped character stands for its named counterpart, or for itself
  if ( char := escape[_ESCAPE_CHAR_GROUP] ) is not None:
    return _QUOTED_ESCAPES.get(char, char)

  # guard: a code beyond the last code point names no character and stays as written
  code = int("".join(escape[group] or "" for group in _ESCAPE_CODE_GROUPS), _HEX_BASE)
  if code > _MAX_CODE_POINT:
    return escape.group()
  return chr(code)


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class TomlAssignment:
  """
  Key-value pair of a TOML text located by character offsets and a line.

  Attributes:
    line: 1-based line of the key.
    key_end: Offset right after the key.
    equals: Offset of the equals sign.
    value_start: Offset of the value's first character.
    path: Parts of the key, with their quotes removed and escapes resolved.
    value_end: Offset right after the value's last character.
  """

  # Line of the key
  line: int

  # Offset right after the key, of the equals sign, and of the value's first character
  key_end: int
  equals: int
  value_start: int

  # Parts of the key, with their quotes removed and escapes resolved
  path: tuple[str, ...] = ()

  # Offset right after the value's last character
  value_end: int = 0


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class TomlHeader:
  """
  Table header of a TOML text located by a line.

  Attributes:
    line: 1-based line of the header's opening bracket.
    path: Keys of the table's name, with their quotes removed and escapes resolved.
    is_array: Whether the header opens an element of an array of tables.
  """

  # Line of the header's opening bracket
  line: int

  # Keys of the table's name, with their quotes removed and escapes resolved
  path: tuple[str, ...]

  # Whether the header opens an element of an array of tables
  is_array: bool


# ----------------------------------------------------------------------------------------
class TomlScanner:
  """
  Scanner of the structure of a TOML text, located by character offsets and lines.

  Answers where the comments, key-value pairs and table headers of one text stand, and which lines sit inside
  brackets, without reading the values.
  """

  def __init__(self, text: str) -> None:
    """
    Locate the structure of a TOML text so it can be queried.

    Args:
      text: Whole text of the file.
    """

    # the text and its lines
    self._text: str = text
    self._lines: _LineMap = _LineMap(text)

    # the comments, key-value pairs and table headers found, in file order
    self._comment_spans: list[tuple[int, int]] = []
    self._assignments: list[TomlAssignment] = []
    self._headers: list[TomlHeader] = []

    # the brackets of arrays and inline tables, as offsets with a depth change, and the spans of multi-line strings
    self._brackets: list[tuple[int, int]] = []
    self._string_spans: list[tuple[int, int]] = []

    # the whole text is scanned once, up front; a text nested too deeply to scan is the reader's to report
    # limit: nesting depth is bounded by the interpreter's recursion limit, an explicit stack if a real file
    # ever nests that deep
    try:
      self._scan()
    except RecursionError:
      # the brackets of a text scanned only in part give no depths
      self._brackets.clear()

  def parse_error(self) -> tuple[int, str] | None:
    """
    Report the parse error of the text, if the standard TOML reader rejects it.

    Guarantees:
      - None exactly when the standard TOML reader accepts the text; otherwise the line the reader names, the
        last line of the text when it names the end of the document, and its message without the place.

    Returns:
      The 1-based line and the message of the error, None when the text parses.
    """

    # Contract:
    # None exactly when the standard TOML reader accepts the text; otherwise the line the reader names, the last
    # line of the text when it names the end of the document, and its message without the place.

    # Domain(datatool.data-discipline):
    # # Which line a TOML parse finding names
    # A `.toml` file is read by the standard TOML reader. A text it rejects is reported on the line the reader
    # names as the place of the error. When the reader names the end of the document instead, as for an array
    # or a multi-line string that is never closed, the finding stands on the last line of the file. Lines are
    # editor lines: a line feed ends a line, and the line feed after the last line starts no new one. The
    # message is the reader's, without the line and column it already named.

    # a text the reader accepts has no error
    try:
      tomllib.loads(self._text)
    except tomllib.TOMLDecodeError as error:
      message = str(error)
      place = _TOML_PLACE_RE.search(message)
      line = int(place.group(1)) if place is not None and place.group(1) is not None else self._last_line()
      return line, _TOML_PLACE_RE.sub("", message)
    except RecursionError:
      return self._last_line(), _TOO_DEEP
    return None

  def comment_spans(self) -> list[tuple[int, int]]:
    """
    Return the spans of the comments of the text.

    Guarantees:
      - Every comment of a text the TOML reader accepts, in file order, from its hash to the end of its line,
        the line end excluded; a hash inside any kind of string is never a comment.

    Returns:
      The start and end offsets of each comment.
    """

    # Contract:
    # Every comment of a text the TOML reader accepts, in file order, from its hash to the end of its line,
    # the line end excluded; a hash inside any kind of string is never a comment.

    # Domain(datatool.marker-grammar):
    # # Where a TOML comment starts
    # A comment in a `.toml` file starts at a hash that stands outside every string and runs to the end of its
    # line. A hash inside a basic string, a literal string, or a multi-line string of either kind is part of
    # the string. A comment may follow a value on the same line or stand on a line of its own, inside a
    # multi-line array or inline table as well.

    # the spans found by the scan
    return self._comment_spans

  def assignments(self) -> list[TomlAssignment]:
    """
    Return the key-value pairs of the text.

    Guarantees:
      - Every key-value pair of a text the TOML reader accepts, in file order: those of the top level and of
        tables, and those inside inline tables at any depth.

    Returns:
      The located pairs.
    """

    # Contract:
    # Every key-value pair of a text the TOML reader accepts, in file order: those of the top level and of
    # tables, and those inside inline tables at any depth.

    # the pairs found by the scan
    return self._assignments

  def headers(self) -> list[TomlHeader]:
    """
    Return the table headers of the text.

    Guarantees:
      - Every table and array-of-tables header of a text the TOML reader accepts, in file order, with the line of
        its opening bracket and the keys of its name, quotes removed and escapes resolved.

    Returns:
      The located headers, in file order.
    """

    # Contract:
    # Every table and array-of-tables header of a text the TOML reader accepts, in file order, with the line
    # of its opening bracket and the keys of its name, quotes removed and escapes resolved.

    # the headers found by the scan
    return self._headers

  def nesting(self) -> dict[int, int]:
    """
    Return the bracket depth of every line that starts inside brackets.

    Guarantees:
      - Every line that starts inside an array or an inline table, and outside a multi-line string, mapped to
        the number of brackets open at its start, one fewer when its first character closes a bracket.

    Returns:
      The depth of each such line, keyed by its 1-based line.
    """

    # Contract:
    # Every line that starts inside an array or an inline table, and outside a multi-line string, mapped to the
    # number of brackets open at its start, one fewer when its first character closes a bracket.

    # lines that start inside a multi-line string hold string content, never structure
    inside_strings = self.string_lines()

    # walk the lines, counting the brackets opened before each one starts
    depths: dict[int, int] = {}
    depth = 0
    seen = 0
    for line, ( start, end ) in enumerate(self._lines.spans(), start = 1):
      while seen < len(self._brackets) and self._brackets[seen][0] < start:
        depth += self._brackets[seen][1]
        seen += 1
      if depth > 0 and line not in inside_strings:
        is_closing = self._text[start:end].lstrip(_BLANKS).startswith(_CLOSING_BRACKETS)
        depths[line] = depth - 1 if is_closing else depth

    # the depth of each line inside brackets
    return depths

  def string_spans(self) -> list[tuple[int, int]]:
    """
    Return the spans of the multi-line strings of the text.

    Guarantees:
      - Every multi-line basic or literal string of a text the TOML reader accepts, in file order, from its first
        opening quote to right after its last closing quote; one written on a single line included.

    Returns:
      The start and end offsets of each multi-line string.
    """

    # Contract:
    # Every multi-line basic or literal string of a text the TOML reader accepts, in file order, from its first
    # opening quote to right after its last closing quote; one written on a single line included.

    # the spans found by the scan, as a copy the caller may change
    return list(self._string_spans)

  def string_lines(self) -> set[int]:
    """
    Return the lines that start inside a multi-line string.

    Guarantees:
      - Every line after the opening line of a multi-line basic or literal string, up to and including the line
        its closing quotes stand on; a multi-line string written on one line gives none.

    Returns:
      The 1-based lines whose start belongs to the content of a multi-line string.
    """

    # Contract:
    # Every line after the opening line of a multi-line basic or literal string, up to and including the line
    # its closing quotes stand on; a multi-line string written on one line gives none.

    # the lines after the opening line of each string, through its closing line
    return {
      line for start, end in self._string_spans
      for line in range(self._lines.line_of(start) + 1, self._lines.line_of(end - 1) + 1)
    }

  def _last_line(self) -> int:
    """
    Return the line of the last character of the text.

    Returns:
      The 1-based line, so a final line feed starts no new line.
    """

    # the line of the last character, so a final line feed starts no new line
    return self._lines.line_of(max(len(self._text) - 1, 0))

  def _scan(self) -> None:
    """
    Locate every comment, table header and key-value pair of the text.
    """

    # walk the statements: a comment, a table header or a key-value pair, each up to the end of its line
    pos = 0
    while ( pos := _skip_blanks(self._text, pos) ) < len(self._text):
      char = self._text[pos]
      if char in _TOML_LINE_BREAKS:
        pos += 1
        continue
      if char == _HASH:
        pos = self._read_comment(pos)
        continue
      pos = self._read_header(pos) if char == _TOML_ARRAY_OPEN else self._read_assignment(pos)
      pos = self._finish_line(pos)

  def _finish_line(self, pos: int) -> int:
    """
    Finish the statement read so far and find where the next one starts.

    Args:
      pos: Offset right after the statement read so far.

    Returns:
      The offset of the start of the next line, or the end of the text.
    """

    # a comment may close the line
    pos = _skip_blanks(self._text, pos)
    if self._text.startswith(_HASH, pos):
      pos = self._read_comment(pos)

    # the next statement starts on the next line, past anything the scan cannot follow
    line_end = self._text.find(_LF, pos)
    return len(self._text) if line_end < 0 else line_end + 1

  def _read_header(self, pos: int) -> int:
    """
    Read the table header that starts at an offset and record it.

    Args:
      pos: Offset of the header's opening bracket.

    Returns:
      The offset right after the header, or where the reading stopped when the header is malformed.
    """

    # a doubled bracket opens an element of an array of tables
    is_array = self._text.startswith(_TOML_ARRAY_HEADER_OPEN, pos)
    opener, closer = ( _TOML_ARRAY_HEADER_OPEN, _TOML_ARRAY_HEADER_CLOSE ) if is_array else ( _TOML_ARRAY_OPEN,
      _TOML_ARRAY_CLOSE )
    path, end = self._read_key(pos + len(opener))

    # guard: a header names a table
    if not path:
      return end
    self._headers.append(TomlHeader(line = self._lines.line_of(pos), path = path, is_array = is_array))

    # the closing bracket ends the header
    end = _skip_blanks(self._text, end)
    return end + len(closer) if self._text.startswith(closer, end) else end

  def _read_assignment(self, pos: int) -> int:
    """
    Read the key-value pair that starts at an offset and record it.

    Args:
      pos: Offset of the key's first character.

    Returns:
      The offset right after the value, or where the reading stopped when no pair stands there.
    """

    # guard: a pair starts with its key
    path, key_end = self._read_key(pos)
    if not path:
      return pos

    # guard: the key and its value are joined by an equals sign
    equals = _skip_blanks(self._text, key_end)
    if not self._text.startswith(_TOML_EQUALS, equals):
      return equals

    # the pair is recorded before its value is read, so pairs stand in file order, and learns where its value ends
    # once it is read
    value_start = _skip_blanks(self._text, equals + 1)
    index = len(self._assignments)
    self._assignments.append(TomlAssignment(
      line = self._lines.line_of(pos), key_end = key_end, equals = equals, value_start = value_start, path = path,
    ))
    value_end = self._read_value(value_start)
    self._assignments[index] = replace(self._assignments[index], value_end = value_end)
    return value_end

  def _read_key(self, pos: int) -> tuple[tuple[str, ...], int]:
    """
    Read a key, dotted or not, that starts at an offset.

    Args:
      pos: Offset of the key's first character.

    Returns:
      The parts of the key with quotes removed and escapes resolved, none when no key stands there, with the
      offset right after the last part.
    """

    # walk the dotted parts of the key: bare words and quoted strings
    parts: list[str] = []
    end = pos
    while True:
      start = _skip_blanks(self._text, end)
      if self._text.startswith(_TOML_MULTILINE_QUOTES, start):
        break
      if self._text.startswith(( _TOML_BASIC_QUOTE, _TOML_LITERAL_QUOTE ), start):
        part_end = self._read_string(start)
        parts.append(_decode_quoted(self._text[start:part_end]))
      elif ( bare := _TOML_BARE_KEY_RE.match(self._text, start) ) is not None:
        part_end = bare.end()
        parts.append(bare.group())
      else:
        break
      end = part_end

      # a dot brings the next part
      dot = _skip_blanks(self._text, end)
      if not self._text.startswith(_TOML_DOT, dot):
        break
      end = dot + 1

    # the parts with the offset right after the last one
    return tuple(parts), end

  def _read_value(self, pos: int) -> int:
    """
    Read the value that starts at an offset.

    Args:
      pos: Offset of the value's first character.

    Returns:
      The offset right after the value, or where the reading stopped when it cannot be followed.
    """

    # strings, over several lines or on one
    if self._text.startswith(_TOML_MULTILINE_QUOTES, pos):
      return self._read_multiline_string(pos)
    if self._text.startswith(( _TOML_BASIC_QUOTE, _TOML_LITERAL_QUOTE ), pos):
      return self._read_string(pos)

    # an array holds values, an inline table holds key-value pairs
    if self._text.startswith(_TOML_ARRAY_OPEN, pos):
      return self._read_brackets(pos, _TOML_ARRAY_CLOSE, self._read_value)
    if self._text.startswith(_TOML_TABLE_OPEN, pos):
      return self._read_brackets(pos, _TOML_TABLE_CLOSE, self._read_assignment)

    # a bare value: a number, a boolean or a date, with the space between a date and its time
    date = _TOML_DATE_BEFORE_TIME_RE.match(self._text, pos)
    pos = pos if date is None else date.end()
    bare = _TOML_BARE_VALUE_RE.match(self._text, pos)
    return pos if bare is None else bare.end()

  def _read_brackets(self, pos: int, closer: str, read_item: Callable[[int], int]) -> int:
    """
    Read the items of an array or an inline table up to its closing bracket.

    Args:
      pos: Offset of the opening bracket.
      closer: Closing bracket the collection ends with.
      read_item: Reader of one item, taking the offset the item starts at and returning the offset right after it.

    Returns:
      The offset right after the closing bracket, or where the reading stopped when the bracket is never closed.
    """

    # the opening bracket deepens the lines after it
    self._brackets.append(( pos, 1 ))

    # walk the items, the separators, comments and line breaks between them
    idx = pos + 1
    while ( idx := self._skip_space(idx) ) < len(self._text):
      if self._text.startswith(closer, idx):
        self._brackets.append(( idx, -1 ))
        return idx + 1
      if self._text.startswith(_COMMA, idx):
        idx += 1
        continue

      # guard: an item the scan cannot read stops it
      if ( after := read_item(idx) ) == idx:
        break
      idx = after

    # a bracket that is never closed ends the scan of its value
    return idx

  def _read_string(self, pos: int) -> int:
    """
    Read the single-line string that starts at an offset.

    Args:
      pos: Offset of the opening quote.

    Returns:
      The offset right after the closing quote, or where the string stops when it is never closed.
    """

    # walk the string up to its closing quote, past escapes in a basic string
    quote = self._text[pos]
    idx = pos + 1
    while idx < len(self._text):
      char = self._text[idx]
      if char == quote:
        return idx + 1

      # guard: a string on one line ends at the line end even when it is never closed
      if char == _LF:
        return idx
      idx += 2 if char == _BACKSLASH and quote == _TOML_BASIC_QUOTE else 1

    # a string the text ends inside
    return len(self._text)

  def _read_multiline_string(self, pos: int) -> int:
    """
    Read the multi-line string that starts at an offset and record its span.

    Args:
      pos: Offset of the opening quotes.

    Returns:
      The offset right after the closing quotes, or the end of the text when they are missing.
    """

    # walk the string up to its closing quotes, past escapes in a basic string
    quotes = self._text[pos:pos + _TOML_QUOTE_LENGTH]
    idx = pos + _TOML_QUOTE_LENGTH
    end = len(self._text)
    while idx < len(self._text):
      if self._text.startswith(quotes, idx):
        # up to two more quotes right before the closing ones belong to the string
        end = idx + _TOML_QUOTE_LENGTH
        while end < len(self._text) and self._text[end] == quotes[0] and end - idx < _TOML_QUOTE_LENGTH + \
            _TOML_EXTRA_QUOTES:
          end += 1
        break
      idx += 2 if self._text[idx] == _BACKSLASH and quotes[0] == _TOML_BASIC_QUOTE else 1

    # the span keeps the lines inside the string apart from the structure
    self._string_spans.append(( pos, end ))
    return end

  def _read_comment(self, pos: int) -> int:
    """
    Read the comment that starts at an offset and record it.

    Args:
      pos: Offset of the hash.

    Returns:
      The offset of the end of the comment's line, the line end excluded.
    """

    # a comment runs to the end of its line
    line_end = _NEWLINE_RE.search(self._text, pos)
    end = len(self._text) if line_end is None else line_end.start()
    self._comment_spans.append(( pos, end ))
    return end

  def _skip_space(self, pos: int) -> int:
    """
    Skip the blanks, line breaks and comments that start at an offset, recording each comment.

    Args:
      pos: Offset to skip from.

    Returns:
      The offset of the next character that is none of them.
    """

    # alternate blanks, line breaks and comments until something else stands
    while ( pos := _skip_blanks(self._text, pos) ) < len(self._text):
      if self._text[pos] in _TOML_LINE_BREAKS:
        pos += 1
      elif self._text[pos] == _HASH:
        pos = self._read_comment(pos)
      else:
        break
    return pos


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class YamlKey:
  """
  Key of a block mapping of a YAML text, located by a line and a column.

  Attributes:
    line: 1-based line of the key.
    indent: 0-based column of the key's first character.
    path: Keys of the mappings the key stands in, outermost first, ending with the key itself.
  """

  # Line of the key
  line: int

  # Column of the key's first character
  indent: int

  # Keys of the mappings the key stands in, outermost first, ending with the key itself
  path: tuple[str, ...]


# ----------------------------------------------------------------------------------------
class YamlScanner:
  """
  Scanner of the structure of a YAML text, located by character offsets and lines.

  Answers where the comments and the keys of block mappings of one text stand, without reading the values. A
  text it cannot follow gives no comments and no keys.
  """

  def __init__(self, text: str) -> None:
    """
    Locate the structure of a YAML text so it can be queried.

    Args:
      text: Whole text of the file.
    """

    # the text and the content of its lines
    self._text: str = text
    self._lines: _LineMap = _LineMap(text)
    self._spans: list[tuple[int, int]] = self._lines.spans()

    # the comments and the keys of block mappings found, in file order
    self._comment_spans: list[tuple[int, int]] = []
    self._keys: list[YamlKey] = []

    # the keys and sequence entries that hold the current line, as columns with the key or None for an entry
    self._owners: list[tuple[int, str | None]] = []

    # the content lines of the block scalars found
    self._block_lines: set[int] = set()

    # whether the scan could follow the whole text
    self._is_followed: bool = True

    # the whole text is scanned once, up front
    self._scan()

  def is_followed(self) -> bool:
    """
    Tell whether the scan could follow the whole text.

    Guarantees:
      - False when the text holds a quoted scalar or a flow collection that is never closed or is followed on its
        closing line by anything but blanks and a comment, an explicit key, or a tab in the indentation of a line
        with content; True otherwise. The scan never raises, whatever the text.

    Returns:
      Whether the comments and the keys of the text are known.
    """

    # Contract:
    # False when the text holds a quoted scalar or a flow collection that is never closed or is followed on
    # its closing line by anything but blanks and a comment, an explicit key, or a tab in the indentation of a
    # line with content; True otherwise. The scan never raises, whatever the text.

    # Domain(datatool.data-discipline):
    # # When a YAML file gets only the line checks
    # The data checker never reports a YAML file as unparseable: YAML syntax is the external linter's. Its own
    # reading of a YAML file follows block mappings, block sequences, block scalars, quoted scalars and flow
    # collections. A file it cannot follow, because a quoted scalar or a flow collection is never closed or
    # has text other than a comment after it on its closing line, an explicit `?` key stands in it, or a
    # line's indentation holds a tab, gets only the checks that read lines alone: tabs, trailing whitespace,
    # the file's end, line length and the tool directive.

    # the verdict of the scan
    return self._is_followed

  def comment_spans(self) -> list[tuple[int, int]]:
    """
    Return the spans of the comments of the text.

    Guarantees:
      - Every comment of a text the scan follows, in file order, from its hash to the end of its line, the line
        end excluded; nothing for a text it cannot follow. A hash inside a quoted scalar, a block scalar or a
        plain scalar is never a comment.

    Returns:
      The start and end offsets of each comment.
    """

    # Contract:
    # Every comment of a text the scan follows, in file order, from its hash to the end of its line, the line
    # end excluded; nothing for a text it cannot follow. A hash inside a quoted scalar, a block scalar or a
    # plain scalar is never a comment.

    # Domain(datatool.marker-grammar):
    # # Where a YAML comment starts
    # A comment in a YAML file starts at a hash that stands at the start of a line's content or right after a
    # space or a tab, and runs to the end of the line. A hash inside a single- or double-quoted scalar, inside
    # the content of a literal or folded block scalar, or glued to the text of a plain scalar is part of the
    # scalar. The header line of a block scalar may carry a comment after its indicators, and a comment may
    # stand between the items of a flow collection.

    # the spans found by the scan, none for a text it could not follow
    return self._comment_spans if self._is_followed else []

  def list_keys(self) -> list[YamlKey]:
    """
    Return the keys of the block mappings of the text.

    Guarantees:
      - Every key of a block mapping in a text the scan follows, in file order, with the keys of the mappings
        that hold it; nothing for a text it cannot follow. A flow collection is one value: no key inside it is
        listed.

    Returns:
      The located keys.
    """

    # Contract:
    # Every key of a block mapping in a text the scan follows, in file order, with the keys of the mappings
    # that hold it; nothing for a text it cannot follow. A flow collection is one value: no key inside it is
    # listed.

    # Domain(datatool.marker-grammar):
    # # Which key path a YAML key has
    # A key of a YAML block mapping is named by the keys of the mappings that hold it, outermost first, ending
    # with its own key, quotes removed and escapes resolved. A sequence adds nothing to the path: every key of
    # a mapping that is an item of the sequence `items` has a path that starts with `items`. A flow mapping or
    # flow sequence is a single value of the key that holds it, and the keys written inside it have no path
    # of their own. A document start marker starts the paths afresh.

    # the keys found by the scan, none for a text it could not follow
    return self._keys if self._is_followed else []

  def block_scalar_lines(self) -> set[int]:
    """
    Return the content lines of the block scalars of the text.

    Guarantees:
      - Every line of a literal or folded block scalar in a text the scan follows, from the first line after its
        header through the last line of its content that is not blank, blank lines between included; the header
        line and blank lines after the content are not included; nothing for a text the scan cannot follow.

    Returns:
      The 1-based lines that hold the content of a block scalar.
    """

    # Contract:
    # Every line of a literal or folded block scalar in a text the scan follows, from the first line after its
    # header through the last line of its content that is not blank, blank lines between included; the header
    # line and blank lines after the content are not included; nothing for a text the scan cannot follow.

    # the lines found by the scan, none for a text it could not follow
    return self._block_lines if self._is_followed else set()

  def _scan(self) -> None:
    """
    Locate every comment and key of the text, stopping at a structure it cannot follow.
    """

    # walk the lines; a node over several lines moves the walk past all of them
    idx = 0
    while idx < len(self._spans) and self._is_followed:
      idx = self._read_line(idx)

  def _read_line(self, idx: int) -> int:
    """
    Read the line at an index together with the node that starts on it.

    Args:
      idx: 0-based index of the line.

    Returns:
      The index of the first line after the node.
    """

    # guard: a line of blanks holds nothing
    start, end = self._spans[idx]
    indent_end = _skip_blanks(self._text, start, end)
    if indent_end == end:
      return idx + 1

    # guard: a line of content indented with a tab cannot be followed
    if self._text[indent_end] != _HASH and _TAB in self._text[start:indent_end]:
      return self._fail()

    # a line that opens with a hash is a comment
    if self._text[indent_end] == _HASH:
      self._comment_spans.append(( indent_end, end ))
      return idx + 1

    # a document marker starts the key paths afresh; a document start may carry the document's node
    if indent_end == start and self._is_document_marker(start, end):
      self._owners.clear()
      if self._text.startswith(_YAML_DOCUMENT_START, start):
        return self._read_value(idx, start + _YAML_MARKER_LENGTH, owner = -1)
      self._scan_tail(start + _YAML_MARKER_LENGTH, end)
      return idx + 1

    # a directive is a line of its own
    if indent_end == start and self._text.startswith(_YAML_DIRECTIVE, start):
      self._scan_tail(start, end)
      return idx + 1

    # anything else is a node of the block structure
    return self._read_node(idx, indent_end)

  def _read_node(self, idx: int, pos: int) -> int:
    """
    Read the block node whose content starts at an offset of a line.

    Args:
      idx: 0-based index of the line.
      pos: Offset of the first character of the line's content.

    Returns:
      The index of the first line after the node.
    """

    # sequence entries, any number of them on one line, each holding what follows it
    start, end = self._spans[idx]
    owner = pos - start - 1
    while self._text.startswith(_YAML_ENTRY, pos) and self._is_separated(pos + 1, end):
      self._open_entry(pos - start)
      owner = pos - start
      pos = _skip_blanks(self._text, pos + 1, end)

      # guard: an entry with nothing after it on its line holds the lines below
      if pos == end:
        return idx + 1

    # guard: an explicit key or a value without one is a structure the scan does not follow
    if self._text.startswith(( _YAML_EXPLICIT_KEY, _YAML_COLON ), pos) and self._is_separated(pos + 1, end):
      return self._fail()

    # guard: a node that is no key is a value
    key_pos = self._skip_properties(pos, end)
    if ( found := self._find_key(key_pos, end) ) is None:
      return self._read_value(idx, pos, owner = owner)

    # a key opens a mapping entry whose value follows its colon
    key, colon = found
    self._open_key(idx + 1, key_pos - start, key)
    return self._read_value(idx, colon + 1, owner = key_pos - start)

  def _find_key(self, pos: int, end: int) -> tuple[str, int] | None:
    """
    Find the key a block node starts with.

    Args:
      pos: Offset of the node's first character after its properties.
      end: Offset the line's content ends at.

    Returns:
      The text of the key with quotes removed and escapes resolved, with the offset of its colon; None when no
      character is left on the line or the node is a value.
    """

    # guard: properties that run to the line end leave no key
    if pos >= end:
      return None

    # a quoted key on its own line, followed by a colon
    if self._text.startswith(_YAML_QUOTES, pos):
      close = self._find_quote_end(pos)

      # guard: a quoted scalar that runs past its line is a value
      if close < 0 or close > end:
        return None
      colon = _skip_blanks(self._text, close, end)
      is_key = self._text.startswith(_YAML_COLON, colon) and self._is_separated(colon + 1, end)
      return ( _decode_quoted(self._text[pos:close]), colon ) if is_key else None

    # guard: an indicator opens some other node
    if self._text[pos] in _YAML_NON_KEY_STARTS:
      return None

    # a plain key runs up to the first colon followed by a blank or the line end
    for idx in range(pos, end):
      char = self._text[idx]
      if char == _HASH and self._text[idx - 1] in _BLANKS:
        break
      if char == _YAML_COLON and self._is_separated(idx + 1, end):
        return self._text[pos:idx].rstrip(_BLANKS), idx

    # a plain scalar with no such colon is a value
    return None

  def _read_value(self, idx: int, pos: int, *, owner: int) -> int:
    """
    Read the value that follows a key, an entry or a document start.

    Args:
      idx: 0-based index of the line.
      pos: Offset right after the indicator the value follows.
      owner: Column of the key or entry that holds the value, -1 for a document start.

    Returns:
      The index of the first line after the value.
    """

    # guard: no value on the line, past the properties, leaves it to the lines below
    end = self._spans[idx][1]
    pos = self._skip_properties(_skip_blanks(self._text, pos, end), end)
    if pos == end:
      return idx + 1

    # guard: a comment where the value would start
    if self._text[pos] == _HASH:
      self._comment_spans.append(( pos, end ))
      return idx + 1

    # a block scalar holds the lines below that are blank or indented as deep as its content
    if ( header := _YAML_BLOCK_SCALAR_RE.match(self._text, pos, end) ) is not None:
      self._scan_tail(header.end(), end)
      indicator = _YAML_INDENT_INDICATOR_RE.search(header.group())
      return self._skip_block_scalar(idx + 1, owner, None if indicator is None else owner + int(indicator.group()))

    # a quoted scalar and a flow collection may run over several lines
    if self._text.startswith(_YAML_QUOTES, pos):
      return self._finish_after(self._find_quote_end(pos))
    if self._text.startswith(_YAML_FLOW_OPENERS, pos):
      return self._finish_after(self._read_flow(pos))

    # a plain scalar or an alias, which continues on the lines indented deeper than its owner
    self._scan_tail(pos, end)
    return self._skip_plain_scalar(idx + 1, owner)

  def _finish_after(self, close: int) -> int:
    """
    Finish a quoted scalar or a flow collection that ends at an offset.

    Args:
      close: Offset right after the node, negative when it is never closed.

    Returns:
      The index of the first line after the node, or past the last line when it is never closed or anything but
      blanks and a comment follows it on its closing line.
    """

    # guard: a node that is never closed cannot be followed
    if close < 0:
      return self._fail()

    # guard: on the line the node closes on only blanks and a comment after a blank may follow it
    idx = self._lines.line_of(close - 1) - 1
    end = self._spans[idx][1]
    rest = _skip_blanks(self._text, close, end)
    if rest < end and not ( self._text[rest] == _HASH and rest > close ):
      return self._fail()

    # the comment after the node, when there is one
    if rest < end:
      self._comment_spans.append(( rest, end ))
    return idx + 1

  def _skip_plain_scalar(self, idx: int, owner: int) -> int:
    """
    Skip the lines that continue a plain scalar or an alias, recording the comments among them.

    Args:
      idx: 0-based index of the first line after the one the scalar starts on.
      owner: Column of the key or entry that holds the scalar, -1 for a document start.

    Returns:
      The index of the first line after the scalar.
    """

    # walk the lines that continue the scalar
    while idx < len(self._spans):
      start, end = self._spans[idx]
      content = _skip_blanks(self._text, start, end)
      if content == end:
        idx += 1
        continue

      # guard: a line indented no deeper than the owner, or a document marker, ends the scalar
      if content - start <= owner or self._is_document_marker(start, end):
        break

      # guard: a comment line ends the scalar
      if self._text[content] == _HASH:
        self._comment_spans.append(( content, end ))
        return idx + 1
      self._scan_tail(content, end)
      idx += 1

    # the first line after the scalar
    return idx

  def _skip_block_scalar(self, idx: int, owner: int, content_indent: int | None) -> int:
    """
    Skip the content lines of a block scalar, comment-like lines included.

    Args:
      idx: 0-based index of the first line after the scalar's header.
      owner: Column of the key or entry that holds the scalar, -1 for a document start.
      content_indent: Column the content is indented at when an indentation indicator gives it, None when the
        first line of content sets it.

    Returns:
      The index of the first line after the scalar.
    """

    # walk the lines of the scalar's content, comment-like lines included, remembering the last one with content
    first = idx
    last = idx - 1
    while idx < len(self._spans):
      start, end = self._spans[idx]
      content = _skip_blanks(self._text, start, end)
      if content == end:
        idx += 1
        continue

      # guard: a line indented no deeper than the owner, or a document marker, ends the scalar
      indent = content - start
      if indent <= owner or self._is_document_marker(start, end):
        break

      # without an indentation indicator the first line of content sets the content's indentation
      if content_indent is None:
        content_indent = indent

      # guard: a line indented less than the content ends the scalar
      if indent < content_indent:
        break
      last = idx
      idx += 1

    # the content lines run from the line after the header to the last one with content, as 1-based lines
    self._block_lines.update(range(first + 1, last + 2))
    return idx

  def _find_quote_end(self, pos: int) -> int:
    """
    Find the closing quote of the quoted scalar that starts at an offset.

    Args:
      pos: Offset of the opening quote.

    Returns:
      The offset right after the closing quote, -1 when the text ends inside the scalar.
    """

    # walk the scalar up to its closing quote, past escapes and doubled single quotes
    quote = self._text[pos]
    idx = pos + 1
    while idx < len(self._text):
      char = self._text[idx]
      if char == _BACKSLASH and quote == _YAML_DOUBLE_QUOTE:
        idx += 2
        continue
      if char == quote:
        if quote == _YAML_SINGLE_QUOTE and self._text.startswith(_YAML_SINGLE_QUOTE, idx + 1):
          idx += 2
          continue
        return idx + 1
      idx += 1

    # a scalar the text ends inside
    return -1

  def _read_flow(self, pos: int) -> int:
    """
    Read the flow collection that starts at an offset, recording the comments inside it.

    Args:
      pos: Offset of the opening bracket.

    Returns:
      The offset right after the closing bracket, -1 when the collection is never closed.
    """

    # walk the collection, counting its brackets, past quoted scalars and comments
    depth = 0
    idx = pos
    while idx < len(self._text):
      char = self._text[idx]
      if char in _YAML_FLOW_OPENERS:
        depth += 1
      elif char in _YAML_FLOW_CLOSERS:
        depth -= 1
        if depth == 0:
          return idx + 1
      elif char in _YAML_QUOTES and self._text[idx - 1] in _YAML_FLOW_SCALAR_LEADS:
        # guard: a quoted scalar that is never closed leaves the collection open
        if ( idx := self._find_quote_end(idx) ) < 0:
          return -1
        continue
      elif char == _HASH and self._text[idx - 1] in _YAML_COMMENT_LEADS:
        line_end = _NEWLINE_RE.search(self._text, idx)
        end = len(self._text) if line_end is None else line_end.start()
        self._comment_spans.append(( idx, end ))
        idx = end
        continue
      idx += 1

    # a collection the text ends inside
    return -1

  def _scan_tail(self, pos: int, end: int) -> None:
    """
    Record the comment that follows the content of a line.

    Args:
      pos: Offset the content of the line ends at, or the tail starts at.
      end: Offset the line's content ends at.
    """

    # a hash after a blank starts a comment that runs to the line end
    if ( comment := _YAML_TAIL_COMMENT_RE.search(self._text, pos, end) ) is not None:
      self._comment_spans.append(( comment.start(), end ))

  def _skip_properties(self, pos: int, end: int) -> int:
    """
    Skip the anchors and tags that start at an offset.

    Args:
      pos: Offset to skip from.
      end: Offset the line's content ends at.

    Returns:
      The offset of the first character after them and the blanks that follow.
    """

    # anchors and tags, each followed by blanks
    while ( prop := _YAML_PROPERTY_RE.match(self._text, pos, end) ) is not None:
      pos = _skip_blanks(self._text, prop.end(), end)
    return pos

  def _open_key(self, line: int, column: int, key: str) -> None:
    """
    Record a key of a block mapping and make it the holder of what follows.

    Args:
      line: 1-based line of the key.
      column: Column of the key's first character.
      key: Text of the key.
    """

    # the key closes every key and entry at its column or deeper, and is held by what remains
    while self._owners and self._owners[-1][0] >= column:
      self._owners.pop()
    path = ( *( owner for _, owner in self._owners if owner is not None ), key )
    self._keys.append(YamlKey(line = line, indent = column, path = path))
    self._owners.append(( column, key ))

  def _open_entry(self, column: int) -> None:
    """
    Make a sequence entry the holder of what follows.

    Args:
      column: Column of the entry's dash.
    """

    # the entry closes everything deeper and the entry before it, but not a key at its column it is a value of
    while self._owners and (
      self._owners[-1][0] > column or ( self._owners[-1][0] == column and self._owners[-1][1] is None )
    ):
      self._owners.pop()
    self._owners.append(( column, None ))

  def _is_separated(self, pos: int, end: int) -> bool:
    """
    Tell whether an indicator that ends before an offset stands alone.

    Args:
      pos: Offset right after the indicator.
      end: Offset the line's content ends at.

    Returns:
      Whether a blank or the line end follows the indicator.
    """

    # an indicator stands alone when a blank or the line end follows it
    return pos >= end or self._text[pos] in _BLANKS

  def _is_document_marker(self, start: int, end: int) -> bool:
    """
    Tell whether a document marker starts a line.

    Args:
      start: Offset the line starts at.
      end: Offset the line's content ends at.

    Returns:
      Whether the line starts with a start or end marker, alone or followed by a blank.
    """

    # a marker at the start of a line, alone or followed by a blank
    return self._text.startswith(_YAML_DOCUMENT_MARKERS, start) and self._is_separated(
      start + _YAML_MARKER_LENGTH, end,
    )

  def _fail(self) -> int:
    """
    Stop the scan at a structure it cannot follow.

    Returns:
      The index past the last line, so no further line is read.
    """

    # the scan stops at the first structure it cannot follow
    self._is_followed = False
    return len(self._spans)


# ----------------------------------------------------------------------------------------
class CommentReader:
  """
  Reader of the comment lines of a text.

  Maps 1-based line numbers to the content of comment lines, with comment fences and decoration removed.
  """

  def __init__(self, text: str, language: str) -> None:
    """
    Prepare to read the comment lines of a text written in a language.

    Args:
      text: Text the comments are read from.
      language: Language of the file the text is read from; it decides which comment fences are recognised, and
        a language without comments gives no comment at all.
    """

    # the text the comments are read from, the opening fences of its comments, and the opening fences a reading
    # without context looks for in it
    self._text: str = text
    self._fence_open_re: re.Pattern[str] | None = _FENCE_OPEN_RES.get(language)
    self._loose_open_re: re.Pattern[str] | None = _LOOSE_OPEN_RES.get(language)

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

    # Domain(datatool.marker-grammar):
    # # What a comment line is in a data file
    # A comment line is a source line that holds comments and nothing else: everything on it, whitespace
    # aside, lies inside comments. So each line is judged by itself. A line comment, opened by a hash in
    # YAML and TOML or by two slashes in JSONC and JSON5, gives one line. A block comment of JSONC and
    # JSON5 over several lines gives one comment line per source line it spans, the first and the last
    # included even when they hold nothing but a fence, and a blank line inside the comment is an empty
    # comment line. When the first or the last line of a block comment over several lines also holds data,
    # only that line is no comment line, and the other lines of the comment still are. Two block comments
    # that stand alone on one line give one comment line, whose content is their contents joined by one
    # space.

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
        one space after the opening fence, the indentation shared by the inner lines and, in a block comment whose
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
    # one space after the opening fence, the indentation shared by the inner lines and, in a block comment
    # whose inner lines all open with one, the leading asterisk are removed; the rest is verbatim.
    # In a comment over several lines, a first line with nothing after the opening fence and a last line
    # with nothing before the closing fence yield no line.

    # Domain(datatool.marker-grammar):
    # # When a comment stands on lines of its own
    # A comment stands on lines of its own when nothing but whitespace comes before its opening fence on
    # its first line and nothing but whitespace after its end on its last line. Such a comment is a
    # construct of the layout in its own right: it takes a place among the entries around it. Its text
    # begins on the first of its lines that holds more than a fence and ends on the last such line, so a
    # first line with nothing after the opening fence and a last line with nothing before the closing fence
    # are no part of the text. A comment that shares its first or its last line with data has no lines of
    # its own at all.

    # where the line the comment begins on starts, and where the line it ends on stops
    first = self.line_of(start)
    line_end = self._ends[self.line_of(end) - 1]

    # guard: a comment sharing a line with data describes nothing by itself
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

    Serves the search for knowledge blocks in a file that cannot be parsed; it is no source of waivers.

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

    # Domain(datatool.marker-grammar):
    # # How comments are found in a file that cannot be parsed
    # The knowledge blocks of a file that cannot be parsed, or of a YAML file the checker's own reading cannot
    # follow, are looked for in a reading without context; the checker never takes a waiver from it. In YAML and TOML
    # every hash is taken as a possible comment that lasts to the end of its line; in JSONC and JSON5 every two
    # slashes are, and every opening block fence is taken as a possible comment that lasts to the first closing
    # fence. Such a reading cannot tell a real fence from one inside a string, so it must never lose a comment to a
    # false one: a possible comment that begins inside another one is read as well, and a line both of them cover
    # takes the content the inner one gives it. An opening block fence with no closing fence after it is no comment
    # that runs to the end of the file: only its own line, from the fence on, is read as a comment. The reading may
    # therefore name more comment lines than the file really holds, and never fewer. JSON and JSON Lines have no
    # comments, so nothing is read from them.

    # each layer of possible comments is read by itself, the outer ones first, so an inner one has the last word
    lines: dict[int, str] = {}
    for layer in self._find_loose_layers():
      lines.update(self.read_all_lines(layer))
    return lines

  def _find_loose_layers(self) -> list[list[tuple[int, int]]]:
    """
    Find every possible comment of the text, sorted into layers of comments that do not overlap.

    Returns:
      The layers, outermost first, each a list of start and end offsets in file order; a comment that begins
      inside one of an earlier layer stands in a later layer. Empty for a language without comments.
    """

    # guard: a language without comments has no possible comment
    if self._loose_open_re is None:
      return []

    # every opening fence is a possible comment: a line comment up to the end of its line, a block comment up to
    # its first closing fence, or to the end of its line
    spans: list[tuple[int, int]] = []
    for opener in self._loose_open_re.finditer(self._text):
      line_end = self._ends[self.line_of(opener.start()) - 1]
      found = self._text.find(_BLOCK_COMMENT_CLOSE, opener.end()) if opener.group() == _BLOCK_COMMENT_OPEN else -1
      spans.append(( opener.start(), found + len(_BLOCK_COMMENT_CLOSE) if found >= 0 else line_end ))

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
      no comment fence of the language.
    """

    # Domain(datatool.marker-grammar):
    # # What the content of a comment line is
    # The content of a comment line is its text without the decoration of the comment. The opening fence, a
    # hash or two slashes or the opening of a block comment with the second asterisk of one that opens with
    # two, and the closing fence of a block comment are removed. The first line loses at most one space after
    # the opening fence. Trailing whitespace is always dropped, a line that held only a fence is empty, and
    # everything else stays as written, a second-level mark the author wrote on purpose included: a hash
    # comment whose text is a heading keeps the heading's own hash.

    # the text of the span, fences included
    raw = self._text[start:end]

    # guard: a span that opens with no comment fence of the language holds no comment
    if self._fence_open_re is None or (opener := self._fence_open_re.match(raw)) is None:
      return []

    # the text after the opening fence, line by line; a line comment and an unterminated block comment have no
    # closing fence to drop
    is_block = raw.startswith(_BLOCK_COMMENT_OPEN)
    body = raw[opener.end():]
    parts = _NEWLINE_RE.split(_BLOCK_FENCE_CLOSE_RE.sub("", body) if is_block else body)
    return [ parts[0].removeprefix(" ").rstrip(), *self._strip_layout(parts[1:], is_starred = is_block) ]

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

    # Domain(datatool.marker-grammar):
    # # What is layout inside a comment over several lines
    # The lines of a block comment after its first one carry layout that is no part of their content. In a
    # block comment whose lines all open with an asterisk, blank lines aside, the asterisk is decoration:
    # each line loses its indentation, the asterisk and at most one space after it. When even one line opens
    # with something else, an asterisk is content, such as the mark of a list item, and stays. Lines without
    # that decoration lose the indentation they all share, blank lines aside, and a line indented deeper
    # keeps the difference.

    # the lines that hold text decide what is layout
    solid = [ part for part in parts if part.strip() ]

    # every such line opens with an asterisk: it goes with the indentation before it and one space after it
    if is_starred and solid and all(part.lstrip().startswith(_STAR) for part in solid):
      return [ _STAR_RE.sub("", part, count = 1).rstrip() for part in parts ]

    # otherwise the shared indentation goes, and a blank line is left empty
    indent = len(os.path.commonprefix([ part[:len(part) - len(part.lstrip())] for part in solid ]))
    return [ part[indent:].rstrip() for part in parts ]


def yaml_line_text(text: str) -> str:
  """
  Turn every line end of a YAML text that the YAML parser counts into a line feed.

  Gives the text in which a line ends exactly where the YAML parser ends it. A carriage return no line feed
  follows, the next-line character and the unicode line and paragraph separators end a line besides a line feed;
  a carriage return before a line feed stays.

  Guarantees:
    - Each replaced character becomes one line feed, so the length of the text and the offset of every other
      character stay.

  Args:
    text: Text of a YAML file.

  Returns:
    The text with the extra line ends turned into line feeds.
  """

  # Domain(datatool.lint-pipeline):
  # # Where a line of a YAML file ends
  # A YAML file is checked whatever its line ends, and every finding of both phases names the line the YAML
  # parser counts. Besides a line feed, with or without a carriage return before it, the parser ends a line at
  # a carriage return that stands alone, at the next-line character and at the unicode line and paragraph
  # separators, wherever they stand, inside a quoted string too. The plugin's own checks read every YAML file
  # as a copy in which each of these became a line feed; the external linter reads a file that holds one of
  # them as such a copy, and every other file as it is, where its count and the parser's already agree. So
  # both phases count the same lines and a waiver is looked for above the line a finding names. The file
  # itself is never changed. JSON, JSON Lines and TOML files keep the editor's count, where only a line feed
  # ends a line.

  # each extra line end becomes a line feed, one character for one, so every offset keeps its place
  return _YAML_EXTRA_LINE_END_RE.sub(_LF, text)


# ----------------------------------------------------------------------------------------
class DataSource:
  """
  Text of a data file with its lines, its comments and the structure its language gives it.

  Answers where an offset sits in the lines of the file. A file that cannot be parsed keeps its lines, gives
  no comment and carries the error instead of its structure. A YAML source follows the line ends of the YAML
  parser in its text, lines, line lookups and comments; the text of every other language is kept as given.

  Attributes:
    language: Language the file is written in.
    lines: Lines of the file without their terminators, split at the line ends of its language.
    comments: Reader of the comment lines of the file.
    error: Error that stopped the parsing, None for a file that parses and for every YAML file.
    json: Parsed document of a JSON, JSONC or JSON5 file, the line number and document of each line of a JSON
      Lines file, None otherwise.
    toml: Scanner of a TOML file that parses, None otherwise.
    yaml: Scanner of a YAML file, None otherwise.
  """

  def __init__(self, text: str, language: str) -> None:
    """
    Create the source of a data file from its text and language.

    A text that does not parse still gives a source, which keeps its lines, gives no comment and records the
    error. The text of a YAML file is taken with the line ends of the YAML parser; the text of any other language
    is taken as given.

    Args:
      text: Text of the file as it is on disk.
      language: Language the file is written in.
    """

    # the text of the file, a YAML text with the parser's line ends, read-only because the line starts below are
    # computed from it once, and the language it is written in
    self._text: str = yaml_line_text(text) if language == _YAML else text
    self.language: str = language

    # the lines without their terminators; the empty piece after the last terminator is no line
    self.lines: list[str] = _NEWLINE_RE.split(self._text)
    if not self.lines[-1]:
      self.lines.pop()

    # opt: the offset every line starts at is computed once — the text is fixed at construction
    self._starts: list[int] = [ 0, *( newline.end() for newline in _NEWLINE_RE.finditer(self._text) ) ]

    # the comment lines are read from the same text
    self.comments: CommentReader = CommentReader(self._text, language)

    # the structure, absent when the file does not parse, and the error that says why
    self.json: JsonDocument | list[tuple[int, JsonDocument]] | None = None
    self.toml: TomlScanner | None = None
    self.yaml: YamlScanner | None = None
    self.error: DataParseError | None = None
    try:
      self._parse()
    # a file that does not parse keeps its lines, and its comments are not read
    except DataParseError as error:
      self.error = error

  @property
  def text(self) -> str:
    """
    Text the source works on, fixed for the lifetime of the source.

    Notes:
      - For a YAML file it is the given text with the line ends of the YAML parser turned into line feeds, of the
        same length; for any other language it is the given text.
    """

    return self._text

  @property
  def comment_spans(self) -> list[tuple[int, int]]:
    """
    Start and end offsets of every comment of the file, in file order.

    Notes:
      - A file that cannot be parsed, a YAML file the scanner cannot follow and a language without comments
        give an empty list.
    """

    # Domain(datatool.lint-pipeline):
    # # Which comments the data check reads
    # The data check reads only the comments its own reading of a file locates. A JSON, JSONC, JSON5, JSON
    # Lines or TOML file that does not parse gets the parse finding and nothing else, so no comment of it is
    # read and no waiver of it silences anything; a YAML file the checker's reading cannot follow has no
    # comments either. Guessing comments from the raw text of such a file could take a fence inside a string
    # for a comment and let a false waiver silence a finding.

    # guard: a language without comments has none
    if self.language not in COMMENT_LANGUAGES:
      return []

    # the comments the structure of the file locates; a file without a structure has none
    if isinstance(self.json, JsonDocument):
      return self.json.comment_spans
    if self.toml is not None:
      return self.toml.comment_spans()
    if self.yaml is not None:
      return self.yaml.comment_spans()
    return []

  def comment_lines(self) -> dict[int, str]:
    """
    Give the lines that standalone comments stand on.

    Guarantees:
      - Only a comment that stands on lines of its own gives lines: nothing but whitespace before it on its first
        line and after it on its last line.
      - Such a comment gives every line it spans, a line that holds only a fence included with an empty content;
        a comment that shares its first or its last line with data gives none.
      - Each content carries no fence, no trailing whitespace and none of the comment's layout.
      - A file that cannot be parsed, and a YAML file the scanner cannot follow, give no line at all.

    Returns:
      The content of each such line by its 1-based line number.
    """

    # Contract:
    # Only a comment that stands on lines of its own gives lines: nothing but whitespace before it on its first
    # line and after it on its last line. Such a comment gives every line it spans, a line that holds only a
    # fence included with an empty content; a comment that shares its first or its last line with data gives
    # none. Each content carries no fence, no trailing whitespace and none of the comment's layout. A file
    # that cannot be parsed, and a YAML file the scanner cannot follow, give no line at all.

    # the comments that stand on lines of their own, read line by line
    standalone = [ ( start, end ) for start, end in self.comment_spans if self.comments.read_lines(start, end) ]
    return self.comments.read_all_lines(standalone)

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

  def _parse(self) -> None:
    """
    Read the structure of the text in its language.

    A YAML text is only located, never judged, so it raises nothing; a language with no structure to read leaves
    every structure attribute empty.

    Raises:
      DataParseError: If a text of the JSON family or of TOML does not parse.
    """

    # guard: YAML syntax is the external linter's; the scanner only locates the structure
    if self.language == _YAML:
      self.yaml = YamlScanner(self._text)
      return

    # guard: a TOML text is judged by the standard reader and located by the scanner
    if self.language == _TOML:
      scanner = TomlScanner(self._text)
      if ( failure := scanner.parse_error() ) is not None:
        raise DataParseError(failure[1], line = failure[0])
      self.toml = scanner
      return

    # guard: a JSON Lines text holds one document per line
    if self.language == _JSONL:
      self.json = parse_lines(self._text)
      return

    # the other files of the JSON family hold one document in their dialect
    if ( dialect := _JSON_DIALECTS.get(self.language) ) is not None:
      self.json = JsonParser(self._text, dialect).parse()
