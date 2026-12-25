"""
The one definition of a spec request: which paths are requests, which names are taken, and what is attached.
"""
from __future__ import annotations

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
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The requests folder directly under the spec content root, and its own folder-note, which is no request.
REQUESTS_DIR = "requests"
REQUESTS_NOTE = "requests.md"

# The subfolder of the requests folder where applied requests lie.
ARCHIVE_DIR = "archive"

# The names no request takes: the archive folder's own, and the one whose file is the requests folder's note.
_RESERVED_NAMES = frozenset({ REQUESTS_DIR, ARCHIVE_DIR })

_MD_SUFFIX = ".md"
# The prefix of a hidden file or folder: system and tool droppings, never something the operator attached.
_HIDDEN_PREFIX = "."


def requests_dir(start: Path) -> Path:
  """
  Locate the requests folder of the catalog a directory belongs to.

  Args:
    start: The directory the catalog is looked up from.

  Returns:
    The requests folder directly under the spec content root; the folder need not exist.

  Raises:
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
  """
  return spec_paths.spec_content_root(spec_paths.find_settings_root(start)) / REQUESTS_DIR


def archive_dir(start: Path) -> Path:
  """
  Locate the archive of applied requests of the catalog a directory belongs to.

  Args:
    start: The directory the catalog is looked up from.

  Returns:
    The archive folder inside the requests folder; the folder need not exist.

  Raises:
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
  """
  return requests_dir(start) / ARCHIVE_DIR


def is_request(path: Path) -> bool:
  """
  Tell whether a path is one of the catalog's requests.

  Guarantees:
    - A path is a request in exactly two places of the catalog's own requests folder: a markdown file directly in it
      other than the folder's own note, and the markdown file of a direct, non-hidden subfolder other than the
      archive that carries the subfolder's name.
    - Nothing in the archive is an open request.

  Args:
    path: The path to judge.

  Returns:
    True for a request of either form, False for every other path.

  Raises:
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
  """

  # Domain(spec.requests):
  # # What counts as a request
  # The catalog keeps every request in one requests folder, and a request takes one of two forms there. It is either
  # a markdown file lying directly in that folder, or a subfolder that holds a note of the subfolder's own name, with
  # whatever the operator attached beside the note. Nothing else is a request: not the requests folder's own note,
  # not a markdown file named differently from the folder it lies in, not a note nested deeper, and nothing in a
  # hidden folder.
  # A name belongs to one request across both forms: a file and a folder of one name never stand side by side as two
  # requests, so a new request never takes a name that either form already holds. A folder without a note of its own
  # name beside a single-file request holds what that request's experts returned, and is not a second request.
  # A request that has been applied lies in the archive inside the requests folder and is no longer an open one:
  # nothing in the archive is taken up for work again. The names `archive` and `requests` are reserved, the first for
  # the archive and the second for the requests folder's own note, so no request takes either of them.

  # Contract:
  # A path is a request in exactly two places of the catalog's own requests folder: a markdown file directly in it
  # other than the folder's own note, and the markdown file of a direct, non-hidden subfolder other than the archive
  # that carries the subfolder's name. Every caller that treats a file as a request MUST ask here, so all of them
  # agree.

  # Contract:
  # Nothing in the archive is an open request.

  return _is_request_of(path, requests_dir(_nearest_dir(path.parent.resolve())))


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
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
  """

  # Contract:
  # A path is an archived request only as a markdown file directly in the archive not named `archive`, or as the note
  # of a direct, non-hidden subfolder of the archive, not itself named `archive`, that carries the subfolder's name.

  # Contract:
  # No path is both an open request and an archived one.

  # the archive takes the same two forms as the requests folder, so the one test serves both
  return _is_request_of(path, archive_dir(_nearest_dir(path.parent.resolve())))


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
  if path.suffix != _MD_SUFFIX:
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
    note = entry / f"{name}{_MD_SUFFIX}" if _is_request_dir(entry) else entry
    if note.suffix == _MD_SUFFIX and name != f"{folder.name}{_MD_SUFFIX}" and note.is_file():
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
  return ( name.casefold() in _RESERVED_NAMES or (folder / f"{name}{_MD_SUFFIX}").exists()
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
      path. A hidden file and anything below a hidden folder are never in it.
    - A request that is a single file has no attachments, whatever lies beside it.

  Args:
    request: The request's markdown file.

  Returns:
    The attachment paths; empty when the request has none.

  Raises:
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
  """

  # Domain(spec.requests):
  # # What counts as an attachment
  # Every file in a request's own folder is an attachment except the request's note, however deep it lies, further
  # markdown files included. Hidden files and everything inside a hidden folder are droppings of the system and its
  # tools rather than something the operator attached. A request that is a single file has no attachments, because
  # the files around it are not attached to it.

  # Contract:
  # The answer holds every file below a folder request except the request's own note, at any depth, ordered by path.
  # A hidden file and anything below a hidden folder are never in it.

  # Contract:
  # A request that is a single file MUST have no attachments, whatever lies beside it.

  # guard: a request file stands among other requests, and what lies beside it is not its own
  root = request.parent
  if request.stem != root.name or root.resolve() == requests_dir(root).resolve():
    return []

  # walk the request's own folder, leaving hidden entries and the note itself out
  found: list[Path] = []
  for current, dirs, files in os.walk(root):
    dirs[:] = [ name for name in dirs if not name.startswith(_HIDDEN_PREFIX) ]
    found.extend(Path(current) / name for name in files if not name.startswith(_HIDDEN_PREFIX))
  return sorted(path for path in found if path != request)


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
  return not name.startswith(_HIDDEN_PREFIX) and name != ARCHIVE_DIR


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
      if _is_request_dir(entry) and not (entry / f"{entry.name}{_MD_SUFFIX}").is_file()
      and not (folder / f"{entry.name}{_MD_SUFFIX}").is_file()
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
