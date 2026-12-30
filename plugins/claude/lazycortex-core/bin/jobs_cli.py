"""
Job-queue and routine-registry verbs for the `lazycortex-core` CLI.

This module backs `list-jobs`, the JSON listing the `lazy-expert.list-jobs` skill renders,
and `routines-bootstrap`, the install-time call that registers the built-in routines. Each
listed job is stamped with its age in seconds before the listing is printed. The repository
root is the toplevel of the checkout that `--cwd`, else `LAZY_REPO_ROOT`, else the process working directory
sits in (the directory itself outside git); the routines are registered in that toplevel's
`.claude/lazy.settings.json`, where the daemon reads them.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import JobCollectKey, JobMarker, JobStatus  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import job_parallel  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import queue_block  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from expert_runtime import list_jobs  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from routine_types import bootstrap_default_routines  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_repo_root  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# a bundle's age is read off the first of these markers that exists, in this order
_AGE_MARKERS = ( JobMarker.DONE, JobMarker.DEAD, JobMarker.READY )
# age of a bundle carrying none of the age markers
_NO_AGE = -1


def _compute_age_sec(jdir: Path, now: float) -> int:
  """
  Compute a bundle's age from its lifecycle markers.

  Args:
    jdir: Absolute job-bundle directory.
    now: Reference wall-clock time in epoch seconds.

  Returns:
    Whole seconds since the first present marker among `DONE`, `DEAD`, `READY`, or `-1`
    when the bundle carries none of them.
  """

  # the first marker present decides — a finished bundle ages from DONE, a queued one from READY
  for name in _AGE_MARKERS:
    # the first present marker settles the age
    if (marker := jdir / name).exists():
      return int(now - marker.stat().st_mtime)

  # a bundle with no lifecycle marker at all
  return _NO_AGE


def cmd_list_jobs(argv: list[str]) -> int:
  """
  Run the `list-jobs` subcommand: print the queue listing as a JSON array.

  Guarantees:
    - A listed bundle's `age_sec` is measured from the first marker present in the order `DONE`, `DEAD`,
      `READY`; a bundle carrying none of them reports `-1`.
    - A queued job the pump does not serve because of a halt or a dirty tree carries `blocked_by`, the reason; no
      other entry carries it.
    - An entry of a job queued with a `parallel` object carries it as `parallel`, as recorded, an empty object
      included; no other entry carries the key.

  Args:
    argv: Argument vector after the subcommand name (`--expert`, `--status`, `--with-dedup-key`, `--cwd`);
      `--with-dedup-key` adds a `dedup_key` field to every listed entry, carrying the key as written — a string,
      or a list of strings.

  Returns:
    Process exit code: 0 on success.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """

  # Contract:
  # A listed bundle's `age_sec` MUST be measured from the first marker present in the order `DONE`,
  # `DEAD`, `READY`; a bundle carrying none of them MUST report `-1`.

  # Contract:
  # A queued entry MUST carry `blocked_by` when a standing halt or a dirty tree keeps the pump from serving it:
  # the halt's reason, or `uncommitted_changes` with no halt. No other entry carries it.

  # Contract:
  # An entry of a job queued with a `parallel` object MUST carry it as `parallel`, as recorded, an empty object
  # included. No other entry carries the key.

  # the verb's command line: the two listing filters, the dedup-key switch and the repo-root override
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core list-jobs")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--expert", default = None, help = "restrict to one expert")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--status", default = None, help = "restrict to one status value")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--with-dedup-key", action = "store_true", help = "add each bundle's dedup key to its entry")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  args = parser.parse_args(argv)

  # the queue is read once, narrowed by whichever filters were given
  repo = query_repo_root(args.cwd)
  entries = list_jobs(
    repo, expert = args.expert or None, status = args.status or None,
    with_dedup_key = args.with_dedup_key,
  )

  # one clock reading for the whole listing so ages are comparable across entries
  now = time.time()
  for entry in entries:
    jdir = Path(entry[JobCollectKey.PATH])
    entry[JobCollectKey.AGE_SEC] = _compute_age_sec(jdir, now)

    # a job allowed to run beside another one shows what it declared it changes, an empty declaration included
    if (mark := job_parallel.read_mark(jdir)) is not None:
      entry[JobCollectKey.PARALLEL] = mark

  # a queued job that nothing will serve now says why; a job marked as triage is served all the same
  queued = [ entry for entry in entries if entry[JobCollectKey.STATUS] == JobStatus.QUEUED ]
  if queued and (reason := queue_block.query_block_reason(repo)) is not None:
    for entry in queued:
      if not queue_block.is_halt_exempt(Path(entry[JobCollectKey.PATH])):
        entry[JobCollectKey.BLOCKED_BY] = reason

  # the stamped listing is the verb's whole output
  print(json.dumps(entries))
  return 0


def cmd_routines_bootstrap(argv: list[str]) -> int:
  """
  Run the `routines-bootstrap` subcommand: register the built-in routines when absent.

  Args:
    argv: Argument vector after the subcommand name (`--cwd` only).

  Returns:
    Process exit code: 0 on success (prints `registered`, `refreshed` or `unchanged`), 1 when
    the settings file cannot be read or written.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """
  # the verb's command line: the repo-root override alone
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core routines-bootstrap")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  args = parser.parse_args(argv)

  # an unreadable or unwritable settings file is reported as one line, never as a traceback
  try:
    outcome = bootstrap_default_routines(query_repo_root(args.cwd))
  except (OSError, json.JSONDecodeError) as error:
    print(f"error: {error}")
    return 1

  # the one-word outcome the install skill reads
  print(outcome)
  return 0
