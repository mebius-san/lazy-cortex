from __future__ import annotations

import argparse
import importlib.metadata
import re
import sys
import tomllib
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from venv_spec import (  # noqa: E402  # pylint: disable=import-error,wrong-import-position
  Diagnosis,
  Usability,
  VenvSpec,
)


# A `.python-version` pin that names a plain version: one to three numeric components
_PLAIN_PIN = re.compile(r"\d+(?:\.\d+){0,2}")
# The exit code for a venv that does not meet the project's requirements
_UNUSABLE_EXIT = 3


# ----------------------------------------------------------------------------------------
class VenvRequirementCheck:
  """
  The project's declared requirements checked against the distributions installed in the running interpreter.

  Run by a venv's own interpreter, it tells whether that venv can run the checks as it stands.

  Attributes:
    spec: The project's venv requirements.
    installed: The installed distributions by canonical name, the first one found winning.
  """

  def __init__(self, *, spec: VenvSpec) -> None:
    """
    Read the distributions the running interpreter has installed.

    Args:
      spec: The project's venv requirements.
    """
    self.spec: VenvSpec = spec
    self.installed: dict[str, importlib.metadata.Distribution] = self._read_installed()

  def read_usability(self) -> Usability:
    """
    Check every requirement the project declares, and the interpreter, against what is installed.

    Returns:
      The report: each unmet requirement once, in declaration order, and whether the interpreter falls outside
      the Python version the project asks for.
    """

    # Domain(install.reconciliation):
    # # When an environment can run the checks
    # An environment can run the checks when it holds what the project declares, whatever it was set up for:
    # every dependency, every optional extra and every dependency group the setup command installs, the checker
    # tools on top, and an interpreter inside the project's supported Python range and its pinned Python version.
    # A requirement is met by an installed distribution of that name whose version its version range accepts;
    # one limited to other platforms or to other extras is not asked for, and one naming the project itself is
    # left out, since the project's own extras are checked as they are. A requirement that asks for extras of a
    # dependency also needs what those extras add. So an environment set up for a later state of the project, which
    # holds more than an earlier state asks for, still serves the earlier one, and one that lost a distribution by
    # hand is refused even though nothing in the project changed. Nothing is installed or fetched to find out.

    # each unmet item once, in the order the project declares its requirements
    unmet: dict[str, None] = {}
    for text, extra in self._find_all_declared():
      for item in self._read_unmet(text, extra = extra):
        unmet.setdefault(item, None)

    # the interpreter is judged apart from the distributions
    return Usability(unmet = tuple(unmet), interpreter_mismatch = not self._is_interpreter_accepted())

  @staticmethod
  def _read_installed() -> dict[str, importlib.metadata.Distribution]:
    """
    Index the running interpreter's installed distributions by canonical name.

    Returns:
      Each distribution under its canonical name; of two with one name, the one found first.
    """
    installed: dict[str, importlib.metadata.Distribution] = {}
    for dist in importlib.metadata.distributions():
      # guard: a distribution with broken metadata carries no name to be required by
      if not isinstance(name := dist.metadata.get("Name"), str) or not name:
        continue
      installed.setdefault(canonicalize_name(name), dist)
    return installed

  def _find_all_declared(self) -> list[tuple[str, str]]:
    """
    List every requirement the project declares, with the extra under which its environment marker is judged.

    Returns:
      Pairs of the requirement text and the extra name: empty for the dependencies, the groups and the checker
      tools, the extra's own name for an optional extra's requirements.
    """
    project = self.spec.project or {}

    # the project's own dependencies, judged with no extra requested
    declared = [ ( text, "" ) for text in self._filter_strings(project.get("dependencies")) ]

    # every optional extra, since the setup command installs them all, each judged with that extra requested
    if isinstance(extras := project.get("optional-dependencies"), dict):
      for extra, texts in extras.items():
        declared += [ ( text, str(extra) ) for text in self._filter_strings(texts) ]

    # every dependency group with its included groups resolved
    for name in self.spec.group_names():
      declared += [ ( text, "" ) for text in self._resolve_group(name, seen = set()) ]

    # the checker tools ride on top of whatever the project asks for
    return declared + [ ( tool, "" ) for tool in self.spec.TOOLS ]

  @staticmethod
  def _filter_strings(value: object) -> list[str]:
    """
    Keep the string entries of a requirement list read from `pyproject.toml`.

    Args:
      value: The value read, expected to be a list.

    Returns:
      Its string entries in order; empty when the value is not a list.
    """
    # guard: a value that is not a list declares nothing
    if not isinstance(value, list):
      return []
    return [ entry for entry in value if isinstance(entry, str) ]

  def _resolve_group(self, name: str, *, seen: set[str]) -> list[str]:
    """
    Read the requirements of one dependency group, its included groups resolved in place.

    Args:
      name: The group's name as declared or as an inclusion names it.
      seen: Canonical names of the groups already resolved on this walk, extended in place.

    Returns:
      The requirement texts in declaration order; empty for an unknown group or one already resolved.
    """
    # guard: no `[dependency-groups]` table means no group to resolve
    if not isinstance(groups := self.spec.data.get("dependency-groups"), dict):
      return []

    # groups are matched by their canonical names, as an inclusion may spell a name differently
    by_name = { canonicalize_name(str(key)): value for key, value in groups.items() }
    key = canonicalize_name(name)

    # guard: a group already on this walk (an inclusion cycle) or an unknown one adds nothing
    if key in seen or not isinstance(entries := by_name.get(key), list):
      return []
    seen.add(key)

    # plain requirements as they stand, an inclusion replaced by the included group's requirements
    texts: list[str] = []
    for entry in entries:
      if isinstance(entry, str):
        texts.append(entry)
      elif isinstance(entry, dict) and isinstance(include := entry.get("include-group"), str):
        texts += self._resolve_group(include, seen = seen)
    return texts

  def _read_unmet(self, text: str, *, extra: str) -> list[str]:
    """
    Check one declared requirement, and what the extras it asks for add, against the installed distributions.

    Args:
      text: The requirement as declared.
      extra: The extra under which its environment marker is judged; empty for none.

    Returns:
      One line per unmet requirement; empty when it is met or not asked for in this environment.
    """
    # guard: text that is no requirement cannot be met
    try:
      requirement = Requirement(text)
    except InvalidRequirement:
      return [ Diagnosis.UNMET_INVALID.format(requirement = text) ]

    # guard: a requirement limited to another platform or another extra is not asked for here
    if requirement.marker is not None and not requirement.marker.evaluate({ "extra": extra }):
      return []

    # guard: a requirement naming the project itself is met by checking the project's own extras
    if self._is_own_project(requirement):
      return []

    # an unmet requirement says all there is, since what its extras add needs it installed first
    if ( problem := self._read_problem(requirement, text) ) is not None:
      return [ problem ]

    # what the extras it asks for add to the installed distribution
    return [ problem for added, added_text in self._read_extra_requirements(requirement)
             if ( problem := self._read_problem(added, added_text) ) is not None ]

  def _is_own_project(self, requirement: Requirement) -> bool:
    """
    Tell whether a requirement names the project itself.

    Args:
      requirement: The parsed requirement.

    Returns:
      `True` when its name matches the project's `[project].name`.
    """
    name = ( self.spec.project or {} ).get("name")
    return isinstance(name, str) and canonicalize_name(name) == canonicalize_name(requirement.name)

  def _read_problem(self, requirement: Requirement, text: str) -> str | None:
    """
    Check one parsed requirement against the installed distribution of its name.

    Args:
      requirement: The parsed requirement.
      text: The requirement as written, named in the line returned.

    Returns:
      The unmet line, or `None` when an installed distribution meets it.
    """
    dist = self.installed.get(canonicalize_name(requirement.name))

    # guard: nothing installed under that name
    if dist is None:
      return Diagnosis.UNMET_ABSENT.format(requirement = text)

    # a requirement with no version range is met by any installed version
    if not requirement.specifier:
      return None

    # an installed version that cannot be read as one cannot be shown to fall in the range
    try:
      met = requirement.specifier.contains(Version(dist.version), prereleases = True)
    except InvalidVersion:
      met = False
    return None if met else Diagnosis.UNMET_VERSION.format(requirement = text, version = dist.version)

  def _read_extra_requirements(self, requirement: Requirement) -> list[tuple[Requirement, str]]:
    """
    List the requirements that the extras a requirement asks for add to its installed distribution.

    Args:
      requirement: The parsed requirement, already met.

    Returns:
      Each added requirement parsed and as its distribution writes it; empty when it asks for no extra.
    """
    dist = self.installed.get(canonicalize_name(requirement.name))

    # guard: no extra asked for, or nothing installed to read the extras from
    if not requirement.extras or dist is None:
      return []

    # Decision: chose to check only what the extras add directly, not those requirements' own dependencies — the
    # project declares the extras, while the dependencies below them are the installer's to keep consistent.

    # every requirement of the installed distribution that only a requested extra brings
    added: list[tuple[Requirement, str]] = []
    for text in dist.requires or []:
      # guard: a distribution's own unreadable metadata is not the project's requirement
      try:
        candidate = Requirement(text)
      except InvalidRequirement:
        continue

      # a requirement no extra brings, or one only extras not asked for bring, is not added by this request
      if candidate.marker is None or candidate.marker.evaluate({ "extra": "" }):
        continue
      if any(candidate.marker.evaluate({ "extra": name }) for name in requirement.extras):
        added.append(( candidate, text ))
    return added

  def _is_interpreter_accepted(self) -> bool:
    """
    Tell whether the running interpreter fits the project's supported Python range and its pinned version.

    Returns:
      `False` when it falls outside `requires-python` or does not match a plain `.python-version` pin; `True`
      otherwise, including for a range or pin that cannot be read.
    """
    requires = ( self.spec.project or {} ).get("requires-python")

    # the supported range, unless it cannot be read as one
    if isinstance(requires, str):
      try:
        accepted = SpecifierSet(requires)
      except InvalidSpecifier:
        accepted = SpecifierSet()
      running = Version(f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")
      if not accepted.contains(running, prereleases = True):
        return False

    # a plain pin matches by its leading components
    pin = self._read_pin()
    return pin is None or tuple(sys.version_info[:len(pin)]) == pin

  def _read_pin(self) -> tuple[int, ...] | None:
    """
    Read a plain version pinned in `.python-version` beside the project.

    Returns:
      The pin's numeric components, or `None` when no file pins a plain version.
    """
    version_file = self.spec.project_dir / ".python-version"

    # guard: no pin file pins nothing
    if not version_file.is_file():
      return None

    # the first line that is neither blank nor a comment is the pin
    lines = ( line.strip() for line in version_file.read_text(encoding = "utf-8").splitlines() )
    pin = next(( line for line in lines if line and not line.startswith("#") ), "")
    return tuple(int(part) for part in pin.split(".")) if _PLAIN_PIN.fullmatch(pin) else None


def main() -> int:
  """
  Check the running interpreter's installed distributions against a project's requirements.

  Guarantees:
    - The exit code is the verdict: 0 when the venv meets every requirement, 3 when it does not, 1 when the
      project's `pyproject.toml` is unreadable, with the reason on stderr.
    - A well-formed call never exits 2, which the shell reserves for "the venv cannot check itself, fall back to
      the stamp"; only a malformed command line exits 2, as a usage error.
    - On exit 0 and 3, stdout carries exactly one line: the JSON `Usability.to_json()` writes, which
      `Usability.from_json` reads back.

  Notes:
    - Run by the venv's own interpreter, which must be able to import `packaging`.

  Returns:
    0 when the venv meets every requirement, 3 when it does not, 1 when the project's `pyproject.toml` cannot be
    read.
  """

  # Contract:
  # The exit code is the verdict the shell caller reads: 0 when the venv meets every requirement, 3 when it does
  # not, 1 when the project's `pyproject.toml` is unreadable, with the reason on stderr.
  # A well-formed call NEVER exits 2: the shell reserves 2 for "the venv cannot check itself, fall back to the
  # stamp", so a 2 from here would pass every unusable venv on to the stamp check. Only a malformed command line,
  # which the shell never issues, exits 2 as a usage error.

  # Contract:
  # On exit 0 and 3, stdout carries exactly one line: the JSON `Usability.to_json()` writes, which
  # `Usability.from_json` reads back when the diagnosis consumes the report.

  # the command line: the project root
  parser = argparse.ArgumentParser(description = "Check the running interpreter against a project's requirements.")
  parser.add_argument("project_dir", type = Path)
  options = parser.parse_args()

  # guard: an unreadable pyproject.toml must stop the run, never read as one without requirements
  try:
    spec = VenvSpec(project_dir = options.project_dir.resolve())
  except tomllib.TOMLDecodeError as error:
    print(f"[lazy-python] {options.project_dir / 'pyproject.toml'} is not valid TOML: {error}", file = sys.stderr)
    return 1

  # the report on stdout, the verdict in the exit code
  usability = VenvRequirementCheck(spec = spec).read_usability()
  print(usability.to_json())
  return 0 if usability.usable else _UNUSABLE_EXIT


if __name__ == "__main__":
  sys.exit(main())
