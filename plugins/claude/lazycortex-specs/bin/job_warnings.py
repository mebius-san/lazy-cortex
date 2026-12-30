"""
Reporting of what a job of a note was started without, and the `lazycortex-specs job-warnings` verb behind it.

A job may be queued although a part of its input is missing: a guideline that resolves to no file, a rules file that is
gone, a source that cannot be found. A job may also fail to start at all. Both are faults of the setup, so they go to
the error ledger as one incident per note and step, and the next start of the same step that lacks nothing closes it.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Sequence


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import error_report  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import PluginErrorCause, PluginIncident  # noqa: E402


# The step name the wake of a note's own coordinator is reported under.
COORDINATOR_STEP = "coordinator"

# Whatever an incident key cannot carry in a step's name, and what stands in for it.
_UNSAFE_RE = re.compile(r"[^\w.-]+")
_SAFE = "-"

# What separates the warnings of one start in the incident's detail.
_DETAIL_SEPARATOR = "; "

# The answer of the verb: the incident's key and whether it is open now.
_INCIDENT_KEY = "incident"
_OPEN_KEY = "open"

# The exit code of a call that names no note.
_EXIT_REFUSED = 2


def report(repo: Path, note: Path, step: str, warnings: Sequence[str]) -> str:
  """
  Open the incident of one step of a note when its job lacked something, and close it when it lacked nothing.

  Guarantees:
    - Never raises, whatever becomes of the error ledger.
    - One note and step has one incident, however its name is cased or spaced and however many warnings one start
      gave.

  Args:
    repo: The repository root.
    note: The note the job belongs to.
    step: The launch step, or `COORDINATOR_STEP` for the note's own coordinator.
    warnings: What the start of the job reported missing; blank entries do not count.

  Returns:
    The incident's key.
  """

  # Domain(spec.lifecycle):
  # # What a job was started without is a fault of the setup
  # A job is started even when a part of what it should read cannot be found: a guideline, a rules file, a source.
  # The work goes on, and the missing part is reported where the failures of the tooling are, once per asset and
  # step. A job that could not be started at all is reported the same way. The asset's history says nothing about
  # it, since the operator did nothing and nothing became of the asset. The report ends when the same step is started
  # again and lacks nothing.

  # Contract:
  # The call NEVER raises, whatever becomes of the error ledger. One note and step has one incident, however the
  # step's name is cased or spaced and however many warnings one start gave.

  subject = note.relative_to(repo) if note.is_relative_to(repo) else note
  incident = f"{PluginIncident.JOB_INPUT}{subject.as_posix()}/{_UNSAFE_RE.sub(_SAFE, step.strip().lower())}"

  # a start that lacked nothing ends what an earlier one left open
  if missing := [ warning.strip() for warning in warnings if warning.strip() ]:
    error_report.report_marked_warning(repo, cause = PluginErrorCause.JOB_INPUT, incident = incident,
                                       detail = f"{step}: {_DETAIL_SEPARATOR.join(missing)}")
  else:
    error_report.resolve_marked(repo, incident)
  return incident


def main(argv: list[str]) -> int:
  """
  Report what a job of a note was started without, from the command line.

  Notes:
    - Prints `{"incident", "open"}`, `open` telling whether the call reported anything missing.

  Args:
    argv: Command-line arguments, excluding the program name: the note, `--step <name>`, and one `--warning <text>`
      per thing the job lacked, none when it lacked nothing.

  Returns:
    Exit code: 0 on success, 2 when the note does not exist.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs job-warnings")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("note", type = Path)
  # waiver: argparse CLI signature -- option flag
  parser.add_argument("--step", required = True)
  # waiver: argparse CLI signature -- option flag + default
  parser.add_argument("--warning", action = "append", default = [])
  args = parser.parse_args(argv)
  note: Path = args.note.resolve()

  # guard: only an existing note has a job to report about
  if not note.is_file():
    sys.stderr.write(f"job-warnings: no such note: {note}\n")
    return _EXIT_REFUSED

  # the incident is opened or closed, and the answer says which
  incident = report(flip_gate.repo_root(note.parent), note, args.step, args.warning)
  print(json.dumps({ _INCIDENT_KEY: incident, _OPEN_KEY: any(warning.strip() for warning in args.warning) }))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
