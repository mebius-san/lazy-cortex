from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from sandbox_scope import is_granted  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# Name of Claude Code's shell tool in a stream-json transcript
_BASH_TOOL = "Bash"
# Stream-json frame and content-block fields the parser reads
_FIELD_TYPE = "type"
_FIELD_MESSAGE = "message"
_FIELD_CONTENT = "content"
_FIELD_NAME = "name"
_FIELD_ID = "id"
_FIELD_INPUT = "input"
_FIELD_COMMAND = "command"
_FIELD_BACKGROUND = "run_in_background"
_FIELD_TOOL_USE_ID = "tool_use_id"
_FIELD_IS_ERROR = "is_error"
_FIELD_TEXT = "text"
# Content-block types of a tool call and of its result
_BLOCK_TOOL_USE = "tool_use"
_BLOCK_TOOL_RESULT = "tool_result"
_BLOCK_TEXT = "text"

# The text the tool returns at once for a command it moved to the background, which says nothing of how it ends
_BACKGROUND_NOTICE = "Command running in background"

# Decision: detect a refusal from the operating system's own error text, not from a Claude Code marker — Claude Code
# documents a marked report only for a refused network connection; a refused file write reaches the transcript as
# the plain error the tool printed (`Operation not permitted` from the macOS sandbox, `Read-only file system` from
# the Linux one; https://code.claude.com/docs/en/sandboxing.md).

# The error texts the confinement's refusal of a write reaches a tool as
_REFUSAL = r"(?:Operation not permitted|Read-only file system)"
# A refusal a Python program raised: the error text first, the path after it in single quotes, or in double quotes
# when the path itself holds a single quote
_PYTHON_REFUSAL = re.compile(_REFUSAL + r""":\s*(?:'(?P<single>/[^'\n]+)'|"(?P<double>/[^"\n]+)")""")
# The named groups the Python pattern captures the refused location in, one per quote
_PYTHON_GROUPS = ( "single", "double" )
# A refusal a tool printed: the error text after the separator that ends the message part naming the path
_TOOL_REFUSAL = re.compile(r":[ \t]*" + _REFUSAL)
# The separator between the parts of a tool's message (`<tool>: <detail>: <path>: <error>`)
_PART_SEPARATOR = ": "
# The characters that may stand right before the leading slash of a path in a tool's message, each mapped to the
# quote that closes a path it opens; whitespace may stand there too and opens nothing
_PATH_OPENERS = { "'": "'", '"': '"', "\u2018": "\u2019", "`": "'", "(": ")" }

# The operators that end one subcommand of a shell call and start the next, `||` before `|` so it is read whole
_CHAIN_OPERATORS = ( "&&", "||", ";", "|", "\n" )
# The quote characters inside which a chain operator is text, not a separator
_QUOTES = ( "'", '"' )
# The opening of a heredoc in a command line, with the word that closes it
_HEREDOC = re.compile(r"(?<!<)<<(?!<)(?P<dash>-?)[ \t]*(?P<quote>['\"]?)(?P<word>[A-Za-z_][A-Za-z0-9_]*)(?P=quote)")
# The names of the groups holding the dash that lets the closing word stand after tabs, and that word
_HEREDOC_DASH = "dash"
_HEREDOC_WORD = "word"
# The quote inside which a backslash is an ordinary character
_RAW_QUOTE = "'"
# The character that takes the next one's meaning away, and the one that opens a comment at a word's start
_ESCAPE = "\\"
_COMMENT = "#"
_LINE_END = "\n"
# The wildcard of a command pattern, matching any run of characters
_PATTERN_WILDCARD = "*"
# The endings that make a command pattern match its command with or without arguments: the current ` *` and the
# legacy `:*`
_PATTERN_PREFIX_ENDINGS = ( " *", ":*" )

# A command that runs a plugin's check or test wrapper: `chk-<language>` or `tst-<language>`, bare or as
# `cli/<name>`, the path in quotes or not
_CHECK_COMMAND = re.compile(
  r"(?:^|[\s/;&|(])(?:chk|tst)-[a-z0-9]+(?=$|[\s;&|)])"
  r"|(?P<quote>[\"'])[^\s\"']*/(?:chk|tst)-[a-z0-9]+(?P=quote)"
)

# A path the shell gives a process substitution: the descriptor its output or input is read or written through
_DESCRIPTOR_PATH = re.compile(r"/dev/fd/[0-9]+")
# A process substitution written in a command line, reading `<(...)` or writing `>(...)`
_PROCESS_SUBSTITUTION = re.compile(r"[<>]\(")


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class BashRun:
  """
  One shell command a session ran through Claude Code's shell tool, with what it printed.

  Attributes:
    command: The command line as the session issued it.
    output: The text the tool returned for it; empty when no result was recorded.
    is_error: Whether the tool reported the command as failed.
    is_finished: Whether the tool's result was given after the command had ended; false for a command sent to the
      background and for one with no recorded result.
  """

  # the command line as the session issued it
  command: str
  # the text the tool returned for the command
  output: str
  # whether the tool reported the command as failed
  is_error: bool
  # whether the result was given after the command had ended
  is_finished: bool = True


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class SandboxDenial:
  """
  A check command whose writes the sandbox refused.

  Attributes:
    command: The command line of the check.
    paths: The refused locations, in the order the output names them, each once.
    position: The place of the check's call among the shell calls of the session, counted from zero; two denials that
      differ only in it are equal.
  """

  # the command line of the check
  command: str
  # the refused locations, each once
  paths: tuple[str, ...]
  # the place of the call among the session's shell calls, no part of what was refused
  position: int = field(default = 0, compare = False)


def _read_frames(stream: str) -> list[dict]:
  """
  Parse the JSON objects of a stream-json transcript, skipping every line that is not one.

  Args:
    stream: The transcript, one JSON document per line.

  Returns:
    The parsed objects in transcript order.
  """
  frames: list[dict] = []
  for line in stream.splitlines():
    # guard: a line that is not JSON (a stray diagnostic) carries no frame
    try:
      frame = json.loads(line)
    except json.JSONDecodeError:
      continue

    # only an object can carry a message
    if isinstance(frame, dict):
      frames.append(frame)
  return frames


def _read_blocks(frame: dict) -> list[dict]:
  """
  Return the content blocks of one frame's message.

  Args:
    frame: One parsed transcript frame.

  Returns:
    The message's content blocks that are objects; empty when the frame carries none.
  """
  message = frame.get(_FIELD_MESSAGE)
  content = message.get(_FIELD_CONTENT) if isinstance(message, dict) else None
  return [ block for block in content if isinstance(block, dict) ] if isinstance(content, list) else []


def _read_result_text(content: object) -> str:
  """
  Flatten the content of one tool result into text.

  Args:
    content: The result's `content` value: a string, or a list of text blocks.

  Returns:
    The result text, text blocks joined by newlines; empty for any other shape.
  """

  # guard: the plain form is the text itself
  if isinstance(content, str):
    return content

  # the block form joins its text blocks
  parts = [ block.get(_FIELD_TEXT) for block in content if isinstance(block, dict)
            and block.get(_FIELD_TYPE) == _BLOCK_TEXT ] if isinstance(content, list) else []
  return "\n".join(part for part in parts if isinstance(part, str))


def parse_bash_runs(stream: str) -> list[BashRun]:
  """
  List every shell command a stream-json transcript records, paired with the result the tool returned.

  Guarantees:
    - Every call of the shell tool in the transcript yields one run, in call order, subagent calls included.
    - A call whose result the transcript does not record yields a run with empty output that is not an error.
    - A run is finished only when its result was given after the command had ended; a call with no recorded result
      and a command sent to the background are not.

  Args:
    stream: A `claude -p --output-format stream-json` transcript.

  Returns:
    The runs in the order the session issued them.
  """

  # Contract:
  # A run MUST count as finished only when its result was given after the command had ended. A call with no recorded
  # result and a command sent to the background are not finished although neither is an error, so `is_error` being
  # false alone NEVER proves that a command succeeded.

  # Contract:
  # Every call of the shell tool in the transcript yields one run, in call order, subagent calls
  # included; a call whose result is missing yields an empty, non-error run.

  # the calls first, keyed by their id, then the results matched to them
  calls: dict[str, tuple[str, bool]] = {}
  results: dict[str, tuple[str, bool]] = {}
  for frame in _read_frames(stream):
    for block in _read_blocks(frame):
      kind = block.get(_FIELD_TYPE)
      tool_input = block.get(_FIELD_INPUT)

      # a shell call names its command in its input
      if kind == _BLOCK_TOOL_USE and block.get(_FIELD_NAME) == _BASH_TOOL and isinstance(tool_input, dict):
        calls[str(block.get(_FIELD_ID))] = (
          str(tool_input.get(_FIELD_COMMAND, "")), tool_input.get(_FIELD_BACKGROUND) is True,
        )
      # a result points back at its call
      elif kind == _BLOCK_TOOL_RESULT:
        results[str(block.get(_FIELD_TOOL_USE_ID))] = (
          _read_result_text(block.get(_FIELD_CONTENT)), block.get(_FIELD_IS_ERROR) is True,
        )

  # every call in order, with its result when one was recorded
  runs: list[BashRun] = []
  for call_id, ( command, is_background ) in calls.items():
    output, is_error = results.get(call_id, ( "", False ))
    runs.append(BashRun(
      command = command, output = output, is_error = is_error,
      is_finished = call_id in results and not is_background and not output.startswith(_BACKGROUND_NOTICE),
    ))
  return runs


def _read_path(part: str) -> str | None:
  """
  Read the absolute path one part of a tool's message names.

  Args:
    part: The message part, ending where the refusal's separator starts.

  Returns:
    The path from its first leading slash that stands at the part's start, after whitespace or after an opening
    quote, to the part's end, the matching closing quote dropped; None when no slash stands so.
  """
  for index, char in enumerate(part):
    opener = part[index - 1] if index else ""

    # guard: only a slash at the part's start, after whitespace or after an opening quote starts a path
    if char != "/" or (opener and not opener.isspace() and opener not in _PATH_OPENERS):
      continue

    # a quoted path ends before its closing quote
    path = part[index:]
    closer = _PATH_OPENERS.get(opener)
    return path[:-1] if closer is not None and path.endswith(closer) else path
  return None


def _find_tool_path(head: str) -> str | None:
  """
  Find the path a tool's refusal message names before its error text.

  Args:
    head: The message up to the separator that precedes the error text, from the line's start or the previous
      refusal on the line.

  Returns:
    The path the last message part names, widened over earlier parts while no part names one, since a path may
    itself hold the part separator; None when the message names no absolute path.
  """
  cut = len(head)
  while True:
    start = head.rfind(_PART_SEPARATOR, 0, cut)

    # the widest part so far, from just after its separator to the head's end
    path = _read_path(head[start + len(_PART_SEPARATOR) if start >= 0 else 0:])
    if path is not None:
      return path

    # guard: the whole head was read and named no path
    if start < 0:
      return None
    cut = start


def find_denied_paths(output: str, granted: list[str]) -> list[str]:
  """
  Return the locations a command's output reports the sandbox refused.

  Guarantees:
    - A location is reported only when the output names it as an absolute path beside `Operation not permitted`
      or `Read-only file system`, in a tool's form or a Python error's form.
    - A path is read whole, spaces and colons included. In a tool's form it follows the tool's own message parts,
      quoted with ASCII or typographic single quotes or unquoted; in a Python error's form it is single- or
      double-quoted.
    - A location the write allowlist grants, as spelled or as resolved through symlinks, is never reported: a
      refusal there is not the sandbox's.

  Args:
    output: The text a command printed.
    granted: The expanded write allowlist of the sandbox the command ran in.

  Returns:
    The refused locations in the order the output names them, each once.
  """

  # Contract:
  # Only an absolute path named beside `Operation not permitted` or `Read-only file system`, in the
  # tool form or the Python-error form, is reported, and never one the write allowlist grants as
  # spelled or as resolved. The path is read whole, spaces and colons included: in the tool form it
  # follows the tool's own message parts, quoted with ASCII or typographic single quotes or
  # unquoted; in the Python-error form it is single- or double-quoted.

  # Domain(runtime.job-execution):
  # # A refusal of the confinement is told from a failure of the work
  # A job runs its commands inside a confinement that lets it write only to its checkout and to the one directory
  # granted outside it. A command that tries to write anywhere else is refused by the operating system, and the
  # tool reports it as an ordinary error naming the place. Such a refusal is the confinement's, not a defect of
  # the work, when the refused place lies outside everything the confinement grants; a refusal inside a granted
  # place has some other cause and is never counted as one.

  # every path named beside a refusal, at the place the output names it
  named: list[tuple[int, str]] = []
  previous_end = 0
  for match in _TOOL_REFUSAL.finditer(output):
    # the message naming the path starts at its line's start, or after an earlier refusal on the same line
    path = _find_tool_path(output[max(output.rfind("\n", 0, match.start()) + 1, previous_end):match.start()])
    previous_end = match.end()
    if path is not None:
      named.append((match.start(), path))
  for match in _PYTHON_REFUSAL.finditer(output):
    named.append((match.start(), next(match.group(name) for name in _PYTHON_GROUPS if match.group(name))))

  # once each, in the order the output names them
  found: list[str] = []
  for _, path in sorted(named):
    if path not in found:
      found.append(path)

  # a refusal inside a granted location is not the sandbox's
  return [ path for path in found if not is_granted(path, granted) ]


def is_check_command(command: str) -> bool:
  """
  Report whether a shell command runs a plugin's check or test wrapper.

  Args:
    command: The command line as issued.

  Returns:
    True when the command runs `chk-<language>` or `tst-<language>`, bare or by a path such as `./cli/chk-py`.
  """
  return _CHECK_COMMAND.search(command) is not None


def split_chain(command: str) -> list[tuple[str, str]]:
  """
  Split a shell call into the subcommands its chain operators separate, each with the operator that ends it.

  Guarantees:
    - A comment and the body of a heredoc are left out, lines joined by a backslash are one, and an operator
      inside quotes or behind a backslash separates nothing.

  Args:
    command: The command line as issued.

  Returns:
    The non-blank subcommands, whitespace-stripped, in call order, each paired with the operator that follows it,
    empty when none follows; an operator inside quotes separates nothing. A comment, a heredoc's
    opening and its body are left out, and a line continued by a backslash is read as one.
  """

  # Contract:
  # What the shell would not run as a command of its own is never returned as one: a comment and the body of a
  # heredoc are left out, lines joined by a backslash are one, and an operator inside quotes or behind a
  # backslash separates nothing.

  parts: list[tuple[str, str]] = []
  text = ""
  # the length of the text up to its last escaped character, which ends no word even when it is a space
  escaped_end = 0
  # the heredocs opened on the line being read, whose bodies start on the next one
  heredocs: list[re.Match[str]] = []
  index = 0
  quote = ""
  while index < len(command):
    char = command[index]

    # a backslash keeps the next character from meaning anything, and joins two lines when that is a line end
    if char == _ESCAPE and quote != _RAW_QUOTE:
      pair = command[index:index + 2]
      if not pair.endswith(_LINE_END):
        text += pair
        escaped_end = len(text)
      index += 2
      continue

    # a heredoc's opening is no word of the command
    heredoc = _HEREDOC.match(command, index) if not quote else None
    if heredoc is not None:
      heredocs.append(heredoc)
      index = heredoc.end()
      continue

    # inside quotes only the closing quote matters
    if quote:
      quote = "" if char == quote else quote
      text += char
      index += 1
      continue
    if char in _QUOTES:
      quote = char
      text += char
      index += 1
      continue

    # a comment runs to the end of its line and is no part of any command
    if char == _COMMENT and (not text or (text[-1].isspace() and len(text) != escaped_end)):
      end = command.find(_LINE_END, index)
      index = len(command) if end < 0 else end
      continue

    # an operator ends the current subcommand
    operator = next((op for op in _CHAIN_OPERATORS if command.startswith(op, index)), None)
    if operator is None:
      text += char
      index += 1
      continue
    parts.append(( text.strip(), operator ))
    index += len(operator)
    text = ""
    escaped_end = 0

    # the bodies of the line's heredocs are data and not commands
    if operator == _LINE_END:
      for opened in heredocs:
        index = _skip_heredoc(command, index, opened)
      heredocs = []

  # the tail after the last operator is the last subcommand
  parts.append(( text.strip(), "" ))
  return [ part for part in parts if part[0] ]


def _skip_heredoc(command: str, start: int, opened: re.Match[str]) -> int:
  """
  Find where the body of a heredoc ends.

  Args:
    command: The command line as issued.
    start: Where the body starts.
    opened: The match of the heredoc's opening.

  Returns:
    The position after the line that closes it; the command's end when no line does.
  """
  while start < len(command):
    end = command.find(_LINE_END, start)
    line = command[start:] if end < 0 else command[start:end]
    start = len(command) if end < 0 else end + 1

    # a dash in the opening lets the closing word stand after tabs
    if (line.lstrip("\t") if opened[_HEREDOC_DASH] else line) == opened[_HEREDOC_WORD]:
      break
  return start


def _compile_pattern(pattern: str) -> re.Pattern[str]:
  """
  Compile one `excludedCommands` entry into the expression a whole subcommand must match.

  Args:
    pattern: The entry in the syntax of a `Bash(...)` permission rule.

  Returns:
    The expression: every `*` matches any run of characters, an entry ending in ` *` or `:*` also matches its bare
    command, and an entry without a wildcard matches only itself.
  """

  # a prefix entry matches the command alone or followed by arguments
  ending = next((end for end in _PATTERN_PREFIX_ENDINGS if pattern.endswith(end)), None)
  body = pattern[:-len(ending)] if ending is not None else pattern
  tail = r"(?: .*)?" if ending is not None else ""

  # every other wildcard matches any run of characters, everything else stands for itself
  return re.compile(".*".join(re.escape(piece) for piece in body.split(_PATTERN_WILDCARD)) + tail, re.DOTALL)


def is_pattern_match(command: str, patterns: list[str]) -> bool:
  """
  Report whether an entry in the syntax of a `Bash(...)` permission rule covers a command whole.

  Args:
    command: One command, without the commands chained to it.
    patterns: The entries.

  Returns:
    True when at least one entry covers the command.
  """
  return any(_compile_pattern(pattern).fullmatch(command) for pattern in patterns)


def find_excluded_in_chain(command: str, excluded: list[str]) -> str | None:
  """
  Find a subcommand an `excludedCommands` entry names inside a call the entry could not take out of the sandbox.

  Guarantees:
    - A subcommand is returned only when the call chains more than one subcommand with `&&`, `||`, `;`, `|` or a
      newline; an operator inside single or double quotes separates nothing.
    - A call holding one subcommand yields None even when an entry matches it.
    - An entry matches in the syntax of a `Bash(...)` permission rule: `*` matches any run of characters, an entry
      ending in ` *` or `:*` also matches its bare command, an entry without a wildcard matches only itself.

  Args:
    command: The command line as issued.
    excluded: The `excludedCommands` entries of the sandbox the call ran in.

  Returns:
    The first matching subcommand as written, whitespace-stripped; None when the call is not a chain or no entry
    matches any of its subcommands.
  """

  # Contract:
  # A subcommand is returned only for a call chaining more than one subcommand with `&&`, `||`, `;`,
  # `|` or a newline outside quotes; a single-command call yields None even when an entry matches it.
  # Entries match in `Bash(...)` permission-rule syntax: `*` is any run, a ` *` or `:*` ending also
  # matches the bare command, an entry without a wildcard matches only itself.

  # Domain(runtime.job-execution):
  # # An excluded command leaves the confinement only when it runs alone
  # The operator may name commands that run outside the confinement, such as a browser that cannot work inside it.
  # Such a command leaves the confinement only when it is the whole call: chained with any other command, the whole
  # chain stays confined and the excluded command meets the same refusals as everything else. A refusal it meets
  # there is cured by running the command on its own, never by widening the confinement.

  # guard: a call of one subcommand, or no entry at all, cannot hold a chained exclusion
  parts = split_chain(command)
  if len(parts) < 2 or not excluded:
    return None

  # the first subcommand some entry covers whole
  return next((part for part, _ in parts if is_pattern_match(part, excluded)), None)


def find_check_denials(stream: str, granted: list[str]) -> list[SandboxDenial]:
  """
  List the check commands of a transcript whose writes the sandbox refused.

  Guarantees:
    - Only a call of a plugin's check or test wrapper (`chk-<language>`, `tst-<language>`) is considered; a refusal
      any other command met is not reported.
    - A check is reported when its output names at least one refused location outside the write allowlist,
      whatever the check's exit status.

  Args:
    stream: A `claude -p --output-format stream-json` transcript.
    granted: The expanded write allowlist of the sandbox the session ran in.

  Returns:
    One denial per refused check, in call order.
  """

  # Contract:
  # Only a call of a `chk-<language>` / `tst-<language>` wrapper is considered, and it is reported
  # when its output names a refused location outside the write allowlist, whatever its exit status.

  # Domain(runtime.job-execution):
  # # Only a refused check blocks a job
  # A job may try a write the confinement refuses and recover on its own, using its temporary directory instead.
  # A check is different: a check the confinement refused never verified the work, and the job cannot repair the
  # confinement itself. A refusal therefore counts against a job only when a check or test command of a plugin
  # met it, however that command ended.

  denials: list[SandboxDenial] = []
  for position, run in enumerate(parse_bash_runs(stream)):
    paths = find_denied_paths(run.output, granted) if is_check_command(run.command) else []

    # a check with a refused location is a denial; any other run is not
    if paths:
      denials.append(SandboxDenial(command = run.command, paths = tuple(paths), position = position))
  return denials


def has_substitution(command: str) -> bool:
  """
  Report whether a command line holds a process substitution.

  Args:
    command: The command line as issued.

  Returns:
    True when it holds `<(` or `>(`.
  """
  return _PROCESS_SUBSTITUTION.search(command) is not None


def find_substitution_paths(denial: SandboxDenial) -> list[str]:
  """
  Return the refused locations the shell opened for a process substitution written in the check's command line.

  Guarantees:
    - Only a refused path that is exactly `/dev/fd/<digits>` is returned, in the denial's order, and only when the
      denial's own command line holds `<(` or `>(`.
    - Any other command yields an empty list, so the path counts as one a script opened.

  Args:
    denial: A check command with the locations the sandbox refused it.

  Returns:
    The refused `/dev/fd/<n>` locations in the denial's order; empty when the command line holds no `<(...)` and no
    `>(...)`, since such a descriptor was opened by a script the command runs.
  """

  # Contract:
  # Only a refused path that is exactly `/dev/fd/<digits>` is returned, in the denial's order, and only
  # when the denial's own command line holds `<(` or `>(`. Any other command MUST yield an empty list,
  # so that the caller treats such a path as one a script opened.

  # guard: without a substitution of its own the command cannot be cured by rewriting it
  if not has_substitution(denial.command):
    return []

  # a descriptor path alone, never a location that only looks like one
  return [ path for path in denial.paths if _DESCRIPTOR_PATH.fullmatch(path) ]
