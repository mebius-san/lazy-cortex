"""
Logic behind the `lazycortex-specs version-files write` verb, and the reading of a product's version settings.

A product names the files that state its version. The release's build writes one version into all of them, and
closing the release checks that they still read it.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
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
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import ReleaseConfigKey, VersionSchemeKind  # noqa: E402


_ENCODING = "utf-8"

# The product setting an earlier version of the plugin named one version file with
RETIRED_KEY = "manifest"
_SETUP_COMMAND = "/lazy-core.setup"

# A bare three-number version and nothing else
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+\Z")

# The structured formats, by file suffix; every other file is read as text
_JSON_SUFFIX = ".json"
_TOML_SUFFIX = ".toml"
_VERSION_FIELD = "version"
# The TOML tables a version is looked up in, the first that carries one wins
_TOML_TABLES = ( ( "project", ), ( "tool", "poetry" ) )
_TOML_HEADER_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_TOML_VERSION_RE = re.compile(r"""^(\s*version\s*=\s*(?:"(?=[^"]*")|'(?=[^']*')))[^"']*(["'].*)$""")
# One JSON string literal, quotes and escapes included
_JSON_STRING_RE = re.compile(r'"(?:[^"\\]|\\.)*"')

# A quote as a text file carries it, escaped inside another string or bare
_QUOTE = r"""(?:\\?["'])?"""
# A version given to a name in a text file: the name, an optional type annotation, `=` or `:`, the bare number
_TEXT_VERSION_RE = re.compile(
    rf"(?<![\w.-])(?P<name>[A-Za-z_][\w-]*){_QUOTE}[ \t]*(?::[ \t]*[A-Za-z_][\w.\[\]]*[ \t]*=|[=:])[ \t]*{_QUOTE}"
    r"(?P<version>\d+\.\d+\.\d+)(?![\w+-]|\.\w)"
)
# The names that mean the file's own version, compared in lower case
_EXACT_NAMES = ( "version", "__version__" )
_NAME_SUFFIX = "version"
# The groups of a match: the name, and the version given to it
_NAME_GROUP = "name"
_VERSION_GROUP = "version"

# Result keys; the first two also name a file's state to the callers
PATH = "path"
VERSION = "version"
_WRITTEN = "written"
_ERROR = "error"


def read_paths(record: dict) -> list[str]:
  """
  Read the version files a product's settings name.

  Args:
    record: The product's settings record.

  Returns:
    The repo-relative paths in settings order, without repeats; empty when the product names none.

  Raises:
    ValueError: If the release section still carries `release.manifest`, or `release.version_files` is neither a
      path nor a list of paths.
  """
  # the release section of the product record
  section = record.get(ReleaseConfigKey.SECTION)

  # guard: a product without a release section names no file
  if not isinstance(section, dict):
    return []

  # guard: the retired key would leave its file unwritten in silence, so it stops the verb
  if RETIRED_KEY in section:
    raise ValueError(f"release.{RETIRED_KEY} was renamed to release.{ReleaseConfigKey.VERSION_FILES}: "
                     f"run {_SETUP_COMMAND}")

  # one path may stand alone; every entry must be a path
  value = section.get(ReleaseConfigKey.VERSION_FILES)

  # guard: an absent or empty setting names no file
  if value is None or value == "":
    return []
  paths = [ value ] if isinstance(value, str) else value

  # guard: anything but a list of paths is refused, never read as no files
  if not isinstance(paths, list) or not all(isinstance(path, str) and path for path in paths):
    raise ValueError(f"release.{ReleaseConfigKey.VERSION_FILES} is not a list of paths")
  return list(dict.fromkeys(paths))


def read_scheme(record: dict) -> VersionSchemeKind:
  """
  Read how a product's settings say its version is chosen.

  Args:
    record: The product's settings record.

  Returns:
    The product's version scheme, `numbers` when the settings name none.

  Raises:
    ValueError: If `release.version_scheme` holds an unknown value.
  """

  # Domain(spec.lifecycle):
  # # A product may keep choosing its version by content
  # Versions are composed of the release and build numbers unless the product opts out. A product that opts out has
  # its version judged by what the release contains, and every build of a release then carries one version. It is the
  # way out for a product whose version already stands above what its release numbers would give, because a version
  # never goes down.

  # the scheme the product names, if any
  section = record.get(ReleaseConfigKey.SECTION)
  value = section.get(ReleaseConfigKey.VERSION_SCHEME) if isinstance(section, dict) else None

  # guard: a product that says nothing is numbered by release and build
  if value is None:
    return VersionSchemeKind.NUMBERS

  # an unknown value is refused, never read as the default
  try:
    return VersionSchemeKind(value)
  except ValueError as error:
    known = ", ".join(scheme.value for scheme in VersionSchemeKind)
    raise ValueError(f"release.{ReleaseConfigKey.VERSION_SCHEME} reads {value!r}, not one of: {known}") from error


def _locate_json_version(text: str) -> tuple[int, int] | None:
  """
  Locate the top-level `version` string value in a JSON manifest's text.

  Args:
    text: The manifest's text, a JSON object.

  Returns:
    The start and end offsets of the value's string literal, quotes included; None when the top level carries no
    `version` key, carries it more than once, or its value is not a string.
  """
  spans: list[tuple[int, int] | None] = []
  stack: list[str] = []
  expect_key = False
  index = 0
  while index < len(text):
    char = text[index]

    # a string is a key or a value; only a top-level key named `version` is followed to its value
    if char == '"':
      # guard: a quote that opens no string literal leaves the text unreadable, so nothing is located
      if (string_match := _JSON_STRING_RE.match(text, index)) is None:
        return None
      end = string_match.end()
      value = json.loads(text[index:end])
      if expect_key and len(stack) == 1 and value == _VERSION_FIELD:
        start = text.index(":", end) + 1
        while text[start].isspace():
          start += 1
        literal = _JSON_STRING_RE.match(text, start)
        spans.append(( start, literal.end() ) if literal is not None else None)
      expect_key = False
      index = end
      continue

    # the brackets track the depth; an object opens on its first key, and a comma inside one opens the next
    if char in "{[":
      stack.append(char)
      expect_key = char == "{"
    elif char in "}]":
      stack.pop()
      expect_key = False
    elif char == ",":
      expect_key = bool(stack) and stack[-1] == "{"
    index += 1

  # guard: the value is located only when exactly one top-level key names it and its value is a string
  if len(spans) != 1:
    return None
  return spans[0]


def _read_text(path: Path) -> str:
  """
  Read a UTF-8 file with its line endings unchanged.

  Args:
    path: The file to read.

  Returns:
    The file's text.

  Raises:
    OSError: If the file cannot be read.
    ValueError: If the file is not UTF-8 text.
  """
  # the line endings are read as they are, so a rewritten file differs in its version alone
  with path.open(encoding = _ENCODING, newline = "") as stream:
    try:
      return stream.read()
    except UnicodeDecodeError as error:
      raise ValueError(f"not UTF-8 text: {path}: {error}") from error


def _require_json_version(path: Path, text: str) -> tuple[int, int]:
  """
  Locate the one version a JSON manifest states.

  Args:
    path: The file the text came from, named in the refusal.
    text: The file's text.

  Returns:
    The start and end offsets of the version's string literal, quotes included.

  Raises:
    ValueError: If the text is not valid JSON, or its top level does not carry exactly one string `version`.
  """
  # invalid JSON is refused first, so the search runs over a whole document
  try:
    fields = json.loads(text)
  except json.JSONDecodeError as error:
    raise ValueError(f"manifest is not valid JSON: {path}: {error}") from error
  span = _locate_json_version(text) if isinstance(fields, dict) else None

  # guard: a missing, repeated or non-string top-level version tells nothing for certain
  if span is None:
    raise ValueError(f"no single top-level string version field in {path}")
  return span


def _parse_toml_version(path: Path, text: str) -> str:
  """
  Read the version a TOML manifest states.

  Args:
    path: The file the text came from, named in the refusal.
    text: The file's text.

  Returns:
    The version of the first known table that carries one.

  Raises:
    ValueError: If the text is not valid TOML, or no known table carries a version.
  """
  # invalid TOML is refused by the file's name
  try:
    data = tomllib.loads(text)
  except tomllib.TOMLDecodeError as error:
    raise ValueError(f"manifest is not valid TOML: {path}: {error}") from error

  # the first known table that has a version states it
  for table in _TOML_TABLES:
    node: object = data
    for key in table:
      node = node.get(key, {}) if isinstance(node, dict) else {}
    value = node.get(_VERSION_FIELD) if isinstance(node, dict) else None
    if isinstance(value, str) and value:
      return value
  raise ValueError(f"no version field in {path}")


def _locate_text_version(path: Path, text: str) -> tuple[int, int]:
  """
  Locate the version a source file or a script gives to a name.

  Args:
    path: The file the text came from, named in the refusal.
    text: The file's text.

  Returns:
    The start and end offsets of the bare version number.

  Raises:
    ValueError: If the text holds no such place, or more than one.
  """

  # Domain(spec.lifecycle):
  # # Where a file that is no manifest states its version
  # A source file or a script states the product's version as a bare three-number version given to a name. The name
  # that means the version outright is looked at first, and only a file without one is searched for longer names that
  # end the same way. Exactly one such place may exist. A file with none, or with several, is refused: writing into
  # a guessed place would change something that is not the product's version.

  # every number given to a name, the outright names apart from the longer ones
  named = [ ( match.group(_NAME_GROUP).lower(), match ) for match in _TEXT_VERSION_RE.finditer(text) ]
  exact = [ match for name, match in named if name in _EXACT_NAMES ]
  spots = [ match for name, match in named if name.endswith(_NAME_SUFFIX) ]
  found = exact or spots

  # guard: only a single place can be replaced without guessing
  if len(found) != 1:
    raise ValueError(f"{'no' if not found else 'more than one'} version found in {path}")
  return found[0].span(_VERSION_GROUP)


def read_version(path: Path) -> str:
  """
  Read the version a file states.

  Args:
    path: A JSON manifest, a TOML manifest, or any other text file that gives a bare version to a name.

  Returns:
    The version the file states.

  Raises:
    OSError: If the file cannot be read.
    ValueError: If the file is not UTF-8 text or not valid for its format, or no version can be located in it.
  """
  text = _read_text(path)

  # a JSON manifest carries the field once, at its top level
  if path.suffix == _JSON_SUFFIX:
    start, end = _require_json_version(path, text)
    return json.loads(text[start:end])

  # a TOML manifest carries it in a known table
  if path.suffix == _TOML_SUFFIX:
    return _parse_toml_version(path, text)

  # any other file states it once, given to a name
  start, end = _locate_text_version(path, text)
  return text[start:end]


def render_version(path: Path, version: str) -> str:
  """
  Build the text a file would hold with another version.

  Guarantees:
    - Every byte of the file but the version stays as it was.
    - A file whose version cannot be located in exactly one place is refused, never guessed at: a JSON file whose
      top-level `version` is missing, repeated or not a string, a TOML file without the field, a text file with no
      such place or several, a file that is not valid for its format.
    - A TOML file whose version cannot be replaced in place where it is read is refused too.

  Notes:
    - Writes nothing.

  Args:
    path: The version file.
    version: The version to put in place of the stated one.

  Returns:
    The file's whole new text.

  Raises:
    OSError: If the file cannot be read.
    ValueError: If the version cannot be located, a JSON or text file states it in more than one place, a JSON or
      TOML file is not valid for its format, a TOML version cannot be replaced in place where it is read, or the file
      is not UTF-8 text.
  """

  # Contract:
  # Every byte of the file but the version stays as it was. A file whose version cannot be located in exactly one
  # place (a JSON file whose top-level `version` is missing, repeated or not a string, a TOML file without the
  # field, a text file with no such place or several, a file that is not valid for its format) is refused with
  # `ValueError`, never guessed at. So is a TOML file whose version cannot be replaced in place where it is read.

  text = _read_text(path)

  # a JSON manifest keeps every byte but the one top-level version string; invalid JSON is refused first
  if path.suffix == _JSON_SUFFIX:
    start, end = _require_json_version(path, text)
    return text[:start] + json.dumps(version, ensure_ascii = False) + text[end:]

  # any other file states the version once, given to a name
  if path.suffix != _TOML_SUFFIX:
    start, end = _locate_text_version(path, text)
    return text[:start] + version + text[end:]

  # a TOML manifest keeps every byte but the one version line of the table the version lives in; an invalid one is
  # refused first
  _parse_toml_version(path, text)
  lines = text.split("\n")
  for table in _TOML_TABLES:
    header = ".".join(table)
    inside = False
    for index, line in enumerate(lines):
      if (match := _TOML_HEADER_RE.match(line)) is not None:
        inside = match.group(1).strip() == header
        continue
      if inside and (match := _TOML_VERSION_RE.match(line)) is not None:
        lines[index] = f"{match.group(1)}{version}{match.group(2)}"
        rendered = "\n".join(lines)

        # guard: a line that is not the version the file is read by would change something else
        if _parse_toml_version(path, rendered) != version:
          raise ValueError(f"the version of {path} cannot be replaced in place")
        return rendered
  raise ValueError(f"no version field in {path}")


def _resolve(root: Path, rel: str) -> Path:
  """
  Resolve a named version file inside its checkout.

  Args:
    root: The directory the path is relative to.
    rel: The path as named.

  Returns:
    The resolved path.

  Raises:
    ValueError: If the path leads outside `root`.
  """
  # the file the name leads to, links followed
  path = (root / rel).resolve()

  # guard: a version file belongs to the checkout it is named in
  if not path.is_relative_to(root.resolve()):
    raise ValueError(f"{rel}: outside the checkout")
  return path


def write_versions(root: Path, paths: list[str], version: str) -> None:
  """
  Write one version into every named version file.

  Guarantees:
    - Every named file is rendered before any is written: when one is missing, lies outside `root` or does not
      state its version in exactly one place, the refusal names that path and no file changes.
    - A write that fails part-way gives the files already written their bytes back and is re-raised.

  Notes:
    - Writes files and commits nothing.

  Args:
    root: The directory the paths are relative to.
    paths: The version files.
    version: The bare three-number version to write.

  Raises:
    ValueError: If `version` is not a bare SemVer version, or a named file is refused.
    OSError: If a write fails.
  """

  # Contract:
  # Every named file is rendered before any is written: when one is missing, lies outside `root` or does not state
  # its version in exactly one place, `ValueError` names that path and no file changes. A write that fails part-way
  # gives the files already written their bytes back and is re-raised.

  # Domain(spec.lifecycle):
  # # The build writes the version before its tests
  # The build of a release writes the version into every file that states it, on its own branch and before its tests
  # run, so the tests check the very version the users get. Every file carries the same number. Closing a release
  # writes no version: it only checks that the files still read the one that was tested.

  # guard: a version is three numbers and nothing else
  if not _SEMVER_RE.match(version):
    raise ValueError(f"not a bare SemVer version: {version!r}")

  # the new text of every file, with the named path in front of whatever refuses it
  rendered: dict[Path, str] = {}
  for rel in paths:
    try:
      path = _resolve(root, rel)
      rendered[path] = render_version(path, version)
    except (ValueError, OSError) as error:
      raise ValueError(f"version file {rel}: {error}") from error

  # the files are written only once all of them can be; a failing write takes the earlier ones back
  before = { path: path.read_bytes() for path in rendered }
  try:
    for path, text in rendered.items():
      spec_paths.write_text_atomic(path, text, newline = "\n")
  except OSError:
    for path, content in before.items():
      if path.read_bytes() != content:
        path.write_bytes(content)
    raise


def read_states(root: Path, paths: list[str]) -> list[dict]:
  """
  Read what every named version file states.

  Args:
    root: The directory the paths are relative to.
    paths: The version files.

  Returns:
    One dict per path, in the given order, with `path`, `version` and `error`; a file that cannot be read carries the
    reason in `error` and no version.
  """
  # each file's version, or why it cannot be read
  states: list[dict] = []
  for rel in paths:
    try:
      states.append({ PATH: rel, VERSION: read_version(_resolve(root, rel)), _ERROR: None })
    except (ValueError, OSError) as error:
      states.append({ PATH: rel, VERSION: None, _ERROR: str(error) })
  return states


def find_mismatch(root: Path, paths: list[str], version: str) -> str | None:
  """
  Find the first version file that does not read a given version.

  Args:
    root: The directory the paths are relative to.
    paths: The version files.
    version: The version every file should read.

  Returns:
    A reason naming the first such path and what it reads, or why it cannot be read; None when every file reads
    `version` or no path is given.
  """
  # the first file that cannot be read, or reads another version, names the reason
  for state in read_states(root, paths):
    if state[_ERROR] is not None:
      return f"version file {state[PATH]}: {state[_ERROR]}"
    if state[VERSION] != version:
      return f"version file {state[PATH]} reads {state[VERSION]}, the release is {version}"
  return None


def main(argv: list[str]) -> int:
  """
  Write one version into the named files from the command line and print the outcome as JSON.

  The paths are relative to the top of the checkout that holds `--cwd`.

  Notes:
    - Prints `{"version", "written"}` on success and `{"error"}` naming the reason on a refusal.
    - Commits nothing.

  Args:
    argv: Command-line arguments, excluding the program name: `write`, `--version V`, an optional `--cwd DIR`, then
      one or more paths.

  Returns:
    Exit code: 0 when the files were written, 1 on a refusal or a failed write.

  Raises:
    SystemExit: With code 2, when an argument is missing, unknown or malformed.
  """

  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs version-files")
  # waiver: argparse CLI signature -- the verb's one action
  parser.add_argument("action", choices = ( "write", ))
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--version", required = True)
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--cwd", default = None)
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("paths", nargs = "+")
  args = parser.parse_args(argv)

  # a refusal is printed as JSON naming the file, so the build can report it word for word
  try:
    write_versions(spec_locator.query_repo_root(args.cwd), args.paths, args.version)
  except (ValueError, OSError) as error:
    print(json.dumps({ _ERROR: str(error) }, ensure_ascii = False))
    return 1
  print(json.dumps({ VERSION: args.version, _WRITTEN: args.paths }, ensure_ascii = False))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
