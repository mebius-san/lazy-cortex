from __future__ import annotations

from typing import NamedTuple

import hashlib
import json
import os
import re
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import candidates as _candidates  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import explainers as _explainers  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import nodes as _nodes  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import scope as _scope  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# Encoding of the node files, the topics catalog and the shortlist records.
_ENCODING = "utf-8"

# A node entry of the topics catalog: a list item opening with a markdown link, whose target is relative to the
# catalog's own directory.
_CATALOG_ENTRY_RE = re.compile(r"^- \[[^\]]*\]\(([^)]+)\)")

# A markdown link inside a See-also item; its target is the first group.
_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")

# Opening of the sub-line the catalog lists a node's connector phrases on, right under the node's entry.
_CONNECTOR_PREFIX = "  · connectors: "

# Line break the brief is assembled with.
_NL = "\n"


# ----------------------------------------------------------------------------------------
class CatalogLines:
  """
  The entries of a scope's topics catalog, looked up by the repo-relative path of the node they list.

  Attributes:
    repo: Repository root the entries' paths are expressed against.
    base: Directory of the catalog file, the base its link targets are written against.
  """

  def __init__(self, *, repo: Path, base: Path, lines: dict[str, str]) -> None:
    """
    Hold the catalog entries already read.

    Args:
      repo: Repository root the entries' paths are expressed against.
      base: Directory of the catalog file, the base its link targets are written against.
      lines: Repo-relative node path mapped to the node's entry text.
    """
    # the root the paths are relative to, the catalog's own folder, and every listed node's entry by its path
    self.repo = repo
    self.base = base
    self._lines = lines

  @classmethod
  def read(cls, topics_path: Path, repo: Path) -> CatalogLines:
    """
    Read a topics catalog as it stands on disk.

    Args:
      topics_path: Absolute path of the scope's `topics.md`.
      repo: Repository root the entries' paths are expressed against.

    Returns:
      The catalog's entries; an empty catalog when the file is not there.
    """
    # guard: a catalog not built yet lists nothing
    if not topics_path.is_file():
      return cls(repo = repo, base = topics_path.parent, lines = {})

    # the first entry of each node wins: a node is listed once per topic value, always with the same text
    rows = topics_path.read_text(encoding = _ENCODING).splitlines()
    lines: dict[str, str] = {}
    for position, row in enumerate(rows):
      match = _CATALOG_ENTRY_RE.match(row)

      # guard: a heading, a blank line or a connectors sub-line is no entry of its own
      if match is None:
        continue
      rel = cls._link_to_rel(repo, topics_path.parent, match.group(1).strip())

      # guard: an entry pointing outside the repository names no node of it, and a later entry repeats one
      if rel is None or rel in lines:
        continue

      # the entry carries its connectors sub-line along when the catalog lists one under it
      after = rows[position + 1] if position + 1 < len(rows) else ""
      lines[rel] = f"{row}{_NL}{after}" if after.startswith(_CONNECTOR_PREFIX) else row
    return cls(repo = repo, base = topics_path.parent, lines = lines)

  def find_line(self, rel: str) -> str | None:
    """
    Return the catalog entry of one node.

    Args:
      rel: Repo-relative POSIX path of the node.

    Returns:
      The node's first entry line, followed by its connectors sub-line when it has one, verbatim; `None` when the
      catalog does not list the node.
    """
    return self._lines.get(rel)

  def resolve_link(self, link: str, pinned: frozenset[str] = frozenset()) -> Path | None:
    """
    Resolve a link target written the way the catalog writes its own, against the catalog's directory.

    Guarantees:
      - A returned path names an existing file that the catalog lists or that `pinned` names.
      - The target is taken against the catalog's directory only; no other base is tried.

    Args:
      link: The link target as copied from a catalog entry or from the brief's pins.
      pinned: Repo-relative paths of the linking node's own pinned links, opened beyond the catalog.

    Returns:
      The absolute path of the file the target names, or `None` when it names no existing file the catalog lists
      or `pinned` names.
    """

    # Contract:
    # A returned path names an existing file that the catalog lists or that `pinned` names; a pin of another node
    # passed in nowhere opens nothing.

    # Contract:
    # The target is taken against the catalog's directory only and no other base is tried, so a file of the same name
    # beside the linking node, or the node itself, is never picked up in its place.

    # the target as a repo-relative path, taken from the catalog's own directory
    rel = self.to_rel(link)
    opened = { to_repo_rel(self.repo, pin) for pin in pinned }

    # guard: a target outside the repository, or one neither the catalog lists nor the node pins, is not linkable
    if rel is None or (rel not in self._lines and rel not in opened):
      return None
    target = self.repo / rel
    return target if target.is_file() else None

  def rebase_line(self, line: str, node_path: Path, pinned: frozenset[str] = frozenset()) -> str:
    """
    Rewrite the catalog-relative link targets of one See-also item to the node's own spelling.

    Guarantees:
      - Every link target of the item is resolved against the catalog's directory and written in the
        node-directory-relative spelling the wiki stores; text, gloss and bullet stay as they are.
      - An item naming a target that resolves to no node the catalog lists, and to none of `pinned`, is not
        rewritten at all: the call raises.

    Args:
      line: One See-also item as a decision writes it, its targets copied from catalog entries or the brief's pins.
      node_path: Absolute path of the node the item is written into.
      pinned: Repo-relative paths of the node's own pinned links, accepted beyond the catalog.

    Returns:
      The item with every link target in the node-directory-relative spelling.

    Raises:
      LookupError: When a target resolves, from the catalog's directory, to no node the catalog lists and to none of
        `pinned`; the message names the target as written.
    """

    # Contract:
    # Every link target of the item is resolved from the catalog's directory and written in the
    # node-directory-relative spelling the wiki stores; the item's text, gloss and bullet stay unchanged.

    # Contract:
    # A target the catalog does not list and `pinned` does not name raises `LookupError` naming the target as
    # written, and nothing is rewritten.

    def _rebase(match: re.Match) -> str:
      # the link's target with the surrounding blanks dropped
      written = match.group(1).strip()
      resolved = self.resolve_link(written, pinned)

      # guard: a target the catalog does not list and the node does not pin is refused, never guessed from elsewhere
      if resolved is None:
        raise LookupError(f"See-also target {written} names no node the catalog lists")

      # the link as written, with its target in the spelling the wiki stores
      canonical = _nodes.normalize_see_also_target(str(resolved), node_path)
      return match.group(0).replace(f"({match.group(1)})", f"({canonical})", 1)

    # every link of the item is rebased; the first one the catalog does not list raises out of the substitution
    return _LINK_RE.sub(_rebase, line)

  def to_link(self, rel: str) -> str:
    """
    Write a repo-relative path the way the catalog writes its link targets: relative to the catalog's directory.

    The inverse of `to_rel`; symbolic links are resolved on both the repository root and the catalog's directory.

    Guarantees:
      - `to_rel` of the returned link names `rel` again, for any `rel` inside the repository.

    Args:
      rel: Repo-relative POSIX path of a file.

    Returns:
      The POSIX link target relative to the catalog's directory.
    """

    # Contract:
    # `to_rel` of the returned link names `rel` again for any `rel` inside the repository, so a path printed in
    # this form and copied back is read as the same file.

    # both ends are taken with symbolic links resolved, the same way `to_rel` takes them
    target = os.path.realpath(Path(os.path.realpath(self.repo)) / rel)
    return Path(os.path.relpath(target, os.path.realpath(self.base))).as_posix()

  def to_rel(self, link: str) -> str | None:
    """
    Express a link target written the catalog's way as a repo-relative path.

    The inverse of `to_link`; the target is taken from the catalog's directory only, with symbolic links resolved.

    Args:
      link: A link target relative to the catalog's directory.

    Returns:
      The repo-relative POSIX path, or `None` when the target lies outside the repository.
    """
    return self._link_to_rel(self.repo, self.base, link)

  @staticmethod
  def _link_to_rel(repo: Path, base: Path, link: str) -> str | None:
    """
    Express a catalog link target as a repo-relative path.

    Args:
      repo: Repository root.
      base: Directory the link is relative to: the catalog's own.
      link: The link target as the catalog writes it.

    Returns:
      The repo-relative POSIX path, or `None` when the target lies outside the repository.
    """
    # the target and the root are both taken with symbolic links resolved, as `to_repo_rel` takes node paths
    target = os.path.realpath(Path(os.path.realpath(base)) / link)
    rel = Path(os.path.relpath(target, os.path.realpath(repo))).as_posix()
    return None if rel.startswith("../") or rel == ".." else rel


# ----------------------------------------------------------------------------------------
class BriefNode(NamedTuple):
  """
  One node's part of a curation brief.

  Attributes:
    node_path: Absolute path of the node.
    text: The node's computed chunk of the brief; it never holds the text of the node file.
    state: `work` for a node the expert decides, `skipped` for a node no longer on disk, `transient` for a link node
      whose shortlist could not be computed, `applied` for a node an earlier run of the job already applied.
    embedded_chars: Length in characters of the node file's text as the runtime embeds it; 0 for a node not on disk.
  """

  # Absolute path of the node
  node_path: str
  # The node's computed chunk of the brief
  text: str
  # Whether the node is decided, skipped, waits for a retry, or was applied already
  state: str
  # Length of the node file's text as the runtime embeds it
  embedded_chars: int


# ----------------------------------------------------------------------------------------
class BriefParts(NamedTuple):
  """
  A curation brief split into the part every node shares and each node's own chunk.

  Attributes:
    shared: The part printed once per job.
    nodes: The chunk of every node of the job, in request order.
  """

  # The part printed once per job
  shared: str
  # One chunk per node of the job
  nodes: list[BriefNode]


# ----------------------------------------------------------------------------------------
class CurationBrief:
  """
  The computed part of a `wiki.curator` job's input, printed from the tree as it stands.

  It splits into one part every node of the job shares and one chunk per node, so a caller can measure a batch by
  its parts. The job's request and the text of each node file reach the expert beside it and are never repeated
  in it.

  Attributes:
    STATE_WORK: State of a node the expert decides.
    STATE_SKIPPED: State of a node no longer on disk.
    STATE_TRANSIENT: State of a link node whose shortlist could not be computed.
    STATE_APPLIED: State of a node an earlier run of the job already applied.
    CURRENT_LINK_MARK: The mark printed above a candidate that is a current See-also target of the node.
  """

  # The four states of a node in a brief
  STATE_WORK      = "work"
  STATE_SKIPPED   = "skipped"
  STATE_TRANSIENT = "transient"
  STATE_APPLIED   = "applied"

  # Mark of a candidate that is a current See-also target of the node
  CURRENT_LINK_MARK = "(current link of this node)"

  # Request keys the brief reads
  _KEY_KIND          = "kind"
  _KEY_SCOPE_ID      = "scope_id"
  _KEY_NODES         = "nodes"
  _KEY_NODE_PATH     = "node_path"
  _KEY_PINS          = "pins"
  _KEY_CANDIDATES    = "candidates"
  _KEY_TOPICS_PATH   = "topics_path"

  # Pin keys whose values are paths, printed the way the catalog writes its link targets
  _PIN_PATH_KEYS = ( "pinned_links", "unrelated_links" )

  # The one curation kind whose nodes carry a shortlist
  _KIND_LINK = "link"

  # File suffix of a recorded shortlist
  _SHORTLIST_SUFFIX = ".json"

  def __init__(self,
               *,
               repo: Path,
               request: dict,
               applied: frozenset[str] = frozenset(),
               shortlist_dir: Path | None = None) -> None:
    """
    Prepare the brief of one job.

    Args:
      repo: Repository root.
      request: The job's request, in the batch form or the older one-node form.
      applied: Keys (`compute_node_key`) of the nodes an earlier run of the job already applied; their chunks
        say so and carry nothing to decide.
      shortlist_dir: Directory a recomputed shortlist is recorded in, one file per node, so the apply checks the
        same set; `None` records nothing.
    """
    # what the brief is printed from
    self._repo = repo
    self._request = request
    self._applied = applied
    self._shortlist_dir = shortlist_dir

  def build(self) -> BriefParts:
    """
    Assemble the brief from the tree as it stands.

    Guarantees:
      - There is exactly one chunk per node `find_all_nodes` returns, in the same order, whatever the node's state.
      - A chunk never holds the text of its node file; `embedded_chars` gives that text's length.

    Returns:
      The shared part and the chunk of every node, in request order.

    Raises:
      RuntimeError: When the language cannot be resolved through the core CLI.
      OSError: When a node on disk, the catalog or a recorded shortlist cannot be read, or a shortlist cannot be
        recorded.
      UnicodeError: When a node or the catalog is not valid UTF-8.
      ValueError: When a recorded shortlist is not valid JSON.
    """

    # Contract:
    # There is exactly one chunk per node `find_all_nodes` returns, in the same order, whatever the node's state, so
    # a caller holding the request's nodes pairs each with its chunk by position.

    # Contract:
    # A chunk never holds the text of its node file: that text reaches the expert as the file itself, and
    # `embedded_chars` gives its length, so a caller measures a job by the chunk plus that length.

    catalog = self._read_catalog()
    return BriefParts(
      shared = self._render_shared(),
      nodes = [ self._render_node(item, catalog) for item in self.find_all_nodes(self._request) ],
    )

  def render_shared(self) -> str:
    """
    Render the part of the brief every node of the job shares.

    Returns:
      The shared part, ending with a line break.

    Raises:
      RuntimeError: When the language cannot be resolved through the core CLI.
    """
    return self._render_shared() + _NL

  def render_node(self, node_path: str | Path) -> str:
    """
    Render the chunk of one node of the job.

    Guarantees:
      - The chunk is the one `build` holds for the node, followed by a line break.

    Args:
      node_path: Absolute or repo-relative path of the node.

    Returns:
      The node's chunk, ending with a line break.

    Raises:
      LookupError: When the request names no such node.
      OSError: When the node, the catalog or a recorded shortlist cannot be read, or a shortlist cannot be recorded.
      UnicodeError: When the node or the catalog is not valid UTF-8.
      ValueError: When a recorded shortlist is not valid JSON.
    """

    # Contract:
    # The chunk is the one `build` holds for the node, followed by a line break, so the size a caller measures on
    # `build` stays the size of what the expert is shown.

    key = self.compute_node_key(self._repo, node_path)
    for item in self.find_all_nodes(self._request):
      # the first entry naming the node is the node's
      if self.compute_node_key(self._repo, item.get(self._KEY_NODE_PATH, "")) == key:
        return self._render_node(item, self._read_catalog()).text + _NL
    raise LookupError(f"the job names no node {to_repo_rel(self._repo, node_path)}")

  @classmethod
  def find_all_nodes(cls, request: dict) -> list[dict]:
    """
    Return the nodes a request names.

    Guarantees:
      - A request without a `nodes` list reads as one node made of its top-level node path, pins and shortlist.

    Args:
      request: A job request, in the batch form or the older one-node form.

    Returns:
      The request's `nodes` entries; for a one-node request, one entry made of its node path, pins and shortlist.
    """

    # Contract:
    # A request without a `nodes` list reads as one node made of its top-level node path, pins and shortlist, so
    # the brief and the apply see the same nodes for a batch request and for an older one-node request.

    # a batch request lists its nodes
    listed = request.get(cls._KEY_NODES)
    if isinstance(listed, list):
      return [ entry for entry in listed if isinstance(entry, dict) ]

    # an older request names its one node at the top level
    single = { cls._KEY_NODE_PATH: request.get(cls._KEY_NODE_PATH, ""), cls._KEY_PINS: request.get(cls._KEY_PINS) }
    if cls._KEY_CANDIDATES in request:
      single[cls._KEY_CANDIDATES] = request[cls._KEY_CANDIDATES]
    return [ single ]

  @staticmethod
  def compute_node_key(repo: Path, node_path: str | Path) -> str:
    """
    Name the per-node marker files of a job.

    Guarantees:
      - A node gets one key however its path is spelled, absolute or repo-relative.

    Args:
      repo: Repository root.
      node_path: Absolute or repo-relative path of the node.

    Returns:
      The SHA-256 hex digest of the node's repo-relative POSIX path.
    """

    # Contract:
    # A node gets one key however its path is spelled, absolute or repo-relative, and the brief and the apply
    # both name the node's per-node files in the job directory by it, so both reach the same files.

    return hashlib.sha256(to_repo_rel(repo, node_path).encode(_ENCODING)).hexdigest()

  @staticmethod
  def find_current_targets(node_path: Path, catalog: CatalogLines) -> list[str]:
    """
    Return the node's current See-also targets that the catalog lists.

    Guarantees:
      - Only a current See-also target that the catalog lists is returned, repo-relative and sorted.

    Args:
      node_path: Absolute path of the node.
      catalog: The scope's catalog as it stands now.

    Returns:
      The repo-relative targets of the node's See-also section that have a catalog entry, sorted.
    """

    # Contract:
    # Only a current See-also target that the catalog lists is returned, repo-relative and sorted: the brief shows
    # exactly these to the judge, and the apply lets exactly these stand beyond the shortlist and the pins.

    # a target the catalog no longer lists has no current entry to be judged by
    return [ target for target in CurationBrief.find_all_targets(node_path, catalog)
             if catalog.find_line(target) is not None ]

  @staticmethod
  def find_all_targets(node_path: Path, catalog: CatalogLines) -> list[str]:
    """
    Return every current See-also target of the node, whether or not the catalog lists it.

    Args:
      node_path: Absolute path of the node.
      catalog: The scope's catalog, which names the repository the targets are made relative to.

    Returns:
      The repo-relative targets of the node's See-also section, sorted; empty for a file of no node type.
    """
    node = _nodes.node_for(node_path)

    # guard: a file of no node type carries no See-also section
    if node is None:
      return []

    # the section's raw link targets, as either node type stores them
    inner = node.see_also_inner if isinstance(node, _nodes.MarkdownNode) else _NL.join(node.see_also)
    return sorted({ CurationBrief.to_target_rel(catalog.repo, node_path, raw)
                    for raw in CurationBrief.find_raw_targets(inner or "") })

  @staticmethod
  def find_raw_targets(text: str) -> list[str]:
    """
    Return the markdown link targets of See-also text, as written.

    Args:
      text: One See-also item, or a whole section.

    Returns:
      Every `[text](target)` target, stripped, in order.
    """
    return [ match.group(1).strip() for match in _LINK_RE.finditer(text) ]

  @staticmethod
  def to_target_rel(repo: Path, node_path: Path, target: str) -> str:
    """
    Express a See-also link target of a node as a repo-relative path.

    Guarantees:
      - A target is named by the repo-relative path of the file the link reaches, resolved the way the node
        resolves its links.

    Args:
      repo: Repository root.
      node_path: Absolute path of the node the link stands in.
      target: The link target as written.

    Returns:
      The repo-relative path of the file the link reaches, found the way the node resolves its links; a target
      that reaches no file is taken against the node's own directory.
    """

    # Contract:
    # A target is named by the repo-relative path of the file the link reaches, resolved the way the node
    # resolves its links, so it compares equal to the paths of the shortlist and of the catalog.

    # a target that reaches a file is named as the wiki names every edge
    resolved = _nodes.resolve_see_also_target(target, node_path)
    base = resolved if resolved is not None else Path(os.path.normpath(node_path.parent / target))
    return to_repo_rel(repo, base)

  def _render_shared(self) -> str:
    """
    Render the part of the brief every node of the job shares.

    Returns:
      The heading and the language the job's prose is written in.

    Raises:
      RuntimeError: When the language cannot be resolved through the core CLI.
    """

    # Decision: the computed part repeats no field of the request — the kind, the scope, the axes, the values
    # already in use and a classify node's pins reach the expert in the request itself, which the runtime gives as
    # text, so each fact stands in one place. Only what is computed is printed here: the language, a link node's
    # pins in the catalog's spelling, its candidates' catalog entries, and a node's state.

    # the language is resolved from settings, never carried by the request
    return _NL.join([ "# Curation brief", f"language: {_explainers.resolve_language(self._repo)}" ])

  def _read_catalog(self) -> CatalogLines | None:
    """
    Read the scope's catalog for a link job.

    Returns:
      The catalog the request names, or `None` for a job of another kind or a request naming no catalog.
    """
    topics_path = self._request.get(self._KEY_TOPICS_PATH)

    # guard: only a link job is decided against the catalog
    if self._request.get(self._KEY_KIND) != self._KIND_LINK or not topics_path:
      return None
    return CatalogLines.read(Path(topics_path), self._repo)

  def _render_node(self, item: dict, catalog: CatalogLines | None) -> BriefNode:
    """
    Render one node's chunk.

    Args:
      item: The node's request entry.
      catalog: The scope's catalog for a link job; `None` for a classify job.

    Returns:
      The node's chunk with its state and the length of its file's text.
    """
    node_path = self._to_abs(item.get(self._KEY_NODE_PATH, ""))
    rel = to_repo_rel(self._repo, node_path)
    header = [ f"## Node: {rel}" ]

    # guard: a node removed since the dispatch is not decided
    if not node_path.is_file():
      skipped = _NL.join([ *header, f"node skipped: {rel} is not on disk" ])
      return BriefNode(str(node_path), skipped, self.STATE_SKIPPED, 0)

    # the node file reaches the expert as it stands, so its length is the size of that part of the input
    embedded_chars = len(node_path.read_text(encoding = _ENCODING))

    # guard: a node an earlier run of the job applied is not decided again
    if self.compute_node_key(self._repo, node_path) in self._applied:
      applied = _NL.join([ *header, f"node already applied: {rel} needs no decision" ])
      return BriefNode(str(node_path), applied, self.STATE_APPLIED, embedded_chars)

    # guard: a classify node has nothing computed beyond its heading
    if catalog is None:
      return BriefNode(str(node_path), _NL.join(header), self.STATE_WORK, embedded_chars)

    # a link node shows its pins in the catalog's spelling
    header.append(f"pins: {json.dumps(self._render_pins(item.get(self._KEY_PINS), catalog), ensure_ascii = False)}")
    shortlist = self._read_shortlist(item, node_path)

    # guard: without a shortlist the closed set is unknown, so the node waits for a retry
    if shortlist is None:
      return BriefNode(
        str(node_path), _NL.join([ *header, f"candidate recall failed: {rel} waits for a retry" ]),
        self.STATE_TRANSIENT, embedded_chars,
      )

    # a link node is decided against its candidates' catalog entries only
    chunk = _NL.join([ *header, "### Candidates", *self._render_candidates(node_path, shortlist, catalog) ])
    return BriefNode(str(node_path), chunk, self.STATE_WORK, embedded_chars)

  def _render_pins(self, pins: object, catalog: CatalogLines | None) -> object:
    """
    Return a node's pins as the brief prints them.

    Args:
      pins: The node's pins from its request entry.
      catalog: The scope's catalog for a link job; `None` for a classify job.

    Returns:
      The pins unchanged for a classify job or a node without pins; for a link job, each pinned and unrelated link
      list as paths written the way the catalog writes its link targets, so a pin path copied into a See-also link
      reads back as the pinned file.
    """

    # Domain(wiki.graph):
    # # How a pinned link is shown to a curator
    # A curator copies a link's address from what it is shown, and the address it copies is read from where the
    # catalog lies. A pinned link is therefore shown in the catalog's own spelling, the same one the catalog's
    # entries use, even when the catalog does not list the pinned node: the curator then links it exactly as it
    # links a listed one, and its address reaches the pinned node.

    # guard: a classify job or a node without pins has no link to print in the catalog's spelling
    if catalog is None or not isinstance(pins, dict):
      return pins
    printed = dict(pins)
    for key in self._PIN_PATH_KEYS:
      # a list keeps its strings; a code node's pins are one comma-separated string
      value = pins.get(key)
      raw = value if isinstance(value, list) else str(value or "").split(",")
      paths = [ str(entry).strip() for entry in raw if str(entry).strip() ]
      if key in pins:
        printed[key] = [ catalog.to_link(to_repo_rel(self._repo, path)) for path in paths ]
    return printed

  def _render_candidates(self, node_path: Path, shortlist: list[str], catalog: CatalogLines) -> list[str]:
    """
    Print a link node's candidates: its shortlist, then its current targets outside it.

    Args:
      node_path: Absolute path of the node.
      shortlist: The node's ranked shortlist of repo-relative paths.
      catalog: The scope's catalog as it stands now.

    Returns:
      The candidate lines: each catalog entry verbatim, a shortlist path the catalog does not list as its bare path,
      and every current target outside the shortlist under the current-link mark.
    """
    lines = [ catalog.find_line(path) or path for path in shortlist ]

    # a current target outside the shortlist is judged again by its entry as the catalog lists it now
    for target in self.find_current_targets(node_path, catalog):
      if target not in shortlist:
        lines.extend([ self.CURRENT_LINK_MARK, catalog.find_line(target) or target ])
    return lines

  def _read_shortlist(self, item: dict, node_path: Path) -> list[str] | None:
    """
    Return a link node's shortlist, recomputing it when the dispatch could not.

    Args:
      item: The node's request entry.
      node_path: Absolute path of the node.

    Returns:
      The shortlist the request carries; otherwise the one an earlier run recorded, or a freshly computed and
      recorded one; `None` when the recall fails again.
    """
    # the dispatch computed the shortlist
    shortlist = item.get(self._KEY_CANDIDATES)
    if isinstance(shortlist, list):
      return [ str(path) for path in shortlist ]

    # an earlier run of the job already recomputed it, and the apply checks against that record
    record = None
    if self._shortlist_dir is not None:
      record = self._shortlist_dir / f"{self.compute_node_key(self._repo, node_path)}{self._SHORTLIST_SUFFIX}"
    if record is not None and record.is_file():
      return [ str(path) for path in json.loads(record.read_text(encoding = _ENCODING)) ]

    # the recall runs again now, over the scope the request names
    try:
      scope_id = str(self._request.get(self._KEY_SCOPE_ID))
      cfg = _scope.ScopeResolver(repo = self._repo).load_scopes().get(scope_id) or {}
      shortlist = _candidates.CandidateFinder.from_default_sources(self._repo, cfg, scope_id) \
        .find_all_candidates(node_path)
    except (OSError, ValueError):
      return None

    # the recomputed shortlist is recorded so the apply checks the node against the same set
    if record is not None:
      record.parent.mkdir(parents = True, exist_ok = True)
      record.write_text(json.dumps(shortlist), encoding = _ENCODING)
    return shortlist

  def _to_abs(self, node_path: str | Path) -> Path:
    """
    Make a node path absolute.

    Args:
      node_path: Absolute or repo-relative node path.

    Returns:
      The absolute path; a relative one is taken against the repository root.
    """
    path = Path(node_path)
    return path if path.is_absolute() else self._repo / path


# ----------------------------------------------------------------------------------------
def to_repo_rel(repo: Path, node_path: str | Path) -> str:
  """
  Express a node path relative to the repository root.

  Args:
    repo: Repository root.
    node_path: Absolute or repo-relative node path.

  Returns:
    The repo-relative POSIX path; a path outside the repository keeps its `..` steps.
  """
  path = Path(node_path)
  absolute = path if path.is_absolute() else repo / path
  return Path(os.path.relpath(os.path.realpath(absolute), os.path.realpath(repo))).as_posix()
