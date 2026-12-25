"""
Python Code Format checker for Python files.

Check code formatting according to project guidelines:
- Import organization (block order, blank lines, TYPE_CHECKING separation)
- Docstring formatting (line length, section order, formatting rules)
- Other code format guidelines from Documentation Standards
"""

from __future__ import annotations

from typing import NamedTuple

import argparse
import ast
import io
import os
import re
import sys
import tokenize
import tomllib
import unicodedata
from collections import defaultdict
from enum import StrEnum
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
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import py_sources  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Hardcoded exclusions that should never be scanned
HARDCODED_EXCLUDES = ['.venv', '__pycache__']

# Accepted `allowed_languages` names mapped to the unicode script prefixes their letters
# carry in `unicodedata.name` -- a language is admitted by its script, so every latin-written
# language shares one entry and adding a sibling never needs a new row.
LANGUAGE_SCRIPTS = {
  'english':    ('LATIN',),
  'latin':      ('LATIN',),
  'russian':    ('CYRILLIC',),
  'ukrainian':  ('CYRILLIC',),
  'cyrillic':   ('CYRILLIC',),
  'greek':      ('GREEK',),
  'hebrew':     ('HEBREW',),
  'arabic':     ('ARABIC',),
  'chinese':    ('CJK',),
  'japanese':   ('CJK', 'HIRAGANA', 'KATAKANA'),
  'korean':     ('HANGUL',),
}

# Name words that open a letter's unicode name without being its script: the width of a halfwidth or
# fullwidth form, and the class words of a modifier letter.
_WIDTH_FORMS = frozenset({ 'HALFWIDTH', 'FULLWIDTH' })
_MODIFIER_PREFIX = ('MODIFIER', 'LETTER')

# Size words naming a modifier letter as the raised form of a letter rather than a phonetic mark
_MODIFIER_LETTER_FORMS = frozenset({ 'SMALL', 'CAPITAL' })

# The script of a raised letter form that decomposes to no letter -- every such form unicode holds is latin
_MODIFIER_FORM_SCRIPT = 'LATIN'

# Script words a letter's name opens with that stand for a script under another name
_SCRIPT_ALIASES = { 'IDEOGRAPHIC': 'CJK', 'CHINESE': 'CJK', 'HENTAIGANA': 'HIRAGANA' }

# Letters whose unicode name does not open with their script and that are no other letter in another shape:
# each maps to its script, or to an empty string for a mark of no script
_NAMED_LETTER_SCRIPTS = {
  'TURNED CAPITAL F':                    'LATIN',
  'TURNED SMALL F':                      'LATIN',
  'ROMAN NUMERAL REVERSED ONE HUNDRED':  'LATIN',
  'VERTICAL IDEOGRAPHIC ITERATION MARK': 'CJK',
  'OLD CHINESE ITERATION MARK':          'CJK',
  # phonetic and kana repeat marks belong to every script alike, as unicode's common script does
  'CARON':                               '',
  'MASU MARK':                           '',
  'VERTICAL TILDE':                      '',
  'VERTICAL KANA REPEAT MARK':           '',
  'VERTICAL KANA REPEAT WITH VOICED SOUND MARK': '',
  'VERTICAL KANA REPEAT MARK UPPER HALF': '',
  'VERTICAL KANA REPEAT WITH VOICED SOUND MARK UPPER HALF': '',
  'VERTICAL KANA REPEAT MARK LOWER HALF': '',
}

# The joiner of a script word naming a letter shared by two scripts
_SCRIPT_JOINER = '-'

# A path to a `.md` file in prose, optionally followed by a decision-record suffix `#D-NNN`
_SPEC_PATH_RE = re.compile(r'(?<![\w./-])((?:\./)?[\w.-]+(?:/[\w.-]+)*\.md)(?![\w/-])(#D-\d+)?')
# Group of `_SPEC_PATH_RE` holding the path
_SPEC_PATH_GROUP = 1
# Group of `_SPEC_PATH_RE` holding the decision-record suffix, when there is one
_SPEC_RECORD_GROUP = 2
# Marker word of the comment that may link a decision record by its `<path>#D-NNN` token
_DECISION_MARKER = 'Decision:'

# Per-path overrides keyed by a repo-relative glob (`**`, `*`, `?`) or a plain path prefix,
# applied last-match-wins; the consumer's [tool.pcf.overrides] entries merge after these, so
# a project redefines a key to change it. The shipped entry keeps a pytest test file's asserts
# and expected-value literals: under pytest the `assert` is the check itself and a literal is
# the value being checked for.
DEFAULT_OVERRIDES: dict[str, dict[str, bool]] = {
  '**/tests/**/test_*.py': { 'check_assert': False, 'check_magic_literal': False },
}

# Layouts the `init_export_style` setting lists: a package init exports through wildcard imports, or through
# explicit name imports listed in `__all__`.
INIT_EXPORT_WILDCARD = 'wildcard'
INIT_EXPORT_EXPLICIT = 'explicit'
INIT_EXPORT_STYLES = ( INIT_EXPORT_WILDCARD, INIT_EXPORT_EXPLICIT )
# Name of the module attribute listing a package's public names.
_ALL_NAME = '__all__'
# Name a type-only guard tests, bare or as an attribute of the typing module.
_TYPE_CHECKING_NAME = 'TYPE_CHECKING'
# Fields of a compound statement that hold a run of statements, and fields that hold parts carrying such a run
# (the handlers of a `try`, the cases of a `match`).
_BODY_FIELD = 'body'
_BLOCK_FIELDS = ( _BODY_FIELD, 'orelse', 'finalbody' )
_PART_FIELDS = ( 'handlers', 'cases' )

# Default configuration values
DEFAULT_CONFIG = {
  'max_line_length': 117,
  'check_imports': True,
  'check_docstrings': True,
  'check_docstring_content': True,
  'check_line_length': True,
  'check_code_format': True,
  'check_block_comments': True,
  'check_assert': True,
  'check_magic_literal': True,
  'check_language': True,
  # languages whose letters may appear in comments and docstrings; a letter belonging to
  # no listed language is reported. populated from pyproject.toml [tool.pcf]
  # allowed_languages; see LANGUAGE_SCRIPTS for the accepted names.
  'allowed_languages': ['english'],
  # the project's spec directories; a path to a `.md` file under one of them in a comment or a
  # docstring is reported. populated from pyproject.toml [tool.pcf] spec_link_paths; empty means off.
  'spec_link_paths': [],
  # extra docstring-content patterns rejected as banned (substring match, any section).
  # populated from pyproject.toml [tool.pcf] banned_docstring_phrases.
  'banned_docstring_phrases': [],
  # consumer-registered docstring sections, each {name, style, after|before, ref_exempt}.
  # populated from pyproject.toml [tool.pcf] extra_docstring_sections.
  'extra_docstring_sections': [],
  # class attribute names whose declaration exempts a class from `doc-hidden-name` (private labels in Attributes:).
  # populated from pyproject.toml [tool.pcf] d2_exempt_marker_attrs.
  'd2_exempt_marker_attrs': [],
  # private labels allowed in any class's Attributes: section by `doc-hidden-name`.
  # populated from pyproject.toml [tool.pcf] d2_exempt_attr_names.
  'd2_exempt_attr_names': [],
  # private identifiers tolerated in docstring narrative by `doc-hidden-name`.
  # populated from pyproject.toml [tool.pcf] private_name_allowlist.
  'private_name_allowlist': [],
  # extra numeric values never flagged as magic, merged onto the built-in trivial set.
  # populated from pyproject.toml [tool.pcf] allowed_magic_numbers (e.g. angle constants).
  'allowed_magic_numbers': [],
  # extra string values never flagged as magic, merged onto the built-in trivial set.
  # populated from pyproject.toml [tool.pcf] allowed_magic_strings.
  'allowed_magic_strings': [],
  # the consumer's first-party package name driving the project import block and the
  # parent-import check. populated from pyproject.toml [tool.pcf] project_package;
  # empty means autodetect a single top-level package (root or src/), and when neither
  # yields a name both project-import checks are disabled.
  'project_package': '',
  # populated from [tool.pcf] init_export_style: the layouts a package `__init__.py` may export names in, a list
  # drawn from INIT_EXPORT_STYLES or one of them as a string; an absent key or an empty string leaves both layouts
  # legal, while an empty list is reported.
  'init_export_style': '',
  # per-path overrides, see DEFAULT_OVERRIDES
  'overrides': DEFAULT_OVERRIDES,
}



# ----------------------------------------------------------------------------------------
class CheckId(StrEnum):
  """
  Names of the checks that raise findings.

  Each finding carries the name of the check that raised it, and a report prints that name in brackets
  before the message. The names live here and nowhere else.

  Attributes:
    LINE_LENGTH: Line longer than the configured limit, in code, comment or docstring.
    INDENT: Leading whitespace that is not a two-space step.
    LANGUAGE: Letter of no allowed language in a comment or a docstring.
    SPEC_LINK: Path to a spec file in a comment or a docstring.
    BLOCK_COMMENT: Code block that does not open with a purpose comment.
    MARKER_CLAUSE: Malformed marker clause, Contract or Domain block body, or block-marker boundary.
    CACHE_MARKER: Cache decorator without its `opt:` clause.
    IMPORT_ORDER: Import block out of its rank.
    IMPORT_FORM: Import written in a banned form.
    IMPORT_GAP: Wrong blank-line count around or inside the imports.
    IMPORT_LAYOUT: Multi-name project import not in the parenthesised multi-line layout.
    IMPORT_HEADER: Mandatory future import or type-checking block missing or misplaced.
    MAGIC_LITERAL: Literal that belongs in a named constant, or a name reference that resolves to nothing.
    SILENT_CATCH: Broad exception handler that only passes.
    SUPPRESSION: Checker-suppression comment without a waiver.
    SEPARATOR_LINE: Separator line of the wrong width.
    COMMENT_MARKUP: Double backticks instead of single ones.
    TYPE_CAST: `typing.cast()` call.
    TYPE_BAN: Bare `type` or an `Any` that erodes the type check.
    ASSERT: Production `assert` statement.
    DOC_DELIMITERS: Docstring text sharing a line with its triple quotes.
    DOC_RETURNS: Returned value with no Returns or Yields section.
    DOC_BANNED_PHRASE: Project-banned phrase in a docstring.
    DOC_MARKER: Comment marker inside a docstring.
    DOC_HIDDEN_NAME: Private name in a docstring that a caller reads.
    DOC_SECTION_ORDER: Docstring sections out of their rank.
    DOC_SECTION_FORMAT: Docstring section in the wrong list style.
    DOC_BLANK_LINES: Docstring section with no empty line before it.
    DOC_NARRATION: Docstring narrating implementation steps.
    DOC_ACCESSOR: Property docstring with a section a property never carries.
    ARG_SPACING: Named-argument `=` spacing; the check exists but is not run.
    BLANK_LINE_GAP: Blank lines between methods; the check exists but is not run.
    DOC_SUMMARY: Summary chaining implementation steps; the check exists but is not run.
  """
  # A line longer than the configured limit, code, comment and docstring alike
  LINE_LENGTH = 'line-length'
  # Leading whitespace that is not a two-space step
  INDENT = 'indent'
  # A letter of no allowed language in a comment or a docstring
  LANGUAGE = 'language'
  # A path to a spec file in a comment or a docstring
  SPEC_LINK = 'spec-link'
  # A code block that does not open with a purpose comment
  BLOCK_COMMENT = 'block-comment'
  # A marker clause, a Contract or Domain block body, or a block-marker boundary that is malformed
  MARKER_CLAUSE = 'marker-clause'
  # A cache decorator without its `opt:` clause
  CACHE_MARKER = 'cache-marker'
  # An import block out of its rank
  IMPORT_ORDER = 'import-order'
  # An import written in a banned form
  IMPORT_FORM = 'import-form'
  # A wrong blank-line count around or inside the imports
  IMPORT_GAP = 'import-gap'
  # A multi-name project import not in the parenthesised multi-line layout
  IMPORT_LAYOUT = 'import-layout'
  # The mandatory future import or type-checking block missing or misplaced
  IMPORT_HEADER = 'import-header'
  # A literal that belongs in a named constant, or a name reference that resolves to nothing
  MAGIC_LITERAL = 'magic-literal'
  # A broad exception handler that only passes
  SILENT_CATCH = 'silent-catch'
  # A checker-suppression comment without a waiver
  SUPPRESSION = 'suppression'
  # A separator line of the wrong width
  SEPARATOR_LINE = 'separator-line'
  # Double backticks instead of single ones
  COMMENT_MARKUP = 'comment-markup'
  # A `typing.cast()` call
  TYPE_CAST = 'type-cast'
  # A bare `type` or an `Any` that erodes the type check
  TYPE_BAN = 'type-ban'
  # A production `assert` statement
  ASSERT = 'assert'
  # Docstring text sharing a line with its triple quotes
  DOC_DELIMITERS = 'doc-delimiters'
  # A returned value with no Returns or Yields section
  DOC_RETURNS = 'doc-returns'
  # A project-banned phrase in a docstring
  DOC_BANNED_PHRASE = 'doc-banned-phrase'
  # A comment marker inside a docstring
  DOC_MARKER = 'doc-marker'
  # A private name in a docstring that a caller reads
  DOC_HIDDEN_NAME = 'doc-hidden-name'
  # Docstring sections out of their rank
  DOC_SECTION_ORDER = 'doc-section-order'
  # A docstring section in the wrong list style
  DOC_SECTION_FORMAT = 'doc-section-format'
  # A docstring section with no empty line before it
  DOC_BLANK_LINES = 'doc-blank-lines'
  # A docstring narrating implementation steps
  DOC_NARRATION = 'doc-narration'
  # A property docstring with a section a property never carries
  DOC_ACCESSOR = 'doc-accessor'
  # Named-argument `=` spacing; the check is not run
  ARG_SPACING = 'arg-spacing'
  # Blank lines between methods; the check is not run
  BLANK_LINE_GAP = 'blank-line-gap'
  # A summary chaining implementation steps; the check is not run
  DOC_SUMMARY = 'doc-summary'



# ----------------------------------------------------------------------------------------
class Finding(NamedTuple):
  """
  One issue a check found in a source file.

  Attributes:
    line: 1-based source line the finding names.
    check: Check that raised the finding.
    message: Description of what is wrong.
  """
  # 1-based line the finding names
  line: int
  # Check that raised the finding
  check: CheckId
  # What is wrong
  message: str


# Line one finding prints as: the reported path, the line, the check in brackets and what is wrong
FINDING_LINE = '{path}:{line}: note: [{check}] {message}'

# Summary line closing a run with no finding, and closing a run with findings
CLEAN_SUMMARY = 'Success: no issues found in {checked} {files}'
FINDINGS_SUMMARY = 'Found {count} {issues} in {dirty} of {checked} {files}'

# Singular and plural of the nouns the summary line counts
ISSUE_NOUNS = ( 'issue', 'issues' )
FILE_NOUNS = ( 'source file', 'source files' )

# Type alias for a suggestion map
SuggestionsMap = dict[str, list[Finding]]

# Type alias for the AST nodes that can carry a docstring
DocstringHostNode = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef

# Known third-party packages (common ones in this project)
THIRD_PARTY_PACKAGES = frozenset({
  'numpy', 'np', 'torch', 'pandas', 'pd', 'requests', 'flask', 'fastapi',
  'pydantic', 'pytest', 'hypothesis', 'google', 'firebase_admin', 'openai',
  'anthropic', 'PIL', 'cv2', 'scipy', 'sklearn', 'tensorflow', 'keras',
  'matplotlib', 'seaborn', 'yaml', 'json5', 'toml', 'dotenv', 'uvicorn',
  'starlette', 'httpx', 'aiohttp', 'asyncio', 'celery', 'redis', 'sqlalchemy',
  'alembic', 'boto3', 'botocore', 'paramiko', 'cryptography', 'jwt', 'bcrypt',
  'passlib', 'email_validator', 'phonenumbers', 'pytz', 'dateutil', 'arrow',
  'slack_sdk', 'twilio', 'stripe', 'sendgrid', 'mailchimp',
})

# Standard library modules (Python 3.12)
# noinspection SpellCheckingInspection
STDLIB_MODULES = frozenset({
  'abc', 'argparse', 'array', 'ast', 'asyncio', 'atexit', 'base64', 'bisect',
  'builtins', 'calendar', 'cmath', 'codecs', 'collections', 'colorsys',
  'concurrent', 'configparser', 'contextlib', 'copy', 'csv', 'ctypes',
  'dataclasses', 'datetime', 'decimal', 'difflib', 'dis', 'email', 'enum',
  'errno', 'faulthandler', 'fcntl', 'filecmp', 'fileinput', 'fnmatch', 'fractions',
  'ftplib', 'functools', 'gc', 'getopt', 'getpass', 'gettext', 'glob',
  'graphlib', 'gzip', 'hashlib', 'heapq', 'hmac', 'html', 'http', 'imaplib',
  'importlib', 'inspect', 'io', 'ipaddress', 'itertools', 'json', 'keyword',
  'linecache', 'locale', 'logging', 'lzma', 'mailbox', 'math', 'mimetypes',
  'mmap', 'multiprocessing', 'netrc', 'numbers', 'operator', 'os', 'pathlib',
  'pdb', 'pickle', 'pkgutil', 'platform', 'plistlib', 'poplib', 'posixpath',
  'pprint', 'profile', 'pstats', 'pty', 'pwd', 'py_compile', 'pyclbr',
  'queue', 'quopri', 'random', 're', 'readline', 'reprlib', 'rlcompleter',
  'runpy', 'sched', 'secrets', 'select', 'selectors', 'shelve', 'shlex',
  'shutil', 'signal', 'site', 'smtpd', 'smtplib', 'sndhdr', 'socket',
  'socketserver', 'sqlite3', 'ssl', 'stat', 'statistics', 'string', 'stringprep',
  'struct', 'subprocess', 'sunau', 'symtable', 'sys', 'sysconfig', 'syslog',
  'tabnanny', 'tarfile', 'telnetlib', 'tempfile', 'termios', 'test', 'textwrap',
  'threading', 'time', 'timeit', 'tkinter', 'token', 'tokenize', 'tomllib',
  'trace', 'traceback', 'tracemalloc', 'tty', 'turtle', 'turtledemo', 'types',
  'typing', 'unicodedata', 'unittest', 'urllib', 'uu', 'uuid', 'venv',
  'warnings', 'wave', 'weakref', 'webbrowser', 'winreg', 'winsound', 'wsgiref',
  'xdrlib', 'xml', 'xmlrpc', 'zipapp', 'zipfile', 'zipimport', 'zlib',
  '_thread', '__future__',
})

# Regex matching any error-suppression directive (used to distinguish suppression
# comments from plain justification comments).  PyCharm `# noinspection` directives
# are included, so they are not mistaken for justifications, but they are never
# flagged as forbidden suppressions.
SUPPRESSION_RE = re.compile(
  r'#\s*(?:type:\s*ignore|noqa|pylint:\s*disable(?:-next)?|noinspection)\b[^\n#]*'
)

# Regex matching a waiver comment with non-empty explanation text
WAIVER_RE = re.compile(r'#\s*waiver:\s*\S')

# Regex matching an `opt:`, `limit:`, or `Decision:` marker whose colon ends the line,
# i.e. carries no clause
EMPTY_MARKER_CLAUSE_RE = re.compile(r'#\s*(opt|limit|Decision):\s*$')

# Regex matching an `opt:` marker that carries a clause
OPT_MARKER_RE = re.compile(r'#\s*opt:\s*\S')

# `functools` decorators that turn a definition into a cache; each must carry an `opt:`
CACHE_DECORATORS = frozenset({ 'cache', 'lru_cache', 'cached_property' })

# Regex matching a bare `# Contract:` marker line (canon: no text after the colon)
CONTRACT_MARKER_RE = re.compile(r'#\s*Contract:\s*$')

# Regex matching the opening line of a block marker (`Domain(…):`, a bare `Contract:`,
# `Decision:`) -- the Capitalized family that owns a standalone block. `Contract:` with
# text after the colon is prose referencing a contract, not the marker itself.
BLOCK_MARKER_RE = re.compile(r'#\s*(Domain\s*\(|Contract:\s*$|Decision:)')

# Decision: the unfiled check matches one literal, never the dictionary — the checker
# stays overlay-independent; reading `domain-groups.md` here would couple every pcf run
# to a consumer file that is free to be absent

# Regex matching a Domain block filed under the reserved `unfiled` group
UNFILED_DOMAIN_RE = re.compile(r'#\s*Domain\s*\(\s*unfiled\s*\)')

# Regex matching a TMP marker comment (with or without colon)
TMP_RE = re.compile(r'#\s*TMP\b')

# Regex matching a tooling-directive comment that never counts as a block's purpose comment
DIRECTIVE_COMMENT_RE = re.compile(
  r'^#\s*(?:waiver:|noinspection\b|type:|noqa\b|pylint:|fmt:)'
)


# Exception class names whose handlers count as broad catches
_BROAD_EXCEPTION_NAMES = {"Exception", "BaseException"}

# Valid docstring section names and their expected order
DOCSTRING_SECTIONS_ORDER = [
  'Responsibilities',
  'Guarantees',
  'Subclassing',
  'Overriding',
  'Notes',
  'Type Parameters',
  'Attributes',
  'Args',
  'Returns',
  'Yields',
  'Raises',
]

# Sections that must use bulleted lists
BULLETED_SECTIONS = {
  'Responsibilities', 'Guarantees', 'Subclassing', 'Overriding', 'Notes',
}

# Sections that must use definition lists (name: description)
DEFINITION_SECTIONS = {'Type Parameters', 'Attributes', 'Args', 'Raises'}

# Sections that must use plain indented text
PLAIN_SECTIONS = {'Returns', 'Yields'}


# Regex: marker tags forbidden inside docstring text (`doc-marker`).
# these belong in code comments, never in docstring bodies.
_DOCSTRING_MARKERS_RE = re.compile(r'\b(TODO|TMP|DBG|ref|opt|guard|limit|Domain\s*\([^)]*\)):')

# Regex: imperative summary with 3+ comma-separated clauses joined by ", and " (`doc-summary`).
# matches forms like "Enter X, install Y, and render Z."
_COMMA_CHAINED_SUMMARY_RE = re.compile(
  r'^[A-Z]\w+\s+[^.,]+,\s+[^.,]+,\s+and\s+[^.,]+\.\s*$'
)

# Regex: leading-underscore identifier referenced in narrative text (`doc-hidden-name`).
# excludes dunders like __init__ and standalone underscore.
_PRIVATE_NAME_RE = re.compile(r'(?<![\w_])(_[a-z]\w*)\b')

# Sections where private-name narrative references (`doc-hidden-name`) are tolerated:
# Subclassing/Overriding target subclass authors who legitimately need private hooks;
# Notes/Type Parameters/Args/Returns/Raises/Attributes either describe
# advanced detail or are checked by other rules (`doc-hidden-name`).
_D9_SKIP_SECTIONS = frozenset({
  'Subclassing', 'Overriding', 'Notes', 'Type Parameters',
  'Args', 'Raises', 'Attributes',
})

# Receiver names through which a class's own method reaches a D2-exempt marker attribute.
_D2_MARKER_OWNER_NAMES = frozenset({ 'cls', 'self' })

# Container method names whose call on a D2-exempt marker attribute counts as mutating it.
_D2_MARKER_MUTATING_METHODS = frozenset({
  'add', 'append', 'update', 'setdefault', 'pop', 'remove', 'discard', 'clear', 'extend', 'insert',
})

# Connecting prepositions that turn a comma-list into criteria/scope rather than steps (`doc-summary`).
_D6_LIST_PREPOSITIONS = frozenset({
  'for', 'by', 'with', 'using', 'from', 'to', 'over',
  'as', 'into', 'across', 'on', 'against', 'about', 'of',
})

# Logger/warning method names (last attribute of the call's func).
_LOGGER_METHOD_NAMES = frozenset({
  'debug', 'info', 'warning', 'error', 'critical', 'exception', 'log', 'warn',
})

# Built-in call names whose string arguments are messages, not magic values.
# note: `print` is intentionally NOT included -- bare prints should surface during cleanup.
_MESSAGE_CALL_NAMES = frozenset({
  'warn', 'filterwarnings',
})

# Regex functions that accept a pattern string as the first argument.
_REGEX_FUNC_NAMES = frozenset({
  'compile', 'match', 'search', 'sub', 'subn', 'findall', 'finditer', 'split', 'fullmatch',
})

# Functions whose first positional string is a type/class name, not a value.
_NAME_ARG_CALL_NAMES = frozenset({
  'TypeVar', 'NewType', 'ParamSpec', 'TypeVarTuple', 'TypeAliasType',
  'NamedTuple', 'TypedDict', 'Enum', 'IntEnum', 'StrEnum', 'ReprEnum', 'Flag', 'IntFlag',
  'namedtuple', 'ContextVar', 'make_dataclass', 'new_class',
  # project-level dynamic enum builder: FooInit.build_field_names_enum('FooType')
  'build_field_names_enum',
})

# Dataclass-style field constructors whose `default`/`default_factory` kwarg is data, not magic.
_FIELD_CALL_NAMES = frozenset({
  'field', 'Field',
})

# Filesystem path constructors.
_PATH_CTOR_NAMES = frozenset({
  'Path', 'PurePath', 'PurePosixPath', 'PureWindowsPath', 'PosixPath', 'WindowsPath',
})

# Builtins that take an attribute name as their second argument.
_ATTR_NAME_BUILTINS = frozenset({
  'getattr', 'setattr', 'hasattr', 'delattr',
})

# File-open call names whose mode (2nd positional) and encoding/mode kwargs are standard constants.
# includes stdlib archive/compressed-file constructors whose `mode` kwarg semantics match `open`.
_OPEN_CALL_NAMES = frozenset({
  'open', 'GzipFile', 'BZ2File', 'LZMAFile', 'ZipFile', 'TarFile',
})

# Keyword-argument names exempted on file-open calls.
_OPEN_EXEMPT_KWARGS = frozenset({ 'mode', 'encoding' })

# URL scheme prefixes whose lines are exempt from the line-length check.
# noinspection HttpUrlsUsage
_URL_SCHEMES = frozenset({ 'http://', 'https://', 'file://' })

# Special string tokens exempt as the sole positional of `float(...)`.
_FLOAT_TOKEN_STRINGS = frozenset({ 'inf', '-inf', '+inf', 'nan', '-nan', 'Infinity', 'NaN' })

# Env-var boolean idiom tokens -- POSIX/shell convention, not domain values.
_ENV_BOOL_STRINGS = frozenset({ '0', '1', 'true', 'false', 'yes', 'no', 'on', 'off' })

# Env-read call tails whose literal `'0'`/`'1'`-style defaults/comparators are shell-conventional.
_ENV_READ_CALL_TAILS = frozenset({ 'getenv' })

# Base-class names that mark an enum class body.
_ENUM_BASE_NAMES = frozenset({
  'Enum', 'IntEnum', 'StrEnum', 'Flag', 'IntFlag', 'ReprEnum',
  'CoreEnum', 'CoreIntEnum', 'CoreStrEnum', 'CoreFlag', 'CoreIntFlag',
})

# Numeric values that are never flagged as magic (powers of two and their reciprocals).
_TRIVIAL_NUMBERS: frozenset[float] = frozenset({ -1, 0, 0.25, 0.5, 1, 2, 4 })

# Chars that identify a string as a format placeholder template.
_FORMAT_PLACEHOLDER_CHARS = ('{', '}', '%')

# Regex: string consists only of non-word characters (whitespace/punctuation).
_PUNCT_ONLY_RE = re.compile(r'^[^\w]+$')

# String values that are never flagged as magic (universal Python repr / YAML / display idioms).
# - '_', '__'        : underscore markers and separators
# - 'None'           : literal Python repr of `None`, used in display formatters
# - 'set()'          : literal Python repr of an empty set, used in display formatters
# - 'null'           : YAML/JSON null token, used by serializers
_TRIVIAL_STRINGS = frozenset({ '_', '__', 'None', 'set()', 'null' })

# Maximum length of a literal value shown in the issue message.
_MAX_LITERAL_DISPLAY_LEN = 40

# Call-function names that introspect membership (used with `'X' in vars(obj)` / `'X' in dir(obj)`).
_MEMBER_LIST_CALL_NAMES = frozenset({ 'vars', 'dir' })

# Method names whose first positional string arg is a field/attribute name that must
# resolve to a project identifier (e.g. `db.field_filter('_store_mode', '==', value)`).
_FIELD_NAME_METHOD_NAMES = frozenset({ 'field_filter' })

# Regex matching a Python identifier token (used to split forward-reference strings into names).
_IDENT_TOKEN_RE = re.compile(r'\b[_A-Za-z][_A-Za-z0-9]*\b')

# Identifier tokens that are Python keywords/builtins and never need project-index lookup.
_SKIP_TOKEN_NAMES = frozenset({ 'None', 'True', 'False', 'Any', 'Optional', 'Union', 'Literal' })

# Cache of project-wide identifier sets, keyed by project root.
# opt: memoised per root -- the project's files do not change during one run
# waiver: module-level memo — one analyzer is built per file, so a per-instance cache would rescan the tree per file
_PROJECT_IDENTIFIERS_CACHE: dict[str, frozenset[str]] = {}

# Waiver tag that lets external callers of a definition inline its literals
_CALLERS_WAIVER_TAG: str = 'pcf-external-callers-may-inline-literals'

# Strict tag form: standalone `#` comment line, `-- ` separator, non-empty reason.
_CALLERS_WAIVER_STRICT_RE: re.Pattern[str] = re.compile(
  r'^\s*#\s*waiver:\s*pcf-external-callers-may-inline-literals\s*--\s*(\S.*)$'
)
# Lenient detection: any line mentioning the tag (used to flag malformed/misplaced tags).
_CALLERS_WAIVER_ANY_RE: re.Pattern[str] = re.compile(
  r'#\s*waiver:\s*pcf-external-callers-may-inline-literals\b'
)

# Project-wide cache of callable tail names whose bodies carry a valid callers-waiver.
# opt: memoised per root -- the tree does not change during one run
# waiver: module-level memo — one analyzer is built per file, so a per-instance cache would rescan the tree per file
_WAIVERED_TAILS_CACHE: dict[str, frozenset[str]] = {}

# Project-wide cache of class names whose bodies carry a valid class-scope callers-waiver.
# opt: memoised per root -- the tree does not change during one run
# waiver: module-level memo — one analyzer is built per file, so a per-instance cache would rescan the tree per file
_WAIVERED_CLASSES_CACHE: dict[str, frozenset[str]] = {}

# The last analysed file's line-to-statement-start map, keyed by the content of its line list.
# opt: one parse per file -- content-keyed, so a mutated line list re-parses; costs one tuple build/compare per call;
# valid while no caller mutates the returned map, which is shared with the cache
# waiver: `_has_waiver` is a module function called by ~15 analyzers and tests directly; moving the cache onto an
# analyzer instance would change its signature at every call site
_STATEMENT_STARTS_CACHE: list[tuple[tuple[str, ...], dict[int, int]]] = []

# Statement fields holding nested statement bodies rather than the statement's own header
_STATEMENT_BODY_FIELDS: tuple[str, ...] = ( 'body', 'orelse', 'finalbody', 'handlers', 'cases' )

# Finding reported when no blank line separates the TYPE_CHECKING import from the import block above it
TC_MISSING_BLANK_MSG = "missing blank line before TYPE_CHECKING import block"

# Finding reported when more than one blank line precedes the TYPE_CHECKING import; `{count}` is the blank run
TC_TOO_MANY_BLANKS_MSG = "too many blank lines ({count}) before TYPE_CHECKING import block (expected 1)"

# The one character that ends a source line once the file is read with universal newlines
LINE_END = '\n'


def split_source_lines(source: str) -> list[str]:
  """
  Split source text into the lines Python's tokenizer counts.

  Gives every check the line numbering the interpreter and the editor show, so a finding reported by pcf, by the
  project-wide waiver scans and by `toi` stands on the same line.

  Notes:
    - A Unicode line or paragraph separator, the next-line control, the vertical tab, the form feed and the file,
      group and record separators inside a line do not end it.

  Args:
    source: Source text read with universal newlines.

  Returns:
    The lines of `source` without their line ends, one per tokenizer line; a final line end adds no empty last line.
  """

  # Domain(pytool.code-discipline):
  # # Source lines as the tokenizer counts them
  # A line of Python source ends only where the language ends one: at a line feed, a carriage return, or the two
  # together. Other characters that some text tools treat as line breaks - the Unicode line and paragraph
  # separators, the next-line control, the vertical tab, the form feed and the file, group and record separators -
  # stay inside the line that holds them, for example inside a string literal. Every line number a check reports
  # is counted this way, so a finding stands on the line the interpreter and the editor show.

  # the file was read with universal newlines, so a line feed is the only line end left in the text
  lines = source.split(LINE_END)

  # a final line end closes the last line rather than opening an empty one
  if lines and not lines[-1]:
    lines.pop()
  return lines


def _scripts_for_languages(languages: list[str]) -> set[str]:
  """
  Resolve configured language names to the unicode script prefixes they admit.

  An unknown name contributes nothing and is reported by the caller's own finding, so a typo
  narrows the check rather than silently widening it.

  Args:
    languages: language names as written in `[tool.pcf] allowed_languages`.

  Returns:
    Script prefixes admitted by the named languages; empty when none of them is known.
  """
  scripts: set[str] = set()
  for name in languages:
    scripts.update(LANGUAGE_SCRIPTS.get(name.strip().lower(), ()))
  return scripts


def _parse_letter_scripts(char: str) -> tuple[str, tuple[str, ...]]:
  """
  Parse the scripts a letter is written in from its unicode name and decomposition.

  Args:
    char: letter to parse.

  Returns:
    The script word reported for the letter, and every script it stands for; both empty for a letter of no
    script (no name, or a phonetic modifier mark).
  """

  # Domain(pytool.code-discipline):
  # # The writing system of a letter
  # A letter belongs to the writing system its unicode name opens with. A letter that is another letter
  # in another shape -- raised, lowered, narrow, wide, in a mathematical font, or a sign standing for a
  # letter -- belongs to the system of that letter. A letter shared by two systems, such as the mark
  # that lengthens a sound in both kana, belongs to each of them. An ideographic mark, such as the sign
  # that repeats the ideograph before it, belongs to the ideographs. A raised small or capital form with
  # no letter behind it is Latin; any other modifier letter is a phonetic mark (a prime, a stroke, an
  # accent) and belongs to no system, like punctuation. So does a mark unicode gives to every system
  # alike, such as the caron or the vertical kana repeat mark.

  # a letter whose name hides its script carries it in the table
  name = unicodedata.name(char, '')
  if name in _NAMED_LETTER_SCRIPTS:
    script = _NAMED_LETTER_SCRIPTS[name]
    return (script, (script,)) if script else ('', ())

  # a letter in another shape is read as the one letter it decomposes to
  base = [ part for part in unicodedata.decomposition(char).split() if not part.startswith('<') ]
  if len(base) == 1 and unicodedata.category(chr(int(base[0], 16))).startswith('L'):
    return _parse_letter_scripts(chr(int(base[0], 16)))

  # the width of a form is no script, so the script is the word after it
  words = name.split()
  if words and words[0] in _WIDTH_FORMS:
    words = words[1:]

  # a modifier letter with no letter behind it is a latin form when its name gives a size, else a mark
  if tuple(words[:len(_MODIFIER_PREFIX)]) == _MODIFIER_PREFIX:
    if set(words[len(_MODIFIER_PREFIX):]) & _MODIFIER_LETTER_FORMS:
      return _MODIFIER_FORM_SCRIPT, (_MODIFIER_FORM_SCRIPT,)
    return '', ()

  # guard: a letter with no name has no script to judge
  if not words:
    return '', ()

  # the first name word is the script; a hyphenated one names each script the letter is shared by
  return words[0], tuple(_SCRIPT_ALIASES.get(part, part) for part in words[0].split(_SCRIPT_JOINER))


def read_tool_section(pyproject_path: Path, tool: str) -> dict | None:
  """
  Read one checker's own settings table from a project's `pyproject.toml`.

  Guarantees:
    - A file that cannot be used never raises; the result is `None`, and exactly then one line on stderr names the
      file and the reason.
    - A usable file with no table for the checker gives an empty dict, never `None`.

  Args:
    pyproject_path: the `pyproject.toml` to read.
    tool: name of the checker whose `[tool.<name>]` table is wanted.

  Returns:
    The checker's table, empty when the file has none; `None` when the file cannot be used, that is unreadable,
    not valid TOML, or holding something other than a table where the checker's settings belong.
  """

  # Contract:
  # A `pyproject.toml` that cannot be used NEVER raises. The result is `None`, and exactly then one line on stderr
  # names the file and the reason.

  # Contract:
  # A usable `pyproject.toml` that holds no table for the checker yields an empty dict and NEVER `None`.

  # the whole manifest is parsed because tomllib offers no partial read
  try:
    with open(pyproject_path, 'rb') as handle:
      tools = tomllib.load(handle).get('tool', {})
    section = tools.get(tool, {}) if isinstance(tools, dict) else None
  except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
    print(f'[!] {tool}: {pyproject_path} cannot be read, defaults are used: {error}', file = sys.stderr)
    return None

  # guard: `tool` or the checker's own entry is no table — there are no settings to take from it
  if not isinstance(section, dict):
    print(f'[!] {tool}: {pyproject_path} has no usable [tool.{tool}] table, defaults are used', file = sys.stderr)
    return None

  # the checker's own settings as the project wrote them
  return section


def load_config(start_path: str | None = None) -> dict:
  """
  Load configuration from pyproject.toml.

  Search for pyproject.toml starting from the given path and moving up to parent directories, never above the
  root of the checkout the path sits in; outside git the search climbs to the filesystem root.

  Guarantees:
    - A `pyproject.toml` that cannot be used never raises; the defaults stand.

  Notes:
    - Prints one line on stderr that names the file and the reason when the found `pyproject.toml` cannot be used.

  Args:
    start_path: starting a directory path to search for pyproject.toml.

  Returns:
    Configuration dictionary with default values overridden by pyproject.toml settings; the defaults alone when
    no `pyproject.toml` is found or the found one cannot be used.
  """

  # Contract:
  # A `pyproject.toml` that cannot be used NEVER raises; the defaults stand.

  # start from the defaults so a settings file overrides only the keys it names
  config: dict = DEFAULT_CONFIG.copy()

  # guard: no starting path given, fall back to the working directory
  if start_path is None:
    start_path = os.getcwd()

  # the nearest pyproject.toml from the start up to the checkout root, so a nested source dir still finds the
  # project config and a nested subproject keeps its own
  found = python_locator.find_nearest_dir(Path(start_path), 'pyproject.toml')
  pyproject_path = found / 'pyproject.toml' if found is not None else None

  # the project's own settings; a file that cannot be used is reported once and must not stop the check, so the
  # defaults stand
  pcf_config = read_tool_section(pyproject_path, 'pcf') if pyproject_path else None

  # guard: no project settings to merge — the defaults are the configuration
  if pyproject_path is None or pcf_config is None:
    return config

  # the project's settings replace the defaults key by key
  config.update(pcf_config)

  # the shipped overrides stay unless the consumer redefines the same key; consumer entries
  # come last so they win on an overlapping path
  consumer_overrides = pcf_config.get('overrides', {})
  config['overrides'] = {
    **DEFAULT_OVERRIDES,
    **(consumer_overrides if isinstance(consumer_overrides, dict) else {}),
  }
  config['_project_root'] = str(pyproject_path.parent)

  # hand back the merged config so callers never see a partially-populated dict
  return config


def glob_to_regex(pattern: str) -> re.Pattern[str]:
  """
  Compile a path glob into a regex over a posix repo-relative path.

  Args:
    pattern: glob where `**` spans any run of segments, `*` and `?` stay within one segment.

  Returns:
    Compiled regex to full-match the path against.
  """
  # `**/` also matches an empty run, so `**/tests/**/*.py` covers a top-level `tests/` directory
  pieces: list[str] = []
  for token in re.split(r'(\*\*/|\*\*|\*|\?)', pattern):
    if token == '**/':
      pieces.append('(?:.*/)?')
    elif token == '**':
      pieces.append('.*')
    elif token == '*':
      pieces.append('[^/]*')
    elif token == '?':
      pieces.append('[^/]')
    else:
      pieces.append(re.escape(token))
  return re.compile(''.join(pieces))


def is_override_match(rel_path: str, pattern: str) -> bool:
  """
  Tell whether an override key covers a repo-relative posix path.

  Args:
    rel_path: posix path of the file relative to the project root.
    pattern: override key, a glob or a plain path prefix.

  Returns:
    `True` when the key covers the path.
  """
  # a key without glob characters is a prefix naming a directory or file and everything below
  if not any(char in pattern for char in '*?'):
    prefix = pattern.rstrip('/')
    return rel_path == prefix or rel_path.startswith(prefix + '/')

  # a glob must cover the whole path, never a prefix of it
  return glob_to_regex(pattern).fullmatch(rel_path) is not None


def resolve_config_for_file(base_config: dict,
                            file_path: str,
                            project_root: str) -> dict:
  """
  Resolve the effective config for a file by applying per-path overrides.

  Args:
    base_config: base configuration dictionary from `load_config`.
    file_path: absolute path to the file being analyzed.
    project_root: absolute path to the project root directory.

  Returns:
    Configuration dictionary with matching overrides applied, last match winning.
  """
  overrides = base_config.get('overrides', {})

  # guard: no overrides configured
  if not overrides:
    return base_config

  # override keys are authored repo-relative and posix, so the file must be expressed the same way
  rel_path = Path(os.path.relpath(file_path, project_root)).as_posix()

  # start with base config excluding the overrides key
  effective = { key: val for key, val in base_config.items() if key != 'overrides' }

  # apply matching overrides (last-match-wins)
  for pattern, override_values in overrides.items():
    if is_override_match(rel_path, pattern):
      effective.update(override_values)

  # the merged result replaces the base config for this one file only
  return effective


def detect_project_package(project_root: str) -> str:
  """
  Autodetect the consumer's first-party package name from the project layout.

  Scans the project root and its `src/` directory for top-level packages (directories
  carrying an `__init__.py`), skipping hidden directories, virtualenvs, and test trees.

  Args:
    project_root: absolute path to the directory holding pyproject.toml.

  Returns:
    The single detected package name, or an empty string when zero or several candidates
    exist — an ambiguous layout must not silently pick a winner.
  """
  candidates: list[str] = []

  # the two conventional homes of a first-party package: the root itself and src/
  for base in (project_root, os.path.join(project_root, 'src')):
    # guard: a base directory that does not exist holds no package
    if not os.path.isdir(base):
      continue
    for entry in sorted(os.listdir(base)):
      # hidden dirs, venvs, caches, and test trees are never the package
      if entry.startswith('.') or entry in HARDCODED_EXCLUDES or entry == 'tests':
        continue
      if os.path.isfile(os.path.join(base, entry, '__init__.py')):
        candidates.append(entry)

  # exactly one candidate is an unambiguous first-party package; anything else disables
  return candidates[0] if len(candidates) == 1 else ''


def resolve_project_package(config: dict) -> str:
  """
  Resolve the effective first-party package name from config or layout autodetection.

  Args:
    config: configuration dictionary from `load_config`.

  Returns:
    The configured `project_package` when set, else the autodetected package name, else
    an empty string (project-import checks disabled).
  """

  # Domain(pytool.import-discipline):
  # # First-party package resolution
  # A consumer's own package name drives which imports classify as project imports rather
  # than third-party ones, and it is resolved by a strict precedence: an explicit
  # configuration value always wins outright. Absent that, the project root is scanned for
  # a single top-level directory carrying an `__init__.py`, looked for at the root itself
  # and under a `src/` directory, skipping hidden directories, virtualenvs, caches, and
  # test trees. Finding exactly one candidate resolves it; finding zero or more than one
  # leaves the name empty, which turns off project-import classification and the
  # parent-module-import check entirely rather than guessing at an ambiguous layout.

  configured = config.get('project_package', '')

  # an explicit config value always wins over autodetection
  if isinstance(configured, str) and configured:
    return configured
  root = config.get('_project_root', '')
  return detect_project_package(root) if root else ''


def _is_broad_except_handler(handler_type: ast.expr | None) -> bool:
  """
  Determine whether an except-handler clause catches `Exception` / `BaseException` / bare-except.

  Bare `except:` clauses have `handler_type is None`; `except Exception` / `except BaseException`
  are `ast.Name` nodes; `except (Exception, ValueError)` is an `ast.Tuple` whose elements include
  at least one broad name. Any of these is "broad" for the silent-swallow check.

  Args:
    handler_type: The `type` attribute of an `ast.ExceptHandler` — `None` for bare-except,
      an `ast.Name` for a single class, or an `ast.Tuple` for a multi-class clause.

  Returns:
    `True` when the handler catches `Exception` or `BaseException` (or is bare-except);
    `False` for narrower clauses such as `except OSError`.
  """
  # a bare except catches everything by definition
  if handler_type is None:
    return True
  if isinstance(handler_type, ast.Name):
    return handler_type.id in _BROAD_EXCEPTION_NAMES
  if isinstance(handler_type, ast.Tuple):
    return any(
        isinstance(element, ast.Name) and element.id in _BROAD_EXCEPTION_NAMES
        for element in handler_type.elts
    )
  return False


def _is_silent_except_body(body: list[ast.stmt]) -> bool:
  """
  Determine whether an except-handler body is a silent swallow (only `pass`).

  An expert handler body is "silent" when its sole executable statement is `pass` — it
  logs nothing, returns nothing, raises nothing, calls no notifier. Bodies with any other
  statement (`return`, `raise`, a call expression, an assignment) are NOT silent and are
  outside the check's scope.

  Args:
    body: The `body` attribute of an `ast.ExceptHandler` — the list of statements inside
      the `except` block.

  Returns:
    `True` when the body is exactly `[Pass()]`; `False` otherwise.
  """
  return len(body) == 1 and isinstance(body[0], ast.Pass)


def _has_waiver(source_lines: list[str], lineno: int) -> bool:
  """
  Check whether a source line has a waiver comment nearby.

  A waiver is a `# waiver: <explanation>` comment found:
  - Inline on the line itself, or on the line immediately below.
  - On the line immediately above, or anywhere in a contiguous run of comment lines ending directly above.
  - Directly above a statement, in which case it covers every line of that statement's own text: all lines
    of a multi-line simple statement, and the decorators and header lines of a compound statement (not its
    nested body). It never reaches the next statement.
  - As a class-level waiver: a comment at body indent level anywhere in the class
    body, covering all direct class-body statements (not code inside methods).

  Args:
    source_lines: list of source code lines.
    lineno: the 1-based line number to check.

  Returns:
    True if a waiver comment with explanation text is present, False otherwise.
  """

  # Domain(pytool.marker-grammar):
  # # Waiver comment grammar
  # A waiver is granted by a `# waiver: <explanation>` comment carrying non-empty text
  # after the colon, and it is recognized in five positions relative to the line it
  # exempts: written inline on the line itself, on the line immediately above (including
  # through a run of contiguous comment lines above that, so a multi-line waiver followed
  # by suppression-directive comments still resolves), on the line immediately below, directly
  # above the statement the line belongs to, or as a class-level waiver -- a comment at the
  # class body's own indentation, anywhere in the class body outside its methods, covering
  # every direct class-body statement at once.
  #
  # A waiver directly above a statement (again including through a contiguous comment run)
  # covers every line of that statement's own text: all lines of a simple statement that spans
  # several lines, such as a call, a dict or a string, and the decorator and header lines of a
  # compound statement. It does not cover the statements nested in a compound statement's
  # body, and it never reaches the next statement. A waiver with an empty clause after the
  # colon grants nothing; the checker treats it as absent.

  idx = lineno - 1

  # an inline waiver is the cheapest hit, so the line itself is tried first
  if idx < len(source_lines) and WAIVER_RE.search(source_lines[idx]):
    return True

  # the line above and the comment run above it are the usual waiver position
  if _has_waiver_above(source_lines, idx):
    return True

  # the line below is the last single-line position the grammar recognises
  next_idx = idx + 1
  if next_idx < len(source_lines) and WAIVER_RE.search(source_lines[next_idx]):
    return True

  # a waiver above a multi-line statement covers its continuation lines too
  stmt_start = _compute_statement_starts(source_lines).get(lineno)
  if stmt_start is not None and stmt_start != lineno and _has_waiver_above(source_lines, stmt_start - 1):
    return True

  # a waiver at the class body's own indent covers every direct class-body statement at once
  if _has_class_level_waiver(source_lines, lineno):
    return True

  # no waiver anywhere in range -- the caller's finding stands
  return False


def _has_waiver_above(source_lines: list[str], idx: int) -> bool:
  """
  Check whether a waiver sits directly above a line, alone or inside a comment run.

  Args:
    source_lines: list of source code lines.
    idx: the 0-based index of the line whose upper neighbourhood is searched.

  Returns:
    True if the line directly above, or a comment run ending directly above, carries a waiver.
  """

  # check the line immediately above (covers inline waivers like
  # `@overload  # waiver: ...` above a def signature)
  prev_idx = idx - 1
  if prev_idx >= 0 and WAIVER_RE.search(source_lines[prev_idx]):
    return True

  # walk further up through contiguous comment-only lines to support
  # multi-line waivers (`# waiver: ...` followed by `# ...` continuation
  # lines before the suppression directive); the run must start directly above the line
  is_comment_above = prev_idx >= 0 and source_lines[prev_idx].strip().startswith('#')
  prev_idx -= 1
  while is_comment_above and prev_idx >= 0:
    prev_stripped = source_lines[prev_idx].strip()
    if not prev_stripped.startswith('#'):
      break
    if WAIVER_RE.search(source_lines[prev_idx]):
      return True
    prev_idx -= 1

  # the comment run ended without a waiver
  return False


def _compute_statement_starts(source_lines: list[str]) -> dict[int, int]:
  """
  Map every line of a statement's own text to the line the statement starts on.

  A simple statement owns all of its lines; a compound statement owns its decorators and header
  only, since its body lines belong to the nested statements. Unparsable source maps nothing.

  Args:
    source_lines: list of source code lines.

  Returns:
    A mapping from each 1-based line number to the 1-based start line of its statement.
  """

  # the last analysed file asked again with unchanged content gets its cached map without a second parse
  content_key = tuple(source_lines)
  if _STATEMENT_STARTS_CACHE and _STATEMENT_STARTS_CACHE[0][0] == content_key:
    return _STATEMENT_STARTS_CACHE[0][1]

  # the newest file replaces the cached one, so the cache never holds more than one map
  starts: dict[int, int] = {}
  _STATEMENT_STARTS_CACHE[:] = [ (content_key, starts) ]

  # guard: unparsable source has no statement spans, so only the single-line positions apply
  try:
    tree = ast.parse('\n'.join(source_lines))
  except (SyntaxError, ValueError):
    return starts

  # a statement's own lines run from its first decorator to the end of its header or of itself;
  # the walk visits parents first, so a one-line `if x: return` line ends up with the inner start
  for node in ast.walk(tree):
    # only statements own lines
    if not isinstance(node, ast.stmt):
      continue
    first = _statement_first_line(node)
    last = _statement_own_last_line(source_lines, node)
    for line in range(first, last + 1):
      starts[line] = first
  return starts


def _statement_first_line(node: ast.stmt) -> int:
  """
  Return the line a statement's text starts on, its decorators included.

  Args:
    node: the statement to measure.

  Returns:
    The 1-based line of the first decorator, or of the statement itself when it has none.
  """
  decorators: list[ast.expr] = getattr(node, 'decorator_list', [])
  return min([ node.lineno, *(dec.lineno for dec in decorators) ])


def _statement_own_last_line(source_lines: list[str], node: ast.stmt) -> int:
  """
  Return the last line of a statement's own text, excluding any nested statement body.

  Args:
    source_lines: list of source code lines.
    node: the statement to measure.

  Returns:
    The 1-based last line of a simple statement, or of a compound statement's header.
  """
  bodies = [ stmt for field in _STATEMENT_BODY_FIELDS for stmt in getattr(node, field, None) or [] ]

  # a simple statement owns every line it spans
  if not bodies:
    return node.end_lineno or node.lineno

  # the header ends no earlier than the last expression it holds (a signature, a condition)
  header_nodes = [ sub for field, value in ast.iter_fields(node) if field not in _STATEMENT_BODY_FIELDS
                   for child in (value if isinstance(value, list) else [ value ]) if isinstance(child, ast.AST)
                   for sub in ast.walk(child) ]
  last = max([ node.lineno, *(getattr(sub, 'end_lineno', None) or node.lineno for sub in header_nodes) ])

  # a closing bracket or a return annotation may follow on later lines, up to the header's colon;
  # a `case` clause carries no position of its own, so its pattern stands for it
  body_first = min(item.pattern.lineno if isinstance(item, ast.match_case)
                   else _statement_first_line(item) if isinstance(item, ast.stmt) else item.lineno
                   for item in bodies)
  while last < body_first - 1 and not source_lines[last - 1].split('#')[0].rstrip().endswith(':'):
    last += 1
  return last


def _decorator_name(decorator: ast.expr) -> str:
  """
  Resolve the bare name a decorator expression refers to.

  `@cache`, `@functools.cache`, and `@functools.lru_cache(maxsize = 8)` all resolve to their
  last attribute segment, so the caller compares one spelling against the cache set.

  Args:
    decorator: the decorator expression as parsed from the definition's decorator list.

  Returns:
    The decorator's final name segment, or an empty string for a shape with no name.
  """
  # a call decorator names its target through the callee expression
  if isinstance(decorator, ast.Call):
    return _decorator_name(decorator.func)

  # a qualified decorator names its target in the attribute segment
  if isinstance(decorator, ast.Attribute):
    return decorator.attr

  # a bare decorator is its own name
  if isinstance(decorator, ast.Name):
    return decorator.id
  return ''


def _has_tmp_marker_at_line(source_lines: list[str], lineno: int) -> bool:
  """
  Check whether the source line at `lineno` (1-based) carries an inline `# TMP` marker.

  Args:
    source_lines: list of source code lines.
    lineno: the 1-based line number to check.

  Returns:
    True if the line itself has a `# TMP` comment (inline or standalone).
  """
  idx = lineno - 1

  # guard: out-of-range lineno
  if idx < 0 or idx >= len(source_lines):
    return False
  return bool(TMP_RE.search(source_lines[idx]))


def _has_class_level_waiver(source_lines: list[str], lineno: int) -> bool:
  """
  Check whether the enclosing class has a class-level waiver covering this line.

  A class-level waiver is a `# waiver: <explanation>` comment at body indent
  level anywhere in the class body (outside methods). It covers all direct
  class-body statements but not code inside methods.

  Args:
    source_lines: list of source code lines.
    lineno: the 1-based line number to check.

  Returns:
    True if a class-level waiver covers this line, False otherwise.
  """
  idx = lineno - 1
  line = source_lines[idx]
  stripped = line.strip()

  # guard: blank or comment-only lines don't need class waivers
  if not stripped or stripped.startswith('#'):
    return False

  # indentation is the only cue available for locating the enclosing class body
  current_indent = len(line) - len(line.lstrip())

  # guard: top-level lines can't be in a class body
  if current_indent < 2:
    return False

  # a class body sits exactly one 2-space level in from its `class` header
  class_indent = current_indent - 2

  # scan upward to find the enclosing class definition
  scan = idx - 1
  while scan >= 0:
    scan_line = source_lines[scan]
    scan_stripped = scan_line.strip()

    # skip blank lines
    if not scan_stripped:
      scan -= 1
      continue

    # indentation of the scanned line decides which scope it belongs to
    scan_indent = len(scan_line) - len(scan_line.lstrip())

    # found class definition at expected parent indent
    if scan_indent == class_indent and scan_stripped.startswith('class '):
      return _check_class_def_waiver(source_lines, scan)

    # hit non-class code at or below expected class indent → left the class scope
    if scan_indent <= class_indent and not scan_stripped.startswith(
      ('#', '@', ')', '"""', "'''")
    ):
      # a non-class line at or above the class indent ends the scan: the class body is left
      if not scan_stripped.startswith('class '):
        return False

    # keep walking upward toward the enclosing class header
    scan -= 1

  # scanned to the top of the file without meeting an enclosing class
  return False


def _check_class_def_waiver(source_lines: list[str], class_idx: int) -> bool:
  """
  Check for a class-level waiver anywhere in the class body.

  Scans past the class definition line and its docstring, then looks for
  `# waiver:` comments at body indent level anywhere in the class body.
  Returns True if found.

  Args:
    source_lines: list of source code lines.
    class_idx: 0-based index of the `class` definition line.

  Returns:
    True if a class-level waiver is present, False otherwise.
  """
  class_indent = len(source_lines[class_idx]) - len(source_lines[class_idx].lstrip())
  body_indent = class_indent + 2

  # start below the class header, tracking docstring state so prose is not read as code
  scan = class_idx + 1
  in_docstring = False
  docstring_delim: str | None = None
  past_docstring = False

  # walk the class body top-down until the scope ends or a waiver turns up
  while scan < len(source_lines):
    line = source_lines[scan]
    stripped = line.strip()

    # skip blank lines
    if not stripped:
      scan += 1
      continue

    # handle docstring detection and traversal
    if not past_docstring:
      if not in_docstring:
        if stripped.startswith(('"""', "'''")):
          docstring_delim = stripped[:3]

          # single-line docstring
          if stripped.count(docstring_delim) >= 2 and len(stripped) > 3:
            past_docstring = True
            scan += 1
            continue
          in_docstring = True
          scan += 1
          continue

        # no docstring — proceed to body scanning
        past_docstring = True
        # fall through to check this line
      else:
        if docstring_delim and stripped.endswith(docstring_delim):
          in_docstring = False
          past_docstring = True
        scan += 1
        continue

    # past docstring: scan class body for waiver at body indent level
    line_indent = len(line) - len(line.lstrip())

    # the walk ends where the class scope does
    if line_indent <= class_indent and stripped:
      break

    # only a comment at the body's own indent is class-level; a deeper one belongs to a method
    if line_indent == body_indent and stripped.startswith('#') and WAIVER_RE.search(line):
      return True

    # keep walking down the class body looking for a waiver
    scan += 1

  # class body ended with no waiver at body indent
  return False


# ----------------------------------------------------------------------------------------
class ImportBlockType:
  """
  Enum-like class for import block types.
  """

  # Domain(pytool.import-discipline):
  # # Import block ordering
  # A source file's imports fall into seven ordered categories, and every import at
  # module scope must appear no earlier than the highest category already seen: the
  # `__future__` import, then `typing` imports (except `TYPE_CHECKING`), then the standard
  # library, then third-party packages, then the project's own first-party package, then
  # relative (local) imports, and finally the `TYPE_CHECKING` guarded block, which always
  # comes last. An `__init__.py` file is the one exception: a wildcard re-export import is
  # allowed to sit ahead of the project/local block it would otherwise follow, since a
  # package's `__init__.py` exists to re-export its own submodules first.

  FUTURE = 0        # from __future__ import annotations
  TYPING = 1        # from typing import ... (except TYPE_CHECKING)
  STDLIB = 2        # standard library imports
  THIRD_PARTY = 3   # third-party imports
  PROJECT = 4       # first-party imports from the configured project package
  LOCAL = 5         # relative imports (from .*, from ..*)
  TYPE_CHECKING = 6 # from typing import TYPE_CHECKING + if TYPE_CHECKING block

  # The human-readable name of each block type, keyed by its ordinal, for finding messages.
  NAMES = {
    0: 'future',
    1: 'typing',
    2: 'stdlib',
    3: 'third-party',
    4: 'project',
    5: 'local',
    6: 'TYPE_CHECKING',
  }


# ----------------------------------------------------------------------------------------
class ImportFormatAnalyzer(ast.NodeVisitor):
  """
  AST visitor that analyzes an import format according to project guidelines.

  Collects information about import statements and checks for format violations.

  Subclassing:
    - A `visit_*` override for a node that can contain nested imports (a class,
      function, async-function, or `if` body) must call `self.generic_visit(node)`,
      or import statements nested inside that node go undetected.

  Attributes:
    source_lines: Raw source lines of the analyzed file.
    is_init_file: Whether the analyzed file is an `__init__.py` file.
    file_path: Path of the analyzed file.
    project_package: First-party package name used to classify project imports.
    project_root: Directory holding `pyproject.toml`.
    init_export_styles: The export layouts the project allows a package init, drawn from `wildcard` and
      `explicit`; `None` when the project sets none and both are legal. An empty tuple or an unknown entry is
      reported as a finding.
    all_line: Line of the module's `__all__` assignment, plain or annotated; `None` when there is none.
    own_imports: Imports from the package's own modules, one dot away, collected in a package init from the top
      level of the file, the inside of every compound statement there included, but never from the body of a
      type-only guard, a function or a class.
    imports: Collected imports as tuples of line number, block type, and AST node, in source order.
    issues: Collected findings as tuples of line number and message.
    in_type_checking_block: Whether the visitor is currently inside the `TYPE_CHECKING` block.
    type_checking_import_line: Line of the `from typing import TYPE_CHECKING` import.
    has_type_checking_block: Whether the file contains a `TYPE_CHECKING` block.
    type_checking_block_line: Line of the `if TYPE_CHECKING:` header.
    last_import_line: Last line of the module's import section: the closing line of the last import statement, a
      parenthesised multi-line import ending on its `)` line, or the last line of a trailing `TYPE_CHECKING`
      block.
    first_import_line: Line of the first import in the file.
    first_code_line: Line of the first code statement after the imports.
    scope_depth: Current nesting depth of function and class scopes during the walk.
    has_future_annotations: Whether the file imports `annotations` from `__future__`.
  """
  # waiver: AST visitor methods must follow visit_NodeType naming convention required by ast.NodeVisitor
  # pylint: disable=invalid-name

  # Contract:
  # A subclass overriding a `visit_*` method for a node that can contain
  # nested imports (a class, function, async-function, or `if` body) MUST call
  # `self.generic_visit(node)`, or import statements nested inside that node
  # go undetected.

  def __init__(self,
               source_lines: list[str],
               *,
               is_init_file: bool = False,
               file_path: str | None = None,
               project_package: str = '',
               project_root: str = '',
               init_export_styles: tuple[str, ...] | None = None) -> None:
    """
    Initialize the import format analyzer.

    Args:
      source_lines: list of source code lines for blank line analysis.
      is_init_file: whether the file is an __init__.py file.
      file_path: path to the file being analyzed, used for parent module import checks.
      project_package: the consumer's first-party package name; empty disables the
        project import block and the parent-import check.
      project_root: the directory holding pyproject.toml; when set, a file counts as a module of the first-party
        package only when its path relative to that root starts inside the package directory (at the root or
        under `src/`); when empty, the package location is found from the first path segment named after the
        package, anywhere in the path.
      init_export_styles: the layouts a package `__init__.py` may export names in, drawn from `wildcard` and
        `explicit`; `None` leaves both legal, while an empty tuple or an unknown entry is reported as a finding.
    """
    # raw source lines: the AST drops blank lines, and the separation checks count them
    self.source_lines = source_lines

    # `__init__.py` files re-export symbols, so wildcard imports get relaxed treatment there
    self.is_init_file = is_init_file

    # the file's location inside the package tree anchors the parent-module import check
    self.file_path = file_path

    # first-party package name driving project-import classification
    self.project_package = project_package

    # the directory holding pyproject.toml; a file belongs to the package only below its root there
    self.project_root = project_root

    # the export layouts the project allows a package init, `None` when both are legal
    self.init_export_styles = init_export_styles

    # where the module assigns `__all__`, when it does
    self.all_line: int | None = None

    # the module-level imports from the package's own modules, wherever they stand in a package init
    self.own_imports: list[ast.ImportFrom] = []

    # every import as (line_number, block_type, node), replayed in source order by the checks
    self.imports: list[tuple[int, int, ast.Import | ast.ImportFrom]] = []

    # findings, each naming its line and its check, drained by the caller after the walk
    self.issues: list[Finding] = []

    # imports met while this is set are classified into the TYPE_CHECKING block, not by origin
    self.in_type_checking_block = False

    # where `from typing import TYPE_CHECKING` sits, so it can be excluded from the block's own checks
    self.type_checking_import_line: int | None = None

    # the TYPE_CHECKING checks are skipped wholesale when the file has no such block
    self.has_type_checking_block = False

    # the `if TYPE_CHECKING:` header line, paired with the import line for the adjacency check
    self.type_checking_block_line: int | None = None

    # the separator between the import section and the first code line is measured from here
    self.last_import_line = 0

    # the copyright-header separation is measured up to this line
    self.first_import_line: int | None = None

    # the import-to-code separation is measured down to this line
    self.first_code_line: int | None = None

    # an import met at depth above zero is function-local and gets flagged unless waived
    self.scope_depth = 0

    # the `from __future__ import annotations` import is mandatory; its absence is reported
    self.has_future_annotations = False


  def _classify_import(self, node: ast.Import | ast.ImportFrom) -> int:
    """
    Classify an import node into its block type.

    Args:
      node: the import AST node.

    Returns:
      The ImportBlockType constant for this import.
    """
    # anything inside the guarded block is ranked by position, not by module
    if self.in_type_checking_block:
      return ImportBlockType.TYPE_CHECKING

    # a from-import carries a module and a level, which a plain import lacks
    if isinstance(node, ast.ImportFrom):
      module = node.module or ''

      # future imports
      if module == '__future__':
        return ImportBlockType.FUTURE

      # relative imports (check BEFORE module name checks to handle `from ..types`)
      if node.level > 0:
        return ImportBlockType.LOCAL

      # typing imports (from typing and from types)
      if module == 'typing':
        # the lone TYPE_CHECKING import opens the guarded block and is ranked with it
        if [alias.name for alias in node.names] == ['TYPE_CHECKING']:
          return ImportBlockType.TYPE_CHECKING
        return ImportBlockType.TYPING

      # types module imports (treated as typing block per guidelines)
      if module == 'types':
        return ImportBlockType.TYPING

      # project imports (first-party package configured for this consumer)
      if self.project_package and (
        module == self.project_package or module.startswith(self.project_package + '.')
      ):
        return ImportBlockType.PROJECT

      # only the top-level package decides stdlib versus third-party
      top_module = module.split('.')[0]

      # third-party imports
      if top_module in THIRD_PARTY_PACKAGES:
        return ImportBlockType.THIRD_PARTY

      # stdlib imports
      if top_module in STDLIB_MODULES:
        return ImportBlockType.STDLIB

      # assume third-party for unknown
      return ImportBlockType.THIRD_PARTY

    # a plain import is classified by its first dotted name alone
    if isinstance(node, ast.Import):
      for alias in node.names:
        module = alias.name.split('.')[0]

        # stdlib
        if module in STDLIB_MODULES:
          return ImportBlockType.STDLIB

        # third-party
        if module in THIRD_PARTY_PACKAGES:
          return ImportBlockType.THIRD_PARTY

        # project package
        if self.project_package and module == self.project_package:
          return ImportBlockType.PROJECT

      # assume third-party for unknown
      return ImportBlockType.THIRD_PARTY

    # neither node shape matched -- fall back to the least disruptive block
    return ImportBlockType.STDLIB


  def _has_local_import_waiver(self, lineno: int) -> bool:
    """
    Check whether a local import has a waiver comment.

    Args:
      lineno: the 1-based line number of the import statement.

    Returns:
      True if a `# waiver:` comment with explanation is present, False otherwise.
    """
    return _has_waiver(self.source_lines, lineno)


  def visit_Import(self, node: ast.Import) -> None:
    """
    Visit an import statement.

    Args:
      node: the Import AST node.
    """
    # flag local (in-function) imports unless waived
    if self.scope_depth > 0:
      if not self._has_local_import_waiver(node.lineno):
        self.issues.append(Finding(
          node.lineno,
          CheckId.IMPORT_FORM,
          "local (in-function) import -- all imports must be at module level"
          " (add '# waiver: <reason>' to exempt)"
        ))
      self.generic_visit(node)
      return

    # only track module-level imports before the first code line
    # (scope_depth == 0 or in TYPE_CHECKING block at module level)
    if self.first_code_line is None:
      block_type = self._classify_import(node)
      self.imports.append((node.lineno, block_type, node))

      # the header and trailing spacing rules are measured from these bounds
      if self.first_import_line is None:
        self.first_import_line = node.lineno
      self.last_import_line = max(self.last_import_line, node.end_lineno or node.lineno)
    self.generic_visit(node)


  def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
    """
    Visit an import-from statement.

    Args:
      node: the ImportFrom AST node.
    """
    # flag local (in-function) imports unless waived
    if self.scope_depth > 0:
      if not self._has_local_import_waiver(node.lineno):
        self.issues.append(Finding(
          node.lineno,
          CheckId.IMPORT_FORM,
          "local (in-function) import -- all imports must be at module level"
          " (add '# waiver: <reason>' to exempt)"
        ))
      self.generic_visit(node)
      return

    # only track module-level imports before the first code line
    if self.first_code_line is None:
      block_type = self._classify_import(node)
      self.imports.append((node.lineno, block_type, node))

      # the header and trailing spacing rules are measured from these bounds
      if self.first_import_line is None:
        self.first_import_line = node.lineno
      self.last_import_line = max(self.last_import_line, node.end_lineno or node.lineno)

      # the adjacency rule needs the exact line of the lone TYPE_CHECKING import
      if (node.module == 'typing' and
          not self.in_type_checking_block and
          len(node.names) == 1 and
          node.names[0].name == 'TYPE_CHECKING'):
        self.type_checking_import_line = node.lineno

      # the mandatory future import is reported missing once the walk is over
      if node.module == '__future__':
        if 'annotations' in [alias.name for alias in node.names]:
          self.has_future_annotations = True

      # `from . import X` hides which module X comes from
      if node.level > 0 and not node.module:
        self.issues.append(Finding(
          node.lineno,
          CheckId.IMPORT_FORM,
          "unnamed relative import detected (use 'from .module import X' instead of 'from . import X')"
        ))

      # a wildcard is a re-export only in a package init; elsewhere it hides names
      for alias in node.names:
        if alias.name == '*' and not self.is_init_file:
          self.issues.append(Finding(
            node.lineno,
            CheckId.IMPORT_FORM,
            "wildcard import outside __init__.py"
          ))

    # descend into the node so nested constructs are still visited
    self.generic_visit(node)


  def visit_Module(self, node: ast.Module) -> None:
    """
    Visit the module to read how a package init exports names.

    Args:
      node: the Module AST node.
    """
    # a package init's export layout is read from the top level of the file, before the walk judges the rest
    if self.is_init_file:
      self._collect_exports(node.body)
    self.generic_visit(node)


  def _collect_exports(self, body: list[ast.stmt]) -> None:
    """
    Record the own-module imports and the `__all__` assignment a run of top-level statements holds.

    Args:
      body: the statements of the module, or of a branch or handler standing at its top level.
    """
    for stmt in body:
      # an import one dot away takes from the package's own modules
      if isinstance(stmt, ast.ImportFrom) and stmt.level == 1:
        self.own_imports.append(stmt)

      # the names a statement assigns, when it is an assignment, plain or annotated
      targets: list[ast.expr] = []
      if isinstance(stmt, ast.Assign):
        targets = stmt.targets
      elif isinstance(stmt, ast.AnnAssign):
        targets = [ stmt.target ]

      # the first `__all__` assigned is the package's list of public names
      is_all = any(isinstance(target, ast.Name) and target.id == _ALL_NAME for target in targets)
      if is_all and self.all_line is None:
        self.all_line = stmt.lineno

      # guard: the inside of a function or a class is not the top level of the file
      if isinstance(stmt, ( ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef )):
        continue

      # the body of a type-only guard is not runtime code; its other branches are
      is_type_only = isinstance(stmt, ast.If) and (
        ( isinstance(stmt.test, ast.Name) and stmt.test.id == _TYPE_CHECKING_NAME ) or
        ( isinstance(stmt.test, ast.Attribute) and stmt.test.attr == _TYPE_CHECKING_NAME )
      )

      # every run of statements a compound statement holds stands at the top level too
      for field in _BLOCK_FIELDS:
        block = getattr(stmt, field, None)
        if isinstance(block, list) and not ( is_type_only and field == _BODY_FIELD ):
          self._collect_exports(block)

      # and so does the run inside each handler of an error-handling statement and each case of a match
      for field in _PART_FIELDS:
        for part in getattr(stmt, field, None) or []:
          self._collect_exports(part.body)


  def visit_If(self, node: ast.If) -> None:
    """
    Visit an if statement to detect TYPE_CHECKING blocks.

    Args:
      node: the If AST node.
    """
    # a module-level TYPE_CHECKING block belongs to the import section, not to the code below it
    if (isinstance(node.test, ast.Name) and node.test.id == 'TYPE_CHECKING' and
        self.scope_depth == 0 and self.first_code_line is None):
      self.has_type_checking_block = True
      self.type_checking_block_line = node.lineno
      self.in_type_checking_block = True

      # the block's imports are visited while the flag is up so they classify as guarded
      for child in node.body:
        # waiver: ast.stmt is a subclass of AST but mypy does not see it
        self.visit(child) # type: ignore[arg-type]
      self.in_type_checking_block = False

      # the guarded block extends the import section for the trailing-blank-line rule
      if node.body:
        last_stmt = node.body[-1]
        self.last_import_line = max(self.last_import_line, last_stmt.end_lineno or last_stmt.lineno)
    else:
      # any other module-level if ends the import section
      if self.first_code_line is None and self.scope_depth == 0:
        self.first_code_line = node.lineno
      self.generic_visit(node)


  def visit_ClassDef(self, node: ast.ClassDef) -> None:
    """
    Visit a class definition to track the first code line and scope.

    Args:
      node: the ClassDef AST node.
    """
    if self.first_code_line is None and self.scope_depth == 0:
      self.first_code_line = node.lineno

    # imports met below this scope are function-local
    self.scope_depth += 1
    self.generic_visit(node)
    self.scope_depth -= 1


  def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
    """
    Visit a function definition to track the first code line and scope.

    Args:
      node: the FunctionDef AST node.
    """
    if self.first_code_line is None and self.scope_depth == 0:
      self.first_code_line = node.lineno

    # imports met below this scope are function-local
    self.scope_depth += 1
    self.generic_visit(node)
    self.scope_depth -= 1


  def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
    """
    Visit an async function definition to track the first code line and scope.

    Args:
      node: the AsyncFunctionDef AST node.
    """
    if self.first_code_line is None and self.scope_depth == 0:
      self.first_code_line = node.lineno

    # imports met below this scope are function-local
    self.scope_depth += 1
    self.generic_visit(node)
    self.scope_depth -= 1


  def visit_Assign(self, node: ast.Assign) -> None:
    """
    Visit an assignment to track the first code line.

    Args:
      node: the Assign AST node.
    """
    if self.first_code_line is None:
      self.first_code_line = node.lineno


  def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
    """
    Visit an annotated assignment to track the first code line.

    Args:
      node: the AnnAssign AST node.
    """
    if self.first_code_line is None:
      self.first_code_line = node.lineno


  def visit_Expr(self, node: ast.Expr) -> None:
    """
    Visit an expression statement to track the first code line.

    Args:
      node: the Expr AST node.
    """
    # a bare string statement, such as the module docstring, does not count as code
    if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
      return
    if self.first_code_line is None:
      self.first_code_line = node.lineno


  def _check_import_order(self) -> None:
    """
    Check that imports are in the correct block order.
    """

    # Domain(pytool.import-discipline):
    # # Import block order violations
    # Imports are read top to bottom against a rising floor: the floor is the highest import
    # category seen so far, and an import from a lower category than the floor is a
    # violation, so categories may repeat or be skipped but never step backwards. The
    # `TYPE_CHECKING` guarded block is the last import block of the file: it does not raise
    # the floor, and any ordinary import that follows it is a violation whatever its
    # category. In an `__init__.py` a wildcard re-export sits ahead of the blocks: it is
    # exempt from the order check and never raises the floor, so the imports after it are
    # judged as if it were absent.

    # guard: no imports to order
    if not self.imports:
      return

    # ordering is a monotone walk, so one floor value is enough state
    current_block_type = -1

    # in __init__.py files, collect wildcard import lines for special handling
    wildcard_import_lines: set[int] = set()
    if self.is_init_file:
      for lineno, _block_type, node in self.imports:
        if isinstance(node, ast.ImportFrom):
          if any(alias.name == '*' for alias in node.names):
            wildcard_import_lines.add(lineno)

    # the guarded block comes last, so any ordinary import after it is out of order
    seen_type_checking = False

    # replay the imports in source order and flag any backwards step between blocks
    for lineno, block_type, _node in self.imports:
      # TYPE_CHECKING block contents follow their own order rules; record that the block was reached
      if block_type == ImportBlockType.TYPE_CHECKING:
        seen_type_checking = True
        continue

      # an ordinary import below the guarded block breaks the last-block rule
      if seen_type_checking:
        self.issues.append(Finding(
          lineno,
          CheckId.IMPORT_ORDER,
          f"import block order violation: {ImportBlockType.NAMES.get(block_type, 'unknown')} import after "
          "TYPE_CHECKING block"
        ))
        continue

      # an `__init__.py` wildcard re-export sits ahead of the blocks, so it never raises the floor
      if lineno in wildcard_import_lines:
        continue

      # a lower block type after a higher one is the backwards step the rule forbids
      if block_type < current_block_type:
        # the message names both blocks so the reader sees which order was expected
        expected = ImportBlockType.NAMES.get(current_block_type, 'unknown')
        actual = ImportBlockType.NAMES.get(block_type, 'unknown')
        self.issues.append(Finding(
          lineno,
          CheckId.IMPORT_ORDER,
          f"import block order violation: {actual} import after {expected} block"
        ))

      # the highest block seen so far is the floor every later import must clear
      current_block_type = max(current_block_type, block_type)


  def _check_blank_lines(self) -> None:
    """
    Check blank line rules between import blocks.
    """

    # Domain(pytool.import-discipline):
    # # Import block spacing
    # A boundary between two different import categories carries exactly one blank line,
    # never zero and never more than one -- inside the ordinary import list and inside the
    # `TYPE_CHECKING` guarded block alike, since the guarded block follows the same category
    # order and needs the same visual separation. The `TYPE_CHECKING` import line is the
    # exception, and it carries two boundary rules of its own. Above it, exactly one blank
    # line separates it from the preceding ordinary import, never zero and never more than
    # one, because it opens a block of its own. Below it, it must sit immediately above its
    # `if TYPE_CHECKING:` line with zero blank lines and nothing else between them, because
    # the two lines are read as one unit that opens the guarded block.

    # guard: fewer than two imports, no adjacent pair to check blank lines between
    if not self.imports or len(self.imports) < 2:
      return

    # the guarded block has its own spacing check, so its imports stay out of this pass;
    # the lone TYPE_CHECKING import goes with them because the block starts at it
    main_imports = [(lineno, block_type, node) for lineno, block_type, node in self.imports
                    if block_type != ImportBlockType.TYPE_CHECKING]

    # the TYPE_CHECKING import opens its own block, so the boundary above it is one blank line too
    preceding = [ node for lineno, _block_type, node in main_imports
                  if self.type_checking_import_line is not None and lineno < self.type_checking_import_line ]
    if self.type_checking_import_line is not None and preceding:
      # only the blank run directly above counts; a comment line ends it like code does
      tc_prev_end = preceding[-1].end_lineno or preceding[-1].lineno
      tc_blank_count = 0
      check_line = self.type_checking_import_line - 1
      while tc_prev_end < check_line <= len(self.source_lines) and not self.source_lines[check_line - 1].strip():
        tc_blank_count += 1
        check_line -= 1
      if tc_blank_count == 0:
        self.issues.append(Finding(self.type_checking_import_line, CheckId.IMPORT_GAP, TC_MISSING_BLANK_MSG))
      elif tc_blank_count > 1:
        self.issues.append(Finding(
          self.type_checking_import_line,
          CheckId.IMPORT_GAP,
          TC_TOO_MANY_BLANKS_MSG.format(count = tc_blank_count)
        ))

    # guard: fewer than two imports outside the TYPE_CHECKING block, no pair to check
    if len(main_imports) < 2:
      return

    # collect line numbers of TYPE_CHECKING related imports to skip in blank line counting
    type_checking_lines = set()
    for lineno, block_type, node in self.imports:
      if block_type == ImportBlockType.TYPE_CHECKING:
        type_checking_lines.add(lineno)
        if hasattr(node, 'end_lineno') and node.end_lineno:
          for skip_ln in range(lineno, node.end_lineno + 1):
            type_checking_lines.add(skip_ln)

    # seed the pairwise walk with the first import as the initial predecessor
    prev_line, prev_block, prev_node = main_imports[0]

    # a parenthesised import ends where its parentheses close, not on its first line
    def get_end_line(import_node: ast.Import | ast.ImportFrom, start_line: int) -> int:
      return import_node.end_lineno if import_node.end_lineno else start_line

    # compare each import against its predecessor to police the block boundaries
    for lineno, block_type, node in main_imports[1:]:
      # spacing is prescribed only at a block boundary; same-block imports stay adjacent
      if block_type != prev_block:
        # use the end line of previous import for multi-line imports
        prev_end_line = get_end_line(prev_node, prev_line)

        # check if there's a TYPE_CHECKING import between these blocks
        # if so, skip the blank line check as the TYPE_CHECKING import naturally
        # creates additional blank lines around it
        has_type_checking_between = False
        for check_line in range(prev_end_line + 1, lineno):
          if check_line in type_checking_lines:
            has_type_checking_between = True
            break

        # a TYPE_CHECKING block between two imports owns the spacing, not this rule
        if has_type_checking_between:
          # skip the blank line check when TYPE_CHECKING is between blocks
          prev_line = lineno
          prev_block = block_type
          prev_node = node
          continue

        # the boundary width is what the rule prescribes, so the gap is measured line by line
        blank_count = 0
        for check_line in range(prev_end_line + 1, lineno):
          if check_line <= len(self.source_lines):
            line_content = self.source_lines[check_line - 1].strip()
            if not line_content:
              blank_count += 1

        # should be exactly 1 blank line between different blocks
        if blank_count == 0:
          self.issues.append(Finding(
            lineno,
            CheckId.IMPORT_GAP,
            f"missing blank line before {ImportBlockType.NAMES.get(block_type, 'unknown')} import block"
          ))
        elif blank_count > 1:
          self.issues.append(Finding(
            lineno,
            CheckId.IMPORT_GAP,
            f"too many blank lines ({blank_count}) "
            f"before {ImportBlockType.NAMES.get(block_type, 'unknown')} "
            f"import block (expected 1)"
          ))

      # the current import becomes the reference point for the next one
      prev_line = lineno
      prev_block = block_type
      prev_node = node


  def _check_type_checking_separation(self) -> None:
    """
    Check that TYPE_CHECKING import is properly separated.
    """
    # guard: no TYPE_CHECKING block in the file
    if not self.has_type_checking_block:
      return

    # only a typing import can smuggle TYPE_CHECKING in alongside other names
    typing_imports = [(lineno, node) for lineno, block_type, node in self.imports
                      if block_type == ImportBlockType.TYPING and isinstance(node, ast.ImportFrom)]

    # a TYPE_CHECKING name folded into a wider typing import defeats the separation rule
    for lineno, import_node in typing_imports:
      names = [alias.name for alias in import_node.names]
      if 'TYPE_CHECKING' in names and len(names) > 1:
        self.issues.append(Finding(
          lineno,
          CheckId.IMPORT_HEADER,
          "TYPE_CHECKING must be imported separately from other typing imports"
        ))


  def _check_type_checking_adjacency(self) -> None:
    """
    Check that TYPE_CHECKING import is immediately followed by if TYPE_CHECKING block.

    Per guidelines: TYPE_CHECKING import must be placed just before the `if TYPE_CHECKING`:
    block with no blank lines or other code/imports between them.
    """
    # guard: the TYPE_CHECKING import line or the block line is unknown
    if self.type_checking_import_line is None or self.type_checking_block_line is None:
      return

    # the two lines are read as one unit, so anything between them breaks it
    if self.type_checking_block_line != self.type_checking_import_line + 1:
      # code between the two lines is the graver finding, so the two kinds are tallied apart
      blank_count = 0
      non_blank_lines = []
      for check_line in range(self.type_checking_import_line + 1, self.type_checking_block_line):
        if check_line <= len(self.source_lines):
          line_content = self.source_lines[check_line - 1].strip()
          if not line_content:
            blank_count += 1
          else:
            non_blank_lines.append(check_line)

      # report non-blank lines (other imports or code) between them - more important
      if non_blank_lines:
        self.issues.append(Finding(
          self.type_checking_import_line,
          CheckId.IMPORT_HEADER,
          "'from typing import TYPE_CHECKING' must be placed immediately "
          "before 'if TYPE_CHECKING:' (found other code/imports between them)"
        ))
      elif blank_count > 0:
        # only report blank lines if there are no non-blank lines
        self.issues.append(Finding(
          self.type_checking_block_line,
          CheckId.IMPORT_GAP,
          f"no blank lines allowed between 'from typing import TYPE_CHECKING' "
          f"and 'if TYPE_CHECKING:' (found {blank_count})"
        ))


  def _classify_type_checking_import(self, node: ast.Import | ast.ImportFrom) -> int:
    """
    Classify an import inside the `TYPE_CHECKING` block to its logical block type.

    Args:
      node: the Import or ImportFrom AST node.

    Returns:
      The logical ImportBlockType constant for this import.
    """
    # a from-import carries a module and a level, which a plain import lacks
    if isinstance(node, ast.ImportFrom):
      module = node.module or ''

      # relative imports (check BEFORE module name checks to handle `from ..types`)
      if node.level > 0:
        return ImportBlockType.LOCAL

      # typing imports (from typing and from types)
      if module in ('typing', 'types'):
        return ImportBlockType.TYPING

      # project imports (first-party package configured for this consumer)
      if self.project_package and (
        module == self.project_package or module.startswith(self.project_package + '.')
      ):
        return ImportBlockType.PROJECT

      # only the top-level package decides stdlib versus third-party
      top_module = module.split('.')[0]

      # third-party imports
      if top_module in THIRD_PARTY_PACKAGES:
        return ImportBlockType.THIRD_PARTY

      # stdlib imports
      if top_module in STDLIB_MODULES:
        return ImportBlockType.STDLIB

      # assume third-party for unknown
      return ImportBlockType.THIRD_PARTY

    # a plain import (`import numpy as np`) is classified by its first dotted name alone
    if isinstance(node, ast.Import):
      for alias in node.names:
        module = alias.name.split('.')[0]

        # stdlib
        if module in STDLIB_MODULES:
          return ImportBlockType.STDLIB

        # third-party
        if module in THIRD_PARTY_PACKAGES:
          return ImportBlockType.THIRD_PARTY

        # project package
        if self.project_package and module == self.project_package:
          return ImportBlockType.PROJECT

      # assume third-party for unknown
      return ImportBlockType.THIRD_PARTY

    # unrecognised node shape -- treat as third-party so ordering stays permissive
    return ImportBlockType.THIRD_PARTY


  def _check_type_checking_block_blank_lines(self) -> None:
    """
    Check blank line rules between import blocks inside TYPE_CHECKING.

    Per guidelines: import blocks inside TYPE_CHECKING must also be separated
    by a single blank line, just like regular import blocks.
    """
    # guard: no TYPE_CHECKING block in the file
    if not self.has_type_checking_block:
      return

    # collect imports inside the `TYPE_CHECKING` block
    # exclude the `from typing import TYPE_CHECKING` import itself (it's not inside the block)
    # include both ast.Import and ast.ImportFrom nodes
    tc_imports = [(lineno, node) for lineno, block_type, node in self.imports
                  if block_type == ImportBlockType.TYPE_CHECKING
                  and isinstance(node, (ast.Import, ast.ImportFrom))
                  and lineno != self.type_checking_import_line]

    # guard: fewer than two imports inside the TYPE_CHECKING block, no pair to check
    if len(tc_imports) < 2:
      return

    # classify each import and check blank lines between different blocks
    prev_line, prev_node = tc_imports[0]
    prev_block = self._classify_type_checking_import(prev_node)

    # a parenthesised import ends where its parentheses close, not on its first line
    def get_end_line(import_node: ast.Import | ast.ImportFrom, start_line: int) -> int:
      return import_node.end_lineno if import_node.end_lineno else start_line

    # the same one-blank-line boundary rule applies inside the TYPE_CHECKING block
    for lineno, node in tc_imports[1:]:
      block_type = self._classify_type_checking_import(node)

      # spacing is prescribed only at a block boundary; same-block imports stay adjacent
      if block_type != prev_block:
        # use the end line of previous import for multi-line imports
        prev_end_line = get_end_line(prev_node, prev_line)

        # the boundary width is what the rule prescribes, so the gap is measured line by line
        blank_count = 0
        for check_line in range(prev_end_line + 1, lineno):
          if check_line <= len(self.source_lines):
            line_content = self.source_lines[check_line - 1].strip()
            if not line_content:
              blank_count += 1

        # should be exactly 1 blank line between different blocks
        if blank_count == 0:
          self.issues.append(Finding(
            lineno,
            CheckId.IMPORT_GAP,
            f"missing blank line before {ImportBlockType.NAMES.get(block_type, 'unknown')} "
            f"import block inside TYPE_CHECKING"
          ))
        elif blank_count > 1:
          self.issues.append(Finding(
            lineno,
            CheckId.IMPORT_GAP,
            f"too many blank lines ({blank_count}) before {ImportBlockType.NAMES.get(block_type, 'unknown')} "
            f"import block inside TYPE_CHECKING (expected 1)"
          ))

      # the current import becomes the reference point for the next one
      prev_line = lineno
      prev_block = block_type
      prev_node = node


  def _check_type_checking_block_order(self) -> None:
    """
    Check import block ordering inside TYPE_CHECKING.

    Per guidelines: imports inside TYPE_CHECKING must follow the same block order
    as regular imports: typing -> stdlib -> third-party -> project -> local.
    """
    # guard: no TYPE_CHECKING block in the file
    if not self.has_type_checking_block:
      return

    # collect imports inside the `TYPE_CHECKING` block (same filter as blank-line check)
    tc_imports = [(lineno, node) for lineno, block_type, node in self.imports
                  if block_type == ImportBlockType.TYPE_CHECKING
                  and isinstance(node, (ast.Import, ast.ImportFrom))
                  and lineno != self.type_checking_import_line]

    # guard: fewer than two imports inside the TYPE_CHECKING block, no order to break
    if len(tc_imports) < 2:
      return

    # classify each import and track the highest block type seen so far
    highest_block = self._classify_type_checking_import(tc_imports[0][1])

    # a block type lower than the highest seen means the ordering was broken
    for lineno, node in tc_imports[1:]:
      block_type = self._classify_type_checking_import(node)

      # a block below the highest seen means the ordering was broken at this import
      if block_type < highest_block:
        self.issues.append(Finding(
          lineno,
          CheckId.IMPORT_ORDER,
          f"import block order violation inside TYPE_CHECKING: "
          f"{ImportBlockType.NAMES.get(block_type, 'unknown')} import after "
          f"{ImportBlockType.NAMES.get(highest_block, 'unknown')} block"
        ))
      elif block_type > highest_block:
        highest_block = block_type


  def _check_multiline_format(self) -> None:
    """
    Check multi-line format rules for project/local imports.

    Per guidelines: For imports from the project package or for local package imports
    always use multi-line with parentheses except for one item imports.
    """

    # Domain(pytool.import-discipline):
    # # Multi-item import layout
    # An import that names more than one symbol from the project's own package or from a
    # relative (local) module is always written across multiple lines inside parentheses,
    # never packed onto one line -- even when the whole statement would fit under the line
    # length limit. A single-item import from those same sources is exempt: the
    # parenthesized form only earns its keep once there is more than one name to align.

    for lineno, block_type, node in self.imports:
      # only from-imports can pack several names onto one line
      if not isinstance(node, ast.ImportFrom):
        continue

      # to determine if this is a project or local import
      # for TYPE_CHECKING block imports, we need to re-classify to check the actual type
      is_project_or_local = block_type in (ImportBlockType.PROJECT, ImportBlockType.LOCAL)

      # also check imports inside `TYPE_CHECKING` block
      if block_type == ImportBlockType.TYPE_CHECKING:
        module = node.module or ''

        # the guarded block flattens block types, so a project import is re-detected by module
        if self.project_package and (
          module == self.project_package or module.startswith(self.project_package + '.')
        ):
          is_project_or_local = True
        # likewise a relative import is recovered from its level
        elif node.level > 0:
          is_project_or_local = True

      # the rule covers project and local imports only
      if not is_project_or_local:
        continue

      # a single-name import is exempt from the multi-line form
      if len(node.names) <= 1:
        continue

      # check if this is a multi-line import (uses parentheses)
      # a single-line import will have the same start and end line
      start_line = node.lineno
      end_line = node.end_lineno or node.lineno

      # the names list must open with a parenthesis; a backslash continuation spans lines without one
      statement = ' '.join(self.source_lines[start_line - 1:end_line])
      names_part = statement.split(' import ', 1)[-1].lstrip(' \\')
      is_parenthesised = names_part.startswith('(')

      # a multi-item import on one line, or wrapped without parentheses, misses the required form
      if start_line == end_line or not is_parenthesised:
        module = node.module or ''
        if node.level > 0:
          # relative import
          dots = '.' * node.level
          module_str = f"{dots}{module}" if module else dots
        else:
          module_str = module

        # the message lists the imported names so the fix is mechanical
        names = [alias.name for alias in node.names]
        self.issues.append(Finding(
          lineno,
          CheckId.IMPORT_LAYOUT,
          f"project/local import with multiple items must use multi-line format with parentheses: "
          f"'from {module_str} import {', '.join(names)}'"
        ))


  def _skip_module_docstring(self, header_end_line: int) -> int:
    """
    Advance a header end-line past a module docstring that follows it.

    Args:
      header_end_line: 1-indexed line where the leading comment block ends.

    Returns:
      The 1-indexed line where the docstring closes, or `header_end_line` unchanged
      when no docstring follows the header.
    """
    idx = header_end_line
    while idx < len(self.source_lines) and not self.source_lines[idx].strip():
      idx += 1

    # no docstring follows: nothing there, or what is there does not open a docstring
    if idx >= len(self.source_lines):
      return header_end_line
    opener = self.source_lines[idx].strip()

    # no docstring follows: the first non-blank line does not open a docstring fence
    if (fence := next((mark for mark in ('"""', "'''") if opener.startswith(mark)), None)) is None:
      return header_end_line

    # a one-line docstring closes on its own line; otherwise scan forward for the closing fence
    if len(opener) > len(fence) and opener.endswith(fence):
      return idx + 1
    for scan in range(idx + 1, len(self.source_lines)):
      if fence in self.source_lines[scan]:
        return scan + 1
    return header_end_line


  def _check_copyright_spacing(self) -> None:
    """
    Check for exactly 1 blank line between copyright comment and imports.

    The copyright header is a block of consecutive comment lines at the start
    of the file. There must be exactly 1 blank line between the last copyright
    comment line and the first import statement.
    """
    # guard: file has no imports
    if self.first_import_line is None:
      return

    # find the end of the copyright comment block
    # copyright is a consecutive block of comment lines starting from line 1
    copyright_end_line = 0
    for line_idx, line in enumerate(self.source_lines):
      line_content = line.strip()

      # copyright lines start with #
      if line_content.startswith('#'):
        copyright_end_line = line_idx + 1  # 1-indexed
      else:
        # the first non-comment line ends the copyright block
        break

    # guard: file has no copyright header
    if copyright_end_line == 0:
      return

    # a classless module may open with a module docstring between the header and the imports;
    # the spacing rule applies below it, so advance the header end past it
    copyright_end_line = self._skip_module_docstring(copyright_end_line)

    # anything but a blank ends the gap, so the count stops at the first such line
    blank_count = 0
    for check_line in range(copyright_end_line + 1, self.first_import_line):
      if check_line <= len(self.source_lines):
        line_content = self.source_lines[check_line - 1].strip()
        if not line_content:
          blank_count += 1
        else:
          # found non-blank content between copyright and import
          break

    # require exactly 1 blank line between copyright and imports
    if blank_count != 1:
      self.issues.append(Finding(
        self.first_import_line,
        CheckId.IMPORT_GAP,
        f"expected exactly 1 blank line between copyright comment and imports (found {blank_count})"
      ))


  def _check_trailing_blank_lines(self) -> None:
    """
    Check for exactly 2 blank lines between imports and code.

    The codebase uses separator lines (# ---...) before class definitions.
    There must be exactly 2 blank lines between the last import and either
    the separator line or the first code line.
    """
    # guard: file has no imports or no code after them
    if self.first_code_line is None or self.last_import_line == 0:
      return

    # a separator ends the gap the same way code does and is the line reported instead
    blank_count = 0
    separator_line = None
    for check_line in range(self.last_import_line + 1, self.first_code_line):
      if check_line <= len(self.source_lines):
        line_content = self.source_lines[check_line - 1].strip()
        if line_content.startswith('# ---'):
          separator_line = check_line
          break

        # found non-blank, non-separator content (e.g., comment)
        if line_content:
          break
        blank_count += 1

    # require exactly 2 blank lines before separator or code
    if blank_count != 2:
      target_line = separator_line if separator_line else self.first_code_line
      self.issues.append(Finding(
        target_line,
        CheckId.IMPORT_GAP,
        f"expected exactly 2 blank lines after imports before code/separator (found {blank_count})"
      ))


  def _check_future_annotations(self) -> None:
    """
    Check that `from __future__ import annotations` is present.

    Per guidelines: each Python file MUST contain `from __future__ import annotations`.
    Skip __init__.py files as they are mainly for re-exporting.
    """

    # Domain(pytool.import-discipline):
    # # Mandatory header shape
    # Every source file, except a package's own `__init__.py`, opens with a
    # `from __future__ import annotations` import and carries an `if TYPE_CHECKING:` guarded
    # block, whether or not the file currently needs a forward reference -- the shape is
    # required uniformly so a later edit that does need one never has to retrofit the
    # header. An `__init__.py` is exempt from both because its role is re-exporting
    # symbols, not declaring new forward-referenced types. The header itself is bounded by
    # blank-line counts: exactly one blank line separates a leading comment header (and any
    # module docstring below it) from the first import, and exactly two blank lines
    # separate the last import from the first line of code or from a section separator.

    # an `__init__.py` file is exempt from this rule
    if self.is_init_file:
      return

    # the import is mandatory, so its absence is reported against the file header
    if not self.has_future_annotations:
      self.issues.append(Finding(
        1,
        CheckId.IMPORT_HEADER,
        "missing required 'from __future__ import annotations' import"
      ))


  def _check_type_checking_block(self) -> None:
    """
    Check that the `if TYPE_CHECKING`:block is present.

    Per guidelines: each Python file MUST contain the `if TYPE_CHECKING` block.
    Skip __init__.py files as they are mainly for re-exporting.
    """
    # an `__init__.py` file is exempt from this rule
    if self.is_init_file:
      return

    # the block is mandatory, so its absence is reported against the file header
    if not self.has_type_checking_block:
      self.issues.append(Finding(
        1,
        CheckId.IMPORT_HEADER,
        "missing required 'if TYPE_CHECKING:' block"
      ))


  def _check_init_export_style(self) -> None:
    """
    Check that a package init exports names only in the layouts the project allows.

    A layout list that is empty or names an unknown layout is reported as a finding instead of disabling the check.
    """

    # Domain(pytool.import-discipline):
    # # How a package hands out its names
    # A package may hand out the names of its modules in two layouts: taking everything each module exports, or
    # importing the names explicitly and listing the public names by hand. The project setting lists the layouts it
    # allows, one or both; without the setting both are legal. A package passes when every layout it uses is
    # listed, so listing both accepts a package that mixes them. Where taking everything is not allowed, each
    # take-everything import from the package's own modules is reported. Where importing names explicitly is not
    # allowed, each explicit import of a name from the package's own modules and the hand-written list of public
    # names are reported. Where the explicit layout is allowed, a package that imports names from its own modules
    # must carry the list of public names. An empty list of layouts, or any value other than the two layouts, one
    # that is not text included, is reported once per package, so a misspelt value never switches the rule off in
    # silence.
    # An import counts as taken from the package's own modules only when it is written relative to the package
    # itself, and never when it sits in the guarded block meant for type checking alone. Imports from anywhere
    # outside the package, a parent package included, are not part of the hand-out and are judged by neither
    # layout. An own-module import counts wherever it stands at the top level of the file, also inside compound
    # constructs and in the else branch of a type-only guard; an import made inside a function or a class is not
    # part of the hand-out, and neither is a list of public names written there.

    # guard: only a package init is judged, and only when the project listed its layouts
    if not self.is_init_file or self.init_export_styles is None:
      return

    # guard: a list naming no layout, or an unknown one, is reported instead of being read as "no rule"
    unknown = [ style for style in self.init_export_styles if style not in INIT_EXPORT_STYLES ]
    if unknown or not self.init_export_styles:
      self.issues.append(Finding(
        1,
        CheckId.IMPORT_FORM,
        f"unknown init_export_style {list(self.init_export_styles)!r}; "
        f"expected a list drawn from {', '.join(INIT_EXPORT_STYLES)}"
      ))
      return

    # the imports that name what they take from the package's own modules, in source order
    named = sorted(
      node.lineno for node in self.own_imports if not any(alias.name == '*' for alias in node.names)
    )
    allowed = ', '.join(repr(style) for style in INIT_EXPORT_STYLES if style in self.init_export_styles)

    # without the explicit layout, no explicit name import from the package's own modules and no `__all__`
    if INIT_EXPORT_EXPLICIT not in self.init_export_styles:
      for lineno in named:
        self.issues.append(Finding(
          lineno,
          CheckId.IMPORT_FORM,
          f"package exports go through 'from .submodule import *' (init_export_style allows {allowed})"
        ))
      if self.all_line is not None:
        self.issues.append(Finding(
          self.all_line,
          CheckId.IMPORT_FORM,
          f"'__all__' is not written in a package init (init_export_style allows {allowed})"
        ))

    # without the wildcard layout, no wildcard import from the package's own modules
    if INIT_EXPORT_WILDCARD not in self.init_export_styles:
      for node in self.own_imports:
        # an import that names what it takes is the explicit layout, judged below
        if node.lineno in named:
          continue
        self.issues.append(Finding(
          node.lineno,
          CheckId.IMPORT_FORM,
          f"package exports go through explicit name imports and '__all__' (init_export_style allows {allowed})"
        ))

    # with the explicit layout allowed, names imported from the package's own modules need `__all__`
    if INIT_EXPORT_EXPLICIT in self.init_export_styles and named and self.all_line is None:
      self.issues.append(Finding(
        named[0],
        CheckId.IMPORT_FORM,
        f"a package init that imports names must list them in '__all__' (init_export_style allows {allowed})"
      ))


  def _check_wildcard_import_position(self) -> None:
    """
    Check that wildcard imports in __init__.py files are properly positioned.

    Per guidelines: wildcard imports in __init__.py must come after
    `from __future__ import annotations` and before any other imports.
    """
    # the rule covers `__init__.py` files only
    if not self.is_init_file:
      return

    # a wildcard is judged against the future import above it and the first ordinary import below
    wildcard_imports: list[tuple[int, ast.ImportFrom]] = []
    future_import_line: int | None = None
    first_non_future_non_wildcard_line: int | None = None

    # sort the imports into the three roles the position rule is expressed in
    for lineno, block_type, node in self.imports:
      # TYPE_CHECKING block imports play no role in the position rule
      if block_type == ImportBlockType.TYPE_CHECKING:
        continue

      # the future import is the lower bound for every wildcard
      if block_type == ImportBlockType.FUTURE:
        future_import_line = lineno
        continue

      # wildcards are collected, not judged in place, because their bounds are not known yet
      if isinstance(node, ast.ImportFrom):
        if any(alias.name == '*' for alias in node.names):
          wildcard_imports.append((lineno, node))
          continue

      # the first ordinary import is the upper bound for every wildcard
      if first_non_future_non_wildcard_line is None:
        first_non_future_non_wildcard_line = lineno

    # with both bounds known, every wildcard is judged against them
    for lineno, node in wildcard_imports:
      # the future import must stay the first statement of the file
      if future_import_line is not None and lineno < future_import_line:
        self.issues.append(Finding(
          lineno,
          CheckId.IMPORT_ORDER,
          "wildcard import must come after 'from __future__ import annotations'"
        ))

      # re-exports go first so nothing imported below can shadow them
      if first_non_future_non_wildcard_line is not None and lineno > first_non_future_non_wildcard_line:
        self.issues.append(Finding(
          lineno,
          CheckId.IMPORT_ORDER,
          "wildcard import must come before any other non-future imports in __init__.py"
        ))


  def _package_relative_path(self) -> str | None:
    """
    Return the analyzed file's path from the first-party package directory down.

    Returns:
      The forward-slash path starting at the package directory, e.g. `myapp/core/math/values.py`, or `None` when
      the file is not inside the package.
    """

    # Domain(pytool.import-discipline):
    # # First-party package membership
    # A file belongs to the first-party package only when its path, taken from the project root (the
    # directory holding `pyproject.toml`), starts inside the package directory -- either at the root
    # itself or under `src/`. A tree elsewhere that repeats the package's directory names, such as a
    # test tree mirroring the sources, is not part of the package, so its imports of the package are
    # imports of an outsider and never imports from a parent. Without a known project root there is
    # nothing to measure from, so the first package-named segment anywhere in the path anchors the file.

    # backslashes would break the dotted conversion on a windows checkout
    norm_path = (self.file_path or '').replace('\\', '/')

    # without a known project root the first package segment anywhere in the path anchors it
    if not self.project_root:
      pkg_idx = norm_path.find(f"/{self.project_package}/")
      return None if pkg_idx == -1 else norm_path[pkg_idx + 1:]

    # only the package directory at the project root or under src/ holds package modules; a tree
    # elsewhere repeating its name, such as a test tree mirroring the sources, is not the package
    root_rel = Path(os.path.relpath(norm_path, self.project_root)).as_posix().removeprefix('src/')
    return root_rel if root_rel.startswith(f"{self.project_package}/") else None


  def _check_parent_module_imports(self) -> None:
    """
    Check that files do not import from their parent module.

    Per guidelines: submodules should not import from parent modules.
    For example, `myapp.core.math` should not import from `myapp.core`,
    and relative imports should not go up to the parent package.
    Sibling imports like `from ..entity import X` are allowed.
    """

    # Domain(pytool.import-discipline):
    # # Wildcard placement and parent-import ban
    # A wildcard import is legal only inside a package's own `__init__.py`, and only in one
    # position there: after the mandatory `__future__` import and before every other import,
    # since its purpose is re-exporting the package's public surface before anything else is
    # pulled in. Separately, no submodule may import from an ancestor package -- neither by
    # its absolute dotted name nor by a relative import whose dot-count walks up past the
    # submodule's own package -- because that direction of dependency inverts the package
    # hierarchy. A sibling import (`from ..entity import X` reaching a cousin package, not
    # an ancestor) stays allowed; only imports that resolve to a strict prefix of the
    # current package's own dotted path are rejected.

    # guard: no file path to locate the package from
    if not self.file_path:
      return

    # guard: no project package configured or detected -- the check has no root to anchor on
    if not self.project_package:
      return

    # guard: file lies outside the project package; inside, its path runs from the package directory down
    if (rel_path := self._package_relative_path()) is None:
      return

    # the extension is filesystem noise; a module name has none
    if rel_path.endswith('.py'):
      rel_path = rel_path[:-3]

    # a package init is the package itself, not a submodule of it
    if rel_path.endswith('/__init__'):
      rel_path = rel_path[:-9]  # remove "/__init__"

    # dotted form lets the file's package be compared against import targets
    current_module = rel_path.replace('/', '.')  # e.g., "myapp.core.math.values"

    # parent detection works by prefix, so the dotted path is split once
    parts = current_module.split('.')

    # guard: top-level module, it has no parent package
    if len(parts) < 2:
      return

    # for a file like myapp/core/math/values.py, the package is myapp.core.math
    # and the parent package is myapp.core
    package_parts = parts[:-1]  # e.g., ["myapp", "core", "math"]

    # guard: package sits directly under the root, there is no parent package to import from
    if len(package_parts) < 2:
      return

    # judge each from-import for a climb to an ancestor package
    for lineno, _, node in self.imports:
      # a plain import names no package to climb
      if not isinstance(node, ast.ImportFrom):
        continue

      # a waiver on the import exempts it from the parent-import ban
      if _has_waiver(self.source_lines, lineno):
        continue

      # an absolute import names the ancestor directly
      if node.level == 0 and node.module:
        import_parts = node.module.split('.')

        # check if import is from a parent package
        # e.g., for myapp/core/math/values.py (package: myapp.core.math)
        # importing from myapp.core is a parent import
        for depth in range(1, len(package_parts)):
          parent_parts = package_parts[:depth]
          if import_parts == parent_parts:
            self.issues.append(Finding(
              lineno,
              CheckId.IMPORT_FORM,
              f"import from parent module '{node.module}' is not allowed"
            ))
            break

      # a relative import reaches an ancestor through its dot count
      elif node.level > 0:
        # calculate the target package after going up `level` levels
        # e.g., for myapp/core/math/values.py (package: myapp.core.math)
        # level 1 = from current package (from .X import Y) - stays in myapp.core.math
        # level 2 = go up 1 level (from ..X import Y) - goes to myapp.core, then add X
        # level 3 = go up 2 levels (from ...X import Y) - goes to myapp, then add X

        # guard: level exceeds package depth
        if node.level > len(package_parts):
          continue

        # calculate the base package after going up (level - 1) levels
        # level 1: stay at package_parts (no going up)
        # level 2: go up 1 level
        # level 3: go up 2 levels
        levels_up = node.level - 1
        base_parts = package_parts[:len(package_parts) - levels_up]

        # if there's a module specified, add it to get the target
        if node.module:
          target_parts = base_parts + node.module.split('.')
        else:
          # no module means importing directly from the base (from .. import X)
          target_parts = base_parts

        # check if the target is a parent of the current package
        # a parent is any prefix of package_parts (excluding the full package itself)
        for depth in range(1, len(package_parts)):
          parent_parts = package_parts[:depth]
          if target_parts == parent_parts:
            if node.module:
              self.issues.append(Finding(
                lineno,
                CheckId.IMPORT_FORM,
                f"relative import from parent module '{'.' * node.level}{node.module}' "
                f"resolves to '{'.'.join(target_parts)}' which is not allowed"
              ))
            else:
              self.issues.append(Finding(
                lineno,
                CheckId.IMPORT_FORM,
                f"relative import from parent module (level {node.level}) is not allowed"
              ))
            break


  def analyze(self) -> list[Finding]:
    """
    Run all checks and return a list of issues.

    Returns:
      List of `Finding` tuples for each issue found, each carrying its line, check and message.
    """
    self._check_future_annotations()
    self._check_type_checking_block()
    self._check_copyright_spacing()
    self._check_import_order()
    self._check_blank_lines()
    self._check_type_checking_separation()
    self._check_type_checking_adjacency()
    self._check_type_checking_block_blank_lines()
    self._check_type_checking_block_order()
    self._check_multiline_format()
    self._check_wildcard_import_position()
    self._check_init_export_style()
    self._check_parent_module_imports()
    self._check_trailing_blank_lines()

    # report in source order so the caller can print findings top-down
    return sorted(self.issues, key = lambda issue: issue.line)


# ----------------------------------------------------------------------------------------
class CodeFormatAnalyzer:
  """
  Analyzer for source-file conformance to the project's formatting and commenting guidelines.

  Collects findings about the layout, comments, docstring content and banned constructs of one module. The
  line-length, indentation, block-comment, language and `assert` checks can each be switched off.

  Attributes:
    source_lines: Lines of the module under check.
    max_line_length: Longest code or comment line accepted before a line-length finding.
    is_init_file: Whether the module is an `__init__.py` file.
    check_line_length: Whether line lengths are checked.
    check_indentation: Whether indentation is checked.
    check_assert: Whether `assert` statements are reported.
    check_block_comments: Whether code blocks must open with a purpose comment.
    check_language: Whether comments and docstrings must be written in an allowed language.
    allowed_languages: Languages admitted in comments and docstrings; English by default.
    allowed_scripts: Writing systems used by the allowed languages.
    spec_link_dirs: Spec directories, each ending in one slash, whose files comments and docstrings may not name.
    tree: Parsed module, or `None` when the checks that need it are skipped.
    issues: Findings collected so far, in the order they were reported.
  """

  def __init__(self,
               source_lines: list[str],
               *,
               max_line_length: int = 117,
               is_init_file: bool = False,
               check_line_length: bool = True,
               check_indentation: bool = True,
               check_assert: bool = True,
               check_block_comments: bool = True,
               check_language: bool = True,
               allowed_languages: list[str] | None = None,
               spec_link_paths: list[str] | None = None,
               tree: ast.AST | None = None):
    """
    Create an analyzer that checks one module against the formatting and commenting rules.

    Args:
      source_lines: list of source code lines.
      max_line_length: maximum allowed line length.
      is_init_file: whether this is an __init__.py file.
      check_line_length: whether to check line length.
      check_indentation: whether to check indentation.
      check_assert: whether to check for assert statements.
      check_block_comments: whether to check purpose comments on code blocks.
      check_language: whether to check the language of comments and docstrings.
      allowed_languages: languages admitted in comments and docstrings; `None` means English.
      spec_link_paths: spec directories whose `.md` paths comments and docstrings may not name; empty means off.
      tree: parsed module AST; the block-comment check is skipped without it.
    """
    # lines of the module under check, scanned by every line-based rule
    self.source_lines = source_lines
    # longest code or comment line accepted before a line-length finding
    self.max_line_length = max_line_length
    # an `__init__.py` is held to the package-file rules
    self.is_init_file = is_init_file
    # switches for the individual rules this analyzer runs
    self.check_line_length = check_line_length
    self.check_indentation = check_indentation
    self.check_assert = check_assert
    self.check_block_comments = check_block_comments
    self.check_language = check_language
    # languages comments and docstrings may be written in
    self.allowed_languages = allowed_languages if allowed_languages is not None else ['english']
    # writing systems the allowed languages use, derived once for the language check
    self.allowed_scripts = _scripts_for_languages(self.allowed_languages)
    # spec directories, each with exactly one trailing slash, whose files comments may not point at
    self.spec_link_dirs = [
      entry.strip().removeprefix('./').rstrip('/') + '/'
      for entry in (spec_link_paths or []) if entry.strip().removeprefix('./').rstrip('/')
    ]
    # parsed module, needed by the block-comment check
    self.tree = tree
    # findings collected with their line and check
    self.issues: list[Finding] = []


  def _check_line_length(self) -> None:
    """
    Check that code and comment lines do not exceed the maximum length.

    Skip empty lines, lines inside docstrings, long string literals, and lines carrying a URL.
    """
    in_docstring = False
    docstring_delimiter = None

    # the limit covers code and comment lines but not docstrings, so docstring state is tracked while scanning
    for idx, line in enumerate(self.source_lines):
      line_num = idx + 1
      stripped = line.strip()

      # track docstring state
      if not in_docstring:
        if stripped.startswith(('"""', "'''")):
          docstring_delimiter = stripped[:3]

          # a single-line docstring opens and closes on this line, so no docstring state is entered
          if len(stripped) > 3 and stripped.endswith(docstring_delimiter):
            continue
          in_docstring = True
          continue
      else:
        if docstring_delimiter and stripped.endswith(docstring_delimiter):
          in_docstring = False
          docstring_delimiter = None
        continue

      # empty lines are not measured; comment-only lines are, like any other line
      if not stripped:
        continue

      # a line carrying a URL is exempt from the width limit
      if any(scheme in line for scheme in _URL_SCHEMES):
        continue

      # a long string literal line is exempt from the width limit
      if stripped.startswith(('"', "'")):
        continue

      # only a code or comment line reaches this point, so its width is the finding
      if len(line) > self.max_line_length:
        self.issues.append(Finding(
          line_num,
          CheckId.LINE_LENGTH,
          f"line exceeds {self.max_line_length} chars ({len(line)} chars)"
        ))


  def _check_indentation(self) -> None:
    """
    Check that indentation uses two spaces.

    Per guidelines: use two spaces for indentation.
    """

    # Domain(pytool.code-discipline):
    # # Two-space indentation
    # The project's indentation unit is two spaces, never a tab. A line that begins with a
    # tab breaks the rule, and so does a block line indented by exactly one space, which is
    # a broken two-space step. A continuation line inside a multi-line expression is outside
    # the rule: its indentation exists to align with an opening bracket or a wrapped
    # argument, not to mark a new block, so its width is free.

    for idx, line in enumerate(self.source_lines):
      line_num = idx + 1

      # an empty line carries nothing to check
      if not line.strip():
        continue

      # the indent width decides whether this line broke the two-space step
      leading_spaces = len(line) - len(line.lstrip(' '))

      # a tab-indented line gets the tab finding instead of the width check
      if line.startswith('\t'):
        self.issues.append(Finding(
          line_num,
          CheckId.INDENT,
          "line uses tabs for indentation instead of spaces"
        ))
        continue

      # check if indentation is multiple of 2 (allowing for continuation lines)
      # continuation lines can have odd indentation for alignment
      # only a single leading space is flagged as clearly wrong indentation
      if leading_spaces == 1:
        self.issues.append(Finding(
          line_num,
          CheckId.INDENT,
          "indentation should use two spaces (found 1 space)"
        ))


  def _check_named_arg_spacing(self) -> None:
    """
    Check spacing around = in function calls with named arguments.

    Per guidelines: always put spaces around '=' in function calls with named arguments.
    """

    # Domain(pytool.code-discipline):
    # # Spaced named-argument equals
    # A named argument in a function call carries spaces around its `=`, written
    # `func(width = 10)` rather than `func(width=10)` -- the opposite of the tight spacing
    # ordinary Python style guides recommend for keyword arguments, but consistent with how
    # this project treats every `=` as a readable assignment rather than a syntactic
    # attachment. The rule targets call sites only: a function or class definition's own
    # parameter defaults, a plain assignment statement, and a decorator line are excluded,
    # since those `=` signs are declaring a default or binding a name rather than passing
    # one.

    # pattern for named arguments without spaces: name=value (but not ==, !=, <=, >=)
    # this is a simplified check - full check would require AST analysis
    named_arg_pattern = re.compile(r'[a-zA-Z_][a-zA-Z0-9_]*=[^=]')

    # docstring prose carries `name=value` shapes, so scan state must exclude it
    in_docstring = False
    docstring_delimiter = None

    # only executable call lines are candidates; definitions and assignments are filtered out
    for idx, line in enumerate(self.source_lines):
      line_num = idx + 1
      stripped = line.strip()

      # track docstring state
      if not in_docstring:
        if stripped.startswith(('"""', "'''")):
          docstring_delimiter = stripped[:3]
          if not (len(stripped) > 3 and stripped.endswith(docstring_delimiter)):
            in_docstring = True
          continue
      else:
        if docstring_delimiter and stripped.endswith(docstring_delimiter):
          in_docstring = False
          docstring_delimiter = None
        continue

      # a comment line is not code
      if stripped.startswith('#'):
        continue

      # a function definition line is exempt from the call-argument rule
      if stripped.startswith(('def ', 'async def ')):
        continue

      # a class definition line is exempt from the call-argument rule
      if stripped.startswith('class '):
        continue

      # an assignment statement is exempt from the call-argument rule
      if re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*\s*=\s*', stripped):
        continue

      # a decorator line is exempt from the call-argument rule
      if stripped.startswith('@'):
        continue

      # one finding per line keeps the report readable when a call has several tight args
      for match in named_arg_pattern.findall(line):
        # a dictionary-like line is exempt from the call-argument rule
        if ':' in line and '{' in line:
          continue
        self.issues.append(Finding(
          line_num,
          CheckId.ARG_SPACING,
          f"named argument should have spaces around '=' (found '{match[:-1]}')"
        ))
        break  # only report the first issue per line


  def _check_blank_lines_between_methods(self) -> None:
    """
    Check blank line rules between methods in classes.

    Per guidelines: use exactly 2 blank lines between any class method and other code.
    """

    # Domain(pytool.code-discipline):
    # # Method spacing
    # The guideline norm is that a method definition inside a class is preceded by exactly two
    # blank lines, unless it is the class's very first member (right after the class header or
    # the class's own docstring, which need no gap before the first method). Conformance to
    # this norm is judged at review, not enforced by the automated style checks: line text
    # alone cannot reliably tell where a method really begins, so a mechanical verdict on the
    # spacing would flag correct code or pass wrong code.

    in_class = False
    class_indent = 0
    prev_non_blank_line = 0
    blank_count = 0
    in_docstring = False
    docstring_delimiter = None

    # class and method boundaries are recovered from indentation as the scan advances
    for idx, line in enumerate(self.source_lines):
      line_num = idx + 1
      stripped = line.strip()

      # track docstring state
      if not in_docstring:
        if stripped.startswith(('"""', "'''")):
          docstring_delimiter = stripped[:3]
          if not (len(stripped) > 3 and stripped.endswith(docstring_delimiter)):
            in_docstring = True
          prev_non_blank_line = line_num
          blank_count = 0
          continue
      else:
        if docstring_delimiter and stripped.endswith(docstring_delimiter):
          in_docstring = False
          docstring_delimiter = None
        prev_non_blank_line = line_num
        blank_count = 0
        continue

      # the indent width places the line relative to the enclosing class and method
      leading_spaces = len(line) - len(line.lstrip()) if stripped else 0

      # a class header resets the spacing context for the methods below it
      if stripped.startswith('class '):
        in_class = True
        class_indent = leading_spaces
        prev_non_blank_line = line_num
        blank_count = 0
        continue

      # if we're back to class indent level or less, we're out of the class
      if in_class and stripped and leading_spaces <= class_indent:
        if not stripped.startswith('class '):
          in_class = False

      # blank lines are counted, not judged, until the next method header
      if not stripped:
        blank_count += 1
        continue

      # only a method header is judged; the count before it is what the rule prescribes
      if in_class and stripped.startswith(('def ', 'async def ')):
        method_indent = leading_spaces

        # should be indented more than class
        if method_indent > class_indent:
          # the first member after the header, a decorator, or the docstring needs no gap
          if prev_non_blank_line > 0:
            prev_stripped = self.source_lines[prev_non_blank_line - 1].strip()

            # skip check if the previous line was class def, decorator, or docstring end
            if not (prev_stripped.startswith(('class ', '@')) or
                    prev_stripped.endswith(('"""', "'''"))):
              if blank_count != 2:
                self.issues.append(Finding(
                  line_num,
                  CheckId.BLANK_LINE_GAP,
                  f"expected 2 blank lines before method (found {blank_count})"
                ))

      # the current line becomes the reference point for the next blank-line run
      prev_non_blank_line = line_num
      blank_count = 0


  def _check_silent_broad_except(self) -> None:
    """
    Flag handlers that catch `Exception` / `BaseException` / bare-except AND swallow silently.

    A handler whose declared type is `Exception`, `BaseException`, or absent (bare `except:`),
    AND whose body consists only of `pass` (after stripping comments), hides every failure
    in the protected region including `KeyboardInterrupt`, logic bugs, and the very errors
    the project's error_ledger is meant to surface. Either narrow the exception class
    (`except OSError`, `except subprocess.CalledProcessError`, …) or do something in the
    body (log, return a typed status, re-raise). Exempt with `# waiver: <reason>` on the
    line above the `except` clause when the swallow is intentional per a documented contract
    (e.g. the error-ledger contract declares `error-record` to be fire-and-forget).
    """

    # Domain(pytool.code-discipline):
    # # Silent broad-except ban
    # An exception handler is flagged only when both conditions hold together: its declared
    # type is `Exception`, `BaseException`, a tuple containing either, or the clause is a
    # bare `except:` with no type at all -- and its entire body, after stripping comments,
    # is the single statement `pass`. Either condition alone is fine: a narrow handler
    # (`except OSError`) may swallow silently when that is the documented contract, and a
    # broad handler that does real work in its body (logs, returns a typed status, re-raises)
    # is not silent. The combination is banned because it hides every failure the protected
    # region can raise, including cancellation signals, behind no trace at all; a
    # `# waiver: <reason>` on the line above the `except` exempts an intentional swallow that
    # is part of a documented contract.

    try:
      tree = ast.parse('\n'.join(self.source_lines))
    # waiver: AST parsing failures are reported by the py_compile check; pcf must not block on them
    except SyntaxError:
      return
    for node in ast.walk(tree):
      # only exception handlers are judged
      if not isinstance(node, ast.ExceptHandler):
        continue

      # a handler that declares a narrow exception class is not a broad catch
      if not _is_broad_except_handler(node.type):
        continue

      # a handler whose body does something (log, return, re-raise) is not a silent swallow
      if not _is_silent_except_body(node.body):
        continue

      # a waiver comment exempts the handler
      if _has_waiver(self.source_lines, node.lineno):
        continue
      self.issues.append(Finding(
        node.lineno,
        CheckId.SILENT_CATCH,
        "silent broad-except: handler catches Exception/BaseException/bare-except and body is `pass` only"
        " -- narrow the exception class or do something in the body, or add a"
        " '# waiver: <reason>' comment to exempt"
      ))


  def _check_error_suppression(self) -> None:
    """
    Check for forbidden error suppression comments.

    Per project guidelines, `# type: ignore`, `# noqa`, `# pylint: disable`, and
    `# pylint: disable-next` are forbidden without explicit user approval.
    PyCharm `# noinspection` directives are ignored (not flagged).
    """

    # Domain(pytool.code-discipline):
    # # Forbidden suppression comments
    # A comment that tells a static checker to look away from the line it sits on --
    # `# type: ignore`, a bare `noqa` directive comment, `# pylint: disable`, or
    # `# pylint: disable-next` -- is rejected outright unless a `# waiver: <reason>`
    # accompanies it, because silencing the
    # checker without a stated reason hides whatever the checker was about to catch just as
    # effectively as a silent except does. A PyCharm `# noinspection` directive is treated
    # differently and never flagged: it silences the IDE's own inspection pass, not a project
    # checker, and does not carry the same risk of hiding a real defect from the pipeline
    # that gates a commit.

    suppression_pattern = re.compile(
      r'#\s*(?:type:\s*ignore|noqa|pylint:\s*disable(?:-next)?)\b'
    )

    # the tokenizer separates comments from string literals that merely look like them --
    # a fixture body carrying a directive inside a string is data, not a directive
    source = '\n'.join(self.source_lines)
    try:
      tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
      return

    # every comment token is searched; string and code tokens never carry a directive
    for tok in tokens:
      # only a real comment token can carry a directive
      if tok.type != tokenize.COMMENT:
        continue

      # the directive, if any, lives in the comment's own text
      match = suppression_pattern.search(tok.string)

      # a comment without a directive has nothing to report
      if not match:
        continue

      # the directive's line anchors both the waiver lookup and the finding
      line_num = tok.start[0]

      # a waiver comment exempts the directive
      if _has_waiver(self.source_lines, line_num):
        continue

      # an unwaived suppression is reported with the directive text it carried
      self.issues.append(Finding(
        line_num,
        CheckId.SUPPRESSION,
        f"error suppression comment found: '{match.group().strip()}'"
        " -- fix root cause or add a '# waiver: <reason>' comment to exempt"
      ))


  def _check_double_backticks(self) -> None:
    """
    Check for double backticks that should be single backticks.

    Per project guidelines, use single backticks for inline code references.
    Triple backticks (code fences) are allowed.
    """

    # Domain(pytool.docstring-schema):
    # # Single-backtick inline code
    # Inline code references in this project's documentation prose -- docstrings, comments,
    # and Domain blocks alike -- are wrapped in a single backtick, never the double-backtick
    # pair that reStructuredText uses for the same purpose. The rule holds for every line of
    # a source file, ordinary code and string literals included, not only documenting text.
    # A run of exactly two backticks is the wrong flavour; a full triple-backtick code fence
    # is a different construct entirely and is allowed.

    # match exactly two backticks that aren't preceded or followed by another backtick
    double_bt_pattern = re.compile(r'(?<!\x60)\x60\x60(?!\x60)')

    # double backticks are reStructuredText, wrong in this project's markdown flavour
    for idx, line in enumerate(self.source_lines):
      line_num = idx + 1
      if double_bt_pattern.search(line):
        self.issues.append(Finding(
          line_num,
          CheckId.COMMENT_MARKUP,
          "double backticks found -- use single backticks for inline code references"
        ))


  def _check_marker_clauses(self) -> None:
    """
    Check that `opt:`, `limit:`, and `Decision:` marker comments carry a clause.

    The whole value of these markers is the text after the colon: `opt:` names the
    assumption about code outside the marked lines on which a performance-driven
    implementation choice rests, `limit:` names the ceiling of a deliberate simplification
    and the upgrade path past it, `Decision:` states the thesis of a recorded design fork.
    A marker whose colon ends the line states none of them. Whether the clause says anything
    real is a review-phase judgement, not a checker one.

    Only real comments are scanned. The same text inside a string literal is not a marker;
    inside a docstring it is a `doc-marker` finding and is reported by that check instead.
    """

    # Domain(pytool.marker-grammar):
    # # Marker clause requirement
    # Three annotation markers exist entirely for the text after their colon: `opt:` names the
    # assumption about code outside the marked lines on which a performance-driven choice
    # rests, never the speed it wins, `limit:` names the ceiling of a deliberate simplification
    # together with its upgrade path, and `Decision:` states the thesis of a real design fork.
    # A marker whose colon ends the comment line states none of these things and is rejected
    # outright; whether the clause that is present actually names a real assumption, ceiling,
    # or fork is left to the review that reads the source, not decided here.

    # the tokenizer separates comments from string literals that merely look like them
    source = '\n'.join(self.source_lines)
    try:
      tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
      return

    # a marker whose colon ends the comment carries no clause at all
    for token in tokens:
      # only real comments carry markers
      if token.type != tokenize.COMMENT:
        continue
      match = EMPTY_MARKER_CLAUSE_RE.search(token.string)
      if match:
        self.issues.append(Finding(
          token.start[0],
          CheckId.MARKER_CLAUSE,
          f"marker '# {match.group(1)}:' carries no clause; state what it annotates"
        ))


  def _check_cache_markers(self) -> None:
    """
    Check that a definition under a `functools` cache decorator carries an `opt:` clause.

    A cache is correct only while an assumption about code outside it holds -- which inputs
    the stored value depends on, what invalidates it -- and the canon requires that
    assumption to be named in an `# opt:` marker in the comment block directly above the
    decorator stack. A `# waiver:` covering the first decorator line, with the reach every
    waiver has, exempts the definition. Whether the clause names the real assumption is a
    review-phase judgement.
    """

    # Domain(pytool.marker-grammar):
    # # Cache marker requirement
    # An `opt:` marker names the assumption a performance-driven choice rests on, and a cache
    # is the canonical case: the value it stores goes stale the moment the code it was built
    # for changes, and nothing in the source says so unless the marker does. A decorator
    # named `cache`, `lru_cache`, or `cached_property` -- bare or qualified, called or not --
    # is therefore rejected unless the contiguous comment block directly above the first
    # decorator carries an `opt:` with a clause. The decorator is recognized by its final
    # name alone, so one of the same name from outside the standard library is held to the
    # same rule. A hand-rolled memo dict or precomputed table has no decorator to key on and
    # is left to the review that reads the source.

    # guard: nothing to walk without a parsed tree
    if self.tree is None:
      return

    # every definition whose decorator stack turns it into a cache
    for node in ast.walk(self.tree):
      # only function definitions carry decorators of interest
      if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        continue

      # a definition without a cache decorator needs no marker
      if not any(_decorator_name(dec) in CACHE_DECORATORS for dec in node.decorator_list):
        continue

      # the marker block is looked for above the first decorator line
      first_line = min(dec.lineno for dec in node.decorator_list)

      # a marker in the comment block above the decorator stack satisfies the rule
      if self._has_opt_marker_above(first_line):
        continue

      # a waiver covers the decorator line, by the usual waiver reach
      if _has_waiver(self.source_lines, first_line):
        continue

      # the finding anchors on the first decorator line, where the marker block should end
      self.issues.append(Finding(
        first_line,
        CheckId.CACHE_MARKER,
        f"cached '{node.name}' has no '# opt:' clause naming what the cache assumes"
      ))


  def _has_opt_marker_above(self, lineno: int) -> bool:
    """
    Check whether the contiguous comment block above a line carries an `opt:` clause.

    Args:
      lineno: 1-based line number of the line the comment block sits above.

    Returns:
      True when a comment line in that block matches an `opt:` marker with a clause.
    """
    # walk upward through the comment lines glued to the target line
    idx = lineno - 2
    while idx >= 0 and self.source_lines[idx].strip().startswith('#'):
      # this comment line is the marker
      if OPT_MARKER_RE.search(self.source_lines[idx]):
        return True
      idx -= 1
    return False


  def _check_language(self) -> None:
    """
    Check that comments and docstrings are written in a configured language.

    Every letter is admitted by the unicode script it belongs to, so the check states which
    languages a source file may speak rather than which characters it may carry. Punctuation,
    digits, symbols, and the box-drawing a separator line is made of belong to no script and
    are always allowed, as is every string literal: a quoted foreign word is data the code
    handles, not prose the reader has to follow.

    One finding per offending comment line and one per offending docstring, the latter placed
    on the line where the docstring begins. Each names the first offending letter — a sentence
    in another language is one mistake, not one per character.
    """

    # Domain(pytool.code-discipline):
    # # Configured comment and docstring languages
    # A project declares which natural languages its comments and docstrings may be written
    # in, and the check enforces it by unicode script rather than by a fixed character
    # whitelist: every language name maps to one or more script families (Latin covers every
    # Latin-alphabet language including English, Cyrillic covers Russian and Ukrainian, and
    # so on for Greek, Hebrew, Arabic, and the CJK scripts), so admitting a language admits
    # every letter that script family contains. Only letters carry a language at all --
    # digits, punctuation, symbols, and the characters a separator line is drawn from belong
    # to no script and are always allowed -- and a string literal is exempt entirely, since
    # quoted foreign text is data the code handles, not prose a reader has to follow. One
    # finding is reported per offending comment line, and one per offending docstring,
    # placed on the line where the docstring begins however many of its lines carry foreign
    # letters. Each names only the first letter that no configured language admits, because a
    # whole foreign sentence is one mistake to fix, not one per character; a
    # `# waiver: <reason>` exempts an intentional exception, and for a docstring it is looked
    # for only beside the line where the docstring begins.

    # guard: the check is off, or every script is allowed
    if not self.check_language or not self.allowed_scripts:
      return

    # the tokenizer separates real comments from string literals that merely look like them
    source = '\n'.join(self.source_lines)
    try:
      tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
      return

    # comments carry the prose a reader follows line by line
    for token in tokens:
      # string literals are data, and only comments are prose here
      if token.type != tokenize.COMMENT:
        continue
      self._report_foreign_letter(token.string, token.start[0], 'comment')

    # docstrings are prose too, and the tokenizer cannot tell one from any other literal
    for lineno, text in self._docstring_spans():
      self._report_foreign_letter(text, lineno, 'docstring')


  def _check_spec_links(self) -> None:
    """
    Check that no comment or docstring points at a spec file by its path.

    A path counts when it names a `.md` file and starts with one of the configured spec directories; the
    `<path>#D-NNN` token a `Decision:` marker carries is a link to a decision record and passes. One finding per
    path, on the line that carries it.
    """

    # Domain(pytool.code-discipline):
    # # Spec paths in comments and docstrings
    # A comment or a docstring states a rule itself and never points at the spec file that holds
    # it, because a path to a spec goes stale the moment the spec is moved or renamed and the
    # reader is left with a dead pointer instead of the rule. The check is off until the project
    # lists its spec directories. A path is a spec path only when it names a markdown file and a
    # listed directory is the whole start of it, with or without a trailing slash and ignoring a
    # leading `./`: a directory that merely appears in the middle of a path, or whose name only
    # begins like a listed one, does not count. Whether the file exists is irrelevant, since the
    # fault is the pointer, not its target. The one pointer the canon allows is the token that
    # links a recorded decision, a path followed by `#D-NNN`, because it names a stable record
    # rather than a document that can be reorganised. It is allowed only on the line of a
    # decision marker comment, where it links the recorded decision to the code. The same token
    # in any other comment, on a continuation line of a decision, or in a docstring is a finding
    # like any other spec path. String literals are never read, since a quoted path is data the
    # code handles. One finding is reported per path, on the line that carries it.

    # guard: no spec directory is configured, so the check is off
    if not self.spec_link_dirs:
      return

    # guard: a source the tokenizer cannot read leaves no comment or docstring to judge
    try:
      tokens = list(tokenize.generate_tokens(io.StringIO('\n'.join(self.source_lines)).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
      return

    # a docstring is found by the line its literal opens on; its source text keeps the physical lines
    docstring_lines = { lineno for lineno, _text in self._docstring_spans() }

    # comments on their own line; a docstring's source lines one by one, escapes and continuations kept as written
    for token in tokens:
      if token.type == tokenize.COMMENT:
        self._report_spec_links(token.string, token.start[0], in_comment = True)
      elif token.type == tokenize.STRING and token.start[0] in docstring_lines:
        for offset, line in enumerate(token.string.split('\n')):
          self._report_spec_links(line, token.start[0] + offset, in_comment = False)


  def _report_spec_links(self, text: str, lineno: int, *, in_comment: bool) -> None:
    """
    Report every spec-file path one line of prose names.

    Args:
      text: one line of a comment or a docstring.
      lineno: source line the text sits on.
      in_comment: whether the line is a comment rather than a docstring line.
    """
    # only a `Decision:` marker may carry the decision-record token
    is_decision = in_comment and text.lstrip('#').lstrip().startswith(_DECISION_MARKER)

    # each path the line names, judged on its own
    for match in _SPEC_PATH_RE.finditer(text):
      path = match.group(_SPEC_PATH_GROUP).removeprefix('./')

      # a decision-record token in a `Decision:` marker is the one link the comment canon allows
      if is_decision and match.group(_SPEC_RECORD_GROUP):
        continue

      # a path counts only when one of the spec directories is its whole start
      if any(path.startswith(directory) for directory in self.spec_link_dirs):
        self.issues.append(Finding(
          lineno,
          CheckId.SPEC_LINK,
          f"{'comment' if in_comment else 'docstring'} points at the spec file '{path}' -- "
          f"a spec path goes stale when the spec moves; state the rule itself"
        ))


  def _docstring_spans(self) -> list[tuple[int, str]]:
    """
    Collect the line and text of every module, class, and function docstring.

    Returns:
      List of (line_number, docstring_text) pairs, empty when the module did not parse.
    """
    # guard: no AST means no way to tell a docstring from any other string literal
    if self.tree is None:
      return []

    # a docstring is the first statement of a module, class, or function body
    spans: list[tuple[int, str]] = []
    for node in ast.walk(self.tree):
      # only these three bodies can open with a docstring
      if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        continue
      first = node.body[0] if node.body else None
      if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
          and isinstance(first.value.value, str)):
        spans.append((first.lineno, first.value.value))
    return spans


  def _report_foreign_letter(self, text: str, lineno: int, where: str) -> None:
    """
    Report the first letter of one prose fragment that no configured language admits.

    Args:
      text: prose to scan.
      lineno: source line the fragment starts on.
      where: fragment kind named in the message (`comment` or `docstring`).
    """
    for char in text:
      # only letters carry a language -- punctuation and symbols belong to none
      if not unicodedata.category(char).startswith('L'):
        continue
      script, candidates = _parse_letter_scripts(char)
      if candidates and self.allowed_scripts.isdisjoint(candidates):
        # the author declared the exemption on the line above
        if _has_waiver(self.source_lines, lineno):
          return
        self.issues.append(Finding(
          lineno,
          CheckId.LANGUAGE,
          f"{where} is not written in a configured language -- '{char}' is {script}, "
          f"allowed: {', '.join(self.allowed_languages)} (add '# waiver: <reason>' to exempt)"
        ))
        return


  def _check_contract_bodies(self) -> None:
    """
    Check that every `# Contract:` marker is followed by guarantee text.

    The marker line itself carries no text (canon: nothing after the colon); the guarantee
    lives on the following `#` lines. A bare marker with no comment line after it, or with
    an empty comment line, states no guarantee at all. Whether the guarantee text names a
    real caller-visible invariant is a review-phase judgement, not a checker one.

    Only real comments are scanned; the same text inside a string literal is not a marker.
    """

    # Domain(pytool.marker-grammar):
    # # Contract marker body requirement
    # A `# Contract:` marker line carries no text of its own -- the colon ends the line by
    # design -- so the guarantee it records must live on the very next `#` comment line.
    # A bare marker with nothing after it, or followed by a comment line that is itself
    # empty once its leading `#` is stripped, states no guarantee at all and is rejected;
    # only the review that reads the guarantee text judges whether it names a real
    # caller-visible invariant.

    # the tokenizer separates comments from string literals that merely look like them
    source = '\n'.join(self.source_lines)
    try:
      tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
      return

    # map each comment's line number to its text so the body lookup is O(1)
    comment_lines = {
      token.start[0]: token.string
      for token in tokens
      if token.type == tokenize.COMMENT
    }

    # a contract marker whose next line is not a comment with text carries no guarantee
    for lineno, text in comment_lines.items():
      # only bare `# Contract:` lines open a contract block
      if not CONTRACT_MARKER_RE.match(text.strip()):
        continue
      if not comment_lines.get(lineno + 1, '').lstrip('#').strip():
        self.issues.append(Finding(
          lineno,
          CheckId.MARKER_CLAUSE,
          "marker '# Contract:' carries no guarantee text; "
          "state the guarantee on the following '#' lines"
        ))


  def _check_unfiled_domains(self) -> None:
    """
    Check that no Domain block is still filed under the reserved `unfiled` group.

    The `unfiled` group is the writer's parking slot for a block whose real group is not
    in the project's domain-groups dictionary yet. The finding burns on every run until
    the operator adds the real group to the dictionary and renames the block, which is
    what `/lazy-wiki.knowledge-sweep` does in bulk.

    Only real comments are scanned; the same text inside a string literal is not a marker.
    """

    # Domain(pytool.marker-grammar):
    # # Reserved parking group
    # The group name `unfiled` inside a `Domain(...):` marker is reserved and never a real
    # topic: it is where a block goes when the domain knowledge it records has no matching
    # group yet in the project's own domain-groups dictionary. A block filed there is a
    # standing finding on every run, never silently accepted, until an operator adds the
    # real group to the dictionary and renames the block to use it -- the parking slot has
    # no expiry and does not resolve itself.

    # the tokenizer separates comments from string literals that merely look like them
    source = '\n'.join(self.source_lines)
    try:
      tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
      return

    # every comment filed under the reserved group is an unresolved parking slot
    for token in tokens:
      # only real comments carry markers
      if token.type != tokenize.COMMENT:
        continue
      if UNFILED_DOMAIN_RE.search(token.string):
        self.issues.append(Finding(
          token.start[0],
          CheckId.MARKER_CLAUSE,
          "unfiled domain block -- assign a real group from the project's "
          "domain groups dictionary; /lazy-wiki.knowledge-sweep grows the "
          "dictionary and refiles parked blocks"
        ))


  def _check_block_marker_boundaries(self) -> None:
    """
    Check that every block marker opens a standalone comment block.

    A block marker (`Domain(…):`, `Contract:`, `Decision:` — including its one-line form)
    is not a comment to a code line: every `#` line adjacent to it is read as the block's
    body, so the block must be separated by a blank line from the surrounding code and
    from any other comments. A marker glued below code or below a foreign comment, or a block whose last
    body line touches the code below it, breaks that boundary.

    Only real comments are scanned; the same text inside a string literal is not a marker.
    """

    # Domain(pytool.marker-grammar):
    # # Standalone block-marker boundary
    # The Capitalized marker family -- `Domain(...):`, a bare `Contract:`, and `Decision:`
    # -- opens a standalone comment block, never a comment attached to a line of code: every
    # `#` line immediately touching the marker becomes part of the block's own text. That
    # means the block needs a blank line above its opening line and a blank line below the
    # last line of its comment body; a marker glued directly beneath a code statement or
    # beneath an unrelated comment, or a block whose last line touches the code that follows
    # it, breaks the boundary the block depends on to stay legible as its own unit.

    # the tokenizer separates comments from string literals that merely look like them
    source = '\n'.join(self.source_lines)
    try:
      tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
      return

    # standalone comment lines only -- a trailing comment after code is never a block
    comment_only_lines = {
      token.start[0]
      for token in tokens
      if token.type == tokenize.COMMENT
      and not self.source_lines[token.start[0] - 1][: token.start[1]].strip()
    }

    # every block-marker comment must carry a blank line on both sides of its block
    for token in tokens:
      # only standalone block-marker comments open a block
      if token.type != tokenize.COMMENT or token.start[0] not in comment_only_lines:
        continue

      # comments outside the Capitalized block family are not this check's business
      if not BLOCK_MARKER_RE.match(token.string.strip()):
        continue

      # the boundary above: the previous line must be blank (a docstring fence counts as
      # surrounding code -- the block is standalone even at the top of a body)
      lineno = token.start[0]
      above = self.source_lines[lineno - 2].strip() if lineno >= 2 else ''
      if above:
        self.issues.append(Finding(
          lineno,
          CheckId.MARKER_CLAUSE,
          f"block marker '{token.string.strip()}' is glued to the line above; "
          f"a block marker is a standalone block -- separate it with a blank line"
        ))

      # the boundary below: walk the contiguous `#` body, then require a blank line
      last = lineno
      while last + 1 in comment_only_lines:
        last += 1
      below = self.source_lines[last].strip() if last < len(self.source_lines) else ''
      if below:
        self.issues.append(Finding(
          last,
          CheckId.MARKER_CLAUSE,
          f"block opened by '{token.string.strip()}' touches the code below its body; "
          f"a block marker is a standalone block -- separate it with a blank line"
        ))


  def _collect_block_linenos(self, node: ast.AST, out: list[int]) -> None:
    """
    Collect the start line of every statement belonging to one function body.

    Descends through compound statements (`if` / `for` / `try` / `match` and their
    clause bodies) so a chunk nested inside a branch is a block like any other, but
    stops at a nested `def` / `class`: those carry their own docstring and are walked
    as their own body.

    Args:
      node: statement or clause node whose children are collected.
      out: accumulator receiving one 1-based line number per statement found.
    """
    # every child statement opens a candidate block; clause nodes only forward their body
    for child in ast.iter_child_nodes(node):
      # a nested scope is left out whole; its body is scanned on its own pass
      if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        continue
      if isinstance(child, ast.stmt):
        # an `elif` continues the `if` above it and opens no block of its own
        if not self._is_clause_header(child.lineno):
          out.append(child.lineno)
        self._collect_block_linenos(child, out)
      elif isinstance(child, (ast.ExceptHandler, ast.match_case)):
        self._collect_block_linenos(child, out)


  def _is_clause_header(self, lineno: int) -> bool:
    """
    Check whether a line continues the statement above it rather than starting a block.

    Args:
      lineno: 1-based source line number to inspect.

    Returns:
      `True` when the line opens a clause of an enclosing statement (`elif`, `else`,
      `except`, `finally`, `case`) or continues a bracketed expression.
    """
    # guard: line numbers past the source end carry no text to judge
    if lineno < 1 or lineno > len(self.source_lines):
      return False

    # a clause keyword or a closing bracket means the statement above is still open
    return self.source_lines[lineno - 1].strip().startswith(
      ('elif ', 'elif(', 'else:', 'except', 'finally:', 'case ', ')', ']', '}')
    )


  def _check_block_comments(self) -> None:
    """
    Check that every code block inside a function body opens with a purpose comment.

    A block is the chunk of code that follows a blank separator line inside a function
    or method body; its first non-empty line must be a comment stating what the block is
    for. Tooling directives (`# waiver:`, `# noqa`, `# type:`, `# pylint:`, `# fmt:`,
    `# noinspection`) do not qualify — they exempt a rule rather than state a purpose.

    The opening block of a body is exempt (the docstring already states its purpose), and
    a clause header (`except` / `else` / `elif` / `finally` / `case`) or a continuation
    line of a multi-line call never opens a block, since neither starts a statement.
    """

    # Domain(pytool.code-discipline):
    # # Purpose comment per block
    # A function or method body is read as a sequence of blocks, where a block is whatever
    # chunk of code follows a blank separator line, and the first line of every block after
    # the opening one must be a comment stating what that block accomplishes. The body's own
    # opening block is exempt, since the docstring immediately above it already carries that
    # purpose; a clause header that continues an enclosing statement (`elif`, `else`,
    # `except`, `finally`, `case`) never opens a block of its own, since it does not start a
    # new statement. A tooling directive -- `# waiver:`, a bare `noqa` comment, `# type:`,
    # a `pylint: disable` comment, `# fmt:`, `# noinspection` -- never counts as the
    # purpose comment even when it is the first line of a block, because it exempts a rule
    # rather than states what the block is for.

    # guard: without the parsed tree there is no way to tell function bodies apart
    if self.tree is None:
      return

    # a nested function is reached by the walk on its own, so each body is scanned once
    for node in ast.walk(self.tree):
      # the rule covers function and method bodies only
      if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        continue

      # the docstring is prose, not a block, so the body starts below it
      body = node.body
      first = body[0]
      has_docstring = (
        isinstance(first, ast.Expr)
        and isinstance(first.value, ast.Constant)
        and isinstance(first.value.value, str)
      )
      body = body[1:] if has_docstring else body

      # guard: a body of nothing but a docstring has no block to check
      if not body:
        continue

      # every statement of the body, and of the branches nested inside it, is a block candidate
      linenos: list[int] = []
      for stmt in body:
        # a nested scope is left out whole; its body is scanned on its own pass
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
          continue
        linenos.append(stmt.lineno)
        self._collect_block_linenos(stmt, linenos)

      # the body's opening statement is exempt — the docstring above it carries its purpose
      opening_lineno = body[0].lineno

      # each statement is a block start only when a blank line separates it from the code above
      for lineno in linenos:
        # the opening statement of the body is exempt
        if lineno == opening_lineno:
          continue

        # walk up the contiguous comment lines that head this statement
        top = lineno - 1
        while top - 1 >= 0 and self.source_lines[top - 1].strip().startswith('#'):
          top -= 1

        # no blank separator above → the statement continues the block above it
        if top - 1 < 0 or self.source_lines[top - 1].strip():
          continue
        head = self.source_lines[top].strip()

        # a block that already opens with a purpose comment complies
        if (head.startswith('#')
            and head.lstrip('#').strip()
            and not DIRECTIVE_COMMENT_RE.match(head)):
          continue
        self.issues.append(Finding(
          top + 1,
          CheckId.BLOCK_COMMENT,
          "code block without a purpose comment on its first line "
          "(a waiver or a tooling directive is not a purpose comment)"
        ))


  def _check_typing_cast(self) -> None:
    """
    Check for forbidden `typing.cast()` usage.

    `typing.cast()` has zero runtime validation and is forbidden.
    Use `isinstance()` narrowing instead.
    """

    # Domain(pytool.code-discipline):
    # # Type-erosion bans
    # Three type shapes are banned because each one erases a check that the type system
    # would otherwise perform for free. `typing.cast(...)`, qualified or bare once imported,
    # asserts a value's type with zero runtime validation -- an `isinstance` check does the
    # same job with an actual guarantee behind it. A bare `type`, and its equally meaningless
    # `type[object]` / `type[Any]` spellings, names "some class" without saying which one; a
    # `type[SpecificClass]` is required instead, everywhere except inside an
    # `isinstance(x, type)` runtime check, which is a legitimate use of the bare builtin. And
    # a bare `Any` opts an entire value out of type checking. The ban covers the name
    # wherever it appears in code, not only inside annotations. It does not cover
    # `*args: Any` / `**kwargs: Any` nor any line of a dunder method, signature and body
    # alike, where Python's data-model conventions already fix the shape. Each of the three
    # accepts a `# waiver: <reason>` on the exempted line when the erosion is unavoidable.

    cast_import_re = re.compile(r'^\s*from\s+typing\s+import\s+.*\bcast\b')
    qualified_cast_re = re.compile(r'\btyping\.cast\s*\(')
    bare_cast_re = re.compile(r'\bcast\s*\(')

    # the bare `cast(...)` form only means anything once the symbol was imported
    in_docstring = False
    docstring_delimiter = None
    has_cast_import = False

    # first pass: detect whether `from typing import cast` is present
    for line in self.source_lines:
      if cast_import_re.match(line):
        has_cast_import = True
        break

    # second pass reports the call sites, skipping prose, strings, and waived lines
    for idx, line in enumerate(self.source_lines):
      line_num = idx + 1
      stripped = line.strip()

      # track docstring state
      if not in_docstring:
        if stripped.startswith(('"""', "'''")):
          docstring_delimiter = stripped[:3]
          if not (len(stripped) > 3 and stripped.endswith(docstring_delimiter)):
            in_docstring = True
          continue
      else:
        if docstring_delimiter and stripped.endswith(docstring_delimiter):
          in_docstring = False
          docstring_delimiter = None
        continue

      # a comment-only line carries no code
      if stripped.startswith('#'):
        continue

      # a string-only line (continuation string, string assignment) carries no code
      if stripped.startswith(('"', "'", 'f"', "f'", 'r"', "r'", 'b"', "b'")):
        continue

      # a waiver exempts the line
      if _has_waiver(self.source_lines, line_num):
        continue

      # an import line is exempt; usage is checked at call sites
      if cast_import_re.match(line):
        continue

      # the qualified form needs no import detection; it is unambiguous
      if qualified_cast_re.search(line):
        self.issues.append(Finding(
          line_num,
          CheckId.TYPE_CAST,
          "typing.cast() is forbidden"
          " -- use isinstance() narrowing instead"
          " (add '# waiver: <reason>' to exempt)"
        ))
        continue

      # check for bare `cast(...)` calls only when the import was detected
      if has_cast_import and bare_cast_re.search(line):
        code_before_cast = line[:line.find('cast')]

        # `cast` reached as a method (e.g., `obj.cast(`) is not the banned function
        if code_before_cast.rstrip().endswith('.'):
          continue
        self.issues.append(Finding(
          line_num,
          CheckId.TYPE_CAST,
          "typing.cast() usage found"
          " -- use isinstance() narrowing instead"
          " (add '# waiver: <reason>' to exempt)"
        ))


  def _check_separator_format(self) -> None:
    """
    Check that separator lines use exactly 88 dashes.

    Per project guidelines, the separator format is:
    `# ` followed by exactly 88 `-` characters (90 chars total).
    """

    # Domain(pytool.code-discipline):
    # # Separator line width
    # A visual section separator -- a comment line of the shape `# ` followed by dashes -- is
    # only valid at exactly 88 dashes; any other dash count on a line already shaped like a
    # separator is a malformed separator, not a stylistic variant.

    # match lines that look like separators: `# ` followed by 10+ dashes and nothing else
    separator_re = re.compile(r'^# -{10,}$')
    expected = '# ' + '-' * 88

    # only lines already shaped like a separator are measured against the canonical width
    for idx, line in enumerate(self.source_lines):
      line_num = idx + 1
      stripped = line.rstrip()

      # only separator lines carry a required shape; everything else is ordinary code
      if separator_re.match(stripped):
        # a waiver exempts the line
        if _has_waiver(self.source_lines, line_num):
          continue

        # a separator in the expected format complies
        if stripped == expected:
          continue
        dash_count = len(stripped) - 2  # subtract `# `
        self.issues.append(Finding(
          line_num,
          CheckId.SEPARATOR_LINE,
          f"separator line has {dash_count} dashes (expected 88)"
        ))


  def _check_bare_type_annotation(self) -> None:
    """
    Check for bare `type`, `type[object]`, or `type[Any]` used as a type annotation.

    Per project guidelines, bare `type` (e.g., `: type`, `-> type`, `type | None`),
    `type[object]`, and `type[Any]` are forbidden in annotations. Use `type[SpecificClass]` instead.
    """
    # annotation contexts where bare `type` appears
    ann_colon_re = re.compile(r':\s*type\s*(?:[|,)\]=]|\s*$)')
    ann_return_re = re.compile(r'->\s*type\s*(?:[|:]|\s*$)')
    ann_union_l_re = re.compile(r'(?<![_.\w])type\s*\|')
    ann_union_r_re = re.compile(r'\|\s*type\s*(?:[|,)\]=]|\s*$)')
    # noinspection RegExpRedundantEscape
    # \] needed inside char class to avoid closing it
    ann_generic_re = re.compile(r'[,\[]\s*type\s*[\],|]')

    # annotation contexts where `type[object]` or `type[Any]` appears
    type_object_re = re.compile(r'(?<![_.\w])type\[object]')
    type_any_re = re.compile(r'(?<![_.\w])type\[Any]')

    # false-positive exclusion: isinstance(x, type)
    isinstance_re = re.compile(r'isinstance\s*\([^)]*,\s*type\s*\)')

    # strip single-line string literals to avoid matching inside strings
    string_strip_re = re.compile(r'''f?r?b?"[^"]*"|f?r?b?'[^']*' '''.strip())

    # annotations are matched textually, so docstring prose must stay out of the scan
    in_docstring = False
    docstring_delimiter = None

    # each code line is stripped of strings and comments before the shape match
    for idx, line in enumerate(self.source_lines):
      line_num = idx + 1
      stripped = line.strip()

      # track docstring state
      if not in_docstring:
        if stripped.startswith(('"""', "'''")):
          docstring_delimiter = stripped[:3]
          if not (len(stripped) > 3 and stripped.endswith(docstring_delimiter)):
            in_docstring = True
          continue
      else:
        if docstring_delimiter and stripped.endswith(docstring_delimiter):
          in_docstring = False
          docstring_delimiter = None
        continue

      # a comment-only line carries no code
      if stripped.startswith('#'):
        continue

      # a string-only line carries no code
      if stripped.startswith(('"', "'", 'f"', "f'", 'r"', "r'", 'b"', "b'")):
        continue

      # a waiver exempts the line
      if _has_waiver(self.source_lines, line_num):
        continue

      # a `type` token inside a string or comment is prose, not an annotation
      code = string_strip_re.sub('""', line)
      code = code.split('#')[0]

      # isinstance(x, type) is a runtime check, not an annotation -- strip it before matching
      if isinstance_re.search(code):
        code = isinstance_re.sub('', code)

      # check for type[object] — equally meaningless as bare type
      if type_object_re.search(code):
        self.issues.append(Finding(
          line_num,
          CheckId.TYPE_BAN,
          "'type[object]' in annotation is forbidden"
          " -- use 'type[SpecificClass]' instead"
          " (add '# waiver: <reason>' to exempt)"
        ))
        continue

      # check for type[Any] — equally meaningless as bare type
      if type_any_re.search(code):
        self.issues.append(Finding(
          line_num,
          CheckId.TYPE_BAN,
          "'type[Any]' in annotation is forbidden"
          " -- use 'type[SpecificClass]' instead"
          " (add '# waiver: <reason>' to exempt)"
        ))
        continue

      # a bare token counts only in an annotation position: after a colon, arrow, pipe, or in a generic
      if (ann_colon_re.search(code) or ann_return_re.search(code)
          or ann_union_l_re.search(code) or ann_union_r_re.search(code)
          or ann_generic_re.search(code)):
        self.issues.append(Finding(
          line_num,
          CheckId.TYPE_BAN,
          "bare 'type' in annotation is forbidden"
          " -- use 'type[SpecificClass]' instead"
          " (add '# waiver: <reason>' to exempt)"
        ))


  def _check_any_annotation(self) -> None:
    """
    Check for `Any` used anywhere in code.

    Per project guidelines, `Any` is forbidden anywhere in code, not only in annotations.
    Auto-exempt: `*args: Any`, `**kwargs: Any`, import lines, and any usage inside dunder methods.
    A `# waiver: <reason>` comment exempts a line.
    """
    bare_any_re = re.compile(r'(?<![_\w])Any(?![_\w])')

    # exempt: *args: Any or **kwargs: Any
    kwargs_args_exempt_re = re.compile(r'\*{1,2}\w+:\s*Any\b')

    # the dunder exemption needs to know which function a line belongs to
    func_def_re = re.compile(r'^(\s*)def\s+(\w+)\s*\(')

    # a string mentioning Any is prose, not an annotation
    string_strip_re = re.compile(r'''f?r?b?"[^"]*"|f?r?b?'[^']*' '''.strip())

    # the dunder exemption needs the enclosing function, so scan state carries it too
    in_docstring = False
    docstring_delimiter = None
    current_func_name = ''
    current_func_indent = -1

    # every `Any` token is judged against the exemptions before it becomes a finding
    for idx, line in enumerate(self.source_lines):
      line_num = idx + 1
      stripped = line.strip()

      # track docstring state
      if not in_docstring:
        if stripped.startswith(('"""', "'''")):
          docstring_delimiter = stripped[:3]
          if not (len(stripped) > 3 and stripped.endswith(docstring_delimiter)):
            in_docstring = True
          continue
      else:
        if docstring_delimiter and stripped.endswith(docstring_delimiter):
          in_docstring = False
          docstring_delimiter = None
        continue

      # a comment-only line carries no code
      if stripped.startswith('#'):
        continue

      # a string-only line carries no code
      if stripped.startswith(('"', "'", 'f"', "f'", 'r"', "r'", 'b"', "b'")):
        continue

      # track function context for dunder method detection
      func_match = func_def_re.match(line)
      if func_match:
        current_func_indent = len(func_match.group(1))
        current_func_name = func_match.group(2)
      elif stripped and not stripped.startswith(('@', ')', ',')):
        # non-blank, non-continuation, non-decorator line
        line_indent = len(line) - len(line.lstrip())
        if line_indent <= current_func_indent:
          current_func_name = ''
          current_func_indent = -1

      # an `Any` token inside a string or comment is prose, not an annotation
      code = string_strip_re.sub('""', line)
      code = code.split('#')[0]

      # a line without an Any token has nothing to report
      if not bare_any_re.search(code):
        continue

      # an import line is exempt
      if stripped.startswith(('from ', 'import ')):
        continue

      # a waiver exempts the line
      if _has_waiver(self.source_lines, line_num):
        continue

      # *args: Any / **kwargs: Any are auto-exempt -- drop them and re-test what is left
      if kwargs_args_exempt_re.search(code):
        code_remaining = kwargs_args_exempt_re.sub('', code)

        # nothing remains once the exempt *args/**kwargs are dropped
        if not bare_any_re.search(code_remaining):
          continue

      # a dunder method is exempt
      if current_func_name.startswith('__') and current_func_name.endswith('__'):
        continue

      # the annotation survived every exemption above, so it is a real finding
      self.issues.append(Finding(
        line_num,
        CheckId.TYPE_BAN,
        "'Any' in type annotation is forbidden"
        " -- use a specific type, protocol, or generic instead"
        " (add '# waiver: <reason>' to exempt)"
      ))


  def _check_assert_statements(self) -> None:
    """
    Check for assert statements in production code.

    Assert statements are stripped by `python -O` and should not be used
    for production validation logic.
    """

    # Domain(pytool.code-discipline):
    # # No assert for production validation
    # A statement-leading `assert` is rejected wherever it appears in production code,
    # because Python strips every `assert` when run with the `-O` optimization flag -- code
    # that depends on an assertion to reject bad input silently stops validating anything
    # the moment that flag is set. Explicit validation (an `if` that raises, or a dedicated
    # check function) carries the same intent without depending on an interpreter flag the
    # deployment environment controls, not the source. A `# waiver: <reason>` exempts a
    # specific line when the assertion genuinely belongs there.

    assert_re = re.compile(r'^\s*assert\b')
    in_docstring = False
    docstring_delimiter = None

    # only a statement-leading assert counts; prose and waived lines are skipped
    for idx, line in enumerate(self.source_lines):
      line_num = idx + 1
      stripped = line.strip()

      # track docstring state
      if not in_docstring:
        if stripped.startswith(('"""', "'''")):
          docstring_delimiter = stripped[:3]
          if not (len(stripped) > 3 and stripped.endswith(docstring_delimiter)):
            in_docstring = True
          continue
      else:
        if docstring_delimiter and stripped.endswith(docstring_delimiter):
          in_docstring = False
          docstring_delimiter = None
        continue

      # a comment-only line carries no code
      if stripped.startswith('#'):
        continue

      # only assert lines are checked
      if not assert_re.match(line):
        continue

      # a waiver exempts the line
      if _has_waiver(self.source_lines, line_num):
        continue

      # the assert carried no waiver, so it is reported
      self.issues.append(Finding(
        line_num,
        CheckId.ASSERT,
        "assert statement found -- assert is stripped by python -O;"
        " use explicit validation instead"
        " (add '# waiver: <reason>' to exempt)"
      ))


  def analyze(self) -> list[Finding]:
    """
    Run all code format checks and return a list of issues.

    Returns:
      List of `Finding` tuples for each issue found, each carrying its line, check and message.
    """
    if self.check_line_length:
      self._check_line_length()
    if self.check_indentation:
      self._check_indentation()
    self._check_silent_broad_except()
    self._check_error_suppression()
    self._check_double_backticks()
    self._check_marker_clauses()
    self._check_cache_markers()
    self._check_contract_bodies()
    self._check_unfiled_domains()
    self._check_language()
    self._check_spec_links()
    self._check_block_marker_boundaries()
    if self.check_block_comments:
      self._check_block_comments()
    self._check_typing_cast()
    self._check_separator_format()
    self._check_bare_type_annotation()
    self._check_any_annotation()
    if self.check_assert:
      self._check_assert_statements()

    # Decision: named-arg spacing and method blank-line checks stay unwired, not deleted — the
    # first is too noisy against legitimate `=` patterns and the second cannot be made right
    # from line text alone; both bodies are kept so re-enabling is a one-line change here
    # rejected removal: the method bodies hold the rule text and the tuned regexes,
    # and rewriting them from scratch would cost more than the dead weight

    # self._check_named_arg_spacing()
    # self._check_blank_lines_between_methods()

    # report in source order so the caller can print findings top-down
    return sorted(self.issues, key = lambda issue: issue.line)


# ----------------------------------------------------------------------------------------
class DocstringAnalyzer(ast.NodeVisitor):
  """
  AST visitor that analyzes docstrings according to project guidelines.

  Checks docstring formatting rules including line length, section order, section formatting,
  and various documentation standards from the project guidelines.
  """
  # waiver: AST visitor methods must follow visit_NodeType naming convention required by ast.NodeVisitor
  # pylint: disable=invalid-name

  def __init__(self,
               source_lines: list[str],
               *,
               max_line_length: int = 117,
               check_line_length: bool = True,
               check_docstring_content: bool = True,
               banned_docstring_phrases: list[str] | None = None,
               extra_docstring_sections: list[dict] | None = None,
               d2_exempt_marker_attrs: list[str] | None = None,
               d2_exempt_attr_names: list[str] | None = None,
               private_name_allowlist: list[str] | None = None):
    """
    Initialize the DocstringAnalyzer.

    Args:
      source_lines: list of source code lines.
      max_line_length: maximum allowed line length in docstrings.
      check_line_length: whether to check docstring line length.
      check_docstring_content: whether to run the extended `doc-*` content checks.
      banned_docstring_phrases: substrings rejected anywhere in a docstring body (`doc-banned-phrase` input).
      extra_docstring_sections: consumer-registered docstring sections from `[tool.pcf]`.
      d2_exempt_marker_attrs: class attribute names whose declaration exempts a class from `doc-hidden-name`.
      d2_exempt_attr_names: private labels allowed in any class's `Attributes` section by `doc-hidden-name`.
      private_name_allowlist: private identifiers tolerated in docstring narrative by `doc-hidden-name`.
    """
    # lines of the module under check, read by every docstring rule
    self.source_lines = source_lines
    # longest docstring line accepted before a line-length finding
    self.max_line_length = max_line_length
    # switches for the docstring line-length rule and the extended content rules
    self.check_line_length = check_line_length
    self.check_docstring_content = check_docstring_content
    # substrings rejected anywhere in a docstring body (`doc-banned-phrase`)
    self.banned_docstring_phrases = list(banned_docstring_phrases or [])
    # class attribute names whose presence exempts a class's private labels from `doc-hidden-name`
    self.d2_exempt_marker_attrs = frozenset(d2_exempt_marker_attrs or [])
    # private labels allowed in any class's `Attributes` section (`doc-hidden-name`)
    self.d2_exempt_attr_names = frozenset(d2_exempt_attr_names or [])
    # private identifiers tolerated in docstring narrative (`doc-hidden-name`)
    self.private_name_allowlist = frozenset(private_name_allowlist or [])
    # findings collected with their line and check
    self.issues: list[Finding] = []
    # ids of AST nodes already checked, so a node reached twice is reported once
    self._visited_nodes: set[int] = set()

    # stack of per-class context for `doc-hidden-name`: each entry is True when the enclosing class declares or
    # mutates a configured D2-exempt marker attribute, which exempts its private labels in `Attributes:` from
    # `doc-hidden-name`
    self._class_ctx_stack: list[bool] = []
    # section names in their required order, extended by consumer-declared sections
    self.sections_order = list(DOCSTRING_SECTIONS_ORDER)
    # sections whose body must be a bulleted list
    self.bulleted_sections = set(BULLETED_SECTIONS)
    # sections whose body must be a `name: description` definition list
    self.definition_sections = set(DEFINITION_SECTIONS)
    # sections whose body must be plain indented text
    self.plain_sections = set(PLAIN_SECTIONS)
    # sections the `doc-hidden-name` private-name narrative scan skips
    self.d9_skip_sections = set(_D9_SKIP_SECTIONS)
    # consumer-declared sections whose body is shielded from `doc-banned-phrase`, `doc-marker` and `doc-hidden-name`
    self.ref_exempt_sections: set[str] = set()

    # consumer-declared sections join the section machinery above
    self._merge_extra_sections(extra_docstring_sections or [])


  def _merge_extra_sections(self, entries: list[dict]) -> None:
    """
    Merge consumer-declared docstring sections into the section machinery.

    Each entry names a section, its list style, an optional order anchor
    (`after` / `before` an existing section), and an optional `ref_exempt`
    flag that shields the section's body from `doc-banned-phrase`, `doc-marker` and
    `doc-hidden-name`. Definition-style sections are skipped by the `doc-hidden-name` narrative scan
    like the built-in definition sections. Malformed entries are skipped -- a checker must
    not crash on a config typo.

    Args:
      entries: raw `extra_docstring_sections` entries from `[tool.pcf]`.
    """
    style_sets = {
      'bulleted': self.bulleted_sections,
      'definition': self.definition_sections,
      'plain': self.plain_sections,
    }
    for entry in entries:
      # guard: malformed entry shape
      if not isinstance(entry, dict):
        continue
      name = entry.get('name')
      style = entry.get('style')

      # guard: unusable or duplicate section name
      if not isinstance(name, str) or not name or name in self.sections_order:
        continue

      # guard: unknown list style
      if style not in style_sets:
        continue
      after = entry.get('after')
      before = entry.get('before')

      # resolve insertion position: after/before an existing section, else append
      if isinstance(after, str) and after in self.sections_order:
        pos = self.sections_order.index(after) + 1
      elif isinstance(before, str) and before in self.sections_order:
        pos = self.sections_order.index(before)
      else:
        pos = len(self.sections_order)
      self.sections_order.insert(pos, name)
      style_sets[style].add(name)

      # definition sections are name/description label lists -- `doc-hidden-name` skips them
      # like the built-in definition sections (Attributes, Args, Raises, Type Parameters)
      if style == 'definition':
        self.d9_skip_sections.add(name)

      # ref-exempt sections are skipped by `doc-banned-phrase` and `doc-marker` (line scan) and `doc-hidden-name`
      # (section scan)
      if entry.get('ref_exempt'):
        self.ref_exempt_sections.add(name)
        self.d9_skip_sections.add(name)


  def _get_docstring_info(self,
                          node: DocstringHostNode) -> tuple[str | None, int | None]:
    """
    Extract a docstring and its starting line number from a node.

    Args:
      node: AST node to extract docstring from.

    Returns:
      Tuple of (docstring_text, start_line) or (None, None) if no docstring.
    """
    # guard: an empty body has no statement to hold a docstring
    if not node.body:
      return None, None

    # a docstring can only be the body's first statement, and only as an expression
    first_stmt = node.body[0]

    # a first statement that is not an expression is the no-docstring answer
    if not isinstance(first_stmt, ast.Expr):
      return None, None

    # only a plain string constant counts; other expressions are not docstrings
    expr_value = first_stmt.value
    if isinstance(expr_value, ast.Constant) and isinstance(expr_value.value, str):
      return expr_value.value, first_stmt.lineno

    # first statement was an expression but not a string -- no docstring here
    return None, None


  def _check_docstring_line_length(self, 
                                   docstring: str, 
                                   start_line: int,
                                   node_name: str) -> None:
    """
    Check that docstring lines do not exceed the maximum length.

    Args:
      docstring: the docstring text.
      start_line: line number where the docstring starts.
      node_name: name of the node for error messages.
    """
    lines = docstring.split('\n')
    for idx, line in enumerate(lines):
      # the report cites source lines, so the docstring offset is rebased
      actual_line = start_line + idx

      # get the actual source line to include leading spaces in length calculation
      source_idx = actual_line - 1
      if source_idx < len(self.source_lines):
        source_line = self.source_lines[source_idx].rstrip('\n')
        line_length = len(source_line)
      else:
        line_length = len(line.strip())

      # the limit applies to the physical line, indentation included
      if line_length > self.max_line_length:
        self.issues.append(Finding(
          actual_line,
          CheckId.LINE_LENGTH,
          f"docstring line exceeds {self.max_line_length} chars in '{node_name}' ({line_length} chars)"
        ))


  def _parse_sections(self, docstring: str) -> list[tuple[str, int, list[str]]]:
    """
    Parse docstring into sections.

    Args:
      docstring: the docstring text.

    Returns:
      List of (section_name, relative_line, content_lines) tuples.
    """
    sections: list[tuple[str, int, list[str]]] = []
    lines = docstring.split('\n')
    current_section: str | None = None
    current_content: list[str] = []
    section_start_line = 0

    # a section runs from its header to the next, so content accumulates between hits
    for idx, line in enumerate(lines):
      stripped = line.strip()

      # a header line opens a new section and closes the one being collected
      is_section = False
      for section_name in self.sections_order:
        if stripped == f'{section_name}:':
          is_section = True

          # the section being collected is complete once its successor's header appears
          if current_section is not None:
            sections.append((current_section, section_start_line, current_content))
          current_section = section_name
          current_content = []
          section_start_line = idx
          break

      # a line that opened no section belongs to the section currently being collected
      if not is_section and current_section is not None:
        current_content.append(line)

    # the final section has no successor header to close it
    if current_section is not None:
      sections.append((current_section, section_start_line, current_content))

    # hand the sections back in source order, which the order check relies on
    return sections


  def _check_section_order(self, 
                           sections: list[tuple[str, int, list[str]]], 
                           start_line: int,
                           node_name: str) -> None:
    """
    Check that sections appear in the correct order.

    Args:
      sections: list of parsed sections.
      start_line: line number where the docstring starts.
      node_name: name of the node for error messages.
    """

    # Domain(pytool.docstring-schema):
    # # Canonical section order
    # A docstring's sections follow one fixed rank, and any two sections present must
    # appear in that rank's order regardless of which ones are actually used: for a class,
    # Summary, Scope, Responsibilities, Guarantees, Subclassing, Notes, Type Parameters,
    # Attributes; for a method, Summary, Scope, Guarantees, Overriding, Notes, Args,
    # Returns, Yields, Raises. A project may register its own additional sections through
    # its own configuration, each anchored `after` or `before` an existing section name (or
    # appended at the end when its anchor does not resolve); once registered, a project
    # section is ranked exactly like a built-in one for this check.

    section_names = [sec[0] for sec in sections]
    expected_indices = []

    # map each present section onto its canonical rank; unknown names carry no ordering
    for sec_name in section_names:
      if sec_name in self.sections_order:
        expected_indices.append(self.sections_order.index(sec_name))

    # a rank lower than its predecessor's is the out-of-order pair the rule forbids
    for idx in range(1, len(expected_indices)):
      if expected_indices[idx] < expected_indices[idx - 1]:
        prev_section = section_names[idx - 1]
        curr_section = section_names[idx]
        sec_line = sections[idx][1]
        self.issues.append(Finding(
          start_line + sec_line,
          CheckId.DOC_SECTION_ORDER,
          f"section '{curr_section}' should come before '{prev_section}' in '{node_name}'"
        ))


  def _check_bulleted_section(self, 
                              section_name: str, 
                              content: list[str], 
                              start_line: int,
                              section_rel_line: int,
                              node_name: str) -> None:
    """
    Check that a bulleted section has proper formatting.

    Allows multi-line bullet items where continuation lines don't start with a bullet.

    Args:
      section_name: name of the section.
      content: content lines of the section.
      start_line: docstring start line.
      section_rel_line: relative line of section header.
      node_name: name of the node for error messages.
    """
    # track whether we're inside a bullet item (allows continuation lines)
    in_bullet_item = False
    for idx, line in enumerate(content):
      stripped = line.strip()
      if not stripped:
        # the empty line ends the current bullet item context
        in_bullet_item = False
        continue

      # a bullet opens an item; the lines under it may continue it without a dash
      if stripped.startswith('- '):
        in_bullet_item = True
      elif not in_bullet_item:
        # non-bullet line that isn't a continuation of a previous bullet
        self.issues.append(Finding(
          start_line + section_rel_line + idx + 1,
          CheckId.DOC_SECTION_FORMAT,
          f"'{section_name}' section must use bulleted list (- ) in '{node_name}'"
        ))
        break


  def _check_definition_section(self, 
                                section_name: str, 
                                content: list[str], 
                                start_line: int,
                                section_rel_line: int,
                                node_name: str) -> None:
    """
    Check that a definition section has proper formatting.

    Bullets are allowed as continuation lines under an argument description,
    but not as the argument name itself. A definition line has format "name: description".
    Continuation lines (including bullets) must be more indented than the definition.

    Args:
      section_name: name of the section.
      content: content lines of the section.
      start_line: docstring start line.
      section_rel_line: relative line of section header.
      node_name: name of the node for error messages.
    """
    # the first entry sets the indent that separates labels from continuation lines
    base_indent: int | None = None
    for line in content:
      if line.strip():
        base_indent = len(line) - len(line.lstrip())
        break

    # guard: section body is empty
    if base_indent is None:
      return

    # only labels at the base indent are definition names -- deeper lines are continuations
    for idx, line in enumerate(content):
      stripped = line.strip()

      # an empty line carries nothing to check
      if not stripped:
        continue

      # indent relative to the base tells a label from a continuation
      current_indent = len(line) - len(line.lstrip())

      # only check for bullets at the base indentation level (definition names)
      # bullets in continuation lines (more indented) are allowed
      if current_indent == base_indent and stripped.startswith(('- ', '* ')):
        self.issues.append(Finding(
          start_line + section_rel_line + idx + 1,
          CheckId.DOC_SECTION_FORMAT,
          f"'{section_name}' section must not use bullets for definition names in '{node_name}'"
        ))
        break


  def _check_section_formatting(self, 
                                sections: list[tuple[str, int, list[str]]], 
                                start_line: int,
                                node_name: str) -> None:
    """
    Check section content formatting.

    Args:
      sections: list of parsed sections.
      start_line: line number where the docstring starts.
      node_name: name of the node for error messages.
    """

    # Domain(pytool.docstring-schema):
    # # Section list styles
    # A docstring section is written in exactly one of three list styles, and mixing them
    # inside one section is wrong regardless of which style the section happens to use.
    # A bulleted section (Responsibilities, Guarantees, Subclassing, Notes, Overriding) is a
    # list of `- ` prefixed items, where a continuation line of one item is allowed to omit
    # the prefix. A definition section (Attributes, Args, Raises, Type Parameters) is a list
    # of `name: description` labels at one fixed indentation, where the label itself must
    # never carry a bullet even though a continuation line describing it may. In a bulleted
    # section every body line is either an item or the continuation of one. In a definition
    # section no label at the labels' own indentation starts with a bullet. The third style,
    # a plain free-text section such as Returns or Yields, has no list items and so has
    # nothing to mix. Every section, whichever style it uses, must be preceded by a blank
    # line inside the docstring body -- a section header glued directly to the line above it
    # is a formatting violation on its own, independent of the style used inside the section.

    for section_name, rel_line, content in sections:
      if section_name in self.bulleted_sections:
        self._check_bulleted_section(section_name, content, start_line, rel_line, node_name)
      elif section_name in self.definition_sections:
        self._check_definition_section(section_name, content, start_line, rel_line, node_name)


  def _check_empty_line_before_section(self, 
                                       docstring: str, 
                                       start_line: int,
                                       node_name: str) -> None:
    """
    Check that sections have empty line before them.

    Args:
      docstring: the docstring text.
      start_line: line number where the docstring starts.
      node_name: name of the node for error messages.
    """
    lines = docstring.split('\n')
    for idx, line in enumerate(lines):
      stripped = line.strip()
      for section_name in self.sections_order:
        if stripped == f'{section_name}:':
          # a header glued to the line above reads as part of the previous paragraph
          if idx > 0:
            prev_line = lines[idx - 1].strip()
            if prev_line:
              self.issues.append(Finding(
                start_line + idx,
                CheckId.DOC_BLANK_LINES,
                f"section '{section_name}' must have empty line before it in '{node_name}'"
              ))
          break


  def _check_property_sections(self, 
                               node: ast.FunctionDef, 
                               docstring: str, 
                               start_line: int) -> None:
    """
    Check that property docstrings don't have Args/Returns/Yields sections.

    Args:
      node: the function node.
      docstring: the docstring text.
      start_line: line number where the docstring starts.
    """

    # Domain(pytool.docstring-schema):
    # # Property documentation shape
    # A property is documented chiefly through its Summary and, when meaningful, its
    # Notes -- it never carries an Args, Returns, or Yields section, even though the
    # underlying method returns a value like any other. Those three are the only sections
    # a property may not carry; any other section, such as Raises or Guarantees, is allowed.
    # The rule holds because a property is read like an attribute by its callers: describing
    # it as a noun with a value, not as a call with parameters and a return contract, is what
    # keeps the docstring honest about how the property is actually used.

    # the rule applies only to properties; other functions keep their Returns
    is_property = any(
      isinstance(dec, ast.Name) and dec.id == 'property'
      for dec in node.decorator_list
    )

    # guard: node is not a property
    if not is_property:
      return

    # a property documents through its Summary, so these three sections are always wrong
    lines = docstring.split('\n')
    forbidden = ['Args:', 'Returns:', 'Yields:']
    for idx, line in enumerate(lines):
      stripped = line.strip()
      if stripped in forbidden:
        self.issues.append(Finding(
          start_line + idx,
          CheckId.DOC_ACCESSOR,
          f"property '{node.name}' must not have '{stripped[:-1]}' section"
        ))


  def _check_impl_details(self,
                          docstring: str,
                          start_line: int,
                          node_name: str) -> None:
    """
    Check for implementation detail phrases in the Summary and Scope area of a docstring.

    Per project guidelines, docstrings must describe WHAT, not HOW. Phrases that
    narrate internal mechanisms (validation, dispatch, internal state) are
    forbidden in Summary/Scope.

    Args:
      docstring: the docstring text.
      start_line: line number where the docstring starts.
      node_name: name of the node for error messages.
    """

    # Domain(pytool.docstring-schema):
    # # Describe what, not how
    # A docstring's Summary and Scope answer what a class or method guarantees to its
    # caller and why it exists, never a narration of the steps it takes to get there. A
    # sentence built from a mechanical verb chain ("It validates", "It sets up", "It
    # iterates", "Internally, ...", "Under the hood") is a symptom of narrating the
    # algorithm instead of the contract. The rule covers the docstring up to its first
    # standard section header -- the boundary past which Args, Returns, and the like are
    # expected to get more procedural. A section the project registers itself is not such a
    # boundary: text under it still answers what, not how.

    impl_patterns = re.compile(
      r'(?:^\s*|\.\s+)(?:It validates|It sets up|It assigns|It creates|It checks|It iterates'
      r'|It loops|It calls|It initializes|It processes|It parses|It computes'
      r'|It builds|It constructs|It fetches|It reads|It writes|It updates'
      r'|It modifies|It deletes|It removes|It stores|It caches|It converts'
      r'|Internally,|Under the hood|This method internally|The implementation'
      r'|This class internally)\b'
    )

    # only check Summary/Scope (before the first section header)
    section_header = re.compile(r'^\s{0,4}(Args|Returns|Yields|Raises|Attributes'
                                r'|Responsibilities|Guarantees|Subclassing|Overriding'
                                r'|Notes|Type Parameters):')
    lines = docstring.split('\n')
    for idx, line in enumerate(lines):
      # stop at the first section header
      if section_header.match(line):
        break
      match = impl_patterns.search(line)
      if match:
        self.issues.append(Finding(
          start_line + idx,
          CheckId.DOC_NARRATION,
          f"implementation detail phrase in docstring of '{node_name}': "
          f"'{match.group()}' -- describe WHAT, not HOW"
        ))


  def _class_has_d2_exempt_marker(self, node: ast.ClassDef) -> bool:
    """
    Detect whether the class is exempt from `doc-hidden-name` through a configured marker attribute.

    A class is exempt, and may surface its private fields in the `Attributes:` section, when its own body declares
    a configured marker attribute, or when one of its own methods mutates that marker through `cls` or `self`.
    Mutation means attribute assignment, item store or delete, augmented assignment, or a call of a mutating
    container method. A plain read does not exempt, and classes nested anywhere inside the class are not inspected.

    Args:
      node: class definition AST node.

    Returns:
      True if the class declares or mutates a configured marker attribute as described, False otherwise.
    """
    # guard: no marker attributes configured -- the escape hatch is disabled
    if not self.d2_exempt_marker_attrs:
      return False
    for item in node.body:
      # match: <name> = {...}
      if isinstance(item, ast.Assign):
        for target in item.targets:
          if isinstance(target, ast.Name) and target.id in self.d2_exempt_marker_attrs:
            return True
      # match: <name>: ClassVar[...] = {...}
      elif isinstance(item, ast.AnnAssign):
        target = item.target
        if isinstance(target, ast.Name) and target.id in self.d2_exempt_marker_attrs:
          return True

    # only the class's own methods count, and a class nested inside one is never walked
    return any(
      self._is_d2_marker_mutation(sub)
      for item in node.body
      if isinstance(item, ( ast.FunctionDef, ast.AsyncFunctionDef ))
      for sub in self._walk_skipping_classes(item)
    )


  @staticmethod
  def _walk_skipping_classes(root: ast.AST) -> list[ast.AST]:
    """
    Collect a function definition and its descendants, leaving out nested classes.

    Args:
      root: function definition AST node to collect from.

    Returns:
      The root and every descendant that does not sit inside a nested class definition, in no particular order.
    """
    # depth-first walk that never descends into a class definition
    collected: list[ast.AST] = []
    pending: list[ast.AST] = [ root ]
    while pending:
      current = pending.pop()
      collected.append(current)
      pending.extend(child for child in ast.iter_child_nodes(current) if not isinstance(child, ast.ClassDef))
    return collected


  def _is_d2_marker_ref(self, expr: ast.expr) -> bool:
    """
    Detect an expression that names a configured D2-exempt marker through `cls` or `self`.

    Args:
      expr: expression AST node to test.

    Returns:
      True if the expression is `cls.<marker>` or `self.<marker>` for a configured marker name, False otherwise.
    """
    return (
      isinstance(expr, ast.Attribute)
      and expr.attr in self.d2_exempt_marker_attrs
      and isinstance(expr.value, ast.Name)
      and expr.value.id in _D2_MARKER_OWNER_NAMES
    )


  def _is_d2_marker_mutation(self, sub: ast.AST) -> bool:
    """
    Detect a statement or call that mutates a configured D2-exempt marker through `cls` or `self`.

    A plain read of the marker is not a mutation.

    Args:
      sub: AST node to test.

    Returns:
      True if the node assigns the marker or one of its items, deletes an item, augments it, or calls a mutating
      container method on it; False otherwise.
    """
    # match: cls.<marker> = ... / cls.<marker>[k] = ... / cls.<marker> += ...
    if isinstance(sub, ( ast.Assign, ast.AnnAssign, ast.AugAssign )):
      targets = sub.targets if isinstance(sub, ast.Assign) else [ sub.target ]
      flat: list[ast.expr] = []
      for target in targets:
        flat.extend(target.elts if isinstance(target, ( ast.Tuple, ast.List )) else [ target ])
      return any(
        self._is_d2_marker_ref(target)
        or (isinstance(target, ast.Subscript) and self._is_d2_marker_ref(target.value))
        for target in flat
      )

    # match: del cls.<marker>[k]
    if isinstance(sub, ast.Delete):
      return any(
        isinstance(target, ast.Subscript) and self._is_d2_marker_ref(target.value)
        for target in sub.targets
      )

    # match: cls.<marker>.add(...) and the other mutating container methods
    return (
      isinstance(sub, ast.Call)
      and isinstance(sub.func, ast.Attribute)
      and sub.func.attr in _D2_MARKER_MUTATING_METHODS
      and self._is_d2_marker_ref(sub.func.value)
    )


  def _check_docstring_quote_lines(self,
                                   start_line: int,
                                   end_line: int,
                                   node_name: str) -> None:
    """
    Reject docstring text that shares a line with the triple quotes (check `doc-delimiters`).

    Opening and closing triple quotes must each sit on their own line, never on the same line as content. Flag
    the whole docstring written on one line, text on the opening-quote line of a multi-line docstring, and text
    on the closing-quote line.

    Args:
      start_line: source line of the opening `\"\"\"`.
      end_line: source line of the closing `\"\"\"`.
      node_name: enclosing class/function name for the message.
    """

    # Domain(pytool.docstring-schema):
    # # Docstring quotes on their own lines
    # The opening triple-quote and the closing triple-quote each sit on a source line of
    # their own, with no docstring text sharing either line. Even a docstring whose entire
    # content is one short sentence is therefore written across at least three source lines.
    # Three forms are rejected: the compact one-line form, where both quotes and the text
    # share one line; text that follows the opening quotes on their line in a multi-line
    # docstring; and text that precedes the closing quotes on their line. The rule holds
    # regardless of how short the content is -- the fixed shape is what keeps every
    # docstring in the project visually consistent whether it grows a dozen sections or
    # stays one sentence.

    # guard: source lines missing (defensive)
    if end_line - 1 >= len(self.source_lines) or end_line < start_line:
      return
    open_line = self.source_lines[start_line - 1]
    close_line = self.source_lines[end_line - 1]

    # both opening and closing triple-quotes on the same source line == single-line form
    if start_line == end_line:
      if open_line.count('"""') >= 2 or open_line.count("'''") >= 2:
        self.issues.append(Finding(
          start_line,
          CheckId.DOC_DELIMITERS,
          f"single-line docstring in '{node_name}'; use multi-line "
          f'""" form (newline after opening quotes)'
        ))
      return

    # text after the opening quotes shares their line; a bare line continuation is not text
    open_at = min(pos for pos in ( open_line.find('"""'), open_line.find("'''"), len(open_line) ) if pos >= 0)
    if open_line[open_at + 3:].strip() not in { '', '\\' }:
      self.issues.append(Finding(
        start_line,
        CheckId.DOC_DELIMITERS,
        f"text on the opening-quote line of the docstring in '{node_name}'; "
        f'put the opening """ on its own line'
      ))

    # text before the closing quotes shares their line
    close_at = max(close_line.rfind('"""'), close_line.rfind("'''"))
    if close_at > 0 and close_line[:close_at].strip():
      self.issues.append(Finding(
        end_line,
        CheckId.DOC_DELIMITERS,
        f"text on the closing-quote line of the docstring in '{node_name}'; "
        f'put the closing """ on its own line'
      ))


  def _check_attributes_private_names(self,
                                      sections: list[tuple[str, int, list[str]]],
                                      start_line: int,
                                      node_name: str) -> None:
    """
    Reject private-name labels in the `Attributes:` section (check `doc-hidden-name`).

    Private names are permitted in two cases: the enclosing class declares or
    mutates a configured D2-exempt marker attribute (the project's escape hatch,
    see `[tool.pcf] d2_exempt_marker_attrs`), or the label is listed in
    `[tool.pcf] d2_exempt_attr_names`.

    Args:
      sections: parsed docstring sections.
      start_line: source line of the docstring opening `\"\"\"`.
      node_name: enclosing class/function name for the message.
    """

    # Domain(pytool.docstring-schema):
    # # Private names in Attributes
    # The Attributes section documents the public surface a caller reads or writes, so a
    # label starting with an underscore is rejected there by default -- documenting a
    # private field invites callers to depend on something that is not part of the
    # contract. Two named exemptions exist: a class that declares or mutates one of the
    # project's configured D2-exempt marker attributes opts its whole Attributes section out
    # of the check, and an individual private label is exempt on its own when the project
    # lists it by name among the private labels it allows in any class's Attributes section.
    # The list is the project's own deliberate choice, so a private label is never exempt
    # merely because of how its class declares it -- only because the project named it.

    # an enclosing class with a configured D2-exempt marker permits private attributes
    if self._class_ctx_stack and self._class_ctx_stack[-1]:
      return
    for section_name, rel_line, content in sections:
      # only the Attributes section is inspected
      if section_name != 'Attributes':
        continue
      for idx, line in enumerate(content):
        stripped = line.strip()

        # match definition labels of form `_name:` (with optional indent stripped)
        label_match = re.match(r'^_(\w+)\s*:', stripped)
        if label_match:
          full_name = '_' + label_match.group(1)

          # a label the project lists as allowed in Attributes is not a violation
          if full_name in self.d2_exempt_attr_names:
            continue
          self.issues.append(Finding(
            start_line + rel_line + idx + 1,
            CheckId.DOC_HIDDEN_NAME,
            f"private attribute '{full_name}' in Attributes of '{node_name}' "
            "(allowed only for names in d2_exempt_attr_names "
            "or when the class declares a configured D2-exempt marker)"
          ))


  def _check_returns_section_required(self,
                                      node: DocstringHostNode,
                                      sections: list[tuple[str, int, list[str]]],
                                      start_line: int) -> None:
    """
    Require `Returns:` section when the function's return annotation is non-None (check `doc-returns`).

    Properties are exempt (they document via Summary). `__init__` is exempt (returns
    None implicitly). `Yields:` is accepted as a substitute for generator functions.

    Args:
      node: function or class AST node.
      sections: parsed docstring sections.
      start_line: source line of the docstring opening `\"\"\"`.
    """

    # Domain(pytool.docstring-schema):
    # # Returns section requirement
    # A method whose signature declares a non-`None` return type must document that value
    # in a Returns section, or a Yields section for a generator -- either satisfies the
    # requirement. Five shapes never need one: an explicit `-> None` annotation, a bare or
    # qualified `NoReturn` / `Never` annotation (the function never returns a value at all),
    # a property (documented through Summary), and a dunder method (Python's own data-model
    # semantics already say what it returns, so restating it would be noise). Without a
    # return annotation at all the check cannot tell either way and stays silent rather than
    # guessing.

    # guard: only function-like nodes have return annotations
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
      return

    # guard: no return annotation means we can't tell -- skip
    if node.returns is None:
      return

    # an explicit `-> None` annotation needs no Returns section
    if isinstance(node.returns, ast.Constant) and node.returns.value is None:
      return
    no_return_names = ('NoReturn', 'Never')

    # a bare `NoReturn` / `Never` annotation -- the function never returns a value, so a Returns section is
    # meaningless
    if isinstance(node.returns, ast.Name) and node.returns.id in no_return_names:
      return

    # a qualified `typing.NoReturn` / `typing.Never` annotation -- same reasoning as the bare form
    if isinstance(node.returns, ast.Attribute) and node.returns.attr in no_return_names:
      return
    is_property = any(
      isinstance(dec, ast.Name) and dec.id == 'property'
      for dec in node.decorator_list
    )

    # properties never carry Returns sections
    if is_property:
      return

    # dunder methods follow well-known Python data-model semantics --
    # an explicit Returns: section would be redundant noise
    if node.name.startswith('__') and node.name.endswith('__'):
      return

    # a Returns or Yields section satisfies the requirement
    if any(section[0] in ('Returns', 'Yields') for section in sections):
      return

    # render the return annotation for the message
    try:
      return_repr = ast.unparse(node.returns)
    except (AttributeError, ValueError):
      return_repr = '<non-None>'
    self.issues.append(Finding(
      start_line,
      CheckId.DOC_RETURNS,
      f"missing 'Returns:' section in '{node.name}' (return type is {return_repr})"
    ))


  def _ref_exempt_line_indices(self, docstring: str) -> set[int]:
    """
    Return line indices that fall inside ref-exempt sections.

    Ref-exempt sections are registered by the consumer via `[tool.pcf]
    extra_docstring_sections` with `ref_exempt = true`; their bodies carry
    `# ref:` lines and generator-owned content that project tooling consumes,
    so `doc-banned-phrase`, `doc-marker` and `doc-hidden-name` must not flag them.

    Args:
      docstring: the cleaned docstring text.

    Returns:
      Set of line indices (0-based, into `docstring.split('\\n')`) that the
      caller should skip.
    """
    # guard: no ref-exempt sections registered
    if not self.ref_exempt_sections:
      return set()
    lines = docstring.split('\n')
    skip: set[int] = set()
    in_exempt = False
    for idx, line in enumerate(lines):
      stripped = line.strip()

      # enter a ref-exempt section
      if stripped.endswith(':') and stripped[:-1] in self.ref_exempt_sections:
        in_exempt = True
        skip.add(idx)
        continue

      # any other top-level section header ends the ref-exempt scope
      if stripped.endswith(':') and stripped[:-1] in self.sections_order:
        in_exempt = False
        continue

      # collect every line that falls inside a ref-exempt section
      if in_exempt:
        skip.add(idx)
    return skip


  def _check_banned_phrases(self,
                            docstring: str,
                            start_line: int,
                            node_name: str) -> None:
    """
    Reject configured banned phrases anywhere in the docstring body (check `doc-banned-phrase`).

    Banned phrases are loaded from `pyproject.toml` `[tool.pcf]
    banned_docstring_phrases`. Substring match is case-sensitive and applies
    to all sections, including Summary. Ref-exempt sections registered via
    `[tool.pcf]` are skipped.

    Args:
      docstring: the cleaned docstring text.
      start_line: source line of the docstring opening `\"\"\"`.
      node_name: enclosing class/function name for the message.
    """

    # Domain(pytool.docstring-schema):
    # # Configurable banned phrases
    # A project may declare its own list of substrings that must never appear anywhere in a
    # docstring body, in any section including the Summary -- the match is a plain
    # case-sensitive substring test, not a whole-word or regex match, so the list is meant
    # for phrases with no legitimate other reading in that project's own vocabulary. A
    # section a project has explicitly declared exempt from reference-marker scanning is
    # exempt from this check too, since that section's body is generator-owned content the
    # project's own tooling manages, not hand-authored prose.

    # guard: nothing configured
    if not self.banned_docstring_phrases:
      return
    lines = docstring.split('\n')
    skip_idx = self._ref_exempt_line_indices(docstring)
    for phrase in self.banned_docstring_phrases:
      # guard: skip empty phrases (defensive against config typos)
      if not phrase:
        continue
      for idx, line in enumerate(lines):
        # ref-exempt section content is owned by consumer tooling
        if idx in skip_idx:
          continue
        if phrase in line:
          self.issues.append(Finding(
            start_line + idx,
            CheckId.DOC_BANNED_PHRASE,
            f"banned docstring phrase in '{node_name}': '{phrase}'"
          ))


  def _check_comma_chained_summary(self,
                                   node: DocstringHostNode,
                                   docstring: str,
                                   start_line: int,
                                   node_name: str) -> None:
    """
    Reject comma-chained imperative summaries of 3+ clauses joined by `, and` (check `doc-summary`, not run).

    Form `X, Y, and Z.` is the canonical implementation-step chain: the documenting
    canon forbids implementation steps in a Summary. Class summaries are noun-phrases and
    are exempt; method summaries are also exempt when a connecting preposition
    (`for`, `by`, `with`, ...) precedes the first comma -- such summaries list
    criteria/scope, not sequential steps.

    Args:
      node: function or class AST node.
      docstring: the cleaned docstring text.
      start_line: source line of the docstring opening `\"\"\"`.
      node_name: enclosing class/function name for the message.
    """
    # class summaries are noun-phrases; `doc-summary` targets imperative method chains
    if isinstance(node, ast.ClassDef):
      return
    lines = docstring.split('\n')

    # the summary is the first non-empty line, and `doc-summary` judges only that line
    for idx, line in enumerate(lines):
      stripped = line.strip()

      # leading blank lines come before the summary
      if not stripped:
        continue
      if _COMMA_CHAINED_SUMMARY_RE.match(stripped):
        # check for a connecting preposition before the first comma -- if present,
        # the comma-list is scope/criteria, not a sequence of steps
        head = stripped.split(',', 1)[0].lower()
        head_words = set(head.split())
        if head_words & _D6_LIST_PREPOSITIONS:
          break
        self.issues.append(Finding(
          start_line + idx,
          CheckId.DOC_SUMMARY,
          f"comma-chained implementation steps in summary of '{node_name}'"
        ))

      # only the first non-empty line is the summary -- stop after it
      break


  def _check_marker_in_docstring(self,
                                 docstring: str,
                                 start_line: int,
                                 node_name: str) -> None:
    """
    Reject development-marker tokens inside docstring text (check `doc-marker`).

    The configured marker tokens (TODO, TMP, DBG, ref, opt, guard, limit, and the
    `Domain(...)` tag) belong in code comments, never in docstring bodies; the
    documenting canon treats such tags in a docstring as a zero-tolerance blocker. The `Decision:` marker
    is matched only at the start of a docstring line: "decision" is common English
    prose, and a mid-line "decision:" is a domain noun, not a marker.

    Skips ref-exempt sections entirely -- sections registered via
    `[tool.pcf]` with `ref_exempt = true` carry `# ref:` lines as source
    references that consumer tooling strips at runtime. Also skips the label
    of a definition-list entry (`Args:`, `Attributes:`, `Raises:`, `Type
    Parameters:`), where a parameter or attribute named `limit` / `opt` /
    `guard` is a name being documented, not a marker.

    Args:
      docstring: the cleaned docstring text.
      start_line: source line of the docstring opening `\"\"\"`.
      node_name: enclosing class/function name for the message.
    """

    # Domain(pytool.docstring-schema):
    # # No development markers in prose
    # A docstring is caller-facing prose, never a place for the development-marker
    # vocabulary that belongs to code comments -- `TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`,
    # `guard:`, `limit:`, `Decision:`, and the `Domain(...):` tag are all rejected wherever
    # they appear inside a docstring body. `Decision:` is recognized only when it opens a
    # docstring line, since the bare word followed by a colon mid-sentence is ordinary
    # English prose, not the marker. Three contexts are read as something other than a
    # marker use and are exempt: a definition-section label naming a parameter or attribute
    # that happens to share a marker's name (a field can legitimately be called `limit`), a
    # section a project has declared exempt from marker scanning, and a marker token wrapped
    # in backticks as a meta-reference to the marker syntax itself rather than an actual use
    # of it.

    lines = docstring.split('\n')
    skip_idx = self._ref_exempt_line_indices(docstring)
    current_section: str | None = None
    for idx, line in enumerate(lines):
      # ref-exempt section content is owned by consumer tooling
      if idx in skip_idx:
        continue
      stripped = line.strip()

      # track section transitions so definition-list labels can be told apart
      if stripped.endswith(':') and stripped[:-1] in self.sections_order:
        current_section = stripped[:-1]
        continue
      marker_match = _DOCSTRING_MARKERS_RE.search(line)

      # `Decision:` is recognized only when it opens the docstring line -- the bare
      # word with a colon mid-line is domain prose, not a marker
      if marker_match is None and stripped.startswith('Decision:'):
        # `Decision:` opening a line in a definition section is the documented
        # name, not a marker
        if current_section in self.definition_sections:
          continue
        self.issues.append(Finding(
          start_line + idx,
          CheckId.DOC_MARKER,
          f"marker 'Decision:' inside docstring of '{node_name}'; "
          f"markers belong in code comments"
        ))
        continue
      if marker_match:
        # `<name>:` opening a line in a definition section is the documented
        # name, not a marker -- a parameter may legitimately be called `limit`.
        if current_section in self.definition_sections and stripped.startswith(marker_match.group(0)):
          continue

        # detect backtick-wrapped marker literals -- meta-references to the marker
        # syntax in checker/rule docstrings, not actual marker usages.
        before = line[: marker_match.start()]
        after = line[marker_match.end():]
        wrapped = (
          (before.rstrip().endswith('`') or before.rstrip().endswith('`#'))
          and (after.lstrip().startswith('`') or '`' in after.split(' ', 1)[0])
        )

        # meta-references to marker syntax are not violations
        if wrapped:
          continue
        self.issues.append(Finding(
          start_line + idx,
          CheckId.DOC_MARKER,
          f"marker '{marker_match.group(0)}' inside docstring of '{node_name}'; "
          f"markers belong in code comments"
        ))


  def _check_private_names_in_narrative(self,
                                        docstring: str,
                                        start_line: int,
                                        node_name: str) -> None:
    """
    Reject private-name token references in caller-facing docstring narrative (check `doc-hidden-name`).

    A leading-underscore lowercase token in narrative text signals that the
    docstring is narrating internal components -- a violation of the "describe
    WHAT, not HOW" rule: the documenting canon forbids private internal components in
    Scope and Notes unless they are part of the public API.

    Sections that legitimately reference private names are skipped:
    `Subclassing:` / `Overriding:` document hooks subclass authors must use;
    `Notes:` carries advanced-usage detail; `Attributes:` / `Args:` / `Raises:`
    are definition lists checked by other rules; `Type Parameters:` describes
    type variables; ref-exempt sections registered via `[tool.pcf]` cite code
    via `# ref:` lines.

    Args:
      docstring: the cleaned docstring text.
      start_line: source line of the docstring opening `\"\"\"`.
      node_name: enclosing class/function name for the message.
    """

    # Domain(pytool.docstring-schema):
    # # No private names in narrative prose
    # A leading-underscore lowercase token appearing in a docstring's free narrative text is
    # read as the docstring narrating an internal component, which breaks the "describe what
    # a caller sees, not how it is built" rule the same way an implementation-detail phrase
    # does. The check applies only to caller-facing hosts -- a private class or method's own
    # docstring is implementer-facing already, so referencing other private names there is
    # legitimate. Several sections are exempt by their own nature: Subclassing and
    # Overriding document hooks a subclass author must reach into, Notes carries
    # advanced-usage detail, every definition-list section documents named items rather than
    # narrating prose, and a project-declared reference-exempt section is generator-owned. A
    # private token quoted inside a string literal or a template placeholder is a literal
    # value, not a narrated reference, and does not count either.

    lines = docstring.split('\n')
    current_section: str | None = None
    for idx, line in enumerate(lines):
      stripped = line.strip()

      # the exemption is per section, so the current section is tracked as headers pass
      header_hit = False
      for sec_name in self.sections_order:
        if stripped == f'{sec_name}:':
          current_section = sec_name
          header_hit = True
          break

      # the header line itself is not narrative
      if header_hit:
        continue

      # sections that legitimately reference private names are exempt
      if current_section in self.d9_skip_sections:
        continue

      # scan for private-name tokens in caller-facing narrative
      for token_match in _PRIVATE_NAME_RE.finditer(line):
        name = token_match.group(1)

        # allowlisted tokens are exempt
        if name in self.private_name_allowlist:
          continue

        # detect string-literal or template-placeholder context: '_name' and
        # {_effects.gen_rules} are literal values, not code references.
        prev_char = line[token_match.start() - 1] if token_match.start() > 0 else ''

        # string-literal and template-placeholder contexts are not code references
        if prev_char in ("'", '"', '{'):
          continue
        self.issues.append(Finding(
          start_line + idx,
          CheckId.DOC_HIDDEN_NAME,
          f"private internal '{name}' referenced in docstring of '{node_name}'"
        ))

        # one report per line is enough -- avoid spamming on the same line
        break


  def _analyze_docstring(self,
                         node: DocstringHostNode,
                         _is_method: bool = False) -> None:
    """
    Analyze a single docstring for issues.

    Args:
      node: AST node containing the docstring.
      _is_method: whether this is a method inside a class (reserved for future use).
    """
    node_id = id(node)

    # guard: skip already-visited nodes
    if node_id in self._visited_nodes:
      return
    self._visited_nodes.add(node_id)

    # every downstream check needs both the text and its source anchor
    docstring, start_line = self._get_docstring_info(node)

    # guard: node has no docstring
    if docstring is None or start_line is None:
      return

    # docstring width is a separate opt-in from the rest of the docstring checks
    if self.check_line_length:
      self._check_docstring_line_length(docstring, start_line, node.name)

    # every section rule needs the header positions, so the split is done once
    sections = self._parse_sections(docstring)
    if sections:
      self._check_section_order(sections, start_line, node.name)
      self._check_section_formatting(sections, start_line, node.name)
      self._check_empty_line_before_section(docstring, start_line, node.name)

    # the summary must say what a caller sees, so narration of internals is a finding
    self._check_impl_details(docstring, start_line, node.name)

    # property-specific checks
    if isinstance(node, ast.FunctionDef):
      self._check_property_sections(node, docstring, start_line)

    # extended docstring-content checks (gated by config)
    if self.check_docstring_content:
      self._check_docstring_quote_lines(start_line, node.body[0].end_lineno or start_line, node.name)
      if sections:
        self._check_attributes_private_names(sections, start_line, node.name)
      self._check_returns_section_required(node, sections or [], start_line)
      self._check_banned_phrases(docstring, start_line, node.name)

      # Decision: D6 (comma-chained summary) stays retired, not wired in — it cannot tell a
      # step chain from a noun-phrase scope or return-tuple list, and step chains already trip
      # D5 banned phrases or the impl-details check reliably enough; its method is kept

      # marker and private-name checks close the content pass
      self._check_marker_in_docstring(docstring, start_line, node.name)

      # `doc-hidden-name` only fires on caller-facing hosts -- public names and dunder methods; other private
      # classes/methods are implementer-facing, so private-name references are legitimate prose.
      if not node.name.startswith('_') or (node.name.startswith('__') and node.name.endswith('__')):
        self._check_private_names_in_narrative(docstring, start_line, node.name)


  def visit_Module(self, node: ast.Module) -> None:
    """
    Visit a module and analyze docstrings of top-level definitions.

    Args:
      node: module AST node.
    """
    for item in node.body:
      if isinstance(item, ast.ClassDef):
        self.visit_ClassDef(item)
      elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
        self._analyze_docstring(item)


  def visit_ClassDef(self, node: ast.ClassDef) -> None:
    """
    Visit a class definition and analyze its docstring.

    Args:
      node: class definition AST node.
    """
    # track per-class `doc-hidden-name` exemption context: whether the class declares a configured marker
    self._class_ctx_stack.append(self._class_has_d2_exempt_marker(node))
    try:
      self._analyze_docstring(node)

      # visit methods and nested classes within the class
      for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
          self._analyze_docstring(item, _is_method = True)
        elif isinstance(item, ast.ClassDef):
          # recursively visit nested classes
          self.visit_ClassDef(item)
    finally:
      self._class_ctx_stack.pop()


  def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
    """
    Visit a function definition and analyze its docstring.

    Args:
      node: function definition AST node.
    """
    # only analyze top-level functions (not methods, they're handled in visit_ClassDef)
    self._analyze_docstring(node)


  def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
    """
    Visit an async function definition and analyze its docstring.

    Args:
      node: async function definition AST node.
    """
    self._analyze_docstring(node)


  def analyze(self) -> list[Finding]:
    """
    Run all docstring checks and return a list of issues.

    Returns:
      List of `Finding` tuples for each issue found, each carrying its line, check and message.
    """
    return sorted(self.issues, key = lambda issue: issue.line)


# ----------------------------------------------------------------------------------------
# magic-literal detection: supporting helpers.


def _load_project_identifiers(project_root: str) -> frozenset[str]:
  """
  Return the frozen set of identifier tokens in the `.py` files under `project_root` that git does not ignore.

  Used to validate string literals appearing in member-name contexts
  (e.g., `'_foo' in cls.__dict__`): if the literal matches any identifier that
  occurs anywhere in the project's code (declarations, uses, attribute accesses, and
  keywords alike), it is considered a real member name.

  Only NAME tokens from the tokenizer are collected, so identifier-like substrings
  appearing inside string literals, comments, or docstrings are excluded.

  Args:
    project_root: project root directory to scan recursively.

  Returns:
    Frozen set of identifier tokens seen across the Python files under `project_root` that git does not ignore.
  """
  # a memoised answer for this root is returned without recomputing it
  if (cached := _PROJECT_IDENTIFIERS_CACHE.get(project_root)) is not None:
    return cached

  # collect NAME tokens project-wide so a member-name literal can be validated
  idents: set[str] = set()
  for path in py_sources.query_python_files(project_root):
    try:
      with open(path, 'rb') as handle:
        for tok in tokenize.tokenize(handle.readline):
          if tok.type == tokenize.NAME:
            idents.add(tok.string)
    except (OSError, tokenize.TokenError, SyntaxError):
      continue

  # freeze and memoize -- the scan is expensive and the tree does not change mid-run
  frozen = frozenset(idents)
  _PROJECT_IDENTIFIERS_CACHE[project_root] = frozen
  return frozen


def _collect_waivered_tails_from_tree(tree: ast.Module, source_lines: list[str]) -> set[str]:
  """
  Return callable tail names whose bodies carry a valid external-callers-may-inline-literals waiver.

  For each tag-matching line found in `source_lines`, the innermost `FunctionDef`
  or `AsyncFunctionDef` body covering that line owns the waiver. The function's
  own name is added; for an `__init__` the enclosing class name is also added,
  so constructor call-sites resolve via the class tail.

  Args:
    tree: parsed AST module for the source.
    source_lines: source lines of the same module.

  Returns:
    Set of callable tail names exempted by this module's valid waivers.
  """
  tails: set[str] = set()

  # locate the strict tag lines first; without one there is nothing to attribute
  tag_lines: list[int] = []
  for idx, line in enumerate(source_lines, start = 1):
    if _CALLERS_WAIVER_STRICT_RE.match(line):
      tag_lines.append(idx)

  # guard: no tags in this module
  if not tag_lines:
    return tails

  # map every callable body to its span so a tag resolves to the innermost owner
  funcs: list[tuple[int, int, str, str | None]] = []

  def _walk(node: ast.AST, cls_name: str | None) -> None:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
      start = node.body[0].lineno
      last = node.body[-1]
      end = getattr(last, 'end_lineno', last.lineno) or last.lineno
      funcs.append((start, end, node.name, cls_name))
    new_cls = node.name if isinstance(node, ast.ClassDef) else cls_name
    for child in ast.iter_child_nodes(node):
      _walk(child, new_cls)

  # populate the span table before any tag is resolved against it
  _walk(tree, None)

  # the innermost body containing the tag owns it -- the smallest span wins
  for lineno in tag_lines:
    candidates = [ func for func in funcs if func[0] <= lineno <= func[1] ]

    # a stray tag at a non-function position is ignored here and reported by the validator
    if not candidates:
      continue
    innermost = min(candidates, key = lambda func: func[1] - func[0])
    _start, _end, fname, cname = innermost
    tails.add(fname)

    # constructor waivers also exempt calls via the class name (ArgumentSpec(...))
    if fname == '__init__' and cname is not None:
      tails.add(cname)

  # these tails let call sites inline literals the callee declared its callers may pass
  return tails


def _load_waivered_callable_tails(project_root: str) -> frozenset[str]:
  """
  Return the project-wide set of callable tail names exempted by callers-waivers.

  Scans every `.py` file under `project_root` that git does not ignore and whose contents mention the tag,
  parses each, and aggregates the tails reported by `_collect_waivered_tails_from_tree`.

  Args:
    project_root: project root directory to scan recursively.

  Returns:
    Frozen set of tail names. Empty if no valid waivers exist in the project.
  """
  # a memoised answer for this root is returned without recomputing it
  if (cached := _WAIVERED_TAILS_CACHE.get(project_root)) is not None:
    return cached

  # aggregate every module's waivers -- a call site may live in a different file
  tails: set[str] = set()
  for path in py_sources.query_python_files(project_root):
    try:
      with open(path, 'r', encoding = 'utf-8') as handle:
        source = handle.read()
    except OSError:
      continue

    # a file that does not mention the tag at all is passed over (fast path)
    if _CALLERS_WAIVER_TAG not in source:
      continue
    try:
      tree = ast.parse(source, filename = path)
    except SyntaxError:
      continue
    tails.update(_collect_waivered_tails_from_tree(tree, split_source_lines(source)))

  # freeze and memoize -- the project-wide scan must run once per root
  frozen = frozenset(tails)
  _WAIVERED_TAILS_CACHE[project_root] = frozen
  return frozen


def _collect_waivered_classes_from_tree(tree: ast.Module, source_lines: list[str]) -> set[str]:
  """
  Return class names whose bodies carry a valid class-scope callers-may-inline-literals waiver.

  For each tag-matching line, the innermost enclosing scope (class or function body)
  determines ownership. Tag lines whose innermost scope is a `ClassDef` body contribute
  that class's name. Tag lines whose innermost scope is a function body are
  function-scope and handled by `_collect_waivered_tails_from_tree`; this collector
  ignores them.

  Args:
    tree: parsed AST module for the source.
    source_lines: source lines of the same module.

  Returns:
    Set of class names exempted by this module's valid class-scope waivers.
  """
  classes: set[str] = set()

  # locate the strict tag lines first; without one there is nothing to attribute
  tag_lines: list[int] = []
  for idx, line in enumerate(source_lines, start = 1):
    if _CALLERS_WAIVER_STRICT_RE.match(line):
      tag_lines.append(idx)

  # guard: no tags in this module
  if not tag_lines:
    return classes

  # (start, end, name, kind) for every class/function body
  nodes: list[tuple[int, int, str, str]] = []

  def _walk(node: ast.AST) -> None:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
      start = node.body[0].lineno
      last = node.body[-1]
      end = getattr(last, 'end_lineno', last.lineno) or last.lineno
      nodes.append((start, end, node.name, 'func'))
    elif isinstance(node, ast.ClassDef) and node.body:
      start = node.body[0].lineno
      last = node.body[-1]
      end = getattr(last, 'end_lineno', last.lineno) or last.lineno
      nodes.append((start, end, node.name, 'class'))
    for child in ast.iter_child_nodes(node):
      _walk(child)

  # populate the span table before any tag is resolved against it
  _walk(tree)

  # the innermost scope owns the tag; only class-scope ownership is collected here
  for lineno in tag_lines:
    candidates = [ scope for scope in nodes if scope[0] <= lineno <= scope[1] ]

    # a tag outside any scope is ignored here and reported by the validator
    if not candidates:
      continue
    innermost = min(candidates, key = lambda scope: scope[1] - scope[0])
    _start, _end, name, kind = innermost

    # collect class-scope tags only -- function-scope is handled by the tails collector
    if kind == 'class':
      classes.add(name)

  # these class names let formatter-style call chains inline literals
  return classes


def _load_waivered_classes(project_root: str) -> frozenset[str]:
  """
  Return the project-wide set of class names exempted by class-scope callers-waivers.

  Scans every `.py` file under `project_root` that git does not ignore and whose contents mention the tag,
  parses each, and aggregates the class names reported by
  `_collect_waivered_classes_from_tree`.

  Args:
    project_root: project root directory to scan recursively.

  Returns:
    Frozen set of class names. Empty if no valid class-scope waivers exist.
  """
  # a memoised answer for this root is returned without recomputing it
  if (cached := _WAIVERED_CLASSES_CACHE.get(project_root)) is not None:
    return cached

  # aggregate every module's class-scope waivers -- callers live in other files
  classes: set[str] = set()
  for path in py_sources.query_python_files(project_root):
    try:
      with open(path, 'r', encoding = 'utf-8') as handle:
        source = handle.read()
    except OSError:
      continue

    # a file that does not mention the tag at all is passed over (fast path)
    if _CALLERS_WAIVER_TAG not in source:
      continue
    try:
      tree = ast.parse(source, filename = path)
    except SyntaxError:
      continue
    classes.update(_collect_waivered_classes_from_tree(tree, split_source_lines(source)))

  # freeze and memoize -- the project-wide scan must run once per root
  frozen = frozenset(classes)
  _WAIVERED_CLASSES_CACHE[project_root] = frozen
  return frozen


def _is_env_read_call(call: ast.Call) -> bool:
  """
  Return True if `call` reads an environment variable.

  Matches `os.getenv(...)`, bare `getenv(...)`, and `os.environ.get(...)`.

  Args:
    call: the Call AST node.

  Returns:
    True if the call is a recognized env-var read.
  """
  tail = _resolve_func_tail(call.func)

  # `getenv(...)` / `os.getenv(...)` / `anything.getenv(...)` is an env read
  if tail in _ENV_READ_CALL_TAILS:
    return True

  # `<expr>.environ.get(...)` (typically `os.environ.get(...)`)
  if isinstance(call.func, ast.Attribute) and call.func.attr == 'get':
    receiver = call.func.value
    if isinstance(receiver, ast.Attribute) and receiver.attr == 'environ':
      return True
  return False


def _is_os_environ_ref(expr: ast.expr) -> bool:
  """
  Return True if `expr` refers to `os.environ` or its keys view.

  Matches `os.environ` and `os.environ.keys()` (same shape for membership tests). A bare
  `environ` name is not recognized, and neither are `.items()`/`.values()`, because
  they do not appear on the RHS of a name membership check.

  Args:
    expr: the AST expression node.

  Returns:
    True if the expression resolves to `os.environ` (or its `.keys()`).
  """
  # `os.environ` attribute access (the receiver must be the name `os`; a bare `environ` name is not matched)
  if isinstance(expr, ast.Attribute) and expr.attr == 'environ':
    receiver = expr.value
    return isinstance(receiver, ast.Name) and receiver.id == 'os'

  # `os.environ.keys()` -- membership check shape
  if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) \
      and expr.func.attr == 'keys':
    return _is_os_environ_ref(expr.func.value)
  return False


def _resolve_func_tail(func: ast.expr) -> str | None:
  """
  Return the last segment of a call's func expression.

  For `foo.bar.baz(...)` returns `'baz'`; for `foo(...)` returns `'foo'`;
  for a complex expression like `x[0](...)` returns `None`.

  Args:
    func: the AST expression node used as a call's `func`.

  Returns:
    The final name segment, or `None` if not resolvable.
  """
  # simple name call
  if isinstance(func, ast.Name):
    return func.id

  # attribute-chain call
  if isinstance(func, ast.Attribute):
    return func.attr
  return None


# ----------------------------------------------------------------------------------------
class MagicLiteralAnalyzer(ast.NodeVisitor):
  """
  AST visitor that flags magic numeric and string literals used inline.

  Enforces the magic-literal rule: every inline numeric or string literal that
  encodes structural or domain meaning must be a named constant (an enum member or
  a constants-container attribute) or carry a `# waiver: <reason>` comment on the
  preceding line. Literals in auto-exempt values and contexts are not flagged.
  """
  # waiver: AST visitor methods must follow visit_NodeType naming convention required by ast.NodeVisitor
  # pylint: disable=invalid-name

  def __init__(self,
               source_lines: list[str],
               *,
               project_root: str | None = None,
               allowed_numbers: list[float] | None = None,
               allowed_strings: list[str] | None = None) -> None:
    """
    Initialize the magic-literal analyzer.

    Args:
      source_lines: list of source code lines, used for waiver detection.
      project_root: optional project root directory; when provided, enables
        cross-file validation of string literals used as member names.
      allowed_numbers: extra numeric values never flagged as magic, merged onto
        the built-in trivial set.
      allowed_strings: extra string values never flagged as magic, merged onto
        the built-in trivial set.
    """
    self.source_lines = source_lines
    self.project_root = project_root

    # trivial-literal sets: built-in defaults widened by consumer config
    self.trivial_numbers = _TRIVIAL_NUMBERS | frozenset(allowed_numbers or [])
    self.trivial_strings = _TRIVIAL_STRINGS | frozenset(allowed_strings or [])

    # lazy-loaded set of project-wide identifiers (populated on first member-name check)
    # opt: held for the analyzer's life -- the project's files do not change during one run
    self._project_idents: frozenset[str] | None = None

    # lazy-loaded set of callable tails exempted by external-callers-may-inline-literals waivers
    # opt: held for the analyzer's life -- the project's files do not change during one run
    self._waivered_tails: frozenset[str] | None = None

    # lazy-loaded set of class names exempted by class-scope callers waivers
    # opt: held for the analyzer's life -- the project's files do not change during one run
    self._waivered_classes: frozenset[str] | None = None

    # findings collected with their line and check
    self.issues: list[Finding] = []


  def visit(self, node: ast.AST) -> None:
    """
    Walk the tree root and dispatch to `visit_*` methods.

    Annotates every node with `parent` and `parent_field` on the first call, then
    defers to the base implementation.

    Args:
      node: the root AST node (typically the module).
    """
    # annotate parents only on the root invocation (module has no parent)
    if not hasattr(node, 'parent'):
      self._annotate_parents(node)

      # per-module tag-validation runs once, at the root entry
      if isinstance(node, ast.Module):
        self._validate_callers_waivers(node)
    super().visit(node)


  @staticmethod
  def _annotate_parents(root: ast.AST) -> None:
    """
    Annotate every descendant of `root` with `.parent` and `.parent_field`.

    Args:
      root: the root AST node.
    """
    # module root has no parent
    # waiver: ast.AST has no declared `parent` slot so direct assignment fails mypy
    setattr(root, 'parent', None)  # noqa: B010
    # waiver: ast.AST has no declared `parent_field` slot so direct assignment fails mypy
    setattr(root, 'parent_field', None)  # noqa: B010

    # ast nodes carry no upward link, so every context check downstream needs this pass
    for parent in ast.walk(root):
      for field_name, value in ast.iter_fields(parent):
        if isinstance(value, list):
          for item in value:
            if isinstance(item, ast.AST):
              # waiver: ast.AST has no declared `parent` slot so direct assignment fails mypy
              setattr(item, 'parent', parent)  # noqa: B010
              # waiver: ast.AST has no declared `parent_field` slot so direct assignment fails mypy
              setattr(item, 'parent_field', field_name)  # noqa: B010
        elif isinstance(value, ast.AST):
          # waiver: ast.AST has no declared `parent` slot so direct assignment fails mypy
          setattr(value, 'parent', parent)  # noqa: B010
          # waiver: ast.AST has no declared `parent_field` slot so direct assignment fails mypy
          setattr(value, 'parent_field', field_name)  # noqa: B010


  def visit_Constant(self, node: ast.Constant) -> None:
    """
    Check a Constant node for magic-literal violations.

    Args:
      node: the Constant AST node.
    """

    # Domain(pytool.code-discipline):
    # # Magic literal flagging positions
    # A numeric or string literal is judged only when it sits in a position where a bare
    # value is meaningful on its own: a call argument, either side of a comparison, a
    # subscript index, a returned value, the right side of an augmented assignment, or one
    # operand of a binary operation whose other operand is not itself a literal. Every other
    # position -- a plain assignment's right-hand side, an element sitting inside a
    # container literal -- is not judged at all, because a name or a container already
    # supplies the context a bare literal would otherwise be missing. Before position is
    # even checked, a handful of values are exempt outright regardless of where they sit: a
    # small set of trivial numbers (2 and 4, their reciprocals one half and one quarter, -1,
    # 0, 1; larger powers of two such as 8 and 16 are not trivial), the empty
    # string, a handful of universal literal-repr strings (`None`, `null`, `set()`, an
    # underscore or double-underscore placeholder), a string made only of punctuation or
    # whitespace, and any string carrying a `{`, `}`, or `%` character (a format-template
    # marker). A project may widen the trivial sets with its own configured extra numbers
    # and strings.

    # bools are Constant(True/False) and never magic
    if isinstance(node.value, bool):
      return

    # only strings and numbers can be magic literals
    if not isinstance(node.value, (str, int, float)):
      return

    # a numeric value in the trivial set is not magic
    if isinstance(node.value, (int, float)) and node.value in self.trivial_numbers:
      return

    # string exemptions: empty, trivial, punctuation-only, or a format template
    if isinstance(node.value, str):
      # an empty string is not magic
      if not node.value:
        return

      # a trivial marker string (underscore, dunder-placeholder, etc.) is not magic
      if node.value in self.trivial_strings:
        return

      # a whitespace/punctuation-only string is not magic
      if _PUNCT_ONLY_RE.match(node.value):
        return

      # a format placeholder template is not magic
      if any(char in node.value for char in _FORMAT_PLACEHOLDER_CHARS):
        return

    # a literal outside a flagging context is not reported
    if not self._is_flag_context(node):
      return

    # a literal in a skip context is not reported
    if self._is_skip_context(node):
      return

    # a waiver on the surrounding line exempts the literal
    if _has_waiver(self.source_lines, node.lineno):
      return

    # a literal inside a TMP-marked statement or block is exempt
    if self._has_tmp_coverage(node):
      return

    # validated-name context: member-name probes (`'X' in __dict__` / `in vars()` / `in dir()`)
    # and TypeVar/NewType bound-string forward references. Skip if every identifier token in
    # the string exists in the project, flag with a stronger message otherwise.
    if isinstance(node.value, str) and self._is_validated_name_context(node):
      idents = self._load_project_identifiers()

      # guard: no project index available -- fall back to skip (trust the name)
      if idents is None:
        return
      missing = [ tok for tok in _IDENT_TOKEN_RE.findall(node.value)
                  if tok not in _SKIP_TOKEN_NAMES and tok not in idents
                  and not (tok.startswith('__') and tok.endswith('__')) ]

      # every token resolves to a known identifier -- real name reference
      if not missing:
        return

      # unknown name(s) -- likely typo or stale reference
      display = ', '.join(repr(tok) for tok in missing)
      self.issues.append(Finding(
        node.lineno,
        CheckId.MAGIC_LITERAL,
        f"name reference {display} not found in the project -- typo or stale reference?",
      ))
      return

    # nothing exempted the literal -- report it as magic
    self.issues.append(Finding(
      node.lineno,
      CheckId.MAGIC_LITERAL,
      self._format_message(node.value),
    ))


  def _load_project_identifiers(self) -> frozenset[str] | None:
    """
    Return the project-wide identifier set, loaded lazily on first use.

    Returns:
      Frozen set of identifiers, or None if no project root was configured.
    """
    # guard: no project root -- validation disabled
    if self.project_root is None:
      return None
    if self._project_idents is None:
      self._project_idents = _load_project_identifiers(self.project_root)
    return self._project_idents


  def _load_waivered_tails(self) -> frozenset[str]:
    """
    Return callable tails exempted by external-callers-may-inline-literals waivers.

    Returns:
      Frozen set of tail names. Empty when no project root is configured or
      when no valid waivers exist in the project.
    """
    # guard: no project root -- treat as empty
    if self.project_root is None:
      return frozenset()
    if self._waivered_tails is None:
      self._waivered_tails = _load_waivered_callable_tails(self.project_root)
    return self._waivered_tails


  def _load_waivered_classes(self) -> frozenset[str]:
    """
    Return class names exempted by class-scope external-callers-may-inline-literals waivers.

    Returns:
      Frozen set of class names. Empty when no project root is configured or
      when no valid class-scope waivers exist in the project.
    """
    # guard: no project root -- treat as empty
    if self.project_root is None:
      return frozenset()
    if self._waivered_classes is None:
      self._waivered_classes = _load_waivered_classes(self.project_root)
    return self._waivered_classes


  def _has_formatter_receiver(self, func: ast.expr) -> bool:
    """
    Return True if `func` is an attribute chain whose root is a waivered formatter class.

    Matches:
      - Instance method calls: `Cls().m(...)`, `Cls().m.n(...)`.
      - Classmethod calls:     `Cls.m(...)`, `Cls.at('x').format(...)`.
      - Ctor-chain calls:      `Cls(x).m1(...).m2(...)`.
      - Any `.logger.<method>(...)` chain, regardless of the root receiver
        (receiver-type-agnostic; kept as a built-in shorthand).

    The chain's innermost receiver must resolve to a class name in the project-wide
    class-scope waiver set (see `_load_waivered_classes`), either as a bare `Name`
    (classmethod call) or as a `Call.func` (constructor call), or the chain must
    traverse a `.logger` attribute hop.

    Args:
      func: the `func` expression of an outer Call node.

    Returns:
      True if a waivered formatter-class method call is detected.
    """
    cur: ast.expr | None = func
    while isinstance(cur, ast.Attribute):
      # any `.logger.<method>` hop in the chain marks this as a logger call
      if cur.attr == 'logger':
        return True
      cur = cur.value
    waivered = self._load_waivered_classes()

    # classmethod call: `Cls.method(...)` -- root is a bare Name
    if isinstance(cur, ast.Name):
      return cur.id in waivered

    # instance method call: `Cls().method(...)` -- root is a constructor Call
    if isinstance(cur, ast.Call):
      return _resolve_func_tail(cur.func) in waivered
    return False


  def _validate_callers_waivers(self, tree: ast.Module) -> None:
    """
    Emit issues for malformed or misplaced `pcf-external-callers-may-inline-literals` tags.

    Rules enforced:
      - Tag must be a standalone comment line (optional leading whitespace, then `#`).
      - Tag must carry a non-empty reason after `--`.
      - Tag must lie inside a `FunctionDef`/`AsyncFunctionDef` body (function-scope)
        OR directly inside a `ClassDef` body, not nested in any method (class-scope).

    Args:
      tree: the parsed module AST.
    """
    func_ranges: list[tuple[int, int]] = []
    class_body_ranges: list[tuple[int, int]] = []
    for node in ast.walk(tree):
      if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
        start = node.body[0].lineno
        last = node.body[-1]
        end = getattr(last, 'end_lineno', last.lineno) or last.lineno
        func_ranges.append((start, end))
      elif isinstance(node, ast.ClassDef) and node.body:
        start = node.body[0].lineno
        last = node.body[-1]
        end = getattr(last, 'end_lineno', last.lineno) or last.lineno
        class_body_ranges.append((start, end))

    # the two failure texts are built once and reused across every offending line
    misplaced_msg = (
      "misplaced pcf-external-callers-may-inline-literals waiver"
      " -- must be a standalone comment line inside a function/method body,"
      " or directly in a class body (not nested in a method)"
    )
    empty_reason_msg = (
      "pcf-external-callers-may-inline-literals waiver must have a non-empty reason after `--`"
    )

    # a tag that is malformed or out of scope grants nothing, so it is reported
    for idx, line in enumerate(self.source_lines, start = 1):
      # a quick filter passes over lines without the tag token
      if _CALLERS_WAIVER_ANY_RE.search(line) is None:
        continue

      # an inline trailing tag (line does not start with a '#' comment) is misplaced
      stripped = line.lstrip()
      if not stripped.startswith('#'):
        self.issues.append(Finding(idx, CheckId.MAGIC_LITERAL, misplaced_msg))
        continue

      # flag a tag without a non-empty reason after `--`
      if not _CALLERS_WAIVER_STRICT_RE.match(line):
        self.issues.append(Finding(idx, CheckId.MAGIC_LITERAL, empty_reason_msg))
        continue

      # function-scope placement -- tag inside any function body (including methods)
      if any(start <= idx <= end for start, end in func_ranges):
        continue

      # class-scope placement -- tag directly in a class body (method-local
      # placement is already caught by func_ranges above, so this matches only direct
      # class-body children)
      if any(start <= idx <= end for start, end in class_body_ranges):
        continue

      # neither scope matched -- misplaced
      self.issues.append(Finding(idx, CheckId.MAGIC_LITERAL, misplaced_msg))


  @staticmethod
  def _is_validated_name_context(node: ast.Constant) -> bool:
    """
    Return True if `node` is a string literal whose value must refer to a real project name.

    Covers:
      - Member-name probes: `'X' in EXPR.__dict__`, `'X' in vars(EXPR)`, `'X' in dir(EXPR)`.
      - Member-name `.get` lookups: `EXPR.__dict__.get('X', ...)`, `vars(EXPR).get('X', ...)`.
      - TypeVar/NewType bound-string forward references:
        `TypeVar('T', bound = '_BaseClass')`.
      - Field-name first positional arg of `.field_filter(...)` method calls:
        `db.field_filter('_store_mode', '==', value)`.

    Args:
      node: the Constant AST node.

    Returns:
      True if the literal is used as a name reference that must be validated.
    """

    # Domain(pytool.code-discipline):
    # # Validated name-reference context
    # A handful of string-literal positions are not judged as magic values at all but as
    # name references that must resolve to something real in the project: the probed name
    # in a member-name membership test or lookup (`'X' in obj.__dict__`, `vars(obj).get('X')`,
    # a `dir(obj)` membership check), a forward-reference bound string on a `TypeVar` or
    # `NewType`, the declared symbol name passed as the first positional of a type-machinery
    # constructor (`TypeVar`, `NewType`, `NamedTuple`, an enum base, and similar), the field
    # name passed to a project-specific field-lookup method, and the attribute-name
    # positional of `getattr` / `setattr` / `hasattr` / `delattr`. A skip context that
    # exempts the literal comes first, so a string inside an ALL_CAPS assignment target, a
    # logging call argument, or a `raise` is never validated at all. Otherwise such a literal
    # is checked against every name token that occurs anywhere in the project's own source --
    # declarations, uses, attribute accesses, and keyword names alike; every token resolving
    # is treated as a genuine reference and passes silently, while any token that does not
    # resolve is flagged as a likely typo or a stale reference rather than as an ordinary
    # magic literal.

    parent = getattr(node, 'parent', None)

    # member-name probe: LHS of `in`/`not in` Compare against __dict__ / vars / dir
    if isinstance(parent, ast.Compare) and parent.left is node:
      if parent.ops and isinstance(parent.ops[0], (ast.In, ast.NotIn)):
        if parent.comparators:
          comp = parent.comparators[0]
          if isinstance(comp, ast.Attribute) and comp.attr == '__dict__':
            return True
          if isinstance(comp, ast.Call):
            tail = _resolve_func_tail(comp.func)
            if tail in _MEMBER_LIST_CALL_NAMES:
              return True

    # TypeVar/NewType(..., bound = 'X') kwarg
    if isinstance(parent, ast.keyword) and parent.arg == 'bound':
      call = getattr(parent, 'parent', None)
      if isinstance(call, ast.Call):
        tail = _resolve_func_tail(call.func)
        if tail in _NAME_ARG_CALL_NAMES:
          return True

    # first positional of TypeVar/NewType/NamedTuple/Enum/...: declared symbol name,
    # must resolve against the project identifier index.
    if isinstance(parent, ast.Call) and parent.args and parent.args[0] is node:
      tail = _resolve_func_tail(parent.func)
      if tail in _NAME_ARG_CALL_NAMES:
        return True

    # field-name arg of `.field_filter(...)`: first positional is the field name
    if isinstance(parent, ast.Call) and parent.args and parent.args[0] is node:
      tail = _resolve_func_tail(parent.func)
      if tail in _FIELD_NAME_METHOD_NAMES:
        return True

    # member-name `.get` lookup: `EXPR.__dict__.get('name', default)` or `vars(EXPR).get('name', ...)`
    # first positional is the attribute name, same semantic as `'name' in EXPR.__dict__`.
    if isinstance(parent, ast.Call) and parent.args and parent.args[0] is node:
      func = parent.func
      if isinstance(func, ast.Attribute) and func.attr == 'get':
        receiver = func.value

        # `<anything>.__dict__.get(...)`
        if isinstance(receiver, ast.Attribute) and receiver.attr == '__dict__':
          return True

        # `vars(<anything>).get(...)` or `dir(<anything>).get(...)` (dir returns list, but be consistent)
        if isinstance(receiver, ast.Call):
          recv_tail = _resolve_func_tail(receiver.func)
          if recv_tail in _MEMBER_LIST_CALL_NAMES:
            return True

    # attribute-name 2nd positional of getattr/setattr/hasattr/delattr: a literal name
    # must resolve to a real project identifier (dynamic name exprs never reach this visitor).
    if isinstance(parent, ast.Call) and len(parent.args) >= 2 and parent.args[1] is node:
      tail = _resolve_func_tail(parent.func)
      if tail in _ATTR_NAME_BUILTINS:
        return True

    # no name-reference context matched -- the literal is judged as an ordinary value
    return False


  def _has_tmp_coverage(self, node: ast.Constant) -> bool:
    """
    Return True if `node` lies inside a `# TMP`-marked statement or block.

    Matches an inline `# TMP` on the literal's own line, and a `# TMP` on the
    line immediately above any enclosing statement in the AST ancestor chain.

    Args:
      node: the Constant AST node (must have `.parent` annotations).

    Returns:
      True if a TMP marker covers this literal.
    """
    # inline TMP on the literal's own line
    if _has_tmp_marker_at_line(self.source_lines, node.lineno):
      return True

    # line immediately above the literal's own line (covers the case where the literal sits
    # on the first line of a TMP-covered statement, so no distinct ancestor lineno exists)
    if _has_tmp_marker_at_line(self.source_lines, node.lineno - 1):
      return True

    # walk ancestors; for each distinct lineno, check the line immediately above
    checked: set[int] = { node.lineno }
    cur: ast.AST | None = getattr(node, 'parent', None)
    while cur is not None:
      lineno = getattr(cur, 'lineno', None)
      if isinstance(lineno, int) and lineno not in checked:
        checked.add(lineno)

        # the line above the ancestor's first line carries the marker
        if _has_tmp_marker_at_line(self.source_lines, lineno - 1):
          return True
      cur = getattr(cur, 'parent', None)

    # no TMP marker on the literal's own line or above any of its ancestors
    return False


  @staticmethod
  def _is_flag_context(node: ast.Constant) -> bool:
    """
    Return True if `node`'s parent is one of the flagging positions.

    Args:
      node: the Constant AST node (must have `.parent`/`.parent_field`).

    Returns:
      True if the literal appears in a context where magic values are forbidden.
    """
    parent = getattr(node, 'parent', None)
    field_name = getattr(node, 'parent_field', None)

    # guard: orphaned node (should not happen after annotation)
    if parent is None:
      return False

    # call positional or keyword argument
    if isinstance(parent, ast.Call) and field_name in ('args',):
      return True
    if isinstance(parent, ast.keyword):
      return True

    # compare left or comparator
    if isinstance(parent, ast.Compare):
      return True

    # subscript slice (a trivial int index was already filtered above)
    if isinstance(parent, ast.Subscript) and field_name == 'slice':
      return True

    # return value
    if isinstance(parent, ast.Return) and field_name == 'value':
      return True

    # augmented-assign right-hand side
    if isinstance(parent, ast.AugAssign) and field_name == 'value':
      return True

    # binary-operator operand whose other operand is not a constant
    if isinstance(parent, ast.BinOp):
      other = parent.right if field_name == 'left' else parent.left
      return not isinstance(other, ast.Constant)

    # any other position (plain assignment, container element) is not a flagging context
    return False


  def _is_skip_context(self, node: ast.Constant) -> bool:
    """
    Return True if one of the skip conditions applies to `node`.

    Args:
      node: the Constant AST node.

    Returns:
      True if the literal should be exempted from flagging.
    """

    # Domain(pytool.code-discipline):
    # # Structural skip contexts
    # A literal is exempt from magic-literal flagging when its position marks it as
    # something other than a domain value: a function's default-argument value, a piece of
    # an f-string, a `match`/`case` pattern, a module/class/function docstring, the
    # right-hand side of an assignment whose target is an ALL_CAPS name or a dunder (the
    # named-constant escape hatch), a member of an enum class body, or a decorator
    # expression. A handful of environment-variable idioms are exempt by shape rather than
    # position: the `'0'`/`'1'`/`'true'`/`'false'`/`'yes'`/`'no'`/`'on'`/`'off'` tokens
    # compared against an environment read are shell convention, not domain data; the
    # `__name__ == '__main__'` guard is exempt on either side of the comparison; and a
    # literal used as an environment-variable name, whether tested for membership in or
    # subscripted out of the environment mapping, is exempt as well.

    # direct-parent checks (fast path)
    parent = getattr(node, 'parent', None)
    field_name = getattr(node, 'parent_field', None)

    # function default argument (FunctionDef.defaults / kw_defaults / Lambda.args defaults)
    if field_name in ('defaults', 'kw_defaults'):
      return True

    # f-string piece
    if isinstance(parent, (ast.JoinedStr, ast.FormattedValue)):
      return True

    # match/case pattern
    if isinstance(parent, (ast.MatchValue, ast.MatchSingleton)):
      return True

    # first statement of a module/class/function where the value is a str -> docstring
    if self._is_docstring(node):
      return True

    # env-var boolean idiom: `os.getenv(VAR) == '1'`, `os.environ.get(VAR) != '0'`, etc.
    # the '0'/'1'/'true'/... string is shell convention, not a domain value.
    if self._is_env_bool_compare(node):
      return True

    # main-guard idiom: `__name__ == '__main__'` (either side of the compare)
    if isinstance(parent, ast.Compare) \
        and isinstance(node.value, str) and node.value == '__main__':
      others: list[ast.expr] = [ parent.left, *parent.comparators ]
      for other in others:
        # the literal itself is not one of the other operands
        if other is node:
          continue
        if isinstance(other, ast.Name) and other.id == '__name__':
          return True

    # env-var name membership: `<const> in os.environ` / `<const> not in os.environ`
    if isinstance(parent, ast.Compare) and parent.left is node \
        and parent.ops and isinstance(parent.ops[0], (ast.In, ast.NotIn)):
      for comp in parent.comparators:
        if _is_os_environ_ref(comp):
          return True

    # env-var name subscript: `os.environ[<const>]`
    if isinstance(parent, ast.Subscript) and field_name == 'slice' \
        and _is_os_environ_ref(parent.value):
      return True

    # the remaining skips are declared by an ancestor, not by the direct parent
    return self._has_skip_ancestor(node)


  @staticmethod
  def _is_docstring(node: ast.Constant) -> bool:
    """
    Return True if `node` is the value of a docstring `Expr` statement.

    Args:
      node: the Constant AST node.

    Returns:
      True if the node is the first statement's string value in module/class/function.
    """
    # a docstring is always a string value
    if not isinstance(node.value, str):
      return False

    # a docstring is recognised by position, which takes the parent chain to establish
    parent = getattr(node, 'parent', None)

    # a docstring value lives under an Expr statement
    if not (isinstance(parent, ast.Expr) and getattr(node, 'parent_field', None) == 'value'):
      return False

    # only a module, class, or function body can host a docstring
    grandparent = getattr(parent, 'parent', None)

    # a docstring Expr is the first body element of a module/class/function
    if not isinstance(grandparent, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
      return False

    # the string is a docstring only when it is that body's very first statement
    return bool(grandparent.body) and grandparent.body[0] is parent


  @staticmethod
  def _is_env_bool_compare(node: ast.Constant) -> bool:
    """
    Return True if `node` is an env-var boolean comparator (`'0'`, `'1'`, `'true'`, ...).

    Matches Compare nodes whose LHS is an env-var read -- `os.getenv(VAR)`,
    `os.environ.get(VAR)`, etc. -- and whose RHS is the tested literal.

    Args:
      node: the Constant AST node.

    Returns:
      True if the literal is the RHS of an env-var boolean compare.
    """
    # only string literals in the env-bool set qualify
    if not (isinstance(node.value, str) and node.value in _ENV_BOOL_STRINGS):
      return False

    # the idiom is a comparison, so the literal must sit on one side of a Compare
    parent = getattr(node, 'parent', None)

    # the literal must be a comparator of a Compare node
    if not (isinstance(parent, ast.Compare) and node in parent.comparators):
      return False

    # normalisation calls wrap the env read, so unwrap them before testing the receiver
    left = parent.left

    # unwrap `.lower()` / `.strip()` chains so the LHS env-var read is reachable
    while isinstance(left, ast.Call) and isinstance(left.func, ast.Attribute) \
        and left.func.attr in ('lower', 'upper', 'strip', 'lstrip', 'rstrip'):
      left = left.func.value
    return isinstance(left, ast.Call) and _is_env_read_call(left)


  def _has_skip_ancestor(self, node: ast.Constant) -> bool:
    """
    Walk up from `node` and return True if any ancestor triggers a skip.

    Args:
      node: the Constant AST node.

    Returns:
      True if a skip-triggering ancestor is found.
    """
    cur_field = getattr(node, 'parent_field', None)
    cur = getattr(node, 'parent', None)
    child = node

    # a skip can be declared anywhere above the literal, so the whole chain is walked
    while cur is not None:
      # call-based skips (apply only when we came up directly through the call)
      if isinstance(cur, ast.Call) and self._is_call_skipping_literal(cur, child, cur_field):
        return True

      # raise-argument literal
      if isinstance(cur, ast.Raise):
        return True

      # assert-message literal (assert cond, "message")
      if isinstance(cur, ast.Assert) and cur_field == 'msg':
        return True

      # subscript of `Literal[...]` / `Annotated[...]`
      if isinstance(cur, ast.Subscript) and self._is_literal_annotated(cur):
        return True

      # assignment right-hand side with an ALL_CAPS name target, or a dunder target
      if isinstance(cur, (ast.Assign, ast.AnnAssign)) and cur_field == 'value':
        if self._is_constant_def_assign(cur):
          return True

      # enum class body
      if isinstance(cur, ast.ClassDef) and self._is_enum_class(cur):
        return True

      # decorator list membership: ancestor is a decorator when its parent_field == 'decorator_list'
      if getattr(cur, 'parent_field', None) == 'decorator_list':
        return True

      # step one level up, keeping the field name that linked the two nodes
      child = cur
      cur_field = getattr(cur, 'parent_field', None)
      cur = getattr(cur, 'parent', None)

    # reached the module root with no exempting ancestor
    return False


  def _is_call_skipping_literal(self, call: ast.Call, child: ast.AST, child_field: str | None) -> bool:
    """
    Return True if `call`'s target identity exempts the literal passed in `child`.

    Args:
      call: the enclosing Call node.
      child: the direct child node that led up to `call`.
      child_field: the field name on `call` via which `child` is attached.

    Returns:
      True if the call is one of the exempted forms (logger and warnings methods, `re` module calls,
      field-constructor defaults, path constructors, `open` modes, etc.).
    """

    # Domain(pytool.code-discipline):
    # # Call-site exemption vocabulary
    # A literal passed into a call is exempt from flagging when the call's own target
    # identity says the literal is not a domain value: a logging or warning method (any
    # argument is a message, not data), a small set of message-style builtins, `re`
    # module functions where the exempt string is a pattern or replacement, a dataclass or
    # pydantic field constructor's `default` / `default_factory` keyword, a filesystem-path
    # constructor's first positional argument, an `open`-family call's mode positional or
    # its `mode` / `encoding` keyword, the string token naming an infinity or not-a-number
    # value passed to `float(...)`, and an environment-variable read's variable-name
    # positional together with its shell-conventional boolean default. A callee may also opt
    # itself into this exemption for its own callers: a body-level
    # `pcf-external-callers-may-inline-literals` waiver -- a standalone comment carrying a
    # non-empty reason after a double-dash, placed directly inside a function or method body
    # (exempting calls to that function by name) or directly inside a class body
    # (exempting calls through that class's own methods) -- lets every caller of that callee
    # inline literals as its arguments without a per-call-site waiver of their own. Any call
    # made through an attribute chain that passes through a `logger` attribute is exempt
    # unconditionally, with no waiver from any class, and whether or not a method name
    # follows the `logger` hop.

    tail = _resolve_func_tail(call.func)

    # guard: unresolvable call target
    if tail is None:
      return False

    # external-callers-may-inline-literals: the callee opted in via a body-level waiver.
    # Any literal in the call's argument tree (direct or nested inside expressions) is
    # exempted; literals in the `func` chain (receiver) are not.
    if tail in self._load_waivered_tails():
      # literal reached this Call via an argument position, not via the receiver chain
      if child_field in ('args', 'keywords'):
        return True

    # logger/warnings methods: any literal inside the call is a message/format
    if tail in _LOGGER_METHOD_NAMES:
      return True

    # formatter class/instance method call: any class that opts in via a class-scope
    # `pcf-external-callers-may-inline-literals` waiver, or any `.logger.<method>` chain
    if self._has_formatter_receiver(call.func):
      return True

    # message-style builtins
    if tail in _MESSAGE_CALL_NAMES:
      return True

    # regex calls: pattern/replacement strings are not magic
    if tail in _REGEX_FUNC_NAMES and isinstance(call.func, ast.Attribute):
      # only the stdlib `re` module qualifies -- a same-named method elsewhere does not
      root = call.func.value
      if isinstance(root, ast.Name) and root.id == 're':
        return True

    # dataclasses.field/pydantic.Field: default/default_factory kwargs are data
    if tail in _FIELD_CALL_NAMES:
      kw_node: ast.keyword | None = None
      if isinstance(child, ast.keyword):
        kw_node = child
      elif isinstance(child, ast.Constant):
        const_parent = getattr(child, 'parent', None)
        if isinstance(const_parent, ast.keyword):
          kw_node = const_parent
      if kw_node is not None and kw_node.arg in ('default', 'default_factory'):
        return True

    # path constructors: first positional string is a filesystem path
    if tail in _PATH_CTOR_NAMES:
      if call.args and call.args[0] is child:
        return True

    # open(...) / Path(...).open(...): mode (2nd positional) and encoding kwarg are standard
    if tail in _OPEN_CALL_NAMES:
      # 2nd positional is the mode string
      if len(call.args) >= 2 and call.args[1] is child:
        return True

      # keyword arg `mode` or `encoding`
      if isinstance(child, ast.keyword) and child.arg in _OPEN_EXEMPT_KWARGS:
        return True
      if isinstance(child, ast.Constant):
        kw_parent = getattr(child, 'parent', None)
        if isinstance(kw_parent, ast.keyword) and kw_parent.arg in _OPEN_EXEMPT_KWARGS:
          return True

    # float('inf') / float('nan') idiom: the string names a language-level token, not magic
    if tail == 'float' and isinstance(child, ast.Constant) and child_field == 'args':
      if len(call.args) == 1 and call.args[0] is child and child.value in _FLOAT_TOKEN_STRINGS:
        return True

    # os.getenv(VAR, '0') default / os.environ.get(VAR, '0') default:
    # '0'/'1'/'true'/'false'/... are shell-conventional booleans, not domain values.
    if _is_env_read_call(call) and isinstance(child, ast.Constant) and child_field == 'args':
      # first positional is the env-var name (external identifier, not domain)
      if call.args and call.args[0] is child and isinstance(child.value, str):
        return True

      # second positional is the env-bool default
      if isinstance(child.value, str) and child.value in _ENV_BOOL_STRINGS:
        return True

    # the call target matched none of the exempt forms
    return False


  @staticmethod
  def _is_literal_annotated(subscript: ast.Subscript) -> bool:
    """
    Return True if `subscript` is `Literal[...]` or `Annotated[...]`.

    Args:
      subscript: the Subscript AST node.

    Returns:
      True if the outer name is `Literal` or `Annotated`.
    """
    value = subscript.value
    if isinstance(value, ast.Name):
      return value.id in ('Literal', 'Annotated')
    if isinstance(value, ast.Attribute):
      return value.attr in ('Literal', 'Annotated')
    return False


  @staticmethod
  def _is_constant_def_assign(assign: ast.Assign | ast.AnnAssign) -> bool:
    """
    Return True if `assign` is a constant-definition: ALL_CAPS/dunder target, or at class-body scope.

    Class-body assignments (even with non-ALL_CAPS targets) are treated as the class's
    complex constants (e.g., `_protected_fields = { ... }`, `_registry = { ... }`).

    Args:
      assign: the Assign or AnnAssign AST node.

    Returns:
      True if the assignment defines a constant rather than uses a literal inline.
    """
    # class-body-level assignment: the RHS IS the class's constant value
    parent = getattr(assign, 'parent', None)
    parent_field = getattr(assign, 'parent_field', None)
    if isinstance(parent, ast.ClassDef) and parent_field == 'body':
      return True

    # outside a class body the target's own name is what marks the assignment constant
    targets: list[ast.expr] = list(assign.targets) if isinstance(assign, ast.Assign) else [ assign.target ]
    for tgt in targets:
      if isinstance(tgt, ast.Name):
        ident = tgt.id

        # dunder name (e.g., __slots__, __all__, __version__)
        if ident.startswith('__') and ident.endswith('__'):
          return True

        # ALL_CAPS constant, allowing a leading underscore (e.g., _CORE_CLASS_PREFIX)
        letters = ident.lstrip('_')
        if letters and letters == letters.upper() and any(char.isalpha() for char in letters):
          return True
    return False


  @staticmethod
  def _is_enum_class(class_def: ast.ClassDef) -> bool:
    """
    Return True if `class_def` inherits from one of the known enum base classes.

    Args:
      class_def: the ClassDef AST node.

    Returns:
      True if any base's name is in `_ENUM_BASE_NAMES`.
    """
    for base in class_def.bases:
      tail = _resolve_func_tail(base)
      if tail is not None and tail in _ENUM_BASE_NAMES:
        return True
    return False


  @staticmethod
  def _format_message(value: str | int | float) -> str:
    """
    Build the issue message for a flagged literal.

    Args:
      value: the magic literal value.

    Returns:
      The formatted issue message string.
    """
    display: str | int | float = value
    if isinstance(value, str) and len(value) > _MAX_LITERAL_DISPLAY_LEN:
      display = value[:_MAX_LITERAL_DISPLAY_LEN] + '...'
    return (
      f"magic literal {display!r}"
      " -- move it to an Enum or a class-level constants container"
      " (add '# waiver: <reason>' to exempt)"
    )


  def analyze(self) -> list[Finding]:
    """
    Return the list of issues found, sorted by line number.

    Returns:
      List of `Finding` tuples for each issue found, each carrying its line, check and message.
    """
    return sorted(self.issues, key = lambda issue: issue.line)


def analyze_file(path: str, config: dict | None = None) -> list[Finding]:
  """
  Analyze a Python file for code format issues.

  Guarantees:
    - Never modifies the file at `path`; only reads it.
    - Raises `SyntaxError` for a file with invalid Python syntax instead of
      silently returning an empty or partial findings list.
    - Returns findings sorted in ascending line-number order.
    - Excludes a finding only when the check that raised it is one whose
      underlying rule the project's marker canon lets a covering
      `# waiver: <reason>` comment exempt; a finding from a check outside
      that canon (line length, indentation, block-comment structure,
      marker-clause wording, docstring formatting)
      is never excluded.

  Args:
    path: path to the Python file to analyze.
    config: configuration dictionary with settings.

  Returns:
    List of `Finding` tuples for each issue found, each carrying its line, check and message.

  Raises:
    SyntaxError: If the file contains invalid Python syntax.
    OSError: If the file at `path` cannot be opened or read.
  """

  # Contract:
  # This function NEVER writes to or otherwise modifies the file at `path`;
  # it only reads it.

  # Contract:
  # A file with invalid Python syntax raises `SyntaxError` to the caller;
  # the error is NEVER swallowed into an empty or partial findings list.

  # guard: no project config given, fall back to every check at its default
  if config is None:
    config = DEFAULT_CONFIG.copy()

  # one read serves every analyzer; each gets the same text
  with open(path, 'r', encoding = 'utf-8') as handle:
    source = handle.read()

  # the analyzers need both views: line text for comment scans, AST for structure
  source_lines = split_source_lines(source)
  tree = ast.parse(source, filename = path)

  # findings from every enabled analyzer accumulate into one list
  all_issues: list[Finding] = []

  # a package init is allowed wildcard imports that a module is not
  is_init_file = os.path.basename(path) == '__init__.py'

  # the directory holding pyproject.toml, when one was found; the import and magic-literal checks anchor on it
  project_root_raw = config.get('_project_root')
  project_root = project_root_raw if isinstance(project_root_raw, str) else None

  # the export layouts allowed a package init: a list, or one layout as a string; an entry that is no string
  # names no layout and is reported as such
  export_style_raw = config.get('init_export_style', '')
  export_styles: tuple[str, ...] | None
  if export_style_raw == '':
    export_styles = None
  elif isinstance(export_style_raw, list):
    export_styles = tuple(style if isinstance(style, str) else repr(style) for style in export_style_raw)
  else:
    export_styles = ( export_style_raw if isinstance(export_style_raw, str) else repr(export_style_raw), )

  # each analyzer is opt-out through its own config key
  if config.get('check_imports', True):
    import_analyzer = ImportFormatAnalyzer(
      source_lines, is_init_file = is_init_file, file_path = path,
      project_package = resolve_project_package(config), project_root = project_root or '',
      init_export_styles = export_styles,
    )
    import_analyzer.visit(tree)
    all_issues.extend(import_analyzer.analyze())

  # docstring rules carry their own line-length opt-in on top of the global one
  if config.get('check_docstrings', True):
    mll_raw = config.get('max_line_length', 117)
    max_line_length = mll_raw if isinstance(mll_raw, int) else 117

    # read the list-valued docstring-analyzer settings normalised to lists of strings (banned phrases,
    # extra sections, the `doc-hidden-name` markers, labels and allowlist); the line-length and content switches
    # are read at the call below, and docstring line length is only checked when check_line_length is on
    banned_phrases_raw = config.get('banned_docstring_phrases', []) or []
    banned_phrases = (
      [ phrase for phrase in banned_phrases_raw if isinstance(phrase, str) ]
      if isinstance(banned_phrases_raw, list) else []
    )
    extra_sections_raw = config.get('extra_docstring_sections', []) or []
    extra_sections = (
      [ entry for entry in extra_sections_raw if isinstance(entry, dict) ]
      if isinstance(extra_sections_raw, list) else []
    )
    d2_markers_raw = config.get('d2_exempt_marker_attrs', []) or []
    d2_markers = (
      [ attr for attr in d2_markers_raw if isinstance(attr, str) ]
      if isinstance(d2_markers_raw, list) else []
    )
    d2_names_raw = config.get('d2_exempt_attr_names', []) or []
    d2_names = (
      [ name for name in d2_names_raw if isinstance(name, str) ]
      if isinstance(d2_names_raw, list) else []
    )
    private_allowlist_raw = config.get('private_name_allowlist', []) or []
    private_allowlist = (
      [ name for name in private_allowlist_raw if isinstance(name, str) ]
      if isinstance(private_allowlist_raw, list) else []
    )
    docstring_analyzer = DocstringAnalyzer(
      source_lines,
      max_line_length = max_line_length,
      check_line_length = bool(config.get('check_line_length', True)),
      check_docstring_content = bool(config.get('check_docstring_content', True)),
      banned_docstring_phrases = banned_phrases,
      extra_docstring_sections = extra_sections,
      d2_exempt_marker_attrs = d2_markers,
      d2_exempt_attr_names = d2_names,
      private_name_allowlist = private_allowlist
    )
    docstring_analyzer.visit(tree)
    all_issues.extend(docstring_analyzer.analyze())

  # magic-literal rules read the allowlists; a test file reaches here with the check already off
  # through the shipped `[tool.pcf.overrides]` entry
  if bool(config.get('check_magic_literal', True)):
    allowed_numbers_raw = config.get('allowed_magic_numbers', []) or []
    allowed_numbers = (
      [ num for num in allowed_numbers_raw if isinstance(num, (int, float)) and not isinstance(num, bool) ]
      if isinstance(allowed_numbers_raw, list) else []
    )
    allowed_strings_raw = config.get('allowed_magic_strings', []) or []
    allowed_strings = (
      [ text for text in allowed_strings_raw if isinstance(text, str) ]
      if isinstance(allowed_strings_raw, list) else []
    )
    magic_analyzer = MagicLiteralAnalyzer(
      source_lines,
      project_root = project_root,
      allowed_numbers = allowed_numbers,
      allowed_strings = allowed_strings,
    )
    magic_analyzer.visit(tree)
    all_issues.extend(magic_analyzer.analyze())

  # code-format rules read the language allowlist, which the other analyzers ignore
  if bool(config.get('check_code_format', True)):
    mll_raw = config.get('max_line_length', 117)
    max_line_length = mll_raw if isinstance(mll_raw, int) else 117

    # a malformed list leaves the default in place rather than disabling the check
    languages_raw = config.get('allowed_languages', ['english']) or []
    allowed_languages = (
      [ lang for lang in languages_raw if isinstance(lang, str) ]
      if isinstance(languages_raw, list) else ['english']
    )

    # a value that is not a list turns the spec-link check off; a list keeps only its string entries
    spec_links_raw = config.get('spec_link_paths', []) or []
    spec_link_paths = (
      [ entry for entry in spec_links_raw if isinstance(entry, str) ]
      if isinstance(spec_links_raw, list) else []
    )

    # code line length is checked only when both check_code_format and check_line_length are enabled
    code_analyzer = CodeFormatAnalyzer(
      source_lines,
      max_line_length = max_line_length,
      is_init_file = is_init_file,
      check_line_length = bool(config.get('check_line_length', True)),
      check_indentation = True,
      check_assert = bool(config.get('check_assert', True)),
      check_block_comments = bool(config.get('check_block_comments', True)),
      check_language = bool(config.get('check_language', True)),
      allowed_languages = allowed_languages,
      spec_link_paths = spec_link_paths,
      tree = tree,
    )
    all_issues.extend(code_analyzer.analyze())

  # Contract:
  # The returned findings MUST be sorted in ascending line-number order.

  # Contract:
  # A finding is excluded from the returned list only when the check that
  # raised it is one whose underlying rule the project's marker canon lets a
  # covering `# waiver: <reason>` comment exempt. A finding from a check
  # outside that canon -- line length, indentation, block-comment structure,
  # marker-clause wording, or docstring formatting --
  # is NEVER excluded, regardless of any waiver comment covering its line.

  # merge the per-analyzer findings into a single source-ordered report
  return sorted(all_issues, key = lambda issue: issue.line)


def render_finding(path: str, finding: Finding) -> str:
  """
  Render one finding as one output line.

  Guarantees:
    - The line opens with `<path>:<line>:` and carries the `: note:` marker, so editors, the check runner and
      the edit hook can locate and select it without reading the message.
    - The name of the check that raised the finding is printed in brackets, directly after the marker.

  Args:
    path: path the line reports the finding under.
    finding: finding to render.

  Returns:
    The line `<path>:<line>: note: [<check>] <message>`.
  """

  # Contract:
  # A rendered finding opens with the location `<path>:<line>:`, then the literal `: note:` marker,
  # then the raising check's name in brackets. The edit hook selects violation lines by the marker
  # and editors and the check runner parse the location, so none of the three may move or change.

  # the line editors and the check runner parse
  return FINDING_LINE.format(path = path, line = finding.line, check = finding.check, message = finding.message)


def _pick_noun(count: int, nouns: tuple[str, str]) -> str:
  """
  Pick the form of a noun that agrees with a count.

  Args:
    count: number the noun follows.
    nouns: singular form followed by plural form.

  Returns:
    The singular form after exactly one, the plural form for any other count, zero included.
  """

  # the singular stands only after exactly one
  return nouns[0] if count == 1 else nouns[1]


def format_summary(issue_count: int, dirty_count: int, checked_count: int) -> str:
  """
  Format the line that closes a run.

  Every noun in the line agrees with the number before it.

  Args:
    issue_count: number of findings in the run.
    dirty_count: number of files holding at least one finding.
    checked_count: number of source files checked.

  Returns:
    `Success: no issues found in N source file(s)` when there is no finding, otherwise
    `Found M issue(s) in K of N source file(s)`.
  """

  # the files noun agrees with the count of files checked
  files = _pick_noun(checked_count, FILE_NOUNS)

  # guard: a clean run has no issue count to report
  if not issue_count:
    return CLEAN_SUMMARY.format(checked = checked_count, files = files)

  # a run with findings names how many, in how many files, out of how many checked
  return FINDINGS_SUMMARY.format(
    count = issue_count, issues = _pick_noun(issue_count, ISSUE_NOUNS),
    dirty = dirty_count, checked = checked_count, files = files,
  )


def walk_dir(root: str, 
             exclude_substrings: list[str], 
             config: dict | None = None) -> tuple[SuggestionsMap, int]:
  """
  Analyze the Python files under a path for code format issues.

  Inside a git checkout what git ignores within the path is left out, unless git ignores the whole path.

  Guarantees:
    - A file that fails to parse is skipped and reported to stderr; the walk
      continues over the remaining tree instead of aborting the scan.
    - A path containing a hardcoded or caller-supplied exclude substring is
      never analyzed.

  Args:
    root: directory path to scan.
    exclude_substrings: list of substrings to exclude from file paths.
    config: configuration dictionary with settings.

  Returns:
    Tuple containing issues map and files processed count.
  """

  # Contract:
  # A file that fails to parse is skipped and reported to stderr; the walk
  # NEVER aborts the scan and continues over the remaining tree.

  # Contract:
  # A path containing a hardcoded or caller-supplied exclude substring is
  # NEVER analyzed.

  # findings are grouped per file so the report can print them file by file
  all_issues: SuggestionsMap = defaultdict(list)
  files_processed = 0

  # the venv and bytecode dirs are never scanned whatever the caller excludes
  all_excludes = HARDCODED_EXCLUDES + exclude_substrings

  # per-path overrides are keyed off the project root, not the directory scanned
  project_root = config.get('_project_root', root) if config else root

  # every Python file the tree holds, without what git ignores inside it (a tree git ignores whole is read in full)
  for path in py_sources.query_python_files(root):
    # excluded paths are left out of the scan
    if any(sub in path for sub in all_excludes):
      continue
    try:
      file_config = resolve_config_for_file(config, path, project_root) if config else config
      issues = analyze_file(path, file_config)
      files_processed += 1
      if issues:
        all_issues[path].extend(issues)
    except SyntaxError as error:
      print(f'[!] Syntax error in {path}: {error}', file = sys.stderr)

  # the count travels with the findings so the caller can print a summary
  return all_issues, files_processed


def main() -> None:
  """
  The main entry point for the Python code format checker CLI tool.

  Report the code format findings of a file or a directory tree, one line per finding as
  `<path>:<line>: note: [<check>] <message>`, and close the run with a summary line.

  Guarantees:
    - Exits with status 1 only when the explicitly-targeted single file fails
      to parse; the presence or count of findings never changes the exit status.
  """

  # Contract:
  # The process exits with status 1 only when the explicitly-targeted single
  # file fails to parse; the presence or count of findings NEVER changes the
  # exit status.

  # setup CLI parser
  parser = argparse.ArgumentParser(description = "Check Python code format in files")
  parser.add_argument('path', nargs = '?', default = '.',
                      help = 'root directory to scan')
  parser.add_argument('--exclude', action = 'append', metavar = 'SUBSTRING',
                      help = 'exclude files or directories containing this substring')
  parser.add_argument('--honor-excludes', action = 'store_true',
                      help = 'skip an explicitly-passed file that matches a [tool.pcf] exclude '
                             '(the edit hook passes this; a plain CLI call checks what it names)')
  parser.add_argument('--no-imports', action = 'store_true',
                      help = 'disable import format checks')
  parser.add_argument('--no-docstrings', action = 'store_true',
                      help = 'disable docstring format checks')
  parser.add_argument('--no-line-length', action = 'store_true',
                      help = 'disable line length checks')
  parser.add_argument('--no-code-format', action = 'store_true',
                      help = 'disable code format checks (indentation, etc.)')
  parser.add_argument('--no-assert', action = 'store_true',
                      help = 'disable assert statement checks')
  parser.add_argument('--max-line-length', type = int, default = None,
                      help = 'maximum line length (default: 117)')
  args = parser.parse_args()

  # every relative path below is resolved against this absolute root
  base_path = os.path.abspath(args.path)

  # the config is looked up from the scanned path so a nested run finds the project's settings
  config = load_config(base_path)

  # get excludes from config, CLI args can extend the list
  config_excludes = list(config.get('exclude', []))

  # an entry that starts with a slash covers that path of the project only, not every path containing its text
  if '_project_root' in config:
    config_excludes = py_sources.anchor_excludes(config_excludes, config['_project_root'], base_path)

  # raw (untrimmed) config excludes -- the single-file check below uses them only under
  # `--honor-excludes`, the hook's mode: an edit under a project exclude path stays a no-op
  # there, while a plain CLI call checks whatever file it names (same as directory mode).
  raw_config_excludes = list(config_excludes)

  # when a specific path is targeted, drop config exclusions that match the target
  # so that explicitly requested directories (e.g. tests/) are not silently skipped
  target_rel = os.path.relpath(base_path, start = os.getcwd())
  if target_rel != '.':
    target_parts = target_rel.rstrip('/').split('/')
    config_excludes = [ exclude for exclude in config_excludes
                        if exclude not in target_parts
                        and not (exclude.startswith('/') and f'{base_path}/'.startswith(exclude)) ]

  # CLI excludes extend the config list rather than replacing it
  if args.exclude:
    config_excludes.extend(args.exclude)

  # override config with CLI arguments
  if args.no_imports:
    config['check_imports'] = False
  if args.no_docstrings:
    config['check_docstrings'] = False
  if args.no_line_length:
    config['check_line_length'] = False
  if args.no_code_format:
    config['check_code_format'] = False
  if args.no_assert:
    config['check_assert'] = False
  if args.max_line_length is not None:
    config['max_line_length'] = args.max_line_length

  # single-file or directory mode
  if os.path.isfile(base_path):
    # single-file mode
    # an explicitly named file is checked, same model as an explicitly named directory:
    # config excludes lying on the file's own path are dropped (trimmed above), hardcoded
    # and CLI excludes still apply. Under `--honor-excludes` (the edit hook's mode) the
    # untrimmed config excludes apply too, so an edit under .venv / ~archive / a project
    # exclude path stays a clean no-op rather than a forced scan.
    single_file_excludes = list(raw_config_excludes if args.honor_excludes else config_excludes)
    if args.exclude:
      single_file_excludes.extend(args.exclude)
    all_excludes = HARDCODED_EXCLUDES + single_file_excludes

    # an explicitly passed file on the exclude list is reported as skipped without analysis
    if any(sub in base_path for sub in all_excludes):
      print('Skipped: 1 excluded source file')
      return
    project_root = config.get('_project_root', os.getcwd())
    file_config = resolve_config_for_file(config, base_path, project_root)
    try:
      issues = analyze_file(base_path, file_config)
    except SyntaxError as error:
      print(f'[!] Syntax error in {base_path}: {error}', file = sys.stderr)
      sys.exit(1)
    relpath = os.path.relpath(base_path, start = os.getcwd())
    for finding in issues:
      print(render_finding(relpath, finding))
    print(format_summary(len(issues), 1 if issues else 0, 1))
  else:
    # directory mode
    results, files_processed = walk_dir(base_path, config_excludes, config)

    # the file:line prefix is what editors and the check runner parse
    for filepath, issues in results.items():
      relpath = os.path.relpath(filepath, start = os.getcwd())
      for finding in issues:
        print(render_finding(relpath, finding))

    # the summary line is the runner's success signal
    print(format_summary(sum(len(issues) for issues in results.values()), len(results), files_processed))


# entry point when executed as a script rather than imported as a module
if __name__ == '__main__':
  main()
