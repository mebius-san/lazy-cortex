from __future__ import annotations

import argparse
import ast
import os
import re
import sys
from pathlib import Path

from collections import defaultdict

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import python_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import py_sources  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pcf  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Hardcoded exclusions that should never be scanned
HARDCODED_EXCLUDES = ['.venv', '__pycache__']

# Regex matching a valid waiver comment (non-empty explanation after the colon)
WAIVER_RE = re.compile(r'#\s*waiver:\s*\S')

# Regex matching a waiver marker regardless of whether a reason follows
WAIVER_MARKER_RE = re.compile(r'#\s*waiver:')

# Check name every finding of this checker carries
TYPE_ONLY_CHECK = 'type-only-import'

# Note printed for an import used only in type hints; `{name}` is the imported name, `{mod}` its module
TYPE_ONLY_NOTE = 'import {name} from {mod} is only used in type hints'

# Verbose-mode note for a waiver marker without a reason; `{name}` / `{mod}` name the import it fails to waive
INVALID_WAIVER_NOTE = 'invalid waiver (empty reason) for import {name} from {mod} — finding not suppressed'


# ----------------------------------------------------------------------------------------
def load_config() -> dict:
  """
  Load configuration from the nearest `pyproject.toml` between the working directory and its checkout's root.

  Guarantees:
    - Returns an empty dict, never raises, when `pyproject.toml` is missing, carries no
      `[tool.toi]` section, or cannot be used.
    - A `pyproject.toml` that cannot be used is reported by one line on stderr naming the file
      and the reason.

  Returns:
    Configuration dictionary for the toi tool.
  """

  # Contract:
  # Returns an empty dict when `pyproject.toml` is missing, carries no `[tool.toi]` section, or cannot
  # be used; never raises for any of these conditions. A file that cannot be used is reported by one
  # line on stderr naming the file and the reason.

  # the nearest project config from the working directory up to the checkout root, so a nested subproject keeps
  # its own
  found = python_locator.find_nearest_dir(Path.cwd(), 'pyproject.toml')

  # guard: no pyproject.toml — no configuration to load
  if found is None:
    return {}

  # only this tool's own section is of interest; an absent section, or a file that cannot be used and was
  # reported as such, means default behaviour
  return pcf.read_tool_section(found / 'pyproject.toml', 'toi') or {}


# ----------------------------------------------------------------------------------------

# Define alias for (module, import-statement line number, imported-name line number)
ImportInfo = tuple[str | None, int, int]

# Define alias for one suggestion: (line number, module, imported name)
Suggestion = tuple[int, str | None, str]

# Define alias for output structure: filepath -> list of suggestions
SuggestionsMap = dict[str, list[Suggestion]]


class TypeOnlyImportAnalyzer(ast.NodeVisitor):
  """
  AST visitor to detect imports used only in type annotations.
  
  Analyze Python source code to identify imports that are used exclusively in type
  annotations and could potentially be moved to TYPE_CHECKING blocks.
  
  Responsibilities:
    - Track imported names and their usage contexts (runtime vs annotation).
    - Detect TYPE_CHECKING blocks and future annotations imports.
    - Identify names used only in type annotations.
  
  Guarantees:
    - Every name bound by a module-level import outside a `TYPE_CHECKING` block is recorded
      with its source module, the import statement's line, and its own line.
    - A name used inside a type annotation is tracked separately from a name used at runtime;
      a name used in both contexts is tracked in both.
    - A block becomes type-checking-only only when its condition is the bare `TYPE_CHECKING`
      name; detecting one never depends on what the block contains.

  Attributes:
    imported_names: mapping of imported names to their source modules and line numbers.
    runtime_refs: set of names used in runtime expressions.
    ann_refs: set of names used in type annotations, including names that are also used at runtime.
    has_future_annotations: whether `from __future__ import annotations` is present.
    has_type_checking_block: whether any `if TYPE_CHECKING`: block is used.
    in_type_checking: whether currently visiting inside a TYPE_CHECKING block.
  """

  def __init__(self) -> None:
    """
    Initialize the AST analyzer with empty tracking collections.
    
    Sets up all necessary data structures to track imported names, usage contexts,
    and special import patterns during AST traversal.
    """

    # Contract:
    # Every name introduced by a module-level `import` or `from ... import` statement outside
    # a `TYPE_CHECKING` block is present in `imported_names`, keyed by the name actually bound
    # (the alias when one is given), mapped to its source module, the import statement's own
    # line, and the individual name's line.

    # store imported names and their source modules
    self.imported_names: dict[str, ImportInfo] = { }

    # store names used in runtime expressions
    self.runtime_refs: set[str] = set()

    # store every name used in a type annotation, whether or not it also appears at runtime
    self.ann_refs: set[str] = set()

    # flag to track if `from __future__ import annotations` is present
    self.has_future_annotations: bool = False

    # flag to track if any `if TYPE_CHECKING:` block is used
    self.has_type_checking_block: bool = False

    # flag to indicate if we're inside a TYPE_CHECKING block
    self.in_type_checking: bool = False

    # flag to indicate we're visiting an annotation expression
    self._in_annotation: bool = False


  # waiver: ast visitor methods must use `visit_<NodeType>` naming (PascalCase suffix required by ast.NodeVisitor)
  # pylint: disable=invalid-name
  def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
    """
    Visit ImportFrom nodes to track imported names and detect future annotations.
    
    Args:
      node: the ImportFrom AST node to process
    """
    # check for `from __future__ import annotations`
    if node.module == '__future__':
      for alias in node.names:
        if alias.name == 'annotations':
          self.has_future_annotations = True

    # imports inside TYPE_CHECKING are already type-only and are not recorded
    if self.in_type_checking:
      return

    # record each imported symbol, its source module, and both the statement
    # line (shared by all names in the block) and the name's own line
    for alias in node.names:
      name = alias.asname or alias.name
      self.imported_names[name] = (node.module, node.lineno, alias.lineno)


  # waiver: ast visitor methods must use `visit_<NodeType>` naming (PascalCase suffix required by ast.NodeVisitor)
  # pylint: disable=invalid-name
  def visit_Import(self, node: ast.Import) -> None:
    """
    Visit Import nodes to track imported names.
    
    Args:
      node: the Import AST node to process
    """
    # imports inside TYPE_CHECKING are already type-only and are not recorded
    if self.in_type_checking:
      return

    # record each import symbol, source module, and the name's own line
    for alias in node.names:
      name = alias.asname or alias.name
      self.imported_names[name] = (alias.name, node.lineno, alias.lineno)


  # waiver: ast visitor methods must use `visit_<NodeType>` naming (PascalCase suffix required by ast.NodeVisitor)
  # pylint: disable=invalid-name
  def visit_If(self, node: ast.If) -> None:
    """
    Visit If nodes to detect and handle TYPE_CHECKING blocks.
    
    Args:
      node: the If AST node to process
    """

    # Domain(pytool.import-discipline):
    # # Type-checking-only conditional block
    # A conditional block that tests a single well-known guard name is a type-checking-only region:
    # code inside it never executes at runtime, so any import located there already carries
    # type-only intent and is never treated as a type-only-import candidate that could be moved
    # behind the guard again.

    # Contract:
    # `has_type_checking_block` becomes true the moment an `if TYPE_CHECKING:` block is visited,
    # regardless of what the block contains; only a bare `TYPE_CHECKING` name as the test
    # qualifies a block as type-checking-only, so any other conditional is analyzed normally
    # and its imports are tracked as ordinary runtime imports.

    # detect and enter TYPE_CHECKING blocks
    if isinstance(node.test, ast.Name) and node.test.id == 'TYPE_CHECKING':
      self.has_type_checking_block = True
      prev = self.in_type_checking
      self.in_type_checking = True
      for stmt in node.body:  # type: ast.AST
        self.visit(stmt)
      self.in_type_checking = prev
    else:
      self.generic_visit(node)


  # waiver: ast visitor methods must use `visit_<NodeType>` naming (PascalCase suffix required by ast.NodeVisitor)
  # pylint: disable=invalid-name
  def visit_Name(self, node: ast.Name) -> None:
    """
    Visit Name nodes to record name usage in the runtime or annotation context.
    
    Args:
      node: the Name AST node to process
    """

    # Contract:
    # A name reached while visiting a type annotation is added to `ann_refs`; a name reached
    # anywhere else is added to `runtime_refs`. A name used in both contexts ends up in both
    # sets, so only a name present in `ann_refs` and absent from `runtime_refs` is a genuine
    # type-only usage.

    # record name usage based on the current context
    if self._in_annotation:
      self.ann_refs.add(node.id)
    else:
      self.runtime_refs.add(node.id)


  # waiver: ast visitor methods must use `visit_<NodeType>` naming (PascalCase suffix required by ast.NodeVisitor)
  # pylint: disable=invalid-name
  def visit_ClassDef(self, node: ast.ClassDef) -> None:
    """
    Visit ClassDef nodes to handle base classes and class body.
    
    Args:
      node: the ClassDef AST node to process
    """
    # visit class decorators (applied at runtime when the class is created)
    for decorator in node.decorator_list:  # type: ast.AST
      self.visit(decorator)

    # visit base classes (used at runtime)
    for base in node.bases:  # type: ast.AST
      self.visit(base)  # mark names like Generic[TypeVar] as runtime-used

    # visit class body
    for stmt in node.body:  # type: ast.AST
      self.visit(stmt)


  # waiver: ast visitor methods must use `visit_<NodeType>` naming (PascalCase suffix required by ast.NodeVisitor)
  # pylint: disable=invalid-name
  def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
    """
    Visit sync and async function definition nodes to handle function annotations and body.

    Args:
      node: the FunctionDef or AsyncFunctionDef AST node to process
    """
    # visit decorators (applied at runtime when the function is defined)
    for decorator in node.decorator_list:  # type: ast.AST
      self.visit(decorator)

    # visit return annotation
    self.visit_annotation(node.returns)

    # visit positional and keyword arguments
    for arg in node.args.args + node.args.kwonlyargs:  # type: ast.AST
      self.visit(arg)

    # visit *args and **kwargs if present
    if node.args.vararg:
      # waiver: `ast.arg` is not in `ast.AST` union that `visit()` declares, but it is a valid AST node at runtime
      self.visit(node.args.vararg)  # type: ignore[arg-type]
    if node.args.kwarg:
      # waiver: `ast.arg` is not in `ast.AST` union that `visit()` declares, but it is a valid AST node at runtime
      self.visit(node.args.kwarg)  # type: ignore[arg-type]

    # handle default values for positional arguments
    # these are runtime expressions and should be visited
    # an empty defaults list would make the `-0` slice select every argument, so pair them only when present
    if node.args.defaults:
      positional_args_with_defaults = zip(
          node.args.args[-len(node.args.defaults):],  # only the args with defaults
          node.args.defaults,  # default values (aligned from the end)
          strict = True
      )
      for _, default_1 in positional_args_with_defaults:
        # waiver: `ast.expr` is not in the declared `visit()` param type, but all expr nodes are valid AST nodes
        self.visit(default_1) # type: ignore[arg-type]

    # handle default values for keyword-only arguments
    kwonly_args_with_defaults = zip(
        node.args.kwonlyargs,
        node.args.kw_defaults,
        strict = True
    )
    for _, default_2 in kwonly_args_with_defaults:
      if isinstance(default_2, ast.expr):
        # waiver: `ast.expr` is not in the declared `visit()` param type, but all expr nodes are valid AST nodes
        self.visit(default_2)  # type: ignore[arg-type]

    # visit the function body (runtime content)
    for stmt in node.body:  # type: ast.AST
      self.visit(stmt)


  # waiver: ast visitor methods must use `visit_<NodeType>` naming (PascalCase suffix required by ast.NodeVisitor)
  # pylint: disable=invalid-name
  def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
    """
    Visit AsyncFunctionDef nodes to handle function annotations and body.

    Args:
      node: the AsyncFunctionDef AST node to process
    """
    # an async function's signature and body follow the same annotation rules as a plain one
    self.visit_FunctionDef(node)


  # waiver: ast visitor methods must use `visit_<NodeType>` naming (PascalCase suffix required by ast.NodeVisitor)
  # pylint: disable=invalid-name
  def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
    """
    Visit AnnAssign nodes to handle annotated assignments.
    
    Args:
      node: the AnnAssign AST node to process
    """
    # visit the annotation part of the assignment
    self.visit_annotation(node.annotation)

    # visit the assigned value (runtime usage)
    if node.value:
      # waiver: `ast.expr` is not in the declared `visit()` param type, but all expr nodes are valid AST nodes
      self.visit(node.value)  # type: ignore[arg-type]


  def visit_arg(self, node: ast.arg) -> None:
    """
    Visit arg nodes to handle function argument annotations.
    
    Args:
      node: the arg AST node to process
    """
    # visit argument annotation if present
    self.visit_annotation(node.annotation)


  def visit_annotation(self, annotation: ast.expr | None) -> None:
    """
    Visit type annotations to track names used in type contexts.
    
    Args:
      annotation: the annotation expression to a process or None
    """
    # guard: skip if no annotation
    if annotation is None:
      return

    # the `TypeAlias` name itself is never a type-only import and is not tracked
    if isinstance(annotation, ast.Name) and annotation.id == 'TypeAlias':
      return

    # switch to annotation context
    prev = self._in_annotation
    self._in_annotation = True

    # visit all parts of the annotation
    if isinstance(annotation, ast.Name):
      self.ann_refs.add(annotation.id)
    elif isinstance(annotation, ast.Subscript):
      self.visit_annotation(annotation.value)
      self.visit_annotation(annotation.slice)
    elif isinstance(annotation, ast.Tuple):
      for elt in annotation.elts:
        self.visit_annotation(elt)
    else:
      self.visit(annotation)

    # restore context
    self._in_annotation = prev


  # waiver: ast visitor methods must use `visit_<NodeType>` naming (PascalCase suffix required by ast.NodeVisitor)
  # pylint: disable=invalid-name
  def visit_Call(self, node: ast.Call) -> None:
    """
    Visit Call nodes to handle runtime type checks like isinstance and issubclass.
    
    Args:
      node: the Call AST node to process
    """

    # Domain(pytool.import-discipline):
    # # Runtime type-check exemption
    # A name passed as the subject of a runtime type check counts as genuine runtime usage, not
    # annotation-only usage, even though it reads exactly like a type reference. Treating it as
    # annotation-only would wrongly flag its import as a type-only candidate and could break the
    # check once the import moved behind a type-checking-only guard.

    # handle isinstance and issubclass runtime type checks
    if isinstance(node.func, ast.Name) and node.func.id in { 'isinstance', 'issubclass' }:
      if len(node.args) >= 2:
        self._mark_runtime_types(node.args[1])

    # continue visiting subnodes
    self.generic_visit(node)


  def _mark_runtime_types(self, node: ast.expr) -> None:
    """
    Mark types as runtime-used when passed to isinstance or issubclass.
    
    Args:
      node: the expression node containing type references
    """
    # record runtime use of types passed to isinstance or issubclass
    if isinstance(node, ast.Name):
      self.runtime_refs.add(node.id)
    elif isinstance(node, (ast.Tuple, ast.List)):
      for elt in node.elts:
        self._mark_runtime_types(elt)
    elif isinstance(node, ast.Subscript):
      self._mark_runtime_types(node.value)
    elif isinstance(node, ast.Attribute):
      self.runtime_refs.add(node.attr)


def _has_pattern_near(source_lines: list[str], lineno: int, pattern: re.Pattern[str]) -> bool:
  """
  Check whether a waiver pattern applies to a given line.

  A pattern applies when it matches inline on the line itself or on any line of the
  contiguous block of `#` comment lines immediately above it (multi-line waiver block).

  Args:
    source_lines: list of source code lines.
    lineno: the 1-based line number to check.
    pattern: the compiled regex to match against candidate lines.

  Returns:
    True if the pattern matches inline or in the comment block directly above.
  """
  idx = lineno - 1

  # check inline on the line itself
  if 0 <= idx < len(source_lines) and pattern.search(source_lines[idx]):
    return True

  # walk up through the contiguous block of comment-only lines directly above
  prev = idx - 1
  while prev >= 0:
    stripped = source_lines[prev].strip()

    # the comment block ends at the first non-comment line
    if not stripped.startswith('#'):
      break
    if pattern.search(source_lines[prev]):
      return True
    prev -= 1

  # neither the line itself nor the comment block above it carries the pattern
  return False


def _waiver_status(source_lines: list[str], header_line: int, name_line: int) -> str:
  """
  Classify how a waiver comment affects a type-only import finding.

  A finding is silenced when a valid waiver covers either the imported name's own
  line (silences that name) or the import statement's header line (silences every
  name in the block). A waiver marker with an empty reason never silences.

  Args:
    source_lines: list of source code lines.
    header_line: 1-based line of the `import` / `from ... import (` statement.
    name_line: 1-based line of the specific imported name.

  Returns:
    `waived` when a valid waiver applies, `invalid` when only an empty-reason
    waiver marker applies, `active` otherwise.
  """

  # Domain(pytool.marker-grammar):
  # # Waiver scope for a type-only import finding
  # A finding is silenced only by a waiver carrying a non-empty reason, placed either on the
  # imported name's own line (silencing that one name) or on the import statement's header line
  # (silencing every name declared in that statement). Either position also accepts the waiver
  # anywhere in the run of comment lines directly above that line. A waiver marker present without a reason
  # never silences the finding; it is instead reported separately as an invalid waiver so the
  # missing reason stays visible.

  # a valid waiver on the name line or the block header silences the finding
  if _has_pattern_near(source_lines, name_line, WAIVER_RE) \
      or _has_pattern_near(source_lines, header_line, WAIVER_RE):
    return 'waived'

  # an empty-reason waiver marker is present but does not silence
  if _has_pattern_near(source_lines, name_line, WAIVER_MARKER_RE) \
      or _has_pattern_near(source_lines, header_line, WAIVER_MARKER_RE):
    return 'invalid'

  # no waiver of any kind covers this import, so the finding stands
  return 'active'


def analyze_file(path: str) -> tuple[list[Suggestion], str | None, int, list[Suggestion]]:
  """
  Analyze a Python file to identify type-only import opportunities.

  Guarantees:
    - A finding reaches the returned suggestions only when its import carries no valid waiver;
      a valid waiver removes it from suggestions and is folded into the waived count instead.
    - An empty-reason waiver marker never suppresses a finding — it stays in suggestions and is
      also reported in the invalid list.
    - Every returned finding carries the import statement's header line, never the individual
      imported name's own line.

  Args:
    path: path to the Python file to analyze

  Returns:
    Tuple of active suggestions, optional warning message, waived-finding count,
    and the list of findings carrying an invalid (empty-reason) waiver marker.
  """

  # Domain(pytool.import-discipline):
  # # Type-only import candidacy
  # An import is a candidate for moving behind a type-checking-only guard only when the name it
  # introduces never appears in a runtime expression and appears exclusively inside type annotations.
  # A small closed set of names is exempt even when every occurrence sits inside an annotation,
  # because the runtime machinery that consumes them inspects the annotation at class-definition
  # time and needs the name already resolvable rather than deferred behind such a guard.

  # imports that must always be in the main scope even if only used in annotations
  runtime_required = {'InitVar'}

  # read and parse the file into an AST
  with open(path, 'r', encoding = 'utf-8') as handle:
    source = handle.read()
  tree = ast.parse(source, filename = path)
  source_lines = pcf.split_source_lines(source)

  # initialize and apply the analyzer
  analyzer = TypeOnlyImportAnalyzer()
  analyzer.visit(tree)

  # Contract:
  # A finding is reported in `suggestions` only when its import carries no valid waiver.
  # A valid waiver (a `# waiver:` comment with a non-empty reason, on the imported name's own
  # line or on the import statement's header line) removes the finding from `suggestions` and
  # is counted in the waived total instead. An empty-reason waiver marker never suppresses a
  # finding — it stays in `suggestions` and is reported a second time in `invalid`. Every
  # reported finding carries the import statement's header line, never the individual name's
  # own line.

  # partition type-only findings by waiver status; the note keeps the import
  # statement line (header) so output is unchanged for waiver-free files
  suggestions: list[Suggestion] = []
  invalid: list[Suggestion] = []
  waived = 0
  for name, (mod, header_line, name_line) in analyzer.imported_names.items():
    # only names used solely in annotations are candidates
    if name not in analyzer.ann_refs or name in analyzer.runtime_refs or name in runtime_required:
      continue
    status = _waiver_status(source_lines, header_line, name_line)
    if status == 'waived':
      waived += 1
      continue
    if status == 'invalid':
      invalid.append((header_line, mod, name))
    suggestions.append((header_line, mod, name))

  # Domain(pytool.import-discipline):
  # # Deferred annotation evaluation requirement
  # A module that carries a type-checking-only conditional block relies on annotations that
  # reference names available only inside that block. Those annotations must never be evaluated
  # eagerly, so the module is required to defer all annotation evaluation; a module missing that
  # deferral is flagged as a warning rather than silently accepted, since the annotations would
  # otherwise fail once evaluated.

  # emit a warning if TYPE_CHECKING is used but future import is missing
  warning = None
  if analyzer.has_type_checking_block and not analyzer.has_future_annotations:
    warning = (f'{os.path.relpath(path, start = os.getcwd())}:1: warning: uses TYPE_CHECKING but lacks '
               '`from __future__ import annotations`')

  # the caller aggregates all four channels across the tree, so none of them may be collapsed here
  return suggestions, warning, waived, invalid


def walk_dir(root: str, exclude_substrings: list[str]) -> tuple[SuggestionsMap, list[str], int, int, SuggestionsMap]:
  """
  Analyze the Python files under a path for type-only imports.

  Inside a git checkout what git ignores within the path is left out, unless git ignores the whole path.

  Guarantees:
    - A file that fails to parse as Python is excluded from every returned channel; the failure
      is reported only as a message printed to stderr.

  Args:
    root: file or directory path to scan; a file is analyzed as named
    exclude_substrings: list of substrings to exclude from file paths

  Returns:
    Tuple of suggestion map, warning list, files-processed count, total waived
    count, and the map of findings carrying an invalid (empty-reason) waiver.
  """
  # initialize containers for results and warnings
  all_suggestions: SuggestionsMap = defaultdict(list)
  invalid_map: SuggestionsMap = defaultdict(list)
  warnings: list[str] = []
  files_processed = 0
  total_waived = 0

  # combine hardcoded and user-provided exclusions
  all_excludes = HARDCODED_EXCLUDES + exclude_substrings

  # every Python file the tree holds, without what git ignores inside it (a tree git ignores whole is read in
  # full); a file named explicitly is the one file
  for path in py_sources.query_python_files(root):
    # files matching any exclusion substring are left out of the scan
    if any(sub in path for sub in all_excludes):
      continue

    # Contract:
    # A file that fails to parse as Python is excluded from every returned channel —
    # `files_processed`, the suggestion map, the warning list, and the waived count all
    # skip it; the only trace of the failure is a message printed to stderr.

    # parse the file, tallying it only on success
    try:
      suggestions, warning, waived, invalid = analyze_file(path)
      files_processed += 1
      total_waived += waived
      if suggestions:
        all_suggestions[path].extend(suggestions)
      if invalid:
        invalid_map[path].extend(invalid)
      if warning:
        warnings.append(warning)
    except (SyntaxError, UnicodeDecodeError) as error:
      print(f'[!] Cannot parse {path} ({type(error).__name__}): {error}', file = sys.stderr)

  # the processed count is reported even on a clean run, so it travels with the findings
  return all_suggestions, warnings, files_processed, total_waived, invalid_map


def main() -> None:
  """
  The main entry point for the type-only import analyzer CLI tool.

  Report the type-only imports found under a path.

  Each finding prints as `<path>:<line>: note: [type-only-import] <message>`. A run that has findings, or
  prints no file-level `warning:` line, closes with the same summary line as `pcf`; a `warning:` line alone
  leaves the run without one.

  Guarantees:
    - The process exit code reflects only whether the scan itself completed; it is never
      driven by the number of findings, waivers, or warnings reported.
  """

  # Contract:
  # The process exit code reflects only whether the scan itself completed; it is never driven
  # by the number of findings, waivers, or warnings reported. A clean scan and a scan that
  # prints suggestions or warnings both leave the process to exit successfully.

  # load configuration from pyproject.toml
  config = load_config()

  # setup CLI parser
  parser = argparse.ArgumentParser(description = "Detect type-only imports in Python files")
  parser.add_argument('path', nargs = '?', default = '.',
                      help = 'root directory to scan')
  parser.add_argument('--exclude', action = 'append', metavar = 'SUBSTRING',
                      help = 'exclude files or directories containing this substring')
  parser.add_argument('-v', '--verbose', action = 'store_true',
                      help = 'report the waived-finding count and invalid waiver markers')
  args = parser.parse_args()

  # get a path from CLI or use the current directory
  base_path = os.path.abspath(args.path)

  # Domain(pytool.scan-exclusions):
  # # Scan exclusion precedence
  # A baseline set of paths is always excluded from analysis and cannot be re-included by
  # configuration. Configured exclusions extend that baseline, and command-line exclusions extend
  # the configured set further; neither ever replaces what came before it. When a specific path is
  # explicitly targeted for analysis, every configured exclusion that would hide the targeted
  # location is dropped first: an exclusion counts as hiding it when its text appears anywhere in
  # the target's full location, whether as a single directory name, a name with a trailing
  # separator, a multi-segment fragment, or a directory above the working directory. An explicitly
  # requested location is therefore never silently skipped by a broader configured rule.
  # A configured exclusion that starts with a slash is the one form that is not matched anywhere in
  # a location. It names a path from the project root, the directory of the project file, and covers
  # only locations that begin with that path, so a directory of the same name elsewhere stays
  # checked. The spec catalog in the project root is left out of the checks in this form. Such an
  # entry hides a targeted location when the location begins with its path.

  # get excludes from config, CLI args can extend the list
  scan_excludes = list(config.get('exclude', []))

  # an entry that starts with a slash covers that path of the project only, not every path containing its text
  project_root = python_locator.find_nearest_dir(Path.cwd(), 'pyproject.toml')
  if project_root is not None:
    scan_excludes = py_sources.anchor_excludes(scan_excludes, str(project_root), base_path)

  # when a specific path is targeted, drop config exclusions that match the target
  # so that explicitly requested directories (e.g. tests/) are not silently skipped
  if os.path.relpath(base_path, start = os.getcwd()) != '.':
    target_path = base_path.rstrip(os.sep) + os.sep
    scan_excludes = [ exclude for exclude in scan_excludes
                      if exclude not in target_path ]

  # CLI exclusions extend the config list, they never replace it
  if args.exclude:
    scan_excludes.extend(args.exclude)

  # run analysis over a directory
  results, warnings, files_processed, total_waived, invalid_map = walk_dir(
      base_path, scan_excludes
  )

  # print all suggestions in file:line format
  for filepath, suggestions in results.items():
    relpath = os.path.relpath(filepath, start = os.getcwd())
    for lineno, mod, name in suggestions:
      print(pcf.FINDING_LINE.format(
        path = relpath, line = lineno, check = TYPE_ONLY_CHECK,
        message = TYPE_ONLY_NOTE.format(name = name, mod = mod),
      ))

  # print all file-level warnings
  for warning in warnings:
    print(warning)

  # in verbose mode, flag empty-reason waiver markers and report the waived count
  if args.verbose:
    for filepath, findings in invalid_map.items():
      relpath = os.path.relpath(filepath, start = os.getcwd())
      for lineno, mod, name in findings:
        print(pcf.FINDING_LINE.format(
          path = relpath, line = lineno, check = TYPE_ONLY_CHECK,
          message = INVALID_WAIVER_NOTE.format(name = name, mod = mod),
        ))
    print(f'waived: {total_waived}')

  # the summary counts each type-only finding once; a file-level warning alone leaves the run without one
  if results or not warnings:
    print(pcf.format_summary(sum(len(found) for found in results.values()), len(results), files_processed))


# entry point when executed as a script rather than imported as a module
if __name__ == '__main__':
  main()
