#!/usr/bin/env python3

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_syntax import (  # noqa: E402
  DataSource,
)


# Encoding a checked file is read in: UTF-8 with a leading byte order mark, when the file has one, left out.
SOURCE_ENCODING = "utf-8-sig"

# The check a file that cannot be read or parsed is reported under, and the message of a file that is not text.
CHECK_PARSE = "parse"
MSG_UNREADABLE = "the file cannot be read as UTF-8 text"

# The nouns of the summary line, in the singular: each takes a plural `s` unless its count is one.
_NOUN_ISSUE = "issue"
_NOUN_FILE = "source file"

# Exit codes of a phase: a run that ended with nothing left to report, a run that failed (the linter phase with
# findings left or a file it cannot lint for want of the pinned linter, the style phase on a single named file it
# cannot read), and a run that could not start or whose linter failed.
EXIT_CLEAN = 0
EXIT_FINDINGS = 1
EXIT_SETUP = 2

# A waiver comment line: the marker and a reason that is not empty.
_WAIVER_RE = re.compile(r"waiver:\s*\S")


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True, order = True)
class Finding:
  """
  One finding of a phase of the data runner.

  Attributes:
    path: Reported path of the file.
    line: 1-based line the finding names.
    check: Name of the check, or the code of the external linter's rule.
    message: What is wrong.
  """

  # Reported path of the file
  path: str

  # 1-based line the finding names
  line: int

  # Name of the check, or the code of the external linter's rule
  check: str

  # What is wrong
  message: str

  def render(self) -> str:
    """
    Render the finding as one output line.

    Returns:
      The line in the format every phase prints.
    """

    return f"{self.path}:{self.line}: note: [{self.check}] {self.message}"


# ----------------------------------------------------------------------------------------
class WaiverMap:
  """
  Map of the lines of a file that a waiver comment covers.

  Answers whether a finding on a line is silenced by a waiver written above it.
  """

  def __init__(self, source: DataSource) -> None:
    """
    Read the waiver comments of a file.

    Args:
      source: File the findings belong to.
    """

    # the lines standalone comments stand on, and those among them that carry a waiver with a reason
    contents = source.comment_lines()
    self._comment_lines: set[int] = set(contents)
    self._waiver_lines: set[int] = {
      line for line, content in contents.items() if _WAIVER_RE.match(content.lstrip())
    }

  def is_waived(self, line: int) -> bool:
    """
    Tell whether a waiver covers a line.

    Guarantees:
      - A line is covered only by a waiver with a non-empty reason, written in the unbroken run of standalone
        comment lines directly above it.

    Args:
      line: 1-based line a finding names.

    Returns:
      True when a waiver covers the line.
    """

    # Contract:
    # A line is covered only by a waiver with a non-empty reason, written in the unbroken run of standalone
    # comment lines directly above it.

    # Domain(datatool.lint-pipeline):
    # # How a waiver silences a finding
    # A finding is silenced by a waiver comment that stands directly above the line the finding names. The
    # waiver is a line of a comment that stands on lines of its own, whose text starts with the waiver marker
    # and carries a reason; a waiver with no reason silences nothing. Comment lines between the waiver and the
    # line belong to the same run and do not break its reach, while a blank line or a line of data does. A
    # waiver covers one line. The same rule serves the findings of every phase, the external linter's included.

    # walk up through the unbroken run of comment lines
    current = line - 1
    while current in self._comment_lines:
      if current in self._waiver_lines:
        return True
      current -= 1
    return False


# ----------------------------------------------------------------------------------------
class FindingReport:
  """
  Report of one phase of the data runner.

  Collects the findings of a run and prints them with the summary line.
  """

  def __init__(self, *, checked: int) -> None:
    """
    Start the report of a run.

    Args:
      checked: Number of files the run checked.
    """

    # how many files the run checked
    self._checked: int = checked

    # the findings left after waivers
    self._findings: list[Finding] = []

  def add_findings(self, findings: list[Finding]) -> None:
    """
    Add findings to the report.

    Args:
      findings: Findings left after waivers.
    """

    self._findings.extend(findings)

  @property
  def has_findings(self) -> bool:
    """
    Whether the report holds at least one finding.
    """

    return bool(self._findings)

  def print_all(self) -> None:
    """
    Print the findings and the summary line.

    Guarantees:
      - The findings print one per line, sorted by path and then by line, and the summary line comes last.

    Notes:
      - Writes to standard output.
    """

    # Contract:
    # The findings print one per line, sorted by path and then by line, and the summary line comes last.

    # Domain(datatool.lint-pipeline):
    # # What a phase of the data check prints
    # Every phase reports in one format: one line per finding, naming the file relative to the directory the
    # run was started in, the line, and the check in square
    # brackets followed by what is wrong. A finding of the external linter carries the linter's own rule
    # code as its check. The findings are ordered by file and then by
    # line, and a summary line closes the run; the summary line says whether any finding is left after
    # waivers.

    # the findings in the order of the contract
    for finding in sorted(self._findings):
      print(finding.render())

    # guard: the summary line closes a clean run
    if not self._findings:
      print(f"Success: no issues found in {self._checked} {self._noun(self._checked, _NOUN_FILE)}")
      return

    # the summary line of a run with findings names how many and in how many files
    dirty = len({ finding.path for finding in self._findings })
    count = len(self._findings)
    print(f"Found {count} {self._noun(count, _NOUN_ISSUE)} in {dirty} of {self._checked} "
          f"{self._noun(self._checked, _NOUN_FILE)}")

  @staticmethod
  def _noun(count: int, noun: str) -> str:
    """
    Give a noun in the number a count asks for.

    Args:
      count: The count the noun follows.
      noun: The noun in the singular.

    Returns:
      The noun as given for a count of one, with a plural `s` otherwise.
    """

    return noun if count == 1 else f"{noun}s"
