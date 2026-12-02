from __future__ import annotations

import argparse
import dataclasses
import enum
import json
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
from modules_spec import (  # noqa: E402  # pylint: disable=import-error,wrong-import-position
  DEPENDENCY_FIELDS,
  ENGINES_FIELD,
  PACKAGE_NAME,
  PIN_FILES,
  Diagnosis,
  ModulesSpec,
  Usability,
)


# A version with any of its three components left out or written as a wildcard: major, minor, patch, prerelease
type PartialVersion = tuple[int | None, int | None, int | None, tuple[str, ...]]
# The sortable form of one prerelease identifier: numeric ones first and by value, the others by their text
type PrereleaseKey = tuple[int, int, str]

# A version or a part of one: up to three numeric or wildcard components, a prerelease, ignored build metadata
_PARTIAL = re.compile(
  r"[v=\s]*(\d+|[xX*])(?:\.(\d+|[xX*]))?(?:\.(\d+|[xX*]))?(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?"
)
# One comparator of a range: an optional operator, then the version it applies to
_COMPARATOR = re.compile(r"(\^|~>|~|>=|<=|>|<|=)?(\S+)")
# White space between an operator and its version, which a range may carry
_OPERATOR_GAP = re.compile(r"(\^|~>|~|>=|<=|>|<|=)\s+")
# The replacement that keeps the operator of `_OPERATOR_GAP` and drops the white space after it
_OPERATOR_ALONE = r"\1"
# A range written as two versions joined by a hyphen
_HYPHEN = re.compile(r"(\S+)\s+-\s+(\S+)")
# A pin file line that names a plain version: one to three numeric components, with or without a leading `v`
_PLAIN_PIN = re.compile(r"v?(\d+(?:\.\d+){0,2})")
# The separator between the alternatives of a range, and between the components of a version
_ALTERNATIVE_SEPARATOR = "||"
_COMPONENT_SEPARATOR = "."
# The lowest prerelease there is, which makes an upper bound exclude the prereleases of its own version
_LOWEST_PRERELEASE: tuple[str, ...] = ( "0", )
# The `engines` entry that holds the Node requirement, and the `package.json` field that holds a package's version
_NODE_ENGINE = "node"
_VERSION_FIELD = "version"
# The exit code for installed modules that do not meet the project's requirements
_UNUSABLE_EXIT = 3
# The exit code for a Node pin file beside the project that cannot be read, so the running Node cannot be judged
_PIN_UNREADABLE_EXIT = 4
# The exit code of the Node-only question for a running Node the project does not accept
_NODE_REFUSED_EXIT = 5
# How the engine requirement of `package.json` is named to the operator
_ENGINES_SOURCE = "engines.node"


# ----------------------------------------------------------------------------------------
class PinFileError(Exception):
  """
  Error raised when a file that pins the project's Node version cannot be read.

  The message names the file and the cause.
  """


# ----------------------------------------------------------------------------------------
class Operator(enum.StrEnum):
  """
  The operators a version range puts in front of a version.

  Attributes:
    CARET: Any later version that keeps the leftmost non-zero component.
    TILDE: Any later version that keeps the minor component, or the major one when no minor is given.
    TILDE_GT: The same range as `TILDE`, in its alternative spelling.
    GE: The version itself or any later one.
    LE: The version itself or any earlier one.
    GT: Any later version.
    LT: Any earlier version.
    EQ: The version itself.
  """

  CARET = "^"
  TILDE = "~"
  TILDE_GT = "~>"
  GE = ">="
  LE = "<="
  GT = ">"
  LT = "<"
  EQ = "="


# ----------------------------------------------------------------------------------------
@dataclasses.dataclass(frozen = True, kw_only = True)
class SemverVersion:
  """
  One semantic version: three numeric components and an optional prerelease.

  Attributes:
    major: The major component.
    minor: The minor component.
    patch: The patch component.
    prerelease: The prerelease identifiers in order; empty for a release.
  """

  major: int
  minor: int = 0
  patch: int = 0
  prerelease: tuple[str, ...] = ()

  @property
  def sort_key(self) -> tuple[int, int, int, int, tuple[PrereleaseKey, ...]]:
    """
    The value by which versions order: by their components, a prerelease before the release it leads to.
    """
    identifiers = tuple(( 0, int(part), "" ) if part.isdigit() else ( 1, 0, part ) for part in self.prerelease)
    return ( self.major, self.minor, self.patch, 0 if self.prerelease else 1, identifiers )

  @classmethod
  def parse(cls, text: str) -> SemverVersion | None:
    """
    Read a complete version.

    Args:
      text: The version text, with or without a leading `v`; build metadata is ignored.

    Returns:
      The version, or `None` when the text does not name all three components as numbers.
    """
    partial = cls.parse_partial(text)

    # guard: text that is no version, or one with a component missing or wild, names no single version
    if partial is None or None in ( partial[0], partial[1], partial[2] ):
      return None
    return cls.from_partial(partial)

  @classmethod
  def parse_partial(cls, text: str) -> PartialVersion | None:
    """
    Read a version that may leave components out or write them as wildcards.

    Args:
      text: The version text.

    Returns:
      The components, `None` standing for one left out or wild, and the prerelease identifiers; `None` when the
      text is no version at all. Every component after a missing or wild one reads as missing.
    """
    # guard: text that does not have the shape of a version
    if ( match := _PARTIAL.fullmatch(text.strip()) ) is None:
      return None

    # a wildcard or a missing component makes every later component missing too
    major, minor, patch, prerelease = match.groups()
    numbers: list[int | None] = []
    for part in ( major, minor, patch ):
      wild = part is None or not part.isdigit() or ( bool(numbers) and numbers[-1] is None )
      numbers.append(None if wild else int(part))
    identifiers = tuple(prerelease.split(_COMPONENT_SEPARATOR)) if prerelease else ()
    return ( numbers[0], numbers[1], numbers[2], identifiers )

  @classmethod
  def from_partial(cls, partial: PartialVersion) -> SemverVersion:
    """
    Build the lowest version a partial version covers.

    Args:
      partial: The components and prerelease identifiers.

    Returns:
      The version with every missing component read as zero.
    """
    major, minor, patch, prerelease = partial
    return cls(major = major or 0, minor = minor or 0, patch = patch or 0, prerelease = prerelease)


# ----------------------------------------------------------------------------------------
@dataclasses.dataclass(frozen = True, kw_only = True)
class Comparator:
  """
  One bound of a version range: an operator and the version it compares against.

  Attributes:
    operator: One of `Operator.GE`, `Operator.GT`, `Operator.LE`, `Operator.LT` or `Operator.EQ`.
    version: The version compared against.
  """

  operator: Operator
  version: SemverVersion

  def is_accepting(self, version: SemverVersion) -> bool:
    """
    Tell whether a version lies on the accepted side of the bound.

    Args:
      version: The version to judge.

    Returns:
      `True` when the version satisfies the bound.
    """
    ours, theirs = self.version.sort_key, version.sort_key

    # each operator as the comparison it stands for
    verdicts = {
      Operator.GE: theirs >= ours,
      Operator.GT: theirs > ours,
      Operator.LE: theirs <= ours,
      Operator.LT: theirs < ours,
      Operator.EQ: theirs == ours,
    }
    return verdicts[self.operator]


# ----------------------------------------------------------------------------------------
@dataclasses.dataclass(frozen = True, kw_only = True)
class SemverRange:
  """
  A version range as a package declares it: alternatives, each a set of bounds that must all hold.

  Attributes:
    alternatives: The alternatives; a version is in the range when it satisfies every bound of at least one.
  """

  alternatives: tuple[tuple[Comparator, ...], ...]

  @classmethod
  def parse(cls, text: str) -> SemverRange | None:
    """
    Read a version range.

    Args:
      text: The range text as a dependency declares it, alternatives joined by `||`.

    Returns:
      The range, or `None` when the text is not a version range, as a tag, an address or a file path is not.
    """

    # Domain(install.reconciliation):
    # # Reading a declared version range
    # A declared dependency names the versions it accepts as a range: one or more alternatives, each a set of
    # bounds that must all hold. A bare version accepts that version alone; one with components left out or
    # written as wildcards accepts every version sharing the components given. A caret accepts later versions
    # that keep the leftmost non-zero component, a tilde later versions that keep the minor component, or the
    # major one when no minor is given. Two versions joined by a hyphen accept everything between them, both
    # ends included. An upper bound produced by any of these excludes the prereleases of the version it names,
    # while a prerelease is otherwise ordered before its release and accepted wherever its position falls.
    # A declaration that is not a range at all — a tag, an address, a path, another package's name — cannot
    # be judged by version.

    # every alternative must read as a set of bounds, or the text is no range
    alternatives: list[tuple[Comparator, ...]] = []
    for part in text.split(_ALTERNATIVE_SEPARATOR):
      # guard: one unreadable alternative makes the whole text something other than a range
      if ( bounds := cls._parse_alternative(part.strip()) ) is None:
        return None
      alternatives.append(bounds)
    return cls(alternatives = tuple(alternatives))

  def has_version(self, version: SemverVersion) -> bool:
    """
    Tell whether a version lies in the range.

    Args:
      version: The version to judge.

    Returns:
      `True` when the version satisfies every bound of at least one alternative.
    """
    return any(all(bound.is_accepting(version) for bound in bounds) for bounds in self.alternatives)

  @classmethod
  def _parse_alternative(cls, text: str) -> tuple[Comparator, ...] | None:
    """
    Read one alternative of a range.

    Args:
      text: The alternative's text, stripped.

    Returns:
      Its bounds, empty when it accepts every version; `None` when it does not read as bounds.
    """
    # a hyphen range is its two ends, the lower one included and the upper one covered whole
    if ( hyphen := _HYPHEN.fullmatch(text) ) is not None:
      low, high = ( SemverVersion.parse_partial(end) for end in hyphen.groups() )

      # guard: an end that is no version makes the alternative unreadable
      if low is None or high is None:
        return None
      return ( *cls._expand(Operator.GE, low), *cls._expand(Operator.LE, high) )

    # every comparator adds its bounds; white space after an operator belongs to that comparator
    bounds: list[Comparator] = []
    for token in _OPERATOR_GAP.sub(_OPERATOR_ALONE, text).split():
      # guard: a token that is no comparator makes the alternative unreadable
      if ( found := _COMPARATOR.fullmatch(token) ) is None:
        return None
      operator, version = found.groups()

      # guard: a comparator whose version is no version makes the alternative unreadable
      if ( partial := SemverVersion.parse_partial(version) ) is None:
        return None
      bounds += cls._expand(Operator(operator) if operator else Operator.EQ, partial)
    return tuple(bounds)

  @classmethod
  def _expand(cls, operator: Operator, partial: PartialVersion) -> list[Comparator]:
    """
    Turn one operator and the version it applies to into plain bounds.

    Args:
      operator: The operator in front of the version.
      partial: The version, possibly with components left out.

    Returns:
      The bounds, each a comparison with a complete version; empty when every version is accepted.
    """
    major, minor, patch, _ = partial

    # guard: a version that is all wildcard accepts everything
    if major is None:
      return []
    low = SemverVersion.from_partial(partial)

    # the first version above everything the operator lets in
    if operator is Operator.CARET:
      ceiling = cls._compute_caret_ceiling(partial)
    elif minor is None:
      ceiling = SemverVersion(major = major + 1)
    else:
      ceiling = SemverVersion(major = major, minor = minor + 1)
    below = Comparator(operator = Operator.LT,
                       version = dataclasses.replace(ceiling, prerelease = _LOWEST_PRERELEASE))

    # a caret or a tilde always spans from the version up to its ceiling
    if operator in ( Operator.CARET, Operator.TILDE, Operator.TILDE_GT ):
      return [ Comparator(operator = Operator.GE, version = low), below ]

    # a complete version is compared as it stands
    if minor is not None and patch is not None:
      return [ Comparator(operator = operator, version = low) ]

    # a partial version stands for the whole span it covers
    spans = {
      Operator.EQ: [ Comparator(operator = Operator.GE, version = low), below ],
      Operator.GE: [ Comparator(operator = Operator.GE, version = low) ],
      Operator.LT: [ Comparator(operator = Operator.LT, version = low) ],
      Operator.GT: [ Comparator(operator = Operator.GE, version = ceiling) ],
      Operator.LE: [ below ],
    }
    return spans[operator]

  @staticmethod
  def _compute_caret_ceiling(partial: PartialVersion) -> SemverVersion:
    """
    Compute the first version a caret range no longer accepts.

    Args:
      partial: The version behind the caret, its major component given.

    Returns:
      The version one step above the leftmost non-zero component, or above the last component given when all of
      them are zero.
    """
    major, minor, patch, _ = partial

    # a non-zero major, or nothing given after it, lets the major component alone stay fixed
    if major or minor is None:
      return SemverVersion(major = ( major or 0 ) + 1)

    # a non-zero minor, or nothing given after it, fixes the minor component as well
    if minor or patch is None:
      return SemverVersion(major = 0, minor = minor + 1)
    return SemverVersion(major = 0, minor = 0, patch = patch + 1)


# ----------------------------------------------------------------------------------------
class ModulesRequirementCheck:
  """
  The project's declared requirements checked against the packages installed in its `node_modules`.

  Attributes:
    spec: The project's module requirements.
    node_version: The version of the running Node, or `None` when the caller could not tell it.
  """

  def __init__(self, *, spec: ModulesSpec, node_version: str | None = None) -> None:
    """
    Take the project and the running Node to judge.

    Args:
      spec: The project's module requirements.
      node_version: The version of the running Node, or `None` to leave the Node unjudged.
    """
    self.spec: ModulesSpec = spec
    self.node_version: str | None = node_version

  def read_usability(self) -> Usability:
    """
    Check every requirement the project declares, and the running Node, against what is installed.

    Returns:
      The report: each unmet requirement once, in declaration order, and whether the running Node falls outside
      the Node version the project asks for.

    Raises:
      PinFileError: The running Node's version is known, and a Node pin file beside the project cannot be read or
        is not UTF-8 text.
    """

    # Domain(install.reconciliation):
    # # When installed modules can run the checks
    # Installed modules can run the checks when they hold what the project declares, whatever they were set up
    # for: every dependency and every development dependency, the checker tools on top, and a running Node inside
    # the project's engine requirement and matching a Node version pinned beside the project. A requirement is
    # met by an installed package of that name whose version its range accepts; a requirement that names no
    # version range — a tag, an address, a path — is met by any installed package of that name, and so is a
    # checker tool the project does not declare itself. So modules set up for a later state of the project, which
    # hold more than an earlier state asks for, still serve the earlier one, and modules that lost a package by
    # hand are refused even though nothing in the project changed. Nothing is installed or fetched to find out.

    # each unmet item once, in the order the project declares its requirements
    unmet: dict[str, None] = {}
    for name, range_text in self._find_all_declared():
      if ( problem := self._read_problem(name, range_text) ) is not None:
        unmet.setdefault(problem, None)

    # the running Node is judged apart from the packages
    return Usability(unmet = tuple(unmet), interpreter_mismatch = not self._is_node_accepted())

  def _find_all_declared(self) -> list[tuple[str, str | None]]:
    """
    List every requirement the project declares, then the checker tools it does not declare itself.

    Returns:
      Pairs of the package name and its declared range text, the range `None` for a checker tool added on top.
    """
    declared: list[tuple[str, str | None]] = []

    # the dependencies, then the development dependencies, each entry a name with its range
    for field in DEPENDENCY_FIELDS:
      entries = self.spec.data.get(field)

      # guard: a field that is not an object declares nothing
      if not isinstance(entries, dict):
        continue
      declared += [ ( name, text ) for name, text in entries.items() if isinstance(text, str) ]

    # the checker tools ride on top of whatever the project asks for
    names = { name for name, _ in declared }
    return declared + [ ( tool, None ) for tool in self.spec.TOOLS if tool not in names ]

  def _read_problem(self, name: str, range_text: str | None) -> str | None:
    """
    Check one requirement against the installed package of its name.

    Args:
      name: The package name.
      range_text: The declared range, or `None` when any installed version meets the requirement.

    Returns:
      The unmet line, or `None` when an installed package meets it.
    """
    manifest = self.spec.modules_dir / name / PACKAGE_NAME
    requirement = name if range_text is None else f"{name}@{range_text}"

    # guard: nothing installed under that name
    if not manifest.is_file():
      return Diagnosis.UNMET_ABSENT.format(requirement = requirement)

    # a requirement that names no version range is met by any installed version
    accepted = SemverRange.parse(range_text) if range_text is not None else None
    if accepted is None:
      return None

    # an installed version that cannot be read as one cannot be shown to fall in the range
    installed = self._read_installed_version(manifest)
    version = SemverVersion.parse(installed)
    if version is not None and accepted.has_version(version):
      return None
    return Diagnosis.UNMET_VERSION.format(requirement = requirement, version = installed or "an unreadable version")

  @staticmethod
  def _read_installed_version(manifest: Path) -> str:
    """
    Read the version an installed package records for itself.

    Args:
      manifest: Path of the installed package's own `package.json`.

    Returns:
      The version text, or an empty string when the file records none that can be read.
    """
    # guard: an installed package whose own file cannot be read records no version
    try:
      data = json.loads(manifest.read_text(encoding = "utf-8"))
    except (OSError, ValueError):
      return ""
    version = data.get(_VERSION_FIELD) if isinstance(data, dict) else None
    return version if isinstance(version, str) else ""

  def read_node_problem(self) -> str | None:
    """
    Explain why the running Node is not the Node the project asks for.

    Returns:
      One line naming the running version and every requirement it misses, the engine requirement of
      `package.json` first, then the pin files; `None` when the running Node meets them all or its version is not
      known.

    Raises:
      PinFileError: The running Node's version is known, and a Node pin file beside the project cannot be read or
        is not UTF-8 text.
    """
    missed = self._find_all_node_misses()

    # guard: a Node that misses nothing has no problem to tell
    if not missed:
      return None
    return Diagnosis.NODE_REFUSED.format(running = self.node_version, project = self.spec.project_dir,
                                         required = "; ".join(missed))

  def _is_node_accepted(self) -> bool:
    """
    Tell whether the running Node fits the project's engine requirement and its pinned versions.

    Returns:
      `False` when the running Node falls outside `engines.node` or does not match a plain version pinned in
      `.nvmrc` or `.node-version`; `True` otherwise, including when the running Node's version is not known and
      for a requirement that is no version range or a pin that names no plain version.

    Raises:
      PinFileError: The running Node's version is known, and a pin file cannot be read or is not UTF-8 text.
    """
    return not self._find_all_node_misses()

  def _find_all_node_misses(self) -> list[str]:
    """
    List the Node requirements of the project that the running Node misses.

    Returns:
      One `Diagnosis.NODE_REQUIREMENT` text per missed requirement, the engine requirement first, then the pin
      files; empty when the running Node's version is not known. A requirement that is no version range and a
      pin that names no plain version are never missed.

    Raises:
      PinFileError: The running Node's version is known, and a pin file cannot be read or is not UTF-8 text.
    """
    running = SemverVersion.parse(self.node_version) if self.node_version is not None else None

    # guard: a Node whose version is unknown cannot be shown to fall outside anything
    if running is None:
      return []

    # the engine requirement, unless it cannot be read as a range
    missed: list[str] = []
    engines = self.spec.data.get(ENGINES_FIELD)
    requires = engines.get(_NODE_ENGINE) if isinstance(engines, dict) else None
    accepted = SemverRange.parse(requires) if isinstance(requires, str) else None
    if accepted is not None and not accepted.has_version(running):
      missed.append(Diagnosis.NODE_REQUIREMENT.format(source = _ENGINES_SOURCE, wanted = requires))

    # a plain pin matches by its leading components
    components = ( running.major, running.minor, running.patch )
    for name, pin in self._read_pins().items():
      wanted = tuple(int(part) for part in pin.split(_COMPONENT_SEPARATOR))
      if components[:len(wanted)] != wanted:
        missed.append(Diagnosis.NODE_REQUIREMENT.format(source = name, wanted = pin))
    return missed

  def _read_pins(self) -> dict[str, str]:
    """
    Read the plain Node versions pinned in the files beside the project.

    Returns:
      The pinned version by the name of its file, without a leading `v`; a file that pins no plain version, an
      alias for one included, adds none.

    Raises:
      PinFileError: A pin file cannot be read or is not UTF-8 text.
    """
    pins: dict[str, str] = {}
    for name in PIN_FILES.values():
      pin_file = self.spec.project_dir / name

      # guard: no pin file pins nothing
      if not pin_file.is_file():
        continue

      # guard: a pin that cannot be read is neither a match nor a mismatch, so the caller is told which file it is
      try:
        text = pin_file.read_text(encoding = "utf-8")
      except (OSError, ValueError) as error:
        raise PinFileError(f"{pin_file} cannot be read as a Node version pin: {error}") from error

      # the first line that is neither blank nor a comment is the pin
      lines = ( line.strip() for line in text.splitlines() )
      pin = _PLAIN_PIN.fullmatch(next(( line for line in lines if line and not line.startswith("#") ), ""))
      if pin is not None:
        pins[name] = pin.group(1)
    return pins


def main() -> int:
  """
  Check the packages installed in a project's `node_modules` against the project's requirements.

  Guarantees:
    - The exit code is the verdict: 0 when the installed modules meet every requirement, 3 when they do not, 1 when
      the project's `package.json` is unreadable, 4 when a Node pin file beside the project is unreadable; on 1 and
      4 the reason is one line on stderr naming the file.
    - A well-formed call never exits 2; only a malformed command line exits 2, as a usage error.
    - On exit 0 and 3, stdout carries exactly one line: the JSON `Usability.to_json()` writes, which
      `Usability.from_json` reads back; on exit 1 and 4 stdout carries nothing.
    - With `--node-only` the installed packages are not looked at and stdout carries nothing: the exit code is 0
      when the running Node meets the project's Node requirements or its version is not known, and 5 when it
      misses one, with one line on stderr naming the running version and each requirement it misses; 1 and 4 keep
      their meaning.

  Notes:
    - `--node-version` names the version of the running Node; without it the Node is not judged and the pin files
      are not read.

  Returns:
    0 when the installed modules meet every requirement, 3 when they do not, 1 when the project's `package.json`
    cannot be read, 4 when a Node pin file cannot be read; with `--node-only`, 0 when the running Node is
    accepted and 5 when it is not.
  """

  # Contract:
  # The exit code is the verdict the shell caller reads: 0 when the installed modules meet every requirement, 3
  # when they do not, 1 when the project's `package.json` is unreadable, 4 when a Node pin file beside the project
  # is unreadable; on 1 and 4 the reason is one line on stderr naming the file. A well-formed call NEVER exits 2:
  # only a malformed command line, which the shell never issues, exits 2 as a usage error.

  # Contract:
  # On exit 0 and 3, stdout carries exactly one line: the JSON `Usability.to_json()` writes, which
  # `Usability.from_json` reads back when the diagnosis consumes the report. On exit 1 and 4 stdout carries
  # nothing.

  # Contract:
  # With `--node-only` the installed packages are not looked at and stdout carries nothing: the exit code is 0 when
  # the running Node meets the project's Node requirements or its version is not known, and 5 when it misses one,
  # with one line on stderr naming the running version and each requirement it misses. 1 and 4 keep their meaning.

  # the command line: the project root and the running Node's version
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(description = "Check a project's node_modules against its requirements.")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("project_dir", type = Path)
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--node-version", default = None, help = "the version of the running Node")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--node-only", action = "store_true",
                      help = "judge the running Node alone, leaving the installed packages unread")
  options = parser.parse_args()

  # guard: an unreadable package.json must stop the run, never read as one without requirements
  try:
    spec = ModulesSpec(project_dir = options.project_dir.resolve())
  except (OSError, ValueError) as error:
    problem = "cannot be read" if isinstance(error, OSError) else "is not valid JSON"
    print(f"[lazy-js] {options.project_dir / PACKAGE_NAME} {problem}: {error}", file = sys.stderr)
    return 1

  # guard: a pin file that cannot be read leaves the running Node unjudged, which is no verdict to report
  check = ModulesRequirementCheck(spec = spec, node_version = options.node_version)
  try:
    node_problem = check.read_node_problem() if options.node_only else None
    usability = None if options.node_only else check.read_usability()
  except PinFileError as error:
    print(f"[lazy-js] {error}", file = sys.stderr)
    return _PIN_UNREADABLE_EXIT

  # the Node-only question is answered by the exit code and, for a refused Node, one line on stderr
  if usability is None:
    if node_problem is None:
      return 0
    print(node_problem, file = sys.stderr)
    return _NODE_REFUSED_EXIT

  # the report on stdout, the verdict in the exit code
  print(usability.to_json())
  return 0 if usability.usable else _UNUSABLE_EXIT


if __name__ == "__main__":
  sys.exit(main())
