from __future__ import annotations

# standard library imports (block 4)
import subprocess

# local project imports (block 6)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import RoutineKey, StateKey  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# The registry's type name of a routine that watches a git history
_TYPE_GIT = "git"
# The registry field naming the checkout a git routine watches, and its default
_REPO_DIR = "repo_dir"
_OWN_DIR = "."
# git's documented exit codes for "yes" and "no"; any other code means it could not answer
_GIT_YES = 0
_GIT_NO = 1


def drop_unregistered(repo_root: Path, registry: dict[str, dict]) -> list[str]:
  """
  Drop the scheduling state of the routines the project no longer registers.

  A removed routine's state stays while a registered watch may still take over the place it had read up to, and
  settings that register no routine drop nothing.

  Guarantees:
    - A registered routine's records are never dropped, and an empty registry drops nothing.
    - A removed routine's records stay while a registered `git` routine has not started watching, or started at or
      after its place, or git cannot answer.
    - A record written after it was judged is never dropped.

  Notes:
    - Rewrites `.runtime/state.json` when there is anything to drop.
    - Runs git in the checkouts the registered watches read.

  Args:
    repo_root: Repository root the daemon is driving.
    registry: Every routine entry of the project's settings by its name, the broken ones included.

  Returns:
    The names of the routines whose records were dropped, sorted.
  """

  # Contract:
  # `registry` MUST hold every registered routine, broken entries included: a routine absent from it is treated as
  # removed. A registered routine's records are NEVER dropped, and an empty registry drops nothing.

  # Contract:
  # A removed routine's records, its last run included, MUST stay while a registered `git` routine may still take
  # over its place: one has not started watching, or started at or after that place, or git cannot answer.

  # Contract:
  # A record written after it was judged is NEVER dropped.

  # Domain(runtime.routines):
  # # The state of a removed routine is dropped, its unread place is not
  # A routine that left the settings never runs again, so its last run and the place it had read the history up to
  # are dropped. A renamed routine looks the same for a while: the settings with the new name arrive before the
  # place is moved to it, and a place dropped in between would lose the wakes nobody has read yet.
  # So a removed watch keeps its place while some registered watch has not started, and while a registered watch
  # that started from the current commit, having read nothing before it, could be its successor: the old place lies
  # at or before the commit the new watch started from. A place past that commit was reached by a watch that lived
  # beside the new one, so it is no predecessor and is dropped.

  # guard: settings that register nothing at all are a project being set up or a file being rewritten
  if not registry:
    return []
  state = runtime_state.load(repo_root)
  watches = state.get(StateKey.GIT_WATCH) or {}
  last_run = state.get(StateKey.LAST_RUN) or {}
  gone = ( set(watches) | set(last_run) ) - set(registry)

  # a place some registered watch may still take over stays, and the routine's last run stays with it
  dropped = sorted(name for name in gone if not _is_place_wanted(repo_root, name, watches, registry))
  if not dropped:
    return []

  # only the record that was judged is dropped: one written since belongs to whoever wrote it
  rewritten: set[str] = set()
  def _drop(stored: dict) -> None:
    rewritten.clear()
    for name in dropped:
      for section, judged in ( ( StateKey.GIT_WATCH, watches ), ( StateKey.LAST_RUN, last_run ) ):
        records = stored.get(section) or {}
        if name in records and records[name] == judged.get(name):
          del records[name]
        elif name in records:
          rewritten.add(name)
  runtime_state.update(repo_root, _drop)
  return [ name for name in dropped if name not in rewritten ]


def _is_place_wanted(repo_root: Path, name: str, watches: dict[str, dict], registry: dict[str, dict]) -> bool:
  """
  Report whether a registered watch may still take over the place of a removed one.

  Notes:
    - May run git in the checkouts of the registered watches.

  Args:
    repo_root: Repository root the daemon is driving.
    name: Name of the removed routine.
    watches: The recorded places of every watch by routine name.
    registry: Every registered routine entry by its name.

  Returns:
    True when the removed routine has a place and some registered git routine has not started watching, or started
    at or after that place.
  """
  # guard: a routine without a place has nothing a successor could take over
  place = (watches.get(name) or {}).get(StateKey.LAST_SEEN_SHA)
  if not place:
    return False

  # every registered watch is asked in turn whether it could be the successor
  for successor, entry in registry.items():
    # guard: only a git routine takes over a place in a history
    if not isinstance(entry, dict) or entry.get(RoutineKey.TYPE) != _TYPE_GIT:
      continue

    # a watch that has not started yet may still be given the place, and one that started later than it may be too
    record = watches.get(successor) or {}
    if not record.get(StateKey.LAST_SEEN_SHA):
      return True
    started_at = record.get(StateKey.FIRST_SEEN_SHA)
    if started_at and _is_at_or_before(repo_root / entry.get(_REPO_DIR, _OWN_DIR), place, started_at):
      return True
  return False


def _is_at_or_before(work_dir: Path, place: str, started_at: str) -> bool:
  """
  Report whether a commit lies at or before another one in a checkout's history.

  Notes:
    - Runs git in the checkout.

  Args:
    work_dir: The checkout both commits are looked up in.
    place: The commit that should come first.
    started_at: The commit that should come second.

  Returns:
    True when it does, and when git could not answer; False when it does not, or the checkout holds no such commit.
  """
  # a commit the checkout does not hold is no place in its history, so nobody can go on from it
  try:
    known = subprocess.run(
      [ "git", "rev-parse", "--verify", "--quiet", f"{place}^{{commit}}" ],
      cwd = work_dir, check = False, capture_output = True,
    )
    if known.returncode == _GIT_NO:
      return False
    order = subprocess.run(
      [ "git", "merge-base", "--is-ancestor", place, started_at ],
      cwd = work_dir, check = False, capture_output = True,
    )
  # a checkout that cannot be asked gives no ground to drop anything
  except OSError:
    return True
  return known.returncode != _GIT_YES or order.returncode != _GIT_NO
