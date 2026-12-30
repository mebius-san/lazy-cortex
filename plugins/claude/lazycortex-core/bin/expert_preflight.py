"""
Launchability preflight for routine-dispatched experts.

Validates that every expert a routine dispatches (inbox / schedule / git /
md-scan routines carrying an `expert` key) is actually launchable: its spawn
config is well-formed, its agent reference resolves, its declared aspects and
protocols resolve, and its optional per-expert MCP servers initialize without
hanging. The dynamic probe launches the expert for real, exactly as a routine
would, with a trivial prompt that does no real work, so a broken `mcp_config`
(a server that times out at init, needs auth, or fails to spawn) is surfaced
fast instead of eating a live routine's wall timeout. Alongside the
per-expert verdicts it reports the checkout-level conditions that make a launch
harmful rather than broken: an inbox already driven by another daemon on this
host, a sandbox whose unsandboxed-retry switch is not recorded closed (fail),
and a sandbox allowlist that does not record a location its rebuild would grant
(fail for write, warn for read) — the checkout, the daemon write root, the local
overlay's paths, or a location one of them reaches through a symlink, which a
confined spawn is checked against. It fails a daemon checkout whose local settings do not turn
Claude Code's plugin auto-update off. It also reports a
`permissions.additionalDirectories` entry under a macOS TCC-gated location in the tracked
`.claude/settings.json` (fail) or in the local overlay `.claude/settings.local.json` (warn),
either of those files failing to parse (fail), and, per expert whose `setting_sources` includes
`user`, the same entry in `~/.claude/settings.json` (fail).

Emits a JSON verdict document to stdout; the `lazy-runtime.preflight` skill owns
the log write, the operator-facing table, and any settings fix. This bin never
mutates settings and always exits 0 on a completed run — the verdict travels in
the JSON, not the exit code (non-zero is reserved for invocation errors).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Mapping


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from expert_pump import (  # noqa: E402
  build_work_dir_settings,
  load_spawn_prompt,
  CORE_PLUGIN,
  build_expert_argv,
  collect_plugin_closure,
  find_unavailable_plugins,
  load_spawn_settings,
  DEFAULT_EXPERT_PRIORITY,
  EXPERT_PRIORITY_KEY,
  filter_tcc_protected,
  get_additional_dirs,
  is_expert_priority,
  normalize_mcp_config,
  normalize_plugins,
  parse_agent_plugin,
  normalize_setting_sources,
  resolve_user_instructions_file,
  USER_SETTING_SOURCE,
  VALID_SETTING_SOURCES,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from autoupdate_lock import AutoUpdateLock, LockReportKey  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from expert_runtime import SessionTimeoutConfigError, resolve_agent_model, resolve_session_timeout_sec  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from lazy_settings import load_section, resolve_agent_model_tier  # noqa: E402
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
# pylint: disable-next=import-error,wrong-import-position
from routine_commands import RoutineCommandGate  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from model_limits import ModelLimitsConfigError, resolve_max_budget_usd, validate  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from plugin_dirs_cli import derive_plugin_dirs  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from plugin_locator import query_repo_root  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from provider_env import (  # noqa: E402
  CLAUDE_PROVIDER, ProviderConfigError, ProviderKey, apply_spawn_env, bind_routine, find_provider_name,
  resolve_expert_provider, resolve_provider, resolve_token, validate_entry,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import rate_limit_flag  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import provider_usage  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spend_ledger  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from provider_accounts import resolve_account  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: ReferenceError is reference_resolver's domain exception, not the builtin
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position,redefined-builtin
from reference_resolver import resolve, ReferenceError  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from constants import (  # noqa: E402
  ClosedLinkKey,
  ClosedLinkKind,
  ClaudeSettingsFile,
  DaemonKey,
  HaltReason,
  InboxGuardKey,
  JobConfigKey,
  ProjectInstructionFile,
  RoutineKey,
  RoutineType,
  SandboxKey,
  SandboxSyncKey,
  SettingsFile,
  SettingsKey,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from external_dirs import is_declared  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from inbox_guard import check_inbox_collision  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from sandbox_scope import audit  # noqa: E402


# Routine types whose `expert` key names an expert this preflight validates.
# `subprocess` is excluded: it always dispatches a `command`, never an expert.
_EXPERT_ROUTINE_TYPES = frozenset({ RoutineType.INBOX, "schedule", "git", "md-scan" })
# The type discriminator's default when a routine omits `type`.
_DEFAULT_ROUTINE_TYPE = "subprocess"
# The singular protocol key a routine may carry instead of the `protocols` list.
_ROUTINE_PROTOCOL_SINGULAR = "protocol"

# Model tiers accepted without a WARN (mirrors expert_runtime._MODEL_TIERS plus `default`).
_MODEL_TIERS = frozenset({ "haiku", "sonnet", "opus", "fable", "default" })

# Wall budget (seconds) for one probe subprocess; a hung server should be
# dropped by MCP_TIMEOUT long before this trips. TimeoutExpired past this = hung.
_PROBE_TIMEOUT_SEC = 90
# Per-server MCP init/tool budget handed to the spawn (milliseconds).
_MCP_TIMEOUT_MS = "15000"

# The trivial prompt the probe uses — resolves the agent and exercises MCP init
# without doing any of the expert's real work.
_PROBE_PROMPT = "Reply with exactly PREFLIGHT_OK and use no tools."
_PROBE_OK_TOKEN = "PREFLIGHT_OK"
# The name prefix of the temporary system-prompt file a probe writes when the checkout carries expert instructions.
_PROBE_PROMPT_PREFIX = "lazy_preflight_prompt_"
# The size above which a project's expert instructions file earns a warning: every job request carries it.
_EXPERTS_FILE_WARN_BYTES = 4096
# The tail of the path of Claude Code's per-project memory file under its projects directory.
_MEMORY_FILE_SUFFIX = f"{os.sep}memory{os.sep}MEMORY.md"


# ----------------------------------------------------------------------------------------
class _SessionKey:
  """
  Names Claude Code uses in a session's stream-json frames and in the session record it keeps on disk.

  Attributes:
    PROJECTS_DIR: The directory under the user config directory that holds one folder of session records per
      project.
    RECORD_SUFFIX: The suffix of a session record file named after its session id.
    TYPE: Key naming the kind of a frame or record entry.
    SUBTYPE: Key naming the sub-kind of a frame.
    SYSTEM: The `type` value of a system frame.
    INIT: The `subtype` value of the frame a session opens with.
    SESSION_ID: Key holding the session id in a frame.
    ASSISTANT: The `type` value of the first model reply, which ends the session's start-up entries.
    ATTACHMENT: Key holding an entry's attachment.
    INSTRUCTIONS: The `type` value of the attachment that lists the loaded instruction files.
    FILES: Key holding the list of loaded instruction files.
    PATH: Key holding one loaded file's path.
    PLUGINS: Key holding the plugins a session loaded, in its opening frame.
    NAME: Key holding one loaded plugin's name.
  """

  # The directory under the user config directory that holds one folder of session records per project.
  PROJECTS_DIR = "projects"
  # The suffix of a session record file named after its session id.
  RECORD_SUFFIX = ".jsonl"
  # Key naming the kind of a frame or record entry.
  TYPE = "type"
  # Key naming the sub-kind of a frame.
  SUBTYPE = "subtype"
  # The `type` value of a system frame.
  SYSTEM = "system"
  # The `subtype` value of the frame a session opens with.
  INIT = "init"
  # Key holding the session id in a frame.
  SESSION_ID = "session_id"
  # The `type` value of the first model reply, which ends the session's start-up entries.
  ASSISTANT = "assistant"
  # Key holding an entry's attachment.
  ATTACHMENT = "attachment"
  # The `type` value of the attachment that lists the loaded instruction files.
  INSTRUCTIONS = "instructions"
  # Key holding the list of loaded instruction files.
  FILES = "files"
  # Key holding one loaded file's path.
  PATH = "path"
  # Key holding the plugins a session loaded, in its opening frame.
  PLUGINS = "plugins"
  # Key holding one loaded plugin's name.
  NAME = "name"


# ----------------------------------------------------------------------------------------
class Level:
  """
  Severity labels for a static-check finding.

  Attributes:
    INFO: An informational note that does not affect the verdict.
    WARN: A soft finding (e.g. an unrecognized model tier) that does not fail the expert.
    FAIL: A hard finding that fails the expert's verdict.
  """

  # An informational note that does not affect the verdict.
  INFO = "info"
  # A soft finding (e.g. an unrecognized model tier) that does not fail the expert.
  WARN = "warn"
  # A hard finding that fails the expert's verdict.
  FAIL = "fail"


# ----------------------------------------------------------------------------------------
class ServerStatus:
  """
  Per-server MCP-init classifications parsed from the probe debug log.

  Attributes:
    CONNECTED: The server completed MCP initialization successfully.
    TIMED_OUT: The server did not initialize within the MCP timeout.
    AUTH_REQUIRED: The server needs interactive authentication / login.
    SPAWN_FAILED: The server's launcher command could not be spawned.
    PENDING_APPROVAL: The server's config is awaiting operator approval.
    UNKNOWN: The server's init outcome could not be recognized from the log.
  """

  # The server completed MCP initialization successfully.
  CONNECTED = "connected"
  # The server did not initialize within the MCP timeout.
  TIMED_OUT = "timed-out"
  # The server needs interactive authentication / login.
  AUTH_REQUIRED = "auth-required"
  # The server's launcher command could not be spawned.
  SPAWN_FAILED = "spawn-failed"
  # The server's config is awaiting operator approval.
  PENDING_APPROVAL = "pending-approval"
  # The server's init outcome could not be recognized from the log.
  UNKNOWN = "unknown"


# ----------------------------------------------------------------------------------------
class ResultKey:
  """
  Field names in the verdict document, the per-expert result, and its nested finding / server / fix dicts.

  Attributes:
    EXPERTS: The per-expert result list of the verdict document.
    SUMMARY: The one-line headline of the verdict document.
    NAME: The expert or server name.
    ROUTINE: The routine whose provider and model the launch takes, or null for the expert's own.
    STATIC: The static-check finding list.
    DYNAMIC: The dynamic-probe result block, or null when the probe was skipped.
    SETTING_SOURCES: The effective `--setting-sources` scopes the spawn will pass.
    VERDICT: The `ok` / `fail` verdict for the expert.
    FIXES: The proposed-fix list for a failing expert.
    REPO: The repository-level finding list, shared by every expert in the checkout.
    LEVEL: The severity of a static finding.
    MESSAGE: The human-readable text of a static finding.
    EXIT: The probe subprocess exit code.
    DURATION_S: The probe wall duration in seconds.
    TIMED_OUT: Whether the probe hit the wall timeout.
    SPAWN_ERROR: Why the probe subprocess could not be spawned, or null when it ran.
    AGENT_RESOLVED: Whether the probe resolved the agent (vs. the default assistant).
    SERVERS: The per-server classification list of the probe.
    BEST_EFFORT_PLUGIN_DIRS: Whether plugin-dir resolution was left best-effort.
    MISSING_PLUGINS: The plugins the expert needs that the probe session did not load, or null when that could not
      be read.
    PROJECT_INSTRUCTIONS_LEAKED: Whether the probe loaded the project's operator instructions although the project
      carries expert ones, or null when the project has none or that could not be read.
    USER_INSTRUCTIONS_LEAKED: Whether the probe loaded the operator's user-scope `CLAUDE.md` or Claude Code's
      per-project memory file although the expert does not opt into the user scope, or null when that could not be
      read or the expert opts in.
    STATUS: A server's MCP-init status.
    DETAIL: A short human-readable detail line.
    KIND: The fix-proposal kind.
    TARGET: The fix-proposal target locator.
    ACTION: The fix-proposal action description.
    SKIPPED: The reason token when the probe was deliberately not run.
  """

  # The per-expert result list of the verdict document.
  EXPERTS = "experts"
  # The one-line headline of the verdict document.
  SUMMARY = "summary"
  # The expert or server name.
  NAME = "name"
  ROUTINE = "routine"
  # The static-check finding list.
  STATIC = "static"
  # The dynamic-probe result block, or null when the probe was skipped.
  DYNAMIC = "dynamic"
  # The effective `--setting-sources` scopes the spawn will pass.
  SETTING_SOURCES = "setting_sources"
  # The `ok` / `fail` verdict for the expert.
  VERDICT = "verdict"
  # The proposed-fix list for a failing expert.
  FIXES = "fixes"
  # The repository-level finding list, shared by every expert in the checkout.
  REPO = "repo"
  # The severity of a static finding.
  LEVEL = "level"
  # The human-readable text of a static finding.
  MESSAGE = "message"
  # The probe subprocess exit code.
  EXIT = "exit"
  # The probe wall duration in seconds.
  DURATION_S = "duration_s"
  # Whether the probe hit the wall timeout.
  TIMED_OUT = "timed_out"
  # Why the probe subprocess could not be spawned, or null when it ran.
  SPAWN_ERROR = "spawn_error"
  # Whether the probe resolved the agent (vs. the default assistant).
  AGENT_RESOLVED = "agent_resolved"
  # The per-server classification list of the probe.
  SERVERS = "servers"
  # Whether plugin-dir resolution was left best-effort.
  BEST_EFFORT_PLUGIN_DIRS = "best_effort_plugin_dirs"
  # Whether the probe loaded the operator's user-scope `CLAUDE.md` or Claude Code's per-project memory file although
  # the expert does not opt into the user scope, or null when that could not be read or the expert opts in.
  USER_INSTRUCTIONS_LEAKED = "user_instructions_leaked"
  # The plugins the expert needs that the probe session did not load, or null when that could not be read.
  MISSING_PLUGINS = "missing_plugins"
  # Whether the probe loaded the project's operator instructions although the project carries expert ones, or null
  # when the project has none or that could not be read.
  PROJECT_INSTRUCTIONS_LEAKED = "project_instructions_leaked"
  # A server's MCP-init status.
  STATUS = "status"
  # A short human-readable detail line.
  DETAIL = "detail"
  # The fix-proposal kind.
  KIND = "kind"
  # The fix-proposal target locator.
  TARGET = "target"
  # The fix-proposal action description.
  ACTION = "action"
  # The reason token when the probe was deliberately not run.
  SKIPPED = "skipped"


# ----------------------------------------------------------------------------------------
class Verdict:
  """
  Verdict labels for a single expert.

  Attributes:
    OK: The expert is launchable with the current config.
    FAIL: The expert has a hard static failure or a failed launch probe.
  """

  # The expert is launchable with the current config.
  OK = "ok"
  # The expert has a hard static failure or a failed launch probe.
  FAIL = "fail"


# ----------------------------------------------------------------------------------------
class FixKind:
  """
  Proposal kinds the skill maps to a confirm-then-apply flow.

  Attributes:
    DROP_MCP_SERVER: Remove an offending server from the expert's mcp_config.
    MCP_LOGIN: Authenticate a server manually (cannot be auto-fixed).
    FIX_PATH: Correct or remove a bad mcp_config path.
    PIN_MODEL: Pin a model tier for an expert that resolves no explicit model.
  """

  # Remove an offending server from the expert's mcp_config.
  DROP_MCP_SERVER = "drop-mcp-server"
  # Authenticate a server manually (cannot be auto-fixed).
  MCP_LOGIN = "mcp-login"
  # Correct or remove a bad mcp_config path.
  FIX_PATH = "fix-path"
  # Pin a model tier for an expert that resolves no explicit model.
  PIN_MODEL = "pin-model"


# Prefix of the finding message emitted when a declared mcp_config path is absent on disk.
_MSG_PATH_MISSING = "mcp_config path does not exist"
# Prefix of the finding message emitted when a declared mcp_config path is present but not JSON.
_MSG_PATH_UNPARSABLE = "mcp_config path does not parse as JSON"
# Substrings that fingerprint a static finding as a bad mcp_config path (drives fix-path).
_BAD_PATH_MARKERS = (_MSG_PATH_MISSING, _MSG_PATH_UNPARSABLE)
# The finding message emitted when no explicit model resolves for the expert (drives pin-model).
_MSG_UNPINNED_MODEL = "no explicit model resolves (spawn would inherit the CLI default)"
# The finding message emitted when the agent reference is missing entirely.
_MSG_MISSING_AGENT = "missing 'agent' reference (spawn would fall back to the default assistant)"
# Prefix of the finding message emitted when the agent reference does not resolve.
_MSG_AGENT_UNRESOLVED = "agent ref does not resolve"
# Prefix of the finding message emitted when a plugin the expert lists cannot reach its jobs.
_MSG_PLUGIN_UNAVAILABLE = "the expert's `plugins` list names"
# Substrings that fingerprint the agent-unresolved static findings (gates the probe).
_AGENT_UNRESOLVED_MARKERS = (_MSG_AGENT_UNRESOLVED, _MSG_MISSING_AGENT)
# Prefix of the probe's spawn-error message when the CLI binary cannot be started at all.
_MSG_PROBE_UNSPAWNABLE = "probe could not spawn the CLI binary"

# Server statuses that make a spawn's verdict `fail` when any declared server hits them.
_BAD_STATUSES = frozenset({
  ServerStatus.TIMED_OUT, ServerStatus.AUTH_REQUIRED, ServerStatus.SPAWN_FAILED, ServerStatus.PENDING_APPROVAL,
})

# Ordered (marker-tuple, status, detail) rules for classifying a server's init
# outcome from the debug log. Severe outcomes are listed first so a later
# "connected" line cannot mask an earlier failure. Markers are lowercased
# substrings of the real `claude --debug mcp` output.
_CLASSIFY_RULES: tuple[tuple[tuple[str, ...], str, str], ...] = (
  (("timed out", "timeout", "terminal connection error", "failed to connect"),
   ServerStatus.TIMED_OUT, "server timed out during MCP init"),
  (("enoent", "command not found", "no such file"),
   ServerStatus.SPAWN_FAILED, "server command failed to spawn (ENOENT / not found)"),
  (("needs authentication", "unauthorized", "oauth", "401", "requires auth"),
   ServerStatus.AUTH_REQUIRED, "server requires authentication / login"),
  (("pending approval", "pending", "approve"),
   ServerStatus.PENDING_APPROVAL, "server config pending approval"),
  (("successfully connected", "connection established", "initialized", "ready"),
   ServerStatus.CONNECTED, ""),
)


def _resolve_settings_path(repo: Path) -> Path:
  """
  Resolve the tracked settings-file path for a repository.

  Args:
    repo: Repository root whose `lazy.settings.json` is consulted.

  Returns:
    Path to `<repo>/.claude/lazy.settings.json`.
  """
  return Path(repo) / SettingsFile.REL


def collect_target_experts(repo: Path) -> list[str]:
  """
  Enumerate the experts every expert-shape routine dispatches.

  The result names every expert an expert-dispatching routine can launch, each once; a
  command-shape routine contributes nothing.

  Guarantees:
    - Each expert appears once, in the order its first dispatching routine is declared.

  Notes:
    - Reads `lazy.settings.json` and its local overlay from disk.

  Args:
    repo: Repository root whose settings are read.

  Returns:
    The de-duplicated expert names, in first-seen order.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """
  seen: list[str] = []

  # Contract:
  # Each expert appears exactly once, in the order its first dispatching routine is declared;
  # the preflight evaluates and renders the targets in that order.

  # walk every routine, keeping the first mention of each expert
  for cfg in load_section(_resolve_settings_path(repo), SettingsKey.ROUTINES).values():
    # guard: skip the _version sentinel and any non-dict routine value
    if not isinstance(cfg, dict):
      continue

    # guard: only expert-dispatching routine types name an expert to validate
    if cfg.get(RoutineKey.TYPE, _DEFAULT_ROUTINE_TYPE) not in _EXPERT_ROUTINE_TYPES:
      continue

    # guard: command-shape routine — no expert to validate
    if not (expert := cfg.get(RoutineKey.EXPERT)) or not isinstance(expert, str):
      continue

    # de-dup while preserving first-seen order
    if expert not in seen:
      seen.append(expert)

  # the targets in first-seen order
  return seen


def _collect_bindings(repo: Path, expert: str) -> list[str]:
  """
  Name the routines that launch an expert differently from its own settings and from one another.

  A launch differs by its provider or its model. Routines that ask for the same launch are named once.

  Args:
    repo: Repository root whose settings are read.
    expert: Bare local expert name.

  Returns:
    The first routine of each differing launch, in declaration order; empty for an unregistered expert.

  Raises:
    ValueError: If a settings file is not valid JSON or not a JSON object.
    OSError: If a settings file exists and cannot be read.
  """
  settings = _resolve_settings_path(repo)
  entry = load_section(settings, SettingsKey.EXPERTS).get(expert)

  # guard: an unregistered expert has nothing a routine could bind
  if not isinstance(entry, dict):
    return []
  routines = load_section(settings, SettingsKey.ROUTINES)

  # Domain(runtime.preflight):
  # # One check per way an expert is launched
  # A routine may send the expert it dispatches to a provider or a model of its own, so one expert may be launched
  # in several ways, and one of them may be broken while the others work. The expert is checked as its own settings
  # launch it, and once more for every different provider and model its routines ask for. Routines that ask for the
  # same launch share one check.

  # the launch of the expert's own settings is checked anyway, so only the differing ones are named
  seen = [ ( find_provider_name(entry), entry.get(JobConfigKey.MODEL) ) ]
  found: list[str] = []
  for name, cfg in routines.items():
    # guard: not a routine that dispatches this expert
    if not isinstance(cfg, dict) or cfg.get(RoutineKey.EXPERT) != expert:
      continue
    bound = bind_routine(routines, entry, name)
    launch = ( find_provider_name(bound), bound.get(JobConfigKey.MODEL) )
    if launch not in seen:
      seen.append(launch)
      found.append(name)
  return found


def _collect_routine_protocols(repo: Path, expert: str) -> list[str]:
  """
  Collect the protocol references any routine attaches when dispatching an expert.

  Protocols live on the routine (via `protocols` or the singular `protocol`), not
  on the expert, so they are gathered across every routine that dispatches this
  expert and de-duplicated.

  Notes:
    - Reads `lazy.settings.json` and its local overlay from disk.

  Args:
    repo: Repository root whose settings are read.
    expert: Expert name whose dispatching routines are scanned.

  Returns:
    The de-duplicated protocol references, in first-seen order, a routine's list before its singular key.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """
  out: list[str] = []

  # walk every routine that dispatches this expert, merging its references in declaration order
  for cfg in load_section(_resolve_settings_path(repo), SettingsKey.ROUTINES).values():
    # guard: skip the _version sentinel and any non-dict routine value
    if not isinstance(cfg, dict):
      continue

    # guard: routine does not name a string expert
    if not isinstance(routine_expert := cfg.get(RoutineKey.EXPERT), str):
      continue

    # guard: routine dispatches a different expert
    if routine_expert != expert:
      continue

    # the plural list contributes every non-empty string reference not seen yet
    if isinstance(refs := cfg.get(RoutineKey.PROTOCOLS), list):
      for ref in refs:
        if isinstance(ref, str) and ref and ref not in out:
          out.append(ref)

    # the singular key is merged after the list so a routine may carry either or both
    if isinstance(single := cfg.get(_ROUTINE_PROTOCOL_SINGULAR), str) and single and single not in out:
      out.append(single)

  # the references in first-seen order
  return out


def _inbox_dir_checks(repo: Path, expert: str) -> list[dict]:
  """
  Validate that every declared inbox this expert is dispatched from resolves on disk.

  An inbox routine whose directory is declared as externally sourced but absent or dangling
  cannot dispatch anything, so the expert behind it is not launchable in this checkout. An
  inbox that is simply not created yet is left alone — only a declared path is an error.

  Notes:
    - Reads `lazy.settings.json` and its local overlay from disk, and resolves each declared
      inbox against the filesystem.

  Args:
    repo: Repository root whose routine registry and declaration are read.
    expert: Expert name whose dispatching routines are scanned.

  Returns:
    One `fail` finding per unresolvable declared inbox; empty when every one resolves.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """
  findings: list[dict] = []

  # every inbox routine dispatching this expert must reach its directory
  for name, cfg in load_section(_resolve_settings_path(repo), SettingsKey.ROUTINES).items():
    # guard: skip the _version sentinel and any non-dict routine value
    if not isinstance(cfg, dict):
      continue

    # guard: only an inbox routine has a directory to resolve
    if cfg.get(RoutineKey.TYPE) != RoutineType.INBOX:
      continue

    # guard: routine does not name a string expert
    if not isinstance(routine_expert := cfg.get(RoutineKey.EXPERT), str):
      continue

    # guard: routine dispatches a different expert
    if routine_expert != expert:
      continue

    # guard: a routine without a string inbox path is caught by schema validation, not here
    if not isinstance(rel := cfg.get(RoutineKey.INBOX_DIR), str) or not rel:
      continue

    # guard: the inbox resolves — nothing to report
    if (repo / rel).exists():
      continue

    # guard: an undeclared inbox may simply not be created yet
    if not is_declared(repo, rel):
      continue

    # a declared inbox that is absent means the external directory never reached this checkout
    findings.append(_build_finding(
      Level.FAIL,
      f"routine '{name}' inbox_dir '{rel}' does not resolve — the declared external "
      f"directory is missing or dangling in this checkout",
    ))

  # one finding per unreachable declared inbox
  return findings


def _repo_checks(repo: Path) -> list[dict]:
  """
  Validate the checkout-level conditions that make a launch harmful or broken.

  Launchability is not only a property of one expert's config: a checkout whose inbox is already
  driven by another daemon on this host dispatches every file twice, a checkout whose sandbox
  allowlist does not record a location its rebuild would grant fails every write there silently,
  and a checkout whose Claude settings files carry gated directories breaks every spawn that loads
  them. These conditions apply to every expert dispatched from this checkout, so they belong in the
  same verdict document rather than in any one expert's per-expert findings.

  Args:
    repo: Repository root whose inbox ownership, sandbox scope, and Claude settings files are read.

  Returns:
    One `fail` finding per contested inbox, one `fail` when sandbox keys are declared with no
    sandbox file to carry them, one `warn` per sandbox key on which the file and the declaration
    disagree, one `fail` when the sandbox's unsandboxed-retry switch is not recorded closed,
    one `fail` per uncovered sandbox write location, plus one `warn` per uncovered sandbox read
    location, one `fail` when the daemon checkout does not turn plugin auto-update off and one per tracked key
    that forces it on, one `fail` per gated `permissions.additionalDirectories` entry in the tracked
    `.claude/settings.json`, one `warn` per gated entry in `.claude/settings.local.json`, and one
    `fail` per settings file that does not parse, one `fail` for a malformed `models` block, and one `warn`
    for a `providers` entry under the reserved name `claude`, and one `fail` per routine whose command may not run;
    empty when the checkout owns every inbox it
    scans, its sandbox scope matches its declaration and covers everything it grants with the retry closed
    (or records no scope and declares none, or confinement off), its settings files carry no gated entry,
    and its `models` block and providers registry are sound.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """
  # a contested inbox is a hard finding on its own; the sandbox audit and the settings-scope
  # audit add their own rows after it
  return [
    _build_finding(Level.FAIL, f"inbox ownership: {finding[InboxGuardKey.DETAIL]}")
    for finding in check_inbox_collision(repo)
  ] + _sandbox_checks(repo) + _autoupdate_checks(repo) + _settings_scope_checks(repo) \
    + _checkout_limit_checks(repo) + _experts_file_checks(repo) + _routine_command_checks(repo)


def _routine_command_checks(repo: Path) -> list[dict]:
  """
  Report the routines whose command may not run.

  Args:
    repo: Root of the checkout whose routines are judged.

  Returns:
    One `fail` finding per refused routine.

  Raises:
    ValueError: If a settings file is not valid JSON or not a JSON object.
    OSError: If a settings file cannot be read.
  """

  routines = load_section(repo / SettingsFile.REL, SettingsKey.ROUTINES)
  gate = RoutineCommandGate(repo = repo)

  # an entry that is no object is the routine validator's finding
  refusals = [
    gate.find_refusal(name, cfg) for name, cfg in routines.items()
    if isinstance(cfg, dict)
  ]
  return [ _build_finding(Level.FAIL, refusal) for refusal in refusals if refusal is not None ]


def _read_settings_doc(path: Path) -> tuple[object, str | None]:
  """
  Parse one Claude settings file.

  Args:
    path: Absolute path of the settings file.

  Returns:
    The parsed document and `None`, or `None` and the parse error text when the file is not
    valid JSON or cannot be read.
  """
  try:
    return json.loads(path.read_text(encoding = "utf-8")), None
  except (OSError, json.JSONDecodeError) as error:
    return None, str(error)


def _settings_scope_checks(repo: Path) -> list[dict]:
  """
  Validate the checkout's Claude settings files for directories a background spawn cannot load.

  Flags every `permissions.additionalDirectories` entry under a macOS TCC-gated location.
  An entry in the tracked project file fails, an entry in the local overlay only warns, and
  a file that does not parse fails outright.

  Args:
    repo: Repository root whose `.claude/settings.json` and `.claude/settings.local.json` are read.

  Returns:
    One `fail` per gated entry in the tracked file, one `warn` per gated entry in the local
    overlay, one `fail` per unparsable file; empty when both files are absent or clean.
  """

  # Domain(runtime.preflight):
  # # Extra directories under macOS-protected locations block a background spawn
  # A directory granted to the agent as an extra working directory may sit under a location macOS guards with
  # its privacy consent: Downloads, Desktop, Documents, iCloud Drive, or a mounted volume under /Volumes.
  # A spawn launched by the supervisor has no one at a screen, so on startup it stops at the consent prompt
  # that only an interactive session can answer, and the job never begins. Where the entry lives decides
  # whose problem it is. The tracked project settings are shared with the operator, who alone can remove the
  # entry, so an entry there fails the checkout. The gitignored local overlay only warns, because the
  # runtime strips such an entry before every spawn and the spawn never sees it. A settings file that does
  # not parse fails as well, since every spawn loads it and would start with no valid settings to read.

  findings: list[dict] = []
  for rel, level, remedy in (
    (ClaudeSettingsFile.PROJECT, Level.FAIL,
     "remove it from the tracked file — a background spawn cannot answer the consent prompt"),
    (ClaudeSettingsFile.LOCAL, Level.WARN, "the pump strips it before each spawn"),
  ):
    path = repo / rel

    # guard: an absent file loads nothing
    if not path.is_file():
      continue

    # a file that does not parse is a hard finding of its own; a parsed one is scanned for entries
    doc, error = _read_settings_doc(path)
    if error is not None:
      findings.append(_build_finding(Level.FAIL, f"{path} is not valid JSON ({error}) — the spawn loads it"))
      continue
    findings.extend(
      _build_finding(level, f"permissions.additionalDirectories entry '{entry}' in {rel} is under a "
                            f"macOS TCC-gated location; {remedy}")
      for entry in filter_tcc_protected(get_additional_dirs(doc))
    )
  return findings


def _user_scope_checks() -> list[dict]:
  """
  Validate the operator's user-scope Claude settings for directories a background spawn cannot load.

  Returns:
    One `fail` per gated `permissions.additionalDirectories` entry in `~/.claude/settings.json`,
    one `fail` when that file is not valid JSON; empty when the file is absent or clean.
  """

  # Domain(runtime.preflight):
  # # The operator's own settings reach a spawn only through the user setting source
  # The operator's personal settings file in their home directory is not part of the checkout. It reaches an
  # expert spawn only when that expert declares the user setting source, and an expert that does not declare it
  # never reads the file. When the expert does declare it, an extra working directory listed there under a
  # macOS-protected location blocks the background spawn at startup on the same consent prompt that nobody can
  # answer, exactly as an entry in the project file does. Unlike the local overlay, nothing in the runtime
  # strips the operator's own file, so such an entry is never softened to a warning: it always fails the
  # expert. The operator resolves it either by dropping the user setting source from the expert or by removing
  # the entry. A personal settings file that does not parse fails the same way, because the spawn loads it.

  path = Path(ClaudeSettingsFile.USER).expanduser()

  # guard: no user settings — the scope loads nothing
  if not path.is_file():
    return []

  # a parsed file is scanned for entries
  doc, error = _read_settings_doc(path)

  # guard: a file that does not parse is a hard finding of its own
  if error is not None:
    return [ _build_finding(Level.FAIL, f"{path} is not valid JSON ({error}) — the user scope loads it") ]
  return [
    _build_finding(Level.FAIL, f"user-scope permissions.additionalDirectories entry '{entry}' in {path} is "
                               f"under a macOS TCC-gated location — drop `user` from setting_sources or remove "
                               f"the entry; a background spawn cannot answer the consent prompt")
    for entry in filter_tcc_protected(get_additional_dirs(doc))
  ]


def _build_closed_finding(record: dict[str, str]) -> dict:
  """
  Build the finding for one link or declared directory that opens nothing to jobs.

  Args:
    record: The place's record, keyed by `ClosedLinkKey`.

  Returns:
    An `info` finding for a link nobody declared, a `fail` one for a directory jobs were meant to write.
  """
  where = f"{record[ClosedLinkKey.PATH]} -> {record[ClosedLinkKey.TARGET]}"

  # a link nobody declared is usually one no job writes through, such as a virtual environment
  if record[ClosedLinkKey.KIND] == ClosedLinkKind.LINK:
    return _build_finding(Level.INFO, f"link {where} opens nothing to jobs; {record[ClosedLinkKey.REMEDY]}")
  return _build_finding(Level.FAIL, f"jobs cannot write {where}: a job could have declared or redirected it, so "
                                    f"only the operator opens it; {record[ClosedLinkKey.REMEDY]}")


def _sandbox_checks(repo: Path) -> list[dict]:
  """
  Validate that the sandbox scope of a checkout records what a rebuild from its sources would
  grant and what its settings declare.

  A confined spawn is checked against the location the operating system resolves, so a
  location the file does not record — the daemon write root, a path the local overlay names,
  or an external directory it confirms — permits nothing: every write lands as
  `Operation not permitted` and every job dispatched into that directory fails, one after
  another, with nothing in the config looking wrong. A checkout with no
  sandbox file spawns unconfined and has nothing to report — unless its settings declare
  sandbox keys, which then reach no spawn at all.

  Args:
    repo: Repository root whose recorded sandbox scope and declared sandbox settings are read.

  Returns:
    One `fail` finding when sandbox keys are declared but no file records them, one `warn` per
    sandbox key on which the file and the declaration disagree, one `fail` when the unsandboxed-retry switch is
    not recorded closed, one `fail` per write location a rebuild would grant that the file does not record, one
    `warn` per such read location, one `fail` per declared or granted directory kept closed to jobs and one
    `info` per other link that opens nothing; empty when the recorded scope holds everything a rebuild grants with
    the retry closed, nothing drifts and nothing is reported closed, when confinement is recorded as off, or when
    nothing is recorded or declared.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
    ValueError: If the local overlay's top level is not a JSON object.
  """
  result = audit(repo)

  # every finding ends with the same remedy — recording the scope again
  remedy = f"run `lazycortex-core sandbox-sync --repo-root {repo}` to record it"

  # guard: no sandbox file — spawns run unconfined, so no allowlist can be short; a declaration
  # with no file to carry it is the one thing left to report
  if not result[SandboxSyncKey.PRESENT]:
    return [] if not result[SandboxSyncKey.DRIFT] else [
      _build_finding(Level.FAIL, f"sandbox settings are declared ({', '.join(result[SandboxSyncKey.DRIFT])}) "
                                 f"but no sandbox file records them, so no spawn is confined by them; {remedy}")
    ]

  # guard: confinement recorded as off — the allowlist grants nothing and denies nothing
  if result[SandboxSyncKey.ENABLED] is False:
    return []

  # a key the file and the declaration disagree on reaches the next spawn only once re-derived; the
  # pump does that on its own, so the finding is a warning rather than a failure
  drift = [
    _build_finding(Level.WARN, f"sandbox `{key}` differs between the settings' sandbox section and the sandbox "
                               f"file — the next spawn re-derives the file; {remedy}")
    for key in result[SandboxSyncKey.DRIFT]
  ]

  # the retry hatch is a finding whenever it is not recorded closed — Claude Code defaults it to open, and only the
  # local overlay can have opened it;
  # then one finding per write location and one per read location the file lacks
  return drift + ([] if result[SandboxSyncKey.ALLOW_UNSANDBOXED] is False else [
    _build_finding(Level.FAIL, f"sandbox {SandboxKey.ALLOW_UNSANDBOXED} is not recorded as false — a command the "
                               f"sandbox blocks is retried unsandboxed and only meets the permission check, so a "
                               f"confined spawn can still write outside its scope on the second try; the switch is "
                               f"read only from `.claude/lazy.settings.local.json`, so drop a `true` there, then "
                               f"{remedy}")
  ]) + [
    _build_finding(Level.FAIL, f"sandbox allowWrite does not record '{location}', which its sources grant — a "
                               f"confined spawn is checked against the resolved path, so every write there fails; "
                               f"{remedy}")
    for location in result[SandboxSyncKey.MISSING_WRITE]
  ] + [
    _build_finding(Level.WARN, f"sandbox allowRead does not record '{location}', which its sources grant — a "
                               f"confined spawn cannot read there; {remedy}")
    for location in result[SandboxSyncKey.MISSING_READ]
  ] + [ _build_closed_finding(record) for record in result[SandboxSyncKey.CLOSED_LINKS] ]


def _autoupdate_checks(repo: Path) -> list[dict]:
  """
  Validate that the daemon checkout turns Claude Code's plugin auto-update off.

  Args:
    repo: Repository root whose Claude settings files are read.

  Returns:
    One `fail` finding when the daemon checkout's local settings miss a lock key or cannot be read as a JSON
    object, and one `fail` per key of the tracked project settings that forces plugin updates back on; empty
    outside the daemon checkout and when the lock is in place.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` is not valid JSON.
  """

  # Domain(runtime.preflight):
  # # A daemon checkout that would update its own plugins fails
  # The daemon checkout takes new plugin versions only through rollout, yet every job is a session that updates
  # plugins on its own when it starts unless the checkout's local settings turn that off. A daemon checkout whose
  # local settings leave updating on, or cannot be read to tell, fails. The remedy writes the missing settings and
  # nothing else; the runtime writes the same settings before every job, so the finding marks the gap until the
  # next job. A switch in the shared project settings that forces plugin updates back on fails on its own: only the
  # operator may remove it there. Any checkout the daemon does not run in is never judged.

  lock = AutoUpdateLock(repo = repo)

  # guard: outside the daemon checkout the lock is not owed
  if not lock.is_daemon_checkout():
    return []

  # every finding the lock can repair ends with the same remedy
  remedy = f"run `lazycortex-core autoupdate-lock --repo-root {repo}` to write it"

  # guard: a settings file that cannot be read as a JSON object leaves the lock unknown
  try:
    result = lock.check()
  except (ValueError, OSError) as error:
    return [ _build_finding(Level.FAIL, f"plugin auto-update lock cannot be checked ({error}); fix the file, then "
                                        f"{remedy}") ]

  # one finding for the keys the lock can write, one per tracked key only the operator can remove
  missing = [ str(key) for key in _as_list(result[LockReportKey.MISSING]) ]
  return ([] if not missing else [
    _build_finding(Level.FAIL, f"plugin auto-update is not turned off in the daemon checkout — "
                               f"{lock.local_path} misses {', '.join(missing)}, so a job session can update "
                               f"plugins under the running daemon; {remedy}")
  ]) + [
    _build_finding(Level.FAIL, f"the tracked {ClaudeSettingsFile.PROJECT} sets {key}, which forces plugin "
                               f"auto-update on in the daemon checkout — remove it there; the local settings "
                               f"cannot override it")
    for key in _as_list(result[LockReportKey.UNFIXABLE])
  ]


# waiver: `object` is the honest type — the value is a field of a JSON-shaped report, narrowed with isinstance inside
def _as_list(value: object) -> list[object]:
  """
  Read one list field of a JSON-shaped report.

  Args:
    value: The field as the report holds it.

  Returns:
    The list, or an empty list when the field holds anything else.
  """
  return value if isinstance(value, list) else []


def _build_finding(level: str, message: str) -> dict:
  """
  Build one static-check finding dict.

  Args:
    level: Severity label from `Level`.
    message: Human-readable description of the finding.

  Returns:
    A `{level, message}` finding dict.
  """
  return { ResultKey.LEVEL: level, ResultKey.MESSAGE: message }


def _has_unresolved_agent(findings: list[dict]) -> bool:
  """
  Report whether a finding list records a missing or unresolvable agent reference.

  Args:
    findings: Static-check finding dicts for one expert.

  Returns:
    True when any finding's message carries an agent-unresolved marker.
  """
  return any(
    any(marker in finding.get(ResultKey.MESSAGE, "") for marker in _AGENT_UNRESOLVED_MARKERS) for finding in findings
  )


def _static_checks(repo: Path, expert: str, entry: dict | None) -> list[dict]:
  """
  Run the no-spawn validation checks for one expert.

  Answers whether the expert's configuration is statically sound, using only what is on disk and
  launching nothing. A missing or unresolvable required reference and an unresolved model are
  reported as `fail`. An explicit model outside the four tier aliases is a `fail` for an expert
  bound to a provider, matching the refusal dispatch raises, and a soft `warn` for an expert
  without one. A provider the dispatch would refuse, or an account the pump could not use, is a `fail` too. A
  declared queue `priority` that is not an integer is reported as a `warn`. The findings of the
  expert's own session-limit checks, a malformed `timeout_sec` or `max_budget_usd`, are reported too; the
  checkout-wide `models` block is left to the checkout-level checks.

  Notes:
    - Reads `lazy.settings.json`, its local overlay, the referenced files and each declared
      `mcp_config` file from disk, plus `~/.claude/settings.json` when the user scope is declared and
      `~/.claude/lazy.settings.json` when the provider names an account; nothing is written.

  Args:
    repo: Repository root whose references and settings are consulted.
    expert: Bare local expert name being validated.
    entry: The `experts[<expert>]` settings block, or `None` when unregistered.

  Returns:
    A list of `{level, message}` finding dicts; empty when every check passed.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """
  findings: list[dict] = []

  # guard: expert not registered in settings — every other check is moot
  if not isinstance(entry, dict):
    findings.append(_build_finding(Level.FAIL, f"expert '{expert}' not found in settings.experts"))
    return findings

  # the agent reference is the spawn's identity — without a resolvable one the spawn
  # silently falls back to the default assistant
  agent_ref = entry.get(JobConfigKey.AGENT)

  # an absent reference fails outright; a present one still has to resolve
  if not agent_ref or not isinstance(agent_ref, str):
    findings.append(_build_finding(Level.FAIL, _MSG_MISSING_AGENT))
  else:
    try:
      # waiver: cross-module reference-category token, not an internal key
      resolve(agent_ref, category = "agents", repo = repo)
    except ReferenceError as error:
      findings.append(_build_finding(Level.FAIL, f"{_MSG_AGENT_UNRESOLVED}: {error}"))

  # an aspect that does not resolve costs the spawn part of its instruction set
  for aspect_ref in (entry.get(JobConfigKey.ASPECTS) or []):
    # guard: skip malformed non-string aspect entries defensively
    if not isinstance(aspect_ref, str) or not aspect_ref:
      continue

    # a well-formed reference still has to resolve to a file
    try:
      # waiver: cross-module reference-category token, not an internal key
      resolve(aspect_ref, category = "aspects", repo = repo)
    except ReferenceError as error:
      findings.append(_build_finding(Level.FAIL, f"aspect ref does not resolve: {error}"))

  # a dispatching routine's protocol must resolve or the expert runs without its contract
  for protocol_ref in _collect_routine_protocols(repo, expert):
    # each reference is resolved on its own so one bad protocol does not hide the next
    try:
      # waiver: cross-module reference-category token, not an internal key
      resolve(protocol_ref, category = "protocols", repo = repo)
    except ReferenceError as error:
      findings.append(_build_finding(Level.FAIL, f"protocol ref does not resolve: {error}"))

  # delegate the two structured settings blocks to their own checkers
  findings.extend(_mcp_config_checks(repo, entry.get(JobConfigKey.MCP_CONFIG)))
  findings.extend(_setting_sources_checks(entry.get(JobConfigKey.SETTING_SOURCES)))
  findings.extend(_validate_plugins(entry.get(JobConfigKey.PLUGINS)))
  findings.extend(_unavailable_plugin_checks(repo, entry))
  findings.extend(_priority_checks(entry))
  findings.extend(_limit_checks(repo, expert))

  # the operator's own settings file reaches a spawn only when the expert opts into the user scope
  # waiver: external Claude Code setting-source scope name, not an internal key
  if "user" in normalize_setting_sources(entry.get(JobConfigKey.SETTING_SOURCES)):
    findings.extend(_user_scope_checks())

  # the provider the dispatch would resolve: a refusal it would raise is a FAIL here too
  model = entry.get(JobConfigKey.MODEL)
  provider_refused = False
  provider = None
  try:
    provider = resolve_expert_provider(repo, entry)
    if provider is not None:
      resolve_account(provider)

  # an accounts file nobody can read keeps the jobs from starting just as a wrong account does
  except ValueError as error:
    provider_refused = True
    findings.append(_build_finding(Level.FAIL, str(error)))

  # on the Claude subscription an unrecognized pin is only a soft warning — the CLI may still accept the alias
  if provider is None and not provider_refused and model and isinstance(model, str) \
      and not _is_known_model(repo, model):
    findings.append(_build_finding(Level.WARN, f"model '{model}' is not a known tier nor present in agent_models"))

  # Domain(runtime.preflight):
  # # Explicit-model invariant for a dispatchable expert
  # Every expert a routine can actually launch must resolve to one explicit model before it counts
  # as launchable — either a model pinned on the expert itself or a tier recorded for its agent
  # elsewhere in settings. An expert with neither is not merely warned about; it fails outright,
  # because a spawn that resolves no explicit model silently inherits whatever model the operator's
  # own CLI happens to default to at that moment, which drifts unnoticed as that personal default
  # changes and produces a launch nobody actually chose.

  # the invariant is checked only once the agent itself is sound — a missing / unresolvable agent
  # is the actionable defect, and a model finding on top of it would double-fail with a misleading
  # pin-model fix — and only when no pin on the expert already settles it; a sound agent reference
  # is always a non-empty string, so it is handed to the resolver as is
  if (not _has_unresolved_agent(findings) and not (model and isinstance(model, str))
      and resolve_agent_model(repo, agent_ref) is None):
    findings.append(_build_finding(
      Level.FAIL,
      f"{_MSG_UNPINNED_MODEL}: set experts.{expert}.model or add an agent_models entry for '{agent_ref}'",
    ))

  # inbox reachability is the last static gate before the caller sees a verdict
  findings.extend(_inbox_dir_checks(repo, expert))
  return findings


# waiver: `object` is the honest type — the value comes from a settings or JSON document as written and is
# narrowed with isinstance inside
def _mcp_config_checks(repo: Path, mcp_config: object) -> list[dict]:
  """
  Validate that each declared `mcp_config` path exists and parses as JSON.

  Notes:
    - Reads each declared config file from disk and parses it; nothing is written.

  Args:
    repo: Repository root that relative config paths resolve against.
    mcp_config: The expert's `mcp_config` value — a path string, a list of them,
      or a falsy value for a hermetic (zero-server) spawn.

  Returns:
    A list of `{level, message}` finding dicts; empty when every path is present
    and valid, or when no MCP config is declared.
  """
  findings: list[dict] = []

  # guard: hermetic spawn — no MCP config to validate
  if not mcp_config:
    return findings

  # guard: mcp_config must be a path string or a list of them
  if not isinstance(mcp_config, (str, list)):
    # waiver: reporting the type name of an arbitrary settings value; type(x).__name__ is the right idiom —
    # no class-system object exists to name it by
    findings.append(_build_finding(
      Level.FAIL, f"mcp_config must be a string or list, got {type(mcp_config).__name__}",
    ))
    return findings

  # every declared path is checked; the first bad one does not hide the rest
  for cfg_path in normalize_mcp_config(mcp_config, repo):
    cfg_file = Path(cfg_path)

    # guard: declared config path is absent on disk
    if not cfg_file.is_file():
      findings.append(_build_finding(Level.FAIL, f"{_MSG_PATH_MISSING}: {cfg_path}"))
      continue

    # a present file still has to parse — the spawn would fail on it otherwise
    try:
      # waiver: stdlib encoding idiom
      json.loads(cfg_file.read_text(encoding = "utf-8"))
    except (OSError, json.JSONDecodeError) as error:
      findings.append(_build_finding(Level.FAIL, f"{_MSG_PATH_UNPARSABLE}: {cfg_path} — {error}"))

  # one finding per bad path
  return findings


# waiver: `object` is the honest type — the value comes from a settings or JSON document as written and is
# narrowed with isinstance inside
def _setting_sources_checks(setting_sources: object) -> list[dict]:
  """
  Flag any declared `setting_sources` value outside the recognized scope set.

  Emits one `warn` per declared value that is not one of `user` / `project` /
  `local` — the normalizer drops those before they reach the spawn, so the flag
  silently narrows unless the operator is told. The effective scopes themselves
  travel as a result field, not a finding, so a well-formed entry stays clean.

  Args:
    setting_sources: The expert's `setting_sources` value — a scope string, a
      list of them, or a falsy value for the hermetic default.

  Returns:
    A list of `{level, message}` finding dicts; empty when every declared scope
    is recognized or none are declared.
  """
  findings: list[dict] = []

  # guard: only a declared string/list can carry an unrecognized scope
  if not isinstance(setting_sources, (str, list)):
    return findings

  # a comma-joined string declares the same scopes a list does
  for source in (setting_sources.split(",") if isinstance(setting_sources, str) else setting_sources):
    # guard: skip non-string / empty entries — normalizer drops them silently
    if not isinstance(source, str) or not source.strip():
      continue

    # an unrecognized scope is dropped by the normalizer, so the operator is told here
    if source.strip().lower() not in VALID_SETTING_SOURCES:
      findings.append(_build_finding(
        Level.WARN, f"setting_sources value '{source}' is not one of user / project / local (dropped)"
      ))

  # one warning per unrecognized scope
  return findings


# waiver: `object` is the honest type — the value comes from a settings or JSON document as written and is
# narrowed with isinstance inside
def _validate_plugins(value: object) -> list[dict]:
  """
  Flag a declared `plugins` value the runtime cannot use as written.

  Args:
    value: The expert's `plugins` value, or None when it declares none.

  Returns:
    One `warn` finding when the value is not a list, or is a list holding an item that is not a non-empty string;
    empty otherwise.
  """

  # guard: no declared list — the job keeps the default set
  if value is None:
    return []

  # a value that is not a list falls back to the default set, so the operator is told it is ignored
  if not isinstance(value, list):
    # waiver: one-off human-facing message
    return [ _build_finding(Level.WARN, "plugins must be a list of plugin names; the value is ignored") ]

  # an item that names no plugin is dropped from the list, so the operator is told
  if any(not isinstance(item, str) or not item for item in value):
    # waiver: one-off human-facing message
    return [ _build_finding(Level.WARN, "plugins carries an item that is not a plugin name; the item is dropped") ]

  # a list of names is clean
  return []


def _unavailable_plugin_checks(repo: Path, entry: dict) -> list[dict]:
  """
  Flag every plugin an expert lists that its jobs cannot load.

  Args:
    repo: Repository root whose settings files are read.
    entry: The `experts[<expert>]` settings block.

  Returns:
    One `fail` finding per listed plugin that is not enabled or not installed, naming the plugin and why; empty
    when every listed plugin is available or when the settings files cannot be read.
  """

  # guard: settings files the pump could not read are a spawn error the probe reports, not a plugin finding
  try:
    unavailable = find_unavailable_plugins(
      repo, os.environ,
      setting_sources = entry.get(JobConfigKey.SETTING_SOURCES), plugins = entry.get(JobConfigKey.PLUGINS),
    )
  except (OSError, ValueError):
    return []

  # each listed plugin the job cannot load is a failure naming the plugin and why
  return [
    _build_finding(Level.FAIL, f"{_MSG_PLUGIN_UNAVAILABLE} `{name}`, which is {reason}; its jobs run without it")
    for name, reason in unavailable.items()
  ]


def _priority_checks(entry: dict) -> list[dict]:
  """
  Flag a declared queue `priority` that is not an integer.

  Args:
    entry: The `experts[<expert>]` settings block.

  Returns:
    A one-item list holding a `warn` finding when the declared priority is not an integer; empty otherwise.
  """

  # guard: no priority declared — the expert sits at the default, nothing to check
  if EXPERT_PRIORITY_KEY not in entry:
    return []

  # an integer is served as written; anything else the pump serves at the default, so the operator is told here
  return [] if is_expert_priority(entry[EXPERT_PRIORITY_KEY]) else [ _build_finding(
    Level.WARN,
    f"priority value {entry[EXPERT_PRIORITY_KEY]!r} is not an integer "
    f"(served at the default {DEFAULT_EXPERT_PRIORITY})",
  ) ]


def _limit_checks(repo: Path, expert: str) -> list[dict]:
  """
  Flag the expert's own session limits that a dispatch or a claim of the expert would refuse.

  The checkout-wide `models` block is judged once per run by the checkout-level checks, never here.

  Args:
    repo: Repository root whose settings hold the limits.
    expert: Bare local expert name being validated.

  Returns:
    A `fail` finding for an expert `timeout_sec` that is not a positive integer and a `fail` finding for a
    malformed expert `max_budget_usd`; empty when none applies or when the `models` block itself is malformed.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """
  findings: list[dict] = []

  # the session time limit, checked as dispatch checks it
  try:
    resolve_session_timeout_sec(repo, expert)
  except SessionTimeoutConfigError as error:
    findings.append(_build_finding(Level.FAIL, str(error)))

  # guard: a malformed `models` block hides the expert's own limit; the checkout-level checks report the block
  try:
    validate(repo)
  except ModelLimitsConfigError:
    return findings

  # the expert's own spend limit, checked as dispatch checks it
  try:
    validate(repo, expert = expert)
  except ModelLimitsConfigError as error:
    findings.append(_build_finding(Level.FAIL, str(error)))
  return findings


def _experts_file_checks(repo: Path) -> list[dict]:
  """
  Flag a project's expert instructions file grown past the size every job request can carry cheaply.

  Args:
    repo: Repository root whose `.claude/EXPERTS.md` is measured.

  Returns:
    One `warn` finding when the file is larger than the threshold; empty when it is smaller or absent.
  """

  # Domain(runtime.preflight):
  # # A large expert instructions file is reported, never refused
  # A project's expert instructions ride in every request of every job of the project, so each extra kilobyte is
  # paid many times a day. A file above four kilobytes is therefore reported as a warning, so the operator sees the
  # cost; the expert still launches, because a long file is a cost, not a fault.

  # guard: an absent or unreadable file has no size to judge
  try:
    size = (repo / ProjectInstructionFile.EXPERTS).stat().st_size
  except OSError:
    return []

  # the file rides in every request of every job, so its size is reported, never refused
  if size <= _EXPERTS_FILE_WARN_BYTES:
    return []
  return [ _build_finding(
    Level.WARN, f"{ProjectInstructionFile.EXPERTS} is {size} bytes, above {_EXPERTS_FILE_WARN_BYTES}: "
    "every request of every job of this project carries it",
  ) ]


def _checkout_limit_checks(repo: Path) -> list[dict]:
  """
  Flag the checkout-wide spend-limit block and provider registry entries every expert's job would meet.

  Args:
    repo: Repository root whose settings hold the `models` block and whose local settings overlay holds the
      providers registry.

  Returns:
    A `fail` finding for a malformed `models` block and a `warn` finding for a `providers` entry under the
    reserved name `claude`; empty when neither applies.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """
  findings: list[dict] = []

  # the `models` block, checked as the pump checks it before any job is claimed
  try:
    validate(repo)
  except ModelLimitsConfigError as error:
    findings.append(_build_finding(Level.FAIL, str(error)))

  # a registry entry under the subscription's own name can never be reached; the registry check names why
  providers = load_section(_resolve_settings_path(repo), SettingsKey.PROVIDERS)
  if CLAUDE_PROVIDER in providers:
    try:
      validate_entry(CLAUDE_PROVIDER, providers[CLAUDE_PROVIDER])
    except ProviderConfigError as error:
      findings.append(_build_finding(Level.WARN, f"providers.{CLAUDE_PROVIDER}: {error}"))
  return findings


def _is_known_model(repo: Path, model: str) -> bool:
  """
  Return whether a pinned model is a recognized tier or an `agent_models` entry.

  Notes:
    - Reads `lazy.settings.json` and its local overlay from disk unless the value is a
      well-known tier.

  Args:
    repo: Repository root whose `agent_models` section is consulted.
    model: The expert's pinned `model` value.

  Returns:
    True when the value is a known tier or appears as the effective tier of any
    `agent_models` entry (bare pin or seed object); False otherwise.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """
  # guard: value is one of the well-known tiers — accept without reading settings
  if model in _MODEL_TIERS:
    return True

  # any agent_models group naming the value as an effective tier makes it known
  for entries in load_section(_resolve_settings_path(repo), SettingsKey.AGENT_MODELS).values():
    # guard: skip non-dict group values (the _version sentinel, etc.)
    if not isinstance(entries, dict):
      continue

    # unwrap each entry (bare pin or seed object) to its effective tier before comparing;
    # `seeded_from` is bookkeeping and must never make a model count as known
    if any(resolve_agent_model_tier(val) == model for val in entries.values()):
      return True

  # neither a tier nor a recorded model
  return False


# waiver: `object` is the honest type — the value comes from a settings or JSON document as written and is
# narrowed with isinstance inside
def _read_config_servers(repo: Path, mcp_config: object) -> list[str]:
  """
  List the server names declared across an expert's MCP-config files.

  Notes:
    - Reads each declared config file from disk; a missing or unparsable file is skipped, since
      the static check reports it.

  Args:
    repo: Repository root that relative config paths resolve against.
    mcp_config: The expert's `mcp_config` value — a path string, a list, or falsy.

  Returns:
    The declared server names in declaration order, de-duplicated; empty when no
    config is declared or no file parses.
  """
  # guard: hermetic spawn — no servers declared
  if not mcp_config or not isinstance(mcp_config, (str, list)):
    return []

  # collect the server table of every readable config, file by file
  names: list[str] = []
  for cfg_path in normalize_mcp_config(mcp_config, repo):
    cfg_file = Path(cfg_path)

    # guard: unreadable / missing config — static check already flagged it
    if not cfg_file.is_file():
      continue

    # a file that does not parse was flagged by the static check too
    try:
      # waiver: stdlib encoding idiom
      data = json.loads(cfg_file.read_text(encoding = "utf-8"))
    except (OSError, json.JSONDecodeError):
      continue

    # the server table is the only part of the config the probe classifies
    # waiver: external MCP-config JSON field name, not an internal key
    if isinstance(data, dict) and isinstance(servers := data.get("mcpServers"), dict):
      for name in servers:
        if name not in names:
          names.append(name)

  # the names in declaration order
  return names


def _build_probe_env(repo: Path) -> tuple[dict[str, str], bool]:
  """
  Build the environment for a probe spawn, deriving plugin dirs when unset.

  Notes:
    - Reads `LAZYCORTEX_PLUGIN_DIRS` from the process environment; when it is unset, scans the
      checkout's plugin sources and the plugin cache to derive it.
    - Returns a copy of the process environment; the caller's environment is left untouched.

  Args:
    repo: Repository root used to derive plugin dirs when the env handle is absent.

  Returns:
    A tuple of the environment mapping and a flag that is True when plugin-dir
    resolution was left best-effort (no `LAZYCORTEX_PLUGIN_DIRS` in the inherited
    env and none could be derived).
  """
  env = os.environ.copy()

  # a hanging MCP server is dropped after MCP_TIMEOUT instead of eating the wall budget
  # waiver: external Claude Code environment-variable name, not a domain key
  env["MCP_TIMEOUT"] = _MCP_TIMEOUT_MS
  # waiver: external Claude Code environment-variable name, not a domain key
  env["MCP_TOOL_TIMEOUT"] = _MCP_TIMEOUT_MS

  # outside the daemon the plugin-dir list is rebuilt; failing that, the probe runs best-effort
  best_effort = False
  # waiver: environment-variable name, not a domain key
  if not env.get("LAZYCORTEX_PLUGIN_DIRS"):
    derived, resolved = derive_plugin_dirs(repo)
    if derived:
      # waiver: environment-variable name, not a domain key
      env["LAZYCORTEX_PLUGIN_DIRS"] = derived
    best_effort = not resolved
  return env, best_effort


def _resolve_contract_path() -> Path:
  """
  Resolve the absolute path to the expert-runtime contract system prompt.

  Returns:
    Absolute path to `references/lazy-core.expert-runtime-contract.md` under the
    plugin root, so the probe's system-prompt append matches the real spawn.
  """
  # waiver: filesystem path idiom, not a domain constant
  return (Path(__file__).parent.parent / "references" / "lazy-core.expert-runtime-contract.md").resolve()


def _classify_server(debug_text: str, server: str) -> tuple[str, str]:
  """
  Classify one declared MCP server's init outcome from the probe debug log.

  The status reflects the most severe outcome the log records for the server, so a benign line
  later in the transcript never hides an earlier failure.

  Args:
    debug_text: Full text of the probe's `--debug-file` output.
    server: The declared server name to classify.

  Returns:
    A tuple of the status and a short human-readable detail line, empty only when the
    status is `connected`.
  """

  # Domain(runtime.preflight):
  # # Severity-first classification of a probed server
  # A server's declared MCP-init outcome is read by scanning every debug-log line that mentions it
  # against a fixed list of outcome markers ordered from most to least severe, and the first
  # matching outcome wins. The order matters because the log is a running transcript, not a final
  # verdict: a server that failed early can still emit an unrelated benign line — including the
  # words for a successful connection — later in the same run, and reading markers in severity order
  # keeps that later line from masking the real failure underneath it.

  # guard: no debug output captured — cannot classify from the file
  if not debug_text:
    return ServerStatus.UNKNOWN, "no debug output captured"

  # guard: server never mentioned in the debug log — leave it unclassified
  if not (relevant := [ line for line in debug_text.splitlines() if server in line ]):
    return ServerStatus.UNKNOWN, "server not mentioned in debug log"

  # the server's lines are lowercased once and scanned rule by rule, most severe first
  joined = "\n".join(relevant).lower()
  for markers, status, detail in _CLASSIFY_RULES:
    if any(marker in joined for marker in markers):
      return status, detail

  # mentioned, but no rule recognized the outcome
  return ServerStatus.UNKNOWN, "server mentioned but init outcome not recognized"


def _classify_servers(debug_text: str, declared_servers: list[str], *, timed_out: bool) -> list[dict]:
  """
  Classify every declared server for one probe run.

  Args:
    debug_text: Full text of the probe's `--debug-file` output.
    declared_servers: The server names declared in the expert's mcp_config.
    timed_out: Whether the probe hit the wall timeout — makes the log untrustworthy.

  Returns:
    A per-server list of `{name, status, detail}` dicts.
  """
  servers: list[dict] = []
  for name in declared_servers:
    # a wall-timeout means the log cannot be trusted — treat every server as timed-out
    if timed_out:
      servers.append({
        ResultKey.NAME: name, ResultKey.STATUS: ServerStatus.TIMED_OUT,
        ResultKey.DETAIL: "probe wall-timeout — server likely hung at init",
      })
      continue

    # otherwise the log decides per server
    status, detail = _classify_server(debug_text, name)
    servers.append({ ResultKey.NAME: name, ResultKey.STATUS: status, ResultKey.DETAIL: detail })

  # one row per declared server, in declaration order
  return servers


def _parse_probe_init_frame(stdout: str) -> dict | None:
  """
  Read the opening frame of a probe's stream-json output.

  Args:
    stdout: The probe's captured standard output.

  Returns:
    The opening frame, or None when the session never opened.
  """

  # the opening system frame describes the session; every other line is skipped
  for line in stdout.splitlines():
    # guard: a line that is not JSON is no frame
    try:
      frame = json.loads(line)
    except json.JSONDecodeError:
      continue

    # the first opening frame is the session's own
    if isinstance(frame, dict) and frame.get(_SessionKey.TYPE) == _SessionKey.SYSTEM \
        and frame.get(_SessionKey.SUBTYPE) == _SessionKey.INIT:
      return frame

  # no opening frame: the session never started
  return None


def _parse_probe_session_id(stdout: str) -> str | None:
  """
  Read the session id off the opening frame of a probe's stream-json output.

  Args:
    stdout: The probe's captured standard output.

  Returns:
    The session id, or None when no opening frame carries one.
  """

  # guard: a session that never opened has no id
  if (frame := _parse_probe_init_frame(stdout)) is None:
    return None

  # the id is a non-empty string or nothing
  session_id = frame.get(_SessionKey.SESSION_ID)
  return session_id if isinstance(session_id, str) and session_id else None


def _parse_probe_plugins(stdout: str) -> set[str] | None:
  """
  Read the names of the plugins a probe session loaded off its opening frame.

  Args:
    stdout: The probe's captured standard output.

  Returns:
    The loaded plugin names, empty when the frame's list is empty, or None when the session never opened or its
    frame carries no plugin list.
  """

  # the opening frame carries the session's plugin list
  frame = _parse_probe_init_frame(stdout)
  plugins = frame.get(_SessionKey.PLUGINS) if frame is not None else None

  # guard: no plugin list — nothing is known
  if not isinstance(plugins, list):
    return None

  # each entry names one loaded plugin
  return {
    item[_SessionKey.NAME] for item in plugins
    if isinstance(item, dict) and isinstance(item.get(_SessionKey.NAME), str)
  }


def _find_all_missing_plugins(stdout: str, entry: dict, repo: Path) -> list[str] | None:
  """
  List the plugins an expert needs that its probe session did not load.

  Args:
    stdout: The probe's captured standard output.
    entry: The `experts[<expert>]` settings block.
    repo: Repository root the needed plugins are located from.

  Returns:
    The needed plugins the session lacks, sorted; empty when it has them all. The needed plugins are the expert's
    agent plugin, the core plugin, the plugins the expert names and every plugin those depend on. None when the
    session's plugin list could not be read or a needed plugin's manifest could not be read.
  """

  # guard: no plugin list from the session — nothing is known
  if (loaded := _parse_probe_plugins(stdout)) is None:
    return None

  # the expert needs its agent's plugin, the core plugin, every plugin it names and every plugin those depend on
  listed = normalize_plugins(entry.get(JobConfigKey.PLUGINS)) or []
  agent_plugin = parse_agent_plugin(entry.get(JobConfigKey.AGENT) or "")
  seeds = [ CORE_PLUGIN, *([ agent_plugin ] if agent_plugin else []), *listed ]

  # guard: a manifest that cannot be read leaves the needed plugins unknown
  try:
    needed = collect_plugin_closure(seeds, repo)
  except (OSError, ValueError):
    return None
  return sorted(name for name in needed if name not in loaded)


def _read_instruction_files(record: Path) -> list[str] | None:
  """
  List the instruction files a session record says were loaded before the first model reply.

  Args:
    record: The session record file.

  Returns:
    The loaded files' paths as the record spells them, or None when the record cannot be read.
  """

  # guard: an unreadable record proves nothing either way
  try:
    # waiver: stdlib encoding idiom
    lines = record.read_text(
      encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    ).splitlines()
  except OSError:
    return None

  # the start-up entries end at the first model reply; every instructions attachment before it counts
  files: list[str] = []
  for line in lines:
    # guard: a line that is not JSON is no entry
    try:
      entry = json.loads(line)
    except json.JSONDecodeError:
      continue

    # guard: a line that is not an entry carries nothing
    if not isinstance(entry, dict):
      continue

    # the first model reply closes the start-up entries, so the scan stops there
    if entry.get(_SessionKey.TYPE) == _SessionKey.ASSISTANT:
      break

    # an instructions attachment lists the loaded files by path
    attachment = entry.get(_SessionKey.ATTACHMENT)
    if isinstance(attachment, dict) and attachment.get(_SessionKey.TYPE) == _SessionKey.INSTRUCTIONS:
      files.extend(
        item[_SessionKey.PATH] for item in attachment.get(_SessionKey.FILES) or []
        if isinstance(item, dict) and isinstance(item.get(_SessionKey.PATH), str)
      )
  return files


def _read_probe_instruction_files(stdout: str, env: Mapping[str, str]) -> list[str] | None:
  """
  List the instruction files the probe session loaded, from the session record Claude Code kept.

  Args:
    stdout: The probe's captured standard output.
    env: The environment the probe ran with; read for Claude Code's config-directory override.

  Returns:
    The loaded files' paths, or None when the session or its record cannot be found.
  """
  # guard: a probe that never opened a session left no record
  if (session_id := _parse_probe_session_id(stdout)) is None:
    return None

  # the session records live under the user config directory, one folder per project
  projects = resolve_user_instructions_file(env).parent / _SessionKey.PROJECTS_DIR

  # guard: no records directory — nothing to read
  try:
    folders = os.listdir(projects)
  except OSError:
    return None

  # the record sits in the folder of the project the probe ran in, named after the session
  for folder in folders:
    record = projects / folder / f"{session_id}{_SessionKey.RECORD_SUFFIX}"
    if record.is_file():
      return _read_instruction_files(record)

  # no folder holds the session's record
  return None


def _write_probe_prompt(repo: Path, contract_path: Path) -> tuple[Path, str | None]:
  """
  Write the system prompt a probe spawn appends, the way the pump would compose it for a job of this checkout.

  Notes:
    - Writes a temporary file when the checkout carries expert instructions; `_remove_probe_prompt` removes it.
    - A temporary file that could not be filled is removed before the reason is returned.

  Args:
    repo: Repository root the probe runs in.
    contract_path: The expert runtime contract file.

  Returns:
    The prompt file to append and None, or the contract file and the reason when the prompt could not be composed
    or its temporary file could not be written.
  """
  # guard: a prompt that cannot be composed or written is a refusal the pump would meet too
  try:
    text = load_spawn_prompt(contract_path, repo)

    # guard: without expert instructions the contract is the whole prompt, as it is for a job
    if text is None:
      return contract_path, None

    # the composed prompt lands in a temp file a probe removes once the session is over; a failed write
    # removes the file before the failure is reported
    # waiver: temp-file naming idiom, not a domain constant
    handle, path = tempfile.mkstemp(prefix = _PROBE_PROMPT_PREFIX, suffix = ".md")
    try:
      os.write(handle, text.encode("utf-8"))
    except OSError:
      _remove_probe_prompt(Path(path))
      raise
    finally:
      os.close(handle)
  except (OSError, UnicodeDecodeError) as error:
    return contract_path, f"spawn prompt could not be composed: {error}"

  # the written prompt is what the probe appends
  return Path(path), None


def _remove_probe_prompt(path: Path) -> None:
  """
  Remove a prompt file the probe wrote for itself, leaving any other file alone.

  Notes:
    - Deletes the file when its name carries the probe's own prefix; a failed removal is ignored.

  Args:
    path: The prompt file the probe appended.
  """

  # guard: the shipped contract is never the probe's to remove
  if not path.name.startswith(_PROBE_PROMPT_PREFIX):
    return

  # a leftover temp file is harmless, so a failed removal is not reported
  try:
    path.unlink()
  except OSError:
    pass


def _read_and_unlink_debug_file(debug_file: str) -> str:
  """
  Read and then remove a probe's temporary debug-log file.

  Notes:
    - Deletes the file after reading it; a failed removal is ignored and leaves the file to the OS.

  Args:
    debug_file: Path to the `--debug-file` the probe wrote.

  Returns:
    The file's text, or an empty string when it could not be read.
  """
  # an unreadable log is reported as empty, which classifies every server as unknown
  try:
    # waiver: stdlib encoding idiom
    text = Path(debug_file).read_text(encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace")
  except OSError:
    text = ""

  # the temp file is litter once read; a failed unlink leaves it to the OS and never fails the probe
  try:
    os.unlink(debug_file)
  except OSError:
    pass

  # the captured transcript
  return text


def _apply_provider_probe(repo: Path, entry: dict,
                          env: dict[str, str]) -> tuple[str | None, str | None, str | None]:
  """
  Point a provider-bound expert's probe at the endpoint and model its real job would use.

  Notes:
    - Rewrites `env` in place when the provider resolves, its account is usable and its token is found.
    - An account the provider names is read from `~/.claude/lazy.settings.json`.
    - The providers registry and the daemon's token variable name come from the local settings overlay only.

  Args:
    repo: Repository root whose local settings overlay holds the providers registry and whose settings hold the
      agent tiers.
    entry: The `experts[<expert>]` settings block; carries a `provider` key.
    env: Probe spawn environment to rewrite.

  Returns:
    A tuple of the refusal message (or `None` when the probe may spawn; an unusable account is refused too), the
    model the probe runs on, and the name of the provider the probe is bound to (`None` for the Claude
    subscription).

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """
  # guard: a provider the dispatch would refuse leaves nothing to probe
  try:
    provider = resolve_expert_provider(repo, entry)
    if provider is not None:
      resolve_account(provider)

  # an accounts file nobody can read keeps the jobs from starting just as a wrong account does
  except ValueError as error:
    refused_model = entry.get(JobConfigKey.MODEL) or resolve_agent_model(repo, entry.get(JobConfigKey.AGENT))
    return str(error), refused_model, None

  # guard: the Claude subscription needs no endpoint, token or environment rewrite, and pins only its own model
  if provider is None:
    return None, entry.get(JobConfigKey.MODEL), None

  # the job's model: the expert's own pin, else its agent's tier — exactly what dispatch records
  model = entry.get(JobConfigKey.MODEL) or resolve_agent_model(repo, entry.get(JobConfigKey.AGENT))

  # guard: the pump fails the job before the spawn when the token is nowhere to be found
  if (token := resolve_token(provider[ProviderKey.TOKEN_ENV])) is None:
    return (
      f"provider {provider[ProviderKey.NAME]!r}: token variable {provider[ProviderKey.TOKEN_ENV]!r} "
      f"is set neither in the environment nor in ~/.claude/.env"
    ), model, provider[ProviderKey.NAME]

  # the probe's environment becomes the job's: provider endpoint in, operator credentials out
  daemon_token_env = load_section(_resolve_settings_path(repo), SettingsKey.DAEMON).get(DaemonKey.TOKEN_ENV)
  apply_spawn_env(env, provider, token, daemon_token_env = daemon_token_env)
  return None, model, provider[ProviderKey.NAME]


def _record_probe_spend(repo: Path, name: str, model: str | None, stdout: str) -> None:
  """
  Count the money one probe spent against the account of its API provider.

  Best-effort: a count that cannot be made is named on stderr and never fails the probe.

  Notes:
    - Writes to the account's spend ledger; a provider with no account is not counted.

  Args:
    repo: Repository root whose settings declare the provider.
    name: Name of the provider the probe was bound to.
    model: The model the probe ran on, a tier alias, or None.
    stdout: The probe's captured stream-json output.
  """
  # a failed count never fails the probe, but is said aloud
  try:
    provider = resolve_provider(repo, name)
    account = resolve_account(provider)
    if account is not None:
      spend_ledger.record(
        provider[ProviderKey.ACCOUNT], account, stdout, repo = repo, provider = name,
        # waiver: writer self-identification label, not a reusable domain key
        model = provider[ProviderKey.MODELS].get(model, model or ""), source = "preflight-probe")
  except (OSError, ValueError) as error:
    sys.stderr.write(f"spend of provider {name} not recorded: {error}\n")


def _is_provider_held(repo: Path, entry: dict) -> bool:
  """
  Report whether the expert's provider keeps its jobs waiting now.

  A provider that does not resolve, or whose account cannot be used or read, holds nothing, so the probe itself names
  the cause.

  Args:
    repo: Repository root whose settings and stops are judged.
    entry: The `experts[<expert>]` settings block.

  Returns:
    True while the provider's jobs wait.

  Raises:
    ValueError: If a settings file of the checkout is not valid JSON or not a JSON object, or the provider's stop
      boundary is unusable.
    OSError: If the project's settings, its `state.json` or a spend ledger exist and cannot be read.
  """
  # an account that cannot be used or read holds nothing: the probe itself refuses it and names the cause
  try:
    if (provider := resolve_expert_provider(repo, entry)) is not None:
      resolve_account(provider)
  except ValueError:
    return False

  # a provider that does not resolve holds nothing for the same reason
  try:
    return provider_usage.find_resume(repo, find_provider_name(entry)) is not None
  except ProviderConfigError:
    return False


def _run_probe(repo: Path, entry: dict, *, expert: str | None = None, refusal: str | None = None) -> dict:
  """
  Emulate one expert launch and classify its MCP init and agent resolution.

  The probe launches the expert for real with a trivial prompt, on the same command line the
  pump would use, so a broken MCP server or an unresolvable agent surfaces here instead of inside
  a live routine. A hung server is cut off after its init budget, and a spawn that overruns the
  wall budget is reported as timed out rather than failed. A spawn the host refuses outright —
  most often because the `claude` binary is not on PATH — is reported as a spawn error naming the
  binary, with no exit code and the agent unresolved.

  For an expert bound to a provider, the probe runs on the model the job would get and in the
  provider's environment, so it reaches the same endpoint and model as the real job. A provider the
  dispatch would refuse, an account the pump could not use, or a token found nowhere, is reported as a spawn
  error and nothing is launched.

  For a probe that names its expert, the command line carries the same `--max-budget-usd` limit the
  pump would resolve for that expert, provider and model. That model is the one the pump uses: the
  expert's pin, else the tier of its agent; a subscription probe still carries no `--model`. A
  malformed `models` settings block is reported as a spawn error and nothing is launched.

  Notes:
    - Spawns one real `claude` subprocess inside the repository and blocks until it exits or the
      probe wall budget runs out; no subprocess is spawned when the provider is refused or a refusal is given.
    - For a provider-bound expert, the spawn environment carries the provider's endpoint, token and
      tier aliases, with the operator and daemon credentials removed.
    - Writes the MCP debug log to a temporary file and removes it once read, whether or not the
      spawn started.
    - Sets the MCP timeout variables on a copy of the process environment; the caller's environment
      is left untouched.
    - Shares the rate-limit readings the probe's frames carry with the whole host; a failed write is
      reported on stderr and never fails the probe.
    - Counts what the probe spent against the account of its API provider; a failed count is reported on stderr.
    - Reads the repository's sandbox settings file, the project, local and, when the expert opts in, user settings
      files, and the rules directories of the plugins the job leaves out, to compose the settings the probe spawn
      runs with.
    - Reads the session record Claude Code keeps for the probe session under the user config directory.
    - When the checkout carries expert instructions, writes a temporary prompt file for the probe session and
      removes it once the session is over.

  Args:
    repo: Repository root the probe spawn runs inside.
    entry: The `experts[<expert>]` settings block.
    expert: Expert key the probe stands for, used to resolve its session spend limit; `None` probes without a limit.
    refusal: A reason already found to refuse the launch, or `None`; when given, nothing is launched and it is the
      spawn error.

  Returns:
    A dynamic-result dict with `exit`, `duration_s`, `timed_out`, `spawn_error` (the message, or
    `None` when the spawn started; carries the refusal message when one is given or the provider is refused,
    the `models` block is malformed, or the sandbox settings file or a loaded settings file cannot be read or
    parsed),
    `agent_resolved`, a per-server `servers` list, a `best_effort_plugin_dirs` flag,
    `missing_plugins` (the plugins the expert needs that the session did not load; `None` when that is unknown),
    `user_instructions_leaked` (whether the session loaded the operator's user-scope `CLAUDE.md` or Claude Code's
    per-project `MEMORY.md` although the expert does not opt into the user scope; `None` when that is unknown),
    and `project_instructions_leaked` (true when the checkout carries `.claude/EXPERTS.md` and the session loaded
    its `CLAUDE.md`, `.claude/CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md` or `.claude/AGENTS.md`; `None` when there is
    no such file or it is unknown).

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """
  env, best_effort = _build_probe_env(repo)
  mcp_config = entry.get(JobConfigKey.MCP_CONFIG)

  # a provider-bound probe reaches the job's own endpoint and model; a refusal the pump would meet is
  # reported as a spawn error and nothing is launched; a subscription expert keeps its own env and model
  spawn_error, model, provider_name = _apply_provider_probe(repo, entry, env)
  spawn_error = refusal or spawn_error

  # the session spend limit the real spawn of this expert would get; a malformed block is a refusal the pump
  # would meet too, so it is reported as a spawn error and nothing is launched
  max_budget_usd = None
  if expert is not None and spawn_error is None:
    try:
      max_budget_usd = resolve_max_budget_usd(
        repo, expert = expert, provider = provider_name,
        # the limit follows the model the pump resolves, the agent's tier when the expert pins none
        model = model or resolve_agent_model(repo, entry.get(JobConfigKey.AGENT)),
      )
    except ModelLimitsConfigError as error:
      spawn_error = str(error)

  # the spawn settings the pump would write into the job's bundle travel inline: a probe has no bundle; a sandbox
  # file the pump could not read is a refusal it would meet too, so nothing is launched
  settings: dict = {}
  try:
    loaded_settings = load_spawn_settings(
      repo, env, setting_sources = entry.get(JobConfigKey.SETTING_SOURCES),
      agent_ref = entry.get(JobConfigKey.AGENT) or "", plugins = entry.get(JobConfigKey.PLUGINS),
    )
    settings = build_work_dir_settings(loaded_settings, repo, repo = repo)
  except (OSError, ValueError) as error:
    spawn_error = spawn_error or f"spawn settings could not be composed: {error}"

  # the system prompt the pump would write: the contract alone, or followed by the project's expert instructions
  prompt_path, prompt_error = _write_probe_prompt(repo, _resolve_contract_path())
  spawn_error = spawn_error or prompt_error

  # build the same command line the pump would spawn, then bolt on MCP debug output
  argv = build_expert_argv(
    repo, env,
    contract_path = prompt_path, model = model, mcp_config = mcp_config,
    agent_ref = entry.get(JobConfigKey.AGENT) or "", settings = json.dumps(settings),
    setting_sources = entry.get(JobConfigKey.SETTING_SOURCES), max_budget_usd = max_budget_usd,
  )

  # the MCP debug log lands in a temp file the probe writes and this run removes once read
  # waiver: temp-file naming idiom, not a domain constant
  handle, debug_file = tempfile.mkstemp(prefix = "lazy_preflight_", suffix = ".log")
  os.close(handle)

  # --debug mcp + --debug-file so per-server MCP init is logged for classification.
  # waiver: external Claude Code CLI flags, not internal keys
  argv = [ *argv, "--debug", "mcp", "--debug-file", debug_file ]

  # the result slots every outcome below fills in: the clock, and the flags a normal exit leaves unset
  started = time.monotonic()
  timed_out = False
  exit_code: int | None = None
  stdout = ""

  # run the probe spawn under a bounded timeout — an overrun counts as hung, not failed, and a
  # spawn the host refuses (binary not on PATH) counts as a spawn error the verdict reports
  try:
    # spawn only when no refusal already settled the verdict — a refused provider or unreadable settings never probe
    if spawn_error is None:
      proc = subprocess.run(
        argv, cwd = repo, env = env, input = _PROBE_PROMPT,
        capture_output = True, text = True, timeout = _PROBE_TIMEOUT_SEC, check = False, encoding = "utf-8",
        # waiver: stdlib decode-error mode, not a domain constant
        errors = "replace",
      )
      exit_code = proc.returncode
      stdout = proc.stdout or ""
  except subprocess.TimeoutExpired as error:
    timed_out = True
    # what a killed probe had printed comes as bytes even in text mode, and it is paid for like any other output
    # waiver: stdlib decode-error mode, not a domain constant
    stdout = error.stdout.decode("utf-8", "replace") if isinstance(error.stdout, bytes) else error.stdout or ""
  except OSError as error:
    spawn_error = f"{_MSG_PROBE_UNSPAWNABLE} '{argv[0]}': {error}"

  # the probe's own wall time, read before the frame scan below adds its share
  # waiver: captured before the rate-limit frame scan so the reported duration is the probe's alone
  duration = round(time.monotonic() - started, 2)

  # a probe is a real spawn with the pump's own stream-json argv, so its frames are shared
  # exactly as a job run's are; best-effort — a write failure never fails the probe
  try:
    # waiver: writer self-identification label, not a reusable domain key
    rate_limit_flag.record_frames(stdout, writer = "preflight-probe")
  except OSError as error:
    sys.stderr.write(f"rate-limit guard: probe cannot write flag: {error}\n")

  # the probe is paid for like any other session of its provider
  if provider_name is not None:
    _record_probe_spend(repo, provider_name, model, stdout)

  # a composed prompt the probe wrote for itself goes once the session is over
  _remove_probe_prompt(prompt_path)

  # turn the raw run into per-server statuses plus the agent-resolution verdict
  return {
    ResultKey.EXIT: exit_code,
    ResultKey.DURATION_S: duration,
    ResultKey.TIMED_OUT: timed_out,
    ResultKey.SPAWN_ERROR: spawn_error,
    ResultKey.AGENT_RESOLVED: _PROBE_OK_TOKEN in stdout or (exit_code == 0 and not timed_out),
    ResultKey.SERVERS: _classify_servers(
      _read_and_unlink_debug_file(debug_file), _read_config_servers(repo, mcp_config), timed_out = timed_out,
    ),
    ResultKey.BEST_EFFORT_PLUGIN_DIRS: best_effort,
    ResultKey.MISSING_PLUGINS: _find_all_missing_plugins(stdout, entry, repo),
    ResultKey.USER_INSTRUCTIONS_LEAKED: _check_user_instructions_leak(
      stdout, env, entry.get(JobConfigKey.SETTING_SOURCES),
    ),
    ResultKey.PROJECT_INSTRUCTIONS_LEAKED: _check_project_instructions_leak(stdout, env, repo),
  }


def _check_user_instructions_leak(stdout: str, env: Mapping[str, str],
                                  setting_sources: str | list[str] | None) -> bool | None:
  """
  Tell whether a probe session loaded the operator's user-scope instructions it should have left out.

  Args:
    stdout: The probe's captured standard output.
    env: The environment the probe ran with.
    setting_sources: The expert's declared setting scopes.

  Returns:
    True when the user-scope `CLAUDE.md` or Claude Code's per-project memory file was loaded although the expert
    does not opt into the user scope, False when both were left out, and None when the expert opts in or the
    session record could not be read.
  """

  # guard: an expert in the user scope gets the operator's instructions on purpose
  if USER_SETTING_SOURCE in normalize_setting_sources(setting_sources):
    return None

  # guard: no readable session record — nothing is known
  if (loaded := _read_probe_instruction_files(stdout, env)) is None:
    return None

  # the leak is the user-scope file among the loaded ones, compared by its literal path, or any project's memory file
  memory_root = f"{resolve_user_instructions_file(env).parent / _SessionKey.PROJECTS_DIR}{os.sep}"
  return str(resolve_user_instructions_file(env)) in loaded or any(
    path.startswith(memory_root) and path.endswith(_MEMORY_FILE_SUFFIX) for path in loaded
  )


def _check_project_instructions_leak(stdout: str, env: Mapping[str, str], repo: Path) -> bool | None:
  """
  Tell whether a probe session loaded the project's operator instructions although the project has expert ones.

  Args:
    stdout: The probe's captured standard output.
    env: The environment the probe ran with.
    repo: Repository root the probe ran in.

  Returns:
    True when the project carries `.claude/EXPERTS.md` and the session loaded its `CLAUDE.md`, `.claude/CLAUDE.md`,
    `CLAUDE.local.md`, `AGENTS.md` or `.claude/AGENTS.md`; False when it loaded none of them; None when the project
    has no expert instructions or the session record could not be read.
  """

  # guard: a project without expert instructions keeps its operator instructions on purpose
  if not (repo / ProjectInstructionFile.EXPERTS).is_file():
    return None

  # guard: no readable session record — nothing is known
  if (loaded := _read_probe_instruction_files(stdout, env)) is None:
    return None

  # the leak is any operator instruction file of this checkout among the loaded ones
  operator_files = { str(repo / rel) for rel in ProjectInstructionFile.OPERATOR }
  return any(path in operator_files for path in loaded)


def _propose_fixes(expert: str, static: list[dict], dynamic: dict | None) -> list[dict]:
  """
  Propose concrete fixes for one failing expert.

  Turns the failing static findings and the bad per-server probe statuses into fix proposals.
  The skill applies each only after the operator confirms.

  Args:
    expert: Bare local expert name the fixes target.
    static: The static-check finding list for the expert.
    dynamic: The dynamic-probe result, or `None` when the probe was skipped.

  Returns:
    A list of `{kind, target, action, detail}` fix-proposal dicts; empty when no
    actionable fix applies.
  """
  fixes: list[dict] = []

  # a static finding proposes a fix when its message fingerprints a bad path or an unpinned model
  for finding in static:
    msg = finding.get(ResultKey.MESSAGE, "")

    # a bad mcp_config path is corrected or removed in settings
    if any(marker in msg for marker in _BAD_PATH_MARKERS):
      fixes.append({
        ResultKey.KIND: FixKind.FIX_PATH,
        ResultKey.TARGET: f"{expert}.mcp_config",
        ResultKey.ACTION: "correct or remove the bad mcp_config path in lazy.settings.json",
        ResultKey.DETAIL: msg,
      })

    # an unpinned model is pinned on the expert or its agent
    if _MSG_UNPINNED_MODEL in msg:
      fixes.append({
        ResultKey.KIND: FixKind.PIN_MODEL,
        ResultKey.TARGET: f"{expert}.model",
        ResultKey.ACTION: (
          f"pin a model tier for expert '{expert}' in .claude/lazy.settings.json "
          f"(agent_models entry for its agent, or experts.{expert}.model)"
        ),
        ResultKey.DETAIL: msg,
      })

  # Domain(runtime.preflight):
  # # Two remedies for an unhealthy server, never one
  # An MCP server that timed out during init or failed to spawn at all gets no login prompt proposed
  # for it — that server is treated as broken beyond the operator's reach from here, and the remedy
  # offered is dropping it from the expert's configuration outright. A server that reports needing
  # authentication or sitting on pending approval is not broken the same way: the server itself
  # answered, only its credentials are missing, so the remedy offered instead is a manual login step
  # the operator can actually complete.

  # guard: no probe ran — only static-derived fixes are available
  if not dynamic:
    return fixes

  # every unhealthy server gets exactly one remedy, chosen by how it failed
  for srv in dynamic.get(ResultKey.SERVERS, []):
    status = srv.get(ResultKey.STATUS)
    name = srv.get(ResultKey.NAME)

    # guard: healthy or unclassifiable servers need no fix
    if status not in _BAD_STATUSES:
      continue

    # a server that never answered is dropped; one that answered but lacks credentials is logged into
    if status in (ServerStatus.TIMED_OUT, ServerStatus.SPAWN_FAILED):
      fixes.append({
        ResultKey.KIND: FixKind.DROP_MCP_SERVER,
        ResultKey.TARGET: f"{expert}.mcp_config:{name}",
        ResultKey.ACTION: f"remove server '{name}' from {expert}'s mcp_config",
        ResultKey.DETAIL: srv.get(ResultKey.DETAIL) or status,
      })
    else:
      fixes.append({
        ResultKey.KIND: FixKind.MCP_LOGIN,
        ResultKey.TARGET: f"{expert}.mcp_config:{name}",
        ResultKey.ACTION: f"authenticate the server manually: claude mcp login {name}",
        ResultKey.DETAIL: srv.get(ResultKey.DETAIL) or status,
      })

  # the proposals in finding order, static ones first
  return fixes


def _compute_verdict(static: list[dict], dynamic: dict | None) -> str:
  """
  Compute the pass/fail verdict for one expert from its findings.

  Args:
    static: The static-check finding list for the expert.
    dynamic: The dynamic-probe result, or `None` when the probe was skipped.

  Returns:
    `fail` when any static finding is `fail` or the probe reported a spawn error, a hang, a
    non-zero exit with an unresolved agent, a bad server status, loaded user instructions the expert
    did not opt into (the user-scope `CLAUDE.md` or the user-scope memory file), a missing plugin the
    expert needs, or a session that loaded the project's operator instructions
    (`project_instructions_leaked` true); `ok` otherwise.
  """

  # Domain(runtime.preflight):
  # # A probe the runtime chose not to run proves nothing; a launch the host refused fails
  # A hard static finding fails an expert outright regardless of whether a probe ran, because a broken reference or
  # an unresolved model is wrong before any spawn is attempted. When a probe was deliberately skipped instead of run
  # — the rate-limit guard holds the project at the moment of the check, by its own threshold or by a stop of the
  # provider — its absence carries no verdict weight of its own: the expert passes on its static findings alone
  # rather than being penalized for a diagnostic the runtime chose not to spend. A probe the runtime did try to run
  # but the host refused to launch at all is a different case: an expert that cannot be started cannot serve, so a
  # refused launch fails it just as a probe that ran and went wrong does. A probe that did run fails the expert on a
  # wall-clock hang, an agent that never proved it resolved, any declared server landing in an unhealthy state, a
  # session that loaded the operator's personal instructions or memory although the expert never opted into them, a
  # session that lacks a plugin the expert works with, or a session that loaded the project's operator instructions
  # although the project wrote instructions for its experts.

  # any hard static failure fails the expert regardless of the probe
  if any(finding.get(ResultKey.LEVEL) == Level.FAIL for finding in static):
    return Verdict.FAIL

  # a static-only run (no probe) with no hard failure passes
  if not dynamic:
    return Verdict.OK

  # a deliberately skipped probe (the rate-limit guard holds the project) is not evidence of failure
  if dynamic.get(ResultKey.SKIPPED):
    return Verdict.OK

  # the probe never started — the host cannot launch the expert at all
  if dynamic.get(ResultKey.SPAWN_ERROR):
    return Verdict.FAIL

  # the probe hit the wall timeout — a hung spawn
  if dynamic.get(ResultKey.TIMED_OUT):
    return Verdict.FAIL

  # the agent never resolved — the spawn would fall back to the default assistant
  if not dynamic.get(ResultKey.AGENT_RESOLVED):
    return Verdict.FAIL

  # any declared server hit a bad init status
  if any(srv.get(ResultKey.STATUS) in _BAD_STATUSES for srv in dynamic.get(ResultKey.SERVERS, [])):
    return Verdict.FAIL

  # the spawn loaded the operator's personal instructions a job must never see
  if dynamic.get(ResultKey.USER_INSTRUCTIONS_LEAKED):
    return Verdict.FAIL

  # the spawn lacks a plugin whose skills or agents the expert works with
  if dynamic.get(ResultKey.MISSING_PLUGINS):
    return Verdict.FAIL

  # the spawn loaded the project's operator instructions although the project wrote expert ones
  if dynamic.get(ResultKey.PROJECT_INSTRUCTIONS_LEAKED):
    return Verdict.FAIL

  # a probe that ran clean on a clean static pass
  return Verdict.OK


def evaluate_expert(repo: Path, expert: str, *, probe: bool, routine: str | None = None) -> dict:
  """
  Evaluate one expert: static checks, optional dynamic probe, verdict, and fixes.

  Notes:
    - With `probe` true, spawns one real `claude` subprocess inside the repository and blocks
      until it exits or the probe wall budget runs out.
    - Shares with the host every rate-limit reading the probe's stream carries, whatever the guard settings; while
      the expert's provider is held the probe is skipped rather than run.
    - Counts what a probe spent against the account of its API provider.
    - A launch whose provider cannot be judged, over an unusable stop boundary or state, fails alone with the reason
      as its spawn error.

  Args:
    repo: Repository root whose settings and references are consulted.
    expert: Bare local expert name to evaluate.
    probe: When True, run the dynamic launch probe; when False, static checks only.
    routine: Name of the routine whose provider and model the evaluated launch takes; None for the expert's own.

  Returns:
    A per-expert result dict carrying `name`, `routine`, `static`, `dynamic` (or `None`),
    `setting_sources`, `verdict`, and `fixes`.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
    ValueError: If a settings file is not a JSON object.
    OSError: If a settings file exists and cannot be read.
  """
  # the settings block drives every check; an unregistered expert reaches them as None
  raw_entry = load_section(_resolve_settings_path(repo), SettingsKey.EXPERTS).get(expert)
  entry = raw_entry if isinstance(raw_entry, dict) else None

  # the launch a routine asks for carries the provider and the model that routine sets
  if entry is not None and routine is not None:
    entry = bind_routine(load_section(_resolve_settings_path(repo), SettingsKey.ROUTINES), entry, routine)
  static = _static_checks(repo, expert, entry)

  # the declared settings scopes, as written; they are normalized into the result below
  raw_sources = entry.get(JobConfigKey.SETTING_SOURCES) if entry is not None else None

  # the probe stays unrun unless it can produce a trustworthy signal
  dynamic: dict | None = None

  # only probe a registered expert whose agent statically resolves — a probe with
  # a missing agent would spuriously "pass" via the default-assistant fallback
  if probe and entry is not None and not _has_unresolved_agent(static):
    # the probe is itself a real `claude -p` spawn — while the expert's provider is held it is
    # skipped with an explicit outcome, never run and never counted as a failure
    refusal: str | None = None
    try:
      is_held = _is_provider_held(repo, entry)

    # a provider nobody can judge starts no job of its own, so only this launch is refused and the others go on
    except (ValueError, OSError) as error:
      is_held, refusal = False, str(error)
    dynamic = (
      { ResultKey.SKIPPED: HaltReason.RATE_LIMIT } if is_held
      else _run_probe(repo, entry, expert = expert, refusal = refusal)
    )

  # fixes are proposed only for a failing expert — a passing one has nothing to repair
  verdict = _compute_verdict(static, dynamic)
  return {
    ResultKey.NAME: expert,
    ResultKey.ROUTINE: routine,
    ResultKey.STATIC: static,
    ResultKey.DYNAMIC: dynamic,
    ResultKey.SETTING_SOURCES: normalize_setting_sources(
      raw_sources if isinstance(raw_sources, (str, list)) else None
    ),
    ResultKey.VERDICT: verdict,
    ResultKey.FIXES: _propose_fixes(expert, static, dynamic) if verdict == Verdict.FAIL else [],
  }


def preflight(repo: Path, *, expert: str | None, probe: bool) -> dict:
  """
  Run the launchability preflight over one or all expert-shape routines' experts.

  An expert is checked as its own settings launch it, and once more for each different provider and model its
  routines ask for.

  Notes:
    - With `probe` true, spawns one real `claude` subprocess per probed launch, one after another, and
      blocks for up to the probe wall budget on each.
    - Shares with the host every rate-limit reading a probe's stream carries, whatever the guard settings; a target
      whose provider is held skips its probe.
    - Counts what each probe spent against the account of its API provider.
    - A launch whose provider cannot be judged, over an unusable stop boundary or state, fails alone with the reason
      as its spawn error.

  Args:
    repo: Repository root whose settings are read and whose spawns are emulated.
    expert: A single bare local expert to evaluate, or `None` for every target.
    probe: When True, run the dynamic launch probe per launch; when False, static only.

  Returns:
    The full verdict document: `experts` (one result per expert and differing launch), `repo` (checkout-level
    findings), and a one-line `summary`.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
    ValueError: If a settings file is not a JSON object.
    OSError: If a settings file exists and cannot be read.
  """
  repo = Path(repo)

  # a single-expert run evaluates just that name; otherwise every routine-dispatched expert is a target
  targets = [ expert ] if expert is not None else collect_target_experts(repo)

  # evaluate every target, then add the checkout-level findings that belong to no expert
  results = [
    evaluate_expert(repo, name, probe = probe, routine = routine)
    for name in targets for routine in ( None, *_collect_bindings(repo, name) )
  ]
  repo_findings = _repo_checks(repo)

  # a one-line headline the operator reads before drilling into the per-expert detail
  failed = sum(1 for result in results if result[ResultKey.VERDICT] == Verdict.FAIL)
  summary = (
    f"{len(results)} expert launch(es) checked ({'static-only' if not probe else 'static+probe'}); "
    f"{failed} failing, {len(results) - failed} ok"
  )
  if repo_findings:
    summary += f"; {len(repo_findings)} repo-level finding(s)"

  # the verdict document the preflight skill renders
  return {
    ResultKey.EXPERTS: results,
    ResultKey.REPO: repo_findings,
    ResultKey.SUMMARY: summary,
  }


def _cli(argv: list[str]) -> int:
  """
  Parse arguments, run the preflight, and print the JSON verdict document.

  Guarantees:
    - Exits 0 for a completed run regardless of the verdict; a non-zero exit is reserved for an
      invocation error.

  Args:
    argv: Argument vector after the program name.

  Returns:
    Process exit code: 0 on a completed run (verdict travels in the JSON).

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """
  # the preflight's command line: the repo root, an optional single expert, and the probe switch
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(
    prog = "expert_preflight",
    # waiver: argparse CLI help string, not a domain key
    description = "Validate that routine-dispatched experts are launchable.",
  )
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--expert", default = None, help = "Evaluate a single expert by bare name")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--no-probe", action = "store_true", help = "Run static checks only (no spawn)")
  args = parser.parse_args(argv)

  # resolve the repo root, run the preflight, and emit the verdict document as JSON
  verdict = preflight(query_repo_root(args.cwd), expert = args.expert, probe = not args.no_probe)
  print(json.dumps(verdict, indent = 2))

  # Contract:
  # The process always exits 0 for a completed run; a non-zero exit is reserved for an
  # invocation error such as bad arguments, never for a failing verdict.

  # the verdict travels in the printed document, not in the exit code
  return 0


if __name__ == "__main__":
  sys.exit(_cli(sys.argv[1:]))
