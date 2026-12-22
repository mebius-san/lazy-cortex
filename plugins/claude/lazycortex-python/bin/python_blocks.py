#!/usr/bin/env python3

from __future__ import annotations

import argparse
import ast
import bisect
import hashlib
import io
import json
import posixpath
import re
import sys
import tokenize
from dataclasses import dataclass
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import NoReturn


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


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

# The span of one class or function: its first and last 1-based line, its dotted qualified name and its node.
_Span = tuple[int, int, str, ast.AST]


# Encoding of the source files, of the request and of the owner digest.
_ENCODING = "utf-8"

# Encoding a source file is read in: UTF-8 with a leading byte order mark, when the file has one, left out of the
# text, as Python itself reads a source file.
_SOURCE_ENCODING = "utf-8-sig"

# Codec error handler that turns a byte that is not valid text into a replacement mark instead of failing.
_DECODE_LOSSY = "replace"

# Node types whose leading string statement is a docstring, dropped before serialisation.
_DOCSTRING_OWNERS = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)

# Node types that own the blocks written inside their body, and that give a block its symbol.
_SCOPE_OWNERS = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)

# The syntax-tree field holding a module, class or function body.
_BODY_FIELD = "body"

# Fields a newer Python grammar added, with the value its parser writes when the new syntax is not used;
# a field at that value renders like its absence on an older Python.
_NEUTRAL_FIELDS = { "is_lazy": 0 }

# The comment decoration of Python: the hash sign and at most one space after it.
_DECORATION_RE = re.compile(r"^# ?")

# A line holding nothing but a comment, as a reading without the tokenizer sees it.
_COMMENT_LINE_RE = re.compile(r"^\s*(#.*)$")

# The line ends Python itself reads in a source file, and the carriage-return forms of them it reads as `\n`.
_PYTHON_LINE_END_RE = re.compile(r"\r\n|\r|\n")
_CARRIAGE_RETURN_RE = re.compile(r"\r\n?")

# The line end a reported line number counts: `\n`, alone or after `\r`; nothing else ends a line.
_LINE_FEED = "\n"

# The character a lossy read of bytes that are not text in a single-byte-compatible encoding, such as UTF-16,
# leaves between letters; a text holding it says nothing about its lines.
_NUL = "\x00"

# A path segment that leaves the directory holding it.
_PARENT_SEGMENT = ".."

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

# Name the verb goes by in its usage text, and the argument that names the repository root.
_PROG = "lazycortex-python knowledge-blocks"
_ARG_CWD = "--cwd"

# Exit codes of the verb: an answered request, and a request that cannot be answered as a whole.
_EXIT_OK = 0
_EXIT_FAILED = 1


# ----------------------------------------------------------------------------------------
class OwnerIndex:
  """
  Index of one source file that maps a comment block's line to the code owning it.
  """

  def __init__(self, source: str) -> None:
    """
    Prepare owner lookups for one source file.

    Construction is cheap and never fails: a file that does not parse as Python is accepted and owned as a whole.

    Args:
      source: Full text of the source file.
    """
    # the raw text backs both the parse and the whole-file fallback for a file that is not Python
    self._source: str = source

    # opt: the module is parsed once, on the first lookup, and reused; correct because the source text is fixed
    # at construction and never changes afterwards
    self._tree: ast.Module | None = None
    self._parsed: bool = False

    # opt: the innermost class or function of every line is mapped once, on the first lookup, and reused; correct
    # because it depends only on the parsed module, which never changes
    self._scopes: list[tuple[ast.AST, str] | None] | None = None

    # opt: the last line of every top-level statement is listed once, on the first module-level lookup, and
    # reused; correct because it depends only on the parsed module, which never changes
    self._stmt_ends: list[int] | None = None

    # opt: the digest of each owner is computed once, on the first block it owns, and reused for every other
    # block it owns; correct because the owner's code depends only on the parsed module, which never changes
    self._digests: dict[int, str] = {}

  @property
  def is_parsed(self) -> bool:
    """
    Whether the source file parses as Python.
    """
    return self._parse() is not None

  def digest_at(self, line: int) -> str:
    """
    Return the digest of the code that owns the block written at `line`.

    A file that does not parse as Python is owned as a whole, so its digest covers the entire text.

    Guarantees:
      - For a file that parses as Python, the digest is unchanged by reformatting, comments,
        docstrings and line position of the owning code, and by edits outside the owner.
      - The digest is identical across supported Python versions for the same code.
      - A file that does not parse as Python is digested from its whole text.

    Args:
      line: 1-based line of the block's header.

    Returns:
      Hex sha256 digest of the owner's canonical form.
    """

    # Contract:
    # For a file that parses as Python, the digest is unchanged by reformatting, comments,
    # docstrings and line position of the owning code, and by edits outside the owner.
    # The digest is identical across supported Python versions for the same code.
    # A file that does not parse as Python is digested from its whole text.

    # Domain(pytool.marker-grammar):
    # # The Python code a comment block describes
    # A comment block describes the nearest construct that contains it. Written inside a function
    # or method, it describes that whole function or method. Written directly in a class body, it
    # describes the whole class, methods included. At the top level of a module it describes the
    # statement it sits inside or, since a comment describes what comes after it, the statement that
    # follows it, and the whole module when nothing follows. Where constructs nest, the innermost
    # one wins. A file that is not valid Python has no constructs, so the whole file is described.

    # the module, parsed on the first lookup
    tree = self._parse()

    # guard: not Python — the whole file is the only owner there is
    if tree is None:
      return self.digest_whole()

    # the owner's digest, serialised only for the first block it owns
    owner = self._find_owner_at(tree, line)
    key = id(owner)
    if key not in self._digests:
      self._digests[key] = self._hash(self._serialise(owner))
    return self._digests[key]

  def digest_whole(self) -> str:
    """
    Return the digest of the entire source text.

    Returns:
      Hex sha256 digest of the whole file text.
    """
    return self._hash(self._source)

  def symbol_at(self, line: int) -> str | None:
    """
    Return the dotted qualified name of the innermost class or function holding `line`.

    Args:
      line: 1-based line of the block's header.

    Returns:
      The qualified name such as `Class.method`, or None when the file does not parse as Python or no class or
      function holds the line.
    """
    # the module, parsed on the first lookup
    tree = self._parse()

    # guard: not Python — no named construct to anchor to
    if tree is None:
      return None

    # the innermost function or class holding the line, if any
    scope = self._find_scope_at(tree, line)
    return scope[1] if scope is not None else None

  def _parse(self) -> ast.Module | None:
    """
    Parse the source on first use and return the module.

    Returns:
      The parsed module, or None when the source does not parse as Python.
    """
    # guard: already parsed — the cached result stands
    if self._parsed:
      return self._tree

    # first lookup: parse once and remember the outcome, a failure included
    self._parsed = True
    try:
      self._tree = ast.parse(self._source)
    except (SyntaxError, ValueError, RecursionError):
      self._tree = None
    return self._tree

  @classmethod
  def _collect_spans(cls, node: ast.AST, prefix: str, spans: list[_Span]) -> None:
    """
    Collect the line span, qualified name and node of every class and function below a node.

    Args:
      node: Syntax-tree node whose descendants are visited.
      prefix: Dotted qualified name of the scope that holds `node`, empty at module level.
      spans: List that receives one `(first line, last line, qualified name, node)` entry per class or function,
        each one before the classes and functions nested in it.
    """
    # descend the tree carrying the dotted name of every class and function already entered
    for child in ast.iter_child_nodes(node):
      if isinstance(child, _SCOPE_OWNERS):
        qualname = f"{prefix}.{child.name}" if prefix else child.name
        spans.append(( child.lineno, child.end_lineno or child.lineno, qualname, child ))
        cls._collect_spans(child, qualname, spans)
      else:
        cls._collect_spans(child, prefix, spans)

  def _find_scope_at(self, tree: ast.Module, line: int) -> tuple[ast.AST, str] | None:
    """
    Find the innermost class or function whose span holds `line`.

    Args:
      tree: Parsed module of the file.
      line: 1-based line of the block's header.

    Returns:
      The node and dotted qualified name of the innermost class or function holding `line`, wherever it is
      defined, or None when none holds it.
    """
    # first lookup: every line of every class and function span is mapped once; a nested span is collected
    # after the span holding it, so it overwrites it and the innermost one stays
    if self._scopes is None:
      spans: list[_Span] = []
      self._collect_spans(tree, "", spans)
      self._scopes = [ None ] * (max(( span[1] for span in spans ), default = 0) + 1)
      for first, last, qualname, node in spans:
        self._scopes[first:last + 1] = [ ( node, qualname ) ] * (last - first + 1)

    # guard: a line before the file or past the last span's end has no enclosing class or function
    if not 0 <= line < len(self._scopes):
      return None
    return self._scopes[line]

  def _find_owner_at(self, tree: ast.Module, line: int) -> ast.AST:
    """
    Find the node that owns a block written at `line`.

    Args:
      tree: Parsed module of the file.
      line: 1-based line of the block's header.

    Returns:
      The innermost function or class whose span holds `line`, else the top-level statement that
      holds or follows it, else the module itself.
    """
    # the innermost function or class holding the line wins, and no module-level statement is consulted
    scope = self._find_scope_at(tree, line)
    if scope is not None:
      return scope[0]

    # first module-level lookup: the last line of every top-level statement, in file order, listed once
    if self._stmt_ends is None:
      self._stmt_ends = [ stmt.end_lineno or stmt.lineno for stmt in tree.body ]

    # at module level the containing statement owns the block, else the one right after it: the first statement
    # that ends on or after the line, since the statements follow each other without overlapping
    index = bisect.bisect_left(self._stmt_ends, line)
    return tree.body[index] if index < len(tree.body) else tree

  @classmethod
  def _serialise(cls, node: object) -> str:
    """
    Render a syntax-tree value in a canonical form stable across supported Python versions.

    Args:
      node: A syntax-tree node, a list of them, or a leaf value.

    Returns:
      The canonical text of `node`.
    """

    # Decision: an own walker, not `ast.dump` — its output changed in Python 3.13 (empty optional fields
    # omitted), so a daemon and a session on either side of that release would disagree on every digest.
    # A field a later grammar adds is rendered only when it departs from its plain-syntax value, for the
    # same reason (Python 3.15 writes `is_lazy` on every import).

    # guard: a list has no fields of its own — it renders element by element
    if isinstance(node, list):
      return "[" + ",".join(cls._serialise(item) for item in node) + "]"

    # guard: a leaf value has no fields — it renders by its repr
    if not isinstance(node, ast.AST):
      return repr(node)

    # each field in declaration order; empty optional fields are skipped, so a field a newer Python
    # adds with an empty default leaves the form unchanged
    parts: list[str] = []
    for name, raw in ast.iter_fields(node):
      docstring_body = name == _BODY_FIELD and isinstance(node, _DOCSTRING_OWNERS) and isinstance(raw, list)
      value = cls._strip_docstring(raw) if docstring_body else raw

      # guard: an empty optional field, or a newer field at its plain-syntax value, contributes nothing
      if value is None or value == [] or (name in _NEUTRAL_FIELDS and value == _NEUTRAL_FIELDS[name]):
        continue
      parts.append(f"{name}={cls._serialise(value)}")

    # the node type name heads its own fields
    # waiver: stdlib `ast` nodes carry no class-name accessor; the node type name is the canonical identifier
    return f"{type(node).__name__}({','.join(parts)})"

  @staticmethod
  def _strip_docstring(body: list[ast.stmt]) -> list[ast.stmt]:
    """
    Drop a leading docstring statement from a body.

    Args:
      body: Statements of a module, class or function body.

    Returns:
      `body` without its first statement when that statement is a bare string literal.
    """
    # guard: the body does not open with a string literal — there is no docstring to drop
    if not (body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)):
      return body
    return body[1:]

  @staticmethod
  def _hash(text: str) -> str:
    """
    Return the hex digest of a canonical form.

    Args:
      text: Text to digest.

    Returns:
      Hex sha256 digest of `text`.
    """
    return hashlib.sha256(text.encode(_ENCODING)).hexdigest()


# ----------------------------------------------------------------------------------------
class BlocksRequestError(Exception):
  """
  Error for a request that cannot be answered as a whole.

  Its message states why the request was rejected.
  """


# ----------------------------------------------------------------------------------------
class RequestArgumentParser(argparse.ArgumentParser):
  """
  Argument parser of the `knowledge-blocks` verb.

  Reports a usage error as a request that cannot be answered as a whole instead of ending the process with a usage
  exit.
  """

  def error(self, message: str) -> NoReturn:
    """
    Reject a command line that cannot be read.

    Args:
      message: Description of the usage error.

    Raises:
      BlocksRequestError: Always; this method never returns.
    """
    # a command line that cannot be read is a request that cannot be answered, not a usage exit
    raise BlocksRequestError(f"the command line cannot be read: {message}")


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class BlocksRequest:
  """
  Validated request of the `knowledge-blocks` verb.

  Carries the files to scan and the marker headers whose comment blocks are wanted.

  Guarantees:
    - Every marker pattern is already compiled.

  Attributes:
    files: Repo-relative paths of the files to scan, in request order.
    markers: Compiled header pattern of each marker id, in request order.
  """

  files: list[str]
  markers: dict[str, re.Pattern[str]]

  @classmethod
  def parse(cls, raw: bytes) -> BlocksRequest:
    """
    Build a request from the raw bytes read on stdin.

    Args:
      raw: One UTF-8 JSON object holding `files`, a list of path strings, and `markers`, a map of marker id to
        pattern string.

    Returns:
      The validated request with every pattern compiled.

    Raises:
      BlocksRequestError: If the bytes are not a JSON document, the document is not an object, `files` is not a
        list of strings, `markers` is not a map of strings, or a pattern does not compile.
    """
    # the request is one JSON document in UTF-8; one nested too deep to decode is not one the verb can read
    try:
      data = json.loads(raw.decode(_ENCODING))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
      raise BlocksRequestError(f"the request is not JSON: {error}") from error

    # guard: the request is a JSON object
    if not isinstance(data, dict):
      raise BlocksRequestError("the request must be a JSON object")
    files = data.get(_KEY_FILES)
    markers = data.get(KEY_MARKERS)

    # guard: the files are a list of path strings
    if not isinstance(files, list) or not all(isinstance(rel, str) for rel in files):
      raise BlocksRequestError(f"`{_KEY_FILES}` must be a list of strings")

    # guard: the markers map an id to a pattern, both strings
    if not isinstance(markers, dict) or not all(isinstance(pattern, str) for pattern in markers.values()):
      raise BlocksRequestError(f"`{KEY_MARKERS}` must map a marker id to a pattern string")

    # every pattern compiles, or the request as a whole cannot be answered; a repeat count too large or a nesting
    # too deep for the compiler is a pattern that does not compile
    compiled: dict[str, re.Pattern[str]] = {}
    for marker, pattern in markers.items():
      try:
        compiled[marker] = re.compile(pattern)
      except (re.error, OverflowError, RecursionError) as error:
        raise BlocksRequestError(f"the pattern of marker `{marker}` does not compile: {error}") from error
    return cls(files = list(files), markers = compiled)


# ----------------------------------------------------------------------------------------
class BlockScanner:
  """
  Finder of the comment blocks that marker headers open in Python source files.

  Reads each requested file from disk and answers with its blocks, each tied to the code that owns it.
  """

  def __init__(self, *, repo: Path, markers: dict[str, re.Pattern[str]]) -> None:
    """
    Prepare a scanner for one request.

    Args:
      repo: Repository root the scanned paths are relative to.
      markers: Compiled header pattern of each marker id, applied to a comment line's content.
    """
    # the root the request's paths are relative to, and the headers that open a block, in request order
    self._repo: Path = repo
    self._markers: dict[str, re.Pattern[str]] = markers

  def scan_file(self, rel: str) -> _FileEntry:
    """
    Answer for one file with the marked comment blocks it holds.

    Guarantees:
      - A file that cannot be answered in full never raises: it yields an entry that says so.
      - A file that cannot be opened or is not valid UTF-8 has `readable` false and no blocks.
      - A file that reads but is not valid Python has `parsed` false and still carries its blocks.
      - The `headers` of a file that cannot be opened at all is None and never an empty list, so a caller can
        tell a file that names nothing from one that may hold anything; so is that of a path that is absolute or
        leaves the repository root, which is never read, and of bytes that do not read as lines of text.
      - A block's `line` and a header's `line` count only `\n` and `\r\n` as line ends.

    Args:
      rel: Path of the file relative to the repository root.

    Returns:
      The file's entry with `readable`, `parsed` and `blocks`, in file order, each with its marker id, header line,
      comment contents, symbol and owner digest. An unreadable file's entry also carries `headers`.
    """

    # Contract:
    # A file that cannot be answered in full never raises: it yields an entry that says so. A file that
    # cannot be opened or is not valid UTF-8 has `readable` false and no blocks, and a file that reads but
    # is not valid Python has `parsed` false and still carries its blocks.
    # The `headers` of a file that cannot be opened at all is None and NEVER an empty list, so a caller
    # can tell a file that names nothing from one that may hold anything; so is that of a path that is
    # absolute or leaves the repository root, which is NEVER read, and of bytes that do not read as lines.
    # A block's `line` and a header's `line` count only `\n` and `\r\n` as line ends.

    # guard: a path that is absolute or climbs out of the repository root is never read, so nothing is known of it
    if posixpath.isabs(rel) or posixpath.normpath(rel).split("/")[0] == _PARENT_SEGMENT:
      return self._make_unreadable_entry(None)

    # the file's bytes as they stand; a file that is not text is probed for its headers, one that cannot be
    # opened is not
    path = self._repo / rel
    try:
      raw = path.read_bytes()
      text = raw.decode(_SOURCE_ENCODING)
    except UnicodeDecodeError:
      return self._make_unreadable_entry(self._probe_headers(raw))
    except (OSError, ValueError):
      return self._make_unreadable_entry(None)

    # Python reads every carriage-return line end as `\n`, so it numbers its own lines on that text; each of
    # those lines is mapped back to the line an editor and git count
    python_text = _CARRIAGE_RETURN_RE.sub(_LINE_FEED, text)
    lines_of_rows = self._map_rows(text)

    # the comment runs the markers open, and the owner of each one, both on Python's own line numbers
    index = OwnerIndex(python_text)
    runs = self._find_all_runs(self._read_comment_lines(python_text))
    try:
      owners = [ ( index.symbol_at(row), index.digest_at(row) ) for _marker, row, _lines in runs ]
      parsed = index.is_parsed
    # a syntax tree too deep to walk is a file that cannot be parsed: the whole text owns every block
    except RecursionError:
      owners = [ ( None, index.digest_whole() ) for _run in runs ]
      parsed = False

    # one block per run, in file order, at the line an editor shows its header on
    blocks: list[_Block] = [
      { KEY_MARKER: marker, KEY_LINE: lines_of_rows[row - 1], KEY_LINES: lines, _KEY_SYMBOL: symbol,
        _KEY_OWNER: digest }
      for ( marker, row, lines ), ( symbol, digest ) in zip(runs, owners, strict = True)
    ]
    return { _KEY_READABLE: True, _KEY_PARSED: parsed, KEY_BLOCKS: blocks }

  @staticmethod
  def _map_rows(text: str) -> list[int]:
    """
    Map each line Python counts in a text to the line an editor and git count it on.

    Args:
      text: Text as read from the file, its line ends untouched.

    Returns:
      For each line Python counts, in order, the 1-based line it starts on.
    """

    # Domain(pytool.marker-grammar):
    # # Which line a block is reported on
    # A block is reported on the line an editor and git show it on: a line ends at a line feed, a carriage
    # return followed by a line feed is one line end, and nothing else ends a line. Python itself also ends a
    # line at a carriage return that stands alone, so its own count runs ahead of that after such a character;
    # every line Python counts is reported as the line it starts on.

    # the first Python line starts on line 1; each line end opens the next Python line, on the same line when
    # it is a carriage return that stands alone
    lines = [ 1 ]
    for end in _PYTHON_LINE_END_RE.finditer(text):
      lines.append(lines[-1] + (1 if end.group().endswith(_LINE_FEED) else 0))
    return lines

  @staticmethod
  def _make_unreadable_entry(headers: list[_Header] | None) -> _FileEntry:
    """
    Build the entry of a file that cannot be read as text.

    Args:
      headers: Marker header lines found in the file, or None when the file cannot be opened at all.

    Returns:
      An entry with `readable` and `parsed` false, no blocks, and the given `headers`.
    """
    return { _KEY_READABLE: False, _KEY_PARSED: False, KEY_BLOCKS: [], _KEY_HEADERS: headers }

  def _probe_headers(self, raw: bytes) -> list[_Header] | None:
    """
    List the marker header lines of a file that is not valid UTF-8.

    Args:
      raw: The file's bytes.

    Returns:
      The marker id, 1-based line and content of every comment line a marker pattern matches, in line order, or
      None when the bytes do not read as lines of text at all.
    """
    # the bytes as they stand, with every undecodable one replaced: a header line of plain text survives
    text = raw.decode(_SOURCE_ENCODING, errors = _DECODE_LOSSY)

    # guard: bytes of a wide encoding read as text with a null between letters, so nothing is known of their lines
    if _NUL in text:
      return None

    # every comment line a marker matches, whatever the rest of the file holds, at the line an editor shows it on
    lines_of_rows = self._map_rows(text)
    headers: list[_Header] = []
    for row, content in sorted(self._read_comment_lines_lossy(_CARRIAGE_RETURN_RE.sub(_LINE_FEED, text)).items()):
      marker = self._match_marker(content)
      if marker is not None:
        headers.append({ KEY_MARKER: marker, KEY_LINE: lines_of_rows[row - 1], _KEY_CONTENT: content })
    return headers

  @classmethod
  def _read_comment_lines(cls, text: str) -> dict[int, str]:
    """
    Read the lines of a source text that hold only a comment.

    Args:
      text: Full text of the source file.

    Returns:
      The content of each comment line by its 1-based line, without the comment decoration.
    """

    # Domain(pytool.marker-grammar):
    # # What a comment line is in Python
    # A comment line is a line that holds a comment and nothing else. A comment that trails code on the same
    # line is not one, and neither is text that merely looks like a comment inside a string literal or a
    # docstring. Its content is the comment without the hash sign and without at most one space after it,
    # with trailing whitespace dropped; a second hash sign the author wrote stays. A file that cannot be
    # split into tokens is read line by line instead, as the best reading left: there every line that opens
    # with a hash sign counts.

    # the tokenizer separates real comments from string literals and docstrings that merely look like them
    try:
      tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    # a file that does not tokenize is read line by line, the best reading left
    except (tokenize.TokenError, SyntaxError):
      return cls._read_comment_lines_lossy(text)

    # the comments that stand alone on their line, by 1-based line
    return {
      token.start[0]: cls._strip_decoration(token.string) for token in tokens
      if token.type == tokenize.COMMENT and not token.line[:token.start[1]].strip()
    }

  @classmethod
  def _read_comment_lines_lossy(cls, text: str) -> dict[int, str]:
    """
    Read the lines of a text that open with a hash sign, without parsing the text.

    Args:
      text: Text to read, which may not be valid Python.

    Returns:
      The content of each such line by its 1-based line, without the comment decoration.
    """
    # every line that opens with a hash sign, by 1-based line
    found = ( ( number, _COMMENT_LINE_RE.match(line) ) for number, line in enumerate(text.split(_LINE_FEED), 1) )
    return { number: cls._strip_decoration(match.group(1)) for number, match in found if match }

  @staticmethod
  def _strip_decoration(comment: str) -> str:
    """
    Remove the comment decoration from a comment.

    Args:
      comment: Comment text that starts with the hash sign.

    Returns:
      The comment without the hash sign, without at most one space after it, and without trailing whitespace.
    """
    return _DECORATION_RE.sub("", comment, count = 1).rstrip()

  def _match_marker(self, content: str) -> str | None:
    """
    Find the marker whose header pattern a comment line matches.

    Args:
      content: Content of one comment line.

    Returns:
      The id of the first marker, in request order, whose pattern matches from the start of `content`, or None
      when no marker matches.
    """
    return next(( marker for marker, pattern in self._markers.items() if pattern.match(content) ), None)

  def _find_all_runs(self, comments: dict[int, str]) -> list[_Run]:
    """
    Find the runs of adjacent comment lines that marker headers open.

    Args:
      comments: Content of each comment line by its 1-based line.

    Returns:
      One run per header, in file order, with its marker id, the header's line and the contents of its lines.
    """

    # Domain(pytool.marker-grammar):
    # # Where a marked comment block starts and ends
    # A block is a run of adjacent comment lines opened by a line a marker header matches. It runs while the
    # next line is a comment line too and ends at the first line that is not one, or at the next line any
    # marker header matches, which opens a block of its own. A blank line between two comments therefore
    # separates two runs, and comment lines no header opened belong to no block.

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
  Answer one `knowledge-blocks` request.

  Guarantees:
    - A request that cannot be answered as a whole yields exit code 1 and an answer whose `files` is None beside
      an `error` text.
    - A request that can be answered yields exit code 0 and one entry per requested file, whatever state each
      file is in.
    - A single bad file never fails the request.

  Args:
    raw: The request as read from stdin.
    repo: Repository root the request's paths are relative to.

  Returns:
    The exit code and the answer to print as JSON.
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
  Run the `knowledge-blocks` verb.

  Reads one JSON request from stdin and prints one JSON answer line on stdout.

  Notes:
    - A command line that cannot be read, such as an unknown argument or `--cwd` without a value, and a `--cwd` that
      names no directory make a request that cannot be answered as a whole: usage goes to stderr, one JSON line with
      `files` null and an `error` text goes to stdout, and the exit code is 1.

  Args:
    argv: Command-line arguments without the program name; `--cwd` names the repository root, defaulting to the
      current checkout.

  Returns:
    Exit code 0 when the request was answered, 1 when it cannot be answered as a whole.
  """
  # the root the request's paths are relative to; a command line that cannot be read, or one that names a root
  # that is no directory, is a request with no answer
  parser = RequestArgumentParser(prog = _PROG)
  parser.add_argument(_ARG_CWD, default = None)
  try:
    args = parser.parse_args(argv)
    if args.cwd and not Path(args.cwd).is_dir():
      raise BlocksRequestError(f"`{_ARG_CWD}` names no directory: {args.cwd}")
  except BlocksRequestError as error:
    parser.print_usage(sys.stderr)
    print(json.dumps({ _KEY_FILES: None, _KEY_ERROR: str(error) }))
    return _EXIT_FAILED

  # the request comes on stdin and the answer leaves as one JSON line of plain ASCII
  code, answer = answer_request(sys.stdin.buffer.read(), python_locator.query_repo_root(args.cwd))
  print(json.dumps(answer))
  return code


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
