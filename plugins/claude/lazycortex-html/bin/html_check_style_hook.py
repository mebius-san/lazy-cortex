#!/usr/bin/env python3

"""
PostToolUse body of the `lazy-html.check-style` hook.

`hooks/lazy-html.check-style.sh` is a thin bash shim that execs this script under
`"${LAZYCORTEX_PYTHON:-python3}"` with the hook payload on stdin.

Fires on:
- `Edit` / `Write` tool calls — narrowed here to a file whose name ends with one of the extensions the plugin
  manifest declares under `provides_languages`.

Behavior (every branch exits 0; the hook never blocks an edit and writes nothing to disk):
- Not an Edit / Write, an unreadable payload (not text, not JSON, nested too deep), or no project directory: no-op.
- The edited file is gone, or is not a file: no-op.
- The file is of no kind the plugin checks (another extension, a minified style sheet, a file inside a
  dependency folder, vendored code, a virtual environment or the settings folder of an Obsidian vault): no-op.
- A glob of `html.exclude` in the project's `.claude/lazy.settings.json` matches the file: no-op.
- The settings or the plugin manifest cannot be read: no-op.
- `hcf` fails to start or runs out of time: no-op.
- `hcf` reports `: note:` lines: they are emitted as `additionalContext`; a byte of its output that is not UTF-8
  is replaced, never fatal.
- `hcf` reports nothing (a clean file): no-op, nothing printed.

`hcf` checks any file it is named, so the exclude decision is taken here, before it runs.

Contract (lazy-core.hook-writing § 1-3, 8, 9): § 1 script discipline · § 2 trigger gating ·
§ 3 branch determinism · § 8 logging · § 9 the daemon gate. Sections 4-7 are vacuous here: this hook never
writes to the working tree and never touches the git index. It does ask git, through the plugin locator, for
the repository root and the settings root, so the shim checks `LAZYCORTEX_HOOKS_ALLOW_LIST` before it starts
this script: when the variable is set and does not name `lazy-html.check-style`, the shim exits 0 and a hook
the list leaves out never reaches the code below. Unset, the hook runs as before.
"""

from __future__ import annotations

import fnmatch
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
import html_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_files import (  # noqa: E402
  CheckSettings,
  CheckSetupError,
  FileLister,
)


# the style checker this hook runs, shipped beside this script
_HCF = _BIN / "hcf.py"

# the tools whose writes are checked
_TOOLS = ( "Edit", "Write" )

# the payload fields that name the tool and the file it wrote
_TOOL_NAME_KEY = "tool_name"
_TOOL_INPUT_KEY = "tool_input"
_FILE_KEYS = ( "file_path", "path" )

# the marker hcf puts on every finding line
_NOTE_MARKER = ": note:"

# the variable that names the project the edited file belongs to
_PROJECT_ENV = "CLAUDE_PROJECT_DIR"

# the flag that names the directory hcf works in
_CWD_FLAG = "--cwd"

# seconds the checker may take; the hook's own budget in hooks.json is larger
_TIMEOUT = 10

# the encoding of the checker's output, and the handler that keeps an output line with a bad byte instead of
# failing on it
_ENCODING = "utf-8"
_DECODE_REPLACED = "replace"

# the text told to the session when the checker left findings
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
def find_report_path(edited_file: str, project_dir: str) -> str | None:
  """
  Find the path under which an edited file is reported, when the file is one the hook checks.

  Notes:
    - Reads the settings file of the project and the plugin manifest, and runs `git` to find the repository root.

  Args:
    edited_file: Absolute path of the edited file as the edit named it; a link is not resolved.
    project_dir: Absolute path of the project the file belongs to.

  Returns:
    The path relative to the repository root, or the absolute path for a file outside it, when the file is one
    the plugin checks and no `html.exclude` glob of the project matches it; None otherwise, including when the
    settings or the plugin manifest cannot be read.
  """

  # Domain(htmltool.scan-scope):
  # # Which edited file is checked on the spot
  # A file is checked right after it is edited when it is one of the files a markup check reads: its name
  # ends with an extension the plugin declares for its languages, and it is neither a minified style sheet
  # nor inside a dependency folder, vendored code, a virtual environment or the settings folder of an
  # Obsidian vault. Unlike a file named to the checker by hand, an
  # edited file obeys the exclude globs of its project: an edit under an excluded path is checked by
  # nothing, because the project has said those files are not its own to keep clean. A project whose
  # settings cannot be read gets no check on edit at all, rather than a check of a guessed scope.

  # the globs the project leaves out, and the file as a markup check would take it; a file of another kind
  # gives no target
  try:
    settings = CheckSettings.load(html_locator.query_settings_root(project_dir))
    targets = FileLister(html_locator.query_repo_root(project_dir)).find_all_targets([ Path(edited_file) ])
  except CheckSetupError:
    return None

  # guard: a file of no checked kind, or one the project leaves out, is not checked
  if not targets or any(fnmatch.fnmatch(targets[0].rel, pattern) for pattern in settings.exclude):
    return None
  return targets[0].rel


# ----------------------------------------------------------------------------------------
def collect_violations(edited_file: str, *, project_dir: str) -> list[str]:
  """
  Collect the style-checker finding lines for one file.

  Notes:
    - Runs the `hcf` phase on the file from the project directory.
    - Output of the checker that is not UTF-8 is read with replacement characters and never raises.

  Args:
    edited_file: Absolute path of the file to check as the edit named it.
    project_dir: Project directory the checker runs from.

  Returns:
    Each `hcf` finding line for the file, or an empty list when the file is clean or when the checker could not
    be run to its end.
  """
  # hcf reads the settings of the directory it works in, so it works in the project
  try:
    result = subprocess.run(
      [ sys.executable, str(_HCF), _CWD_FLAG, project_dir, edited_file ],
      capture_output = True, text = True, check = False, encoding = _ENCODING, errors = _DECODE_REPLACED,
      cwd = project_dir, timeout = _TIMEOUT,
    )
  except (OSError, subprocess.SubprocessError):
    return []
  return [ line for line in result.stdout.splitlines() if _NOTE_MARKER in line ]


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

  Returns:
    Process exit code; always 0, since a style problem is reported through `additionalContext` rather than
    through hook failure.
  """
  # guard: a payload that cannot be read as text names no file
  try:
    payload = sys.stdin.read()
  except (OSError, UnicodeDecodeError):
    return 0

  # the file the call wrote, and the project it belongs to
  path = parse_edited_file(payload)
  project_dir = os.environ.get(_PROJECT_ENV, "")

  # guard: no Edit / Write of a file, or no project to report against — nothing to check
  if path is None or not os.path.isdir(project_dir):
    return 0

  # the edited file by its own name and place; a link is judged as the link, as the checker lists it
  edited_file = os.path.abspath(path)

  # guard: a file that is gone by now has nothing to check
  if not os.path.isfile(edited_file):
    return 0

  # guard: a file of another kind, or one the project excludes, is not this hook's to check
  if ( report_path := find_report_path(edited_file, project_dir) ) is None:
    return 0

  # a clean file yields no finding line, and the hook stays silent
  if not ( notes := collect_violations(edited_file, project_dir = project_dir) ):
    return 0

  # the findings reach the session as PostToolUse additionalContext
  emit_context(_MSG_VIOLATIONS.format(file = report_path, notes = "\n".join(notes)))
  return 0


if __name__ == "__main__":
  sys.exit(main())
