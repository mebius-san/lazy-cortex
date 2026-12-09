"""
Candidate recall for lazycortex-wiki link curation.

`find-candidates` is the deterministic, non-LLM recall stage that feeds the
`candidates` shortlist of the curator's link request.  It narrows a scope to a
short shortlist of likely See-also targets so the curator judges a handful of
nodes instead of the whole catalog, and it offers the reverse lookup of the nodes
a given node attracts.

Cross-plugin Python import is forbidden, so this module reads node data through
the sibling `nodes` / `scope` bin-modules rather than reaching into core.
"""
from __future__ import annotations

import math
import re
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import nodes as _nodes  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import scope as _scope  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# ----------------------------------------------------------------------------------------
# Prefix that identifies wiki-owned topic tags on markdown nodes.
_WIKI_TAG_PREFIX = "wiki/"

# Sentinel score assigned to a force-included `pinned_links` target so it
# always survives the top-N cap regardless of any computed overlap score.
_PIN_SCORE = float("inf")

# Per-signal base weights for ContentCandidateSource.  Topic overlap weighs
# more than connector overlap, which weighs more than loose token overlap.
_W_TOPIC_BASE = 3.0
_W_CONNECTOR  = 2.0
_W_TOKEN      = 1.0

# Per-segment bonus added to a shared topic's base weight for each value-path
# segment beyond the first.  A shared `domain/coffee/hardware` (two value
# segments) outweighs a shared bare `domain/coffee` (one value segment).
_W_TOPIC_DEPTH_BONUS = 1.0

# Minimum token length kept when tokenising summary / connector text; shorter
# tokens are stop-word-like noise that inflate spurious overlap.
_MIN_TOKEN_LEN = 3

# Tokeniser: split on any run of non-alphanumeric characters.
_TOKEN_SPLIT_RE = re.compile(r"[\W_]+")

# Share of the graph signal each of its two measures carries; together they never exceed one shared topic.
_GRAPH_SHARE = 0.5
# Personalized PageRank over the See-also graph: the chance to follow a link rather than return to the target,
# and the number of power-iteration steps.
_PPR_DAMPING = 0.85
_PPR_STEPS = 20

# Markdown See-also list item: `- [text](path) — gloss` or `- [text](path)`.
_MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")



# ----------------------------------------------------------------------------------------
class BaseCandidateSource:
  """
  Abstract base for candidate-suggestion sources.

  A source inspects one target node against the rest of the scope and returns
  scored candidate targets.  A source contributes nothing by returning an empty
  list.

  Subclassing:
    - Override the suggestion method; the base raises `NotImplementedError`, so an
      un-overridden source is a hard error.
    - Key every returned candidate by its repo-relative POSIX path so the finder
      can merge scores across sources and match the operator pins.
    - Score candidates on a non-negative scale where a higher value means a
      stronger candidate.
  """

  def suggest(self,
              target: Path,
              others: list[Path]) -> list[tuple[str, float]]:
    """
    Return scored candidate targets for `target` drawn from `others`.

    Guarantees:
      - Every candidate is keyed by its repo-relative POSIX path, so the finder can merge scores coming from
        several sources and match them against the operator pins.
      - Scores lie on a non-negative scale where a higher value means a stronger candidate.

    Args:
      target: Absolute path of the node candidates are being found for.
      others: Absolute paths of every other node in the scope (the target
        itself is excluded by the caller before this method is invoked).

    Returns:
      List of `(repo-relative-posix-path, score)` tuples.  Paths are
      repo-relative POSIX strings; scores are non-negative floats where a
      higher value means a stronger candidate.  An empty list means the
      source has no opinion.

    Raises:
      NotImplementedError: Always, unless a subclass overrides this method.
    """

    # Contract:
    # A source MUST key every candidate it returns by that candidate's
    # repo-relative POSIX path, so the finder can merge scores coming from
    # several sources and match them against the operator pins.

    # Contract:
    # A source MUST score candidates on a non-negative scale where a higher
    # value means a stronger candidate.

    # an un-overridden source is a hard error
    raise NotImplementedError("BaseCandidateSource subclasses must implement suggest()")



# ----------------------------------------------------------------------------------------
class CandidateFinder:
  """
  Finder of a single ranked shortlist of link candidates for one node.

  Gives callers a bounded, best-first shortlist of the scope's nodes that a given node is most likely to link to,
  honouring the operator's pinned and unrelated link choices. The shortlist length and the scoring sources are
  chosen by the caller, so the recall stage can be tuned without changing the finder.

  Attributes:
    DEFAULT_TOP_N: Shortlist length a finder keeps when the caller names none; the job shortlist, the reverse
      lookup and the CLI's `--top-n` default all take it.
  """

  # Shortlist length when the caller names none — one value for the job shortlist, the reverse lookup and the CLI
  DEFAULT_TOP_N = 27

  def __init__(self,
               repo: Path,
               scope_cfg: dict,
               scope_id: str,
               *,
               sources: list[BaseCandidateSource],
               top_n: int = DEFAULT_TOP_N) -> None:
    """
    Initialise the finder for one scope.

    Args:
      repo: Absolute path to the repository root that owns the scope.
      scope_cfg: Scope-config dict (the value side of a `wiki.scopes` entry).
      scope_id: Scope identifier (carried for callers / diagnostics).
      sources: Ordered list of `BaseCandidateSource` instances to merge.
      top_n: Maximum number of candidate paths to return after ranking.
    """
    self._repo = repo
    self._scope_cfg = scope_cfg
    self._scope_id = scope_id
    self._sources = sources
    self._top_n = top_n
    self._resolver = _scope.ScopeResolver(repo = repo)


  def _to_rel(self, path: Path) -> str:
    """
    Return the repo-relative POSIX string for an absolute node path.

    Args:
      path: Absolute path under the repository root.

    Returns:
      Repo-relative POSIX path string; falls back to the resolved POSIX path
      when `path` is not under the repo root.
    """
    try:
      return path.resolve().relative_to(self._repo.resolve()).as_posix()
    except ValueError:
      # a path outside the repo root is emitted in its absolute posix form
      return path.resolve().as_posix()


  def _read_target_pins(self, target: Path) -> tuple[list[str], list[str]]:
    """
    Read the target node's `pinned_links` and `unrelated_links` pin paths.

    Pins are operator declarations stored on the node; both node types yield
    the same two plain string lists.

    Args:
      target: Absolute path of the node whose pins to read.

    Returns:
      `(pinned_links, unrelated_links)` — two lists of repo-relative path
      strings exactly as the operator wrote them.
    """
    node = _nodes.node_for(target)

    # guard: unrecognised file type carries no readable pins
    if node is None:
      return [], []
    return self._to_list(node.pinned_links), self._to_list(node.unrelated_links)


  def _to_list(self, value: list[str] | str) -> list[str]:
    """
    Normalise a pin value to a list of trimmed, non-empty strings.

    Markdown nodes expose pins as a list; code nodes expose them as a single
    comma-separated string.  Both shapes collapse to a clean string list.

    Args:
      value: Either a list of pin strings or one comma-separated string.

    Returns:
      List of trimmed, non-empty pin strings.
    """
    # a list keeps its non-blank items; a string is split on its commas first
    if isinstance(value, list):
      return [ item.strip() for item in value if item.strip() ]
    return [ part.strip() for part in value.split(",") if part.strip() ]


  @classmethod
  def from_default_sources(cls,
                           repo: Path,
                           scope_cfg: dict,
                           scope_id: str,
                           *,
                           top_n: int = DEFAULT_TOP_N) -> CandidateFinder:
    """
    Construct a finder composing the standard two-layer source stack.

    The standard stack pairs content-based recall with graph-based recall.

    Args:
      repo: Absolute path to the repository root.
      scope_cfg: Scope-config dict (the value side of a `wiki.scopes` entry).
      scope_id: Scope identifier (carried for callers / diagnostics).
      top_n: Maximum number of candidate paths to return after ranking.

    Returns:
      A `CandidateFinder` wired with the default source stack.
    """
    sources: list[BaseCandidateSource] = [
      ContentCandidateSource(repo),
      GraphCandidateSource(repo, scope_cfg),
    ]
    return cls(repo, scope_cfg, scope_id, sources = sources, top_n = top_n)


  def find_all_candidates(self, target: Path) -> list[str]:
    """
    Return the ranked, capped list of candidate paths for `target`.

    Scores every other scope node against `target` across the configured sources and
    ranks the result for the caller to use as a See-also shortlist.

    Guarantees:
      - Every `pinned_links` target on `target` survives the ranking and the top-N cap.
      - An `unrelated_links` target on `target` is excluded from the result unless it is also pinned in
        `pinned_links`; when a path is in both lists, the pin wins and the path is offered.
      - `target` is never offered as a candidate for itself, by scoring or by pinning.
      - The same scope and target always yield the same order: descending score, path
        as the tie-break.

    Args:
      target: Absolute path of the node to find candidates for.

    Returns:
      List of repo-relative POSIX candidate-path strings, at most `top_n` long.
      Empty when no candidate survives the pins and ranking.
    """

    # Domain(wiki.graph):
    # # Selecting link candidates
    # A node gets its link candidates in two passes: a cheap, fully predictable pre-selection first
    # narrows the whole scope down to a short list, and only then is each of those candidates judged on
    # the merits. The split exists because judging on the merits is expensive, while the scope may be
    # arbitrarily large.
    # Selection sums the scores of every closeness signal into a single weight per path, so a node that
    # matched on several signals at once outranks a node that matched on only one.
    # Operator decisions stand above the arithmetic and beat any weight: a pinned link is always in the
    # list and can never be crowded out by computed candidates, while a link marked unwanted is never
    # offered. Where one link is both pinned and marked unwanted, the pin wins and the link is
    # offered. A node is never a candidate for itself, neither by computation nor by pinning.
    # The result is truncated to a given number of best entries. On equal weight the node path decides
    # the order, so the same scope always yields the same list.

    # every scope node except the target itself is weighed as a candidate
    target_resolved = target.resolve()
    others = [
      node_path for node_path in self._resolver.find_all_nodes(self._scope_cfg)
      if node_path.resolve() != target_resolved
    ]

    # the target's own link and its operator pins constrain what may be suggested
    target_rel = self._to_rel(target)
    pinned, unrelated = self._read_target_pins(target)

    # merge scored suggestions across every source
    merged: dict[str, float] = {}
    for source in self._sources:
      for path, score in source.suggest(target, others):
        merged[path] = merged.get(path, 0.0) + score

    # Contract:
    # A node is NEVER offered as a candidate for itself, neither by scoring
    # nor by pinning.

    # Contract:
    # A path the target lists in `unrelated_links` is not offered as a
    # candidate for it unless the target also pins it in `pinned_links`;
    # when a path is in both lists, the pin wins and the path is offered.

    # drop the target itself and the unrelated_links blacklist
    merged.pop(target_rel, None)
    for blocked in unrelated:
      merged.pop(blocked, None)

    # Contract:
    # Every path the target lists in `pinned_links` is always present in the
    # result and can never be crowded out by a computed candidate.

    # force-include every pinned_links target with a sentinel score so it
    # outranks any computed candidate and always survives the top-N cap
    for pin in pinned:
      # guard: a pin that is the target itself is not a valid candidate
      if pin == target_rel:
        continue
      merged[pin] = _PIN_SCORE

    # Contract:
    # The same scope and target always yield the same ordered result: entries
    # rank by descending score, and the candidate path breaks a tie.

    # rank by descending score, tie-break by path, cap to top_n
    ranked = sorted(merged.items(), key = lambda entry: (-entry[1], entry[0]))
    return [ path for path, _ in ranked[ : self._top_n] ]



# ----------------------------------------------------------------------------------------
class _NodeFacetsRecord:
  """
  Lexical facets of one node used for content overlap scoring.

  Gives the content source one comparable bundle of a node's lexical signals to
  score against another node's.

  Attributes:
    rel_path: Repo-relative POSIX path of the node.
    topics: Bare `axis/value...` topic strings without the `wiki/` prefix.
    connectors: Normalised (lowercased, trimmed) connector phrases.
    tokens: Lowercased word tokens drawn from the node's summary and connectors.
  """

  def __init__(self,
               rel_path: str,
               topics: set[str],
               connectors: set[str],
               tokens: set[str]) -> None:
    """
    Initialise the facet bundle for one node.

    Args:
      rel_path: Repo-relative POSIX path of the node.
      topics: Bare `axis/value...` topic strings (no `wiki/` prefix).
      connectors: Normalised (lowercased, trimmed) connector phrases.
      tokens: Lowercased word tokens drawn from summary + connectors.
    """
    self.rel_path = rel_path
    self.topics = topics
    self.connectors = connectors
    self.tokens = tokens



# ----------------------------------------------------------------------------------------
class ContentCandidateSource(BaseCandidateSource):
  """
  Candidate source based on lexical content overlap.

  Suggests the scope nodes whose content overlaps lexically with the target's, scoring a stronger overlap
  higher.  Needs no existing See-also graph, so it works on the first pass right after classify.  A node
  with no overlap is not suggested.
  """

  def __init__(self,
               repo: Path,
               *,
               w_topic_base: float = _W_TOPIC_BASE,
               w_topic_depth_bonus: float = _W_TOPIC_DEPTH_BONUS,
               w_connector: float = _W_CONNECTOR,
               w_token: float = _W_TOKEN) -> None:
    """
    Initialise the content source with tunable per-signal weights.

    Args:
      repo: Absolute path to the repository root; used to render candidate keys
        as repo-relative POSIX paths so they merge with the finder's pin paths.
      w_topic_base: Weight for a shared topic at minimum depth (one value segment).
      w_topic_depth_bonus: Extra weight per value-path segment beyond the first.
      w_connector: Weight per shared (normalised) connector phrase.
      w_token: Weight per shared summary/connector word token.
    """
    self._repo = repo
    self._w_topic_base = w_topic_base
    self._w_topic_depth_bonus = w_topic_depth_bonus
    self._w_connector = w_connector
    self._w_token = w_token


  def _score_overlap(self, a: _NodeFacetsRecord, b: _NodeFacetsRecord) -> float:
    """
    Compute the total overlap score between two nodes' facets.

    Args:
      a: Facets of the target node.
      b: Facets of the candidate node.

    Returns:
      Sum of the topic, connector, and token signal contributions.
    """

    # Domain(wiki.graph):
    # # Content closeness of two nodes
    # While the scope holds no links at all, the kinship of two nodes can be judged only from their own
    # content. Kinship is assembled from three signals: a shared topic, a shared connecting phrase, and a
    # shared word taken from the short description or from a connecting phrase.
    # The signals are ordered by reliability and weighted accordingly: a shared topic weighs more than a
    # shared connecting phrase, and a shared connecting phrase more than a shared word. A topic is
    # declared by the author and is therefore weighty; a connecting phrase is declared too, but speaks of
    # the link rather than of the subject; an accidental word match is worth the least.
    # A shared topic is worth the more the deeper the matched value path runs: every segment beyond the
    # first adds a bonus on top of the base weight, because a narrow shared topic says far more about
    # kinship than a broad one.
    # Words shorter than three letters do not count: they are incidental noise that inflates false
    # matches. A node that matched on no signal at all does not become a candidate at all.

    return (
      self._score_topics(a.topics, b.topics)
      + self._score_connectors(a.connectors, b.connectors)
      + self._score_tokens(a.tokens, b.tokens)
    )


  def _score_topics(self, a: set[str], b: set[str]) -> float:
    """
    Score shared topics, weighting deeper shared value paths more heavily.

    Each shared `axis/value...` string contributes the base weight plus the
    depth bonus times the number of value segments beyond the first.  A shared
    `domain/coffee` (one value segment) scores the base; `domain/coffee/hardware`
    (two value segments) scores base + one depth bonus.

    Args:
      a: Bare topic strings of the target node.
      b: Bare topic strings of the candidate node.

    Returns:
      Total topic-overlap contribution.
    """
    total = 0.0
    for topic in a & b:
      # segment count: axis + value-path segments; depth = value segments - 1
      depth_extra = max(0, len(topic.split("/")) - 2)
      total += self._w_topic_base + self._w_topic_depth_bonus * depth_extra
    return total


  def _score_connectors(self, a: set[str], b: set[str]) -> float:
    """
    Score shared normalised connector phrases at a flat weight each.

    Args:
      a: Normalised connector phrases of the target node.
      b: Normalised connector phrases of the candidate node.

    Returns:
      `w_connector` times the number of shared connector phrases.
    """
    return self._w_connector * len(a & b)


  def _score_tokens(self, a: set[str], b: set[str]) -> float:
    """
    Score shared summary/connector word tokens at a small flat weight each.

    Args:
      a: Token bag of the target node.
      b: Token bag of the candidate node.

    Returns:
      `w_token` times the number of shared tokens.
    """
    return self._w_token * len(a & b)


  def _read_facets(self, path: Path) -> _NodeFacetsRecord | None:
    """
    Read one node and extract its topic / connector / token facets.

    The facets reflect the node's exact current state.  Topics are reduced to
    bare `axis/value...` strings; connectors are lowercased and trimmed; tokens
    are drawn from the summary and connector text.

    Args:
      path: Absolute path of the node to read.

    Returns:
      A `_NodeFacetsRecord` bundle, or `None` when the file type is unrecognised.
    """

    # Decision: read the node file itself, not its entry in topics.md — the facets must reflect the node as it
    # stands now, while the catalog reflects the last index build

    # the node type that owns the file's managed regions
    node = _nodes.node_for(path)

    # guard: unrecognised file type — no facets
    if node is None:
      return None

    # the two node types expose the same facets under different accessors
    if isinstance(node, _nodes.MarkdownNode):
      topics = { self._strip_prefix(tag) for tag in node.wiki_tags }
      summary = node.wiki_summary or ""
    else:
      # code-node topics are already bare `axis/value` strings
      topics = set(node.topics)
      summary = node.summary or ""

    # case-fold the connectors and pool their words with the summary's for token overlap
    connectors = { phrase.strip().lower() for phrase in node.connectors if phrase.strip() }
    tokens = self._tokenise(summary)
    for conn in node.connectors:
      tokens |= self._tokenise(conn)

    # one comparable bundle per node — the scorer works on nothing else
    return _NodeFacetsRecord(
      rel_path = self._to_rel(path),
      topics = topics,
      connectors = connectors,
      tokens = tokens,
    )


  def _strip_prefix(self, tag: str) -> str:
    """
    Strip the leading `wiki/` prefix from a markdown topic tag.

    Args:
      tag: A tag string that may start with `wiki/`.

    Returns:
      The tag without the `wiki/` prefix, or the input unchanged when absent.
    """
    # a tag without the wiki prefix is returned as-is
    if not tag.startswith(_WIKI_TAG_PREFIX):
      return tag
    return tag[len(_WIKI_TAG_PREFIX):]


  def _tokenise(self, text: str) -> set[str]:
    """
    Split `text` into a set of lowercased word tokens above the length floor.

    Args:
      text: Free-form summary or connector text.

    Returns:
      Set of lowercased alphanumeric tokens at least `_MIN_TOKEN_LEN` long.
    """
    return {
      tok
      for tok in _TOKEN_SPLIT_RE.split(text.lower())
      if len(tok) >= _MIN_TOKEN_LEN
    }


  def _to_rel(self, path: Path) -> str:
    """
    Return the repo-relative POSIX string for an absolute node path.

    The candidate key MUST match the finder's pin / target keys, which are
    repo-relative, so the finder can merge scores and apply pins correctly.

    Args:
      path: Absolute path of the node.

    Returns:
      Repo-relative POSIX path string; falls back to the resolved POSIX path
      when `path` is not under the repo root.
    """
    try:
      return path.resolve().relative_to(self._repo.resolve()).as_posix()
    except ValueError:
      # a path outside the repo root is emitted in its absolute posix form
      return path.resolve().as_posix()


  # ----- BaseCandidateSource

  def suggest(self,
              target: Path,
              others: list[Path]) -> list[tuple[str, float]]:
    """
    Score `others` against `target` by topic / connector / token overlap.

    Guarantees:
      - Honours the `BaseCandidateSource.suggest` contract: candidates are keyed by repo-relative POSIX path and
        scored on a non-negative scale where a higher value means a stronger candidate.

    Args:
      target: Absolute path of the node candidates are being found for.
      others: Absolute paths of every other node in the scope.

    Returns:
      List of `(repo-relative-posix-path, score)` tuples for every other node
      with a strictly positive overlap score; nodes with zero overlap are omitted.
    """
    target_facets = self._read_facets(target)

    # guard: target has no readable facets — no overlap can be computed
    if target_facets is None:
      return []

    # keep only the nodes that share at least one signal with the target
    out: list[tuple[str, float]] = []
    for other in others:
      facets = self._read_facets(other)

      # guard: unreadable node — contributes nothing
      if facets is None:
        continue

      # how strongly the node overlaps with the target across every signal
      score = self._score_overlap(target_facets, facets)

      # a node with no overlap on any signal is not a candidate
      if score <= 0.0:
        continue
      out.append((facets.rel_path, score))
    return out



# ----------------------------------------------------------------------------------------
class GraphCandidateSource(BaseCandidateSource):
  """
  Candidate source based on link prediction over the See-also graph.

  Suggests scope nodes likely to be linked from a target node, predicted from the
  See-also links that already connect the scope's nodes.

  Notes:
    - Reads every node of the scope once, on the first suggestion, and reuses that reading afterwards.
  """

  def __init__(self, repo: Path, scope_cfg: dict) -> None:
    """
    Initialise the graph source for one scope.

    Args:
      repo: Absolute path to the repository root.
      scope_cfg: Scope-config dict (the value side of a `wiki.scopes` entry).
    """
    self._repo = repo
    self._scope_cfg = scope_cfg
    self._resolver = _scope.ScopeResolver(repo = repo)

    # the undirected See-also graph of the scope, built on first use
    self._neighbours: dict[str, set[str]] | None = None


  def _parse_md_links(self, inner: str | None) -> set[str]:
    """
    Parse markdown See-also list items into a set of link-target paths.

    Args:
      inner: The inner content of the `# See also` marker section, or
        `None` when the section is absent.

    Returns:
      Set of paths from the `[text](path)` markdown links found in `inner`.
    """
    # guard: no See-also section — no outgoing edges
    if not inner:
      return set()
    return { match.group(1).strip() for match in _MD_LINK_RE.finditer(inner) }


  def _parse_code_links(self, items: list[str]) -> set[str]:
    """
    Parse code See-also items (`path — gloss`) into a set of link-target paths.

    Args:
      items: The `see-also` items from a code node's `<wiki>` block.

    Returns:
      Set of bare paths — each item's leading token before the first em-dash
      or whitespace gloss separator.
    """
    out: set[str] = set()
    for item in items:
      stripped = item.strip()

      # guard: empty item — skip
      if not stripped:
        continue

      # the bare path runs up to the first em-dash gloss separator (or end)
      path = stripped.split(" — ", 1)[0].strip()

      # a plain space-hyphen gloss survives the split above — keep only the first token
      path = path.split()[0] if path else ""
      if path:
        out.add(path)
    return out


  def _to_rel(self, path: Path) -> str:
    """
    Return the repo-relative POSIX string for an absolute node path.

    Args:
      path: Absolute path under the repository root.

    Returns:
      Repo-relative POSIX path string; falls back to the resolved POSIX path
      when `path` is not under the repo root.
    """
    try:
      return path.resolve().relative_to(self._repo.resolve()).as_posix()
    except ValueError:
      # a path outside the repo root is emitted in its absolute posix form
      return path.resolve().as_posix()


  def _parse_written_targets(self, node: _nodes.MarkdownNode | _nodes.CodeNode) -> set[str]:
    """
    Extract the See-also targets of one node as written, whatever form its items take.

    Args:
      node: A loaded `MarkdownNode` or `CodeNode`.

    Returns:
      Set of target paths as written: the path of every `[text](path)` link, and the leading path of a code
      node's item that carries no such link.
    """
    # a markdown node keeps every target as a link
    if isinstance(node, _nodes.MarkdownNode):
      return self._parse_md_links(node.see_also_inner)

    # a code node's item is a link as the wiki writes it, or a bare path with a gloss
    written: set[str] = set()
    for item in node.see_also:
      links = { match.group(1).strip() for match in _MD_LINK_RE.finditer(item) }
      written |= links or self._parse_code_links([ item ])
    return written


  def _load_neighbours(self) -> dict[str, set[str]]:
    """
    Return the undirected See-also graph of the scope, each link counted in both directions.

    Returns:
      Dict mapping every scope node's repo-relative POSIX path to the set of nodes it is linked with, in either
      direction; a link target that is not a scope node is left out.
    """
    # opt: built once per source — correct while the scope's files stay unchanged for the source's one finder run
    if self._neighbours is not None:
      return self._neighbours

    # every scope node of a recognised type is a vertex, linked or not, with the targets it names
    root = self._repo.resolve()
    targets: dict[str, set[str]] = {}
    for node_path in self._resolver.find_all_nodes(self._scope_cfg):
      node = _nodes.node_for(node_path)

      # guard: an unrecognised file type is no vertex
      if node is None:
        continue

      # the node each written target names: the file the wiki's own resolution finds, from the node's folder
      # first and then from wider surroundings, within the repository the source was built for
      found = (
        _nodes.resolve_see_also_target(raw, node_path, repo = root) for raw in self._parse_written_targets(node)
      )
      targets[self._to_rel(node_path)] = { self._to_rel(path) for path in found if path is not None }

    # a link counts in both directions; one out of the scope, or to the node itself, connects nothing
    neighbours: dict[str, set[str]] = { rel: set() for rel in targets }
    for rel, named in targets.items():
      for linked in named:
        # guard: a link out of the scope, or to the node itself, connects nothing
        if linked not in targets or linked == rel:
          continue
        neighbours[rel].add(linked)
        neighbours[linked].add(rel)
    self._neighbours = neighbours
    return neighbours


  def _compute_reach(self, neighbours: dict[str, set[str]], start: str) -> dict[str, float]:
    """
    Measure how often each node is reached by following links outward from one node and returning to it.

    Args:
      neighbours: The undirected See-also graph.
      start: The node every walk starts from and returns to.

    Returns:
      Dict mapping each reached node to its share of the walk; the shares of all nodes sum to at most one.
    """
    # the walk starts at the target, then keeps spreading along the links and restarting
    reach: dict[str, float] = { start: 1.0 }
    for _step in range(_PPR_STEPS):
      spread: dict[str, float] = { start: 1.0 - _PPR_DAMPING }
      for node, mass in reach.items():
        linked = neighbours[node]

        # guard: a node with no links passes nothing on
        if not linked:
          continue
        share = _PPR_DAMPING * mass / len(linked)
        for other in linked:
          spread[other] = spread.get(other, 0.0) + share
      reach = spread
    return reach


  # ----- BaseCandidateSource

  def suggest(self,
              target: Path,
              others: list[Path]) -> list[tuple[str, float]]:
    """
    Return graph-based candidate suggestions for `target`.

    Guarantees:
      - Honours the `BaseCandidateSource.suggest` contract: candidates are keyed by repo-relative POSIX path and
        scored on a non-negative scale where a higher value means a stronger candidate.

    Args:
      target: Absolute path of the node candidates are being found for.
      others: Absolute paths of every other node in the scope.

    Returns:
      List of `(repo-relative-posix-path, score)` tuples for the nodes predicted
      to be linked from `target`; a higher score means a stronger candidate.
    """

    # Domain(wiki.graph):
    # # Predicting links from the links already made
    # The See-also links the curators have already placed say which nodes belong together, so they predict the
    # links still missing. A link counts in both directions: two nodes are neighbours when either links to the
    # other. A link whose target is not a node of the scope connects nothing.
    # Two measures are taken for every other node of the scope. The first counts the neighbours the two nodes
    # share, and a shared neighbour that has few links of its own counts for more than a shared neighbour that
    # links to everything, so a hub does not make everything look related. The second follows the links outward
    # from the node in question, returning to it again and again, and measures how often each other node is
    # reached; it sees nodes a few steps away that share no neighbour with it.
    # Each measure carries half of the graph signal. The shared-neighbour measure grows towards its half without
    # reaching it; the reach measure is taken relative to the best-reached node, which gets the whole half. The
    # whole graph signal therefore never weighs more than one topic two nodes share, so the graph raises and adds
    # candidates but never outweighs two shared topics. A node the graph relates to the target is offered even
    # when the two have nothing in common by content, and a node with no links gets no graph candidates at all.

    neighbours = self._load_neighbours()
    start = self._to_rel(target)

    # guard: a target with no links gives the graph nothing to predict from
    if not neighbours.get(start):
      return []

    # both measures over the whole scope, then one bounded score per offered node
    reach = self._compute_reach(neighbours, start)
    best_reach = max(( value for node, value in reach.items() if node != start ), default = 0.0)
    scored: list[tuple[str, float]] = []
    for rel in sorted({ self._to_rel(other) for other in others }):
      # guard: the target itself and a node outside the graph are never graph candidates
      if rel == start or rel not in neighbours:
        continue

      # shared neighbours, each weighed down by how many links it has itself
      shared = sum(
        1.0 / math.log(len(neighbours[common])) for common in neighbours[start] & neighbours[rel]
        if len(neighbours[common]) > 1
      )

      # the shared-neighbour half grows towards its share without reaching it
      signal = _GRAPH_SHARE * shared / (shared + 1.0)

      # the reach half is taken relative to the best-reached node
      if best_reach > 0.0:
        signal += _GRAPH_SHARE * reach.get(rel, 0.0) / best_reach

      # a node the graph does not relate to the target is not offered
      if signal > 0.0:
        scored.append(( rel, _W_TOPIC_BASE * signal ))
    return scored



# ----------------------------------------------------------------------------------------
class BackCandidateFinder:
  """
  Reverse-direction candidate finder for the nodes a given node attracts.

  Where `CandidateFinder` answers which nodes a given node is most likely to link to, this finder answers which
  nodes would rank the given node among their own top-N candidates — the nodes that should consider linking to
  it. It names the nodes that must revisit their links when a node appears or its appearance in the catalog
  changes, so that the whole scope need not be re-linked.

  Notes:
    - Cost grows with the number of nodes in the scope; no LLM dispatch is involved.
  """

  def __init__(self,
               repo: Path,
               scope_cfg: dict,
               scope_id: str,
               *,
               top_n: int = CandidateFinder.DEFAULT_TOP_N) -> None:
    """
    Initialise the back-candidate finder for one scope.

    Args:
      repo: Absolute path to the repository root that owns the scope.
      scope_cfg: Scope-config dict (the value side of a `wiki.scopes` entry).
      scope_id: Scope identifier (carried for diagnostics / dispatch payloads).
      top_n: Top-N cap passed through to the inner `CandidateFinder` when
        computing each other node's candidate shortlist; a candidate's
        appearance in that top-N is what qualifies the other node as attracted.
    """
    self._repo = repo
    self._scope_cfg = scope_cfg
    self._scope_id = scope_id
    self._top_n = top_n
    self._resolver = _scope.ScopeResolver(repo = repo)


  def _to_rel(self, path: Path) -> str:
    """
    Return the repo-relative POSIX string for an absolute node path.

    Args:
      path: Absolute path under the repository root.

    Returns:
      Repo-relative POSIX path string; falls back to the resolved POSIX path
      when `path` is not under the repo root.
    """
    try:
      return path.resolve().relative_to(self._repo.resolve()).as_posix()
    except ValueError:
      # a path outside the repo root is emitted in its absolute posix form
      return path.resolve().as_posix()


  def find_all_attractors(self, target: Path) -> list[str]:
    """
    Return the set of scope nodes for which `target` is a top-N candidate.

    Guarantees:
      - A node whose `unrelated_links` blacklists `target` is excluded from the result unless that node also
        pins `target` in `pinned_links`; when `target` is in both lists, the pin wins and the node is included.
      - A node that pins `target` in `pinned_links` is always included in the result.
      - `target` is never reported as attracted to itself.
      - The result is in ascending order of repo-relative POSIX path, so the same scope and target always yield
        the same list.

    Args:
      target: Absolute path of the newly-added / re-classified node whose
        attractors are being sought.

    Returns:
      Sorted list of repo-relative POSIX path strings, naming every scope
      node Y whose top-N candidates contain the target. Empty when nothing
      attracts the target.
    """

    # Domain(wiki.graph):
    # # Reverse attraction of a node
    # Wiki links are directed, and there is no symmetry between the directions: a node that another node
    # counts among its best candidates may well not return the favour.
    # The reverse set therefore matters too — the scope nodes for which a given node itself ranks among
    # the best candidates. That is the set of nodes which must revisit their links when the node appears
    # or its appearance in the catalog changes: relinking touches not the whole scope, but only those the
    # new node has actually attracted.
    # The reverse set is computed by the same rules as the forward one, so operator pins and exclusions
    # apply in it exactly as they do there, including the case of a link that a node both pins and
    # marks unwanted: the pin wins, and the node is reported as attracted.

    # Contract:
    # A node is NEVER reported as attracted to itself.

    # Contract:
    # A node that pins the target in `pinned_links` is always reported as
    # attracted to it.

    # Contract:
    # A node that lists the target in `unrelated_links` is not reported as
    # attracted to it unless that node also pins the target in `pinned_links`;
    # when the target is in both lists, the pin wins and the node is reported.

    # one forward finder serves every scope node: its inputs are the same for each of them
    finder = CandidateFinder.from_default_sources(
      self._repo, self._scope_cfg, self._scope_id, top_n = self._top_n,
    )

    # walk every scope node and collect the ones attracted to the target
    target_resolved = target.resolve()
    target_rel = self._to_rel(target)
    attracted: list[str] = []
    for other in self._resolver.find_all_nodes(self._scope_cfg):
      # the target itself is never reported as attracted to itself
      if other.resolve() == target_resolved:
        continue

      # a node whose top-N lacks the target is not attracted
      if target_rel not in finder.find_all_candidates(other):
        continue
      attracted.append(self._to_rel(other))

    # Contract:
    # The attractors are returned in ascending order of their repo-relative POSIX paths,
    # so the same scope and target always yield the same list.

    # the attractors in path order, so the same scope always yields the same list
    attracted.sort()
    return attracted
