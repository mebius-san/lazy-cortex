"""
Checks a throwaway repository and a plugin pass before a live Claude session is started on them.

A job writes both, while Claude Code itself runs outside any sandbox and reads them at start. So everything in them
that could start a program there, or widen the access of the session, is refused.
"""
from __future__ import annotations

import re
import subprocess

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import ClaudeSettingsFile, ClaudeSettingsKey, PluginFile  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from live_session_access import SessionRefusedError, read_json_object  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# The git directory, its config, and the file that points it at another repository's config
_GIT_DIR = ".git"
_GIT_CONFIG = "config"
_GIT_COMMON_DIR = "commondir"
# The git calls that name every config key without following an include, and every entry of the index
_LIST_CONFIG = ( "config", "--no-includes", "--list", "--name-only", "-z", "--file" )
_LIST_INDEX = ( "ls-files", "--stage", "-z" )
# The one git hook a mere status refresh runs
_STATUS_HOOK = "hooks/post-index-change"
# The mode of an index entry that is another repository
_SUBMODULE_MODE = "160000"

# Decision: the git config is checked against a list of harmless keys, not of dangerous ones — git keeps gaining keys
# that name a program to run (`core.fsmonitor`, `filter.*.clean`, `include.path`), and a missed one would run outside
# the sandbox when Claude Code asks git for the status at start.

# The harmless keys, in the lower case git compares them in
_HARMLESS_GIT_KEYS = re.compile(
  r"core\.(repositoryformatversion|filemode|bare|logallrefupdates|ignorecase|precomposeunicode|autocrlf|eol|safecrlf"
  r"|symlinks|quotepath|abbrev|protecthfs|protectntfs|trustctime|checkstat|compression|bigfilethreshold)"
  r"|(user|author|committer)\.(name|email)|(commit|tag)\.gpgsign|init\.defaultbranch"
  r"|remote\..+\.(url|pushurl|fetch|push|tagopt|prune)|branch\..+\.(remote|merge|rebase|description)"
  r"|push\.(default|autosetupremote)|pull\.(rebase|ff)|merge\.(conflictstyle|ff)|fetch\.prune|rebase\.autostash"
  r"|receive\.denycurrentbranch|(advice|color|column)\..+|gc\.auto|maintenance\.auto|rerere\.enabled|log\.date"
  r"|extensions\.(objectformat|refstorage)",
)

# Parts of a plugin Claude Code runs as services outside the sandbox, as files and as manifest keys
_SERVICE_FILES = ( ".lsp.json", "monitors" )
_SERVICE_KEYS = ( "lspServers", "monitors", "experimental" )

# The text encoding git prints names in
_ENCODING = "utf-8"
_DECODE_ERRORS = "replace"


def read_git(repo: Path, *args: str) -> list[str]:
  """
  Run a git command that only reads the repository.

  Args:
    repo: Root of the repository.
    args: The git arguments, asking for output with zero bytes between records.

  Returns:
    The records it printed.

  Raises:
    SessionRefusedError: If git is missing or fails.
  """
  try:
    done = subprocess.run([ "git", "-C", str(repo), *args ], capture_output = True, check = False)
  except OSError as error:
    raise SessionRefusedError(f"git cannot be run: {error}") from error

  # guard: a repository git cannot read cannot be judged
  if done.returncode != 0:
    raise SessionRefusedError(f"git cannot read {repo}: {done.stderr.decode(_ENCODING, _DECODE_ERRORS).strip()}")
  return [ item for item in done.stdout.decode(_ENCODING, _DECODE_ERRORS).split("\0") if item ]


def _check_git(repo: Path) -> None:
  """
  Refuse a git directory that could run a program when git is asked for the status.

  Args:
    repo: Resolved root of the repository.

  Raises:
    SessionRefusedError: If the git directory is a link or belongs to another repository, its config carries a key
      not known to be harmless, a status hook is present, the index holds a submodule, or git cannot read it.
  """
  git = repo / _GIT_DIR

  # guard: a file, a link or a shared directory takes its config from somewhere else
  if git.is_symlink() or not git.is_dir() or (git / _GIT_COMMON_DIR).exists():
    raise SessionRefusedError(f"{repo} must be a git repository of its own, not a worktree or a link")

  # the config is read as one file, so an include is seen as a key and never followed
  keys = read_git(repo, *_LIST_CONFIG, str(git / _GIT_CONFIG))

  # guard: a key not known to be harmless may name a program git runs
  if (extra := sorted({ key for key in keys if not _HARMLESS_GIT_KEYS.fullmatch(key.lower()) })):
    raise SessionRefusedError(f"the git config of the repository carries {', '.join(extra)}")

  # guard: the hook git runs whenever a status refreshes the index
  if (git / _STATUS_HOOK).exists() or (git / _STATUS_HOOK).is_symlink():
    raise SessionRefusedError(f"the repository carries the git hook {_STATUS_HOOK}")

  # guard: git asks a submodule for its status too, under the submodule's own config
  if any(entry.startswith(_SUBMODULE_MODE) for entry in read_git(repo, *_LIST_INDEX)):
    raise SessionRefusedError("the repository holds a submodule")


def check_repository(repo: Path, tmp_root: Path) -> None:
  """
  Refuse a directory that is not a throwaway repository, or one that could widen the session.

  Guarantees:
    - An accepted repository lies strictly below `tmp_root`, with every link followed.
    - An accepted repository holds nothing that git runs as a program when asked for its status; what is not known
      to be harmless is refused.
    - The `.claude/settings.json` of an accepted repository carries no key but `enabledPlugins`.

  Args:
    repo: Root of the repository.
    tmp_root: The directory throwaway repositories live under.

  Raises:
    SessionRefusedError: If the repository lies elsewhere, its git directory could run a program, its Claude Code
      settings carry anything but the enabled plugins, or git or those settings cannot be read.
  """

  # Contract:
  # A repository that passes lies strictly below `tmp_root`, with every link followed.

  # Contract:
  # A repository that passes MUST NOT hold anything that git runs as a program when asked for its status; what is
  # not known to be harmless MUST be refused.

  # Contract:
  # The `.claude/settings.json` of a repository that passes carries no key but `enabledPlugins`.

  # Domain(runtime.job-execution):
  # # What a test repository may contain
  # The job that asks for a test session also writes the repository the session works in, so the repository is not
  # trusted. It lies in the one folder for throwaway repositories, links followed. The shared project settings it
  # carries may name the plugins to enable and nothing else. Its git setup may hold only what cannot start a program,
  # since the session's own program asks git about the repository before any confinement applies to it. A project may
  # also demand a mark of its own, a plain yes recorded in the repository, before it counts as a test one.

  resolved, root = repo.resolve(), tmp_root.resolve()

  # guard: only the throwaway folder, with every link followed
  if resolved == root or not resolved.is_relative_to(root):
    raise SessionRefusedError(f"the repository must lie under {tmp_root}")
  _check_git(resolved)

  # guard: any other key of the settings could widen the session
  if (extra := sorted(set(read_json_object(resolved / ClaudeSettingsFile.PROJECT))
                      - { ClaudeSettingsKey.ENABLED_PLUGINS })):
    raise SessionRefusedError(f"{ClaudeSettingsFile.PROJECT} of the repository carries {', '.join(extra)}")


def read_enabled_plugins(repo: Path) -> dict[str, bool]:
  """
  Collect the plugins the repository switches on or off.

  Guarantees:
    - No plugin that either settings file of the repository switches with a boolean is left out.

  Args:
    repo: Root of the repository.

  Returns:
    Plugin id to its switch, the local settings file laid over the project one.

  Raises:
    SessionRefusedError: If a settings file cannot be read.
  """

  # Contract:
  # Every plugin that either settings file of the repository switches with a boolean is in the result, so a caller
  # that switches off what the operator did not name misses none.

  enabled: dict[str, bool] = {}
  for name in ( ClaudeSettingsFile.PROJECT, ClaudeSettingsFile.LOCAL ):
    found = read_json_object(repo / name).get(ClaudeSettingsKey.ENABLED_PLUGINS)
    enabled |= { str(key): value for key, value in ( found.items() if isinstance(found, dict) else () )
                 if isinstance(value, bool) }
  return enabled


def check_mark(repo: Path, mark: tuple[str, str]) -> None:
  """
  Refuse a repository without the mark the project puts on its test ones.

  Guarantees:
    - Only the literal `true` under the key marks a repository.

  Args:
    repo: Root of the repository.
    mark: The repository-relative JSON file and the key in it that must be true.

  Raises:
    SessionRefusedError: If the file cannot be read or does not hold the literal `true` under the key.
  """

  # Contract:
  # Only the literal `true` under the key marks a repository; any other value MUST be refused.

  file, key = mark

  # guard: only the literal true marks a test repository
  if read_json_object(repo / file).get(key) is not True:
    raise SessionRefusedError(f"the repository is not marked as a test one: {file} has no {key} set to true")


def check_plugin(root: Path) -> None:
  """
  Refuse a folder that is not a plugin, or a plugin that brings a service.

  Args:
    root: Root of the plugin.

  Raises:
    SessionRefusedError: If the folder has no readable manifest or the plugin brings a service Claude Code would run
      outside the sandbox.
  """
  manifest = read_json_object(root / PluginFile.MANIFEST_DIR / PluginFile.MANIFEST)

  # guard: without a manifest there is nothing to judge
  if not manifest:
    raise SessionRefusedError(f"{root} is not a plugin")

  # the services it brings, as files and as manifest keys
  found = [ item for item in _SERVICE_FILES if (root / item).exists() ]
  found += [ key for key in _SERVICE_KEYS if key in manifest ]

  # guard: a service runs beside the session, outside its sandbox
  if found:
    names = ", ".join(found)
    raise SessionRefusedError(f"the plugin {root.name} brings services that run outside the sandbox: {names}")
