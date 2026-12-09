from __future__ import annotations

import json
import posixpath
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The flat bin/ directory goes first on sys.path once, so the sibling import below resolves
_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import axes as _axes  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Encoding of the JSON exchanged with the core CLI and the providers.
_ENCODING = "utf-8"

# Codec error handler that turns a byte that is not valid text into a replacement mark instead of failing.
_DECODE_LOSSY = "replace"

# The core verb listing the enabled language providers, the verb every provider answers, and their repo flag.
_VERB_PROVIDERS = "language-providers"
_VERB_BLOCKS    = "knowledge-blocks"
_ARG_CWD        = "--cwd"

# Seconds one call of a language provider, or of core's provider listing, may take; a call that has not answered
# by then is read as a failed call.
_CALL_TIMEOUT_SEC = 60

# Keys of the `language-providers` answer and of one provider entry.
_KEY_PROVIDERS  = "providers"
_KEY_WARNINGS   = "warnings"
_KEY_PLUGIN     = "plugin"
_KEY_CLI        = "cli"
_KEY_EXTENSIONS = "extensions"

# Keys of the `knowledge-blocks` request and answer.
_KEY_FILES   = "files"
_KEY_MARKERS = "markers"
_KEY_ERROR   = "error"

# Keys of one file entry and of one block or header inside it, shared with the callers that read them.
ENTRY_READABLE = "readable"
ENTRY_PARSED   = "parsed"
ENTRY_BLOCKS   = "blocks"
ENTRY_HEADERS  = "headers"
BLOCK_MARKER   = "marker"
BLOCK_LINE     = "line"
BLOCK_LINES    = "lines"
BLOCK_SYMBOL   = "symbol"
BLOCK_OWNER    = "owner_digest"
HEADER_CONTENT = "content"

# Why a file has no provider when the listing itself succeeded.
_REASON_UNCLAIMED = "no enabled language plugin claims it"


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class BlockSweep:
  """
  What the language providers answered for one list of files.

  Attributes:
    files:
      For every requested file, the provider's entry for it, or `None` when no usable entry exists.
      No usable entry means no provider claims the file, its provider could not be called, or the provider's
      answer left the file out or gave it a malformed entry.

    warnings: One line per problem met on the way, in the order met.

    reasons: For every file with no usable entry, why there is none, in a few words.

    failures:
      For every language plugin whose call failed as a whole, what went wrong: the plugin could not be called or
      gave no usable answer. A plugin that answered and merely left a file out is not listed.

    listing_error: Why the enabled language plugins could not be listed, or `None` when they were listed.
  """

  files: dict[str, dict | None] = field(default_factory = dict)
  warnings: list[str] = field(default_factory = list)
  reasons: dict[str, str] = field(default_factory = dict)
  failures: dict[str, str] = field(default_factory = dict)
  listing_error: str | None = None


# ----------------------------------------------------------------------------------------
class LanguageBlocks:
  """
  Access to the language plugins that find the comment blocks of code files.

  Callers hand over file paths and marker patterns and get back, per file, what the plugin claiming that file's
  language found, so no language is parsed by the caller.

  Guarantees:
    - Every requested file has a key in the answer, and a file with no usable provider entry maps to `None`, never
      to an entry with no blocks.
    - Nothing here raises for a provider, a core CLI or an answer that is missing, failing or malformed: each such
      problem is one warning.
    - A read returns its warnings with its answer, and the warnings of the provider listing stay readable from
      `listing_warnings` whichever request listed the providers.
    - One read calls each provider at most once, with every file routed to it.
  """

  # Contract:
  # Every requested file has a key in the answer. A file no provider claims, a file whose provider could not be
  # called or answered with an error, and a file the answer leaves out or describes with a malformed entry ALWAYS
  # map to `None`, NEVER to an entry with no blocks: a caller must tell a file that holds no block from a file
  # nothing is known about. No such problem raises; each is reported as one warning: a read returns its warnings
  # with its answer, and the warnings of the provider listing stay readable from `listing_warnings` whichever
  # request listed the providers.

  # Contract:
  # One read calls each provider at most once, handing it every file routed to it; the number of provider
  # processes NEVER grows with the number of files.

  def __init__(self, *, repo: Path) -> None:
    """
    Create the access to the language plugins enabled in one repository.

    Args:
      repo: Absolute repository root the files are relative to.
    """
    # the root every path of a request is relative to, and the checkout the providers are enabled in
    self._repo = Path(repo)

    # opt: the provider listing is asked for once and reused by every later read; correct because the set of
    # enabled plugins is fixed by the repository's settings for the lifetime of one short-lived instance
    self._routes: dict[str, tuple[str, str]] | None = None

    # why the provider listing failed, when it did; every file is then without a provider for that reason
    self._listing_error: str | None = None

    # the warnings the provider listing produced, kept so that a caller that only asked which files are claimed
    # can still read them
    self._listing_warnings: list[str] = []

  def read(self, files: list[str], markers: dict[str, str]) -> BlockSweep:
    """
    Ask the language providers for the comment blocks the marker patterns open in the given files.

    Notes:
      - Runs the core CLI to list the enabled providers on the first read that has a file, and one process per
        provider that claims a file; later reads reuse the listing.

    Args:
      files: Repo-relative POSIX paths of the files to read.
      markers: Marker id mapped to the pattern matched against the content of a comment line.

    Returns:
      The entry of every requested file, `None` for a file with no usable entry, the reason each such file has
      none, and the warnings.
    """

    # Domain(plugin.boundaries):
    # # Asking the language plugins instead of parsing
    # A plugin that needs to know where the comments of a code file are, and which piece of code a comment
    # describes, never parses the file itself: each language belongs to the plugin that declares it, and the
    # asking plugin stays language-neutral. A file is routed by its name to the plugin claiming the longest
    # extension the name ends with, letter case aside, and every plugin is asked once for all of its files. The
    # asking plugin states only what opens a block, as patterns over the comment's content, and the language
    # plugin never learns what the block means. A file no plugin claims, and a file whose plugin failed or said
    # nothing about it, is unknown rather than empty: the knowledge it may hold is never taken for gone.

    # guard: nothing to read — no provider is listed or called
    if not files:
      return BlockSweep()

    # the route of every extension, listed once, with the listing's own warnings
    warnings: list[str] = []
    routes = self._ensure_routes(warnings)

    # every file goes to the provider claiming the longest extension its name ends with
    answers: dict[str, dict | None] = dict.fromkeys(files)
    shares: dict[tuple[str, str], list[str]] = {}
    unclaimed: list[str] = []
    reasons: dict[str, str] = {}
    for rel in files:
      route = self._find_route(routes, rel)
      if route is None:
        unclaimed.append(rel)
        reasons[rel] = self._listing_error or _REASON_UNCLAIMED
      else:
        shares.setdefault(route, []).append(rel)

    # a file without a provider is said out loud, in one line for all of them
    if unclaimed:
      warnings.append(f"no enabled language plugin claims: {', '.join(unclaimed)}")

    # each provider answers once for its whole share; a call that failed as a whole is remembered by plugin
    failures: dict[str, str] = {}
    for (plugin, cli), share in shares.items():
      answers.update(self._read_share(plugin, cli, share, markers, warnings, reasons, failures))
    return BlockSweep(
      files = answers, warnings = warnings, reasons = reasons, failures = failures,
      listing_error = self._listing_error,
    )

  @property
  def listing_error(self) -> str | None:
    """
    Why the enabled language plugins could not be listed, or `None` when no listing failed.

    Notes:
      - Stays `None` until a read or a claim request has asked for the listing.
    """
    return self._listing_error

  @property
  def listing_warnings(self) -> list[str]:
    """
    The warnings the provider listing produced, in the order met; empty before any listing.

    Notes:
      - Stays empty until a read or a claim request has asked for the listing, and is then readable whichever of
        them listed the providers.
    """
    return list(self._listing_warnings)

  def find_all_claimed(self, files: list[str]) -> list[str]:
    """
    Name the files some enabled language plugin claims.

    Notes:
      - Runs the core CLI to list the enabled providers on the first request; later requests reuse the listing.
      - A failed listing claims no file and is reported by `listing_error`, not raised.
      - The warnings of the listing are not returned here; they stay readable from `listing_warnings`.

    Args:
      files: Repo-relative POSIX paths to test.

    Returns:
      The claimed files, in the order given; empty when no provider claims any, or when the providers could not
      be listed.
    """
    # the routes of the listing, whose own warnings belong to a read and are not collected here
    routes = self._ensure_routes([])
    return [ rel for rel in files if self._find_route(routes, rel) is not None ]

  def _ensure_routes(self, warnings: list[str]) -> dict[str, tuple[str, str]]:
    """
    Return the provider of every claimed extension, listing the providers on first request.

    Args:
      warnings: Collector that receives a copy of the listing's warnings on the request that lists; the warnings
        also stay readable from `listing_warnings`.

    Returns:
      Lowercased extension mapped to the `(plugin, cli)` of the provider claiming it; empty when the listing
      failed.
    """
    # the providers were listed by an earlier read — the remembered routes stand
    if self._routes is not None:
      return self._routes

    # the listing, as core answers it; a listing that fails leaves every file without a provider
    listing = self._list_providers(self._listing_warnings)
    warnings.extend(self._listing_warnings)
    routes: dict[str, tuple[str, str]] = {}
    for entry in listing:
      # guard: an entry that is not the object the contract states routes nothing
      if not isinstance(entry, dict):
        continue

      # guard: an entry without a plugin name, a CLI path or an extension list routes nothing
      plugin, cli, extensions = entry.get(_KEY_PLUGIN), entry.get(_KEY_CLI), entry.get(_KEY_EXTENSIONS)
      if not isinstance(plugin, str) or not isinstance(cli, str) or not isinstance(extensions, list):
        continue

      # core already settled doubly claimed extensions, so the first entry naming one keeps it
      for ext in extensions:
        if isinstance(ext, str) and ext:
          routes.setdefault(ext.lower(), (plugin, cli))
    self._routes = routes
    return routes

  def _list_providers(self, warnings: list[str]) -> list:
    """
    Ask core for the enabled language providers.

    Args:
      warnings: Collector for core's own warnings and for a listing that failed.

    Returns:
      The provider entries as core lists them; empty when the listing failed.
    """
    # the core CLI, found the way every wiki call finds it; a failure to find or start it, or no answer within
    # the allowed time, is a failed listing
    try:
      proc = subprocess.run(
        [ sys.executable, str(_axes.resolve_core_cli(self._repo)), _VERB_PROVIDERS, _ARG_CWD, str(self._repo) ],
        capture_output = True, check = False, timeout = _CALL_TIMEOUT_SEC,
      )
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
      self._listing_error = f"language providers could not be listed: {error}"
      warnings.append(self._listing_error)
      return []

    # guard: core refused the verb — nothing is known about any provider
    if proc.returncode != 0:
      self._listing_error = (
        f"language providers could not be listed: {_VERB_PROVIDERS} exit={proc.returncode} "
        f"{self._quote(proc.stderr)}"
      )
      warnings.append(self._listing_error)
      return []

    # the answer is parsed strictly: a line that is not the stated object, or one nested too deeply to read, is
    # no listing
    try:
      answer = json.loads(proc.stdout)
    except (ValueError, RecursionError) as error:
      self._listing_error = f"language providers could not be listed: {_VERB_PROVIDERS} answered no JSON: {error}"
      warnings.append(self._listing_error)
      return []

    # guard: an answer of another shape lists nothing
    if not isinstance(answer, dict) or not isinstance(answer.get(_KEY_PROVIDERS), list):
      self._listing_error = (
        f"language providers could not be listed: {_VERB_PROVIDERS} answered an unexpected shape"
      )
      warnings.append(self._listing_error)
      return []

    # core's own warnings travel on to wherever the caller reports a skipped file; a warning nested too deeply to
    # be put into words makes the answer as unreadable as one that is not JSON
    listed = answer.get(_KEY_WARNINGS)
    try:
      lines = [ str(line) for line in listed ] if isinstance(listed, list) else []
    except RecursionError as error:
      self._listing_error = f"language providers could not be listed: {_VERB_PROVIDERS} answered no JSON: {error}"
      warnings.append(self._listing_error)
      return []
    warnings.extend(lines)
    return answer[_KEY_PROVIDERS]

  @staticmethod
  def _find_route(routes: dict[str, tuple[str, str]], rel: str) -> tuple[str, str] | None:
    """
    Find the provider a file belongs to.

    Args:
      routes: Lowercased extension mapped to its provider.
      rel: Repo-relative POSIX path of the file.

    Returns:
      The `(plugin, cli)` of the provider claiming the longest extension the file's name ends with, compared
      without regard to letter case; `None` when no provider claims the file.
    """
    name = posixpath.basename(rel).lower()
    matching = [ ext for ext in routes if name.endswith(ext) ]

    # guard: no claimed extension ends the name — the file has no provider
    if not matching:
      return None

    # the longest claimed extension wins, so a compound extension beats the shorter one it ends with
    return routes[max(matching, key = len)]

  def _read_share(self,
                  plugin: str,
                  cli: str,
                  share: list[str],
                  markers: dict[str, str],
                  warnings: list[str],
                  reasons: dict[str, str],
                  failures: dict[str, str]) -> dict[str, dict | None]:
    """
    Ask one provider for the blocks of every file routed to it.

    Args:
      plugin: Name of the provider's plugin, used in warnings.
      cli: Absolute path of the provider's CLI file.
      share: Repo-relative paths of the files routed to the provider.
      markers: Marker id mapped to its pattern.
      warnings: Collector for a failed call and for every file the answer does not cover.
      reasons: Collector naming, per file with no usable entry, why there is none.
      failures: Collector naming, per plugin whose call failed as a whole, what went wrong.

    Returns:
      The provider's entry for each file of the share, `None` where no usable entry came back.
    """
    answers: dict[str, dict | None] = dict.fromkeys(share)
    request = json.dumps({ _KEY_FILES: share, _KEY_MARKERS: markers }).encode(_ENCODING)

    # one process answers for the whole share; a process that cannot start, or that has not answered within the
    # allowed time, is a failed call
    try:
      proc = subprocess.run(
        [ sys.executable, cli, _VERB_BLOCKS, _ARG_CWD, str(self._repo) ],
        input = request, capture_output = True, check = False, timeout = _CALL_TIMEOUT_SEC,
      )
    except (OSError, subprocess.TimeoutExpired) as error:
      warnings.append(f"language plugin {plugin} could not be called for {', '.join(share)}: {error}")
      reasons.update(dict.fromkeys(share, f"language plugin {plugin} could not be called: {error}"))
      failures[plugin] = f"could not be called: {error}"
      return answers

    # the answer is parsed whatever the exit code, since a refused request states its reason in it; an answer
    # nested too deeply to read is no answer, like one that is not JSON
    try:
      answer = json.loads(proc.stdout)
    except (ValueError, RecursionError):
      answer = None
    entries = answer.get(_KEY_FILES) if isinstance(answer, dict) else None

    # guard: the provider refused the request as a whole, or answered nothing usable
    if proc.returncode != 0 or not isinstance(entries, dict):
      stated = answer.get(_KEY_ERROR) if isinstance(answer, dict) else None
      failure = (
        f"exit={proc.returncode} {stated if isinstance(stated, str) and stated else self._quote(proc.stderr)}"
      )
      warnings.append(f"language plugin {plugin} failed for {', '.join(share)}: {failure}")
      reasons.update(dict.fromkeys(share, f"language plugin {plugin} failed: {failure}"))
      failures[plugin] = failure
      return answers

    # each file's entry, kept only when it has the stated shape
    missing: list[str] = []
    for rel in share:
      entry = entries.get(rel)
      if self._is_entry(entry, markers):
        answers[rel] = entry
      else:
        missing.append(rel)

    # a file the answer leaves out, or describes in another shape, is unknown and said so
    if missing:
      warnings.append(f"language plugin {plugin} gave no usable entry for: {', '.join(missing)}")
      reasons.update(dict.fromkeys(missing, f"language plugin {plugin} gave no usable entry for it"))
    return answers

  @classmethod
  def _is_entry(cls, entry: object, markers: dict[str, str]) -> bool:
    """
    Tell whether one file entry of a provider's answer has the shape the provider contract states.

    Args:
      entry: The value the answer holds for the file.
      markers: The request's markers; a block or header must name one of them.

    Returns:
      True when the entry can be read as stated: an unreadable file with its headers, or a readable one whose
      blocks each carry a known marker, a line, their lines and an owner digest.
    """
    # guard: not an object, or without the readable flag — nothing can be read from it
    if not isinstance(entry, dict) or not isinstance(entry.get(ENTRY_READABLE), bool):
      return False

    # an unreadable file carries its headers, or null when it could not be opened at all
    if not entry[ENTRY_READABLE]:
      # guard: the key itself is required — a missing one is not the null of a file that could not be opened
      if ENTRY_HEADERS not in entry:
        return False

      # null, or a list of headers each naming a known marker and its content
      headers = entry[ENTRY_HEADERS]
      return headers is None or (
        isinstance(headers, list)
        and all(
          isinstance(header, dict)
          and isinstance(header.get(BLOCK_MARKER), str)
          and header[BLOCK_MARKER] in markers
          and isinstance(header.get(HEADER_CONTENT), str)
          for header in headers
        )
      )

    # a readable file says whether it was parsed and carries its blocks
    blocks = entry.get(ENTRY_BLOCKS)
    return (
      isinstance(entry.get(ENTRY_PARSED), bool)
      and isinstance(blocks, list)
      and all(cls._is_block(block, markers) for block in blocks)
    )

  @staticmethod
  def _is_block(block: object, markers: dict[str, str]) -> bool:
    """
    Tell whether one block of a file entry has the shape the provider contract states.

    Args:
      block: The value the entry holds for the block.
      markers: The request's markers.

    Returns:
      True when the block names a known marker, a line number, at least its header line, an owner digest, and a
      symbol that is a name or null.
    """
    # guard: not an object — nothing can be read from it
    if not isinstance(block, dict):
      return False

    # every field a caller reads, in the type the contract gives it; `bool` is an `int` and no line number
    lines = block.get(BLOCK_LINES)
    return (
      isinstance(block.get(BLOCK_MARKER), str)
      and block[BLOCK_MARKER] in markers
      and isinstance(block.get(BLOCK_LINE), int) and not isinstance(block.get(BLOCK_LINE), bool)
      and isinstance(lines, list) and bool(lines) and all(isinstance(line, str) for line in lines)
      and isinstance(block.get(BLOCK_OWNER), str)
      and BLOCK_SYMBOL in block
      and (block[BLOCK_SYMBOL] is None or isinstance(block[BLOCK_SYMBOL], str))
    )

  @staticmethod
  def _quote(raw: bytes) -> str:
    """
    Render a process's error output for a warning line.

    Args:
      raw: The bytes the process wrote to stderr.

    Returns:
      The text on one line.
    """
    return " ".join(raw.decode(_ENCODING, errors = _DECODE_LOSSY).split())
