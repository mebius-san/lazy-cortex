"""
The build files of a release's reports.

A report of a release records one entry per build. Each entry lies in a file of its own beside the report's note, and
the note lists them. A report an earlier version wrote holds its entries in its own text.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path, PurePath
from urllib.parse import unquote

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Mapping, Sequence


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import attachment_folders  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_MD_SUFFIX = ".md"
_STEM = "build-{build}"
_STEM_RE = re.compile(r"build-(?P<build>\d+)")
_HEADING = "#### build {build}"
_ENTRY_RE = re.compile(r"^#### build[ \t]+(?P<build>\d+)[ \t]*$")
_H1_PREFIX = "# "
_PARTS_HEADING = "# Parts"
_GROUP_BUILD = "build"

# A target that names no file beside the document: an address, an absolute path or an anchor.
_FOREIGN_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|[/#]")


def split(text: str) -> tuple[str, dict[int, str]]:
  """
  Split a report's text into what stands outside its entries and the entries.

  Guarantees:
    - An entry that stands under one heading is an unbroken run of the text's own lines, with the blank lines around
      it dropped, the trailing whitespace of its last line removed, and one line feed at its end. Without that line
      feed it stands verbatim in the text.
    - A heading inside a code fence opens no entry and closes none.

  Args:
    text: The text, with or without frontmatter.

  Returns:
    The text without the entries, and each build's entry with its heading, blank lines around it dropped. A heading
    inside a code fence opens no entry.
  """

  # Contract:
  # An entry that stands under one heading is an unbroken run of the text's own lines, with the blank lines around
  # it dropped and one line feed at its end; its last line loses its trailing whitespace. Without that line feed the
  # entry stands verbatim in the text, so a caller may find it there and replace it.

  # Contract:
  # A heading inside a code fence is code: it NEVER opens an entry and NEVER closes one.

  end = spec_frontmatter.parse(text)[1]
  lines = text[end:].split("\n")
  fenced = spec_frontmatter.fenced_lines(lines)
  outside: list[str] = []
  entries: dict[int, list[str]] = {}
  current: int | None = None
  for index, line in enumerate(lines):
    heading = None if fenced[index] else _ENTRY_RE.match(line)
    if heading is not None:
      current = int(heading.group(_GROUP_BUILD))
    elif not fenced[index] and line.startswith(_H1_PREFIX):
      current = None
    ( outside if current is None else entries.setdefault(current, []) ).append(line)
  bodies = { build: "\n".join(rows).strip() + "\n" for build, rows in entries.items() }
  return text[:end] + "\n".join(outside), bodies


def append_to_entry(text: str, build: int, rows: Sequence[str]) -> str:
  """
  Add lines at the end of a build's entry.

  Args:
    text: The text of the report or of the build's own file.
    build: The build's number.
    rows: The lines to add.

  Returns:
    The text with the lines after a blank line below the entry's last text; an entry under several headings grows
    under the last of them, and a text without the entry stays as it is.
  """
  end = spec_frontmatter.parse(text)[1]
  lines = text[end:].split("\n")
  fenced = spec_frontmatter.fenced_lines(lines)
  current: int | None = None
  last: int | None = None

  # the entry's last line with text, under whichever of its headings stands last
  for index, line in enumerate(lines):
    heading = None if fenced[index] else _ENTRY_RE.match(line)
    if heading is not None:
      current = int(heading.group(_GROUP_BUILD))
    elif not fenced[index] and line.startswith(_H1_PREFIX):
      current = None
    if current == build and line.strip():
      last = index

  # guard: the text has no such entry
  if last is None:
    return text

  # a fence the entry leaves open is closed first, or the lines would read as code
  closer = spec_frontmatter.open_fence(lines[:last + 1])
  return text[:end] + "\n".join([
      *lines[:last + 1], *( [ closer ] if closer else [] ), "", *rows, *( lines[last + 1:] or [ "" ] ) ])


def open_entry(report: Path, build: int, rows: Sequence[str]) -> tuple[dict[Path, str], dict[Path, Path]]:
  """
  Lay out an entry for a build the report says nothing about.

  Guarantees:
    - A report that is not the note of its own folder stays one file, and no file is laid beside it.

  Args:
    report: The report's place; the file exists.
    build: The build's number.
    rows: The lines of the entry below its heading.

  Returns:
    The text of every file to write, and the files to remove because their entry moved into a folder, each with the
    place its entry takes. A report that is one file outside a folder of its own takes the entry into its text, above
    the entries it holds.

  Raises:
    OSError: When a file cannot be read.
    ValueError: When a file is not UTF-8 text.
  """

  # Contract:
  # A report that is not the note of its own folder stays one file: the entry goes into its text and NO file is laid
  # beside it.

  text = spec_paths.read_text(report)
  end = spec_frontmatter.parse(text)[1]
  lines = text[end:].split("\n")
  fenced = spec_frontmatter.fenced_lines(lines)
  entry = [ _HEADING.format(build = build), "", *rows ]

  # the newest build stands first; the first entry of a report closes the section of its title
  first = next(( index for index, line in enumerate(lines) if not fenced[index] and _ENTRY_RE.match(line) ), None)
  if first is None:
    tops = [ index for index, line in enumerate(lines) if not fenced[index] and line.startswith(_H1_PREFIX) ]
    first = tops[1] if len(tops) > 1 else None
  if first is None:
    grown = "\n".join([ text[end:].rstrip("\n"), "", *entry, "" ])
  else:
    grown = "\n".join([ *lines[:first], *entry, "", *lines[first:] ])
  if report.parent.name != report.stem:
    return { report: text[:end] + grown }, {}
  return divide(report, text[:end] + grown, {})


def list_builds(report: Path) -> list[tuple[int, Path]]:
  """
  List the builds a report records and the file that holds each entry.

  Guarantees:
    - The first pair is the newest build.
    - A build with a file of its own is answered by that file, not by the report's text.

  Args:
    report: The report.

  Returns:
    A `(build, file)` pair per entry, the newest build first; the file is the report itself for an entry in its own
    text. Empty when there is no report.

  Raises:
    OSError: When a file cannot be read.
    ValueError: When a file is not UTF-8 text.
  """

  # Contract:
  # The pairs run from the highest build number down, so the first pair is the newest build.

  # Contract:
  # A build with a file of its own is answered by that file, even while the report's text still holds an entry of it.

  # guard: a report nobody wrote records nothing
  if not report.is_file():
    return []
  files = dict.fromkeys(split(spec_paths.read_text(report))[1], report)
  files.update({ int(name.group(_GROUP_BUILD)): part for part in doc_parts.list_parts(report)
                 if (name := _STEM_RE.fullmatch(part.stem)) })
  return sorted(files.items(), reverse = True)


def find_entry(report: Path, build: int) -> Path | None:
  """
  Find the file that holds a build's entry.

  Args:
    report: The report.
    build: The build's number.

  Returns:
    The build's own file, or the report when the entry stands in its text; None when the report has no such entry.

  Raises:
    OSError: When a file cannot be read.
    ValueError: When a file is not UTF-8 text.
  """
  return dict(list_builds(report)).get(build)


def read_whole(report: Path) -> str:
  """
  Read a report with the entries of all its builds.

  Args:
    report: The report.

  Returns:
    The text of the report followed by the entries that lie in files of their own, the newest build first.

  Raises:
    OSError: When a file cannot be read.
    ValueError: When a file is not UTF-8 text.
  """
  text = spec_paths.read_text(report)
  apart = [ entry for _build, path in list_builds(report) if path != report
            for entry in split(spec_paths.read_text(path))[1].values() ]
  return "\n".join([ text.rstrip("\n") + "\n", *apart ]) if apart else text


def divide(report: Path, text: str, attached: Mapping[Path, int | None]) -> tuple[dict[Path, str], dict[Path, Path]]:
  """
  Lay a returned report out as its note and one file per build.

  Guarantees:
    - An entry whose text did not change is not written again.
    - An entry the returned text does not hold keeps its file, or leaves the text on disk for a file of its own.
    - The note's list of builds names every recorded build, those the returned text does not hold included.
    - The report's own place is always among the files to write.
    - A file is named for removal only when its entry is written at another place.

  Args:
    report: The report's place, the note of its own folder.
    text: The text of the returned report, its links spelled from the report's folder.
    attached: The places of the files returned with it, each with the build whose entry links it.

  Returns:
    The text of every file to write, and the files to remove because their entry moved into a folder, each with the
    place its entry takes.

  Raises:
    OSError: When a file cannot be read.
    ValueError: When a file is not UTF-8 text.
  """

  # Contract:
  # An entry whose text did not change is not written again, so a build nobody touched never shows as changed.

  # Contract:
  # An entry the returned text does not hold is NEVER lost: it keeps its file, or leaves the text on disk for a file
  # of its own.

  # Contract:
  # The list of builds in the report's note names every build the report records, those the returned text does not
  # hold included, so no build counts as taken out of the document.

  # Contract:
  # The report's own place is always among the files to write.

  # Contract:
  # A file is named for removal only when its entry is among the files to write at another place.

  # Domain(spec.lifecycle):
  # # Every build has its own report file
  # The reports of a release are divided by builds without anybody choosing the parts. A build's entry gets a file of
  # its own as soon as the build reports, and the report itself keeps the title, the discussion and the list of its
  # builds, the newest first. An entry with pictures or other files lies in a folder of its own together with them. A
  # returned report that leaves out an earlier entry does not lose it, and the list still names that build. A report
  # written before this rule is divided the next time a build reports.

  folder = report.parent
  outside, entries = split(text)
  held = dict(list_builds(report))
  legacy = split(spec_paths.read_text(report))[1] if report.is_file() else {}
  for build, entry in legacy.items():
    entries.setdefault(build, entry)
  written: dict[Path, str] = {}
  gone: dict[Path, Path] = {}
  places = { build: path for build, path in held.items() if path != report }
  for path in attached:
    # a build file returned under its own name is written by the landing itself, and only listed here
    if path.parent in ( folder, folder / path.stem ) and path.suffix == _MD_SUFFIX and (
        name := _STEM_RE.fullmatch(path.stem)):
      places[int(name.group(_GROUP_BUILD))] = path
  for build, entry in entries.items():
    stem = _STEM.format(build = build)
    old = places.get(build)
    has_files = build in attached.values() or _has_files(folder / stem, old)
    place = folder / stem / f"{stem}{_MD_SUFFIX}" if has_files else old or folder / f"{stem}{_MD_SUFFIX}"
    body = _respell(entry, folder / stem) if place.parent != folder else entry
    before = split(spec_paths.read_text(old))[1].get(build) if old is not None and old.is_file() else None
    places[build] = place
    if old is not None and old != place:
      gone[old] = place

    # guard: an entry that stands as it stood is nobody's change
    if body == before and old == place:
      continue
    written[place] = doc_parts.compose(report, old if old is not None and old.is_file() else place, body)
  written[report] = _list_builds(outside, { build: place.relative_to(folder).as_posix()
                                            for build, place in places.items() })
  return written, gone


def list_outgrown(report: Path, attached: Mapping[Path, int | None]) -> list[Path]:
  """
  List the build files that lie beside their report and need a folder of their own.

  Args:
    report: The report's place, the note of its own folder.
    attached: The places of the files returned with it, each with the build whose entry links it.

  Returns:
    The file of each build that gets a returned file or whose folder already holds one, the newest build first;
    a build file that is itself returned is left out.

  Raises:
    OSError: When a file cannot be read.
    ValueError: When a file is not UTF-8 text.
  """
  folder = report.parent
  return [ path for build, path in list_builds(report)
           if path == folder / f"{_STEM.format(build = build)}{_MD_SUFFIX}" and path not in attached
           and ( build in attached.values() or _has_files(path.with_suffix(""), path) ) ]


def _has_files(folder: Path, own: Path | None) -> bool:
  """
  Tell whether a build's folder holds anything besides the build's own file.

  Args:
    folder: The build's folder.
    own: The build's file, or None.

  Returns:
    True when the folder exists and holds another file.

  Raises:
    OSError: When the folder cannot be listed.
  """
  return folder.is_dir() and any(place != own for place in folder.iterdir())


def _respell(entry: str, home: Path) -> str:
  """
  Spell the relative links of an entry from the folder of its build.

  Args:
    entry: The entry, its links spelled from the report's folder, or already from the build's folder.
    home: The build's folder.

  Returns:
    The entry with every link to a neighbouring file following it into the folder.
  """
  # a target naming no neighbour is left as it stands
  def _target(target: str, _build: int | None) -> str | None:
    if not target or _FOREIGN_RE.match(target):
      return None

    # a writer that copied an entry back spells its links from where the entry lies now
    place = unquote(target.partition("#")[0])
    if ( home / place ).exists() and not ( home.parent / place ).exists():
      return None
    return PurePath(os.path.relpath(target, home.name)).as_posix()
  return "\n".join(attachment_folders.rewrite_links(entry.split("\n"), _target))


def _list_builds(text: str, places: Mapping[int, str]) -> str:
  """
  Put the list of builds into the text of a report's note.

  Args:
    text: The report's text without its entries.
    places: Each build's file relative to the report's folder.

  Returns:
    The text with its `# Parts` section naming every build, the newest first, right after the section of the title;
    the same text when there is no build.
  """
  # guard: a report without a build has nothing to list
  if not places:
    return text
  end = spec_frontmatter.parse(text)[1]
  lines = text[end:].split("\n")
  fenced = spec_frontmatter.fenced_lines(lines)
  tops = [ index for index, line in enumerate(lines) if not fenced[index] and line.startswith(_H1_PREFIX) ]

  # the earlier list goes, whatever it named
  own = next(( index for index in tops if lines[index].strip() == _PARTS_HEADING ), None)
  if own is not None:
    after = next(( index for index in tops if index > own ), len(lines))
    lines[own:after] = []
    tops = [ index for index in tops if index < own ] + [ index - after + own for index in tops if index >= after ]

  # the list stands between the title's section and whatever follows it
  split_at = tops[1] if len(tops) > 1 else len(lines)
  above, below = "\n".join(lines[:split_at]).rstrip("\n"), "\n".join(lines[split_at:]).lstrip("\n")
  rows = [ f"- [{_STEM.format(build = build)}]({places[build]})" for build in sorted(places, reverse = True) ]
  listed = "\n".join([ _PARTS_HEADING, *rows ])
  return text[:end] + f"{above}\n\n{listed}\n" + (f"\n{below}" if below else "")
