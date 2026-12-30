"""
Generic settings-section read/write surface for the `lazycortex-core` CLI.

This module backs the `settings-get` / `settings-set` subcommands — the blessed
cross-plugin contract that lets a sibling plugin
read and write a top-level section of the consumer's `lazy.settings.json` without
importing any `lazycortex-core` Python. The wire shape is JSON in via stdin, JSON
out via stdout. It also backs `mcp-config-drop`, which removes one server from an MCP
config file.

Reads default to `lazy_settings.load_tracked_section` (tracked layer only, no local
overlay — the correct layer for a read-modify-write round-trip); `--scope local` reads
the overlay alone and `--scope merged` the effective view. Writes go through
`lazy_settings.save_section` (atomic, never touches the local overlay; a section is stamped only with
the version the file's own section stands on, or the current one when the file does not carry it)
or, with `--scope local`, `lazy_settings.save_local_section`. A slash-separated `--key` narrows
either verb to one nested value inside the section. A tracked write that would set or change a key that counts only
from the local overlay (`lazy_settings.LOCAL_ONLY_KEYS`) is refused with an `error` JSON naming `--scope local`.
`--verbatim` makes `settings-get` print the
tracked section exactly as stored (`null` when the file does not carry it, no stub, no overlay) and
`settings-set` write the whole tracked section without any version stamp; it takes neither `--key`
nor another `--scope`.
The settings file is resolved as `<root>/.claude/lazy.settings.json`, where `<root>` is
the nearest directory from `--cwd`, else `LAZY_REPO_ROOT`, else the process working directory, upward
that holds the file, never above its checkout's toplevel, and that toplevel when none does (the
directory itself outside git). A section the runtime daemon reads is resolved at that toplevel
instead, where the daemon reads it; `--home` swaps the repo file for the user-scope
`~/.claude/lazy.settings.json`.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import SettingsFile, SettingsKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import (  # pylint: disable=import-error
  LOCAL_ONLY_KEYS, load_local_only_section, load_section, load_tracked_section, load_verbatim_tracked_section,
  save_local_section, save_section,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_repo_root, query_settings_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from json_canon import write_canonical_json  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable


# waiver: CLI --scope vocabulary, fixed by the settings-get / settings-set contract
_READERS: dict[str, Callable[[Path, str], dict[str, object]]] = {
  "tracked": load_tracked_section,
  "local": load_local_only_section,
  "merged": load_section,
}
# waiver: CLI --scope vocabulary, fixed by the settings-get / settings-set contract
_WRITERS: dict[str, Callable[[Path, str, dict[str, object]], None]] = {
  "tracked": save_section,
  "local": save_local_section,
}
# The settings layer a verbatim read or write is confined to.
_TRACKED = "tracked"
# The MCP config file's map of server names to their launch specs.
_MCP_SERVERS = "mcpServers"



# ----------------------------------------------------------------------------------------
class ConfirmKey:
  """
  Field names of the JSON confirmation and error documents the verbs print.

  Attributes:
    STATUS: The outcome word of a successful write.
    SECTION: The section the write landed in.
    KEY: The nested key path a keyed write touched.
    ERROR: The failure text of a rejected call.
    PATH: The file an MCP-config verb acted on.
    MESSAGE: The failure sentence of a refused MCP-config call.
  """

  # The outcome word of a successful write.
  STATUS = "status"
  # The section the write landed in.
  SECTION = "section"
  # The nested key path a keyed write touched.
  KEY = "key"
  # The failure text of a rejected call.
  ERROR = "error"
  # The file an MCP-config verb acted on.
  PATH = "path"
  # The failure sentence of a refused MCP-config call.
  MESSAGE = "message"



# ----------------------------------------------------------------------------------------
class Outcome:
  """
  Outcome tokens under the status field of a confirmation document, which callers branch on.

  Attributes:
    WRITTEN: The section or nested value was stored.
    DELETED: The nested key was removed, or was already absent.
    DROPPED: The MCP server was removed from the config file.
    ABSENT: The config file names no such MCP server; nothing was written.
    FAILED: The config file could not be read as a JSON object.
  """

  # The section or nested value was stored.
  WRITTEN = "written"
  # The nested key was removed, or was already absent.
  DELETED = "deleted"
  # The MCP server was removed from the config file.
  DROPPED = "dropped"
  # The config file names no such MCP server; nothing was written.
  ABSENT = "absent"
  # The config file could not be read as a JSON object.
  FAILED = "error"



# ----------------------------------------------------------------------------------------
def resolve_settings_path(cwd: Path | str | None, *, home: bool = False, section: str | None = None) -> Path:
  """
  Resolve the tracked settings-file path that holds a section for the repository checkout a call works in.

  Guarantees:
    - A section the runtime daemon reads always resolves to the settings file at the root of the checkout, for
      reading and for writing alike, so the daemon finds what a command writes.
    - Every other section, and a call naming no section, resolves to the nearest settings file within the checkout.
    - A call for the user scope resolves to the user-scope file whatever the section.

  Args:
    cwd: Directory inside the repository, or `None` for `LAZY_REPO_ROOT`, else the process working directory.
    home: When true, target the user-scope file under `~/.claude/` and ignore `cwd`.
    section: Top-level section the caller reads or writes, or `None` when the file is not read for one section.

  Returns:
    Path to `~/.claude/lazy.settings.json` when `home` is set; for a section the runtime daemon reads, the
    `.claude/lazy.settings.json` at the root of the checkout that directory sits in (the directory itself outside
    git); otherwise the one under the nearest directory from that directory upward holding it, never above the
    checkout's root, else under that root.
  """

  # Contract:
  # A section the runtime daemon reads (any member of `SettingsKey.DAEMON_SECTIONS`) MUST always resolve to the
  # settings file at the root of the checkout, whatever directory the caller works in, so a command run in a nested
  # project never leaves such a section where the daemon does not look.

  # Contract:
  # Every section outside `SettingsKey.DAEMON_SECTIONS`, and a call naming no section, MUST resolve to the nearest
  # settings file within the checkout, never above the checkout's root.

  # Contract:
  # A call for the user scope (`home=True`) MUST resolve to the user-scope settings file whatever the section,
  # ignoring the checkout.

  # Domain(repo.checkout-resolution):
  # # The settings file a section is read from and written to
  # The user's own settings file is a scope of its own and is chosen only when asked for. For a project, the file
  # depends on who reads the section. The sections the background daemon reads are its own configuration, routines,
  # experts, agent model tiers, providers, sandbox, external directories and the git staging section. They are
  # always read and written in the settings of the checkout's root, because one daemon serves the whole checkout, so
  # a command started in a nested project never leaves such a section where the daemon will not look. Every other
  # section follows the nearest settings file within the checkout. The permissions the daemon's jobs run with are
  # not such a section: they go through the install permissions phase into Claude Code's own settings files at the
  # checkout's root.

  # the file sits at its canonical place: --home wins; a daemon-read section lives at the checkout root, where the
  # daemon reads it; any other section comes from the nearest settings file within the checkout
  if home:
    return Path.home() / SettingsFile.REL
  root = query_repo_root(cwd) if section in SettingsKey.DAEMON_SECTIONS else query_settings_root(cwd)
  return root / SettingsFile.REL


def _find_nested_value(section: dict[str, object], key: str) -> object:
  """
  Read one nested value out of a section by its slash-separated key path.

  Args:
    section: Section dict to read from.
    key: Slash-separated key path such as `a/b/c`; segments may themselves contain dots.

  Returns:
    The value at the path, or `None` when any segment is absent or a non-dict is hit early.
  """
  node: object = section

  # descend one segment at a time; a missing or non-dict step means the path is absent
  for part in key.split("/"):
    # guard: cannot descend into a scalar / list — the path is absent
    if not isinstance(node, dict) or part not in node:
      return None

    # step into the segment
    node = node[part]

  # the value at the end of the path
  return node


def _resolve_parent(section: dict[str, object], key: str, *, create: bool) -> tuple[dict[str, object] | None, str]:
  """
  Walk a slash-separated key path down to the dict that holds its last segment.

  Args:
    section: Section dict to walk.
    key: Slash-separated key path such as `a/b/c`; segments may themselves contain dots.
    create: When true, missing intermediate dicts are created along the way; when false a
      missing step yields no parent.

  Returns:
    A `(parent, leaf)` pair — the dict holding the final segment (or `None` when the path
    does not reach that far and `create` is false) and the final segment name.

  Raises:
    ValueError: If an intermediate segment exists but is not a JSON object, so the path
      cannot be created through it.
  """
  *parents, leaf = key.split("/")
  node = section

  # descend through every intermediate segment, creating dicts on demand when asked to
  for part in parents:
    # a missing step is created on demand, or ends the walk with no parent
    if part not in node:
      # guard: without create, a missing step means the path is absent
      if not create:
        return None, leaf
      node[part] = {}

    # guard: an existing non-object step cannot be descended into
    if not isinstance(step := node[part], dict):
      # waiver: naming the offending path segment in a CLI error message
      raise ValueError(f"key path {key!r}: segment {part!r} is not a JSON object")

    # step into the segment
    node = step

  # the dict that holds the leaf, and the leaf's name
  return node, leaf



def _refuse_tracked_local_only(section: str, before: dict[str, object], after: dict[str, object]) -> None:
  """
  Refuse a tracked write that would record a new value for a key that counts only from the local overlay.

  Args:
    section: The section being written.
    before: The section as the tracked file holds it before the write.
    after: The section the write would store.

  Raises:
    ValueError: If the write sets or changes a local-only key; removing one, or leaving it as it was, passes.
  """
  for key_path in LOCAL_ONLY_KEYS:
    # guard: a key of another section is not this write's business
    if key_path[0] != section:
      continue

    # a whole section compares without its version stamp, an empty one counting as absent; a nested key by its value
    old: object
    new: object
    if len(key_path) == 1:
      old = { key: value for key, value in before.items() if key != SettingsKey.VERSION }
      new = { key: value for key, value in after.items() if key != SettingsKey.VERSION } or None
    else:
      old = _find_nested_value(before, "/".join(key_path[1:]))
      new = _find_nested_value(after, "/".join(key_path[1:]))

    # guard: a value set or changed in the tracked file would be ignored by every reader
    if new is not None and new != old:
      dotted = ".".join(key_path)
      raise ValueError(f"{dotted} is read only from the local overlay .claude/lazy.settings.local.json — "
                       f"write it with --scope local")


def load_settings_section(section: str, *,
                          cwd: Path | str | None = None,
                          home: bool = False,
                          scope: str = "tracked") -> dict[str, object]:
  """
  Load one section of the consumer's `lazy.settings.json` from the requested layer.

  A section absent from the file, or a missing file, yields the layer's empty shape: a
  version-stamped empty stub for the tracked and merged layers, an empty dict for the local one.

  Guarantees:
    - With the default `tracked` scope the returned value is read from the tracked
      layer only, without the local overlay, so it is the exact on-disk section a
      subsequent `settings_set` call would round-trip.

  Args:
    section: Name of the top-level section to read.
    cwd: Directory inside the repository, or `None` for `LAZY_REPO_ROOT`, else the process working directory; the
      settings file is the one at the checkout's root for a section the daemon reads, else the nearest
      `.claude/lazy.settings.json` from that directory upward within its checkout, else the one at its root.
    home: Read the user-scope `~/.claude/lazy.settings.json` instead of the repo file.
    scope: Layer to read — `tracked` (default), `local` (overlay only), or `merged`.

  Returns:
    The section dict from the requested layer, or the layer's empty shape when absent.

  Raises:
    KeyError: If `scope` is not one of `tracked`, `local`, `merged`.
    ValueError: If the settings file read is not valid JSON (a `json.JSONDecodeError`) or its top level is not a JSON
      object.
  """

  # Contract:
  # With the default tracked scope the returned value is read from the tracked layer only,
  # without the local overlay, so it is the exact on-disk section a subsequent
  # settings_set call would round-trip.

  # Domain(plugin.boundaries):
  # # Settings exchange stays on the tracked layer unless the caller names the personal one
  # When one plugin reads or writes a section of the shared settings file on another plugin's
  # behalf, the exchange happens by default on the tracked layer that ships with the
  # repository. The local overlay a single machine keeps for its own personal choices is read
  # or written only when the caller asks for that layer by name, and a merged reading of both
  # layers is offered only for reads. Reading only the tracked value is what lets whatever
  # comes back be written back unchanged as a full round trip, and a default write into the
  # tracked layer keeps the local overlay untouched, so a personal preference recorded on one
  # machine is never silently overridden by a section another plugin wrote.

  # the requested layer's reader answers straight from the resolved file
  return _READERS[scope](resolve_settings_path(cwd, home = home, section = section), section)


def load_verbatim_section(section: str, *, cwd: Path | str | None = None, home: bool = False) -> dict | None:
  """
  Load one tracked section of the consumer's `lazy.settings.json` exactly as it is stored.

  Unlike `load_settings_section`, an absent section is reported as absent rather than as a
  version-stamped stub, and the local overlay is not applied.

  Args:
    section: Name of the top-level section to read.
    cwd: Directory inside the repository, or `None` for `LAZY_REPO_ROOT`, else the process working directory; the
      settings file is the one at the checkout's root for a section the daemon reads, else the nearest
      `.claude/lazy.settings.json` from that directory upward within its checkout, else the one at its root.
    home: Read the user-scope `~/.claude/lazy.settings.json` instead of the repo file.

  Returns:
    The section dict as stored, or `None` when the file is missing or does not carry the section.

  Raises:
    ValueError: If the settings file is not valid JSON (a `json.JSONDecodeError`) or its top level is not a JSON
      object.
  """
  # the tracked file answers as stored: no stub, no overlay
  return load_verbatim_tracked_section(resolve_settings_path(cwd, home = home, section = section), section)


def settings_set(section: str,
                 value: object,
                 *,
                 cwd: Path | str | None = None,
                 home: bool = False,
                 scope: str = "tracked",
                 key: str | None = None,
                 delete: bool = False,
                 verbatim: bool = False) -> dict[str, object]:
  """
  Persist one section — or one nested value inside it — of the consumer's `lazy.settings.json`.

  A whole-section write replaces the section and rejects anything that is not a JSON object
  before touching disk. A keyed write changes one nested value in place, creating the objects
  on the way to it, or removes it, and leaves the rest of the section as it was.

  Guarantees:
    - Only the named section is written on the chosen layer; every other section there
      is preserved untouched and the other layer's file is never written.
    - A repository tracked write never sets or changes a key that counts only from the local overlay; it is
      refused with `ValueError` before anything is written. Removing such a key or keeping its value passes, and a
      user-scope write is not checked.

  Args:
    section: Name of the top-level section to store under.
    value: Section content (must be a JSON object) or, with `key`, the nested value to
      store; ignored when `delete` is set.
    cwd: Directory inside the repository, or `None` for `LAZY_REPO_ROOT`, else the process working directory; the
      settings file is the one at the checkout's root for a section the daemon reads, else the nearest
      `.claude/lazy.settings.json` from that directory upward within its checkout, else the one at its root.
    home: Write the user-scope `~/.claude/lazy.settings.json` instead of the repo file.
    scope: Layer to write — `tracked` (default) or `local` (the gitignored overlay).
    key: Slash-separated key path inside the section; `None` replaces the whole section.
    delete: With `key`, remove that key instead of setting it.
    verbatim: Write the whole tracked section without a version stamp.

  Returns:
    A confirmation dict of the shape `{"status": "written", "section": <name>}`, with a
    `key` field added and `status` set to `deleted` for a `delete` call.

  Raises:
    ValueError: If `value` is not a JSON object (dict) for a whole-section write, a
      `key` path runs through a non-object segment, `verbatim` is combined with `key` or
      a scope other than `tracked`, or a repository tracked write would set or change a key that counts only from
      the local overlay.
    KeyError: If `scope` is not `tracked` or `local`.
    json.JSONDecodeError: If the existing settings file on the target layer is not valid JSON.
    OSError: If the target settings file or its parent directory cannot be written.
    RightsWriteError: If a routine's process writes a settings file that grants rights.
  """

  # Contract:
  # Only the named section is written on the chosen layer; every other section there
  # is preserved untouched and the other layer's file is never written.

  # Contract:
  # A repository tracked write MUST NOT set or change a key `LOCAL_ONLY_KEYS` names; it is refused with `ValueError`
  # before anything is written. Removing such a key, or keeping its value unchanged, passes. A write to the
  # user-scope file is not checked.

  # the file and the writer are fixed by the target scope before either branch touches them
  path = resolve_settings_path(cwd, home = home, section = section)
  writer = _WRITERS[scope]

  # guard: a verbatim write replaces a whole tracked section; a keyed or local one has no verbatim form
  if verbatim and (key is not None or scope != _TRACKED):
    raise ValueError("verbatim writes a whole tracked section; it takes neither a key nor another scope")

  # whole-section replace: the legacy contract, value must be a JSON object
  if key is None:
    # guard: a section is always a JSON object — reject scalars / arrays before touching disk
    if not isinstance(value, dict):
      # waiver: naming the rejected JSON type in a CLI error message; no class registry exists here
      raise ValueError(f"section value must be a JSON object, got {type(value).__name__}")

    # guard: the tracked layer never takes a new value of a key that counts only from the local overlay
    if scope == _TRACKED and not home:
      _refuse_tracked_local_only(section, load_tracked_section(path, section), value)

    # the whole section is replaced on the chosen layer and the write confirmed; a verbatim one is never stamped
    if verbatim:
      save_section(path, section, value, stamp = False)
    else:
      writer(path, section, value)
    return { ConfirmKey.STATUS: Outcome.WRITTEN, ConfirmKey.SECTION: section }

  # nested read-modify-write on the same layer the write lands on
  current = _READERS[scope](path, section)
  before = copy.deepcopy(current)
  parent, leaf = _resolve_parent(current, key, create = not delete)

  # guard: deleting a key whose path is absent — nothing to remove, nothing to write
  if parent is None:
    return { ConfirmKey.STATUS: Outcome.DELETED, ConfirmKey.SECTION: section, ConfirmKey.KEY: key }

  # apply the one-leaf change in place
  if delete:
    parent.pop(leaf, None)
  else:
    parent[leaf] = value

  # guard: the tracked layer never takes a new value of a key that counts only from the local overlay
  if scope == _TRACKED and not home:
    _refuse_tracked_local_only(section, before, current)

  # write the section back on the same layer it was read from
  writer(path, section, current)

  # the confirmation names the outcome, the section, and the key
  return {
    ConfirmKey.STATUS: Outcome.DELETED if delete else Outcome.WRITTEN,
    ConfirmKey.SECTION: section,
    ConfirmKey.KEY: key,
  }


def _add_common_args(parser: argparse.ArgumentParser, scopes: tuple[str, ...]) -> None:
  """
  Attach the `section`, `--key`, `--scope`, `--home`, and `--cwd` arguments shared by both verbs.

  Args:
    parser: Parser to extend.
    scopes: Accepted `--scope` values for this verb.
  """
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("section")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--key", default = None, help = "Slash-separated path to one nested value inside the section")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--scope", choices = scopes, default = "tracked", help = "Settings layer (default: tracked)")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--home", action = "store_true", help = "Target ~/.claude/lazy.settings.json instead")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")


def _add_verbatim_arg(parser: argparse.ArgumentParser) -> None:
  """
  Attach the `--verbatim` switch shared by both verbs.

  Args:
    parser: Parser to extend.
  """
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--verbatim", action = "store_true",
                      help = "Whole tracked section as stored: no version stub on read, no version stamp on write")


def cmd_settings_get(argv: list[str]) -> int:
  """
  Run the `settings-get` subcommand: print one section, or one nested value, as JSON to stdout.

  Args:
    argv: Argument vector after the subcommand name (section plus optional `--key`,
      `--scope`, `--verbatim`, `--home`, `--cwd`).

  Returns:
    Process exit code: 0 on success, 1 when a `--verbatim` read meets a settings file that is not
    valid JSON or whose top level is not a JSON object (an `error` JSON naming the file is printed).

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser; this
      includes `--verbatim` combined with `--key` or a scope other than `tracked`.
    ValueError: If the settings file read is not valid JSON (a `json.JSONDecodeError`) or its top level is not a
      JSON object, on a non-verbatim read.
  """
  # the verb's command line: the shared section / key / scope / root arguments with every read scope
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core settings-get")
  # waiver: CLI --scope vocabulary, fixed by the settings-get contract
  _add_common_args(parser, ("tracked", "local", "merged"))
  _add_verbatim_arg(parser)
  args = parser.parse_args(argv)

  # a verbatim read prints the tracked section as stored, or null when the file does not carry it
  if args.verbatim:
    # guard: a verbatim read is one whole tracked section
    if args.key is not None or args.scope != _TRACKED:
      # waiver: one-off argparse usage message
      parser.error("--verbatim reads a whole tracked section; it takes neither --key nor another --scope")
    try:
      print(json.dumps(load_verbatim_section(args.section, cwd = args.cwd, home = args.home)))
    except ValueError as error:
      path = resolve_settings_path(args.cwd, home = args.home, section = args.section)
      print(json.dumps({ ConfirmKey.ERROR: f"{path}: {error}" }))
      return 1
    return 0

  # the section is printed whole, or narrowed to the one nested value --key names
  # waiver: read in both arms of the ternary below; inlining would repeat the settings read
  section = load_settings_section(args.section, cwd = args.cwd, home = args.home, scope = args.scope)
  print(json.dumps(section if args.key is None else _find_nested_value(section, args.key)))
  return 0


def _read_value_source(key: str | None, value: str | None, value_file: str | None) -> str | None:
  """
  Return the raw JSON text a `settings-set` call writes.

  Args:
    key: The keyed-write path, or None for a whole-section write read from stdin.
    value: The inline `--value` text, when given.
    value_file: The `--value-file` path, when given.

  Returns:
    The raw JSON text, or None when the keyed write deletes.

  Raises:
    OSError: If the value file cannot be read.
  """
  # a whole-section write reads stdin
  if key is None:
    return sys.stdin.read()

  # a keyed write without a value file takes the inline value
  if value_file is None:
    return value

  # a value file is read whole as UTF-8 text
  with open(value_file, encoding = "utf-8") as handle:
    return handle.read()


def cmd_settings_set(argv: list[str]) -> int:
  """
  Run the `settings-set` subcommand: persist a whole section from stdin, or one nested value.

  Args:
    argv: Argument vector after the subcommand name (section plus optional `--key`,
      `--value`, `--value-file`, `--delete`, `--scope`, `--verbatim`, `--home`, `--cwd`).

  Returns:
    Process exit code: 0 on success, 1 on malformed / non-object input, on a value file that
    cannot be read, when the existing settings file on the target layer is not valid JSON, or when a tracked write
    would set or change a key that counts only from the local overlay.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser; this
      includes `--verbatim` combined with `--key` or a scope other than `tracked`.
    OSError: If the target settings file or its parent directory cannot be written.
  """
  # the verb's command line: the shared arguments with the write scopes, plus the keyed-write switches
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core settings-set")
  # waiver: CLI --scope vocabulary, fixed by the settings-set contract
  _add_common_args(parser, ("tracked", "local"))
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--value", default = None, help = "JSON value to store under --key")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--value-file", default = None, help = "File holding the JSON value to store under --key")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--delete", action = "store_true", help = "Remove --key instead of setting it")
  _add_verbatim_arg(parser)
  args = parser.parse_args(argv)

  # guard: a verbatim write is one whole tracked section
  if args.verbatim and (args.key is not None or args.scope != _TRACKED):
    # waiver: one-off argparse usage message
    parser.error("--verbatim writes a whole tracked section; it takes neither --key nor another --scope")

  # how many keyed-write sources were given decides which usage errors apply
  sources = (args.value is not None) + (args.value_file is not None) + bool(args.delete)

  # guard: --value, --value-file or --delete given without --key
  if args.key is None and sources:
    # waiver: one-off argparse usage message
    parser.error("--value, --value-file and --delete require --key")

  # guard: a keyed write needs exactly one of --value / --value-file / --delete
  if args.key is not None and sources != 1:
    # waiver: one-off argparse usage message
    parser.error("--key needs exactly one of --value, --value-file or --delete")

  # the raw value comes from stdin for a whole-section write, from --value or the --value-file file for a keyed one
  origin = "stdin" if args.key is None else ("--value-file" if args.value_file is not None else "--value")
  try:
    raw = _read_value_source(args.key, args.value, args.value_file)
  except OSError as error:
    print(json.dumps({ ConfirmKey.ERROR: f"{origin} read: {error}" }))
    return 1

  # the raw text parses as JSON before anything touches disk
  # waiver: parsed under its own except so a parse error names its source; the write below catches a
  # different exception, so the local cannot be inlined into it
  try:
    value = json.loads(raw or "null")
  except json.JSONDecodeError as error:
    print(json.dumps({ ConfirmKey.ERROR: f"{origin} parse: {error}" }))
    return 1

  # the write's confirmation is printed as is; a rejected value, or a settings file on the target
  # layer that is not valid JSON, is reported as an error JSON instead
  try:
    print(json.dumps(settings_set(
      args.section, value,
      cwd = args.cwd, home = args.home, scope = args.scope, key = args.key, delete = args.delete,
      verbatim = args.verbatim,
    )))
  except ValueError as error:
    print(json.dumps({ ConfirmKey.ERROR: str(error) }))
    return 1

  # the confirmation on stdout is the success signal the caller reads
  return 0


def delete_mcp_server(path: Path, server: str) -> str:
  """
  Remove one server from an MCP config file.

  Guarantees:
    - A server the file does not name leaves the file byte for byte as it is.
    - Only the named server is removed; every other key keeps its place.

  Args:
    path: MCP config file.
    server: Name of the server to remove.

  Returns:
    `Outcome.DROPPED` when the server was removed, `Outcome.ABSENT` when the file does not name it.

  Raises:
    ValueError: If the file is missing, not valid JSON, or not a JSON object.
  """

  # Contract:
  # A server the file does not name leaves the file byte for byte as it is.

  # Contract:
  # Only the named server is removed; every other key keeps its place.

  # a config file that is missing or does not parse is refused, never recreated
  try:
    data = json.loads(path.read_text(encoding = "utf-8"))
  except (OSError, json.JSONDecodeError) as error:
    raise ValueError(f"{path}: {error}") from error

  # guard: a config that parses but is not an object is refused, never recreated
  if not isinstance(data, dict):
    raise ValueError(f"{path}: not a JSON object")

  # a server the file does not name leaves the file byte for byte as it is
  servers = data.get(_MCP_SERVERS)
  if not isinstance(servers, dict) or server not in servers:
    return Outcome.ABSENT

  # only the one server leaves; every other key keeps its place
  del servers[server]
  write_canonical_json(path, data)
  return Outcome.DROPPED


def cmd_mcp_config_drop(argv: list[str]) -> int:
  """
  Run the `mcp-config-drop` subcommand: remove one server from an MCP config file and print the outcome as JSON.

  Args:
    argv: Argument vector after the subcommand name (config file, then server name).

  Returns:
    Process exit code: `0` on success, `1` when the file cannot be read as a JSON object.
  """
  # the verb names one config file and one server in it
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-core mcp-config-drop")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("file")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("server")
  args = parser.parse_args(argv)

  # a refusal is one JSON line naming the file, never a traceback
  try:
    status = delete_mcp_server(Path(args.file), args.server)
  except ValueError as error:
    print(json.dumps({
      ConfirmKey.STATUS: Outcome.FAILED, ConfirmKey.PATH: args.file, ConfirmKey.MESSAGE: str(error),
    }))
    return 1

  # the outcome word and the file it concerns
  print(json.dumps({ ConfirmKey.STATUS: status, ConfirmKey.PATH: args.file }))
  return 0
