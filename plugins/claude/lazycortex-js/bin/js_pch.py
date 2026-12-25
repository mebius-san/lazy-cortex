"""
JetBrains offline inspection runner for JavaScript.

Report the findings of a WebStorm or PyCharm code inspection of a project directory in a terminal-friendly
format.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
# noinspection PyPep8Naming
# stdlib convention
import xml.etree.ElementTree as ET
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
import js_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The pch configuration: each key it carries holds a list of path substrings, extensions or inspection names.
_Config = dict[str, list[str]]

# The project file that carries the configuration, and the keys that lead to it
PACKAGE_JSON = 'package.json'
CONFIG_SECTION = 'lazy-js'
CONFIG_KEY = 'pch'

# Hardcoded exclusions that should never be scanned
HARDCODED_EXCLUDES = [ 'node_modules' ]

# The git executable, its option naming the directory to work in, and the arguments that make it print the tracked
# files and the untracked ones no ignore rule covers, each ended by a NUL
GIT = 'git'
GIT_IN_DIR = '-C'
GIT_KNOWN_ARGS = ( 'ls-files', '-z', '--cached', '--others', '--exclude-standard' )
GIT_PATH_END = '\0'

# File extensions inspected when the configuration names none
DEFAULT_EXTENSIONS = [ '.js', '.mjs', '.cjs' ]

# Relative path of inspect.sh inside an IDE home directory, and inside an application bundle
INSPECT_SH_IN_HOME = os.path.join('bin', 'inspect.sh')
INSPECT_SH_IN_APP = os.path.join('Contents', 'bin', 'inspect.sh')

# Directories that hold installed application bundles (searched in order)
APP_DIRS = [ '~/Applications', '/Applications' ]

# System path entries that must NOT be symlinked (locked by the running IDE instance)
SYSTEM_SKIP = { '.pid', '.port', '.appinfo', 'index', 'caches' }

# Config path entries that must NOT be symlinked (lock file held by the running IDE instance)
CONFIG_SKIP = { '.lock' }

# Prefix used by the IDE in XML output file paths
PROJECT_DIR_PREFIX = 'file://$PROJECT_DIR$/'

# JetBrains base directories that hold the per-version system and config directories of every product
CACHES_BASE = '~/Library/Caches/JetBrains'
CONFIG_BASE = '~/Library/Application Support/JetBrains'

# Names of the sandbox entries: the mirrored config and system directories, the results and the VM options file
SANDBOX_CONFIG = 'config'
SANDBOX_SYSTEM = 'system'
SANDBOX_OUT = 'out'
SANDBOX_VM_OPTIONS = 'pch.vmoptions'
SANDBOX_PREFIX = 'pch_'

# Extension of an inspection report, and the element and attribute names read from one
REPORT_EXT = '.xml'
TAG_PROBLEM = 'problem'
TAG_FILE = 'file'
TAG_LINE = 'line'
TAG_PROBLEM_CLASS = 'problem_class'
TAG_DESCRIPTION = 'description'
ATTR_SEVERITY = 'severity'

# Exit code of a run stopped by a project file that cannot be read
EXIT_CONFIG = 2

# Index of the inspection name in a finding tuple
INSPECTION_FIELD = 3

# Level a finding gets when its native severity is absent from the map
DEFAULT_LEVEL = 'note'

# Path of the project's inspection profile, relative to the project root
PROFILE_PARTS = ( '.idea', 'inspectionProfiles', 'Project_Default.xml' )

# Configuration keys
KEY_EXCLUDE = 'exclude'
KEY_EXTENSIONS = 'include_extensions'
KEY_IGNORE = 'ignore'

# Messages printed to the operator
MSG_NO_ENGINE = 'pch: inspect.sh not found. Set WEBSTORM_HOME or PYCHARM_HOME, or install WebStorm or PyCharm.'
MSG_NO_PROFILE = 'pch: warning: inspection profile not found, using IDE defaults'
MSG_FAILED = 'pch: inspect.sh failed'
MSG_CLEAN = 'Success: no issues found'
MSG_FOUND = 'Found issues in {count} source files'

# Map IDE severity levels to standard linter levels (mypy/jscf style)
SEVERITY_MAP = {
  'error': 'error',
  'warning': 'warning',
  'weak warning': 'note',
  'info': 'note',
  'typo': 'note',
  'grammar': 'note',
  'server problem': 'error',
}


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class InspectProduct:
  """
  JetBrains IDE product that can run the offline inspection.

  Attributes:
    home_var: Environment variable that names the product's home directory.
    app_names: Names of the product's application bundles, in search order.
    data_prefix: Prefix of the product's per-version data directory names.
    vm_options_var: Environment variable through which the product reads a VM options file.
  """

  home_var: str
  app_names: tuple[str, ...]
  data_prefix: str
  vm_options_var: str


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class InspectEngine:
  """
  Located inspection engine: the launcher script and the product it belongs to.

  Attributes:
    inspect_sh: Absolute path to the product's inspect.sh.
    product: Product the launcher belongs to.
  """

  inspect_sh: str
  product: InspectProduct


# Products that can inspect JavaScript, searched in order: the JavaScript IDE first
PRODUCTS = (
  InspectProduct(home_var = 'WEBSTORM_HOME',
                 app_names = ( 'WebStorm.app', ),
                 data_prefix = 'WebStorm',
                 vm_options_var = 'WEBIDE_VM_OPTIONS'),
  InspectProduct(home_var = 'PYCHARM_HOME',
                 app_names = ( 'PyCharm.app', 'PyCharm Professional.app' ),
                 data_prefix = 'PyCharm',
                 vm_options_var = 'PYCHARM_VM_OPTIONS'),
)


# ----------------------------------------------------------------------------------------
class ConfigError(Exception):
  """
  Error for a project file the runner cannot read its configuration from.

  Its message names the file and the cause.
  """


# ----------------------------------------------------------------------------------------
def load_config() -> _Config:
  """
  Load configuration from the nearest `package.json` between the working directory and its checkout's root.

  Guarantees:
    - Never raises for a missing `package.json` or an absent `pch` object under its `lazy-js` key; both cases
      return an empty mapping.
    - A `package.json` that cannot be read or is not valid JSON raises `ConfigError` and nothing else, with a
      message that names the file and the cause.
    - A key the runner reads that holds anything but a list of strings raises `ConfigError` naming the key and
      the value found; a value is never coerced into a list.

  Returns:
    Configuration dictionary for the pch tool.

  Raises:
    ConfigError: If the nearest `package.json` cannot be read, is not UTF-8, or is not valid JSON, or if one of the
      keys `exclude`, `include_extensions`, `ignore` of the `pch` object holds anything but a list of strings; the
      message names the file and the cause, or the key and the value found.
  """

  # Contract:
  # NEVER raises for a missing `package.json` or an absent `pch` object under its `lazy-js` key; both
  # cases return an empty mapping.
  # A `package.json` that cannot be read or is not valid JSON raises ConfigError and NOTHING else, with a
  # message that names the file and the cause.
  # A key the runner reads that holds anything but a list of strings raises ConfigError naming the key and the
  # value found; a value is NEVER coerced into a list.

  # the nearest project file from the working directory up to the checkout root, so a nested subproject keeps
  # its own
  found = js_locator.find_nearest_dir(Path.cwd(), PACKAGE_JSON)

  # guard: no package.json — no configuration to load
  if found is None:
    return {}

  # the whole file is parsed to reach one nested object; a file the consumer broke is reported by name
  package = found / PACKAGE_JSON
  try:
    with open(package, encoding = 'utf-8') as fle:
      data = json.load(fle)
  except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
    raise ConfigError(f'cannot read {package}: {error}') from error

  # an absent or misshapen section means "defaults" — an empty mapping is the neutral config
  section = data.get(CONFIG_SECTION) if isinstance(data, dict) else None
  config = section.get(CONFIG_KEY) if isinstance(section, dict) else None

  # guard: no pch object — nothing is configured
  if not isinstance(config, dict):
    return {}

  # every key the runner reads holds a list of strings; any other shape is the consumer's mistake, named as such
  for key in ( KEY_EXCLUDE, KEY_EXTENSIONS, KEY_IGNORE ):
    value = config.get(key, [])

    # guard: a value that is not a list of strings is refused by name, never coerced
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
      name = f'"{CONFIG_SECTION}"."{CONFIG_KEY}"."{key}"'
      raise ConfigError(f'{package}: {name} must be a list of strings, found {json.dumps(value)}')
  return config


# ----------------------------------------------------------------------------------------
def find_engine() -> InspectEngine | None:
  """
  Locate the `inspect.sh` launcher of an IDE that can inspect JavaScript.

  An explicit home environment override of any product wins over the conventional installation locations, and
  within each of the two the JavaScript IDE is preferred over the Python one.

  Guarantees:
    - Never raises when inspect.sh cannot be located anywhere; None is returned instead.

  Returns:
    The located engine, or None if no IDE with an `inspect.sh` is found.
  """

  # Contract:
  # NEVER raises when inspect.sh cannot be located anywhere; None is returned instead of raising.

  # Domain(pytool.inspection-sandbox):
  # # Locating the offline inspection engine among several IDE products
  # An offline inspection of JavaScript can be run by more than one IDE product: the dedicated JavaScript
  # IDE, or a Python IDE that bundles the same JavaScript analysis. An explicit environment override always
  # takes precedence over the built-in list of conventional installation locations, whichever product it
  # names, so an operator can point at a non-standard installation without any other configuration change.
  # Within each of the two stages the JavaScript IDE is tried before the Python one.

  # check the home environment variable of every product first
  for product in PRODUCTS:
    home = os.environ.get(product.home_var)
    if home and os.path.isfile(candidate := os.path.join(home, INSPECT_SH_IN_HOME)):
      return InspectEngine(inspect_sh = candidate, product = product)

  # check known installation paths
  for product in PRODUCTS:
    for app_name in product.app_names:
      for app_dir in APP_DIRS:
        candidate = os.path.join(os.path.expanduser(app_dir), app_name, INSPECT_SH_IN_APP)
        if os.path.isfile(candidate):
          return InspectEngine(inspect_sh = candidate, product = product)

  # neither an env var nor any known install path resolved — the caller reports the miss
  return None


# ----------------------------------------------------------------------------------------
def _find_data_path(base: str, prefix: str) -> str | None:
  """
  Locate the active data directory of a product under a JetBrains base directory.

  Among several installed versions of the product, the directory whose name sorts highest as plain text is the
  active one.

  Args:
    base: JetBrains base directory, which may start with `~`.
    prefix: Prefix of the product's per-version directory names.

  Returns:
    Absolute path to the directory, or None if not found.
  """
  base_dir = os.path.expanduser(base)

  # guard: no JetBrains base directory
  if not os.path.isdir(base_dir):
    return None

  # Domain(pytool.inspection-sandbox):
  # # Selecting among several installed versions of the chosen IDE product
  # A host may carry data directories from more than one installed IDE version at once, left behind
  # by upgrades, and from more than one product. Only the directories of the product that runs the
  # inspection count: those whose name starts with that product's prefix. Among them the choice is made on
  # the directory name alone: the one whose name compares highest as plain text wins, without parsing a
  # version string and without regard to which version was used last.

  # find the product's directories, pick the highest name in plain-text order
  candidates = sorted(( entry for entry in os.listdir(base_dir) if entry.startswith(prefix) ), reverse = True)
  for name in candidates:
    path = os.path.join(base_dir, name)
    if os.path.isdir(path):
      return path

  # no entry of the product resolved to a directory
  return None


# ----------------------------------------------------------------------------------------
def find_system_path(product: InspectProduct) -> str | None:
  """
  Locate the active system (caches) directory of a product.

  Guarantees:
    - Never raises when no system directory can be found; None is returned instead.

  Args:
    product: Product that runs the inspection.

  Returns:
    Absolute path to the system directory, or None if not found.
  """

  # Contract:
  # NEVER raises when no system directory of the product can be found; None is returned instead of raising.

  return _find_data_path(CACHES_BASE, product.data_prefix)


# ----------------------------------------------------------------------------------------
def find_config_path(product: InspectProduct) -> str | None:
  """
  Locate the active configuration directory of a product.

  Guarantees:
    - Never raises when no config directory can be found; None is returned instead.

  Args:
    product: Product that runs the inspection.

  Returns:
    Absolute path to the config directory, or None if not found.
  """

  # Contract:
  # NEVER raises when no config directory of the product can be found; None is returned instead of raising.

  return _find_data_path(CONFIG_BASE, product.data_prefix)


# ----------------------------------------------------------------------------------------
def prepare_sandbox_config(sandbox_dir: str, real_config: str | None) -> str:
  """
  Create a sandbox config directory with symlinks to the real IDE config.

  Symlink everything except the lock file so the inspection gets SDK and
  interpreter settings while avoiding lock conflicts with the running IDE.

  Guarantees:
    - Never writes to, modifies, or deletes anything inside the real IDE configuration directory;
      real_config is only ever read from.

  Args:
    sandbox_dir: root sandbox directory.
    real_config: path to the real IDE config directory, or None.

  Returns:
    Path to the sandbox config directory.
  """

  # Contract:
  # real_config is only ever read; this function NEVER writes to, modifies, or deletes anything inside
  # the real IDE configuration directory.

  config_dir = os.path.join(sandbox_dir, SANDBOX_CONFIG)
  os.makedirs(config_dir)

  # guard: no real config to symlink from
  if real_config is None or not os.path.isdir(real_config):
    return config_dir

  # mirror the real config so the inspection inherits SDK and interpreter settings
  for entry in os.listdir(real_config):
    # the directory lock file is left out of the mirror: a running IDE session holds it
    if entry in CONFIG_SKIP:
      continue
    os.symlink(os.path.join(real_config, entry), os.path.join(config_dir, entry))

  # the VM options file needs this path to redirect idea.config.path
  return config_dir


# ----------------------------------------------------------------------------------------
def prepare_sandbox_system(sandbox_dir: str, real_system: str | None) -> str:
  """
  Create a sandbox system directory with symlinks to the real IDE system.

  Symlink everything except exclusively-locked entries (.pid, index, caches)
  so the inspection gets library stubs and SDK data while avoiding lock conflicts.

  Guarantees:
    - Never writes to, modifies, or deletes anything inside the real IDE system directory;
      real_system is only ever read from.

  Args:
    sandbox_dir: root sandbox directory.
    real_system: path to the real IDE system directory, or None.

  Returns:
    Path to the sandbox system directory.
  """

  # Contract:
  # real_system is only ever read; this function NEVER writes to, modifies, or deletes anything inside
  # the real IDE system directory.

  system_dir = os.path.join(sandbox_dir, SANDBOX_SYSTEM)
  os.makedirs(system_dir)

  # guard: no real system to symlink from
  if real_system is None or not os.path.isdir(real_system):
    return system_dir

  # mirror the real system dir so the inspection inherits library stubs and SDK data
  for entry in os.listdir(real_system):
    # entries tied to one running IDE process are left out of the mirror
    if entry in SYSTEM_SKIP:
      continue
    os.symlink(os.path.join(real_system, entry), os.path.join(system_dir, entry))

  # the VM options file needs this path to redirect idea.system.path
  return system_dir


# ----------------------------------------------------------------------------------------
def run_inspection(engine: InspectEngine,
                   project_dir: str,
                   profile_path: str,
                   output_dir: str,
                   module_path: str,
                   sandbox_dir: str) -> int:
  """
  Run the engine's `inspect.sh` on the project.

  The inspection runs alongside an IDE of the same product that is open.

  Guarantees:
    - Returns 0 whenever the run produced at least one XML result file, regardless of inspect.sh's own
      process exit code; a non-zero return value means inspect.sh failed to produce any results at all.

  Notes:
    - Writes the VM options file into `sandbox_dir` and hands it to inspect.sh through the VM options variable of
      the engine's own product only.
    - When the run produced no results, prints inspect.sh's captured stdout to stdout and its stderr to stderr.

  Args:
    engine: Inspection engine to run, as located by `find_engine`.
    project_dir: Absolute path to the project root.
    profile_path: Absolute path to the inspection profile XML, or an empty string to use the IDE defaults.
    output_dir: Directory where the XML results are written.
    module_path: Subdirectory of the project that limits the inspection scope, or `.` for the full project.
    sandbox_dir: Existing directory that receives the VM options file and holds the JVM config, system, and log
      paths of the run.

  Returns:
    Zero when at least one XML result file was produced, whatever inspect.sh's own exit code was. Otherwise
    inspect.sh's exit code when it is non-zero, or 1 when inspect.sh reported success without producing results.
  """

  # Contract:
  # A return value of 0 means the run produced at least one XML result file, even when inspect.sh's own
  # process exit code was non-zero. A non-zero return value means inspect.sh failed to produce any
  # results at all.

  cmd = [ engine.inspect_sh, project_dir, profile_path, output_dir, '-v0' ]

  # always pass -d to limit scope to the target directory;
  # without -d, inspect.sh inspects ALL registered modules (including sibling repos)
  cmd.extend([ '-d', os.path.join(project_dir, module_path) ])

  # write a VM options file that redirects system/config/log to the sandbox
  # so inspect.sh can run alongside an open IDE;
  # the sandbox config directory symlinks real SDK and interpreter settings
  # but omits the lock file to avoid DirectoryLock conflicts
  vm_opts_path = os.path.join(sandbox_dir, SANDBOX_VM_OPTIONS)
  with open(vm_opts_path, 'w', encoding = 'utf-8') as fle:
    fle.write(f'-Didea.system.path={sandbox_dir}/{SANDBOX_SYSTEM}\n')
    fle.write(f'-Didea.config.path={sandbox_dir}/{SANDBOX_CONFIG}\n')
    fle.write(f'-Didea.log.path={sandbox_dir}/log\n')

  # Domain(pytool.inspection-sandbox):
  # # Each IDE product reads the sandbox redirection under its own name
  # The redirection of an engine's working paths into a private sandbox reaches the engine through an
  # environment variable, and every IDE product reads a variable of its own name. The run therefore sets
  # the variable of the product whose engine was located, and no other: a variable of another product
  # would be ignored and the run would contend with an open IDE.

  # inspect.sh reads the sandbox redirection only through its product's environment variable
  env = os.environ.copy()
  env[engine.product.vm_options_var] = vm_opts_path

  # run to completion with output captured — it is surfaced selectively below, never streamed
  result = subprocess.run(cmd, capture_output = True, text = True, check = False, env = env, encoding = "utf-8")

  # check whether the output directory has any XML results
  has_results = os.path.isdir(output_dir) and any(name.endswith(REPORT_EXT) for name in os.listdir(output_dir))

  # no results means inspect.sh did not complete, whatever its exit code; only then surface its
  # stdout/stderr (the IDE dumps noisy JVM warnings on every run) and report the failure code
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
  Parse IDE XML inspection output into structured findings.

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
    if not filename.endswith(REPORT_EXT):
      continue

    # a report that does not parse is reported and skipped, never fatal
    try:
      tree = ET.parse(os.path.join(output_dir, filename))
    except ET.ParseError as error:
      print(f'pch: warning: failed to parse {filename}: {error}', file = sys.stderr)
      continue

    # each report holds one `problem` element per finding
    for problem in tree.getroot().iter(TAG_PROBLEM):
      file_elem = problem.find(TAG_FILE)
      line_elem = problem.find(TAG_LINE)
      problem_class_elem = problem.find(TAG_PROBLEM_CLASS)
      description_elem = problem.find(TAG_DESCRIPTION)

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
        severity = problem_class_elem.get(ATTR_SEVERITY, '').lower()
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
    include_extensions: file extensions to include (e.g. '.js'); empty means all.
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
    if item[INSPECTION_FIELD] in ignore_inspections:
      continue

    # the finding cleared every filter, so it survives into the report
    filtered.append(item)

  # only the findings that survived every filter are worth printing
  return filtered


# ----------------------------------------------------------------------------------------
def find_known_files(project_dir: str) -> set[str] | None:
  """
  Ask git for the files of the project it knows: the tracked ones and the untracked ones no ignore rule covers.

  Args:
    project_dir: Project root the paths are relative to.

  Returns:
    The project-relative paths of the known files; None when the project is in no checkout or git cannot be asked.
  """
  # git may be missing from the machine — then nothing declares which files are the project's own
  try:
    done = subprocess.run([ GIT, GIT_IN_DIR, project_dir, *GIT_KNOWN_ARGS ], capture_output = True, text = True,
                          check = False, encoding = 'utf-8')
  except OSError:
    return None

  # guard: a directory outside any checkout, or a question git could not answer
  if done.returncode != 0:
    return None
  return { name for name in done.stdout.split(GIT_PATH_END) if name }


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
    Formatted string matching mypy/jscf style: file:line: severity: description  [code].
  """

  # a native level absent from the mapping, an empty one included, is reported as a note
  return f'{filepath}:{line}: {SEVERITY_MAP.get(severity, DEFAULT_LEVEL)}: {description}  [{inspection}]'


# ----------------------------------------------------------------------------------------
def main() -> None:
  """
  Run the JetBrains inspection on the requested path and report its findings.

  Guarantees:
    - Exits the process with status 1 only when inspect.sh cannot be located or the inspection run fails
      to produce results; findings that inspect.sh reports are never treated as a failure, however many
      are found.
    - Exits the process with status 2, after one line on stderr naming the file and the cause, when the
      project's `package.json` cannot be read, is not valid JSON, or holds a configuration key that is not a list
      of strings; it never ends the run with a traceback.
    - The sandbox directory is always removed before this function returns or the process exits, even
      when the inspection run fails.

  Notes:
    - The project is the nearest directory holding `package.json` from the working directory up to the checkout
      root, else the checkout root itself.
    - Inside a git checkout a finding in a file the checkout ignores is not reported, unless that file is the
      target itself; outside a checkout every file of the target is judged.
  """

  # Contract:
  # This function exits the process with status 1 only when inspect.sh cannot be located or when the
  # inspection run fails to produce results; findings that inspect.sh reports are NEVER treated as a
  # failure exit, no matter how many are found.
  # A `package.json` that cannot be read, is not valid JSON, or holds a configuration key that is not a list
  # of strings exits the process with status 2 after one line on stderr naming the file and the cause; it
  # NEVER ends the run with a traceback.

  # project settings supply the excludes, extensions and ignored inspections applied below
  try:
    config = load_config()
  # the consumer's own project file is broken: say which and why, and stop
  except ConfigError as error:
    print(f'pch: {error}', file = sys.stderr)
    sys.exit(EXIT_CONFIG)

  # setup CLI parser
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(description = 'Run JetBrains (WebStorm or PyCharm) offline inspections')
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument('path', nargs = '?', default = '.',
                      help = 'target directory to inspect')
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument('--exclude', action = 'append', metavar = 'SUBSTRING',
                      help = 'exclude files or directories containing this substring')
  args = parser.parse_args()

  # the project is the nearest directory holding `package.json` from the working directory up to the checkout
  # root, else that root; the target, named from the working directory, is taken relative to the project so it
  # matches the XML output paths
  project_dir = str(js_locator.find_nearest_dir(Path.cwd(), PACKAGE_JSON)
                    or js_locator.query_checkout_toplevel(Path.cwd()))
  module_path = os.path.relpath(os.path.realpath(args.path), project_dir)

  # the inspection runs through the IDE's own launcher script
  engine = find_engine()
  # guard: no inspect.sh on this machine — nothing can run the inspection
  if engine is None:
    print(MSG_NO_ENGINE, file = sys.stderr)
    sys.exit(1)

  # resolve inspection profile
  profile_path = os.path.join(project_dir, *PROFILE_PARTS)
  # guard: no project inspection profile — fall back to the IDE's defaults
  if not os.path.isfile(profile_path):
    print(MSG_NO_PROFILE, file = sys.stderr)
    profile_path = ''

  # get excludes from config, CLI args can extend the list
  config_excludes = list(config.get(KEY_EXCLUDE, []))

  # an entry that starts with a slash covers that path of the project only, not every path containing its text
  root_excludes = tuple(exclude for exclude in config_excludes if exclude.startswith('/'))
  config_excludes = [ exclude for exclude in config_excludes if not exclude.startswith('/') ]

  # Domain(pytool.scan-exclusions):
  # # Precedence among layered exclusion rules of a JavaScript inspection
  # Three layers of exclusion rules combine to decide what an inspection run skips. A baseline of
  # exclusions — the installed dependencies of the project — applies unconditionally and cannot be
  # overridden by any other layer. Project-configured exclusions and command-line exclusions both widen
  # that baseline. The one exception is that when the operator explicitly targets a specific directory for
  # inspection, any project-configured exclusion that would have hidden a part of that exact target is
  # dropped for the run — an explicit request to inspect a directory must never be silently defeated by a
  # general-purpose exclusion rule.
  # A project-configured exclusion covers every path that contains its text. One that starts with a slash
  # names a path from the project root instead, so a directory of the same name elsewhere is still
  # inspected. The exception for an explicitly targeted directory applies to both forms.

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

  # get file extensions to include from config; the JavaScript extensions when it names none
  include_extensions = list(config.get(KEY_EXTENSIONS, DEFAULT_EXTENSIONS))

  # get inspection names to ignore from config
  ignore_inspections = list(config.get(KEY_IGNORE, []))

  # prepare sandbox: symlink real config (SDK settings) and system (stubs) minus locked entries
  sandbox_dir = tempfile.mkdtemp(prefix = SANDBOX_PREFIX)

  # Contract:
  # The sandbox directory is ALWAYS removed before this function returns or the process exits, even when
  # the inspection run fails.

  # fill the sandbox and run the inspection with the cleanup guaranteed by the finally clause below
  try:
    prepare_sandbox_config(sandbox_dir, find_config_path(engine.product))
    prepare_sandbox_system(sandbox_dir, find_system_path(engine.product))
    output_dir = os.path.join(sandbox_dir, SANDBOX_OUT)
    os.makedirs(output_dir)

    # the run is slow, so the operator is told it started
    print(f'pch: running IDE inspections on \'{module_path}\' (this may take a while)...')

    # the inspector writes its XML reports into the output dir as a side effect
    ret = run_inspection(engine, project_dir, profile_path, output_dir, module_path, sandbox_dir)

    # guard: non-zero here means inspect.sh failed without producing results
    if ret != 0:
      print(MSG_FAILED, file = sys.stderr)
      sys.exit(1)

    # keep only the findings inside the target that no exclusion or ignore rule removes
    problems = [ problem for problem in parse_results(output_dir) if not f'/{problem[0]}'.startswith(root_excludes) ]
    problems = filter_results(problems, module_path, exclude_substrings, include_extensions, ignore_inspections)

    # Domain(pytool.scan-exclusions):
    # # Files a project ignores are not inspected
    # Inside a version-controlled checkout, the files a run judges are the ones the project counts as its own:
    # those under version control, and new ones its ignore rules do not cover. A file the project ignores is
    # someone else's or a build product, and a finding in it is never reported. The one exception follows the
    # rule for every exclusion: a file the operator names as the target itself is judged, ignored or not. Outside
    # a checkout nothing declares what is the project's own, and every file of the target is judged.

    # inside a checkout a finding counts only in a file git knows, or in the one file the run was pointed at
    known = find_known_files(project_dir)
    if known is not None:
      problems = [ problem for problem in problems if problem[0] in known or problem[0] == module_path ]

  finally:
    shutil.rmtree(sandbox_dir, ignore_errors = True)

  # report each finding in the order the inspection reports listed it
  for filepath, line, severity, inspection, description in problems:
    print(format_problem(filepath, line, severity, inspection, description))

  # print summary (same style as jscf)
  if problems:
    print(MSG_FOUND.format(count = len({ problem[0] for problem in problems })))
  else:
    print(MSG_CLEAN)


# entry point when executed as a script rather than imported as a module
if __name__ == '__main__':
  main()
