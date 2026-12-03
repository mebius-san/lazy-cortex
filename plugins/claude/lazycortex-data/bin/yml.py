#!/usr/bin/env python3

from __future__ import annotations

import os
import re
import shutil
import subprocess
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
# pylint: disable-next=import-error,wrong-import-position
from data_files import (  # noqa: E402
  CheckRun,
  CheckSetupError,
  TargetFile,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from data_findings import (  # noqa: E402
  CHECK_PARSE,
  EXIT_CLEAN,
  EXIT_FINDINGS,
  EXIT_SETUP,
  MSG_UNREADABLE,
  SOURCE_ENCODING,
  Finding,
  FindingReport,
  WaiverMap,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from data_syntax import (  # noqa: E402  # pylint: disable=import-error,wrong-import-position
  DataSource,
  yaml_line_text,
)


# Name of the phase, shown in its usage text and in front of an error.
_PROG = "yml"

# The language whose files the phase lints.
_LANGUAGE = "yaml"

# The yamllint version the canon's rule set is written against.
YAMLLINT_VERSION = "1.38.0"

# The linter's own command, the runner that fetches a pinned version of it, and the flag that prints a version.
_YAMLLINT = "yamllint"
_UVX = "uvx"
_VERSION_FLAG = "--version"

# The version a `--version` line reports.
_VERSION_RE = re.compile(r"yamllint\s+(\S+)")

# The file that holds the canon's rule set and keeps a project's own yamllint configuration out of a run, relative
# to the plugin, and the variable that would name another configuration file.
_CONFIG_REL = Path("templates") / "yamllint.yaml"
_CONFIG_ENV = "YAMLLINT_CONFIG_FILE"

# The argument that makes yamllint read its text from standard input, and the encoding the text is sent in.
_STDIN_ARG = "-"
_STDIN_ENCODING = "utf-8"

# The layout yamllint prints a finding in, and the pattern that reads it back; yamllint's line is `line:column`,
# then the level and the message, which ends with the rule in parentheses.
_OUTPUT_FORMAT = "parsable"
_OUTPUT_RE = re.compile(r"(.+?):(\d+):\d+: \[(?:error|warning)\] (.*) \((.+)\)")

# The end of a line of yamllint's output.
_NEWLINE = "\n"

# How many files one yamllint call takes, and how long a call may run, in seconds.
_BATCH_SIZE = 100
_TIMEOUT_SEC = 600

# The exit codes yamllint ends a lint run with: nothing found, and findings printed.
_YAMLLINT_EXITS = ( 0, 1 )

# One finding as yamllint prints it: the name it gives the file, the line, the rule and the message.
_RawFinding = tuple[str, int, str, str]


# ----------------------------------------------------------------------------------------
class YamllintError(Exception):
  """
  Error for a yamllint run that did not produce findings that can be trusted.
  """


# ----------------------------------------------------------------------------------------
class YamllintLocator:
  """
  Locator of the yamllint the `yml` phase runs.

  Finds the command that runs yamllint at the pinned version on this machine.
  """

  @staticmethod
  def find_command() -> list[str] | None:
    """
    Find the command that runs the pinned yamllint.

    Guarantees:
      - The answer is a `yamllint` on `PATH` only when it reports the pinned version; any other version on `PATH` is
        passed over.
      - With no such `yamllint`, the answer is the `uvx` command for the pinned version when `uvx` is on `PATH`, and
        None when neither is there.

    Notes:
      - Runs a `yamllint` found on `PATH` once with its version flag to read its version.

    Returns:
      The command and its leading arguments, or None when the pinned yamllint cannot be run.
    """

    # Contract:
    # The answer is a `yamllint` on `PATH` only when it reports the pinned version; any other version on
    # `PATH` is passed over. With no such `yamllint`, the answer is the `uvx` command for the pinned version
    # when `uvx` is on `PATH`, and None when neither is there.

    # Domain(datatool.lint-pipeline):
    # # Which external linter runs
    # The structure rules of YAML are checked by an external linter at one pinned version, because its
    # rule set changes between versions and the canon is written against that one. The linter is looked
    # for in a fixed order: first the one installed on the machine, accepted only when it reports exactly
    # the pinned version; then a runner that fetches the pinned version on demand. When neither is
    # available and a file is left to lint, the phase fails with a line that names the pinned version and
    # both ways to install it; it never passes a file it did not run the linter over. A run with no file to
    # lint does not look for the linter.

    # a yamllint on PATH counts only at the pinned version
    if shutil.which(_YAMLLINT) is not None:
      try:
        probe = subprocess.run([ _YAMLLINT, _VERSION_FLAG ], capture_output = True, text = True, check = False,
                               timeout = _TIMEOUT_SEC)
      # a yamllint that cannot be started is no yamllint
      except (OSError, subprocess.SubprocessError):
        probe = None
      version = _VERSION_RE.search(probe.stdout) if probe is not None and probe.returncode == 0 else None
      if version is not None and version.group(1) == YAMLLINT_VERSION:
        return [ _YAMLLINT ]

    # otherwise uvx fetches the pinned version
    if shutil.which(_UVX) is not None:
      return [ _UVX, f"{_YAMLLINT}=={YAMLLINT_VERSION}" ]
    return None


# ----------------------------------------------------------------------------------------
class YamllintRunner:
  """
  Runner of yamllint over the files of one run.

  Lints files with the canon's rule set and gives the findings of each file, whether yamllint reads a file from disk
  or is handed its text.
  """

  def __init__(self, command: list[str]) -> None:
    """
    Create a runner of the pinned yamllint under the canon's rule set.

    Args:
      command: Command that runs the pinned yamllint, with its leading arguments.
    """

    # Domain(datatool.lint-pipeline):
    # # The rule set of the external linter
    # The external linter runs with the rule set the canon states, written out rule by rule in one file the
    # plugin ships: the rules on anchors, flow brackets and braces, colons, commas, hyphens, duplicate keys,
    # octal numbers, indentation of two spaces with indented sequences, and truth values, which accept only
    # `true` and `false`. Every other rule is switched off: a check of the plugin already covers it, or it
    # is no part of the canon. Every rule switched on reports at the same level, so every finding counts.
    # The set is the same for every project. A linter configuration kept in the project, the user's own
    # configuration or a variable naming another configuration file never changes what is checked: the run
    # names each file itself, or hands the linter a copy of its text itself, and passes the plugin's
    # configuration file itself. One thing the run cannot switch off is the linter's own directive written
    # inside a file, which silences it from that line on, in any letter case and in every comment form it
    # reads; the plugin's own checks report every such directive as a finding no waiver silences, so a file
    # cannot exempt itself unseen.

    # the command line every call shares: the canon's rule set, and nothing of the project's own configuration
    self._command: list[str] = [
      *command,
      "--config-file", str(_BIN.parent / _CONFIG_REL),
      "--format", _OUTPUT_FORMAT,
    ]

  def lint_files(self, targets: list[TargetFile]) -> list[Finding]:
    """
    Lint files and give their findings before waivers.

    Guarantees:
      - Every finding is attributed to the file it was found in, under that file's reported path.
      - A yamllint run that fails, or that reports findings that cannot be read, raises instead of giving a result.

    Notes:
      - Runs yamllint as a subprocess, once per batch of files.
      - Yamllint reads each file from disk, so the line ends it counts are its own.

    Args:
      targets: Files to lint.

    Returns:
      The findings of all the files, each under the rule yamllint gives it.

    Raises:
      YamllintError: If yamllint cannot be started, does not finish within the time limit, ends with an unexpected
        exit code, or prints nothing readable while reporting findings.
    """

    # Contract:
    # Every finding is attributed to the file it was found in, under that file's reported path. A yamllint
    # run that fails, or that reports findings that cannot be read, raises instead of giving a result.

    # the files go in batches, so a long list never overruns the command line
    findings: list[Finding] = []
    for first in range(0, len(targets), _BATCH_SIZE):
      findings.extend(self._lint_batch(targets[first:first + _BATCH_SIZE]))
    return findings

  def _lint_batch(self, batch: list[TargetFile]) -> list[Finding]:
    """
    Lint one batch of files.

    Args:
      batch: Files of one yamllint call.

    Returns:
      The findings of the batch.

    Raises:
      YamllintError: If a yamllint call fails.
    """

    # yamllint names a file by the path it was given, or by a path relative to where it runs, so a name is matched
    # back to its file
    findings: list[Finding] = []
    for name, line, code, message in self._run_files(batch):
      target = self._match_target(name, batch)

      # guard: a name that fits no file or several — each file is linted alone, where every finding is its own
      if target is None:
        return [ finding for single in batch for finding in self._lint_batch([ single ]) ] if len(batch) > 1 \
          else [ Finding(batch[0].rel, line, code, message) for _, line, code, message in self._run_files(batch) ]
      findings.append(Finding(target.rel, line, code, message))
    return findings

  @staticmethod
  def _match_target(name: str, batch: list[TargetFile]) -> TargetFile | None:
    """
    Find the file of a batch that yamllint names.

    Args:
      name: Name yamllint gives the file: an absolute path, or a path relative to the directory it runs in.
      batch: Files of the call.

    Returns:
      The file, or None when the name fits no file of the batch or more than one.
    """

    # an absolute name is the file itself; a relative one is the tail of exactly one path
    if Path(name).is_absolute():
      matches = [ target for target in batch if target.path == Path(name).resolve() ]
    else:
      matches = [ target for target in batch if target.path.as_posix().endswith("/" + Path(name).as_posix()) ]
    return matches[0] if len(matches) == 1 else None

  def lint_texts(self, texts: dict[str, str]) -> list[Finding]:
    """
    Lint the text of each file with the canon's rule set.

    Gives the findings of every file before any waiver is applied.

    Guarantees:
      - Every finding is attributed to the file whose text it was found in, under that file's reported path, on the
        line the YAML parser counts.
      - A yamllint run that fails, or that reports findings that cannot be read, raises instead of giving a result.

    Notes:
      - Runs yamllint as a subprocess once per file, feeding it the file's text with the YAML parser's line ends on
        standard input.
      - The file on disk is never read again or changed.

    Args:
      texts: Text of each file to lint by its reported path.

    Returns:
      The findings of all the files, before waivers.

    Raises:
      YamllintError: If yamllint cannot be started, runs past its time limit, ends with an unexpected exit code, or
        reports findings of which none can be read.
    """

    # Contract:
    # Every finding is attributed to the file whose text it was found in, under that file's reported path, on the
    # line the YAML parser counts. A yamllint run that fails, or that reports findings that cannot be read, raises
    # instead of giving a result.

    # yamllint reads one text from standard input per call, so each file is its own call and every finding of a
    # call is that file's
    return [ Finding(rel, line, code, message)
             for rel, text in texts.items() for _, line, code, message in self._run_text(text) ]

  def _run_files(self, batch: list[TargetFile]) -> list[_RawFinding]:
    """
    Run yamllint over a batch of files named on the command line and read its findings.

    Notes:
      - Runs yamllint as a subprocess with the files' paths as arguments.

    Args:
      batch: Files of one yamllint call.

    Returns:
      The name yamllint gives the file, the line, the rule and the message of each finding, in the order yamllint
      printed them.

    Raises:
      YamllintError: If yamllint cannot be started, runs past its time limit, ends with an unexpected exit code, or
        reports findings of which none can be read.
    """

    # the files are named on the command line
    return self._run([ str(target.path) for target in batch ], None)

  def _run_text(self, text: str) -> list[_RawFinding]:
    """
    Run yamllint over one text sent on standard input and read its findings.

    Notes:
      - Runs yamllint as a subprocess with the text on standard input.
      - The extra line ends of the text, lone carriage return, next-line, unicode line separator and paragraph
        separator, become line feeds before it is sent, so yamllint counts the lines the YAML parser counts.

    Args:
      text: Text of one file.

    Returns:
      The name yamllint gives the text, the line, the rule and the message of each finding, in the order yamllint
      printed them.

    Raises:
      YamllintError: If yamllint cannot be started, runs past its time limit, ends with an unexpected exit code, or
        reports findings of which none can be read.
    """

    # the text goes on standard input with the parser's line ends
    return self._run([ _STDIN_ARG ], yaml_line_text(text))

  def _run(self, arguments: list[str], stdin: str | None) -> list[_RawFinding]:
    """
    Run yamllint once and read its findings.

    Notes:
      - Runs yamllint as a subprocess with `YAMLLINT_CONFIG_FILE` removed from its environment.

    Args:
      arguments: Arguments that follow the command line every call shares.
      stdin: Text to send on standard input, or None when yamllint reads the files the arguments name.

    Returns:
      The name yamllint gives the file, the line, the rule and the message of each finding, in the order yamllint
      printed them.

    Raises:
      YamllintError: If yamllint cannot be started, runs past its time limit, ends with an unexpected exit code, or
        reports findings of which none can be read.
    """

    # one call, with no variable that could name another configuration file
    environment = { key: value for key, value in os.environ.items() if key != _CONFIG_ENV }
    try:
      done = subprocess.run([ *self._command, *arguments ], input = stdin, env = environment,
                            capture_output = True, text = True, encoding = _STDIN_ENCODING, check = False,
                            timeout = _TIMEOUT_SEC)
    except (OSError, subprocess.SubprocessError) as error:
      raise YamllintError(f"yamllint could not be run: {error}") from error

    # guard: any exit code but "clean" and "findings" is a failed run
    if done.returncode not in _YAMLLINT_EXITS:
      detail = (done.stderr.strip() or done.stdout.strip()).split(_NEWLINE)
      raise YamllintError(f"yamllint exited with code {done.returncode}: {detail[-1] or 'no output'}")

    # every line in the finding layout is a finding; yamllint prints nothing else in the parsable layout
    found: list[_RawFinding] = []
    for hit in map(_OUTPUT_RE.fullmatch, done.stdout.split(_NEWLINE)):
      if hit is not None:
        name, line, message, rule = hit.groups()
        found.append(( name, int(line), rule, message ))

    # guard: findings reported and none readable — the run cannot be trusted
    if done.returncode and not found:
      raise YamllintError("yamllint reported findings but printed none in the expected layout")
    return found


def read_texts(targets: list[TargetFile]) -> dict[str, str | None]:
  """
  Read the text of every file of a run.

  Notes:
    - Reads every file from disk.

  Args:
    targets: Files of the run.

  Returns:
    The text of each file by its reported path, None for a file that cannot be read as UTF-8 text.
  """

  # a file that is not text is kept apart: the linter would fail the whole run on it
  texts: dict[str, str | None] = {}
  for target in targets:
    try:
      texts[target.rel] = target.path.read_bytes().decode(SOURCE_ENCODING)
    except (OSError, ValueError):
      texts[target.rel] = None
  return texts


def filter_waived(findings: list[Finding], texts: dict[str, str | None]) -> list[Finding]:
  """
  Leave out the findings a waiver comment covers.

  Args:
    findings: Findings of the run, before waivers.
    texts: Text of each file of the run by its reported path.

  Returns:
    The findings no waiver covers.
  """

  # the waivers of each file that has findings, read once
  waivers: dict[str, WaiverMap] = {}
  kept: list[Finding] = []
  for finding in findings:
    # guard: a finding of a file with no text has no waiver to look for
    if (text := texts.get(finding.path)) is None:
      kept.append(finding)
      continue

    # a finding stays unless a waiver covers its line
    if finding.path not in waivers:
      waivers[finding.path] = WaiverMap(DataSource(text, _LANGUAGE))
    if not waivers[finding.path].is_waived(finding.line):
      kept.append(finding)
  return kept


def main(argv: list[str]) -> int:
  """
  Run the `yml` phase and print its findings.

  Notes:
    - Writes the findings and the summary line to standard output, and a setup or linter error to standard error.

  Args:
    argv: Command-line arguments, without the program name; no path means the directory the run works in.

  Returns:
    0 when no finding is left; 1 when findings are left or a file to lint cannot be linted for want of the pinned
    yamllint; 2 when the run could not start or yamllint failed.
  """

  # guard: a run that cannot start says why in one line
  try:
    runs = CheckRun.parse_all(argv, prog = _PROG)
  except CheckSetupError as error:
    sys.stderr.write(f"{_PROG}: {error}\n")
    return EXIT_SETUP

  # every path's files under its own settings, each file once; yamllint reads YAML, never another data language
  unique = { target.rel: target for run in runs for target in run.files }
  targets = [ unique[rel] for rel in sorted(unique) if unique[rel].language == _LANGUAGE ]
  report = FindingReport(checked = len(targets))

  # a file that is not text is reported as such and kept away from the linter
  texts = read_texts(targets)
  report.add_findings([ Finding(target.rel, 1, CHECK_PARSE, MSG_UNREADABLE)
                        for target in targets if texts[target.rel] is None ])
  readable = { rel: text for rel, text in texts.items() if text is not None }

  # guard: nothing to lint
  if not readable:
    report.print_all()
    return EXIT_FINDINGS if report.has_findings else EXIT_CLEAN

  # guard: no pinned yamllint on this machine — the phase fails, it never passes unchecked
  if (command := YamllintLocator.find_command()) is None:
    sys.stderr.write(
      f"{_PROG}: yamllint {YAMLLINT_VERSION} is not available: install it so that `{_YAMLLINT}` on PATH reports "
      f"{YAMLLINT_VERSION} (`pip install {_YAMLLINT}=={YAMLLINT_VERSION}`), or install `uv` so that it runs as "
      f"`{_UVX} {_YAMLLINT}=={YAMLLINT_VERSION}`\n"
    )
    return EXIT_FINDINGS

  # the lint run itself, one that fails gives no result to report: a file with no line end only the parser counts
  # is linted from disk with the others, a file with one goes alone as a copy with the parser's line ends
  copied = { rel: text for rel, text in readable.items() if yaml_line_text(text) != text }
  plain = [ target for target in targets if target.rel in readable and target.rel not in copied ]
  runner = YamllintRunner(command)
  try:
    findings = [ *runner.lint_files(plain), *runner.lint_texts(copied) ]
  except YamllintError as error:
    sys.stderr.write(f"{_PROG}: {error}\n")
    return EXIT_SETUP

  # the findings go through the same waivers as the plugin's own checks
  report.add_findings(filter_waived(findings, texts))
  report.print_all()
  return EXIT_FINDINGS if report.has_findings else EXIT_CLEAN


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
