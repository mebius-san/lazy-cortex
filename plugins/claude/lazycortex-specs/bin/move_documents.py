"""
Moves of single documents to places the caller names, and the `lazycortex-specs move-documents` verb over them.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterable, Iterator


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from catalog_move import CatalogMove, Relocation  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from json_input import JsonInput, JsonInputError, resolve_inside, spell_path  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import scaffold_asset  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from termination_hold import TerminationHold, WorkerTerminated  # noqa: E402


# The fields of the input.
_MOVES_KEY = "moves"
_NOTE_KEY = "note"
_FOLDER_KEY = "folder"
_PROTECTED_KEY = "protected"
_DRY_RUN_KEY = "dry_run"

# The fields of the answer.
_OUTCOME_KEY = "outcome"
_OUTCOME_SUCCESS = "success"
_MOVED_KEY = "moved"
_RELINKED_KEY = "relinked"

# The error category of a failure the input did not cause.
_CAT_TECHNICAL = "technical"

# The exit code of a worker stopped by SIGTERM.
_EXIT_TERMINATED = 143


# ----------------------------------------------------------------------------------------
class DocumentMoveError(ValueError):
  """
  Refusal of one move, raised before anything is written.

  The message names the path the move cannot be made with.
  """


# ----------------------------------------------------------------------------------------
class DocumentMoves(CatalogMove):
  """
  Mover of documents to the places a caller names, keeping the links to them whole.

  A move may start inside the content root or outside it, and end outside it. Nothing that exists is ever
  overwritten.
  """

  def __init__(self, start: Path, *, protected: Iterable[Path] = ()) -> None:
    """
    Open the catalog a directory belongs to, with no move queued.

    Args:
      start: The directory the catalog is looked up from.
      protected: Folders whose documents are never edited, resolved.

    Raises:
      spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
    """
    # the catalog, its roots and the empty queue
    super().__init__(start)

    # the documents below these folders keep their text whatever moves
    self._protected = tuple(protected)

  def queue(self, plan: Relocation) -> None:
    """
    Queue one move, refusing what cannot be moved.

    Nothing on disk changes until the queued moves are run.

    Guarantees:
      - A move whose source is missing, whose new place is taken, or which touches what another queued move
        carries is refused; nothing that exists is ever overwritten.

    Args:
      plan: The move, its paths resolved.

    Raises:
      DocumentMoveError: When the move cannot be made.
    """

    # Contract:
    # A move whose source is missing, whose new place is taken, or which touches what another queued move carries
    # is refused, so nothing that exists is ever overwritten and the moves of one run never depend on their order.

    # guard: nothing to move
    if not plan.source.is_file():
      raise DocumentMoveError(f"no such document: {plan.source}")
    if plan.folder is not None and not plan.folder[0].is_dir():
      raise DocumentMoveError(f"no such folder: {plan.folder[0]}")

    # guard: a folder cannot move into itself, and its own note goes with it
    if plan.folder is not None and plan.folder[1].is_relative_to(plan.folder[0]):
      raise DocumentMoveError(f"a folder cannot move into itself: {plan.folder[0]}")
    if plan.folder is not None and plan.source.parent == plan.folder[0] and plan.note.parent != plan.folder[1]:
      raise DocumentMoveError(f"the note of a moved folder must stay its note: {plan.note}")
    if plan.folder is not None and plan.source.parent != plan.folder[0] \
        and plan.source.is_relative_to(plan.folder[0]):
      raise DocumentMoveError(f"the note lies deeper in the moved folder: {plan.source}")

    # guard: a taken place is never overwritten, by the note's new name inside its moved folder neither
    old_places = [ plan.source, *( [] if plan.folder is None else [ plan.folder[0] ] ) ]
    new_places = [ plan.note, *( [] if plan.folder is None else [ plan.folder[1] ] ) ]
    carried = plan.folder is not None and plan.source.parent == plan.folder[0] and plan.source.name != plan.note.name
    for place in ( *new_places, *( [ plan.source.with_name(plan.note.name) ] if carried else [] ) ):
      if os.path.lexists(place):
        raise DocumentMoveError(f"the place is taken: {place}")

    # guard: two moves over one path would undo each other
    for other in self._plans:
      others = [ *other.sources(), other.note, *( [] if other.folder is None else [ other.folder[1] ] ) ]
      for place in ( *old_places, *new_places ):
        if any(place.is_relative_to(taken) or taken.is_relative_to(place) for taken in others):
          raise DocumentMoveError(f"two moves touch one path: {place}")
    self._plans.append(plan)

  def _documents(self) -> Iterator[Path]:
    """
    Walk the documents whose links follow a moved note.

    Yields:
      Every document the catalog's own walk names, except those below a protected folder.

    Raises:
      linked_documents.LinkedDocumentsError: When the documents linking into the catalog from outside cannot be
        listed.
    """
    yield from ( doc for doc in super()._documents()
                 if not any(doc.is_relative_to(folder) for folder in self._protected) )


def read_relocation(source: Path, note: str, folder: tuple[str, str] | None, *,
                    settings_root: Path, checkout: Path) -> Relocation:
  """
  Build one move from the paths of a verb's input.

  Args:
    source: The note before the move, resolved.
    note: The note's new path, relative to the settings root.
    folder: The folder that moves along, before and after, relative to the settings root; None when none does.
    settings_root: The settings root, resolved.
    checkout: The checkout's root, resolved.

  Returns:
    The move, its paths resolved.

  Raises:
    JsonInputError: When a path does not lie below the checkout.
  """
  return Relocation(
      source = source,
      note = resolve_inside(note, settings_root, checkout),
      folder = None if folder is None else (
          resolve_inside(folder[0], settings_root, checkout), resolve_inside(folder[1], settings_root, checkout) ),
  )


def main(argv: list[str]) -> int:
  """
  Move the documents stdin names, every link to them following, and print the result as JSON.

  Reads one object: `moves`, a list of `{"note": [old, new], "folder": [old, new] | null}`; an optional list
  `protected` of folders whose documents are not edited; and an optional flag `dry_run`. Every path is relative to
  the settings root. Prints `{"outcome", "moved": [[old, new]], "relinked": [path after the moves]}`.

  Guarantees:
    - Every refusal is raised before anything is written; a run that fails or is stopped takes back everything it
      had done.
    - A dry run gives the same answer and writes nothing.
    - Nothing is committed.

  Args:
    argv: Command-line arguments, excluding the program name: `--cwd` naming a directory inside the repository.

  Returns:
    Exit code: 0 when the moves are made, 143 when the worker was asked to stop.

  Raises:
    SystemExit: With code 1 and the JSON error object on stdout, on a refusal or a failure; with code 2 on an
      unknown argument.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """

  # Contract:
  # Every refusal is raised before anything is written; a run that fails or is stopped takes back everything it had
  # done before the process ends.

  # Contract:
  # A dry run gives the same answer and MUST write nothing. NOTHING is ever committed.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs move-documents")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)
  settings_root = spec_locator.query_settings_root(args.cwd).resolve()

  # the moves are read and checked as a whole before the first is made
  TerminationHold.install()
  try:
    given = JsonInput.from_stdin()
    mover = _read_moves(given, settings_root)
    moved = [ [ spell_path(old, settings_root), spell_path(new, settings_root) ] for old, new in mover.moves() ]
    if given.is_set(_DRY_RUN_KEY):
      relinked = [ mover.map_path(doc) for doc in mover.relinked() ]
    else:
      relinked = _run(mover)
  except ( JsonInputError, DocumentMoveError ) as error:
    scaffold_asset.exit_logical(str(error))
  except OSError as error:
    scaffold_asset.exit_refused(scaffold_asset.ScaffoldRefusal(_CAT_TECHNICAL, str(error)))
  except WorkerTerminated as stop:
    sys.stderr.write(f"move-documents: {stop}; nothing was moved\n")
    return _EXIT_TERMINATED

  # the answer names every path the way the input does
  print(json.dumps({
      _OUTCOME_KEY: _OUTCOME_SUCCESS, _MOVED_KEY: moved,
      _RELINKED_KEY: [ spell_path(doc, settings_root) for doc in relinked ],
  }, ensure_ascii = False))
  return 0


def _read_moves(given: JsonInput, settings_root: Path) -> DocumentMoves:
  """
  Queue every move of the input.

  Args:
    given: The input.
    settings_root: The settings root, resolved.

  Returns:
    The mover, its moves queued.

  Raises:
    JsonInputError: When a field is missing or wrong, or a path lies outside the checkout.
    DocumentMoveError: When a move cannot be made.
  """
  checkout = spec_locator.query_checkout_toplevel(settings_root).resolve()
  mover = DocumentMoves(settings_root, protected = [
      resolve_inside(folder, settings_root, checkout) for folder in given.list_words(_PROTECTED_KEY) ])

  # each move, its paths resolved the way the catalog's own are
  for move in given.read_objects(_MOVES_KEY):
    note = move.find_pair(_NOTE_KEY)

    # guard: a move without a note moves nothing the links could follow
    if note is None:
      raise JsonInputError(f"{move.name}: `{_NOTE_KEY}` must be a list of two strings")
    mover.queue(read_relocation(
        resolve_inside(note[0], settings_root, checkout), note[1], move.find_pair(_FOLDER_KEY),
        settings_root = settings_root, checkout = checkout))
  return mover


def _run(mover: DocumentMoves) -> list[Path]:
  """
  Make the queued moves, or none of them when the worker is asked to stop meanwhile.

  Args:
    mover: The mover, its moves queued.

  Returns:
    The documents rewritten, each at its path after the moves.

  Raises:
    OSError: When a document cannot be read or written, or a note cannot be moved; everything is taken back first.
    WorkerTerminated: When a SIGTERM arrived while the moves were made; everything is taken back first.
  """
  try:
    # a termination waits for a whole set of moves, which is then taken back as one
    with TerminationHold.hold():
      relinked = mover.run()
  except WorkerTerminated:
    mover.undo()
    raise
  return relinked


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
