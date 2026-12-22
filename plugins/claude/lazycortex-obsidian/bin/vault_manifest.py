#!/usr/bin/env python3

"""
Vault-config manifest worker for the lazycortex-obsidian plugin.

Captures a vault's Obsidian config directory into one tracked manifest file, and deploys
that manifest back onto a checkout that has no config directory at all. The config then
travels as a single reviewed file instead of the hundred-odd files the mobile app rewrites
behind git's back.

Backs the `lazy-obsidian.capture` and `lazy-obsidian.deploy` skills; the `lookup` verb also
serves `lazy-obsidian.update-plugin`, which needs a plugin's repo out of the same catalog.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import Any


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import obsidian_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from obsidian_json_canon import render_canonical_json  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from vault_keys import (  # noqa: E402
  AppearanceKey, BundleKey, BundleSourceKind, CachePath, CommandKind, Encoding, Http, IconizeKey,
  ManifestKey, PluginKey, ReportKey, SnippetKey, SnippetSourceKind, TemplatePath, ThemeKey,
  VaultPath,
)


MANIFEST_VERSION = 1

# Top-level config files never captured.
# - workspace* / graph.json: per-device session state, rewritten on every layout change.
# - community-plugins.json: derived — the manifest's plugin map carries enablement, and
#   deploy rebuilds the file from it. Two writers for one fact is one too many.
# - bookmarks.json: the operator's personal state on each device, not configuration of the vault.
CONFIG_DENYLIST = {
  "workspace.json",
  "workspace-mobile.json",
  "workspaces.json",
  "graph.json",
  VaultPath.COMMUNITY_PLUGINS,
  VaultPath.BOOKMARKS,
}

# Per-device keys inside the appearance settings: window zoom belongs to the screen.
APPEARANCE_DEVICE_KEYS = { AppearanceKey.ZOOM_FACTOR }

# Plugins whose settings file mixes settings with derived state restored by its own writer:
# only the listed top-level keys are captured, every other key is dropped. Iconize's per-path
# icon entries are rebuilt by iconize-reloader from note frontmatter; only its settings and rules travel.
PLUGIN_DATA_KEEP = { IconizeKey.PLUGIN_ID: frozenset({ IconizeKey.SETTINGS, IconizeKey.RULES }) }

# Personal per-device keys dropped from inside a kept block: Iconize keeps its recently used
# icons, the operator's personal state on each device, inside its settings block.
PLUGIN_DATA_DROP = { IconizeKey.PLUGIN_ID: { IconizeKey.SETTINGS: frozenset({ IconizeKey.RECENT_ICONS }) } }

# Dotted manifest paths of the personal state an older capture recorded and the strip verb removes
PERSONAL_BOOKMARKS_PATH = f"{ManifestKey.CONFIG}.{VaultPath.BOOKMARKS}"
PERSONAL_RECENT_ICONS_PATH = (f"{ManifestKey.PLUGINS}.{IconizeKey.PLUGIN_ID}.{PluginKey.DATA}."
                              f"{IconizeKey.SETTINGS}.{IconizeKey.RECENT_ICONS}")

# Key names whose string value is a credential by the name alone. A bare `token` is
# deliberately absent: plugins use it for syntax-highlighting classes and other harmless
# identifiers, and dropping those corrupts the settings deploy lays back down.
SECRET_KEY_RE = re.compile(
  r"password|passwd|secret|api[-_]?key|credential|bearer"
  r"|(access|auth|refresh|api|personal)[-_]?token|token[-_]?(value|string)"
  r"|private[-_]?key", re.I)

# Value shapes that are a credential whatever key they sit under: provider-issued tokens,
# AWS access keys, JWTs, and long unbroken base64-alphabet strings.
# limit: the final alternative matches any 40-plus-character base64-shaped value, so a long
# opaque non-credential setting is dropped too; tighten with a character-class mix test if a
# real setting is ever lost to it.
SECRET_VALUE_RE = re.compile(
  r"^(gh[pousr]_[A-Za-z0-9]{16,}"
  r"|github_pat_[A-Za-z0-9_]{20,}"
  r"|sk-[A-Za-z0-9_-]{16,}"
  r"|xox[baprs]-[A-Za-z0-9-]{10,}"
  r"|AKIA[0-9A-Z]{12,}"
  r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
  r"|[A-Za-z0-9+/]{40,}={0,2})$")

COMMUNITY_LIST_URL = (
  "https://raw.githubusercontent.com/obsidianmd/obsidian-releases/master/community-plugins.json"
)
HEAD_MANIFEST_URL = "https://raw.githubusercontent.com/{repo}/HEAD/manifest.json"
RELEASE_ASSET_URL = "https://github.com/{repo}/releases/download/{tag}/{asset}"

# A theme has no releases: Obsidian installs one straight off the repo's default branch, and
# so does this worker.
COMMUNITY_THEMES_URL = (
  "https://raw.githubusercontent.com/obsidianmd/obsidian-releases/master/community-css-themes.json"
)
THEME_ASSET_URL = "https://raw.githubusercontent.com/{repo}/HEAD/{asset}"
CATALOG_TTL_SEC = 24 * 60 * 60

ENV_CACHE_HOME = "XDG_CACHE_HOME"
GH_TOKEN_COMMAND = ("gh", "auth", "token")
GH_TOKEN_TIMEOUT_SEC = 5
HTTP_TIMEOUT_SEC = 30
# Mode a newly created file asks for before the umask applies, the one `open` uses
NEW_FILE_MODE = 0o666
# Drift line for a plugin whose settings differ from the manifest, formatted with the plugin id `pid`
DRIFT_SETTINGS_DIFFER = "plugins.{pid}: settings differ"
# Staleness warning for a plugin whose version moved since capture, formatted with `pid`, `captured`, `installed`
WARNING_VERSION_MOVED = "plugins.{pid}: captured under {captured}, {installed} installed"
# Warning for credentials kept out of the manifest, formatted with their `count` and their joined `paths`
WARNING_SECRETS_LIVE = "{count} credential value(s) live in the vault and never in the manifest: {paths}"
# Drift line for a name present only in the vault, formatted with the manifest `section` and the `name`
DRIFT_VAULT_ONLY = "{section}.{name}: in the vault, not in the manifest"
# Drift line for a name present only in the manifest, formatted with the manifest `section` and the `name`
DRIFT_MANIFEST_ONLY = "{section}.{name}: in the manifest, not in the vault"
# Drift line for a name whose value changed, formatted with the manifest `section` and the `name`
DRIFT_DIFFERS = "{section}.{name}: differs"
# Drift line for a plugin installed but not captured, formatted with the plugin id `pid`
DRIFT_PLUGIN_INSTALLED_ONLY = "plugins.{pid}: installed, not in the manifest"
# Drift line for a captured plugin no longer installed, formatted with the plugin id `pid`
DRIFT_PLUGIN_MANIFEST_ONLY = "plugins.{pid}: in the manifest, not installed"
# Drift line for a plugin whose enablement flipped, formatted with `pid` and the flag it `was` and is `now`
DRIFT_PLUGIN_ENABLED = "plugins.{pid}: enabled {was} in the manifest, {now} in the vault"
# Worker error for a repo root without a config directory, formatted with the `config_dir` name and the `root`
NO_CONFIG_DIR_ERROR = "no {config_dir}/ under {root}"
# Worker error for a repo root without a readable manifest, formatted with the `manifest` name and the `root`
NO_MANIFEST_ERROR = "no readable {manifest} at {root}"
# Deploy error for a config file name that would escape its directory, formatted with the `name`
CONFIG_UNSAFE_ERROR = "config {name!r}: not a plain filename, skipped"
# Deploy error for a snippet name that would escape its directory, formatted with the `name`
SNIPPET_UNSAFE_ERROR = "snippet {name!r}: not a plain filename, skipped"
# Deploy error for a snippet recorded as plugin-shipped that the plugin no longer ships, formatted with the `name`
SNIPPET_NOT_SHIPPED_ERROR = "snippet {name}: recorded as plugin-shipped but this plugin has none"
# Deploy error for a vault-owned snippet recorded without a body, formatted with the `name`
SNIPPET_NO_BODY_ERROR = "snippet {name}: no body recorded"
# Deploy error for a plugin id that would escape its directory, formatted with the plugin id `pid`
PLUGIN_UNSAFE_ERROR = "plugin {pid!r}: not a plain plugin id, skipped"
# Deploy error for a plugin nothing could serve, formatted with the plugin id `pid` and the resolution `error`
PLUGIN_UNRESOLVED_ERROR = "plugin {pid}: {error}"
# Deploy error for a plugin served from the cache, formatted with the plugin id `pid` and the upstream `error`
PLUGIN_FROM_CACHE_ERROR = "plugin {pid}: served from cache ({error})"
# Deploy error for a theme name that would escape its directory, formatted with the `theme`
THEME_UNSAFE_ERROR = "theme {theme!r}: not a plain theme name, skipped"
# Deploy error for a theme nothing could serve, formatted with the `theme` and the resolution `error`
THEME_UNRESOLVED_ERROR = "theme {theme!r}: {error}"
# Deploy error for a theme served from the cache, formatted with the `theme` and the upstream `error`
THEME_FROM_CACHE_ERROR = "theme {theme!r}: served from cache ({error})"
# Lookup error for a catalog that is neither reachable nor cached
CATALOG_UNAVAILABLE_ERROR = "community catalog unavailable: upstream unreachable and nothing cached"
# Bundle-resolution reason for a plugin with no catalog entry and no repo override
NOT_IN_CATALOG_REASON = "not in the community catalog and no repo override in the manifest entry"
# Bundle-resolution reason for a repo whose HEAD manifest cannot be read
HEAD_UNREADABLE_REASON = "no readable manifest at repo HEAD"
# Bundle-resolution reason for a repo now shipping another plugin, formatted with the `found` id
HEAD_REBRANDED_REASON = "repo HEAD manifest id is {found!r} (rebranded)"
# Bundle-resolution reason for a HEAD manifest without a version
HEAD_UNVERSIONED_REASON = "repo HEAD manifest has no version"
# Bundle-resolution reason for release assets no tag served, formatted with the joined `tried` attempts
RELEASE_UNAVAILABLE_REASON = "release assets unavailable ({tried})"
# Theme-resolution reason for a theme outside the community catalogue
THEME_NOT_IN_CATALOG_REASON = "not in the community theme catalogue"
# Theme-resolution reason for a repo declaring another theme, formatted with the `repo` and the `found` name
THEME_NAME_MISMATCH_REASON = "{repo}: theme is {found!r}"
# Theme-resolution reason for an HTTP failure, formatted with the `repo` and the status `code`
THEME_HTTP_REASON = "{repo}: HTTP {code}"
# Theme-resolution reason for any other fetch failure, formatted with the `repo` and the failure `kind`
THEME_FETCH_REASON = "{repo}: {kind}"


# ----------------------------------------------------------------------------------------
class WorkerError(Exception):
  """
  A condition the caller must fix before the run can proceed.

  Raised for a missing vault or an unreadable manifest — never for a single plugin that
  failed to resolve, which is reported and survived.
  """


# ----------------------------------------------------------------------------------------
def load_json(path: Path) -> Any:  # waiver: arbitrary JSON payload — Obsidian config shape is not ours
  """
  Read and parse a JSON file.

  Args:
    path: File to read.

  Returns:
    The parsed content, or None when the file is absent or does not parse.
  """
  try:
    return json.loads(path.read_text(encoding = Encoding.UTF8))
  except (OSError, ValueError):
    return None


def dump_json(path: Path,
              obj: Any) -> None:  # waiver: arbitrary JSON payload — Obsidian config shape is not ours
  """
  Write an object as indented JSON in Obsidian's own layout, atomically.

  Args:
    path: File to write; parent directories are created.
    obj: Value to serialize.
  """

  # Decision: Obsidian's config is written in Obsidian's layout, not the canonical one, and with no trailing
  # newline — Obsidian rewrites these files with its own serializer, so any other layout makes every vault
  # re-dirty the file on next launch; only the manifest, a repo file and not Obsidian's, takes the canon.

  # serialize the object and write it atomically, creating the directory first
  path.parent.mkdir(parents = True, exist_ok = True)
  write_bytes(path, json.dumps(obj, indent = 2, ensure_ascii = False).encode(Encoding.UTF8))


def dump_manifest(path: Path, manifest: object) -> None:
  """
  Write the vault manifest in the canonical JSON layout, atomically.

  Args:
    path: Manifest file to write; parent directories are created.
    manifest: Manifest data to serialize.

  Raises:
    TypeError: If an object key is not a string, or a value cannot be represented in JSON.
  """

  # render first, so data that cannot be written leaves the file and its directory untouched
  text = render_canonical_json(manifest, ensure_ascii = False)

  # write it atomically, creating the directory first
  path.parent.mkdir(parents = True, exist_ok = True)
  write_bytes(path, text.encode(Encoding.UTF8))


def write_bytes(path: Path, data: bytes) -> None:
  """
  Write bytes to a file atomically, creating parent directories.

  Guarantees:
    - A reader of `path` never observes a partially written file: the payload lands on a
      sibling temporary file and is renamed into place in one step.
    - Concurrent writers of one path never share a temporary file: each completes, and the path
      ends holding one writer's whole payload.
    - A failed write removes its own temporary file and leaves the path as it was.

  Args:
    path: File to write.
    data: Payload to write.

  Raises:
    OSError: If the payload cannot be written or renamed into place; the error is re-raised
      after the temporary file is removed.
  """

  # Contract:
  # A reader of the target path never observes a partially written file — the payload is written
  # to a sibling temporary file and renamed into place, so the path holds either its previous
  # content or the complete new content, never a prefix of it. Concurrent writers of one path never
  # share a temporary file: each completes, and the path ends holding one writer's whole payload.
  # A failed write removes its own temporary file and leaves the path as it was.

  # Decision: a uniquely named temporary file per write, not a fixed `<name>.tmp` — the bundle cache
  # is shared by every repository on the machine, and parallel installs renamed each other's file away

  # a private, uniquely named sibling is created next to the target
  path.parent.mkdir(parents = True, exist_ok = True)
  fd, tmp = tempfile.mkstemp(dir = path.parent, prefix = f".{path.name}.", suffix = VaultPath.TMP_SUFFIX)

  # the file keeps the mode a plain write would give it: the target's own, else the umask default
  if path.is_file():
    mode = stat.S_IMODE(path.stat().st_mode)
  else:
    umask = os.umask(0)
    os.umask(umask)
    mode = NEW_FILE_MODE & ~umask

  # the payload fills the temporary file, takes the mode and is renamed into place; any failure removes it
  try:
    with open(fd, "wb") as handle:
      handle.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, path)
  except BaseException:
    os.unlink(tmp)
    raise


def find_all_matching(directory: Path, pattern: str) -> list[Path]:
  """
  List a directory's files matching a filename pattern, in name order.

  Args:
    directory: Directory to list; a missing one yields nothing.
    pattern: Filename glob matched against each entry's name.

  Returns:
    Matching file paths, sorted by name.
  """
  # guard: a vault without the directory simply has none of these files
  if not directory.is_dir():
    return []
  return [directory / name for name in sorted(os.listdir(directory))
          if fnmatch.fnmatch(name, pattern) and (directory / name).is_file()]


def is_safe_name(name: object) -> bool:
  """
  Decide whether a manifest-supplied name may be used as a filename.

  The manifest is a tracked file that reaches a checkout through git, so a name in it is
  untrusted input: anything carrying a path separator or a parent reference would let
  deploy write outside the vault.

  Guarantees:
    - Every name this accepts resolves inside the directory it is joined onto: no separator,
      no parent reference, no empty name.

  Args:
    name: Candidate name read from the manifest.

  Returns:
    True when the name is a plain filename safe to join onto the vault path.
  """

  # Contract:
  # A name this accepts always resolves inside the directory it is joined onto. Every deploy path
  # that turns a manifest-supplied name into a filesystem path checks it first, which is what keeps
  # a manifest arriving through git from writing outside the vault.

  # guard: only a plain non-empty string can name a file
  if not isinstance(name, str) or not name or name in (".", ".."):
    return False
  return "/" not in name and "\\" not in name and os.sep not in name


def is_secret(key: object,
              value: object) -> bool:
  """
  Decide whether one settings entry carries a credential.

  An entry qualifies either because its key names a credential outright, or because its
  value has the shape of one — a provider-issued token, an access key, or a long opaque
  string — under a key too ambiguous to judge on its own.

  Args:
    key: The entry's key, of whatever type the payload carried.
    value: The entry's value, of whatever type the payload carried.

  Returns:
    True when the entry must never reach the manifest.
  """

  # Domain(obsidian.vault-capture):
  # # Recognising a credential in captured configuration
  # A configuration entry counts as a credential on either of two independent signals: the name of
  # the entry says so outright, or the value itself has the shape of a credential: a token a
  # provider issues, or any long unbroken run of base64-style text. The second shape is
  # deliberately broad, so a long opaque value that is not secret is removed along with the real ones.
  # The two signals are needed together because neither is sufficient — an entry named for a secret
  # may hold a harmless flag, and an entry with a neutral name may hold a real token.
  # One name is deliberately excluded from the first signal: a bare "token" is used across the
  # ecosystem for syntax-highlighting classes and similar identifiers, so treating it as a credential
  # by name alone removes settings that are not secret and corrupts the configuration on restore.
  # Only text values are ever removed. A boolean that merely names a credential is a behaviour
  # switch, and removing it would change what the restored configuration does.

  # guard: only a non-empty string can be the credential itself
  if not isinstance(value, str) or not value.strip():
    return False
  if isinstance(key, str) and SECRET_KEY_RE.search(key):
    return True
  return bool(SECRET_VALUE_RE.match(value.strip()))


def strip_secrets(obj: Any,  # waiver: arbitrary JSON payload — plugin settings shape is not ours
                  path: str,
                  omitted: list[str]) -> Any:  # waiver: mirrors the input payload's shape
  """
  Drop credential values, recording where each one was.

  Only string values are dropped: a boolean flag naming a token is not one, and blanking
  it would change behaviour on deploy.

  Guarantees:
    - Returns a new copy; the `obj` passed in is never mutated in place.
    - Preserves any value that is not a string, whatever key it sits under.

  Args:
    obj: Value to scan, of any JSON shape.
    path: Dotted path of `obj` within its file, used to report omissions.
    omitted: Accumulator the dotted path of every dropped value is appended to.

  Returns:
    A copy of `obj` with credential values removed.
  """

  # Contract:
  # The returned value is always a new copy; the `obj` passed to `strip_secrets` is never
  # mutated in place.

  # Contract:
  # A value that is not a string is never dropped or altered, whatever key it sits under —
  # only a string value can ever be removed as a credential.

  if isinstance(obj, dict):
    out: dict[str, Any] = {}  # waiver: arbitrary JSON payload
    for key, value in obj.items():
      here = f"{path}.{key}"

      # a credential is recorded as omitted and never enters the manifest, by its key or by its own shape
      if is_secret(key, value):
        omitted.append(here)
        continue
      out[key] = strip_secrets(value, here, omitted)
    return out
  if isinstance(obj, list):
    return [strip_secrets(item, f"{path}[{index}]", omitted)
            for index, item in enumerate(obj)]
  return obj


def plugin_root() -> Path:
  """
  Locate the lazycortex-obsidian plugin root.

  Returns:
    The directory holding this plugin's `bin/` and `templates/`.
  """
  return Path(__file__).resolve().parent.parent


def template_root() -> Path:
  """
  Locate the vault-shaped template subtree this plugin ships.

  Returns:
    The directory whose children mirror a vault's config directory.
  """
  return plugin_root() / TemplatePath.ROOT / TemplatePath.VAULT


def cache_root() -> Path:
  """
  Locate the persistent bundle cache, honouring the XDG cache variable.

  Returns:
    This plugin's directory inside the user's cache root.
  """
  base = os.environ.get(ENV_CACHE_HOME) or str(Path.home() / CachePath.DEFAULT_ROOT)
  return Path(base) / CachePath.NAMESPACE


# ----------------------------------------------------------------------------------------
def resolve_github_token() -> str:
  """
  Resolve a GitHub token for authenticated requests.

  Returns:
    A token from the environment or the `gh` CLI, or an empty string when neither has one.
  """
  for name in Http.ENV_TOKENS:
    if (token := os.environ.get(name)):
      return token
  try:
    # waiver: the `gh` CLI is the operator's own credential store, not an injected command
    result = subprocess.run(
      list(GH_TOKEN_COMMAND), capture_output = True, text = True,
      timeout = GH_TOKEN_TIMEOUT_SEC, check = False, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace")
    return result.stdout.strip()
  except (OSError, subprocess.SubprocessError):
    return ""


def fetch_bytes(url: str, *, accept: str = Http.JSON) -> bytes:
  """
  Fetch a URL.

  Guarantees:
    - A resolved token is only ever attached to a request whose URL targets a recognized GitHub
      host; it is never sent to any other host.

  Args:
    url: Absolute URL to request.
    accept: Media type to ask for.

  Returns:
    The response body.

  Raises:
    urllib.error.URLError: When the request fails or the server returns an error status.
  """
  request = urllib.request.Request(
    url, headers = { Http.ACCEPT: accept, Http.USER_AGENT: Http.AGENT_VALUE })

  # Contract:
  # A resolved token is only ever attached to a request whose URL targets a recognized GitHub
  # host; it is never sent to any other host.

  # authenticate only to GitHub's own hosts, and only when a token was found at all
  token = resolve_github_token()
  if token and urllib.parse.urlsplit(url).hostname in Http.TOKEN_HOSTS:
    request.add_header(Http.AUTHORIZATION, f"Bearer {token}")
  # waiver: fixed https endpoints built from constants above, not caller-supplied schemes
  with urllib.request.urlopen(request, timeout = HTTP_TIMEOUT_SEC) as response:
    return response.read()


# waiver: catalog entries are upstream JSON
def fetch_community_catalog(*, write_cache: bool = True) -> dict[str, dict]:
  """
  Load the community-plugin catalog, refreshing a day-old cached copy.

  Args:
    write_cache: Whether a catalog fetched from upstream also refreshes the cached copy; when false, the cache is
      left as it was.

  Returns:
    Catalog entries keyed by plugin id; empty when upstream is unreachable and nothing was
    ever cached, or when the catalog does not parse.
  """
  cached = cache_root() / CachePath.CATALOG
  # opt: a cached catalog younger than the TTL is reused — upstream additions and delistings may go unseen that long
  fresh = cached.is_file() and cached.stat().st_mtime + CATALOG_TTL_SEC > time.time()
  fetched: bytes | None = None
  if not fresh:
    try:
      fetched = fetch_bytes(COMMUNITY_LIST_URL)
      if write_cache:
        write_bytes(cached, fetched)
    except (urllib.error.URLError, OSError):
      # guard: an unreachable catalog is survivable only when a stale copy exists
      if not cached.is_file():
        return {}
      fetched = None

  # a fresh fetch is read as fetched, so an unmirrored one still answers; otherwise the cached copy is read
  try:
    entries = (json.loads(fetched) if fetched is not None else load_json(cached)) or []
  except ValueError:
    # guard: an unparseable catalog answers as an empty one
    entries = []
  return { entry[PluginKey.ID]: entry for entry in entries
           if isinstance(entry, dict) and entry.get(PluginKey.ID) }


def fetch_theme_catalog() -> dict[str, dict]:  # waiver: catalog entries are upstream JSON
  """
  Load the community-theme catalog, refreshing a day-old cached copy.

  Returns:
    Catalog entries keyed by theme name; empty when upstream is unreachable and nothing was
    ever cached.
  """
  cached = cache_root() / CachePath.THEME_CATALOG
  # opt: a cached catalog younger than the TTL is reused — upstream additions and delistings may go unseen that long
  fresh = cached.is_file() and cached.stat().st_mtime + CATALOG_TTL_SEC > time.time()
  if not fresh:
    try:
      write_bytes(cached, fetch_bytes(COMMUNITY_THEMES_URL))
    except (urllib.error.URLError, OSError):
      # guard: an unreachable catalog is survivable only when a stale copy exists
      if not cached.is_file():
        return {}
  entries = load_json(cached) or []
  return { entry[ThemeKey.NAME]: entry for entry in entries
           if isinstance(entry, dict) and entry.get(ThemeKey.NAME) }


def fetch_bundle(pid: str,
                 repo: str | None,
                 *,
                 write_cache: bool = True) -> dict:  # waiver: mixed bytes/str envelope
  """
  Resolve a plugin's latest bundle, falling back to the vendored cache.

  Upstream is the repo's HEAD manifest version — the same signal Obsidian uses for update
  checks — and a rebranded repo can never pass itself off as the source for a different plugin's id.

  Guarantees:
    - Never returns a bundle recorded under a plugin id other than the one requested.

  Args:
    pid: Plugin id to resolve.
    repo: Owner/name of the plugin's GitHub repo, or None when it is unknown.
    write_cache: Whether a bundle fetched from upstream is also mirrored into the local bundle cache; when false,
      the cache is left untouched.

  Returns:
    An envelope carrying the bundle's source, version, asset bytes, and the upstream error
    whenever a fallback was needed.
  """

  # Domain(obsidian.plugin-bundling):
  # # Trusting a repository for a plugin's current bundle
  # A plugin's latest bundle is resolved the same way Obsidian's own updater does: by reading the
  # version a repository declares in the manifest at its default branch, never a version recorded
  # anywhere else, and then downloading the release tagged with that version.
  # A repository only ever serves the bundle for the plugin id its own manifest currently declares.
  # When a repository is repurposed for a different plugin, its manifest now names that other id,
  # and the mismatch is treated as the repository no longer sourcing the original plugin at all —
  # never as an update to it.

  # Contract:
  # Every bundle this returns, whatever its source, declares the requested plugin id; a
  # repository or cache entry recorded under a different id is never returned as a match.

  # the cached mirror is written on an upstream hit and read back when upstream cannot serve the plugin
  cache_dir = cache_root() / CachePath.BUNDLES / pid

  # a plugin outside the catalog needs an explicit repo in its manifest entry to be resolvable
  if not repo:
    error: str | None = NOT_IN_CATALOG_REASON
  else:
    version, error = _head_version(_fetch_head_manifest(repo), pid)
    if version is not None:
      tried: list[str] = []
      for tag in (version, f"v{version}"):
        assets = _fetch_release(repo, tag, pid, tried)
        if assets is not None:
          if write_cache:
            _write_cache(cache_dir, assets)
          return { BundleKey.SOURCE: BundleSourceKind.UPSTREAM, BundleKey.VERSION: version,
                   **assets, BundleKey.ERROR: None }
      error = RELEASE_UNAVAILABLE_REASON.format(tried = ", ".join(tried))

  # fall back to the vendored bundle when upstream could not serve this plugin
  cached = _read_cache(cache_dir, pid)
  if cached is not None:
    return { BundleKey.SOURCE: BundleSourceKind.CACHE, **cached, BundleKey.ERROR: error }
  return {
    BundleKey.SOURCE: BundleSourceKind.NONE, BundleKey.VERSION: "",
    BundleKey.MANIFEST_BYTES: None, BundleKey.MAIN_BYTES: None, BundleKey.STYLES_BYTES: None,
    BundleKey.ERROR: error,
  }


def resolve_plugin_repo(pid: str,
                        catalog: dict[str, dict],  # waiver: catalog entries are upstream JSON
                        *,
                        repo: str | None = None) -> str | None:
  """
  Name the GitHub repo a plugin's bundle is resolved against.

  Args:
    pid: Plugin id to resolve.
    catalog: Community catalog entries keyed by plugin id; empty when the catalog could not be read.
    repo: Owner/name of the plugin's GitHub repo, overriding the catalog's; None defers to the catalog.

  Returns:
    The repo, or None when neither the caller nor the catalog names one — bundle resolution then falls back to
    the vendored cache.
  """
  # an explicit repo wins; otherwise the catalog names it, and an absent or unreadable catalog names none
  return repo or (catalog.get(pid) or {}).get(PluginKey.REPO)


def _fetch_head_manifest(repo: str) -> dict | None:  # waiver: upstream manifest JSON
  """
  Read a repo's default-branch plugin manifest.

  Args:
    repo: Owner/name of the plugin's GitHub repo.

  Returns:
    The parsed manifest, or None when it is unreachable or unparseable.
  """
  try:
    return json.loads(fetch_bytes(HEAD_MANIFEST_URL.format(repo = repo)))
  except (urllib.error.URLError, OSError, ValueError):
    return None


def _head_version(head: dict | None,  # waiver: upstream manifest JSON
                  pid: str) -> tuple[str | None, str | None]:
  """
  Read the version a repo's HEAD manifest offers, or say why it cannot be trusted.

  Args:
    head: Parsed HEAD manifest, or None when it could not be read.
    pid: Plugin id the manifest must declare.

  Returns:
    The version paired with None, or None paired with the reason upstream is unusable.
  """
  # guard: nothing to trust without a readable manifest
  if head is None:
    return None, HEAD_UNREADABLE_REASON

  # guard: id mismatch means the repo was rebranded and now ships a different plugin
  if head.get(PluginKey.ID) != pid:
    return None, HEAD_REBRANDED_REASON.format(found = head.get(PluginKey.ID))
  version = head.get(PluginKey.VERSION)

  # guard: an unversioned manifest cannot name a release tag
  if not version:
    return None, HEAD_UNVERSIONED_REASON
  return version, None


def _fetch_release(repo: str,
                   tag: str,
                   pid: str,
                   tried: list[str]) -> dict | None:  # waiver: asset bytes envelope
  """
  Download one release's assets when that release really serves this plugin.

  Args:
    repo: Owner/name of the plugin's GitHub repo.
    tag: Release tag to try.
    pid: Plugin id the release must declare.
    tried: Accumulator each failed attempt appends its reason to.

  Returns:
    The asset bytes, or None when this tag does not serve the plugin.
  """
  def fetch_asset(name: str) -> bytes:
    return fetch_bytes(
      RELEASE_ASSET_URL.format(repo = repo, tag = tag, asset = name), accept = Http.OCTET_STREAM)

  # the manifest and the entry point are mandatory for a usable release
  try:
    manifest_bytes = fetch_asset(VaultPath.PLUGIN_MANIFEST)
    released = json.loads(manifest_bytes)

    # guard: the release must declare the id we asked for
    if released.get(PluginKey.ID) != pid:
      tried.append(f"{tag}: id is {released.get(PluginKey.ID)!r}")
      return None
    main_bytes = fetch_asset(VaultPath.PLUGIN_MAIN)
  except urllib.error.HTTPError as error:
    tried.append(f"{tag}: HTTP {error.code}")
    return None
  except (urllib.error.URLError, OSError, ValueError) as error:
    # waiver: exception class name as diagnostic text, not a domain class id
    tried.append(f"{tag}: {type(error).__name__}")
    return None

  # the stylesheet is optional, so its absence does not rule the tag out
  styles_bytes: bytes | None = None
  try:
    styles_bytes = fetch_asset(VaultPath.PLUGIN_STYLES)
  except (urllib.error.URLError, OSError):
    pass  # a plugin without a stylesheet is normal
  return {
    BundleKey.MANIFEST_BYTES: manifest_bytes,
    BundleKey.MAIN_BYTES: main_bytes,
    BundleKey.STYLES_BYTES: styles_bytes,
  }


def _write_cache(cache_dir: Path, assets: dict) -> None:  # waiver: asset bytes envelope
  """
  Mirror a freshly fetched bundle into the vendored cache.

  Args:
    cache_dir: Per-plugin cache directory.
    assets: Asset bytes as returned by a release fetch.
  """
  write_bytes(cache_dir / VaultPath.PLUGIN_MANIFEST, assets[BundleKey.MANIFEST_BYTES])
  write_bytes(cache_dir / VaultPath.PLUGIN_MAIN, assets[BundleKey.MAIN_BYTES])
  styles = cache_dir / VaultPath.PLUGIN_STYLES
  if assets[BundleKey.STYLES_BYTES] is not None:
    write_bytes(styles, assets[BundleKey.STYLES_BYTES])
  elif styles.exists():
    # upstream dropped its stylesheet, so the cached one must go with it
    styles.unlink()


def _read_cache(cache_dir: Path, pid: str) -> dict | None:  # waiver: asset bytes envelope
  """
  Read the vendored bundle for a plugin.

  Args:
    cache_dir: Per-plugin cache directory.
    pid: Plugin id the cached manifest must declare.

  Returns:
    The cached version and asset bytes, or None when the cache is absent or foreign.
  """
  manifest_path = cache_dir / VaultPath.PLUGIN_MANIFEST
  main_path = cache_dir / VaultPath.PLUGIN_MAIN
  # guard: no complete cached copy of this plugin exists to fall back on
  if not (manifest_path.is_file() and main_path.is_file()):
    return None
  manifest = load_json(manifest_path)

  # guard: a cache entry that names another plugin is not this plugin's fallback
  if not isinstance(manifest, dict) or manifest.get(PluginKey.ID) != pid \
      or not manifest.get(PluginKey.VERSION):
    return None
  styles = cache_dir / VaultPath.PLUGIN_STYLES
  return {
    BundleKey.VERSION: manifest[PluginKey.VERSION],
    BundleKey.MANIFEST_BYTES: manifest_path.read_bytes(),
    BundleKey.MAIN_BYTES: main_path.read_bytes(),
    BundleKey.STYLES_BYTES: styles.read_bytes() if styles.is_file() else None,
  }


# ----------------------------------------------------------------------------------------
def fetch_theme(name: str) -> dict:  # waiver: mixed bytes/str envelope
  """
  Resolve a theme's current files, falling back to the vendored cache.

  Guarantees:
    - Never returns files recorded under a theme name other than the one requested.

  Args:
    name: Theme name to resolve, as the manifest records it.

  Returns:
    An envelope carrying the theme's source, version, file bytes, and the upstream error
    whenever a fallback was needed.
  """

  # Domain(obsidian.theme-bundling):
  # # Where a theme's files come from
  # A theme is distributed differently from a plugin: it has no release artefacts, and its two
  # files live at the head of its repository's default branch, which is exactly where Obsidian's
  # own theme installer reads them from. The name recorded for a vault's theme is resolved to a
  # repository through the community-theme catalogue, the same catalogue Obsidian browses.
  # A repository only ever serves the theme whose name its own manifest currently declares, so a
  # repository renamed or repurposed for a different theme is treated as no longer sourcing the
  # original one rather than as an update to it.

  # Contract:
  # Every theme this returns, whatever its source, declares the requested theme name; a
  # repository or cache entry recorded under a different name is never returned as a match.

  cache_dir = cache_root() / CachePath.THEMES / name
  repo = (fetch_theme_catalog().get(name) or {}).get(ThemeKey.REPO)

  # a theme outside the catalogue has no repository to read, so only the cache can serve it
  if not repo:
    error: str | None = THEME_NOT_IN_CATALOG_REASON
  else:
    assets, error = _fetch_theme_assets(repo, name)
    if assets is not None:
      _write_theme_cache(cache_dir, assets)
      return { BundleKey.SOURCE: BundleSourceKind.UPSTREAM, **assets, BundleKey.ERROR: None }

  # fall back to the copy an earlier run vendored, which is what makes a deploy work offline
  cached = _read_theme_cache(cache_dir, name)
  if cached is not None:
    return { BundleKey.SOURCE: BundleSourceKind.CACHE, **cached, BundleKey.ERROR: error }
  return {
    BundleKey.SOURCE: BundleSourceKind.NONE, BundleKey.VERSION: "",
    BundleKey.MANIFEST_BYTES: None, BundleKey.CSS_BYTES: None, BundleKey.ERROR: error,
  }


def _fetch_theme_assets(repo: str, name: str) -> tuple[dict | None, str | None]:
  """
  Read a theme's manifest and stylesheet off its repo's default branch.

  Args:
    repo: Owner/name of the theme's GitHub repo.
    name: Theme name the repo's manifest must declare.

  Returns:
    The asset bytes and no error, or no assets and the reason upstream could not serve them.
  """
  try:
    manifest_bytes = fetch_bytes(
      THEME_ASSET_URL.format(repo = repo, asset = VaultPath.THEME_MANIFEST))
    declared = json.loads(manifest_bytes)

    # guard: the repo must declare the theme we asked for
    if declared.get(ThemeKey.NAME) != name:
      return None, THEME_NAME_MISMATCH_REASON.format(repo = repo, found = declared.get(ThemeKey.NAME))
    css_bytes = fetch_bytes(
      THEME_ASSET_URL.format(repo = repo, asset = VaultPath.THEME_CSS),
      accept = Http.OCTET_STREAM)
  except urllib.error.HTTPError as error:
    return None, THEME_HTTP_REASON.format(repo = repo, code = error.code)
  except (urllib.error.URLError, OSError, ValueError) as error:
    # waiver: exception class name as diagnostic text, not a domain class id
    return None, THEME_FETCH_REASON.format(repo = repo, kind = type(error).__name__)
  return {
    BundleKey.VERSION: declared.get(ThemeKey.VERSION) or "",
    BundleKey.MANIFEST_BYTES: manifest_bytes,
    BundleKey.CSS_BYTES: css_bytes,
  }, None


def _write_theme_cache(cache_dir: Path, assets: dict) -> None:  # waiver: asset bytes envelope
  """
  Mirror a freshly fetched theme into the vendored cache.

  Args:
    cache_dir: Per-theme cache directory.
    assets: Asset bytes as returned by a theme fetch.
  """
  write_bytes(cache_dir / VaultPath.THEME_MANIFEST, assets[BundleKey.MANIFEST_BYTES])
  write_bytes(cache_dir / VaultPath.THEME_CSS, assets[BundleKey.CSS_BYTES])


def _read_theme_cache(cache_dir: Path, name: str) -> dict | None:  # waiver: asset bytes envelope
  """
  Read the vendored files for a theme.

  Args:
    cache_dir: Per-theme cache directory.
    name: Theme name the cached manifest must declare.

  Returns:
    The cached version and asset bytes, or None when the cache is absent or foreign.
  """
  manifest_path = cache_dir / VaultPath.THEME_MANIFEST
  css_path = cache_dir / VaultPath.THEME_CSS
  # guard: no complete cached copy of this theme exists to fall back on
  if not (manifest_path.is_file() and css_path.is_file()):
    return None
  manifest = load_json(manifest_path)

  # guard: a cache entry that names another theme is not this theme's fallback
  if not isinstance(manifest, dict) or manifest.get(ThemeKey.NAME) != name:
    return None
  return {
    BundleKey.VERSION: manifest.get(ThemeKey.VERSION) or "",
    BundleKey.MANIFEST_BYTES: manifest_path.read_bytes(),
    BundleKey.CSS_BYTES: css_path.read_bytes(),
  }


# ----------------------------------------------------------------------------------------
def build_manifest(root: Path) -> dict:  # waiver: manifest of mixed JSON shapes
  """
  Read a vault's whole config surface into a manifest value.

  The palette group is preserved from whatever manifest the repo already carries: it names
  the template the vault grew from, which the config directory itself does not record.

  Guarantees:
    - Carries the group value over from the manifest already on disk at `root`; never derives
      it from the vault's own configuration.

  Args:
    root: Vault repo root, the directory holding the config directory.

  Returns:
    The manifest describing the vault's current configuration.

  Raises:
    WorkerError: When the repo root has no config directory to read.
  """
  vault = root / VaultPath.OBSIDIAN

  # guard: nothing to read without a config directory
  if not vault.is_dir():
    raise WorkerError(NO_CONFIG_DIR_ERROR.format(config_dir = VaultPath.OBSIDIAN, root = root))

  # collect the whole config surface before assembling anything
  omitted: list[str] = []
  config = _capture_config(vault, omitted)

  # Contract:
  # The group field always carries over from whatever manifest already sits at `root`; it is
  # never derived from the vault's own configuration, which does not record it.

  # assemble the manifest from the captured parts
  return {
    ManifestKey.VERSION: MANIFEST_VERSION,
    ManifestKey.GROUP: (load_json(root / VaultPath.MANIFEST) or {}).get(ManifestKey.GROUP),
    ManifestKey.THEME: (config.get(VaultPath.APPEARANCE) or {}).get(AppearanceKey.CSS_THEME) or None,
    ManifestKey.CONFIG: config,
    ManifestKey.SNIPPETS: _capture_snippets(vault),
    ManifestKey.PLUGINS: _capture_plugins(vault, omitted),
    ManifestKey.SECRETS_OMITTED: omitted,
  }


def capture(root: Path) -> dict:  # waiver: report envelope of mixed shapes
  """
  Snapshot a vault's config directory into its manifest.

  Args:
    root: Vault repo root, the directory holding the config directory.

  Returns:
    A report naming the manifest written and what it now carries.

  Raises:
    WorkerError: When the repo root has no config directory to capture.
  """
  manifest = build_manifest(root)
  dump_manifest(root / VaultPath.MANIFEST, manifest)

  # report what the manifest now carries
  return {
    ReportKey.ACTION: CommandKind.CAPTURE,
    ReportKey.MANIFEST: str(root / VaultPath.MANIFEST),
    ReportKey.CONFIG_FILES: sorted(manifest[ManifestKey.CONFIG]),
    ReportKey.SNIPPETS: sorted(manifest[ManifestKey.SNIPPETS]),
    ReportKey.PLUGINS: sorted(manifest[ManifestKey.PLUGINS]),
    ReportKey.THEME: manifest[ManifestKey.THEME],
    ReportKey.SECRETS_OMITTED: manifest[ManifestKey.SECRETS_OMITTED],
    ReportKey.ERRORS: [],
  }


def _capture_config(vault: Path, omitted: list[str]) -> dict:  # waiver: Obsidian config JSON
  """
  Snapshot every top-level config file that is neither derived nor per-device.

  Args:
    vault: The vault's config directory.
    omitted: Accumulator for the dotted paths of secret-looking values.

  Returns:
    A map of config filename to its captured content.
  """

  # Domain(obsidian.vault-capture):
  # # Portable configuration versus per-device state
  # A vault's configuration directory mixes settings that describe the vault and belong in a
  # portable snapshot with settings that describe the device or session viewing it, which would
  # corrupt every other device the snapshot is later deployed onto.
  # A whole configuration file is left out of the snapshot for one of three reasons: it records
  # nothing but window layout or session state; its entire content is already derived from
  # another part of the snapshot, so restoring it separately would let the two copies disagree;
  # or it holds the personal state of whoever uses the device, such as bookmarks, which belongs
  # to that person on that device and must never be laid over another person's own.
  # Within a file that is otherwise worth keeping, a single per-device setting is stripped from
  # it instead of disqualifying the whole file — window zoom is the only such setting today.

  config: dict[str, Any] = {}  # waiver: Obsidian config JSON
  for path in find_all_matching(vault, VaultPath.JSON_GLOB):
    # guard: derived and per-device files never enter the manifest
    if path.name in CONFIG_DENYLIST:
      continue
    data = load_json(path)

    # guard: an unparseable file is left to the operator, not half-captured
    if data is None:
      continue

    # record the file, minus the per-device appearance keys that would not carry to another device
    if path.name == VaultPath.APPEARANCE and isinstance(data, dict):
      data = { key: value for key, value in data.items()
               if key not in APPEARANCE_DEVICE_KEYS }
    config[path.name] = strip_secrets(data, path.name, omitted)
  return config


def _capture_snippets(vault: Path) -> dict:  # waiver: snippet entries of mixed shapes
  """
  Snapshot CSS snippets, recording plugin-shipped ones by name only.

  A snippet identical to what this plugin ships, line endings aside, is the plugin's file:
  storing its body would pin today's version and stop plugin updates from reaching the vault. A
  snippet that differs — personal, or an edited copy — travels with its body.

  Args:
    vault: The vault's config directory.

  Returns:
    A map of snippet filename to its provenance and, for vault-owned snippets, its body.
  """

  # Domain(obsidian.vault-capture):
  # # Provenance of a stylesheet snippet in a captured configuration
  # A snippet whose text matches the one the tooling itself installs, line endings aside, belongs
  # to the tooling, not to the vault, and travels by name alone. Recording its text instead would freeze the copy
  # taken on the day of the capture, so a later improvement to that snippet would never reach any
  # vault restored from the record.
  # A snippet whose text differs — written by hand, or an installed one since edited — belongs to
  # the vault, and travels with its full text. The comparison is what decides ownership: there is
  # no separate list of which snippets are whose, so an edit silently transfers ownership to the
  # vault, and reverting the edit transfers it back.

  shipped = template_root() / VaultPath.SNIPPETS
  snippets: dict[str, Any] = {}  # waiver: snippet entries of mixed shapes
  for path in find_all_matching(vault / VaultPath.SNIPPETS, VaultPath.CSS_GLOB):
    reference = shipped / path.name
    body = path.read_text(encoding = Encoding.UTF8)

    # both sides are read as LF text, so a CRLF copy of a shipped snippet stays the plugin's
    if reference.is_file() and reference.read_text(encoding = Encoding.UTF8) == body:
      snippets[path.name] = { SnippetKey.SOURCE: SnippetSourceKind.PLUGIN, SnippetKey.BODY: None }
    else:
      snippets[path.name] = {
        SnippetKey.SOURCE: SnippetSourceKind.VAULT,
        SnippetKey.BODY: body,
      }
  return snippets


def _capture_plugins(vault: Path, omitted: list[str]) -> dict:  # waiver: plugin settings JSON
  """
  Snapshot every installed community plugin.

  Captures each plugin's settings whole, minus secret-looking values, except a plugin whose
  settings file mixes settings with derived per-path entries or the operator's personal
  per-device state, such as recently used choices — that one keeps only its settings-like
  top-level keys.

  Args:
    vault: The vault's config directory.
    omitted: Accumulator for the dotted paths of secret-looking values.

  Returns:
    A map of plugin id to its enablement, captured version, and captured settings.
  """
  enabled = set(load_json(vault / VaultPath.COMMUNITY_PLUGINS) or [])
  plugins_dir = vault / VaultPath.PLUGINS
  plugins: dict[str, Any] = {}  # waiver: plugin settings JSON
  for directory in (sorted(plugins_dir.iterdir()) if plugins_dir.is_dir() else []):
    # guard: only plugin directories carry a bundle
    if not directory.is_dir():
      continue
    installed = load_json(directory / VaultPath.PLUGIN_MANIFEST) or {}

    # Domain(obsidian.vault-capture):
    # # Plugin settings owned by another writer
    # A plugin's settings are captured whole, because this tool is the only writer able to put
    # them back. Some plugins keep derived state in the same file — entries rebuilt from the
    # vault's notes on every run. That part is owned by its own writer: restoring a captured copy
    # would only be overwritten on the next run, so only the settings around it are captured,
    # and the derived entries are left for their writer to rebuild after a deploy.
    # A plugin's settings file may also carry personal per-device state, such as the choices the
    # user made most recently. That state belongs to whoever uses the device, so it is left out
    # of the snapshot exactly like derived entries, and only the genuine settings are captured.

    # capture settings whole, keeping only the settings part of a file that mixes in derived or personal state
    data = _filter_plugin_data(directory.name, load_json(directory / VaultPath.PLUGIN_DATA))
    data = strip_secrets(data, directory.name, omitted)
    plugins[directory.name] = {
      PluginKey.ENABLED: directory.name in enabled,
      # Not a pin — deploy always installs latest. Kept so the audit can warn that the
      # snapshot was taken under an older schema than the version now installed.
      PluginKey.CAPTURED_VERSION: installed.get(PluginKey.VERSION) or "",
      PluginKey.DATA: data,
    }
  return plugins


def _filter_plugin_data(pid: str,
                        data: Any) -> Any:  # waiver: arbitrary JSON payload — plugin settings shape is not ours
  """
  Keep only the portable part of one plugin's settings payload.

  Args:
    pid: Plugin id the payload belongs to.
    data: The plugin's settings payload, of whatever shape the plugin writes.

  Returns:
    For a plugin that mixes settings with derived or personal state, a new object limited to
    its kept top-level keys, with the personal keys inside the kept blocks removed and the
    source payload left intact. The payload itself for any other plugin, or when it is not
    an object.
  """

  # a plugin with no keep-set keeps its settings whole
  if (keep := PLUGIN_DATA_KEEP.get(pid)) is None:
    return data

  # guard: a payload that is not an object has no top-level keys to keep
  if not isinstance(data, dict):
    return data

  # keep only the listed top-level blocks
  kept = { key: value for key, value in data.items() if key in keep }

  # drop the personal keys inside each kept block into a fresh copy, so the source payload stays intact
  for block, personal in PLUGIN_DATA_DROP.get(pid, {}).items():
    if isinstance(inner := kept.get(block), dict):
      kept[block] = { key: value for key, value in inner.items() if key not in personal }
  return kept


def _filter_portable(manifest: dict) -> dict:  # waiver: manifest of mixed JSON shapes
  """
  Limit a stored manifest to what a capture today would record.

  A manifest written by an older capture may still carry files or settings keys that capture
  now leaves out; this view drops them, so neither deploy nor drift acts on them.

  Args:
    manifest: The manifest as read from the repo.

  Returns:
    A new manifest without the left-out config files and plugin settings keys; every other
    section is the original's.
  """

  # Domain(obsidian.vault-capture):
  # # A snapshot is read through today's exclusions
  # What a snapshot leaves out changes over time: state once captured may later be judged
  # personal, derived or per-device. A snapshot written under older exclusions can therefore
  # still carry what a capture today would leave out.
  # Such a snapshot is always read through the exclusions in force now. Restoring never lays
  # down what capture no longer records, so a device's personal state is not overwritten by an
  # old snapshot, and comparison treats the snapshot as if that content were absent, so it never
  # reports a difference over something no capture would ever produce. The device's own copy of
  # such state is never touched by either operation.

  # rebuild both sections that capture can leave entries out of, keeping every other section as is
  return {
    **manifest,
    ManifestKey.CONFIG: { name: data for name, data in (manifest.get(ManifestKey.CONFIG) or {}).items()
                          if name not in CONFIG_DENYLIST },
    ManifestKey.PLUGINS: { pid: { **entry, PluginKey.DATA: _filter_plugin_data(pid, entry.get(PluginKey.DATA)) }
                           for pid, entry in (manifest.get(ManifestKey.PLUGINS) or {}).items() },
  }


# ----------------------------------------------------------------------------------------
def read_drift(root: Path) -> dict:  # waiver: report envelope of mixed shapes
  """
  Report how a vault's live configuration differs from what its manifest records.

  Writes nothing: the operator decides whether the live vault is right (re-capture) or the
  manifest is (re-deploy).

  Guarantees:
    - Never writes to the manifest or the vault's configuration; only reads state and reports
      differences.
    - An entry that an older manifest carries but capture now leaves out never appears as a
      difference.

  Notes:
    - Reads the manifest at the repo root and the vault's live configuration from disk.

  Args:
    root: Vault repo root, the directory holding the manifest.

  Returns:
    A report listing every difference, plus warnings that are not differences.

  Raises:
    WorkerError: When the repo root carries no readable manifest or no config directory.
    OSError: When a CSS snippet file in the vault cannot be read.
    UnicodeDecodeError: When a CSS snippet file in the vault is not valid UTF-8 text.
  """

  # Contract:
  # This never writes to the manifest or the vault's configuration; it only reads state and
  # reports differences for the operator to arbitrate.

  # Contract:
  # An entry that an older manifest carries but capture now leaves out never appears as a
  # difference.

  # read the manifest the live vault is compared against
  stored = load_json(root / VaultPath.MANIFEST)

  # guard: there is nothing to compare the vault against
  if not isinstance(stored, dict):
    raise WorkerError(NO_MANIFEST_ERROR.format(manifest = VaultPath.MANIFEST, root = root))

  # prepare both sides: the live vault as capture reads it now, and the stored manifest through today's
  # exclusions, so an older manifest's left-out entries compare as absent like on the live side
  stored = _filter_portable(stored)
  live = build_manifest(root)

  # accumulate the differences, and the notes that are not differences
  findings: list[str] = []
  warnings: list[str] = []

  # the theme is a single value, so it reports as one line naming both sides
  if stored.get(ManifestKey.THEME) != live[ManifestKey.THEME]:
    findings.append(
      f"theme: manifest {stored.get(ManifestKey.THEME)!r}, vault {live[ManifestKey.THEME]!r}")

  # compare every section that maps a name to a whole value
  findings += _compare_maps(ManifestKey.CONFIG, stored, live)
  findings += _compare_maps(ManifestKey.SNIPPETS, stored, live)
  findings += _compare_plugins(stored, live, warnings)

  # a manifest that omitted a credential leaves the vault permanently different from it
  if live[ManifestKey.SECRETS_OMITTED]:
    warnings.append(
      WARNING_SECRETS_LIVE.format(
        count = len(live[ManifestKey.SECRETS_OMITTED]), paths = ", ".join(live[ManifestKey.SECRETS_OMITTED])
      )
    )

  # report the differences for the operator to arbitrate
  return {
    ReportKey.ACTION: CommandKind.DRIFT,
    ReportKey.DRIFT: findings,
    ReportKey.WARNINGS: warnings,
    ReportKey.ERRORS: [],
  }


def _compare_maps(section: str, stored: dict, live: dict) -> list[str]:
  """
  Compare one manifest section that maps a name to a whole value.

  Args:
    section: Manifest key of the section to compare.
    stored: The manifest as recorded in the repo.
    live: The manifest as the vault stands now.

  Returns:
    One line per name that was added, removed, or changed.
  """
  before = stored.get(section) or {}
  after = live.get(section) or {}
  findings = [DRIFT_VAULT_ONLY.format(section = section, name = name)
              for name in sorted(set(after) - set(before))]
  findings += [DRIFT_MANIFEST_ONLY.format(section = section, name = name)
               for name in sorted(set(before) - set(after))]
  findings += [DRIFT_DIFFERS.format(section = section, name = name)
               for name in sorted(set(before) & set(after)) if before[name] != after[name]]
  return findings


def _compare_plugins(stored: dict, live: dict, warnings: list[str]) -> list[str]:
  """
  Compare the plugin map, separating settings drift from a version that moved on.

  Args:
    stored: The manifest as recorded in the repo.
    live: The manifest as the vault stands now.
    warnings: Accumulator for versions that advanced past what was captured.

  Returns:
    One line per plugin that was added, removed, re-enabled, or whose settings changed.
  """
  before = stored.get(ManifestKey.PLUGINS) or {}
  after = live.get(ManifestKey.PLUGINS) or {}
  findings = [DRIFT_PLUGIN_INSTALLED_ONLY.format(pid = pid)
              for pid in sorted(set(after) - set(before))]
  findings += [DRIFT_PLUGIN_MANIFEST_ONLY.format(pid = pid)
               for pid in sorted(set(before) - set(after))]

  # compare enablement and settings of every plugin both sides carry
  for pid in sorted(set(before) & set(after)):
    was, now = before[pid], after[pid]
    if was.get(PluginKey.ENABLED) != now.get(PluginKey.ENABLED):
      findings.append(
        DRIFT_PLUGIN_ENABLED.format(pid = pid, was = was.get(PluginKey.ENABLED), now = now.get(PluginKey.ENABLED))
      )
    if was.get(PluginKey.DATA) != now.get(PluginKey.DATA):
      findings.append(DRIFT_SETTINGS_DIFFER.format(pid = pid))

    # Domain(obsidian.vault-capture):
    # # A version that moved on is not settings drift
    # A plugin's version at the moment it was captured is recorded only so a later comparison can
    # tell two situations apart: settings that genuinely changed since the snapshot, and settings
    # that only look different because the installed plugin has migrated its own schema past what
    # the snapshot recorded. Only the first is drift the snapshot should be blamed for; the second
    # is a signal that the snapshot itself has gone stale and is due for a fresh capture. A
    # settings difference is reported as drift whatever the versions say; the staleness signal is
    # raised beside it, as a separate warning, so the operator can read the difference in context.

    # compare the version captured then against the version installed now
    captured, installed = was.get(PluginKey.CAPTURED_VERSION), now.get(PluginKey.CAPTURED_VERSION)

    # a settings snapshot taken under an older plugin may predate that plugin's own migration
    if captured and installed and captured != installed:
      warnings.append(WARNING_VERSION_MOVED.format(pid = pid, captured = captured, installed = installed))
  return findings


# ----------------------------------------------------------------------------------------
def deploy(root: Path) -> dict:  # waiver: report envelope of mixed shapes
  """
  Rebuild a vault's config directory from its manifest.

  Guarantees:
    - A plugin id reaches the enablement file only when this run wrote that plugin's bundle
      into the vault; every skipped plugin is named in the report's error list instead.
    - Never takes a top-level config file or a plugin settings key that capture leaves out from the
      manifest, even when an older manifest still carries it; a bookmarks file already in the vault
      is neither written nor removed, and a personal plugin settings key keeps the device's own value.

  Notes:
    - Creates the vault's config directory when it is missing and overwrites the files it writes there.
    - Fetches the community catalog and every plugin bundle or theme this plugin does not ship from GitHub, and
      mirrors what it fetched into the user's cache; an unreachable upstream falls back to that cache and is
      reported as an error.

  Args:
    root: Vault repo root, the directory holding the manifest.

  Returns:
    A report naming what was written, with a non-empty error list when anything was
    skipped.

  Raises:
    WorkerError: When the repo root carries no readable manifest.
    OSError: When a file cannot be written into the vault.
  """
  manifest = load_json(root / VaultPath.MANIFEST)

  # guard: deploy has no other source of truth
  if not isinstance(manifest, dict):
    raise WorkerError(NO_MANIFEST_ERROR.format(manifest = VaultPath.MANIFEST, root = root))

  # the config directory may not exist at all on a fresh checkout
  vault = root / VaultPath.OBSIDIAN
  vault.mkdir(parents = True, exist_ok = True)

  # Contract:
  # Deploy never takes a top-level config file or a plugin settings key that capture leaves out
  # from the manifest, even when an older manifest still carries it; a bookmarks file already in
  # the vault is neither written nor removed, and a personal plugin settings key keeps the
  # device's own value.

  # unpack the sections deploy writes, never what an older capture recorded and capture now leaves out
  errors: list[str] = []
  portable = _filter_portable(manifest)

  # lay down every top-level config file the manifest carries
  written_config: list[str] = []
  for name, data in portable[ManifestKey.CONFIG].items():
    # guard: a name that is not a plain filename would escape the config directory
    if not is_safe_name(name):
      errors.append(CONFIG_UNSAFE_ERROR.format(name = name))
      continue
    dump_json(vault / name, data)
    written_config.append(name)

  # snippets, plugins, enablement, and theme complete the vault
  snippets = _deploy_snippets(vault, manifest.get(ManifestKey.SNIPPETS) or {}, errors)
  installed = _deploy_plugins(vault, portable[ManifestKey.PLUGINS], errors)

  # Contract:
  # A plugin id appears in the enablement file only when this run wrote that plugin's
  # bundle into the vault; a skipped plugin is never enabled.

  # enable only what actually landed, so the vault never turns on a plugin with no bundle
  landed = { record[PluginKey.ID] for record in installed }
  dump_json(vault / VaultPath.COMMUNITY_PLUGINS,
            [pid for pid, entry in portable[ManifestKey.PLUGINS].items()
             if entry.get(PluginKey.ENABLED) and pid in landed])
  theme = _deploy_theme(vault, manifest.get(ManifestKey.THEME), errors)

  # report what was written, naming everything that was skipped
  return {
    ReportKey.ACTION: CommandKind.DEPLOY,
    ReportKey.CONFIG_FILES: sorted(written_config),
    ReportKey.SNIPPETS: snippets,
    ReportKey.PLUGINS: installed,
    ReportKey.THEME: theme,
    ReportKey.SECRETS_OMITTED: manifest.get(ManifestKey.SECRETS_OMITTED) or [],
    ReportKey.ERRORS: errors,
  }


def _deploy_snippets(vault: Path, snippets: dict, errors: list[str]) -> list[str]:
  """
  Write vault-owned snippet bodies and re-copy plugin-shipped ones from the plugin.

  Args:
    vault: The vault's config directory.
    snippets: The manifest's snippet map.
    errors: Accumulator for snippets that could not be written.

  Returns:
    The filenames actually written, sorted.
  """
  shipped = template_root() / VaultPath.SNIPPETS
  written: list[str] = []
  for name, entry in sorted(snippets.items()):
    # guard: a name that is not a plain filename would escape the snippets directory
    if not is_safe_name(name):
      errors.append(SNIPPET_UNSAFE_ERROR.format(name = name))
      continue
    target = vault / VaultPath.SNIPPETS / name
    if entry.get(SnippetKey.SOURCE) == SnippetSourceKind.PLUGIN:
      reference = shipped / name

      # guard: the manifest claims this plugin ships the snippet, and it no longer does
      if not reference.is_file():
        errors.append(SNIPPET_NOT_SHIPPED_ERROR.format(name = name))
        continue
      write_bytes(target, reference.read_bytes())
    else:
      body = entry.get(SnippetKey.BODY)

      # guard: a vault-owned snippet without a body cannot be reconstructed
      if not isinstance(body, str):
        errors.append(SNIPPET_NO_BODY_ERROR.format(name = name))
        continue
      write_bytes(target, body.encode(Encoding.UTF8))
    written.append(name)
  return written


def _deploy_plugins(vault: Path, plugins: dict, errors: list[str]) -> list[dict]:
  """
  Install every plugin in the manifest and lay its captured settings back down.

  A device's personal settings keys, such as Iconize's recently used icons, survive the
  write: the captured payload never overwrites the device's own values of those keys.

  Args:
    vault: The vault's config directory.
    plugins: The manifest's plugin map.
    errors: Accumulator for plugins that could not be resolved.

  Returns:
    One record per installed plugin, naming where its bundle came from and at which
    version.
  """
  catalog = fetch_community_catalog()
  bundled_root = template_root() / VaultPath.PLUGINS
  installed: list[dict] = []

  # a bundle this plugin ships wins over anything upstream could serve
  for pid, entry in plugins.items():
    # guard: a plugin id that is not a plain name would escape the plugins directory
    if not is_safe_name(pid):
      errors.append(PLUGIN_UNSAFE_ERROR.format(pid = pid))
      continue
    destination = vault / VaultPath.PLUGINS / pid
    bundled = bundled_root / pid
    if bundled.is_dir():
      version = install_bundled(bundled, destination)
      installed.append({ PluginKey.ID: pid, BundleKey.SOURCE: BundleSourceKind.BUNDLED,
                         BundleKey.VERSION: version })
    else:
      resolved = fetch_bundle(pid, resolve_plugin_repo(pid, catalog, repo = entry.get(PluginKey.REPO)))

      # guard: an unresolvable plugin is reported and skipped, never half-written
      if resolved[BundleKey.SOURCE] == BundleSourceKind.NONE:
        errors.append(PLUGIN_UNRESOLVED_ERROR.format(pid = pid, error = resolved[BundleKey.ERROR]))
        continue
      install_resolved(resolved, destination)
      if resolved[BundleKey.ERROR]:
        errors.append(PLUGIN_FROM_CACHE_ERROR.format(pid = pid, error = resolved[BundleKey.ERROR]))
      installed.append({ PluginKey.ID: pid, BundleKey.SOURCE: resolved[BundleKey.SOURCE],
                         BundleKey.VERSION: resolved[BundleKey.VERSION] })

    # captured settings land after the bundle, so the plugin reads them on first launch,
    # carrying over the personal keys the device's own settings file already holds
    data = entry.get(PluginKey.DATA)
    if data is not None:
      live = load_json(destination / VaultPath.PLUGIN_DATA)
      dump_json(destination / VaultPath.PLUGIN_DATA, _merge_personal(pid, data, live))
  return installed


def _merge_personal(pid: str,
                    data: Any,
                    live: Any) -> Any:  # waiver: arbitrary JSON payload — plugin settings shape is not ours
  """
  Carry a device's personal plugin settings over into a captured settings payload.

  Personal keys are the per-device values a capture leaves out, so the payload never holds
  them and the device's own file stays their only source.

  Args:
    pid: Plugin id the payload belongs to.
    data: The captured settings payload about to be written.
    live: The plugin's settings file as the device holds it now, or None when there is none.

  Returns:
    A copy of the payload with each personal key the live file holds put back into its block,
    or the payload unchanged when either side is not an object.
  """

  # guard: only an object payload over an object live file has personal keys to carry
  if not isinstance(data, dict) or not isinstance(live, dict):
    return data

  # put each personal key the device holds back into a fresh copy of its block
  merged = dict(data)
  for block, personal in PLUGIN_DATA_DROP.get(pid, {}).items():
    inner, held = merged.get(block), live.get(block)
    if isinstance(inner, dict) and isinstance(held, dict):
      merged[block] = { **inner, **{ key: held[key] for key in personal if key in held } }
  return merged


def install_bundled(bundled: Path, destination: Path) -> str:
  """
  Copy a bundle this plugin ships into the vault.

  Guarantees:
    - The bundle's CommonJS entry point lands under the entry-point name Obsidian loads, byte for byte.
    - A stylesheet already in the destination is removed when the bundle carries none.

  Args:
    bundled: Source directory inside the plugin's templates.
    destination: Per-plugin directory inside the vault.

  Returns:
    The bundled version, or an empty string when its manifest declares none.
  """

  # Contract:
  # After the call the destination holds a stylesheet only when the bundle carries one;
  # a stylesheet left there by an earlier install is never kept alongside a bundle without it.

  # Contract:
  # The bundle ships its entry point as CommonJS source, the form Obsidian's loader evaluates, and the
  # destination receives those bytes unchanged under the entry-point name the loader opens.

  # copy each asset the bundle ships under the name the vault expects, and drop a stale stylesheet
  shipped = ((VaultPath.PLUGIN_MANIFEST, VaultPath.PLUGIN_MANIFEST),
             (VaultPath.PLUGIN_MAIN_SOURCE, VaultPath.PLUGIN_MAIN),
             (VaultPath.PLUGIN_STYLES, VaultPath.PLUGIN_STYLES))
  for source_name, name in shipped:
    source = bundled / source_name
    if source.is_file():
      write_bytes(destination / name, source.read_bytes())
    elif name == VaultPath.PLUGIN_STYLES:
      # a bundle without a stylesheet must not leave an older one behind
      (destination / name).unlink(missing_ok = True)
  manifest = load_json(bundled / VaultPath.PLUGIN_MANIFEST) or {}
  return manifest.get(PluginKey.VERSION) or ""


def install_resolved(resolved: dict, destination: Path) -> None:  # waiver: asset bytes envelope
  """
  Write a resolved bundle's assets into the vault.

  Guarantees:
    - A stylesheet already in the destination is removed when the bundle carries none.

  Args:
    resolved: Envelope returned by bundle resolution.
    destination: Per-plugin directory inside the vault.
  """

  # Contract:
  # After the call the destination holds a stylesheet only when the bundle carries one;
  # a stylesheet left there by an earlier install is never kept alongside a bundle without it.

  # write the assets the resolved bundle carries and drop a stale stylesheet
  write_bytes(destination / VaultPath.PLUGIN_MANIFEST, resolved[BundleKey.MANIFEST_BYTES])
  write_bytes(destination / VaultPath.PLUGIN_MAIN, resolved[BundleKey.MAIN_BYTES])
  if resolved[BundleKey.STYLES_BYTES] is not None:
    write_bytes(destination / VaultPath.PLUGIN_STYLES, resolved[BundleKey.STYLES_BYTES])
  else:
    # a bundle without a stylesheet must not leave an older one behind
    (destination / VaultPath.PLUGIN_STYLES).unlink(missing_ok = True)


def _deploy_theme(vault: Path, theme: str | None, errors: list[str]) -> str | None:
  """
  Install the recorded theme into the vault, replacing whatever copy is already there.

  Args:
    vault: The vault's config directory.
    theme: Theme name recorded in the manifest, or None when the vault uses the default.
    errors: Accumulator that gains an entry naming a theme that fails validation or that
      neither upstream nor the cache could serve.

  Returns:
    The theme name, or None when the manifest recorded none or named one this refuses to
    use.
  """

  # Domain(obsidian.theme-bundling):
  # # A theme is restored on the same terms as everything else in a vault
  # Rebuilding a vault's configuration lays every part of it down from the captured record, replacing
  # whatever the target already held: its settings files, its snippets, its plugins. The theme is not
  # an exception to that. Treating it as one is what left vaults rendering with no theme at all, so a
  # rebuild installs the recorded theme whether or not a copy of it is already present.

  # guard: a vault on the default theme has nothing to install
  if not theme:
    return None

  # guard: a theme name that is not a plain name would escape the themes directory
  if not is_safe_name(theme):
    errors.append(THEME_UNSAFE_ERROR.format(theme = theme))
    return None

  # fetch the theme the way Obsidian would, and write both its files beside each other
  destination = vault / VaultPath.THEMES / theme
  resolved = fetch_theme(theme)

  # guard: an unresolvable theme is reported and skipped, never half-written
  if resolved[BundleKey.SOURCE] == BundleSourceKind.NONE:
    errors.append(THEME_UNRESOLVED_ERROR.format(theme = theme, error = resolved[BundleKey.ERROR]))
    return theme
  write_bytes(destination / VaultPath.THEME_MANIFEST, resolved[BundleKey.MANIFEST_BYTES])
  write_bytes(destination / VaultPath.THEME_CSS, resolved[BundleKey.CSS_BYTES])
  if resolved[BundleKey.ERROR]:
    errors.append(THEME_FROM_CACHE_ERROR.format(theme = theme, error = resolved[BundleKey.ERROR]))
  return theme


# ----------------------------------------------------------------------------------------
def query_personal_state(root: Path) -> list[str]:
  """
  Name the personal state an older capture left in a vault's manifest.

  Notes:
    - Reads the manifest at the repo root and writes nothing.

  Args:
    root: Vault repo root, the directory holding the manifest.

  Returns:
    The dotted manifest paths still to strip, empty once the manifest is clean.

  Raises:
    WorkerError: When the repo root carries no readable manifest.
  """
  return _find_all_personal(_read_manifest(root))


def delete_personal_state(root: Path) -> dict:  # waiver: report envelope of mixed shapes
  """
  Strip the personal state an older capture left in a vault's manifest.

  Guarantees:
    - Removes exactly the bookmarks config entry and Iconize's recently used icons key; every
      other key keeps its value and its order.
    - A manifest with nothing to strip is not rewritten, so its bytes stay unchanged.

  Notes:
    - Reads the manifest at the repo root and rewrites that file in place, with a trailing newline, when personal
      state was found.

  Args:
    root: Vault repo root, the directory holding the manifest.

  Returns:
    A report naming the manifest and the dotted paths removed from it.

  Raises:
    WorkerError: When the repo root carries no readable manifest.
    OSError: When the manifest cannot be rewritten.
  """

  # Contract:
  # Exactly the bookmarks config entry and Iconize's recently used icons key are removed;
  # every other key keeps its value and its order.

  # Contract:
  # A manifest with nothing to strip is not rewritten; its bytes stay unchanged.

  # read the manifest and name what it still carries before anything is removed
  path = root / VaultPath.MANIFEST
  manifest = _read_manifest(root)
  stripped = _find_all_personal(manifest)

  # remove exactly the two entries in place, so every other key keeps its value and its order
  if isinstance(config := manifest.get(ManifestKey.CONFIG), dict):
    config.pop(VaultPath.BOOKMARKS, None)
  if (iconize := _find_iconize_settings(manifest)) is not None:
    iconize.pop(IconizeKey.RECENT_ICONS, None)

  # a clean manifest is never rewritten, so a repeated run leaves its bytes alone
  if stripped:
    dump_manifest(path, manifest)

  # report what was removed, an empty list meaning the manifest was already clean
  return {
    ReportKey.ACTION: CommandKind.STRIP_PERSONAL,
    ReportKey.MANIFEST: str(path),
    ReportKey.STRIPPED: stripped,
    ReportKey.ERRORS: [],
  }


def _read_manifest(root: Path) -> dict:  # waiver: manifest of mixed JSON shapes
  """
  Read the manifest at a vault repo root.

  Notes:
    - Reads the manifest file from disk and writes nothing.

  Args:
    root: Vault repo root, the directory holding the manifest.

  Returns:
    The parsed manifest.

  Raises:
    WorkerError: When the manifest is absent, does not parse, or is not a JSON object.
  """
  manifest = load_json(root / VaultPath.MANIFEST)

  # guard: anything but an object is no manifest to work on
  if not isinstance(manifest, dict):
    raise WorkerError(NO_MANIFEST_ERROR.format(manifest = VaultPath.MANIFEST, root = root))
  return manifest


def _find_all_personal(manifest: dict) -> list[str]:  # waiver: manifest of mixed JSON shapes
  """
  Find the personal state a manifest still carries.

  Args:
    manifest: The manifest as read from the repo.

  Returns:
    The dotted manifest paths of the personal entries present, bookmarks first.
  """
  found: list[str] = []

  # bookmarks sit in the config map as a whole file; recent icons inside Iconize's settings
  if VaultPath.BOOKMARKS in (manifest.get(ManifestKey.CONFIG) or {}):
    found.append(PERSONAL_BOOKMARKS_PATH)
  if IconizeKey.RECENT_ICONS in (_find_iconize_settings(manifest) or {}):
    found.append(PERSONAL_RECENT_ICONS_PATH)
  return found


def _find_iconize_settings(manifest: dict) -> dict | None:  # waiver: manifest of mixed JSON shapes
  """
  Find the settings block of Iconize's captured payload inside a manifest.

  Args:
    manifest: The manifest as read from the repo.

  Returns:
    The settings block itself, so an edit to it edits the manifest, or None when the manifest
    carries no Iconize entry, no object payload for it, or no object settings block in it.
  """
  entry = (manifest.get(ManifestKey.PLUGINS) or {}).get(IconizeKey.PLUGIN_ID)
  data = entry.get(PluginKey.DATA) if isinstance(entry, dict) else None
  settings = data.get(IconizeKey.SETTINGS) if isinstance(data, dict) else None
  return settings if isinstance(settings, dict) else None


# ----------------------------------------------------------------------------------------
def query_plugin_repo(pid: str, *, write_cache: bool = True) -> dict:  # waiver: report envelope of mixed shapes
  """
  Resolve one community plugin's GitHub repo from the catalog.

  Args:
    pid: Plugin id as the community catalog records it.
    write_cache: Whether a catalog fetched from upstream also refreshes the cached copy.

  Returns:
    A report carrying the id and its `owner/name` repo, or a null repo plus one error when the
    id is unknown or the catalog could not be read at all.
  """
  catalog = fetch_community_catalog(write_cache = write_cache)
  report: dict = { ReportKey.ACTION: CommandKind.LOOKUP, PluginKey.ID: pid,
                   PluginKey.REPO: None, ReportKey.ERRORS: [] }

  # guard: an empty catalog means upstream was unreachable with no cached copy, or the catalog did not parse
  if not catalog:
    report[ReportKey.ERRORS].append(CATALOG_UNAVAILABLE_ERROR)
    return report

  # an id the catalog does not carry is the caller's to spell right or to install bundled
  if (entry := catalog.get(pid)) is None:
    # waiver: one-off error message the update-plugin skill matches, not a reusable key
    report[ReportKey.ERRORS].append(f"{pid} not in the Obsidian community catalog")
    return report
  report[PluginKey.REPO] = entry.get(PluginKey.REPO)
  return report


def _run_strip_check(root: Path) -> int:
  """
  Print which personal state a vault's manifest still carries, writing nothing.

  Notes:
    - Reads the manifest at the repo root and prints one JSON report on stdout, whether or not the manifest could be
      read.

  Args:
    root: Vault repo root, the directory holding the manifest.

  Returns:
    Zero while personal state is left to strip, one when the manifest is clean, and also when it is absent,
    unparsable or not a JSON object.
  """
  try:
    pending = query_personal_state(root)
  # guard: an absent, unparsable or non-object manifest carries no personal state to strip, so the step does not
  # apply: the next capture rewrites such a file whole
  except WorkerError as error:
    print(json.dumps({ ReportKey.ACTION: CommandKind.STRIP_PERSONAL, ReportKey.ERRORS: [str(error)] }, indent = 2))
    return 1

  # name what is left, so the operator sees why the step still applies
  print(json.dumps({ ReportKey.ACTION: CommandKind.STRIP_PERSONAL, ReportKey.PERSONAL_STATE: pending,
                     ReportKey.ERRORS: [] }, indent = 2))
  return 0 if pending else 1


def main(argv: list[str]) -> int:
  """
  Run one subcommand and print its JSON report.

  Guarantees:
    - `strip-personal --check` exits 0 while personal state is left to strip in the manifest and 1 otherwise, and
      never writes. A clean manifest, and also an absent, unparsable or non-object manifest, reads as nothing to
      strip.

  Notes:
    - Prints the JSON report on stdout, including when the subcommand fails.
    - The root argument names a directory inside the vault repository (default: `$LAZY_REPO_ROOT`, then the working
      directory); the vault is the root of the checkout that directory sits in, or that directory itself outside git.

  Args:
    argv: Command-line arguments without the program name.

  Returns:
    Zero when the run reported no errors, one otherwise. The strip check answers differently: zero
    while personal state is left to strip, one when the manifest is clean, and also when it is absent, unparsable
    or not a JSON object.
  """

  # Contract:
  # `strip-personal --check` exits 0 while personal state is left to strip in the manifest and 1 otherwise,
  # and never writes. A clean manifest, and also an absent, unparsable or non-object manifest, reads as
  # nothing to strip.

  # declare every subcommand with its own arguments
  # waiver: argparse CLI signature
  parser = argparse.ArgumentParser(prog = "vault_manifest", description = __doc__)
  # waiver: argparse CLI signature
  sub = parser.add_subparsers(dest = "command", required = True)
  for name, help_text in (
      (CommandKind.CAPTURE, "snapshot the vault config into the manifest"),
      (CommandKind.DEPLOY, "rebuild the vault config from the manifest"),
      (CommandKind.DRIFT, "report how the vault config differs from the manifest")):
    child = sub.add_parser(name, help = help_text)
    # waiver: argparse CLI signature
    child.add_argument("root", nargs = "?", default = None,
                       help = "directory inside the vault repo (default: $LAZY_REPO_ROOT, then the cwd)")
  # waiver: argparse CLI signature
  sub.add_parser(CommandKind.LOOKUP, help = "print a community plugin's GitHub repo") \
     .add_argument("id", help = "plugin id as the community catalog records it")
  # waiver: argparse CLI signature
  strip = sub.add_parser(CommandKind.STRIP_PERSONAL, help = "strip personal per-device state from the manifest")
  # waiver: argparse CLI signature
  strip.add_argument("root", nargs = "?", default = None,
                     help = "directory inside the vault repo (default: $LAZY_REPO_ROOT, then the cwd)")
  # waiver: argparse CLI signature
  strip.add_argument("--check", action = "store_true",
                     help = "write nothing; exit 0 while personal state is left to strip, 1 otherwise")

  # `lookup` reads the catalog alone, so it never resolves a vault root
  args = parser.parse_args(argv)
  if args.command == CommandKind.LOOKUP:
    report = query_plugin_repo(args.id)
    print(json.dumps(report, indent = 2, ensure_ascii = False))
    return 1 if report[ReportKey.ERRORS] else 0

  # resolve the vault root before any subcommand touches disk: the checkout the root argument, else
  # `$LAZY_REPO_ROOT`, else the cwd sits in
  start = Path(args.root).expanduser() if args.root else None
  root = obsidian_locator.query_repo_root(start)

  # the check answers the migration predicate: 0 while something is left to strip, 1 for a clean or absent manifest;
  # the core migration engine applies a step's `verb` predicate only on exit 0
  if args.command == CommandKind.STRIP_PERSONAL and args.check:
    return _run_strip_check(root)

  # every other subcommand prints its own report and fails on any error it names
  handlers = { CommandKind.CAPTURE: capture, CommandKind.DEPLOY: deploy, CommandKind.DRIFT: read_drift,
               CommandKind.STRIP_PERSONAL: delete_personal_state }
  try:
    report = handlers[args.command](root)
  except WorkerError as error:
    print(json.dumps({ ReportKey.ACTION: args.command, ReportKey.ERRORS: [str(error)] }, indent = 2))
    return 1
  print(json.dumps(report, indent = 2, ensure_ascii = False))
  return 1 if report[ReportKey.ERRORS] else 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
