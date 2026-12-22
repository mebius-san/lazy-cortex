#!/usr/bin/env python3

from __future__ import annotations

import re
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import Iterator


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_files import (  # noqa: E402
  CheckRun,
  CheckSettings,
  CheckSetupError,
  TargetFile,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_findings import (  # noqa: E402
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
from data_syntax import (  # noqa: E402
  COMMENT_LANGUAGES,
  DataSource,
  JsonDocument,
  JsonNode,
  JsonTokenKind,
)


# Name of the phase, shown in its usage text and in front of a setup error.
_PROG = "dcf"

# The checks of the phase, by the name a finding prints.
CHECK_INDENT = "indent"
CHECK_LINE_LENGTH = "line-length"
CHECK_BLANK_LINES = "blank-lines"
CHECK_WHITESPACE = "whitespace"
CHECK_DUPLICATE_KEY = "duplicate-key"
CHECK_JSON_LAYOUT = "json-layout"
CHECK_TRAILING_COMMA = "trailing-comma"
CHECK_TOML_LAYOUT = "toml-layout"
CHECK_TOOL_DIRECTIVE = "tool-directive"
CHECK_BLOCK_COMMENT = "block-comment"
CHECK_COMMENT_PLACEMENT = "comment-placement"
CHECK_MARKER_CLAUSE = "marker-clause"
CHECK_LANGUAGE = "language"
CHECK_SPEC_LINK = "spec-link"
CHECK_COMMENT_MARKUP = "comment-markup"

# The checks a waiver comment silences; every other check has no legitimate exception.
WAIVABLE_CHECKS = frozenset({ CHECK_DUPLICATE_KEY, CHECK_TRAILING_COMMA, CHECK_LANGUAGE })

# The text of the directive that switches the external linter off, in any of its forms.
_DIRECTIVE_RE = re.compile(r"yamllint\s+disable", re.IGNORECASE)

# The languages of the JSON family and the language of TOML.
_JSON_LANGUAGES = frozenset({ "json", "jsonc", "json5", "jsonl" })
_TOML = "toml"

# The languages of the JSON family that cannot continue a string over a line break, and the token kinds of a line
# that holds one string value: the value alone, or a key, its colon and the value.
_UNWRAPPABLE_LANGUAGES = frozenset({ "json", "jsonc", "jsonl" })
_VALUE_LINE_SHAPES = (
  ( JsonTokenKind.STRING, ),
  ( JsonTokenKind.STRING, JsonTokenKind.COLON, JsonTokenKind.STRING ),
)

# The token kinds that open and close a bracket of the JSON family.
_JSON_OPENERS = frozenset({ JsonTokenKind.OBJECT_OPEN, JsonTokenKind.ARRAY_OPEN })
_JSON_CLOSERS = frozenset({ JsonTokenKind.OBJECT_CLOSE, JsonTokenKind.ARRAY_CLOSE })

# The characters a line that closes a bracket starts with, and those a line that opens one ends with.
_CLOSING_CHARS = ( "]", "}" )
_OPENING_CHARS = ( "[", "{" )

# The kinds of a value of the JSON family that holds others.
_KIND_OBJECT = "object"
_KIND_ARRAY = "array"

# The width of one level of nesting.
_INDENT_STEP = 2

# The marker comments: every marker head, the markers that need a clause after the colon, and the headers of the
# knowledge blocks with the parts of a domain group.
_MARKER_HEAD_RE = re.compile(r"(?:TODO|TMP|DBG|ref|opt|limit|Decision|waiver|Contract):|Domain\(")
_BARE_MARKER_RE = re.compile(r"(TODO|TMP|DBG|ref|opt|limit|Decision|waiver):\s*")
_DOMAIN_RE = re.compile(r"Domain\(([^)]*)\):\s*")
_TITLE_RE = re.compile(r"# \S")
_CONTRACT_HEADER = "Contract:"
_UNFILED_GROUP = "unfiled"
_GROUP_SEP = "."
_GROUP_SEGMENT_RE = re.compile(r"[a-z][a-z0-9-]*")

# The heads of the markers with a shape of their own, and the dash a decision needs.
_WAIVER_HEAD = "waiver:"
_LIMIT_HEAD = "limit:"
_DECISION_HEAD = "Decision:"
_DECISION_DASH_RE = re.compile(r"—|\s-(?:\s|$)")

# A path to a `.md` file in prose, optionally followed by a decision-record suffix `#D-NNN`; the group holding the
# path and the group holding the suffix, when there is one.
_SPEC_PATH_RE = re.compile(r"(?<![\w./-])((?:\./)?[\w.-]+(?:/[\w.-]+)*\.md)(?![\w/-])(#D-\d+)?")
_SPEC_PATH_GROUP = 1
_SPEC_RECORD_GROUP = 2

# The leading `./` a spec path and a spec directory may be written with, and the separator a directory ends with.
_DOT_SLASH = "./"
_SLASH = "/"

# A run of exactly two backticks: the inline-code flavour of reStructuredText, never a fence of three.
_DOUBLE_BACKTICK_RE = re.compile(r"(?<!\x60)\x60\x60(?!\x60)")

# What a finding of the language check calls a comment.
_KIND_COMMENT = "comment"

# The pieces of the text the checks read.
_TAB = "\t"
_NEWLINE = "\n"
_SPACE = " "
_SPACE_RE = re.compile(r"\s")
_ITEM_JOINER = ", "
_COMMA = ","
_YAML_COLON = ":"
_YAML_ENTRY = "-"
_YAML_PROPERTY_SIGNS = ( "&", "!" )
_ARRAY_BRACKETS = 2

# The messages of the checks.
_MSG_TAB = "tab in leading whitespace"
_MSG_TRAILING = "trailing whitespace"
_MSG_NO_NEWLINE = "the file does not end with a newline"
_MSG_EXTRA_NEWLINES = "the file ends with more than one newline"
_MSG_DOUBLE_BLANK = "two blank lines in a row"
_MSG_BLANK_AT_START = "blank line at the start of the file"
_MSG_BLANK_BEFORE_CLOSE = "blank line directly before a closing line"
_MSG_TWO_MEMBERS = "two members of a multi-line object on one line"
_MSG_ARRAY_FITS = "an array of primitives spread over lines that fits the line limit on one line"
_MSG_COLON = "a space before the colon of a member, or not exactly one after it"
_MSG_TRAILING_COMMA = "trailing comma after the last member or item"
_MSG_EQUALS = "`=` of a key-value pair is not surrounded by exactly one space on each side"
_MSG_HEADER_BLANK = "a table header is not preceded by a blank line"
_MSG_COMMENT_CAPITAL = "a purpose comment starts with a capital letter; the canon wants a lowercase one"
_MSG_COMMENT_PLACEMENT = "a comment shares its line with data: it stands on lines of its own"
_MSG_BLOCK_NOT_APART_ABOVE = "a knowledge block is not separated by a blank line from what stands above it"
_MSG_BLOCK_NOT_APART_BELOW = "a knowledge block is not separated by a blank line from what stands below it"
_MSG_CONTRACT_TEXT = "`Contract:` carries text after its colon: the promise goes on the lines below"
_MSG_BLOCK_COMMENT = "a block that follows a blank line does not start with a comment"
_MSG_CONTRACT_EMPTY = "`Contract:` has no text below it"
_MSG_LIMIT_SHAPE = "`limit:` has no comma between the ceiling and the upgrade path"
_MSG_DECISION_SHAPE = "`Decision:` has no dash between the choice and the reason"
_MSG_DOMAIN_UNFILED = "`Domain(unfiled):` block: its group is not in the domain-groups dictionary yet"
_MSG_DOMAIN_TITLE = "the first text line of a `Domain(…):` block is not a `# Title`"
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
  Layout facts of a data file that the checks share.

  Answers how the lines of a file relate to its strings and values, and which documents a file of the JSON family
  holds.

  Attributes:
    source: File the facts are about.
    opaque_lines: Lines wholly inside a string or a block scalar, whose content the checks leave alone.
    string_lines: Lines whose start belongs to a string or a block scalar: the opaque lines and the line each
      multi-line string closes on.
    value_lines: Lines of a JSON, JSONC or JSON Lines file that hold nothing but one string value, alone or after
      its key.
  """

  def __init__(self, source: DataSource) -> None:
    """
    Work out the layout facts of a file.

    Args:
      source: File to describe.
    """

    # the file the facts are about
    self.source: DataSource = source

    # the lines wholly inside a string, and the lines whose start belongs to a string
    self.opaque_lines: set[int] = set()
    self.string_lines: set[int] = set()
    self._mark_opaque()

    # the lines that hold one string value and nothing else
    self.value_lines: set[int] = set()
    self._mark_value_lines()

  def _mark_opaque(self) -> None:
    """
    Fill the opaque and string line sets from the block scalars and multi-line strings of the file.
    """

    # Domain(datatool.data-discipline):
    # # Which lines hold text rather than data
    # The content of a YAML literal or folded block scalar, a TOML multi-line string, and a JSON5 string
    # continued over a line break is text the author lays out as the value needs: its own whitespace, its
    # own line lengths. The lines between the one such a value starts on and the one it ends on are left
    # alone by the checks that read lines and by the layout checks. The line a string closes on holds data
    # after the closing quotes, so its trailing whitespace and its length are checked, while its leading
    # whitespace is string content and is neither indentation nor a tab finding. A block scalar has no
    # closing line: every line of its content is left alone. A YAML file the checker's reading cannot
    # follow has no known block scalars, so every one of its lines is checked.

    # a block scalar has no closing line: every line of its content is opaque
    if self.source.yaml is not None:
      self.opaque_lines.update(self.source.yaml.block_scalar_lines())
      self.string_lines.update(self.opaque_lines)
      return

    # the spans of the strings that may run over a line break, in every language that has them
    spans = self.source.toml.string_spans() if self.source.toml is not None else []
    spans.extend(( token.start, token.end ) for document in self.list_documents() for token in document.tokens
                 if token.kind is JsonTokenKind.STRING)

    # the lines after the opening line are string content up to the closing line, which is only partly so
    for start, end in spans:
      first = self.source.line_of(start)
      last = self.source.line_of(end - 1)
      self.opaque_lines.update(range(first + 1, last))
      self.string_lines.update(range(first + 1, last + 1))

  def _mark_value_lines(self) -> None:
    """
    Fill the value line set with the lines that hold one string value, for a language whose strings end on a line.
    """

    # guard: only a language that cannot continue a string over a line break has lines no wrap can shorten
    if self.source.language not in _UNWRAPPABLE_LANGUAGES:
      return

    # the kinds of the tokens on each line, in file order
    kinds: dict[int, list[JsonTokenKind]] = {}
    for document in self.list_documents():
      for token in document.tokens:
        kinds.setdefault(self.source.line_of(token.start), []).append(token.kind)

    # a line holds one string value when its tokens, a final comma aside, are the value or a key with the value
    for line, found in kinds.items():
      if found[-1] is JsonTokenKind.COMMA:
        found.pop()
      if tuple(found) in _VALUE_LINE_SHAPES:
        self.value_lines.add(line)

  def list_documents(self) -> Iterator[JsonDocument]:
    """
    List the parsed documents of a file of the JSON family.

    Yields:
      The one document of a JSON, JSONC or JSON5 file, the document of each line of a JSON Lines file, and nothing
      for any other file.
    """

    # one document, a document per line, or none
    parsed = self.source.json
    if isinstance(parsed, JsonDocument):
      yield parsed
    elif parsed is not None:
      yield from ( document for _, document in parsed )

  def is_blank(self, line: int) -> bool:
    """
    Tell whether a line holds nothing but whitespace.

    Args:
      line: 1-based line number.

    Returns:
      True for a line with no content.
    """

    return not self.source.lines[line - 1].strip()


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
    self._source: DataSource = layout.source

    # the settings of the project, and the log the issues go to
    self._settings: CheckSettings = settings
    self._log: IssueLog = log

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


# ----------------------------------------------------------------------------------------
class LineChecker(_BaseChecker):
  """
  Checks that read a file line by line and need no structure.

  Reports the layout defects of a file that hold whether or not its structure is known.
  """

  def check_lines(self) -> None:
    """
    Check every line of the file, the way the file ends and the directives of the external linter it holds.
    """

    # Domain(datatool.data-discipline):
    # # What is checked on every line
    # Three rules hold for a data file line by line. Leading whitespace holds no tab. No line ends with
    # whitespace, and the file ends with exactly one newline; an empty file has no end to judge. No line is
    # longer than the limit, with two exceptions. A line whose part beyond the limit holds no whitespace is
    # accepted, because that part is one token that cannot be wrapped. In a JSON, JSONC or JSON Lines file a
    # line that holds one string value and nothing else is accepted at any length: after the indentation come
    # an optional key with its colon, exactly one string and an optional comma, and a string cannot be wrapped
    # in those formats. A line with a second value, a bracket, a comment or a value that is not a string is
    # measured as usual, and JSON5 has no such exception because it can continue a string over a line break.
    # The tab and trailing whitespace rules still apply to such a line. The lines that hold the content of a
    # block scalar or of a string written over several lines are the author's own layout and are left alone.

    # each line outside the opaque strings
    limit = self._settings.max_line_length
    for line, text in enumerate(self._source.lines, 1):
      # the content of a string over several lines is not checked
      if line in self._layout.opaque_lines:
        continue

      # a tab among the leading whitespace, unless that whitespace is the content of a string
      if line not in self._layout.string_lines and _TAB in text[:len(text) - len(text.lstrip())]:
        self._log.add(line, CHECK_INDENT, _MSG_TAB)

      # whitespace after the last character
      kept = text.rstrip()
      if kept != text:
        self._log.add(line, CHECK_WHITESPACE, _MSG_TRAILING)

      # a line over the limit whose overflow could be wrapped, unless it holds one string value JSON cannot wrap
      if len(kept) > limit and _SPACE_RE.search(kept, limit) is not None and line not in self._layout.value_lines:
        self._log.add(line, CHECK_LINE_LENGTH, f"line is {len(kept)} characters long, the limit is {limit}")
    self._check_file_end()
    self._check_directives()

  def _check_directives(self) -> None:
    """
    Check that the file holds no directive that switches the external linter off.
    """

    # Domain(datatool.lint-pipeline):
    # # Directives of the external linter
    # The external YAML linter obeys a directive written in a comment: one that switches it off for the
    # lines below, for the next line or for the whole file. Such a directive would exempt lines without a
    # stated reason, so its text is a finding in any of its forms and in any letter case, wherever a data
    # file of any format holds it — a comment, a string value, the content of a block scalar — and no waiver
    # silences it. The waiver stays the only exemption.

    # the text of the directive, wherever the file holds it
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
  Checks of the layout of a data file whose structure is known.

  Reports where the indentation and the blank lines of a file depart from the layout rules.
  """

  def check_layout(self) -> None:
    """
    Report the indentation and blank-line defects of the file.
    """

    self._check_indent()
    self._check_blank_lines()

  def _check_indent(self) -> None:
    """
    Check the indentation of every line the nesting ladder places.
    """

    # Domain(datatool.data-discipline):
    # # The indentation ladder
    # Brackets nest in one ladder of two spaces per level. In a file of the JSON family, a line that starts
    # with a value, a key, a comment or a closing bracket is indented two spaces for every bracket open at
    # its start, one level fewer when it starts by closing a bracket; every line of a JSON Lines file stands
    # in the first column. In a TOML file, a line inside an array or an inline table is indented two spaces
    # for every bracket open at its start, one level fewer when it starts by closing one, counted from the
    # line on which the outermost bracket opened; lines outside brackets are not placed. In a YAML file the
    # depth of nesting is the external linter's to judge, and only a tab in the indentation is reported. A
    # line that continues a string or a block comment, and a line whose indentation holds a tab, are not
    # placed.

    # the indentation each placed line must have
    expected: dict[int, int] = {}
    if self._source.language in _JSON_LANGUAGES:
      expected = self._place_json_lines()
    elif self._source.language == _TOML:
      expected = self._place_toml_lines()

    # each placed line with content outside the opaque strings
    for line, width in sorted(expected.items()):
      # guard: a line that starts inside a string and a blank one have no indentation to judge
      if line in self._layout.string_lines or self._layout.is_blank(line):
        continue

      # guard: a tab in the indentation is reported by the line checks, and its width cannot be counted
      actual = self._source.indent_of(line)
      if _TAB in self._source.lines[line - 1][:actual]:
        continue

      # a line away from its place on the ladder
      if actual != width:
        self._log.add(line, CHECK_INDENT, f"indentation is {actual}, expected {width}")

  def _place_json_lines(self) -> dict[int, int]:
    """
    Work out the indentation of the lines of a file of the JSON family.

    Returns:
      The expected width of the leading whitespace of each line whose content starts with a token.
    """

    # walk the tokens of every document, counting the brackets open before each one
    expected: dict[int, int] = {}
    for document in self._layout.list_documents():
      depth = 0
      for token in document.tokens:
        # the first token of a line places it; a closing bracket sits one level out
        line = self._source.line_of(token.start)
        if line not in expected and self._source.find_content_start(line) == token.start:
          expected[line] = _INDENT_STEP * (depth - 1 if token.kind in _JSON_CLOSERS else depth)

        # the bracket count after the token
        if token.kind in _JSON_OPENERS:
          depth += 1
        elif token.kind in _JSON_CLOSERS:
          depth -= 1

    # the place of every line that starts with a token
    return expected

  def _place_toml_lines(self) -> dict[int, int]:
    """
    Work out the indentation of the lines inside the brackets of a TOML file.

    Returns:
      The expected width of the leading whitespace of each line that starts inside brackets.
    """

    # guard: a TOML file that was not scanned has no brackets to place
    if (scanner := self._source.toml) is None:
      return {}

    # a line inside brackets is placed from the last line outside them, the one its outermost bracket opened on
    nesting = scanner.nesting()
    expected: dict[int, int] = {}
    base = 0
    for line in range(1, len(self._source.lines) + 1):
      if line in nesting:
        expected[line] = base + _INDENT_STEP * nesting[line]
      elif line not in self._layout.string_lines and not self._layout.is_blank(line):
        base = self._source.indent_of(line)

    # the place of every line inside brackets
    return expected

  def _check_blank_lines(self) -> None:
    """
    Check that no two blank lines follow each other, none starts the file and none stands before a closing line.
    """

    # Domain(datatool.data-discipline):
    # # Where a blank line may stand
    # A blank line separates two logical blocks, and one is always enough: two blank lines never follow each
    # other. A blank line never opens the file, because nothing stands above it to separate. A blank line
    # never stands directly before a line that starts by closing a bracket, because the last line inside a
    # bracket belongs to it without a gap. The content of a block scalar and of a string written over
    # several lines is exempt.

    # a blank line that opens a file of more than one line
    count = len(self._source.lines)
    if count > 1 and 1 not in self._layout.opaque_lines and self._layout.is_blank(1):
      self._log.add(1, CHECK_BLANK_LINES, _MSG_BLANK_AT_START)

    # each pair of lines outside the opaque strings
    for line in range(2, count + 1):
      # guard: the content of a string over several lines is not checked
      if line in self._layout.string_lines or line - 1 in self._layout.string_lines:
        continue

      # two blank lines in a row
      if self._layout.is_blank(line) and self._layout.is_blank(line - 1):
        self._log.add(line, CHECK_BLANK_LINES, _MSG_DOUBLE_BLANK)

      # a blank line directly before a line that starts by closing a bracket
      if self._layout.is_blank(line - 1) and self._source.lines[line - 1].lstrip().startswith(_CLOSING_CHARS):
        self._log.add(line - 1, CHECK_BLANK_LINES, _MSG_BLANK_BEFORE_CLOSE)


# ----------------------------------------------------------------------------------------
class JsonChecker(_BaseChecker):
  """
  Checks of the content rules of a file of the JSON family.

  Reports the places where a JSON, JSONC, JSON5 or JSON Lines document departs from the rules for how its objects and
  arrays are written.
  """

  def check_json(self) -> None:
    """
    Run every check of the JSON family over the documents of the file.
    """

    # each value that holds others, in every document of the file
    for document in self._layout.list_documents():
      # the end of each key token, by the offset the key starts at
      key_ends = { token.start: token.end for token in document.tokens }
      comments = document.comment_spans
      pending = [ document.root ]
      while pending:
        node = pending.pop()
        if node.kind == _KIND_OBJECT:
          self._check_object(node, key_ends)
          pending.extend(member.value for member in node.members)
        elif node.kind == _KIND_ARRAY:
          self._check_array(node, comments)
          pending.extend(node.items)

  def _check_object(self, node: JsonNode, key_ends: dict[int, int]) -> None:
    """
    Check one object against the rules for writing an object.

    Args:
      node: Object to check.
      key_ends: Offset right after each token, by the offset it starts at.
    """

    # Domain(datatool.data-discipline):
    # # How an object of the JSON family is written
    # A key appears once in one object: a repeated key silently replaces the earlier value, so the repeat is
    # a finding on its line, which a waiver may silence. Keys are compared after their escapes are resolved;
    # two objects, and two lines of a JSON Lines file, never share keys. An object written over several
    # lines holds one member per line. Every colon between a key and its value has no space before it and
    # exactly one space after it, in an object of one line and in a JSON Lines line as well.

    # the line each key was first written on, and the line of the member before
    seen: dict[str, int] = {}
    previous: int | None = None
    is_multiline = node.open_line != node.close_line
    for member in node.members:
      # a key written before in the same object
      line = self._source.line_of(member.key_start)
      if member.key in seen:
        self._log.add(line, CHECK_DUPLICATE_KEY,
                      f"key `{member.key}` repeats in one object, first on line {seen[member.key]}")
      seen.setdefault(member.key, line)

      # a second member on the line of the one before, in an object written over several lines
      if is_multiline and line == previous:
        self._log.add(line, CHECK_JSON_LAYOUT, _MSG_TWO_MEMBERS)
      previous = line

      # no space before the colon and exactly one after it
      before = self._source.text[key_ends[member.key_start]:member.colon]
      after = self._source.text[member.colon + 1:member.value.start]
      if before or after != _SPACE:
        self._log.add(self._source.line_of(member.colon), CHECK_JSON_LAYOUT, _MSG_COLON)
    self._check_trailing_comma(node)

  def _check_array(self, node: JsonNode, comments: list[tuple[int, int]]) -> None:
    """
    Check one array against the rules for writing an array.

    Args:
      node: Array to check.
      comments: Start and end offsets of the comments of the document.
    """

    # Domain(datatool.data-discipline):
    # # When an array stays on one line
    # An array of values that hold no other value stays on one line when it fits there: written at its
    # column as its opening bracket, its items joined by a comma and a space, and its closing bracket, it
    # stays within the line limit. Such an array spread over several lines is a finding on its first line,
    # whatever mix of strings, numbers and literals it holds. An array that holds an object or another
    # array, holds a comment, has an item written over several lines, or is empty is not judged.

    # the trailing comma is judged whatever the layout
    self._check_trailing_comma(node)

    # guard: an array on one line, an empty one, or one that holds a value holding others is not judged
    if node.open_line == node.close_line or not node.items \
        or any(item.kind in ( _KIND_OBJECT, _KIND_ARRAY ) for item in node.items):
      return

    # guard: an array that holds a comment or an item over several lines cannot be joined into one line
    parts = [ self._source.text[item.start:item.end] for item in node.items ]
    if any(_NEWLINE in part for part in parts) or any(node.start < start < node.end for start, _ in comments):
      return

    # the array written on one line at its column fits the limit
    width = self._source.column_of(node.start) + _ARRAY_BRACKETS + len(_ITEM_JOINER.join(parts))
    if width <= self._settings.max_line_length:
      self._log.add(node.open_line, CHECK_JSON_LAYOUT, _MSG_ARRAY_FITS)

  def _check_trailing_comma(self, node: JsonNode) -> None:
    """
    Check that an object or an array has no comma after its last member or item.

    Args:
      node: Object or array to check.
    """

    # Domain(datatool.data-discipline):
    # # The trailing comma
    # JSONC and JSON5 accept a comma after the last member of an object or the last item of an array; the
    # canon does not write one, so it is a finding on the line of the comma, which a waiver may silence. In
    # strict JSON and in JSON Lines such a comma makes the file unreadable and is reported as a parse error.

    # a comma after the last member or item
    if node.trailing_comma is not None:
      self._log.add(self._source.line_of(node.trailing_comma), CHECK_TRAILING_COMMA, _MSG_TRAILING_COMMA)


# ----------------------------------------------------------------------------------------
class TomlChecker(_BaseChecker):
  """
  Checks of the layout of a TOML file.

  Reports the places where a TOML file departs from the rules for how its entries are written.
  """

  def check_toml(self) -> None:
    """
    Run every TOML check over the file.
    """

    # guard: a file that is not TOML has nothing to check here
    if (scanner := self._source.toml) is None:
      return

    # Domain(datatool.data-discipline):
    # # How a TOML file is laid out
    # The equals sign of every key-value pair, inside an inline table as well, has exactly one space on each
    # side. Every table header and array-of-tables header but the first of the file is separated from what
    # stands above it by a blank line; a run of comment lines directly above the header belongs to it, so
    # the blank line stands above that run.

    # the spaces around the equals sign of each pair
    text = self._source.text
    for pair in scanner.assignments():
      if text[pair.key_end:pair.equals] != _SPACE or text[pair.equals + 1:pair.value_start] != _SPACE:
        self._log.add(pair.line, CHECK_TOML_LAYOUT, _MSG_EQUALS)

    # the lines that a comment of their own starts
    comment_lines = {
      self._source.line_of(start) for start, _ in scanner.comment_spans()
      if self._source.find_content_start(self._source.line_of(start)) == start
    }

    # each header after the first, with the comment lines above it, follows a blank line
    for header in scanner.headers()[1:]:
      above = header.line - 1
      while above in comment_lines:
        above -= 1
      if above >= 1 and not self._layout.is_blank(above):
        self._log.add(header.line, CHECK_TOML_LAYOUT, _MSG_HEADER_BLANK)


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

    # the comments the reading of the file locates
    spans = self._source.comment_spans
    self._check_block_comments(spans)
    self._check_placements(spans)
    self._check_languages(spans)
    self._check_markers(spans)
    self._check_markup(spans)
    self._check_spec_links(spans)

  def _check_block_comments(self, spans: list[tuple[int, int]]) -> None:
    """
    Check that every block after a blank line starts with a comment.

    Args:
      spans: Start and end offsets of the comments of the file.
    """

    # each line with content that follows a blank line, outside the strings
    for line in range(2, len(self._source.lines) + 1):
      # guard: only a line right after a blank one starts a block, and a line inside a string starts none
      if line in self._layout.string_lines or not self._layout.is_blank(line - 1) or self._layout.is_blank(line):
        continue

      # the first line of the block must be a comment, unless it closes a bracket or continues a comment
      if not self._is_block_start_legal(line, spans):
        self._log.add(line, CHECK_BLOCK_COMMENT, _MSG_BLOCK_COMMENT)

  def _is_block_start_legal(self, line: int, spans: list[tuple[int, int]]) -> bool:
    """
    Tell whether a line may follow a blank line as it is.

    Args:
      line: 1-based line that follows a blank line.
      spans: Start and end offsets of the comments of the file.

    Returns:
      True for a comment that stands on lines of its own and does not open with a waiver, for a closing line and
      for a line that only continues a comment; False for any other line.
    """

    # Domain(datatool.marker-grammar):
    # # The purpose comment of a block
    # A block is any run of entries that follows a blank line, and every block starts with a comment that
    # says what it is for. The comment stands on lines of its own; a comment that shares its line with
    # data does not count. A line that closes a bracket starts no block and needs no comment, nor does a
    # line that continues a comment written over several lines. A waiver is no purpose comment: it exempts
    # a line from a rule and says nothing of what the block is for, so a block that opens with one still
    # lacks its comment, while any other marker and a knowledge block count. The check proves only that
    # the comment is there, never that it states a real purpose. The lines inside a string written over
    # several lines and inside a block scalar start no block.

    # a comment counts when it starts the line, stands on lines of its own and does not open with a waiver
    offset = self._source.find_content_start(line)
    for start, end in spans:
      if start == offset:
        contents = self._source.comments.read_lines(start, end)
        return bool(contents) and not contents[min(contents)].startswith(_WAIVER_HEAD)

      # a line that continues a comment starts nothing
      if offset is not None and start < offset < end:
        return True

    # a closing line takes no comment; any other line starts a block
    return self._source.lines[line - 1].lstrip().startswith(_CLOSING_CHARS)

  def _check_placements(self, spans: list[tuple[int, int]]) -> None:
    """
    Check that every comment stands on lines of its own.

    Args:
      spans: Start and end offsets of the comments of the file.
    """

    # Domain(datatool.marker-grammar):
    # # Where a comment stands
    # A comment stands on lines of its own, in every comment syntax of the data formats: nothing but
    # whitespace comes before its opening fence on its first line or after its end on its last line. A
    # comment that shares a line with data, such as one written after a value, is a finding.

    # a comment that shares a line with data
    for start, end in spans:
      if not self._source.comments.read_lines(start, end):
        self._log.add(self._source.line_of(start), CHECK_COMMENT_PLACEMENT, _MSG_COMMENT_PLACEMENT)

  def _check_languages(self, spans: list[tuple[int, int]]) -> None:
    """
    Check that every comment is written in an allowed language.

    Args:
      spans: Start and end offsets of the comments of the file.
    """

    # each line of each comment is judged on its own, so a finding names the line of the letter
    for start, end in spans:
      first_line = self._source.line_of(start)
      for shift, part in enumerate(self._source.text[start:end].split(_NEWLINE)):
        if (foreign := self._settings.find_foreign_letter(part)) is not None:
          self._log.add(first_line + shift, CHECK_LANGUAGE, self._format_foreign(_KIND_COMMENT, foreign))

  def _check_markup(self, spans: list[tuple[int, int]]) -> None:
    """
    Check that no comment line holds a run of exactly two backticks.

    Args:
      spans: Start and end offsets of the comments of the file.
    """

    # Domain(datatool.marker-grammar):
    # # Single-backtick inline code in comments
    # Inline code in a comment is wrapped in a single backtick, never in the pair of backticks that
    # reStructuredText uses for the same purpose. A run of exactly two backticks on a comment line is a
    # finding on that line, in every comment syntax of the data formats; a fence of three backticks is a
    # different construct and is allowed. Keys and string values are data, not prose, and are never read,
    # since a value may legitimately hold two backticks. No waiver silences the finding.

    # each line of each comment, judged on its own so the finding names its line
    for start, end in spans:
      first_line = self._source.line_of(start)
      for shift, part in enumerate(self._source.text[start:end].split(_NEWLINE)):
        if _DOUBLE_BACKTICK_RE.search(part) is not None:
          self._log.add(first_line + shift, CHECK_COMMENT_MARKUP, _MSG_COMMENT_MARKUP)

  def _check_spec_links(self, spans: list[tuple[int, int]]) -> None:
    """
    Check that no comment points at a spec file by its path.

    Args:
      spans: Start and end offsets of the comments of the file.
    """

    # Domain(datatool.marker-grammar):
    # # Spec paths in comments
    # A comment states a rule itself and never points at the spec file that holds it, because a path to a
    # spec goes stale the moment the spec is moved or renamed. The check is off until the project lists its
    # spec directories. A path is a spec path only when it names a markdown file and a listed directory is
    # the whole start of it, with or without a trailing slash and ignoring a leading `./`: a directory that
    # appears in the middle of a path, or whose name only begins like a listed one, does not count. Whether
    # the file exists is irrelevant, since the fault is the pointer. The one pointer allowed is a path
    # followed by `#D-NNN`, which links a recorded decision, and only on the line of a decision marker
    # comment; on any other comment line it is a finding like any other spec path. Every comment syntax of
    # the data formats is read; keys and string values are data and are never read. One finding is reported
    # per path, on the line that carries it, and no waiver silences it.

    # the listed directories, each with exactly one trailing slash; none listed turns the check off
    directories = [
      stripped + _SLASH for entry in self._settings.spec_link_paths
      if (stripped := entry.strip().removeprefix(_DOT_SLASH).rstrip(_SLASH))
    ]

    # guard: no spec directory is configured, so the check is off
    if not directories:
      return

    # each line of each comment, with its content when the comment stands on lines of its own
    for start, end in spans:
      first_line = self._source.line_of(start)
      contents = self._source.comments.read_lines(start, end)
      for shift, part in enumerate(self._source.text[start:end].split(_NEWLINE)):
        line = first_line + shift
        is_decision = contents.get(line, "").startswith(_DECISION_HEAD)

        # each path the line names; a decision-record token on a decision line is the one allowed link
        for match in _SPEC_PATH_RE.finditer(part):
          path = match.group(_SPEC_PATH_GROUP).removeprefix(_DOT_SLASH)
          if is_decision and match.group(_SPEC_RECORD_GROUP):
            continue
          if any(path.startswith(directory) for directory in directories):
            self._log.add(line, CHECK_SPEC_LINK,
                          f"comment points at the spec file `{path}`: a spec path goes stale when the spec moves; "
                          "state the rule itself")

  def _check_markers(self, spans: list[tuple[int, int]]) -> None:
    """
    Check the clause of every marker comment and the shape of every knowledge block.

    Args:
      spans: Start and end offsets of the comments of the file.
    """

    # Domain(datatool.marker-grammar):
    # # What a marker comment must carry
    # A marker is a comment line that starts with a fixed prefix, and each one carries a clause after its
    # colon: a temporary marker, a reference, an optimisation note, a limit, a decision and a waiver with
    # nothing after the colon are findings. Two markers also have a shape. A limit names its ceiling and
    # its upgrade path with a comma between them. A decision names its choice and its reason with a dash
    # between them: an em dash, or a hyphen with whitespace before it and whitespace or the end of the line
    # after it, so a hyphen inside a word does not count. A data file has no condition for a guard to stand
    # above, so a guard is no marker here. None of these findings can be waived. A contract block is the
    # exception in form: its header stands alone on its line and the promise follows on the comment lines
    # directly below, so a header that carries text after its colon is a finding, and so is one with no
    # text below it. A domain block names its group in brackets: the group has at least two segments
    # separated by dots, each a lowercase letter followed by lowercase letters, digits and hyphens, the
    # first text line below the header is the title of the block, and a block parked under the reserved
    # unfiled group is reported until it gets a real group. The lines of a block are the adjacent comment
    # lines below its header, up to the next header. A knowledge block stands apart: a blank line
    # separates its run of comment lines from what is above and from what is below, and no other comment
    # is glued to it. The start of the file counts as a separation above, and so does the opening line of
    # the construct that holds the block when the block is indented deeper than that line: a line that
    # opens a bracket, a mapping key or a sequence item whose value, past an anchor or a tag, is nested
    # below it. A table header holds the unindented lines below it, so it counts whatever their column.
    # The end of the file counts as a separation below. Any other run of adjacent
    # comment lines is a purpose comment and never starts with a capital letter: its first line is
    # judged, the lines that continue it are not, and a marker and the text of a knowledge block keep
    # their own capitals.

    # the content of every comment line that stands on lines of its own, the comment each line belongs to,
    # and the line each comment begins its text on
    contents: dict[int, str] = {}
    covered: dict[int, int] = {}
    openings: list[int] = []
    for idx, ( start, end ) in enumerate(spans):
      found = self._source.comments.read_lines(start, end)
      contents.update(found)
      if found:
        lines = range(self._source.line_of(start), self._source.line_of(end - 1) + 1)
        covered.update(dict.fromkeys(lines, idx))
        openings.append(min(found))

    # each line is judged as the marker it opens with, if any; a header also by where its block stands
    block_lines: set[int] = set()
    for line in sorted(contents):
      self._check_marker(line, contents)
      is_header = contents[line] == _CONTRACT_HEADER or _DOMAIN_RE.fullmatch(contents[line]) is not None
      if is_header:
        block_lines.update(( line, *self._list_block_lines(line, contents) ))
      if is_header and line in covered:
        self._check_separation(line, contents, covered, spans)

    # a run of comment lines that is neither a marker nor part of a knowledge block starts with a lowercase
    # letter; only the comment that opens the run is judged, never one that continues it
    for line in openings:
      is_capital = contents[line][:1].isupper() and _MARKER_HEAD_RE.match(contents[line]) is None
      opens_run = self._source.line_of(spans[covered[line]][0]) - 1 not in covered
      if is_capital and opens_run and line not in block_lines:
        self._log.add(line, CHECK_BLOCK_COMMENT, _MSG_COMMENT_CAPITAL)

  def _check_separation(self, line: int, contents: dict[int, str], covered: dict[int, int],
                        spans: list[tuple[int, int]]) -> None:
    """
    Check that a knowledge block is separated from what stands above and below it.

    Above, the block stands apart when it opens its run of comment lines after a blank line, the start of the
    file or the opening line of the construct that holds it; below, when a blank line or the end of the file
    follows it.

    Args:
      line: 1-based line of the header of the block.
      contents: Content of every comment line by its line number.
      covered: Index of the comment each line of a standalone comment belongs to, by line number.
      spans: Start and end offsets of the comments of the file.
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
    is_header_first = min(text_line for text_line in contents if first <= text_line <= last) == line
    is_apart = first == 1 or self._layout.is_blank(first - 1) \
      or self._is_opening_line(first - 1, self._source.indent_of(first), spans)
    if not is_header_first or not is_apart:
      self._log.add(line, CHECK_MARKER_CLAUSE, _MSG_BLOCK_NOT_APART_ABOVE)

    # below: a blank line, or the end of the file
    if last < len(self._source.lines) and not self._layout.is_blank(last + 1):
      self._log.add(line, CHECK_MARKER_CLAUSE, _MSG_BLOCK_NOT_APART_BELOW)

  def _is_opening_line(self, line: int, column: int, spans: list[tuple[int, int]]) -> bool:
    """
    Tell whether a line opens a construct that holds the lines below it.

    Args:
      line: 1-based line to judge.
      column: Column the held lines start at. A TOML table header holds them whatever the column; any other
        opener holds them only when the column is deeper than the indent of its own line.
      spans: Start and end offsets of the comments of the file.

    Returns:
      True for a TOML table header, and, when the held lines are indented deeper than the line, for a line whose
      data ends with an opening square or curly bracket in any format, for a YAML key with nothing after its
      colon and for a YAML sequence item without a value, past any anchor or tag; False for any other line.
    """

    # guard: the content of a string or a block scalar opens nothing
    if line in self._layout.opaque_lines:
      return False

    # the data of the line, without the comment that ends it
    text = self._source.lines[line - 1]
    for start, _ in spans:
      if self._source.line_of(start) == line:
        text = text[:self._source.column_of(start)]
        break
    data = text.rstrip()

    # guard: a TOML table header holds the unindented keys below it
    if (toml := self._source.toml) is not None and any(header.line == line for header in toml.headers()):
      return True

    # guard: any other construct holds only the lines indented deeper than its own line
    if column <= self._source.indent_of(line):
      return False

    # guard: an opening bracket at the end of the line holds the lines below it
    if data.endswith(_OPENING_CHARS):
      return True

    # guard: the other openers are YAML ones
    if (scanner := self._source.yaml) is None:
      return False

    # the words of the line before the anchor and the tag of its value
    words = data.split()
    while words and words[-1].startswith(_YAML_PROPERTY_SIGNS):
      words.pop()

    # a bare sequence item, or a key with nothing after its colon, holds the lines below it
    if words == [ _YAML_ENTRY ]:
      return True
    return bool(words) and words[-1].endswith(_YAML_COLON) and any(key.line == line for key in scanner.list_keys())

  def _check_marker(self, line: int, contents: dict[int, str]) -> None:
    """
    Check one comment line as the marker it opens with.

    Args:
      line: 1-based line of the comment line.
      contents: Content of every comment line by its line number.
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
class SourceChecker:
  """
  Checker of one data file.

  Runs every check of the phase over the text of a file and gives the issues no waiver silences.
  """

  def __init__(self, text: str, settings: CheckSettings, *, language: str) -> None:
    """
    Prepare to check the text of a file.

    Args:
      text: Text of the file.
      settings: Settings of the project.
      language: Language the file is written in.
    """

    # the file read into its lines, comments and structure, and the settings of the project
    self._source: DataSource = DataSource(text, language)
    self._settings: CheckSettings = settings

  def find_all_issues(self) -> list[tuple[int, str, str]]:
    """
    Check the file and return the issues that no waiver silences.

    Guarantees:
      - A JSON, JSONC, JSON5, JSON Lines or TOML file that does not parse gets exactly one `parse` issue, on the line
        of the problem or on line 1 when the problem has no place, and no other issue.
      - A YAML file never gets a `parse` issue; one whose structure cannot be followed gets only the checks that
        read lines: tabs in indentation, trailing whitespace and the end of file, line length, and a tool directive.
      - The comment checks run only for YAML, TOML, JSONC and JSON5 files with a known structure.
      - An issue of a waivable check is left out when a waiver covers its line; an issue of any other check is
        never left out.

    Returns:
      The issues left after waivers, each as its 1-based line, its check and its message.
    """

    # Contract:
    # A JSON, JSONC, JSON5, JSON Lines or TOML file that does not parse gets exactly ONE `parse` issue, on the
    # line of the problem or on line 1 when the problem has no place, and NO other issue. A YAML file never gets
    # a `parse` issue; one whose structure cannot be followed gets only the checks that read lines: tabs in
    # indentation, trailing whitespace and the end of file, line length, and a tool directive. The comment checks
    # run only for YAML, TOML, JSONC and JSON5 files with a known structure. An issue of a waivable check is left
    # out when a waiver covers its line; an issue of any other check is NEVER left out.

    # Domain(datatool.lint-pipeline):
    # # What a file that does not parse gets
    # A JSON, JSONC, JSON5, JSON Lines or TOML file that does not parse gets one parse finding, on the line
    # the reader names or on the first line, and nothing else: its layout and its comments cannot be read
    # with certainty, and a waiver guessed from its raw text could silence a real finding. A YAML file is
    # never reported as unparseable, since YAML syntax is the external linter's; when the checker's own
    # reading cannot follow it, the file gets the checks that read lines alone.

    # guard: a file that does not parse is reported once, where the problem is, and gets no other check
    if (error := self._source.error) is not None:
      return [ ( error.line if error.line is not None else 1, CHECK_PARSE, str(error) ) ]

    # the line checks need no structure and always run
    layout = SourceLayout(self._source)
    log = IssueLog()
    LineChecker(layout, self._settings, log).check_lines()

    # guard: a YAML file the scanner cannot follow has no known structure and no comments
    if (scanner := self._source.yaml) is not None and not scanner.is_followed():
      return log.issues

    # a file with a known structure gets every check
    LayoutChecker(layout, self._settings, log).check_layout()
    JsonChecker(layout, self._settings, log).check_json()
    TomlChecker(layout, self._settings, log).check_toml()

    # Domain(datatool.lint-pipeline):
    # # Which files get the comment checks
    # The comment rules — the purpose comment of a block, the place of a comment, the clause and the
    # separation of a marker, the language of a comment, spec paths and double backticks in a comment —
    # apply to the formats that have comments:
    # YAML, TOML, JSONC and JSON5. JSON and JSON Lines have no comments and get none of them, and neither
    # does a file that does not parse or a YAML file the checker's own reading cannot follow.

    # the comment checks, for a format that has comments
    if self._source.language in COMMENT_LANGUAGES:
      CommentChecker(layout, self._settings, log).check_comments()

    # Domain(datatool.lint-pipeline):
    # # Which checks a waiver may silence
    # A waiver exists for the rules that have a legitimate exception, where the data can be right as written:
    # a repeated key, a trailing comma and the language of a comment. Every finding of the external linter
    # can be waived too. The rules of form have no exception and ignore waivers: indentation, line length,
    # blank lines, whitespace, the layout of JSON and of TOML, the purpose comment of a block, the place of
    # a comment, the clause and the separation of a marker, a spec path and double backticks in a comment,
    # a tool directive, and a file that does not parse.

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
  issues = SourceChecker(text, settings, language = target.language).find_all_issues()
  return [ Finding(target.rel, line, check, message) for line, check, message in issues ]


def main(argv: list[str]) -> int:
  """
  Run the `dcf` phase and print its findings.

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
