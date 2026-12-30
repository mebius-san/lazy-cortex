"""
Logic behind the `lazycortex-specs release-version <note>` verb, and the choosing of a release's version.

A release's SemVer version stands in its status note together with the version's mirror tag. The version is either
composed of the release and build numbers or judged by the release's content, as the product's settings say. The
product's version files and its closed releases tell which version came before.
"""
from __future__ import annotations

import argparse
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
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import history_journal  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import note_explainers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import version_files  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import Gate, HistoryEvent, ReleaseConfigKey, ReleaseKey, VersionSchemeKind  # noqa: E402


_ENCODING = "utf-8"
_TAGS_KEY = "tags"

# The bump parts in the order the version's numbers carry them
PARTS = ( "major", "minor", "patch" )
# The version a product's first release carries, whatever bump was asked for
_FIRST_VERSION = "0.1.0"

# The bot identity the version verb commits under; every release verb derives its own the same way
VERSION_NAME = "lazy-spec.release-version"
_BOT_DOMAIN = "@bot.invalid"
_SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)\Z")

# Result keys
_STATUS = "status"
_REASON = "reason"
_VERSION = "version"
_TAG = "tag"
_PREVIOUS = "previous"
_CHANGED = "changed"
_FILES = "files"
_MATCHES = "matches"
_STATUS_SET = "set"
_STATUS_REFUSED = "refused"
_STATUS_NOOP = "noop"
# The `spec_version_pinned` value of a version an operator set outright
_TRUE = "true"
_FALSE = "false"
# The noop reason of a bump over a version an operator set outright
_MSG_PINNED = "the release's version is pinned by an operator-set version; a bump leaves it standing"
# The noop reason of a bump in a product whose version is composed of numbers
_MSG_COMPOSED = "the version is composed of the release and build numbers; nothing is raised"
# The refusal of a first number in a product whose version follows the release's content
_MSG_NO_MAJOR = "the version follows the release's content here; name a whole version with --set"


def parse(version: str) -> tuple[int, int, int]:
  """
  Split a bare SemVer version into its three numbers.

  Args:
    version: The version text, three dot-separated numbers and nothing else.

  Returns:
    The major, minor and patch numbers.

  Raises:
    ValueError: If the text is not a bare SemVer version.
  """
  # guard: a prefix, a missing number or a non-digit is no version this verb handles
  if (match := _SEMVER_RE.match(version)) is None:
    raise ValueError(f"not a bare SemVer version: {version!r}")
  major, minor, patch = ( int(number) for number in match.groups() )
  return major, minor, patch


def bump(previous: str | None, part: str) -> str:
  """
  Raise one number of a version, zeroing the lower ones.

  Args:
    previous: The version to bump, or None when the product has no previous version at all.
    part: `major`, `minor` or `patch`.

  Returns:
    The bumped version, or the first version when there was no previous one.

  Raises:
    ValueError: If `part` is not one of the three, or `previous` is not a bare SemVer version.
  """

  # Domain(spec.lifecycle):
  # # How a version moves by the release's content
  # In a product that opted out of numbering by release and build, the product coordinator judges which of the
  # three numbers of the version the whole delta moves — a delta of fixes the last, a delta that adds behaviour the
  # middle, a delta that breaks what consumers rely on the first — and every number below the moved one returns to
  # zero. The previous version is read from the files that state the product's version when the product names any,
  # otherwise it is the highest version among the product's closed releases, those in the archive included, so
  # archiving old releases never resets the version line. Once a release remembers the version it was raised from,
  # that version takes the place of both. A product with no previous version starts at zero-point-one-point-zero
  # whatever movement was asked for. A rebuild only ever moves the version upward, and a closed version is frozen.

  # guard: an unknown part is a caller typo
  if part not in PARTS:
    raise ValueError(f"unknown version part: {part!r}")

  # a product's first release starts the count whatever bump was asked for
  if previous is None:
    return _FIRST_VERSION

  # the asked number goes up by one, every number below it returns to zero
  numbers = list(parse(previous))
  index = PARTS.index(part)
  numbers[index] += 1
  for lower in range(index + 1, len(numbers)):
    numbers[lower] = 0
  return ".".join(str(number) for number in numbers)


def render_version_tag(version: str) -> str:
  """
  Render a version as its Obsidian mirror tag.

  Args:
    version: A bare SemVer version.

  Returns:
    The tag under the release prefix, with the dots replaced by hyphens.
  """
  return ReleaseKey.TAG_PREFIX + version.replace(".", "-")


def _read_closed_versions(releases_dir: Path) -> list[str]:
  """
  Collect the versions of the closed releases under a releases folder and its archive.

  Args:
    releases_dir: The product's `releases/` folder.

  Returns:
    The `spec_version` of every release note, in the folder or its archive, whose `spec_released` is true,
    unordered.
  """
  # every release folder's own note, closed ones only, in the releases folder and its archive
  versions: list[str] = []
  for folder in ( releases_dir, releases_dir / ReleaseKey.ARCHIVE ):
    # guard: a product without releases, or without an archive yet, has nothing closed there
    if not folder.is_dir():
      continue

    # each numbered folder's own note is read for its version and whether the release is closed
    for entry in sorted(os.listdir(folder)):
      note = folder / entry / f"{entry}.md"

      # guard: only a numbered folder with its own note is a release
      if not (entry.isascii() and entry.isdigit()) or not note.is_file():
        continue

      # a closed release contributes its version
      fm_values, _fm_end = spec_frontmatter.parse(note.read_text(encoding = _ENCODING))
      version = fm_values.get(ReleaseKey.VERSION, "").strip()
      if version and flip_gate.is_true(fm_values, Gate.RELEASED):
        versions.append(version)
  return versions


def compose(major: int, release: int, build: int) -> str:
  """
  Compose a version from a release's three numbers.

  Args:
    major: The first number, inherited from the product's previous version.
    release: The release's number.
    build: The build's number, 0 before the first build.

  Returns:
    The bare three-number version.
  """

  # Domain(spec.lifecycle):
  # # A release's version is composed of its numbers
  # Unless the product opted out of numbering by release and build, the first number of a release's version is
  # inherited from the product's previous version, the second is the number of the release, and the third is the
  # number of its last build, zero before the first. Every build therefore has a version of its own, and a product
  # installed before its release is closed still learns of each new build. What the release contains never moves
  # the version, and neither does a repeated test run or the continuation of a build. Only the operator changes the
  # first number, and the later releases inherit the new one. A version the operator set as a whole replaces the
  # composed one and stands for every build.

  # the three numbers, dot-separated
  return f"{major}.{release}.{build}"


def _read_bare_version(path: Path) -> str:
  """
  Read a version file's version, accepting a bare SemVer version alone.

  Args:
    path: The version file.

  Returns:
    The bare three-number version the file states.

  Raises:
    OSError: If the file cannot be read.
    ValueError: If no version can be located in the file, or the stated one is no bare SemVer version; the message
      names the file's path.
  """
  # guard: a version that is no bare number cannot be compared, and the refusal must say which file holds it
  if not is_version(version := version_files.read_version(path)):
    raise ValueError(f"{path} states {version!r}, not a bare SemVer version")
  return version


def read_previous_version(repo: Path, record: dict, releases_dir: Path, *, skip_missing: bool = False) -> str | None:
  """
  Read the version a product's next one has to build on.

  Guarantees:
    - In a product numbered by release and build, the previous version is the highest of all the versions the version
      files state and the closed releases carry, the archived ones included.
    - In a product judged by content, the version files alone decide when any of them is read, and the closed
      releases decide otherwise.
    - A named version file that is missing or unreadable raises, never silently lowering the answer. Only
      `skip_missing` passes over a file that does not exist yet; an existing file that cannot be read still raises.

  Args:
    repo: The directory the version files are named relative to.
    record: The product's settings record.
    releases_dir: The product's `releases/` folder.
    skip_missing: Whether a version file that does not exist is passed over.

  Returns:
    The previous version; None when the product has neither a version file read nor a closed release.

  Raises:
    ValueError: If a version setting is refused; a version file's version cannot be located or is no bare SemVer
      version, the message naming the file's path; or a closed release's version is no bare SemVer version.
    OSError: If a version file or a release note cannot be read.
  """

  # Contract:
  # In a product numbered by release and build, the previous version is the highest of all the versions the version
  # files state and the closed releases carry, the archived ones included. In a product judged by content, the
  # version files alone decide when any of them is read, and the closed releases decide otherwise. None means
  # the product has neither.

  # Contract:
  # A named version file that is missing or unreadable raises `OSError` or `ValueError`, never silently lowering
  # the answer. Only `skip_missing` passes over a file that does not exist yet; an existing file that cannot be
  # read still raises.

  # the version every named file states; a file a build has yet to create may be passed over
  paths = [ repo / rel for rel in version_files.read_paths(record) ]
  stated = [ _read_bare_version(path) for path in paths if not skip_missing or path.is_file() ]

  # a version judged by content builds on the files alone when there are any; a composed one never falls behind
  # either the files or a closed release
  if not stated or version_files.read_scheme(record) == VersionSchemeKind.NUMBERS:
    stated += _read_closed_versions(releases_dir)
  return max(stated, key = parse) if stated else None


class VersionBelowError(ValueError):
  """
  Refusal of a version that would be below the product's previous one.
  """


def is_version(text: str | None) -> bool:
  """
  Tell whether a text is a bare three-number version.

  Args:
    text: The text to judge, or None.

  Returns:
    True when the text is a bare SemVer version.
  """
  # a bare three-number version and nothing else
  return text is not None and _SEMVER_RE.match(text) is not None


def _find_floor(previous: str | None, releases_dir: Path) -> str | None:
  """
  Find the version that a new one must not fall below.

  Args:
    previous: The version the release builds on, or None.
    releases_dir: The product's `releases/` folder.

  Returns:
    The highest of `previous` and the closed releases' versions; None when there is none.

  Raises:
    ValueError: If a version to be compared is not a bare SemVer version.
    OSError: If a release note cannot be read.
  """
  # a closed version counts even where the version files alone say what a release builds on
  known = [ *( [ previous ] if previous else [] ), *_read_closed_versions(releases_dir) ]
  return max(known, key = parse) if known else None


def _require_not_below(version: str, previous: str | None, scheme: VersionSchemeKind) -> None:
  """
  Refuse a version below the product's previous one.

  Args:
    version: The version about to be taken.
    previous: The version it must not fall below, or None when there is none.
    scheme: The product's version scheme, which decides the way out that the refusal names.

  Raises:
    VersionBelowError: If `version` is below `previous`.
    ValueError: If either version is not a bare SemVer version.
  """

  # Domain(spec.lifecycle):
  # # A new version is never below the previous one
  # The previous version of a product is the higher of what its version files state and what its closed releases
  # carry. A release or a build whose version would come out below it is refused: the release is not created and the
  # build is not started. A first number the operator sets is refused on the same ground. In a product judged by
  # content, a bump is refused too when it would fall below the highest closed release. In a product numbered by
  # release and build, the refusal names the setting that takes the product off that numbering. In a product judged
  # by content, it asks the operator to raise the product's version files or to set the release's version. A version
  # the operator set as a whole is not judged.

  # guard: a product without a previous version, or a version at or above it, has nothing to fall behind
  if previous is None or parse(version) >= parse(previous):
    return

  # a composed version has a way out by settings; a judged one is raised by the operator's command
  if scheme == VersionSchemeKind.NUMBERS:
    way_out = f'set release.{ReleaseConfigKey.VERSION_SCHEME} to "{VersionSchemeKind.DELTA}" to number by content'
  else:
    way_out = "raise the version files that are behind it, or set a higher version on the release by a command"
  raise VersionBelowError(f"version {version} would be below the product's previous version {previous}; {way_out}")


def read_new_version(repo: Path, record: dict, releases_dir: Path, number: int, bump_part: str | None) -> str:
  """
  Read the version of a release about to be created.

  Guarantees:
    - In a product numbered by release and build, a new release's version is the previous version's first number
      (0 when there is none), then the release `number`, then build 0; `bump_part` has no effect.
    - In both schemes, a version below the higher of `read_previous_version` and the highest closed release
      raises `VersionBelowError`, so that no release is created with it.
    - In a product judged by content, a missing `bump_part` raises `ValueError`; the part is never guessed.

  Args:
    repo: The directory the version files are named relative to.
    record: The product's settings record.
    releases_dir: The product's `releases/` folder.
    number: The release's number.
    bump_part: `major`, `minor` or `patch` in a product judged by content; None otherwise.

  Returns:
    The new release's version.

  Raises:
    VersionBelowError: If the version would be below the higher of `read_previous_version` and the highest closed
      release.
    ValueError: If the part is missing or unknown in a product judged by content, a version setting is refused, a
      version cannot be located, or a version file or a closed release states no bare SemVer version.
    OSError: If a version file or a release note cannot be read.
  """

  # Contract:
  # In a product numbered by release and build, a new release's version is the previous version's first number
  # (0 when there is none), then the release `number`, then build 0; `bump_part` has no effect.

  # Contract:
  # In both schemes, a version below the higher of `read_previous_version` and the highest closed release MUST
  # raise `VersionBelowError`, a `ValueError`, so that no release is created with it.

  # Contract:
  # In a product judged by content, a missing `bump_part` raises `ValueError`; the part is never guessed.

  scheme = version_files.read_scheme(record)
  previous = read_previous_version(repo, record, releases_dir)

  # a version judged by content needs the judgement
  if scheme == VersionSchemeKind.DELTA:
    # guard: nothing names the part to raise
    if not bump_part:
      raise ValueError("the version follows the release's content here: name the part to raise with --bump")
    version = bump(previous, bump_part)
    _require_not_below(version, _find_floor(previous, releases_dir), scheme)
    return version

  # a composed version inherits its first number and has no build yet
  version = compose(parse(previous)[0] if previous else 0, number, 0)
  _require_not_below(version, previous, scheme)
  return version


def read_build_version(repo: Path, record: dict, note: Path, build: int) -> str:
  """
  Read the version of one build of an open release.

  Guarantees:
    - A pinned version stands for every build: the note's `spec_version` is returned as it is, whatever the build
      number and the previous version.
    - An unpinned build of a product numbered by release and build carries the first number of the note's version
      (of the previous version, else 0, when the note carries none), then the release folder's number, then `build`.
    - In a product judged by content every build carries the note's version, and a note without one raises
      `ValueError`.
    - In both schemes, an unpinned version below the higher of `read_previous_version` and the highest closed
      release raises `VersionBelowError`, so that no build starts with it.
    - A named version file that does not exist yet is passed over, because the build may create it. One whose
      version cannot be located raises `ValueError` naming the file.

  Args:
    repo: The directory the version files are named relative to.
    record: The product's settings record.
    note: The release's status note.
    build: The build's number.

  Returns:
    The build's version.

  Raises:
    VersionBelowError: If an unpinned version would be below the higher of `read_previous_version` and the highest
      closed release.
    ValueError: If a note judged by content carries no version, a version setting is refused, a version cannot be
      located, or a version file or a closed release states no bare SemVer version.
    OSError: If the note or a version file cannot be read.
  """

  # Contract:
  # A pinned version stands for every build: the note's `spec_version` is returned as it is, whatever the build
  # number and the previous version.

  # Contract:
  # An unpinned build of a product numbered by release and build carries the first number of the note's version
  # (of the previous version, else 0, when the note carries none), then the release folder's number, then `build`.
  # In a product judged by content every build carries the note's version, and a note without one raises
  # `ValueError`.

  # Contract:
  # In both schemes, an unpinned version below the higher of `read_previous_version` and the highest closed
  # release MUST raise `VersionBelowError`, a `ValueError`, so that no build starts with it.

  # Contract:
  # A named version file that does not exist yet is passed over, because the build may create it. One whose
  # version cannot be located raises `ValueError` naming the file.

  fm_values, _fm_end = spec_frontmatter.parse(note.read_text(encoding = _ENCODING))
  current = read_current(fm_values)

  # guard: a version the operator set as a whole stands for every build
  if current and flip_gate.is_true(fm_values, ReleaseKey.VERSION_PINNED):
    return current

  # a file the build has yet to create states nothing to fall behind
  scheme = version_files.read_scheme(record)
  previous = read_previous_version(repo, record, note.parent.parent, skip_missing = True)
  if scheme == VersionSchemeKind.DELTA:
    # guard: a version judged by content is written when the release is created
    if not current:
      raise ValueError(f"release carries no {ReleaseKey.VERSION}")
    version = current
  else:
    version = compose(parse(current or previous or _FIRST_VERSION)[0], int(note.parent.name), build)
  _require_not_below(version, _find_floor(previous, note.parent.parent), scheme)
  return version


def read_current(fm_values: dict) -> str:
  """
  Read the version a release note carries.

  Args:
    fm_values: The note's parsed frontmatter.

  Returns:
    The note's `spec_version`, empty when it carries no bare SemVer version.
  """
  # the version the note carries, empty when it carries none that can be read
  current = fm_values.get(ReleaseKey.VERSION, "").strip().strip("\"'")
  return current if _SEMVER_RE.match(current) else ""


def find_base_version(repo: Path, record: dict, releases_dir: Path, *, skip_missing: bool = False) -> str | None:
  """
  Find the version that a release judged by content has to remember as its base.

  Args:
    repo: The directory the version files are named relative to.
    record: The product's settings record.
    releases_dir: The product's `releases/` folder.
    skip_missing: Whether a version file that does not exist is passed over.

  Returns:
    The previous version; None when the product is numbered by release and build, names no version file, or has no
    previous version.

  Raises:
    ValueError: If a version setting is refused, a version cannot be located, or a version file or a closed
      release states no bare SemVer version.
    OSError: If a version file or a release note cannot be read.
  """

  # Domain(spec.lifecycle):
  # # A version judged by content remembers what it builds on
  # When a product's version follows the release's content and files of the product state it, the release remembers
  # the version it was raised from. The builds of the release write the new version into those files, so the files no
  # longer tell the previous one, and a rebuild that read them would raise the version once more each time.

  # guard: a composed version needs no base, and closed releases never change under an open one
  if version_files.read_scheme(record) != VersionSchemeKind.DELTA or not version_files.read_paths(record):
    return None
  return read_previous_version(repo, record, releases_dir, skip_missing = skip_missing)


def write_base_version(note: Path, base: str) -> None:
  """
  Write the version a release was raised from into its note.

  Args:
    note: The release's status note.
    base: The version the release builds on.

  Raises:
    OSError: If the note cannot be read or written.
  """
  # the base stands beside the version it was raised to
  text = note.read_text(encoding = _ENCODING)
  spec_paths.write_text_atomic(note, spec_frontmatter.set_scalar(text, ReleaseKey.VERSION_BASE, base))


def find_bump_noop_reason(note: Path, version: str) -> str | None:
  """
  Say why a bumped version must not be written over the version a release note already carries.

  Args:
    note: The release's status note.
    version: The bumped version about to be written.

  Returns:
    The reason when the note's current `spec_version` is a bare SemVer version at or above `version`; None when the
    bump moves the version up, or the note carries no readable version.

  Raises:
    ValueError: If `version` is not a bare SemVer version.
    OSError: If the note cannot be read.
  """

  # Domain(spec.lifecycle):
  # # A bump never moves a release's version down
  # A bump over the previous version only ever raises a release's version. When the release already carries a
  # version as high as the bumped one or higher — an operator who set a higher version by hand, or an earlier bump —
  # the bump writes nothing and the version the release carries stands.

  # the version the note carries now, if any
  fm_values, _fm_end = spec_frontmatter.parse(note.read_text(encoding = _ENCODING))
  current = fm_values.get(ReleaseKey.VERSION, "").strip().strip("\"'")

  # guard: a note without a readable version has nothing a bump could lower
  if not _SEMVER_RE.match(current):
    return None

  # a bump that does not move the version up writes nothing
  if parse(version) <= parse(current):
    return f"bumped version {version} is not above the release's current {current}"
  return None


def commit_paths(repo: Path, paths: list[Path], *, author: str, subject: str) -> bool:
  """
  Commit exactly `paths` under a release verb's bot identity, the icon repaint folded in.

  Commits the verb's own writes together with the icon repaint they trigger. Makes no commit when `repo` is not a
  git repository, a path lies outside `repo`, or nothing changed.

  Args:
    repo: The repository root.
    paths: The files the verb wrote.
    author: The verb's bot name; its email is derived from it.
    subject: The commit subject.

  Returns:
    True when a commit was made.

  Raises:
    subprocess.CalledProcessError: If the commit fails.
  """
  # the shared pathspec commit, under the verb's bot identity, its icon repaint folded in
  return flip_gate.commit_paths(repo, paths, subject = subject, author_name = author,
                                author_email = f"{author}{_BOT_DOMAIN}")


def set_release_version(note: Path, version: str, *, pin: bool | None = None) -> dict:
  """
  Write a version and its mirror tag onto a release note.

  Guarantees:
    - A closed release is refused and its note keeps every byte: a closed version is frozen.
    - `pin` True pins the version and False takes the pin off; None leaves the pin as the note carries it, so that
      writing a build's version never lifts or sets a pin.

  Args:
    note: The release's status note.
    version: The bare SemVer version to write.
    pin: True pins the version, so no later build or bump replaces it; False takes a pin off; None leaves it.

  Returns:
    `{"status": "set", "version", "tag", "changed"}` on success, `changed` false when the note already carried
    exactly this version, tag and pin; `{"status": "refused", "reason"}` when the release is closed.

  Raises:
    ValueError: If `version` is not a bare SemVer version.
    OSError: If the note cannot be read or written.
  """

  # Contract:
  # A closed release is refused and its note keeps every byte: a closed version is frozen.

  # Contract:
  # `pin` True pins the version and False takes the pin off; None MUST leave the pin as the note carries it, so
  # that writing a build's version never lifts or sets a pin.

  parse(version)
  text = note.read_text(encoding = _ENCODING)
  fm_values, _fm_end = spec_frontmatter.parse(text)

  # guard: a closed release's version is frozen
  if flip_gate.is_true(fm_values, Gate.RELEASED):
    return { _STATUS: _STATUS_REFUSED, _REASON: "release is closed; its version is frozen" }

  # the version's tag replaces any older release tag, every other tag stays
  tag = render_version_tag(version)
  tags = spec_frontmatter.read_list(text, _TAGS_KEY)
  new_tags = [ item for item in tags if not item.startswith(ReleaseKey.TAG_PREFIX) ] + [ tag ]
  repin = pin is not None and pin != flip_gate.is_true(fm_values, ReleaseKey.VERSION_PINNED)
  changed = fm_values.get(ReleaseKey.VERSION, "").strip() != version or tags != new_tags or repin
  if changed:
    updated = spec_frontmatter.set_scalar(text, ReleaseKey.VERSION, version)
    if repin:
      updated = spec_frontmatter.set_scalar(updated, ReleaseKey.VERSION_PINNED, _TRUE if pin else _FALSE)
    spec_paths.write_text_atomic(note, spec_frontmatter.write_list(updated, _TAGS_KEY, new_tags))
  return { _STATUS: _STATUS_SET, _VERSION: version, _TAG: tag, _CHANGED: changed }


def main(argv: list[str]) -> int:
  """
  Write or check a release's version from the command line.

  The run works in the nearest directory, within the note's checkout, that holds `.claude/lazy.settings.json`,
  searched upward from the note, else that checkout's root. The product's settings are read with the local overlay
  merged on.

  Guarantees:
    - A `--set` pins the version it writes: `spec_version_pinned: true` lands in the same commit as the version, and
      a `--bump` on a pinned note writes and commits nothing, prints `{"status": "noop", ...}` and exits 0.
    - A `--bump` only ever raises the version a release note carries: a bumped value not above the note's current
      `spec_version` writes and commits nothing, prints `{"status": "noop", ...}` and exits 0. That status is a
      success with the carried version standing.
    - `--major`, and `--build` of an unpinned release, refuse a version below the higher of `read_previous_version`
      and the highest closed release, and `--major` also refuses a product judged by content. A refusal prints
      `{"status": "refused", "reason"}`, exits 1, and writes and commits nothing.
    - A `--bump` that would otherwise write a version below the highest closed release exits 2 with the reason on
      stderr, and writes and commits nothing.
    - `--major` lifts a pinned version; `--build` leaves a pin standing and writes the pinned version unchanged.
    - Repeating `--build` for the same build writes and commits nothing and reports `changed: false`.
    - `--check` writes and commits nothing. It prints `{"version", "files", "matches"}` and exits 0 whether or not
      the files match; `matches` is true when the product names no version files.

  Notes:
    - A write prints `{"version", "tag", "previous", "changed"}` on stdout.
    - A `--bump` noop prints `{"status": "noop", "reason", "version", "previous"}`. In a product numbered by release
      and build every `--bump` is a noop, `version` being the note's own and `previous` null; otherwise `version` is
      the bumped value it declined.
    - A closed release is refused by `--set`, `--build` and `--major`; a `--bump` that is a noop stays a noop on
      it.
    - A `--set` or `--major` that changed the note's version also records a line naming it in the note's `# History`
      journal, committed together with the version.
    - When the journal refuses that line, or the history verb cannot be resolved, the note is restored to its
      previous content, nothing is committed, and the error goes to stderr.

  Args:
    argv: Command-line arguments, excluding the program name.

  Returns:
    The exit code:

    - 0: a write, an unchanged version included, a `--bump` noop, or a `--check`.
    - 1: a refusal, printed as JSON with `status` `refused`: the release is closed, or a `--build` or `--major`
      met a `ValueError`, a version below the previous one, `--major` in a product judged by content, a version that
      cannot be located in a version file and a refused version setting included.
    - 2, with the reason on stderr: the note names no file, no product covers it, `--product` is unknown, the
      settings cannot be read, the History line cannot be recorded, or any other `ValueError` or `OSError`
      outside the refusals above.

  Raises:
    SystemExit: With code 2 on a usage error: a missing, unknown or malformed argument.
    VaultRootError: If the spec content root cannot be resolved.
    subprocess.CalledProcessError: If the commit fails.
  """

  # Contract:
  # A `--set` pins the version it writes: `spec_version_pinned: true` lands in the same commit as the version, and a
  # `--bump` on a pinned note MUST write and commit nothing, printing `{"status": "noop", ...}` and exiting 0.

  # Domain(spec.lifecycle):
  # # An operator-set version is pinned
  # A version an operator sets outright is a decision, not an arithmetic result, so it stands until the operator
  # sets another one: no later bump over the previous release replaces it, whether the bump would raise it or not.

  # Contract:
  # A `--bump` only ever raises the version a release note carries: a bumped value not above the note's current
  # `spec_version` MUST write and commit nothing, and the verb prints `{"status": "noop", ...}` and exits 0.
  # Callers MUST treat that status as success with the carried version standing; an operator-set version is
  # never lowered by a bump.

  # Contract:
  # `--major`, and `--build` of an unpinned release, MUST refuse a version below the higher of
  # `read_previous_version` and the highest closed release, and `--major` MUST also refuse a product judged by
  # content. A refusal prints the JSON object `{"status": "refused", "reason"}`, exits 1, and writes and commits
  # nothing.

  # Contract:
  # A `--bump` that would otherwise write a version below the highest closed release MUST exit 2 with the reason
  # on stderr, and writes and commits nothing.

  # Contract:
  # `--major` lifts a pinned version; `--build` leaves a pin standing and writes the pinned version unchanged.

  # Contract:
  # Repeating `--build` for the same build writes and commits nothing and reports `changed: false`.

  # Contract:
  # `--check` writes and commits nothing. It prints `{"version", "files", "matches"}` and exits 0 whether or
  # not the files match; `matches` is true when the product names no version files.

  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs release-version")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("note", type = Path)
  group = parser.add_mutually_exclusive_group(required = True)
  # waiver: argparse CLI signature -- option name and its attribute
  group.add_argument("--set", dest = "explicit")
  # waiver: argparse CLI signature -- option name
  group.add_argument("--build", type = _parse_build)
  # waiver: argparse CLI signature -- option name
  group.add_argument("--major", type = _parse_number)
  # waiver: argparse CLI signature -- option flag + standard argparse action
  group.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature -- option name
  group.add_argument("--bump", choices = PARTS)
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--product", default = "")
  args = parser.parse_args(argv)
  note: Path = args.note.resolve()

  # guard: a path that names no file has no frontmatter to write into
  if not note.is_file():
    sys.stderr.write(f"no such note: {note}\n")
    return 2

  # every form works under the note's own settings: the note path is the explicit start
  repo = spec_locator.query_settings_root(note.parent)
  try:
    if args.explicit is not None:
      return _write(repo, note, args.explicit, pin = True, journal = True)
    if args.bump:
      return _bump(repo, note, args.product, args.bump)

    # the other forms read the settings of the product the note sits under
    products = resolve_product.read_runtime_products(repo)
    _key, record = resolve_product.effective_record_by_path(
        repo, note.relative_to(repo).as_posix(), products = products)

    # guard: a note no product covers names no version files and no scheme
    if record is None:
      sys.stderr.write(f"no product covers {note}\n")
      return 2
    if args.check:
      return _check(repo, note, record)
    return _write_composed(repo, note, record, build = args.build, major = args.major)
  except (ValueError, OSError) as error:
    sys.stderr.write(f"{error}\n")
    return 2


def _parse_number(raw: str) -> int:
  """
  Parse a command-line number written in plain digits.

  Args:
    raw: The argument text.

  Returns:
    The number.

  Raises:
    argparse.ArgumentTypeError: If the text is not plain ASCII digits.
  """
  # guard: a version's number is written in plain digits
  if not (raw.isascii() and raw.isdecimal()):
    raise argparse.ArgumentTypeError(f"not a number: {raw!r}")
  return int(raw)


def _parse_build(raw: str) -> int:
  """
  Parse a command-line build number.

  Args:
    raw: The argument text.

  Returns:
    The build number, at least 1.

  Raises:
    argparse.ArgumentTypeError: If the text is not a number, or is below 1.
  """
  # guard: builds are numbered from one
  if (build := _parse_number(raw)) < 1:
    raise argparse.ArgumentTypeError("builds are numbered from 1")
  return build


def _check(repo: Path, note: Path, record: dict) -> int:
  """
  Report whether the version files read the version a release note carries.

  Notes:
    - Prints `{"version", "files", "matches"}` on stdout and writes nothing.

  Args:
    repo: The directory the version files are named relative to.
    note: The release's status note.
    record: The product's settings record.

  Returns:
    Exit code 0, whether or not the files match.

  Raises:
    ValueError: If the version files setting is refused.
    OSError: If the note cannot be read.
  """
  # what each version file reads, against the version the release carries
  version = read_current(spec_frontmatter.parse(note.read_text(encoding = _ENCODING))[0])
  states = version_files.read_states(repo, version_files.read_paths(record))
  matches = all(state[_VERSION] == version for state in states)
  print(json.dumps({ _VERSION: version, _FILES: states, _MATCHES: matches }, ensure_ascii = False))
  return 0


def _bump(repo: Path, note: Path, product: str, part: str) -> int:
  """
  Write a release's version as a bump over the version it builds on.

  Notes:
    - The product is read with the local settings overlay merged on.
    - Prints the JSON summary, noop or refusal on stdout.
    - A written version is committed.

  Args:
    repo: The directory holding the settings.
    note: The release's status note.
    product: The product's key.
    part: `major`, `minor` or `patch`.

  Returns:
    Exit code: 0 when written or on a noop, 1 when the release is closed, 2 on an unknown product. A version below
    the highest closed release is raised instead of returned, and the run then exits with 2.

  Raises:
    VersionBelowError: If a version about to be written is below the highest closed release.
    ValueError: If a setting or a version cannot be read, or a version file states no bare SemVer version.
    OSError: If a file cannot be read or written.
    subprocess.CalledProcessError: If the commit fails.
  """
  # guard: an unknown product has no previous version to bump from
  products = resolve_product.read_runtime_products(repo)
  if not (record := resolve_product.effective_record(repo, product, products = products)):
    sys.stderr.write(f"unknown product: {product!r}\n")
    return 2
  fm_values, _fm_end = spec_frontmatter.parse(note.read_text(encoding = _ENCODING))

  # guard: a composed version is never raised by content
  if version_files.read_scheme(record) == VersionSchemeKind.NUMBERS:
    print(json.dumps({ _STATUS: _STATUS_NOOP, _REASON: _MSG_COMPOSED, _VERSION: read_current(fm_values),
                       _PREVIOUS: None }))
    return 0

  # the version the release builds on, as the release remembers it once its builds wrote the files
  base = fm_values.get(ReleaseKey.VERSION_BASE, "").strip().strip("\"'")
  previous = base or read_previous_version(repo, record, note.parent.parent)
  version = bump(previous, part)

  # guard: an operator-set version is pinned; no bump ever replaces it, and nothing is written
  if flip_gate.is_true(fm_values, ReleaseKey.VERSION_PINNED):
    print(json.dumps({ _STATUS: _STATUS_NOOP, _REASON: _MSG_PINNED, _VERSION: version, _PREVIOUS: previous }))
    return 0

  # guard: a bump only ever moves the version up; a version at or above it stands and nothing is written
  if (reason := find_bump_noop_reason(note, version)) is not None:
    print(json.dumps({ _STATUS: _STATUS_NOOP, _REASON: reason, _VERSION: version, _PREVIOUS: previous }))
    return 0
  _require_not_below(version, _find_floor(None, note.parent.parent), VersionSchemeKind.DELTA)
  return _write(repo, note, version, previous = previous)


def _write_composed(repo: Path, note: Path, record: dict, *, build: int | None, major: int | None) -> int:
  """
  Write a build's version or a new first number onto a release note.

  Notes:
    - Prints the JSON summary or refusal on stdout.
    - A written version is committed.

  Args:
    repo: The directory holding the settings.
    note: The release's status note.
    record: The product's settings record.
    build: The build's number, None when not asked for.
    major: The new first number, None when the build form is asked for.

  Returns:
    Exit code: 0 on success, 1 on a refusal, a closed release and any `ValueError` of the write included, 2 when
    the History line cannot be recorded.

  Raises:
    OSError: If a file cannot be read or written.
    subprocess.CalledProcessError: If the commit fails.
  """
  fm_values, _fm_end = spec_frontmatter.parse(note.read_text(encoding = _ENCODING))

  # guard: a closed release's version is frozen, whatever the numbers would give
  if flip_gate.is_true(fm_values, Gate.RELEASED):
    return _write(repo, note, read_current(fm_values) or _FIRST_VERSION)

  # a version below the previous one, and a first number the scheme has no place for, are refusals, not failures
  try:
    if major is not None:
      return _write_major(repo, note, record, fm_values, major)
    return _write_build(repo, note, record, fm_values, build or 1)
  except ValueError as error:
    print(json.dumps({ _STATUS: _STATUS_REFUSED, _REASON: str(error) }, ensure_ascii = False))
    return 1


def _write_build(repo: Path, note: Path, record: dict, fm_values: dict, build: int) -> int:
  """
  Write one build's version onto a release note.

  Args:
    repo: The directory holding the settings.
    note: The release's status note.
    record: The product's settings record.
    fm_values: The note's parsed frontmatter.
    build: The build's number.

  Returns:
    Exit code: 0 on success, 1 on a refusal.

  Raises:
    ValueError: If the build's version is refused or cannot be read, or a version file states no bare SemVer
      version.
    OSError: If a file cannot be read or written.
    subprocess.CalledProcessError: If the commit fails.
  """
  version = read_build_version(repo, record, note, build)

  # guard: a pinned version stands whatever the version files state, so they are not read for it
  if flip_gate.is_true(fm_values, ReleaseKey.VERSION_PINNED) and version == read_current(fm_values):
    return _write(repo, note, version)

  # the version the release builds on is kept before the build overwrites the files that state it
  releases_dir = note.parent.parent
  base = None if fm_values.get(ReleaseKey.VERSION_BASE) else \
      find_base_version(repo, record, releases_dir, skip_missing = True)
  previous = read_previous_version(repo, record, releases_dir, skip_missing = True)
  return _write(repo, note, version, previous = previous, base = base)


def _write_major(repo: Path, note: Path, record: dict, fm_values: dict, major: int) -> int:
  """
  Write a release's version with a new first number set by the operator.

  Args:
    repo: The directory holding the settings.
    note: The release's status note.
    record: The product's settings record.
    fm_values: The note's parsed frontmatter.
    major: The new first number.

  Returns:
    Exit code: 0 on success, 1 on a refusal, 2 when the History line cannot be recorded.

  Raises:
    ValueError: If the product is judged by content, the version would be below the previous one, a version cannot
      be read, or a version file states no bare SemVer version.
    OSError: If a file cannot be read or written.
    subprocess.CalledProcessError: If the commit fails.
  """
  # guard: a version judged by content has no first number of its own to set
  if (scheme := version_files.read_scheme(record)) == VersionSchemeKind.DELTA:
    raise ValueError(_MSG_NO_MAJOR)

  # the release and build numbers stay; the operator's first number lifts a whole version set earlier
  last = fm_values.get(ReleaseKey.BUILD, "").strip()
  version = compose(major, int(note.parent.name), int(last) if last.isdecimal() else 0)
  previous = read_previous_version(repo, record, note.parent.parent, skip_missing = True)
  _require_not_below(version, previous, scheme)
  return _write(repo, note, version, pin = False, journal = True, previous = previous)


def _write(repo: Path, note: Path, version: str, *, pin: bool | None = None, journal: bool = False,
           previous: str | None = None, base: str | None = None) -> int:
  """
  Write a version onto a release note, commit it and print the outcome as JSON.

  Args:
    repo: The repository the write is committed into.
    note: The release's status note.
    version: The bare SemVer version to write.
    pin: True pins the version, False takes a pin off, None leaves it.
    journal: Whether a changed version is recorded in the note's History.
    previous: The previous version to report, or None.
    base: The base version to keep in the note, or None.

  Returns:
    Exit code: 0 on success, 1 when the release is closed, 2 when the History line cannot be recorded.

  Raises:
    ValueError: If `version` is not a bare SemVer version.
    OSError: If the note cannot be read or written.
    subprocess.CalledProcessError: If the commit fails.
  """
  original = note.read_text(encoding = _ENCODING)
  result = set_release_version(note, version, pin = pin)

  # guard: a refusal is reported as itself
  if result[_STATUS] == _STATUS_REFUSED:
    print(json.dumps(result))
    return 1

  # the version the release builds on is kept in the same write
  if base is not None:
    write_base_version(note, base)

  # an operator-set version leaves its own line in the note's journal, riding the version's commit; a journal
  # that refuses the line takes the version write back with it, so nothing is left uncommitted
  set_anew = spec_frontmatter.parse(original)[0].get(ReleaseKey.VERSION, "").strip() != version
  if journal and set_anew:
    try:
      history_journal.append_to_file(
          note, note_explainers.history_line(note, HistoryEvent.VERSION_SET, version = result[_VERSION]),
          repo = repo)
    except RuntimeError as error:
      spec_paths.write_text_atomic(note, original)
      sys.stderr.write(f"{error}\n")
      return 2

  # a write carries the summary, committed under the verb's own identity
  changed = result[_CHANGED] or base is not None
  if changed:
    commit_paths(repo, [ note ], author = VERSION_NAME,
                 subject = f"{VERSION_NAME}: {result[_VERSION]} on {note.parent.name}")
  print(json.dumps({
      _VERSION: result[_VERSION], _TAG: result[_TAG], _PREVIOUS: previous, _CHANGED: changed,
  }))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
