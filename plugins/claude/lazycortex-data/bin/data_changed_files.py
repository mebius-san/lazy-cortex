#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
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
import data_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_files import (  # noqa: E402
  CheckSetupError,
  FileLister,
)


# The plugin tree this file ships in: the parent of its `bin/`.
PLUGIN_ROOT = _BIN.parent

# The manifest of the templates install deploys into a project, and the key that maps each deployed path.
_SCAFFOLD_MANIFEST_REL = Path("templates") / "data" / "scaffold.entries.json"
_SCAFFOLD_TEMPLATES_KEY = "templates"

# Name of the verb, shown in its usage text and in front of an error.
_PROG = "changed-files"

# The program that tells what changed, the query that tells whether the last commit exists, the listing of the
# files that differ from the last commit and are still there, the listing of the files the index holds (what
# changed in a repository with no commit yet), and the listing of the untracked files git does not ignore.
_GIT = "git"
_GIT_HAS_HEAD = ( "rev-parse", "--verify", "--quiet", "HEAD^{commit}" )
_GIT_CHANGED = ( "diff", "--name-only", "--diff-filter=d", "-z" )
_GIT_HEAD = "HEAD"
_GIT_PATHS = "--"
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
  Lister of the changed data files of a checkout.

  Tells which of the files that differ from a base are ones the data runner checks: the default scope of a review.
  """

  def __init__(self, repo: Path) -> None:
    """
    Prepare to list the changed files of a checkout.

    Args:
      repo: Root of the checkout, which listed paths are relative to.
    """

    # the root of the checkout, which listed paths are relative to
    self._repo: Path = repo

  def find_all_changed(self, base: str | None = None) -> list[str]:
    """
    List the changed files of the checkout that the data runner checks.

    Guarantees:
      - Paths are relative to the checkout root, sorted, and each file appears once.
      - A file that differs from the base (`HEAD` when none is given) or is untracked and not ignored is listed; a
        deleted file is left out.
      - In a repository with no commit yet and no base, every file the index holds is listed with the untracked
        ones.
      - Only files a data check reads are listed, and never a template install deploys into the project. The
        exclude globs of the checker settings leave out no file, except that they keep a file the built-in rule skips
        from being brought back by `include`.

    Notes:
      - Runs `git`, and reads the plugin manifest and the plugin's scaffold manifest from disk.
      - Only for a file the built-in rule skips, reads the nearest `project.toml`, whose `include` may bring it back.

    Args:
      base: Ref the working tree is compared with; None means the last commit.

    Returns:
      The repository-relative paths of the changed files; empty when no checked file changed.

    Raises:
      ChangedFilesError: If `git` is missing, the directory is not a git repository, or a git listing fails.
      CheckSetupError: If the plugin manifest cannot be read or declares no language, the scaffold manifest cannot
        be read or maps no templates, or the `project.toml` at the root of the
        checkout decides on a skipped file and cannot be read.
    """

    # Domain(datatool.scan-scope):
    # # Which changed files a review of recent work covers
    # The files of recent work are those that differ from the last commit — staged or not — together with
    # the untracked files git does not ignore; a unit of work that landed several commits is compared with the
    # commit it started from instead. In a repository with no commit yet there is no last commit to
    # compare with, so every staged file counts as changed. A file that was deleted is not part of the work
    # to review: there is nothing left to read. Of those, only the files a data check reads count: a name
    # ending with an extension the plugin declares for its languages, a file that programs write only when the
    # project's include globs bring it back, and never a template the install puts into the project and replaces
    # on every run. What the checker settings exclude from checking is still listed, because the list is the
    # scope of a review, which judges those files too; a file that programs write is the exception, and an
    # exclude glob keeps it out. Each file is listed once, by its path relative to the repository root.

    # guard: without git nothing can tell what changed
    if shutil.which(_GIT) is None:
      raise ChangedFilesError(f"{_GIT} not found on PATH")

    # guard: outside a repository there is no last commit to compare with
    if data_locator.find_checkout_toplevel(self._repo) is None:
      raise ChangedFilesError(f"not a git repository: {self._repo}")

    # the changed and the untracked files that are still on disk; a path that is no file is a submodule. Before the
    # first commit everything the index holds is a change
    changed = ( *_GIT_CHANGED, base or _GIT_HEAD, _GIT_PATHS ) if base or self._has_commit() else _GIT_INDEXED
    names = { *self._run_listing(changed), *self._run_listing(_GIT_UNTRACKED) }
    paths = [ self._repo / name for name in sorted(names) if (self._repo / name).is_file() ]

    # guard: with nothing changed there is nothing to list, and an empty list of paths would mean the whole project
    if not paths:
      return []

    # the files a data check reads among them, minus those install deploys and replaces
    managed = self.read_managed_mirrors()
    return [ target.rel for target in FileLister(self._repo).find_all_targets(paths)
             if target.path.is_relative_to(self._repo) and target.rel not in managed ]

  @staticmethod
  def read_managed_mirrors() -> frozenset[str]:
    """
    Read the repo-relative paths of the templates install deploys into a project.

    Notes:
      - Reads the plugin's scaffold manifest from disk.

    Returns:
      The paths, as the scaffold manifest maps them.

    Raises:
      CheckSetupError: If the scaffold manifest cannot be read or does not map its templates as an object.
    """

    # the manifest install deploys the templates from is the one list of what lands in the project
    path = PLUGIN_ROOT / _SCAFFOLD_MANIFEST_REL
    try:
      templates = json.loads(path.read_text(encoding = _ENCODING)).get(_SCAFFOLD_TEMPLATES_KEY)
    except (OSError, ValueError, AttributeError) as error:
      raise CheckSetupError(f"cannot read {path}: {error}") from error

    # guard: the templates are mapped by the paths they land at
    if not isinstance(templates, dict):
      raise CheckSetupError(f"{path} maps no `{_SCAFFOLD_TEMPLATES_KEY}`")
    return frozenset(templates)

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
  parser = argparse.ArgumentParser(prog = _PROG, description = "List the changed YAML, JSON and TOML files of a "
                                                               "repository.")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "directory the verb works in (default: the current one)")
  args = parser.parse_args(argv)

  # guard: a listing that cannot be made says why in one line
  try:
    changed = ChangedFileLister(data_locator.query_repo_root(args.cwd)).find_all_changed()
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
