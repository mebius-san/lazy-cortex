from __future__ import annotations

import argparse
import dataclasses
import enum
import hashlib
import json
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# A value read from a JSON document
type JsonValue = dict[str, JsonValue] | list[JsonValue] | str | int | float | bool | None

# The inputs that decide what `node_modules` must carry, each with the plain words an operator reads when it changed
INPUT_LABELS: dict[str, str] = {
  "dependencies": "the dependencies",
  "devDependencies": "the development dependencies",
  "engines": "the engine requirements (engines)",
  "type": "the module type (type)",
  "package-lock": "the lockfile (package-lock.json)",
  "nvmrc": "the pinned Node version (.nvmrc)",
  "node-version": "the pinned Node version (.node-version)",
  "tools": "the checker tool list",
}
# The files beside `package.json` that pin a Node version, by the input each one feeds
PIN_FILES: dict[str, str] = { "nvmrc": ".nvmrc", "node-version": ".node-version" }
# The `package.json` fields whose entries the package installer installs
DEPENDENCY_FIELDS: tuple[str, ...] = ( "dependencies", "devDependencies" )
# The `package.json` fields that hold the project's engine requirements and its module type
ENGINES_FIELD = "engines"
TYPE_FIELD = "type"
# The lockfile field that holds one record per installed package path, the project itself under the empty path
LOCK_PACKAGES_FIELD = "packages"
# The file at the project root that declares the project
PACKAGE_NAME = "package.json"
# How a pin file's bytes that are no UTF-8 are read: kept one for one, so any content has a fingerprint of its own
PIN_DECODE_ERRORS = "surrogateescape"


# ----------------------------------------------------------------------------------------
class Command(enum.StrEnum):
  """
  The commands of the modules-spec command line.

  Attributes:
    INSTALL_COMMAND: Command printing the package-installer command for the project's modules.
    SETTING: Command printing one of the plugin's own settings from the project file.
    FRESH: Command printing whether the modules were set up against the current requirement inputs.
    STAMP: Command recording the current requirement inputs inside the modules.
    WORKTREE_LINK: Command printing the one line that names the modules path a job worktree must carry.
    DIAGNOSE: Command printing why the modules cannot be used and what happens next.
  """

  INSTALL_COMMAND = "install-command"
  SETTING = "setting"
  FRESH = "fresh"
  STAMP = "stamp"
  WORKTREE_LINK = "worktree-link"
  DIAGNOSE = "diagnose"


# ----------------------------------------------------------------------------------------
@dataclasses.dataclass(frozen = True, kw_only = True)
class Usability:
  """
  Whether a project's installed modules meet the project's requirements.

  Attributes:
    UNMET_KEY: Name of the JSON field that carries the unmet requirements.
    MISMATCH_KEY: Name of the JSON field that carries the Node verdict.

    unmet: One line per requirement the installed modules do not meet, as the operator reads it.
    interpreter_mismatch: Whether the running Node falls outside the Node version the project asks for.
  """

  # left unannotated on purpose: an annotated name would become a field of the dataclass
  UNMET_KEY = "unmet"
  MISMATCH_KEY = "interpreter_mismatch"

  unmet: tuple[str, ...] = ()
  interpreter_mismatch: bool = False

  @property
  def usable(self) -> bool:
    """
    Whether the checks can run: every requirement met and a Node the project accepts.
    """
    return not self.unmet and not self.interpreter_mismatch

  def to_json(self) -> str:
    """
    Write the report as one line of JSON.

    Returns:
      The JSON object text `from_json` reads back.
    """
    return json.dumps({ self.UNMET_KEY: list(self.unmet), self.MISMATCH_KEY: self.interpreter_mismatch })

  @classmethod
  def from_json(cls, text: str) -> Usability | None:
    """
    Read a report written by `to_json`.

    Args:
      text: The JSON text.

    Returns:
      The report, or `None` when the text is not a JSON object carrying both fields with their types.
    """
    # guard: text that is not JSON carries no report
    try:
      data = json.loads(text)
    except ValueError:
      return None

    # guard: only an object can carry the fields
    if not isinstance(data, dict):
      return None

    # guard: an unmet list that is missing or holds anything but text is no report
    unmet, mismatch = data.get(cls.UNMET_KEY), data.get(cls.MISMATCH_KEY)
    if not isinstance(unmet, list) or not all(isinstance(item, str) for item in unmet):
      return None

    # guard: a Node verdict that is missing or not a flag is no report
    if not isinstance(mismatch, bool):
      return None
    return cls(unmet = tuple(unmet), interpreter_mismatch = mismatch)


# ----------------------------------------------------------------------------------------
class Diagnosis:
  """
  The texts that tell why a project's installed modules cannot be used and what happens next.

  Attributes:
    NO_PACKAGE: The project has no `package.json`, so nothing declares what to install.
    MISSING: The project has no `node_modules` directory.
    TOOL: The installed modules lack one of the checker tools, named by `tool`.
    NO_STAMP: The installed modules carry no record of the requirements they were set up against.
    STAMP: The modules were set up against other requirements; `changed` names the inputs that changed.
    STAMP_UNKNOWN: The modules were set up against other requirements, and no record tells which inputs.
    INTERPRETER: The running Node does not satisfy the project's Node requirement.
    NODE_REFUSED: The running Node, named by `running`, misses the requirements `required` lists, so nothing that
      needs the project's modules runs; no install changes that.
    NODE_REQUIREMENT: One Node requirement the running Node misses: where it is written (`source`) and its text
      (`wanted`).
    REQUIREMENT: The modules do not meet the project's declared requirements; `unmet` lists each one that fails.
    UNMET_ABSENT: One unmet requirement whose package is not installed, named by `requirement`.
    UNMET_VERSION: One unmet requirement whose package is installed at `version`, outside its range.
    STOP: What happens next: the job stops, the operator brings the environment up to date, then continues or
      rebuilds.
  """

  # The project has no package.json, so nothing declares what to install.
  NO_PACKAGE = "[lazy-js] the project at {project} has no package.json"
  # The project has no node_modules directory.
  MISSING = "[lazy-js] the project's node_modules at {modules} does not exist"
  # The installed modules lack one of the checker tools.
  TOOL = "[lazy-js] the project's node_modules at {modules} lacks {tool}"
  # The installed modules carry no record of the requirements they were set up against.
  NO_STAMP = ("[lazy-js] the project's node_modules at {modules} was never set up by cfg-js, so it is not known to "
              "match the project")
  # The modules were set up against other requirements; the inputs that changed are named.
  STAMP = "[lazy-js] the project's node_modules at {modules} is out of date: {changed} changed since it was set up"
  # The modules were set up against other requirements, and no record tells which inputs.
  STAMP_UNKNOWN = ("[lazy-js] the project's node_modules at {modules} is out of date: the project's requirements "
                   "changed since it was set up")
  # The running Node does not satisfy the project's Node requirement.
  INTERPRETER = ("[lazy-js] the running Node does not match the Node version the project at {project} asks for "
                 "(engines.node, .nvmrc or .node-version)")
  # The running Node misses what the project asks for; both versions are named, and no install changes it.
  NODE_REFUSED = ("[lazy-js] the running Node {running} is not the Node the project at {project} asks for "
                  "({required}); switch to a matching Node — installing modules does not change it")
  # One Node requirement the running Node misses: where it is written and its text.
  NODE_REQUIREMENT = "{source} asks for {wanted}"
  # The modules do not meet the project's declared requirements; each failing one is listed.
  REQUIREMENT = "[lazy-js] the project's node_modules at {modules} does not meet the project's requirements: {unmet}"
  # One unmet requirement: its package is not installed.
  UNMET_ABSENT = "{requirement} is not installed"
  # One unmet requirement: its package is installed at a version outside the range.
  UNMET_VERSION = "{requirement} has {version} installed"
  # What happens next.
  STOP: tuple[str, ...] = (
    "[lazy-js] The job stops here. It does not repair or set up the environment itself.",
    "[lazy-js] Ask the operator to bring the environment up to date: run /lazy-js.install, or cfg-js in a console.",
    "[lazy-js] Then the operator continues the job or rebuilds it.",
  )


# ----------------------------------------------------------------------------------------
class ModulesSpec:
  """
  The environment a project's `package.json` asks for, as the project's `node_modules` must carry it.

  Responsibilities:
    - Name the package-installer command that brings `node_modules` to the project's requirements.
    - Fingerprint the requirement inputs and record or compare that fingerprint inside `node_modules`.
    - Explain why `node_modules` cannot be used as it stands: by the requirements a usability report found unmet,
      and only without such a report by the record of its setup, naming the inputs that changed when it can.

  Guarantees:
    - A project without `package.json` reads as one declaring no requirements.

  Attributes:
    TOOLS: Names of the checker packages `node_modules` must carry on top of the project's requirements.
    SECTION: The `package.json` key that holds the plugin's own settings.
    MODULES_NAME: Directory name, at the project root, of the installed modules.
    LOCK_NAME: File name, at the project root, of the package installer's lockfile.
    STAMP_NAME: File name inside `node_modules` that holds the requirement fingerprint.
    INPUTS_NAME: File name inside `node_modules` that holds the fingerprint of each requirement input.

    project_dir: Root directory of the project.
    package: Path of the project's `package.json`.
    data: Parsed `package.json` content.
  """

  TOOLS: tuple[str, ...] = ( "eslint", "@stylistic/eslint-plugin", "globals", "typescript", "@types/node" )
  SECTION = "lazy-js"
  MODULES_NAME = "node_modules"
  LOCK_NAME = "package-lock.json"
  STAMP_NAME = ".lazy-js-cfg"
  # The record, beside the stamp, of each requirement input's fingerprint, from which a mismatch names what changed
  INPUTS_NAME = ".lazy-js-cfg-inputs.json"

  def __init__(self, *, project_dir: Path) -> None:
    """
    Read the project's `package.json`.

    Args:
      project_dir: Root directory of the project.

    Raises:
      ValueError: The project's `package.json` is not valid JSON, or its top level is not an object.
      OSError: The project's `package.json` exists and cannot be read.
    """
    self.project_dir: Path = project_dir
    self.package: Path = project_dir / PACKAGE_NAME
    self.data: dict[str, JsonValue] = self._read_package()

  @property
  def modules_dir(self) -> Path:
    """
    The project's `node_modules` directory, which always sits at the project root.
    """
    return self.project_dir / self.MODULES_NAME

  def read_setting(self, key: str) -> str:
    """
    Read one of the plugin's own settings from `package.json`.

    Args:
      key: The setting's name inside the plugin's settings object.

    Returns:
      The value as JSON text, or an empty string when the project sets no such key.
    """
    section = self.data.get(self.SECTION)

    # guard: no settings object, or one without the key, sets nothing
    if not isinstance(section, dict) or key not in section:
      return ""
    return json.dumps(section[key], sort_keys = True)

  def is_lock_agreed(self) -> bool:
    """
    Tell whether the project carries a lockfile that records the dependencies `package.json` declares.

    Returns:
      `True` when `package-lock.json` exists and its record of the project's own dependencies and development
      dependencies equals what `package.json` declares; `False` otherwise, including for a lockfile that cannot be
      read or that keeps no such record.
    """
    # guard: no lockfile, or one that cannot be read as JSON, agrees with nothing
    try:
      lock = json.loads(( self.project_dir / self.LOCK_NAME ).read_text(encoding = "utf-8"))
    except (OSError, ValueError):
      return False

    # the lockfile's record of the project itself sits under the empty package path
    packages = lock.get(LOCK_PACKAGES_FIELD) if isinstance(lock, dict) else None
    root = packages.get("") if isinstance(packages, dict) else None

    # guard: an old lockfile format keeps no record of the project's own declarations
    if not isinstance(root, dict):
      return False
    return all(( root.get(field) or {} ) == ( self.data.get(field) or {} ) for field in DEPENDENCY_FIELDS)

  def read_install_command(self) -> str:
    """
    Name the package-installer command that brings `node_modules` to the project's requirements.

    Returns:
      `ci` when the lockfile agrees with `package.json`, `install` otherwise.
    """

    # Domain(install.reconciliation):
    # # Choosing the package-installer command
    # A project's modules are installed from its lockfile whenever the lockfile records exactly the dependencies
    # the project declares: that install is reproducible and never rewrites the lockfile. When there is no lockfile,
    # or the declared dependencies moved on since it was written, the reproducible install would refuse, so the
    # resolving install runs instead and brings the lockfile up to date with the declarations.

    # the reproducible install needs a lockfile that agrees with the declarations
    return "ci" if self.is_lock_agreed() else "install"

  def worktree_link(self) -> str:
    """
    Name the installed modules by their project-relative path.

    Returns:
      The path of `node_modules` relative to the project root, in forward-slash form.
    """

    # Domain(install.reconciliation):
    # # Installed modules carried into isolated job worktrees
    # A job that runs in its own working copy finds there only what the repository tracks, and installed modules
    # are never tracked. They always sit at the root of the checkout and cannot be configured elsewhere, so they are
    # shared with every such copy by that one name.

    # the modules directory is a fixed name at the project root
    return self.modules_dir.relative_to(self.project_dir).as_posix()

  def compute_digest(self) -> str:
    """
    Fingerprint the inputs that decide what `node_modules` must carry.

    Returns:
      A hex digest that changes exactly when one of those inputs changes.

    Raises:
      OSError: The lockfile or a Node pin file exists and cannot be read.
    """

    # Domain(install.reconciliation):
    # # Installed-modules freshness inputs
    # The setup command treats installed modules as current until one of the inputs that decide their content
    # changes: the project's dependencies, its development dependencies, its engine requirements, its module type,
    # the lockfile, a pinned Node version file beside the project, and the list of checker tools required on top.
    # Any other edit to the project file — scripts, metadata, a tool's own settings — leaves the modules current,
    # so the setup command never reinstalls for a change that cannot alter what they hold. Whether the checks may
    # run is not decided by this record but by what is actually installed; the record explains the modules only
    # when no report of what is installed is at hand.

    # one fingerprint over every input together
    return self._hash(self._read_inputs())

  def read_changed_inputs(self) -> list[str] | None:
    """
    Name the requirement inputs that changed since `node_modules` was set up.

    Returns:
      The changed input keys in `INPUT_LABELS` order, empty when none changed; `None` when `node_modules` carries
      no readable record of its inputs.

    Raises:
      OSError: The lockfile or a Node pin file exists and cannot be read.
    """
    # guard: modules set up before the record existed, or ones whose record is unreadable, cannot tell
    try:
      recorded = json.loads(( self.modules_dir / self.INPUTS_NAME ).read_text(encoding = "utf-8"))
    except (OSError, ValueError):
      return None

    # guard: a record that is not an object holds no fingerprints to compare
    if not isinstance(recorded, dict):
      return None

    # every input whose fingerprint no longer matches the record
    current = self._read_inputs()
    return [ key for key in INPUT_LABELS if recorded.get(key) != self._hash(current[key]) ]

  def read_diagnosis(self, *, missing_tool: str | None = None, usability: Usability | None = None) -> list[str]:
    """
    Explain why the project's `node_modules` cannot be used as it stands, and what happens next.

    Args:
      missing_tool: The checker tool the installed modules lack, when the caller found one missing.
      usability: The report of the requirements the installed modules do not meet, when one could be made.

    Returns:
      The lines to show the operator: the one-line cause, then the Node line when the running Node does not fit,
      then every `Diagnosis.STOP` line. The cause is the missing tool, else the requirements the report found unmet,
      else the account of the setup record when no report was given or it found nothing wrong. A project without
      `package.json` or without `node_modules` gets only that line and the `Diagnosis.STOP` lines.

    Raises:
      OSError: The setup record has to explain the modules, and the lockfile or a Node pin file exists and cannot
        be read.
    """

    # Domain(install.reconciliation):
    # # Why installed modules cannot be used
    # Unusable modules are explained by one cause only, the most basic one that holds, because each later cause is
    # a consequence of an earlier one: a project that declares nothing has nothing to install, with no modules
    # directory nothing in it can be judged, and a missing checker tool says more than an unmet requirement does.
    # The order is: no project file, no modules at all, a checker tool absent, then the declared requirements the
    # modules do not meet, each named with what is installed in its place. Only when no report of the installed
    # modules is at hand, or the report found nothing wrong, does the record of their setup explain them instead:
    # no record at all, or a record that no longer matches the project, naming the changed requirements when the
    # record can tell and saying only that they changed when it cannot. A running Node that does not fit the
    # project's requirement is judged apart from these and added as a further line, or stands alone when it is the
    # only fault. Every explanation ends with the same instruction: the job stops, and the operator brings the
    # environment up to date and then continues or rebuilds the job.

    # a project that declares nothing has nothing else to judge
    if not self.package.is_file():
      return [ Diagnosis.NO_PACKAGE.format(project = self.project_dir), *Diagnosis.STOP ]

    # no modules directory leaves nothing else to judge either
    if not self.modules_dir.is_dir():
      return [ Diagnosis.MISSING.format(modules = self.modules_dir), *Diagnosis.STOP ]

    # the first cause that holds: a missing tool, then the setup record when no report was made, then the
    # requirements the report found unmet
    causes: list[str] = []
    if missing_tool:
      causes.append(Diagnosis.TOOL.format(modules = self.modules_dir, tool = missing_tool))
    elif usability is None:
      causes.append(self._read_stamp_cause())
    elif usability.unmet:
      causes.append(Diagnosis.REQUIREMENT.format(modules = self.modules_dir, unmet = "; ".join(usability.unmet)))

    # the Node verdict comes from the report
    if usability is not None and usability.interpreter_mismatch:
      causes.append(Diagnosis.INTERPRETER.format(project = self.project_dir))

    # a report that found nothing wrong leaves the setup record as the only explanation
    return [ *( causes or [ self._read_stamp_cause() ] ), *Diagnosis.STOP ]

  def is_fresh(self) -> bool:
    """
    Tell whether `node_modules` was set up against the project's current requirement inputs.

    Returns:
      `True` when the recorded fingerprint matches the current one; `False` when it differs, cannot be read, or
      `node_modules` carries none.

    Raises:
      OSError: The lockfile or a Node pin file exists and cannot be read.
    """
    # guard: modules never set up by this tool, or whose record cannot be read as text, carry no fingerprint to
    # compare and count as stale
    try:
      recorded = ( self.modules_dir / self.STAMP_NAME ).read_text(encoding = "utf-8")
    except (OSError, ValueError):
      return False
    return recorded.strip() == self.compute_digest()

  def write_stamp(self) -> None:
    """
    Record the current requirement fingerprint, and the fingerprint of each input, inside `node_modules`.

    Notes:
      - Replaces any fingerprint and per-input record `node_modules` already carries.
      - The per-input record lets a later mismatch name the inputs that changed.

    Raises:
      OSError: `node_modules` does not exist or cannot be written, or the lockfile or a Node pin file exists and
        cannot be read.
    """
    ( self.modules_dir / self.STAMP_NAME ).write_text(self.compute_digest() + "\n", encoding = "utf-8")

    # one fingerprint per input beside the stamp, so a later mismatch can name what changed
    inputs = { key: self._hash(value) for key, value in self._read_inputs().items() }
    ( self.modules_dir / self.INPUTS_NAME ).write_text(json.dumps(inputs, indent = 2, sort_keys = True) + "\n",
                                                      encoding = "utf-8")

  def _read_package(self) -> dict[str, JsonValue]:
    """
    Read the project's `package.json`.

    Returns:
      The parsed top-level object; empty when the project has no `package.json`.

    Raises:
      ValueError: The file is not valid JSON, or its top level is not an object.
      OSError: The file exists and cannot be read.
    """
    # guard: a project without the file declares nothing
    if not self.package.is_file():
      return {}
    data = json.loads(self.package.read_text(encoding = "utf-8"))

    # guard: a project file whose top level is not an object declares nothing readable
    if not isinstance(data, dict):
      raise ValueError("the top level is not an object")
    return data

  def _read_inputs(self) -> dict[str, JsonValue]:
    """
    Read the inputs that decide what `node_modules` must carry.

    Returns:
      Each input of `INPUT_LABELS` by its key.

    Raises:
      OSError: The lockfile or a Node pin file exists and cannot be read.
    """
    lock = self.project_dir / self.LOCK_NAME

    # the declarations of the project file, the lockfile by the fingerprint of its bytes, and the tool list
    inputs: dict[str, JsonValue] = {
      **{ field: self.data.get(field) or {} for field in ( *DEPENDENCY_FIELDS, ENGINES_FIELD ) },
      TYPE_FIELD: self.data.get(TYPE_FIELD),
      "package-lock": hashlib.sha256(lock.read_bytes()).hexdigest() if lock.is_file() else None,
      "tools": list(self.TOOLS),
    }

    # each file that pins a Node version, by its stripped text; bytes that are no UTF-8 stay in the text one for
    # one, so a pin file in any encoding is an input like any other
    for key, name in PIN_FILES.items():
      pin = self.project_dir / name
      inputs[key] = None
      if pin.is_file():
        inputs[key] = pin.read_text(encoding = "utf-8", errors = PIN_DECODE_ERRORS).strip()
    return inputs

  @staticmethod
  def _hash(value: JsonValue) -> str:
    """
    Fingerprint a JSON-serialisable value so that equal values always hash alike.

    Args:
      value: The value to fingerprint.

    Returns:
      The hex SHA-256 of the value's canonical JSON form.
    """
    return hashlib.sha256(json.dumps(value, sort_keys = True, separators = ( ",", ":" )).encode("utf-8")).hexdigest()

  def _read_stamp_cause(self) -> str:
    """
    Explain `node_modules` through the record of the requirements it was set up against.

    Returns:
      The one-line cause: no record, a record that no longer matches with the changed inputs named, or one that
      cannot tell which inputs changed.
    """
    # modules never set up by cfg-js carry no record
    if not ( self.modules_dir / self.STAMP_NAME ).is_file():
      return Diagnosis.NO_STAMP.format(modules = self.modules_dir)

    # a record without per-input fingerprints cannot name what changed; one with them names every changed input
    if ( changed := self.read_changed_inputs() ) is None:
      return Diagnosis.STAMP_UNKNOWN.format(modules = self.modules_dir)
    return Diagnosis.STAMP.format(modules = self.modules_dir,
                                  changed = ", ".join(INPUT_LABELS[key] for key in changed))


def _run_command(spec: ModulesSpec, options: argparse.Namespace) -> str | None:
  """
  Run one command of the modules-spec command line and give its answer.

  Args:
    spec: The project's module requirements.
    options: The parsed command line.

  Returns:
    The text the command prints on stdout, or `None` for `stamp`, which prints nothing.

  Raises:
    OSError: The lockfile or a Node pin file exists and cannot be read, or `stamp` cannot write `node_modules`.
  """
  # the commands that answer from the project file alone
  if options.command is Command.INSTALL_COMMAND:
    return spec.read_install_command() + "\n"
  if options.command is Command.SETTING:
    return spec.read_setting(options.key)
  if options.command is Command.WORKTREE_LINK:
    return f"worktree-link: {spec.worktree_link()}\n"

  # the commands that read the requirement inputs
  if options.command is Command.FRESH:
    return ( "fresh" if spec.is_fresh() else "stale" ) + "\n"
  if options.command is Command.DIAGNOSE:
    usability = Usability.from_json(options.usability) if options.usability is not None else None
    return "\n".join(spec.read_diagnosis(missing_tool = options.missing_tool, usability = usability)) + "\n"

  # the remaining command records the setup and answers nothing
  spec.write_stamp()
  return None


def main() -> int:
  """
  Run the modules-spec command line against a project.

  Guarantees:
    - `worktree-link` prints exactly one line on stdout, whose prefix the install skill parses to decide whether to
      call the core `worktree-links-add` verb.
    - The line has one of exactly two prefixes. `worktree-link: <rel>`, `<rel>` being the project-relative path of
      `node_modules`, comes with exit code 0.
    - When `package.json` cannot be read or does not parse, `worktree-link` prints `worktree-link-failed: ...` on
      stdout, never on stderr, and exits with 1.

  Notes:
    - `install-command` prints `ci` or `install`, `setting` prints the JSON text of the plugin setting `--key`
      names or nothing when it is unset, `fresh` prints `fresh` or `stale`, `stamp` prints nothing, and `diagnose`
      prints the lines explaining why `node_modules` cannot be used and what happens next.
    - `setting` requires `--key`; without it the command line is rejected as a usage error.
    - `diagnose` accepts `--missing-tool` naming a checker tool the modules lack and `--usability` carrying, as the
      JSON that `Usability.to_json` writes, the report of what the modules do not meet; a report that does not read
      as one is ignored, as if none had been given.
    - When `package.json` cannot be read or does not parse, the commands other than `worktree-link` print their
      message on stderr and exit 1; so does `stamp` when `node_modules` cannot be written.
    - When the lockfile or a Node pin file exists and cannot be read, `fresh`, `stamp` and `diagnose` print one
      line on stderr naming the file and exit 1, with nothing on stdout.

  Returns:
    0 on success, 1 when the project's `package.json`, its lockfile or a Node pin file cannot be read, or the stamp
    cannot be written.
  """

  # Contract:
  # The `worktree-link` command prints exactly one line on stdout, and the install skill parses its prefix to decide
  # whether to call the core `worktree-links-add` verb. The line has one of exactly two prefixes:
  # `worktree-link: <rel>` (`<rel>` the project-relative path of `node_modules`) with exit code 0, or, when
  # `package.json` cannot be read or does not parse, `worktree-link-failed: ...`, printed on stdout and never on
  # stderr, with exit code 1. No other answer exists: the modules always sit inside the project root. These two
  # prefixes MUST NOT be renamed and the failure line MUST NEVER move to stderr.

  # the command line: one command and the project root
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(description = "Read a project's module requirements from package.json.")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("command", type = Command, choices = tuple(Command))
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("project_dir", type = Path)

  # the setting to read, and what the caller already found about the modules, for the diagnosis
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--key", default = None, help = "setting: the key inside package.json's lazy-js object")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--missing-tool", default = None, help = "diagnose: the checker tool node_modules lacks")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--usability", default = None,
                      help = "diagnose: the report of the requirements node_modules does not meet, as JSON")
  options = parser.parse_args()

  # guard: a setting cannot be read without its name
  if options.command is Command.SETTING and not options.key:
    parser.error("setting needs --key")

  # guard: an unreadable package.json must stop the run, never read as one without requirements
  try:
    spec = ModulesSpec(project_dir = options.project_dir.resolve())
  except (OSError, ValueError) as error:
    problem = "cannot be read" if isinstance(error, OSError) else "is not valid JSON"

    # the worktree-link answer is read from stdout, so its failure line goes there
    if options.command is Command.WORKTREE_LINK:
      print(f"worktree-link-failed: package.json {problem}: {error}")
    else:
      print(f"[lazy-js] {options.project_dir / PACKAGE_NAME} {problem}: {error}", file = sys.stderr)
    return 1

  # guard: a lockfile or a Node pin file that cannot be read leaves the requirement inputs unknown, and a stamp
  # that cannot be written must stop the run, never pass as a recorded setup
  try:
    answer = _run_command(spec, options)
  except OSError as error:
    if options.command is Command.STAMP:
      print(f"[lazy-js] cannot record the setup of {spec.modules_dir}: {error}", file = sys.stderr)
    else:
      print(f"[lazy-js] cannot read the requirement inputs of {spec.project_dir}: {error}", file = sys.stderr)
    return 1

  # the answer goes out only once it is whole, so a failed command prints nothing on stdout
  if answer is not None:
    print(answer, end = "")
  return 0


if __name__ == "__main__":
  sys.exit(main())
