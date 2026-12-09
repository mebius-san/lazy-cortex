#!/usr/bin/env python3

from __future__ import annotations

import argparse
import bisect
import datetime
import decimal
import hashlib
import json
import posixpath
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from data_syntax import TomlAssignment


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import data_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_syntax import (  # noqa: E402
  NODE_ARRAY,
  NODE_OBJECT,
  CommentReader,
  DataSource,
  JsonDocument,
  JsonNode,
  TomlHeader,
  TomlScanner,
  YamlScanner,
  yaml_line_text,
)


# The public names of the module: the verb's own classes, functions and wire keys.
__all__ = [
  "KEY_BLOCKS", "KEY_LINE", "KEY_LINES", "KEY_MARKER", "KEY_MARKERS",
  "BlockScanner", "BlocksRequest", "BlocksRequestError", "DataDocument", "answer_request", "main",
]


# One block of the answer: its marker id, header line, comment contents, symbol and owner digest.
_Block = dict[str, int | str | list[str] | None]

# One header a lossy read found: its marker id, line and content.
_Header = dict[str, int | str]

# The answer for one requested file.
_FileEntry = dict[str, bool | list[_Block] | list[_Header] | None]

# The whole answer of the verb.
_Answer = dict[str, dict[str, _FileEntry] | str | None]

# A run of comment lines a marker opened: the marker id, the header's 1-based line, the contents.
_Run = tuple[str, int, list[str]]

# A value the standard TOML reader gives.
# waiver: a recursive type alias names itself in a string, which is no magic literal
_TomlValue = str | int | float | bool | datetime.date | datetime.time | list["_TomlValue"] | dict[str, "_TomlValue"]


# Encoding of the request and of the owner digest.
_ENCODING = "utf-8"

# Encoding a source file is read in: UTF-8 with a leading byte order mark, when the file has one, left out.
_SOURCE_ENCODING = "utf-8-sig"

# Codec error handler that turns a byte that is not valid text into a replacement mark instead of failing.
_DECODE_LOSSY = "replace"

# The language of each file-name ending the plugin claims, compared without regard to case.
_LANGUAGES = {
  ".yaml": "yaml",
  ".yml": "yaml",
  ".json": "json",
  ".webmanifest": "json",
  ".jsonc": "jsonc",
  ".json5": "json5",
  ".jsonl": "jsonl",
  ".toml": "toml",
}

# The language whose lines are counted by its parser rather than by an editor.
_YAML = "yaml"

# The separator of a request path, the segment that leaves a directory, and the character no text holds.
_PATH_SEP = "/"
_PARENT_DIR = ".."
_NUL = "\x00"

# The end of a line as an editor counts it, and the separator of the keys of a symbol.
_NEWLINE_RE = re.compile(r"\r?\n")
_SYMBOL_SEP = "."

# The index of no entry: the parent of an entry at the top level.
_TOP = -1

# The quotes that open a JSON string, the words a JSON value may be, and a hexadecimal JSON5 number with its sign.
_QUOTES = ( '"', "'" )
_JSON_WORDS = frozenset({ "true", "false", "null" })
_HEX_RE = re.compile(r"([+-]?)0[xX]([0-9a-fA-F]+)")
_HEX_BASE = 16
_MINUS = "-"
_ZERO = "0"

# The punctuation of the canonical form of a JSON value.
_FORM_OBJECT = "{{{}}}"
_FORM_ARRAY = "[{}]"
_FORM_ITEM_SEP = ","
_FORM_KEY_SEP = ":"

# The separator of a line's depth from its text in the canonical form of a YAML entry, the mark of a line of a
# block scalar, and the separator of the lines.
_DEPTH_SEP = "\x1f"
_BLOCK_MARK = "|"
_LINE_SEP = "\n"

# The depth of the line of the key an entry starts with.
_KEY_DEPTH = 0

# The entry indicator of a YAML block sequence, the colon of a key whose value starts on the next line, and the
# depth a sequence written at the indentation of its key takes over that key.
_YAML_ENTRY_RE = re.compile(r"-(?:[ \t]|$)")
_YAML_COLON = ":"
_SEQUENCE_STEP = 0.5

# Request and answer keys of the wire shape.
_KEY_FILES = "files"
KEY_MARKERS = "markers"
_KEY_ERROR = "error"
_KEY_READABLE = "readable"
_KEY_PARSED = "parsed"
KEY_BLOCKS = "blocks"
_KEY_HEADERS = "headers"
KEY_MARKER = "marker"
KEY_LINE = "line"
KEY_LINES = "lines"
_KEY_CONTENT = "content"
_KEY_SYMBOL = "symbol"
_KEY_OWNER = "owner_digest"

# Exit codes of the verb: an answered request, and a request that cannot be answered as a whole.
_EXIT_OK = 0
_EXIT_FAILED = 1


# ----------------------------------------------------------------------------------------
@dataclass
class _Entry:
  """
  Entry of a data file that a comment can describe, located by lines.

  Attributes:
    path: Keys that name the entry, outermost first.
    start: 1-based line the entry starts on.
    end: 1-based line the entry ends on.
    parent: Index of the entry that holds it, -1 for an entry at the top level.
    form: Canonical form of the entry, the text its digest is taken from.
  """

  # Keys that name the entry, outermost first
  path: tuple[str, ...]

  # Lines the entry starts on and ends on
  start: int
  end: int

  # Index of the entry that holds it, the top level for none
  parent: int

  # Canonical form of the entry
  form: str = ""


# ----------------------------------------------------------------------------------------
@dataclass
class _TomlTable:
  """
  Table of a TOML file with the key-value pairs it holds.

  Attributes:
    entry: Index of the entry of the table's header.
    is_array: Whether the header opens an element of an array of tables.
    pairs: Canonical form of every pair of the table.
  """

  # Index of the entry of the header
  entry: int

  # Whether the header opens an element of an array of tables
  is_array: bool

  # The canonical form of every pair of the table
  pairs: list[str] = field(default_factory = list)


# ----------------------------------------------------------------------------------------
class _EntryReader:
  """
  Reader of the entries of a data file.

  Gives the entries a comment can describe, each with its place in the file and its canonical form, whatever the
  language of the file.
  """

  def __init__(self, source: DataSource) -> None:
    """
    Prepare to read the entries of a source.

    Args:
      source: Source of the file, read in its language.
    """

    # the source the entries are read from, and the entries found so far, each before the entries it holds
    self._source: DataSource = source
    self._entries: list[_Entry] = []

  def read_all(self) -> list[_Entry]:
    """
    Read every entry of the file.

    Returns:
      The entries in file order, each before the entries it holds; none for a language with no entries.
    """

    # each language has entries of its own kind
    if isinstance(self._source.json, JsonDocument):
      self._read_json(self._source.json.root, (), _TOP)
    elif self._source.toml is not None:
      self._read_toml(self._source.toml)
    elif self._source.yaml is not None:
      self._read_yaml(self._source.yaml)
    return self._entries

  def _read_json(self, node: JsonNode, path: tuple[str, ...], parent: int, key: str | None = None,
                 key_start: int | None = None) -> None:
    """
    Read the entry of a JSON value and the entries of the values inside it.

    Args:
      node: Value to read.
      path: Keys that lead to the value.
      parent: Index of the entry that holds the value.
      key: Key of the member the value is, None for an item and for the root.
      key_start: Offset of that key, None for an item and for the root.
    """

    # a member starts at its key and carries the key in its form; an item and the root are their value alone
    start = node.open_line if key_start is None else self._source.line_of(key_start)
    form = self._format_json(node)
    if key is not None:
      form = json.dumps(key) + _FORM_KEY_SEP + form
    index = len(self._entries)
    self._entries.append(_Entry(path = path, start = start, end = node.close_line, parent = parent, form = form))

    # the members and items the value holds are entries inside it
    for member in node.members:
      self._read_json(member.value, ( *path, member.key ), index, member.key, member.key_start)
    for item in node.items:
      self._read_json(item, path, index)

  def _format_json(self, node: JsonNode) -> str:
    """
    Return the canonical form of a JSON value.

    Args:
      node: Value to format.

    Returns:
      The form, the same for every spelling of an equal value and for every order of the members of an object.
    """

    # an object with its members in key order, an array with its items in their order
    if node.kind == NODE_OBJECT:
      members = sorted(node.members, key = lambda member: member.key)
      return _FORM_OBJECT.format(_FORM_ITEM_SEP.join(
        json.dumps(member.key) + _FORM_KEY_SEP + self._format_json(member.value) for member in members
      ))
    if node.kind == NODE_ARRAY:
      return _FORM_ARRAY.format(_FORM_ITEM_SEP.join(self._format_json(item) for item in node.items))

    # a string by its text, a literal word as it is, a number by its value
    value = node.value or ""
    if self._source.text[node.start] in _QUOTES:
      return json.dumps(value)
    if value in _JSON_WORDS:
      return value
    return self._format_number(value)

  @staticmethod
  def _format_number(text: str) -> str:
    """
    Return the canonical form of a JSON number.

    Args:
      text: Text of the number as written.

    Returns:
      The form, the same for every spelling of one value.
    """

    # a hexadecimal number is the integer it spells, any other one the decimal it spells
    if ( hexadecimal := _HEX_RE.fullmatch(text) ) is not None:
      number = decimal.Decimal(int(hexadecimal.group(2), _HEX_BASE))
      number = -number if hexadecimal.group(1) == _MINUS else number
    else:
      number = decimal.Decimal(text)

    # guard: a number that is not finite has no digits to trim
    if not number.is_finite():
      return str(number)

    # the digits with their trailing zeros moved into the exponent, so every spelling of one value gives one form
    sign, digits, exponent = number.as_tuple()
    shown = "".join(map(str, digits)).rstrip(_ZERO)
    # guard: every spelling of zero is one zero
    if not shown:
      return _ZERO
    return f"{_MINUS if sign else ''}{shown}e{int(exponent) + len(digits) - len(shown)}"

  def _read_toml(self, scanner: TomlScanner) -> None:
    """
    Read the entries of a TOML file.

    Args:
      scanner: Scanner of the file's text, which gives its headers and key-value pairs.
    """

    # the values of the file, and the pairs that stand in a table rather than inside the value of another pair
    data = tomllib.loads(self._source.text)
    pairs: list[TomlAssignment] = []
    for pair in scanner.assignments():
      if not pairs or pair.value_start >= pairs[-1].value_end:
        pairs.append(pair)

    # walk the headers and pairs in file order; a pair belongs to the table the last header before it opened
    statements: list[TomlHeader | TomlAssignment] = sorted([ *scanner.headers(), *pairs ],
                                                           key = lambda found: found.line)
    elements: dict[tuple[str, ...], int] = {}
    table: _TomlValue | None = data
    current: _TomlTable | None = None
    tables: list[_TomlTable] = []
    for statement in statements:
      # a header opens a table, or the next element of an array of tables with no element of its own arrays yet
      if isinstance(statement, TomlHeader):
        header = statement
        if header.is_array:
          elements = { path: count for path, count in elements.items()
                       if len(path) <= len(header.path) or path[:len(header.path)] != header.path }
          elements[header.path] = elements.get(header.path, 0) + 1
        table = self._resolve_table(data, header.path, elements)
        current = _TomlTable(entry = len(self._entries), is_array = header.is_array)
        tables.append(current)
        self._entries.append(_Entry(path = header.path, start = header.line, end = header.line, parent = _TOP))
        continue

      # a pair is an entry of its own and a part of the table that holds it
      pair = statement
      form = json.dumps(list(pair.path)) + _FORM_KEY_SEP + self._format_toml(self._find_value(table, pair.path))
      end = self._source.line_of(max(pair.value_end - 1, pair.value_start))
      prefix = () if current is None else self._entries[current.entry].path
      parent = _TOP if current is None else current.entry
      self._entries.append(_Entry(path = ( *prefix, *pair.path ), start = pair.line, end = end, parent = parent,
        form = form))
      if current is not None:
        current.pairs.append(form)
        self._entries[current.entry].end = max(self._entries[current.entry].end, end)

    # a header covers its own name and the pairs of its table
    for found in tables:
      entry = self._entries[found.entry]
      entry.form = json.dumps(list(entry.path)) + ( _FORM_ARRAY.format("") if found.is_array else "" ) \
        + _FORM_OBJECT.format(_FORM_ITEM_SEP.join(sorted(found.pairs)))

  @staticmethod
  def _resolve_table(data: dict[str, _TomlValue], path: tuple[str, ...],
                     elements: dict[tuple[str, ...], int]) -> _TomlValue | None:
    """
    Find the table of values a header names.

    Args:
      data: Values of the whole file.
      path: Keys of the header.
      elements: Count of the elements opened so far, by the keys of each array of tables.

    Returns:
      The table, or None when the values hold none under the header.
    """

    # walk the keys of the header; an array of tables gives the element the headers have opened so far
    node: _TomlValue = data
    for depth, key in enumerate(path, 1):
      # guard: a key the values do not hold
      if not isinstance(node, dict) or key not in node:
        return None
      node = node[key]
      if isinstance(node, list):
        # guard: an array with no element holds no table
        if not node:
          return None
        node = node[min(elements.get(path[:depth], len(node)), len(node)) - 1]
    return node

  @staticmethod
  def _find_value(table: _TomlValue | None, path: tuple[str, ...]) -> _TomlValue | None:
    """
    Find the value of a pair in the table that holds it.

    Args:
      table: Table the pair stands in, None when it is unknown.
      path: Dotted keys of the pair.

    Returns:
      The value, or None when the table holds none under the keys.
    """

    # walk the dotted keys of the pair
    node = table
    for key in path:
      # guard: a key the table does not hold
      if not isinstance(node, dict) or key not in node:
        return None
      node = node[key]
    return node

  @staticmethod
  def _format_toml(value: _TomlValue | None) -> str:
    """
    Return the canonical form of a TOML value.

    Args:
      value: Value to format, None for one that is absent.

    Returns:
      The form, the same for every order of the keys of a table.
    """

    # the values as JSON with keys sorted, dates and times by their type and their ISO text
    return json.dumps(value, sort_keys = True, ensure_ascii = False, default = _encode_moment)

  def _read_yaml(self, scanner: YamlScanner) -> None:
    """
    Read the entries of a YAML file.

    The entries are the keys of its block mappings and the items of its block sequences; an item takes the path of
    the key that holds its sequence.

    Args:
      scanner: Scanner of the file's text, which gives its comments, block scalars and keys.
    """

    # the lines with their comments blanked out, and the lines of block scalars, whose text is kept as written
    text = self._source.text
    clean = list(text)
    for start, end in scanner.comment_spans():
      clean[start:end] = " " * (end - start)
    lines = _NEWLINE_RE.split("".join(clean))
    block = scanner.block_scalar_lines()

    # the keys with their paths, and the items of block sequences, which take the path of the key that holds them;
    # a line may open several items, one inside the other
    anchors: list[tuple[int, int, tuple[str, ...] | None]] = [ ( key.line, key.indent, key.path )
                                                               for key in scanner.list_keys() ]
    for number, content in enumerate(lines, 1):
      column = self._indent_of(content)
      while number not in block and ( entry := _YAML_ENTRY_RE.match(content, column) ) is not None:
        anchors.append(( number, column, None ))
        column = entry.end() + self._indent_of(content[entry.end():])
    anchors.sort(key = lambda anchor: anchor[:2])

    # every key and item is an entry inside the innermost one before it that holds its line; a sequence written at
    # the column of its key is held by that key
    holders: list[tuple[int, int, bool]] = []
    for line, column, path in anchors:
      is_item = path is None
      end = self._find_yaml_end(lines, block, line, column, may_hold_items = not is_item)
      while holders and not ( self._entries[holders[-1][0]].end >= line
                              and ( holders[-1][1] < column or ( holders[-1][1] == column and is_item
                                                                 and not holders[-1][2] ) ) ):
        holders.pop()
      parent = holders[-1][0] if holders else _TOP
      self._entries.append(_Entry(
        path = ( self._entries[parent].path if parent != _TOP else () ) if path is None else path, start = line,
        end = end, parent = parent, form = self._format_yaml(lines, block, line, column, end),
      ))
      holders.append(( len(self._entries) - 1, column, is_item ))

  def _find_yaml_end(self, lines: list[str], block: set[int], line: int, indent: int, *,
                     may_hold_items: bool) -> int:
    """
    Find the last line of the entry of a YAML key or of a YAML sequence item.

    Args:
      lines: Lines of the text with the comments blanked out.
      block: 1-based lines that belong to block scalars.
      line: 1-based line of the key or of the item.
      indent: Column of the key, or of the item's dash.
      may_hold_items: Whether a sequence written at the entry's own column right under it belongs to it; true for
        a key, false for an item.

    Returns:
      The 1-based last line of the entry.
    """

    # limit: a flow collection whose closing bracket stands at the entry's column or left of it ends the entry
    # before that line, which yamllint's `indentation` rule already reports; a reading of the flow collection's
    # extent if a real file ever needs it

    # walk the lines after the key until one stands at its column or left of it; a sequence written at the key's
    # own column right under it is still its value
    end = line
    raw = self._source.lines
    is_compact = may_hold_items and lines[line - 1].rstrip().endswith(_YAML_COLON)
    for number in range(line + 1, len(lines) + 1):
      # a line of a block scalar belongs to the value whatever its indentation
      if number in block:
        end = number
        continue

      # a blank line extends nothing, a comment indented under the key is part of it
      if not lines[number - 1].strip():
        if number <= len(raw) and raw[number - 1].strip() and self._indent_of(raw[number - 1]) > indent:
          end = number
        continue

      # guard: content left of the key's column, or at it but for an item of the sequence the key holds, ends the
      # key's value
      column = self._indent_of(lines[number - 1])
      if column < indent or ( column == indent and not ( is_compact
                                                         and _YAML_ENTRY_RE.match(lines[number - 1].lstrip()) ) ):
        break
      end = number
    return end

  def _format_yaml(self, lines: list[str], block: set[int], line: int, indent: int, end: int) -> str:
    """
    Return the canonical form of the entry of a YAML key or of a YAML sequence item.

    Args:
      lines: Lines of the text with the comments blanked out.
      block: 1-based lines that belong to block scalars.
      line: 1-based line of the key or of the item.
      indent: Column of the key, or of the item's dash.
      end: 1-based last line of the entry.

    Returns:
      The form, one line per content line of the entry with its depth in the nesting.
    """

    # Domain(datatool.marker-grammar):
    # # What the fingerprint of a YAML entry reads
    # A YAML entry is fingerprinted from its text, not from a parsed value: each of its lines with comments and
    # trailing blanks taken out, blank lines left out, and the indentation replaced by the line's depth in the
    # nesting of the entry. A sequence written at the column of the key that holds it stands one step deeper than
    # that key, as an indented one does. The lines of a literal or folded block scalar keep their indentation past
    # the scalar's first line. So re-indentation that keeps the nesting, comment edits, blank lines and a move of
    # the entry leave the fingerprint as it was, while any change to a key or value text, a re-quoted scalar or a
    # collection switched between block and flow style changes it.

    # the key's own line from the key on, at depth zero
    previous = lines[line - 1][indent:].strip()
    forms = [ f"{_KEY_DEPTH}{_DEPTH_SEP}{previous}" ]
    columns: list[float] = [ float(indent) ]
    base: int | None = None
    raw = self._source.lines
    for number in range(line + 1, end + 1):
      # a block scalar keeps its lines and their indentation past its first line, under the line that opens it
      if number in block:
        content = raw[number - 1]
        base = None if number - 1 not in block else base
        if content.strip() and base is None:
          base = self._indent_of(content)
        shift = max(self._indent_of(content) - (base or 0), 0) if content.strip() else 0
        forms.append(f"{len(columns)}{_BLOCK_MARK}{' ' * shift}{content.strip()}")
        continue

      # guard: a blank line, or one that held only a comment, adds nothing
      if not ( content := lines[number - 1].strip() ):
        continue

      # the depth of a line is the count of columns open left of it; a sequence written at the column of the key
      # that holds it stands one step deeper than that key
      column = float(self._indent_of(lines[number - 1]))
      if _YAML_ENTRY_RE.match(content) and ( column + _SEQUENCE_STEP in columns
                                              or ( columns[-1] == column and previous.endswith(_YAML_COLON) ) ):
        column += _SEQUENCE_STEP
      while len(columns) > 1 and columns[-1] > column:
        columns.pop()
      if columns[-1] < column:
        columns.append(column)
      forms.append(f"{len(columns) - 1}{_DEPTH_SEP}{content}")
      previous = content
    return _LINE_SEP.join(forms)

  @staticmethod
  def _indent_of(line: str) -> int:
    """
    Count the whitespace a line starts with.

    Args:
      line: Line to measure.

    Returns:
      The number of leading whitespace characters.
    """

    return len(line) - len(line.lstrip())


def _encode_moment(value: datetime.date | datetime.time) -> dict[str, str]:
  """
  Encode a date or a time as a value that tells its type.

  Args:
    value: Date or time to encode.

  Returns:
    A map from the type name of the value to its ISO text.
  """

  return { type(value).__name__: value.isoformat() }


# ----------------------------------------------------------------------------------------
class _EditorLines:
  """
  Map from the lines of a reading of a text to the lines an editor counts.

  A language's own reading may end a line where an editor does not, as a YAML parser does at a lone carriage
  return, a next line, a line separator or a paragraph separator. An editor and git end a line only at a line
  feed, a carriage return before it included.
  """

  def __init__(self, text: str, read: str) -> None:
    """
    Prepare the map between the lines of a text and the lines of its reading.

    Args:
      text: Text as the file holds it, whose lines are the editor's.
      read: Reading of the same text, of the same length, whose lines are the language's own.
    """

    # where every line of the reading starts, and where every editor line starts; both texts have one length
    self._starts: list[int] = [ 0, *( newline.end() for newline in _NEWLINE_RE.finditer(read) ) ]
    self._editor_starts: list[int] = [ 0, *( newline.end() for newline in _NEWLINE_RE.finditer(text) ) ]

  def find(self, line: int) -> int:
    """
    Return the editor line a line of the reading starts on.

    Args:
      line: 1-based line number as the reading counts it.

    Returns:
      The 1-based line number as an editor counts it.
    """

    # the editor line the start of the line stands on
    return bisect.bisect_right(self._editor_starts, self._starts[line - 1])


# ----------------------------------------------------------------------------------------
class DataDocument:
  """
  Data file read in its language, with its comment lines and the digests of what they describe.

  Answers which lines are comments and, for each, the symbol and the digest of the construct it describes. A file
  that cannot be parsed is read without context.
  """

  def __init__(self, text: str, language: str) -> None:
    """
    Read a text into its comment lines and its structure.

    Args:
      text: Text of the file.
      language: Language of the file as its name's ending gives it; one the reading does not know reads the file
        without context.
    """

    # the raw text backs the whole-file digest
    self._text: str = text

    # the source of the file in its language, with the start of every line its own reading counts
    source = DataSource(text, language)
    self._editor_lines: _EditorLines = _EditorLines(text, source.text)

    # the entries of the file, absent when it cannot be parsed
    self._entries: list[_Entry] | None = None

    # a file that does not parse, or that the reading of its language cannot follow, is read without context
    is_followed = source.yaml is None or source.yaml.is_followed()
    if language not in _LANGUAGES.values() or source.error is not None or not is_followed:
      self._lines: dict[int, str] = source.comments.read_loose_lines()
      return

    # a file that parses gives its comment lines, and its entries when a comment line may describe one
    self._lines = source.comments.read_all_lines(source.comment_spans)
    self._entries = _EntryReader(source).read_all() if self._lines else []

  @property
  def is_parsed(self) -> bool:
    """
    Whether the file was parsed into a structure.

    Notes:
      - A file that does not parse still gives comment lines, read without context.
    """

    return self._entries is not None

  @property
  def comment_lines(self) -> dict[int, str]:
    """
    Content of every comment line of the file by its 1-based line number.

    A line that holds anything but comments and whitespace gives no line.
    """

    return self._lines

  def find_editor_line(self, line: int) -> int:
    """
    Return the line an editor counts for a line of the language's own reading.

    Guarantees:
      - The line is counted the way an editor and git count it: only a line feed ends a line, a carriage return
        before it included, whatever other line ends the language's own reading counts.

    Args:
      line: 1-based line number as the language's own reading counts it.

    Returns:
      The 1-based line number as an editor counts it.
    """

    # Contract:
    # The line is counted the way an editor and git count it: only a line feed ends a line, a carriage return
    # before it included, whatever other line ends the language's own reading counts.

    # the editor line the start of the line stands on
    return self._editor_lines.find(line)

  def digest_at(self, line: int) -> str:
    """
    Return the digest of the construct the comment on a line describes.

    Guarantees:
      - For a file that parses, the digest of a JSONC, JSON5 or TOML entry is taken from its parsed value: it is
        unchanged by reformatting, by comment edits, by a change of line position, by the order of the keys of an
        object and by another spelling of an equal scalar, and changes when the entry's key or any key or value
        inside it changes.
      - The digest of a YAML entry is taken from its text: it is unchanged by re-indentation that keeps the nesting,
        by comment edits, by blank lines and by a change of line position, and changes when any key or value text
        inside the entry changes, when a scalar is re-quoted and when a collection switches between block and flow
        style.
      - Edits outside the owner never change it.
      - A file that does not parse, and a comment that describes the whole file, are digested from the whole text.

    Args:
      line: 1-based line number of a comment line.

    Returns:
      The hex digest; the digest of the whole text when the file has no structure, the line holds no comment or the
      comment describes the whole file.
    """

    # Contract:
    # For a file that parses, the digest of a JSONC, JSON5 or TOML entry is taken from its parsed value: it is
    # unchanged by reformatting, by comment edits, by a change of line position, by the order of the keys of an
    # object and by another spelling of an equal scalar, and changes when the entry's key or any key or value
    # inside it changes. The digest of a YAML entry is taken from its text: it is unchanged by re-indentation that
    # keeps the nesting, by comment edits, by blank lines and by a change of line position, and changes when any
    # key or value text inside the entry changes, when a scalar is re-quoted and when a collection switches between
    # block and flow style. Edits outside the owner never change it. A file that does not parse, and a comment that
    # describes the whole file, are digested from the whole text.

    # guard: no structure, no comment on that line, or nothing it describes — the whole file is the owner
    if self._entries is None or line not in self._lines or ( owner := self._find_owner(line) ) is None:
      return self.digest_whole()
    return self._hash(owner.form)

  def digest_whole(self) -> str:
    """
    Return the digest of the whole text.

    Returns:
      The hex digest of the text of the file.
    """

    return self._hash(self._text)

  def symbol_at(self, line: int) -> str | None:
    """
    Return the symbol of the entry the comment on a line describes.

    Args:
      line: 1-based line number of a comment line.

    Returns:
      The keys that lead to the entry, joined with dots; None for a file that does not parse, a line with no comment,
      a comment that describes the whole file, and an entry with no name.
    """

    # guard: an unparsed file, a line with no comment and a comment that describes the whole file name nothing
    if self._entries is None or line not in self._lines or ( owner := self._find_owner(line) ) is None:
      return None
    return _SYMBOL_SEP.join(owner.path) or None

  def _find_owner(self, line: int) -> _Entry | None:
    """
    Find the entry the comment on a line describes.

    Args:
      line: 1-based line number of a comment line.

    Returns:
      The entry, or None when the comment describes the whole file.
    """

    # Domain(datatool.marker-grammar):
    # # Which entry a comment block describes in a data file
    # A comment describes what follows it, so a block belongs to the next entry at its own level of nesting. The
    # entries are the keys of YAML block mappings with their values and the items of YAML block sequences; the
    # TOML tables, the elements of arrays of tables with their key-value pairs, and the key-value pairs of the top
    # level and of a table; and in JSONC and JSON5 the value the file holds, every member of an object and every
    # item of an array. A block inside an entry with nothing after it at that level describes the entry that holds
    # it; at the top level with nothing after it, the whole file. A YAML entry runs to the last line before the
    # next content line at the column of its key or of its item's dash, or left of it; a sequence written at a
    # key's own column right under it belongs to that key, and a comment indented deeper than the entry inside that
    # stretch belongs to it. A TOML table runs from its header to its last pair, so a comment after that pair
    # stands at the top level and describes the next header. The entry is named by the keys that lead to it,
    # joined with dots; a sequence or array adds no name, so an item is named like the key that holds its
    # sequence, and the value a JSON file holds has none. A block spanning several comment lines is placed by its
    # last one.

    # the innermost entry that holds the line: the entries come in file order, each before the entries it holds
    entries = self._entries or []
    holder = _TOP
    for index, entry in enumerate(entries):
      if entry.start < line <= entry.end:
        holder = index

    # the next entry at the same level, else the one that holds the line, else none at the top level
    following = next(( entry for entry in entries if entry.parent == holder and entry.start > line ), None)
    if following is not None:
      return following
    return entries[holder] if holder != _TOP else None

  @staticmethod
  def _hash(text: str) -> str:
    """
    Digest a text.

    Args:
      text: Text to digest.

    Returns:
      The hex digest of the text.
    """

    return hashlib.sha256(text.encode(_ENCODING)).hexdigest()
# ----------------------------------------------------------------------------------------
class BlocksRequestError(Exception):
  """
  Error for a request that cannot be answered as a whole.
  """


@dataclass(frozen = True)
class BlocksRequest:
  """
  Request of the knowledge-blocks verb.

  Names the files to scan and the headers that open a block.

  Attributes:
    files: Repo-relative paths of the files to scan.
    markers: Pattern of the header of each marker, by marker id, in request order.
  """

  # Repo-relative paths of the files to scan
  files: list[str]

  # Pattern of the header of each marker, by marker id, in request order
  markers: dict[str, re.Pattern[str]]

  @classmethod
  def parse(cls, raw: bytes) -> BlocksRequest:
    """
    Parse and validate a raw request.

    Args:
      raw: The request as one JSON object in UTF-8.

    Returns:
      The request, with every marker pattern compiled.

    Raises:
      BlocksRequestError: If the bytes are not JSON, the document is not an object, the files are not a list of
        strings, the markers are not a map of strings, or a pattern does not compile.
    """

    # the request is one JSON document in UTF-8
    try:
      data = json.loads(raw.decode(_ENCODING))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
      raise BlocksRequestError(f"the request is not JSON: {error}") from error
    # a document nested deeper than the reader can follow is no request either
    except RecursionError as error:
      raise BlocksRequestError("the request is not JSON: it is nested too deep to read") from error

    # guard: the request is a JSON object
    if not isinstance(data, dict):
      raise BlocksRequestError("the request must be a JSON object")

    # the two parts of the request, in whatever shape they came
    files = data.get(_KEY_FILES)
    markers = data.get(KEY_MARKERS)

    # guard: the files are a list of path strings
    if not isinstance(files, list) or not all(isinstance(rel, str) for rel in files):
      raise BlocksRequestError(f"`{_KEY_FILES}` must be a list of strings")

    # guard: the markers map an id to a pattern, both strings
    if not isinstance(markers, dict) or not all(isinstance(pattern, str) for pattern in markers.values()):
      raise BlocksRequestError(f"`{KEY_MARKERS}` must map a marker id to a pattern string")

    # every pattern compiles, or the request as a whole cannot be answered
    compiled: dict[str, re.Pattern[str]] = {}
    for marker, pattern in markers.items():
      try:
        compiled[marker] = re.compile(pattern)
      # a pattern the compiler refuses for its syntax, for a count too large or for nesting too deep
      except (re.error, OverflowError, RecursionError) as error:
        reason = str(error) or type(error).__name__
        raise BlocksRequestError(f"the pattern of marker `{marker}` does not compile: {reason}") from error
    return cls(files = list(files), markers = compiled)


class BlockScanner:
  """
  Scanner of source files for the comment blocks that markers open.

  Gives, for each requested file, its blocks with the symbol and the digest of the construct each one describes.
  """

  def __init__(self, *, repo: Path, markers: dict[str, re.Pattern[str]]) -> None:
    """
    Prepare to scan files of a repository.

    Args:
      repo: Root the requested paths are relative to.
      markers: Pattern of the header of each marker, by marker id, in request order.
    """

    # the root the request's paths are relative to, and the headers that open a block, in request order
    self._repo: Path = repo
    self._markers: dict[str, re.Pattern[str]] = markers

  def scan_file(self, rel: str) -> _FileEntry:
    """
    Scan one file for its marked comment blocks.

    Guarantees:
      - A file that cannot be answered in full never raises: it yields an entry that says so.
      - A file that cannot be opened or is not valid UTF-8 has `readable` false and no blocks, and a file that reads
        but cannot be parsed has `parsed` false and still carries its blocks, each with no symbol and the digest of
        the whole text.
      - The `headers` of a file that cannot be opened at all is None and never an empty list, so a caller can tell a
        file that names nothing from one that may hold anything.
      - A path that is absolute, or that leaves the repository root through `..`, is never opened: its entry has
        `readable` false, no blocks and `headers` None. So has a file whose bytes do not decode into lines of text,
        such as a UTF-16 file.

    Args:
      rel: Path of the file, relative to the repository root.

    Returns:
      The entry of the file: its readability, whether it parsed, its blocks and, for an unreadable file, its headers
      or None when they cannot be known.
    """

    # Contract:
    # A file that cannot be answered in full never raises: it yields an entry that says so. A file that
    # cannot be opened or is not valid UTF-8 has `readable` false and no blocks, and a file that reads but
    # cannot be parsed has `parsed` false and still carries its blocks, each with no symbol and the digest
    # of the whole text.
    # The `headers` of a file that cannot be opened at all is None and NEVER an empty list, so a caller
    # can tell a file that names nothing from one that may hold anything.

    # Contract:
    # A path that is absolute, or that leaves the repository root through `..`, is NEVER opened: its
    # entry has `readable` false, no blocks and `headers` None. So has a file whose bytes do not decode
    # into lines of text, such as a UTF-16 file.

    # guard: a path outside the repository is not read at all
    if posixpath.isabs(rel) or Path(rel).is_absolute() or posixpath.normpath(rel).split(_PATH_SEP)[0] == _PARENT_DIR:
      return self._make_unreadable_entry(None)

    # the language the file's name gives, and its text as it is on disk, line ends included; a file that is not
    # text is probed for its headers, one that cannot be opened is not
    language = self._find_language(rel)
    path = self._repo / rel
    try:
      text = path.read_bytes().decode(_SOURCE_ENCODING)
    except UnicodeDecodeError:
      return self._make_unreadable_entry(self._probe_headers(path, language))
    except (OSError, ValueError):
      return self._make_unreadable_entry(None)

    # guard: bytes that decode but hold no lines of text say nothing about the file
    if _NUL in text:
      return self._make_unreadable_entry(None)

    # the comment runs the markers open; the last comment of a run places it in the structure
    document = DataDocument(text, language)
    blocks: list[_Block] = []
    for marker, line, lines in self._find_all_runs(document.comment_lines):
      last = line + len(lines) - 1
      blocks.append({
        KEY_MARKER: marker,
        KEY_LINE: document.find_editor_line(line),
        KEY_LINES: lines,
        _KEY_SYMBOL: document.symbol_at(last),
        _KEY_OWNER: document.digest_at(last),
      })
    return { _KEY_READABLE: True, _KEY_PARSED: document.is_parsed, KEY_BLOCKS: blocks }

  @staticmethod
  def _find_language(rel: str) -> str:
    """
    Find the language a file name claims.

    Args:
      rel: Path of the file, relative to the repository root.

    Returns:
      The language the ending of the name claims, or an empty text when it claims none.
    """

    # the longest claimed ending the name ends with gives the language
    name = rel.lower()
    endings = [ ending for ending in _LANGUAGES if name.endswith(ending) ]
    return _LANGUAGES[max(endings, key = len)] if endings else ""

  @staticmethod
  def _make_unreadable_entry(headers: list[_Header] | None) -> _FileEntry:
    """
    Build the entry of a file that could not be read as text.

    Args:
      headers: Headers found in the file, or None when it could not be opened.

    Returns:
      The entry, with no blocks.
    """

    return { _KEY_READABLE: False, _KEY_PARSED: False, KEY_BLOCKS: [], _KEY_HEADERS: headers }

  def _probe_headers(self, path: Path, language: str) -> list[_Header] | None:
    """
    Find the marker headers of a file that is not valid text.

    The lines of a YAML file are read the way its parser ends them, and each header is reported on the line an
    editor counts.

    Args:
      path: Path of the file.
      language: Language of the file, which decides what a comment looks like in it.

    Returns:
      The headers found in file order, each with its editor line, or None when the file cannot be
      opened or its text holds a null character.
    """

    # Domain(datatool.marker-grammar):
    # # When a file that is not valid text still shows its headers
    # A file with a few bytes that are not valid text is still mostly lines of text, and the headers of
    # its marked blocks can be read around the damage. A file in another encoding is not: read as the
    # expected encoding it holds no lines of text at all, only characters split by null characters. The
    # test is that null character: text never holds one, and the wide encodings of text put one beside
    # each plain character. A file that fails the test says nothing about what it holds, which is not the
    # same as a file that holds no headers, so no list of headers is given for it at all.

    # the bytes as they stand, with every undecodable one replaced: a header line of plain text survives
    try:
      text = path.read_bytes().decode(_SOURCE_ENCODING, errors = _DECODE_LOSSY)
    except OSError:
      return None

    # guard: a null character means the bytes are no lines of text in this encoding
    if _NUL in text:
      return None

    # the lines of a YAML text end where its parser ends them, and each header is reported on its editor line
    read = yaml_line_text(text) if language == _YAML else text
    editor_lines = _EditorLines(text, read)

    # every comment line a marker matches, whatever the rest of the file holds
    headers: list[_Header] = []
    for line, content in sorted(CommentReader(read, language).read_loose_lines().items()):
      marker = self._match_marker(content)
      if marker is not None:
        headers.append({ KEY_MARKER: marker, KEY_LINE: editor_lines.find(line), _KEY_CONTENT: content })
    return headers

  def _match_marker(self, content: str) -> str | None:
    """
    Find the marker whose header a comment line matches.

    Args:
      content: Content of a comment line.

    Returns:
      The marker id, or None when no header matches.
    """

    return next(( marker for marker, pattern in self._markers.items() if pattern.match(content) ), None)

  def _find_all_runs(self, comments: dict[int, str]) -> list[_Run]:
    """
    Find the runs of comment lines that markers open.

    Args:
      comments: Content of each comment line by its 1-based line number.

    Returns:
      One run per header: the marker id, the header's line and the contents of the run, in file order.
    """

    # Domain(datatool.marker-grammar):
    # # Where a marked comment block starts and ends in a data file
    # A block is a run of adjacent comment lines opened by a line a marker header matches. It runs while the
    # next line is a comment line too and ends at the first line that is not one, or at the next line any
    # marker header matches, which opens a block of its own. Adjacent lines of separate comments, and of
    # comments of different kinds, form one run. A blank line between two comments separates two runs, and
    # comment lines no header opened belong to no block.

    # sweep the comment lines in file order: a header opens a run, each adjacent comment line extends it
    runs: list[_Run] = []
    current: list[str] | None = None
    previous = 0
    for line in sorted(comments):
      marker = self._match_marker(comments[line])
      if marker is not None:
        current = [ comments[line] ]
        runs.append(( marker, line, current ))
      elif current is not None and line == previous + 1:
        current.append(comments[line])
      else:
        current = None
      previous = line
    return runs


def answer_request(raw: bytes, repo: Path) -> tuple[int, _Answer]:
  """
  Answer one request of the knowledge-blocks verb.

  Guarantees:
    - A request that cannot be answered as a whole yields exit code 1 and an answer whose `files` is None beside an
      `error` text.
    - A request that can be answered yields exit code 0 and one entry per requested file, whatever state each file
      is in: a single bad file never fails the request.

  Args:
    raw: The request as one JSON object in UTF-8.
    repo: Root the requested paths are relative to.

  Returns:
    The exit code with the answer.
  """

  # Contract:
  # A request that cannot be answered as a whole yields exit code 1 and an answer whose `files` is None
  # beside an `error` text. A request that can be answered yields exit code 0 and one entry per requested
  # file, whatever state each file is in: a single bad file never fails the request.

  # guard: a request that is not the expected object, or carries a pattern that does not compile, has no answer
  try:
    request = BlocksRequest.parse(raw)
  except BlocksRequestError as error:
    return _EXIT_FAILED, { _KEY_FILES: None, _KEY_ERROR: str(error) }

  # one entry per requested file
  scanner = BlockScanner(repo = repo, markers = request.markers)
  return _EXIT_OK, { _KEY_FILES: { rel: scanner.scan_file(rel) for rel in request.files } }


def main(argv: list[str]) -> int:
  """
  Run the knowledge-blocks verb on a request from stdin.

  Notes:
    - Reads all of stdin and prints the answer as one JSON line.

  Args:
    argv: Command-line arguments, without the program name: the optional `--cwd` directory, whose checkout root the
      request's paths are relative to.

  Returns:
    The exit code of the answer.

  Raises:
    SystemExit: If the command line cannot be parsed or asks for its help text.
  """

  # the root the request's paths are relative to
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-data knowledge-blocks")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # the request comes on stdin, its paths relative to the root of the checkout the given directory sits in, and
  # the answer leaves as one JSON line of plain ASCII
  code, answer = answer_request(sys.stdin.buffer.read(), data_locator.query_repo_root(args.cwd))
  print(json.dumps(answer))
  return code


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
