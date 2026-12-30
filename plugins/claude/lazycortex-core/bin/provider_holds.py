"""
Stops of one provider after it refused requests or its servers failed, kept in the checkout's own runtime state.
"""
from __future__ import annotations

import sys
import time
from datetime import UTC, datetime

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  IncidentActor, IncidentKey, IncidentKind, IncidentPhase, IncidentResolution, IncidentSeverity, StateKey,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# How long a provider that refused requests is left alone
REFUSAL_SEC = 1800
# How long the first outage in a row holds the provider, and every repeated one
OUTAGE_FIRST_SEC = 300
OUTAGE_REPEAT_SEC = 1800
# The incident of a held provider, by checkout and provider
_INCIDENT = "provider-hold:{}/{}"
# How a refusal is told to the operator
_REFUSED_TEXT = "refused requests (429)"
# The incident cause of a provider that refused requests, and of one that was not reachable
CAUSE_REFUSED = "provider_refused"
CAUSE_OUTAGE = "provider_outage"


# ----------------------------------------------------------------------------------------
class HoldKey:
  """
  Keys of one provider's entry in the `provider_holds` block of `state.json`.

  Attributes:
    UNTIL: The epoch-second time the provider is tried again.
    CAUSE: Why the provider is held.
    STREAK: How many outages held the provider in a row since its last clean run.
  """

  # The epoch-second time the provider is tried again.
  UNTIL = "until"
  # Why the provider is held.
  CAUSE = "cause"
  # How many outages held the provider in a row since its last clean run.
  STREAK = "streak"


def hold_refused(repo: Path, provider: str, *, expert: str, job_id: str) -> float:
  """
  Hold a provider that refused requests.

  Guarantees:
    - Only the named provider is held; the jobs of every other provider keep starting.

  Notes:
    - Writes the checkout's runtime state, reports to stderr and records an incident.

  Args:
    repo: The checkout whose jobs are held.
    provider: The provider's name.
    expert: The expert whose job met the refusal.
    job_id: The job that met the refusal.

  Returns:
    The epoch-second time the provider is tried again.

  Raises:
    OSError: If the runtime state cannot be read or written.
  """

  # Contract:
  # Only the named provider is held; the jobs of every other provider keep starting.

  # Domain(runtime.providers):
  # # A stop belongs to one provider
  # A provider that refuses requests, or whose servers are down, fails every job sent to it alike, and says
  # nothing about the other providers. Its jobs wait, and the jobs of the others go on. A refusal holds the
  # provider for half an hour. The first outage in a row holds it for five minutes and a repeated one for half an
  # hour, so a short blip costs little and a long outage is not probed every few minutes. The stop ends by itself
  # when its term passes, and the first session that ends cleanly on the provider forgets the outages before it.
  # The operator can end every stop at once.

  # a refusal says nothing about the servers, so the outage streak stays as it was
  streak = _read_streak(repo, provider)
  return _hold(repo, provider, REFUSAL_SEC, streak, cause = CAUSE_REFUSED, detail = _REFUSED_TEXT,
               expert = expert, job_id = job_id)


def hold_outage(repo: Path, provider: str, *, detail: str, expert: str, job_id: str) -> float:
  """
  Hold a provider whose servers failed, for longer when the failure repeats.

  Notes:
    - Writes the checkout's runtime state, reports to stderr and records an incident.

  Args:
    repo: The checkout whose jobs are held.
    provider: The provider's name.
    detail: What failed, told to the operator.
    expert: The expert whose job met the failure.
    job_id: The job that met the failure.

  Returns:
    The epoch-second time the provider is tried again.

  Raises:
    OSError: If the runtime state cannot be read or written.
  """

  # the first outage in a row is taken for a blip, a repeated one for a long one
  streak = _read_streak(repo, provider) + 1
  term = OUTAGE_FIRST_SEC if streak == 1 else OUTAGE_REPEAT_SEC
  return _hold(repo, provider, term, streak, cause = CAUSE_OUTAGE, detail = f"transient outage ({detail})",
               expert = expert, job_id = job_id)


def find_until(repo: Path, provider: str, now: float) -> float | None:
  """
  Find when a held provider is tried again.

  Args:
    repo: The checkout.
    provider: The provider's name.
    now: The moment to judge by, in epoch seconds.

  Returns:
    The epoch-second time the hold ends, or `None` when the provider is not held.

  Raises:
    OSError: If the runtime state cannot be read.
  """
  until = _to_seconds(_read_holds(repo).get(provider), HoldKey.UNTIL)
  return until if until > now else None


def settle(repo: Path, provider: str) -> None:
  """
  Forget a provider's stop and its outages after a clean run.

  Notes:
    - Writes the runtime state and closes the open incident; does nothing for a provider with no record.

  Args:
    repo: The checkout.
    provider: The provider's name.

  Raises:
    OSError: If the runtime state cannot be read or written.
  """

  # guard: the provider never failed since its last clean run, so nothing is written
  if provider not in _read_holds(repo):
    return

  # a clean run ends the stop and its streak, and closes the incident both opened
  runtime_state.update(repo, lambda state: _drop(state, provider))
  error_ledger.resolve_if_open(
    repo, _INCIDENT.format(repo.name, provider), resolution = IncidentResolution.AUTO_RECOVERED,
    kind = IncidentKind.DAEMON_ERROR, actor = IncidentActor.PUMP,
  )


def release_all(repo: Path) -> None:
  """
  End every running hold at once, on the operator's word.

  Notes:
    - Writes the runtime state; the incidents stay open until a clean run.

  Args:
    repo: The checkout.

  Raises:
    OSError: If the runtime state cannot be read or written.
  """

  # the operator's word lets every provider be tried at once; the incidents close with the first clean run
  now = time.time()

  def _lift(state: dict) -> None:
    # a term already over needs no change
    holds = state.get(StateKey.PROVIDER_HOLDS)
    for entry in holds.values() if isinstance(holds, dict) else ():
      if _to_seconds(entry, HoldKey.UNTIL) > now:
        entry[HoldKey.UNTIL] = now

  # one state write covers every provider
  if _read_holds(repo):
    runtime_state.update(repo, _lift)


def _hold(repo: Path, provider: str, term: float, streak: int, *, cause: str, detail: str, expert: str,
          job_id: str) -> float:
  """
  Store a provider's hold and announce it.

  Args:
    repo: The checkout.
    provider: The provider's name.
    term: How long the hold lasts, in seconds.
    streak: The count of outages in a row to store.
    cause: The incident cause.
    detail: What happened, told to the operator.
    expert: The expert whose job met the failure.
    job_id: The job that met the failure.

  Returns:
    The epoch-second time the hold ends.

  Raises:
    OSError: If the runtime state cannot be read or written.
  """
  until = time.time() + term
  entry = { HoldKey.UNTIL: until, HoldKey.CAUSE: cause, HoldKey.STREAK: streak }

  def _store(state: dict) -> None:
    # a block of any other shape is replaced, since it holds nobody
    if not isinstance(state.get(StateKey.PROVIDER_HOLDS), dict):
      state[StateKey.PROVIDER_HOLDS] = {}
    state[StateKey.PROVIDER_HOLDS][provider] = entry

  # the stop is written first, then announced: it lifts by itself, but the operator must see why
  runtime_state.update(repo, _store)
  reopens = datetime.fromtimestamp(until, tz = UTC).strftime("%Y-%m-%d %H:%M UTC")
  text = f"provider {provider} {detail}; next try at {reopens}"
  sys.stderr.write(f"PROVIDER HELD: expert {expert} job {job_id} — {text}\n")
  error_ledger.record(repo, {
    IncidentKey.INCIDENT: _INCIDENT.format(repo.name, provider), IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.DAEMON_ERROR, IncidentKey.CAUSE: cause,
    IncidentKey.SEVERITY: IncidentSeverity.WARN, IncidentKey.ACTOR: IncidentActor.PUMP,
    IncidentKey.EXPERT: expert, IncidentKey.JOB_ID: job_id, IncidentKey.DETAIL: text,
  })
  return until


def _drop(state: dict, provider: str) -> None:
  """
  Remove a provider's hold from a loaded state.

  Args:
    state: The runtime state, changed in place.
    provider: The provider's name.
  """

  # the block goes with its last provider
  holds = state.get(StateKey.PROVIDER_HOLDS) or {}
  holds.pop(provider, None)
  if not holds:
    state.pop(StateKey.PROVIDER_HOLDS, None)


def _read_holds(repo: Path) -> dict:
  """
  Read the stored holds by provider name.

  Args:
    repo: The checkout.

  Returns:
    The stored entries, empty when there are none or the block is not an object.

  Raises:
    OSError: If the runtime state cannot be read.
  """

  # a block of any other shape holds nobody
  holds = runtime_state.load(repo).get(StateKey.PROVIDER_HOLDS)
  return holds if isinstance(holds, dict) else {}


def _read_streak(repo: Path, provider: str) -> int:
  """
  Read how many outages in a row are recorded for a provider.

  Args:
    repo: The checkout.
    provider: The provider's name.

  Returns:
    The count, 0 when none is recorded.

  Raises:
    OSError: If the runtime state cannot be read.
  """
  return int(_to_seconds(_read_holds(repo).get(provider), HoldKey.STREAK))


# waiver: `object` is the honest type, the value comes from a state file and is narrowed inside
def _to_seconds(entry: object, key: str) -> float:
  """
  Read a number from a stored entry.

  Args:
    entry: The entry as the state file holds it.
    key: The field to read.

  Returns:
    The number, or 0 when the entry holds none.
  """

  # anything but a number counts as none
  value = entry.get(key) if isinstance(entry, dict) else None
  return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0
