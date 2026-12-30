from __future__ import annotations

# standard library imports (block 4)
import json

# local project imports (block 6)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
# pylint: disable-next=import-error
from expert_runtime import close_job_incident, compose_expert_config, resolve_expert_entry
# waiver: ReferenceError is reference_resolver's domain exception, not the builtin
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from reference_resolver import ReferenceError  # pylint: disable=import-error,redefined-builtin
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  IncidentActor, IncidentKey, IncidentKind, IncidentPhase, IncidentResolution, IncidentSeverity, JobArtifact,
  JobConfigKey, JobFile, SettingsFile, SettingsKey,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable
  from pathlib import Path


# The cause of the incident a job gets while it waits for the agent of its expert.
CAUSE_AGENT_UNAVAILABLE = "agent_unavailable"
# What a job's own dispatch decided, which the expert's current settings never replace
_PER_JOB_KEYS = (
  JobConfigKey.CAN_COMMIT_IN_REPO, JobConfigKey.HALT_EXEMPT, JobConfigKey.ALLOW_NO_COMMIT, JobConfigKey.PARALLEL,
  JobConfigKey.ROUTINE, JobConfigKey.DISPATCHED_BY, JobConfigKey.PLUGIN_VERSIONS,
)


# ----------------------------------------------------------------------------------------
class JobHeldError(Exception):
  """
  Signal that a queued job has no agent to run on yet and stays in the queue.
  """


# ----------------------------------------------------------------------------------------
class _HoldKey:
  """
  Keys of the record a held job carries in its bundle.

  Attributes:
    JOB: Key of the job the hold was reported for.
    REASON: Key of the reason the job cannot run yet.
  """

  # the job the hold was reported for, as `<expert>/<job_id>`; a bundle moved to another expert is reported anew
  JOB = "job"
  # why the job cannot run yet
  REASON = "reason"


def settle_agent(
    repo: Path, expert: str, jdir: Path, cfg: dict, *, find_agent: Callable[[str], Path],
) -> tuple[dict, Path | None]:
  """
  Return the configuration and the agent file a queued job runs on, or hold the job while there is no such file.

  Guarantees:
    - `JobHeldError` leaves the job queued and unclaimed, with no attempt spent; a job whose expert the settings list
      without an agent is never held.
    - The incident of a held job is recorded once per job name and reason, and is closed when the job is let go.
    - A job that never waited and whose recorded agent resolves runs on its configuration as recorded.
    - A configuration taken from the current settings keeps the decisions the job's own dispatch recorded.

  Notes:
    - Rewrites the job's `config.json` when the configuration is taken from the expert's current settings.
    - Records an open incident for a held job, once per job name and reason, and closes it once the job is let go.
    - Writes the record of a hold into the job's bundle and removes it when the hold ends.

  Args:
    repo: Repository root whose settings and agent files are read.
    expert: Name of the expert the job is queued for.
    jdir: The job's bundle directory.
    cfg: The job's parsed `config.json`.
    find_agent: Resolves an agent reference to its file, raising `ReferenceError` when there is none.

  Returns:
    The configuration and the agent file. The configuration is that of the current settings of the expert and of the
    routine that queued the job, with the job's own decisions kept, when the job's record does not serve and the
    settings list the expert with an agent; else it is `cfg`. When the settings list the expert and name no agent for
    it in that case, the file is None and the configuration's agent is None.

  Raises:
    JobHeldError: When neither the job's record nor the current settings lead to an agent file.
    ProviderConfigError: When the current settings choose an undeclared or invalid provider for the job.
    ModelLimitsConfigError: When the expert's spend limit in the current settings is malformed.
    SessionTimeoutConfigError: When the expert's time limit in the current settings is malformed.
    ValueError: When the current settings give the expert a commit identity outside the bot domain, or a malformed
      `commit_after_run`, or when a settings file is not a valid JSON object.
    OSError: When the job's configuration or hold record cannot be written.
  """

  # Contract:
  # `JobHeldError` means the job waits and has not failed: the caller MUST leave it queued and unclaimed, spend no
  # attempt on it and record nothing against it. A job whose expert the settings list without an agent is NEVER held.

  # Contract:
  # The open incident of a held job is recorded once per job name and reason, and is closed when the job is let go.

  # Contract:
  # A job that never waited and whose recorded agent resolves MUST run on its configuration as recorded, whether or
  # not the settings still list its expert.

  # Contract:
  # A configuration taken from the expert's current settings MUST keep every decision the job's own dispatch
  # recorded: the commit permission, the halt exemption, the commitless allowance, the `parallel` object, the
  # scheduled routine and the plugin versions of a reflect job.

  # Domain(runtime.job-execution):
  # # A job waits for the agent of its expert
  # A job may be queued for an expert whose name the settings do not know yet, or whose agent file is not there:
  # a rename reaches the settings, the queue and the installed plugin at different moments, and work asked for in
  # between is still wanted. Such a job is not failed. It stays queued without spending an attempt, lets the jobs
  # behind it run, and starts by itself once an agent is found. Until then one open incident names it, so a
  # mistyped agent name is seen by the operator; the same reason is not reported again on every look at the queue.
  # A job that waited, or whose recorded agent is gone, runs on the settings its expert has now, because the record
  # made when it was queued describes an expert that no longer exists in that form. What was decided for this one
  # job when it was queued stays as it was.

  held = _read_hold(jdir)
  recorded = cfg.get(JobConfigKey.AGENT)

  # the record made at dispatch is enough when it leads to an agent
  if held is None and recorded:
    try:
      return cfg, find_agent(recorded)
    except ReferenceError:
      pass

  # the settings as they stand now decide; an expert they do not list has only the recorded agent
  entry = resolve_expert_entry(repo, expert)
  is_listed = expert in load_section(repo / SettingsFile.REL, SettingsKey.EXPERTS)
  agent = entry.get(JobConfigKey.AGENT) if is_listed else recorded

  # guard: a listed expert without an agent is a broken entry and not a missing one, so the job may not wait for it
  if is_listed and not agent:
    _release(repo, expert, jdir, held)
    return { **cfg, JobConfigKey.AGENT: None }, None
  try:
    if not agent:
      raise ReferenceError(f"expert {expert!r} is not in the settings")
    agent_path = find_agent(agent)
  except ReferenceError as error:
    _hold(repo, expert, jdir, held = held, reason = str(error))
    raise JobHeldError(str(error)) from error

  # the job takes the expert's settings of now and keeps what its own dispatch decided
  if is_listed:
    kept = { key: cfg[key] for key in _PER_JOB_KEYS if key in cfg }
    fresh = compose_expert_config(repo, expert, entry, dispatched_by = cfg.get(JobConfigKey.DISPATCHED_BY))
    cfg = { **fresh, **kept }
    runtime_state.atomic_write_text(jdir / JobFile.CONFIG, json.dumps(cfg, indent = 2))
  _release(repo, expert, jdir, held)
  return cfg, agent_path


def _read_hold(jdir: Path) -> dict | None:
  """
  Read the record of a job's current hold.

  Args:
    jdir: The job's bundle directory.

  Returns:
    The record, empty when it cannot be read; None when the job is not held.
  """
  path = jdir / JobArtifact.HOLD

  # guard: no record means the job was never held, or was let go
  if not path.exists():
    return None
  try:
    held = json.loads(path.read_text(encoding = "utf-8"))
  # a damaged record still says the job is held; it is reported and written anew
  except ( OSError, ValueError ):
    return {}
  return held if isinstance(held, dict) else {}


def _hold(repo: Path, expert: str, jdir: Path, *, held: dict | None, reason: str) -> None:
  """
  Report a job that has to wait, once per job name and reason.

  Notes:
    - Appends an opening event to the error journal and writes the hold record into the job's bundle.

  Args:
    repo: Repository root whose error ledger receives the incident.
    expert: Name of the expert the job is queued for.
    jdir: The job's bundle directory.
    held: The record of the hold so far, or None.
    reason: Why the job cannot run yet.
  """
  record = { _HoldKey.JOB: f"{expert}/{jdir.name}", _HoldKey.REASON: reason }

  # guard: the same wait of the same job is already in the ledger
  if held == record:
    return
  error_ledger.record(repo, {
    IncidentKey.INCIDENT: f"job:{expert}/{jdir.name}", IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.JOB_ERROR, IncidentKey.CAUSE: CAUSE_AGENT_UNAVAILABLE,
    IncidentKey.SEVERITY: IncidentSeverity.ERROR, IncidentKey.ACTOR: IncidentActor.PUMP,
    IncidentKey.EXPERT: expert, IncidentKey.JOB_ID: jdir.name,
    IncidentKey.DETAIL: f"the job waits in the queue until its expert has an agent: {reason}",
  })
  runtime_state.atomic_write_text(jdir / JobArtifact.HOLD, json.dumps(record, indent = 2))


def _release(repo: Path, expert: str, jdir: Path, held: dict | None) -> None:
  """
  End a job's hold and close the incident that reported it.

  Notes:
    - Removes the hold record from the job's bundle.

  Args:
    repo: Repository root whose error ledger holds the incident.
    expert: Name of the expert the job is queued for.
    jdir: The job's bundle directory.
    held: The record of the hold, or None when the job is not held.
  """
  # guard: a job that was not held has nothing to end
  if held is None:
    return
  close_job_incident(repo, expert, jdir.name, IncidentResolution.AUTO_RECOVERED)
  (jdir / JobArtifact.HOLD).unlink(missing_ok = True)
