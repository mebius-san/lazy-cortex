from __future__ import annotations

# standard library imports (block 4)
import os

# local project imports (block 6)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from install_cli import compute_repo_id  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  JOBS_BASE, EnvVar, IncidentActor, IncidentKey, IncidentResolution, IncidentState, SettingsFile, SettingsKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_env import CLAUDE_PROVIDER, ProviderBilling, ProviderKey  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Container
  from pathlib import Path


# Incident-key prefixes followed by the name of a routine, and possibly by one of its items after a further colon
_ROUTINE_PREFIXES = ( "inbox-quarantine:", "inbox-folder:", "routine-timeout:" )
# Incident-key prefixes followed by the name of an expert
_EXPERT_PREFIXES = ( "unpinned:", "expert-timeout:" )
# Incident-key prefixes followed by the name of an expert whose queue folder could not be listed
_QUEUE_PREFIXES = ( "queue:", "job:" )
# Incident-key prefixes followed by the checkout's directory name, and possibly by a cause or an item after a slash
_CHECKOUT_PREFIXES = (
  "daemon:", "daemon-registry:", "pump:", "claude-launch:", "worktree:sweep/", "worktree:sweep-locked/",
  "rate-limit-flags:",
)
# Incident-key prefix of a held provider, and of one whose spent percent could not be read, each followed by the
# checkout's directory name and the provider
_HOLD_PREFIX = "provider-hold:"
_USAGE_PREFIX = "provider-usage:"
# Incident-key prefix of a failed step of the pump, and the place of the provider in the key when it names one
_PUMP_PREFIX = "pump:"
_PROVIDER_PART = 2
# Incident-key prefix of a halt, followed by the checkout's directory name
_HALT_PREFIX = "halt:"
# Incident-key prefix of a failed supervisor reload, followed by the checkout's unit id
_UNIT_PREFIX = "daemon-unit:"
# The separators that end a name inside a key
_ITEM_SEP = ":"
_PATH_SEP = "/"


def build_source_env(source: str | None, run: str | None) -> dict[str, str]:
  """
  Build the environment overlay that tells `error-record` which repeated work it is called from.

  Guarantees:
    - Both variables are always present, and empty for a process that serves no scheduled routine.

  Args:
    source: Name of the scheduled routine whose run the process serves; None for any other process.
    run: Identifier of that run.

  Returns:
    Both variables by name, their values empty when there is no such routine, so that a process never passes on a
    value it inherited.
  """

  # Contract:
  # Both variables MUST always be present, and empty for a process that serves no scheduled routine, so that laying
  # them over an inherited environment never hands `error-record` another routine's name or run.

  return { EnvVar.INCIDENT_SOURCE: source or "", EnvVar.INCIDENT_RUN: (run or "") if source else "" }


def close_unrepeated(repo: Path, source: str, run: str) -> int:
  """
  Close the incidents an earlier run of a scheduled routine reported and its latest clean run did not.

  Guarantees:
    - Valid only for a run that succeeded.
    - Closes only incidents of `source` reported by another run; one without a source counts only when `error-record`
      recorded it under a key that starts with the routine's whole name and a colon.

  Notes:
    - Appends one closing event to the error journal per incident closed.

  Args:
    repo: Repository root whose error ledger is read.
    source: Name of the routine whose run succeeded.
    run: Identifier of that run.

  Returns:
    The number of incidents closed.
  """

  # Contract:
  # This MUST be called only for a run that succeeded: a run that failed or did not end proves nothing about what it
  # did not report.

  # Contract:
  # Only incidents of `source` that another run reported are closed, and one this run reported NEVER is. An incident
  # that names no source counts as the routine's only when `error-record` recorded it and its key starts with the
  # routine's whole name followed by a colon.

  # Domain(runtime.incidents):
  # # A reported failure ends with the next clean run
  # A failure that work reports about itself carries no sign of its end: whoever reported it is long gone when the
  # cause is. A scheduled routine goes over the same ground on every run, so it reports the failure again for as
  # long as it lasts. A run that succeeded and did not report it therefore shows that it is over, and the incident
  # closes. An incident named after the routine that was reported before runs were recorded is closed the same way.
  # Work that handles one item per run proves nothing about the items of its earlier runs, so its reports close
  # only with their subject or by an explicit word.

  closed = 0
  for row in _read_waiting(repo):
    key = str(row.get(IncidentKey.INCIDENT) or "")

    # a report that names no source belongs to the routine whose name opens its key
    recorded = row.get(IncidentKey.SOURCE)
    is_own = recorded == source if recorded else (
      row.get(IncidentKey.ACTOR) == IncidentActor.PLUGIN_CLI and key.startswith(f"{source}{_ITEM_SEP}")
    )

    # guard: another writer's incident, or one this very run reported
    if not is_own or (recorded and row.get(IncidentKey.RUN) == run):
      continue
    error_ledger.resolve(
      repo, key, resolution = IncidentResolution.NOT_REPEATED, kind = row.get(IncidentKey.KIND),
      actor = IncidentActor.DAEMON, routine = source,
    )
    closed += 1
  return closed


def close_gone_subjects(repo: Path, routines: Container[str], experts: Container[str]) -> int:
  """
  Close the waiting incidents whose named subject is gone, or can be read again.

  Guarantees:
    - An incident of a routine or expert that the arguments do not name is closed as `unregistered`.
    - A provider's incident is closed as `gone` once the settings no longer list the provider or the checkout goes by
      another name, and an unread usage also once the provider is no longer a subscription.
    - An incident whose key names nothing this pass can judge is left alone, and so is a halt's while a halt stands.

  Notes:
    - Appends one closing event to the error journal per incident closed.

  Args:
    repo: Repository root whose error ledger is read.
    routines: Names of every routine the settings register, the broken entries included.
    experts: Names of every expert the settings list.

  Returns:
    The number of incidents closed.

  Raises:
    ValueError: If a provider's incident waits and a settings file is not valid JSON or not a JSON object.
    OSError: If a provider's incident waits and a settings file cannot be read.
  """

  # Contract:
  # `routines` MUST name every registered routine, broken entries included, and `experts` every listed expert: an
  # incident of a name that is absent is closed as `unregistered`.

  # Contract:
  # An incident whose key names nothing this pass can judge MUST be left as it stands, and so is the incident of a
  # halt while a halt stands.

  # Domain(runtime.incidents):
  # # An incident ends with the thing it names
  # An incident closes when the step that failed succeeds. When the thing it names is gone, that step never runs
  # again and nothing else would look at the incident. So an incident of a routine or an expert that left the
  # settings closes, and so does one of a provider the settings no longer list and one of a queue folder that is
  # gone or can be listed again. A checkout that was renamed writes its incidents under its new name, so those under
  # any other name close too. A standing halt is the exception: it is reported once, so its incident keeps the old
  # name until the halt is lifted.

  # both spellings of a checkout reached through a link are its own
  names = { repo.name, repo.resolve().name }
  unit_ids = { compute_repo_id(repo), compute_repo_id(repo.resolve()) }
  is_halted = runtime_state.get_halted(repo) is not None

  # every waiting incident is judged by the thing its key names
  closed = 0
  for row in _read_waiting(repo):
    key = str(row.get(IncidentKey.INCIDENT) or "")
    resolution = None
    if (routine := _read_name(key, _ROUTINE_PREFIXES, _ITEM_SEP)) is not None:
      resolution = None if routine in routines else IncidentResolution.UNREGISTERED
    elif (expert := _read_name(key, _EXPERT_PREFIXES, None)) is not None:
      resolution = None if expert in experts else IncidentResolution.UNREGISTERED
    elif (queue := _read_name(key, _QUEUE_PREFIXES, None)) is not None and _PATH_SEP not in queue:
      resolution = _judge_queue(repo / JOBS_BASE / queue)
    elif (checkout := _read_name(key, _CHECKOUT_PREFIXES, _PATH_SEP)) is not None:
      resolution = None if checkout in names else IncidentResolution.GONE

      # a pump step kept per provider names it after the cause, and ends with the provider
      provider = key.split(_PATH_SEP, _PROVIDER_PART)[_PROVIDER_PART:]
      if resolution is None and key.startswith(_PUMP_PREFIX) and provider:
        resolution = _judge_provider(repo, f"{checkout}{_PATH_SEP}{provider[0]}", names, is_usage = False)
    elif (held := _read_name(key, ( _HOLD_PREFIX, _USAGE_PREFIX ), None)) is not None:
      resolution = _judge_provider(repo, held, names, is_usage = key.startswith(_USAGE_PREFIX))
    elif (halted := _read_name(key, ( _HALT_PREFIX, ), None)) is not None:
      resolution = None if is_halted or halted in names else IncidentResolution.GONE
    elif (unit := _read_name(key, ( _UNIT_PREFIX, ), None)) is not None:
      resolution = None if unit in unit_ids else IncidentResolution.GONE

    # guard: the thing is still there, or the key names nothing this pass can judge
    if resolution is None:
      continue
    error_ledger.resolve(
      repo, key, resolution = resolution, kind = row.get(IncidentKey.KIND), actor = IncidentActor.DAEMON,
    )
    closed += 1
  return closed


def _read_waiting(repo: Path) -> list[dict]:
  """
  Read every incident that waits to be closed, for the runtime or for an operator.

  Args:
    repo: Repository root whose error ledger is read.

  Returns:
    One row per incident.
  """
  return [
    row for row in error_ledger.read_incidents(repo)
    if row.get(IncidentKey.STATE) in ( IncidentState.OPEN, IncidentState.NEEDS_OPERATOR )
  ]


def _read_name(key: str, prefixes: tuple[str, ...], separator: str | None) -> str | None:
  """
  Read the name an incident key carries after one of its known prefixes.

  Args:
    key: The incident key.
    prefixes: The prefixes such a name follows.
    separator: What ends the name inside the key; None when the name runs to the key's end.

  Returns:
    The name; None when the key starts with none of the prefixes.
  """
  prefix = next((candidate for candidate in prefixes if key.startswith(candidate)), None)

  # guard: the key names a thing of another sort
  if prefix is None:
    return None
  name = key[len(prefix):]
  return name if separator is None else name.partition(separator)[0]


def _judge_provider(repo: Path, name: str, checkouts: set[str], *, is_usage: bool) -> str | None:
  """
  Judge whether the incident of a checkout's provider still names something that is there.

  Args:
    repo: Repository root whose settings are read.
    name: The part of the incident key naming the checkout and the provider.
    checkouts: The names the checkout goes by.
    is_usage: True for an incident of an unread usage, False for one of a held provider.

  Returns:
    The `gone` resolution when the incident has nothing left to speak of, else None.

  Raises:
    ValueError: If a settings file is not valid JSON or not a JSON object.
    OSError: If a settings file cannot be read.
  """
  checkout, _, provider = name.partition(_PATH_SEP)
  section = load_section(repo / SettingsFile.REL, SettingsKey.PROVIDERS)
  entry = section.get(provider)

  # guard: the checkout goes by another name now, or the settings no longer list the provider
  if checkout not in checkouts or (provider != CLAUDE_PROVIDER and not isinstance(entry, dict)):
    return IncidentResolution.GONE

  # only a subscription is asked how much of it is spent, so a provider turned into an API has no such question
  is_asked = isinstance(entry, dict) and entry.get(ProviderKey.BILLING) == ProviderBilling.SUBSCRIPTION
  return IncidentResolution.GONE if is_usage and not is_asked else None


def _judge_queue(folder: Path) -> str | None:
  """
  Return the resolution an incident about an unlistable queue folder closes with.

  Args:
    folder: The expert's queue folder.

  Returns:
    The resolution; None while the folder still cannot be listed.
  """
  try:
    os.listdir(folder)
  except FileNotFoundError:
    return IncidentResolution.GONE
  except OSError:
    return None
  return IncidentResolution.AUTO_RECOVERED
