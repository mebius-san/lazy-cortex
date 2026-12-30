"""
Document-type declarations for the spec catalog — the `doc-type` CLI's resolver half.

A spec document's type is the `spec_doc_type` frontmatter key, and the set of legal values is
open: this plugin ships its own declarations in `references/lazy-spec.doc-types.json`, and a
product declares its own under `products[<key>].doc_types.<type>` in `.claude/lazy.settings.json`.
A declaration carries three independent flags — `stages` (the document carries `spec_stage` and
is the only kind `lazy-spec.set-stage` accepts), `review` (the document goes through the review
loop under the same-named class), `append_only` (the file is only ever appended to) — the
optional `icon` / `color` pair a fresh document of the type is painted with at creation, an
optional `template` naming the linear per-type template file, and the pair `max_kb` / `split` that
says how large one file of the document may grow and on what basis it is split.

Every consumer asks here instead of comparing a basename against a closed list; validation
everywhere is "a declaration for this type exists", never "this name is in the enum".
"""
from __future__ import annotations

from typing import NamedTuple

import argparse
import json
import os
import re
import shutil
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
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_shelves  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_types  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# waiver: CLI verb tokens -- dispatch keys for this module's own argparse router
_VERB_OF = "of"
_VERB_RESOLVE = "resolve"
_VERB_LIST = "list"
_VERB_BACKFILL = "backfill"
_VERB_RENAME = "rename"
_VERB_TEMPLATES = "templates"
_OUT_DOC_TYPE = "doc_type"
_OUT_DECLARED = "declared"
_OUT_TYPES = "types"

# waiver: rename-result field names -- the JSON report shape this module's `rename` verb prints
_OUT_DECLARATION = "declaration"
_OUT_DOCS = "docs"
_OUT_FILES = "files"
_OUT_TEMPLATE = "template"
_OUT_CLASSES = "classes"
_OUT_COPIES = "copies"
_OUT_ROLES = "roles"

# The field names and outcomes of the report the `templates` verb prints.
_OUT_OUTCOME = "outcome"
_OUT_CHECKED = "checked"
_OUT_UNKNOWN = "unknown"
_OUT_FILE = "file"
_OUT_PRODUCT = "product"
_OUTCOME_NOTHING = "nothing-to-check"
_OUTCOME_OK = "ok"
_OUTCOME_UNKNOWN = "unknown-type"

# The directory-name prefix marking a per-category template family (`spec.bug`, `spec.change`, …).
_SPEC_TMPL_PREFIX = "spec."

# waiver: backfill-only frontmatter tokens -- keys and result fields the one-shot migration uses
_SPEC_ROLE = "spec_role"
_STATUS_ROLE = "status"
_MD_SUFFIX = ".md"
_TOUCHED = "touched"
_SKIPPED = "skipped"
_CLEANED = "cleaned"
_PATHS = "paths"
_REFUSED = "refused"
_PATH = "path"
_REASON = "reason"
_DESIGN = "design"

# The frontmatter anchors the new key lands against: below `spec_role` when the document has one
# (a scalar key — the next line is free), otherwise above `tags` — a block-mapping key whose list
# items follow on the next lines, so writing below it would split the key from its items.
_FM_ROLE_ANCHOR_RE = re.compile(r"(?m)^spec_role\s*:.*$")
_FM_TAGS_ANCHOR_RE = re.compile(r"(?m)^tags\s*:.*$")

# The opening frontmatter fence, used when a document carries neither anchor line.
_FM_OPEN_FENCE = "---\n"

# The `spec_doc_type` line itself, matched so the migration can take the key back off a level
# note an earlier release typed. A scalar key, so the match ends at its own newline.
_FM_DOC_TYPE_LINE_RE = re.compile(r"(?m)^spec_doc_type\s*:.*\n?")


# ----------------------------------------------------------------------------------------
class DocTypeFlag:
  """
  Flag names a document-type declaration carries.

  Guarantees:
    - A declaration that sets no `max_kb` resolves to the largest limit, `MAX_KB`.
    - A declaration that sets no `split` resolves to `DocSplit.PARTS`.

  Attributes:
    STAGES: Whether the type carries `spec_stage` and is settable by `lazy-spec.set-stage`.
    REVIEW: Whether the type goes through the review loop under its same-named class.
    APPEND_ONLY: Whether the file may only be appended to, never rewritten.
    ICON: Iconize icon name a document of the type is seeded with at creation.
    COLOR: Optional iconize colour paired with the icon.
    MAX_KB: The most kilobytes one file of the document may hold.
    SPLIT: The basis the document is split on, one of the `DocSplit` values.
  """

  # Whether the type carries `spec_stage` and is settable by `lazy-spec.set-stage`.
  STAGES = "stages"
  # Whether the type goes through the review loop under its same-named class.
  REVIEW = "review"
  # Whether the file may only be appended to, never rewritten.
  APPEND_ONLY = "append_only"
  # Iconize icon name a document of the type is seeded with at creation.
  ICON = "icon"
  # Optional iconize colour paired with the icon.
  COLOR = "color"

  # Contract:
  # A declaration that sets no `max_kb` MUST resolve to the largest limit, the module's `MAX_KB`.

  # The most kilobytes one file of the document may hold.
  MAX_KB = "max_kb"

  # Contract:
  # A declaration that sets no `split` MUST resolve to `DocSplit.PARTS`.

  # The basis the document is split on, one of the `DocSplit` values.
  SPLIT = "split"


# ----------------------------------------------------------------------------------------
class DocSplit:
  """
  The bases a document is split on.

  Guarantees:
    - Each basis keeps its spelling, because the declarations in project settings carry it as written.

  Attributes:
    PARTS: Split by meaning into parts its author chooses.
    BUILDS: Split by build, one file each.
    NONE: Never split.
    ALL: Every legal basis.
  """

  # Contract:
  # Each basis MUST keep its spelling: the declarations in project settings carry it as written.

  # Split by meaning into parts its author chooses.
  PARTS = "parts"
  # Split by build, one file each.
  BUILDS = "builds"
  # Never split.
  NONE = "none"
  # Every legal basis.
  ALL = ( PARTS, BUILDS, NONE )


# ----------------------------------------------------------------------------------------
class _K:
  """
  Path and settings-key constants used by the declaration resolver.

  Attributes:
    DOC_TYPE: Frontmatter key naming a document's type.
    DOC_TYPES: Settings key holding a product's own type declarations.
    REFERENCES_DIR: The plugin subdirectory holding the shipped declaration file.
    DEFAULTS_FILE: Filename of the shipped declaration file.
    SETTINGS_REL: Repo-relative path of the settings file.
    ENCODING: File encoding used throughout this module.
    TEMPLATES_DIR: The plugin subdirectory holding the shipped template trees.
    DOC_TEMPLATES_DIR: The template subdirectory holding one file per document type.
    REVIEW: Settings key holding the review section.
    CLASSES: Settings key holding the review-class registry.
    CLASS: Field naming one review class.
    CLASS_PRODUCT_SEP: Separator between a class name and the product qualifying it.
    SPEC_PATH: Field of a product record naming the product's root under the content root.
  """

  # Frontmatter key naming a document's type.
  DOC_TYPE = "spec_doc_type"
  # Settings key holding a product's own type declarations.
  DOC_TYPES = "doc_types"
  # The plugin subdirectory holding the shipped declaration file.
  REFERENCES_DIR = "references"
  # Filename of the shipped declaration file.
  DEFAULTS_FILE = "lazy-spec.doc-types.json"
  # Repo-relative path of the settings file.
  SETTINGS_REL = Path(".claude") / "lazy.settings.json"
  # File encoding used throughout this module.
  ENCODING = "utf-8"
  # The plugin subdirectory holding the shipped template trees.
  TEMPLATES_DIR = "templates"
  # The template subdirectory holding one file per document type.
  DOC_TEMPLATES_DIR = "spec.docs"
  # Settings key holding the review section.
  REVIEW = "review"
  # Settings key holding the review-class registry.
  CLASSES = "classes"
  # Field naming one review class.
  CLASS = "class"
  # Separator between a class name and the product qualifying it.
  CLASS_PRODUCT_SEP = "@"
  # Field of a product record naming the product's root under the content root.
  SPEC_PATH = "spec_path"


# The largest limit any declaration may set, in kilobytes: a file of this size still fits into one read.
MAX_KB = 70

# Flag defaults applied to any declaration that omits them — a project type declaring only
# `{"review": true}` is a review-only, non-staged, rewritable document, never an error.
_FLAG_DEFAULTS = {
    DocTypeFlag.STAGES: False,
    DocTypeFlag.REVIEW: False,
    DocTypeFlag.APPEND_ONLY: False,
    DocTypeFlag.MAX_KB: MAX_KB,
    DocTypeFlag.SPLIT: DocSplit.PARTS,
}


def _plugin_root() -> Path:
  """
  Return the lazycortex-specs plugin root (parent of this script's `bin/`).

  Returns:
    Absolute path of the plugin root directory.
  """
  return Path(__file__).resolve().parent.parent


def read_shipped_defaults() -> dict[str, dict]:
  """
  Read the plugin's own document-type declarations.

  Returns:
    Mapping of type name to its declaration dict, every flag key present.
  """
  path = _plugin_root() / _K.REFERENCES_DIR / _K.DEFAULTS_FILE
  raw = json.loads(path.read_text(encoding = _K.ENCODING)).get(_K.DOC_TYPES) or {}
  return { name: { **_FLAG_DEFAULTS, **decl } for name, decl in raw.items() }


def _product_types(repo: Path, product: str | None, *, products: dict | None = None) -> dict[str, dict]:
  """
  Read one product's effective `doc_types` declarations from settings.

  A product nested inside another sees every type its ancestors declared alongside its own.

  Args:
    repo: Repository root holding `.claude/lazy.settings.json`.
    product: Product settings key, or None when the caller has no product in scope.
    products: An already-read products registry, such as the merged one the runtime dispatches from; None reads
      the tracked settings file.

  Returns:
    Mapping of type name to its raw declaration dict; empty when neither the product nor any
    ancestor declares one.

  Raises:
    ValueError: If a settings file the declarations depend on cannot be read (unreadable, not UTF-8, invalid JSON,
      or not a JSON object); a `spec_paths.SettingsError` naming the settings file.
  """
  # guard: no product in scope — only the shipped set applies
  if not product:
    return {}

  # guard: no registry handed in and no settings file — nothing a product could have declared
  if products is None and not (repo / _K.SETTINGS_REL).is_file():
    return {}

  # the product's effective record; a settings file that cannot be read is refused, never read as declaring nothing,
  # and the catalog-wide guidelines are not read, since no type declaration depends on them
  declared = resolve_product.effective_record(repo, product, products = products, catalog_guidelines = {}).get(
      _K.DOC_TYPES)
  return declared if isinstance(declared, dict) else {}


def declared_types(repo: Path, product: str | None = None, *, products: dict | None = None) -> dict[str, dict]:
  """
  Return every document type visible in one product's scope.

  Guarantees:
    - The product's own declaration for a type is merged flag-by-flag over the shipped one,
      so flipping a single flag never requires restating the rest.
    - A settings file that cannot be read raises `ValueError` naming the file; it is never read as the product
      declaring nothing.

  Args:
    repo: Repository root holding `.claude/lazy.settings.json`.
    product: Product settings key, or None to see only the shipped set.
    products: An already-read products registry; None reads the tracked settings file.

  Returns:
    Mapping of type name to its merged declaration dict, every flag key present.

  Raises:
    ValueError: If a settings file the declarations depend on cannot be read (unreadable, not UTF-8, invalid JSON,
      or not a JSON object); a `spec_paths.SettingsError` naming the settings file. Also if a product's declaration
      of a type is not an object.
  """

  # Domain(spec.declarations):
  # # A document type's declaration is overridden one flag at a time
  # A project customizing a shipped document type never replaces its declaration wholesale — the
  # project's own declaration is layered over the shipped one, property by property. Turning on a
  # single behavior, such as routing the type through review, never requires restating the type's
  # icon, its starting template, or any other property the shipped declaration already settled.

  # Contract:
  # A product's own declaration for a type is merged flag-by-flag over the shipped one —
  # setting one flag never requires the product to restate any other flag, icon, or template
  # the shipped declaration already carries.

  # Contract:
  # A settings file the declarations depend on that cannot be read (unreadable, not UTF-8, invalid JSON, or not a
  # JSON object) MUST raise `ValueError` naming the file. It is never read as the product declaring nothing:
  # callers that set a stage or seed a document's initial stage rely on the raise to abort.

  merged = read_shipped_defaults()
  for name, decl in _product_types(repo, product, products = products).items():
    # guard: a declaration that is no object sets no flag
    if not isinstance(decl, dict):
      raise ValueError(f"document type {name!r}: the declaration of product {product!r} is {decl!r}, not an object")
    merged[name] = { **_FLAG_DEFAULTS, **merged.get(name, {}), **decl }
  return merged


def resolve(repo: Path, doc_type: str, product: str | None = None, *, products: dict | None = None) -> dict | None:
  """
  Resolve one document type's declaration in a product's scope.

  Guarantees:
    - A settings file that cannot be read raises `ValueError` naming the file; it is never read as the product
      declaring nothing.

  Args:
    repo: Repository root holding `.claude/lazy.settings.json`.
    doc_type: The `spec_doc_type` value to look up.
    product: Product settings key, or None to consult only the shipped set.
    products: An already-read products registry; None reads the tracked settings file.

  Returns:
    The merged declaration dict, or None when neither the plugin nor the product declares it.

  Raises:
    ValueError: If a settings file the declarations depend on cannot be read (unreadable, not UTF-8, invalid JSON,
      or not a JSON object); a `spec_paths.SettingsError` naming the settings file. Also if a product's declaration
      of a type is not an object.
  """

  # Contract:
  # A settings file the declarations depend on that cannot be read (unreadable, not UTF-8, invalid JSON, or not a
  # JSON object) MUST raise `ValueError` naming the file. It is never answered as an undeclared type: callers
  # that set a stage or seed a document's initial stage rely on the raise to abort.

  return declared_types(repo, product, products = products).get(doc_type)


def icon_color(repo: Path, doc_type: str, product: str | None = None, *,
               products: dict | None = None) -> tuple[str, str] | None:
  """
  Resolve the icon and colour a document of this type is seeded with at creation.

  The seed is the kind half of the paint contract: the icon says what kind of document this
  is, and the registry's matchers say what state it is in. A journal, which
  never carries `spec_stage`, keeps its seed for life; an authored document keeps it until
  its first `lazy-spec.set-stage`, after which the stage matchers claim it.

  Guarantees:
    - A settings file that cannot be read raises `ValueError` naming the file; it is never answered as an
      undeclared type or one without an icon.

  Args:
    repo: Repository root holding `.claude/lazy.settings.json`.
    doc_type: The `spec_doc_type` value to look up.
    product: Product settings key, or None to consult only the shipped set.
    products: An already-read products registry; None reads the tracked settings file.

  Returns:
    An `(icon, color)` pair with an empty colour when the declaration names none, or None
    when the type is undeclared or declares no icon.

  Raises:
    ValueError: If a settings file the declarations depend on cannot be read (unreadable, not UTF-8, invalid JSON,
      or not a JSON object); a `spec_paths.SettingsError` naming the settings file.
  """

  # Contract:
  # A settings file the declarations depend on that cannot be read (unreadable, not UTF-8, invalid JSON, or not a
  # JSON object) MUST raise `ValueError` naming the file. It is never answered as an undeclared type or one
  # without an icon: a document is never seeded unpainted because its settings could not be read.

  # Domain(spec.declarations):
  # # A document's kind paint yields to its lifecycle paint once staged
  # The paint assigned at declaration marks what kind of document a fresh file is, and stays its
  # only paint for as long as the document carries no lifecycle stage — a journal, which never
  # gains one, wears this paint for life. The moment a document is given its first stage, the
  # kind paint stops mattering: what the document is painted with from then on is decided by
  # which stage it is in, never by what kind it is.

  declaration = resolve(repo, doc_type, product, products = products)

  # guard: an undeclared type, or one naming no icon, has no seed to report
  if not declaration or not declaration.get(DocTypeFlag.ICON):
    return None
  return declaration[DocTypeFlag.ICON], declaration.get(DocTypeFlag.COLOR, "")


# ----------------------------------------------------------------------------------------
class _Place:
  """
  The places in a catalog a legacy document's type depends on.

  Attributes:
    CATALOG: The content root itself.
    PRODUCT: The root folder of a registered product.
    ASSET: An asset folder — a folder holding its own status folder-note.
    RELEASE: A release folder — an asset folder whose status note names the release type.
    NONE: Any other folder.
  """

  # The content root itself.
  CATALOG = "the content root"
  # The root folder of a registered product.
  PRODUCT = "a product root"
  # An asset folder — a folder holding its own status folder-note.
  ASSET = "an asset folder"
  # A release folder — an asset folder whose status note names the release type.
  RELEASE = "a release folder"
  # Any other folder.
  NONE = "a folder that is neither the content root, a product root, nor an asset or release folder"


# The type every catalog role takes in each place the role is legal in. A role missing from the table is not a spec
# role at all; a place missing from a role's entry is one the role is never legal in.
_TYPE_BY_ROLE: dict[str, dict[str, str]] = {
    "vision": { _Place.CATALOG: "system-vision", _Place.PRODUCT: "system-vision", _Place.ASSET: "vision" },
    "use-cases": { _Place.CATALOG: "use-cases", _Place.PRODUCT: "system-use-cases", _Place.ASSET: "use-cases" },
    "design": { _Place.CATALOG: "system-design", _Place.PRODUCT: "system-design", _Place.ASSET: "design" },
    "architecture": { _Place.PRODUCT: "system-architecture" },
    "ui-design": { _Place.PRODUCT: "system-ui-design", _Place.ASSET: "ui-design" },
    "tech": { _Place.CATALOG: "system-tech", _Place.PRODUCT: "system-tech" },
    "code-plan": { _Place.RELEASE: "code-plan" },
    "code-report": { _Place.RELEASE: "code-report" },
    "test-report": { _Place.RELEASE: "test-report" },
    "test-plan": { _Place.PRODUCT: "system-test-plan", _Place.ASSET: "test-plan", _Place.RELEASE: "test-plan" },
    "bug": { _Place.ASSET: "bug" },
    "research": { _Place.ASSET: "research-report" },
    "decisions": { _Place.CATALOG: "decisions", _Place.PRODUCT: "decisions", _Place.ASSET: "decisions",
                   _Place.RELEASE: "decisions" },
}

# The types an asset's design document may carry; an asset type starting from one of them types its design with it.
_DESIGN_FAMILY = frozenset({ "design", "content-design", "research-design" })

# The roles an asset folder may hold besides a vision, by the asset's type: a bug ships only its report and the
# opt-in test cases and decisions, a research asset its questions, its report and decisions, a content asset its
# design and decisions, and a feature or a change the whole asset ladder. An asset type of the operator's own holds
# what any operator-defined asset holds: a design and decisions.
_ASSET_ROLES = {
    "feature": frozenset({ "use-cases", "design", "ui-design", "test-plan", "decisions" }),
    "change": frozenset({ "use-cases", "design", "ui-design", "test-plan", "decisions" }),
    "bug": frozenset({ "bug", "test-plan", "decisions" }),
    "content": frozenset({ "design", "decisions" }),
    "research": frozenset({ "design", "research", "decisions" }),
}
_OTHER_ASSET_ROLES = frozenset({ "design", "decisions" })

# The vision role, which an asset holds as its asset type's vision contract says: never under `none`, and under any
# other contract, an undeclared one reading as `opt-in`, always.
_VISION_ROLE = "vision"
_VISION_FIELD = "vision"
_VISION_OPT_IN = "opt-in"
_VISION_NONE = "none"

# The roles of intake files — requests and upstream notes — which follow their own protocols and carry no type.
_INTAKE_ROLES = frozenset({ spec_keys.SpecValue.ROLE_REQUEST, spec_keys.UpstreamRole.UNIT,
                            spec_keys.UpstreamRole.SOURCE })


# ----------------------------------------------------------------------------------------
class _Folder(NamedTuple):
  """
  What a catalog folder is, as far as typing the documents in it goes.

  Attributes:
    place: One of the `_Place` values.
    asset_type: The asset type of an asset or release folder, else the empty string.
    start_type: The document type the asset type starts from, else the empty string.
    roles: The roles an asset folder holds, else the empty set.
  """

  # One of the `_Place` values.
  place: str
  # The asset type of an asset or release folder, else the empty string.
  asset_type: str = ""
  # The document type the asset type starts from, else the empty string.
  start_type: str = ""
  # The roles an asset folder holds, else the empty set.
  roles: frozenset[str] = frozenset()


# ----------------------------------------------------------------------------------------
class _TypeDeriver:
  """
  Derive a legacy document's type from its role and from the place it sits in, or refuse the document with a reason.

  One instance serves one backfill run over one catalog.
  """

  def __init__(self, settings_root: Path, content_root: Path) -> None:
    """
    Bind the deriver to one catalog.

    Args:
      settings_root: The directory holding the catalog's `.claude/lazy.settings.json`.
      content_root: The catalog's spec content root.
    """
    self._settings_root = settings_root
    self._content_root = content_root.resolve()
    self._products = resolve_product.load_products(settings_root)
    self._product_roots = { (self._content_root / record[_K.SPEC_PATH]).resolve()
                            for record in self._products.values()
                            if isinstance(record, dict) and isinstance(record.get(_K.SPEC_PATH), str) }
    self._folder_types = asset_types.folder_map(settings_root)
    # opt: one run walks every document of an asset folder; the folder's status note is read once per run, and
    # nothing writes a status note during the run
    self._places: dict[Path, _Folder] = {}

  def derive(self, path: Path, role: str) -> tuple[str, str]:
    """
    Derive a legacy document's type from its role and its place, or refuse the document with a reason.

    Args:
      path: The document being backfilled.
      role: Its `spec_role` value, or the empty string when it carries none.

    Returns:
      A `(doc_type, refusal)` pair. `doc_type` is the derived type; both are empty when the document is not a
      typed document at all. `refusal` is non-empty, and `doc_type` empty, when the document names a role that is
      no spec role, or sits in a place its role is never legal in — an asset folder counting as legal only for the
      roles its asset type holds.
    """

    # Domain(spec.declarations):
    # # A document type never applies to a structural note
    # A type describes what a piece of content is. A note that only marks a place in the
    # catalog's own structure — the status note of an asset, or the level note of a product or of
    # the catalog root — is not content, so it is never eligible to carry a type: a legacy stamp
    # found on the level note of a product or of the catalog root is corrected back off rather than
    # kept; the status note of an asset is simply never given one, and a stamp it already carries
    # is left as it is. An intake file — a request, an upstream note — follows its own protocol and
    # carries no type either.

    # Domain(spec.declarations):
    # # A legacy document's type follows from its role and its place
    # A document written before types existed is typed from the role it declares and the folder it
    # sits in, because one role names different types at different levels: a vision or a design at
    # the content root or a product root is the system document of that level, while the same role
    # in an asset folder is the asset's own document. A tech document is always a system tech
    # document, a research document is always a research report, and an asset's design takes the
    # design type its asset type starts from. An asset folder holds only the roles its asset type
    # holds: a bug carries no vision and no design, a research asset no test cases. A role that is
    # no spec role, or a role in a place it is never legal in, gets no type: the document is
    # refused with the reason, never given a type its catalog does not declare. A document with no
    # role is read by its file name, when that name is a role, under the same rule.

    # guard: a folder-note is a folder marker and an intake file follows its own protocol — neither is typed
    if role == _STATUS_ROLE or role in spec_keys.LEVEL_ROLES or role in _INTAKE_ROLES:
      return "", ""

    # Decision: derive from `spec_role`, not from the basename — the role still names the right type on a document
    # whose filename has drifted, which the basename by definition cannot; the basename is read only when no role is.

    # with no role to read, the file name stands in for it, and only when it names a role
    if not role:
      stem = path.name[: -len(_MD_SUFFIX)]

      # guard: a file name that names no role leaves an untyped stranger, not a candidate
      if stem not in _TYPE_BY_ROLE:
        return "", ""
      role = stem

    # guard: a role outside the catalog's roles names no type at all
    if (by_place := _TYPE_BY_ROLE.get(role)) is None:
      return "", f"role `{role}` is not a spec role, so it names no document type"
    folder = self._find_place(doc_paths.home(path))

    # guard: a role in a place it is never legal in names no type there
    if (doc_type := by_place.get(folder.place)) is None:
      return "", f"role `{role}` names no document type in {folder.place}"

    # guard: an asset folder holds only the roles its asset type holds
    if folder.place == _Place.ASSET and role not in folder.roles:
      return "", f"role `{role}` names no document type in an asset of type `{folder.asset_type or 'unknown'}`"

    # an asset's design takes the design type its asset type starts from
    if folder.place == _Place.ASSET and doc_type == _DESIGN and folder.start_type in _DESIGN_FAMILY:
      return folder.start_type, ""
    return doc_type, ""

  def _find_place(self, folder: Path) -> _Folder:
    """
    Classify a folder of the catalog.

    Args:
      folder: The folder holding a document.

    Returns:
      What the folder is: its place, and for an asset or release folder its asset type, the document type that
      asset type starts from and the roles an asset folder holds.
    """
    key = folder.resolve()

    # a folder is classified once per run and answered from the record after that
    if key not in self._places:
      self._places[key] = self._classify(key)
    return self._places[key]

  def _classify(self, folder: Path) -> _Folder:
    """
    Classify a folder of the catalog, reading its status note when it has one.

    Args:
      folder: The resolved folder to classify.

    Returns:
      What the folder is, as `_find_place` returns it.
    """

    # the content root is the catalog's own level, whatever product shares it
    if folder == self._content_root:
      return _Folder(_Place.CATALOG)

    # the root of a registered product is that product's level
    if folder in self._product_roots:
      return _Folder(_Place.PRODUCT)
    note = folder / f"{folder.name}{_MD_SUFFIX}"

    # a folder without a folder-note is no asset
    if not note.is_file():
      return _Folder(_Place.NONE)
    # waiver: sibling-module frontmatter parser -- the one parser every specs primitive shares
    fm_values, _fm_end = flip_gate.parse_frontmatter(spec_paths.read_text(note))

    # a folder-note that is not a status note marks no asset
    if fm_values.get(_SPEC_ROLE, "") != _STATUS_ROLE:
      return _Folder(_Place.NONE)

    # a status note not typed yet takes the type the asset-type backfill gives it from its group folder
    asset_type = (str(fm_values.get(spec_keys.AssetTypeKey.TYPE, "")).strip()
                  or self._folder_types.get(asset_shelves.group_folder(folder).name, ""))

    # a release note's folder is a release
    if asset_type == spec_keys.ReleaseKey.ASSET_TYPE:
      return _Folder(_Place.RELEASE, asset_type)

    # an asset folder, with its type, the document type that type starts from, and the roles it holds — those of
    # the type an alias borrows its playbook from, and a vision only when its own vision contract under its
    # product's declarations allows one
    rel = folder.relative_to(self._content_root).as_posix()
    _key, record = resolve_product.effective_record_by_path(self._settings_root, rel, products = self._products)
    roles = _ASSET_ROLES.get(asset_types.alias_base(asset_type, record or {}) or asset_type, _OTHER_ASSET_ROLES)
    if (asset_types.resolve(asset_type, record or {}) or {}).get(_VISION_FIELD, _VISION_OPT_IN) != _VISION_NONE:
      roles = roles | { _VISION_ROLE }
    return _Folder(_Place.ASSET, asset_type, asset_types.start_doc(asset_type, record or {})[1], roles)


def _insert_type(fm_text: str, doc_type: str) -> tuple[str, int]:
  """
  Insert a `spec_doc_type` line into a frontmatter block, anchored to a neighboring key.

  The line lands directly below a `spec_role` line when the block carries one, or directly above a `tags`
  line when it carries that instead, keeping the tag list attached to its key. A document carrying neither
  anchor still gets the key — it goes to the top of the block, directly under the opening fence.

  Args:
    fm_text: The document's frontmatter block, fences included.
    doc_type: The type name to write.

  Returns:
    A two-tuple `(new_frontmatter, insertions)`; `insertions` is `0` when there is no
    frontmatter block to write into at all.
  """
  line = f"{_K.DOC_TYPE}: {doc_type}"

  # below `spec_role` — a scalar key, the following line is safe to claim
  role = _FM_ROLE_ANCHOR_RE.search(fm_text)
  if role:
    return fm_text[:role.end()] + "\n" + line + fm_text[role.end():], 1

  # above `tags` — a block-mapping key; writing below it would orphan its list items
  tags = _FM_TAGS_ANCHOR_RE.search(fm_text)
  if tags:
    return fm_text[:tags.start()] + line + "\n" + fm_text[tags.start():], 1

  # guard: no anchor line and no opening fence — nothing that parses as frontmatter
  if not fm_text.startswith(_FM_OPEN_FENCE):
    return fm_text, 0
  return _FM_OPEN_FENCE + line + "\n" + fm_text[len(_FM_OPEN_FENCE):], 1


def _remove_type(fm_text: str) -> str:
  """
  Strip a `spec_doc_type` line out of a frontmatter block.

  Args:
    fm_text: The document's frontmatter block, fences included.

  Returns:
    The block without its `spec_doc_type` line; the block unchanged when it carries none.
  """
  return _FM_DOC_TYPE_LINE_RE.sub("", fm_text, count = 1)


def backfill(repo: Path, *, dry_run: bool = False, with_paths: bool = False) -> dict:
  """
  Reconcile every spec document's `spec_doc_type` key against what the file is.

  A typed document missing the key gains it. A level note carrying one loses it: no level note
  has a place for the key in its own schema. A file that is neither (status folder-note,
  group-note, intake file, an untyped stranger) is not a candidate and is not counted at all. A
  document whose role names no type in the place it sits in is refused: it is left as it is and
  reported with the reason.

  Guarantees:
    - Running this twice in a row leaves the second run reporting `touched == 0` and
      `cleaned == 0`, with every file byte-identical.
    - No git command is ever run; every change is left in the worktree for the caller to commit.
    - A dry run writes no file and reports the same counts, and the same paths, a real run would.
    - Every type written is one the role names in the document's place; a refused document is never written.

  Args:
    repo: Absolute repository root (holds `.claude/lazy.settings.json`).
    dry_run: When True, count what would change and write nothing.
    with_paths: When True, add the `paths` key to the result.

  Returns:
    `{"touched": N, "skipped": M, "cleaned": K, "refused": [...]}` — `N` documents gained (or would gain) the key,
    `M` candidates were left as they are (they already carried the key, or have no frontmatter fence to write it
    into), `K` level notes had (or would have) a stale one taken back off, and `refused` lists, sorted by path, a
    `{"path", "reason"}` record for each untyped document whose role names no type in its place, the path
    settings-root-relative posix. With `with_paths`, the result also
    carries `paths`: the sorted, settings-root-relative posix paths of the files written, or on a dry run due to
    be written; without it the key is absent.

  Raises:
    ValueError: If the settings file cannot be read, is not valid JSON, is not UTF-8 text or is not a JSON object;
      the error names the file.
  """

  # Contract:
  # Idempotent and commit-free — a second run touches nothing and leaves every file
  # byte-identical, and the migration never stages or commits what it wrote. Callers fold the
  # result into their own commit, so a hidden commit here would land unreviewed content under
  # the caller's identity.

  # Contract:
  # A dry run MUST write no file and MUST report the same counts, and the same `paths`, a real run over the same
  # tree would; a caller relies on the listed paths being exactly the files a real run writes.

  # Contract:
  # A type MUST be written only when the document's role names it in the document's place; a document refused for
  # its role or place MUST be left byte-identical and listed under `refused` with its reason, never under `paths`.

  # walk every markdown document under the content root, counting each outcome and naming each file written
  settings_root = spec_paths.find_settings_root(repo)
  content_root = spec_paths.spec_content_root(settings_root)
  touched = 0
  skipped = 0
  cleaned = 0
  written: list[str] = []
  refused: list[dict[str, str]] = []
  deriver = _TypeDeriver(settings_root, content_root)
  for dirpath, _dirnames, filenames in os.walk(content_root):
    for name in filenames:
      # guard: only markdown files carry spec frontmatter
      if not name.endswith(_MD_SUFFIX):
        continue
      path = Path(dirpath) / name
      text = spec_paths.read_text(path)
      # waiver: sibling-module frontmatter parser -- the one parser every specs primitive shares
      fm_values, fm_end = flip_gate.parse_frontmatter(text)
      role = fm_values.get(_SPEC_ROLE, "")

      # a level note is the one place the key was written against its own schema, so the
      # migration that stopped deriving a type from the role also takes back what it wrote
      if role in spec_keys.LEVEL_ROLES:
        # guard: no stale key on this level note — nothing to take back
        if _K.DOC_TYPE not in fm_values:
          continue

        # the stale key is taken off, and a dry run only names the note it would write
        if not dry_run:
          spec_paths.write_text_atomic(path, _remove_type(text[:fm_end]) + text[fm_end:])
        written.append(path.relative_to(settings_root).as_posix())
        cleaned += 1
        continue
      doc_type, refusal = deriver.derive(path, role)

      # guard: nothing to derive a type from and nothing to refuse — not a candidate at all
      if not doc_type and not refusal:
        continue

      # an already-typed document is counted as skipped and left as it is
      if _K.DOC_TYPE in fm_values:
        skipped += 1
        continue

      # guard: a role that names no type in this place is refused with its reason, the file left as it is
      if refusal:
        refused.append({ _PATH: path.relative_to(settings_root).as_posix(), _REASON: refusal })
        continue
      new_fm, count = _insert_type(text[:fm_end], doc_type)

      # guard: no frontmatter fence to write into — leave the file for the doctor to report
      if count != 1:
        skipped += 1
        continue

      # a dry run only names the document it would write
      if not dry_run:
        spec_paths.write_text_atomic(path, new_fm + text[fm_end:])
      written.append(path.relative_to(settings_root).as_posix())
      touched += 1

  # the counts, and on request the files written or due to be written
  result: dict = { _TOUCHED: touched, _SKIPPED: skipped, _CLEANED: cleaned,
                   _REFUSED: sorted(refused, key = lambda record: record[_PATH]) }
  if with_paths:
    result[_PATHS] = sorted(written)
  return result


def doc_type_of(path: Path) -> str:
  """
  Read one document's `spec_doc_type` frontmatter value.

  Guarantees:
    - The basename is never consulted — a document named `pricing.md` carrying
      `spec_doc_type: design` is a design document.

  Args:
    path: The markdown document to read.

  Returns:
    The declared type name, or the empty string when the key is absent.
  """

  # Contract:
  # The type is read only from the `spec_doc_type` frontmatter key — a document's basename is
  # never consulted, even when it happens to match a type name.

  # waiver: sibling-module frontmatter parser -- the one parser every specs primitive shares
  fm_values, _fm_end = flip_gate.parse_frontmatter(path.read_text(encoding = _K.ENCODING))
  return fm_values.get(_K.DOC_TYPE, "")


def is_ladder_document(path: Path, basenames: frozenset[str] | None = None) -> bool:
  """
  Check whether one changed path is a document the woken note's own ladder tracks.

  A level ladder tracks a closed set of filenames named by the caller. An asset ladder tracks
  any freely-named markdown document that carries a non-empty `spec_doc_type`, whatever its kind.

  Args:
    path: The changed path to classify.
    basenames: The level ladder's closed document set, on a level note; None on an asset, where
      the `spec_doc_type` predicate decides instead.

  Returns:
    True when `path` is a file this ladder tracks as one of its documents; False when the path
    is gone between scan and dispatch, or carries no document type, as an asset's own note does not.
  """
  # guard: a path gone between scan and dispatch is no document on either ladder
  if not path.is_file():
    return False

  # the level ladder's membership is the closed set and nothing else
  if basenames is not None:
    return path.name in basenames

  # guard: an expert's non-markdown attachment carries no frontmatter to read, and a folder's own note is the
  # coordination object rather than one of its documents, unless it is a document that has its own folder
  if path.suffix != _MD_SUFFIX or ( path.stem == path.parent.name and not doc_paths.is_document(path) ):
    return False

  # Decision: mirror the `lazy-spec.asset-coordinator-watch` routine's `filter.any_of` predicate (presence of a
  # non-null `spec_doc_type`), not a filename list or a review-tracked-kind list — the layout protocol gives an
  # authored document's basename no semantics, and a typed document with nothing to transition is harmless.

  # the asset ladder's membership is the routine's own predicate, read off the file
  return bool(doc_type_of(path))


def _rename_declaration(old: str, new: str) -> bool:
  """
  Rename one type's key in the shipped declaration file, leaving its flags untouched.

  Args:
    old: The type name being retired.
    new: The type name replacing it.

  Returns:
    True when the file was rewritten, False when it declares no such type.
  """
  path = _plugin_root() / _K.REFERENCES_DIR / _K.DEFAULTS_FILE
  data = json.loads(path.read_text(encoding = _K.ENCODING))
  declared = data.get(_K.DOC_TYPES) or {}

  # guard: nothing declared under the old name — a second run lands here
  if old not in declared:
    return False
  moved = dict(declared[old])
  data[_K.DOC_TYPES] = { (new if name == old else name): (moved if name == old else decl)
                         for name, decl in declared.items() }
  path.write_text(json.dumps(data, indent = 2, ensure_ascii = False) + "\n", encoding = _K.ENCODING)
  return True


def _retype_frontmatter(text: str, old: str, new: str) -> tuple[str, bool, bool]:
  """
  Rewrite a document's `spec_doc_type` and `spec_role` frontmatter values from one type name to another.

  Args:
    text: The document's full text.
    old: The type name being retired.
    new: The type name replacing it.

  Returns:
    `(updated, typed, roled)` — the rewritten text, whether the `spec_doc_type` line matched the
    retired name, and whether the `spec_role` line did.
  """
  # decide which of the two keys this rename is allowed to rewrite in this document
  # waiver: sibling-module frontmatter parser -- the one parser every specs primitive shares
  fm_values, fm_end = flip_gate.parse_frontmatter(text)
  head = text[:fm_end]
  typed = fm_values.get(_K.DOC_TYPE) == old
  roled = fm_values.get(_SPEC_ROLE) == old

  # rewrite only the lines that actually carry the retired name, whitespace-tolerant like the
  # parser that just matched them, normalizing to the single-space form and keeping a trailing
  # comment the parser read past
  literal = new.replace("\\", "\\\\")
  for key, hit in (( _K.DOC_TYPE, typed ), ( _SPEC_ROLE, roled )):
    if hit:
      head = re.sub(rf"(?m)^{key}:[ \t]*{re.escape(old)}(?P<tail>[ \t]+#.*)?[ \t]*$",
                    rf"{key}: {literal}\g<tail>", head, count = 1)
  return head + text[fm_end:], typed, roled


def _move_retyped(source: Path, target: Path, old: str, new: str) -> bool:
  """
  Move one template file to its new name, rewriting the type keys its own frontmatter carries.

  Args:
    source: The template file under the retired name.
    target: The destination path under the new name.
    old: The type name being retired.
    new: The type name replacing it.

  Returns:
    True when the file was moved, False when the target already exists — an existing target is
    never overwritten, and the source stays in place for the doctor to surface.
  """
  # guard: never overwrite — a file already under the new name keeps its own content
  if target.exists():
    return False

  # a worktree copy-then-unlink, never `git mv` — this primitive leaves the index alone
  shutil.copy2(source, target)
  updated, _typed, _roled = _retype_frontmatter(spec_paths.read_text(target), old, new)
  spec_paths.write_text_atomic(target, updated)
  source.unlink()
  return True


def _rename_template(old: str, new: str) -> bool:
  """
  Rename one type's shipped template file to the new type's name.

  The moved file's own `spec_doc_type` / `spec_role` frontmatter values follow, so a document
  seeded from it never carries the retired name.

  Args:
    old: The type name being retired.
    new: The type name replacing it.

  Returns:
    True when a template was moved, False when the type ships none.
  """
  templates = _plugin_root() / _K.TEMPLATES_DIR / _K.DOC_TEMPLATES_DIR
  source = templates / f"{old}{_MD_SUFFIX}"

  # guard: a type shipping no template has nothing to move
  if not source.is_file():
    return False
  return _move_retyped(source, templates / f"{new}{_MD_SUFFIX}", old, new)


def _rename_copies(repo: Path, old: str, new: str) -> int:
  """
  Retype every template of one type across the `spec.*` families, in the plugin tree and the repo overrides.

  A template named after the type moves to the new name, its own `spec_doc_type` / `spec_role`
  values following, so a document seeded by that name still finds it. A template under any
  other filename that declares the retired type (`spec.research/design.md` for `research-design`)
  keeps its filename and is retyped in place.

  Args:
    repo: Repository root holding the `.claude/templates/` override tree.
    old: The type name being retired.
    new: The type name replacing it.

  Returns:
    The number of template files moved or retyped in place. The plugin's own linear
    `spec.docs/<old>.md` is `_rename_template`'s and is not counted here; every other file is.
    A move whose target name already exists is skipped and not counted.
  """
  plugin_templates = _plugin_root() / _K.TEMPLATES_DIR
  count = 0
  for root in ( plugin_templates, repo / _K.SETTINGS_REL.parent / _K.TEMPLATES_DIR ):
    # guard: a tree without templates has no copies to move
    if not root.is_dir():
      continue
    for dirpath, _dirnames, filenames in os.walk(root):
      parts = Path(dirpath).relative_to(root).parts

      # guard: only spec.* families hold per-type copies, nested per-product layers included
      if not parts or not parts[0].startswith(_SPEC_TMPL_PREFIX):
        continue
      for filename in sorted(filenames):
        # guard: only markdown templates carry a type
        if not filename.endswith(_MD_SUFFIX):
          continue
        path = Path(dirpath) / filename

        # a copy named after the retired type moves, its own frontmatter keys following
        if filename == f"{old}{_MD_SUFFIX}":
          # guard: the plugin's linear file is _rename_template's move, never counted twice
          if root == plugin_templates and parts[0] == _K.DOC_TEMPLATES_DIR:
            continue
          if _move_retyped(path, path.with_name(f"{new}{_MD_SUFFIX}"), old, new):
            count += 1
          continue

        # a template under another filename that declares the retired type is retyped in place
        updated, typed, roled = _retype_frontmatter(spec_paths.read_text(path), old, new)
        if typed or roled:
          spec_paths.write_text_atomic(path, updated)
          count += 1
  return count


def _rename_classes(repo: Path, old: str, new: str) -> int:
  """
  Rename every review class named after one type, product-qualified variants included.

  Args:
    repo: Repository root holding `.claude/lazy.settings.json`.
    old: The type name being retired.
    new: The type name replacing it.

  Returns:
    The number of class entries renamed; `0` also when the settings file is absent, cannot be read or does not
    parse, a JSON document that is not an object included, or when the `review` section is absent or not an object.
  """
  path = repo / _K.SETTINGS_REL

  # guard: no settings file — no class registry to rewrite
  if not path.is_file():
    return 0

  # guard: settings that cannot be read or do not parse have no class registry to rewrite; `ValueError` covers a
  # JSON syntax error, bytes that are not UTF-8 text and JSON that is not an object
  try:
    data = spec_paths.read_settings(path)
  except (OSError, ValueError):
    return 0
  review = data.get(_K.REVIEW)

  # guard: a review section that is absent or not an object declares no class registry
  if not isinstance(review, dict):
    return 0
  entries = review.get(_K.CLASSES)

  # guard: no class registry declared at all
  if not isinstance(entries, list):
    return 0
  renamed = 0
  for entry in entries:
    # guard: a malformed entry carries no class name to match
    if not isinstance(entry, dict):
      continue
    name = entry.get(_K.CLASS)
    base, sep, product = (name or "").partition(_K.CLASS_PRODUCT_SEP)
    if base == old:
      entry[_K.CLASS] = f"{new}{sep}{product}"
      renamed += 1
  if renamed:
    path.write_text(json.dumps(data, indent = 2, ensure_ascii = False) + "\n", encoding = _K.ENCODING)
  return renamed


def rename(repo: Path, old: str, new: str) -> dict:
  """
  Rename one document type everywhere it is recorded, in the declaration and on disk.

  Carries the retired type name over to the new one in every place the repository records it, so no
  trace of the old name is left behind. A document whose basename never matched the old type keeps
  the name it has.

  Guarantees:
    - Running this twice in a row leaves the second run finding nothing under the retired
      name and reporting zero in every counter.
    - No git command is ever run; every change is left in the worktree for the caller to
      commit.
    - No existing file is ever overwritten: a template copy, linear template, or catalog
      document already sitting under the new name keeps its own content — the source stays
      in place and the pair is not counted.
    - A catalog document counts as sitting under the new name in either form, as a lone file or as the note of its
      own folder, and nothing is renamed then.
    - A renamed document that is its folder's note takes the folder along under the new name.
    - A document retyped only through its `spec_role` keeps its filename; the on-disk rename
      requires the `spec_doc_type` match.

  Args:
    repo: Absolute repository root (holds `.claude/lazy.settings.json`).
    old: The type name being retired.
    new: The type name replacing it.

  Returns:
    `{"declaration": bool, "docs": N, "files": M, "template": bool, "classes": K, "copies": C,
    "roles": R}` — whether the declaration moved, how many documents were retyped, how many
    were also renamed on disk, whether the linear template moved, how many review classes
    followed, how many other template files were moved or retyped in place, and how many
    documents had their `spec_role` rewritten.
  """

  # Contract:
  # Idempotent, commit-free, and overwrite-free — a second run finds nothing under the
  # retired name and reports zero in every counter, and nothing is ever staged or committed:
  # every change lands in the worktree for the caller to fold into its own commit. A file already
  # existing under the new name — template copy, linear template, or catalog document in either form — keeps its
  # own content, the source staying in place and the pair uncounted. The on-disk rename fires
  # only on a `spec_doc_type` match; a document retyped through `spec_role` alone keeps its
  # filename.

  # resolve the content root and zero every counter the summary reports
  content_root = spec_paths.spec_content_root(spec_paths.find_settings_root(repo))
  docs = 0
  files = 0
  roles = 0
  folders: list[Path] = []
  for dirpath, _dirnames, filenames in os.walk(content_root):
    for name in filenames:
      # guard: only markdown files carry spec frontmatter
      if not name.endswith(_MD_SUFFIX):
        continue
      path = Path(dirpath) / name
      updated, typed, roled = _retype_frontmatter(spec_paths.read_text(path), old, new)

      # guard: a document of another type and role is none of this rename's business
      if not typed and not roled:
        continue
      spec_paths.write_text_atomic(path, updated)
      docs += typed
      roles += roled

      # a document named after its own type follows the rename; a custom name is kept
      if typed and name == f"{old}{_MD_SUFFIX}":
        renamed = path.with_name(f"{new}{_MD_SUFFIX}")

        # a document that is its folder's note takes the folder along, so the new name has to be free for both
        in_folder = path.parent.name == old and doc_paths.is_document(path)
        base = path.parent.parent if in_folder else path.parent
        taken = [ renamed, base / f"{new}{_MD_SUFFIX}", base / new ]

        # move the file only when nothing already holds the new name — that one keeps its content
        if not any(place.exists() for place in taken):
          shutil.copy2(path, renamed)
          path.unlink()
          files += 1
          if in_folder:
            folders.append(path.parent)

  # a document's own folder follows its note once the walk has left it
  for folder in folders:
    folder.rename(folder.with_name(new))
  return { _OUT_DECLARATION: _rename_declaration(old, new), _OUT_DOCS: docs, _OUT_FILES: files,
           _OUT_TEMPLATE: _rename_template(old, new), _OUT_CLASSES: _rename_classes(repo, old, new),
           _OUT_COPIES: _rename_copies(repo, old, new), _OUT_ROLES: roles }


def _find_all_spec_templates(repo: Path) -> list[tuple[Path, str | None]]:
  """
  List every consumer template under the template-context directories, with the product layer it belongs to.

  Args:
    repo: Repository root holding `.claude/templates/`.

  Returns:
    `(path, product)` pairs sorted by path; `product` is the first subdirectory under the context directory, or
    None for a file directly in it.
  """
  base = repo / _K.SETTINGS_REL.parent / _K.TEMPLATES_DIR

  # guard: a repo without consumer templates has nothing to list
  if not base.is_dir():
    return []

  # every markdown file below each `spec.<context>/`, at any depth
  found: list[tuple[Path, str | None]] = []
  for context in sorted(os.listdir(base)):
    context_dir = base / context

    # guard: only template-context directories hold spec templates
    if not context.startswith(_SPEC_TMPL_PREFIX) or not context_dir.is_dir():
      continue
    for dirpath, _dirnames, filenames in os.walk(context_dir):
      rel_parts = Path(dirpath).relative_to(context_dir).parts
      product = rel_parts[0] if rel_parts else None
      found.extend((Path(dirpath) / name, product) for name in filenames if name.endswith(_MD_SUFFIX))
  return sorted(found, key = lambda pair: pair[0])


def verify_templates(repo: Path) -> dict:
  """
  Check that every typed consumer spec template names a declared document type.

  A baseline template is accepted when the shipped set or any registered product declares its type; a template under
  a product's override folder is accepted only when that product's own scope declares it.

  Args:
    repo: Repository root holding `.claude/templates/` and `.claude/lazy.settings.json`.

  Returns:
    The `outcome` (`nothing-to-check`, `ok` or `unknown-type`), the count of typed templates `checked`, and the
    `unknown` entries naming each offending file, its type and its product layer.

  Raises:
    ValueError: If a settings file the declarations depend on cannot be read; a `spec_paths.SettingsError`
      naming the settings file.
  """
  typed = [ (path, product, doc_type_of(path)) for path, product in _find_all_spec_templates(repo) ]
  typed = [ entry for entry in typed if entry[2] ]

  # guard: no template carries a type, so there is nothing to resolve and no settings to read
  if not typed:
    return { _OUT_OUTCOME: _OUTCOME_NOTHING, _OUT_CHECKED: 0, _OUT_UNKNOWN: [] }

  # Domain(spec.declarations):
  # # Where a template's document type must be declared
  # A consumer template names the document type it produces, and that type is legitimate only when some declaration
  # stands behind it. Which declarations count depends on where the template lives. A baseline template sits in the
  # project-wide template folder and serves every product, so its type is accepted when the shipped declarations or
  # the
  # declarations of any registered product cover it. A template in a product's override folder serves that product
  # alone, so its type is accepted only when that product's own scope declares it: the shipped declarations, its own,
  # and those of the products enclosing it. A declaration made by any other product never legitimises an override,
  # because that product's types are not visible to this one.

  # the scopes a type may be declared in: the product's own for an override, any product's for a baseline
  products = resolve_product.load_products(repo)
  scopes: dict[str | None, set[str]] = { None: set(declared_types(repo, None, products = products)) }
  for key in products:
    scopes[None].update(declared_types(repo, key, products = products))

  # walk the typed templates, each checked against the scope of its product layer
  unknown: list[dict] = []
  for path, product, doc_type in typed:
    # opt: the product registry and the shipped declarations stay fixed for the whole call
    if product not in scopes:
      scopes[product] = set(declared_types(repo, product, products = products))

    # a type its scope does not declare is reported with its file and product layer
    if doc_type not in scopes[product]:
      unknown.append({ _OUT_FILE: path.relative_to(repo).as_posix(), _OUT_DOC_TYPE: doc_type,
                       _OUT_PRODUCT: product })

  # the outcome follows from whether anything stayed undeclared
  return { _OUT_OUTCOME: _OUTCOME_UNKNOWN if unknown else _OUTCOME_OK, _OUT_CHECKED: len(typed),
           _OUT_UNKNOWN: unknown }


def main(argv: list[str]) -> int:
  """
  Run the `doc-type` subcommand: read a document's type or a type's declaration, rename a type, or check templates.

  Args:
    argv: Subcommand argv tail (`of <file>`, `resolve <type>`, `list`, `backfill`, `rename <old> <new>`, or
      `templates`).

  Returns:
    Exit code: `0` on success, including `templates`, which prints its JSON outcome and exits `0`; `1` when `resolve`
    finds no declaration; `2` on argparse failure or when the settings cannot be read during `resolve`, `list` or
    `templates` (the message goes to stderr).
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs doc-type")
  # waiver: argparse CLI signature -- subparser slot each verb registers into
  sub = parser.add_subparsers(dest = "verb", required = True)
  # waiver: argparse CLI signature -- positional argument name
  sub.add_parser(_VERB_OF).add_argument("file", type = Path)
  p_resolve = sub.add_parser(_VERB_RESOLVE)
  # waiver: argparse CLI signature -- positional argument name
  p_resolve.add_argument("doc_type")
  for verb_parser in (p_resolve, sub.add_parser(_VERB_LIST)):
    # waiver: argparse CLI signature -- option flag + default
    verb_parser.add_argument("--product", default = None)
    # waiver: argparse CLI signature -- option flag + default
    verb_parser.add_argument("--cwd", default = None)
  for verb in (_VERB_BACKFILL, _VERB_TEMPLATES):
    # waiver: argparse CLI signature -- option flag + default
    sub.add_parser(verb).add_argument("--cwd", default = None)
  p_rename = sub.add_parser(_VERB_RENAME)
  # waiver: argparse CLI signature -- positional argument names
  p_rename.add_argument("old")
  # waiver: argparse CLI signature -- positional argument names
  p_rename.add_argument("new")
  # waiver: argparse CLI signature -- option flag + default
  p_rename.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # `of` needs no repo at all — the answer lives in the document's own frontmatter
  if args.verb == _VERB_OF:
    print(json.dumps({ _OUT_DOC_TYPE: doc_type_of(args.file.resolve()) }))
    return 0

  # the remaining verbs all work against the nearest settings root above `--cwd`, else `$LAZY_REPO_ROOT`, else the
  # working directory, within its checkout
  repo = spec_locator.query_settings_root(args.cwd)
  if args.verb == _VERB_BACKFILL:
    print(json.dumps(backfill(repo)))
    return 0
  if args.verb == _VERB_RENAME:
    print(json.dumps(rename(repo, args.old, args.new)))
    return 0

  # the declaration readers refuse settings they cannot read; the refusal is the answer, never a shipped-only one
  try:
    if args.verb == _VERB_LIST:
      print(json.dumps({ _OUT_TYPES: sorted(declared_types(repo, args.product)) }))
      return 0
    if args.verb == _VERB_TEMPLATES:
      print(json.dumps(verify_templates(repo)))
      return 0
    declaration = resolve(repo, args.doc_type, args.product)
  except spec_paths.SettingsError as error:
    sys.stderr.write(f"{error}\n")
    return 2

  # no declaration anywhere is the verb's not-declared answer, which the caller's validation reads off exit code 1
  if declaration is None:
    print(json.dumps({ _OUT_DECLARED: False, _K.DOC_TYPE: args.doc_type }))
    return 1
  print(json.dumps({ _OUT_DECLARED: True, _K.DOC_TYPE: args.doc_type, **declaration }))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
