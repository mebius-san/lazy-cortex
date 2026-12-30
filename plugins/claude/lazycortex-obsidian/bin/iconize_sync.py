#!/usr/bin/env python3

"""
Generic iconize-sync worker for the lazycortex-obsidian plugin.

Resolves Obsidian file icons from a declarative icon-map and writes the result into each
note's `iconize_icon` / `iconize_color` frontmatter keys. Exposes subcommands invoked by
Claude Code's PostToolUse hook, daemon routines, and the operator directly; never blocks
a commit when the icon-map is missing or incompatible — hooks stay inert in that case.

See plugins/claude/lazycortex-obsidian/references/lazy-obsidian.iconize-protocol.md.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path, PurePosixPath

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import NoReturn


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from icon_keys import (  # noqa: E402
  CallbackKey, FrontmatterKey, IconKey, IncidentKey, InterpToken, MapKey, PluginErrorCause,
  ResolveStage, ResultKey, VersionStatus, WhenKey, YamlScalar,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from callback_host import CallbackSession  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from obsidian_termination_hold import TerminationHold, WorkerTerminated  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from repaint_progress import RepaintProgress  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from shebang_launch import ShebangError, argv_for  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from frontmatter_rewriter import (  # noqa: E402
  remove_stray_temps, restore_file, rewrite_file, rewrite_frontmatter, strip_icon_keys,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import obsidian_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import obsidian_error_report  # noqa: E402  # pylint: disable=import-error,wrong-import-position


PROTOCOL_VERSION = "2.3.2"
HOOK_VERSION = "4.0.0"

# Schema versioning for icon-map.json (bilateral handshake).
# - SCHEMA_VERSION: the version this worker writes on install/migrate.
# - SUPPORTED_SCHEMA: integers this worker can consume at runtime; mismatch → preflight
#   exits the hook cleanly (EXIT_OK) with a stderr diagnostic. Consumers bump by re-running
#   lazy-obsidian.iconize-install.
SCHEMA_VERSION = 2
SUPPORTED_SCHEMA = { 2 }

EXIT_OK = 0
EXIT_VALIDATION = 1
EXIT_VERSION_DRIFT = 5
EXIT_COMMIT_FAILED = 6
EXIT_UNFINISHED = 7
EXIT_TERMINATED = 143

# Notes a commit-triggered repaint resolves, writes and commits together. A termination waits for one part to land,
# so a part stays small enough to land within the runtime's grace period even on a starved host.
_PART_SIZE = 25
# The seconds a routine's worker may run before the runtime daemon asks it to stop, exported to every routine
_ROUTINE_TIMEOUT_ENV = "LAZY_ROUTINE_TIMEOUT_SEC"
# The share of that time after which a repaint starts on no further note, so the notes at hand can land in the rest
_BUDGET_SHARE = 0.5
# Seconds one callback request may take
_CALLBACK_TIMEOUT_SEC = 10

# The `sync` path argument that means "read the Claude Code hook payload from stdin", and the
# suffix of the only files the hook repaints.
_STDIN_PATH = "-"
_NOTE_SUFFIX = ".md"
# The PostToolUse payload fields naming the written file: the tool's response first, its input second.
_HOOK_RESPONSE, _HOOK_RESPONSE_PATH = "tool_response", "filePath"
_HOOK_INPUT, _HOOK_INPUT_PATH = "tool_input", "file_path"
# The schema-1 keys the 1 → 2 migration drops: the legacy top-level version string and each matcher's `emit`.
_LEGACY_VERSION_KEY, _LEGACY_EMIT_KEY = "version", "emit"
# The icon-map's text encoding, and the suffix of the sibling a rewrite goes through before its rename.
_MAP_ENCODING, _TMP_SUFFIX = "utf-8", ".tmp"

# ----------------------------------------------------------------------------------------
# Repaint identity, caches, registry constants and vault discovery
# ----------------------------------------------------------------------------------------

# Subject every icon-repaint commit carries, so the routine's own commits are recognisable
# in history and by any watcher that filters on them.
ICON_COMMIT_SUBJECT = "chore(icons): repaint after commit"

# A frontmatter scalar the flat parser reads as an integer: ASCII digits with at most one leading minus.
_INT_SCALAR_RE = re.compile(r"-?[0-9]+")

# Bot identity + trailer on every repaint commit. The `@bot.` email marks the commit as
# system-authored for sibling coordinators (specs matches the substring; review matches a
# registered `experts` entry seeded at install time), so a repaint never reads as an
# operator edit and never wakes a coordinator.
BOT_NAME = "lazy-obsidian.repaint"
BOT_EMAIL = "lazy-obsidian.repaint@bot.invalid"
ICON_COMMIT_TRAILER = "Lazy-Bot: lazy-obsidian.repaint"

# The text every incident key of this worker starts with, whatever kind it is (`icon_keys.IncidentKey`).
_OWN_INCIDENTS = "iconize"

# The git pathspec magic that makes one path match itself only, never as a glob.
_LITERAL_PATHSPEC = ":(literal)"

# opt: vault memoized — valid while every note resolution re-pins it to the vault it resolved before a callback runs
# waiver: a module function's memo shared by every caller; moving it onto an instance would change every call site
_CALLBACK_VAULT_CACHE = None

# Plugin-shipped iconize registries — runtime layer discovery. Every installed plugin may
# ship `references/<ns>.iconize-registry.json` files; the worker reads them on every run
# and folds their matchers under the vault's personal icon-map. No install-time merge.
PLUGIN_DIRS_ENV = "LAZYCORTEX_PLUGIN_DIRS"
REGISTRY_SUFFIX = ".iconize-registry.json"
REGISTRY_SCHEMA_VERSION = 1

# Semantic priority bands for registry matchers (see the iconize registry contract):
# 600-699 error/blocker, 500-599 terminal state, 400-499 operator action, 300-399 transient process,
# 200-299 permanent status, 100-199 base/decor. A registry matcher outside the bands is
# skipped with a stderr diagnostic. Operator matchers without a `priority` float above
# every band, so legacy personal rules keep beating plugin rules until the operator
# assigns an explicit band.
PRIORITY_BAND_MIN = 100
PRIORITY_BAND_MAX = 699
OPERATOR_DEFAULT_PRIORITY = 1000

# Internal provenance key injected into plugin-layer matchers by compose_layers so the
# callback engine can resolve a matcher's callbacks from its shipping plugin's own tree.
# Never present in any JSON document on disk.
_MATCHER_CB_ROOT = "_callback_root"
# The note-side frontmatter key holding the icon a state rule borrows through
# `{{frontmatter.iconize_icon}}`. Read only as the fallback for a colour-only resolution.
_NOTE_ICON_KEY = "iconize_icon"
# The self-referential name token a state rule writes to say "whatever icon this note's type gives
# it". A rule carrying it names no icon of its own, however the note is currently painted.
_SELF_BORROW_TOKEN = f"{{{{frontmatter.{_NOTE_ICON_KEY}}}}}"
# waiver: module-level mutable — ambient callback-root of the matcher being evaluated; threading it
# through eval_when → _build_entry → _invoke_callback would widen four signatures for one read
_ACTIVE_CB_ROOT: Path | None = None
# waiver: module-level mutable — ambient callback session of the running repaint; threading it through eval_when →
# _build_entry → _invoke_callback would widen four signatures for one read
_ACTIVE_CB_SESSION: CallbackSession | None = None

# A note's leading YAML frontmatter block, capturing the lines between the two `---` fences.
FM_BLOCK_RE = re.compile(r"(?ms)\A---\s*\n(.*?\n)^---\s*\n")
# An icon colour: a three- or six-digit hex code, lowercase only.
COLOR_RE = re.compile(r"^#([0-9a-f]{3}|[0-9a-f]{6})$")
# An icon name made of ASCII letters, digits, underscores and hyphens.
ICON_NAME_RE = re.compile(r"^[A-Za-z0-9_\-]+$")
# Rejection text for an empty, padded, or whitespace-bearing icon name, formatted with the `name`.
ICON_NAME_INVALID = "invalid iconName {name!r}"
# Rejection text for an icon name matching neither accepted shape, formatted with the `name`.
ICON_NAME_UNRECOGNIZED = "iconName not recognized: {name!r}"
# Rejection text for an icon name that is not a string, formatted with the `name`.
ICON_NAME_NOT_STRING = "invalid iconName {name!r} (want a string)"
# Rejection text for a color outside the accepted lowercase hex shapes, formatted with the `color`.
COLOR_INVALID = "invalid color {color!r} (want lowercase #rgb or #rrggbb)"
# Rejection text for a color that is not a string, formatted with the `color`.
COLOR_NOT_STRING = "invalid color {color!r} (want a string)"
# Rejection text for a vault override that names no directory, formatted with the resolved `vault`.
VAULT_NOT_DIRECTORY = "vault override is not a directory: {vault}"
# Rejection text for a vault discovery that finds no enclosing git repository.
VAULT_NOT_FOUND = "vault not found: not inside a git repository"
# Rejection text for an empty vault-relative path.
PATH_EMPTY = "path is empty"
# Rejection text for an absolute path, formatted with the `path`.
PATH_NOT_VAULT_RELATIVE = "path must be vault-relative: {path!r}"
# Rejection text for a home-relative path, formatted with the `path`.
PATH_HOME_RELATIVE = "path must be vault-relative, not home-relative: {path!r}"
# Rejection text for a path with backslash separators, formatted with the `path`.
PATH_NOT_POSIX = "path must use POSIX separators: {path!r}"
# Rejection text for a path that normalizes to nothing.
PATH_EMPTY_NORMALIZED = "path is empty after normalization"
# Rejection text for an icon-map path that does not exist, formatted with the `path`.
ICON_MAP_NOT_FOUND = "icon-map not found at {path}"
# Rejection text for an icon-map that does not parse, formatted with the decode `error`.
ICON_MAP_INVALID_JSON = "icon-map invalid JSON: {error}"
# Rejection text for an icon-map without a top-level `matchers` key.
ICON_MAP_MISSING_MATCHERS = "icon-map missing 'matchers'"
# Rejection text for an icon-map whose `matchers` is not a list.
ICON_MAP_MATCHERS_NOT_LIST = "icon-map 'matchers' must be a list"
# Rejection text for an icon-map with a matcher that is not an object.
ICON_MAP_MATCHER_NOT_OBJECT = "icon-map 'matchers' entries must be objects"
# Rejection text for an icon-map whose `registries` is not an object.
ICON_MAP_REGISTRIES_NOT_OBJECT = "icon-map 'registries' must be an object"
# Rejection text for an icon-map whose `stage_colors` is not an object.
ICON_MAP_STAGE_COLORS_NOT_OBJECT = "icon-map 'stage_colors' must be an object"
# Rejection text for a `basename_in` predicate over a non-container, formatted with the value's type `kind`.
BASENAME_IN_NOT_LIST = "'basename_in' must be a list, got {kind}"
# Rejection text for a `when` predicate the matcher dialect does not define, formatted with the `key`.
WHEN_PREDICATE_UNKNOWN = "unknown 'when' predicate: {key!r}"
# The `--version` report line, formatted with the `protocol` and `hook` versions.
VERSION_LINE = "protocol_version={protocol} hook_version={hook}"
# Reason a repainted note stays out of the repaint commit when its difference from HEAD is not the repaint's alone.
REPAINT_FOREIGN = "the note differs from HEAD in more than its icon, so its repaint was not committed"
# Error for repainted notes whose earlier text could not be written back, formatted with the `count` and the `paths`.
REPAINT_NOT_TAKEN_BACK = "{count} note(s) were repainted, not committed, and could not be put back: {paths}"
# Reason a repaint stops before its last note, formatted with the `count` of the notes left.
REPAINT_UNFINISHED = "{count} note(s) are left for the next run of this commit"
# Reason a note keeps its icon when a callback its rules ask did not answer, formatted with the `callback` id.
CALLBACK_UNANSWERED = "callback {callback!r} did not answer in time"
# Phrase every inert-hook diagnostic carries.
HOOK_INERT = "hook inert"
# Diagnostic for an icon-map that fails to load, formatted with the load `error` and the `inert` phrase.
MAP_LOAD_INERT = "iconize_sync: {error}; {inert}.\n"
# Diagnostic for an unsupported icon-map schema, formatted with the `schema` read, the `supported` list, and
# the `inert` phrase.
SCHEMA_UNSUPPORTED_INERT = (
  "iconize_sync: icon-map schema_version={schema!r} not in {supported}; "
  "{inert}. Run lazy-obsidian.iconize-install to migrate.\n"
)
# Diagnostic for a worker older than the icon-map's floor, formatted with the worker `hook` version, the
# `floor` the map requires, and the `inert` phrase.
HOOK_TOO_OLD_INERT = (
  "iconize_sync: HOOK_VERSION {hook} < icon-map min_hook_version {floor}; "
  "{inert}. Upgrade lazycortex-obsidian plugin.\n"
)
# Phrase every dropped-registry diagnostic carries.
REGISTRY_SKIPPED = "registry skipped"
# Diagnostic for a resolve whose three stages found no plugin directory: a broken resolve. Formatted with
# the per-stage `stages` summary.
RESOLVE_EMPTY = "iconize_sync: plugin resolve found no plugin directory ({stages}); plugin icon rules are off.\n"
# Diagnostic for found plugin directories none of which ships an icon registry: a normal vault state.
# Formatted with the directory `count` and the per-stage `stages` summary.
RESOLVE_NO_REGISTRY = "iconize_sync: {count} plugin directories found ({stages}), no iconize registry among them.\n"
# Diagnostic for exported plugin directories that do not exist: they are skipped and cover no installed plugin.
# Formatted with the `env` variable name and the missing `paths`.
RESOLVE_ENV_MISSING = "iconize_sync: {env} names directories that do not exist, skipped: {paths}\n"
# Per-stage label in a resolve diagnostic, in stage order.
RESOLVE_STAGE_LABELS = (
  ( ResolveStage.ENV, PLUGIN_DIRS_ENV ),
  ( ResolveStage.SIBLING, "plugins/claude" ),
  ( ResolveStage.INSTALLED, "install registry" ),
)
# The resolve stages in resolve order.
RESOLVE_ORDER = tuple(stage for stage, _label in RESOLVE_STAGE_LABELS)
# Diagnostic for an unreadable registry, formatted with the `path`, the read `error`, and the `skipped` phrase.
REGISTRY_UNREADABLE = "iconize_sync: registry {path}: {error}; {skipped}.\n"
# Diagnostic for a registry that is not an object, formatted with the `path` and the `skipped` phrase.
REGISTRY_NOT_OBJECT = "iconize_sync: registry {path}: not an object; {skipped}.\n"
# Diagnostic for a registry of another schema generation, formatted with the `path`, the `found` and
# `expected` versions, and the `skipped` phrase.
REGISTRY_SCHEMA_MISMATCH = "iconize_sync: registry {path}: schema_version={found!r} != {expected}; {skipped}.\n"
# Diagnostic for a registry whose `matchers` is not a list, formatted with the `path` and the `skipped` phrase.
REGISTRY_MATCHERS_NOT_LIST = "iconize_sync: registry {path}: 'matchers' must be a list; {skipped}.\n"
# Diagnostic for a registry matcher outside the priority bands, formatted with the `plugin`, the `priority`,
# and the band's `low` and `high` ends.
PRIORITY_OUTSIDE_BANDS = (
  "iconize_sync: registry {plugin}: matcher priority {priority!r} outside bands "
  "{low}-{high}; matcher skipped.\n"
)
# Top-level vault directories whose notes are never painted.
_EXCLUDED_DIRS = (".obsidian", ".git", ".claude", ".githooks")
# A `MAJOR.MINOR.PATCH` version string, surrounding whitespace allowed.
SEMVER_RE = re.compile(r"^\s*(\d+)\.(\d+)\.(\d+)\s*$")
# A `{{frontmatter.<key>}}`, `{{basename}}` or `{{basename.stem}}` interpolation token.
INTERP_RE = re.compile(r"\{\{\s*(frontmatter\.[A-Za-z0-9_]+|basename(?:\.stem)?)\s*\}\}")
# opt: compiled once per glob — the regex depends on the pattern text alone, never on the path or the vault
# waiver: a module function's memo shared by every caller; moving it onto an instance would change every call site
_PATH_GLOB_RE_CACHE: dict[str, re.Pattern[str]] = {}


class IconizeError(Exception):
  """
  Worker-level error carrying a process exit code.

  Attributes:
    code: Exit code the worker should return when this error propagates to the entry point.
  """

  def __init__(self, message: str, code: int = EXIT_VALIDATION):
    """
    Initialize the error with a human-readable message and an exit code.

    Args:
      message: Description of the failure surfaced to stderr.
      code: Exit code returned by the worker; defaults to the validation exit code.
    """
    super().__init__(message)
    self.code = code


class CallbackUnansweredError(Exception):
  """
  Failure of a callback a note's rules ask to answer in time, which leaves the note's icon unknown.
  """


def find_vault_git_root() -> Path | None:
  """
  Return the root of the git checkout the run works in, a linked worktree's own root inside one.

  Returns:
    The checkout root of `$LAZY_REPO_ROOT`, else the current working directory, as an absolute path; None when
    that directory is not inside a git repository or git is unavailable.
  """

  # Decision: the vault root is the git toplevel, not an `.obsidian/`-marked ancestor — the
  # icon-map lives under `.claude/` and every note path is repo-relative, while `.obsidian/`
  # is untracked since the vault-manifest migration and absent from headless checkouts.

  # the checkout root of the run's start directory; only git can tell it from a directory outside every checkout
  return obsidian_locator.find_checkout_toplevel(obsidian_locator.query_repo_root())


def find_vault(override: str | None) -> Path:
  """
  Return the vault root, either from an explicit override or as the root of the checkout the run works in.

  Args:
    override: Caller-supplied vault path; when set it must name an existing directory.

  Returns:
    Absolute path to the resolved vault root.

  Raises:
    IconizeError: When `override` is provided but does not name an existing directory.
    IconizeError: When no override is given and the run's start directory (`$LAZY_REPO_ROOT`, else the current
      working directory) is not inside a git repository.
  """
  # an explicit override path takes precedence over discovery
  if override:
    vault = Path(os.path.abspath(Path(override).expanduser()))

    # guard: override must name an existing directory
    if not vault.is_dir():
      raise IconizeError(VAULT_NOT_DIRECTORY.format(vault = vault))
    return vault
  found = find_vault_git_root()

  # guard: discovery failed
  if found is None:
    raise IconizeError(VAULT_NOT_FOUND)
  return found


# ----------------------------------------------------------------------------------------
# Frontmatter parser + entry validators
# ----------------------------------------------------------------------------------------


def parse_frontmatter(text: str) -> dict:
  """
  Parse the YAML frontmatter block at the start of a markdown document.

  Supports a flat key/value subset: quoted or bare strings, booleans `true` / `false`, and
  integers. Nested structures, lists, and multi-line values are not supported.

  Guarantees:
    - Only the exact unquoted spellings `true` and `false` are read as booleans, and only an unquoted value made
      of digits alone, with an optional leading minus, is read as an integer.
    - Every other value, quoted or unquoted, is read as a string, and a quoted value loses its surrounding quotes.

  Args:
    text: Full markdown document text, expected to start with a `---` fenced block.

  Returns:
    Mapping of frontmatter keys to their parsed values. Returns an empty dict when no
    frontmatter block is present.
  """

  # Contract:
  # Only the exact unquoted spellings `true` and `false` are read as booleans, and only an unquoted
  # value made of digits alone, with an optional leading minus, is read as an integer.

  # Contract:
  # Every other value, quoted or unquoted, is read as a string, and a quoted value loses its
  # surrounding quotes.

  # locate the frontmatter block at the very start of the document
  block = FM_BLOCK_RE.match(text)

  # guard: no frontmatter block at the start of the document
  if not block:
    return {}
  out: dict = {}
  for line in block.group(1).splitlines():
    # waiver: the loop variable is deliberately rebound — each line is normalised in place before use
    line = line.rstrip()  # noqa: PLW2901

    # guard: skip blank and comment lines
    if not line or line.startswith("#"):
      continue

    # guard: lines without a colon are not key/value entries
    if ":" not in line:
      continue
    raw_key, _, raw_value = line.partition(":")
    key = raw_key.strip()
    value = raw_value.strip()

    # guard: keys must be non-empty
    if not key:
      continue
    if (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'")):
      out[key] = value[1:-1]
    elif value == YamlScalar.TRUE:
      out[key] = True
    elif value == YamlScalar.FALSE:
      out[key] = False
    elif _INT_SCALAR_RE.fullmatch(value):
      out[key] = int(value)
    else:
      out[key] = value
  return out


def normalize_path(path: str) -> str:
  """
  Validate and normalize a vault-relative POSIX path.

  Strips a leading `./` segment and a trailing `/`. Rejects absolute paths, home-relative
  paths, and paths containing backslash separators.

  Args:
    path: Candidate vault-relative path.

  Returns:
    The normalized path string.

  Raises:
    IconizeError: When the path is empty, absolute, home-relative, or uses non-POSIX
      separators.
  """
  # guard: empty input is never valid
  if not path:
    raise IconizeError(PATH_EMPTY)

  # guard: absolute paths are rejected — vault-relative only
  if path.startswith("/"):
    raise IconizeError(PATH_NOT_VAULT_RELATIVE.format(path = path))

  # guard: home-relative paths are rejected
  if path.startswith("~"):
    raise IconizeError(PATH_HOME_RELATIVE.format(path = path))

  # guard: backslash separators are rejected (POSIX only)
  if "\\" in path:
    raise IconizeError(PATH_NOT_POSIX.format(path = path))

  # a leading `./` and a trailing `/` name the same path, so both are dropped
  normalized = path[2:] if path.startswith("./") else path
  normalized = normalized.rstrip("/")

  # guard: normalization must leave a non-empty path
  if not normalized:
    raise IconizeError(PATH_EMPTY_NORMALIZED)
  return normalized


def validate_color(color: str) -> None:
  """
  Validate a color literal against the accepted lowercase hex shapes.

  Args:
    color: Candidate color string.

  Raises:
    IconizeError: When the value is not a lowercase `#rgb` or `#rrggbb` literal.
  """
  # guard: only lowercase #rgb / #rrggbb literals are accepted
  if not COLOR_RE.match(color):
    raise IconizeError(COLOR_INVALID.format(color = color))


def validate_icon_name(name: str) -> None:
  """
  Validate an icon-name literal against the accepted shapes.

  Accepts ASCII identifiers (letters, digits, underscore, hyphen) of any length, and short
  emoji-grapheme literals up to eight characters.

  Args:
    name: Candidate icon name.

  Raises:
    IconizeError: When the value is empty, contains whitespace, or does not match either
      accepted shape.
  """

  # Domain(obsidian.icon-resolution):
  # # An icon can be named two different ways
  # An icon value is either a symbolic key naming an entry in the icon library — a plain identifier of
  # letters, digits, underscores, and hyphens of any length — or a literal emoji character used directly
  # as the icon itself, accepted as a short fallback shape rather than checked against the library. The
  # fallback is not verified to be an emoji: any value of at most eight characters is taken for one, so a
  # short word in another script passes too. Any longer value of another shape, and any value that is
  # empty, padded, or carries whitespace, names no icon at all.

  # guard: empty, padded, or whitespace-bearing values are rejected
  if not name or name.strip() != name or any(ch.isspace() for ch in name):
    raise IconizeError(ICON_NAME_INVALID.format(name = name))

  # ASCII identifier shape passes immediately
  if ICON_NAME_RE.match(name):
    return

  # short emoji grapheme passes as a soft fallback
  # waiver: inline numeric literal
  if len(name) <= 8:
    return
  raise IconizeError(ICON_NAME_UNRECOGNIZED.format(name = name))


class _Parser(argparse.ArgumentParser):
  """
  Argument parser variant that exits with the worker's validation code on usage errors.
  """

  def error(self, message: str) -> NoReturn:  # pragma: no cover - exercised via subprocess
    """
    Print the usage banner and exit with the worker's validation exit code.

    Args:
      message: Error message describing the parsing failure.

    Raises:
      SystemExit: Always raised with the validation exit code after printing the usage banner.
    """
    self.print_usage(sys.stderr)
    self.exit(EXIT_VALIDATION, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
  """
  Build the top-level argument parser for the worker entry point.

  Returns:
    Parser wired with global flags (`--version`, `--validate-entry`, `--vault`,
    `--icon-map`, `--dry-run`) and one subparser per supported subcommand.
  """
  # waiver: argparse CLI signature
  parser = _Parser(prog = "iconize_sync", description = "Obsidian iconize-sync worker.")
  # waiver: argparse CLI signature
  parser.add_argument("--version", action = "store_true", help = "print protocol_version and hook_version")
  # waiver: argparse CLI signature
  parser.add_argument("--validate-entry", action = "store_true",
                 help = "read {iconName, iconColor?} JSON from stdin; exit 0 if valid")
  # waiver: argparse CLI signature
  parser.add_argument("--vault", help = "vault root (default: git toplevel of cwd)")
  # waiver: argparse CLI signature
  parser.add_argument("--icon-map",
                      help = "path to icon-map (default: <repo>/.claude/iconize/obsidian-icon-map.json)")
  # waiver: argparse CLI signature
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature
  sub = parser.add_subparsers(dest = "cmd", parser_class = _Parser)
  # waiver: subcommand-name value (canonical home is the parser+dispatch map)
  for name in ("sync", "sync-paths", "reconcile", "reconcile-plugin", "reconcile-dirty",
               "reconcile-commit", "check-versions", "migrate-1-to-2"):
    sub_parser = sub.add_parser(name)
    # waiver: subcommand-name value (canonical home is the parser+dispatch map)
    if name == "sync":
      # waiver: argparse CLI signature
      sub_parser.add_argument("path", help = "file path relative to vault root; `-` reads a hook payload from stdin")
    # waiver: subcommand-name value (canonical home is the parser+dispatch map)
    if name == "sync-paths":
      # waiver: argparse CLI signature
      sub_parser.add_argument("paths", nargs = "+", help = "file paths relative to vault root")
    # waiver: subcommand-name value (canonical home is the parser+dispatch map)
    if name == "reconcile-commit":
      # waiver: argparse CLI signature
      sub_parser.add_argument("item", nargs = "?", help = "commit sha, or the JSON item a git-watch routine passes")
    # waiver: subcommand-name value (canonical home is the parser+dispatch map)
    if name == "reconcile":
      # waiver: argparse CLI signature
      sub_parser.add_argument("--prefix", help = "only reconcile entries whose path starts with this prefix")
    # waiver: subcommand-name value (canonical home is the parser+dispatch map)
    if name == "migrate-1-to-2":
      # waiver: argparse CLI signature
      sub_parser.add_argument("icon_map_path", help = "icon-map JSON rewritten in place from schema 1 to schema 2")
    # waiver: subcommand-name value (canonical home is the parser+dispatch map)
    if name == "reconcile-plugin":
      # waiver: argparse CLI signature
      sub_parser.add_argument("plugin", help = "plugin name; reconcile only plugins/claude/<plugin>/")
  return parser


def _resolve_icon_map_path(vault: Path, override: str | None) -> Path:
  """
  Resolve the path to the icon-map JSON for the given vault.

  When `override` is supplied it wins. Otherwise walks up from the vault to find the
  nearest `.claude/iconize/obsidian-icon-map.json`, because the repo root may sit above
  the vault directory.

  Args:
    vault: Resolved vault root.
    override: Optional explicit icon-map path.

  Returns:
    Absolute path to the icon-map file.

  Raises:
    IconizeError: When no icon-map is found at or above the vault.
  """
  # an explicit override path wins
  if override:
    return Path(override).expanduser().resolve()

  # walk up from vault to find a .claude/iconize/obsidian-icon-map.json (repo root may be above vault).
  # Resolve symlinks once at entry so the walk crosses filesystem boundaries correctly.
  cur = vault.resolve()
  while True:
    # waiver: filesystem path idiom (.claude/.tmp/.md)
    cand = cur / ".claude" / "iconize" / "obsidian-icon-map.json"

    # the icon-map found at the current level is the answer
    if cand.exists():
      return cand

    # guard: reached filesystem root without finding the icon-map
    if cur == cur.parent:
      break
    cur = cur.parent
  raise IconizeError(
    "obsidian-icon-map.json not found; run lazy-obsidian.iconize-install first", EXIT_VALIDATION)


def _load_icon_map_or_inert(vault: Path, override: str | None) -> dict | None:
  """
  Load the icon-map for hook contexts, returning None instead of raising when it cannot be used.

  Icons are cosmetic; hooks must never block a commit because of a missing or broken
  icon-map. Callers that receive None must short-circuit with the OK exit code so the
  hook stays inert. A diagnostic is written to stderr so a curious user can inspect why
  the hook went inert after removing any stderr redirection.

  Notes:
    - An icon-map that exists but fails to load is also reported to the core error ledger as a warning
      incident; a vault with no icon-map at all reports nothing.
    - A successful load closes an earlier incident of that failure, with or without an explicit path.
    - Only a successful load without an explicit path closes the incidents of callbacks no rule can call any more.
    - When there is no icon-map file to load and no explicit path is given, every incident the worker still remembers
      as open is closed; an explicit path that names no file closes nothing.

  Args:
    vault: Resolved vault root.
    override: Optional explicit icon-map path.

  Returns:
    Composed icon-map dict with plugin-registry layers folded in, or None when the
    personal icon-map is missing, invalid, or unreadable.
  """

  # Domain(obsidian.icon-repaint):
  # # Icons are cosmetic and never block a commit
  # Painting icons is decoration, so a vault whose icon-map is missing, invalid, or malformed must never be
  # prevented from committing because of it. Every icon hook context in that situation goes inert: it
  # succeeds without painting anything and says why on the error stream, so a curious operator can find the
  # cause by removing the stderr redirection instead of finding a silently dead hook.

  # Domain(runtime.incidents):
  # # An icon incident ends when its subject is gone
  # A failure of icon painting stays open until the step that failed succeeds. Some subjects disappear instead,
  # and their step never runs again, so the disappearance closes the incident. A run either finds the vault's
  # own icon-map or is pointed at a particular one. A vault with no icon-map of its own paints and checks
  # nothing, so a run that was not pointed at a particular map then closes every icon incident still remembered
  # as open. A run pointed at a named map that is not there closes nothing, because it says nothing about the
  # vault's own map. An icon-map that exists but fails to load is not a gone subject: it is a failure of its
  # own. The incident of a plugin's rule file closes once no visible plugin ships a file of that name, and a
  # run pointed at a particular map judges this too, provided the map loads. The incident of an external check
  # closes once no rule in force names the check, or once its script is gone from every place such a rule looks
  # for it. Only a run that was not pointed at a particular map judges an external check gone. Absence counts
  # only when the view is complete. When no plugin is found at all, the search is broken and proves nothing
  # about any rule file or external check. While a rule file is dropped as unusable, its rules are missing from
  # the set, so no external check is judged gone. A note whose repaint could not be committed
  # has an incident of its own. It closes when a later commit-triggered repaint goes through that note
  # without a failure, or when the note is gone or has become a template. A renamed note counts as
  # gone, even when only the letter case of its path changed.

  # any load failure is reported to the ledger and turned into None rather than propagated
  repo = _find_repo_root(vault)
  path: Path | None = None
  try:
    path = _resolve_icon_map_path(vault, override)
    composed = compose_layers(load_icon_map(path), load_plugin_registries(vault))
  except (IconizeError, OSError, UnicodeDecodeError) as error:
    sys.stderr.write(MAP_LOAD_INERT.format(error = error, inert = HOOK_INERT))

    # only a map that exists and fails to load is a failure; no map at all is a vault without iconize
    if path is not None and path.is_file():
      obsidian_error_report.report_marked_warning(repo, cause = PluginErrorCause.ICON_MAP_UNUSABLE,
                                                  incident = IncidentKey.ICON_MAP,
                                                  detail = f"{type(error).__name__}: {error}")
    elif not override:
      # with no map nothing is painted or checked again, so no later success could close what is still open; a map
      # the caller named says nothing about the vault's own
      for incident in obsidian_error_report.list_marked(repo, _OWN_INCIDENTS):
        obsidian_error_report.resolve_marked(repo, incident)
    return None

  # a map that loads proves an earlier load failure cleared
  obsidian_error_report.resolve_marked(repo, IncidentKey.ICON_MAP)
  if not override:
    _close_gone_callbacks(repo, vault, composed)
  return composed


def _close_gone_callbacks(repo: Path, vault: Path, icon_map: dict) -> None:
  """
  Close the incidents of the callbacks no rule can call any more.

  Notes:
    - A callback can still be called only while a rule names it and its script sits in the vault's callback
      directory or in that of the plugin shipping the rule.
    - Closing runs the core CLI and drops the memory of the incident as open.
    - With no callback incident remembered as open, nothing is closed and the core CLI is not run.
    - Nothing is closed while the rule set is incomplete, meaning a dropped plugin registry is still remembered as
      an open incident or no plugin is found at all; a callback missing from such a set may still be in use.

  Args:
    repo: The repository root whose error ledger holds the incidents.
    vault: Resolved vault root.
    icon_map: Composed icon-map dict with the plugin-registry layers folded in.
  """
  # guard: no callback incident is remembered as open, so there is nothing to look up
  if not (remembered := obsidian_error_report.list_marked(repo, IncidentKey.CALLBACK_PREFIX)):
    return

  # guard: a dropped registry, or a resolve that found no plugin at all, leaves rules out, and a callback missing
  # from an incomplete rule set may still be in use
  if (obsidian_error_report.list_marked(repo, IncidentKey.REGISTRY_PREFIX)
      or not any(resolve_plugin_roots_by_stage(vault).values())):
    return

  # a callback is alive when a rule names it and its script is where that rule looks for it
  alive: set[str] = set()
  for matcher in icon_map[MapKey.MATCHERS]:
    homes = [ _callback_dir(vault) ]
    if isinstance(matcher, dict) and matcher.get(_MATCHER_CB_ROOT):
      # waiver: filesystem path idiom (callbacks/)
      homes.append(Path(matcher[_MATCHER_CB_ROOT]) / "callbacks")
    alive.update(name for name in _find_callback_ids(matcher) if any((home / name).is_file() for home in homes))

  # a callback that is not alive never answers again, so its incident is closed here
  for incident in remembered:
    if incident.removeprefix(IncidentKey.CALLBACK_PREFIX) not in alive:
      obsidian_error_report.resolve_marked(repo, incident)


def _find_callback_ids(node: object) -> set[str]:
  """
  Find every callback a rule names, at any depth of it.

  Args:
    node: The rule, or any value inside it.

  Returns:
    The callback ids; empty when the rule names none.
  """
  if isinstance(node, dict):
    found = { value for key, value in node.items() if key == MapKey.CALLBACK and isinstance(value, str) }
    return found.union(*( _find_callback_ids(value) for value in node.values() ))
  if isinstance(node, list):
    return set().union(*( _find_callback_ids(value) for value in node ))
  # any other value names nothing
  return set()


def _read_frontmatter_for(vault: Path, vault_rel: str) -> dict:
  """
  Read and parse the frontmatter for a vault-relative path.

  Args:
    vault: Resolved vault root.
    vault_rel: Vault-relative POSIX path.

  Returns:
    Parsed frontmatter mapping; empty dict when the target is missing or has no frontmatter.
  """
  note_path = vault / vault_rel

  # guard: missing target yields empty frontmatter
  if not note_path.is_file():
    return {}
  # waiver: stdlib encoding-mode idiom
  return parse_frontmatter(note_path.read_text(encoding = "utf-8", errors = "ignore"))


def is_template_path(rel: str) -> bool:
  """
  Report whether a vault-relative path belongs to a scaffolding-template tree.

  Template files carry the live frontmatter of the notes they scaffold (`spec_stage`,
  `spec_role`, …), so a frontmatter-matching rule fires on the template itself. Painting
  one dirties a shipped source file on every reconcile and seeds every scaffolded note
  with a stale icon.

  Args:
    rel: Vault-relative POSIX path.

  Returns:
    True for a plugin's own `plugins/claude/<plugin>/templates/**` tree and for the consumer's
    `.claude/templates/**` override tree.
  """

  # Domain(obsidian.icon-resolution):
  # # A scaffolding template is exempt from every icon rule
  # A template file carries the same frontmatter shape as the notes it later produces, so a rule keyed on
  # frontmatter would otherwise match the template as readily as it matches a real note. Painting a
  # template is a domain error regardless of what any rule resolves to: it dirties a shipped source file
  # on every pass, and every note scaffolded from it afterward inherits a stale icon baked in at creation.
  # Template trees are therefore excluded from icon resolution entirely, ahead of any rule being consulted.

  # split the path into its segments to test the template-tree conventions below
  parts = rel.split("/")
  # waiver: filesystem path idioms — `plugins/claude` / `.claude` / `templates` are fixed layout tokens
  # a plugin's own shipped templates, `plugins/claude/<plugin>/templates/...`
  if len(parts) > 4 and parts[0] == "plugins" and parts[1] == "claude" and parts[3] == "templates":
    return True

  # the consumer's own override tree lives directly under `.claude/`
  # waiver: filesystem path idioms — `.claude` / `templates` are fixed layout tokens
  return len(parts) > 2 and parts[0] == ".claude" and parts[1] == "templates"


def _is_in_paint_roots(icon_map: dict, rel: str) -> bool:
  """
  Report whether a vault-relative path lies inside the icon-map's declared paint roots.

  An icon-map that declares no `paint_roots` list puts the entire vault in scope.

  Args:
    icon_map: Composed icon-map dict.
    rel: Vault-relative POSIX path of the note.

  Returns:
    True when the icon-map declares no paint roots, or when the path sits under one of the
    declared directory prefixes; False otherwise.
  """

  # Domain(obsidian.icon-resolution):
  # # Icon painting can be scoped to a subset of the vault
  # A vault may declare a fixed list of directories icon painting is allowed to touch, so an unrelated
  # part of the vault is never considered for a rule match at all. A note outside every declared
  # directory is invisible to icon rules regardless of what its frontmatter would otherwise match: it is
  # never read for matching and never written, and its existing icon fields stay the business of whichever
  # other manager set them. When no such list is declared, whether the setting is absent or holds anything
  # other than a list, the whole vault stays in scope. Absence is never read as an empty set of
  # directories, which would exclude everything, so a vault authored before this option
  # existed keeps behaving exactly as it always did. A declared directory only claims a path that sits
  # under it as a real subdirectory, never a differently named sibling that merely shares its prefix.

  roots = icon_map.get(MapKey.PAINT_ROOTS)

  # a map that declares no root list keeps the whole vault in scope
  if not isinstance(roots, list):
    return True

  # a root claims a path only across a directory boundary, so `specs` never claims `specsheets/...`
  # waiver: filesystem path idiom (the POSIX separator)
  return any(isinstance(root, str) and rel.startswith(root.rstrip("/") + "/") for root in roots)


def _resolve_icon_pair(icon_map: dict, vault: Path, rel: str) -> tuple[str | None, str | None] | None:
  """
  Resolve the icon/color pair one note should carry, or report that no rule claims it.

  Scaffolding templates and notes outside the declared paint roots resolve to None like any
  unclaimed note. Callers must skip the rewrite entirely on a None return, so the note's
  existing `iconize_icon` / `iconize_color` stay untouched.

  Notes:
    - Changes process-wide state: every call replaces the vault that later callbacks in this process
      read their settings and operator overrides from with the given vault.

  Args:
    icon_map: Composed icon-map dict.
    vault: Resolved vault root.
    rel: Vault-relative POSIX path of the note.

  Returns:
    `(icon, color)` when a matcher resolved an entry, or None when the note lies outside the
    declared paint roots or no matcher claims it (including a matched matcher whose
    resolution produced nothing).
  """

  # the vault this command resolved is the one every callback reads settings from and finds its
  # operator overrides in — never the directory the worker happened to be started in
  # waiver: a genuine module-level rebind, not a false positive — the resolved vault pins the cache
  global _CALLBACK_VAULT_CACHE  # noqa: PLW0603  # pylint: disable=global-statement
  _CALLBACK_VAULT_CACHE = vault

  # guard: template trees are source, not vault content — no rule may claim them
  if is_template_path(rel):
    return None

  # guard: outside the declared paint roots — the note is ignored entirely
  if not _is_in_paint_roots(icon_map, rel):
    return None

  # every other path is decided by the composed matchers alone
  frontmatter = _read_frontmatter_for(vault, rel)
  entries = resolve_matchers(icon_map, rel, frontmatter)

  # Domain(obsidian.icon-repaint):
  # # A note with no matching rule is left exactly as another manager wrote it
  # More than one automation can be responsible for keeping different frontmatter fields of the same note
  # in sync, and icon resolution is not the sole owner of a note's icon fields. When no rule claims a note
  # at all, that is read as "this system has nothing to say about this note" rather than "this note should
  # carry no icon" — the note's existing icon fields, however another manager set them, are left completely
  # untouched instead of being cleared.

  # no rule claims this note — the caller must leave its icon keys untouched
  if not entries:
    return None
  _, entry = entries[0]

  # a colour-only entry means every rule that claimed the note only painted it and none named a
  # look: hand back whatever the note itself declares, so the key the TYPE owns stands as it is
  return entry.get(IconKey.NAME) or frontmatter.get(_NOTE_ICON_KEY), entry.get(IconKey.COLOR)


def _vault_relative_or_none(vault: Path, raw: str) -> str | None:
  """
  Coerce a caller-supplied path to a vault-relative POSIX path.

  Accepts absolute and `~`-prefixed paths — as Claude Code's PostToolUse hook supplies
  `tool_input.file_path` — and relativizes them against the vault. Returns None when the
  path is outside the vault, a common case for PostToolUse which fires on every edit
  regardless of whether the file belongs to the iconize-driven vault. Already-relative
  inputs are validated via the standard normalization rules.

  Args:
    vault: Resolved vault root.
    raw: Caller-supplied path, absolute, home-relative, or vault-relative.

  Returns:
    Normalized vault-relative POSIX path, or None when the path lies outside the vault.
  """
  if raw.startswith("~") or Path(raw).is_absolute():
    try:
      abs_path = Path(raw).expanduser().resolve()
      rel = abs_path.relative_to(vault.resolve())
    except (ValueError, OSError):
      # path is outside the vault — caller treats this as a silent no-op
      return None
    return normalize_path(rel.as_posix())
  return normalize_path(raw)


def _parse_hook_payload_path(payload: str) -> str:
  """
  Extract the written file path from a Claude Code PostToolUse hook payload.

  Args:
    payload: Raw PostToolUse JSON payload read from the hook's stdin.

  Returns:
    The tool response's `filePath` when present, otherwise the tool input's `file_path`,
    or an empty string when the payload is not JSON, not an object, or names no string
    path.
  """
  # guard: a payload that is not JSON names no file
  try:
    data = json.loads(payload)
  except ValueError:
    return ""

  # guard: a payload that is not a JSON object names no file
  if not isinstance(data, dict):
    return ""

  # the response carries the path the tool actually wrote; the input path is the request, used when no response names
  # one
  path = (data[_HOOK_RESPONSE].get(_HOOK_RESPONSE_PATH) if isinstance(data.get(_HOOK_RESPONSE), dict) else None) \
      or (data[_HOOK_INPUT].get(_HOOK_INPUT_PATH) if isinstance(data.get(_HOOK_INPUT), dict) else None)
  return path if isinstance(path, str) else ""


def cmd_sync(args: argparse.Namespace) -> int:
  """
  Resolve and apply the icon for a single note.

  Leaves the note's `iconize_icon` / `iconize_color` frontmatter keys holding the icon and
  colour the icon-map assigns to it; a note no matcher claims keeps whatever icon keys it
  already carries. A `path`
  of `-` reads a Claude Code PostToolUse hook payload from stdin instead, and is a silent
  no-op unless the payload names a `.md` file. Behaves as a silent no-op when the icon-map
  is missing or incompatible, when the path falls outside the vault, or when the target
  file does not exist.

  Guarantees:
    - A note that no icon rule claims keeps its existing `iconize_icon` / `iconize_color` keys; they are never
      stripped or rewritten.
    - A scaffolding template is never painted.
    - A note outside the declared paint roots is never read for matching and never rewritten.

  Args:
    args: Parsed CLI arguments carrying the target `path`, optional `--vault`,
      `--icon-map`, and `--dry-run` flags.

  Returns:
    Process exit code; always OK in the current implementation.
  """
  path = args.path
  # a `-` path is the PostToolUse payload on stdin, read here so the hook needs no JSON tool of its own
  if path == _STDIN_PATH:
    path = _parse_hook_payload_path(sys.stdin.read())

    # guard: the hook repaints notes only — any other written file is a no-op
    if not path.endswith(_NOTE_SUFFIX):
      return EXIT_OK

  # resolve the vault and its icon map
  vault = find_vault(args.vault)
  icon_map = _load_icon_map_or_inert(vault, args.icon_map)

  # guard: missing or incompatible icon-map → hook inert
  if icon_map is None or _preflight_incompatible(icon_map):
    return EXIT_OK
  rel = _vault_relative_or_none(vault, path)

  # guard: path outside the vault → no-op
  if rel is None:
    return EXIT_OK
  note_path = vault / rel

  # guard: nothing to rewrite — hook may fire on transient states
  if not note_path.is_file():
    return EXIT_OK

  # Contract:
  # A note that no icon rule claims keeps its existing `iconize_icon` / `iconize_color` keys
  # exactly as they are; this command never strips or rewrites them, so another plugin may own
  # the icon keys of such a note.

  # Contract:
  # A scaffolding template is never painted: this command neither rewrites its icon keys nor
  # lets any rule claim it.

  # Contract:
  # A note outside the declared paint roots is never read for matching and never rewritten by
  # this command.

  # resolve the icon pair the rules assign to this note
  resolved = _resolve_icon_pair(icon_map, vault, rel)
  icon, color = resolved if resolved is not None else ( None, None )

  # a dry run reports the resolved pair and leaves the note untouched
  if args.dry_run:
    print(json.dumps({
      ResultKey.OP: "sync", ResultKey.DRY_RUN: True, ResultKey.PATH: rel,
      ResultKey.ICON: icon, ResultKey.COLOR: color,
    }, ensure_ascii = True))
    return EXIT_OK

  # no rule claims this note — keep whatever icon keys another manager wrote
  if resolved is None:
    print(json.dumps({
      ResultKey.OP: "sync", ResultKey.PATH: rel, ResultKey.CHANGED: False,
      ResultKey.ICON: None, ResultKey.COLOR: None,
    }, ensure_ascii = True))
    return EXIT_OK

  # a real run rewrites the note's icon keys and reports whether its text changed
  changed = rewrite_file(note_path, icon = icon, color = color)
  print(json.dumps({
    ResultKey.OP: "sync", ResultKey.PATH: rel, ResultKey.CHANGED: changed,
    ResultKey.ICON: icon, ResultKey.COLOR: color,
  }, ensure_ascii = True))
  return EXIT_OK


def _sync_rel_paths(vault: Path, icon_map: dict, rels: list[str], *, dry_run: bool, op: str) -> int:
  """
  Resolve and apply icons for the given vault-relative notes, then emit the result record.

  The walk behind `sync-paths`. Rewrites frontmatter in the working tree only; a path
  that does not exist (or vanished mid-walk) is skipped silently.

  Args:
    vault: Resolved vault root.
    icon_map: Loaded, compatible icon-map.
    rels: Vault-relative POSIX paths of the notes to repaint.
    dry_run: When `True`, report the plan and touch nothing.
    op: The op label stamped into the JSON result record.

  Returns:
    Process exit code; always OK in the current implementation.
  """
  # the accumulators the walk fills
  touched: list[str] = []
  planned: list[dict] = []

  # resolve the icon for every named note and rewrite its frontmatter
  for rel in rels:
    note_path = vault / rel

    # guard: skip targets that do not exist (or disappeared between listing and walk)
    if not note_path.is_file():
      continue

    # the first matching icon-map entry decides the note's icon and color
    resolved = _resolve_icon_pair(icon_map, vault, rel)

    # no rule claims this note — keep whatever icon keys another manager wrote
    if resolved is None:
      continue
    icon, color = resolved

    # a dry run accumulates the plan; a real run rewrites and records what changed
    if dry_run:
      if _is_repaint_needed(note_path, icon, color):
        planned.append({ ResultKey.PATH: rel, ResultKey.ICON: icon, ResultKey.COLOR: color })
      continue
    if rewrite_file(note_path, icon = icon, color = color):
      touched.append(rel)

  # a dry run reports the plan and leaves the worktree untouched
  if dry_run:
    print(json.dumps({ ResultKey.OP: op, ResultKey.DRY_RUN: True, ResultKey.PLANNED: planned },
                     ensure_ascii = True))
    return EXIT_OK

  # emit the machine-readable result record for the caller
  print(json.dumps({ ResultKey.OP: op, ResultKey.TOUCHED: touched }, ensure_ascii = True))
  return EXIT_OK


def cmd_sync_paths(args: argparse.Namespace) -> int:
  """
  Resolve and apply icons for the named vault-relative `.md` paths.

  The single-commit door for sibling plugins: a bot routine about to commit a note runs
  this op on the paths it will commit and folds the touched files into its own pathspec,
  so the repaint rides inside the same commit instead of a separate icons commit later.
  Rewrites frontmatter in the working tree only. Stays inert when the icon-map is missing
  or incompatible; a named path that does not exist or is not markdown is skipped, and a
  named path no matcher claims keeps whatever icon keys it already carries.

  Guarantees:
    - Never stages or commits anything itself; every rewrite lands in the working tree
      only, and the caller MUST fold the returned touched paths into its own commit
      pathspec for the repaint to land in the same commit.
    - A named note that no icon rule claims keeps its existing `iconize_icon` / `iconize_color` keys; they are
      never stripped or rewritten.
    - A scaffolding template is never painted, even when the caller names it.
    - A named note outside the declared paint roots is never read for matching and never rewritten.

  Notes:
    - A named path that is not vault-relative is skipped with a stderr line and reported to the core error ledger
      as a warning incident.
    - A run that skips no path closes an earlier incident of that kind.

  Args:
    args: Parsed CLI arguments carrying the `paths` list and optional `--vault`,
      `--icon-map`, and `--dry-run` flags.

  Returns:
    Process exit code; always OK in the current implementation.
  """
  vault = find_vault(args.vault)
  icon_map = _load_icon_map_or_inert(vault, args.icon_map)

  # guard: missing or incompatible icon-map → op inert
  if icon_map is None or _preflight_incompatible(icon_map):
    return EXIT_OK

  # only markdown notes carry icon frontmatter; the shared walk skips missing files itself.
  # Every path is normalized first: a `./`-prefixed argument would otherwise slip past the
  # template guard and the matchers alike, both of which read canonical vault-relative paths.
  rels: list[str] = []
  skipped: list[str] = []
  for raw in args.paths:
    # guard: only markdown notes participate
    # waiver: filesystem path idiom (.md)
    if not raw.endswith(".md"):
      continue
    try:
      rels.append(normalize_path(raw))
    except IconizeError as error:
      sys.stderr.write(f"iconize_sync: {error}; path skipped.\n")
      skipped.append(str(error))

  # a skipped path is a failure the repaint went on past, so the ledger carries it; a run that skips none proves
  # an earlier rejection cleared
  repo = _find_repo_root(vault)
  if skipped:
    obsidian_error_report.report_marked_warning(repo, cause = PluginErrorCause.SYNC_PATH_REJECTED,
                                                incident = IncidentKey.SYNC_PATHS_REJECTED,
                                                detail = "; ".join(skipped))
  else:
    obsidian_error_report.resolve_marked(repo, IncidentKey.SYNC_PATHS_REJECTED)

  # Contract:
  # This command never stages or commits anything itself; every rewrite lands in the
  # working tree only. The caller MUST fold the returned touched paths into its own
  # commit pathspec for the repaint to land — that single commit is the whole point of
  # this op.

  # Contract:
  # A named note that no icon rule claims keeps its existing `iconize_icon` / `iconize_color`
  # keys exactly as they are; this command never strips or rewrites them, so another plugin
  # may own the icon keys of such a note.

  # Contract:
  # A scaffolding template is never painted: this command neither rewrites its icon keys nor
  # lets any rule claim it, even when the caller names it.

  # Contract:
  # A named note outside the declared paint roots is never read for matching and never
  # rewritten by this command.

  # delegate to the shared rewrite-and-report walk over the normalized targets
  # waiver: subcommand-name value (canonical home is the parser+dispatch map)
  return _sync_rel_paths(vault, icon_map, rels, dry_run = args.dry_run, op = "sync-paths")


def _is_repaint_needed(note_path: Path, icon: str | None, color: str | None) -> bool:
  """
  Report whether repainting a note to the given pair would alter its text.

  A dry run lists exactly the notes a real run would rewrite, so a note already carrying the
  resolved pair is not planned — `rewrite_file` would leave it untouched.

  Args:
    note_path: Absolute path of the note.
    icon: Resolved icon, or None to remove the key.
    color: Resolved colour, or None to remove the key.

  Returns:
    True when the rewritten frontmatter differs from what is on disk.
  """
  # waiver: stdlib encoding-mode idiom
  src = note_path.read_text(encoding = "utf-8")
  return rewrite_frontmatter(src, icon = icon, color = color) != src


def walk_md_files(vault: Path, prefix: str | None) -> list[str]:
  """
  Enumerate `.md` files under the vault, optionally constrained to a sub-prefix.

  Skips infrastructure directories (`.obsidian`, `.git`, `.claude`, `.githooks`) and
  scaffolding-template trees, and does not follow symlinks.

  Args:
    vault: Resolved vault root.
    prefix: Vault-relative sub-directory to descend into; when None the full vault is walked.

  Returns:
    List of vault-relative POSIX paths.
  """
  root = vault / prefix if prefix else vault

  # guard: missing sub-tree yields empty list
  if not root.exists():
    return []
  out: list[str] = []
  for dirpath, dirnames, filenames in os.walk(root, followlinks = False):
    # prune skipped dirs in-place so we never descend into them.
    dirnames[:] = [ dirname for dirname in dirnames if dirname not in _EXCLUDED_DIRS ]
    for filename in filenames:
      # guard: only collect markdown files
      # waiver: filesystem path idiom (.md)
      if not filename.endswith(".md"):
        continue
      rel = Path(dirpath, filename).relative_to(vault)
      rel_posix = "/".join(rel.parts)

      # guard: template trees are source, not vault content — never enumerated for painting
      if is_template_path(rel_posix):
        continue
      out.append(rel_posix)
  return out


def cmd_reconcile(args: argparse.Namespace) -> int:
  """
  Recompute icons across the full vault (or a prefix sub-tree) and rewrite frontmatter.

  Walks every markdown file under the vault, evaluates the icon-map matchers, and rewrites
  the `iconize_icon` / `iconize_color` keys where the resolution differs; a note no matcher
  claims keeps whatever icon keys it already carries. Stays inert when the icon-map is
  missing or incompatible.

  Guarantees:
    - A note that no icon rule claims keeps its existing `iconize_icon` / `iconize_color` keys; they are never
      stripped or rewritten.
    - A scaffolding template is never painted.
    - A note outside the declared paint roots is never read for matching and never rewritten.

  Args:
    args: Parsed CLI arguments carrying optional `--prefix`, `--vault`, `--icon-map`,
      and `--dry-run` flags.

  Returns:
    Process exit code; always OK in the current implementation.
  """
  vault = find_vault(args.vault)
  icon_map = _load_icon_map_or_inert(vault, args.icon_map)

  # guard: missing or incompatible icon-map → hook inert
  if icon_map is None or _preflight_incompatible(icon_map):
    return EXIT_OK
  prefix = normalize_path(args.prefix) if args.prefix else ""

  # Contract:
  # A note that no icon rule claims keeps its existing `iconize_icon` / `iconize_color` keys
  # exactly as they are; this command never strips or rewrites them, so another plugin may own
  # the icon keys of such a note.

  # Contract:
  # A scaffolding template is never painted: this command neither rewrites its icon keys nor
  # lets any rule claim it.

  # Contract:
  # A note outside the declared paint roots is never read for matching and never rewritten by
  # this command.

  # the accumulators the vault walk fills
  touched: list[str] = []
  planned: list[dict] = []

  # recompute the icon for every markdown file in scope and rewrite its frontmatter
  for rel in walk_md_files(vault, prefix or None):
    resolved = _resolve_icon_pair(icon_map, vault, rel)

    # no rule claims this note — keep whatever icon keys another manager wrote
    if resolved is None:
      continue
    icon, color = resolved
    note_path = vault / rel

    # a dry run accumulates the plan; a real run rewrites and records what changed
    if args.dry_run:
      if _is_repaint_needed(note_path, icon, color):
        planned.append({ ResultKey.PATH: rel, ResultKey.ICON: icon, ResultKey.COLOR: color })
      continue
    if rewrite_file(note_path, icon = icon, color = color):
      touched.append(rel)

  # a dry run reports the plan and leaves the worktree untouched
  if args.dry_run:
    print(json.dumps({ ResultKey.OP: "reconcile", ResultKey.DRY_RUN: True, ResultKey.PREFIX: prefix,
                       ResultKey.PLANNED: planned }, ensure_ascii = True))
    return EXIT_OK

  # emit the machine-readable result record for the caller
  print(json.dumps({ ResultKey.OP: "reconcile", ResultKey.PREFIX: prefix,
                     ResultKey.TOUCHED_COUNT: len(touched) }, ensure_ascii = True))
  return EXIT_OK


def cmd_reconcile_plugin(args: argparse.Namespace) -> int:
  """
  Reconcile icons under a single plugin's sub-tree and report every path rewritten.

  Used by the pre-commit pipeline after a `plugin.json` bump: the version delta flips
  callbacks like `plugin-is-patch-bumped`, so every file under the plugin's subtree whose
  color depends on that callback (folder note, README) must repaint in the same commit.
  The full `reconcile` walk would do the same but at vault scope; this one is bounded to
  the touched plugin.

  Rewrites reach the working tree only; the index is never written to. The caller folds
  the reported paths into its own commit pathspec, which is what carries the repaint into
  the commit — the git index belongs to the operator, and staging into it here would leave
  entries behind that outlive the commit this ran for. A note under the subtree that no
  matcher claims keeps whatever icon keys it already carries.

  Guarantees:
    - Never stages or commits anything; every rewrite lands in the working tree only, and
      the caller MUST fold the reported `touched` paths into its own commit pathspec to
      land them.
    - A note under the plugin subtree that no icon rule claims keeps its existing `iconize_icon` /
      `iconize_color` keys; they are never stripped or rewritten.
    - A scaffolding template is never painted.
    - A note outside the declared paint roots is never read for matching and never rewritten.

  Args:
    args: Parsed CLI arguments carrying the target `plugin` name and optional `--vault`,
      `--icon-map`, and `--dry-run` flags.

  Returns:
    Process exit code; always OK in the current implementation.
  """
  vault = find_vault(args.vault)
  icon_map = _load_icon_map_or_inert(vault, args.icon_map)

  # guard: missing or incompatible icon-map → hook inert
  if icon_map is None or _preflight_incompatible(icon_map):
    return EXIT_OK
  prefix = f"plugins/claude/{args.plugin}"

  # Contract:
  # A note under the plugin subtree that no icon rule claims keeps its existing `iconize_icon` /
  # `iconize_color` keys exactly as they are; this command never strips or rewrites them, so
  # another plugin may own the icon keys of such a note.

  # Contract:
  # A scaffolding template is never painted: this command neither rewrites its icon keys nor
  # lets any rule claim it.

  # Contract:
  # A note outside the declared paint roots is never read for matching and never rewritten by
  # this command.

  # the accumulators the plugin-subtree walk fills
  touched: list[str] = []
  planned: list[dict] = []

  # repaint every note under the plugin subtree whose color depends on the bumped version
  for rel in walk_md_files(vault, prefix):
    resolved = _resolve_icon_pair(icon_map, vault, rel)

    # no rule claims this note — keep whatever icon keys another manager wrote
    if resolved is None:
      continue
    icon, color = resolved
    note_path = vault / rel

    # guard: skip targets that disappeared during the walk
    if not note_path.is_file():
      continue

    # a dry run accumulates the plan; a real run rewrites and records what changed
    if args.dry_run:
      if _is_repaint_needed(note_path, icon, color):
        planned.append({ ResultKey.PATH: rel, ResultKey.ICON: icon, ResultKey.COLOR: color })
      continue
    if rewrite_file(note_path, icon = icon, color = color):
      touched.append(rel)

  # a dry run reports the plan and leaves the worktree untouched
  if args.dry_run:
    print(json.dumps({ ResultKey.OP: "reconcile-plugin", ResultKey.PLUGIN: args.plugin, ResultKey.DRY_RUN: True,
                       ResultKey.PLANNED: planned }, ensure_ascii = True))
    return EXIT_OK

  # Contract:
  # This command never stages or commits anything; every rewrite lands in the working
  # tree only. The caller MUST fold the reported `touched` paths into its own commit
  # pathspec — the git index is left exactly as the caller had it.

  # emit the machine-readable result record for the pre-commit pipeline
  print(json.dumps({ ResultKey.OP: "reconcile-plugin", ResultKey.PLUGIN: args.plugin,
                     ResultKey.TOUCHED: touched }, ensure_ascii = True))
  return EXIT_OK


def _dirty_md_files(vault: Path) -> list[str]:
  """
  Return vault-relative POSIX paths of every dirty `.md` file in the vault.

  A file is dirty when `git status --porcelain` reports it as modified, added, deleted,
  untracked, or renamed/copied. For renames and copies both the old and new paths are
  returned so the caller can clean up the stale path-key in the old parent directory as
  well as emit the new one. Returns an empty list silently on any non-git vault or git
  failure, so a broken git state never blocks a `reconcile-dirty` run.

  Args:
    vault: Resolved vault root.

  Returns:
    Sorted list of vault-relative POSIX paths.
  """
  # `--no-optional-locks` skips the stat-cache refresh that `git status`
  # would otherwise write to `.git/index.lock`; without the flag it races
  # with concurrent manual git ops.
  status = subprocess.run(
    [ "git", "--no-optional-locks", "-C", str(vault),
      "status", "-z", "--porcelain=v1" ],
    capture_output = True, check = False)

  # guard: git failure → empty list (reconcile-dirty stays a safety net)
  if status.returncode != 0:
    return []
  paths: set[str] = set()

  # -z output: each record is `XY<space><path>` terminated by NUL. For R/C codes the
  # record is `XY<space><new>\x00<old>`, so the *following* record is the original
  # path (no preceding status bytes). We track whether the previous record was R/C.
  records = status.stdout.split(b"\x00")
  expect_origin = False
  for rec in records:
    if not rec:
      expect_origin = False
      continue
    if expect_origin:
      # record is the pre-rename/copy original path, no XY prefix.
      path_bytes = rec
      expect_origin = False
    else:
      # guard: malformed records shorter than "XY " + 1 path byte are skipped
      # waiver: inline numeric literal
      if len(rec) < 4:
        continue
      xy = rec[:2]
      path_bytes = rec[3:]
      if xy[:1] in (b"R", b"C") or xy[1:2] in (b"R", b"C"):
        expect_origin = True
    try:
      # waiver: stdlib encoding-mode idiom
      path = path_bytes.decode("utf-8")
    except UnicodeDecodeError:
      # skip records whose path is not valid UTF-8
      continue

    # guard: only markdown files participate
    # waiver: filesystem path idiom (.md)
    if not path.endswith(".md"):
      continue
    parts = PurePosixPath(path).parts

    # guard: drop paths inside excluded top-level directories
    if parts and parts[0] in _EXCLUDED_DIRS:
      continue
    paths.add(path)
  return sorted(paths)


def cmd_reconcile_dirty(args: argparse.Namespace) -> int:
  """
  Reconcile icons across every directory containing a dirty `.md` file.

  Repaints every note in each directory, nested ones included, that holds a dirty markdown
  file in the vault. Invoked directly by the operator; no hook drives it. A note no
  matcher claims keeps whatever icon keys it already carries. Stays inert when the icon-map
  is missing or incompatible and is a no-op when no dirty files exist.

  Guarantees:
    - A note that no icon rule claims keeps its existing `iconize_icon` / `iconize_color` keys; they are never
      stripped or rewritten.
    - A scaffolding template is never painted.
    - A note outside the declared paint roots is never read for matching and never rewritten.

  Args:
    args: Parsed CLI arguments carrying optional `--vault`, `--icon-map`, and `--dry-run`
      flags.

  Returns:
    Process exit code; always OK in the current implementation.
  """
  vault = find_vault(args.vault)
  icon_map = _load_icon_map_or_inert(vault, args.icon_map)

  # guard: missing or incompatible icon-map → hook inert
  if icon_map is None or _preflight_incompatible(icon_map):
    return EXIT_OK

  # dirty notes are the only place icons can have gone stale since the last turn
  paths = _dirty_md_files(vault)

  # guard: no dirty markdown files → silent no-op
  if not paths:
    return EXIT_OK

  # Domain(obsidian.icon-repaint):
  # # A note's own look can depend on which of its siblings exist
  # Some rules decide a note's icon by comparing its name against the directory that holds it — for
  # instance recognizing a note as speaking for its own folder. Renaming or deleting one note in a
  # directory can therefore change what a sibling note is entitled to, even though the sibling's own
  # content and frontmatter never changed. Repainting only the note that changed would miss that ripple,
  # so a repaint driven by what changed treats the whole containing directory as the unit that might now
  # need a different look, not the single file git reports as dirty. The unit is the directory together
  # with everything nested below it, so a changed note at the top of the vault puts the entire vault up
  # for repainting.

  # Contract:
  # A note that no icon rule claims keeps its existing `iconize_icon` / `iconize_color` keys
  # exactly as they are; this command never strips or rewrites them, so another plugin may own
  # the icon keys of such a note.

  # Contract:
  # A scaffolding template is never painted: this command neither rewrites its icon keys nor
  # lets any rule claim it.

  # Contract:
  # A note outside the declared paint roots is never read for matching and never rewritten by
  # this command.

  # a sibling note's rename or deletion shifts colors across its whole directory, so reconcile by parent dir
  prefixes = sorted({ "/".join(PurePosixPath(p).parts[:-1]) for p in paths })

  # the accumulators the per-prefix walks fill
  touched: list[str] = []
  planned: list[dict] = []

  # recompute the icon for every note in each affected directory and rewrite its frontmatter
  for prefix in prefixes:
    for rel in walk_md_files(vault, prefix or None):
      resolved = _resolve_icon_pair(icon_map, vault, rel)

      # no rule claims this note — keep whatever icon keys another manager wrote
      if resolved is None:
        continue
      icon, color = resolved
      note_path = vault / rel

      # a dry run accumulates the plan; a real run rewrites and records what changed
      if args.dry_run:
        if _is_repaint_needed(note_path, icon, color):
          planned.append({ ResultKey.PATH: rel, ResultKey.ICON: icon, ResultKey.COLOR: color })
        continue
      if rewrite_file(note_path, icon = icon, color = color):
        touched.append(rel)

  # a dry run reports the plan and leaves the worktree untouched
  if args.dry_run:
    print(json.dumps({ ResultKey.OP: "reconcile-dirty", ResultKey.DRY_RUN: True,
                       ResultKey.PREFIXES: prefixes, ResultKey.PLANNED: planned },
                     ensure_ascii = True))
    return EXIT_OK

  # emit the machine-readable result record for the caller
  print(json.dumps({ ResultKey.OP: "reconcile-dirty", ResultKey.PREFIXES: prefixes,
                     ResultKey.TOUCHED_COUNT: len(touched) }, ensure_ascii = True))
  return EXIT_OK


def parse_item_sha(item: str | None) -> str | None:
  """
  Read the commit sha out of the value the driving routine handed this run.

  Lets the same subcommand run identically whether a git-watch routine drives it or an
  operator types the sha directly from a shell.

  Args:
    item: The raw argument value passed to the subcommand — a JSON envelope from a
      git-watch routine, a bare sha typed by hand, or None when the caller passed nothing.

  Returns:
    The commit sha, or None when the value carries none.
  """
  # guard: nothing passed — the caller named no commit
  if not item:
    return None
  stripped = item.strip()

  # a bare sha is the hand-run shape, anything else is the JSON envelope
  if not stripped.startswith("{"):
    return stripped or None
  try:
    payload = json.loads(stripped)
  except json.JSONDecodeError:
    return None
  # waiver: the git-watch item vocabulary, owned by lazycortex-core's routine schema
  sha = payload.get("sha")
  return sha if isinstance(sha, str) and sha else None


def _commit_notes(vault: Path, rels: list[str]) -> str | None:
  """
  Commit the named notes under the icon-repaint subject as the repaint bot, leaving the rest of the tree alone.

  The commit carries the repaint bot identity and trailer, so sibling coordinators treat it as
  system-authored rather than as an operator edit.

  Notes:
    - No-op on an empty list; nothing is staged or committed.

  Args:
    vault: Resolved vault root.
    rels: Vault-relative POSIX paths of tracked notes to commit, each taken literally and never as a glob.

  Returns:
    None when the notes are committed or the list was empty; a one-line reason when git
    refused, so the caller can surface the repaint it failed to land.
  """

  # Domain(obsidian.icon-repaint):
  # # A repaint commit carries its own identity so it is never mistaken for an edit
  # Every commit an automated repaint produces is authored under a name and address reserved for this
  # automation, never the operator's own identity, and its message carries a fixed trailer line naming
  # the routine that made it. Sibling automations that watch commit history rely on this identity to
  # recognize a repaint as system-authored and skip waking themselves over it — without it, every repaint
  # would read as an ordinary operator edit and re-trigger whatever else is watching the vault.

  # guard: an empty pathspec would make git snapshot the whole index — the operator's parked work
  if not rels:
    return None

  # an explicit pathspec keeps whatever else the operator has in flight out of this commit; each path is
  # taken literally, so a name carrying glob characters never pulls a sibling into the bot commit;
  # `core.hooksPath=/dev/null` keeps the consumer's own git hooks from re-entering this worker
  literal = [ f"{_LITERAL_PATHSPEC}{rel}" for rel in rels ]

  # the pathspec takes the notes from the working tree, so nothing is staged first and a refused commit leaves the
  # index as it was; the same pathspec keeps a concurrently-parked index out of the snapshot;
  # the bot identity + trailer make the commit recognisable as system-authored to the
  # review / specs coordinators, so a repaint never fires their operator-edit wake
  committed = subprocess.run(
    [ "git", "-C", str(vault), "-c", "core.hooksPath=/dev/null",
      "-c", f"user.name={BOT_NAME}", "-c", f"user.email={BOT_EMAIL}",
      "commit", "-m", f"{ICON_COMMIT_SUBJECT}\n\n{ICON_COMMIT_TRAILER}", "--", *literal ],
    capture_output = True, text = True, check = False, encoding = "utf-8",
    # waiver: stdlib decode-error mode, not a domain constant
    errors = "replace")

  # guard: the repaint stayed uncommitted, which is exactly the dirty tree this run exists to avoid
  if committed.returncode != 0:
    return " ".join(committed.stderr.split()) or "git commit failed"
  return None


def _commit_range_paths(vault: Path, sha: str) -> list[str]:
  """
  Return the vault-relative paths a commit touched, whatever their file type.

  Args:
    vault: Resolved vault root.
    sha: The commit whose changed paths are returned.

  Returns:
    Sorted vault-relative POSIX paths, each spelled exactly as the file system spells it (undecodable
    bytes as surrogate escapes), never quoted. Empty on any git failure — the routine is a repaint
    pass, never a blocker.
  """
  # NUL-separated raw names, captured as bytes: a quoted or re-encoded name would point at no folder
  proc = subprocess.run(
    [ "git", "--no-optional-locks", "-C", str(vault),
      "diff-tree", "--no-commit-id", "--name-only", "-z", "-r", "-m", "--root", sha ],
    capture_output = True, check = False)

  # guard: git failure — nothing to repaint from
  if proc.returncode != 0:
    return []
  return sorted({ os.fsdecode(name) for name in proc.stdout.split(b"\0") if name })


def _has_diverged_from_head(vault: Path, rel: str) -> bool:
  """
  Report whether a note's working copy differs from the revision recorded in HEAD.

  Args:
    vault: Resolved vault root.
    rel: Vault-relative POSIX path of the note.

  Returns:
    True when the working copy carries content HEAD does not, including a note git does
    not track yet, and on any git failure, so a broken probe never passes a repainted note for clean.
  """
  # the note is asked about literally, and its listing is read as bytes: only its emptiness matters
  proc = subprocess.run(
    [ "git", "--no-optional-locks", "-C", str(vault), "status", "--porcelain=v1", "-z", "--",
      f"{_LITERAL_PATHSPEC}{rel}" ],
    capture_output = True, check = False)

  # a failed probe proves nothing, so the note counts as diverged
  return proc.returncode != 0 or bool(proc.stdout.strip(b"\0"))


# opt: a vault never moves inside its checkout during one run, so its place is looked up once per process
@functools.cache
def _find_git_prefix(vault: Path) -> bytes | None:
  """
  Find where in its repository a vault sits.

  Args:
    vault: Resolved vault root.

  Returns:
    The vault's path from the repository root with a trailing slash, empty at the root itself; None on git failure.
  """
  proc = subprocess.run([ "git", "--no-optional-locks", "-C", str(vault), "rev-parse", "--show-prefix" ],
                        capture_output = True, check = False)
  return proc.stdout.rstrip(b"\n") if proc.returncode == 0 else None


def _match_listed(rels: list[str], listed: list[bytes], prefix: bytes) -> set[str] | None:
  """
  Find which of the asked notes git listed.

  Args:
    rels: Vault-relative POSIX paths git was asked about.
    listed: The raw names git answered with, each starting at the repository root.
    prefix: The vault's path from the repository root, as git spells it.

  Returns:
    The listed notes; None when a listed name cannot be told to be one of the asked notes, or two asked notes cannot
    be told apart by name.
  """
  # git may spell a name in another Unicode form than the file system does
  asked = { _composed(rel): rel for rel in rels }
  found: set[str] = set()
  for name in listed:
    rel = asked.get(_composed(os.fsdecode(name.removeprefix(prefix)))) if name.startswith(prefix) else None
    if rel is None:
      return None
    found.add(rel)

  # two asked spellings of one name cannot be told apart by it
  return found if len(asked) == len(rels) else None


def _find_diverged(vault: Path, rels: list[str]) -> list[str]:
  """
  Find the notes whose working copy or index entry differs from HEAD.

  Args:
    vault: Resolved vault root.
    rels: Vault-relative POSIX paths of the notes, each once.

  Returns:
    The diverged notes in the given order, a note git does not track among them; a note git cannot be asked about
    counts as diverged.
  """
  # guard: an empty pathspec would ask about the whole tree
  if not rels:
    return []

  # one question for all the notes; renames stay off, so every record is a state and one name
  prefix = _find_git_prefix(vault)
  proc = subprocess.run(
    [ "git", "--no-optional-locks", "-C", str(vault), "-c", "status.renames=false", "-c", "diff.renames=false",
      "status", "--porcelain=v1", "-z", "--untracked-files=all", "--",
      *( f"{_LITERAL_PATHSPEC}{rel}" for rel in rels ) ],
    capture_output = True, check = False)
  if proc.returncode == 0 and prefix is not None:
    # a record is two state letters, a space and the name
    found = _match_listed(rels, [ record[3:] for record in proc.stdout.split(b"\0") if record ], prefix)
    if found is not None:
      return [ rel for rel in rels if rel in found ]

  # an answer that cannot be matched to the notes is replaced by one question per note
  return [ rel for rel in rels if _has_diverged_from_head(vault, rel) ]


def _read_recorded(vault: Path, rels: list[str]) -> dict[str, tuple[bytes, bytes] | None]:
  """
  Read what HEAD and the index hold for each of the notes.

  Args:
    vault: Resolved vault root.
    rels: Vault-relative POSIX paths of the notes.

  Returns:
    The HEAD bytes and the index bytes per note; None for a note one of them does not hold, and on git failure.
  """
  # one exchange answers for all the notes; a name with a line break does not fit it
  sides: dict[str, tuple[bytes, bytes] | None] = {}
  askable = [ rel for rel in rels if "\n" not in rel ]
  wanted = [ os.fsencode(f"{revision}:./{rel}") for rel in askable for revision in ( "HEAD", "" ) ]
  proc = subprocess.run([ "git", "--no-optional-locks", "-C", str(vault), "cat-file", "--batch" ],
                        input = b"".join(name + b"\n" for name in wanted), capture_output = True, check = False)

  # every answer is a header line, followed by the content and a line break when the object is there
  blobs: list[bytes | None] = []
  at = 0
  for _ in wanted if proc.returncode == 0 else ():
    end = proc.stdout.index(b"\n", at)
    header, at = proc.stdout[at:end], end + 1
    if header.endswith(b" missing"):
      blobs.append(None)
      continue
    kind, size = header.split()[1:]
    blobs.append(proc.stdout[at:at + int(size)] if kind == b"blob" else None)
    at += int(size) + 1

  # each note's two answers stand side by side
  for rel, head, index in zip(askable, blobs[::2], blobs[1::2], strict = False):
    if head is not None and index is not None:
      sides[rel] = ( head, index )

  # git matches the Unicode form of a name given as an argument but not of one read from the exchange, so a note
  # without an answer is asked about on its own
  return { rel: sides.get(rel) or _read_recorded_alone(vault, rel) for rel in rels }


def _read_recorded_alone(vault: Path, rel: str) -> tuple[bytes, bytes] | None:
  """
  Read what HEAD and the index hold for one note.

  Args:
    vault: Resolved vault root.
    rel: Vault-relative POSIX path of the note.

  Returns:
    The HEAD bytes and the index bytes; None when one of them does not hold the note, and on git failure.
  """
  sides: list[bytes] = []
  for revision in ( "HEAD", "" ):
    shown = subprocess.run(
      [ "git", "--no-optional-locks", "-C", str(vault), "show", f"{revision}:./{rel}" ],
      capture_output = True, check = False)

    # guard: one missing side is enough, the note cannot be compared
    if shown.returncode != 0:
      return None
    sides.append(shown.stdout)
  return sides[0], sides[1]


def _has_non_icon_divergence(vault: Path, rel: str, recorded: tuple[bytes, bytes] | None) -> bool:
  """
  Report whether a note's divergence from HEAD reaches past what a repaint writes.

  Args:
    vault: Resolved vault root.
    rel: Vault-relative POSIX path of the note.
    recorded: The bytes HEAD and the index hold for the note, or None when they could not be read.

  Returns:
    True when HEAD or the index does not hold the note, when git fails, when either side is not UTF-8 text (it cannot
    be judged, so it counts as foreign), or when the two sides, or the index, differ in anything besides the
    `iconize_icon` / `iconize_color` keys and a frontmatter fence that holds nothing else; False otherwise.
  """
  # guard: git failure, or a note HEAD or the index does not hold — someone else's in-flight file, never swept
  if recorded is None:
    return True

  # a side that is not UTF-8 text cannot be judged: it counts as foreign content, so this one note stays out of
  # the commit and the walk goes on
  try:
    head, index = ( strip_icon_keys(side.decode("utf-8")) for side in recorded )
    work = strip_icon_keys((vault / rel).read_bytes().decode("utf-8"))
  except (OSError, UnicodeDecodeError):
    return True

  # guard: the index carries someone's staged work, which the commit would sweep or lose
  if index != head:
    return True

  # without the icon keys the note reads as in HEAD, so a repaint accounts for the whole difference
  if work == head:
    return False

  # a checkout that converts line endings holds other bytes than HEAD, so the note is compared as git would store it
  stored = subprocess.run(
    [ "git", "--no-optional-locks", "-C", str(vault), "hash-object", "--stdin", "--path", rel ],
    input = work.encode("utf-8"), capture_output = True, check = False)
  in_head = subprocess.run(
    [ "git", "--no-optional-locks", "-C", str(vault), "hash-object", "--stdin", "--no-filters" ],
    input = head.encode("utf-8"), capture_output = True, check = False)
  return stored.returncode != 0 or in_head.returncode != 0 or stored.stdout != in_head.stdout


def _find_reading_as_head(vault: Path, rels: list[str]) -> list[str]:
  """
  Find the notes whose working copy already holds what HEAD records, whatever the index says.

  Args:
    vault: Resolved vault root.
    rels: Vault-relative POSIX paths of the notes, each once.

  Returns:
    The notes with nothing to commit, in the given order; none when git fails or its answer cannot be matched to the
    notes.
  """
  # guard: an empty pathspec would ask about the whole tree
  if not rels:
    return []
  prefix = _find_git_prefix(vault)
  proc = subprocess.run(
    [ "git", "--no-optional-locks", "-C", str(vault), "-c", "diff.relative=false", "diff", "--no-renames",
      "--name-only", "-z", "HEAD", "--", *( f"{_LITERAL_PATHSPEC}{rel}" for rel in rels ) ],
    capture_output = True, check = False)

  # an answer that cannot be matched to the notes proves none of them unchanged
  differing = (_match_listed(rels, [ name for name in proc.stdout.split(b"\0") if name ], prefix)
               if proc.returncode == 0 and prefix is not None else None)
  return [] if differing is None else [ rel for rel in rels if rel not in differing ]


def _settle_index(vault: Path, rels: list[str]) -> str | None:
  """
  Clear the staged icon drift of notes whose working copy already reads as HEAD.

  Such a note has nothing to commit, yet its stale index entry alone would keep the tree dirty.

  Args:
    vault: Resolved vault root.
    rels: Vault-relative POSIX paths of the notes, each taken literally and never as a glob.

  Returns:
    None when nothing of the notes is staged any more or the list was empty; a one-line reason when git refused.
  """
  # guard: an empty pathspec names no note to settle
  if not rels:
    return None

  # HEAD's own entries are put into the index without reading the working copy, so an edit saved meanwhile is never
  # staged
  cleared = subprocess.run(
    [ "git", "-C", str(vault), "reset", "-q", "HEAD", "--", *( f"{_LITERAL_PATHSPEC}{rel}" for rel in rels ) ],
    capture_output = True, text = True, check = False, encoding = "utf-8",
    # waiver: stdlib decode-error mode, not a domain constant
    errors = "replace")
  return None if cleared.returncode == 0 else " ".join(cleared.stderr.split()) or "git reset failed"


def _resolve_landing(vault: Path, icon_map: dict, rel: str) -> str | None:
  """
  Name the note a repaint of the given path writes to.

  Args:
    vault: Resolved vault root.
    icon_map: Composed icon-map dict.
    rel: Vault-relative POSIX path of the note.

  Returns:
    The path itself for an ordinary note; for a symlink, the vault-relative path of the file it leads to. None when
    that file must not be painted: it lies outside the vault or in a directory never painted, is a template, or is
    outside the paint roots.
  """
  # guard: an ordinary note is written where it stands
  if not (vault / rel).is_symlink():
    return rel

  # a link leading out of the vault names a file this vault's repaint commit cannot carry
  try:
    landing = (vault / rel).resolve().relative_to(vault.resolve()).as_posix()
  except ValueError:
    return None
  hidden = any(part in _EXCLUDED_DIRS for part in PurePosixPath(landing).parts)
  return None if hidden or is_template_path(landing) or not _is_in_paint_roots(icon_map, landing) else landing


def _take_back_repaint(vault: Path, held: dict[str, tuple[bytes, bytes]]) -> tuple[list[str], list[str]]:
  """
  Put back the notes a run repainted but could not commit.

  Notes:
    - A note someone changed since the repaint keeps its present text.

  Args:
    vault: Resolved vault root.
    held: The notes to put back by vault-relative path, each with its bytes before and after the repaint.

  Returns:
    The paths put back, and the paths whose earlier text could not be written.
  """
  restored: list[str] = []
  stranded: list[str] = []
  for rel, (original, written) in held.items():
    try:
      if restore_file(vault / rel, written = written, original = original):
        restored.append(rel)
    except OSError as error:
      sys.stderr.write(f"iconize_sync: {rel}: {type(error).__name__}: {error}\n")
      stranded.append(rel)
  return restored, stranded


def _composed(name: str) -> str:
  """
  Return a file name or path in composed Unicode, the one spelling incident keys and comparisons use.

  Args:
    name: The name as git or the file system spells it.

  Returns:
    The composed spelling.
  """
  # waiver: stdlib Unicode-form idiom
  return unicodedata.normalize("NFC", name)


def _is_note_present(vault: Path, rel: str) -> bool:
  """
  Report whether a note exists under exactly the given spelling of its path.

  Args:
    vault: Resolved vault root.
    rel: Vault-relative POSIX path of the note.

  Returns:
    True when every part of the path is listed as spelled, so a rename that changed only letter case counts as the
    old note being gone even on a case-insensitive disk. Composed and decomposed Unicode count as one spelling.
  """
  folder = vault
  for part in PurePosixPath(rel).parts:
    # a folder that is missing or not a folder holds no such note
    try:
      # the listing may hold a decomposed name where the path carries the composed one
      spelled = next(( name for name in os.listdir(folder) if _composed(name) == _composed(part) ), None)
    except OSError:
      return False

    # guard: nothing is listed under this name in either Unicode form
    if spelled is None:
      return False

    # the listed spelling leads on, because a file system may tell the two forms apart
    folder = folder / spelled
  return True


def _close_note_incidents(vault: Path, settled: set[str]) -> None:
  """
  Close the incidents of the notes whose repaint went through or can no longer happen.

  Args:
    vault: Resolved vault root.
    settled: Vault-relative paths of the notes this run processed without a failure.
  """
  repo = _find_repo_root(vault)
  landed = { _composed(rel) for rel in settled }

  # a note that is gone, or that became a template, is never repainted again, so nothing else would close it
  for incident in obsidian_error_report.list_marked(repo, IncidentKey.NOTE_PREFIX):
    rel = incident.removeprefix(IncidentKey.NOTE_PREFIX)
    if rel in landed or is_template_path(rel) or not _is_note_present(vault, rel):
      obsidian_error_report.resolve_marked(repo, incident)


def _read_deadline() -> float | None:
  """
  Read until when a commit-triggered repaint may go on starting notes.

  Returns:
    The monotonic time half of the runtime's timeout from now, or None when the runtime names no usable timeout.
  """
  # guard: a timeout that is absent or no number sets no limit
  try:
    timeout = float(os.environ.get(_ROUTINE_TIMEOUT_ENV, ""))
  except ValueError:
    return None
  return time.monotonic() + timeout * _BUDGET_SHARE if timeout > 0 else None


def _is_own_commit(vault: Path, sha: str) -> bool:
  """
  Report whether a commit was made by a commit-triggered repaint.

  Args:
    vault: Resolved vault root.
    sha: The commit.

  Returns:
    True when the repaint bot committed it; False on git failure, and for its commit amended by someone else.
  """
  proc = subprocess.run([ "git", "--no-optional-locks", "-C", str(vault), "log", "-1", "--format=%ce", sha, "--" ],
                        capture_output = True, check = False)
  return proc.returncode == 0 and proc.stdout.strip() == BOT_EMAIL.encode()


def _digest_rules(icon_map: dict) -> str:
  """
  Digest the icon rules in force, so notes painted by other rules are told apart.

  Args:
    icon_map: Composed icon-map dict.

  Returns:
    The digest.
  """
  # waiver: a value JSON does not know, such as a plugin path, is digested as its text
  return hashlib.sha256(json.dumps(icon_map, sort_keys = True, default = str).encode()).hexdigest()


class _CommitRepaint:
  """
  One commit-triggered repaint: what its parts wrote, committed, put back and could not do.

  Attributes:
    touched_count: Number of notes rewritten and not put back.
    committed_count: Number of notes committed.
    restored: Vault-relative paths of the notes put back.
    stranded: Vault-relative paths of the notes that could not be put back.
    unpainted: Vault-relative paths of the notes that could not be repainted.
    failure: Why a commit was refused, or None.
    unsettled: Why a stale index entry could not be cleared, or None.
  """

  def __init__(self, vault: Path, icon_map: dict, progress: RepaintProgress):
    """
    Start with nothing done.

    Args:
      vault: Resolved vault root.
      icon_map: Composed icon-map dict.
      progress: The memory of this commit's repaint.
    """
    self._vault = vault
    self._icon_map = icon_map
    self._progress = progress
    # how many notes were rewritten and not put back, and how many were committed
    self.touched_count = 0
    self.committed_count = 0
    # the notes put back, the notes that could not be, and the notes that could not be repainted
    self.restored: list[str] = []
    self.stranded: list[str] = []
    self.unpainted: list[str] = []
    # why a commit was refused, and why a stale index entry could not be cleared
    self.failure: str | None = None
    self.unsettled: str | None = None

  def run(self, leftovers: list[str], rels: list[str], deadline: float | None) -> int:
    """
    Repaint the notes part by part until all are handled, the time is up or a commit is refused.

    Notes:
      - Rewrites and commits notes, updates the progress memory and reports incidents.
      - A callback that ran past its time is not waited for again during the call.

    Args:
      leftovers: Vault-relative POSIX paths of the notes a cut-off run was writing; they go first.
      rels: Vault-relative POSIX paths of the commit's own notes.
      deadline: The monotonic time from which no note but the first is started, or None for no limit.

    Returns:
      How many of the notes were not handled.

    Raises:
      WorkerTerminated: When a SIGTERM stopped the run; every part begun is landed or not written at all.
    """
    # waiver: a genuine module-level rebind — the callback engine reads the running repaint's session from here
    global _ACTIVE_CB_SESSION  # noqa: PLW0603  # pylint: disable=global-statement
    handled = 0
    rels = list(dict.fromkeys([ *leftovers, *rels ]))
    with CallbackSession(self._vault) as session:
      _ACTIVE_CB_SESSION = session
      try:
        while handled < len(rels) and not self.failure:
          # the part's icons are decided first, while nothing of it is written and a stop costs nothing
          part: list[tuple[str, str | None, tuple[str | None, str | None] | None]] = []
          has_time = True
          for rel in rels[handled:handled + _PART_SIZE]:
            # guard: too little time is left to start another note; the first one is always attempted
            has_time = deadline is None or handled + len(part) == 0 or time.monotonic() < deadline
            if not has_time:
              break
            part.append(self._resolve(rel))

          # guard: the time was up before the part's first note
          if not part:
            break

          # the part is written, committed and reported as one step no termination comes between; what a cut-off run
          # wrote is landed even when its icon cannot be decided now
          with TerminationHold.hold():
            self._report(self._land([ entry for entry in part
                                      if entry[0] not in self.unpainted or entry[0] in leftovers ], leftovers))
          handled += len(part)

          # guard: what was resolved is landed, and the rest waits for the next run
          if not has_time:
            break
      finally:
        _ACTIVE_CB_SESSION = None
    return len(rels) - handled

  def _resolve(self, rel: str) -> tuple[str, str | None, tuple[str | None, str | None] | None]:
    """
    Decide a note's icon without writing anything.

    Args:
      rel: Vault-relative POSIX path of the note.

    Returns:
      The note, the file its repaint is written to and its icon and colour; both None when the note is not repainted.
      A note that could not be judged is also listed among the unpainted ones.
    """
    # the per-note boundary — a note that raises is reported and the run goes on with the others
    try:
      resolved = _resolve_icon_pair(self._icon_map, self._vault, rel)
      landing = _resolve_landing(self._vault, self._icon_map, rel) if resolved is not None else None
    # waiver: the per-note boundary catches every failure type on purpose — no single note may stop the others
    except Exception as error:  # pylint: disable=broad-exception-caught
      self._drop(rel, error)
      return rel, None, None
    return rel, landing, resolved if landing is not None else None

  def _drop(self, rel: str, error: Exception) -> None:
    """
    Name a note that could not be repainted.

    Args:
      rel: Vault-relative POSIX path of the note.
      error: What went wrong with it.
    """
    sys.stderr.write(f"iconize_sync: {rel}: {type(error).__name__}: {error}\n")
    self.unpainted.append(rel)

  def _write(self, part: list[tuple[str, str | None, tuple[str | None, str | None] | None]],
             leftovers: list[str]) -> tuple[list[str], dict[str, tuple[bytes, bytes]]]:
    """
    Write the decided icons of one part.

    Notes:
      - Remembers the notes about to be rewritten before the first write.
      - A note that cannot be written is listed among the unpainted ones.

    Args:
      part: The notes with the file each is written to and its icon and colour.
      leftovers: Vault-relative POSIX paths of the notes a cut-off run was writing.

    Returns:
      The paths to judge for the commit, and per written file its bytes before and after.
    """
    # what is about to be written is remembered first, so a run killed before the commit is finished by a later one
    if writing := [ landing for rel, landing, pair in part
                    if landing is not None and pair is not None and self._is_due(rel, pair) ]:
      self._progress.begin(writing)

    # an unclaimed note is not rewritten but stays in the commit sweep — divergence from HEAD, not this run's
    # rewrites, decides the commit set
    seen: list[str] = []
    written: dict[str, tuple[bytes, bytes]] = {}
    for rel, landing, pair in part:
      try:
        if landing is not None and pair is not None:
          note_path = self._vault / rel
          icon, color = pair
          before = note_path.read_bytes()
          if rewrite_file(note_path, icon = icon, color = color):
            # both texts are kept, so a repaint that cannot be committed is taken back exactly; a file written
            # twice goes back to the text before the first write, unless someone changed it in between
            painted = rewrite_frontmatter(before.decode("utf-8"), icon = icon, color = color)
            first = written.get(landing)
            original = first[0] if first is not None and first[1] == before else before
            written[landing] = ( original, painted.encode("utf-8") )
      # waiver: the per-note boundary catches every failure type on purpose — a note that is not
      # UTF-8 text raises from the rewriter, and no single note may strand the others uncommitted
      except Exception as error:  # pylint: disable=broad-exception-caught
        self._drop(rel, error)

        # guard: a note that kept its text has nothing of this run to land, unless a cut-off run wrote it
        if rel not in leftovers:
          continue

      # a file painted through a link is judged and committed under its own path
      seen.append(rel)
      if landing is not None and landing != rel:
        seen.append(landing)
    return list(dict.fromkeys(seen)), written

  def _is_due(self, rel: str, pair: tuple[str | None, str | None]) -> bool:
    """
    Report whether a note would be rewritten.

    Args:
      rel: Vault-relative POSIX path of the note.
      pair: Its icon and colour.

    Returns:
      True when the note carries other icon keys, or cannot be read.
    """
    try:
      return _is_repaint_needed(self._vault / rel, *pair)
    # waiver: a note that cannot be read is met again by the write, which names it
    except (OSError, ValueError):
      return True

  def _land(self, part: list[tuple[str, str | None, tuple[str | None, str | None] | None]],
            leftovers: list[str]) -> dict[str, str]:
    """
    Land the icon-only changes of one part in a commit of their own.

    A repainted note that cannot be committed gets its earlier text back.

    Notes:
      - Updates the run's counts, note lists and failure reasons, and the progress memory.
      - Closes the incidents of the notes that went through.

    Args:
      part: The notes with the file each is written to and its icon and colour.
      leftovers: Vault-relative POSIX paths of the notes a cut-off run was writing.

    Returns:
      The reason per repainted note that could not be committed.
    """
    seen, written = self._write(part, leftovers)

    # notes whose working copy no longer matches HEAD are the ones to land — but only while the whole divergence is
    # icon lines: any other changed line is someone's work in flight and must never ride a bot commit
    diverged = _find_diverged(self._vault, seen)
    recorded = _read_recorded(self._vault, diverged)
    foreign = { rel for rel in diverged if _has_non_icon_divergence(self._vault, rel, recorded[rel]) }
    pending = [ rel for rel in diverged if rel not in foreign ]

    # a note that reads as HEAD again diverges in the index alone, so it has nothing to commit
    index_only = _find_reading_as_head(self._vault, pending)
    drifted = [ rel for rel in pending if rel not in index_only ]

    # the icon-only drift lands in one bot-authored commit; a refused one leaves the index as it was
    self.failure = _commit_notes(self._vault, drifted)

    # a git that ended badly after it moved HEAD did commit the notes, and may have left their index entries stale
    landed = _find_reading_as_head(self._vault, drifted) if self.failure else drifted
    if self.failure:
      pending = [ rel for rel in pending if rel not in landed ]
      if len(landed) == len(drifted):
        self.failure = None
      index_only = landed if self.failure else [ *index_only, *landed ]
    self.committed_count += len(landed)
    self.unsettled = _settle_index(self._vault, index_only) or self.unsettled

    # a note repainted but not committed gets its earlier text back, so the part leaves no dirty tree
    reasons = { rel: REPAINT_FOREIGN for rel in written if rel in foreign }
    if self.failure:
      reasons.update({ rel: self.failure for rel in pending if rel in written })
    restored, stranded = _take_back_repaint(self._vault, { rel: written[rel] for rel in reasons })
    self.restored.extend(restored)
    self.stranded.extend(stranded)
    self.touched_count += len(written) - len(restored)

    # a refused commit settles none of the notes it carried, and a note without a decided icon is asked about again
    refused = set(pending) if self.failure else set()
    unsettled = { *reasons, *refused, *self.unpainted }

    # a cut-off run's note still uncommitted, or one that could not be put back, stays remembered as being written
    open_writes = { *( rel for rel in refused if rel not in written or rel in leftovers ), *stranded }
    settled = [ rel for rel in seen if rel not in unsettled ]

    # a note that could not be written is over as well, or every later run would take it up again
    handled = { *seen, *( name for rel, landing, _ in part for name in ( rel, landing ) if name is not None ) }
    self._progress.settle(settled, handled - open_writes)

    # an incident closes only for a note this very run brought through
    _close_note_incidents(self._vault, set(settled))
    return reasons

  def _report(self, refusals: dict[str, str]) -> None:
    """
    Open an incident per note that could not be committed.

    Args:
      refusals: The reason per repainted note that could not be committed.
    """
    repo = _find_repo_root(self._vault)

    # one incident per note, so each closes on its own once that note's repaint lands
    for rel, reason in refusals.items():
      obsidian_error_report.report_marked_warning(repo, cause = PluginErrorCause.REPAINT_NOT_COMMITTED,
                                                  incident = IncidentKey.NOTE_PREFIX + _composed(rel),
                                                  detail = f"{rel}: {reason}")


def _collect_notes(vault: Path, prefixes: list[str]) -> list[str]:
  """
  Collect the notes of the given directories and everything below them.

  Args:
    vault: Resolved vault root.
    prefixes: Vault-relative directories; an empty one is the vault root.

  Returns:
    Vault-relative POSIX paths, a note reached through several directories once.
  """
  return list(dict.fromkeys(rel for prefix in prefixes for rel in walk_md_files(vault, prefix or None)))


def _collect_leftovers(vault: Path, progress: RepaintProgress) -> list[str]:
  """
  Collect the notes a killed run was writing, clearing the temp files it left beside them.

  Notes:
    - Removes those temp files, and old progress files with them.

  Args:
    vault: Resolved vault root.
    progress: The memory of this commit's repaint.

  Returns:
    Vault-relative POSIX paths of the notes that still exist and are not templates.
  """
  found: list[str] = []
  for rel in progress.collect_leftovers():
    remove_stray_temps(vault / rel)
    if (vault / rel).is_file() and not is_template_path(rel):
      found.append(rel)
  return found


def _plan_commit_repaint(vault: Path, icon_map: dict, prefixes: list[str]) -> int:
  """
  Print what a commit-triggered repaint would write, changing nothing.

  Args:
    vault: Resolved vault root.
    icon_map: Composed icon-map dict.
    prefixes: Vault-relative directories the commit touched.

  Returns:
    `EXIT_OK`, or `EXIT_VALIDATION` when a note could not be judged; the plan's `error` then names it.
  """
  planned: list[dict] = []
  unjudged: list[str] = []
  for rel in _collect_notes(vault, prefixes):
    try:
      resolved = _resolve_icon_pair(icon_map, vault, rel)

      # only a claimed note reaches the plan — unclaimed ones will not be rewritten
      if (resolved is not None and _resolve_landing(vault, icon_map, rel) is not None
          and _is_repaint_needed(vault / rel, *resolved)):
        planned.append({ ResultKey.PATH: rel, ResultKey.ICON: resolved[0], ResultKey.COLOR: resolved[1] })
    # waiver: the per-note boundary catches every failure type on purpose, as the real run does
    except Exception as error:  # pylint: disable=broad-exception-caught
      sys.stderr.write(f"iconize_sync: {rel}: {type(error).__name__}: {error}\n")
      unjudged.append(rel)

  # a note that could not be judged makes the plan incomplete — it says so and the run fails
  plan = { ResultKey.OP: "reconcile-commit", ResultKey.DRY_RUN: True,
           ResultKey.PREFIXES: prefixes, ResultKey.PLANNED: planned }
  if unjudged:
    plan[ResultKey.ERROR] = f"{len(unjudged)} note(s) could not be judged: {', '.join(unjudged)}"

  # escaped to ASCII: a walked name holding an undecodable byte must not make the print itself raise
  print(json.dumps(plan, ensure_ascii = True))
  return EXIT_VALIDATION if unjudged else EXIT_OK


def cmd_reconcile_commit(args: argparse.Namespace) -> int:
  """
  Repaint every directory a commit touched, committing the notes whose icons drifted part by part.

  The unit of work is a whole directory rather than a single file, because a note's color
  depends on its siblings, and the commit that triggers a repaint need not touch a markdown
  file itself.

  Guarantees:
    - Commits only a note whose whole diff against HEAD, staged plus unstaged, is its `iconize_icon` /
      `iconize_color` keys and, when the frontmatter holds nothing else, the whole frontmatter fence; a note
      whose divergence reaches anything else, or that git does not yet track, is left uncommitted with its
      foreign text untouched. A scaffolding template is never committed.
    - A note repainted but not committed gets its previous bytes back, unless someone changed it since, so the
      run never leaves the tree dirty by its own write; a note that cannot be written back is named in `error`.
    - Every repainted note that could not be committed is reported as a warning incident of its own, which
      closes when a later run processes the note without a failure, or finds it gone or turned into a template.
    - The result's `restored` key names every note whose previous bytes were put back.
    - Leaves nothing staged by itself; a refused commit leaves the index as it was.
    - Works in parts: a part is written and committed before the next one is written, and a SIGTERM never comes
      between the two, so a run asked to stop leaves no write of its own uncommitted.
    - A run for the same commit after one that did not end clean does not handle again the notes the earlier run
      settled, unless the icon rules changed since. Notes a killed run wrote and did not commit are judged first by
      the next run that repaints, for whatever commit, and by later ones while a refused commit leaves them behind.
    - A commit the repaint bot made repaints nothing and ends with `EXIT_OK`.
    - In a run that writes, a note whose icon depends on a callback that did not answer in time keeps its icon
      keys and is named in `error`.
    - Every repaint commit is authored as `lazy-obsidian.repaint` / `lazy-obsidian.repaint@bot.invalid` and its
      message carries the `Lazy-Bot: lazy-obsidian.repaint` trailer after the subject, so sibling coordinators
      classify it as system-authored rather than as an operator edit.
    - Returns EXIT_COMMIT_FAILED, distinct from EXIT_OK, when the commit does not land, so
      a driving routine can tell a failed repaint apart from a clean run.
    - A note that no icon rule claims keeps its existing `iconize_icon` / `iconize_color` keys; they are never
      stripped or rewritten.
    - A scaffolding template is never painted.
    - A note outside the declared paint roots is never rewritten, and no icon rule is matched against it.
    - One note that cannot be repainted never stops the walk: every other claimed note is still repainted and
      committed in the same run, and the note is named in the run's `error` with a non-zero exit; in `--dry-run`
      the note that could not be judged is named in the printed plan's `error`.

  Args:
    args: Parsed CLI arguments carrying the driving `item` (a commit sha, or the JSON item a
      git-watch routine passes) plus optional `--vault`, `--icon-map`, and `--dry-run` flags.

  Returns:
    Process exit code: `EXIT_OK` on a clean run, `EXIT_COMMIT_FAILED` when the repaint commit
    did not land (the notes that could not be repainted are then named in `error` beside the commit failure),
    `EXIT_VALIDATION` when a note could not be repainted or put back, or a stale staged icon could not be cleared,
    `EXIT_UNFINISHED` when the run stopped by itself with notes left, because half of the time the runtime allows
    had passed, and `EXIT_TERMINATED` when a SIGTERM stopped it.
    With `--dry-run` a note that could not be judged is named in the printed plan's `error` and the code is
    `EXIT_VALIDATION`; otherwise `EXIT_OK`.
  """
  # the time allowed counts from the start of the command
  deadline = _read_deadline()
  vault = find_vault(args.vault)
  icon_map = _load_icon_map_or_inert(vault, args.icon_map)

  # guard: missing or incompatible icon-map → run inert
  if icon_map is None or _preflight_incompatible(icon_map):
    return EXIT_OK

  # the driving routine names the commit this repaint is scoped to
  sha = parse_item_sha(args.item)

  # guard: the driving item names no commit — nothing to scope the repaint to
  if not sha:
    return EXIT_OK

  # Contract:
  # A commit the repaint bot committed repaints nothing: the run writes no note, makes no commit and ends with
  # EXIT_OK, so a repaint never sets off another one.

  # guard: a repaint's own commit changed icon keys alone, and no note's icon depends on another note's icon keys
  if _is_own_commit(vault, sha):
    return EXIT_OK

  # every path the commit carried decides which directories to repaint, markdown or not
  changed = _commit_range_paths(vault, sha)
  prefixes = sorted({ "/".join(PurePosixPath(p).parts[:-1]) for p in changed })

  # guard: the commit touched nothing this vault holds
  if not prefixes:
    return EXIT_OK

  # Contract:
  # A note that no icon rule claims keeps its existing `iconize_icon` / `iconize_color` keys
  # exactly as they are; this command never strips or rewrites them, so another plugin may own
  # the icon keys of such a note.

  # Contract:
  # A scaffolding template is never painted: this command neither rewrites its icon keys nor
  # lets any rule claim it.

  # Contract:
  # A note outside the declared paint roots is never rewritten by this command, and no icon
  # rule is matched against it.

  # Contract:
  # One note that cannot be repainted never stops the walk: every other claimed note is still
  # repainted and committed in the same run, and the note is named in the run's `error` with a
  # non-zero exit. A dry run holds the same promise for its plan: a note that could not be judged
  # is named in the plan's `error`, and the exit is non-zero.

  # Contract:
  # In a run that writes, a note whose icon depends on a callback that did not answer in time MUST keep its icon keys
  # and MUST be named in the run's `error`. An unanswered callback is NEVER read as a rule that does not match.

  # a dry run reports the plan and leaves the worktree untouched
  if args.dry_run:
    return _plan_commit_repaint(vault, icon_map, prefixes)

  # Contract:
  # A diverged note enters this commit only when its whole diff against HEAD (staged plus
  # unstaged) is its `iconize_icon` / `iconize_color` keys and, when the frontmatter holds
  # nothing else, the whole frontmatter fence. A note whose divergence reaches anything else is
  # left uncommitted, and that foreign text is left untouched — an operator gesture or a sibling
  # writer's payload must never ride a bot commit. An untracked note is never swept. A
  # scaffolding template never enters the commit, however it diverged, so the daemon never
  # auto-commits an operator's in-progress edit of a shipped template.

  # Domain(obsidian.icon-repaint):
  # # A commit-triggered repaint commits only drift that is icon-only
  # When a repaint is scoped to a single commit, a note joins the repaint's own commit only when two
  # things are both true: its working copy differs from the last recorded revision, and every one of those
  # differences is something a repaint writes. That means the icon fields this system owns. A
  # frontmatter block holding nothing but those fields counts as icon-only as a whole, so a note
  # that had no frontmatter before it was painted still lands. A note an operator session already
  # corrected by hand for its icon is carried into the commit, since that correction is already
  # right on disk and leaving it out would dirty the tree for no reason the repaint caused. A note
  # whose drift reaches any other content, staged or not — an operator's edit in progress, another
  # automation's payload — is not committed, because icon resolution never rides someone else's
  # unfinished work into a commit. A note git does not yet track at all is treated the same way,
  # never swept. The one deliberate exception on top of this rule is a scaffolding template: it
  # never enters the set of candidates in the first place, so an operator's in-progress edit to a
  # shipped template is never swept into an automated commit either.
  # A note whose icon change is staged while its working copy already reads as the last recorded
  # revision has nothing to commit. Its stale staged entry is cleared, and only when the commit made
  # alongside it was not refused.
  # A note reached through a link is painted, judged, committed or put back as the file the link
  # leads to. It is not painted when that file lies outside the vault, in a directory that is never
  # painted, is a template, or is outside the paint roots.
  # A run that is not killed outright also does not leave the tree dirty by its own write. A note it
  # repainted but may not commit, or whose commit was refused, gets back the text it had before the
  # repaint. An edit made by someone else is never touched: it stays in that earlier text, and a note
  # changed after the repaint is left as it is now. Each repainted note that could not be committed is
  # reported as a failure of its own.

  # Contract:
  # Every repaint commit MUST be authored as `lazy-obsidian.repaint` /
  # `lazy-obsidian.repaint@bot.invalid` and its message MUST carry the
  # `Lazy-Bot: lazy-obsidian.repaint` trailer after the subject. Sibling coordinators classify
  # the commit as system-authored from these marks, the specs coordinator by the `@bot.`
  # substring of the email and the review coordinator by the identity registered in the
  # consumer's expert entries. Dropping either mark turns every repaint into an operator-edit wake.

  # Contract:
  # A failed commit MUST surface as EXIT_COMMIT_FAILED, distinct from EXIT_OK, so a
  # driving git-watch routine can tell an uncommitted repaint apart from a clean run and
  # retry or escalate instead of treating the dirty tree as resolved.

  # Contract:
  # The run MUST NEVER leave anything staged by itself: a refused commit leaves the index as it
  # was.

  # Contract:
  # A note this run repainted but could not commit, because its divergence is foreign or git
  # refused the commit, MUST get the bytes it held before the repaint back, so the run never
  # leaves the tree dirty by its own write. A note someone changed since the repaint keeps its
  # present text, and a note whose earlier bytes cannot be written back is named in the run's
  # `error`.

  # Contract:
  # Every repainted note that could not be committed MUST be reported as a warning incident of
  # its own. The incident closes when a later run processes the note without a failure, or finds
  # that the note is gone or has become a template.

  # Contract:
  # The result's `restored` key names every note whose earlier bytes this run put back.

  # Contract:
  # A SIGTERM MUST NEVER leave a note written and uncommitted by this run: a part's write and its
  # commit finish first, and the run then ends with EXIT_TERMINATED.

  # Contract:
  # A run for the same commit after a cut-off one MUST NOT handle again the notes the earlier run
  # settled, unless the icon rules changed since. Notes a killed run wrote and did not commit are
  # judged first by the next run that repaints, for whatever commit, under the same rules as every
  # other note, and by later runs while a refused commit leaves them behind.

  # Domain(obsidian.icon-repaint):
  # # A large repaint works in parts and resumes where it stopped
  # A commit can put more notes up for repainting than one run has time for, so the work goes in parts.
  # Each part is written and committed before the next one is started, and a request to stop waits for
  # the part under way, so stopping never strands a written note outside a commit. A refused commit ends
  # the run.
  # Once half of the time the runtime allows has passed, no further note is started, which leaves the
  # other half for the notes at hand to land. A run always attempts at least one note. The rest belongs
  # to the next run for the same commit, which does not repeat the settled notes unless the icon rules
  # have changed since.
  # A run killed outright can still leave notes written and uncommitted. The next run that repaints, for
  # whatever commit, judges those first and under the usual rules, so someone else's edit in such a note
  # is never committed or overwritten.
  # A commit made by the repaint itself is not repainted: it changed icon fields alone, and no note's
  # icon depends on the icon fields of another note.

  # what a cut-off run left written goes first, then the commit's own notes not settled yet
  progress = RepaintProgress(_find_repo_root(vault), vault, sha, _digest_rules(icon_map))
  repaint = _CommitRepaint(vault, icon_map, progress)
  stop: WorkerTerminated | None = None
  left = 0
  with TerminationHold.listen():
    try:
      left = repaint.run(_collect_leftovers(vault, progress),
                         [ rel for rel in _collect_notes(vault, prefixes) if rel not in progress.done ], deadline)

      # a run without a single note still closes the incidents of the notes that are gone
      _close_note_incidents(vault, set())
    except WorkerTerminated as error:
      stop = error

  # emit the machine-readable result record for the caller
  record = { ResultKey.OP: "reconcile-commit", ResultKey.PREFIXES: prefixes,
             ResultKey.TOUCHED_COUNT: repaint.touched_count, ResultKey.COMMITTED: repaint.committed_count }

  # a repaint taken back is named, so a caller learns why the note keeps its old icon
  if repaint.restored:
    record[ResultKey.RESTORED] = repaint.restored

  # every trouble of the run is worded once; what stopped the run leads
  troubles = [ repaint.failure ] if repaint.failure else []
  if stop is not None:
    troubles.append(str(stop))
  if left and not repaint.failure:
    troubles.append(REPAINT_UNFINISHED.format(count = left))
  if repaint.unpainted:
    troubles.append(f"{len(repaint.unpainted)} note(s) could not be repainted: {', '.join(repaint.unpainted)}")
  if repaint.stranded:
    troubles.append(REPAINT_NOT_TAKEN_BACK.format(count = len(repaint.stranded),
                                                  paths = ", ".join(repaint.stranded)))
  if repaint.unsettled:
    troubles.append(repaint.unsettled)
  if troubles:
    record[ResultKey.ERROR] = "; ".join(troubles)

  # a run with nothing left to do forgets what it did, so a later one for the same commit judges every note anew
  else:
    progress.finish()

  # the caller reads the record, escaped to ASCII like every record above
  print(json.dumps(record, ensure_ascii = True))
  if stop is not None:
    return EXIT_TERMINATED

  # a refused commit outranks notes left for later, and those outrank a single note's trouble
  if repaint.failure:
    return EXIT_COMMIT_FAILED
  if left:
    return EXIT_UNFINISHED
  return EXIT_VALIDATION if troubles else EXIT_OK


# ----------------------------------------------------------------------------------------
# Schema version management — check-versions + preflight
# ----------------------------------------------------------------------------------------


def _parse_semver(text: str) -> tuple[int, int, int] | None:
  """
  Parse a bare `x.y.z` semver triple.

  Args:
    text: Candidate semver string with optional surrounding whitespace.

  Returns:
    Triple of major, minor, patch components, or None when the value is not a triple.
  """
  match = SEMVER_RE.match(text)

  # guard: not a well-formed semver triple
  if not match:
    return None
  # waiver: inline numeric literal
  return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def _current_version() -> tuple[int, int, int]:
  """
  Return the worker's compiled-in `HOOK_VERSION` parsed into a semver triple.

  Returns:
    Triple of major, minor, patch components.
  """
  version = _parse_semver(HOOK_VERSION)
  # waiver: type-narrowing invariant guaranteed by construction here, not input validation
  assert version is not None
  return version


def _preflight_incompatible(icon_map: dict) -> bool:
  """
  Decide whether the loaded icon-map is incompatible with this worker.

  Writes a stderr diagnostic when incompatibility is detected so `2>/dev/null || true`
  hook wrappers stay quiet in CI / tty contexts but a curious user can `unset` the
  redirect and see why hooks went inert. A True return signals the caller to short-circuit
  with the OK exit code — hooks must never block a commit.

  A missing `schema_version` reads as schema 1 — the pre-handshake shape. Schema 1 is not
  supported, so such a vault is reported incompatible and its hooks go inert with the
  stderr diagnostic above, rather than being processed under a guessed schema.

  Args:
    icon_map: Parsed icon-map dict.

  Returns:
    True when the icon-map cannot be processed by this worker, False otherwise.
  """

  # Domain(obsidian.icon-repaint):
  # # An incompatible icon-map goes quiet instead of breaking anything
  # The icon-map and the worker that reads it declare their compatibility to each other: the map states
  # which schema generation it was written for and, optionally, the oldest worker version able to
  # understand it. A map declaring no schema at all is read as the oldest, no-longer-supported generation
  # rather than guessed forward. Whenever either side of that handshake fails — an unsupported schema, or
  # a worker too old for what the map requires — every repaint this run would have performed is skipped
  # outright rather than attempted under an assumption that might be wrong. The commands that report the
  # compatibility verdict and that migrate an old map to the current schema do not consult the handshake
  # first: they exist to work on exactly such a map. Icons are cosmetic, so nothing
  # that depends on a commit succeeding is ever allowed to depend on the handshake instead.

  # a missing schema_version reads as the oldest, unsupported generation
  schema = icon_map.get(MapKey.SCHEMA_VERSION, 1)

  # guard: unsupported schema version → hook inert
  if not isinstance(schema, int) or schema not in SUPPORTED_SCHEMA:
    sys.stderr.write(
      SCHEMA_UNSUPPORTED_INERT.format(schema = schema, supported = sorted(SUPPORTED_SCHEMA), inert = HOOK_INERT)
    )
    return True

  # a declared worker floor splits two ways: an unparseable floor is warned about and ignored,
  # since it states no requirement; a worker older than a valid floor goes inert
  min_hv = icon_map.get(MapKey.MIN_HOOK_VERSION)
  if isinstance(min_hv, str):
    required = _parse_semver(min_hv)
    if required is None:
      sys.stderr.write(
        f"iconize_sync: icon-map min_hook_version={min_hv!r} not valid semver; ignoring.\n")
    elif _current_version() < required:
      sys.stderr.write(HOOK_TOO_OLD_INERT.format(hook = HOOK_VERSION, floor = min_hv, inert = HOOK_INERT))
      return True

  # both sides of the handshake hold
  return False


def cmd_check_versions(args: argparse.Namespace) -> int:
  """
  Print the current icon-map schema compatibility report.

  Inspects the icon-map's declared `schema_version` and `min_hook_version` against the
  worker's compiled-in constants and emits a JSON report. Exits with the version-drift
  code when the icon-map is incompatible.

  Args:
    args: Parsed CLI arguments carrying optional `--vault` and `--icon-map`.

  Returns:
    Version-drift exit code on drift, otherwise the OK exit code.
  """
  # resolve the vault and the worker version the handshake is judged against
  vault = find_vault(args.vault)
  current = _current_version()

  # icon-map schema handshake (bilateral): report both the schema the vault declares
  # and whether this worker's HOOK_VERSION satisfies its min_hook_version, if any
  schema_block: dict = {
    VersionStatus.DECLARED: None, ResultKey.STATUS: VersionStatus.MISSING, MapKey.MIN_HOOK_VERSION: None }

  # an icon-map that cannot be loaded leaves the report at its "missing" status
  try:
    icon_map = load_icon_map(_resolve_icon_map_path(vault, getattr(args, "icon_map", None)))
  except IconizeError:
    icon_map = None

  # a loaded map fills in what it declares, then the verdict: a supported schema and,
  # when a valid worker floor is declared, a worker no older than it
  if icon_map is not None:
    schema = icon_map.get(MapKey.SCHEMA_VERSION, 1)
    min_hv = icon_map.get(MapKey.MIN_HOOK_VERSION)
    schema_block[VersionStatus.DECLARED] = schema
    schema_block[MapKey.MIN_HOOK_VERSION] = min_hv if isinstance(min_hv, str) else None
    compatible = isinstance(schema, int) and schema in SUPPORTED_SCHEMA
    if compatible and isinstance(min_hv, str):
      required = _parse_semver(min_hv)
      if required is not None and current < required:
        compatible = False
    schema_block[ResultKey.STATUS] = VersionStatus.OK if compatible else VersionStatus.INCOMPATIBLE

  # an incompatible icon-map is what the caller's exit code must reflect
  drift = schema_block[ResultKey.STATUS] == VersionStatus.INCOMPATIBLE

  # emit the machine-readable compatibility report
  report = {
    ResultKey.OP: "check-versions",
    "HOOK_VERSION": HOOK_VERSION,
    "SCHEMA_VERSION": SCHEMA_VERSION,
    "SUPPORTED_SCHEMA": sorted(SUPPORTED_SCHEMA),
    "icon_map_schema": schema_block,
  }
  print(json.dumps(report, ensure_ascii = True))
  return EXIT_VERSION_DRIFT if drift else EXIT_OK


def cmd_migrate_1_to_2(args: argparse.Namespace) -> int:
  """
  Rewrite an icon-map file in place from schema 1 to schema 2.

  Runs as the `lazy-obsidian.iconize-install` skill's schema 1 → 2 transform step, applied to a
  pre-handshake icon-map that the worker's preflight would otherwise leave inert.

  Guarantees:
    - `schema_version` is set to 2, overwritten in place when already present or appended at the end
      when absent.
    - Every other key, except the dropped top-level `version` key and each matcher's `emit` key, keeps
      its value and its position.
    - The rewrite is atomic, so an interrupted run never leaves a half-written icon-map.

  Args:
    args: Parsed CLI arguments carrying the `icon_map_path` to rewrite.

  Returns:
    The OK exit code.

  Raises:
    IconizeError: If the icon-map document is not a JSON object, or if `matchers` is present but not
      a list.
    ValueError: If the file is not valid JSON or not valid UTF-8.
    OSError: If the file cannot be read or the rewrite fails.
  """
  path = Path(args.icon_map_path)
  data = json.loads(path.read_text(encoding = _MAP_ENCODING))

  # guard: only a JSON object is an icon-map
  if not isinstance(data, dict):
    raise IconizeError(f"{path} is not a JSON object")

  # guard: matchers, when present, must be a list the migration can walk
  if not isinstance(data.get(MapKey.MATCHERS) or [], list):
    raise IconizeError(f"{path}: `{MapKey.MATCHERS}` is not a list")

  # Contract:
  # `schema_version` is set to 2 — overwritten in place when the key is already present,
  # appended at the end when it is absent. Every other key, except the dropped top-level
  # `version` key and each matcher's `emit` key, keeps its value and its position in the
  # document.

  # schema 2 drops the legacy version string and every matcher's emit key; every other key keeps its place
  data.pop(_LEGACY_VERSION_KEY, None)
  data[MapKey.SCHEMA_VERSION] = 2
  for matcher in data.get(MapKey.MATCHERS) or []:
    if isinstance(matcher, dict):
      matcher.pop(_LEGACY_EMIT_KEY, None)

  # Contract:
  # The rewrite is atomic: an interrupted run never leaves a half-written icon-map.

  # write-then-rename, so an interrupted run never leaves a half-written icon-map
  tmp = path.with_name(path.name + _TMP_SUFFIX)
  tmp.write_text(json.dumps(data, indent = 2, ensure_ascii = False) + "\n", encoding = _MAP_ENCODING)
  os.replace(tmp, path)
  return EXIT_OK


DISPATCH = {
  "sync": cmd_sync,
  "sync-paths": cmd_sync_paths,
  "reconcile": cmd_reconcile,
  "reconcile-plugin": cmd_reconcile_plugin,
  "reconcile-dirty": cmd_reconcile_dirty,
  "reconcile-commit": cmd_reconcile_commit,
  "check-versions": cmd_check_versions,
  "migrate-1-to-2": cmd_migrate_1_to_2,
}


def main(argv: list[str] | None = None) -> int:
  """
  Worker entry point: parse CLI arguments and dispatch to the requested subcommand.

  Guarantees:
    - Always returns one of the module's EXIT_* constants; never lets an exception escape.
    - An `IconizeError` propagates as its own `.code`; any other exception is reported to
      stderr and treated as `EXIT_VALIDATION`.

  Args:
    argv: Optional argument list; when None, falls back to the process argv.

  Returns:
    Process exit code emitted by the dispatched subcommand, or a validation code when
    arguments are malformed.
  """

  # Contract:
  # Every path through this function returns one of the module's EXIT_* constants; it
  # never lets an exception escape. An `IconizeError` propagates as its own `.code`; any
  # other exception is reported to stderr and treated as `EXIT_VALIDATION`. A caller that
  # subprocesses this entry point can therefore always take the return value as
  # authoritative without wrapping the call in its own exception handler.

  # parse argv; argparse exits on usage errors and `--help`, so its exit becomes a return code
  # (a clean exit — code 0 or None — is EXIT_OK, any other code is EXIT_VALIDATION)
  try:
    args = build_parser().parse_args(argv)
  except SystemExit as error:
    return EXIT_OK if error.code in (0, None) else EXIT_VALIDATION

  # `--version` reports the wire versions and runs no subcommand
  if args.version:
    print(VERSION_LINE.format(protocol = PROTOCOL_VERSION, hook = HOOK_VERSION))
    return EXIT_OK

  # `--validate-entry` checks one icon entry read from stdin and runs no subcommand
  if args.validate_entry:
    try:
      entry = json.loads(sys.stdin.read())
    except json.JSONDecodeError as error:
      print(f"invalid JSON: {error}", file = sys.stderr)
      return EXIT_VALIDATION

    # guard: valid JSON that is not an object carries no icon entry
    if not isinstance(entry, dict):
      print(f"error: entry must be a JSON object, got {entry!r}", file = sys.stderr)
      return EXIT_VALIDATION

    # validate the name and the optional color; both must be strings before the shape checks
    name = entry.get(IconKey.NAME, "")
    color = entry.get(IconKey.COLOR)
    try:
      # guard: a non-string name never reaches the shape check
      if not isinstance(name, str):
        raise IconizeError(ICON_NAME_NOT_STRING.format(name = name))
      validate_icon_name(name)

      # guard: a non-string color never reaches the shape check
      if color and not isinstance(color, str):
        raise IconizeError(COLOR_NOT_STRING.format(color = color))
      if color:
        validate_color(color)
    except IconizeError as error:
      print(f"error: {error}", file = sys.stderr)
      return EXIT_VALIDATION
    return EXIT_OK

  # guard: no subcommand supplied → print usage and exit with validation code
  if not args.cmd:
    # waiver: one-off human-facing message
    print(
      "usage: iconize_sync <sync|sync-paths|reconcile|reconcile-plugin|reconcile-dirty"
      "|reconcile-commit|check-versions|migrate-1-to-2> ...",
      file = sys.stderr)
    return EXIT_VALIDATION
  handler = DISPATCH.get(args.cmd)

  # guard: a subcommand with no registered handler
  if handler is None:
    return EXIT_VALIDATION

  # run the handler; its own error code wins, any other failure is a validation exit
  try:
    return handler(args)
  except IconizeError as error:
    sys.stderr.write(f"iconize_sync: {error}\n")
    return error.code
  except Exception as error:
    sys.stderr.write(f"iconize_sync: unexpected: {error}\n")
    return EXIT_VALIDATION


# ----------------------------------------------------------------------------------------
# Icon-map loader + registry lookup helpers
# ----------------------------------------------------------------------------------------


def load_icon_map(path: str | Path) -> dict:
  """
  Load and structurally validate the icon-map JSON document.

  Ensures the document parses, contains a `matchers` list, and that `registries` and
  `stage_colors` either exist as objects or are defaulted to empty objects.

  Args:
    path: Filesystem path to the icon-map JSON file.

  Returns:
    Parsed icon-map dict with defaults applied.

  Raises:
    IconizeError: When the file is missing, contains invalid JSON, or fails structural
      validation.
    OSError: When the file exists but cannot be read.
    UnicodeDecodeError: When the file content is not valid UTF-8.
  """
  map_path = Path(path)

  # guard: file must exist
  if not map_path.exists():
    raise IconizeError(ICON_MAP_NOT_FOUND.format(path = map_path), EXIT_VALIDATION)
  try:
    # waiver: stdlib encoding-mode idiom
    icon_map = json.loads(map_path.read_text(encoding = "utf-8"))
  except json.JSONDecodeError as error:
    raise IconizeError(ICON_MAP_INVALID_JSON.format(error = error), EXIT_VALIDATION) from error

  # guard: top-level must be an object with a 'matchers' key
  if not isinstance(icon_map, dict) or MapKey.MATCHERS not in icon_map:
    raise IconizeError(ICON_MAP_MISSING_MATCHERS, EXIT_VALIDATION)

  # guard: matchers must be a list
  if not isinstance(icon_map[MapKey.MATCHERS], list):
    raise IconizeError(ICON_MAP_MATCHERS_NOT_LIST, EXIT_VALIDATION)

  # guard: every matcher must be an object
  if not all(isinstance(matcher, dict) for matcher in icon_map[MapKey.MATCHERS]):
    raise IconizeError(ICON_MAP_MATCHER_NOT_OBJECT, EXIT_VALIDATION)

  # the optional lookup tables default to empty objects
  icon_map.setdefault(MapKey.REGISTRIES, {})
  icon_map.setdefault(MapKey.STAGE_COLORS, {})

  # guard: registries must be an object
  if not isinstance(icon_map[MapKey.REGISTRIES], dict):
    raise IconizeError(ICON_MAP_REGISTRIES_NOT_OBJECT, EXIT_VALIDATION)

  # guard: stage_colors must be an object
  if not isinstance(icon_map[MapKey.STAGE_COLORS], dict):
    raise IconizeError(ICON_MAP_STAGE_COLORS_NOT_OBJECT, EXIT_VALIDATION)
  return icon_map


def _drop_registry(repo: Path, path: Path, diagnostic: str) -> None:
  """
  Report one plugin-shipped registry file the run drops.

  Args:
    repo: The repository root whose error ledger records the drop.
    path: Filesystem path to the dropped registry file.
    diagnostic: The line naming why the file was dropped.
  """
  # the line names the defect on the error stream; the ledger carries the failure
  sys.stderr.write(diagnostic)
  obsidian_error_report.report_marked_warning(repo, cause = PluginErrorCause.ICON_REGISTRY_UNUSABLE,
                                              incident = IncidentKey.REGISTRY_PREFIX + path.name,
                                              detail = diagnostic.strip())


def _load_registry_or_none(repo: Path, path: Path) -> dict | None:
  """
  Load and structurally validate one plugin-shipped iconize registry file.

  Registries are best-effort by contract: any defect — unreadable file, invalid JSON,
  wrong schema generation, malformed `matchers` — drops the whole file with a stderr
  diagnostic and never interrupts the run.

  Notes:
    - A dropped file is also reported to the core error ledger as a warning incident.
    - A file that loads closes an earlier incident of its drop.

  Args:
    repo: The repository root whose error ledger records a dropped file.
    path: Filesystem path to the registry JSON file.

  Returns:
    Parsed registry dict, or None when the file cannot be used.
  """
  try:
    # waiver: stdlib encoding-mode idiom
    reg = json.loads(path.read_text(encoding = "utf-8"))
  except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
    _drop_registry(repo, path, REGISTRY_UNREADABLE.format(path = path, error = error, skipped = REGISTRY_SKIPPED))
    return None

  # guard: top level must be an object
  if not isinstance(reg, dict):
    _drop_registry(repo, path, REGISTRY_NOT_OBJECT.format(path = path, skipped = REGISTRY_SKIPPED))
    return None

  # guard: unknown schema generation → the worker cannot interpret the matchers
  if reg.get(MapKey.SCHEMA_VERSION) != REGISTRY_SCHEMA_VERSION:
    _drop_registry(repo, path, REGISTRY_SCHEMA_MISMATCH.format(
      path = path, found = reg.get(MapKey.SCHEMA_VERSION), expected = REGISTRY_SCHEMA_VERSION,
      skipped = REGISTRY_SKIPPED,
    ))
    return None

  # guard: matchers must be a list
  if not isinstance(reg.get(MapKey.MATCHERS), list):
    _drop_registry(repo, path, REGISTRY_MATCHERS_NOT_LIST.format(path = path, skipped = REGISTRY_SKIPPED))
    return None

  # a file that loads proves an earlier drop of it cleared
  obsidian_error_report.resolve_marked(repo, IncidentKey.REGISTRY_PREFIX + path.name)
  return reg


def version_sort_key(name: str) -> tuple[int, ...]:
  """
  Build a numeric sort key for a plugin version string.

  Guarantees:
    - Versions rank by the numeric value of each dot-separated component, so `10.0.0` ranks above `9.1.1`.
    - A component without digits ranks as `0`.

  Args:
    name: Version string as the install registry records it.

  Returns:
    A tuple of integers so `10.0.0` ranks above `9.1.1`; digit-free components contribute `0`.
  """

  # Contract:
  # Versions rank by the numeric value of each dot-separated component, never lexically,
  # so `10.0.0` ranks above `9.1.1`. A component without digits ranks as `0`.
  # Callers refuse to downgrade an installed plugin on the strength of this order.

  # collect one integer per dot-separated component
  out: list[int] = []
  for part in name.split("."):
    digits = "".join(char for char in part if char.isdigit())
    out.append(int(digits) if digits else 0)
  return tuple(out)


def plugin_root_name(root: Path) -> str:
  """
  Name the plugin a root belongs to.

  Args:
    root: Plugin root directory — a dev source tree named after the plugin, or one cached
      version whose own name is a version string.

  Returns:
    The manifest's `name` when the root carries one, else the directory name.
  """
  # waiver: plugin-manifest layout idiom, not a domain key
  manifest = root / ".claude-plugin" / "plugin.json"
  try:
    # waiver: plugin-manifest key, Claude Code's own schema
    name = json.loads(manifest.read_text(encoding = "utf-8")).get("name")
  except (OSError, ValueError, AttributeError):
    return root.name
  return name if isinstance(name, str) and name else root.name


def _read_env_roots() -> list[Path]:
  """
  Read the plugin directories the environment names, in export order.

  Returns:
    Every non-empty entry of `LAZYCORTEX_PLUGIN_DIRS`, existing or not.
  """
  return [ Path(entry) for entry in os.environ.get(PLUGIN_DIRS_ENV, "").split(os.pathsep) if entry ]


def find_missing_env_roots() -> list[Path]:
  """
  Name the exported plugin paths that are not existing directories.

  Notes:
    - Reads the `LAZYCORTEX_PLUGIN_DIRS` environment variable on every call.

  Returns:
    The paths the variable names that are not existing directories, in export order; empty when it names none.
  """
  return [ root for root in _read_env_roots() if not root.is_dir() ]


def resolve_plugin_roots_by_stage(vault: Path) -> dict[str, list[Path]]:
  """
  Enumerate the root of every plugin visible from a vault, grouped by the resolve stage that found it.

  Guarantees:
    - Every `ResolveStage` key is present in the result, and a stage that found nothing maps to an empty list.
    - An installed plugin that a dev root covers by plugin name is left out of the `installed` stage.
    - The `sibling` stage lists directories only.
    - The `env` stage lists existing directories only, and an exported path that is not on disk covers no
      installed plugin.

  Notes:
    - Reads the `LAZYCORTEX_PLUGIN_DIRS` environment variable on every call.
    - Lists the vault's `plugins/claude` directory when the environment names no existing dev tree.
    - Reads Claude Code's install registry on every call.

  Args:
    vault: Resolved vault root, used for the dev-vault sibling layout and as the repository whose installs count.

  Returns:
    The roots under `env` (the dev trees the runtime daemon exports), `sibling` (the dev-vault sibling layout,
    used only when the env names no existing directory) and `installed` (installed plugins no dev root covers).
  """

  # Contract:
  # The result holds an entry for every `ResolveStage` key; a stage that found nothing maps to an empty
  # list, never to a missing key.

  # Contract:
  # An installed plugin that a dev root, from the env or the sibling layout, already covers by plugin
  # name is left out of the `installed` stage, so no plugin is reported twice.

  # Contract:
  # The `sibling` stage lists directories only; a plain file in the plugin tree is never reported as a
  # plugin root.

  # Contract:
  # The `env` stage lists existing directories only; an exported path that is not on disk is never
  # reported as a plugin root and never covers an installed plugin of the same name.

  # the daemon-exported dev trees lead; an operator shell and a consumer daemon export none, and a stale
  # exported path counts as none
  env = [ root for root in _read_env_roots() if root.is_dir() ]

  # with no existing exported tree, as outside the daemon or behind stale paths, the dev-vault sibling
  # layout stands in
  sibling: list[Path] = []
  # waiver: filesystem path idiom (plugins/claude/ plugin tree)
  if not env and (dev := vault / "plugins/claude").is_dir():
    sibling = [ dev / name for name in sorted(os.listdir(dev)) if (dev / name).is_dir() ]

  # every plugin the dev roots do not cover comes from the install records this repository may use — read
  # now, never frozen at daemon start; a dev root shadows its installed copy by name
  covered = { plugin_root_name(root) for root in env + sibling }
  installed = obsidian_locator.installed_plugin_roots(vault)
  return {
    ResolveStage.ENV: env,
    ResolveStage.SIBLING: sibling,
    ResolveStage.INSTALLED: [ installed[name] for name in sorted(installed) if name not in covered ],
  }


def resolve_plugin_roots(vault: Path) -> list[Path]:
  """
  Enumerate the root of every plugin visible from a vault, freshly on each call.

  Plugin roots come from the `LAZYCORTEX_PLUGIN_DIRS` dev trees the runtime daemon exports; when
  that names no existing directory the dev-vault sibling layout `<vault>/plugins/claude/*` stands in. Every plugin
  those roots do not cover then comes from Claude Code's install registry: the highest version
  installed for the vault's repository or for the whole user, never another project's install.

  Args:
    vault: Resolved vault root, used for the dev-vault sibling layout and as the repository whose installs count.

  Returns:
    The visible plugin roots: the dev trees first, then the installed plugins they do not cover.
  """
  # the stages in resolve order: dev trees, the sibling layout, then the installs they leave uncovered
  by_stage = resolve_plugin_roots_by_stage(vault)
  return [ root for stage in RESOLVE_ORDER for root in by_stage[stage] ]


def format_resolve_diagnostic(by_stage: dict[str, list[Path]]) -> str:
  """
  Describe a resolve that left the vault without any plugin icon registry.

  Args:
    by_stage: The plugin roots each resolve stage found.

  Returns:
    One diagnostic line: a broken resolve when no stage found a plugin directory, otherwise the found
    directories with their per-stage counts, none of which ships a registry.
  """
  # only directories that exist count, so a stale exported dev path never passes for a found plugin
  counts = { stage: sum(1 for root in by_stage.get(stage, []) if root.is_dir()) for stage in RESOLVE_ORDER }

  # each stage named with its count, `none` for a stage that found nothing
  stages = "; ".join(f"{label}: {counts[stage] or 'none'}" for stage, label in RESOLVE_STAGE_LABELS)

  # no directory at all is a broken resolve; directories without a registry are a normal vault
  count = sum(counts.values())
  if count:
    return RESOLVE_NO_REGISTRY.format(count = count, stages = stages)
  return RESOLVE_EMPTY.format(stages = stages)


def load_plugin_registries(vault: Path) -> list[tuple[str, Path, dict]]:
  """
  Enumerate the iconize registries every visible plugin ships, freshly on each run.

  Reads the registries of every plugin root that `resolve_plugin_roots` reports for the vault. A plugin
  that is not visible simply contributes no rules — best-effort, like every other part of the hook
  surface.

  Notes:
    - Writes one diagnostic line to standard error when no plugin registry file is found; a registry that
      was found but failed to load counts as found and adds no line.
    - A registry file that fails to load is dropped and reported to the core error ledger as a warning incident.
    - Closes the incident of a dropped file no visible plugin ships any more, unless no plugin was found at all.
    - Writes one line to standard error naming every exported plugin directory that is not on disk, whether or
      not a registry loads.

  Args:
    vault: Resolved vault root, used to find the visible plugin roots.

  Returns:
    List of `(plugin_name, plugin_root, registry_dict)` triples, sorted by plugin name
    then registry filename.
  """

  # Domain(plugin.boundaries):
  # # An installed plugin's own icon rules are discovered fresh every run
  # Every installed plugin may ship its own icon rules alongside the vault's personal ones, and no rule
  # set is copied or merged in ahead of time — the full list of visible plugins is rediscovered on each
  # run, so a rule shipped by a newly installed or updated plugin takes effect immediately. A plugin the
  # current run cannot see for any reason simply contributes no rules of its own; nothing about resolving
  # a note's icon depends on any particular plugin being present.

  # Domain(plugin.boundaries):
  # # A stale development plugin directory never hides an installed plugin
  # The runtime may name development source trees of plugins, and such a tree stands in for the installed copy
  # of the same plugin. A named tree that is no longer on disk stands in for nothing: the installed copy of that
  # plugin keeps contributing its icon rules, and when no named tree exists at all, the source trees beside the
  # vault are consulted as if none had been named. Every run that meets such a stale name says so on the error
  # stream, listing each missing tree, because a stale name is a setting to clean up. It never stops the run and
  # does not change the exit code.

  # a stale exported path is named on the error stream; it is skipped and the run goes on
  if missing := find_missing_env_roots():
    sys.stderr.write(RESOLVE_ENV_MISSING.format(env = PLUGIN_DIRS_ENV, paths = ", ".join(map(str, missing))))

  # collect every registry file each visible plugin root ships
  out: list[tuple[str, Path, dict]] = []
  seen_files: set[str] = set()
  repo = _find_repo_root(vault)
  by_stage = resolve_plugin_roots_by_stage(vault)
  for root in [ root for stage in RESOLVE_ORDER for root in by_stage[stage] ]:
    # waiver: filesystem path idiom (references/)
    refs = root / "references"

    # guard: a root without a references dir ships no registries
    if not refs.is_dir():
      continue
    for name in sorted(os.listdir(refs)):
      # guard: only registry-suffixed files participate
      if not name.endswith(REGISTRY_SUFFIX):
        continue

      # a registry file was found, whether or not it loads
      seen_files.add(name)
      reg = _load_registry_or_none(repo, refs / name)
      if reg is not None:
        out.append(( plugin_root_name(root), root, reg ))

  # Domain(plugin.boundaries):
  # # A missing plugin icon registry is told apart as a broken resolve or a normal vault
  # When a run ends with no plugin icon registry at all, the error stream names which of two states it is.
  # In the first, the plugin-directory resolve found no directory anywhere: not in the dev trees the
  # runtime daemon exports, not in the dev-vault sibling layout, not in the install registry. That is a
  # broken resolve, and the line says so. In the second, the resolve found plugin directories but none of
  # them ships a registry, which is a normal vault state and is reported as such, with how many
  # directories each stage found. A registry that was found and then dropped has already reported itself,
  # so it adds no resolve line. Neither state stops the run, and the exit code does not tell them apart.

  # with no registry file at all, the error stream says whether the resolve broke or the plugins ship none; a
  # registry that was found and dropped has already said so itself
  if not seen_files:
    sys.stderr.write(format_resolve_diagnostic(by_stage))

  # a dropped registry no plugin ships any more never loads again, so its incident is closed here; a resolve that
  # found no plugin at all is broken and proves nothing about any file
  if any(by_stage.values()):
    for incident in obsidian_error_report.list_marked(repo, IncidentKey.REGISTRY_PREFIX):
      if incident.removeprefix(IncidentKey.REGISTRY_PREFIX) not in seen_files:
        obsidian_error_report.resolve_marked(repo, incident)

  # deterministic layer order: plugin name, then the per-root filename order above
  out.sort(key = lambda triple: triple[0])
  return out


def compose_layers(icon_map: dict, registries: list[tuple[str, Path, dict]]) -> dict:
  """
  Fold plugin-registry matchers under the personal icon-map into one ordered matcher list.

  Plugin lookup tables (`registries` objects) merge under the personal map's, the
  operator's keys winning on collision.

  Guarantees:
    - The composed order is deterministic: higher `priority` first; on an equal priority
      the operator's matcher precedes any plugin's, and two plugin matchers at equal
      priority order by plugin name then declaration order.
    - An operator matcher without a `priority` defaults above every band (1000).
    - A plugin matcher whose `priority` is missing, non-int, or outside the 100-699 band
      never acts; it is skipped with a stderr diagnostic — the band is the registry's
      contract, not a suggestion.

  Args:
    icon_map: Parsed personal icon-map dict.
    registries: Discovered `(plugin_name, plugin_root, registry_dict)` triples.

  Returns:
    New icon-map dict whose `matchers` list is the composed, ordered layer stack. The
    input dicts are not mutated; plugin-layer matchers carry an internal provenance key
    for callback resolution.
  """

  # Domain(obsidian.icon-resolution):
  # # Personal rules always outrank the rules a plugin ships
  # A vault's own rules and the rule sets shipped by installed plugins are combined into one ordered
  # list, evaluated highest priority first. Every plugin-shipped rule must declare a priority inside one
  # of six bands — from a blocking error at the top, then the terminal state of a closed note, then an
  # action the operator must take, a transient process state, a permanent status, down to plain
  # decoration at the bottom. A closed note, a cancelled one for example, keeps its terminal look
  # whatever process or pending operator action it still names, and only an error shows through it.
  # A rule outside every band is dropped rather than guessed into one. A personal rule that declares no priority
  # floats above every plugin band by default, so an operator's untouched rule keeps beating every shipped
  # rule until the operator deliberately assigns it a band of its own. When two rules still tie on
  # priority, a personal rule wins over any plugin's, and two plugin rules are ordered by the name of
  # the plugin that ships them, then by the order each declared its own rules.

  # the ordering record accumulates every rule from both layers before it is sorted
  ordered: list[tuple[int, int, str, int, dict]] = []
  seq = 0

  # operator matchers: a missing priority floats above every plugin band
  for matcher in icon_map.get(MapKey.MATCHERS, []):
    priority = matcher.get(MapKey.PRIORITY, OPERATOR_DEFAULT_PRIORITY)

    # guard: a malformed operator priority falls back to the operator default
    if not isinstance(priority, int):
      priority = OPERATOR_DEFAULT_PRIORITY
    ordered.append(( priority, 0, "", seq, matcher ))
    seq += 1

  # plugin matchers: band-checked and provenance-tagged for callback resolution
  for plugin, root, reg in registries:
    for matcher in reg.get(MapKey.MATCHERS, []):
      # guard: malformed matcher entries are dropped silently with the registry's blessing
      if not isinstance(matcher, dict):
        continue
      priority = matcher.get(MapKey.PRIORITY)

      # guard: a registry matcher outside its band does not act
      if not isinstance(priority, int) or not PRIORITY_BAND_MIN <= priority <= PRIORITY_BAND_MAX:
        sys.stderr.write(
          PRIORITY_OUTSIDE_BANDS.format(plugin = plugin, priority = priority, low = PRIORITY_BAND_MIN,
                                        high = PRIORITY_BAND_MAX)
        )
        continue
      tagged = dict(matcher)
      tagged[_MATCHER_CB_ROOT] = str(root)
      ordered.append(( priority, 1, plugin, seq, tagged ))
      seq += 1

  # Contract:
  # The composed order is deterministic run to run: higher `priority` sorts first; on an
  # equal priority the operator's matcher precedes any plugin's, and two plugin matchers at
  # equal priority order by plugin name then declaration order. An operator matcher without
  # a `priority` was defaulted above every band (`OPERATOR_DEFAULT_PRIORITY`); a plugin
  # matcher whose priority is missing, non-int, or outside `PRIORITY_BAND_MIN`..`PRIORITY_BAND_MAX`
  # never reached this sort. First-match resolution downstream depends on this ordering.

  # priority desc; ties: operator first, then plugin name, then declaration order
  # waiver: positional tuple indices of the ordering record built just above
  ordered.sort(key = lambda record: ( -record[0], record[1], record[2], record[3] ))

  # the composed map carries the ordered stack plus the merged lookup tables
  merged = dict(icon_map)
  # waiver: positional tuple index of the ordering record built above
  merged[MapKey.MATCHERS] = [ record[4] for record in ordered ]
  tables: dict = {}
  for _, _, reg in registries:
    if isinstance(reg.get(MapKey.REGISTRIES), dict):
      tables.update(reg[MapKey.REGISTRIES])
  tables.update(icon_map.get(MapKey.REGISTRIES) or {})
  merged[MapKey.REGISTRIES] = tables
  return merged


def lookup_dotted(root: dict, dotted: str) -> object:
  """
  Resolve a dotted lookup path inside a nested dictionary.

  Args:
    root: Top-level mapping to traverse.
    dotted: Dotted lookup expression (e.g. `registries.icon-pool`).

  Returns:
    The resolved value, or None when any segment is missing or the traversal encounters
    a non-dict before the path is exhausted.
  """
  cur = root
  for part in dotted.split("."):
    # guard: cannot descend further when the current node is not a dict or is missing the key
    if not isinstance(cur, dict) or part not in cur:
      return None
    cur = cur[part]
  return cur


def interpolate(template: str, frontmatter: dict, basename: str) -> str:
  """
  Substitute `{{frontmatter.<key>}}`, `{{basename}}`, and `{{basename.stem}}` tokens.

  Performs a single pass with no recursion and no nested `{{}}` handling. Unrecognized
  tokens pass through literally; the caller's registry lookup misses and the matcher
  fails silently per protocol spec. Missing frontmatter keys resolve to the empty string,
  and boolean / integer values stringify via `str()` (so `True` → `"True"`, `1` → `"1"`).

  Guarantees:
    - A resolve block's template string may reference the basename, the basename without its extension, and
      one frontmatter field of the note by a key of letters, digits and underscores, and nothing else.
    - A frontmatter token stands for that field's value, or for nothing when the note lacks the field.

  Args:
    template: Template string possibly containing `{{...}}` tokens.
    frontmatter: Parsed frontmatter mapping providing values for `{{frontmatter.*}}` refs.
    basename: Vault-relative basename used for `{{basename}}` and `{{basename.stem}}`.

  Returns:
    The string with all recognized tokens replaced.
  """

  # Domain(obsidian.icon-resolution):
  # # Placeholder tokens borrow their value from the note itself
  # An icon or color literal may embed a placeholder that is filled in from the note being painted: one
  # token stands for the note's own filename, another for that filename with its extension removed, and
  # a family of tokens each reach into one frontmatter field of the note. A frontmatter field that is
  # absent resolves to nothing rather than failing the rule. Tokens are substituted in a single pass — a
  # value that itself looks like a placeholder is never expanded a second time — and a token the
  # vocabulary does not recognize is left in the text untouched.

  # Contract:
  # A resolve block's template string may reference the basename, the basename without its extension,
  # and one frontmatter field of the note by a key of letters, digits and underscores, and nothing
  # else.

  # Contract:
  # A frontmatter token stands for that field's value, or for nothing when the note lacks the
  # field.

  # a template with no token markers is already its own resolved value
  if "{{" not in template:
    return template
  # resolve a single `{{...}}` capture to its replacement string
  def sub(match: re.Match) -> str:
    ref = match.group(1)
    if ref == InterpToken.BASENAME:
      return basename
    if ref == InterpToken.BASENAME_STEM:
      return basename.rsplit(".", 1)[0]

    # ref must start with "frontmatter." per INTERP_RE
    key = ref.split(".", 1)[1]
    value = frontmatter.get(key)
    return "" if value is None else str(value)
  return INTERP_RE.sub(sub, template)


# ----------------------------------------------------------------------------------------
# Matcher engine — `when` predicate evaluation
# ----------------------------------------------------------------------------------------

def _basename(path: str) -> str:
  """
  Return the final POSIX path segment.

  Args:
    path: POSIX path string.

  Returns:
    The substring after the last `/`, or the original path when no `/` is present.
  """
  return path.rsplit("/", 1)[-1] if "/" in path else path



def _path_glob_to_regex(pattern: str) -> re.Pattern[str]:
  """
  Translate a path glob into a fully-anchored compiled regex.

  Mirrors `PurePosixPath.full_match` (Python 3.13+) semantics:

  - `**/` matches zero or more path segments (including empty).
  - `**` at the end matches anything, including `/`.
  - `*` matches within a single segment and does not cross `/`.
  - `?` matches a single character (not `/`).

  Args:
    pattern: Glob pattern using the supported syntax.

  Returns:
    Compiled, anchored regex equivalent to the glob.
  """

  # Decision: inline glob translator, not `PurePosixPath.full_match` — that needs Python 3.13, the floor is 3.12

  # a pattern compiled before is returned without recompiling it
  cached = _PATH_GLOB_RE_CACHE.get(pattern)
  if cached is not None:
    return cached

  # the pattern is read left to right, each glob token emitting its regex fragment
  parts: list[str] = []
  pos, length = 0, len(pattern)
  while pos < length:
    char = pattern[pos]
    if char == "*":
      # a doubled star spans segments; a single star stays inside one segment
      if pos + 1 < length and pattern[pos + 1] == "*":
        # `**/` consumes zero or more whole segments, so `a/**/b` also matches `a/b`
        if pos + 2 < length and pattern[pos + 2] == "/":
          parts.append(r"(?:[^/]+/)*")
          # waiver: inline numeric literal
          pos += 3
        # a `**` not followed by `/` matches anything, separators included
        else:
          parts.append(r".*")
          pos += 2
      else:
        parts.append(r"[^/]*")
        pos += 1
    # `?` is exactly one character that is not a separator
    elif char == "?":
      parts.append(r"[^/]")
      pos += 1
    # every other character matches itself literally
    else:
      parts.append(re.escape(char))
      pos += 1

  # the fragments are anchored at both ends and memoised for the next lookup of this pattern
  compiled = re.compile(r"\A" + "".join(parts) + r"\Z")
  _PATH_GLOB_RE_CACHE[pattern] = compiled
  return compiled


def eval_when(when: dict, path: str, frontmatter: dict) -> bool:
  """
  Evaluate a matcher `when` block against a vault file.

  The answer is an AND over the block's predicates — every predicate must hold for the matcher to be
  selected. The accepted predicate vocabulary is defined by `WhenKey`.

  Args:
    when: Mapping of predicate names to their expected values.
    path: Vault-relative POSIX path of the candidate file.
    frontmatter: Parsed frontmatter mapping for the candidate file.

  Returns:
    True when every clause is satisfied, False otherwise.

  Raises:
    IconizeError: When `basename_in` is not a list/tuple/set or when an unknown predicate
      key is encountered.
  """

  # Domain(obsidian.icon-resolution):
  # # A note qualifies for a rule only when every one of its conditions holds
  # A rule's applicability is expressed as a set of independent conditions, and the rule claims a
  # candidate only once every condition it lists agrees. The recognized conditions are matching an exact
  # filename, matching a whitelist of accepted filenames, matching a path pattern, matching whether a
  # note's declared role echoes its own filename, requiring a frontmatter field to be present or absent,
  # requiring a frontmatter field to equal a literal value, requiring or forbidding folder-note status,
  # and deferring the decision to an external check. A single failing condition disqualifies the whole
  # rule no matter how many of its other conditions already agreed, so a rule with several conditions is
  # always narrower than any one of them taken alone.

  # every clause below must hold for the matcher to be selected
  bn = _basename(path)
  for key, expected in when.items():
    if key == WhenKey.BASENAME:
      # a basename mismatch fails the whole block
      if bn != expected:
        return False
    elif key == WhenKey.BASENAME_IN:
      # guard: 'basename_in' must carry an iterable container
      if not isinstance(expected, (list, tuple, set)):
        # waiver: reporting the type name of an arbitrary YAML-supplied value; type(x).__name__ is the right idiom
        # here — no project class-system object to query
        raise IconizeError(BASENAME_IN_NOT_LIST.format(kind = type(expected).__name__))

      # the basename must be in the container
      if bn not in expected:
        return False
    elif key == WhenKey.PATH_GLOB:
      # the path must match the glob, where `**` crosses segments and `*` does not
      if not _path_glob_to_regex(expected).match(path):
        return False
    elif key == WhenKey.ROLE_MATCHES_BASENAME:
      stem = bn.rsplit(".", 1)[0]

      # frontmatter 'role' must equal the basename stem
      if frontmatter.get(FrontmatterKey.ROLE) != stem:
        return False
    elif key == WhenKey.IS_FOLDER_NOTE:
      parts = path.split("/")

      # the note's folder-note-ness (named after its parent dir) must equal the expected
      # boolean — `is_folder_note: false` rejects folder notes, `true` rejects everything else
      if (len(parts) >= 2 and parts[-2] == bn.rsplit(".", 1)[0]) != bool(expected):
        return False
    elif key == WhenKey.FRONTMATTER_HAS:
      # the named key must be present in frontmatter
      if expected not in frontmatter:
        return False
    elif key == WhenKey.FRONTMATTER_MISSING:
      # the named key must be absent from frontmatter
      if expected in frontmatter:
        return False
    elif key.startswith(WhenKey.FRONTMATTER_PREFIX):
      fkey = key.split(".", 1)[1]

      # frontmatter value must equal the expected literal
      if frontmatter.get(fkey) != expected:
        return False
    elif key == WhenKey.CALLBACK:
      # the external callback must report a match
      if not _callback_when(expected, path, frontmatter):
        return False
    else:
      raise IconizeError(WHEN_PREDICATE_UNKNOWN.format(key = key))
  return True


def _callback_dir(vault: Path | None = None) -> Path:
  """
  Return the directory where external callback scripts live for the vault.

  Caches the vault discovered on first call so subsequent lookups skip the walk-up.

  Args:
    vault: Resolved vault root; when None the cached or freshly-discovered vault is used.

  Returns:
    Absolute path to `<vault>/.claude/callbacks`.
  """
  # an absent vault falls back to the memoized one, discovered once
  # waiver: a genuine module-level rebind, not a false positive — this is the one writer of that cache
  global _CALLBACK_VAULT_CACHE  # noqa: PLW0603  # pylint: disable=global-statement
  if vault is None:
    if _CALLBACK_VAULT_CACHE is None:
      _CALLBACK_VAULT_CACHE = find_vault(None)
    vault = _CALLBACK_VAULT_CACHE
  # waiver: filesystem path idiom (.claude/callbacks)
  return vault / ".claude" / "callbacks"


def _invoke_callback(callback_id: str, payload: dict) -> dict | None:
  """
  Invoke an external callback script and return its parsed JSON response.

  The callback resolves from the vault's own callback directory first, so an operator override
  always wins; when the vault copy is missing, resolution falls back to the callback's shipping
  plugin's own tree, letting a registry-shipped matcher's callback work with zero vault setup.
  The resolved script is launched through the interpreter its own first line names and must
  emit valid JSON on stdout. Any failure mode — no shebang, timeout, non-zero exit, non-JSON
  output — is reported on stderr and surfaced to the caller as None.

  Notes:
    - A failure is also reported to the core error ledger as a warning incident of that callback.
    - An answer closes an earlier incident of that callback.
    - Inside a commit-triggered repaint a callback that ran past its time raises instead of answering None, and is
      not waited for or reported again in that run.

  Args:
    callback_id: Filename of the callback script under the callback directory.
    payload: JSON-serializable payload sent to the callback on stdin.

  Returns:
    Parsed JSON response from the callback, or None on any failure.

  Raises:
    CallbackUnansweredError: When the callback did not answer in time inside a commit-triggered repaint.
  """

  # Domain(plugin.boundaries):
  # # An external check is answered by the vault first, its shipping plugin second
  # A rule may hand its condition or its resolution to an external check rather than deciding it inline.
  # That check is looked up first in the vault's own, operator-editable location, exactly the way a
  # personal rule already outranks a plugin's; only when the vault copy is missing does the lookup
  # fall back to the copy the check's own shipping plugin carries. This lets a
  # shipped rule's external check work out of the box with no vault setup at all, while still leaving the
  # operator free to override its behavior locally.

  # the vault's callback dir wins — the operator overrides a shipped callback the same
  # way an operator matcher beats a plugin matcher; the shipping plugin's own tree is
  # the fallback that makes registry callbacks work with zero vault setup
  cb_path = _callback_dir() / callback_id
  if not cb_path.is_file() and _ACTIVE_CB_ROOT is not None:
    # waiver: filesystem path idiom (callbacks/)
    cb_path = _ACTIVE_CB_ROOT / "callbacks" / callback_id

  # guard: callback must exist; how it runs is its own first line's business
  if not cb_path.is_file():
    return None
  try:
    argv = argv_for(cb_path)
  except ShebangError as error:
    _fail_callback(callback_id, f"callback {callback_id!r} unusable: {error}\n")
    return None

  # Domain(obsidian.icon-repaint):
  # # An external check that does not answer in time is not a refusal
  # A rule may ask an external check whether it applies to a note, or what the note should look like.
  # When the check does not answer in time during a commit-triggered repaint, the note's icon is unknown,
  # which is different from the rule saying no. Reading silence as a no would repaint the note as if the
  # rule did not exist. The note therefore keeps the icon it has and is not counted as settled, so a
  # later run tries it again. A check that has hung once is not waited for again in the same run, because
  # waiting on it for every note would use up the time the other notes need.

  # one failure of a hanging callback is enough: it is neither waited for nor reported again in the same run
  session = _ACTIVE_CB_SESSION
  if session is not None and session.is_timed_out(argv):
    raise CallbackUnansweredError(CALLBACK_UNANSWERED.format(callback = callback_id))
  try:
    if session is not None:
      completed = session.run(argv, json.dumps(payload), _CALLBACK_TIMEOUT_SEC)
    else:
      completed = subprocess.run(argv, input = json.dumps(payload), cwd = _CALLBACK_VAULT_CACHE,
                                 capture_output = True, text = True, timeout = _CALLBACK_TIMEOUT_SEC, check = False,
                                 # waiver: stdlib decode-error mode, not a domain constant
                                 encoding = "utf-8", errors = "replace")
  except subprocess.TimeoutExpired as error:
    out = "".join(
      # waiver: stdlib encoding-mode idiom
      stream.decode("utf-8", "replace") if isinstance(stream, bytes) else (stream or "")
      for stream in (error.stdout, error.stderr)
    )
    _fail_callback(callback_id, f"callback {callback_id!r} timed out: {out}\n")

    # a repaint under way leaves the note alone, because an unanswered question is not a "no"
    if session is not None:
      raise CallbackUnansweredError(CALLBACK_UNANSWERED.format(callback = callback_id)) from error
    return None
  except OSError as error:
    _fail_callback(callback_id, f"callback {callback_id!r} failed: {error}\n")
    return None

  # guard: non-zero exit → no result
  if completed.returncode != 0:
    _fail_callback(callback_id, f"callback {callback_id!r}: {completed.stderr}")
    return None
  try:
    answer = json.loads(completed.stdout)
  except json.JSONDecodeError:
    _fail_callback(callback_id, f"callback {callback_id!r} returned non-JSON\n")
    return None

  # an answer proves an earlier failure of this callback cleared
  obsidian_error_report.resolve_marked(_callback_repo(), IncidentKey.CALLBACK_PREFIX + callback_id)
  return answer


def _callback_repo() -> Path:
  """
  Name the repository whose error ledger records the callbacks' failures.

  Returns:
    The root of the checkout the vault this run resolved sits in.
  """
  # the vault the run resolved decides the checkout, never the directory the callback scripts came from
  return _find_repo_root(_CALLBACK_VAULT_CACHE if _CALLBACK_VAULT_CACHE is not None else find_vault(None))


# opt: a vault never moves to another checkout during one run, so its root is looked up once per process
@functools.cache
def _find_repo_root(vault: Path) -> Path:
  """
  Find the root of the checkout a vault sits in.

  Args:
    vault: Resolved vault root.

  Returns:
    The checkout's root; the vault itself outside git.
  """
  # the shared lookup decides the checkout
  return obsidian_locator.query_repo_root(vault)


def _fail_callback(callback_id: str, diagnostic: str) -> None:
  """
  Report one callback that failed to answer.

  Args:
    callback_id: Filename of the failed callback script.
    diagnostic: The line naming how it failed.
  """
  # the line names the failure on the error stream; the ledger carries it
  sys.stderr.write(diagnostic)
  obsidian_error_report.report_marked_warning(_callback_repo(), cause = PluginErrorCause.ICON_CALLBACK_FAILED,
                                              incident = IncidentKey.CALLBACK_PREFIX + callback_id,
                                              detail = diagnostic.strip())


def _callback_when(callback_id: str, path: str, frontmatter: dict) -> bool:
  """
  Ask an external callback whether a `when` clause matches the given file.

  Args:
    callback_id: Filename of the callback under the callback directory.
    path: Vault-relative POSIX path of the candidate file.
    frontmatter: Parsed frontmatter mapping for the candidate file.

  Returns:
    True when the callback explicitly reports `{"match": true}`, False otherwise.
  """
  reply = _invoke_callback(callback_id,
                           { CallbackKey.OP: "when", CallbackKey.PATH: path, CallbackKey.FRONTMATTER: frontmatter })
  return bool(reply and reply.get(CallbackKey.MATCH) is True)


# ----------------------------------------------------------------------------------------
# Matcher engine — `resolve` + base/overlays + emit
# ----------------------------------------------------------------------------------------

def _resolve_field(spec: object, icon_map: dict, frontmatter: dict, basename: str) -> str | None:
  """
  Resolve a single field specification to its concrete string value.

  A spec is either a literal string (with optional `{{...}}` placeholders) or a
  registry-lookup object of the shape `{from, key, field?}`. Returns None when the
  registry lookup misses or returns a non-string value where one is required.

  Args:
    spec: Field specification, literal or lookup object.
    icon_map: Parsed icon-map dict providing the registry root.
    frontmatter: Parsed frontmatter mapping for the candidate file.
    basename: Vault-relative basename used in interpolation.

  Returns:
    The resolved string value, or None when resolution fails.
  """
  if isinstance(spec, str):
    return spec if "{{" not in spec else interpolate(spec, frontmatter, basename)
  if isinstance(spec, dict) and MapKey.FROM in spec:
    reg = lookup_dotted(icon_map, spec[MapKey.FROM])

    # guard: missing or non-dict registry → no value
    if not isinstance(reg, dict):
      return None
    key = interpolate(spec[MapKey.KEY], frontmatter, basename)

    # guard: empty key → no value
    if not key:
      return None
    val = reg.get(key)

    # a key the registry does not hold resolves to no value
    if val is None:
      return None
    field = spec.get(MapKey.FIELD)
    if field is None:
      return val if isinstance(val, str) else None  # flat map
    if isinstance(val, dict):
      return val.get(field)
    return None
  return None


def _build_entry(resolve_spec: dict, icon_map: dict, frontmatter: dict, basename: str, path: str) -> dict | None:
  """
  Execute a `resolve` block and return the resulting icon entry.

  Supports three shapes: a direct `{iconName, iconColor?}` block, a `{base, overlays}`
  composition (overlays are sorted by descending priority, ties broken by declaration
  order via a stable sort), and a `{callback}` external resolution. The `path` argument
  is the full vault-relative path; it is required so overlay `when` blocks with
  `path_glob` or other path-aware predicates evaluate correctly, and it is handed to a
  `{callback}` resolution so the callback can answer from the note's location.

  Args:
    resolve_spec: Resolve block from a matcher entry.
    icon_map: Parsed icon-map dict providing the registry root.
    frontmatter: Parsed frontmatter mapping for the candidate file.
    basename: Vault-relative basename used in interpolation.
    path: Full vault-relative POSIX path of the candidate file.

  Returns:
    Resolved icon entry as `{"iconName": ..., "iconColor"?: ...}` when the resolve block
    names an icon. Returns a colour-only entry (`{"iconColor": ...}`, no name) when the
    block's `iconName` is the self-referential borrow token, which never names an icon of
    its own, or when any other template `iconName` resolves to nothing while a colour did
    resolve — this shape signals the caller to keep walking to the matcher that owns the
    icon. Returns None when nothing could be resolved.
  """
  if IconKey.NAME in resolve_spec or IconKey.COLOR in resolve_spec:
    name = _resolve_field(resolve_spec.get(IconKey.NAME), icon_map, frontmatter, basename)
    color = _resolve_field(resolve_spec.get(IconKey.COLOR), icon_map, frontmatter, basename)

    # a state rule paints the colour and borrows its name through the self-referential
    # token, which says "whatever this note's type gives it" rather than "whatever this note
    # currently carries". Such a rule names no icon at any time, so it hands back the colour alone
    # and the walk goes on to the rule that owns the icon, which re-resolves it from the type.
    if isinstance(resolve_spec.get(IconKey.NAME), str) and _SELF_BORROW_TOKEN in resolve_spec[IconKey.NAME]:
      return { IconKey.COLOR: color } if color else None

    # any other template resolving to nothing still yields its colour, while a lookup spec
    # resolving to nothing yields no entry at all — an unresolved registry key is a broken rule,
    # not a borrowed icon, and a broken rule leaves the note unclaimed
    if not name:
      spec = resolve_spec.get(IconKey.NAME)
      return { IconKey.COLOR: color } if color and isinstance(spec, str) and "{{" in spec else None

    # the rule named a look of its own, optionally carrying a colour to go with it
    entry = { IconKey.NAME: name }
    if color:
      entry[IconKey.COLOR] = color
    return entry

  # Domain(obsidian.icon-resolution):
  # # An icon can be a plain base look, refined by exceptions
  # An icon rule may describe its outcome directly, or as a base look further refined by a list of
  # exceptions. Each exception carries its own condition and its own priority; exceptions are tried from
  # the highest priority down, ties broken by the order they were declared, and the first exception whose
  # condition matches wins outright — its name and color replace the base's own, field by field, rather
  # than blending with it. When no exception matches, the base look stands unchanged. An exception that
  # supplies no name of its own does not decline: once its condition holds it still ends the search,
  # keeps the base's name and replaces only the colour. If the base has no name either, the rule
  # resolves to nothing.

  # a base look, optionally overridden by the first matching overlay
  if MapKey.BASE in resolve_spec:
    base = _build_entry(resolve_spec[MapKey.BASE], icon_map, frontmatter, basename, path)
    overlays = sorted(resolve_spec.get(MapKey.OVERLAYS, []),
                      key = lambda o: -int(o.get(MapKey.PRIORITY, 0)))
    for ov in overlays:
      if eval_when(ov.get(MapKey.WHEN, {}), path, frontmatter):
        entry = dict(base) if base else {}
        if IconKey.NAME in ov:
          entry[IconKey.NAME] = ov[IconKey.NAME]
        if IconKey.COLOR in ov:
          entry[IconKey.COLOR] = ov[IconKey.COLOR]
        return entry if IconKey.NAME in entry else None
    return base

  # a look an external callback computes for this note
  if MapKey.CALLBACK in resolve_spec:
    return _callback_resolve(resolve_spec[MapKey.CALLBACK], frontmatter, icon_map, path)

  # a resolve spec with neither a base nor a callback names no look
  return None


def _callback_resolve(callback_id: str, frontmatter: dict, icon_map: dict, path: str = "") -> dict | None:
  """
  Resolve an icon entry via an external callback.

  The payload carries the candidate's vault-relative path alongside its frontmatter, so a
  callback whose answer depends on where the note sits — which product owns it, which content
  root it falls under — has the same locator a `when` callback is given.

  Args:
    callback_id: Filename of the callback under the callback directory.
    frontmatter: Parsed frontmatter mapping passed to the callback.
    icon_map: Parsed icon-map dict passed to the callback for registry lookups.
    path: Vault-relative POSIX path of the candidate file, passed to the callback.

  Returns:
    Resolved icon entry as `{"iconName": ..., "iconColor"?: ...}`, or None when the
    callback declines to resolve.
  """
  reply = _invoke_callback(callback_id,
                           { CallbackKey.OP: "resolve", CallbackKey.PATH: path,
                             CallbackKey.FRONTMATTER: frontmatter,
                             CallbackKey.ICON_MAP: icon_map })

  # a callback that declines, or returns no name, resolves nothing
  if not reply or not reply.get(IconKey.NAME):
    return None
  entry = { IconKey.NAME: reply[IconKey.NAME] }
  if reply.get(IconKey.COLOR):
    entry[IconKey.COLOR] = reply[IconKey.COLOR]
  return entry


def resolve_matchers(icon_map: dict, path: str, frontmatter: dict) -> list:
  """
  Apply the icon-map matchers to a single file and return the resulting emission list.

  Matchers are tried in descending priority order. The first matcher that both matches and names
  an icon decides the note; a matcher that matches but resolves only a colour carries that colour
  forward to whichever matcher later names the icon, outranking the colour that naming matcher
  carries on its own. When every matching matcher only supplied a colour, that colour applies
  alone. A matcher that matches and resolves nothing at all leaves the note unclaimed.

  Guarantees:
    - Under schema 2 the result is always `[]` or a single-element list `[(self_path, entry)]`;
      callers MUST NOT expect more than one entry.

  Args:
    icon_map: Parsed icon-map dict.
    path: Vault-relative POSIX path of the candidate file.
    frontmatter: Parsed frontmatter mapping for the candidate file.

  Returns:
    Emission list for the candidate file; empty when no matcher applies.
  """

  # Domain(obsidian.icon-resolution):
  # # The first rule that applies decides, and a rule that only paints keeps looking for the look
  # Rules are walked in their combined priority order and the first one whose conditions all hold decides
  # the note, with one exception: a rule that describes a passing state paints a colour over whatever the
  # note already looks like, and says nothing about the look itself. Such a rule keeps its colour and the
  # walk carries on beneath it, until a rule is found that does name a look — the note then wears that
  # look in the colour its state gave it. Nothing lower is consulted once a rule has named a look, and a
  # rule that matches but resolves to nothing at all still leaves the note unclaimed outright: that is a
  # broken rule rather than a rule with nothing to say about appearance. When every rule that claimed the
  # note only painted, the colour alone stands.

  # Contract:
  # The returned list carries at most one entry: under schema 2 the result is always `[]` (no
  # matcher claimed the file, or the claiming matcher resolved nothing) or a single-element
  # list holding the one `(path, entry)` pair the walk settled on. Callers MUST NOT expect
  # more than one entry.

  # the basename is shared across every matcher tried below
  basename = _basename(path)

  # a colour carried down from a state matcher that named no icon, awaiting the rule that names one
  borrowed_color = ""
  # waiver: a genuine module-level rebind — the callback engine reads the active matcher's plugin root from here
  global _ACTIVE_CB_ROOT  # noqa: PLW0603  # pylint: disable=global-statement
  for matcher in icon_map.get(MapKey.MATCHERS, []):
    # a plugin-layer matcher carries its shipping plugin's root for callback resolution
    cb_root = matcher.get(_MATCHER_CB_ROOT)
    _ACTIVE_CB_ROOT = Path(cb_root) if cb_root else None
    try:
      # only a matcher whose when-condition matches this path takes part
      if not eval_when(matcher.get(MapKey.WHEN, {}), path, frontmatter):
        continue
      entry = _build_entry(matcher.get(MapKey.RESOLVE, {}), icon_map, frontmatter, basename, path)

      # a matched rule that resolves to nothing leaves the note unclaimed, no further matchers attempted
      if not entry:
        return []

      # a state matcher that borrows its name resolved a colour and no name — it keeps the
      # colour, and the walk goes on to the rule that owns the icon, whatever the note carries now
      if IconKey.NAME not in entry:
        borrowed_color = borrowed_color or entry.get(IconKey.COLOR, "")
        continue

      # the state's colour outranks the one the naming rule carries — that is what a state rule is
      if borrowed_color:
        entry = { **entry, IconKey.COLOR: borrowed_color }
      return [ (normalize_path(path), entry) ]
    finally:
      _ACTIVE_CB_ROOT = None

  # every rule that claimed the note only painted it; the colour stands on its own
  if borrowed_color:
    return [ (normalize_path(path), { IconKey.COLOR: borrowed_color }) ]
  return []


if __name__ == "__main__":
  sys.exit(main())
