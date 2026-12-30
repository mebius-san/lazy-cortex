"""
Logic behind the `lazycortex-specs migrate-attachment-folders` verb — moves every attachment that still sits flat
beside the catalog's documents into its owner's attachment folder.

The collector used to land every attachment a job returned flat in the asset folder, beside the documents. A
non-markdown attachment now sits in a folder named after the document that owns it, and a test report's in the folder
of the build whose entry links it. This verb moves each such file left flat by an earlier landing and rewrites every
link to it in its folder's documents. It never commits.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import attachment_folders  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_ENCODING = "utf-8"
_MD_SUFFIX = ".md"
_HIDDEN_PREFIX = "."
_EXIT_OK = 0
_EXIT_NOTHING = 1
_EXIT_FAILED = 2

# A line of a status note's attachment registry: a link to the file, a dash, and the owner document's filename.
_REGISTRY_RE = re.compile(r"^- \[[^\]]*\]\((?P<file>[^)\s]+)\)\s+[—–-]+\s+(?P<owner>\S+\.md)\s*$")
_GROUP_FILE = "file"
_GROUP_OWNER = "owner"

# Result keys and the reasons a file stays where it is
_MOVED_KEY = "moved"
_REWRITTEN_KEY = "rewritten"
_SKIPPED_KEY = "skipped"
_FROM_KEY = "from"
_TO_KEY = "to"
_PATH_KEY = "path"
_REASON_KEY = "reason"
_REASON_NO_OWNER = "no document of its folder links it and no registry line names its owner"
_REASON_OCCUPIED = "its place in the owner's attachment folder is already taken"


def _read(path: Path) -> str:
  """
  Read a document with its line endings untranslated.

  Args:
    path: The markdown file.

  Returns:
    The file's raw text.
  """
  with open(path, encoding = _ENCODING, newline = "") as handle:
    return handle.read()


def _find_owner(name: str, docs: dict[Path, str], note: Path) -> tuple[str, int | None] | None:
  """
  Find the document that owns a flat attachment, and the build entry its first link sits in.

  Args:
    name: The attachment's filename.
    docs: The raw text of every markdown file of the attachment's folder, by path.
    note: The folder's own note, whose attachment registry names an owner nobody links from.

  Returns:
    The owner's filename and the build of its first link, or of no build when only the registry names it; None when
    no document claims the file.
  """

  # the first document by name, other than the folder's own note, that links the file by its bare name
  for path in sorted(docs):
    if path == note:
      continue
    lines = spec_frontmatter.split_lines(docs[path], keepends = True)
    builds = [ build for target, build in attachment_folders.find_links(lines) if target == name ]
    if builds:
      return path.name, builds[0]

  # guard: without a folder note there is no registry to name an owner
  if note not in docs:
    return None

  # the registry line naming the file, when the owner it names is a document of the folder
  for line in spec_frontmatter.split_lines(docs[note]):
    entry = _REGISTRY_RE.match(line)
    if entry and entry.group(_GROUP_FILE) == name and note.parent / entry.group(_GROUP_OWNER) in docs:
      return entry.group(_GROUP_OWNER), None
  return None


def _rewrite_docs(docs: dict[Path, str], moves: dict[str, str]) -> dict[Path, str]:
  """
  Point every bare-name link of a folder's documents at the place its file moved to.

  Args:
    docs: The raw text of every markdown file of the folder, by path.
    moves: Each moved file's name mapped to its new path relative to the folder.

  Returns:
    The documents whose text changed, by path, with their new text.
  """
  changed: dict[Path, str] = {}
  for path, text in docs.items():
    lines = spec_frontmatter.split_lines(text, keepends = True)
    new = "".join(attachment_folders.rewrite_links(lines, lambda target, _build: moves.get(target)))
    if new != text:
      changed[path] = new
  return changed


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Move every flat non-markdown attachment of the catalog into its owner's attachment folder.

  Guarantees:
    - Only a non-markdown, non-hidden regular file lying directly in a folder that holds a markdown file moves.
    - It moves into the attachment folder of the first document of its folder, by name and other than the folder's
      own note, that links it by its bare name, split by the build entry of that link for a test report; failing such
      a link, of the owner the folder note's attachment registry names, when that owner is a document of the folder.
    - A file no document claims, and a file whose place is already taken, stays where it is and is reported.
    - Every bare-name link to a moved file in its folder's documents points at the new place; every other byte stays.
    - A dry run writes nothing, and a second run moves nothing.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    `{"moved", "rewritten", "skipped"}` — each move as a `{"from", "to"}` record, the documents whose links were
    rewritten, and the files left where they are, each a `{"path", "reason"}` record; every path relative to the
    settings root.

  Raises:
    FileNotFoundError: When no settings file lies at or above `repo`.
    OSError: When a file cannot be read, moved or written.
  """

  # Contract:
  # Only a non-markdown, non-hidden regular file lying directly in a folder that holds a markdown file MUST move,
  # into the attachment folder of the document that claims it; a file no document claims and a file whose place is
  # taken MUST stay and be reported. Every bare-name link to a moved file in its folder's documents MUST point at the
  # new place and every other byte MUST stay. A dry run MUST write nothing, and a second run MUST move nothing.

  # Domain(spec.repair):
  # # Pictures that landed beside the documents move into their owner's folder
  # An attachment an earlier version landed flat beside the asset's documents moves into the folder named after the
  # document that shows it, which is that document's own folder once the document has moved in, a test report's into
  # the folder of the build whose entry shows it. Every link to it follows, so each document keeps showing the same
  # file. A file no document claims is left for the operator.

  # the settings root the result's paths are relative to, and the empty result
  settings_root = spec_paths.require_settings_root(repo)
  result: dict = { _MOVED_KEY: [], _REWRITTEN_KEY: [], _SKIPPED_KEY: [] }

  # every folder of the content root that holds a document
  for dirpath, dirnames, filenames in os.walk(spec_paths.spec_content_root(settings_root)):
    dirnames.sort()
    folder = Path(dirpath)
    docs = { folder / name: _read(folder / name) for name in sorted(filenames) if name.endswith(_MD_SUFFIX) }

    # guard: a folder with no document has no owner for anything in it, and a document's own folder is already the
    # right place of everything it holds
    if not docs or doc_paths.is_document_folder(folder):
      continue

    # each flat non-markdown file, placed by the document that claims it
    moves: dict[str, str] = {}
    for name in sorted(filenames):
      source = folder / name
      if (name.startswith(_HIDDEN_PREFIX) or not attachment_folders.is_foldable(name) or source.is_symlink()
          or not source.is_file()):
        continue
      rel = source.relative_to(settings_root).as_posix()
      owner = _find_owner(name, docs, folder / f"{folder.name}{_MD_SUFFIX}")
      if owner is None:
        result[_SKIPPED_KEY].append({ _PATH_KEY: rel, _REASON_KEY: _REASON_NO_OWNER })
        continue
      place = f"{attachment_folders.folder_of(*owner)}/{name}"
      if (folder / place).exists() or (folder / place).is_symlink():
        result[_SKIPPED_KEY].append({ _PATH_KEY: rel, _REASON_KEY: _REASON_OCCUPIED })
        continue
      moves[name] = place
      result[_MOVED_KEY].append({ _FROM_KEY: rel, _TO_KEY: (folder / place).relative_to(settings_root).as_posix() })

    # the documents that link a moved file, rewritten; the files moved, unless the run is dry
    changed = _rewrite_docs(docs, moves)
    result[_REWRITTEN_KEY] += [ path.relative_to(settings_root).as_posix() for path in sorted(changed) ]
    if dry_run:
      continue
    for name, place in moves.items():
      (folder / place).parent.mkdir(parents = True, exist_ok = True)
      os.replace(folder / name, folder / place)
    for path, text in changed.items():
      spec_paths.write_text_atomic(path, text, newline = "")

  # every list in walk order
  return result


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check` the verb writes nothing and exits 0 when at least one file would move, 1 when none would.
    - Any failure exits 2, so a migration step's `applies_when` predicate never reads a failure as an answer.

  Args:
    argv: Command-line arguments, excluding the program name.

  Returns:
    Exit code: with `--check`, 0 when a file would move and 1 when none would; 0 otherwise; 2 on any failure.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when at least one file would move, 1 when none would; any
  # failure MUST exit 2, so a migration step's `applies_when` predicate never reads a failure as an answer.

  # the verb's three flags
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-attachment-folders")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a check runs dry; any failure exits 2, so no flag ever reads a failure as an answer
  try:
    result = migrate(spec_locator.query_settings_root(args.cwd), dry_run = args.dry_run or args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"migrate-attachment-folders: {error!r}\n")
    return _EXIT_FAILED

  # the result as one JSON line; a check answers through its exit code
  print(json.dumps(result, ensure_ascii = False))
  if args.check:
    return _EXIT_OK if result[_MOVED_KEY] else _EXIT_NOTHING
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
