"""
Logic behind the `lazycortex-specs document-folder` verb: one lone document takes its own folder, and the move is
committed together with every link that follows it.

The daily cleanup calls the same code for every document an earlier pass had to leave as a lone file.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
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
import doc_folders  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from json_input import spell_path  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import linked_documents  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Bot identity of the commits that move a document into its folder.
_AUTHOR_NAME = "lazy-spec.document-folder"
AUTHOR_EMAIL = "lazy-spec.document-folder@bot.invalid"

# waiver: one-off commit subject -- the trailer keeps the git watches asleep, since a move changes no content
_SUBJECT = "{author}: move {name} into its folder\n\nLazy-Watch: skip"

# Why a document stays a lone file for now
REASON_DIRTY = "files of the move carry uncommitted changes"
REASON_MISSING = "no such spec document"
REASON_DISOWNED = "the plugin that lists the document would not list it at its place in the folder"

# The exit codes of `git check-ignore` that answer the question: some files are ignored, none is
_IGNORE_ANSWERS = ( 0, 1 )

# Result keys
PATH_KEY = "path"
MOVED_KEY = "moved"
REASON_KEY = "reason"

_EXIT_OK = 0
_EXIT_STAYS = 1
_EXIT_FAILED = 2


def settle(settings_root: Path, doc: Path, *, is_landing: bool = False) -> Path:
  """
  Move one lone document into its folder and commit the move.

  Guarantees:
    - The commit carries the moved files and the documents whose links followed them, and nothing else.
    - A move that cannot be committed is taken back whole before the error reaches the caller.
    - A file with uncommitted changes is never moved, rewritten or committed, unless a landing asks for the move.
    - A landing's move never commits another document's uncommitted change: the links in that document follow, and
      the document stays uncommitted as it was.
    - The move's commit carries the `Lazy-Watch: skip` trailer, so no git watch wakes on it.
    - A document outside the catalog that `spec.linked_documents` lists is still listed after the move; otherwise
      the move is taken back and refused.

  Args:
    settings_root: The settings root of the document's catalog.
    doc: The document, in either form.
    is_landing: Whether a finished delivery for the document is waiting on the move. The move is then not refused for
      uncommitted changes, and a markdown attachment at work stays behind for a later pass.

  Returns:
    The path the document lies at after the call: the note of its own folder, or, for a markdown attachment without
    further files that joins its owner's folder, its place there; a document that had its folder keeps its path.

  Raises:
    DocumentFolderError: When the document is missing, its place is taken, the folder of its name holds assets, a
      markdown attachment is at work and no landing asks for the move, a file the move would carry or rewrite has
      uncommitted changes and no landing asks for the move, or a listed document outside the catalog would no longer
      be listed at its new place.
    ValueError: When a document lies outside the checkout or is not UTF-8 text.
    subprocess.CalledProcessError: When git fails.
    OSError: When a file cannot be read, moved or written, or git cannot be run.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """

  # Contract:
  # The commit carries the moved files and the documents whose links followed them, and nothing else. A move that
  # cannot be committed is taken back whole before the error reaches the caller. A file with uncommitted changes is
  # NEVER moved, rewritten or committed, unless a landing asks for the move.

  # Contract:
  # A landing's move NEVER commits another document's uncommitted change: the links in that document follow, and the
  # document stays uncommitted as it was.

  # Contract:
  # The move's commit MUST carry the `Lazy-Watch: skip` trailer, so no git watch wakes on it.

  # Contract:
  # A document outside the catalog that `spec.linked_documents` lists MUST still be listed after its move; a move it
  # would not survive in the list is taken back whole and refused.

  # Domain(spec.links):
  # # A move never takes an uncommitted edit along
  # A document moves in a commit of its own, together with the files that move with it and the documents whose links
  # follow. While any of them carries a change nobody committed, the document stays where it is, because that change
  # is its author's to commit. A landing does not wait for that: the document moves with its change, an
  # attachment with such a change stays behind until it is committed, and any other document's change stays
  # uncommitted, its links already pointing at the new place.

  doc = doc_paths.current(doc)

  # guard: the document has its folder already
  if doc_folders.has_folder(doc):
    return doc

  # guard: nothing to move
  if not doc.is_file():
    raise doc_folders.DocumentFolderError(f"{REASON_MISSING}: {doc}")

  # guard: an asset's, a level's or a group's own note stands for its folder and never moves out of its place
  if doc.stem == doc.parent.name:
    raise doc_folders.DocumentFolderError(f"{REASON_MISSING}: {doc}")
  mover = doc_folders.DocumentFolders(settings_root)
  mover.plan(doc, leave_held = is_landing)
  repo = flip_gate.repo_root(settings_root)

  # the files the move carries, and those among them and the relinked ones that git does not hold as they are
  files = find_committable(repo, mover.file_moves())
  sources = [ source for source, _target in files ]
  dirty = find_uncommitted(repo, [ *sources, *mover.relinked() ])

  # a landing leaves an attachment behind while its author has a change in it nobody committed
  apart = { ( repo / name ).resolve() for name in dirty }.intersection(sources[1:])
  if is_landing and apart:
    mover = doc_folders.DocumentFolders(settings_root)
    mover.plan(doc, leave_held = True, apart = apart)
    files = find_committable(repo, mover.file_moves())
    sources = [ source for source, _target in files ]
    dirty = find_uncommitted(repo, [ *sources, *mover.relinked() ])

  # guard: an edit nobody committed yet is its author's to commit
  if dirty and not is_landing:
    raise doc_folders.DocumentFolderError(f"{REASON_DIRTY}: {', '.join(dirty)}")

  # move, relink and commit as one step
  moved = [ target for _source, target in files ]
  skipped = { ( repo / name ).resolve() for name in dirty }
  is_linked = mover.is_linked(doc)
  try:
    relinked = [ path for path in mover.run() if path.resolve() not in skipped ]

    # guard: the owner of a document outside the catalog must still know it at the new place, asked anew
    if is_linked and moved[0].resolve() not in linked_documents.find_all(settings_root):
      raise doc_folders.DocumentFolderError(f"{REASON_DISOWNED}: {moved[0]}")
    flip_gate.commit_paths(
        repo, list(dict.fromkeys([ *sources, *moved, *relinked ])),
        subject = _SUBJECT.format(author = _AUTHOR_NAME, name = doc.name),
        author_name = _AUTHOR_NAME, author_email = AUTHOR_EMAIL,
    )
  # the roll-back is the only thing this handler adds; the failure is re-raised exactly as it arrived
  except (doc_folders.DocumentFolderError, subprocess.CalledProcessError, OSError):
    mover.undo()
    forget_new(repo, moved)
    raise
  return moved[0]


def settle_all(settings_root: Path, *, dry_run: bool = False) -> list[str]:
  """
  Give its folder to every lone document that has further files and that nothing holds any more.

  The documents outside the catalog that `spec.linked_documents` lists are looked at as well.

  Guarantees:
    - A document whose review is open, that an unfinished job names, whose place is taken or whose files carry
      uncommitted changes stays as it is; a later run meets it again.
    - A dry run writes and commits nothing.

  Args:
    settings_root: The settings root of the catalog.
    dry_run: When True, name the documents and move nothing.

  Returns:
    The documents that took their folders, each by its former path from the settings root. A dry run names
    every document nothing holds, without judging whether its place is taken or its files are committed.

  Raises:
    subprocess.CalledProcessError: When git fails.
    OSError: When a file cannot be read, moved or written, or git cannot be run.
    linked_documents.LinkedDocumentsError: When the documents outside the catalog cannot be listed; nothing is moved
      then.
    spec_paths.SettingsError: When the settings file cannot be read as a JSON object.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """

  # Contract:
  # A document whose review is open, that an unfinished job names, whose place is taken or whose files carry
  # uncommitted changes MUST stay as it is, and a later run meets it again. A dry run MUST write nothing.

  # the documents of the catalog, then those outside it that the project lists
  waiting = [ *doc_folders.find_all_lone_documents(spec_paths.spec_content_root(settings_root)),
              *doc_folders.find_all_lone_linked(settings_root) ]

  # each one nothing holds takes its folder in a commit of its own
  moved: list[str] = []
  for doc in waiting:
    # guard: a document that an earlier move of this pass took along has its place already
    if not doc.is_file():
      continue

    # guard: a document at work keeps its place
    if doc_folders.find_hold(settings_root, doc) is not None:
      continue
    try:
      if not dry_run:
        settle(settings_root, doc)
    # a place that is taken is the audit's to report, and an uncommitted edit is its author's to commit
    except doc_folders.DocumentFolderError:
      continue
    moved.append(spell_path(doc, settings_root))
  return moved


def find_committable(repo: Path, files: list[tuple[Path, Path]]) -> list[tuple[Path, Path]]:
  """
  Leave out the moved files git is told to ignore; they move with their folder and never enter a commit.

  Args:
    repo: The repository root.
    files: Each file's path before and after the move; the first one is never left out.

  Returns:
    The files a commit may name, in the given order; the first file given always stays among them.

  Raises:
    subprocess.CalledProcessError: When git fails.
    OSError: When git cannot be run.
  """
  # guard: outside a repository nothing is ignored
  if not files or spec_locator.find_git_dir(repo) is None:
    return files

  # git answers 1 when it ignores none of the files; a tracked file is never reported
  listing = subprocess.run(
      [ "git", "check-ignore", "-z", "--stdin" ], cwd = str(repo), check = False, capture_output = True,
      input = b"\0".join(os.fsencode(source) for source, _target in files),
  )
  if listing.returncode not in _IGNORE_ANSWERS:
    listing.check_returncode()
  ignored = set(os.fsdecode(listing.stdout).split("\0"))
  return [ files[0], *( pair for pair in files[1:] if str(pair[0]) not in ignored ) ]


def find_uncommitted(repo: Path, paths: list[Path]) -> list[str]:
  """
  Name the files among the given ones that git holds in another state than they lie on disk.

  Args:
    repo: The repository root.
    paths: The files to ask about.

  Returns:
    The repo-relative paths with uncommitted changes, untracked files included; empty outside a repository.

  Raises:
    subprocess.CalledProcessError: When git fails.
    OSError: When git cannot be run.
  """
  # guard: outside a repository nothing is committed, so nothing is uncommitted either
  if spec_locator.find_git_dir(repo) is None:
    return []

  # one query for every file, its names decoded the way the file system spells them; the record of a file starts
  # with two status letters and a blank
  listing = subprocess.run(
      [ "git", "--no-optional-locks", "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames", "--",
        *( str(path) for path in paths ) ],
      cwd = str(repo), check = True, capture_output = True,
  )
  return [ record[3:] for record in os.fsdecode(listing.stdout).split("\0") if record ]


def forget_new(repo: Path, notes: list[Path]) -> None:
  """
  Take the new paths of a failed move back out of the shared index.

  Args:
    repo: The repository root.
    notes: The new paths; none of them was in the index before the move.

  Raises:
    OSError: When git cannot be run.
  """
  # waiver: the roll-back must not mask the failure it unwinds, so a reset that cannot run is let pass
  subprocess.run([ "git", "reset", "-q", "--", *( str(note) for note in notes ) ],
                 cwd = str(repo), check = False, capture_output = True)


def main(argv: list[str]) -> int:
  """
  Give one document its folder from the command line and print the result as JSON.

  An open review does not keep the document in place, because the review itself asks for the move before it lands a
  file; an unfinished job that names the document does.

  Guarantees:
    - The printed object names the document's repo-relative `path` after the call and whether it `moved`; a
      document that stays a lone file is answered with the `reason` and exit 1, and a failure with exit 2 and
      nothing on stdout.
    - An open review never keeps the document in place; an unfinished job that names it does.

  Args:
    argv: Command-line arguments, excluding the program name: the document's path, and `--cwd` naming a directory
      inside the repository; a relative document path is resolved against the root of that repository.

  Returns:
    Exit code: 0 when the document has its folder after the call, 1 when the move is refused, the reason printed,
    2 on a failure.

  Raises:
    SystemExit: With code 2, when an argument is missing or unknown.
  """

  # Contract:
  # The printed object names the document's repo-relative `path` after the call and whether it `moved`; a document
  # that stays a lone file is answered with the `reason` and exit 1, and a failure with exit 2 and nothing on stdout.

  # Contract:
  # An open review NEVER keeps the document in place; an unfinished job that names it does.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs document-folder")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("document")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a refusal is an answer; any other failure is told on stderr
  try:
    repo = spec_locator.query_repo_root(args.cwd).resolve()
    given = repo / args.document
    doc = doc_paths.current(given.parent.resolve() / given.name)
    settings_root = spec_paths.find_settings_root(doc.parent).resolve()
    reason = doc_folders.REASON_JOB if not doc_folders.has_folder(doc) \
        and doc_folders.is_named_by_job(settings_root, doc) else None
    after = doc
    try:
      after = settle(settings_root, doc) if reason is None else doc

      # an attachment left beside its owner's folder went into that folder first, and takes its own there
      if reason is None and after.stem != after.parent.name:
        after = settle(settings_root, after)
    except doc_folders.DocumentFolderError as error:
      reason = str(error)
  except (subprocess.CalledProcessError, OSError, ValueError, spec_paths.VaultRootError) as error:
    sys.stderr.write(f"document-folder: {error!r}\n")
    return _EXIT_FAILED

  # a document that stays a lone file says why
  if reason is not None:
    print(json.dumps({ PATH_KEY: doc.relative_to(repo).as_posix(), MOVED_KEY: False, REASON_KEY: reason },
                     ensure_ascii = False))
    return _EXIT_STAYS
  print(json.dumps({ PATH_KEY: after.relative_to(repo).as_posix(), MOVED_KEY: after != doc },
                   ensure_ascii = False))
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
