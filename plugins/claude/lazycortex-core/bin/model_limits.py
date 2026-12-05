"""
Per-session spend limits: validation of the `models` settings block and the pick of one session's limit.
"""
from __future__ import annotations

import math
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import ModelLimitKey, SettingsFile, SettingsKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_env import CLAUDE_PROVIDER, PROVIDER_TIERS  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from seeded_value import check_seeded  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


class ModelLimitsConfigError(ValueError):
  """
  Configuration error for an invalid spend limit or an invalid `models` block.
  """
  pass


def _check_limit(path: str, value: object) -> float:
  """
  Check that one limit value is a positive finite number.

  Args:
    path: Dotted key path of the value, named in the error.
    value: The value read from settings, or one field of an install seed where one is allowed.

  Returns:
    The value as a float.

  Raises:
    ModelLimitsConfigError: If `value` is not a positive finite number; a bool is not a number here.
  """
  # guard: a bool is an int in Python but never a dollar amount
  if isinstance(value, bool) or not isinstance(value, ( int, float )) or not math.isfinite(value) or value <= 0:
    raise ModelLimitsConfigError(f"{path}: expected a positive number of dollars, got {value!r}")

  # the checked number, uniformly typed
  return float(value)


def _check_block(path: str, block: object, allowed: tuple[str, ...]) -> dict:
  """
  Check that one settings block is a dict whose keys are all allowed or underscore-prefixed.

  Args:
    path: Dotted key path of the block, named in the error.
    block: The value read from settings.
    allowed: The keys the block may carry besides underscore-prefixed ones.

  Returns:
    The block.

  Raises:
    ModelLimitsConfigError: If `block` is not a dict or carries a key outside `allowed`.
  """
  # guard: a block is always an object
  if not isinstance(block, dict):
    raise ModelLimitsConfigError(f"{path}: expected an object, got {block!r}")

  # an unknown key is a typo that would silently leave a session without its limit
  unknown = [ key for key in block if not str(key).startswith("_") and key not in allowed ]
  if unknown:
    raise ModelLimitsConfigError(f"{path}: unknown key {unknown[0]!r}, allowed keys are {list(allowed)}")

  # the block passed
  return block


def _check_tiers(path: str, tiers: object) -> None:
  """
  Check one provider's `tiers` block.

  Args:
    path: Dotted key path of the block, named in the error.
    tiers: The value read from settings.

  Raises:
    ModelLimitsConfigError: If a tier is outside `PROVIDER_TIERS` or a tier block is malformed.
  """
  # every key of the block is a tier alias
  checked = _check_block(path, tiers, PROVIDER_TIERS)

  # every tier block carries at most one limit
  for tier, block in checked.items():
    # guard: underscore keys are not tiers
    if str(tier).startswith("_"):
      continue
    tier_path = f"{path}.{tier}"
    tier_block = _check_block(tier_path, block, ( ModelLimitKey.MAX_BUDGET_USD, ))
    if ModelLimitKey.MAX_BUDGET_USD in tier_block:
      _check_limit(f"{tier_path}.{ModelLimitKey.MAX_BUDGET_USD}", tier_block[ModelLimitKey.MAX_BUDGET_USD])


def _check_providers(path: str, providers: object, declared: dict) -> None:
  """
  Check the `models.providers` block.

  Args:
    path: Dotted key path of the block, named in the error.
    providers: The value read from settings.
    declared: The `providers` settings section, whose keys are the provider names that may be limited.

  Raises:
    ModelLimitsConfigError: If a name is neither `CLAUDE_PROVIDER` nor declared, or a provider block is malformed.
  """
  # guard: the block is an object of provider names
  if not isinstance(providers, dict):
    raise ModelLimitsConfigError(f"{path}: expected an object, got {providers!r}")

  # every named provider exists and carries a well-formed block
  for name, block in providers.items():
    # guard: underscore keys are not providers
    if str(name).startswith("_"):
      continue

    # the reserved name needs no record; any other name must be a declared provider
    if name != CLAUDE_PROVIDER and name not in declared:
      raise ModelLimitsConfigError(f"{path}.{name}: provider {name!r} is not declared in the `providers` section")
    name_path = f"{path}.{name}"
    provider_block = _check_block(name_path, block, ( ModelLimitKey.MAX_BUDGET_USD, ModelLimitKey.TIERS ))
    if ModelLimitKey.MAX_BUDGET_USD in provider_block:
      _check_limit(f"{name_path}.{ModelLimitKey.MAX_BUDGET_USD}", provider_block[ModelLimitKey.MAX_BUDGET_USD])
    if ModelLimitKey.TIERS in provider_block:
      _check_tiers(f"{name_path}.{ModelLimitKey.TIERS}", provider_block[ModelLimitKey.TIERS])


def _load_models(repo: Path) -> dict:
  """
  Load the `models` section.

  Args:
    repo: Repository root.

  Returns:
    The effective section, empty when absent.
  """
  # the daemon sections live in the checkout toplevel's settings
  return load_section(Path(repo) / SettingsFile.REL, SettingsKey.MODELS)


def validate(repo: Path, *, expert: str | None = None) -> None:
  """
  Validate the `models` settings block and, when an expert is named, that expert's own limit.

  Guarantees:
    - A limit that is not a positive number (a boolean is not a number), an unknown key, an unknown tier, or a
      limited provider other than `claude` that is missing from `providers` is always rejected with
      `ModelLimitsConfigError` identifying the offending key path.
    - Keys that start with an underscore are ignored.
    - The base limit and an expert's own limit may be an install seed and are then checked by the value it
      carries under the same key path and by its `seeded_from` under `<path>.seeded_from`; any other object there,
      and a seed at a provider or tier level, is rejected as not a positive number.

  Notes:
    - Reads the settings file of `repo` and writes nothing.
    - The provider names that may be limited are the ones declared in the `providers` section of the local settings
      overlay; providers listed in the tracked settings file do not count.

  Args:
    repo: Repository root whose settings hold the block.
    expert: Expert key whose `max_budget_usd` is checked as well; `None` checks the block only.

  Raises:
    ModelLimitsConfigError: If any limit is not a positive number, a block is not an object, a key is unknown, a
      tier is outside `PROVIDER_TIERS`, or a limited provider other than `CLAUDE_PROVIDER` is missing from
      `providers`.
  """

  # Contract:
  # A limit that is not a positive number (a boolean is not a number), an unknown key, an unknown tier, or a
  # limited provider other than `claude` that is missing from `providers` MUST be rejected with
  # `ModelLimitsConfigError` identifying the offending key path.

  # Contract:
  # Keys that start with an underscore are ignored and never rejected.

  # Contract:
  # The base limit and an expert's own limit MAY be an install seed, an object with exactly the keys `value` and
  # `seeded_from`, and are then checked by `value` under the same key path and by `seeded_from` under
  # `<path>.seeded_from`; any other object there, and a seed at a provider or tier level, MUST be rejected as not a
  # positive number.

  models = _load_models(repo)
  declared = load_section(Path(repo) / SettingsFile.REL, SettingsKey.PROVIDERS)

  # the block's own keys: the base limit, bare or seeded, and the per-provider limits, always bare
  _check_block(SettingsKey.MODELS, models, ( ModelLimitKey.MAX_BUDGET_USD, ModelLimitKey.PROVIDERS ))
  if ModelLimitKey.MAX_BUDGET_USD in models:
    base_path = f"{SettingsKey.MODELS}.{ModelLimitKey.MAX_BUDGET_USD}"
    check_seeded(base_path, models[ModelLimitKey.MAX_BUDGET_USD], _check_limit)
  if ModelLimitKey.PROVIDERS in models:
    _check_providers(f"{SettingsKey.MODELS}.{ModelLimitKey.PROVIDERS}", models[ModelLimitKey.PROVIDERS], declared)

  # guard: no expert named, nothing more to check
  if expert is None:
    return

  # the expert's own limit, bare or seeded
  entry = load_section(Path(repo) / SettingsFile.REL, SettingsKey.EXPERTS).get(expert)
  if isinstance(entry, dict) and ModelLimitKey.MAX_BUDGET_USD in entry:
    limit_path = f"{SettingsKey.EXPERTS}.{expert}.{ModelLimitKey.MAX_BUDGET_USD}"
    check_seeded(limit_path, entry[ModelLimitKey.MAX_BUDGET_USD], _check_limit)


def resolve_max_budget_usd(repo: Path, *, expert: str, provider: str | None, model: str | None) -> float | None:
  """
  Pick the spend limit of one session.

  Guarantees:
    - The first level that names a number wins, in this order: the expert's own `max_budget_usd`, the provider's
      tier limit (only when `model` is a tier alias), the provider's limit (`claude` when no provider is given),
      the base `models.max_budget_usd`.
    - When no level names a number the result is `None`.
    - A seeded base or expert limit counts as the value the seed carries, never as the default it was seeded from.
    - A malformed `models` block or expert limit never yields a number; it raises `ModelLimitsConfigError` under the
      same conditions as `validate`.

  Notes:
    - Reads the settings file of `repo` and writes nothing.

  Args:
    repo: Repository root whose settings hold the limits.
    expert: Expert key of the session.
    provider: Provider name the session runs on; `None` means the Claude subscription.
    model: Model the session runs on; only a tier alias selects the tier level.

  Returns:
    The limit in dollars, or `None` when no level names one.

  Raises:
    ModelLimitsConfigError: Under the same conditions as `validate`.
  """

  # Contract:
  # The first level that names a number wins, in this order: the expert's own `max_budget_usd`, then the
  # provider's tier limit (considered only when `model` is a tier alias), then the provider's limit (the Claude
  # subscription's `claude` when no provider is given), then the base `models.max_budget_usd`.

  # Contract:
  # When no level names a number the result MUST be `None`.

  # Contract:
  # A seeded base or expert limit MUST count as the value the seed carries, never as the default it was seeded from.

  # Contract:
  # A malformed `models` block or expert limit MUST NEVER yield a number; it raises `ModelLimitsConfigError`
  # under the same conditions as `validate`.

  # Domain(runtime.providers):
  # # Spend limit pick order
  # One number caps the spend of one session, in dollars as Claude Code estimates them; the tokens of a third-party
  # provider are counted at Claude prices, so the figure is an estimate, not a bill.
  # The most specific level that names a number wins: first the expert's own limit, then the provider's limit for
  # the session's tier, then the provider's limit, then the base limit.
  # The tier level applies only when the model is one of the four tier aliases; a full model name skips it.
  # The provider level belongs to the Claude subscription when the expert names no provider.
  # When no level names a number, the session has no limit.

  # a malformed block never yields a number
  validate(repo, expert = expert)

  # level 1: the expert's own key
  entry = load_section(Path(repo) / SettingsFile.REL, SettingsKey.EXPERTS).get(expert)
  if isinstance(entry, dict) and ModelLimitKey.MAX_BUDGET_USD in entry:
    return check_seeded(f"{SettingsKey.EXPERTS}.{expert}.{ModelLimitKey.MAX_BUDGET_USD}",
                        entry[ModelLimitKey.MAX_BUDGET_USD], _check_limit)

  # levels 2-4 read the `models` block; the provider block is the Claude subscription's when none is named
  models = _load_models(repo)
  block = models.get(ModelLimitKey.PROVIDERS, {}).get(provider or CLAUDE_PROVIDER, {})

  # level 2: the provider's tier, only for a tier alias
  if model in PROVIDER_TIERS:
    tier_block = block.get(ModelLimitKey.TIERS, {}).get(model, {})
    if ModelLimitKey.MAX_BUDGET_USD in tier_block:
      return float(tier_block[ModelLimitKey.MAX_BUDGET_USD])

  # level 3: the provider's number
  if ModelLimitKey.MAX_BUDGET_USD in block:
    return float(block[ModelLimitKey.MAX_BUDGET_USD])

  # level 4: the base number, or no limit
  base = models.get(ModelLimitKey.MAX_BUDGET_USD)
  base_path = f"{SettingsKey.MODELS}.{ModelLimitKey.MAX_BUDGET_USD}"
  return None if base is None else check_seeded(base_path, base, _check_limit)
