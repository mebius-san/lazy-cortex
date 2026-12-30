"""
Judge whether a plugin release needs setup run again, and keep the plugin's record of such releases.

A release needs setup when something setup lays out or reads differs from the plugin's previous release. The answer
rests on a map of each plugin's setup inputs, on the file layout all plugins share, and on the working tree compared
with a git revision.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
from enum import StrEnum
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import SetupFile, SetupReleaseKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from frontmatter_parser import parse_frontmatter  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from migration_steps import version_key  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from runtime_state import atomic_write_text  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# Text encoding of every file and pipe read here.
_ENCODING = "utf-8"
# How bytes of a git message that are not UTF-8 are shown.
_UNDECODABLE = "replace"
# Program name of the verb's argument parser.
_PROG = "lazycortex-core setup-release"
# Characters that make an entry a glob rather than a path.
_GLOB_MARKS = "*?["
# The `reads` value of a file whose every definition counts.
_WHOLE = "*"
# The name the statements outside any definition are compared under.
_LOOSE = "<module>"
# Suffix of the files compared definition by definition.
_PY_SUFFIX = ".py"
# Prefix of a dunder member, which Python calls without naming it.
_DUNDER = "__"
# The module attribute a script entry block tests.
_SCRIPT_NAME = "__name__"
# How many parts the path of a skill's text has.
_SKILL_FILE_PARTS = 3
# The sentence release notes carry for a version that needs setup.
_NOTE = "After updating, run `/lazy-core.setup` in every project that uses this plugin."

# The manifest under a plugin root and its version field.
_MANIFEST = ".claude-plugin/plugin.json"
_MANIFEST_VERSION = "version"
# The skill that runs the install chain.
_SETUP_SKILL = "lazy-core.setup"
# How a plugin's install skill is named.
_INSTALL_SUFFIX = ".install"
# The frontmatter key by which a skill joins the install chain, and its accepted values.
_PHASE_KEY = "lazy_setup_phase"
_PHASES = ("pre-install", "per-plugin", "post-install")
# How an install skill words the call of another skill of its own plugin.
_CHAINED_RE = re.compile(r"Invoke `/([\w.-]+)`")
# The file that holds a skill's text.
_SKILL_FILE = "SKILL.md"

# Layout paths every change of which reaches a project only through setup.
_LAID_OUT = ("rules/*", "templates/*", "migrations/*", "hooks/hooks.json")
# Layout paths setup never reads.
_NEVER_READ = (_MANIFEST, ".claude-plugin/overview.md", ".claude-plugin/routines.json", SetupFile.RELEASES,
               "README.md", "CHANGELOG.public.md", "help/*", "commands/*")
# The agents of a plugin, and the frontmatter key by which the core install registers one as an expert.
_AGENTS = "agents/*.md"
_EXPERT_KEY = "expert_protocol"
# Layout paths setup only lists, so an edit inside one changes nothing for it.
_LISTED = (_AGENTS, "hooks/*", "references/*.md", f"skills/*/{_SKILL_FILE}")
# The rest of a skill's directory, read only when the skill runs.
_SKILL_DIR = "skills/*"
# A plugin's CLI entry, whose tables route a verb to the code that runs it.
_CLI = "bin/lazycortex-*"
# The function of a CLI entry that picks what a verb runs, and the parser call that binds a verb to its function.
_CLI_MAIN = "main"
_BINDING_CALL = "set_defaults"
# The directory of a plugin's references, whose files a skill text names by path.
_REFERENCES = "references/*"



# ----------------------------------------------------------------------------------------
class _Why(StrEnum):
  """
  Reason a changed path makes a release need setup.

  Each value is the text reported beside the path. A value with a `{}` placeholder is formatted before it is
  reported.

  Attributes:
    LAID_OUT: Setup lays the file out or reads it.
    CHAIN: The file belongs to a skill of the install chain.
    LISTED: The file appeared or disappeared where setup reads the names; a rename shows as both.
    USED: A definition setup uses changed, came or went; the placeholder takes the definitions' names.
    ROUTED: The CLI entry leads a verb to other code than before.
    UNPARSED: A listed Python file does not parse, so what setup uses of it is unknown.
    UNKNOWN: Nothing says whether setup reads the file.
  """

  # The path is laid out by setup or read by it.
  LAID_OUT = "setup lays this file out or reads it"
  # The path belongs to a skill of the install chain.
  CHAIN = "part of an install-chain skill"
  # The path appeared, disappeared, or was renamed where setup reads the list of names.
  LISTED = "added, removed or renamed"
  # A changed definition is one setup runs or uses.
  USED = "setup uses the changed {}"
  # The CLI entry leads a verb elsewhere.
  ROUTED = "routes a verb setup may call to other code"
  # A listed Python file could not be parsed.
  UNPARSED = "does not parse, so its use by setup is unknown"
  # Nothing says whether setup reads the path.
  UNKNOWN = "not covered by the setup inputs list"



# ----------------------------------------------------------------------------------------
class _Git:
  """
  Leading arguments of the git commands that read a plugin's files.

  Attributes:
    LIST_TREE: Lists the files of the working tree, untracked files that git does not ignore included.
    LIST_REVISION: Lists the files of a revision.
    RESOLVE: Resolves a revision name to an object id.
    READ: Prints the contents of the objects named on stdin, in order.
  """

  # Every file of the working tree, the untracked ones git does not ignore included.
  LIST_TREE = ( "ls-files", "-z", "--cached", "--others", "--exclude-standard" )
  # Every file of a revision.
  LIST_REVISION = ( "ls-tree", "-r", "-z", "--name-only" )
  # The commit a revision names.
  RESOLVE = ( "rev-parse", "--verify", "--quiet" )
  # The contents asked for on stdin, one after another.
  READ = ( "cat-file", "--batch" )



# ----------------------------------------------------------------------------------------
class _InputsKey(StrEnum):
  """
  Keys of one plugin's entry in the map of setup inputs.

  Attributes:
    READS: The path globs setup reads, each mapped to the definitions that count.
    SKIPS: The path globs setup never reads.
  """

  # Path globs setup reads, each with the definitions that count.
  READS = "reads"
  # Path globs setup never reads.
  SKIPS = "skips"



# ----------------------------------------------------------------------------------------
class _Module:
  """
  Definitions and imports of one Python source, as needed to tell which of them setup uses.

  Attributes:
    roots: The names of the definitions setup enters the module through, or `*` for every definition.
    nodes: Syntax nodes of each definition by name, a class member under `Class.member`; the statements outside any
      definition are under `<module>`.
    origins: Each imported name mapped to the full dotted name it was imported by.
    imports: Each imported name mapped to a pair of the source module's bare name and the name it has there; the
      second item is `None` when the name stands for the module itself.
  """

  def __init__(self, source: str, roots: str | list[str]):
    """
    Read the definitions and imports of a Python source, leaving docstrings out of the comparison.

    Args:
      source: Text of the Python file.
      roots: Names of the definitions setup enters the module through, or `*` for every definition.

    Raises:
      SyntaxError: When the source does not parse.
      ValueError: When the source holds content the parser rejects.
    """

    # the definitions setup enters the module through, or every one of them
    self.roots = roots

    # each definition's nodes under its own name, a class member's under `Class.member`
    self.nodes: dict[str, list[ast.AST]] = { _LOOSE: [] }
    # each imported name, as the module it comes from and the name it has there; None stands for the module itself
    self.imports: dict[str, tuple[str, str | None]] = {}
    # the same names with the full dotted name of what they stand for, which tells a changed import apart
    self.origins: dict[str, str] = {}

    # the parsed source without its docstrings, sorted into definitions
    tree = ast.parse(source)
    for node in ast.walk(tree):
      self._strip_docstring(node)
      self._add_import(node)
    for node in tree.body:
      self._add_statement(node)


  @staticmethod
  def _strip_docstring(node: ast.AST) -> None:
    """
    Remove the docstring of a module, class or function node in place.

    Args:
      node: Any syntax node; a node that cannot carry a docstring is left as it is.
    """

    # guard: only a module, a class and a function carry a docstring
    if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
      return
    if ast.get_docstring(node, clean = False) is not None:
      node.body = node.body[1:]


  def _add_import(self, node: ast.AST) -> None:
    """
    Record the names an import node binds.

    Args:
      node: Any syntax node; a node that is no import is ignored.
    """

    # siblings are imported by bare name, so the last segment of a dotted one names the file
    if isinstance(node, ast.Import):
      for alias in node.names:
        stem = alias.name.rsplit(".", 1)[-1]
        self.imports[alias.asname or stem] = ( stem, None )
        self.origins[alias.asname or alias.name.split(".", 1)[0]] = alias.name
    elif isinstance(node, ast.ImportFrom):
      stem = (node.module or "").rsplit(".", 1)[-1]
      for alias in node.names:
        self.imports[alias.asname or alias.name] = ( stem, alias.name )
        self.origins[alias.asname or alias.name] = f"{node.module}.{alias.name}"


  def _add_statement(self, node: ast.stmt) -> None:
    """
    Record the definitions a top-level statement contributes.

    Imports and the script entry block contribute nothing.

    Args:
      node: Statement of the module body.
    """

    # imports define nothing of their own: each definition is compared together with the imports it mentions
    if isinstance(node, (ast.Import, ast.ImportFrom)):
      return
    # guard: the script entry never runs on import; what a direct run starts is an entry point named in the inputs
    if isinstance(node, ast.If) and any(getattr(item, "id", None) == _SCRIPT_NAME for item in ast.walk(node.test)):
      return
    if not isinstance(node, ast.ClassDef):
      self._add_named(node, prefix = "", rest = _LOOSE)
      return

    # the class head stands for the class itself; its members are definitions of their own
    self.nodes.setdefault(node.name, []).extend([ *node.bases, *node.keywords, *node.decorator_list ])
    for member in node.body:
      self._add_named(member, prefix = f"{node.name}.", rest = node.name)


  def _add_named(self, node: ast.stmt, *, prefix: str, rest: str) -> None:
    """
    Record a statement under every name it defines.

    Args:
      node: Statement of a module body or a class body.
      prefix: Text put before each defined name; the class name and a dot for a class member, else empty.
      rest: Definition that takes a statement which defines no name.
    """

    # a function and a plain assignment are definitions; any other statement belongs to what encloses it
    names: list[str] = []
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
      names = [ node.name ]
    elif isinstance(node, (ast.Assign, ast.AnnAssign)):
      targets = node.targets if isinstance(node, ast.Assign) else [ node.target ]
      names = [ item.id for target in targets for item in ast.walk(target) if isinstance(item, ast.Name) ]

    # one assignment may define several names
    for name in names:
      self.nodes.setdefault(prefix + name, []).append(node)
    if not names:
      self.nodes.setdefault(rest, []).append(node)


  def digest(self, name: str) -> str:
    """
    Render a definition as text that is equal for equal syntax.

    Args:
      name: Name of a definition of this module.

    Returns:
      The dumped syntax nodes of the definition, one per line, then the origin of every imported name it mentions.

    Raises:
      KeyError: When the module has no definition of that name.
    """
    mentioned = { item.id for node in self.nodes[name] for item in ast.walk(node) if isinstance(item, ast.Name) }
    origins = [ f"{alias} = {self.origins[alias]}" for alias in sorted(mentioned & self.origins.keys()) ]
    return "\n".join([ *(ast.dump(node) for node in self.nodes[name]), *origins ])



# ----------------------------------------------------------------------------------------
class _Closure:
  """
  Definitions that setup uses across a set of modules, starting from their entry points.

  Attributes:
    used: Names of the used definitions of each module, by the module's bare name.
  """

  def __init__(self, modules: dict[str, _Module]):
    """
    Find every definition that the entry points of the modules lead to.

    Args:
      modules: Modules taking part, each under the bare name others import it by.
    """

    # the listed modules, each under the bare name others import it by
    self._modules = modules

    # the used definitions of each module, and the classes some used code takes as a whole
    self.used: dict[str, set[str]] = { stem: set() for stem in modules }
    self._whole: set[tuple[str, str]] = set()

    # every attribute name used code reads off an object, whose class is not known here
    self._attributes: set[str] = set()

    # definitions join until a whole pass adds none: a new one may read an attribute that brings in a member
    while sum(self._pass_over(stem) for stem in modules):
      pass


  def _pass_over(self, stem: str) -> bool:
    """
    Take into use the definitions of one module that the current uses now reach.

    Args:
      stem: Bare name of the module.

    Returns:
      True when at least one definition was added.
    """

    # each definition joins once, and what it mentions joins with it
    grown = False
    for name in self._modules[stem].nodes:
      if name not in self.used[stem] and self._is_used(stem, name):
        self._add_definition(stem, name)
        grown = True
    return grown


  def _is_used(self, stem: str, name: str) -> bool:
    """
    Tell whether a definition counts as used, given what is in use so far.

    Args:
      stem: Bare name of the module.
      name: Name of a definition of that module.

    Returns:
      True when setup uses the definition.
    """

    # an entry point is used by definition; what a mention brings in joins when the mention is met
    roots = self._modules[stem].roots
    if roots == _WHOLE or name in roots:
      return True

    # the statements outside any definition run as soon as anything of the module is used
    if name == _LOOSE:
      return bool(self.used[stem] or roots)

    # a member needs its class in use, and then its own name, a dunder's implicit call, or the class taken whole
    owner, _, member = name.partition(".")
    entered = any(root.startswith(f"{owner}.") for root in roots)
    if not member:
      return entered

    # a class entered through named members builds whatever its other entry points need, so its dunders stay out
    return owner in self.used[stem] and (owner in roots or (member.startswith(_DUNDER) and not entered)
                                         or member in self._attributes or (stem, owner) in self._whole)


  def _add_definition(self, stem: str, name: str) -> None:
    """
    Take a definition into use, together with what it mentions.

    Args:
      stem: Bare name of the module.
      name: Name of the definition; a name already in use or not defined in the module is ignored.
    """

    # guard: the definition is in already, or the name is not defined there
    if name in self.used[stem] or name not in self._modules[stem].nodes:
      return
    self.used[stem].add(name)
    for node in self._modules[stem].nodes[name]:
      self._add_mentions(stem, node)


  def _add_mentions(self, stem: str, node: ast.AST) -> None:
    """
    Take into use whatever a syntax node refers to, annotations excluded.

    Args:
      stem: Bare name of the module the node belongs to.
      node: Syntax node of a used definition.
    """

    # a bare name takes what it stands for as a whole; an attribute of a name takes one part of it
    if isinstance(node, ast.Name):
      self._add_name(stem, node.id, whole = True)
    elif isinstance(node, ast.Attribute):
      owner = node.value.id if isinstance(node.value, ast.Name) else None
      # an attribute of an imported module names that module's own definition, never a class member
      source = self._modules[stem].imports.get(owner or "", ( stem, _LOOSE ))[1]
      if source is not None and not node.attr.startswith(_DUNDER):
        self._attributes.add(node.attr)
      if owner is not None:
        self._add_name(stem, owner, whole = False, part = node.attr)
        return

    # an annotation runs nothing, so what it names is not used by it
    skipped = [ getattr(node, field, None) for field in ("annotation", "returns") ]
    for child in ast.iter_child_nodes(node):
      if child not in skipped:
        self._add_mentions(stem, child)


  def _add_name(self, stem: str, name: str, *, whole: bool, part: str | None = None) -> None:
    """
    Take into use what a name stands for in a module.

    A name that leads outside the modules taking part is ignored.

    Args:
      stem: Bare name of the module the name appears in.
      name: Name as written there.
      whole: Whether the thing named is taken as a whole, which brings every member of a class into use.
      part: Attribute read off the name, or `None` when there is none.
    """

    # an imported name stands for a definition of another module, or for that module itself
    origin, source = self._modules[stem].imports.get(name, ( stem, name ))
    if source is not None and source not in self._find_nodes(origin) and source in self._modules:
      origin, source = source, None

    # guard: the name comes from outside the listed modules
    if origin not in self._modules:
      return

    # a module's attribute is one definition of it; a module handed around may be asked for any
    if source is None:
      wanted = [ part ] if part is not None else [ item for item in self._modules[origin].nodes if "." not in item ]
      for item in wanted:
        module = self._modules[origin]
        # an attribute bound inside a top-level block belongs to the statements outside any definition
        self._add_name(origin, item if item in module.nodes or item in module.imports else _LOOSE, whole = True)
      return
    if whole:
      self._whole.add(( origin, source ))
    if source in self._modules[origin].nodes:
      self._add_definition(origin, source)
    elif origin != stem and source in self._modules[origin].imports:
      self._add_name(origin, source, whole = whole, part = part)
    elif origin != stem:
      # a name bound inside a top-level block belongs to the statements outside any definition
      self._add_definition(origin, _LOOSE)


  def _find_nodes(self, stem: str) -> dict[str, list[ast.AST]]:
    """
    Look up the definitions of a module.

    Args:
      stem: Bare name of the module.

    Returns:
      The module's definitions, empty for a module that takes no part.
    """
    return self._modules[stem].nodes if stem in self._modules else {}



# ----------------------------------------------------------------------------------------
class _Side:
  """
  One side of a release comparison: a plugin's files as of a git revision or as in the working tree.

  Attributes:
    root: Root directory of the plugin.
    revision: Git revision the files are read at, or `None` for the working tree.
    files: Paths of the plugin's files, relative to the root.
    chain: Text of each skill of the install chain, by the skill's directory name.
  """

  def __init__(self, root: Path, *, revision: str | None):
    """
    Load the plugin's files and install-chain skills from one side of the comparison.

    Args:
      root: Root directory of the plugin, inside a git checkout.
      revision: Git revision to read at, or `None` for the working tree.

    Raises:
      ValueError: When git refuses a request, or a listed name or a skill text is not UTF-8.
      OSError: When git cannot be started or a working-tree file cannot be read.
    """

    # the plugin root and the revision it is read at; None reads the working tree
    self.root = root
    self.revision = revision

    # every file of the plugin on this side
    if revision is None:
      listed = _run_git(root, *_Git.LIST_TREE)
      self.files = { rel for rel in listed.decode(_ENCODING).split("\0") if rel and (root / rel).is_file() }
    else:
      listed = _run_git(root, *_Git.LIST_REVISION, revision, "./")
      self.files = { rel for rel in listed.decode(_ENCODING).split("\0") if rel }

    # every file's content; one git process answers for a whole revision
    if revision is None:
      self._contents = { rel: (root / rel).read_bytes() for rel in self.files }
    else:
      self._contents = _read_revision(root, revision, sorted(self.files))

    # the install-chain skills and the text of each
    self.chain = self._load_chain()


  def read(self, rel: str) -> bytes | None:
    """
    Return the content of a file on this side.

    Args:
      rel: Path relative to the plugin root.

    Returns:
      The file's bytes, or `None` when this side has no such file.
    """
    return self._contents.get(rel)


  def read_text(self, rel: str) -> str:
    """
    Return the text of a file on this side.

    Args:
      rel: Path relative to the plugin root.

    Returns:
      The decoded content, empty when this side has no such file.

    Raises:
      UnicodeDecodeError: When the file is not UTF-8.
    """
    return (self.read(rel) or b"").decode(_ENCODING)


  def _load_chain(self) -> dict[str, str]:
    """
    Collect the skills of the install chain, those the chain's skills invoke in turn included.

    Returns:
      Text of each chain skill, by the skill's directory name.

    Raises:
      UnicodeDecodeError: When a skill file is not UTF-8.
    """

    # the text of every skill of the plugin
    texts = {}
    for rel in self.files:
      parts = PurePosixPath(rel).parts
      if len(parts) == _SKILL_FILE_PARTS and fnmatchcase(rel, f"{_SKILL_DIR}/{_SKILL_FILE}"):
        texts[parts[1]] = self.read_text(rel)

    # the skills setup starts by itself, then whatever those run in their turn
    pending = [ name for name, text in texts.items()
                if name == _SETUP_SKILL or name.endswith(_INSTALL_SUFFIX)
                or parse_frontmatter(text).get(_PHASE_KEY) in _PHASES ]
    chain: dict[str, str] = {}
    while pending:
      name = pending.pop()
      if name in texts and name not in chain:
        chain[name] = texts[name]
        pending += _CHAINED_RE.findall(texts[name])
    return chain


  def find_used(self, reads: dict[str, str | list[str]]) -> dict[str, dict[str, str]]:
    """
    Report what setup uses of the listed Python files on this side.

    Args:
      reads: Path globs setup reads, each mapped to its entry definitions or `*`.

    Returns:
      For each listed Python file that parses, by relative path, the used definitions mapped to their comparable
      text.

    Raises:
      UnicodeDecodeError: When a listed file with no suffix, or a listed Python file, is not UTF-8.
      ValueError: When two listed Python files share the bare name others import them by.
    """

    # the listed Python files that parse, each under the bare name others import it by
    modules: dict[str, _Module] = {}
    paths: dict[str, str] = {}
    for rel in sorted(self.files):
      roots = _find_listed(rel, reads)
      # guard: only listed Python takes part
      if roots is None or not _is_python(rel, self.read_text(rel)):
        continue
      stem = PurePosixPath(rel).stem
      # guard: an import of the shared name could mean either file
      if stem in modules:
        raise ValueError(f"{paths[stem]} and {rel} are imported by one name, so their use cannot be told apart")
      # guard: a file that does not parse is judged as a whole by the caller
      try:
        modules[stem] = _Module(self.read_text(rel), roots)
      except (SyntaxError, ValueError):
        continue
      paths[stem] = rel

    # the used definitions of each file, each with what it says
    used = _Closure(modules).used
    return { paths[stem]: { name: modules[stem].digest(name) for name in names } for stem, names in used.items() }



# ----------------------------------------------------------------------------------------
class SetupComparison:
  """
  Comparison of a plugin's working tree with an earlier revision, as far as setup is concerned.
  """

  def __init__(self, root: Path, since: str, inputs: dict[str, dict]):
    """
    Load both sides of a plugin and check its setup inputs against them.

    Args:
      root: Root directory of the plugin; its directory name selects the plugin's entry of the inputs.
      since: Git revision to compare the working tree with.
      inputs: Setup inputs by plugin name; each entry may hold `reads` and `skips`. A plugin with no entry has none.

    Raises:
      ValueError: When git refuses a request, a text that has to be read is not UTF-8, the inputs name a path or a
        definition found on neither side, or two listed Python files share one bare name.
      OSError: When git cannot be started or a working-tree file cannot be read.
    """

    # the setup inputs named for this plugin; a plugin the list does not know has none
    entry = inputs.get(root.name) or {}
    self._reads: dict[str, str | list[str]] = entry.get(_InputsKey.READS) or {}
    self._skips: list[str] = entry.get(_InputsKey.SKIPS) or []

    # the plugin before and now, and the note file named after it, which setup never reads
    self._old = _Side(root, revision = since)
    self._new = _Side(root, revision = None)
    self._never = (*_NEVER_READ, f"{root.name}.md")

    # guard: an entry that names nothing would silently stop covering what setup runs
    if gone := self._find_gone_entries():
      raise ValueError(f"setup inputs of {root.name} name what is not there: {', '.join(gone)}")

    # the definitions setup uses on each side
    self._used_old = self._old.find_used(self._reads)
    self._used_new = self._new.find_used(self._reads)


  def find_reasons(self) -> list[dict[SetupReleaseKey, str]]:
    """
    Report the changed paths that make the release need setup.

    Returns:
      One entry per such path, in path order, holding the path and why it counts; empty when setup is not needed.

    Raises:
      UnicodeDecodeError: When a file that has to be read as text is not UTF-8.
    """

    # a definition may change its use without its own file changing, so listed files are judged by definitions alone
    reasons = []
    for rel in sorted(self._old.files | self._new.files):
      why = self._judge(rel)
      if why is not None:
        reasons.append({ SetupReleaseKey.PATH: rel, SetupReleaseKey.WHY: why })
    return reasons


  def read_old_version(self) -> str | None:
    """
    Return the plugin version recorded at the earlier revision.

    Returns:
      The manifest's version, or `None` when there was no manifest or it named no version.

    Raises:
      ValueError: When the old manifest is not a UTF-8 JSON object, or its version is not a dotted version.
    """

    # guard: the plugin had no manifest then
    if _MANIFEST not in self._old.files:
      return None
    manifest = json.loads(self._old.read_text(_MANIFEST))
    # guard: a manifest of another shape names no version to start the record from
    if not isinstance(manifest, dict):
      raise ValueError(f"{_MANIFEST}: not a JSON object at the earlier revision")
    version = manifest.get(_MANIFEST_VERSION)
    # guard: a version that cannot be compared would break the record on its next reading
    if version is not None:
      if not isinstance(version, str):
        raise ValueError(f"{_MANIFEST}: the version at the earlier revision is not a string")
      version_key(version)
    return version


  def _find_gone_entries(self) -> list[str]:
    """
    Report the inputs entries that point at nothing on either side.

    Returns:
      Each path or glob that matches no file, and each missing definition as `path: name`; empty when all are
      found.

    Raises:
      UnicodeDecodeError: When a file named by the inputs is not UTF-8.
    """

    # an entry may name what this release adds or removes, so either side is enough
    gone = []
    for rel, roots in self._reads.items():
      # a glob is looked up as a whole; an inputs map with definitions under one is refused on reading
      if any(mark in rel for mark in _GLOB_MARKS):
        gone += [ rel ] if not any(fnmatchcase(path, rel) for path in self._old.files | self._new.files) else []
        continue
      texts = [ side.read_text(rel) for side in (self._old, self._new) if rel in side.files ]
      if not texts:
        gone.append(rel)
      # guard: only listed definitions are looked up, and a file that is gone altogether is reported once
      if roots == _WHOLE or not texts:
        continue
      try:
        defined = { name for text in texts for name in _Module(text, roots).nodes }
      except (SyntaxError, ValueError):
        # a file that does not parse makes the release need setup, so nothing is lost by not looking inside
        continue
      gone += [ f"{rel}: {name}" for name in roots if name not in defined ]
    return gone + [ glob for glob in self._skips
                    if not any(fnmatchcase(path, glob) for path in self._old.files | self._new.files) ]


  def _find_routes(self, side: _Side, rel: str) -> set[str]:
    """
    Report what in a file leads a verb to the code setup enters.

    Three things count: a row of a table, a parser binding of a verb to its function, and the `main` of a CLI entry.

    Args:
      side: The side to read the file on.
      rel: Path of a Python file relative to the plugin root.

    Returns:
      The routes as comparable text; the whole file for one that does not parse.

    Raises:
      UnicodeDecodeError: When the file is not UTF-8.
    """
    text = side.read_text(rel)
    try:
      tree = ast.parse(text)
    except (SyntaxError, ValueError):
      return { text }

    # the modules setup enters, and the entry points inside the file itself
    entered = { PurePosixPath(path).stem: roots for path, roots in self._reads.items() if roots and path != rel }
    own = { name.rsplit(".", 1)[-1] for name in self._reads.get(rel, []) }

    # a row names a function of this file, or a module with or without the function spelled as text
    rows = set()
    for table in (node for node in ast.walk(tree) if isinstance(node, ast.Dict)):
      for key, value in zip(table.keys, table.values, strict = True):
        items = list(ast.walk(value))
        words = { item.value for item in items if isinstance(item, ast.Constant) and isinstance(item.value, str) }
        names = { getattr(item, "id", None) or getattr(item, "attr", None) for item in items }
        led = any(stem in words and (roots == _WHOLE or words == { stem } or words & set(roots))
                  for stem, roots in entered.items())
        if key is not None and (led or names & own):
          rows.add(f"{ast.dump(key)}: {ast.dump(value)}")

    # a parser may bind the function to its verb instead of a table
    for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call)):
      bound = { getattr(item.value, "id", None) for item in call.keywords }
      if getattr(call.func, "attr", None) == _BINDING_CALL and bound & own:
        rows.add(ast.dump(call))

    # every verb of a CLI entry passes through its main function
    if fnmatchcase(rel, _CLI):
      module = _Module(text, [])
      rows |= { module.digest(name) for name in module.nodes if name.rsplit(".", 1)[-1] == _CLI_MAIN }
    return rows


  def _judge(self, rel: str) -> str | None:
    """
    Judge whether the change of one path makes setup necessary.

    Args:
      rel: Path relative to the plugin root, present on at least one side.

    Returns:
      The reason it counts, or `None` when the path is unchanged or does not concern setup.

    Raises:
      UnicodeDecodeError: When a file that has to be read as text is not UTF-8.
    """
    old, new = self._old.read(rel), self._new.read(rel)

    # Domain(install.reconciliation):
    # # A release needs setup when something setup lays out or reads has changed
    # The size of a version step does not decide whether a project has to run setup again. Each release is compared
    # with the previous release of the same plugin, and its version is marked when at least one changed file counts.
    #
    # A plugin's command line entry counts when a verb that leads to code setup enters is routed differently. For
    # everything else the list of setup inputs declared for the plugin speaks first. A file it says setup never
    # reads does not count. A Python file it names counts when a definition that an install entry point uses has
    # changed, appeared or disappeared. A change of comments or docstrings alone is no change. The list may also
    # declare every definition of a file as counting, and such a file counts when it is added or removed. A named
    # file that is not Python counts on any change. A Python file that does not parse counts too, because its use by
    # setup is unknown.
    #
    # A file the list does not name follows the layout that all plugins share. Rules, templates, migration steps and
    # hook registration count, as do the files of every skill in the install chain and every reference such a skill
    # names. The install chain is the setup skill, the install skills, the skills that declare themselves a phase of
    # setup, and whatever those invoke in turn. The manifest, the readme, the changelog, the help pages, the
    # commands, the notes about the plugin itself, its declaration of routine commands and its record of marked
    # versions never count. Agents, hook scripts, other references and the texts of other skills count only when
    # added, removed or renamed, because setup reads no more than their names. An agent that declares an expert
    # protocol also counts when its header changes, because setup registers an expert from it. The remaining files
    # of those other skills never count. Any other shipped file counts: a file nothing is known about is never
    # assumed to be irrelevant to setup.
    #
    # The list of inputs must name things that exist. A file or definition found on neither side of the comparison
    # stops the judgement, so that a rename cannot silently drop something setup runs.

    # guard: nothing changed in the file
    if old == new:
      return None

    # which code a verb runs is decided by the CLI entry and by a listed file that binds its own verbs, whatever the
    # list says about the rest of them
    routing = fnmatchcase(rel, _CLI) or isinstance(self._reads.get(rel), list) and rel.endswith(_PY_SUFFIX)
    if routing and self._find_routes(self._old, rel) != self._find_routes(self._new, rel):
      return _Why.ROUTED

    # the plugin's own list speaks first
    if any(fnmatchcase(rel, glob) for glob in self._skips):
      return None
    if (roots := _find_listed(rel, self._reads)) is not None:
      return self._judge_listed(rel, roots)

    # then the layout every plugin shares
    if any(fnmatchcase(rel, glob) for glob in self._never):
      return None
    if any(fnmatchcase(rel, glob) for glob in _LAID_OUT):
      return _Why.LAID_OUT
    if fnmatchcase(rel, _SKILL_DIR) and PurePosixPath(rel).parts[1] in { *self._old.chain, *self._new.chain }:
      return _Why.CHAIN

    # a reference counts as read when a chain skill names it
    texts = [ *self._old.chain.values(), *self._new.chain.values() ]
    if fnmatchcase(rel, _REFERENCES) and any(rel in text for text in texts):
      return _Why.LAID_OUT

    # the core install registers an expert from the frontmatter of an agent that carries the key
    if fnmatchcase(rel, _AGENTS):
      heads = [ parse_frontmatter(side.read_text(rel)) for side in (self._old, self._new) ]
      if heads[0] != heads[1] and any(_EXPERT_KEY in head for head in heads):
        return _Why.LAID_OUT

    # a file setup knows only by name matters when it appears or disappears
    if any(fnmatchcase(rel, glob) for glob in _LISTED):
      return _Why.LISTED if old is None or new is None else None
    return None if fnmatchcase(rel, _SKILL_DIR) else _Why.UNKNOWN


  def _judge_listed(self, rel: str, roots: str | list[str]) -> str | None:
    """
    Judge a changed path that the plugin's setup inputs list.

    Args:
      rel: Path relative to the plugin root.
      roots: Entry definitions listed for the path, or `*`.

    Returns:
      The reason it counts, or `None` when nothing setup uses of it changed.

    Raises:
      UnicodeDecodeError: When a file that has to be read as text is not UTF-8.
    """

    # a file that is not Python on both sides, or a whole one that came or went, is compared as it stands
    sides = [ side for side in (self._old, self._new) if rel in side.files ]
    if not any(_is_python(rel, side.read_text(rel)) for side in sides):
      return _Why.LAID_OUT
    if len(sides) == 1 and roots == _WHOLE:
      return _Why.LISTED

    # guard: a side that does not parse cannot be compared by definitions
    before, after = self._used_old.get(rel), self._used_new.get(rel)
    if any(rel in side.files and found is None for side, found in ((self._old, before), (self._new, after))):
      return _Why.UNPARSED

    # a used definition that changed, came, or went is what setup would do differently
    before, after = before or {}, after or {}
    changed = sorted(name for name in { *before, *after } if before.get(name) != after.get(name))
    return _Why.USED.format(", ".join(changed)) if changed else None



def cmd_setup_release(argv: list[str]) -> int:
  """
  Run the `setup-release` verb: judge a release and record its version when it needs setup.

  Guarantees:
    - A refusal prints one JSON line with the reason, exits 1 and leaves the release record untouched.
    - A rerun of a release with the same arguments over the same files leaves the record byte for byte as it was.
    - The `tracked_from` of an existing record never changes.
    - A version the record lists is never removed.
    - A changed file that neither the setup inputs nor the shared plugin layout says anything about makes the
      release need setup.

  Notes:
    - Takes `--plugin-dir`, `--version`, `--since` (the previous release's git revision), `--inputs` (the JSON map of
      setup inputs) and `--dry-run`.
    - Compares the plugin's working tree, untracked files that git does not ignore included, with `--since`.
    - Writes `.claude-plugin/setup-releases.json` under the plugin root, also when the release needs no setup. A new
      record takes `tracked_from` from the manifest at `--since`, or from `--version` when that names none. A release
      that needs setup adds its version to `versions`.
    - `--dry-run` writes nothing.
    - On success prints one JSON line: `needs_setup` (boolean), `reasons` (a list of `path` and `why` objects, `path`
      relative to the plugin root), `path` (the record file's absolute path, given on a dry run too) and `note` (the
      release-notes sentence, or null when setup is not needed).
    - Refuses with one JSON line `{"status": "error", "reason": ...}`. Causes include
      a version that cannot be compared, a revision git does not resolve, an unreadable inputs file or record, a
      record or an inputs map of the wrong shape, and inputs naming what is not there.

  Args:
    argv: Command-line arguments that follow the verb name.

  Returns:
    0 when the release was judged, whatever the verdict; 1 on a refusal.

  Raises:
    SystemExit: With code 2 on a usage error, or 0 after `--help`; no JSON is printed.
  """

  # Contract:
  # A refusal MUST print one `{"status": "error", "reason": ...}` line, exit 1 and leave the release record
  # untouched, NEVER partly updated; the publish skill quotes the reason and aborts, and its rerun starts from
  # that record.

  # Contract:
  # A rerun of a release with the same arguments over the same files MUST leave the record byte for byte as the
  # run before it left it, so a publish that stopped past this verb can run it again.

  # Contract:
  # The `tracked_from` of an existing record MUST NOT change; `setup-check` reads it to tell whether a project's
  # stamp is older than what the record covers.

  # Contract:
  # A version the record lists MUST NEVER be removed; a project stamped before it still has to learn that it needs
  # setup.

  # Contract:
  # A changed file that neither the setup inputs nor the shared plugin layout says anything about MUST make the
  # release need setup; a missed mark leaves every stamped project without that setup run.

  # the verb's command line
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = _PROG)
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--plugin-dir", required = True, help = "Plugin root being released")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--version", required = True, help = "Plugin version being released")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--since", required = True, help = "Git revision of the plugin's previous release")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--inputs", required = True, help = "JSON file naming what setup reads in each plugin")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--dry-run", action = "store_true", help = "Answer without writing the marker file")
  args = parser.parse_args(argv)
  root = Path(args.plugin_dir).resolve()
  path = root / SetupFile.RELEASES

  # everything is read and judged before the one write, so a refusal leaves the marker file as it was
  try:
    version_key(args.version)
    comparison = SetupComparison(root, _resolve_revision(root, args.since), _load_inputs(Path(args.inputs)))
    reasons = comparison.find_reasons()
    record = load_releases(root) or {
      SetupReleaseKey.TRACKED_FROM: comparison.read_old_version() or args.version, SetupReleaseKey.VERSIONS: [],
    }
    if reasons:
      versions = { *record[SetupReleaseKey.VERSIONS], args.version }
      record[SetupReleaseKey.VERSIONS] = sorted(versions, key = version_key)
    if not args.dry_run:
      atomic_write_text(path, json.dumps(record, indent = 2) + "\n")
  except (OSError, ValueError) as error:
    print(json.dumps({ SetupReleaseKey.STATUS: SetupReleaseKey.ERROR, SetupReleaseKey.REASON: str(error) }))
    return 1

  # the answer the publish reads: the verdict, what decided it, and the line for the release notes
  print(json.dumps({
    SetupReleaseKey.NEEDS_SETUP: bool(reasons), SetupReleaseKey.REASONS: reasons, SetupReleaseKey.PATH: str(path),
    SetupReleaseKey.NOTE: _NOTE if reasons else None,
  }))
  return 0


def load_releases(root: Path) -> dict | None:
  """
  Read a plugin's record of the releases that need setup.

  Guarantees:
    - `None` means only that the plugin has no record file; a record that is not valid raises instead.

  Args:
    root: Root directory of the plugin.

  Returns:
    The record, holding `tracked_from` and `versions`, or `None` when the plugin has no record file.

  Raises:
    ValueError: When the file is not UTF-8 JSON, has not the shape of a record, or names a version that cannot be
      compared.
    OSError: When the file cannot be read.
  """

  # Contract:
  # `None` MUST mean only that the plugin has no record file; a record that is not valid MUST raise `ValueError`,
  # NEVER read as `None` or as an empty record, because `setup-release` starts a new record on `None`.

  path = root / SetupFile.RELEASES

  # guard: the plugin was never released with this record
  if not path.is_file():
    return None

  # the record as stored
  record = json.loads(path.read_text(encoding = _ENCODING))
  versions = record.get(SetupReleaseKey.VERSIONS) if isinstance(record, dict) else None
  # guard: a record is an object with a starting version and a list of versions, every one of them comparable
  if not isinstance(versions, list) or not isinstance(record.get(SetupReleaseKey.TRACKED_FROM), str):
    raise ValueError(f"{path.name}: not a setup release record")
  for version in (record[SetupReleaseKey.TRACKED_FROM], *versions):
    version_key(version)
  return record


def _load_inputs(path: Path) -> dict[str, dict]:
  """
  Read the map of each plugin's setup inputs.

  Args:
    path: JSON file holding the map.

  Returns:
    The inputs by plugin name.

  Raises:
    ValueError: When the file is not UTF-8 JSON, is not an object whose every value is an object, or holds an entry
      whose `reads` is not an object of `*` or name lists, names definitions under a glob, or whose `skips` is not
      a list.
    OSError: When the file cannot be read.
  """
  inputs = json.loads(path.read_text(encoding = _ENCODING))

  # guard: a list of another shape would silently cover nothing
  if not isinstance(inputs, dict) or not all(isinstance(entry, dict) for entry in inputs.values()):
    raise ValueError(f"{path.name}: not a map of plugins to their setup inputs")
  for plugin, entry in inputs.items():
    reads, skips = entry.get(_InputsKey.READS, {}), entry.get(_InputsKey.SKIPS, [])
    # the lists of the entry, the skipped globs included
    named = [ roots for roots in reads.values() if roots != _WHOLE ] if isinstance(reads, dict) else [ None ]
    lists = [ skips, *named ]
    # guard: every list holds plain strings
    if not all(isinstance(items, list) and all(isinstance(item, str) for item in items) for items in lists):
      raise ValueError(f"{path.name}: the setup inputs of {plugin} have another shape")
    # guard: a definition under a glob names no file it could be looked up in
    if any(roots and roots != _WHOLE and any(mark in rel for mark in _GLOB_MARKS) for rel, roots in reads.items()):
      raise ValueError(f"{path.name}: the setup inputs of {plugin} name definitions under a glob")
  return inputs


def _find_listed(rel: str, reads: dict[str, str | list[str]]) -> str | list[str] | None:
  """
  Look up what the setup inputs list for a path.

  Args:
    rel: Path relative to the plugin root.
    reads: Path globs mapped to their entry definitions or `*`.

  Returns:
    The value of the exact entry, else of the first matching glob, or `None` when the path is not listed.
  """

  # an exact entry wins over a glob that also covers the path
  if rel in reads:
    return reads[rel]
  return next((roots for glob, roots in reads.items() if fnmatchcase(rel, glob)), None)


def _is_python(rel: str, text: str) -> bool:
  """
  Tell whether a file is Python source.

  Args:
    rel: Path relative to the plugin root.
    text: Content of the file.

  Returns:
    True for a `.py` file, or for a file without a suffix whose first line names `python`.
  """

  # a CLI entry carries no suffix, so its first line tells what it is
  # waiver: the interpreter name in a shebang line, not a domain key
  return rel.endswith(_PY_SUFFIX) or ("." not in PurePosixPath(rel).name and "python" in text.split("\n", 1)[0])


def _resolve_revision(root: Path, since: str) -> str:
  """
  Resolve a git revision name to the id of its commit.

  Args:
    root: Directory inside the checkout.
    since: Revision name.

  Returns:
    The commit id.

  Raises:
    ValueError: When the name resolves to no commit.
    OSError: When git cannot be started.
  """
  return _run_git(root, *_Git.RESOLVE, f"{since}^{{commit}}").decode(_ENCODING).strip()


def _read_revision(root: Path, revision: str, files: list[str]) -> dict[str, bytes]:
  """
  Read the contents of files as of a revision.

  Args:
    root: Directory the paths are relative to.
    revision: Git revision to read at.
    files: Paths that exist in that revision.

  Returns:
    Each file's bytes by path.

  Raises:
    ValueError: When git refuses the request or its answer cannot be read.
    OSError: When git cannot be started.
  """

  # each answer is a header line ending in the size, the content, and a newline
  asked = "".join(f"{revision}:./{rel}\n" for rel in files)
  answer = _run_git(root, *_Git.READ, asked = asked.encode(_ENCODING))
  contents = {}
  start = 0
  for rel in files:
    head = answer.index(b"\n", start)
    size = int(answer[start:head].rsplit(b" ", 1)[-1])
    contents[rel] = answer[head + 1:head + 1 + size]
    start = head + size + 2
  return contents


def _run_git(root: Path, *args: str, asked: bytes = b"") -> bytes:
  """
  Run a git command in a directory and return its output.

  Args:
    root: Directory git runs in.
    args: Git subcommand and its arguments.
    asked: Bytes fed to the command's stdin.

  Returns:
    The raw standard output.

  Raises:
    ValueError: When git exits with a non-zero code.
    OSError: When git cannot be started.
  """

  # paths come back relative to the plugin root, unquoted
  proc = subprocess.run([ "git", "-C", str(root), *args ], input = asked, capture_output = True, check = False)

  # guard: an unanswered question is a refusal, never an empty answer
  if proc.returncode != 0:
    detail = proc.stderr.decode(_ENCODING, _UNDECODABLE).strip()
    raise ValueError(f"git {' '.join(args)}: {detail or 'failed'}")
  return proc.stdout
