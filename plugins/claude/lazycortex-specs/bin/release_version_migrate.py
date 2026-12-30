"""
Logic behind the `lazycortex-specs migrate-release-version` verb.

Moves a consumer to versions composed of numbers. The setting that named one version file became a list, and a
product whose version already stands above what its release numbers give keeps choosing its version by content. The
verb changes settings alone, only through the core CLI, and never commits.
"""
from __future__ import annotations

import argparse
import json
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
import release_delta  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_deploy_migrate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_version  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import version_files  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import ReleaseConfigKey, ReleaseKey, VersionSchemeKind  # noqa: E402


# The tracked settings file and its gitignored local overlay, and the products section.
_SETTINGS_REL = Path(".claude") / "lazy.settings.json"
_LOCAL_REL = Path(".claude") / "lazy.settings.local.json"
_PRODUCTS_SECTION = "products"
_SPEC_PATH_KEY = "spec_path"

# The separator of a reported dotted settings path.
_PATH_SEP = "."

_ENCODING = "utf-8"

# The result's wire-shape keys, read by the migration step and the tests.
_RENAMED_KEY = "renamed"
_OPTED_OUT_KEY = "opted_out"

# The exit code of a failed run, told apart from both `--check` answers.
_EXIT_FAILED = 2


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Move the repository's settings to versions composed of numbers.

  A `release.manifest` setting becomes a `release.version_files` list; beside an existing list it is dropped. A
  product that composed numbering would take below a version it has keeps choosing its version by content, judged by
  the `release` section the release verbs read for it, an ancestor's when it declares none.

  Guarantees:
    - In each settings layer, the tracked file and the local overlay, only two things change: `release.manifest`
      becomes `release.version_files` in its place (dropped instead when the list already exists or the old value is
      empty), and a product that composed numbering would take below a version it has gains
      `release.version_scheme`: its next release, or the next build of its open release, would be below the present
      version, or the release after the open one would be below that build or below the present version.
    - A product that gains the scheme and has no `release` section of its own also gets the inherited keys copied
      beside it, because a section of its own would otherwise hide them.
    - Every other key keeps its value and order, and a layer with nothing to change is not written.
    - One layer's content never lands in the other, and an absent local overlay is never created.
    - A dry run writes nothing.
    - A second run over the output of a first run changes nothing.
    - No note is touched, and nothing is committed.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    A dict with two lists: `renamed`, the dotted paths `products.<key>.release.manifest` found in either layer, and
    `opted_out`, the keys of the products that keep choosing their version by content.

  Raises:
    FileNotFoundError: If no settings file exists at or above `repo`.
    ValueError: If the settings or a release note cannot be read as expected.
    OSError: If a file cannot be read.
    RuntimeError: If a core call fails, times out or cannot be resolved.
    spec_paths.VaultRootError: If `spec.vault_root` is invalid when the content root is resolved.
  """

  # Contract:
  # In each settings layer, the tracked file and the local overlay, only two things change (plus the inherited keys
  # below): `release.manifest` becomes `release.version_files` in its place (dropped instead when the list already
  # exists or the old value is empty), and a product that composed numbering would take below a version it has
  # gains `release.version_scheme`: its next release, or the next build of its open release, would be below the
  # present version, or the release after the open one would be below that build. Every other key keeps its value
  # and order, a layer with nothing to change is not written, one layer's content never lands in the other, and an
  # absent overlay is never created.

  # Contract:
  # A product opted out while it has no `release` section of its own MUST get the keys of the section it inherits
  # copied beside `release.version_scheme`, so nothing it inherited is lost. The ancestor's section keeps its keys,
  # apart from the `release.manifest` rename.

  # Contract:
  # A dry run MUST write nothing, a second run over the output of a first run MUST change nothing, no note is
  # touched, and nothing is ever committed.

  root = spec_paths.require_settings_root(repo)
  tracked = spec_paths.read_settings(root / _SETTINGS_REL).get(_PRODUCTS_SECTION)

  # the overlay is read alone; an absent one carries nothing and is never created
  local_path = root / _LOCAL_REL
  local = spec_paths.read_settings(local_path).get(_PRODUCTS_SECTION) if local_path.is_file() else None

  # each layer with the old key renamed, then the products the numbering would take below their present version
  layers: list[dict] = []
  renamed: list[str] = []
  for section in ( tracked, local ):
    products, paths = _rename_manifest(section)
    layers.append(products)
    renamed.extend(path for path in paths if path not in renamed)

  # the merged view tells who owns releases and what is declared; its old keys are read as the renamed ones
  registry, _renamed = _rename_manifest(resolve_product.read_runtime_products(root))
  opted_out = _find_all_falling(root, registry)

  # a product is opted out in the layer that declares it, the tracked one first
  for key in opted_out:
    _copy_inherited(root, key, registry, layers)
    index = next(position for position, products in enumerate(layers)
                 if _SPEC_PATH_KEY in ( products.get(key) or {} ))
    record = layers[index][key]
    kept_off = { **( record.get(ReleaseConfigKey.SECTION) or {} ),
                 ReleaseConfigKey.VERSION_SCHEME: VersionSchemeKind.DELTA }
    layers[index][key] = { **record, ReleaseConfigKey.SECTION: kept_off }
  changed = [ products != ( section or {} ) for products, section in zip(layers, ( tracked, local ), strict = True) ]

  # a layer that changed goes back to its own file through the core verb
  if not dry_run:
    for products, is_changed, scope in zip(layers, changed, release_deploy_migrate.LAYER_ARGS, strict = True):
      if is_changed:
        release_deploy_migrate.write_products(root, *scope, payload = json.dumps(products))
  return { _RENAMED_KEY: renamed, _OPTED_OUT_KEY: opted_out }


def _copy_inherited(root: Path, key: str, registry: dict, layers: list[dict]) -> None:
  # guard: a product with a section of its own inherits none
  if registry[key].get(ReleaseConfigKey.SECTION):
    return

  # a section of its own will replace the one the nearest ancestor declares, so each layer copies its own part of it
  chain = resolve_product.ancestor_chain(root, key, products = registry)
  nearest = next(( link for link in reversed(chain) if registry[link].get(ReleaseConfigKey.SECTION) ), "")
  for products in layers:
    inherited = ( products.get(nearest) or {} ).get(ReleaseConfigKey.SECTION)
    if inherited:
      products[key] = { **( products.get(key) or {} ), ReleaseConfigKey.SECTION: dict(inherited) }


def _rename_manifest(products: dict | None) -> tuple[dict, list[str]]:
  """
  Rename the retired version-file setting in every product of one products section.

  Args:
    products: The products section as stored, or None for a layer without one.

  Returns:
    The migrated section, and the dotted paths of the retired settings found, in settings order.
  """
  # one pass in stored order, so every product and every other key stays where it was
  migrated: dict = {}
  renamed: list[str] = []
  for product, record in ( products or {} ).items():
    release = record.get(ReleaseConfigKey.SECTION) if isinstance(record, dict) else None

    # guard: the schema-version entry and a product without the retired key go back as read
    if not isinstance(release, dict) or version_files.RETIRED_KEY not in release:
      migrated[product] = record
      continue
    migrated[product] = { **record, ReleaseConfigKey.SECTION: _rename_in_release(release) }
    path = ( _PRODUCTS_SECTION, product, ReleaseConfigKey.SECTION, version_files.RETIRED_KEY )
    renamed.append(_PATH_SEP.join(path))
  return migrated, renamed


def _rename_in_release(release: dict) -> dict:
  """
  Put the version-file list in the place of the retired key of one `release` section.

  Args:
    release: The `release` section as stored.

  Returns:
    The section without the retired key. An existing list wins over it, and an empty value adds none.
  """
  # the list takes the old key's place; one the operator already wrote wins, and an empty path names no file
  kept: dict = {}
  for key, value in release.items():
    if key != version_files.RETIRED_KEY:
      kept[key] = value
    elif value and ReleaseConfigKey.VERSION_FILES not in release:
      kept[ReleaseConfigKey.VERSION_FILES] = [ value ]
  return kept


def _find_all_falling(root: Path, registry: dict) -> list[str]:
  """
  Find the release owners that composed numbering would take below a version they have.

  Args:
    root: The settings root.
    registry: The products with the local overlay merged on and the retired key read as the renamed one.

  Returns:
    The keys of those products that name no version scheme, in registry order.

  Raises:
    ValueError: If the settings or a release note cannot be read as expected.
    OSError: If a file cannot be read.
  """

  # Domain(spec.lifecycle):
  # # A product keeps its numbering when the new one would take it down
  # When versions came to be composed of the release and build numbers, a product whose next version would then be
  # below the one it has keeps the numbering it had. The next version is that of the next build of its open release,
  # or of its next release when none is open. With a release open, the release after it is judged too, because a
  # whole version the operator set may stand above what that next release would get, and then the product keeps its
  # numbering as well. A product that already chose its numbering is left as it chose.

  # only a product that owns releases has a version to judge
  owners = [ key for key, record in registry.items() if isinstance(record, dict)
             and resolve_product.find_release_owner_key(root, key, products = registry) == key ]
  return [ key for key in owners if _is_falling(root, key, registry) ]


def _read_release(root: Path, key: str, registry: dict) -> dict:
  """
  Read a product's `release` section as the release verbs read it.

  Args:
    root: The settings root.
    key: The product's key.
    registry: The products the section is resolved from.

  Returns:
    The product's own section, or an ancestor's when it declares none; empty when neither declares one.

  Raises:
    ValueError: If the settings cannot be read.
  """
  # the section as the release verbs read it, an ancestor's when the product declares none
  record = resolve_product.effective_record(root, key, products = registry, catalog_guidelines = {})
  return record.get(ReleaseConfigKey.SECTION) or {}


def _is_falling(root: Path, key: str, registry: dict) -> bool:
  """
  Tell whether composed numbering would take a product below a version it has.

  The product is judged by the `release` section the release verbs read for it. With an open release, the release
  after it is judged too, because a whole version the operator set may stand above the versions that release would
  compose.

  A version file that is missing or states no readable version is left out of the judgement.

  Args:
    root: The settings root.
    key: The product's key.
    registry: The products the product, its release owner and its open release are resolved from.

  Returns:
    True when the next release, or the next build of the open one, would be refused as too low, or when the release
    after the open one would compose a version below that build's or below what the product already has; False
    otherwise, and for a product whose `release` section names a scheme.

  Raises:
    ValueError: If the settings or a release note cannot be read as expected.
    OSError: If a file cannot be read.
  """
  release = _read_release(root, key, registry)

  # guard: a product that names its scheme has chosen already
  if ReleaseConfigKey.VERSION_SCHEME in release:
    return False

  # only the files that state a readable version tell where the product stands
  states = version_files.read_states(root, version_files.read_paths({ ReleaseConfigKey.SECTION: release }))
  readable = [ state[version_files.PATH] for state in states
               if release_version.is_version(state[version_files.VERSION]) ]
  record = { **registry[key], ReleaseConfigKey.SECTION: { **release, ReleaseConfigKey.VERSION_FILES: readable } }
  releases_dir = spec_paths.spec_content_root(root) / record[_SPEC_PATH_KEY] / ReleaseKey.FOLDER
  note = release_delta.find_open_release(root, key, products = registry)

  # the next version is refused exactly when it would be below the present one
  try:
    if note is None:
      number = release_delta.read_next_number(releases_dir)
      release_version.read_new_version(root, record, releases_dir, number, None)
    else:
      last = spec_frontmatter.parse(note.read_text(encoding = _ENCODING))[0].get(ReleaseKey.BUILD, "").strip()
      version = release_version.read_build_version(root, record, note, ( int(last) if last.isdecimal() else 0 ) + 1)

      # a whole version the operator set stands for the open release, yet the release after it must fall neither
      # below it nor below what the product already has
      following = release_version.compose(release_version.parse(version)[0], int(note.parent.name) + 1, 0)
      previous = release_version.read_previous_version(root, record, releases_dir, skip_missing = True) or version
      floor = max(release_version.parse(version), release_version.parse(previous))
      return release_version.parse(following) < floor
  except release_version.VersionBelowError:
    return True
  return False


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when a setting would change, 1 when none would.
    - Any failure of the migration exits 2 under every flag and prints no result, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--check` reports
      without writing and answers through the exit code whether anything is left to migrate, `--cwd` names a
      directory inside the repository.

  Returns:
    Exit code: with `--check`, 0 when pending work remains and 1 when none does; 0 otherwise; 2 when the migration
    failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when a setting would change, 1 when none would. Any failure
  # MUST exit 2 under every flag and print no result, so a migration step's `applies_when` predicate never reads a
  # failure as an answer.

  # the verb's flags: two ways to run without writing, and the repository root
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-release-version")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a check runs dry; any failure exits 2, so no flag ever reads a failure as an answer
  try:
    result = migrate(spec_locator.query_settings_root(args.cwd), dry_run = args.dry_run or args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, and a refused content root is a `BaseException`
  except (Exception, spec_paths.VaultRootError) as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"migrate-release-version: {error!r}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result, ensure_ascii = False))

  # only a check answers through its exit code
  if args.check:
    return 0 if any(result.values()) else 1
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
