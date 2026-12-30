"""
Accounts of API providers: the weekly dollar limit, the week's reset and the model prices of each, recorded once per
machine and shared by every project that spends under the account.
"""
from __future__ import annotations

import math
import re
from datetime import datetime
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import AccountKey, SettingsFile, SettingsKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_tracked_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_env import PROVIDER_TIERS, ProviderConfigError, ProviderKey  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# How many tokens a price is quoted for
_PRICE_TOKENS = 1_000_000
# How much of a refused value an error message shows, in characters
_SHOWN_CHARS = 60
# The length of an account's week in seconds
WEEK_SEC = 7 * 86400

# The names an account may carry: an account names a file, so it is one plain path segment
_ACCOUNT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# The keys an account block may carry besides underscore-prefixed ones
_ACCOUNT_KEYS = ( AccountKey.WEEKLY_LIMIT_USD, AccountKey.WEEK_RESETS_AT, AccountKey.PRICES )


# waiver: `object` is the honest type, the value comes from a settings document as written and is narrowed inside
def is_account_name(name: object) -> bool:
  """
  Tell whether a value can name an account.

  Args:
    name: The value as the settings document holds it.

  Returns:
    True for a text that is one plain path segment of letters, digits, `.`, `_` and `-`, starting with a letter or
    a digit.
  """

  # a name that is not one plain path segment could point outside the ledger directory
  return isinstance(name, str) and _ACCOUNT_NAME.fullmatch(name) is not None


# waiver: `object` is the honest type, the value comes from a settings document as written and is narrowed inside
def validate_account(name: str, entry: object) -> dict:
  """
  Validate one account block and resolve it.

  Args:
    name: The account's name.
    entry: The account block as the settings document holds it.

  Returns:
    The weekly limit in dollars or `None`, the reset moment in epoch seconds or `None`, and the prices by model name,
    empty when the account names none.

  Raises:
    ProviderConfigError: If the name is not a usable account name, the block is not an object or carries an unknown
      key, the limit is not a number above 0, the reset is not an ISO 8601 time with an offset, a price block is
      malformed, or a limit comes without a reset.
  """

  # the dotted path every message names
  path = f"{SettingsKey.PROVIDER_ACCOUNTS}.{name}"

  # guard: an account names a file of its own, so its name is one plain path segment
  if not is_account_name(name):
    raise ProviderConfigError(f"{path}: an account name is letters, digits, `.`, `_` and `-`")

  # guard: an account the machine never declared has no limit and no prices to judge by
  if not isinstance(entry, dict):
    raise ProviderConfigError(f"{path}: the account is not declared in ~/{SettingsFile.REL}")

  # guard: an unknown key is a typo that would silently leave the account without its limit
  unknown = [ key for key in entry if not str(key).startswith("_") and key not in _ACCOUNT_KEYS ]
  if unknown:
    raise ProviderConfigError(f"{path}: unknown key {unknown[0]!r}, allowed keys are {list(_ACCOUNT_KEYS)}")

  # each part is checked on its own, then the limit's needs across them
  limit = entry.get(AccountKey.WEEKLY_LIMIT_USD)
  if limit is not None:
    limit = _check_number(f"{path}.{AccountKey.WEEKLY_LIMIT_USD}", limit)

    # guard: a limit of nothing would divide the spend by zero
    if limit <= 0:
      raise ProviderConfigError(f"{path}.{AccountKey.WEEKLY_LIMIT_USD}: expected more than 0")
  resets_at = _check_reset(f"{path}.{AccountKey.WEEK_RESETS_AT}", entry.get(AccountKey.WEEK_RESETS_AT))
  prices = _check_prices(f"{path}.{AccountKey.PRICES}", entry.get(AccountKey.PRICES))

  # guard: a limit is measured over a week, so the week's reset has to be known
  if limit is not None and resets_at is None:
    raise ProviderConfigError(f"{path}: {AccountKey.WEEKLY_LIMIT_USD} needs {AccountKey.WEEK_RESETS_AT}")

  # the resolved account, its reset as epoch seconds
  return {
    AccountKey.WEEKLY_LIMIT_USD: limit, AccountKey.WEEK_RESETS_AT: resets_at, AccountKey.PRICES: prices,
  }


def load_accounts() -> dict:
  """
  Load the accounts declared for this machine.

  Only the settings file in the home directory is read, so every project of the machine sees the same accounts.

  Notes:
    - Reads the file on every call.

  Returns:
    The account blocks by name, not yet validated, with underscore-prefixed names left out.

  Raises:
    ValueError: If the file cannot be read or the accounts section is not an object.
  """

  # Domain(runtime.providers):
  # # One budget for every project of an account
  # Several projects may spend the money of one account through one key. The weekly limit, the reset and the
  # prices belong to the account and are recorded once per machine, outside every project, so the projects cannot
  # disagree about them. A project only names the account its provider spends under. The spend is one sum over all
  # the projects of the machine; what another machine spends under the same account is not seen.

  # Decision: the accounts are read from the machine-wide file alone, never merged with a project's — one record per
  # machine is what keeps the limit of an account from differing between the projects that share it

  # Decision: a file nobody can read is no error of the account, so it is not raised as one — an account that is
  # wrong fails its job for good, while an unreadable file must leave the jobs of every account waiting

  # the failure names the file, since the caller only asked about an account
  try:
    section = load_tracked_section(Path.home() / SettingsFile.REL, SettingsKey.PROVIDER_ACCOUNTS)
  except (OSError, ValueError, RuntimeError) as error:
    raise ValueError(f"~/{SettingsFile.REL} cannot be read: {error}") from error

  # guard: a section of any other shape holds no account by name
  if not isinstance(section, dict):
    raise ValueError(f"~/{SettingsFile.REL}: {SettingsKey.PROVIDER_ACCOUNTS} must be an object")

  # the accounts alone, underscore keys left out
  return { name: entry for name, entry in section.items() if not str(name).startswith("_") }


def resolve_account(provider: dict) -> dict | None:
  """
  Resolve the account a provider spends under.

  Args:
    provider: Resolved provider configuration block.

  Returns:
    The validated account, or `None` when the provider names none.

  Raises:
    ProviderConfigError: If the named account is undeclared or invalid, or it has a weekly limit and no price for
      one of the provider's models.
    ValueError: If the provider names an account and the settings file of the machine cannot be read or its
      accounts section is not an object.
  """
  name = provider.get(ProviderKey.ACCOUNT)

  # guard: a provider with no account is neither counted nor limited
  if not name:
    return None
  account = validate_account(name, load_accounts().get(name))

  # a limit is only as good as the prices behind it: a model without one would spend unseen
  models = provider[ProviderKey.MODELS]
  missing = sorted({ models[tier] for tier in PROVIDER_TIERS } - account[AccountKey.PRICES].keys())

  # guard: some model of a limited account has no price
  if account[AccountKey.WEEKLY_LIMIT_USD] is not None and missing:
    raise ProviderConfigError(
      f"{SettingsKey.PROVIDER_ACCOUNTS}.{name}.{AccountKey.PRICES}: no price for {missing} "
      f"of provider {provider[ProviderKey.NAME]!r}"
    )
  return account


def compute_week(resets_at: float, now: float) -> tuple[float, float]:
  """
  Find the week of an account that holds a given moment.

  Args:
    resets_at: Any one reset moment of the account, in epoch seconds.
    now: The moment to place, in epoch seconds.

  Returns:
    The start and the end of the week in epoch seconds; the start belongs to the week and the end does not.
  """

  # Domain(runtime.providers):
  # # The week of an account
  # An account names one moment its budget resets, and every other reset lies a whole number of weeks of seven
  # days before or after it. The week starts at the reset itself and ends just before the next one.

  # weeks tile from the recorded reset both ways, so the one holding `now` is a whole number of weeks away
  start = resets_at + math.floor((now - resets_at) / WEEK_SEC) * WEEK_SEC
  return start, start + WEEK_SEC


def compute_cost(tokens: dict, price: dict) -> float:
  """
  Compute the dollar cost of a set of tokens.

  Args:
    tokens: Token counts by price key; a missing kind counts as none.
    price: Dollars per million tokens by price key, with every price key present.

  Returns:
    The cost in dollars.

  Raises:
    KeyError: If `price` lacks one of the price keys.
  """

  # every kind of token has its own price per million
  return sum(tokens.get(key, 0) * price[key] for key in AccountKey.PRICE_KEYS) / _PRICE_TOKENS


# waiver: `object` is the honest type, the value comes from a settings document as written and is narrowed inside
def _check_number(path: str, value: object) -> float:
  """
  Check that a setting is an amount of dollars.

  Args:
    path: Dotted settings path, used in the error message.
    value: The value as the settings document holds it.

  Returns:
    The value as a float.

  Raises:
    ProviderConfigError: If the value is not a finite number of 0 or more.
  """

  # an integer may be longer than any amount can be
  try:
    number = float(value) if isinstance(value, (int, float)) else math.nan
  except OverflowError:
    number = math.nan

  # guard: a bool is an int in Python but never an amount, and no amount is negative
  if isinstance(value, bool) or not math.isfinite(number) or number < 0:
    raise ProviderConfigError(f"{path}: expected a number of dollars, got {str(value)[:_SHOWN_CHARS]}")
  return number


# waiver: `object` is the honest type, the value comes from a settings document as written and is narrowed inside
def _check_reset(path: str, value: object) -> float | None:
  """
  Check the reset moment of an account.

  Args:
    path: Dotted settings path, used in the error message.
    value: The value as the settings document holds it.

  Returns:
    The moment in epoch seconds, or `None` when the value is absent.

  Raises:
    ProviderConfigError: If the value is not an ISO 8601 text that names an offset.
  """

  # guard: an account without a limit needs no week
  if value is None:
    return None

  # guard: only a text can carry a time with its offset
  if not isinstance(value, str):
    raise ProviderConfigError(f"{path}: expected an ISO 8601 time with an offset, got {value!r}")
  try:
    moment = datetime.fromisoformat(value)
  except ValueError as error:
    raise ProviderConfigError(f"{path}: expected an ISO 8601 time with an offset, got {value!r}") from error

  # guard: a time without an offset would name a different moment on every machine
  if moment.tzinfo is None:
    raise ProviderConfigError(f"{path}: {value!r} names no offset, for example `+03:00` or `Z`")
  return moment.timestamp()


# waiver: `object` is the honest type, the value comes from a settings document as written and is narrowed inside
def _check_prices(path: str, value: object) -> dict[str, dict[str, float]]:
  """
  Check the model prices of an account.

  Args:
    path: Dotted settings path, used in the error messages.
    value: The value as the settings document holds it.

  Returns:
    The prices by model name, empty when the value is absent.

  Raises:
    ProviderConfigError: If the value is not an object, a model does not name exactly the known prices, or a price is
      not an amount of dollars.
  """

  # guard: an account that only counts tokens names no price
  if value is None:
    return {}

  # guard: prices are an object of model names
  if not isinstance(value, dict):
    raise ProviderConfigError(f"{path}: expected an object of model prices, got {value!r}")

  # every model names all four of its prices, so no kind of token is spent unseen
  prices: dict[str, dict[str, float]] = {}
  for model, block in value.items():
    # guard: a price is missing, or a key is no price
    if not isinstance(block, dict) or set(block) != set(AccountKey.PRICE_KEYS):
      raise ProviderConfigError(f"{path}.{model}: expected exactly the prices {list(AccountKey.PRICE_KEYS)}")
    prices[model] = { key: _check_number(f"{path}.{model}.{key}", block[key]) for key in AccountKey.PRICE_KEYS }
  return prices
