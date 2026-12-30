"""
Logic behind the `lazycortex-specs known-defects <release-note> [--cwd DIR]` verb.

Report which failures of a release's current test run are marked as known defects or name the defects they failed
on, and whether every such line names only bugs the release left for a later release. The module only reads and
writes nothing.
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

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import bug_candidates  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import report_builds  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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

# The lines of a report: a build entry's heading, a run's heading inside it, a heading above it, the known-defect
# mark with its links, and the token naming a defect proposed in the run by its slug, backticks allowed and never
# ending in `.` or `-`, so sentence punctuation stays out; `defect:` inside `known defect:` is no such token
_ENTRY_RE = re.compile(r"^#### build\s+(\d+)\s*$")
_ANY_ENTRY_RE = re.compile(r"^#### build\b")
_RUN_RE = re.compile(r"^##### run\b")
_UPPER_HEADING_RE = re.compile(r"^#{1,3} ")
_MARK_RE = re.compile(r"known defect:", re.IGNORECASE)
_DEFECT_RE = re.compile(r"(?<!known )\bdefect:\s*`?([A-Za-z0-9](?:[\w.-]*\w)?)`?", re.IGNORECASE)
_LINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")
_MD_SUFFIX = ".md"

# Result keys
BUILD = "build"
ENTRY = "entry"
MARKS = "marks"
ALL_KNOWN = "all_known"
LINE = "line"
BUGS = "bugs"
DEFECTS = "defects"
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


def _find_run_lines(lines: list[str], build: int) -> list[str] | None:
  """
  Return the lines of the newest run in a build's entry of a test report, code fences left out.

  Args:
    lines: Lines of the test report.
    build: Number of the build whose `#### build` entry is wanted.

  Returns:
    The lines of the entry's first `##### run` block, up to the next run heading; the whole entry, up to the next
    build entry or higher heading, when it holds no run heading; `None` when the report has no entry for the build.
  """

  fenced = spec_frontmatter.fenced_lines(lines)

  # the heading of the build's own entry, outside any fence
  start = next(( i for i, line in enumerate(lines)
                 if not fenced[i] and (m := _ENTRY_RE.match(line.rstrip())) and int(m.group(1)) == build ), None)

  # guard: a report without the build's entry has nothing to read
  if start is None:
    return None

  # the entry runs to the next build entry or the next heading above it
  end = next(( i for i in range(start + 1, len(lines))
               if not fenced[i] and ( _ANY_ENTRY_RE.match(lines[i]) or _UPPER_HEADING_RE.match(lines[i]) ) ),
             len(lines))

  # the runs of the entry, newest first; an entry an earlier version wrote without them is one run
  runs = [ i for i in range(start + 1, end) if not fenced[i] and _RUN_RE.match(lines[i]) ]
  if runs:
    start, end = runs[0], ( runs[1] if len(runs) > 1 else end )

  # the lines of the run, its fenced lines left out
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


def _read_mark(line: str, accepted: set[str], by_slug: dict[str, list[str]]) -> dict:
  """
  Read the known-defect mark and the defect tokens of one report line.

  Args:
    line: Report line that carries the `known defect:` token, a `defect:` token, or both.
    accepted: Normalized links of the bugs that count as known.
    by_slug: Links of the accepted bugs, grouped by the slug of each bug's folder.

  Returns:
    The stripped line; the bugs it names, those the mark links followed by those its defect slugs resolve to; the
    slugs its defect tokens name; the links and slugs not counted; and whether the line counts as known: it names
    at least one bug or defect and every one of them counts.
  """

  # the links after the known-defect token, each normalized, and those not counted
  mark = _MARK_RE.search(line)
  linked = [ _normalize_link(m.group(1)) for m in _LINK_RE.finditer(line, mark.end()) ] if mark else []
  unknown = [ link for link in linked if link not in accepted ]

  # each defect slug counts when exactly one accepted bug has it
  slugs = [ m.group(1) for m in _DEFECT_RE.finditer(line) ]
  resolved = [ by_slug[slug][0] for slug in slugs if len(by_slug.get(slug, [])) == 1 ]
  unknown += [ slug for slug in slugs if len(by_slug.get(slug, [])) != 1 ]
  return { LINE: line.strip(), BUGS: linked + resolved, DEFECTS: slugs, UNKNOWN: unknown,
           KNOWN: bool(linked or slugs) and not unknown }


def find_known_defects(repo: Path, release_note: Path) -> dict:
  """
  Find the known-defect marks and the defect tokens in a release's current test run.

  Tell which failures of the run the report marks with `known defect:` or names by `defect: <slug>` outside code
  fences, and whether each such line names only bugs that exist in the catalog and that the release left for a
  later release. Nothing is written.

  Guarantees:
    - Only the newest run of the report entry of the release's current build is read — its first `##### run`
      block, or the whole entry when it holds no run heading; other runs and other builds' entries never contribute
      marks, and lines inside code fences never count as marks.
    - A line carrying `known defect:` or a `defect:` token is a mark; the `defect:` inside `known defect:` is no
      token.
    - A mark is known only when it names at least one bug or defect, every linked bug is both an existing bug asset
      of the catalog (by type or alias) and listed among the bugs the release leaves for a later release, and every
      defect slug is the folder slug of exactly one such bug.
    - `all_known` is true only when every mark is known.
    - A release with no recorded build, no test report, or no report entry for the current build yields no marks.
    - Nothing is written to the repository, the release note or the test report.

  Args:
    repo: Root of the repository whose catalog is searched for bugs.
    release_note: Path of the release note whose test report is read.

  Returns:
    A mapping with the current build number (`None` when the release records none), whether the report has an
    entry for that build, the marks found in it with the bugs and defect slugs each names, and whether every mark
    is known. A release with no build or no entry has no marks and counts as all known.

  Raises:
    ValueError: If the catalog settings cannot be read.
    OSError: If a file cannot be read.
  """

  # Domain(spec.lifecycle):
  # # A known defect does not hold the tests-passing gate
  # A test of the release's current test run does not count as red, and so does not hold the tests-passing gate,
  # when its line in the report names every defect it failed on and each of them is left to a bug. A line names a
  # defect in one of two ways: the mark `known defect:` with a link to a bug that the release had already left for
  # later when the run began, or the token `defect:` with the slug of a defect proposed in that very run. The current
  # run is the newest run of the current build: an earlier run of the same build no longer speaks for its tests.
  # A named bug counts only while it exists as a bug asset and the release lists it among the bugs left for later;
  # a named slug counts only while it is the folder name of exactly one such bug. A line that names nothing, or
  # names a bug or a slug that does not count, leaves the test red.
  # The operator's choice under a proposed defect settles the rest. Choosing to leave it to the bug puts that bug
  # among the bugs left for later once the report is accepted, and that choice alone makes the tests of the current
  # run that failed on the defect not red, with no further run and no rebuild. Choosing to fix the defect in this
  # release leaves those tests red. A test that failed on such a defect and also on anything not left to a bug is
  # red.

  # Contract:
  # Only the newest run of the report entry of the release's current build is read: the entry's first `##### run`
  # block, or the whole entry when it holds no run heading. Earlier runs and the entries of other builds never
  # contribute marks, and lines inside code fences never count as marks.

  # Contract:
  # A line carrying `known defect:` or a `defect: <slug>` token is a mark; the `defect:` inside `known defect:` is no
  # token. A mark is known only when it names at least one bug or defect, every linked bug is both an existing bug
  # asset of the catalog (by type or alias) and listed among the bugs the release leaves for a later release, and
  # every defect slug is the folder slug of exactly one such bug.

  # Contract:
  # `all_known` is true only when every mark is known.

  # Contract:
  # A release with no recorded build, no test report, or no report entry for the current build yields no marks.

  # Contract:
  # The call never writes to the repository, the release note or the test report.

  values = spec_frontmatter.parse(spec_paths.read_text(release_note))[0]
  build = _read_build(values)
  report = doc_paths.locate(release_note.parent, SiblingDoc.TEST_REPORT)
  nothing: dict = { BUILD: build, ENTRY: False, MARKS: [], ALL_KNOWN: True }

  # guard: without a build on record or a report there is no run to read
  if build is None or not report.is_file():
    return nothing
  run = _find_run_lines(report_builds.read_whole(report).splitlines(), build)

  # guard: a report without the current build's entry has no marks
  if run is None:
    return nothing

  # a bug counts when the release leaves it for later and it exists as a bug of the catalog
  deferred = { _normalize_link(m.group(1)) for link in spec_frontmatter.read_list(
      spec_paths.read_text(release_note), ReleaseKey.DEFERRED) if (m := _LINK_RE.search(link)) }
  accepted: set[str] = set()
  by_slug: dict[str, list[str]] = {}
  for bug in bug_candidates.find_all_bugs(repo):
    if bug[bug_candidates.LINK] in deferred:
      accepted.add(bug[bug_candidates.LINK])
      by_slug.setdefault(bug[bug_candidates.SLUG], []).append(bug[bug_candidates.LINK])
  marks = [ _read_mark(line, accepted, by_slug) for line in run
            if _MARK_RE.search(line) or _DEFECT_RE.search(line) ]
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
