"""
Tell which notes of a repository's operator folder an install has to create and which it leaves as they are.
"""
from __future__ import annotations

from typing import NamedTuple

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The checkpoint of a finished first install, relative to the repository root.
_CHECKPOINT_REL = Path(".state") / "lazy-pilot.install.json"

# What a refusal outside a repository says.
_OUTSIDE_GIT = "not a git repository: {folder} — the operator folder lives at the root of a repository"

# The checkpoint's moment: ISO 8601 in UTC, to the second.
_STAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


# ----------------------------------------------------------------------------------------
class NoteOwner(StrEnum):
  """
  Author of a note in the operator folder.

  The author of a note decides whether an install brings it back after it was removed.

  Attributes:
    PILOT: The plugin writes the note.
    OPERATOR: The operator writes the note.
  """

  # The plugin writes the note, so a missing one is created again
  PILOT = "pilot"
  # The operator writes the note, so one removed after the first install stays removed
  OPERATOR = "operator"


# ----------------------------------------------------------------------------------------
class FolderNote(NamedTuple):
  """
  Description of one note an install keeps in the operator folder.

  Attributes:
    path: Place of the note, relative to the repository root.
    owner: Who writes the note.
    template: Shipped template the note starts from, relative to the plugin root.
  """

  # Where the note lies, relative to the repository root
  path: str
  # Who writes it
  owner: NoteOwner
  # The shipped template it starts from, relative to the plugin root
  template: str


# ----------------------------------------------------------------------------------------
class PlanKey:
  """
  Keys of the folder plan and of the entries it lists.

  Attributes:
    FINISHED: Whether the first install is finished.
    CREATE: The notes to create now.
    EXISTING: The notes already there.
    NOT_RESTORED: The operator's notes removed after the first install.
    PATH: Where a note lies.
    OWNER: Who writes a note.
    TEMPLATE: The shipped template a note starts from.
  """

  # Whether the first install is finished
  FINISHED = "finished"
  # The notes to create now
  CREATE = "create"
  # The notes already there
  EXISTING = "existing"
  # The operator's notes removed after the first install
  NOT_RESTORED = "not_restored"
  # Where a note lies
  PATH = "path"
  # Who writes a note
  OWNER = "owner"
  # The shipped template a note starts from
  TEMPLATE = "template"
  # The notes still missing after an install
  MISSING = "missing"
  # When the first install was finished
  COMPLETED_AT = "completed_at"


def _note(rel: str, owner: NoteOwner, section: str) -> FolderNote:
  """
  Build the description of one note of the operator folder.

  Args:
    rel: Place of the note inside the operator folder.
    owner: Who writes the note.
    section: Directory of the shipped templates that holds the template of the same file name.

  Returns:
    The note with its repository-relative path and its plugin-relative template.
  """

  # one row of the table: the note's place in the operator folder and in the shipped templates
  return FolderNote(f"{pilot_keys.PILOT_DIR}/{rel}", owner, f"templates/{section}/{Path(rel).name}")


# The notes of the operator folder, in the order an install creates them.
NOTES = (
    _note("pilot.md", NoteOwner.PILOT, "pilot"),
    _note("requests/requests.md", NoteOwner.PILOT, "pilot.requests"),
    _note("deploys/deploys.md", NoteOwner.PILOT, "pilot.deploys"),
    _note("deploys/plan.md", NoteOwner.OPERATOR, "pilot.deploys"),
    _note("products/products.md", NoteOwner.PILOT, "pilot.products"),
    _note("rules/rules.md", NoteOwner.PILOT, "pilot.rules"),
    _note("rules/goals.md", NoteOwner.OPERATOR, "pilot.rules"),
    _note("rules/general.md", NoteOwner.OPERATOR, "pilot.rules"),
)


# ----------------------------------------------------------------------------------------
class OperatorFolder:
  """
  Operator folder of one repository, as an install finds it.

  Callers ask it where the first install stands and what an install still has to do, and have it record the first
  install as finished.

  Notes:
    - The checkpoint of the first install is the only file it writes.
  """

  def __init__(self, *, root: Path) -> None:
    """
    Bind the folder to the repository whose notes are to be judged.

    Args:
      root: Root directory of the repository.
    """

    # the repository root every path of the folder and of the checkpoint is counted from
    self._root = root

  @property
  def is_finished(self) -> bool:
    """
    Whether the first install into the repository is finished.
    """

    # the checkpoint counts by being there; its content says only when it was written
    return ( self._root / _CHECKPOINT_REL ).is_file()

  def finish(self) -> dict:
    """
    Record the first install as finished once no note is left to create.

    The answer tells an install whether it is over and what it still owes.

    Guarantees:
      - The checkpoint is written only when the plan has nothing left to create.
      - An existing checkpoint is never rewritten.

    Notes:
      - Writes the checkpoint, with the current UTC time, and creates its directory when that is missing.

    Returns:
      A mapping under the `PlanKey` keys: whether the first install is finished once the call is over, and the path
      and owner of every note still to be created, in the order an install creates the notes.

    Raises:
      OSError: If the checkpoint cannot be written.
    """

    # Contract:
    # The checkpoint is written only when the plan has nothing left to create, and an existing one is never
    # rewritten.

    # what an install still owes, judged afresh
    missing = [ { PlanKey.PATH: entry[PlanKey.PATH], PlanKey.OWNER: entry[PlanKey.OWNER] }
                for entry in self.plan()[PlanKey.CREATE] ]
    finished = self.is_finished

    # a complete folder without a checkpoint is the moment the first install ends
    if not missing and not finished:
      checkpoint = self._root / _CHECKPOINT_REL
      stamp = datetime.now(UTC).strftime(_STAMP_FORMAT)
      checkpoint.parent.mkdir(parents = True, exist_ok = True)
      pilot_paths.write_text_atomic(checkpoint, json.dumps({ PlanKey.COMPLETED_AT: stamp }) + "\n")
      finished = True

    # the answer the install reads
    return { PlanKey.FINISHED: finished, PlanKey.MISSING: missing }

  def plan(self) -> dict:
    """
    Report what an install has to do with the notes of the operator folder.

    Notes:
      - Reads the repository only and writes nothing.

    Returns:
      A mapping under the `PlanKey` keys: whether the first install is finished, and the entries of the notes to
      create, already there and not restored, each in the order an install creates the notes.
    """

    # Domain(install.reconciliation):
    # # Which missing notes of the operator folder an install creates
    # The operator folder holds notes the plugin writes and notes the operator writes. A missing plugin note is
    # always created again by a repeat install. A missing operator note is created until the first install has
    # finished; after that it stays removed and is only reported. Anything already lying where a note would go is
    # never overwritten.

    # the state of the first install and the three groups a note can fall into
    finished = self.is_finished
    create: list[dict] = []
    existing: list[dict] = []
    not_restored: list[dict] = []

    # sort every note of the table into what an install does with it
    for note in NOTES:
      entry = { PlanKey.PATH: note.path, PlanKey.OWNER: note.owner.value }

      # anything at the path, a dangling link included, is somebody's and is never written over
      if os.path.lexists(self._root / note.path):
        existing.append(entry)
      elif finished and note.owner is NoteOwner.OPERATOR:
        not_restored.append(entry)
      else:
        create.append({ **entry, PlanKey.TEMPLATE: note.template })

    # the answer the install and the audit read
    return {
        PlanKey.FINISHED: finished, PlanKey.CREATE: create, PlanKey.EXISTING: existing,
        PlanKey.NOT_RESTORED: not_restored,
    }


def _open_folder(prog: str, argv: list[str]) -> OperatorFolder | None:
  """
  Open the operator folder of the repository a command line points at.

  Notes:
    - Writes the refusal to stderr when the directory is outside a repository.

  Args:
    prog: Verb name shown in usage and error messages.
    argv: Command-line arguments that follow the verb; `--cwd` names the directory to start from.

  Returns:
    The operator folder, or `None` outside a repository.

  Raises:
    SystemExit: If the arguments do not parse, or help is asked for.
  """

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = f"lazycortex-pilot {prog}")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  start = pilot_locator.query_repo_root(parser.parse_args(argv).cwd)

  # guard: outside a repository there is no root to hold the folder, so the verb refuses
  if pilot_locator.find_checkout_toplevel(start) is None:
    sys.stderr.write(f"{_OUTSIDE_GIT.format(folder = start)}\n")
    return None
  return OperatorFolder(root = start)


def main_plan(argv: list[str]) -> int:
  """
  Run the `folder-plan` verb, which reports what an install has to do with the operator folder.

  Notes:
    - Reads the repository only and writes no file.
    - Prints the plan to stdout as one JSON object; a refusal goes to stderr.

  Args:
    argv: Command-line arguments that follow the verb; `--cwd` names the directory to start from.

  Returns:
    `0` once the plan is printed, or the refusal exit code outside a repository.

  Raises:
    SystemExit: If the arguments do not parse, or help is asked for.
  """

  # waiver: CLI verb name shown in usage messages, not a domain key
  folder = _open_folder("folder-plan", argv)

  # guard: the refusal is already said on stderr
  if folder is None:
    return pilot_keys.EXIT_REFUSED

  # the answer is one JSON object
  print(json.dumps(folder.plan(), ensure_ascii = False))
  return 0


def main_finish(argv: list[str]) -> int:
  """
  Run the `folder-finish` verb, which records the first install as finished once no note is left to create.

  Guarantees:
    - An existing checkpoint is never rewritten.
    - While notes are missing, no checkpoint is written.

  Notes:
    - Writes no file but the checkpoint of the first install.
    - Prints the answer to stdout as one JSON object; a refusal or a failed write goes to stderr.

  Args:
    argv: Command-line arguments that follow the verb; `--cwd` names the directory to start from.

  Returns:
    `0` once the answer is printed, notes still missing or not, or the refusal exit code outside a repository and
    when the checkpoint cannot be written.

  Raises:
    SystemExit: If the arguments do not parse, or help is asked for.
  """

  # Contract:
  # An existing checkpoint is never rewritten, and while notes are missing none is written.

  # waiver: CLI verb name shown in usage messages, not a domain key
  folder = _open_folder("folder-finish", argv)

  # guard: the refusal is already said on stderr
  if folder is None:
    return pilot_keys.EXIT_REFUSED

  # a checkpoint that cannot be written leaves the install unfinished, the path and the cause named
  try:
    answer = folder.finish()
  except OSError as error:
    sys.stderr.write(f"cannot write the install checkpoint: {error}\n")
    return pilot_keys.EXIT_REFUSED

  # the answer is one JSON object
  print(json.dumps(answer, ensure_ascii = False))
  return 0
