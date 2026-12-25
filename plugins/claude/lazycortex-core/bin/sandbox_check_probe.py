from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import uuid

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import sandbox_scope  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from expert_pump import (  # pylint: disable=import-error
  build_expert_argv,
  build_work_dir_settings,
  load_spawn_settings,
  prepare_job_env,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from sandbox_denial import BashRun, find_denied_paths, parse_bash_runs  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# Directory of a consumer checkout that holds the plugins' installed wrappers
_CLI_DIR = "cli"
# A wrapper name a language plugin installs: its kind (`chk` or `tst`) and its language
_WRAPPER_NAME = re.compile(r"^(?P<kind>chk|tst)-[a-z0-9]+$")
# The named group of the wrapper pattern that holds its kind
_KIND_GROUP = "kind"
# The wrapper kind that checks code; its whole pipeline runs under the `all` subcommand
_CHECK_KIND = "chk"
# The subcommand that runs a check wrapper's whole pipeline
_CHECK_ALL = "all"
# The shell every wrapper runs under: bash, present on macOS, Linux and Git Bash on Windows
_SHELL = "bash"

# Decision: probe through a real `claude -p` session with the pump's own command line, settings and environment,
# not through a sandbox runner of our own — Claude Code offers no way to run one command under its sandbox without
# a model turn (https://code.claude.com/docs/en/cli-reference.md), shell mode runs unsandboxed
# (https://code.claude.com/docs/en/sandboxing.md), and the standalone sandbox runtime grants different defaults,
# so only a session reproduces what a job meets. The verdict is read from the transcript, never from the reply.

# Model tier the probe session runs on: the session only issues the listed commands, so the cheapest tier does
_PROBE_MODEL = "haiku"
# The transcript's encoding, and the decode mode that keeps a stray byte from losing the whole transcript
_ENCODING = "utf-8"
_DECODE_ERRORS = "replace"
# Longest one command may run, in milliseconds: Claude Code's ceiling for one shell call, the same a job meets
_COMMAND_TIMEOUT_MS = 600_000
# Milliseconds in a second, to turn the per-command ceiling into the session's wall time
_MS_PER_SEC = 1000
# Wall time the session gets beyond the commands' own, in seconds
_SESSION_SLACK_SEC = 180
# Prefix of the id the probe's temporary directory is named by inside the daemon write root
_PROBE_ID_PREFIX = "sandbox-probe-"
# Name of the system-prompt file the probe writes into its temporary directory
_PROMPT_FILE = "probe-prompt.md"
# Characters of a failed command's output kept in the result
_OUTPUT_TAIL = 600
# The instruction the probe session runs on: the commands, verbatim, and nothing else
_PROBE_INSTRUCTION = (
  "You are a sandbox probe. Run each command below with the Bash tool, exactly as written, one Bash call per "
  "command, in the order listed, each with the Bash timeout parameter set to {timeout}. Do not change, combine, "
  "repeat or skip a command, run no other command, use no other tool, and do not try to fix anything a command "
  "reports. After the last command, reply with exactly PROBE_DONE.\n\n{commands}\n"
)


# ----------------------------------------------------------------------------------------
class CheckStatus:
  """
  Verdict tokens of one probed command.

  Attributes:
    PASS: The command ran and finished without an error and without a sandbox refusal.
    FAIL: The command ran and failed for a reason other than a sandbox refusal.
    DENIED: The sandbox refused at least one write of the command.
    NOT_RUN: The session never ran the command.
  """

  # The command ran and finished without an error and without a sandbox refusal.
  PASS = "pass"
  # The command ran and failed for a reason other than a sandbox refusal.
  FAIL = "fail"
  # The sandbox refused at least one write of the command.
  DENIED = "denied"
  # The session never ran the command.
  NOT_RUN = "not-run"


# ----------------------------------------------------------------------------------------
class ProbeKey:
  """
  Field names of the probe result.

  Attributes:
    REPO: The probed checkout.
    SANDBOX: Whether the checkout has a sandbox settings file a job runs under.
    SPAWN_ERROR: Why the probe session could not run, or null.
    TIMED_OUT: Whether the session overran its wall time.
    COMMANDS: One verdict per probed command.
    COMMAND: The command line of a verdict.
    STATUS: The verdict token of a command.
    DENIED_PATHS: The locations the sandbox refused the command.
    OUTPUT_TAIL: The end of a failed or refused command's output.
  """

  # The probed checkout.
  REPO = "repo"
  # Whether the checkout has a sandbox settings file a job runs under.
  SANDBOX = "sandbox"
  # Why the probe session could not run, or null.
  SPAWN_ERROR = "spawn_error"
  # Whether the session overran its wall time.
  TIMED_OUT = "timed_out"
  # One verdict per probed command.
  COMMANDS = "commands"
  # The command line of a verdict.
  COMMAND = "command"
  # The verdict token of a command.
  STATUS = "status"
  # The locations the sandbox refused the command.
  DENIED_PATHS = "denied_paths"
  # The end of a failed or refused command's output.
  OUTPUT_TAIL = "output_tail"


def discover_check_commands(repo: Path) -> list[str]:
  """
  List the check and test commands of every language plugin installed in a checkout.

  Guarantees:
    - Every `chk-<language>` file in the checkout's `cli/` directory yields `bash ./cli/chk-<language> all`, and
      every `tst-<language>` file yields `bash ./cli/tst-<language>`; no other file yields a command.
    - The commands are ordered by wrapper name, so every check precedes every test.

  Args:
    repo: Root of the checkout whose wrappers are listed.

  Returns:
    The commands in run order; empty when the checkout has no wrapper.
  """

  # Contract:
  # Each `cli/chk-<language>` file yields `bash ./cli/chk-<language> all`, each `cli/tst-<language>`
  # file `bash ./cli/tst-<language>`, nothing else yields a command, and the order is by wrapper name.

  # Domain(runtime.job-execution):
  # # Every installed language plugin's checks are probed
  # A language plugin installs its check and test commands into the project, under one fixed directory and under
  # names that say what they are. The probe takes its list from what is installed there, so a language plugin
  # added later is probed too, and no list of languages is kept anywhere. A check command runs its whole pipeline;
  # a test command runs the whole suite.

  # guard: a checkout without the wrapper directory has nothing to probe
  cli = repo / _CLI_DIR
  if not cli.is_dir():
    return []

  # one command per wrapper file, the whole pipeline for a check and the whole suite for a test
  commands: list[str] = []
  for name in sorted(os.listdir(cli)):
    match = _WRAPPER_NAME.match(name)
    if match is not None and (cli / name).is_file():
      tail = f" {_CHECK_ALL}" if match.group(_KIND_GROUP) == _CHECK_KIND else ""
      commands.append(f"{_SHELL} ./{_CLI_DIR}/{name}{tail}")
  return commands


def classify_runs(commands: list[str], runs: list[BashRun], granted: list[str]) -> list[dict]:
  """
  Give each expected command its verdict from the shell runs a probe session made.

  Guarantees:
    - A command the session never ran verbatim is `not-run`.
    - A command whose output names a refused location outside the write allowlist is `denied`, with those
      locations, whatever its exit status.
    - Otherwise a command the tool reported as failed, or whose end the session did not see, is `fail`, and any
      other is `pass`.
    - When the session ran a command more than once, its last run decides.

  Args:
    commands: The commands the probe asked for, in order.
    runs: The shell runs the session's transcript records.
    granted: The expanded write allowlist of the sandbox the session ran in.

  Returns:
    One verdict per command, in the order given, each with the command, its status, the refused locations and the
    end of its output when it was refused or failed.
  """

  # Contract:
  # A command never run verbatim is `not-run`; one whose output names a refused location outside
  # the allowlist is `denied` whatever its exit; else a run that failed, or whose end the session did
  # not see, is `fail` and any other `pass`; the last run of a repeated command decides.

  # the last run of each command line decides its verdict
  last = { run.command.strip(): run for run in runs }

  # one verdict per command the probe asked for, in its order
  verdicts: list[dict] = []
  for command in commands:
    run = last.get(command)
    denied = find_denied_paths(run.output, granted) if run is not None else []

    # a refusal outranks the exit status; a failure of any other kind is the check's own
    if run is None:
      status = CheckStatus.NOT_RUN
    elif denied:
      status = CheckStatus.DENIED
    elif run.is_error or not run.is_finished:
      status = CheckStatus.FAIL
    else:
      status = CheckStatus.PASS

    # the output tail travels only where the operator has something to read
    tail = run.output[-_OUTPUT_TAIL:] if run is not None and status in (CheckStatus.DENIED, CheckStatus.FAIL) else ""
    verdicts.append({
      ProbeKey.COMMAND: command, ProbeKey.STATUS: status, ProbeKey.DENIED_PATHS: denied, ProbeKey.OUTPUT_TAIL: tail,
    })
  return verdicts


# waiver: `object` is the honest type — `shutil.rmtree` hands its error hook the function that failed, of any kind
def _report_removal_error(_function: object, path: str, error: BaseException) -> None:
  """
  Report a part of the probe's temporary directory that could not be removed, without stopping the removal.

  Args:
    _function: The function that failed, unused.
    path: The path it failed on.
    error: The error it raised.
  """
  sys.stderr.write(f"sandbox probe: {path} could not be removed: {error}\n")


def _write_probe_prompt(probe_tmp: Path, commands: list[str]) -> tuple[Path, str]:
  """
  Write the probe's instruction into its temporary directory and return it with the prompt text.

  Args:
    probe_tmp: The probe's own temporary directory, which exists.
    commands: The commands the session is to run.

  Returns:
    The instruction file's path, and the same instruction as the session's prompt.

  Raises:
    OSError: If the file cannot be written.
  """

  # the commands as a numbered list, each in a code span so the session copies it exactly
  listing = "\n".join(f"{index}. `{command}`" for index, command in enumerate(commands, start = 1))
  text = _PROBE_INSTRUCTION.format(timeout = _COMMAND_TIMEOUT_MS, commands = listing)

  # the same text is the appended system prompt and the user prompt
  path = probe_tmp / _PROMPT_FILE
  path.write_text(text, encoding = "utf-8")
  return path, text


def _run_session(repo: Path, commands: list[str], env: dict[str, str], probe_tmp: Path) -> tuple[str, bool]:
  """
  Run the probe session and return its transcript.

  Args:
    repo: The checkout the session runs in.
    commands: The commands the session is to run.
    env: The session's environment, already prepared through `prepare_job_env` like a job's.
    probe_tmp: The probe's own temporary directory.

  Returns:
    The stream-json transcript, partial when the session overran its wall time, and whether it did.

  Raises:
    OSError: If the instruction file cannot be written or the `claude` executable cannot be started.
    ValueError: If the sandbox settings file or a loaded settings file is malformed.
  """

  # the settings a job of the checkout gets, with every lazycortex plugin the project enables
  settings = build_work_dir_settings(
    load_spawn_settings(repo, env, setting_sources = None, agent_ref = "", plugins = None), repo, repo = repo,
  )
  prompt_path, prompt = _write_probe_prompt(probe_tmp, commands)
  argv = build_expert_argv(
    repo, env, contract_path = prompt_path, model = _PROBE_MODEL, mcp_config = None, agent_ref = None,
    prompt = prompt, settings = json.dumps(settings),
  )

  # the wall time covers every command at its ceiling, plus the session's own turns
  timeout = len(commands) * _COMMAND_TIMEOUT_MS // _MS_PER_SEC + _SESSION_SLACK_SEC
  try:
    proc = subprocess.run(
      argv, cwd = repo, env = env, capture_output = True, text = True, timeout = timeout, check = False,
      encoding = _ENCODING, errors = _DECODE_ERRORS,
    )
  except subprocess.TimeoutExpired as error:
    # the partial output of a timed-out run arrives as bytes even in text mode
    partial = error.stdout
    return (partial.decode(_ENCODING, _DECODE_ERRORS) if isinstance(partial, bytes) else partial or ""), True

  # a finished session's transcript
  return proc.stdout or "", False


def probe(repo: Path, *, commands: list[str] | None = None) -> dict:
  """
  Run the checkout's check and test commands in a session confined exactly as an expert job is, and judge each.

  Guarantees:
    - A checkout with no sandbox settings file, or whose sandbox file, once rebuilt, has the confinement switched
      off, runs nothing and reports `sandbox: false`.
    - The session runs with the sandbox file rebuilt from its sources, the settings a job of the checkout gets, and
      the environment `prepare_job_env` gives a job in the expert pump: the subagent spawn depth pinned, the
      plugins' tools in protected mode, and temporary files and tool caches redirected to the write root.
    - The probe's temporary directory is removed whatever the outcome.
    - A session that could not start reports why under `spawn_error`, with every command `not-run`.

  Notes:
    - Rewrites the checkout's sandbox settings file when its sources changed, as the expert pump does before a job.
    - Spawns one `claude -p` session, which spends model tokens and runs every command in the checkout.

  Args:
    repo: Root of the checkout the daemon runs its jobs in.
    commands: The commands to probe; None probes every installed check and test wrapper.

  Returns:
    The checkout, whether it has a sandbox file, the spawn error or null, whether the session timed out, and one
    verdict per command.
  """

  # Contract:
  # Without a sandbox file, or with the confinement switched off in the rebuilt one, nothing runs
  # and `sandbox` is false; otherwise the session runs with the rebuilt sandbox file, a job's
  # settings and a job's environment; the probe's temporary directory is gone afterwards; a session
  # that could not start reports `spawn_error` and every command `not-run`.

  wanted = discover_check_commands(repo) if commands is None else commands
  result: dict = {
    ProbeKey.REPO: str(repo), ProbeKey.SANDBOX: sandbox_scope.settings_path(repo).is_file(),
    ProbeKey.SPAWN_ERROR: None, ProbeKey.TIMED_OUT: False, ProbeKey.COMMANDS: [],
  }

  # guard: no sandbox file confines a job here, and no command means nothing to probe
  if not result[ProbeKey.SANDBOX] or not wanted:
    return result

  # the job's own environment, built below by the same call the expert pump makes
  env = os.environ.copy()
  probe_tmp: Path | None = None
  stream = ""
  try:
    sandbox_scope.sync(repo)

    # guard: a sandbox the local overlay switched off confines nothing, so nothing a check prints is its refusal
    if not sandbox_scope.is_confining(repo):
      result[ProbeKey.SANDBOX] = False
      return result

    # the probe's own temporary directory, then the session in the job's environment
    probe_tmp = prepare_job_env(repo, f"{_PROBE_ID_PREFIX}{uuid.uuid4().hex[:12]}", env)
    stream, result[ProbeKey.TIMED_OUT] = _run_session(repo, wanted, env, probe_tmp)
  except (OSError, ValueError) as error:
    result[ProbeKey.SPAWN_ERROR] = str(error)
  finally:
    # the probe's temporary directory goes whatever happened
    if probe_tmp is not None:
      shutil.rmtree(probe_tmp, onexc = _report_removal_error)

  # each command judged from what the transcript records
  result[ProbeKey.COMMANDS] = classify_runs(wanted, parse_bash_runs(stream), sandbox_scope.load_granted_write(repo))
  return result
