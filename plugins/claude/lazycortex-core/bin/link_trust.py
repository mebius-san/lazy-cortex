"""
Which of the places a confinement names a job could have redirected through a symlink.

A confined job may create, move and redirect anything inside the places it may write. A symlink found there, or in
the place of such a place itself, therefore says nothing about what the operator allowed. This module settles where
each named place really lies, following only the symlinks no job could have made, and names the ones it refused.
"""
from __future__ import annotations

import os
import unicodedata

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterable
  from pathlib import Path


# Longest chain of symlinks followed for one path; a longer one is a loop
_MAX_LINKS = 40
# Temporary directory Claude Code gives the commands of every confined session, besides the one named after the
# user
_SESSION_TEMP_ROOT = "/tmp/claude"


def is_covered_by(target: str, entry: str) -> bool:
  """
  Report whether one place reaches a location.

  Args:
    target: Absolute location to test.
    entry: Absolute path of the place.

  Returns:
    True when the place is the location itself or a directory above it.
  """
  return target == entry or target.startswith(entry.rstrip(os.sep) + os.sep)


def _find_identity(path: str) -> tuple[int, int] | None:
  """
  Return what tells one place on disk from every other, however its path is spelled.

  Args:
    path: Absolute path; a link in its last position is not followed.

  Returns:
    The device and the file number, or None when nothing readable stands there.
  """
  try:
    found = os.lstat(path)
  except OSError:
    return None
  return found.st_dev, found.st_ino


def _find_marks(path: str) -> set[tuple[int, int] | tuple[tuple[int, int], str]]:
  """
  Return what tells a place from every other, even while something else stands in its position.

  Args:
    path: Absolute path; a link in its last position is not followed.

  Returns:
    The identity of what stands there and the position itself, a folded name in an identified directory; without the
    parts nothing readable answers for.
  """
  marks: set[tuple[int, int] | tuple[tuple[int, int], str]] = set()
  if (own := _find_identity(path)) is not None:
    marks.add(own)

  # the name is folded, since a file system may take several spellings of it for one
  if (parent := _find_identity(os.path.dirname(path))) is not None:
    # waiver: the name of a Unicode normal form, an external token
    marks.add(( parent, unicodedata.normalize("NFC", os.path.basename(path)).casefold() ))
  return marks


def is_within(location: str, places: Iterable[str]) -> bool:
  """
  Report whether a location lies in one of several places, however either is spelled.

  Args:
    location: Absolute location to test; no link in it is followed.
    places: Absolute paths of the places.

  Returns:
    True when one of the places is the location itself or a directory above it.
  """
  places = list(places)
  if any(is_covered_by(location, place) for place in places):
    return True

  # one place may be spelled in several ways, by letter case above all, so what is on disk is compared too
  marks = { mark for place in places for mark in _find_marks(place) }
  above = [ location ]
  while (parent := os.path.dirname(above[-1])) != above[-1]:
    above.append(parent)
  return any(not marks.isdisjoint(_find_marks(place)) for place in above)


def query_session_temp_dirs() -> list[str]:
  """
  List the temporary directories Claude Code opens to every confined command on its own.

  Returns:
    Their absolute paths with the system's own links resolved; the directories need not exist.
  """
  # the directory named after the user exists only on hosts that number their users
  names = [ _SESSION_TEMP_ROOT, *([ f"{_SESSION_TEMP_ROOT}-{os.getuid()}" ] if hasattr(os, "getuid") else []) ]
  return [ os.path.join(os.path.realpath(os.path.dirname(name)), os.path.basename(name)) for name in names ]


# ----------------------------------------------------------------------------------------
class LinkTrust:
  """
  The places jobs may write, each settled to its real location without following a link a job could have made.

  Guarantees:
    - A write place with a link in its own position, or with a link a job could have made on the way to it, is
      refused: `settled` holds None for it and `refused` names that link.
    - Every place is judged against all of `places` together, whichever of them is named first.

  Attributes:
    settled: Real location of each named write place, keyed by the place as named; None for a refused one.
    refused: The link that got a write place refused, keyed by the place as named.
  """

  # Contract:
  # A write place with a link in its own position, or with a link a job could have made on the way to it, is refused:
  # `settled` holds None for it and `refused` names that link.

  # Contract:
  # Every place is judged against all of `places` together, so a place named later still refuses a link met on the
  # way to an earlier one.

  def __init__(self, places: list[str], *, open_dirs: list[str] | None = None) -> None:
    """
    Settle every write place against all the others.

    Args:
      places: Absolute paths of the places jobs may write, as their sources name them.
      open_dirs: Further real locations jobs may write that are not to be settled themselves.
    """
    # the outcome of the last settling pass
    self.settled: dict[str, str | None] = {}
    self.refused: dict[str, str] = {}

    # every real location a job may have changed; it only grows, so the settling ends
    self._reach: set[str] = set(open_dirs or [])
    self._settle(places)

  def _settle(self, places: list[str]) -> None:
    """
    Find the real location of every write place, or the link that gets it refused.

    Args:
      places: Absolute paths of the places, as named.
    """

    # Domain(runtime.preflight):
    # # A link a job could have made opens nothing
    # A job may create, move and redirect anything inside the places it may write, and it may even move such a place
    # away and leave a link in its stead. The temporary directories the confinement opens on its own are such places
    # too. A link found there is therefore the job's word, not the operator's, and if the confinement followed it, a
    # job would choose what the next job may write. Such a link is never followed, neither for writing nor for
    # reading, and a link to another link is no exception. A place whose own position holds a link is not granted at
    # all, not even as spelled, because the confinement would follow the spelling. The checkout itself is the one
    # exception, since the daemon is pointed at it, and it is granted where it really lies. A link above a place,
    # where no job can write, is the machine's or the operator's own and is followed. A write place refused this way
    # is reported to the operator together with what would open it.

    # a location found late may lie above a link followed earlier, so the pass repeats until nothing new turns up
    known = -1
    while known != len(self._reach):
      known = len(self._reach)
      for place in places:
        parent, link = self._walk(os.path.dirname(place))
        own = None if parent is None else os.path.join(parent, os.path.basename(place))
        if own is not None:
          self._reach.add(own)

          # the position of a write place is a job's to change, so a link standing there is refused
          link = own if os.path.islink(own) else None

        # the outcome of this pass replaces that of the pass before
        self.settled[place] = own if link is None else None
        if link is not None:
          self.refused[place] = link

  def _walk(self, path: str, *, links_only: bool = True) -> tuple[str | None, str | None]:
    """
    Resolve a path link by link, stopping at the first link a job could have made.

    Args:
      path: Absolute path to resolve.
      links_only: False to stop at the first position within a job's reach, whatever stands there.

    Returns:
      The real location and None, or None and the real location it stopped at.
    """
    # the parts still to walk, nearest last
    pending = list(reversed(path.split(os.sep)))
    current, followed = os.sep, 0
    while pending:
      part = pending.pop()

      # an empty or a dot part stays in place, a double dot climbs from the real location
      if part in ( "", os.curdir ):
        continue
      if part == os.pardir:
        current = os.path.dirname(current)
        continue
      step = os.path.join(current, part)

      # guard: what stands in a job's reach now may be something else a moment later
      if not links_only and self.is_reachable(step):
        return None, step
      if not os.path.islink(step):
        current = step
        continue

      # guard: a link within a job's reach, or an endless chain, is never followed
      followed += 1
      if followed > _MAX_LINKS or self.is_reachable(step):
        return None, step

      # the link's own text is walked like the rest of the path
      target = os.readlink(step)
      current = os.sep if os.path.isabs(target) else current
      pending.extend(reversed(target.split(os.sep)))
    return current, None

  def is_reachable(self, location: str) -> bool:
    """
    Report whether a job may have changed what stands at a real location.

    Args:
      location: Absolute real location.

    Returns:
      True when a write place, or its former position, is the location or lies above it.
    """
    return is_within(location, self._reach)

  def resolve(self, path: str) -> str | None:
    """
    Find the real location of a path that is not a write place itself.

    Guarantees:
      - A link standing in a write place, in the former position of one or in one of `open_dirs` is never followed:
        a path leading through it resolves to None. Every other link is followed.

    Args:
      path: Absolute path to resolve.

    Returns:
      Its real location, or None when a link a job could have made stands on the way.
    """

    # Contract:
    # A link standing in a write place, in the former position of one or in one of `open_dirs` is NEVER followed: a
    # path leading through it resolves to None. Every other link is followed.

    return self._walk(path)[0]

  def is_exposed(self, path: str) -> bool:
    """
    Report whether a job may have a say in what a path leads to.

    Args:
      path: Absolute path; links are followed.

    Returns:
      True when any position on the way, the last one included, lies within a job's reach.
    """
    return self._walk(path, links_only = False)[0] is None


# ----------------------------------------------------------------------------------------
def is_job_writable(location: Path | str, places: Iterable[str]) -> bool:
  """
  Report whether a job could have written what a path leads to, or could turn the path elsewhere.

  Guarantees:
    - The answer does not depend on what a job has put in its places at the moment: every position on the way counts,
      and a place counts both as spelled and where it leads.

  Args:
    location: Path to test; links are followed.
    places: Absolute paths of the places a job can write.

  Returns:
    True when any position on the way lies in one of the places.
  """

  # Contract:
  # The answer does not depend on what a job has put in its places at the moment: every position on the way counts,
  # and a place counts both as spelled and where it leads. A caller runs the path later, when a link that stood there
  # may be gone.

  spelled = [ spelling for place in places for spelling in ( place, os.path.realpath(place) ) ]
  return LinkTrust(spelled).is_exposed(os.path.join(os.getcwd(), location))


def query_stable_path(path: str, places: list[str]) -> str:
  """
  Return a spelling of a path that no job can turn elsewhere through a link.

  Guarantees:
    - A path that passes through no link a job could change is returned as spelled.

  Args:
    path: Absolute path.
    places: Absolute paths of the places a job can write.

  Returns:
    The path as spelled, or its real location when a link on the way lies within a job's reach; whether a job can
    write that location itself is not judged.
  """

  # Contract:
  # A path that passes through no link a job could change is returned as spelled, because a program may choose what
  # to do by the name it is started under, and an upgrade may remove the location a link leads to.

  return path if LinkTrust(places).resolve(path) is not None else os.path.realpath(path)
