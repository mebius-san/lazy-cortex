"""
Centralized names for the vault-manifest worker.

The worker moves the same fixed vocabulary — Obsidian's on-disk filenames, the manifest's
own keys, the report envelope printed on stdout — across capture, deploy, and their tests.
Defining each name once here means a typo surfaces as an `AttributeError` at import time
rather than as a silently skipped plugin or a manifest key nobody reads back.
"""
from __future__ import annotations

from enum import StrEnum

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# ----------------------------------------------------------------------------------------
class VaultPath:
  """
  Names of the files and directories Obsidian keeps inside a vault's config directory.

  Attributes:
    OBSIDIAN: The vault config directory itself, at the repo root.
    MANIFEST: The tracked manifest file this worker owns, at the repo root.
    SNIPPETS: Directory holding CSS snippets.
    PLUGINS: Directory holding one subdirectory per community plugin.
    THEMES: Directory holding one subdirectory per installed theme.
    PLUGIN_MANIFEST: Per-plugin manifest naming the plugin's id and version.
    PLUGIN_MAIN: Per-plugin bundle entry point.
    PLUGIN_MAIN_SOURCE: Entry point of a bundle this plugin ships, CommonJS as Obsidian's loader takes it.
    PLUGIN_STYLES: Per-plugin optional stylesheet.
    PLUGIN_DATA: Per-plugin settings file.
    THEME_MANIFEST: Per-theme manifest naming the theme's name and version.
    THEME_CSS: Per-theme stylesheet, the whole theme.
    COMMUNITY_PLUGINS: List of enabled plugin ids, rebuilt by deploy.
    APPEARANCE: Theme, accent, and enabled-snippet settings.
    BOOKMARKS: The operator's bookmarks, personal state of each device.
    TMP_SUFFIX: Suffix of the scratch file every atomic write renames from.
    CSS_GLOB: Glob matching snippet files.
    JSON_GLOB: Glob matching top-level config files.
  """

  # The vault config directory itself, at the repo root.
  OBSIDIAN = ".obsidian"
  # The tracked manifest file this worker owns, at the repo root.
  MANIFEST = ".obsidian.manifest.json"
  # Directory holding CSS snippets.
  SNIPPETS = "snippets"
  # Directory holding one subdirectory per community plugin.
  PLUGINS = "plugins"
  # Directory holding one subdirectory per installed theme.
  THEMES = "themes"
  # Per-plugin manifest naming the plugin's id and version.
  PLUGIN_MANIFEST = "manifest.json"
  # Per-plugin bundle entry point.
  PLUGIN_MAIN = "main.js"
  # Entry point of a bundle this plugin ships, CommonJS as Obsidian's loader takes it.
  PLUGIN_MAIN_SOURCE = "main.cjs"
  # Per-plugin optional stylesheet.
  PLUGIN_STYLES = "styles.css"
  # Per-plugin settings file.
  PLUGIN_DATA = "data.json"
  # Per-theme manifest naming the theme's name and version.
  THEME_MANIFEST = "manifest.json"
  # Per-theme stylesheet, the whole theme.
  THEME_CSS = "theme.css"
  # List of enabled plugin ids, rebuilt by deploy.
  COMMUNITY_PLUGINS = "community-plugins.json"
  # Theme, accent, and enabled-snippet settings.
  APPEARANCE = "appearance.json"
  # The operator's bookmarks, personal state of each device.
  BOOKMARKS = "bookmarks.json"
  # Suffix of the scratch file every atomic write renames from.
  TMP_SUFFIX = ".tmp"
  # Glob matching snippet files.
  CSS_GLOB = "*.css"
  # Glob matching top-level config files.
  JSON_GLOB = "*.json"


# ----------------------------------------------------------------------------------------
class TemplatePath:
  """
  Path segments of the vault assets this plugin ships for deploy to restore from.

  Attributes:
    ROOT: Template directory under the plugin root.
    VAULT: Vault-shaped subtree inside the template directory.
  """

  # Template directory under the plugin root.
  ROOT = "templates"
  # Vault-shaped subtree inside the template directory.
  VAULT = "obsidian"


# ----------------------------------------------------------------------------------------
class CachePath:
  """
  Path segments of the persistent bundle cache, rooted at the XDG cache directory.

  Attributes:
    DEFAULT_ROOT: Fallback cache root when XDG_CACHE_HOME is unset.
    NAMESPACE: This plugin's directory inside the cache root.
    BUNDLES: Directory holding one vendored plugin bundle per id.
    THEMES: Directory holding one vendored theme per name.
    CATALOG: Cached copy of the community-plugin catalog.
    THEME_CATALOG: Cached copy of the community-theme catalog.
  """

  # Fallback cache root when XDG_CACHE_HOME is unset.
  DEFAULT_ROOT = ".cache"
  # This plugin's directory inside the cache root.
  NAMESPACE = "lazycortex-obsidian"
  # Directory holding one vendored plugin bundle per id.
  BUNDLES = "plugin-bundles"
  # Directory holding one vendored theme per name.
  THEMES = "theme-bundles"
  # Cached copy of the community-plugin catalog.
  CATALOG = "community-plugins.json"
  # Cached copy of the community-theme catalog.
  THEME_CATALOG = "community-css-themes.json"


# ----------------------------------------------------------------------------------------
class ManifestKey:
  """
  Top-level keys of `.obsidian.manifest.json`.

  Attributes:
    VERSION: Schema version of the manifest itself.
    GROUP: Palette group the vault was created from, carried as metadata.
    THEME: Name of the theme the vault renders with.
    CONFIG: Map of top-level Obsidian config filename to its whole content.
    SNIPPETS: Map of snippet filename to its provenance and body.
    PLUGINS: Map of plugin id to its enablement, captured version, and settings.
    SECRETS_OMITTED: Dotted paths of secret-looking values capture refused to record.
  """

  # Schema version of the manifest itself.
  VERSION = "manifest_version"
  # Palette group the vault was created from, carried as metadata.
  GROUP = "group"
  # Name of the theme the vault renders with.
  THEME = "theme"
  # Map of top-level Obsidian config filename to its whole content.
  CONFIG = "config"
  # Map of snippet filename to its provenance and body.
  SNIPPETS = "snippets"
  # Map of plugin id to its enablement, captured version, and settings.
  PLUGINS = "plugins"
  # Dotted paths of secret-looking values capture refused to record.
  SECRETS_OMITTED = "secrets_omitted"


# ----------------------------------------------------------------------------------------
class PluginKey:
  """
  Keys of one plugin's entry in the manifest, and of a plugin's own manifest file.

  Attributes:
    ENABLED: Whether the vault has the plugin turned on.
    CAPTURED_VERSION: Version installed when the snapshot was taken; a warning source only.
    DATA: The plugin's whole settings payload, or None when its state is derived.
    REPO: Explicit `owner/name` override for a plugin outside the community catalog.
    ID: Plugin id as declared by the plugin's own manifest.
    VERSION: Plugin version as declared by the plugin's own manifest.
  """

  # Whether the vault has the plugin turned on.
  ENABLED = "enabled"
  # Version installed when the snapshot was taken; a warning source only.
  CAPTURED_VERSION = "captured_version"
  # The plugin's whole settings payload, or None when its state is derived.
  DATA = "data"
  # Explicit `owner/name` override for a plugin outside the community catalog.
  REPO = "repo"
  # Plugin id as declared by the plugin's own manifest.
  ID = "id"
  # Plugin version as declared by the plugin's own manifest.
  VERSION = "version"


# ----------------------------------------------------------------------------------------
class ThemeKey:
  """
  Keys of a theme's own manifest, and of its entry in the community-theme catalog.

  Attributes:
    NAME: Theme name as declared by the theme's own manifest and by the catalog.
    VERSION: Theme version as declared by the theme's own manifest.
    REPO: Owner/name of the theme's GitHub repo, as declared by the catalog.
  """

  # Theme name as declared by the theme's own manifest and by the catalog.
  NAME = "name"
  # Theme version as declared by the theme's own manifest.
  VERSION = "version"
  # Owner/name of the theme's GitHub repo, as declared by the catalog.
  REPO = "repo"


# ----------------------------------------------------------------------------------------
class SnippetKey:
  """
  Keys of one snippet's entry in the manifest.

  Attributes:
    SOURCE: Who owns the snippet — this plugin, or the vault.
    BODY: The snippet's CSS, recorded only for vault-owned snippets.
  """

  # Who owns the snippet — this plugin, or the vault.
  SOURCE = "source"
  # The snippet's CSS, recorded only for vault-owned snippets.
  BODY = "body"


# ----------------------------------------------------------------------------------------
class SnippetSourceKind(StrEnum):
  """
  Values of a snippet entry's `source` key.

  Attributes:
    PLUGIN: Byte-identical to what this plugin ships; deploy re-copies it from the plugin.
    VAULT: Personal or edited; deploy writes the body recorded in the manifest.
  """

  # Byte-identical to what this plugin ships; deploy re-copies it from the plugin.
  PLUGIN = "plugin"
  # Personal or edited; deploy writes the body recorded in the manifest.
  VAULT = "vault"


# ----------------------------------------------------------------------------------------
class BundleKey:
  """
  Keys of the envelope describing one resolved plugin bundle.

  Attributes:
    SOURCE: Where the bundle came from.
    VERSION: Version of the resolved bundle.
    MANIFEST_BYTES: Raw bytes of the plugin's manifest file.
    MAIN_BYTES: Raw bytes of the plugin's bundle entry point.
    STYLES_BYTES: Raw bytes of the plugin's stylesheet, or None when it ships none.
    CSS_BYTES: Raw bytes of a theme's stylesheet, set only on a resolved theme.
    ERROR: Why upstream was not used, set whenever a fallback was needed.
  """

  # Where the bundle came from.
  SOURCE = "source"
  # Version of the resolved bundle.
  VERSION = "version"
  # Raw bytes of the plugin's manifest file.
  MANIFEST_BYTES = "manifest_bytes"
  # Raw bytes of the plugin's bundle entry point.
  MAIN_BYTES = "main_bytes"
  # Raw bytes of the plugin's stylesheet, or None when it ships none.
  STYLES_BYTES = "styles_bytes"
  # Raw bytes of a theme's stylesheet, set only on a resolved theme.
  CSS_BYTES = "css_bytes"
  # Why upstream was not used, set whenever a fallback was needed.
  ERROR = "error"


# ----------------------------------------------------------------------------------------
class BundleSourceKind(StrEnum):
  """
  Values of a resolved bundle's `source` key.

  Attributes:
    UPSTREAM: Fetched from the plugin's GitHub release.
    CACHE: Served from the vendored cache after upstream failed.
    BUNDLED: Copied from what this plugin ships, for plugins with no public release.
    NONE: Nothing could be resolved; the plugin was skipped.
  """

  # Domain(obsidian.plugin-bundling):
  # # Plugin bundle resolution fallback ladder
  # A plugin for which this tooling ships its own copy is installed from that copy alone, without
  # asking upstream or the cache, because a plugin with no public release has nothing else to
  # resolve. Every other community plugin's install bundle is resolved by trying, in order: the
  # plugin's live upstream release, then a copy vendored in the local cache from an earlier
  # successful resolution, and finally nothing when neither has the bundle. Each upstream or cached
  # source is pinned to the plugin's own id, so a repository that has been renamed or repurposed
  # can never serve as the bundle source for a different plugin id than the one it originally
  # shipped.

  # Fetched from the plugin's GitHub release.
  UPSTREAM = "upstream"
  # Served from the vendored cache after upstream failed.
  CACHE = "cache"
  # Copied from what this plugin ships, for plugins with no public release.
  BUNDLED = "bundled"
  # Nothing could be resolved; the plugin was skipped.
  NONE = "none"


# ----------------------------------------------------------------------------------------
class ReportKey:
  """
  Keys of the JSON report the worker prints on stdout.

  Attributes:
    ACTION: Which subcommand produced the report.
    MANIFEST: Absolute path of the manifest written.
    CONFIG_FILES: Config filenames captured or deployed.
    SNIPPETS: Snippet filenames captured or written.
    PLUGINS: Plugin ids captured, or per-plugin install records on deploy.
    THEME: Theme name deploy restored or left in place.
    SECRETS_OMITTED: Dotted paths of values never recorded.
    DRIFT: Differences between the live config and what the manifest records.
    WARNINGS: Conditions worth the operator's attention that are not drift.
    ERRORS: Conditions the operator must resolve; a non-empty list fails the run.
    STRIPPED: Dotted manifest paths of personal state removed from the manifest.
    PERSONAL_STATE: Dotted manifest paths of personal state the manifest still carries.
  """

  # Domain(obsidian.vault-capture):
  # # Report severity model
  # The worker's report carries two independent kinds of condition worth surfacing after a run.
  # A warning names something the operator may want to look at, but the run still succeeded and
  # nothing about it needs fixing before the vault can be trusted. An error names something the
  # operator must resolve; a report carrying even one error means the run as a whole failed,
  # regardless of how much of the work it otherwise completed.

  # Which subcommand produced the report.
  ACTION = "action"
  # Absolute path of the manifest written.
  MANIFEST = "manifest"
  # Config filenames captured or deployed.
  CONFIG_FILES = "config_files"
  # Snippet filenames captured or written.
  SNIPPETS = "snippets"
  # Plugin ids captured, or per-plugin install records on deploy.
  PLUGINS = "plugins"
  # Theme name deploy restored or left in place.
  THEME = "theme"
  # Dotted paths of values never recorded.
  SECRETS_OMITTED = "secrets_omitted"
  # Differences between the live config and what the manifest records.
  DRIFT = "drift"
  # Conditions worth the operator's attention that are not drift.
  WARNINGS = "warnings"
  # Conditions the operator must resolve; a non-empty list fails the run.
  ERRORS = "errors"
  # Dotted manifest paths of personal state removed from the manifest.
  STRIPPED = "stripped"
  # Dotted manifest paths of personal state the manifest still carries.
  PERSONAL_STATE = "personal_state"


# ----------------------------------------------------------------------------------------
class AppearanceKey:
  """
  Keys read out of Obsidian's appearance settings.

  Attributes:
    CSS_THEME: Name of the active theme.
    ZOOM_FACTOR: Window zoom, a per-device value never captured.
  """

  # Domain(obsidian.vault-capture):
  # # Device-local settings excluded from portable capture
  # A vault's captured configuration is meant to travel unchanged across machines and devices, so a
  # setting that only reflects the specific device or window the vault happened to be open on has no
  # place in it. The window zoom factor is such a setting: it is never written into the captured
  # record, so a restore can never impose the zoom of the machine that was captured onto another
  # device. The appearance settings are rebuilt entirely from the record, so a device's own zoom
  # is not preserved by a restore either.

  # Name of the active theme.
  CSS_THEME = "cssTheme"
  # Window zoom, a per-device value never captured.
  ZOOM_FACTOR = "zoomFactor"


# ----------------------------------------------------------------------------------------
class CommandKind(StrEnum):
  """
  Subcommand names accepted on the worker's command line.

  Attributes:
    CAPTURE: Snapshot the vault config into the manifest.
    DEPLOY: Rebuild the vault config from the manifest.
    DRIFT: Report how the live vault config differs from the manifest, writing nothing.
    LOOKUP: Resolve one community plugin's GitHub repo from the catalog, touching no vault.
    STRIP_PERSONAL: Remove personal per-device state an older capture left in the manifest.
  """

  # Snapshot the vault config into the manifest.
  CAPTURE = "capture"
  # Rebuild the vault config from the manifest.
  DEPLOY = "deploy"
  # Report how the live vault config differs from the manifest, writing nothing.
  DRIFT = "drift"
  # Resolve one community plugin's GitHub repo from the catalog, touching no vault.
  LOOKUP = "lookup"
  # Remove personal per-device state an older capture left in the manifest.
  STRIP_PERSONAL = "strip-personal"


# ----------------------------------------------------------------------------------------
class IconizeKey:
  """
  Names the manifest worker uses to address the Iconize plugin and the blocks of its settings payload.

  Attributes:
    PLUGIN_ID: Iconize's plugin id, its directory name under the plugins directory.
    SETTINGS: The block of Iconize's own settings.
    RULES: The block of Iconize's path-matching icon rules.
    RECENT_ICONS: The icons the operator picked lately, personal state of each device.
  """

  # Iconize's plugin id, its directory name under the plugins directory.
  PLUGIN_ID = "obsidian-icon-folder"
  # The block of Iconize's own settings.
  SETTINGS = "settings"
  # The block of Iconize's path-matching icon rules.
  RULES = "rules"
  # The icons the operator picked lately, personal state of each device.
  RECENT_ICONS = "recentlyUsedIcons"


# ----------------------------------------------------------------------------------------
class Http:
  """
  Header names, media types, and environment variables used when fetching bundles.

  Attributes:
    ACCEPT: Accept header name.
    USER_AGENT: User-Agent header name.
    AUTHORIZATION: Authorization header name.
    AGENT_VALUE: User-Agent value identifying this worker upstream.
    JSON: Media type for catalog and manifest requests.
    OCTET_STREAM: Media type for release-asset downloads.
    ENV_TOKENS: Environment variables consulted for a GitHub token, in order.
    TOKEN_HOSTS: Hosts whose requests carry the token.
  """

  # Domain(obsidian.plugin-bundling):
  # # Credential scope for bundle fetches
  # A GitHub token, once found, is never attached to every outgoing request — only to a request
  # aimed at one of a fixed set of known GitHub hosts. A URL outside that set never carries the
  # token, however the token was obtained, so a compromised or unexpected release location can
  # never harvest the operator's credential merely by being asked for a bundle. When more than
  # one source of a token is available, the value already sitting in the environment always wins
  # over the one behind an external command, since reading the environment carries no risk of
  # side effects.

  # Accept header name.
  ACCEPT = "Accept"
  # User-Agent header name.
  USER_AGENT = "User-Agent"
  # Authorization header name.
  AUTHORIZATION = "Authorization"
  # User-Agent value identifying this worker upstream.
  AGENT_VALUE = "lazycortex-obsidian/1.0"
  # Media type for catalog and manifest requests.
  JSON = "application/json"
  # Media type for release-asset downloads.
  OCTET_STREAM = "application/octet-stream"
  # Environment variables consulted for a GitHub token, in order.
  ENV_TOKENS = ("GH_TOKEN", "GITHUB_TOKEN")
  # Hosts whose requests carry the token.
  TOKEN_HOSTS = ("api.github.com", "github.com", "raw.githubusercontent.com")


# ----------------------------------------------------------------------------------------
class Encoding:
  """
  Text encodings used when reading and writing vault files.

  Attributes:
    UTF8: The only encoding Obsidian writes, and the one every file is read as.
  """

  # The only encoding Obsidian writes, and the one every file is read as.
  UTF8 = "utf-8"
