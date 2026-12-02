#!/usr/bin/env python3

"""
PostToolUse body of the `lazy-js.check-style` hook.

`hooks/lazy-js.check-style.sh` is a thin bash shim that execs this script under
`"${LAZYCORTEX_PYTHON:-python3}"` with the hook payload on stdin.

Fires on:
- `Edit` / `Write` tool calls — narrowed here to a `.js`, `.mjs` or `.cjs` file.

Behavior (every branch exits 0; the hook never blocks an edit and writes nothing to disk):
- Not an Edit / Write of a JavaScript file, an unreadable payload, or no project directory: no-op.
  The project is the directory `CLAUDE_PROJECT_DIR` names; without the variable it is the root of
  the checkout the payload's `cwd` sits in (that directory itself outside git).
- The edited file is gone: no-op.
- `node` is missing, or older than the supported floor: one `additionalContext` line saying the
  style check did not run and why.
- `bin/jscf.cjs` is missing from the plugin: one `additionalContext` line saying so.
- `jscf` exits non-zero (a file that does not parse is an edit in progress), fails to start, or
  runs out of time: no-op.
- `jscf` reports finding lines, `<path>:<line>: note: [<check>] <message>`: they are emitted
  unchanged as `additionalContext`; the summary line and any other output are dropped.
- `jscf` reports nothing (a clean or excluded file): no-op.

`jscf` owns the exclude decision (`--honor-excludes`) and needs only `node`, no `node_modules`.
The two `node` calls are bounded by `VERSION_TIMEOUT` and `CHECK_TIMEOUT`; their sum plus
`MANIFEST_MARGIN` stays inside the limit `hooks/hooks.json` gives the hook, so the hook ends on
its own terms before the harness cuts it off.
`LAZYCORTEX_TOOL_NODE` names the node executable to use instead of the one on `PATH`; that
executable is taken as chosen and its version is not checked.

Contract (lazy-core.hook-writing § 1-3, 8, 9): § 1 script discipline · § 2 trigger gating ·
§ 3 branch determinism · § 8 logging · § 9 the daemon gate. Sections 4-7 are vacuous here: this
hook never writes to the working tree and never touches the git index. It does ask git for the
root of the checkout when `CLAUDE_PROJECT_DIR` is unset, so the shim checks
`LAZYCORTEX_HOOKS_ALLOW_LIST` before it starts this script, and a hook the list leaves out never
reaches the code below.
"""

from __future__ import annotations

import json
import os
import shutil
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
import js_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# the style checker this hook runs, shipped beside this script
_JSCF = Path(__file__).with_name("jscf.cjs")

# the tools whose writes are checked, and the file types the checker reads
_TOOLS = ( "Edit", "Write" )
_JS_SUFFIXES = ( ".js", ".mjs", ".cjs" )

# the payload fields that name the tool and the file it wrote
_TOOL_NAME_KEY = "tool_name"
_TOOL_INPUT_KEY = "tool_input"
_FILE_KEYS = ( "file_path", "path" )

# the payload field that names the directory the session works in
_CWD_KEY = "cwd"

# the marker jscf puts on every violation line, between the line number and the bracketed check name
_NOTE_MARKER = ": note:"

# the node executable on PATH, the variable that names another one, and the lowest supported major version
_NODE = "node"
_NODE_ENV = "LAZYCORTEX_TOOL_NODE"
_NODE_FLOOR = 24
_VERSION_FLAG = "--version"
_VERSION_PREFIX = "v"

# the variable that names the project the edited file belongs to
_PROJECT_ENV = "CLAUDE_PROJECT_DIR"

# the flag that makes an excluded path a no-op for jscf
_HONOR_EXCLUDES = "--honor-excludes"

# seconds the version probe of node may take, and seconds the checker run may take; a probe that runs out of
# time passes its node as usable, so the limit is generous enough for a machine busy with other work
VERSION_TIMEOUT = 10
CHECK_TIMEOUT = 10

# seconds of the limit hooks.json gives the hook that the two calls above leave free, for the start of the
# interpreter, the shim and the project lookup
MANIFEST_MARGIN = 10

# the lines told to the session when the style check could not run
_MSG_NO_NODE = ("lazy-js.check-style: node is not on PATH, so the style check of {file} did not run — install "
                "Node.js >= {floor}")
_MSG_OLD_NODE = ("lazy-js.check-style: node {version} is older than Node {floor}, so the style check of {file} did "
                 "not run — install Node.js >= {floor}")
_MSG_NO_JSCF = ("lazy-js.check-style: the plugin carries no bin/jscf.cjs, so the style check of {file} did not "
                "run — update or reinstall the lazycortex-js plugin")
_MSG_VIOLATIONS = "Style violations in {file}:\n\n{notes}"


# ----------------------------------------------------------------------------------------
def parse_edited_js_file(payload: str) -> str | None:
  """
  Extract the edited JavaScript file path from a PostToolUse hook payload.

  Args:
    payload: Raw PostToolUse JSON payload read from the hook's stdin.

  Returns:
    The edited file's path as reported by the payload, or None when the payload is not
    JSON, does not name an Edit/Write call, or does not target a `.js`, `.mjs` or `.cjs` file.
  """
  # guard: a payload that is not JSON names no file — the hook must never crash its trigger
  try:
    data = json.loads(payload)
  except ValueError:
    return None

  # guard: only an Edit / Write call carries a file the checker can read
  if not isinstance(data, dict) or data.get(_TOOL_NAME_KEY) not in _TOOLS:
    return None

  # guard: a payload without a tool_input object names no file
  if not isinstance(tool_input := data.get(_TOOL_INPUT_KEY), dict):
    return None

  # the file lands under `file_path`, or `path` on an older payload shape
  path = next(( tool_input[key] for key in _FILE_KEYS if tool_input.get(key) ), None)

  # guard: only a JavaScript file is the checker's to read
  if not isinstance(path, str) or not path.endswith(_JS_SUFFIXES):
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
  return str(js_locator.query_repo_root(cwd))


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
def find_node(report_path: str) -> tuple[str | None, str | None]:
  """
  Find the node executable the style checker runs under.

  Args:
    report_path: The edited file as the session reads it, named in the line told when no node can be used.

  Returns:
    The executable and no message when a usable node is found; no executable and the line to tell the session
    when node is missing or older than the supported floor.
  """
  chosen = os.environ.get(_NODE_ENV, "")

  # an executable the caller names is taken as chosen: its version is the caller's business
  if chosen and os.path.isfile(chosen):
    return chosen, None

  # guard: no node on PATH — the check cannot run, and the session is told once
  if ( node := shutil.which(_NODE) ) is None:
    return None, _MSG_NO_NODE.format(file = report_path, floor = _NODE_FLOOR)

  # a node that does not tell its version in time is treated as usable: the checker run decides
  try:
    reported = subprocess.run([ node, _VERSION_FLAG ], capture_output = True, text = True, check = False,
                              encoding = "utf-8", timeout = VERSION_TIMEOUT).stdout.strip()
  except (OSError, subprocess.SubprocessError):
    return node, None

  # the major version is the number between the leading `v` and the first dot
  major = reported.removeprefix(_VERSION_PREFIX).partition(".")[0]

  # guard: a node below the floor cannot run the checker
  if major.isdigit() and int(major) < _NODE_FLOOR:
    return None, _MSG_OLD_NODE.format(file = report_path, version = reported, floor = _NODE_FLOOR)
  return node, None


# ----------------------------------------------------------------------------------------
def collect_violations(real_file: str, *, project_dir: str, node: str) -> list[str]:
  """
  Collect the style-checker violation lines for a JavaScript file.

  Args:
    real_file: Absolute, resolved path of the JavaScript file to check.
    project_dir: Project root the checker runs from; the violation lines name the file relative to it.
    node: The node executable the checker runs under.

  Returns:
    Each `jscf` violation line for the file, or an empty list when the file is clean or excluded, when it does
    not parse, or when the checker could not be run to its end.
  """
  # jscf owns the exclude decision; --honor-excludes makes an excluded path a no-op.
  # jscf names the file relative to its working directory, so it runs from the project root
  try:
    result = subprocess.run(
      [ node, str(_JSCF), _HONOR_EXCLUDES, real_file ],
      capture_output = True, text = True, check = False, encoding = "utf-8", cwd = project_dir,
      timeout = CHECK_TIMEOUT,
    )
  except (OSError, subprocess.SubprocessError):
    return []

  # guard: a non-zero exit is a file that does not parse — an edit in progress, not a style problem
  if result.returncode != 0:
    return []
  return [ line for line in ( result.stdout + result.stderr ).splitlines() if _NOTE_MARKER in line ]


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
  Check the edited JavaScript file's style and report violations to the invoking session.

  Returns:
    Process exit code; always 0, since a style problem is reported through
    `additionalContext` rather than through hook failure.
  """
  payload = sys.stdin.read()
  path = parse_edited_js_file(payload)

  # guard: no JavaScript edit — nothing to check
  if path is None:
    return 0

  # guard: no project to report against — nothing to check
  if ( project_dir := find_project_dir(payload) ) is None:
    return 0

  # the checker reads the file a symlink points at
  real_file = os.path.realpath(path)

  # guard: a file that is gone by now has nothing to check
  if not os.path.isfile(real_file):
    return 0

  # the file as the session reads it in every message below
  report_path = format_report_path(real_file, project_dir)

  # guard: a plugin without its checker cannot check anything, and the session is told
  if not _JSCF.is_file():
    emit_context(_MSG_NO_JSCF.format(file = report_path))
    return 0

  # guard: no usable node — the session is told why the check did not run
  node, problem = find_node(report_path)
  if node is None:
    emit_context(problem or "")
    return 0

  # a clean, excluded or unparsable file yields no violation line, and the hook stays silent
  if not ( notes := collect_violations(real_file, project_dir = project_dir, node = node) ):
    return 0

  # the violations reach the session as PostToolUse additionalContext
  emit_context(_MSG_VIOLATIONS.format(file = report_path, notes = "\n".join(notes)))
  return 0


if __name__ == "__main__":
  sys.exit(main())
