from __future__ import annotations

# standard library imports (block 4)
import re
import shlex
from dataclasses import dataclass
from pathlib import Path

# local project imports (block 6)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from sandbox_denial import (  # pylint: disable=import-error
  BashRun,
  SandboxDenial,
  find_check_denials,
  find_denied_paths,
  find_substitution_paths,
  has_substitution,
  is_check_command,
  is_pattern_match,
  parse_bash_runs,
  split_chain,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The operators that end a list of commands joined by `&&` and `||`
_LIST_ENDS = ( ";", "\n", "" )
_AND = "&&"
_OR = "||"

# A redirection that stands as one word with its target, such as `2>&1` or `>out.txt`
_REDIRECTION = re.compile(r"(?:[0-9]*|&)(?:>>?|<)(?:&[0-9-]|[^\s(&].*)")
# A redirection whose target is the next word
_OPEN_REDIRECTION = re.compile(r"(?:[0-9]*|&)(?:>>?|<)")
# A shell variable assignment, and a reference to a variable
_ASSIGNMENT = re.compile(r"(?P<name>[A-Za-z_][A-Za-z0-9_]*)=(?P<value>.*)", re.DOTALL)
_VARIABLE = re.compile(r"\$(?:(?P<bare>[A-Za-z_][A-Za-z0-9_]*)|\{(?P<braced>[A-Za-z_][A-Za-z0-9_]*)\})")
# The characters that make the shell compute a word instead of taking it as written
_COMPUTED = ( "$", "`" )
# The shells a script may be handed to by name, or a command as one argument
_SHELLS = ( "sh", "bash", "zsh" )
_CHANGE_DIR = "cd"
# The programs that only print or read what they are given, a check's name included
_READERS = (
  "echo", "printf", "cat", "ls", "grep", "rg", "head", "tail", "sed", "awk", "wc", "which", "test", "git", "less",
  "more", "stat", "diff", "cmp", "file", "find", "cut", "sort", "uniq", "tee", "touch", "cp", "mv", "rm", "ln", "chmod",
  "type", "realpath", "readlink", "basename", "dirname", "shasum", "md5",
)
_HOME = "~"
_HOME_VARIABLE = "HOME"

# The header a check wrapper prints before each of its phases, and the lines that report a phase clean or not
_PHASE = re.compile(r"^>>> \[(?P<index>[0-9]+)/(?P<total>[0-9]+)\]", re.MULTILINE)
_PHASE_CLEAN = re.compile(
  r"^(?:Success: |py_compile success|All checks passed!|pyc: no stray|Your code has been rated at 10\.00/10)",
  re.MULTILINE,
)
_PHASE_FINDINGS = re.compile(r"^Found [0-9]+ ", re.MULTILINE)
# The closing summary line of a test run, and the words that make it a failed one
_TEST_SUMMARY = re.compile(r"^=+ (?P<counts>[^\n]*\b[0-9]+ (?:passed|failed|errors?)\b[^\n]*) =+$", re.MULTILINE)
_TEST_FAILED = re.compile(r"\b(?:failed|errors?)\b")
_TEST_PASSED = re.compile(r"\b[0-9]+ passed\b")
# A command that runs a test wrapper rather than a check one
_TEST_COMMAND = re.compile(r"(?:^|[\s/])tst-[a-z0-9]+(?=$|\s)")
# The texts the confinement's refusal of a write reaches the output as
_REFUSAL = re.compile(r"Operation not permitted|Read-only file system")


# ----------------------------------------------------------------------------------------
class _Group:
  """
  Names of the capture groups the patterns of this module declare.

  Attributes:
    NAME: Group of an assignment's name.
    VALUE: Group of an assignment's value.
    BARE: Group of a variable's name written without braces.
    BRACED: Group of a variable's name written inside braces.
    INDEX: Group of a phase's number.
    TOTAL: Group of the number of phases.
    COUNTS: Group of the counts in a test run's summary.
  """

  # the name and the value of an assignment
  NAME = "name"
  VALUE = "value"
  # a variable's name, written without braces or inside them
  BARE = "bare"
  BRACED = "braced"
  # the number of a phase and the number of phases
  INDEX = "index"
  TOTAL = "total"
  # the counts of a test run's summary
  COUNTS = "counts"


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class _Command:
  """
  One command of a shell call, read far enough to be compared with a command of another call.

  Attributes:
    text: The command as written.
    words: The program and its arguments with variables and paths resolved; None when a word cannot be told.
    is_status_known: Whether a call that ended without an error proves that this command did.
    is_check: Whether the command runs a check or test wrapper.
  """

  # the command as written
  text: str
  # the program and its arguments, resolved; None when a word cannot be told
  words: tuple[str, ...] | None
  # whether a call that ended without an error proves that this command did
  is_status_known: bool
  # whether the command runs a check or test wrapper
  is_check: bool


# ----------------------------------------------------------------------------------------
class _RecoveryJudge:
  """
  Judge of which refused checks of one session a later run of the same commands made good.
  """

  def __init__(self, stream: str, granted: list[str], *, excluded: list[str], project_dir: Path) -> None:
    """
    Read the shell calls of the session.

    Args:
      stream: A `claude -p --output-format stream-json` transcript.
      granted: The expanded write allowlist of the sandbox the session ran in.
      excluded: The `excludedCommands` entries of that sandbox.
      project_dir: The directory the session's relative paths are read from.
    """
    # the confinement the session ran in
    self._granted: list[str] = granted
    self._excluded: list[str] = excluded
    # where a relative path of a command leads
    self._project_dir: Path = project_dir
    # every shell call of the session, in call order
    self._runs: list[BashRun] = parse_bash_runs(stream)

  def is_cured(self, denial: SandboxDenial) -> bool:
    """
    Report whether every command that owes a proof for a refused call has it.

    Notes:
      - Reads the file system to compare the programs and paths the commands name.

    Args:
      denial: A refused call of this session.

    Returns:
      True when each such command ran clean in a later call, or proved its success in the refused call itself; False
      also when no such command can be singled out.
    """

    # Domain(runtime.job-execution):
    # # A refused check is made good by a later clean run
    # A refusal does not spoil a job for good: when the same check later ran in the same job without a refusal and
    # without a failure, the work was verified after all. A run before the refusal proves nothing about it.
    # In a call of several commands the refusal belongs to the command that could not work inside the confinement:
    # one the operator excluded from it, or one the shell opened a process substitution for. That excluded command
    # has to run clean later. A check beside it whose own output already reports success needs no second run.
    # When neither explains the refusal, nobody can tell which command met it, so every check of the call has to
    # run clean later.

    commands = self._read_commands(denial.command)
    chained = [ command for command in commands if len(commands) > 1 and self._is_excluded(command) ]
    checks = [ command for command in commands if command.is_check and command not in chained ]

    # guard: a call whose check cannot be singled out offers nothing to look for later
    if not chained and not checks:
      return False

    # a check's own success counts only when another command is known to have met the refusal
    is_explained = bool(chained) or self._is_substitution_elsewhere(denial, commands)
    proven = self._find_proven_checks(commands, self._runs[denial.position].output) if is_explained else []
    owing = [ *chained, *(command for command in checks if not any(command is one for one in proven)) ]
    return all(self._has_later_pass(command, denial.position) for command in owing)

  def _read_commands(self, call: str) -> list[_Command]:
    """
    Read the commands of one shell call.

    Args:
      call: The command line as issued.

    Returns:
      Its commands in call order, without the changes of directory and the assignments that stand alone; the body
      of a heredoc is not read as commands.
    """
    links = split_chain(call)
    commands: list[_Command] = []
    variables: dict[str, str | None] = { _HOME_VARIABLE: str(Path.home()) }
    cwd: Path | None = self._project_dir
    for index, ( text, _operator ) in enumerate(links):
      words = _split_words(text)

      # an assignment on its own sets a variable for the commands after it
      assigned = [ _ASSIGNMENT.fullmatch(word) for word in words or [] ]
      if assigned and all(assigned):
        for match in assigned:
          # waiver: `all` above proved every match present, which the checker cannot follow into the loop
          if match is not None:
            variables[match[_Group.NAME]] = _expand(match[_Group.VALUE], variables)

        # guard: a value that no check computes names nothing that ran
        if not _is_check(text):
          continue

      # an assignment beside other words, such as one of a command's output, leaves a value nobody can tell
      variables.update({ match[_Group.NAME]: None for match in assigned if match is not None })

      # a change of directory moves the place the relative paths after it are read from
      expanded = None if words is None else _expand_words(words, variables)
      if words and words[0] == _CHANGE_DIR:
        cwd = cwd / expanded[1] if cwd is not None and expanded is not None and len(expanded) == 2 else None
        continue
      commands.append(_Command(
        text = text, words = None if expanded is None or cwd is None else _anchor_words(expanded, cwd),
        is_status_known = _is_status_known(links, index), is_check = _is_check(text),
      ))
    return commands

  def _is_excluded(self, command: _Command) -> bool:
    """
    Report whether the operator excluded a command from the confinement, under any path to its program.

    Args:
      command: The command.

    Returns:
      True when an entry covers the command as written, or once its program is named by the entry's own path.
    """
    # the command as written is what the confinement itself compares
    if is_pattern_match(command.text, self._excluded):
      return True

    # guard: a command that cannot be read has no program to compare
    if not command.words:
      return False
    _program, _space, arguments = command.text.partition(" ")
    for entry in self._excluded:
      # another path to the entry's own program is the same command
      name = entry.split(" ", 1)[0].removesuffix(":*")
      if (_is_same_program(command.words[0], str(Path(name).expanduser()))
          and is_pattern_match(f"{name} {arguments}".strip(), [ entry ])):
        return True
    return False

  @staticmethod
  def _is_substitution_elsewhere(denial: SandboxDenial, commands: list[_Command]) -> bool:
    """
    Report whether a process substitution of a command other than a check met the whole refusal.

    Args:
      denial: The refused call.
      commands: Its commands.

    Returns:
      True when every refused place is a descriptor the shell opened, some command of the call holds a
      substitution, and no check of it does.
    """
    return (
      len(find_substitution_paths(denial)) == len(denial.paths)
      and not any(command.is_check and has_substitution(command.text) for command in commands)
      and any(has_substitution(command.text) for command in commands)
    )

  @staticmethod
  def _find_proven_checks(commands: list[_Command], output: str) -> list[_Command]:
    """
    Return the checks of a call whose own output reports success.

    Args:
      commands: The commands of the call.
      output: What the call printed.

    Returns:
      The checks proven clean; empty when the results in the output cannot be matched one to one with the checks.
    """
    checks = [ command for command in commands if command.is_check ]
    results = _read_results(output)
    kinds = [ _TEST_COMMAND.search(command.text) is not None for command in checks ]

    # guard: a missing, extra or foreign result leaves no telling which check it belongs to
    if [ is_test for is_test, _ in results ] != kinds:
      return []
    return [ command for command, ( _, is_clean ) in zip(checks, results, strict = True) if is_clean ]

  def _has_later_pass(self, command: _Command, position: int) -> bool:
    """
    Report whether a command ran clean in a call after a refused one.

    Args:
      command: The command that owes a proof.
      position: The place of the refused call among the session's shell calls.

    Returns:
      True when a later call ran to its end, met no refusal, holds the same command, and shows that it succeeded.
    """
    for run in self._runs[position + 1:]:
      # guard: a call that met a refusal, or whose end nobody saw, proves nothing
      if not run.is_finished or find_denied_paths(run.output, self._granted):
        continue
      commands = self._read_commands(run.command)
      same = [ candidate for candidate in commands if _is_same_command(candidate, command) ]

      # the call's exit status speaks for the command, or the check's own output does
      if any(candidate.is_status_known for candidate in same) and not run.is_error:
        return True
      # and a call that ran the command twice has to show that both runs were clean
      proven = self._find_proven_checks(commands, run.output)
      if same and all(any(candidate is one for one in proven) for candidate in same):
        return True
    return False


def find_standing_denials(
    stream: str, granted: list[str], *, excluded: list[str], project_dir: Path,
) -> list[SandboxDenial]:
  """
  List the refused checks of a transcript that no later run of the same commands made good.

  Guarantees:
    - A refusal is dropped only when every command of the refused call that owes a proof ran clean in a later call;
      an earlier, failed, refused or unfinished run never counts.
    - A check whose own output reports success owes nothing only when an excluded command or a foreign process
      substitution explains the refusal; otherwise every check of the refused call owes a later run.
    - A later command counts only when it runs the same program, under any path to it, with the same arguments.

  Notes:
    - Reads the file system to compare the programs and paths the commands name.

  Args:
    stream: A `claude -p --output-format stream-json` transcript.
    granted: The expanded write allowlist of the sandbox the session ran in.
    excluded: The `excludedCommands` entries of that sandbox.
    project_dir: The directory the session's relative paths are read from.

  Returns:
    The refusals that still stand, in call order.
  """

  # Contract:
  # A refusal MUST be dropped only on proof: every command of the refused call that owes one has run clean in a LATER
  # call. A run before the refusal, and a later run that failed, met a refusal or was not seen to end, NEVER counts.
  # A refused call in which no command can be singled out to owe a proof stays standing.

  # Contract:
  # In a refused call that chained a command excluded from the sandbox, or whose whole refusal a process substitution
  # of a command other than a check met, each such excluded command owes a later run, and a check whose own output
  # there already reports success owes nothing. In any other refused call every check owes a later run, whatever its
  # output says.

  # Contract:
  # A later command proves another only when it runs the same program with the same arguments. Two paths are one
  # program when they lead to one file or to files of identical, non-empty content, and a shell named in front of a
  # script changes nothing. A command with a word whose value cannot be told matches no other.

  judge = _RecoveryJudge(stream, granted, excluded = excluded, project_dir = project_dir)
  return [ denial for denial in find_check_denials(stream, granted) if not judge.is_cured(denial) ]


def _split_words(text: str) -> list[str] | None:
  """
  Split a command into words the way the shell does, without its redirections.

  Args:
    text: The command as written.

  Returns:
    The words, quotes removed; None when the quoting is not closed.
  """
  try:
    raw = shlex.split(text)
  except ValueError:
    return None

  # a redirection changes where the output goes, not what runs
  words: list[str] = []
  is_target = False
  for word in raw:
    if is_target:
      is_target = False
    elif _OPEN_REDIRECTION.fullmatch(word):
      is_target = True
    elif not _REDIRECTION.fullmatch(word):
      words.append(word)
  return words


def _expand(word: str, variables: dict[str, str | None]) -> str | None:
  """
  Put the values of a call's own variables, and the home directory, into a word.

  Args:
    word: The word, quotes removed.
    variables: The variables the call assigned so far, the home directory among them; None for one whose value cannot
      be told.

  Returns:
    The word expanded; None when it depends on a value the call itself does not show.
  """
  names = [ match[_Group.BARE] or match[_Group.BRACED] for match in _VARIABLE.finditer(word) ]
  known = { name: value for name in names if (value := variables.get(name)) is not None }

  # guard: a value the call does not show, or a command's output, makes the whole word unknown
  if len(known) < len(set(names)) or any(sign in _VARIABLE.sub("", word) for sign in _COMPUTED):
    return None
  expanded = _VARIABLE.sub(lambda match: known[match[_Group.BARE] or match[_Group.BRACED]], word)
  return str(Path(expanded).expanduser()) if expanded == _HOME or expanded.startswith(f"{_HOME}/") else expanded


def _expand_words(words: list[str], variables: dict[str, str | None]) -> list[str] | None:
  """
  Expand every word of a command.

  Args:
    words: The words of the command.
    variables: The variables the call assigned so far.

  Returns:
    The expanded words; None when any of them cannot be told.
  """
  expanded = [ _expand(word, variables) for word in words ]
  known = [ word for word in expanded if word is not None ]
  return known if len(known) == len(expanded) else None


def _is_check(text: str) -> bool:
  """
  Report whether a command runs a check or test wrapper, rather than naming one in a text or as a file to read.

  Args:
    text: The command as written.

  Returns:
    True when it does.
  """
  words = _split_words(text)

  # guard: a command that cannot be read is judged by its whole text
  if words is None:
    return is_check_command(text)

  # the program comes after the assignments made for this command alone
  words = words[next((index for index, word in enumerate(words) if not _ASSIGNMENT.fullmatch(word)), len(words)):]

  # guard: an assignment on its own runs only what its value computes; a reader runs nothing it is given
  if not words:
    return is_check_command(text)
  if Path(words[0]).name in _READERS:
    return False

  # an argument with spaces in it is a text and names no program, unless a shell is asked to run it
  is_shell = Path(words[0]).name in _SHELLS
  return is_check_command(" ".join(
    word for index, word in enumerate(words) if index == 0 or is_shell or not any(char.isspace() for char in word)
  ))


def _is_present(path: Path) -> bool:
  """
  Report whether something stands at a path, for a word that may be no path at all.

  Args:
    path: The path to look at.

  Returns:
    True when it does; False also when the word cannot be a path, for example because it is too long.
  """
  try:
    return path.exists()
  except ( OSError, ValueError ):
    return False


def _anchor_words(words: list[str], cwd: Path) -> tuple[str, ...]:
  """
  Name the program and the file arguments of a command by absolute paths.

  Args:
    words: The expanded words of the command.
    cwd: The directory the command ran in.

  Returns:
    The words without the shell a script is handed to, every word that is written as a path or names something
    under `cwd` made absolute.
  """
  named = words[1:] if len(words) > 1 and words[0] in _SHELLS and not words[1].startswith("-") else words
  return tuple(
    str(cwd / word) if "/" in word and not word.startswith("-") or _is_present(cwd / word) else word
    for word in named
  )


def _is_status_known(links: list[tuple[str, str]], index: int) -> bool:
  """
  Report whether a shell call that ended without an error proves that one of its commands did.

  Args:
    links: The commands of the call, each with the operator that follows it.
    index: The place of the command in question.

  Returns:
    True when the command surely ran and nothing after it could hide its failure.
  """
  # nothing but `&&` may stand between the command and the end of the call
  if any(operator != _AND for _, operator in links[index:-1]) or links[-1][1].strip():
    return False

  # an `||` before it in the same list means the command may never have run
  for _, operator in reversed(links[:index]):
    if operator == _OR:
      return False
    if operator in _LIST_ENDS:
      break
  return True


def _is_same_program(first: str, second: str) -> bool:
  """
  Report whether two names lead to one program.

  Notes:
    - May read both files.

  Args:
    first: The name or path of one program.
    second: The name or path of the other.

  Returns:
    True for one name, for two paths to one file, and for two files of the same non-empty content. A file that cannot
    be read is the same program as nothing but itself.
  """
  if first == second:
    return True

  # guard: a bare name is looked up on the search path, which nothing here can repeat
  if "/" not in first or "/" not in second:
    return False
  try:
    if Path(first).samefile(second):
      return True
    content = Path(first).read_bytes()
    return bool(content) and content == Path(second).read_bytes()
  except OSError:
    return False


def _is_same_command(first: _Command, second: _Command) -> bool:
  """
  Report whether two commands run one program with one set of arguments.

  Args:
    first: One command.
    second: The other command.

  Returns:
    True when both can be read, the programs are one and the arguments are equal.
  """
  # guard: a command that cannot be read is the same as no other
  if not first.words or not second.words:
    return False
  return first.words[1:] == second.words[1:] and _is_same_program(first.words[0], second.words[0])


def _read_results(output: str) -> list[tuple[bool, bool]]:
  """
  Read the results of the checks and test runs an output reports.

  Args:
    output: What a shell call printed.

  Returns:
    One entry per complete check report or test summary, in the order printed: whether it is a test run, and whether
    it ended clean before any refusal.
  """
  refusal = _REFUSAL.search(output)
  refused_at = refusal.start() if refusal is not None else len(output)
  found: list[tuple[int, bool, bool]] = []

  # a check reports phase by phase, from the first header to the one numbered as the total
  headers = list(_PHASE.finditer(output))
  is_clean = True
  expected = 1
  for place, header in enumerate(headers):
    index, total = int(header[_Group.INDEX]), int(header[_Group.TOTAL])

    # a report that starts anew, or skips a phase, begins a new count
    if index == 1:
      is_clean, expected = True, 1
    is_whole = index == expected
    expected = index + 1 if is_whole else 0

    # the phase ends at the first blank line after its result, so what another command prints is not read into it
    end = headers[place + 1].start() if place + 1 < len(headers) else len(output)
    body = output[header.end():end]
    clean = _PHASE_CLEAN.search(body)
    closed = -1 if clean is None else body.find("\n\n", clean.end())
    phase = body if closed < 0 else body[:closed]
    is_clean = (is_clean and clean is not None and _PHASE_FINDINGS.search(phase) is None
                and header.end() + len(phase) <= refused_at)
    if is_whole and index == total:
      found.append(( header.start(), False, is_clean ))

  # a test run closes with one summary line
  for summary in _TEST_SUMMARY.finditer(output):
    counts = summary[_Group.COUNTS]
    is_passed = _TEST_PASSED.search(counts) is not None and _TEST_FAILED.search(counts) is None
    found.append(( summary.start(), True, is_passed and summary.end() <= refused_at ))
  return [ ( is_test, is_good ) for _, is_test, is_good in sorted(found) ]
