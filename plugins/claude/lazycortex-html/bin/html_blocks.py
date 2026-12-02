#!/usr/bin/env python3

from __future__ import annotations

import argparse
import hashlib
import json
import posixpath
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import html_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_markup import (  # noqa: E402
  CommentReader,
  MarkupOutline,
  MarkupParseError,
  MarkupTokenizer,
  TokenKind,
)


# The public names of the module: the verb's own classes, functions and wire keys.
__all__ = [
  "KEY_BLOCKS", "KEY_LINE", "KEY_LINES", "KEY_MARKER", "KEY_MARKERS",
  "BlockScanner", "BlocksRequest", "BlocksRequestError", "MarkupDocument", "answer_request", "main",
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


# Encoding of the request and of the owner digest.
_ENCODING = "utf-8"

# Encoding a source file is read in: UTF-8 with a leading byte order mark, when the file has one, left out.
_SOURCE_ENCODING = "utf-8-sig"

# Codec error handler that turns a byte that is not valid text into a replacement mark instead of failing.
_DECODE_LOSSY = "replace"

# File-name ending of a standalone style sheet, compared without regard to case.
_SHEET_SUFFIX = ".css"

# The separator of a request path, the segment that leaves a directory, and the character no text holds.
_PATH_SEP = "/"
_PARENT_DIR = ".."
_NUL = "\x00"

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
class MarkupDocument:
  """
  Source file read as markup, template or style sheet, with its comment lines and the digests of what they describe.

  Answers which lines are comments and, for each, the symbol and the digest of the construct it describes. A file
  that cannot be parsed is read without context.
  """

  def __init__(self, text: str, *, is_css: bool = False) -> None:
    """
    Read a text into its comment lines and its structure.

    Args:
      text: Text of the file.
      is_css: Whether the file is a standalone style sheet rather than markup.
    """

    # the raw text backs the whole-file digest, and a style sheet names no construct
    self._text: str = text
    self._is_css: bool = is_css

    # the structure of the file, absent when it cannot be parsed
    self._outline: MarkupOutline | None = None

    # the content of each comment line by its 1-based line, and the comment token each line belongs to
    self._lines: dict[int, str] = {}
    self._line_tokens: dict[int, int] = {}

    # a file that parses gives its comments with their place in the structure
    reader = CommentReader(text)
    try:
      tokens = MarkupTokenizer(text, is_css = is_css).parse_tokens()
      self._outline = MarkupOutline(text, tokens)
    # a file that does not parse is read without context, the best reading left
    except MarkupParseError:
      self._lines = reader.read_loose_lines()
      return

    # the comment lines of the file, judged line by line over all its comments
    comments = [ idx for idx, token in enumerate(tokens) if token.kind is TokenKind.COMMENT ]
    self._lines = reader.read_all_lines([ ( tokens[idx].start, tokens[idx].end ) for idx in comments ])

    # each comment line belongs to the last comment that stands on it
    for idx in comments:
      spanned = range(reader.line_of(tokens[idx].start), reader.line_of(tokens[idx].end - 1) + 1)
      self._line_tokens.update(dict.fromkeys(( line for line in spanned if line in self._lines ), idx))

  @property
  def is_parsed(self) -> bool:
    """
    Whether the file was parsed into a structure.

    Notes:
      - A file that does not parse still gives comment lines, read without context.
    """

    return self._outline is not None

  @property
  def comment_lines(self) -> dict[int, str]:
    """
    Content of every comment line of the file by its 1-based line number.

    A line that holds anything but comments and whitespace gives no line.
    """

    return self._lines

  def digest_at(self, line: int) -> str:
    """
    Return the digest of the construct the comment on a line describes.

    Guarantees:
      - For a file that parses, the digest is unchanged by re-indentation outside the text of an element that keeps
        its whitespace, by comment edits, by a change of line position and by edits outside the owner, and changes
        when a tag, an attribute, a text, a template construct or a style declaration inside the owner changes.
      - A file that does not parse is digested from its whole text.

    Args:
      line: 1-based line number of a comment line.

    Returns:
      The hex digest; the digest of the whole text when the file has no structure or the line holds no comment.
    """

    # Contract:
    # For a file that parses, the digest is unchanged by re-indentation outside the text of an element that
    # keeps its whitespace, by comment edits, by a change of line position and by edits outside the owner,
    # and changes when a tag, an attribute, a text, a template construct or a style declaration inside the
    # owner changes.
    # A file that does not parse is digested from its whole text.

    # guard: no structure, or no comment on that line — the whole file is the only owner there is
    if self._outline is None or line not in self._line_tokens:
      return self.digest_whole()
    return self._hash(self._outline.canonical_of(self._line_tokens[line]))

  def digest_whole(self) -> str:
    """
    Return the digest of the whole text.

    Returns:
      The hex digest of the text of the file.
    """

    return self._hash(self._text)

  def symbol_at(self, line: int) -> str | None:
    """
    Return the symbol of the named template blocks around the comment on a line.

    Args:
      line: 1-based line number of a comment line.

    Returns:
      The dotted symbol, or None for a style sheet, a file that does not parse, a line with no comment, or a comment
      outside every named block.
    """

    # guard: a style sheet, an unparsed file and a line with no comment name no construct
    if self._outline is None or self._is_css or line not in self._line_tokens:
      return None
    return self._outline.symbol_of(self._line_tokens[line])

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


# ----------------------------------------------------------------------------------------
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


# ----------------------------------------------------------------------------------------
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

    # the file's text as it is on disk, line ends included; a file that is not text is probed for its
    # headers, one that cannot be opened is not
    path = self._repo / rel
    try:
      text = path.read_bytes().decode(_SOURCE_ENCODING)
    except UnicodeDecodeError:
      return self._make_unreadable_entry(self._probe_headers(path))
    except (OSError, ValueError):
      return self._make_unreadable_entry(None)

    # guard: bytes that decode but hold no lines of text say nothing about the file
    if _NUL in text:
      return self._make_unreadable_entry(None)

    # the comment runs the markers open; the last comment of a run places it in the structure
    document = MarkupDocument(text, is_css = rel.lower().endswith(_SHEET_SUFFIX))
    blocks: list[_Block] = []
    for marker, line, lines in self._find_all_runs(document.comment_lines):
      last = line + len(lines) - 1
      blocks.append({
        KEY_MARKER: marker,
        KEY_LINE: line,
        KEY_LINES: lines,
        _KEY_SYMBOL: document.symbol_at(last),
        _KEY_OWNER: document.digest_at(last),
      })
    return { _KEY_READABLE: True, _KEY_PARSED: document.is_parsed, KEY_BLOCKS: blocks }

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

  def _probe_headers(self, path: Path) -> list[_Header] | None:
    """
    Find the marker headers of a file that is not valid text.

    Args:
      path: Path of the file.

    Returns:
      The headers found in file order, or None when the file cannot be opened or its text holds a null character.
    """

    # Domain(htmltool.marker-grammar):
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

    # every comment line a marker matches, whatever the rest of the file holds
    headers: list[_Header] = []
    for line, content in sorted(CommentReader(text).read_loose_lines().items()):
      marker = self._match_marker(content)
      if marker is not None:
        headers.append({ KEY_MARKER: marker, KEY_LINE: line, _KEY_CONTENT: content })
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

    # Domain(htmltool.marker-grammar):
    # # Where a marked comment block starts and ends in markup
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
    argv: Command-line arguments, without the program name.

  Returns:
    The exit code of the answer.

  Raises:
    SystemExit: If the command line cannot be parsed or asks for its help text.
  """

  # the root the request's paths are relative to
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-html knowledge-blocks")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # the request's paths are relative to the given directory exactly, not to the checkout it sits in; with
  # none given the root of the repository the process stands in is taken
  repo = Path(args.cwd).resolve() if args.cwd is not None else html_locator.query_repo_root(None)

  # the request comes on stdin and the answer leaves as one JSON line of plain ASCII
  code, answer = answer_request(sys.stdin.buffer.read(), repo)
  print(json.dumps(answer))
  return code


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
