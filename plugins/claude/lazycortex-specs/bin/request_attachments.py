"""
Logic behind the `lazycortex-specs request-attachments` and `lazycortex-specs list-requests` verbs.

The first names the attachments of the requests one document is written from. The second lists the requests of the
catalog, the subfolders that no request can be read from, and the names two requests of one folder share. It covers
the requests folder and its archive of applied requests. Both only read.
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
import request_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import sources_refresh  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_MD_SUFFIX = ".md"
_ANCHOR = "#"

# The answer's wire-shape keys, read by the experts' protocol, the audit skill and the tests.
_REQUESTS_KEY = "requests"
_REQUEST_KEY = "request"
_ATTACHMENTS_KEY = "attachments"
_INSTRUCTION_KEY = "instruction"
_NOTELESS_KEY = "folders_without_note"
_DUPLICATES_KEY = "duplicate_names"

# What the expert reading the answer does with the files it names.
_INSTRUCTION = (
    "Open every listed attachment in the working tree and read it as part of its request. The files belong to the "
    "operator: never edit, rename, move or delete one."
)

# The exit code of a document that cannot be answered for.
_EXIT_FAILED = 2


def collect(doc: Path) -> dict:
  """
  Name the attachments of the requests one document is written from.

  Guarantees:
    - A request answers with its own attachments, any other document with those of every request its
      `spec_source_requests` list names.
    - An archived request is answered for exactly as an open one, as the document and as a listed source.
    - A listed link that names no existing request, and a request without attachments, are left out and never fail
      the call.
    - The answer always carries `requests`, an empty list when there is nothing to attach, and every path in it is
      relative to the settings root.

  Args:
    doc: The markdown document to answer for.

  Returns:
    A mapping whose `requests` list pairs each `request` with its `attachments`; when the list is not empty, the
    mapping also carries `instruction`, the text telling the reader what to do with the files.

  Raises:
    OSError: When the document cannot be read.
    ValueError: When the document is not UTF-8 text.
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
  """

  # Contract:
  # A request answers with its own attachments, any other document with those of every request its
  # `spec_source_requests` list names.

  # Contract:
  # An archived request MUST be answered for exactly as an open one, as the document and as a listed source.

  # Contract:
  # A listed link that names no existing request, and a request without attachments, MUST be left out and never fail
  # the call: the answer feeds a review dispatch, which a failure stops.

  # Contract:
  # The answer always carries `requests`, an empty list when there is nothing to attach, and every path in it is
  # relative to the settings root.

  # Domain(spec.requests):
  # # What an expert gets from a request with attachments
  # A request may come as a folder, and the files beside its note are as much the request as its text. The expert who
  # works the request out gets the list of its files, and so does every expert who writes or checks a document that
  # grew from it, because each of them reads the request itself and not a retelling. The files stay the
  # operator's: an expert reads them and changes none.

  # the document speaks for itself when it is a request, and through its attribution list otherwise
  settings_root = spec_paths.find_settings_root(doc.parent)
  requests = [ doc ] if _is_any_request(doc) else _source_requests(doc, settings_root)

  # a request without attachments has nothing to add
  entries = [
      {
          _REQUEST_KEY: _rel(request, settings_root),
          _ATTACHMENTS_KEY: [ _rel(path, settings_root) for path in files ],
      }
      for request in requests if ( files := request_paths.list_attachments(request) )
  ]
  return { _REQUESTS_KEY: entries, _INSTRUCTION_KEY: _INSTRUCTION } if entries else { _REQUESTS_KEY: [] }


def _source_requests(doc: Path, settings_root: Path) -> list[Path]:
  """
  Resolve the existing requests a document's `spec_source_requests` list names.

  Args:
    doc: The document carrying the list.
    settings_root: The directory the links are resolved from.

  Returns:
    Each named request once, in list order; a link that names no existing request is left out.

  Raises:
    OSError: When the document cannot be read.
    ValueError: When the document is not UTF-8 text.
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
  """
  text = spec_paths.read_text(doc)
  members = spec_frontmatter.read_list(text[:spec_frontmatter.block(text)[1]], sources_refresh.SOURCE_REQUESTS)

  # a link names a note without its suffix; its display text and its anchor say nothing about the file
  targets = [
      spec_paths.resolve_wikilink(target.removesuffix(_MD_SUFFIX), settings_root)
      for target in ( sources_refresh.parse_target(member).split(_ANCHOR, 1)[0].strip() for member in members )
      if target
  ]

  # a document may be attributed to something that is no request, and a request may be gone
  return [ path for path in dict.fromkeys(targets) if path.is_file() and _is_any_request(path) ]


def _is_any_request(path: Path) -> bool:
  """
  Tell whether a path is a request, open or archived.

  Args:
    path: The path to judge.

  Returns:
    True for a request of either form in the requests folder or in its archive.

  Raises:
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
  """
  return request_paths.is_request(path) or request_paths.is_archived_request(path)


def _rel(path: Path, settings_root: Path) -> str:
  """
  Render a path relative to the settings root.

  Args:
    path: The path to render.
    settings_root: The settings root.

  Returns:
    The relative path with forward slashes. A symlinked file keeps its own name and place; only its parent folder
    is resolved.

  Raises:
    ValueError: When the parent folder of the path resolves to a place outside the settings root.
  """

  # only the folder is resolved: an attachment linked from elsewhere is still named where the operator put it
  return ( path.parent.resolve() / path.name ).relative_to(settings_root.resolve()).as_posix()


def main(argv: list[str]) -> int:
  """
  Print the attachments of one document's requests as a JSON object.

  Args:
    argv: Command-line arguments, excluding the program name: the path of the document.

  Returns:
    Exit code: 0 when the answer is printed, 2 when the path is not an existing markdown file.

  Raises:
    SystemExit: With code 2, when an argument is missing, unknown or malformed.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs request-attachments")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("doc", type = Path)
  doc: Path = parser.parse_args(argv).doc.resolve()

  # guard: a missing document, or one that is not markdown, has no requests to answer for
  if not doc.is_file() or doc.suffix != _MD_SUFFIX:
    sys.stderr.write(f"not a markdown file: {doc}\n")
    return _EXIT_FAILED

  # the answer is always one JSON object, so a document without attachments still answers
  print(json.dumps(collect(doc), ensure_ascii = False))
  return 0


def main_list(argv: list[str]) -> int:
  """
  Print the catalog's requests and the problems of the folders holding them as a JSON object.

  Guarantees:
    - The object always carries `requests`, `folders_without_note` and `duplicate_names`, each a list. The first two
      hold paths relative to the settings root, the third bare request names.
    - `requests` and `folders_without_note` cover the archive as well as the requests folder.
    - A name is a duplicate only when two requests of one of the two folders share it.

  Args:
    argv: Command-line arguments, excluding the program name; `--cwd` names a directory inside the repository
      (falling back to the `LAZY_REPO_ROOT` environment variable, then the process working directory).

  Returns:
    Exit code 0.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
    OSError: When the requests folder cannot be read.
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
  """

  # Contract:
  # The verb prints one JSON object that always carries `requests`, `folders_without_note` and `duplicate_names`,
  # each a list. The first two hold paths relative to the settings root, the third bare request names.

  # Contract:
  # `requests` and `folders_without_note` cover the archive as well as the requests folder.

  # Contract:
  # A name is a duplicate only when two requests of one of the two folders share it; an open request and an archived
  # one of the same name are no duplicate.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs list-requests")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  settings_root = spec_locator.query_settings_root(parser.parse_args(argv).cwd)

  # every path is given relative to the settings root, as the audit names its findings
  # a name is judged within its own folder: an open request may share the name of an archived one
  folders = ( request_paths.requests_dir(settings_root), request_paths.archive_dir(settings_root) )
  print(json.dumps({
      _REQUESTS_KEY: [ _rel(path, settings_root) for folder in folders
                       for path in request_paths.list_requests(folder) ],
      _NOTELESS_KEY: [ _rel(path, settings_root) for folder in folders
                       for path in request_paths.list_noteless_folders(folder) ],
      _DUPLICATES_KEY: sorted({ name for folder in folders
                                for name in request_paths.list_duplicate_names(folder) }),
  }, ensure_ascii = False))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
