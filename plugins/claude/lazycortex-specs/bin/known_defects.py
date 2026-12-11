"""
Logic behind the `lazycortex-specs known-defects <release-note> [--cwd DIR]` verb.

Report which failures of a release's current test run are marked as known defects, and whether every mark names
bugs the release already left for a later release. The module only reads and writes nothing.
"""
from __future__ import annotations

import argparse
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

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import bug_candidates  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import ReleaseKey, SiblingDoc  # noqa: E402


_EXIT_NO_NOTE = 2

# The lines of a report: a run entry's heading, a heading above it, and the known-defect mark with its links
_ENTRY_RE = re.compile(r"^#### build\s+(\d+)\s*$")
_ANY_ENTRY_RE = re.compile(r"^#### build\b")
_UPPER_HEADING_RE = re.compile(r"^#{1,3} ")
_MARK_RE = re.compile(r"known defect:", re.IGNORECASE)
_LINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")
_MD_SUFFIX = ".md"

# Result keys
BUILD = "build"
ENTRY = "entry"
MARKS = "marks"
ALL_KNOWN = "all_known"
LINE = "line"
BUGS = "bugs"
UNKNOWN = "unknown"
KNOWN = "known"


def _read_build(values: dict) -> int | None:
  """
  Return the build number recorded in a release's frontmatter.

  Args:
    values: Parsed frontmatter of the release note.

  Returns:
    The build number, or `None` when the release records no numeric build.
  """

  raw = str(values.get(ReleaseKey.BUILD, "")).strip()

  # guard: a release with no build on record has no current run
  if not raw.isdigit():
    return None
  return int(raw)


def _find_entry_lines(lines: list[str], build: int) -> list[str] | None:
  """
  Return the lines of a build's entry in a test report, code fences left out.

  Args:
    lines: Lines of the test report.
    build: Number of the build whose `#### build` entry is wanted.

  Returns:
    The lines under that entry's heading up to the next run entry or higher heading, or `None` when the report
    has no entry for the build.
  """

  fenced = spec_frontmatter.fenced_lines(lines)

  # the heading of the build's own entry, outside any fence
  start = next(( i for i, line in enumerate(lines)
                 if not fenced[i] and (m := _ENTRY_RE.match(line.rstrip())) and int(m.group(1)) == build ), None)

  # guard: a report without the build's entry has nothing to read
  if start is None:
    return None

  # the entry runs to the next run entry or the next heading above it; its fenced lines are left out
  end = next(( i for i in range(start + 1, len(lines))
               if not fenced[i] and ( _ANY_ENTRY_RE.match(lines[i]) or _UPPER_HEADING_RE.match(lines[i]) ) ),
             len(lines))
  return [ lines[i] for i in range(start + 1, end) if not fenced[i] ]


def _normalize_link(target: str) -> str:
  """
  Return a wiki link target in its canonical `[[path]]` form.

  Args:
    target: Link target as written between the brackets, with or without the `.md` suffix.

  Returns:
    The target without surrounding whitespace and without the `.md` suffix, wrapped in double brackets.
  """

  path = target.strip()
  if path.endswith(_MD_SUFFIX):
    path = path[: -len(_MD_SUFFIX)]
  return f"[[{path}]]"


def _read_mark(line: str, start: int, accepted: set[str]) -> dict:
  """
  Read one known-defect mark from a report line.

  Args:
    line: Report line that carries the `known defect:` token.
    start: Index in the line right after the token.
    accepted: Normalized links of the bugs that count as known.

  Returns:
    The stripped line, the bugs it links after the token, those of them not accepted, and whether the mark counts
    as known: it names at least one bug and every named bug is accepted.
  """

  # the links after the token, each normalized, and those not counted
  bugs = [ _normalize_link(m.group(1)) for m in _LINK_RE.finditer(line, start) ]
  unknown = [ link for link in bugs if link not in accepted ]
  return { LINE: line.strip(), BUGS: bugs, UNKNOWN: unknown, KNOWN: bool(bugs) and not unknown }


def find_known_defects(repo: Path, release_note: Path) -> dict:
  """
  Find the known-defect marks in a release's current test run.

  Tell which failures of the run the report marks with `known defect:` outside code fences, and whether each
  mark names only bugs that exist in the catalog and that the release left for a later release. Nothing is
  written.

  Guarantees:
    - Only the report entry of the release's current build is read; other builds' entries never contribute marks,
      and lines inside code fences never count as marks.
    - A mark is known only when it links at least one bug and every linked bug is both an existing bug asset of the
      catalog (by type or alias) and listed among the bugs the release leaves for a later release.
    - `all_known` is true only when every mark is known.
    - A release with no recorded build, no test report, or no report entry for the current build yields no marks.
    - Nothing is written to the repository, the release note or the test report.

  Args:
    repo: Root of the repository whose catalog is searched for bugs.
    release_note: Path of the release note whose test report is read.

  Returns:
    A mapping with the current build number (`None` when the release records none), whether the report has an
    entry for that build, the marks found in it, and whether every mark is known. A release with no build or
    no entry has no marks and counts as all known.

  Raises:
    ValueError: If the catalog settings cannot be read.
  """

  # Domain(spec.lifecycle):
  # # A known defect does not hold the tests-passing gate
  # A test of the release's current test run that failed only on a defect the release already left to a bug for a
  # later release does not count as red, and so does not hold the tests-passing gate. It counts so only while every
  # bug the mark names exists and the release still lists it among the bugs left for later; the operator made that
  # choice under the defect in an earlier run, once that run's report was accepted. A mark naming no bug, or a bug
  # that is missing or not left for later, leaves the test red. A test that failed on such a defect and on anything
  # else is red.

  # Contract:
  # Only the report entry of the release's current build is read; the entries of other builds never contribute
  # marks, and lines inside code fences never count as marks.

  # Contract:
  # A mark is known only when it links at least one bug and every linked bug is both an existing bug asset of the
  # catalog (by type or alias) and listed among the bugs the release leaves for a later release.

  # Contract:
  # `all_known` is true only when every mark is known.

  # Contract:
  # A release with no recorded build, no test report, or no report entry for the current build yields no marks.

  # Contract:
  # The call never writes to the repository, the release note or the test report.

  values =spec_frontmatter.parse(spec_paths.read_text(release_note))[0]
  build = _read_build(values)
  report = release_note.parent / SiblingDoc.TEST_REPORT
  nothing: dict = { BUILD: build, ENTRY: False, MARKS: [], ALL_KNOWN: True }

  # guard: without a build on record or a report there is no run to read
  if build is None or not report.is_file():
    return nothing
  entry = _find_entry_lines(spec_paths.read_text(report).splitlines(), build)

  # guard: a report without the current build's entry has no marks
  if entry is None:
    return nothing

  # a bug counts when the release leaves it for later and it exists as a bug of the catalog
  deferred = { _normalize_link(m.group(1)) for link in spec_frontmatter.read_list(
      spec_paths.read_text(release_note), ReleaseKey.DEFERRED) if (m := _LINK_RE.search(link)) }
  existing = { bug[bug_candidates.LINK] for bug in bug_candidates.find_all_bugs(repo) }
  marks = [ _read_mark(line, m.end(), deferred & existing) for line in entry if (m := _MARK_RE.search(line)) ]
  return { BUILD: build, ENTRY: True, MARKS: marks, ALL_KNOWN: all(mark[KNOWN] for mark in marks) }


def main(argv: list[str]) -> int:
  """
  Run the `known-defects` verb and print its result as one JSON line.

  Args:
    argv: Command-line arguments after the verb name: the release note path relative to the settings root, and
      an optional `--cwd` directory.

  Returns:
    Exit code 0 after the result is printed, 2 when the release note does not exist, 1 when the catalog settings
    cannot be read.
  """

  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs known-defects")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("note")
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)
  root = spec_locator.query_settings_root(args.cwd)
  note = ( root / args.note ).resolve()

  # guard: the release note must exist
  if not note.is_file():
    sys.stderr.write(f"no such note: {note}\n")
    return _EXIT_NO_NOTE

  # the settings that name the catalog's products may be unreadable
  try:
    result = find_known_defects(root, note)
  except ValueError as error:
    sys.stderr.write(f"known-defects: {error}\n")
    return 1

  # the result as one JSON line
  print(json.dumps(result, ensure_ascii = False))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
