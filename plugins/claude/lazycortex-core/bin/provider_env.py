"""
Provider registry resolution and spawn-environment construction.

Resolves and validates provider registry entries declared in project settings, then builds
the environment variable overrides needed to spawn a Claude Code process against a foreign
OpenAI- or Anthropic-compatible endpoint instead of Anthropic's own.
"""
from __future__ import annotations

import os
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import EnvVar, JobConfigKey, SettingsFile, SettingsKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


PROVIDER_TIERS = ( "fable", "opus", "sonnet", "haiku" )

# The reserved provider name an expert entry uses to run on the Claude subscription.
CLAUDE_PROVIDER = "claude"

_TIER_ENV = {
  "fable":  "ANTHROPIC_DEFAULT_FABLE_MODEL",
  "opus":   "ANTHROPIC_DEFAULT_OPUS_MODEL",
  "sonnet": "ANTHROPIC_DEFAULT_SONNET_MODEL",
  "haiku":  "ANTHROPIC_DEFAULT_HAIKU_MODEL",
}


class ProviderKey:
  """
  Field-key holder for one provider configuration block.

  Attributes:
    NAME: The key naming the provider entry's dict field.
    BASE_URL: The key naming the provider's endpoint URL field.
    TOKEN_ENV: The key naming the field holding the auth token's environment variable name.
    MODELS: The key naming the field mapping each tier in `PROVIDER_TIERS` to a model alias.
    BILLING: The key naming how the provider is paid for, one of `ProviderBilling.ALL`.
    ACCOUNT: The key naming the account an API provider spends under.
    CODEX_HOME: The key naming the login directory a subscription provider's usage is read through.
  """
  # The key naming the provider entry's dict field.
  NAME = "name"
  # The key naming the provider's endpoint URL field.
  BASE_URL = "base_url"
  # The key naming the field holding the auth token's environment variable name.
  TOKEN_ENV = "token_env"
  # The key naming the field mapping each tier in `PROVIDER_TIERS` to a model alias.
  MODELS = "models"
  # The key naming how the provider is paid for, one of `ProviderBilling.ALL`.
  BILLING = "billing"
  # The key naming the account an API provider spends under.
  ACCOUNT = "account"
  # The key naming the login directory a subscription provider's usage is read through.
  CODEX_HOME = "codex_home"


# ----------------------------------------------------------------------------------------
class ProviderBilling:
  """
  Closed-set tokens of the ways a provider is paid for.

  Attributes:
    API: Every token costs money, counted by the runtime at the account's prices.
    SUBSCRIPTION: A paid plan whose spent percent the provider itself reports.
    ALL: Every token of the set.
  """

  # Every token costs money, counted by the runtime at the account's prices.
  API = "api"
  # A paid plan whose spent percent the provider itself reports.
  SUBSCRIPTION = "subscription"
  # Every token of the set.
  ALL = ( API, SUBSCRIPTION )


class ProviderConfigError(ValueError):
  """
  Configuration error for an invalid provider registry entry.

  Raised for a provider or account declaration that is missing, incomplete, or violates a constraint —
  for example a literal `claude-*` model alias, or a tier on the interactive `openai/` route.
  """
  pass


def validate_entry(name: str, entry: object) -> dict:
  """
  Validate one provider entry and resolve it to a configuration block.

  Confirms a provider configuration is complete and safe to spawn against, independent
  of any settings file, so a candidate configuration can be checked before it is ever
  persisted.

  Args:
    name: Provider key the entry is declared under, used to identify it in error messages.
    entry: Candidate provider configuration to validate.

  Returns:
    The resolved configuration block, with every tier in `PROVIDER_TIERS` covered and
    stringified, the `billing` field, and `account` or `codex_home` when the entry sets the one its billing takes.

  Raises:
    ProviderConfigError: If `name` is `CLAUDE_PROVIDER`, if `entry` is not a dict, if `base_url`
      or `token_env` is missing or not a text, if any tier in `PROVIDER_TIERS` is missing from
      `models`, if any tier value starts with `claude-` or `openai/`, if `billing` is not one of
      `ProviderBilling.ALL`, if the entry carries the key of the other billing, if `account` or `codex_home` is not
      a non-blank text, or if a subscription names no `codex_home`.
  """

  # Domain(runtime.providers):
  # # The Claude subscription has a name of its own
  # An expert runs on the Claude subscription when it names no provider, and the name `claude`
  # says the same thing explicitly, so an operator can switch an expert back from a foreign
  # endpoint by naming the subscription instead of deleting the field. Because that name means
  # the subscription, no endpoint can be registered under it: a registry entry named `claude`
  # would be unreachable, shadowed by the subscription it was meant to replace.

  # guard: the subscription's own name cannot label a registry endpoint
  if name == CLAUDE_PROVIDER:
    raise ProviderConfigError(f"provider name {CLAUDE_PROVIDER!r} is reserved for the Claude subscription")

  # guard: a provider the settings never declared cannot be spawned against
  if not isinstance(entry, dict):
    raise ProviderConfigError(f"provider {name!r} is not declared in settings [providers]")

  # both endpoint facts are mandatory strings — a blank one would silently spawn against Anthropic
  base_url = entry.get(ProviderKey.BASE_URL)
  token_env = entry.get(ProviderKey.TOKEN_ENV)

  # guard: refuse a partial endpoint declaration
  if not base_url or not isinstance(base_url, str):
    raise ProviderConfigError(f"provider {name!r}: base_url is required")

  # guard: refuse a provider with no named token variable
  if not token_env or not isinstance(token_env, str):
    raise ProviderConfigError(f"provider {name!r}: token_env is required")

  # Domain(runtime.providers):
  # # Foreign-provider routing completeness
  # Spawning against a non-Anthropic endpoint only works when every model-selection surface the
  # harness can address is pinned to that provider's own alias; a gap falls through to the
  # literal Claude alias name, and a literal Claude name is meaningless to a foreign endpoint —
  # the spawn ends up silently talking to whatever the endpoint treats that name as, not to what
  # the operator configured. A provider's model mapping must therefore cover every tier the
  # harness can emit, and none of those tiers may be a literal Claude-owned name. The one
  # provider that also serves the operator's own interactive traffic under a separate route
  # additionally requires every runtime-facing tier to carry that route's own prefix, so
  # automated work can never be misrouted onto the operator's personal route by omission.

  # the tier map must cover every alias the harness can emit, or an uncovered
  # tier leaks to the foreign endpoint under its Claude alias name
  recorded = entry.get(ProviderKey.MODELS)
  models = recorded if isinstance(recorded, dict) else {}
  missing = [ tier for tier in PROVIDER_TIERS if not models.get(tier) ]

  # guard: incomplete tier coverage
  if missing:
    raise ProviderConfigError(f"provider {name!r}: models must cover tiers {missing}")

  # literal claude-* pins do not pass through a foreign endpoint or the proxy
  # waiver: the claude-* namespace is Anthropic's, checked as an opaque prefix — a constant
  # would restate it without adding meaning
  bad_literal = [ tier for tier in PROVIDER_TIERS if str(models[tier]).startswith("claude-") ]

  # guard: claude-* literals are Anthropic-only names
  if bad_literal:
    raise ProviderConfigError(f"provider {name!r}: claude-* literal in tiers {bad_literal}")

  # Decision: only the interactive route itself is refused, not every route but one — each project group has a
  # runtime route of its own, and their names are the proxy's to choose

  # the openai/* route is the operator's interactive key — runtime traffic must never borrow it
  # waiver: proxy route name fixed by the LiteLLM contract, not this module's vocabulary
  interactive = [ tier for tier in PROVIDER_TIERS if str(models[tier]).startswith("openai/") ]

  # guard: runtime traffic rides a route of its own
  if interactive:
    raise ProviderConfigError(f"provider {name!r}: tiers {interactive} use the interactive openai/ route")

  # the resolved block is the shape the dispatcher records and the pump's spawn environment consumes
  return {
    ProviderKey.NAME: name,
    ProviderKey.BASE_URL: base_url,
    ProviderKey.TOKEN_ENV: token_env,
    ProviderKey.MODELS: { tier: str(models[tier]) for tier in PROVIDER_TIERS },
    **_resolve_billing(name, entry),
  }


def _resolve_billing(name: str, entry: dict) -> dict:
  """
  Resolve how a provider is paid and the key its spend is found by.

  Args:
    name: Provider key the entry is declared under, used to identify it in error messages.
    entry: The provider's configuration block.

  Returns:
    The `billing` field, `api` when the entry names none, with `account` or `codex_home` when the entry sets the one
    that belongs to that billing.

  Raises:
    ProviderConfigError: If `billing` is not one of `ProviderBilling.ALL`, if the entry carries the key of the other
      billing, if its own key is not a non-blank text, or if a subscription names no `codex_home`.
  """

  # Domain(runtime.providers):
  # # Two ways a provider is paid
  # A provider is paid either by the token, as an API, or by a subscription with usage windows of its own. How it
  # is paid decides where the spent percent of its week comes from. The provider of a subscription is asked for
  # it. An API is measured by the runtime itself, which counts the money its own sessions spent under an account
  # with a weekly limit. A provider recorded without a kind is an API, and an API without an account is neither
  # counted nor limited.


  # an entry recorded before billing existed is an API without a limit
  billing = entry.get(ProviderKey.BILLING, ProviderBilling.API)

  # guard: any other token would leave the provider judged by nobody
  if billing not in ProviderBilling.ALL:
    raise ProviderConfigError(
      f"provider {name!r}: {ProviderKey.BILLING} must be one of {list(ProviderBilling.ALL)}, got {billing!r}")

  # each kind of billing has the one key its spend is found by, and the other kind's key is a mistake
  own, foreign = (( ProviderKey.CODEX_HOME, ProviderKey.ACCOUNT ) if billing == ProviderBilling.SUBSCRIPTION
                  else ( ProviderKey.ACCOUNT, ProviderKey.CODEX_HOME ))

  # guard: the key of the other kind of billing
  if foreign in entry:
    raise ProviderConfigError(f"provider {name!r}: {foreign} does not belong to {billing} billing")
  value = entry.get(own)

  # guard: a value of any other shape names nothing
  if value is not None and (not isinstance(value, str) or not value.strip()):
    raise ProviderConfigError(f"provider {name!r}: {own} must be a non-empty text")

  # guard: without a login directory nobody can ask how much of the subscription is spent
  if billing == ProviderBilling.SUBSCRIPTION and value is None:
    raise ProviderConfigError(f"provider {name!r}: {ProviderKey.CODEX_HOME} is required for {billing} billing")
  return { ProviderKey.BILLING: billing, **({ own: value } if value is not None else {}) }


# waiver: `model` is typed `object` because it is the raw, unvalidated settings value — any JSON type can
# arrive, and rejecting a non-tier value of any type is this function's job
def validate_expert_model(name: str, model: object) -> None:
  """
  Validate the explicit model pinned on an expert bound to a provider.

  Guarantees:
    - A set `model` that is not one of the tier aliases in `PROVIDER_TIERS` always raises
      `ProviderConfigError`.
    - An unset `model` always passes.

  Args:
    name: Provider key the expert is bound to, used to identify it in the error message.
    model: The expert's own `model` value, or a falsy value when the expert pins none.

  Raises:
    ProviderConfigError: If `model` is set and is not one of the tier aliases in `PROVIDER_TIERS`.
  """

  # Contract:
  # A provider-bound expert's explicit `model` MUST be one of the tier aliases, otherwise
  # `ProviderConfigError` is raised; an expert that pins no model MUST pass.

  # Domain(runtime.providers):
  # # A provider-bound expert names a tier, never a model
  # An expert sent to a foreign endpoint reaches that endpoint's models only through the provider's
  # tier map, so the one model choice it may make for itself is which tier to run on. A full model
  # name pinned on the expert would skip the map: a Claude-owned name would reach an endpoint that
  # does not know it, and a hand-written route name could borrow a route reserved for other traffic.
  # An expert that pins nothing takes its agent's tier, which is already a tier.

  # guard: no explicit model — the agent's tier applies, and a tier always passes through the map
  if not model:
    return

  # guard: only a tier alias reaches the provider's tier map
  if model not in PROVIDER_TIERS:
    raise ProviderConfigError(
      f"provider {name!r}: expert model {model!r} must be one of the tier aliases {list(PROVIDER_TIERS)}"
    )


def resolve_provider(repo: Path, name: str) -> dict:
  """
  Resolve and validate the named provider entry from the local settings overlay.

  The providers registry is read from the local overlay only; entries in the tracked settings file are ignored.

  Args:
    repo: Absolute path to the repository whose local settings overlay holds the providers registry.
    name: Provider key to look up in the registry.

  Returns:
    The resolved configuration block, with every tier in `PROVIDER_TIERS` covered and
    stringified.

  Raises:
    ProviderConfigError: Under the same conditions as `validate_entry`, including when
      `name` is not declared in the local overlay.
    ValueError: If a settings file is not a valid JSON object.
    OSError: If a settings file cannot be read.
  """
  # the registry in the local overlay is the single source of truth for endpoints
  providers = load_section(Path(repo) / SettingsFile.REL, SettingsKey.PROVIDERS)
  return validate_entry(name, providers.get(name))


# waiver: `object` is the honest type, the name comes from a job's own record and is narrowed inside
def bind_routine(routines: dict, entry: dict, routine: object) -> dict:
  """
  Apply the provider and model a routine sets to the entry of the expert that runs its job.

  Guarantees:
    - A provider or a model the routine sets goes before the expert's own.
    - A key the routine leaves out keeps the expert's value.
    - A routine that is not in the registry changes nothing.

  Args:
    routines: The routines registry of the settings, by routine name.
    entry: The expert's settings block; it is not changed.
    routine: Name of the routine that queued the job, or any other value when none did.

  Returns:
    The expert entry the job runs on; the given `entry` itself when no routine applies.
  """

  # Contract:
  # A provider or a model the routine sets goes before the expert's own; a key the routine leaves out keeps the
  # expert's value. A routine that is not in the registry changes nothing.

  # Domain(runtime.providers):
  # # A routine chooses the provider of the jobs it queues
  # A provider and a model may be set on an expert and on a routine. For a job a routine queued, by itself or
  # through the command it runs, the routine's value wins, so one expert can work on different providers for
  # different routines. A job nobody's routine queued runs on the expert's own values. The routine is read when
  # the job starts, so a changed routine also moves the jobs already waiting in the queue.


  # the routine is looked up as it stands now, so a job in the queue follows a changed setting
  source = routines.get(routine) if isinstance(routine, str) else None

  # guard: no routine queued the job, or the routine is gone, so the expert's own values stand
  if not isinstance(source, dict):
    return entry
  bound = (JobConfigKey.PROVIDER, JobConfigKey.MODEL)
  return { **entry, **{ key: source[key] for key in bound if source.get(key) } }


def find_provider_name(*entries: dict | None) -> str:
  """
  Name the provider the given settings entries select.

  Args:
    *entries: Settings blocks in order of precedence; a `None` or empty one is passed over.

  Returns:
    The provider of the first entry that names one, or `CLAUDE_PROVIDER` when none does.
  """

  # the first entry that names a provider decides, so a routine's value goes before its expert's
  names = ( entry.get(JobConfigKey.PROVIDER) for entry in entries if entry )
  return next(( name for name in names if name ), CLAUDE_PROVIDER)


def resolve_expert_provider(repo: Path, entry: dict) -> dict | None:
  """
  Resolve the provider an expert entry runs on.

  Guarantees:
    - An entry with no `provider` field, an empty one, or the reserved name `CLAUDE_PROVIDER`
      always resolves to `None`: the Claude subscription.
    - A named provider is resolved only after the entry's own `model` passed `validate_expert_model`.

  Args:
    repo: Absolute path to the repository whose local settings overlay holds the providers registry.
    entry: The `experts[<expert>]` settings block.

  Returns:
    The resolved provider block, or `None` when the expert runs on the Claude subscription.

  Raises:
    ProviderConfigError: If the named provider is not declared or invalid, or the entry's `model`
      is not a tier alias.
    ValueError: If a settings file is not a valid JSON object.
    OSError: If a settings file cannot be read.
  """

  # Contract:
  # The provider an expert entry runs on is resolved here and nowhere else: an absent, empty or
  # `claude` value MUST yield `None`; any other value MUST yield the registry block, and only when
  # the entry's `model` is a tier alias or unset.

  name = entry.get(JobConfigKey.PROVIDER)

  # guard: no field, an empty one, or the subscription's own name means no provider
  if not name or name == CLAUDE_PROVIDER:
    return None

  # a provider-bound expert's own model must be a tier alias, so the spawn's model passes the tier map
  validate_expert_model(name, entry.get(JobConfigKey.MODEL))
  return resolve_provider(repo, name)


def read_env_file(path: Path, name: str) -> str | None:
  """
  Read one variable from an env file, ignoring the process environment.

  Notes:
    - Reads the file on every call.

  Args:
    path: The env file; a missing one holds nothing.
    name: Name of the variable.

  Returns:
    The value of the last assignment, or `None` if the file holds none or an empty one.

  Raises:
    OSError: If the file cannot be read.
    UnicodeDecodeError: If the file is not UTF-8 text.
  """

  # guard: no file means no value
  if not path.is_file():
    return None

  # parse the env file, favoring the last assignment of the variable
  for line in reversed(path.read_text(encoding = "utf-8").splitlines()):
    # waiver: export prefix and quote chars are file-format literals
    stripped = line.strip().removeprefix("export ").strip()
    if stripped.startswith(f"{name}="):
      return (
        stripped.split("=", 1)[1].strip().strip('"').strip("'") or None
      )
  return None


def resolve_token(token_env: str, *, env_file: Path | None = None) -> str | None:
  """
  Resolve a provider's auth token from the environment or a fallback file.

  An exported token is the explicit choice of the run, so an env file serves only as a fallback.

  Guarantees:
    - The process environment always takes precedence over the fallback file.
    - When the fallback file is read, its last assignment of the variable wins over earlier ones.

  Notes:
    - Reads the process environment, and the fallback file only when the environment holds no token.

  Args:
    token_env: Name of the environment variable that carries the provider's token.
    env_file: Fallback file to read when the token is not in the process environment;
      defaults to `~/.claude/.env`.

  Returns:
    The resolved token, or `None` if it is found in neither place.

  Raises:
    OSError: If the fallback file is consulted and cannot be read.
    UnicodeDecodeError: If the fallback file is consulted and is not UTF-8 text.
    RuntimeError: If the default fallback file is needed and the home directory cannot be determined.
  """

  # Contract:
  # The process environment MUST take precedence over the fallback env file; when the file
  # is consulted and holds several assignments of the same variable, the last one MUST win.

  # check process environment first
  value = os.environ.get(token_env)

  # the process environment wins — an exported token is this run's explicit choice, the file only a fallback
  if value:
    return value

  # resolve the env file path (override or daemon-canonical default)
  # waiver: .claude, .env paths are daemon-canonical, not config
  return read_env_file(env_file if env_file is not None else Path.home() / ".claude" / ".env", token_env)


def build_spawn_env(provider: dict, token: str) -> dict[str, str]:
  """
  Build the environment variable overrides needed to spawn against a provider's endpoint.

  Guarantees:
    - Every model-selection surface the harness can address is redirected to the provider,
      including a built-in subagent that names no tier of its own.

  Notes:
    - Removing `CLAUDE_CODE_OAUTH_TOKEN` from the caller's environment remains the
      caller's own responsibility; this function only adds variables.

  Args:
    provider: Resolved provider configuration block to spawn against.
    token: Auth token to use for this provider's endpoint.

  Returns:
    The environment variable overrides to apply — tier-alias remaps, `ANTHROPIC_BASE_URL`,
    `ANTHROPIC_AUTH_TOKEN`, and `CLAUDE_CODE_SUBAGENT_MODEL`.
  """

  # Contract:
  # The returned overrides MUST redirect every model-selection surface the harness can
  # address to the given provider — including a built-in subagent that names no tier of
  # its own — so no request tied to this provider can fall back to the operator's own
  # Anthropic account.

  # build tier-to-env mappings for model selection aliases
  # the alias-remap variables cover --model tiers AND subagent frontmatter tiers;
  # CLAUDE_CODE_SUBAGENT_MODEL backstops built-in subagents with no model: at all
  models = provider[ProviderKey.MODELS]
  overrides = { _TIER_ENV[tier]: models[tier] for tier in PROVIDER_TIERS }

  # add the provider endpoint and token
  # waiver: ANTHROPIC_BASE_URL is a harness-canonical env var name
  overrides["ANTHROPIC_BASE_URL"] = provider[ProviderKey.BASE_URL]
  # waiver: ANTHROPIC_AUTH_TOKEN is a harness-canonical env var name
  overrides["ANTHROPIC_AUTH_TOKEN"] = token

  # Domain(runtime.providers):
  # # Subagent backstop against routing completeness
  # A built-in subagent that names no tier of its own is not covered by the per-tier alias
  # remaps above, so left alone it would run against the harness's own default model — an
  # Anthropic model, reached even while the job around it is deliberately spawned against a
  # foreign endpoint. Pinning every such subagent to one fixed, provider-specific tier closes
  # that last gap, so no subagent of a foreign-endpoint job can fall back onto the operator's
  # own account.

  # Decision: sonnet tier backstops built-in subagents (not haiku, not the job's own tier) —
  # mid-tier matches the harness's own subagent default class; the backstop must be
  # deterministic per provider map

  # pin the subagent default so every foreign-endpoint job gets the same deterministic backstop
  # waiver: CLAUDE_CODE_SUBAGENT_MODEL is a harness-canonical env var name
  overrides["CLAUDE_CODE_SUBAGENT_MODEL"] = models["sonnet"]
  return overrides


# waiver: `daemon_token_env` is typed `object` because it is the raw `daemon.token_env` settings value — any
# JSON type can arrive, and a non-string is treated as unset
def apply_spawn_env(env: dict[str, str], provider: dict, token: str, *, daemon_token_env: object) -> None:
  """
  Point a spawn environment at a provider's endpoint and strip the operator's own credentials from it.

  Guarantees:
    - Every override `build_spawn_env` returns is present, so every model-selection surface the
      harness can address is redirected to the provider.
    - Neither the operator's Anthropic credentials, nor the daemon's own token variable, nor its token
      digest marker remain in the environment.

  Args:
    env: Spawn environment to rewrite in place.
    provider: Resolved provider configuration block to spawn against.
    token: Auth token to use for this provider's endpoint.
    daemon_token_env: The `daemon.token_env` settings value naming the daemon's own token variable, or any
      non-string value when none is configured.
  """

  # Contract:
  # The rewritten environment MUST carry every override `build_spawn_env` returns, so every
  # model-selection surface the harness can address is redirected to the provider.

  # Contract:
  # The rewritten environment MUST NOT carry `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, the
  # daemon's token digest marker, or the variable `daemon_token_env` names — no credential of
  # the operator's own reaches a foreign endpoint.

  # redirect every model-selection surface to the provider
  env.update(build_spawn_env(provider, token))

  # the Anthropic OAuth token and API key must never travel to a foreign endpoint
  # waiver: CLAUDE_CODE_OAUTH_TOKEN and ANTHROPIC_API_KEY are harness-canonical env var names
  env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
  # waiver: ANTHROPIC_API_KEY is a harness-canonical env var name
  env.pop("ANTHROPIC_API_KEY", None)

  # nor may the daemon's own token source variable or its digest marker
  env.pop(EnvVar.DAEMON_TOKEN_MARK, None)
  if isinstance(daemon_token_env, str) and daemon_token_env.strip():
    env.pop(daemon_token_env.strip(), None)
