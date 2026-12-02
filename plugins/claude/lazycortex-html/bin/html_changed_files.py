#!/usr/bin/env python3

from __future__ import annotations

import argparse
import fnmatch
import shutil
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
import html_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_files import (  # noqa: E402
  CheckSettings,
  CheckSetupError,
  FileLister,
)


# Name of the verb, shown in its usage text and in front of an error.
_PROG = "changed-files"

# The program that tells what changed, the query that tells whether the last commit exists, the listing of the
# files that differ from the last commit and are still there, the listing of the files the index holds (what
# changed in a repository with no commit yet), and the listing of the untracked files git does not ignore.
_GIT = "git"
_GIT_HAS_HEAD = ( "rev-parse", "--verify", "--quiet", "HEAD^{commit}" )
_GIT_CHANGED = ( "diff", "--name-only", "--diff-filter=d", "-z", "HEAD", "--" )
_GIT_INDEXED = ( "ls-files", "--cached", "-z" )
_GIT_UNTRACKED = ( "ls-files", "--others", "--exclude-standard", "-z" )

# Encoding of the listings, their separator, and the codec error handler that keeps a file name that is not
# valid text as it is on disk.
_ENCODING = "utf-8"
_NUL = "\0"
_DECODE_AS_IS = "surrogateescape"

# Exit codes of the verb.
_EXIT_OK = 0
_EXIT_ERROR = 1


# ----------------------------------------------------------------------------------------
class ChangedFilesError(Exception):
  """
  Error for a listing of changed files that cannot be made.
  """


# ----------------------------------------------------------------------------------------
class ChangedFileLister:
  """
  Lister of the changed markup and style files of a checkout.

  Tells which of the files that differ from the last commit are ones the markup runner checks.
  """

  def __init__(self, repo: Path, *, exclude: tuple[str, ...] = ()) -> None:
    """
    Prepare to list the changed files of a checkout.

    Args:
      repo: Root of the checkout, which listed paths and exclude globs are relative to.
      exclude: Path globs, relative to the checkout root, of files the project leaves out.
    """

    # the root of the checkout, which listed paths and exclude globs are relative to
    self._repo: Path = repo
    self._exclude: tuple[str, ...] = exclude

  def find_all_changed(self) -> list[str]:
    """
    List the changed files of the checkout that the markup runner checks.

    Guarantees:
      - Paths are relative to the checkout root, sorted, and each file appears once.
      - A file that differs from `HEAD` or is untracked and not ignored is listed; a deleted file is left out.
      - In a repository with no commit yet, every file the index holds is listed with the untracked ones.
      - Only files with an extension the plugin manifest declares are listed, minus minified style sheets, files
        inside a dependency folder, vendored code, a virtual environment or the settings folder of an Obsidian
        vault, and those a project exclude glob matches.

    Notes:
      - Runs `git` and reads the plugin manifest from disk.

    Returns:
      The repository-relative paths of the changed files; empty when no checked file changed.

    Raises:
      ChangedFilesError: If `git` is missing, the directory is not a git repository, or a git listing fails.
      CheckSetupError: If the plugin manifest cannot be read or declares no language.
    """

    # Domain(htmltool.scan-scope):
    # # Which changed files a review of recent work covers
    # The files of recent work are those that differ from the last commit — staged or not — together with
    # the untracked files git does not ignore. In a repository with no commit yet there is no last commit to
    # compare with, so every staged file counts as changed. A file that was deleted is not part of the work
    # to review: there is nothing left to read. Of those, only the files a markup check reads count: a name
    # ending with an extension the plugin declares for its languages, never a minified style sheet and never
    # a file inside a dependency folder, vendored code, a virtual environment or the settings folder of an
    # Obsidian vault. The exclude globs of the project apply as
    # they do to a check of the whole project: a changed file under an excluded path is left out, so the list
    # holds exactly the changed files the project keeps clean. Each file is listed once, by its path relative
    # to the repository root.

    # guard: without git nothing can tell what changed
    if shutil.which(_GIT) is None:
      raise ChangedFilesError(f"{_GIT} not found on PATH")

    # guard: outside a repository there is no last commit to compare with
    if html_locator.find_checkout_toplevel(self._repo) is None:
      raise ChangedFilesError(f"not a git repository: {self._repo}")

    # the changed and the untracked files that are still on disk; a path that is no file is a submodule. Before the
    # first commit everything the index holds is a change
    changed = _GIT_CHANGED if self._has_commit() else _GIT_INDEXED
    names = { *self._run_listing(changed), *self._run_listing(_GIT_UNTRACKED) }
    paths = [ self._repo / name for name in sorted(names) if (self._repo / name).is_file() ]

    # guard: with nothing changed there is nothing to list, and an empty list of paths would mean the whole project
    if not paths:
      return []

    # the files a markup check reads among them, minus those the project leaves out
    targets = FileLister(self._repo).find_all_targets(paths)
    return [ target.rel for target in targets
             if not any(fnmatch.fnmatch(target.rel, pattern) for pattern in self._exclude) ]

  def _has_commit(self) -> bool:
    """
    Tell whether the checkout has a last commit to compare with.

    Notes:
      - Runs `git`.

    Returns:
      True when `HEAD` names a commit; False in a repository with no commit yet.

    Raises:
      ChangedFilesError: If `git` cannot be run.
    """

    # guard: a git that cannot be started cannot tell
    try:
      found = subprocess.run([ _GIT, *_GIT_HAS_HEAD ], cwd = self._repo, capture_output = True, check = False)
    except OSError as error:
      raise ChangedFilesError(f"cannot run {_GIT}: {error}") from error
    return found.returncode == 0

  def _run_listing(self, args: tuple[str, ...]) -> list[str]:
    """
    Run one git listing at the checkout root.

    Notes:
      - Runs `git`.

    Args:
      args: Arguments of the git command that prints NUL-separated names.

    Returns:
      The names the listing prints, relative to the checkout root.

    Raises:
      ChangedFilesError: If `git` cannot be run or the listing fails.
    """

    # the listing runs at the root of the checkout, so every name it prints is relative to that root
    try:
      listed = subprocess.run([ _GIT, *args ], cwd = self._repo, capture_output = True, check = False)
    except OSError as error:
      raise ChangedFilesError(f"cannot run {_GIT}: {error}") from error

    # guard: a listing that fails is an error, never an empty answer that reads as nothing changed
    if listed.returncode != 0:
      reason = listed.stderr.decode(_ENCODING, errors = _DECODE_AS_IS).strip().partition("\n")[0]
      raise ChangedFilesError(f"`{_GIT} {' '.join(args)}` failed: {reason}")
    return [ name for name in listed.stdout.decode(_ENCODING, errors = _DECODE_AS_IS).split(_NUL) if name ]


def main(argv: list[str]) -> int:
  """
  Run the `changed-files` verb and print the changed files, one per line.

  Notes:
    - Writes the paths to standard output, and a one-line error to standard error.

  Args:
    argv: Command-line arguments, without the program name.

  Returns:
    0 when the listing was made, including when no file changed; 1 after a one-line error on standard error.

  Raises:
    SystemExit: With exit status 2 when the command line cannot be parsed, and 0 when it asks for its help text.
  """
  # the directory the verb works in
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = _PROG, description = "List the changed HTML pages, Jinja templates and "
                                                               "CSS files of a repository.")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "directory the verb works in (default: the current one)")
  args = parser.parse_args(argv)

  # guard: a listing that cannot be made says why in one line
  try:
    settings = CheckSettings.load(html_locator.query_settings_root(args.cwd))
    lister = ChangedFileLister(html_locator.query_repo_root(args.cwd), exclude = settings.exclude)
    changed = lister.find_all_changed()
  except (ChangedFilesError, CheckSetupError) as error:
    sys.stderr.write(f"{_PROG}: {error}\n")
    return _EXIT_ERROR

  # one path per line, each name written as it is on disk
  for rel in changed:
    sys.stdout.buffer.write(f"{rel}\n".encode(_ENCODING, errors = _DECODE_AS_IS))
  sys.stdout.flush()
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
