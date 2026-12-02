"""
Resolve agent / protocol / aspect references to on-disk paths.

Supports three reference forms — plugin-scoped (`<plugin>:<name>`), user-scoped
(`user:<name>`), and bare (`<name>`) — and three categories (`agents`,
`protocols`, `aspects`). Plugin-scoped references prefer dev-plugin directories
listed in `LAZYCORTEX_PLUGIN_DIRS` before falling back to the install root Claude Code's
plugin registry (`~/.claude/plugins/installed_plugins.json`) records for the repo's main
checkout or for the whole user; the plugin cache is never walked.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import PluginFile  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import installed_plugin_root  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# waiver: domain exception name imported across modules; shadowing builtin ReferenceError is intentional,
# not restructured for a checker
class ReferenceError(Exception):  # pylint: disable=redefined-builtin
  """
  Raised when a reference cannot be resolved to an existing file on disk.
  """


def _dev_plugin_dirs() -> list[Path]:
  """
  Return the dev-plugin directories declared by the runtime daemon.

  Each entry is a plugin source directory whose `.claude-plugin/plugin.json` name
  is matched against the requested plugin scope before the resolver consults the
  install registry. Subprocess routines inherit this env, so daemon-spawned
  subcommands see the same dev plugins the daemon does.

  Returns:
    The dev-plugin directories listed in `LAZYCORTEX_PLUGIN_DIRS`, or an empty
    list when the env var is unset or empty.
  """
  raw = os.environ.get("LAZYCORTEX_PLUGIN_DIRS", "")

  # guard: env var unset or empty — no dev plugin directories to consult
  if not raw:
    return []
  return [ Path(p) for p in raw.split(os.pathsep) if p ]


def _resolve_in_dev_dir(plugin_dir: Path, plugin_name: str, dir_name: str, name: str) -> Path | None:
  """
  Return the on-disk path for a reference inside one dev-plugin directory.

  The file's existence is not verified here — match-but-missing is a plugin
  authoring bug and must surface as a hard error at the call site rather than be
  silently shadowed by a registry fall-through.

  Args:
    plugin_dir: Dev-plugin source directory to inspect.
    plugin_name: Plugin scope requested by the reference.
    dir_name: Category subdirectory under the plugin root.
    name: Reference name without extension.

  Returns:
    The path `<plugin_dir>/<dir_name>/<name>.md` when the plugin's manifest name
    matches `plugin_name`; None when the manifest is missing, unreadable, or
    names a different plugin.
  """
  manifest = plugin_dir / PluginFile.MANIFEST_DIR / PluginFile.MANIFEST
  try:
    data = json.loads(manifest.read_text(encoding = "utf-8"))
  except (FileNotFoundError, json.JSONDecodeError):
    return None

  # guard: manifest name does not match the requested plugin scope
  if data.get(PluginFile.NAME) != plugin_name:
    return None
  return plugin_dir / dir_name / f"{name}.md"


def resolve(ref: str, *, category: str, repo: Path) -> Path:
  """
  Resolve a reference string to a filesystem path.

  A `<plugin>:<name>` reference names `<installPath>/<category>/<name>.md`, where `<installPath>` is the
  highest-version record for the plugin in Claude Code's install registry among those made for the repo's
  main checkout or for the whole user; the plugin cache is never walked. A `user:<name>` reference names the
  global `~/.claude/<category>/<name>.md`. A bare `<name>` names the repo-local `.claude/<category>/<name>.md`.

  Guarantees:
    - For a plugin-scoped reference, a matching dev-plugin directory takes precedence over
      the installed copy.
    - A dev-plugin match whose file is missing raises rather than silently falling back to
      the installed copy.

  Args:
    ref: Reference string in one of the three forms above.
    category: One of `agents`, `protocols`, or `aspects`.
    repo: Repository root used for bare references, and the repo whose installs a plugin-scoped reference uses.

  Returns:
    Absolute path to the resolved reference file.

  Raises:
    ReferenceError: When the resolved path does not exist, when a dev-plugin
      scope match points at a missing file, or when the install registry records
      no install of the plugin scope.
  """

  # Contract:
  # For a plugin-scoped reference, a matching dev-plugin directory MUST be preferred over the
  # installed copy; only when no dev-plugin directory declares the requested plugin name does
  # resolution fall back to the install registry.

  # Contract:
  # Once a dev-plugin directory's manifest matches the requested plugin name, resolution MUST
  # NOT fall through to the install registry even when the declared file is missing on disk —
  # that mismatch is raised as an error instead of being silently masked by an installed hit.

  # Domain(plugin.boundaries):
  # # Reference scoping across plugin, user, and repo layers
  # A shared reference names where one document lives: inside a single named plugin, in the
  # operator's own global configuration, or in the consuming repository's local configuration.
  # A plugin-scoped reference always tries that plugin's active development sources first, so
  # work in progress on a plugin is read from its live source rather than a stale installed
  # copy; only once no matching development source exists does resolution fall back to the
  # installed copy of that plugin — the one the machine's install registry records for this
  # repository or for the whole user, never another project's.

  # Plugin-shipped protocols live under <plugin-root>/references/ — the
  # repo-wide convention used by every plugin's own protocol/contract docs
  # (lazy-obsidian.iconize-protocol.md, lazy-core.expert-protocols-contract.md,
  # lazy-review.doc-review-protocol.md).
  # Agents stay under <plugin-root>/agents/. Consumer-local resolution
  # (no plugin prefix) keeps the canonical Claude Code shape
  # <repo>/.claude/<category>/<name>.md.
  # All branches map category to the on-disk directory the same way:
  # protocols live in `references/`, agents live in `agents/`. The mapping
  # applies uniformly to plugin-prefixed, user-scope, and bare references.
  plugin_dir_for_category = { "protocols": "references", "agents": "agents", "aspects": "references" }
  dir_name = plugin_dir_for_category.get(category, category)
  if ":" in ref:
    scope, name = ref.split(":", 1)
    # waiver: one-off reference-scope token, not a domain constant
    if scope == "user":
      # user-scope reference resolves under the global ~/.claude tree
      # waiver: filesystem path idiom
      p = Path.home() / ".claude" / dir_name / f"{name}.md"
    else:
      # Dev-plugin paths take precedence over the installed copy.
      for plugin_dir in _dev_plugin_dirs():
        hit = _resolve_in_dev_dir(plugin_dir, scope, dir_name, name)
        if hit is not None:
          # guard: dev-plugin scope match but file missing on disk — plugin authoring bug
          if not hit.exists():
            raise ReferenceError(f"{category} not found in dev plugin: {ref} → {hit}")
          return hit
      root = installed_plugin_root(scope, Path(repo))

      # guard: the install registry records no install of the requested plugin scope
      if root is None:
        raise ReferenceError(f"plugin not installed: {scope}")
      p = root / dir_name / f"{name}.md"
  else:
    # bare reference resolves under the repo-local .claude tree
    # waiver: filesystem path idiom
    p = Path(repo) / ".claude" / dir_name / f"{ref}.md"

  # guard: resolved path does not exist on disk
  if not p.exists():
    raise ReferenceError(f"{category} not found: {ref} → {p}")
  return p
