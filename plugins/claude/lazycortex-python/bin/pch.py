"""
PyCharm offline inspection runner.

Run PyCharm code inspections from the command line via inspect.sh,
parse the XML output, and report findings in a terminal-friendly format.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
# noinspection PyPep8Naming
# stdlib convention
import xml.etree.ElementTree as ET
# noinspection PyCompatibility
import tomllib
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Hardcoded exclusions that should never be scanned
HARDCODED_EXCLUDES = [ '.venv', '__pycache__' ]

# Candidate paths for PyCharm inspect.sh (searched in order)
INSPECT_SH_CANDIDATES = [
  os.path.expanduser('~/Applications/PyCharm.app/Contents/bin/inspect.sh'),
  '/Applications/PyCharm.app/Contents/bin/inspect.sh',
  os.path.expanduser('~/Applications/PyCharm Professional.app/Contents/bin/inspect.sh'),
  '/Applications/PyCharm Professional.app/Contents/bin/inspect.sh',
]

# System path entries that must NOT be symlinked (locked by the running IDE instance)
SYSTEM_SKIP = { '.pid', '.port', '.appinfo', 'index', 'caches' }

# Config path entries that must NOT be symlinked (lock file held by the running IDE instance)
CONFIG_SKIP = { '.lock' }

# Prefix used by PyCharm in XML output file paths
PROJECT_DIR_PREFIX = 'file://$PROJECT_DIR$/'

# Map PyCharm severity levels to standard linter levels (mypy/pcf style)
SEVERITY_MAP = {
  'error': 'error',
  'warning': 'warning',
  'weak warning': 'note',
  'info': 'note',
  'typo': 'note',
  'grammar': 'note',
  'server problem': 'error',
}

# Exit code of a run stopped by a project file that cannot be read
EXIT_CONFIG = 2


# ----------------------------------------------------------------------------------------
class ConfigError(Exception):
  """
  Error for a project file the runner cannot read its configuration from.

  Its message names the file and the cause.
  """


# ----------------------------------------------------------------------------------------
def load_config() -> dict:
  """
  Load configuration from the nearest `pyproject.toml` between the working directory and its checkout's root.

  Guarantees:
    - Never raises for a missing `pyproject.toml` or an absent `[tool.pch]` table; both cases return an
      empty mapping.
    - A `pyproject.toml` that cannot be read, is not UTF-8, or is not valid TOML raises `ConfigError` and
      nothing else, with a message that names the file and the cause.

  Returns:
    Configuration dictionary for the pch tool.

  Raises:
    ConfigError: If the nearest `pyproject.toml` cannot be read, is not UTF-8, or is not valid TOML; the message
      names the file and the cause.
  """

  # Contract:
  # NEVER raises for a missing 'pyproject.toml' or an absent '[tool.pch]' table; both cases return an
  # empty mapping.
  # A 'pyproject.toml' that cannot be read, is not UTF-8, or is not valid TOML raises ConfigError and
  # NOTHING else, with a message that names the file and the cause.

  # the nearest project config from the working directory up to the checkout root, so a nested subproject keeps
  # its own
  found = python_locator.find_nearest_dir(Path.cwd(), 'pyproject.toml')

  # guard: no pyproject.toml — no configuration to load
  if found is None:
    return {}

  # tomllib needs a binary handle; the whole file is parsed to reach one nested table, and a file the consumer
  # broke is reported by name
  pyproject = found / 'pyproject.toml'
  try:
    with open(pyproject, 'rb') as fle:
      data = tomllib.load(fle)
  except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
    raise ConfigError(f'cannot read {pyproject}: {error}') from error

  # an absent [tool.pch] table means "defaults" — an empty mapping is the neutral config
  return data.get('tool', {}).get('pch', {})


# ----------------------------------------------------------------------------------------
def find_inspect_sh() -> str | None:
  """
  Locate the PyCharm inspect.sh command-line tool.

  Search the PYCHARM_HOME environment variable first, then known installation paths.

  Guarantees:
    - Never raises when inspect.sh cannot be located anywhere; None is returned instead.

  Returns:
    Absolute path to inspect.sh, or None if not found.
  """

  # Contract:
  # NEVER raises when inspect.sh cannot be located anywhere; None is returned instead of raising.

  # Domain(pytool.inspection-sandbox):
  # # Locating the offline inspection engine
  # An offline inspection run needs the same static-analysis engine an interactive IDE session uses,
  # so it depends on finding a real installation on the host. An explicit environment override always
  # takes precedence over the built-in list of conventional installation locations, so an operator can
  # point at a non-standard installation without any other configuration change.

  # check PYCHARM_HOME environment variable first
  pycharm_home = os.environ.get('PYCHARM_HOME')
  if pycharm_home:
    candidate = os.path.join(pycharm_home, 'bin', 'inspect.sh')
    if os.path.isfile(candidate):
      return candidate

  # check known installation paths
  for candidate in INSPECT_SH_CANDIDATES:
    if os.path.isfile(candidate):
      return candidate

  # neither the env var nor any known install path resolved — the caller reports the miss
  return None


# ----------------------------------------------------------------------------------------
def find_system_path() -> str | None:
  """
  Locate the active PyCharm system (caches) directory.

  Guarantees:
    - Never raises when no PyCharm system directory can be found; None is returned instead.

  Returns:
    Absolute path to the system directory, or None if not found.
  """

  # Contract:
  # NEVER raises when no PyCharm system directory can be found; None is returned instead of raising.

  caches_base = os.path.expanduser('~/Library/Caches/JetBrains')

  # guard: no JetBrains caches directory
  if not os.path.isdir(caches_base):
    return None

  # Domain(pytool.inspection-sandbox):
  # # Selecting among several installed IDE versions
  # A host may carry data directories from more than one installed IDE version at once, left behind
  # by upgrades. The choice is made on the directory name alone: among the directories whose name starts
  # with the product prefix, the one whose name compares highest as plain text wins, without parsing a
  # version string and without regard to which version was used last. That order follows the embedded
  # version numbers only while the names share one shape; an edition letter after the prefix sorts above
  # any digit, so a community-edition directory outranks a professional-edition directory of a newer
  # version.

  # find PyCharm directories, pick the highest name in plain-text order
  candidates = sorted(
      (entry for entry in os.listdir(caches_base) if entry.startswith('PyCharm')),
      reverse = True
  )
  for name in candidates:
    path = os.path.join(caches_base, name)
    if os.path.isdir(path):
      return path

  # no PyCharm entry resolved to a directory — the sandbox runs without cached stubs
  return None


# ----------------------------------------------------------------------------------------
def find_config_path() -> str | None:
  """
  Locate the active PyCharm configuration directory.

  Guarantees:
    - Never raises when no PyCharm config directory can be found; None is returned instead.

  Returns:
    Absolute path to the config directory, or None if not found.
  """

  # Contract:
  # NEVER raises when no PyCharm config directory can be found; None is returned instead of raising.

  config_base = os.path.expanduser('~/Library/Application Support/JetBrains')

  # guard: no JetBrains config directory
  if not os.path.isdir(config_base):
    return None

  # find PyCharm directories, pick the highest name in plain-text order
  candidates = sorted(
      (entry for entry in os.listdir(config_base) if entry.startswith('PyCharm')),
      reverse = True
  )
  for name in candidates:
    path = os.path.join(config_base, name)
    if os.path.isdir(path):
      return path

  # no PyCharm entry resolved to a directory — the sandbox runs without SDK settings
  return None


# ----------------------------------------------------------------------------------------
def prepare_sandbox_config(sandbox_dir: str, real_config: str | None) -> str:
  """
  Create a sandbox config directory with symlinks to the real PyCharm config.

  Symlink everything except the lock file so the inspection gets SDK and
  interpreter settings while avoiding lock conflicts with the running IDE.

  Guarantees:
    - Never writes to, modifies, or deletes anything inside the real PyCharm configuration directory;
      real_config is only ever read from.

  Args:
    sandbox_dir: root sandbox directory.
    real_config: path to the real PyCharm config directory, or None.

  Returns:
    Path to the sandbox config directory.
  """

  # Contract:
  # real_config is only ever read; this function NEVER writes to, modifies, or deletes anything inside
  # the real PyCharm configuration directory.

  config_dir = os.path.join(sandbox_dir, 'config')
  os.makedirs(config_dir)

  # guard: no real config to symlink from
  if real_config is None or not os.path.isdir(real_config):
    return config_dir

  # Domain(pytool.inspection-sandbox):
  # # Mirroring configuration without contending for locks
  # An offline inspection run must see the same SDK and interpreter settings an open IDE session
  # already has configured, so its sandbox mirrors the real configuration directory entry by entry.
  # The one entry that is never mirrored is the directory lock file: that lock is held exclusively by
  # a running IDE session, and linking it would make the offline run collide with, or be blocked by,
  # an IDE the operator still has open.

  # mirror the real config so the inspection inherits SDK and interpreter settings
  for entry in os.listdir(real_config):
    # the directory lock file is left out of the mirror
    if entry in CONFIG_SKIP:
      continue
    src = os.path.join(real_config, entry)
    dst = os.path.join(config_dir, entry)
    os.symlink(src, dst)

  # the VM options file needs this path to redirect idea.config.path
  return config_dir


# ----------------------------------------------------------------------------------------
def prepare_sandbox_system(sandbox_dir: str, real_system: str | None) -> str:
  """
  Create a sandbox system directory with symlinks to the real PyCharm system.

  Symlink everything except exclusively-locked entries (.pid, index, caches)
  so the inspection gets Python stubs and SDK data while avoiding lock conflicts.

  Guarantees:
    - Never writes to, modifies, or deletes anything inside the real PyCharm system directory;
      real_system is only ever read from.

  Args:
    sandbox_dir: root sandbox directory.
    real_system: path to the real PyCharm system directory, or None.

  Returns:
    Path to the sandbox system directory.
  """

  # Contract:
  # real_system is only ever read; this function NEVER writes to, modifies, or deletes anything inside
  # the real PyCharm system directory.

  system_dir = os.path.join(sandbox_dir, 'system')
  os.makedirs(system_dir)

  # guard: no real system to symlink from
  if real_system is None or not os.path.isdir(real_system):
    return system_dir

  # Domain(pytool.inspection-sandbox):
  # # Mirroring cached data without contending for locks
  # An offline inspection run must see the same cached Python stubs and SDK data an open IDE session
  # already built, so its sandbox mirrors the real system (caches) directory entry by entry. Entries
  # tied to the identity of one running IDE process — its process id, its communication port, its
  # instance metadata, and its search index and per-project caches — are never mirrored, because they
  # would either be held exclusively by that process or describe a session that is not this one.

  # mirror the real system dir so the inspection inherits Python stubs and SDK data
  for entry in os.listdir(real_system):
    # exclusively-locked entries are left out of the mirror
    if entry in SYSTEM_SKIP:
      continue
    src = os.path.join(real_system, entry)
    dst = os.path.join(system_dir, entry)
    os.symlink(src, dst)

  # the VM options file needs this path to redirect idea.system.path
  return system_dir


# ----------------------------------------------------------------------------------------
def run_inspection(inspect_sh: str,
                   project_dir: str,
                   profile_path: str,
                   output_dir: str,
                   module_path: str,
                   sandbox_dir: str) -> int:
  """
  Invoke PyCharm inspect.sh on the project.

  Use a sandboxed JVM config so inspections can run while the IDE is open.

  Guarantees:
    - Returns 0 whenever the run produced at least one XML result file, regardless of inspect.sh's own
      process exit code; a non-zero return value means inspect.sh failed to produce any results at all.

  Args:
    inspect_sh: absolute path to inspect.sh.
    project_dir: absolute path to the project root.
    profile_path: absolute path to the inspection profile XML.
    output_dir: directory where XML results will be written.
    module_path: subdirectory to limit inspection scope (or '.' for full project).
    sandbox_dir: temporary directory for JVM config, system, and log paths.

  Returns:
    Zero when at least one XML result file was produced, whatever inspect.sh's own exit code was. Otherwise
    inspect.sh's exit code when it is non-zero, or 1 when inspect.sh reported success without producing results.
  """

  # Contract:
  # A return value of 0 means the run produced at least one XML result file, even when inspect.sh's own
  # process exit code was non-zero. A non-zero return value means inspect.sh failed to produce any
  # results at all.

  cmd = [ inspect_sh, project_dir, profile_path, output_dir, '-v0' ]

  # Domain(pytool.inspection-sandbox):
  # # Scoping an inspection run to one directory
  # An inspection run must always be given an explicit target directory. Left unscoped, the inspection
  # engine falls back to every module registered against the project, which can silently pull in
  # unrelated sibling repositories that merely happen to share the same project registration.

  # always pass -d to limit scope to the target directory;
  # without -d, inspect.sh inspects ALL registered modules (including sibling repos)
  cmd.extend([ '-d', os.path.join(project_dir, module_path) ])

  # Domain(pytool.inspection-sandbox):
  # # Redirecting engine paths to run alongside an open IDE
  # The inspection engine ordinarily writes its working state, configuration, and logs to fixed,
  # per-user locations — the same locations an open interactive session is already using. Redirecting
  # those three paths into a private sandbox for the duration of one run is what lets the offline
  # inspection execute concurrently with an open IDE instead of contending with it or being refused.

  # write a VM options file that redirects system/config/log to the sandbox
  # so inspect.sh can run alongside an open PyCharm IDE;
  # the sandbox config directory symlinks real SDK and interpreter settings
  # but omits the lock file to avoid DirectoryLock conflicts
  vm_opts_path = os.path.join(sandbox_dir, 'pch.vmoptions')
  with open(vm_opts_path, 'w', encoding = 'utf-8') as fle:
    fle.write(f'-Didea.system.path={sandbox_dir}/system\n')
    fle.write(f'-Didea.config.path={sandbox_dir}/config\n')
    fle.write(f'-Didea.log.path={sandbox_dir}/log\n')

  # inspect.sh reads the sandbox redirection only through this environment variable
  env = os.environ.copy()
  env['PYCHARM_VM_OPTIONS'] = vm_opts_path

  # run to completion with output captured — it is surfaced selectively below, never streamed
  result = subprocess.run(cmd, capture_output = True, text = True, check = False, env = env, encoding = "utf-8")

  # check whether the output directory has any XML results
  has_results = any(name.endswith('.xml') for name in os.listdir(output_dir)) if os.path.isdir(output_dir) else False

  # Domain(pytool.inspection-sandbox):
  # # Completion of an inspection is judged by its results, not by the return code
  # Whether an inspection run completed is decided by whether any results were produced, never by the
  # engine's own return code. Results present means the inspection completed; with a non-zero code that
  # is the expected outcome of an inspection that found issues. No results at all means the engine failed
  # to run to completion, whatever its return code, including a zero (success) code: even a clean run
  # with no findings still writes a descriptions result file, so an empty result set never means "clean".
  # The run then reports failure with the engine's own code, or with a generic failure code when the
  # engine claimed success. Verified on PyCharm 2026.2.

  # no results means inspect.sh did not complete, whatever its exit code; only then surface its
  # stdout/stderr (PyCharm dumps noisy JVM warnings on every run) and report the failure code
  if not has_results:
    if result.stdout:
      print(result.stdout.rstrip())
    if result.stderr:
      print(result.stderr.rstrip(), file = sys.stderr)
    return result.returncode or 1

  # results exist, so report success — the caller reads the findings, not the exit code
  return 0


# ----------------------------------------------------------------------------------------
def parse_results(output_dir: str) -> list[tuple[str, int, str, str, str]]:
  """
  Parse PyCharm XML inspection output into structured findings.

  Guarantees:
    - Never raises for a report that fails to parse; that report is skipped, with a warning printed to
      stderr, and every other report's findings are still returned.

  Args:
    output_dir: directory containing XML result files.

  Returns:
    List of tuples: (filepath, line, severity, inspection_name, description).
  """

  # Contract:
  # A single XML report that fails to parse NEVER aborts the run; it is skipped, with a warning printed
  # to stderr, and every other report's findings are still returned.

  problems: list[tuple[str, int, str, str, str]] = []

  # guard: no output directory, so there are no reports to parse
  if not os.path.isdir(output_dir):
    return problems

  # one XML file per inspection; sorted so findings come out in a stable order
  for filename in sorted(os.listdir(output_dir)):
    # only XML files are inspection reports
    if not filename.endswith('.xml'):
      continue

    # Domain(pytool.checker-severity):
    # # A malformed report degrades, it never aborts the run
    # An inspection run produces one report per inspection performed, and any single report can be
    # incomplete or corrupted without the others being affected. A report that fails to parse is
    # surfaced to the operator as a warning and excluded from the findings, but it never aborts the
    # whole run — the findings from every other report are still worth reporting.

    # a report that does not parse is reported and skipped, never fatal
    filepath = os.path.join(output_dir, filename)
    try:
      tree = ET.parse(filepath)
    except ET.ParseError as error:
      print(f'pch: warning: failed to parse {filename}: {error}', file = sys.stderr)
      continue

    # each report holds one `problem` element per finding
    for problem in tree.getroot().iter('problem'):
      file_elem = problem.find('file')
      line_elem = problem.find('line')
      problem_class_elem = problem.find('problem_class')
      description_elem = problem.find('description')

      # guard: skip malformed entries
      if file_elem is None or file_elem.text is None:
        continue

      # guard: skip entries without description
      if description_elem is None or description_elem.text is None:
        continue

      # strip the $PROJECT_DIR$ prefix from the file path
      raw_path = file_elem.text
      if raw_path.startswith(PROJECT_DIR_PREFIX):
        raw_path = raw_path[len(PROJECT_DIR_PREFIX):]

      # a finding without a line number still belongs in the report, anchored at 0
      line = int(line_elem.text) if line_elem is not None and line_elem.text else 0

      # severity and inspection name come from the optional problem_class element
      severity = ''
      inspection_name = ''
      if problem_class_elem is not None:
        severity = problem_class_elem.get('severity', '').lower()
        inspection_name = problem_class_elem.text or ''

      # one tuple per finding, in the shape the filtering pass consumes; the description is the message
      problems.append((raw_path, line, severity, inspection_name, description_elem.text))

  # every XML file merged into one flat list, ready for the filtering pass
  return problems


# ----------------------------------------------------------------------------------------
def filter_results(problems: list[tuple[str, int, str, str, str]],
                   module_path: str,
                   exclude_substrings: list[str],
                   include_extensions: list[str],
                   ignore_inspections: list[str]) -> list[tuple[str, int, str, str, str]]:
  """
  Filter inspection results by module path, exclusion list, and ignored inspections.

  Args:
    problems: list of parsed problem tuples.
    module_path: module path prefix to keep (or '.' for all).
    exclude_substrings: substrings to exclude from file paths.
    include_extensions: file extensions to include (e.g. '.py'); empty means all.
    ignore_inspections: inspection names to suppress from output.

  Returns:
    Filtered list of problem tuples.
  """
  filtered = []
  for item in problems:
    filepath = item[0]

    # a targeted module keeps only findings under its path prefix; '.' scans everything
    if module_path != '.' and not filepath.startswith(module_path):
      continue

    # files matching any exclusion substring are dropped
    if any(sub in filepath for sub in exclude_substrings):
      continue

    # files outside the included extensions are dropped
    if include_extensions and not any(filepath.endswith(ext) for ext in include_extensions):
      continue

    # findings of ignored inspections are dropped
    if item[3] in ignore_inspections:
      continue

    # the finding cleared every filter, so it survives into the report
    filtered.append(item)

  # only the findings that survived every filter are worth printing
  return filtered


# ----------------------------------------------------------------------------------------
def format_problem(filepath: str, line: int, severity: str, inspection: str, description: str) -> str:
  """
  Format a single inspection finding for terminal output.

  Args:
    filepath: relative path to the source file.
    line: line number of the finding.
    severity: severity level (e.g. 'note', 'warning', 'error').
    inspection: inspection name.
    description: description of the finding.

  Returns:
    Formatted string matching mypy/pcf style: file:line: severity: description  [code].
  """

  # Domain(pytool.checker-severity):
  # # Normalizing inspection severities to a common vocabulary
  # An inspection engine's own severity taxonomy is finer and differently named than the vocabulary a
  # project's other checkers report in. Every native severity level collapses onto one of three
  # standard levels — error, warning, or note — so findings from this engine read consistently
  # alongside findings from every other checker in the same report. A native level absent from the
  # mapping is treated as a note, and an empty severity also falls back to note.

  return f'{filepath}:{line}: {SEVERITY_MAP.get(severity, "note")}: {description}  [{inspection}]'


# ----------------------------------------------------------------------------------------
def main() -> None:
  """
  Entry point for the PyCharm inspection runner CLI tool.

  Run PyCharm inspections on the requested path and report findings.

  Guarantees:
    - Exits the process with status 1 only when inspect.sh cannot be located or the inspection run fails
      to produce results; findings that inspect.sh reports are never treated as a failure, however many
      are found.
    - Exits the process with status 2, after one line on stderr naming the file and the cause, when the
      project's `pyproject.toml` cannot be read, is not UTF-8, or is not valid TOML; it never ends the run
      with a traceback.
    - The sandbox directory is always removed before this function returns or the process exits, even
      when the inspection run fails.

  Notes:
    - The project is the nearest directory holding `pyproject.toml` between the working directory and its checkout's
      root, else that checkout's root, whichever directory the run starts from.
  """

  # Contract:
  # This function exits the process with status 1 only when inspect.sh cannot be located or when the
  # inspection run fails to produce results; findings that inspect.sh reports are NEVER treated as a
  # failure exit, no matter how many are found.
  # A 'pyproject.toml' that cannot be read, is not UTF-8, or is not valid TOML exits the process with
  # status 2 after one line on stderr naming the file and the cause; it NEVER ends the run with a
  # traceback.

  # project settings supply the excludes, extensions and ignored inspections applied below
  try:
    config = load_config()
  # the consumer's own project file is broken: say which and why, and stop
  except ConfigError as error:
    print(f'pch: {error}', file = sys.stderr)
    sys.exit(EXIT_CONFIG)

  # setup CLI parser
  parser = argparse.ArgumentParser(description = 'Run PyCharm offline inspections')
  parser.add_argument('path', nargs = '?', default = '.',
                      help = 'target directory to inspect')
  parser.add_argument('--exclude', action = 'append', metavar = 'SUBSTRING',
                      help = 'exclude files or directories containing this substring')
  args = parser.parse_args()

  # the project is the nearest directory holding `pyproject.toml` from the working directory up to the checkout
  # root, else that root; the target, named from the working directory, is taken relative to the project so it
  # matches the XML output paths
  project_dir = str(python_locator.find_nearest_dir(Path.cwd(), 'pyproject.toml')
                    or python_locator.query_checkout_toplevel(Path.cwd()))
  module_path = os.path.relpath(os.path.realpath(args.path), project_dir)

  # the inspection runs through PyCharm's own launcher script
  inspect_sh = find_inspect_sh()
  # guard: no inspect.sh on this machine — nothing can run the inspection
  if inspect_sh is None:
    print('pch: PyCharm inspect.sh not found. Set PYCHARM_HOME or install PyCharm.', file = sys.stderr)
    sys.exit(1)

  # resolve inspection profile
  profile_path = os.path.join(project_dir, '.idea', 'inspectionProfiles', 'Project_Default.xml')
  # guard: no project inspection profile — fall back to PyCharm's defaults
  if not os.path.isfile(profile_path):
    print('pch: warning: inspection profile not found, using PyCharm defaults', file = sys.stderr)
    profile_path = ''

  # get excludes from config, CLI args can extend the list
  config_excludes = list(config.get('exclude', []))

  # an entry that starts with a slash covers that path of the project only, not every path containing its text
  root_excludes = tuple(exclude for exclude in config_excludes if exclude.startswith('/'))
  config_excludes = [ exclude for exclude in config_excludes if not exclude.startswith('/') ]

  # Domain(pytool.scan-exclusions):
  # # Precedence among layered exclusion rules
  # Three layers of exclusion rules combine to decide what an inspection run skips. A baseline of
  # exclusions applies unconditionally and cannot be overridden by any other layer. Project-configured
  # exclusions and command-line exclusions both widen that baseline. The one exception is that when the
  # operator explicitly targets a specific directory for inspection, any project-configured exclusion
  # that would have hidden a part of that exact target is dropped for the run — an explicit request to
  # inspect a directory must never be silently defeated by a general-purpose exclusion rule. A
  # project-configured exclusion that starts with a slash names a path from the project root rather
  # than a fragment of any path, and the same exception applies to it.

  # when a specific path is targeted, drop config exclusions that match the target
  # so that explicitly requested directories (e.g. tests/) are not silently skipped
  if module_path != '.':
    target_path = module_path.rstrip('/') + '/'
    config_excludes = [ exclude for exclude in config_excludes
                        if exclude not in target_path ]
    root_excludes = tuple(exclude for exclude in root_excludes if not f'/{target_path}'.startswith(exclude))

  # the hardcoded excludes always apply; config and CLI only widen the list
  exclude_substrings = HARDCODED_EXCLUDES + config_excludes
  if args.exclude:
    exclude_substrings.extend(args.exclude)

  # get file extensions to include from config (empty = all)
  include_extensions = list(config.get('include_extensions', []))

  # get inspection names to ignore from config
  ignore_inspections = list(config.get('ignore', []))

  # prepare sandbox: symlink real config (SDK settings) and system (stubs) minus locked entries
  sandbox_dir = tempfile.mkdtemp(prefix = 'pch_')

  # Contract:
  # The sandbox directory is ALWAYS removed before this function returns or the process exits, even when
  # the inspection run fails.

  # fill the sandbox and run the inspection with the cleanup guaranteed by the finally clause below
  try:
    prepare_sandbox_config(sandbox_dir, find_config_path())
    prepare_sandbox_system(sandbox_dir, find_system_path())
    output_dir = os.path.join(sandbox_dir, 'out')
    os.makedirs(output_dir)

    # the run is slow, so the operator is told it started
    print(f'pch: running PyCharm inspections on \'{module_path}\' (this may take a while)...')

    # the inspector writes its XML reports into the output dir as a side effect
    ret = run_inspection(inspect_sh, project_dir, profile_path, output_dir, module_path, sandbox_dir)

    # guard: non-zero here means inspect.sh failed without producing results
    if ret != 0:
      print('pch: inspect.sh failed', file = sys.stderr)
      sys.exit(1)

    # keep only the findings inside the target that no exclusion or ignore rule removes
    problems = [ problem for problem in parse_results(output_dir) if not f'/{problem[0]}'.startswith(root_excludes) ]
    problems = filter_results(problems, module_path, exclude_substrings, include_extensions, ignore_inspections)

  finally:
    shutil.rmtree(sandbox_dir, ignore_errors = True)

  # report each finding in the order the inspection reports listed it
  for filepath, line, severity, inspection, description in problems:
    print(format_problem(filepath, line, severity, inspection, description))

  # print summary (same style as pcf)
  if problems:
    print(f'Found issues in {len({ problem[0] for problem in problems })} source files')
  else:
    print('Success: no issues found')


# entry point when executed as a script rather than imported as a module
if __name__ == '__main__':
  main()
