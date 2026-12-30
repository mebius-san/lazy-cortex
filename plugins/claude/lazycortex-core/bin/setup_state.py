"""
Record the plugin versions setup succeeded on in a project, and tell whether setup has to run there again.
"""
from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import lazy_setup  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import migration_steps  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import plugin_locator  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import SetupFile, SetupReleaseKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from runtime_state import atomic_write_text  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from setup_release import load_releases  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# Text encoding of every file read here.
_ENCODING = "utf-8"
# Program name every verb's argparse `prog` starts with.
_PROG = "lazycortex-core"
# The manifest under a plugin root.
_MANIFEST = ".claude-plugin/plugin.json"
# The files that say which plugins a project enables.
_SETTINGS_FILES = (".claude/settings.json", ".claude/settings.local.json")
# How a stamp writes its time.
_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"



# ----------------------------------------------------------------------------------------
class _Verb(StrEnum):
  """
  Name of a setup-state verb as spelled on the command line.

  Attributes:
    STAMP: Records a successful setup.
    CHECK: Tells whether setup has to run.
  """

  # The verb that records a successful setup.
  STAMP = "setup-stamp"
  # The verb that tells whether setup has to run.
  CHECK = "setup-check"



# ----------------------------------------------------------------------------------------
class _Field(StrEnum):
  """
  Keys and words of the documents the setup-state verbs read and print.

  Attributes:
    VERSION: The version a manifest or a stamp records.
    STAMPED_AT: When a stamp was written.
    STAMPED: The stamp files a run wrote.
    OK: The success value of the status key.
    NEEDED: Whether setup has to run.
    PLUGINS: The answers or reports per plugin.
    SKIPPED: The enabled plugins this machine cannot resolve.
    PLUGIN: The plugin name inside an entry of the discovery report.
    NAME: The plugin name a manifest records.
    SKILLS: The install chain inside the discovery report.
    INSTALLED_VERSION: The version the installed plugin records.
    STAMPED_VERSION: The version the last successful setup ran on.
    MIGRATIONS: The migration steps still to pass.
    APPLICABLE: The migration plan's steps to run.
    INVALID: The migration plan's steps that could not be judged.
  """

  # The version a manifest or a stamp records.
  VERSION = "version"
  # When a stamp was written.
  STAMPED_AT = "stamped_at"
  # The stamp files a run wrote.
  STAMPED = "stamped"
  # The success value of the status field.
  OK = "ok"
  # Whether setup has to run.
  NEEDED = "needed"
  # The answers per plugin.
  PLUGINS = "plugins"
  # Enabled plugins this machine cannot resolve.
  SKIPPED = "skipped"
  # The name inside an entry of the discovery report.
  PLUGIN = "plugin"
  # The plugin name a manifest records.
  NAME = "name"
  # The install chain inside the discovery report.
  SKILLS = "skills"
  # The version the installed plugin records.
  INSTALLED_VERSION = "installed_version"
  # The version the last successful setup ran on.
  STAMPED_VERSION = "stamped_version"
  # The migration steps still to pass.
  MIGRATIONS = "migrations"
  # The migration plan's steps to run, and those it could not judge.
  APPLICABLE = "applicable"
  INVALID = "invalid"



# ----------------------------------------------------------------------------------------
class _Reason(StrEnum):
  """
  Reason setup has to run for a plugin.

  Attributes:
    NO_STAMP: No successful setup is on record for the plugin.
    NO_VERSION: The installed plugin names no version to compare.
    MARKED_VERSIONS: A release after the recorded version, up to the installed one, needs setup.
    UNTRACKED_VERSION: The plugin's release record does not cover every version since the recorded one.
    DOWNGRADED: The installed plugin is older than the one setup ran on.
    MIGRATIONS: A migration step has not passed.
    NOT_INSTALLED: The project enables the plugin, but this machine cannot resolve it.
  """

  # No successful setup is on record for the plugin.
  NO_STAMP = "no-stamp"
  # The installed plugin names no version to compare.
  NO_VERSION = "no-version"
  # A version between the two needs setup.
  MARKED_VERSIONS = "marked-versions"
  # The versions between the two include some released without a record.
  UNTRACKED_VERSION = "untracked-version"
  # The installed plugin is older than the one setup ran on.
  DOWNGRADED = "downgraded"
  # A migration step has not passed.
  MIGRATIONS = "migrations"
  # The project enables the plugin, but this machine cannot resolve it.
  NOT_INSTALLED = "not-installed"


def cmd_setup_stamp(argv: list[str]) -> int:
  """
  Run the `setup-stamp` verb: record the plugin versions whose setup ran in a project.

  The verb does not judge whether setup succeeded; call it only after a run that did.

  Guarantees:
    - A stamp that already holds the version that ran stays byte for byte.
    - A stamp is written only for a plugin the project enables and this machine resolves.
    - A stamp names the version whose setup skills ran, even when a newer one was installed meanwhile. A plugin with
      no such skill is stamped at its installed version.

  Notes:
    - Takes `--repo` (default: `$LAZY_REPO_ROOT`, else the working directory, taken to its checkout root) and
      `--home` (default: the user's home directory).
    - Takes `--ran` once per plugin whose skills ran: the plugin root they were read from, or any directory inside
      it. A plugin given twice counts with its lowest version. A directory outside any plugin is a refusal.
    - Writes `.state/lazy-core.setup.<plugin>.json`, holding `version` and `stamped_at` in UTC. An enabled plugin
      with no skill in the install chain is stamped at its installed version. One that has such a skill but was not
      given in `--ran` gets no stamp, and neither does a plugin whose manifest names no version. Nothing is
      committed.
    - On success prints one JSON line `{"status": "ok", "stamped": [...]}`, the written files relative to the
      repository root.
    - Refuses with one JSON line `{"status": "error", "reason": ...}`. Stamps written before the failure stay on disk
      and are not listed.

  Args:
    argv: Command-line arguments that follow the verb name.

  Returns:
    0 on success, also when nothing had to be written; 1 on a refusal.

  Raises:
    SystemExit: With code 2 on a usage error, or 0 after `--help`; no JSON is printed.
  """

  # Contract:
  # A stamp that already holds the version that ran MUST stay byte for byte; the setup skill and the autosetup
  # agent commit what the verb writes, and a repeated setup must make no commit.

  # Contract:
  # A stamp MUST be written only for a plugin the project enables and this machine resolves; `setup-check` reads a
  # stamp as proof that setup succeeded on that plugin at that version.

  # Contract:
  # A stamp MUST name the version whose setup skills ran, NEVER a newer one installed meanwhile; an open session
  # keeps running the old skills after an update, and `setup-check` has to see that the new ones never ran. Only a
  # plugin with no setup skill is stamped at its installed version, because it has nothing to run.

  args = _parse_args(argv, _Verb.STAMP)
  repo, home = plugin_locator.query_repo_root(args.repo), _query_home(args.home)

  # each plugin's version is recorded once; an unchanged stamp stays byte for byte, so it makes no commit
  stamped = []
  try:
    ran = _read_ran_versions([ Path(item) for item in args.ran ])
    found = _discover(repo, home)
    chained = { entry[_Field.PLUGIN] for entry in found[_Field.SKILLS] }
    for plugin, root in found[_Field.PLUGINS].items():
      # a plugin with no skill to run has nothing left undone at the version installed now
      version = ran.get(plugin) if plugin in chained or plugin in ran else _read_version(Path(root) / _MANIFEST)
      rel = SetupFile.STAMP.format(plugin = plugin)
      # guard: a plugin without a version has nothing to record, and a recorded one needs no rewrite
      if version is None or version == _read_version(repo / rel):
        continue
      migration_steps.version_key(version)
      payload = { _Field.VERSION: version, _Field.STAMPED_AT: datetime.now(UTC).strftime(_TIME_FORMAT) }
      atomic_write_text(repo / rel, json.dumps(payload, indent = 2) + "\n")
      stamped.append(rel)
  except (OSError, ValueError) as error:
    return _refuse(str(error))

  # the written paths are what the caller commits
  print(json.dumps({ SetupReleaseKey.STATUS: _Field.OK, _Field.STAMPED: stamped }))
  return 0


def cmd_setup_check(argv: list[str]) -> int:
  """
  Run the `setup-check` verb: tell whether setup has to run in a project, and why.

  Guarantees:
    - Both answers, setup needed or not, exit 0; exit 1 means there is no answer.
    - Every marked release after the stamped version, up to the installed one, counts, the versions the project
      never installed included.
    - No stamp is written.

  Notes:
    - Takes `--repo` (default: `$LAZY_REPO_ROOT`, else the working directory, taken to its checkout root) and
      `--home` (default: the user's home directory).
    - On success prints one JSON line with `needed`, `plugins` and `skipped`. `needed` is true when any entry of
      `plugins` needs setup.
    - Each entry of `plugins`, by plugin name, holds `needed`, `installed_version` and `stamped_version` (null when
      unknown), `reasons`, `versions` (the releases after the stamp that need setup) and `migrations` (names of the
      steps still to pass, those that could not be judged included).
    - The values of `reasons` are `no-stamp`, `no-version`, `marked-versions`, `untracked-version`, `downgraded`,
      `migrations` and `not-installed`.
    - `skipped` names the enabled plugins this machine cannot resolve. Each of them also has an entry in `plugins`
      with the reason `not-installed` and a null `installed_version`, so it makes `needed` true.
    - A path that is not in a git repository is a refusal.
    - A `.claude/settings.json` or `.claude/settings.local.json` that cannot be parsed is a refusal.
    - Refuses with one JSON line `{"status": "error", "reason": ...}`. A refusal is no answer about the project.

  Args:
    argv: Command-line arguments that follow the verb name.

  Returns:
    0 for either answer; 1 on a refusal.

  Raises:
    SystemExit: With code 2 on a usage error, or 0 after `--help`; no JSON is printed.
  """

  # Contract:
  # Both answers, setup needed or not, MUST exit 0, and exit 1 MUST mean there is no answer, NEVER that setup is
  # not needed; the reader of exit 1 treats the project as needing setup.

  # Contract:
  # Every marked release after the stamped version, up to the installed one, MUST count, the versions the project
  # never installed included.

  # Contract:
  # The verb MUST NOT write a stamp; only a setup run that succeeded records one, so asking never makes a
  # project look set up.

  args = _parse_args(argv, _Verb.CHECK)
  repo, home = plugin_locator.query_repo_root(args.repo), _query_home(args.home)

  # guard: a mistyped path enables no plugins, which would answer that setup is not needed
  if plugin_locator.find_checkout_toplevel(repo) is None:
    return _refuse(f"{repo}: not a git repository")

  # the enabled plugins, each with the migration steps it still owes
  try:
    found = _discover(repo, home)
    roots = { plugin: Path(root) for plugin, root in found[_Field.PLUGINS].items() }
    plans = migration_steps.plan(repo, home, roots)[_Field.PLUGINS]
    plugins = { plugin: _check_plugin(repo, plugin, root, plan = plans.get(plugin) or {})
                for plugin, root in roots.items() }
  except (OSError, ValueError) as error:
    return _refuse(str(error))

  # nothing is known about a plugin this machine cannot resolve, so it counts as needing setup
  skipped = [ entry[_Field.PLUGIN] for entry in found[_Field.SKIPPED] ]
  for plugin in skipped:
    plugins[plugin] = _build_entry(stamped = _read_version(repo / SetupFile.STAMP.format(plugin = plugin)),
                                   reasons = [ _Reason.NOT_INSTALLED ])

  # one plugin in need is enough for the whole project
  print(json.dumps({
    _Field.NEEDED: any(entry[_Field.NEEDED] for entry in plugins.values()), _Field.PLUGINS: plugins,
    _Field.SKIPPED: skipped,
  }))
  return 0


def _read_ran_versions(dirs: list[Path]) -> dict[str, str]:
  """
  Read which version of each plugin a setup run worked with.

  Args:
    dirs: Directories inside the plugin roots the skills were read from.

  Returns:
    The lowest version given for each plugin; a plugin whose manifest names no version is left out.

  Raises:
    ValueError: When a directory lies in no plugin, or its manifest is broken or names no plugin or a version that
      cannot be compared.
    OSError: When a manifest cannot be read.
  """
  versions: dict[str, str] = {}
  for item in dirs:
    root = next((base for base in (item, *item.parents) if (base / _MANIFEST).is_file()), None)
    # guard: a mistyped directory must not pass for a plugin that was never set up
    if root is None:
      raise ValueError(f"{item}: not inside a plugin")
    manifest = json.loads((root / _MANIFEST).read_text(encoding = _ENCODING))
    name = manifest.get(_Field.NAME) if isinstance(manifest, dict) else None
    # guard: without a name the version belongs to no plugin
    if not isinstance(name, str):
      raise ValueError(f"{root / _MANIFEST}: names no plugin")

    # a plugin updated in the middle of the run is only as far as its older half
    version = _read_version(root / _MANIFEST)
    if version is not None:
      known = versions.get(name, version)
      versions[name] = min(known, version, key = migration_steps.version_key)
  return versions


def _discover(repo: Path, home: Path) -> dict:
  """
  List the plugins a project enables, refusing settings that cannot be read.

  Args:
    repo: Repository root of the project.
    home: Home directory holding the plugin registry.

  Returns:
    The report of `lazy_setup.discover`.

  Raises:
    ValueError: When a settings file is not a JSON object, or two skills claim to close one setup phase.
    OSError: When a settings file cannot be read.
  """
  # guard: discovery reads a broken file as one enabling nothing, which would answer that no plugin needs setup
  for rel in _SETTINGS_FILES:
    path = repo / rel
    if path.is_file() and not isinstance(json.loads(path.read_text(encoding = _ENCODING)), dict):
      raise ValueError(f"{rel}: not a JSON object")
  return lazy_setup.discover(repo, home)


def _check_plugin(repo: Path, plugin: str, root: Path, *, plan: dict) -> dict:
  """
  Judge whether one plugin needs setup in a project.

  Args:
    repo: Repository root of the project.
    plugin: Plugin name.
    root: Root directory of the installed plugin.
    plan: The plugin's migration report; empty when there is none.

  Returns:
    The plugin's entry of the `setup-check` answer.

  Raises:
    ValueError: When an installed version or a stamped version cannot be compared.
  """
  installed = _read_version(root / _MANIFEST)
  stamped = _read_version(repo / SetupFile.STAMP.format(plugin = plugin))
  migrations = [ Path(step[SetupReleaseKey.PATH]).stem
                 for key in (_Field.APPLICABLE, _Field.INVALID) for step in plan.get(key) or [] ]

  # Domain(install.reconciliation):
  # # A project learns it needs setup from the record of its last successful run
  # A project keeps a stamp for each plugin, holding the version that the last successful setup worked on. Only a
  # successful run moves the stamp, so a project whose setup failed is judged against the older success.
  #
  # A plugin needs setup when it has no stamp, when the installed plugin names no comparable version, or when the
  # step from the stamped version to the installed one asks for it. A migration step that has not passed also calls
  # for setup, whether it is still to run or could not be judged. One plugin in need is enough for the whole
  # project. A plugin the project does not enable does not weigh in. An enabled plugin that this machine cannot
  # resolve counts as needing setup, because nothing is known about it. A project whose settings cannot be read, or
  # a place that is not a repository, gets no answer at all, never the answer that nothing is needed.

  # the versions are compared only when both are known; an unknown one always calls for setup
  reasons = []
  versions: list[str] = []
  if stamped is None:
    reasons.append(_Reason.NO_STAMP)
  if installed is None:
    reasons.append(_Reason.NO_VERSION)
  if stamped is not None and installed is not None:
    found, versions = _compare_versions(root, stamped, installed)
    reasons += found
  if migrations:
    reasons.append(_Reason.MIGRATIONS)

  # the plugin's part of the answer
  return _build_entry(installed = installed, stamped = stamped, reasons = reasons, versions = versions,
                      migrations = migrations)


def _build_entry(*,
                 reasons: list[_Reason],
                 installed: str | None = None,
                 stamped: str | None = None,
                 versions: list[str] | None = None,
                 migrations: list[str] | None = None) -> dict:
  """
  Build one plugin's entry of the `setup-check` answer.

  Args:
    reasons: Why the plugin needs setup; empty when it does not.
    installed: Version of the installed plugin, or `None` when unknown.
    stamped: Version setup last succeeded on, or `None` when unknown.
    versions: Releases after the stamp that need setup.
    migrations: Names of the migration steps still to pass.

  Returns:
    The entry; the plugin needs setup when there is any reason.
  """
  return {
    _Field.NEEDED: bool(reasons), _Field.INSTALLED_VERSION: installed, _Field.STAMPED_VERSION: stamped,
    SetupReleaseKey.REASONS: reasons, SetupReleaseKey.VERSIONS: versions or [], _Field.MIGRATIONS: migrations or [],
  }


def _compare_versions(root: Path, stamped: str, installed: str) -> tuple[list[_Reason], list[str]]:
  """
  Judge what the step from the stamped version to the installed one asks of setup.

  A plugin whose release record is missing or broken counts as untracked.

  Args:
    root: Root directory of the installed plugin.
    stamped: Version setup last succeeded on.
    installed: Version of the installed plugin.

  Returns:
    The reasons setup is needed, and the recorded releases that need it; both empty for equal versions.

  Raises:
    ValueError: When either version cannot be compared.
  """
  before, now = migration_steps.version_key(stamped), migration_steps.version_key(installed)

  # Domain(install.reconciliation):
  # # Every version passed over counts, not only the one installed
  # A project that moves from its stamped version to a newer one needs setup when any version after the stamp, up to
  # and including the installed one, is marked as needing it. Versions the project never installed count too,
  # because what they changed has still not been laid out there.
  #
  # A plugin records the version from which it has been keeping these marks, and a version once marked stays marked.
  # A stamp older than that start, or a record that is missing or broken, leaves versions nothing is known about, and
  # an unrecorded version is treated as needing setup. Equal versions ask for nothing. An installed plugin older than
  # the stamped version needs setup, because the older plugin does not know what the newer one laid out.

  # guard: setup ran on this very version
  if before == now:
    return [], []

  # guard: an older plugin does not know what a newer one laid out
  if before > now:
    return [ _Reason.DOWNGRADED ], []

  # a missing or broken record says nothing about the versions between, so they count as needing setup
  try:
    record = load_releases(root)
  except (OSError, ValueError):
    record = None
  if record is None:
    return [ _Reason.UNTRACKED_VERSION ], []

  # every version after the recorded one counts, the ones the project never installed included
  versions = [ version for version in record[SetupReleaseKey.VERSIONS]
               if before < migration_steps.version_key(version) <= now ]
  reasons = [ _Reason.MARKED_VERSIONS ] if versions else []
  if before < migration_steps.version_key(record[SetupReleaseKey.TRACKED_FROM]):
    reasons.append(_Reason.UNTRACKED_VERSION)
  return reasons, versions


def _read_version(path: Path) -> str | None:
  """
  Read the version a JSON file records.

  Args:
    path: A plugin manifest or a stamp file.

  Returns:
    The version, or `None` when the file is unreadable or holds no comparable version string.
  """

  # an unreadable file, or one whose version cannot be compared, names no version
  try:
    data = json.loads(path.read_text(encoding = _ENCODING))
    version = data.get(_Field.VERSION) if isinstance(data, dict) else None
    # guard: only a version string can be compared
    if not isinstance(version, str):
      return None
    migration_steps.version_key(version)
  except (OSError, ValueError):
    return None
  return version


def _parse_args(argv: list[str], verb: str) -> argparse.Namespace:
  """
  Parse the command line of a setup-state verb.

  Args:
    argv: Command-line arguments that follow the verb name.
    verb: Verb name shown in usage messages.

  Returns:
    The parsed options `repo` and `home`, each `None` when not given, and for `setup-stamp` the list `ran`.

  Raises:
    SystemExit: On a usage error or after `--help`.
  """

  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = f"{_PROG} {verb}")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--repo", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--home", default = None, help = "Home directory holding the plugin registry")
  if verb == _Verb.STAMP:
    # waiver: argparse CLI signature and help strings, not domain keys
    parser.add_argument("--ran", action = "append", required = True, metavar = "DIR",
                        help = "Plugin root the setup skills were read from; repeat per plugin")
  return parser.parse_args(argv)


def _query_home(value: str | None) -> Path:
  """
  Return the home directory a verb works with.

  Args:
    value: Directory given on the command line, or `None`.

  Returns:
    The given directory, else the user's home.

  Raises:
    RuntimeError: When no directory is given and the user's home cannot be determined.
  """
  return Path(value) if value is not None else Path.home()


def _refuse(reason: str) -> int:
  """
  Print a refusal as one JSON line.

  Args:
    reason: Why the call was refused.

  Returns:
    The exit code of a refusal, 1.
  """

  # the refusal is one JSON line, never a traceback
  print(json.dumps({ SetupReleaseKey.STATUS: SetupReleaseKey.ERROR, SetupReleaseKey.REASON: reason }))
  return 1
