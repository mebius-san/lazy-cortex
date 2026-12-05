from __future__ import annotations

import os
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import EnvVar  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_main_checkout  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# waiver: XDG default directory name relative to the home directory, not a domain constant
_XDG_CACHE_DEFAULT = ".cache"
# Directory under the cache home that holds the write root of every daemon checkout on this host
_RUNTIME_DIR = "lazy-runtime"
# Subdirectory of a write root that holds the tool caches of every job
_CACHE_DIR = "cache"
# Subdirectory of a write root that holds one temporary directory per job
_TMP_DIR = "tmp"


# ----------------------------------------------------------------------------------------
class DaemonWriteRoot:
  """
  The one directory outside the checkout where the expert jobs of a daemon checkout may write.

  Every write a job makes outside its checkout lands here: tool caches under one shared
  directory, temporary files under a directory of the job's own. The location depends only on
  the host's cache home and the name of the repository's main checkout, so nothing a job can
  write moves it.

  Attributes:
    path: Absolute location of the write root; the directory itself need not exist.
  """

  def __init__(self, *, path: Path) -> None:
    """
    Wrap the absolute location of one checkout's write root.

    Args:
      path: Absolute location of the write root.
    """
    # the write root every other location is derived from
    self.path: Path = path

  @classmethod
  def for_repo(cls, repo: Path | str) -> DaemonWriteRoot:
    """
    Return the write root of the repository a directory belongs to.

    Guarantees:
      - A linked worktree, a subdirectory and the main checkout of one repository get the same
        write root.
      - The location is read from the process environment and the repository's main checkout
        alone, never from a settings file or a project file.

    Args:
      repo: Any directory of the repository: its main checkout, a subdirectory or a linked worktree.

    Returns:
      The write root `<cache home>/lazy-runtime/<main checkout name>`, where the cache home is
      `$XDG_CACHE_HOME` when set and non-empty, else `~/.cache`; the directory need not exist.
    """

    # Contract:
    # A linked worktree, a subdirectory and the main checkout of one repository get the same
    # write root.

    # Contract:
    # The location is read from the process environment and the repository's main checkout
    # alone, never from a settings file or a project file.

    # Domain(runtime.job-execution):
    # # Every write of a daemon job outside its checkout lands in one directory
    # A job of the daemon writes tool caches and temporary files outside the checkout it works in. All of them
    # land in one directory of the host's cache home, named after the project's checkout, so the confinement
    # grants exactly one place and no tool has to be named in advance. The location depends only on the host
    # and on the checkout's name; nothing a job can write, neither a settings file nor a project file, moves it.
    # Every working copy of the project, the jobs' own copies included, shares the one directory.

    # an explicit cache home wins over the home-relative default
    cache_home = os.environ.get(EnvVar.XDG_CACHE_HOME) or str(Path.home() / _XDG_CACHE_DEFAULT)
    return cls(path = Path(cache_home).absolute() / _RUNTIME_DIR / query_main_checkout(Path(repo)).name)

  @property
  def cache_dir(self) -> Path:
    """
    Absolute path of the directory inside the write root where every job of the checkout keeps its tool caches.
    """
    return self.path / _CACHE_DIR

  def job_tmp_dir(self, job_id: str) -> Path:
    """
    Return the temporary directory of one job.

    Args:
      job_id: The job's id, the name of its job directory.

    Returns:
      Absolute path of `tmp/<job_id>` inside the write root.
    """
    return self.path / _TMP_DIR / job_id
