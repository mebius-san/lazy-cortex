"""
Audit check implementations for /lazy-js.audit.

CLI: `python3 js_audit_checks.py check<N> <consumer_repo_dir>` runs the named check;
emits a JSON `{"severity": "PASS"|"INFO"|"WARN"|"FAIL", "message": "..."}` line to stdout
and returns 0 (the skill aggregates severities; a non-zero return would mean the
check itself crashed, not a finding). Every finding that asks for an action ends with its
repair route; an INFO that reports a state needing no action carries none.
"""
from __future__ import annotations

from typing import Protocol

import enum
import fnmatch
import functools
import itertools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import js_install_phases  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import js_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import js_pch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from modules_spec import (  # noqa: E402
  DEPENDENCY_FIELDS,
  PACKAGE_NAME,
  ModulesSpec,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from modules_check import ModulesRequirementCheck, PinFileError  # noqa: E402

# One value of a JSON document.
type JsonValue = dict | list | str | float | bool | None
# One audit finding: its severity word and its one-line message.
type Finding = dict[str, str]


# Allow override via env (Claude Code sets CLAUDE_PLUGIN_ROOT; consumer install → cache path, not dev source).
# Default fallback resolves to .../plugins/claude/lazycortex-js, the parent of this bin/.
# Single assignment so PLUGIN_ROOT reads as the module constant it is.
_env_root = os.environ.get("CLAUDE_PLUGIN_ROOT")
PLUGIN_ROOT = Path(_env_root).resolve() if _env_root else _BIN.parent

# The keys of a finding
SEVERITY_KEY = "severity"
MESSAGE_KEY = "message"

# The repair routes a finding names
ROUTE_INSTALL = "run /lazy-js.install"
ROUTE_PLUGIN = "update or reinstall the lazycortex-js plugin"
ROUTE_CFG = "run cfg-js"
ROUTE_NODE = "install Node.js >= 24"
ROUTE_BY_HAND = "fix the file by hand"
ROUTE_MARKER = ("fix the marker in the overlay by hand: name one heading of the canon, with its enclosing headings "
                "as `A > B` when the canon repeats it")
ROUTE_UNREAD = f"{ROUTE_BY_HAND} when it is the project's, else {ROUTE_PLUGIN}"

# Where the consumer keeps its mirrored rules, and the name pattern of the ones this plugin owns
RULES_REL = ".claude/rules"
OWN_RULES_PATTERN = "lazy-js.*.md"

# Directories of the plugin tree and of the consumer the checks look into, and the suffix of a rule file
RULES_DIR = "rules"
REFERENCES_DIR = "references"
CLI_DIR = "cli"
TOOL_BIN_DIR = ".bin"
MARKDOWN_SUFFIX = ".md"

# How undecodable bytes of a consumer file are read: replaced, so one bad byte never hides what the file declares
DECODE_ERRORS = "replace"

# The lowest Node major version the plugin supports
NODE_FLOOR = 24

# Seconds a started subprocess may run before the check reads it as failed to answer
SUBPROCESS_TIMEOUT = 30

# This plugin and the core plugin whose verbs a check asks, by the names the plugin registry knows them under
PLUGIN_NAME = "lazycortex-js"
CORE_PLUGIN = "lazycortex-core"
# The core command line inside the core plugin root
CORE_CLI_REL = Path("bin") / "lazycortex-core"

# The consumer settings files: the tracked one and its local overlay
SETTINGS_REL = ".claude/lazy.settings.json"
SETTINGS_LOCAL_REL = ".claude/lazy.settings.local.json"

# The format checker inside the plugin tree: its entry script, the directory of its modules and the modules that
# directory holds. Every path of the checker is built from these three names, so a rename is made here alone.
CHECKER_ENTRY = "bin/jscf.cjs"
CHECKER_MODULES_DIR = "bin/jscf"
CHECKER_MODULES: tuple[str, ...] = (
  "index.cjs", "cli.cjs", "config.cjs", "messages.cjs", "types.cjs", "base-check.cjs", "file-analyzer.cjs",
  "source.cjs", "waiver-index.cjs", "code-format.cjs", "doc-blocks.cjs", "imports.cjs", "layout.cjs",
  "magic-literals.cjs", "type-bans.cjs", "comment-forms.cjs", "identifiers.cjs", "structure.cjs",
  "syntax-shapes.cjs", "test-file-check.cjs", "brace-style-check.cjs",
)

# The `package.json` key holding the tool versions, in the consumer file and in the shipped defaults
DEV_DEPENDENCIES = DEPENDENCY_FIELDS[1]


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
    message: What the check found, ending with the repair route when it asks for an action.

  Returns:
    The finding as the command line prints it.
  """
  return { SEVERITY_KEY: str(severity), MESSAGE_KEY: message }


def read_json_object(path: Path) -> dict:
  """
  Read a JSON file whose top level is an object.

  Args:
    path: File to read.

  Returns:
    The parsed object.

  Raises:
    OSError: The file cannot be read.
    ValueError: The file is not valid JSON, or its top level is not an object.
  """
  data = json.loads(path.read_text(encoding = "utf-8"))

  # guard: a document that is not an object carries no keys to look up
  if not isinstance(data, dict):
    raise ValueError("the top level is not an object")
  return data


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
    core, _stage = js_locator.plugin_root(CORE_PLUGIN, consumer_dir, sibling_base = PLUGIN_ROOT.parent)
    argv = [ sys.executable, str(core / CORE_CLI_REL), *verb, "--cwd", str(consumer_dir) ]
    done = subprocess.run(argv, capture_output = True, text = True, check = False, encoding = "utf-8",
                          timeout = SUBPROCESS_TIMEOUT)
  except (js_locator.PluginNotFoundError, OSError, subprocess.TimeoutExpired) as error:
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
    return path.read_text(encoding = "utf-8")
  except (OSError, UnicodeDecodeError) as error:
    raise UnreadableFileError(path, error) from error


def read_consumer_json(path: Path) -> dict:
  """
  Read a JSON file of the consumer whose top level is an object; an empty file reads as an empty object.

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


def load_spec(consumer_dir: Path) -> ModulesSpec:
  """
  Read the module requirements the consumer's `package.json` declares.

  Args:
    consumer_dir: Absolute path to the consumer repository root.

  Returns:
    The project's module requirements; those of a project that declares nothing when it has no `package.json`.

  Raises:
    UnreadableFileError: The `package.json` exists and cannot be opened, is not UTF-8 text, or is not a JSON object.
  """
  try:
    return ModulesSpec(project_dir = consumer_dir)
  except (OSError, ValueError) as error:
    raise UnreadableFileError(consumer_dir / PACKAGE_NAME, error) from error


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
    except PinFileError as error:
      return make_finding(Severity.WARN, f"{error} — {ROUTE_BY_HAND}")
    except OSError as error:
      return make_finding(Severity.WARN, f"a file of the project cannot be read: {error} — {ROUTE_BY_HAND}")

  # the guarded method stands in for the original
  return answer


# ----------------------------------------------------------------------------------------
class _AuditCheck(Protocol):
  """
  Protocol for a single lazy-js audit check.

  Each implementation receives a consumer repo directory at construction time and produces a
  finding on `run`.
  """

  # waiver: Protocol type-stubs (`...` body) need no docstring; adding one re-trips pcf D1.
  # pylint: disable=missing-function-docstring  # Protocol type-stubs carry no docstrings

  def __init__(self, *, consumer_dir: Path) -> None: ...

  def run(self) -> Finding: ...


# ----------------------------------------------------------------------------------------
class Check1RulesMirror:
  """
  Verify every rule the plugin ships is mirrored byte-identically in the consumer's `.claude/rules/`.

  Attributes:
    MSG_PASS: Message of the finding when every mirror matches.
    consumer_dir: Absolute path to the consumer repository root.
  """

  MSG_PASS = "all rule mirrors match canon"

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
    Compare each consumer rule mirror against the plugin canon and aggregate severity.

    Returns:
      Finding with severity PASS, WARN, or FAIL.
    """
    source_dir = PLUGIN_ROOT / RULES_DIR

    # the rules the plugin ships, read from its tree at run time
    listed = os.listdir(source_dir) if source_dir.is_dir() else []
    names = sorted(name for name in listed if name.endswith(MARKDOWN_SUFFIX))

    # guard: a plugin that ships no rule has nothing a consumer could mirror
    if not names:
      return make_finding(Severity.FAIL, f"the plugin ships no rules under {source_dir} — {ROUTE_PLUGIN}")

    # sort every rule into absent, drifted, or matching its canon
    missing: list[str] = []
    drifted: list[str] = []
    for name in names:
      target = self.consumer_dir / RULES_REL / name
      if not target.exists():
        missing.append(name)
      elif target.read_bytes() != ( source_dir / name ).read_bytes():
        drifted.append(name)

    # drift outranks absence; a clean pass means every mirror matches
    if drifted:
      return make_finding(Severity.FAIL, f"rules drifted from canon: {drifted} — {ROUTE_INSTALL}")
    if missing:
      return make_finding(Severity.WARN, f"rules missing from consumer: {missing} — {ROUTE_INSTALL}")
    return make_finding(Severity.PASS, self.MSG_PASS)


# ----------------------------------------------------------------------------------------
class Check2ReferencesResolve:
  """
  Verify every `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.*.md` path cited from consumer rules
  resolves to a file in the plugin.

  Attributes:
    PATTERN: Pattern matching one cited reference path, capturing the file name.
    consumer_dir: Absolute path to the consumer repository root.
  """

  PATTERN = re.compile(r'\$\{CLAUDE_PLUGIN_ROOT\}/references/(lazy-js\.[a-z-]+\.md)')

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
    Scan consumer rules for reference pointers and verify each resolves to a plugin reference file.

    Returns:
      Finding with severity PASS, WARN, or FAIL.
    """
    rules_dir = self.consumer_dir / RULES_REL

    # guard: without a rules directory there is nothing to list or scan
    if not rules_dir.exists():
      return make_finding(Severity.WARN, f"consumer {RULES_REL}/ does not exist — {ROUTE_INSTALL}")

    # collect every reference path the mirrored rules cite
    cited: set[str] = set()
    for entry in sorted(os.listdir(rules_dir)):
      # guard: only the plugin's own mirrored rules cite reference paths
      if not fnmatch.fnmatch(entry, OWN_RULES_PATTERN):
        continue
      cited.update(self.PATTERN.findall(read_consumer_text(rules_dir / entry)))

    # an unresolved citation fails; citing nothing at all only warns
    missing = sorted(ref for ref in cited if not ( PLUGIN_ROOT / REFERENCES_DIR / ref ).exists())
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
    REQUIRED: Plugin-relative paths of the artifacts the plugin is specified to ship.
    consumer_dir: Absolute path to the consumer repository root.
  """

  REQUIRED: tuple[str, ...] = (
    ".claude-plugin/plugin.json", ".claude-plugin/overview.md",
    "bin/chk", "bin/tst", "bin/prf", "bin/cfg", "bin/package.json", CHECKER_ENTRY,
    *( f"{CHECKER_MODULES_DIR}/{name}" for name in CHECKER_MODULES ),
    "bin/js_review.py", "bin/js_install_phases.py", "bin/js_audit_checks.py", "bin/js_check_style_hook.py",
    "bin/js_blocks.py", "bin/js-blocks-parse.cjs", "bin/js_locator.py", "bin/source-tree.cjs",
    "bin/js_pch.py", "bin/lazycortex-js", "bin/js_changed_files.py", "bin/modules_spec.py", "bin/modules_check.py",
    "bin/js_config_get.py", "bin/jscf/config-get.cjs", "bin/js_spec_catalog.py",
    "bin/_cfg_modules.sh", "bin/_ensure_modules.sh", "bin/_ensure_env.sh", "bin/_job_cache.sh",
    "bin/tst-reporter.mjs", "bin/tst-cpu-yield.mjs", "bin/prf-summary.mjs",
    "bin/vendor/acorn/acorn.js", "bin/vendor/acorn/LICENSE",
    "bin/vendor/acorn/AUTHORS", "bin/vendor/acorn/VENDOR.md", "bin/vendor/acorn/acorn.d.ts",
    "hooks/hooks.json", "hooks/lazy-js.check-style.sh",
    "templates/cfg-wrapper.sh", "templates/chk-wrapper.sh", "templates/tst-wrapper.sh",
    "templates/prf-wrapper.sh", "templates/prf-home-wrapper.sh",
    "templates/cfg-home-wrapper.sh", "templates/chk-home-wrapper.sh", "templates/tst-home-wrapper.sh",
    "templates/package-defaults.json", "templates/eslint-base.config.mjs", "templates/eslint-project.mjs.template",
    "templates/tsconfig-base.json", "templates/tsconfig-project.json",
    "templates/js/js-template.js", "templates/js/test-template.test.js.template", "templates/js/index-template.js",
    "templates/js/scaffold.entries.json",
    "references/lazy-js.guidelines-index.md", "references/lazy-js.coding-guidelines.md",
    "references/lazy-js.documenting-guidelines.md", "references/lazy-js.comment-guidelines.md",
    "references/lazy-js.testing-guidelines.md", "references/lazy-js.checking-guidelines.md",
    "rules/lazy-js.style.md", "rules/lazy-js.docblocks.md", "rules/lazy-js.tests.md",
    "rules/lazy-js.failing-tests.md",
    "agents/lazy-js.code-reviewer.md", "agents/lazy-js.test-writer.md", "agents/lazy-js.docblock-writer.md",
    "agents/lazy-js.contract-writer.md", "agents/lazy-js.domain-writer.md", "agents/lazy-js.bug-hunter.md",
    "skills/lazy-js.install/SKILL.md", "skills/lazy-js.audit/SKILL.md", "skills/lazy-js.check-style/SKILL.md",
    "commands/lazy-js.help.md",
  )

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """
    # consumer_dir is the audit context but check3 only looks at PLUGIN_ROOT
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Verify every required artifact exists in the plugin tree.

    Returns:
      Finding with severity PASS or FAIL.
    """
    missing = [ rel for rel in self.REQUIRED if not ( PLUGIN_ROOT / rel ).exists() ]
    if missing:
      return make_finding(Severity.FAIL, f"missing artifacts: {missing} — {ROUTE_PLUGIN}")
    return make_finding(Severity.PASS, f"all {len(self.REQUIRED)} artifacts present")


# ----------------------------------------------------------------------------------------
class Check4Wrappers:
  """
  Verify the consumer's `cli/cfg-js`, `cli/chk-js`, `cli/tst-js` and `cli/prf-js` are deployed and open with a
  shebang, and that the files install mirrors beside them are deployed and current.

  Attributes:
    WRAPPERS: Names of the wrappers install deploys under `cli/`.
    MIRRORS: Each install-managed mirror in the consumer, with the plugin file it must equal byte for byte.
    SHEBANG: The characters a deployed wrapper must open with.
    MSG_PASS: Message of the finding when every wrapper and mirror is in order.
    consumer_dir: Absolute path to the consumer repository root.
  """

  WRAPPERS: tuple[str, ...] = ( "cfg-js", "chk-js", "tst-js", "prf-js" )
  MIRRORS: tuple[tuple[str, str], ...] = (
    ( "cli/cortex/lazy_js_locator.py", "bin/js_locator.py" ),
    ( "cli/eslint/lazy-js-base.mjs", "templates/eslint-base.config.mjs" ),
    ( "cli/tsconfig/lazy-js-base.json", "templates/tsconfig-base.json" ),
  )
  SHEBANG = "#!"
  MSG_PASS = "all wrappers deployed and shebang-led; the locator and the config bases are current"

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
    Check every wrapper for presence and a leading shebang, and every mirror for presence and currency.

    Returns:
      Finding with severity PASS or WARN.
    """
    problems: list[str] = []

    # a wrapper that is absent or does not open with a shebang cannot be run
    for name in self.WRAPPERS:
      wrapper = self.consumer_dir / CLI_DIR / name
      if not wrapper.is_file():
        problems.append(f"cli/{name} is missing")
      elif not wrapper.read_text(encoding = "utf-8", errors = DECODE_ERRORS).startswith(self.SHEBANG):
        problems.append(f"cli/{name} has no shebang")

    # a mirror is deployed verbatim, so any byte difference from the shipped copy is drift
    for rel, source_rel in self.MIRRORS:
      mirror, source = self.consumer_dir / rel, PLUGIN_ROOT / source_rel
      if not mirror.is_file():
        problems.append(f"{rel} is missing")
      elif not source.is_file() or mirror.read_bytes() != source.read_bytes():
        problems.append(f"{rel} is stale against the plugin's {source_rel}")

    # every problem is repaired by the same install run
    if problems:
      return make_finding(Severity.WARN, f"{'; '.join(problems)} — {ROUTE_INSTALL}")
    return make_finding(Severity.PASS, self.MSG_PASS)


# ----------------------------------------------------------------------------------------
class Check5ProjectConfig:
  """
  Verify the consumer's `package.json`, `eslint.config.mjs` and `tsconfig.json` carry what install sets up.

  Attributes:
    SECTION: The `package.json` key holding the plugin's own settings.
    DEFAULTS_REL: Plugin-relative path of the shipped `package.json` defaults naming the tools and their versions.
    CONFIGS: Each root config file with the mirrored base it must reference.
    MSG_PASS: Message of the finding when nothing is missing or pinned elsewhere.
    consumer_dir: Absolute path to the consumer repository root.
  """

  SECTION = ModulesSpec.SECTION
  DEFAULTS_REL = "templates/package-defaults.json"
  CONFIGS: tuple[tuple[str, str], ...] = (
    ( "eslint.config.mjs", "cli/eslint/lazy-js-base.mjs" ),
    ( "tsconfig.json", "cli/tsconfig/lazy-js-base.json" ),
  )
  MSG_PASS = "package.json carries the lazy-js settings and every tool; eslint and tsconfig reference their bases"

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """
    self.consumer_dir: Path = consumer_dir

  @staticmethod
  def _read_declared(data: dict) -> dict:
    """
    Collect every package the project declares, among its runtime and its development dependencies.

    Args:
      data: The parsed consumer `package.json`.

    Returns:
      Each declared package with its version; the development entry wins when a package sits in both fields.
    """
    # the runtime dependencies first, the development ones laid over them; a field of another shape declares nothing
    declared: dict = {}
    for field in DEPENDENCY_FIELDS:
      section = data.get(field)
      if isinstance(section, dict):
        declared.update(section)
    return declared

  def _find_all_gaps(self, data: dict, shipped: dict) -> list[str]:
    """
    List what the project lacks of the settings, tools and config references install sets up.

    Args:
      data: The parsed consumer `package.json`.
      shipped: The tools the plugin ships, each with its version.

    Returns:
      One phrase per gap, empty when nothing is missing.
    """
    gaps: list[str] = []

    # the plugin's own settings object
    if not isinstance(data.get(self.SECTION), dict):
      gaps.append(f'{PACKAGE_NAME} has no "{self.SECTION}" object')

    # every tool the plugin ships must be declared, in either dependency field, as the install accepts it
    declared = self._read_declared(data)
    absent = [ tool for tool in shipped if tool not in declared ]
    if absent:
      gaps.append(f"{PACKAGE_NAME} declares no {absent} in {' or '.join(DEPENDENCY_FIELDS)}")

    # each root config file must exist and reference its mirrored base
    for name, base in self.CONFIGS:
      config = self.consumer_dir / name
      if not config.is_file():
        gaps.append(f"{name} is missing")
      elif base not in config.read_text(encoding = "utf-8", errors = DECODE_ERRORS):
        gaps.append(f"{name} does not reference {base}")
    return gaps

  @answer_unreadable
  def run(self) -> Finding:
    """
    Check the project file, its tool versions, and the two root config files.

    Returns:
      Finding with severity PASS, INFO, WARN, or FAIL: FAIL for a missing or unreadable `package.json` or an
      unreadable `templates/package-defaults.json` of the plugin, WARN for a missing settings object, tool or
      config reference, INFO when the only difference is a tool pinned at another version than the shipped one.
    """
    package = self.consumer_dir / PACKAGE_NAME

    # guard: no package.json at all, so nothing declares the tools
    if not package.is_file():
      return make_finding(Severity.FAIL, f"{PACKAGE_NAME} not found in consumer root — {ROUTE_INSTALL}")

    # guard: an unparseable package.json has no keys to look up
    try:
      data = read_json_object(package)
    except (OSError, ValueError) as error:
      return make_finding(Severity.FAIL, f"{PACKAGE_NAME} is not a valid JSON object: {error} — fix the file by "
                                         f"hand, then {ROUTE_INSTALL}")

    # guard: without the shipped defaults the expected tools are unknown
    try:
      shipped = read_json_object(PLUGIN_ROOT / self.DEFAULTS_REL).get(DEV_DEPENDENCIES)
    except (OSError, ValueError) as error:
      return make_finding(Severity.FAIL, f"the plugin's {self.DEFAULTS_REL} is unreadable: {error} — "
                                         f"{ROUTE_PLUGIN}")

    # what is missing warns; a tool at another version is only an observation
    warnings = self._find_all_gaps(data, shipped if isinstance(shipped, dict) else {})
    declared = self._read_declared(data)
    pins = [ f"{tool} is pinned at {declared[tool]}, the plugin ships {version}"
             for tool, version in ( shipped.items() if isinstance(shipped, dict) else () )
             if tool in declared and declared[tool] != version ]

    # the worst class found decides the severity, and every finding names its route
    if warnings:
      return make_finding(Severity.WARN, f"{'; '.join(warnings + pins)} — {ROUTE_INSTALL}")
    if pins:
      return make_finding(Severity.INFO, f"{'; '.join(pins)}; the project's pin stands, no action needed")
    return make_finding(Severity.PASS, self.MSG_PASS)

# ----------------------------------------------------------------------------------------
class Check6InspectSh:
  """
  Verify a JetBrains IDE with an `inspect.sh` launcher is available on this machine (runtime probe).

  Attributes:
    MSG_ABSENT: Message of the finding when no launcher is found.
    consumer_dir: Absolute path to the consumer repository root; kept for the common check shape, never read.
  """

  MSG_ABSENT = ("no JetBrains inspect.sh found, so chk-js pch will not run while the rest of the stack is "
                "unaffected — install WebStorm or PyCharm, or set WEBSTORM_HOME / PYCHARM_HOME")

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """
    # consumer_dir is unused — this is a host-level probe, not a consumer-tree check
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Probe for the IDE launcher the inspection phase runs; absence degrades that phase only.

    Returns:
      Finding with severity PASS or WARN.
    """
    engine = js_pch.find_engine()
    if engine is not None:
      return make_finding(Severity.PASS, f"inspect.sh found at {engine.inspect_sh}")
    return make_finding(Severity.WARN, self.MSG_ABSENT)


# ----------------------------------------------------------------------------------------
class Check7Overlay:
  """
  Verify each overlay-scaffolding guideline file exists and carries the canonical header.

  Attributes:
    TOPICS: The guideline topics a project may add to.
    HEADER_PATTERN: The first line an overlay file opens with, with its topic.
    OVERLAY_REL: Repo-relative directory of the overlay files.
    FAIL_THRESHOLD: Number of bad overlays from which the finding is a failure.
    consumer_dir: Absolute path to the consumer repository root.
  """

  TOPICS: tuple[str, ...] = ( "coding", "documenting", "testing", "checking" )
  HEADER_PATTERN = "# Project additions to {topic}"
  OVERLAY_REL = "docs/guidelines/js"
  FAIL_THRESHOLD = 3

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
    Check each overlay file exists and its first non-empty line matches the canonical header pattern.

    Returns:
      Finding with severity PASS, WARN, or FAIL.
    """
    # mark each topic whose overlay is absent or opens with the wrong header
    bad: list[str] = []
    for topic in self.TOPICS:
      overlay_file = self.consumer_dir / self.OVERLAY_REL / f"{topic}_guidelines.md"
      if not overlay_file.exists():
        bad.append(f"{topic} (missing)")
        continue

      # the header is the first non-empty line
      lines = read_consumer_text(overlay_file).splitlines()
      first_line = next(( line for line in lines if line.strip() ), "")
      if not first_line.startswith(self.HEADER_PATTERN.format(topic = topic)):
        bad.append(f"{topic} (wrong header)")

    # three or more bad overlays fail, fewer warn
    if len(bad) >= self.FAIL_THRESHOLD:
      return make_finding(Severity.FAIL, f"{len(bad)} of {len(self.TOPICS)} overlays under {self.OVERLAY_REL}/ "
                                         f"missing or wrong header: {bad} — {ROUTE_INSTALL}")
    if bad:
      return make_finding(Severity.WARN, f"overlay scaffolding issues under {self.OVERLAY_REL}/: {bad} — "
                                         f"{ROUTE_INSTALL}")
    return make_finding(Severity.PASS, f"all {len(self.TOPICS)} overlay files have correct headers")


# ----------------------------------------------------------------------------------------
class Check8Scaffold:
  """
  Audit check of the scaffold registry entries for the consumer-local copies of the JavaScript templates.

  Reports whether the scaffold registry of the consumer repository lists every template path the plugin's own
  manifest names. The registry belongs to the core plugin, which answers for the repository; a template counts
  under any key of the registry.

  Responsibilities:
    - Read the plugin's manifest of consumer-local template paths.
    - Start the core plugin's command line to obtain the registry.

  Attributes:
    REGISTRY_REL: Repo-relative path of the scaffold registry file, as the core plugin names it.
    ENTRIES_REL: Plugin-relative path of the manifest naming the consumer-local template paths.
    TEMPLATES_KEY: The manifest key holding the template paths.
    VERB_ARGV: Command-line arguments that print the registry of a repository.
    STATUS_KEY: Key of the outcome word in the verb's answer.
    REGISTRY_KEY: Key of the registry in the verb's answer.
    REASON_KEY: Key of the reason in the answer of a verb that could not read the registry file.
    STATUS_ERROR: Outcome word of a registry file the verb could not read.
    consumer_dir: Absolute path to the consumer repository root.
  """

  REGISTRY_REL = ".claude/scaffold.registry.json"
  ENTRIES_REL = "templates/js/scaffold.entries.json"
  TEMPLATES_KEY = "templates"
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
      core, _stage = js_locator.plugin_root(CORE_PLUGIN, self.consumer_dir, sibling_base = PLUGIN_ROOT.parent)
      argv = [ sys.executable, str(core / CORE_CLI_REL), *self.VERB_ARGV, str(self.consumer_dir) ]
      done = subprocess.run(argv, capture_output = True, text = True, check = False, encoding = "utf-8",
                            timeout = SUBPROCESS_TIMEOUT)
    except (js_locator.PluginNotFoundError, OSError, subprocess.TimeoutExpired) as error:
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
    Check that the scaffold registry lists every consumer-local JavaScript template path of the manifest.

    Notes:
      - Reads the plugin's scaffold manifest and starts the core plugin's command line as a subprocess.

    Returns:
      Finding with severity PASS, WARN or FAIL. FAIL when the plugin's own manifest is unreadable. WARN when the
      core plugin cannot answer, the registry file cannot be read as a registry, or a template path of the manifest
      is listed under no key of the registry.
    """
    # guard: without the shipped manifest the expected entries are unknown
    try:
      templates = read_json_object(PLUGIN_ROOT / self.ENTRIES_REL).get(self.TEMPLATES_KEY)
    except (OSError, ValueError) as error:
      return make_finding(Severity.FAIL, f"the plugin's {self.ENTRIES_REL} is unreadable: {error} — "
                                         f"{ROUTE_PLUGIN}")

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

    # Domain(install.reconciliation):
    # # Scaffold registry entries for JavaScript templates hold literal consumer paths
    # A scaffold registry entry is read as a literal string, never expanded as an environment
    # reference, so an entry that still names a shipped plugin location never resolves for the
    # consumer; only the path of the consumer's own copy of a template, written at install time,
    # works. Which templates must be registered is whatever the plugin's own manifest lists.

    # every template path any key lists; a repository with no registry file lists none
    registry = answer.get(self.REGISTRY_KEY)
    listed = { template for entries in ( registry.values() if isinstance(registry, dict) else () )
               if isinstance(entries, dict) for template in entries }

    # every consumer-local template path the manifest lists must stand in the registry
    absent = [ path for path in ( templates if isinstance(templates, dict) else {} ) if path not in listed ]
    if absent:
      return make_finding(Severity.WARN, f"{self.REGISTRY_REL} does not register {absent} — {ROUTE_INSTALL}")
    return make_finding(Severity.PASS, f"scaffold registry registers the JavaScript templates of {self.ENTRIES_REL}")


# ----------------------------------------------------------------------------------------
class Check9ClaudeMd:
  """
  Report, informationally, whether the consumer CLAUDE.md carries a `lazy-js` pointer.

  The pointer is optional and is never written by install (the plugin rules load from
  `.claude/rules/` regardless), so absence is never a finding — this check only surfaces
  whether an operator added one by hand.

  Attributes:
    POINTER: The text a pointer to the plugin carries.
    CANDIDATES: Repo-relative paths a CLAUDE.md may sit at, the preferred one first.
    MSG_NO_FILE: Message of the finding when the consumer has no CLAUDE.md.
    consumer_dir: Absolute path to the consumer repository root.
  """

  POINTER = "lazy-js"
  CANDIDATES: tuple[str, ...] = ( "CLAUDE.md", ".claude/CLAUDE.md" )
  MSG_NO_FILE = "no CLAUDE.md (root or .claude/); the pointer is optional and install adds none, no action needed"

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
    Report whether a CLAUDE.md (at repo root or `.claude/`) mentions the lazy-js pointer.

    Returns:
      Finding with severity PASS when a pointer is present, otherwise INFO.
    """
    present = [ name for name in self.CANDIDATES if ( self.consumer_dir / name ).is_file() ]

    # guard: no CLAUDE.md anywhere → nothing to report; install never writes a pointer, so this is not a finding
    if not present:
      return make_finding(Severity.INFO, self.MSG_NO_FILE)

    # either file may carry the pointer; the first one that does is named
    carrier = next(( name for name in present if self.POINTER in
                     ( self.consumer_dir / name ).read_text(encoding = "utf-8", errors = DECODE_ERRORS) ), None)
    if carrier is None:
      return make_finding(Severity.INFO, f"no {self.POINTER!r} pointer in {', '.join(present)}; the pointer is "
                                         f"optional, the plugin rules load from {RULES_REL}/ regardless, no action "
                                         f"needed")
    return make_finding(Severity.PASS, f"{carrier} carries a {self.POINTER} pointer (operator-added)")


# ----------------------------------------------------------------------------------------
class Check10Hook:
  """
  Verify the plugin ships a well-formed PostToolUse hook manifest at `hooks/hooks.json`.

  Attributes:
    MANIFEST_REL: Plugin-relative path of the hook manifest.
    HOOK_MARKER: File name of the hook script the manifest must run.
    HOOKS_KEY: The manifest key holding the hook events, and the key of an event entry holding its commands.
    EVENT_KEY: The hook event the manifest must declare the script under.
    COMMAND_KEY: The key of a hook entry holding the command it runs.
    consumer_dir: Absolute path to the consumer repository root.
  """

  MANIFEST_REL = "hooks/hooks.json"
  HOOK_MARKER = "lazy-js.check-style.sh"
  HOOKS_KEY = "hooks"
  EVENT_KEY = "PostToolUse"
  COMMAND_KEY = "command"

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """
    # consumer_dir is the audit context but check10 only inspects the plugin manifest;
    # the engine auto-registers the hook from it — no consumer settings.json write happens.
    self.consumer_dir: Path = consumer_dir

  @answer_unreadable
  def run(self) -> Finding:
    """
    Verify the plugin's `hooks.json` exists, parses as JSON, and declares a PostToolUse entry for the hook.

    Returns:
      Finding with severity PASS, WARN, or FAIL.
    """
    manifest = PLUGIN_ROOT / self.MANIFEST_REL

    # guard: manifest absent → engine has nothing to auto-register
    if not manifest.exists():
      return make_finding(Severity.WARN, f"{self.MANIFEST_REL} not found in plugin tree — {ROUTE_PLUGIN}")

    # guard: an unparseable manifest has no hook entries to scan
    try:
      data = read_json_object(manifest)
    except (OSError, ValueError) as error:
      return make_finding(Severity.FAIL, f"{self.MANIFEST_REL} is not a valid JSON object: {error} — "
                                         f"{ROUTE_PLUGIN}")

    # look for a PostToolUse entry that runs the check-style hook
    hooks = data.get(self.HOOKS_KEY)
    entries = hooks.get(self.EVENT_KEY) if isinstance(hooks, dict) else None
    for entry in ( entries if isinstance(entries, list) else [] ):
      commands = entry.get(self.HOOKS_KEY) if isinstance(entry, dict) else None
      for sub_hook in ( commands if isinstance(commands, list) else [] ):
        if isinstance(sub_hook, dict) and self.HOOK_MARKER in str(sub_hook.get(self.COMMAND_KEY, "")):
          return make_finding(Severity.PASS, f"hooks.json declares PostToolUse hook ({self.HOOK_MARKER})")
    return make_finding(Severity.WARN, f"{self.MANIFEST_REL} has no PostToolUse entry for {self.HOOK_MARKER} — "
                                       f"{ROUTE_PLUGIN}")


# ----------------------------------------------------------------------------------------
class Check11Modules:
  """
  Read-only mirror of the modules resolution chk-js / tst-js apply before every run: whether they would use the
  project's `node_modules` as it is, install it, or stop.

  Attributes:
    BINS: The tool executables `node_modules/.bin` must carry.
    FALLBACK_KEY: The plugin setting that forbids the automatic install when set to false.
    NODE: Name of the node executable looked up on `PATH`.
    NPM: Name of the package installer looked up on `PATH`.
    VERSION_FLAG: The argument that makes node print its version.
    VERSION_PREFIX: The character a reported node version opens with.
    MSG_NO_NODE: Message of the finding when node is not on `PATH`.
    MSG_NO_NPM: Message naming the missing package installer.
    MSG_NODE_MISMATCH: Phrase naming a running node outside the version the project asks for.
    consumer_dir: Absolute path to the consumer repository root.
  """

  BINS: tuple[str, ...] = ( "eslint", "tsc" )
  FALLBACK_KEY = "bootstrap-fallback"
  NODE = "node"
  NPM = "npm"
  VERSION_FLAG = "--version"
  VERSION_PREFIX = "v"
  MSG_NO_NODE = f"node is not on PATH, so chk-js and tst-js cannot run — {ROUTE_NODE}"
  MSG_NO_NPM = "npm is not on PATH — install npm (it ships with Node.js)"
  MSG_NODE_MISMATCH = ("the running Node does not match the Node version the project asks for (engines.node, .nvmrc "
                       "or .node-version)")

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """
    self.consumer_dir: Path = consumer_dir

  def _read_node(self) -> tuple[str | None, str | None]:
    """
    Read the version of the node on `PATH` and tell what keeps it from running the tooling.

    Returns:
      The version the node reports, without its leading `v`, or `None` when it tells none; then the finding
      message, or `None` when a node at the supported version is on `PATH`.
    """
    node = shutil.which(self.NODE)

    # guard: no node at all
    if node is None:
      return None, self.MSG_NO_NODE

    # a node that does not tell its version is not judged: the runners decide when they run
    try:
      reported = subprocess.run([ node, self.VERSION_FLAG ], capture_output = True, text = True, check = False,
                                encoding = "utf-8", timeout = SUBPROCESS_TIMEOUT).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
      return None, None
    version = reported.removeprefix(self.VERSION_PREFIX)
    major = version.partition(".")[0]

    # a node below the floor cannot run the tooling
    if major.isdigit() and int(major) < NODE_FLOOR:
      return version, ( f"node {reported} is older than Node {NODE_FLOOR}, so chk-js and tst-js cannot run — "
                        f"{ROUTE_NODE}" )
    return version or None, None

  def _read_unusable(self, spec: ModulesSpec, node_version: str | None) -> str | None:
    """
    Tell why the runners would not use the installed modules as they are.

    Args:
      spec: The project's module requirements.
      node_version: The version of the running node, or `None` to leave the node unjudged.

    Returns:
      What the installed modules lack or fail to meet, or `None` when the runners would use them.
    """
    # guard: a missing checker tool is named on its own, as the runners name it
    if ( missing := self._find_missing_tool(spec) ) is not None:
      return f"{spec.modules_dir} lacks {missing}"

    # the declared requirements and the running node, judged by the runners' own usability test
    usability = ModulesRequirementCheck(spec = spec, node_version = node_version).read_usability()
    problems = list(usability.unmet)
    if usability.interpreter_mismatch:
      problems.append(self.MSG_NODE_MISMATCH)

    # guard: nothing unmet, so the runners use the modules
    if not problems:
      return None
    return f"{spec.modules_dir} does not meet the project's requirements: {'; '.join(problems)}"

  def _find_missing_tool(self, spec: ModulesSpec) -> str | None:
    """
    Name the first checker tool the installed modules lack.

    Args:
      spec: The project's module requirements.

    Returns:
      The missing executable or package name, or `None` when the modules carry them all.
    """
    bin_dir = spec.modules_dir / TOOL_BIN_DIR

    # an executable counts under its plain name or as the command shim the installer writes on Windows
    for tool in self.BINS:
      if not ( bin_dir / tool ).exists() and not ( bin_dir / f"{tool}.cmd" ).exists():
        return tool

    # every tool package must be installed
    return next(( tool for tool in spec.TOOLS if not ( spec.modules_dir / tool / PACKAGE_NAME ).is_file() ), None)

  def _read_configure_route(self) -> str:
    """
    Name the repair route for modules that must be installed again.

    Returns:
      The configure command, preceded by the missing-installer line when the package installer is absent.
    """
    # the configure command needs the package installer
    if shutil.which(self.NPM) is None:
      return f"{self.MSG_NO_NPM}, then {ROUTE_CFG}"
    return ROUTE_CFG

  @answer_unreadable
  def run(self) -> Finding:
    """
    Walk the resolution order chk-js / tst-js follow and report whether the modules are ready.

    Returns:
      Finding with severity PASS, INFO or WARN: WARN when the runners would stop or would have to install over
      what is there, INFO when they would use modules whose setup stamp is missing or out of date.
    """

    # Domain(install.reconciliation):
    # # JavaScript environment resolution order
    # The tooling needs a node at the supported version before anything else. The project's installed
    # modules, always at the project root, are then used as they are when they carry the checker tools
    # and meet every requirement the project declares, whatever they were set up for. Modules that are
    # missing, or that no longer meet the requirements, are installed from the project file before the
    # checks run, unless the project forbids the automatic install, the package installer is absent, or no
    # project file declares what to install; then the run fails and names the configure command. Modules
    # that are found but incomplete are reported as broken rather than treated as absent. The record of
    # what the modules were set up against decides one thing only: whether the configure command, asked
    # to act on stale modules alone, reinstalls them. Usable modules with an old or absent record are an
    # observation, never a defect.

    # guard: without a node at the floor nothing else can run
    node_version, problem = self._read_node()
    if problem is not None:
      return make_finding(Severity.WARN, problem)

    # guard: an unreadable package.json leaves the requirements unknown
    try:
      spec = load_spec(self.consumer_dir)
    except UnreadableFileError as error:
      return make_finding(Severity.WARN, f"{error} — {ROUTE_BY_HAND}, then {ROUTE_CFG}")
    modules = spec.modules_dir

    # installed modules the runners would not use as they are must be configured again
    if modules.is_dir():
      if ( unusable := self._read_unusable(spec, node_version) ) is not None:
        return make_finding(Severity.WARN, f"{unusable} — {self._read_configure_route()}")

      # usable modules run the checks whatever their stamp says; a stale one only tells what `cfg-js --if-stale` does
      if not spec.is_fresh():
        return make_finding(Severity.INFO, f"{modules} is usable and chk-js / tst-js run on it as it is; its setup "
                                           f"stamp is missing or older than the current {PACKAGE_NAME}, so cfg-js "
                                           f"--if-stale would reinstall it, no action needed")
      return make_finding(Severity.PASS, f"{modules} is usable and its setup stamp is current")

    # no modules yet — chk-js / tst-js install them on first run unless something forbids it
    if not spec.package.is_file():
      return make_finding(Severity.WARN, f"no {modules} and no {PACKAGE_NAME} to install it from — "
                                         f"{ROUTE_INSTALL}")
    if spec.read_setting(self.FALLBACK_KEY) == json.dumps(False):
      return make_finding(Severity.WARN, f'no {modules} AND "{self.FALLBACK_KEY}" is false — '
                                         f"{self._read_configure_route()}")

    # guard: every install step goes through npm, so its absence makes the modules unbuildable
    if shutil.which(self.NPM) is None:
      return make_finding(Severity.WARN, f"no {modules} AND {self.MSG_NO_NPM}")
    return make_finding(Severity.PASS, f"no {modules} yet; cfg-js or the first chk-js creates it")

# ----------------------------------------------------------------------------------------
class Check14WorktreeModules:
  """
  Verify the isolated job worktrees of a `workspace: branch` expert can reach the project's `node_modules`.

  Attributes:
    INSTALLERS: Command words that install the modules into the directory they run in.
    NPM: Name of the package installer whose install verbs build the modules.
    NPM_INSTALL_VERBS: The package-installer verbs that install the project's modules.
    EXPERTS_KEY: The settings key holding the experts.
    WORKSPACE_KEY: The key of an expert entry naming where its jobs run.
    BRANCH: The workspace value that runs a job in an isolated worktree.
    DAEMON_KEY: The settings key holding the daemon section.
    GIT_KEY: The key of the daemon section holding the worktree git settings.
    LINKS_KEY: The git setting listing the paths shared into a worktree as links.
    BOOTSTRAP_KEY: The git setting holding the command that prepares a worktree.
    MODULE_SWITCH: The command-line switch whose following word names a module rather than a path.
    MSG_NO_BRANCH: Message of the finding when no expert runs in a worktree.
    consumer_dir: Absolute path to the consumer repository root.
  """

  INSTALLERS: tuple[str, ...] = ( "cfg-js", )
  NPM = "npm"
  NPM_INSTALL_VERBS: tuple[str, ...] = ( "ci", "install", "i" )
  EXPERTS_KEY = "experts"
  WORKSPACE_KEY = "workspace"
  BRANCH = "branch"
  DAEMON_KEY = "daemon"
  GIT_KEY = "git"
  LINKS_KEY = "worktree_links"
  BOOTSTRAP_KEY = "worktree_bootstrap_cmd"
  MODULE_SWITCH = "-m"
  MSG_NO_BRANCH = "no expert with workspace: branch — no job runs in a worktree"

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
    """
    self.consumer_dir: Path = consumer_dir

  def _is_built_by(self, cmd: str, link: str, modules: Path) -> bool:
    """
    Tell whether a shell command brings the modules into the worktree it runs in.

    Args:
      cmd: The shell command.
      link: The modules' repo-relative path.
      modules: The modules' absolute path.

    Returns:
      True when a word of the command, normalised, equals the relative or the absolute modules path, when a
      word names the configure command, or when the package installer is called with an install verb.
    """
    # a command shlex cannot split, such as one with an unclosed quote, is split on whitespace instead
    try:
      words = shlex.split(cmd)
    except ValueError:
      words = cmd.split()

    # a word right after `-m` is a module name, never a path, so it is left out of the comparison
    paths = [ word for index, word in enumerate(words)
              if word and ( index == 0 or words[index - 1] != self.MODULE_SWITCH ) ]

    # each word is compared as a path, so `./node_modules/` names `node_modules` while `node_modules-old` does not
    targets = { link, os.path.normpath(modules) }
    if any(os.path.normpath(word) in targets for word in paths):
      return True

    # the configure command, by whatever path it is called, installs the modules where it runs
    if any(os.path.basename(word) in self.INSTALLERS for word in paths):
      return True

    # so does the package installer called with one of its install verbs
    return any(os.path.basename(word) == self.NPM and following in self.NPM_INSTALL_VERBS
               for word, following in itertools.pairwise(words))

  @answer_unreadable
  def run(self) -> Finding:
    """
    Report whether a branch expert's worktrees miss the project's `node_modules`.

    The bootstrap command counts only from the local settings overlay; one in the tracked settings file is ignored.

    Returns:
      Finding with severity PASS or WARN.
    """

    # Domain(install.reconciliation):
    # # Installed-modules reach of isolated job worktrees
    # An expert that runs its jobs in an isolated working copy needs the project's installed modules there
    # as much as the operator's checkout does. The modules always sit at the root of the checkout and are
    # never tracked, so they reach a copy only when they are listed among the paths shared as links, or
    # when the preparation command builds them there: by naming the modules path as a word of its own, by
    # calling the configure command, or by calling the package installer with an install verb. A longer
    # word that merely contains the path builds something else, and the word that follows a module switch
    # names a module, never a path. With none of these, the checker runners must install the modules
    # inside every such job, or fail where installing is forbidden.

    # the effective settings; a layer that cannot be read is answered as a finding naming it
    settings = read_settings(self.consumer_dir)

    # the experts whose jobs run in a worktree, in name order
    experts = settings.get(self.EXPERTS_KEY)
    branch_experts = sorted(
      name for name, entry in ( experts.items() if isinstance(experts, dict) else () )
      if isinstance(entry, dict) and entry.get(self.WORKSPACE_KEY) == self.BRANCH
    )

    # guard: no expert runs in a worktree, so no worktree needs the modules
    if not branch_experts:
      return make_finding(Severity.PASS, self.MSG_NO_BRANCH)

    # the modules' place in the project; a project file that cannot be read is answered as a finding naming it
    spec = load_spec(self.consumer_dir)
    link = spec.worktree_link()

    # the effective git block's links
    daemon = settings.get(self.DAEMON_KEY)
    git = daemon.get(self.GIT_KEY) if isinstance(daemon, dict) else None
    git = git if isinstance(git, dict) else {}
    entries = git.get(self.LINKS_KEY)
    links = { Path(entry).as_posix() for entry in entries if isinstance(entry, str) and entry } \
      if isinstance(entries, list) else set()

    # the bootstrap command counts only from the local overlay: the runtime ignores a tracked one
    local_daemon = read_settings(self.consumer_dir, local_only = True).get(self.DAEMON_KEY)
    local_git = local_daemon.get(self.GIT_KEY) if isinstance(local_daemon, dict) else None
    cmd = local_git.get(self.BOOTSTRAP_KEY) if isinstance(local_git, dict) else None

    # the modules are carried as a link, or the bootstrap command builds them
    if link in links or ( isinstance(cmd, str) and self._is_built_by(cmd, link, spec.modules_dir) ):
      return make_finding(Severity.PASS, f"project {link} reaches the job worktrees of "
                                         f"{', '.join(branch_experts)}")
    return make_finding(Severity.WARN, f"workspace: branch expert(s) {', '.join(branch_experts)} run in job "
                                       f"worktrees, but project {link} is in neither daemon.git.{self.LINKS_KEY} "
                                       f"nor daemon.git.{self.BOOTSTRAP_KEY} — re-{ROUTE_INSTALL}")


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
    phase = js_install_phases.Phase7Expert
    experts = read_settings(self.consumer_dir).get(phase.EXPERTS_SECTION)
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
  Verify the consumer's `.gitignore` carries a line of its own that ignores the installed modules.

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
    Look for one of the spellings the install accepts as already ignoring the modules.

    Returns:
      Finding with severity PASS or WARN.
    """
    phase = js_install_phases.Phase2Wrappers
    ignore_file = self.consumer_dir / phase.GITIGNORE_NAME

    # guard: no ignore file at all, so nothing keeps the modules out of the repository
    if not ignore_file.is_file():
      return make_finding(Severity.WARN, f"{phase.GITIGNORE_NAME} is missing, so {phase.IGNORE_LINE} is not "
                                         f"ignored — {ROUTE_INSTALL}")

    # the line counts by an exact trimmed match, the same test the install applies before appending it
    lines = read_consumer_text(ignore_file).splitlines()
    if any(line.strip() in phase.IGNORE_SPELLINGS for line in lines):
      return make_finding(Severity.PASS, f"{phase.GITIGNORE_NAME} ignores {phase.IGNORE_LINE}")
    return make_finding(Severity.WARN, f"{phase.GITIGNORE_NAME} has no line ignoring {phase.IGNORE_LINE} — "
                                       f"{ROUTE_INSTALL}")


# ----------------------------------------------------------------------------------------
class Check19EnvSource:
  """
  Verify the bootstrap script `js.env_source` names exists, since the runners abort when it does not.

  Attributes:
    MSG_NOT_SET: Message of the finding when no script is named.
    consumer_dir: Absolute path to the consumer repository root.
  """

  MSG_NOT_SET = "js.env_source is not set, so chk-js and tst-js source no bootstrap script"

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
    Resolve the named script the way the runners do and tell whether it is a file.

    Returns:
      Finding with severity PASS or FAIL.
    """
    phase = js_install_phases.Phase6EnvSource
    settings = self.consumer_dir / SETTINGS_REL

    # the runners read the tracked settings file alone, so the check does too
    section = read_consumer_json(settings).get(phase.SECTION) if settings.is_file() else None
    value = section.get(phase.KEY) if isinstance(section, dict) else None

    # guard: a key that is absent, null or blank makes the runners source nothing
    if not isinstance(value, str) or not value.strip():
      return make_finding(Severity.PASS, self.MSG_NOT_SET)

    # a relative path is taken from the directory holding the settings
    script = Path(value.strip())
    resolved = script if script.is_absolute() else self.consumer_dir / script
    if resolved.is_file():
      return make_finding(Severity.PASS, f"js.env_source names {resolved}, which exists")
    return make_finding(Severity.FAIL, f"js.env_source in {SETTINGS_REL} names {resolved}, which is no file, so "
                                       f"chk-js and tst-js abort before they run — fix the path or remove the key")


# ----------------------------------------------------------------------------------------
class Check20Engines:
  """
  Verify the project states the Node it needs in `engines.node` of its `package.json`.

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
    Look for a Node requirement in the project file; its value is the project's own and is not judged.

    Returns:
      Finding with severity PASS or WARN.
    """
    phase = js_install_phases.Phase3Package
    package = self.consumer_dir / PACKAGE_NAME

    # guard: no project file states nothing
    if not package.is_file():
      return make_finding(Severity.WARN, f"{PACKAGE_NAME} is missing, so no {phase.K_ENGINES}.{phase.K_NODE} is "
                                         f"stated — {ROUTE_INSTALL}")

    # the requirement the install adds when the project names none
    engines = read_consumer_json(package).get(phase.K_ENGINES)
    node = engines.get(phase.K_NODE) if isinstance(engines, dict) else None
    if isinstance(node, str) and node.strip():
      return make_finding(Severity.PASS, f"{PACKAGE_NAME} states {phase.K_ENGINES}.{phase.K_NODE} {node.strip()!r}")
    return make_finding(Severity.WARN, f"{PACKAGE_NAME} states no {phase.K_ENGINES}.{phase.K_NODE} — "
                                       f"{ROUTE_INSTALL}")


# ----------------------------------------------------------------------------------------
class Check21JscfKeys:
  """
  Verify the project's format-checker settings carry every key the install seeds.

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

  @staticmethod
  def _read_checker_settings(document: dict) -> dict | None:
    """
    Take the format checker's settings object out of a `package.json` document.

    Args:
      document: A parsed `package.json`, the consumer's or the shipped defaults.

    Returns:
      The settings object, or `None` when the document carries none.
    """
    phase = js_install_phases.Phase3Package
    section = document.get(phase.K_SETTINGS)
    settings = section.get(phase.K_JSCF) if isinstance(section, dict) else None
    return settings if isinstance(settings, dict) else None

  @answer_unreadable
  def run(self) -> Finding:
    """
    Compare the keys of the project's checker settings with those of the shipped defaults; values are not judged.

    Returns:
      Finding with severity PASS, WARN, or FAIL: FAIL when the plugin's own defaults file is unreadable.
    """
    phase = js_install_phases.Phase3Package
    where = f"{PACKAGE_NAME}[\"{phase.K_SETTINGS}\"][\"{phase.K_JSCF}\"]"

    # guard: without the shipped defaults the seeded keys are unknown
    try:
      seeded = self._read_checker_settings(read_json_object(PLUGIN_ROOT / phase.TEMPLATE_REL))
    except (OSError, ValueError) as error:
      return make_finding(Severity.FAIL, f"the plugin's {phase.TEMPLATE_REL} is unreadable: {error} — "
                                         f"{ROUTE_PLUGIN}")

    # guard: defaults that seed no checker settings are a broken plugin tree too
    if seeded is None:
      return make_finding(Severity.FAIL, f"the plugin's {phase.TEMPLATE_REL} seeds no checker settings — "
                                         f"{ROUTE_PLUGIN}")

    # the project's own settings object; a project without one lacks every seeded key
    package = self.consumer_dir / PACKAGE_NAME
    present = self._read_checker_settings(read_consumer_json(package)) if package.is_file() else None
    if present is None:
      return make_finding(Severity.WARN, f"{where} is missing — {ROUTE_INSTALL}")

    # the install adds a key the object lacks and never changes one it carries
    absent = [ key for key in seeded if key not in present ]
    if absent:
      return make_finding(Severity.WARN, f"{where} lacks {absent} — {ROUTE_INSTALL}")
    return make_finding(Severity.PASS, f"{where} carries all {len(seeded)} seeded keys")


# ----------------------------------------------------------------------------------------
class Check22HomeWrappers:
  """
  Observe whether the invoking user's home directory carries the command wrappers the install deploys.

  The wrappers sit outside the repository and belong to one user, so their absence is never a defect of the
  repository: the check answers PASS or INFO and nothing else.

  Attributes:
    HOME_ENV: Environment variable naming the home directory the install deploys into.
    consumer_dir: Absolute path to the consumer repository root; kept for the common check shape, never read.
  """

  HOME_ENV = "HOME"

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Bind the check to the consumer repository it audits.

    Args:
      consumer_dir: Absolute path to the consumer repository root.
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
    phase = js_install_phases.HomeWrappersPhase
    target_dir = Path(os.environ.get(self.HOME_ENV) or Path.home()) / phase.TARGET_REL

    # each wrapper must be there, hold the shipped bytes and be executable to work as a typed command
    problems: list[str] = []
    for template, name in phase.TEMPLATES:
      deployed = self._read_bytes(target_dir / name)
      if deployed is None:
        problems.append(f"{name} is missing")
      elif deployed != self._read_bytes(PLUGIN_ROOT / js_install_phases.TEMPLATES_REL / template):
        problems.append(f"{name} differs from the shipped wrapper")
      elif not os.access(target_dir / name, os.X_OK):
        problems.append(f"{name} is not executable")

    # an observation only: the repository's own `cli/` wrappers work without these
    if problems:
      return make_finding(Severity.INFO, f"per-user wrappers in {target_dir}: {'; '.join(problems)}; they only "
                                         f"shorten `bash ./cli/chk-js` to `chk-js`, and /lazy-js.install deploys "
                                         f"them")
    return make_finding(Severity.PASS, f"per-user wrappers in {target_dir} are current and executable")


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
  "check5": Check5ProjectConfig,
  "check6": Check6InspectSh,
  "check7": Check7Overlay,
  "check8": Check8Scaffold,
  "check9": Check9ClaudeMd,
  "check10": Check10Hook,
  "check11": Check11Modules,
  "check14": Check14WorktreeModules,
  "check16": Check16Expert,
  "check17": Check17AgentModels,
  "check18": Check18Gitignore,
  "check19": Check19EnvSource,
  "check20": Check20Engines,
  "check21": Check21JscfKeys,
  "check22": Check22HomeWrappers,
  "check24": Check24OverlayLinks,
}

# Number of command-line words a call carries: the script, the check name, the consumer directory
ARG_COUNT = 3
# Exit code of a malformed call
USAGE_EXIT = 2


def main() -> int:
  """
  Run the audit check named on the command line and print its finding.

  Returns:
    0 once a check ran, whatever its severity; 2 when the invocation arguments are invalid.
  """
  # guard: a call without a check name and a consumer directory is a usage error
  if len(sys.argv) < ARG_COUNT:
    print(f"usage: {sys.argv[0]} check<N> <consumer_repo_dir>", file = sys.stderr)
    return USAGE_EXIT

  # guard: a name no check answers to is a usage error
  handler = CHECKS.get(sys.argv[1])
  if handler is None:
    print(f"unknown check: {sys.argv[1]!r}; supported: {sorted(CHECKS)}", file = sys.stderr)
    return USAGE_EXIT

  # the finding goes out as one JSON line, whatever its severity
  print(json.dumps(handler(consumer_dir = Path(sys.argv[2]).resolve()).run()))
  return 0


if __name__ == "__main__":
  sys.exit(main())
