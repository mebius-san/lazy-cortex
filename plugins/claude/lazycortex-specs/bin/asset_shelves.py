"""
Where a finished bug or change lies: the `released` and `cancelled` folders beside the assets still in work.

The module deals in folders and their paths. Which place an asset belongs in is judged by `asset_settle.py`.
"""
from __future__ import annotations

import sys
from pathlib import Path, PurePosixPath

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import AssetShelf, SpecKey, SpecValue  # noqa: E402


_MD_SUFFIX = ".md"


def is_shelf(folder: Path) -> bool:
  """
  Tell whether a folder is a shelf of finished assets.

  Args:
    folder: The folder; it need not exist.

  Returns:
    True for a folder with a shelf's name that is no asset of its own.

  Raises:
    OSError: When the folder's own note cannot be read.
    ValueError: When the folder's own note is not UTF-8 text.
  """
  # guard: any other name is no shelf, whatever the folder holds
  if folder.name not in AssetShelf.NAMES:
    return False
  note = folder / f"{folder.name}{_MD_SUFFIX}"
  return not note.is_file() or \
      spec_frontmatter.parse(spec_paths.read_text(note))[0].get(SpecKey.ROLE) != SpecValue.ROLE_STATUS


def group_folder(asset_dir: Path) -> Path:
  """
  Name the folder an asset belongs to, whether it is still in work or lies on a shelf.

  Args:
    asset_dir: The asset folder.

  Returns:
    The folder that holds the asset, or the one that holds its shelf.

  Raises:
    OSError: When the note of the folder above cannot be read.
    ValueError: When the note of the folder above is not UTF-8 text.
  """
  return asset_dir.parent.parent if is_shelf(asset_dir.parent) else asset_dir.parent


def home(asset_dir: Path) -> Path:
  """
  Name the place an asset has while it is in work.

  Args:
    asset_dir: The asset folder, on a shelf or not.

  Returns:
    The folder of the same name directly in the asset's group folder.

  Raises:
    OSError: When the note of the folder above cannot be read.
    ValueError: When the note of the folder above is not UTF-8 text.
  """
  return group_folder(asset_dir) / asset_dir.name


def bare_token(token: str) -> str:
  """
  Drop the shelves out of an asset's token.

  Args:
    token: The asset folder's path relative to its product, with `/` between the segments.

  Returns:
    The token the asset has while it and everything around it is in work; the asset's own name always stays.
  """
  *above, name = PurePosixPath(token).parts or ( "", )
  return "/".join([ *( part for part in above if part not in AssetShelf.NAMES ), name ])


def read_token(root: Path, asset_dir: Path) -> str:
  """
  Name an asset by a token that stays the same when it moves on or off a shelf.

  Args:
    root: The folder the token is relative to.
    asset_dir: The asset folder, inside `root`.

  Returns:
    The asset folder's path relative to `root`, without the shelves.

  Raises:
    ValueError: When the asset lies outside `root`.
  """
  return bare_token(asset_dir.relative_to(root).as_posix())


def locate(top: Path, path: Path) -> Path | None:
  """
  Find where a file or a folder lies now, when an asset around it may have moved on or off a shelf.

  Args:
    top: The folder the search starts from.
    path: The path inside `top`, as it was written down.

  Returns:
    The path itself when it exists, else the same path with shelves added, left out or swapped; None when it is
    found nowhere, or lies outside `top`.
  """

  # Domain(spec.links):
  # # A finished asset is found under the name it had in work
  # A bug or a change keeps its name when it is released, cancelled or taken back into work; only the folder around
  # it changes. Whoever wrote its place down earlier still means the same asset, so a place that holds nothing is
  # looked for among the released and the cancelled assets, and among those in work. A release plan likewise knows
  # an asset by its place without the folder of finished assets, so what was said about it still holds after it
  # moves.

  # guard: a path outside the searched folder has no place in it
  if not path.is_relative_to(top):
    return None
  return path if path.exists() else _search(top, path.relative_to(top).parts)


def _search(folder: Path, parts: tuple[str, ...]) -> Path | None:
  """
  Follow a path downwards, trying the shelves at every step.

  Args:
    folder: The existing folder reached so far.
    parts: The segments still to follow.

  Returns:
    The existing path the segments lead to, or None.
  """
  # every segment is followed
  if not parts:
    return folder
  head, rest = parts[0], parts[1:]

  # the segment as written, then with a shelf in front of it; a shelf that was written down may also be left out
  steps = [ ( folder / head, rest ) ]
  if head in AssetShelf.NAMES and rest:
    steps.append(( folder, rest ))
  else:
    steps.extend(( folder / shelf / head, rest ) for shelf in AssetShelf.NAMES)

  # the first way that leads to something that exists
  return next(( found for place, left in steps
                if place.exists() and ( found := _search(place, left) ) is not None ), None)
