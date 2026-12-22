#!/usr/bin/env python3

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import shutil
import subprocess
import sys
import tomllib
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import NoReturn


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import html_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Accepted `allowed_languages` names mapped to the unicode script prefixes their letters carry in
# `unicodedata.name`: a language is admitted by its script, so every latin-written language shares one entry.
LANGUAGE_SCRIPTS = {
  "english": ( "LATIN", ),
  "latin": ( "LATIN", ),
  "russian": ( "CYRILLIC", ),
  "ukrainian": ( "CYRILLIC", ),
  "cyrillic": ( "CYRILLIC", ),
  "greek": ( "GREEK", ),
  "hebrew": ( "HEBREW", ),
  "arabic": ( "ARABIC", ),
  "chinese": ( "CJK", ),
  "japanese": ( "CJK", "HIRAGANA", "KATAKANA" ),
  "korean": ( "HANGUL", ),
}

# The first words of a unicode name that give the width of a form rather than its script, the separator of a name
# shared by two scripts, and the names that stand for a script under another name.
_WIDTH_FORMS = frozenset({ "HALFWIDTH", "FULLWIDTH" })
_SCRIPT_JOINER = "-"
_SCRIPT_ALIASES = { "IDEOGRAPHIC": "CJK" }

# The path a run checks when it is given none: the directory it works in.
_DEFAULT_PATH = "."

# Encoding of the settings file and of the plugin manifest.
_ENCODING = "utf-8"

# The settings file of a project, at the root of the project, and the tables the runner reads its settings from:
# the table of the language, and inside it the table of the tool.
PROJECT_FILE = "project.toml"
TABLE_LANGUAGE = "html"
TABLE_TOOL = "hcf"

# The settings table as an error names it.
_TABLE = f"{TABLE_LANGUAGE}.{TABLE_TOOL}"

# Keys of the table.
_KEY_EXCLUDE = "exclude"
_KEY_LANGUAGES = "allowed_languages"
_KEY_LINE_LENGTH = "max_line_length"
_KEY_SPEC_LINKS = "spec_link_paths"
SETTING_KEYS = ( _KEY_EXCLUDE, _KEY_LANGUAGES, _KEY_LINE_LENGTH, _KEY_SPEC_LINKS )

# Defaults of the table: no excluded path, English only, and the line limit of the canon.
_DEFAULT_LANGUAGES = ( "english", )
_DEFAULT_LINE_LENGTH = 117

# The plugin manifest, relative to the plugin root, and the keys that declare the languages it provides.
_MANIFEST_REL = Path(".claude-plugin") / "plugin.json"
_KEY_PROVIDES = "provides_languages"
_KEY_EXTENSIONS = "extensions"

# The language whose files are standalone style sheets.
_LANGUAGE_CSS = "css"

# Directories never looked into (dependencies, vendored code, virtual environments, Obsidian vault settings), and
# the file-name ending of a minified style sheet, never checked.
_DROPPED_DIRS = frozenset({ "node_modules", ".venv", "vendor", ".obsidian" })
_GIT_DIR = ".git"
_MINIFIED_SUFFIX = ".min.css"

# The program that lists the files of a checkout, and the listing of tracked and untracked files git does not ignore.
_GIT = "git"
_GIT_LIST = ( "ls-files", "-co", "--exclude-standard", "-z", "--", "." )

# Separator of the paths in the listing, and the codec error handler that keeps a file name that is not valid
# text as it is on disk.
_NUL = "\0"
_DECODE_AS_IS = "surrogateescape"

# The general category prefix of a letter.
_LETTER = "L"

# The opening of the tag a compatibility decomposition starts with (`<compat>`, `<super>`, …), and the base of the
# code points it lists.
_COMPAT_TAG_OPEN = "<"
_CODE_POINT_BASE = 16


# ----------------------------------------------------------------------------------------
class CheckSetupError(Exception):
  """
  Error for a run that cannot start.
  """


# ----------------------------------------------------------------------------------------
class _RunArgParser(argparse.ArgumentParser):
  """
  Parser of the command line of a phase that reports a wrong argument as a setup error.
  """

  def error(self, message: str) -> NoReturn:
    """
    Report a command line that cannot be parsed.

    Args:
      message: What is wrong with the command line.

    Raises:
      CheckSetupError: Always, carrying the message.
    """

    raise CheckSetupError(message)


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class CheckSettings:
  """
  Settings of the markup runner for one project.

  Attributes:
    exclude: Path globs, relative to the repository root, of files no phase reads.
    allowed_languages: Names of the languages whose letters are accepted in comments and names.
    max_line_length: Longest line the runner accepts.
    spec_link_paths: Spec directories whose `.md` files no comment may name; empty turns the check off.
  """

  # Path globs, relative to the repository root, of files no phase reads
  exclude: tuple[str, ...] = ()

  # Names of the languages whose letters are accepted in comments and names
  allowed_languages: tuple[str, ...] = _DEFAULT_LANGUAGES

  # Longest line the runner accepts
  max_line_length: int = _DEFAULT_LINE_LENGTH

  # Spec directories whose `.md` files no comment may name; empty turns the check off
  spec_link_paths: tuple[str, ...] = ()

  @classmethod
  def load(cls, start: Path) -> CheckSettings:
    """
    Load the settings of the project a place belongs to.

    Guarantees:
      - A missing settings file, a missing table and a missing key each mean the default of that key.
      - A settings file that is not valid TOML, a table that is present but not a table, or a key of the wrong
        shape, raises instead of falling back to a default, so a setting that cannot be read never silently widens
        or narrows what is checked.
      - A settings file that cannot be read, or cannot be parsed as TOML, raises `CheckSetupError` chained to the
        original read or parse error, so its `__cause__` is that error. Every other refusal (a table that is not a
        table, a key of the wrong shape or type, an unknown language name, a line limit that is not a positive
        integer) raises `CheckSetupError` with no cause.

    Notes:
      - Reads the nearest `project.toml` at or above the place, never above the root of its checkout.

    Args:
      start: Directory, or file, the settings are looked up from.

    Returns:
      The settings, with a default for every key the project does not set.

    Raises:
      CheckSetupError: If the settings file cannot be read as TOML, naming the file, a table is not a table, a key
        has the wrong shape, a language name is unknown, or the line limit is not a positive integer.
    """

    # Contract:
    # A missing settings file, a missing table and a missing key each mean the default of that key.
    # A settings file that is not valid TOML, a table that is present but not a table, or a key of the wrong
    # shape, raises instead of falling back to a default: a setting that cannot be read never silently widens
    # or narrows what is checked.

    # Contract:
    # A settings file that cannot be read, or cannot be parsed as TOML, raises `CheckSetupError` chained to the
    # original read or parse error, so its `__cause__` is that error. Every other refusal (a table that is not a
    # table, a key of the wrong shape or type, an unknown language name, a line limit that is not a positive
    # integer) raises `CheckSetupError` with no cause.

    # the nearest settings file at or above the place, within its checkout
    root = html_locator.find_nearest_dir(start, PROJECT_FILE)

    # guard: a project with no settings file runs on the defaults
    if root is None or not (path := root / PROJECT_FILE).is_file():
      return cls()

    # the settings file is one TOML document
    try:
      section: dict[str, object] = tomllib.loads(path.read_text(encoding = _ENCODING))
    except (OSError, ValueError) as error:
      raise CheckSetupError(f"cannot read {path}: {error}") from error

    # the table of the tool sits inside the table of the language; an absent table keeps every default
    for name, title in ( ( TABLE_LANGUAGE, TABLE_LANGUAGE ), ( TABLE_TOOL, _TABLE ) ):
      # guard: a file with no table for the runner runs on the defaults
      if name not in section:
        return cls()

      # guard: the table is a table
      if not isinstance(table := section[name], dict):
        raise CheckSetupError(f"`[{title}]` in {path} must be a table")
      section = table

    # each key is read in its own shape; an absent key keeps its default
    exclude = cls._read_names(section, _KEY_EXCLUDE, (), path)
    languages = tuple(name.strip().lower() for name in cls._read_names(section, _KEY_LANGUAGES,
                                                                        _DEFAULT_LANGUAGES, path))
    limit = section.get(_KEY_LINE_LENGTH, _DEFAULT_LINE_LENGTH)
    spec_links = cls._read_names(section, _KEY_SPEC_LINKS, (), path)

    # guard: every language is one the runner knows the script of
    if (unknown := [ name for name in languages if name not in LANGUAGE_SCRIPTS ]):
      raise CheckSetupError(f"`{_TABLE}.{_KEY_LANGUAGES}` in {path} names unknown languages: {', '.join(unknown)}")

    # guard: the line limit is a positive whole number
    if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
      raise CheckSetupError(f"`{_TABLE}.{_KEY_LINE_LENGTH}` in {path} must be a positive integer")
    return cls(exclude = exclude, allowed_languages = languages, max_line_length = limit,
               spec_link_paths = spec_links)

  @staticmethod
  def _read_names(section: dict[str, object], key: str, default: tuple[str, ...], path: Path) -> tuple[str, ...]:
    """
    Read a key of the settings table that holds a list of strings.

    Args:
      section: The settings table of the runner.
      key: Key to read.
      default: Value of an absent key.
      path: Path of the settings file, named in the error.

    Returns:
      The strings of the key, or the default when the key is absent.

    Raises:
      CheckSetupError: If the key holds anything but a list of strings.
    """

    # guard: an absent key keeps its default
    if key not in section:
      return default

    # guard: the key is a list of strings
    if not isinstance(names := section[key], list) or not all(isinstance(name, str) for name in names):
      raise CheckSetupError(f"`{_TABLE}.{key}` in {path} must be a list of strings")
    return tuple(names)

  def find_foreign_letter(self, text: str) -> tuple[str, str] | None:
    """
    Find the first letter of a text that no allowed language writes.

    Args:
      text: Text to scan.

    Returns:
      The letter with the name of its script, or None when no letter is written in a script outside every allowed
      language.
    """

    # Domain(htmltool.markup-discipline):
    # # Which letters a name or a comment may hold
    # The language of a comment or a name is judged letter by letter, by the writing system each letter
    # belongs to. Every allowed language admits the letters of its writing system, so all languages written
    # in one script are admitted together. Digits, punctuation and symbols belong to no language and are
    # always accepted, and so is a letter whose writing system cannot be told. The first letter outside
    # every allowed writing system is the one reported.

    # only letters carry a language; a letter belongs to an allowed language when one of its scripts is admitted
    scripts = { script for name in self.allowed_languages for script in LANGUAGE_SCRIPTS.get(name, ()) }
    for char in text:
      if not unicodedata.category(char).startswith(_LETTER):
        continue
      script, candidates = self._read_scripts(char)
      if candidates and scripts.isdisjoint(candidates):
        return char, script
    return None

  @staticmethod
  def _read_scripts(char: str) -> tuple[str, tuple[str, ...]]:
    """
    Read the scripts a letter is written in from its unicode name.

    Args:
      char: Letter to read.

    Returns:
      The script word of the letter's name, and every script it stands for; both empty for a letter with no name.
    """

    # Domain(htmltool.markup-discipline):
    # # The writing system of a letter
    # A letter belongs to the writing system its unicode name opens with. A halfwidth or fullwidth form
    # belongs to the system of the letter it is a narrower or wider shape of. A letter shared by two
    # systems, such as the mark that lengthens a sound in both kana, belongs to each of them. An
    # ideographic mark, such as the sign that repeats the ideograph before it, belongs to the ideographs.
    # A letter written as a compatibility form of another letter, such as the micro sign, a superscript
    # modifier letter or an ordinal indicator, belongs to the system of the letter it stands for.

    # a compatibility form is judged as the letter it stands for, when it stands for exactly one letter
    tag, *points = unicodedata.decomposition(char).split() or [ "" ]
    if tag.startswith(_COMPAT_TAG_OPEN) and len(points) == 1:
      plain = chr(int(points[0], _CODE_POINT_BASE))
      char = plain if unicodedata.category(plain).startswith(_LETTER) else char

    # the width of a form is no script, so the script is the word after it
    words = unicodedata.name(char, "").split()
    if words and words[0] in _WIDTH_FORMS:
      words = words[1:]

    # guard: a letter with no name has no script to judge
    if not words:
      return "", ()

    # a letter shared by two scripts names both, joined by a hyphen
    return words[0], tuple(_SCRIPT_ALIASES.get(part, part) for part in words[0].split(_SCRIPT_JOINER))


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class TargetFile:
  """
  File a phase of the runner checks.

  Attributes:
    path: Absolute path of the file.
    rel: Path the file is reported under: relative to the repository root, absolute for a file outside it, as the
      lister makes it; relative to the directory the run works in once a run has built it.
    is_css: Whether the file is a standalone style sheet rather than markup.
  """

  # Absolute path of the file
  path: Path

  # Path the file is reported under
  rel: str

  # Whether the file is a standalone style sheet rather than markup
  is_css: bool


# ----------------------------------------------------------------------------------------
class FileLister:
  """
  Lister of the files a run of the markup runner checks.

  Turns what a run is asked to check into the markup and style files it checks.
  """

  def __init__(self, repo: Path, *, exclude: tuple[str, ...] = ()) -> None:
    """
    Prepare to list the files of a repository.

    Notes:
      - Reads the plugin manifest from disk.

    Args:
      repo: Root of the repository, which reported paths and exclude globs are relative to.
      exclude: Path globs, relative to the repository root, of files no phase reads.

    Raises:
      CheckSetupError: If the plugin manifest that declares the file extensions cannot be read, declares no
        language, or declares a language as something other than an object.
    """

    # the root reported paths are relative to, and the globs of the files the project leaves out
    self._repo: Path = repo.resolve()
    self._exclude: tuple[str, ...] = exclude

    # the file-name endings of markup files and of style sheets, as the plugin manifest declares them
    self._markup_exts: tuple[str, ...] = ()
    self._css_exts: tuple[str, ...] = ()
    self._load_extensions()

  def _load_extensions(self) -> None:
    """
    Read the file-name endings the plugin declares for its languages.

    Notes:
      - Reads the plugin manifest from disk.

    Raises:
      CheckSetupError: If the plugin manifest cannot be read, declares no language, or declares a language as
        something other than an object.
    """

    # the manifest of the plugin this file ships in
    path = _BIN.parent / _MANIFEST_REL
    try:
      provides = json.loads(path.read_text(encoding = _ENCODING)).get(_KEY_PROVIDES)
    except (OSError, ValueError, AttributeError) as error:
      raise CheckSetupError(f"cannot read {path}: {error}") from error

    # guard: a manifest that declares no language leaves nothing to check
    if not isinstance(provides, dict) or not provides:
      raise CheckSetupError(f"{path} declares no `{_KEY_PROVIDES}`")

    # the endings of the style-sheet language apart from those of every other language
    for language, entry in provides.items():
      # guard: a language is declared as an object
      if not isinstance(entry, dict):
        raise CheckSetupError(f"{path} declares `{_KEY_PROVIDES}.{language}` as something other than an object")
      endings = tuple(str(ending).lower() for ending in entry.get(_KEY_EXTENSIONS, ()))
      if language == _LANGUAGE_CSS:
        self._css_exts += endings
      else:
        self._markup_exts += endings

  def find_all_targets(self, paths: list[Path], *, honor_excludes: bool = False) -> list[TargetFile]:
    """
    List the files to check for the paths of one run.

    Guarantees:
      - A file named explicitly is checked even when an exclude glob of the project matches it, unless the
        excludes are to be honoured for named files too.
      - A path that does not exist raises instead of being skipped.
      - Each file is listed once, in the order of its reported path.
      - A link is reported by its own name and its own place, with its directory resolved, never by the name and
        place of the file it points at.

    Notes:
      - Reads the file system, and runs `git` to list the files of a directory inside a checkout.

    Args:
      paths: Absolute paths of the files and directories named on the command line; empty for the whole project.
      honor_excludes: Whether a file named explicitly is left out when an exclude glob matches it.

    Returns:
      The files to check, sorted by reported path.

    Raises:
      CheckSetupError: If a named path does not exist.
    """

    # Contract:
    # A file named explicitly is checked even when an exclude glob of the project matches it, unless the
    # excludes are to be honoured for named files too. A path that
    # does not exist raises instead of being skipped. Each file is listed once, in the order of its
    # reported path. A link is reported by its own name and its own place, with its directory resolved, never
    # by the name and place of the file it points at.

    # Domain(htmltool.scan-scope):
    # # Which files a markup check reads
    # A run with no path checks the whole project; a run with paths checks each named file and everything
    # under each named directory. Only files whose name ends with one of the extensions the plugin declares
    # for its languages are checked. Inside a repository the candidates under a directory are the files git
    # tracks together with the untracked files it does not ignore; outside a repository, or when git is not
    # installed or cannot list the files, they are every file under the directory. Dependency folders,
    # vendored code, virtual environments, the settings folder of an Obsidian vault and minified style
    # sheets are never checked, wherever they sit inside the project and however they were named; a project
    # that itself lies inside such a folder keeps its files. The project may leave out more paths with its
    # exclude globs, matched against the path relative to the repository root. Those globs apply to what a
    # directory holds; a file the run names explicitly is checked even when a glob matches it, unless the run
    # is asked to honour the globs for named files too, as the edit hook does. A link to a
    # file counts by its own name and its own place, never by those of the file it points at.

    # every named path gives its files; no path at all means the whole project
    found: dict[str, TargetFile] = {}
    for path in paths or [ self._repo ]:
      # guard: a path that is not there cannot be checked
      if not path.exists():
        raise CheckSetupError(f"no such file or directory: {path}")

      # a directory gives the files under it, minus the project's excludes; a file is taken as named, and a link
      # is taken by its own name and place, never by those of the file it points at
      explicit = path.is_file()
      for candidate in ( [ path ] if explicit else self._list_dir(path) ):
        target = self._make_target(candidate.parent.resolve() / candidate.name)
        if target is not None and ( ( explicit and not honor_excludes ) or not self._is_excluded(target.rel) ):
          found[target.rel] = target
    return [ found[rel] for rel in sorted(found) ]

  def _make_target(self, path: Path) -> TargetFile | None:
    """
    Build the target of a candidate file.

    Args:
      path: Absolute path of the candidate, its directory resolved and its own name kept.

    Returns:
      The target, or None when the file is of no checked kind or is one of the files never checked.
    """

    # the kind of the file is read from the ending of its name
    name = path.name.lower()
    is_css = name.endswith(self._css_exts)

    # a minified style sheet and a file of another kind are not checked
    if name.endswith(_MINIFIED_SUFFIX) or not (is_css or name.endswith(self._markup_exts)):
      return None

    # the reported path is relative to the repository root when the file sits inside it
    inside = path.relative_to(self._repo) if path.is_relative_to(self._repo) else path

    # guard: a file inside a folder that is never checked is not checked; only the folders inside the repository
    # count, so a repository that itself sits in such a folder keeps its files
    if _DROPPED_DIRS.intersection(inside.parent.parts):
      return None
    return TargetFile(path = path, rel = inside.as_posix(), is_css = is_css)

  def _is_excluded(self, rel: str) -> bool:
    """
    Tell whether an exclude glob of the project matches a reported path.

    Args:
      rel: Reported path of a file.

    Returns:
      True when at least one glob matches.
    """

    return any(fnmatch.fnmatch(rel, pattern) for pattern in self._exclude)

  def _list_dir(self, directory: Path) -> list[Path]:
    """
    List the candidate files under a directory.

    Notes:
      - Runs `git` when the directory is inside a checkout, and reads the file system otherwise.

    Args:
      directory: Directory to list.

    Returns:
      The files git does not ignore inside a checkout; outside one, or when git is missing or its listing fails,
      every file under the directory outside the folders that are never checked.
    """

    # inside a checkout git names the files; a listing that fails falls back to walking the directory, so a
    # broken git never turns into files silently left unchecked
    if html_locator.find_checkout_toplevel(directory) is not None and shutil.which(_GIT) is not None:
      try:
        listed = subprocess.run([ _GIT, *_GIT_LIST ], cwd = directory, capture_output = True, check = True)
      except (OSError, subprocess.SubprocessError):
        return self._walk_dir(directory)
      names = listed.stdout.decode(_ENCODING, errors = _DECODE_AS_IS).split(_NUL)
      return [ directory / name for name in names if name and (directory / name).is_file() ]
    return self._walk_dir(directory)

  @staticmethod
  def _walk_dir(directory: Path) -> list[Path]:
    """
    List every file under a directory, never entering a folder whose files are not checked.

    Notes:
      - Reads the file system.

    Args:
      directory: Directory to walk.

    Returns:
      The files under the directory.
    """

    # the folders that are never checked are pruned in place, so the walk does not descend into them
    files: list[Path] = []
    for base, dirs, names in os.walk(directory):
      dirs[:] = [ name for name in dirs if name != _GIT_DIR and name not in _DROPPED_DIRS ]
      files.extend(Path(base) / name for name in names)
    return files


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class CheckRun:
  """
  One run of a phase of the markup runner.

  Attributes:
    repo: Root of the repository the run works in.
    settings: Settings of the project.
    files: Files to check, sorted by reported path.
    single_file: Whether the run names one file rather than a directory; false when none is named or several are.
  """

  # Root of the repository the run works in
  repo: Path

  # Settings of the project
  settings: CheckSettings

  # Files to check, sorted by reported path
  files: list[TargetFile]

  # Whether the run names one file rather than a directory
  single_file: bool = False

  @classmethod
  def parse(cls, argv: list[str], *, prog: str) -> CheckRun:
    """
    Build the run of one path a command line asks for.

    Guarantees:
      - The settings are those of the `project.toml` nearest to the path, so a path in a subproject is checked
        under the subproject's own settings.

    Notes:
      - Reads the settings file, the plugin manifest and the file system.

    Args:
      argv: Command-line arguments, without the program name: at most one path, the directory the run works in
        when none is given; `--cwd` names that directory, and `--honor-excludes` leaves out a named file an exclude
        glob matches.
      prog: Name of the phase, shown in its usage text.

    Returns:
      The run, with its repository root, its settings and its files resolved.

    Raises:
      CheckSetupError: If the command line cannot be parsed or names more than one path, the path does not exist,
        or the settings or the plugin manifest cannot be read.
      SystemExit: If the command line asks for the usage text, after it is printed.
    """

    # Contract:
    # The settings are those of the `project.toml` nearest to the path, so a path in a subproject is checked under
    # the subproject's own settings.

    # the directory the run works in, and the one file or directory to check
    # waiver: argparse CLI signature, not a domain key
    parser = _RunArgParser(prog = prog, description = "Check HTML pages, Jinja templates and CSS.")
    # waiver: argparse CLI signature, not a domain key
    parser.add_argument("--cwd", default = None, help = "directory the run works in (default: the current one)")
    # waiver: argparse CLI signature, not a domain key
    parser.add_argument("path", nargs = "?", default = _DEFAULT_PATH,
                        help = "file or directory to check (default: the directory the run works in)")
    # waiver: argparse CLI signature, not a domain key
    parser.add_argument("--honor-excludes", action = "store_true",
                        help = "skip a named file an exclude glob matches (the edit hook passes this)")
    args = parser.parse_args(argv)

    # the path is read against the directory the run works in, and its settings are the ones nearest to it
    base = ( Path(args.cwd) if args.cwd else Path.cwd() ).resolve()
    return cls.build(html_locator.query_repo_root(args.cwd), base / args.path, base,
                     honor_excludes = args.honor_excludes)

  @classmethod
  def parse_all(cls, argv: list[str], *, prog: str) -> list[CheckRun]:
    """
    Build one run per path a command line asks for.

    Guarantees:
      - Each path is judged under the settings of the `project.toml` nearest to it, whatever the other paths are.

    Notes:
      - Reads the settings files, the plugin manifest and the file system.

    Args:
      argv: Command-line arguments, without the program name; no path means one run over the directory the run
        works in.
      prog: Name of the phase, shown in its usage text.

    Returns:
      The runs, one per path in the order given.

    Raises:
      CheckSetupError: If the command line cannot be parsed, a named path does not exist, or the settings or the
        plugin manifest cannot be read.
      SystemExit: If the command line asks for the usage text, after it is printed.
    """

    # Contract:
    # Each path is judged under the settings of the `project.toml` nearest to it, whatever the other paths are.

    # the directory the run works in, and the files and directories to check
    # waiver: argparse CLI signature, not a domain key
    parser = _RunArgParser(prog = prog, description = "Check HTML pages, Jinja templates and CSS.")
    # waiver: argparse CLI signature, not a domain key
    parser.add_argument("--cwd", default = None, help = "directory the run works in (default: the current one)")
    # waiver: argparse CLI signature, not a domain key
    parser.add_argument("paths", nargs = "*",
                        help = "files or directories to check (default: the directory the run works in)")
    args = parser.parse_args(argv)

    # every path, `.` when none is given, is read against the directory the run works in and judged under its own
    # settings
    base = ( Path(args.cwd) if args.cwd else Path.cwd() ).resolve()
    repo = html_locator.query_repo_root(args.cwd)
    return [ cls.build(repo, base / path, base) for path in args.paths or [ _DEFAULT_PATH ] ]

  @classmethod
  def build(cls, repo: Path, path: Path, base: Path, *, honor_excludes: bool = False) -> CheckRun:
    """
    Build the run of one path under the settings nearest to it.

    Guarantees:
      - Every file is reported relative to the directory the run works in.

    Notes:
      - Reads the settings file, the plugin manifest and the file system.

    Args:
      repo: Root of the repository the run works in.
      path: File or directory to check.
      base: Directory the run works in, which the files are reported relative to.
      honor_excludes: Whether a named file is left out when an exclude glob matches it.

    Returns:
      The run, with its settings and its files resolved, marked as a single-file run when the path is a file.

    Raises:
      CheckSetupError: If the path does not exist, or the settings or the plugin manifest cannot be read.
    """

    # Contract:
    # Every file is reported relative to the directory the run works in, as a finding names it.

    # the settings nearest the path, and the files it gives minus what those settings leave out
    settings = CheckSettings.load(path)
    files = FileLister(repo, exclude = settings.exclude).find_all_targets([ path ], honor_excludes = honor_excludes)

    # each file is reported from the directory the run works in
    return cls(repo = repo, settings = settings,
               files = [ replace(target, rel = Path(os.path.relpath(target.path, base)).as_posix())
                         for target in files ], single_file = path.is_file())
