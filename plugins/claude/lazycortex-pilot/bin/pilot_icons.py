"""
Icon repaint of the notes a commit of this plugin carries, folded into that same commit.

The obsidian plugin owns the repaint and is asked through its command line. A failed repaint is told apart from one
that changed nothing, so the caller can report it.
"""
from __future__ import annotations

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
from pilot_paths import find_plugin_cli  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# How a subprocess's undecodable output bytes are read: replaced, so odd output never raises.
_DECODE_ERRORS = "replace"


class RepaintFailedError(RuntimeError):
  """
  Failure of an icon repaint that was attempted but did not complete.
  """


def repaint_paths_checked(repo: Path, paths: list[str]) -> list[str]:
  """
  Repaint icon frontmatter for `paths` via the obsidian plugin's `sync-paths` op, telling a failure apart.

  Asks the obsidian plugin to refresh the icons of the named repo-relative notes and reports which
  of them changed.

  Guarantees:
    - A repaint that was attempted and failed raises `RepaintFailedError`; it never reads as a repaint that
      changed nothing.
    - An unavailable repaint — no paths, no obsidian plugin on this host, or a worker that exits cleanly with no
      output because it stays inert on this vault — is not a failure and yields an empty list.

  Args:
    repo: Absolute path to the repository root.
    paths: Repo-relative POSIX paths of the notes about to be committed.

  Returns:
    Repo-relative paths whose frontmatter the repaint actually changed; empty when the
    repaint was unavailable or changed nothing.

  Raises:
    RepaintFailedError: If the obsidian plugin carries no worker, or the worker could not be started, exited
      non-zero, or printed output that is not a JSON object with a `touched` list.
  """

  # Contract:
  # A repaint that was attempted and failed raises `RepaintFailedError`, never an empty list,
  # so a caller can tell a failure from a repaint that changed nothing.

  # Contract:
  # An unavailable repaint — no paths, no obsidian plugin on this host, or a worker that exits cleanly
  # with no output because it stays inert on this vault — is NOT a failure.

  # guard: nothing to repaint — skip the subprocess entirely
  if not paths:
    return []

  # the obsidian CLI through the shared sibling lookup; absence means no repaint here, a plugin found without its
  # worker is a failed repaint
  try:
    # waiver: sibling plugin's CLI name per dev.plugin-boundaries § 1c, not a domain key
    cli = find_plugin_cli("lazycortex-obsidian", repo)
  except RuntimeError as error:
    raise RepaintFailedError(f"worker not found: {error}") from error

  # guard: no obsidian plugin on this host — repaint unavailable, which is not a failure
  if cli is None:
    return []

  # run the repaint; a worker that cannot start, or whose arguments the system refuses, is a failed repaint;
  # undecodable output bytes are replaced, so the output is judged by its shape below, never by a decode error
  try:
    proc = subprocess.run(
        # waiver: the obsidian CLI's subcommand vocabulary, owned by lazycortex-obsidian
        [sys.executable, str(cli), "sync-paths", *paths],
        cwd = repo, capture_output = True, text = True, check = False, encoding = "utf-8", errors = _DECODE_ERRORS,
    )
  except OSError as error:
    raise RepaintFailedError(f"worker did not start: {error}") from error
  except ValueError as error:
    raise RepaintFailedError(f"worker could not be run: {error}") from error

  # guard: a worker that exits non-zero failed the repaint
  if proc.returncode != 0:
    raise RepaintFailedError(f"worker exited {proc.returncode}: {proc.stderr.strip()[-240:]}")

  # guard: a clean exit with no output is a worker that stayed inert on this vault — unavailable, not failed
  if not proc.stdout.strip():
    return []

  # read back which notes actually changed; output that is not JSON is a failed repaint
  try:
    result = json.loads(proc.stdout.strip().splitlines()[-1])
  except (ValueError, IndexError) as error:
    raise RepaintFailedError(f"unparseable worker output: {proc.stdout.strip()[-240:]!r}") from error

  # guard: valid JSON of the wrong shape is as unparseable as garbage
  if not isinstance(result, dict):
    raise RepaintFailedError(f"worker output is not an object: {proc.stdout.strip()[-240:]!r}")

  # read the list of changed notes the worker reported
  # waiver: the obsidian CLI's JSON result vocabulary, owned by lazycortex-obsidian
  touched = result.get("touched", [])

  # guard: a non-list touched value would iterate as characters or raise
  if not isinstance(touched, list):
    raise RepaintFailedError(f"worker `touched` is not a list: {touched!r}")

  # only string paths count as touched notes
  return [p for p in touched if isinstance(p, str)]
