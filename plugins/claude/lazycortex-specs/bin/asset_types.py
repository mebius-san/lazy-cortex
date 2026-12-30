"""
Asset-type declarations for the spec catalog — the `asset-type` CLI's resolver half.

An asset's kind is the `spec_asset_type` frontmatter key on its status folder-note, and the set
of legal values is open: this plugin ships five spawnable declarations in
`references/lazy-spec.asset-types.json` (`feature`, `change`, `bug`, `content`, `research`),
which also holds the two level entries `catalog` and `product` — those carry no `default_path`,
name no folder a request can spawn into, and exist only to give a level note its icon and
playbook. A product declares its own under
`products[<key>].asset_types.<name>` in `.claude/lazy.settings.json`.

A declaration carries the icon (and optional colour) the folder is painted with, the playbook
the coordinator loads for the type, the folder name a new asset of the type lands in by
default, and the document it starts from as a `<file>:<doc_type>` pair. A type may borrow another
type's playbook with `alias_of` while keeping its own identity; an alias of an alias is refused
rather than followed.

Every consumer asks here instead of matching a folder name against a closed list.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_shelves  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# ----------------------------------------------------------------------------------------
class AssetTypeField:
  """
  Field names an asset-type declaration carries.

  Attributes:
    ICON: Iconize icon name the asset folder is painted with.
    COLOR: Optional iconize colour paired with the icon.
    PLAYBOOK: Reference of the playbook the coordinator loads for the type.
    ALIAS_OF: Name of the concrete type this one borrows its playbook from.
    DEFAULT_PATH: Folder name a new asset of the type lands in when the caller names none.
    START_DOC: The type's starting document as a `<file>:<doc_type>` token.
    GUIDELINES: Repo-relative guideline paths every job on an asset of the type carries,
      whatever role it dispatches — a content type's record schema lives here.
  """

  # Iconize icon name the asset folder is painted with.
  ICON = "icon"
  # Optional iconize colour paired with the icon.
  COLOR = "color"
  # Reference of the playbook the coordinator loads for the type.
  PLAYBOOK = "playbook"
  # Name of the concrete type this one borrows its playbook from.
  ALIAS_OF = "alias_of"
  # Folder name a new asset of the type lands in when the caller names none.
  DEFAULT_PATH = "default_path"
  # The type's starting document as a `<file>:<doc_type>` token.
  START_DOC = "start_doc"
  # Repo-relative guideline paths every job on an asset of the type carries, whatever role it dispatches — a content
  # type's record schema lives here.
  GUIDELINES = "guidelines"


# ----------------------------------------------------------------------------------------
class _K:
  """
  Path, settings-key, and frontmatter constants used by the declaration resolver.

  Attributes:
    ASSET_TYPES: Settings key holding a product's own asset-type declarations.
    PRODUCTS: Settings key holding the product registry.
    REFERENCES_DIR: The plugin subdirectory holding the shipped declaration file.
    DEFAULTS_FILE: Filename of the shipped declaration file.
    SETTINGS_REL: Repo-relative path of the settings file.
    ENCODING: File encoding used throughout this module.
    START_DOC_SEP: Separator between the file and the document type in a `start_doc` token.
    MD_SUFFIX: Filename suffix every spec document carries.
    SPEC_ROLE: Frontmatter key naming a document's role.
    STATUS_ROLE: The `spec_role` value marking a status folder-note.
    TOUCHED: Result field counting notes the backfill wrote to.
    SKIPPED: Result field counting notes the backfill left alone.
    PATHS: Result field listing the notes the backfill wrote, or would write.
  """

  # Settings key holding a product's own asset-type declarations.
  ASSET_TYPES = "asset_types"
  # Settings key holding the product registry.
  PRODUCTS = "products"
  # The plugin subdirectory holding the shipped declaration file.
  REFERENCES_DIR = "references"
  # Filename of the shipped declaration file.
  DEFAULTS_FILE = "lazy-spec.asset-types.json"
  # Repo-relative path of the settings file.
  SETTINGS_REL = Path(".claude") / "lazy.settings.json"
  # File encoding used throughout this module.
  ENCODING = "utf-8"
  # Separator between the file and the document type in a `start_doc` token.
  START_DOC_SEP = ":"
  # Filename suffix every spec document carries.
  MD_SUFFIX = ".md"
  # Frontmatter key naming a document's role.
  SPEC_ROLE = "spec_role"
  # The `spec_role` value marking a status folder-note.
  STATUS_ROLE = "status"
  # Result field counting notes the backfill wrote to.
  TOUCHED = "touched"
  # Result field counting notes the backfill left alone.
  SKIPPED = "skipped"
  # Result field listing the notes the backfill wrote, or would write.
  PATHS = "paths"


_TYPE_KEY = spec_keys.AssetTypeKey.TYPE
_UNKNOWN = spec_keys.AssetTypeKey.UNKNOWN

# The frontmatter line the new key is inserted after — every status folder-note the catalog
# scaffolds carries `spec_role: status` above its body.
_FM_ANCHOR_RE = re.compile(r"(?m)^spec_role\s*:.*$")

# waiver: CLI verb tokens -- dispatch keys for this module's own argparse router
_VERB_OF = "of"
_VERB_BACKFILL = "backfill"
_OUT_ASSET_TYPE = "asset_type"


def _plugin_root() -> Path:
  """
  Return the lazycortex-specs plugin root (parent of this script's `bin/`).

  Returns:
    Absolute path of the plugin root directory.
  """
  return Path(__file__).resolve().parent.parent


# opt: read once per process — the shipped file never changes at runtime and callers never mutate the mapping
@lru_cache(maxsize = 1)
def builtin_defaults() -> dict[str, dict]:
  """
  Read the plugin's own asset-type declarations.

  Guarantees:
    - The returned mapping is the single instance shared by every caller in the process;
      callers MUST treat it as read-only and copy it before mutating.

  Returns:
    Mapping of type name to its declaration dict, exactly as shipped.
  """

  # Contract:
  # The returned mapping is the single instance shared by every caller in the process.
  # Callers MUST treat it as read-only and copy it before making any mutation.

  # the shipped reference file, parsed once per process
  shipped = (_plugin_root() / _K.REFERENCES_DIR / _K.DEFAULTS_FILE).read_text(encoding = _K.ENCODING)
  return json.loads(shipped).get(_K.ASSET_TYPES) or {}


def declared(record: dict) -> dict[str, dict]:
  """
  Return every asset type visible in one product's scope.

  The product's own declarations merge key-by-key over the shipped ones, so a product may
  replace a single field of a shipped type without restating the rest.

  Args:
    record: The product's settings record, or `{}` when the caller has no product in scope.

  Returns:
    Mapping of type name to its merged declaration dict.
  """
  merged = dict(builtin_defaults())
  for name, decl in ((record or {}).get(_K.ASSET_TYPES) or {}).items():
    merged[name] = { **merged.get(name, {}), **decl }
  return merged


def resolve(asset_type: str, record: dict) -> dict | None:
  """
  Resolve one asset type's declaration in a product's scope.

  Args:
    asset_type: The `spec_asset_type` value to look up.
    record: The product's settings record, or `{}` to consult only the shipped set.

  Returns:
    The merged declaration dict, or None when neither the plugin nor the product declares it.
  """

  # Domain(spec.declarations):
  # # Asset kind rests on a declaration, not a closed list
  # An asset's kind is only ever what some declaration names — the plugin's own shipped set,
  # extended or overridden per product — never a value checked against a fixed catalogue baked
  # into the tooling. A kind nobody declared is simply absent from the registry, not rejected
  # as invalid; consulting the declaration is the only way any consumer learns what a kind
  # implies — its icon, its playbook, the place it defaults into (a folder under the product
  # root, or that root itself when the declaration names it), or its starting
  # document.

  # ask the declaration directly rather than testing membership in a closed set
  return declared(record).get(asset_type)


def alias_base(asset_type: str, record: dict) -> str:
  """
  Resolve the concrete type an alias borrows its declaration from.

  Args:
    asset_type: The type whose alias target is wanted.
    record: The product's settings record, or `{}` to consult only the shipped set.

  Returns:
    The base type's name, or the empty string when the type is concrete or undeclared.

  Raises:
    ValueError: When the alias names an unknown base, a base that is itself an alias, or the `release` type.
  """

  # Domain(spec.declarations):
  # # Playbook aliasing reaches exactly one hop
  # A type declaration may name another type as its alias base to reuse that type's playbook
  # without duplicating the reference, letting several kinds be coordinated identically while
  # remaining distinct kinds of their own. Only the playbook is borrowed this way — the icon,
  # the default folder, and the starting document always stay the alias's
  # own. The base a declaration names must itself be a concrete type, never another alias, so
  # resolving which playbook a type ultimately uses never depends on the order aliases happen
  # to be declared in. The release type can never be an alias base: a release is created only
  # by the product's release-start step, and the release gate ladder belongs to the release
  # type alone.

  # guard: a concrete type borrows nothing — nothing further to validate
  if not (base := (resolve(asset_type, record) or {}).get(AssetTypeField.ALIAS_OF, "")):
    return ""

  # guard: a release note is scaffolded only by `Start release`, and its ladder belongs to the literal type alone
  if base == spec_keys.ReleaseKey.ASSET_TYPE:
    raise ValueError(f"{AssetTypeField.ALIAS_OF} of {asset_type!r} names {base!r} — "
                     "a release is never an alias base")

  # guard: an alias pointing at nothing has no declaration to borrow
  if (target := resolve(base, record)) is None:
    raise ValueError(f"{AssetTypeField.ALIAS_OF} of {asset_type!r} names an undeclared base type {base!r}")

  # guard: an alias chain would make resolution order-dependent — one hop only
  if target.get(AssetTypeField.ALIAS_OF):
    raise ValueError(f"{AssetTypeField.ALIAS_OF} of {asset_type!r} names {base!r}, which is itself "
                     f"an {AssetTypeField.ALIAS_OF} type — alias chains are not allowed")
  return base


def _effective(asset_type: str, record: dict) -> dict:
  """
  Resolve the declaration a type reads its playbook from, following one alias hop.

  Only the playbook is borrowed. Identity — the folder an asset lands in, the icon its folder
  is painted with, and the document it starts from — stays the alias's own,
  so an alias is a kind of its own that happens to be coordinated like its base.

  Args:
    asset_type: The type being resolved.
    record: The product's settings record, or `{}` to consult only the shipped set.

  Returns:
    The type's own declaration with the base type's fields underneath it, or `{}` when the
    type is undeclared.

  Raises:
    ValueError: Propagated from `alias_base` when `asset_type` aliases an undeclared base type,
      or a base that is itself an alias.
  """
  own = resolve(asset_type, record)

  # guard: an undeclared type has nothing to fall back to
  if own is None:
    return {}

  # an alias lays its own fields over the base type's; a type that borrows from no base stands alone
  base = alias_base(asset_type, record)
  return { **(resolve(base, record) or {}), **own } if base else own


def icon_color(asset_type: str, record: dict) -> tuple[str, str] | None:
  """
  Resolve the icon and colour an asset of this type is painted with.

  Args:
    asset_type: The type being painted.
    record: The product's settings record, or `{}` to consult only the shipped set.

  Returns:
    An `(icon, color)` pair with an empty colour when the declaration names none, or None
    when the type is undeclared.
  """
  decl = resolve(asset_type, record)

  # guard: an undeclared type has no paint to report
  if decl is None:
    return None
  return decl.get(AssetTypeField.ICON, ""), decl.get(AssetTypeField.COLOR, "")


def playbook_ref(asset_type: str, record: dict) -> str:
  """
  Resolve the playbook reference the coordinator loads for one asset type.

  Args:
    asset_type: The type being coordinated.
    record: The product's settings record, or `{}` to consult only the shipped set.

  Returns:
    The playbook reference, or the empty string when the type is undeclared or names none.
  """
  return _effective(asset_type, record).get(AssetTypeField.PLAYBOOK, "")


def default_path(asset_type: str, record: dict) -> str:
  """
  Resolve the folder name a new asset of this type lands in when the caller names none.

  Args:
    asset_type: The type being created.
    record: The product's settings record, or `{}` to consult only the shipped set.

  Returns:
    The declared folder name, falling back to the type's own name. `"."` names the product
    root and is returned as it is; a missing or empty key falls back to the type's own name.
  """
  return (resolve(asset_type, record) or {}).get(AssetTypeField.DEFAULT_PATH, "") or asset_type


def start_doc(asset_type: str, record: dict) -> tuple[str, str]:
  """
  Resolve the document a new asset of this type starts from.

  Args:
    asset_type: The type being created.
    record: The product's settings record, or `{}` to consult only the shipped set.

  Returns:
    A `(filename, doc_type)` pair, both empty when the type declares no starting document.
  """
  token = (resolve(asset_type, record) or {}).get(AssetTypeField.START_DOC, "")

  # guard: a type declaring no starting document has no pair to split
  if _K.START_DOC_SEP not in token:
    return "", ""

  # the token names the file before the separator and its document type after it
  name, _sep, doc_type = token.partition(_K.START_DOC_SEP)
  return name, doc_type


def guidelines(asset_type: str, record: dict) -> list[str]:
  """
  Resolve the guideline paths every job on an asset of this type carries, whatever its role.

  Args:
    asset_type: The type of the asset being dispatched on.
    record: The product's settings record, or `{}` to consult only the shipped set.

  Returns:
    The declared repo-relative paths, empty when the type declares none.
  """
  return list((resolve(asset_type, record) or {}).get(AssetTypeField.GUIDELINES) or [])


def type_of(note: Path) -> str:
  """
  Read one status folder-note's `spec_asset_type` frontmatter value.

  The folder name is never consulted — a note under `ideas/` carrying `spec_asset_type: bug`
  is a bug.

  Guarantees:
    - The folder holding the note is never consulted; only the note's own frontmatter
      determines the returned type.

  Args:
    note: The status folder-note to read.

  Returns:
    The declared type name, or the empty string when the key is absent.
  """

  # Contract:
  # The folder holding the note is NEVER consulted; only the note's own frontmatter determines
  # the returned type.

  # the note's own frontmatter names its type
  fm_values, _fm_end = spec_frontmatter.parse(note.read_text(encoding = _K.ENCODING))
  return fm_values.get(_TYPE_KEY, "")


def folder_map(repo: Path) -> dict[str, str]:
  """
  Build the folder-name to type-name map a legacy note's or a legacy spawn path's type is derived from.

  Every declared type contributes both its `default_path` and its own name, so an operator's
  type whose folder is named after the type itself resolves the same way a shipped one does.

  Args:
    repo: Repository root holding `.claude/lazy.settings.json`.

  Returns:
    Mapping of folder name to the type it implies. Settings that cannot be read or do not parse, a JSON
    document that is not an object included, contribute nothing: the map is then built from the shipped
    types alone.
  """
  records: list[dict] = [ {} ]
  path = repo / _K.SETTINGS_REL
  if path.is_file():
    # guard: settings that cannot be read or do not parse declare nothing; `ValueError` covers a JSON syntax error,
    # bytes that are not UTF-8 text and JSON that is not an object
    try:
      products = spec_paths.read_settings(path).get(_K.PRODUCTS)
    except (OSError, ValueError):
      products = None
    records = [
        rec for rec in (products.values() if isinstance(products, dict) else ()) if isinstance(rec, dict)
    ] or [ {} ]

  # Domain(spec.declarations):
  # # Legacy asset typing follows the folder it sits in
  # A status note that predates explicit typing carries no kind of its own, so one is inferred
  # from the folder that holds it: a folder declared as a type's own default location, or
  # simply named after the type itself, identifies every legacy asset it contains. A folder no
  # declaration recognizes yields no guess at all — the asset is left with an explicit
  # unresolved-kind marker instead, to be typed later once someone judges what it actually is.
  # The folder of the released or the cancelled assets says nothing about a kind: a finished asset is
  # judged by the folder it was in while in work.

  # a later product's declaration may name the same folder; first writer wins, which keeps the
  # shipped set authoritative for the folder names it already owns
  mapping: dict[str, str] = {}
  for record in records:
    for name in declared(record):
      for folder in ( default_path(name, record), name ):
        mapping.setdefault(folder, name)
  return mapping


def _insert_type(fm_text: str, asset_type: str) -> tuple[str, int]:
  """
  Insert a `spec_asset_type` line into a frontmatter block, right below its `spec_role` line.

  Args:
    fm_text: The note's frontmatter block, fences included.
    asset_type: The type name to write.

  Returns:
    A two-tuple `(new_frontmatter, insertions)`; `insertions` is `0` when there is no anchor
    line to write under.
  """
  line = f"{_TYPE_KEY}: {asset_type}"
  return _FM_ANCHOR_RE.subn(lambda hit: f"{hit.group(0)}\n{line}", fm_text, count = 1)


def backfill(repo: Path, *, dry_run: bool = False, with_paths: bool = False) -> dict:
  """
  Walk the spec content-root and add `spec_asset_type` to every status folder-note missing it.

  The type is derived from the folder holding the asset when a declared `default_path` names it
  — `bugs/crash/crash.md` is a `bug`; an asset at the product root or in an operator's folder
  yields the `unknown` sentinel, which the coordinator resolves on its own wake. Idempotent: a
  note already carrying the key is left alone and counted `skipped`. Never commits — the caller
  owns that.

  Guarantees:
    - A note that already carries `spec_asset_type` is left unchanged and counted as skipped.
    - The run never stages or commits its changes; the caller owns the commit.
    - A dry run writes no file and reports the same counts, and the same paths, a real run would.

  Args:
    repo: Absolute repository root (holds `.claude/lazy.settings.json`).
    dry_run: When True, count what would change and write nothing.
    with_paths: When True, add the `paths` key to the result.

  Returns:
    `{"touched": N, "skipped": M}` — `N` notes gained (or would gain) the key, `M` already carried it. With
    `with_paths`, the result also carries `paths`: the sorted, settings-root-relative posix paths of the notes
    written, or on a dry run due to be written; without it the key is absent.
  """

  # Contract:
  # A note that already carries `spec_asset_type` is left completely unchanged and counted as
  # skipped; the run NEVER rewrites an existing value.

  # Contract:
  # The run NEVER stages or commits its changes; the caller owns the commit.

  # Contract:
  # A dry run MUST write no file and MUST report the same counts, and the same `paths`, a real run over the same
  # tree would; a caller relies on the listed paths being exactly the notes a real run writes.

  settings_root = spec_paths.find_settings_root(repo)
  content_root = spec_paths.spec_content_root(settings_root)
  mapping = folder_map(settings_root)
  touched = 0
  skipped = 0
  written: list[str] = []
  for dirpath, _dirnames, filenames in os.walk(content_root):
    folder = Path(dirpath)
    name = f"{folder.name}{_K.MD_SUFFIX}"

    # guard: a status folder-note is always named after its own folder
    if name not in filenames:
      continue

    # the note's text and frontmatter, read once for the role check and the type write below
    note = folder / name
    text = spec_paths.read_text(note)
    fm_values, fm_end = spec_frontmatter.parse(text)

    # guard: only a status folder-note carries the asset's own type
    if fm_values.get(_K.SPEC_ROLE) != _K.STATUS_ROLE:
      continue

    # guard: already typed — idempotent no-op
    if _TYPE_KEY in fm_values:
      skipped += 1
      continue

    # the type the note's group folder maps to goes into its frontmatter, the unknown marker for an unmapped one
    new_fm, count = _insert_type(text[:fm_end], mapping.get(asset_shelves.group_folder(folder).name, _UNKNOWN))

    # guard: no anchor line to insert after — leave the note for the doctor to report
    if count != 1:
      skipped += 1
      continue

    # a dry run only names the note it would write
    if not dry_run:
      spec_paths.write_text_atomic(note, new_fm + text[fm_end:])
    written.append(note.relative_to(settings_root).as_posix())
    touched += 1

  # the counts, and on request the notes written or due to be written
  result: dict = { _K.TOUCHED: touched, _K.SKIPPED: skipped }
  if with_paths:
    result[_K.PATHS] = sorted(written)
  return result


def main(argv: list[str]) -> int:
  """
  Run one `asset-type` subcommand from the command line, printing its result as JSON.

  Args:
    argv: Argument list, excluding the program name.

  Returns:
    Exit code: `0` on success, `2` on bad arguments.
  """
  # waiver: argparse CLI signature -- program name shown in usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs asset-type")
  # waiver: argparse CLI signature -- subparser slot each verb registers into
  verbs = parser.add_subparsers(dest = "verb", required = True)
  p_of = verbs.add_parser(_VERB_OF)
  # waiver: argparse CLI signature -- positional argument name
  p_of.add_argument("note", type = Path)
  p_backfill = verbs.add_parser(_VERB_BACKFILL)
  # waiver: argparse CLI signature -- option flag + default
  p_backfill.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # `of` needs no repo at all — the answer lives in the note's own frontmatter
  if args.verb == _VERB_OF:
    print(json.dumps({ _OUT_ASSET_TYPE: type_of(args.note) }))
    return 0

  # the only remaining verb — argparse rejected anything else before reaching here
  print(json.dumps(backfill(spec_locator.query_settings_root(args.cwd))))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
