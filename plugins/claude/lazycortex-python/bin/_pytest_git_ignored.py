"""
Pytest plugin that keeps test collection out of the paths git ignores.

A directory walk during collection never enters an ignored directory nor collects an ignored file, so installed
third-party packages and build output inside the tested tree are not collected. A path named on the command line is
collected even when git ignores it, together with everything under it. Outside a git checkout the plugin is a no-op.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from _pytest.config import Config


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import py_sources  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Stash key holding the resolved paths git ignores in the checkout of the run
IGNORED_PATHS: pytest.StashKey[frozenset[Path]] = pytest.StashKey()

# Stash key holding the resolved paths named on the command line
NAMED_PATHS: pytest.StashKey[tuple[Path, ...]] = pytest.StashKey()

# Separator between a path and a node selector in a command-line argument
NODE_ID_SEP = '::'


# ----------------------------------------------------------------------------------------
# waiver: pytest discovers hook implementations as module-level functions by name — they
# cannot be methods on a class in a `-p`-loaded plugin module
def pytest_configure(config: Config) -> None:
  """
  Record what git ignores in the checkout of the run and which paths the command line names.

  Args:
    config: the active pytest configuration for this session.
  """
  # opt: one git listing per run is enough, because the collection never changes what git ignores
  config.stash[IGNORED_PATHS] = py_sources.query_ignored_paths(config.rootpath)

  # a node selector after the path names the same file
  config.stash[NAMED_PATHS] = tuple(Path(arg.split(NODE_ID_SEP, 1)[0]).resolve() for arg in config.args)


# waiver: pytest discovers hook implementations as module-level functions by name — they
# cannot be methods on a class in a `-p`-loaded plugin module
def pytest_ignore_collect(collection_path: Path, config: Config) -> bool | None:
  """
  Skip a path that git ignores, unless the command line names it or a path inside it.

  Guarantees:
    - A path git ignores, or one inside an ignored directory, is never collected, unless the command line names
      that ignored entry or a path inside it.
    - Every path no ignored entry covers is left to pytest's own rules.
    - Outside a git checkout, or when git cannot list what it ignores (announced on stderr), no path is skipped.

  Args:
    collection_path: the path pytest is about to collect.
    config: the active pytest configuration for this session.

  Returns:
    True to skip the path; None to leave the decision to pytest's own rules.
  """

  # Contract:
  # A path git ignores, or one inside an ignored directory, is NEVER collected, unless the command line names that
  # ignored entry or a path inside it; every other path is left to pytest's own rules (None, never False). When git
  # cannot list what it ignores, the failure is announced on stderr and nothing is skipped.

  # the nearest ignored entry at or above the path decides; a path with none is pytest's call
  ignored = config.stash.get(IGNORED_PATHS, frozenset())
  path = collection_path.resolve()
  entry = next(( candidate for candidate in ( path, *path.parents ) if candidate in ignored ), None)
  if entry is None:
    return None

  # an ignored entry the command line reaches into was named on purpose
  named = config.stash.get(NAMED_PATHS, ())
  return None if any(target == entry or entry in target.parents for target in named) else True
