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
import data_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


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

# The setup error of a file named on the command line whose ending names no checked kind and whose format the
# command did not name. Formatted with the file's `path`, the format `option` and the known `formats`.
UNSUPPORTED_NAMED_FILE = (
  "{path}: the file's ending names no data format; name its format with {option} <{formats}>, "
  "or the file is not supported"
)
# The setup error of a file named on the command line that sits in a folder never checked. Formatted with the
# file's `path`.
UNCHECKED_FOLDER_FILE = "{path}: the file sits in a folder that is never checked, so it cannot be checked by name"
# The setup error of a file named on the command line whose own name is one never checked. Formatted with the file's
# `path`.
UNCHECKED_NAME_FILE = "{path}: a program writes every file of this name, so it cannot be checked by name"
# The setup error of a format name the plugin declares no language for. Formatted with the `name`, the format
# `option` and the known `formats`.
UNKNOWN_FORMAT = "{option} {name}: unknown format; known formats: {formats}"
# The command-line option naming the format of a named file whose ending names none.
FORMAT_OPTION = "--format"

# The parsed-argument name and the usage text of the option naming a format.
_FORMAT_DEST = "named_format"
_FORMAT_HELP = "format of a named file whose ending names none (a file with a known ending keeps its own)"

# Encoding of the settings file and of the plugin manifest.
_ENCODING = "utf-8"

# The settings file of a project, at the root of the project, and the tables the runner reads its settings from:
# the table of the language, and inside it the table of the tool.
PROJECT_FILE = "project.toml"
TABLE_LANGUAGE = "data"
TABLE_TOOL = "dcf"

# The settings table as an error names it.
_TABLE = f"{TABLE_LANGUAGE}.{TABLE_TOOL}"

# Keys of the table.
_KEY_EXCLUDE = "exclude"
_KEY_INCLUDE = "include"
_KEY_LANGUAGES = "allowed_languages"
_KEY_LINE_LENGTH = "max_line_length"
_KEY_SPEC_LINKS = "spec_link_paths"
SETTING_KEYS = ( _KEY_EXCLUDE, _KEY_INCLUDE, _KEY_LANGUAGES, _KEY_LINE_LENGTH, _KEY_SPEC_LINKS )

# Defaults of the table: no excluded and no brought-back path, English only, the line limit of the canon, and no spec
# directory.
_DEFAULT_LANGUAGES = ( "english", )
_DEFAULT_LINE_LENGTH = 117

# The plugin manifest, relative to the plugin root, and the keys that declare the languages it provides.
_MANIFEST_REL = Path(".claude-plugin") / "plugin.json"
_KEY_PROVIDES = "provides_languages"
_KEY_EXTENSIONS = "extensions"

# Folders never checked beside those whose name starts with a dot: dependencies and vendored code.
DROPPED_DIRS = frozenset({ "node_modules", "vendor" })

# The start of the name of a folder programs keep their files in, and the folders of such a name people write.
_DOT = "."
_KEPT_DOT_DIRS = frozenset({ ".claude-plugin", ".github" })

# Files a program writes whole, never checked wherever they sit: the lock file of npm and the vault manifest of
# lazycortex-obsidian.
_DROPPED_FILES = frozenset({ "package-lock.json", ".obsidian.manifest.json" })

# The folder git keeps a repository in, which no setting brings back.
_GIT_DIR = ".git"

# The program that lists the files of a checkout, and the listing of tracked and untracked files git does not ignore.
_GIT = "git"
_GIT_LIST = ( "ls-files", "-co", "--exclude-standard", "-z", "--", "." )

# The question whether git ignores a file; a tracked file is never ignored. Exit code 0 is a yes.
_GIT_IGNORED = ( "check-ignore", "-q", "--" )

# The listing of the worktrees of a repository, and the start of the line that names the root of one.
_GIT_WORKTREES = ( "worktree", "list", "--porcelain" )
_WORKTREE_LINE = "worktree "

# The question which checkout a submodule belongs to; it prints nothing for a checkout that is no submodule.
_GIT_SUPERPROJECT = ( "rev-parse", "--show-superproject-working-tree" )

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
  Settings of the data runner for one project.

  Attributes:
    exclude: Path globs, relative to the repository root, of files no phase reads.
    include: Path globs, relative to the repository root, of files checked although the built-in rule skips them.
    allowed_languages: Names of the languages whose letters are accepted in comments and names.
    max_line_length: Longest line the runner accepts.
    spec_link_paths: Spec directories whose `.md` files a comment may not name by path; empty turns the check off.
  """

  # Path globs, relative to the repository root, of files no phase reads
  exclude: tuple[str, ...] = ()

  # Path globs, relative to the repository root, of files checked although the built-in rule skips them
  include: tuple[str, ...] = ()

  # Names of the languages whose letters are accepted in comments and names
  allowed_languages: tuple[str, ...] = _DEFAULT_LANGUAGES

  # Longest line the runner accepts
  max_line_length: int = _DEFAULT_LINE_LENGTH

  # Spec directories whose `.md` files a comment may not name by path; empty turns the check off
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
    root = data_locator.find_nearest_dir(start, PROJECT_FILE)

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
    include = cls._read_names(section, _KEY_INCLUDE, (), path)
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
    return cls(exclude = exclude, include = include, allowed_languages = languages, max_line_length = limit,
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

    # Domain(datatool.data-discipline):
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

    # Domain(datatool.data-discipline):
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
    language: The language the file is checked as: the key of `provides_languages` that its extension gives,
      or the format named for a file whose extension gives none.
  """

  # Absolute path of the file
  path: Path

  # Path the file is reported under
  rel: str

  # The language the file is checked as
  language: str


# ----------------------------------------------------------------------------------------
class FileLister:
  """
  Lister of the files a run of the data runner checks.

  Turns what a run is asked to check into the data files it checks.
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

    # the linked worktrees below the root, deepest first, once they were asked for
    self._worktrees: tuple[Path, ...] | None = None

    # the root each skipped folder a walk entered is judged from
    self._entered: dict[Path, Path | None] = {}

    # the root found for each directory a skipped file was met in, and the settings read from each directory
    self._bases: dict[Path, Path | None] = {}
    self._settings: dict[Path, CheckSettings] = {}

    # the language of each file-name ending, as the plugin manifest declares them
    self._extensions: dict[str, str] = {}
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

    # every ending of every language, mapped to the language that declares it
    for language, entry in provides.items():
      # guard: a language is declared as an object
      if not isinstance(entry, dict):
        raise CheckSetupError(f"{path} declares `{_KEY_PROVIDES}.{language}` as something other than an object")
      for ending in entry.get(_KEY_EXTENSIONS, ()):
        self._extensions[str(ending).lower()] = language

  @property
  def languages(self) -> tuple[str, ...]:
    """
    The languages the plugin declares, sorted by name.
    """
    return tuple(sorted(set(self._extensions.values())))

  def find_all_targets(self,
                       paths: list[Path],
                       *,
                       honor_excludes: bool = False,
                       named_format: str | None = None,
                       refuse_named: bool = False) -> list[TargetFile]:
    """
    List the files to check for the paths of one run.

    Guarantees:
      - A file named explicitly is checked even when an exclude glob of the project matches it, unless the
        excludes are to be honoured for named files too, or the built-in rule skips the file.
      - The built-in rule skips every file inside a `node_modules` or `vendor` folder, or inside a folder whose name
        starts with a dot other than `.claude-plugin` and `.github`, and every file named `package-lock.json` or
        `.obsidian.manifest.json`. Folders above the root of the file's project do not
        count: that is the root of the lister's repository or of its linked worktree, and for a file elsewhere the
        root of its checkout, or outside git the nearest directory with a `project.toml`. A walk
        judges what a skipped folder holds from the project around that folder, never from one inside it.
      - A skipped file, named or found under a directory, is listed only when an `include` glob matches it and no
        `exclude` glob does. One git reports as ignored, or one inside `.git`, is never brought back.
      - Both lists that decide on a skipped file come from the nearest `project.toml`
        that lies outside the skipped folder; the excludes the lister was given apply on top of them,
        to a named file only when they are honoured for named files. When that `project.toml` cannot be read, it
        raises if it lies at the root of the project and brings nothing back otherwise.
      - A path that does not exist raises instead of being skipped.
      - Each file is listed once, in the order of its reported path.
      - A link is reported by its own name and its own place, with its directory resolved, never by the name and
        place of the file it points at.

    Notes:
      - Reads the file system, and may read the settings file nearest to a path.
      - Runs `git` to list the files of a directory inside a checkout and to judge a file the built-in rule skips.

    Args:
      paths: Absolute paths of the files and directories named on the command line; empty for the whole project.
      honor_excludes: Whether a file named explicitly is left out when an exclude glob matches it.
      named_format: The format a file named explicitly is checked as when its ending names none; a file with a
        known ending keeps its own. Never applied to the files met while walking a directory.
      refuse_named: Whether a file named explicitly that would be left unchecked is refused instead of skipped:
        one whose ending names no format with no format named for it, and one that sits in a skipped folder or
        carries a skipped name and that `include` does not bring back.

    Returns:
      The files to check, sorted by reported path.

    Raises:
      CheckSetupError: If a named path does not exist, or the `project.toml` at the root of the project decides on
        a skipped file and cannot be read, or `refuse_named` is set and a file named explicitly has an ending that
        names no format while `named_format` is `None`, or sits in a skipped folder or carries a skipped name and
        `include` does not bring it back.
    """

    # Contract:
    # A file named explicitly is checked even when an exclude glob of the project matches it, unless the
    # excludes are to be honoured for named files too, or the built-in rule skips the file. The built-in rule
    # skips every file inside a `node_modules` or `vendor` folder, or inside a folder whose name starts with a
    # dot other than `.claude-plugin` and `.github`, and every file named `package-lock.json` or
    # `.obsidian.manifest.json`; folders above the root of the file's project do not count: that is the root of
    # the lister's repository or of its linked worktree, and for a file elsewhere the root of its checkout, or
    # outside git the nearest directory with a `project.toml`. A walk judges what a skipped folder holds from
    # the project around that folder, never from one inside it. A skipped file, named or found under a
    # directory, is listed only when an `include` glob matches it and no `exclude` glob does; one git reports as
    # ignored, or one inside `.git`, is NEVER brought back. Both lists that decide on a skipped file come from
    # the nearest `project.toml` that lies outside the skipped folder; the excludes the lister was given apply
    # on top of them, to a named file only when they are honoured for named files. When that file cannot be
    # read, it raises if it lies at the root of the project and brings nothing back otherwise. A path that does
    # not exist raises instead of being skipped. Each file is listed once, in the order of its reported path. A
    # link is reported by its own name and its own place, with its directory resolved, never by the name and
    # place of the file it points at.

    # Domain(datatool.scan-scope):
    # # Which files a data check reads
    # A run with no path checks the whole project; a run with paths checks each named file and everything under
    # each named directory. Only files whose name ends with one of the extensions the plugin declares for its
    # languages are checked, with one exception: the run may name the format of a file it names explicitly whose
    # extension declares none, and that file is then checked as the named format. A named format never changes a
    # file whose extension already declares a format, and never applies to a file found under a directory, which
    # is skipped when its extension declares nothing. A command-line check that names a file whose extension
    # declares no format, and names no format for it, stops with an error instead of reporting a run with
    # nothing to check. Inside a repository the candidates under a directory are the files git tracks together
    # with the untracked files it does not ignore; outside a repository, or when git is not installed or cannot
    # list the files, they are every file under the directory. A file that programs write is never checked:
    # anything inside a folder whose name starts with a dot, at any depth, anything inside a dependency or
    # vendored folder, and, by their names, the lock file of npm and the vault manifest
    # `.obsidian.manifest.json`. Two dot folders are the exception, `.claude-plugin` and `.github`, because
    # people write their files. The project may bring skipped files back with its include globs, and an exclude
    # glob that matches the same path wins over them, even for a file named explicitly. Nothing brings back
    # git's own folder or a file git ignores. All of this holds wherever a check starts: a whole run, a named
    # file, a review, the changed files and the edit hook. Whether a file is skipped is judged by its path
    # inside its project: the one the run works in or a linked worktree of it, and for a file elsewhere its
    # checkout, or outside git the nearest directory with a settings file. A project that itself lies inside a
    # skipped folder therefore keeps its files, while a submodule or other checkout inside the repository stays
    # a part of the repository. The settings of a skipped folder never bring that folder back: only the settings
    # around it do. A broken settings file below the root of the project, such as a test fixture, brings nothing
    # back. A command-line check that names a skipped file stops with an error instead of reporting a run with
    # nothing to check, while a walk of a directory passes such files over in silence. The project may leave out
    # more paths with its exclude globs, matched against the path relative to the repository root. For a file
    # that is not skipped, those globs apply to what a directory holds; one the run names explicitly is checked
    # even when a glob matches it, unless the run is asked to honour the globs for named files too, as the edit
    # hook does. A link to a file counts by its own name and its own place, never by those of the file it points
    # at.

    # every named path gives its files; no path at all means the whole project
    found: dict[str, TargetFile] = {}
    for path in paths or [ self._repo ]:
      # guard: a path that is not there cannot be checked
      if not path.exists():
        raise CheckSetupError(f"no such file or directory: {path}")

      # whether the path names one file or a directory to walk
      explicit = path.is_file()

      # guard: a named file of no known kind, with no format named for it, is refused when the caller asks so
      if explicit and refuse_named and named_format is None and not self._find_language(path.name):
        raise CheckSetupError(UNSUPPORTED_NAMED_FILE.format(
            path = path, option = FORMAT_OPTION, formats = "|".join(self.languages),
        ))

      # a directory gives the files under it, minus the project's excludes; a file is taken as named, and a link
      # is taken by its own name and place, never by those of the file it points at
      candidates, vetted = ( [ path ], False ) if explicit else self._list_dir(path)
      for candidate in candidates:
        target = self._make_target(candidate.parent.resolve() / candidate.name,
                                   fallback = named_format if explicit else None)

        # guard: a file of another kind is not checked
        if target is None:
          continue

        # guard: a file an exclude glob that applies to it matches is left out, before any other settings are asked
        if ( honor_excludes or not explicit ) and self._matches(target.rel, self._exclude):
          continue

        # guard: a file the built-in rule skips is passed over, or refused when it was named and the caller asks so
        if ( refusal := self._find_refusal(target.path, vetted = vetted) ) is not None:
          if explicit and refuse_named:
            raise CheckSetupError(refusal.format(path = path))
          continue
        found[target.rel] = target
    return [ found[rel] for rel in sorted(found) ]

  def _find_language(self, name: str) -> str | None:
    """
    Find the language a file name's ending declares.

    Args:
      name: The file's own name.

    Returns:
      The language of the longest matching ending, or None when no declared ending matches.
    """
    # the longest ending wins, so a compound ending beats the plain one it ends with
    lowered = name.lower()
    endings = [ ending for ending in self._extensions if lowered.endswith(ending) ]
    return self._extensions[max(endings, key = len)] if endings else None

  def _make_target(self, path: Path, *, fallback: str | None = None) -> TargetFile | None:
    """
    Build the target of a candidate file.

    Args:
      path: Absolute path of the candidate, its directory resolved and its own name kept.
      fallback: The format the file is taken as when its ending names none; `None` leaves such a file unchecked.

    Returns:
      The target, or None when the file is of no checked kind.
    """

    # the language of the file is the one its ending declares, else the one the caller named for it
    language = self._find_language(path.name) or fallback

    # guard: a file of another kind is not checked
    if language is None:
      return None

    # the reported path is relative to the repository root when the file sits inside it
    inside = path.relative_to(self._repo) if path.is_relative_to(self._repo) else path
    return TargetFile(path = path, rel = inside.as_posix(), language = language)

  @staticmethod
  def _matches(rel: str, patterns: tuple[str, ...]) -> bool:
    """
    Tell whether one of the globs matches a path.

    Args:
      rel: Path relative to the repository root.
      patterns: Globs to try.

    Returns:
      True when at least one glob matches.
    """

    return any(fnmatch.fnmatch(rel, pattern) for pattern in patterns)

  @staticmethod
  def _is_dropped_dir(name: str) -> bool:
    """
    Tell whether the built-in rule skips every file inside a folder of a name.

    Args:
      name: The folder's own name.

    Returns:
      True for a dependency or vendored folder and for a dot folder people do not write.
    """

    return name in DROPPED_DIRS or ( name.startswith(_DOT) and name not in _KEPT_DOT_DIRS )

  @classmethod
  def _find_skip(cls, inside: Path) -> str | None:
    """
    Find why the built-in rule skips a path.

    Args:
      inside: Path of a file, relative to the root of its checkout.

    Returns:
      The template of the setup error that names the reason, or None when the rule does not skip the path.
    """

    # the folders of the path are judged before the file's own name
    if any(cls._is_dropped_dir(name) for name in inside.parent.parts):
      return UNCHECKED_FOLDER_FILE
    return UNCHECKED_NAME_FILE if inside.name in _DROPPED_FILES else None

  def _find_refusal(self, path: Path, *, vetted: bool) -> str | None:
    """
    Find why the built-in rule keeps a file out, the project's `include` globs taken into account.

    Notes:
      - Runs `git`, and may read a settings file, only for a file the built-in rule skips.

    Args:
      path: Absolute path of the file, its directory resolved.
      vetted: Whether git named the file, so it is known not to be ignored.

    Returns:
      The template of the setup error that names the reason, or None when the built-in rule does not keep the file
      out.

    Raises:
      CheckSetupError: If the settings file at the root of the project decides on the file and cannot be read or
        holds a value of the wrong shape.
    """

    # guard: a path the rule does not skip needs neither git nor the settings
    inside = path.relative_to(self._repo) if path.is_relative_to(self._repo) else path
    if self._find_skip(inside) is None:
      return None

    # a file of another checkout or project is judged by its path inside it
    base = self._find_base(path.parent)
    if base is not None:
      inside = path.relative_to(base)

    # guard: a path the rule skips only because of where its checkout lies is checked
    if ( skip := self._find_skip(inside) ) is None:
      return None

    # the project brings the file back unless its excludes match too, git ignores it, or it is git's own
    include, exclude = self._read_globs(path.parent, base)
    rel = inside.as_posix()
    if _GIT_DIR in inside.parts or not self._matches(rel, include) or self._matches(rel, exclude):
      return skip
    return skip if not vetted and self._is_ignored(path) else None

  def _find_base(self, directory: Path) -> Path | None:
    """
    Find the root the folders of a file are judged from.

    Notes:
      - Runs `git`: once for all directories inside the repository, and several times per directory outside it.

    Args:
      directory: Resolved directory the file sits in.

    Returns:
      Inside the repository, its root or the root of its linked worktree the directory lies in. Outside it, the root
      of the checkout the directory lies in, else the nearest directory above that holds a settings file, else None;
      for a directory inside a skipped folder a walk entered, the root that folder itself is judged from.
    """

    # opt: checkouts and settings files do not appear, move or vanish while one lister works
    if directory not in self._bases:
      # a submodule or another checkout inside the repository is no worktree of it and stays a part of it
      if directory.is_relative_to(self._repo):
        self._bases[directory] = next(( top for top in self._list_worktrees() if directory.is_relative_to(top) ),
                                      self._repo)

      # what a walk found in a skipped folder is judged from the project around the folder
      elif ( entered := next(( folder for folder in self._entered if directory.is_relative_to(folder) ), None) ):
        self._bases[directory] = self._entered[entered]
      else:
        self._bases[directory] = ( self._find_outer_checkout(directory)
                                   or data_locator.find_nearest_dir(directory, PROJECT_FILE) )
    return self._bases[directory]

  @staticmethod
  def _find_outer_checkout(directory: Path) -> Path | None:
    """
    Find the checkout a directory lies in, a submodule counted as a part of the checkout around it.

    Notes:
      - Runs `git`, once per nested submodule and twice more.
      - With `git` before 2.13 a submodule is its own checkout.

    Args:
      directory: Resolved directory to start from.

    Returns:
      The resolved root of the checkout, or None outside every checkout.
    """

    # each step goes from a submodule to the checkout around it, until a checkout that is no submodule
    top = data_locator.find_checkout_toplevel(directory)
    while top is not None:
      asked = subprocess.run([ _GIT, *_GIT_SUPERPROJECT ], cwd = top, capture_output = True, check = False)
      outer = Path(asked.stdout.decode(_ENCODING, errors = _DECODE_AS_IS).rstrip("\n"))

      # guard: a checkout that is no submodule is the answer; git before 2.13 does not know the question and prints
      # it back, which is no absolute path, so there a submodule is its own checkout
      if asked.returncode != 0 or not outer.is_absolute():
        return top
      top = outer.resolve()
    return None

  def _list_worktrees(self) -> tuple[Path, ...]:
    """
    List the linked worktrees of the repository that lie below its root.

    Notes:
      - Runs `git`, once per lister.

    Returns:
      The resolved roots of the worktrees, the deepest first; empty outside git and when git cannot list them.
    """

    # opt: worktrees are not added or removed while one lister works
    if self._worktrees is None:
      try:
        listed = subprocess.run([ _GIT, *_GIT_WORKTREES ], cwd = self._repo, capture_output = True, check = False)
        text = listed.stdout.decode(_ENCODING, errors = _DECODE_AS_IS) if listed.returncode == 0 else ""
      except OSError:
        text = ""

      # the main checkout and the worktrees kept elsewhere hold no directory below the root
      tops = [ Path(line.removeprefix(_WORKTREE_LINE)).resolve() for line in text.split("\n")
               if line.startswith(_WORKTREE_LINE) ]
      self._worktrees = tuple(sorted(( top for top in tops if self._repo in top.parents ),
                                     key = lambda top: len(top.parts), reverse = True))
    return self._worktrees

  def _read_globs(self, directory: Path, base: Path | None) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """
    Read the globs that decide on a file the built-in rule skips.

    Notes:
      - Reads the nearest settings file outside the skipped folder.

    Args:
      directory: Resolved directory the file sits in.
      base: The root the folders of the file are judged from; None when it has none.

    Returns:
      The globs that bring files back, and the globs that overrule them.

    Raises:
      CheckSetupError: If the settings file at the root of the project cannot be read or holds a value of the wrong
        shape.
    """

    # guard: a file of no project has no settings
    if base is None:
      return (), ()

    # a skipped folder does not decide on itself, so the search starts right above the outermost one
    folders = directory.relative_to(base).parts
    depth = next(( index for index, name in enumerate(folders) if self._is_dropped_dir(name) ), len(folders))
    start = base.joinpath(*folders[:depth])

    # guard: a project with no settings file brings nothing back
    home = next(( place for place in ( start, *start.parents )
                  if place.is_relative_to(base) and ( place / PROJECT_FILE ).exists() ), None)
    if home is None:
      return (), ()

    # opt: the settings files do not change while one lister works
    if home not in self._settings:
      try:
        self._settings[home] = CheckSettings.load(home)
      except CheckSetupError:
        # guard: the project's own settings must be readable; a broken file below them, such as a test fixture,
        # brings nothing back
        if home == base:
          raise
        self._settings[home] = CheckSettings()
    return self._settings[home].include, self._settings[home].exclude

  @staticmethod
  def _is_ignored(path: Path) -> bool:
    """
    Tell whether git ignores a file.

    Notes:
      - Runs `git`.

    Args:
      path: Absolute path of the file, its directory resolved.

    Returns:
      True when git ignores the file; False for a tracked file, outside a checkout, and when git cannot be run.
    """

    # guard: without git nothing is ignored
    if shutil.which(_GIT) is None:
      return False

    # git answers from the file's own directory
    try:
      asked = subprocess.run([ _GIT, *_GIT_IGNORED, path.name ], cwd = path.parent, capture_output = True,
                             check = False)
    except OSError:
      return False
    return asked.returncode == 0

  def _list_dir(self, directory: Path) -> tuple[list[Path], bool]:
    """
    List the candidate files under a directory.

    Notes:
      - Runs `git` when the directory is inside a checkout; otherwise reads the file system, and may read a settings
        file.

    Args:
      directory: Directory to list.

    Returns:
      The files git does not ignore inside a checkout; outside one, or when git is missing or its listing fails,
      every file under the directory outside the folders that are never checked; when the project brings skipped
      files back, the files of those folders are listed too. With them, whether git named the files.

    Raises:
      CheckSetupError: If the settings file at the root of the project is needed and cannot be read or holds a value
        of the wrong shape.
    """

    # inside a checkout git names the files; a listing that fails falls back to walking the directory, so a
    # broken git never turns into files silently left unchecked
    if data_locator.find_checkout_toplevel(directory) is not None and shutil.which(_GIT) is not None:
      try:
        listed = subprocess.run([ _GIT, *_GIT_LIST ], cwd = directory, capture_output = True, check = True)
      except (OSError, subprocess.SubprocessError):
        return self._walk_dir(directory), False
      names = listed.stdout.decode(_ENCODING, errors = _DECODE_AS_IS).split(_NUL)
      return [ directory / name for name in names if name and (directory / name).is_file() ], True
    return self._walk_dir(directory), False

  def _walk_dir(self, directory: Path) -> list[Path]:
    """
    List every file under a directory, never entering a folder none of whose files can be checked.

    Notes:
      - Reads the file system, and a settings file when the walk meets a skipped folder.

    Args:
      directory: Directory to walk.

    Returns:
      The files under the directory.

    Raises:
      CheckSetupError: If the settings file at the root of the project is needed and cannot be read or holds a value
        of the wrong shape.
    """

    # the folders that are never checked are pruned in place, so the walk does not descend into them; a project that
    # brings skipped files back may name any of them, so then only git's own is certain to give nothing
    files: list[Path] = []
    for base, dirs, names in os.walk(directory):
      dirs[:] = [ name for name in dirs if name != _GIT_DIR
                 and ( not self._is_dropped_dir(name) or self._enter(Path(base) / name) ) ]
      files.extend(Path(base) / name for name in names)
    return files

  def _enter(self, folder: Path) -> bool:
    """
    Decide whether a walk enters a skipped folder, and remember the root its files are judged from.

    Notes:
      - Runs `git`, and reads a settings file.

    Args:
      folder: The skipped folder.

    Returns:
      True when the settings that decide on the folder hold at least one `include` glob.

    Raises:
      CheckSetupError: If the project's own settings file cannot be read or holds a value of the wrong shape.
    """

    # the links of the walked path are resolved, as the root is
    around = folder.parent.resolve()
    base = self._find_base(around)
    if not self._read_globs(around, base)[0]:
      return False
    self._entered[around / folder.name] = base
    return True


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class CheckRun:
  """
  One run of a phase of the data runner.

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
      - Reads the settings file, the plugin manifest and the file system, and runs `git`.

    Args:
      argv: Command-line arguments, without the program name: at most one path, the directory the run works in
        when none is given; `--cwd` names that directory, `--honor-excludes` leaves out a named file an exclude
        glob matches, and `--format <name>` names the format of a named file whose ending names none.
      prog: Name of the phase, shown in its usage text.

    Returns:
      The run, with its repository root, its settings and its files resolved.

    Raises:
      CheckSetupError: If the command line cannot be parsed or names more than one path, the path does not exist,
        the path is a file whose ending names no format and no format is named, the path is a file in a skipped
        folder or with a skipped name that `include` does not bring back, the named format is unknown, or the
        settings or the plugin manifest cannot be read.
      SystemExit: If the command line asks for the usage text, after it is printed.
    """

    # Contract:
    # The settings are those of the `project.toml` nearest to the path, so a path in a subproject is checked under
    # the subproject's own settings.

    # the directory the run works in, and the one file or directory to check
    # waiver: argparse CLI signature, not a domain key
    parser = _RunArgParser(prog = prog, description = "Check YAML, JSON and TOML data files.")
    # waiver: argparse CLI signature, not a domain key
    parser.add_argument("--cwd", default = None, help = "directory the run works in (default: the current one)")
    # waiver: argparse CLI signature, not a domain key
    parser.add_argument("path", nargs = "?", default = _DEFAULT_PATH,
                        help = "file or directory to check (default: the directory the run works in)")
    # waiver: argparse CLI signature, not a domain key
    parser.add_argument("--honor-excludes", action = "store_true",
                        help = "skip a named file an exclude glob matches (the edit hook passes this)")
    parser.add_argument(FORMAT_OPTION, dest = _FORMAT_DEST, default = None, help = _FORMAT_HELP)
    args = parser.parse_args(argv)

    # the path is read against the directory the run works in, and its settings are the ones nearest to it
    base = ( Path(args.cwd) if args.cwd else Path.cwd() ).resolve()
    return cls.build(data_locator.query_repo_root(args.cwd), base / args.path, base,
                     honor_excludes = args.honor_excludes, named_format = args.named_format)

  @classmethod
  def parse_all(cls, argv: list[str], *, prog: str) -> list[CheckRun]:
    """
    Build one run per path a command line asks for.

    Guarantees:
      - Each path is judged under the settings of the `project.toml` nearest to it, whatever the other paths are.

    Notes:
      - Reads the settings files, the plugin manifest and the file system, and runs `git`.

    Args:
      argv: Command-line arguments, without the program name; no path means one run over the directory the run
        works in, and `--format <name>` names the format of every named file whose ending names none.
      prog: Name of the phase, shown in its usage text.

    Returns:
      The runs, one per path in the order given.

    Raises:
      CheckSetupError: If the command line cannot be parsed, a named path does not exist, a named file has an
        ending that names no format and no format is named, a named file sits in a skipped folder or carries a
        skipped name and `include` does not bring it back, the named format is unknown, or the settings or the plugin
        manifest cannot be read.
      SystemExit: If the command line asks for the usage text, after it is printed.
    """

    # Contract:
    # Each path is judged under the settings of the `project.toml` nearest to it, whatever the other paths are.

    # the directory the run works in, and the files and directories to check
    # waiver: argparse CLI signature, not a domain key
    parser = _RunArgParser(prog = prog, description = "Check YAML, JSON and TOML data files.")
    # waiver: argparse CLI signature, not a domain key
    parser.add_argument("--cwd", default = None, help = "directory the run works in (default: the current one)")
    # waiver: argparse CLI signature, not a domain key
    parser.add_argument("paths", nargs = "*",
                        help = "files or directories to check (default: the directory the run works in)")
    parser.add_argument(FORMAT_OPTION, dest = _FORMAT_DEST, default = None, help = _FORMAT_HELP)
    args = parser.parse_args(argv)

    # every path, `.` when none is given, is read against the directory the run works in and judged under its own
    # settings
    base = ( Path(args.cwd) if args.cwd else Path.cwd() ).resolve()
    repo = data_locator.query_repo_root(args.cwd)
    return [ cls.build(repo, base / path, base, named_format = args.named_format)
             for path in args.paths or [ _DEFAULT_PATH ] ]

  @classmethod
  def build(cls,
            repo: Path,
            path: Path,
            base: Path,
            *,
            honor_excludes: bool = False,
            named_format: str | None = None) -> CheckRun:
    """
    Build the run of one path under the settings nearest to it.

    Guarantees:
      - Every file is reported relative to the directory the run works in.
      - A path that names one file whose ending declares no format raises `CheckSetupError` unless a format is
        named for it. A path that names one file the built-in rule skips, for its folder or for its own name, raises
        it too unless the settings bring that file back or an honoured exclude glob matches it, and so does a named
        format the plugin declares no language for.
      - A named file is answered with a run of no files in one case only: an exclude glob matches it and the excludes
        are honoured for named files.

    Notes:
      - Reads the settings file, the plugin manifest and the file system, and runs `git`.

    Args:
      repo: Root of the repository the run works in.
      path: File or directory to check.
      base: Directory the run works in, which the files are reported relative to.
      honor_excludes: Whether a named file is left out when an exclude glob matches it.
      named_format: The format a named file is checked as when its ending names none; a file with a known ending
        keeps its own. `None` names no format.

    Returns:
      The run, with its settings and its files resolved, marked as a single-file run when the path is a file.

    Raises:
      CheckSetupError: If the path does not exist, the path is a file whose ending names no format and no format
        is named, the path is a file in a skipped folder or with a skipped name that `include` does not bring back,
        `named_format` is not a format the plugin declares, or the settings or the plugin manifest cannot be read.
    """

    # Contract:
    # Every file is reported relative to the directory the run works in, as a finding names it.

    # Contract:
    # A path that names one file whose ending declares no format MUST raise `CheckSetupError` unless a format is
    # named for it, and a path that names one file the built-in rule skips, for its folder or for its own name,
    # MUST raise it too unless the settings bring that file back or an honoured exclude glob matches it. A named
    # file is answered with a run of no files in ONE case only: an exclude glob matches it and the excludes are
    # honoured for named files. A named format the plugin declares no language for raises `CheckSetupError` as
    # well.

    # the settings nearest the path, and the lister working under their excludes; which skipped files come back is
    # decided by the settings around each skipped folder
    settings = CheckSettings.load(path)
    lister = FileLister(repo, exclude = settings.exclude)

    # guard: a format the plugin declares no language for cannot be checked as anything
    if named_format is not None and named_format not in lister.languages:
      raise CheckSetupError(UNKNOWN_FORMAT.format(
          option = FORMAT_OPTION, name = named_format, formats = ", ".join(lister.languages),
      ))

    # the files the path gives; a named file's kind comes from its ending, else from the named format
    files = lister.find_all_targets([ path ], honor_excludes = honor_excludes, named_format = named_format,
                                    refuse_named = True)

    # each file is reported from the directory the run works in
    return cls(repo = repo, settings = settings,
               files = [ replace(target, rel = Path(os.path.relpath(target.path, base)).as_posix())
                         for target in files ], single_file = path.is_file())
