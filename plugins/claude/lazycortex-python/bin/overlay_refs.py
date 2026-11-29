#!/usr/bin/env python3

"""
Stale overlay reference report for the lazycortex-python plugin.

Backs the `overlay-refs` verb: the Python overlay guidelines moved from `docs/guidelines/<topic>_guidelines.md` to
`docs/guidelines/python/<topic>_guidelines.md`, and files the operator wrote may still name the old paths. The verb
lists every such reference in the tracked files of a repository and changes nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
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
import overlay_adopt  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Each topic's legacy overlay path mapped to its current one, repo-relative in posix form.
_CURRENT: dict[str, str] = { old.as_posix(): new.as_posix() for old, new in
                             ( overlay_adopt.make_overlay_paths(Path(), topic) for topic in overlay_adopt.TOPICS ) }

# The directory that held the legacy overlays, where a bare overlay file name still meant the legacy file.
_OLD_DIR = PurePosixPath(next(iter(_CURRENT))).parent.as_posix()

# The overlay file names, as the alternatives of a pattern.
_NAMES = "|".join(re.escape(PurePosixPath(old).name) for old in _CURRENT)

# A legacy path written repo-relative, alone or at the end of a longer path.
_FULL_RE = re.compile(rf"(?<![\w.-]){re.escape(_OLD_DIR)}/(?:{_NAMES})")

# A legacy overlay named by its bare file name, as a sibling file in the legacy directory links it.
_BARE_RE = re.compile(rf"(?<![\w./-])(?:\./)?(?:{_NAMES})")

# The text encoding of the files scanned and of git's path listing.
_ENCODING = "utf-8"

# The exit codes of `--check` with references found and with none, and of a failed run under every flag.
_EXIT_FOUND = 0
_EXIT_CLEAN = 1
_EXIT_FAILED = 2


def _query_tracked_paths(repo: Path) -> list[str]:
  """
  List the files git tracks in the repository.

  Args:
    repo: The repository root.

  Returns:
    The repo-relative posix paths, sorted.

  Raises:
    RuntimeError: When git cannot list the files.
  """
  proc = subprocess.run([ "git", "ls-files", "-z" ], cwd = repo, capture_output = True, check = False)

  # guard: outside a repository there is no tracked set to scan
  if proc.returncode != 0:
    raise RuntimeError(f"git ls-files failed: {proc.stderr.decode(_ENCODING, 'replace').strip()}")
  return sorted(path for path in proc.stdout.decode(_ENCODING).split("\0") if path)


def _find_all_bare_names(repo: Path) -> dict[str, str]:
  """
  Name the bare overlay file names a file in the legacy directory can still mean the legacy file by.

  Args:
    repo: The repository root.

  Returns:
    Each bare file name whose legacy file is gone mapped to its path relative to the legacy directory.
  """
  # a bare name still resolves while its legacy file sits beside the linking file
  return { PurePosixPath(old).name: PurePosixPath(new).relative_to(_OLD_DIR).as_posix()
           for old, new in _CURRENT.items() if not os.path.lexists(repo / old) }


def _find_all_refs(text: str, bare: dict[str, str]) -> list[dict[str, int | str]]:
  """
  Find the legacy overlay references in one file's text.

  Args:
    text: The file's text.
    bare: The bare names that count in this file, mapped to their replacement; empty when none counts.

  Returns:
    One entry per reference, with its 1-based line, the text as written, and the text that names the current
    overlay, in reading order.
  """
  refs: list[dict[str, int | str]] = []

  # every line is searched for both forms, each match kept with its column for ordering
  for number, line in enumerate(text.splitlines(), start = 1):
    found = [ ( match.start(), match.group(), _CURRENT[match.group()] ) for match in _FULL_RE.finditer(line) ]

    # a bare name keeps its `./` prefix in the replacement
    for match in _BARE_RE.finditer(line) if bare else ():
      prefix, _sep, name = match.group().rpartition("/")
      if name in bare:
        found.append(( match.start(), match.group(), f"{prefix}/{bare[name]}" if prefix else bare[name] ))

    # the line's references join the list in column order
    refs.extend({ "line": number, "old": old, "new": new } for _start, old, new in sorted(found))

  # the references in reading order
  return refs


def find_all_stale_refs(repo: Path) -> list[dict[str, str | list[dict[str, int | str]]]]:
  """
  Report the legacy overlay references in the tracked files of the repository.

  Guarantees:
    - Reads only files git tracks and never writes a file.
    - A path into `docs/guidelines/python/` is never reported, in any file, so a repository whose references all
      name the current overlays reports nothing.

  Args:
    repo: The repository root.

  Returns:
    One entry per file that holds a reference, in path order, with its repo-relative `path` and its `refs`.

  Raises:
    RuntimeError: When git cannot list the tracked files.
    OSError: When a tracked file cannot be read.
  """

  # Contract:
  # The scan reads only files git tracks and never writes a file.

  # Contract:
  # A path into `docs/guidelines/python/` is never reported, in any file, so a repository whose references all
  # name the current overlays reports nothing.

  # the bare names the legacy folder may still use, and the report collected over the scan
  bare = _find_all_bare_names(repo)
  hits: list[dict[str, str | list[dict[str, int | str]]]] = []

  # Domain(install.reconciliation):
  # # A moved overlay leaves its references behind
  # Moving an overlay guideline into the language folder does not update the files that name it. A reference to
  # a legacy overlay is reported, never rewritten, because the text that holds it is the operator's own. A path
  # written from the repository root counts wherever it appears. A bare file name counts only in a file that sits
  # in the legacy folder itself, and only while the legacy file is gone from there, since otherwise it still names
  # an existing file. A path into the language folder is the current one and never counts.

  # every tracked file that is readable text is searched; a bare name counts only beside the legacy files
  for rel in _query_tracked_paths(repo):
    path = repo / rel

    # guard: a tracked file deleted from the working tree has nothing to read
    if not path.is_file():
      continue

    # guard: a file that is not UTF-8 text carries no reference
    try:
      text = path.read_text(encoding = _ENCODING)
    except UnicodeDecodeError:
      continue

    # the bare form applies only to files in the legacy directory itself
    if refs := _find_all_refs(text, bare if PurePosixPath(rel).parent.as_posix() == _OLD_DIR else {}):
      hits.append({ "path": rel, "refs": refs })

  # the files with references, in path order
  return hits


def main(argv: list[str]) -> int:
  """
  Run the `overlay-refs` command and print its report as one JSON line.

  Guarantees:
    - With `--check`, exits 0 when a stale reference exists and 1 when none does.
    - Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer
      "nothing to report".

  Args:
    argv: Command-line arguments without the program name: `--check` and `--cwd`.

  Returns:
    With `--check`, 0 when a stale reference exists and 1 when none does; 0 otherwise; 2 when the run failed.

  Raises:
    SystemExit: With exit code 2, when `argv` holds an unknown or malformed argument.
  """

  # Contract:
  # With `--check` the command exits 0 when a stale reference exists and 1 when none does; the migration step's
  # `applies_when` predicate builds on this answer.

  # Contract:
  # Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer
  # "nothing to report".

  # the flags the migration step and an operator pass
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-python overlay-refs")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # the scan runs against the checkout toplevel of `--cwd`, else of the daemon's env var, else of the process cwd;
  # any failure exits 2
  try:
    hits = find_all_stale_refs(python_locator.query_repo_root(args.cwd))
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to report"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"overlay-refs: {error!r}\n")
    return _EXIT_FAILED

  # the report goes to stdout for the caller to read
  print(json.dumps({ "files": hits }, ensure_ascii = False))

  # only a check answers through its exit code
  if args.check:
    return _EXIT_FOUND if hits else _EXIT_CLEAN
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
