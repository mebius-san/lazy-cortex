"""
The mark that allows a job to run beside another one: the check of its value and its reading back.

The mark is an object naming what the job is going to change, `paths` from the repository root and free-form `keys`.
It is recorded in the job's `config.json` at dispatch; nothing schedules by it yet.
"""
from __future__ import annotations

import json
from pathlib import PureWindowsPath

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import JobConfigKey, JobFile, ParallelKey  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# The two lists a mark may carry.
_LIST_KEYS = ( ParallelKey.PATHS, ParallelKey.KEYS )
# Path segments that lead nowhere by themselves; a `**` may stand for no segment at all.
_FLAT_SEGMENTS = ( "", ".", "**" )


def check_shape(mark: object) -> None:
  """
  Check that a mark is an object holding nothing but its two lists of non-empty strings.

  Args:
    mark: The value given as the mark.

  Raises:
    ValueError: If the value is not such an object.
  """
  # guard: only an object can name what the job changes
  if not isinstance(mark, dict):
    raise ValueError(f"{JobConfigKey.PARALLEL} must be an object, got {mark!r}")

  # guard: an unknown key would be dropped by whoever reads the mark later
  if unknown := sorted(str(key) for key in mark if key not in _LIST_KEYS):
    raise ValueError(f"{JobConfigKey.PARALLEL} has unknown key(s) {unknown}, expected only {list(_LIST_KEYS)}")

  # both lists have one form
  for key, elements in mark.items():
    # guard: anything but a list of non-empty strings names nothing
    if not isinstance(elements, list) or not all(isinstance(element, str) and element for element in elements):
      raise ValueError(f"{JobConfigKey.PARALLEL}.{key} must be a list of non-empty strings, got {elements!r}")


def check_path(path: str) -> None:
  """
  Check that a path or mask stays inside the repository it is counted from.

  Args:
    path: The path or mask, written with `/`.

  Raises:
    ValueError: If it is absolute or leads above the repository root.
  """
  # guard: an absolute path names a place of this machine, not of the repository
  if path.startswith("/") or PureWindowsPath(path).is_absolute():
    raise ValueError(f"{JobConfigKey.PARALLEL}.{ParallelKey.PATHS}: {path!r} is absolute, "
                     f"expected a path from the repository root")

  # how many segments below the root the walk along the path stands
  depth = 0
  for segment in path.split("/"):
    if segment in _FLAT_SEGMENTS:
      continue
    depth += -1 if segment == ".." else 1

    # guard: the walk went above the root
    if depth < 0:
      raise ValueError(f"{JobConfigKey.PARALLEL}.{ParallelKey.PATHS}: {path!r} leaves the repository root")


def validate_mark(mark: object) -> None:
  """
  Check a mark as a dispatch accepts it.

  Args:
    mark: The value given as the mark.

  Raises:
    ValueError: If the value is not an object, carries an unknown key, holds a value that is not a list of non-empty
      strings, or names a path that is absolute or leaves the repository root.
  """
  # the shape comes first, so the paths below are known to be strings
  check_shape(mark)
  if isinstance(mark, dict):
    for path in mark.get(ParallelKey.PATHS, []):
      check_path(path)


def read_mark(jdir: Path) -> dict | None:
  """
  Read the mark a job was queued with.

  Args:
    jdir: The job's bundle directory.

  Returns:
    The mark as recorded, possibly empty; None for an ordinary job, or when its config is missing or unreadable.
  """
  # a config that cannot be read carries no mark
  try:
    config = json.loads((jdir / JobFile.CONFIG).read_text(encoding = "utf-8"))
  except (OSError, ValueError):
    return None

  # guard: a config that is not an object carries no mark
  if not isinstance(config, dict):
    return None
  mark = config.get(JobConfigKey.PARALLEL)
  return mark if isinstance(mark, dict) else None
