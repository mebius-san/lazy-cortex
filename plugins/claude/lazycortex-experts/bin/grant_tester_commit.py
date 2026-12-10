#!/usr/bin/env python3

"""
Tester commit grant for the lazycortex-experts plugin.

Backs the `grant-tester-commit` verb: the tester commits its run scenarios, so its entry needs `can_commit_in_repo`,
and the runtime commits the scenarios a run leaves behind, so its entry names them in `commit_after_run`. The verb
writes `can_commit_in_repo: true` on every expert whose `agent` is the tester agent and that carries no such key, and
`commit_after_run: ["trials/"]` on every such expert that carries neither that key nor an explicit
`can_commit_in_repo: false`, in the tracked settings and in the gitignored local overlay at the toplevel of the
checkout the run works in. An explicit value the operator set is never touched.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import experts_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The dispatch string of the tester agent, the key granted on its entries and the section and field that name it.
TESTER_AGENT = "lazycortex-experts:lazy-experts.tester"
_GRANTED_KEY = "can_commit_in_repo"
# The key naming the paths the runtime commits after every run of the tester, and the scenarios folder it names.
_KEEP_KEY = "commit_after_run"
_KEEP_VALUE: list[str] = [ "trials/" ]
_EXPERTS_SECTION = "experts"
_AGENT_FIELD = "agent"

# The tracked settings file and its gitignored local overlay, relative to the repository root.
_SETTINGS_REL = Path(".claude") / "lazy.settings.json"
_LOCAL_REL = Path(".claude") / "lazy.settings.local.json"

# The core verb a value is written through, its arguments and the JSON value written.
_CORE_SET = "settings-set"
_KEY_FLAG = "--key"
_VALUE_FLAG = "--value"
_GRANTED_VALUE = "true"
_CWD_FLAG = "--cwd"
_SCOPE_FLAG = "--scope"
_KEY_SEP = "/"

# The settings layer each file is written through.
_TRACKED_SCOPE = "tracked"
_LOCAL_SCOPE = "local"

# The seconds a core call may run before it counts as failed.
_CORE_TIMEOUT_S = 120

# How undecodable subprocess output is read.
_DECODE_ERRORS = "replace"

# The answer's keys: the granted pairs of the tracked file and of the local overlay.
_TRACKED_KEY = "tester_commit_granted"
_LOCAL_KEY = "local_tester_commit_granted"
# The answer's keys: the run-files pairs granted in the tracked file and in the local overlay.
_KEEP_TRACKED_KEY = "tester_keep_granted"
_KEEP_LOCAL_KEY = "local_tester_keep_granted"

# The exit code of a failed run, told apart from both `--check` answers.
_EXIT_FAILED = 2


def compute_grants(settings: dict) -> list[str]:  # waiver: parsed settings JSON, shape is not ours
  """
  Report the `<expert key>/can_commit_in_repo` pairs a grant would write into one parsed settings layer.

  Guarantees:
    - Only a tester entry with no `can_commit_in_repo` key is reported; an explicit value, `false` included,
      never is.
    - Sections and entries of another shape than an object are skipped.

  Args:
    settings: One parsed settings layer.

  Returns:
    The pairs, empty when no tester entry lacks the key.
  """

  # Domain(experts.composition):
  # # The tester commits its run scenarios
  # The tester of a release keeps the scenarios of its runs in the product's repository and commits each one as soon
  # as it works, so it needs the right to commit. Its entry gets that right wherever it carries no value of its own;
  # a value the operator set, false included, stays as the operator left it.

  # the pairs a grant would write
  pairs: list[str] = []

  # guard: a missing or malformed `experts` section holds no tester entry
  experts = settings.get(_EXPERTS_SECTION)
  if not isinstance(experts, dict):
    return pairs

  # only an object entry naming the tester agent and carrying no value of its own is granted the key
  for key, entry in experts.items():
    if isinstance(entry, dict) and entry.get(_AGENT_FIELD) == TESTER_AGENT and _GRANTED_KEY not in entry:
      pairs.append(f"{key}{_KEY_SEP}{_GRANTED_KEY}")
  return pairs


def compute_keep_grants(settings: dict) -> list[str]:  # waiver: parsed settings JSON, shape is not ours
  """
  Report the `<expert key>/commit_after_run` pairs a grant would write into one parsed settings layer.

  Guarantees:
    - Only a tester entry with no `commit_after_run` key and no explicit `can_commit_in_repo: false` is reported;
      an explicit value of either, an empty list included, never is.
    - Sections and entries of another shape than an object are skipped.

  Args:
    settings: One parsed settings layer.

  Returns:
    The pairs, empty when no tester entry is due.
  """

  # Domain(experts.composition):
  # # The runtime keeps the tester's scenarios
  # A run of the tester can stop before it commits the scenarios it wrote, by its time limit or by a cancel, and
  # scenarios left uncommitted would stop the runtime as an unclean tree. So the tester's entry names its scenarios
  # folder as the files the runtime commits after every run, whatever the run's outcome. An entry the operator barred
  # from committing does not get it, and a value the operator set stays as the operator left it.

  # the pairs a grant would write
  pairs: list[str] = []

  # guard: a missing or malformed `experts` section holds no tester entry
  experts = settings.get(_EXPERTS_SECTION)
  if not isinstance(experts, dict):
    return pairs

  # only an object tester entry with neither the key nor a barred commit right is due
  for key, entry in experts.items():
    if (isinstance(entry, dict) and entry.get(_AGENT_FIELD) == TESTER_AGENT and _KEEP_KEY not in entry
        and entry.get(_GRANTED_KEY) is not False):
      pairs.append(f"{key}{_KEY_SEP}{_KEEP_KEY}")
  return pairs


def _core_set(core_cli: Path, repo: Path, *, scope: str, path: list[str], value: str = _GRANTED_VALUE) -> None:
  """
  Write one JSON value at one value of the `experts` section of one settings layer.

  Args:
    core_cli: The core plugin's CLI file.
    repo: The repository root.
    scope: The settings layer written, `tracked` or `local`.
    path: The keys from the `experts` section down to the value.
    value: The JSON text of the value written; `true` unless named.

  Raises:
    RuntimeError: When the core CLI cannot run, runs past its time limit, or exits non-zero.
  """
  # a spawn the system refuses, or a call past its time limit, is a failed core call like any other
  try:
    res = subprocess.run(
        [ sys.executable, str(core_cli), _CORE_SET, _EXPERTS_SECTION, _SCOPE_FLAG, scope, _KEY_FLAG,
          _KEY_SEP.join(path), _VALUE_FLAG, value, _CWD_FLAG, str(repo) ],
        cwd = str(repo), capture_output = True, text = True, check = False, encoding = "utf-8",
        errors = _DECODE_ERRORS, timeout = _CORE_TIMEOUT_S,
    )
  except subprocess.TimeoutExpired as error:
    raise RuntimeError(f"{_CORE_SET} timed out after {_CORE_TIMEOUT_S}s") from error
  except (OSError, ValueError) as error:
    raise RuntimeError(f"{_CORE_SET} could not run: {error}") from error

  # guard: a failed core call leaves the value as it was
  if res.returncode != 0:
    raise RuntimeError(f"{_CORE_SET} failed: exit={res.returncode} stderr={res.stderr.strip()[:240]} "
                       f"stdout={res.stdout.strip()[:240]}")


def _read_layer(settings_path: Path) -> dict | None:  # waiver: parsed settings JSON, shape is not ours
  """
  Read one settings layer as a JSON object.

  Args:
    settings_path: The tracked settings file or the local overlay.

  Returns:
    The parsed settings object; None when the file is absent.

  Raises:
    ValueError: When the file cannot be read, does not parse as JSON, or is not a JSON object.
  """
  # guard: an absent file holds nothing to change and is never created
  if not settings_path.is_file():
    return None

  # an unreadable or unparseable file fails the run
  try:
    settings = json.loads(settings_path.read_text(encoding = "utf-8"))
  except (OSError, ValueError) as error:
    raise ValueError(f"{settings_path} does not parse as JSON: {error}") from error

  # guard: only an object can carry the sections
  if not isinstance(settings, dict):
    raise ValueError(f"{settings_path} is not a JSON object")
  return settings


def migrate(repo: Path, core_cli: Path | None, *, dry_run: bool = False) -> dict[str, list[str]]:
  """
  Grant the commit right and the run-files commit to the tester entries of the repository's settings that carry no
  value of their own.

  Guarantees:
    - Only two values are written, both on an expert naming the tester agent: `can_commit_in_repo` where that key is
      absent, and `commit_after_run` where that key is absent and `can_commit_in_repo` is not explicitly `false`;
      every explicit value, `false` and an empty list included, every other key, the key order and every other
      entry stay as read.
    - The tracked file and the local overlay are each read and written alone; an absent overlay is never created.
    - A dry run writes nothing.
    - A second run finds nothing to do.

  Notes:
    - Reads the tracked settings file and the local overlay, and spawns the core CLI once per granted pair
      to write it.

  Args:
    repo: The repository root.
    core_cli: The core plugin's CLI file; required unless the run is dry.
    dry_run: Report without writing.

  Returns:
    The commit-right pairs of the tracked file under `tester_commit_granted` and of the overlay under
    `local_tester_commit_granted`, and the run-files pairs of the tracked file under `tester_keep_granted` and of
    the overlay under `local_tester_keep_granted`; an absent layer reports empty lists.

  Raises:
    RuntimeError: When a write is due and no usable core CLI is given, or a core call fails.
    ValueError: When a settings file does not parse as a JSON object.
  """

  # Contract:
  # Only two values are ever written, both on experts naming the tester agent: `can_commit_in_repo` where that key is
  # absent, and `commit_after_run` where that key is absent and `can_commit_in_repo` is not explicitly `false`.
  # Every explicit value, `false` and an empty list included, every other key, the key order and every other entry
  # stay exactly as read.

  # Contract:
  # The tracked settings file and the local overlay are each read and written alone, and an absent
  # overlay is never created.

  # Contract:
  # A dry run writes nothing.

  # Contract:
  # A second run right after a successful one finds nothing to do and reports no pairs.

  # each layer is read alone and reports its own grants
  tracked = _read_layer(repo / _SETTINGS_REL)
  local = _read_layer(repo / _LOCAL_REL)
  tracked_pairs = compute_grants(tracked or {})
  local_pairs = compute_grants(local or {})
  tracked_keep = compute_keep_grants(tracked or {})
  local_keep = compute_keep_grants(local or {})
  result = { _TRACKED_KEY: tracked_pairs, _LOCAL_KEY: local_pairs,
             _KEEP_TRACKED_KEY: tracked_keep, _KEEP_LOCAL_KEY: local_keep }

  # a dry run, or a run with nothing to grant, returns the report as it stands
  if dry_run or not any(result.values()):
    return result

  # guard: a write needs the core CLI
  if core_cli is None or not core_cli.is_file():
    raise RuntimeError(f"core CLI not usable: {core_cli}")

  # each layer is written through its own scope: the commit right first, then the run-files prefixes
  keep_value = json.dumps(_KEEP_VALUE)
  layers = ( (_TRACKED_SCOPE, tracked_pairs, tracked_keep), (_LOCAL_SCOPE, local_pairs, local_keep) )
  for scope, pairs, keep in layers:
    for pair in pairs:
      expert, field = pair.rsplit(_KEY_SEP, 1)
      _core_set(core_cli, repo, scope = scope, path = [ expert, field ])
    for pair in keep:
      expert, field = pair.rsplit(_KEY_SEP, 1)
      _core_set(core_cli, repo, scope = scope, path = [ expert, field ], value = keep_value)
  return result


def main(argv: list[str]) -> int:
  """
  Run the `grant-tester-commit` command and print its result as one JSON line.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when a grant of either kind, the commit right or the run-files
      commit, is due in any layer, 1 when none is.
    - Any failure exits 2 under every flag, never an answer `--check` gives.

  Notes:
    - The tracked settings and the local overlay are those at the toplevel of the checkout that `--cwd`, else
      `$LAZY_REPO_ROOT`, else the working directory sits in, even inside a nested project with settings of its own:
      the sections migrated are read by the daemon, which keeps them at the checkout's toplevel.

  Args:
    argv: Command-line arguments, without the program name.

  Returns:
    With `--check`, 0 when a grant of either kind is due and 1 when none is; 0 otherwise; 2 when the run failed.
  """

  # Contract:
  # With `--check` the command writes nothing and exits 0 when a grant of either kind, the commit right or the
  # run-files commit, is due in any layer, and 1 when none is; the migration step's `applies_when` predicate
  # builds on this answer.

  # Contract:
  # Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer
  # "nothing to do".

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-experts grant-tester-commit")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--core-cli", default = None)
  args = parser.parse_args(argv)

  # the core CLI to call, when the caller names one
  core_cli = Path(args.core_cli) if args.core_cli else None

  # a check runs dry against the checkout toplevel of `--cwd`, else of the daemon's env var, else of the process cwd,
  # where the daemon-read sections live; any failure exits 2
  try:
    result = migrate(experts_locator.query_repo_root(args.cwd), core_cli, dry_run = args.dry_run or args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"grant-tester-commit: {error!r}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result, ensure_ascii = False))

  # only a check answers through its exit code
  if args.check:
    return 0 if any(result.values()) else 1
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
