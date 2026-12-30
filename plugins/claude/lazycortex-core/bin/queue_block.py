"""
What keeps the expert queue from being served while the daemon itself is up.

A standing halt says so in the runtime state. A working tree that is dirty with no halt says it nowhere, although the
pump holds every ordinary job over it; the pump, `recover halt` and `list-jobs` read that condition here.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from expert_runtime import list_jobs  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from runtime_daemon import check_working_tree  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  HaltKey, HaltReason, JobCollectKey, JobConfigKey, JobFile, JobStatus,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class QueueBlock:
  """
  A queue held back by an unclean working tree while no halt stands.

  Attributes:
    dirty_paths: The dirty lines of the working tree.
    waiting_jobs: The `<expert>/<job id>` names of the queued jobs held back.
  """

  # The dirty lines of the working tree.
  dirty_paths: list[str]
  # The `<expert>/<job id>` names of the queued jobs held back.
  waiting_jobs: list[str]


def is_halt_exempt(jdir: Path) -> bool:
  """
  Report whether one job bundle may still be served while the system is stuck.

  Guarantees:
    - A bundle whose config is missing or unreadable is never exempt.

  Args:
    jdir: Job-bundle directory whose `config.json` is read.

  Returns:
    True when the bundle's config carries `halt_exempt: true`; False otherwise, a missing or
    unreadable config included.
  """

  # Contract:
  # A bundle whose config is missing or unreadable is NEVER exempt.

  # Domain(runtime.daemon-loop):
  # # Halt exemption is stamped by the dispatcher, never inferred from a name
  # Which work may run through trouble is decided once, by whoever queues it: a dispatcher
  # that knows its job is the triage of the stuck condition marks the bundle as it writes it.
  # The pump reads that mark and nothing else — it never reconstructs the answer from the
  # expert's name or from the routine registry, because a resemblance between two registries'
  # naming is a coincidence, not a contract, and a job that loses the race to that coincidence
  # is a job that never runs.

  try:
    cfg = json.loads((jdir / JobFile.CONFIG).read_text(encoding = "utf-8"))
  except (OSError, ValueError):
    return False
  return isinstance(cfg, dict) and bool(cfg.get(JobConfigKey.HALT_EXEMPT, False))


def find_block(repo: Path) -> QueueBlock | None:
  """
  Find queued jobs held back by an unclean working tree that no halt accounts for.

  Args:
    repo: Repository root whose queue and working tree are read.

  Returns:
    The block; None while a halt stands, when the tree is clean, or when no job is held back.
  """

  # Domain(runtime.git-safety):
  # # A queue held without a halt is still reported
  # A halt states by itself that the queue is stopped and why. An unclean working tree with no halt stops ordinary
  # jobs just as surely while recording nothing, so it would pass for an idle queue. It is therefore reported in
  # the daemon's journal, in the recovery status and in the job listing, with the reason. A job is held back when
  # it is queued, not yet taken and not sent to triage the stuck condition. An unclean tree that holds no such job
  # back stops nothing and is not reported as a stopped queue.

  # guard: a standing halt gives its own account of the stop
  if runtime_state.get_halted(repo) is not None or (dirty := check_working_tree(repo)) is None:
    return None

  # only a job that is queued, unclaimed and not marked as triage is held back
  waiting = [
    f"{entry[JobCollectKey.EXPERT]}/{entry[JobCollectKey.JOB_ID]}"
    for entry in list_jobs(repo, status = JobStatus.QUEUED) if not is_halt_exempt(Path(entry[JobCollectKey.PATH]))
  ]
  return QueueBlock(dirty, waiting) if waiting else None


def query_block_reason(repo: Path) -> str | None:
  """
  Return the reason ordinary queued jobs are not being served.

  Args:
    repo: Repository root whose runtime state and working tree are read.

  Returns:
    The halt reason code while a halt stands, `uncommitted_changes` for an unclean tree, None when nothing holds the
    queue.
  """
  # a standing halt is named first, as it was raised first
  if (halt := runtime_state.get_halted(repo)) is not None:
    return halt.get(HaltKey.REASON)
  return None if check_working_tree(repo) is None else HaltReason.UNCOMMITTED_CHANGES
