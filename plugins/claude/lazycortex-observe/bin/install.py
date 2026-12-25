"""
Mechanical helpers for the lazy-observe.install skill.

Provides template rendering, path resolution, token / answer persistence, agent
binary discovery, service load/unload helpers for both macOS launchd and Linux
systemd, and a best-effort smoke test against the lazycortex-core metrics
endpoint. Stdlib-only — the embedded template engine handles only the small
`{{ name }}` / `{% if/elif/endif %}` / `{% for %}` dialect used by the shipped
templates. An unsupported block directive raises `SyntaxError`, while an unsupported value expression is
read as a plain variable name and renders that variable's value, or an empty string when it is unbound.
"""
from __future__ import annotations

from typing import Iterable, TypedDict

import argparse
import configparser
import contextlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import observe_locator as _plugin_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


XDG_CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
XDG_DATA_HOME = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local/share"))
XDG_STATE_HOME = Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local/state"))

ANSWER_FILE = XDG_CONFIG_HOME / "lazycortex" / "observe.toml"
TOKEN_FILE = XDG_CONFIG_HOME / "lazycortex" / "observe.token"
DATA_DIR = XDG_DATA_HOME / "lazycortex" / "observe"
LOG_DIR_MAC = Path.home() / "Library" / "Logs" / "lazycortex-observe"

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"
DASHBOARD_DIR = Path(__file__).resolve().parent.parent / "dashboards"
GRAFANA_ALERT_RULES = Path(__file__).resolve().parent.parent / "alerts" / "lazycortex-runtime.grafana.yaml"

# Lowercase key-name fragments that mark credential material; a key containing any is refused
_SECRET_KEY_FRAGMENTS = ("token", "secret", "password", "passwd", "key")
# Refusal text the non-secret writer raises for a secret key, formatted with the offending `key`
SECRET_KEY_REFUSAL = "refused to write secret key {key!r} into the answer file"
# Rendering-error text for a template directive outside the dialect, formatted with the `directive`
UNSUPPORTED_DIRECTIVE_ERROR = "unsupported template directive: {directive!r}"
# Rendering-error text for a template that ends inside an open block, formatted with the `block` keyword
UNCLOSED_BLOCK_ERROR = "template ended with unclosed {{% {block} %}} block"
# Rendering-error text for a `for` directive over a value that cannot be iterated, formatted with the `seq`
NON_ITERABLE_ERROR = "non-iterable in for: {seq!r}"
# Host-detection error for a platform no service manager here drives, formatted with the `platform` token
UNSUPPORTED_PLATFORM_ERROR = "unsupported platform: {platform!r}"
# Headline of the error the core-CLI resolver raises when no discovery stage finds the binary
CORE_CLI_NOT_FOUND = "lazycortex-core CLI not found"
# Error text for a core-CLI verb that exits non-zero, formatted with the `verb` and its `stderr` excerpt
CORE_CLI_FAILED_ERROR = "lazycortex-core {verb} failed: {stderr}"
# Error text for a core-CLI verb whose stdout is not JSON, formatted with the `verb` and the decode `error`
CORE_CLI_UNPARSEABLE_ERROR = "lazycortex-core {verb} printed unparseable JSON: {error}"
# TOML boolean literals as they appear in the answer file, one per Python truth value
_TOML_TRUE = "true"
_TOML_FALSE = "false"
# Owner-read-write-only mode the token file is tightened to
_TOKEN_FILE_MODE = 0o600
# Suffix of the sibling temp file every atomic write goes through
_TMP_SUFFIX = ".tmp"
# Default mode of a newly created file before the process umask is applied
_NEW_FILE_MODE = 0o666
# Answer-file key written bare; any other key is written as a quoted TOML key
_BARE_KEY_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
# A double-quoted value as the old answer-file writer emitted it: only `\` and `"` escaped inside.
_LEGACY_QUOTED_RE = re.compile(r'"((?:[^"\\]|\\["\\])*)"', re.DOTALL)
# A line that opens with a bare or quoted key followed by `=`
_ANSWER_LINE_RE = re.compile(r'^(?:"(?:[^"\\]|\\.)*"|[A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(.*)$')
# Metric-family name of the core runtime's own exposition
_RUNTIME_METRIC_FAMILY = "lazycortex_runtime"
# Number of leading bytes of the metrics body the probe inspects for the runtime family
_METRICS_PROBE_READ_BYTES = 4096
# Agent-kind tokens of the observe.toml contract, each mapped to its external binary names in priority order
_AGENT_BINARY_CANDIDATES = {
  "alloy":   [ "alloy", "grafana-alloy" ],
  "otelcol": [ "otelcol", "otelcol-contrib" ],
}

# Sibling plugin CLI binary name — the § 1c boundary contract
_CORE_CLI_NAME = "lazycortex-core"
# The directory holding this plugin's own tree, where a development checkout keeps the neighbouring plugins
_SIBLING_BASE = Path(__file__).resolve().parents[2]
# Core-CLI verb that lists the host's registered daemons
# waiver: external core-CLI subcommand, not an internal key
_DAEMON_LIST_VERB = "daemon-list"
# Core-CLI verb that writes the scrape-target file
# waiver: external core-CLI subcommand, not an internal key
_SCRAPE_FILE_VERB = "metrics-scrape-file"
# Subprocess wall-clock cap in seconds for the registry call
_CORE_CLI_TIMEOUT_SEC = 30
# Number of leading stderr characters a failed core-CLI call carries into its error message
_STDERR_EXCERPT_LEN = 300
# External scraper process names probed by the coverage pre-flight
_SCRAPER_PROCESS_NAMES = ("prometheus", "otelcol", "alloy", "grafana-agent")

# External Grafana process-table markers
_GRAFANA_SERVER_MARKERS = ("grafana server", "grafana-server")
# External Grafana CLI flag naming the config file
_GRAFANA_CONFIG_FLAG = "--config="
# External Grafana CLI flag naming the homepath
_GRAFANA_HOMEPATH_FLAG = "--homepath="
# External grafana.ini section holding the path settings
_GRAFANA_PATHS_SECTION = "paths"
# External grafana.ini key naming the provisioning directory
_GRAFANA_PROVISIONING_KEY = "provisioning"
# Grafana's own documented default, relative to its homepath
_GRAFANA_DEFAULT_PROVISIONING = "conf/provisioning"
# External Grafana provisioning-tree layout name
_GRAFANA_DASHBOARDS_SUBDIR = "dashboards"
# Packaged grafana.ini locations probed when no running server names its own config
_GRAFANA_CONFIG_CANDIDATES = (
  XDG_CONFIG_HOME / "grafana" / "grafana.ini",
  Path("/opt/homebrew/etc/grafana/grafana.ini"),
  Path("/usr/local/etc/grafana/grafana.ini"),
  Path("/etc/grafana/grafana.ini"),
)
# Answer-file key of the operator's dashboards-directory override
_ANSWER_KEY_DASHBOARD_DIR = "grafana_dashboards_dir"
# Subprocess wall-clock cap in seconds for the process-table read
_PS_TIMEOUT_SEC = 5
# File suffix of a shipped dashboard
_JSON_SUFFIX = ".json"
# External Grafana provisioning-tree layout name of the alert-rule directory
_GRAFANA_ALERTING_SUBDIR = "alerting"
# External Grafana provisioning-tree layout name of the data-source directory
_GRAFANA_DATASOURCES_SUBDIR = "datasources"
# Name of the one alert-rule file the plugin owns in the alerting directory
_ALERT_RULES_FILE = "lazycortex-runtime.yaml"
# Placeholder the shipped alert-rule file carries where the data-source UID goes
_DATASOURCE_UID_TOKEN = "__LAZYCORTEX_DATASOURCE_UID__"
# Answer-file key of the operator's alerting-directory override
_ANSWER_KEY_ALERTING_DIR = "grafana_alerting_dir"
# Answer-file key of the operator's data-source UID override
_ANSWER_KEY_DATASOURCE_UID = "grafana_datasource_uid"
# External Grafana data-source type the alert rules query
_PROMETHEUS_DATASOURCE_TYPE = "prometheus"
# File suffixes of a Grafana data-source provisioning file
_YAML_SUFFIXES = (".yml", ".yaml")
# External top-level key of a Grafana data-source provisioning file that lists the data sources
_DATASOURCES_KEY = "datasources"
# External data-source key naming the data-source type
_DATASOURCE_TYPE_KEY = "type"
# External data-source key naming the data-source UID
_DATASOURCE_UID_KEY = "uid"
# External data-source key marking the default data source
_DATASOURCE_DEFAULT_KEY = "isDefault"
# External data-source keys read from a provisioning file; nothing else in it is kept
_DATASOURCE_KEYS = ("name", _DATASOURCE_TYPE_KEY, _DATASOURCE_UID_KEY, _DATASOURCE_DEFAULT_KEY)
# External YAML literal of a data source marked as the default one
_YAML_TRUE = "true"
# Grafana organisation the plugin's alert rules belong to
_GRAFANA_ORG_ID = 1
# A rule or delete entry of the shipped alert-rule file; group 1 is the rule UID
_RULE_UID_RE = re.compile(r"^\s+(?:-\s+)?uid:\s*(\S+)\s*$", re.MULTILINE)
# A top-level key line of a YAML file; group 1 is the key
_YAML_TOP_KEY_RE = re.compile(r"^([A-Za-z_][\w-]*):")
# A list-item line; group 1 is the indent before the dash, group 2 the rest of the line
_YAML_ITEM_RE = re.compile(r"^(\s*)-\s+(.*)$")
# A `key: value` pair; group 1 is the key, group 2 the raw value
_YAML_PAIR_RE = re.compile(r"^([A-Za-z_][\w-]*):\s*(.*)$")
# A trailing YAML comment after whitespace
_YAML_COMMENT_RE = re.compile(r"\s+#.*$")
# Top-level keys of a Grafana alert file: the rules it installs and the rules it deletes
_ALERT_GROUPS_KEY = "groups"
_ALERT_DELETIONS_KEY = "deleteRules"
# Reason the alert-rule step gives when no data-source UID can be found
NO_DATASOURCE_REASON = (
  "no single Prometheus data source with a uid was found in {dir}; "
  "record its uid as grafana_datasource_uid in the answer file and re-run"
)

# Launchd label of the shipper's user agent, fixed by the service-unit template contract
_LAUNCHD_LABEL = "com.lazycortex.observe"
# Systemd user unit of the shipper, fixed by the service-unit template contract
_SYSTEMD_UNIT = "lazycortex-observe.service"
# Launchd plist path of the shipper's user agent
_DEFAULT_PLIST = Path.home() / "Library" / "LaunchAgents" / f"{_LAUNCHD_LABEL}.plist"
# Default wall-clock cap in seconds for the post-load metrics wait
_WAIT_DEFAULT_SEC = 30
# Poll interval in seconds between two metrics probes
_WAIT_POLL_SEC = 1
# Answer-file key the agent-kind default is read from
_ANSWER_KEY_AGENT_KIND = "agent_kind"


def detect_host() -> str:
  """
  Return the canonical host identifier for the current platform.

  Returns:
    The string `darwin` on macOS or `linux` on Linux-based systems.

  Raises:
    ValueError: If the current platform is neither macOS nor Linux.
  """
  # macOS answers to its single platform token
  # waiver: OS/platform token (sys.platform), external
  if sys.platform == "darwin":
    # waiver: OS/platform token (sys.platform), external
    return "darwin"

  # every Linux variant shares one platform-token prefix
  # waiver: OS/platform token (sys.platform), external
  if sys.platform.startswith("linux"):
    # waiver: OS/platform token (sys.platform), external
    return "linux"

  # any other platform has no service manager this installer knows how to drive
  raise ValueError(UNSUPPORTED_PLATFORM_ERROR.format(platform = sys.platform))


def _write_atomic(target: Path, data: str | bytes, *, mode: int | None = None) -> None:
  """
  Replace the target file's content in one atomic step through a sibling temp file.

  A symlink target is written through: the symlink stays in place and the content lands in the file it resolves to.

  Args:
    target: Final path the content lands at; its parent directory must already exist. A symlink
      is followed to the file it resolves to.
    data: Content to write — text is encoded as UTF-8, bytes are written verbatim.
    mode: Permission bits to set on the written file. Read from the existing file, or the umask
      default for a new file, when omitted.

  Raises:
    OSError: If the temp file cannot be written or moved into place.
  """

  # a symlink is written through to the file it names; the mode comes from the caller, the file
  # being replaced, or the umask default for a new file
  real = target.resolve()
  # waiver: stdlib encoding idiom
  payload = data.encode("utf-8") if isinstance(data, str) else data
  if mode is None:
    try:
      mode = stat.S_IMODE(real.stat().st_mode)
    except FileNotFoundError:
      umask = os.umask(0)
      os.umask(umask)
      mode = _NEW_FILE_MODE & ~umask

  # a uniquely named sibling, born 0600, is given its final mode before any byte lands, fully
  # written, and published by one rename; any failure removes it
  fd, tmp = tempfile.mkstemp(dir = real.parent, prefix = f".{real.name}.", suffix = _TMP_SUFFIX)
  try:
    os.fchmod(fd, mode)
    with open(fd, "wb") as handle:
      handle.write(payload)
      handle.flush()
      os.fsync(handle.fileno())
    os.replace(tmp, real)
  except BaseException:
    with contextlib.suppress(FileNotFoundError):
      os.unlink(tmp)
    raise


# waiver: `vars` is the public substitution-dict param name; shadowing builtin vars() is harmless,
# not restructured for a checker
# pylint: disable-next=redefined-builtin
def render(template_name: str, vars: dict[str, object]) -> str:
  """
  Render a shipped template into a string using the embedded mini-dialect.

  The dialect covers `{{ key }}` and `{{ key | default('foo') }}` substitutions, `{% if cond %}` /
  `{% elif cond %}` / `{% else %}` / `{% endif %}` conditionals, and `{% for item in seq %}` /
  `{% endfor %}` loops; any other block directive fails loudly rather than pretending Jinja2 compatibility.

  Guarantees:
    - An unsupported block directive always raises instead of being silently skipped, partially
      substituted, or rendered as literal text.

  Args:
    template_name: File name of the template under the shipped `templates/`
      directory.
    vars: Mapping of template variable names to substituted values.

  Returns:
    The fully rendered template text.

  Raises:
    SyntaxError: If the template uses an unsupported directive or has an
      unclosed `{% if %}` / `{% for %}` block.
    TypeError: If a `{% for %}` directive iterates over a non-iterable value.
    FileNotFoundError: If the named template does not exist.
  """

  # Contract:
  # An unsupported block directive always raises rather than being silently skipped,
  # partially substituted, or rendered as literal text.

  # Domain(observe.install-state):
  # # Installer configuration renders through a narrow template dialect
  # The files an install step hands to the host's service manager, and the config a shipping agent
  # reads on startup, are produced from templates, but the substitution language is deliberately
  # smaller than a general templating engine: a fixed set of variable substitution, branching, and
  # simple loops, nothing else. An unsupported block directive is a rendering error, not a silent
  # no-op or a partial substitution, so that kind of template mistake surfaces immediately during
  # install. The guard is narrower for value expressions: one written in an unsupported form, such
  # as another filter or an attribute access, raises nothing and is read as a plain variable name,
  # so it renders as an empty string, and in a branch condition it reads as false.

  # read the raw template text and hand it to the mini template engine for substitution
  return _Template((TEMPLATE_DIR / template_name).read_text(encoding = "utf-8"), vars).render()


# waiver: `vars` is the public substitution-dict param name; shadowing builtin vars() is harmless,
# not restructured for a checker
# pylint: disable-next=redefined-builtin
def render_to(template_name: str, vars: dict[str, object], target: Path) -> Path:
  """
  Render a template and write the result atomically to the given target path.

  Guarantees:
    - The write is atomic — an interrupted, killed, or crashed call always leaves either the
      previous complete file content or the new complete content at `target`, never a partial
      write.
    - A symlinked `target` is written through: the symlink stays in place and the new content lands
      in the file it resolves to.
    - An existing `target` keeps its permission mode across the rewrite; a newly created one gets the
      umask default.

  Args:
    template_name: File name of the template under the shipped `templates/`
      directory.
    vars: Mapping of template variable names to substituted values.
    target: Destination path that will receive the rendered text. Parent
      directories are created as needed.

  Returns:
    The same `target` path passed in, for chaining convenience.

  Raises:
    SyntaxError: If the template uses an unsupported directive or has an
      unclosed block.
    TypeError: If a `{% for %}` directive iterates over a non-iterable value.
    OSError: If the target file or its parent directory cannot be written.
  """

  # Contract:
  # The write is atomic; an interrupted, killed, or crashed call never leaves a partially
  # written file at `target` — it always keeps either the previous complete content or gains
  # the new complete content.

  # Contract:
  # A symlinked `target` is written through: the symlink stays in place and the new content
  # lands in the file it resolves to.

  # Contract:
  # An existing `target` keeps its permission mode across the rewrite; a newly created `target`
  # gets the umask default mode.

  # render before the parent directory exists so a template error creates nothing on disk
  # waiver: `body` is read once but must be produced ahead of the mkdir for that ordering
  body = render(template_name, vars)
  target.parent.mkdir(parents = True, exist_ok = True)

  # Domain(observe.install-state):
  # # Config files are replaced atomically, never edited in place
  # Every generated configuration file installed onto the host is written to a temporary sibling path
  # first and only moved into its final place in one atomic step. An install run that is interrupted
  # midway, killed, crashed, or out of disk, always leaves either the complete previous file or the
  # complete new one at the final path; a half-written file is never observable by whatever process
  # reads that config next.

  # write through a sibling temp file so an interrupted call leaves the previous file intact
  _write_atomic(target, body)
  return target


def write_token_file(token: str) -> Path:
  """
  Persist the bearer or basic-auth token to a 0600-mode file.

  The caller is responsible for asking the operator before invoking, since the
  written file contains sensitive credential material.

  Guarantees:
    - The token file's permission mode is owner-read-write-only (0600) before the first byte of the
      token lands in it, regardless of the process umask and of the file's or its parent
      directory's prior permission state.
    - An interrupted, killed, or crashed call leaves the previous complete token file in place,
      never a partial one.

  Args:
    token: Token string to persist. A trailing newline is appended on write.

  Returns:
    The path to the token file that was written.

  Raises:
    OSError: If the token file or its parent directory cannot be written or
      its permissions cannot be tightened.
  """

  # Contract:
  # The token file's permission mode is owner-read-write-only (0600) before the first byte of the
  # token lands in it, regardless of the process umask and of the file's or its parent directory's
  # prior permission state.

  # Contract:
  # An interrupted, killed, or crashed call leaves the previous complete token file in place,
  # never a partial one.

  # Domain(observe.install-state):
  # # Secret material is split from ordinary installer answers
  # Persistent state gathered during installation is split by sensitivity. Everyday configuration
  # answers picked during the install wizard, such as the collection URL, the auth kind, or the
  # shipping agent, are written to a plain, world-readable settings file. Anything that authenticates
  # the shipper to its collection endpoint is never mixed into that file; it is written to its own
  # file instead, and that file's permissions are tightened to owner-read-write-only so other local
  # users on the same host cannot read the credential off disk.

  # the token lands through an atomic write that applies 0600 before any byte is written
  TOKEN_FILE.parent.mkdir(parents = True, exist_ok = True)
  _write_atomic(TOKEN_FILE, token + "\n", mode = _TOKEN_FILE_MODE)
  return TOKEN_FILE


def _toml_key(key: str) -> str:
  """
  Return `key` as a TOML key: bare when TOML reads it back unchanged, quoted otherwise.

  Args:
    key: Answer key to encode.

  Returns:
    The key text to place before ` = ` on its answer-file line.
  """
  return key if _BARE_KEY_RE.fullmatch(key) else _toml_string(key)


def _toml_string(text: str) -> str:
  """
  Return `text` as a single-line TOML basic string.

  Args:
    text: String to encode.

  Returns:
    The double-quoted, escaped form; control characters, newlines included, are escaped so
    the result always stays on one line.
  """
  # waiver: JSON escapes every control character TOML forbids except DEL, which it leaves raw
  return json.dumps(text, ensure_ascii = False).replace("\x7f", "\\u007f")


def _toml_value(value: object) -> str:
  """
  Return `value` as a single-line TOML value.

  Args:
    value: A string, boolean, integer, float, list, or string-keyed dict, nested freely.

  Returns:
    The TOML literal that reads back as an equal value.

  Raises:
    ValueError: If `value` or anything nested in it has no TOML form, such as `None`.
  """

  # scalars map one-to-one; bool is checked before int because it is one
  if isinstance(value, bool):
    return _TOML_TRUE if value else _TOML_FALSE
  # Python's own int / float text (`inf` and `nan` included) is valid TOML as is
  if isinstance(value, (int, float)):
    return str(value)
  if isinstance(value, str):
    return _toml_string(value)

  # containers nest as an inline array or inline table
  if isinstance(value, list):
    return "[ " + ", ".join(_toml_value(item) for item in value) + " ]"
  if isinstance(value, dict):
    return "{ " + ", ".join(f"{_toml_key(str(k))} = {_toml_value(v)}" for k, v in value.items()) + " }"

  # TOML has no null and no other types; refuse rather than write a lossy stand-in
  raise ValueError(f"answer value {value!r} has no TOML representation")


def write_answer_file(answers: dict[str, object]) -> Path:
  """
  Persist non-secret operator answers to a trivial top-level TOML file.

  Only top-level `key = "value"` pairs are emitted, each value written as a single-line TOML
  literal — a string, boolean, integer, float, list, or string-keyed dict nested freely. Secret-looking
  keys — those whose name contains token, secret, password, passwd or key, ignoring case — are refused
  so that secret material never accidentally leaks into the file.

  Guarantees:
    - A secret-looking key, one whose name contains token, secret, password, passwd or key
      ignoring case, is refused before the answer file is written; the file is never left
      with partial content or with a secret-looking key present.
    - An interrupted, killed, or crashed call leaves the previous complete answer file in place,
      never a partial one.
    - Every answer value is serialised as a single-line TOML literal: string control characters,
      newlines included, are always escaped so a value can never inject another key onto the
      line; booleans, integers, floats, lists, and string-keyed dicts nest to any depth; and a
      key that is not a bare TOML key is written quoted.
    - A value with no TOML representation raises `ValueError` before the answer file is touched.

  Args:
    answers: Mapping of answer keys to values — a string, boolean, integer, float, list, or
      string-keyed dict nested freely (URL, agent kind, auth kind, etc.).

  Returns:
    The path to the answer file that was written.

  Raises:
    ValueError: If `answers` contains a secret-looking key — one whose name contains token, secret,
      password, passwd or key, ignoring case — or a value with no TOML representation, such as `None`.
    OSError: If the answer file or its parent directory cannot be written.
  """

  # Contract:
  # A secret-looking key, one whose name contains token, secret, password, passwd or key
  # ignoring case, is refused before the answer file is written; the file is never left
  # with partial content or with a secret-looking key present.

  # Contract:
  # An interrupted, killed, or crashed call leaves the previous complete answer file in place,
  # never a partial one.

  # Contract:
  # Every answer value is serialised as a single-line TOML literal: string control characters,
  # newlines included, are always escaped so a value can never inject another key onto the line;
  # booleans, integers, floats, lists, and string-keyed dicts nest to any depth; and a key that is
  # not a bare TOML key is written quoted.

  # Contract:
  # A value with no TOML representation — `None` is the standing example — raises `ValueError`
  # before the answer file is touched.

  # the rendered TOML lines are collected before anything touches the answer file
  ANSWER_FILE.parent.mkdir(parents = True, exist_ok = True)
  lines = []

  # Domain(observe.install-state):
  # # Secret-looking answer keys are refused, not filtered
  # The plain settings file only ever accepts answers that carry no credential material. Before any
  # answer is written, its key is checked, ignoring case, for a fragment that marks a credential:
  # token, secret, password, passwd or key. Any key containing one of them is refused, so a
  # differently named token or password field is recognised too. A match aborts the whole write
  # rather than silently dropping just that one key.

  # render each answer as a TOML literal line, refusing anything that looks like a secret first
  for key, value in sorted(answers.items()):
    # guard: never persist secret keys via the non-secret answer file
    if any(fragment in key.lower() for fragment in _SECRET_KEY_FRAGMENTS):
      raise ValueError(SECRET_KEY_REFUSAL.format(key = key))

    # a value with no TOML form refuses the whole write here, before the file is touched
    lines.append(f"{_toml_key(key)} = {_toml_value(value)}")

  # every key passed the secret check; a body already on disk is left alone so a re-run across
  # many repos never churns the host-wide file, otherwise it is published in one atomic step
  body = "\n".join(lines) + "\n"
  if not (ANSWER_FILE.is_file() and ANSWER_FILE.read_text(encoding = "utf-8") == body):
    _write_atomic(ANSWER_FILE, body)
  return ANSWER_FILE


def read_answer_file() -> dict[str, object]:
  """
  Read the previously saved non-secret answer file back into a mapping.

  Each line is parsed as TOML, so every key and value the writer produces reads back equal; a
  hand-written line whose value is bare and not valid TOML falls back to its raw text. Blank lines
  and `#`-prefixed comments are skipped, and malformed lines are silently ignored.

  Guarantees:
    - Every key and value written by the answer-file writer reads back equal to what was written.
    - Malformed or unparseable lines never raise; the call always returns a best-effort
      mapping, empty when no answer file is present.

  Returns:
    A mapping of answer keys to decoded values, or an empty mapping when no
    answer file is present yet.

  Raises:
    OSError: If an answer file exists but cannot be read.
  """

  # Contract:
  # Every key and value written by the answer-file writer reads back equal to what was written.

  # Contract:
  # Malformed or unparseable lines in the answer file are tolerated, never raised; the call
  # always returns a best-effort mapping (empty when no file is present) instead of aborting.

  # guard: no previous answers persisted yet
  if not ANSWER_FILE.exists():
    return {}

  # decode the file line by line into the answer mapping; each pair is one line of TOML
  out: dict[str, object] = {}
  # waiver: stdlib encoding idiom
  for raw in ANSWER_FILE.read_text(encoding = "utf-8").splitlines():
    line = raw.strip()

    # guard: skip blank lines, comments, and anything that does not open with a key and `=`
    if not (match := _ANSWER_LINE_RE.match(line)):
      continue

    # a valid TOML pair decodes as such; a hand-written bare value falls back to its raw text
    try:
      out.update(tomllib.loads(line))
    except tomllib.TOMLDecodeError:
      # guard: only a bare key has a raw-text fallback; an undecodable quoted key is skipped
      if line.startswith('"'):
        continue
      value = match.group(1).strip()

      # an old-writer string escaped only `\` and `"`, so a raw control character left it invalid TOML
      if (legacy := _LEGACY_QUOTED_RE.fullmatch(value)) is not None:
        value = re.sub(r'\\(["\\])', r"\1", legacy.group(1))
      out[line.partition("=")[0].strip()] = value

  # the best-effort mapping, empty when every line was skipped
  return out


def find_agent_binary(agent_kind: str) -> Path | None:
  """
  Locate the binary for a shipping agent kind on the current `PATH`.

  Guarantees:
    - Candidate binary names for a kind are tried in a fixed priority order; the first name
      found on `PATH` wins over any later candidate, regardless of `PATH` ordering.

  Args:
    agent_kind: Logical agent identifier — supported values today are `alloy`
      and `otelcol`.

  Returns:
    The resolved binary path, or `None` if no matching executable is on
    `PATH` for the given kind (including unknown kinds).
  """

  # Contract:
  # Candidate binary names for a kind are tried in a fixed priority order; the first name
  # found on `PATH` wins over any later candidate, regardless of `PATH` ordering.

  # candidate binary names per kind, in priority order; an unknown kind has none
  for name in _AGENT_BINARY_CANDIDATES.get(agent_kind, []):
    # the first candidate name that resolves on PATH is the answer
    if path := shutil.which(name):
      return Path(path)

  # no candidate name resolved
  return None


def load_service_macos(plist_path: Path) -> tuple[bool, str]:
  """
  Bootstrap the launchd agent for the current GUI user.

  Guarantees:
    - When the service-manager tool runs, `ok` is a literal mirror of its exit status; the call
      performs no interpretation of what a non-zero exit means.
    - When the tool is absent from this host, nothing is spawned and the call returns `ok` as
      `False` with `stderr` naming the missing tool; it never raises for that case.

  Args:
    plist_path: Path to the launchd plist that defines the user agent.

  Returns:
    A pair `(ok, stderr)` where `ok` indicates a zero exit status from
    `launchctl bootstrap` and `stderr` carries the captured error output for
    diagnostic surfacing.
  """

  # Contract:
  # When the service-manager tool runs, `ok` is a literal mirror of its exit status; the call
  # performs no interpretation of what a non-zero exit means, leaving that judgment entirely to
  # the caller. When the tool is absent from this host, nothing is spawned and the call returns
  # `ok` as False with `stderr` naming the missing tool; it never raises for that case.

  # guard: no launchctl on this host — nothing can bootstrap the agent
  try:
    proc = subprocess.run(
      [ "launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist_path) ],
      capture_output = True, text = True, check = False, encoding = "utf-8",
    )
  except OSError:
    # waiver: one-off human-facing message
    return (False, "launchctl not found")

  # the exit status is mirrored literally; the caller judges what non-zero means
  return (proc.returncode == 0, proc.stderr)


def unload_service_macos(plist_path: Path) -> tuple[bool, str]:
  """
  Boot the launchd agent out of the current GUI user's domain.

  Note that `launchctl bootout` exits non-zero when the agent is not currently
  loaded; the caller decides whether that constitutes failure.

  Guarantees:
    - When the service-manager tool runs, `ok` is a literal mirror of its exit status; the call
      performs no interpretation of what a non-zero exit means.
    - When the tool is absent from this host, nothing is spawned and the call returns `ok` as
      `False` with `stderr` naming the missing tool; it never raises for that case.

  Args:
    plist_path: Path to the launchd plist that defines the user agent.

  Returns:
    A pair `(ok, stderr)` where `ok` indicates a zero exit status from
    `launchctl bootout` and `stderr` carries the captured error output for
    diagnostic surfacing.
  """

  # Contract:
  # When the service-manager tool runs, `ok` is a literal mirror of its exit status; the call
  # performs no interpretation of what a non-zero exit means, leaving that judgment entirely to
  # the caller. When the tool is absent from this host, nothing is spawned and the call returns
  # `ok` as False with `stderr` naming the missing tool; it never raises for that case.

  # Domain(observe.install-state):
  # # Stopping an already-stopped service is not evidence of failure
  # Both host service managers this shipper works with exit non-zero when asked to disable or unload
  # a service that isn't currently loaded, the very same result a genuine failure would produce. An
  # uninstall or reinstall flow that clears a service which may or may not be present must not treat
  # that non-zero result as an error by itself; it only means there was nothing to stop, and that is
  # expected on a machine where the shipper was never actually running.

  # guard: no launchctl on this host — nothing can hold the agent
  try:
    proc = subprocess.run(
      [ "launchctl", "bootout", f"gui/{os.getuid()}", str(plist_path) ],
      capture_output = True, text = True, check = False, encoding = "utf-8",
    )
  except OSError:
    # waiver: one-off human-facing message
    return (False, "launchctl not found")

  # bootout exits non-zero if not loaded — caller decides whether to care.
  return (proc.returncode == 0, proc.stderr)


def load_service_linux(*, unit_name: str = _SYSTEMD_UNIT) -> tuple[bool, str]:
  """
  Enable and start the systemd user unit for the lazycortex-observe agent.

  Guarantees:
    - When the service-manager tool runs, `ok` is a literal mirror of its exit status; the call
      performs no interpretation of what a non-zero exit means.
    - When the tool is absent from this host, nothing is spawned and the call returns `ok` as
      `False` with `stderr` naming the missing tool; it never raises for that case.

  Args:
    unit_name: Name of the systemd user unit. Defaults to the canonical
      `lazycortex-observe.service`.

  Returns:
    A pair `(ok, stderr)` where `ok` indicates a zero exit status from
    `systemctl --user enable --now` and `stderr` carries the captured error
    output for diagnostic surfacing.
  """

  # Contract:
  # When the service-manager tool runs, `ok` is a literal mirror of its exit status; the call
  # performs no interpretation of what a non-zero exit means, leaving that judgment entirely to
  # the caller. When the tool is absent from this host, nothing is spawned and the call returns
  # `ok` as False with `stderr` naming the missing tool; it never raises for that case.

  # guard: no systemctl on this host — nothing can enable the unit
  try:
    proc = subprocess.run(
      [ "systemctl", "--user", "enable", "--now", unit_name ],
      capture_output = True, text = True, check = False, encoding = "utf-8",
    )
  except OSError:
    # waiver: one-off human-facing message
    return (False, "systemctl not found")

  # the exit status is mirrored literally; the caller judges what non-zero means
  return (proc.returncode == 0, proc.stderr)


def unload_service_linux(*, unit_name: str = _SYSTEMD_UNIT) -> tuple[bool, str]:
  """
  Disable and stop the systemd user unit for the lazycortex-observe agent.

  Guarantees:
    - When the service-manager tool runs, `ok` is a literal mirror of its exit status; the call
      performs no interpretation of what a non-zero exit means.
    - When the tool is absent from this host, nothing is spawned and the call returns `ok` as
      `False` with `stderr` naming the missing tool; it never raises for that case.

  Args:
    unit_name: Name of the systemd user unit. Defaults to the canonical
      `lazycortex-observe.service`.

  Returns:
    A pair `(ok, stderr)` where `ok` indicates a zero exit status from
    `systemctl --user disable --now` and `stderr` carries the captured error
    output for diagnostic surfacing.
  """

  # Contract:
  # When the service-manager tool runs, `ok` is a literal mirror of its exit status; the call
  # performs no interpretation of what a non-zero exit means, leaving that judgment entirely to
  # the caller. When the tool is absent from this host, nothing is spawned and the call returns
  # `ok` as False with `stderr` naming the missing tool; it never raises for that case.

  # guard: no systemctl on this host — nothing can hold the unit
  try:
    proc = subprocess.run(
      [ "systemctl", "--user", "disable", "--now", unit_name ],
      capture_output = True, text = True, check = False, encoding = "utf-8",
    )
  except OSError:
    # waiver: one-off human-facing message
    return (False, "systemctl not found")

  # the exit status is mirrored literally; the caller judges what non-zero means
  return (proc.returncode == 0, proc.stderr)


def check_local_metrics(scrape_target: str, *, timeout: float = 5.0) -> bool:
  """
  Best-effort probe of the lazycortex-core `/metrics` endpoint on the given target.

  Guarantees:
    - Network failures against the target — connection errors, timeouts, and unreachable
      hosts — never raise; the call always returns `False` for them instead.

  Args:
    scrape_target: Host-and-port string to probe, used directly in the
      constructed URL (e.g. `127.0.0.1:9464`).
    timeout: Maximum number of seconds to wait for the HTTP response.

  Returns:
    `True` when the endpoint responds and the body contains the
    `lazycortex_runtime` marker, otherwise `False` (including connection
    errors, timeouts, and unreachable hosts).
  """

  # Contract:
  # Network failures against the target — connection errors, timeouts, and unreachable hosts —
  # never raise; the call always returns False for them instead of propagating the exception.

  # probe the endpoint and look for the runtime's own metric family in the first chunk of the body
  try:
    with urllib.request.urlopen(f"http://{scrape_target}/metrics", timeout = timeout) as response:
      # waiver: stdlib encoding/mode/escape idiom
      body = response.read(_METRICS_PROBE_READ_BYTES).decode("utf-8", "ignore")
      return _RUNTIME_METRIC_FAMILY in body
  except (urllib.error.URLError, TimeoutError, ConnectionError):
    return False


# ----------------------------------------------------------------------------------------
# multi-daemon support: the core-CLI boundary and the coverage pre-flight
def resolve_core_cli(start: Path) -> Path:
  """
  Locate the `lazycortex-core` CLI binary this installer drives across the plugin boundary.

  Every registry read and scrape-file write goes through the path returned here; the caller never
  needs to know which discovery location produced it.

  Guarantees:
    - Discovery runs in a fixed order and the first hit wins: the plugin directories exported in
      `$LAZYCORTEX_PLUGIN_DIRS`, the source tree beside this plugin, then the install registry record for this
      repository or the user, never another project's. The current checkout's own plugin tree is never a stage of
      its own; it is read only as the sibling tree when this plugin itself runs from it.
    - A miss raises `RuntimeError` naming every stage searched, and a found root without the CLI binary raises too;
      no fallback path is ever returned.

  Args:
    start: Any directory inside the repository the installer runs for, or a plain directory outside git.

  Returns:
    Absolute path to the CLI binary.

  Raises:
    RuntimeError: If no discovery stage finds `lazycortex-core`, the message naming every stage searched, or the
      found plugin root carries no CLI binary.
  """

  # Domain(plugin.boundaries):
  # # A shipper reaches its sibling plugin only through its published command line
  # This installer never imports another plugin's code directly; wherever it needs functionality that
  # another plugin owns, such as reading the host's daemon registry, it locates and runs that plugin's
  # own published command-line program instead and reads back its answer. The program is looked for the way
  # every plugin looks for a neighbour. The general command search path is never consulted: the program is a
  # plain script file, not an installed executable. Nothing found anywhere means the run cannot reach its sibling
  # at all, and that failure is reported rather than papered over with a guess.

  # Contract:
  # Discovery runs in a fixed order and the first hit wins: the plugin directories exported in
  # `$LAZYCORTEX_PLUGIN_DIRS`, the source tree beside this plugin, then the install registry record for this
  # repository or the user, never another project's; the current checkout's own plugin tree is never a stage of
  # its own (it is read only as the sibling tree when this plugin itself runs from it). A miss MUST raise
  # `RuntimeError` naming every stage searched, and a found root without the CLI binary MUST raise too; no fallback
  # path is ever returned.

  # the shared lookup names every stage it searched when none finds core
  try:
    root, _stage = _plugin_locator.plugin_root(_CORE_CLI_NAME, start, sibling_base = _SIBLING_BASE)
  except _plugin_locator.PluginNotFoundError as error:
    raise RuntimeError(f"{CORE_CLI_NOT_FOUND}: {error}") from error

  # the binary sits in the found root's bin directory
  # waiver: plugin-tree layout directory name, not an internal key
  cli = root / "bin" / _CORE_CLI_NAME

  # guard: a found plugin root without its CLI binary cannot be driven
  if not cli.is_file():
    raise RuntimeError(f"{CORE_CLI_NOT_FOUND}: {root} carries no bin/{_CORE_CLI_NAME}")
  return cli


def read_local_scrape_targets() -> list[dict[str, object]]:
  """
  Read the host's metrics-enabled daemons from the core registry as scrape-target rows.

  Guarantees:
    - Only rows whose `metrics_enabled` field is true are returned; every other daemon row the
      core CLI reports is filtered out.

  Notes:
    - Runs the sibling core CLI's `daemon-list` as a subprocess; the daemon registry and its
      settings semantics stay owned by lazycortex-core.
    - The core CLI is looked up for the checkout the run works in (`$LAZY_REPO_ROOT`, else the current working
      directory, taken to its checkout root), so the result depends on where the caller runs.

  Returns:
    The `daemons` rows from the core CLI with `metrics_enabled` true; each carries
    `repo_id`, `repo_root`, `repo_label`, `bind`, and `port`.

  Raises:
    RuntimeError: If the CLI cannot be found, exits non-zero, or prints unparseable JSON.
    subprocess.TimeoutExpired: If the CLI does not exit within the wall-clock cap.
  """

  # Contract:
  # Only rows whose `metrics_enabled` field is true are returned; every other daemon row the
  # core CLI reports is filtered out before the result reaches the caller.

  # ask the core registry for every daemon it knows about
  # waiver: external core-CLI subcommand and flag, not internal keys
  proc = subprocess.run(
    [ sys.executable, str(resolve_core_cli(_plugin_locator.query_repo_root())), _DAEMON_LIST_VERB, "--json" ],
    capture_output = True, text = True, check = False, timeout = _CORE_CLI_TIMEOUT_SEC, encoding = "utf-8",
  )

  # guard: a failing registry call must abort loudly, not render an empty shipper config
  if proc.returncode != 0:
    raise RuntimeError(
      CORE_CLI_FAILED_ERROR.format(verb = _DAEMON_LIST_VERB, stderr = proc.stderr.strip()[:_STDERR_EXCERPT_LEN])
    )

  # guard: unparseable registry output aborts just as loudly
  try:
    # waiver: external JSON contract field name of the core daemon-list CLI
    rows = json.loads(proc.stdout).get("daemons", [])
  except json.JSONDecodeError as error:
    raise RuntimeError(CORE_CLI_UNPARSEABLE_ERROR.format(verb = _DAEMON_LIST_VERB, error = error)) from error

  # Domain(observe.coverage-detection):
  # # Scrape targets are drawn only from daemons that opted into metrics
  # A project's daemon can run perfectly well without ever turning on its metrics endpoint, so the
  # registry this installer reads may list daemons that publish nothing to scrape. The set of scrape
  # targets handed to a same-host collector only ever includes a daemon that has declared its metrics
  # endpoint enabled; every other daemon in the registry is left out, so a collector is never pointed
  # at a port that never intended to serve metrics.

  # keep only the daemons that declared their metrics endpoint enabled
  # waiver: external JSON contract field name of the core daemon-list CLI
  return [ row for row in rows if row.get("metrics_enabled") ]


def format_scrape_address(row: dict[str, object]) -> str:
  """
  Format the `host:port` address a same-host collector scrapes one daemon row at.

  Guarantees:
    - A wildcard bind address (`0.0.0.0` or `::`) always yields the loopback address; any other
      bind address is used unchanged.

  Args:
    row: One `read_local_scrape_targets()` row carrying `bind` and `port`.

  Returns:
    The `host:port` string for the row.
  """

  # Contract:
  # A wildcard bind address (`0.0.0.0` or `::`) always yields the loopback address; any other
  # bind address is used unchanged.

  # Domain(observe.coverage-detection):
  # # A wildcard bind address is scraped over loopback
  # A metrics endpoint that a daemon binds to a wildcard address is reachable on every network
  # interface of the host, including the loopback interface, so a scrape target built for a
  # same-host collector always substitutes the loopback address for a wildcard bind rather than
  # reusing the wildcard literal, which a collector cannot connect to directly. A daemon bound to a
  # specific, non-wildcard address keeps that address unchanged, since it is already the one address
  # a same-host collector can reach.

  # a wildcard bind is scraped over loopback; anything else is scraped at its bind address
  # waiver: inline network literals, not domain constants
  bind = row.get("bind", "127.0.0.1")
  # waiver: inline network literals and the external daemon-list field name, not internal keys
  return f"{'127.0.0.1' if bind in ('0.0.0.0', '::') else bind}:{row['port']}"


def render_scrape_targets_block(targets: list[dict[str, object]], agent_kind: str) -> str:
  """
  Pre-render the multi-target lines injected into a shipper template's scrape section.

  The daemon's exposition already labels every series with `repo`, so the block carries
  addresses only — one line per daemon, indented for its template's surrounding context.

  Args:
    targets: Rows from `read_local_scrape_targets()`.
    agent_kind: `alloy` or `otelcol` — selects the target-line syntax and indentation.

  Returns:
    The newline-joined target lines (no trailing newline).
  """
  lines = []

  # render one scrape-target line per covered daemon
  for row in targets:
    endpoint = format_scrape_address(row)
    # waiver: agent-kind token of the observe.toml contract
    if agent_kind == "alloy":
      lines.append(f'    {{ __address__ = "{endpoint}" }},')
    else:
      lines.append(f'                - "{endpoint}"')
  return "\n".join(lines)


def detect_existing_coverage() -> dict[str, object]:
  """
  Read-only pre-flight: is something on this host already collecting the daemons' metrics?

  The verdict lists every signal it rests on, so the operator can weigh a conservative
  `already-covered` call against what was actually found.

  Guarantees:
    - `covered` is true if and only if at least one strong signal is present, or at least two
      independent weak process signals are present; a single weak signal alone never marks the
      host as covered.

  Notes:
    - Reads the host's service manager, process table, and established TCP connections, and
      consults the core CLI for the host's metrics-enabled daemons; nothing on the host is modified.
    - The daemon list is best-effort: when the core registry cannot be read, no port probes run.

  Returns:
    `{"covered": bool, "verdict": "already-covered"|"clear", "signals": [<str>, ...]}` —
    every detected signal is listed so the operator sees exactly what was found.

  Raises:
    ValueError: If the current platform is neither macOS nor Linux.
    subprocess.TimeoutExpired: If the core CLI does not exit within the wall-clock cap.
  """

  # Contract:
  # `covered` is true if and only if at least one strong signal is present, or at least two
  # independent weak process signals are present; a single weak signal alone never marks the
  # host as covered.

  # every detected signal by name, plus the count of strong ones the verdict hinges on
  signals: list[str] = []
  strong = 0

  # signal class 1: our own service unit already installed — probed through the host's service manager
  # waiver: host token of the detect_host() contract plus external launchctl / systemctl invocations
  unit_probe_argv = (
    [ "launchctl", "print", f"gui/{os.getuid()}/{_LAUNCHD_LABEL}" ] if detect_host() == "darwin"
    else [ "systemctl", "--user", "is-active", _SYSTEMD_UNIT ]
  )

  # a host without its service manager has no supervisor that could hold the unit
  try:
    unit_present = subprocess.run(
      unit_probe_argv, capture_output = True, text = True, check = False, encoding = "utf-8",
    ).returncode == 0
  except OSError:
    unit_present = False

  # an installed unit is a strong signal
  if unit_present:
    # waiver: human-facing signal token
    signals.append("observe-service-unit-installed")
    strong += 1

  # signal class 2: scraper-shaped processes running on this host
  process_hits = 0
  for name in _SCRAPER_PROCESS_NAMES:
    # guard: no pgrep on this host — no process evidence to weigh
    # waiver: external pgrep invocation, not internal keys
    try:
      probe = subprocess.run(
        [ "pgrep", "-f", name ], capture_output = True, text = True, check = False, encoding = "utf-8",
      )
    except OSError:
      continue

    # a matching process is a weak signal; two independent ones together count as coverage
    if probe.returncode == 0:
      # waiver: human-facing signal token
      signals.append(f"scraper-process-running:{name}")
      process_hits += 1

  # signal class 3: something holds live connections to a daemon's metrics port
  try:
    targets = read_local_scrape_targets()
  except RuntimeError:
    # the pre-flight stays read-only and best-effort — no registry, no port probes
    targets = []
  for row in targets:
    # waiver: external JSON contract field name of the core daemon-list CLI
    port = row["port"]

    # guard: no lsof on this host — the established-connection signal is dropped
    # waiver: external lsof invocation, not internal keys
    try:
      probe = subprocess.run(
        [ "lsof", "-nP", f"-iTCP:{port}", "-sTCP:ESTABLISHED" ],
        capture_output = True, text = True, check = False, encoding = "utf-8",
      )
    except OSError:
      continue

    # a live connection into the metrics port is a strong signal
    if probe.returncode == 0 and probe.stdout.strip():
      # waiver: human-facing signal token
      signals.append(f"active-scrape-connection:{port}")
      strong += 1

  # Domain(observe.coverage-detection):
  # # Coverage verdict weighs signal strength, not signal count alone
  # Before installing a metrics shipper on a host, a pre-flight check decides whether something is
  # already collecting this host's metrics. Evidence splits into strong signals, such as this project's
  # collector service being known to the host's service manager (loaded on macOS, active on Linux, so
  # on macOS a loaded service counts even if it is not currently running) or a live network
  # connection into a metrics port, and weak signals, such as a process that merely looks like a
  # known scraper by name and could just as easily be serving something unrelated. The host counts as already
  # covered when even one strong signal is present, or when at least two independent weak signals show up together;
  # a single weak signal alone is never enough to call the host covered, since it could be a false positive.

  # verdict: any strong signal, or two independent process signals, means covered
  covered = strong > 0 or process_hits >= 2
  # waiver: verdict tokens of the Step 0 contract
  return { "covered": covered, "verdict": "already-covered" if covered else "clear", "signals": signals }


def write_scrape_file_via_core(*, out: Path | None = None) -> dict[str, object]:
  """
  Regenerate the host's Prometheus file_sd scrape-targets file through the core CLI.

  Notes:
    - The core CLI is looked up for the checkout the run works in (`$LAZY_REPO_ROOT`, else the current working
      directory, taken to its checkout root), so the result depends on where the caller runs.

  Args:
    out: Optional output-path override forwarded to the CLI.

  Returns:
    The CLI's parsed JSON result (`path`, `count`, `targets`).

  Raises:
    RuntimeError: If the CLI cannot be found, exits non-zero, or prints unparseable JSON.
    subprocess.TimeoutExpired: If the CLI does not exit within the wall-clock cap.
  """
  # hand the write to the core CLI, forwarding the output override when one was given
  # waiver: external core-CLI subcommand and flag, not internal keys
  argv = [
    sys.executable, str(resolve_core_cli(_plugin_locator.query_repo_root())), _SCRAPE_FILE_VERB,
    *([ "--out", str(out) ] if out else []),
  ]
  proc = subprocess.run(
    argv, capture_output = True, text = True, check = False, timeout = _CORE_CLI_TIMEOUT_SEC, encoding = "utf-8",
  )

  # guard: a failing scrape-file write must surface, not pass silently
  if proc.returncode != 0:
    raise RuntimeError(
      CORE_CLI_FAILED_ERROR.format(verb = _SCRAPE_FILE_VERB, stderr = proc.stderr.strip()[:_STDERR_EXCERPT_LEN])
    )

  # guard: an unparseable CLI result surfaces just as loudly
  try:
    return json.loads(proc.stdout)
  except json.JSONDecodeError as error:
    raise RuntimeError(CORE_CLI_UNPARSEABLE_ERROR.format(verb = _SCRAPE_FILE_VERB, error = error)) from error


# ----------------------------------------------------------------------------------------
# Grafana dashboard provisioning
def _read_grafana_process_config() -> tuple[Path | None, Path | None]:
  """
  Read the config and homepath flags off a currently running Grafana server process.

  Notes:
    - Runs `ps` as a subprocess to inspect the host's process table.
    - When `ps` cannot be spawned or does not finish in time, the resulting `OSError` or
      `subprocess.SubprocessError` is caught
      and the pair `(None, None)` is returned.

  Returns:
    A pair `(config, homepath)` taken from a running Grafana server process's command line;
    either or both are `None` when no such process is found or it carries neither flag.
  """
  # guard: no usable `ps` on this host — the caller stays on the packaged config candidates
  try:
    # waiver: external ps flags, not internal keys
    proc = subprocess.run(
      [ "ps", "-Ao", "args=" ], capture_output = True, text = True, check = False, timeout = _PS_TIMEOUT_SEC,
      encoding = "utf-8",
    )
  except (OSError, subprocess.SubprocessError):
    return None, None

  # scan the table for a grafana server line and lift its path flags
  for line in proc.stdout.splitlines():
    # guard: reject every process line that is not a grafana server
    if not any(marker in line for marker in _GRAFANA_SERVER_MARKERS):
      continue

    # lift the two path flags off the matched command line
    config: Path | None = None
    homepath: Path | None = None
    # limit: args split on whitespace miss a path with a space, switch to a delimited `ps -Ao pid=,args=` read
    for arg in line.split():
      if arg.startswith(_GRAFANA_CONFIG_FLAG):
        config = Path(arg[len(_GRAFANA_CONFIG_FLAG):])
      elif arg.startswith(_GRAFANA_HOMEPATH_FLAG):
        homepath = Path(arg[len(_GRAFANA_HOMEPATH_FLAG):])

    # guard: reject a grafana line that carries neither path flag
    if not (config or homepath):
      continue

    # the first grafana line carrying a path flag answers for the host
    return config, homepath

  # no grafana server is running on this host
  return None, None


def _resolve_provisioning_dir(config: Path, homepath: Path | None) -> Path | None:
  """
  Resolve the provisioning directory a Grafana config file points at.

  Args:
    config: Path to the `grafana.ini` file to read.
    homepath: Grafana's homepath, which a relative provisioning path resolves against as Grafana itself does, or
      `None` when unknown.

  Returns:
    The resolved provisioning directory, or `None` when the config is malformed or the
    provisioning path is relative and no `homepath` is available to resolve it against. A config
    that cannot be opened declares no path, so Grafana's default relative path is resolved
    instead.
  """
  # parse the ini permissively — a consumer's grafana.ini carries duplicate sample keys
  parser = configparser.RawConfigParser(strict = False)

  # guard: a malformed ini leaves nothing to resolve (an unopenable one is skipped by the parser)
  try:
    parser.read(config)
  except (OSError, configparser.Error):
    return None

  # read the declared provisioning path, falling back to Grafana's own default
  path = Path(os.path.expanduser(
    parser.get(_GRAFANA_PATHS_SECTION, _GRAFANA_PROVISIONING_KEY, fallback = "").strip()
    or _GRAFANA_DEFAULT_PROVISIONING
  ))

  # Grafana resolves a relative provisioning path against its homepath
  if not path.is_absolute():
    # guard: a relative path with no known homepath cannot be resolved
    if homepath is None:
      return None

    # anchor the relative path at the homepath
    path = homepath / path

  # the provisioning root every dashboard target hangs off
  return path


def detect_grafana_dashboards_dir() -> Path | None:
  """
  Locate the host's Grafana dashboard-provisioning directory.

  Resolves to the directory Grafana already watches for provisioning, so callers can deploy
  dashboards without hardcoding a host-specific path.

  Guarantees:
    - A recorded operator override is authoritative and terminal: its directory, or `None` when
      it does not exist, is returned without running any further probe.
    - Absent a recorded override, the fixed detection order decides the result: a running
      Grafana server's own config, then the packaged `grafana.ini` locations, and the first
      candidate that resolves to an existing dashboards directory wins.
    - A relative provisioning path declared in a Grafana config always resolves against Grafana's
      homepath, never against the working directory of the calling process, matching Grafana's own
      resolution rule.

  Notes:
    - Reads the host's running process list to look for a live Grafana server; if that read
      fails, detection falls back to the packaged config candidates instead of raising.

  Returns:
    The resolved dashboards directory, or `None` when a recorded override does not resolve to
    an existing directory (skipping every further probe), or when no override is recorded and
    no probed Grafana config resolves to an existing dashboards directory.

  Raises:
    OSError: If the answer file exists but cannot be read.
  """

  # Domain(observe.install-state):
  # # Dashboard provisioning directory is found by a fixed discovery order
  # A host's dashboard-rendering tool keeps a directory it automatically loads dashboards from, and this
  # installer discovers that directory rather than assuming a fixed location for it. An operator's own
  # recorded answer for this host is authoritative and stops the search immediately. Absent that, a
  # currently running instance of the tool is asked for its own configuration, since a live instance
  # reflects what the operator actually deployed rather than a guessed default. That configuration is
  # only the first candidate: it is tried before, not instead of, the handful of locations the tool's own
  # packaging conventionally installs its configuration to, so when the running instance's configuration
  # yields no existing dashboards directory the packaged locations are tried too. A relative provisioning
  # path declared in that configuration is never resolved against the working directory of whatever
  # process reads it — it resolves against the tool's own home directory, matching the tool's own
  # resolution rule. That home directory is known only from the running instance, so without one a
  # candidate with a relative path, the tool's default included, is skipped and yields nothing.

  # Contract:
  # A recorded operator override is authoritative and terminal: its resolved directory,
  # or `None` when it is not an existing directory, is returned without running any probe.

  # a recorded operator override is authoritative and terminal; no probe runs after it
  if recorded := read_answer_file().get(_ANSWER_KEY_DASHBOARD_DIR):
    override = Path(os.path.expanduser(str(recorded)))
    return override if override.is_dir() else None

  # Contract:
  # Absent a recorded override, the probes run in a fixed order — the running Grafana
  # server's own config, then the packaged `grafana.ini` locations — and the first
  # candidate that resolves to an existing dashboards directory wins.

  # Contract:
  # A relative provisioning path declared in a Grafana config always resolves against Grafana's
  # homepath, never against the working directory of the calling process, matching Grafana's own
  # resolution rule.

  # the first probed config whose dashboards directory exists on this host
  return _probe_provisioning_subdir(_GRAFANA_DASHBOARDS_SUBDIR)


def _probe_provisioning_subdir(subdir: str) -> Path | None:
  """
  Find a directory of the host Grafana's provisioning tree.

  The running server's config outranks the packaged `grafana.ini` locations.

  Args:
    subdir: Name of the directory under the provisioning root, such as `dashboards` or `alerting`.

  Returns:
    The first existing `<provisioning>/<subdir>` among the running server's config and the packaged
    `grafana.ini` locations, in that order, or `None` when no candidate carries one.
  """
  # build the config candidates, the running instance's own outranking the packaged locations
  running_config, homepath = _read_grafana_process_config()
  candidates = ([ running_config ] if running_config else []) + [
    candidate for candidate in _GRAFANA_CONFIG_CANDIDATES if candidate != running_config
  ]

  # take the first candidate that resolves to the directory on this host
  for candidate in candidates:
    # guard: reject candidates absent from this host
    if not candidate.is_file():
      continue

    # guard: reject a config that is unreadable or leaves a relative path unresolvable
    if (provisioning := _resolve_provisioning_dir(candidate, homepath)) is None:
      continue

    # the first candidate whose directory exists on this host is the answer
    if (found := provisioning / subdir).is_dir():
      return found

  # no candidate carried the directory
  return None


def _lf_bytes(data: bytes) -> bytes:
  """
  Return file bytes with every CRLF line ending turned into LF.

  Args:
    data: The file's bytes as read from disk.

  Returns:
    `data` with each `\\r\\n` replaced by `\\n`.
  """
  return data.replace(b"\r\n", b"\n")


def deploy_dashboards() -> dict[str, object]:
  """
  Copy the plugin's shipped Grafana dashboards into the host's provisioning directory.

  Reaches only the dashboard JSON files themselves; Grafana's own configuration is never
  written by this call.

  Guarantees:
    - Each written dashboard file is always either the previous complete content or the new
      complete content, never a partial write.
    - A dashboard payload already identical to the file on disk, line endings aside, is left untouched and
      counted as unchanged rather than rewritten.

  Notes:
    - Writes dashboard files into a host directory outside the repository.
    - The destination is detected from the host: its process table and Grafana's own
      configuration files are read.

  Returns:
    A mapping with `outcome` (`installed`, `unchanged`, or `skipped-no-grafana`), `dir` (the
    resolved destination or `None`), and the `written` / `unchanged` dashboard file name lists.

  Raises:
    OSError: If the target directory tree cannot be written to.
    PermissionError: If the process lacks permission to write into the target directory, such
      as a root-owned provisioning tree.
  """
  # guard: reject the copy when this host names no Grafana provisioning tree
  if (target := detect_grafana_dashboards_dir()) is None:
    # waiver: outcome tokens of the dashboard-provisioning step contract
    return { "outcome": "skipped-no-grafana", "dir": None, "written": [], "unchanged": [] }

  # per-file verdicts the install step reports back
  written: list[str] = []
  unchanged: list[str] = []

  # copy every shipped dashboard, skipping the ones already on disk with the same text
  for name in sorted(os.listdir(DASHBOARD_DIR)):
    # guard: reject directory entries that are not JSON payloads
    if not name.endswith(_JSON_SUFFIX):
      continue

    # load the shipped payload and name its destination
    payload = (DASHBOARD_DIR / name).read_bytes()
    installed = target / name

    # Contract:
    # A dashboard payload already identical to the file on disk, line endings aside (a CRLF copy
    # of the payload counts as identical), is left untouched and counted as unchanged rather
    # than rewritten.

    # a payload already identical on disk once both are read as LF is counted as unchanged
    if installed.is_file() and _lf_bytes(installed.read_bytes()) == _lf_bytes(payload):
      unchanged.append(name)
      continue

    # Contract:
    # Each written dashboard file is always either the previous complete content or the new
    # complete content, never a partial write.

    # write through a sibling temp file so an interrupted copy never leaves a half-written dashboard
    _write_atomic(installed, payload)
    written.append(name)

  # the step's outcome, destination and per-file verdicts
  # waiver: outcome tokens of the dashboard-provisioning step contract
  return {
    "outcome": "installed" if written else "unchanged",
    "dir": str(target), "written": written, "unchanged": unchanged,
  }



# ----------------------------------------------------------------------------------------
# Grafana alert-rule provisioning
def detect_grafana_alerting_dir() -> Path | None:
  """
  Locate the host's Grafana alert-rule provisioning directory.

  Guarantees:
    - A recorded operator override is authoritative and terminal: its directory, or `None` when it
      does not exist, is returned without running any further probe.

  Notes:
    - Reads the host's running process list to look for a live Grafana server; if that read fails,
      detection falls back to the packaged config candidates instead of raising.

  Returns:
    The directory a recorded `grafana_alerting_dir` answer names, or `None` when that directory does not
    exist; without a recorded answer, the first existing `<provisioning>/alerting` among the running
    Grafana server's config and the packaged `grafana.ini` locations, or `None` when none carries one.

  Raises:
    OSError: If the answer file exists but cannot be read.
  """

  # Domain(observe.install-state):
  # # Alert-rule provisioning directory is found by the same discovery order
  # A host's dashboard-rendering tool also keeps a directory it automatically loads alert rules from, and this
  # installer discovers it rather than assuming a fixed location. An operator's own recorded answer for this
  # host is authoritative and stops the search at once. Absent that, the configuration of a currently running
  # instance of the tool is tried first, then the locations the tool's own packaging conventionally installs
  # its configuration to, and the first of them that carries an alert-rule directory wins. This is the same
  # order as for the dashboards directory, but it is applied separately: each directory takes the first
  # configuration that carries it, and the operator's recorded answers are independent too. The two
  # directories can therefore come from different installations of the tool, for instance when the running
  # instance's configuration carries dashboards but no alert-rule directory.

  # Contract:
  # A recorded operator override is authoritative and terminal: its resolved directory,
  # or `None` when it is not an existing directory, is returned without running any probe.

  # a recorded operator override is authoritative and terminal; no probe runs after it
  if recorded := read_answer_file().get(_ANSWER_KEY_ALERTING_DIR):
    override = Path(os.path.expanduser(str(recorded)))
    return override if override.is_dir() else None

  # the probes run in the same order as for the dashboards directory
  return _probe_provisioning_subdir(_GRAFANA_ALERTING_SUBDIR)


def _parse_yaml_scalar(raw: str) -> str:
  """
  Return a plain YAML scalar without its trailing comment and surrounding quotes.

  Args:
    raw: The value text after the colon of a `key: value` line.

  Returns:
    The bare value.
  """
  # drop a trailing comment, then one pair of matching quotes
  value = _YAML_COMMENT_RE.sub("", raw).strip()
  if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
    return value[1:-1]

  # an unquoted value is already bare
  return value


def _parse_datasource_entries(text: str) -> list[dict[str, str]]:
  """
  Read the identity keys of every data source listed in one Grafana data-source provisioning file.

  Args:
    text: Content of the provisioning file.

  Returns:
    One mapping per data source under the top-level `datasources` key, holding only the keys among
    `name`, `type`, `uid` and `isDefault` the entry carries; every other key, secrets included, is dropped.
  """
  entries: list[dict[str, str]] = []
  inside = False
  item_indent: int | None = None

  # walk the lines, tracking the top-level section and the data-source item a key belongs to
  for line in text.splitlines():
    # a top-level key opens a new section; only the data-source list is read
    if top := _YAML_TOP_KEY_RE.match(line):
      inside = top.group(1) == _DATASOURCES_KEY
      item_indent = None
      continue

    # guard: skip lines outside the data-source list
    if not inside:
      continue

    # a dash at the list's own indent opens the next data source, whose first key sits on the same line
    if (item := _YAML_ITEM_RE.match(line)) and item_indent in (None, len(item.group(1))):
      item_indent = len(item.group(1))
      entries.append({})
      rest, key_indent = item.group(2), item_indent + 2
    # any other line is a key of the current data source only at the item's key indent
    else:
      stripped = line.lstrip()
      rest, key_indent = stripped, len(line) - len(stripped)

    # guard: keep only the identity keys at the item's own level, never nested or secret ones
    if not entries or item_indent is None or key_indent != item_indent + 2:
      continue

    # record an identity key of the current data source
    if (pair := _YAML_PAIR_RE.match(rest)) and pair.group(1) in _DATASOURCE_KEYS:
      entries[-1][pair.group(1)] = _parse_yaml_scalar(pair.group(2))

  # every data source the list names
  return entries


def detect_grafana_datasource_uid(alerting_dir: Path) -> str | None:
  """
  Find the UID of the Prometheus data source the plugin's alert rules query.

  Guarantees:
    - A recorded operator answer outranks every data source found on disk; no file is consulted once an
      answer is recorded.
    - The UID is never guessed: when several Prometheus data sources exist and not exactly one of them is
      marked as the default, `None` is returned instead of an arbitrary pick, so the rules are never
      installed against a data source the operator did not choose.

  Args:
    alerting_dir: The Grafana alerting provisioning directory; the data-source directory beside it is read.

  Returns:
    A recorded `grafana_datasource_uid` answer when one is set; otherwise the UID of the only
    `prometheus` data source with a UID provisioned beside `alerting_dir`, or of the one marked default
    among several; `None` when no such data source can be singled out.

  Raises:
    OSError: If the answer file or a data-source provisioning file exists but cannot be read.
  """

  # Domain(observe.alert-provisioning):
  # # Alert rules query one metrics data source, chosen without guessing
  # The alert rules read their metrics from a single Prometheus data source of the host's dashboard tool, so
  # the installer must settle which one before it writes anything. The operator's own recorded answer comes
  # first and outranks everything found on the host. Otherwise the host's provisioned data sources are
  # read: a data source counts only when it is of the Prometheus kind and carries a stable identifier. A
  # single such data source is the answer. Among several, the one marked as the default is the answer, but
  # only when exactly one is so marked. When no data source can be singled out this way, the step is skipped
  # and reported rather than guessed, because rules bound to a data source the operator did not choose
  # would either never evaluate or silently alert on the wrong metrics.

  # Contract:
  # A recorded operator answer outranks every data source found on disk; no file is consulted
  # once an answer is recorded.

  # Contract:
  # The UID is never guessed: when several Prometheus data sources exist and not exactly one of
  # them is marked as the default, the answer is `None`, never an arbitrary pick, so the rules
  # are never installed against a data source the operator did not choose.

  # a recorded operator answer outranks anything found on disk
  if recorded := read_answer_file().get(_ANSWER_KEY_DATASOURCE_UID):
    return str(recorded)

  # guard: no data-source directory beside the alerting one leaves nothing to read
  if not (datasources := alerting_dir.parent / _GRAFANA_DATASOURCES_SUBDIR).is_dir():
    return None

  # collect every prometheus data source that carries a uid, across the directory's YAML files
  candidates = [
    entry
    for name in sorted(os.listdir(datasources))
    if name.endswith(_YAML_SUFFIXES) and (datasources / name).is_file()
    for entry in _parse_datasource_entries((datasources / name).read_text(encoding = "utf-8"))
    if entry.get(_DATASOURCE_TYPE_KEY) == _PROMETHEUS_DATASOURCE_TYPE and entry.get(_DATASOURCE_UID_KEY)
  ]

  # a single candidate answers by itself
  if len(candidates) == 1:
    return candidates[0][_DATASOURCE_UID_KEY]

  # among several, only one marked as the default answers
  defaults = [ entry for entry in candidates if entry.get(_DATASOURCE_DEFAULT_KEY, "").lower() == _YAML_TRUE ]
  return defaults[0][_DATASOURCE_UID_KEY] if len(defaults) == 1 else None


def _render_alert_rules(datasource_uid: str) -> bytes:
  """
  Return the alert-rule file the plugin installs for a data source.

  Notes:
    - Reads the shipped alert-rule file from disk and writes nothing.

  Args:
    datasource_uid: UID of the Prometheus data source the rules query.

  Returns:
    The shipped alert-rule file with every data-source placeholder replaced by `datasource_uid`.

  Raises:
    OSError: If the shipped alert-rule file cannot be read.
  """
  return GRAFANA_ALERT_RULES.read_bytes().replace(_DATASOURCE_UID_TOKEN.encode(), datasource_uid.encode())


def _render_alert_rule_deletions() -> bytes:
  """
  Return a provisioning file that deletes every alert rule the plugin ships or shipped before.

  Notes:
    - Reads the shipped alert-rule file from disk and writes nothing.

  Returns:
    A Grafana provisioning file holding one `deleteRules` entry per rule UID of the shipped file, the rules
    that file itself deletes included.

  Raises:
    OSError: If the shipped alert-rule file cannot be read.
  """
  # one delete entry per shipped or already retired rule, in file order
  uids = _RULE_UID_RE.findall(GRAFANA_ALERT_RULES.read_text(encoding = "utf-8"))
  entries = "".join(f"  - orgId: {_GRAFANA_ORG_ID}\n    uid: {uid}\n" for uid in uids)
  return f"# lazycortex-observe alert rules retired by /lazy-observe.uninstall\napiVersion: 1\n\n" \
         f"# the plugin's rules Grafana deletes on its next start\ndeleteRules:\n{entries}".encode()


def _is_alert_rule_deletion(path: Path) -> bool:
  """
  Tell whether an installed alert file only deletes the plugin's rules.

  Notes:
    - Reads the file from disk on every call.

  Args:
    path: The installed alert file.

  Returns:
    True when the file carries delete entries and no rule group, whichever plugin version wrote it.

  Raises:
    OSError: If the file cannot be read.
  """
  # the top-level keys alone tell a file of rules from a file of deletions
  lines = path.read_text(encoding = "utf-8").splitlines()
  keys = { match.group(1) for line in lines if (match := _YAML_TOP_KEY_RE.match(line)) }
  return _ALERT_DELETIONS_KEY in keys and _ALERT_GROUPS_KEY not in keys


def _resolve_alert_rules_target() -> tuple[Path | None, str | None]:
  """
  Resolve where the plugin's alert rules go and which data source they query.

  Returns:
    The alerting directory, or `None` without Grafana, and the data-source UID, or `None` when none is found.

  Raises:
    OSError: If the answer file or a data-source provisioning file exists but cannot be read.
  """
  # guard: no alerting directory means no Grafana to provision
  if (alerting := detect_grafana_alerting_dir()) is None:
    return None, None

  # the directory and the uid the rules would carry
  return alerting, detect_grafana_datasource_uid(alerting)


def deploy_alert_rules() -> dict[str, object]:
  """
  Install the plugin's alert rules into the host Grafana's alerting provisioning directory.

  Only the plugin's own rule file is written; contact points, notification policies and Grafana's own
  configuration are never touched.

  Guarantees:
    - The installed file is always either the previous complete content or the new complete content.
    - A re-run with the same data source leaves the file byte-identical and reports it unchanged, so the
      rules are updated in place rather than duplicated.
    - The plugin's own rule file is the only file written; the operator's other provisioning files are
      never created, changed or deleted.
    - A skipped outcome writes nothing.

  Notes:
    - Writes the plugin's rule file into the alerting directory only when the outcome is `installed`.
    - Reads the answer file and the host's data-source provisioning files to settle the target.

  Returns:
    A mapping with `outcome` (`installed`, `unchanged`, `skipped-no-grafana` or `skipped-no-datasource`),
    `dir`, `file`, `datasource_uid` and `reason` (why a step was skipped, else `None`).

  Raises:
    OSError: If the answer file, a data-source file or the shipped rules cannot be read, or the rule file
      cannot be written.
  """

  # Contract:
  # The plugin's own rule file is the only file this call ever writes; every other file in the
  # alerting provisioning directory, the operator's own rules and policies included, is never
  # created, changed or deleted.

  # Contract:
  # A skipped outcome writes nothing: without Grafana or without a resolvable data source the
  # host is left exactly as found.

  # resolve the alerting directory and the data source the rules would query
  alerting, uid = _resolve_alert_rules_target()

  # guard: a host without Grafana provisioning is skipped, not failed
  if alerting is None:
    # waiver: outcome tokens of the alert-rule step contract
    return { "outcome": "skipped-no-grafana", "dir": None, "file": None, "datasource_uid": None, "reason": None }

  # the one file the plugin owns in the alerting directory
  target = alerting / _ALERT_RULES_FILE

  # guard: rules without a data source would never evaluate, so nothing is written
  if uid is None:
    # waiver: outcome tokens of the alert-rule step contract
    return {
      "outcome": "skipped-no-datasource", "dir": str(alerting), "file": None, "datasource_uid": None,
      "reason": NO_DATASOURCE_REASON.format(dir = alerting.parent / _GRAFANA_DATASOURCES_SUBDIR),
    }

  # Contract:
  # A re-run with the same data source leaves the installed file byte-identical and reports it
  # unchanged; every rule keeps its UID, so Grafana updates the rules rather than adding copies.

  # write only when the installed bytes differ from the rendered ones
  payload = _render_alert_rules(uid)
  unchanged = target.is_file() and target.read_bytes() == payload
  if not unchanged:

    # Contract:
    # The installed rule file is always either the previous complete content or the new
    # complete content, never a partial write.

    # write through a sibling temp file so an interrupted copy never leaves a half-written rules file
    _write_atomic(target, payload)

  # the step's outcome and what it wrote
  # waiver: outcome tokens of the alert-rule step contract
  return {
    "outcome": "unchanged" if unchanged else "installed",
    "dir": str(alerting), "file": str(target), "datasource_uid": uid, "reason": None,
  }


def remove_alert_rules() -> dict[str, object]:
  """
  Retire the plugin's alert rules from the host Grafana.

  The plugin's file is rewritten into delete entries for the plugin's rules and stays in place. The
  operator's own rule files are never touched.

  Guarantees:
    - The plugin's own rule file is the only file written; every other file in the alerting provisioning
      directory is left untouched.
    - The plugin's file is never deleted: it stays in place as delete entries for the plugin's rules, so
      Grafana drops them on its next start.
    - The delete entries cover every alert rule the plugin ships or shipped before.

  Notes:
    - Rewrites the plugin's rule file in place only when the outcome is `removed`.
    - Reads the answer file to locate the alerting directory.

  Returns:
    A mapping with `outcome` (`removed`, `absent` or `skipped-no-grafana`), `dir` and `file`.

  Raises:
    OSError: If the answer file or the shipped rules cannot be read, or the rule file cannot be written.
  """

  # Domain(observe.alert-provisioning):
  # # Retiring provisioned alert rules takes an explicit delete entry
  # The dashboard tool keeps an alert rule it has loaded from a provisioning file even after that file
  # disappears, so removing the file never retires the rules. A rule is dropped only when a provisioning
  # file names it in an explicit delete entry, and the tool applies the entry on its next start. Retiring the
  # plugin's rules therefore rewrites the plugin's own file into delete entries for exactly the rules the
  # plugin ships or shipped in an earlier version, and the file stays in place. An ordinary installation also
  # carries delete entries for the rules that only earlier versions installed, beside the rules it installs,
  # so an update drops them. Rules the operator wrote themselves are never named in a delete entry.

  # Contract:
  # The plugin's own rule file is the only file this call ever writes; every other file in the
  # alerting provisioning directory, the operator's own rules included, is left untouched.

  # Contract:
  # The plugin's rule file is never deleted: it stays in place, rewritten into delete entries
  # for the plugin's rules, because Grafana keeps a provisioned rule after its file disappears.

  # Contract:
  # The delete entries MUST cover every alert rule the plugin ships or shipped before, so a host that
  # installed an earlier version keeps none of them.

  # guard: a host without Grafana provisioning has nothing to retire
  if (alerting := detect_grafana_alerting_dir()) is None:
    # waiver: outcome tokens of the alert-rule step contract
    return { "outcome": "skipped-no-grafana", "dir": None, "file": None }

  # guard: no plugin file means the plugin never installed rules here
  if not (target := alerting / _ALERT_RULES_FILE).is_file():
    # waiver: outcome tokens of the alert-rule step contract
    return { "outcome": "absent", "dir": str(alerting), "file": None }

  # replace the rules with their delete entries
  _write_atomic(target, _render_alert_rule_deletions())
  # waiver: outcome tokens of the alert-rule step contract
  return { "outcome": "removed", "dir": str(alerting), "file": str(target) }


def verify_alert_rules() -> dict[str, object]:
  """
  Compare the installed alert rules with the ones the plugin would install now, without writing anything.

  Guarantees:
    - Nothing on the host is created, changed or deleted, whatever the outcome.
    - An installed file that only deletes rules is never reported `stale`: with a resolvable data source it is
      `removed`, whichever plugin version wrote it.

  Notes:
    - Reads the answer file and the host's data-source provisioning files to settle the target, and the
      installed rule file to compare it.

  Returns:
    A mapping with `outcome` (`current`, `stale`, `removed`, `missing`, `skipped-no-grafana` or
    `skipped-no-datasource`), `dir` and `file`. `removed` means the rules were retired on purpose.

  Raises:
    OSError: If the answer file, a data-source file, the shipped rules or the installed file cannot be read.
  """

  # Contract:
  # This call is read-only: nothing on the host is created, changed or deleted, whatever the
  # outcome, so an audit can run it on any host without side effects.

  # Contract:
  # An installed file that only deletes rules MUST NEVER be reported `stale`: with a resolvable data source
  # it is `removed`, whichever plugin version wrote it.

  # resolve the alerting directory and the data source the rules would query
  alerting, uid = _resolve_alert_rules_target()

  # guard: a host without Grafana provisioning has nothing to check
  if alerting is None:
    # waiver: outcome tokens of the alert-rule step contract
    return { "outcome": "skipped-no-grafana", "dir": None, "file": None }

  # guard: without a data source the expected content is unknown
  if uid is None:
    # waiver: outcome tokens of the alert-rule step contract
    return { "outcome": "skipped-no-datasource", "dir": str(alerting), "file": None }

  # guard: the plugin's file is not installed
  if not (target := alerting / _ALERT_RULES_FILE).is_file():
    # waiver: outcome tokens of the alert-rule step contract
    return { "outcome": "missing", "dir": str(alerting), "file": None }

  # Domain(observe.alert-provisioning):
  # # Rules retired on purpose are not outdated ones
  # A plugin's rule file that holds delete entries and no rules records that the operator's host had the rules
  # retired on purpose. It is told apart from an outdated installation and is not a fault to repair, whichever
  # version of the plugin wrote it. A new installation brings the rules back.

  # guard: rules retired on purpose are not outdated ones
  if _is_alert_rule_deletion(target):
    # waiver: outcome tokens of the alert-rule step contract
    return { "outcome": "removed", "dir": str(alerting), "file": str(target) }

  # the installed file is current only when it matches the rendered rules byte for byte
  # waiver: outcome tokens of the alert-rule step contract
  return {
    "outcome": "current" if target.read_bytes() == _render_alert_rules(uid) else "stale",
    "dir": str(alerting), "file": str(target),
  }


# ----------------------------------------------------------------------------------------
class _LoopFrame(TypedDict):
  """
  One open `{% for %}` block while its body is being collected.

  Attributes:
    var: Name of the loop variable bound per iteration.
    seq: Items the body is replayed over; empty when the loop sits inside an inactive branch.
    body: Buffered `(kind, payload)` fragments — literal text or a deferred expression.
    active: Whether the loop sits inside an active conditional branch.
  """

  # Name of the loop variable bound per iteration
  var: str
  # Items the body is replayed over; empty when the loop sits inside an inactive branch
  seq: list[object]
  # Buffered `(kind, payload)` fragments — literal text or a deferred expression
  body: list[tuple[str, str]]
  # Whether the loop sits inside an active conditional branch
  active: bool



# ----------------------------------------------------------------------------------------
class _Template:
  """
  Minimal text template engine for the small Jinja2-style dialect used in this module.

  Supports `{{ var }}` and `{{ var | default('foo') }}` substitutions,
  `{% if %} / {% elif %} / {% else %} / {% endif %}` conditional blocks, and
  `{% for var in seq %} / {% endfor %}` loops. Unsupported directives raise
  `SyntaxError` so that a Jinja2 mistake fails loudly rather than silently
  producing wrong output.

  Attributes:
    src: Raw template text rendered by `render()`.
    vars: Mapping of variable names to substituted values; the loop variable is bound into it
      during `{% for %}` expansion and removed again afterwards.
  """

  # Directive keyword that opens a conditional frame; its length strips the keyword off the test text
  _IF_PREFIX = "if "

  # Directive keyword that re-tests an open frame; its length strips the keyword off the test text
  _ELIF_PREFIX = "elif "

  # One token per substitution or directive: group 1 is a `{{ }}` expression, group 2 a `{% %}` directive
  _RE = re.compile(
    r"\{\{\s*(.+?)\s*\}\}"        # {{ var }}
    r"|\{%\s*(.+?)\s*%\}",        # {% directive %}
    re.DOTALL,
  )


  # waiver: `vars` is the substitution-dict param name; shadowing builtin vars() is harmless,
  # not restructured for a checker
  # pylint: disable-next=redefined-builtin
  def __init__(self, src: str, vars: dict[str, object]) -> None:
    """
    Initialise the engine with template source and a variable mapping.

    Args:
      src: Raw template text to render.
      vars: Mapping of variable names to substituted values; modified
        in-place during loop expansion to bind the loop variable.
    """
    self.src = src
    self.vars = vars


  def _emit(self, out: list[str], loop_stack: list[_LoopFrame], text: str, *, active: bool) -> None:
    """
    Append a literal text chunk to the output or the innermost loop body.

    Args:
      out: Top-level output buffer to extend when no loop is active.
      loop_stack: Stack of loop frames; when non-empty the chunk is buffered
        on the innermost frame instead of emitted immediately.
      text: Literal text chunk to append.
      active: Whether the surrounding conditional branch is active; inactive
        chunks are dropped silently.
    """
    # guard: skip inactive branches and empty chunks
    if not active or not text:
      return

    # inside a loop the chunk is buffered on the innermost frame; otherwise it is emitted directly
    if loop_stack:
      # waiver: loop-frame field and fragment tag, internal to the engine
      loop_stack[-1]["body"].append(("text", text))
    else:
      out.append(text)


  def _apply_directive(self,
                       directive: str,
                       stack: list[tuple[bool, bool]],
                       loop_stack: list[_LoopFrame],
                       *,
                       out: list[str]) -> None:
    """
    Apply one `{% ... %}` directive to the conditional and loop stacks.

    Handles `if` / `elif` / `else` / `endif` for conditional blocks and `for`
    / `endfor` for loops. Any other directive raises `SyntaxError`.

    Args:
      directive: The directive text between `{%` and `%}` with surrounding
        whitespace already stripped.
      stack: Conditional stack of `(active, true_branch_taken)` frames.
      loop_stack: Loop stack of frames buffering iteration bodies.
      out: Top-level output buffer used when a loop emits expanded content.

    Raises:
      SyntaxError: If the directive is unsupported or a `for` directive is
        malformed.
      TypeError: If a `for` directive iterates over a non-iterable value.
    """
    active = stack[-1][0]

    # a new conditional frame is active only when its parent is active and the test passes
    if directive.startswith(self._IF_PREFIX):
      cond = self._is_truthy(directive[len(self._IF_PREFIX):]) if active else False
      stack.append((cond, cond))

    # elif re-tests only while no earlier branch of this frame has been taken
    elif directive.startswith(self._ELIF_PREFIX):
      _prev_active, branch_taken = stack[-1]
      # a frame whose branch was already taken stays inactive for every later branch
      if branch_taken:
        stack[-1] = (False, True)
      # otherwise the elif test decides, but only inside an active parent frame
      elif stack[-2][0] and self._is_truthy(directive[len(self._ELIF_PREFIX):]):
        stack[-1] = (True, True)
      else:
        stack[-1] = (False, branch_taken)

    # else activates only when every earlier branch of this frame was skipped
    # waiver: template-dialect directive keyword, internal to the engine
    elif directive == "else":
      _prev_active, branch_taken = stack[-1]
      if branch_taken:
        stack[-1] = (False, True)
      elif stack[-2][0]:
        stack[-1] = (True, True)

    # endif closes the frame its matching if opened
    # waiver: template-dialect directive keyword, internal to the engine
    elif directive == "endif":
      stack.pop()

    # for buffers its body instead of emitting it, so endfor can replay it per item
    # waiver: template-dialect directive keyword, internal to the engine
    elif directive.startswith("for "):
      # guard: malformed for directive — the shape is `for item in seq`
      if not (match := re.match(r"for\s+(\w+)\s+in\s+(\S+)", directive)):
        raise SyntaxError(f"bad for: {directive!r}")

      # an active loop resolves its sequence now; an inactive one opens an empty frame so endfor still matches
      if active:
        # guard: refuse to iterate over a non-iterable value
        if not isinstance(seq := self._evaluate_value(match.group(2)), Iterable):
          raise TypeError(NON_ITERABLE_ERROR.format(seq = seq))

        # open the live frame with the materialised sequence
        # waiver: loop-frame field names, internal to the engine
        loop_stack.append({ "var": match.group(1), "seq": list(seq), "body": [], "active": True })
      else:
        # waiver: loop-frame field names, internal to the engine
        loop_stack.append({ "var": match.group(1), "seq": [], "body": [], "active": False })

    # endfor replays the buffered body once per sequence item
    # waiver: template-dialect directive keyword, internal to the engine
    elif directive == "endfor":
      # guard: skip expansion when the loop sat inside an inactive branch
      # waiver: loop-frame field name, internal to the engine
      if not (frame := loop_stack.pop())["active"]:
        return

      # replay the buffered body once per item with the loop variable bound: a deferred expression is
      # evaluated now, literal text replays as is, and either lands in the enclosing loop or the output
      # waiver: loop-frame field name, internal to the engine
      for item in frame["seq"]:
        # waiver: loop-frame field name, internal to the engine
        self.vars[frame["var"]] = item
        # waiver: loop-frame field name, internal to the engine
        for kind, payload in frame["body"]:
          # waiver: fragment tag, internal to the engine
          self._emit(out, loop_stack, self._evaluate_expr(payload) if kind == "expr" else payload, active = True)

      # remove the loop variable so it does not leak into the surrounding scope
      # waiver: loop-frame field name, internal to the engine
      self.vars.pop(frame["var"], None)

    # anything outside the dialect is a rendering error, never a silent skip
    else:
      raise SyntaxError(UNSUPPORTED_DIRECTIVE_ERROR.format(directive = directive))


  def _is_truthy(self, expr: str) -> bool:
    """
    Evaluate the truthiness of a minimal conditional expression.

    Supports `kind == "value"` equality comparisons against a string literal
    and bare variable references that are evaluated by Python truthiness.

    Args:
      expr: Conditional expression text from inside an `{% if %}` or
        `{% elif %}` directive.

    Returns:
      `True` when the comparison or variable evaluates as truthy, `False`
      otherwise.
    """
    # the equality form `name == "literal"` is tried first so a quoted literal never reads as a bare
    # variable name
    if match := re.match(r'(\w+)\s*==\s*"([^"]*)"$', expr):
      return str(self.vars.get(match.group(1))) == match.group(2)

    # a bare name evaluates by Python truthiness of its bound value
    return bool(self.vars.get(expr))


  def _evaluate_expr(self, expr: str) -> str:
    """
    Evaluate a substitution expression and return its string form.

    Supports the `name | default('foo')` filter form that falls back to the
    given default when the variable is missing or empty, and the bare
    `name` form that returns the variable value coerced to string.

    Args:
      expr: Substitution expression text from inside a `{{ ... }}` block.

    Returns:
      The rendered string value for the expression, or an empty string when
      the variable is not bound.
    """
    # the filter form `name | default('...')` is tried first so a piped expression never reads as a
    # bare variable name
    if match := re.match(r"(\w+)\s*\|\s*default\(\s*'([^']*)'\s*\)$", expr):
      # an unbound or empty variable yields the filter's default
      if (value := self.vars.get(match.group(1))) is None or value == "":
        return match.group(2)

      # a bound, non-empty variable renders as itself
      return str(value)

    # limit: an unknown filter or an attribute access is read as a bare variable name and renders empty,
    # upgrade by rejecting unsupported value expressions with a `SyntaxError` as block directives are
    # a bare name renders its bound value, or nothing when unbound
    return str(self.vars.get(expr, ""))


  def _evaluate_value(self, ident: str) -> object:
    """
    Resolve an identifier used as the iterable side of a `{% for %}` directive.

    Args:
      ident: Variable name from the directive, possibly with surrounding
        whitespace.

    Returns:
      The bound value from the variable mapping, or an empty list when the
      identifier is not bound — making an empty loop the default behaviour.
    """
    return self.vars.get(ident.strip(), [])


  def render(self) -> str:
    """
    Render the configured template source into a string.

    Returns:
      The rendered template text with all substitutions, conditionals, and
      loops resolved.

    Raises:
      SyntaxError: If the template uses an unsupported directive or contains
        an unclosed `{% if %}` or `{% for %}` block.
      TypeError: If a `{% for %}` directive iterates over a non-iterable
        value.
    """
    out: list[str] = []

    # stack of (active, true_branch_taken) — controls whether to emit text
    stack: list[tuple[bool, bool]] = [ (True, True) ]

    # loop stack: each frame collects body fragments and replays them per iteration on endfor
    loop_stack: list[_LoopFrame] = []

    # walk the source left to right, emitting the literal text between two directives
    pos = 0
    for match in self._RE.finditer(self.src):
      self._emit(out, loop_stack, self.src[pos:match.start()], active = stack[-1][0])
      pos = match.end()

      # substitution form: {{ expr }}
      if match.group(1) is not None:
        expr = match.group(1).strip()
        if stack[-1][0]:
          if loop_stack:
            # defer evaluation — the loop variable is unbound during body collection;
            # endfor replays each entry with vars[var] set per iteration
            # waiver: loop-frame field and fragment tag, internal to the engine
            loop_stack[-1]["body"].append(("expr", expr))
          else:
            out.append(self._evaluate_expr(expr))
      # directive form: {% ... %}
      else:
        self._apply_directive(match.group(2).strip(), stack, loop_stack, out = out)

    # flush any trailing text after the last match
    self._emit(out, loop_stack, self.src[pos:], active = stack[-1][0])

    # guard: every {% if %} must be closed before the template ends
    if len(stack) != 1:
      raise SyntaxError(UNCLOSED_BLOCK_ERROR.format(block = "if"))

    # guard: every {% for %} must be closed before the template ends
    if loop_stack:
      raise SyntaxError(UNCLOSED_BLOCK_ERROR.format(block = "for"))

    # the fully rendered text
    return "".join(out)



# ----------------------------------------------------------------------------------------
# CLI entry: the skills' subcommands
def _probe_targets(targets: list[dict[str, object]]) -> list[tuple[str, str, bool]]:
  """
  Probe every registered daemon's metrics endpoint once.

  Args:
    targets: Rows from `read_local_scrape_targets()`.

  Returns:
    One `(repo_label, address, served)` triple per row, in registry order.
  """
  # one probe per daemon at the address a same-host collector would scrape
  results: list[tuple[str, str, bool]] = []
  for row in targets:
    address = format_scrape_address(row)
    # waiver: external JSON contract field name of the core daemon-list CLI
    results.append((str(row["repo_label"]), address, check_local_metrics(address)))
  return results


def _print_smoke_lines(results: list[tuple[str, str, bool]]) -> None:
  """
  Print the `<repo_label> <address> <served>` report line per probed daemon.

  Args:
    results: Triples from `_probe_targets()`.
  """
  # one report line per daemon, in registry order
  for label, address, served in results:
    print(label, address, served)


def _parse_var(pair: str) -> tuple[str, object]:
  """
  Split one `key=value` CLI pair, decoding a JSON value when the text parses as one.

  Args:
    pair: The raw `key=value` text.

  Returns:
    The key and its decoded value; text that is not JSON stays a plain string.

  Raises:
    ValueError: If the pair carries no `=`.
  """
  key, sep, raw = pair.partition("=")

  # guard: a pair without a separator cannot name a key
  if not sep:
    raise ValueError(f"expected key=value, got {pair!r}")

  # a JSON literal (list, number, boolean) decodes; anything else is the string as typed
  try:
    return key, json.loads(raw)
  except json.JSONDecodeError:
    return key, raw


def cmd_smoke(_argv: list[str]) -> None:
  """
  Print one `<repo_label> <address> <served>` line per registered scrape target, then a summary token.

  Guarantees:
    - The last printed line is always `none-registered` when the registry holds no metrics-enabled
      daemon and `done` otherwise.

  Args:
    _argv: Unused; the subcommand takes no arguments.

  Raises:
    RuntimeError: If the core CLI cannot be found, exits non-zero, or prints unparseable JSON.
    subprocess.TimeoutExpired: If the core CLI does not exit within the wall-clock cap.
  """
  targets = read_local_scrape_targets()
  _print_smoke_lines(_probe_targets(targets))

  # Contract:
  # The last printed line is always `none-registered` when the registry holds no metrics-enabled
  # daemon and `done` otherwise.

  # close with the summary token the skill branches on
  # waiver: summary tokens of the skill's smoke-step contract
  print("none-registered" if not targets else "done")


def cmd_wait_metrics(argv: list[str]) -> None:
  """
  Poll the registered daemons' metrics endpoints until one answers or the timeout elapses.

  Prints the final per-daemon report lines, then `up` when at least one endpoint served the
  runtime series and `not-up` otherwise.

  Args:
    argv: Argument vector after the subcommand name (optional `--timeout` seconds).

  Raises:
    RuntimeError: If the core CLI cannot be found, exits non-zero, or prints unparseable JSON.
    subprocess.TimeoutExpired: If the core CLI does not exit within the wall-clock cap.
    SystemExit: If `argv` does not parse; argparse exits with status 2 after printing the usage.
  """
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "install.py wait-metrics")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--timeout", type = float, default = _WAIT_DEFAULT_SEC, help = "Seconds to wait")
  args = parser.parse_args(argv)
  targets = read_local_scrape_targets()

  # the first probe runs before the deadline is checked, so a zero timeout still reports every daemon once
  deadline = time.monotonic() + args.timeout
  results = _probe_targets(targets)

  # re-probe every poll interval until one endpoint serves the runtime series or the deadline passes
  while not any(served for _label, _address, served in results) and time.monotonic() < deadline:
    time.sleep(_WAIT_POLL_SEC)
    results = _probe_targets(targets)
  _print_smoke_lines(results)

  # close with the verdict token the skill branches on
  # waiver: verdict tokens of the skill's load-service step contract
  print("up" if any(served for _label, _address, served in results) else "not-up")


def cmd_read_answers(_argv: list[str]) -> None:
  """
  Print the persisted non-secret answers as indented JSON (an empty object when none exist).

  Args:
    _argv: Unused; the subcommand takes no arguments.

  Raises:
    OSError: If the answer file exists but cannot be read.
  """
  print(json.dumps(read_answer_file(), indent = 2))


def cmd_set_answer(argv: list[str]) -> None:
  """
  Merge `key=value` pairs into the answer file and print the resulting answers as indented JSON.

  Args:
    argv: One or more `key=value` pairs; a JSON-looking value decodes, anything else stays text.

  Raises:
    ValueError: If a pair carries no `=`, or a key is secret-looking — its name contains token, secret,
      password, passwd or key, ignoring case — and the answer file refuses it.
    OSError: If the answer file cannot be read or written.
    SystemExit: If `argv` does not parse; argparse exits with status 2 after printing the usage.
  """
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "install.py set-answer")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("pairs", nargs = "+", metavar = "key=value")
  merged = { **read_answer_file(), **dict(_parse_var(pair) for pair in parser.parse_args(argv).pairs) }
  write_answer_file(merged)
  print(json.dumps(merged, indent = 2))


def cmd_write_token(_argv: list[str]) -> None:
  """
  Read the secret from stdin and persist it to the 0600 token file, printing the path as JSON.

  Args:
    _argv: Unused; the token arrives on stdin so it never lands in a process argument list.

  Raises:
    OSError: If the token file or its parent directory cannot be written or its permissions
      cannot be tightened.
  """
  # waiver: CLI result field name of the write-token contract
  print(json.dumps({ "path": str(write_token_file(sys.stdin.read().strip())) }))


def cmd_find_agent(argv: list[str]) -> None:
  """
  Locate the shipping agent binary for a kind and print `{"kind", "path"}` as JSON.

  Args:
    argv: The agent kind (`alloy` or `otelcol`).

  Raises:
    SystemExit: If `argv` does not parse; argparse exits with status 2 after printing the usage.
  """
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "install.py find-agent")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("kind")
  kind = parser.parse_args(argv).kind
  path = find_agent_binary(kind)
  # waiver: CLI result field names of the find-agent contract
  print(json.dumps({ "kind": kind, "path": None if path is None else str(path) }))


def cmd_render_config(argv: list[str]) -> None:
  """
  Render a shipped template to a target path and print `{"path", "outcome"}` as JSON.

  The persisted answers seed the template variables; `--var key=value` pairs override them, and
  `--agent-kind` adds the multi-target `scrape_targets_block` covering every metrics-enabled daemon.

  Guarantees:
    - A target already byte-identical to the fresh render is left untouched and reported as
      `unchanged`; every other case writes and reports `rendered`.
    - A write is atomic — an interrupted, killed, or crashed call always leaves either the previous
      complete file content or the new complete content at the target, never a partial write.
    - A symlinked target is written through: the symlink stays in place and the new content lands
      in the file it resolves to.
    - An existing target keeps its permission mode across the rewrite; a newly created one gets the
      umask default.

  Args:
    argv: Template name, `--target <path>`, optional `--agent-kind <kind>`, repeatable `--var key=value`.

  Raises:
    ValueError: If a `--var` pair carries no `=`.
    FileNotFoundError: If the named template does not exist.
    SyntaxError: If the template uses an unsupported directive or has an unclosed block.
    TypeError: If a `{% for %}` directive iterates over a non-iterable value.
    RuntimeError: If `--agent-kind` is given and the core CLI cannot be found, exits non-zero, or
      prints unparseable JSON.
    subprocess.TimeoutExpired: If the core CLI does not exit within the wall-clock cap.
    OSError: If the target file or its parent directory cannot be read or written.
    SystemExit: If `argv` does not parse; argparse exits with status 2 after printing the usage.
  """
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "install.py render-config")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("template")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--target", required = True, help = "Destination path of the rendered file")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--agent-kind", default = None, help = "Compute scrape_targets_block for this agent kind")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--var", action = "append", default = [], metavar = "key=value", help = "Override a variable")
  args = parser.parse_args(argv)

  # persisted answers seed the variables; explicit pairs override them
  variables: dict[str, object] = { **read_answer_file(), **dict(_parse_var(pair) for pair in args.var) }
  if args.agent_kind:
    # waiver: template variable name of the shipped agent-config templates
    variables["scrape_targets_block"] = render_scrape_targets_block(read_local_scrape_targets(), args.agent_kind)

  # Contract:
  # A target already byte-identical to the fresh render is left untouched and reported as
  # `unchanged`; every other case writes and reports `rendered`.

  # Contract:
  # A write is atomic; an interrupted, killed, or crashed call always leaves either the previous
  # complete content or the new complete content at the target, never a partial file.

  # Contract:
  # A symlinked target is written through: the symlink stays in place and the new content
  # lands in the file it resolves to.

  # Contract:
  # An existing target keeps its permission mode across the rewrite; a newly created target
  # gets the umask default mode.

  # settle the target path and the fresh render the byte-identical check compares against
  target = Path(os.path.expanduser(args.target))
  body = render(args.template, variables)

  # a target that already carries the fresh render is reported unchanged and not rewritten
  # waiver: stdlib encoding/mode/escape idiom
  if target.is_file() and target.read_text(encoding = "utf-8") == body:
    # waiver: outcome tokens of the skill's render-step contract
    print(json.dumps({ "path": str(target), "outcome": "unchanged" }))
    return

  # write the already rendered body atomically and report the target as rendered
  target.parent.mkdir(parents = True, exist_ok = True)
  _write_atomic(target, body)
  # waiver: outcome tokens of the skill's render-step contract
  print(json.dumps({ "path": str(target), "outcome": "rendered" }))


def _parse_plist_arg(argv: list[str], prog: str) -> Path:
  """
  Parse the optional `--plist` override shared by the load / unload subcommands.

  Args:
    argv: Argument vector after the subcommand name.
    prog: Program name for the usage line.

  Returns:
    The launchd plist path to act on (ignored on Linux).

  Raises:
    SystemExit: If `argv` does not parse; argparse exits with status 2 after printing the usage.
  """
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = prog)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--plist", default = str(_DEFAULT_PLIST), help = "launchd plist path (macOS only)")
  return Path(os.path.expanduser(parser.parse_args(argv).plist))


def cmd_load_service(argv: list[str]) -> None:
  """
  Load the shipper's service unit for the current host and print `{"ok", "stderr"}` as JSON.

  Args:
    argv: Optional `--plist <path>` override for macOS.

  Raises:
    ValueError: If the current platform is neither macOS nor Linux.
    SystemExit: If `argv` does not parse; argparse exits with status 2 after printing the usage.
  """
  # waiver: parsed ahead of the host check so a bad argv fails on Linux too, where the value goes unused
  plist = _parse_plist_arg(argv, "install.py load-service")
  # waiver: OS/platform token (detect_host), external
  succeeded, stderr = load_service_macos(plist) if detect_host() == "darwin" else load_service_linux()
  # waiver: CLI result field names of the service-step contract
  print(json.dumps({ "ok": succeeded, "stderr": stderr }))


def cmd_unload_service(argv: list[str]) -> None:
  """
  Unload the shipper's service unit for the current host and print `{"ok", "stderr"}` as JSON.

  Args:
    argv: Optional `--plist <path>` override for macOS.

  Raises:
    ValueError: If the current platform is neither macOS nor Linux.
    SystemExit: If `argv` does not parse; argparse exits with status 2 after printing the usage.
  """
  # waiver: parsed ahead of the host check so a bad argv fails on Linux too, where the value goes unused
  plist = _parse_plist_arg(argv, "install.py unload-service")
  # waiver: OS/platform token (detect_host), external
  succeeded, stderr = unload_service_macos(plist) if detect_host() == "darwin" else unload_service_linux()
  # waiver: CLI result field names of the service-step contract
  print(json.dumps({ "ok": succeeded, "stderr": stderr }))


def cmd_alerts_dir(_argv: list[str]) -> None:
  """
  Print the detected Grafana alerting provisioning directory as `{"dir"}` JSON.

  Args:
    _argv: Unused; the subcommand takes no arguments.

  Raises:
    OSError: If the answer file exists but cannot be read.
  """
  found = detect_grafana_alerting_dir()
  # waiver: CLI result field name of the alerts-dir contract
  print(json.dumps({ "dir": None if found is None else str(found) }))


def cmd_dashboards_dir(_argv: list[str]) -> None:
  """
  Print the detected Grafana dashboards provisioning directory as `{"dir"}` JSON.

  Args:
    _argv: Unused; the subcommand takes no arguments.

  Raises:
    OSError: If the answer file exists but cannot be read.
  """
  found = detect_grafana_dashboards_dir()
  # waiver: CLI result field name of the dashboards-dir contract
  print(json.dumps({ "dir": None if found is None else str(found) }))


# waiver: subcommand names of the skill-facing CLI contract, not internal keys
_COMMANDS = {
  "detect-coverage": lambda _argv: print(json.dumps(detect_existing_coverage(), indent = 2)),
  "write-scrape": lambda _argv: print(json.dumps(write_scrape_file_via_core(), indent = 2)),
  "smoke": cmd_smoke,
  "wait-metrics": cmd_wait_metrics,
  "deploy-dashboards": lambda _argv: print(json.dumps(deploy_dashboards())),
  "dashboards-dir": cmd_dashboards_dir,
  "deploy-alerts": lambda _argv: print(json.dumps(deploy_alert_rules())),
  "remove-alerts": lambda _argv: print(json.dumps(remove_alert_rules())),
  "alerts-check": lambda _argv: print(json.dumps(verify_alert_rules())),
  "alerts-dir": cmd_alerts_dir,
  "read-answers": cmd_read_answers,
  "set-answer": cmd_set_answer,
  "write-token": cmd_write_token,
  "find-agent": cmd_find_agent,
  "render-config": cmd_render_config,
  "load-service": cmd_load_service,
  "unload-service": cmd_unload_service,
}


def main(argv: list[str]) -> int:
  """
  Parse the subcommand and run it with the remaining arguments, printing its result to stdout.

  Args:
    argv: Argument vector after the program name.

  Returns:
    Process exit code, always 0; every subcommand reports through its printed output.

  Raises:
    SystemExit: If the subcommand is unknown or its arguments do not parse; argparse exits
      with status 2 after printing the usage.
    RuntimeError: If a subcommand needs the core CLI and it cannot be found, exits non-zero, or
      prints unparseable JSON.
    subprocess.TimeoutExpired: If the core CLI does not exit within the wall-clock cap.
    ValueError: If a `key=value` pair carries no `=`, an answer key is refused as secret-looking — its name
      contains token, secret, password, passwd or key, ignoring case — or the platform is neither macOS
      nor Linux.
    FileNotFoundError: If a template named for rendering does not exist.
    SyntaxError: If a rendered template uses an unsupported directive or has an unclosed block.
    TypeError: If a rendered template iterates a `{% for %}` over a non-iterable value.
    OSError: If an answer, token, dashboard, or rendered file cannot be read or written.
  """
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "install.py")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("command", choices = sorted(_COMMANDS))
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("args", nargs = argparse.REMAINDER)
  args = parser.parse_args(argv)
  _COMMANDS[args.command](args.args)

  # every subcommand reports through its printed output, never through the exit code
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
