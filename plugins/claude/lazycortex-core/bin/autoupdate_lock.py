"""
Plugin auto-update lock of a daemon checkout.

Every expert job is a Claude Code session, and a session updates plugins on its own when it starts. The daemon
checkout must receive new plugin versions only through rollout, so its gitignored local Claude settings turn that
update pass off. The lock is written only in the checkout the `daemon.run_here` gate names for this host; every other
checkout, an operator's working copy above all, is left as it is.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import ClaudeSettingsFile, ClaudeSettingsKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from install_cli import evaluate_run_here  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from runtime_state import atomic_write_text  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The `daemon.run_here` verdict naming this host and this checkout.
_RUN_HERE = "run-here"
# The environment variable that turns Claude Code's whole update pass off.
_DISABLE_AUTOUPDATER = "DISABLE_AUTOUPDATER"
# The value that turns the update pass off.
_DISABLED = "1"
# The environment variable that turns the plugin update pass back on despite the switch above.
_FORCE_AUTOUPDATE_PLUGINS = "FORCE_AUTOUPDATE_PLUGINS"
# Exit code of a `--check` run that finds the daemon checkout unlocked, and of a refused run.
_EXIT_FAILED = 1



# ----------------------------------------------------------------------------------------
class LockReportKey:
  """
  Field names of the JSON report the `autoupdate-lock` verb prints.

  Attributes:
    STATUS: The verdict word of the run.
    PATH: The local settings file the run reads and writes.
    CHANGED: The keys a write set or removed, dotted.
    MISSING: The keys a check found absent or wrong, dotted.
    UNFIXABLE: The keys of the tracked project settings that undo the lock, dotted.
    ERROR: Why a run was refused.
  """

  # The verdict word of the run.
  STATUS = "status"
  # The local settings file the run reads and writes.
  PATH = "path"
  # The keys a write set or removed, dotted.
  CHANGED = "changed"
  # The keys a check found absent or wrong, dotted.
  MISSING = "missing"
  # The keys of the tracked project settings that undo the lock, dotted.
  UNFIXABLE = "unfixable"
  # Why a run was refused.
  ERROR = "error"



# ----------------------------------------------------------------------------------------
class LockStatus:
  """
  Verdict words of the `autoupdate-lock` verb.

  Attributes:
    NOT_DAEMON_CHECKOUT: The checkout is not the one the daemon runs in on this host; nothing is read or written.
    LOCKED: A write set the lock, or a check found it in place.
    UNCHANGED: A write found the lock already in place and wrote nothing.
    UNLOCKED: A check found a key missing or wrong, or the tracked settings undo the lock.
    ERROR: A settings file could not be read as a JSON object; nothing was written.
  """

  # The checkout is not the one the daemon runs in on this host; nothing is read or written.
  NOT_DAEMON_CHECKOUT = "not-daemon-checkout"
  # A write set the lock, or a check found it in place.
  LOCKED = "locked"
  # A write found the lock already in place and wrote nothing.
  UNCHANGED = "unchanged"
  # A check found a key missing or wrong, or the tracked settings undo the lock.
  UNLOCKED = "unlocked"
  # A settings file could not be read as a JSON object; nothing was written.
  ERROR = "error"



# ----------------------------------------------------------------------------------------
class AutoUpdateLock:
  """
  The plugin auto-update lock of one checkout's local Claude settings.

  Attributes:
    repo: Root of the checkout whose settings are read and, in the daemon checkout, written.
  """

  def __init__(self, *, repo: Path) -> None:
    """
    Bind the lock to one checkout.

    Args:
      repo: Root of the checkout.
    """
    # the checkout whose local settings carry the lock
    self.repo: Path = repo

  @property
  def local_path(self) -> Path:
    """
    The checkout's gitignored local Claude settings file, the only file the lock writes.
    """
    return self.repo / ClaudeSettingsFile.LOCAL

  def is_daemon_checkout(self) -> bool:
    """
    Tell whether this checkout is the one the daemon runs in on this host.

    Returns:
      True when the `daemon.run_here` gate names this host and this checkout.

    Raises:
      json.JSONDecodeError: If the tracked `lazy.settings.json` is not valid JSON.
    """
    return evaluate_run_here(self.repo) == _RUN_HERE

  def check(self) -> dict[str, object]:
    """
    Report which lock keys the checkout's local settings miss, without writing.

    Returns:
      `status`, `path`, `missing` and `unfixable`: `not-daemon-checkout` with both lists empty outside the daemon
      checkout; else `unlocked` when a key is missing or wrong or the tracked settings undo the lock, `locked`
      otherwise.

    Raises:
      ValueError: If a settings file is not valid JSON, or the local file holds a non-object where the lock goes.
      OSError: If a settings file cannot be read.
    """

    # guard: outside the daemon checkout the lock is not owed
    if not self.is_daemon_checkout():
      return self._report(LockStatus.NOT_DAEMON_CHECKOUT, LockReportKey.MISSING, [], [])

    # the lock is laid over a copy, so the keys it would touch are the keys missing now
    project = self._read(self.repo / ClaudeSettingsFile.PROJECT)
    local = self._read(self.local_path)
    missing = self._lay(copy.deepcopy(local), project)
    unfixable = self._find_unfixable(project)
    status = LockStatus.UNLOCKED if missing or unfixable else LockStatus.LOCKED
    return self._report(status, LockReportKey.MISSING, missing, unfixable)

  def apply(self) -> dict[str, object]:
    """
    Write the lock into the daemon checkout's local settings.

    Guarantees:
      - Only the daemon checkout's local Claude settings file is ever written; the tracked project file never is, and
        no other checkout is touched.
      - Every key of the local file other than the lock keys keeps its value and its place.
      - A marketplace entry the local file already holds keeps every key except `autoUpdate`.
      - Nothing is written when the lock is already in place.
      - A run refused because a settings file is not valid JSON or not a JSON object writes nothing.

    Returns:
      `status`, `path`, `changed` and `unfixable`: `not-daemon-checkout` outside the daemon checkout, `locked` when
      keys were written, `unchanged` when the lock was already in place.

    Raises:
      ValueError: If a settings file is not valid JSON, or the local file holds a non-object where the lock goes;
        nothing is written then.
      OSError: If a settings file cannot be read or the local file cannot be written.
    """

    # Contract:
    # Only the daemon checkout's local Claude settings file is ever written. The tracked project file is NEVER
    # written, and no other checkout is touched.

    # Contract:
    # Every key of the local file other than the lock keys keeps its value and its place.

    # Contract:
    # A marketplace entry the local file already holds keeps every key except `autoUpdate`.

    # Contract:
    # When the lock is already in place nothing is written.

    # Contract:
    # A run refused because a settings file is not valid JSON or not a JSON object writes nothing.

    # guard: outside the daemon checkout nothing is written
    if not self.is_daemon_checkout():
      return self._report(LockStatus.NOT_DAEMON_CHECKOUT, LockReportKey.CHANGED, [], [])

    # the lock is laid over the local document in place; a document it leaves as it was is not written
    project = self._read(self.repo / ClaudeSettingsFile.PROJECT)
    local = self._read(self.local_path)
    changed = self._lay(local, project)
    if changed:
      self.local_path.parent.mkdir(parents = True, exist_ok = True)
      atomic_write_text(self.local_path, json.dumps(local, indent = 2) + "\n")

    # the report names what was written and what only the operator can remove
    status = LockStatus.LOCKED if changed else LockStatus.UNCHANGED
    return self._report(status, LockReportKey.CHANGED, changed, self._find_unfixable(project))

  def _report(self, status: str, field: str, keys: list[str], unfixable: list[str]) -> dict[str, object]:
    """
    Build the verb's report.

    Args:
      status: The verdict word.
      field: The name of the key list, `changed` for a write and `missing` for a check.
      keys: The dotted keys of that list.
      unfixable: The dotted keys of the tracked settings that undo the lock.

    Returns:
      The report mapping.
    """
    return {
      LockReportKey.STATUS: status,
      LockReportKey.PATH: str(self.local_path),
      field: keys,
      LockReportKey.UNFIXABLE: unfixable,
    }

  @staticmethod
  def _read(path: Path) -> dict:
    """
    Parse one settings file as a JSON object, keeping its key order.

    Args:
      path: The settings file; it need not exist.

    Returns:
      The file's top-level object, empty when the file is missing or empty.

    Raises:
      ValueError: If the file is not valid JSON or its top level is not a JSON object.
      OSError: If the file cannot be read.
    """

    # guard: a missing file records nothing
    if not path.is_file():
      return {}

    # the file's content; an empty file reads as an empty object
    # waiver: stdlib encoding idiom
    doc = json.loads(path.read_text(encoding = "utf-8") or "{}")

    # guard: a file that is not an object cannot take keys
    if not isinstance(doc, dict):
      raise ValueError(f"{path}: settings file is not a JSON object")
    return doc

  @staticmethod
  def _child(doc: dict, key: str, where: str) -> dict:
    """
    Return the object a document holds under one key, adding an empty one when the key is absent.

    Args:
      doc: The object that holds the key, changed in place when the key is absent.
      key: The key.
      where: The dotted name of the key, for the refusal message.

    Returns:
      The object under the key.

    Raises:
      ValueError: If the key holds a non-object.
    """
    child = doc.setdefault(key, {})

    # guard: a non-object is the operator's value and cannot take the lock
    if not isinstance(child, dict):
      raise ValueError(f"local settings hold {where} as a non-object; it cannot take the auto-update lock")
    return child

  @classmethod
  def _lay(cls, local: dict, project: dict) -> list[str]:
    """
    Lay the lock over a local settings document in place.

    Args:
      local: The local settings document, changed in place.
      project: The tracked project settings document, read only.

    Returns:
      The dotted keys set or removed, in the order they were touched.

    Raises:
      ValueError: If the local document holds a non-object where the lock goes, or a marketplace the project
        declares is not an object.
    """

    # Domain(runtime.plugin-autoupdate):
    # # The daemon checkout never updates its own plugins
    # A daemon checkout takes a new plugin version only when the operator rolls it out, never because a job session
    # found a newer one when it started. Its local settings therefore switch the whole update pass off, withdraw the
    # switch that forces plugin updates back on, and switch updating off for every marketplace the project declares
    # and every marketplace the local settings already name. A marketplace the local settings do not name yet is
    # taken over whole from the project's declaration, so it keeps its source; one they already name keeps
    # everything the operator wrote except its update switch.

    changed: list[str] = []

    # the environment switch that turns the whole update pass off, and the one that would force plugins back on
    env_key = ClaudeSettingsKey.ENV
    env = cls._child(local, env_key, env_key)
    if env.get(_DISABLE_AUTOUPDATER) != _DISABLED:
      env[_DISABLE_AUTOUPDATER] = _DISABLED
      changed.append(f"{env_key}.{_DISABLE_AUTOUPDATER}")
    if _FORCE_AUTOUPDATE_PLUGINS in env:
      del env[_FORCE_AUTOUPDATE_PLUGINS]
      changed.append(f"{env_key}.{_FORCE_AUTOUPDATE_PLUGINS}")

    # every marketplace the project declares or the local document already names, project order first
    markets_key = ClaudeSettingsKey.EXTRA_KNOWN_MARKETPLACES
    declared = project.get(markets_key)
    declared = declared if isinstance(declared, dict) else {}
    present = local.get(markets_key, {})

    # guard: a non-object is the operator's value and names no marketplace the lock could reach
    if not isinstance(present, dict):
      raise ValueError(f"local settings hold {markets_key} as a non-object; it cannot take the auto-update lock")
    names = list(dict.fromkeys([ *declared, *present ]))

    # guard: no marketplace is declared anywhere, so the environment switches are the whole lock
    if not names:
      return changed

    # each marketplace gets the update switch off; an absent entry is copied whole from the project first
    markets = cls._child(local, markets_key, markets_key)
    for name in names:
      if name not in markets:
        source = declared[name]

        # guard: a project declaration that is not an object has nothing to copy
        if not isinstance(source, dict):
          raise ValueError(f"project settings hold {markets_key}.{name} as a non-object; it cannot be copied")
        markets[name] = copy.deepcopy(source)
      entry = cls._child(markets, name, f"{markets_key}.{name}")
      if entry.get(ClaudeSettingsKey.AUTO_UPDATE) is not False:
        entry[ClaudeSettingsKey.AUTO_UPDATE] = False
        changed.append(f"{markets_key}.{name}.{ClaudeSettingsKey.AUTO_UPDATE}")
    return changed

  @staticmethod
  def _find_unfixable(project: dict) -> list[str]:
    """
    Name the keys of the tracked project settings that undo the lock and that only the operator may remove.

    Args:
      project: The tracked project settings document.

    Returns:
      The dotted keys; empty when the tracked settings leave the lock in force.
    """
    env = project.get(ClaudeSettingsKey.ENV)
    forced = isinstance(env, dict) and _FORCE_AUTOUPDATE_PLUGINS in env
    return [ f"{ClaudeSettingsKey.ENV}.{_FORCE_AUTOUPDATE_PLUGINS}" ] if forced else []


def cmd_autoupdate_lock(argv: list[str]) -> int:
  """
  Run the `autoupdate-lock` subcommand: write, or with `--check` verify, the plugin auto-update lock.

  Prints one JSON line: the write report `{status, path, changed, unfixable}`, the check report
  `{status, path, missing, unfixable}`, or `{status: "error", path, error}` when a settings file cannot be read as a
  JSON object.

  Args:
    argv: Argument vector after the subcommand name: the required `--repo-root` and an optional `--check`.

  Returns:
    Process exit code: 0 after a write and after a check that finds nothing owed; 1 after a check that finds the
    daemon checkout unlocked, and after a refused run, which writes nothing.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """
  # the verb's command line: the checkout and the read-only switch
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core autoupdate-lock")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--repo-root", required = True, help = "absolute path of the checkout whose lock is written")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--check", action = "store_true", help = "only report the keys the lock is missing")
  args = parser.parse_args(argv)
  lock = AutoUpdateLock(repo = Path(args.repo_root))

  # a check answers by exit code; a write always ends in 0 unless refused
  try:
    report = lock.check() if args.check else lock.apply()
  except (ValueError, OSError) as error:
    print(json.dumps({ LockReportKey.STATUS: LockStatus.ERROR, LockReportKey.PATH: str(lock.local_path),
                       LockReportKey.ERROR: str(error) }, ensure_ascii = False))
    return _EXIT_FAILED

  # the report goes out as one line
  print(json.dumps(report, ensure_ascii = False))
  return _EXIT_FAILED if report[LockReportKey.STATUS] == LockStatus.UNLOCKED else 0
