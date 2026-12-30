#!/usr/bin/env python3

"""
PostToolUse body of the `lazy-data.check-style` hook.

`hooks/lazy-data.check-style.sh` is a thin bash shim that execs this script under
`"${LAZYCORTEX_PYTHON:-python3}"` with the hook payload on stdin.

Fires on:
- `Edit` / `Write` tool calls — narrowed here to a file whose name ends with one of the extensions the plugin
  manifest declares under `provides_languages`.

Behavior (every branch exits 0; the hook never blocks an edit and writes nothing to disk):
- Not an Edit / Write, an unreadable payload (not text, not JSON, nested too deep), or no project directory: no-op.
  The project is the directory `CLAUDE_PROJECT_DIR` names; without the variable it is the root of the checkout
  the payload's `cwd` sits in (that directory itself outside git).
- The edited file is gone, or is not a file: no-op.
- The file is of no kind the plugin checks (another extension, or a file the built-in rule skips and `include` does
  not bring back), or the plugin manifest or the settings that decide on a skipped file cannot be read: no-op.
- `bin/dcf.py` is missing from the plugin: one `additionalContext` line saying the style check did not run.
- `dcf` cannot start on the project's settings (it exits 2): one `additionalContext` line saying the style check
  did not run and why.
- `dcf` exits 1 (the file cannot be read or parsed — an edit in progress), fails to start as a process, or runs
  out of time: no-op.
- A glob of `exclude` in `[data.dcf]` of the nearest `project.toml` at or above the file matches it: `dcf` leaves
  the file out, so nothing is printed.
- `dcf` reports `: note:` lines: they are emitted as `additionalContext`; a byte of its output that is not UTF-8
  is replaced, never fatal.
- `dcf` reports nothing (a clean file): no-op, nothing printed.

The edited file is resolved through its links first. `dcf --honor-excludes` owns the exclude decision, and the
findings and the header name the file relative to the project directory. The `dcf` call is bounded by
`CHECK_TIMEOUT`; with `MANIFEST_MARGIN` it stays inside the limit `hooks/hooks.json` gives the hook, so the hook
ends on its own terms before the harness cuts it off.

Contract (lazy-core.hook-writing § 1-3, 8, 9): § 1 script discipline · § 2 trigger gating ·
§ 3 branch determinism · § 8 logging · § 9 the daemon gate. Sections 4-7 are vacuous here: this hook never
writes to the working tree and never touches the git index. It does ask git, through the plugin locator, for
the repository root and the checkout that bounds the settings lookup, so the shim checks
`LAZYCORTEX_HOOKS_ALLOW_LIST` before it starts this script: when the variable is set and does not name
`lazy-data.check-style`, the shim exits 0 and a hook the list leaves out never reaches the code below. Unset, the
hook runs as before.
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
import data_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_files import (  # noqa: E402
  CheckSetupError,
  FileLister,
)


# the style checker this hook runs, shipped beside this script
_DCF = _BIN / "dcf.py"

# the tools whose writes are checked
_TOOLS = ( "Edit", "Write" )

# the payload fields that name the tool and the file it wrote
_TOOL_NAME_KEY = "tool_name"
_TOOL_INPUT_KEY = "tool_input"
_FILE_KEYS = ( "file_path", "path" )

# the marker dcf puts on every finding line
_NOTE_MARKER = ": note:"

# the variable that names the project the edited file belongs to, and the payload field of the session's directory
_PROJECT_ENV = "CLAUDE_PROJECT_DIR"
_CWD_KEY = "cwd"

# the flag that names the directory dcf works in, and the one that hands it the exclude decision
_CWD_FLAG = "--cwd"
_HONOR_EXCLUDES_FLAG = "--honor-excludes"

# seconds the checker run may take
CHECK_TIMEOUT = 10

# seconds of the limit hooks.json gives the hook that the call above leaves free, for the start of the interpreter,
# the shim and the project lookup
MANIFEST_MARGIN = 10

# the exit status of a checker that could not start, as opposed to one that met a file it cannot read
_EXIT_SETUP = 2

# the encoding of the checker's output, and the handler that keeps an output line with a bad byte instead of
# failing on it
_ENCODING = "utf-8"
_DECODE_REPLACED = "replace"

# the lines told to the session when the style check could not run, and the text told when the checker left findings
_MSG_NO_DCF = ("lazy-data.check-style: the plugin carries no bin/dcf.py, so the style check of {file} did not "
               "run — update or reinstall the lazycortex-data plugin")
_MSG_DCF_SETUP = "lazy-data.check-style: {error}, so the style check of {file} did not run — repair what it names"
_MSG_VIOLATIONS = "Style violations in {file}:\n\n{notes}"


# ----------------------------------------------------------------------------------------
def parse_edited_file(payload: str) -> str | None:
  """
  Extract the edited file path from a PostToolUse hook payload.

  Args:
    payload: Raw PostToolUse JSON payload read from the hook's stdin.

  Returns:
    The file path the payload names for an Edit / Write call, or None when the payload is not JSON, is nested too
    deep to parse, names another tool, or names no file.
  """
  # guard: a payload that is not JSON names no file — the hook must never crash its trigger
  try:
    data = json.loads(payload)
  except (ValueError, RecursionError):
    return None

  # guard: only an Edit / Write call carries a file the checker can read
  if not isinstance(data, dict) or data.get(_TOOL_NAME_KEY) not in _TOOLS:
    return None

  # guard: a payload without a tool_input object names no file
  if not isinstance(tool_input := data.get(_TOOL_INPUT_KEY), dict):
    return None

  # the file lands under `file_path`, or `path` on an older payload shape
  path = next(( tool_input[key] for key in _FILE_KEYS if tool_input.get(key) ), None)
  return path if isinstance(path, str) else None


# ----------------------------------------------------------------------------------------
def find_project_dir(payload: str) -> str | None:
  """
  Find the project the edited file is checked and reported against.

  Notes:
    - Reads the `CLAUDE_PROJECT_DIR` environment variable, and runs `git` to find the root of the checkout the
      payload's working directory sits in.

  Args:
    payload: Raw PostToolUse JSON payload read from the hook's stdin.

  Returns:
    The directory `CLAUDE_PROJECT_DIR` names when it is one; else the root of the checkout the payload's `cwd`
    sits in, that directory itself outside git; None when neither names an existing directory.
  """

  # the variable the session sets decides whenever it names a directory
  named = os.environ.get(_PROJECT_ENV, "")
  if os.path.isdir(named):
    return named

  # guard: a payload that is not a JSON object carries no working directory
  try:
    data = json.loads(payload)
  except (ValueError, RecursionError):
    return None
  cwd = data.get(_CWD_KEY) if isinstance(data, dict) else None

  # guard: a working directory that is missing, empty, no text or no directory names no project
  if not isinstance(cwd, str) or not os.path.isdir(cwd):
    return None
  return str(data_locator.query_repo_root(cwd))


# ----------------------------------------------------------------------------------------
def is_checked_kind(real_file: str, project_dir: str) -> bool:
  """
  Tell whether an edited file is of a kind the hook checks.

  Notes:
    - Reads the plugin manifest, and runs `git` to find the repository root.
    - Only for a file the built-in rule skips, reads the nearest `project.toml` and may run `git` again.

  Args:
    real_file: Resolved absolute path of the edited file.
    project_dir: Absolute path of the project the file belongs to.

  Returns:
    True when the file is one a data check reads; False otherwise, including when the plugin manifest, or the
    settings that decide on a skipped file, cannot be read.
  """

  # Domain(datatool.scan-scope):
  # # Which edited file is checked on the spot
  # A file is checked right after it is edited when it is one of the files a data check reads: its name
  # ends with an extension the plugin declares for its languages, and it is not a file that programs write,
  # unless the project's include globs bring it back. Unlike a file named to the checker by hand, an edited
  # file obeys the exclude globs of its project: an edit under an excluded path is checked by nothing, because
  # the project has said those files are not its own to keep clean. The edited file is judged by the file its
  # links resolve to.

  # the file as a data check would take it; a file of another kind gives no target
  try:
    return bool(FileLister(data_locator.query_repo_root(project_dir)).find_all_targets([ Path(real_file) ]))
  except CheckSetupError:
    return False


# ----------------------------------------------------------------------------------------
def format_report_path(real_file: str, project_dir: str) -> str:
  """
  Render a file path for display, relative to the project directory when possible.

  Args:
    real_file: Resolved absolute path of the checked file.
    project_dir: Absolute path of the project root to relativize against.

  Returns:
    The path relative to `project_dir` when `real_file` lies inside it, otherwise `real_file` unchanged.
  """

  # a file inside the project is reported project-relative, anything else as its absolute path
  try:
    return Path(real_file).relative_to(os.path.realpath(project_dir)).as_posix()
  except ValueError:
    return real_file


# ----------------------------------------------------------------------------------------
def collect_violations(real_file: str, *, project_dir: str) -> tuple[list[str], str | None]:
  """
  Collect the style-checker finding lines for one file.

  Notes:
    - Runs the `dcf` phase on the file from the project directory, with the project's exclude globs honoured.
    - Output of the checker that is not UTF-8 is read with replacement characters and never raises.

  Args:
    real_file: Resolved absolute path of the file to check.
    project_dir: Project directory the checker runs from; the finding lines name the file relative to it.

  Returns:
    A pair: the `dcf` finding lines for the file, and the error that kept the checker from starting, or None. The
    lines are empty when the file is clean or excluded, cannot be read or parsed, or the checker could not be run
    to its end.
  """
  # dcf owns the exclude decision, and names the file relative to the project it works in
  try:
    result = subprocess.run(
      [ sys.executable, str(_DCF), _CWD_FLAG, project_dir, _HONOR_EXCLUDES_FLAG, real_file ],
      capture_output = True, text = True, check = False, encoding = _ENCODING, errors = _DECODE_REPLACED,
      cwd = project_dir, timeout = CHECK_TIMEOUT,
    )
  except (OSError, subprocess.SubprocessError):
    return [], None

  # guard: a checker that could not start says why on its last line of standard error
  if result.returncode == _EXIT_SETUP:
    lines = result.stderr.strip().splitlines()
    return [], lines[-1] if lines else f"{_DCF.name} could not start"

  # guard: any other non-zero exit is a file that cannot be read or parsed — an edit in progress
  if result.returncode != 0:
    return [], None
  return [ line for line in result.stdout.splitlines() if _NOTE_MARKER in line ], None


# ----------------------------------------------------------------------------------------
def emit_context(message: str) -> None:
  """
  Tell the invoking session one message through the PostToolUse hook output.

  Notes:
    - Prints the hook output to standard output.

  Args:
    message: The text the session reads as additional context.
  """
  # waiver: external-format field names of the Claude Code hook output, not internal keys
  print(json.dumps({ "hookSpecificOutput": { "hookEventName": "PostToolUse", "additionalContext": message } }))


# ----------------------------------------------------------------------------------------
def main() -> int:
  """
  Check the style of the edited file and report findings to the invoking session.

  A payload that is not text is a no-op.

  Notes:
    - Reads the hook payload from standard input and prints at most one `additionalContext` message to standard
      output.

  Returns:
    Process exit code; always 0, since a style problem is reported through `additionalContext` rather than
    through hook failure.
  """
  # guard: a payload that cannot be read as text names no file
  try:
    payload = sys.stdin.read()
  except (OSError, UnicodeDecodeError):
    return 0

  # the file the call wrote
  path = parse_edited_file(payload)

  # guard: no Edit / Write of a file — nothing to check
  if path is None:
    return 0

  # guard: no project to report against — nothing to check
  if ( project_dir := find_project_dir(payload) ) is None:
    return 0

  # the edited file with its links resolved
  real_file = os.path.realpath(path)

  # guard: a file that is gone by now has nothing to check
  if not os.path.isfile(real_file):
    return 0

  # guard: a file of another kind is not this hook's to check
  if not is_checked_kind(real_file, project_dir):
    return 0

  # the file as the session reads it in every message below
  report_path = format_report_path(real_file, project_dir)

  # guard: a plugin without its checker cannot check anything, and the session is told
  if not _DCF.is_file():
    emit_context(_MSG_NO_DCF.format(file = report_path))
    return 0

  # guard: a checker that could not start is told to the session with its reason
  notes, problem = collect_violations(real_file, project_dir = project_dir)
  if problem is not None:
    emit_context(_MSG_DCF_SETUP.format(error = problem, file = report_path))
    return 0

  # guard: a clean, excluded or unreadable file yields no finding line, and the hook stays silent
  if not notes:
    return 0

  # the findings reach the session as PostToolUse additionalContext
  emit_context(_MSG_VIOLATIONS.format(file = report_path, notes = "\n".join(notes)))
  return 0


if __name__ == "__main__":
  sys.exit(main())
