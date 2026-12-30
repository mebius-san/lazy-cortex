"""
Error-ledger reporting for the obsidian plugin — one caller-side seam over the core `error-record` verb.

Every failure a `lazycortex-obsidian` worker reports in-band goes through here, and here only ever calls the core
CLI's `error-record` verb (dev.plugin-boundaries § 1c): the journal, the incident folding and the metrics belong to
the core plugin. Every call is best-effort: a report that cannot be delivered is dropped, and the flow that reports
never fails because of it.

The module remembers the incidents it opened as open through marker files under the repository's
`.runtime/lazy-obsidian/open-incidents/` directory. Such an incident is closed by a later success, or once its
subject is gone, and a close with nothing remembered spawns no core call at all.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import obsidian_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# ----------------------------------------------------------------------------------------
class _Wire:
  """
  The CLI vocabulary of the core `error-record` verb: its subcommand name, flags and flag values.
  """

  # The core CLI subcommand that opens or closes an incident.
  RECORD = "error-record"
  # The event-kind flag.
  KIND_FLAG = "--kind"
  # The cause flag.
  CAUSE_FLAG = "--cause"
  # The incident-key flag.
  INCIDENT_FLAG = "--incident"
  # The severity flag.
  SEVERITY_FLAG = "--severity"
  # The free-text detail flag.
  DETAIL_FLAG = "--detail"
  # The flag that closes an incident instead of opening one.
  RESOLVE_FLAG = "--resolve"
  # The event kind every obsidian report carries.
  PLUGIN_ERROR = "plugin_error"
  # The severity of a failure the work went on past.
  WARN = "warn"


# The core plugin that owns the ledger, and its CLI inside the plugin root.
_CORE_PLUGIN = "lazycortex-core"
# waiver: plugin layout idiom, the core CLI's place inside its plugin root
_CORE_CLI_REL = Path("bin") / "lazycortex-core"
# The directory holding this plugin's own tree, where a development checkout keeps the core plugin beside it.
_SIBLING_BASE = Path(__file__).resolve().parents[2]

# How a subprocess's undecodable output bytes are read: replaced, so odd output never raises.
_DECODE_ERRORS = "replace"

# Repo-relative directory of the markers this plugin keeps for the ledger incidents it opened and has not closed,
# so a success learns whether it has anything to close without spawning core.
# opt: a marker exists only while the core ledger holds its incident open, which stays true because this plugin
# is the only writer of the incidents it marks; an incident closed by anyone else leaves a stale marker that sends
# one extra, harmless resolve on the next success and is then removed.
_OPEN_INCIDENTS_REL = ".runtime/lazy-obsidian/open-incidents"

# The incident-key separator, and the filename-safe character it becomes in a marker name.
_KEY_SEPARATOR = ":"
_MARKER_SEPARATOR = "."

# The start of a marker name built from the key's digest, for a key that cannot be read back from a file name.
_DIGEST_MARKER = "by-key."
# The longest key spelled out in a marker name, in bytes; common file systems refuse a name over 255.
_MAX_NAMED_KEY = 200

# The `(repository, incident)` pairs this process has already reported, so a failure met on many notes in one run
# reaches the ledger once and a success later in the same run does not close it again.
# opt: one process is one run of the worker; a fresh process starts with an empty set, so a later run still reports
# and resolves as usual.
_REPORTED: set[tuple[str, str]] = set()


def _run_core(repo: Path, *tail: str) -> subprocess.CompletedProcess[str] | None:
  """
  Run one core verb from the repository root, swallowing every failure to reach it.

  Args:
    repo: The repository root the ledger lives under; the verb runs with it as the working directory.
    tail: The verb and its arguments.

  Returns:
    The finished process, or `None` when the core CLI could not be found or started.
  """
  # a missing core plugin, an unstartable interpreter, an OS error or an argument the call cannot carry each end
  # in None, never in a raise
  try:
    cli = obsidian_locator.plugin_root(_CORE_PLUGIN, repo, sibling_base = _SIBLING_BASE)[0] / _CORE_CLI_REL
    # waiver: stdlib subprocess idiom, the arguments are the wire contract
    return subprocess.run([ sys.executable, str(cli), *tail ], cwd = repo, capture_output = True, text = True,
                          check = False, errors = _DECODE_ERRORS)
  # waiver: best-effort boundary — a report that cannot be delivered is dropped, never raised into the caller
  except (LookupError, RuntimeError, OSError, ValueError):
    return None


def _incident_marker(repo: Path, incident: str) -> Path:
  """
  Locate the marker that records an incident as opened by this plugin and not yet closed.

  Args:
    repo: The repository root.
    incident: The incident key.

  Returns:
    The marker path; it exists only while the incident is remembered as open.
  """
  # a key that reads back from the file name exactly names its marker, its separator made filename-safe
  name = incident.replace(_KEY_SEPARATOR, _MARKER_SEPARATOR)
  raw = os.fsencode(incident)
  unfit = ("/" in name or "\\" in name or len(raw) > _MAX_NAMED_KEY or name.startswith(_DIGEST_MARKER)
           or name.replace(_MARKER_SEPARATOR, _KEY_SEPARATOR, 1) != incident)

  # two keys differing in case alone would share one file on a case-insensitive disk, so a key with capitals is
  # spelled out in the name only when an earlier version already left such a marker
  if not unfit and name != name.lower():
    try:
      unfit = name not in os.listdir(repo / _OPEN_INCIDENTS_REL)
    # waiver: best-effort boundary — a directory that cannot be listed holds no earlier marker to honour
    except OSError:
      unfit = True

  # any other key, such as one carrying a path, is named by its digest and spelled out inside the marker
  if unfit:
    name = _DIGEST_MARKER + hashlib.sha256(raw).hexdigest()
  return repo / _OPEN_INCIDENTS_REL / name


def report_marked_warning(repo: Path, *, cause: str, incident: str, detail: str) -> None:
  """
  Open, or add to, a `plugin_error` incident at warning severity and remember it as open.

  Guarantees:
    - Never raises, whatever happens to the core CLI or the marker directory; a report or marker that cannot be
      delivered is dropped.
    - The marker is written only after core accepted the report; a report that could not be delivered, or that
      core refused, writes no marker.
    - One process reports an incident of one repository at most once; a repeated report spawns nothing.

  Args:
    repo: The repository root whose ledger records the event.
    cause: A stable cause token from `icon_keys.PluginErrorCause`.
    incident: A stable incident key; repeated reports of the same condition fold into it.
    detail: One line describing this occurrence; the changing part of the failure goes here.
  """

  # Contract:
  # The call MUST NEVER raise to its caller, whatever becomes of the core CLI or the marker directory.
  # A report or a marker that cannot be delivered is dropped, so a flow that reports a failure never fails
  # because of it.

  # guard: this process already reported the incident, so the ledger holds it and nothing is spawned again
  key = (str(repo), incident)
  if key in _REPORTED:
    return
  _REPORTED.add(key)

  # guard: a report core did not record opened no incident, so there is nothing to remember as open
  done = _run_core(repo, _Wire.RECORD, _Wire.KIND_FLAG, _Wire.PLUGIN_ERROR, _Wire.CAUSE_FLAG, cause,
                   _Wire.INCIDENT_FLAG, incident, _Wire.SEVERITY_FLAG, _Wire.WARN, _Wire.DETAIL_FLAG, detail)
  if done is None or done.returncode != 0:
    return

  # the marker tells a later success there is an incident to close; one that cannot be written is dropped
  marker = _incident_marker(repo, incident)
  try:
    marker.parent.mkdir(parents = True, exist_ok = True)
    marker.write_bytes(os.fsencode(incident) if marker.name.startswith(_DIGEST_MARKER) else b"")
  # waiver: best-effort boundary — an unwritable runtime directory must not fail the flow that reports
  except OSError:
    pass


def list_marked(repo: Path, prefix: str) -> list[str]:
  """
  List the incidents under a key prefix that this plugin remembers as open.

  Guarantees:
    - Every incident remembered as open is listed with exactly the key it was reported under, whatever
      characters or length the key has.
    - Two different incident keys are never remembered as one.
    - Markers of the older layout, whose name spells the key with its first `:` written as `.`, are still listed.
    - Never raises; markers that cannot be read are answered as no open incident.
    - No core verb is run, so asking what is open never spawns the core CLI.

  Args:
    repo: The repository root whose ledger holds the incidents.
    prefix: The text a listed incident key starts with.

  Returns:
    The incident keys, sorted; empty when no such incident is remembered or the markers cannot be read.
  """

  # Contract:
  # Every incident remembered as open MUST be listed with exactly the key it was reported under, whatever
  # characters or length that key has.

  # Contract:
  # Two different incident keys are NEVER remembered as one.

  # Contract:
  # A marker of the older layout, whose name spells the key with its first `:` written as `.`, MUST still be
  # listed under that key.

  # Contract:
  # The call MUST NEVER raise to its caller; markers that cannot be read are answered as no open incident.

  # Contract:
  # The call runs NO core verb, so a flow that only asks what is open never spawns the core CLI.

  # an unreadable runtime directory counts as no marker, so the call never raises
  try:
    names = os.listdir(repo / _OPEN_INCIDENTS_REL)
  # waiver: best-effort boundary — markers that cannot be listed leave their incidents to a later run
  except OSError:
    return []

  # a digest-named marker spells its key inside; otherwise the first separator of the name is the key's own and
  # every later one belongs to the file name or the callback id the key ends with
  keys: list[str] = []
  for name in names:
    if name.startswith(_DIGEST_MARKER):
      try:
        keys.append(os.fsdecode((repo / _OPEN_INCIDENTS_REL / name).read_bytes()))
      # waiver: best-effort boundary — one unreadable marker leaves its incident to a later run
      except OSError:
        continue
    else:
      keys.append(name.replace(_MARKER_SEPARATOR, _KEY_SEPARATOR, 1))
  return sorted(key for key in keys if key.startswith(prefix))


def resolve_marked(repo: Path, incident: str) -> None:
  """
  Close an incident this plugin remembers as open, and spawn nothing when it remembers none.

  Guarantees:
    - Never raises, whatever happens to the core CLI or the marker.
    - Without a marker for the incident no core verb is run, so a healthy flow never spawns the core CLI.
    - An incident this process reported itself is left open for a later run to close.
    - The marker is removed only once core accepted the close; a failed close leaves it for a later success.

  Args:
    repo: The repository root whose ledger holds the incident.
    incident: The incident key the failure was reported under.
  """

  # Contract:
  # The call MUST NEVER raise to its caller, whatever becomes of the core CLI or the marker.

  # Contract:
  # When no marker remembers the incident as open, NO core verb is run.

  # guard: the failure was met in this very run, so a success later in it does not prove the condition cleared
  if (str(repo), incident) in _REPORTED:
    return

  # an unreadable runtime directory counts as no marker, so the call never raises out of the probe
  marker = _incident_marker(repo, incident)
  try:
    remembered = marker.is_file()
  # waiver: best-effort boundary — a marker that cannot be probed leaves the incident to the operator
  except OSError:
    remembered = False

  # guard: no incident is remembered as open, so the success needs nothing from core
  if not remembered:
    return

  # the success is the proof the condition cleared; the marker goes only once core took the close
  done = _run_core(repo, _Wire.RECORD, _Wire.INCIDENT_FLAG, incident, _Wire.RESOLVE_FLAG)
  if done is not None and done.returncode == 0:
    try:
      marker.unlink(missing_ok = True)
    # waiver: best-effort boundary — a stale marker only costs one more resolve on the next success
    except OSError:
      pass
