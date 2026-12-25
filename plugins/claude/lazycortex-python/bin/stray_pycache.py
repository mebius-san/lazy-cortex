#!/usr/bin/env python3

from __future__ import annotations

import argparse
import fnmatch
import os
import subprocess
import sys
import tomllib
from pathlib import Path, PurePosixPath

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Name of the command, shown in its usage text and as the prefix of every line it prints
_PROG = "pyc"

# The directory name Python keeps bytecode in, next to the code
CACHE_DIR = "__pycache__"

# The project file, its table of tool sections, the plugin's own section, and the keys read from it
PROJECT_FILE = "pyproject.toml"
TOOL_TABLE = "tool"
PLUGIN_SECTION = "lazy-python"
SWITCH_KEY = "stray-pycache-check"
VENV_KEY = "venv"

# Directories never searched: git's own store, the default project venv and JavaScript packages, matched by name
# at any depth
SKIPPED_NAMES = ( ".git", ".venv", "node_modules" )

# The checker lists whose entries take a path out of the check, as (section under `tool`, key)
EXCLUDE_LISTS: tuple[tuple[str, str], ...] = (
  ( "mypy", "exclude" ),
  ( "ruff", "exclude" ),
  ( "ruff", "extend-exclude" ),
  ( "pylint", "ignore" ),
)

# The environment variable that moves bytecode out of the source tree
PREFIX_VAR = "PYTHONPYCACHEPREFIX"

# Exit statuses: no stray directory or the check is off, stray directories found, and a project the check cannot read
EXIT_OK = 0
EXIT_STRAY = 1
EXIT_BAD_PROJECT = 2

# The text encoding of git's listings and of the project file
_ENCODING = "utf-8"

# Separator of the parts of a POSIX path, as git and the exclude entries spell it
_SEP = "/"

# Prefix ruff's exclude lists give an entry that lies in the project root
_HERE = "./"

# A directory holding this entry is a checkout of its own, a nested repository or a submodule, and is not entered
_GIT_MARK = ".git"


# ----------------------------------------------------------------------------------------
class ProjectReadError(Exception):
  """
  Failure to read the project the check runs on.

  Signals that the project file cannot be parsed or that the listing of untracked files fails, so the check cannot
  answer reliably. The command ends with its bad-project exit status.
  """


# ----------------------------------------------------------------------------------------
class StrayPycacheCheck:
  """
  Check that finds bytecode directories left next to the code of a project.

  Reports the `__pycache__` directories of the working tree that no exclusion covers, so bytecode synced with the
  working copy, for example by Dropbox, is noticed.

  Responsibilities:
    - Read the project's `pyproject.toml` and honour its switch, its venv and its exclude lists.
    - Run `git` to list the untracked and ignored files of a checkout.

  Attributes:
    project: Project directory every reported path is relative to.
    config: Parsed `pyproject.toml` of the project, empty when the project has none.
  """

  # Domain(pytool.scan-exclusions):
  # # Ignored directories and stray bytecode
  # A bytecode directory under a directory that git ignores as a whole, such as a virtual environment or a build
  # tree, is not stray, and the search never enters such a directory. Git is asked about each directory on its own,
  # so a folder that holds only ignored files, bytecode included, is still searched while the folder itself is not
  # ignored. The ignore rule of the bytecode directory itself does not count: every project ignores bytecode, yet
  # it is still synced with the working copy, for example by Dropbox, so such a directory stays stray, empty or
  # not. Outside a git checkout no ignore rules exist, and nothing is excluded by them. A directory that holds a
  # git store of its own is a nested repository or a submodule, and the search does not enter it either.

  def __init__(self, *, project: Path, config: dict) -> None:
    """
    Create the check for one project.

    Args:
      project: Project directory the check runs in.
      config: Parsed project file; an empty mapping runs the check on its defaults.
    """

    # the project directory every reported path is relative to, and its parsed `pyproject.toml` (empty without one)
    self.project: Path = project
    self.config: dict = config

  @classmethod
  def from_start(cls, start: Path) -> StrayPycacheCheck:
    """
    Build the check for the project that contains a directory.

    The project is the nearest directory with a `pyproject.toml` inside the checkout; without one it is the checkout,
    or the directory itself outside git. A project without a project file runs on the defaults.

    Args:
      start: Directory the project is looked up from.

    Returns:
      The check for the project found from `start`.

    Raises:
      ProjectReadError: If the project file exists but cannot be read or parsed.
    """

    # the nearest project file within the checkout decides the project; without one the checkout, or the start
    # directory itself outside git
    found = python_locator.find_nearest_dir(start, PROJECT_FILE)
    project = found if found is not None else python_locator.query_checkout_toplevel(start)

    # guard: a project without a project file runs on the defaults
    path = project / PROJECT_FILE
    if not path.is_file():
      return cls(project = project, config = {})

    # a project file that cannot be read leaves the switch and the exclude lists unknown, so the run stops
    try:
      with open(path, "rb") as handle:
        config = tomllib.load(handle)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
      raise ProjectReadError(f"cannot read {path}: {error}") from error
    return cls(project = project, config = config)

  def _section(self, name: str) -> dict:
    """
    Return one tool section of the project file.

    Args:
      name: Name of the section under the `tool` table.

    Returns:
      The section's table, or an empty mapping when it is absent or not a table.
    """

    # a section that is absent or no table holds nothing
    tool = self.config.get(TOOL_TABLE)
    section = tool.get(name) if isinstance(tool, dict) else None
    return section if isinstance(section, dict) else {}

  @property
  def enabled(self) -> bool:
    """
    Whether the project keeps the check on.

    Notes:
      - The check is on unless `stray-pycache-check = false` is set under `[tool.lazy-python]`.
    """

    # Domain(pytool.stray-bytecode):
    # # Stray bytecode check default
    # The check for bytecode left next to the code runs in every project by default, including a project that never
    # moved bytecode out of the source tree with a cache prefix. Only an explicit `false` for the check's switch
    # under the plugin's own tool section turns it off; an absent or any other value keeps it on. This is an
    # operator decision of 2026-12-12.

    return self._section(PLUGIN_SECTION).get(SWITCH_KEY) is not False

  def _exclude_entries(self) -> list[str]:
    """
    Collect the paths the mypy, ruff and pylint settings exclude.

    Returns:
      The string entries of those exclude lists, each without a trailing separator.
    """

    # every string entry of the named lists, its trailing separator dropped
    entries: list[str] = []
    for section, key in EXCLUDE_LISTS:
      values = self._section(section).get(key)
      # guard: a missing or malformed list excludes nothing
      if not isinstance(values, list):
        continue
      entries.extend(value.rstrip(_SEP) for value in values if isinstance(value, str) and value.rstrip(_SEP))
    return entries

  def _venv_dir(self) -> Path | None:
    """
    Locate the virtual environment configured for the project.

    Returns:
      The absolute path of the configured venv, or `None` when none is configured.
    """

    # the configured venv, resolved against the project when relative
    value = self._section(PLUGIN_SECTION).get(VENV_KEY)
    # guard: no configured venv adds nothing beyond the default name
    if not isinstance(value, str) or not value:
      return None
    path = Path(value).expanduser()
    return (path if path.is_absolute() else self.project / path).resolve()

  def _ignored_dirs(self, rels: list[str]) -> set[str]:
    """
    Tell which directories git ignores as a whole.

    Notes:
      - Runs `git` in the project directory.

    Args:
      rels: Project-relative directory paths.

    Returns:
      The paths among them that git's ignore rules cover.

    Raises:
      ProjectReadError: If git cannot judge the paths.
    """

    # guard: nothing to ask about
    if not rels:
      return set()

    # one batch for git; the trailing separator lets a pattern that names directories only match
    batch = "".join(f"{rel}{_SEP}\0" for rel in rels).encode(_ENCODING, errors = "surrogateescape")
    done = subprocess.run([ "git", "check-ignore", "-z", "--stdin" ], cwd = self.project, input = batch,
                          capture_output = True, check = False)
    # guard: exit 1 means none is ignored; any other failure would check a wrong set of directories
    if done.returncode not in ( 0, 1 ):
      raise ProjectReadError(f"git cannot judge the ignored directories of {self.project}: "
                             f"{done.stderr.decode(_ENCODING, errors = 'replace').strip()}")
    return { entry.rstrip(_SEP) for entry in done.stdout.decode(_ENCODING, errors = "surrogateescape").split("\0")
             if entry }

  def _walk_paths(self, *, in_git: bool) -> list[str]:
    """
    List the bytecode directories of the project tree.

    A bytecode directory is listed whether or not it holds files. Directories of git's store, venvs and JavaScript
    packages, directories that hold a checkout of their own, and, inside a git checkout, directories git ignores as a
    whole are not entered.

    Args:
      in_git: Whether the project sits in a git checkout, whose ignored directories are not entered.

    Returns:
      Project-relative paths of the bytecode directories found in the tree.

    Raises:
      ProjectReadError: If git cannot judge the ignored directories of a checkout.
    """

    # one level of the tree at a time, so git judges each level in one call
    paths: list[str] = []
    level = [ PurePosixPath() ]
    while level:
      below: list[PurePosixPath] = []
      for base in level:
        # a bytecode directory is collected and never entered; git's store, venvs and packages are never entered
        try:
          names = sorted(entry.name for entry in os.scandir(self.project / base)
                         if entry.is_dir(follow_symlinks = False))
        except OSError:
          continue
        paths.extend((base / name).as_posix() for name in names if name == CACHE_DIR)
        below.extend(base / name for name in names if name != CACHE_DIR and name not in SKIPPED_NAMES
                     and not (self.project / base / name / _GIT_MARK).exists())

      # a directory git ignores as a whole is not entered
      ignored = self._ignored_dirs([ rel.as_posix() for rel in below ]) if in_git else set()
      level = [ rel for rel in below if rel.as_posix() not in ignored ]
    return paths

  def _is_excluded(self, rel: str, entries: list[str], venv: Path | None) -> bool:
    """
    Tell whether a path is left out of the check.

    Args:
      rel: Project-relative path to judge.
      entries: Exclude entries; one without a separator matches a path component by name, one with a separator
        matches a path prefix, in which a leading `./` stands for the project root.
      venv: Configured venv directory, or `None` when there is none.

    Returns:
      `True` when the path lies in git's store, in a venv, or under an exclude entry.
    """

    # Domain(pytool.scan-exclusions):
    # # Paths the stray bytecode check leaves out
    # Git's own store, the default project venv and JavaScript package directories (`node_modules`) are skipped at
    # any depth, and so is the configured venv wherever it lies in the project. The `exclude` lists of mypy and
    # ruff, the `extend-exclude` list of ruff and the `ignore` list of pylint also take paths out of the check. An
    # entry without a slash matches any path component by name, and wildcards are allowed in it. An entry with a
    # slash matches the project-relative path and everything under it. A leading `./` makes an entry name a path in
    # the project root, so even a single name written that way does not cover a directory of the same name deeper in
    # the tree. The exclude lists of the project's own style and annotation checkers are deliberately not used: they
    # leave out the tests, whose bytecode is still stray.

    # the default venv and git's store, matched by name at any depth
    parts = PurePosixPath(rel).parts
    if any(part in SKIPPED_NAMES for part in parts):
      return True

    # the configured venv, wherever it lies inside the project
    if venv is not None and (self.project / rel).resolve().is_relative_to(venv):
      return True

    # an exclude entry without a separator matches a path component by name, one with a separator a path prefix
    for entry in entries:
      if _SEP not in entry:
        if any(fnmatch.fnmatch(part, entry) for part in parts):
          return True
        continue

      # ruff writes an entry of the project root with a leading `./`; the judged path carries none
      prefix = entry.removeprefix(_HERE)
      if rel == prefix or rel.startswith(prefix + _SEP) or fnmatch.fnmatch(rel, prefix + _SEP + "*"):
        return True
    return False

  def find(self) -> list[str]:
    """
    Find the stray bytecode directories of the project.

    Leaves out git's store, the default and the configured venv, directories git ignores as a whole, directories that
    hold a checkout of their own, and the paths in the mypy, ruff and pylint exclude lists. An empty bytecode
    directory is found too.

    Guarantees:
      - The result is sorted.

    Returns:
      Project-relative paths of the existing bytecode directories no exclusion covers.

    Raises:
      ProjectReadError: If git cannot judge the ignored directories of a checkout.
    """

    # the bytecode directories of the tree; inside a checkout the directories git ignores as a whole are left out
    candidates = self._walk_paths(in_git = python_locator.find_checkout_toplevel(self.project) is not None)

    # the candidates no exclusion covers, in a stable order
    entries = self._exclude_entries()
    venv = self._venv_dir()
    return sorted(rel for rel in candidates
                  if (self.project / rel).is_dir() and not self._is_excluded(rel, entries, venv))


def _report(stray: list[str]) -> None:
  """
  Print the stray directories with the cause and the way out.

  Notes:
    - Prints to standard output.
    - Advises setting `PYTHONPYCACHEPREFIX` only when it is unset.

  Args:
    stray: Project-relative paths of the stray bytecode directories.
  """

  # the directories, one per line, then the cause and the way out
  print(f"{_PROG}: {len(stray)} stray bytecode directories in the project tree:")
  for rel in stray:
    print(f"  {rel}")
  print(f"{_PROG}: Python wrote bytecode next to the code. A call with `-I` ignores {PREFIX_VAR};"
        f' pass `-X pycache_prefix="${PREFIX_VAR}"` to it.')

  # without the prefix every Python run writes bytecode next to the code
  if not os.environ.get(PREFIX_VAR):
    print(f"{_PROG}: {PREFIX_VAR} is not set, so every Python run writes bytecode next to the code;"
          f' set it, e.g. `export {PREFIX_VAR}="$HOME/.cache/python-bytecode"`.')
  print(f"{_PROG}: fix the call that wrote them, then delete the directories;"
        f" `{SWITCH_KEY} = false` under [tool.{PLUGIN_SECTION}] in {PROJECT_FILE} turns this check off.")


def main(argv: list[str] | None = None) -> int:
  """
  Run the stray bytecode check as a command.

  Notes:
    - Prints the outcome to standard output and a read failure to standard error.

  Args:
    argv: Command-line arguments; `None` reads them from the process.

  Returns:
    Exit status: 0 when no stray directory is found or the check is off, 1 when stray directories are found, 2 when
    the project file or the git listing cannot be read.
  """

  # the directory the project is looked up from
  parser = argparse.ArgumentParser(prog = _PROG, description = "Fail on stray __pycache__ directories.")
  parser.add_argument("--cwd", type = Path, default = Path.cwd())
  args = parser.parse_args(argv)

  # a project the check cannot read stops the run before any listing
  try:
    check = StrayPycacheCheck.from_start(args.cwd)
    # guard: the project turned the check off
    if not check.enabled:
      print(f"{_PROG}: skipped — {SWITCH_KEY} = false under [tool.{PLUGIN_SECTION}] in {PROJECT_FILE}")
      return EXIT_OK
    stray = check.find()
  except ProjectReadError as error:
    print(f"{_PROG}: {error}", file = sys.stderr)
    return EXIT_BAD_PROJECT

  # guard: nothing stray, nothing to report
  if not stray:
    print(f"{_PROG}: no stray bytecode directories")
    return EXIT_OK
  _report(stray)
  return EXIT_STRAY


if __name__ == "__main__":
  sys.exit(main())
