#!/usr/bin/env python3

"""
scaffold_registry — owner of the scaffold registry file of a scope.

Reads, renders and writes the registry file (plugin -> template-path -> [globs]), picks the template a new file
starts from, moves the registry block of the old scaffold rule into the file, and exposes
upsert / remove / list / validate / lookup / migrate-block / sync-plugin / set-entry / drop-entry
as the `lazycortex-core scaffold` subcommand.
"""

from __future__ import annotations

from typing import NamedTuple

import argparse
import fnmatch
import json
import os
import sys
import tomllib
from enum import StrEnum
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import file_sync  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import plugin_locator  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable


REGISTRY_HEADING = "## Registry"
LOCAL_KEY = "_local"
# A plugin's per-group scaffold manifest, one directory below its templates tree.
MANIFEST_NAME = "scaffold.entries.json"
# The plugin-root directory that holds the template groups.
_TEMPLATES_DIR = "templates"
# The registry file, relative to the scope root (the repo root or the operator's home).
_REGISTRY_REL = os.path.join(".claude", "scaffold.registry.json")
# The scaffold rule file, relative to the scope root.
_RULE_REL = os.path.join(".claude", "rules", "lazy-core.scaffold.md")
# The scaffold rule this plugin ships, which replaces a consumer's rule once its block has moved.
_SHIPPED_RULE = str(Path(__file__).resolve().parent.parent / "rules" / "lazy-core.scaffold.md")
# The consumer's template groups, relative to the scope root.
_CONSUMER_TEMPLATES_REL = os.path.join(".claude", "templates")
# The two install scopes a registry can live in.
_SCOPE_PROJECT = "project"
_SCOPE_USER = "user"
# A registry key naming a path under the operator's home.
_HOME_PREFIX = "~/"
# Exit code of a sync whose template write did not verify, the copy primitive's own.
_EXIT_SYNC_FAILED = 3
_FENCE_OPEN = "```yaml"
_FENCE_CLOSE = "```"
# The file that holds the data checker's settings, relative to the scope root, and the path of its line limit.
_PROJECT_TOML = "project.toml"
_LINE_LIMIT_PATH = ( "data", "dcf", "max_line_length" )
# The line limit of a registry file when the scope's settings name none, the data checker's own default.
_DEFAULT_LINE_LIMIT = 117
# The two line endings a registry file can carry.
_LF = "\n"
_CRLF = "\r\n"
# Indentation of one nesting level in a registry file.
_INDENT = "  "
# The separator of glob and path segments, the characters that make a segment a wildcard, and the segment that
# stands for any number of segments.
_SEP = "/"
_WILDCARDS = "*?"
_DEEP = "**"



# ----------------------------------------------------------------------------------------
class _FindingFieldId(StrEnum):
  """
  Keys of one finding that `validate` returns.

  Attributes:
    CODE: The finding's closed-set code.
    SEVERITY: The finding's severity level.
    MSG: The one-line human-readable description of the finding.
  """

  # The finding's closed-set code.
  CODE     = "code"
  # The finding's severity level.
  SEVERITY = "severity"
  # The one-line human-readable description of the finding.
  MSG      = "msg"



# ----------------------------------------------------------------------------------------
class _FindingKind(StrEnum):
  """
  Closed-set codes of the findings that `validate` returns.

  Attributes:
    PARSE_ERROR: The registry file does not parse.
    ORPHAN_KEY: A registry key names a plugin that is not installed.
    BAD_SHAPE: A key's value or a template's glob list has the wrong shape.
    PLUGIN_ROOT_VAR: A template path spells the plugin-root variable instead of a plain path.
    MISSING_TEMPLATE: A template path names no readable file.
    GLOB_OVERLAP: Two keys claim the very same glob.
  """

  # The registry file does not parse.
  PARSE_ERROR      = "parse_error"
  # A registry key names a plugin that is not installed.
  ORPHAN_KEY       = "orphan_key"
  # A key's value or a template's glob list has the wrong shape.
  BAD_SHAPE        = "bad_shape"
  # A template path spells the plugin-root variable instead of a plain path.
  PLUGIN_ROOT_VAR  = "plugin_root_var"
  # A template path names no readable file.
  MISSING_TEMPLATE = "missing_template"
  # Two keys claim the very same glob.
  GLOB_OVERLAP     = "glob_overlap"



# ----------------------------------------------------------------------------------------
class _FindingLevel(StrEnum):
  """
  Severity levels of the findings that `validate` returns.

  Attributes:
    FAIL: A structural defect that refuses the registry.
    WARN: A defect surfaced for a human to judge.
  """

  # A structural defect that refuses the registry.
  FAIL = "FAIL"
  # A defect surfaced for a human to judge.
  WARN = "WARN"



# ----------------------------------------------------------------------------------------
class _FieldId(StrEnum):
  """
  Field names of the JSON reports that the scaffold verbs print.

  Attributes:
    STATUS: The run's outcome word.
    REGISTRY: The registry file the run read or wrote, or the registry a listing returns.
    RULE: The scaffold rule file a migration read or replaced.
    GROUPS: The template groups a plugin ships.
    TEMPLATES: One receipt line per template copied.
    COUNTS: Receipt lines counted per copy state.
    FAILED: Templates whose write did not verify.
    MESSAGE: A one-line explanation of a refusal.
    PLUGIN: The registry key a verb acted on.
    TEMPLATE: The template path a verb acted on.
    FINDINGS: The `validate` findings behind a refusal.
    GROUP: A receipt line's template group.
    FILE: A receipt line's file name.
    STATE: A receipt line's copy state.
  """

  # The run's outcome word.
  STATUS    = "status"
  # The registry file the run read or wrote, or the registry a listing returns.
  REGISTRY  = "registry"
  # The scaffold rule file a migration read or replaced.
  RULE      = "rule"
  # The template groups a plugin ships.
  GROUPS    = "groups"
  # One receipt line per template copied.
  TEMPLATES = "templates"
  # Receipt lines counted per copy state.
  COUNTS    = "counts"
  # Templates whose write did not verify.
  FAILED    = "failed"
  # A one-line explanation of a refusal.
  MESSAGE   = "message"
  # The registry key a verb acted on.
  PLUGIN    = "plugin"
  # The template path a verb acted on.
  TEMPLATE  = "template"
  # The `validate` findings behind a refusal.
  FINDINGS  = "findings"
  # A receipt line's template group.
  GROUP     = "group"
  # A receipt line's file name.
  FILE      = "file"
  # A receipt line's copy state.
  STATE     = "state"



# ----------------------------------------------------------------------------------------
class _RunState(StrEnum):
  """
  Outcome words that the scaffold verbs report as a run's status.

  Attributes:
    CREATED: The registry file did not exist and was created with the key.
    REGISTERED: The key was written into an existing registry.
    UNCHANGED: The registry already held exactly this content.
    ERROR: The registry does not parse and was not written.
    NONE: The plugin ships no scaffold manifest.
    COLLISION: Two manifests declare one template path with different globs.
    REMOVED_ENTRY: One template was dropped and the key still lists others.
    REMOVED_PLUGIN: The last template was dropped, so the key left the registry.
    NOT_FOUND: The key does not list the template.
    REMOVED: A whole key was removed from the registry.
    ABSENT: The registry holds no such key to remove.
    MIGRATED: The block of the old rule moved into the registry file.
    OK: A read-only verb answered.
  """

  # The registry file did not exist and was created with the key.
  CREATED        = "created-and-registered"
  # The key was written into an existing registry.
  REGISTERED     = "registered"
  # The registry already held exactly this content.
  UNCHANGED      = "unchanged"
  # The registry does not parse and was not written.
  ERROR          = "error"
  # The plugin ships no scaffold manifest.
  NONE           = "none"
  # Two manifests declare one template path with different globs.
  COLLISION      = "collision"
  # One template was dropped and the key still lists others.
  REMOVED_ENTRY  = "removed-entry"
  # The last template was dropped, so the key left the registry.
  REMOVED_PLUGIN = "removed-plugin"
  # The key does not list the template.
  NOT_FOUND      = "not-found"
  # A whole key was removed from the registry.
  REMOVED        = "removed"
  # The registry holds no such key to remove.
  ABSENT         = "absent"
  # The block of the old rule moved into the registry file.
  MIGRATED       = "migrated"
  # A read-only verb answered.
  OK             = "ok"



# ----------------------------------------------------------------------------------------
class _SubcommandKind(StrEnum):
  """
  Subcommands of the scaffold CLI.

  Attributes:
    SYNC_PLUGIN: Copy a plugin's templates and register its manifest entries.
    SET_ENTRY: Write one template's globs under one registry key.
    DROP_ENTRY: Drop one template from one registry key.
    UPSERT: Write the whole template map of one registry key.
    REMOVE: Remove one registry key.
    LIST: Print the registry of a scope.
    VALIDATE: Print the findings of the registry of a scope.
    LOOKUP: Print the template a new file starts from.
    MIGRATE_BLOCK: Move the registry block of the old scaffold rule into the registry file.
  """

  # Copy a plugin's templates and register its manifest entries.
  SYNC_PLUGIN   = "sync-plugin"
  # Write one template's globs under one registry key.
  SET_ENTRY     = "set-entry"
  # Drop one template from one registry key.
  DROP_ENTRY    = "drop-entry"
  # Write the whole template map of one registry key.
  UPSERT        = "upsert"
  # Remove one registry key.
  REMOVE        = "remove"
  # Print the registry of a scope.
  LIST          = "list"
  # Print the findings of the registry of a scope.
  VALIDATE      = "validate"
  # Print the template a new file starts from.
  LOOKUP        = "lookup"
  # Move the registry block of the old scaffold rule into the registry file.
  MIGRATE_BLOCK = "migrate-block"



# ----------------------------------------------------------------------------------------
class ManifestCollisionError(ValueError):
  """
  Error raised when two scaffold manifests declare one template path with different globs.

  Attributes:
    key: The contested template path.
    group_a: The group that declared the template path first.
    group_b: The group whose declaration conflicts with the first.
  """

  def __init__(self, key: str, group_a: str, group_b: str) -> None:
    """
    Build the collision error naming the contested template path and both groups.

    Args:
      key: The contested template path.
      group_a: The group that declared the template path first.
      group_b: The group whose declaration conflicts with the first.
    """
    super().__init__(
      f'scaffold-sync: collision — template path "{key}" declared by both group "{group_a}" '
      f'and group "{group_b}" with conflicting globs; resolve before continuing'
    )

    # the parties of the collision, for a caller that reports them on its own terms
    self.key = key
    self.group_a = group_a
    self.group_b = group_b



# ----------------------------------------------------------------------------------------
class MergedManifests(NamedTuple):
  """
  Union of the scaffold manifests that one plugin ships.

  Attributes:
    groups: The template groups that ship a manifest, in alphabetical order.
    entries: The merged map of template paths to glob lists, with template paths kept verbatim.
  """

  # Decision: a NamedTuple, not a frozen dataclass — the module is loaded by file path without a
  # `sys.modules` entry in places, and the dataclass decorator needs that entry to resolve the class.

  # Groups that ship a manifest, alphabetical.
  groups: list[str]
  # Union of every group's template map, keys verbatim.
  entries: dict[str, list[str]]



# ----------------------------------------------------------------------------------------
class _PathForms(NamedTuple):
  """
  Spellings of one file path that registry globs are matched against.

  Attributes:
    project: The path's segments below the repository root, or None for a path outside it.
    user: The path's segments below the operator's home, or None for a path outside it.
    absolute: The segments of the absolute path.
  """

  # Decision: a NamedTuple, not a frozen dataclass — the module is loaded by file path without a
  # `sys.modules` entry in places, and the dataclass decorator needs that entry to resolve the class.

  # Segments below the repository root, None outside it.
  project: list[str] | None
  # Segments below the operator's home, None outside it.
  user: list[str] | None
  # Segments of the absolute path.
  absolute: list[str]


def _locate_block(md: str) -> tuple[list[str], int, int]:
  """
  Return the line list, open-fence index, and close-fence index for the Registry block.

  Locate the single `## Registry` heading, then find the ```yaml fence that follows
  it and its matching closing fence.

  Args:
    md: Full markdown source to search.

  Returns:
    A tuple of (lines, open_idx, close_idx).

  Raises:
    ValueError: If the heading is missing or appears more than once, if no ```yaml
      fence is found under the heading, or if the fence is unterminated.
  """
  lines = md.splitlines()
  headings = [ idx for idx, line in enumerate(lines) if line.strip() == REGISTRY_HEADING ]

  # guard: exactly one Registry heading required
  if len(headings) != 1:
    raise ValueError(
      f"expected exactly one '{REGISTRY_HEADING}' heading, found {len(headings)}"
    )
  head_idx = headings[0]
  open_idx = None
  for pos in range(head_idx + 1, len(lines)):
    if lines[pos].strip() == _FENCE_OPEN:
      open_idx = pos
      break
    if lines[pos].strip() and not lines[pos].startswith("#"):
      break

  # guard: a ```yaml fence must follow the heading
  if open_idx is None:
    raise ValueError("no ```yaml fence found under ## Registry")
  close_idx = None
  for pos in range(open_idx + 1, len(lines)):
    if lines[pos].strip() == _FENCE_CLOSE:
      close_idx = pos
      break

  # guard: the fence must be closed
  if close_idx is None:
    raise ValueError("unterminated ```yaml fence under ## Registry")
  return lines, open_idx, close_idx


def _unquote(val: str) -> str:
  """
  Strip a single layer of surrounding double- or single-quotes from a YAML scalar.

  Args:
    val: Raw scalar string, possibly quoted.

  Returns:
    The unquoted value, or the trimmed input unchanged if it is not quoted.
  """
  val = val.strip()
  if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
    return val[1:-1]
  return val


def _parse_block(md: str) -> dict:
  """
  Parse the `## Registry` yaml block of an old scaffold rule into a registry.

  The shape is rigid: top-level keys at column 0 (`key:`), template paths at
  2-space indent (`path:`), globs at 4-space indent (`- glob`). `{}` means empty.

  A repeated top-level key joins the earlier one, and a repeated template path under one key joins the
  earlier one, with its globs deduplicated.

  Args:
    md: Full markdown source containing exactly one `## Registry` yaml block.

  Returns:
    Nested dict mapping plugin key → template path → list of glob strings.

  Raises:
    ValueError: If the heading, fence, or block structure is invalid.
  """
  # the lines between the fences; a lone `{}` is the empty registry
  lines, open_idx, close_idx = _locate_block(md)
  body = lines[open_idx + 1 : close_idx]
  if [ line for line in body if line.strip() ] == ["{}"]:
    return {}

  # every line is a key, a template path under the current key, or a glob under the current template
  data: dict = {}
  cur_plugin: str | None = None
  cur_path: str | None = None
  for raw in body:
    # guard: skip blank lines
    if not raw.strip():
      continue
    if raw == raw.lstrip():  # column 0 -> top-level key
      # guard: top-level line must end with ':' to be a valid key mapping
      if not raw.rstrip().endswith(":"):
        raise ValueError(f"top-level line is not a 'key:' mapping: {raw!r}")
      cur_plugin = raw.rstrip()[:-1].strip()
      data.setdefault(cur_plugin, {})
      cur_path = None
    elif raw.startswith("    - "):  # 4-space glob item
      # guard: a glob item requires an enclosing template path to be active
      if cur_path is None:
        raise ValueError(f"glob item before any template path: {raw!r}")

      # a glob the template already lists, which a repeated key or template path can bring, is not listed twice
      glob = _unquote(raw[len("    - "):])
      if glob not in data[cur_plugin][cur_path]:
        data[cur_plugin][cur_path].append(glob)
    elif raw.startswith("  ") and not raw.startswith("   "):  # exactly 2-space -> template path
      # guard: a template path requires an enclosing plugin key to be active
      if cur_plugin is None:
        raise ValueError(f"template path before any plugin key: {raw!r}")

      # guard: template path line must end with ':' to be a valid mapping
      if not raw.rstrip().endswith(":"):
        raise ValueError(f"template line is not a 'path:' mapping: {raw!r}")
      cur_path = raw.strip()[:-1].strip()
      data[cur_plugin].setdefault(cur_path, [])
    else:
      raise ValueError(f"unexpected indentation in registry block: {raw!r}")
  return data


def _read(path: str) -> str:
  """
  Read a text file as stored, with no newline translation.

  Args:
    path: File to read.

  Returns:
    The file's text with its line endings untouched.
  """
  # waiver: stdlib file-mode idiom
  with open(path, encoding = "utf-8", newline = "") as fle:
    return fle.read()


def registry_path(root: str) -> str:
  """
  Return the path of the registry file of a scope.

  Args:
    root: Scope root: the repository root or the operator's home.

  Returns:
    The path of the scope's registry file, whether or not the file exists.
  """
  return os.path.join(root, _REGISTRY_REL)


def parse_registry(text: str) -> dict:
  """
  Parse the text of a registry file into a registry.

  The shape of the values is not judged here.

  Args:
    text: Full text of a registry file.

  Returns:
    The registry, its keys in the order of the text.

  Raises:
    ValueError: If the text is not JSON or its top level is not an object.
  """
  registry = json.loads(text)

  # guard: a registry is an object of keys, whatever else parses as JSON is not one
  if not isinstance(registry, dict):
    raise ValueError(f"registry top level is not an object: {type(registry).__name__}")
  return registry


def _render_value(lead: str, value: object, indent: str, tail: str, line_limit: int) -> list[str]:
  """
  Render one value of a registry file as the lines it takes.

  Args:
    lead: The indentation and, for an object member, the quoted key and colon that open the first line.
    value: The value to render.
    indent: The indentation of the line the value opens on.
    tail: A comma when another member or item follows, otherwise empty.
    line_limit: The longest line an array of primitives may take before it is spread one item per line.

  Returns:
    The lines of the value, without line endings.
  """
  inner = indent + _INDENT

  # an object with members takes one line per member between its braces
  if isinstance(value, dict) and value:
    members = list(value.items())
    lines = [ f"{lead}{{" ]
    for idx, ( key, member ) in enumerate(members):
      member_lead = f"{inner}{json.dumps(key, ensure_ascii = False)}: "
      comma = "," if idx < len(members) - 1 else ""
      lines.extend(_render_value(member_lead, member, inner, comma, line_limit))
    return [ *lines, f"{indent}}}{tail}" ]

  # guard: every other value is written on one line; only an array of primitives too long for it is spread
  line = f"{lead}{json.dumps(value, ensure_ascii = False)}{tail}"
  is_nested = isinstance(value, list) and any(isinstance(item, ( dict, list )) for item in value)
  if not isinstance(value, list) or is_nested or len(line) <= line_limit:
    return [ line ]

  # one item per line between the brackets
  body = [ f"{inner}{json.dumps(item, ensure_ascii = False)}{',' if idx < len(value) - 1 else ''}"
           for idx, item in enumerate(value) ]
  return [ f"{lead}[", *body, f"{indent}]{tail}" ]


def render_registry(registry: dict, *, line_limit: int = _DEFAULT_LINE_LIMIT) -> str:
  """
  Render a registry as the text of its file.

  Guarantees:
    - Equal registries with equal key order render to the same text, so a registry that did not change never
      changes its file.
    - Keys and template paths keep the order of the registry.

  Args:
    registry: The registry to render.
    line_limit: The longest line a glob list may take before it is spread one glob per line.

  Returns:
    The file text: LF line endings, two spaces per nesting level, one final newline.
  """

  # Contract:
  # Equal registries with equal key order MUST render to the same text, and keys and template paths keep the
  # order of the registry: a caller that rewrites an unchanged registry relies on getting the bytes already on disk.

  # Domain(install.reconciliation):
  # # The layout of the scaffold registry file
  # The registry file is written in the one layout the project's data checker accepts, so a registry that an
  # install wrote never shows up as a style finding. Every key of an object sits on its own line. A list of globs
  # stays on the line of its template while the whole line fits the project's line limit, and takes one line per
  # glob as soon as it does not. The limit is the data checker's own setting for the repository, so the file follows
  # the repository rather than a fixed width.

  return _LF.join(_render_value("", registry, "", "", line_limit)) + _LF


def read_registry(root: str) -> dict:
  """
  Read the registry of a scope.

  Args:
    root: Scope root: the repository root or the operator's home.

  Returns:
    The registry of the scope's file; an empty registry when the scope has no file.

  Raises:
    ValueError: If the file is not JSON or its top level is not an object.
    OSError: If the file exists and cannot be read.
  """
  # guard: a scope without a registry file registers nothing
  if not os.path.exists(registry_path(root)):
    return {}
  return parse_registry(_read(registry_path(root)))


def _read_line_limit(root: str) -> int:
  """
  Read the line limit the data checker applies in a scope.

  Args:
    root: Scope root whose settings file is read.

  Returns:
    The limit the scope's settings name; the checker's default when the file, the key or a usable value is missing.
  """
  # guard: a scope without readable settings keeps the default limit
  try:
    # waiver: stdlib file-mode idiom
    with open(os.path.join(root, _PROJECT_TOML), "rb") as fle:
      node: object = tomllib.load(fle)
  except ( OSError, tomllib.TOMLDecodeError ):
    return _DEFAULT_LINE_LIMIT

  # walk down to the key; a table that is missing or of another shape leaves the default in force
  for name in _LINE_LIMIT_PATH:
    node = node.get(name) if isinstance(node, dict) else None
  return node if isinstance(node, int) and node > 0 else _DEFAULT_LINE_LIMIT


def write_registry(root: str, registry: dict) -> bool:
  """
  Write the registry of a scope as its whole file.

  Guarantees:
    - A file that already holds exactly the rendered text is left untouched, its modification time included.
    - A file with CRLF line endings keeps CRLF throughout; a new file and an LF file are written with LF.

  Notes:
    - Creates the scope's settings directory and the file when they are absent.

  Args:
    root: Scope root: the repository root or the operator's home.
    registry: The registry to store.

  Returns:
    True when the file was created or rewritten, False when it already held the text.
  """

  # Contract:
  # A file that already holds exactly the rendered text MUST be left untouched, so a repeated install leaves no
  # modified file in the tree.

  # Contract:
  # A file with CRLF line endings MUST keep CRLF throughout; a new file and an LF file are written with LF.

  # Domain(install.reconciliation):
  # # The scaffold registry is rewritten whole and only when it changed
  # The registry of a scope is one tracked data file, and every change to it rewrites the file as a whole from the
  # registry's content. The same content always gives the same bytes, so installing again, or setting an entry
  # that is already there, leaves the file exactly as it was and the working tree clean. A change to one key
  # changes that key's lines only, because the other keys render to the lines they already had. The file keeps the
  # line ending it was checked out with.

  # the text the registry renders to, in the line ending the file already has
  path = registry_path(root)
  current = _read(path) if os.path.exists(path) else None
  text = render_registry(registry, line_limit = _read_line_limit(root))
  if current is not None and _CRLF in current:
    text = text.replace(_LF, _CRLF)

  # guard: a file that already holds the text is not rewritten
  if text == current:
    return False
  _atomic_write(path, text)
  return True


def read_installed_plugins(start: str) -> frozenset[str] | None:
  """
  Return the names of the plugins installed for a scope, or None when the install registry cannot be read.

  Args:
    start: The scope root: a repo, whose main checkout's and the user's installs count, or the operator's home.

  Returns:
    The bare names of the plugins installed for that repo or for the user; None when the install
    registry file is absent or cannot be read as a JSON object.
  """
  # guard: a registry that is absent, or cannot be read as an object, says nothing about what is installed
  if plugin_locator.read_registry() is None:
    return None
  return frozenset(plugin_locator.installed_plugin_roots(Path(start)))


def _is_template_readable(path: str, base_dir: str) -> bool:
  """
  Report whether a registered template path resolves to a readable file in the consumer's tree.

  Args:
    path: Template path exactly as the registry records it.
    base_dir: Consumer-scope root that a relative path is resolved against.

  Returns:
    True when the resolved path names an existing, readable file.
  """
  resolved = os.path.expanduser(path) if path.startswith("~") else os.path.join(base_dir, path)
  return os.path.isfile(resolved) and os.access(resolved, os.R_OK)


def validate(registry: dict, *, base_dir: str | None = None, installed: frozenset[str] | None = None) -> list[dict]:
  """
  Return a list of findings for a registry; an empty list means the registry is clean.

  Reports every problem found in the registry as a coded finding; the finding codes name the problem kinds.

  Guarantees:
    - Every finding this function adds for a template that is missing on disk or for a
      key that matches no installed plugin carries severity `WARN`, never `FAIL`.

  Args:
    registry: The registry to judge, as parsed from its file.
    base_dir: Consumer-scope root for resolving template paths; None skips the
      on-disk existence check entirely.
    installed: Names of the installed plugins; None skips the orphan-key check entirely.

  Returns:
    A list of finding dicts, each with keys `code`, `severity` (`"FAIL"` or `"WARN"`),
    and `msg`. Returns an empty list when the registry is structurally valid and no
    overlaps, missing templates, or orphan keys are detected.
  """

  # Contract:
  # A missing-template finding and an orphan-key finding MUST both carry severity `WARN`:
  # neither is a precondition for authoring a file, so neither may block a caller that
  # refuses only on `FAIL`.

  # Domain(install.reconciliation):
  # # A scaffold template path always lives in the consumer's own tree
  # A registered template path names where a scaffolded file will be authored inside the
  # consumer's own tree — a project's own template directory or the operator's global one —
  # never inside the shipping plugin's installed directory. A path built from a variable that
  # only resolves inside a plugin's own tree therefore names nothing a consumer could ever
  # reach, and is rejected outright rather than merely warned about. Two different registered
  # keys claiming the very same glob is a softer problem: both stay valid on their own, only
  # the choice between them for one shared path becomes ambiguous, so it is surfaced for a
  # human to judge instead of treated as a structural defect.

  # Domain(install.reconciliation):
  # # A registry defect is reported, never a precondition
  # A registry may name a template that is missing or unreadable on disk, and it may carry a key
  # for a plugin that is no longer installed. Neither stops an author from writing the file whose
  # path the entry matches, and neither licenses substituting a neighbouring template in the
  # missing one's place — the registry exists to point at a starting draft, not to gate authoring.
  # Both conditions are therefore surfaced to the operator as warnings through the same reporting
  # channel that carries glob shadowing, and a caller that refuses only on structural defects goes
  # on working unimpeded.

  findings: list[dict] = []

  # every key is scanned on its own, and the globs it claims are kept for the cross-key pass below
  globs_by_key: dict[str, set] = {}
  for plugin, entries in registry.items():
    # a key naming a plugin nobody installed is leftover registration, not a structural defect
    if installed is not None and plugin != LOCAL_KEY and plugin not in installed:
      findings.append({
        _FindingFieldId.CODE: _FindingKind.ORPHAN_KEY,
        _FindingFieldId.SEVERITY: _FindingLevel.WARN,
        _FindingFieldId.MSG: f"{plugin}: registry key matches no installed plugin",
      })

    # guard: top-level value must be a dict (mapping of template paths)
    if not isinstance(entries, dict):
      findings.append({
        _FindingFieldId.CODE: _FindingKind.BAD_SHAPE,
        _FindingFieldId.SEVERITY: _FindingLevel.FAIL,
        _FindingFieldId.MSG: f"{plugin} not a mapping",
      })
      continue
    gset: set = set()
    for path, globs in entries.items():
      if "${CLAUDE_PLUGIN_ROOT}" in path:
        findings.append({
          _FindingFieldId.CODE: _FindingKind.PLUGIN_ROOT_VAR,
          _FindingFieldId.SEVERITY: _FindingLevel.FAIL,
          _FindingFieldId.MSG: f"{plugin}: template path uses ${{CLAUDE_PLUGIN_ROOT}}: {path}",
        })
      # a plugin-root path resolves nowhere by design, so only a plain path is looked for on disk
      elif base_dir is not None and not _is_template_readable(path, base_dir):
        findings.append({
          _FindingFieldId.CODE: _FindingKind.MISSING_TEMPLATE,
          _FindingFieldId.SEVERITY: _FindingLevel.WARN,
          _FindingFieldId.MSG: f"{plugin}: template missing or unreadable: {path}",
        })

      # guard: glob list must be a list
      if not isinstance(globs, list):
        findings.append({
          _FindingFieldId.CODE: _FindingKind.BAD_SHAPE,
          _FindingFieldId.SEVERITY: _FindingLevel.FAIL,
          _FindingFieldId.MSG: f"{plugin}/{path}: globs not a list",
        })
        continue
      gset.update(glob for glob in globs if isinstance(glob, str))
    globs_by_key[plugin] = gset

  # two keys claiming the very same glob are surfaced for a human to judge
  # limit: identical spellings only, compare glob coverage if differently spelled clashes start to matter
  keys = list(globs_by_key)
  for idx_a, key_a in enumerate(keys):
    for idx_b in range(idx_a + 1, len(keys)):
      common = globs_by_key[key_a] & globs_by_key[keys[idx_b]]
      if common:
        findings.append({
          _FindingFieldId.CODE: _FindingKind.GLOB_OVERLAP,
          _FindingFieldId.SEVERITY: _FindingLevel.WARN,
          _FindingFieldId.MSG: f"{key_a} and {keys[idx_b]} share globs: {sorted(common)}",
        })
  return findings


def merge_manifests(install_path: str) -> MergedManifests:
  """
  Merge every scaffold manifest that a plugin ships into one template map.

  A plugin without a templates tree yields no groups and no entries. A template path that two groups declare with
  identical globs counts as one entry.

  Args:
    install_path: Root directory of the installed plugin.

  Returns:
    The groups that contributed a manifest and the merged map of template paths to glob lists.

  Raises:
    ManifestCollisionError: If two groups declare one template path with different globs.
  """
  templates_dir = os.path.join(install_path, _TEMPLATES_DIR)

  # guard: a plugin without a templates tree ships no scaffold entries at all
  if not os.path.isdir(templates_dir):
    return MergedManifests(groups = [], entries = {})

  # a manifest sits exactly one directory below templates/, so a flat listing finds every one
  groups = sorted(
    name for name in os.listdir(templates_dir)
    if os.path.isfile(os.path.join(templates_dir, name, MANIFEST_NAME))
  )

  # every group's map joins the union; a key two groups declare differently stops the merge
  entries: dict[str, list[str]] = {}
  owner: dict[str, str] = {}
  for group in groups:
    with open(os.path.join(templates_dir, group, MANIFEST_NAME), encoding = "utf-8") as fle:
      # waiver: external manifest schema field name, not an internal key
      templates = json.load(fle).get("templates", {})
    for key, globs in templates.items():
      # guard: a key another group already declared with different globs is a collision
      if key in entries and entries[key] != globs:
        raise ManifestCollisionError(key, owner[key], group)
      entries[key] = globs
      owner.setdefault(key, group)

  # the groups that contributed and their merged map
  return MergedManifests(groups = groups, entries = entries)


def _resolve_local_key(key: str, *, scope_base: str, home: str) -> str:
  """
  Resolve a template path that the registry records into an absolute path.

  Args:
    key: Template path exactly as the registry records it.
    scope_base: Scope root that a relative template path is resolved against.
    home: The operator's home directory, which a `~/` template path is resolved against.

  Returns:
    The path of the template in the consumer's tree.
  """
  # a home-relative key names the operator's home whatever the scope; any other key is scope-relative
  if key.startswith(_HOME_PREFIX):
    return os.path.join(home, key[len(_HOME_PREFIX):])
  return os.path.join(scope_base, key)


def _join_findings(findings: list[dict]) -> str:
  """
  Join the messages of findings into one line.

  Args:
    findings: Findings as `validate` returns them.

  Returns:
    The finding messages separated by semicolons.
  """
  # one line naming every finding, for the run's message field
  return "; ".join(fnd[_FindingFieldId.MSG] for fnd in findings)


def _parse_finding(error: Exception) -> dict:
  """
  Build the finding for a registry file that cannot be read as a registry.

  Args:
    error: The failure the read raised.

  Returns:
    A `FAIL` finding carrying the parse-error code and the failure's text.
  """
  return {
    _FindingFieldId.CODE: _FindingKind.PARSE_ERROR,
    _FindingFieldId.SEVERITY: _FindingLevel.FAIL,
    _FindingFieldId.MSG: str(error),
  }


def validate_scope(root: str) -> list[dict]:
  """
  Return the findings for the registry file of a scope; an empty list means the registry is clean.

  A scope without a registry file has no finding. A file that does not parse is reported as that one defect.

  Args:
    root: Scope root: the repository root or the operator's home.

  Returns:
    The findings of the scope's registry, templates resolved against the scope and keys compared with the plugins
    installed for it.
  """
  # guard: a file that does not parse has no entries to judge, so that one defect is the whole report
  try:
    registry = read_registry(root)
  except ( OSError, ValueError ) as error:
    return [ _parse_finding(error) ]
  return validate(registry, base_dir = root, installed = read_installed_plugins(root))


def _fail_findings(registry: dict) -> list[dict]:
  """
  Return the structural defects of a registry.

  Args:
    registry: The registry to judge.

  Returns:
    The findings of severity `FAIL`; an empty list when the registry is fit to be written.
  """
  # only a structural defect refuses a write; warnings are the operator's to judge
  return [ fnd for fnd in validate(registry) if fnd[_FindingFieldId.SEVERITY] == _FindingLevel.FAIL ]


def upsert(root: str, plugin: str, entries: dict) -> dict:
  """
  Register one plugin's template map in the registry of a scope, creating the file when it is absent.

  Guarantees:
    - A registry file that does not parse, or that has `FAIL` findings, is reported with status `error` and is
      never rewritten.
    - A registry that already holds exactly these entries under the key leaves the file untouched and is reported
      with status `unchanged`.
    - The value of every other key stays as it is, and the key keeps its place; a new key joins after the others.

  Args:
    root: Scope root: the repository root or the operator's home.
    plugin: Registry key to write.
    entries: Mapping of template paths to lists of glob strings for the key.

  Returns:
    A report holding the outcome word under `status` and the registry key under `plugin`; a registry that cannot
    be used adds the defects under `findings`.
  """

  # Contract:
  # A registry file that does not parse, or that has FAIL findings, is reported with status `error`
  # and NEVER rewritten.

  # Contract:
  # A registry that already holds exactly these entries under the key leaves the file untouched
  # and is reported with status `unchanged`.

  # Contract:
  # The value of every other key MUST stay as it is, and the key keeps its place; a new key joins after the others.

  # Domain(install.reconciliation):
  # # A registry key belongs to one writer
  # Every key of the scaffold registry has one owner: a plugin writes the key that carries its name, and the
  # operator's own entries live under the local key. Registering a plugin's templates replaces the whole value of
  # that plugin's key and nothing else, so no writer can change, drop or reorder what another one registered. A
  # key keeps the place it first arrived at, and a key that is new joins after those already there.

  # the registry as it stands; a file that cannot be read or does not parse is never rewritten
  is_new = not os.path.exists(registry_path(root))
  try:
    current = read_registry(root)
  except ( OSError, ValueError ) as error:
    errs = [ _parse_finding(error) ]
    return { _FieldId.STATUS: _RunState.ERROR, _FieldId.PLUGIN: plugin, _FieldId.FINDINGS: errs }

  # guard: a registry with a structural defect is never rewritten either
  if errs := _fail_findings(current):
    return { _FieldId.STATUS: _RunState.ERROR, _FieldId.PLUGIN: plugin, _FieldId.FINDINGS: errs }

  # guard: a registry that already holds these entries leaves its file alone
  if not is_new and current.get(plugin) == entries:
    return { _FieldId.STATUS: _RunState.UNCHANGED, _FieldId.PLUGIN: plugin }

  # the key takes the entries whole, in the place it already has or after the other keys
  write_registry(root, { **current, plugin: entries })
  return { _FieldId.STATUS: _RunState.CREATED if is_new else _RunState.REGISTERED, _FieldId.PLUGIN: plugin }


def set_entry(registry: dict, plugin: str, template: str, globs: list[str]) -> dict:
  """
  Return a registry with one template's globs set under one key.

  The key's other templates stay as they are; the named template takes the new globs whole, and a key that does
  not exist yet is created. The given registry is not changed.

  Args:
    registry: The registry to start from.
    plugin: Registry key to write under.
    template: Template path to set.
    globs: Glob strings the template takes.

  Returns:
    The new registry.
  """
  # the key's other templates stay; this one takes the new globs whole
  held = registry.get(plugin)
  return { **registry, plugin: { **(held if isinstance(held, dict) else {}), template: list(globs) } }


def drop_entry(registry: dict, plugin: str, template: str) -> tuple[dict, bool]:
  """
  Return a registry without one template under one key.

  A key left with no template leaves the registry instead of staying empty. A template that the key does not list
  leaves the registry as it is. The given registry is not changed.

  Args:
    registry: The registry to start from.
    plugin: Registry key to drop from.
    template: Template path to drop.

  Returns:
    The new registry and whether the key listed the template.
  """
  held = registry.get(plugin)

  # guard: a template the key does not list leaves the registry as it is
  if not isinstance(held, dict) or template not in held:
    return registry, False

  # the key without the template; a key left with no template disappears instead of staying empty
  rest = { path: globs for path, globs in held.items() if path != template }
  if rest:
    return { **registry, plugin: rest }, True
  return { key: entries for key, entries in registry.items() if key != plugin }, True


def _segments_under(path: str, root: str) -> list[str] | None:
  """
  Split a path into its segments below a root directory.

  Args:
    path: Absolute path with every symlink resolved.
    root: Directory the path is taken relative to, under whichever spelling.

  Returns:
    The path's segments below the root; None when the path is the root itself or lies outside it.
  """
  # the root is compared under its real spelling, as the path is
  prefix = os.path.realpath(root) + os.sep

  # guard: a path outside the root has no spelling relative to it
  if not path.startswith(prefix):
    return None
  return path[len(prefix):].split(os.sep)


def _path_forms(path: str, repo_root: str, home: str) -> _PathForms:
  """
  Work out the spellings of a file path that registry globs are matched against.

  Args:
    path: Path of the file: relative to the repository root, absolute, or `~/`-prefixed.
    repo_root: Root of the repository a relative path is resolved against.
    home: The operator's home directory, which a `~/` path is resolved against.

  Returns:
    The path's project, user and absolute spellings.
  """
  # a `~/` path names the operator's home; any other is taken against the repository root, an absolute one as it is.
  # Symlinks are resolved, so a file gets the same spellings whichever directory link its path was written through
  anchored = os.path.join(home, path[len(_HOME_PREFIX):]) if path.startswith(_HOME_PREFIX) else path
  absolute = os.path.realpath(os.path.join(repo_root, anchored))
  return _PathForms(
    project = _segments_under(absolute, repo_root), user = _segments_under(absolute, home),
    absolute = absolute.split(os.sep),
  )


def _is_segment_match(pattern: list[str], segments: list[str]) -> bool:
  """
  Report whether glob segments match path segments one for one.

  A `**` segment stands for any number of path segments, none included; `*` and `?` stay inside one segment.

  Args:
    pattern: The glob's segments.
    segments: The path's segments.

  Returns:
    True when the whole path is matched by the whole glob.
  """
  # guard: a glob that ran out matches only a path that ran out too
  if not pattern:
    return not segments

  # a deep segment takes any number of leading path segments, none included
  if pattern[0] == _DEEP:
    return any(_is_segment_match(pattern[1:], segments[skip:]) for skip in range(len(segments) + 1))

  # any other segment matches exactly one path segment
  return (bool(segments) and fnmatch.fnmatchcase(segments[0], pattern[0])
          and _is_segment_match(pattern[1:], segments[1:]))


def _is_glob_match(glob: str, forms: _PathForms) -> bool:
  """
  Report whether a registry glob matches a file path.

  Args:
    glob: Glob exactly as the registry records it.
    forms: The path's spellings.

  Returns:
    True when the glob matches the spelling of the path it is written against.
  """
  # a `~/` glob is written against the operator's home
  if glob.startswith(_HOME_PREFIX):
    return forms.user is not None and _is_segment_match(glob[len(_HOME_PREFIX):].split(_SEP), forms.user)

  # any other glob is written against the repository root
  if forms.project is not None:
    return _is_segment_match(glob.split(_SEP), forms.project)

  # a path outside the repository is reached only by a glob open at its head
  return glob.startswith(_DEEP + _SEP) and _is_segment_match(glob.split(_SEP), forms.absolute)


def _find_all_globs(registry: dict) -> list[tuple[str, str, str]]:
  """
  List the well-formed glob entries of a registry.

  Args:
    registry: The registry to walk; values of the wrong shape are skipped.

  Returns:
    One `(key, template, glob)` triple per glob, in the order of the registry.
  """
  # a key that is not a mapping, a glob list that is not a list and a glob that is not text are all passed over
  return [
    ( key, template, glob )
    for key, entries in registry.items() if isinstance(entries, dict)
    for template, globs in entries.items() if isinstance(globs, list)
    for glob in globs if isinstance(glob, str)
  ]


def lookup(path: str, *, repo_root: str, home: str) -> str | None:
  """
  Pick the template a new file starts from.

  Reads the registry of the repository and the registry of the operator's home and answers with the template of
  the most specific glob that matches the path.

  Guarantees:
    - A registry file that cannot be read, and an entry of the wrong shape, never raise and never hide the
      entries beside them.
    - When the template of the winning glob is missing or unreadable the answer is None, never the template of a
      less specific glob.

  Args:
    path: Path of the new file: relative to the repository root, absolute, or `~/`-prefixed.
    repo_root: Root of the repository.
    home: The operator's home directory.

  Returns:
    The path of the template to start from, or None when no glob matches or the winner's template cannot be read.
  """

  # Contract:
  # A registry file that cannot be read, and an entry of the wrong shape, MUST NOT raise and MUST NOT hide the
  # entries beside them: a broken registry never blocks the author of a new file.

  # Contract:
  # When the template of the winning glob is missing or unreadable the answer MUST be None, never the template
  # of a less specific glob.

  # Domain(install.reconciliation):
  # # Which template a new file starts from
  # A new file starts from the template of the most specific registered glob that matches its path, looked for in
  # the repository's registry and in the operator's own. Specificity is a total order walked step by step, stopping
  # at the first step that separates two globs: the glob with more path segments free of wildcards wins; on a tie,
  # the glob with more characters that are not wildcards; on a tie, an entry the operator registered locally over
  # a plugin's; on a tie, the repository's registry over the operator's home registry. A glob written from the
  # home directory matches files under the home, any other glob matches files of the repository, and a file outside
  # both is reached only by a glob that starts with a segment standing for any depth. A registry that is broken
  # never blocks the author: an unreadable registry and a malformed entry are passed over, and a winning entry
  # whose template is missing gives no template at all, so the file is written freely rather than from a
  # neighbour's template.

  # every well-formed glob of both registries that matches the path competes; the highest rank wins, the first
  # of equals kept, and the starting rank lies below any a glob can reach
  forms = _path_forms(path, repo_root, home)
  best_rank = ( -1, -1, False, False )
  best: tuple[str, str] | None = None
  for is_project, base in ( ( True, repo_root ), ( False, home ) ):
    # guard: a registry that cannot be read is passed over, the other one still answers
    try:
      registry = read_registry(base)
    except ( OSError, ValueError ):
      continue

    # a match is ranked by wildcard-free segments, literal characters, the local key, then the project registry
    for key, template, glob in _find_all_globs(registry):
      if not _is_glob_match(glob, forms):
        continue
      rank = (
        sum(1 for segment in glob.split(_SEP) if not any(char in segment for char in _WILDCARDS)),
        sum(1 for char in glob if char not in _WILDCARDS), key == LOCAL_KEY, is_project,
      )
      if rank > best_rank:
        best_rank = rank
        best = ( template, base )

  # guard: no glob matched, so the file is written freely
  if best is None:
    return None

  # the winner's template answers only when it can be read
  resolved = _resolve_local_key(best[0], scope_base = best[1], home = home)
  return resolved if os.path.isfile(resolved) and os.access(resolved, os.R_OK) else None


def _merge_block(held: dict, block: dict) -> dict:
  """
  Add the entries of an old rule block to a registry without overriding what the registry holds.

  Args:
    held: The registry of the scope's file.
    block: The registry parsed from the old rule block.

  Returns:
    A new registry: every key and template of the file as it is, plus the block's keys and templates it lacks.
  """
  merged = dict(held)

  # a key only the block holds joins whole; under a shared key only the templates the file lacks join
  for key, entries in block.items():
    current = merged.get(key)
    if current is None:
      merged[key] = entries
    elif isinstance(current, dict):
      merged[key] = { **current, **{ path: globs for path, globs in entries.items() if path not in current } }
  return merged


def migrate_block(root: str, shipped_rule: str) -> dict:
  """
  Move the registry block of a scope's old scaffold rule into the scope's registry file.

  The block's entries join the registry file and the rule is replaced by the shipped rule, which carries no block.

  Guarantees:
    - A scope with no rule file, or with a rule that carries no registry block, is left exactly as it is.
    - What the registry file already holds wins: the block adds only the keys and templates the file lacks.
    - A block or a registry file that does not parse ends the run before anything is written.

  Notes:
    - Writes the scope's registry file and replaces the scope's scaffold rule file.

  Args:
    root: Scope root: the repository root or the operator's home.
    shipped_rule: Path of the scaffold rule the plugin ships.

  Returns:
    A report holding the outcome word under `status`, the registry path and the rule path; a refusal adds a
    one-line explanation under `message`.
  """

  # Contract:
  # A scope with no rule file, or with a rule that carries no registry block, MUST be left exactly as it is.

  # Contract:
  # What the registry file already holds wins: the block adds only the keys and templates the file lacks.

  # Contract:
  # A block or a registry file that does not parse MUST end the run before anything is written.

  # Domain(install.reconciliation):
  # # The registry moves out of the old rule once
  # An earlier version kept the scaffold registry as a block inside the scaffold rule itself. Before the rule is
  # replaced by the one without a block, the block's entries move into the registry file, the operator's local
  # entries included, because replacing the rule first would erase them. The move happens once: a rule that no
  # longer carries a block is left alone. The block only completes the file and never overrides it, so entries
  # registered in the file since then keep their globs. An old block is healed rather than refused where it can
  # be: a key written twice is read as one key. A block or a file that cannot be read stops the move with both
  # files untouched.

  # the files of the scope and the report every outcome shares
  rule = os.path.join(root, _RULE_REL)
  report: dict = {
    _FieldId.STATUS: _RunState.UNCHANGED, _FieldId.REGISTRY: registry_path(root), _FieldId.RULE: rule,
  }

  # guard: a scope without the rule has nothing to move
  if not os.path.isfile(rule):
    return report

  # guard: a rule without the block is already the new one
  text = _read(rule)
  if not any(line.strip() == REGISTRY_HEADING for line in text.splitlines()):
    return report

  # everything is read before anything is written, so a failure leaves both files as they were
  try:
    merged = _merge_block(read_registry(root), _parse_block(text))
    shipped = _read(shipped_rule)
  except ( OSError, ValueError ) as error:
    return { **report, _FieldId.STATUS: _RunState.ERROR, _FieldId.MESSAGE: str(error) }

  # the registry lands first: a run cut short after it finds the block still in the rule and merges again
  write_registry(root, merged)
  _atomic_write(rule, shipped)
  return { **report, _FieldId.STATUS: _RunState.MIGRATED }


def _sync_groups(install_path: str, scope_base: str, merged: MergedManifests, protected: frozenset[str],
                 result: dict) -> None:
  """
  Copy a plugin's template groups into the consumer's tree and record the receipts in the run's report.

  Notes:
    - Adds one line per copied template to the report's template list and counts the lines per copy state.
    - Names every template whose write did not verify in the report's failed list.

  Args:
    install_path: Root directory of the installed plugin.
    scope_base: Scope root that holds the consumer's template groups.
    merged: The plugin's merged manifests.
    protected: Normalized paths of the operator's own templates, which a copy never overwrites.
    result: Run report to extend.
  """
  # each group's shipped templates are copied over stale ones, the manifest itself excluded
  for group in merged.groups:
    receipt = file_sync.sync_dir(
      os.path.join(install_path, _TEMPLATES_DIR, group),
      os.path.join(scope_base, _CONSUMER_TEMPLATES_REL, group),
      excludes = frozenset({ MANIFEST_NAME }), copy_diverged = True, protected = protected,
    )

    # every receipt line is reported, counted by state, and a write that did not verify is named
    for entry in receipt:
      state = entry[file_sync.KEY_STATE]
      name = entry[file_sync.KEY_FILE]
      result[_FieldId.TEMPLATES].append({ _FieldId.GROUP: group, _FieldId.FILE: name, _FieldId.STATE: state })
      result[_FieldId.COUNTS][state] = result[_FieldId.COUNTS].get(state, 0) + 1
      if state == file_sync.STATE_FAILED:
        result[_FieldId.FAILED].append(f"{group}/{name}")


def sync_plugin(plugin: str, install_path: str, *, scope: str, repo_root: str, home: str) -> dict:
  """
  Copy a plugin's scaffold templates into a consumer scope and register their globs.

  Guarantees:
    - A registry that does not parse, a collision between the plugin's manifests, or a plugin that ships no manifest
      ends the run before any template or the registry file is written.
    - A template the operator registered as their own is never overwritten by a namesake the plugin ships.

  Notes:
    - Copies the template groups into the scope's templates tree and writes the registry file.

  Args:
    plugin: Registry key to register the plugin's templates under.
    install_path: Root directory of the installed plugin.
    scope: Install scope, `project` or `user`.
    repo_root: Root of the repository that a `project` scope writes into.
    home: The operator's home directory, which a `user` scope writes into.

  Returns:
    A report holding the outcome word under `status`, the registry path, the groups copied, one line per template,
    the line counts per copy state, the templates whose write did not verify, and a one-line message that explains
    a refusal.
  """

  # Contract:
  # A registry that does not parse, a collision between the plugin's manifests, or a plugin that ships no manifest
  # MUST end the run before anything is written: neither a template nor the registry file is touched.

  # Contract:
  # A template the operator registered under the `_local` key MUST NEVER be overwritten by a namesake
  # the plugin ships.

  # scope root and registry path the run works against
  scope_base = home if scope == _SCOPE_USER else repo_root
  result: dict = {
    _FieldId.STATUS: "", _FieldId.REGISTRY: registry_path(scope_base), _FieldId.GROUPS: [], _FieldId.TEMPLATES: [],
    _FieldId.COUNTS: {}, _FieldId.FAILED: [], _FieldId.MESSAGE: "",
  }

  # guard: a registry file that cannot be read is never written, so nothing else is written either
  try:
    current = read_registry(scope_base)
  except ( OSError, ValueError ) as error:
    result.update({ _FieldId.STATUS: _RunState.ERROR, _FieldId.MESSAGE: str(error) })
    return result

  # guard: a registry with a structural defect is never written, so nothing else is written either
  if errs := _fail_findings(current):
    result.update({ _FieldId.STATUS: _RunState.ERROR, _FieldId.MESSAGE: _join_findings(errs) })
    return result

  # the operator's own `_local` templates are never overwritten by a namesake the plugin ships
  protected = frozenset(
    file_sync.norm_path(_resolve_local_key(key, scope_base = scope_base, home = home))
    for key in current.get(LOCAL_KEY) or {}
  )

  # every manifest is merged before anything is written, so a collision leaves the consumer untouched
  try:
    merged = merge_manifests(install_path)
  except ManifestCollisionError as error:
    result.update({ _FieldId.STATUS: _RunState.COLLISION, _FieldId.MESSAGE: str(error) })
    return result

  # guard: a plugin shipping no manifest has nothing to copy and nothing to register
  if not merged.groups:
    message = f"no {MANIFEST_NAME} manifests found under `{install_path}/{_TEMPLATES_DIR}/`"
    result.update({ _FieldId.STATUS: _RunState.NONE, _FieldId.MESSAGE: message })
    return result

  # the templates land first, then the merged map lands under the plugin's own key
  result[_FieldId.GROUPS] = merged.groups
  _sync_groups(install_path, scope_base, merged, protected, result)
  outcome = upsert(scope_base, plugin, merged.entries)

  # the registry outcome is the run's status
  result[_FieldId.STATUS] = outcome[_FieldId.STATUS]
  if outcome.get(_FieldId.FINDINGS):
    result[_FieldId.MESSAGE] = _join_findings(outcome[_FieldId.FINDINGS])
  return result


def _atomic_write(path: str, text: str) -> None:
  """
  Write `text` to `path` atomically via a same-directory temp file.

  Creates the parent directory if absent. The write is completed by an
  atomic rename so a concurrent reader never observes a partial file.

  Args:
    path: Destination file path (created or overwritten).
    text: Full text content to write.
  """
  # the shared writer keeps the file's mode and writes through a symlink to its real target
  runtime_state.atomic_write_text(Path(path), text)


def _emit(obj: dict) -> int:
  """
  Serialise `obj` as JSON to stdout and return a shell exit code.

  Args:
    obj: Result dict to emit.

  Returns:
    1 when the dict's `status` is `error`, otherwise 0.
  """
  print(json.dumps(obj))
  return 1 if obj.get(_FieldId.STATUS) == _RunState.ERROR else 0


def _load_entries(arg: str) -> dict:
  """
  Deserialise a plugin entries mapping from a CLI argument string.

  Accepts two forms: a bare JSON object string, or `@<path>` where `<path>`
  is a file containing the JSON object.

  Args:
    arg: JSON string or `@<filepath>` reference.

  Returns:
    The deserialised mapping of template paths to glob lists.
  """
  if arg.startswith("@"):
    with open(arg[1:], encoding = "utf-8") as fle:
      return json.load(fle)
  return json.loads(arg)


def _scope_root(args: argparse.Namespace) -> str:
  """
  Return the scope root a verb works against.

  Args:
    args: Parsed command-line arguments carrying the scope and the working directory.

  Returns:
    The operator's home for the `user` scope, otherwise the root of the checkout the working directory sits in.
  """
  # the user scope is the operator's home; the project scope is the checkout the command was pointed at
  if args.scope == _SCOPE_USER:
    return str(Path.home())
  return str(plugin_locator.query_repo_root(args.cwd))


def _cmd_sync_plugin(args: argparse.Namespace) -> int:
  """
  Run the `sync-plugin` subcommand and print its report as JSON.

  Args:
    args: Parsed command-line arguments.

  Returns:
    Shell exit code: 3 when a template write did not verify, 1 on a manifest collision or a registry that does not
    parse, otherwise 0.
  """
  result = sync_plugin(
    args.plugin, args.install_path, scope = args.scope,
    repo_root = str(plugin_locator.query_repo_root(args.cwd)), home = str(Path.home()),
  )
  print(json.dumps(result))

  # a write that did not verify outranks the registry outcome, as it does for the copy primitive
  if result[_FieldId.FAILED]:
    return _EXIT_SYNC_FAILED
  return 1 if result[_FieldId.STATUS] in ( _RunState.COLLISION, _RunState.ERROR ) else 0


def _refuse_entry(args: argparse.Namespace, root: str, error: Exception) -> int:
  """
  Report on stderr that an entry verb could not read or parse its registry.

  The report is one JSON line naming the plugin, the template and the reason; the registry file is not touched.

  Args:
    args: Parsed command-line arguments of the `set-entry` or `drop-entry` subcommand.
    root: Scope root whose registry could not be used.
    error: The failure that stopped the verb.

  Returns:
    Shell exit code 1.
  """
  # the refusal is one JSON line naming the entry and the reason, as the upsert verb's refusal is
  refusal = {
    _FieldId.STATUS: _RunState.ERROR, _FieldId.PLUGIN: args.plugin, _FieldId.TEMPLATE: args.template,
    _FieldId.MESSAGE: f"registry `{registry_path(root)}` cannot be used: {error}",
  }
  print(json.dumps(refusal), file = sys.stderr)
  return 1


def _cmd_set_entry(args: argparse.Namespace) -> int:
  """
  Run the `set-entry` subcommand and print its report as JSON.

  The registry file is created when it is absent.

  Args:
    args: Parsed command-line arguments.

  Returns:
    Shell exit code: 0 on success, 1 when the registry cannot be used; an unreadable or unparseable registry file is
    refused as one JSON line on stderr, and the registry file stays as it is.
  """
  root = _scope_root(args)

  # the key's new map is its current one with the template set; an unreadable or unparseable registry is refused
  try:
    entries = set_entry(read_registry(root), args.plugin, args.template, args.glob)[args.plugin]
  except ( OSError, ValueError ) as error:
    return _refuse_entry(args, root, error)

  # the map is written through the one upsert path
  return _emit({ **upsert(root, args.plugin, entries), _FieldId.TEMPLATE: args.template })


def _cmd_drop_entry(args: argparse.Namespace) -> int:
  """
  Run the `drop-entry` subcommand and print its report as JSON.

  A key left with no template leaves the registry. A missing registry file or a template that the key does not
  list is reported as not found and the file stays as it is.

  Args:
    args: Parsed command-line arguments.

  Returns:
    Shell exit code: 0 when the template was dropped, 1 when it was not found or the registry file cannot be read
    or does not parse; an unusable registry is reported as one JSON line on stderr and the registry file stays as
    it is.
  """
  root = _scope_root(args)
  report = { _FieldId.STATUS: _RunState.NOT_FOUND, _FieldId.PLUGIN: args.plugin, _FieldId.TEMPLATE: args.template }

  # guard: a registry file that does not exist lists no template at all
  if not os.path.exists(registry_path(root)):
    print(json.dumps(report))
    return 1

  # the registry without the template; an unreadable or unparseable registry is refused untouched
  try:
    registry, found = drop_entry(read_registry(root), args.plugin, args.template)
  except ( OSError, ValueError ) as error:
    return _refuse_entry(args, root, error)

  # guard: a template the key does not list is refused and the file stays as it is
  if not found:
    print(json.dumps(report))
    return 1

  # guard: a registry with a structural defect is reported, never rewritten
  if errs := _fail_findings(registry):
    return _emit({ **report, _FieldId.STATUS: _RunState.ERROR, _FieldId.FINDINGS: errs })

  # the report tells a key that still lists templates from one that left the registry
  write_registry(root, registry)
  status = _RunState.REMOVED_ENTRY if args.plugin in registry else _RunState.REMOVED_PLUGIN
  return _emit({ **report, _FieldId.STATUS: status })


def _cmd_upsert(args: argparse.Namespace) -> int:
  """
  Run the `upsert` subcommand: register one plugin's template map and print the report as JSON.

  Args:
    args: Parsed command-line arguments.

  Returns:
    Shell exit code: 0 on success, 1 when the registry cannot be used; that refusal is one JSON line on stderr.
  """
  outcome = upsert(_scope_root(args), args.plugin, _load_entries(args.entries))

  # a registry that cannot be used is reported on stderr, as the verb always has
  if outcome[_FieldId.STATUS] == _RunState.ERROR:
    refusal = { _FieldId.STATUS: _RunState.ERROR, _FieldId.FINDINGS: outcome[_FieldId.FINDINGS] }
    print(json.dumps(refusal), file = sys.stderr)
    return 1
  return _emit(outcome)


def _cmd_remove(args: argparse.Namespace) -> int:
  """
  Run the `remove` subcommand: drop one plugin's key from the registry and print the report as JSON.

  Args:
    args: Parsed command-line arguments.

  Returns:
    Shell exit code: 0 whether the key was removed or was absent, 1 when the registry file cannot be read or does
    not parse.
  """
  root = _scope_root(args)

  # guard: a registry file that cannot be read is reported and left as it is
  try:
    registry = read_registry(root)
  except ( OSError, ValueError ) as error:
    return _emit({ _FieldId.STATUS: _RunState.ERROR, _FieldId.PLUGIN: args.plugin, _FieldId.MESSAGE: str(error) })

  # guard: a registry without the key, a missing file included, is left untouched
  if args.plugin not in registry:
    return _emit({ _FieldId.STATUS: _RunState.ABSENT, _FieldId.PLUGIN: args.plugin })

  # every other key keeps its value and its place
  write_registry(root, { key: entries for key, entries in registry.items() if key != args.plugin })
  return _emit({ _FieldId.STATUS: _RunState.REMOVED, _FieldId.PLUGIN: args.plugin })


def _cmd_list(args: argparse.Namespace) -> int:
  """
  Run the `list` subcommand: print the registry of a scope as JSON.

  Args:
    args: Parsed command-line arguments.

  Returns:
    Shell exit code: 0 on success, 1 when the registry file cannot be read or does not parse.
  """
  # guard: a registry file that cannot be read is reported instead of listed
  try:
    return _emit({ _FieldId.STATUS: _RunState.OK, _FieldId.REGISTRY: read_registry(_scope_root(args)) })
  except ( OSError, ValueError ) as error:
    return _emit({ _FieldId.STATUS: _RunState.ERROR, _FieldId.MESSAGE: str(error) })


def _cmd_validate(args: argparse.Namespace) -> int:
  """
  Run the `validate` subcommand: print the findings of a scope's registry as JSON without touching it.

  Args:
    args: Parsed command-line arguments.

  Returns:
    Shell exit code 0.
  """
  return _emit({ _FieldId.STATUS: _RunState.OK, _FieldId.FINDINGS: validate_scope(_scope_root(args)) })


def _cmd_lookup(args: argparse.Namespace) -> int:
  """
  Run the `lookup` subcommand: print the template a new file starts from.

  Prints one line holding the template path, or nothing when no template applies.

  Args:
    args: Parsed command-line arguments.

  Returns:
    Shell exit code 0.
  """
  found = lookup(args.path, repo_root = str(plugin_locator.query_repo_root(args.cwd)), home = str(Path.home()))

  # an empty answer means the file is written freely
  if found is not None:
    print(found)
  return 0


def _cmd_migrate_block(args: argparse.Namespace) -> int:
  """
  Run the `migrate-block` subcommand: move the old rule's registry block into the registry file and print the report.

  Args:
    args: Parsed command-line arguments.

  Returns:
    Shell exit code: 0 when the block moved or there was nothing to move, 1 on an error.
  """
  return _emit(migrate_block(_scope_root(args), _SHIPPED_RULE))


# The handler each subcommand of the scaffold CLI routes to.
_HANDLERS: dict[str, Callable[[argparse.Namespace], int]] = {
  _SubcommandKind.SYNC_PLUGIN: _cmd_sync_plugin,
  _SubcommandKind.SET_ENTRY: _cmd_set_entry,
  _SubcommandKind.DROP_ENTRY: _cmd_drop_entry,
  _SubcommandKind.UPSERT: _cmd_upsert,
  _SubcommandKind.REMOVE: _cmd_remove,
  _SubcommandKind.LIST: _cmd_list,
  _SubcommandKind.VALIDATE: _cmd_validate,
  _SubcommandKind.LOOKUP: _cmd_lookup,
  _SubcommandKind.MIGRATE_BLOCK: _cmd_migrate_block,
}

# The subcommands that name a registry key, and those that name one template under it.
_KEYED = ( _SubcommandKind.SYNC_PLUGIN, _SubcommandKind.UPSERT, _SubcommandKind.REMOVE, _SubcommandKind.SET_ENTRY,
           _SubcommandKind.DROP_ENTRY )
_TEMPLATED = ( _SubcommandKind.SET_ENTRY, _SubcommandKind.DROP_ENTRY )


def _build_parser() -> argparse.ArgumentParser:
  """
  Declare the argument parser of the scaffold CLI, one subparser per subcommand.

  Returns:
    The parser.
  """
  arg_parser = argparse.ArgumentParser(prog = "lazycortex-core scaffold")
  # waiver: argparse CLI signature, not a domain key
  sub = arg_parser.add_subparsers(dest = "cmd", required = True)

  # every verb is pointed at a checkout; every verb but the lookup, which reads both scopes, names its scope
  for name in _SubcommandKind:
    sparser = sub.add_parser(name)
    # waiver: argparse CLI signature, not a domain key
    sparser.add_argument("--cwd", default = None)
    if name != _SubcommandKind.LOOKUP:
      # waiver: argparse CLI signature, not a domain key
      sparser.add_argument("--scope", choices = ( _SCOPE_PROJECT, _SCOPE_USER ), default = _SCOPE_PROJECT,
                           required = name == _SubcommandKind.SYNC_PLUGIN)
    if name in _KEYED:
      # waiver: argparse CLI signature, not a domain key
      sparser.add_argument("--plugin", required = True)
    if name in _TEMPLATED:
      # waiver: argparse CLI signature, not a domain key
      sparser.add_argument("--template", required = True)

  # the arguments only one verb takes
  # waiver: argparse CLI signature, not a domain key
  sub.choices[_SubcommandKind.SYNC_PLUGIN].add_argument("--install-path", required = True)
  # waiver: argparse CLI signature, not a domain key
  sub.choices[_SubcommandKind.SET_ENTRY].add_argument("--glob", action = "append", required = True)
  # waiver: argparse CLI signature, not a domain key
  sub.choices[_SubcommandKind.UPSERT].add_argument("--entries", required = True)
  # waiver: argparse CLI signature, not a domain key
  sub.choices[_SubcommandKind.LOOKUP].add_argument("path")
  return arg_parser


def main(argv: list[str]) -> int:
  """
  Entry point for the `lazycortex-core scaffold` CLI.

  Maintains and inspects the scaffold registry file of a scope from the command line. Every verb but `lookup`
  reports its result as a single JSON object, on stderr when an entry verb refuses an unusable registry and on
  stdout otherwise; `lookup` prints a template path or nothing.

  Args:
    argv: Argument list (typically `sys.argv[1:]`).

  Returns:
    Shell exit code: 0 on success, 1 on an error, a manifest collision, or a template that is not found, and 3 when
    a template write did not verify.
  """
  args = _build_parser().parse_args(argv)

  # guard: argparse rejects unknown subcommands, so a name the table lacks is a programming error
  handler = _HANDLERS.get(args.cmd)
  if handler is None:
    return 1

  # hand the parsed namespace to the subcommand's handler
  return handler(args)


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
