#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import os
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
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from install_phases import Phase2Wrappers  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Repo-relative Python wrapper copies the install run deploys into `cli/` and replaces on every run, read from the
# install phase's own list of what it deploys; never part of a listing of changed files
MANAGED_MIRRORS = tuple(f'{Phase2Wrappers.TARGET_REL}/{name}' for _source, name in Phase2Wrappers.WRAPPERS
                        if name.endswith('.py'))

# The plugin tree this file ships in: the parent of its `bin/`.
PLUGIN_ROOT = _BIN.parent

# The manifest of the scaffold templates install syncs into a project, and the key that maps each synced path.
_SCAFFOLD_MANIFEST_REL = Path("templates") / "python" / "scaffold.entries.json"
_SCAFFOLD_TEMPLATES_KEY = "templates"

# Suffix of a Python source file.
_PY_SUFFIX = ".py"

# Opening bytes of a shebang line, and the most of a file's first line read to find one.
_SHEBANG = b"#!"
_SHEBANG_READ_LIMIT = 256

# Base name of the launcher a shebang may run the interpreter through, and the prefix of a Python interpreter's name.
_ENV_LAUNCHER = "env"
_PY_INTERPRETER_PREFIX = "python"

# Name of the verb, shown in its usage text and in front of an error.
_PROG = "changed-files"

# The program that tells what changed, the query that tells whether the last commit exists, the listing of the
# files that differ from a commit and are still there (the commit is appended), the listing of the files the index
# holds (what changed in a repository with no commit yet), and the listing of the untracked files git does not
# ignore.
_GIT = "git"
_GIT_HAS_HEAD = ( "rev-parse", "--verify", "--quiet", "HEAD^{commit}" )
_GIT_CHANGED = ( "diff", "--name-only", "--diff-filter=d", "-z" )
_GIT_INDEXED = ( "ls-files", "--cached", "-z" )
_GIT_UNTRACKED = ( "ls-files", "--others", "--exclude-standard", "-z" )

# The commit a listing compares with when the caller names none, and the separator that ends the revisions.
_HEAD = "HEAD"
_END_OF_REVISIONS = "--"

# Encoding of the listings, their separator, and the codec error handler that keeps a file name that is not
# valid text as it is on disk.
_ENCODING = "utf-8"
_NUL = "\0"
_DECODE_AS_IS = "surrogateescape"

# Exit codes of the verb.
_EXIT_OK = 0
_EXIT_ERROR = 1


# ----------------------------------------------------------------------------------------
def _read_shebang_interpreter(path: str) -> str | None:
  """
  Read the name of the interpreter a file's shebang line runs.

  Args:
    path: File whose first line is read.

  Returns:
    The base name of the interpreter, past an `env` launcher and its options; None when the file cannot be read,
    opens with no shebang, or its shebang names no interpreter.
  """
  # guard: an unreadable file declares no interpreter
  try:
    with open(path, "rb") as handle:
      head = handle.readline(_SHEBANG_READ_LIMIT)
  except OSError:
    return None

  # guard: only a first line that opens with a shebang names an interpreter
  if not head.startswith(_SHEBANG):
    return None

  # the interpreter is the first word that is neither the `env` launcher, nor an option, nor a variable assignment
  for word in os.fsdecode(head[len(_SHEBANG):]).split():
    name = os.path.basename(word)
    if name != _ENV_LAUNCHER and not word.startswith("-") and "=" not in word:
      return name
  return None


def is_python_source(path: str) -> bool:
  """
  Tell whether a file is a Python source file.

  Guarantees:
    - A file whose name ends with `.py` is a Python source.
    - A file with no extension is a Python source exactly when its first line is a shebang that runs an interpreter
      named `python…`, directly or through `env`.
    - A file with any other extension is never a Python source, whatever its first line says.

  Args:
    path: File to classify, as the caller spelled it.

  Returns:
    True for a Python source file, False otherwise.
  """

  # Contract:
  # A `.py` name is ALWAYS a Python source. A name with no extension is one exactly when the file's first line is a
  # shebang running an interpreter named `python…`, directly or through `env`; a name with any other extension is
  # NEVER one, whatever its first line says.

  # Domain(pytool.pipeline-idempotency):
  # # A script without an extension is Python when its shebang says so
  # A command-line script often carries no extension, so its name cannot tell which language it is written in. Such
  # a file counts as Python when its first line asks for a Python interpreter, either directly or through the
  # environment launcher. A file whose name carries any extension other than the Python one is taken at its name.

  # the name decides whenever it carries an extension
  name = os.path.basename(path)
  if name.endswith(_PY_SUFFIX):
    return True
  if os.path.splitext(name)[1]:
    return False

  # without an extension, the shebang tells the language
  interpreter = _read_shebang_interpreter(path)
  return interpreter is not None and interpreter.startswith(_PY_INTERPRETER_PREFIX)


# ----------------------------------------------------------------------------------------
class ChangedFilesError(Exception):
  """
  Error for a listing of changed files that cannot be made.
  """


# ----------------------------------------------------------------------------------------
class ChangedFileLister:
  """
  Lister of the changed Python files of a checkout.

  Tells which of the files that differ from a base are Python sources: the default scope of a review. A Python
  source is a `.py` file or an extensionless script whose shebang runs a Python interpreter.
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
    List the changed Python files of the checkout.

    Guarantees:
      - Paths are relative to the checkout root, sorted, and each file appears once.
      - A Python source file that differs from the base (`HEAD` when none is given) or is untracked and not
        ignored is listed; a deleted file is left out.
      - A Python source file is a `.py` file, or a file with no extension whose first line is a shebang that runs
        an interpreter named `python…`, directly or through `env`; a file with any other extension is never listed.
      - In a repository with no commit yet and no base, every Python source file the index holds is listed with
        the untracked ones.
      - A Python file the plugin's install deploys into the project, a `cli/` wrapper copy or a scaffold template
        it syncs, is never listed; the exclude globs of the checker settings are not applied.

    Notes:
      - Runs `git`, and reads the plugin's scaffold manifest from disk.

    Args:
      base: Ref the working tree is compared with; None means the last commit.

    Returns:
      The repository-relative paths of the changed Python files; empty when none changed.

    Raises:
      ChangedFilesError: If `git` is missing, the directory is not a git repository, or a git listing fails, an
        unknown base included; or the scaffold manifest cannot be read or maps no templates.
    """

    # Domain(pytool.pipeline-idempotency):
    # # Which changed files a Python review of recent work covers
    # The files of recent work are those that differ from the last commit — staged or not — together with
    # the untracked files git does not ignore; a unit of work that landed several commits is compared with the
    # commit it started from instead. In a repository with no commit yet there is no last commit to
    # compare with, so every staged file counts as changed. A file that was deleted is not part of the work
    # to review: there is nothing left to read. Of those, only Python source files count. What the checker
    # settings exclude from checking is still listed: the list is the scope of a review, which judges
    # those files too. Each file is listed once, by its path relative to the repository root.

    # Domain(pytool.pipeline-idempotency):
    # # Install-managed files stay out of a default Python review
    # A file the install run deploys into the project and replaces on every run is the plugin's text, not the
    # project's: a finding in it could only be fixed in the plugin. So the default scope, built from what changed,
    # leaves such a file out even when it shows up as new or changed. Naming it explicitly still reviews it.

    # guard: without git nothing can tell what changed
    if shutil.which(_GIT) is None:
      raise ChangedFilesError(f"{_GIT} not found on PATH")

    # guard: outside a repository there is no commit to compare with
    if python_locator.find_checkout_toplevel(self._repo) is None:
      raise ChangedFilesError(f"not a git repository: {self._repo}")

    # the changed and the untracked files that are still on disk; a path that is no file is a submodule. Before the
    # first commit, with no base named, everything the index holds is a change
    changed = ( *_GIT_CHANGED, base or _HEAD, _END_OF_REVISIONS ) if base or self._has_commit() else _GIT_INDEXED
    names = { *self._run_listing(changed), *self._run_listing(_GIT_UNTRACKED) }

    # the Python sources among them, minus the copies the install run owns
    managed = self.read_managed_mirrors()
    return [ name for name in sorted(names)
             if name not in managed and (self._repo / name).is_file()
             and is_python_source(str(self._repo / name)) ]

  @staticmethod
  def read_managed_mirrors() -> frozenset[str]:
    """
    Read the repo-relative paths of the files install deploys into a project.

    Notes:
      - Reads the plugin's scaffold manifest from disk.

    Returns:
      The `cli/` wrapper copies install deploys and the scaffold-template paths the plugin's scaffold manifest maps.

    Raises:
      ChangedFilesError: If the scaffold manifest cannot be read or maps no templates.
    """

    # the manifest the scaffold sync copies the templates from is the one list of what lands in the project
    path = PLUGIN_ROOT / _SCAFFOLD_MANIFEST_REL
    try:
      templates = json.loads(path.read_text(encoding = _ENCODING)).get(_SCAFFOLD_TEMPLATES_KEY)
    except (OSError, ValueError, AttributeError) as error:
      raise ChangedFilesError(f"cannot read {path}: {error}") from error

    # guard: the templates are mapped by the paths they land at
    if not isinstance(templates, dict):
      raise ChangedFilesError(f"{path} maps no `{_SCAFFOLD_TEMPLATES_KEY}`")
    return frozenset(( *MANAGED_MIRRORS, *templates ))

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
  Run the `changed-files` verb and print the changed Python files, one per line.

  Notes:
    - Writes the paths to standard output, and a one-line error to standard error.
    - Takes `--cwd`, the directory the verb works in, and `--base`, the ref the changes are listed against.

  Args:
    argv: Command-line arguments, without the program name.

  Returns:
    0 when the listing was made, including when no file changed; 1 after a one-line error on standard error.

  Raises:
    SystemExit: With exit status 2 when the command line cannot be parsed, and 0 when it asks for its help text.
  """

  # the directory the verb works in
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = _PROG, description = "List the changed Python files of a repository.")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "directory the verb works in (default: the current one)")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--base", default = None, help = "list the changes against this ref instead of the last "
                                                       "commit, so a unit of work that landed commits is listed whole")
  args = parser.parse_args(argv)

  # guard: a listing that cannot be made says why in one line
  try:
    changed = ChangedFileLister(python_locator.query_repo_root(args.cwd)).find_all_changed(base = args.base)
  except ChangedFilesError as error:
    sys.stderr.write(f"{_PROG}: {error}\n")
    return _EXIT_ERROR

  # one path per line, each name written as it is on disk
  for rel in changed:
    sys.stdout.buffer.write(f"{rel}\n".encode(_ENCODING, errors = _DECODE_AS_IS))
  sys.stdout.flush()
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
