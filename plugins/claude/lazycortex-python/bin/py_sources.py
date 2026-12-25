"""
List the Python source files a checker phase or a test run sees under a target path.

Inside a git checkout a directory yields only what git shows there, tracked files and untracked ones it does not
ignore; a file named explicitly is always listed. Outside a checkout, and for a directory git ignores as a whole, the
directory is walked in full. Run as a script, it prints the files of every target, each ended by a NUL byte, for the
shell phases of the `chk` runner.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tomllib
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


# Directory names a full walk never descends into: the project venv and bytecode caches
WALK_PRUNED_DIRS = frozenset({ '.venv', '__pycache__' })

# Suffix of a Python source file
PY_SUFFIX = '.py'

# waiver: git command-line arguments, not reusable domain keys
_GIT_VISIBLE_ARGS = ( 'ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', '.' )

# waiver: git command-line arguments, not reusable domain keys
_GIT_IGNORED_ARGS = ( 'ls-files', '-z', '--others', '--ignored', '--exclude-standard', '--directory' )

# waiver: git command-line arguments, not reusable domain keys
_GIT_CHECK_IGNORE_ARGS = ( 'check-ignore', '-q', '.' )

# waiver: the table path of pylint's main options in its generated TOML configuration, external keys
_PYLINT_MAIN_SECTION = ( 'tool', 'pylint', 'main' )

# waiver: pylint option names in its generated TOML configuration, external keys
_PYLINT_IGNORE, _PYLINT_IGNORE_PATTERNS = 'ignore', 'ignore-patterns'


# ----------------------------------------------------------------------------------------
def _run_git(cwd: str, args: tuple[str, ...]) -> subprocess.CompletedProcess[bytes] | None:
  """
  Run one git command in a directory.

  Args:
    cwd: directory the command runs in.
    args: the git arguments.

  Returns:
    The finished process, or None when git cannot be started.
  """
  # guard: a missing git binary leaves the caller to walk the tree itself
  try:
    return subprocess.run([ 'git', '-C', cwd, *args ], capture_output = True, check = False)
  except OSError:
    return None


def _split_nul(raw: bytes) -> list[str]:
  """
  Split NUL-terminated git output into path names.

  Args:
    raw: the captured standard output.

  Returns:
    The path names in output order, decoded so that no byte of a name is lost.
  """
  # every entry ends with a NUL, so the last split piece is empty and dropped
  return [ os.fsdecode(entry) for entry in raw.split(b'\0') if entry ]


def _walk_python_files(target: str) -> list[str]:
  """
  Walk a directory in full and collect its Python files.

  Args:
    target: the directory to walk, as the caller spelled it.

  Returns:
    Every Python file under the directory outside the venv and bytecode caches, in walk order.
  """
  # the venv and bytecode caches are pruned so the walk never descends into them
  found: list[str] = []
  for dirpath, dirnames, filenames in os.walk(target):
    dirnames[:] = [ name for name in dirnames if name not in WALK_PRUNED_DIRS ]
    found.extend(os.path.join(dirpath, name) for name in filenames if name.endswith(PY_SUFFIX))

  # the walk order is what every caller reported before git took part
  return found


def _query_git_python_files(target: str) -> list[str] | None:
  """
  Ask git which Python files it shows under a directory.

  Args:
    target: the directory, as the caller spelled it.

  Returns:
    The Python files git shows there, spelled under `target`; None when git has no say, so the caller walks.
  """
  # guard: outside a checkout no ignore rule applies
  if python_locator.find_checkout_toplevel(Path(target)) is None:
    return None

  # guard: a directory that git ignores as a whole was named on purpose, so all of it is checked
  ignored = _run_git(target, _GIT_CHECK_IGNORE_ARGS)
  if ignored is None or ignored.returncode == 0:
    return None

  # guard: a listing git refuses leaves the walk as the fallback, announced so the wider scan is not silent
  listed = _run_git(target, _GIT_VISIBLE_ARGS)
  if listed is None or listed.returncode != 0:
    print(f'py_sources: git ls-files failed in {target}; walking it in full', file = sys.stderr)
    return None

  # an index entry deleted from the working tree, and a submodule's gitlink, are no source files
  candidates = ( os.path.join(target, rel) for rel in _split_nul(listed.stdout) if rel.endswith(PY_SUFFIX) )
  return [ path for path in candidates if os.path.isfile(path) ]


def query_python_files(target: str) -> list[str]:
  """
  List the Python files a check of one target path covers.

  Guarantees:
    - A Python file named explicitly is listed whatever git ignores.
    - Inside a git checkout a directory yields no file git ignores, unless git ignores the directory itself.
    - Outside a git checkout a directory yields every Python file under it outside the venv and bytecode caches;
      so does a directory inside one whose git listing fails, announced on stderr.

  Args:
    target: a file or directory path, as the caller spelled it.

  Returns:
    The Python files, each spelled under `target`; empty for a path that names neither.
  """

  # Contract:
  # A Python file named explicitly is ALWAYS listed, whatever git ignores. Inside a git checkout a directory NEVER
  # yields a file git ignores, unless git ignores the named directory itself; outside a checkout a directory yields
  # every Python file under it except those in the venv and bytecode caches. A directory inside a checkout whose git
  # listing fails is walked the same way, and the failure is announced on stderr, never passed over silently.

  # Domain(pytool.scan-exclusions):
  # # Git-ignored paths stay out of a directory scan
  # A directory scan sees what the repository itself sees: tracked files and new files the repository does not
  # ignore. Anything the repository ignores, such as installed third-party packages or build output, is somebody
  # else's code and is never checked or collected by a scan that only passes through it. A path named on purpose is
  # still checked: a single file always, and a directory that is ignored as a whole is scanned in full. Outside a
  # repository no ignore rule exists and the whole directory is scanned.

  # an explicitly named file is checked as named
  if os.path.isfile(target):
    return [ target ] if target.endswith(PY_SUFFIX) else []

  # guard: a path that is no directory either holds nothing to check
  if not os.path.isdir(target):
    return []

  # git decides what a directory inside a checkout holds; without a say from git the tree is walked
  visible = _query_git_python_files(target)
  return visible if visible is not None else _walk_python_files(target)


def anchor_excludes(entries: list[str], root: str, target: str) -> list[str]:
  """
  Turn the exclude entries that start at the project root into text a scanned path can be compared with.

  Notes:
    - Reads the file system to resolve symbolic links in `root` and `target`.

  Args:
    entries: exclude entries as the project settings write them.
    root: directory of the project file the entries come from.
    target: absolute path being scanned, as the caller spelled it.

  Returns:
    The entries in the same order. An entry that does not start with `/` is unchanged. One that starts with `/`
    becomes `target` itself when it covers the whole target, and is respelled under `target` when it lies below it.
    Any other is prefixed with the project root, its symbolic links resolved.
  """

  # links are resolved, so a target reached through one is still placed inside the project
  real_root = os.path.realpath(root)
  real_target = os.path.realpath(target)
  anchored: list[str] = []
  for entry in entries:
    covered = real_root + entry

    # the scanned files are spelled under the target: an entry that covers it all becomes the target itself, and one
    # that lies below it takes the target's spelling
    if not entry.startswith('/'):
      anchored.append(entry)
    elif f'{real_target}/'.startswith(covered):
      anchored.append(target)
    elif covered.startswith(f'{real_target}/'):
      anchored.append(target + covered.removeprefix(real_target))
    else:
      anchored.append(covered)
  return anchored


def read_pylint_skips(config_path: str) -> tuple[frozenset[str], tuple[re.Pattern[str], ...]]:
  """
  Read the base names and base-name patterns pylint skips while it walks a directory.

  Args:
    config_path: a TOML file holding pylint's effective configuration, as `pylint --generate-toml-config` prints it.

  Returns:
    The skipped base names and the compiled skip patterns; both empty when the file names none.
  """
  # the options sit in the main table of the generated configuration
  with open(config_path, 'rb') as handle:
    section: dict = tomllib.load(handle)
  for key in _PYLINT_MAIN_SECTION:
    section = section.get(key, {})

  # pylint matches the patterns from the start of a base name
  return (frozenset(section.get(_PYLINT_IGNORE, [])),
          tuple(re.compile(pattern) for pattern in section.get(_PYLINT_IGNORE_PATTERNS, [])))


def filter_pylint_skipped(paths: list[str], target: str, names: frozenset[str],
                          patterns: tuple[re.Pattern[str], ...]) -> list[str]:
  """
  Drop the files pylint's own walk of a directory would never reach.

  Guarantees:
    - A file is dropped when the target directory or any directory between the target and the file has a base name
      in `names` or matching one of `patterns` from its start; every other file is kept, in order.

  Args:
    paths: the files listed under `target`, each spelled under it.
    target: the directory the files were listed from, as the caller spelled it.
    names: the base names pylint skips.
    patterns: the base-name patterns pylint skips.

  Returns:
    The files pylint's walk would reach.
  """

  # Contract:
  # A file is dropped exactly when the target directory or a directory between the target and the file has a base
  # name in `names` or matching one of `patterns` from its start; every other file is kept in its order.

  # Domain(pytool.scan-exclusions):
  # # A linter's own directory skips survive an explicit file list
  # The linter skips a directory by its base name only while it walks a tree itself; a file handed to it by name is
  # checked whatever directory holds it. When a scan hands the linter the files of a tree instead of the tree, the
  # directories the linter would have skipped are dropped first, the named directory itself included, so the scan
  # checks the same files the linter's own walk would.

  # the target's own base name counts, as it does when the linter is handed the directory; that is the real name
  # of the directory, so `.` stands for the directory it names
  base = os.path.normpath(target)
  head = os.path.basename(os.path.abspath(base))

  # a file survives when no directory on its way down from the target is skipped
  kept: list[str] = []
  for path in paths:
    below = os.path.relpath(os.path.dirname(path), base)
    dirs = [ head, *( part for part in below.split(os.sep) if part != os.curdir ) ]
    if not any(name in names or any(pattern.match(name) for pattern in patterns) for name in dirs):
      kept.append(path)
  return kept


def query_ignored_paths(start: Path) -> frozenset[Path]:
  """
  List the paths git ignores in the checkout a directory sits in.

  Args:
    start: any directory inside the checkout.

  Returns:
    The resolved paths of the ignored files and of the ignored directories, each directory as one entry; empty
    outside a checkout or when git cannot list them.
  """
  # guard: outside a checkout nothing is ignored
  top = python_locator.find_checkout_toplevel(start)
  if top is None:
    return frozenset()

  # guard: a listing git refuses ignores nothing, announced so the wider collection is not silent
  listed = _run_git(str(top), _GIT_IGNORED_ARGS)
  if listed is None or listed.returncode != 0:
    print(f'py_sources: git ls-files failed in {top}; nothing is treated as ignored', file = sys.stderr)
    return frozenset()

  # a directory entry ends with a slash, which the path form drops
  return frozenset(top / rel for rel in _split_nul(listed.stdout))


def main(argv: list[str] | None = None) -> int:
  """
  Print the Python files of every target, each ended by a NUL byte.

  Args:
    argv: arguments without the program name; defaults to `sys.argv[1:]`.

  Returns:
    Process exit code, always 0.
  """
  # one or more file or directory targets
  # waiver: argparse surface strings, not reusable domain keys
  parser = argparse.ArgumentParser(description = 'List the Python files a check of the targets covers')
  # waiver: argparse surface strings, not reusable domain keys
  parser.add_argument('targets', nargs = '+', help = 'files or directories to list')
  # waiver: argparse surface strings, not reusable domain keys
  parser.add_argument('--pylint-config', default = None,
                      help = "pylint's generated TOML configuration; drop what its directory walk would skip")
  args = parser.parse_args(argv)

  # the directories pylint skips by name, when the caller hands pylint the list instead of the directory
  skips = read_pylint_skips(args.pylint_config) if args.pylint_config else None

  # NUL-terminated so that any file name survives the shell's read loop
  out = sys.stdout.buffer
  for target in args.targets:
    paths = query_python_files(target)
    if skips is not None and os.path.isdir(target):
      paths = filter_pylint_skipped(paths, target, *skips)
    for path in paths:
      out.write(os.fsencode(path) + b'\0')
  out.flush()
  return 0


# entry point when executed as a script rather than imported as a module
if __name__ == '__main__':
  sys.exit(main())
