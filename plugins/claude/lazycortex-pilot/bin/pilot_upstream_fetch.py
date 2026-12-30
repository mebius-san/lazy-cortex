"""
Fetching of a mirrored source: the calls to the core `remote-mirror` verb and the working clone it keeps.
"""
from __future__ import annotations

import json
import os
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
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Checkout-relative folder of the working clones, one per source.
_RUNTIME_CLONE_ROOT = ".runtime/lazy-pilot/upstreams"

# The core verb, and the variable it reads the repository root from.
_REMOTE_MIRROR_VERB = "remote-mirror"
_REPO_ROOT_ENV = "LAZY_REPO_ROOT"

_GIT = "git"
_GIT_DIR = ".git"


# ----------------------------------------------------------------------------------------
class MirrorRequest:
  """
  Fields and mode tokens of a `remote-mirror` request.
  """

  # The git URL to mirror
  URL = "url"
  # The branch to mirror
  BRANCH = "branch"
  # The mode token
  MODE = "mode"
  # The working clone's folder
  CACHE_DIR = "cache_dir"
  # The globs naming the wanted files
  INCLUDE = "include"
  # The size ceiling of one file
  MAX_BYTES = "max_bytes"
  # The folder files are written to
  DEST = "dest"
  # Whether an existing clone is used as it stands
  SKIP_FETCH = "skip_fetch"
  # The mode that only lists
  PLAN = "plan"
  # The mode that writes files
  SYNC = "sync"


# ----------------------------------------------------------------------------------------
class MirrorAnswer:
  """
  Field names of a `remote-mirror` response and of the plan items in it.

  Attributes:
    PATH: Plan-item field naming the classified file's relative POSIX path.
    ACTION: Plan-item field naming the classification token.
    ERROR: Response field naming an error message when the request could not be completed.
    PLAN: Response field naming the classified plan-item list.
    ADDED: Action token for a newly landed file.
    UPDATED: Action token for a changed file.
    FETCHED_SHA: Response field naming the clone's resolved commit SHA on a successful sync.
  """

  # Plan-item field naming the classified file's relative POSIX path.
  PATH = "path"
  # Plan-item field naming the classification token.
  ACTION = "action"
  # Response field naming an error message when the request could not be completed.
  ERROR = "error"
  # Response field naming the classified plan-item list.
  PLAN = "plan"
  # Action token for a newly landed file.
  ADDED = "added"
  # Action token for a changed file.
  UPDATED = "updated"
  # Response field naming the clone's resolved commit SHA on a successful sync.
  FETCHED_SHA = "fetched_sha"


def call_remote_mirror(repo: Path, payload: dict) -> dict:
  """
  Invoke `lazycortex-core remote-mirror` with a JSON request on stdin.

  Args:
    repo: Repository root passed to the CLI as `$LAZY_REPO_ROOT`.
    payload: Request body per the `remote-mirror` CLI contract (`url`, `branch?`, `cache_dir`,
      `include[]`, `exclude[]`, `max_bytes?`, `dest`, `mode`).

  Returns:
    Parsed JSON response — `{fetched_sha, plan, applied}` on success, `{error}` on a fetch
    failure the primitive itself reported in-band.

  Raises:
    RuntimeError: The CLI process itself could not be resolved or crashed outside its own
      documented `{"error": ...}` contract, or its answer is valid JSON but not an object.
  """
  cli = pilot_paths.resolve_core_cli(repo)
  env = os.environ.copy()
  env[_REPO_ROOT_ENV] = str(repo)
  proc = subprocess.run(
      [ sys.executable, str(cli), _REMOTE_MIRROR_VERB ],
      input = json.dumps(payload), capture_output = True, text = True, env = env, check = False, encoding = "utf-8",
      errors = pilot_keys.DECODE_ERRORS,
  )

  # guard: the CLI's own contract is "0 on success, 1 on any failure — always valid JSON on
  # stdout"; a non-JSON stdout means the process itself crashed
  try:
    answer = json.loads(proc.stdout)
  except json.JSONDecodeError as error:
    raise RuntimeError(
        f"remote-mirror crashed: exit={proc.returncode} stdout={proc.stdout!r} "
        f"stderr={proc.stderr!r}"
    ) from error

  # guard: valid JSON that is no object is the same broken contract as no JSON at all
  if not isinstance(answer, dict):
    raise RuntimeError(f"remote-mirror answered no JSON object: exit={proc.returncode} stdout={proc.stdout!r}")
  return answer


def clone_dir_of(repo: Path, repo_key: str) -> Path:
  """
  Resolve one source's gitignored working-clone directory.

  Args:
    repo: The project's settings root, inside the checkout whose root keeps the clone.
    repo_key: The configured source's key.

  Returns:
    `.runtime/lazy-pilot/upstreams/<repo-key>` under the root of the checkout `repo` sits in.
  """
  # runtime state belongs to the checkout, never to a nested project inside it
  return pilot_locator.query_repo_root(repo) / _RUNTIME_CLONE_ROOT / repo_key


def has_clone_origin_mismatch(clone_dir: Path, url: str) -> bool:
  """
  Check an existing clone's `origin` remote against the configured URL.

  A mismatch is a fetch error for that source — the clone
  is never re-pointed or deleted automatically.

  Args:
    clone_dir: The source's working-clone directory.
    url: The currently configured `url` for that source.

  Returns:
    `True` when the clone exists and its `origin` differs from `url`; `False` when the clone is
    absent (nothing to compare yet) or already matches.
  """
  # guard: no clone yet — nothing to mismatch against, `remote-mirror` will clone fresh
  if not (clone_dir / _GIT_DIR).is_dir():
    return False
  proc = subprocess.run(
      [ _GIT, "remote", "get-url", "origin" ], cwd = str(clone_dir),
      capture_output = True, text = True, check = False, encoding = "utf-8", errors = pilot_keys.DECODE_ERRORS,
  )
  return proc.returncode == 0 and proc.stdout.strip() != url
