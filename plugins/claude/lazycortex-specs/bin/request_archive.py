"""
The move of applied requests into the archive of the requests folder, with every link to them following.
"""
from __future__ import annotations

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
import request_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from catalog_move import CatalogMove, Relocation  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_MD_SUFFIX = ".md"

# ----------------------------------------------------------------------------------------
class RequestArchive(CatalogMove):
  """
  Mover of one catalog's requests into its archive, keeping the links to them whole.

  Nothing already in the archive is ever overwritten.
  """

  def plan(self, request: Path, name: str | None = None) -> Relocation:
    """
    Choose the archive place of one request and queue its move.

    Nothing on disk changes until the queued moves are run.

    Guarantees:
      - Nothing already in the archive is ever overwritten.

    Args:
      request: The request's note.
      name: The preferred name in the archive, without a suffix; None prefers the request's own. A name that is not
        free gets a number appended.

    Returns:
      The queued move.

    Raises:
      OSError: When the folder of a folder request cannot be read.
    """

    # Domain(spec.requests):
    # # What moves into the archive with a request
    # A request keeps its form in the archive: a lone file stays a lone file, and a folder stays a folder. A request
    # that came as a folder moves whole, attachments included, and the folder and its note take the new name
    # together, because the note is recognised by carrying the folder's name. A single-file request still waiting to
    # become a folder request may have a folder of its name beside it, without a note of its own, holding what the
    # request's experts returned. That folder is part of the request's record, so it moves along and takes the same
    # new name.

    # Domain(spec.requests):
    # # A taken name in the archive
    # Whatever already holds a name in the archive keeps it, whether it is a file or a folder, and nothing there is
    # ever overwritten. The arriving request takes the first free form of the name with a number appended, counting
    # from 2. The names of the requests folder and of the archive itself are reserved and always count as taken. A
    # name is also taken when another request moving in the same pass has claimed it, or when a markdown file in the
    # folder that moves with the request already bears it: the renamed note would replace an attachment, and a
    # document of a noteless folder would become the note of a second request.

    # Contract:
    # Nothing already in the archive is ever overwritten.

    # the request's own path, its folder resolved
    request = request.parent.resolve() / request.name
    is_folder = request.parent != self._archive.parent

    # the folder that moves along: a folder request's own, or the noteless one of a single file's name, which holds
    # what its experts returned
    source: Path | None = request.parent
    if not is_folder:
      sibling = request.with_suffix("")
      is_companion = sibling.is_dir() and not ( sibling / request.name ).is_file() and sibling != self._archive
      source = sibling if is_companion else None

    # a document of that folder bearing the new name would be overwritten by the note, or read as a second request
    held = { plan.note.stem for plan in self._plans }
    if source is not None:
      held |= { entry.stem for entry in source.iterdir()
                if entry.suffix.lower() == _MD_SUFFIX and entry != request }
    stem = request_paths.pick_free_name(self._archive, name or request.stem, held = frozenset(held))

    # the note takes the new name together with the folder
    folder = None if source is None else ( source, self._archive / stem )
    note = ( self._archive / stem if is_folder else self._archive ) / f"{stem}{_MD_SUFFIX}"
    self._plans.append(Relocation(source = request, note = note, folder = folder))
    return self._plans[-1]

