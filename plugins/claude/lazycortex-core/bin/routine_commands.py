"""
Which programs a routine may run, and how its command becomes a runnable invocation.

The daemon runs a routine's command outside the sandbox, and a job can write the shared settings file, so a command in
that file counts only when an installed plugin declared it as a routine. Any other command counts only from the
machine's own settings file, which only the operator writes.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import plugin_dirs  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import PluginFile, RoutineKey, SettingsFile, SettingsKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_local_only_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from shebang_exec import argv_for  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import TypeGuard


# The key of a plugin's declaration that lists its routine commands
_COMMANDS_KEY = "commands"
# A declared argument that stands for one value the project chooses, such as a scope name
_PLACEHOLDER = re.compile(r"\{[a-z][a-z0-9-]*\}")
# The only form such a value may take; the first character keeps an option and a hidden path out
_VALUE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")
# The reference that explains where a routine's command is written
GUIDE = "lazy-core.routine-commands"
# How many characters of a command a refusal quotes
_COMMAND_CHARS = 80
# The mark of a path under the user's home directory
_HOME_MARK = "~/"
# The first bytes of a file that names its own interpreter
_SHEBANG = b"#!"



# ----------------------------------------------------------------------------------------
class RoutineCommandGate:
  """
  The judge of which routine commands of one checkout may run.

  A command counts when an installed plugin declares it as a routine command, or when the machine's own local
  settings file holds it. A routine without a command is never refused. The local settings are taken as they stood
  when the gate was made, so a gate is made anew for each pass over the registry.
  """

  # Domain(runtime.routines):
  # # Which routine commands the daemon runs
  # The daemon runs a routine's command with the operator's rights, outside the sandbox that confines jobs. A job can
  # write the shared settings file, and so can anyone who can push to the repository, so a command written there is
  # not the operator's consent. Such a command runs only when an installed plugin declared it, arguments included, as
  # a routine command. Any other command runs only from the machine's own untracked settings, which only the operator
  # writes. What counts is which file gives the routine its command: a local entry that changes only another key
  # leaves the shared command in need of a declaration, and a local command replaces the shared one whole.
  # A declared argument stands for itself, or marks one value the project chooses, such as the name of a scope. Such
  # a value starts with a letter, a digit or an underscore and holds only letters, digits, dots, underscores and
  # hyphens, so it is never an option, a path, an empty string or several words. The number of arguments must match.
  # A plugin whose declaration is missing or unreadable declares nothing.
  # A command that is not a list of strings is refused whichever file holds it. A routine that asks an expert has no
  # command and is never refused.
  # A refused routine does not run, but the daemon is not halted and the other routines run. The refusal stands as
  # one incident, however long it lasts, that names the routine and the reason and, for a command of the shared
  # settings, where a command of one's own is written. The refusal ends on the first pass that finds the command
  # declared, moved to the machine's own settings or corrected, or the routine removed. The incident closes then,
  # even when it was waiting for the operator and the routine is not yet due.

  def __init__(self, *, repo: Path) -> None:
    """
    Open a gate over the checkout's routines.

    Args:
      repo: Root of the checkout whose routines are judged.

    Raises:
      ValueError: If the local settings file is not valid JSON or not a JSON object.
      OSError: If the local settings file exists and cannot be read.
    """

    # the checkout whose routines are judged
    self._repo: Path = repo

    # the machine's own layer of the routines, the only place an undeclared command counts from
    local = load_local_only_section(repo / SettingsFile.REL, SettingsKey.ROUTINES)
    self._local: dict = local if isinstance(local, dict) else {}

    # opt: a plugin's declaration is read once per gate; a gate lives for one pass over the registry, so a plugin
    # updated meanwhile is read anew on the next pass
    self._declared: dict[str, list[list[str]] | None] = {}

  def is_own(self, name: str) -> bool:
    """
    Tell whether the machine's own settings file gives the routine its command.

    Args:
      name: Routine name.

    Returns:
      True when the local entry of the routine holds a command.
    """

    entry = self._local.get(name)
    return isinstance(entry, dict) and RoutineKey.COMMAND in entry

  def is_declared(self, command: list[str]) -> bool:
    """
    Tell whether an installed plugin declares the command as a routine command.

    The declaration is read from the same plugin directory the command runs from. A plugin whose declaration is
    absent or cannot be read declares nothing.

    Guarantees:
      - A placeholder of a declaration NEVER stands for an option, an empty value, or a value with a slash or white
        space: the value holds only letters, digits, `.`, `_` and `-`, and begins with a letter, a digit or `_`.
      - A plugin whose declaration is absent, cannot be read or has another shape declares nothing: the answer is
        False and NOTHING is raised for it.

    Args:
      command: Command vector: the plugin name, then its arguments.

    Returns:
      True when the plugin the first word names declares the rest; False otherwise, also for a value that is no
      non-empty list of strings.
    """

    # Contract:
    # A placeholder of a declaration NEVER stands for an option, an empty value, or a value with a slash or white
    # space: the value holds only letters, digits, `.`, `_` and `-`, and begins with a letter, a digit or `_`.

    # Contract:
    # A plugin whose declaration is absent, cannot be read or has another shape declares nothing: the answer is False
    # and NOTHING is raised for it.

    # guard: only a list of words names a plugin and its arguments
    if not self.is_command(command):
      return False
    return any(self._matches(shape, command[1:]) for shape in self._read_declaration(command[0]) or [])

  def find_refusal(self, name: str, cfg: dict) -> str | None:
    """
    Explain why a routine's command may not run.

    Guarantees:
      - A command that the local settings file does not give passes only when the plugin its first word names is
        there and that plugin's own declaration names it with its arguments.
      - The verdict on one routine is the same for every caller that asks about the same checkout and runs the same
        plugins. A daemon in development mode runs plugins from their sources, the validator the installed ones.

    Args:
      name: Routine name.
      cfg: Routine entry as the merged settings give it.

    Returns:
      None when the routine has no command, or its command is a list of strings that the local settings file gives or
      an installed plugin declares; else one line naming the routine, the reason and the reference that explains
      where a command is written. For a command that is a list of strings the line also names the command and the
      local settings file.
    """

    # Contract:
    # A command that the local settings file does not give passes only when the plugin its first word names is there
    # and that plugin's own declaration names it with its arguments.

    # Contract:
    # The verdict on one routine is the same for every caller that asks about the same checkout and runs the same
    # plugins. A daemon in development mode runs plugins from their sources, the validator the installed ones.

    command = cfg.get(RoutineKey.COMMAND)

    # guard: a routine that dispatches an expert runs no program of its own
    if RoutineKey.COMMAND not in cfg:
      return None

    # guard: a shell line or an empty value names no program, whichever file holds it
    if not self.is_command(command):
      return (f"routine {name} does not run: its command has to be a list of strings, the program and then each "
              f"argument; see {GUIDE}")

    # guard: the operator's own file and an installed plugin's declaration are the two places a command counts from
    if self.is_own(name) or self.is_declared(command):
      return None

    # the refusal tells a plugin that is missing from one too old to declare and from a command nobody declared
    declared = self._read_declaration(command[0])
    if declared is None:
      reason = f"no installed plugin is named {command[0][:_COMMAND_CHARS]!r}"
    elif not declared:
      reason = f"the installed {command[0]} declares no routine commands, update it"
    else:
      reason = f"the installed {command[0]} declares no such routine command"
    quoted = shlex.join(command)
    quoted = quoted if len(quoted) <= _COMMAND_CHARS else f"{quoted[:_COMMAND_CHARS]}..."
    return (f"routine {name} does not run: its command `{quoted}` is in the shared settings and {reason}. "
            f"A command of your own goes under routines.{name}.command in {SettingsFile.LOCAL_REL} of the checkout "
            f"the daemon runs in; see {GUIDE}")

  def _read_declaration(self, plugin: str) -> list[list[str]] | None:
    """
    Read the routine commands one plugin declares.

    Args:
      plugin: Plugin name.

    Returns:
      The declared argument shapes, empty when the plugin declares none that can be read; None when no plugin of that
      name is found.
    """

    if plugin not in self._declared:
      root = plugin_dirs.find_plugin_dir(plugin, self._repo)
      self._declared[plugin] = None if root is None else self._parse(root)
    return self._declared[plugin]

  @staticmethod
  def is_command(command: object) -> TypeGuard[list[str]]:
    """
    Tell whether a value has the shape of a command vector.

    Args:
      command: Value of a routine's command, as the settings give it.

    Returns:
      True for a non-empty list of strings.
    """

    return isinstance(command, list) and bool(command) and all(isinstance(word, str) for word in command)

  @staticmethod
  def _parse(root: Path) -> list[list[str]]:
    """
    Read the argument shapes a plugin directory declares.

    Args:
      root: Plugin directory.

    Returns:
      Every entry of the declaration that is a non-empty list of strings; empty when the declaration is absent,
      cannot be read, or has another shape.
    """

    # a declaration that is absent or cannot be read declares nothing, so the commands are refused, not run
    try:
      # waiver: stdlib encoding idiom
      doc = json.loads((root / PluginFile.MANIFEST_DIR / PluginFile.ROUTINES).read_text(encoding = "utf-8"))
    except (OSError, ValueError):
      return []
    commands = doc.get(_COMMANDS_KEY) if isinstance(doc, dict) else None

    # guard: a declaration of another shape declares nothing
    if not isinstance(commands, list):
      return []
    return [
      shape for shape in commands
      if isinstance(shape, list) and shape and all(isinstance(token, str) for token in shape)
    ]

  @staticmethod
  def _matches(shape: list[str], args: list[str]) -> bool:
    """
    Tell whether the arguments fit one declared shape.

    Args:
      shape: Declared tokens; a placeholder token stands for one plain value, any other token for itself.
      args: Arguments of the command after the plugin name.

    Returns:
      True when both have one length and every argument fits its token.
    """

    return len(shape) == len(args) and all(
      _VALUE.fullmatch(arg) is not None if _PLACEHOLDER.fullmatch(token) else arg == token
      for token, arg in zip(shape, args, strict = True)
    )


def resolve_command(command: list[str], repo: Path) -> list[str]:
  """
  Resolve a routine's command vector to the invocation that runs it.

  A plugin name always means that plugin. A name no plugin has means a program of the machine: a bare name on the
  search path, an absolute path or a `~/` path. A relative path never names a program.

  Guarantees:
    - A name an installed plugin has NEVER means another program: when that plugin lacks its entry point, the call
      raises `FileNotFoundError`.
    - A path relative to the checkout is NEVER run: a first word that is a relative path, or a bare name the search
      path resolves to a relative place, raises `FileNotFoundError`.

  Args:
    command: Command vector: the plugin or program name, then its arguments.
    repo: Any directory of the checkout the routine runs for.

  Returns:
    The argument list to spawn: the entry point or program, behind its interpreter when it is a script that names
    one, then the arguments unchanged.

  Raises:
    FileNotFoundError: If neither a plugin nor a program of the machine answers to the name, or the plugin is there
      without its entry point.
    ShebangError: If the shebang line of the entry point or script cannot be parsed into an interpreter.
    OSError: If the program cannot be read.
  """

  # Contract:
  # A name an installed plugin has NEVER means another program: when that plugin lacks its entry point, the call
  # raises `FileNotFoundError`.

  # Contract:
  # A path relative to the checkout is NEVER run: a first word that is a relative path, or a bare name the search
  # path resolves to a relative place, raises `FileNotFoundError`.

  # Domain(runtime.routines):
  # # What program a routine's command may name
  # The first word of a routine's command names a plugin or a program of the machine. A plugin's name always means
  # that plugin, so a program of the same name never stands in for it, not even when the plugin lacks its entry
  # point. Any other word has to name a program by its whole place: an absolute path, a path from the user's home
  # directory, or a bare name that the search path finds at an absolute place. A relative path never names a program,
  # because it would point at a file of the checkout, which a job can change. An absolute path into the checkout is
  # accepted, so keeping the program outside the checkout is up to the operator.
  # The command is a list of arguments and never a shell line. A script runs through the interpreter its first line
  # names, so it needs no executable bit.

  # a plugin's name always means that plugin, never a program that happens to be called the same
  try:
    return plugin_dirs.resolve_routine_command(command, repo)
  except FileNotFoundError as error:
    # guard: the plugin is there and only its entry point is missing, so no other program may stand in for it
    if plugin_dirs.find_plugin_dir(command[0], repo) is not None:
      raise
    program = _find_program(command[0])

    # guard: neither a plugin nor a program of the machine
    if program is None:
      raise FileNotFoundError(f"no installed plugin is named {command[0]!r}, and no such program was found; "
                              f"see {GUIDE}") from error

  # a script runs through the interpreter it names, so a lost executable bit does not matter
  # waiver: file open mode, not a domain constant
  with program.open("rb") as file:
    scripted = file.read(len(_SHEBANG)) == _SHEBANG
  return argv_for(program, *command[1:]) if scripted else [ str(program), *command[1:] ]


def _find_program(name: str) -> Path | None:
  """
  Find a program of the machine that a command names outside the plugins.

  Args:
    name: First word of a routine's command.

  Returns:
    The absolute path of the program; None when the search path holds no such bare name at an absolute place, or a
    given path is relative or names no file.
  """

  # guard: a bare name is looked up on the search path, and a place relative to the checkout never counts
  if os.sep not in name:
    found = shutil.which(name)
    return Path(found) if found is not None and os.path.isabs(found) else None

  # a path has to say the whole place, because a relative one would name a file of the checkout
  path = Path(name).expanduser() if name.startswith(_HOME_MARK) else Path(name)
  return path if path.is_absolute() and path.is_file() else None
