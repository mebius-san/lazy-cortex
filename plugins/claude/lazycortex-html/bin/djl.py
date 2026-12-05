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
from html_files import (  # noqa: E402
  CheckRun,
  CheckSetupError,
  TargetFile,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_findings import (  # noqa: E402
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
from html_markup import MarkupSource  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Name of the phase, shown in its usage text and in front of an error.
_PROG = "djl"

# The djLint version the canon's rule set is written against.
DJLINT_VERSION = "1.54.2"

# The linter's own command, the runner that fetches a pinned version of it, and the flag that prints a version.
_DJLINT = "djlint"
_UVX = "uvx"
_VERSION_FLAG = "--version"

# The version a `--version` line reports.
_VERSION_RE = re.compile(r"version\s+(\S+)")

# The rule set of the canon: djLint's defaults under the jinja profile, with these rules on and these off.
_PROFILE = "jinja"
_RULES_ON = ( "H018", )
_RULES_OFF = ( "H008", "H011", "H014", "H015", "H020", "H021", "H023", "H030", "J004", "J018", "T002" )

# A carriage return that ends no line, and the line ends as djLint counts them: it takes that character for one.
_LONE_CR_RE = re.compile(r"\r(?!\n)")
_DJLINT_LINE_END_RE = re.compile(r"\r\n|\r|\n")

# The files that keep a project's own djLint configuration and custom rules out of a run, relative to the plugin.
_CONFIG_REL = Path("templates") / "djlint.toml"
_RULES_REL = Path("templates") / "djlint-rules.yaml"

# The layout djLint prints a finding in, and the pattern that reads it back; djLint's line is `line:column`.
_OUTPUT_FORMAT = "{filename}:{line}: {code} {message}"
_OUTPUT_RE = re.compile(r"(.+?):(\d+):\d+: ([A-Z]+\d+) (.*)")

# Separator of a list of rule codes on the command line, and the end of a line of djLint's output.
_CODE_SEP = ","
_NEWLINE = "\n"

# How many files one djLint call takes, and how long a call may run, in seconds.
_BATCH_SIZE = 100
_TIMEOUT_SEC = 600

# The bytes of files djLint hands each of its worker processes, and the bytes one call stays under so that djLint
# starts no second worker; a single file larger than that is a call of its own, which also runs in one process.
_BYTES_PER_WORKER = 64 * 1024
_BATCH_BYTES = 2 * _BYTES_PER_WORKER

# The variable that sets the CPU count a Python 3.13 or later reports, and the count every djLint call is given.
_CPU_COUNT_ENV = "PYTHON_CPU_COUNT"
_SINGLE_CPU = "1"

# The exit codes djLint ends a lint run with: nothing found, and findings printed.
_DJLINT_EXITS = ( 0, 1 )

# One finding as djLint prints it: the name it gives the file, the line, the rule code and the message.
_RawFinding = tuple[str, int, str, str]


# ----------------------------------------------------------------------------------------
class DjlintError(Exception):
  """
  Error for a djLint run that did not produce findings that can be trusted.
  """


# ----------------------------------------------------------------------------------------
class DjlintLocator:
  """
  Locator of the djLint the `djl` phase runs.

  Finds the command that runs djLint at the pinned version on this machine.
  """

  @staticmethod
  def find_command() -> list[str] | None:
    """
    Find the command that runs the pinned djLint.

    Guarantees:
      - The answer is a `djlint` on `PATH` only when it reports the pinned version; any other version on `PATH` is
        passed over.
      - With no such `djlint`, the answer is the `uvx` command for the pinned version when `uvx` is on `PATH`, and
        None when neither is there.

    Notes:
      - Runs a `djlint` found on `PATH` once with its version flag to read its version.

    Returns:
      The command and its leading arguments, or None when the pinned djLint cannot be run.
    """

    # Contract:
    # The answer is a `djlint` on `PATH` only when it reports the pinned version; any other version on
    # `PATH` is passed over. With no such `djlint`, the answer is the `uvx` command for the pinned version
    # when `uvx` is on `PATH`, and None when neither is there.

    # Domain(htmltool.lint-pipeline):
    # # Which external linter runs
    # The structure rules of markup are checked by an external linter at one pinned version, because its
    # rule set changes between versions and the canon is written against that one. The linter is looked
    # for in a fixed order: first the one installed on the machine, accepted only when it reports exactly
    # the pinned version; then a runner that fetches the pinned version on demand. When neither is
    # available and a file is left to lint, the phase fails with a line that names the pinned version and
    # both ways to install it; it never passes a file it did not run the linter over. A run with no file to
    # lint does not look for the linter.

    # a djlint on PATH counts only at the pinned version
    if shutil.which(_DJLINT) is not None:
      try:
        probe = subprocess.run([ _DJLINT, _VERSION_FLAG ], capture_output = True, text = True, check = False,
                               timeout = _TIMEOUT_SEC)
      # a djlint that cannot be started is no djlint
      except (OSError, subprocess.SubprocessError):
        probe = None
      version = _VERSION_RE.search(probe.stdout) if probe is not None and probe.returncode == 0 else None
      if version is not None and version.group(1) == DJLINT_VERSION:
        return [ _DJLINT ]

    # otherwise uvx fetches the pinned version
    if shutil.which(_UVX) is not None:
      return [ _UVX, f"{_DJLINT}=={DJLINT_VERSION}" ]
    return None


# ----------------------------------------------------------------------------------------
class DjlintRunner:
  """
  Runner of djLint over the files of one run.

  Lints files with the canon's rule set and gives the findings of each file.
  """

  def __init__(self, command: list[str]) -> None:
    """
    Create a runner of the pinned djLint under the canon's rule set.

    Args:
      command: Command that runs the pinned djLint, with its leading arguments.
    """

    # Domain(htmltool.lint-pipeline):
    # # The rule set of the external linter
    # The external linter runs with the rule set the canon states: its defaults for Jinja templates, with
    # one rule switched on — a void element without a closing slash — and with the rules switched off
    # that a check of the plugin already covers or that belong to one web framework or to publishing.
    # The set is the same for every project. A linter configuration, a custom rule file, an exclude list
    # or a per-file exemption kept in the project never changes what is checked: the run names every
    # file itself and states every such setting itself. One thing the run cannot switch off is the
    # linter's own directive written inside a file, which silences it from that line on, in any letter
    # case and in every comment form it reads; the plugin's own checks report every such directive as a
    # finding no waiver silences, so a file cannot exempt itself unseen.

    # the command line every call shares: the canon's rule set, and nothing of the project's own configuration
    self._command: list[str] = [
      *command,
      f"--profile={_PROFILE}", "--lint", "--quiet",
      "--include", _CODE_SEP.join(_RULES_ON),
      "--ignore", _CODE_SEP.join(_RULES_OFF),
      "--configuration", str(_BIN.parent / _CONFIG_REL), "--prefer-configuration",
      "--rules", str(_BIN.parent / _RULES_REL),
      "--linter-output-format", _OUTPUT_FORMAT,
    ]

  def lint_files(self, targets: list[TargetFile]) -> list[Finding]:
    """
    Lint files and give their findings before waivers.

    Guarantees:
      - Every finding is attributed to the file it was found in, under that file's reported path.
      - A djLint run that fails, or that reports findings that cannot be read, raises instead of giving a result.
      - Every djLint call runs in a single process; none starts a pool of worker processes.

    Notes:
      - Runs djLint as a subprocess, once per batch of files.

    Args:
      targets: Files to lint.

    Returns:
      The findings of all the files, each under the rule code djLint gives it.

    Raises:
      DjlintError: If djLint cannot be started, does not finish within the time limit, ends with an unexpected exit
        code, or prints nothing readable while reporting findings.
    """

    # Contract:
    # Every finding is attributed to the file it was found in, under that file's reported path. A djLint
    # run that fails, or that reports findings that cannot be read, raises instead of giving a result.
    # Every djLint call runs in a single process; none starts a pool of worker processes.

    # the files go in batches, so a long list never overruns the command line and no call starts a process pool
    findings: list[Finding] = []
    for batch in self._split_batches(targets):
      findings.extend(self._lint_batch(batch))
    return findings

  @staticmethod
  def _split_batches(targets: list[TargetFile]) -> list[list[TargetFile]]:
    """
    Split the files of a run into the batches of one djLint call each, capped by file count and by total bytes.

    Args:
      targets: Files to lint.

    Returns:
      The batches, in the order of the files.
    """

    # Decision: batches capped by bytes as well as by count, not one call per file — djLint 1.54.2 starts a pool of
    # one worker per 64 KiB of files, and a pool calls `sysconf(SC_SEM_NSEMS_MAX)`, which the daemon job's sandbox
    # forbids; under two workers' worth it lints in its own process, and one call per file would pay a start-up
    # per file. The CPU-count variable in `_run` covers the same on Python 3.13 and later.

    # a batch closes before the file that would fill it past the count or the bytes; an empty batch takes any file
    batches: list[list[TargetFile]] = []
    size = 0
    for target in targets:
      weight = DjlintRunner._file_size(target)
      if not batches or len(batches[-1]) >= _BATCH_SIZE or size + weight >= _BATCH_BYTES:
        batches.append([])
        size = 0
      batches[-1].append(target)
      size += weight
    return batches

  @staticmethod
  def _file_size(target: TargetFile) -> int:
    """
    Measure a file the way djLint does when it sizes its worker pool.

    Args:
      target: File to measure.

    Returns:
      The size of the file in bytes, 0 when it cannot be read.
    """

    # djLint counts a file it cannot stat as empty
    try:
      return target.path.stat().st_size
    except OSError:
      return 0

  def _lint_batch(self, batch: list[TargetFile]) -> list[Finding]:
    """
    Lint one batch of files.

    Args:
      batch: Files of one djLint call.

    Returns:
      The findings of the batch.

    Raises:
      DjlintError: If a djLint call fails.
    """

    # djLint names a file relative to the project root it detects, so a name is matched back to its file
    findings: list[Finding] = []
    for name, line, code, message in self._run(batch):
      target = self._match_target(name, batch)

      # guard: a name that fits no file or several — each file is linted alone, where every finding is its own
      if target is None:
        return [ finding for single in batch for finding in self._lint_batch([ single ]) ] if len(batch) > 1 \
          else [ Finding(batch[0].rel, line, code, message) for _, line, code, message in self._run(batch) ]
      findings.append(Finding(target.rel, line, code, message))
    return findings

  @staticmethod
  def _match_target(name: str, batch: list[TargetFile]) -> TargetFile | None:
    """
    Find the file of a batch that djLint names.

    Args:
      name: Name djLint gives the file: an absolute path, or a path relative to the root it detected.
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

  def _run(self, batch: list[TargetFile]) -> list[_RawFinding]:
    """
    Run djLint over a batch and read its findings.

    Notes:
      - Runs djLint as a subprocess with `PYTHON_CPU_COUNT=1` added to the inherited environment.

    Args:
      batch: Files of the call.

    Returns:
      The findings djLint printed, in the order it printed them.

    Raises:
      DjlintError: If djLint cannot be started, does not finish within the time limit, ends with an unexpected exit
        code, or reports findings and prints none that can be read.
    """

    # one call over the whole batch, told it has one CPU, so djLint on Python 3.13 or later never starts a process
    # pool, which the daemon job's sandbox forbids
    try:
      done = subprocess.run([ *self._command, *( str(target.path) for target in batch ) ],
                            env = { **os.environ, _CPU_COUNT_ENV: _SINGLE_CPU },
                            capture_output = True, text = True, check = False, timeout = _TIMEOUT_SEC)
    except (OSError, subprocess.SubprocessError) as error:
      raise DjlintError(f"djLint could not be run: {error}") from error

    # guard: any exit code but "clean" and "findings" is a failed run
    if done.returncode not in _DJLINT_EXITS:
      detail = (done.stderr.strip() or done.stdout.strip()).split(_NEWLINE)
      raise DjlintError(f"djLint exited with code {done.returncode}: {detail[-1] or 'no output'}")

    # every line in the finding layout is a finding; djLint prints nothing else in quiet mode
    found: list[_RawFinding] = []
    for hit in map(_OUTPUT_RE.fullmatch, done.stdout.split(_NEWLINE)):
      if hit is not None:
        name, line, code, message = hit.groups()
        found.append(( name, int(line), code, message ))

    # guard: findings reported and none readable — the run cannot be trusted
    if done.returncode and not found:
      raise DjlintError("djLint reported findings but printed none in the expected layout")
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


def remap_lines(findings: list[Finding], texts: dict[str, str | None]) -> list[Finding]:
  """
  Bring the line of every finding to the numbering an editor uses.

  Guarantees:
    - A finding of a file that holds no lone carriage return keeps its line.
    - A finding of a file that holds lone carriage returns names the line an editor shows for the place djLint
      reported, where only a line feed ends a line.
    - A finding whose djLint line lies past djLint's last line is counted on from the editor line of that last line,
      never from line 1.

  Args:
    findings: Findings as djLint numbered them.
    texts: Text of each file of the run by its reported path, line ends as written.

  Returns:
    The findings, in the same order, each on its editor line.
  """

  # Contract:
  # A finding of a file that holds no lone carriage return keeps its line. A finding of a file that holds
  # lone carriage returns names the line an editor shows for the place djLint reported, where only a line
  # feed ends a line. A finding whose djLint line lies past djLint's last line is counted on from the
  # editor line of that last line, never from line 1.

  # Domain(htmltool.lint-pipeline):
  # # One line numbering for both phases
  # A finding names its line the way an editor and git count lines: a line ends at a line feed, and a
  # carriage return before it belongs to the same line end. The external linter counts differently in
  # one case: it takes a carriage return that stands alone for a line end, so in a file that holds such
  # characters its line numbers run ahead by one for each of them above the reported place. Its numbers
  # are therefore translated before anything else reads them: the place the linter means is found by
  # its own counting, and the line reported is the one that place has by the common counting. A waiver
  # is then looked for above that line, like for any other finding.

  # each finding of a file with lone carriage returns moves to the line its place has for an editor
  remapped: list[Finding] = []
  for finding in findings:
    text = texts.get(finding.path)

    # a file with no lone carriage return is numbered the same way by both
    if text is None or _LONE_CR_RE.search(text) is None:
      remapped.append(finding)
      continue

    # where the line djLint names begins by its own counting, and the editor line of that place; a line past
    # djLint's last one is counted on from the editor line of that last line
    ends = [ found.end() for found in _DJLINT_LINE_END_RE.finditer(text) ]
    known = min(finding.line, len(ends) + 1)
    start = ends[known - 2] if known >= 2 else 0
    line = text.count(_NEWLINE, 0, start) + 1 + finding.line - known
    remapped.append(Finding(finding.path, line, finding.check, finding.message))
  return remapped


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
      waivers[finding.path] = WaiverMap(MarkupSource(text))
    if not waivers[finding.path].is_waived(finding.line):
      kept.append(finding)
  return kept


def main(argv: list[str]) -> int:
  """
  Run the `djl` phase and print its findings.

  Notes:
    - Writes the findings and the summary line to standard output, and a setup or linter error to standard error.

  Args:
    argv: Command-line arguments, without the program name; no path means the directory the run works in.

  Returns:
    0 when no finding is left; 1 when findings are left or a file to lint cannot be linted for want of the pinned
    djLint; 2 when the run could not start or djLint failed.
  """

  # guard: a run that cannot start says why in one line
  try:
    runs = CheckRun.parse_all(argv, prog = _PROG)
  except CheckSetupError as error:
    sys.stderr.write(f"{_PROG}: {error}\n")
    return EXIT_SETUP

  # every path's files under its own settings, each file once; djLint reads markup and templates, never a style
  # sheet
  unique = { target.rel: target for run in runs for target in run.files }
  targets = [ unique[rel] for rel in sorted(unique) if not unique[rel].is_css ]
  report = FindingReport(checked = len(targets))

  # a file that is not text is reported as such and kept away from the linter
  texts = read_texts(targets)
  report.add_findings([ Finding(target.rel, 1, CHECK_PARSE, MSG_UNREADABLE)
                        for target in targets if texts[target.rel] is None ])
  targets = [ target for target in targets if texts[target.rel] is not None ]

  # guard: nothing to lint
  if not targets:
    report.print_all()
    return EXIT_FINDINGS if report.has_findings else EXIT_CLEAN

  # guard: no pinned djLint on this machine — the phase fails, it never passes unchecked
  if (command := DjlintLocator.find_command()) is None:
    sys.stderr.write(
      f"{_PROG}: djLint {DJLINT_VERSION} is not available: install it so that `{_DJLINT}` on PATH reports "
      f"{DJLINT_VERSION} (`pip install {_DJLINT}=={DJLINT_VERSION}`), or install `uv` so that it runs as "
      f"`{_UVX} {_DJLINT}=={DJLINT_VERSION}`\n"
    )
    return EXIT_FINDINGS

  # the lint run itself; one that fails gives no result to report
  try:
    findings = DjlintRunner(command).lint_files(targets)
  except DjlintError as error:
    sys.stderr.write(f"{_PROG}: {error}\n")
    return EXIT_SETUP

  # the findings take the common line numbering, then go through the same waivers as the plugin's own checks
  report.add_findings(filter_waived(remap_lines(findings, texts), texts))
  report.print_all()
  return EXIT_FINDINGS if report.has_findings else EXIT_CLEAN


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
