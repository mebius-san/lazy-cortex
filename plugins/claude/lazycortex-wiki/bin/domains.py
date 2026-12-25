"""
Domain-spec engine for lazycortex-wiki.

Materialises `Domain(…)` comment blocks found in code into the domain-spec
tree under the configured output directory. Provides the deterministic half
of the pipeline: configuration loading, dictionary parsing, block extraction,
per-group content hashing, changed/orphaned/unknown detection, the
`domains.md` index render, and the landing that places a writer's returned
document in the tree. The LLM writer that composes each group document
is dispatched by the CLI consumer, never from here.

Cross-plugin Python import is forbidden (per the inter-plugin boundary
contract), so all primitives used here are imported from within this
plugin's own `bin/`.
"""
from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The flat bin/ directory goes first on sys.path once, so the sibling imports below resolve
_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import explainers as _explainers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import language_blocks as _language  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import nodes as _nodes  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import scope as _scope  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from textfile import TextFile  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# ────────────────────────────────────────────────────────────────────────────
# Constants
# ────────────────────────────────────────────────────────────────────────────

# Settings file location and section keys.
_SETTINGS_PATH = ".claude/lazy.settings.json"
_WIKI_KEY      = "wiki"
_DOMAINS_KEY   = "domains"

# `wiki.domains` config keys and their defaults.
_KEY_CODE           = "code"
_KEY_DICTIONARY     = "dictionary"
_KEY_OUTPUT         = "output"
_KEY_LANGUAGE       = "language"
DEFAULT_DICTIONARY = "docs/guidelines/domain-groups.md"
_DEFAULT_OUTPUT     = "docs/domains"
_DEFAULT_LANGUAGE   = _explainers.LangId.EN.value

# Error text raised when the loaded configuration is read without a `wiki.domains` section.
_MSG_UNCONFIGURED = "wiki.domains is not configured"

# The reserved parking group — never generated, never listed in the dictionary.
RESERVED_GROUP = "unfiled"

# Index file name inside the output directory.
INDEX_NAME = "domains.md"

# Markdown extension of generated docs.
_MD_EXT = ".md"

# What a markdown file under the output tree is: the note opening a group folder, or one block's doc.
KIND_FOLDER_NOTE = "folder-note"
KIND_BLOCK_DOC   = "block-doc"

# File encoding used throughout.
_ENCODING = "utf-8"

# Codec error handler that turns a byte that is not valid text into a replacement mark instead of failing.
_DECODE_LOSSY = "replace"

# Separator of a `git ls-files -z` listing, which prints every path as written, never quoted.
_NUL = "\0"

# The one character a line of text ends at when a file is searched without knowing its syntax.
_NEWLINE = "\n"

# Directory entry whose presence marks a git checkout.
_GIT_DIR = ".git"

# Frontmatter key carrying the generation mark of a generated doc.
FM_DOMAIN_HASH = "domain_hash"

# Frontmatter keys naming the group a generated doc belongs to, and — on a block doc only — the
# title of the block it was written from.
FM_DOMAIN_GROUP = "domain_group"
FM_DOMAIN_BLOCK = "domain_block"

# Frontmatter key naming the folder an engine-written section note opens.
FM_DOMAIN_SECTION = "domain_section"

# Frontmatter key carrying a generated doc's tag list.
FM_TAGS = "tags"

# The section of a generated doc listing where its block disagrees with the code it describes, and
# the tag the engine stamps on exactly the docs that carry that section.
DISCREPANCIES_HEADING = "## Discrepancies"
DISCREPANCY_TAG       = "domains/discrepancy"

# The section of a generated doc listing the unfinished code its block describes, and the tag the engine stamps
# on exactly the docs that carry that section.
UNFINISHED_HEADING = "## Unfinished"
UNFINISHED_TAG     = "domains/unfinished"

# The sections of the domain index the engine writes, in the order it writes them; every other section of the
# index is the operator's.
_ENGINE_HEADINGS = ( DISCREPANCIES_HEADING, UNFINISHED_HEADING )

# Settings key carrying the repository-wide tag-axis vocabulary (`wiki.tag_axes`).
_KEY_TAG_AXES = "tag_axes"

# The marker grammar, stated over the content of a comment line — the text a language plugin hands back once
# the language's own comment decoration is removed. Opening line of a `Domain(…)` block: `Domain(<group>):`
# with optional tags after the colon. Opening line of a `Contract:` block: the bare marker, canon requires
# nothing after the colon.
DOMAIN_HEADER_PATTERN   = r"\s*Domain\s*\(\s*([A-Za-z0-9_.-]+)\s*\)\s*:"
CONTRACT_HEADER_PATTERN = r"\s*Contract:\s*$"
DOMAIN_HEADER_RE = re.compile(DOMAIN_HEADER_PATTERN)

# Opening line of a comment that marks unfinished code, over the same content: the marker first on the line, its
# note after the colon.
TODO_HEADER_PATTERN = r"\s*TODO:"
TMP_HEADER_PATTERN  = r"\s*TMP:"

# The ids the two knowledge markers travel under in a request to the language plugins, and the marker map of a
# request that asks for knowledge blocks alone.
MARKER_DOMAIN   = "domain"
MARKER_CONTRACT = "contract"
MARKERS = { MARKER_DOMAIN: DOMAIN_HEADER_PATTERN, MARKER_CONTRACT: CONTRACT_HEADER_PATTERN }

# The ids of the markers of unfinished code, and the marker map of the scanner's own request: the knowledge
# blocks together with the notes of unfinished code standing around them.
MARKER_TODO = "todo"
MARKER_TMP  = "tmp"
_UNFINISHED_MARKERS = ( MARKER_TODO, MARKER_TMP )
SCAN_MARKERS = { **MARKERS, MARKER_TODO: TODO_HEADER_PATTERN, MARKER_TMP: TMP_HEADER_PATTERN }

# The title line of a `Domain(…)` block, over a comment line's content: `# <heading>`, the first body line
# after the header.
BLOCK_TITLE_RE = re.compile(r"\s*#\s*(.+?)\s*$")

# The wiki's own mark opening every line of a stored block text, whatever language the block was written in.
_CANON_MARK = "#"

# Why the blocks of a code file could not be learnt, as the operator reads it beside the file's path.
REASON_ODD_NAME    = "its name is not valid UTF-8, so no language plugin was asked"
REASON_UNOPENABLE  = "the file could not be opened"
REASON_NOT_TEXT    = "its content could not be read as text, so it may hold blocks of any group"
REASON_UNOPENED    = "its language plugin could not open it"
REASON_UNDECODABLE = "its language plugin could not read it as text"
REASON_NO_ENTRY    = "no language plugin answered for it"

# Block-dict field names shared by scanner, planner, and CLI consumers.
BLOCK_GROUP   = "group"
BLOCK_PATH    = "path"
BLOCK_LINE    = "line"
BLOCK_TEXT    = "text"
BLOCK_SYMBOL  = "symbol"
BLOCK_HEADING = "heading"
BLOCK_OWNER   = "owner_digest"
BLOCK_MARKERS = "markers"

# Plan-dict field names (the `domain-plan` JSON contract).
PLAN_CHANGED    = "changed_groups"
PLAN_ORPHANED   = "orphaned_docs"
PLAN_UNLISTED   = "unlisted_docs"
PLAN_UNKNOWN    = "unknown_groups"
PLAN_INDEX_PATH = "index_path"
PLAN_INDEX_STALE = "index_needs_update"
PLAN_LANGUAGE   = "language"
PLAN_DICTIONARY = "dictionary"
PLAN_OUTPUT     = "output"
PLAN_UNREADABLE = "unreadable"
PLAN_UNREADABLE_REASONS = "unreadable_reasons"
PLAN_HELD       = "held_groups"
PLAN_ANCHOR_FIXES = "anchor_fixes"
PLAN_LINK_FIXES = "link_fixes"
PLAN_CONTRACT_DROPS = "contract_drops"
PLAN_DISCREPANCY_DROPS = "discrepancy_drops"
PLAN_ORPHAN_REASONS = "orphan_reasons"
PLAN_UNTITLED   = "untitled_blocks"
PLAN_CATALOG    = "catalog"

# Catalog field names: every document and every group of the tree, for the writer to link from.
CATALOG_BLOCKS = "blocks"
CATALOG_GROUPS = "groups"

# Anchor-fix entry field names (one per stale contract anchor a current doc prints), and the
# link-fix field naming one dead `## Related` line.
FIX_DOC  = "doc"
FIX_OLD  = "old"
FIX_NEW  = "new"
FIX_LINE = "line"

# Restamp result field names.
RESTAMP_DOCS    = "docs"
RESTAMP_ANCHORS = "anchors_repaired"

# The `## Contracts` heading of a generated doc, and the heading that closes its section.
_CONTRACTS_HEADING = "## Contracts"
_HEADING_RE = re.compile(r"^#{1,2} ")
# A quoted claim inside a discrepancy bullet: a span in guillemets, curly or straight double quotes
_CLAIM_QUOTE_RE = re.compile(r"«([^»]*)»|“([^”]*)”|\"([^\"]*)\"")
# The marks a line of a stored block text opens with — the wiki's canonical mark and a title's own — and the
# spaces after them
_COMMENT_MARKS_RE = re.compile(r"^[#\s]*")

# A contract anchor as the writer prints it at the end of a Contracts bullet: a parenthesised,
# backticked `path:symbol`, or a bare `path` for a symbol-less contract.
_ANCHOR_RE = re.compile(r"\(`([^`:]+)(?::([^`]+))?`\)\s*$")

# The anchor of a discrepancy bullet, naming one place in the code or several, and each place's file inside it.
_CITED_ANCHOR_RE = re.compile(r"\((`[^`]+`(?:\s*[,;]\s*`[^`]+`)*)\)")
_CITED_PATH_RE   = re.compile(r"`([^`:]+)(?::[^`]*)?`")

# What stands in a stored `domain_hash` between the digest of the knowledge a doc was written from and the digest
# of the files its discrepancies name.
_MARK_SEP = "-"

# The `domain_hash:` line of a generated doc's frontmatter, rewritten in place when a doc is stamped.
_DOMAIN_HASH_LINE_RE = re.compile(rf"^{FM_DOMAIN_HASH}:")

# The frontmatter fence line.
_FENCE = "---"

# A doc's title heading, and a whole-line italic such as the explainer line under it.
_TITLE_PREFIX = "# "
_ITALIC_LINE_RE = re.compile(r"^\*[^*\s].*\*\s*$")

# Changed-group entry field names.
GROUP_KEY   = "group"
GROUP_HASH  = "hash"
GROUP_FILES = "files"
GROUP_DOC   = "doc_path"
GROUP_GLOSS = "gloss"
GROUP_BLOCKS = "blocks"
GROUP_CONTRACTS = "contracts"
GROUP_FOLDER_NOTE = "folder_note_path"
GROUP_DOCS  = "docs"
GROUP_STALE = "stale_docs"

# Document-entry field names beside the shared group ones (`doc_path`, `hash`, `blocks`, `contracts`).
DOC_HEADING = "heading"
DOC_SLUG    = "slug"

# Why a generated doc is on the removal list.
DOC_REASON_NO_BLOCKS  = "no-blocks"
DOC_REASON_UNLISTED   = "group-unlisted"
DOC_REASON_BLOCK_GONE = "block-gone"
DOC_REASON_LEGACY     = "legacy-layout"

# Domain-spec writer payload field names for the tag-canon inputs the writer consumes.
PAYLOAD_TAG_AXES       = "tag_axes"
PAYLOAD_EXISTING_TAGS  = "existing_tags"
PAYLOAD_TAG_DICTIONARY = "tag_dictionary"

# Domain-spec writer payload field carrying the display name of the configured language code.
PAYLOAD_LANGUAGE_NAME  = "language_name"

# Domain-spec writer payload fields carrying the tree-wide catalog the writer links from.
PAYLOAD_CATALOG_BLOCKS = "catalog_blocks"
PAYLOAD_CATALOG_GROUPS = "catalog_groups"

# The `## Related` heading of a generated doc, and the link target of a markdown link.
_RELATED_HEADING = "## Related"
_LINK_TARGET_RE = re.compile(r"\]\(([^)\s]+)\)")

# The canonical mark a line of a stored block text opens with, the first sentence of a prose run, and the gloss
# length cap.
_COMMENT_PREFIX_RE = re.compile(r"^\s*#\s?")
_SENTENCE_RE = re.compile(r"(.+?[.!?])(?:\s|$)")
_GLOSS_LIMIT = 220


def _read_doc_text(doc_abs: Path) -> str | None:
  """
  Read a generated doc's text.

  Args:
    doc_abs: Absolute path of the doc.

  Returns:
    The doc's text, or None when the file cannot be read or is not UTF-8 text.
  """
  # one unreadable doc must not fail a pass over the whole tree — each caller decides what a doc it could not
  # read stands for
  try:
    return doc_abs.read_text(encoding = _ENCODING)
  except (OSError, UnicodeDecodeError):
    return None


# ────────────────────────────────────────────────────────────────────────────
class DomainConfig:
  """
  The `wiki.domains` configuration block of one repository.

  Attributes:
    repo: Absolute repository root the configuration belongs to.
    code: Glob patterns naming the code files scanned for `Domain(…)` blocks.
    dictionary: Repo-relative path of the domain-groups dictionary file.
    output: Repo-relative path of the generated domain-spec tree.
    language: Language the generated documents are written in.
  """

  def __init__(self, *,
               repo: Path,
               code: list[str],
               dictionary: str,
               output: str,
               language: str) -> None:
    """
    Initialise the configuration holder.

    Args:
      repo: Absolute repository root.
      code: Glob patterns for code files carrying `Domain(…)` blocks.
      dictionary: Repo-relative dictionary path.
      output: Repo-relative output directory path.
      language: Target language of generated documents.
    """
    # the loaded settings values, defaults already applied by `load`
    self.repo: Path = repo
    self.code: list[str] = code
    self.dictionary: str = dictionary
    self.output: str = output
    self.language: str = language

  @property
  def language_code(self) -> str:
    """
    The configured language narrowed to an ISO 639-1 code; a code passes through unchanged.
    """
    return _explainers.language_code(self.language)

  @classmethod
  def load(cls, repo: Path) -> DomainConfig | None:
    """
    Read `wiki.domains` from the repo's settings file.

    Args:
      repo: Absolute repository root that owns `.claude/lazy.settings.json`.

    Returns:
      A populated `DomainConfig`, or `None` when the settings file is absent
      or carries no usable `wiki.domains` section.
    """
    settings_file = Path(repo) / _SETTINGS_PATH

    # guard: settings file does not exist — domains are not configured
    if not settings_file.is_file():
      return None
    with settings_file.open(encoding = _ENCODING) as handle:
      data = json.load(handle)
    domains = data.get(_WIKI_KEY, {}).get(_DOMAINS_KEY)

    # guard: section absent or not a dict — domains are not configured
    if not isinstance(domains, dict) or not domains:
      return None

    # apply defaults for every key the operator may omit
    return cls(
      repo       = Path(repo).resolve(),
      code       = list(domains.get(_KEY_CODE) or []),
      dictionary = str(domains.get(_KEY_DICTIONARY) or DEFAULT_DICTIONARY),
      output     = str(domains.get(_KEY_OUTPUT) or _DEFAULT_OUTPUT).rstrip("/"),
      language   = str(domains.get(_KEY_LANGUAGE) or _DEFAULT_LANGUAGE),
    )


# ────────────────────────────────────────────────────────────────────────────
class DomainDictionaryError(Exception):
  """
  Failure to find or read the domain-groups dictionary.

  Raised when the configured dictionary file is absent, cannot be read, or is not valid UTF-8; the message names
  the file and the reason. It is never raised for a dictionary that simply lists no group.
  """


# ────────────────────────────────────────────────────────────────────────────
@dataclass(frozen = True)
class DictionaryEntry:
  """
  One group entry located among a dictionary's lines.

  Attributes:
    group: Group name taken from the entry's heading.
    heading: Index of the heading line.
    gloss: Index of the gloss line, or `None` when the entry carries no prose.
  """

  group: str
  heading: int
  gloss: int | None


# ────────────────────────────────────────────────────────────────────────────
class DomainDictionary:
  """
  Parser for the domain-groups dictionary markdown file.

  Each `## <group>` heading declares one group; the first non-empty prose
  line under it is the group's one-line gloss. The reserved `unfiled` group
  is never a dictionary entry and is dropped when present.
  """

  # The markdown markers the dictionary parser recognises: a group heading, its tag line, a comment line
  _HEADING_PREFIX = "## "
  _TAGS_PREFIX    = "Tags:"
  _COMMENT_PREFIX = "<!--"

  def __init__(self, *, path: Path) -> None:
    """
    Initialise the parser for one dictionary file.

    Args:
      path: Absolute path of the dictionary markdown file.
    """
    # the dictionary location; existence is checked lazily by the readers
    self._path = path

  def is_present(self) -> bool:
    """
    Report whether the dictionary file is present on disk.

    Returns:
      True when the file exists, False otherwise.
    """
    return self._path.is_file()

  def load_groups(self) -> dict[str, str]:
    """
    Parse the dictionary for a caller that acts on which groups are listed.

    Guarantees:
      - A dictionary that is absent, cannot be read, or is not valid UTF-8 raises `DomainDictionaryError`, never
        an empty mapping; a dictionary that lists no group returns an empty mapping.

    Returns:
      Mapping of group key to one-line gloss, as `read_groups` returns it for a file that was read.

    Raises:
      DomainDictionaryError: When the file is absent, cannot be read, or is not valid UTF-8.
    """

    # Contract:
    # A dictionary that is absent, cannot be read, or is not valid UTF-8 MUST raise `DomainDictionaryError`
    # and NEVER yield an empty mapping, because a caller that acts on the listed groups would take it for a
    # dictionary that lists none. A dictionary that was read and lists no group returns an empty mapping.

    # guard: an absent file says nothing about which groups are listed
    if not self._path.is_file():
      raise DomainDictionaryError(f"domain dictionary '{self._path}' does not exist")

    # a file that cannot be read or decoded says no more than an absent one
    try:
      return self.read_groups()
    except (OSError, UnicodeDecodeError) as error:
      raise DomainDictionaryError(
        f"domain dictionary '{self._path}' could not be read: {type(error).__name__}: {error}"
      ) from error

  def read_groups(self) -> dict[str, str]:
    """
    Parse the dictionary and return its group→gloss mapping.

    Guarantees:
      - The reserved `unfiled` group is never a key of the returned mapping,
        even when the dictionary file declares it.
      - An absent dictionary file reads as an empty mapping and never raises for it; a caller that acts on which
        groups are listed reads through `load_groups` instead.

    Returns:
      Mapping of group key to one-line gloss (empty string when a group has
      no prose line). Empty when the file is absent.

    Raises:
      OSError: If the file exists and cannot be opened or read.
      UnicodeDecodeError: If the file is not valid UTF-8.
    """

    # Contract:
    # The reserved `unfiled` group is NEVER a key of the returned mapping,
    # even when the dictionary file declares it as an entry.

    # Contract:
    # An absent dictionary file reads as an empty mapping and NEVER raises for it, so a read-only
    # inspection of the dictionary never fails on a missing one; a caller that acts on which groups are
    # listed, such as the index and section renderers and the planner, reads through `load_groups` instead.

    # Domain(wiki.domains):
    # # How the dictionary declares a group
    # The dictionary is the project's registry of legal groups: each entry is announced by its own
    # heading, and the first line of prose beneath it is the group's one-line gloss, reused wherever
    # the group is listed. An entry without prose is legal and simply carries no gloss. A group name
    # is a dotted hierarchy, and that hierarchy is also the shape of the published tree, so naming a
    # group is a filing decision. The reserved parking group is the one name the registry may never
    # hold — it marks knowledge whose real group is not agreed yet, and admitting it as a declared
    # group would make the parking permanent instead of temporary.

    # guard: dictionary file absent — no groups
    if not self._path.is_file():
      return {}

    # every located entry with the text of its gloss line; an entry with no prose carries an empty gloss
    lines = self._path.read_text(encoding = _ENCODING).splitlines()
    return {
      entry.group: lines[entry.gloss].strip() if entry.gloss is not None else ""
      for entry in self.locate_entries(lines)
    }

  @classmethod
  def locate_entries(cls, lines: list[str]) -> list[DictionaryEntry]:
    """
    Locate the group entries a dictionary's lines declare.

    Guarantees:
      - The reserved `unfiled` group is never among the returned entries, even when a heading declares it.

    Args:
      lines: The dictionary's lines, with or without their line ends.

    Returns:
      The entries in file order, each with the index of its heading line and of its gloss line; a heading written
      twice yields two entries.
    """

    # Contract:
    # The reserved `unfiled` group is NEVER among the returned entries, even when a heading declares it: a caller
    # that edits the dictionary by these entries can then never rename, regloss or remove the parking group.

    # sweep the lines: a heading opens an entry, the first prose line under it is its gloss
    entries: list[DictionaryEntry] = []
    is_open = False
    for idx, raw in enumerate(lines):
      line = raw.strip()

      # a `## <group>` heading opens a new group entry; the reserved parking group opens none
      if line.startswith(cls._HEADING_PREFIX):
        group = line[len(cls._HEADING_PREFIX):].strip()
        is_open = group != RESERVED_GROUP
        if is_open:
          entries.append(DictionaryEntry(group = group, heading = idx, gloss = None))
        continue

      # prose outside any group, blank lines, sub-headings, Tags: lines, comments
      if (
        not is_open
        or entries[-1].gloss is not None
        or not line
        or line.startswith(( "#", cls._TAGS_PREFIX, cls._COMMENT_PREFIX ))
      ):
        continue

      # the first prose line under the heading is the gloss
      entries[-1] = DictionaryEntry(group = entries[-1].group, heading = entries[-1].heading, gloss = idx)
    return entries


# ────────────────────────────────────────────────────────────────────────────
class DomainScanError(Exception):
  """
  Failure to list the code files a domain scan sweeps.

  Raised when git cannot list the repository's tracked files; the message carries git's own report. It is never
  raised for a repository in which no tracked file matches the code globs.
  """


# ────────────────────────────────────────────────────────────────────────────
class DomainScanner:
  """
  Collector of `Domain(…)` and `Contract:` blocks from the repo's code files.

  Only files tracked by the repository and matching the configured code globs are considered. The language plugins
  enabled in the repository find the comment blocks; the scanner returns them grouped by their declared group key.

  Guarantees:
    - Every code file listed in `unreadable` has an entry in `unreadable_groups` and in `unreadable_reasons`: the
      groups its block headers still name, or `None` when nothing can be known (the file cannot be opened at all,
      or its bytes are not line text), and why its blocks could not be learnt. `None` is never replaced by an
      empty list, so a caller can tell a file that names no group from one that may hold blocks of any group.
    - A code file is never read as holding no block because its blocks could not be learnt. Two cases are kept
      apart. A code file no language plugin answered for (no enabled plugin claims it, the plugin listing or the
      plugin call failed, there is no usable entry, or the plugin could not open it) has its raw text searched for
      `Domain(…)` headers anywhere on a line, a line ending only at a newline; it is recorded as unreadable with
      the groups found only when that search names a group, and with `None` when the file cannot be opened at all
      or its bytes, read as UTF-8 with undecodable bytes replaced, carry a NUL character and so are not line text,
      while a file of this case that is line text and names no group is not recorded. A code file its own
      language plugin reports it cannot read is always recorded, with the groups the plugin's headers name,
      possibly none (an empty list). Each recorded file, and each failed request, is reported on stderr.
    - The stored text of a block opens every line with the wiki's own mark followed by one space and the comment
      line's content, or the mark alone for a line with no content, whatever comment syntax the block was written
      in, so the same comment content yields the same text on every scan.
    - A sweep (`scan` or `scan_contracts`) raises `DomainScanError` when git cannot list the tracked files of a
      checkout (it exits non-zero or cannot be started), instead of returning an empty result; outside any git
      checkout, or in a checkout with no tracked file matching the code globs, the result is empty.
    - A tracked path name that is not UTF-8 never stops a sweep: a name matching no code glob is ignored, and a
      name matching a code glob that cannot be represented as UTF-8 is reported on stderr and skipped, while
      every other code file is swept as usual. Such a skipped code file is searched for `Domain(…)` headers under
      its real name and, when it names a group or nothing can be known about it, recorded in `unreadable` under a
      spelling that is valid UTF-8 text, the odd bytes shown as escapes, so the knowledge it holds is never read
      as gone.

  Notes:
    - The sweeps of one scanner remember what the language plugins answered for a code file and ask again only
      after the file's content changes.
    - A sweep runs `git ls-files` and calls the language plugins; every problem it meets is reported on stderr.

  Attributes:
    unreadable:
      Repo-relative paths of the code files a sweep could not learn the blocks of, or left out for a name that
      is not valid UTF-8 (listed under an escaped spelling); their blocks are not taken for gone.

    unreadable_groups:
      For each unreadable code file, the groups its block headers still name, or `None` when nothing can be known:
      the file cannot be opened at all, or its bytes are not line text.

    unreadable_reasons:
      For each unreadable code file, why its blocks could not be learnt, in a few words.
  """

  # Contract:
  # Every code file listed in `unreadable` has an entry in `unreadable_groups` and in `unreadable_reasons`: the
  # groups its block headers still name, or `None` when nothing can be known — the file cannot be opened at all,
  # or its bytes are not line text — and why its blocks could not be learnt. `None` is NEVER replaced by an
  # empty list, so a caller can tell a file that names no group from one that may hold blocks of any group.

  # Contract:
  # A code file the globs claim is NEVER read as holding no block because its blocks could not be learnt. Two
  # cases are kept apart. (a) A file no language plugin answered for — no enabled plugin claims it, the plugin
  # listing or the plugin call failed, the answer has no usable entry for it, or the plugin could not open it —
  # has its raw text searched for `Domain(…)` headers anywhere on a line, a line ending only at a newline. It
  # is recorded in `unreadable` with the groups found ONLY when that search names a group, and with `None`
  # when the file cannot be opened at all or when its bytes, read as UTF-8 with undecodable bytes replaced,
  # carry a NUL character: such bytes are not line text (UTF-16 and UTF-32 write a NUL beside every ASCII
  # letter), a header may stand in them unseen, and no encoding is guessed. A file of this case that is line
  # text and in which no header is found holds nothing back and is NOT recorded. (b) A file
  # its own language plugin reports it cannot read, naming the headers it still made out, is ALWAYS recorded,
  # with the groups those headers name — possibly none, as an empty list. Each recorded file, and each failed
  # request, is reported on stderr.

  # Contract:
  # The stored text of a block ALWAYS opens every line with the wiki's own mark followed by one space and the
  # comment line's content, or the mark alone for a line with no content, whatever comment syntax the block was
  # written in. Callers digest that text, so the same comment content MUST yield the same text on every scan.

  # Contract:
  # When git cannot list the tracked files of a checkout — it exits non-zero or cannot be started — a sweep
  # (`scan` or `scan_contracts`) raises `DomainScanError`; it NEVER returns an empty result, which a caller
  # would read as every block being gone. Outside any git checkout the sweep is still empty, and so is a
  # checkout in which no tracked file matches the code globs.

  # Contract:
  # A tracked path name that is not UTF-8 NEVER stops a sweep. A name that matches no code glob is simply not a
  # code file and is ignored. A name that matches a code glob but cannot be represented as UTF-8 is reported on
  # stderr and skipped, and every other code file is swept as usual. No language plugin is asked about such a
  # name; the file is opened under its real name and searched for `Domain(…)` headers like any other file no
  # plugin answered for. When it names a group, or nothing can be known about it, it is recorded in `unreadable`
  # under a spelling that is valid UTF-8 text, the odd bytes shown as escapes, so the knowledge it holds is held back
  # and NEVER read as gone.

  def __init__(self, *, repo: Path, code_globs: list[str]) -> None:
    """
    Create a scanner for the code files of one repository.

    Args:
      repo: Absolute repository root.
      code_globs: Glob patterns selecting the code files to sweep.
    """
    # the roots of the sweep: repo for git enumeration, globs for the file filter
    self._repo = Path(repo).resolve()
    self._globs = code_globs
    self._matcher = _scope.GlobMatcher()

    # the door to the language plugins, which find the comment blocks of every code file
    self._language = _language.LanguageBlocks(repo = self._repo)

    # opt: what the language plugins answered for a file is remembered under a digest of the file's bytes and
    # shared by the block and the contract sweep, so a file is asked about once; correct because a language
    # plugin's answer for a file depends only on that file's bytes and on the marker patterns, which never change
    self._answers: dict[str, tuple[str | None, dict | None, str]] = {}

    # the code files a sweep could not learn the blocks of — a caller must not take their blocks for gone
    self.unreadable: list[str] = []

    # per unreadable file, the groups its block headers still name; None when nothing is known about the file
    self.unreadable_groups: dict[str, list[str] | None] = {}

    # per unreadable file, why its blocks could not be learnt
    self.unreadable_reasons: dict[str, str] = {}

  def scan(self) -> dict[str, list[dict]]:
    """
    Return every `Domain(…)` block found in the repo's code files, grouped by group key.

    Guarantees:
      - Blocks of one group are ordered by file path, then by line, on every scan of the same checkout.

    Notes:
      - A code file no language plugin answered for is recorded in `unreadable`, `unreadable_groups` and
        `unreadable_reasons` only when the scanner's own search of its text names a group, or, with `None`, when it
        cannot be opened at all or its bytes are not line text.
      - A code file of that case that is line text and names no group is not recorded.
      - A code file its own language plugin reports it cannot read is always recorded, with the groups the plugin's
        headers name, possibly none (an empty list).

    Returns:
      Mapping of group key to its block dicts (`group`, `path`, `line`, `text`, `heading`,
      `owner_digest`, `markers`), each list sorted by `(path, line)` for a stable order. `owner_digest` is the
      digest of the code that owns the block, as the file's language plugin reports it. `markers` lists the
      notes of unfinished code standing in the code the block describes.

    Raises:
      DomainScanError: When git cannot list the tracked files of the checkout.
    """

    # Contract:
    # Blocks of one group are ALWAYS ordered by file path, then by line number;
    # callers that digest a group's text rely on that order being reproducible.

    # collect every block, bucketed by its group key
    groups: dict[str, list[dict]] = {}
    for rel, entry in self._read_entries().items():
      for block in self._build_blocks(rel, entry):
        groups.setdefault(block[BLOCK_GROUP], []).append(block)

    # stable order inside each group: file path, then position in the file
    for blocks in groups.values():
      blocks.sort(key = lambda blk: (blk[BLOCK_PATH], blk[BLOCK_LINE]))
    return groups

  def _code_files(self) -> list[str]:
    """
    Enumerate the repo-relative paths of code files matching the globs.

    Notes:
      - A tracked path name that is not UTF-8 never fails the listing: a name matching no code glob is not a code
        file, and a name matching a code glob is reported on stderr and left out of the result. Such a file is
        searched for group headers under its real name and, when it names a group or nothing can be known about
        it, recorded in `unreadable` under a spelling that is valid UTF-8 text, so its knowledge is never read as
        gone.

    Returns:
      Sorted list of repo-relative POSIX paths, each valid UTF-8; empty when the repo lies outside any git checkout
      or, inside one, no tracked file matches.

    Raises:
      DomainScanError: When git cannot list the tracked files of a checkout or cannot be started.
    """
    # the repository's tracked files, as git lists them, taken as bytes so the exit status alone tells whether
    # the listing succeeded; a listing git cannot start is a listing that failed
    try:
      proc = subprocess.run(
        [ "git", "ls-files", "-z" ],
        cwd = str(self._repo),
        capture_output = True,
        check = False,
      )
    except OSError as error:
      raise DomainScanError(f"git could not list the code files of '{self._repo}': {error}") from error

    # guard: outside any git checkout there is no tracked file to scan
    if proc.returncode != 0 and not any(
      (folder / _GIT_DIR).exists() for folder in ( self._repo, *self._repo.parents )
    ):
      return []

    # guard: git could not list the files of a checkout — that is not the same as a repository with no code
    # file, and a caller that took it for one would read every block as gone
    if proc.returncode != 0:
      raise DomainScanError(
        f"git could not list the code files of '{self._repo}': "
        f"{proc.stderr.decode(_ENCODING, errors = _DECODE_LOSSY).strip() or proc.returncode}"
      )

    # keep only the files a configured code glob claims; each name is decoded without loss, so a name that is not
    # UTF-8 and matches no glob is simply not a code file
    claimed = sorted(
      rel for rel in os.fsdecode(proc.stdout).split(_NUL)
      if rel and any(self._matcher.match(rel, pat) for pat in self._globs)
    )

    # a claimed file whose name is not UTF-8 cannot be named in a document; it is reported and left out, and the
    # other files are scanned as usual
    files: list[str] = []
    for rel in claimed:
      try:
        rel.encode(_ENCODING)
      except UnicodeEncodeError:
        print(f"domain scan: skipped a code file whose name is not UTF-8: {rel!r}", file = sys.stderr)

        # no language plugin can be asked about a name that cannot be written, so the file is searched for group
        # headers under its real name and remembered under a spelling that can be written
        # waiver: `backslashreplace` is the stdlib codec error-handler name that spells an unencodable byte out
        spelled = rel.encode(_ENCODING, errors = "backslashreplace").decode(_ENCODING)
        self._record_unanswered(spelled, self._repo / rel, REASON_ODD_NAME)
        continue
      files.append(rel)
    return files

  def _read_entries(self) -> dict[str, dict]:
    """
    Return what the language plugins found in every code file whose blocks could be learnt.

    Notes:
      - A code file whose blocks could not be learnt is left out of the result.
      - A code file no language plugin answered for is recorded in `unreadable`, with its groups in
        `unreadable_groups` and its reason in `unreadable_reasons`, only when the scanner's own search of its text
        names a group, or, with `None`, it cannot be opened or its bytes are not line text; one that is line text
        and names no group is left out unrecorded.
      - A code file its own language plugin reports it cannot read is always recorded, with the groups the plugin's
        headers name, possibly none (an empty list).
      - Each recorded file is reported on stderr the first time it is met.

    Returns:
      Repo-relative path mapped to its language plugin's entry, in path order, for every readable code file.

    Raises:
      DomainScanError: When git cannot list the tracked files of the checkout.
    """
    files = self._code_files()

    # a file is asked about again only when its bytes changed since the answer was remembered; a file that
    # cannot be opened has no bytes to hand to anyone, so nothing is asked and nothing is known about it
    prints = { rel: self._read_fingerprint(rel) for rel in files }
    for rel in files:
      if prints[rel] is None:
        if rel not in self.unreadable:
          print(f"domain scan: a code file could not be opened: {rel}", file = sys.stderr)
        self._answers[rel] = (None, None, REASON_UNOPENABLE)
    stale = [
      rel for rel in files
      if prints[rel] is not None and (rel not in self._answers or self._answers[rel][0] != prints[rel])
    ]

    # one request covers every file whose answer is missing or out of date
    if stale:
      sweep = self._language.read(stale, SCAN_MARKERS)
      for warning in sweep.warnings:
        print(f"domain scan: {warning}", file = sys.stderr)
      for rel in stale:
        self._answers[rel] = (prints[rel], sweep.files.get(rel), sweep.reasons.get(rel) or REASON_NO_ENTRY)

    # Domain(wiki.domains):
    # # A code file no language plugin answered for
    # The wiki knows no programming language: the language plugins enabled in the repository find the knowledge
    # comments of every code file and name the code each comment describes. A code file may therefore go
    # unanswered for reasons that have nothing to do with its content: no enabled language plugin claims files of
    # its kind, its language plugin failed or said nothing about it, the plugin could not read it, or its name
    # cannot be written. What such a file holds is unknown, never empty, so the wiki bounds it without knowing any
    # syntax: it searches the file's raw text for a knowledge header anywhere on a line. That search may name a
    # group too many and never one too few. Only the groups it names are held back, and an unanswered file that
    # names none holds nothing back and is no failure. A file that cannot be opened at all stays wholly unknown,
    # and every group is held back for it. So does a file whose bytes are not text written one byte per plain
    # letter: an encoding that pads every letter with an empty byte hides a header from that search, the padding
    # shows that it may, and the wiki never guesses an encoding to look behind it. A file its own language plugin
    # reports it cannot read is a different
    # case: the file is damaged, so it is always shown as a failure, and the groups held back for it are the ones
    # named by the headers the plugin still made out — none when it made out no header.

    # the readable files' entries; every other file is bounded by the headers it still shows
    entries: dict[str, dict] = {}
    for rel in files:
      _print, entry, reason = self._answers[rel]

      # the language plugin read the file — its entry is the answer
      if entry is not None and entry[_language.ENTRY_READABLE]:
        entries[rel] = entry
        continue

      # the headers the plugin still made out of a file it could not read, when it named any
      headers = entry.get(_language.ENTRY_HEADERS) if entry is not None else None
      if headers is not None:
        if rel not in self.unreadable:
          print(f"domain scan: the language plugin could not read: {rel}", file = sys.stderr)

        # every `Domain(…)` header names its group; the file is recorded with those, even when there are none
        named = {
          match.group(1)
          for header in headers
          if header[_language.BLOCK_MARKER] == MARKER_DOMAIN
          and (match := DOMAIN_HEADER_RE.match(header[_language.HEADER_CONTENT]))
        }
        self._record_unreadable(rel, sorted(named), REASON_UNDECODABLE)
        continue

      # nobody answered for the file: the wiki searches its raw text for the headers itself
      self._record_unanswered(rel, self._repo / rel, reason if entry is None else REASON_UNOPENED)
    return entries

  def _read_fingerprint(self, rel: str) -> str | None:
    """
    Digest the bytes of one code file.

    Args:
      rel: Repo-relative POSIX path of the file.

    Returns:
      Hex sha256 of the file's bytes; `None` when the file cannot be opened.
    """
    try:
      return hashlib.sha256((self._repo / rel).read_bytes()).hexdigest()
    except OSError:
      return None

  @staticmethod
  def probe_groups(abs_path: Path) -> tuple[list[str] | None, str | None]:
    """
    Name the groups a code file no language plugin answered for may hold blocks of.

    Args:
      abs_path: Absolute path of the code file.

    Returns:
      A pair of the groups and the reason nothing is known.
        - Groups: the sorted keys of the `Domain(…)` headers found anywhere on a line, a line ending only at a
          newline, by a read that tolerates undecodable bytes; `None` when the file cannot be opened at all or its
          bytes are not line text, so nothing is known about what it holds.
        - Reason: why nothing is known, in a few words; `None` when the groups are known.
    """
    # the bytes as they stand, with every undecodable one replaced: a header is plain ASCII and survives
    try:
      text = abs_path.read_bytes().decode(_ENCODING, errors = _DECODE_LOSSY)
    except OSError:
      return None, REASON_UNOPENABLE

    # guard: a NUL character means the bytes are not line text in a one-byte-per-ASCII-letter encoding (UTF-16
    # and UTF-32 write one beside every ASCII letter), so a header may stand there unseen — nothing is known
    if _NUL in text:
      return None, REASON_NOT_TEXT

    # no comment syntax is assumed: a header counts wherever it stands on a line, and a line ends only at a
    # newline, so no other control character can cut a header in two
    return sorted({
      match.group(1) for match in ( DOMAIN_HEADER_RE.search(line) for line in text.split(_NEWLINE) ) if match
    }), None

  def _record_unreadable(self, rel: str, groups: list[str] | None, reason: str) -> None:
    """
    Remember a code file whose blocks could not be learnt, with the groups it may hold blocks of.

    Notes:
      - The file is listed once; a later call for the same file replaces its groups and its reason.

    Args:
      rel: Repo-relative path the file is recorded under, valid UTF-8.
      groups: The groups the file's headers name; `None` when nothing is known about the file.
      reason: Why the file's blocks could not be learnt, in a few words.
    """
    # the file is listed once, with what is known of it as it stands now
    if rel not in self.unreadable:
      self.unreadable.append(rel)
    self.unreadable_groups[rel] = groups
    self.unreadable_reasons[rel] = reason

  def _record_unanswered(self, rel: str, abs_path: Path, reason: str) -> None:
    """
    Search a code file no language plugin answered for and remember it when it may hold blocks.

    Notes:
      - A file that is line text and names no group is not recorded.
      - The recorded reason names why no language plugin answered and, when the search itself could tell nothing
        about the file, why that is.

    Args:
      rel: Repo-relative path the file is recorded under, valid UTF-8.
      abs_path: Absolute path the file is opened by.
      reason: Why no language plugin answered for the file, in a few words.
    """
    groups, unknown = self.probe_groups(abs_path)

    # guard: the file opens and names no group — it holds nothing back and is no failure
    if groups is not None and not groups:
      return

    # the file names a group, or nothing can be known about it: it is listed with what the search found, and
    # the reason says both why nobody answered and, when it differs, why the search could tell nothing either
    said = reason if unknown is None or unknown == reason else f"{reason}; {unknown}"
    self._record_unreadable(rel, groups, said)

  @staticmethod
  def _render_text(lines: list[str]) -> str:
    """
    Render the content lines of a block as its stored text.

    Args:
      lines: The block's comment lines as content, the header first.

    Returns:
      The lines joined by newlines, each opened by the wiki's own mark.
    """

    # Decision: the stored text keeps a `#` in front of every line, not the bare content — a group's digest is
    # taken over this text, and every document generated before the language plugins took over the parsing was
    # stamped from `#`-comment source lines; dropping the mark would mark every document stale and queue a
    # rewrite of each. The mark is the wiki's own canonical form now, the same for every language.

    # the mark, one space and the content; the mark alone for a line with no content
    return "\n".join(f"{_CANON_MARK} {line}" if line else _CANON_MARK for line in lines)

  @classmethod
  def _build_blocks(cls, rel: str, entry: dict) -> list[dict]:
    """
    Build the `Domain(…)` block dicts of one file from its language plugin's entry.

    Args:
      rel: Repo-relative POSIX path recorded on each block.
      entry: The language plugin's entry for the file.

    Returns:
      List of block dicts in file order, each text keeping the guarantees and the notes of unfinished code
      that follow the block without a gap; empty when the file carries no `Domain(…)` block.
    """

    # Domain(wiki.domains):
    # # What a knowledge block is and where it ends
    # A knowledge block is a run of adjacent comment lines opened by a header naming the group the
    # knowledge belongs to. The run continues while the following lines are comments and ends at the
    # first line that is not one, or at the next header — one uninterrupted comment paragraph carries
    # exactly one concept, so a blank line between two paragraphs separates two blocks. A note of unfinished
    # code written inside the run stays part of the block's text and does not end the block. Every block is
    # recorded with the file and the line it was written at, so the published document can send a
    # reader back to the code the rule governs.

    # every block of the file by the line its header sits on, to find what a block is followed by
    found = entry[_language.ENTRY_BLOCKS]
    by_line = { blk[_language.BLOCK_LINE]: blk for blk in found }
    blocks: list[dict] = []
    for blk in found:
      # not a knowledge block — keep sweeping
      if blk[_language.BLOCK_MARKER] != MARKER_DOMAIN:
        continue

      # guard: the header names no group the grammar can read — there is nothing to file the block under
      match = DOMAIN_HEADER_RE.match(blk[_language.BLOCK_LINES][0])
      if not match:
        continue

      # the block's own lines, which the guarantees and the notes of unfinished code found below may extend
      body = list(blk[_language.BLOCK_LINES])

      # Decision: a guarantee written right under a knowledge block, with no line between them, stays part of
      # that block's text, not cut off where the language plugin ends the block — the run of comment lines up
      # to the next knowledge header has always been the block, a group's digest is taken over it, and cutting
      # it would mark such a document stale although no wording moved.

      # the guarantees and the notes of unfinished code that follow the block without a gap join its text
      cls._extend_run(body, blk, by_line = by_line, followers = ( MARKER_CONTRACT, *_UNFINISHED_MARKERS ))

      # Domain(wiki.domains):
      # # A block is named by its title line
      # The first body line of a knowledge block is its title, written as a second-level comment
      # heading. That title names the published document the block becomes and is the only name the
      # document has; a block whose first body line is not a title is recorded without a heading, and
      # the planner reports it instead of inventing a name for it.

      # the title line, when the block opens with one
      title = BLOCK_TITLE_RE.match(body[1]) if len(body) > 1 else None
      blocks.append({
        BLOCK_GROUP:   match.group(1),
        BLOCK_PATH:    rel,
        BLOCK_LINE:    blk[_language.BLOCK_LINE],
        BLOCK_TEXT:    cls._render_text(body),
        BLOCK_HEADING: title.group(1) if title else None,
        BLOCK_OWNER:   blk[_language.BLOCK_OWNER],
        BLOCK_MARKERS: cls._find_all_markers(found, blk),
      })
    return blocks

  @staticmethod
  def _extend_run(body: list[str], blk: dict, *, by_line: dict[int, dict], followers: tuple[str, ...]) -> None:
    """
    Extend a block's lines with the blocks of the named markers that follow it without a gap.

    Args:
      body: The block's own lines, extended in place.
      blk: The language plugin's block the lines belong to.
      by_line: Every block of the file by the line its header sits on.
      followers: Marker ids of the blocks that join the run.
    """
    # a follower starts on the line right after the run so far; the run grows until none does
    follower = by_line.get(blk[_language.BLOCK_LINE] + len(body))
    while follower is not None and follower[_language.BLOCK_MARKER] in followers:
      body.extend(follower[_language.BLOCK_LINES])
      follower = by_line.get(blk[_language.BLOCK_LINE] + len(body))

  @classmethod
  def _find_all_markers(cls, found: list[dict], blk: dict) -> list[dict]:
    """
    List the notes of unfinished code that sit in the code one knowledge block describes.

    Args:
      found: Every block the language plugin returned for the file, in file order.
      blk: The knowledge block's own entry among them.

    Returns:
      One `{line, text}` dict per note, in file order; empty when the code carries none.
    """

    # Domain(wiki.domains):
    # # Which unfinished code belongs to a knowledge block
    # Code is marked unfinished by a comment that opens with one of two markers: one says the code is not written
    # yet, the other says it is a temporary simplification. Such a note belongs to a knowledge block when it
    # stands in the code that block describes: in the same construct the block is written in, or in a construct
    # nested inside it, as a method is nested in its class. A note elsewhere in the file, or in another file,
    # belongs to other knowledge or to none. A note is found only when it stands on a line of its own.

    # the construct the block describes: its name, when it has one, and the digest of its code
    symbol = blk[_language.BLOCK_SYMBOL]
    owner = blk[_language.BLOCK_OWNER]
    markers: list[dict] = []
    for other in found:
      # not a note of unfinished code — keep sweeping
      if other[_language.BLOCK_MARKER] not in _UNFINISHED_MARKERS:
        continue

      # the note stands in the very construct the block describes — the same name and the same code, since two
      # constructs of one shape share a digest — or in one nested inside it
      inner = other[_language.BLOCK_SYMBOL]
      is_same = owner is not None and other[_language.BLOCK_OWNER] == owner and inner == symbol
      is_nested = symbol is not None and inner is not None and inner.startswith(f"{symbol}.")
      if is_same or is_nested:
        markers.append({
          BLOCK_LINE: other[_language.BLOCK_LINE],
          BLOCK_TEXT: cls._render_text(other[_language.BLOCK_LINES]),
        })
    return markers

  @staticmethod
  def attribute_contracts(blocks: list[dict], contracts: list[dict]) -> list[list[dict]]:
    """
    Attribute every contract to the nearest block of its own file.

    Guarantees:
      - The result is index-aligned with `blocks`; a contract whose file carries no block is dropped.

    Args:
      blocks: One group's `Domain(…)` block dicts.
      contracts: The same group's attributed `Contract:` block dicts.

    Returns:
      One contract list per block, in `blocks` order; each contract appears in
      exactly one list, under the block nearest to it by line in the same file.
    """

    # Contract:
    # The returned list is ALWAYS index-aligned with `blocks`, and a contract whose
    # file carries no block of this group is dropped rather than attributed elsewhere.

    # nearest-by-line attribution within the contract's own file
    per_block: list[list[dict]] = [ [] for _blk in blocks ]
    for contract in contracts:
      distances = [
        (abs(blk[BLOCK_LINE] - contract[BLOCK_LINE]), idx)
        for idx, blk in enumerate(blocks)
        if blk[BLOCK_PATH] == contract[BLOCK_PATH]
      ]

      # guard: no block of this group in the contract's file — nothing to attribute to
      if not distances:
        continue
      per_block[min(distances)[1]].append(contract)
    return per_block

  def scan_contracts(self) -> dict[str, list[dict]]:
    """
    Return every `Contract:` block found in the repo's code files, grouped by the group it neighbours.

    The `Contract:` marker carries no group of its own: a block is attributed to the group of the nearest
    `Domain(…)` header in the same file, by line distance. A file with no `Domain(…)` header carries no
    attributable contract, so its `Contract:` blocks are dropped.

    Guarantees:
      - Every returned contract is filed under the group of the nearest `Domain(…)` header in its own file; a file
        with no such header contributes none.
      - Contracts of one group are ordered by file path, then by line, on every scan of the same checkout.

    Notes:
      - A code file no language plugin answered for is recorded in `unreadable`, `unreadable_groups` and
        `unreadable_reasons` only when the scanner's own search of its text names a group, or, with `None`, when it
        cannot be opened at all or its bytes are not line text.
      - A code file of that case that is line text and names no group is not recorded.
      - A code file its own language plugin reports it cannot read is always recorded, with the groups the plugin's
        headers name, possibly none (an empty list).

    Returns:
      Mapping of group key to its contract block dicts (`group`, `path`, `line`, `text`, `symbol`,
      `owner_digest`), each list sorted by `(path, line)`. `symbol` names the code the contract sits in and
      `owner_digest` is the digest of the code that owns the block, both as the file's language plugin reports
      them.

    Raises:
      DomainScanError: When git cannot list the tracked files of the checkout.
    """

    # Contract:
    # A returned contract is ALWAYS filed under the group of the nearest
    # `Domain(…)` header in its own file; a file carrying no such header
    # contributes no contract at all.

    # Contract:
    # Contracts of one group are ALWAYS ordered by file path, then by line
    # number; callers that digest a group's text rely on that order.

    # collect every attributable contract, bucketed by the group it neighbours
    groups: dict[str, list[dict]] = {}
    for rel, entry in self._read_entries().items():
      for block in self._build_contracts(rel, entry):
        groups.setdefault(block[BLOCK_GROUP], []).append(block)

    # stable order inside each group: file path, then position in the file
    for blocks in groups.values():
      blocks.sort(key = lambda blk: (blk[BLOCK_PATH], blk[BLOCK_LINE]))
    return groups

  @classmethod
  def _build_contracts(cls, rel: str, entry: dict) -> list[dict]:
    """
    Build the attributable `Contract:` block dicts of one file from its language plugin's entry.

    Args:
      rel: Repo-relative POSIX path recorded on each block.
      entry: The language plugin's entry for the file.

    Returns:
      List of block dicts in file order, each text keeping the notes of unfinished code that follow the
      block without a gap; empty when the file carries no `Contract:` block, or carries no `Domain(…)`
      header to attribute one to.
    """
    found = entry[_language.ENTRY_BLOCKS]

    # Domain(wiki.domains):
    # # How a recorded guarantee inherits a group
    # A recorded guarantee names no group of its own, so it is filed under the concept it stands
    # nearest to: the group of the closest knowledge header in the same file, measured in lines. A
    # file that documents no concept offers nothing to attribute to, and the guarantees written in it
    # stay out of every published document until a knowledge block joins that file.

    # the neighbourhood a contract inherits its group from: every Domain header's position, in file order
    domain_lines = [
      (blk[_language.BLOCK_LINE], match.group(1))
      for blk in found
      if blk[_language.BLOCK_MARKER] == MARKER_DOMAIN
      and (match := DOMAIN_HEADER_RE.match(blk[_language.BLOCK_LINES][0]))
    ]

    # guard: no Domain header anywhere in the file — nothing to attribute to
    if not domain_lines:
      return []

    # Decision: nearest-Domain-header attribution, not an `unfiled`-style parking group —
    # a contract carries no dictionary entry of its own to grow, and `unfiled` already
    # means "a real group not yet known"; a file with zero Domain headers drops its
    # contracts above rather than parking them, since nothing would ever refile them.

    # every block of the file by the line its header sits on, to find what a guarantee is followed by
    by_line = { blk[_language.BLOCK_LINE]: blk for blk in found }

    # record each contract under its resolved group, with the anchor its Contracts entry needs
    contracts: list[dict] = []
    for blk in found:
      # not a guarantee — keep sweeping
      if blk[_language.BLOCK_MARKER] != MARKER_CONTRACT:
        continue

      # the nearest header is the one fewest lines away from the contract's own header line, above or below;
      # of two headers equally far the earlier one in the file wins, because the position breaks the tie
      nearest = min(
        (abs(line - blk[_language.BLOCK_LINE]), idx) for idx, (line, _group) in enumerate(domain_lines)
      )[1]

      # the notes of unfinished code that follow the guarantee without a gap stay part of its text
      body = list(blk[_language.BLOCK_LINES])
      cls._extend_run(body, blk, by_line = by_line, followers = _UNFINISHED_MARKERS)

      # the guarantee as the planner files it: its group, its place, its text and the code it is anchored to
      contracts.append({
        BLOCK_GROUP:  domain_lines[nearest][1],
        BLOCK_PATH:   rel,
        BLOCK_LINE:   blk[_language.BLOCK_LINE],
        BLOCK_TEXT:   cls._render_text(body),
        BLOCK_SYMBOL: blk[_language.BLOCK_SYMBOL],
        BLOCK_OWNER:  blk[_language.BLOCK_OWNER],
      })
    return contracts


# ────────────────────────────────────────────────────────────────────────────
@dataclass(frozen = True)
class DocRef:
  """
  What one markdown file under the output tree is, by its place in the tree.

  Attributes:
    kind: `KIND_FOLDER_NOTE` or `KIND_BLOCK_DOC`.
    group: Dot-separated key of the group whose folder holds the file; empty for a file
      directly under the output directory, which belongs to no group folder.
    slug: The file's stem for a block doc; `None` for a folder note.
  """

  kind: str
  group: str
  slug: str | None


# ────────────────────────────────────────────────────────────────────────────
@dataclass(frozen = True)
class _Survey:
  """
  One read of the code and the dictionary, shared by the plan and the restamp.

  Attributes:
    dictionary: Group→gloss mapping from the dictionary file.
    scanned: Group→blocks mapping from the code scan.
    contracts: Group→contracts mapping from the code scan.
    layout: Path mapper for the output directory.
    folded: The documents of every listed group with blocks, in slug order.
    untitled: The `{group, path, line}` of every listed block without a title.
    unreadable: The code files the scan could not read, as repo-relative paths.
    hidden: Per unreadable code file, the groups its block headers still name, or `None` when nothing can be
      known about the file (it cannot be opened at all, or its bytes are not line text) and it may hold blocks
      of any group.
    reasons: Per unreadable code file, why its blocks could not be learnt.
  """

  dictionary: dict[str, str]
  scanned: dict[str, list[dict]]
  contracts: dict[str, list[dict]]
  layout: DomainLayout
  folded: dict[str, list[dict]]
  untitled: list[dict]
  unreadable: list[str]
  hidden: dict[str, list[str] | None]
  reasons: dict[str, str]

  def compute_held_groups(self) -> set[str]:
    """
    Compute the listed groups held back because blocks of theirs sit in a code file the scan could not read.

    Returns:
      Keys of the held groups, those with no readable block at all included; every listed group when nothing
      can be known about some file; empty when all code was read.
    """
    # a file nothing can be known about may hold blocks of any group
    if any(groups is None for groups in self.hidden.values()):
      return set(self.dictionary)
    return { name for groups in self.hidden.values() for name in groups or [] if name in self.dictionary }


# ────────────────────────────────────────────────────────────────────────────
class DomainLayout:
  """
  Path mapping between group keys, block slugs and generated doc locations.

  Every dot-separated key segment expands into a directory under the output
  directory; the group's folder holds its folder note, named like the folder,
  and one document per block, named by the block's slug.

  Guarantees:
    - Every derived folder-note or block-doc path classifies back to the group
      it was derived from; a block doc never lands on its group's folder note.
  """

  # Contract:
  # Every folder-note or block-doc path the layout derives MUST classify back to the
  # group it was derived from, and a block doc NEVER takes its folder note's path.

  # Suffix appended to a block slug that equals the folder name, so the doc misses the folder note.
  _CLASH_SUFFIX = "-block"

  # Runs of characters a slug never carries.
  _SLUG_SPLIT_RE = re.compile(r"[^a-z0-9]+")

  def __init__(self, *, output: str) -> None:
    """
    Initialise the layout for one output directory.

    Args:
      output: Repo-relative POSIX path of the output directory (no trailing slash).
    """
    # the tree root every doc path is derived under
    self._output = output

  def group_dir(self, group: str) -> str:
    """
    Return the repo-relative folder of a group.

    Args:
      group: Dot-separated group key.

    Returns:
      Repo-relative POSIX path of the group's folder.
    """
    return "/".join([ self._output, *group.split(".") ])

  def folder_note_rel(self, group: str) -> str:
    """
    Return the repo-relative path of a group's folder note.

    Args:
      group: Dot-separated group key.

    Returns:
      Repo-relative POSIX path of the note named like the group's folder, inside it.
    """
    return f"{self.group_dir(group)}/{group.rsplit('.', 1)[-1]}{_MD_EXT}"

  def doc_rel(self, group: str, slug: str) -> str:
    """
    Return the repo-relative path of one block's document.

    Args:
      group: Dot-separated group key.
      slug: The block's slug, from `slug_for`.

    Returns:
      Repo-relative POSIX path of the block doc inside the group's folder.
    """

    # Domain(wiki.domains):
    # # A block document never takes the folder note's place
    # Every group folder is opened by a note named like the folder itself. A block whose title folds to
    # that same name — letter case aside, since a file system may not tell them apart — would otherwise
    # overwrite the note, so its document takes the name with a fixed suffix instead, and the folder
    # keeps both.

    # a slug equal to the folder name, in any letter case, moves aside so the folder note keeps its path
    stem = slug + self._CLASH_SUFFIX if slug == group.rsplit(".", 1)[-1].lower() else slug
    return f"{self.group_dir(group)}/{stem}{_MD_EXT}"

  @staticmethod
  def compute_section_prefixes(groups: list[str]) -> list[str]:
    """
    List the folders above the given groups that are not groups themselves.

    Args:
      groups: Group keys whose folders exist.

    Returns:
      Every proper key prefix of a group that is not itself one of the groups, sorted.
    """

    # Domain(wiki.domains):
    # # A folder above the groups is a section
    # A group key lays out one folder per segment, so the folders of its leading segments hold other folders
    # rather than documents. Such a folder is a section of the tree: it carries no knowledge of its own and
    # is opened by a note the engine writes, listing the groups and sections directly inside it. A folder
    # that is itself a group's is opened by that group's own note instead.

    # every leading-segment prefix of every group, minus the groups themselves
    keys = set(groups)
    prefixes = {
      ".".join(segments[:depth])
      for segments in ( group.split(".") for group in groups )
      for depth in range(1, len(segments))
    }
    return sorted(prefixes - keys)

  def legacy_doc_rel(self, group: str) -> str:
    """
    Return the path the retired one-document-per-group layout gave a group.

    Args:
      group: Dot-separated group key.

    Returns:
      Repo-relative POSIX path of the flat doc beside the group's folder.
    """
    return self.group_dir(group) + _MD_EXT

  @classmethod
  def slug_for(cls, heading: str) -> str:
    """
    Fold a block heading into the file stem of its document.

    Args:
      heading: The block's title line text.

    Returns:
      Lowercase ASCII letters and digits joined by single hyphens; empty when the
      heading carries none.
    """
    return cls._SLUG_SPLIT_RE.sub("-", heading.lower()).strip("-")

  def classify(self, rel: str) -> DocRef | None:
    """
    Say what one file under the output tree is, by its place in the tree.

    Args:
      rel: Repo-relative POSIX path.

    Returns:
      The file's `DocRef`, or `None` when the path is outside the output
      directory, is not markdown, or is the index file.
    """
    prefix = self._output + "/"

    # guard: outside the output tree or not a markdown doc
    if not rel.startswith(prefix) or not rel.endswith(_MD_EXT):
      return None
    parts = rel[len(prefix):-len(_MD_EXT)].split("/")

    # guard: the index file is never a group doc
    if parts == [ INDEX_NAME[:-len(_MD_EXT)] ]:
      return None

    # a file named like the folder holding it opens that folder; anything else is a block doc
    if len(parts) > 1 and parts[-1] == parts[-2]:
      return DocRef(KIND_FOLDER_NOTE, ".".join(parts[:-1]), None)
    return DocRef(KIND_BLOCK_DOC, ".".join(parts[:-1]), parts[-1])


# ────────────────────────────────────────────────────────────────────────────
class DomainIndex:
  """
  Renderer of the `domains.md` index inside the output directory.

  Owns the generated head of the index, which lists the groups and the docs that need a reader's
  attention; the rest of the file is operator territory.

  Guarantees:
    - Preserves everything from the first `##` heading other than `## Discrepancies` and `## Unfinished`
      onward verbatim across rebuilds; both of those lists are rewritten on every rebuild, so a section the
      operator heads with either name before any heading of their own is rewritten too.
    - Seeds a brand-new index with a `## Context map` stub.
    - Renders the index and the section notes only from a dictionary that was read: an absent or unreadable
      dictionary raises `DomainDictionaryError` and never yields an index that lists no group.
    - Writes an index or section notes handed in as an already made render exactly as handed, without rendering or
      reading the dictionary or the code again; with nothing handed in, it renders them itself.
  """

  # Contract:
  # Everything from the index's first `##` heading other than the engine's own `## Discrepancies` and
  # `## Unfinished` lists onward is operator territory and MUST survive every rebuild verbatim. Both engine
  # lists are rewritten on every rebuild, so a section the operator heads with either name before any
  # heading of their own is the engine's and is rewritten too.

  # Contract:
  # An index rendered where none existed ALWAYS carries a `## Context map` stub,
  # so the operator half of the file is never missing.

  # Contract:
  # The index and the section notes are rendered, and so written, only from a dictionary that was read: an
  # absent or unreadable dictionary MUST raise `DomainDictionaryError` and NEVER render an index that lists
  # no group. A dictionary that was read and lists no group renders an index with an empty listing.

  # Contract:
  # Content handed to the index writer or the section-note writer as an already made render is written exactly
  # as handed: the writer neither renders again nor reads the dictionary or the code again. With nothing handed
  # in, the writer renders the content itself.

  # The headings and the hand-written stub the index renders
  _TITLE           = "# Domains"
  _CONTEXT_HEADING = "## Context map"
  _STUB            = "<!-- Hand-written cross-domain relationships; the list above is engine-rendered. -->"
  _SECTION_PREFIX  = "## "
  _GROUPS_HEADING  = "## Groups"

  def __init__(self, *, cfg: DomainConfig) -> None:
    """
    Initialise the renderer for one configuration.

    Args:
      cfg: The repo's domain configuration.
    """
    # the config carries repo root, output dir, and dictionary location
    self._cfg = cfg
    self._layout = DomainLayout(output = cfg.output)

  def index_rel(self) -> str:
    """
    Return the repo-relative path of the index file.

    Returns:
      Repo-relative POSIX path of `domains.md`.
    """
    return f"{self._cfg.output}/{INDEX_NAME}"

  def render(self) -> str:
    """
    Render the full index content.

    Returns:
      The complete index file content, listing every dictionary group whose
      folder note exists, every doc whose body has a `## Discrepancies` section, and in a list of its own
      after it every doc whose body has an `## Unfinished` section (a doc that cannot be read keeps the line
      the matching list of the index already carries for it), with the preserved (or stub) tail sections
      appended.

    Raises:
      DomainDictionaryError: When the group dictionary is absent, cannot be read, or is not valid UTF-8.
    """
    dictionary = DomainDictionary(path = self._cfg.repo / self._cfg.dictionary).load_groups()

    # Domain(wiki.domains):
    # # Who owns which half of the domain index
    # The index of the domain tree is shared between the engine and the operator. The engine owns the
    # head: the title, the self-describing line in the language the documents are written in, one entry
    # per listed group whose folder note already exists, each carrying the gloss the dictionary gave it,
    # and the list of documents whose own Discrepancies section says they disagree with the code they
    # describe, followed by the list of documents whose own Unfinished section lists the unfinished code
    # they describe. A document that cannot be read, because its bytes are not text or the read fails, says
    # nothing about whether it still has the section a list is built from, and a failed read is not evidence
    # that the disagreement or the unfinished code is gone: in each list such a document keeps the entry the
    # index already carries for it, and gains none it did not have, until it can be read again. Everything from the
    # first other section heading onward belongs to the operator: cross-domain relationships that no
    # block states on its own are written there by hand and survive every rebuild. The head, like the
    # section notes, is rendered only from a dictionary that was read: a dictionary that is missing or
    # cannot be read says nothing about which groups are listed, so the work stops with an error instead
    # of emptying the listing.

    # one line per dictionary group whose folder note exists on disk
    listing: list[str] = []
    for group in sorted(dictionary):
      rel = self._layout.folder_note_rel(group)

      # guard: folder note not generated yet — the group joins the index after its writer runs
      if not (self._cfg.repo / rel).is_file():
        continue
      link = rel[len(self._cfg.output) + 1:]
      gloss = dictionary[group]
      listing.append(f"- [{group}]({link}) — {gloss}" if gloss else f"- [{group}]({link})")

    # the head is engine territory; the tail is whatever prose already follows it.
    # The italic line under the title self-describes the file for the operator, in the same
    # language the listed group docs are authored in (`wiki.domains.language`, as a code).
    explainer = _explainers.explainer_line(_explainers.SURFACE_DOMAINS_INDEX, self._cfg.language_code)
    head = self._TITLE + "\n" + explainer + "\n\n" + "\n".join(listing) + "\n"

    # the engine's lists of docs with a Discrepancies and with an Unfinished section, each only when it has a doc
    for heading in _ENGINE_HEADINGS:
      marked = self._render_marked_lines(heading)
      if marked:
        head += "\n" + heading + "\n\n" + "\n".join(marked) + "\n"

    # the operator's tail survives as it is; a brand-new index gets the stub in its place
    tail = self._read_preserved_tail()
    if tail:
      return head + "\n" + tail
    return head + "\n" + self._CONTEXT_HEADING + "\n\n" + self._STUB + "\n"

  def _render_marked_lines(self, heading: str) -> list[str]:
    """
    List every generated doc whose body has the section a heading names.

    Args:
      heading: The heading of the section, one of the engine's own lists of the index.

    Returns:
      One `- [<title>](<path>)` line per doc with that section, sorted by path, the path
      relative to the output directory and the title taken from the doc's H1. The doc's
      tags play no part in the selection. A doc that cannot be read, being undecodable or unreadable, keeps only
      the entry that the engine's own section under that heading in the current index carries for it (the first
      such entry) and gains no entry it did not have there. That section is looked for only before the
      operator's preserved tail, so a line elsewhere in the index, including a section the operator wrote in the
      tail under the same heading, is never taken. A doc is listed at most once.
    """
    output_abs = self._cfg.repo / self._cfg.output

    # guard: no output tree yet — nothing can be marked
    if not output_abs.is_dir():
      return []

    # the entries the engine's own section of the index carries now, one per doc: a doc that cannot be read is
    # judged by the entry it already has there, never by a line the operator wrote elsewhere in the file
    current: dict[str, str] = {}
    is_engine_section = False
    index_lines = (_read_doc_text(self._cfg.repo / self.index_rel()) or "").splitlines()

    # only the engine's half of the index is read, cut where the operator's preserved tail begins: a section the
    # operator wrote there under the same heading is the operator's
    for line in index_lines[ : self._find_tail_start(index_lines) ]:
      # a heading opens a section; only the one asked for is read
      if line.startswith(self._SECTION_PREFIX):
        is_engine_section = line.strip() == heading
        continue

      # an entry of the engine's section, kept under the doc it links to; the first one stands
      if is_engine_section and line.startswith("- [") and line.endswith(")") and "](" in line:
        current.setdefault(line[line.rfind("](") + 2 : -1], line)

    # every markdown doc of the tree that carries the section asked for, titled by its own H1
    lines: list[tuple[str, str]] = []
    for base, _dirs, files in os.walk(str(output_abs)):
      for fname in files:
        doc_abs = Path(base) / fname
        rel = doc_abs.relative_to(self._cfg.repo).as_posix()

        # only a generated doc is walked; the index and non-markdown files are not
        if self._layout.classify(rel) is None:
          continue

        # the doc's own section, never its tag, decides whether it is listed
        text = _read_doc_text(doc_abs)
        link = rel[len(self._cfg.output) + 1:]

        # a failed read is not evidence that the section is gone: the doc keeps the line the index already
        # carries for it, and gains none it did not have, until it can be read again
        if text is None:
          if link in current:
            lines.append(( link, current[link] ))
          continue

        # only a doc that carries the section is listed
        if not any(line.rstrip() == heading for line in text.splitlines()):
          continue

        # the doc's own H1 names it, its file stem when it has none
        heads = [ line[2:].strip() for line in text.splitlines() if line.startswith("# ") ]
        title = heads[0] if heads else fname[:-len(_MD_EXT)]
        lines.append((link, f"- [{title}]({link})"))
    return [ line for _link, line in sorted(lines) ]

  def render_sections(self, *, scanned: dict[str, list[dict]] | None = None) -> dict[str, str]:
    """
    Render the note of every section folder of the tree.

    Args:
      scanned: Blocks of the code by group, from a scan the caller already made; `None` scans the code now.

    Returns:
      Repo-relative note path to its full content, one per folder above the groups that
      is not a group itself; a section lists the groups and sections directly inside it.

    Raises:
      DomainDictionaryError: When the group dictionary is absent, cannot be read, or is not valid UTF-8.
      DomainScanError: When `scanned` is `None` and git cannot list the tracked code files of the checkout.
    """
    dictionary = DomainDictionary(path = self._cfg.repo / self._cfg.dictionary).load_groups()

    # a caller that scanned the code before writing anything hands its scan in; otherwise the code is scanned now
    if scanned is None:
      scanned = DomainScanner(repo = self._cfg.repo, code_globs = self._cfg.code).scan()

    # the groups whose folder note is written — the same ones the index lists — and the sections above them
    groups = sorted(
      group for group in dictionary
      if scanned.get(group) and (self._cfg.repo / self._layout.folder_note_rel(group)).is_file()
    )
    sections = DomainLayout.compute_section_prefixes(groups)
    explainer = _explainers.explainer_line(_explainers.SURFACE_DOMAIN_SECTION, self._cfg.language_code)

    # each section lists its direct children: groups with their gloss, sub-sections bare
    notes: dict[str, str] = {}
    for section in sections:
      # the section key has `count(".") + 1` segments, so a direct child's key has one more
      depth = section.count(".") + 2
      # every group or section key below this one, cut to that depth, once each
      children = sorted({
        ".".join(key.split(".")[:depth])
        for key in ( *groups, *sections )
        if key.startswith(section + ".")
      })

      # one link line per child, pointing at the folder note named after its last segment
      lines = []
      for child in children:
        last = child.rsplit(".", 1)[-1]
        link = f"./{last}/{last}{_MD_EXT}"
        # a group carries its dictionary gloss, a sub-section stays bare
        gloss = dictionary.get(child) if child in groups else None
        lines.append(f"- [{child}]({link}) — {gloss}" if gloss else f"- [{child}]({link})")

      # the note itself: section frontmatter, title and explainer, then the child list
      notes[self._layout.folder_note_rel(section)] = (
        f"{_FENCE}\n{FM_DOMAIN_SECTION}: {section}\n{_FENCE}\n# {section}\n{explainer}\n\n"
        + self._GROUPS_HEADING + "\n\n" + "\n".join(lines) + "\n"
      )
    return notes

  def has_stale_sections(self) -> bool:
    """
    Report whether any section note on disk differs from its render, or is missing.

    Returns:
      True when a section note needs writing.

    Raises:
      DomainDictionaryError: When the group dictionary is absent, cannot be read, or is not valid UTF-8.
      DomainScanError: When git cannot list the tracked code files of the checkout.
    """
    return any(
      not (self._cfg.repo / rel).is_file() or (self._cfg.repo / rel).read_text(encoding = _ENCODING) != text
      for rel, text in self.render_sections().items()
    )

  def apply_sections(self, *, rendered: dict[str, str] | None = None) -> list[str]:
    """
    Write every section note that differs from its render.

    Args:
      rendered: The section notes a caller rendered already, by repo-relative path, written as given with no second
        render; `None` renders them now.

    Returns:
      Sorted repo-relative paths of the notes written; empty when all were current.

    Raises:
      DomainDictionaryError: When `rendered` is `None` and the group dictionary is absent, cannot be read, or is
        not valid UTF-8.
      DomainScanError: When `rendered` is `None` and git cannot list the tracked code files of the checkout.
    """
    written: list[str] = []

    # a caller that rendered everything before writing anything hands its renders in; otherwise they are made now
    notes = self.render_sections() if rendered is None else rendered
    for rel, text in sorted(notes.items()):
      target = self._cfg.repo / rel

      # the note is current — nothing to write
      if target.is_file() and target.read_text(encoding = _ENCODING) == text:
        continue

      # the whole note replaces what was there
      target.parent.mkdir(parents = True, exist_ok = True)
      TextFile(path = target).write(text)
      written.append(rel)
    return written

  def apply(self, *, rendered: str | None = None) -> bool:
    """
    Write the rendered index when it differs from the file on disk.

    Args:
      rendered: The index content a caller rendered already, written as given with no second render; `None`
        renders it now.

    Returns:
      True when the file was (re)written, False when it was already current.

    Raises:
      DomainDictionaryError: When `rendered` is `None` and the group dictionary is absent, cannot be read, or is
        not valid UTF-8.
    """
    index_abs = self._cfg.repo / self.index_rel()

    # a caller that rendered everything before writing anything hands its render in; otherwise it is made now
    rendered = self.render() if rendered is None else rendered
    existing = index_abs.read_text(encoding = _ENCODING) if index_abs.is_file() else None

    # index already current — nothing to write
    if existing == rendered:
      return False
    index_abs.parent.mkdir(parents = True, exist_ok = True)
    TextFile(path = index_abs).write(rendered)
    return True

  def _read_preserved_tail(self) -> str:
    """
    Return the existing index content from its first operator `##` heading onward.

    Returns:
      The preserved tail text, or an empty string when the index does not
      exist or carries no `##` section other than the engine's own lists.
    """
    index_abs = self._cfg.repo / self.index_rel()

    # guard: no index yet — nothing to preserve
    if not index_abs.is_file():
      return ""
    lines = index_abs.read_text(encoding = _ENCODING).splitlines()
    start = self._find_tail_start(lines)

    # everything from the operator's first heading onward, or nothing when the index has no such heading
    return "\n".join(lines[start:]) + "\n" if start < len(lines) else ""

  @classmethod
  def _find_tail_start(cls, lines: list[str]) -> int:
    """
    Find where the operator's preserved tail begins in the index.

    Args:
      lines: The index content, line by line.

    Returns:
      The position of the first section heading that is not one of the engine's own lists, or the number of
      lines when the index carries no such heading.
    """
    for idx, line in enumerate(lines):
      # not a section heading, or one of the engine's own lists — keep looking
      if not line.startswith(cls._SECTION_PREFIX) or line.strip() in _ENGINE_HEADINGS:
        continue
      return idx
    return len(lines)


# ────────────────────────────────────────────────────────────────────────────
class DomainLandingError(Exception):
  """
  A returned domain document the landing refuses to write.
  """


# ────────────────────────────────────────────────────────────────────────────
class DomainLanding:
  """
  The one route a domain-spec writer's document takes into the repository.

  Places a returned document at the path its dispatch named — a block doc or a folder note —
  stamped with the generation mark built on the dispatched digest, the configured explainer line
  under the title heading, and the discrepancy and unfinished tags that follow the document's own
  `## Discrepancies` and `## Unfinished` sections. The bullet of a contract citation the dispatch
  attributed nothing to is removed from the document before it lands. It never refreshes the index
  and never commits — the caller owns both.

  Guarantees:
    - Writes only a doc inside a group folder of the configured output tree, never the
      index, and never an empty document; a refused landing writes nothing.
    - The landed doc's `domain_hash` is never the writer's value: a folder note carries the payload's digest
      for its path, and a block doc carries the mark `DomainPlanner.compute_doc_mark` gives that digest and
      the landed text.
    - The explainer line under the title heading is always the configured one for the doc's kind.
    - The landed doc carries the `domains/discrepancy` tag exactly when its body has a
      `## Discrepancies` section, and the `domains/unfinished` tag exactly when its body has an
      `## Unfinished` section; every other tag is kept as the writer returned it.
    - A returned document that cannot be stamped (no `domain_hash` key in a leading frontmatter
      block, no title heading, or no digest in the payload for its path) is refused, and
      nothing is written.
  """

  # Decision: deterministic code lands and commits the writer's document, not the writer agent
  # itself — an agent that skips its final step leaves an uncommitted file, and the runtime's
  # dirty-tree check then halts every queued job until an operator steps in.

  # Contract:
  # A landing writes ONLY a doc inside a group folder of the configured output tree — never
  # the index, never a path a parent hop carries outside the tree, never an empty document. A
  # refused landing writes nothing at all.

  # Contract:
  # A landed doc's `domain_hash` is NEVER the value the writer put in the document: a folder note carries
  # the digest the writer payload names for its path, and a block doc carries the mark that
  # `DomainPlanner.compute_doc_mark` gives that digest and the text that lands. A landed doc always
  # carries, directly under its title heading, the configured explainer line for the doc's kind.

  # Contract:
  # A landed doc carries the `domains/discrepancy` tag exactly when its body has a
  # `## Discrepancies` section, and the `domains/unfinished` tag exactly when its body has an
  # `## Unfinished` section, whatever tags the writer returned; every other tag is kept.

  # Contract:
  # A returned document that cannot be stamped is refused and nothing is written: one with no
  # `domain_hash` key in a leading frontmatter block, one with no title heading, or one at a
  # path the payload names no digest for.

  def __init__(self, *, cfg: DomainConfig) -> None:
    """
    Initialise the landing for one configuration.

    Args:
      cfg: The repo's domain configuration.
    """
    # the config carries the repo root and the output tree every landing is bounded by
    self._cfg = cfg
    self._layout = DomainLayout(output = cfg.output)

  def save_doc(self, doc_rel: str, body: str, *, payload: dict) -> str:
    """
    Write one returned document at its doc path, without stale discrepancies and with its stamps applied.

    A discrepancy bullet that quotes no claim, or quotes a claim the document's current domain comment
    does not make, is removed before the `domains/discrepancy` tag is decided. Only a path the payload
    has a `docs` entry for is judged this way, so a folder note lands with its discrepancies untouched.
    The generation mark and the explainer line are stamped over whatever the writer put in their place.
    A block doc's mark also covers the files its landed discrepancies name.

    Guarantees:
      - A landed doc never carries a discrepancy bullet whose quoted claim its current domain comment does
        not make.
      - Only a path the payload has a `docs` entry for is judged; any other path lands with its
        discrepancies as returned.

    Args:
      doc_rel: Repo-relative doc path the dispatch named.
      body: The document text the writer returned.
      payload: The writer payload the dispatch carried.

    Returns:
      The normalised repo-relative POSIX doc path written.

    Raises:
      DomainLandingError: When the path, once normalised, is not a group doc inside the output
        tree, the payload names no digest for it, or the document is empty, carries no
        `domain_hash` frontmatter key, or has no title heading.
    """

    # Contract:
    # A landed doc never carries a discrepancy bullet whose quoted claim its current domain comment
    # does not make, so correcting the comment clears the discrepancy on the next regeneration. Only a
    # path the payload has a `docs` entry for is judged; any other path lands with its discrepancies as
    # returned.

    # Domain(wiki.domains):
    # # A returned domain document is stamped, not trusted
    # A generated document is judged stale by comparing the generation mark stored in its frontmatter
    # with the mark that its text and the code give it now. The mark starts with the digest of the code
    # knowledge the document describes, which the engine computes when it plans the document and which
    # travels with the writer's assignment. A block document whose discrepancies name files carries a
    # second digest, of those files, which the engine computes as the document lands, from the
    # discrepancies that actually landed. The mark is therefore always the engine's own, never one the
    # writer wrote. The writer is a language model: a digest it copies or recomputes wrongly would
    # make the document look out of date forever, and it would be regenerated on every pass. The short
    # fixed line under the title that tells a reader what kind of document this is (a block document or
    # a group's folder note) is likewise fixed wording in the configured language, so it is stamped
    # rather than authored, and whatever the writer put in its place is replaced. A return that cannot carry
    # the stamps is refused whole and nothing is written: one with no digest field in its leading
    # frontmatter, one with no title to put the line under, or one for a path whose assignment named no
    # digest. The document on disk then stays as it was, with the mark it had.

    # refuse a return that cannot land or be stamped before anything is written
    rel = self.validate_doc(doc_rel, body, payload = payload)

    # a discrepancy is landed only while the comment it disputes still says what it quotes; a file the
    # payload attributes no block to, the folder note, is not judged
    if (blocks := self._find_doc_blocks(payload, rel)) is not None:
      body = self.strip_stale_discrepancies(body, blocks)

    # the stamps: the payload's digest, joined on a block doc by the files its landed discrepancies name, and the
    # configured explainer line replace the writer's own
    # limit: a named file edited while the writer worked is taken as read; the weekly full pass rewrites the doc
    digest = self._read_digest(payload, doc_rel)
    if blocks is not None:
      digest = DomainPlanner.compute_doc_mark(self._cfg, digest, body)
    stamped = self._stamp_explainer(DomainPlanner.stamp_hash(body, digest), rel)
    stamped = DomainPlanner.stamp_unfinished_tag(DomainPlanner.stamp_discrepancy_tag(stamped))

    # the whole document replaces whatever the previous generation left
    target = self._cfg.repo / rel
    target.parent.mkdir(parents = True, exist_ok = True)
    TextFile(path = target).write(stamped)
    return rel

  def validate_doc(self, doc_rel: str, body: str, *, payload: dict) -> str:
    """
    Check that one returned document may land and be stamped, without writing it.

    Args:
      doc_rel: Repo-relative doc path the dispatch named.
      body: The document text the writer returned.
      payload: The writer payload the dispatch carried.

    Returns:
      The normalised repo-relative POSIX doc path the document would land at.

    Raises:
      DomainLandingError: When the path, once normalised, is not a group doc inside the output
        tree, the payload names no digest for it, or the document is empty, carries no
        `domain_hash` frontmatter key, or has no title heading.
    """

    # Domain(wiki.domains):
    # # Where a returned domain document may land
    # A generated document is returned by its writer, never placed by it, and the landing decides
    # whether it may be placed at all. It lands only inside a group's own folder in the generated tree:
    # the index is the engine's, and any path reaching outside the tree — directly or through a parent
    # hop — names something the generated tree does not own. An empty return is no document,
    # so nothing is landed and the document on disk stays as it was.

    # the resolved target with every `.` segment, parent hop, or absolute form collapsed, and its
    # normalised repo-relative spelling — the one every check below judges
    target = (self._cfg.repo / doc_rel).resolve()
    rel = target.relative_to(self._cfg.repo).as_posix() if target.is_relative_to(self._cfg.repo) else None

    # what the normalised path is inside the tree, when it is inside the repo at all
    ref = self._layout.classify(rel) if rel is not None else None

    # guard: refuse a path resolving outside the repo or the generated tree, the index file under any
    # spelling, and any path that is not a markdown doc inside a group folder
    if (
      rel is None
      or not target.is_relative_to((self._cfg.repo / self._cfg.output).resolve())
      or ref is None
      or not ref.group
    ):
      raise DomainLandingError(f"doc_path {doc_rel!r} is not a group doc under {self._cfg.output}/")

    # guard: an empty return is no document
    if not body.strip():
      raise DomainLandingError(f"returned document for {doc_rel!r} is empty")

    # the returned document line by line, endings kept
    lines = body.splitlines(keepends = True)

    # guard: a return without the key in a leading frontmatter block has no place for the digest
    if DomainPlanner.locate_hash_line(lines) is None:
      raise DomainLandingError(f"returned document for {doc_rel!r} carries no {FM_DOMAIN_HASH} frontmatter key")

    # guard: a return without a title heading has no place for the explainer line
    if self._locate_title(lines) is None:
      raise DomainLandingError(f"returned document for {doc_rel!r} has no title heading")

    # the digest must be one the payload names, so a return never lands unstamped
    self._read_digest(payload, doc_rel)
    return rel

  @staticmethod
  def _read_digest(payload: dict, doc_rel: str) -> str:
    """
    Read the digest a writer payload carries for one doc path.

    Args:
      payload: The writer payload the dispatch carried.
      doc_rel: Repo-relative doc path the dispatch named.

    Returns:
      The group digest for the folder note path, or the matching doc entry's digest.

    Raises:
      DomainLandingError: When the payload names no digest for the path.
    """
    docs = payload.get(GROUP_DOCS)

    # every path the payload names, mapped to its digest: the folder note's, then each doc's
    digests = { str(payload.get(GROUP_FOLDER_NOTE, "")): payload.get(GROUP_HASH) }
    if isinstance(docs, list):
      digests.update({
        str(doc.get(GROUP_DOC, "")): doc.get(GROUP_HASH)
        for doc in docs
        if isinstance(doc, dict)
      })
    digest = digests.get(doc_rel)

    # guard: a path the payload carries no digest for cannot be stamped
    if not isinstance(digest, str) or not digest:
      raise DomainLandingError(f"payload names no {GROUP_HASH} for {doc_rel!r}")
    return digest

  @staticmethod
  def _locate_title(lines: list[str]) -> int | None:
    """
    Find the title heading of a returned document, below its frontmatter.

    Args:
      lines: The document's lines, line endings kept.

    Returns:
      The index of the first `# ` line after the frontmatter block; `None` when there is none.
    """
    start = 0

    # a leading frontmatter block is skipped up to its closing fence
    if lines and lines[0].strip() == _FENCE:
      start = next((idx + 1 for idx in range(1, len(lines)) if lines[idx].strip() == _FENCE), len(lines))
    return next((idx for idx in range(start, len(lines)) if lines[idx].startswith(_TITLE_PREFIX)), None)

  def _stamp_explainer(self, body: str, rel: str) -> str:
    """
    Put the configured explainer line for a doc's kind directly under its title heading.

    Args:
      body: The document text, with a title heading.
      rel: The normalised repo-relative doc path.

    Returns:
      The text with the line under the title replaced when it is a whole-line italic, and
      the explainer inserted under the title otherwise.
    """
    ref = self._layout.classify(rel)
    surface = _explainers.SURFACE_DOMAIN_FOLDER if ref is not None and ref.kind == KIND_FOLDER_NOTE \
      else _explainers.SURFACE_DOMAIN_DOC
    explainer = _explainers.explainer_line(surface, self._cfg.language_code) + "\n"
    lines = body.splitlines(keepends = True)
    title = self._locate_title(lines)

    # guard: no title heading — validation refuses such a return before it gets here
    if title is None:
      return body

    # a writer's italic line under the title is replaced; anything else stays and the line goes above it
    under = title + 1
    if under < len(lines) and _ITALIC_LINE_RE.match(lines[under]):
      lines[under] = explainer
    else:
      lines.insert(under, explainer)
    return "".join(lines)

  @staticmethod
  def _find_doc_blocks(payload: dict, doc_rel: str) -> list[dict] | None:
    """
    Find the blocks a writer payload attributes to one doc path.

    Args:
      payload: The writer payload the dispatch carried.
      doc_rel: Normalised repo-relative doc path.

    Returns:
      The block dicts of the payload's doc entry for that path; `None` when the payload has no entry for it.
    """
    docs = payload.get(GROUP_DOCS)

    # guard: a payload without a doc list has no entry for any path
    if not isinstance(docs, list):
      return None

    # the doc entry whose path is the landed one carries the blocks
    for doc in docs:
      if isinstance(doc, dict) and doc.get(GROUP_DOC) == doc_rel:
        return [ blk for blk in doc.get(GROUP_BLOCKS) or [] if isinstance(blk, dict) ]
    return None

  @staticmethod
  def _normalise_claim(text: str) -> str:
    """
    Bring comment text or a quoted claim to the form the two are compared in.

    Args:
      text: Comment lines joined by newlines, or one quoted claim.

    Returns:
      The text without comment marks and backticks, its lines joined and its whitespace runs collapsed.
    """
    # a quote is written as prose, so the comment's markup and line wrapping must not decide whether it matches
    joined = " ".join(_COMMENT_MARKS_RE.sub("", line) for line in text.splitlines())
    return " ".join(joined.replace("`", "").split())

  @staticmethod
  def strip_stale_discrepancies(body: str, blocks: list[dict]) -> str:
    """
    Remove the discrepancy bullets that quote no claim or a claim the current comment does not make.

    A quote is a span in `«…»`, `“…”` or `"…"`, and the claim is the first quote of a bullet: only it must
    occur in the comment text of the document's domain blocks, and later quotes are never checked.
    Matching ignores comment `#` marks, line breaks, whitespace runs and backticks, and is case-significant.

    Guarantees:
      - Only the discrepancy bullets that quote no claim, or whose first quote is a claim the attributed
        comments do not make, are removed, each with its continuation lines; a section left without a
        bullet loses its heading too, and every other byte of the document is returned unchanged, but for the
        blank line before an emptied section that ended the document.
      - Never raises: a document without the section, a bullet that quotes nothing, or attributed blocks
        that carry no text are handled without an error, and the document still lands.

    Args:
      body: The document text the writer returned.
      blocks: The block dicts the dispatch attributed to the document.

    Returns:
      `body` without those bullets, each taken with its continuation lines, and without the whole
      discrepancies section when no bullet is left in it. Every other byte is unchanged.
    """

    # Contract:
    # Only the bullets of a document's discrepancies section that quote no claim, or whose first quote is a
    # claim the comment text of the attributed domain blocks does not make, are removed, each together with its
    # continuation lines; a section left with no bullet is removed whole, heading included, and every
    # other byte of the document is returned unchanged, but for the blank line before an emptied
    # section that ended the document.

    # Contract:
    # Never raises: a document without the section, a bullet that quotes nothing, or attributed blocks
    # that carry no text are handled without an error, and the document still lands.

    # Domain(wiki.domains):
    # # A discrepancy lives only as long as the claim it quotes
    # A discrepancy is a place where the comment in the code says one thing and the code does another.
    # Each one opens by quoting, word for word, the claim it disputes, as the comment stands now; what
    # follows it, a translation or a quoted term of the code's behaviour, is not the claim. Correcting
    # the comment is how a discrepancy is resolved, so a document must not go on listing one whose
    # quoted claim the comment no longer makes: it would still carry the discrepancy tag and still
    # stand in the index of discrepancies although comment and code agree. When a document lands, a
    # discrepancy that quotes nothing, or opens with words the current comment does not contain, is
    # dropped, and a document left with no discrepancy loses the section and the tag. Whether the
    # code truly contradicts the claim stays the writer's judgement; only the quote is checked. The
    # writer never reads the previous version of the document and derives every section anew, so
    # the check is the safety net for a writer that quotes from memory or from stale material.

    # the bullets whose quoted claim the comment no longer makes leave with their continuation lines
    return DomainPlanner.drop_section_lines(
      body, DISCREPANCIES_HEADING, set(DomainLanding.list_stale_discrepancies(body, blocks)),
    )

  @staticmethod
  def list_stale_discrepancies(body: str, blocks: list[dict]) -> list[str]:
    """
    Name the discrepancy bullets that quote no claim or a claim the current comment does not make.

    A document that is published and one that is landing are judged by the same quote rule, so both
    name the same bullets.

    Guarantees:
      - The names are exactly the bullets `strip_stale_discrepancies` removes from the same document, each
        as the verbatim first line of its bullet, so a landing and a repair of a published doc always judge
        a discrepancy alike.

    Args:
      body: The document text.
      blocks: The block dicts attributed to the document.

    Returns:
      The first line of every such bullet, in document order; empty when the document has no discrepancies
      section.
    """

    # Contract:
    # The names are exactly the bullets that `strip_stale_discrepancies` removes from the same document,
    # each as the verbatim first line of its bullet, so a landing and a repair of a published doc
    # always judge a discrepancy alike.

    # the document's lines and where its discrepancies section starts
    lines = body.splitlines()
    start = next((idx for idx, line in enumerate(lines) if line.rstrip() == DISCREPANCIES_HEADING), None)

    # guard: a document without the section has nothing to judge
    if start is None:
      return []

    # the section runs to the next heading; the comments it is judged against are compared normalised
    end = next((idx for idx in range(start + 1, len(lines)) if _HEADING_RE.match(lines[idx])), len(lines))
    comment = " \n ".join(DomainLanding._normalise_claim(str(blk.get(BLOCK_TEXT) or "")) for blk in blocks)

    # a bullet is its `- ` line plus the indented lines it wraps onto; any other line ends it, and a blank
    # line appended after the section flushes the last one. A dead bullet is named by its first line, the
    # form the section dropper matches on, and it is dead when its first quote is missing or not in the comment
    dead: list[str] = []
    bullet: list[str] = []
    for line in [ *lines[start + 1:end], "" ]:
      if line.startswith("- ") or not (line[:1].isspace() and line.strip()):
        if bullet:
          claim = _CLAIM_QUOTE_RE.search(" ".join(bullet))
          quoted = claim.group(claim.lastindex or 0) if claim is not None else None
          if not quoted or DomainLanding._normalise_claim(quoted) not in comment:
            dead.append(bullet[0])
        bullet = [ line ] if line.startswith("- ") else []
      elif bullet:
        bullet.append(line)
    return dead

  @staticmethod
  def strip_contracts(body: str, contracts: list[dict]) -> str:
    """
    Remove from a returned document every contracts bullet that cites a file no attributed contract lives in.

    Guarantees:
      - Only the `## Contracts` bullets whose cited file carries none of the attributed contracts are
        removed, each with its indented continuation lines; a section left without a bullet loses its
        heading too, and every other byte of the document is returned unchanged.
      - The bullet citing a file the dispatch attributed nothing to is removed and the document still lands.

    Args:
      body: The document text the writer returned.
      contracts: The contract block dicts the dispatch attributed to the document.

    Returns:
      `body` without those bullets, each with its continuation lines; without the whole contracts
      section when no bullet is left in it.
    """

    # Contract:
    # Only the bullets of a document's `## Contracts` section whose cited file carries none of the
    # attributed contracts are removed, each together with its indented continuation lines; a section
    # left with no bullet is removed whole, heading included, and every other byte of the document is
    # returned unchanged.

    # Contract:
    # A citation of a file the dispatch attributed nothing to never raises; the bullet is removed
    # and the document still lands.

    # Domain(wiki.domains):
    # # A document cites guarantees only from files that carry attributed guarantees
    # The guarantees a domain document lists are meant to be the ones the engine attributed to its
    # block, but the landing checks this by file, not guarantee by guarantee: every file a cited
    # guarantee lives in must also hold at least one guarantee attributed to the document. A cited
    # guarantee from such a file stays even when that particular guarantee was not attributed. The
    # check stops at the file because staleness is judged the same way, matching cited guarantees back
    # to the code by file; a cited file with no attributed guarantee would leave the document looking
    # out of date on every pass and rewritten forever, so such a citation is deleted before the
    # document lands, together with the rest of its entry. A section left with no entry goes whole.
    # The rest of the writer's return lands as written.

    # the bullets citing a file none of the attributed contracts lives in
    allowed = { contract.get(BLOCK_PATH) for contract in contracts }
    dead = { bullet for bullet, path, _symbol in DomainPlanner.parse_contract_bullets(body) if path not in allowed }
    return DomainPlanner.drop_section_lines(body, _CONTRACTS_HEADING, dead)


# ────────────────────────────────────────────────────────────────────────────
class DomainForceError(Exception):
  """
  A forced target that names no document and no group with blocks in the code, or that belongs to another group
  than the one the plan was asked for.
  """


# ────────────────────────────────────────────────────────────────────────────
class DomainPlanner:
  """
  Full-detect planner over the repo's `Domain(…)` blocks and generated docs.

  Represents the work a caller must act on: which groups changed, which generated
  docs the tree should no longer carry, and which groups are undocumented.

  Guarantees:
    - Plans identically for the same checkout, because the detect baseline is the
      `domain_hash` already stored in each generated doc, not external state.
  """

  # Contract:
  # The staleness baseline is the `domain_hash` stored in each generated doc, so
  # planning the same checkout twice MUST produce the same plan; no state outside
  # the checkout is ever consulted.

  def __init__(self, *, repo: Path) -> None:
    """
    Initialise the planner for one repository.

    Args:
      repo: Absolute repository root.
    """
    # config may be absent — `is_configured` reports it, `plan` requires it
    self._repo = Path(repo).resolve()
    self._cfg = DomainConfig.load(self._repo)

  @property
  def is_configured(self) -> bool:
    """
    Whether the settings carry a usable `wiki.domains` section.
    """
    return self._cfg is not None

  @property
  def cfg(self) -> DomainConfig:
    """
    The loaded `wiki.domains` configuration.

    Raises:
      RuntimeError: When `wiki.domains` is not configured.
    """
    # guard: callers must check `is_configured` first
    if self._cfg is None:
      raise RuntimeError(_MSG_UNCONFIGURED)
    return self._cfg

  @staticmethod
  def compute_group_hash(blocks: list[dict], contracts: list[dict] | None = None) -> str:
    """
    Compute the content hash of one group's blocks and attributed contracts.

    Guarantees:
      - The hash covers the text of the group's blocks, the symbol and text of each
        attributed contract, and the code that owns each of them. Edits to code outside
        those owners never change it. In a file its language plugin can parse, reformatting,
        comments outside the blocks, docstrings and line positions of the owning code
        never change it, with one exception: a note of unfinished code standing in the
        code a block describes changes it when added, removed or reworded, though never
        by its line position, and a block with no such note keeps the digest it had
        before. A file the plugin cannot parse is compared whole.
      - Moving a contract's file without touching its text or its enclosing symbol
        never changes the hash; moving it to another symbol does.

    Args:
      blocks: The group's `Domain(…)` block dicts, already sorted by `(path, line)`.
      contracts: The group's attributed `Contract:` block dicts, already sorted
        by `(path, line)`; omit, or pass an empty list, for a group with none.

    Returns:
      Hex sha256 digest of the canonical group text.
    """

    # Contract:
    # The digest covers the text of the group's blocks, the symbol and text of each
    # attributed contract, and the code that owns each of those blocks and contracts.
    # Edits to code outside those owners never change it. In a file its language
    # plugin can parse, reformatting, comments outside the blocks, docstrings and line positions
    # of the owning code never change it, with one exception: a note of unfinished code
    # standing in the code a block describes changes it when added, removed or reworded,
    # though never by its line position, and a block with no such note keeps the digest
    # it had before. A file the plugin cannot parse is compared whole.

    # Contract:
    # A contract's file path is NEVER part of the digest: moving the file that
    # carries a contract, with its text and enclosing symbol unchanged, MUST
    # reproduce the digest the group had before the move.

    # Domain(wiki.domains):
    # # What counts as a change to a group's knowledge
    # A group's knowledge counts as changed only when what stands behind its published documents
    # actually moved. The measure is a digest over two things: the group's own prose, and the code that
    # prose is about.
    # The prose is every block of the group in file-and-line order, followed by each guarantee
    # attributed to the group together with the symbol it is anchored to. The code is the code owning
    # each block and each attributed guarantee, so a document goes stale when the described code is
    # edited, not only when its comment is.
    # The code is compared by its structure, never by its text. Formatting, comments, docstrings and
    # line positions never count as a change, and neither does moving a whole file to another place
    # in the tree: a file move is a filing change, not a knowledge change, and the anchor the
    # published document prints is repaired in place instead. One comment does count: a note of
    # unfinished code standing in the code a block describes changes the digest when it is added,
    # removed or reworded, though never by its line position, and a block with no such note is measured
    # exactly as before. A file that cannot be read as code is
    # compared whole. Moving a guarantee to another symbol does change the digest, because the
    # guarantee then governs a different piece of code.
    # This digest is the knowledge part of the generation mark a document keeps. The mark of a block
    # document whose discrepancies name files also covers the whole text of those files, where comments,
    # docstrings and formatting do count. The mark of the last generation is kept inside the document
    # itself, so deciding what is stale needs no record outside the checkout.

    # each block's text followed by the digest of the code that owns it — the whole digest input when no
    # contract is attributed
    canonical = "\n\n".join(DomainPlanner._append_owner_digest(blk[BLOCK_TEXT], blk) for blk in blocks)

    # no contracts to fold in — `canonical` above is already the full digest input
    if not contracts:
      return hashlib.sha256(canonical.encode(_ENCODING)).hexdigest()

    # Decision: a contract's enclosing symbol is hashed alongside its guarantee text, but its
    # file path is not — a whole-tree move (`claude/` → `plugins/claude/`) once marked 55 of 57
    # docs stale and queued an LLM rewrite for each although no wording moved; the path-only
    # part of the anchor is repaired mechanically by `plan()` / `restamp()` instead.

    # each contract's symbol and text, canonicalised the same way as the blocks text above
    contract_text = "\n\n".join(
      DomainPlanner._append_owner_digest(f"{contract.get(BLOCK_SYMBOL) or ''}\n{contract[BLOCK_TEXT]}", contract)
      for contract in contracts
    )
    return hashlib.sha256(f"{canonical}\x00{contract_text}".encode(_ENCODING)).hexdigest()

  @staticmethod
  def _append_owner_digest(text: str, block: dict) -> str:
    """
    Join a block's canonical text with the digest of the code that owns it.

    Args:
      text: The block's canonical text.
      block: The block dict, carrying `owner_digest` when the scanner resolved one.

    Returns:
      `text` followed by the owner digest, or `text` alone for a block without one; the notes of
      unfinished code follow either form when the block carries any.
    """
    owner = block.get(BLOCK_OWNER)
    joined = f"{text}\x01{owner}" if owner else text

    # the notes of unfinished code join only when there are any, so a block without them keeps its digest; they
    # join sorted by their text, so moving a note inside the code never changes the result
    notes = sorted(marker[BLOCK_TEXT] for marker in block.get(BLOCK_MARKERS) or [])
    return joined + "".join(f"\x02{note}" for note in notes)

  @staticmethod
  def list_cited_files(text: str) -> list[str]:
    """
    List the files the anchors of a doc's `## Discrepancies` section name.

    Args:
      text: Full text of the generated doc.

    Returns:
      Distinct normalised POSIX paths in sorted order; empty when the doc has no such section or no anchor in it.
    """
    lines = text.splitlines()
    start = next((idx for idx, line in enumerate(lines) if line.rstrip() == DISCREPANCIES_HEADING), None)

    # guard: a document without the section names no file
    if start is None:
      return []

    # the section is read as one text, so an anchor that wraps onto a continuation line is still whole
    end = next((idx for idx in range(start + 1, len(lines)) if _HEADING_RE.match(lines[idx])), len(lines))
    section = "\n".join(lines[start + 1:end])
    return sorted({
      posixpath.normpath(path.strip())
      for anchor in _CITED_ANCHOR_RE.findall(section)
      for path in _CITED_PATH_RE.findall(anchor)
    })

  @staticmethod
  def compute_doc_mark(cfg: DomainConfig, digest: str, text: str) -> str:
    """
    Compute the generation mark at which a block doc of this text counts as current.

    Guarantees:
      - The mark begins with the given digest, and is that digest alone exactly when the discrepancies name no
        file.
      - Any edit to the content of a named file, comments and docstrings included, changes the mark; its
        line-ending style does not.
      - A named path that cannot be read never raises; its content, like that of a path outside the repo or in
        the generated tree, never counts.

    Notes:
      - Reads the files the doc's discrepancies name from disk.

    Args:
      cfg: The repo's domain configuration.
      digest: Digest of the blocks and contracts the doc describes.
      text: Full text of the doc.

    Returns:
      `digest` itself when the doc's discrepancies name no file; otherwise `digest` joined with a digest of the
      content of every file they name.
    """

    # Contract:
    # The mark begins with `digest`, and is `digest` alone exactly when the discrepancies name no file.
    # Otherwise any edit to the content of a named file, comments and docstrings included, changes the mark,
    # while its line-ending style does not. A named path that cannot be read never raises; its content, like
    # that of a path outside the repo or in the generated tree, never counts, so a doc that names a generated
    # doc still settles.

    # every named file with its content, or with nothing for one that cannot be read
    cited = [
      f"{rel}\x00{DomainPlanner._digest_cited_file(cfg, rel)}" for rel in DomainPlanner.list_cited_files(text)
    ]

    # guard: no named file — the knowledge digest is the whole mark
    if not cited:
      return digest
    return f"{digest}{_MARK_SEP}{hashlib.sha256(_NEWLINE.join(cited).encode(_ENCODING)).hexdigest()}"

  @staticmethod
  def _digest_cited_file(cfg: DomainConfig, rel: str) -> str:
    """
    Compute the digest of one file a discrepancy names.

    Notes:
      - Reads the named file from disk.

    Args:
      cfg: The repo's domain configuration.
      rel: Path of the file as the anchor names it.

    Returns:
      Hex digest of the file's content with line endings unified; empty for a path that is not a readable file of
      the repo or lies in the generated tree.
    """
    # an anchor is a language model's text: it may name anything, and a path no file system accepts is no file
    try:
      path = (cfg.repo / rel).resolve()

      # guard: only the repo's own sources count; a doc naming a generated doc would never settle
      if not path.is_relative_to(cfg.repo) or path.is_relative_to((cfg.repo / cfg.output).resolve()):
        return ""
      return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    except ( OSError, ValueError ):
      return ""

  def _is_doc_current(self, doc_rel: str, digest: str) -> bool:
    """
    Tell whether a block doc on disk still carries the generation mark its text and the code give it now.

    Notes:
      - Reads the doc and possibly the files its discrepancies name from disk.

    Args:
      doc_rel: Repo-relative path of the block doc.
      digest: Current digest of the doc's blocks and contracts.

    Returns:
      True when the stored mark matches; False otherwise, a missing doc or one without a mark included.
    """
    doc_abs = self.cfg.repo / doc_rel
    stored = self.read_stored_hash(doc_abs)

    # guard: another digest settles it without reading the files the doc names
    if stored is None or stored.partition(_MARK_SEP)[0] != digest:
      return False
    return stored == self.compute_doc_mark(self.cfg, digest, _read_doc_text(doc_abs) or "")

  def _carry_mark(self, before: str, after: str) -> str:
    """
    Keep a mechanically edited doc as current as it was before the edit.

    Notes:
      - Reads the files the doc's discrepancies name from disk and writes nothing.

    Args:
      before: The doc text before the edit.
      after: The doc text after the edit.

    Returns:
      `after`, with its mark brought in line with the files its discrepancies name now; `after` itself when the
      mark did not match the files the doc named before the edit, or needs no change.
    """
    stored = str(self.parse_frontmatter(before).get(FM_DOMAIN_HASH) or "")
    digest = stored.partition(_MARK_SEP)[0]
    mark = self.compute_doc_mark(self.cfg, digest, after)

    # a mark that no longer matched the named files is left as it stands, and so is one that needs no change
    if mark == stored or stored != self.compute_doc_mark(self.cfg, digest, before):
      return after
    return self.stamp_hash(after, mark)

  def find_cited_files(self) -> set[str]:
    """
    Collect every file the discrepancies of the generated docs name.

    Guarantees:
      - Every file that any doc under the output tree names in its discrepancies is listed, as a normalised
        POSIX path, so a changed path can be matched against the result as it stands.

    Notes:
      - Reads every generated doc under the output tree from disk.

    Returns:
      Repo-relative POSIX paths as the anchors name them, normalised; empty when there is no output tree.
    """

    # Contract:
    # Every file any doc under the output tree names in its discrepancies is listed, as a normalised POSIX
    # path, so a caller may dismiss a changed repo-relative path outside the result as one no doc names.

    # gather the named files over every generated doc
    return {
      rel
      for base, _dirs, files in os.walk(str(self.cfg.repo / self.cfg.output))
      for fname in files
      if fname.endswith(_MD_EXT)
      for rel in self.list_cited_files(_read_doc_text(Path(base) / fname) or "")
    }

  def _find_forced_docs(self,
                        survey: _Survey,
                        force: str | None,
                        *,
                        is_force_all: bool) -> tuple[set[str], str | None]:
    """
    Resolve a forced run's target to the docs it rewrites.

    Args:
      survey: The scanned code and dictionary, folded into documents.
      force: Doc path or group key to force; `None` for no single target.
      is_force_all: Whether every doc of the tree is forced.

    Returns:
      Repo-relative paths of the forced docs and folder notes, and the group a single target belongs to (`None`
      without a single target).

    Raises:
      DomainForceError: When the target names no document and no group with blocks in the code.
    """
    # every group's own paths: its folder note first, then its block docs; a held group may have no readable
    # block, and is a valid target all the same
    held = survey.compute_held_groups()
    paths = {
      key: [ survey.layout.folder_note_rel(key), *( doc[GROUP_DOC] for doc in survey.folded.get(key) or [] ) ]
      for key in sorted({ *survey.folded, *held })
    }

    # the whole tree, or nothing forced at all
    if force is None:
      return ({ rel for rels in paths.values() for rel in rels } if is_force_all else set()), None

    # a group key forces everything the group holds
    if force in paths:
      return set(paths[force]), force

    # anything else is a path, taken relative to the repo root in whatever spelling it came
    target = Path(force)
    rel = posixpath.normpath(target.as_posix())
    if target.is_absolute() and target.resolve().is_relative_to(self.cfg.repo):
      rel = target.resolve().relative_to(self.cfg.repo).as_posix()
    owner = next((key for key, rels in paths.items() if rel in rels), None)

    # a doc whose block sits in the unreadable file is known only by its place in its held group's folder
    ref = survey.layout.classify(rel)
    if owner is None and ref is not None and ref.group in held and (self.cfg.repo / rel).is_file():
      owner = ref.group

    # guard: nothing in the tree answers to the target
    if owner is None:
      raise DomainForceError(f"{force!r} names no document or group with blocks in the code")
    return { rel }, owner

  def plan(self,
           group: str | None = None,
           *,
           force: str | None = None,
           is_force_all: bool = False,
           is_full: bool = False) -> dict:
    """
    Compute the full domain-spec plan for the repo, or for one group of it.

    Guarantees:
      - The returned plan is JSON-serialisable as it stands.
      - A group filter narrows only the work lists (changed groups, anchor and link fixes,
        contract and discrepancy drops, orphans); the catalog, the unknown and untitled reports, and
        the index state always cover the whole tree. A forced target given without a group narrows them
        the same way, to the group it belongs to.
      - A block doc counts as current only while its stored `domain_hash` equals what `compute_doc_mark` gives
        the present digest of its blocks and contracts and the doc's text; a folder note, only while it equals
        the bare group digest. A full pass also lists a current doc that still lists a live discrepancy.
      - Forcing changes only what is listed: a forced doc is listed even when current, a held-back group stays
        held back, and planning writes no stored `domain_hash`.
      - A forced target that names no doc and no group with blocks in the code, or that belongs to another group
        than the one given, raises `DomainForceError` instead of yielding a plan. A held-back group counts as
        one with blocks, so forcing it is accepted and reported as held.
      - While the scan met a code file it could not read, no doc is reported for removal over blocks the scan did
        not find, no link is reported as dead (`link_fixes` is empty) because the docs of that file's blocks are
        missing from what the scan accounts for, and the unreadable file is named on stderr.
      - A group with blocks in a code file the scan could not read is held back: no stale doc, anchor fix,
        contract drop, discrepancy drop or folder-note rewrite is planned for it, and it is named under
        `held_groups`, a key present only then; a file nothing can be known about (it could not be opened at
        all, or its bytes are not line text) holds back every group.
      - A group dictionary that is absent or cannot be read raises `DomainDictionaryError`, and a code listing git
        cannot produce raises `DomainScanError`, instead of yielding a plan, so neither is planned as the
        retirement of every doc; a dictionary that lists no group is still a valid plan.

    Args:
      group: Group key to restrict the work lists to; `None` plans every group.
      force: Doc path or group key to rewrite even when current; without `group` it also restricts the work lists
        to the group it belongs to, and with `group` it must belong to that group.
      is_force_all: Whether every doc and folder note is rewritten even when current.
      is_full: Whether a current doc that still lists a discrepancy is rewritten too.

    Returns:
      Plan dict with `changed_groups` (each: group, hash, gloss, files,
      folder_note_path, existing_tags, docs, stale_docs, tag_axes,
      tag_dictionary — `docs` lists every document of the group with its
      heading, slug, doc_path, hash, blocks, contracts and existing_tags;
      `stale_docs` names the slugs whose document must be rewritten),
      `anchor_fixes` (`{doc, old, new}` per stale contract anchor a current doc
      prints), `link_fixes` (`{doc, line}` per `## Related` line whose target
      no longer exists; empty while the scan met a code file it could not read),
      `contract_drops` (`{doc, line}` per `## Contracts` bullet of an existing
      doc citing a guarantee no attributed contract accounts for; such a citation never makes a doc
      stale), `discrepancy_drops` (`{doc, line}` per `## Discrepancies` bullet of an existing current
      block doc whose quoted claim its current comment does not make, or that quotes none; never a folder
      note, and a doc to be rewritten only when `is_full` rewrites it over the discrepancies that survive
      those drops), `orphaned_docs` with `orphan_reasons`, `unlisted_docs`
      (the orphans whose group left the dictionary), `unknown_groups`,
      `untitled_blocks`, `catalog` (`blocks` and `groups` of the whole tree),
      `index_path`, `index_needs_update`, `language`, `dictionary`, and `output`.
      Also carries `unreadable` (the repo-relative paths of the code files the scan could
      not read, sorted) with `unreadable_reasons` (each such path mapped to why it could not be read), present
      only when there are some, and `held_groups` (the groups held back because part
      of their blocks sit in an unreadable code file, sorted), present only when there are some.

    Raises:
      DomainDictionaryError: When the group dictionary is absent, cannot be read, or is not valid UTF-8.
      DomainScanError: When git cannot list the tracked code files of the checkout.
      DomainForceError: When `force` names no document and no group with blocks in the code, or belongs to a group
        other than `group`.
    """

    # Contract:
    # The returned plan is ALWAYS JSON-serialisable as it stands; command-line
    # consumers write it out unchanged.

    # Contract:
    # A group filter narrows ONLY the work lists — changed groups, anchor and link fixes,
    # contract and discrepancy drops, orphans; the catalog, the unknown and untitled reports and the index
    # state stay whole. A `force` target given without `group` narrows them the same way, to the group it
    # belongs to.

    # Contract:
    # A block doc counts as current only while its stored `domain_hash` equals what `compute_doc_mark`
    # gives the present digest of its blocks and contracts and the doc's own text; a folder note, only
    # while it equals the bare group digest. With `is_full`, a current doc that still lists a discrepancy
    # quoting a claim its comment makes is listed stale as well.

    # Contract:
    # `force` and `is_force_all` change only what is listed: a forced doc is listed even when current, a
    # group held back stays held back, and planning writes no stored `domain_hash`.

    # Contract:
    # A `force` target that names no doc and no group with blocks in the code, or that belongs to another
    # group than the explicit `group`, raises `DomainForceError` instead of yielding a plan, so neither a
    # mistyped target nor a mismatched pair is ever read as nothing to do.
    # A held-back group counts as one with blocks, so forcing it is accepted and reported as held.

    survey = self._read_survey()

    # the docs a forced run rewrites whatever their mark says; a single target narrows the run to its group
    forced, owner = self._find_forced_docs(survey, force, is_force_all = is_force_all)

    # guard: a target outside the named group would be dropped from the work lists without a word
    if owner is not None and group is not None and owner != group:
      raise DomainForceError(f"{force!r} belongs to group {owner!r}, not to {group!r}")
    group = group if group is not None else owner

    # tag-canon inputs shared by every changed entry: the vault's axis vocabulary and the
    # advisory dictionary path, resolved once rather than per group
    tag_axes = _scope.ScopeResolver(repo = self.cfg.repo).load_wiki().get(_KEY_TAG_AXES)
    tag_axes = list(tag_axes) if isinstance(tag_axes, list) else []
    tag_dictionary = _scope.read_dictionary_rel(self.cfg.repo)

    # Domain(wiki.domains):
    # # When a stale anchor is repaired instead of rewritten
    # A published document names, beside each guarantee, the place in the code the guarantee governs.
    # When the file carrying that place moves, the knowledge is unchanged and the document stays current,
    # unless its discrepancies name that file, which puts it out of date. The place it names no longer
    # exists. When some attributed guarantee accounts for the anchor of a current document, it is
    # repaired mechanically, and the repair makes no document current or stale that was not so before.
    # The anchor is matched by its symbol against the guarantees whose file the document does not yet
    # name, and when exactly one destination file fits, the anchor is rewritten to it. When the
    # destination is ambiguous — two candidate files carry the same symbol, or two symbol-less guarantees
    # moved apart — no guess is made; the document is rebuilt in full instead, as if the knowledge had
    # changed. A citation that no attributed guarantee accounts for is dropped rather than repaired.

    # Domain(wiki.domains):
    # # What makes a document stale
    # Every block document carries a generation mark: the digest of the blocks it was written from and of
    # the guarantees attributed to them. A document that lists discrepancies also marks the whole text of
    # every file those discrepancies name, so a change anywhere in such a file puts it out of date: the
    # correction that settles a discrepancy often lands outside the code that owns the block. A name that
    # points at a generated document counts as having no content, or the mark would never settle. A
    # document whose stored mark differs, or which does not exist, is rewritten. A current document whose
    # printed anchor moved somewhere no symbol match can follow is rewritten too.
    # A current document is also rewritten in two further cases. A full pass, such as the weekly one,
    # rewrites every document that still lists a discrepancy after the dead ones are dropped, because a
    # discrepancy may rest on code that no anchor names. The operator may also force one document, one
    # group or the whole tree to be rewritten. Forcing itself writes no mark: a forced document gets its
    # new mark when its new text lands.
    # The folder note carries the digest of the whole group alone, whatever files any discrepancy names,
    # so any change to any block of the group — a block added, edited or removed — rewrites the folder
    # note, while a block document whose own knowledge did not change is not rewritten for it. The folder
    # note is also rewritten along with any document of its group.
    # A code file that cannot be read cannot tell what knowledge it holds, so a group known to have blocks
    # in it is held back whole: none of its documents is rewritten or repaired and its folder note is not
    # regenerated, because regenerating from the readable files alone would silently drop the knowledge in
    # the unreadable one. The groups of such a file are learnt from its block headers while the file can
    # still be opened. A file nothing can be known about — one that cannot be opened at all, or one nobody
    # answered for whose content is not plain text — may hold blocks of any group, so every group is
    # held back until it reads again.

    # per group: which docs are stale, which current docs only need an anchor repair, and which bullets
    # of any existing doc cite a guarantee nothing accounts for
    changed: list[dict] = []
    fixes: list[dict] = []
    drops: list[dict] = []
    stale_claims: list[dict] = []

    # a group with blocks in a code file the scan could not read is known only in part, or not at all: nothing is
    # planned for it until the file reads again
    held = { key for key in survey.compute_held_groups() if group is None or key == group }
    for key, docs in survey.folded.items():
      # a group filter is set and names another group
      if group is not None and key != group:
        continue

      # the group is held back, with every repair and rewrite of its docs
      if key in held:
        continue

      # the slugs of the docs to rewrite: out of date, with an anchor that cannot be repaired, forced, or listing a
      # discrepancy on a full pass
      stale: list[str] = []
      for doc in docs:
        # a cited guarantee nothing accounts for is dropped from every existing doc, current or stale
        drops.extend(self._read_contract_drops(doc[GROUP_DOC], doc[GROUP_CONTRACTS]))

        # a current doc needs no rewrite unless it is forced or one of its anchors moved somewhere unrecoverable
        if doc[GROUP_DOC] not in forced and self._is_doc_current(doc[GROUP_DOC], doc[GROUP_HASH]):
          doc_fixes = self._read_anchor_fixes(doc[GROUP_DOC], doc[GROUP_CONTRACTS])

          # every anchor resolves: the doc is current and needs at most a mechanical repair, its discrepancies
          # held to the comment as it stands now, as a landing holds a rewritten doc
          if doc_fixes is not None:
            fixes.extend(doc_fixes)
            stale_claims.extend(self._read_discrepancy_drops(doc[GROUP_DOC], doc[GROUP_BLOCKS]))

            # a full pass still rewrites the doc when a discrepancy survives those drops: it may rest on code no
            # anchor names, whose correction no mark can show
            if not (is_full and self._has_live_discrepancies(doc[GROUP_DOC], doc[GROUP_BLOCKS])):
              continue
        stale.append(doc[DOC_SLUG])

      # the folder note follows the whole group's digest
      digest = self.compute_group_hash(survey.scanned[key], survey.contracts.get(key) or [])
      note_rel = survey.layout.folder_note_rel(key)

      # every doc and the folder note are current and none is forced — nothing to write for this group
      if not stale and note_rel not in forced and self.read_stored_hash(self.cfg.repo / note_rel) == digest:
        continue

      # the group's work for one writer job
      changed.append({
        GROUP_KEY:              key,
        GROUP_HASH:             digest,
        GROUP_GLOSS:            survey.dictionary[key],
        GROUP_FILES:            sorted({ blk[BLOCK_PATH] for blk in survey.scanned[key] }),
        GROUP_FOLDER_NOTE:      note_rel,
        PAYLOAD_EXISTING_TAGS:  self.read_stored_tags(self.cfg.repo / note_rel),
        GROUP_DOCS:             docs,
        GROUP_STALE:            stale,
        PAYLOAD_TAG_AXES:       tag_axes,
        PAYLOAD_TAG_DICTIONARY: tag_dictionary,
      })

    # groups present in code but absent from the dictionary — the doctor's business
    unknown = sorted(grp for grp in survey.scanned if grp not in survey.dictionary and grp != RESERVED_GROUP)

    # index staleness: compare the fresh render against the file on disk
    index = DomainIndex(cfg = self.cfg)
    index_abs = self.cfg.repo / index.index_rel()
    current = index_abs.read_text(encoding = _ENCODING) if index_abs.is_file() else None

    # Contract:
    # A code file that cannot be read is NOT evidence that its blocks are gone: while the scan met
    # one, no doc is reported for removal over blocks the scan did not find, no link is reported as
    # dead (`link_fixes` is empty) because the docs of the unreadable file's blocks are missing from
    # what the scan accounts for, and the unreadable file is named on stderr.

    # Contract:
    # A group that has blocks in a code file the scan could not read is held back: no stale doc, anchor
    # fix, contract drop, discrepancy drop or folder-note rewrite is planned for it, and it is named under
    # `held_groups`, a key present only then. A file the scan knows nothing about — it could not be opened
    # at all, or its bytes are not line text — holds back every group.

    # Contract:
    # A group dictionary that is absent or cannot be read raises `DomainDictionaryError`, and a code listing
    # git cannot produce raises `DomainScanError`, instead of yielding a plan, so neither is ever planned as
    # the retirement of every doc. A dictionary that exists and lists no group is still a valid plan.

    # a paused retirement is said out loud, with the files that paused it
    if survey.unreadable:
      print(
        f"domains: {len(survey.unreadable)} code file(s) could not be read, no doc is retired for "
        f"missing blocks until they can: {', '.join(survey.unreadable)}",
        file = sys.stderr,
      )

    # docs the tree should no longer carry, and Related lines pointing at docs that will be gone
    removals = self._removable_docs(
      survey.dictionary, survey.folded, survey.layout, is_code_unreadable = bool(survey.unreadable),
    )
    rewritten = {
      path
      for entry in changed
      for path in ( entry[GROUP_FOLDER_NOTE], *(
        doc[GROUP_DOC] for doc in entry[GROUP_DOCS] if doc[DOC_SLUG] in entry[GROUP_STALE]
      ) )
    }

    # a link is judged dead against the docs the scan accounts for; while a code file cannot be read the docs of
    # its blocks are missing from that account, so no link is dropped until the scan is whole again
    link_fixes = [] if survey.unreadable else self._find_all_link_fixes(survey.folded, rewritten, survey.layout)

    # the filter narrows the work lists to the group's own folder — never a nested group's — and its
    # retired flat doc
    if group is not None:
      removals = { rel: why for rel, why in removals.items() if self._is_owned_by(rel, group, survey.layout) }
      link_fixes = [ fix for fix in link_fixes if self._is_owned_by(fix[FIX_DOC], group, survey.layout) ]

    # the whole plan is JSON-serialisable for the CLI wrapper
    return {
      PLAN_CHANGED:       changed,
      PLAN_ANCHOR_FIXES:  fixes,
      PLAN_LINK_FIXES:    link_fixes,
      PLAN_CONTRACT_DROPS: drops,
      PLAN_DISCREPANCY_DROPS: stale_claims,
      PLAN_ORPHANED:      sorted(removals),
      PLAN_ORPHAN_REASONS: dict(sorted(removals.items())),
      PLAN_UNLISTED:      sorted(rel for rel, why in removals.items() if why == DOC_REASON_UNLISTED),
      PLAN_UNKNOWN:       unknown,
      PLAN_UNTITLED:      survey.untitled,
      PLAN_CATALOG:       self._build_catalog(survey.dictionary, survey.folded, survey.layout),
      PLAN_INDEX_PATH:    index.index_rel(),
      PLAN_INDEX_STALE:   index.render() != current or index.has_stale_sections(),
      PLAN_LANGUAGE:      self.cfg.language,
      PLAN_DICTIONARY:    self.cfg.dictionary,
      PLAN_OUTPUT:        self.cfg.output,
      # the key is additive: a plan over fully readable code is the plan it always was
      **({ PLAN_UNREADABLE: sorted(survey.unreadable) } if survey.unreadable else {}),
      **({ PLAN_UNREADABLE_REASONS: dict(sorted(survey.reasons.items())) } if survey.unreadable else {}),
      **({ PLAN_HELD: sorted(held) } if held else {}),
    }

  @staticmethod
  def _is_owned_by(rel: str, group: str, layout: DomainLayout) -> bool:
    """
    Report whether a path belongs to one group: a file in its own folder, or its retired flat doc.

    Args:
      rel: Repo-relative POSIX path under the output tree.
      group: The group key.
      layout: Path mapper for the output directory.

    Returns:
      True when the path is the group's own, never for a nested group's folder.
    """
    ref = layout.classify(rel)
    return rel == layout.legacy_doc_rel(group) or (ref is not None and ref.group == group)

  def build_payload(self, entry: dict, catalog: dict) -> dict:
    """
    Build the domain-spec writer payload for one changed-group plan entry.

    Guarantees:
      - The returned dict is JSON-serialisable as it stands; the CLI caller
        merges in only the dispatch-mechanism `kind` field before dispatch.

    Args:
      entry: One `changed_groups` entry from `plan()`.
      catalog: The `catalog` of the same plan.

    Returns:
      Payload dict carrying every field of `entry`, the configured `language`
      as a code and its `language_name`, and the tree-wide `catalog_blocks`
      and `catalog_groups` the writer chooses its links from.
    """

    # Contract:
    # The returned dict is JSON-serialisable as it stands; the CLI caller
    # merges in only the dispatch-mechanism `kind` field before dispatch.

    return {
      **entry,
      PLAN_LANGUAGE:          self.cfg.language_code,
      PAYLOAD_LANGUAGE_NAME:  _explainers.language_name(self.cfg.language_code),
      PAYLOAD_CATALOG_BLOCKS: catalog[CATALOG_BLOCKS],
      PAYLOAD_CATALOG_GROUPS: catalog[CATALOG_GROUPS],
    }

  def apply_anchor_fixes(self, fixes: list[dict]) -> list[str]:
    """
    Rewrite stale contract anchors in place in the generated docs.

    Guarantees:
      - Only the anchor text named by each fix and the doc's `domain_hash` line ever change; the rest of the
        doc is left byte-identical.
      - A doc that was current stays current, its mark re-stamped when the files its discrepancies name changed
        with the replacement; a doc whose blocks or contracts changed since its generation stays stale.

    Notes:
      - Reads each named doc and writes the changed ones back to disk in place.

    Args:
      fixes: `anchor_fixes` entries from `plan()` — `{doc, old, new}` dicts.

    Returns:
      Sorted repo-relative paths of the docs whose content changed.
    """

    # Contract:
    # Only the anchor text a fix names, wherever it occurs in that doc, and the doc's `domain_hash` line
    # ever change. A doc that was current stays current, its mark re-stamped when the files its
    # discrepancies name changed with the replacement; a doc whose blocks or contracts changed since its
    # generation stays stale.

    # every fix of one doc is applied in a single read-modify-write pass
    touched: list[str] = []
    for doc_rel in sorted({ fix[FIX_DOC] for fix in fixes }):
      doc_file = TextFile(path = self.cfg.repo / doc_rel)
      text = doc_file.read()
      rewritten = text
      for fix in fixes:
        if fix[FIX_DOC] == doc_rel:
          rewritten = rewritten.replace(fix[FIX_OLD], fix[FIX_NEW])
      rewritten = self._carry_mark(text, rewritten)

      # nothing changed (already repaired) — do not touch the file
      if rewritten == text:
        continue
      doc_file.write(rewritten)
      touched.append(doc_rel)
    return touched

  def apply_link_fixes(self, fixes: list[dict]) -> list[str]:
    """
    Remove `## Related` lines whose target no longer exists from the generated docs.

    Guarantees:
      - Only the named lines inside the `## Related` section are removed; a section
        left without a link line loses its heading too, and every other byte stays.

    Notes:
      - Reads each named doc and writes the changed ones back to disk in place.

    Args:
      fixes: `link_fixes` entries from `plan()` — `{doc, line}` dicts.

    Returns:
      Sorted repo-relative paths of the docs whose content changed.
    """

    # Contract:
    # Only the named lines inside a doc's `## Related` section are removed; a section left
    # with no link line is removed whole, and nothing outside the section ever changes.

    # every fix of one doc is applied in a single read-modify-write pass
    touched: list[str] = []
    for doc_rel in sorted({ fix[FIX_DOC] for fix in fixes }):
      doc_file = TextFile(path = self.cfg.repo / doc_rel)
      text = doc_file.read()
      dead = { fix[FIX_LINE] for fix in fixes if fix[FIX_DOC] == doc_rel }
      rewritten = self.drop_section_lines(text, _RELATED_HEADING, dead)

      # nothing changed (already repaired) — do not touch the file
      if rewritten == text:
        continue
      doc_file.write(rewritten)
      touched.append(doc_rel)
    return touched

  def apply_contract_drops(self, drops: list[dict]) -> list[str]:
    """
    Remove the named `## Contracts` bullets from the generated docs.

    Guarantees:
      - Only the named bullets inside the `## Contracts` section are removed, each with its
        continuation lines; a section left without a bullet loses its heading too, and every
        other byte stays.

    Notes:
      - Reads each named doc and writes the changed ones back to disk in place.

    Args:
      drops: `contract_drops` entries from `plan()` — `{doc, line}` dicts.

    Returns:
      Sorted repo-relative paths of the docs whose content changed.
    """

    # Contract:
    # Only the named bullets inside a doc's `## Contracts` section are removed, each together with
    # its indented continuation lines; a section left with no bullet is removed whole, heading
    # included, and nothing outside the section ever changes.

    # every drop of one doc is applied in a single read-modify-write pass
    touched: list[str] = []
    for doc_rel in sorted({ drop[FIX_DOC] for drop in drops }):
      doc_file = TextFile(path = self.cfg.repo / doc_rel)
      text = doc_file.read()
      dead = { drop[FIX_LINE] for drop in drops if drop[FIX_DOC] == doc_rel }
      rewritten = self.drop_section_lines(text, _CONTRACTS_HEADING, dead)

      # nothing changed (already dropped) — do not touch the file
      if rewritten == text:
        continue
      doc_file.write(rewritten)
      touched.append(doc_rel)
    return touched

  def apply_discrepancy_drops(self, drops: list[dict]) -> list[str]:
    """
    Remove the named `## Discrepancies` bullets from the generated docs.

    Guarantees:
      - Only the named bullets inside a doc's `## Discrepancies` section are removed, each with its
        continuation lines; a section left without a bullet loses its heading too, and nothing outside the
        section changes except the discrepancy tag and the `domain_hash` line.
      - A doc's `domains/discrepancy` tag is present exactly when the section survives the removal; every
        other tag keeps its place.
      - A doc that was current stays current, its mark re-stamped when the files its discrepancies name changed
        with the removed bullets; a doc whose blocks or contracts changed since its generation stays stale.

    Notes:
      - Reads each named doc and writes the changed ones back to disk in place.

    Args:
      drops: `discrepancy_drops` entries from `plan()` — `{doc, line}` dicts.

    Returns:
      Sorted repo-relative paths of the docs whose content changed.
    """

    # Contract:
    # Only the named bullets inside a doc's `## Discrepancies` section are removed, each together with
    # its indented continuation lines; a section left with no bullet is removed whole, heading
    # included, and nothing outside the section ever changes except the discrepancy tag and the
    # `domain_hash` line.

    # Contract:
    # The doc's `domains/discrepancy` tag is present exactly when the section survives the removal;
    # every other tag keeps its place.

    # Contract:
    # A doc that was current stays current, so a removal never causes its regeneration: its mark is
    # re-stamped when the files its discrepancies name changed with the removed bullets. A doc whose
    # blocks or contracts changed since its generation stays stale.

    # every drop of one doc is applied in a single read-modify-write pass, and the doc's discrepancy tag follows
    # whether its section survived
    touched: list[str] = []
    for doc_rel in sorted({ drop[FIX_DOC] for drop in drops }):
      doc_file = TextFile(path = self.cfg.repo / doc_rel)
      text = doc_file.read()
      dead = { drop[FIX_LINE] for drop in drops if drop[FIX_DOC] == doc_rel }
      rewritten = self.stamp_discrepancy_tag(self.drop_section_lines(text, DISCREPANCIES_HEADING, dead))
      rewritten = self._carry_mark(text, rewritten)

      # nothing changed (already dropped) — do not touch the file
      if rewritten == text:
        continue
      doc_file.write(rewritten)
      touched.append(doc_rel)
    return touched

  def _read_discrepancy_drops(self, doc_rel: str, blocks: list[dict]) -> list[dict]:
    """
    Name every `## Discrepancies` bullet of a doc whose quoted claim its current comment does not make.

    A bullet that quotes no claim at all is named too.

    Args:
      doc_rel: Repo-relative path of the block doc.
      blocks: The doc's attributed block dicts.

    Returns:
      The `{doc, line}` drops in doc order; empty when the doc does not exist.
    """

    # Domain(wiki.domains):
    # # A published document is held to the quote rule while its generation mark is current
    # A published document whose generation mark still matches its code is held to the same quote rule
    # as a document that is landing: each of its discrepancies must open with a claim that the comment
    # makes now. On every reconciliation pass a discrepancy that quotes nothing, or whose quoted claim
    # the comment no longer makes, is deleted mechanically. The deletion does not regenerate the
    # document and leaves it current, because the rest of it still describes the code correctly: its
    # generation mark follows the files that the remaining discrepancies name. A document left with no
    # discrepancy loses the section and the discrepancy tag, and so leaves the index's list of
    # discrepancies. A full pass deletes the dead discrepancies of a current document first, and
    # rewrites it only if one survives. A document that is rewritten because it is out of date or forced
    # is not touched here: its landing judges the discrepancies of the new text.

    doc_abs = self.cfg.repo / doc_rel

    # guard: no doc yet — nothing printed, nothing to drop
    if not doc_abs.is_file():
      return []

    # the same judgement a landing makes, over the doc as it stands on disk
    return [
      { FIX_DOC: doc_rel, FIX_LINE: bullet }
      for bullet in DomainLanding.list_stale_discrepancies(_read_doc_text(doc_abs) or "", blocks)
    ]

  def _has_live_discrepancies(self, doc_rel: str, blocks: list[dict]) -> bool:
    """
    Tell whether a doc lists a discrepancy whose quoted claim its current comment still makes.

    Notes:
      - Reads the doc from disk.

    Args:
      doc_rel: Repo-relative path of the block doc.
      blocks: The doc's attributed block dicts.

    Returns:
      True when at least one bullet of the section survives the quote rule.
    """
    text = _read_doc_text(self.cfg.repo / doc_rel) or ""
    return self.has_discrepancies(DomainLanding.strip_stale_discrepancies(text, blocks))

  def restamp(self) -> dict:
    """
    Repair every doc's stale anchors and stamp it as current, without regenerating any doc.

    Meant for a one-off run after the digest rule changes: every block doc and folder note
    whose group still has blocks in code is taken as current as written, stamped with its new
    generation mark, and has its discrepancy and unfinished tags brought in line with its own sections. A group
    held back because part of its blocks sit in an unreadable code file is neither stamped
    nor re-anchored.

    Guarantees:
      - No doc is created or regenerated; only the `domain_hash` frontmatter line, the
        `domains/discrepancy` and `domains/unfinished` tags and the stale contract anchors of existing docs
        are rewritten.
      - Afterwards a restamped doc carries the `domains/discrepancy` tag exactly when its body
        has a `## Discrepancies` section, and the `domains/unfinished` tag exactly when its body has an
        `## Unfinished` section; every other tag is kept.
      - A restamped block doc carries the mark `compute_doc_mark` gives its current digest and text, and a
        folder note the bare group digest, so a following plan over the same checkout reads these marks as
        current. It still lists a block doc for rewriting when a contract anchor in it can no longer be placed.
      - A group with blocks in a code file the scan could not read is held back as `plan` holds it back: it is not
        stamped or re-anchored at all. A file nothing can be known about (it could not be opened at all, or its
        bytes are not line text) holds back every group. The result names the held groups under `held_groups` and
        the unreadable files under `unreadable`, each present only when non-empty.
      - A group dictionary that is absent or cannot be read raises `DomainDictionaryError`, and a code listing git
        cannot produce raises `DomainScanError`, before any doc is touched.

    Notes:
      - Scans the configured code tree, reads the existing generated docs of every group that is not held back, and
        writes the changed ones back to disk in place.
      - A held group keeps its docs exactly as they are until the unreadable code file reads again.

    Returns:
      Dict with `docs` (sorted repo-relative paths of the docs that changed) and
      `anchors_repaired` (count of anchors rewritten); JSON-serialisable as it stands. It also carries
      `unreadable` (sorted code files the scan could not read) with `unreadable_reasons` (each such path mapped
      to why it could not be read) and `held_groups` (sorted groups held back
      because part of their blocks sit in such a file), each present only when non-empty.

    Raises:
      DomainDictionaryError: When the group dictionary is absent, cannot be read, or is not valid UTF-8.
      DomainScanError: When git cannot list the tracked code files of the checkout.
    """

    # Contract:
    # No doc is ever created or regenerated by a restamp; only the `domain_hash`
    # frontmatter line, the `domains/discrepancy` and `domains/unfinished` tags and the stale
    # contract anchors of docs that already exist change. A restamped doc carries the
    # `domains/discrepancy` tag exactly when its body has a `## Discrepancies` section, and the
    # `domains/unfinished` tag exactly when its body has an `## Unfinished` section; every
    # other tag is kept.

    # Contract:
    # A restamp stamps each block doc with the mark `compute_doc_mark` gives its current digest and its own
    # text, and each folder note with the bare group digest, so a following plan over the same checkout
    # reads every stamped mark as current.

    # Contract:
    # A restamp holds back the same groups a plan holds back: a group with blocks in a code file the scan
    # could not read is NEVER stamped or re-anchored, because its digest would rest on the readable files
    # alone. A file the scan knows nothing about — it could not be opened at all, or its bytes are not line
    # text — holds back every group. The result names such groups
    # under `held_groups` and the unreadable files under `unreadable`, each present only when non-empty.

    # Contract:
    # A group dictionary that is absent or cannot be read raises `DomainDictionaryError`, and a code listing
    # git cannot produce raises `DomainScanError`, before any doc is touched, so a restamp never runs over an
    # unknown set of listed groups or of blocks in code.

    survey = self._read_survey()
    stamps, held = self._plan_restamp(survey)

    # a folder note is marked with its group's digest alone, whatever sections it has
    notes = { survey.layout.folder_note_rel(key) for key in survey.folded }

    # per existing file: repair what resolves, then overwrite the stored mark with the current one
    touched: set[str] = set()
    anchors = 0
    for doc_rel, digest, contracts in stamps:
      # the anchor repair runs first, so the stamped text below already carries the new anchors
      fixes = (self._read_anchor_fixes(doc_rel, contracts) or []) if contracts else []
      anchors += len(fixes)
      touched.update(self.apply_anchor_fixes(fixes))

      # the stamps: the doc as it stands, marked as current and tagged by its own section
      doc_file = TextFile(path = self.cfg.repo / doc_rel)
      text = doc_file.read()
      mark = digest if doc_rel in notes else self.compute_doc_mark(self.cfg, digest, text)
      stamped = self.stamp_unfinished_tag(self.stamp_discrepancy_tag(self.stamp_hash(text, mark)))

      # both stamps are already current — the anchors above were the whole change
      if stamped == text:
        continue
      doc_file.write(stamped)
      touched.add(doc_rel)

    # the held groups and the files that held them are named only when there are some
    return {
      RESTAMP_DOCS:    sorted(touched),
      RESTAMP_ANCHORS: anchors,
      **({ PLAN_UNREADABLE: sorted(survey.unreadable) } if survey.unreadable else {}),
      **({ PLAN_UNREADABLE_REASONS: dict(sorted(survey.reasons.items())) } if survey.unreadable else {}),
      **({ PLAN_HELD: sorted(held) } if held else {}),
    }

  def find_all_restamp_docs(self) -> list[str]:
    """
    List the generated docs a restamp would read and may rewrite.

    Lets a caller record exactly those docs before a restamp runs, without touching any of them.

    Guarantees:
      - A restamp rewrites no doc outside the returned list, so a caller may record exactly these docs before it
        runs and rely on nothing else changing.
      - Listing reads and writes no doc.

    Returns:
      Sorted repo-relative paths of the existing block docs and folder notes of every group that still has
      blocks in code and is not held back.

    Raises:
      DomainDictionaryError: When the group dictionary is absent, cannot be read, or is not valid UTF-8.
      DomainScanError: When git cannot list the tracked code files of the checkout.
    """

    # Contract:
    # A restamp rewrites no doc outside the returned list: a caller may record exactly these docs before it
    # runs and rely on nothing else changing. Listing itself reads and writes no doc.

    # the same choice of docs the restamp itself makes, with nothing read or written
    stamps, _held = self._plan_restamp(self._read_survey())
    return sorted(doc_rel for doc_rel, _digest, _contracts in stamps)

  def _plan_restamp(self, survey: _Survey) -> tuple[list[tuple[str, str, list[dict]]], list[str]]:
    """
    Choose the existing docs a restamp stamps and the groups it holds back.

    A group with blocks in a code file the scan could not read is held back whole, exactly as a plan holds it back.
    Every other group contributes its existing block docs and its folder note.

    Args:
      survey: The scanned code and dictionary, folded into documents.

    Returns:
      Two lists: the docs to stamp, each as a tuple of its repo-relative path, its current digest and the contracts
      attributed to it, and the keys of the groups held back.
    """
    stamps: list[tuple[str, str, list[dict]]] = []

    # a group with blocks in a code file the scan could not read is known only in part, exactly as for a plan:
    # its digests would be computed from the readable files alone, so nothing of it is stamped until the file
    # reads again
    held = survey.compute_held_groups()
    for key, docs in survey.folded.items():
      # the group is held back whole
      if key in held:
        continue

      # every block doc of the group, then its folder note; a doc with no file has nothing to stamp
      candidates = [ (doc[GROUP_DOC], doc[GROUP_HASH], doc[GROUP_CONTRACTS]) for doc in docs ]
      candidates.append((
        survey.layout.folder_note_rel(key),
        self.compute_group_hash(survey.scanned[key], survey.contracts.get(key) or []),
        [],
      ))
      stamps.extend(entry for entry in candidates if (self.cfg.repo / entry[0]).is_file())
    return stamps, sorted(held)

  def _read_survey(self) -> _Survey:
    """
    Scan the code and the dictionary and fold every listed group's blocks into documents.

    Returns:
      The dictionary, the scanned blocks and contracts, the layout, the folded documents
      of every listed group that has blocks, the blocks that carry no title, and the unreadable code files with
      the groups they still name.

    Raises:
      DomainDictionaryError: When the group dictionary is absent, cannot be read, or is not valid UTF-8.
      DomainScanError: When git cannot list the tracked code files of the checkout.
    """
    dictionary = DomainDictionary(path = self.cfg.repo / self.cfg.dictionary).load_groups()
    scanner = DomainScanner(repo = self.cfg.repo, code_globs = self.cfg.code)
    scanned = scanner.scan()
    contracts = scanner.scan_contracts()
    layout = DomainLayout(output = self.cfg.output)

    # every listed group with blocks, folded into one document per distinct title
    folded: dict[str, list[dict]] = {}
    untitled: list[dict] = []
    for key in sorted(dictionary):
      blocks = scanned.get(key) or []

      # guard: no blocks left in code — the group's folder (if any) is an orphan
      if not blocks:
        continue

      # the group's documents, and the blocks no document can be named for
      docs, loose = self._fold_docs(key, blocks, contracts.get(key) or [], layout)
      folded[key] = docs
      untitled.extend(loose)
    return _Survey(
      dictionary = dictionary,
      scanned    = scanned,
      contracts  = contracts,
      layout     = layout,
      folded     = folded,
      untitled   = untitled,
      unreadable = list(scanner.unreadable),
      hidden     = dict(scanner.unreadable_groups),
      reasons    = dict(scanner.unreadable_reasons),
    )

  def _fold_docs(self,
                 group: str,
                 blocks: list[dict],
                 contracts: list[dict],
                 layout: DomainLayout) -> tuple[list[dict], list[dict]]:
    """
    Fold one group's blocks into its documents, one per distinct title.

    Args:
      group: The group key.
      blocks: The group's block dicts, sorted by `(path, line)`.
      contracts: The group's contract dicts, sorted by `(path, line)`.
      layout: Path mapper for the output directory.

    Returns:
      The documents in slug order (heading, slug, doc_path, hash, blocks, contracts,
      existing_tags) and the `{group, path, line}` of every block without a title.
    """

    # Domain(wiki.domains):
    # # Blocks with one title make one document
    # Two blocks of one group whose titles name the same document describe one subject from two places in
    # the code, so they become one document holding both, and its digest covers both. Titles name the same
    # document when they fold to the same file name, which is also the case for two titles that differ only
    # in case or punctuation. A block with no title becomes no document at all: it is reported, because a
    # document cannot be named from nothing.

    # a block with no title, or a title with nothing to name a file by, is reported and never published
    titled: list[tuple[dict, str]] = []
    untitled: list[dict] = []
    for blk in blocks:
      heading = blk.get(BLOCK_HEADING)
      slug = layout.slug_for(heading) if heading else ""
      if slug:
        titled.append((blk, slug))
      else:
        untitled.append({ BLOCK_GROUP: group, BLOCK_PATH: blk[BLOCK_PATH], BLOCK_LINE: blk[BLOCK_LINE] })

    # every titled block joins the document its title names; each guarantee follows its nearest titled
    # block, so a guarantee written beside an untitled block is not lost with it
    by_path: dict[str, dict] = {}
    attributions = DomainScanner.attribute_contracts([ blk for blk, _slug in titled ], contracts)
    for (blk, slug), attributed in zip(titled, attributions, strict = True):
      heading = str(blk[BLOCK_HEADING])
      doc = by_path.setdefault(layout.doc_rel(group, slug), {
        DOC_HEADING:     heading,
        DOC_SLUG:        slug,
        GROUP_DOC:       layout.doc_rel(group, slug),
        GROUP_BLOCKS:    [],
        GROUP_CONTRACTS: [],
      })
      doc[GROUP_BLOCKS].append(blk)
      doc[GROUP_CONTRACTS].extend(attributed)

    # each document's own digest and the tags its current file carries
    docs: list[dict] = []
    for rel in sorted(by_path):
      doc = by_path[rel]
      doc[GROUP_HASH] = self.compute_group_hash(doc[GROUP_BLOCKS], doc[GROUP_CONTRACTS])
      doc[PAYLOAD_EXISTING_TAGS] = self._read_own_tags(self.cfg.repo / doc[GROUP_DOC])
      docs.append(doc)
    return docs, untitled

  @classmethod
  def _read_own_tags(cls, doc_abs: Path) -> list[str]:
    """
    Read the tags of a block doc, but only when the file at that path is a block doc.

    Args:
      doc_abs: Absolute path a block's document lands at.

    Returns:
      The file's stored tags when its frontmatter names a block; `[]` for a missing file
      or for another kind of file sitting at that path, such as a retired flat group doc.
    """

    # Domain(wiki.domains):
    # # A document inherits tags only from itself
    # A regenerated document keeps the tags its previous version carried. When the file at its path is
    # not a previous version of it — the single document per group the earlier layout wrote can sit
    # exactly where a block document of a parent group now lands — that file's tags describe another
    # subject and are not carried over.

    # guard: the file at this path names no block — not a previous version of this doc
    if cls.read_frontmatter(doc_abs).get(FM_DOMAIN_BLOCK) is None:
      return []
    return cls.read_stored_tags(doc_abs)

  @classmethod
  def _build_catalog(cls, dictionary: dict[str, str], folded: dict[str, list[dict]], layout: DomainLayout) -> dict:
    """
    List every document and every group of the tree for the writer to link from.

    Args:
      dictionary: Group→gloss mapping from the dictionary file.
      folded: The folded documents of every listed group with blocks.
      layout: Path mapper for the output directory.

    Returns:
      `{blocks: [{group, heading, doc_path, gloss}], groups: [{group, folder_note_path, gloss}]}`;
      a document's gloss is the first sentence of its first block.
    """
    return {
      CATALOG_BLOCKS: [
        {
          GROUP_KEY:   key,
          DOC_HEADING: doc[DOC_HEADING],
          GROUP_DOC:   doc[GROUP_DOC],
          GROUP_GLOSS: cls._extract_gloss(doc[GROUP_BLOCKS][0][BLOCK_TEXT]),
        }
        for key, docs in folded.items()
        for doc in docs
      ],
      CATALOG_GROUPS: [
        { GROUP_KEY: key, GROUP_FOLDER_NOTE: layout.folder_note_rel(key), GROUP_GLOSS: dictionary[key] }
        for key in folded
      ],
    }

  @classmethod
  def _extract_gloss(cls, text: str) -> str:
    """
    Return the first sentence of a block's prose.

    Args:
      text: The block's raw comment text, header and title included.

    Returns:
      The first sentence of the body, at most `_GLOSS_LIMIT` characters; empty when
      the block has no body.
    """
    # the body after the header, with the comment markers and the title line stripped
    body = [ _COMMENT_PREFIX_RE.sub("", line).strip() for line in text.splitlines()[1:] ]
    prose = " ".join(line for line in body if line and not line.startswith("#"))
    match = _SENTENCE_RE.match(prose)
    return (match.group(1) if match else prose)[:_GLOSS_LIMIT]

  def _find_all_link_fixes(self,
                           folded: dict[str, list[dict]],
                           rewritten: set[str],
                           layout: DomainLayout) -> list[dict]:
    """
    Find the `## Related` lines of kept docs whose link target will not exist.

    Args:
      folded: The folded documents of every listed group with blocks.
      rewritten: Paths the writers will regenerate this round; their lines are not fixed.
      layout: Path mapper for the output directory.

    Returns:
      One `{doc, line}` per dead line, in doc order.
    """

    # Domain(wiki.domains):
    # # A link to a document that is gone is removed, not guessed
    # A document links its neighbours by path. When a neighbour disappears — its block was removed or
    # renamed — the link is dropped from the related list mechanically, without waking a writer; a link is
    # dead when its target is neither a document the tree will hold nor a file outside the tree. Pointing
    # it at the renamed document is left to the next regeneration of the linking group.
    # While a code file cannot be read, the documents of its blocks are missing from the account the links are
    # judged against, so no link is dropped as dead until the scan is whole again.

    # what the tree will hold once this round is applied, the engine's index included
    live = { doc[GROUP_DOC] for docs in folded.values() for doc in docs }
    live.update(layout.folder_note_rel(key) for key in folded)
    live.add(f"{self.cfg.output}/{INDEX_NAME}")
    output_prefix = self.cfg.output + "/"

    # the section notes the engine writes are live targets too, though no Related list of theirs is judged here
    targets = live | { layout.folder_note_rel(key) for key in layout.compute_section_prefixes(list(folded)) }

    # every kept, current doc's Related lines, judged target by target
    fixes: list[dict] = []
    for rel in sorted(path for path in live if path not in rewritten):
      doc_abs = self.cfg.repo / rel

      # guard: the doc is not on disk yet — nothing printed
      if not doc_abs.is_file():
        continue

      # each Related line is dead as soon as one of its local targets is
      base = posixpath.dirname(rel)
      for line in self._read_related_lines(_read_doc_text(doc_abs) or ""):
        for target in _LINK_TARGET_RE.findall(line):
          # an external link is never judged
          if "://" in target:
            continue

          # the target as a repo-relative path, without its in-page anchor
          resolved = posixpath.normpath(posixpath.join(base, target.split("#", 1)[0]))

          # a live target — a doc the tree will hold, or a file outside the tree that exists
          if resolved in targets or (not resolved.startswith(output_prefix) and (self.cfg.repo / resolved).exists()):
            continue

          # one dead target condemns the whole line
          fixes.append({ FIX_DOC: rel, FIX_LINE: line })
          break
    return fixes

  @staticmethod
  def _read_related_lines(text: str) -> list[str]:
    """
    Collect the link lines of a doc's `## Related` section.

    Args:
      text: Full text of the generated doc.

    Returns:
      The section's lines that open with `- `, in order; empty when the doc has no section.
    """
    # the first section runs from its heading to the next H1/H2 heading — a second `## Related`
    # included — or the end of the doc
    lines: list[str] = []
    inside = False
    for line in text.splitlines():
      # another heading closes the section
      if inside and _HEADING_RE.match(line):
        break

      # the heading opens the section; inside it, every item line is collected
      if line.strip() == _RELATED_HEADING:
        inside = True
      elif inside and line.startswith("- "):
        lines.append(line)
    return lines

  @staticmethod
  def drop_section_lines(text: str, heading: str, dead: set[str]) -> str:
    """
    Remove the named item lines from one section of a doc.

    Each removed item takes its indented continuation lines with it.

    Args:
      text: Full text of the generated doc.
      heading: The section's heading line, e.g. `## Related`.
      dead: The exact item lines to remove.

    Returns:
      The doc text without those lines; without the whole section when no item line
      is left in it.
    """
    lines = text.splitlines(keepends = True)
    start = next((idx for idx, line in enumerate(lines) if line.strip() == heading), None)

    # guard: no such section — nothing to remove
    if start is None:
      return text

    # the section ends at the next H1/H2 heading or the end of the doc
    end = next((idx for idx in range(start + 1, len(lines)) if _HEADING_RE.match(lines[idx])), len(lines))

    # a dead item goes with the indented continuation lines it wraps onto
    section: list[str] = []
    dropping = False
    for line in lines[start:end]:
      if line.startswith("- "):
        dropping = line.rstrip("\r\n") in dead
      elif not (line[:1].isspace() and line.strip()):
        dropping = False
      if not dropping:
        section.append(line)

    # a section with an item line left keeps its place; an empty one goes whole, and the text before it
    # stays byte for byte unless the section ended the doc
    if any(line.startswith("- ") for line in section):
      return "".join([ *lines[:start], *section, *lines[end:] ])
    head = "".join(lines[:start])
    rest = "".join(lines[end:])
    return head + rest if rest else head.rstrip("\r\n") + "\n"

  def _read_anchor_fixes(self, doc_rel: str, contracts: list[dict]) -> list[dict] | None:
    """
    Map every stale contract anchor a doc prints to the current path of its contract.

    An anchor is stale when its path is no longer the path of any current contract. A stale
    anchor that no attributed contract accounts for, neither by file nor by symbol, is skipped
    and left to the contract drops; any other stale anchor with anything but exactly one
    possible new home leaves the doc unrecoverable.

    Args:
      doc_rel: Repo-relative path of the group doc.
      contracts: The group's current contract block dicts.

    Returns:
      The `{doc, old, new}` fixes (empty when no anchor is stale), or `None` when at
      least one stale anchor that some attributed contract accounts for cannot be mapped to a
      single current path.
    """
    doc_abs = self.cfg.repo / doc_rel

    # guard: no doc yet — nothing printed, nothing stale
    if not doc_abs.is_file():
      return []

    # what the doc prints against what the code carries
    anchors = self.parse_doc_anchors(_read_doc_text(doc_abs) or "")
    current_paths = { contract[BLOCK_PATH] for contract in contracts }
    doc_paths = { path for _old, path, _symbol in anchors }

    # a stale anchor is mapped by symbol to the contracts whose path the doc does not print yet;
    # anything but exactly one candidate path makes the doc unrecoverable
    candidates = [ contract for contract in contracts if contract[BLOCK_PATH] not in doc_paths ]
    fixes: list[dict] = []
    for old, path, symbol in anchors:
      # the anchor's file still carries contracts — not stale
      if path in current_paths:
        continue

      # an anchor no attributed contract accounts for is dropped, not repaired
      if self._is_unattributed(path, symbol, contracts):
        continue

      # the files this symbol could have moved to
      targets = sorted({
        contract[BLOCK_PATH] for contract in candidates if contract.get(BLOCK_SYMBOL) == symbol
      })

      # no single destination carries this symbol — the doc must be rewritten instead
      if len(targets) != 1:
        return None

      # the repaired anchor keeps the doc's own rendering, bare path or path:symbol
      new = f"(`{targets[0]}:{symbol}`)" if symbol else f"(`{targets[0]}`)"
      fixes.append({ FIX_DOC: doc_rel, FIX_OLD: old, FIX_NEW: new })
    return fixes

  def _read_contract_drops(self, doc_rel: str, contracts: list[dict]) -> list[dict]:
    """
    Name every `## Contracts` bullet of a doc that cites a guarantee no attributed contract accounts for.

    Args:
      doc_rel: Repo-relative path of the group doc.
      contracts: The doc's attributed contract block dicts.

    Returns:
      The `{doc, line}` drops in doc order, each naming the bullet that holds an unaccounted anchor
      on its first line or on a continuation line; empty when the doc does not exist.
    """
    doc_abs = self.cfg.repo / doc_rel

    # guard: no doc yet — nothing printed, nothing to drop
    if not doc_abs.is_file():
      return []

    # Domain(wiki.domains):
    # # A guarantee nothing accounts for leaves the document
    # A guarantee a domain document cites must come from the code its block describes. When the file a
    # cited guarantee names carries none of the guarantees attributed to the document, and no attributed
    # guarantee has its name either, nothing in the code backs it: it was invented, or it has since been
    # removed. Such a citation is not a moved guarantee to repair but a line to delete. The line is deleted
    # from every existing document, current or stale, before any writer sees it, and the deletion leaves
    # the document's generation mark alone, so a document that was current stays current. A citation that
    # an attributed guarantee in another file does account for is not dropped; whether it is repaired or
    # the document rewritten is settled by the stale-anchor rule.

    # the bullet goes when nothing attributed to the doc accounts for its anchor
    return [
      { FIX_DOC: doc_rel, FIX_LINE: bullet }
      for bullet, path, symbol in self.parse_contract_bullets(_read_doc_text(doc_abs) or "")
      if self._is_unattributed(path, symbol, contracts)
    ]

  @staticmethod
  def parse_contract_bullets(text: str) -> list[tuple[str, str, str | None]]:
    """
    List every anchor a doc's `## Contracts` section prints, with the bullet that holds it.

    Args:
      text: Full text of the generated doc.

    Returns:
      `(bullet_line, path, symbol)` triples in doc order, `bullet_line` being the bullet's first
      line without its newline and `symbol` `None` for a bare-path anchor; empty when the doc has
      no such section.
    """
    # every bullet of the Contracts section, with the line each anchor sits on mapped to its bullet
    found: list[tuple[str, str, str | None]] = []
    inside = False
    bullet: str | None = None
    for line in text.splitlines():
      if line.strip() == _CONTRACTS_HEADING:
        inside = True
        continue

      # another heading closes the section
      if inside and _HEADING_RE.match(line):
        break

      # prose outside the section
      if not inside:
        continue

      # a bullet opens on its own line; an indented line continues the open bullet
      if line.startswith("- "):
        bullet = line
      elif not (line[:1].isspace() and line.strip()):
        bullet = None

      # a line carrying no anchor, or an anchor no bullet holds
      if bullet is None or not (match := _ANCHOR_RE.search(line)):
        continue

      # the anchor is recorded under the bullet that holds it
      found.append((bullet, match.group(1), match.group(2)))
    return found

  @staticmethod
  def _is_unattributed(path: str, symbol: str | None, contracts: list[dict]) -> bool:
    """
    Tell whether a cited anchor names neither the file nor the symbol of any attributed contract.

    Args:
      path: The anchor's file path.
      symbol: The anchor's symbol, `None` for a bare-path anchor.
      contracts: The doc's attributed contract block dicts.

    Returns:
      True when no attributed contract lives in `path` and none carries `symbol`; a bare-path anchor is
      accounted for whenever some attributed contract has no symbol.
    """
    # the anchor stands for nothing when both its file and its name are foreign to the attributed list
    return (
      path not in { contract.get(BLOCK_PATH) for contract in contracts }
      and symbol not in { contract.get(BLOCK_SYMBOL) for contract in contracts }
    )

  @staticmethod
  def parse_doc_anchors(text: str) -> list[tuple[str, str, str | None]]:
    """
    Collect the contract anchors printed in a doc's `## Contracts` section.

    Args:
      text: Full text of the generated doc.

    Returns:
      Distinct `(anchor_text, path, symbol)` triples in order of first appearance;
      `symbol` is `None` for a bare-path anchor. Empty when the doc has no section.
    """
    # the section runs from its heading to the next H1/H2 heading or the end of the doc
    anchors: list[tuple[str, str, str | None]] = []
    inside = False
    for line in text.splitlines():
      if line.strip() == _CONTRACTS_HEADING:
        inside = True
        continue

      # another heading closes the section
      if inside and _HEADING_RE.match(line):
        break

      # prose outside the section, or a line carrying no anchor
      if not inside or not (match := _ANCHOR_RE.search(line)):
        continue
      triple = (match.group(0).strip(), match.group(1), match.group(2))
      if triple not in anchors:
        anchors.append(triple)
    return anchors

  @staticmethod
  def stamp_hash(text: str, digest: str) -> str:
    """
    Replace the `domain_hash` value inside a doc's leading frontmatter block.

    Args:
      text: Full text of the generated doc.
      digest: The digest to write.

    Returns:
      The doc text with its `domain_hash:` line rewritten; unchanged when the doc has
      no frontmatter block or the block carries no such line.
    """
    lines = text.splitlines(keepends = True)
    idx = DomainPlanner.locate_hash_line(lines)

    # guard: no `domain_hash` line inside a leading frontmatter block — nothing to stamp
    if idx is None:
      return text

    # the key's line is replaced in place; every other line keeps its bytes
    lines[idx] = f"{FM_DOMAIN_HASH}: {digest}\n"
    return "".join(lines)

  @staticmethod
  def has_discrepancies(text: str) -> bool:
    """
    Tell whether a document's body has a `## Discrepancies` section.

    Args:
      text: The full document text.

    Returns:
      `True` when a line of the text is exactly the `## Discrepancies` heading, trailing
      whitespace aside; `False` otherwise.
    """
    return any(line.rstrip() == DISCREPANCIES_HEADING for line in text.splitlines())

  @classmethod
  def stamp_discrepancy_tag(cls, text: str) -> str:
    """
    Bring a document's `domains/discrepancy` tag in line with its own `## Discrepancies` section.

    Guarantees:
      - Every tag other than `domains/discrepancy` is kept, and the rest of the text is unchanged.
      - The result carries the tag exactly when its body has a `## Discrepancies` section.

    Args:
      text: The full document text.

    Returns:
      The text with the tag added when the body has the section and the tag is missing, or
      removed when the body lacks the section and the tag is present; the text itself when
      the tag already matches.
    """

    # Domain(wiki.domains):
    # # A document's marks follow its sections
    # A generated document disagrees with its code exactly when it lists the disagreements in its own
    # Discrepancies section, and it describes unfinished code exactly when it lists that code in its own
    # Unfinished section. The marks that let a reader filter such documents by tag are derived from
    # those sections, never authored: a document carrying a section gets its mark, one without it loses
    # that mark, and every other tag stays where it was. A folder note follows the same rule: without a
    # section of its own it carries no mark, even when a document inside its folder does.

    # Contract:
    # The stamped text carries `domains/discrepancy` exactly when its body has a `## Discrepancies`
    # section; every other tag keeps its place and the rest of the text keeps its bytes.

    # the mark follows the document's own section
    return cls._stamp_section_tag(text, DISCREPANCY_TAG, wanted = cls.has_discrepancies(text))

  @staticmethod
  def has_unfinished(text: str) -> bool:
    """
    Tell whether a document's body has a `## Unfinished` section.

    Args:
      text: The full document text.

    Returns:
      `True` when a line of the text is exactly the `## Unfinished` heading, trailing
      whitespace aside; `False` otherwise.
    """
    return any(line.rstrip() == UNFINISHED_HEADING for line in text.splitlines())

  @classmethod
  def stamp_unfinished_tag(cls, text: str) -> str:
    """
    Bring a document's `domains/unfinished` tag in line with its own `## Unfinished` section.

    Guarantees:
      - Every tag other than `domains/unfinished` is kept, and the rest of the text is unchanged.
      - The result carries the tag exactly when its body has a `## Unfinished` section.

    Args:
      text: The full document text.

    Returns:
      The text with the tag added when the body has the section and the tag is missing, or
      removed when the body lacks the section and the tag is present; the text itself when
      the tag already matches.
    """

    # Contract:
    # The stamped text carries `domains/unfinished` exactly when its body has a `## Unfinished`
    # section; every other tag keeps its place and the rest of the text keeps its bytes.

    # the mark follows the document's own section
    return cls._stamp_section_tag(text, UNFINISHED_TAG, wanted = cls.has_unfinished(text))

  @classmethod
  def _stamp_section_tag(cls, text: str, tag: str, *, wanted: bool) -> str:
    """
    Add or remove one engine tag so that it matches whether the document's section calls for it.

    Args:
      text: The full document text.
      tag: The tag the engine derives from a section.
      wanted: Whether the document's body has that section.

    Returns:
      The text with the tag added or removed; the text itself when the tag already matches.
    """
    tags = cls.parse_text_tags(text)

    # the mark already matches the section — the text stays byte-identical
    if (tag in tags) == wanted:
      return text

    # the mark is appended after the other tags, or removed from among them
    kept = [ other for other in tags if other != tag ]
    return _nodes.set_tags_field(text, [ *kept, tag ] if wanted else kept)

  @classmethod
  def parse_text_tags(cls, text: str) -> list[str]:
    """
    Parse the tags a document lists in its leading frontmatter.

    Args:
      text: The full document text.

    Returns:
      The tags in listed order, each as a string; an empty list when the document has no
      frontmatter block or its `tags` field is not a list.
    """
    value = cls.parse_frontmatter(text).get(FM_TAGS)
    return [ str(tag) for tag in value ] if isinstance(value, list) else []

  @staticmethod
  def locate_hash_line(lines: list[str]) -> int | None:
    """
    Find the `domain_hash` line inside a doc's leading frontmatter block.

    Args:
      lines: The doc's lines, line endings kept.

    Returns:
      The index of the `domain_hash:` line; `None` when the doc has no leading frontmatter
      block or the block carries no such line.
    """

    # guard: no leading frontmatter — no key to find
    if not lines or lines[0].strip() != _FENCE:
      return None

    # the search runs inside the block; the closing fence ends it
    for idx in range(1, len(lines)):
      # closing fence reached without the key
      if lines[idx].strip() == _FENCE:
        return None
      if _DOMAIN_HASH_LINE_RE.match(lines[idx]):
        return idx
    return None

  def _removable_docs(self,
                      dictionary: dict[str, str],
                      folded: dict[str, list[dict]],
                      layout: DomainLayout,
                      *,
                      is_code_unreadable: bool) -> dict[str, str]:
    """
    Map every generated doc the tree should no longer carry to its removal reason.

    Args:
      dictionary: Group→gloss mapping from the dictionary file.
      folded: The documents of every listed group with blocks.
      layout: Path mapper for the output directory.
      is_code_unreadable: Whether the scan met a code file it could not read; while one stands, no
        doc is retired for blocks the scan did not find.

    Returns:
      Mapping of repo-relative POSIX doc path to its removal reason (`legacy-layout`,
      `group-unlisted`, `no-blocks`, or `block-gone`); empty when no output tree exists.
    """
    output_abs = self._repo / self.cfg.output

    # guard: no output tree yet — nothing can be removed
    if not output_abs.is_dir():
      return {}

    # Domain(wiki.domains):
    # # When a generated document is retired
    # A document survives only while everything it stands on still holds: its group is listed in the
    # dictionary, the group still has blocks in the code, and — for a block document — a block of the group
    # still carries the title it was named by. A group the dictionary no longer lists is retired as
    # unlisted, a group whose last block left the code as empty, and a document whose block was removed or
    # retitled as gone. The single document per group that the earlier layout wrote beside the group folder
    # is retired as legacy, so moving to the folder layout is an ordinary regeneration. Retirement always
    # carries its reason; a document is never dropped silently.
    # Retirement rests on three lookups: which groups the dictionary lists, which blocks the code still
    # holds, and which documents git tracks. A lookup that failed is never an empty answer. A dictionary
    # that lists no group withdraws every group and its documents are retired, but a dictionary that is
    # missing or cannot be read says nothing about which groups are listed. A code listing git cannot
    # produce says nothing about which blocks are left, and an unanswered question about which documents
    # git tracks says nothing about which removals are to be recorded. Any of the three stops the
    # reconciliation with an error before anything is removed, and it resumes once the lookup can be
    # answered. Outside any git checkout there is simply no code to scan.

    # what the tree is meant to hold, and where the retired layout put each listed group's doc
    expected = { doc[GROUP_DOC] for docs in folded.values() for doc in docs }
    expected.update(layout.folder_note_rel(key) for key in folded)
    expected.update(layout.folder_note_rel(key) for key in layout.compute_section_prefixes(list(folded)))
    legacy = { layout.legacy_doc_rel(key) for key in dictionary }

    # walk the output tree and judge every doc against the dictionary and the code
    removals: dict[str, str] = {}
    for base, _dirs, files in os.walk(str(output_abs)):
      for fname in files:
        rel = (Path(base) / fname).relative_to(self._repo).as_posix()
        ref = layout.classify(rel)

        # not a generated doc (index, non-markdown), or one the tree is meant to hold
        if ref is None or rel in expected:
          continue

        # the first reason that holds is the one recorded; with code unread the missing blocks may sit in it, so the
        # doc stays until the scan is whole
        if rel in legacy or self._is_flat_group_doc(self._repo / rel, ref):
          removals[rel] = DOC_REASON_LEGACY
        elif ref.group not in dictionary:
          removals[rel] = DOC_REASON_UNLISTED
        elif not is_code_unreadable:
          removals[rel] = DOC_REASON_BLOCK_GONE if ref.group in folded else DOC_REASON_NO_BLOCKS
    return removals

  @classmethod
  def _is_flat_group_doc(cls, doc_abs: Path, ref: DocRef) -> bool:
    """
    Report whether a file in a block doc's place is a doc the retired one-per-group layout wrote.

    Args:
      doc_abs: Absolute path of the file.
      ref: The file's classification by place.

    Returns:
      True when the file sits where a block doc would and its frontmatter names a group but no
      block — the shape of a retired flat group doc, whatever its group's dictionary state.
    """
    frontmatter = cls.read_frontmatter(doc_abs)
    return ref.kind == KIND_BLOCK_DOC and FM_DOMAIN_GROUP in frontmatter and FM_DOMAIN_BLOCK not in frontmatter

  @staticmethod
  def parse_frontmatter(text: str) -> dict:
    """
    Parse the leading frontmatter of a document text.

    Args:
      text: The full document text.

    Returns:
      The frontmatter mapping; an empty dict when the text has no frontmatter or the frontmatter is not
      a mapping.
    """
    # waiver: `scope` owns this plugin's only frontmatter parser and exposes no public name for it; reusing it keeps
    # one YAML notation across the plugin
    frontmatter = _scope._parse_frontmatter(text)
    return frontmatter if isinstance(frontmatter, dict) else {}

  @classmethod
  def read_frontmatter(cls, doc_abs: Path) -> dict:
    """
    Read the frontmatter of a generated doc.

    Args:
      doc_abs: Absolute path of the doc.

    Returns:
      The parsed frontmatter mapping; empty when the doc is absent, cannot be read as UTF-8 text, carries none, or
      its frontmatter is not a mapping.
    """
    # guard: doc not generated yet
    if not doc_abs.is_file():
      return {}
    return cls.parse_frontmatter(_read_doc_text(doc_abs) or "")

  @staticmethod
  def read_stored_hash(doc_abs: Path) -> str | None:
    """
    Read the `domain_hash` frontmatter value of a generated doc.

    Args:
      doc_abs: Absolute path of the group doc.

    Returns:
      The stored hash string, or `None` when the doc or the key is absent.
    """
    value = DomainPlanner.read_frontmatter(doc_abs).get(FM_DOMAIN_HASH)
    return str(value) if value else None

  @staticmethod
  def read_stored_tags(doc_abs: Path) -> list[str]:
    """
    Read the `tags` frontmatter list of a generated doc.

    Args:
      doc_abs: Absolute path of the group doc.

    Returns:
      The stored tag strings, or `[]` when the doc, the key, or a well-formed
      list value is absent.
    """
    value = DomainPlanner.read_frontmatter(doc_abs).get(FM_TAGS)
    return list(value) if isinstance(value, list) else []
