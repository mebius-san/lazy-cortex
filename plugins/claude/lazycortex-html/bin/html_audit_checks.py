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
import sys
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
# pylint: disable-next=import-error,wrong-import-position
from html_files import (  # noqa: E402
  CheckSettings,
  CheckSetupError,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_install_phases import (  # noqa: E402
  AGENT_PREFIX,
  AGENT_SUFFIX,
  AGENTS_REL,
  CLI_REL,
  DJLINT_MISSING,
  DJLINT_ON_PATH,
  EXPERT_FIELD_AGENT,
  EXPERT_KEY,
  HOME_BIN_REL,
  HOME_WRAPPER_SOURCE_REL,
  LOCATOR_NAME,
  LOCATOR_SOURCE_REL,
  OVERLAY_HEADER,
  OVERLAYS,
  OVERLAYS_REL,
  PLUGIN_ROOT,
  RULE_SUFFIX,
  RULES_REL,
  RULES_TARGET_REL,
  SETTINGS_EXPERTS,
  SETTINGS_REL,
  WRAPPER_NAME,
  WRAPPER_SOURCE_REL,
  DjlintPhase,
  HomeWrapperPhase,
)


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
  "templates/chk-wrapper.sh",
  "templates/chk-home-wrapper.sh",
  "templates/djlint.toml",
  "templates/djlint-rules.yaml",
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

# The scaffold registry rule of a consumer, the heading its registry block stands under, the fence of that block,
# and the key of this plugin in it.
_SCAFFOLD_RULE_REL = Path(".claude") / "rules" / "lazy-core.scaffold.md"
_REGISTRY_HEADING = "## Registry"
_HEADING_PREFIX = "## "
_FENCE = "```"
_SCAFFOLD_KEY = "lazycortex-html"

# The manifest that declares the plugin's templates, and the key of the templates in it.
_SCAFFOLD_MANIFEST_REL = Path("templates") / "html" / "scaffold.entries.json"
_KEY_TEMPLATES = "templates"

# How the registry block writes a key: the end of a key line, the indentation of a template path, and the quotes a
# key may stand in.
_KEY_END = ":"
_TEMPLATE_INDENT = "  "
_QUOTES = "\"'"

# The home directory as a message names it.
_HOME_LABEL = "~"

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

# Severities of a finding.
_PASS = "PASS"
_INFO = "INFO"
_WARN = "WARN"
_FAIL = "FAIL"

# The message of a rule mirror with nothing wrong.
_MSG_RULES_MIRRORED = "every shipped rule is mirrored byte for byte"

# Keys of a finding.
_KEY_SEVERITY = "severity"
_KEY_MESSAGE = "message"

# Names of the checks.
_CHECK_RULES = "rules"
_CHECK_REFERENCES = "references"
_CHECK_ARTIFACTS = "artifacts"
_CHECK_WRAPPERS = "wrappers"
_CHECK_OVERLAYS = "overlays"
_CHECK_SCAFFOLD = "scaffold"
_CHECK_DJLINT = "djlint"
_CHECK_SETTINGS = "settings"
_CHECK_HOOK = "hook"
_CHECK_EXPERT = "expert"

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
      `FAIL` when a mirror differs from the shipped rule, `WARN` when a mirror is missing, `PASS` otherwise.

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
      return make_finding(_FAIL, f"mirrored rules differ from the shipped ones: {', '.join(drifted)}")
    if missing:
      return make_finding(_WARN, f"rules missing from the mirror: {', '.join(missing)}")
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
      reference nor as a rule, or when a mirrored rule cannot be read as UTF-8 text, naming it and the route to
      re-run `/lazy-html.install`; `PASS` otherwise.

    Raises:
      OSError: If the rules directory cannot be listed.
    """

    # the mirrored rules that belong to this plugin
    rules_dir = self.consumer_dir / RULES_TARGET_REL
    names = [ name for name in sorted(os.listdir(rules_dir)) if name.startswith(_RULE_PREFIX) ] \
      if rules_dir.is_dir() else []

    # guard: nothing to scan
    if not names:
      return make_finding(_WARN, f"no mirrored {_RULE_PREFIX}* rule under {RULES_TARGET_REL.as_posix()} to scan")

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
      return make_finding(_FAIL, f"the mirrored rules name files the plugin lacks: {', '.join(missing)}")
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
      `FAIL` when an artifact is missing, `PASS` otherwise.
    """

    # every required file must be there
    missing = [ rel for rel in ARTIFACTS if not (PLUGIN_ROOT / rel).is_file() ]
    if missing:
      return make_finding(_FAIL, f"the plugin tree lacks: {', '.join(missing)}")
    return make_finding(_PASS, f"all {len(ARTIFACTS)} artifacts are present")


# ----------------------------------------------------------------------------------------
class WrappersCheck:
  """
  Check that the `chk-html` wrapper, the plugin locator and the launcher are deployed and current.

  The wrapper and the locator are looked for in the consumer's `cli/`, the launcher in the home directory.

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
    Inspect the deployed wrapper, locator and launcher.

    Notes:
      - Reads the deployed files and their shipped sources.
      - Looks for the launcher where the install phase writes it, under `HOME` when that variable is set.

    Returns:
      `WARN` when the wrapper, the locator or the launcher under the home directory is missing or differs from
      its shipped source, or the wrapper opens with no shebang; `PASS` otherwise.

    Raises:
      OSError: If a deployed file that is there, or its shipped source, cannot be read.
    """

    # the wrapper must be there, name its interpreter and equal the shipped one
    wrapper = self.consumer_dir / CLI_REL / WRAPPER_NAME
    locator = self.consumer_dir / CLI_REL / LOCATOR_NAME
    cli = CLI_REL.as_posix()
    problems: list[str] = []
    if not wrapper.is_file():
      problems.append(f"{cli}/{WRAPPER_NAME} is missing")
    elif not wrapper.read_bytes().startswith(_SHEBANG):
      problems.append(f"{cli}/{WRAPPER_NAME} opens with no shebang")
    elif wrapper.read_bytes() != (PLUGIN_ROOT / WRAPPER_SOURCE_REL).read_bytes():
      problems.append(f"{cli}/{WRAPPER_NAME} is stale")

    # the locator must be there and equal the shipped one byte for byte
    if not locator.is_file():
      problems.append(f"{cli}/{LOCATOR_NAME} is missing")
    elif locator.read_bytes() != (PLUGIN_ROOT / LOCATOR_SOURCE_REL).read_bytes():
      problems.append(f"{cli}/{LOCATOR_NAME} is stale")

    # the launcher a person types sits where the install phase puts it, and equals the shipped one
    launcher = HomeWrapperPhase(consumer_dir = self.consumer_dir).target_dir / WRAPPER_NAME
    label = f"{_HOME_LABEL}/{HOME_BIN_REL.as_posix()}/{WRAPPER_NAME}"
    if not launcher.is_file():
      problems.append(f"{label} is missing")
    elif launcher.read_bytes() != (PLUGIN_ROOT / HOME_WRAPPER_SOURCE_REL).read_bytes():
      problems.append(f"{label} is stale")

    # any problem is one finding
    if problems:
      return make_finding(_WARN, "; ".join(problems))
    return make_finding(_PASS, f"{WRAPPER_NAME}, {LOCATOR_NAME} and the launcher are deployed and current")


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
      - Reads the overlay files.

    Returns:
      `FAIL` when an overlay cannot be read as UTF-8 text, naming it and the route to fix the file by hand; `WARN`
      when an overlay is missing or opens with another header; `PASS` otherwise.
    """

    # each overlay must be there and open with the header of its topic
    problems: list[str] = []
    for name, topic, _ in OVERLAYS:
      overlay = self.consumer_dir / OVERLAYS_REL / name

      # guard: an overlay that is not there has no header to read
      if not overlay.is_file():
        problems.append(f"{name} is missing")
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
        problems.append(f"{name} does not open with `{OVERLAY_HEADER}{topic}`")

    # any problem is one finding
    if problems:
      return make_finding(_WARN, f"{OVERLAYS_REL.as_posix()}/: {'; '.join(problems)}")
    return make_finding(_PASS, f"all {len(OVERLAYS)} overlays open with their header")


# ----------------------------------------------------------------------------------------
class ScaffoldCheck:
  """
  Check that the consumer's scaffold registry lists every template of the plugin and the files exist.

  The templates the plugin declares are looked for under the plugin's own key of the registry block and as files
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

  def run(self) -> _Finding:
    """
    Compare the templates the plugin declares with the scaffold registry and the files of the consumer.

    Guarantees:
      - Only a template path under the plugin's own key inside the registry block counts: the same path under
        another key, or the key written outside the block, registers nothing.

    Notes:
      - Reads the scaffold registry rule and the plugin's scaffold manifest, and looks for the template files.

    Returns:
      `FAIL` when the plugin's scaffold manifest cannot be read or does not hold `templates` as an object, or when
      the scaffold registry rule cannot be read as UTF-8 text, naming it and the route to fix the file by hand;
      `WARN` when the rule is missing, has no registry block or its registry block carries no key of the plugin,
      the key lacks a template the plugin declares, or a template file is absent from the consumer's tree; `PASS`
      otherwise.
    """

    # Contract:
    # Only a template path under the plugin's own key inside the registry block counts: the same path under
    # another key, or the key written outside the block, registers nothing.

    # the scaffold registry rule of the consumer
    rule = self.consumer_dir / _SCAFFOLD_RULE_REL
    rule_name = _SCAFFOLD_RULE_REL.as_posix()

    # guard: with no scaffold rule nothing registers the templates
    if not rule.is_file():
      return make_finding(_WARN, f"{rule_name} is missing")

    # the templates the plugin declares; a manifest that cannot be read is a broken plugin tree
    manifest_name = _SCAFFOLD_MANIFEST_REL.as_posix()
    try:
      declared = json.loads((PLUGIN_ROOT / _SCAFFOLD_MANIFEST_REL).read_text(encoding = _ENCODING))[_KEY_TEMPLATES]
    except (OSError, ValueError, KeyError, TypeError) as error:
      return make_finding(_FAIL, f"the plugin's {manifest_name} cannot be read: {error}")

    # guard: the manifest keys its templates by their paths
    if not isinstance(declared, dict):
      return make_finding(_FAIL, f"the plugin's {manifest_name} does not hold `{_KEY_TEMPLATES}` as an object keyed "
                                 f"by template path")

    # the registry rule holds the operator's own entries beside the plugins', so one that cannot be read is
    # repaired by hand
    try:
      text = rule.read_text(encoding = _ENCODING)
    except (OSError, UnicodeError) as error:
      return make_finding(_FAIL, f"{rule_name} cannot be read as UTF-8 text: {error}; {_ROUTE_BY_HAND}")

    # guard: the registry block carries the key of the plugin
    if (listed := self.find_templates(text)) is None:
      return make_finding(_WARN, f"the registry block of {rule_name} carries no `{_SCAFFOLD_KEY}` key")

    # every declared template stands under the key
    if (unlisted := [ template for template in declared if template not in listed ]):
      return make_finding(_WARN, f"`{_SCAFFOLD_KEY}` in {rule_name} lacks: {', '.join(unlisted)}")

    # every declared template is a file of the consumer
    if (absent := [ template for template in declared if not (self.consumer_dir / template).is_file() ]):
      return make_finding(_WARN, f"template files missing from the repository: {', '.join(absent)}")
    return make_finding(_PASS, f"all {len(declared)} templates are registered under `{_SCAFFOLD_KEY}` and in place")

  @staticmethod
  def find_templates(text: str) -> set[str] | None:
    """
    Find the template paths the registry block lists under the key of the plugin.

    Args:
      text: Text of the scaffold registry rule.

    Returns:
      The template paths under the plugin's key, an empty set when the key lists none, or None when the rule has
      no registry block or the block has no such key.
    """

    # the lines of the fenced block that follows the registry heading, up to the next heading
    block: list[str] = []
    in_section = False
    in_block = False
    for line in text.splitlines():
      if in_block:
        # guard: the closing fence ends the block
        if line.startswith(_FENCE):
          break
        block.append(line)
      elif in_section and line.startswith(_FENCE):
        in_block = True
      elif line.startswith(_HEADING_PREFIX):
        in_section = line.strip() == _REGISTRY_HEADING

    # the template paths are the keys one level under the key of the plugin
    templates: set[str] | None = None
    for line in block:
      key = line.split(_KEY_END + " ")[0].rstrip().removesuffix(_KEY_END).strip().strip(_QUOTES)

      # a line in the first column opens a key: the plugin's own starts the listing, any other ends it
      if line[:1].strip():
        # guard: the listing of the plugin's key is over
        if templates is not None:
          break
        templates = set() if key == _SCAFFOLD_KEY else None
      elif templates is not None and line.startswith(_TEMPLATE_INDENT) and line[len(_TEMPLATE_INDENT):][:1].strip() \
          and line.rstrip().endswith(_KEY_END):
        templates.add(key)
    return templates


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
      `uvx`, `WARN` when neither is on `PATH`.
    """

    # how the pinned linter would run on this machine
    state = DjlintPhase.probe_state()

    # nothing can run the linter, so the `djl` phase would stop
    if state == DJLINT_MISSING:
      return make_finding(_WARN, f"neither a `djlint` at {DJLINT_VERSION} nor `uvx` is on PATH")

    # the linter runs from PATH, or through the runner that fetches it on demand
    if state == DJLINT_ON_PATH:
      return make_finding(_PASS, f"`djlint` {DJLINT_VERSION} is on PATH")
    return make_finding(_INFO, f"no `djlint` at {DJLINT_VERSION} is on PATH; the linter runs through `uvx`")


# ----------------------------------------------------------------------------------------
class SettingsCheck:
  """
  Check that the settings of the markup runner in the consumer's settings file can be read by the runner.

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
      `FAIL` when the runner would refuse the settings, with the reason the runner gives, `PASS` otherwise.
    """

    # the runner's own reader decides, so the check and the runner never disagree
    try:
      CheckSettings.load(self.consumer_dir)
    # settings the runner refuses stop every run of it
    except CheckSetupError as error:
      return make_finding(_FAIL, str(error))
    return make_finding(_PASS, f"the runner reads its settings in {SETTINGS_REL.as_posix()}")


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
      `PASS` otherwise.

    Raises:
      OSError: If the manifest is there but cannot be read.
    """

    # the manifest the plugin's hooks are registered from
    manifest = PLUGIN_ROOT / _HOOK_MANIFEST_REL

    # guard: with no manifest no hook is registered
    if not manifest.is_file():
      return make_finding(_WARN, f"{_HOOK_MANIFEST_REL.as_posix()} is missing from the plugin tree")

    # a manifest that does not parse loads none of the plugin's hooks
    try:
      data = json.loads(manifest.read_text(encoding = _ENCODING))
    except ValueError as error:
      return make_finding(_FAIL, f"{_HOOK_MANIFEST_REL.as_posix()} is not valid JSON: {error}")

    # the hook is there when a command of the event names the script
    if any(_HOOK_SCRIPT in command for command in self._list_commands(data)):
      return make_finding(_PASS, f"{_HOOK_MANIFEST_REL.as_posix()} declares the {_HOOK_EVENT} hook {_HOOK_SCRIPT}")
    return make_finding(_WARN, f"{_HOOK_MANIFEST_REL.as_posix()} has no {_HOOK_EVENT} entry for {_HOOK_SCRIPT}")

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
class ExpertCheck:
  """
  Check that the reviewer expert is registered in the consumer's settings and runs an agent the plugin ships.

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
    Look up the expert entry and the agent it names.

    Notes:
      - Reads the settings file and looks for the agent file in the plugin tree.

    Returns:
      `WARN` when the settings file cannot be read or registers no such expert, `FAIL` when the entry names no
      agent the plugin ships, `PASS` otherwise.
    """

    # the settings file that registers experts
    path = self.consumer_dir / SETTINGS_REL

    # settings that cannot be read register nothing that can be verified
    try:
      data: _Json = json.loads(path.read_text(encoding = _ENCODING)) if path.is_file() else {}
    except (OSError, ValueError) as error:
      return make_finding(_WARN, f"{SETTINGS_REL.as_posix()} cannot be read, `{EXPERT_KEY}` is unverified: {error}")

    # the experts the settings register, when the file is shaped as one
    experts = data.get(SETTINGS_EXPERTS) if isinstance(data, dict) else None

    # guard: the expert is not registered
    if not isinstance(experts, dict) or EXPERT_KEY not in experts:
      return make_finding(_WARN, f"{SETTINGS_REL.as_posix()} registers no `{EXPERT_KEY}` expert")

    # the agent the entry names, when the entry is shaped as one
    entry = experts[EXPERT_KEY]
    agent = entry.get(EXPERT_FIELD_AGENT) if isinstance(entry, dict) else None

    # an entry that names no agent of the plugin resolves to nothing at dispatch
    if not isinstance(agent, str) or not agent.startswith(AGENT_PREFIX) \
        or not (PLUGIN_ROOT / AGENTS_REL / (agent.removeprefix(AGENT_PREFIX) + AGENT_SUFFIX)).is_file():
      return make_finding(_FAIL, f"`{EXPERT_KEY}` names no agent the plugin ships: {agent!r}")
    return make_finding(_PASS, f"`{EXPERT_KEY}` is registered and runs {agent}")


def main(argv: list[str]) -> int:
  """
  Run one named audit check against a consumer repository.

  Notes:
    - Prints exactly one JSON line with the finding to standard output for a known check, a `FAIL` finding when
      the check meets a file it cannot read included; prints a usage line to standard error on a wrong command line.

  Args:
    argv: Command-line arguments, without the program name: the check and the repository root.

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
    _CHECK_DJLINT: DjlintCheck,
    _CHECK_SETTINGS: SettingsCheck,
    _CHECK_HOOK: HookCheck,
    _CHECK_EXPERT: ExpertCheck,
  }

  # guard: the command line names a known check and a repository root
  if len(argv) != _ARG_COUNT or argv[0] not in checks:
    sys.stderr.write(f"usage: html_audit_checks.py <{'|'.join(checks)}> <repo-root>\n")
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
