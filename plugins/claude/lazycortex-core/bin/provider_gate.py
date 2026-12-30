"""
Which queued jobs may start now, judged by the provider each of them runs on.
"""
from __future__ import annotations

import json
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import provider_usage  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  JOBS_BASE, JobConfigKey, JobFile, JobMarker, SettingsFile, SettingsKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_env import (  # pylint: disable=import-error
  CLAUDE_PROVIDER, ProviderConfigError, ProviderKey, bind_routine, find_provider_name,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# ----------------------------------------------------------------------------------------
class ProviderGate:
  """
  The verdict of one pass over the queue on every provider its jobs run on.
  """

  def __init__(self, repo: Path):
    """
    Prepare the verdicts of one pass over the queue of a checkout.

    The experts and routines are judged as the settings name them at this moment.

    Args:
      repo: The checkout whose jobs are judged.

    Raises:
      ValueError: If a settings file is not a valid JSON object.
      OSError: If a settings file cannot be read.
    """
    settings = Path(repo) / SettingsFile.REL
    # the checkout whose jobs are judged
    self._repo = Path(repo)
    # the experts and routines as the settings name them now
    self._experts = load_section(settings, SettingsKey.EXPERTS)
    self._routines = load_section(settings, SettingsKey.ROUTINES)
    # the verdict of each provider asked about so far, None for one that may start jobs
    # opt: one verdict per provider holds for a whole pass; a pass starts at most one session, so nothing is spent
    # between two of its questions
    self._verdicts: dict[str, float | None] = {}
    # why nobody can tell whether a provider may spend more, by the name of each such provider asked about
    self._faults: dict[str, str] = {}

  @property
  def held(self) -> dict[str, float]:
    """
    The time each held provider asked about so far lets go, by provider name.
    """
    return { name: until for name, until in self._verdicts.items() if until is not None }

  @property
  def faults(self) -> dict[str, str]:
    """
    Why nobody can tell whether a provider may spend more, by the name of each such provider asked about
    """
    return dict(self._faults)

  def may_start(self, expert: str, jdir: Path) -> bool:
    """
    Tell whether a queued job may start now.

    Guarantees:
      - A held provider holds only its own jobs.
      - A provider nobody can judge, over a boundary, an accounts file or a ledger that cannot be used, holds its own
        jobs alone and is named in `faults`.
      - A job whose provider cannot be told or does not validate may start, so that it fails with the cause instead
        of waiting unseen.

    Notes:
      - The verdict on a provider is taken once and kept for the life of the gate.

    Args:
      expert: The expert the job is queued for.
      jdir: The job's directory.

    Returns:
      True when the job's provider holds nothing or cannot be told; False when it is held or cannot be judged.
    """

    # Contract:
    # A held provider holds only its own jobs. A job whose provider cannot be told or does not validate may start,
    # so that it fails with the cause instead of waiting unseen. A provider nobody can judge, over a boundary, an
    # accounts file or a ledger that cannot be used, holds its own jobs alone and is named in `faults`.

    # Domain(runtime.providers):
    # # A held provider's job is passed over
    # Every waiting job runs on one provider, and before it starts the runtime asks whether that provider may
    # spend more: its week or shorter window is below the boundary the project set for it, it has not closed the
    # window itself, and it has not refused or failed a moment ago. A job whose provider may not is passed over,
    # and the next job in the queue whose provider may takes its turn. When nobody's provider may, the whole queue
    # waits for the first of them.
    # When what a provider may spend cannot be found out, its jobs wait too, because a job started blind could run
    # past the limit; the jobs of every other provider go on, and the fault is reported.

    name = self._find_provider(expert, jdir)

    # guard: nobody can tell whose job it is, so nobody's stop may hold it
    if name is None:
      return True

    # guard: the provider was asked about before and could not be judged
    if name in self._faults:
      return False
    if name not in self._verdicts:
      # a provider the settings do not describe holds nothing here: its job is claimed and fails with the cause
      try:
        self._verdicts[name] = provider_usage.find_resume(self._repo, name)
      except ProviderConfigError:
        self._verdicts[name] = None
      except (ValueError, TypeError, OverflowError, OSError) as error:
        self._faults[name] = str(error)
        return False
    return self._verdicts[name] is None

  def _find_provider(self, expert: str, jdir: Path) -> str | None:
    """
    Name the provider a queued job runs on.

    Args:
      expert: The expert the job is queued for.
      jdir: The job's directory.

    Returns:
      The provider's name, `CLAUDE_PROVIDER` when the settings and the job's record name none; `None` when it cannot
      be told.
    """

    # an unreadable record leaves the expert's own settings to speak
    try:
      config = json.loads((jdir / JobFile.CONFIG).read_text(encoding = "utf-8"))
    except (OSError, ValueError):
      config = None
    config = config if isinstance(config, dict) else None
    entry = self._experts.get(expert)

    # guard: an expert the settings no longer list runs on what was recorded at dispatch, a resolved provider block
    if not isinstance(entry, dict):
      # guard: the job's record cannot be read either
      if config is None:
        return None
      recorded = config.get(JobConfigKey.PROVIDER)
      return str(recorded.get(ProviderKey.NAME)) if isinstance(recorded, dict) else CLAUDE_PROVIDER
    found = find_provider_name(bind_routine(self._routines, entry, (config or {}).get(JobConfigKey.DISPATCHED_BY)))
    return found if isinstance(found, str) else None


def is_queue_held(repo: Path) -> bool:
  """
  Tell whether every ready job of a checkout waits for its provider.

  Guarantees:
    - An empty queue is not held.
    - A queue that waits because a provider cannot be judged raises instead.

  Args:
    repo: The checkout.

  Returns:
    True when there are ready jobs and none of them may start.

  Raises:
    ValueError: If a settings file is not a valid JSON object, or no ready job may start and some provider cannot
      be judged; the message names the faults.
    OSError: If the settings or the queue cannot be read.
  """

  # Contract:
  # An empty queue is not held. A queue that waits because a provider cannot be judged raises instead.

  gate = ProviderGate(repo)
  ready = [ gate.may_start(jdir.parent.name, jdir) for jdir in _list_ready(Path(repo)) ]

  # guard: some job may start, so the queue moves
  if not ready or any(ready):
    return False

  # guard: a provider nobody could judge is a fault to say aloud, not a wait
  if gate.faults:
    raise ValueError("; ".join(f"provider {name}: {fault}" for name, fault in gate.faults.items()))
  return True


def _list_ready(repo: Path) -> list[Path]:
  """
  Find the jobs of a checkout that are ready and not finished.

  Args:
    repo: The checkout.

  Returns:
    The job directories, empty when nothing was ever queued; an expert folder that cannot be listed is left out.

  Raises:
    OSError: If the queue's root or a job marker cannot be examined.
  """
  root = repo / JOBS_BASE

  # guard: nothing was ever queued
  if not root.is_dir():
    return []
  found: list[Path] = []
  for folder in root.iterdir():
    # an expert folder that cannot be listed is named by the pump in its own tick
    try:
      bundles = list(folder.iterdir()) if folder.is_dir() else []
    except OSError:
      continue
    found.extend(
      jdir for jdir in bundles
      if (jdir / JobMarker.READY).exists() and not any(
        (jdir / marker).exists() for marker in (JobMarker.DONE, JobMarker.DEAD, JobMarker.CANCELLED))
    )
  return found
