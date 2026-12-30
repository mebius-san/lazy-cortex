"""
Provider-registry verbs for the `lazycortex-core` CLI.

This module backs the provider subcommands the `lazy-core.providers` and `lazy-core.doctor` skills call instead of
embedding Python: `provider-validate` checks one candidate provider entry against the registry schema and prints the
error list as JSON, `provider-account-validate` does the same for one candidate account entry, `provider-token`
reports whether a provider's auth token is resolvable and, on request, prints the token itself for a shell to splice into a
request header, and `provider-usage` prints what every provider of a checkout has spent and whether its jobs wait.
"""
from __future__ import annotations

import argparse
import json

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import provider_usage  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  AccountKey, DaemonKey, RateLimitGuardKey, SettingsFile, SettingsKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_repo_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_accounts import resolve_account, validate_account  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_env import (  # pylint: disable=import-error
  CLAUDE_PROVIDER, ProviderBilling, ProviderConfigError, ProviderKey, resolve_provider, resolve_token,
  validate_entry,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# ----------------------------------------------------------------------------------------
class UsageKey:
  """
  Fields of one provider's row in the output of `provider-usage`.

  Attributes:
    PROVIDER: The provider's name.
    BILLING: How the provider is paid.
    ACCOUNT: The account an API spends under, or None.
    UNLIMITED: Whether the provider is an API with no weekly limit.
    SPENT: The spent percent of each window that has not reset, by window name.
    HELD_UNTIL: The epoch-second time the provider's jobs start again, or None when nothing holds them.
    ERROR: Why the provider cannot be used, or None.
  """

  # The provider's name.
  PROVIDER = "provider"
  # How the provider is paid.
  BILLING = "billing"
  # The account an API spends under, or None.
  ACCOUNT = "account"
  # Whether the provider is an API with no weekly limit.
  UNLIMITED = "unlimited"
  # The spent percent of each window that has not reset, by window name.
  SPENT = "spent_percent"
  # The epoch-second time the provider's jobs start again, or None when nothing holds them.
  HELD_UNTIL = "held_until"
  # Why the provider cannot be used, or None.
  ERROR = "error"


def cmd_provider_validate(argv: list[str]) -> int:
  """
  Run the `provider-validate` subcommand: print the entry's error list as JSON.

  Args:
    argv: Argument vector after the subcommand name (provider name plus `--entry <json>`).

  Returns:
    Process exit code: 0 when the entry is valid, 1 when it is malformed or invalid.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """
  # the verb's command line: the provider name and its candidate entry
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core provider-validate")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("name")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--entry", required = True, help = "Candidate provider entry as a JSON object")
  args = parser.parse_args(argv)

  # a malformed entry is reported in the same list shape as a schema error, never as a traceback
  try:
    entry = json.loads(args.entry)
  except json.JSONDecodeError as error:
    print(json.dumps([ f"entry parse: {error}" ]))
    return 1

  # a schema rejection is reported in the same list shape, one message per run
  try:
    validate_entry(args.name, entry)
  except ProviderConfigError as error:
    print(json.dumps([ str(error) ]))
    return 1

  # a valid entry prints an empty list so the caller can test emptiness rather than parse prose
  print(json.dumps([]))
  return 0


def cmd_provider_token(argv: list[str]) -> int:
  """
  Run the `provider-token` subcommand: report whether a provider token resolves.

  Args:
    argv: Argument vector after the subcommand name (env-var name plus optional `--print`).

  Returns:
    Process exit code: 0 when the token is present, 1 when it is missing.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """
  # the verb's command line: the token's env-var name and the echo switch
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core provider-token")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("token_env")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--print", dest = "print_value", action = "store_true",
                      help = "Print the token value instead of present/missing")
  args = parser.parse_args(argv)

  # guard: a missing token prints the outcome word even under --print so a shell splice stays visible
  if not (token := resolve_token(args.token_env)):
    # waiver: CLI outcome token read by the calling skill, not a reusable domain key
    print("missing")
    return 1

  # a present token is echoed only on request; the outcome word is the default
  # waiver: CLI outcome token read by the calling skill, not a reusable domain key
  print(token if args.print_value else "present")
  return 0


def cmd_provider_account_validate(argv: list[str]) -> int:
  """
  Run the `provider-account-validate` subcommand: print the account entry's error list as JSON.

  Args:
    argv: Argument vector after the subcommand name (account name plus `--entry <json>`).

  Returns:
    Process exit code: 0 when the entry is valid, 1 when it is malformed or invalid.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """
  # the verb's command line: the account name and its candidate entry
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core provider-account-validate")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("name")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--entry", required = True, help = "Candidate account entry as a JSON object")
  args = parser.parse_args(argv)

  # a malformed entry and a schema rejection are reported in the same list shape
  try:
    validate_account(args.name, json.loads(args.entry))
  except json.JSONDecodeError as error:
    print(json.dumps([ f"entry parse: {error}" ]))
    return 1
  except ProviderConfigError as error:
    print(json.dumps([ str(error) ]))
    return 1

  # a valid entry prints an empty list
  print(json.dumps([]))
  return 0


def cmd_provider_usage(argv: list[str]) -> int:
  """
  Run the `provider-usage` subcommand: print one JSON row per provider of the checkout.

  A provider that cannot be used carries its error in its own row and never fails the listing. A stop boundary set
  for a name that is not a declared provider gets an error row of its own.

  Args:
    argv: Argument vector after the subcommand name (optional `--cwd`).

  Returns:
    Process exit code: 0 when no row carries an error, 1 when at least one does.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
    ValueError: If a settings file is not valid JSON or not a JSON object.
    OSError: If a settings file exists and cannot be read.
  """
  # the verb's command line: the repo-root override alone
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core provider-usage")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  args = parser.parse_args(argv)
  repo = query_repo_root(args.cwd)

  # one row per provider, a broken one carrying its error instead of failing the listing
  names = provider_usage.list_providers(repo)

  # a boundary set for a name nobody declares holds nobody, so a mistyped one is shown as a missing provider
  guard = load_section(repo / SettingsFile.REL, SettingsKey.DAEMON).get(DaemonKey.RATE_LIMIT_GUARD)
  boundaries = guard.get(RateLimitGuardKey.STOP_AT_PERCENT) if isinstance(guard, dict) else None
  if isinstance(boundaries, dict):
    names.extend(name for name in boundaries if name not in names)
  rows = [ _describe_provider(repo, name) for name in names ]
  print(json.dumps(rows, indent = 2))
  return 1 if any(row[UsageKey.ERROR] for row in rows) else 0


def _describe_provider(repo: Path, name: str) -> dict:
  """
  Build the `provider-usage` row of one provider.

  Args:
    repo: Repository root whose settings declare the provider.
    name: The provider's name.

  Returns:
    The row, keyed by the `UsageKey` fields; a failure to read the provider is carried as its error.
  """
  row: dict = {
    UsageKey.PROVIDER: name, UsageKey.BILLING: ProviderBilling.SUBSCRIPTION, UsageKey.ACCOUNT: None,
    UsageKey.UNLIMITED: False, UsageKey.SPENT: {}, UsageKey.HELD_UNTIL: None, UsageKey.ERROR: None,
  }
  try:
    # an API with no account, or whose account sets no limit, spends without a boundary
    if name != CLAUDE_PROVIDER:
      provider = resolve_provider(repo, name)
      row[UsageKey.BILLING] = provider[ProviderKey.BILLING]
      row[UsageKey.ACCOUNT] = provider.get(ProviderKey.ACCOUNT)
      account = resolve_account(provider)
      row[UsageKey.UNLIMITED] = provider[ProviderKey.BILLING] == ProviderBilling.API and (
        account is None or account[AccountKey.WEEKLY_LIMIT_USD] is None)
    row[UsageKey.SPENT] = provider_usage.read_spent_percents(repo, name)
    row[UsageKey.HELD_UNTIL] = provider_usage.find_resume(repo, name)

  # an unusable entry or boundary is the row's own finding
  except (ValueError, TypeError, OverflowError, OSError) as error:
    row[UsageKey.ERROR] = str(error)
  return row
