"""
Audit check implementations for /lazy-python.audit.

CLI: `python3 audit_checks.py check<N> <consumer_repo_dir>` runs the named check;
emits a JSON `{"severity": "PASS"|"INFO"|"WARN"|"FAIL", "message": "..."}` line to stdout
and returns 0 (the skill aggregates severities; a non-zero return would mean the
check itself crashed, not a finding). Every finding that asks for an action ends with its repair route; an INFO
that reports a state needing no action carries none.
"""
from __future__ import annotations

from typing import Protocol, TypeAlias

import enum
import fnmatch
import functools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from venv_spec import VenvSpec  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import overlay_adopt  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import install_phases  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import bytecode_pth  # noqa: E402  # pylint: disable=import-error,wrong-import-position

# One value of a JSON settings file.
JsonValue: TypeAlias = dict | list | str | float | bool | None
# One audit finding: its severity word and its one-line message.
Finding: TypeAlias = dict[str, str]


# Allow override via env (Claude Code sets CLAUDE_PLUGIN_ROOT; consumer install → cache path, not dev source).
# Default fallback resolves to .../plugins/claude/lazycortex-python, the parent of this bin/.
# Single assignment so PLUGIN_ROOT reads as the module constant it is.
_env_root = os.environ.get("CLAUDE_PLUGIN_ROOT")
PLUGIN_ROOT = Path(_env_root).resolve() if _env_root else _BIN.parent

# The keys of a finding
SEVERITY_KEY = "severity"
MESSAGE_KEY = "message"

# The repair routes a finding names
ROUTE_INSTALL = "run /lazy-python.install"
ROUTE_PLUGIN = "update or reinstall the lazycortex-python plugin"
ROUTE_BY_HAND = "fix the file by hand"
ROUTE_MARKER = ("fix the marker in the overlay by hand: name one heading of the canon, with its enclosing headings "
                "as `A > B` when the canon repeats it")
ROUTE_UNREAD = f"{ROUTE_BY_HAND} when it is the project's, else {ROUTE_PLUGIN}"
ROUTE_CFG = "run cfg-py"

# The consumer settings files: the tracked one and its local overlay, and the section naming the experts
SETTINGS_REL = ".claude/lazy.settings.json"
SETTINGS_LOCAL_REL = ".claude/lazy.settings.local.json"
EXPERTS_SECTION = "experts"

# The consumer's ignore file, its project file and the table of that file holding the checker sections
GITIGNORE_NAME = ".gitignore"
PYPROJECT_NAME = "pyproject.toml"
TOOL_TABLE = "tool"
# The consumer's pinned Python version file, one of the inputs a venv's freshness is judged against
PYTHON_VERSION_NAME = ".python-version"

# The encoding every consumer and plugin text file is read in
ENCODING = "utf-8"
# How undecodable bytes of a consumer file are read: replaced, so one bad byte never hides what the file declares
DECODE_ERRORS = "replace"

# Seconds a started core verb may run before the check reads it as failed to answer
SUBPROCESS_TIMEOUT = 30

# This plugin and the core plugin whose verbs a check asks, by the names the plugin registry knows them under
PLUGIN_NAME = "lazycortex-python"
CORE_PLUGIN = "lazycortex-core"
# The core command line inside the core plugin root
CORE_CLI_REL = Path("bin") / "lazycortex-core"


# ----------------------------------------------------------------------------------------
class Severity(enum.StrEnum):
  """
  The severity words of an audit finding.

  Attributes:
    PASS: The check ran and found nothing wrong.
    INFO: An observation that calls for no action.
    WARN: A divergence: something drifted, is stale, or is advisory.
    FAIL: A violation: a structural defect or an unresolvable reference.
  """

  PASS = "PASS"
  INFO = "INFO"
  WARN = "WARN"
  FAIL = "FAIL"


def make_finding(severity: Severity, message: str) -> Finding:
  """
  Build one audit finding.

  Args:
    severity: The finding's severity word.
    message: What the check found, ending with the repair route unless the check passed.

  Returns:
    The finding as the command line prints it.
  """
  return { SEVERITY_KEY: str(severity), MESSAGE_KEY: message }


# ----------------------------------------------------------------------------------------
class UnreadableFileError(Exception):
  """
  Error for a file of the consumer a check cannot read.

  Its message names the file and the cause, ready to stand as the first half of a finding.

  Attributes:
    path: The file that could not be read.
  """

  def __init__(self, path: Path, cause: Exception | str) -> None:
    """
    Name the file and why it cannot be read.

    Args:
      path: The file that could not be read.
      cause: The error the read raised, or a phrase saying what is wrong with the content.
    """
    # the base keeps the message a finding quotes
    super().__init__(f"{path} cannot be read: {cause}")

    # the file itself, for a caller that routes by it
    self.path: Path = path


# ----------------------------------------------------------------------------------------
class CoreVerbError(Exception):
  """
  Error for a core-plugin verb a check asked and got no usable answer from.

  Its message carries the reason the verb, or the lookup of the core plugin, gave.
  """


def ask_core_verb(consumer_dir: Path, *verb: str) -> dict:
  """
  Ask a core-plugin verb about the consumer repository.

  Args:
    consumer_dir: Absolute path to the consumer repository root.
    verb: The verb's name and its options, without the repository.

  Returns:
    The verb's answer.

  Raises:
    CoreVerbError: The core plugin cannot be located, its verb cannot be started, does not answer in time or
      refuses, or its answer is not a JSON object.
  """
  # guard: without the core plugin nobody can answer
  try:
    core, _stage = python_locator.plugin_root(CORE_PLUGIN, consumer_dir, sibling_base = PLUGIN_ROOT.parent)
    argv = [ sys.executable, str(core / CORE_CLI_REL), *verb, "--cwd", str(consumer_dir) ]
    done = subprocess.run(argv, capture_output = True, text = True, check = False, encoding = ENCODING,
                          timeout = SUBPROCESS_TIMEOUT)
  except (python_locator.PluginNotFoundError, OSError, subprocess.TimeoutExpired) as error:
    raise CoreVerbError(str(error)) from error

  # guard: a verb that refused says why on its stderr; a core without the verb prints its whole usage after that
  if done.returncode != 0:
    raise CoreVerbError(done.stderr.partition("\nusage:")[0].strip() or f"{verb[0]} exited {done.returncode}")

  # the answer is one JSON object
  try:
    answer = json.loads(done.stdout)
  except ValueError as error:
    raise CoreVerbError(f"{verb[0]} printed no JSON answer ({error})") from error

  # guard: an answer of another shape says nothing
  if not isinstance(answer, dict):
    raise CoreVerbError(f"{verb[0]} printed no JSON object")
  return answer


def read_consumer_text(path: Path) -> str:
  """
  Read a text file of the consumer.

  Args:
    path: File to read.

  Returns:
    The file's text.

  Raises:
    UnreadableFileError: The file cannot be opened or is not UTF-8 text.
  """
  try:
    return path.read_text(encoding = ENCODING)
  except (OSError, UnicodeDecodeError) as error:
    raise UnreadableFileError(path, error) from error


def read_consumer_json(path: Path) -> dict:
  """
  Read a JSON file of the consumer whose top level is an object.

  An empty file reads as an empty object.

  Args:
    path: File to read.

  Returns:
    The parsed object.

  Raises:
    UnreadableFileError: The file cannot be opened, is not UTF-8 text, is not valid JSON, or its top level is not
      an object.
  """
  # the content as JSON; a file a tool left empty declares nothing
  try:
    data = json.loads(read_consumer_text(path) or "{}")
  except ValueError as error:
    raise UnreadableFileError(path, f"not valid JSON ({error})") from error

  # guard: a document that is not an object carries no keys to look up
  if not isinstance(data, dict):
    raise UnreadableFileError(path, "the top level is not an object")
  return data


def read_consumer_toml(path: Path) -> dict:
  """
  Read a TOML file of the consumer.

  Args:
    path: File to read.

  Returns:
    The parsed document.

  Raises:
    UnreadableFileError: The file cannot be opened, is not UTF-8 text, or is not valid TOML.
  """
  try:
    return tomllib.loads(read_consumer_text(path))
  except tomllib.TOMLDecodeError as error:
    raise UnreadableFileError(path, f"not valid TOML ({error})") from error


def merge_overlay(base: JsonValue, overlay: JsonValue) -> JsonValue:
  """
  Merge a local-overlay value onto a tracked one, as the runtime merges the two settings layers.

  Objects merge key by key, lists keep the tracked entries and append the overlay's new ones, and any other overlay
  value replaces the tracked one.

  Args:
    base: The tracked value.
    overlay: The local-overlay value laid on top of it.

  Returns:
    The merged value.
  """

  # Domain(settings.versioning):
  # # Overlay onto tracked settings by value type
  # Effective settings come from two layers: the committed, shared file and a personal overlay kept beside
  # it. The overlay is laid on the shared file by the type of each value, so it only has to state what it
  # changes. Objects combine key by key, recursively, and a key present in only one layer is kept as it is.
  # A list keeps every shared entry in its original order and appends only the overlay entries not already
  # there. Any other overlay value, a scalar or a value of a different type from the shared one, replaces
  # the shared value.

  # objects merge key by key, each shared key merged in turn
  if isinstance(base, dict) and isinstance(overlay, dict):
    merged = { **base }
    for key, value in overlay.items():
      merged[key] = merge_overlay(merged[key], value) if key in merged else value
    return merged

  # lists append the overlay's new entries, anything else is replaced
  if isinstance(base, list) and isinstance(overlay, list):
    return base + [ item for item in overlay if item not in base ]
  return overlay


def read_settings(consumer_dir: Path, *, local_only: bool = False) -> dict:
  """
  Read the consumer's tracked settings file with its local overlay merged on top, or the local overlay alone.

  Args:
    consumer_dir: Absolute path to the consumer repository root.
    local_only: Read only the local overlay, for the keys the runtime takes from it alone.

  Returns:
    The effective settings; an empty mapping when neither file exists.

  Raises:
    UnreadableFileError: A layer exists and cannot be opened, is not UTF-8 text, or is not valid JSON.
  """
  merged: JsonValue = {}
  for rel in ( SETTINGS_LOCAL_REL, ) if local_only else ( SETTINGS_REL, SETTINGS_LOCAL_REL ):
    path = consumer_dir / rel

    # guard: an absent layer declares nothing
    if not path.is_file():
      continue

    # the layer's content; an empty file reads as an empty object
    try:
      data = json.loads(read_consumer_text(path) or "{}")
    except ValueError as error:
      raise UnreadableFileError(path, f"not valid JSON ({error})") from error

    # a layer that is a JSON object merges onto what the layers before it gave; any other shape declares nothing
    if isinstance(data, dict):
      merged = merge_overlay(merged, data)
  return merged if isinstance(merged, dict) else {}


def load_venv_spec(consumer_dir: Path) -> VenvSpec:
  """
  Read the consumer's venv requirements from its `pyproject.toml`.

  Args:
    consumer_dir: Absolute path to the consumer repository root.

  Returns:
    The venv requirements of the project; those of a project that declares none when the file is absent.

  Raises:
    UnreadableFileError: The `pyproject.toml` exists and cannot be opened, is not UTF-8 text, or is not valid TOML.
  """
  try:
    return VenvSpec(project_dir = consumer_dir)
  except (OSError, ValueError) as error:
    raise UnreadableFileError(consumer_dir / PYPROJECT_NAME, error) from error


def answer_unreadable[CheckType](run: Callable[[CheckType], Finding]) -> Callable[[CheckType], Finding]:
  """
  Make a check answer with a finding when a file of the consumer cannot be read.

  Args:
    run: The `run` method of a check.

  Returns:
    The method, answering a WARN that names the file and the cause instead of raising for an unreadable file.
  """

  # Contract:
  # A check NEVER dies on a file the consumer owns: an unreadable or undecodable file is answered with a finding
  # that names the file and the cause, so the audit always prints its one JSON line and exits 0.

  @functools.wraps(run)
  def answer(check: CheckType) -> Finding:
    # the check's own answer, unless a consumer file stops it
    try:
      return run(check)
    except UnreadableFileError as error:
      return make_finding(Severity.WARN, f"{error} — {ROUTE_BY_HAND}")
    except OSError as error:
      return make_finding(Severity.WARN, f"a file of the project cannot be read: {error} — {ROUTE_BY_HAND}")

  # the guarded method stands in for the original
  return answer


# ----------------------------------------------------------------------------------------
class _AuditCheck(Protocol):
  """
  Protocol for a single lazy-python audit check.

  Each implementation receives a consumer repo directory at construction time and produces a
  finding dict on `run`.
  """

  # waiver: Protocol type-stubs (`...` body) need no docstring; adding one re-trips pcf D1.
  # pylint: disable=missing-function-docstring  # Protocol type-stubs carry no docstrings

  def __init__(self, *, consumer_dir: Path) -> None: ...

  def run(self) -> Finding: ...


# ----------------------------------------------------------------------------------------
class Check1RulesMirror:
  """
  Verify consumer `.claude/rules/` lazy-python rule mirrors are present and byte-identical to plugin canon.

  Attributes:
    RULES: File names of the rules the plugin ships and the consumer mirrors.
    consumer_dir: Absolute path to the consumer repository root.
  """

  RULES = (
    "lazy-python.style.md", "lazy-python.docstrings.md", "lazy-python.tests.md", "lazy-python.failing-tests.md",
  )

  def __init__(self, *, consumer_dir: Path) -> None:
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Compare each consumer rule mirror against the plugin canon and aggregate severity.

    Returns:
      Finding with severity PASS, WARN, or FAIL: FAIL when a mirror drifted from canon, WARN when one is missing
      or a file cannot be read.
    """
    # sort every rule into absent, drifted, or matching its canon
    missing: list[str] = []
    drifted: list[str] = []
    for name in self.RULES:
      target = self.consumer_dir / ".claude/rules" / name
      source = PLUGIN_ROOT / "rules" / name
      if not target.exists():
        missing.append(name)
        continue
      if target.read_bytes() != source.read_bytes():
        drifted.append(name)

    # drift outranks absence; a clean pass means every mirror matches
    if drifted:
      return make_finding(Severity.FAIL, f"rules drifted from canon: {drifted} — {ROUTE_INSTALL}")
    if missing:
      return make_finding(Severity.WARN, f"rules missing from consumer: {missing} — {ROUTE_INSTALL}")
    return make_finding(Severity.PASS, "all rule mirrors match canon")


# ----------------------------------------------------------------------------------------
class Check2ReferencesResolve:
  """
  Verify every `${CLAUDE_PLUGIN_ROOT}/references/lazy-python.*.md` path cited from consumer rules
  resolves to a file in the plugin.

  Attributes:
    PATTERN: Pattern matching one cited reference path, capturing the file name.
    consumer_dir: Absolute path to the consumer repository root.
  """

  PATTERN = re.compile(r'\$\{CLAUDE_PLUGIN_ROOT\}/references/(lazy-python\.[a-z-]+\.md)')

  def __init__(self, *, consumer_dir: Path) -> None:
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Scan consumer rules for reference pointers and verify each resolves to a plugin reference file.

    Returns:
      Finding with severity PASS, WARN, or FAIL: FAIL when a cited path does not resolve, WARN when the rules
      directory is absent, cites nothing, or holds a file that cannot be read.
    """
    rules_dir = self.consumer_dir / ".claude/rules"

    # guard: without a rules directory there is nothing to list or scan
    if not rules_dir.exists():
      return make_finding(Severity.WARN, f"consumer .claude/rules/ does not exist — {ROUTE_INSTALL}")

    # collect every reference path the mirrored rules cite
    cited: set[str] = set()
    for entry in sorted(os.listdir(rules_dir)):
      # guard: only the plugin's own mirrored rules cite reference paths
      if not fnmatch.fnmatch(entry, "lazy-python.*.md"):
        continue
      cited.update(self.PATTERN.findall(read_consumer_text(rules_dir / entry)))

    # an unresolved citation fails; citing nothing at all only warns
    missing = sorted(ref for ref in cited if not (PLUGIN_ROOT / "references" / ref).exists())
    if missing:
      return make_finding(Severity.FAIL, f"unresolved reference paths: {missing} — {ROUTE_PLUGIN}, then "
                                         f"{ROUTE_INSTALL}")
    if not cited:
      return make_finding(Severity.WARN, f"no reference pointers found in consumer rules — {ROUTE_INSTALL}")
    return make_finding(Severity.PASS, f"all {len(cited)} reference pointers resolve")


# ----------------------------------------------------------------------------------------
class Check3ArtifactsPresent:
  """
  Verify the plugin tree has the expected artifact set.

  Attributes:
    REQUIRED: Plugin-relative path and label of each artifact the plugin is specified to ship.
    consumer_dir: Absolute path to the consumer repository root; kept for the common check shape, never read.
  """

  REQUIRED: tuple = (
    (".claude-plugin/plugin.json", "manifest"),
    (".claude-plugin/overview.md", "overview"),
    ("rules/lazy-python.style.md", "style rule"),
    ("rules/lazy-python.docstrings.md", "docstrings rule"),
    ("rules/lazy-python.tests.md", "tests rule"),
    ("rules/lazy-python.failing-tests.md", "failing-tests rule"),
    ("references/lazy-python.coding-guidelines.md", "coding canon"),
    ("references/lazy-python.documenting-guidelines.md", "documenting canon"),
    ("references/lazy-python.comment-guidelines.md", "comment canon"),
    ("references/lazy-python.testing-guidelines.md", "testing canon"),
    ("references/lazy-python.checking-guidelines.md", "checking canon"),
    ("references/lazy-python.guidelines-index.md", "index"),
    ("bin/chk", "chk aggregator"),
    ("bin/tst", "tst aggregator"),
    ("bin/prf", "prf profiling runner"),
    ("bin/_cpu_yield.py", "background priority lowering"),
    ("bin/cfg", "cfg venv configurator"),
    ("bin/_ensure_venv.sh", "venv resolver"),
    ("bin/_cfg_venv.sh", "shared venv configure logic"),
    ("bin/venv_spec.py", "venv requirement reader"),
    ("bin/pcf.py", "pcf checker"),
    ("bin/toi.py", "toi checker"),
    ("bin/pch.py", "pch checker"),
    ("bin/mypy_protected_access.py", "protected-access mypy plugin"),
    ("bin/python_locator.py", "plugin locator"),
    ("bin/lazycortex-python", "plugin CLI"),
    ("bin/overlay_adopt.py", "legacy overlay adoption"),
    ("bin/python_config_get.py", "config-get verb"),
    ("hooks/lazy-python.check-style.sh", "PostToolUse hook"),
    ("hooks/hooks.json", "PostToolUse hook manifest"),
    ("skills/lazy-python.check-style/SKILL.md", "check-style skill"),
    ("agents/lazy-python.docstring-writer.md", "docstring-writer agent"),
    ("agents/lazy-python.test-writer.md", "test-writer agent"),
    ("agents/lazy-python.code-reviewer.md", "code-reviewer agent"),
    ("agents/lazy-python.bug-hunter.md", "bug-hunter agent"),
    ("agents/lazy-python.contract-writer.md", "contract-writer agent"),
    ("agents/lazy-python.domain-writer.md", "domain-writer agent"),
    ("templates/pyproject-defaults.toml", "pyproject template"),
    ("templates/cfg-wrapper.sh", "cfg-py wrapper template"),
    ("templates/chk-wrapper.sh", "chk-py wrapper template"),
    ("templates/tst-wrapper.sh", "tst-py wrapper template"),
    ("templates/prf-wrapper.sh", "prf-py wrapper template"),
    ("templates/python/python-template.py", "python file template"),
    ("templates/python/init-template.py", "__init__.py file template"),
    ("templates/python/scaffold.entries.json", "scaffold manifest"),
    ("templates/mypy-protected-access-shim.py", "protected-access shim template"),
  )

  def __init__(self, *, consumer_dir: Path) -> None:
    # consumer_dir is the audit context but check3 only looks at PLUGIN_ROOT
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Verify every required artifact exists in the plugin tree.

    Returns:
      Finding with severity PASS or FAIL: FAIL when an artifact is missing.
    """
    missing = [ rel for rel, _label in self.REQUIRED if not (PLUGIN_ROOT / rel).exists() ]
    if missing:
      return make_finding(Severity.FAIL, f"missing artifacts: {missing} — {ROUTE_PLUGIN}")
    return make_finding(Severity.PASS, f"all {len(self.REQUIRED)} artifacts present")


# ----------------------------------------------------------------------------------------
class Check4Wrappers:
  """
  Verify consumer `cli/cfg-py`, `cli/chk-py`, `cli/tst-py` and `cli/prf-py` are deployed, open with a shebang, and
  have substituted bin paths, and that the plugin locator they run is deployed beside them and current.

  Attributes:
    WRAPPERS: Names of the wrappers install deploys under `cli/`.
    PLACEHOLDER: Pattern matching a bin-path placeholder install left unsubstituted.
    LOCATOR_REL: Repo-relative path where install deploys the plugin locator.
    LOCATOR_SOURCE_REL: Plugin-relative path of the shipped locator the deployed copy must equal byte for byte.
    consumer_dir: Absolute path to the consumer repository root.
  """

  WRAPPERS: tuple = ("cfg-py", "chk-py", "tst-py", "prf-py")
  PLACEHOLDER = re.compile(r'\{\{[A-Z_]+_BIN_PATH\}\}')
  # Where install deploys the plugin locator in the consumer, in `cortex/` beside the wrappers that run it
  LOCATOR_REL = "cli/cortex/lazy_python_locator.py"
  # The shipped locator the deployed copy must equal byte for byte
  LOCATOR_SOURCE_REL = "bin/python_locator.py"

  def __init__(self, *, consumer_dir: Path) -> None:
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Check every wrapper for presence, a leading shebang, and placeholder substitution, and the locator for presence
    and currency.

    Returns:
      Finding with severity PASS, WARN, or FAIL: FAIL when a wrapper keeps an unsubstituted placeholder, WARN when
      a wrapper or the locator is missing or stale or a file cannot be read.
    """
    # probe each wrapper: absent or shebang-less counts as missing, a leftover placeholder as broken
    bin_dir = self.consumer_dir / "cli"
    missing: list[str] = []
    broken: list[str] = []
    for name in self.WRAPPERS:
      wrapper = bin_dir / name
      if not wrapper.exists():
        missing.append(name)
        continue
      text = wrapper.read_text(encoding = ENCODING, errors = DECODE_ERRORS)
      if not text.startswith("#!"):
        missing.append(f"{name} (no shebang)")
        continue
      if self.PLACEHOLDER.search(text):
        broken.append(name)

    # a broken wrapper outranks a missing one
    if broken:
      return make_finding(Severity.FAIL, f"wrappers contain unsubstituted placeholders: {broken} — {ROUTE_INSTALL}")
    if missing:
      return make_finding(Severity.WARN, f"wrappers missing or no shebang: {missing} — {ROUTE_INSTALL}")

    # the locator every wrapper and the shim run, deployed in `cortex/` beside the wrappers
    locator = self.consumer_dir / self.LOCATOR_REL

    # a missing locator leaves the wrappers and the shim unable to locate the plugin
    if not locator.is_file():
      return make_finding(Severity.WARN, f"{self.LOCATOR_REL} is missing — {ROUTE_INSTALL}")

    # the locator is deployed verbatim, so any byte difference from the shipped copy is drift
    source = PLUGIN_ROOT / self.LOCATOR_SOURCE_REL
    if not source.is_file() or locator.read_bytes() != source.read_bytes():
      return make_finding(Severity.WARN, f"{self.LOCATOR_REL} is stale against the plugin's locator — "
                                         f"{ROUTE_INSTALL}")

    # every wrapper and the locator in place
    return make_finding(Severity.PASS, f"all wrappers deployed, shebang-led, and substituted; {self.LOCATOR_REL} "
                                       f"current")


# ----------------------------------------------------------------------------------------
class Check5Pyproject:
  """
  Verify consumer `pyproject.toml` contains the six always-on install-bootstrapped checker sections.

  Attributes:
    REQUIRED: Dotted names of the checker sections the file must carry.
    consumer_dir: Absolute path to the consumer repository root.
  """

  # The `pch` section is added by install only when PyCharm is present on the machine, so it is NOT a required
  # section.
  REQUIRED: tuple = ("tool.pcf", "tool.toi", "tool.pytest", "tool.mypy", "tool.pylint", "tool.ruff")

  def __init__(self, *, consumer_dir: Path) -> None:
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Parse `pyproject.toml` and check for each required `[tool.<name>]` section.

    Returns:
      Finding with severity PASS, WARN, or FAIL: FAIL when the file is missing or unreadable, `tool` is not a
      table, or three or more sections are missing; WARN when fewer are missing.
    """
    pyproject = self.consumer_dir / PYPROJECT_NAME

    # guard: no pyproject.toml at all, so no checker stack can be configured
    if not pyproject.exists():
      return make_finding(Severity.FAIL, f"{PYPROJECT_NAME} not found in consumer root — {ROUTE_INSTALL}")

    # guard: an unparseable pyproject.toml has no sections to look up
    try:
      data = read_consumer_toml(pyproject)
    except UnreadableFileError as error:
      return make_finding(Severity.FAIL, f"{error} — {ROUTE_BY_HAND}, then {ROUTE_INSTALL}")

    # guard: a `tool` that is not a table holds no sections, and the install cannot merge into it
    tool_table = data.get(TOOL_TABLE, {})
    if not isinstance(tool_table, dict):
      return make_finding(Severity.FAIL, f"`{TOOL_TABLE}` in {PYPROJECT_NAME} is not a table — {ROUTE_BY_HAND}, "
                                         f"then {ROUTE_INSTALL}")

    # collect the required sections the tool table lacks
    missing: list[str] = []
    for section in self.REQUIRED:
      # section names are dotted; first segment is always "tool", remainder selects the subtable
      _tool, _, sub = section.partition(".")
      if sub not in tool_table:
        missing.append(section)
    if len(missing) >= 3:
      return make_finding(Severity.FAIL, f"{len(missing)} of 6 checker sections missing: {missing} — "
                                         f"{ROUTE_INSTALL}")
    if missing:
      return make_finding(Severity.WARN, f"checker sections missing: {missing} — {ROUTE_INSTALL}")
    return make_finding(Severity.PASS, "all 6 checker sections present")


# ----------------------------------------------------------------------------------------
class Check6InspectSh:
  """
  Verify the PyCharm `inspect.sh` launcher the inspection run uses is on this host (runtime probe).

  Attributes:
    MSG_ABSENT: Message of the finding when no launcher is found.
    consumer_dir: Absolute path to the consumer repository root; kept for the common check shape, never read.
  """

  # Message of the finding when no launcher is found: what is wrong, then the repair route after the last dash
  MSG_ABSENT = ("no PyCharm inspect.sh found, so chk-py pch will not run while the rest of the stack is "
                "unaffected — install PyCharm, or set PYCHARM_HOME")

  def __init__(self, *, consumer_dir: Path) -> None:
    # consumer_dir is unused — this is a host-level probe, not a consumer-tree check
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Probe for the PyCharm launcher the inspection phase runs; absence degrades that phase only.

    Returns:
      Finding with severity PASS or WARN.
    """
    # the same finder the inspection run and the install probe ask
    if (inspect_sh := pch.find_inspect_sh()) is not None:
      return make_finding(Severity.PASS, f"inspect.sh found at {inspect_sh}")
    return make_finding(Severity.WARN, self.MSG_ABSENT)


# ----------------------------------------------------------------------------------------
class Check7Overlay:
  """
  Verify each overlay-scaffolding guideline file exists and carries the canonical header.

  Attributes:
    TOPICS: The guideline topics a project may add to.
    HEADER_PATTERN: The first line an overlay file opens with, with its topic.
    consumer_dir: Absolute path to the consumer repository root.
  """

  TOPICS: tuple = ("coding", "documenting", "testing", "checking")
  HEADER_PATTERN = "# Project additions to {topic}"

  def __init__(self, *, consumer_dir: Path) -> None:
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Check each overlay file exists and its first non-empty line matches the canonical header pattern.

    Returns:
      Finding with severity PASS, WARN, or FAIL: FAIL when three or more overlays are missing or carry a wrong
      header, WARN when fewer do or an overlay cannot be read.
    """
    # mark each topic whose overlay is absent or opens with the wrong header
    overlay_dir = self.consumer_dir / "docs/guidelines/python"
    bad: list[str] = []
    for topic in self.TOPICS:
      overlay_file = overlay_dir / f"{topic}_guidelines.md"
      if not overlay_file.exists():
        bad.append(f"{topic} (missing)")
        continue

      # the header is the first non-empty line
      first_line = ""
      for line in read_consumer_text(overlay_file).splitlines():
        if line.strip():
          first_line = line
          break
      expected = self.HEADER_PATTERN.format(topic = topic)
      if not first_line.startswith(expected):
        bad.append(f"{topic} (wrong header)")

    # three or more bad overlays fail, fewer warn
    if len(bad) >= 3:
      return make_finding(Severity.FAIL, f"{len(bad)} of 4 overlays missing or wrong header: {bad} — "
                                         f"{ROUTE_INSTALL}")
    if bad:
      return make_finding(Severity.WARN, f"overlay scaffolding issues: {bad} — {ROUTE_INSTALL}")
    return make_finding(Severity.PASS, "all 4 overlay files have correct headers")


# ----------------------------------------------------------------------------------------
class Check8Scaffold:
  """
  Audit check of the scaffold registry entry for the consumer-local `python-template.py` copy.

  Reports whether the scaffold registry of the consumer repository lists the consumer-local copy of the python
  template. The registry belongs to the core plugin, which answers for the repository; a template counts under
  any key of the registry.

  Responsibilities:
    - Start the core plugin's command line to obtain the registry.

  Attributes:
    REGISTRY_REL: Repo-relative path of the scaffold registry file, as the core plugin names it.
    MARKER: File name of the template whose registry entry is looked for.
    CONSUMER_LOCAL_PATH: Repo-relative path the registry entry must name.
    VERB_ARGV: Command-line arguments that print the registry of a repository.
    STATUS_KEY: Key of the outcome word in the verb's answer.
    REGISTRY_KEY: Key of the registry in the verb's answer.
    REASON_KEY: Key of the reason in the answer of a verb that could not read the registry file.
    STATUS_ERROR: Outcome word of a registry file the verb could not read.
    consumer_dir: Absolute path to the consumer repository root.
  """

  REGISTRY_REL = ".claude/scaffold.registry.json"
  MARKER = "python-template.py"
  CONSUMER_LOCAL_PATH = ".claude/templates/python/python-template.py"
  VERB_ARGV = ( "scaffold", "list", "--scope", "project", "--cwd" )
  STATUS_KEY, REGISTRY_KEY, REASON_KEY, STATUS_ERROR = "status", "registry", "message", "error"

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """
    self.consumer_dir: Path = consumer_dir

  def _list_registry(self) -> dict:
    """
    Ask the core plugin for the scaffold registry of the repository.

    Notes:
      - Starts the core plugin's command line as a subprocess.

    Returns:
      The core plugin's answer as a JSON object, which reports instead of a registry when the registry file cannot
      be read.

    Raises:
      CoreVerbError: The core plugin cannot be located, its verb cannot be started or does not answer in time, or its
        answer is not a JSON object.
    """
    # guard: without the core plugin nobody reads the registry
    try:
      core, _stage = python_locator.plugin_root(CORE_PLUGIN, self.consumer_dir,
                                                sibling_base = PLUGIN_ROOT.parent)
      argv = [ sys.executable, str(core / CORE_CLI_REL), *self.VERB_ARGV, str(self.consumer_dir) ]
      done = subprocess.run(argv, capture_output = True, text = True, check = False, encoding = ENCODING,
                            timeout = SUBPROCESS_TIMEOUT)
    except (python_locator.PluginNotFoundError, OSError, subprocess.TimeoutExpired) as error:
      raise CoreVerbError(str(error)) from error

    # the answer is one JSON object, printed whether the verb could read the registry file or not
    try:
      answer = json.loads(done.stdout)
    except ValueError as error:
      raise CoreVerbError(done.stderr.strip() or f"scaffold list printed no JSON answer ({error})") from error

    # guard: an answer of another shape holds no registry
    if not isinstance(answer, dict):
      raise CoreVerbError("scaffold list printed no JSON object")
    return answer

  @answer_unreadable
  def run(self) -> Finding:
    """
    Check that the scaffold registry lists the consumer-local python template.

    Notes:
      - Starts the core plugin's command line as a subprocess.

    Returns:
      Finding with severity PASS or WARN. WARN when the core plugin cannot answer, the registry file cannot be read
      as a registry, no key of the registry lists a `python-template.py` entry, or the listed entry is not the
      consumer-local path.
    """
    # guard: a core verb that cannot answer leaves the registry unread, and its reason is told
    try:
      answer = self._list_registry()
    except CoreVerbError as error:
      return make_finding(Severity.WARN, f"cannot ask {CORE_PLUGIN} for the scaffold registry: {error} — "
                                         f"install or enable the {CORE_PLUGIN} plugin, then {ROUTE_INSTALL}")

    # guard: the registry file holds the operator's own entries beside the plugins', so one that cannot be read is
    # repaired by hand
    if answer.get(self.STATUS_KEY) == self.STATUS_ERROR:
      return make_finding(Severity.WARN, f"{self.REGISTRY_REL} cannot be read as a registry: "
                                         f"{answer.get(self.REASON_KEY)} — {ROUTE_BY_HAND}")

    # every template path any key lists; a repository with no registry file lists none
    registry = answer.get(self.REGISTRY_KEY)
    listed = [ template for entries in ( registry.values() if isinstance(registry, dict) else () )
               if isinstance(entries, dict) for template in entries ]

    # guard: no key lists the template at all, so the install never registered it here
    if not any(Path(template).name == self.MARKER for template in listed):
      return make_finding(Severity.WARN, f"{self.MARKER!r} not found in {self.REGISTRY_REL} — re-{ROUTE_INSTALL}")

    # Domain(install.reconciliation):
    # # Scaffold registry entries must hold literal consumer paths
    # A scaffold registry entry is read as a literal string, never expanded as an environment
    # reference, so an entry that still names a shipped plugin location or an unresolved
    # placeholder never resolves for the consumer; only a path already rewritten to the
    # consumer's own tree at install time works.

    # the entry must name the consumer-local copy: a plugin path or a copy elsewhere never resolves to it
    if self.CONSUMER_LOCAL_PATH not in listed:
      return make_finding(Severity.WARN, f"scaffold entry for {self.MARKER!r} is not the consumer-local path "
                                         f"{self.CONSUMER_LOCAL_PATH!r} — re-{ROUTE_INSTALL} to resync via "
                                         f"scaffold-sync")
    return make_finding(Severity.PASS, f"scaffold registry registers {self.CONSUMER_LOCAL_PATH}")


# ----------------------------------------------------------------------------------------
class Check9ClaudeMd:
  """
  Report, informationally, whether the consumer CLAUDE.md carries a `lazy-python` pointer.

  The pointer is optional and is never written by install (the plugin rules load from
  `.claude/rules/` regardless), so absence is never a finding — this check only surfaces
  whether an operator added one by hand.

  Attributes:
    POINTER: The text a pointer to the plugin carries.
    MSG_NO_FILE: Message of the finding when the consumer has no CLAUDE.md.
    consumer_dir: Absolute path to the consumer repository root.
  """

  POINTER = "lazy-python"
  MSG_NO_FILE = "no CLAUDE.md (root or .claude/); the pointer is optional and install adds none, no action needed"

  def __init__(self, *, consumer_dir: Path) -> None:
    self.consumer_dir: Path = consumer_dir

  @staticmethod
  def _find_target(consumer_dir: Path) -> Path | None:
    """
    Return the consumer CLAUDE.md path — repo-root copy preferred, else `.claude/CLAUDE.md`, else `None`.

    Args:
      consumer_dir: Absolute path to the consumer repository root.

    Returns:
      Path to the located CLAUDE.md, or `None` if neither candidate exists.
    """
    root = consumer_dir / "CLAUDE.md"
    if root.exists():
      return root
    dot_claude = consumer_dir / ".claude/CLAUDE.md"
    if dot_claude.exists():
      return dot_claude
    return None

  @answer_unreadable
  def run(self) -> Finding:
    """
    Report whether a CLAUDE.md (at repo root or `.claude/`) mentions the lazy-python pointer.

    Returns:
      Finding with severity PASS, INFO, or WARN: PASS when a pointer is present, INFO when there is no file or no
      pointer, WARN when the file cannot be read.
    """
    claude_md = self._find_target(self.consumer_dir)

    # guard: no CLAUDE.md anywhere → nothing to report; install never writes a pointer, so this is not a finding
    if claude_md is None:
      return make_finding(Severity.INFO, self.MSG_NO_FILE)
    rel = claude_md.relative_to(self.consumer_dir).as_posix()
    body = claude_md.read_text(encoding = ENCODING, errors = DECODE_ERRORS)
    if self.POINTER not in body:
      return make_finding(Severity.INFO, f"no {self.POINTER!r} pointer in {rel}; the pointer is optional, the "
                                         f"plugin rules load from .claude/rules/ regardless, no action needed")
    return make_finding(Severity.PASS, f"{rel} carries a lazy-python pointer (operator-added)")


# ----------------------------------------------------------------------------------------
class Check10Hook:
  """
  Verify the plugin ships a well-formed PostToolUse hook manifest at `hooks/hooks.json`.

  Attributes:
    MANIFEST_REL: Plugin-relative path of the hook manifest.
    HOOK_MARKER: File name of the hook script the manifest must run.
    consumer_dir: Absolute path to the consumer repository root; kept for the common check shape, never read.
  """

  MANIFEST_REL = "hooks/hooks.json"
  HOOK_MARKER = "lazy-python.check-style.sh"

  def __init__(self, *, consumer_dir: Path) -> None:
    # consumer_dir is the audit context but check10 only inspects the plugin manifest;
    # the engine auto-registers the hook from it — no consumer settings.json write happens.
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Verify the plugin's `hooks.json` exists, parses as JSON, and declares a PostToolUse entry.

    Returns:
      Finding with severity PASS, WARN, or FAIL: FAIL when the manifest cannot be read or is not a JSON object,
      WARN when it is absent or declares no PostToolUse entry for the hook.
    """
    manifest = PLUGIN_ROOT / self.MANIFEST_REL

    # guard: manifest absent → engine has nothing to auto-register
    if not manifest.exists():
      return make_finding(Severity.WARN, f"{self.MANIFEST_REL} not found in plugin tree — {ROUTE_PLUGIN}")

    # guard: an unparseable manifest has no hook entries to scan
    try:
      data = json.loads(manifest.read_text(encoding = ENCODING))
    except (OSError, ValueError) as error:
      return make_finding(Severity.FAIL, f"{self.MANIFEST_REL} is not a valid JSON object: {error} — "
                                         f"{ROUTE_PLUGIN}")

    # guard: a manifest that is not an object declares no hook events
    if not isinstance(data, dict):
      return make_finding(Severity.FAIL, f"{self.MANIFEST_REL} is not a valid JSON object: the top level is not an "
                                         f"object — {ROUTE_PLUGIN}")

    # look for a PostToolUse entry that runs the check-style hook
    hooks = data.get("hooks")
    entries = hooks.get("PostToolUse") if isinstance(hooks, dict) else None
    for entry in ( entries if isinstance(entries, list) else [] ):
      commands = entry.get("hooks") if isinstance(entry, dict) else None
      for sub_hook in ( commands if isinstance(commands, list) else [] ):
        if isinstance(sub_hook, dict) and self.HOOK_MARKER in str(sub_hook.get("command", "")):
          return make_finding(Severity.PASS, f"hooks.json declares PostToolUse hook ({self.HOOK_MARKER})")
    return make_finding(Severity.WARN, f"{self.MANIFEST_REL} has no PostToolUse entry for {self.HOOK_MARKER} — "
                                       f"{ROUTE_PLUGIN}")


# ----------------------------------------------------------------------------------------
class Check11Venv:
  """
  Read-only mirror of the venv resolution chk-py / tst-py apply before every run, including whether a project
  venv is current.

  Attributes:
    TOOLS: The tool executables a venv must carry.
    PLUGINS: The pytest plugin modules a venv must be able to import.
    consumer_dir: Absolute path to the consumer repository root.
  """

  TOOLS: tuple = ("mypy", "pylint", "pytest", "ruff")
  PLUGINS: tuple = ("pytest_clarity", "pytest_sugar", "xdist")

  def __init__(self, *, consumer_dir: Path) -> None:
    self.consumer_dir: Path = consumer_dir

  def _venv_has_tools(self, venv: Path) -> bool:
    """
    Return `True` iff every required tool binary is executable and every required pytest plugin imports.

    Returns:
      `True` when all probes pass, `False` on the first failure, an import probe that does not finish within
      `SUBPROCESS_TIMEOUT` included.
    """
    for tool in self.TOOLS:
      bin_path = venv / "bin" / tool
      if not bin_path.exists() or not os.access(bin_path, os.X_OK):
        return False
    python_bin = venv / "bin" / "python"

    # guard: a missing or non-executable venv python cannot run the plugin import probe
    if not python_bin.exists() or not os.access(python_bin, os.X_OK):
      return False
    import_stmt = f"import {', '.join(self.PLUGINS)}"

    # guard: a probe that does not finish in time counts as a failed import
    try:
      probe = subprocess.run(
        [str(python_bin), "-c", import_stmt],
        capture_output = True,
        check = False,
        timeout = SUBPROCESS_TIMEOUT,
      )
    except subprocess.TimeoutExpired:
      return False
    return probe.returncode == 0

  @staticmethod
  def _read_pyproject_key(spec: VenvSpec, key: str) -> str:
    """
    Read `[tool.lazy-python].<key>` from the consumer's parsed `pyproject.toml`.

    Args:
      spec: The consumer's venv requirements, holding the parsed `pyproject.toml`.
      key: Key of the `[tool.lazy-python]` table.

    Returns:
      The value as a string, a boolean as `true` or `false`; an empty string when the table or the key is absent.
    """
    tool = spec.data.get(TOOL_TABLE)
    section = tool.get("lazy-python") if isinstance(tool, dict) else None
    value = section.get(key) if isinstance(section, dict) else None

    # guard: key absent from the section, report it as unset
    if value is None:
      return ""
    if isinstance(value, bool):
      return "true" if value else "false"
    return str(value)

  @answer_unreadable
  def run(self) -> Finding:
    """
    Walk the venv resolution order chk-py / tst-py follow and report venv readiness.

    A project venv counts as ready only when it carries the checker tools and was configured against the
    current `pyproject.toml`.

    Returns:
      Finding with severity PASS or WARN: WARN when no venv is ready and nothing can build one, or when the
      `pyproject.toml` cannot be read.
    """

    # Domain(install.reconciliation):
    # # Python environment resolution order
    # The tooling looks for a Python execution environment in a fixed order: an already
    # activated environment carrying the checker tools is used as it is; otherwise the
    # project's own environment — the explicitly configured one, or the project-local one
    # when none is configured — must be configured against the project's current
    # requirements. A missing or stale project environment is built or updated from the
    # project's requirements before the checks run, unless installing is forbidden there, in
    # which case the run fails and names the configure command. A found-but-incomplete
    # candidate is reported as broken rather than skipped in favor of a later one.

    # probe 1: $VIRTUAL_ENV
    virtual_env = os.environ.get("VIRTUAL_ENV", "")
    if virtual_env:
      venv = Path(virtual_env)
      if self._venv_has_tools(venv):
        return make_finding(Severity.PASS, f"$VIRTUAL_ENV venv satisfies probe-1 ({venv})")
      return make_finding(Severity.WARN, f"$VIRTUAL_ENV venv missing tools ({venv}) — install the checker tools "
                                         f"into it, or deactivate it")

    # guard: an unreadable pyproject.toml leaves the venv location and its requirements unknown
    try:
      spec = load_venv_spec(self.consumer_dir)
    except UnreadableFileError as error:
      return make_finding(Severity.WARN, f"{error} — {ROUTE_BY_HAND}, then {ROUTE_CFG}")

    # probe 2: the target venv — [tool.lazy-python].venv when set, else <consumer>/.venv
    configured = self._read_pyproject_key(spec, "venv")
    target = Path(configured).expanduser() if configured else Path(".venv")
    if not target.is_absolute():
      target = self.consumer_dir / target
    if target.exists():
      if not self._venv_has_tools(target):
        return make_finding(Severity.WARN, f"project venv {target} is missing checker tools — {ROUTE_CFG}")

      # guard: an undecodable version pin or setup stamp leaves the venv's freshness unknown
      try:
        for path in ( self.consumer_dir / PYTHON_VERSION_NAME, target / VenvSpec.STAMP_NAME ):
          if path.is_file():
            read_consumer_text(path)
      except UnreadableFileError as error:
        return make_finding(Severity.WARN, f"{error} — {ROUTE_BY_HAND}, then {ROUTE_CFG}")

      # the venv counts as ready only when configured against the current requirements
      if not spec.is_fresh(target):
        return make_finding(Severity.WARN, f"project venv {target} is stale (not configured against the current "
                                           f"pyproject.toml) — {ROUTE_CFG}")
      return make_finding(Severity.PASS, f"project venv {target} is configured and fresh")

    # no project venv yet — chk-py / tst-py create it on first run unless opted out or uv is missing
    if self._read_pyproject_key(spec, "bootstrap-fallback") == "false":
      return make_finding(Severity.WARN, f"no project venv at {target} AND bootstrap-fallback = false — "
                                         f"{ROUTE_CFG}")

    # guard: every create / install step goes through uv, so its absence makes the venv unbuildable
    if not shutil.which("uv"):
      return make_finding(Severity.WARN, "no project venv AND uv is not on PATH, so neither cfg-py nor chk-py can "
                                         "build it — install uv")

    # no venv yet, but nothing blocks cfg-py or the first chk-py from creating one
    return make_finding(Severity.PASS, f"no project venv yet; cfg-py or the first chk-py creates {target}")


# ----------------------------------------------------------------------------------------
class Check13MypyPlugin:
  """
  Audit check for the consumer's protected-access mypy plugin wiring and the currency of its deployed shim.

  Attributes:
    SHIM_REL: Repo-relative path of the shim the consumer's `[tool.mypy]` plugin entry names.
    SHIM_TEMPLATE_REL: Plugin-relative path of the shipped shim the deployed copy must equal.
    consumer_dir: Absolute path to the consumer repository root.
  """

  SHIM_REL = "cli/mypy/protected_access.py"
  SHIM_TEMPLATE_REL = "templates/mypy-protected-access-shim.py"

  def __init__(self, *, consumer_dir: Path) -> None:
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Check the `[tool.mypy]` plugin entry, the shim's presence, and the shim's currency.

    Returns:
      Finding with severity PASS, WARN, or FAIL: FAIL when `pyproject.toml` is missing or unreadable, WARN when
      the plugin entry or the shim is missing, malformed, or stale.
    """
    pyproject = self.consumer_dir / PYPROJECT_NAME

    # guard: no pyproject.toml at all, so no mypy configuration can name the plugin
    if not pyproject.exists():
      return make_finding(Severity.FAIL, f"{PYPROJECT_NAME} not found in consumer root — {ROUTE_INSTALL}")

    # guard: a file that does not parse carries no readable mypy configuration
    try:
      data = read_consumer_toml(pyproject)
    except UnreadableFileError as error:
      return make_finding(Severity.FAIL, f"{error} — {ROUTE_BY_HAND}, then {ROUTE_INSTALL}")

    # the `[tool.mypy]` table, or None when `tool` itself is not a table
    tool = data.get("tool", {})
    mypy = tool.get("mypy", {}) if isinstance(tool, dict) else None

    # guard: a `tool` or `tool.mypy` that is not a table cannot carry a plugin list, and install cannot merge into it
    if not isinstance(mypy, dict):
      return make_finding(Severity.WARN, f'`tool` / `tool.mypy` in pyproject.toml is not a table — make [tool.mypy] '
                                         f'a table with plugins = ["{self.SHIM_REL}"] by hand')

    # the plugin entries as mypy reads them; mypy also reads `plugins` as one comma-separated string
    plugins = mypy.get("plugins", [])
    listed = [entry.strip() for entry in plugins.split(",")] if isinstance(plugins, str) else plugins

    # guard: install extends only a list, so any other form without the shim is the operator's to edit
    if not isinstance(plugins, list) and (not isinstance(listed, list) or self.SHIM_REL not in listed):
      return make_finding(Severity.WARN, f'[tool.mypy] `plugins` is not a list and does not name "{self.SHIM_REL}", '
                                         f'and /lazy-python.install edits only a list — add it by hand')

    # a `plugins` list without the shim leaves mypy blind to it
    if self.SHIM_REL not in listed:
      return make_finding(Severity.WARN, f'[tool.mypy] `plugins` does not list "{self.SHIM_REL}" — {ROUTE_INSTALL}')

    # the deployed shim the plugin entry names
    shim = self.consumer_dir / self.SHIM_REL

    # guard: the plugin entry points at a file that was never deployed
    if not shim.exists():
      return make_finding(Severity.WARN, f"{self.SHIM_REL} is missing — {ROUTE_INSTALL}")

    # the shim is deployed verbatim, so any byte difference from the template is drift
    template = PLUGIN_ROOT / self.SHIM_TEMPLATE_REL
    if not template.is_file() or shim.read_bytes() != template.read_bytes():
      return make_finding(Severity.WARN, f"{self.SHIM_REL} is stale against the plugin template — {ROUTE_INSTALL}")

    # wired and current
    return make_finding(Severity.PASS, f"protected-access plugin wired and {self.SHIM_REL} current")


# ----------------------------------------------------------------------------------------
class Check14WorktreeVenv:
  """
  Audit check that isolated job worktrees of a `workspace: branch` expert can reach the project venv.

  Attributes:
    consumer_dir: Absolute path to the consumer repository root.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    self.consumer_dir: Path = consumer_dir

  @staticmethod
  def _has_path_word(cmd: str, link: str, venv: Path) -> bool:
    """
    Tell whether a shell command names a venv path as one of its words.

    Args:
      cmd: The shell command.
      link: The venv's repo-relative path.
      venv: The venv's absolute path.

    Returns:
      True when a word of the command, normalised, equals the relative or the absolute venv path.
    """
    # a command shlex cannot split, such as one with an unclosed quote, is split on whitespace instead
    try:
      words = shlex.split(cmd)
    except ValueError:
      words = cmd.split()

    # a word right after `-m` is a Python module name, never a path, so it is left out of the comparison
    paths = [ word for index, word in enumerate(words) if word and ( index == 0 or words[index - 1] != "-m" ) ]

    # each word is compared as a path, so `./.venv/` names `.venv` while `.venv-tools` does not
    targets = { link, os.path.normpath(venv) }
    return any(os.path.normpath(word) in targets for word in paths)

  @answer_unreadable
  def run(self) -> Finding:
    """
    Report whether a branch expert's worktrees miss the project venv or cannot reach it.

    A venv given as a relative path outside the checkout is reported with the fix of making it absolute; a venv
    inside the checkout is reported unless a shared link carries it or a shell word of the bootstrap command, once
    normalised, equals its relative or absolute path. The bootstrap command counts only from the local settings
    overlay; one in the tracked settings file is ignored.

    Returns:
      Finding with severity PASS or WARN: WARN when a worktree cannot reach the venv, or when a settings layer or
      the `pyproject.toml` cannot be read.
    """

    # Domain(install.reconciliation):
    # # Venv reach of isolated job worktrees
    # An expert that runs its jobs in an isolated working copy needs the project venv there as much as the
    # operator's checkout does. A venv at an absolute place outside the checkout is reached by its
    # configured path from any copy; a relative location that climbs out of the checkout lands elsewhere
    # in every copy and no sharing can carry it. A venv inside the checkout reaches a copy only when it is
    # listed among the paths shared as links, or when the preparation command names that path as a word
    # of its own — a longer word that merely contains it builds something else, and the word that follows
    # a module switch names a module, never a path. With neither, the checker runners break inside every
    # such job.

    # the effective settings; a layer that cannot be read is answered as a finding naming it
    settings = read_settings(self.consumer_dir)

    # the experts whose jobs run in a worktree, in name order
    experts = settings.get("experts")
    branch_experts = sorted(
      name for name, entry in ( experts.items() if isinstance(experts, dict) else () )
      if isinstance(entry, dict) and entry.get("workspace") == "branch"
    )

    # guard: no expert runs in a worktree, so no worktree needs the venv
    if not branch_experts:
      return make_finding(Severity.PASS, "no expert with workspace: branch — no job runs in a worktree")

    # the venv's place; a pyproject.toml that cannot be read is answered as a finding naming it
    spec = load_venv_spec(self.consumer_dir)

    # the venv's repo-relative path, or None when it lies outside the checkout
    link = spec.worktree_link()

    # a relative venv climbing out of the checkout names another place in every worktree, and no link can carry it
    if spec.is_unreachable_from_worktrees():
      return make_finding(Severity.WARN, f"workspace: branch expert(s) {', '.join(branch_experts)} run in job "
                                         f"worktrees, which resolve the relative venv {spec.target_venv()} against "
                                         f"their own root — make [tool.lazy-python].venv an absolute path")

    # an absolute venv outside the checkout is reached from every worktree by its configured path
    if link is None:
      return make_finding(Severity.PASS, f"project venv {spec.target_venv()} lies outside the checkout")

    # the effective git block's links
    daemon = settings.get("daemon")
    git = daemon.get("git") if isinstance(daemon, dict) else None
    git = git if isinstance(git, dict) else {}
    entries = git.get("worktree_links")
    links = {Path(entry).as_posix() for entry in entries if isinstance(entry, str) and entry} \
      if isinstance(entries, list) else set()

    # the bootstrap command counts only from the local overlay: the runtime ignores a tracked one
    local_daemon = read_settings(self.consumer_dir, local_only = True).get("daemon")
    local_git = local_daemon.get("git") if isinstance(local_daemon, dict) else None
    cmd = local_git.get("worktree_bootstrap_cmd") if isinstance(local_git, dict) else None

    # the bootstrap command names the venv only by a shell word that is the venv path itself
    named = isinstance(cmd, str) and self._has_path_word(cmd, link, spec.target_venv())

    # the venv is carried as a link, or the bootstrap command names it
    if link in links or named:
      return make_finding(Severity.PASS, f"project venv {link} reaches the job worktrees of "
                                         f"{', '.join(branch_experts)}")
    return make_finding(Severity.WARN, f"workspace: branch expert(s) {', '.join(branch_experts)} run in job "
                                       f"worktrees, but project venv {link} is in neither daemon.git.worktree_links "
                                       f"nor daemon.git.worktree_bootstrap_cmd — re-{ROUTE_INSTALL}")


# ----------------------------------------------------------------------------------------
class Check15LegacyOverlay:
  """
  Audit check for a Python overlay left at the legacy `docs/guidelines/` path beside or instead of the `python/` one.

  Attributes:
    ROUTE_MIGRATE: Repair route the finding names for an overlay the migration settles.
    ROUTE_SETTLE: Repair route the finding names for a pair with real content on both sides.
    ROUTE_FIX_PATH: Repair route the finding names for a legacy path that is not a regular file.
    consumer_dir: Absolute path to the consumer repository root.
  """

  # The repair route each kind of legacy overlay names in the finding
  ROUTE_MIGRATE = "run /lazy-core.migrate"
  ROUTE_SETTLE = "settle the pair by hand, keeping one file at the docs/guidelines/python/ path"
  ROUTE_FIX_PATH = "fix the path by hand"

  def __init__(self, *, consumer_dir: Path) -> None:
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Check that no topic keeps an overlay at the legacy path.

    Returns:
      Finding with severity PASS or WARN: WARN naming each topic whose overlay is left at the legacy path, cannot
      be judged, or carries content on both sides.
    """
    # each legacy overlay is named with the route that settles it
    findings: list[str] = []
    for topic in overlay_adopt.TOPICS:
      old, new = overlay_adopt.make_overlay_paths(self.consumer_dir, topic)
      try:
        state = overlay_adopt.judge(self.consumer_dir, topic)
      except (OSError, ValueError) as error:
        findings.append(f"{topic}: {old} cannot be judged ({error}) — {self.ROUTE_FIX_PATH}")
        continue
      if state == overlay_adopt.OverlayState.KEPT_BOTH:
        findings.append(f"{topic}: {old} and {new} both carry content — {self.ROUTE_SETTLE}")
      elif state != overlay_adopt.OverlayState.ABSENT:
        findings.append(f"{topic}: {old} is still at the legacy path — {self.ROUTE_MIGRATE}")

    # any legacy overlay warns
    if findings:
      return make_finding(Severity.WARN, "legacy overlay(s) outside docs/guidelines/python/: " + "; ".join(findings))
    return make_finding(Severity.PASS, "no overlay left at the legacy docs/guidelines/ path")


# ----------------------------------------------------------------------------------------
class Check16Expert:
  """
  Verify the settings register the code-reviewer expert the install writes, with its install-managed fields current.

  Attributes:
    consumer_dir: Absolute path to the consumer repository root.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Compare the registered expert entry with the one the install phase ships.

    Returns:
      Finding with severity PASS or WARN.
    """
    phase = install_phases.Phase7Expert
    experts = read_settings(self.consumer_dir).get(EXPERTS_SECTION)
    entry = experts.get(phase.EXPERT_KEY) if isinstance(experts, dict) else None

    # guard: no usable entry, so the expert runtime cannot dispatch the reviewer
    if not isinstance(entry, dict):
      return make_finding(Severity.WARN, f"{SETTINGS_REL} registers no usable expert `{phase.EXPERT_KEY}` — "
                                         f"{ROUTE_INSTALL}")

    # the fields the install owns must hold what it ships; every other field is the operator's
    stale = [ field for field in phase.MANAGED_FIELDS if entry.get(field) != phase.EXPERT_ENTRY[field] ]
    if stale:
      return make_finding(Severity.WARN, f"expert `{phase.EXPERT_KEY}` in {SETTINGS_REL} holds another value than "
                                         f"the plugin ships in {stale} — {ROUTE_INSTALL}")
    return make_finding(Severity.PASS, f"expert `{phase.EXPERT_KEY}` is registered with its shipped fields")


# ----------------------------------------------------------------------------------------
class Check17AgentModels:
  """
  Verify every agent of this plugin the repository can dispatch has a model tier.

  Which agents are dispatchable and which lack a tier is the core plugin's knowledge, asked through its own verb.

  Attributes:
    VERB: Name of the verb.
    AGENTS_KEY: Key of the dispatchable agents in the verb's answer.
    MISSING_KEY: Key of the dispatch strings without a tier in the verb's answer.
    PLUGIN_KEY: Key of an agent record naming its plugin.
    DISPATCH_KEY: Key of an agent record holding its dispatch string.
    consumer_dir: Absolute path to the consumer repository root.
  """

  VERB = "agent-discover"
  AGENTS_KEY, MISSING_KEY, PLUGIN_KEY, DISPATCH_KEY = "agents", "missing", "plugin", "dispatch"

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """
    self.consumer_dir: Path = consumer_dir

  def _discover(self) -> dict:
    """
    Ask the core plugin which agents the repository can dispatch and which of them have no model tier.

    Returns:
      The verb's answer.

    Raises:
      CoreVerbError: The core plugin cannot be located, its verb cannot be started, does not answer in time or
        refuses, or its answer is not a JSON object.
    """
    return ask_core_verb(self.consumer_dir, self.VERB)

  @answer_unreadable
  def run(self) -> Finding:
    """
    Report the agents of this plugin that the repository can dispatch and that have no model tier.

    Returns:
      Finding with severity PASS, INFO or WARN: INFO when the repository can dispatch no agent of this plugin.
    """
    # guard: a core verb that cannot answer leaves the question open, and its reason is told
    try:
      answer = self._discover()
    except CoreVerbError as error:
      return make_finding(Severity.WARN, f"cannot ask {CORE_PLUGIN} which agents lack a model tier: {error} — "
                                         f"install or enable the {CORE_PLUGIN} plugin, then {ROUTE_INSTALL}")

    # the agents of this plugin the repository can dispatch
    agents = answer.get(self.AGENTS_KEY)
    own = sorted(
      str(agent.get(self.DISPATCH_KEY)) for agent in ( agents if isinstance(agents, list) else [] )
      if isinstance(agent, dict) and agent.get(self.PLUGIN_KEY) == PLUGIN_NAME
    )

    # guard: a repository that dispatches none of them needs no tier for them
    if not own:
      return make_finding(Severity.INFO, f"this repository can dispatch no agent of {PLUGIN_NAME} (the plugin is "
                                         f"not enabled for it), so no model tier is needed")

    # the ones no settings layer gives a tier
    missing = answer.get(self.MISSING_KEY)
    untiered = sorted(dispatch for dispatch in own if isinstance(missing, list) and dispatch in missing)
    if untiered:
      return make_finding(Severity.WARN, f"no model tier for {untiered} in agent_models — {ROUTE_INSTALL}")
    return make_finding(Severity.PASS, f"all {len(own)} dispatchable agents of {PLUGIN_NAME} have a model tier")


# ----------------------------------------------------------------------------------------
class Check18Gitignore:
  """
  Verify the consumer's `.gitignore` carries a line of its own that ignores the project venv.

  Attributes:
    consumer_dir: Absolute path to the consumer repository root.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Look for one of the spellings the install accepts as already ignoring the venv.

    Returns:
      Finding with severity PASS or WARN.
    """
    phase = install_phases.Phase2Wrappers
    ignore_file = self.consumer_dir / GITIGNORE_NAME

    # guard: no ignore file at all, so nothing keeps the venv out of the repository
    if not ignore_file.is_file():
      return make_finding(Severity.WARN, f"{GITIGNORE_NAME} is missing, so {phase.IGNORE_LINE} is not ignored — "
                                         f"{ROUTE_INSTALL}")

    # the line counts by an exact trimmed match, the same test the install applies before appending it
    lines = read_consumer_text(ignore_file).splitlines()
    if any(line.strip() in phase.IGNORE_SPELLINGS for line in lines):
      return make_finding(Severity.PASS, f"{GITIGNORE_NAME} ignores {phase.IGNORE_LINE}")
    return make_finding(Severity.WARN, f"{GITIGNORE_NAME} has no line ignoring {phase.IGNORE_LINE} — "
                                       f"{ROUTE_INSTALL}")


# ----------------------------------------------------------------------------------------
class Check19EnvSource:
  """
  Verify the bootstrap script `python.env_source` names exists, since the runners abort when it does not.

  Attributes:
    SECTION: Settings section holding the key.
    KEY: Key naming the bootstrap script.
    MSG_NOT_SET: Message of the finding when no script is named.
    consumer_dir: Absolute path to the consumer repository root.
  """

  SECTION, KEY = "python", "env_source"
  MSG_NOT_SET = "python.env_source is not set, so chk-py and tst-py source no bootstrap script"

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Report whether the script `python.env_source` names is a file, resolved the way the runners resolve it.

    Returns:
      Finding with severity PASS or FAIL.
    """
    settings = self.consumer_dir / SETTINGS_REL

    # the runners read the tracked settings file alone, so the check does too
    section = read_consumer_json(settings).get(self.SECTION) if settings.is_file() else None
    value = section.get(self.KEY) if isinstance(section, dict) else None

    # guard: a key that is absent, null or blank makes the runners source nothing
    if not isinstance(value, str) or not value.strip():
      return make_finding(Severity.PASS, self.MSG_NOT_SET)

    # a relative path is taken from the directory holding the settings
    script = Path(value.strip())
    resolved = script if script.is_absolute() else self.consumer_dir / script
    if resolved.is_file():
      return make_finding(Severity.PASS, f"python.env_source names {resolved}, which exists")
    return make_finding(Severity.FAIL, f"python.env_source in {SETTINGS_REL} names {resolved}, which is no file, "
                                       f"so chk-py and tst-py abort before they run — "
                                       f"fix the path or remove the key")


# ----------------------------------------------------------------------------------------
class Check21SeededKeys:
  """
  Verify the project's checker sections in `pyproject.toml` carry every key the install seeds.

  Attributes:
    TEMPLATE_REL: Plugin-relative path of the shipped defaults the install seeds from.
    consumer_dir: Absolute path to the consumer repository root.
  """

  TEMPLATE_REL = "templates/pyproject-defaults.toml"

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """
    self.consumer_dir: Path = consumer_dir

  @staticmethod
  def _read_seeded(template: dict) -> dict[str, list[str]] | None:
    """
    Take the keys each checker section seeds out of the shipped defaults.

    Args:
      template: The parsed shipped defaults.

    Returns:
      Each checker section mapped to its own keys, nested tables left out; `None` when a section is not a table.
    """
    tool = template.get(TOOL_TABLE)
    seeded: dict[str, list[str]] = {}
    for name in install_phases.Phase3Pyproject.CHECKER_SECTIONS:
      section = tool.get(name) if isinstance(tool, dict) else None

      # guard: defaults without the section cannot tell what it seeds
      if not isinstance(section, dict):
        return None

      # the install completes a section's own keys only, never its nested tables
      seeded[name] = [ key for key, value in section.items() if not isinstance(value, dict) ]
    return seeded

  @answer_unreadable
  def run(self) -> Finding:
    """
    Compare the keys of the project's checker sections with those of the shipped defaults.

    Values are not judged.

    Returns:
      Finding with severity PASS, WARN, or FAIL: FAIL when the plugin's own defaults file is unreadable.
    """
    # guard: without the shipped defaults the seeded keys are unknown
    try:
      seeded = self._read_seeded(tomllib.loads((PLUGIN_ROOT / self.TEMPLATE_REL).read_text(encoding = ENCODING)))
    except (OSError, ValueError) as error:
      return make_finding(Severity.FAIL, f"the plugin's {self.TEMPLATE_REL} is unreadable: {error} — {ROUTE_PLUGIN}")

    # guard: defaults that lack a checker section are a broken plugin tree too
    if seeded is None:
      return make_finding(Severity.FAIL, f"the plugin's {self.TEMPLATE_REL} lacks a checker section — "
                                         f"{ROUTE_PLUGIN}")

    # guard: a project without the file lacks every seeded key
    pyproject = self.consumer_dir / PYPROJECT_NAME
    if not pyproject.is_file():
      return make_finding(Severity.WARN, f"{PYPROJECT_NAME} is missing — {ROUTE_INSTALL}")

    # guard: a `tool` that is not a table has nowhere for the install to merge into
    tool = read_consumer_toml(pyproject).get(TOOL_TABLE, {})
    if not isinstance(tool, dict):
      return make_finding(Severity.WARN, f"`{TOOL_TABLE}` in {PYPROJECT_NAME} is not a table — {ROUTE_BY_HAND}")

    # guard: a checker section that is not a table is left alone by the install
    not_tables = [ name for name in seeded if name in tool and not isinstance(tool[name], dict) ]
    if not_tables:
      return make_finding(Severity.WARN, f"{[ f'[tool.{name}]' for name in not_tables ]} in {PYPROJECT_NAME} is not "
                                         f"a table — {ROUTE_BY_HAND}")

    # the install adds a section or key the project lacks and never changes one it carries
    gaps = [ f"[tool.{name}] is missing" if name not in tool else f"[tool.{name}] lacks {absent}"
             for name, keys in seeded.items()
             if name not in tool or ( absent := [ key for key in keys if key not in tool[name] ] ) ]
    if gaps:
      return make_finding(Severity.WARN, f"{PYPROJECT_NAME}: {'; '.join(gaps)} — {ROUTE_INSTALL}")
    return make_finding(Severity.PASS, f"{PYPROJECT_NAME} carries all {sum(map(len, seeded.values()))} seeded "
                                       f"keys of the {len(seeded)} checker sections")


# ----------------------------------------------------------------------------------------
class Check22HomeWrappers:
  """
  Observe whether the invoking user's home directory carries the command wrappers the install deploys.

  The wrappers sit outside the repository and belong to one user, so their absence is never a defect of the
  repository: the check answers PASS or INFO and nothing else.

  Attributes:
    HOME_ENV: Environment variable naming the home directory the install deploys into.
    TARGET_REL: Directory of the user's own commands, relative to the home directory.
    TEMPLATES_REL: Plugin-relative directory holding the shipped wrappers.
    consumer_dir: Absolute path to the consumer repository root; kept for the common check shape, never read.
  """

  HOME_ENV = "HOME"
  TARGET_REL = ".local/bin"
  TEMPLATES_REL = "templates"

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the invocation of the audit.

    Args:
      consumer_dir: Absolute path to the consumer repository root; accepted for the common check shape.
    """
    # consumer_dir is unused — the wrappers are per user, not per repository
    self.consumer_dir: Path = consumer_dir

  @staticmethod
  def _read_bytes(path: Path) -> bytes | None:
    """
    Read a file's bytes, or nothing when it cannot be read.

    Args:
      path: File to read.

    Returns:
      The bytes, or `None` for a file that is absent or unreadable.
    """
    try:
      return path.read_bytes()
    except OSError:
      return None

  @answer_unreadable
  def run(self) -> Finding:
    """
    Compare each wrapper in the user's command directory with the one the plugin ships.

    Returns:
      Finding with severity PASS or INFO, never higher.
    """
    target_dir = Path(os.environ.get(self.HOME_ENV) or Path.home()) / self.TARGET_REL

    # each wrapper must be there, hold the shipped bytes and be executable to work as a typed command
    problems: list[str] = []
    for template, name in install_phases.HomeWrappersPhase.TEMPLATES:
      deployed = self._read_bytes(target_dir / name)
      if deployed is None:
        problems.append(f"{name} is missing")
      elif deployed != self._read_bytes(PLUGIN_ROOT / self.TEMPLATES_REL / template):
        problems.append(f"{name} differs from the shipped wrapper")
      elif not os.access(target_dir / name, os.X_OK):
        problems.append(f"{name} is not executable")

    # an observation only: the repository's own `cli/` wrappers work without these
    if problems:
      return make_finding(Severity.INFO, f"per-user wrappers in {target_dir}: {'; '.join(problems)}; they only "
                                         f"shorten `bash ./cli/chk-py` to `chk-py`, and /lazy-python.install "
                                         f"deploys them")
    return make_finding(Severity.PASS, f"per-user wrappers in {target_dir} are current and executable")


# ----------------------------------------------------------------------------------------
class Check23VenvBytecode:
  """
  Verify the consumer's venv carries the current `.pth` file that keeps its bytecode out of the source tree.

  Attributes:
    consumer_dir: Absolute path to the consumer repository root.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """

    # the consumer repository whose venv is looked at
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Report whether the project's venv holds the current bytecode `.pth` file.

    Returns:
      Finding with severity PASS when the venv does not exist yet or the file is current in it, WARN naming
      `/lazy-python.install` when the file is absent or stale, and WARN when `pyproject.toml` cannot be read.
    """

    # guard: a project file that cannot be read leaves the venv unknown
    try:
      venv = VenvSpec(project_dir = self.consumer_dir).target_venv()
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
      return make_finding(Severity.WARN, f"{PYPROJECT_NAME} cannot be read ({error}) — {ROUTE_BY_HAND}")

    # the file in every package directory of the venv; a venv not created yet gets it from cfg-py
    state = bytecode_pth.read_state(venv)
    if state == bytecode_pth.NO_VENV:
      return make_finding(Severity.PASS, f"no venv at {venv} yet; cfg-py writes {bytecode_pth.PTH_NAME} when it "
                                         f"creates one")
    if state == bytecode_pth.PRESENT:
      return make_finding(Severity.PASS, f"{venv} carries {bytecode_pth.PTH_NAME}")
    return make_finding(Severity.WARN, f"{venv} has {bytecode_pth.PTH_NAME} {state}, so a run of its interpreter "
                                       f"without a bytecode prefix writes bytecode next to the code — "
                                       f"{ROUTE_INSTALL}")


# ----------------------------------------------------------------------------------------
class Check24OverlayLinks:
  """
  Verify every `overrides` link of the project's overlays names exactly one heading of the canon it refines.

  Which links are stale is the core plugin's knowledge, asked through its own verb.

  Attributes:
    VERB: Name of the verb.
    PLUGIN_OPTION: The verb's option naming the plugin whose overlays are judged.
    STALE_KEY: Key of the stale links in the verb's answer.
    WARNINGS_KEY: Key of the problems that kept the verb from judging a link.
    OVERLAY_KEY: Key of a stale link holding the overlay's path.
    HEADING_KEY: Key of a stale link holding the heading of the overlay section.
    NAMES_KEY: Key of a stale link holding the text the link names.
    CANON_KEY: Key of a stale link holding the canon file.
    CLEAN_MESSAGE: The message of a PASS.
    consumer_dir: Absolute path to the consumer repository root.
  """

  VERB = "guidelines-overlay-check"
  PLUGIN_OPTION = "--plugin"
  STALE_KEY, WARNINGS_KEY = "stale", "warnings"
  OVERLAY_KEY, HEADING_KEY, NAMES_KEY, CANON_KEY = "overlay", "heading", "names", "canon"
  CLEAN_MESSAGE = "no `overrides` link of the project's overlays is stale"

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """

    # the repository whose overlays are asked about
    self.consumer_dir: Path = consumer_dir

  def _find_stale(self) -> tuple[list[dict], list]:
    """
    Ask the core plugin which overlay links do not name exactly one canon heading.

    Returns:
      The stale links, and the problems that kept the verb from judging a link.

    Raises:
      CoreVerbError: The core plugin gives no answer, or one without the two lists.
    """

    # both lists of the verb's answer
    answer = ask_core_verb(self.consumer_dir, self.VERB, self.PLUGIN_OPTION, PLUGIN_NAME)
    stale, warnings = answer.get(self.STALE_KEY), answer.get(self.WARNINGS_KEY)

    # guard: an answer of another shape must not read as an answer without a stale link
    if not isinstance(warnings, list) or not isinstance(stale, list) or \
       not all(isinstance(link, dict) for link in stale):
      raise CoreVerbError(f"{self.VERB} printed no list of stale links")
    return stale, warnings

  @answer_unreadable
  def run(self) -> Finding:
    """
    Report the overlay links that lead to no canon section, or to several.

    Returns:
      Finding with severity PASS or WARN.
    """

    # guard: a core verb that cannot answer leaves the question open, and its reason is told
    try:
      stale, warnings = self._find_stale()
    except CoreVerbError as error:
      return make_finding(Severity.WARN, f"cannot ask {CORE_PLUGIN} which overlay links are stale: {error} — "
                                         f"install or enable the {CORE_PLUGIN} plugin, then {ROUTE_INSTALL}")

    # a stale link leaves the project's section unpaired with the canon section it changes
    if stale:
      links = "; ".join(
        f"{link.get(self.OVERLAY_KEY)}, section `{link.get(self.HEADING_KEY)}`, names "
        f"`{link.get(self.NAMES_KEY)}` of {link.get(self.CANON_KEY)}" for link in stale
      )
      return make_finding(Severity.WARN, f"`overrides` markers that do not name exactly one canon heading: {links} "
                                         f"— {ROUTE_MARKER}")

    # a file or a plugin the verb could not use leaves its links unjudged
    if warnings:
      return make_finding(Severity.WARN, f"not every overlay link could be checked: "
                                         f"{'; '.join(str(warning) for warning in warnings)} — {ROUTE_UNREAD}")
    return make_finding(Severity.PASS, self.CLEAN_MESSAGE)


# The checks by the name the command line takes
CHECKS: dict[str, type[_AuditCheck]] = {
  "check1": Check1RulesMirror,
  "check2": Check2ReferencesResolve,
  "check3": Check3ArtifactsPresent,
  "check4": Check4Wrappers,
  "check5": Check5Pyproject,
  "check6": Check6InspectSh,
  "check7": Check7Overlay,
  "check8": Check8Scaffold,
  "check9": Check9ClaudeMd,
  "check10": Check10Hook,
  "check11": Check11Venv,
  "check13": Check13MypyPlugin,
  "check14": Check14WorktreeVenv,
  "check15": Check15LegacyOverlay,
  "check16": Check16Expert,
  "check17": Check17AgentModels,
  "check18": Check18Gitignore,
  "check19": Check19EnvSource,
  "check21": Check21SeededKeys,
  "check22": Check22HomeWrappers,
  "check23": Check23VenvBytecode,
  "check24": Check24OverlayLinks,
}


def main() -> int:
  """
  Dispatch a named check, emit its JSON finding to stdout, and return 0.

  Returns:
    0 on success (severity is in the JSON payload); 2 if invocation arguments are invalid.
  """
  if len(sys.argv) < 3:
    print(f"usage: {sys.argv[0]} check<N> <consumer_repo_dir>", file = sys.stderr)
    return 2
  check_id = sys.argv[1]
  consumer_dir = Path(sys.argv[2]).resolve()
  handler = CHECKS.get(check_id)
  if handler is None:
    print(f"unknown check: {check_id!r}; supported: {sorted(CHECKS)}", file = sys.stderr)
    return 2
  result = handler(consumer_dir = consumer_dir).run()
  print(json.dumps(result))
  return 0


if __name__ == "__main__":
  sys.exit(main())
