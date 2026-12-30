"""
Logic behind the `lazycortex-specs migrate-release-deploy` verb — moves a consumer off the release deploy.

Deploying a release left the plugin: a product no longer declares deploy targets or where its tester works, and no
release note hangs a `Deploy staging` row. The verb drops the retired `release.deploy` and `release.test` objects
from every product of the tracked settings and of the gitignored local overlay beside them, and the `Deploy staging`
rows from the `# Gates` of release status notes, ticked or not. Settings are written only through the core CLI. It
never commits.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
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
import legacy_gates_migrate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import AssetTypeKey, ReleaseConfigKey, ReleaseKey, SpecKey, SpecValue  # noqa: E402


# The retired names live here, not in `spec_keys`: the plugin no longer reads any of them, and only this migration
# still has to recognise them in a consumer's files.

# The retired objects of a product's `release` section, in the order they are reported.
_RETIRED_RELEASE_KEYS = ( "deploy", "test" )

# The retired launch label of a release note.
_DEPLOY_STAGING = "Deploy staging"

# The tracked settings file and its gitignored local overlay, and the products section.
_SETTINGS_REL = Path(".claude") / "lazy.settings.json"
_LOCAL_REL = Path(".claude") / "lazy.settings.local.json"
_PRODUCTS_SECTION = "products"

# The separator of a reported dotted settings path.
_PATH_SEP = "."

# The core verb the settings are written through, and its arguments.
_CORE_SET = "settings-set"
_VERBATIM_FLAG = "--verbatim"
_SCOPE_FLAG = "--scope"
_LOCAL_SCOPE = "local"
_CWD_FLAG = "--cwd"

# The arguments that name each settings layer to the core verb: the tracked file, then the local overlay.
LAYER_ARGS = ( ( _VERBATIM_FLAG, ), ( _SCOPE_FLAG, _LOCAL_SCOPE ) )

_MD_SUFFIX = ".md"
_ENCODING = "utf-8"

# How a subprocess's undecodable output bytes are read: replaced, so odd output never raises.
_DECODE_ERRORS = "replace"

# The seconds a core call may run before it counts as failed.
_CORE_TIMEOUT_S = 120

# The result's wire-shape keys, read by the migration step and the tests.
_SETTINGS_DROPPED_KEY = "settings_dropped"
_LOCAL_SETTINGS_DROPPED_KEY = "local_settings_dropped"
_ROWS_DROPPED_KEY = "rows_dropped"

# The exit code of a failed run, told apart from both `--check` answers.
_EXIT_FAILED = 2


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Move the repository off the release deploy.

  Guarantees:
    - In each settings layer, the tracked file and the local overlay, settings change only by dropping `deploy` and
      `test` from every product's `release` object; every other key keeps its order, and a layer with nothing to
      drop is not written.
    - The tracked settings file and the local overlay are each read and written alone; what is found in one layer is
      never written to the other.
    - An absent local overlay is never created.
    - On disk only release status notes change: their `Deploy staging` rows of `# Gates`, ticked or not, leave with
      the gate callouts and group sub-headings they empty, and every other byte stays; a row in a code fence or in
      another section, and every note of another kind, are never touched.
    - Both settings layers are written before any note.
    - A dry run writes nothing and calls no core `settings-set`.
    - A second run over the output of a first run changes nothing.
    - Nothing is committed.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    The report of what changed, or would change in a dry run, as a dict with three lists:
    - `settings_dropped`: dotted paths `products.<key>.release.<deploy|test>` dropped from the tracked settings, in
      settings order.
    - `local_settings_dropped`: the same for the local overlay, empty for an absent one.
    - `rows_dropped`: settings-root-relative paths of the release notes that lose a row, in walk order (sorted
      directories and files).

  Raises:
    FileNotFoundError: If no settings file exists at or above `repo`.
    ValueError: If the tracked settings or the local overlay is unreadable or not a JSON object, or a note under the
      content root is not UTF-8 text.
    OSError: If a note cannot be read or written.
    RuntimeError: If a core call fails, times out or cannot be resolved.
    spec_paths.VaultRootError: If `spec.vault_root` is invalid when the content root is resolved.
  """

  # Contract:
  # In each settings layer, the tracked file and the local overlay, settings change only by dropping `deploy` and
  # `test` from every `products.<key>.release` object; every other key MUST keep its order, and a layer with nothing
  # to drop MUST NOT be written.

  # Contract:
  # The tracked settings file and the local overlay are each read and written alone. What is found in one layer is
  # written to that layer only, and an absent local overlay MUST never be created.

  # Contract:
  # On disk only release status notes change: their `Deploy staging` rows of `# Gates` outside a code fence, ticked
  # or not, leave together with the gate callouts and group sub-headings they empty; every other byte of every file
  # MUST stay. Both settings layers are written before any note.

  # Contract:
  # A dry run MUST write nothing and call no core `settings-set`, a second run over the output of a first run MUST
  # change nothing, and nothing is ever committed.

  settings_root = spec_paths.require_settings_root(repo)
  settings = spec_paths.read_settings(settings_root / _SETTINGS_REL)

  # the overlay is read alone, never merged into the tracked layer; an absent one carries nothing and is never
  # created
  local_path = settings_root / _LOCAL_REL
  local = spec_paths.read_settings(local_path) if local_path.is_file() else {}

  # each layer's products section without the retired release objects, and every release note without its rows
  products, settings_dropped = _drop_release_keys(settings.get(_PRODUCTS_SECTION))
  local_products, local_dropped = _drop_release_keys(local.get(_PRODUCTS_SECTION))
  rewrites = _migrate_notes(settings_root)

  # the report: what each layer and the release notes lost
  result = {
      _SETTINGS_DROPPED_KEY: settings_dropped, _LOCAL_SETTINGS_DROPPED_KEY: local_dropped,
      _ROWS_DROPPED_KEY: [ note.relative_to(settings_root).as_posix() for note, _text in rewrites ],
  }

  # a dry run stops at the report
  if dry_run:
    return result

  # each layer's products section goes back to its own layer through the core verb only when it changed, both
  # layers before any note is touched
  if settings_dropped:
    write_products(settings_root, _VERBATIM_FLAG, payload = json.dumps(products))
  if local_dropped:
    write_products(settings_root, _SCOPE_FLAG, _LOCAL_SCOPE, payload = json.dumps(local_products))

  # then every changed note
  for note, text in rewrites:
    spec_paths.write_text_atomic(note, text)
  return result


# waiver: `products` is the raw `products` value of operator-edited JSON and may be any JSON value; the body narrows
# it and hands a non-object back as read
def _drop_release_keys(products: object) -> tuple[object, list[str]]:
  """
  Delete the retired objects from every product's `release` section.

  Args:
    products: The products section as stored.

  Returns:
    The section without the retired objects, and the dotted paths `products.<key>.release.<name>` of the dropped
    objects in settings order.
  """
  # guard: a missing or malformed section carries nothing to delete
  if not isinstance(products, dict):
    return products, []

  # one pass in stored order, so every product and remaining key stays where it was
  migrated: dict = {}
  dropped: list[str] = []
  for product, record in products.items():
    release = record.get(ReleaseConfigKey.SECTION) if isinstance(record, dict) else None

    # guard: the schema-version entry and a product without a `release` object go back as read
    if not isinstance(release, dict):
      migrated[product] = record
      continue

    # the release object loses the retired keys it carries and keeps the rest in order
    kept = { key: value for key, value in release.items() if key not in _RETIRED_RELEASE_KEYS }
    migrated[product] = { **record, ReleaseConfigKey.SECTION: kept }
    dropped.extend(
        _PATH_SEP.join(( _PRODUCTS_SECTION, product, ReleaseConfigKey.SECTION, key ))
        for key in _RETIRED_RELEASE_KEYS if key in release
    )
  return migrated, dropped


def _migrate_notes(settings_root: Path) -> list[tuple[Path, str]]:
  """
  Compute the text of every release status note under the spec content root without its `Deploy staging` rows.

  Args:
    settings_root: The settings root.

  Returns:
    The release notes whose text changes, each paired with its new text, in walk order (sorted directories and
    files).

  Raises:
    OSError: If a note cannot be read.
    ValueError: If a note is not UTF-8 text.
    spec_paths.VaultRootError: If the spec content root cannot be resolved.
  """
  rewrites: list[tuple[Path, str]] = []

  # every markdown file under the content root, in a stable order
  for dirpath, dirnames, filenames in os.walk(spec_paths.spec_content_root(settings_root)):
    dirnames.sort()
    for name in sorted(filenames):

      # guard: only markdown files carry frontmatter
      if not name.endswith(_MD_SUFFIX):
        continue

      # the note's text, read once for the frontmatter check and the rewrite below
      note = Path(dirpath) / name
      text = spec_paths.read_text(note)

      # guard: only a release's status note hung the row
      if not _is_release_note(spec_frontmatter.parse(text)[0]):
        continue

      # a note that loses a row is queued for writing
      new_text = legacy_gates_migrate.drop_gate_rows(text, _DEPLOY_STAGING.__eq__)
      if new_text != text:
        rewrites.append(( note, new_text ))
  return rewrites


def _is_release_note(fm_values: dict) -> bool:
  """
  Tell whether a note's frontmatter makes it a release's status note.

  Args:
    fm_values: The note's parsed frontmatter.

  Returns:
    True when the note is a status note whose asset type is a release.
  """
  role = fm_values.get(SpecKey.ROLE, "")
  kind = fm_values.get(AssetTypeKey.TYPE, "")
  return isinstance(role, str) and role.strip() == SpecValue.ROLE_STATUS \
      and isinstance(kind, str) and kind.strip() == ReleaseKey.ASSET_TYPE


def write_products(settings_root: Path, *args: str, payload: str) -> None:
  """
  Write the products section of one settings layer through the core `settings-set` verb.

  Args:
    settings_root: The settings root.
    *args: The verb's arguments after the section, naming the layer.
    payload: The section's JSON text, sent on stdin.

  Raises:
    RuntimeError: When the core CLI cannot be resolved or started, runs past its time limit, or exits non-zero.
  """
  # a spawn the system refuses, or a call that runs past its time limit, is a failed core call like any other;
  # undecodable output bytes are replaced, never raised on
  try:
    res = subprocess.run(
        [ sys.executable, str(spec_paths.resolve_core_cli(settings_root)), _CORE_SET, _PRODUCTS_SECTION, *args,
          _CWD_FLAG, str(settings_root) ],
        input = payload, cwd = str(settings_root), capture_output = True, text = True, check = False,
        encoding = _ENCODING, errors = _DECODE_ERRORS, timeout = _CORE_TIMEOUT_S,
    )
  except subprocess.TimeoutExpired as error:
    raise RuntimeError(f"{_CORE_SET} {_PRODUCTS_SECTION} timed out after {_CORE_TIMEOUT_S}s") from error
  except (OSError, ValueError) as error:
    raise RuntimeError(f"{_CORE_SET} {_PRODUCTS_SECTION} could not run: {error}") from error

  # guard: a failed core call leaves the settings unwritten, so the run stops before any note is touched
  if res.returncode != 0:
    raise RuntimeError(
        f"{_CORE_SET} {_PRODUCTS_SECTION} failed: exit={res.returncode} stderr={res.stderr.strip()[:240]} "
        f"stdout={res.stdout.strip()[:240]}")


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when any of `settings_dropped`, `local_settings_dropped` or
      `rows_dropped` is non-empty, 1 when all three are empty.
    - Any failure of the migration exits 2 under every flag and prints no result, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--check` reports
      without writing and answers through the exit code whether anything is left to migrate, `--cwd` names a
      directory inside the repository (falling back to the `LAZY_REPO_ROOT` environment variable, then the process
      working directory); the run works in the nearest directory at or above it, within its checkout, that holds
      `.claude/lazy.settings.json`, else the checkout's root.

  Returns:
    Exit code: with `--check`, 0 when pending work remains and 1 when none does; 0 otherwise; 2 when the migration
    failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when any of `settings_dropped`, `local_settings_dropped`
  # or `rows_dropped` is non-empty, 1 when all three are empty. Any failure of the migration MUST exit 2 under every
  # flag and print no result, so a migration step's `applies_when` predicate never reads a failure as an answer.

  # the verb's flags: two ways to run without writing, and the repository root
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-release-deploy")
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
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"migrate-release-deploy: {error!r}\n")
    return _EXIT_FAILED
  # a refused content root is a `BaseException` the broad catch above lets through; it fails the run the same way
  except spec_paths.VaultRootError as error:
    sys.stderr.write(f"migrate-release-deploy: {error!r}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result, ensure_ascii = False))

  # only a check answers through its exit code
  if args.check:
    return 0 if any(result.values()) else 1
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
