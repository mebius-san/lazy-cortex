"""
Guard of the files that grant rights against the processes the daemon starts for its routines.

A routine's command comes from the tracked settings, which a job can write, and it runs outside the sandbox. The
daemon marks every such process, and the shared file writers ask this module before they write.
"""
from __future__ import annotations

import os
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import ClaudeSettingsFile, EnvVar, RuntimeFile, SettingsFile  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The files of any checkout that grant rights, relative to its root
CHECKOUT_FILES = ( SettingsFile.LOCAL_REL, ClaudeSettingsFile.LOCAL, RuntimeFile.SANDBOX_SETTINGS )
# The names of the files of the user's Claude config directory that grant rights
_USER_FILES = tuple(
  Path(rel).name
  for rel in ( SettingsFile.REL, SettingsFile.LOCAL_REL, ClaudeSettingsFile.PROJECT, ClaudeSettingsFile.LOCAL )
)
# The user's default Claude config directory
_CONFIG_DIR = "~/.claude"
# The variable that moves the user's Claude config directory
_CONFIG_DIR_ENV = "CLAUDE_CONFIG_DIR"


# ----------------------------------------------------------------------------------------
class RightsWriteError(PermissionError, ValueError):
  """
  Refusal of a change only the operator may make, asked for by a process of a routine.

  A command that reports a permission error or a value error as an error message reports this refusal too.
  """


def is_routine_process() -> bool:
  """
  Tell whether the daemon started this process, or one of its ancestors, for a routine.

  Returns:
    True when the environment carries the daemon's mark with any non-empty value.
  """
  return bool(os.environ.get(EnvVar.ROUTINE_PROCESS))


def refuse_from_routine(path: Path | str) -> None:
  """
  Refuse to change a file that grants rights when a routine's process asks for it.

  Guarantees:
    - In a routine's process a file that grants rights is refused under every spelling that leads to it: another
      letter case, `..` segments, a symbolic or hard link to it, a link on the way to it. A hard link is
      recognised for the user's files and for the files of the checkouts around `path` and around the process's
      working directory.
    - Outside a routine's process nothing is refused.

  Args:
    path: The file about to be written, replaced, moved or removed; it need not exist.

  Raises:
    RightsWriteError: If the process belongs to a routine and the file grants rights.
  """

  # Contract:
  # In a process the daemon marked as a routine's, a file that grants rights is ALWAYS refused, whatever spelling
  # leads to it: another letter case, `..` segments, a symbolic or hard link to it, a link on the way to it. A hard
  # link is recognised for the user's files and for the files of the checkouts around the path and around the
  # process's working directory.

  # Contract:
  # Outside a routine's process nothing is refused: the operator and the daemon itself write these files.

  # Domain(settings.versioning):
  # # A routine never writes the settings that grant rights
  # Anyone with access to the repository can change the shared settings, where routines are written, so a command of
  # the operator's own counts only from the machine's own settings. A routine that could write those would turn its
  # text into the operator's consent. So the daemon marks every process it starts for a routine, and what that
  # process starts inherits the mark. A live session started for a test is the exception: it gets a clean environment
  # and a confinement of its own. A marked process is refused every change of the machine's own settings, of the
  # user's settings and of the recorded confinement of jobs. The same command run by the operator works. The routine
  # that runs the jobs keeps the few changes a job needs: rebuilding the recorded confinement from its own sources,
  # switching automatic plugin updates off, taking out the extra directories the operating system asks consent for,
  # and giving a job's own working copy the machine's settings as they stand. Switching updates off also copies a
  # plugin marketplace the shared settings declare and the machine's settings do not name yet, and records the copy;
  # the copy follows the shared declaration when that changes and goes when it is removed, while an entry the
  # operator wrote stays as it is.

  # guard: the operator's own process and the daemon write these files freely
  if not is_routine_process():
    return

  # guard: neither the path as spelled, nor the place it leads to, nor the file itself grants rights
  if not any(_grants_rights(Path(form)) for form in ( os.path.abspath(path), os.path.realpath(path) )):
    return
  raise RightsWriteError(f"{path} grants rights and a routine may not change it; the operator runs this command")


def _grants_rights(path: Path) -> bool:
  """
  Tell whether an absolute path names a file that grants rights, ignoring letter case.

  Args:
    path: Absolute path without `..` segments.

  Returns:
    True for a rights file of any checkout and for a settings file of the user's Claude config directory, under its
    own name or as a hard link.
  """
  # letter case is folded because the usual file systems of macOS and Windows ignore it
  folded = Path(str(path).casefold())
  if any(folded.parts[-2:] == Path(rel.casefold()).parts for rel in CHECKOUT_FILES):
    return True

  # the default directory counts beside the moved one: the user's `lazy.settings.json` always lives there
  homes = [ Path(home) for home in ( os.path.expanduser(_CONFIG_DIR), os.environ.get(_CONFIG_DIR_ENV) ) if home ]
  user_files = [ home / name for home in homes for name in _USER_FILES ]
  spelled = [ resolve(file).casefold() for file in user_files for resolve in ( os.path.abspath, os.path.realpath ) ]
  if str(folded) in spelled:
    return True

  # one directory may have two spellings no path resolution joins, so its identity is compared too
  if folded.name in _USER_FILES and any(_is_same(path.parent, home) for home in homes):
    return True

  # a hard link carries any name, so the file is compared with the rights files it could be
  roots = dict.fromkeys([ *path.parents, Path.cwd(), *Path.cwd().parents ])
  checkout_files = [ root / rel for root in roots for rel in CHECKOUT_FILES ]
  return any(_is_same(path, file) for file in [ *user_files, *checkout_files ])


def _is_same(one: Path, other: Path) -> bool:
  """
  Tell whether two paths name one existing file or directory.

  Args:
    one: The first path.
    other: The second path.

  Returns:
    True when both exist and are the same object on disk; False when either is absent or cannot be read.
  """
  try:
    return os.path.samefile(one, other)
  except OSError:
    return False
