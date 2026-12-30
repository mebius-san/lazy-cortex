#!/usr/bin/env python3
"""
Audit checks of the lazycortex-html plugin.

CLI: `html_audit_checks.py <check> <repo-root>` runs one named check against a consumer repository and prints one
JSON line with its severity and message. Every check is read-only.
"""

from __future__ import annotations

from typing import Protocol, TypeAlias

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from djl import DJLINT_VERSION  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import html_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_files import (  # noqa: E402
  PROJECT_FILE,
  TABLE_LANGUAGE,
  TABLE_TOOL,
  CheckSettings,
  CheckSetupError,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_install_phases import (  # noqa: E402
  CLI_REL,
  DJLINT_MISSING,
  DJLINT_ON_PATH,
  EXPERT_KEY,
  HOME_BIN_REL,
  HOME_WRAPPER_SOURCE_REL,
  LOCATOR_REL,
  LOCATOR_SOURCE_REL,
  OVERLAY_HEADER,
  OVERLAYS,
  OVERLAYS_REL,
  PLUGIN_ROOT,
  PROJECT_DEFAULTS_REL,
  RULE_SUFFIX,
  RULES_REL,
  RULES_TARGET_REL,
  SETTINGS_EXPERTS,
  SETTINGS_REL,
  WRAPPER_NAME,
  DjlintPhase,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_install_phases import EXPERT_MANAGED  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_overlay_stubs import OverlayStubError, StubRewriter  # noqa: E402


# One finding of a check: its severity and its message.
_Finding = dict[str, str]

# A value of a JSON file.
_Json: TypeAlias = dict | list | str | float | bool | None

# The artifacts the plugin tree must carry, relative to the plugin root.
ARTIFACTS = (
  ".claude-plugin/plugin.json",
  ".claude-plugin/overview.md",
  "rules/lazy-html.style.md",
  "rules/lazy-html.comments.md",
  "agents/lazy-html.code-reviewer.md",
  "agents/lazy-html.domain-writer.md",
  "agents/lazy-html.contract-writer.md",
  "hooks/hooks.json",
  "hooks/lazy-html.check-style.sh",
  "references/lazy-html.guidelines-index.md",
  "references/lazy-html.markup-guidelines.md",
  "references/lazy-html.css-guidelines.md",
  "references/lazy-html.comment-guidelines.md",
  "references/lazy-html.checking-guidelines.md",
  "bin/lazycortex-html",
  "bin/chk",
  "bin/_job_cache.sh",
  "bin/hcf.py",
  "bin/djl.py",
  "bin/html_blocks.py",
  "bin/html_markup.py",
  "bin/html_files.py",
  "bin/html_findings.py",
  "bin/html_locator.py",
  "bin/html_install_phases.py",
  "bin/html_audit_checks.py",
  "bin/html_review.py",
  "bin/html_check_style_hook.py",
  "bin/html_changed_files.py",
  "bin/html_settings_drop.py",
  "bin/html_overlay_stubs.py",
  "bin/html_project_file.py",
  "bin/html_spec_catalog.py",
  "bin/html_atomic_write.py",
  "templates/chk-wrapper.sh",
  "templates/chk-home-wrapper.sh",
  "templates/djlint.toml",
  "templates/djlint-rules.yaml",
  "templates/project-defaults.toml",
  "templates/html/markup-template.html",
  "templates/html/jinja-template.html",
  "templates/html/fragment-template.html",
  "templates/html/stylesheet-template.css",
  "templates/html/scaffold.entries.json",
  "skills/lazy-html.install/SKILL.md",
  "skills/lazy-html.audit/SKILL.md",
  "skills/lazy-html.check-style/SKILL.md",
  "commands/lazy-html.help.md",
)

# Where the plugin keeps its references, and the name of a plugin file as a rule writes it, with or without a
# directory in front.
_REFERENCES_REL = Path("references")
_REFERENCE_RE = re.compile(r"(?<![\w.-])lazy-html\.[a-z0-9-]+\.md")

# The mirrored rules that belong to this plugin.
_RULE_PREFIX = "lazy-html."

# The first characters of a script that names its interpreter.
_SHEBANG = b"#!"

# The scaffold registry file of a consumer, as the core plugin names it, and the key of this plugin in it.
_SCAFFOLD_REGISTRY_REL = Path(".claude") / "scaffold.registry.json"
_SCAFFOLD_KEY = "lazycortex-html"

# The manifest that declares the plugin's templates, and the key of the templates in it.
_SCAFFOLD_MANIFEST_REL = Path("templates") / "html" / "scaffold.entries.json"
_KEY_TEMPLATES = "templates"

# A bin-path placeholder a wrapper template once carried, which a deployed wrapper must not hold.
_PLACEHOLDER_RE = re.compile(r"\{\{[A-Z_]+_BIN_PATH\}\}")

# The hook manifest of the plugin, the event its hook answers, and the script the hook runs.
_HOOK_MANIFEST_REL = Path("hooks") / "hooks.json"
_HOOK_EVENT = "PostToolUse"
_HOOK_SCRIPT = "lazy-html.check-style.sh"

# Keys of the hook manifest.
_KEY_HOOKS = "hooks"
_KEY_COMMAND = "command"

# Encoding of the files a check reads as text.
_ENCODING = "utf-8"

# Repair routes of a file a check cannot read: one the install writes, and one that holds the operator's own text.
_ROUTE_REINSTALL = "re-run `/lazy-html.install`"
_ROUTE_BY_HAND = "fix the file by hand"

# The share of the overlays, as a fraction, from which bad overlays fail the check instead of warning: three
# quarters, as in the other language plugins.
_BAD_SHARE_NUMERATOR = 3
_BAD_SHARE_DENOMINATOR = 4

# Repair routes that close a message: run the install, and repair the plugin tree.
_ROUTE_INSTALL = "run /lazy-html.install"
_ROUTE_PLUGIN = "update or reinstall the lazycortex-html plugin"

# Repair routes of a single finding: an overlay header restored by hand, an overlay stub of an earlier install
# rewritten by the migration, a settings key corrected by hand, a rule that names a file the plugin lacks, a linter
# that only runs through `uvx`, a machine with no way to run it, and a core plugin that cannot answer.
_ROUTE_HEADER = "restore the header by hand, the body stays"
_ROUTE_MIGRATE = "run `/lazy-core.migrate`"
_ROUTE_SETTINGS_KEY = f"correct that key in {PROJECT_FILE} by hand"
_ROUTE_DANGLING = f"{_ROUTE_REINSTALL} when the mirror is stale, else {_ROUTE_PLUGIN}"
_ROUTE_DJLINT_PATH = (f"{_ROUTE_REINSTALL}, which installs it, and put the directory `uv tool dir --bin` prints "
                      f"on PATH")
_ROUTE_DJLINT_MISSING = f"install `uv`, then {_ROUTE_REINSTALL}"
_ROUTE_CORE = f"install or enable the lazycortex-core plugin, then {_ROUTE_INSTALL}"

# Repair routes of the overlay links: a marker that leads nowhere, and a file whose links could not be judged.
_ROUTE_MARKER = ("fix the marker in the overlay by hand: name one heading of the canon, with its enclosing headings "
                 "as `A > B` when the canon repeats it")
_ROUTE_UNREAD = f"{_ROUTE_BY_HAND} when it is the project's, else {_ROUTE_PLUGIN}"

# The consumer settings files: the tracked one and its local overlay.
_SETTINGS_LOCAL_REL = Path(".claude") / "lazy.settings.local.json"

# The core plugin, the path of its command line inside its root, and the verb that tells the agents without a tier.
_PLUGIN = "lazycortex-html"
_CORE_PLUGIN = "lazycortex-core"
_CORE_CLI_REL = Path("bin") / "lazycortex-core"
_DISCOVER_VERB = "agent-discover"

# Seconds a started core verb may run before the check reads it as failed to answer
SUBPROCESS_TIMEOUT = 30

# The core verb that prints the scaffold registry of a repository, the keys of its answer, and the status word of a
# registry file the verb could not read.
_LIST_ARGV = ( "scaffold", "list", "--scope", "project", "--cwd" )
_KEY_STATUS = "status"
_KEY_REGISTRY = "registry"
_KEY_REASON = "message"
_STATUS_ERROR = "error"

# Keys of the answer of the discovery verb and of one agent record in it.
_KEY_AGENTS = "agents"
_KEY_MISSING = "missing"
_KEY_AGENT_PLUGIN = "plugin"
_KEY_DISPATCH = "dispatch"

# The core verb that finds the stale links of a plugin's overlays, its option naming the plugin, the keys of its
# answer and of one stale link in it.
_LINKS_VERB = "guidelines-overlay-check"
_LINKS_PLUGIN_OPTION = "--plugin"
_KEY_STALE = "stale"
_KEY_WARNINGS = "warnings"
_KEY_OVERLAY = "overlay"
_KEY_HEADING = "heading"
_KEY_NAMES = "names"
_KEY_CANON = "canon"

# Severities of a finding.
_PASS = "PASS"
_INFO = "INFO"
_WARN = "WARN"
_FAIL = "FAIL"

# The message of a rule mirror with nothing wrong.
_MSG_RULES_MIRRORED = "every shipped rule is mirrored byte for byte"

# The message of overlays whose every link leads to one canon heading.
_MSG_LINKS_CLEAN = "no `overrides` link of the project's overlays is stale"

# Keys of a finding.
_KEY_SEVERITY = "severity"
_KEY_MESSAGE = "message"

# Names of the checks, `check<N>`: a check every language plugin shares carries the number it has in all of them,
# a check of this plugin alone a number no other one uses.
_CHECK_RULES = "check1"
_CHECK_REFERENCES = "check2"
_CHECK_ARTIFACTS = "check3"
_CHECK_WRAPPERS = "check4"
_CHECK_OVERLAYS = "check7"
_CHECK_SCAFFOLD = "check8"
_CHECK_HOOK = "check10"
_CHECK_DJLINT = "check12"
_CHECK_EXPERT = "check16"
_CHECK_AGENT_MODELS = "check17"
_CHECK_SEEDED = "check21"
_CHECK_HOME_WRAPPERS = "check22"
_CHECK_SETTINGS = "check23"
_CHECK_LINKS = "check24"

# The usage line of a command line that names no check or no repository root.
_MSG_USAGE = "usage: html_audit_checks.py check<N> <consumer_repo_dir>\n"

# Exit codes: a check that ran, and a wrong command line.
_EXIT_OK = 0
_EXIT_USAGE = 2

# How many arguments the command line takes: the check and the repository root.
_ARG_COUNT = 2


def make_finding(severity: str, message: str) -> _Finding:
  """
  Build the finding of a check.

  Args:
    severity: Severity of the finding.
    message: What is wrong, or what was verified.

  Returns:
    The finding in the shape every check prints.
  """

  return { _KEY_SEVERITY: severity, _KEY_MESSAGE: message }


# ----------------------------------------------------------------------------------------
class _AuditCheck(Protocol):
  """
  Protocol for one audit check.

  Inspects a consumer repository and gives one finding, writing nothing.
  """

  # waiver: Protocol type-stubs (`...` body) need no docstring; adding one re-trips pcf D1.
  # pylint: disable=missing-function-docstring  # Protocol type-stubs carry no docstrings

  def __init__(self, *, consumer_dir: Path) -> None: ...

  def run(self) -> _Finding: ...


# ----------------------------------------------------------------------------------------
class RulesCheck:
  """
  Check that every rule the plugin ships is mirrored, byte for byte, in the consumer's `.claude/rules/`.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository whose mirrors are compared
    self.consumer_dir: Path = consumer_dir

  def run(self) -> _Finding:
    """
    Compare each shipped rule with its mirror.

    Notes:
      - Reads the shipped rules and their mirrors.

    Returns:
      `FAIL` when a mirror differs from the shipped rule, `WARN` when a mirror is missing, `PASS` otherwise. Each
      non-PASS finding ends with its repair route.

    Raises:
      OSError: If the shipped rules or a mirror cannot be read.
    """

    # sort every shipped rule into absent, drifted, or matching
    missing: list[str] = []
    drifted: list[str] = []
    for name in sorted(os.listdir(PLUGIN_ROOT / RULES_REL)):
      # guard: only rule files are mirrored
      if not name.endswith(RULE_SUFFIX):
        continue
      target = self.consumer_dir / RULES_TARGET_REL / name
      if not target.is_file():
        missing.append(name)
      elif target.read_bytes() != (PLUGIN_ROOT / RULES_REL / name).read_bytes():
        drifted.append(name)

    # drift outranks absence
    if drifted:
      return make_finding(_FAIL, f"mirrored rules differ from the shipped ones: {', '.join(drifted)} — "
                                 f"{_ROUTE_REINSTALL}")
    if missing:
      return make_finding(_WARN, f"rules missing from the mirror: {', '.join(missing)} — {_ROUTE_REINSTALL}")
    return make_finding(_PASS, _MSG_RULES_MIRRORED)


# ----------------------------------------------------------------------------------------
class ReferencesCheck:
  """
  Check that every reference the mirrored rules name exists in the plugin.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository whose mirrored rules are scanned
    self.consumer_dir: Path = consumer_dir

  def run(self) -> _Finding:
    """
    Verify that every plugin file the mirrored rules name is shipped by the plugin.

    Notes:
      - Reads the mirrored rules and looks for the files they name in the plugin tree.

    Returns:
      `WARN` when no mirrored rule is there to scan; `FAIL` when a rule names a file the plugin ships neither as a
      reference nor as a rule, or when a mirrored rule cannot be read as UTF-8 text, naming it; `PASS` otherwise.
      Each non-PASS finding ends with its repair route.

    Raises:
      OSError: If the rules directory cannot be listed.
    """

    # the mirrored rules that belong to this plugin
    rules_dir = self.consumer_dir / RULES_TARGET_REL
    names = [ name for name in sorted(os.listdir(rules_dir)) if name.startswith(_RULE_PREFIX) ] \
      if rules_dir.is_dir() else []

    # guard: nothing to scan
    if not names:
      return make_finding(_WARN, f"no mirrored {_RULE_PREFIX}* rule under {RULES_TARGET_REL.as_posix()} to scan — "
                                 f"{_ROUTE_REINSTALL}")

    # every plugin file the rules name; a mirror that cannot be read as text is replaced by a re-install
    cited: set[str] = set()
    for name in names:
      try:
        cited.update(_REFERENCE_RE.findall((rules_dir / name).read_text(encoding = _ENCODING)))
      except (OSError, UnicodeError) as error:
        return make_finding(_FAIL, f"{(RULES_TARGET_REL / name).as_posix()} cannot be read as UTF-8 text: {error}; "
                                   f"{_ROUTE_REINSTALL}")

    # those among them the plugin ships neither as a reference nor as a rule
    missing = sorted(
      name for name in cited
      if not (PLUGIN_ROOT / _REFERENCES_REL / name).is_file() and not (PLUGIN_ROOT / RULES_REL / name).is_file()
    )
    if missing:
      return make_finding(_FAIL, f"the mirrored rules name files the plugin lacks: {', '.join(missing)} — "
                                 f"{_ROUTE_DANGLING}")
    return make_finding(_PASS, f"all {len(cited)} files the mirrored rules name resolve")


# ----------------------------------------------------------------------------------------
class ArtifactsCheck:
  """
  Check that the plugin tree carries every artifact the markup surface needs.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check.

    Args:
      consumer_dir: Root of the consumer repository, which the check does not depend on.
    """

    # the check looks at the plugin tree, not at the repository
    self.consumer_dir: Path = consumer_dir

  def run(self) -> _Finding:
    """
    Look for every required artifact in the plugin tree.

    Returns:
      `FAIL` when an artifact is missing, `PASS` otherwise. A `FAIL` finding ends with its repair route.
    """

    # every required file must be there
    missing = [ rel for rel in ARTIFACTS if not (PLUGIN_ROOT / rel).is_file() ]
    if missing:
      return make_finding(_FAIL, f"the plugin tree lacks: {', '.join(missing)} — {_ROUTE_PLUGIN}")
    return make_finding(_PASS, f"all {len(ARTIFACTS)} artifacts are present")


# ----------------------------------------------------------------------------------------
class WrappersCheck:
  """
  Check that the `chk-html` wrapper is deployed, opens with a shebang and carries no unsubstituted placeholder, and
  that the plugin locator it runs is deployed beside it and current.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository whose `cli/` is inspected
    self.consumer_dir: Path = consumer_dir

  def run(self) -> _Finding:
    """
    Inspect the deployed wrapper and locator.

    Notes:
      - Reads the deployed files and the shipped locator.

    Returns:
      `FAIL` when the wrapper still carries a bin-path placeholder; `WARN` when the wrapper is missing or opens
      with no shebang, or the locator is missing or differs from the shipped one; `PASS` otherwise. Each non-PASS
      finding ends with its repair route.

    Raises:
      OSError: If a deployed file that is there, or the shipped locator, cannot be read.
    """

    # the wrapper must be there and name its interpreter; a leftover placeholder breaks it
    wrapper = self.consumer_dir / CLI_REL / WRAPPER_NAME
    missing: list[str] = []
    broken: list[str] = []
    if not wrapper.is_file():
      missing.append(WRAPPER_NAME)
    elif not wrapper.read_bytes().startswith(_SHEBANG):
      missing.append(f"{WRAPPER_NAME} (no shebang)")
    elif _PLACEHOLDER_RE.search(wrapper.read_text(encoding = _ENCODING)):
      broken.append(WRAPPER_NAME)

    # a broken wrapper outranks a missing one
    if broken:
      return make_finding(_FAIL, f"wrappers contain unsubstituted placeholders: {broken} — {_ROUTE_REINSTALL}")
    if missing:
      return make_finding(_WARN, f"wrappers missing or no shebang: {missing} — {_ROUTE_REINSTALL}")

    # the locator the wrapper runs, deployed in `cortex/` beside it and equal to the shipped one byte for byte
    locator = self.consumer_dir / CLI_REL / LOCATOR_REL
    locator_rel = ( CLI_REL / LOCATOR_REL ).as_posix()
    if not locator.is_file():
      return make_finding(_WARN, f"{locator_rel} is missing — {_ROUTE_REINSTALL}")
    if locator.read_bytes() != (PLUGIN_ROOT / LOCATOR_SOURCE_REL).read_bytes():
      return make_finding(_WARN, f"{locator_rel} is stale against the plugin's locator — {_ROUTE_REINSTALL}")
    return make_finding(_PASS, f"all wrappers deployed, shebang-led, and substituted; {locator_rel} current")


# ----------------------------------------------------------------------------------------
class OverlaysCheck:
  """
  Check that every overlay guideline of the consumer exists and opens with its header.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository whose overlays are inspected
    self.consumer_dir: Path = consumer_dir

  def run(self) -> _Finding:
    """
    Inspect the first non-empty line of each overlay.

    Notes:
      - Reads the overlay files, also to recognise a stub an earlier install wrote.

    Returns:
      `FAIL` when an overlay cannot be read as UTF-8 text, or when at least three quarters of the overlays are
      missing or open with another header; `WARN` when fewer are; `PASS` otherwise. Each non-PASS finding ends with
      its repair route, and each overlay named in it carries the route that fits its own defect.
    """

    # the overlays that still hold the stub an earlier install wrote, which the migration rewrites; an overlay that
    # cannot be read is reported by the loop below, so it leaves this set empty
    try:
      old_stubs = { path for path, _stub in StubRewriter(self.consumer_dir).find_all_old() }
    except OverlayStubError:
      old_stubs = set()

    # each overlay must be there and open with the header of its topic
    problems: list[str] = []
    for name, topic, _ in OVERLAYS:
      overlay = self.consumer_dir / OVERLAYS_REL / name

      # guard: an overlay that is not there has no header to read
      if not overlay.is_file():
        problems.append(f"{name} is missing — {_ROUTE_REINSTALL}")
        continue

      # an overlay is the operator's text, so one that cannot be read is repaired by hand
      try:
        lines = overlay.read_text(encoding = _ENCODING).splitlines()
      except (OSError, UnicodeError) as error:
        return make_finding(_FAIL, f"{(OVERLAYS_REL / name).as_posix()} cannot be read as UTF-8 text: {error}; "
                                   f"{_ROUTE_BY_HAND}")

      # the header is the first line that is not empty
      first = next(( line for line in lines if line.strip() ), "")
      if not first.startswith(OVERLAY_HEADER + topic):
        route = _ROUTE_MIGRATE if overlay in old_stubs else _ROUTE_HEADER
        problems.append(f"{name} does not open with `{OVERLAY_HEADER}{topic}` — {route}")

    # guard: at least three quarters of the overlays bad fail, fewer warn
    if problems:
      severity = _FAIL if len(problems) * _BAD_SHARE_DENOMINATOR >= len(OVERLAYS) * _BAD_SHARE_NUMERATOR else _WARN
      return make_finding(severity, f"{OVERLAYS_REL.as_posix()}/: {'; '.join(problems)}")
    return make_finding(_PASS, f"all {len(OVERLAYS)} overlays open with their header")


# ----------------------------------------------------------------------------------------
class ScaffoldCheck:
  """
  Check that the consumer's scaffold registry lists every template of the plugin and the files exist.

  The templates the plugin declares are looked for under the plugin's own key of the registry file and as files
  in the consumer's tree.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository whose scaffold registry is read
    self.consumer_dir: Path = consumer_dir

  def _list_registry(self) -> dict:
    """
    Ask the core plugin for the scaffold registry of the repository.

    Notes:
      - Starts the core plugin's command line.

    Returns:
      The verb's answer.

    Raises:
      CoreVerbError: If the core plugin cannot be located, its verb cannot be started or does not answer in time,
        or its answer is not a JSON object.
    """

    # guard: without the core plugin nobody reads the registry
    try:
      core, _stage = html_locator.plugin_root(_CORE_PLUGIN, self.consumer_dir, sibling_base = PLUGIN_ROOT.parent)
      done = subprocess.run([ sys.executable, str(core / _CORE_CLI_REL), *_LIST_ARGV, str(self.consumer_dir) ],
                            capture_output = True, text = True, check = False, encoding = _ENCODING,
                            timeout = SUBPROCESS_TIMEOUT)
    except (html_locator.PluginNotFoundError, OSError, subprocess.TimeoutExpired) as error:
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

  def run(self) -> _Finding:
    """
    Compare the templates the plugin declares with the scaffold registry and the files of the consumer.

    Guarantees:
      - Only a template path under the plugin's own key of the registry file counts: the same path under another
        key registers nothing.

    Notes:
      - Reads the plugin's scaffold manifest, starts the core plugin's command line, and looks for the template
        files.

    Returns:
      `FAIL` when the plugin's scaffold manifest cannot be read or does not hold `templates` as an object, or when
      the scaffold registry file cannot be read as a registry; `WARN` when the core plugin cannot answer, the
      registry file is missing or carries no key of the plugin, the key lacks a template the plugin declares, or a
      template file is absent from the consumer's tree; `PASS` otherwise. Each non-PASS finding ends with its
      repair route.
    """

    # Contract:
    # Only a template path under the plugin's own key of the registry file counts: the same path under another
    # key registers nothing.

    # the templates the plugin declares; a manifest that cannot be read is a broken plugin tree
    manifest_name = _SCAFFOLD_MANIFEST_REL.as_posix()
    try:
      declared = json.loads((PLUGIN_ROOT / _SCAFFOLD_MANIFEST_REL).read_text(encoding = _ENCODING))[_KEY_TEMPLATES]
    except (OSError, ValueError, KeyError, TypeError) as error:
      return make_finding(_FAIL, f"the plugin's {manifest_name} cannot be read: {error} — {_ROUTE_PLUGIN}")

    # guard: the manifest keys its templates by their paths
    if not isinstance(declared, dict):
      return make_finding(_FAIL, f"the plugin's {manifest_name} does not hold `{_KEY_TEMPLATES}` as an object keyed "
                                 f"by template path — {_ROUTE_PLUGIN}")

    # guard: a core plugin that cannot answer leaves the registry unread, and its reason is told
    registry_name = _SCAFFOLD_REGISTRY_REL.as_posix()
    try:
      answer = self._list_registry()
    except CoreVerbError as error:
      return make_finding(_WARN, f"cannot ask {_CORE_PLUGIN} for the scaffold registry: {error} — {_ROUTE_CORE}")

    # guard: the registry file holds the operator's own entries beside the plugins', so one that cannot be read is
    # repaired by hand
    if answer.get(_KEY_STATUS) == _STATUS_ERROR:
      return make_finding(_FAIL, f"{registry_name} cannot be read as a registry: {answer.get(_KEY_REASON)}; "
                                 f"{_ROUTE_BY_HAND}")

    # what the plugin's own key lists; a repository with no registry file lists nothing
    registry = answer.get(_KEY_REGISTRY)
    listed = registry.get(_SCAFFOLD_KEY) if isinstance(registry, dict) else None

    # guard: the registry carries the key of the plugin
    if not isinstance(listed, dict):
      return make_finding(_WARN, f"{registry_name} carries no `{_SCAFFOLD_KEY}` key — {_ROUTE_REINSTALL}")

    # every declared template stands under the key
    if (unlisted := [ template for template in declared if template not in listed ]):
      return make_finding(_WARN, f"`{_SCAFFOLD_KEY}` in {registry_name} lacks: {', '.join(unlisted)} — "
                                 f"{_ROUTE_REINSTALL}")

    # every declared template is a file of the consumer
    if (absent := [ template for template in declared if not (self.consumer_dir / template).is_file() ]):
      return make_finding(_WARN, f"template files missing from the repository: {', '.join(absent)} — "
                                 f"{_ROUTE_REINSTALL}")
    return make_finding(_PASS, f"all {len(declared)} templates are registered under `{_SCAFFOLD_KEY}` and in place")


# ----------------------------------------------------------------------------------------
class DjlintCheck:
  """
  Check that the pinned djLint can run on this machine.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check.

    Args:
      consumer_dir: Root of the consumer repository, which the probe does not depend on.
    """

    # the probe looks at the machine, not at the repository
    self.consumer_dir: Path = consumer_dir

  def run(self) -> _Finding:
    """
    Probe for the pinned djLint.

    Notes:
      - Runs the probe of the `djl` phase.

    Returns:
      `PASS` when a `djlint` at the pinned version is on `PATH`, `INFO` when the linter is only reachable through
      `uvx`, `WARN` when neither is on `PATH`. Each non-PASS finding ends with its repair route.
    """

    # how the pinned linter would run on this machine
    state = DjlintPhase.probe_state()

    # nothing can run the linter, so the `djl` phase would stop
    if state == DJLINT_MISSING:
      return make_finding(_WARN, f"neither a `djlint` at {DJLINT_VERSION} nor `uvx` is on PATH — "
                                 f"{_ROUTE_DJLINT_MISSING}")

    # the linter runs from PATH, or through the runner that fetches it on demand
    if state == DJLINT_ON_PATH:
      return make_finding(_PASS, f"`djlint` {DJLINT_VERSION} is on PATH")
    return make_finding(_INFO, f"no `djlint` at {DJLINT_VERSION} is on PATH; the linter runs through `uvx` — "
                               f"{_ROUTE_DJLINT_PATH}")


# ----------------------------------------------------------------------------------------
class SettingsCheck:
  """
  Check that the settings of the markup runner in the consumer's project settings file can be read by the runner.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository whose settings are read
    self.consumer_dir: Path = consumer_dir

  def run(self) -> _Finding:
    """
    Read the settings the way the runner reads them.

    Notes:
      - Reads the settings file.

    Returns:
      `FAIL` when the runner would refuse the settings, with the reason the runner gives and the route to repair
      them, `PASS` otherwise.
    """

    # the runner's own reader decides, so the check and the runner never disagree
    try:
      CheckSettings.load(self.consumer_dir)
    # settings the runner refuses stop every run of it
    except CheckSetupError as error:
      # a file that cannot be read as TOML is repaired whole, a key the runner refuses is corrected on its own
      route = _ROUTE_BY_HAND if error.__cause__ is not None else _ROUTE_SETTINGS_KEY
      return make_finding(_FAIL, f"{error} — {route}")
    return make_finding(_PASS, f"the runner reads `[{TABLE_LANGUAGE}.{TABLE_TOOL}]` of {PROJECT_FILE}")


# ----------------------------------------------------------------------------------------
class HookCheck:
  """
  Check that the plugin's hook manifest parses and declares the hook that checks an edited file.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check.

    Args:
      consumer_dir: Root of the consumer repository, which the check does not depend on.
    """

    # the check looks at the plugin tree: the hook is registered from the manifest, not from the repository
    self.consumer_dir: Path = consumer_dir

  def run(self) -> _Finding:
    """
    Look for the hook that runs the check script in the manifest.

    Notes:
      - Reads the hook manifest of the plugin.

    Returns:
      `WARN` when the manifest is missing or declares no such hook, `FAIL` when it is not valid UTF-8 JSON,
      `PASS` otherwise. Each non-PASS finding ends with its repair route.

    Raises:
      OSError: If the manifest is there but cannot be read.
    """

    # the manifest the plugin's hooks are registered from
    manifest = PLUGIN_ROOT / _HOOK_MANIFEST_REL

    # guard: with no manifest no hook is registered
    if not manifest.is_file():
      return make_finding(_WARN, f"{_HOOK_MANIFEST_REL.as_posix()} is missing from the plugin tree — "
                                 f"{_ROUTE_PLUGIN}")

    # a manifest that does not parse loads none of the plugin's hooks
    try:
      data = json.loads(manifest.read_text(encoding = _ENCODING))
    except ValueError as error:
      return make_finding(_FAIL, f"{_HOOK_MANIFEST_REL.as_posix()} is not valid JSON: {error} — {_ROUTE_PLUGIN}")

    # the hook is there when a command of the event names the script
    if any(_HOOK_SCRIPT in command for command in self._list_commands(data)):
      return make_finding(_PASS, f"{_HOOK_MANIFEST_REL.as_posix()} declares the {_HOOK_EVENT} hook {_HOOK_SCRIPT}")
    return make_finding(_WARN, f"{_HOOK_MANIFEST_REL.as_posix()} has no {_HOOK_EVENT} entry for {_HOOK_SCRIPT} — "
                               f"{_ROUTE_PLUGIN}")

  @staticmethod
  def _list_commands(data: _Json) -> list[str]:
    """
    List the commands the manifest declares for the event of the hook.

    Args:
      data: The parsed manifest.

    Returns:
      Every command string of every entry of the event; empty when the manifest has another shape.
    """

    # the entries of the event, when the manifest is shaped as one
    hooks = data.get(_KEY_HOOKS) if isinstance(data, dict) else None
    entries = hooks.get(_HOOK_EVENT) if isinstance(hooks, dict) else None

    # every command of every entry that is shaped as one
    commands: list[str] = []
    for entry in entries if isinstance(entries, list) else []:
      runs = entry.get(_KEY_HOOKS) if isinstance(entry, dict) else None
      commands.extend(
        run[_KEY_COMMAND] for run in ( runs if isinstance(runs, list) else [] )
        if isinstance(run, dict) and isinstance(run.get(_KEY_COMMAND), str)
      )
    return commands


# ----------------------------------------------------------------------------------------
class UnreadableFileError(Exception):
  """
  Error for a file of the consumer a check cannot read; its message names the file and the cause.
  """


def merge_overlay(base: _Json, overlay: _Json) -> _Json:
  """
  Merge a local-overlay value onto a tracked one, as the runtime merges the two settings layers.

  Args:
    base: The tracked value.
    overlay: The local-overlay value laid on top of it.

  Returns:
    The merged value: objects merged key by key, lists with the overlay's new entries appended, any other overlay
    value in place of the tracked one.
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


def read_settings(consumer_dir: Path) -> dict:
  """
  Read the consumer's tracked settings file with its local overlay merged on top.

  Notes:
    - Reads both settings files.

  Args:
    consumer_dir: Root of the consumer repository.

  Returns:
    The effective settings; an empty mapping when neither file exists.

  Raises:
    UnreadableFileError: If a layer exists and cannot be opened, is not UTF-8 text, or is not valid JSON.
  """

  # each layer that is there merges onto what the layers before it gave
  merged: _Json = {}
  for rel in ( SETTINGS_REL, _SETTINGS_LOCAL_REL ):
    path = consumer_dir / rel

    # guard: an absent layer declares nothing
    if not path.is_file():
      continue

    # the layer's content; an empty file reads as an empty object
    try:
      data = json.loads(path.read_text(encoding = _ENCODING) or "{}")
    except (OSError, ValueError) as error:
      raise UnreadableFileError(f"{path} cannot be read: {error}") from error

    # a layer that is a JSON object merges; any other shape declares nothing
    if isinstance(data, dict):
      merged = merge_overlay(merged, data)
  return merged if isinstance(merged, dict) else {}


# ----------------------------------------------------------------------------------------
class ExpertCheck:
  """
  Check that the settings register the code-reviewer expert the install writes, with its install-managed fields
  current.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository whose settings register the expert
    self.consumer_dir: Path = consumer_dir

  def run(self) -> _Finding:
    """
    Compare the registered expert entry with the fields the install phase manages.

    Notes:
      - Reads the settings file and its local overlay.

    Returns:
      `WARN` when the settings cannot be read, register no usable entry, or hold another value in a managed field;
      `PASS` otherwise.
    """

    # the effective settings; a file that cannot be read is the operator's to repair
    try:
      experts = read_settings(self.consumer_dir).get(SETTINGS_EXPERTS)
    except UnreadableFileError as error:
      return make_finding(_WARN, f"{error} — {_ROUTE_BY_HAND}")
    entry = experts.get(EXPERT_KEY) if isinstance(experts, dict) else None

    # guard: no usable entry, so the expert runtime cannot dispatch the reviewer
    if not isinstance(entry, dict):
      return make_finding(_WARN, f"{SETTINGS_REL.as_posix()} registers no usable expert `{EXPERT_KEY}` — "
                                 f"{_ROUTE_INSTALL}")

    # the fields the install owns must hold what it ships; every other field is the operator's
    if (stale := [ field for field, value in EXPERT_MANAGED.items() if entry.get(field) != value ]):
      return make_finding(_WARN, f"expert `{EXPERT_KEY}` in {SETTINGS_REL.as_posix()} holds another value than the "
                                 f"plugin ships in {stale} — {_ROUTE_INSTALL}")
    return make_finding(_PASS, f"expert `{EXPERT_KEY}` is registered with its shipped fields")


# ----------------------------------------------------------------------------------------
class CoreVerbError(Exception):
  """
  Error for a core-plugin verb a check asked and got no usable answer from; its message carries the reason.
  """


def _ask_core_verb(consumer_dir: Path, *verb: str) -> dict:
  """
  Ask a verb of the core plugin about the consumer repository.

  Notes:
    - Starts the core plugin's command line.

  Args:
    consumer_dir: Root of the consumer repository.
    verb: Name of the verb and its options, without the repository.

  Returns:
    The verb's answer.

  Raises:
    CoreVerbError: If the core plugin cannot be located, its verb cannot be started, does not answer in time or
      refuses, or its answer is not a JSON object.
  """

  # guard: without the core plugin nobody can answer
  try:
    core, _stage = html_locator.plugin_root(_CORE_PLUGIN, consumer_dir, sibling_base = PLUGIN_ROOT.parent)
    argv = [ sys.executable, str(core / _CORE_CLI_REL), *verb, "--cwd", str(consumer_dir) ]
    done = subprocess.run(argv, capture_output = True, text = True, check = False, encoding = _ENCODING,
                          timeout = SUBPROCESS_TIMEOUT)
  except (html_locator.PluginNotFoundError, OSError, subprocess.TimeoutExpired) as error:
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


# ----------------------------------------------------------------------------------------
class AgentModelsCheck:
  """
  Check that every agent of the plugin the repository can dispatch has a model tier.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository whose dispatchable agents are asked about
    self.consumer_dir: Path = consumer_dir

  def _discover(self) -> dict:
    """
    Ask the core plugin which agents the repository can dispatch and which of them have no model tier.

    Notes:
      - Starts the core plugin's command line.

    Returns:
      The verb's answer.

    Raises:
      CoreVerbError: If the core plugin cannot be located, its verb cannot be started, does not answer in time or
        refuses, or its answer is not a JSON object.
    """

    # the verb takes no option besides the repository
    return _ask_core_verb(self.consumer_dir, _DISCOVER_VERB)

  def run(self) -> _Finding:
    """
    Report the agents of the plugin that the repository can dispatch and that have no model tier.

    Notes:
      - Starts the core plugin's command line.

    Returns:
      `INFO` when the repository can dispatch no agent of the plugin, `WARN` when one has no tier or the core verb
      cannot answer, `PASS` otherwise. The `WARN` finding ends with its repair route; the `INFO` is an observation
      and carries none.
    """

    # guard: a core verb that cannot answer leaves the question open, and its reason is told
    try:
      answer = self._discover()
    except CoreVerbError as error:
      return make_finding(_WARN, f"cannot ask {_CORE_PLUGIN} which agents lack a model tier: {error} — "
                                 f"{_ROUTE_CORE}")

    # the agents of this plugin the repository can dispatch
    agents = answer.get(_KEY_AGENTS)
    own = sorted(
      str(agent.get(_KEY_DISPATCH)) for agent in ( agents if isinstance(agents, list) else [] )
      if isinstance(agent, dict) and agent.get(_KEY_AGENT_PLUGIN) == _PLUGIN
    )

    # guard: a repository that dispatches none of them needs no tier for them
    if not own:
      return make_finding(_INFO, f"this repository can dispatch no agent of {_PLUGIN} (the plugin is not enabled "
                                 f"for it), so no model tier is needed")

    # the ones no settings layer gives a tier
    missing = answer.get(_KEY_MISSING)
    if (untiered := [ dispatch for dispatch in own if isinstance(missing, list) and dispatch in missing ]):
      return make_finding(_WARN, f"no model tier for {untiered} in agent_models — {_ROUTE_INSTALL}")
    return make_finding(_PASS, f"all {len(own)} dispatchable agents of {_PLUGIN} have a model tier")


# ----------------------------------------------------------------------------------------
class SeededSettingsCheck:
  """
  Check that the project's checker settings table carries every key the install seeds.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository whose project settings file is inspected
    self.consumer_dir: Path = consumer_dir

  @staticmethod
  def _find_table(document: dict) -> dict | None:
    """
    Take the checker settings table out of a parsed settings file.

    Args:
      document: A parsed `project.toml`, the consumer's or the shipped defaults.

    Returns:
      The table, or None when the document carries none.
    """

    # the table of the tool sits inside the table of the language
    language = document.get(TABLE_LANGUAGE)
    table = language.get(TABLE_TOOL) if isinstance(language, dict) else None
    return table if isinstance(table, dict) else None

  def run(self) -> _Finding:
    """
    Compare the keys of the project's checker settings table with those of the shipped defaults.

    Only the presence of each seeded key is judged, never its value.

    Notes:
      - Reads the shipped defaults and the project settings file.

    Returns:
      `FAIL` when the plugin's own defaults are unreadable or seed no table, `WARN` when the project's table or a
      seeded key is missing or the project settings file cannot be read, `PASS` otherwise.
    """

    # where the table stands, as the messages name it
    where = f"{PROJECT_FILE}[{TABLE_LANGUAGE}.{TABLE_TOOL}]"
    defaults = PLUGIN_ROOT / PROJECT_DEFAULTS_REL

    # guard: without the shipped defaults the seeded keys are unknown
    try:
      seeded = self._find_table(tomllib.loads(defaults.read_text(encoding = _ENCODING)))
    except (OSError, ValueError) as error:
      return make_finding(_FAIL, f"the plugin's {PROJECT_DEFAULTS_REL.as_posix()} is unreadable: {error} — "
                                 f"{_ROUTE_PLUGIN}")

    # guard: defaults that seed no table are a broken plugin tree too
    if seeded is None:
      return make_finding(_FAIL, f"the plugin's {PROJECT_DEFAULTS_REL.as_posix()} seeds no checker settings — "
                                 f"{_ROUTE_PLUGIN}")

    # the project's own table; a project without the file or the table lacks every seeded key
    path = self.consumer_dir / PROJECT_FILE
    try:
      present = self._find_table(tomllib.loads(path.read_text(encoding = _ENCODING))) if path.is_file() else None
    except (OSError, ValueError) as error:
      return make_finding(_WARN, f"{path} cannot be read: {error} — {_ROUTE_BY_HAND}")
    if present is None:
      return make_finding(_WARN, f"{where} is missing — {_ROUTE_INSTALL}")

    # the install adds a key the table lacks and never changes one it carries
    if (absent := [ key for key in seeded if key not in present ]):
      return make_finding(_WARN, f"{where} lacks {absent} — {_ROUTE_INSTALL}")
    return make_finding(_PASS, f"{where} carries all {len(seeded)} seeded keys")


# ----------------------------------------------------------------------------------------
class HomeWrappersCheck:
  """
  Observe whether the invoking user's home directory carries the command wrapper the install deploys.

  The wrapper sits outside the repository and belongs to one user, so its absence is never a defect of the
  repository: the check answers `PASS` or `INFO` and nothing else.

  Attributes:
    consumer_dir: Root of the consumer repository; kept for the common check shape, never read.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the wrapper is per user, not per repository
    self.consumer_dir: Path = consumer_dir

  @staticmethod
  def _read_bytes(path: Path) -> bytes | None:
    """
    Read a file's bytes, or nothing when it cannot be read.

    Args:
      path: File to read.

    Returns:
      The bytes, or None for a file that is absent or unreadable.
    """

    # a file that cannot be read is no deployed wrapper
    try:
      return path.read_bytes()
    except OSError:
      return None

  def run(self) -> _Finding:
    """
    Compare the wrapper in the user's command directory with the one the plugin ships.

    Notes:
      - Reads the process environment, the deployed wrapper and the shipped one.

    Returns:
      `PASS` or `INFO`, never higher.
    """

    # the wrapper must be there, hold the shipped bytes and be executable to work as a typed command
    target = Path(os.environ.get("HOME") or Path.home()) / HOME_BIN_REL / WRAPPER_NAME
    deployed = self._read_bytes(target)
    if deployed is None:
      problem = f"{WRAPPER_NAME} is missing"
    elif deployed != self._read_bytes(PLUGIN_ROOT / HOME_WRAPPER_SOURCE_REL):
      problem = f"{WRAPPER_NAME} differs from the shipped wrapper"
    elif not os.access(target, os.X_OK):
      problem = f"{WRAPPER_NAME} is not executable"
    else:
      return make_finding(_PASS, f"per-user wrapper in {target.parent} is current and executable")

    # an observation only: the repository's own `cli/` wrapper works without it
    return make_finding(_INFO, f"per-user wrapper in {target.parent}: {problem}; it only shortens "
                               f"`bash ./cli/chk-html` to `chk-html`, and /lazy-html.install deploys it")


# ----------------------------------------------------------------------------------------
class OverlayLinksCheck:
  """
  Check that every `overrides` link of the project's overlays names exactly one heading of the canon it refines.

  Attributes:
    consumer_dir: Root of the consumer repository.
  """

  def __init__(self, *, consumer_dir: Path) -> None:
    """
    Prepare the check for a consumer repository.

    Args:
      consumer_dir: Root of the consumer repository.
    """

    # the repository whose overlays are asked about
    self.consumer_dir: Path = consumer_dir

  def _find_stale(self) -> tuple[list[dict], list]:
    """
    Ask the core plugin which overlay links do not name exactly one canon heading.

    Notes:
      - Starts the core plugin's command line.

    Returns:
      The stale links, and the problems that kept the verb from judging a link.

    Raises:
      CoreVerbError: If the core plugin gives no answer, or one without the two lists.
    """

    # both lists of the verb's answer
    answer = _ask_core_verb(self.consumer_dir, _LINKS_VERB, _LINKS_PLUGIN_OPTION, _PLUGIN)
    stale, warnings = answer.get(_KEY_STALE), answer.get(_KEY_WARNINGS)

    # guard: an answer of another shape must not read as an answer without a stale link
    if not isinstance(warnings, list) or not isinstance(stale, list) or \
       not all(isinstance(link, dict) for link in stale):
      raise CoreVerbError(f"{_LINKS_VERB} printed no list of stale links")
    return stale, warnings

  def run(self) -> _Finding:
    """
    Report the overlay links that lead to no canon section, or to several.

    Notes:
      - Starts the core plugin's command line.

    Returns:
      `WARN` when a link is stale, a link could not be judged, or the core verb cannot answer; `PASS` otherwise. The
      `WARN` finding ends with its repair route.
    """

    # guard: a core verb that cannot answer leaves the question open, and its reason is told
    try:
      stale, warnings = self._find_stale()
    except CoreVerbError as error:
      return make_finding(_WARN, f"cannot ask {_CORE_PLUGIN} which overlay links are stale: {error} — {_ROUTE_CORE}")

    # a stale link leaves the project's section unpaired with the canon section it changes
    if stale:
      links = "; ".join(
        f"{link.get(_KEY_OVERLAY)}, section `{link.get(_KEY_HEADING)}`, names `{link.get(_KEY_NAMES)}` of "
        f"{link.get(_KEY_CANON)}" for link in stale
      )
      return make_finding(_WARN, f"`overrides` markers that do not name exactly one canon heading: {links} — "
                                 f"{_ROUTE_MARKER}")

    # a file or a plugin the verb could not use leaves its links unjudged
    if warnings:
      return make_finding(_WARN, f"not every overlay link could be checked: "
                                 f"{'; '.join(str(warning) for warning in warnings)} — {_ROUTE_UNREAD}")
    return make_finding(_PASS, _MSG_LINKS_CLEAN)


def main(argv: list[str]) -> int:
  """
  Run one named audit check against a consumer repository.

  Notes:
    - Prints exactly one JSON line with the finding to standard output for a known check; a file the check cannot
      read gives a `FAIL` finding on that line.
    - Prints a usage line to standard error on a wrong command line.

  Args:
    argv: Command-line arguments, without the program name: the check and the repository root; later arguments
      are ignored.

  Returns:
    0 for a known check, whatever the severity of its finding; 2 on a wrong command line or an unknown check.
  """

  # every check the audit skill may run
  checks: dict[str, type[_AuditCheck]] = {
    _CHECK_RULES: RulesCheck,
    _CHECK_REFERENCES: ReferencesCheck,
    _CHECK_ARTIFACTS: ArtifactsCheck,
    _CHECK_WRAPPERS: WrappersCheck,
    _CHECK_OVERLAYS: OverlaysCheck,
    _CHECK_SCAFFOLD: ScaffoldCheck,
    _CHECK_HOOK: HookCheck,
    _CHECK_DJLINT: DjlintCheck,
    _CHECK_EXPERT: ExpertCheck,
    _CHECK_AGENT_MODELS: AgentModelsCheck,
    _CHECK_SEEDED: SeededSettingsCheck,
    _CHECK_HOME_WRAPPERS: HomeWrappersCheck,
    _CHECK_SETTINGS: SettingsCheck,
    _CHECK_LINKS: OverlayLinksCheck,
  }

  # guard: the command line names a check and a repository root
  if len(argv) < _ARG_COUNT:
    sys.stderr.write(_MSG_USAGE)
    return _EXIT_USAGE

  # guard: an unknown check is a usage error, not a check to run
  if argv[0] not in checks:
    sys.stderr.write(f"unknown check: {argv[0]!r}; supported: {sorted(checks)}\n")
    return _EXIT_USAGE

  # a file the check cannot read is a finding of its own, never a crash that leaves the audit without a line
  try:
    finding = checks[argv[0]](consumer_dir = Path(argv[1]).resolve()).run()
  except (OSError, UnicodeError) as error:
    finding = make_finding(_FAIL, f"the `{argv[0]}` check cannot read a file it inspects: {error}; "
                                  f"{_ROUTE_REINSTALL}, or {_ROUTE_BY_HAND} when it is the operator's")

  # the severity travels in the payload; the exit code only says the check ran
  print(json.dumps(finding))
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
