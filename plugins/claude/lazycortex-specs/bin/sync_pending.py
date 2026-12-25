"""
Logic behind the `lazycortex-specs sync-pending` verb: which assets a sync with the code has left without a verdict.

A sync marks an asset done when the code implements it in full, and leaves any other asset as it stands for a named
reason. The verb refuses while an asset of a code-bound product has neither, so a run that never compared an asset
with the code cannot end as if it had.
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
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The answer's wire-shape keys, read by the sync skill and the tests.
_PENDING_KEY = "pending"
_KEPT_KEY = "kept"

# The settings key of a product's folder in the catalog.
_SPEC_PATH_KEY = "spec_path"

# What separates an asset from its reason on the command line.
_REASON_SEP = "="

# The exit codes: every asset has a verdict, some asset has none, and a failed run.
_EXIT_OK = 0
_EXIT_PENDING = 1
_EXIT_FAILED = 2


def find_pending(repo: Path, paths: list[Path], *, kept: dict[str, str] | None = None) -> dict:
  """
  Find the assets under the given catalog paths that a sync has left without a verdict.

  An asset of a code-bound product owes a verdict while it is neither released nor cancelled, research excepted. A
  design-only product with no release owner above it is not compared with the code, so its assets owe none. A reason
  for keeping an asset as it stands is a verdict.

  Guarantees:
    - Writes nothing.
    - A path that does not exist or lies outside the spec catalog is refused, never answered with an empty list.
    - A reason given for an asset that owes no verdict under the given paths, or a blank reason, is refused.
    - A release owner whose settings record has no usable `spec_path`, and any product whose record holds a non-empty
      `spec_path` other than a string, is refused with `ValueError`, never skipped.

  Args:
    repo: The settings root.
    paths: Catalog paths the sync covered, absolute or relative to the settings root.
    kept: Reason for leaving an asset as it stands, by the asset's folder relative to the settings root; None keeps
      none.

  Returns:
    A mapping whose `pending` list names the asset folders without a verdict, relative to the settings root, and
    whose `kept` mapping gives the reason of each kept asset.

  Raises:
    ValueError: When a path does not exist or lies outside the spec catalog, a reason is blank, a kept asset owes no
      verdict under the given paths, a release owner's settings record has no usable `spec_path`, any product's
      record holds a non-empty `spec_path` other than a string, the settings cannot be read, or a status note is not
      UTF-8 text.
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
    OSError: When the catalog cannot be read.
  """

  # Contract:
  # The search for pending assets MUST write nothing.

  # Contract:
  # A path that does not exist or lies outside the spec catalog MUST be refused, NEVER answered with an empty list,
  # so a mistyped path never reads as a finished sync.

  # Contract:
  # A reason given for an asset that owes no verdict under the given paths MUST be refused, so a mistyped asset
  # never leaves the one it meant unnoticed.

  # Contract:
  # A blank reason MUST be refused: an asset kept for no reason has no verdict.

  # Contract:
  # A release owner whose settings record has no usable `spec_path`, and any product whose record holds a non-empty
  # `spec_path` other than a string, MUST be refused with `ValueError`, NEVER skipped, since assets could otherwise
  # go unlisted and read as having a verdict.

  # Domain(spec.lifecycle):
  # # The verdict a sync with the code owes each asset
  # A sync of the specs with the code owes a verdict to every asset it covered. Either the code implements the asset
  # in full and the sync marks it done, or the asset stays as it is for a named reason, such as being only partly
  # implemented, having no code, or the operator choosing to leave it. A deferred asset owes a verdict like any
  # other. Released and cancelled assets, releases themselves and research owe none. Assets of a design-only product,
  # which names no code and has no product above it that does, owe none either, since a sync has no code to compare
  # them with. A path inside an asset covers that asset. The sync may neither end nor commit while any verdict is
  # missing.

  # the catalog paths and the reasons are brought to one form before they are compared
  settings_root = repo.resolve()
  spec_paths.require_valid_settings(settings_root)
  content_root = spec_paths.spec_content_root(settings_root).resolve()
  scopes = [ (settings_root / path).resolve() for path in paths ]
  reasons = { asset.rstrip("/"): reason.strip() for asset, reason in (kept or {}).items() }

  # guard: a mistyped path would list nothing and read as a finished sync
  for scope in scopes:
    if not scope.exists() or not scope.is_relative_to(content_root):
      raise ValueError(f"no such path in the spec catalog: {scope}")

  # guard: an asset kept for no reason has no verdict
  if unexplained := [ asset for asset, reason in reasons.items() if not reason ]:
    raise ValueError(f"no reason given for: {', '.join(unexplained)}")

  # the assets of every release owner, so a nested product that owns its releases is not missed
  products = resolve_product.read_runtime_products(settings_root)
  owners = [ key for key in sorted(products)
             if resolve_product.find_release_owner_key(settings_root, key, products = products) == key ]

  # guard: an owner whose folder is unknown would hide its assets, and a hidden asset reads as one with a verdict; a
  # path of another kind cannot be told apart from the owners' folders, whichever product it belongs to
  paths_by_key = { key: record.get(_SPEC_PATH_KEY) for key, record in products.items() if isinstance(record, dict) }
  if homeless := sorted(key for key, path in paths_by_key.items()
                        if (key in owners and not path) or (path and not isinstance(path, str))):
    raise ValueError(f"no usable {_SPEC_PATH_KEY} in the settings of: {', '.join(homeless)}")

  # the folder of every asset that is neither released nor cancelled, whichever owner ships it
  folders = [ note.parent.resolve() for owner in owners
              for note in release_delta.find_all_live_notes(settings_root, owner, products = products).values() ]

  # a path inside an asset covers the asset as its own folder does, so naming one document never hides it
  unmarked = sorted(folder.relative_to(settings_root).as_posix() for folder in folders
                    if any(folder.is_relative_to(scope) or scope.is_relative_to(folder) for scope in scopes))

  # guard: a reason for an asset that owes no verdict is a typo, and the asset it meant would stay unnoticed
  if unknown := sorted(reasons.keys() - set(unmarked)):
    raise ValueError(f"no such unmarked asset under the given paths: {', '.join(unknown)}")
  return { _PENDING_KEY: [ asset for asset in unmarked if asset not in reasons ],
           _KEPT_KEY: dict(sorted(reasons.items())) }


def _parse_kept(values: list[str]) -> dict[str, str]:
  """
  Read the kept assets and their reasons as the command line gives them.

  Args:
    values: One `<asset>=<reason>` string per kept asset.

  Returns:
    Reason by asset, both as written; a repeated asset takes its last reason.

  Raises:
    ValueError: When a value carries no `=`.
  """
  kept: dict[str, str] = {}
  for value in values:
    asset, separator, reason = value.partition(_REASON_SEP)

    # guard: an asset named alone gives no reason
    if not separator:
      raise ValueError(f"--keep takes <asset>=<reason>: {value}")
    kept[asset] = reason
  return kept


def main(argv: list[str]) -> int:
  """
  Run `find_pending` from the command line and print its result as JSON.

  Guarantees:
    - A run that answers exits 0 only when no asset of a code-bound product under the paths lacks a verdict.
    - A run that answers exits 1 only when some asset of a code-bound product under the paths lacks a verdict.
    - A refused input, unreadable settings, or a file that cannot be read or is not UTF-8 exits 2, never an
      answer about the assets.

  Args:
    argv: Command-line arguments, excluding the program and verb names; the catalog paths, absolute or
      relative to `--cwd`; `--keep <asset>=<reason>` once per kept asset; and `--cwd` naming a directory inside the
      repository, the working directory when absent.

  Returns:
    Exit code: `0` when no asset of a code-bound product under the paths lacks a verdict; `1` when some asset of a
    code-bound product under the paths lacks a verdict; `2` when an input is refused, the settings cannot be read, or
    a file cannot be read or is not UTF-8 text.

  Raises:
    SystemExit: With code 2, when an argument is missing, unknown or malformed; with code 0, on `--help`.
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings; the
      command-line entry exits 2 on it.
  """

  # Contract:
  # A run that answers MUST exit 0 only when no asset of a code-bound product under the paths lacks a verdict, and
  # 1 only when some asset of a code-bound product under the paths lacks a verdict.

  # Contract:
  # A refused input, unreadable settings, or a file that cannot be read or is not UTF-8 MUST exit 2, NEVER 1,
  # so such a failure never reads as an answer about the assets.

  # the command line is read before anything is touched
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs sync-pending")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("paths", nargs = "+", type = Path)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--keep", action = "append", default = [])
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a refused input and an unreadable catalog exit 2, apart from an asset without a verdict; the paths are written
  # from where the command works, which may lie below the settings root
  try:
    start = Path(args.cwd or ".").resolve()
    result = find_pending(spec_locator.query_settings_root(args.cwd), [ start / path for path in args.paths ],
                          kept = _parse_kept(args.keep))
  except ( OSError, ValueError ) as error:
    sys.stderr.write(f"sync-pending: {error!r}\n")
    return _EXIT_FAILED

  # the answer goes to stdout for the caller to read, escaped so that no stdout encoding can refuse a name
  print(json.dumps(result))
  return _EXIT_PENDING if result[_PENDING_KEY] else _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
