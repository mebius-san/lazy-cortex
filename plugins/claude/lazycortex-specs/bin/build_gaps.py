"""
The completeness of a release's build: the tasks of the plan its report is silent about.

The coordinator asks here once a build has reported, before the review of the report opens.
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
import doc_parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import note_explainers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import report_builds  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
from spec_lockit import Lockit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import ReleaseKey, SiblingDoc, Stage, StageKey  # noqa: E402


# What the coordinator does next.
_REVIEW = "review"
_CONTINUE = "continue"
_UNFINISHED = "unfinished"

# The answer's fields.
_BUILD = "build"
MISSING = "missing"
_ACTION = "action"
_TOUCHED = "touched"
TASK = "task"
_TITLE = "title"
FILE = "file"

# The named groups of the two patterns below.
_GROUP_MARKS = "marks"
_GROUP_LABEL = "label"

# The heading of the plan's list of tasks and its level.
_TASKS_HEADING = "## Tasks"
_TASKS_LEVEL = 2
# A heading, and a heading whose text starts with one word and a number.
_HEADING_RE = re.compile(r"^(?P<marks>#{1,6}) +(?P<title>\S.*?)\s*$")
_LABEL_RE = re.compile(r"(?P<label>[^\W\d_]+ +\d+)(?!\d)")

# What parts a task's number from the rest of its title.
_TITLE_EDGE = " \t.:)—–-"

_UNFINISHED_LINE = "- [ ] {title} #review/send-back"
_INTRO = "report.unfinished-tasks"

_EXIT_OK = 0
_EXIT_FAILED = 2


def find_gaps(repo: Path, note: Path) -> dict:
  """
  Find the tasks of a release's plan that the report of its current build does not name.

  Guarantees:
    - `continue` is answered only while the release note does not name the current build as continued.
    - The missing tasks stand in the order the plan is carried out: the plan note's own first, then those of its
      parts as its list orders them.

  Args:
    repo: The settings root the paths are relative to.
    note: The release note.

  Returns:
    The `build`, the `missing` tasks in the plan's order, each with its `task`, its `title` and the `file` of the
    plan that holds it, and the `action`: `review` when nothing is missing or there is nothing to compare,
    `continue` when the build has not been continued for it yet, `unfinished` when it has.

  Raises:
    OSError: When a file cannot be read.
    ValueError: When a file is not UTF-8 text.
  """

  # Contract:
  # `continue` is answered only while the release note does not name the current build as continued, so a build is
  # continued once at most.

  # Contract:
  # The missing tasks stand in the order the plan is carried out: the plan note's own first, then those of its parts
  # as its list orders them.

  # Domain(spec.lifecycle):
  # # A build answers for every task of its plan
  # When a build has reported, the tasks of its approved plan are compared with its report. A task is a heading of
  # the second or third level that starts with a word and a number. In the plan's note only the headings in its list
  # of tasks count, while in a part of the plan every such heading counts, except one that only groups the tasks
  # below it. The report answers for a task by naming its word and number, whether it was done, could not be done for
  # a stated reason, or was done by an earlier build. When two tasks of the plan bear the same word and number, the
  # report has to name the title of each as well. When the report is silent about a task, the build is continued once
  # by itself with the list of the missed tasks, and the review of the report waits. A build that has no entry in the
  # report is silent about every task. What is still missing after that goes into the report as unfinished, each task
  # with a box that sends it back. A continued build that still has no entry gets one made of those tasks. A release
  # without an approved plan, or a continued build without any report, has nothing to compare.

  values = spec_frontmatter.parse(spec_paths.read_text(note))[0]
  build = _read_number(values.get(ReleaseKey.IMPL_BUILD))
  nothing: dict = { _BUILD: build, MISSING: [], _ACTION: _REVIEW }
  plan = doc_paths.locate(note.parent, SiblingDoc.CODE_PLAN)

  # guard: only an approved plan says what the build owed
  if build is None or not plan.is_file() or \
      spec_frontmatter.parse(spec_paths.read_text(plan))[0].get(StageKey.STAGE) != Stage.APPROVED:
    return nothing
  report = doc_paths.locate(note.parent, SiblingDoc.CODE_REPORT)
  holder = report_builds.find_entry(report, build)

  # the build is continued by itself once
  is_continued = _read_number(values.get(ReleaseKey.BUILD_CONTINUED)) == build

  # guard: a continued build without any report has no place to name its unfinished tasks in
  if is_continued and not report.is_file():
    return nothing
  entry = "" if holder is None else _read_prose(report_builds.split(spec_paths.read_text(holder))[1].get(build, ""))
  tasks = _list_tasks(repo, plan)
  labels = [ task[TASK].casefold() for task in tasks ]
  missing = [
      task for task in tasks
      if not _is_named(task, entry, is_shared = labels.count(task[TASK].casefold()) > 1)
  ]
  if not missing:
    return nothing
  return { _BUILD: build, MISSING: missing, _ACTION: _UNFINISHED if is_continued else _CONTINUE }


def record(repo: Path, note: Path) -> dict:
  """
  Write the tasks still missing after the build was continued into the report as unfinished.

  Guarantees:
    - Every file written is named under `touched`, and nothing is committed.
    - A repeated call writes nothing more.
    - Each unfinished task is an unticked box tagged `#review/send-back`.
    - A build file written to is marked as changed for the review of the report.
    - A continued build the report holds no entry for gets one made of its unfinished tasks.

  Notes:
    - Writes the files of the report and never commits.

  Args:
    repo: The settings root the paths are relative to.
    note: The release note.

  Returns:
    The answer of `find_gaps` with the repo-relative files written under `touched`, empty when nothing was.

  Raises:
    OSError: When a file cannot be read or written.
    ValueError: When a file is not UTF-8 text or the language of the report cannot be resolved.
    RuntimeError: When the language of the report cannot be resolved.
  """

  # Contract:
  # NEVER commits: every file written is named under `touched` for the caller to commit.

  # Contract:
  # A task written as unfinished counts as named by the entry, so a repeated call writes nothing more.

  # Contract:
  # Each unfinished task is written as an unticked box tagged `#review/send-back`, which the review reads to send the
  # task back.

  # Contract:
  # An entry written in a build's own file marks that file as changed, so the review of the report shows it.

  # Contract:
  # A continued build that the report holds no entry for gets an entry made of its unfinished tasks, so a build that
  # still owes a task never stays absent from its report.

  answer = { **find_gaps(repo, note), _TOUCHED: [] }

  # guard: only what a continued build still owes is written down
  if answer[_ACTION] != _UNFINISHED:
    return answer
  report = doc_paths.locate(note.parent, SiblingDoc.CODE_REPORT)
  holder = report_builds.find_entry(report, answer[_BUILD])
  intro = Lockit.text(_INTRO, note_explainers.lang_for_note(report))
  rows = [ _UNFINISHED_LINE.format(title = task[_TITLE]) for task in answer[MISSING] ]
  owed = [ intro, "", *rows ]

  # a report that never spoke of the build gets the entry the build owed
  written: dict[Path, str] = {}
  gone: dict[Path, Path] = {}
  if holder is None:
    written, gone = report_builds.open_entry(report, answer[_BUILD], owed)
  else:
    grown = report_builds.append_to_entry(spec_paths.read_text(holder), answer[_BUILD], owed)
    written[holder] = doc_parts.mark_changed(grown) if holder != report else grown
  for path, text in written.items():
    path.parent.mkdir(parents = True, exist_ok = True)
    spec_paths.write_text_atomic(path, text)
  for path in gone:
    path.unlink()
  answer[_TOUCHED] = [ path.relative_to(repo).as_posix() for path in ( *written, *gone ) ]
  return answer


def _list_tasks(repo: Path, plan: Path) -> list[dict[str, str]]:
  """
  List the tasks of a plan in the order they are carried out.

  Args:
    repo: The settings root the paths are relative to.
    plan: The plan.

  Returns:
    One record per task: the note's own tasks first, then those of its parts in the order the note lists them.

  Raises:
    OSError: When a file cannot be read.
  """
  tasks: list[dict[str, str]] = []
  for path in ( plan, *doc_parts.list_in_order(plan) ):
    is_open = path != plan
    text = spec_paths.read_text(path)
    lines = text[spec_frontmatter.parse(text)[1]:].split("\n")
    fenced = spec_frontmatter.fenced_lines(lines)
    for index, line in enumerate(lines):
      heading = None if fenced[index] else _HEADING_RE.match(line)

      # guard: only a heading opens or closes the list of tasks
      if heading is None:
        continue
      level = len(heading[_GROUP_MARKS])
      if path == plan and level <= _TASKS_LEVEL:
        is_open = line.strip() == _TASKS_HEADING
        continue
      label = _LABEL_RE.match(heading[_TITLE])

      # guard: a stage of the plan only groups the tasks below it
      if level == _TASKS_LEVEL and _has_tasks(lines[index + 1:], fenced[index + 1:]):
        continue
      if is_open and label is not None and level in ( _TASKS_LEVEL, _TASKS_LEVEL + 1 ):
        tasks.append({ TASK: " ".join(label[_GROUP_LABEL].split()), _TITLE: heading[_TITLE],
                       FILE: path.relative_to(repo).as_posix() })
  return tasks


def _has_tasks(lines: list[str], fenced: list[bool]) -> bool:
  """
  Tell whether the section opened right above some lines holds tasks of its own.

  Args:
    lines: The lines below the section's heading, to the end of the text.
    fenced: Whether each of them lies in a code fence.

  Returns:
    True when a task's heading one level below stands before the next heading of the section's level.
  """
  for line, is_fenced in zip(lines, fenced, strict = True):
    heading = None if is_fenced else _HEADING_RE.match(line)
    if heading is None:
      continue
    level = len(heading[_GROUP_MARKS])
    if level <= _TASKS_LEVEL:
      return False
    if level == _TASKS_LEVEL + 1 and _LABEL_RE.match(heading[_TITLE]):
      return True
  return False


def _is_named(task: dict[str, str], entry: str, *, is_shared: bool) -> bool:
  """
  Tell whether a report's entry answers for a task.

  Args:
    task: The task.
    entry: The entry without its code fences.
    is_shared: Whether another task of the plan bears the same word and number.

  Returns:
    True when the entry names the task's word and number and, for a shared one, the rest of its title too.
  """
  if not re.search(rf"(?<!\w){_spell(task[TASK])}(?!\d)", entry, re.IGNORECASE):
    return False
  label = _LABEL_RE.match(task[_TITLE])
  rest = task[_TITLE][label.end():].strip(_TITLE_EDGE) if label is not None and is_shared else ""
  return " ".join(rest.split()).casefold() in " ".join(entry.split()).casefold()


def _spell(label: str) -> str:
  """
  Build the pattern that finds a task's label in prose.

  Args:
    label: The word and the number.

  Returns:
    The pattern, any blank between the two.
  """
  word, number = label.split()
  return rf"{re.escape(word)}\s+{number}"


def _read_prose(entry: str) -> str:
  """
  Read an entry without its code fences.

  Args:
    entry: The entry's text.

  Returns:
    The lines outside every fence.
  """
  lines = entry.split("\n")
  fenced = spec_frontmatter.fenced_lines(lines)
  return "\n".join(line for index, line in enumerate(lines) if not fenced[index])


def _read_number(value: str | None) -> int | None:
  """
  Read a build number from a frontmatter value.

  Args:
    value: The value, or None.

  Returns:
    The number; None when the value names none or zero.
  """
  text = str(value or "").strip()
  return ( int(text) or None ) if text.isascii() and text.isdecimal() else None


def main(argv: list[str]) -> int:
  """
  Print the tasks a build's report is silent about, as one JSON line.

  Args:
    argv: Command-line arguments, excluding the program name: the release note relative to the settings root,
      `--record` to write the tasks a continued build still owes into its report, and `--cwd`.

  Returns:
    Exit code: 0 with the answer printed, 2 on a failure.

  Raises:
    SystemExit: With code 2, when an argument is missing or unknown.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs build-gaps")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("note")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--record", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)
  try:
    repo = spec_locator.query_settings_root(args.cwd).resolve()
    note = ( repo / args.note ).resolve()
    answer = record(repo, note) if args.record else find_gaps(repo, note)
  except (OSError, ValueError, RuntimeError) as error:
    sys.stderr.write(f"build-gaps: {error}\n")
    return _EXIT_FAILED
  print(json.dumps(answer, ensure_ascii = False))
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
