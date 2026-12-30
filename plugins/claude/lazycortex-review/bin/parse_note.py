"""
The `parse-note` command: the structural report of a review document and of its parts, as JSON.

The report itself is `review_note_ops.build_report`; this module adds the document's job markers, its review class and
the reports of its parts.
"""
from __future__ import annotations

import argparse
import json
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
import review_locator as _review_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import core_settings as _core_settings  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_class as _doc_class  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import finalize as _finalize  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import job_markers as _job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
import review_coordinator_dispatch as _coordinator_dispatch  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_note_ops as _note_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import send_back as _send_back  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from errors import GitOpsError, SettingsReadError  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from keys import JobKey, JobMarker  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The entries of a part's report that hold the operator's answer, and everything it carries over from the structural
# report.
# waiver: the structural report's own vocabulary, spelled where the report is built
_ANSWER_REPORT_KEYS = ( "ticked_question_options", "multi_ticked_questions", "both_ticked_candidates" )
# waiver: the structural report's own vocabulary, spelled where the report is built
_PART_REPORT_KEYS = ( "sections", "callouts", "agent_callouts", *_ANSWER_REPORT_KEYS )

# The report's entry with the send-back items of the document and its parts
_SEND_BACK_ITEMS = "send_back_items"


def _build_part_reports(repo: Path, note: Path) -> list[dict]:
  """
  Report the parts of a document in which somebody left something to act on.

  Args:
    repo: The checkout worked in.
    note: The document under review.

  Returns:
    One entry per part that the review changed, that the operator edited, or that holds an open question, a ticked
    answer or a command. When nobody can tell what the operator edited, every part has its entry, with
    `operator_edited` null.
  """
  states = _note_ops.list_part_states(note)

  # guard: a document without parts has nothing to report, and git is not asked
  if not states:
    return []

  # what the operator edited is read once for all the parts; settings or a git that cannot be read leave it unknown
  edited: list[Path] | None = None
  try:
    settings = _coordinator_dispatch.load_settings(_core_settings.query_settings_root_for(note))
    edited = _coordinator_dispatch.list_operator_parts(repo, note, settings)
  except (RuntimeError, GitOpsError, OSError) as error:
    sys.stderr.write(f"parse-note: edited parts unknown: {error}\n")
  entries = []
  for state in states:
    part = note.parent / state.place
    report = _note_ops.build_report(part.read_text(encoding = "utf-8"))
    kept = { key: report[key] for key in _PART_REPORT_KEYS }
    is_edited = None if edited is None else part in edited
    if (state.is_changed or state.is_waiting or state.has_command or is_edited is not False
        or any(kept[key] for key in _ANSWER_REPORT_KEYS)):
      entries.append({
          "place": state.place, "changed": state.is_changed, "waiting": state.is_waiting,
          "open_command": state.has_command, "operator_edited": is_edited, **kept,
      })
  return entries


def main(argv: list[str]) -> int:
  """
  Print the structural report for a review document as JSON to stdout.

  The banner's boxes are read by the document's review class, resolved from the merged settings nearest to the
  document. The report also carries that class entry and the `coordination_rules` path from the same settings. When
  the settings cannot be read, the class is unknown and every banner box reports `kind: null`, and both
  `review_class` and `coordination_rules` are reported as `null`. The
  reported job markers come from the checkout the command works in, except the verdict and the source sections, which
  are the ones recorded for the document's own repository root.

  Args:
    argv: Command-line arguments, excluding the program name; `--repo` names a directory inside the repository
      (default: `$LAZY_REPO_ROOT`, then the working directory), and the checkout it sits in is the one worked in.

  Returns:
    Exit code: always `0` — a structurally broken document is reported as `parse_failed: true`
    data, never an exception; only a missing file (an operator/caller mistake, not a document
    defect) exits non-zero.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-review parse-note")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("file")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--repo", default = None)
  args = parser.parse_args(argv)

  # `file` resolves against the root of the checkout `--repo`, `$LAZY_REPO_ROOT` or the cwd sits in, unless it is
  # already absolute (pathlib drops the left operand of `/` when the right one is absolute)
  repo = _review_locator.query_repo_root(args.repo)
  file_path = (repo / args.file).resolve()

  # guard: a missing document cannot be reported on
  if not file_path.is_file():
    sys.stderr.write(f"file not found: {file_path}\n")
    return 2

  # the banner's boxes are read by the document's class; settings or a core that cannot be read leave it unknown
  report: bool | None
  review_class: dict | None = None
  coordination_rules: str | None = None
  try:
    settings_root = _core_settings.query_settings_root_for(file_path)
    settings = _core_settings.read_merged_sections(settings_root, JobKey.REVIEW)
    review_class = _doc_class.class_for_file(settings, settings_root, file_path)
    report = (review_class or {}).get(JobKey.REPORT) is True
    coordination_rules = settings.get(JobKey.REVIEW, {}).get(JobKey.COORDINATION_RULES) or None
  except (SettingsReadError, RuntimeError):
    report = None

  # the cycle's verdicts are keyed by the document's repository root, whatever `--repo` names
  markers = _job_markers.read(repo, file_path)
  verdicts = _job_markers.read(_finalize.query_repo_root_for(file_path), file_path)
  markers[JobMarker.VERDICT] = verdicts[JobMarker.VERDICT]
  markers[JobMarker.SOURCE_SECTIONS] = verdicts[JobMarker.SOURCE_SECTIONS]

  # build the structural report, the send-back items of the parts among the document's own, the parts' reports beside
  # it, and print it as JSON
  note_report = _note_ops.build_report(
      file_path.read_text(encoding = "utf-8"), markers, report = report,
      review_class = review_class, coordination_rules = coordination_rules,
  )
  note_report[_SEND_BACK_ITEMS] += [
      { "file": part.relative_to(file_path.parent).as_posix(), **entry }
      for part, text in dict.fromkeys(( part, text ) for part, text, _item in _send_back.find_part_items(file_path))
      for entry in _note_ops.build_send_back_report(text, _fm.parse(text)[1])
  ]
  print(json.dumps(
      { **note_report, "parts": _build_part_reports(repo, file_path) },
      indent = 2,
  ))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
