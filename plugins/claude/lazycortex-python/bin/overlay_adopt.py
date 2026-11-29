#!/usr/bin/env python3

"""
Legacy overlay adoption for the lazycortex-python plugin.

Backs the `adopt-overlays` verb: the Python overlay guidelines moved from `docs/guidelines/<topic>_guidelines.md`
to `docs/guidelines/python/<topic>_guidelines.md`, and install scaffolds a stub at the new path before any
migration runs. The verb brings each legacy overlay to the new path, replacing or dropping the install stub, and
leaves a pair that both carry real content for the operator.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from enum import StrEnum
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import install_phases  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The guideline topics that carry an overlay, as install scaffolds them.
TOPICS = install_phases.Phase5Overlay.TOPICS

# The legacy overlay directory and the current one, relative to the repository root, and an overlay's file name.
_OLD_DIR = Path("docs") / "guidelines"
_NEW_DIR = _OLD_DIR / "python"
_NAME_PATTERN = "{topic}_guidelines.md"

# The line endings of the stub as install writes it, and as a Windows checkout holds it.
_LF = "\n"
_CRLF = "\r\n"

# The exit code of a failed run, told apart from both `--check` answers.
_EXIT_FAILED = 2


class OverlayState(StrEnum):
  """
  The settled state of one topic's legacy overlay.

  Attributes:
    ABSENT: No legacy overlay exists.
    MOVED: The legacy overlay moved to the new path, which was free.
    REPLACED_STUB: The legacy overlay replaced the install stub at the new path.
    REMOVED_STUB: The legacy overlay was itself the stub and was removed.
    KEPT_BOTH: Both paths carry real content and stay for the operator.
  """

  # No legacy overlay exists.
  ABSENT = "absent"

  # The legacy overlay moved to the new path, which was free.
  MOVED = "moved"

  # The legacy overlay replaced the install stub at the new path.
  REPLACED_STUB = "replaced-stub"

  # The legacy overlay was itself the stub and was removed.
  REMOVED_STUB = "removed-stub"

  # Both paths carry real content and stay for the operator.
  KEPT_BOTH = "kept-both"


# The states that change a file.
WORK_STATES = frozenset(( OverlayState.MOVED, OverlayState.REPLACED_STUB, OverlayState.REMOVED_STUB ))


def make_overlay_paths(repo: Path, topic: str) -> tuple[Path, Path]:
  """
  Name the legacy and the current overlay file of one topic.

  Args:
    repo: The repository root.
    topic: The guideline topic.

  Returns:
    The legacy path under `docs/guidelines/` and the current path under `docs/guidelines/python/`.
  """
  name = _NAME_PATTERN.format(topic = topic)
  return repo / _OLD_DIR / name, repo / _NEW_DIR / name


def _read_is_stub(path: Path, topic: str) -> bool:
  """
  Report whether a file holds exactly the install stub of a topic.

  Args:
    path: An existing file.
    topic: The guideline topic.

  Returns:
    True when the file's bytes are the stub, with either line ending.

  Raises:
    OSError: When the file cannot be read.
  """

  # Decision: accept the CRLF form too, not only the LF bytes — install writes the stub in text mode, which on
  # Windows lands CRLF on disk, and a checkout with autocrlf converts it the same way

  # the file matches the stub in its LF or its CRLF form
  stub = install_phases.Phase5Overlay.build_stub_content(topic)
  return path.read_bytes() in ( stub.encode("utf-8"), stub.replace(_LF, _CRLF).encode("utf-8") )


def judge(repo: Path, topic: str) -> OverlayState:
  """
  Decide what adoption does with one topic's legacy overlay.

  Args:
    repo: The repository root.
    topic: The guideline topic.

  Returns:
    The state adoption reaches for the topic.

  Raises:
    ValueError: When the legacy path exists but is not a regular file.
    OSError: When a file cannot be read.
  """
  old, new = make_overlay_paths(repo, topic)

  # guard: no legacy overlay, nothing to adopt
  if not os.path.lexists(old):
    return OverlayState.ABSENT

  # guard: only a regular file can be adopted
  if not old.is_file():
    raise ValueError(f"{old} is not a regular file")

  # Domain(install.reconciliation):
  # # A legacy overlay is settled by what the two files hold
  # A legacy overlay moves to the current path when that path is free. A legacy overlay that is only the
  # install stub is dropped whenever the current path holds anything. A legacy overlay with real content
  # replaces a current file that is only the stub. When both carry real content, neither is touched and the
  # pair is left for the operator. The stub counts as the stub with either line ending.

  # a free current path, a stub legacy overlay, then a stub current file decide; anything else is kept
  if not os.path.lexists(new):
    return OverlayState.MOVED
  if _read_is_stub(old, topic):
    return OverlayState.REMOVED_STUB
  if new.is_file() and _read_is_stub(new, topic):
    return OverlayState.REPLACED_STUB
  return OverlayState.KEPT_BOTH


def adopt(repo: Path, *, dry_run: bool = False) -> dict[str, str]:
  """
  Settle every topic's legacy overlay in the repository.

  Guarantees:
    - A file with real content is never overwritten or removed; only a legacy overlay leaves its path, and only an
      install stub at the current path is replaced.
    - Every topic is judged before any file is written, so a topic that cannot be judged leaves every file exactly
      as read.
    - A dry run writes nothing and reports the states a real run reaches.
    - A second run right after a successful one finds no work left: every topic is `absent` or `kept-both`.

  Args:
    repo: The repository root.
    dry_run: Report without writing.

  Returns:
    Each topic mapped to the state it reached.

  Raises:
    ValueError: When a legacy path exists but is not a regular file.
    OSError: When a file cannot be read, moved or removed.
  """

  # Contract:
  # A file with real content is never overwritten or removed; only a legacy overlay leaves its path,
  # and only an install stub at the current path is replaced.

  # Contract:
  # Every topic is judged before any file is written, so a topic that cannot be judged leaves every
  # file exactly as read.

  # Contract:
  # A dry run writes nothing and reports the states a real run reaches.

  # Contract:
  # A second run right after a successful one finds no work left: every topic is `absent` or `kept-both`.

  # every topic is judged before anything is written
  states = { topic: judge(repo, topic) for topic in TOPICS }

  # a dry run returns the report as it stands
  if dry_run:
    return { topic: str(state) for topic, state in states.items() }

  # each topic with work moves its legacy overlay onto the current path, or drops it
  for topic, state in states.items():
    old, new = make_overlay_paths(repo, topic)
    if state in ( OverlayState.MOVED, OverlayState.REPLACED_STUB ):
      new.parent.mkdir(parents = True, exist_ok = True)
      old.replace(new)
    elif state == OverlayState.REMOVED_STUB:
      old.unlink()

  # the report names the state every topic reached
  return { topic: str(state) for topic, state in states.items() }


def main(argv: list[str]) -> int:
  """
  Run the `adopt-overlays` command and print its result as one JSON line.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when work remains and 1 when none does.
    - Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer "nothing to do".

  Args:
    argv: Command-line arguments without the program name: `--check`, `--dry-run` and `--cwd`.

  Returns:
    With `--check`, 0 when work remains and 1 when none does; 0 otherwise; 2 when the run failed.

  Raises:
    SystemExit: With exit code 2, when `argv` holds an unknown or malformed argument.
  """

  # Contract:
  # With `--check` the command writes nothing and exits 0 when work remains and 1 when none does;
  # the migration step's `applies_when` predicate builds on this answer.

  # Contract:
  # Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer
  # "nothing to do".

  # the flags the migration step and an operator pass
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-python adopt-overlays")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a check runs dry against the checkout toplevel of `--cwd`, else of the daemon's env var, else of the process cwd;
  # any failure exits 2
  try:
    result = adopt(python_locator.query_repo_root(args.cwd), dry_run = args.dry_run or args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"adopt-overlays: {error!r}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result, ensure_ascii = False))

  # only a check answers through its exit code
  if args.check:
    return 0 if any(state in WORK_STATES for state in result.values()) else 1
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
