"""
Texts the plugin shows to the user, per language, and the language a project speaks.
"""
from __future__ import annotations

from functools import cache
import json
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
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The directory holding one lockit file per language, beside the plugin's `bin/`
_LOCALES_DIR = Path(__file__).resolve().parent.parent / "locales"

# The suffix of a lockit file; its stem is the language code
_LOCALE_SUFFIX = ".json"

# Every lockit file is UTF-8
_ENCODING = "utf-8"

# The plural forms a counted word has in the locale files
_FORM_ONE = "one"
_FORM_FEW = "few"
_FORM_MANY = "many"

# The settings key naming a language, and the section of this plugin that may carry it
_LANGUAGE_KEY = "language"
_PILOT_SECTION = "pilot"
# The section a project keeps its document language in when this plugin names none
_SPEC_SECTION = "spec"
# The core verb that answers the language, with its flags
_RESOLVE_LANGUAGE = "resolve-language"
_SECTION_FLAG = "--section"
_CWD_FLAG = "--cwd"


# ----------------------------------------------------------------------------------------
class Lockit:
  """
  Source of the plugin's user-visible strings per language.

  Answers the text shown to the user for a string key in a requested language, with English as the fallback
  language. Callers format any placeholders themselves.

  Guarantees:
    - Strings are returned verbatim, with placeholders left unformatted.
    - A key that English holds is answered for every language, including a language with no strings of its own.
  """

  # opt: the locale files do not change while the process runs, so each language's file is read once
  @classmethod
  @cache
  def _load_table(cls, lang: str) -> dict[str, str]:
    """
    Load the strings one language holds.

    Args:
      lang: Language code whose strings are loaded.

    Returns:
      The mapping of string key to string; empty when the language has no lockit file.
    """
    path = _LOCALES_DIR / f"{lang}{_LOCALE_SUFFIX}"

    # guard: a language without a file has no strings of its own
    if not path.is_file():
      return {}

    # the file is one flat object of key -> string
    # waiver: the annotated local narrows the `Any` that `json.loads` returns, which mypy refuses to return as is
    table: dict[str, str] = json.loads(path.read_text(encoding = _ENCODING))
    return table


  @classmethod
  def text(cls, key: str, lang: str) -> str:
    """
    Return the string for a key in a language, falling back to English.

    Guarantees:
      - English defines the key set: a key absent from the English file raises `KeyError` naming the key, whatever
        the asked language's file holds.
      - The asked language's own string wins when its file exists and holds the key.
      - A language with no file, or a key its file lacks, gives the English string.
      - The string comes back verbatim, with placeholders unformatted.

    Args:
      key: String key to look up.
      lang: Language code the string is wanted in.

    Returns:
      The string verbatim, with placeholders unformatted.

    Raises:
      KeyError: If English holds no string for the key.
    """

    # Contract:
    # English defines the key set: a key absent from the English file MUST raise `KeyError` naming the key,
    # whatever the asked language's file holds.
    # The asked language's own string MUST win when its file exists and holds the key.
    # A language with no file, or a key its file lacks, MUST give the English string.
    # The string MUST come back verbatim, with placeholders unformatted.

    english = cls._load_table(pilot_keys.LANG_EN)

    # guard: English defines the key set — a key it lacks is refused whatever the asked language holds
    if key not in english:
      raise KeyError(f"lockit key not found: {key}")

    # the asked language's own string wins; a language with no file, or without the key, gives the English one
    return cls._load_table(lang).get(key, english[key])


  @classmethod
  def load_keys(cls) -> list[str]:
    """
    Load every key the lockit answers.

    Returns:
      The keys of the English file, sorted.
    """
    return sorted(cls._load_table(pilot_keys.LANG_EN))


def plural_form(count: int, lang: str) -> str:
  """
  Choose the plural form a count takes in a language.

  Args:
    count: The number the label follows.
    lang: The language code.

  Returns:
    `one`, `few` or `many`.
  """

  # Domain(pilot.requests):
  # # A counter's word agrees with its number
  # A counter shows a number followed by a word, and the word takes the form the language's grammar asks for
  # after that number. English has two forms: one thing, and every other count. Russian has three: the singular
  # form after a number ending in one, unless it ends in eleven; the paucal form after a number ending in two,
  # three or four, unless it ends in twelve, thirteen or fourteen; and the plural form after every other number,
  # zero included.

  # Russian distinguishes three forms by the last one and two digits
  if lang == pilot_keys.LANG_RU:
    # waiver: magic literals 10 / 100 and the digit bounds -- the Russian plural rule's own fixed numbers
    tens, units = count % 100, count % 10
    # waiver: magic literal 11 -- the teen the Russian singular form excludes, a fixed number of the rule
    if units == 1 and tens != 11:
      return _FORM_ONE
    # waiver: magic literals -- the paucal digits two to four and the teens twelve to fourteen of the same rule
    if 2 <= units <= 4 and not 12 <= tens <= 14:
      return _FORM_FEW
    return _FORM_MANY

  # every other language follows English: one thing, and every other count
  return _FORM_ONE if count == 1 else _FORM_MANY


def resolve_repo_language(settings_root: Path) -> str:
  """
  Resolve the language a project's own documents are written in.

  Args:
    settings_root: The directory holding `.claude/lazy.settings.json`.

  Returns:
    The language code; never empty.

  Raises:
    ValueError: When the settings file exists and does not read as a JSON object.
    RuntimeError: When the core plugin's CLI cannot be found, or does not answer.
  """
  # a project that names no language for this plugin keeps the one its spec catalog speaks
  own = pilot_paths.read_section(settings_root, _PILOT_SECTION).get(_LANGUAGE_KEY)
  section = _PILOT_SECTION if own else _SPEC_SECTION
  proc = subprocess.run(
      [ sys.executable, str(pilot_paths.resolve_core_cli(settings_root)), _RESOLVE_LANGUAGE, _SECTION_FLAG, section,
        _CWD_FLAG, str(settings_root) ],
      capture_output = True, text = True, check = False, encoding = _ENCODING, errors = pilot_keys.DECODE_ERRORS,
  )

  # guard: a refused or empty answer names no language, and none is invented in its place
  if proc.returncode != 0 or not proc.stdout.strip():
    raise RuntimeError(f"{_RESOLVE_LANGUAGE} exit={proc.returncode} stdout={proc.stdout!r} stderr={proc.stderr!r}")
  return proc.stdout.strip()
