"""
Conditions a routine may put on queueing work: how much of its provider's weekly window is spent, and when.
"""
from __future__ import annotations

import math
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import provider_usage  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  FULL_PERCENT, RoutineKey, RunConditionKey, SettingsFile, SettingsKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_env import (  # pylint: disable=import-error
  CLAUDE_PROVIDER, PROVIDER_TIERS, ProviderBilling, ProviderConfigError, ProviderKey, find_provider_name,
  resolve_provider,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  # waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
  from provider_usage import WeekUsage  # pylint: disable=import-error


# The number of days in a weekly window
_WEEK_DAYS = 7
# The number of hours in a weekly window
_WEEK_HOURS = 168
_DAY_SEC = 86400
_HOUR_SEC = 3600
# The range each condition's value may take, both ends included
_RANGES = {
  RunConditionKey.SPENT_BELOW: ( 0, FULL_PERCENT ), RunConditionKey.SPENT_ABOVE: ( 0, FULL_PERCENT ),
  RunConditionKey.DAY_FROM: ( 1, _WEEK_DAYS ), RunConditionKey.DAY_TO: ( 1, _WEEK_DAYS ),
  RunConditionKey.PACE_BELOW: ( 0, math.inf ), RunConditionKey.PACE_ABOVE: ( 0, math.inf ),
  RunConditionKey.HOURS_TO_RESET_BELOW: ( 0, _WEEK_HOURS ), RunConditionKey.HOURS_TO_RESET_ABOVE: ( 0, _WEEK_HOURS ),
}
_DAY_KEYS = ( RunConditionKey.DAY_FROM, RunConditionKey.DAY_TO )


def find_shape_errors(cfg: dict) -> list[str]:
  """
  Find the mistakes in the provider, model and run conditions of a routine that show without reading other settings.

  Args:
    cfg: The routine's settings block.

  Returns:
    One message per mistake, empty when there is none.
  """
  errors: list[str] = []

  # the provider is a name, the model one of the tiers every provider maps
  provider = cfg.get(RoutineKey.PROVIDER)
  if RoutineKey.PROVIDER in cfg and (not isinstance(provider, str) or not provider.strip()):
    errors.append(f"{RoutineKey.PROVIDER} must be a provider name, got {provider!r}")
  if RoutineKey.MODEL in cfg and cfg[RoutineKey.MODEL] not in PROVIDER_TIERS:
    errors.append(f"{RoutineKey.MODEL} must be one of {list(PROVIDER_TIERS)}, got {cfg[RoutineKey.MODEL]!r}")

  # guard: a routine with no conditions always runs
  if RoutineKey.RUN_WHEN not in cfg:
    return errors
  rules = cfg[RoutineKey.RUN_WHEN]

  # guard: an empty list would read as "never" to one reader and as "always" to another
  if not isinstance(rules, list) or not rules:
    return [ *errors, f"{RoutineKey.RUN_WHEN} must be a non-empty list of rules; leave it out to always run" ]

  # every rule is judged on its own, so one message names each mistake
  for index, rule in enumerate(rules):
    errors.extend(_find_rule_errors(f"{RoutineKey.RUN_WHEN}[{index}]", rule))
  return errors


def find_provider_errors(repo: Path, cfg: dict) -> list[str]:
  """
  Find the mistakes of a routine that depend on the provider it runs on.

  Args:
    repo: The checkout whose settings declare the providers.
    cfg: The routine's settings block.

  Returns:
    One message per mistake, empty when there is none.

  Raises:
    ValueError: If a settings file is not a valid JSON object.
    OSError: If a settings file cannot be read.
  """

  # guard: a routine naming neither takes its expert's provider and runs whatever is spent
  if RoutineKey.PROVIDER not in cfg and RoutineKey.RUN_WHEN not in cfg:
    return []
  name = resolve_routine_provider(repo, cfg)

  # guard: the subscription always exists and always has a percent of its own
  if name == CLAUDE_PROVIDER:
    return []
  try:
    provider = resolve_provider(repo, name)
  except ProviderConfigError as error:
    return [ str(error) ]

  # an API has no window that would go to waste
  if RoutineKey.RUN_WHEN in cfg and provider[ProviderKey.BILLING] == ProviderBilling.API:
    return [
      f"{RoutineKey.RUN_WHEN} is not allowed for provider {name!r}: it is paid per token, so there is no "
      "subscription window to use up; remove the conditions or name a subscription provider"
    ]
  return []


def resolve_routine_provider(repo: Path, cfg: dict) -> str:
  """
  Name the provider a routine runs on.

  Args:
    repo: The checkout.
    cfg: The routine's settings block.

  Returns:
    The routine's own provider, else the one of its expert, else `CLAUDE_PROVIDER`.

  Raises:
    ValueError: If the experts have to be read and a settings file is not a valid JSON object.
    OSError: If the experts have to be read and a settings file cannot be read.
  """

  # the expert is looked up only when the routine names one
  experts = load_section(Path(repo) / SettingsFile.REL, SettingsKey.EXPERTS) if cfg.get(RoutineKey.EXPERT) else {}
  expert = experts.get(cfg.get(RoutineKey.EXPERT))
  return find_provider_name(cfg, expert if isinstance(expert, dict) else None)


def may_run(repo: Path, cfg: dict, now: float) -> bool:
  """
  Tell whether a due routine may queue its work now.

  Guarantees:
    - A routine without conditions always runs.
    - A routine with conditions never runs while the spent percent of its provider's week is unknown.

  Notes:
    - Expects a routine whose settings passed `find_shape_errors`.

  Args:
    repo: The checkout.
    cfg: The routine's settings block.
    now: The moment to judge by, in epoch seconds.

  Returns:
    True when the routine has no conditions or one of its rules holds.

  Raises:
    ProviderConfigError: If the provider or its account is undeclared or invalid.
    ValueError: If a settings file is not a valid JSON object.
    OSError: If a settings file or a spend ledger cannot be read.
    KeyError: If a rule names an unknown condition.
  """

  # Contract:
  # A routine without conditions always runs. A routine with conditions NEVER runs while the spent percent of its
  # provider's week is unknown.

  # Domain(runtime.routines):
  # # A routine that runs only while the week allows it
  # A routine may name when the week of its provider has room for it. A rule lists conditions that all have to
  # hold, and one rule that holds is enough. A condition speaks of the spent percent of the week, of the day of
  # the week counted from its reset, of the hours left to the next reset, or of the pace: the spend compared with
  # the part of the week gone by, where one hundred is an even spend. The conditions are asked when the routine is
  # due, so a routine they turn away queues nothing, waits for its next due time, and reports no failure. With the
  # percent unknown the routine does not run, since its whole point is to spend only what is known to be left.
  # Only a subscription can be asked, so the settings of a routine on an API may not carry conditions.

  # guard: no conditions, so the routine always runs
  if RoutineKey.RUN_WHEN not in cfg:
    return True
  week = provider_usage.read_week(repo, resolve_routine_provider(repo, cfg))

  # guard: an unknown percent meets no condition
  if week is None:
    return False
  return any(_holds(rule, week, now) for rule in cfg[RoutineKey.RUN_WHEN])


def _holds(rule: dict, week: WeekUsage, now: float) -> bool:
  """
  Tell whether every condition of one rule holds.

  Args:
    rule: The condition values by condition name.
    week: The running week of the provider.
    now: The moment to judge by, in epoch seconds.

  Returns:
    True when all conditions hold.

  Raises:
    KeyError: If the rule names an unknown condition.
  """

  # where the week stands: its day, the hours left, and the spend against the share of the week gone by
  elapsed = max(0.0, now - week.starts_at)
  hours_left = (week.resets_at - now) / _HOUR_SEC
  day = min(_WEEK_DAYS, int(elapsed // _DAY_SEC) + 1)
  even = elapsed / (week.resets_at - week.starts_at) * FULL_PERCENT
  verdicts = {
    RunConditionKey.SPENT_BELOW: lambda value: week.percent < value,
    RunConditionKey.SPENT_ABOVE: lambda value: week.percent > value,
    RunConditionKey.DAY_FROM: lambda value: day >= value,
    RunConditionKey.DAY_TO: lambda value: day <= value,
    # compared as products, so the first moment of a week divides by nothing
    RunConditionKey.PACE_BELOW: lambda value: week.percent * FULL_PERCENT < value * even,
    RunConditionKey.PACE_ABOVE: lambda value: week.percent * FULL_PERCENT > value * even,
    RunConditionKey.HOURS_TO_RESET_BELOW: lambda value: hours_left < value,
    RunConditionKey.HOURS_TO_RESET_ABOVE: lambda value: hours_left > value,
  }

  # every condition of the rule has to hold
  return all(verdicts[key](value) for key, value in rule.items())


# waiver: `object` is the honest type, the value comes from a settings document as written and is narrowed inside
def _find_rule_errors(path: str, rule: object) -> list[str]:
  """
  Find the mistakes of one rule.

  Args:
    path: Dotted settings path of the rule, used in the messages.
    rule: The rule as the settings document holds it.

  Returns:
    One message per mistake, empty when there is none.
  """

  # guard: a rule with no condition would hold always
  if not isinstance(rule, dict) or not rule:
    return [ f"{path} must be an object with at least one condition of {list(_RANGES)}" ]
  errors = []
  for key, value in rule.items():
    # guard: an unknown condition is a typo that would silently widen the rule
    if key not in _RANGES:
      errors.append(f"{path}: unknown condition {key!r}, allowed conditions are {list(_RANGES)}")
      continue
    low, high = _RANGES[key]
    kinds = int if key in _DAY_KEYS else (int, float)
    if isinstance(value, bool) or not isinstance(value, kinds) or not low <= value <= high or value == math.inf:
      # waiver: message wording, not domain keys
      kind = "a whole number" if key in _DAY_KEYS else "a number"
      bounds = f"from {low} to {high}" if high != math.inf else f"not below {low}"
      errors.append(f"{path}.{key} must be {kind} {bounds}, got {value!r}")

  # a day range that ends before it starts would hold never
  first, last = rule.get(RunConditionKey.DAY_FROM), rule.get(RunConditionKey.DAY_TO)
  if not errors and first is not None and last is not None and first > last:
    errors.append(f"{path}: {RunConditionKey.DAY_FROM} {first} is after {RunConditionKey.DAY_TO} {last}")
  return errors
