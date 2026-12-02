"""
Language-provider listing surface for the `lazycortex-core` CLI.

This module backs the `language-providers` subcommand: it lists the enabled plugins that declare, in their
manifest's `provides_languages`, the languages they parse and the file extensions they claim for each, and reports
the list as JSON, never raising. A plugin without the declaration is not a provider and is left out silently;
every plugin, manifest or CLI that does not resolve, and every extension two plugins claim, is reported as a
warning instead of stopping the listing.
"""

from __future__ import annotations

import argparse
import json
import re

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import lazy_setup # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_repo_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_manifests import find_plugin_root, read_manifest  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# The directory under a plugin root holding its CLI, a file named after the plugin
_BIN = "bin"
# The manifest field mapping a language to its declaration, and the declaration's extension list
_PROVIDES = "provides_languages"
_EXTENSIONS = "extensions"
# The shape of a language name, lowercase ASCII letters and digits after a first letter, and an extension's lead
_LANGUAGE_NAME = re.compile(r"[a-z][a-z0-9]*")
_DOT = "."
# The JSON keys of the verb's answer and of one provider entry
_PROVIDERS, _WARNINGS = "providers", "warnings"
_LANGUAGE, _PLUGIN, _ROOT, _CLI = "language", "plugin", "root", "cli"
# The warnings a plugin, a manifest, a CLI or a doubly claimed extension produces
_PLUGIN_NOT_FOUND = "language plugin not found: {}"
_MANIFEST_UNREADABLE = "language manifest unreadable: {}"
_CLI_NOT_FOUND = "language cli not found: {}"
_CLAIMED_TWICE = "language extension claimed twice: {} ({}, {})"


def _read_declared(root: Path) -> dict[str, list[str]] | None:
  """
  Read the languages a plugin declares, each with the extensions it claims.

  Args:
    root: Root directory of the plugin.

  Returns:
    The extensions by language name, empty when the plugin declares no language, or `None` when its manifest
    cannot be read or the declaration does not have the expected shape.
  """

  # guard: a manifest that cannot be read or parsed declares nothing usable
  if (manifest := read_manifest(root)) is None:
    return None

  # guard: the field must be an object; an absent field declares no language
  if not isinstance(declared := manifest.get(_PROVIDES, {}), dict):
    return None

  # each language's extensions, which must be a non-empty list inside an object under a well-formed name
  languages: dict[str, list[str]] = {}
  for language, declaration in declared.items():
    # the language's extension list, absent when its declaration is not an object
    extensions = declaration.get(_EXTENSIONS) if isinstance(declaration, dict) else None

    # guard: one malformed language makes the whole declaration unusable
    if not _LANGUAGE_NAME.fullmatch(language) or not isinstance(extensions, list) or not extensions:
      return None

    # guard: so does one extension that is not a dot followed by at least one character
    if not all(isinstance(ext, str) and ext.startswith(_DOT) and len(ext) > len(_DOT) for ext in extensions):
      return None

    # a well-formed language joins the answer with the extensions it claims
    languages[language] = extensions

  # the extensions each declared language claims
  return languages


def resolve_providers(repo: Path) -> tuple[list[dict[str, str | list[str]]], list[str]]:
  """
  List the language providers enabled in a repository, without raising.

  Guarantees:
    - Only plugins the repository enables take part; a plugin without the declaration is absent and silent.
    - The providers are ordered by plugin name, then by language name, one entry per declared language.
    - An extension two enabled plugins claim stays with the plugin first in name order and is absent from the
      other plugin's entry; extensions are compared case-insensitively and listed as declared.
    - A plugin that loses every extension stays listed with none.
    - Every plugin, manifest or CLI that does not resolve, and every doubly claimed extension, produces one
      warning, and nothing here raises.
    - A plugin that is not located, whose manifest cannot be used or whose CLI file is missing is not listed and
      claims no extension.

  Args:
    repo: Repository root; the enabled plugins are read against it.

  Returns:
    The provider entries and the warnings for everything that did not resolve.
  """

  # Domain(plugin.boundaries):
  # # Which plugin answers for a language
  # A language plugin enabled in a repository declares the languages it parses and the file extensions it claims
  # for each, so every other plugin stays language-neutral and asks the provider instead of parsing source itself.
  # A plugin with no such declaration is not a provider, and one whose declaration is malformed in any language
  # provides none of its languages. An extension is matched against the end of a file name
  # without regard to letter case, so a compound extension is a claim of its own beside the shorter one it ends
  # with. When two enabled plugins claim the same extension, the plugin first in name order takes it and the other
  # claim is reported. A provider that cannot be located, read or called is reported and never stops the others.

  # Contract:
  # `providers` holds one entry per language of every enabled plugin that declares `provides_languages`, ordered
  # by plugin name, then language name; a plugin without the field is absent and silent. An extension claimed by
  # two enabled plugins stays with the first in name order and is absent from the loser's entry; the comparison
  # ignores case and every listed extension keeps its declared spelling. A loser stays listed even with no
  # extension left. Every plugin no stage locates, manifest that cannot be used, provider without its CLI file and
  # doubly claimed extension is one warning; a plugin warned about for any reason but a doubly claimed extension
  # is not listed and claims no extension. Nothing here raises.

  # every enabled plugin in name order, so the first claimant of an extension is the one that keeps it
  providers: list[dict[str, str | list[str]]] = []
  warnings: list[str] = []
  claimed: dict[str, str] = {}
  for plugin in sorted(lazy_setup.read_enabled_plugins(repo)):
    # guard: a plugin no stage locates provides nothing and is reported
    if (root := find_plugin_root(plugin, repo)) is None:
      warnings.append(_PLUGIN_NOT_FOUND.format(plugin))
      continue

    # guard: a manifest that cannot be used provides nothing and is reported
    if (declared := _read_declared(root)) is None:
      warnings.append(_MANIFEST_UNREADABLE.format(plugin))
      continue

    # guard: a plugin that declares no language is not a provider
    if not declared:
      continue

    # guard: a provider without its CLI file cannot be called, so it is reported and claims nothing
    if not (cli := root.absolute() / _BIN / plugin).is_file():
      warnings.append(_CLI_NOT_FOUND.format(plugin))
      continue

    # one entry per language, each keeping the extensions no earlier plugin claimed
    lost: set[str] = set()
    for language in sorted(declared):
      # the extensions this plugin keeps; one an earlier plugin holds is reported once and left out
      kept: list[str] = []
      for ext in declared[language]:
        winner = claimed.setdefault(ext.lower(), plugin)
        if winner == plugin:
          kept.append(ext)
        elif ext.lower() not in lost:
          lost.add(ext.lower())
          warnings.append(_CLAIMED_TWICE.format(ext, winner, plugin))

      # the language's entry, listed even when no extension is left to it
      providers.append({ _LANGUAGE: language, _PLUGIN: plugin, _ROOT: str(root.absolute()), _CLI: str(cli),
                         _EXTENSIONS: kept })

  # the callable providers and everything that did not resolve
  return providers, warnings


def cmd_language_providers(argv: list[str]) -> int:
  """
  Run the `language-providers` subcommand: print the enabled language providers as one JSON line to stdout.

  Args:
    argv: Argument vector after the subcommand name (optional `--cwd`).

  Returns:
    Process exit code, always 0.

  Raises:
    SystemExit: With code 2 when `argv` holds an unknown argument.
  """

  # the verb's command line: the repo-root override
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core language-providers")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  args = parser.parse_args(argv)

  # resolve against the checkout the command works in and print the one-line answer
  providers, warnings = resolve_providers(query_repo_root(args.cwd))
  print(json.dumps({ _PROVIDERS: providers, _WARNINGS: warnings }))
  return 0
