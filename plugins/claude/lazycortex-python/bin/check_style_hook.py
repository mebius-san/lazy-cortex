#!/usr/bin/env python3
"""
PostToolUse body of the `lazy-python.check-style` hook.

`hooks/lazy-python.check-style.sh` is a thin bash shim that execs this script under
`"${LAZYCORTEX_PYTHON:-python3}"` with the hook payload on stdin. Narrows to an Edit or
Write of a `.py` file, skips a file that does not currently compile (an edit still in
progress), then runs `pcf.py --honor-excludes` so `pcf` owns the exclude decision. Prints
a PostToolUse `additionalContext` JSON payload carrying every `: note:` violation line,
and exits 0 on every path. Exists so the hook needs no `jq`, which is absent from Git Bash
on Windows.

The project is the directory `CLAUDE_PROJECT_DIR` names, else the root of the checkout the
payload's `cwd` sits in. A plugin without its checker tells the session in one line that the
check did not run. The checker run is bounded by `CHECK_TIMEOUT`; that bound plus
`MANIFEST_MARGIN` stays inside the limit `hooks/hooks.json` gives the hook, so the hook ends on
its own terms before the harness cuts it off, and a run that runs out of time is a no-op.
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
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# the style checker this hook runs, shipped beside this script
_PCF = Path(__file__).with_name("pcf.py")

# the tools whose writes are checked, and the only file type the checker reads
_TOOLS = ("Edit", "Write")
_PY_SUFFIX = ".py"

# the marker pcf puts on every violation line
_NOTE_MARKER = ": note:"

# the variable that names the project the edited file belongs to, and the payload field that names the directory
# the session works in
_PROJECT_ENV = "CLAUDE_PROJECT_DIR"
_CWD_KEY = "cwd"

# seconds the checker run may take, generous enough for a machine busy with other work
CHECK_TIMEOUT = 10

# seconds of the limit hooks.json gives the hook that the checker run leaves free, for the start of the
# interpreter, the shim and the project lookup
MANIFEST_MARGIN = 10

# the lines told to the session: the style check could not run, and the violations found
_MSG_NO_PCF = ("lazy-python.check-style: the plugin carries no bin/pcf.py, so the style check of {file} did not "
               "run — update or reinstall the lazycortex-python plugin")
_MSG_VIOLATIONS = "Style violations in {file}:\n\n{notes}"


# ----------------------------------------------------------------------------------------
def parse_edited_py_file(payload: str) -> str | None:
  """
  Extract the edited `.py` file path from a PostToolUse hook payload.

  Args:
    payload: Raw PostToolUse JSON payload read from the hook's stdin.

  Returns:
    The edited file's path as reported by the payload, or None when the payload is not
    JSON, does not name an Edit/Write call, or does not target a `.py` file.
  """
  # guard: a payload that is not JSON names no file — the hook must never crash its trigger
  try:
    data = json.loads(payload)
  except ValueError:
    return None

  # guard: only an Edit / Write call carries a file the checker can read
  if not isinstance(data, dict) or data.get("tool_name") not in _TOOLS:
    return None

  # guard: a payload without a tool_input object names no file
  if not isinstance(tool_input := data.get("tool_input"), dict):
    return None

  # the file lands under `file_path`, or `path` on an older payload shape
  path = tool_input.get("file_path") or tool_input.get("path")

  # guard: only a .py file is the checker's to read
  if not isinstance(path, str) or not path.endswith(_PY_SUFFIX):
    return None
  return path


# ----------------------------------------------------------------------------------------
def find_project_dir(payload: str) -> str | None:
  """
  Find the project the edited file is checked and reported against.

  Args:
    payload: Raw PostToolUse JSON payload read from the hook's stdin.

  Returns:
    The directory `CLAUDE_PROJECT_DIR` names when it is one; else the root of the checkout the payload's `cwd`
    sits in, that directory itself outside git; None when neither names an existing directory.
  """
  named = os.environ.get(_PROJECT_ENV, "")

  # the variable the session sets decides whenever it names a directory
  if os.path.isdir(named):
    return named

  # guard: a payload that is not a JSON object carries no working directory
  try:
    data = json.loads(payload)
  except ValueError:
    return None
  cwd = data.get(_CWD_KEY) if isinstance(data, dict) else None

  # guard: a working directory that is missing, empty, no text or no directory names no project
  if not isinstance(cwd, str) or not os.path.isdir(cwd):
    return None
  return str(python_locator.query_repo_root(cwd))


# ----------------------------------------------------------------------------------------
def format_report_path(real_file: str, project_dir: str) -> str:
  """
  Render a file path for display, relative to the project directory when possible.

  Args:
    real_file: Resolved absolute path of the checked file.
    project_dir: Absolute path of the project root to relativize against.

  Returns:
    The path relative to `project_dir` when `real_file` lies inside it, otherwise
    `real_file` unchanged.
  """
  # a file inside the project is reported repo-relative, anything else as its absolute path
  try:
    return Path(real_file).relative_to(os.path.realpath(project_dir)).as_posix()
  except ValueError:
    return real_file


# ----------------------------------------------------------------------------------------
def collect_violations(real_file: str, *, project_dir: str) -> list[str]:
  """
  Collect the style-checker violation lines for a Python file.

  Skips a file that does not currently compile, treating it as an edit still in progress
  rather than a style violation.

  Args:
    real_file: Absolute, resolved path of the Python file to check.
    project_dir: Project root the checker runs from; the violation lines name the file relative to it.

  Returns:
    Each `pcf` violation line for the file, or an empty list when the file is clean,
    excluded, or does not compile, or when the checker could not be run to its end.
  """
  # guard: a file that does not parse is an edit in progress, not a style problem
  try:
    compile(Path(real_file).read_bytes(), real_file, "exec", dont_inherit = True)
  except (OSError, SyntaxError, ValueError):
    return []

  # pcf owns the exclude decision; --honor-excludes makes an excluded path a no-op.
  # pcf names the file relative to its working directory, so it runs from the project root
  try:
    result = subprocess.run(
      [ sys.executable, str(_PCF), "--honor-excludes", real_file ],
      capture_output = True, text = True, check = False, encoding = "utf-8", cwd = project_dir,
      timeout = CHECK_TIMEOUT,
    )
  except (OSError, subprocess.SubprocessError):
    return []

  # every violation line pcf reports
  return [ line for line in (result.stdout + result.stderr).splitlines() if _NOTE_MARKER in line ]


# ----------------------------------------------------------------------------------------
def emit_context(message: str) -> None:
  """
  Tell the invoking session one message through the PostToolUse hook output.

  Args:
    message: The text the session reads as additional context.
  """
  # waiver: external-format field names of the Claude Code hook output, not internal keys
  print(json.dumps({ "hookSpecificOutput": { "hookEventName": "PostToolUse", "additionalContext": message } }))


# ----------------------------------------------------------------------------------------
def main() -> int:
  """
  Check the edited Python file's style and report violations to the invoking session.

  Returns:
    Process exit code; always 0, since a style problem is reported through
    `additionalContext` rather than through hook failure.
  """
  payload = sys.stdin.read()
  path = parse_edited_py_file(payload)

  # guard: no .py edit — nothing to check
  if path is None:
    return 0

  # guard: no project to report against — nothing to check
  if ( project_dir := find_project_dir(payload) ) is None:
    return 0

  # the checker reads the file a symlink points at, and the session reads it by its project-relative name
  real_file = os.path.realpath(path)
  report_path = format_report_path(real_file, project_dir)

  # guard: a plugin without its checker cannot check anything, and the session is told
  if not _PCF.is_file():
    emit_context(_MSG_NO_PCF.format(file = report_path))
    return 0

  # guard: a clean, excluded or unparsable file yields no violation line, and the hook stays silent
  if not ( notes := collect_violations(real_file, project_dir = project_dir) ):
    return 0

  # the violations reach the session as PostToolUse additionalContext
  emit_context(_MSG_VIOLATIONS.format(file = report_path, notes = "\n".join(notes)))
  return 0


if __name__ == "__main__":
  sys.exit(main())
