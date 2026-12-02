"""
Shared lookup of an enabled plugin's root and manifest for the `lazycortex-core` resolvers.

The resolvers that read a declaration out of every enabled plugin's manifest locate the plugin and read its
manifest through this module, so a plugin that is missing or a manifest that cannot be used is an absent answer
the caller reports, never an exception.
"""

from __future__ import annotations

import json
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import lazy_setup  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import PluginNotFoundError  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# Where a plugin keeps its manifest
_MANIFEST = ".claude-plugin/plugin.json"
# The key of the plugin-root report that holds the plugin's root directory
_ROOT = "root"


def find_plugin_root(plugin: str, repo: Path) -> Path | None:
  """
  Find the root directory of a plugin for the repository.

  Args:
    plugin: Plugin name.
    repo: Repository root the lookup starts from.

  Returns:
    The plugin's root directory, or `None` when no lookup stage locates the plugin.
  """

  # Decision: the lookup goes through the same call the `plugin-root` verb makes, not the bare locator — the
  # sibling source tree beside the core's own plugin is a stage only that call knows the base of, and a resolver
  # that skipped it read an installed copy while the core itself ran from a source tree.

  # guard: a plugin no stage locates has no root
  try:
    return Path(lazy_setup.resolve_plugin_root(plugin, repo)[_ROOT])
  except PluginNotFoundError:
    return None


def read_manifest(root: Path) -> dict | None:
  """
  Read a plugin's manifest.

  Args:
    root: Root directory of the plugin.

  Returns:
    The manifest object, or `None` when the manifest cannot be read, does not parse or is not an object.
  """

  # guard: a manifest that cannot be read or parsed, or is nested too deeply to parse, is unusable
  try:
    # waiver: stdlib encoding idiom
    manifest = json.loads((root / _MANIFEST).read_text(encoding = "utf-8"))
  except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError):
    return None

  # the manifest when it is an object, nothing otherwise
  return manifest if isinstance(manifest, dict) else None
