#!/usr/bin/env python3

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The file name; the leading zeros make `site` process it before any other `.pth` file of the venv
PTH_NAME = "00-lazy-python-bytecode.pth"

# The file's one line: `site` runs a line that starts with `import`, so the prefix is set at every start of the
# venv's interpreter, `-I` included, unless one is set already
PTH_TEXT = ("import os, sys; sys.pycache_prefix = sys.pycache_prefix or os.path.join("
            "os.environ.get('XDG_CACHE_HOME') or os.path.join(os.path.expanduser('~'), '.cache'), "
            "'python-bytecode')\n")

# Where a venv keeps its packages: `lib/python<X.Y>/site-packages` on POSIX, `Lib/site-packages` on Windows
_POSIX_LIB = "lib"
_POSIX_PYTHON_PREFIX = "python"
_WINDOWS_LIB = "Lib"
_SITE_PACKAGES = "site-packages"

# The text encoding of the file
_ENCODING = "utf-8"

# The answers of `write` and `check`
INSTALLED, UNCHANGED, REFRESHED = "installed", "unchanged", "refreshed"
PRESENT, ABSENT, STALE, NO_VENV = "present", "absent", "stale", "no-venv"

# Exit statuses: a run that answered, a `write` into a venv with no package directory, and a file that could not
# be read or written
EXIT_OK = 0
EXIT_NO_VENV = 1
EXIT_FAILED = 2


def find_site_dirs(venv: Path) -> list[Path]:
  """
  List the package directories of a venv.

  Args:
    venv: Root directory of the virtual environment.

  Returns:
    The `site-packages` directories the venv has, empty when it has none.
  """

  # Domain(pytool.stray-bytecode):
  # # Bytecode prefix file of a venv
  # Every package directory of a venv carries one small start-up file. Each time the venv's interpreter starts, the
  # file points the bytecode prefix at a `python-bytecode` folder in the user's cache directory, which is the
  # cache-home variable's folder when that variable is set and non-empty, else `.cache` in the home directory, so
  # bytecode stays out of the source tree. A prefix the environment or the `-X pycache_prefix` option already set
  # is kept. The file also works under the isolated mode `-I`, because the start-up processing of such files still
  # runs there, which is why the file is used instead of the environment variable that `-I` ignores. The venv's
  # state is present when every package directory holds the current text, absent when none holds the file, and
  # stale for any other mix. A write fills only the directories whose text differs. A venv that does not exist
  # yet is not a defect: the configure step writes the file when it creates the venv.

  # every package directory the venv has, in a stable order
  found: list[Path] = []
  lib = venv / _POSIX_LIB
  if lib.is_dir():
    found.extend(lib / name / _SITE_PACKAGES for name in sorted(os.listdir(lib))
                 if name.startswith(_POSIX_PYTHON_PREFIX) and (lib / name / _SITE_PACKAGES).is_dir())
  if (venv / _WINDOWS_LIB / _SITE_PACKAGES).is_dir():
    found.append(venv / _WINDOWS_LIB / _SITE_PACKAGES)
  return found


def _read(path: Path) -> str | None:
  """
  Read a text file without failing on a missing or unreadable one.

  Args:
    path: File to read.

  Returns:
    The file's text, or `None` when it is absent or cannot be read.
  """

  # the file's text, or None when it is absent or unreadable
  try:
    return path.read_text(encoding = _ENCODING)
  except (OSError, UnicodeDecodeError):
    return None


def read_state(venv: Path) -> str:
  """
  Tell whether the venv carries the current bytecode `.pth` file.

  Args:
    venv: Root directory of the virtual environment.

  Returns:
    `present` when every package directory holds the current file, `absent` when none holds it, `stale` for any other
    mix, and `no-venv` when the venv has no package directory.
  """

  # guard: a venv with no package directory has no place for the file
  site_dirs = find_site_dirs(venv)
  if not site_dirs:
    return NO_VENV

  # every directory current, none holding the file, or any other mix
  texts = [ _read(site_dir / PTH_NAME) for site_dir in site_dirs ]
  if all(text == PTH_TEXT for text in texts):
    return PRESENT
  if all(text is None for text in texts):
    return ABSENT
  return STALE


def write(venv: Path) -> str:
  """
  Put the current bytecode `.pth` file into every package directory of the venv.

  The file sets `sys.pycache_prefix` to the user's bytecode cache at every start of the venv's interpreter, unless a
  prefix is set already.

  Notes:
    - Writes the file into each package directory that does not hold the current text; a current one is left as is.

  Args:
    venv: Root directory of the virtual environment.

  Returns:
    `installed` when the file was absent everywhere, `refreshed` when an outdated copy was replaced, `unchanged` when
    the file was current already, and `no-venv` when the venv has no package directory.

  Raises:
    OSError: If the file cannot be written into a package directory.
  """

  # guard: a venv with no package directory has no place for the file
  state = read_state(venv)
  if state == NO_VENV:
    return NO_VENV

  # guard: a current file is left as it is
  if state == PRESENT:
    return UNCHANGED

  # every package directory gets the current text
  for site_dir in find_site_dirs(venv):
    if _read(site_dir / PTH_NAME) != PTH_TEXT:
      (site_dir / PTH_NAME).write_text(PTH_TEXT, encoding = _ENCODING)
  return INSTALLED if state == ABSENT else REFRESHED


def main(argv: list[str] | None = None) -> int:
  """
  Run the `write` or `check` command on a venv.

  Notes:
    - Prints the answer to standard output and a write failure to standard error.
    - `write` changes the venv's package directories; `check` only reads them.

  Args:
    argv: Command-line arguments, a command (`write` or `check`) and the venv directory; `None` reads them from the
      process.

  Returns:
    Exit status: 0 when the command answered, 1 for a `write` into a venv with no package directory, 2 when the file
    cannot be written.
  """

  # one command and the venv it works on
  parser = argparse.ArgumentParser(prog = "bytecode_pth", description = "Keep a venv's bytecode out of the tree.")
  parser.add_argument("command", choices = ( "write", "check" ))
  parser.add_argument("venv", type = Path)
  args = parser.parse_args(argv)

  # `check` only reads; `write` fails on a venv with no package directory
  if args.command == "check":
    print(read_state(args.venv))
    return EXIT_OK
  try:
    state = write(args.venv)
  except OSError as error:
    print(f"bytecode_pth: cannot write into {args.venv}: {error}", file = sys.stderr)
    return EXIT_FAILED
  print(state)
  return EXIT_NO_VENV if state == NO_VENV else EXIT_OK


if __name__ == "__main__":
  sys.exit(main())
