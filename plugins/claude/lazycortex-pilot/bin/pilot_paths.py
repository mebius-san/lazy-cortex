"""
Where a project keeps its settings and its spec catalog, how a sibling plugin's command is found, and how a text file
is read and replaced whole.
"""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
from pathlib import Path, PurePosixPath

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


DEFAULT_VAULT_ROOT = "specs"
_SETTINGS_REL = Path(".claude") / "lazy.settings.json"
_SPEC_SECTION = "spec"
_VAULT_ROOT_KEY = "vault_root"
_PARENT_SEGMENT = ".."
# One-off operator message -- names the setting, the refused value, why, and the one way out
_VAULT_ROOT_REFUSAL = (
    "spec.vault_root {value!r} in .claude/lazy.settings.json {reason}; the spec catalog must live in a "
    "sub-directory of the repository: move the catalog into one (the default is `specs`) and set "
    "spec.vault_root to that directory"
)
# The refusal of a content-root lookup under settings that cannot be read as a JSON object; the error names the file.
_SETTINGS_REFUSAL = "the spec content root cannot be resolved: {error}"
_REASON_REPO_ROOT = "names the repository root"
_REASON_ABSOLUTE = "is an absolute path"
_REASON_PARENT = "climbs out through `..`"
# The directory a plugin keeps its published CLI in
_BIN_DIR = "bin"
# The directory holding this plugin's own tree, where a development checkout keeps its neighbours too
_SIBLING_BASE = Path(__file__).resolve().parents[2]
# The core plugin, whose CLI every caller of `resolve_core_cli` reaches.
_CORE_CLI_NAME = "lazycortex-core"
_TMP_SUFFIX = ".tmp"
_ENCODING = "utf-8"
_WRITE_MODE = "w"
# The mode a plain `open()` would give a new file before the umask is applied.
_NEW_FILE_MODE = 0o666
_LF = "\n"
_CRLF = "\r\n"
_CR = "\r"
_CRLF_BYTES = b"\r\n"
_LF_BYTES = b"\n"
_MD = ".md"


class VaultRootError(BaseException):
  """
  Refusal to resolve the spec content-root.

  Raised when `spec.vault_root` is not a sub-directory of the settings-root, and when the settings file cannot be
  read as a JSON object, so no content root can be named. For a bad `spec.vault_root` the message names the setting
  and tells the operator to move the catalog into a sub-directory and point the setting at it; for an unreadable
  settings file the message names the file.
  """

  # Decision: chose a `BaseException` subclass, not `Exception` -- a per-item `except Exception` in a routine
  # tick would otherwise record the refusal and carry on, while every verb resolving the content-root must stop


class SettingsError(ValueError):
  """
  Refusal of a settings file that cannot be read as a JSON object.

  The message names the file.
  """


class SettingsSyntaxError(SettingsError, json.JSONDecodeError):
  """
  Refusal of a settings file that is not valid JSON.

  The message names the file. Callers that catch `json.JSONDecodeError` catch it as well.
  """


def find_settings_root(start: Path) -> Path:
  """
  Find the nearest directory holding `.claude/lazy.settings.json`, never above the checkout root.

  Guarantees:
    - The search never leaves the checkout `start` sits in; a settings file above the checkout root is never found,
      and a linked worktree's own root counts as that checkout's root.
    - Outside git no search happens at all: the answer is `start` itself, resolved, even when an ancestor holds the
      settings file.

  Args:
    start: Directory to begin the upward search from.

  Returns:
    The first directory, `start` included, that holds the settings file within the checkout; the checkout root when
    none does; `start` itself, resolved, outside git.
  """

  # Contract:
  # The search NEVER leaves the checkout `start` sits in: a settings file above the checkout root is never found,
  # and a linked worktree's own root counts as that checkout's root.

  # Contract:
  # Outside git no search happens at all: the answer is `start` itself, resolved, even when an ancestor holds
  # the settings file.

  # the nearest settings root at or above the start within its checkout, else the checkout's root
  return pilot_locator.query_settings_root(start)


def read_settings(settings_path: Path) -> dict:
  """
  Read an existing settings file as one JSON object.

  Guarantees:
    - Every failure to read the file as one JSON object raises `SettingsError`, a `ValueError` whose message names
      the file: the file cannot be read, is not UTF-8 text, is not valid JSON, or is valid JSON that is not an
      object.
    - A JSON syntax error is raised as `SettingsSyntaxError`, which is also a `json.JSONDecodeError`, so a caller
      catching that class still catches it.
    - No other exception is raised and no default is ever returned in those cases.

  Args:
    settings_path: The `lazy.settings.json` file, which must exist.

  Returns:
    The parsed settings object.

  Raises:
    SettingsSyntaxError: If the file is not valid JSON; also a `json.JSONDecodeError`, and the message names the
      file.
    SettingsError: If the file cannot be read, is not UTF-8 text, or its JSON is not an object; a `ValueError`, and
      the message names the file.
  """

  # Contract:
  # Every failure to read the file as one JSON object raises `SettingsError`, a `ValueError` whose message
  # names the file: the file cannot be read, is not UTF-8 text, is not valid JSON, or is valid JSON that is
  # not an object.
  # A JSON syntax error is raised as `SettingsSyntaxError`, which is also a `json.JSONDecodeError`, so a
  # caller catching that class still catches it.
  # Nothing else is raised and no default is ever returned in those cases.

  # a file that cannot be read, or is not text at all, is named, so the failure says which file is broken
  try:
    text = settings_path.read_text(encoding = "utf-8")
  except UnicodeDecodeError as error:
    raise SettingsError(f"{settings_path}: settings file is not UTF-8 text: {error}") from error
  except OSError as error:
    raise SettingsError(f"{settings_path}: settings file cannot be read: {error}") from error

  # a syntax error stays a JSON decode error for the callers that catch one, and gains the file's name
  try:
    data = json.loads(text)
  except json.JSONDecodeError as error:
    raise SettingsSyntaxError(f"{settings_path}: {error.msg}", error.doc, error.pos) from error

  # guard: valid JSON that is not an object configures nothing and is refused by name
  if not isinstance(data, dict):
    raise SettingsError(f"{settings_path}: settings file is not a JSON object, got {type(data).__name__}")
  return data


def require_valid_settings(settings_root: Path) -> None:
  """
  Require the settings file under a settings root, when there is one, to read as a JSON object.

  A settings root without a `lazy.settings.json` is accepted as one with nothing configured.

  Args:
    settings_root: Dir holding `.claude/lazy.settings.json`.

  Raises:
    SettingsError: If the settings file exists and cannot be read, is not UTF-8 text, is not valid JSON
      (`SettingsSyntaxError`, also a `json.JSONDecodeError`), or is valid JSON that is not an object.
  """

  # an absent settings file is a valid "nothing configured"; one that exists must read as a JSON object
  path = settings_root / _SETTINGS_REL
  if path.is_file():
    read_settings(path)


def read_section(settings_root: Path, name: str) -> dict:
  """
  Read one top-level section of a project's settings file.

  Args:
    settings_root: Dir holding `.claude/lazy.settings.json`.
    name: The section's name.

  Returns:
    The section; empty when the file or the section is absent, or the section is not an object.

  Raises:
    SettingsError: If the settings file exists and does not read as a JSON object.
  """
  path = settings_root / _SETTINGS_REL
  section = read_settings(path).get(name) if path.is_file() else None
  return section if isinstance(section, dict) else {}


def _vault_root_value(settings_root: Path) -> str:
  """
  Read `spec.vault_root` from settings, defaulting to `specs`.

  Guarantees:
    - The returned root is always a sub-directory strictly below the settings-root; a value naming the settings-root
      itself, an absolute path, or one with a `..` segment is refused, never replaced by the default.
    - A settings file that exists but cannot be read as a JSON object (unreadable, not UTF-8 text, not valid JSON, or
      not an object) is refused the same way, with the file named, never replaced by the default.
    - Only an absent settings file or an unset, empty, or non-string value falls back to `specs`.

  Args:
    settings_root: Dir holding `.claude/lazy.settings.json`.

  Returns:
    The configured vault-root sub-directory, relative to the settings-root, or `specs` when the settings file is
    absent or the value is unset, empty, or not a string.

  Raises:
    VaultRootError: When the value names the settings-root itself (`.`), is an absolute path, or
      climbs out through `..`, or when the settings file exists but cannot be read as a JSON object; the message
      names the file.
  """

  # Contract:
  # The returned vault root is always a sub-directory strictly below the settings-root: a value naming
  # the settings-root itself, an absolute path, or one with a `..` segment is refused, never replaced by
  # the default. A settings file that exists but cannot be read as a JSON object (unreadable, not UTF-8 text,
  # not valid JSON, or not an object) is refused the same way, with the file named, never replaced by the
  # default. Only an absent settings file or an unset, empty, or non-string value falls back to `specs`.

  path = settings_root / _SETTINGS_REL

  # guard: no settings file — use the default root
  if not path.is_file():
    return DEFAULT_VAULT_ROOT

  # settings that exist but cannot be read as a JSON object name no root at all: the lookup is refused, never
  # answered with the default root, so nothing acts on a tree the operator may not have configured
  try:
    spec = read_settings(path).get(_SPEC_SECTION)
  except SettingsError as error:
    raise VaultRootError(_SETTINGS_REFUSAL.format(error = error)) from error

  # guard: missing/malformed spec section — default
  if not isinstance(spec, dict):
    return DEFAULT_VAULT_ROOT

  # the configured segment, when the section names one
  value = spec.get(_VAULT_ROOT_KEY)

  # guard: only a non-empty string overrides the default
  if not isinstance(value, str) or not value:
    return DEFAULT_VAULT_ROOT

  # the configured value read as a relative POSIX path
  rel = PurePosixPath(value)

  # guard: an absolute path is not a sub-directory of the settings-root
  if rel.is_absolute():
    raise VaultRootError(_VAULT_ROOT_REFUSAL.format(value = value, reason = _REASON_ABSOLUTE))

  # guard: a `..` segment climbs out of the settings-root
  if _PARENT_SEGMENT in rel.parts:
    raise VaultRootError(_VAULT_ROOT_REFUSAL.format(value = value, reason = _REASON_PARENT))

  # guard: a value with no segment left (`.`, `./`) names the settings-root itself
  if not rel.parts:
    raise VaultRootError(_VAULT_ROOT_REFUSAL.format(value = value, reason = _REASON_REPO_ROOT))
  return rel.as_posix()


def spec_content_root(settings_root: Path) -> Path:
  """
  Resolve the spec content-root under a settings-root.

  Args:
    settings_root: Dir holding `.claude/lazy.settings.json`.

  Returns:
    `settings_root / <spec.vault_root>` (default `specs`).

  Raises:
    VaultRootError: When `spec.vault_root` names the settings-root itself, an absolute path, or a
      path climbing out through `..`, or when the settings file exists but cannot be read as a JSON object; the
      message names the file.
  """

  return settings_root / _vault_root_value(settings_root)


def require_plugin_cli(name: str, repo: Path) -> Path:
  """
  Find a required sibling plugin's CLI binary or raise.

  Args:
    name: Name of the CLI binary to look for under each plugin directory's `bin/` folder.
    repo: The repository root whose main checkout selects the install registry records the lookup may use.

  Returns:
    Absolute path to the resolved binary.

  Raises:
    RuntimeError: When no lookup stage finds the plugin, or the plugin found carries no such binary; the message
      names every stage searched, or the missing path.
  """

  # the shared locator runs the stages in order and names every one of them on a miss
  try:
    root, _stage = pilot_locator.plugin_root(name, repo, sibling_base = _SIBLING_BASE)
  except pilot_locator.PluginNotFoundError as error:
    raise RuntimeError(f"{name} CLI not resolvable: {error}") from error
  return _require_published_cli(root, name)


def find_plugin_cli(name: str, repo: Path) -> Path | None:
  """
  Find an optional sibling plugin's CLI binary.

  Guarantees:
    - When both the plugin-dirs environment and the plugin registry carry a matching CLI, the plugin-dirs
      environment's copy is returned.

  Args:
    name: Name of the CLI binary to look for under each plugin directory's `bin/` folder.
    repo: The repository root whose main checkout selects the install registry records the lookup may use.

  Returns:
    Absolute path to the resolved binary, or None when no lookup stage finds the plugin.

  Raises:
    RuntimeError: When the plugin is found but its root carries no such binary.
  """

  # Contract:
  # When both the plugin-dirs environment and the plugin registry carry a matching CLI, the plugin-dirs
  # environment's copy is returned.

  # the same stages as a required lookup; a plugin found nowhere is simply not on this host
  try:
    root, _stage = pilot_locator.plugin_root(name, repo, sibling_base = _SIBLING_BASE)
  except pilot_locator.PluginNotFoundError:
    return None
  return _require_published_cli(root, name)


def _require_published_cli(root: Path, name: str) -> Path:
  """
  Name a found plugin's published CLI binary, or fail when the plugin carries none.

  Args:
    root: The plugin root the lookup found.
    name: Name of the CLI binary under the root's `bin/` folder.

  Returns:
    Absolute path to the binary.

  Raises:
    RuntimeError: When the root carries no such binary; the message names the path.
  """
  cli = root / _BIN_DIR / name

  # guard: a plugin root without its published CLI cannot answer
  if not cli.is_file():
    raise RuntimeError(f"{name} CLI not resolvable: {cli} is absent from the plugin root found at {root}")
  return cli


def resolve_core_cli(repo: Path) -> Path:
  """
  Find the `lazycortex-core` CLI binary or raise.

  Args:
    repo: The repository root whose main checkout selects the install registry records the lookup may use.

  Returns:
    Absolute path to the resolved `lazycortex-core` binary.

  Raises:
    RuntimeError: When no lookup stage finds the plugin, or the plugin found carries no such binary; the message
      names every stage searched, or the missing path.
  """
  return require_plugin_cli(_CORE_CLI_NAME, repo)


def resolve_wikilink(target: str, settings_root: Path) -> Path:
  """
  Resolve a suffix-free wikilink target to the file it names, in the order Obsidian does.

  Args:
    target: The wikilink target, without `|display` or `#anchor`.
    settings_root: Dir holding `.claude/lazy.settings.json` — the vault root.

  Returns:
    `<settings_root>/<target>.md` when that file exists, else `<content-root>/<target>.md`.

  Raises:
    VaultRootError: When no file lies under the settings-root and the content root cannot be resolved from the
      settings.
  """
  vault_path = settings_root / f"{target}{_MD}"
  return vault_path if vault_path.is_file() else spec_content_root(settings_root) / f"{target}{_MD}"


def read_text(path: Path) -> str:
  """
  Read a text file with `\\n` line endings.

  Notes:
    - Performs file I/O.

  Args:
    path: The file to read, followed through any symlink to its real target.

  Returns:
    The file's text with every `\\r\\n` turned into `\\n`.

  Raises:
    OSError: If the file cannot be read.
    UnicodeDecodeError: If the file is not UTF-8 text.
  """
  with open(path, encoding = _ENCODING, newline = "") as handle:
    return handle.read().replace(_CRLF, _LF)


def _disk_ending(target: Path) -> str:
  """
  Read the line ending a file on disk uses now: the one its first line break carries.

  Args:
    target: The resolved file to inspect.

  Returns:
    `\\r\\n` when the file's first line break is CRLF; `\\n` otherwise, including for a file
    that does not exist or carries no line break.
  """
  try:
    raw = target.read_bytes()
  except FileNotFoundError:
    return _LF
  first = raw.find(_LF_BYTES)
  return _CRLF if first > 0 and raw[first - 1:first + 1] == _CRLF_BYTES else _LF


def write_text_atomic(path: Path, text: str, *, newline: str | None = None) -> None:
  """
  Replace a file's content in one step, so a reader never sees it half-written.

  Guarantees:
    - Writes through a symlink to its real target rather than replacing the symlink itself.
    - Writes the line ending the target on disk uses at write time — CRLF when its first line
      break is CRLF — and LF for a new file, unless `newline` names the ending explicitly.
    - An existing target keeps its own permission mode; a new file gets the mode a plain write
      would give it under the current umask.
    - On any failure, the temp file is removed and the exception re-raised, leaving the target
      untouched.

  Notes:
    - Performs file I/O.
    - For a new file, briefly sets and restores the process umask to read it — not thread-safe.
    - A mixed-ending file is written back with its first line break's ending throughout.

  Args:
    path: The file to write, followed through any symlink to its real target.
    text: The full text to write, its lines ended by `\\n`.
    newline: The line ending to write, overriding the one detected on disk; None detects it.

  Raises:
    OSError: If the write, chmod, or rename into place fails for any reason.
  """

  # Contract:
  # A write to a symlink lands in the file the link points to; the symlink itself is never
  # replaced.

  # Contract:
  # The line ending written is the one the target on disk uses at write time — CRLF when its first
  # line break is CRLF, LF for a new file — unless the caller names the ending explicitly.

  # Contract:
  # An existing target keeps its own permission mode; a new file gets the mode a plain write
  # would give it under the current umask.

  # Contract:
  # When the write fails, the exception reaches the caller, the target is left exactly as it was,
  # and no temporary file remains.

  target = path.resolve()

  # the ending comes from the caller or from the file as it is on disk now, never from an earlier read
  if (newline or _disk_ending(target)) == _CRLF:
    text = text.replace(_CRLF, _LF).replace(_LF, _CRLF)

  # a replaced file keeps its own mode; a new one gets what a plain write would have given it
  try:
    mode = stat.S_IMODE(target.stat().st_mode)
  except FileNotFoundError:
    umask = os.umask(0)
    os.umask(umask)
    mode = _NEW_FILE_MODE & ~umask

  # the temp file sits beside the target so the final rename never crosses a filesystem
  fd, tmp_name = tempfile.mkstemp(prefix = f".{target.name}.", suffix = _TMP_SUFFIX, dir = target.parent)
  try:
    with os.fdopen(fd, _WRITE_MODE, encoding = _ENCODING, newline = "") as handle:
      handle.write(text)
      handle.flush()
      os.fsync(handle.fileno())
    os.chmod(tmp_name, mode)
    os.replace(tmp_name, target)
  # waiver: broad catch -- an interrupt mid-write must remove the temp file too; the error is re-raised
  except BaseException:
    Path(tmp_name).unlink(missing_ok = True)
    raise
