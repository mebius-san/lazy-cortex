#!/usr/bin/env python3

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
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
import js_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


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

# The owner of a comment line: the symbol it sits in, or None, and the owner digest.
_Owner = tuple[str | None, str]


# Encoding of the request, of the parser exchange and of the owner digest.
_ENCODING = "utf-8"

# Encoding a source file is read in: UTF-8 with a leading byte order mark, when the file has one, left out of the
# text.
_SOURCE_ENCODING = "utf-8-sig"

# Codec error handler that turns a byte that is not valid text into a replacement mark instead of failing.
_DECODE_LOSSY = "replace"

# The parser helper beside this module, and the program that runs it.
_HELPER = _BIN / "js-blocks-parse.cjs"
_NODE = "node"

# Seconds the parser may take for one request. A consumer waits 60 seconds for the whole answer, so the limit
# leaves time to stop the parser and answer with a refusal.
_PARSER_TIMEOUT_SEC = 45

# Environment variable naming the Node executable to use instead of the one on PATH.
_NODE_ENV = "LAZYCORTEX_TOOL_NODE"

# What ends a line, as an editor and git count lines: a line feed, alone or after a carriage return. A lone
# carriage return and the Unicode line and paragraph separators end no line.
_LINE_FEED = "\n"
_NEWLINE_RE = re.compile("\\r?\\n")

# The characters that end a line comment inside a line: a lone carriage return and the Unicode line and paragraph
# separators.
_COMMENT_END = "\r" + chr(0x2028) + chr(0x2029)

# A line that opens with a line comment, as a reading without the parser sees it: the comment's text, then what
# follows the character that ends the comment inside the line.
_COMMENT_LINE_RE = re.compile(rf"^\s*//([^{_COMMENT_END}]*)(.*)$")

# A line that opens with the opening fence of a block comment, and the fence that closes one.
_BLOCK_OPEN_RE = re.compile(r"\s*/\*")
_BLOCK_CLOSE = "*/"

# The byte order marks of UTF-16.
_UTF16_MARKS = ( b"\xff\xfe", b"\xfe\xff" )

# Share of the byte pairs that must hold a zero on one side, and only there, for bytes to read as UTF-16:
# one pair in this many.
_UTF16_ZERO_SHARE = 4

# The mark that opens a documentation block comment after its `/*` fence, and the one that leads a continuation line.
_STAR = "*"

# At most one space after a comment decoration.
_ONE_SPACE_RE = re.compile(r"^ ?")

# Request and answer keys of the wire shape.
_KEY_FILES = "files"
KEY_MARKERS = "markers"
_KEY_ERROR = "error"
_KEY_READABLE = "readable"
KEY_PARSED = "parsed"
KEY_BLOCKS = "blocks"
_KEY_HEADERS = "headers"
KEY_MARKER = "marker"
KEY_LINE = "line"
KEY_LINES = "lines"
_KEY_CONTENT = "content"
_KEY_SYMBOL = "symbol"
_KEY_OWNER = "owner_digest"

# Keys of the exchange with the parser helper.
_KEY_SOURCES = "sources"
_KEY_COMMENTS = "comments"
_KEY_OWNERS = "owners"

# Name the verb goes by in its usage text, and the argument that names the repository root.
_PROG = "lazycortex-js knowledge-blocks"
_ARG_CWD = "--cwd"

# Exit codes of the verb: an answered request, and a request that cannot be answered as a whole.
_EXIT_OK = 0
_EXIT_FAILED = 1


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
    # the request is one JSON document in UTF-8
    try:
      data = json.loads(raw.decode(_ENCODING))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
      raise BlocksRequestError(f"the request is not JSON: {error}") from error

    # guard: the request is a JSON object
    if not isinstance(data, dict):
      raise BlocksRequestError("the request must be a JSON object")

    # the two parts of the request: the files to scan and the marker headers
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
      except re.error as error:
        raise BlocksRequestError(f"the pattern of marker `{marker}` does not compile: {error}") from error
    return cls(files = list(files), markers = compiled)


# ----------------------------------------------------------------------------------------
class CommentText:
  """
  Reader of the content of JavaScript comments.

  Turns a comment as written into the content of the comment lines it makes.
  """

  @staticmethod
  def strip_line(body: str) -> str:
    """
    Give the content of one comment line from the text after its decoration.

    Args:
      body: Text of the line after the comment decoration.

    Returns:
      `body` without at most one leading space and without trailing whitespace.
    """
    return _ONE_SPACE_RE.sub("", body, count = 1).rstrip()

  @classmethod
  def split_block(cls, body: str) -> list[str]:
    """
    Give the content of every source line a block comment spans.

    Args:
      body: Text of the block comment between its opening and closing fences.

    Returns:
      One content per source line of the comment, in order.
    """

    # Domain(pytool.marker-grammar):
    # # What a comment line is in JavaScript
    # A comment line is a source line that holds a comment and nothing else. A line comment that stands alone on
    # its line is one comment line. A block comment that stands alone, with nothing but whitespace before its
    # opening and after its closing, is one comment line per source line it spans; a comment that shares a line
    # with code is none. Text inside a string, a template or a regular expression literal is never a comment,
    # and neither is a hashbang line. The content of a comment line is the comment without its decoration and
    # at most one space after it, with trailing whitespace dropped. The decoration of a line comment is the
    # double slash. The decoration of a block comment is its opening fence on the first line, with the extra
    # star of a documentation comment, its closing fence on the last line, and on every later line the
    # indentation and one leading star. A later line written without a leading star loses its indentation only.
    # A second-level mark the author wrote after the decoration stays.

    # the first line follows the opening fence, which a documentation comment extends by one star
    lines = _NEWLINE_RE.split(body)
    contents = [ cls.strip_line(lines[0].removeprefix(_STAR)) ]

    # every later line drops its indentation and one leading star
    contents.extend(cls.strip_line(line.lstrip().removeprefix(_STAR)) for line in lines[1:])
    return contents

  @classmethod
  def parse_lossy(cls, text: str) -> dict[int, str]:
    """
    Read the comment lines of a text without needing valid JavaScript.

    Take a line that opens with a double slash as a comment line, also inside an open block comment, unless code
    follows the comment on that line. A line comment ends at a line feed, at a lone carriage return or at a Unicode
    line or paragraph separator, and what follows it may be code. Take a block comment that opens its line as one
    comment line per source line when only whitespace follows its closing fence, and as none when code follows. A
    block comment that never closes is read to the end of the text. Lines are counted as a line feed ends them.

    The reading is by the shape of a line, so in a text the parser rejects a look-alike line inside a string or a
    template literal is returned too, by design: the reading may name too much and never too little.

    Args:
      text: Text to parse, which may not be valid JavaScript.

    Returns:
      The content of each comment line by its 1-based line.
    """

    # Domain(pytool.marker-grammar):
    # # How comments are read in JavaScript that cannot be parsed
    # A text that is not valid JavaScript, or not valid text at all, is read line by line. A line that opens
    # with a double slash is a line comment wherever it stands. A line that opens with the opening fence of a
    # block comment starts one, which runs to the first closing fence; it gives one comment line per source
    # line it spans when nothing but whitespace follows its closing fence, and none when code follows it. A
    # block comment that never closes is read to the end of the text. A comment that follows code on its
    # line is no comment line, as in parsed JavaScript. A line is what a line feed ends, so a line comment
    # that a lone carriage return or a Unicode separator ends, with code after it, shares its line with that
    # code. The reading is by the shape of a line: in a text the parser rejects, a look-alike line inside a
    # string or a template literal is returned too, by design, so the reading may name too much and never
    # too little.

    # the source lines: what follows the last line terminator is a line only when it holds text
    lines = _NEWLINE_RE.split(text)
    if not lines[-1]:
      lines.pop()

    # sweep the lines: the comment lines found so far, and the lines of the block comment still open
    found: dict[int, str] = {}
    pending: list[tuple[int, str]] | None = None
    for number, line in enumerate(lines, 1):
      # a line that opens with a double slash is a line comment, inside an open block comment too, unless
      # code follows the comment on the line
      slashed = _COMMENT_LINE_RE.match(line)
      if slashed and not slashed.group(2).strip():
        found[number] = cls.strip_line(slashed.group(1))

      # the part of the line a block comment takes: all of it while one is open, else what follows a fence
      # that opens the line
      opened = None if pending is not None or slashed else _BLOCK_OPEN_RE.match(line)
      if pending is None and opened is None:
        continue
      part = line if opened is None else line[opened.end():]
      pending = [] if pending is None else pending

      # the block comment takes the line up to its closing fence and stays open without one
      body, closing, rest = part.partition(_BLOCK_CLOSE)
      pending.append(( number, body ))
      if not closing:
        continue

      # a closed block comment gives its comment lines unless code follows it on its last line
      if not rest.strip():
        cls._file_block(pending, found)
      pending = None

    # a block comment that never closes is read as far as the text goes
    if pending:
      cls._file_block(pending, found)
    return found

  @classmethod
  def _file_block(cls, pending: list[tuple[int, str]], found: dict[int, str]) -> None:
    """
    Record the content of every line of one block comment.

    Notes:
      - A line `found` already holds, read as a line comment, keeps its content.

    Args:
      pending: Lines of the block comment as the 1-based line and the text of the line inside the comment.
      found: Content of each comment line by its 1-based line; receives the lines of the block comment.
    """
    # the content of every line of the block comment, a line already read as a line comment keeping that
    contents = cls.split_block(_LINE_FEED.join(body for _number, body in pending))
    for ( number, _body ), content in zip(pending, contents, strict = True):
      found.setdefault(number, content)

  @staticmethod
  def is_utf16(raw: bytes) -> bool:
    """
    Tell whether bytes are UTF-16 text.

    Bytes are recognised by a UTF-16 byte order mark or, without one, by zero bytes on one side of at least a quarter
    of the byte pairs and almost none on the other, which is what mostly-ASCII source in UTF-16 looks like.

    Notes:
      - UTF-16 without a byte order mark that is mostly non-ASCII is not recognised.

    Args:
      raw: Bytes of a file.

    Returns:
      True when the bytes are recognised as UTF-16 text.
    """
    # a byte order mark of UTF-16 names the encoding outright
    if raw.startswith(_UTF16_MARKS):
      return True

    # plain characters of UTF-16 carry a zero byte on one side of every pair, and UTF-8 text carries none
    low_first = raw[1::2].count(0)
    high_first = raw[0::2].count(0)
    needed = max(2, len(raw) // 2 // _UTF16_ZERO_SHARE)
    return (low_first >= needed and high_first * _UTF16_ZERO_SHARE < low_first) \
        or (high_first >= needed and low_first * _UTF16_ZERO_SHARE < high_first)


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class ParsedSource:
  """
  Comment lines of one JavaScript source text and the code owning each.

  Attributes:
    comments: Content of each comment line by its 1-based line.
    owners: Symbol and owner digest of each comment line by its 1-based line.
  """

  comments: dict[int, str]
  owners: dict[int, _Owner]


# ----------------------------------------------------------------------------------------
class SourceParser:
  """
  Parser of JavaScript source texts.

  Finds the comment lines of each text and the code that owns each of them.
  """

  @classmethod
  def parse_all(cls, texts: list[str]) -> list[ParsedSource | None]:
    """
    Parse a batch of source texts.

    Guarantees:
      - A text that is not JavaScript yields None in its place and never fails the batch.
      - A parser that cannot run raises and never yields a result that looks parsed or unparsed.
      - A parser that has not answered within the time limit is stopped and the whole request is refused with
        `BlocksRequestError`; the call never goes on waiting for the parser past the limit.

    Notes:
      - Blocks the caller while the parser runs, for at most the time limit.

    Args:
      texts: Full text of each source file, without a byte order mark.

    Returns:
      One result per text, in order: the comment lines and their owners, or None for a text that is not
      JavaScript.

    Raises:
      BlocksRequestError: If Node is missing, cannot be started, or is older than the supported floor; if the
        parser has not answered within the time limit; or if the parser fails or answers in an unexpected shape.
    """

    # Contract:
    # A text that is not JavaScript yields None in its place and NEVER fails the batch.
    # A parser that cannot run raises: it NEVER yields a result that looks parsed or unparsed, because a
    # caller would read a made-up result as every owner having changed.

    # Contract:
    # A parser that has not answered within the time limit is stopped and the whole request is refused with
    # `BlocksRequestError`. The call NEVER goes on waiting for the parser past the limit.

    # guard: nothing to parse — the parser is not needed at all
    if not texts:
      return []

    # one parser process reads every text and answers for all of them
    node = cls._find_node()
    request = json.dumps({ _KEY_SOURCES: texts }).encode(_ENCODING)
    try:
      proc = subprocess.run([ node, str(_HELPER) ], input = request, capture_output = True, check = False,
                            timeout = _PARSER_TIMEOUT_SEC)
    except OSError as error:
      raise BlocksRequestError(f"node cannot be started ({node}): {error}") from error
    except subprocess.TimeoutExpired as error:
      raise BlocksRequestError(f"the parser did not answer within {_PARSER_TIMEOUT_SEC} seconds") from error

    # the helper answers one JSON object, an error text included when it could not answer
    try:
      reply = json.loads(proc.stdout.decode(_ENCODING))
    except (UnicodeDecodeError, json.JSONDecodeError):
      reply = None
    files = reply.get(_KEY_FILES) if isinstance(reply, dict) else None

    # guard: the helper failed — its own error text names the cause, else the first line it wrote to stderr,
    # else what was wrong with its answer
    if proc.returncode != 0 or not isinstance(files, list) or len(files) != len(texts):
      detail = reply.get(_KEY_ERROR) if isinstance(reply, dict) else None
      stderr = proc.stderr.decode(_ENCODING, errors = _DECODE_LOSSY).strip().splitlines()
      if isinstance(detail, str) and detail:
        raise BlocksRequestError(detail)
      if stderr:
        raise BlocksRequestError(f"the parser helper failed: {stderr[0]}")
      if isinstance(files, list) and proc.returncode == 0:
        raise BlocksRequestError(f"the parser helper answered {len(files)} entries for {len(texts)} files")
      raise BlocksRequestError(f"the parser helper gave no usable answer (exit code {proc.returncode})")

    # one result per text; a shape the helper never writes fails the batch as a whole
    try:
      return [ cls._read_file(entry) for entry in files ]
    except (KeyError, IndexError, TypeError, ValueError) as error:
      raise BlocksRequestError(f"the parser helper answered in an unexpected shape: {error!r}") from error

  @staticmethod
  def _find_node() -> str:
    """
    Find the Node executable that runs the parser.

    Returns:
      Path of the executable the environment names, else of the one on PATH.

    Raises:
      BlocksRequestError: If the environment names a path that is not a file, or no Node is on PATH.
    """
    # an explicit executable wins over PATH
    named = os.environ.get(_NODE_ENV)
    if named:
      # guard: the named executable does not exist — nothing else is tried in its place
      if not Path(named).is_file():
        raise BlocksRequestError(f"`{_NODE_ENV}` names no file: {named}")
      return named

    # guard: no Node on PATH — the parser cannot run
    if (found := shutil.which(_NODE)) is None:
      raise BlocksRequestError("node not found on PATH")
    return found

  @staticmethod
  def _read_file(entry: dict[str, bool | list[list[int | bool | str | None]]]) -> ParsedSource | None:
    """
    Read the parser's entry of one source text.

    Args:
      entry: The entry as the parser helper wrote it.

    Returns:
      The comment lines and their owners, or None when the parser could not parse the text.

    Raises:
      KeyError: If the entry lacks a key.
      IndexError: If a comment names an owner the entry does not list.
      TypeError: If a value has the wrong type.
      ValueError: If a comment or an owner has the wrong number of items.
    """
    # guard: the text is not JavaScript
    if entry[KEY_PARSED] is not True:
      return None

    # the two tables of the entry: the owners, and the comments that point at them
    owner_rows = entry[_KEY_OWNERS]
    comment_rows = entry[_KEY_COMMENTS]

    # guard: the owners and the comments are lists of rows
    if not isinstance(owner_rows, list) or not isinstance(comment_rows, list):
      raise TypeError("owners and comments must be lists")

    # the owners the comments point at: symbol and digest
    owners: list[_Owner] = []
    for symbol, digest in owner_rows:
      # guard: an owner is a symbol or null beside a digest text
      if not (symbol is None or isinstance(symbol, str)) or not isinstance(digest, str):
        raise TypeError(f"bad owner {symbol!r}, {digest!r}")
      owners.append(( symbol, digest ))

    # every standalone comment gives one comment line per source line it spans, all with its owner
    comments: dict[int, str] = {}
    owned: dict[int, _Owner] = {}
    for line, is_block, body, owner in comment_rows:
      # guard: a comment is a line, a kind, a text and an owner index
      if not (isinstance(line, int) and isinstance(is_block, bool) and isinstance(body, str)
              and isinstance(owner, int)):
        raise TypeError(f"bad comment at {line!r}")
      contents = CommentText.split_block(body) if is_block else [ CommentText.strip_line(body) ]
      for number, content in enumerate(contents, line):
        comments[number] = content
        owned[number] = owners[owner]
    return ParsedSource(comments = comments, owners = owned)


# ----------------------------------------------------------------------------------------
class BlockScanner:
  """
  Finder of the comment blocks that marker headers open in JavaScript source files.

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

  def scan_files(self, rels: list[str]) -> dict[str, _FileEntry]:
    """
    Answer for a list of files with the marked comment blocks each one holds.

    A `.js` file that uses syntax outside standard ECMAScript, such as decorators, JSX or type annotations, cannot be
    parsed: it is answered with `parsed` false and its blocks come from the reading without a parser.

    Guarantees:
      - A file that cannot be answered in full never raises: it yields an entry that says so.
      - A file that cannot be opened or is not valid UTF-8 has `readable` false and no blocks.
      - A file that reads but is not valid JavaScript has `parsed` false and still carries its blocks.
      - The `headers` of a file that cannot be opened, and of a file whose bytes a lossy read cannot be trusted to
        have seen every header in (UTF-16, or bytes that are not UTF-8 and hold a zero byte), is None and never an
        empty list, so a caller can tell a file that names nothing from one that may hold anything.
      - A path that leaves the root, by a parent step, as an absolute path or through a link that resolves outside,
        is never read and is answered like a file that cannot be opened.

    Args:
      rels: Paths of the files relative to the repository root.

    Returns:
      The entry of each requested file by its path, in request order. An entry holds `readable`, `parsed` and
      `blocks` in file order, each block with its marker id, header line, comment contents, symbol and owner
      digest. An unreadable file's entry also carries `headers`.

    Raises:
      BlocksRequestError: If the JavaScript parser cannot run, so that no file can be answered.
    """

    # Contract:
    # A file that cannot be answered in full never raises: it yields an entry that says so. A file that
    # cannot be opened or is not valid UTF-8 has `readable` false and no blocks, and a file that reads but
    # is not valid JavaScript has `parsed` false and still carries its blocks.
    # The `headers` of a file that cannot be opened at all is None and NEVER an empty list, so a caller
    # can tell a file that names nothing from one that may hold anything. The same holds for a file whose
    # bytes a lossy read cannot be trusted to have seen every header in: UTF-16, or bytes that are not
    # UTF-8 and hold a zero byte.
    # A path that leaves the root, by a parent step, as an absolute path or through a link, is NEVER read:
    # it is answered like a file that cannot be opened.

    # the text of every file that reads, and the finished entry of every file that does not
    entries: dict[str, _FileEntry] = {}
    texts: dict[str, str] = {}
    for rel in rels:
      text = self._read_text(rel, entries)
      if text is not None:
        texts[rel] = text

    # one parser run for all the readable files, then one entry per file
    parsed = SourceParser.parse_all(list(texts.values()))
    for ( rel, text ), source in zip(texts.items(), parsed, strict = True):
      entries[rel] = self._make_entry(text, source)
    return { rel: entries[rel] for rel in rels }

  def _read_text(self, rel: str, entries: dict[str, _FileEntry]) -> str | None:
    """
    Read the text of one file, recording the entry of a file that cannot be read as UTF-8 text.

    A path that leaves the root is not read. An entry whose `headers` is None is recorded for a path that leaves the
    root, a file that cannot be opened, a UTF-16 file, and bytes that are not UTF-8 and hold a zero byte, since a
    lossy read of them cannot be trusted. For other bytes that are not valid UTF-8, as in an ASCII-compatible
    encoding, the `headers` of the entry is the list a lossy read finds, which may be empty.

    Args:
      rel: Path of the file relative to the repository root.
      entries: Map that receives the entry of a file that cannot be read as UTF-8 text.

    Returns:
      The text of the file without a byte order mark, or None when an entry was recorded.
    """
    # the bytes as they stand, read only when the path stays inside the root, links followed; a file that is
    # not read, or cannot be opened, may hold anything
    try:
      root = self._repo.resolve()
      target = (root / rel).resolve()
      inside = not Path(rel).is_absolute() and target.is_relative_to(root)
      raw = target.read_bytes() if inside else None
    except (OSError, ValueError, RuntimeError):
      raw = None

    # guard: no bytes to read, or UTF-16 bytes, which are not UTF-8 text even when they happen to decode as
    # it and whose headers a reading as UTF-8 cannot be trusted to see
    if raw is None or CommentText.is_utf16(raw):
      entries[rel] = self._make_unreadable_entry(None)
      return None

    # a file that is not text is probed for its headers, every undecodable byte replaced: a header line of
    # plain text survives in any encoding that keeps ASCII as it is, and a zero byte says the encoding does not
    try:
      return raw.decode(_SOURCE_ENCODING)
    except UnicodeDecodeError:
      lossy = raw.decode(_SOURCE_ENCODING, errors = _DECODE_LOSSY)
      entries[rel] = self._make_unreadable_entry(None if 0 in raw else self._probe_headers(lossy))
      return None

  def _make_entry(self, text: str, source: ParsedSource | None) -> _FileEntry:
    """
    Build the entry of a file that reads as text.

    Args:
      text: Text of the file.
      source: Comment lines and owners the parser found, or None when the text is not JavaScript.

    Returns:
      An entry with `readable` true, `parsed` telling whether the text is JavaScript, and the blocks.
    """
    # not JavaScript: the lines opening with a comment are read as they stand, owned by the whole text
    if source is None:
      whole = hashlib.sha256(text.encode(_ENCODING)).hexdigest()
      lossy: list[_Block] = [
        { KEY_MARKER: marker, KEY_LINE: line, KEY_LINES: lines, _KEY_SYMBOL: None, _KEY_OWNER: whole }
        for marker, line, lines in self._find_all_runs(CommentText.parse_lossy(text))
      ]
      return { _KEY_READABLE: True, KEY_PARSED: False, KEY_BLOCKS: lossy }

    # one block per run, in file order, owned by what owns its header line
    blocks: list[_Block] = [
      {
        KEY_MARKER: marker,
        KEY_LINE: line,
        KEY_LINES: lines,
        _KEY_SYMBOL: source.owners[line][0],
        _KEY_OWNER: source.owners[line][1],
      }
      for marker, line, lines in self._find_all_runs(source.comments)
    ]
    return { _KEY_READABLE: True, KEY_PARSED: True, KEY_BLOCKS: blocks }

  @staticmethod
  def _make_unreadable_entry(headers: list[_Header] | None) -> _FileEntry:
    """
    Build the entry of a file that cannot be read as text.

    Args:
      headers: Marker header lines found in the file, or None when the file was not read, cannot be opened, or a
        lossy read of it cannot be trusted.

    Returns:
      An entry with `readable` and `parsed` false, no blocks, and the given `headers`.
    """
    return { _KEY_READABLE: False, KEY_PARSED: False, KEY_BLOCKS: [], _KEY_HEADERS: headers }

  def _probe_headers(self, text: str) -> list[_Header]:
    """
    List the marker header lines of a lossily decoded text.

    Args:
      text: Text of the file as a lossy read in its own encoding gives it.

    Returns:
      The marker id, 1-based line and content of every comment line a marker pattern matches, in line order.
    """
    # every comment line a marker matches, whatever the rest of the file holds
    headers: list[_Header] = []
    for line, content in sorted(CommentText.parse_lossy(text).items()):
      marker = self._match_marker(content)
      if marker is not None:
        headers.append({ KEY_MARKER: marker, KEY_LINE: line, _KEY_CONTENT: content })
    return headers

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
    # # Where a marked comment block starts and ends in JavaScript
    # A block is a run of adjacent comment lines opened by a line a marker header matches. It runs while the
    # next line is a comment line too and ends at the first line that is not one, or at the next line any
    # marker header matches, which opens a block of its own. Which construct wrote a comment line does not
    # matter: the lines of a block comment and the line comments right above or below it form one run, a
    # header may sit on any line of a block comment, and an empty line inside a block comment is still a
    # comment line. A blank line between two comments separates two runs, and comment lines no header opened
    # belong to no block.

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
    - A JavaScript parser that cannot run fails the request as a whole: the files are never answered as unparsed
      in its place.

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
  # A JavaScript parser that cannot run fails the request as a whole: the files are NEVER answered as
  # unparsed in its place.

  # a request that is not the expected object, carries a pattern that does not compile, or meets a parser that
  # cannot run has no answer
  try:
    request = BlocksRequest.parse(raw)
    files = BlockScanner(repo = repo, markers = request.markers).scan_files(request.files)
  except BlocksRequestError as error:
    return _EXIT_FAILED, { _KEY_FILES: None, _KEY_ERROR: str(error) }
  return _EXIT_OK, { _KEY_FILES: files }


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

    # guard: a request against a directory that does not exist is refused before any file is read
    if args.cwd and not Path(args.cwd).is_dir():
      raise BlocksRequestError(f"`{_ARG_CWD}` names no directory: {args.cwd}")
  except BlocksRequestError as error:
    parser.print_usage(sys.stderr)
    print(json.dumps({ _KEY_FILES: None, _KEY_ERROR: str(error) }))
    return _EXIT_FAILED

  # the request comes on stdin and the answer leaves as one JSON line of plain ASCII
  code, answer = answer_request(sys.stdin.buffer.read(), js_locator.query_repo_root(args.cwd))
  print(json.dumps(answer))
  return code


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
