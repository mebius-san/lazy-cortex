"""
Logic behind the `linked-documents` verb: the documents of this plugin whose links follow a move in the spec catalog.
"""
from __future__ import annotations

import argparse
import json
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
import pilot_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_requests  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The mirror of external sources under the plugin's own folder.
_UPSTREAM_REL = Path(pilot_keys.PILOT_DIR) / "upstream"

# The folders of a mirrored unit that hold foreign documents, copied byte for byte.
_FOREIGN_DIRS = frozenset({ "source", "processed" })


def collect(settings_root: Path) -> list[str]:
  """
  List the documents outside the spec catalog whose links follow a move inside it.

  Guarantees:
    - An attachment of a request and a mirrored foreign document are never listed, so a caller that rewrites links
      in the listed files never edits a file the operator attached or a source copied from elsewhere.
    - A document inside the spec catalog is never listed, and neither is a file that is not UTF-8 text.

  Args:
    settings_root: The directory holding `.claude/lazy.settings.json`.

  Returns:
    The documents' paths from the settings root with forward slashes, sorted; empty when there are none.

  Raises:
    OSError: When an existing folder or note cannot be read.
    pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
  """

  # Contract:
  # An attachment of a request and a mirrored foreign document MUST never be listed: the caller rewrites links in
  # every listed file, and those files are the operator's or a source's own, never to be edited.

  # Contract:
  # A document inside the spec catalog is never listed; the caller walks the catalog itself.

  # Domain(pilot.requests):
  # # Which documents follow a move in the spec catalog
  # Requests and mirrored upstream units link to specifications, though they lie outside the spec catalog. When a
  # specification moves, those links follow it: in every open and archived request, in the note of the requests
  # folder and in the note of each mirrored unit. A request's attachments and the mirrored source files are left as
  # they are, because they are material somebody handed over and not the project's own text.

  # the requests folder's own note, and the note of every request in it and in its archive
  home = pilot_requests.requests_dir(settings_root)
  found = [ home / pilot_requests.REQUESTS_NOTE ] if ( home / pilot_requests.REQUESTS_NOTE ).is_file() else []
  found += pilot_requests.list_requests(home) + pilot_requests.list_requests(pilot_requests.archive_of(home))

  # the mirror's own notes, its foreign folders and hidden ones never entered
  for current, dirs, files in os.walk(settings_root / _UPSTREAM_REL):
    dirs[:] = [ name for name in dirs
                if name not in _FOREIGN_DIRS and not name.startswith(pilot_keys.HIDDEN_PREFIX) ]
    note = Path(current) / f"{Path(current).name}{pilot_keys.MD_SUFFIX}"
    if note.name in files and _is_unit_note(note):
      found.append(note)

  # a file that is no text holds no links and would stop the caller that reads it; a catalog configured over the
  # plugin's folder is walked by the caller itself
  content_root = pilot_paths.spec_content_root(settings_root)
  return sorted(path.relative_to(settings_root).as_posix() for path in found
                if not path.is_relative_to(content_root) and _read(path) is not None)


def _read(note: Path) -> str | None:
  """
  Read a note that may turn out to be no text.

  Args:
    note: The note.

  Returns:
    The note's text; None when it is not UTF-8.

  Raises:
    OSError: When the note cannot be read.
  """
  try:
    return pilot_paths.read_text(note)
  except UnicodeDecodeError:
    return None


def _is_unit_note(note: Path) -> bool:
  """
  Tell whether a folder-note under the upstream mirror is a unit's own note.

  Args:
    note: The folder-note.

  Returns:
    True when the note carries the unit role; False for any other note and for a file that is not UTF-8 text.

  Raises:
    OSError: When the note cannot be read.
  """
  values, _end = pilot_frontmatter.parse(_read(note) or "")
  return values.get(pilot_keys.DocKey.ROLE) == pilot_keys.DocRole.UPSTREAM_UNIT


def main(argv: list[str]) -> int:
  """
  Print the linked documents of a project as a JSON list.

  Args:
    argv: Command-line arguments, excluding the program name; `--cwd` names a directory inside the repository
      (falling back to the `LAZY_REPO_ROOT` environment variable, then the process working directory).

  Returns:
    Exit code 0.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
    OSError: When an existing folder or note cannot be read.
    pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-pilot linked-documents")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  print(json.dumps(collect(pilot_locator.query_settings_root(parser.parse_args(argv).cwd)), ensure_ascii = False))
  return 0
