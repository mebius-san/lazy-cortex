"""
The one definition of a request: where requests lie, which paths are requests, which names are taken, what is
attached, and which place an applied request takes in the archive.
"""
from __future__ import annotations

from typing import NamedTuple

import os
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
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The requests folder and its own folder-note, which is no request.
REQUESTS_DIR = "requests"
REQUESTS_NOTE = "requests.md"

# The subfolder of the requests folder where applied requests lie.
ARCHIVE_DIR = "archive"

# The names no request takes: the archive folder's own, and the one whose file is the requests folder's note.
_RESERVED_NAMES = frozenset({ REQUESTS_DIR, ARCHIVE_DIR })

# The file a split document keeps its history in, and the two lines it opens with.
_HISTORY_FILE = "history.md"
_HISTORY_OPENING = [ "# History", "#protected/review/history" ]


# ----------------------------------------------------------------------------------------
class ArchivePlace(NamedTuple):
  """
  The place a request takes in the archive, and what moves there with it.

  Attributes:
    note: The path the request's note takes.
    folder: The folder that moves along, as its present and its new path; None when the note moves alone.
  """

  # The path the request's note takes
  note: Path
  # The folder that moves along, as its present and its new path; None when the note moves alone
  folder: tuple[Path, Path] | None


def requests_dir(start: Path) -> Path:
  """
  Locate the requests folder of the project a directory belongs to, the one every new request goes to.

  Args:
    start: The directory the project is looked up from.

  Returns:
    The requests folder; it need not exist.
  """
  return pilot_paths.find_settings_root(start) / pilot_keys.PILOT_DIR / REQUESTS_DIR


def legacy_requests_dir(start: Path) -> Path:
  """
  Locate the requests folder a project used before its requests moved out of the spec catalog.

  Args:
    start: The directory the project is looked up from.

  Returns:
    The folder directly under the spec content root; it need not exist.

  Raises:
    pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
  """
  return pilot_paths.spec_content_root(pilot_paths.find_settings_root(start)) / REQUESTS_DIR


def requests_dirs(start: Path) -> list[Path]:
  """
  Name every folder the requests of a project may lie in.

  Args:
    start: The directory the project is looked up from.

  Returns:
    The requests folder, then the one the spec catalog held before, each once; neither need exist.

  Raises:
    pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
  """

  # Domain(pilot.requests):
  # # Where requests lie before and after a project is migrated
  # Requests have a folder of their own, outside the spec catalog, and every new request is created there. A project
  # that has not been migrated yet still keeps older requests inside the catalog, and those are worked on where they
  # lie: such a request is opened, applied and archived in the folder it stands in, so nothing waits for the
  # migration and nothing is moved by accident.

  # a catalog configured over the plugin's own folder makes the two one
  return list(dict.fromkeys(( requests_dir(start), legacy_requests_dir(start) )))


def archive_of(folder: Path) -> Path:
  """
  Locate the archive of a requests folder.

  Args:
    folder: The requests folder.

  Returns:
    The archive inside it; it need not exist.
  """
  return folder / ARCHIVE_DIR


def folder_of(path: Path) -> Path | None:
  """
  Name the requests folder a request belongs to.

  Args:
    path: The request's note, open or archived.

  Returns:
    The requests folder, never its archive; None when the path is no request.

  Raises:
    pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
  """
  for folder in requests_dirs(_nearest_dir(path.parent.resolve())):
    if _is_request_of(path, folder) or _is_request_of(path, archive_of(folder)):
      return folder
  return None


def is_request(path: Path) -> bool:
  """
  Tell whether a path is one of the project's requests.

  Guarantees:
    - A path is a request in exactly two places of a requests folder of the project: a markdown file directly in it
      other than the folder's own note, and the markdown file of a direct, non-hidden subfolder other than the
      archive that carries the subfolder's name.
    - Nothing in the archive is an open request.

  Args:
    path: The path to judge.

  Returns:
    True for a request of either form, False for every other path.

  Raises:
    pilot_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
  """

  # Domain(pilot.requests):
  # # What counts as a request
  # A project keeps its requests in one requests folder, and a request takes one of two forms there. It is either
  # a markdown file lying directly in that folder, or a subfolder that holds a note of the subfolder's own name, with
  # whatever the operator attached beside the note. Nothing else is a request: not the requests folder's own note,
  # not a markdown file named differently from the folder it lies in, not a note nested deeper, and nothing in a
  # hidden folder. A name belongs to one request across both forms: a file and a folder of one name never stand side
  # by side as two requests, so a new request never takes a name that either form already holds. A folder without a
  # note of its own name beside a single-file request holds what that request's experts returned, and is not a second
  # request. Such a request is still waiting to become a folder request. A request that has been applied lies in the
  # archive inside the requests folder and is no longer an open one: nothing in the archive is taken up for work
  # again. The names `archive` and `requests` are reserved, the first for the archive and the second for the requests
  # folder's own note, so no request takes either of them.

  # Contract:
  # A path is a request in exactly two places of a requests folder of the project: a markdown file directly in it
  # other than the folder's own note, and the markdown file of a direct, non-hidden subfolder other than the archive
  # that carries the subfolder's name. Every caller that treats a file as a request MUST ask here, so all of them
  # agree.

  # Contract:
  # Nothing in the archive is an open request.

  return any(_is_request_of(path, folder) for folder in requests_dirs(_nearest_dir(path.parent.resolve())))


def is_archived_request(path: Path) -> bool:
  """
  Tell whether a path is a request that has been applied and moved to the archive.

  Guarantees:
    - A path is an archived request only as a markdown file directly in the archive not named `archive`, or as the
      note of a direct, non-hidden subfolder of the archive, not itself named `archive`, that carries the subfolder's
      name.
    - No path is both an open request and an archived one.

  Args:
    path: The path to judge.

  Returns:
    True for an archived request of either form, False for every other path, an open request included.

  Raises:
    pilot_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
  """

  # Contract:
  # A path is an archived request only as a markdown file directly in the archive not named `archive`, or as the note
  # of a direct, non-hidden subfolder of the archive, not itself named `archive`, that carries the subfolder's name.

  # Contract:
  # No path is both an open request and an archived one.

  # the archive takes the same two forms as the requests folder, so the one test serves both
  folders = requests_dirs(_nearest_dir(path.parent.resolve()))
  return any(_is_request_of(path, archive_of(folder)) for folder in folders)


def _is_request_of(path: Path, folder: Path) -> bool:
  """
  Tell whether a path is a request lying in one particular folder of requests.

  Args:
    path: The path to judge.
    folder: The requests folder or its archive.

  Returns:
    True for a request of either form directly in the folder.
  """
  # guard: only a markdown file can be a request
  if path.suffix != pilot_keys.MD_SUFFIX:
    return False

  # the folder may be reached through a symlink, so both sides are compared resolved
  parent = path.parent.resolve()
  folder = folder.resolve()
  if parent == folder:
    return path.stem != folder.name

  # a folder request is the note named after its own folder, one level down and no deeper; the archive is no request
  return parent.parent == folder and path.stem == parent.name and _may_name_request(parent.name)


def list_requests(folder: Path) -> list[Path]:
  """
  List the requests of a requests folder.

  Guarantees:
    - The answer holds every request of the folder in either form, a file or a folder's note, and nothing else,
      ordered by entry name. An attachment, the folder's own note, and a subfolder without a note of its
      own name are never in it.
    - A folder that does not exist answers with an empty list, never an error.
    - The archive is listed only when it is the folder asked about; listing the requests folder never answers
      anything in the archive.

  Args:
    folder: The requests folder or its archive.

  Returns:
    The markdown file of each request.

  Raises:
    OSError: When an existing folder cannot be read.
  """

  # Contract:
  # The answer holds every request of the folder in either form and nothing else, ordered by entry name. An
  # attachment, the folder's own note, and a subfolder without a note of its own name are never in it.

  # Contract:
  # A folder that does not exist MUST answer with an empty list, never an error.

  # Contract:
  # The archive is listed only when it is the folder asked about; listing the requests folder MUST never answer
  # anything in the archive.

  # guard: a catalog without a requests folder holds no request
  if not folder.is_dir():
    return []

  # each entry is a request file, a folder with its note, or no request at all
  found: list[Path] = []
  for name in sorted(os.listdir(folder)):
    entry = folder / name
    note = entry / f"{name}{pilot_keys.MD_SUFFIX}" if _is_request_dir(entry) else entry
    if note.suffix == pilot_keys.MD_SUFFIX and name != f"{folder.name}{pilot_keys.MD_SUFFIX}" and note.is_file():
      found.append(note)
  return found


def is_name_taken(folder: Path, name: str) -> bool:
  """
  Tell whether a request name is already held.

  Guarantees:
    - A name is taken when either form holds it, a file or a folder, whether or not the folder has its note yet.
    - The names `archive` and `requests` are reserved: they are taken in every folder, in any letter case.

  Args:
    folder: The requests folder the name would be used in.
    name: The request name, without a suffix.

  Returns:
    True when a request file or a folder holds the name, and for the reserved names `archive` and `requests`.
  """

  # Contract:
  # A request name is taken when either form holds it, a file or a folder, whether or not the folder has its note
  # yet. A writer that picks a name for a new request MUST ask here, so no two requests ever share one.

  # Contract:
  # The names `archive` and `requests` are reserved: they are taken in every folder, in any letter case.

  # the archive folder and the requests folder's own note hold their names wherever a request is named
  return ( name.casefold() in _RESERVED_NAMES or (folder / f"{name}{pilot_keys.MD_SUFFIX}").exists()
           or (folder / name).is_dir() )


def pick_free_name(folder: Path, slug: str, held: frozenset[str] = frozenset()) -> str:
  """
  Choose the name a request takes in a folder.

  Guarantees:
    - The name returned is held by neither a request file nor a folder, is not in `held` in any letter case, and is
      not reserved.

  Args:
    folder: The requests folder or its archive.
    slug: The preferred name, without a suffix.
    held: Further names that are not free, compared without regard to letter case.

  Returns:
    The preferred name, or its first free form `<slug>-<n>` counting from 2.
  """

  # Contract:
  # The name returned is held by neither a request file nor a folder, is not in `held` in any letter case, and is not
  # reserved.

  # the further held names are folded once, to be compared without regard to letter case
  taken = { name.casefold() for name in held }
  name = slug
  suffix = 2
  while name.casefold() in taken or is_name_taken(folder, name):
    name = f"{slug}-{suffix}"
    suffix += 1
  return name


def list_attachments(request: Path) -> list[Path]:
  """
  List the files attached to a request.

  Guarantees:
    - The answer holds every file below a folder request except the request's own note, at any depth, ordered by
      path. A hidden file, anything below a hidden folder and the request's own separate history file are never in
      it.
    - A request that is a single file has no attachments, whatever lies beside it.

  Args:
    request: The request's markdown file.

  Returns:
    The attachment paths; empty when the request has none.

  Raises:
    pilot_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
  """

  # Domain(pilot.requests):
  # # What counts as an attachment
  # Every file in a request's own folder is an attachment except the request's note, however deep it lies, further
  # markdown files included. Hidden files and everything inside a hidden folder are droppings of the system and its
  # tools rather than something the operator attached, and so is the file in which a review keeps what it turned
  # down. A request that is a single file has no attachments, because the files around it are not attached to it.

  # Contract:
  # The answer holds every file below a folder request except the request's own note, at any depth, ordered by path.
  # A hidden file, anything below a hidden folder and the request's own separate history file are never in it.

  # Contract:
  # A request that is a single file MUST have no attachments, whatever lies beside it.

  # guard: a request file stands among other requests, and what lies beside it is not its own
  root = request.parent
  if request.stem != root.name or root.resolve() in [ folder.resolve() for folder in requests_dirs(root) ]:
    return []

  # walk the request's own folder, leaving hidden entries and the note itself out
  found: list[Path] = []
  for current, dirs, files in os.walk(root):
    dirs[:] = [ name for name in dirs if not name.startswith(pilot_keys.HIDDEN_PREFIX) ]
    found.extend(Path(current) / name for name in files if not name.startswith(pilot_keys.HIDDEN_PREFIX))
  return sorted(path for path in found if path != request and not _is_history_file(path))


def plan_archive(request: Path, name: str | None = None) -> ArchivePlace:
  """
  Choose the place one request takes in the archive of the folder it lies in.

  Nothing on disk changes.

  Guarantees:
    - The place is free: nothing already in the archive would be overwritten by the move.

  Args:
    request: The note of an open request.
    name: The preferred name in the archive, without a suffix; None prefers the request's own. A name that is not
      free gets a number appended.

  Returns:
    The place of the note and the folder that moves with it.

  Raises:
    OSError: When the folder of a folder request cannot be read.
    ValueError: When the path is no open request.
    pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
  """

  # Domain(pilot.requests):
  # # What moves into the archive with a request
  # A request keeps its form in the archive: a lone file stays a lone file, and a folder stays a folder. A request
  # that came as a folder moves whole, attachments included, and the folder and its note take the new name
  # together, because the note is recognised by carrying the folder's name. A single-file request still waiting to
  # become a folder request may have a folder of its name beside it, without a note of its own, holding what the
  # request's experts returned. That folder is part of the request's record, so it moves along and takes the same
  # new name.

  # Domain(pilot.requests):
  # # A taken name in the archive
  # Whatever already holds a name in the archive keeps it, whether it is a file or a folder, and nothing there is
  # ever overwritten. The arriving request takes the first free form of the name with a number appended, counting
  # from 2. The names of the requests folder and of the archive itself are reserved and always count as taken. A
  # name is also taken when a markdown file in the folder that moves with the request already bears it: the renamed
  # note would replace an attachment, and a document of a noteless folder would become the note of a second request.

  # Contract:
  # Nothing already in the archive is ever overwritten.

  # guard: only an open request is archived
  if not is_request(request) or (home := folder_of(request)) is None:
    raise ValueError(f"not an open request: {request}")

  # the request's own path, its folder resolved
  request = request.parent.resolve() / request.name
  archive = archive_of(home.resolve())
  is_folder = request.parent != archive.parent

  # the folder that moves along: a folder request's own, or the noteless one of a single file's name, which holds
  # what its experts returned
  source: Path | None = request.parent
  if not is_folder:
    sibling = request.with_suffix("")
    is_companion = sibling.is_dir() and not ( sibling / request.name ).is_file() and sibling != archive
    source = sibling if is_companion else None

  # a document of that folder bearing the new name would be overwritten by the note, or read as a second request
  held: set[str] = set()
  if source is not None:
    held = { entry.stem for entry in source.iterdir()
             if entry.suffix.lower() == pilot_keys.MD_SUFFIX and entry != request }
  stem = pick_free_name(archive, name or request.stem, held = frozenset(held))

  # the note takes the new name together with the folder
  return ArchivePlace(
      note = ( archive / stem if is_folder else archive ) / f"{stem}{pilot_keys.MD_SUFFIX}",
      folder = None if source is None else ( source, archive / stem ),
  )


def _is_history_file(path: Path) -> bool:
  """
  Tell whether a file keeps a document's history apart from the document.

  Args:
    path: The file to judge.

  Returns:
    True for an existing `history.md` that opens with the review plugin's history section and nothing above it;
    False for a file of that name the operator wrote for something else.

  Raises:
    OSError: When the file cannot be read.
  """
  # guard: only a file of that one name can be it
  if path.name != _HISTORY_FILE or not path.is_file():
    return False

  # the section's own tag decides, not the name alone; a file that is no text is the operator's
  try:
    lines = [ line.strip() for line in pilot_paths.read_text(path).splitlines() if line.strip() ]
  except UnicodeDecodeError:
    return False
  return lines[:2] == _HISTORY_OPENING


def _is_request_dir(path: Path) -> bool:
  """
  Tell whether a path is a directory that may belong to a request.

  Args:
    path: A direct subfolder of the requests folder or of its archive.

  Returns:
    True for a non-hidden directory other than the archive.
  """
  return path.is_dir() and _may_name_request(path.name)


def _may_name_request(name: str) -> bool:
  """
  Tell whether a subfolder of this name may belong to a request.

  Args:
    name: The subfolder's name.

  Returns:
    False for a hidden folder's name and for the archive's, True for any other.
  """
  return not name.startswith(pilot_keys.HIDDEN_PREFIX) and name != ARCHIVE_DIR


def _nearest_dir(path: Path) -> Path:
  """
  Find the closest directory at or above a path.

  Args:
    path: The path the search starts from.

  Returns:
    The path or its closest ancestor that is a directory; the path itself when none is.
  """
  return next(( folder for folder in ( path, *path.parents ) if folder.is_dir() ), path)


def list_noteless_folders(folder: Path) -> list[Path]:
  """
  List the subfolders of a requests folder that no request can be read from.

  Guarantees:
    - A folder without a note of its own name is left out when a request file of that name stands beside it, for it
      holds what that request's experts returned. A hidden folder is never in the answer either.
    - A folder that does not exist answers with an empty list, never an error.
    - The archive is never in the answer as a subfolder of the requests folder; its own subfolders are answered only
      when it is the folder asked about.

  Args:
    folder: The requests folder or its archive.

  Returns:
    The subfolders that lack a note, ordered by name.

  Raises:
    OSError: When an existing folder cannot be read.
  """

  # Contract:
  # A folder without a note of its own name is left out when a request file of that name stands beside it, for it
  # holds what that request's experts returned. A hidden folder is never in the answer either.

  # Contract:
  # A folder that does not exist MUST answer with an empty list, never an error.

  # Contract:
  # The archive is never answered as a subfolder of the requests folder; its own subfolders are answered only when it
  # is the folder asked about.

  # guard: a catalog without a requests folder holds no subfolder
  if not folder.is_dir():
    return []

  # a folder beside a request file of its name holds what that request's experts returned, so it needs no note
  return [
      entry for entry in ( folder / name for name in sorted(os.listdir(folder)) )
      if _is_request_dir(entry) and not (entry / f"{entry.name}{pilot_keys.MD_SUFFIX}").is_file()
      and not (folder / f"{entry.name}{pilot_keys.MD_SUFFIX}").is_file()
  ]


def list_duplicate_names(folder: Path) -> list[str]:
  """
  List the request names that two requests share.

  Guarantees:
    - A name is a duplicate only when two requests hold it, a file and a folder with its note. A folder without a
      note beside a request file of its name makes no duplicate.

  Args:
    folder: The requests folder to inspect.

  Returns:
    The duplicate names, sorted and without repeats.

  Raises:
    OSError: When an existing folder cannot be read.
  """

  # Contract:
  # A name is a duplicate only when two requests hold it, a file and a folder with its note. A folder without a note
  # beside a request file of its name makes no duplicate.

  names = [ request.stem for request in list_requests(folder) ]
  return sorted({ name for name in names if names.count(name) > 1 })
