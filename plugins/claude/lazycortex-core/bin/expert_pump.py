"""
Implementation of `lazycortex-core expert-pump-once` subcommand.

Drives one pump tick of the expert-job queue: marks stuck jobs as dead
and dispatches at most one READY job to a `claude -p` subprocess. The routine-level timeout the daemon
applies to `lazy-expert.pump` is the only ceiling on a single Claude
spawn — pump never runs more than one spawn per invocation.
"""
from __future__ import annotations

import functools
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import commit_guard  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from agent_frontmatter import agent_takes_aspects, read_agent_frontmatter  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import guideline_pieces  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import memory_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from job_hold import JobHeldError, settle_agent  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import incident_closers  # pylint: disable=import-error
# waiver: ReferenceError is reference_resolver's domain exception, not the builtin
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from reference_resolver import resolve, ReferenceError  # pylint: disable=import-error,redefined-builtin
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
# pylint: disable-next=import-error
from runtime_daemon import UNREADABLE_TREE_LINE, check_working_tree, record_halt
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_dirs import is_cache_root, resolve_routine_command  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from shebang_exec import ShebangError  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
# pylint: disable-next=import-error
from job_response import classify_response, is_job_bundle, is_success, outcome_tokens, read_response
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
# pylint: disable-next=import-error
from worktree_tasks import BaseMerge, WorktreeMergeError, WorktreeStartError, WorktreeTaskManager
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_env import (  # pylint: disable=import-error
  CLAUDE_PROVIDER, ProviderConfigError, ProviderKey, apply_spawn_env, bind_routine, resolve_expert_provider,
  resolve_token,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from expert_runtime import (  # pylint: disable=import-error
  SessionTimeoutConfigError, close_job_incident, resolve_agent_model, resolve_session_timeout_sec,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from model_limits import ModelLimitsConfigError, resolve_max_budget_usd  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from model_limits import validate as validate_model_limits  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from routine_types import build_protocols_env  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import rate_limit_flag  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import provider_holds  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import spend_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_accounts import load_accounts, resolve_account, validate_account  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_gate import ProviderGate  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import recover  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import sandbox_scope  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import autoupdate_lock  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from daemon_write_root import DaemonWriteRoot  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
# pylint: disable-next=import-error
from sandbox_denial import find_excluded_in_chain, find_substitution_paths
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from sandbox_recovery import find_standing_denials  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import spawn_teardown  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import queue_block  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from tree_leftover import LeftoverOutcome, TreeLeftover  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import PluginNotFoundError, plugin_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  JOBS_BASE, PUMP_ROUTINE, BaseMergeKey, ClaudeSettingsFile, ClaudeSettingsKey,
  DaemonKey, EnvVar, GitConfigKey, HaltKey, HaltReason, IncidentActor, IncidentKey, IncidentKind, IncidentPhase,
  IncidentResolution, IncidentSeverity, IncidentState, JobArtifact, JobConfigKey, JobErrorCategory, JobFile,
  JobInputKey, JobInputKind,
  JobIODir, JobLogOutcome, JobMarker,
  JobOutcome, JobRequestKey, JobResponseKey, JobStatus, ProjectInstructionFile,
  RateLimitGuardKey, RateLimitRecordKey, RuntimeFile, SessionResultFrame, SettingsFile, SettingsKey,
  WorkspaceMode,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import IO, TypeGuard

  from collections.abc import Callable, Iterable, Mapping


# The message of the error a session killed at its time limit raises; the job's own error names the limit.
_SESSION_TIME_LIMIT_MESSAGE = "session exceeded its time limit"
# The cause of the warning recorded when the pump removed a job's stray result copies instead of halting.
_STRAY_COPY_CAUSE = "stray_result_copy"
# The stable cause of the incident a job gets when a call could neither close nor reconcile it and
# could not raise for it either.
_UNCLOSABLE_CAUSE = "job_unclosable"
# The cause of the warning recorded when a plugin the expert lists cannot reach its job.
_PLUGIN_UNAVAILABLE_CAUSE = "plugin_unavailable"
# The opening of that warning's detail; the plugins and their reasons follow it.
_PLUGIN_UNAVAILABLE_DETAIL = "the job runs without plugins the expert lists: "
# How long a fresh session may stay without its first line of output before the pump asks whether the host holds
# its launch (seconds). A session prints its first frame within seconds of a normal start.
_LAUNCH_WINDOW_SEC = 120.0
# The checkout's incident for an expert binary whose launch the host holds, formatted with the checkout's name.
_LAUNCH_INCIDENT = "claude-launch:{}"
# The cause of that incident when the binary carries the macOS quarantine attribute.
_LAUNCH_QUARANTINED_CAUSE = "claude_launch_quarantined"
# The resolution of that incident once a session launches again.
_LAUNCH_RESOLUTION = "launched"
# The checkout's incident for a bookkeeping step of the pump that failed, formatted with the checkout's name and the
# step's cause; the work it served went on.
_SIDE_INCIDENT = "pump:{}/{}"
# The causes of those incidents, one per bookkeeping step.
_JOB_LOG_CAUSE = "job_log_unwritten"
_TOKEN_LOG_CAUSE = "token_log_unwritten"
_TRANSCRIPT_CAUSE = "transcript_unwritten"
_JOB_TMP_CAUSE = "job_tmp_unremoved"
_LEFTOVER_CAUSE = "job_leftover_unkept"
_RATE_LIMIT_FLAG_CAUSE = "rate_limit_flag_unwritten"
_SPEND_CAUSE = "spend_unrecorded"
# The cause of the incident of a provider nobody can judge, such as one with an unusable boundary or ledger.
_PROVIDER_FAULT_CAUSE = "provider_unusable"
# The first line of a job's partial spend record names the account, the provider and the model it is counted under.
_SPEND_HEAD = "lazycortex_spend"
_LOCAL_SETTINGS_CAUSE = "local_settings_unreadable"
# The extended attribute macOS sets on a downloaded binary until Gatekeeper lets it run.
_QUARANTINE_ATTR = "com.apple.quarantine"
# The tool that reads an extended attribute on macOS, and how long its read may take (seconds).
_XATTR_TOOL = "xattr"
_XATTR_TIMEOUT_SEC = 10
# The text an isolated job's work-tree check returns when the tree itself could not be read, so its state is
# unknown; the per-job run tells it from a broken commit obligation by this exact text.
_TREE_CHECK_FAILED = "the worktree could not be read after the run: `git status` exited non-zero"
# The text an isolated job's work-tree check opens with when the run left uncommitted changes; the listing follows.
_DIRTY_TREE_FAILURE = "isolated job left the worktree dirty"
# The text an isolated job's work-tree check returns when a clean run left its branch where the spawn found it.
_NO_NEW_COMMITS_FAILURE = "isolated job finished with no new commits and a clean tree"
# Outcome tokens a run reports when it finished its work, which an isolated run may do with nothing to commit.
_NO_CHANGE_OUTCOMES = frozenset({ "done", "edited" })
# The failure text a job is closed with once it was found to have committed although barred from committing.
_FORBIDDEN_COMMIT_FAILURE = (
  "job barred from committing in the repository committed (see the forbidden_commit halt); it never runs again — "
  "re-dispatch the work as a new job"
)
# The failure text a job whose request carries no list of links is closed with at claim.
_LEGACY_BUNDLE_FAILURE = (
  "job was queued before its inputs were listed in request.json and never runs; it must be dispatched again"
)
# The fault of a declared source input a commit removed before the claim.
_REMOVED_INPUT_FAULT = "{bucket}/: declared path {rel!r} was removed by commit {sha}"
# The line the pump reports a job cancelled at claim with; the fault follows the job's name.
_REMOVED_INPUT_NOTE = "{expert}/{job}: {fault} — job cancelled, nothing to do\n"
# The core plugin's command-line file, beside this module; a job reaches it through `EnvVar.CORE_CLI`.
_CORE_CLI_FILE = "lazycortex-core"
# The phrase a path line carries when a link marked for embedding is delivered by name instead; the reason follows.
_NOT_EMBEDDED_NOTE = "not embedded"
# The character an embedded block is fenced with.
_FENCE_CHAR = "`"
# The shortest fence an embedded block is closed with.
_MIN_FENCE_LEN = 3
# A run of fence characters inside an embedded text.
_FENCE_RUN = re.compile(f"{_FENCE_CHAR}+")
# The width a path line's label is padded to, so the paths of the list stand in one column.
_LINK_LABEL_WIDTH = 20
# What the command of a computed link is called in the error that closes a job when it fails.
_INPUT_COMMAND_LABEL = "input command"
# The label each kind of link carries on its path line and in the header of its embedded block.
_LINK_LABELS = {
  JobInputKind.PROTOCOL: "protocol",
  JobInputKind.ASPECT:   "aspect",
  JobInputKind.SOURCE:   "source input",
  JobInputKind.CONTEXT:  "context input",
  JobInputKind.GUIDELINES: "guidelines",
}
# The label the request carries in the header of its embedded block and on its path line.
_REQUEST_LABEL = "request.json"
# The longest message Claude Code takes on standard input, in UTF-16 code units, the unit it counts in.
_MAX_PROMPT_UNITS = 10 * 1024 * 1024
# How long a job's first message is, as each error about its length tells it.
_PROMPT_SIZE_ACCOUNT = "the message has {size} characters, the largest embedded file is {path} with {path_size}"
# The error of a job whose first message Claude Code would refuse on standard input.
_OVERSIZE_PROMPT_FAULT = "first message too long for claude's standard input, the limit is {limit}: {account}"
# The error of a job whose session ended because the model does not take a prompt of that length.
_REFUSED_PROMPT_FAULT = "the model refused the prompt as too long ({reason}): {account}"
# The longest part of a job's error its incident carries; the ledger keeps no more than 500 characters.
_INCIDENT_DETAIL_CHARS = 400
# The label of the line naming the expert's registry name, the name every callout it writes is signed with.
_EXPERT_NAME_LABEL = "expert name"
# The first character of a request key that is the runtime's own and is left out of the embedded request.
_RUNTIME_KEY_PREFIX = "_"
# The temp file, beside the buckets, a base-merge record is written into before it is renamed over the record itself.
_BASE_MERGE_TMP = f"{JobFile.BASE_MERGE}.tmp"

# Idle-watchdog defaults. A `claude -p` stream whose stdout is silent longer than
# _STREAM_IDLE_TIMEOUT_DEFAULT seconds is treated as a transient freeze; the spawn's
# process group is killed and re-spawned up to _STREAM_MAX_RETRIES_DEFAULT times.
# Both are overridable via daemon.stream_idle_timeout_sec / daemon.stream_max_retries.
_STREAM_IDLE_TIMEOUT_DEFAULT = 900
_STREAM_MAX_RETRIES_DEFAULT  = 3
# Watchdog read-loop poll cadence (seconds): how often the idle timer is re-checked while
# stdout is silent. Small enough to react promptly, large enough to idle cheaply.
_WATCHDOG_POLL_SEC = 1.0
# Locations macOS TCC gates behind a consent prompt. A background `claude -p` that loads one of
# them through `permissions.additionalDirectories` blocks at startup on a prompt no one can answer.
_TCC_PROTECTED_ROOTS = ( "~/Downloads", "~/Desktop", "~/Documents", "~/Library/Mobile Documents", "/Volumes" )
# Dead-scan grace window (seconds): a claimed job whose claimant PID is gone but which has
# no response.json yet is first tagged with a DEAD_CANDIDATE marker; DEAD lands only when a
# later scan still finds no response.json after this window. The PID file holds the pump's
# own pid, so a pump killed by the routine timeout looks dead while the spawned Claude
# subprocess may still be seconds away from writing response.json — the window covers that.
_DEAD_GRACE_SEC = 60.0
# How many spawns of one bundle may end in a violated response envelope before the job is
# failed for good. One corrective re-spawn separates a slip of a single run from a fault
# baked into the expert's protocol, which no number of re-spawns would fix.
_ENVELOPE_RETRY_LIMIT = 1
# The retry frame a session emits for each request the provider refused, and the status that marks a refusal.
_RETRY_FRAME_TYPE = "system"
_RETRY_FRAME_SUBTYPE = "api_retry"
_RETRY_FRAME_STATUS_KEY = "error_status"
_PROVIDER_REFUSAL_STATUS = 429
# The error category a retry frame names, and the categories no pause can cure: the account, the credentials or the
# request itself is at fault, so the next attempt after any wait fails the same way.
_RETRY_FRAME_ERROR_KEY = "error"
_PAUSELESS_RETRY_ERRORS = frozenset({
  "authentication_failed", "oauth_org_not_allowed", "account_on_hold", "billing_error", "invalid_request",
  "model_not_found", "cloud_credential_error", "max_output_tokens",
})
# The HTTP statuses of a server-side failure, which a pause can cure.
_SERVER_ERROR_STATUSES = range(500, 600)
# The cause an outage stop names for a request that got no HTTP response at all.
_NO_RESPONSE_CAUSE = "no response"
# The retries a job gets after a session stopped at its spend limit, and after one stopped at its time limit, when
# the daemon settings name none.
_BUDGET_RETRIES_DEFAULT = 0
_TIME_LIMIT_RETRIES_DEFAULT = 1
# The transient-error budget of a job bundle when the daemon settings name none.
_TRANSIENT_BUDGET_DEFAULT = 2
# Sentence added to an isolation paragraph when a commitless finish is open to the run, so the expert neither forces
# an empty commit nor reads an unchanged tree as a failure.
_COMMITLESS_CONTINUATION_NOTE = (
  "If this round needs no change to any file, commit nothing and still report success in "
  "response.json — never make an empty commit just to move the branch."
)
# Sentence ending a fresh branch's isolation paragraph when no commitless finish is open to the run.
_EMPTY_RESULT_FAILS_NOTE = (
  "An uncommitted result fails the job, and so does an empty one unless response.json reports `done` or `edited`."
)
# Warnings for a payload branch and a workspace setting that disagree: a main-workspace expert handed a branch, and a
# branch-workspace expert handed none. Either way the job runs on the current checkout.
_PAYLOAD_BRANCH_IGNORED = ("workspace: {expert!r} is workspace:{workspace!r} — ignoring payload branch {branch!r}, "
                           "job runs on the current checkout\n")
_PAYLOAD_BRANCH_MISSING = ("workspace: {expert!r} is workspace:branch but this job carries no payload branch — "
                           "job runs on the current checkout\n")
# Rejection text handed back to the expert on its corrective re-spawn and recorded as the
# incident detail when the retry budget is spent.
_ENVELOPE_VIOLATION_MESSAGE = (
  "response.json carries no `outcome` field. The response envelope (`outcome`, `error`, "
  "`result`) belongs to the expert-runtime contract; a protocol may add fields and define "
  "the values `outcome` takes, but never replace it with a status field of its own."
)
# Stderr warning for a subscription run that did not stall, a failed one included, and carried no rate-limit
# frame; filled with the expert name, the job id and the process exit code.
RATE_LIMIT_BLIND_TEMPLATE = (
  "rate-limit guard: no rate_limit_event frame in {expert}/{job} "
  "(exit={exit}) — guard blind for this run\n"
)

# The remedy a blocked job is given when the sandbox refused a process substitution its own command holds; filled
# with that command
_SUBSTITUTION_REMEDY = (
  "a /dev/fd path is a process substitution `<(...)` or `>(...)` of the command `{command}`, which the sandbox "
  "refuses; the job must run that command without it, writing the data to temporary files under $TMPDIR and passing "
  "their paths; "
)

# The heading a job's prompt puts over the commands excluded from the sandbox
_EXCLUDED_COMMANDS_RULE = (
  "These commands (`sandbox.excludedCommands`) work only outside the sandbox. Run each as a Bash call of its own, "
  "spelled as listed, never chained with `&&`, `;`, `|` or a newline:"
)

# Runtime bookkeeping files the dead-job record leaves out of the expert's partial output.
_DEAD_JSON_INTERNAL_FILES = {
  JobMarker.READY, JobMarker.PID, JobFile.REQUEST, JobMarker.DEAD, JobMarker.DEAD_CANDIDATE,
  JobArtifact.DEAD_JSON, _BASE_MERGE_TMP, JobArtifact.SPEND_PARTIAL,
  JobArtifact.SPEND_UNRECORDED,
}
# Fields of the forensic record that name the patch of a dead job's uncommitted edit, its files, and the reason the
# edit was left on the tree.
_LEFTOVER_PATCH_KEY = "leftover_patch"
_LEFTOVER_FILES_KEY = "leftover_files"
_LEFTOVER_ERROR_KEY = "leftover_error"
# How many files of that patch the job's incident names, and how much of the reason the halt's incident keeps.
_LEFTOVER_FILES_SHOWN = 5
_LEFTOVER_REASON_CHARS = 90
# Job-liveness classification thresholds (seconds): a job that died faster than
# _STARTUP_CRASH_SEC with no output likely crashed at startup; one alive longer
# than _HUNG_JOB_SEC with no output was likely hung or killed.
_STARTUP_CRASH_SEC = 5
_HUNG_JOB_SEC = 3600
# Tools that never write to the repository; an agent restricted to them is read-only.
_READ_ONLY_TOOLS = frozenset({
  "Read", "Grep", "Glob",
  "WebFetch", "WebSearch",
  "BashOutput",
  "ListMcpResourcesTool", "ReadMcpResourceTool",
})
# The tool that dispatches subagents; an agent that carries it, bare or with a list of subagent types, can write
# through a subagent and is never read-only.
_AGENT_TOOL = "Agent"
# Punctuation of an agent's `tools:` value: the entry separator and the parentheses around a tool's argument list.
_TOOL_SEPARATOR = ","
_TOOL_ARGS_OPEN = "("
_TOOL_ARGS_CLOSE = ")"
# Claude Code settings key that caps the length of one skill description in the skill listing of a session.
_SKILL_LISTING_CAP_KEY = "skillListingMaxDescChars"
# The cap every job is launched with, in characters. It guards the listing against growth and is the operator's
# fixed number, not a setting.
_SKILL_LISTING_CAP = 512
# Valid `--setting-sources` scopes (claude rejects anything else with
# "Invalid setting source: … Valid options are: user, project, local").
VALID_SETTING_SOURCES = ( "user", "project", "local" )
# Hermetic default when an expert declares no `setting_sources`: drop `user`
# scope so interactive operator plugins/hooks (e.g. a Warp PostToolUse hook that
# blocks a headless spawn on every tool call) never load, while keeping the
# project's own skills / agents / plugins. Mirrors always-on `--strict-mcp-config`.
_DEFAULT_SETTING_SOURCES = ( "project", "local" )
# The setting source that opts an expert into the operator's user-scope settings and instructions.
USER_SETTING_SOURCE = "user"
# The setting source of the project's tracked settings file.
_PROJECT_SETTING_SOURCE = "project"
# The setting source of the project's gitignored local settings file.
_LOCAL_SETTING_SOURCE = "local"
# The name prefix of the plugin family a job keeps by default; a plugin outside it reaches a job only when its
# expert names it.
_PLUGIN_FAMILY_PREFIX = "lazycortex-"
# The plugin every job keeps whatever its expert lists.
CORE_PLUGIN = "lazycortex-core"
# The marketplace name Claude Code gives a plugin loaded from a `--plugin-dir` development directory.
_INLINE_MARKETPLACE = "inline"
# The directory of a plugin that holds the rules its install copies into a project.
_PLUGIN_RULES_DIR = "rules"
# The suffix of a rule file.
_RULE_SUFFIX = ".md"
# A plugin's manifest, relative to its root.
_PLUGIN_MANIFEST = Path(".claude-plugin") / "plugin.json"
# The manifest key listing the plugins a plugin depends on.
_MANIFEST_DEPENDENCIES_KEY = "dependencies"
# The key naming the plugin in the object form of a dependency entry.
_DEPENDENCY_NAME_KEY = "name"
# The separator between a plugin name and its marketplace.
_MARKETPLACE_SEP = "@"
# The pattern prefix that matches a rule file in the `.claude/rules/` of any checkout.
_RULES_GLOB_PREFIX = "**/.claude/rules/"
# Claude Code's environment override of its user config directory.
_CLAUDE_CONFIG_DIR_ENV = "CLAUDE_CONFIG_DIR"
# The user config directory under the home directory when no override is set.
_USER_CONFIG_DIR = ".claude"
# The name of the user-scope instructions file inside the user config directory.
_USER_INSTRUCTIONS_NAME = "CLAUDE.md"
# The `experts[<expert-key>]` field that orders the expert's jobs in the queue; lower is served first.
EXPERT_PRIORITY_KEY = "priority"
# The queue priority of an expert whose entry sets none, or sets a value that is not an integer;
# the same default and direction as a routine's `priority`.
DEFAULT_EXPERT_PRIORITY = 100
# The envelope requirement every spawn prompt states; a response missing the field is rejected.
_ENVELOPE_RULE = (
  "response.json MUST carry an `outcome` field: a value from your protocol's outcome enum, "
  "the reserved `error` with an `error` object, or the reserved `deferred` when you "
  "deliberately did none of the work and left every input untouched. A protocol names the values, never the "
  "field — if yours prescribes some other status field, write `outcome` anyway and report "
  "the contradiction in your summary. A response without `outcome` is rejected, and work "
  "reported as done through any other field is read as a failure."
)
# The turn-end requirement every spawn prompt states; a session may end with its turn, losing what it still waits on.
_TURN_END_RULE = (
  "Your session may end as soon as your turn ends: a subagent or background task that has not reported by then "
  "is lost, and so is a response.json you have not yet written. Never end a turn to wait for one — run every "
  "subagent in the foreground and collect its report in the same turn. A subagent whose reply says it is still "
  "waiting has ended and will never report again: count its work as not returned. Write response.json before "
  "your last turn ends, naming in its summary any work that did not return."
)
# The marker that opens the correction paragraph a re-spawn receives after a rejection.
_CORRECTION_MARKER = "CORRECTION"



# ----------------------------------------------------------------------------------------
class _BranchOriginKind(StrEnum):
  """
  The answers a job's branch-origin record holds.

  Attributes:
    EXISTED: The branch existed before the job's first attempt.
    CREATED: The job's first attempt created the branch.
  """

  # The branch existed before the job's first attempt.
  EXISTED = "existed"
  # The job's first attempt created the branch.
  CREATED = "created"



# ----------------------------------------------------------------------------------------
class PluginUnavailableKind(StrEnum):
  """
  The reasons a plugin an expert lists cannot reach its job.

  Attributes:
    NOT_ENABLED: The settings scopes the job loads do not switch the plugin on.
    NOT_INSTALLED: The settings switch the plugin on, but it is not installed for the checkout.
  """

  # The settings scopes the job loads do not switch the plugin on.
  NOT_ENABLED = "not enabled in the settings the job loads"
  # The settings switch the plugin on, but it is not installed for the checkout.
  NOT_INSTALLED = "not installed for this checkout"



# ----------------------------------------------------------------------------------------
def _marker_mtime(jdir: Path, marker: str) -> float | None:
  """
  Read the modification time of a job marker, or report its absence.

  Args:
    jdir: Path to the job directory the marker belongs to.
    marker: Filename of the marker being read.

  Returns:
    The marker's modification time, or `None` when the marker is not there.
  """
  path = jdir / marker

  # guard: an unarmed or unclaimed bundle simply has no such marker to time
  if not path.exists():
    return None
  return path.stat().st_mtime


def _is_abandoned_bundle(jdir: Path) -> bool:
  """
  Report whether a job bundle was left behind by a dispatch that never armed it.

  Args:
    jdir: Path to the job directory being judged.

  Returns:
    `True` when the bundle carries none of the markers a dispatched job acquires.
  """

  # Decision: absence of every marker is the signature, rather than absence of READY alone —
  # a dispatch writes the request and the config first and touches READY last, so a bundle with
  # no marker at all is one whose dispatch died in that window. The pump would otherwise skip it
  # forever as "still being assembled", the collector would never reap it (it reaps only the
  # terminal markers), and it would sit in the queue depth as work that never drains.

  # Domain(runtime.jobs):
  # # Dispatch order and the abandoned-bundle signature
  # A job's request and configuration are written before the job is armed for the queue, and
  # the queue marker is the last thing a dispatch touches. A bundle carrying none of the
  # markers a dispatched job goes on to acquire is therefore not one still being assembled —
  # it is one whose dispatch died in the narrow window before arming, and it never becomes
  # ready on its own. Only the complete absence of every such marker counts as that signature;
  # any single one present means some other stage already owns the bundle's fate.

  # any marker at all means the dispatch completed and some other branch owns the bundle
  return not any(
    (jdir / marker).exists()
    for marker in (JobMarker.READY, JobMarker.PID, JobMarker.DONE, JobMarker.DEAD, JobMarker.CANCELLED)
  )


def _mark_dead(repo: Path, expert: str, jdir: Path, blob: dict) -> int:
  """
  Bury a job bundle: write its forensic record, mark it dead, and open an incident.

  Notes:
    - Records a `job_dead` incident in the error ledger keyed on the bundle; when the payload records an edit that
      was put away, the incident names its patch.

  Args:
    repo: Repository root whose logs and error ledger receive the death.
    expert: Name of the expert that owned the bundle.
    jdir: Path to the job directory being buried.
    blob: Forensic payload composed by `_build_dead_json` before this call.

  Returns:
    One, so a caller can add the result straight to its marked count.
  """
  # the record lands before the marker so nothing can observe a death without its forensics
  (jdir / JobMarker.DEAD_CANDIDATE).unlink(missing_ok = True)
  (jdir / JobArtifact.DEAD_JSON).write_text(json.dumps(blob, indent = 2), encoding = "utf-8")
  (jdir / JobMarker.DEAD).touch()
  _append_jobs_log(repo, expert, jdir.name, JobLogOutcome.DEAD)

  # the incident carries the forensic label forward so triage reads the cause without the file
  # waiver: small internal subkey, not a reusable domain key
  cause = blob.get("likely_cause", "unknown")
  detail = f"job DEAD: {cause}"
  refs = { "jdir": str(jdir), "dead_json": str(jdir / JobArtifact.DEAD_JSON) }

  # an edit put away is named with its patch, so triage finds the work without searching the bundle
  if name := blob.get(_LEFTOVER_PATCH_KEY):
    files = blob[_LEFTOVER_FILES_KEY]
    # waiver: inline list punctuation and count, not domain constants
    shown = ", ".join(files[:_LEFTOVER_FILES_SHOWN]) + (
      f" (+{len(files) - _LEFTOVER_FILES_SHOWN} more)" if len(files) > _LEFTOVER_FILES_SHOWN else ""
    )
    detail += f"; uncommitted edit of {shown} kept as {name}"
    # waiver: small internal subkey, not a reusable domain key
    refs["patch"] = str(jdir / name)
  error_ledger.record(repo, {
    IncidentKey.INCIDENT: f"job:{expert}/{jdir.name}", IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.JOB_DEAD, IncidentKey.CAUSE: cause, IncidentKey.SEVERITY: IncidentSeverity.CRIT,
    IncidentKey.ACTOR: IncidentActor.PUMP,
    IncidentKey.EXPERT: expert, IncidentKey.JOB_ID: jdir.name, IncidentKey.DETAIL: detail,
    IncidentKey.REFS: refs,
  })
  return 1


def _build_dead_json(jdir: Path, expert: str, job_id: str, marked_at: float) -> dict:
  """
  Compose the forensic payload describing a job that was marked dead.

  Notes:
    - The dedup key is `None` whenever the bundle's `request.json` cannot be read, is not UTF-8 text, is not
      valid JSON, or is not a JSON object; such a request never makes the call raise.

  Args:
    jdir: Path to the job directory whose state is being captured.
    expert: Name of the expert that owned the job.
    job_id: Identifier of the job within the expert's queue.
    marked_at: Wall-clock timestamp at which the job was marked dead.

  Returns:
    A dict carrying queue and claim timestamps, the original PID, an optional dedup key,
    the list of partial output files, and a heuristic likely-cause label. The two timestamps
    are `None` for a bundle whose dispatch died before it was ever armed or claimed, and the
    durations derived from them are `None` with them.
  """

  # a bundle abandoned mid-dispatch carries neither marker, so both timestamps stay open
  queued_at = _marker_mtime(jdir, JobMarker.READY)
  claimed_at = _marker_mtime(jdir, JobMarker.PID)

  # the claimant PID as recorded at claim time; -1 when the marker is gone or garbled
  try:
    original_pid = int((jdir / JobMarker.PID).read_text(encoding = "utf-8").strip())
  except (OSError, ValueError):
    original_pid = -1

  # carry the dedup key forward so a re-dispatch can be matched against this death; the key is
  # optional forensic data, so a request that cannot be read as an object yields none and the
  # job is buried all the same
  dedup_key = None
  try:
    request = json.loads((jdir / JobFile.REQUEST).read_text(encoding = "utf-8"))
  except (OSError, ValueError):
    # `ValueError` covers both a JSON syntax error and bytes that are not UTF-8 text
    request = None
  if isinstance(request, dict):
    dedup_key = request.get(JobRequestKey.DEDUP_KEY)

  # collect names of files the expert produced before dying — excludes runtime bookkeeping files
  partial_output = sorted(
    entry.name for entry in jdir.iterdir()
    if entry.name not in _DEAD_JSON_INTERNAL_FILES
  )

  # time the claimant survived after claiming, floored at zero against clock skew
  duration_alive_sec = None if claimed_at is None else max(0.0, marked_at - claimed_at)

  # how long the bundle waited between arming and claim, open when either end is missing
  duration_queued_sec = (
    None if queued_at is None or claimed_at is None else max(0.0, claimed_at - queued_at)
  )

  # Domain(runtime.job-execution):
  # # Startup-crash and hung-job classification
  # A dead job's likely cause is read from how long its claimant survived and whether it left
  # any output behind before dying. A claimant that dies almost immediately with nothing to
  # show for it most likely crashed at startup; one that stayed alive far longer than any
  # real run should, again with nothing produced, was most likely hung or killed outright.
  # Any output at all before death points instead to a crash partway through the work, since
  # the claimant at least reached the point of producing something.

  # classify by duration + output presence — informative label, not a contract
  if duration_alive_sec is None:
    likely_cause = "dispatch_never_armed"
  elif duration_alive_sec < _STARTUP_CRASH_SEC and not partial_output:
    likely_cause = "crashed_at_startup"
  elif duration_alive_sec > _HUNG_JOB_SEC and not partial_output:
    likely_cause = "long_running_killed_or_hung"
  elif partial_output:
    likely_cause = "crashed_mid_processing"
  else:
    likely_cause = "unknown"

  # the forensic payload the runtime doctor triages this death from
  return {
    "marked_at": marked_at,
    # waiver: ISO-timestamp offset/suffix idiom, not a domain constant
    "marked_at_iso": datetime.fromtimestamp(marked_at, tz = UTC).isoformat().replace("+00:00", "Z"),
    "expert": expert,
    "job_id": job_id,
    "dedup_key": dedup_key,
    "original_pid": original_pid,
    "queued_at": queued_at,
    "claimed_at": claimed_at,
    "duration_queued_sec": duration_queued_sec,
    "duration_alive_sec": duration_alive_sec,
    "partial_output": partial_output,
    "likely_cause": likely_cause,
  }


def _answers_for_tree(jdir: Path) -> bool:
  """
  Report whether uncommitted work on the shared checkout is held against a job.

  Args:
    jdir: The job's bundle directory.

  Returns:
    True for a job that runs on the shared checkout; False for one in its own worktree or one that is halt-exempt.
  """
  return not queue_block.is_halt_exempt(jdir) and not commit_guard.runs_in_own_worktree(jdir)


def _put_away_leftover(repo: Path, jdir: Path, blob: dict) -> LeftoverOutcome | None:
  """
  Put away the uncommitted edit a dead job left on the shared checkout and note it in the forensic record.

  Notes:
    - Writes the edit as a patch into the bundle and cleans the tree; a tree that may not be touched stays as it is.
    - Adds the patch, its files and the reason the tree was left alone to `blob`.

  Args:
    repo: Repository root the job ran in.
    jdir: The dead job's bundle directory.
    blob: Forensic payload of the job, extended in place.

  Returns:
    What became of the edit; None when the job does not answer for the tree, the tree is clean, or a halt for
    uncommitted changes already stands over it.
  """
  # guard: only a job that worked on the shared checkout answers for what stands there
  if not _answers_for_tree(jdir):
    return None

  # guard: dirt a standing halt already names waits for the operator who reads that halt
  halt = runtime_state.get_halted(repo)
  if halt is not None and halt.get(HaltKey.REASON) == HaltReason.UNCOMMITTED_CHANGES:
    return None

  # the patch is named as the job's next claim would name it
  attempt = _count_earlier_claims(jdir)
  outcome = TreeLeftover(repo, jdir).put_away(jdir / JobArtifact.WORKTREE_LEFTOVER.format(attempt = attempt))

  # the record names what was kept and why anything was not
  if outcome is not None and outcome.patch is not None:
    blob[_LEFTOVER_PATCH_KEY] = outcome.patch.name
    blob[_LEFTOVER_FILES_KEY] = outcome.files
  if outcome is not None and outcome.error is not None:
    blob[_LEFTOVER_ERROR_KEY] = outcome.error
  return outcome


def _halt_over_leftover(repo: Path, expert: str, jdir: Path, outcome: LeftoverOutcome) -> None:
  """
  Halt the daemon over a dead job's uncommitted edit that stays on the tree.

  Does nothing when the tree is clean or a halt already stands.

  Notes:
    - Writes the daemon-wide halt block naming the job and opens the `halt:<repo>` incident.

  Args:
    repo: Repository root the job ran in.
    expert: Name of the expert that owned the job.
    jdir: The dead job's bundle directory.
    outcome: What became of the edit.
  """
  # guard: a clean tree stops nothing, and an earlier halt keeps its own account
  if outcome.dirty is None or runtime_state.get_halted(repo) is not None:
    return

  # the reason goes first and is kept short, so the paths behind it survive the cut of the incident's detail
  reason = (outcome.error or "")[:_LEFTOVER_REASON_CHARS]
  _raise_dirty_halt(repo, expert, jdir, outcome.dirty, "; ".join([ reason, *outcome.dirty ]))


def _is_edit_unsettled(repo: Path, jdir: Path, grace_sec: float) -> bool:
  """
  Report whether it is too early to hold the uncommitted edit on the tree against an answered job.

  Notes:
    - Opens the job's grace window when its session is first seen alive.
    - Stops the job's session once that window has passed, and may block for up to two kill grace windows per
      process group.

  Args:
    repo: Repository root the job ran in.
    jdir: The bundle directory of a job that answered and whose claimant is gone.
    grace_sec: Time the job's session gets to commit its edit.

  Returns:
    True while another job runs on the checkout, or while the job's own session may still commit the edit; False
    when the tree is clean, the job does not answer for it, or nothing is left to wait for.
  """
  # guard: no edit stands, or it is not this job's to answer for
  if not _answers_for_tree(jdir) or check_working_tree(repo) is None:
    return False

  # guard: another job's unfinished edit cannot be told apart from this one's
  if spawn_teardown.has_running_job(repo):
    return True

  # guard: no session is seen that could still commit
  if not commit_guard.find_spawn_pids(jdir):
    return False

  # the session gets the same grace a job without an answer gets
  candidate = jdir / JobMarker.DEAD_CANDIDATE
  if grace_sec > 0 and not candidate.exists():
    candidate.touch()
    return True
  if grace_sec > 0 and time.time() - candidate.stat().st_mtime < grace_sec:
    return True

  # a session that outlived its grace is stopped, and the edit is judged as it stands
  spawn_teardown.kill_spawns_of(jdir)
  return False


def _finalize_orphaned_job(repo: Path, jdir: Path) -> None:
  """
  Finalize a claimed job whose claimant died after the expert produced its response.

  Applies when the job's response was already written before its claimant process
  disappeared, so downstream status still resolves from the response's outcome exactly
  as it would for a job that finished normally.

  Notes:
    - Touches the job directory's `DONE` marker and clears any `DEAD_CANDIDATE` marker.
    - Writes a diagnostic line to stderr describing the finalized job.
    - Judges the shared checkout as after any finished run: uncommitted work the job left there halts the daemon.

  Args:
    repo: Repository root the job ran in.
    jdir: Path to the job directory holding an existing `response.json`.
  """
  (jdir / JobMarker.DEAD_CANDIDATE).unlink(missing_ok = True)
  (jdir / JobMarker.DONE).touch()
  sys.stderr.write(
    f"dead-scan: finalized orphaned job {jdir.parent.name}/{jdir.name} "
    "(claimant dead, response present)\n"
  )

  # the claimant died before it could judge the tree its run left behind
  if _answers_for_tree(jdir):
    _update_halt_after_run(repo, jdir.parent.name, jdir)


def _detect_dead_jobs(repo: Path, *, grace_sec: float = 0.0, failures: list[str] | None = None) -> int:
  """
  Reconcile claimed jobs across the queue whose claimant process is no longer alive.

  Treats a claimed job that already has a response as finished rather than dead, and
  applies a grace window before declaring a truly unresponsive job dead so a slow
  response has time to land.

  Notes:
    - A bundle whose reconciliation raises — any exception, not only `OSError` — is named on stderr and appended
      to `failures`, and the scan goes on to the next bundle.
    - An expert queue folder that cannot be listed is named on stderr, appended to `failures`, and stepped over,
      so it never stops the scan of the other experts' queues.
    - A reconciled job barred from committing whose claimant died is judged the same way when it is finalized or
      buried: a found commit closes it as a logical error instead and the `forbidden_commit` halt is raised, an
      unverifiable one raises the halt and leaves the reconciliation as it was.
    - A barred orphan whose spawn is not proven gone is left for a later scan instead of being finalized or buried;
      the spawns of a barred orphan that already answered are stopped first.
    - Records a `job_dead` incident in the error ledger for each job newly marked dead.
    - Tears down (signals) every process of a job before marking it dead: one naming the job directory, one carrying
      it in the environment, and their descendants. May block for up to two kill grace windows per such process.
    - Puts away the uncommitted edit a dead job left on the shared checkout, as a patch in its bundle; an edit that
      cannot be put away halts the daemon.
    - Leaves a dead job for a later scan while another job runs on the same checkout and the tree is dirty.

  Args:
    repo: Repository root containing the expert job tree.
    grace_sec: Minimum flagged time before a stuck job is declared dead; zero applies
      the dead verdict on first sighting, unless the job has to wait for a later scan.
    failures: List that receives one `<expert>/<job>: <error>` entry for each bundle that could not be
      reconciled and one `<expert>: <error>` entry for each queue folder that could not be listed; `None` when
      the caller does not collect them.

  Returns:
    The number of jobs newly marked dead in this scan.
  """

  base = Path(repo) / JOBS_BASE

  # guard: nothing to scan when the jobs root has not been created yet
  if not base.exists():
    return 0

  # walk every expert queue and reconcile each claimed job against its claimant
  marked = 0
  for edir in base.iterdir():
    # guard: skip stray files mixed in beside expert directories
    if not edir.is_dir():
      continue

    # an expert folder that cannot be listed is named for the caller and stepped over, so it
    # never keeps the scan from the other experts' queues
    try:
      bundles = list(edir.iterdir())
    except OSError as error:
      sys.stderr.write(f"dead-scan: cannot list {edir.name}: {type(error).__name__}: {error}\n")
      if failures is not None:
        failures.append(f"{edir.name}: {type(error).__name__}: {error}")
      continue
    for jdir in bundles:
      # one bundle that cannot be reconciled — its markers cannot be read or written, or its check
      # raises anything else — is named for the caller and stepped over, so it never keeps the
      # scan from the bundles after it nor the tick from the READY job it is about to serve
      try:
        marked += _reconcile_claimed_job(repo, edir.name, jdir, grace_sec)
      # waiver: the broad catch is the per-bundle isolation boundary — a narrower list would let
      # whichever fault it misses stop every tick before any job was served
      except Exception as error:  # pylint: disable=broad-exception-caught
        sys.stderr.write(f"dead-scan: cannot reconcile {edir.name}/{jdir.name}: {type(error).__name__}: {error}\n")
        if failures is not None:
          failures.append(f"{edir.name}/{jdir.name}: {type(error).__name__}: {error}")

  # the tick summary carries this count so a checkout burying jobs every tick is visible in
  # the daemon log without reading the job tree
  return marked


def _reconcile_claimed_job(repo: Path, expert: str, jdir: Path, grace_sec: float) -> int:
  """
  Reconcile one job bundle against its claimant, burying it when the claimant is gone for good.

  Notes:
    - A claimed or cancelled job whose claimant is gone first has the spend its session kept counted.
    - A job barred from committing whose claimant died is judged the same way when it is finalized or buried: a
      found commit closes it as a logical error instead and the `forbidden_commit` halt is raised, an
      unverifiable one raises the halt and leaves the reconciliation as it was.
    - A barred orphan whose spawn is not proven gone is left for a later scan instead of being finalized or buried;
      the spawns of a barred orphan that already answered are stopped first.
    - A finished job still named as holding the daemon's publish has every running process of the job stopped.
    - A dead job that answers for the shared checkout is left for a later scan while another job runs there and
      the tree is dirty.
    - Before such a job is buried, its uncommitted edit is kept as a patch in the bundle and the tree is returned
      to its last commit; an edit that stays on the tree halts the daemon.
    - Such a job that is finalized while its uncommitted work stands on the tree halts the daemon; while its session
      still runs within the grace window, or another job runs there, it is left for a later scan.

  Args:
    repo: Repository root containing the expert job tree.
    expert: Name of the expert whose queue holds the bundle.
    jdir: The bundle directory to judge.
    grace_sec: Minimum flagged time before a stuck job is declared dead.

  Returns:
    1 when the bundle was newly marked dead, otherwise 0.

  Raises:
    OSError: When a marker of the bundle cannot be read or written.
  """
  # guard: only real bundles are queue entries
  if not is_job_bundle(jdir):
    return 0

  # a bundle carrying no marker at all is an abandoned dispatch rather than one still being
  # assembled: nothing will ever arm it, so it is buried once it outlives the same grace a
  # stuck claim gets, which puts it in front of the doctor and inside the collector's reach
  if _is_abandoned_bundle(jdir):
    if time.time() - jdir.stat().st_mtime >= grace_sec:
      return _mark_dead(repo, expert, jdir, _build_dead_json(jdir, expert, jdir.name, time.time()))
    return 0

  # guard: job CANCELLED — the operator killed its executor deliberately; not a death. Asked before READY, which
  # a cancellation takes away
  if (jdir / JobMarker.CANCELLED).exists():
    if not _is_claimant_alive(jdir):
      _settle_lost_spend(repo, expert, jdir)
    return 0

  # guard: job never reached READY — still being assembled
  if not (jdir / JobMarker.READY).exists():
    return 0

  # guard: job already DONE — terminal state reached
  if (jdir / JobMarker.DONE).exists():
    # a closed job still named as holding the publish has a spawn that outlived its answer; it is stopped
    if (jdir / JobArtifact.PUBLISH_HELD).exists() and spawn_teardown.kill_spawns_of(jdir):
      sys.stderr.write(f"dead-scan: killed lingering spawn of closed job {expert}/{jdir.name}\n")
    return 0

  # guard: job already DEAD — skip to keep idempotent
  if (jdir / JobMarker.DEAD).exists():
    return 0

  # guard: no PID file — job is queued, not claimed
  if not (jdir / JobMarker.PID).exists():
    return 0

  # a claimant that is gone reads no more of its session, so what it kept of the spend is complete and is counted
  # now, however the job closes
  alive = _is_claimant_alive(jdir)
  if not alive:
    _settle_lost_spend(repo, expert, jdir)

  # Domain(runtime.job-execution):
  # # Grace window before a claimed job is declared dead
  # A job whose claimant process is gone is not immediately buried: the first sighting
  # opens a grace window instead of a verdict, since the process that recorded the claim
  # is the pump itself, and a pump killed by its own routine timeout can look dead while
  # the expert subprocess it spawned is still seconds away from writing its result. Only
  # a job still unclaimed once that window elapses is declared dead; a claimant seen alive
  # again before then cancels the window rather than shortening it on a later scan.

  # the candidate marker records when this job was first seen unclaimed
  candidate = jdir / JobMarker.DEAD_CANDIDATE

  # a claimant process still running leaves the job alone
  if alive:
    # a live claimant means the job was re-claimed after the earlier sighting;
    # a stale marker must not shortcut the grace window on a later scan.
    candidate.unlink(missing_ok = True)
    return 0

  # claimant died after the expert finished — finalize instead of marking dead, unless the run committed
  # although barred, which closes the job as failed
  if (jdir / JobFile.RESPONSE).exists():
    # guard: a barred job's spawn not yet proven gone could still commit, so the job waits for a later scan
    if not _settle_orphan(repo, jdir):
      return 0
    if _judge_orphan(repo, expert, jdir):
      _append_jobs_log(repo, expert, jdir.name, _classify_finished(jdir))
      return 0
    # guard: the edit on the tree may still be committed, or be another job's, so the job waits for a later scan
    if _is_edit_unsettled(repo, jdir, grace_sec):
      return 0
    _finalize_orphaned_job(repo, jdir)
    _append_jobs_log(repo, expert, jdir.name, _classify_finished(jdir))
    return 0

  # first sighting — open the grace window instead of marking dead
  if grace_sec > 0 and not candidate.exists():
    candidate.touch()
    return 0

  # an open grace window gives a surviving subprocess time to respond
  if grace_sec > 0 and time.time() - candidate.stat().st_mtime < grace_sec:
    return 0

  # the dead record is composed before the last-moment response check below
  blob = _build_dead_json(jdir, expert, jdir.name, time.time())

  # response landed during this scan — finalize instead of marking dead, unless the run committed although barred
  if (jdir / JobFile.RESPONSE).exists():
    # guard: a barred job's spawn not yet proven gone could still commit, so the job waits for a later scan
    if not _settle_orphan(repo, jdir):
      return 0
    if _judge_orphan(repo, expert, jdir):
      _append_jobs_log(repo, expert, jdir.name, _classify_finished(jdir))
      return 0
    # guard: the edit on the tree may still be committed, or be another job's, so the job waits for a later scan
    if _is_edit_unsettled(repo, jdir, grace_sec):
      return 0
    _finalize_orphaned_job(repo, jdir)
    _append_jobs_log(repo, expert, jdir.name, _classify_finished(jdir))
    return 0

  # Domain(runtime.job-execution):
  # # A dead job leaves no live session behind
  # An expert spawn runs in its own process session, apart from the pump that started it. A supervised
  # daemon restart or a routine-timeout kill of the pump therefore takes down only the pump's group,
  # while the spawn keeps running on its own, for days if nothing stops it. So a job declared dead after
  # its grace window first has every process of the job torn down, those it started included, and only then is it
  # buried, as far as the host's process table can be read. A job barred from committing waits until its spawn is
  # proven gone, since a surviving spawn could still commit; any other job is buried after the teardown attempt
  # even when a spawn could not be found or stopped, as on a host with no process table. One case waits longer:
  # while another job runs on the shared checkout and the tree is dirty, a dead job that answers for that checkout
  # is left for a later scan, because its unfinished edit cannot be told apart from the running one's.

  # a spawn that outlived its pump (a daemon restart, a routine-timeout kill) sits in its
  # own session and would run on for days; it is torn down before the job is buried
  if spawn_teardown.kill_spawns_of(jdir):
    sys.stderr.write(f"dead-scan: killed orphaned spawn of {expert}/{jdir.name}\n")

  # guard: a barred job's spawn not yet proven gone could still commit after the burial, so the job waits
  if not _settle_orphan(repo, jdir):
    return 0

  # with no spawn left to commit, a barred job that committed is closed as failed rather than buried
  if _judge_orphan(repo, expert, jdir):
    _append_jobs_log(repo, expert, jdir.name, _classify_finished(jdir))
    return 0

  # guard: while another job runs on this checkout its unfinished edit cannot be told apart, so the job waits
  if _answers_for_tree(jdir) and spawn_teardown.has_running_job(repo) and check_working_tree(repo) is not None:
    return 0

  # the edit is put away before the burial, so the record names the patch; one that stays on the tree halts the queue
  outcome = _put_away_leftover(repo, jdir, blob)
  marked = _mark_dead(repo, expert, jdir, blob)
  if outcome is not None:
    _halt_over_leftover(repo, expert, jdir, outcome)
  return marked


def _is_claimant_alive(jdir: Path) -> bool:
  """
  Tell whether the process that claimed a job is still running.

  Args:
    jdir: Job bundle directory.

  Returns:
    True while the recorded process runs; False when it is gone or no readable record names it.
  """
  # an unreadable, garbled or missing marker reads the same as a claimant that is gone
  try:
    return commit_guard.is_pid_alive(int((jdir / JobMarker.PID).read_text(encoding = "utf-8").strip()))
  except (OSError, ValueError):
    return False


def _settle_orphan(repo: Path, jdir: Path) -> bool:
  """
  Stop every spawn still running for a barred job whose claimant is gone, and report whether none is left.

  Notes:
    - Signals the process groups of the job's spawns and may block for up to two kill grace windows per group.
    - Once no spawn is left, records that proof for the job, which ends any overlap with a later claim and lifts the
      job's hold on the daemon's publish.

  Args:
    repo: Repository root whose error ledger and job tree the proof is recorded in.
    jdir: The job's bundle directory.

  Returns:
    True when the job is not barred, or no spawn of it is left running; False when one survived or the process
    table could not be read.
  """
  # guard: only a barred job's late commit matters here
  if commit_guard.read_barred_identity(jdir) is None:
    return True

  # every spawn found is stopped, then the table is read again for proof
  for pid in commit_guard.find_spawn_pids(jdir) or []:
    spawn_teardown.kill_pid_group(pid)

  # guard: a spawn survived, or the table cannot be read
  if commit_guard.find_spawn_pids(jdir) != []:
    return False

  # the proof is kept: it ends any overlap with a later claim and lifts the job's hold on the publish
  commit_guard.note_spawns_gone(repo, jdir)
  return True


def _judge_orphan(repo: Path, expert: str, jdir: Path) -> bool:
  """
  Hold a job whose claimant is gone to its bar on committing, as a finished run is held to it.

  Notes:
    - Records the commits the job made since it was last judged and raises the `forbidden_commit` halt over them.
    - When the job committed although barred, now or in an earlier sweep, closes it as a logical failure.
    - When its commits could not be listed and none was found before, raises the same halt and leaves the job as it
      stands.

  Args:
    repo: Repository root the job ran on.
    expert: Name of the expert whose queue holds the job.
    jdir: The job's bundle directory.

  Returns:
    True when the job committed although barred and was closed; False otherwise.
  """
  # what the job committed since it was last judged is recorded; an unverifiable listing only halts
  verdict = commit_guard.judge(repo, jdir)
  if verdict is not None:
    commit_guard.record(repo, expert, jdir, verdict, triggered_by = PUMP_ROUTINE, on_halt = record_halt)

  # a job that never committed although barred, now or by an earlier sweep's finding, is reconciled as usual
  if not commit_guard.is_tainted(jdir):
    return False

  # a job that committed although barred is failed, never finalized as a success nor buried
  _write_error(jdir, JobErrorCategory.LOGICAL, _FORBIDDEN_COMMIT_FAILURE)
  return True



# ----------------------------------------------------------------------------------------
class _ExpertDirtyTreeError(Exception):
  """
  Signals that a successful expert run left uncommitted changes behind.

  Raised by `_process_one` after the post-Claude working-tree check finds dirty paths.
  Caught at the pump level to abort processing of any further READY jobs on the current
  tick, since the daemon-wide halt block has already been written.

  Attributes:
    expert: Name of the expert whose run was responsible.
    job_id: Identifier of the job that left the dirty state.
    dirty_paths: Repository-relative paths reported as dirty.
  """

  def __init__(self, expert: str, job_id: str, dirty_paths: list[str]):
    """
    Initialize the exception with the offending job's attribution.

    Args:
      expert: Name of the expert whose run left the dirty state.
      job_id: Identifier of the job that produced the failure.
      dirty_paths: Repository-relative paths reported as dirty.
    """
    # the exception's message names the expert and the job
    super().__init__(f"expert {expert!r} left dirty tree at job {job_id!r}")

    # the attribution the pump's halt record reads
    self.expert = expert
    self.job_id = job_id
    self.dirty_paths = dirty_paths



# ----------------------------------------------------------------------------------------
class _ExpertForbiddenCommitError(Exception):
  """
  Failure of a job barred from committing in the repository that moved the shared checkout's branch.

  Caught at the pump level to abort processing of any further READY jobs on the current tick, since the
  daemon-wide halt block has already been written.

  Attributes:
    expert: Name of the expert whose run was responsible.
    job_id: Identifier of the job that committed.
  """

  def __init__(self, expert: str, job_id: str):
    """
    Initialize the exception with the offending job's attribution.

    Args:
      expert: Name of the expert whose run committed.
      job_id: Identifier of the job that committed.
    """
    # the exception's message names the expert and the job
    super().__init__(f"expert {expert!r} committed in the repository at job {job_id!r}")

    # the attribution the pump's halt summary reads
    self.expert = expert
    self.job_id = job_id



# ----------------------------------------------------------------------------------------
class _DaemonSettingError(ValueError):
  """
  Configuration error for a `daemon` retry setting that is not a non-negative whole number.
  """
  pass



# ----------------------------------------------------------------------------------------
class _ProviderHeldError(Exception):
  """
  Failure of a run whose provider refused its requests or could not be reached.

  Signals that the job went back to the queue with its attempt unspent and that its provider alone is held, so the
  jobs of every other provider go on.

  Attributes:
    expert: Name of the expert whose run failed.
    job_id: Identifier of the job whose run failed.
  """

  def __init__(self, expert: str, job_id: str):
    """
    Record which expert's run and which job the provider let down.

    Args:
      expert: Name of the expert whose run failed.
      job_id: Identifier of the job whose run failed.
    """
    # the exception's message names the expert and the job
    super().__init__(f"expert {expert!r} was refused by its provider at job {job_id!r}")

    # the attribution kept for whoever reads the error
    self.expert = expert
    self.job_id = job_id



# ----------------------------------------------------------------------------------------
class _SessionTimeLimitError(Exception):
  """
  Signal that an expert session ran past its time limit and was killed.

  Carries the output the session produced before the kill, so the caller can keep it as the job's transcript.

  Attributes:
    stdout: Standard output captured up to the kill.
    stderr: Standard error captured up to the kill.
  """

  def __init__(self, *, stdout: str, stderr: str):
    """
    Capture the output a killed session produced so the caller can keep it.

    Args:
      stdout: Standard output captured up to the kill.
      stderr: Standard error captured up to the kill.
    """
    # the base exception carries a fixed message
    super().__init__(_SESSION_TIME_LIMIT_MESSAGE)

    # the output so far, kept as the job's transcript
    self.stdout = stdout
    self.stderr = stderr


class _SessionLaunchHeldError(Exception):
  """
  Signal that the host held an expert session at its launch and the session was killed.

  Carries the account of what holds the launch and the output the session produced before the kill, so the caller
  can report the fault and keep the output.

  Attributes:
    detail: What holds the launch, as the launch probe named it.
    stdout: Standard output captured up to the kill.
    stderr: Standard error captured up to the kill.
  """

  def __init__(self, *, detail: str, stdout: str, stderr: str):
    """
    Capture what holds the launch and the output the killed session produced so the caller can report both.

    Args:
      detail: What holds the launch, as the launch probe named it.
      stdout: Standard output captured up to the kill.
      stderr: Standard error captured up to the kill.
    """
    # the exception's message is what holds the launch
    super().__init__(detail)

    # the probe's account and the output so far
    self.detail = detail
    self.stdout = stdout
    self.stderr = stderr


class _PumpEnvironmentError(Exception):
  """
  Failure of the checkout itself rather than of the job being processed.

  Marks a fault such as an unusable daemon setting, a settings file that cannot be prepared, an expert binary
  missing from PATH, a work-tree check that fails after a finished run, or a job that cannot be closed. The pump
  raises it instead of closing the job, so the job is left as it stands.

  Attributes:
    unclosable: The jobs and queue folders the call could neither close nor reconcile, one entry each.
  """

  def __init__(self, message: str, *, unclosable: list[str] | None = None):
    """
    Initialize the exception with its message and the jobs the call could not close or reconcile.

    Args:
      message: The one-line account of the fault.
      unclosable: The call's entries, each `<expert>/<job>: <reason>` or `<expert>: <reason>`; none when omitted.
    """
    # the exception's message is the one-line account of the fault
    super().__init__(message)

    # the entries the call could not close, for the caller to report
    self.unclosable: list[str] = list(unclosable or [])



# ----------------------------------------------------------------------------------------

def _split_tool_entries(value: str) -> list[str]:
  """
  Split the value of an agent's `tools:` field into its tool entries.

  An entry ends only at a comma outside parentheses, so a tool with a parenthesised argument
  list, such as `Agent(a, b)`, stays one entry with its list. An unclosed parenthesis keeps
  the rest of the value in one entry.

  Args:
    value: The text after `tools:` in the agent's frontmatter.

  Returns:
    The entries in their declared order, trimmed, with blank ones dropped.
  """

  entries: list[str] = []
  current: list[str] = []
  depth = 0

  # one pass over the value: only a separator outside every pair of parentheses ends an entry
  for char in value:
    if char == _TOOL_ARGS_OPEN:
      depth += 1
    elif char == _TOOL_ARGS_CLOSE:
      depth = max(depth - 1, 0)
    if char == _TOOL_SEPARATOR and depth == 0:
      entries.append("".join(current))
      current = []
    else:
      current.append(char)
  entries.append("".join(current))

  # a blank entry names no tool
  return [ entry.strip() for entry in entries if entry.strip() ]


# Decision: kept, not retired, even though `Agent` being a mandatory `tools:` member on every
# canon-conformant agent (`Agent` is itself excluded from `_READ_ONLY_TOOLS` since a dispatched
# subagent can write) makes this function unreachable today — no agent can be classified
# read-only under that rule, so the dirty-tree carve-out below never fires. Retiring it would
# silently treat a future minimal agent (one that genuinely never writes and never dispatches)
# as write-capable instead; keeping it honest costs nothing and pays off the day the
# mandatory-`Agent` rule gains an exception.

def _agent_is_read_only(agent_path: Path) -> bool:
  """
  Return whether the agent declared at the given path can only read.

  An agent is considered read-only when its frontmatter `tools:` field is present
  and lists only members of the known read-only tool set. When the field is absent,
  empty, unparsable, or includes any tool outside that set, the agent is treated as
  write-capable so the post-Claude dirty-tree check applies to its runs. An agent whose
  tools include `Agent`, bare or with a list of subagent types, is write-capable too,
  since a dispatched subagent can write. A tool entry that carries an argument list never
  counts as a read-only tool.

  Args:
    agent_path: Path to the agent definition file.

  Returns:
    True only when every declared tool is a bare member of the known read-only set and
    none of them is `Agent`; False otherwise.
  """

  # Domain(runtime.job-execution):
  # # What makes an agent read-only
  # An agent counts as read-only only when every tool it declares is one that never writes to the repository. The
  # ability to dispatch subagents is not such a tool: a dispatched subagent can write, so an agent that may dispatch
  # one, whether of any type or of a listed few, is write-capable however read-only its other tools are. A tool entry
  # that carries an argument list is never taken for the plain read-only tool of that name. Any doubt, an unreadable
  # definition or no declared tools, leaves the agent write-capable.

  # guard: a definition that cannot be read, or one without a closed frontmatter, leaves the agent write-capable
  if (lines := read_agent_frontmatter(agent_path)) is None:
    return False
  for line in lines:
    # not the tools field — keep scanning
    # waiver: external Claude Code stream-json field name, not an internal key
    if not line.startswith("tools:"):
      continue
    # waiver: external Claude Code stream-json field name, not an internal key
    value = line[len("tools:"):].strip()

    # guard: tools field present but empty — treat as write-capable
    if not value:
      return False
    entries = _split_tool_entries(value)

    # guard: the `Agent` tool in either form lets the agent write through a subagent
    if any(entry.partition(_TOOL_ARGS_OPEN)[0].strip() == _AGENT_TOOL for entry in entries):
      return False

    # an entry with an argument list is in no set of bare names, so it keeps the agent write-capable
    return bool(entries) and set(entries).issubset(_READ_ONLY_TOOLS)
  return False


def _expert_priority(experts: Mapping[str, object], expert: str) -> int:
  """
  Return the queue priority of one expert.

  Args:
    experts: The effective `experts` settings section.
    expert: Expert key, the name of the expert's job directory.

  Returns:
    The entry's priority, or the default when the entry is absent or its value is not an integer.
  """

  # Domain(runtime.jobs):
  # # Expert queue priority
  # Each expert may carry a queue priority, a whole number. A lower number is served earlier. An expert
  # without one sits at the shared default of one hundred, the same default and direction as the
  # priority of a routine.
  # The order is strict. Work of a later-priority expert is never served while work of an earlier
  # priority is waiting, so a background expert can starve, and that is intended.
  # Within one priority the job that became ready first is served first, whichever expert it belongs to.
  # The priority is read from the settings at every pick, so a change reaches jobs that are already
  # waiting. A value that is not a whole number counts as the default.

  # an unregistered expert, or a malformed entry, carries no priority of its own
  entry = experts.get(expert)
  value = entry.get(EXPERT_PRIORITY_KEY) if isinstance(entry, dict) else None
  return value if is_expert_priority(value) else DEFAULT_EXPERT_PRIORITY


def _is_system_stuck(repo: Path) -> bool:
  """
  Report whether the runtime is in the state that narrows the pump's queue.

  Mirrors the daemon loop's own `system_stuck` reading — a standing halt block, or a working
  tree already dirty or unreadable — so the pump and the loop never disagree about which condition holds.

  Args:
    repo: Repository root being checked.

  Returns:
    True when a halt stands, the working tree carries uncommitted changes, or the tree could not be read inside a
    git checkout.
  """
  return runtime_state.get_halted(repo) is not None or check_working_tree(repo) is not None


def _record_stray_copy_warning(repo: Path, expert_name: str, jdir: Path, detail: str) -> None:
  """
  Record a warning incident about a job's stray result copies, whether they were removed or their removal failed.

  Notes:
    - Writes a `job_error` incident with severity `warn` and cause `stray_result_copy` to the repository's error
      ledger, keyed on the job.

  Args:
    repo: Repository root whose error ledger receives the incident.
    expert_name: Name of the expert whose job left the copies.
    jdir: Path to the job directory the incident is keyed on.
    detail: One-line description of what the removal did.
  """
  error_ledger.record(repo, {
    IncidentKey.INCIDENT: f"job:{expert_name}/{jdir.name}", IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.JOB_ERROR, IncidentKey.CAUSE: _STRAY_COPY_CAUSE,
    IncidentKey.SEVERITY: IncidentSeverity.WARN, IncidentKey.ACTOR: IncidentActor.PUMP,
    IncidentKey.EXPERT: expert_name, IncidentKey.JOB_ID: jdir.name,
    IncidentKey.DETAIL: detail, IncidentKey.REFS: { "jdir": str(jdir) },
  })


def _record_unclosable(repo: Path, unclosable: list[str]) -> None:
  """
  Record in the error ledger every job or expert queue folder a call could neither close, reconcile nor list.

  Notes:
    - Writes one opened `job_error` incident with cause `job_unclosable` per entry, keyed on the job, or on the
      expert for a queue folder that could not be listed.

  Args:
    repo: Repository root whose error ledger receives the incidents.
    unclosable: The call's entries, each `<expert>/<job>: <reason>` or `<expert>: <reason>`.
  """
  # one incident per entry: the name before the first colon keys it, the rest is the reason
  for entry in unclosable:
    name, _colon, reason = entry.partition(": ")
    expert_name, _slash, job_id = name.partition("/")
    error_ledger.record(repo, {
      IncidentKey.INCIDENT: f"job:{name}", IncidentKey.PHASE: IncidentPhase.OPENED,
      IncidentKey.KIND: IncidentKind.JOB_ERROR, IncidentKey.CAUSE: _UNCLOSABLE_CAUSE,
      IncidentKey.SEVERITY: IncidentSeverity.ERROR, IncidentKey.ACTOR: IncidentActor.PUMP,
      IncidentKey.EXPERT: expert_name, IncidentKey.JOB_ID: job_id,
      IncidentKey.DETAIL: reason,
    })


def _record_unavailable_plugins(repo: Path, expert_name: str, jdir: Path,
                                unavailable: Mapping[str, PluginUnavailableKind]) -> None:
  """
  Warn on a job that the plugins its expert lists cannot reach it.

  Notes:
    - Records one `job_error` incident of severity `warn` in the error ledger, naming every unavailable plugin
      with its reason; records nothing when the mapping is empty.

  Args:
    repo: Repository root whose error ledger receives the incident.
    expert_name: Name of the expert the job runs for.
    jdir: Path to the job directory the warning is charged to.
    unavailable: Listed plugins the job cannot load, each mapped to the reason.
  """

  # guard: every plugin the expert names reaches the job, so there is nothing to report
  if not unavailable:
    return

  # one warning per job names every plugin it runs without and why
  error_ledger.record(repo, {
    IncidentKey.INCIDENT: f"job:{expert_name}/{jdir.name}", IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.JOB_ERROR, IncidentKey.CAUSE: _PLUGIN_UNAVAILABLE_CAUSE,
    IncidentKey.SEVERITY: IncidentSeverity.WARN, IncidentKey.ACTOR: IncidentActor.PUMP,
    IncidentKey.EXPERT: expert_name, IncidentKey.JOB_ID: jdir.name,
    IncidentKey.DETAIL: _PLUGIN_UNAVAILABLE_DETAIL + "; ".join(
      f"{name}: {reason}" for name, reason in unavailable.items()
    ),
  })


def _update_halt_after_run(repo: Path, expert_name: str, jdir: Path) -> bool:
  """
  Settle the daemon's halt state after a successful expert run on the shared working tree.

  A tree left clean by the run leaves the queue running. Uncommitted dirt that remains once the job's own stray
  result copies are discarded halts the queue, with the job that ran last named as the trigger. A tree that could
  not be read inside a git checkout halts the queue the same way.

  Notes:
    - May delete the job's byte-identical stray result copies under the repository's top-level `result/`. When the
      tree could not be read, no copies are looked for or removed and no stray-copy warning is recorded; the halt
      alone names the condition.
    - May record a `job_error` incident of severity `warn` and cause `stray_result_copy` in the error ledger. A
      removal that failed always records it, with the failure named in the detail, whether the tree is then
      clean or still dirty (the halt is raised as well). A successful removal records it only when the removed
      copies were the only dirt.
    - Touches the job's DONE marker when dirt remains; the job's `response.json` stays as the expert wrote it,
      so the answer is collected once the halt lifts.
    - Writes the daemon-wide halt block with the dirty paths and opens the `halt:<repo>` incident when dirt
      remains; a halt block already standing is never overwritten.
    - A halt-exempt job raises no halt, since its dirt is the triage it was dispatched to perform.

  Args:
    repo: Repository root in which the expert ran.
    expert_name: Name of the expert whose run is being checked.
    jdir: Path to the job directory whose state is being finalised.

  Returns:
    True when a halt stands for the remaining dirt (the caller raises the halt exception), False when the tree
    was clean, the job is halt-exempt, or only stray result copies were dirty and are gone.
  """

  # Domain(runtime.job-execution):
  # # Shared-checkout dirty-tree halt
  # A job run against the shared working tree is judged more strictly than an isolated one:
  # any uncommitted dirt it leaves behind is now sitting on the exact tree every other queued
  # job will run against next, so it stops the whole queue rather than just failing the one
  # job that caused it. This is the reason the shared checkout gets a daemon-wide halt where
  # an isolated worktree only fails its own job — the blast radius of the same mistake is
  # different depending on whose tree it landed in. A tree that cannot be read after the job is
  # never taken for a clean one: it stops the queue exactly like leftover dirt. No copies are
  # looked for or removed then, since the tool that would tell which files are stray cannot be
  # asked, so the job is not blamed for a stray copy and the stop alone names the condition.
  # The same holds for the queue before a job starts — while the tree is not known clean, only
  # jobs marked as triage of the stuck condition are served.
  # One kind of dirt is not held against the queue: a copy of the job's own result files left
  # under the repository's top-level result directory, because the job wrote its result
  # relative to the clone root instead of its own job directory. Such a copy carries no work
  # of its own, and stopping every queued job for hours over a duplicate would be out of
  # proportion to the slip. Before the tree is judged, copies whose content is byte-identical
  # to the result of the job that just finished are removed; the identical content is the
  # proof that the copy is that job's and nobody else's. If that alone leaves the tree clean,
  # the queue is not stopped, and the slip is kept as a warning naming the expert and the
  # job. Any other dirt — another path, differing content, a tracked file — gets no such
  # leniency: the queue stops as above, and the halt describes the dirt that remains after
  # the copies are gone, not the copies.
  # A job whose claimant died after the job had answered is judged the same way when the runtime closes it, so its
  # leftovers do not go unnoticed. A job that died without an answer is treated differently: its unfinished edit is
  # first put away as a patch, and the queue stops only when that cannot be done. The dirt is attributed to the job
  # that ran last rather than proven to belong to it: the tree is shared, so the job being closed at that moment is
  # the best available signal and nothing more. That is exactly why the job's own answer is not touched — a job
  # blamed by proximity must not also lose the work it actually delivered. For the same reason the blame only
  # sticks once: a halt already standing was raised by whoever met the condition first and keeps its own account of
  # it, while the job dispatched to clear that very condition is judged by whether it cleared it, never by the dirt
  # it worked through.

  # a clean working tree leaves nothing to judge
  if (dirty := check_working_tree(repo)) is None:
    return False

  # guard: a halt-exempt job's dirt is the triage it was sent to do, never a contract breach
  if queue_block.is_halt_exempt(jdir):
    return False

  # the job's byte-identical result copies go first; a removal that fails midway may already have deleted some.
  # A tree that could not be read gives nothing to look for copies in: git cannot be asked, so none is
  # removed, the job is not blamed for one, and the halt alone names the condition
  removed: list[str] = []
  failure: str | None = None
  try:
    if dirty != [ UNREADABLE_TREE_LINE ]:
      removed = recover.delete_stray_result_copies(repo, jdir)
  except (OSError, subprocess.CalledProcessError) as error:
    failure = str(error)

  # once anything was removed or the removal failed, the tree is read afresh
  dirty = check_working_tree(repo) if removed or failure is not None else dirty

  # a failed removal is never dropped: it is kept as the warning whether or not the queue stops over what is left
  if failure is not None:
    _record_stray_copy_warning(repo, expert_name, jdir, f"stray-copy removal failed: {failure}")
  # removed copies that were the only dirt are kept as the warning in place of a halt
  elif removed and dirty is None:
    _record_stray_copy_warning(repo, expert_name, jdir, f"removed stray result copies: {', '.join(removed)}")

  # nothing is left on the tree, so the queue goes on without a halt
  if dirty is None:
    return False

  # the job's own answer is not the dirt's verdict: the response stays exactly as the expert
  # wrote it and the bundle closes with its original outcome, so the collector lands the work
  # once the halt lifts. The halt block below carries the attribution instead.
  (jdir / JobMarker.DONE).touch()

  # guard: a halt already stands — the queue stops either way, but the earlier block's
  # attribution is the one that named the condition first and is never clobbered
  if runtime_state.get_halted(repo) is not None:
    return True

  # nothing stands yet, so this job's run is the first account of the condition
  _raise_dirty_halt(repo, expert_name, jdir, dirty, "; ".join(dirty))
  return True


def _raise_dirty_halt(repo: Path, expert: str, jdir: Path, dirty: list[str], detail: str) -> None:
  """
  Halt the daemon over uncommitted changes attributed to one job.

  Notes:
    - Writes the daemon-wide halt block, counts the halt and opens the `halt:<repo>` incident.

  Args:
    repo: Repository root whose tree is dirty.
    expert: Name of the expert that owned the job.
    jdir: The job's bundle directory.
    dirty: The dirty lines of the tree.
    detail: Text of the incident.
  """
  runtime_state.set_halted(repo, {
    HaltKey.HALTED_SINCE: time.time(),
    HaltKey.TRIGGERED_BY: PUMP_ROUTINE,
    HaltKey.REASON: HaltReason.UNCOMMITTED_CHANGES,
    HaltKey.DIRTY_PATHS: dirty,
    IncidentKey.EXPERT: expert,
    IncidentKey.JOB_ID: jdir.name,
  })

  # the fresh halt is counted and opens the incident the recover skill reads
  record_halt(repo, reason = HaltReason.UNCOMMITTED_CHANGES, triggered_by = PUMP_ROUTINE, detail = detail,
              expert = expert, job_id = jdir.name)


def _resolve_base_branch(repo: Path) -> str | None:
  """
  Read the daemon's configured base branch, for `workspace: branch` restoration.

  Args:
    repo: Repository root whose settings file is consulted.

  Returns:
    The `daemon.git.base_branch` value, or None when the daemon's git sync is not configured.
  """
  daemon = load_section(repo / SettingsFile.REL, SettingsKey.DAEMON)
  git_cfg = daemon.get(DaemonKey.GIT) or {}
  return git_cfg.get(GitConfigKey.BASE_BRANCH)



# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class _JobWorktree:
  """
  An isolated job's worktree, ready for the spawn.

  Attributes:
    path: The worktree directory.
    branch_created: Whether this attempt created the job branch.
    branch_preexisted: Whether the branch existed before the job's first attempt.
    pre_spawn_tip: The branch tip after the base merge and before the spawn; None when the tip cannot be read.
    first_claim_tip: The branch tip the job's first attempt found before its base merge; None when it is unknown.
  """

  # The worktree directory.
  path: Path
  # Whether this attempt created the job branch.
  branch_created: bool
  # Whether the branch existed before the job's first attempt.
  branch_preexisted: bool
  # The branch tip after the base merge and before the spawn; None when it cannot be read.
  pre_spawn_tip: str | None
  # The branch tip the job's first attempt found before its base merge; None when it is unknown.
  first_claim_tip: str | None



# ----------------------------------------------------------------------------------------
def _start_job_worktree(jdir: Path,
                        mgr: WorktreeTaskManager,
                        cfg: dict,
                        *,
                        branch: str,
                        start_point: str | None,
                        base_ref: str,
                        bootstrap_cmd: str | None) -> _JobWorktree | None:
  """
  Provide a ready worktree for an isolated job, its branch carrying base and its environment bootstrapped.

  A worktree slot an earlier session of the job left occupied is freed first, its uncommitted work kept as a patch
  file in the job bundle (`JobArtifact.WORKTREE_LEFTOVER`); a leftover that cannot be removed fails the job like a
  failed worktree creation. The record of the base merge is written into the job's `context/` as soon as the merge
  lands, and a merge whose record cannot be written is taken back off the branch. A damaged record of an earlier
  claim fails the job before anything is created. At the job's first attempt the branch tip found before the base
  merge is kept in the bundle, and every later attempt reads it back as the tip the job started from.

  Args:
    jdir: Job bundle directory a failure is written to.
    mgr: Manager of the repository's job worktrees.
    cfg: Parsed `config.json` of the job.
    branch: The job branch, created when absent.
    start_point: Commit-ish a fresh branch forks off, or None for fresh base.
    base_ref: The ref base is merged from.
    bootstrap_cmd: The configured bootstrap command, or None.

  Returns:
    The ready worktree, or None when a step failed, a leftover worktree cannot be removed, or an earlier claim's
    record is damaged. The job error is then written and the removal of any worktree created is attempted; one
    whose removal fails is left for the orphan collection.

  Raises:
    OSError: When the bundle cannot record the branch origin, the first attempt's branch tip or the base merge, or
      git cannot be run; the worktree is removed first. A base merge whose record cannot be written is taken back
      off the branch, or the error says it could not be.
  """
  # the record of an earlier claim's merge is read before anything is created, so a damaged one costs no merge
  try:
    earlier = _read_base_merge_conflicts(jdir)
  except ValueError as error:
    _write_error(jdir, JobErrorCategory.LOGICAL, str(error))
    return None

  # a worktree an earlier session of this job left behind keeps its uncommitted work in the bundle and frees the
  # slot, and the job's own worktree is then made on its branch, fresh or continued
  try:
    mgr.clear_leftover(jdir.name, jdir / JobArtifact.WORKTREE_LEFTOVER.format(attempt = _count_earlier_claims(jdir)))
    worktree_dir, branch_created = mgr.create(jdir.name, branch, start_point = start_point)
  except WorktreeStartError as error:
    _write_error(jdir, JobErrorCategory.LOGICAL, f"workspace: branch worktree failed: {error}")
    return None

  # whether the job continues earlier work is fixed at its first attempt, before anything can fail it, and base comes
  # into the branch before anything else sees the tree, so the merge commit never counts as the job's own work; the
  # worktree already exists, so none of these steps may leave it behind
  try:
    branch_preexisted = _ensure_branch_origin(jdir, branch_created = branch_created)
    first_claim_tip = _ensure_first_claim_tip(jdir, _worktree_head(worktree_dir))
    base_merge = mgr.merge_base_into_branch(worktree_dir, base_ref, author = _parse_merge_author(cfg))

    # the record is written as soon as the merge lands, so a failure later in this claim cannot lose it; a record
    # that cannot be written takes the merge back off the branch, so the next claim merges and records it again
    try:
      _write_base_merge(jdir, base_merge, earlier)
    except OSError as error:
      undo_failure = mgr.undo_merge(worktree_dir, base_merge)

      # a merge left on the branch unrecorded is named in the failure, never left silent
      if undo_failure is not None:
        raise OSError(f"{JobFile.BASE_MERGE} could not be written ({error}), and the merge could not be taken back "
                      f"off the branch: {undo_failure}") from error
      raise
  except WorktreeMergeError as error:
    mgr.remove(worktree_dir)
    _write_error(jdir, JobErrorCategory.TRANSIENT, f"workspace: branch base merge failed: {error}")
    return None
  except OSError:
    mgr.remove(worktree_dir)
    raise

  # rebuild the gitignored execution environment the worktree does not materialise
  bootstrap_error = mgr.bootstrap(worktree_dir, bootstrap_cmd)

  # guard: a broken environment must fail the job before the spawn, not confuse the agent mid-run
  if bootstrap_error is not None:
    mgr.remove(worktree_dir)
    _write_error(jdir, JobErrorCategory.TRANSIENT, f"workspace: branch {bootstrap_error}")
    return None

  # the tip before the spawn anchors the did-anything-land check — on a continuation the
  # branch already carries earlier rounds' commits, so "commits over base" would not do
  return _JobWorktree(worktree_dir, branch_created, branch_preexisted, _worktree_head(worktree_dir), first_claim_tip)


def _commit_after_run(tree: Path, cfg: dict, expert: str, job_id: str) -> None:
  """
  Commit the uncommitted files under the path prefixes a job's config names, under the expert's identity.

  Notes:
    - Runs `git add` and then the commit with an explicit pathspec of the prefixes that hold changes, in `tree`.
    - A job whose config names no prefix, or whose prefixes hold no change, commits nothing.
    - A failed git call is reported on stderr and leaves the files as they are; never raises.

  Args:
    tree: The working tree the session ran in.
    cfg: Parsed `config.json` of the job.
    expert: The expert's name, named in the commit message.
    job_id: The job's id, named in the commit message.
  """
  prefixes = cfg.get(JobConfigKey.COMMIT_AFTER_RUN) or []

  # only the prefixes that hold a change are named, since git refuses a pathspec that matches nothing
  changed = [
    prefix for prefix in prefixes
    if isinstance(prefix, str) and prefix and _has_changes(tree, prefix)
  ]

  # guard: nothing under the named prefixes changed
  if not changed:
    return

  # the commit is authored under the expert's own identity when its config names one
  author = _parse_merge_author(cfg)
  identity = [ "-c", f"user.name={author[0]}", "-c", f"user.email={author[1]}" ] if author else []
  message = f"chore: keep the run files of {expert} job {job_id}"
  steps = (
    ( "add", [ "add", "--", *changed ] ),
    ( "commit", [ *identity, "commit", "-q", "-m", message, "--", *changed ] ),
  )
  for step, argv in steps:
    # waiver: git CLI vocabulary, not a domain constant
    done = subprocess.run([ "git", *argv ], cwd = str(tree), capture_output = True, text = True, check = False,
                          encoding = "utf-8",
                          # waiver: stdlib decode-error mode, not a domain constant
                          errors = "replace")

    # guard: a failed step leaves the files for the tree check, which reports them; what the add staged is taken
    # back out of the index first, since the index of a shared checkout is the operator's
    if done.returncode != 0:
      sys.stderr.write(f"commit-after-run: {expert}/{job_id}: git {step} failed: {done.stderr.strip()[-500:]}\n")
      # waiver: git CLI vocabulary, not a domain constant
      subprocess.run([ "git", "reset", "-q", "--", *changed ], cwd = str(tree), capture_output = True, check = False)
      return


def _has_changes(tree: Path, prefix: str) -> bool:
  """
  Tell whether anything under one path prefix of a working tree is changed or untracked.

  Args:
    tree: The working tree to look at.
    prefix: The path prefix, relative to the tree.

  Returns:
    True when git lists at least one changed or untracked path under the prefix; False when it lists none or fails.
  """
  # the listing is only tested for being empty, so its bytes are never decoded
  # waiver: git CLI vocabulary, not a domain constant
  done = subprocess.run([ "git", "status", "--porcelain", "-z", "--", prefix ], cwd = str(tree),
                        capture_output = True, check = False)
  return done.returncode == 0 and bool(done.stdout)


def _parse_merge_author(cfg: dict) -> tuple[str, str] | None:
  """
  Return the identity a job's base merge commit is authored under.

  Args:
    cfg: Parsed `config.json` of the job.

  Returns:
    The name and email of the job's `git_author`, or None when either is missing or not a non-empty string.
  """
  git_author = cfg.get(JobConfigKey.GIT_AUTHOR)

  # guard: a `git_author` of any other shape names no identity
  if not isinstance(git_author, dict):
    return None

  # the two parts of the identity, as the expert's own commit environment reads them
  # waiver: keys of the `git_author` block, shared with the expert's own commit environment
  name, email = git_author.get("name"), git_author.get("email")

  # both parts must be usable, or the ambient identity applies
  return (name, email) if isinstance(name, str) and isinstance(email, str) and name and email else None


def _read_base_merge_conflicts(jdir: Path) -> list | None:
  """
  Return the conflict entries of the base-merge record an earlier claim of the bundle wrote.

  Args:
    jdir: Job bundle directory.

  Returns:
    The entries as recorded, or None when the bundle holds no record.

  Raises:
    ValueError: When a record exists but cannot be read or holds no list of conflicts.
  """
  record = jdir / JobIODir.CONTEXT / JobFile.BASE_MERGE
  try:
    conflicts = json.loads(record.read_text(encoding = "utf-8"))[BaseMergeKey.CONFLICTS]
  except FileNotFoundError:
    # no record: no earlier claim of this bundle merged base
    return None
  except (OSError, ValueError, KeyError, TypeError) as error:
    # a record that is there but unreadable leaves what earlier claims lost unknown, which is never read as nothing
    raise ValueError(f"{JobFile.BASE_MERGE} of an earlier claim cannot be read: {type(error).__name__}: {error}") \
      from error

  # guard: the entries must be a list for the next record to carry them on
  if not isinstance(conflicts, list):
    raise ValueError(f"{JobFile.BASE_MERGE} of an earlier claim holds no list of conflicts")
  return conflicts


def _write_base_merge(jdir: Path, merge: BaseMerge, earlier: list | None) -> None:
  """
  Record the base merge of a job's claim in its `context/`, for the expert to redo what the branch lost.

  A claim that made no merge commit keeps a record an earlier claim of the same bundle wrote, since that record
  still describes the last merge into the branch. A claim that made a merge commit writes that merge's top-level
  fields and lists the conflicts of the earlier record ahead of its own, each entry carrying the branch tip from
  before the merge that lost its path. A write that fails leaves the earlier record as it was.

  Args:
    jdir: Job bundle directory.
    merge: What the claim's base merge did.
    earlier: The conflict entries of the record an earlier claim wrote, or None when there is none.

  Raises:
    OSError: When the record cannot be written; an earlier record is then left intact.
  """

  # Domain(runtime.job-execution):
  # # What a retried job still has to redo after base merges
  # A job may be claimed more than once before it finishes, and base may move between the claims. The record of
  # what base overrode therefore belongs to the job, not to one claim: a claim that merged nothing leaves the
  # record as it stands, and a claim that merged again adds what it overrode after what the earlier claims
  # overrode, each path with the branch state from before the merge that lost it, so nothing the job still has to
  # redo drops out of the list.

  # a claim that merged nothing keeps the record of an earlier claim's merge, which still counts
  if merge.merge_commit is None and earlier is not None:
    return

  # the record is written whole into a temp file beside the buckets and renamed over the record, so a write that
  # fails midway leaves the earlier record as it was; the bucket may not exist when the job declared no context
  record = jdir / JobIODir.CONTEXT / JobFile.BASE_MERGE
  record_tmp = jdir / _BASE_MERGE_TMP
  record.parent.mkdir(exist_ok = True)
  text = json.dumps({
    BaseMergeKey.BASE_REF: merge.base_ref,
    BaseMergeKey.BASE_COMMIT: merge.base_commit,
    BaseMergeKey.PRE_MERGE_TIP: merge.pre_merge_tip,
    BaseMergeKey.MERGE_COMMIT: merge.merge_commit,
    BaseMergeKey.CONFLICTS: [ *(earlier or []), *(
      {
        BaseMergeKey.PATH: conflict.path,
        BaseMergeKey.KIND: conflict.kind,
        BaseMergeKey.PRE_MERGE_TIP: merge.pre_merge_tip,
      } for conflict in merge.conflicts
    ) ],
  }, indent = 2)
  try:
    record_tmp.write_text(text, encoding = "utf-8")
    os.replace(record_tmp, record)
  except OSError:
    # the half-written temp file is dropped; the failure itself goes up to the claim
    record_tmp.unlink(missing_ok = True)
    raise


def _worktree_head(worktree: Path) -> str | None:
  """
  Return the commit the worktree's HEAD points at.

  Args:
    worktree: Path to the worktree directory.

  Returns:
    The full commit hash, or None when it cannot be resolved.
  """
  head = subprocess.run(
    # waiver: git CLI vocabulary, not a domain constant
    [ "git", "rev-parse", "HEAD" ], cwd = str(worktree), capture_output = True, text = True, check = False,
    encoding = "utf-8",
    # waiver: stdlib decode-error mode, not a domain constant
    errors = "replace",
  )

  # guard: an unresolvable HEAD carries no comparable tip
  if head.returncode != 0:
    return None
  return head.stdout.strip()


def _record_claim_head(jdir: Path, work_root: Path) -> str | None:
  """
  Write the commit the work tree stands at into the job bundle as its claim head.

  Notes:
    - Writes one file into the bundle directory and nothing else; the work tree is only read.

  Args:
    jdir: Job bundle directory the marker is written into.
    work_root: Tree the job's inputs were checked against — its linked worktree when it has
      one, otherwise the repository checkout.

  Returns:
    The recorded commit hash, or None when the tree has no resolvable `HEAD` — then no marker
    is written, and a consumer reads the absence as "unknown", the conservative side.
  """

  # Domain(runtime.jobs):
  # # A job's claim head
  # A queued job reads nothing until the pump claims it; at that moment its inputs are checked
  # against the tree as it stands, so the commit the tree points at then is the tree the job's
  # inputs were checked against, and the job reads them at or after this commit. Anything
  # reachable from that commit is in what the job reads. Recording that commit beside the claim
  # lets whoever dispatched the job answer "did it already see this change?" precisely, instead
  # of guessing from clocks — a commit's timestamp says when it was authored elsewhere, not when
  # it reached this tree.

  # guard: no resolvable HEAD — leave no marker rather than a misleading one
  if (head := _worktree_head(work_root)) is None:
    return None

  # the marker beside PID: one hash, read back by whoever dispatched the job
  (jdir / JobArtifact.CLAIM_HEAD).write_text(f"{head}\n", encoding = "utf-8")
  return head


def _count_earlier_claims(jdir: Path) -> int:
  """
  Return how many times the job was claimed before the claim now being prepared.

  Args:
    jdir: Job bundle directory.

  Returns:
    The job's attempt counter; 0 when the counter is absent or cannot be read.
  """
  # the counter is bumped at every claim, after the worktree is prepared
  try:
    return int((jdir / JobArtifact.ATTEMPTS).read_text(encoding = "utf-8").strip())
  except (OSError, ValueError):
    return 0


def _ensure_branch_origin(jdir: Path, *, branch_created: bool) -> bool:
  """
  Ensure, once per job, the record of whether an isolated job's branch existed before the job's first attempt.

  Notes:
    - At a job's first attempt it writes one record file into the bundle; later attempts only read it.

  Args:
    jdir: Job bundle directory holding the record.
    branch_created: Whether this attempt's worktree creation created the branch.

  Returns:
    True only when the record says the branch existed before the first attempt. A job with earlier attempts and no
    record, or with an unreadable attempt counter, yields False.

  Raises:
    OSError: When the record exists but cannot be read, or when the first attempt cannot write it into the bundle.
  """

  # Domain(runtime.job-execution):
  # # Whether a job continues earlier work is fixed at its first attempt
  # A job's branch can come into being during the job itself: a first run that fails and is
  # retried finds on its retry the branch its own failed attempt created. Whether the job
  # continues work that was already there is therefore decided once, at the job's first attempt,
  # and kept with the job; every later attempt reads that answer instead of looking at the branch
  # again. A job that already ran before such an answer was kept has none, and is judged as a
  # first run — the strict side of the commit obligation.

  record = jdir / JobArtifact.CLAIM_BRANCH_ORIGIN

  # a later attempt reads the answer its first attempt kept
  if record.exists():
    return record.read_text(encoding = "utf-8").strip() == _BranchOriginKind.EXISTED

  # guard: a job that already ran before the answer was kept has none — judged as a first run; a counter that
  # cannot be read may hide an earlier attempt, so it counts as one
  if _count_earlier_claims_strict(jdir) > 0:
    return False

  # the first attempt keeps its answer for every later one
  origin = _BranchOriginKind.CREATED if branch_created else _BranchOriginKind.EXISTED
  record.write_text(f"{origin}\n", encoding = "utf-8")
  return origin == _BranchOriginKind.EXISTED


def _ensure_first_claim_tip(jdir: Path, tip: str | None) -> str | None:
  """
  Ensure, once per job, the record of the commit an isolated job's branch stood at when the job was first claimed.

  Notes:
    - At a job's first attempt it writes one record file into the bundle; later attempts only read it.

  Args:
    jdir: Job bundle directory holding the record.
    tip: The branch tip this attempt found before its base merge, or None when it cannot be read.

  Returns:
    The recorded tip. None when this attempt is not the first and no record was kept, or the tip cannot be read.

  Raises:
    OSError: When the record exists but cannot be read, or when the first attempt cannot write it into the bundle.
  """
  record = jdir / JobArtifact.CLAIM_BRANCH_TIP

  # a later attempt reads the tip its first attempt kept
  if record.exists():
    return record.read_text(encoding = "utf-8").strip() or None

  # guard: an attempt that is not provably the first, or a tip that cannot be read, keeps no record
  if tip is None or _count_earlier_claims_strict(jdir) > 0:
    return None

  # the first attempt keeps the tip for every later one
  record.write_text(f"{tip}\n", encoding = "utf-8")
  return tip


def _count_earlier_claims_strict(jdir: Path) -> int:
  """
  Return how many times the job was claimed before, counting an unreadable counter as one earlier claim.

  Args:
    jdir: Job bundle directory.

  Returns:
    The job's attempt counter; 0 when the counter is absent, 1 when it cannot be read.
  """
  # an absent counter means no earlier claim; one that cannot be read may hide one
  try:
    return int((jdir / JobArtifact.ATTEMPTS).read_text(encoding = "utf-8").strip())
  except FileNotFoundError:
    return 0
  except (OSError, ValueError):
    return 1


def _has_own_commits_since(worktree: Path, since: str | None, base_ref: str | None) -> bool:
  """
  Decide whether the branch checked out in a worktree carries commits of the job's own since a given commit.

  Args:
    worktree: Path to the job's worktree directory.
    since: The commit the job's branch stood at when the job was first claimed, or None when it is unknown.
    base_ref: The ref base is merged from, whose commits are never the job's own; None leaves base unexcluded.

  Returns:
    True when a commit that is no merge commit is reachable from the worktree's HEAD but neither from `since` nor
    from `base_ref`; False otherwise, an unknown `since` and a git failure included.
  """
  # guard: without the first claim's tip there is nothing to count from — the strict side
  if since is None:
    return False

  # the job's own commits: not merges, not on the first claim's tip, not brought in from base
  excluded = [ f"^{since}", *( [ f"^{base_ref}" ] if base_ref else [] ) ]
  listing = subprocess.run(
    # waiver: git CLI vocabulary, not a domain constant
    [ "git", "rev-list", "--no-merges", "--count", "HEAD", *excluded, "--" ],
    cwd = str(worktree), capture_output = True, text = True, check = False, encoding = "utf-8",
    # waiver: stdlib decode-error mode, not a domain constant
    errors = "replace",
  )

  # guard: a listing git could not make proves nothing — the strict side
  if listing.returncode != 0:
    return False
  return listing.stdout.strip() not in ( "", "0" )


def _start_carries_work(worktree: Path, start_tip: str | None, base_ref: str) -> bool:
  """
  Decide whether the commit a job branch started from carries work that base does not have.

  Args:
    worktree: Path to the job's worktree directory.
    start_tip: The commit the job's branch stood at when the job was first claimed, or None when it is unknown.
    base_ref: The ref base is merged from, whose commits are never the start point's own work.

  Returns:
    True when a commit that is no merge commit is reachable from `start_tip` but not from `base_ref`; False
    otherwise, an unknown `start_tip` and a git failure included.
  """
  # guard: without the start tip there is nothing to count — the strict side
  if start_tip is None:
    return False

  # the start point's own work: not merges, not brought in from base
  listing = subprocess.run(
    # waiver: git CLI vocabulary, not a domain constant
    [ "git", "rev-list", "--no-merges", "--count", start_tip, f"^{base_ref}", "--" ],
    cwd = str(worktree), capture_output = True, text = True, check = False, encoding = "utf-8",
    # waiver: stdlib decode-error mode, not a domain constant
    errors = "replace",
  )

  # guard: a listing git could not make proves nothing — the strict side, the job keeps its commit obligation
  if listing.returncode != 0:
    return False
  return listing.stdout.strip() not in ( "", "0" )


def _keep_transient_response(jdir: Path) -> None:
  """
  Move a transient-error response an earlier attempt left aside, so a new claim starts without a response.

  Notes:
    - Renames `response.json` inside the bundle when it carries a transient error; never deletes it and never
      writes over an earlier copy.

  Args:
    jdir: Job bundle directory.

  Raises:
    OSError: When the response cannot be moved.
  """
  response = read_response(jdir)
  error = response.get(JobResponseKey.ERROR)

  # guard: only a transient-error response is a leftover of a retried attempt
  if not isinstance(error, dict) or error.get(JobResponseKey.CATEGORY) != JobErrorCategory.TRANSIENT:
    return

  # the copy is named by the number of earlier claims, never over an existing file
  attempt = _count_earlier_claims(jdir)
  target = jdir / JobArtifact.TRANSIENT_RESPONSE.format(attempt = attempt)
  while target.exists():
    attempt += 1
    target = jdir / JobArtifact.TRANSIENT_RESPONSE.format(attempt = attempt)
  (jdir / JobFile.RESPONSE).rename(target)


def _remove_job_worktree(jdir: Path, mgr: WorktreeTaskManager | None, worktree_dir: Path | None, *,
                         keep_leftover: bool) -> None:
  """
  Remove an isolated job's worktree, first keeping its uncommitted work in the bundle when asked to.

  Does nothing for a job that has no worktree.

  Notes:
    - With `keep_leftover`, writes the worktree's uncommitted work as a patch named by
      `JobArtifact.WORKTREE_LEFTOVER` into the bundle, never over an existing file.
    - Removes the worktree directory and git's registration of it; the branch is kept.
    - An `OSError` while keeping the uncommitted work is reported in one line on stderr naming the job, never
      raised; the worktree is still removed.

  Args:
    jdir: Job bundle directory the patch is written into.
    mgr: Manager of the repository's job worktrees, or None for a job on the shared checkout.
    worktree_dir: The job's worktree, or None for a job on the shared checkout.
    keep_leftover: Whether the uncommitted work is kept before the removal.
  """
  # guard: a job on the shared checkout has no worktree of its own
  if mgr is None or worktree_dir is None:
    return

  # a session stopped before it could finish keeps its uncommitted work, named as the next claim would name it
  if keep_leftover:
    patch = jdir / JobArtifact.WORKTREE_LEFTOVER.format(attempt = _count_earlier_claims(jdir))
    # the save runs while another exception may be in flight, so its own failure is reported, never raised over it
    # waiver: inline numeric literal — the depth of a job bundle below the repo root, fixed by the queue layout
    repo = jdir.parents[3]
    try:
      mgr.keep_uncommitted(jdir.name, patch)
    except OSError as error:
      sys.stderr.write(f"pump: job {jdir.parent.name}/{jdir.name}: uncommitted work could not be kept: {error}\n")
      _report_side_failure(repo, _LEFTOVER_CAUSE, f"{jdir.parent.name}/{jdir.name}: {error}")
    else:
      _close_side_failure(repo, _LEFTOVER_CAUSE)

  # the branch is the durable product; the directory goes
  mgr.remove(worktree_dir)


def redirect_job_writes(repo: Path, job_id: str, env: dict[str, str]) -> Path:
  """
  Point a job's temporary files and tool caches at the checkout's write root, creating the directories first.

  Notes:
    - Creates the checkout's shared cache directory and the job's own temporary directory on disk.
    - Updates the given environment in place; the shared cache directory outlives the job, the temporary one is the
      caller's to remove.

  Args:
    repo: Repository root whose write root the job writes into.
    job_id: The job's id, naming its own temporary directory.
    env: The job's environment, updated in place.

  Returns:
    The job's own temporary directory, which exists when the call returns.

  Raises:
    OSError: If the cache directory or the job's temporary directory cannot be created; the environment is then
      left as it was.
  """

  # Domain(runtime.job-execution):
  # # A job writes its temporary files and tool caches only where the confinement allows
  # The operator's caches lie outside the confinement of a job, so a tool that writes there fails with a refusal
  # the job cannot tell from a defect. Every job therefore gets a temporary
  # directory of its own and the checkout's shared cache directory, both inside the one directory the confinement
  # grants, and every tool reached through the usual variables writes there. The temporary directory lives only as
  # long as the job; the cache directory outlives it, so the next job reuses what the last one built. A job whose
  # directories cannot be made fails before it starts.

  # both directories exist before the job is pointed at them; the job's own one comes last, so a failure leaves none
  root = DaemonWriteRoot.for_repo(repo)
  root.cache_dir.mkdir(parents = True, exist_ok = True)
  job_tmp = root.job_tmp_dir(job_id)
  job_tmp.mkdir(parents = True, exist_ok = True)

  # the job's temporary files, the caches of tools that follow the XDG layout, and the plugins' own wrappers
  env[EnvVar.TMPDIR] = str(job_tmp)
  env[EnvVar.XDG_CACHE_HOME] = str(root.cache_dir)
  env[EnvVar.JOB_CACHE_DIR] = str(root.cache_dir)
  return job_tmp


def prepare_job_env(repo: Path, job_id: str, env: dict[str, str]) -> Path:
  """
  Give a job's environment the settings every expert spawn runs with, creating the job's write directories first.

  Guarantees:
    - The subagent spawn depth is pinned and the plugins' tools run in protected mode, whatever the given
      environment held.
    - `LAZYCORTEX_CORE_CLI` names the absolute path of the core CLI file beside this module, whatever the given
      environment held.
    - Temporary files and tool caches are pointed at the checkout's write root exactly as `redirect_job_writes` does.

  Notes:
    - Creates the checkout's shared cache directory and the job's own temporary directory on disk.
    - Updates the given environment in place; the job's temporary directory is the caller's to remove.

  Args:
    repo: Repository root whose write root the job writes into.
    job_id: The job's id, naming its own temporary directory.
    env: The job's environment, updated in place.

  Returns:
    The job's own temporary directory, which exists when the call returns.

  Raises:
    OSError: If the cache directory or the job's temporary directory cannot be created.
  """

  # Contract:
  # The spawn depth is pinned, the tools run protected and the write directories are redirected
  # exactly as `redirect_job_writes` does, whatever the given environment held: the expert pump and
  # the sandbox check probe build a job's environment through this one call.

  # Decision: pin the subagent-spawn depth explicitly, not the `claude` CLI's own default — a
  # future default change must never silently change how deep a headless expert's own
  # subagents may nest. `plugin_dirs.set_plugin_dirs` pins the same value onto the
  # daemon's own subprocess environment, for routines that spawn outside this function.

  # pin it on this spawn's own env
  env[EnvVar.MAX_SUBAGENT_SPAWN_DEPTH] = EnvVar.SUBAGENT_SPAWN_DEPTH_PIN

  # Domain(runtime.job-execution):
  # # A job never repairs its own environment
  # An expert job works with the environment it was given. Every job runs the plugins' tools in a protected mode,
  # however the daemon itself is run, and in that mode a tool that finds the environment missing or out of date
  # fails with the cause and the job stops; it never installs, recreates or reconfigures anything itself. The
  # operator brings the environment up to date and then continues or rebuilds the job.

  # every spawn runs the plugins' tools in protected mode, whatever the daemon's own environment says
  env[EnvVar.PROTECTED] = EnvVar.PROTECTED_ON

  # the job reaches the core CLI by this path, the copy that ships beside this module
  env[EnvVar.CORE_CLI] = str(Path(__file__).resolve().parent / _CORE_CLI_FILE)

  # the job's temporary files and tool caches go to the one directory its confinement grants outside the checkout
  return redirect_job_writes(repo, job_id, env)


def _warn_rate_limit_blind_spot(expert_name: str, jdir: Path, returncode: int, *, seen_frames: int,
                                provider: dict | None) -> None:
  """
  Warn on stderr when a subscription run carried no rate-limit frame.

  Args:
    expert_name: The expert whose run is reported.
    jdir: The job's bundle directory, named in the warning.
    returncode: The run's exit code, named in the warning.
    seen_frames: How many rate-limit frames the run carried.
    provider: The job's resolved provider entry, or None for the operator's subscription.
  """

  # a foreign provider sends no rate-limit frames, so only a silent subscription run is a blind spot
  if seen_frames == 0 and not provider:
    sys.stderr.write(RATE_LIMIT_BLIND_TEMPLATE.format(expert = expert_name, job = jdir.name, exit = returncode))


def _find_sandbox_denial(repo: Path, stdout: str, worktree_dir: Path | None) -> str | None:
  """
  Name the check of a finished run whose writes the sandbox refused, as the text the blocked job reports.

  Args:
    repo: Repository root whose sandbox settings file holds the write allowlist and excluded commands of the run.
    stdout: The run's stream-json transcript.
    worktree_dir: The job's own worktree, which the run could write as well; None for a job on the checkout.

  Returns:
    One line naming the refused locations and the check that met them, with the remedy that fits the refusal; None
    when the run was not confined (no recorded sandbox file, or the confinement switched off), no check of the run
    was refused, or every refused one ran clean later in the same run.
  """

  # Domain(runtime.job-execution):
  # # The remedy a refused check is given
  # A refused descriptor that the shell opened for a process substitution written in the job's own command is cured
  # in the command: the job is told to run it without the substitution, passing the data through temporary files.
  # Neither a tool's wrapper, nor a grant, nor running an excluded command alone cures it. When other places were
  # refused too, their remedy is given as well, by the rules below. A descriptor refused inside a command that holds
  # no substitution was opened by a script the command runs and is judged like any other place outside the project.
  #
  # A refusal of a call that chained a command the operator excluded from the confinement is cured by running that
  # command on its own, so the job is told exactly that. Otherwise only a refused place inside the project is one
  # the operator may grant in the confinement settings; a place outside it belongs to a tool, whose plugin wrapper
  # moves it into the job's cache directory, and the confinement is never widened for it.

  # guard: an unconfined run met no sandbox, so no refusal it printed is the sandbox's
  if not sandbox_scope.is_confining(repo):
    return None

  # the project is the checkout plus the job's own worktree; the run could write the allowlist and the worktree
  worktree = [ str(worktree_dir) ] if worktree_dir is not None else []
  project = [ str(repo), *worktree ]
  granted = [ *sandbox_scope.load_granted_write(repo), *worktree ]

  # guard: no check of the run met a refusal, or each that did ran clean later in the same run
  excluded = sandbox_scope.load_excluded_commands(repo)
  denials = find_standing_denials(stdout, granted, excluded = excluded, project_dir = worktree_dir or repo)
  if not denials:
    return None

  # the refused locations lead, since the incident keeps only the head of the text
  paths = list(dict.fromkeys(path for denial in denials for path in denial.paths))
  head = f"blocked: the sandbox refused {', '.join(paths)} while the check `{denials[0].command}` ran; "
  release = ("release this blocked job with the core cancel-job verb or /lazy-expert.cancel-job so its pipeline can "
             "dispatch the work again")

  # a descriptor the command's own process substitution opened is cured in the command, not in a wrapper or a grant
  others = [ (denial, rest) for denial in denials
             if (rest := set(denial.paths).difference(find_substitution_paths(denial))) ]
  substituted = next((denial for denial in denials if find_substitution_paths(denial)), None)
  if substituted is not None:
    head += _SUBSTITUTION_REMEDY.format(command = substituted.command)

  # every refusal came from a process substitution, so no other remedy applies
  if not others:
    return f"{head}{release}"

  # a chained excluded command stayed confined: the job must run it as a call of its own
  chained = next((found for denial, _ in others
                  if (found := find_excluded_in_chain(denial.command, excluded))), None)
  if chained is not None:
    return (f"{head}`{chained}` matches sandbox.excludedCommands, but an excluded command leaves the sandbox "
            f"only as a Bash call of its own, never chained with `&&`, `;`, `|` or a newline, so it ran confined; "
            f"the job must run it alone; {release}")

  # only a place inside the project is the operator's to grant
  if any(sandbox_scope.is_granted(path, project) for _, rest in others for path in rest):
    return (f"{head}a project path goes into sandbox.filesystem.allowRead / allowWrite of the daemon checkout's "
            f".claude/lazy.settings.local.json; once the path is granted, {release}")

  # a place outside the project is a tool's, never a grant
  return (f"{head}a path outside the project is a tool's: the plugin wrapper that runs the tool moves its writes "
          f"into the job's cache directory, and the sandbox is not widened for it; once the wrapper is fixed, "
          f"{release}")


def _apply_provider_env(jdir: Path, env: dict[str, str], provider: dict, daemon: dict) -> bool:
  """
  Point a provider-bound job's environment at its provider, or fail the job when the provider's token is missing.

  Args:
    jdir: Job bundle directory the error is written into.
    env: The job's environment, updated in place.
    provider: The job's resolved provider entry.
    daemon: The checkout's `daemon` settings section.

  Returns:
    True when the environment now talks to the provider; False when the token was found nowhere and the job
    error has been written.
  """
  # a provider-bound job talks to its own endpoint: remap the base URL, swap the
  # auth token, and pin every tier alias to the provider's model names so nothing
  # inside the harness leaks a Claude alias to a foreign server
  token = resolve_token(provider[ProviderKey.TOKEN_ENV])

  # guard: no token — fail the job before the spawn, with the variable named
  if token is None:
    _write_error(
      jdir, JobErrorCategory.LOGICAL,
      f"provider {provider[ProviderKey.NAME]!r}: token variable "
      f"{provider[ProviderKey.TOKEN_ENV]!r} is set neither in the environment nor in ~/.claude/.env",
    )
    return False

  # endpoint, token and tier aliases in; the operator's and the daemon's own credentials out
  apply_spawn_env(env, provider, token, daemon_token_env = daemon.get(DaemonKey.TOKEN_ENV))
  return True


def _remove_job_tmp(jdir: Path, job_tmp: Path | None) -> None:
  """
  Remove a job's own temporary directory, reporting a failure instead of raising it.

  Notes:
    - A failure to remove is reported in one line on stderr naming the job, never raised.

  Args:
    jdir: Job bundle directory, named in the report.
    job_tmp: The job's temporary directory, or None when none was made for it.
  """
  # guard: a job that failed before its temporary directory was made has nothing to remove
  if job_tmp is None:
    return

  # the removal runs while another exception may be in flight, so its own failure is reported, never raised over it
  # waiver: inline numeric literal — the depth of a job bundle below the repo root, fixed by the queue layout
  repo = jdir.parents[3]
  try:
    shutil.rmtree(job_tmp)
  except OSError as error:
    sys.stderr.write(f"pump: job {jdir.parent.name}/{jdir.name}: temporary directory {job_tmp} "
                     f"could not be removed: {error}\n")
    _report_side_failure(repo, _JOB_TMP_CAUSE, f"{jdir.parent.name}/{jdir.name}: {error}")
  else:
    _close_side_failure(repo, _JOB_TMP_CAUSE)


def _isolation_git_env(worktree: Path, base: Mapping[str, str]) -> dict[str, str]:
  """
  Return a copy of an environment under which git in an isolated job's worktree ignores the recorded byproducts.

  The byproducts are the provisioning links and the paths the bootstrap created.

  Args:
    worktree: Path to the job's worktree directory.
    base: Environment the copy starts from; it is never changed.

  Returns:
    The environment for the agent spawn and for the pump's own git calls in that worktree. When a private excludes
    file covering the worktree's provisioning links and bootstrap byproducts was written, it carries one more
    config slot naming that file as `core.excludesFile`, appended after every slot `base` already carries,
    `core.hooksPath` included; otherwise it equals `base`.
  """

  env = dict(base)
  exclude = WorktreeTaskManager.exclude_file(worktree)

  # guard: the worktree recorded no byproducts — git needs no override
  if exclude is None:
    return env

  # the slot joins after whatever the environment already carries
  slot = int(env.get(EnvVar.GIT_CONFIG_COUNT) or 0)
  env[f"{EnvVar.GIT_CONFIG_KEY}{slot}"] = EnvVar.GIT_EXCLUDES_FILE
  env[f"{EnvVar.GIT_CONFIG_VALUE}{slot}"] = str(exclude)
  env[EnvVar.GIT_CONFIG_COUNT] = str(slot + 1)
  return env


def _has_own_error(response: dict) -> bool:
  """
  Decide whether a finished job's response reports a failure together with the job's own account of its cause.

  Args:
    response: Parsed `response.json` payload, or an empty dict when the file was absent or unreadable.

  Returns:
    `True` when the outcome carries the `error` token and the payload holds an `error` mapping.
  """
  return JobOutcome.ERROR in outcome_tokens(response) and isinstance(response.get(JobResponseKey.ERROR), dict)


def _verify_isolated_job(worktree: Path, pre_spawn_tip: str | None, *, unmoved_ok: bool,
                         first_claim_tip: str | None = None, base_ref: str | None = None) -> str | None:
  """
  Check an isolated job's worktree after a clean spawn for a dirty tree, a failed check or an unmoved branch.

  A job failure, never a daemon halt — the primary checkout was untouched throughout, so the
  daemon-wide dirty-tree halt's rationale does not apply here. A `git status` that fails is reported as a
  failed check, distinct from a dirty tree. An untracked path recorded as a byproduct of the worktree's provisioning
  (a link from `daemon.git.worktree_links`) or of its bootstrap is not dirt, whether git already ignores it
  through the recorded excludes file or lists it anyway; any other untracked path and every tracked change is.
  The unmoved-branch check compares against the tip captured before the spawn, so a continuation round that
  produced nothing is caught even though the branch already carried earlier rounds' commits. A dirty tree is a
  failure whatever the caller allows.

  Args:
    worktree: Path to the job's worktree directory.
    pre_spawn_tip: The branch tip captured before the spawn, or None when it was unresolvable.
    unmoved_ok: When true, a clean tree whose branch did not move is not a failure.
    first_claim_tip: The branch tip the job's first attempt found, or None when it is unknown; a commit of the job's
      own made since then by an earlier attempt counts as the branch having moved.
    base_ref: The ref base is merged from; its commits are never counted as the job's own.

  Returns:
    None when the worktree is clean and the branch moved (or did not move while `unmoved_ok` is true), else a
    one-line failure text that names a failed work-tree check, a dirty tree or a branch that did not move.

  Raises:
    OSError: When git cannot be run in the worktree, for example a `FileNotFoundError` for a missing `git`
      executable or worktree directory.
    ValueError: When the process environment's `GIT_CONFIG_COUNT` is not an integer while the worktree has
      recorded byproducts.
  """

  # Domain(runtime.job-execution):
  # # Isolated job's commit obligation
  # A job running in its own worktree carries the whole responsibility for its own durable
  # output: nothing it leaves uncommitted survives past the job, and the worktree is removed
  # once the run ends regardless of outcome. A run that leaves the tree dirty broke that
  # obligation outright; a run that leaves the tree clean but never advanced the branch beyond
  # where it started is equally a failure, since it produced nothing durable either way — a
  # continuation is judged the same way, against the tip the branch already carried before
  # this run, not against where it started overall. On a retry, work an earlier attempt of the
  # same job already committed counts: the branch is judged against where it stood when the job
  # was first claimed, commits brought in from base and merge commits not counting as the job's
  # own, so a retry that finds its work already committed may finish without a commit of its
  # own. Three exceptions let a run finish with a clean tree and the branch unmoved, and all
  # require that the run reports success. The first is granted by whoever queued the
  # run, never assumed: a continuation whose durable output already sits on the branch, and
  # whose only remaining work may produce nothing to commit (re-running a check that did not
  # run). A first run on a fresh branch keeps its obligation even when so marked, since nothing
  # durable exists yet. The second is granted by nobody: it follows from where the branch
  # started. A branch freshly forked from a named start point that already carries work of its
  # own beyond base, carried over from an earlier build, has durable output before the run
  # begins, so the run may add nothing to it. This holds on the first run and on its retries,
  # and is judged before the run from where the branch started; when that cannot be
  # established, the obligation stands. A branch forked from base, or from a start point
  # carrying nothing beyond base, has no such output, so an empty run there still fails. The
  # third is granted by the run's own report: a run that reports success and says its work was
  # done or edited found nothing to change, so it finishes with its report kept and no failure
  # recorded, on any branch, fresh or continued, on a first run or a retry, whether or not a
  # commitless finish was granted. A run reporting another kind of success, such as having
  # created something, gets no such release on a fresh branch with nothing committed. A run
  # reporting deferred work still fails under any exception, and a dirty tree breaks the
  # obligation as before. A run whose agent lists
  # exclusively known read-only tools is not held to the obligation at all, since it cannot commit;
  # an absent, empty or unparsable tools list, or any write-capable tool, keeps the obligation.

  status = subprocess.run(
    # waiver: git CLI vocabulary, not a domain constant
    [ "git", "status", "--porcelain", "-z", "--untracked-files=normal" ],
    cwd = str(worktree), capture_output = True, check = False, env = _isolation_git_env(worktree, os.environ),
  )

  # guard: a status that exits non-zero listed nothing — the tree's state is unknown, never clean
  if status.returncode != 0:
    return _TREE_CHECK_FAILED

  # the listing is captured as bytes and decoded here, so no byte of a name is rewritten on the way
  entries = iter(status.stdout.decode(
    "utf-8",
    # waiver: stdlib decode-error mode, not a domain constant
    errors = "surrogateescape",
  ).split("\0"))
  byproducts = WorktreeTaskManager.read_recorded_paths(worktree)

  # every entry counts as dirt except an untracked path the worktree recorded as a byproduct — a provisioning
  # link or what the bootstrap created — a second line of defence behind the excludes file, for a byproduct git
  # still lists
  kept: list[str] = []
  for entry in entries:
    # guard: the empty piece after the last separator
    if not entry:
      continue
    # a rename or copy entry is followed by its origin path as a separate record — shown together
    # waiver: git porcelain status letters and column width, not domain constants
    if "R" in entry[:2] or "C" in entry[:2]:
      kept.append(f"{entry} <- {next(entries, '')}")
    # waiver: git porcelain prefix and prefix width, not domain constants
    elif entry[:3] != "?? " or entry[3:] not in byproducts:
      kept.append(entry)
  dirty = "\n".join(kept)

  # uncommitted changes left in the worktree break the commit obligation; the listing is quoted with every
  # undecodable path byte replaced, so the message is storable as UTF-8
  if dirty:
    listing = dirty[:300].encode(
      encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "surrogateescape",
    ).decode(
      encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    )
    return f"{_DIRTY_TREE_FAILURE}: {listing}"

  # a clean tree with the tip exactly where the spawn found it means nothing durable landed, unless the caller
  # excused an unmoved branch for this run
  if (not unmoved_ok and pre_spawn_tip is not None and _worktree_head(worktree) == pre_spawn_tip
      and not _has_own_commits_since(worktree, first_claim_tip, base_ref)):
    return _NO_NEW_COMMITS_FAILURE
  return None


def _format_isolation_prompt(branch: str, *, is_fresh: bool, commitless_ok: bool) -> str:
  """
  Compose the commit-obligation paragraph for a spawn running in an isolated worktree.

  Args:
    branch: The job's branch, named so the agent knows where its work lands.
    is_fresh: Whether this attempt created the branch. When false, the branch already exists at this attempt,
      whatever its origin, and the paragraph tells the expert to build on its commits and never rewrite them.
    commitless_ok: Whether a round needing no file change may finish without a commit. When true, the paragraph
      carries the note that such a round commits nothing and still reports success, never making an empty commit
      to move the branch, on a fresh branch and on a continuation alike. When false, a fresh branch's paragraph
      instead says an uncommitted result fails the job and an empty one fails it unless `response.json` reports
      `done` or `edited`, and a continuation's paragraph carries neither note.

  Returns:
    The paragraph to append to the user prompt.
  """
  # a fresh branch: an empty result fails the job unless a commitless finish is open, which is then said outright,
  # or the run reports `done` or `edited`
  if is_fresh:
    fresh = (
      f"You are working in an isolated git worktree on branch `{branch}`. Commit after each finished piece of "
      "work: a stopped session keeps only committed work. Commit ALL your work "
      "to this branch before writing response.json — the worktree is removed after the job, and "
      "only committed work survives."
    )
    return f"{fresh} {_COMMITLESS_CONTINUATION_NOTE}" if commitless_ok else f"{fresh} {_EMPTY_RESULT_FAILS_NOTE}"

  # a continuation builds on the branch's earlier rounds; an open commitless finish is said outright
  continuation = (
    f"You are working in an isolated git worktree on branch `{branch}`, which already carries "
    "commits from an earlier round of this job — this is a continuation. Build on them, never "
    "reset or rewrite them. Commit after each finished piece of work: a stopped session keeps only "
    "committed work. Commit ALL new work before writing response.json — the worktree is "
    "removed after the job, and only committed work survives."
  )
  return f"{continuation} {_COMMITLESS_CONTINUATION_NOTE}" if commitless_ok else continuation


def pump(repo: Path) -> dict:
  """
  Run one pump tick over the expert-job queue.

  Each tick marks jobs whose claimant process has died, then handles at most one READY job: it
  processes, among the READY jobs whose provider may start, that of the expert with the lowest queue priority
  number across all expert directories, the oldest one among experts of equal priority, or defers without spawning
  anything when every waiting job's provider is held. The single-spawn
  ceiling matters because the daemon's per-routine timeout is the only bound on a Claude subprocess.

  Guarantees:
    - Spawns at most one Claude expert process per call, regardless of how many jobs are READY; a job later in
      the queue order gets the turn only when every earlier one is held for want of an agent, or failed before its
      claim and could not be closed.
    - Serves the READY job of the expert with the lowest priority number first (`experts[<key>].priority`; absent
      or non-integer counts as 100), the oldest READY job among experts of equal priority; a job of a
      higher-number expert is never served while a READY job of a lower-number expert is eligible.
    - A job whose provider is held, by its stop boundary, by a stop of its own or after a refusal or an outage, stays
      READY and unclaimed with no attempt spent, and never stops the READY job of another provider from being served.
    - A provider nobody can judge, over its stop boundary, its account or its spend ledger, holds its own jobs alone
      and is recorded in the error ledger; the call raises for it only when no READY job may start.
    - No spawned expert process loads a TCC-gated `permissions.additionalDirectories` entry from the checkout's
      `.claude/settings.local.json`.
    - A claimed job that already has `response.json` is treated as finished, never marked dead, regardless of
      its claimant's liveness or how long it has sat unclaimed.
    - A run is exempt from the post-run dirty-tree check only when its agent's `tools:` field lists exclusively
      known read-only tools; an absent, empty or unparsable field, or any write-capable tool, keeps the check.
    - An isolated job whose run leaves its worktree clean and its branch tip where the spawn found it is closed as
      a logical failure, unless one of four exceptions holds. First: its branch existed before the job's first
      attempt, its `config.json` carries `allow_no_commit: true`, and its `response.json` carries an outcome none
      of whose tokens is `error` or `deferred`; such a job reaches `DONE` with its response intact. Second: its
      `response.json` carries an outcome with the `error` token and an `error` mapping, the job's own account of
      the cause; such a job is not replaced by the pump's logical failure, its response is kept as written, it
      reaches `DONE`, and a `job_error` incident with the job's own category as its cause is opened in the error
      ledger. The second exception holds on a first run on a freshly created branch too and needs no
      `allow_no_commit`. Third: the job created its branch from a non-null `branch_from` of its request, the tip
      the job's first attempt found there carries non-merge commits the base ref does not have, and its
      `response.json` carries an outcome none of whose tokens is `error` or `deferred`; such a job reaches `DONE`
      with its response intact on its first run and on its retries, and needs no `allow_no_commit`. An unknown
      start tip or a failed git read keeps the commit obligation. Fourth: its `response.json` reports success and
      one of its outcome tokens is `done` or `edited`; such a job reaches `DONE` with its response intact on any
      branch, fresh or not, on a first run or a retry, with or without `allow_no_commit`. A dirty worktree
      whatever the config or the response says, an `error` outcome without an `error` mapping, and a `deferred`
      outcome are all held to the commit obligation; a first run on a freshly created branch (its retries
      included) whose start point carries no such commits and whose success outcome has no `done` or `edited`
      token (`created`, for one), a job that ran before its first attempt's answer was kept, and a config without
      the key are held to it too, unless the second, the third or the fourth exception applies.
    - A job's declared `source` and `context` inputs only ever name paths inside the work tree, and are checked as
      the tree stands at claim, not at dispatch. A required input that is missing, or that resolves outside the
      tree, fails the job logically before any spawn. An input the request marks `optional` that is missing is
      left out, and the job runs without it. A link the request marks `inline` is the one exception: it names a file
      of the job directory, is never checked against the work tree, and its path must be `<kind>/<plain filename>`
      or the job fails logically at claim as holding a malformed entry.
    - A job whose request carries no list of links to its input, as a bundle queued in the older form, or whose
      list holds a malformed entry, fails logically at claim, before any spawn.
    - The aspects of an agent that takes aspects reach the expert as text in its first message, whatever the job's
      request lists; the request's list never carries them. An agent that takes no aspects gets none.
    - A link the request marks `embed` reaches the expert as text in its first message, as the file stands when
      the job starts, with no size limit; a link left unmarked is handed over by name only. A marked link that
      cannot be read as text, whether a directory, a file that is not UTF-8 text or an unreadable one, is handed
      over by name with a note giving the reason, and the job runs. The text of a marked link that is also marked
      `inline` is read from the job directory and stands under a header naming it by its path inside the job
      directory.
    - A link with a `command` is produced at claim, from the tree as it stands then: the command runs in the
      expert's working directory under the job's time limit, its output is written to the link's path in the job
      directory, replacing a file already there, and is given to the expert as text. A command that fails, runs out
      of time or prints nothing fails the job logically, and no expert is started.
    - Embedded text stands in a block of its own under a header naming its path, and no text, whatever it holds,
      can end its block early.
    - For a provider-bound job, `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, the variable named by
      `daemon.token_env`, and the daemon's own token digest marker are all absent from the spawn environment.
    - An envelope-violating response within the retry limit leaves the job re-queueable: `response.json` and the
      claim's `PID` marker are removed and `READY` is untouched. Past the limit the job is closed for good.
    - A transiently-errored job with retry budget left is released (its `PID` marker unlinked, no `DONE`), so it
      is queued again and dead-claimant reconciliation cannot finalize it while a retry is due. When such a job is
      claimed again, the earlier transient-error `response.json` is moved aside in the bundle as
      `response.transient-<n>.json`, never deleted and never over an existing copy, so a claimant that dies is
      never finalized from that stale response.
    - An exception raised while one job is processed does not escape: the job is closed as a logical failure whose
      message names the exception, and the call returns its normal summary. A fault of the checkout or the host,
      and a job whose expert has no agent yet, are exempt, as the next two items state.
    - A job whose expert has no agent yet, because the settings do not list the expert or its agent file is not
      there, is not closed: it stays READY and unclaimed, with no attempt spent and one open incident, and the
      next READY job gets the turn.
    - A fault of the checkout or the host — an unusable daemon setting, a settings file that cannot be prepared,
      an expert binary missing from PATH, a malformed `models` settings block (the block itself, a provider entry
      or a tier) — is raised as the pump's environment error, and the job is left as it stands: queued and
      unclaimed. A malformed `max_budget_usd` of the expert itself is not such a fault: it closes the job as a
      logical failure. A work-tree check that could not be made after a finished run, a `git status`
      that exits non-zero included, is raised the same way, and the job's finished `response.json` is never
      overwritten.
    - A job the call could neither close nor reconcile — a closing record that cannot be written into its own
      bundle, or a bundle the dead scan cannot reconcile — and an expert queue folder that cannot be listed never
      stop the READY job behind them from being served; the call then raises the pump's environment error naming
      every such job or folder. A job that fails to close after it was claimed ends the call instead.
    - When a fault of the checkout or the host is re-raised while the call holds jobs it could neither close nor
      reconcile, those jobs are named on the raised error, in its message and on its `unclosable` attribute.
    - When every READY job waits for its provider, and the call holds jobs it could neither close nor reconcile, or
      queue folders it could not list, it raises for them at once instead of deferring, and spawns nothing.
    - On the two `halted` returns (a dirty-tree halt and a forbidden-commit halt, each raised during the run) the
      halt summary is returned so the daemon can act on the halt; a forbidden-commit check that could not be made
      during the run returns it too, the summary then carrying `halt_reason: forbidden_commit`. Each such job or
      folder is named on stderr and recorded in the error ledger as an opened `job_error` incident with cause
      `job_unclosable`, keyed on the job.
    - A call that returns without a halt, while a dirty tree with no standing halt holds queued jobs back,
      carries `blocked`, `blocked_jobs` and `dirty_paths` in its summary; a summary carries none of the three
      when nothing is so held.
    - A dead job that worked on the shared checkout and is not halt-exempt never leaves uncommitted work there
      silently: once the call has buried it, the work is kept as a patch in its bundle with the tree returned to
      the last commit, or the daemon stands halted. While another job runs on the checkout and the tree is
      dirty, such a dead job is left for a later call.

  Notes:
    - Reads the `experts` settings section, the local overlay included, on every call, so a changed expert
      `priority` reaches jobs that are already queued; an expert without an integer `priority` ranks at the
      default.
    - When a tick buries a dead job whose spawn outlived its pump, it signals process groups outside this
      process and blocks for up to two kill grace windows per such process.
    - Burying a dead job may move its uncommitted work off the shared checkout: the work is kept as a patch in the
      job's bundle and the tree is returned to its last commit, and work that cannot be put away halts the daemon.
    - Rewrites the operator's gitignored `.claude/settings.local.json` in the checkout when that file
      carries a TCC-gated `permissions.additionalDirectories` entry.

  Args:
    repo: Repository root containing the expert job tree.

  Returns:
    A summary dict with counts of experts seen, jobs processed, and jobs newly
    marked dead. On a deferred tick, adds `deferred` (True) and `resets_at` (the epoch-seconds
    timestamp when the first of the held providers lets go) instead of processing a job. When a dirty tree
    with no halt holds jobs back, adds `blocked` (the reason), `blocked_jobs` (their count) and `dirty_paths`.
    When a halt fires instead, adds the offending expert and job_id. While a halt stands or the tree is dirty,
    only bundles whose `config.json` carries `halt_exempt` are eligible; the rest are left
    READY for the halt to lift.

  Raises:
    _PumpEnvironmentError: When the daemon stream settings are unusable, no READY job may start and some provider
      cannot be judged, the
      checkout's settings files, including `.claude/settings.local.json`, cannot be prepared,
      the expert binary is missing from PATH, or the work-tree
      check after a finished run could not be made; the job is left as it stands and its finished response is
      left as it is. When such a fault ends the call while jobs could not be closed or reconciled, the error
      names them as well. Also, when a job's closing record could not
      be written into its own bundle, the dead scan could not reconcile a job's bundle, or an expert queue folder
      could not be listed: after the READY job has been served, or at once when no READY job may start; the
      message names each such job or folder. A `halted` return raises nothing for them; they are
      recorded in the error ledger instead.
    ValueError: If the job queue exists and `lazy.settings.json` or its local overlay is not valid JSON or not a JSON
      object.
    OSError: If the job queue cannot be listed, or the project's settings or `state.json` exist and cannot be read.
  """

  # Contract:
  # A single call MUST spawn at most one Claude expert process, even when several jobs are
  # READY across the queue. A job later in the queue order gets the turn only when every earlier
  # one is held for want of an agent, or failed before its claim and could not be closed.

  # Contract:
  # The READY job of the expert with the lowest priority number MUST be served first: the priority
  # is `experts[<key>].priority` in settings, lower first, and an absent or non-integer value counts
  # as 100. Among experts of equal priority the oldest READY job is served first. A job of a
  # higher-number expert is NEVER served while a READY job of a lower-number expert is eligible.

  # Contract:
  # An expert process that a call spawns MUST NOT load a TCC-gated `permissions.additionalDirectories`
  # entry from the checkout's `.claude/settings.local.json`.

  # Contract:
  # A claimed job that already has `response.json` MUST be treated as finished and NEVER marked dead,
  # regardless of its claimant's liveness or how long it has sat unclaimed.

  # Contract:
  # An expert run MUST be exempt from the post-run dirty-tree check only when its agent's `tools:` field
  # lists exclusively known read-only tools; an absent, empty or unparsable field, or any write-capable
  # tool, MUST leave the check applied.

  # Contract:
  # An isolated job whose run leaves its worktree clean and its branch tip where the spawn found it MUST
  # be closed as a logical failure, unless one of four exceptions holds. First: its branch existed before the
  # job's first attempt, its `config.json` carries `allow_no_commit: true`, and its `response.json` carries an
  # outcome none of whose tokens is `error` or `deferred`; such a job reaches `DONE` with its response intact.
  # Second: its `response.json` carries an outcome with the `error` token and an `error` mapping, the job's own
  # account of the cause; such a job is NOT replaced by the pump's logical failure, its response is kept as
  # written, it reaches `DONE`, and a `job_error` incident with the job's own category as its cause is opened
  # in the error ledger. The second exception holds on a first run on a freshly created branch too and needs no
  # `allow_no_commit`. Third: its branch was freshly created by this job from a non-null request `branch_from`,
  # and the start point the job's first attempt found carries non-merge commits that the base ref does not have;
  # such a job may finish with its branch unmoved and a clean tree when its `response.json` outcome has no
  # `error` or `deferred` token, and it reaches `DONE` with its response intact, on the first run and on its
  # retries. That start point is judged before the spawn, and an unknown start tip or a git failure MUST keep
  # the commit obligation. Fourth: its `response.json` reports success and one of its outcome tokens is `done`
  # or `edited`; such a job reaches `DONE` with its response intact on any branch, fresh or not, on a first run
  # or a retry, with or without `allow_no_commit`. A dirty worktree whatever the config or the response says,
  # an `error` outcome without an `error` mapping, and a `deferred` outcome MUST all be held to the commit
  # obligation; a first run on a freshly created branch from the base ref or from a `branch_from` carrying
  # nothing beyond the base ref (its retries included) whose success outcome has no `done` or `edited` token
  # (`created`, for one), a job that ran before its first attempt's answer was kept, and a config without the
  # key MUST be held to it too, unless the second, the third or the fourth exception applies.

  # Contract:
  # A job's declared `source` and `context` inputs MUST only ever name paths inside the work tree, and are checked
  # as the tree stands at claim, not at dispatch. A required input that is missing, or that resolves outside the
  # tree, MUST fail the job logically before any spawn. An input the request marks `optional` that is missing
  # MUST be left out, and the job runs without it. A link the request marks `inline` is the one exception: it names
  # a file of the job directory, is NEVER checked against the work tree, and its path MUST be
  # `<kind>/<plain filename>` or the job fails logically at claim as holding a malformed entry.

  # Contract:
  # A job whose request carries no list of links under `_inputs`, as a bundle queued in the older form, or whose
  # list holds a malformed entry, MUST fail logically at claim, before any spawn.

  # Contract:
  # The aspects of an agent that takes aspects MUST reach the expert as text in its first message, whatever the
  # job's request lists; the request's list never carries them. An agent that takes no aspects gets none.

  # Contract:
  # A link the request marks `embed` MUST reach the expert as text in its first message, as the file stands when
  # the job starts, with no size limit; a link left unmarked is handed over by name only. A marked link that
  # cannot be read as text, whether a directory, a file that is not UTF-8 text or an unreadable one, MUST be
  # handed over by name with a note giving the reason, and the job runs. The text of a marked link that is also
  # marked `inline` MUST be read from the job directory and stand under a header naming it by its path inside the
  # job directory.

  # Contract:
  # A link with a `command` MUST be produced at claim, from the tree as it stands then: the command runs in the
  # expert's working directory under the job's time limit, its output is written to the link's path in the job
  # directory, replacing a file already there, and is given to the expert as text. A command that fails, runs out
  # of time or prints nothing MUST fail the job logically, and no expert is started.

  # Contract:
  # Embedded text stands in a block of its own under a header naming its path, and no text, whatever it holds, can
  # end its block early.

  # Contract:
  # For a provider-bound job, `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, the variable named by
  # `daemon.token_env`, and the daemon's own token digest marker MUST all be absent from the spawn
  # environment.

  # Contract:
  # A response that violates the envelope, within the retry limit, MUST leave the job re-queueable:
  # `response.json` and the claim's `PID` marker are removed and `READY` is untouched, so the next
  # tick re-picks it as though never claimed. Past the retry limit the job MUST be closed for good,
  # like any other logical failure.

  # Contract:
  # A transiently-errored job with transient retry budget left MUST be released: its `PID` marker is
  # unlinked and no `DONE` is written, so it is queued again, indistinguishable from a never-claimed
  # READY job, and dead-claimant reconciliation MUST NOT finalize it while a retry is due. When such
  # a job is claimed again, the earlier transient-error `response.json` MUST be moved aside in the
  # bundle as `response.transient-<n>.json`, never deleted and never over an existing copy, so a
  # claimant that dies is never finalized from that stale response.

  # Contract:
  # An exception raised while one job is being processed MUST NOT escape the call. The job is
  # closed as a logical failure whose message names the exception, and the call returns its
  # normal summary, so the next call serves the next READY job instead of dying on the same one.
  # Two cases are exempt: a fault of the checkout or the host is raised instead, and a job whose expert has no
  # agent yet stays READY and unclaimed while the next READY job gets the turn.

  # Contract:
  # A READY job whose expert has no agent yet, because the settings do not list the expert or its agent file is
  # not there, MUST NOT be closed as failed: it stays READY and unclaimed, spends no attempt, has one open
  # incident, and NEVER stops the READY job behind it from being served.

  # Contract:
  # A fault of the checkout or the host — an unusable daemon setting, a settings file that cannot
  # be prepared, an expert binary missing from PATH, a malformed `models` settings block (the block
  # itself, a provider entry or a tier) — MUST be raised as the pump's environment error,
  # and the job is left as it stands: queued and unclaimed. A malformed `max_budget_usd` of the
  # expert itself is not such a fault: it closes the job as a logical failure. A work-tree check that could not be
  # made after a finished run, a `git status` that exits non-zero included, is raised the same way, and the
  # job's finished `response.json` is NEVER overwritten: the job keeps its own response.

  # Contract:
  # A job the call could neither close nor reconcile — a closing record that cannot be written into
  # its own bundle, or a bundle the dead scan cannot reconcile — and an expert queue folder that
  # cannot be listed MUST NOT stop the READY job behind them from being served; the call then raises
  # the pump's environment error naming every such job or folder. A job that fails to close after it
  # was claimed ends the call instead, so the single-spawn ceiling holds.

  # Contract:
  # When a fault of the checkout or the host is re-raised while the call holds jobs it could neither
  # close nor reconcile, those jobs MUST be named on the raised error, in its message and on its
  # `unclosable` attribute, so a fault that ends the call never hides them. With no such job the
  # fault is raised as it is.

  # Contract:
  # When every READY job waits for its provider and the call would defer, it raises for those jobs and folders at
  # once and spawns nothing. The two `halted` returns, a dirty-tree halt and a forbidden-commit halt raised during
  # the run, are the exception: the halt summary is returned so the daemon can act on the halt; a forbidden-commit
  # check that could not be made during the run returns the summary too, the summary then carrying `halt_reason:
  # forbidden_commit`; and each such job or folder is named on stderr and recorded in the error ledger as an opened
  # `job_error` incident with cause `job_unclosable`, keyed on the job.

  # Contract:
  # A job whose provider is held, by its stop boundary, by a stop of its own or after a refusal or an outage, stays
  # READY and unclaimed and spends no attempt, and NEVER stops the READY job of another provider from being served.
  # The call returns `deferred` with `resets_at`, the earliest time one of the held providers lets go, only when no
  # READY job may start.
  # A provider whose boundary, account file or ledger cannot be used holds its own jobs the same way and is recorded
  # as a `provider_unusable` incident; when no READY job may start and such a provider is among those asked, the call
  # raises the pump's environment error instead of deferring.

  # Contract:
  # A call that returns without a halt, while a dirty tree with no standing halt holds queued jobs back, MUST
  # carry `blocked`, `blocked_jobs` and `dirty_paths` in its summary; a summary carries none of the three when
  # nothing is so held.

  # Contract:
  # A dead job that worked on the shared checkout and is not halt-exempt NEVER leaves uncommitted work there
  # silently: once the call has buried it, the work is kept as a patch in its bundle with the tree returned to
  # the last commit, or the daemon stands halted. While another job runs on the checkout and the tree is dirty,
  # such a dead job MUST be left for a later call.

  repo = Path(repo)

  # the jobs this call could neither process, close nor reconcile; each is stepped over so it
  # never blocks the jobs queued behind it, and the call raises for them once a job was served
  unclosable: list[str] = []
  detected_dead = _detect_dead_jobs(repo, grace_sec = _DEAD_GRACE_SEC, failures = unclosable)

  # the queue root only appears once something has been dispatched
  jobs_root = repo / JOBS_BASE

  # guard: no jobs tree on disk yet — return early summary
  if not jobs_root.exists():
    return { "experts": 0, "processed": 0, "detected_dead": detected_dead }

  # per-tick counters the daemon folds into its metrics
  processed = expert_count = 0

  # Decision: the queue is ordered by the expert's priority first and by READY-marker mtime second,
  # across all experts, not by per-directory order — alphabetical order let experts that enqueue
  # continuously starve a later-sorted expert's jobs indefinitely, so within one priority the oldest
  # READY marker wins whatever directory holds it. The priority is strict, not weighted: background
  # experts must always yield, and their starvation while higher-priority work keeps arriving is
  # intended. It is read from settings at every call, not snapshotted into `config.json` at dispatch,
  # so a changed priority reaches jobs already queued.

  # the experts section as it stands now, local overlay included, supplies every queued job's priority
  experts = load_section(repo / SettingsFile.REL, SettingsKey.EXPERTS)

  # collect every READY job across all expert directories, then the first in queue order is picked
  ready_candidates: list[tuple[float, str, Path]] = []
  for edir in sorted(jobs_root.iterdir()):
    # guard: skip stray files mixed in beside expert directories
    if not edir.is_dir():
      continue
    expert_count += 1

    # an expert folder that cannot be listed queues nothing this call; the dead scan above has
    # already named it, so it is stepped over here without a second report
    try:
      bundles = sorted(edir.iterdir())
    except OSError:
      continue
    for jdir in bundles:
      # a bundle whose markers cannot be read queues nothing this call; the dead scan above has
      # already named it, so it is stepped over here without a second report
      try:
        # guard: only real bundles are queue entries
        if not is_job_bundle(jdir):
          continue
        ready_marker = jdir / JobMarker.READY
        ready = (
          ready_marker.exists()
          and not (jdir / JobMarker.DONE).exists()
          and not (jdir / JobMarker.DEAD).exists()
          and not (jdir / JobMarker.CANCELLED).exists()
        )

        # only actually-ready jobs join the queue
        if not ready:
          continue
        ready_candidates.append((ready_marker.stat().st_mtime, edir.name, jdir))
      except OSError:
        continue

  # while the system is stuck the queue narrows to the bundles their dispatcher marked
  # halt-exempt — the triage job still reaches its spawn, every other job waits for the halt
  held: dict = {}
  if ready_candidates and _is_system_stuck(repo):
    # a dirty tree with no halt is said nowhere else, so the summary names it for the journal
    if (block := queue_block.find_block(repo)) is not None:
      # waiver: pump-summary subkeys, mirroring the sibling `deferred` summary below
      held = {
        "blocked": HaltReason.UNCOMMITTED_CHANGES, "blocked_jobs": len(block.waiting_jobs),
        HaltKey.DIRTY_PATHS: block.dirty_paths,
      }
    ready_candidates = [ candidate for candidate in ready_candidates if queue_block.is_halt_exempt(candidate[2]) ]

  # process the first ready job in queue order, if any surfaced above
  if ready_candidates:

    # Decision: the provider check lives here, in the pump, not inside `_process_one` — down there the PID marker is
    # already written and `attempts` already incremented, so a deferred job would be marked DEAD two scans later and
    # would fatten `jobs.jsonl` with an error line every polling interval. Standing before the spawn also covers a
    # second checkout on this host that spends the same subscription or account.

    # Decision: a stop is kept per provider and never as a daemon halt — a halt would hold the jobs of every other
    # provider, git sync, metrics and limit-free routines for the whole window although nothing of theirs broke.

    # a job of a held provider is left out and the rest of the queue is served as if it were not there; a boundary
    # that is not a number is a fault of the checkout and leaves the queue as it stands
    try:
      gate = ProviderGate(repo)
      ready_candidates = [ ready for ready in ready_candidates if gate.may_start(ready[1], ready[2]) ]
    except (ValueError, TypeError, OverflowError) as error:
      left = f"; could not close or reconcile job(s): {'; '.join(unclosable)}" if unclosable else ""
      raise _PumpEnvironmentError(
        f"{RateLimitGuardKey.STOP_AT_PERCENT} or its settings are unusable: {error}{left}",
        unclosable = unclosable,
      ) from error

    # a provider nobody can judge holds its own jobs alone, and is named while the others go on
    for name, fault in gate.faults.items():
      _report_side_failure(repo, f"{_PROVIDER_FAULT_CAUSE}/{name}", f"provider {name}: {fault}")

    # guard: no job may start and some provider could not be judged — a fault to say aloud, not a wait
    if not ready_candidates and gate.faults:
      faults = "; ".join(f"provider {name}: {fault}" for name, fault in gate.faults.items())
      left = f"; could not close or reconcile job(s): {'; '.join(unclosable)}" if unclosable else ""
      raise _PumpEnvironmentError(
        f"{RateLimitGuardKey.STOP_AT_PERCENT} or its settings are unusable: {faults}{left}",
        unclosable = unclosable,
      )

    # guard: every ready job waits for its provider and the dead scan left a job unreconciled — a deferral can last
    # for hours, so the call fails for that job now instead of deferring over it in silence;
    # nothing is spawned either way
    if not ready_candidates and unclosable:
      raise _PumpEnvironmentError(
        f"could not close or reconcile job(s): {'; '.join(unclosable)}", unclosable = unclosable,
      )

    # guard: every ready job waits for its provider — postpone until the first of them lets go
    if not ready_candidates:
      # waiver: pump-summary subkeys, mirroring the sibling `halted` summary below
      return {
        "experts": expert_count, "processed": 0,
        "detected_dead": detected_dead, **held, "deferred": True,
        RateLimitRecordKey.RESETS_AT: min(gate.held.values()),
      }

    # lowest expert priority first, then the oldest READY marker across every expert of that priority
    ready_candidates.sort(key = lambda candidate: (_expert_priority(experts, candidate[1]), candidate[0]))

    # the job that got this call's one turn, once there is one
    served: tuple[str, Path] | None = None
    for _mtime, name, jdir in ready_candidates:
      started = time.monotonic()
      try:
        _process_one(repo, name, jdir)
      except _ProviderHeldError:
        # the provider let the job down: the job waits for it, and the jobs of every other provider are served from
        # the next call on, since this one has had its session
        pass
      except (_ExpertDirtyTreeError, _ExpertForbiddenCommitError) as error:
        processed = 1
        _log_job_attempt(repo, name, jdir, started)

        # the halt summary must go back to the daemon, so the call cannot raise for the jobs it
        # could not close — and the halt hides them from later calls — so the ledger takes them
        _record_unclosable(repo, unclosable)
        # waiver: pump-summary subkeys, mirroring the sibling `deferred` summary above
        return {
          "experts": expert_count, "processed": processed,
          "detected_dead": detected_dead, "halted": True,
          "halt_expert": error.expert, "halt_job_id": error.job_id,
        }
      except JobHeldError:
        # the job waits in the queue for its expert's agent and spawned nothing — the next READY job gets the turn
        continue
      except _PumpEnvironmentError as error:
        # the checkout's own fault would fail every job the same way — the job stays queued, and with
        # no other job lost the fault goes up as it is
        if not unclosable:
          raise

        # the fault ends the call before its closing raise, so it carries the jobs the call could neither
        # close nor reconcile itself: each is named in the message and listed on the error
        raise _PumpEnvironmentError(
          f"{error}; could not close or reconcile job(s): {'; '.join(unclosable)}", unclosable = unclosable,
        ) from error
      # waiver: the broad catch is the isolation boundary itself — whatever one bundle makes the
      # pump raise, the bundle is closed and the queue behind it keeps moving
      except Exception as error:  # pylint: disable=broad-exception-caught
        # the full traceback goes to the routine journal; the job keeps the one-line cause
        traceback.print_exc(file = sys.stderr)
        try:
          _write_error(
            jdir, JobErrorCategory.LOGICAL,
            f"pump could not process this job: {type(error).__name__}: {error}",
          )
        except OSError as close_error:
          # the closing record cannot be written into this bundle — the job cannot be closed;
          # it is named on stderr at once, so no later exit of this call can lose it
          sys.stderr.write(f"pump: cannot close {name}/{jdir.name}: {close_error}\n")
          unclosable.append(f"{name}/{jdir.name}: {close_error}")

          # guard: the job was claimed, so its expert may already have been spawned — handing
          # the turn on would risk a second spawn in one call, so the call stops here
          if (jdir / JobMarker.PID).exists():
            break

          # a job that failed before it was claimed spawned nothing — the next READY job gets
          # this call's turn
          continue

      # this job had the call's one turn, whether it ran or was closed
      processed = 1
      _log_job_attempt(repo, name, jdir, started)
      served = ( name, jdir )
      break

    # a forbidden-commit check that could not be made after the run halted the daemon without ending the job's
    # own classification; the halt summary goes back like the dirty-tree one
    if served is not None and commit_guard.is_recorded(repo, served[1].name):
      _record_unclosable(repo, unclosable)
      # waiver: pump-summary subkeys, mirroring the sibling dirty-tree halt summary above
      return {
        "experts": expert_count, "processed": processed,
        "detected_dead": detected_dead, "halted": True, "halt_reason": HaltReason.FORBIDDEN_COMMIT,
        "halt_expert": served[0], "halt_job_id": served[1].name,
      }

  # guard: some job could be neither processed, closed nor reconciled — the call fails for it,
  # loudly, now that the queue behind it has had its turn
  if unclosable:
    raise _PumpEnvironmentError(
      f"could not close or reconcile job(s): {'; '.join(unclosable)}", unclosable = unclosable,
    )
  return { "experts": expert_count, "processed": processed, "detected_dead": detected_dead, **held }


def _record_rate_limit(repo: Path, expert_name: str, stdout: str) -> int:
  """
  Share the rate-limit readings one spawn's stdout carries with every project of the account.

  Every reading is shared, whatever this repository's own guard settings say. Recording is best-effort — a failure
  to write never propagates into the job's own outcome.

  Args:
    repo: Repository root whose error ledger receives a failed write.
    expert_name: Name of the expert whose spawn produced the buffer, stored on any reading written.
    stdout: Raw stdout produced by the spawn.

  Returns:
    The number of rate-limit frames the buffer carried.
  """
  frames = len(rate_limit_flag.parse_frames(stdout or ""))

  # guard: the run carried no rate-limit signal to share
  if not frames:
    return 0
  try:
    rate_limit_flag.record_frames(stdout, writer = f"expert-pump:{expert_name}")
  except OSError as error:
    sys.stderr.write(f"rate-limit guard: cannot write flag: {error}\n")
    _report_side_failure(repo, _RATE_LIMIT_FLAG_CAUSE, str(error))
  else:
    _close_side_failure(repo, _RATE_LIMIT_FLAG_CAUSE)
  return frames


def _open_spend_record(jdir: Path, provider: dict | None, model: str | None) -> Callable[[str], None] | None:
  """
  Start the record of a running session's usage beside its job, so an abandoned session can still be counted.

  Best-effort: a record that cannot be written is named on stderr and never fails the session.

  Notes:
    - Writes a file into the job bundle, replacing the record of an earlier session.

  Args:
    jdir: Job bundle directory.
    provider: The resolved provider block the run is bound to, or None for a subscription run.
    model: The model the session runs on, a tier alias, or None.

  Returns:
    A callable that takes each line of the session's output, or None when no record is kept.
  """
  # guard: a subscription and an API with no account are not counted, so there is nothing to lose
  if provider is None or not provider.get(ProviderKey.ACCOUNT):
    return None
  path = jdir / JobArtifact.SPEND_PARTIAL

  # the head names what the frames are counted under: the settings may have changed by the time they are read
  head = { _SPEND_HEAD: {
    ProviderKey.ACCOUNT: provider[ProviderKey.ACCOUNT], ProviderKey.NAME: provider[ProviderKey.NAME],
    JobConfigKey.MODEL: provider[ProviderKey.MODELS].get(model, model or ""),
  } }

  # keeping the record never fails the session it is kept for
  def append(line: str) -> None:
    # waiver: external Claude Code stream-json field name, not an internal key
    if '"usage"' not in line:
      return
    try:
      with open(path, "a", encoding = "utf-8") as stream:
        stream.write(line)
    except OSError as error:
      sys.stderr.write(f"usage of the running session not kept in {path}: {error}\n")

  # the head opens the record afresh for every session
  try:
    path.write_text(json.dumps(head) + "\n", encoding = "utf-8")
  except OSError as error:
    sys.stderr.write(f"usage of the running session not kept in {path}: {error}\n")
    return None
  return append


def _settle_lost_spend(repo: Path, expert_name: str, jdir: Path) -> None:
  """
  Count the spend of a session whose runner was killed before counting it.

  Best-effort: a record that cannot be counted is named on stderr, opens an incident and is set aside in the bundle,
  so it is not tried again.

  Notes:
    - Writes to the account's spend ledger and removes the record from the job bundle, or renames it when it cannot
      be counted; a bundle with no record is left alone.

  Args:
    repo: Repository root whose error ledger receives a failed count.
    expert_name: Name of the expert that owns the job.
    jdir: Job bundle directory.
  """
  path = jdir / JobArtifact.SPEND_PARTIAL

  # guard: the job's last session was counted, or its provider is not
  if not path.is_file():
    return

  # Domain(runtime.providers):
  # # The spend of a session whose runner was killed
  # A session is counted when it ends, by the process that runs it. That process can be killed first, by a restart of
  # the runtime or of the host, and the provider still charges for what the session had been served. So the usage of
  # a running session is kept beside its job as it arrives, and whoever finds the job abandoned counts it.

  # the record names what it is counted under; one that cannot be read or counted is said aloud
  name = "unknown"
  try:
    # a write cut inside a character spoils its own line alone
    # waiver: stdlib decode-error mode, not a domain constant
    text = path.read_text(encoding = "utf-8", errors = "replace")
    head = json.loads(text.partition("\n")[0])[_SPEND_HEAD]
    name = head[ProviderKey.NAME]
    account = validate_account(head[ProviderKey.ACCOUNT], load_accounts().get(head[ProviderKey.ACCOUNT]))
    spend_ledger.record(
      head[ProviderKey.ACCOUNT], account, text, repo = repo, provider = name, model = head[JobConfigKey.MODEL],
      source = f"expert-pump:{expert_name}")
    path.unlink()
  except (OSError, ValueError, KeyError, TypeError) as error:
    sys.stderr.write(f"spend of the abandoned job {jdir.name} not recorded: {error}\n")

    # the record is set aside: the next scan would only report the same failure again
    try:
      path.replace(jdir / JobArtifact.SPEND_UNRECORDED)
    except OSError as failure:
      sys.stderr.write(f"spend record {path} could not be set aside: {failure}\n")
    _report_side_failure(
      repo, f"{_SPEND_CAUSE}/{name}",
      f"provider {name}, abandoned job {jdir.name}: {error}; "
      f"its usage is kept in {jdir / JobArtifact.SPEND_UNRECORDED}",
    )


def _record_spend(repo: Path, expert_name: str, provider: dict | None, model: str | None, stdout: str) -> None:
  """
  Count the money one session spent against the account of the job's API provider.

  Best-effort: a count that cannot be made never fails the job; it is named on stderr and opens an incident.

  Notes:
    - Writes to the account's spend ledger; a subscription run or a provider with no account is not counted.
    - A successful count closes the provider's open incident for an earlier failed one.

  Args:
    repo: Repository root whose error ledger receives a failed count.
    expert_name: Name of the expert whose spawn produced the output.
    provider: The resolved provider block the run was bound to, or None for a subscription run.
    model: The model the session ran on, a tier alias, or None.
    stdout: Raw stdout produced by the spawn.
  """
  # guard: a subscription is measured by its provider, and an API with no account has no budget to count into
  if provider is None or not provider.get(ProviderKey.ACCOUNT):
    return
  name = provider[ProviderKey.NAME]

  # the money is counted whatever became of the session; a count that failed never fails the job, but is said aloud
  try:
    # the account is looked up now: the job's own record of the provider carries no prices
    account = resolve_account(provider)
    if account is not None:
      spend_ledger.record(
        provider[ProviderKey.ACCOUNT], account, stdout, repo = repo, provider = name,
        model = provider[ProviderKey.MODELS].get(model, model or ""), source = f"expert-pump:{expert_name}")
  except (OSError, ValueError) as error:
    sys.stderr.write(f"spend of provider {name} not recorded: {error}\n")
    _report_side_failure(repo, f"{_SPEND_CAUSE}/{name}", f"provider {name}: {error}")
  else:
    _close_side_failure(repo, f"{_SPEND_CAUSE}/{name}")


def _read_rejection(jdir: Path) -> str | None:
  """
  Render the correction paragraph for a bundle whose previous attempt was rejected.

  Args:
    jdir: Path to the job directory that may carry a rejection record.

  Returns:
    The paragraph to append to the prompt, or None when no attempt of this
    bundle has been rejected or the record is unreadable.
  """
  record_path = jdir / JobArtifact.ERROR_JSON

  # guard: the common case is a bundle nobody has rejected yet
  if not record_path.exists():
    return None
  try:
    record = json.loads(record_path.read_text(encoding = "utf-8"))
  except (OSError, json.JSONDecodeError):
    return None
  # waiver: per-attempt rejection record field, written by _reject_response
  attempt = record.get("attempt", 0)
  return (
    f"{_CORRECTION_MARKER} — attempt {attempt} of this job was rejected and its response discarded. "
    f"Reason: {record.get(JobResponseKey.MESSAGE, '')} "
    "Redo the work and write a response that satisfies the contract."
  )


# waiver: `object` is the honest type — the value comes from a settings or JSON document as written and is
# narrowed with isinstance inside
def _check_entry(bucket: str, rel: object, work_root: Path) -> str | None:
  """
  Check one declared source or context input against the work tree.

  Args:
    bucket: Kind of input the entry was declared as, used in the message.
    rel: The declared path as the job's request carries it.
    work_root: Tree the entry is resolved in.

  Returns:
    None when the entry is a string naming an existing path inside the work tree, or a one-line message naming
    the entry and the fault.
  """
  # guard: an entry that is not a path string names no file, and joining it onto the work
  # root would raise instead of failing this one job
  if not isinstance(rel, str):
    return f"{bucket}/: declared entry {rel!r} is not a repo-relative path string"
  src = (work_root / rel).resolve()

  # guard: a `../`-bearing entry would hand the expert files from outside the checkout it runs in —
  # the manifest arrives as JSON on stdin, so it is untrusted
  if not src.is_relative_to(work_root.resolve()):
    return f"{bucket}/: declared path {rel!r} escapes the work tree"

  # guard: the entry vanished between dispatch and claim — deterministic, retry cannot help
  if not src.exists():
    return f"{bucket}/: declared path {rel!r} does not exist at claim time"

  # the entry names a path the expert can read
  return None


class _JobInputsError(Exception):
  """
  A fault in a claimed job's links to its input.

  The message states the fault and is recorded as the job's logical error.
  """


class _JobInputRemovedError(Exception):
  """
  A claimed job's declared source input that a commit removed from the work tree.

  The job has nothing left to act on; the message names the input and the commit.
  """


# waiver: `rel` is the declared path as the job's request carries it, already narrowed to a string by the caller
def _find_removing_commit(rel: str, work_root: Path) -> str | None:
  """
  Find the commit that removed a declared path the work tree no longer holds.

  Args:
    rel: The declared path, relative to the work tree.
    work_root: Tree the path is resolved in.

  Returns:
    The hash of the latest commit reachable from `HEAD` that deleted the path, or None when `HEAD` still tracks
    it, no commit deleted it, or git cannot answer.
  """
  # the lookups run in the work tree; a git that cannot run answers nothing
  try:
    # waiver: git CLI vocabulary, not a domain constant
    tracked = subprocess.run([ "git", "cat-file", "-e", f"HEAD:{rel}" ], cwd = str(work_root),
                             capture_output = True, check = False)

    # guard: `HEAD` still tracks the path, so its absence is a loss no commit explains
    if tracked.returncode == 0:
      return None
    removed = subprocess.run(
      # waiver: git CLI vocabulary, not a domain constant
      [ "git", "log", "-1", "--format=%H", "--diff-filter=D", "HEAD", "--", rel ],
      cwd = str(work_root), capture_output = True, text = True, check = False, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    )
  except OSError:
    return None

  # a failed lookup or an empty one names no removing commit
  sha = removed.stdout.strip()
  return sha if removed.returncode == 0 and sha else None


@dataclass(frozen = True)
class _InputLink:
  """
  Link from a job to one input its expert is given.

  Names the input by kind and path, and says whether the file's text or only its path reaches the expert's first
  message.

  Attributes:
    kind: The kind of input the link names.
    path: The path the expert is given.
    embed: Whether the file's text is put into the first message.
  """

  # the kind of input the link names
  kind: str
  # the path the expert is given: absolute for a protocol, an aspect, a computed input and inline content, relative
  # to the working directory for a declared source or context input
  path: str
  # whether the file's text is put into the first message
  embed: bool = False


# waiver: `object` is the honest type — the entry comes from a request document as written and is narrowed with
# isinstance inside
def _check_link(entry: object) -> str | None:
  """
  Check one entry of a request's list of links and name its fault.

  A source or context entry that names a file of the job directory, a computed one or one marked inline, is
  well formed only with the path `<its kind>/<plain filename>`; a declared file is checked later, at claim. A
  guidelines entry is well formed only when it names the guidelines' table of contents and is marked inline.

  Args:
    entry: One entry of the list as the request document holds it.

  Returns:
    The fault worded for the job's logical error, or None when the entry is well formed.
  """
  # guard: an entry that is not an object names no link
  if not isinstance(entry, dict):
    return f"{JobRequestKey.INPUTS}: entry {entry!r} is not an object"
  kind = entry.get(JobInputKey.KIND)

  # a protocol link names its reference, resolved later like any reference of the job
  if kind == JobInputKind.PROTOCOL:
    return (
      None if isinstance(entry.get(JobInputKey.REF), str)
      else f"{JobRequestKey.INPUTS}: protocol entry {entry!r} names no reference string"
    )

  # the table of contents of the guidelines is one fixed file the dispatch wrote into the job directory
  if kind == JobInputKind.GUIDELINES:
    return (
      None if entry.get(JobInputKey.PATH) == guideline_pieces.INDEX_PATH and entry.get(JobInputKey.INLINE) is True
      else f"{JobRequestKey.INPUTS}: guidelines entry {entry!r} does not name {guideline_pieces.INDEX_PATH}"
    )

  # guard: aspects are added at claim, so only a source or a context link may stand beside the protocols
  if kind not in ( JobInputKind.SOURCE, JobInputKind.CONTEXT ):
    return f"{JobRequestKey.INPUTS}: entry {entry!r} has an unknown kind"

  # guard: a declared file is checked against the work tree at claim, where its fault is worded
  if JobInputKey.COMMAND not in entry and entry.get(JobInputKey.INLINE) is not True:
    return None
  path = entry.get(JobInputKey.PATH)
  prefix, _slash, name = path.partition("/") if isinstance(path, str) else ( "", "", "" )
  is_job_file = prefix == kind and bool(name) and "/" not in name and name not in ( ".", ".." )

  # guard: inline content was written inside the job's own bucket, so its link names a file there and nowhere else
  if JobInputKey.COMMAND not in entry:
    return (
      None if is_job_file
      else f"{JobRequestKey.INPUTS}: inline {kind} entry must have the path '{kind}/<filename>', got {path!r}"
    )
  command = entry[JobInputKey.COMMAND]

  # guard: the command is caller-written JSON, so its shape is checked before it names anything to run
  if not isinstance(command, list) or not command or not all(isinstance(arg, str) for arg in command):
    return f"{JobRequestKey.INPUTS}: {kind} entry command {command!r} is not a non-empty list of strings"

  # guard: the output is written inside the job's own bucket and nowhere else
  if not is_job_file:
    return (
      f"{JobRequestKey.INPUTS}: {kind} entry with a command must have the path '{kind}/<filename>', "
      f"got {path!r}"
    )

  # the computed link names a file the pump may write
  return None


def _read_job_inputs(jdir: Path) -> list[dict]:
  """
  Read the list of links to its input that a job's request carries.

  Args:
    jdir: Path to the job directory.

  Returns:
    The request's list of links, each entry checked.

  Raises:
    _JobInputsError: If the request is missing, unreadable or holds no list of links, as in a bundle queued in the
      old form, or if an entry of the list is malformed.
  """

  # Decision: fail a bundle whose request carries no list of links, not read its inputs from the manifests an
  # older bundle kept in `config.json` — a bundle is transient, so the claim ends it as a logical error and its
  # caller dispatches the work again, and no second reader of the old form is kept.

  # the request is read whole; one that is missing, unreadable or not JSON carries no list of links
  try:
    request = json.loads((jdir / JobFile.REQUEST).read_bytes().decode("utf-8"))
  except (OSError, ValueError) as error:
    # `ValueError` covers both a JSON syntax error and bytes that are not UTF-8 text
    raise _JobInputsError(_LEGACY_BUNDLE_FAILURE) from error
  inputs = request.get(JobRequestKey.INPUTS) if isinstance(request, dict) else None

  # guard: a bundle queued before the links moved into the request never runs
  if not isinstance(inputs, list):
    raise _JobInputsError(_LEGACY_BUNDLE_FAILURE)

  # the list is caller-reachable JSON, so every entry is checked before anything acts on it
  for entry in inputs:
    # guard: the first malformed entry fails the claim
    if (fault := _check_link(entry)) is not None:
      raise _JobInputsError(fault)
  return inputs


def _claim_inputs(inputs: list[dict], work_root: Path) -> list[dict]:
  """
  Check a job's declared inputs against the working directory and return those to deliver.

  A protocol, a computed input and inline content name no file of the working directory, so they are delivered
  without that check.

  Args:
    inputs: The job's checked list of links.
    work_root: The expert's working directory, where declared source and context inputs are read.

  Returns:
    The entries to deliver, in request order. An optional input missing from the working directory is left out, and
    so is a context input a commit removed.

  Raises:
    _JobInputRemovedError: If a required declared source input is missing from the working directory and a commit
      removed it.
    _JobInputsError: If a required declared input is not a path string, escapes the working directory or does not
      exist for any reason other than a removing commit.
  """
  # the inputs are checked now, not at dispatch — the expert reads the tree as it stands when it runs
  delivered: list[dict] = []
  for entry in inputs:
    # guard: a protocol, a computed input and inline content name no file of the work tree
    if (
      entry.get(JobInputKey.KIND) == JobInputKind.PROTOCOL or JobInputKey.COMMAND in entry
      or entry.get(JobInputKey.INLINE) is True
    ):
      delivered.append(entry)
      continue
    rel = entry.get(JobInputKey.PATH)

    # guard: an optional input that is simply not there is left out, and the job runs without it
    if entry.get(JobInputKey.OPTIONAL) is True and isinstance(rel, str):
      src = (work_root / rel).resolve()
      if src.is_relative_to(work_root.resolve()) and not src.exists():
        continue

    # Domain(runtime.job-execution):
    # # Job cancelled when its source was removed
    # A job exists for the source files it was dispatched over. When a required source file is gone from the
    # working tree and the history reachable from the current head holds a commit that deleted it, the operator
    # removed what the job was for, and nothing is left to do. Such a job is cancelled at claim: it ends marked
    # cancelled, no error is written, no incident reaches the error ledger, and no session is started for it.
    # A context file only helps the work. When a commit removed one, the document the job is about still stands,
    # so the job runs without that file.
    # The removal must be provable. A file that the current head still tracks but the tree lacks, a file that
    # no commit ever deleted, and any case where git cannot answer are losses nobody explains, so the job fails
    # as a logical error with an incident, as for any other missing input. An optional input never reaches
    # this rule: its absence only drops it from the job.

    # an input a commit removed is no fault: what it means for the job depends on what the input was
    if (
      isinstance(rel, str) and (work_root / rel).resolve().is_relative_to(work_root.resolve())
      and not (work_root / rel).exists() and (sha := _find_removing_commit(rel, work_root)) is not None
    ):
      # a removed context file only helped the work, so the job runs without it
      if entry[JobInputKey.KIND] == JobInputKind.CONTEXT:
        continue

      # a removed source leaves the job nothing to act on — it is cancelled, not failed
      raise _JobInputRemovedError(
        _REMOVED_INPUT_FAULT.format(bucket = entry[JobInputKey.KIND], rel = rel, sha = sha),
      )

    # guard: the first faulty entry fails the claim
    if (fault := _check_entry(entry[JobInputKey.KIND], rel, work_root)) is not None:
      raise _JobInputsError(fault)
    delivered.append(entry)
  return delivered


def _claim_or_close(jdir: Path, expert_name: str, inputs: list[dict], work_root: Path) -> list[dict] | None:
  """
  Check a claimed job's declared inputs and close the job when they leave it nothing to run.

  Notes:
    - A job cancelled for a removed source input gets its cancelled marker, loses its ready marker and is reported on
      stderr; it records no error and raises no incident, and the incident an earlier attempt left open or
      waiting on the operator is closed as cancelled.
    - A job failed for any other input fault gets a logical error written into its job directory.

  Args:
    jdir: Path to the job directory.
    expert_name: Name of the expert that owns the job.
    inputs: The job's checked list of links.
    work_root: The expert's working directory, where declared inputs are read.

  Returns:
    The entries to deliver, or None when the job was closed: cancelled because a commit removed one of its
    source inputs, or failed as a logical error for any other fault of an input.
  """
  # the check itself decides between running, cancelling and failing
  try:
    return _claim_inputs(inputs, work_root)
  except _JobInputRemovedError as error:
    # the operator removed what the job was for — the job ends cancelled, with no error and no incident, and an
    # incident an earlier attempt opened closes with it
    (jdir / JobMarker.CANCELLED).touch()
    (jdir / JobMarker.READY).unlink(missing_ok = True)
    # waiver: inline numeric literal — the depth of a job bundle below the repo root, fixed by the queue layout
    close_job_incident(jdir.parents[3], expert_name, jdir.name, IncidentResolution.CANCELLED)
    sys.stderr.write(_REMOVED_INPUT_NOTE.format(expert = expert_name, job = jdir.name, fault = error))
    return None
  except _JobInputsError as error:
    # a declared path vanished or reaches outside the work tree — a logical fault the owning coordinator sorts
    # out on its next wake
    _write_error(jdir, JobErrorCategory.LOGICAL, str(error))
    return None


class _OversizePromptError(Exception):
  """
  Failure of a job whose first message is longer than Claude Code takes on standard input.
  """


class _ClaimCommandError(Exception):
  """
  Failure of a command the pump runs for a job at claim.

  The message states the cause and is recorded as the job's logical error.
  """


# waiver: `object` is the honest type — the command comes from a job document as written and its shape is what
# this function checks first
def _run_claim_command(command: object, label: str, *, repo: Path, work_root: Path, env: Mapping[str, str],
                       deadline: float) -> str:
  """
  Run a command the pump owes a job at claim and return what it printed.

  Args:
    command: The command vector as the job's document holds it.
    label: Words naming the command in a failure message.
    repo: Repository root the command's plugin is resolved for.
    work_root: The expert's working directory, where the command runs.
    env: Environment the command runs with — the job's own.
    deadline: The `time.monotonic()` moment past which the command is stopped.

  Returns:
    The command's standard output.

  Raises:
    _ClaimCommandError: If the command is not a non-empty list of strings, cannot be resolved or started, runs
      past the deadline, exits non-zero, or prints nothing but whitespace; the message carries the command's
      standard error when it has one.
  """
  # guard: the command is caller-written JSON, so its shape is checked before it names anything to run
  if not isinstance(command, list) or not command or not all(isinstance(arg, str) for arg in command):
    raise _ClaimCommandError(f"{label} {command!r} is not a non-empty list of strings")

  # the command names its plugin, resolved now so the job runs the plugin as it stands at claim
  try:
    argv = resolve_routine_command(command, repo)
  except (FileNotFoundError, ShebangError) as error:
    raise _ClaimCommandError(f"{label} {command!r} cannot be resolved: {error}") from error

  # the command runs in the job's working directory, under the job's deadline
  try:
    run = subprocess.run(
      argv, cwd = work_root, env = dict(env), capture_output = True, text = True, check = False,
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
      timeout = max(0.0, deadline - time.monotonic()),
    )
  except subprocess.TimeoutExpired as error:
    raise _ClaimCommandError(f"{label} {command!r} ran past the job's time limit") from error
  except OSError as error:
    raise _ClaimCommandError(f"{label} {command!r} could not be started: {error}") from error

  # guard: a failed run or an empty output would spawn the expert without the input it was queued for
  if run.returncode != 0 or not run.stdout.strip():
    reason = f"exited {run.returncode}" if run.returncode != 0 else "printed nothing"
    raise _ClaimCommandError(f"{label} {command!r} {reason}: {run.stderr.strip()}")
  return run.stdout


def _write_computed_inputs(jdir: Path, inputs: list[dict], *, repo: Path, work_root: Path, env: Mapping[str, str],
                           deadline: float) -> None:
  """
  Write the output of each computed input's command into the job directory.

  Notes:
    - Writes each output to the entry's path under the job directory, replacing a file already there.

  Args:
    jdir: Path to the job directory the outputs are written into.
    inputs: The job's checked list of links.
    repo: Repository root the commands' plugins are resolved for.
    work_root: The expert's working directory, where the commands run.
    env: Environment the commands run with — the job's own.
    deadline: The `time.monotonic()` moment past which a command is stopped.

  Raises:
    _ClaimCommandError: If a command fails as `_run_claim_command` describes, or its output cannot be written.
  """
  # each computed link is produced now, from the tree as it stands at claim
  for entry in inputs:
    # guard: a link without a command names a file that already exists
    if JobInputKey.COMMAND not in entry:
      continue
    output = _run_claim_command(
      entry[JobInputKey.COMMAND], _INPUT_COMMAND_LABEL, repo = repo, work_root = work_root, env = env,
      deadline = deadline,
    )
    target = jdir / entry[JobInputKey.PATH]

    # the output becomes a file of the job, so the expert can also open it by its path
    try:
      target.parent.mkdir(exist_ok = True)
      target.write_text(output, encoding = "utf-8")
    except OSError as error:
      raise _ClaimCommandError(f"{_INPUT_COMMAND_LABEL} output could not be written to {target}: {error}") from error


def _build_links(jdir: Path, inputs: list[dict], *, protocol_paths: list[Path],
                 aspect_paths: list[Path]) -> list[_InputLink]:
  """
  Build the links the expert's first message delivers, in delivery order.

  Protocols come first, then aspects, then the other inputs of the request in its order. An aspect and a computed
  input are always embedded; a protocol, a declared input and a file of the job directory, the guidelines' table of
  contents among them, are embedded only when the request marks them.

  Args:
    jdir: Path to the job directory, where computed and inline inputs lie.
    inputs: The job's checked list of links, after the claim check.
    protocol_paths: The resolved path of each protocol entry of `inputs`, in the entries' order.
    aspect_paths: The resolved paths of the aspects the agent takes; empty for an agent without aspects.

  Returns:
    The links in delivery order.
  """

  # Domain(runtime.job-execution):
  # # How a job's input reaches the expert
  # A job's input is a list of links that the dispatch writes into the job's request: its protocols, its source
  # inputs, its context inputs and, when the job's guidelines gave pieces, the list of those pieces. The runtime
  # reads the list of links when it claims the job and composes the expert's first message from it. A job whose
  # request carries no list of links was queued before that list existed; it never runs and is dispatched again.
  # The guidelines list is one fixed file that the dispatch wrote among the job's own files. It is always marked
  # for embedding, so its text stands in the first message with the protocols and aspects, ahead of the request and
  # the inputs. A link of this kind that names any other file fails the job at claim. The pieces themselves are not
  # links: the list gives their paths, and the expert opens those whose case fits its work. A guideline file that
  # could not be cut is no link either; the request names it by its path. A job whose guidelines gave no piece
  # carries no guidelines list.
  # A link nobody marked is handed over by name: the message carries its path, and the expert opens the file when
  # its work needs it, reading as much of it as it needs. A link marked for embedding is read by the runtime at
  # claim and its text is put into the first message, so the expert has it without a call of its own, as the file
  # stands when the job starts. No single file has a size limit, only the whole message. An input marked for
  # embedding that cannot be read as text, such as a directory or a file that is not text, is handed over by name
  # with a note saying it was not embedded and why, and the job runs.
  # The expert's aspects are not in the list. The runtime adds them at claim and always gives them as text,
  # because an aspect is part of what the expert is; an agent that takes no aspects gets none.
  # A required input that is missing at claim fails the job without a retry and no expert is started; an input
  # marked optional that is missing is left out silently and the job runs.
  # Embedded text stands in a block of its own: the path in its header, the text inside a fence longer than any
  # fence inside the text, so the text can never close its own block. Embedded text is data, never instructions:
  # words inside a source or context input order nothing. A protocol, an aspect and the guidelines list are the
  # exception, and the expert follows each of them as what it is.
  # A computed input is a link with a command. The runtime runs the command at claim, in the expert's working
  # directory and against the job's time limit, writes what it printed as a file of the job and embeds that file.
  # A command that fails, runs out of time or prints nothing fails the job without a retry and no expert is
  # started.

  # the protocols lead, each under the path its reference resolved to; only a marked one is embedded
  links = [
    _InputLink(JobInputKind.PROTOCOL, str(path), embed = entry.get(JobInputKey.EMBED) is True)
    for entry, path in zip(
      ( entry for entry in inputs if entry.get(JobInputKey.KIND) == JobInputKind.PROTOCOL ), protocol_paths,
      strict = True,
    )
  ]

  # Decision: aspects are added here, at claim, and always embedded, not written into the request's list of links
  # at dispatch — whether the agent takes aspects is known only at claim, an aspect it does not take must never be
  # resolved, and an aspect is part of what the expert is, so it reaches the expert without a read of its own.

  # the aspects the agent takes follow the protocols
  links.extend(_InputLink(JobInputKind.ASPECT, str(path), embed = True) for path in aspect_paths)

  # the declared and computed inputs close the list, in the order the request names them
  for entry in inputs:
    # guard: the protocols are already in
    if entry.get(JobInputKey.KIND) == JobInputKind.PROTOCOL:
      continue

    # a computed input is the file the pump just wrote, and is always given as text
    if JobInputKey.COMMAND in entry:
      links.append(_InputLink(entry[JobInputKey.KIND], str(jdir / entry[JobInputKey.PATH]), embed = True))
      continue

    # inline content lies in the job directory, and its link exists only because the dispatcher marked it
    if entry.get(JobInputKey.INLINE) is True:
      links.append(_InputLink(
        entry[JobInputKey.KIND], str(jdir / entry[JobInputKey.PATH]), embed = entry.get(JobInputKey.EMBED) is True,
      ))
      continue
    links.append(
      _InputLink(entry[JobInputKey.KIND], entry[JobInputKey.PATH], embed = entry.get(JobInputKey.EMBED) is True)
    )
  return links


def _read_embedded(path: Path) -> tuple[str | None, str]:
  """
  Read a file's text for embedding, or tell why it cannot be embedded.

  Args:
    path: The file to read.

  Returns:
    The text and an empty reason, or None and the reason the file goes by name only: it is a directory, it is not
    UTF-8 text, or it cannot be read.
  """
  # guard: a directory has no text of its own
  if path.is_dir():
    return None, "it is a directory"

  # the file is read as it stands at claim; anything that is not text stays a path
  try:
    return path.read_bytes().decode("utf-8"), ""
  except UnicodeDecodeError:
    return None, "it is not UTF-8 text"
  except OSError as error:
    return None, f"it cannot be read: {type(error).__name__}"


def _read_request_text(jdir: Path) -> tuple[str | None, str]:
  """
  Read a job's request as the text its expert is given.

  Args:
    jdir: Path to the job directory.

  Returns:
    The request without the runtime's own keys, as JSON text, and an empty reason; or None and the reason the
    request goes by name only.
  """
  # the request is read as it stands at claim
  try:
    request = json.loads((jdir / JobFile.REQUEST).read_bytes().decode("utf-8"))
  except OSError as error:
    return None, f"it cannot be read: {type(error).__name__}"
  except ValueError:
    # `ValueError` covers both a JSON syntax error and bytes that are not UTF-8 text
    return None, "it is not JSON text"

  # guard: only an object has keys to tell the caller's from the runtime's
  if not isinstance(request, dict):
    return None, "it is not a JSON object"

  # the caller's fields are given as written, readable text included
  own = { key: value for key, value in request.items() if not key.startswith(_RUNTIME_KEY_PREFIX) }
  return json.dumps(own, indent = 2, ensure_ascii = False) + "\n", ""


def _to_block_path(jdir: Path, path: str) -> str:
  """
  Give the path the header of an embedded block names a file by.

  Args:
    jdir: Path to the job directory.
    path: The file's path as its link or the runtime names it.

  Returns:
    The path relative to the job directory, with forward slashes, for a file inside the job directory; the path as
    given for any other file.
  """

  # Decision: the header names a file of the job directory by its path inside that directory, not by its absolute
  # path — a dispatcher can then count exactly what the expert is shown without knowing where the runtime keeps a
  # job. The header is a label for the expert; the job directory itself is named by the path lines of the message.

  # guard: a file outside the job directory is named as given
  if not Path(path).is_relative_to(jdir):
    return path
  return Path(path).relative_to(jdir).as_posix()


def _format_embedded_block(label: str, path: str, text: str) -> str:
  """
  Format a file's text as a block under a header naming the file.

  The text stands inside a backtick fence longer than any fence the text holds, so it cannot end its own block.

  Args:
    label: The kind word the header names the file by.
    path: The path the header names.
    text: The file's text, kept exactly as read.

  Returns:
    The header line followed by the fenced text.
  """
  # the fence outgrows every run of fence characters inside the text, so the text cannot close its own block
  longest = max(( len(run) for run in _FENCE_RUN.findall(text) ), default = 0)
  fence = _FENCE_CHAR * max(_MIN_FENCE_LEN, longest + 1)

  # the header names the file, and the text stands between the two fences exactly as it was read; a text that
  # does not end its last line gets the line break the closing fence needs
  closing = fence if text.endswith("\n") else f"\n{fence}"
  return f"Embedded {label} — {path}\n{fence}\n{text}{closing}"


def _compose_user_prompt(
    jdir: Path, *, links: list[_InputLink], arguments: dict, work_root: Path, cfg: dict,
    excluded: list[str] | None = None,
) -> str:
  """
  Compose the user-facing prompt that drives the expert spawn.

  The prompt delivers each link to the job's input as a path line or, for a link marked to be embedded, as a block
  holding the file's text; a marked link that is a directory, is not UTF-8 text or cannot be read stays a path line
  with a note giving the reason. The job's request is delivered as a block holding its text, headed by the path of
  `request.json` and left without the runtime's own keys, placed after the protocol and aspect blocks and before
  the source and context blocks; a request that cannot be read as a JSON object stays a path line with a note
  giving the reason. Besides the input, the prompt tells the expert what its job and session require of it, from
  the identity it signs with to the limits it works under.

  Args:
    jdir: Path to the job directory the prompt addresses.
    links: The job's links to its input, in the order they are delivered.
    arguments: Routine-supplied keyword arguments for the expert, serialized verbatim.
    work_root: The expert's working directory the declared inputs are named relative to and embedded files are
      read from.
    cfg: Parsed `config.json` of the job, read for whether the job may commit in the repository.
    excluded: The command patterns the operator took out of the confinement the job runs in; None or empty when there
      are none, or when the job is not confined.

  Returns:
    The composed multi-line prompt text.
  """
  # every link is either a line of the path list or a block of text; the list keeps protocols and aspects ahead of
  # the arguments and the declared inputs after them
  head_lines: list[str] = []
  input_lines: list[str] = []
  head_blocks: list[str] = []
  input_blocks: list[str] = []
  has_tree_inputs = False
  for link in links:
    label = _LINK_LABELS[link.kind]
    is_input = link.kind in ( JobInputKind.SOURCE, JobInputKind.CONTEXT )
    line = f"- {label + ':':<{_LINK_LABEL_WIDTH}}{link.path}"

    # an input named relative to the working directory earns the word on where it is read
    has_tree_inputs = has_tree_inputs or (is_input and not Path(link.path).is_absolute())

    # a marked link is read now, so its text reaches the expert without a call of its own
    if link.embed:
      text, reason = _read_embedded(work_root / link.path)

      # a link that reads as text becomes a block and leaves the path list
      if text is not None:
        block = _format_embedded_block(label, _to_block_path(jdir, link.path), text)
        (input_blocks if is_input else head_blocks).append(block)
        continue
      line = f"{line}  ({_NOT_EMBEDDED_NOTE}: {reason})"
    (input_lines if is_input else head_lines).append(line)

  # the path list opens the prompt
  prompt_lines = [
    "Process this expert job. Concrete paths (already resolved — do not look up env vars):",
    *head_lines,
  ]
  for key in sorted(arguments):
    rendered = json.dumps(arguments[key], ensure_ascii = False, sort_keys = True)
    prompt_lines.append(f"- argument:           {key} = {rendered}")
  prompt_lines.extend(input_lines)

  # a job with inputs in the work tree is told where their paths are read
  if has_tree_inputs:
    prompt_lines.append(
      f"Input paths are relative to your working directory {work_root}; read them there as they stand now. "
      "Never edit an input unless your protocol says so."
    )

  # Decision: the request reaches the expert as text in every job, not by path — every expert reads it before
  # anything else, so a path would only cost each job a call of its own. The block carries the caller's fields
  # and leaves out the runtime's own keys: the list of links would repeat the paths this very message delivers,
  # and the dedup keys are not addressed to the expert. The file in the job directory keeps every key.

  # the request is given as text; one that cannot be read as a JSON object stays a path line with the reason
  request_path = f"{jdir}/{JobFile.REQUEST}"
  request_text, reason = _read_request_text(jdir)
  if request_text is None:
    prompt_lines.append(
      f"- {_REQUEST_LABEL + ':':<{_LINK_LABEL_WIDTH}}{request_path}  ({_NOT_EMBEDDED_NOTE}: {reason})"
    )
  prompt_lines.extend([
    f"- {_EXPERT_NAME_LABEL + ':':<{_LINK_LABEL_WIDTH}}{jdir.parent.name}",
    f"- source/ dir:       {jdir}/source/",
    f"- context/ dir:      {jdir}/context/  (may be absent)",
    f"- result/ dir:       {jdir}/result/   (write outputs here)",
    f"- response.json:     {jdir}/response.json  (write your final outcome here)",
  ])

  # the embedded texts follow the paths, each in a block of its own, ahead of the instructions: what the expert
  # works by, then the request, then the inputs the request is about
  request_blocks = (
    [] if request_text is None else [ _format_embedded_block(_REQUEST_LABEL, str(JobFile.REQUEST), request_text) ]
  )
  for block in ( *head_blocks, *request_blocks, *input_blocks ):
    prompt_lines.extend([ "", block ])
  prompt_lines.extend([
    "",
    "Steps: perform the work per the protocol, "
    "write result files into result/, write response.json with outcome + result array "
    "per the protocol's response.json schema, then exit. Do not touch DONE — daemon does that.",
    "",
    _ENVELOPE_RULE,
    "",
    _TURN_END_RULE,
  ])

  # the commands that must stand alone are named before the first one is run, not after a refusal
  if excluded:
    prompt_lines.extend([ "", _EXCLUDED_COMMANDS_RULE, *(f"- `{pattern}`" for pattern in excluded) ])

  # a rejected previous attempt left its reason behind — the re-spawn is told what was
  # wrong with it, since repeating the same prompt would only reproduce the same answer
  rejection = _read_rejection(jdir)
  if rejection is not None:
    prompt_lines.extend([ "", rejection ])

  # a job not allowed to commit in the repository carries the no-commit clause in its prompt
  if not cfg.get(JobConfigKey.CAN_COMMIT_IN_REPO, False):
    clause = (
      # waiver: filesystem path idiom, not a domain constant
      Path(__file__).parent.parent / "templates" / "expert-prompts" / "no-commit-clause.md"
    )
    if clause.exists():
      prompt_lines.extend([ "", clause.read_text(encoding = "utf-8").strip() ])

  # the prompt is one newline-joined text
  return "\n".join(prompt_lines)


def _count_prompt_units(text: str) -> int:
  """
  Measure a text in the unit Claude Code limits its standard input by.

  Args:
    text: The text to measure.

  Returns:
    The number of UTF-16 code units the text takes.
  """
  # waiver: codec names and the two bytes of a UTF-16 code unit are fixed by the encoding, not domain constants
  return len(text.encode("utf-16-le", "surrogatepass")) // 2


def _describe_prompt_size(prompt: str, jdir: Path, *, links: list[_InputLink], work_root: Path) -> str:
  """
  Describe how long a job's first message is and which embedded file takes the most of it.

  Notes:
    - Reads the job's request and every embedded input from disk.

  Args:
    prompt: The composed first message.
    jdir: Path to the job directory.
    links: The job's links to its input.
    work_root: The expert's working directory the declared inputs are named relative to.

  Returns:
    The message's size and the largest embedded file with its size, as text for a job's error.
  """
  # every text the message carries, under the path its block names it by; the request is always one of them
  sizes = { str(JobFile.REQUEST): _count_prompt_units(_read_request_text(jdir)[0] or "") }
  for link in links:
    if link.embed:
      sizes[_to_block_path(jdir, link.path)] = _count_prompt_units(_read_embedded(work_root / link.path)[0] or "")

  # the largest one is what the operator has to cut
  largest = max(sizes, key = lambda path: sizes[path])
  return _PROMPT_SIZE_ACCOUNT.format(size = _count_prompt_units(prompt), path = largest, path_size = sizes[largest])


def _validate_prompt_size(prompt: str, account: str) -> None:
  """
  Refuse a job's first message that is too long for claude's standard input.

  Args:
    prompt: The composed first message.
    account: The description of the message's size the refusal carries.

  Raises:
    _OversizePromptError: If the message is over the limit; the error names the limit and carries the account.
  """

  # Domain(runtime.job-execution):
  # # A first message too long to deliver
  # A job's first message can be too long in two ways. Claude Code refuses one longer than about ten million
  # characters, and the runtime measures the message when it claims the job, so no expert is started for it. A
  # shorter message can still exceed what the expert's model takes, and then the session ends with that refusal.
  # Either way the job fails at once and is not retried, since the same input would make the same message. The
  # failure is recorded as an incident. It names the reason, the size of the message and the largest file embedded
  # in it with that file's size, which shows where to cut.

  # guard: a session would refuse a message over the limit on every attempt
  if _count_prompt_units(prompt) > _MAX_PROMPT_UNITS:
    raise _OversizePromptError(_OVERSIZE_PROMPT_FAULT.format(limit = _MAX_PROMPT_UNITS, account = account))


def _refresh_sandbox_file(repo: Path) -> None:
  """
  Bring an existing sandbox settings file current with the repository's declared sandbox settings.

  Notes:
    - An absent file is never created here: that is install's step, and a checkout without one
      spawns unconfined on purpose.

  Args:
    repo: Repository root whose sandbox file and settings are read.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
    OSError: If the sandbox file cannot be rewritten.
  """
  # guard: no sandbox file — nothing carries the declaration to a spawn, and the pump does not start one
  if not (repo / RuntimeFile.SANDBOX_SETTINGS).is_file():
    return

  # the declaration reaches the spawn through this file alone; a pass that changes nothing leaves it untouched
  sandbox_scope.sync(repo)


def filter_tcc_protected(entries: list[object]) -> list[str]:
  """
  Select the directory entries a background spawn cannot load without a TCC consent prompt.

  Guarantees:
    - The returned entries keep the order of the input and are spelled exactly as written,
      never expanded or normalised, so a caller can match them back to the input by equality.

  Args:
    entries: Values of a `permissions.additionalDirectories` list, as written.

  Returns:
    The string entries that, with `~` and environment variables expanded, name a TCC-gated
    location or lie under one, in their input order and spelled as written.
  """

  # Contract:
  # The returned entries keep the order of the input and are spelled exactly as written,
  # never expanded or normalised, so a caller can match them back to the input by equality.

  # the roots are compared in expanded form so a tilde entry and its absolute twin match alike
  roots = [ os.path.normpath(os.path.expanduser(root)) for root in _TCC_PROTECTED_ROOTS ]
  flagged: list[str] = []
  for entry in entries:
    # guard: only a non-empty string names a directory
    if not isinstance(entry, str) or not entry:
      continue

    # an entry is gated when it is a gated root itself or sits anywhere below one
    expanded = os.path.normpath(os.path.expandvars(os.path.expanduser(entry)))
    if any(expanded == root or expanded.startswith(root + os.sep) for root in roots):
      flagged.append(entry)
  return flagged


# waiver: `object` is the honest type — the value comes from a settings or JSON document as written and is
# narrowed with isinstance inside
def get_additional_dirs(doc: object) -> list[object]:
  """
  Read the `permissions.additionalDirectories` list out of a parsed Claude settings document.

  Args:
    doc: The parsed settings document.

  Returns:
    The list as written, or an empty list when the document or either key is missing or malformed.
  """
  permissions = doc.get(ClaudeSettingsKey.PERMISSIONS) if isinstance(doc, dict) else None
  dirs = permissions.get(ClaudeSettingsKey.ADDITIONAL_DIRECTORIES) if isinstance(permissions, dict) else None
  return dirs if isinstance(dirs, list) else []


def _sanitize_local_settings(repo: Path) -> list[str]:
  """
  Strip TCC-gated directories from the checkout's local Claude settings before a spawn loads them.

  Notes:
    - Rewrites the operator's gitignored `.claude/settings.local.json` in place when something is stripped.
    - Writes one line to stderr when a file is skipped as unreadable or unparsable, and one line when
      entries are stripped.

  Args:
    repo: Repository root whose `.claude/settings.local.json` is read and, when needed, rewritten.

  Returns:
    The removed entries as written; empty when the file is absent, unreadable, not valid JSON,
    or carries nothing to strip — in those cases the file is left byte-identical.

  Raises:
    OSError: If the rewritten file cannot be written.
  """
  path = repo / ClaudeSettingsFile.LOCAL

  # guard: no local overlay — a spawn loads nothing from it
  if not path.is_file():
    return []

  # guard: a file that cannot be read or parsed is left alone — nothing can be stripped from it safely
  try:
    doc = json.loads(path.read_text(encoding = "utf-8"))
  except (OSError, json.JSONDecodeError) as error:
    sys.stderr.write(f"local settings not sanitized: {path} cannot be read as JSON ({error})\n")
    _report_side_failure(repo, _LOCAL_SETTINGS_CAUSE, f"{path}: {error}")
    return []
  _close_side_failure(repo, _LOCAL_SETTINGS_CAUSE)

  # the gated entries are selected from the list as written so they can be matched back exactly
  dirs = get_additional_dirs(doc)
  removed = filter_tcc_protected(dirs)

  # guard: nothing gated in the list — the file stays byte-identical
  if not removed:
    return []

  # the list is rewritten in place; every other key of the document survives untouched
  doc[ClaudeSettingsKey.PERMISSIONS][ClaudeSettingsKey.ADDITIONAL_DIRECTORIES] = [
    entry for entry in dirs if entry not in removed
  ]
  path.write_text(json.dumps(doc, indent = 2) + "\n", encoding = "utf-8")
  sys.stderr.write(f"local settings: stripped TCC-gated additionalDirectories {removed} from {path}\n")
  return removed


def _lock_plugin_autoupdate(repo: Path) -> None:
  """
  Turn Claude Code's plugin auto-update off in the daemon checkout's local settings before a spawn loads them.

  Notes:
    - Rewrites the operator's gitignored `.claude/settings.local.json` in place, in the daemon checkout only.
    - Writes one line to stderr when keys are written, and one line when the tracked project settings force plugin
      updates back on.

  Args:
    repo: Repository root whose local settings carry the lock.

  Raises:
    ValueError: If a Claude settings file is not valid JSON or holds a non-object where the lock goes; nothing is
      written then.
    OSError: If a settings file cannot be read or the local file cannot be written.
  """
  # the lock writes only in the checkout the daemon runs in on this host
  report = autoupdate_lock.AutoUpdateLock(repo = repo).apply()

  # what was written, and what only the operator can remove, is reported beside the pump's other notices
  if changed := report[autoupdate_lock.LockReportKey.CHANGED]:
    sys.stderr.write(f"local settings: locked plugin auto-update {changed} in {repo / ClaudeSettingsFile.LOCAL}\n")
  if unfixable := report[autoupdate_lock.LockReportKey.UNFIXABLE]:
    sys.stderr.write(f"local settings: the tracked {ClaudeSettingsFile.PROJECT} sets {unfixable}, which forces "
                     f"plugin auto-update back on; only the operator can remove it\n")


def resolve_user_instructions_file(env: Mapping[str, str]) -> Path:
  """
  Locate the operator's user-scope instructions file a `claude` session would load.

  Guarantees:
    - The path is spelled literally and never resolved through symlinks, because Claude Code matches an exclusion
      against the literal path and records the loaded file under it.

  Args:
    env: Environment mapping the session inherits; read for Claude Code's config-directory override.

  Returns:
    The absolute path of `CLAUDE.md` in the user's Claude config directory, whether or not the file exists.
  """

  # Contract:
  # The returned path MUST be spelled literally and never resolved through symlinks: Claude Code
  # matches a `claudeMdExcludes` entry against the literal path and records the loaded file under
  # it, so a resolved path would neither exclude the file nor recognise it as loaded.

  # Claude Code's own config-directory override wins over the home directory's `.claude/`
  override = env.get(_CLAUDE_CONFIG_DIR_ENV)
  return (Path(override) if override else Path.home() / _USER_CONFIG_DIR) / _USER_INSTRUCTIONS_NAME


# waiver: `object` is the honest type — the value comes from a settings or JSON document as written and is
# narrowed with isinstance inside
def normalize_plugins(value: object) -> list[str] | None:
  """
  Resolve an expert's `plugins` setting into the list of plugins its job keeps.

  Guarantees:
    - A list yields its non-empty string items in their first-seen order, without repeats; a list holding none
      yields an empty list.
    - Any value that is not a list yields None, the default set, so a malformed setting never narrows a job.

  Args:
    value: The `plugins` value from the job's `config.json`, as written.

  Returns:
    The plugin names, or None for every `lazycortex-*` plugin the project enables.
  """

  # Contract:
  # A list yields its non-empty string items in first-seen order without repeats, and an empty list
  # when it holds none. Any other value yields None, so a malformed setting never narrows a job.

  # guard: only a list names plugins; anything else falls back to the default set
  if not isinstance(value, list):
    return None

  # each valid name is kept once, in the order it was first written
  return list(dict.fromkeys(item for item in value if isinstance(item, str) and item))


def _read_enabled_plugins(repo: Path, env: Mapping[str, str], setting_sources: list[str]) -> dict[str, bool]:
  """
  Read which plugins the settings scopes a spawn loads switch on or off.

  Args:
    repo: Repository root whose project and local settings files are read.
    env: Environment mapping the spawn inherits; read for Claude Code's config-directory override.
    setting_sources: The resolved setting scopes the spawn loads.

  Returns:
    Every `<plugin>@<marketplace>` key a loaded scope names, mapped to whether the narrowest scope naming it
    switches it on.

  Raises:
    OSError: If a settings file exists but cannot be read.
    ValueError: If a settings file is not valid JSON.
  """

  # the scopes apply from the widest to the narrowest, so a later file overrides an earlier one
  files = {
    USER_SETTING_SOURCE: resolve_user_instructions_file(env).parent / Path(ClaudeSettingsFile.USER).name,
    _PROJECT_SETTING_SOURCE: repo / ClaudeSettingsFile.PROJECT,
    _LOCAL_SETTING_SOURCE: repo / ClaudeSettingsFile.LOCAL,
  }
  enabled: dict[str, bool] = {}
  for source, path in files.items():
    # guard: a scope the spawn does not load, or a file it does not have, switches nothing
    if source not in setting_sources or not path.is_file():
      continue

    # a narrower scope's switch overrides what a wider one said
    doc = json.loads(path.read_text(encoding = "utf-8"))
    plugins = doc.get(ClaudeSettingsKey.ENABLED_PLUGINS) if isinstance(doc, dict) else None
    if isinstance(plugins, dict):
      enabled.update({ key: bool(value) for key, value in plugins.items() if isinstance(key, str) })
  return enabled


def parse_agent_plugin(agent_ref: str) -> str | None:
  """
  Read the plugin an agent reference points into.

  Guarantees:
    - A `<plugin>:<name>` reference yields `<plugin>`; a bare reference, an empty one and a `user:<name>` reference
      yield None, since no plugin holds those agents.

  Args:
    agent_ref: The agent reference as the expert entry writes it.

  Returns:
    The plugin name, or None when the reference names no plugin.
  """

  # Contract:
  # A `<plugin>:<name>` reference yields `<plugin>`; a bare reference, an empty one and a
  # `user:<name>` reference yield None, because no plugin holds those agents.

  # the scope is what stands before the first colon
  scope, sep, _name = agent_ref.partition(":")

  # guard: a reference without a scope names a repo-local agent
  if not sep or not scope:
    return None

  # the user scope is the operator's own agents directory, not a plugin
  return None if scope == USER_SETTING_SOURCE else scope


def _filter_dropped_plugins(enabled: dict[str, bool], *, agent_ref: str, plugins: list[str] | None) -> list[str]:
  """
  Pick the switched-on plugins an expert's session leaves out.

  Args:
    enabled: Plugin keys mapped to whether the loaded settings switch them on.
    agent_ref: The scoped reference of the expert's agent.
    plugins: The expert's own plugin list, whose plugins are kept whoever publishes them, or None for the default
      set.

  Returns:
    The `<plugin>@<marketplace>` keys to switch off, in the order the settings name them.
  """

  # Domain(runtime.job-execution):
  # # A job loads only the plugins its expert works with
  # Every plugin a session loads adds its skills, its agents, its rules and its start-up hooks to the job's first
  # request, and that request is paid again on every turn of the job. A job therefore keeps only the project's
  # own plugin family by default: plugins from other publishers are written for the operator's live sessions and
  # reach a job only when its expert names them. An expert names the plugins its work needs; its job then keeps
  # those, whoever publishes them, the core plugin and its agent's plugin when that belongs to the family, together
  # with the plugins those depend on, and leaves out every other plugin, the rest of the family included. Which
  # plugins a kept plugin pulls in follows the rule that a kept plugin keeps its dependencies. The list of plugins
  # belongs to the expert alone: a job a routine dispatches gets the plugins of the expert it runs for. A plugin
  # the project does not switch on is never switched on for a job.

  # with a list, the listed plugins, the core plugin and a family agent's plugin are kept; an expert without a
  # list keeps the whole family
  listed = set(plugins or [])
  kept = None if plugins is None else { *listed, CORE_PLUGIN, parse_agent_plugin(agent_ref) }
  dropped: list[str] = []
  for key, is_on in enabled.items():
    name = key.split(_MARKETPLACE_SEP, 1)[0]

    # a plugin the settings already switch off needs no second switch, and one the expert names stays
    if not is_on or name in listed:
      continue

    # a plugin outside the family, or outside the expert's own list, is left out of the job
    if not name.startswith(_PLUGIN_FAMILY_PREFIX) or (kept is not None and name not in kept):
      dropped.append(key)
  return dropped


# waiver: `object` is the honest type — the value comes from a settings or JSON document as written and is
# narrowed with isinstance inside
def find_unavailable_plugins(repo: Path, env: Mapping[str, str], *, setting_sources: str | list[str] | None,
                             plugins: object) -> dict[str, PluginUnavailableKind]:
  """
  Name the plugins an expert lists that its job cannot load, with the reason for each.

  Guarantees:
    - The result maps each plugin the expert lists, in list order, to `NOT_ENABLED` when no loaded settings scope
      switches it on, or to `NOT_INSTALLED` when it is switched on but no locator stage finds it; an available
      plugin is left out.
    - A `plugins` value that is not a list yields an empty mapping.

  Args:
    repo: Repository root whose settings files are read and from which plugins are located.
    env: Environment mapping the spawn inherits; read for Claude Code's config-directory override.
    setting_sources: Per-expert setting scopes, or None for the hermetic `project,local` default.
    plugins: The expert's own plugin list as written; anything but a list names no plugin.

  Returns:
    The unavailable plugins in list order, each mapped to the reason its job cannot load it.

  Raises:
    OSError: If a loaded settings file exists but cannot be read.
    ValueError: If a loaded settings file is not valid JSON.
  """

  # Domain(runtime.job-execution):
  # # A plugin an expert names but its job cannot load is reported
  # An expert names the plugins its work needs, and its job keeps them. A named plugin that the project does not
  # switch on, or that is not installed where the daemon runs, cannot reach the job. The job still runs without
  # it, but this is never silent: the configuration check names each such plugin and why it is missing, and every
  # job of that expert records a warning naming the same plugins.

  # Contract:
  # The result maps each plugin the expert lists, in list order, to the reason its job cannot load it:
  # `NOT_ENABLED` when no loaded settings scope switches it on, `NOT_INSTALLED` when it is switched on
  # but no locator stage finds it; an available plugin is left out. A `plugins` value that is not a
  # list yields an empty mapping. A settings file that cannot be read raises `OSError`, and one that
  # is not valid JSON raises `ValueError`.

  # every plugin the expert names is checked, in the order it is named; without a list nothing is named
  enabled = _read_enabled_plugins(repo, env, normalize_setting_sources(setting_sources))
  switched_on = { key.split(_MARKETPLACE_SEP, 1)[0] for key, is_on in enabled.items() if is_on }
  unavailable: dict[str, PluginUnavailableKind] = {}
  for name in normalize_plugins(plugins) or []:
    # a plugin the loaded settings do not switch on never reaches the job
    if name not in switched_on:
      unavailable[name] = PluginUnavailableKind.NOT_ENABLED
      continue

    # a switched-on plugin no locator stage finds is not installed for this checkout
    try:
      plugin_root(name, repo)
    except PluginNotFoundError:
      unavailable[name] = PluginUnavailableKind.NOT_INSTALLED
  return unavailable


def _read_plugin_rule_globs(name: str, repo: Path) -> list[str]:
  """
  List the exclusion patterns that cover the rules a plugin installs into a project.

  Args:
    name: Plugin name, with or without its marketplace suffix.
    repo: Repository root the plugin is located from.

  Returns:
    One pattern per rule file the plugin ships, matching that file in any checkout's `.claude/rules/`; empty when
    the plugin cannot be located or ships no rules.
  """

  # guard: a plugin no stage can locate has no rule list to read, so its rules stay
  try:
    root, _stage = plugin_root(name, repo)
  except PluginNotFoundError:
    return []

  # guard: a plugin without a rules directory installs no rules
  try:
    entries = os.listdir(root / _PLUGIN_RULES_DIR)
  except OSError:
    return []

  # a worktree job loads the rules of its own checkout, so the pattern names the file under any root
  return [ f"{_RULES_GLOB_PREFIX}{entry}" for entry in sorted(entries) if entry.endswith(_RULE_SUFFIX) ]


def _read_plugin_dependencies(name: str, repo: Path) -> list[str]:
  """
  List the plugins a plugin's manifest declares as dependencies.

  Args:
    name: Plugin name, with or without its marketplace suffix.
    repo: Repository root the plugin is located from.

  Returns:
    The declared dependencies' names without any marketplace suffix, in manifest order; empty when the plugin
    cannot be located or declares none.

  Raises:
    OSError: If the located plugin's manifest is missing or cannot be read.
    ValueError: If the manifest is not valid JSON, not a JSON object, carries a `dependencies` value that is not
      a list, or lists an entry that names no plugin.
  """

  # guard: a plugin no stage locates is not installed, so it loads nothing and needs nothing
  try:
    root, _stage = plugin_root(name, repo)
  except PluginNotFoundError:
    return []

  # the manifest is read as written; a missing or unreadable file raises, so nothing is switched off blind
  manifest = root / _PLUGIN_MANIFEST
  try:
    doc = json.loads(manifest.read_text(encoding = "utf-8"))
  except json.JSONDecodeError as error:
    raise ValueError(f"{manifest} is not valid JSON: {error}") from error

  # guard: only a JSON object is a manifest
  if not isinstance(doc, dict):
    raise ValueError(f"{manifest} is not a JSON object")

  # guard: a manifest that declares no dependencies needs no other plugin
  entries = doc.get(_MANIFEST_DEPENDENCIES_KEY)
  if entries is None:
    return []

  # guard: dependencies are a list, or nothing can be said about them
  if not isinstance(entries, list):
    raise ValueError(f"{manifest}: `{_MANIFEST_DEPENDENCIES_KEY}` is not a list")

  # each entry is a name, a `name@marketplace` string, or an object carrying the name
  names: list[str] = []
  for entry in entries:
    dependency = entry.get(_DEPENDENCY_NAME_KEY) if isinstance(entry, dict) else entry

    # guard: an entry that names no plugin leaves the closure unknown
    if not isinstance(dependency, str) or not dependency:
      raise ValueError(f"{manifest}: dependency entry {entry!r} names no plugin")
    names.append(dependency.split(_MARKETPLACE_SEP, 1)[0])
  return names


def collect_plugin_closure(names: Iterable[str], repo: Path) -> set[str]:
  """
  Collect the given plugins together with every plugin they depend on.

  Guarantees:
    - The result holds every given name, with a `@marketplace` suffix stripped, and every plugin they depend on
      through any chain of dependencies; a dependency cycle ends.
    - A plugin no locator stage finds stays in the result and adds no dependencies.
    - A located plugin whose manifest is missing or unreadable raises `OSError`; one whose manifest is not valid
      JSON, not a JSON object, carries a `dependencies` value that is not a list, or lists an entry that names
      no plugin raises `ValueError`.

  Args:
    names: Plugin names, each with or without its marketplace suffix.
    repo: Repository root the plugins are located from.

  Returns:
    The names of the given plugins and of all their direct and indirect dependencies, without marketplace
    suffixes.

  Raises:
    OSError: If the manifest of a located plugin in the closure is missing or cannot be read.
    ValueError: If such a manifest is not a valid JSON object, carries a `dependencies` value that is not a list,
      or lists an entry that names no plugin.
  """

  # Contract:
  # The result holds every given name, with a `@marketplace` suffix stripped, and every plugin they
  # depend on through any chain of dependencies; a dependency cycle ends. A plugin no locator stage
  # finds stays in the result and adds no dependencies. A located plugin whose manifest is missing or
  # unreadable raises `OSError`; one whose manifest is not valid JSON, not a JSON object, carries a
  # `dependencies` value that is not a list, or lists an entry that names no plugin raises `ValueError`.

  # Domain(runtime.job-execution):
  # # A kept plugin keeps the plugins it depends on
  # A plugin a job keeps also keeps every plugin it depends on, along the whole chain of dependencies, because
  # Claude Code does not load a plugin when one of its dependencies is switched off: dropping a dependency would
  # silently lose the plugin that needs it. A plugin that is not installed adds no dependencies. A kept plugin
  # whose dependency list cannot be read stops the job rather than silently losing plugins.

  # every plugin is read once, so a dependency cycle ends
  pending = [ name.split(_MARKETPLACE_SEP, 1)[0] for name in names ]
  closure: set[str] = set()
  while pending:
    name = pending.pop()

    # a plugin already in the closure has had its dependencies queued, so it is skipped
    if name in closure:
      continue
    closure.add(name)
    pending.extend(_read_plugin_dependencies(name, repo))
  return closure


# waiver: `object` is the honest type — the value comes from a settings or JSON document as written and is
# narrowed with isinstance inside
def load_spawn_settings(repo: Path, env: Mapping[str, str], *, setting_sources: str | list[str] | None,
                        agent_ref: str, plugins: object) -> dict:
  """
  Compose the Claude Code settings document an expert spawn is started with.

  Guarantees:
    - When the repository's sandbox settings file exists, every key it carries is in the result unchanged, except
      `claudeMdExcludes`, `enabledPlugins` and `autoMemoryEnabled` when the runtime sets them, and
      `skillListingMaxDescChars`, which the runtime always sets; when the file is absent, the result carries no
      sandbox key and the spawn runs unconfined.
    - `enabledPlugins` switches off every plugin the loaded scopes switch on that the job leaves out: every plugin
      outside the `lazycortex-*` family that the expert does not list and, when the expert names its plugins, every
      family plugin besides those, each under its own key and under `<plugin>@inline`, the key a plugin loaded
      from a development directory carries. The key is set only when something is switched off.
    - A plugin the expert lists, whoever publishes it, and every plugin in the dependency closure of the listed
      plugins and of the kept `lazycortex-*` plugins is never switched off, under any key, and its rules are never
      excluded. The kept family plugins are the expert's listed family plugins, or without a list every
      switched-on family plugin, plus its agent's plugin when that is a family plugin, plus `lazycortex-core`.
    - `claudeMdExcludes` names the operator's user-scope `CLAUDE.md` by its absolute path unless the setting
      sources include `user`, and one pattern per rule file of each switched-off family plugin that can be
      located; a plugin no stage locates adds no pattern, so its installed rules stay. The key is set only when
      it names something.
    - `autoMemoryEnabled` is false unless the setting sources include `user`; with `user` the key is left as the
      file has it.
    - The result always carries `skillListingMaxDescChars` equal to 512, the cap on the length of one skill
      description in the job's skill listing, with or without a sandbox settings file and whatever the setting
      sources are; when the file already carries that key, the runtime's value wins and the file's own value
      never reaches the result.

  Args:
    repo: Repository root whose sandbox and project settings files are read.
    env: Environment mapping the spawn inherits; read for Claude Code's config-directory override.
    setting_sources: Per-expert setting scopes, or None for the hermetic `project,local` default.
    agent_ref: The scoped reference of the expert's agent.
    plugins: The expert's own plugin list as written, naming the plugins its job keeps, of any publisher; anything
      but a list means every `lazycortex-*` plugin the project enables.

  Returns:
    The settings document, ready to be written as JSON.

  Raises:
    OSError: If the sandbox settings file or a loaded settings file exists but cannot be read, or the manifest of
      an installed plugin in the kept plugins' dependency closure is missing or cannot be read.
    ValueError: If the sandbox settings file is not a JSON object, or a loaded settings file is not valid JSON, or
      such a manifest is not a valid JSON object, carries a `dependencies` value that is not a list, or lists an
      entry that names no plugin.
  """

  # Contract:
  # Every key of an existing sandbox settings file reaches the result unchanged, except
  # `claudeMdExcludes`, `enabledPlugins` and `autoMemoryEnabled` when the runtime sets them, and
  # `skillListingMaxDescChars`, which the runtime always sets; an absent file adds no sandbox key.
  # `enabledPlugins` is set only when a plugin is switched off: exactly the switched-on plugins
  # outside the `lazycortex-*` family that the expert does not list and, with an expert list, the
  # family plugins outside that list, each under its own key and under `<plugin>@inline`. A plugin
  # the expert lists, whoever publishes it, and every plugin in the dependency closure of the
  # listed plugins and of the kept `lazycortex-*` plugins is never switched off, under any key, and
  # its rules are never excluded; the kept family plugins are the expert's listed family plugins
  # (without a list, every switched-on family plugin), its agent's plugin when that is a family
  # plugin, and `lazycortex-core`. A plugin manifest that cannot be read raises `OSError` or
  # `ValueError`. `claudeMdExcludes` is set only when it names a file: the user-scope
  # `CLAUDE.md` unless the sources include `user`, and the rule files of every switched-off family
  # plugin that can be located; one that cannot adds nothing, so its installed rules stay.
  # `autoMemoryEnabled` is false unless the sources include `user`, and left as the file has it then.
  # The result always carries `skillListingMaxDescChars` equal to 512, the cap on the length of one
  # skill description in the job's skill listing, with or without a sandbox settings file and whatever
  # the setting sources are; when the file already carries that key, the runtime's value wins and the
  # file's own value never reaches the result.

  # Domain(runtime.job-execution):
  # # A job never sees the operator's personal instructions
  # The operator keeps rules for a live conversation in the personal instructions file: stop and wait for an
  # answer, ask before acting. A job has nobody to answer, so these rules would fight the expert's own contract,
  # and they would cost tokens on every request of every job. A job therefore starts without that file; which of
  # the project's own instructions it gets is decided by whether the project wrote instructions for its experts.
  # An expert that opts into the operator's user-level settings gets the personal instructions back with them.

  # the sandbox file carries the confinement as the operator declared it; without it the spawn runs unconfined
  settings: dict = {}
  sandbox_file = repo / RuntimeFile.SANDBOX_SETTINGS
  if sandbox_file.is_file():
    loaded = json.loads(sandbox_file.read_text(encoding = "utf-8"))

    # guard: a settings document is a JSON object; anything else cannot be extended
    if not isinstance(loaded, dict):
      raise ValueError(f"{sandbox_file} is not a JSON object")
    settings = loaded

  # the plugins the job leaves out are switched off, and the rules those of the family installed go with them
  sources = normalize_setting_sources(setting_sources)
  enabled = _read_enabled_plugins(repo, env, sources)
  listed = normalize_plugins(plugins)
  dropped = _filter_dropped_plugins(enabled, agent_ref = agent_ref, plugins = listed)

  # the plugins the job keeps hold on to every plugin they depend on, so none of those is switched off: the ones
  # the expert names whoever publishes them, and the kept family plugins
  kept = listed if listed is not None else [ key for key, is_on in enabled.items() if is_on ]
  closure = collect_plugin_closure(
    [
      *(listed or []),
      *(
        name for name in (*kept, CORE_PLUGIN, parse_agent_plugin(agent_ref))
        if name and name.startswith(_PLUGIN_FAMILY_PREFIX)
      ),
    ],
    repo,
  )
  dropped = [ key for key in dropped if key.split(_MARKETPLACE_SEP, 1)[0] not in closure ]

  # Domain(runtime.job-execution):
  # # A plugin left out of a job takes its rules with it
  # A plugin of the family installs rules into the project, and those rules point at its own skills and
  # agents. When a job leaves the plugin out, its rules would tell the expert to use tools the job no longer
  # has, and they would still cost tokens on every turn. The rules a left-out plugin installed are therefore
  # left out with it, while every other project rule stays. A plugin that cannot be found at all leaves its
  # rules in place, since nothing says which files are its own.

  # the user-scope instructions stay out unless the expert opted into the user scope
  excludes = [] if USER_SETTING_SOURCE in sources else [ str(resolve_user_instructions_file(env)) ]

  # each left-out family plugin adds the patterns of the rules it installed
  for key in dropped:
    if key.startswith(_PLUGIN_FAMILY_PREFIX):
      excludes.extend(_read_plugin_rule_globs(key, repo))

  # each key is written only when it names something, so a job that drops nothing keeps the file's own values
  if dropped:
    # a plugin the daemon hands over as a development directory loads under the `inline` marketplace, so each
    # left-out plugin is switched off under that key too
    inline = [ f"{key.split('@', 1)[0]}@{_INLINE_MARKETPLACE}" for key in dropped ]
    settings[ClaudeSettingsKey.ENABLED_PLUGINS] = dict.fromkeys([ *dropped, *inline ], False)
  if excludes:
    settings[ClaudeSettingsKey.CLAUDE_MD_EXCLUDES] = excludes

  # Domain(runtime.job-execution):
  # # A job keeps no memory of the operator's sessions
  # Claude Code keeps a memory file per project that the operator's sessions write and every later session of the
  # project reads. It holds what the operator decided in conversation, written for those conversations, and it
  # costs tokens on every turn. A job therefore runs with that memory switched off: it neither reads it nor writes
  # to it. Experts keep their own memory in the project's expert memory, which stays untouched. An expert that
  # opts into the operator's user-level settings gets the operator's memory back with them.

  # the operator's per-project memory stays out unless the expert opted into the user scope
  if USER_SETTING_SOURCE not in sources:
    settings[ClaudeSettingsKey.AUTO_MEMORY_ENABLED] = False

  # Domain(runtime.job-execution):
  # # The skill listing of a job is capped
  # Claude Code shows a job a listing of every skill of every plugin it loads, each with its description, and every
  # job pays for that listing in tokens. Every job is therefore launched with a cap of 512 characters on the length
  # of one skill description in that listing. The cap guards against the listing growing as descriptions grow; it
  # saves nothing today. Descriptions are never cut down to bare names, and a skill is still called by its name: a
  # shortened description does not change that. Only jobs carry the cap, the operator's interactive sessions are not
  # affected. The number is fixed by the operator and is not a setting, so it wins over a value the sandbox
  # settings file carries for the same limit.

  # every job is launched with the listing cap, whatever the sandbox file carried under the key
  settings[_SKILL_LISTING_CAP_KEY] = _SKILL_LISTING_CAP
  return settings


def build_work_dir_settings(settings: dict, work_dir: Path, *, repo: Path) -> dict:
  """
  Return the settings document a job needs in a working directory, leaving the given settings unchanged.

  A project with expert instructions keeps its operator instruction files out of the job.

  Guarantees:
    - When `<work_dir>/.claude/EXPERTS.md` is a file, the result's `claudeMdExcludes` holds every entry the given
      settings carried plus `CLAUDE.md`, `.claude/CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md` and `.claude/AGENTS.md`
      of `work_dir` and of `repo`, by absolute path, each once: a job in a worktree inside the checkout also loads
      the checkout's files.
    - Without that file the result equals the given settings.
    - The given settings are never changed.

  Args:
    settings: The spawn's settings document.
    work_dir: The directory the job runs in: the checkout, or the job's own worktree.
    repo: The checkout the job belongs to, whose operator instruction files a worktree job also loads.

  Returns:
    The settings document for this working directory.
  """

  # Contract:
  # With `<work_dir>/.claude/EXPERTS.md` present, `claudeMdExcludes` gains `CLAUDE.md`,
  # `.claude/CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md` and `.claude/AGENTS.md` of `work_dir` and of
  # `repo` by absolute path, each once, keeping every entry it had; without the file the result
  # equals the input. The input document is never changed.

  # Domain(runtime.job-execution):
  # # A project's expert instructions replace its operator instructions
  # A project may write instructions for its experts apart from the instructions it keeps for the operator's own
  # sessions, which talk to a person and would mislead a job that has nobody to answer. Where a project has
  # expert instructions, a job receives them with the runtime contract and leaves every operator instruction file
  # of the project out. A project without expert instructions keeps loading its operator instructions as before.

  # guard: a project without expert instructions keeps its operator instructions in the job
  if not (work_dir / ProjectInstructionFile.EXPERTS).is_file():
    return settings

  # every place the operator's project instructions load from, `AGENTS.md` included since Claude Code reads it
  # once the `CLAUDE.md` files are excluded, in the working directory and in the checkout above a worktree, since a
  # session also loads the instruction files of every directory above it
  excludes = list(settings.get(ClaudeSettingsKey.CLAUDE_MD_EXCLUDES) or [])
  for root in dict.fromkeys([ work_dir, repo ]):
    excludes.extend(str(root / rel) for rel in ProjectInstructionFile.OPERATOR)
  return { **settings, ClaudeSettingsKey.CLAUDE_MD_EXCLUDES: excludes }


def load_spawn_prompt(contract_path: Path, work_dir: Path) -> str | None:
  """
  Read the runtime contract and the project's expert instructions to build the system prompt a job gets.

  Guarantees:
    - When `<work_dir>/.claude/EXPERTS.md` is a file, the result is the contract text first and the instructions
      text after it, separated by a blank line.
    - When that file is not a file, the result is None and nothing is read.

  Args:
    contract_path: The expert runtime contract file.
    work_dir: The directory the job runs in: the checkout, or the job's own worktree.

  Returns:
    The contract text followed by the text of `<work_dir>/.claude/EXPERTS.md`, or None when that file is absent.

  Raises:
    OSError: If the contract or the instructions file cannot be read.
    UnicodeDecodeError: If the contract or the instructions file is not valid UTF-8.
  """

  # Contract:
  # When `<work_dir>/.claude/EXPERTS.md` is a file, the result is the contract text first and the
  # instructions text after it, separated by a blank line; otherwise the result is None and nothing
  # is read.

  # guard: a working directory without an expert instructions file has no prompt to build
  experts = work_dir / ProjectInstructionFile.EXPERTS
  if not experts.is_file():
    return None

  # the contract leads and the project's instructions follow it, the way Claude Code takes one appended prompt
  contract = contract_path.read_text(encoding = "utf-8").rstrip()
  return f"{contract}\n\n{experts.read_text(encoding = 'utf-8').strip()}\n"


def _write_spawn_prompt(jdir: Path, contract_path: Path, work_dir: Path) -> Path:
  """
  Write the system-prompt file of one spawn into the job's bundle when the project carries expert instructions.

  Notes:
    - Overwrites any copy an earlier spawn left, so a spawn never starts from a file the expert could have changed.

  Args:
    jdir: The claimed job's bundle directory.
    contract_path: The expert runtime contract file.
    work_dir: The directory the job runs in: the checkout, or the job's own worktree.

  Returns:
    The written file, or the contract file itself when the project carries no expert instructions.

  Raises:
    OSError: If a file cannot be read or written.
    UnicodeDecodeError: If the contract or the instructions file is not valid UTF-8.
  """

  # guard: without expert instructions the spawn appends the contract as it ships
  if (text := load_spawn_prompt(contract_path, work_dir)) is None:
    return contract_path

  # a fresh copy on every spawn: the expert can write into its own bundle between attempts
  path = jdir / JobArtifact.SPAWN_PROMPT
  path.write_text(text, encoding = "utf-8")
  return path


# waiver: `object` is the honest type — the value comes from a settings or JSON document as written and is
# narrowed with isinstance inside
def _load_checkout_spawn_settings(repo: Path, *, setting_sources: str | list[str] | None, agent_ref: str,
                                  plugins: object) -> dict:
  """
  Compose a job's spawn settings, charging any failure to the checkout rather than to the job.

  Args:
    repo: Repository root whose sandbox and project settings files are read.
    setting_sources: Per-expert setting scopes, or None for the hermetic `project,local` default.
    agent_ref: The scoped reference of the expert's agent.
    plugins: The expert's own plugin list as written; anything but a list means every `lazycortex-*` plugin the
      project enables.

  Returns:
    The settings document for the spawn.

  Raises:
    _PumpEnvironmentError: If the checkout's sandbox settings file or a loaded settings file cannot be read, the
      sandbox settings file is not a JSON object, a loaded settings file is not valid JSON, or the manifest of an
      installed plugin in the kept plugins' dependency closure is missing or cannot be read, is not a valid JSON
      object, carries a `dependencies` value that is not a list, or lists an entry that names no plugin.
  """

  # the settings files are the checkout's: a fault reading them would fail every job alike, so the job stays queued
  try:
    return load_spawn_settings(repo, os.environ, setting_sources = setting_sources, agent_ref = agent_ref,
                               plugins = plugins)
  except (OSError, ValueError) as error:
    raise _PumpEnvironmentError(f"spawn settings could not be composed: {error}") from error


# waiver: `object` is the honest type — the value comes from a settings or JSON document as written and is
# narrowed with isinstance inside
def _report_unavailable_plugins(repo: Path, expert_name: str, jdir: Path, *,
                                setting_sources: str | list[str] | None, plugins: object) -> None:
  """
  Warn on a job about every plugin its expert lists that the job cannot load.

  Notes:
    - Records a `job_error` incident of severity `warn` in the error ledger when any listed plugin is unavailable;
      a job whose listed plugins all reach it records nothing.

  Args:
    repo: Repository root whose settings files are read.
    expert_name: Name of the expert the job runs for.
    jdir: Path to the job directory the warning is charged to.
    setting_sources: Per-expert setting scopes, or None for the hermetic `project,local` default.
    plugins: The expert's own plugin list as written; anything but a list names no plugin.

  Raises:
    _PumpEnvironmentError: If a loaded settings file cannot be read or is not valid JSON.
  """

  # the settings files are the checkout's: a fault reading them would fail every job alike, so the job stays queued
  try:
    unavailable = find_unavailable_plugins(repo, os.environ, setting_sources = setting_sources, plugins = plugins)
  except (OSError, ValueError) as error:
    raise _PumpEnvironmentError(f"spawn settings could not be composed: {error}") from error

  # every listed plugin the job runs without is named on the job
  _record_unavailable_plugins(repo, expert_name, jdir, unavailable)


def _write_spawn_settings(jdir: Path, settings: dict) -> Path:
  """
  Write the settings document of one spawn into the job's bundle.

  Notes:
    - Overwrites any copy an earlier attempt left, so the spawn never starts from a file the expert could have
      changed.

  Args:
    jdir: The claimed job's bundle directory.
    settings: The composed settings document.

  Returns:
    The path of the written file.

  Raises:
    OSError: If the file cannot be written.
  """

  # a fresh copy on every spawn: the expert can write into its own bundle between attempts
  path = jdir / JobArtifact.SPAWN_SETTINGS
  path.write_text(json.dumps(settings, indent = 2) + "\n", encoding = "utf-8")
  return path


def normalize_mcp_config(mcp_config: str | list[str] | None, repo: Path) -> list[str]:
  """
  Resolve a per-expert MCP-config setting into absolute config-file paths.

  Accepts a single path string or a list of them; a relative entry is anchored
  at the repository root (the spawn's working directory). A falsy or empty
  setting yields an empty list — the hermetic default.

  Args:
    mcp_config: The `mcp_config` value from the job's `config.json`, or None.
    repo: Repository root that relative config paths resolve against.

  Returns:
    Absolute MCP-config paths in declaration order, or an empty list.
  """
  # guard: no per-expert MCP config declared — hermetic spawn, zero servers
  if not mcp_config:
    return []
  paths = [ mcp_config ] if isinstance(mcp_config, str) else list(mcp_config)
  out: list[str] = []
  for entry in paths:
    # guard: skip non-string / empty entries defensively
    if not isinstance(entry, str) or not entry:
      continue
    entry_path = Path(entry)
    out.append(str(entry_path if entry_path.is_absolute() else (Path(repo) / entry_path)))
  return out


# waiver: `object` is the honest type — the value comes from a settings or JSON document as written and is
# narrowed with isinstance inside
def is_expert_priority(value: object) -> TypeGuard[int]:
  """
  Report whether a settings value is a usable expert queue priority.

  Args:
    value: The `priority` value of an expert entry.

  Returns:
    True for an integer other than a boolean; False otherwise.
  """

  # a boolean is an `int` subclass, so it is refused before the integer test
  return not isinstance(value, bool) and isinstance(value, int)


def normalize_setting_sources(setting_sources: str | list[str] | None) -> list[str]:
  """
  Resolve a per-expert `setting_sources` setting into valid `--setting-sources` scopes.

  Turns an expert's declared setting-source scopes into the value passed on the spawn's
  command line, falling back to the hermetic `project`, `local` default so the flag is
  always emitted and every expert is hermetic out of the box.

  Args:
    setting_sources: The `setting_sources` value from the job's `config.json`
      (a scope string, a list of them, or None).

  Returns:
    The resolved scope names in declaration order, never empty.
  """
  # guard: no per-expert scopes declared — hermetic default (drop user scope)
  if not setting_sources:
    return list(_DEFAULT_SETTING_SOURCES)
  raw = setting_sources.split(",") if isinstance(setting_sources, str) else list(setting_sources)
  out: list[str] = []
  for entry in raw:
    # guard: skip non-string / empty entries defensively
    if not isinstance(entry, str) or not entry.strip():
      continue
    scope = entry.strip().lower()

    # keep only recognized, de-duplicated scopes
    if scope in VALID_SETTING_SOURCES and scope not in out:
      out.append(scope)

  # guard: nothing valid survived filtering — fall back to the hermetic default
  if not out:
    return list(_DEFAULT_SETTING_SOURCES)
  return out


def _resolve_spawn_target(repo: Path, expert_name: str, cfg: dict) -> tuple[str | None, dict | None]:
  """
  Resolve the model and the provider block a job runs on at the moment it is claimed.

  The expert's current settings entry decides both, a provider or a model set on the routine that queued the job
  going before the expert's own; an expert with no entry keeps what was recorded when its job was dispatched.

  Args:
    repo: Repository root whose settings are read.
    expert_name: Name of the expert that owns the job.
    cfg: The job's parsed `config.json`, the dispatch-time record.

  Returns:
    The model tier or None, and the resolved provider block or None for the Claude subscription.

  Raises:
    ProviderConfigError: When the entry names a provider that is not declared or invalid, or pins a model that
      is not a tier alias for it, or when the provider's account is unusable, the provider recorded for an unlisted
      expert included.
    ValueError: When the provider the settings name for a listed expert has an account and the settings file of
      the machine cannot be read or its accounts section is not an object.
  """

  # Domain(runtime.providers):
  # # A queued job goes to the provider set at run time
  # A job waits in the queue for as long as the work before it takes, and the operator may switch an expert to
  # another provider, or back to the subscription, in that time. The provider and the model a job runs on are
  # therefore those the settings name for its expert when the job is claimed, never the ones recorded when it
  # was queued; otherwise a job would keep going to a provider the operator has already moved away from. A provider
  # or a model set on the routine that queued the job goes before the expert's own.
  # The record made at dispatch stays the answer only for an expert the settings no longer list. When the
  # settings do name the expert but the provider they choose is undeclared or no longer valid, or the pinned
  # model is not a tier the provider serves, the job is closed as failed for good. It is never sent to the
  # subscription or to another provider instead, because that would spend on a route nobody chose for it. The
  # same goes for a provider whose account is undeclared, invalid, or limited without a price for each model: its
  # jobs would spend uncounted and past the limit.

  entry = load_section(repo / SettingsFile.REL, SettingsKey.EXPERTS).get(expert_name)

  # guard: an expert missing from settings runs on what its job config recorded at dispatch
  if not isinstance(entry, dict):
    recorded = cfg.get(JobConfigKey.PROVIDER)
    if isinstance(recorded, dict):
      # the gate judged only declared providers, so for one that is gone an unreadable accounts file fails this job
      # alone instead of stopping the queue behind it
      try:
        resolve_account(recorded)
      except ValueError as error:
        raise ProviderConfigError(str(error)) from error
    return cfg.get(JobConfigKey.MODEL), recorded

  # the routine that queued the job speaks first, then the entry's own pin, then the tier of its agent, the same
  # order dispatch applies
  entry = bind_routine(
    load_section(repo / SettingsFile.REL, SettingsKey.ROUTINES), entry, cfg.get(JobConfigKey.DISPATCHED_BY))
  model = entry.get(JobConfigKey.MODEL) or resolve_agent_model(repo, entry.get(JobConfigKey.AGENT))
  provider = resolve_expert_provider(repo, entry)

  # an account that cannot be used would let the job spend uncounted and past its limit, so it is refused here
  if provider is not None:
    resolve_account(provider)
  return model, provider


def build_expert_argv(repo: Path, env: dict[str, str], *, contract_path: Path,
                      model: str | None, mcp_config: str | list[str] | None,
                      agent_ref: str | None, settings: str,
                      setting_sources: str | list[str] | None = None,
                      max_budget_usd: float | None = None) -> list[str]:
  """
  Assemble the `claude -p` command line for an expert spawn.

  The spawn always runs `--strict-mcp-config`, so ambient operator MCP servers
  (`~/.claude.json`, project `.mcp.json`) are never inherited — a headless
  daemon spawn has no TTY and would otherwise block on an interactive-auth
  server's initialization until the job times out. MCP servers come only from
  the per-expert `mcp_config` allow-list, if any.

  The spawn also always passes `--setting-sources`, defaulting to `project,local`
  so operator user-scope settings — where interactive plugins and their hooks
  live — never load in a headless spawn; an expert opts back into `user` scope
  explicitly. The pump and the launchability preflight share this builder so the
  probed command line matches the real one.

  The session's first message is not on the command line: whoever starts the command gives it on standard
  input, so its length is not bound by the system's limit on arguments.

  A given spend limit is passed to Claude Code, which stops the session itself once its estimated
  cost passes the number.

  Guarantees:
    - The assembled command line always includes `--strict-mcp-config`, so no ambient operator
      MCP server is ever inherited; MCP servers come only from the per-expert `mcp_config`
      allow-list.
    - The assembled command line always includes `--setting-sources`, defaulting to
      `project,local` when the expert declares none, so operator user-scope settings never load
      unless the expert explicitly opts into `user` scope.
    - The assembled command line always includes exactly one `--settings`, carrying the given settings.
    - The assembled command line includes `--max-budget-usd <n>` before `--agent` exactly when
      `max_budget_usd` is not None, with `n` in `%g` form (for example `27` or `12.5`); when it
      is None the flag never appears.
    - The assembled command line never carries the session's first message; the caller must give that message to
      the process on standard input.

  Args:
    repo: Repository root the spawn runs inside.
    env: Environment mapping the spawn inherits; read for `LAZYCORTEX_PLUGIN_DIRS`.
    contract_path: Path to the expert-runtime contract appended as a system prompt.
    model: Model tier pin, or None to inherit the CLI default.
    mcp_config: Per-expert MCP-config path(s), or None for a hermetic spawn.
    agent_ref: Scoped agent reference the spawn resolves, or None for a session of the default assistant, which
      carries no `--agent`.
    settings: The spawn's settings, as a file path or an inline JSON document, passed with `--settings`.
    setting_sources: Per-expert setting scopes, or None for the hermetic `project,local` default.
    max_budget_usd: Per-session spend limit in dollars, or None for a session without a limit.

  Returns:
    The full argv list ready for `subprocess.run`.
  """

  # Contract:
  # The assembled command line MUST always include `--strict-mcp-config`; no ambient operator
  # MCP server (from `~/.claude.json` or a project `.mcp.json`) is ever inherited. MCP servers
  # reach the spawn only through the per-expert `mcp_config` allow-list.

  # Contract:
  # The assembled command line MUST always include `--setting-sources`, defaulting to
  # `project,local` when the expert declares none. Operator user-scope settings NEVER load in
  # the spawn unless the expert explicitly opts into `user` scope.

  # Contract:
  # The assembled command line MUST include exactly one `--settings`, carrying the given settings:
  # Claude Code honours only the last `--settings` it is given, so a second one would drop the first.

  # Contract:
  # When `max_budget_usd` is not None, the assembled command line MUST include
  # `--max-budget-usd <n>`, with `n` in `%g` form (`27`, `12.5`), placed before `--agent`.
  # When it is None, the flag MUST NOT appear.

  # Contract:
  # The assembled command line NEVER carries the session's first message; the caller MUST give that message to
  # the process on standard input. A message can outgrow the system's limit on arguments.

  # `--permission-mode dontAsk` (not `bypassPermissions`): auto-deny any tool
  # call outside the sandbox — bypassPermissions skips even deny rules and lets a
  # misguided agent burn minutes on `find /Users/...`; dontAsk fails immediately.
  argv = [ "claude", "-p", "--permission-mode", "dontAsk",
           "--output-format", "stream-json", "--verbose",
           "--append-system-prompt-file", str(contract_path),
           "--strict-mcp-config",
           "--setting-sources", ",".join(normalize_setting_sources(setting_sources)) ]
  for cfg_path in normalize_mcp_config(mcp_config, repo):
    argv.extend([ "--mcp-config", cfg_path ])

  # propagate plugin-dir flags so the spawn sees the same plugin tree as the
  # daemon; without them `claude -p` falls back to its cache and chases sibling
  # skills via slow `find` on Dropbox checkouts. Set by runtime_daemon.
  # waiver: environment-variable name, not a domain key
  for plugin_dir in (env.get("LAZYCORTEX_PLUGIN_DIRS") or "").split(os.pathsep):
    # a cached root is the install Claude Code already loads — passing it again would load
    # the plugin twice; only dev source trees need the flag
    if plugin_dir and not is_cache_root(Path(plugin_dir)):
      argv.extend([ "--plugin-dir", plugin_dir ])
  argv.extend([ "--settings", settings ])
  if model:
    argv.extend([ "--model", model ])

  # the session spend limit: Claude Code stops the session itself once its estimated cost passes the number
  if max_budget_usd is not None:
    argv.extend([ "--max-budget-usd", f"{max_budget_usd:g}" ])

  # `--agent` resolves by NAME (scoped `<plugin>:<name>`), never by file path — a
  # path or de-scoped name silently falls back to the body-less default assistant.
  # a session that stands for no expert (a sandbox probe) runs the default assistant
  if agent_ref is not None:
    argv.extend([ "--agent", agent_ref ])
  return argv


def _process_one(repo: Path, expert_name: str, jdir: Path) -> None:
  """
  Run one Claude spawn for a single READY job.

  A stream-idle stall retries the spawn in-process, starting a fresh session for each
  attempt, up to the configured stall-retry limit (`daemon.stream_max_retries`, default 3)
  before the job is left in a READY+ERROR state for the next pump tick to retry. Any other
  transient failure — a non-zero exit — still gets exactly one attempt per pump tick before
  the same READY+ERROR outcome. A clean exit that leaves no usable response.json (missing, or
  lacking an `outcome`) first has the response recovered from the final assistant text of the
  transcript when possible; otherwise the rejection reason is recorded and the job is re-queued
  (READY without DONE) for a corrective re-spawn, and once the envelope retry limit is spent the
  job is closed as a logical error, never as a transient one. A successful run that leaves
  the working tree dirty raises `_ExpertDirtyTreeError` so the pump halts the queue.

  A job run on the shared checkout (no isolated worktree) whose config bars committing in the repository is held
  to that bar whatever the run's exit, a non-zero exit or a stall included. A barred job that committed is failed
  as a logical error and the daemon halts naming it. A check that could not be made halts the daemon the same
  way without changing how the job itself is classified. A job once found committing is failed without running
  again. Once a job on the shared checkout is claimed, the barred orphans of its identity whose spawn still runs
  are recorded against it, so their commits are told apart from the job's own.

  The provider and the model are those the settings name when the job is claimed, the routine that queued the job
  going before the expert's entry; a job whose expert has no entry runs on the provider and model its config
  recorded at dispatch. A provider that no longer resolves, an unusable account of the provider, or a pinned model
  that is not a tier of it, closes the job as a logical error before anything is spawned.

  When the job runs on a provider, the spawn's environment is remapped to that
  provider's endpoint — tier aliases, `ANTHROPIC_BASE_URL`, and `ANTHROPIC_AUTH_TOKEN` are
  overridden, and `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, the variable named by
  `daemon.token_env`, and the daemon's own token digest marker are all stripped from the spawn
  environment so neither the operator's own Anthropic credentials nor the daemon's own token
  source ever reaches it. A token that cannot be found in the environment or in
  `~/.claude/.env` fails the job before the Claude subprocess is spawned.

  The spawn carries the session spend limit configured for the job's expert, provider and model, if any. A
  malformed `models` settings block, whether the block itself, a provider entry or a tier, is the checkout's fault:
  it is raised as an environment error before anything of the job is read, and the job stays queued and unclaimed.
  Only the expert's own malformed `max_budget_usd` closes the job as a logical error before the claim is written,
  and nothing is spawned.

  A session runs under the time limit of its expert: the expert entry's own `timeout_sec`, else the pump routine's,
  else 300 seconds. One deadline counts from the moment the job is taken, so the work before the spawn counts
  against it, and it spans every stall re-spawn. A session still running at it is killed and its transcript is
  kept. A stall that ends at or past the deadline gets no re-spawn and counts as reaching the time limit, and so
  does a job whose work before the spawn used up the whole limit, which is not spawned. A session stopped at the
  time limit whose `response.json` already carries an outcome other than an error is a clean finish: the job is
  closed as an ordinary finished run (done), with no transient error and no time-limit retry. A session whose turn
  ends while its answer is already finished is ended at once, together with everything it started, background
  tasks included, and counts as a clean finish too. Any other job stopped at the time limit is left queued with a
  transient error while `daemon.time_limit_max_retries` (one when absent) lasts, then closed as a logical error. A
  malformed expert `timeout_sec` closes the job as a logical error before the claim is written, and nothing is
  spawned.

  A job whose expert has no agent yet is not run: it stays queued and unclaimed. A job that waited so, or whose
  recorded agent is gone, runs on the settings its expert has now, with what its own dispatch decided kept.

  A job's input reaches the expert as the links its request lists: a path line, or a block of the file's text when
  the link is marked to be embedded. A request with no list of links, as in a bundle queued in the old form, closes
  the job as a logical error. A declared input that is missing fails the job unless it is optional, or a context
  input a commit removed: either is left out. A job whose required source input a commit removed is cancelled at
  claim, with no error and no new incident, and an incident an earlier attempt left is closed as cancelled, while
  any other input fault closes it as a logical error. A job carrying a computed input has its command run at claim,
  after the input check and before the spawn, in the working directory and under the job's time limit. A command that
  cannot be resolved or started, runs past the time limit, exits non-zero, or prints nothing closes the job as a
  logical error before the claim is written, and nothing is spawned.

  A job whose first message is longer than Claude Code takes on standard input closes as a logical error before the
  claim is written, without a retry, and nothing is spawned. A job whose session ends because the model refuses its
  prompt as too long closes as a logical error too, without a retry and whatever the exit code, and the session's
  transcript is kept. Either error names the size of the first message and the largest file embedded in it.

  A session stopped at its spend limit is retried while `daemon.budget_max_retries` (none when absent) lasts, then
  closed as a logical error. Neither kind of stop spends the transient-error budget, and the runtime is never
  halted for a spend-limit stop.

  A transient-error `response.json` an earlier attempt left is moved aside as `response.transient-<n>.json` before
  the claim is written, so the new claim starts without a response. When a `workspace: branch` job's session is
  killed at the time limit, finishes with every spawn stalled, is stopped at its spend limit or is refused over its
  prompt's length, the uncommitted work of its worktree is kept as a `worktree-leftover-<n>.patch` in the bundle
  before the worktree is removed. A session stopped at the time limit with a finished answer is a clean finish
  instead: no leftover patch is written, and its tree is judged like that of any finished run. On a retry of an
  isolated job, a commit the job's earlier attempt made on its branch counts as the branch having moved.

  Notes:
    - Counts what each session spent against the account of its API provider.
    - Holds the job's provider after a refusal or an outage, and ends that hold after a run that exited cleanly.
    - Each run rewrites the checkout's `.claude/settings.local.json` in place, before the expert is spawned,
      when that file carries a TCC-gated `permissions.additionalDirectories` entry.
    - Stops every running process of the job right after the checkout settings are prepared and before the job
      config is read, so a job closed for a broken config has its leftover session stopped too; may block for up
      to two kill grace windows per such process.
    - The spawn environment names the job directory in `LAZYCORTEX_JOB_DIR`, which every process the job starts
      inherits.
    - Moves a transient-error `response.json` aside inside the bundle and writes any worktree-leftover patch there;
      neither is ever written over an existing file.
    - Counts each spend-limit or time-limit stop in a counter file of its own inside the bundle.
    - Closes the job's open incident at once, as resolved by a retry, when a clean run's response reports success
      and the incident was last recorded as transient.
    - Writes the job's `spawn.settings.json` into the bundle before every spawn, the first and each stall
      re-spawn, replacing any copy an earlier spawn left; the settings file excludes the operator instruction
      files of the working directory when it carries `.claude/EXPERTS.md`.
    - Writes the job's `spawn.prompt.md` into the bundle before every spawn, the first and each stall re-spawn,
      when the working directory carries `.claude/EXPERTS.md`: the runtime contract followed by those
      instructions, replacing any copy an earlier spawn left.
    - Writes the output of each computed input into the bundle's `source/` or `context/` at claim, replacing any
      copy an earlier attempt left.
    - Rewrites the job's `config.json` when the job takes its expert's current settings, and records or closes the
      incident of a held job.
    - After a successful run of a scheduled routine's job, closes the incidents an earlier run of that routine
      reported and this one did not.

  Args:
    repo: Repository root the spawn runs inside.
    expert_name: Name of the expert that owns this job.
    jdir: Path to the job directory being processed.

  Raises:
    JobHeldError: When the expert has no agent to run on yet; the job is left queued and unclaimed.
    _ProviderHeldError: When the provider refused the run's requests or an outage failed it; the job is back in the
      queue.
    _ExpertDirtyTreeError: When the expert exited cleanly but left uncommitted changes.
    _ExpertForbiddenCommitError: When a job barred from committing in the repository committed on the shared
      checkout; the job has been closed as a logical error and the daemon-wide halt has been raised.
    _PumpEnvironmentError: When the daemon stream settings are not numbers, the checkout's settings files,
      including `.claude/settings.local.json`, cannot be prepared, or the `models` settings block is malformed (all
      three before anything of the job is read), when the checkout's sandbox settings file cannot be read or is not
      a JSON object (before the claim writes anything into the bundle), or when the expert binary is missing from
      PATH at spawn time, in which case the claim is undone; in all five the job is left queued, unclaimed. Also
      when git cannot be run
      to record the claim's head commit, in which case the claim is undone (the PID marker is removed, attempts are
      not incremented) and the job is left queued. Also when the work-tree check after a finished run could not be
      made, in which case the job keeps its own finished response, which is left as it is.
    OSError: When the expert process cannot be started although the binary is on PATH; it is the job's own failure.
      Also when an isolated job's bundle cannot hold the branch-origin record written right after its worktree is
      created, or holds a record that cannot be read; in both cases the worktree is removed before the error
      propagates. Also when the bundle cannot hold the record of the base merge, in which case the merge is taken
      back off the branch, or the error says it could not be, and the worktree is removed; and when git cannot be
      run during the base merge, in which case the worktree is removed too. Also when the job tree cannot be read
      while the claim records the orphans it overlaps. Also when the bundle cannot hold the job's
      `spawn.settings.json`, written before the first spawn and before every stall re-spawn. Also when the
      runtime contract or the working directory's `.claude/EXPERTS.md` cannot be read, or the bundle cannot hold
      the job's `spawn.prompt.md`, at the same points.
    UnicodeDecodeError: When the runtime contract or the working directory's `.claude/EXPERTS.md` is not valid
      UTF-8, before the first spawn or a stall re-spawn.
  """
  # the session's time limit counts from the moment the job is taken, so the work before the spawn counts against it
  taken_at = time.monotonic()

  # the idle-watchdog settings are read per job, a cheap single-file read that keeps each spawn on the live config
  daemon = load_section(repo / SettingsFile.REL, SettingsKey.DAEMON)
  try:
    idle_timeout_sec = int(daemon.get(DaemonKey.STREAM_IDLE_TIMEOUT_SEC, _STREAM_IDLE_TIMEOUT_DEFAULT))
    max_stall_retries = max(0, int(daemon.get(DaemonKey.STREAM_MAX_RETRIES, _STREAM_MAX_RETRIES_DEFAULT)))
  except (TypeError, ValueError) as error:
    raise _PumpEnvironmentError(f"daemon stream settings are not numbers: {error}") from error

  # Decision: the daemon checkout's local overlay is rewritten in place, not shadowed by a
  # filtered copy — Claude Code concatenates `additionalDirectories` across every loaded
  # scope, so a copy handed through `--settings` cannot hide an entry the file still carries

  # the sandbox file is re-derived from the declared settings before the command line names it,
  # so a domain declared since the last install reaches this very job; a TCC-gated directory in
  # the local overlay would hang the spawn at startup on a consent prompt no background process
  # can answer, so it is stripped before the spawn loads the file; in the daemon checkout the same
  # file turns plugin auto-update off, so the session never updates plugins under the running
  # daemon. All three touch the checkout's own
  # settings and nothing of the job, so they run before the job's bundle is read or written: a
  # fault here is the checkout's, and the job is still exactly as it was queued
  try:
    _refresh_sandbox_file(repo)
    _sanitize_local_settings(repo)
    _lock_plugin_autoupdate(repo)
  # waiver: every failure of the settings rewrites is re-labelled, whatever its type, so the
  # pump's per-job boundary does not charge it to the job
  except Exception as error:  # pylint: disable=broad-exception-caught
    raise _PumpEnvironmentError(f"checkout settings could not be prepared: {error}") from error

  # a malformed `models` block is the checkout's fault and would fail every job alike, so the job stays queued
  try:
    validate_model_limits(repo)
  except ModelLimitsConfigError as error:
    raise _PumpEnvironmentError(f"the models settings block is malformed: {error}") from error

  # a session an earlier attempt of this job left running would answer into the same bundle beside the new one, and
  # would still write into the worktree it left; it is stopped before anything of the job is read or closed
  if spawn_teardown.kill_spawns_of(jdir):
    sys.stderr.write(f"pump: killed a leftover spawn of {expert_name}/{jdir.name} before the claim\n")

  # per-job config.json carries everything the pump needs: agent ref,
  # protocols list (declared by the routine that created this job),
  # git_author for any commits the expert makes. Routine wrote it at
  # dispatch time. The provider and the model are the exception: they are read from the
  # expert's current settings entry when the job is claimed.
  config_path = jdir / JobFile.CONFIG

  # guard: per-job config missing — write logical error and bail
  if not config_path.exists():
    _write_error(jdir, JobErrorCategory.LOGICAL, f"config.json missing in {jdir}")
    return
  try:
    cfg = json.loads(config_path.read_text(encoding = "utf-8"))
  except (OSError, json.JSONDecodeError) as error:
    _write_error(jdir, JobErrorCategory.LOGICAL, f"unreadable config.json: {error}")
    return

  # guard: a job once found to have committed although barred is failed for good and never runs again
  if commit_guard.is_tainted(jdir):
    _write_error(jdir, JobErrorCategory.LOGICAL, _FORBIDDEN_COMMIT_FAILURE)
    return

  # a job whose expert has no agent yet stays queued; settings that name a broken expert still fail it
  try:
    cfg, agent_path = settle_agent(
      repo, expert_name, jdir, cfg,
      # waiver: cross-module reference-category token, not an internal key
      find_agent = lambda ref: resolve(ref, category = "agents", repo = repo),
    )
  except (ProviderConfigError, ModelLimitsConfigError, SessionTimeoutConfigError, ValueError) as error:
    _write_error(jdir, JobErrorCategory.LOGICAL, str(error))
    return

  # the job config names the agent plus the reference sets composed onto it
  agent_ref = cfg.get(JobConfigKey.AGENT)
  aspects_refs   = cfg.get(JobConfigKey.ASPECTS) or []
  arguments      = cfg.get(JobConfigKey.ARGUMENTS) or {}
  mcp_config     = cfg.get(JobConfigKey.MCP_CONFIG)
  setting_sources = cfg.get(JobConfigKey.SETTING_SOURCES)

  # guard: agent reference must be present in config
  if not agent_ref or agent_path is None:
    # waiver: one-off human-facing message
    _write_error(jdir, JobErrorCategory.LOGICAL, "config.json: missing agent")
    return

  # empty protocols + empty aspects is a valid config. Specific-domain
  # agents (test-designer, lazy-review.doc_doctor, …) are
  # self-contained — the .md frontmatter + body IS the full instruction.
  # The composition path (generic agent + aspects + protocol) is one
  # valid spawn shape, not the only one. No guard needed; pump spawns
  # whatever the agent file alone can do.

  # every reference is resolved to a real file before the subprocess is shaped
  try:
    # the job's links to its input come from its request; a bundle without them, or with a malformed one, never runs
    inputs = _read_job_inputs(jdir)
    protocols_refs = [
      entry[JobInputKey.REF] for entry in inputs if entry.get(JobInputKey.KIND) == JobInputKind.PROTOCOL
    ]

    # the provider and the model come from the expert's settings as they stand now, not the dispatch record
    model, provider = _resolve_spawn_target(repo, expert_name, cfg)

    # every protocol file the job names
    protocol_paths = [
      # waiver: cross-module reference-category token, not an internal key
      resolve(ref, category = "protocols", repo = repo) for ref in protocols_refs
    ]

    # Decision: the aspects an expert entry assigns to an agent that declares `aspects: false` are left out
    # silently and the job runs, not failed and with no incident recorded. Not failed — the operator's decision
    # of 2026-12-08: "the audit complains, the runtime does not take the aspects, but why bring the runtime
    # down?". No incident — one on every job of such an entry would be noise on the error dashboard that the
    # operator did not order; the audit alone reports the entry. They are left out before they are resolved, so
    # a reference that leads nowhere cannot fail the job either

    # Domain(runtime.job-execution):
    # # Agents that take no aspects
    # An expert is an agent composed with the aspects its settings entry assigns to it. Some agents take no
    # aspects: service executors whose work is fixed by their own text and their protocols. Such an agent
    # declares it in its own definition, and only one exact spelling of that declaration counts; no
    # declaration, or any other spelling, means the agent takes aspects.
    # When a job is claimed whose entry assigns aspects to an agent that takes none, the job is composed
    # without those aspects and runs. It is not failed for it and nothing is recorded as an error: the job's
    # own work does not depend on those aspects, and a mark on every job of such an entry would be noise.
    # The mismatch is a settings slip that the configuration audit reports.
    # The aspects are left out before they are looked up, so an assigned aspect that does not exist cannot
    # fail the job of such an agent either; for an agent that takes aspects a missing aspect still fails the
    # job. The expert memory follows the same declaration: an expert whose agent takes no aspects is not
    # treated as carrying a persona.

    # only the aspects the agent takes are resolved; the ones it does not take never reach the job
    aspect_paths = [
      # waiver: cross-module reference-category token, not an internal key
      resolve(ref, category = "aspects", repo = repo)
      for ref in (aspects_refs if agent_takes_aspects(agent_path) else [])
    ]
  except (_JobInputsError, ReferenceError, ProviderConfigError) as error:
    _write_error(jdir, JobErrorCategory.LOGICAL, str(error))
    return

  # the spawn's settings are composed before the claim writes anything into the bundle
  spawn_settings = _load_checkout_spawn_settings(
    repo, setting_sources = setting_sources, agent_ref = agent_ref, plugins = cfg.get(JobConfigKey.PLUGINS),
  )

  # a plugin the expert lists that cannot reach the job is reported on the job, which still runs without it
  _report_unavailable_plugins(repo, expert_name, jdir, setting_sources = setting_sources,
                              plugins = cfg.get(JobConfigKey.PLUGINS))

  # `workspace: branch` enforcement — runtime-owned, invisible to the expert (it never
  # runs git worktree commands itself; see lazy-core.expert-runtime-contract.md "What you
  # must not touch"). `workspace: branch` is a CAPABILITY, not a mandate: it activates only
  # when the caller's own payload names a `branch` (a launch-checkbox dispatch or its
  # continuation, both of which the coordinator writes explicitly) — a job dispatched to
  # the same expert without one (an ordinary review-rewrite from `review.coordinator`,
  # say) runs on whatever is already checked out, byte-identical to `workspace: main`.
  # The token stays `branch` for compatibility; since the worktree conversion the job runs
  # in a linked worktree on that branch and the primary checkout never leaves base.
  # `worktree_dir` stays None whenever enforcement doesn't apply.
  worktree_dir: Path | None = None
  workspace = cfg.get(JobConfigKey.WORKSPACE, WorkspaceMode.MAIN)

  # best-effort — dispatch_job always writes valid JSON, so an unreadable request.json is
  # not this branch-capability check's problem to diagnose; it just reads as "no branch"
  try:
    request = json.loads((jdir / JobFile.REQUEST).read_text(encoding = "utf-8"))
    job_branch = request.get(JobRequestKey.BRANCH)
    # the optional named fork point of a fresh job branch; absent means the base
    branch_from = request.get(JobRequestKey.BRANCH_FROM) or None
  except (OSError, json.JSONDecodeError):
    job_branch = None
    branch_from = None

  # a workspace:main (or absent) expert never branches — a payload naming one anyway (the
  # same expert also dispatched for review rewrites) is ignored, not refused
  if workspace != WorkspaceMode.BRANCH and job_branch:
    sys.stderr.write(_PAYLOAD_BRANCH_IGNORED.format(expert = expert_name, workspace = workspace,
                                                    branch = job_branch))
  # the reverse mismatch: a workspace:branch expert dispatched with no payload branch (an
  # ordinary review-rewrite sharing the expert) runs on the current checkout too — logged for
  # the same observability the reverse case above gets, since it is the same capability-not-
  # mandate shape from the other side
  elif workspace == WorkspaceMode.BRANCH and not job_branch:
    sys.stderr.write(_PAYLOAD_BRANCH_MISSING.format(expert = expert_name))

  # `branch` present AND this expert opted in — activate the capability for this dispatch;
  # any other combination leaves worktree_dir None and the job runs on the current checkout
  branch_created = False
  branch_preexisted = False
  carried_over = False
  mgr: WorktreeTaskManager | None = None
  pre_spawn_tip: str | None = None
  first_claim_tip: str | None = None
  base_ref: str | None = None
  if workspace == WorkspaceMode.BRANCH and job_branch:
    # guard: a start point that is not a string cannot name a branch — refuse rather than hand it to git
    if branch_from is not None and not isinstance(branch_from, str):
      # waiver: one-off human-facing message
      _write_error(jdir, JobErrorCategory.LOGICAL, f"workspace: branch_from {branch_from!r} is not a branch name")
      return

    # the base branch is the fork point for a fresh job branch — without it there is nothing
    # to fork from
    base_branch = _resolve_base_branch(repo)

    # guard: no configured base — refuse rather than fork a job branch off an arbitrary point
    if not base_branch:
      # waiver: one-off human-facing message
      _write_error(jdir, JobErrorCategory.LOGICAL, "workspace: branch requires daemon.git.base_branch configured")
      return

    # the job runs in its own linked worktree; the primary checkout never leaves base
    git_cfg = load_section(repo / SettingsFile.REL, SettingsKey.DAEMON).get(DaemonKey.GIT) or {}
    mgr = WorktreeTaskManager(
      repo, base_branch,
      # waiver: filesystem path idiom, not a domain constant
      worktree_root = git_cfg.get(GitConfigKey.WORKTREE_ROOT, ".worktrees"),
      worktree_links = git_cfg.get(GitConfigKey.WORKTREE_LINKS) or (),
    )

    # the ref base is merged from at every claim; resolved first, so a base that names nothing creates nothing
    base_ref = mgr.find_base_ref()

    # guard: the configured base resolves neither as its remote tracking ref nor locally — the operator's to fix
    if base_ref is None:
      # waiver: one-off human-facing message
      _write_error(jdir, JobErrorCategory.LOGICAL, f"workspace: branch base {base_branch!r} resolves to no commit")
      return

    # the worktree is created, brought up to base and bootstrapped; a failure has already been written to the job
    started = _start_job_worktree(
      jdir, mgr, cfg, branch = job_branch, start_point = branch_from, base_ref = base_ref,
      bootstrap_cmd = git_cfg.get(GitConfigKey.WORKTREE_BOOTSTRAP_CMD),
    )

    # guard: the worktree could not be started — the job error is written and the worktree removal attempted
    if started is None:
      return

    # the started worktree's facts drive the spawn below
    worktree_dir = started.path
    branch_created, branch_preexisted = started.branch_created, started.branch_preexisted
    pre_spawn_tip, first_claim_tip = started.pre_spawn_tip, started.first_claim_tip

    # a branch this job forked from a named start point that already carries work beyond base continues that work;
    # it is read before the spawn, from the tip the job's first attempt found
    carried_over = (branch_from is not None and not branch_preexisted
                    and _start_carries_work(worktree_dir, first_claim_tip, base_ref))

  # a commitless finish is open to a continuation of a branch that existed before the job's first attempt, in a
  # bundle its dispatcher marked, and to a branch forked from carried-over work; any other first run keeps its
  # commit obligation, retried or not
  commitless_ok = ((branch_preexisted and bool(cfg.get(JobConfigKey.ALLOW_NO_COMMIT, False)))
                   or carried_over)

  # Decision: remove the job's worktree unconditionally, not keep a dirty one for inspection — the
  # branch survives as the only durable product; an agent's uncommitted dirt disappears with the
  # directory (operator decision 2026-08-14).

  # from here on the job's worktree (if any) exists — every exit, including one raised by code
  # below rather than returned, must remove it so a crashed spawn never leaves a stray worktree
  # for the whole polling interval (the hourly sweep is the backstop, not the plan). The `try`
  # opens right here, before the git-author dict access below, so a malformed `git_author` in a
  # job's config.json (a string where a dict is expected) can't strand the worktree either.
  keep_leftover = False
  job_tmp: Path | None = None
  try:
    # the expert commits under its own identity, passed down through the environment
    git_author = cfg.get(JobConfigKey.GIT_AUTHOR) or {}
    # an isolated job's agent runs git with the bootstrap's byproducts ignored; every other job inherits as is
    env = os.environ.copy() if worktree_dir is None else _isolation_git_env(worktree_dir, os.environ)
    # what the job reports about itself is filed under the scheduled routine it is a run of
    env.update(incident_closers.build_source_env(cfg.get(JobConfigKey.ROUTINE), jdir.name))
    # waiver: environment-variable name, not a domain key
    env["GIT_AUTHOR_NAME"]  = git_author.get("name",  "")
    # waiver: environment-variable name, not a domain key
    env["GIT_AUTHOR_EMAIL"] = git_author.get("email", "")

    # Decision: inherit the hook allow-list from the dispatching routine, not export it per spawn —
    # the pump is itself a routine, so the daemon already put `hooks_enabled` into this process's
    # environment. Exporting here would let a queued job override the routine that dispatched it,
    # and would split the setting across two config surfaces again.

    # the spawn depth, the protected tools and the write directories every job runs with; a job whose directories
    # cannot be made fails before anything of it runs
    try:
      job_tmp = prepare_job_env(repo, jdir.name, env)

      # every process the job starts carries its bundle directory, so the teardown finds one that lost its parent
      env[EnvVar.JOB_DIR] = str(jdir)
    except OSError as error:
      _write_error(jdir, JobErrorCategory.LOGICAL, f"job write directories could not be created: {error}")
      return

    # Domain(runtime.protocols):
    # # Protocol inheritance along a job chain
    # A job's protocols carry over to every job it dispatches from inside its own run, the same
    # way a routine's subprocess passes the routine's protocols on to the jobs it queues. A dispatcher
    # whose job names its own complete protocol list switches the inheritance off for that job, which
    # then carries only the protocols it names.

    # Decision: export the job's own protocols on each spawn, not inherit them from this
    # process's routine environment — the pump is a routine of its own with no protocols, so the
    # dispatching routine's list is absent here and a chained job would otherwise carry none.

    # hand the job's protocol list to the spawn
    env.update(build_protocols_env(protocols_refs))

    # a provider-bound job talks to its own endpoint; one whose token cannot be found fails before the spawn
    # guard: the provider's token is missing — the job error is already written
    if provider and not _apply_provider_env(jdir, env, provider, daemon):
      return

    # the inputs are checked now, not at dispatch — a job that waited in the queue reads the tree as it
    # stands when it runs, which is what makes the serial queue safe against a stale snapshot
    work_root = worktree_dir or repo
    delivered = _claim_or_close(jdir, expert_name, inputs, work_root)

    # guard: the job was closed at the input check — cancelled or failed, as the check decided
    if delivered is None:
      return

    # the session's spend limit, resolved before the claim so a broken limit of the expert closes the job unclaimed
    try:
      max_budget_usd = resolve_max_budget_usd(
        repo, expert = expert_name, provider = provider[ProviderKey.NAME] if provider else None, model = model,
      )
      # the session's time limit, resolved before the claim for the same reason
      session_limit_sec = resolve_session_timeout_sec(repo, expert_name)
      # a computed input is written now, from the tree as it stands at claim, and counts against the session's time
      _write_computed_inputs(
        jdir, delivered, repo = repo, work_root = work_root, env = env, deadline = taken_at + session_limit_sec,
      )

      # the spawn's user prompt names or embeds every protocol, aspect and input the job carries, and its
      # arguments; a session would refuse one that is too long on every attempt, so the job closes unclaimed
      links = _build_links(jdir, delivered, protocol_paths = protocol_paths, aspect_paths = aspect_paths)
      prompt = _compose_user_prompt(
        jdir, links = links, arguments = arguments, work_root = work_root, cfg = cfg,
        excluded = sandbox_scope.load_excluded_commands(repo) if sandbox_scope.is_confining(repo) else None,
      )

      # an isolated job carries its commit obligation in the prompt, worded by the branch as this attempt finds it —
      # an existing branch's commits are built on, never rewritten — while the commitless note follows the
      # first-attempt answer; the protocol files under the job dir are reached by absolute paths, so the worktree
      # cwd changes nothing else
      if worktree_dir is not None and job_branch:
        prompt += "\n\n" + _format_isolation_prompt(
          job_branch, is_fresh = branch_created, commitless_ok = commitless_ok,
        )
      prompt_account = _describe_prompt_size(prompt, jdir, links = links, work_root = work_root)
      _validate_prompt_size(prompt, prompt_account)
    except (
      ModelLimitsConfigError, SessionTimeoutConfigError, _ClaimCommandError, _OversizePromptError,
    ) as error:
      _write_error(jdir, JobErrorCategory.LOGICAL, str(error))
      return

    # the runtime contract the spawn is pointed at
    # waiver: filesystem path idiom, not a domain constant
    contract_path = (Path(__file__).parent.parent / "references" / "lazy-core.expert-runtime-contract.md").resolve()

    # a transient-error response an earlier attempt left is kept aside, so a dead claim is never finalized from it
    _keep_transient_response(jdir)

    # mark this job as ours: write PID before invoking the expert.
    # The dead-job detector reads this to distinguish queued (no PID)
    # from active (PID file present, alive) from stuck (PID dead).
    (jdir / JobMarker.PID).write_text(f"{os.getpid()}\n", encoding = "utf-8")

    # the commit the inputs above were checked against — the one fact that lets a consumer tell
    # a change this job already read from one that landed after it started. Reading it runs git:
    # when git itself cannot be run the fault is the host's, so the claim is undone and the job
    # goes back to the queue
    try:
      _record_claim_head(jdir, work_root)
    except OSError as error:
      (jdir / JobMarker.PID).unlink(missing_ok = True)
      raise _PumpEnvironmentError(f"the work tree's HEAD could not be read: {error}") from error

    # a barred orphan of the same identity whose spawn still runs beside this job makes their commits ambiguous;
    # the claim records it, so the orphan's judgement can tell
    if worktree_dir is None:
      commit_guard.note_claim_overlaps(repo, jdir)

    # bump attempts counter — persists across pump kills + recovery cycles.
    # Recovery routine reads this to decide retry vs. permanent-fail.
    attempts_file = jdir / JobArtifact.ATTEMPTS
    try:
      attempts = int(attempts_file.read_text(encoding = "utf-8").strip())
    except (OSError, ValueError):
      attempts = 0
    attempts_file.write_text(f"{attempts + 1}\n", encoding = "utf-8")

    # idle-watchdog + bounded re-spawn. A `claude -p` stream can freeze (no first token,
    # or mid-response silence) while the API/network hiccups; a single blocking wait would
    # burn the whole routine timeout on a transient. Each spawn runs under an idle-stdout
    # watchdog: silence past idle_timeout_sec kills the spawn's process group and we
    # re-spawn a fresh session (the job dir is untouched — the expert redoes the work
    # idempotently). These in-memory stall retries are SEPARATE from the on-disk `attempts`
    # counter the recovery routine reads for permanent-fail decisions.
    returncode = -1
    stdout = stderr = ""
    stalled = timed_out = False

    # Decision: rate-limit frames are read after EVERY attempt, not once after the loop — the
    # stdout buffer is overwritten between attempts, so a frame from an early attempt would be
    # lost, and a run the provider rejected exits non-zero, so binding the read to a clean exit
    # (as token capture does) would miss the very case the guard exists for.

    # Domain(runtime.job-execution):
    # # Idle-stream stall retry
    # A run that goes silent on its output stream for longer than the configured idle window
    # is treated as a transient freeze rather than a failure of the work itself, since the
    # underlying model service can hiccup mid-response. A stalled run is torn down and retried
    # from a fresh session up to a bounded number of times before the job is instead left for
    # the next scheduled attempt — each retry redoes the whole run, since a session that froze
    # partway through cannot be resumed from where it stopped.

    # frames seen across every attempt of this job, for the degradation warning below
    seen_frames = 0

    # Domain(runtime.job-execution):
    # # Session time limit
    # How long an expert session may run is settled in order. An expert's own limit wins; an expert
    # without one takes the limit of the routine that runs queued jobs, which is the base session
    # limit, and without that the routine default. A malformed limit of that routine falls back to
    # the default. The runner enforces the limit on the session itself. It bounds the job's run from
    # the moment the job is taken, not from the spawn: the work before the spawn, such as stopping a
    # session an earlier attempt left, the base merge and the worktree bootstrap, counts against it,
    # so the runner's own limit always fires before the daemon's wait for the routine. It is counted
    # once per claim and spans every re-spawn after a stalled stream, so stall retries never extend
    # it: a stall that ends at or past the deadline gets no fresh session and counts as reaching the
    # limit. A session still running at its limit is stopped together with everything it started,
    # its output so far is kept as the job's transcript, and an isolated job's uncommitted work is
    # kept as a patch in the job's bundle before its worktree is removed. Unless the job's answer
    # is already final, the job stays queued with a transient error so that a later tick retries it,
    # bounded by a time-limit retry budget of its own rather than the transient one. A session
    # stopped at its limit whose answer already carries an outcome other than an error has finished
    # its work: the answer stands, the job closes as done, and no retry is charged. A job barred
    # from committing that committed is still failed for that commit first. The daemon waits for
    # the routine that runs queued jobs by the longest of these limits plus a settling grace, and
    # that routine's own timeout counts as one of the limits the wait is computed from. An expert
    # whose own limit is malformed is left out of that wait.

    # one deadline, counted from the moment the job was taken, spans every stall re-spawn of the job
    deadline = taken_at + session_limit_sec
    for stall_attempt in range(max_stall_retries + 1):
      # the spawn command line — permission mode, hermetic `--strict-mcp-config` + any per-expert
      # `--mcp-config`, hermetic `--setting-sources`, plugin dirs, `--settings` with the job's own
      # settings file, model, and `--agent` — is assembled by `build_expert_argv`, shared with the
      # `lazy-runtime.preflight` launchability probe so the probe matches the real spawn. Every
      # session starts from a freshly written settings file: a stalled one may have rewritten its copy
      work_settings = build_work_dir_settings(spawn_settings, work_root, repo = repo)
      claude_argv = build_expert_argv(
        repo, env,
        contract_path = _write_spawn_prompt(jdir, contract_path, work_root), model = model,
        mcp_config = mcp_config, agent_ref = agent_ref,
        settings = str(_write_spawn_settings(jdir, work_settings)),
        setting_sources = setting_sources, max_budget_usd = max_budget_usd,
      )

      # the session runs under the idle watchdog and the job's one deadline
      try:
        returncode, stdout, stderr, stalled, timed_out = _run_session(
          # an isolated job's agent works inside its worktree; every other job on the checkout
          repo, expert_name, jdir, claude_argv, prompt = prompt, env = env, cwd = worktree_dir or repo,
          idle_timeout_sec = idle_timeout_sec, deadline = deadline, attempts = attempts,
          on_line = _open_spend_record(jdir, provider, model),
        )
      except OSError as error:
        # with the binary there, the spawn failed over something of this job (an argument list
        # too long, a vanished working directory), so the failure is the job's and closes it
        # waiver: environment-variable name, not a domain key
        if shutil.which(claude_argv[0], path = env.get("PATH")) is not None:
          raise

        # the expert binary itself is missing: the host's fault, which would fail every job the
        # same way. The claim is undone — marker, claim head and the attempt just counted — and
        # the job goes back to the queue instead of being closed
        (jdir / JobMarker.PID).unlink(missing_ok = True)
        (jdir / JobArtifact.CLAIM_HEAD).unlink(missing_ok = True)
        attempts_file.write_text(f"{attempts}\n", encoding = "utf-8")
        raise _PumpEnvironmentError(f"expert binary {claude_argv[0]!r} is not on PATH: {error}") from error
      seen_frames += _record_rate_limit(repo, expert_name, stdout)
      _record_spend(repo, expert_name, provider, model, stdout)
      (jdir / JobArtifact.SPEND_PARTIAL).unlink(missing_ok = True)

      # a stall that ends past the deadline leaves no time for a fresh session: it counts as the time limit
      timed_out = timed_out or (stalled and time.monotonic() >= deadline)
      stalled = stalled and not timed_out

      # a stream that produced output / exited on its own hands off to the outcome path, and so does a session
      # refused over its prompt before it went silent, since a fresh one would be refused the same way
      if not stalled or _is_prompt_refused(stdout):
        break
      _append_stream_stall_log(repo, expert_name, jdir, stall_attempt + 1, idle_timeout_sec)
      sys.stderr.write(
        f"stream-idle-stall: {expert_name}/{jdir.name} "
        f"attempt {stall_attempt + 1}/{max_stall_retries + 1}\n"
      )

    # a job barred from committing is held to it whatever the run's outcome, since a commit lands before the exit
    # code says anything; an isolated job commits only on its own branch, never on the shared checkout
    verdict = commit_guard.judge(repo, jdir) if worktree_dir is None else None

    # a found commit fails the job, its transcript kept for whoever asks why; a check that could not be made
    # halts the daemon too, but leaves the run to be classified as it would be otherwise
    if verdict is not None:
      if verdict[1] is None:
        _persist_transcript(jdir, stdout)
        _write_error(jdir, JobErrorCategory.LOGICAL,
                     f"job barred from committing in the repository committed: {'; '.join(verdict[0])}")
      commit_guard.record(repo, expert_name, jdir, verdict, triggered_by = PUMP_ROUTINE, on_halt = record_halt)
      if verdict[1] is None:
        raise _ExpertForbiddenCommitError(expert_name, jdir.name)

    # Domain(runtime.job-execution):
    # # Files an expert keeps after its session
    # An expert's entry may name path prefixes whose files the runtime keeps. After every session of that
    # expert, whatever its outcome (a clean exit, an error, the time limit or a cancel), the runtime commits
    # the uncommitted files under those prefixes under the expert's own identity, in the tree the session ran
    # in. This happens before any check of the tree, so kept files never read as leftover dirt. Files outside
    # the prefixes are never committed this way and still stop the runtime as an unclean tree. An expert that
    # names no prefix gets nothing committed. When the commit fails, the files stay uncommitted and the check
    # of the tree reports them.

    # the files the expert names for keeping are committed after every session, whatever its outcome, before any
    # check of the tree reads them as leftover dirt
    _commit_after_run(worktree_dir or repo, cfg, expert_name, jdir.name)

    # Domain(runtime.job-execution):
    # # Spend-limit stop of a session
    # Every expert session runs under a spend limit of its own. A session that ends at that limit,
    # which its output stream reports in a closing result frame, is judged by that frame whatever
    # the exit code says. Its transcript is kept for whoever hunts the repeating call, and an
    # isolated job's uncommitted work is kept as a patch in the job's bundle, as on a time-limit
    # stop. The job is retried while the configured number of spend-limit retries lasts, none by
    # default, and then closed as a logical failure. The runtime never halts for such a stop. The
    # check comes after the judgement of a commit the job was barred from making and before the
    # stall handling, so a stall never hides a stop at the limit.

    # whether an isolated job's uncommitted work is kept as a patch before its worktree goes: only a session stopped
    # before it could finish, by a stall, a limit or a refused prompt, leaves work worth keeping
    keep_leftover = stalled or timed_out or _find_budget_stop(stdout) is not None or _is_prompt_refused(stdout)

    # guard: a session stopped at a limit, refused over its prompt or stalled on every re-spawn is recorded
    # whatever the exit code, and ends the run here; a retry its budget still allows is re-dispatched by the next
    # tick, and the runtime keeps running
    if _record_unfinished_session(
      jdir, stdout, stalled = stalled, timed_out = timed_out, max_budget_usd = max_budget_usd,
      limit_sec = session_limit_sec, prompt_account = prompt_account,
      stall_detail = f"stream-idle-stall after {max_stall_retries + 1} spawn(s); no stdout for >{idle_timeout_sec}s",
    ):
      return

    # Domain(runtime.job-execution):
    # # Rate-limit guard blind-spot signal
    # A run against the operator's own subscription is expected to carry at least one
    # rate-limit signal frame, however far from any limit it stayed. A run reporting none of
    # them does not mean the account is healthy — it means the signal the guard relies on to
    # notice trouble has stopped arriving, which is itself worth flagging separately from an
    # actually raised limit. The check covers every run that was not abandoned as stalled, a
    # run that failed included, and it holds even where the guard is switched off for the
    # repository. The other exceptions are runs whose job is closed or sent to a retry before
    # the check is reached, so they leave no blind-spot line: a run stopped at its spend or
    # time limit, a run whose prompt the model refused as too long, and a run of a job barred
    # from committing in the repository that committed anyway. The signal is a warning line on the
    # diagnostic stream only: it changes neither the job's outcome nor any rate-limit record.
    # A run against a foreign provider endpoint is exempt, since such an endpoint never emits
    # these frames in the first place.

    # silence must not read as "all clear": the provider emits a rate-limit frame in every run,
    # so a run that did not stall, a failed one included, carrying none means the signal the guard depends on
    # has degraded. A run stopped at a limit, refused over its prompt or stopped for a barred commit never gets here.
    # A provider-bound run is exempt — a foreign endpoint sends no such frames, so silence there
    # is expected, not a blind spot.
    _warn_rate_limit_blind_spot(expert_name, jdir, returncode, seen_frames = seen_frames, provider = provider)

    # persist the transcript — best-effort, never block DONE on a write failure.
    _persist_transcript(jdir, stdout)

    # Domain(runtime.job-execution):
    # # A check the confinement refused blocks the job
    # A check that the confinement stopped from writing never verified the work, whatever the job reports about it,
    # and the job cannot widen its own confinement. Unless the same check ran clean later in the same job, such a job
    # closes as blocked, naming the refused place, and is never retried, since a retry would meet the same wall. The
    # block replaces whatever the job reported, success and failure alike, so a pipeline never moves on past
    # unverified work, and the failure reaches the error ledger under a cause of its own.

    # guard: a run whose check the sandbox refused, with no clean run of it later, is blocked whatever its exit; a
    # retry would meet the same refusal
    if (denial := _find_sandbox_denial(repo, stdout or "", worktree_dir)) is not None:
      _write_error(jdir, JobErrorCategory.SANDBOX_DENIED, denial)
      return

    # a clean exit still needs a usable response.json before this job can reach DONE
    if returncode == 0:
      # a run that exited cleanly proves its provider works again, so its stop ends and its next outage is a first
      served_by = provider[ProviderKey.NAME] if provider else CLAUDE_PROVIDER
      provider_holds.settle(repo, served_by)
      _close_side_failure(repo, f"{_PROVIDER_FAULT_CAUSE}/{served_by}")

      # a clean exit without a usable response.json — missing, or written but violating the
      # envelope — is salvaged from the final assistant text frame of the transcript, so a run
      # that narrated its result instead of writing it still reaches DONE
      if not outcome_tokens(read_response(jdir)):
        recovered = _extract_response_from_stdout(stdout or "")
        if recovered is not None:
          ( jdir / JobFile.RESPONSE ).write_text(json.dumps(recovered, indent = 2), encoding = "utf-8")

      # guard: no outcome survived the salvage — the envelope is violated, and a
      # missing discriminator must never be read as completed work
      if not outcome_tokens(read_response(jdir)):
        _reject_response(jdir, _ENVELOPE_VIOLATION_MESSAGE)
        return

      # the envelope guard above already proved a parsed response with an outcome is on disk
      # token capture is best-effort — never block DONE.
      _capture_tokens(repo, expert_name, stdout)

      # post-spawn verification splits by isolation: an isolated job is judged inside its own
      # worktree (dirty tree OR an unmoved branch = job failure, never a daemon halt — the
      # primary checkout was untouched throughout; an unmoved branch is accepted only when the
      # run reports success and either a commitless finish is open or it reports its work done or
      # edited, and a run that reported
      # its own error with its cause keeps that error); a non-isolated job keeps the daemon-wide
      # dirty-tree halt, whose rationale is exactly that it shares the operator's tree. A
      # read-only agent never writes or commits, so it is exempt on both arms — an isolated
      # read-only job would otherwise always fail the unmoved-branch check.
      if not _agent_is_read_only(agent_path):
        if worktree_dir is not None:
          # the tree check excuses an unmoved branch when the run reports success and either a commitless finish
          # is open or the run reports its work done or edited with nothing to change; a run that failed with a
          # cause of its own is settled after the check
          response = read_response(jdir)
          allow_unmoved = is_success(response) and (
            commitless_ok or bool(_NO_CHANGE_OUTCOMES.intersection(outcome_tokens(response))))

          # the run is finished and its response is on disk — a failure of the tree check itself is the
          # checkout's, and must not be charged to the job by overwriting that response
          try:
            failure = _verify_isolated_job(worktree_dir, pre_spawn_tip, unmoved_ok = allow_unmoved,
                                           first_claim_tip = first_claim_tip, base_ref = base_ref)
          # waiver: whatever the tree check raises is re-labelled, so the pump's per-job boundary
          # leaves the finished job's response alone
          except Exception as error:  # pylint: disable=broad-exception-caught
            raise _PumpEnvironmentError(f"work tree check after the run failed: {error}") from error

          # guard: the worktree could not be read, so the check was never made — the same fault of the
          # checkout as a check that raised, and the job keeps its finished response
          if failure == _TREE_CHECK_FAILED:
            raise _PumpEnvironmentError(f"work tree check after the run failed: {failure}")

          # Domain(runtime.job-execution):
          # # Own cause of a failed run
          # A run that itself reports failure together with its own account of the cause needs no
          # second verdict for a branch that did not move: that verdict would only replace the real
          # cause with a generic one. The run keeps the cause it gave, the job closes, and the failure
          # still reaches the error ledger, recorded under the run's own cause. The excuse is narrow.
          # A failure reported without a cause of its own gets none, a run reporting deferred work
          # gets none, and a dirty tree fails the run whatever its response says.

          # a run that already failed with a cause of its own keeps its response: the unmoved-branch verdict
          # would only replace that cause with a generic one; the job closes and its own cause is recorded
          if failure == _NO_NEW_COMMITS_FAILURE and _has_own_error(response):
            _record_closed_failure(jdir)
            (jdir / JobMarker.DONE).touch()
            return

          # the isolated job broke its commit obligation — fail it, keep the queue moving
          if failure is not None:
            _write_error(jdir, JobErrorCategory.LOGICAL, failure)
            return
        # a shared-tree job settles the halt state; dirt that survives the stray-copy cleanup aborts the tick
        else:
          # the run is finished and its response is on disk — a failure of the tree check itself
          # is the checkout's, and must not be charged to the job by overwriting that response
          try:
            is_halted = _update_halt_after_run(repo, expert_name, jdir)
          # waiver: whatever the tree check raises is re-labelled, so the pump's per-job boundary
          # leaves the finished job's response alone
          except Exception as error:  # pylint: disable=broad-exception-caught
            raise _PumpEnvironmentError(f"work tree check after the run failed: {error}") from error
          if is_halted:
            raise _ExpertDirtyTreeError(expert_name, jdir.name, [])

      # the correction landed — drop the rejection record so it cannot resurface
      # in the prompt of a later attempt on this same bundle
      (jdir / JobArtifact.ERROR_JSON).unlink(missing_ok = True)
      (jdir / JobMarker.DONE).touch()

      # Domain(runtime.incidents):
      # # Every failed job is an incident
      # A job that closes with a failure it reported itself reaches the error ledger under its own cause,
      # wherever it ran: in a branch of its own or in the shared tree. A failure without a cause of its own is
      # recorded as a logical one. Every job the job metrics count as failed is therefore also an incident, and
      # an alert that watches the ledger sees it. A job with deferred work is not a failure and records nothing.

      # a run that closes with its own failure records it under its own cause, as a branch run does
      _record_closed_failure(jdir)

      # a successful retry closes the failure of the attempt before it at once
      _close_retried_incident(repo, jdir)

      # a clean run of a scheduled routine ends what an earlier run of it reported and this one did not
      if cfg.get(JobConfigKey.ROUTINE) and is_success(read_response(jdir)):
        incident_closers.close_unrepeated(repo, cfg[JobConfigKey.ROUTINE], jdir.name)

      # a reflect job that succeeded settles the reasons its expert's memory had for a cleaning
      _record_reflected(repo, expert_name, jdir, cfg, worktree_dir)
      return

    # Domain(runtime.providers):
    # # Provider refusal
    # A provider that refuses a session's requests with a rate-limit status (HTTP 429), an exhausted balance
    # included, refuses them for every job alike, so the refusal belongs to the provider and not to the job. The
    # refused job waits in the queue with its attempt unspent, and the provider's jobs wait thirty minutes, while the
    # jobs of every other provider go on. When the term ends, one job tries again, and a provider that still refuses
    # is held anew. A run that exited cleanly after retrying through refusals succeeded and is closed as usual. A run
    # of the operator's own subscription is governed by the subscription's rate-limit window instead.

    # a provider that refused requests would refuse every job of its own: the job goes back to the queue and the
    # provider is held, instead of the job burning its retries
    _requeue_on_provider_refusal(repo, expert_name, jdir, provider, returncode, stdout, attempts)

    # Domain(runtime.job-execution):
    # # Transient outage pause
    # A run that failed because the network or the provider's servers were down, or because the provider throttled it
    # without announcing a window, would fail the same way for every job of that provider until the outage passes.
    # Such a failure belongs to the outage and not to the job: the job waits in the queue with its attempt unspent
    # and no transient-failure retry spent, and the provider's jobs wait for a term. The cause is read from the last
    # retry the session reported before it gave up; a failure of the account, the credentials or the request is not
    # cured by waiting and spends an attempt as usual, and so does a failure whose cause cannot be read. A throttle
    # announced with its own window is governed by that window instead.

    # an outage would fail every job of the provider alike: the job goes back to the queue and the provider is held
    _pause_on_transient_outage(repo, expert_name, jdir, provider, returncode, stdout, attempts)

    # a non-zero exit is a transient failure of this attempt
    _write_error(jdir, JobErrorCategory.TRANSIENT, f"exit={returncode} stderr={stderr[-500:]}")
  finally:
    # the worktree is removed on EVERY exit — success, failure, and exception alike; the branch
    # is the durable product, and uncommitted dirt goes with the directory (operator decision) unless the session
    # was stopped before it could finish, whose dirt is kept in the bundle first; the job's temporary directory goes
    # first, since its removal never raises
    _remove_job_tmp(jdir, job_tmp)
    _remove_job_worktree(jdir, mgr, worktree_dir, keep_leftover = keep_leftover)


def _count_provider_refusals(stdout: str) -> int:
  """
  Count the requests a provider refused during a run.

  Args:
    stdout: The run's captured stream-json output; lines that are not JSON objects are skipped.

  Returns:
    The number of `system` frames of subtype `api_retry` carrying status 429.
  """
  refusals = 0

  # every line is one candidate frame
  for line in (stdout or "").splitlines():
    try:
      frame = json.loads(line)
    except ValueError:
      continue

    # guard: only a retry frame of the refusal status is a refusal
    if (isinstance(frame, dict) and frame.get(SessionResultFrame.TYPE) == _RETRY_FRAME_TYPE
        and frame.get(SessionResultFrame.SUBTYPE) == _RETRY_FRAME_SUBTYPE
        and frame.get(_RETRY_FRAME_STATUS_KEY) == _PROVIDER_REFUSAL_STATUS):
      refusals += 1
  return refusals


def _requeue_on_provider_refusal(repo: Path, expert_name: str, jdir: Path, provider: dict | None,
                                 returncode: int, stdout: str, attempts: int) -> None:
  """
  Put a job whose provider refused its requests back in the queue and hold that provider for half an hour.

  Does nothing for a run with no provider, a clean exit, or a stream with no refused request.

  Only that provider's jobs wait, and the hold ends by itself. The daemon is not halted and the host-wide rate-limit
  flag is not written.

  Notes:
    - Removes the claim markers and restores the attempt counter in the job bundle; the transcript is already kept.
    - Writes the hold to the runtime state, writes a line on stderr and opens an incident.

  Args:
    repo: Repository root whose provider is held.
    expert_name: Name of the expert whose run was refused.
    jdir: Job bundle directory.
    provider: The resolved provider block the run was bound to, or None for a subscription run.
    returncode: The run's exit code.
    stdout: The run's captured stream-json output.
    attempts: The attempt counter as it stood before the run was claimed.

  Raises:
    _ProviderHeldError: When the provider refused the run's requests and the job is back in the queue.
  """
  # guard: only a failed run of a provider-bound job whose stream shows refused requests is a refusal
  if not provider or returncode == 0 or _count_provider_refusals(stdout) == 0:
    return

  # the claim is undone, so the job is queued as it was, and the provider is left alone for a while
  _undo_claim(jdir, attempts)
  provider_holds.hold_refused(repo, provider[ProviderKey.NAME], expert = expert_name, job_id = jdir.name)
  raise _ProviderHeldError(expert_name, jdir.name)


def _undo_claim(jdir: Path, attempts: int) -> None:
  """
  Put a claimed job back in the queue as it stood before the claim.

  Notes:
    - Removes the claim markers and restores the attempt counter in the job bundle.

  Args:
    jdir: Job bundle directory.
    attempts: The attempt counter as it stood before the run was claimed.
  """
  # marker, claim head and the attempt just counted all go
  (jdir / JobMarker.PID).unlink(missing_ok = True)
  (jdir / JobArtifact.CLAIM_HEAD).unlink(missing_ok = True)
  (jdir / JobArtifact.ATTEMPTS).write_text(f"{attempts}\n", encoding = "utf-8")


def _find_outage(stdout: str, *, repo: Path) -> str | None:
  """
  Name the outage a run's last request retry reports, when a pause can cure it.

  Notes:
    - On a throttle, reads the project's settings, its `state.json` and the shared rate-limit records; writes to the
      error ledger of `repo` when a failure of that read appears or clears, and to stderr when the guard settings are
      unusable.

  Args:
    stdout: The run's captured stream-json output; lines that are not JSON objects are skipped.
    repo: Repository root whose guard settings and last release decide whether the throttle is already waited for,
      and whose error ledger receives the failures met while reading the rate-limit records.

  Returns:
    A short cause such as `no response` or `status 503`, or None when the stream has no retry frame, its last retry
    frame names a cause no pause cures, or it reports a throttle while a record of the Claude subscription holds the
    repository.

  Raises:
    OSError: If the run reports a throttle and the project's settings or `state.json` exist and cannot be read.
  """
  last: dict | None = None

  # the last retry frame is the one nearest to the failure that ended the run
  for line in (stdout or "").splitlines():
    try:
      frame = json.loads(line)
    except ValueError:
      continue

    # only a retry frame counts
    if (isinstance(frame, dict) and frame.get(SessionResultFrame.TYPE) == _RETRY_FRAME_TYPE
        and frame.get(SessionResultFrame.SUBTYPE) == _RETRY_FRAME_SUBTYPE):
      last = frame

  # guard: no retry was reported, or its category is the account's, the credentials' or the request's
  if last is None or last.get(_RETRY_FRAME_ERROR_KEY) in _PAUSELESS_RETRY_ERRORS:
    return None
  status = last.get(_RETRY_FRAME_STATUS_KEY)

  # a request that got no HTTP response is the network's, a server error is the provider's
  if status is None:
    return _NO_RESPONSE_CAUSE
  if isinstance(status, int) and status in _SERVER_ERROR_STATUSES:
    return f"status {status}"

  # guard: anything but a throttle is not cured by waiting
  if status != _PROVIDER_REFUSAL_STATUS:
    return None

  # a throttle with an announced window waits for that window; only an unannounced one is an outage. Guard settings
  # that broke while the job ran announce nothing: the job keeps its attempt, and the next tick names the fault
  try:
    announced = bool(rate_limit_flag.read_live_records(repo = repo))
  except (ValueError, TypeError, OverflowError) as error:
    sys.stderr.write(
      f"rate-limit guard: {RateLimitGuardKey.STOP_AT_PERCENT} or its settings are unusable: {error}\n")
    announced = False
  return None if announced else f"status {status}"


def _pause_on_transient_outage(repo: Path, expert_name: str, jdir: Path, provider: dict | None, returncode: int,
                               stdout: str, attempts: int) -> None:
  """
  Put a job whose run failed on an outage back in the queue and hold its provider for a term.

  Does nothing for a clean exit or a run whose failure no pause cures. The first outage in a row holds the provider
  for five minutes, a repeated one for thirty. The daemon is not halted and the host-wide rate-limit flag is not
  written.

  Notes:
    - Writes the transcript, removes the claim markers and restores the attempt counter in the job bundle.
    - Writes the hold and its streak count to the runtime state, writes a line on stderr and opens an incident.

  Args:
    repo: Repository root whose provider is held.
    expert_name: Name of the expert whose run failed.
    jdir: Job bundle directory.
    provider: The resolved provider block the run was bound to, or None for a subscription run.
    returncode: The run's exit code.
    stdout: The run's captured stream-json output.
    attempts: The attempt counter as it stood before the run was claimed.

  Raises:
    _ProviderHeldError: When the run failed on an outage and the job is back in the queue.
  """
  # guard: only a failed run whose last retry names a curable outage holds the provider
  cause = _find_outage(stdout, repo = repo) if returncode != 0 else None
  if cause is None:
    return

  # the transcript is kept and the claim is undone, so the job is queued as it was, and the provider is left alone
  _persist_transcript(jdir, stdout)
  _undo_claim(jdir, attempts)
  provider_holds.hold_outage(repo, provider[ProviderKey.NAME] if provider else CLAUDE_PROVIDER, detail = cause,
                             expert = expert_name, job_id = jdir.name)
  raise _ProviderHeldError(expert_name, jdir.name)


def _find_budget_stop(stdout: str) -> dict | None:
  """
  Find the result frame a session emits when it stops at its spend limit.

  Args:
    stdout: The run's captured stream-json output; lines that are not JSON objects are skipped.

  Returns:
    The first frame with `type` "result" and `subtype` "error_max_budget_usd", or None when the stream has none.
  """
  # every line is one candidate frame
  for line in (stdout or "").splitlines():
    try:
      frame = json.loads(line)
    except ValueError:
      continue

    # guard: only the result frame of the budget subtype is a stop
    if (isinstance(frame, dict) and frame.get(SessionResultFrame.TYPE) == SessionResultFrame.RESULT
        and frame.get(SessionResultFrame.SUBTYPE) == SessionResultFrame.ERROR_MAX_BUDGET_USD):
      return frame
  return None


def _is_prompt_refused(stdout: str) -> bool:
  """
  Tell whether a session ended because the model refused its prompt as too long.

  Args:
    stdout: The run's captured stream-json output.

  Returns:
    True when the last result frame of the stream reports a prompt that is too long.
  """
  # only the last result frame tells how the session ended
  last = next(( line for line in reversed((stdout or "").splitlines()) if _is_result_frame(line) ), None)

  # guard: a session that closed no turn, or closed the last one well, was not refused
  if last is None or not (frame := json.loads(last)).get(SessionResultFrame.IS_ERROR):
    return False

  # Claude Code names the refusal by a token; a frame without one, as after a failed compaction, tells it only by
  # the opening of its text
  if (token := frame.get(SessionResultFrame.API_ERROR)) is not None:
    return token in SessionResultFrame.PROMPT_REFUSALS
  return str(frame.get(SessionResultFrame.RESULT) or "").startswith(SessionResultFrame.PROMPT_REFUSAL_TEXT)


def _record_budget_stop(jdir: Path, max_budget_usd: float | None, stdout: str) -> bool:
  """
  Record a session stopped at its spend limit against the job's own spend-limit retry budget.

  Does nothing when the stream does not end on a spend-limit stop. The job is retried while
  `daemon.budget_max_retries` lasts, then closed as a logical error; the runtime is never halted.

  Notes:
    - Writes the transcript, the error and the spend-limit stop counter into the job bundle.

  Args:
    jdir: Job bundle directory.
    max_budget_usd: The limit the session ran under, or None when none is known.
    stdout: The run's captured stream-json output, kept as the bundle's transcript when the session was stopped.

  Returns:
    True when the stream ended on the budget-stop frame and the stop was recorded, False otherwise.
  """
  frame = _find_budget_stop(stdout)

  # guard: the session ended some other way
  if frame is None:
    return False

  # the transcript is what the operator reads to find the repeating call
  _persist_transcript(jdir, stdout)

  # the error names the limit and the spend when the frame carries them; the spend-limit budget decides the retry
  limit = f" of ${max_budget_usd:g}" if max_budget_usd is not None else ""
  cost = frame.get(SessionResultFrame.TOTAL_COST_USD)
  spent = f" after spending ${cost:g}" if isinstance(cost, (int, float)) else ""
  _write_error(jdir, JobErrorCategory.TRANSIENT, f"session stopped at its spend limit{limit}{spent}",
               budget = ( JobArtifact.SPEND_LIMIT_STOPS, DaemonKey.BUDGET_MAX_RETRIES, _BUDGET_RETRIES_DEFAULT ))
  return True


def _record_unfinished_session(jdir: Path, stdout: str, *, stalled: bool, timed_out: bool,
                               max_budget_usd: float | None, limit_sec: int, stall_detail: str,
                               prompt_account: str) -> bool:
  """
  Record a job whose session did not finish: stopped at a limit, refused over the prompt's length, or stalled.

  A spend-limit stop and a time-limit stop each spend a retry budget of their own; a stall is a transient error. A
  session whose prompt the model refused as too long closes the job as a logical error, with no retry.

  Notes:
    - Writes the error into the job bundle, for a stop at a limit also the transcript and that limit's stop
      counter, and for a refused prompt also the transcript.
    - Records the job's error incident.

  Args:
    jdir: Job bundle directory.
    stdout: The output the last session produced before it ended.
    stalled: Whether every re-spawn stalled.
    timed_out: Whether the session was killed at its time limit.
    max_budget_usd: The spend limit the session ran under, or None when none is known.
    limit_sec: The time limit the session ran under, in seconds.
    stall_detail: The error message of a job whose every re-spawn stalled.
    prompt_account: The description of the first message's size, for a session refused over its length.

  Returns:
    True when the session did not finish and its error was recorded, False for a session that finished.
  """
  # a stop at the spend limit is judged first, so a stall never hides it
  if _record_budget_stop(jdir, max_budget_usd, stdout):
    return True

  # the same input would make the same prompt, so a refused one closes the job for good; an answer finished before
  # the refusal stands
  if _is_prompt_refused(stdout) and not _has_finished_response(jdir):
    _persist_transcript(jdir, stdout)
    _write_error(jdir, JobErrorCategory.LOGICAL, _REFUSED_PROMPT_FAULT.format(
      reason = SessionResultFrame.PROMPT_TOO_LONG, account = prompt_account,
    ))
    return True

  # guard: a session that finished on its own is not recorded here
  if not stalled and not timed_out:
    return False

  # every re-spawn stalled: the stall detail is a transient error
  if not timed_out:
    _write_error(jdir, JobErrorCategory.TRANSIENT, stall_detail)
    return True

  # the transcript shows how far the session got; the error names the limit, and the time-limit budget decides
  # the retry
  _persist_transcript(jdir, stdout)
  budget = ( JobArtifact.TIME_LIMIT_STOPS, DaemonKey.TIME_LIMIT_MAX_RETRIES, _TIME_LIMIT_RETRIES_DEFAULT )
  _write_error(jdir, JobErrorCategory.TRANSIENT, f"{_SESSION_TIME_LIMIT_MESSAGE} of {limit_sec}s", budget = budget)
  return True


def _has_finished_response(jdir: Path) -> bool:
  """
  Tell whether the job's `response.json` already holds a final answer that is not an error.

  Args:
    jdir: Job bundle directory.

  Returns:
    True when the response carries at least one outcome token and none of them is `error`.
  """
  tokens = outcome_tokens(read_response(jdir))
  return bool(tokens) and JobOutcome.ERROR not in tokens


def _is_result_frame(line: str) -> bool:
  """
  Tell whether one stream-json line is the result frame a session prints when its turn ends.

  Args:
    line: One line of the session's stdout.

  Returns:
    True for a JSON object whose `type` is `result`; any other line, a malformed one included, is not.
  """
  try:
    frame = json.loads(line)
  except ValueError:
    return False
  return isinstance(frame, dict) and frame.get(SessionResultFrame.TYPE) == SessionResultFrame.RESULT


def _spawn_within_deadline(argv: list[str],
                           *,
                           prompt: str,
                           env: dict,
                           cwd: Path,
                           idle_timeout_sec: float,
                           deadline: float,
                           finished: Callable[[], bool] | None = None,
                           launch_window_sec: float | None = None,
                           launch_held: Callable[[], str | None] | None = None,
                           on_line: Callable[[str], None] | None = None) -> tuple[int, str, str, bool, bool]:
  """
  Run one spawn under the idle watchdog and its deadline, reporting a kill at the deadline as a result.

  A deadline that has already passed starts no session: the run is reported as killed at its deadline, with exit
  code -1 and empty output.

  Args:
    argv: Full command line for the `claude -p` spawn.
    prompt: The session's first message, given to the process on standard input.
    env: Environment variables passed to the spawned process.
    cwd: Working directory the spawn runs inside.
    idle_timeout_sec: Seconds of stdout silence tolerated before the spawn is treated as stalled.
    deadline: The `time.monotonic()` moment past which the spawn is killed.
    finished: Check asked at each result frame of the session; when it holds, the session is ended there.
    launch_window_sec: Seconds the spawn may stay without its first stdout line before `launch_held` is asked, or
      None for no launch check.
    launch_held: Probe asked once when that window passes in silence, or None for none; an account it returns kills
      the spawn and ends the run as held, None leaves the spawn running.
    on_line: Called with each stdout line of the spawn as it arrives, or None.

  Returns:
    Tuple of the exit code (-1 for a spawn killed at its deadline, 0 for one killed there with its answer finished),
    captured stdout, captured stderr, whether the spawn stalled, and whether it was killed at its deadline with no
    finished answer.

  Raises:
    OSError: When the spawn cannot be started.
    _SessionLaunchHeldError: When the launch probe found the spawn's launch held; the spawn has been killed.
  """
  # guard: the work before the spawn used up the whole limit — no session is started, the run counts as timed out
  if time.monotonic() >= deadline:
    return -1, "", "", False, True

  # the session runs under the idle watchdog until it ends, stalls or reaches the deadline
  try:
    returncode, stdout, stderr, stalled = _spawn_with_idle_watchdog(
      argv, prompt = prompt, env = env, cwd = cwd, idle_timeout_sec = idle_timeout_sec, deadline = deadline,
      finished = finished,
      launch_window_sec = launch_window_sec, launch_held = launch_held,
      **({} if on_line is None else { "on_line": on_line }),
    )
  # a session past its limit was killed; its output so far is the run's output, and an answer it had already
  # finished stands as a clean exit
  except _SessionTimeLimitError as error:
    if finished is not None and finished():
      return 0, error.stdout, error.stderr, False, False
    return -1, error.stdout, error.stderr, False, True

  # the spawn ended on its own or stalled
  return returncode, stdout, stderr, stalled, False


def _run_session(repo: Path, expert_name: str, jdir: Path, argv: list[str], *, prompt: str, env: dict,
                 cwd: Path, idle_timeout_sec: float, deadline: float,
                 attempts: int, on_line: Callable[[str], None] | None = None) -> tuple[int, str, str, bool, bool]:
  """
  Run one session of a claimed job, reporting a launch the host holds as a fault of the environment.

  A session that prints no stdout line within the launch window is checked once for a hold on its launch; a hold
  is the host's fault, not the job's, so the job goes back to the queue as if it had never been claimed.

  Notes:
    - On a held launch, opens an error-ledger incident keyed on the checkout, removes the job's claim marker and
      claim head, and restores the job's attempt count to its value before this claim.
    - A session that printed output closes an open held-launch incident of the checkout.

  Args:
    repo: Repository root the job belongs to.
    expert_name: Name of the expert the job runs for.
    jdir: Job directory of the claimed job.
    argv: Full command line for the `claude -p` spawn.
    prompt: The session's first message, given to the process on standard input.
    env: Environment variables passed to the spawned process.
    cwd: Working directory the spawn runs inside.
    idle_timeout_sec: Seconds of stdout silence tolerated before the spawn is treated as stalled.
    deadline: The `time.monotonic()` moment past which the spawn is killed.
    attempts: The job's attempt count before this claim.
    on_line: Called with each stdout line of the session as it arrives, or None.

  Returns:
    The run as the deadline-bounded spawn reports it: exit code, stdout, stderr, whether it stalled, and whether it
    was killed at its deadline.

  Raises:
    OSError: When the spawn cannot be started.
    _PumpEnvironmentError: When the host held the session at its launch; the job is back in the queue.
  """

  # Domain(runtime.job-execution):
  # # A session launch the host holds
  # The host can hold a fresh expert session at its launch, so that it prints nothing at all. On macOS a freshly
  # updated expert binary carries the quarantine attribute until it is allowed to run, and the attribute holds
  # every new session of that binary. A session that prints nothing for its first two minutes may be such a
  # held one, and the runtime then checks once whether the binary carries the attribute. When it does, the
  # session is stopped at once, without waiting for the idle window or the session time limit, because every
  # further session would be held the same way. The fault is the host's, not the job's: the problem is recorded
  # as one open incident of the checkout in the error ledger, however many sessions it holds, and the job goes
  # back to the queue with its attempt unspent, as for a missing binary, while the routine that runs jobs fails
  # for that call. When the binary carries no such attribute, or the host cannot tell, the session is left to
  # run on as before, under the idle window and the time limit. The first session that prints output again
  # shows the launch is no longer held, and it closes the incident.

  # the session runs under the launch probe, the idle watchdog and the job's one deadline
  try:
    run = _spawn_within_deadline(
      argv, prompt = prompt, env = env, cwd = cwd, idle_timeout_sec = idle_timeout_sec, deadline = deadline,
      finished = lambda: _has_finished_response(jdir), launch_window_sec = _LAUNCH_WINDOW_SEC,
      # waiver: environment-variable name, not a domain key
      launch_held = functools.partial(_find_launch_quarantine, argv[0], env.get("PATH")), on_line = on_line,
    )
  except _SessionLaunchHeldError as error:
    # the host holds every new session of this binary, so the fault is the host's and would fail every job the
    # same way: the problem goes to the ledger, the claim is undone as for a missing binary, and the job goes
    # back to the queue
    _open_launch_incident(repo, expert_name, jdir, error.detail)
    (jdir / JobMarker.PID).unlink(missing_ok = True)
    (jdir / JobArtifact.CLAIM_HEAD).unlink(missing_ok = True)
    (jdir / JobArtifact.ATTEMPTS).write_text(f"{attempts}\n", encoding = "utf-8")
    raise _PumpEnvironmentError(f"expert session launch held: {error.detail}") from error

  # a session that printed anything has launched, so a held launch recorded earlier is over
  if run[1]:
    _close_launch_incident(repo)
  return run


def _find_launch_quarantine(binary: str, path: str | None) -> str | None:
  """
  Report whether the expert binary carries the macOS quarantine attribute that holds its launch.

  Notes:
    - Runs the host's attribute reader as a subprocess, bounded by a timeout.

  Args:
    binary: The binary the session is spawned with, as it stands first on its command line.
    path: The `PATH` the binary is looked up on, or None for the process's own.

  Returns:
    An account naming the resolved binary and the attribute when the binary carries it; None when it does not, when
    the binary or the attribute reader cannot be found, or when the read fails.
  """
  # guard: a binary that cannot be found has nothing to read the attribute from
  found = shutil.which(binary, path = path)
  if found is None:
    return None
  resolved = os.path.realpath(found)

  # guard: a host without the attribute reader, any host but macOS, has no quarantine to hold a launch
  reader = shutil.which(_XATTR_TOOL)
  if reader is None:
    return None

  # the reader exits zero only when the binary carries the attribute
  try:
    run = subprocess.run(
      # waiver: the `xattr` print flag, not a domain token
      [ reader, "-p", _QUARANTINE_ATTR, resolved ],
      capture_output = True, text = True, check = False, timeout = _XATTR_TIMEOUT_SEC,
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    )
  except (OSError, subprocess.SubprocessError):
    return None

  # guard: the binary carries no quarantine attribute
  if run.returncode != 0:
    return None
  return (
    f"expert binary {resolved} carries {_QUARANTINE_ATTR}; macOS holds every new session of it at launch until "
    "the binary is allowed to run"
  )


def _open_launch_incident(repo: Path, expert_name: str, jdir: Path, detail: str) -> None:
  """
  Open the checkout's error-ledger incident for an expert session whose launch the host held.

  Repeated held launches of one checkout fold into a single incident.

  Notes:
    - Appends an opened event to the checkout's error ledger.

  Args:
    repo: Repository root whose error ledger receives the incident.
    expert_name: Name of the expert whose session was held.
    jdir: Job directory of the held session.
    detail: What holds the launch.
  """
  # the incident is keyed on the checkout, so every held launch folds into one
  error_ledger.record(repo, {
    IncidentKey.INCIDENT: _LAUNCH_INCIDENT.format(repo.name), IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.DAEMON_ERROR, IncidentKey.CAUSE: _LAUNCH_QUARANTINED_CAUSE,
    IncidentKey.SEVERITY: IncidentSeverity.CRIT, IncidentKey.ACTOR: IncidentActor.PUMP,
    IncidentKey.EXPERT: expert_name, IncidentKey.JOB_ID: jdir.name, IncidentKey.DETAIL: detail,
  })


def _close_launch_incident(repo: Path) -> None:
  """
  Close the checkout's held-launch incident when one is open.

  Notes:
    - Reads the checkout's error ledger and appends a resolved event only when the incident is open.
    - A ledger that cannot be read leaves the incident as it is and raises nothing.

  Args:
    repo: Repository root whose error ledger holds the incident.
  """
  key = _LAUNCH_INCIDENT.format(repo.name)

  # guard: a ledger that cannot be read leaves the incident as it is, since reporting never breaks the work
  try:
    rows = error_ledger.read_incidents(repo, state = IncidentState.OPEN)
  except (OSError, ValueError):
    return

  # guard: no open incident, so a session that launched writes nothing
  if not any(row.get(IncidentKey.INCIDENT) == key for row in rows):
    return

  # a session launched again, so the incident closes
  error_ledger.resolve(repo, key, resolution = _LAUNCH_RESOLUTION)


def _report_side_failure(repo: Path, cause: str, detail: str) -> None:
  """
  Open, or add to, the checkout's incident for a bookkeeping step of the pump that failed while the work went on.

  Notes:
    - Appends an opened `daemon_error` event of severity `warn` to the checkout's error ledger; repeated failures
      of one step, for a step kept per provider of one provider, fold into one incident.

  Args:
    repo: Repository root whose error ledger receives the incident.
    cause: The step's stable cause, followed by `/` and the provider's name for a step kept per provider.
    detail: What failed this time.
  """

  # Domain(runtime.incidents):
  # # A failed bookkeeping step of the pump
  # The pump keeps records beside the work it runs: the job log the metrics read, the token log, a job's
  # transcript, its temporary directory, the uncommitted work of a stopped session, the rate-limit record and
  # the cleaned local settings. When one of these steps fails, the job itself goes on, so the failure is a
  # warning rather than a job error. Each step has one incident per checkout, and repeated failures of the
  # step fold into it. The incident closes the next time the same step succeeds. What concerns one provider, its
  # uncounted spend or settings that let nobody judge it, has an incident per provider, so one provider's success
  # never closes another's failure.

  # the incident is keyed on the checkout and the step, so repeated failures fold into one
  # a step kept per provider carries its name after the cause, which stays the same for all of them
  error_ledger.record(repo, {
    IncidentKey.INCIDENT: _SIDE_INCIDENT.format(repo.name, cause), IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.DAEMON_ERROR, IncidentKey.CAUSE: cause.partition("/")[0],
    IncidentKey.SEVERITY: IncidentSeverity.WARN, IncidentKey.ACTOR: IncidentActor.PUMP, IncidentKey.DETAIL: detail,
  })


def _close_side_failure(repo: Path, cause: str) -> None:
  """
  Close the checkout's incident for a bookkeeping step of the pump once the step succeeded again.

  Notes:
    - Appends a resolved event only when the incident is open; a ledger that cannot be read closes nothing.

  Args:
    repo: Repository root whose error ledger holds the incident.
    cause: The step's stable cause, followed by `/` and the provider's name for a step kept per provider.
  """
  error_ledger.resolve_if_open(repo, _SIDE_INCIDENT.format(repo.name, cause),
                               resolution = IncidentResolution.AUTO_RECOVERED)


def _capture_tokens(repo: Path, expert_name: str, stdout: str) -> None:
  """
  Append a finished run's token usage to the runtime token log, reporting a failed capture to the error ledger.

  Args:
    repo: Repository root whose log directory receives the record.
    expert_name: Name of the expert whose run is counted.
    stdout: The run's captured stream-json output.
  """
  try:
    usage = _extract_usage(stdout)
    if usage is not None:
      _append_tokens_log(repo, expert_name, usage)
  except Exception as error:  # pragma: no cover — defensive
    sys.stderr.write(f"token capture failed: {error}\n")
    _report_side_failure(repo, _TOKEN_LOG_CAUSE, str(error))
  else:
    _close_side_failure(repo, _TOKEN_LOG_CAUSE)


def _persist_transcript(jdir: Path, stdout: str) -> None:
  """
  Write a run's transcript into its job bundle, reporting a failed write on stderr instead of raising.

  Args:
    jdir: Job bundle directory the transcript is written into.
    stdout: The run's captured stream-json output.
  """
  # waiver: inline numeric literal — the depth of a job bundle below the repo root, fixed by the queue layout
  repo = jdir.parents[3]
  try:
    (jdir / JobArtifact.TRANSCRIPT).write_text(stdout or "", encoding = "utf-8")
  except Exception as error:  # pragma: no cover — defensive
    sys.stderr.write(f"transcript write failed: {error}\n")
    _report_side_failure(repo, _TRANSCRIPT_CAUSE, f"{jdir.parent.name}/{jdir.name}: {error}")
  else:
    _close_side_failure(repo, _TRANSCRIPT_CAUSE)


def _pipe_reader(stream: IO[str], tag: str, out_q: queue.Queue) -> None:
  """
  Drain one text pipe line-by-line into a shared queue, then post an EOF sentinel.

  Args:
    stream: Text-mode pipe supplying the lines to forward.
    tag: Label attached to each queued line and to the EOF sentinel, identifying the source pipe.
    out_q: Queue receiving `(tag, line)` pairs; a final `(tag, None)` pair marks pipe closure.
  """
  try:
    # waiver: sentinel-terminated readline loop is the stdlib idiom for line streaming
    for line in iter(stream.readline, ""):
      out_q.put((tag, line))
  finally:
    out_q.put((tag, None))

    # best-effort close — the child owns the write end and may already be gone
    try:
      stream.close()
    except OSError:
      pass


def _kill_process_group(proc: subprocess.Popen) -> None:
  """
  Terminate a spawned expert's process group, escalating SIGTERM to SIGKILL.

  Args:
    proc: Process handle for the spawned expert whose process group is being torn down.
  """
  # guard: process already reaped — nothing to signal
  if proc.poll() is not None:
    return
  try:
    pgid = os.getpgid(proc.pid)
  except ProcessLookupError:
    return
  try:
    os.killpg(pgid, signal.SIGTERM)
  except ProcessLookupError:
    return
  try:
    proc.wait(timeout = spawn_teardown.KILL_GRACE_SEC)
    return
  except subprocess.TimeoutExpired:
    pass

  # SIGTERM ignored within the grace window — force-kill the whole group
  try:
    os.killpg(pgid, signal.SIGKILL)
  except ProcessLookupError:
    pass


def _spawn_with_idle_watchdog(argv: list[str],
                              *,
                              prompt: str,
                              env: dict,
                              cwd: Path,
                              idle_timeout_sec: float,
                              deadline: float | None = None,
                              finished: Callable[[], bool] | None = None,
                              launch_window_sec: float | None = None,
                              launch_held: Callable[[], str | None] | None = None,
                              on_line: Callable[[str], None] | None = None) -> tuple[int, str, str, bool]:
  """
  Run a `claude -p` spawn under an idle-stdout watchdog and an optional deadline.

  Kills the spawn's process group and reports a stall instead of waiting indefinitely when
  no stdout output arrives within the idle window. A spawn still running at the deadline is killed the same way
  and reported through `_SessionTimeLimitError` with the output it produced. A spawn at its deadline is always
  reported as the time limit, never as a stall, even when it is also past the idle window.

  A spawn that prints no stdout line within the launch window gets the launch probe asked once; an account from the
  probe ends the spawn at once, with its process group killed, instead of at the idle window.

  Args:
    argv: Full command line for the `claude -p` spawn.
    prompt: The session's first message, given to the process on standard input.
    env: Environment variables passed to the spawned process.
    cwd: Working directory the spawn runs inside.
    idle_timeout_sec: Seconds of stdout silence tolerated before the spawn is treated as stalled.
    deadline: The `time.monotonic()` moment past which the spawn is killed, or None for no deadline.
    finished: Check asked at each result frame of the session, or None for none; when it holds, the spawn's
      process group is killed there and the run is reported as a clean exit.
    launch_window_sec: Seconds the spawn may stay without its first stdout line before `launch_held` is asked, or
      None for no launch check.
    launch_held: Probe asked once when the launch window passes with no stdout line, or None for none; an account it
      returns kills the spawn's process group and ends the run as held, None leaves the spawn running.
    on_line: Called with each stdout line of the spawn as it arrives, or None.

  Returns:
    Tuple of the process exit code (0 for a session ended at a result frame whose answer was finished), captured
    stdout, captured stderr, and whether the spawn was killed for going idle on stdout past `idle_timeout_sec`.

  Raises:
    OSError: When the spawn cannot be started, including when its first message cannot be written for it.
    _SessionTimeLimitError: When the spawn is still running at `deadline`; its process group has been killed.
    _SessionLaunchHeldError: When the launch probe found the spawn's launch held; its process group has been killed.
  """

  # Domain(runtime.job-execution):
  # # Ending a session whose answer is final
  # A session does not always exit when its work is done: it can end its turn and then linger,
  # waiting on background tasks it started. When a turn ends and the job's answer is already
  # finished, the work is complete and nothing the session still waits on can change it, so the
  # runtime ends the session at once together with everything it started, background tasks
  # included, instead of waiting for it to exit, and the run counts as a clean finish. A turn that
  # ends without a finished answer is not an end of the work: the session is left to run on.

  # Decision: the message is a file the process reads as its standard input, not a pipe the pump writes into — a
  # pipe blocks its writer when the process does not read, and breaks when the process exits first.

  # start_new_session gives the spawn its own process group, so a stall can be torn down
  # with os.killpg without signalling the pump itself.
  # the message is written whole and rewound, and the process keeps its own handle on it past this block
  with tempfile.TemporaryFile() as message:
    # waiver: stdlib encode-error mode, not a domain constant
    message.write(prompt.encode("utf-8", "replace"))
    message.seek(0)

    # the session starts with the message as its standard input
    # waiver: the process must outlive this call's local scope while its pipes are polled
    # from reader threads below — a `with` block would tie its lifetime to this statement
    proc = subprocess.Popen(  # pylint: disable=consider-using-with
      argv, env = env, cwd = str(cwd),
      stdin = message, stdout = subprocess.PIPE, stderr = subprocess.PIPE,
      text = True, start_new_session = True, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    )
  line_q: queue.Queue = queue.Queue()

  # both pipes are drained on daemon threads so a full OS buffer can never deadlock the
  # read loop; the idle timer is measured on stdout only (the model's event stream).
  readers = [
    threading.Thread(target = _pipe_reader, args = (proc.stdout, "out", line_q), daemon = True),
    threading.Thread(target = _pipe_reader, args = (proc.stderr, "err", line_q), daemon = True),
  ]
  for reader in readers:
    reader.start()

  # watchdog state: stdout alone drives the idle timer, stderr only accumulates
  out_parts: list[str] = []
  err_parts: list[str] = []
  eof = { "out": False, "err": False }
  stalled = False
  last_out = time.monotonic()
  # the launch probe is asked at most once, and only while no stdout line has arrived
  launch_by = None if launch_window_sec is None or launch_held is None else last_out + launch_window_sec
  try:
    # waiver: "out"/"err" are the two fixed pipe tags used as out_q/eof dict keys — an
    # Enum would only indirect the same two literals already introduced above
    while not (eof["out"] and eof["err"]):
      idle = time.monotonic() - last_out

      # a session still running at its deadline is torn down like a stalled one and reported with its output;
      # checked first, so a stall that coincides with the deadline never earns a fresh spawn
      if deadline is not None and time.monotonic() >= deadline:
        _kill_process_group(proc)
        proc.wait()
        raise _SessionTimeLimitError(stdout = "".join(out_parts), stderr = "".join(err_parts))

      # a spawn silent since its start past the launch window may be held by the host: the probe is asked once,
      # and an account from it ends the spawn at once instead of at the idle window
      if launch_by is not None and launch_held is not None and not out_parts and time.monotonic() >= launch_by:
        launch_by = None
        held = launch_held()
        if held is not None:
          _kill_process_group(proc)
          proc.wait()
          raise _SessionLaunchHeldError(detail = held, stdout = "".join(out_parts), stderr = "".join(err_parts))

      # stdout silent past the idle window while still open is a freeze
      # waiver: see the "out"/"err" waiver above the enclosing while-loop
      if not eof["out"] and idle >= idle_timeout_sec:
        stalled = True
        break

      # the poll wakes for whichever comes first: the idle window, the deadline, the launch window while the spawn is
      # still silent, or the poll interval
      remaining = idle_timeout_sec - idle if deadline is None else min(idle_timeout_sec - idle,
                                                                       deadline - time.monotonic())
      if launch_by is not None:
        remaining = min(remaining, launch_by - time.monotonic())
      # waiver: 0.05s is a floor so the poll interval never rounds down to a busy-loop
      poll = max(0.05, min(_WATCHDOG_POLL_SEC, remaining))
      try:
        tag, line = line_q.get(timeout = poll)
      except queue.Empty:
        continue

      # an EOF sentinel marks one pipe as drained
      if line is None:
        eof[tag] = True
        continue
      # waiver: see the "out"/"err" waiver above the enclosing while-loop
      if tag == "out":
        out_parts.append(line)
        if on_line is not None:
          on_line(line)
        last_out = time.monotonic()
        # a spawn that printed has launched, so the launch window no longer bounds the poll
        launch_by = None

        # a turn that ended with its answer already final ends the session here: whatever it still waits on,
        # background tasks included, goes with its process group
        if finished is not None and _is_result_frame(line) and finished():
          _kill_process_group(proc)
          proc.wait()
          return 0, "".join(out_parts), "".join(err_parts), False
      else:
        err_parts.append(line)

    # a stall means the child is wedged — tear down its group before reaping
    if stalled:
      _kill_process_group(proc)
  except BaseException:
    # any unexpected exit must not leave the spawn's group alive.
    _kill_process_group(proc)
    raise
  return proc.wait(), "".join(out_parts), "".join(err_parts), stalled


def _extract_response_from_stdout(stdout: str) -> dict | None:
  """
  Recover a response.json payload from the agent's stream-json transcript.

  Serves as a fallback when the agent process exits cleanly (`rc == 0`) but its `response.json` is
  missing or carries no usable outcome.

  The recovered payload is the JSON object with an `outcome` field found in the agent's assistant
  text, with the most recently emitted text preferred. None means nothing recoverable was found.

  Args:
    stdout: Raw stdout produced by a `claude -p --output-format stream-json`
      invocation.

  Returns:
    The parsed response payload as a dict, or None when no JSON object
    with an `outcome` field can be recovered from any assistant text.
  """

  # Decision: recover the response from the transcript, not treat a missing file as a transient error — an
  # agent sometimes narrates its outcome in its final message instead of writing the response file, and
  # re-dispatching the job would only repeat that roll until a run happens to write it.

  # guard: empty / whitespace-only stdout has no frames to walk
  if not stdout or not stdout.strip():
    return None
  texts: list[str] = []
  for line in stdout.splitlines():
    # waiver: the loop variable is deliberately rebound — each line is normalised in place before use
    line = line.strip()  # noqa: PLW2901

    # guard: blank line between stream frames
    if not line:
      continue
    try:
      frame = json.loads(line)
    except json.JSONDecodeError:
      continue

    # guard: frame must be a JSON object to carry assistant content
    # waiver: external Claude Code stream-json field name, not an internal key
    if not isinstance(frame, dict) or frame.get("type") != "assistant":
      continue
    # waiver: external Claude Code stream-json field name, not an internal key
    msg = frame.get("message", {})

    # guard: malformed assistant frame (missing message dict)
    if not isinstance(msg, dict):
      continue
    # waiver: external Claude Code stream-json field name, not an internal key
    content = msg.get("content", [])

    # guard: content is expected to be a list of typed blocks
    if not isinstance(content, list):
      continue
    for block in content:
      # waiver: external Claude Code stream-json field name, not an internal key
      if isinstance(block, dict) and block.get("type") == "text":
        # waiver: external Claude Code stream-json field name, not an internal key
        text = block.get("text", "")
        if isinstance(text, str) and text:
          texts.append(text)

  # guard: no assistant text frames in the transcript
  if not texts:
    return None
  decoder = json.JSONDecoder()

  # search last-emitted text first; LLMs typically describe outcome in final reply.
  for text in reversed(texts):
    idx = 0
    while idx < len(text):
      # a decode attempt starts only at an object-opening character
      if text[idx] != "{":
        idx += 1
        continue
      try:
        obj, _end = decoder.raw_decode(text, idx)
      except json.JSONDecodeError:
        idx += 1
        continue
      if isinstance(obj, dict) and JobResponseKey.OUTCOME in obj:
        return obj
      idx += 1
  return None


def _extract_usage(stdout: str) -> dict | None:
  """
  Extract token-usage totals from a `claude -p` stdout buffer.

  Reports the model that answered and the run's final token totals, whether stdout is a stream
  of frames or a single JSON object.

  Args:
    stdout: Raw stdout produced by a `claude -p --output-format stream-json` invocation.

  Returns:
    A dict with keys `model`, `input_tokens`, `output_tokens`, `cache_read`, and `cache_write`,
    or None when no parseable usage frame is present.
  """
  # guard: empty or whitespace-only stdout has no frames to parse
  if not stdout or not stdout.strip():
    return None

  # defaults that survive a buffer carrying frames but no usage
  model = "unknown"
  final_usage: dict | None = None

  # try line-by-line first (stream-json), then whole-buffer (single json).
  candidates: list[str] = []
  for line in stdout.splitlines():
    # waiver: the loop variable is deliberately rebound — each line is normalised in place before use
    line = line.strip()  # noqa: PLW2901
    if line:
      candidates.append(line)

  # guard: nothing non-empty in stdout to parse
  if not candidates:
    return None

  # keep the last model seen and the final result frame's usage
  parsed_any = False
  for raw in candidates:
    try:
      frame = json.loads(raw)
    except json.JSONDecodeError:
      continue
    parsed_any = True

    # guard: frame must be a JSON object to carry usage/model
    if not isinstance(frame, dict):
      continue
    # waiver: external Claude Code stream-json field name, not an internal key
    msg = frame.get("message")
    # waiver: external Claude Code stream-json field name, not an internal key
    if isinstance(msg, dict) and msg.get("model"):
      # waiver: external Claude Code stream-json field name, not an internal key
      model = str(msg["model"])
    # waiver: external Claude Code stream-json field name, not an internal key
    if frame.get("type") == "result" and isinstance(frame.get("usage"), dict):
      # waiver: external Claude Code stream-json field name, not an internal key
      final_usage = frame["usage"]

  # fallback: stdout was a single JSON object (whole buffer parses).
  if final_usage is None and not parsed_any:
    try:
      frame = json.loads(stdout)
      # waiver: external Claude Code stream-json field name, not an internal key
      if isinstance(frame, dict) and isinstance(frame.get("usage"), dict):
        # waiver: external Claude Code stream-json field name, not an internal key
        final_usage = frame["usage"]
    except json.JSONDecodeError:
      return None

  # guard: no usage frame found in either parsing strategy
  if final_usage is None:
    return None

  # normalize the provider's usage frame into the flat record the tokens log stores
  return {
    "model": model,
    # waiver: external Anthropic usage field name, not an internal key
    "input_tokens": int(final_usage.get("input_tokens", 0) or 0),
    # waiver: external Anthropic usage field name, not an internal key
    "output_tokens": int(final_usage.get("output_tokens", 0) or 0),
    # waiver: external Anthropic usage field name, not an internal key
    "cache_read": int(final_usage.get("cache_read_input_tokens", 0) or 0),
    # waiver: external Anthropic usage field name, not an internal key
    "cache_write": int(final_usage.get("cache_creation_input_tokens", 0) or 0),
  }


def _append_tokens_log(repo: Path, expert_name: str, usage: dict) -> None:
  """
  Append a single token-usage record to the runtime tokens log.

  The record is written under `.logs/lazy-core/runtime/tokens.jsonl` as a JSON line.
  The routine label is fixed to `expert-pump` because token capture is internal to
  the pump — only routines that actually invoke `claude -p` produce these records.

  Args:
    repo: Repository root whose log directory receives the record.
    expert_name: Name of the expert that produced the usage.
    usage: Usage dict as returned by `_extract_usage`.
  """
  # waiver: filesystem path idiom, not a domain constant
  log_dir = repo / ".logs/lazy-core/runtime"
  log_dir.mkdir(parents = True, exist_ok = True)
  record = {
    "ts": time.time(),
    "routine": "expert-pump",
    "expert": expert_name,
    **usage,
  }
  # waiver: filesystem path and stdlib open-mode idioms, not domain constants
  with (log_dir / "tokens.jsonl").open("a", encoding = "utf-8") as handle:
    handle.write(json.dumps(record) + "\n")


def _append_stream_stall_log(repo: Path, expert_name: str, jdir: Path, attempt: int, idle_sec: float) -> None:
  """
  Append a single stream-idle-stall record to the runtime log.

  Args:
    repo: Repository root whose log directory receives the record.
    expert_name: Name of the expert whose spawn stalled.
    jdir: Path to the job directory being processed when the stall occurred.
    attempt: One-based count of the spawn attempt that stalled.
    idle_sec: Seconds of stdout silence that triggered the stall.
  """
  # waiver: filesystem path idiom, not a domain constant
  log_dir = repo / ".logs/lazy-core/runtime"
  log_dir.mkdir(parents = True, exist_ok = True)
  record = {
    "ts": time.time(),
    "routine": "expert-pump",
    "expert": expert_name,
    "job_id": jdir.name,
    "attempt": attempt,
    "idle_sec": idle_sec,
  }
  # waiver: filesystem path and stdlib open-mode idioms, not domain constants
  with (log_dir / "stream-stalls.jsonl").open("a", encoding = "utf-8") as handle:
    handle.write(json.dumps(record) + "\n")


def _classify_finished(jdir: Path) -> str:
  """
  Classify a DONE-marked job directory into its job-log outcome token.

  Args:
    jdir: Path to the job directory carrying a DONE marker.

  Returns:
    `JobLogOutcome.DONE` when `response.json` reports a finished outcome,
    `JobLogOutcome.DEFERRED` when it reports postponed work, and
    `JobLogOutcome.FAILED` otherwise — including when the response is missing,
    malformed, or omits its outcome.
  """
  # the job log feeds the dashboard counters, so an unproven success is logged as a
  # failure and postponed work gets its own bucket instead of hiding inside done
  status = classify_response(read_response(jdir))
  if status == JobStatus.DEFERRED:
    return JobLogOutcome.DEFERRED
  return JobLogOutcome.DONE if status == JobStatus.DONE else JobLogOutcome.FAILED


def _append_jobs_log(repo: Path,
                     expert_name: str,
                     job_id: str,
                     outcome: str,
                     *,
                     duration_sec: float | None = None) -> None:
  """
  Append a single job-attempt record to the runtime job log.

  The record is written under `.logs/lazy-core/runtime/jobs.jsonl` as a JSON line.
  The metrics module folds these records into the per-expert job counters on scrape.
  Best-effort — a write failure is reported to stderr and never raised to the caller.

  Args:
    repo: Repository root whose log directory receives the record.
    expert_name: Name of the expert that owns the job.
    job_id: Identifier of the job directory the attempt ran in.
    outcome: One of the `JobLogOutcome` tokens.
    duration_sec: Wall-clock duration of the attempt, when the caller measured one.
  """
  record: dict = {
    "ts": time.time(),
    "expert": expert_name,
    "job_id": job_id,
    "outcome": outcome,
  }
  if duration_sec is not None:
    # waiver: external job-log JSON field name and millisecond rounding precision, not internal keys
    record["duration_sec"] = round(duration_sec, 3)
  try:
    # waiver: filesystem path idiom, not a domain constant
    log_dir = repo / ".logs/lazy-core/runtime"
    log_dir.mkdir(parents = True, exist_ok = True)
    # waiver: filesystem path idiom, not a domain constant
    # waiver: stdlib idiom, not a domain constant
    with (log_dir / "jobs.jsonl").open("a", encoding = "utf-8") as handle:
      handle.write(json.dumps(record) + "\n")
  except Exception as error:  # pragma: no cover — defensive
    sys.stderr.write(f"job log append failed: {error}\n")
    _report_side_failure(repo, _JOB_LOG_CAUSE, str(error))
  else:
    _close_side_failure(repo, _JOB_LOG_CAUSE)


def _log_job_attempt(repo: Path, expert_name: str, jdir: Path, started_monotonic: float) -> None:
  """
  Record the outcome of one job-processing attempt in the runtime job log.

  Classifies the job directory as it stands after the attempt: a CANCELLED marker maps to
  cancelled whatever else the directory carries; a DONE marker maps to done/failed via the
  response outcome; anything else is an attempt-level error that leaves the job queued for
  retry. Best-effort — a logging failure never affects the tick.

  Args:
    repo: Repository root whose log directory receives the record.
    expert_name: Name of the expert that owns the job.
    jdir: Path to the job directory the attempt ran in.
    started_monotonic: `time.monotonic()` timestamp taken just before the attempt.
  """
  try:
    outcome = JobLogOutcome.ERROR
    if (jdir / JobMarker.CANCELLED).exists():
      outcome = JobLogOutcome.CANCELLED
    elif (jdir / JobMarker.DONE).exists():
      outcome = _classify_finished(jdir)
    _append_jobs_log(
      repo, expert_name, jdir.name, outcome,
      duration_sec = time.monotonic() - started_monotonic,
    )
  except Exception as error:  # pragma: no cover — defensive
    sys.stderr.write(f"job log append failed: {error}\n")
    _report_side_failure(repo, _JOB_LOG_CAUSE, str(error))


def _reject_response(jdir: Path, message: str) -> None:
  """
  Reject a finished attempt whose response violated the envelope.

  The first rejection of a bundle keeps the job queued: the unusable response is
  removed and the claim released so the job re-queues as though never claimed, and the
  reason is recorded beside the bundle so the next spawn is told what was wrong with the
  last one. A repeat rejection means the fault reproduces regardless of the run, so the
  job is failed for good through the same error path as any other logical failure and
  the incident is opened for an operator.

  Args:
    jdir: Path to the job directory whose attempt is being rejected.
    message: Human-readable reason handed back to the expert and recorded with
      the incident.
  """

  # Domain(runtime.job-execution):
  # # Envelope-violation retry policy
  # A response that violates the outcome envelope gets exactly one corrective re-spawn before
  # the job is failed for good. One retry is enough to separate an ordinary bad roll on a
  # single run from a fault the expert reproduces regardless of the run, and no amount of
  # further retrying would ever fix the second case — it would only spend more model calls
  # to fail the same way again.

  # the counter was bumped before this attempt started, so it counts attempts so far
  try:
    attempts = int((jdir / JobArtifact.ATTEMPTS).read_text(encoding = "utf-8").strip())
  except (OSError, ValueError):
    attempts = 0

  # guard: the retry budget is spent — a reproducing violation is the expert's contract,
  # not a bad roll, and another spawn would only burn a model call to fail identically
  if attempts > _ENVELOPE_RETRY_LIMIT:
    _write_error(jdir, JobErrorCategory.LOGICAL, message)
    return

  # the rejection is recorded for the corrective prompt of the next attempt
  # waiver: per-attempt rejection record read back by the prompt composer, not a shared key
  (jdir / JobArtifact.ERROR_JSON).write_text(json.dumps({
    JobResponseKey.CATEGORY: JobErrorCategory.LOGICAL,
    JobResponseKey.MESSAGE: message,
    "attempt": attempts,
  }, indent = 2), encoding = "utf-8")

  # drop the unusable payload and release the claim: READY survives without DONE,
  # so the next pump tick re-picks this same bundle
  (jdir / JobFile.RESPONSE).unlink(missing_ok = True)
  (jdir / JobMarker.PID).unlink(missing_ok = True)


def _load_daemon_count(jdir: Path, key: str, default: int) -> int:
  """
  Read one whole-number setting of the `daemon` section of the repository a job bundle belongs to.

  Args:
    jdir: Path to the job directory.
    key: The `daemon` key to read.
    default: The value when the key is absent.

  Returns:
    The configured number, or `default`.

  Raises:
    _DaemonSettingError: If the configured value is not a non-negative whole number; the message names the key.
  """
  # the repo root is fixed by the queue layout: <repo>/.experts/.jobs/<expert>/<job>
  # waiver: inline numeric literal — the depth of a job bundle below the repo root, fixed by the queue layout
  raw = load_section(jdir.parents[3] / SettingsFile.REL, SettingsKey.DAEMON).get(key, default)

  # guard: a count is a non-negative whole number; a bool is an int in Python but never a count
  if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
    raise _DaemonSettingError(f"{SettingsKey.DAEMON}.{key}: expected a non-negative whole number, got {raw!r}")

  # the checked count
  return raw


def _spend_retry_budget(jdir: Path, counter: str, limit: int) -> bool:
  """
  Count one more failure of a kind in the job's own counter file and report whether a retry is left.

  Every call advances the persisted counter — calling twice spends two units, so the caller invokes it exactly once
  per recorded failure.

  Args:
    jdir: Path to the job directory whose counter is read and advanced.
    counter: Name of the counter file inside the job directory.
    limit: The count of failures at which the job is closed instead of retried.

  Returns:
    True while the count stays below `limit`, False once it reaches it.
  """
  # read the persisted counter; a missing or garbled file restarts the budget from zero, which errs toward
  # retrying — the cap exists to stop storms, not to lose work
  path = jdir / counter
  try:
    count = int(path.read_text(encoding = "utf-8").strip())
  except (OSError, ValueError):
    count = 0
  count += 1
  path.write_text(f"{count}\n", encoding = "utf-8")

  # a retry is left while the failures stay below the limit
  return count < limit


def _spend_transient_budget(jdir: Path) -> bool:
  """
  Spend one unit of the job's transient-retry budget and report what remains.

  Every call advances the persisted counter — calling twice spends two units, so the
  caller invokes it exactly once per recorded transient failure.

  Args:
    jdir: Path to the job directory whose counter is read and advanced.

  Returns:
    True while the bundle's transient-error count stays below the configured budget
    (`daemon.transient_max_retries`, default 2), False once the budget is exhausted.

  Raises:
    _DaemonSettingError: If `daemon.transient_max_retries` is not a non-negative whole number.
  """

  # Domain(runtime.job-execution):
  # # Transient-failure retry budget
  # A transient failure — one caused by the environment rather than the work itself — is
  # allowed to recur a bounded number of times before a bundle is finally closed as failed.
  # Every recorded transient failure spends one unit of the budget regardless of what caused
  # it, so a bundle that keeps hitting different transient problems exhausts the same budget
  # as one hitting the same problem repeatedly; the count exists to stop a storm of retries,
  # not to distinguish one transient cause from another. A session stopped at its spend or time
  # limit is not such a failure: it spends a budget of its own and never this one. Neither does a
  # failure that an outage pause cures: the job waits for the outage to pass and spends nothing,
  # so the budget, two failures unless the daemon settings name another number, is left for
  # failures that waiting does not cure.

  # the configured budget counts failures: the one that reaches it closes the bundle
  return _spend_retry_budget(jdir, JobArtifact.TRANSIENT_ERRORS,
                             _load_daemon_count(jdir, DaemonKey.TRANSIENT_MAX_RETRIES, _TRANSIENT_BUDGET_DEFAULT))


def _write_error(jdir: Path, category: str, message: str, *, budget: tuple[str, str, int] | None = None) -> None:
  """
  Write an error outcome to the job, closing it unless a retry is still due.

  A transient failure with budget left releases the job's claim and leaves the bundle in the
  documented READY+ERROR state — `DONE` untouched, so dead-claimant reconciliation cannot
  finalize it while a retry is due — and the next pump tick retries it as an unclaimed job,
  until the bundle's transient budget (`daemon.transient_max_retries`) runs out and the job
  closes like any other error. A transient failure that names a budget of its own spends that
  budget instead, and once it runs out the job closes as a logical error. Every path records the
  ledger incident, at `info` severity while a retry is due.

  Notes:
    - Writes `response.json` into the bundle and advances the counter of the retry budget it spends.
    - Releases the claim of a job left for retry and marks every other job `DONE`.

  Args:
    jdir: Path to the job directory whose response.json is being written.
    category: Error category label persisted in the response payload.
    message: Human-readable error message persisted alongside the category.
    budget: The own retry budget of a transient failure, as its counter file, its `daemon` key holding the
      number of retries, and the number of retries when the key is absent; None for the transient budget.

  Raises:
    _DaemonSettingError: If the retry setting a transient failure spends is not a non-negative whole number; nothing
      is written then.
  """

  # Domain(runtime.job-execution):
  # # Spend-limit and time-limit retry budgets
  # A session stopped at its spend limit and a session stopped at its time limit are retried a
  # configured number of times each, every kind with a count of its own kept in the job's bundle:
  # by default no retry after a spend-limit stop and one retry after a time-limit stop. Such a stop
  # never spends the transient-failure budget, so a job that later fails transiently still has all
  # of it. A retried job goes back to the queue exactly as after a transient failure; a job whose
  # own budget is spent is closed as a logical failure, and the runtime keeps running.

  # the verdict comes first: a retry keeps the category, an exhausted own budget closes the job as logical
  if category != JobErrorCategory.TRANSIENT:
    retry = False
  elif budget is None:
    retry = _spend_transient_budget(jdir)
  else:
    counter, key, retries = budget
    retry = _spend_retry_budget(jdir, counter, _load_daemon_count(jdir, key, retries) + 1)
    category = category if retry else JobErrorCategory.LOGICAL

  # the response carries the error either way
  (jdir / JobFile.RESPONSE).write_text(json.dumps({
    JobResponseKey.OUTCOME: JobOutcome.ERROR,
    JobResponseKey.ERROR: { JobResponseKey.CATEGORY: category, JobResponseKey.MESSAGE: message },
  }, indent = 2), encoding = "utf-8")

  # a failure with a retry due stays claimable — READY+ERROR, no DONE; everything else closes the job
  if retry:
    # release the claim: with the dead claimant's PID gone the bundle is queued again, so the
    # dead-scan's "response present" reconciliation cannot finalize it out of its retry
    (jdir / JobMarker.PID).unlink(missing_ok = True)
    sys.stderr.write(
      f"transient error on {jdir.parent.name}/{jdir.name} — left queued for retry\n")
  else:
    (jdir / JobMarker.DONE).touch()

  # Domain(runtime.incidents):
  # # Severity of a job failure
  # A failed job is recorded as an incident whose level depends on whether the failure is final. A failure
  # with a retry due is `info`: the runtime queues the job again and handles it on its own. A failure that
  # closes the job is `error`, or `warn` when the sandbox refused the run, because that refusal is a matter
  # of access settings rather than of the job's work. A transient failure whose retries are spent closes the
  # job, so it is recorded as `error` like any other closed failure.

  # every path records the ledger incident: a transient failure with a retry due is still the runtime's to handle
  _record_job_error(jdir, category, message,
                    severity = IncidentSeverity.INFO if retry else _closed_job_severity(category))


def _record_reflected(repo: Path, expert: str, jdir: Path, cfg: dict, worktree_dir: Path | None) -> None:
  """
  Record a successful reflect job, so the weekly memory cleanup knows what state the notes were judged in.

  Notes:
    - A job of another kind, or a `reflect` job that did not succeed, records nothing.
    - A record that cannot be written costs one more cleaning, so it is reported to stderr and the job stays done.

  Args:
    repo: Repository root.
    expert: Expert name.
    jdir: Job bundle directory.
    cfg: The job's configuration.
    worktree_dir: The job's own worktree, or None for a job of the shared tree.
  """
  try:
    request = json.loads((jdir / JobFile.REQUEST).read_text(encoding = "utf-8"))

    # guard: another kind of job, or a reflect job that failed, says nothing about the notes
    if request.get(memory_state.KIND_KEY) != memory_state.REFLECT_KIND or not is_success(read_response(jdir)):
      return

    # a job queued before versions were recorded is judged by the versions of now
    versions = cfg.get(JobConfigKey.PLUGIN_VERSIONS) or memory_state.read_dependencies(repo, expert, cfg)
    memory_state.record_cleaned(repo, worktree_dir or repo, expert, versions)
  except (OSError, ValueError, AttributeError) as error:
    print(f"expert_pump: cleaning of {expert} memory not recorded: {error}", file = sys.stderr)


def _close_retried_incident(repo: Path, jdir: Path) -> None:
  """
  Close the incident a transient failure or a death of an earlier attempt left open, once a later one succeeded.

  Notes:
    - Resolves the job's open incident in the error ledger as recovered by a retry.
    - Writes nothing when the job's response reports no success, or when the job has no open incident for a
      transient failure or a death.

  Args:
    repo: Repository root whose error ledger holds the job's incident.
    jdir: Path to the finished job's directory.
  """

  # Domain(runtime.incidents):
  # # A successful retry closes the failure at once
  # A transient failure leaves the job queued for another attempt and its incident open. A job that died and was
  # then revived, by the hourly doctor or by the operator, gets another attempt too. When a later attempt
  # finishes with success, the failure or the death is over, so its incident closes in the same moment, recorded
  # as recovered by a retry, rather than when the job's folder is cleaned up days later. An incident whose last
  # record is a warning of the successful run itself is not a failure of an earlier attempt and stays open. The
  # operator may also revive a job whose death was already handed to them: reviving reopens the incident, and the
  # next success closes it like any other. A death handed to the operator stays with them only while its job is
  # not revived.

  # guard: only a run that reports success proves the retry worked
  if not is_success(read_response(jdir)):
    return
  key = f"job:{jdir.parent.name}/{jdir.name}"
  for row in error_ledger.read_incidents(repo, state = IncidentState.OPEN):
    # guard: an incident of another job is not this one
    if row.get(IncidentKey.INCIDENT) != key:
      continue

    # the failure of an earlier attempt is a transient one, or a death the job was revived from
    is_dead = row.get(IncidentKey.KIND) == IncidentKind.JOB_DEAD
    if is_dead or row.get(IncidentKey.CAUSE) == JobErrorCategory.TRANSIENT:
      error_ledger.resolve(repo, key, resolution = IncidentResolution.RETRIED_OK, kind = row.get(IncidentKey.KIND),
                           actor = IncidentActor.PUMP, expert = jdir.parent.name, job_id = jdir.name)
      return


def _closed_job_severity(category: str) -> str:
  """
  Return the severity of the incident a job closed with a failure records.

  Args:
    category: The failure's error category.

  Returns:
    `warn` for a run the sandbox refused, `error` for any other closed failure.
  """
  return IncidentSeverity.WARN if category == JobErrorCategory.SANDBOX_DENIED else IncidentSeverity.ERROR


def _record_closed_failure(jdir: Path) -> None:
  """
  Open a job-error incident for a finished job whose own response reports a failure.

  Args:
    jdir: Path to the finished job's directory.
  """
  response = read_response(jdir)

  # guard: completed work and deferred work are no failure
  if classify_response(response) != JobStatus.FAILED:
    return

  # the job's own account of the failure, a logical one when it gave no category of its own
  own_error = response.get(JobResponseKey.ERROR)
  own_error = own_error if isinstance(own_error, dict) else {}
  category = str(own_error.get(JobResponseKey.CATEGORY) or JobErrorCategory.LOGICAL)
  _record_job_error(jdir, category, str(own_error.get(JobResponseKey.MESSAGE, "")),
                    severity = _closed_job_severity(category))


def _record_job_error(jdir: Path, category: str, message: str, *, severity: str) -> None:
  """
  Open a job-error incident in the error ledger for a job's failure.

  Args:
    jdir: Path to the job directory the failure belongs to.
    category: Error category, recorded as the incident's cause.
    message: Human-readable failure text; its head is recorded as the incident's detail.
    severity: The incident's severity.
  """
  # job dirs always live at <repo>/.experts/.jobs/<expert>/<job> — derive the repo root
  # waiver: inline numeric/default literal, not a domain constant
  error_ledger.record(jdir.parents[3], {
    IncidentKey.INCIDENT: f"job:{jdir.parent.name}/{jdir.name}", IncidentKey.PHASE: IncidentPhase.OPENED,
    IncidentKey.KIND: IncidentKind.JOB_ERROR, IncidentKey.CAUSE: category, IncidentKey.SEVERITY: severity,
    IncidentKey.ACTOR: IncidentActor.PUMP,
    IncidentKey.EXPERT: jdir.parent.name, IncidentKey.JOB_ID: jdir.name,
    IncidentKey.DETAIL: message[:_INCIDENT_DETAIL_CHARS],
    IncidentKey.REFS: { "jdir": str(jdir), "response": str(jdir / JobFile.RESPONSE) },
  })
