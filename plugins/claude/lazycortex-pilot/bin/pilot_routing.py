"""
The routing of a request: the grammar of its `# Routing` section, and the `routing-fold` verb.

The section carries the router's decision, as prose or as a `<!-- routing-decision ... -->` block, and the questions
the router asks the operator. The option the operator ticks is the decision, but only the block is applied, so the
verb moves every ticked routing line into that block, drops the block lines the operator's choice overrides, and
retires the answered question. Nothing is committed.
"""
from __future__ import annotations

from typing import NamedTuple

import argparse
import json
import re
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Mapping


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The heading of a request's routing section.
ROUTING_H1 = "# Routing"
# The heading line that opens a request's routing section, matched whole.
_ROUTING_HEADING_RE = re.compile(r"^# Routing\s*$")
# Any H1 heading line, the one that ends the routing section.
_H1_RE = re.compile(r"^# \S")
# The opening and closing markers of the routing-decision block.
_DECISION_OPEN = "<!-- routing-decision"
_DECISION_CLOSE = "-->"
_DECISION_RE = re.compile(rf"(?s){re.escape(_DECISION_OPEN)}\s*(.*?)\s*{re.escape(_DECISION_CLOSE)}")
# The prose verdict on a request's class.
_CLASS_RE = re.compile(r"(?im)\bclass\b\s*[:|]\s*\**\s*`?([a-z][a-z-]*)`?")
# The classes that describe the shape of a request; every kind of asset is a class beside them.
_META_CLASSES = frozenset({ "task", "spec", "plan", "feedback", pilot_keys.CLASS_UNKNOWN })
# A wikilink; captures its target.
_WIKILINK_RE = re.compile(r"\[\[([^\]|]+?)(?:\|[^\]]*?)?\]\]")
# A backticked path after the word spawn; captures the path.
_SPAWN_PATH_RE = re.compile(r"(?im)\bspawn\b[^\n]*?`([^`\s]+/[a-z][a-z0-9_-]*/[a-z][a-z0-9-]*)`")

# The verbs of a decision line.
_SPAWN = "spawn"
_ATTACH = "attach"
_REFERENCE = "reference"
_SPAWN_PRODUCT = "spawn-product"
_REQUEST = "request"
# The fields of a decision line.
_KEY_FIELD = "key"
_PATH_FIELD = "path"
_PRODUCT_FIELD = "product"
_TARGETS_FIELD = "targets"
_DROP_FIELD = "drop"
_NAME_FIELD = "name"
_FIELD_SEP = "="
_LIST_SEP = ","
# The separator between a decision and its description, which nothing consumes.
_DESCRIPTION_SEP = "::"
# The shape of the name a decision may give the request.
_NAME_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# The kind whose spawn may cascade onto existing assets.
_CHANGE_KIND = "change"

# The verbs a routing line opens with, each with the space that ends it.
_ROUTING_VERBS = ( "attach ", "spawn ", "reference ", "spawn-product " )
# The separator between an option's routing line and its consequence, when the line is not in backticks.
_CONSEQUENCE_SEP = " — "
# The backtick a routing line may be wrapped in.
_BACKTICK = "`"
# The owner-tag prefix of a section's first content line, which the section body handed to a writer leaves out.
_OWNER_TAG_PREFIX = "#expert/"

# The closing lines a routing question is signed with, each the callout's last quoted line: the router's own, and the
# coordinators' that routed requests before it, whose questions still stand in existing requests.
_QUESTION_SIGNATURES = frozenset({
    "> — pilot.router", "> — spec.catalog-coordinator", "> — spec.asset-coordinator",
})
# A `[!question]` callout's head line.
_QUESTION_HEAD_RE = re.compile(r"^>\s*\[!question\]")
# Any callout's head line.
_ANY_CALLOUT_HEAD_RE = re.compile(r"^>\s*\[!")
# An option line of a callout; captures its tick and its text.
_OPTION_LINE_RE = re.compile(r"^(?P<open>>\s*-\s*\[)(?P<tick>[^\]\n]*)(?P<close>\]\s*)(?P<text>.*)$")
# The tick character of a ticked option, compared case-insensitively.
_TICK = "x"
# A routing option attaching the request to an asset or a level document; captures the path from the settings root.
_ROUTING_ATTACH_RE = re.compile(r"^attach\s+(\S+)")
# A routing option spawning a change onto assets; captures the comma-separated targets.
_ROUTING_CHANGE_RE = re.compile(r"^spawn\s+change\s+\S+.*?\btargets=(\S+)")
# The `product=` field of a change-spawn routing option; captures the product key.
_ROUTING_PRODUCT_RE = re.compile(r"\bproduct=(\S+)")
# The characters an option's text may be wrapped in, stripped before it is read as a routing line.
_OPTION_WRAP = "` "
# The recommendation mark an option may open with, stripped before it is read as a routing line.
_RECOMMENDATION_MARK = "★"
# The prefix of an asset key whose product cannot be resolved, so it never equals a path.
_UNRESOLVED_PREFIX = "unresolved:"

# The settings section of the registered products, its own version entry, and the keys read from a product's record.
_PRODUCTS_SECTION = "products"
_VERSION_KEY = "_version"
_SPEC_PATH = "spec_path"
_ASSET_TYPES = "asset_types"
_DEFAULT_PATH = "default_path"

# Decision: the asset types every spec catalog knows are repeated here, each with the folder it lands in, not read
# from the specs plugin's own data file — no published command lists them, and one plugin never opens another's
# files

# the asset types every spec catalog knows, each with its folder
_SHIPPED_TYPES = {
    "feature": ".", "change": "changes", "bug": "bugs", "content": ".", "research": ".", "release": "releases",
}
# The types of the level notes, which no decision ever spawns as an asset.
_LEVEL_ROLES = frozenset({ "product", "catalog" })


# ----------------------------------------------------------------------------------------
class RoutingError(ValueError):
  """
  Refusal of a decision whose line cannot be applied as written.

  The message quotes the line.
  """


# ----------------------------------------------------------------------------------------
class AssetTypes(NamedTuple):
  """
  The kinds of asset a decision may spawn.

  Attributes:
    names: The names of the kinds.
    folders: The folder names a kind can be read from, each with its kind.
  """

  # The names of the kinds
  names: frozenset[str]
  # The folder names a kind can be read from, each with its kind
  folders: dict[str, str]


# ----------------------------------------------------------------------------------------
class Product(NamedTuple):
  """
  A product a decision registers.

  Attributes:
    key: The product's key.
    path: The product's folder in the spec catalog.
  """

  # The product's key
  key: str
  # Its folder in the spec catalog
  path: str


# ----------------------------------------------------------------------------------------
class Spawn(NamedTuple):
  """
  An asset a decision creates.

  Attributes:
    kind: The asset's kind.
    slug: The asset's name.
    product: The product the asset lands in; None, the default, leaves the choice to the catalog.
    path: The folder under the product the asset lands in; empty, the default, for the kind's own.
    targets: The existing assets a change is designed onto; empty by default.
  """

  # The asset's kind
  kind: str
  # The asset's name
  slug: str
  # The product it lands in; None leaves the choice to the catalog
  product: str | None = None
  # The folder under the product it lands in; empty for the kind's own
  path: str = ""
  # The existing assets a change is designed onto
  targets: list[str] = []


# ----------------------------------------------------------------------------------------
class Attach(NamedTuple):
  """
  An existing asset or level document a decision hands the request to.

  Attributes:
    target: The document's path from the settings root.
    drop: The documents of the asset the attach deletes; empty by default.
  """

  # The document's path from the settings root
  target: str
  # The documents of the asset the attach deletes
  drop: list[str] = []


# ----------------------------------------------------------------------------------------
class Decision(NamedTuple):
  """
  Everything a request's routing section decides.

  Attributes:
    request_class: The class the section gives the request; None when it gives none.
    products: The products to register.
    spawns: The assets to create.
    attaches: The documents to hand the request to.
    references: The assets that already do what the request asks for.
    name: The name the request takes in the archive; None keeps its own.
    invalid_names: The names given that are no valid name, in the order they were met.
  """

  # The class the section gives the request; None when it gives none
  request_class: str | None
  # The products to register
  products: list[Product]
  # The assets to create
  spawns: list[Spawn]
  # The documents to hand the request to
  attaches: list[Attach]
  # The assets that already do what the request asks for
  references: list[str]
  # The name the request takes in the archive; None keeps its own
  name: str | None
  # The names given that are no valid name, in the order they were met
  invalid_names: list[str]

  @property
  def has_targets(self) -> bool:
    """
    Whether the decision registers, creates, attaches or references anything; a request without such is rejected.
    """
    return bool(self.products or self.spawns or self.attaches or self.references)


# ----------------------------------------------------------------------------------------
class _Line(NamedTuple):
  """
  One line of a routing-decision block, read into its parts.

  Attributes:
    verb: The verb, in lower case.
    words: The words after the verb, fields included.
    has_description: Whether the line carries a description.
    text: The line as written.
  """

  # The verb, in lower case
  verb: str
  # The words after the verb, fields included
  words: list[str]
  # Whether the line carries a description
  has_description: bool
  # The line as written
  text: str

  def field(self, name: str, skip: int) -> str:
    """
    Read one optional field, wherever it stands on the line.

    Args:
      name: The field's name.
      skip: The number of leading words that are positional.

    Returns:
      The field's value; empty when the line does not carry it.
    """
    prefix = f"{name}{_FIELD_SEP}"
    return next(( word[len(prefix):].strip() for word in self.words[skip:] if word.startswith(prefix) ), "")

  def list_field(self, name: str, skip: int) -> list[str]:
    """
    Read one optional field that holds a comma-separated list.

    Args:
      name: The field's name.
      skip: The number of leading words that are positional.

    Returns:
      The members, blank ones left out; empty when the line does not carry the field.
    """
    return [ part.strip() for part in self.field(name, skip).split(_LIST_SEP) if part.strip() ]


def load_asset_types(settings_root: Path | None = None) -> AssetTypes:
  """
  Read the kinds of asset a decision may spawn in a project.

  Args:
    settings_root: The directory holding `.claude/lazy.settings.json`; None answers with the kinds every catalog
      knows.

  Returns:
    The kinds every catalog knows together with those the project's products declare, less the level roles.

  Raises:
    ValueError: When the settings file exists and does not read as a JSON object.
  """
  # each product's own declarations lie over the shared ones, so a product may move a shared kind to another folder
  products = pilot_paths.read_section(settings_root, _PRODUCTS_SECTION) if settings_root is not None else {}
  folders: dict[str, str] = {}
  for record in [ record for record in products.values() if isinstance(record, dict) ] or [ {} ]:
    places = dict(_SHIPPED_TYPES)
    for kind, declaration in ( record.get(_ASSET_TYPES) or {} ).items():
      places[kind] = declaration.get(_DEFAULT_PATH) or places.get(kind) or kind

    # the first kind that claims a folder name keeps it, the shared kinds first
    for kind, folder in places.items():
      if kind not in _LEVEL_ROLES:
        folders.setdefault(folder, kind)
        folders.setdefault(kind, kind)
  return AssetTypes(names = frozenset({ *folders.values(), *_SHIPPED_TYPES }), folders = folders)


def product_roots(settings_root: Path) -> dict[str, str]:
  """
  Read each registered product's folder, the roots routing options are resolved against.

  Args:
    settings_root: The directory holding `.claude/lazy.settings.json`.

  Returns:
    Product key to its spec path from the settings root; empty when the settings cannot be read or register no
    product.

  Raises:
    pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
  """
  # an unreadable registry resolves no product, so change targets are compared by their own product and token
  try:
    products = pilot_paths.read_section(settings_root, _PRODUCTS_SECTION)
  except ValueError:
    return {}

  # a record names its folder from the content root, a routing line from the settings root
  content = pilot_paths.spec_content_root(settings_root).relative_to(settings_root)
  return {
      key: ( content / str(record[_SPEC_PATH]).strip("/") ).as_posix() for key, record in products.items()
      if key != _VERSION_KEY and isinstance(record, dict) and record.get(_SPEC_PATH)
  }


def parse_decision(body: str, types: AssetTypes | None = None) -> Decision:
  """
  Read what the routing section of a request decides.

  A line of the structured block that is no decision, or names a kind of asset the catalog does not know, is left
  out. A target named twice counts once.

  Args:
    body: The request's text below its frontmatter.
    types: The kinds of asset the decision may spawn; None admits the kinds every catalog knows.

  Returns:
    The decision; one with no targets when the text has no routing section.

  Raises:
    RoutingError: When a line that registers a product carries a field other than its key and its path.
  """

  # Domain(pilot.requests):
  # # Routing grammar — prose verdict versus structured decision
  # A request carries its routing decision in one of two grammars. The older one is prose an
  # operator wrote: a class verdict named anywhere in the routing section as the word class
  # followed by a colon or a bar and the class, and spawn or attach intents phrased as
  # sentences, recognised by the words they contain. The newer one is a structured decision block,
  # one decision per line, each naming a verb and its target with an optional human description.
  # When the structured block is present, its spawn and attach decisions are authoritative in full
  # and the prose describing them is not consulted — the block's vocabulary is
  # language-independent, while the prose markers are English only, so a vault authored in
  # another language can express a decision only through the block. The prose class verdict is
  # the one exception: it is read first and stands as the request's class unless the block's spawn
  # lines all name one kind of asset. In that case the decisions themselves
  # settle the class, being stronger evidence than a word somebody typed above them. Once a
  # decision has been applied, the routing section is removed
  # from the request outright: it is an instruction to the apply pass, not a record, and leaving it
  # behind would invite a second application of decisions already enacted.

  rows = body.split("\n")

  # guard: the request carries no routing section at all
  if (span := _section_span(rows)) is None:
    return Decision(None, [], [], [], [], None, [])

  # the prose class verdict, kept only when it names a known request class
  types = types or load_asset_types()
  classes = _META_CLASSES | types.names
  routing = "\n".join(rows[span[0]:span[1]])
  verdict = _CLASS_RE.search(routing)
  request_class = verdict.group(1).lower() if verdict and verdict.group(1).lower() in classes else None

  # guard: without the structured block the prose is the decision
  if (block := _DECISION_RE.search(routing)) is None:
    return Decision(request_class, [], _prose_spawns(routing, types), _prose_attaches(routing), [], None, [])

  # one uniform kind of the block's spawn lines settles the class
  lines = _read_lines(block.group(1))
  spawns = _read_spawns(lines, types)
  kinds = { spawn.kind for spawn in spawns }
  if len(kinds) == 1:
    request_class = kinds.pop()
  name, invalid_names = _read_name(lines)
  return Decision(
      request_class = request_class, products = _read_products(lines), spawns = spawns,
      attaches = _read_attaches(lines),
      references = list(dict.fromkeys(line.words[0] for line in lines if line.verb == _REFERENCE and line.words)),
      name = name, invalid_names = invalid_names,
  )


def _read_lines(block: str) -> list[_Line]:
  """
  Split a routing-decision block into its lines.

  Args:
    block: The text between the block's markers.

  Returns:
    Every line that holds a word before its description, a prose line included.
  """
  found: list[_Line] = []
  for raw in block.splitlines():
    head, separator, _description = raw.partition(_DESCRIPTION_SEP)
    if words := head.split():
      found.append(_Line(words[0].lower(), words[1:], bool(separator), raw.strip()))
  return found


def _read_spawns(lines: list[_Line], types: AssetTypes) -> list[Spawn]:
  """
  Read the assets a block creates.

  Args:
    lines: The block's lines.
    types: The kinds of asset a line may name.

  Returns:
    The assets in block order, each once; the first line naming an asset decides everything about it.
  """
  found: dict[tuple[str, str], Spawn] = {}
  for line in lines:
    # guard: a spawn names a kind and a slug in fixed places
    if line.verb != _SPAWN or len(line.words) < 2:
      continue
    kind, slug = line.words[0].lower(), line.words[1]

    # guard: a kind nobody declared creates nothing
    if kind not in types.names:
      continue

    # only a change is designed onto existing assets
    found.setdefault(( kind, slug ), Spawn(
        kind, slug, product = line.field(_PRODUCT_FIELD, 2) or None, path = line.field(_PATH_FIELD, 2),
        targets = line.list_field(_TARGETS_FIELD, 2) if kind == _CHANGE_KIND else [],
    ))
  return list(found.values())


def _read_attaches(lines: list[_Line]) -> list[Attach]:
  """
  Read the documents a block hands the request to.

  Args:
    lines: The block's lines.

  Returns:
    The documents in block order, each once; the first line naming a document decides what its attach deletes.
  """
  found: dict[str, Attach] = {}
  for line in lines:
    if line.verb == _ATTACH and line.words:
      found.setdefault(line.words[0], Attach(line.words[0], line.list_field(_DROP_FIELD, 1)))
  return list(found.values())


def _read_products(lines: list[_Line]) -> list[Product]:
  """
  Read the products a block registers.

  Args:
    lines: The block's lines.

  Returns:
    The products in block order, each key once. A line without its key, its path or its description names none.

  Raises:
    RoutingError: When a line carries a field other than the key and the path.
  """
  found: dict[str, Product] = {}
  for line in lines:
    # guard: the description is part of this line's grammar
    if line.verb != _SPAWN_PRODUCT or not line.has_description:
      continue

    # a field the grammar does not know is refused, never silently dropped
    fields: dict[str, str] = {}
    for word in line.words:
      name, separator, value = word.partition(_FIELD_SEP)
      if not separator or name not in ( _KEY_FIELD, _PATH_FIELD ):
        raise RoutingError(f"spawn-product line carries an unknown field '{word}': {line.text}")
      fields[name] = value.strip()

    # the first line of a key registers it
    key, path = fields.get(_KEY_FIELD, ""), fields.get(_PATH_FIELD, "")
    if key and path:
      found.setdefault(key, Product(key, path))
  return list(found.values())


def _read_name(lines: list[_Line]) -> tuple[str | None, list[str]]:
  """
  Read the name a block gives the request in the archive.

  Args:
    lines: The block's lines.

  Returns:
    The first valid name, or None, and the invalid ones met before it.
  """
  invalid: list[str] = []
  prefix = f"{_NAME_FIELD}{_FIELD_SEP}"
  for line in lines:
    # every other verb's line may carry a field of that name for itself
    for word in line.words if line.verb == _REQUEST else []:
      if word.startswith(prefix):
        name = word[len(prefix):]
        if _NAME_RE.fullmatch(name):
          return name, invalid
        invalid.append(name)
  return None, invalid


def _prose_spawns(routing: str, types: AssetTypes) -> list[Spawn]:
  """
  Read the assets a routing section creates in prose.

  Args:
    routing: The section's text below its heading.
    types: The kinds of asset the prose may name.

  Returns:
    The assets, each once, in the order the three spellings of a spawn are looked for.
  """
  # longest first, so a kind whose name extends another is never cut short by the shorter one
  kinds = "|".join(re.escape(kind) for kind in sorted(types.names, key = lambda name: ( -len(name), name )))
  pairs: list[tuple[str, str]] = []

  # a sentence that says spawn, a kind and a backticked slug
  pairs += [
      ( match.group(1).lower(), match.group(2) )
      for match in re.finditer(rf"(?im)\bspawn\b[^\n]*?\b({kinds})\b[^\n]*?`([a-z][a-z0-9-]*)`", routing)
  ]

  # a plain `<kind>: <slug>` line, its description tolerated and ignored
  pairs += [
      ( match.group(1).lower(), match.group(2) )
      for match in re.finditer(
          rf"(?im)^\s*(?:[-*]\s*)?(?:spawn[^\n:]*[:|]\s*)?({kinds})\s*[:|]\s*`?([a-z][a-z0-9-]*)`?\s*(?:::.*)?$",
          routing,
      )
  ]

  # a backticked path, whose folder above the slug names the kind; a folder no kind owns names nothing
  for match in _SPAWN_PATH_RE.finditer(routing):
    folder, slug = match.group(1).rstrip("/").split("/")[-2:]
    if (kind := types.folders.get(folder)) is not None:
      pairs.append(( kind, slug ))
  return [ Spawn(kind, slug) for kind, slug in dict.fromkeys(pairs) ]


def _prose_attaches(routing: str) -> list[Attach]:
  """
  Read the assets a routing section attaches the request to in prose.

  Args:
    routing: The section's text below its heading.

  Returns:
    The targets of the section's links to folder-notes, each once.
  """
  targets = [ match.group(1).strip() for match in _WIKILINK_RE.finditer(routing) ]

  # a folder-note is named like its folder, so its link ends with one name twice
  return [ Attach(target) for target in dict.fromkeys(targets)
           if len(parts := target.split("/")) >= 2 and parts[-1] == parts[-2] ]


def _attach_target(path: str) -> str:
  """
  Name what an attach routing option settles.

  Args:
    path: The repo-relative path the attach line names.

  Returns:
    The asset folder when the path is an asset's folder-note, named like its folder; the path itself otherwise, a
    level document or a folder named directly.
  """
  folder, _sep, name = path.rpartition("/")

  # a folder-note is named like the folder it opens, and that folder is the asset
  if name.endswith(pilot_keys.MD_SUFFIX) and name.removesuffix(pilot_keys.MD_SUFFIX) == folder.rpartition("/")[2]:
    return folder
  return path


def _default_product(roots: Mapping[str, str]) -> str | None:
  """
  Name the product a change-spawn that names none lands in.

  Args:
    roots: Product key to the product's spec path from the settings root.

  Returns:
    The alphabetically first product whose spec path no other product's encloses; the alphabetically first product
    when every one is enclosed; `None` for an empty mapping.
  """
  top = [
      key for key, path in roots.items()
      if not any(other != key and path.startswith(f"{root}/") for other, root in roots.items())
  ]
  return min(top or roots, default = None)


def routing_assets(option: str, roots: Mapping[str, str]) -> list[str] | None:
  """
  Name the assets a routing option settles, each as one comparable key.

  A change target is resolved against the spec path of its product, the `product=` one or else the default product.

  Args:
    option: The text of one option line, past its checkbox.
    roots: Product key to the product's spec path from the settings root.

  Returns:
    The repo-relative paths the option settles; a change target whose product has no known spec path is keyed by
    its product and token, so it equals only the same target of the same product. `None` when the option is not an
    attach or a change-spawn routing line.
  """
  text = option.strip().removeprefix(_RECOMMENDATION_MARK).strip(_OPTION_WRAP)

  # an attach names its target by a repo-relative path
  if attach := _ROUTING_ATTACH_RE.match(text):
    return [ _attach_target(attach.group(1).strip(_OPTION_WRAP)) ]

  # a change-spawn names its assets by paths relative to its product, the named one or the default
  if change := _ROUTING_CHANGE_RE.match(text):
    named = _ROUTING_PRODUCT_RE.search(text)
    product = named.group(1).strip(_OPTION_WRAP) if named else _default_product(roots)
    root = roots.get(product) if product is not None else None
    tokens = [ token.strip("/") for token in change.group(1).strip(_OPTION_WRAP).split(",") if token ]
    return [ f"{root}/{token}" if root else f"{_UNRESOLVED_PREFIX}{product}:{token}" for token in tokens ]
  return None


def ticks_contradict(options: list[str], roots: Mapping[str, str] | None = None) -> bool:
  """
  Judge whether the ticked options of one question contradict each other.

  Guarantees:
    - One ticked option, or none, never contradicts.
    - Routing options ticked once for each of several assets or level documents do not contradict; two ticked
      routing options that settle one asset do. A change target is resolved against its own product, the named one
      or the default, so the same relative path in two products is two assets.
    - A routing option opening with the recommendation mark `★` is the same routing option as without it.
    - The free-text row `other — my answer in prose below` is not a routing option: ticked alone it is an answer,
      ticked beside any other option it contradicts.
    - Any other pair of ticked options contradicts.

  Args:
    options: The texts of the question's ticked options, past their checkboxes.
    roots: Product key to the product's spec path from the settings root; `None` resolves no product.

  Returns:
    True when the ticks cannot all be applied, False otherwise.
  """

  # Contract:
  # One ticked option, or none, never contradicts. Routing options ticked for different assets, each asset resolved
  # against its own product, never contradict; two different options settling the same resolved asset always do.
  # A routing option opening with the recommendation mark `★` is the same routing option as without it.
  # The free-text row `other — my answer in prose below` is not a routing option: ticked alone it is an answer,
  # ticked beside any other option it always contradicts.
  # Any other pair of ticked options always contradicts.

  # Domain(pilot.requests):
  # # Contradicting ticks on a routing question apply nothing
  # The options of a question exclude one another, so a question the operator ticked more than once
  # carries no answer and none of its ticked options is applied. The one question whose options do not all exclude
  # one another is the routing question, which offers an attach and a change for each existing asset the request
  # touches: ticks on different assets are one answer per asset, while two ticks on the same asset contradict each
  # other and settle nothing.
  # The free-text row `other — my answer in prose below` is not a routing option. Ticked alone it is the operator's
  # answer in prose; ticked beside any other option, the routing question's options included, it contradicts that
  # option, because a prose answer and a chosen option cannot both stand. A routing option that opens with the
  # recommendation mark `★` is the same option as the one without the mark: the mark advises the
  # operator and changes neither which asset the option settles nor how it counts against another tick.

  # one tick or none is an answer, or no answer yet
  if len(options) < 2:
    return False
  assets = [ routing_assets(option, roots or {}) for option in options ]

  # a ticked option that is not a routing line makes every second tick a contradiction
  if any(named is None for named in assets):
    return True

  # routing ticks contradict only when two different options settle one asset
  seen: dict[str, int] = {}
  for index, named in enumerate(assets):
    for asset in set(named or ()):
      if seen.setdefault(asset, index) != index:
        return True
  return False


def _routing_line(option: str) -> str | None:
  """
  Read the routing line an option offers.

  Args:
    option: The option's text, past its checkbox.

  Returns:
    The routing line, or `None` when the option offers none.
  """
  text = option.strip().removeprefix(_RECOMMENDATION_MARK).strip()

  # a backticked span is the line itself; otherwise the line runs up to the consequence
  if text.startswith(_BACKTICK):
    line = text[1:].split(_BACKTICK, 1)[0]
  else:
    line = text.split(_CONSEQUENCE_SEP, 1)[0]
  line = " ".join(line.split())
  return line if line.startswith(_ROUTING_VERBS) else None


def _section_span(lines: list[str]) -> tuple[int, int] | None:
  """
  Locate the routing section among a text's lines; a heading quoted inside a fenced code block is none.

  Args:
    lines: The text's lines.

  Returns:
    The index of the first line below the heading and the index of the line that ends the section, or `None` when the
    text has no routing section.
  """
  # a line inside a fenced code block is code, never an edge of the section
  fenced = pilot_frontmatter.fenced_lines(lines)
  start = next(( index + 1 for index, line in enumerate(lines)
                 if not fenced[index] and _ROUTING_HEADING_RE.match(line) ), None)

  # guard: no routing section at all
  if start is None:
    return None
  end = next(( index for index in range(start, len(lines))
               if not fenced[index] and _H1_RE.match(lines[index]) ), len(lines))
  return start, end


def _question_end(lines: list[str], head: int) -> int:
  """
  Find where a callout that opens at `head` ends.

  Args:
    lines: The section's lines.
    head: The index of the callout's head line.

  Returns:
    The index of the first line past the callout.
  """
  end = head + 1
  while end < len(lines) and lines[end].startswith(">"):
    # guard: another callout's head ends this one
    if _ANY_CALLOUT_HEAD_RE.match(lines[end].strip()):
      break
    end += 1
  return end


def _answer(block_lines: list[str], roots: Mapping[str, str]) -> tuple[list[str], list[str]] | None:
  """
  Read the answer of one question, when it is a routing answer that can be folded.

  Args:
    block_lines: The callout's lines, its head included.
    roots: Product key to the product's spec path from the settings root.

  Returns:
    The ticked routing lines and the routing lines of every option, or `None` when the question is unsigned,
    unanswered, contradicted, or answered with something that is not a routing line.
  """
  quoted = [ line.strip() for line in block_lines[1:] if line.strip() != ">" ]

  # guard: only a question a coordinator signed is its answer to fold
  if not quoted or quoted[-1] not in _QUESTION_SIGNATURES:
    return None
  options = [ match for line in quoted if (match := _OPTION_LINE_RE.match(line)) ]
  # waiver: the named groups of `_OPTION_LINE_RE`, spelled once in the pattern itself
  ticked = [ match["text"] for match in options if match["tick"].strip().lower() == _TICK ]
  ticked_lines = [ _routing_line(text) for text in ticked ]

  # guard: no tick, a tick that offers no routing line, or ticks that contradict make no answer to fold
  if not ticked or None in ticked_lines or ticks_contradict(ticked, roots):
    return None
  # waiver: the named groups of `_OPTION_LINE_RE`, spelled once in the pattern itself
  offered = [ line for match in options if (line := _routing_line(match["text"])) is not None ]
  return [ line for line in ticked_lines if line is not None ], offered


def _block_span(lines: list[str]) -> tuple[int, int] | None:
  """
  Locate the routing-decision block among the section's lines.

  Args:
    lines: The section's lines.

  Returns:
    The index of the block's opening line and the index past its closing line, or `None` when there is no block.
  """
  start = next(( index for index, line in enumerate(lines) if line.strip().startswith(_DECISION_OPEN) ), None)

  # guard: the section holds no block
  if start is None:
    return None
  close = next(( index for index in range(start, len(lines)) if _DECISION_CLOSE in lines[index] ), len(lines) - 1)
  return start, close + 1


def _merge(decisions: list[str], ticked: list[str], offered: list[str], roots: Mapping[str, str]) -> list[str]:
  """
  Merge one answer into the block's decision lines.

  Args:
    decisions: The block's current lines.
    ticked: The routing lines the operator ticked.
    offered: The routing lines of every option of the question.
    roots: Product key to the product's spec path from the settings root.

  Returns:
    The block's lines with every line the answer overrides dropped and the ticked lines appended in option order.
  """

  # Domain(pilot.requests):
  # # The operator's tick overrides the routing block
  # The routing question offers the operator a choice for each existing asset the request touches, and the option
  # the operator ticks is the decision, whatever the block said before. A block line is dropped when it settles an
  # asset a ticked option settles, or when it repeats one of the question's options, ticked or not: a choice the
  # operator was offered and did not take is no decision. Lines about other targets stay where they were, and the
  # ticked lines follow them in the order the question offered them.

  # the assets the ticked lines settle, and the option lines the question offered, compared whole
  settled = { asset for line in ticked for asset in routing_assets(line, roots) or () }
  overridden = { " ".join(line.split()) for line in ( *ticked, *offered ) }
  kept = [
      line for line in decisions
      if " ".join(line.split()) not in overridden
      and not settled.intersection(routing_assets(line.strip(), roots) or ())
  ]
  return [ *kept, *ticked ]


def _fold_section(lines: list[str], roots: Mapping[str, str], *, closed: bool) -> tuple[list[str], int]:
  """
  Fold every answered routing question of the section into its block.

  Args:
    lines: The section's lines below its heading.
    roots: Product key to the product's spec path from the settings root.
    closed: Whether another section follows, so the section keeps a blank line before it.

  Returns:
    The section's new lines and the number of questions folded.
  """
  folded = 0
  decisions: list[str] = []
  index = 0
  while index < len(lines):
    # a line that opens no question is passed over
    if not _QUESTION_HEAD_RE.match(lines[index].strip()):
      index += 1
      continue
    end = _question_end(lines, index)

    # an unanswered, foreign or contradicted question stays where it is
    if (answer := _answer(lines[index:end], roots)) is None:
      index = end
      continue

    # the answered question leaves the section together with the blank line under it
    if end < len(lines) and not lines[end].strip():
      end += 1
    del lines[index:end]
    if folded == 0 and (span := _block_span(lines)) is not None:
      inner = "\n".join(lines[span[0]:span[1]]).replace(_DECISION_OPEN, "", 1).rsplit(_DECISION_CLOSE, 1)[0]
      decisions = [ line.strip() for line in inner.splitlines() if line.strip() ]
    decisions = _merge(decisions, *answer, roots)
    folded += 1

  # guard: nothing answered, so the section comes back as it was
  if not folded:
    return lines, 0

  # an existing block is rewritten where it stands; a new one closes the section
  block = [ _DECISION_OPEN, *decisions, _DECISION_CLOSE ]
  if (span := _block_span(lines)) is not None:
    lines[span[0]:span[1]] = block
    return lines, folded
  while lines and not lines[-1].strip():
    lines.pop()
  return [ *lines, "", *block, *([ "" ] if closed else []) ], folded


def fold_routing_answers(body: str, roots: Mapping[str, str] | None = None) -> tuple[str, int]:
  """
  Fold the operator's ticked routing answers into the routing-decision block of a request.

  Guarantees:
    - Only the `# Routing` section changes; every byte outside it stays identical.
    - A coordinator-signed question with at least one tick, every tick a routing line and no two ticks contradicting,
      is removed, and its ticked lines join the block; every other question is left as it is.
    - A block line that settles an asset a ticked line settles, or that repeats an option of the folded question,
      is dropped; the other block lines keep their order, and the block is created at the end of the section when
      none exists.
    - Folding the result again changes nothing.

  Args:
    body: The request's text.
    roots: Product key to the product's spec path from the settings root, which the change targets are resolved
      against; `None` resolves no product.

  Returns:
    The new text and the number of questions folded.
  """

  # Contract:
  # Only the `# Routing` section changes; every byte outside it stays identical. Only a coordinator-signed question
  # whose ticks are all routing lines and do not contradict is folded and removed; any other question stays byte for
  # byte. A block line settling an asset a ticked line settles, or repeating an option of the folded question, is
  # dropped, the rest keep their order, and the ticked lines follow in option order. A second call on the result
  # folds nothing and changes nothing.

  lines = body.split("\n")

  # guard: a request without a routing section has nothing to fold
  if (span := _section_span(lines)) is None:
    return body, 0
  start, end = span
  section, folded = _fold_section(lines[start:end], roots or {}, closed = end < len(lines))

  # guard: nothing folded leaves the text untouched
  if not folded:
    return body, 0
  return "\n".join([ *lines[:start], *section, *lines[end:] ]), folded


def routing_section_body(body: str) -> str:
  """
  Read the body of a request's routing section, the way a section writer returns it.

  Args:
    body: The request's text.

  Returns:
    The lines below the heading, without the owner tag and without surrounding blank lines; empty when the request
    has no routing section.
  """
  lines = body.split("\n")

  # guard: no section, no body
  if (span := _section_span(lines)) is None:
    return ""
  section = lines[span[0]:span[1]]

  # the owner tag is the dispatcher's to write, never part of the body
  first = next(( index for index, line in enumerate(section) if line.strip() ), None)
  if first is not None and section[first].startswith(_OWNER_TAG_PREFIX):
    del section[first]
  return "\n".join(section).strip("\n") + "\n"


def main(argv: list[str]) -> int:
  """
  Run `routing-fold` from the command line.

  Folds the ticked routing answers of a request. Without `--section-out` the request is rewritten in place when
  something was folded; with it the request stays untouched and the folded section body is written to the named
  file. Nothing is committed. Routing targets are resolved against the products registered in the request's vault.

  Notes:
    - Prints a JSON object with the number of questions folded to standard output.

  Args:
    argv: Command-line arguments, excluding the program name and subcommand.

  Returns:
    Exit code: 0 on success, including when nothing was folded; 2 when the request is missing.

  Raises:
    SystemExit: With code 2, when an argument is missing, unknown or malformed.
    OSError: When the request cannot be read, or the request or the section file cannot be written.
    UnicodeDecodeError: When the request is not UTF-8 text.
    pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-pilot routing-fold")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("note", type = Path)
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--section-out", type = Path, default = None)
  args = parser.parse_args(argv)
  note: Path = args.note.resolve()

  # guard: the request must exist
  if not note.is_file():
    sys.stderr.write(f"no note: {note}\n")
    return pilot_keys.EXIT_REFUSED

  # the products of the request's vault resolve the change targets
  vault = pilot_paths.find_settings_root(note.parent)
  original = note.read_text(encoding = "utf-8")
  text, folded = fold_routing_answers(original, product_roots(vault))

  # the section goes to the writer's result, or the request is rewritten in place
  if args.section_out is not None:
    args.section_out.write_text(routing_section_body(text), encoding = "utf-8")
  elif folded:
    note.write_text(text, encoding = "utf-8")
  print(json.dumps({ "folded": folded }))
  return 0
