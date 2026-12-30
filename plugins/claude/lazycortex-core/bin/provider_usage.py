"""
How much of its budget each provider has spent, and whether a project's jobs of that provider have to wait.

One question for every kind of provider: the Claude subscription by its shared readings, a ChatGPT subscription by the
readings taken from `codex`, an API by the money the runtime counted itself.
"""
from __future__ import annotations

from typing import NamedTuple

import time
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import codex_usage  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import provider_holds  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import rate_limit_flag  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import spend_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  FULL_PERCENT, AccountKey, DaemonKey, IncidentActor, IncidentKey, IncidentKind, IncidentPhase, IncidentResolution,
  IncidentSeverity, RateLimitRecordKey, SettingsFile, SettingsKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_accounts import WEEK_SEC, compute_week, resolve_account  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_env import (  # pylint: disable=import-error
  CLAUDE_PROVIDER, ProviderBilling, ProviderConfigError, ProviderKey, resolve_provider, validate_entry,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The window every weekly budget is measured in
WEEK_WINDOW = "seven_day"
# The incident of a usage question that failed, by checkout and provider
_INCIDENT = "provider-usage:{}/{}"
# The incident cause of a usage question that failed
_CAUSE = "provider_usage_unknown"


# ----------------------------------------------------------------------------------------
class WeekUsage(NamedTuple):
  """
  What is known about a provider's running week.

  Attributes:
    percent: The spent percent of the week.
    starts_at: The epoch-second time the week began.
    resets_at: The epoch-second time the week resets.
  """

  # The spent percent of the week.
  percent: float
  # The epoch-second time the week began.
  starts_at: float
  # The epoch-second time the week resets.
  resets_at: float


# ----------------------------------------------------------------------------------------
class UsageRow(NamedTuple):
  """
  What the metrics show about one provider of a checkout.

  Attributes:
    provider: The provider's name.
    spent: The spent percent of each window that has not reset, by window name.
    stopped: Whether the provider's jobs wait now.
  """

  # The provider's name.
  provider: str
  # The spent percent of each window that has not reset, by window name.
  spent: dict[str, float]
  # Whether the provider's jobs wait now.
  stopped: bool


def list_providers(repo: Path) -> list[str]:
  """
  Name the providers of a checkout.

  Args:
    repo: The checkout.

  Returns:
    `CLAUDE_PROVIDER` first, then the declared providers in name order.

  Raises:
    ValueError: If a settings file is not a valid JSON object.
    OSError: If a settings file cannot be read.
  """

  # the subscription needs no entry, every other provider is one the checkout declares
  section = load_section(Path(repo) / SettingsFile.REL, SettingsKey.PROVIDERS)
  return [ CLAUDE_PROVIDER, *sorted(str(name) for name in section if not str(name).startswith("_")) ]


def read_windows(repo: Path, name: str) -> list[dict]:
  """
  Read what is known of the spend windows of a provider.

  Notes:
    - An unreadable shared reading is left out and recorded in the checkout's error ledger.

  Args:
    repo: The checkout.
    name: The provider's name.

  Returns:
    One record per known reading or stop; empty when nothing is known or the provider has no weekly limit.

  Raises:
    ProviderConfigError: If the provider or its account is undeclared or invalid.
    ValueError: If a settings file is not a valid JSON object, or the provider names an account and the accounts
      of the machine cannot be loaded.
    OSError: If a settings file or a spend ledger cannot be read.
  """

  # the subscription is measured by its own sessions, under the account this process spends under
  if name == CLAUDE_PROVIDER:
    return rate_limit_flag.read_account_records(rate_limit_flag.read_account_identity(), repo = repo)
  provider = resolve_provider(repo, name)
  if provider[ProviderKey.BILLING] == ProviderBilling.SUBSCRIPTION:
    return rate_limit_flag.read_account_records(
      codex_usage.resolve_identity(provider[ProviderKey.CODEX_HOME]), repo = repo)

  # guard: an API with no account, or an account with no limit, has no percent to speak of
  account = resolve_account(provider)
  if account is None or account[AccountKey.WEEKLY_LIMIT_USD] is None:
    return []

  # the money counted so far this week, shaped like any other reading
  start, end = compute_week(account[AccountKey.WEEK_RESETS_AT], time.time())
  spent, last = spend_ledger.read_spent(provider[ProviderKey.ACCOUNT], account, start, end)
  return [ {
    RateLimitRecordKey.WINDOW: WEEK_WINDOW, RateLimitRecordKey.RESETS_AT: end,
    RateLimitRecordKey.UTILIZATION: spent / account[AccountKey.WEEKLY_LIMIT_USD],
    RateLimitRecordKey.MEASURED_AT: last if last is not None else start,
    RateLimitRecordKey.ACCOUNT: provider[ProviderKey.ACCOUNT],
  } ]


def find_resume(repo: Path, name: str) -> float | None:
  """
  Find when the jobs of a provider may start again.

  Guarantees:
    - An unknown spent percent holds nobody: with no live reading, and with an API that has no weekly limit, only a
      refusal, an outage or a stop by the provider itself holds the jobs.
    - An undeclared or invalid provider or account raises `ProviderConfigError`, never a verdict.

  Args:
    repo: The checkout.
    name: The provider's name.

  Returns:
    The latest epoch-second time at which something that holds the jobs ends, or `None` when nothing holds them.

  Raises:
    ProviderConfigError: If the provider or its account is undeclared or invalid.
    ValueError: If a settings file is not a valid JSON object, the boundary set for the provider is invalid, or the
      provider names an account and the accounts of the machine cannot be loaded.
    OSError: If the settings, the runtime state or a spend ledger cannot be read.
  """

  # Contract:
  # An unknown spent percent holds nobody: with no live reading, and with an API that has no weekly limit, only a
  # refusal, an outage or a stop by the provider itself holds the jobs.
  # An undeclared or invalid provider or account raises `ProviderConfigError`, never a verdict.

  # a refusal or an outage holds by itself; a window holds by the project's own boundary
  until = provider_holds.find_until(repo, name, time.time())
  raised = rate_limit_flag.judge_records(repo, name, read_windows(repo, name))
  return max([ *([ until ] if until is not None else []),
               *( float(record[RateLimitRecordKey.RESETS_AT]) for record in raised ) ], default = None)


def read_week(repo: Path, name: str) -> WeekUsage | None:
  """
  Read the running week of a provider.

  Guarantees:
    - An unknown spent percent, one measured in a week that has since reset included, is `None`, never zero.

  Args:
    repo: The checkout.
    name: The provider's name.

  Returns:
    The spent percent and the bounds of the week, or `None` when the percent is unknown.

  Raises:
    ProviderConfigError: If the provider or its account is undeclared or invalid.
    ValueError: If a settings file is not a valid JSON object, or the provider names an account and the accounts
      of the machine cannot be loaded.
    OSError: If a settings file or a spend ledger cannot be read.
  """

  # Contract:
  # An unknown spent percent, one measured in a week that has since reset included, is `None`, never zero.

  now = time.time()
  # a stop newer than the reading of its window comes after it, so the last record that names a share is the freshest
  for record in reversed(read_windows(repo, name)):
    share = record.get(RateLimitRecordKey.UTILIZATION)
    resets = float(record[RateLimitRecordKey.RESETS_AT])

    # guard: another window, one measured without a share, or one that has reset since says nothing about this week
    if record.get(RateLimitRecordKey.WINDOW) != WEEK_WINDOW or share is None or resets <= now:
      continue
    return WeekUsage(percent = float(share) * FULL_PERCENT, starts_at = resets - WEEK_SEC, resets_at = resets)
  return None


def read_spent_percents(repo: Path, name: str) -> dict[str, float]:
  """
  Read the spent percent of each window of a provider that has not reset.

  Args:
    repo: The checkout.
    name: The provider's name.

  Returns:
    The percent by window name; a window with an unknown percent is left out.

  Raises:
    ProviderConfigError: If the provider or its account is undeclared or invalid.
    ValueError: If a settings file is not a valid JSON object, or the provider names an account and the accounts
      of the machine cannot be loaded.
    OSError: If a settings file or a spend ledger cannot be read.
  """

  # a window that has reset, or one measured without a share, has no percent to show
  now = time.time()
  return {
    str(record[RateLimitRecordKey.WINDOW]): float(record[RateLimitRecordKey.UTILIZATION]) * FULL_PERCENT
    for record in read_windows(repo, name)
    if record.get(RateLimitRecordKey.UTILIZATION) is not None and float(record[RateLimitRecordKey.RESETS_AT]) > now
  }


def read_rows(repo: Path) -> list[UsageRow]:
  """
  Report the spend and the hold of every provider of a checkout.

  Args:
    repo: The checkout.

  Returns:
    One row per provider in the order of `list_providers`; a provider that does not validate is left out, and one
    nobody can judge is a stopped row with no percent.

  Raises:
    ValueError: If a settings file is not a valid JSON object.
    OSError: If a settings file cannot be read.
  """
  rows: list[UsageRow] = []
  for name in list_providers(repo):
    # a provider that does not validate has nothing to show; its jobs report the cause
    try:
      rows.append(UsageRow(provider = name, spent = read_spent_percents(repo, name),
                           stopped = find_resume(repo, name) is not None))
    except ProviderConfigError:
      continue

    # a provider nobody can judge starts nothing, and its percent is unknown
    except (ValueError, TypeError, OverflowError, OSError):
      rows.append(UsageRow(provider = name, spent = {}, stopped = True))
  return rows


def release(repo: Path) -> None:
  """
  Lift the holds of every provider on the operator's word.

  Notes:
    - Writes the checkout's runtime state.

  Args:
    repo: The checkout.

  Raises:
    OSError: If the runtime state cannot be read or written.
  """

  # the operator's word covers both kinds of stop: the spent windows and the refusals and outages
  rate_limit_flag.release(repo)
  provider_holds.release_all(repo)


def refresh(repo: Path) -> None:
  """
  Renew the readings of every subscription provider a checkout declares.

  A question that goes unanswered is recorded as an incident and leaves the last reading standing. An entry that does
  not validate is passed over.

  Notes:
    - Runs an external program for each login whose turn has come, and blocks while it answers.
    - The program receives none of the token variables the checkout's settings name.
    - Opens or closes an incident in the checkout's error ledger; an open one is closed once the login has answered
      here or another checkout has left a fresh reading.

  Args:
    repo: The checkout.

  Raises:
    ValueError: If a settings file is not a valid JSON object.
    OSError: If a settings file cannot be read.
  """
  settings = Path(repo) / SettingsFile.REL
  section = load_section(settings, SettingsKey.PROVIDERS)

  # the name of every token variable the runtime knows, the asked provider's own included
  named = [ load_section(settings, SettingsKey.DAEMON).get(DaemonKey.TOKEN_ENV) ]
  named.extend(entry.get(ProviderKey.TOKEN_ENV) for entry in section.values() if isinstance(entry, dict))
  secrets = tuple({ var for var in named if isinstance(var, str) and var })

  # each subscription is asked in its turn
  for name, entry in section.items():
    # guard: underscore keys are not providers
    if str(name).startswith("_"):
      continue

    # an entry that does not validate is reported where it is used, not on every pass
    try:
      provider = validate_entry(name, entry)
    except ProviderConfigError:
      continue

    # guard: only a subscription of another provider has to be asked
    if provider[ProviderKey.BILLING] != ProviderBilling.SUBSCRIPTION:
      continue
    try:
      asked = codex_usage.refresh(provider[ProviderKey.CODEX_HOME], secret_vars = secrets)

    # an unanswered question leaves the last reading standing and never stops the daemon
    except (codex_usage.CodexUsageError, OSError, RuntimeError) as error:
      _report_unknown(repo, name, str(error))
      continue

    # the login is asked once for the whole machine, so another checkout's answer ends this one's failure as well
    if asked or _has_fresh_reading(repo, name):
      error_ledger.resolve_if_open(
        Path(repo), _INCIDENT.format(Path(repo).name, name), resolution = IncidentResolution.AUTO_RECOVERED,
        kind = IncidentKind.DAEMON_ERROR, actor = IncidentActor.DAEMON,
      )


def _has_fresh_reading(repo: Path, name: str) -> bool:
  """
  Tell whether a provider has a reading younger than the pause between two questions.

  Args:
    repo: The checkout.
    name: The provider's name.

  Returns:
    True when such a reading is known; False otherwise, readings that cannot be read included.
  """
  # a reading younger than the pause between two questions was taken after the question that failed last
  try:
    return any(
      0 <= time.time() - float(record.get(RateLimitRecordKey.MEASURED_AT) or 0) < codex_usage.POLL_SEC
      for record in read_windows(repo, name)
    )
  except (ValueError, OSError):
    return False


def _report_unknown(repo: Path, name: str, detail: str) -> None:
  """
  Record that the usage of a provider could not be read.

  Args:
    repo: The checkout.
    name: The provider's name.
    detail: Why the question failed.
  """

  # one incident per checkout and provider, however many questions fail
  error_ledger.record(Path(repo), {
    IncidentKey.INCIDENT: _INCIDENT.format(Path(repo).name, name), IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.DAEMON_ERROR, IncidentKey.CAUSE: _CAUSE,
    IncidentKey.SEVERITY: IncidentSeverity.WARN, IncidentKey.ACTOR: IncidentActor.DAEMON,
    IncidentKey.DETAIL: f"usage of provider {name} could not be read: {detail}",
  })
